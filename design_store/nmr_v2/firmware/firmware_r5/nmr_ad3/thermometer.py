"""Room temperature beside the magnet, from a Govee Bluetooth thermometer (H5103 and its relatives), saved with
every scan.

The magnet's field falls 0.12 %/K, about 20 kHz/K at 17.5 MHz, and water's T1 depends on temperature, so a
measurement is worth little later without it.  The thermometer broadcasts its reading over Bluetooth and this
listens (package ``bleak``); no account, network or pairing is used.  It reads the AIR, in steps of 0.1 C:
the magnet follows it with a delay.  Keep the thermometer 50 mm or more from the magnet, since its batteries
may be magnetic.

    py -3 -m nmr_ad3.thermometer                       lists the thermometers heard, then prints readings
    py -3 -m nmr_ad3.thermometer --log room.csv        and saves one a minute (--every seconds)

In a script, every scan of any sequence then gets a row in the file:

    with AD3() as ad3, ScanLog(ad3, "run_temp.csv") as temp:
        cpmg.run_cpmg(ad3, params)

Without the thermometer (or without ``bleak``) the scans run as before and a line says so.  With several in range
the strongest is used; the environment variable NMR_THERMOMETER (part of the name, such as 5A4E) picks one.

The message format is that of the open-source decoder github.com/Bluetooth-Devices/govee-ble (H5100 to H5177
family): manufacturer 0x0001, six bytes, of which bytes 2-4 are a sign bit and 10000 x temperature + 10 x humidity
in one number, and byte 5 the battery with an error flag.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import pathlib
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

COMPANY_ID = 0x0001
MODELS = ("H5100", "H5101", "H5102", "H5103", "H5104", "H5105", "H5174", "H5177")
MAX_AGE_S = 300.0               # an older reading is not given to a scan: the thermometer has gone quiet
COLUMNS = ("time", "scan", "f_tx_hz", "temperature_c", "humidity_pct", "reading_age_s", "battery_pct")


@dataclass(frozen=True)
class Reading:
    temperature_c: float
    humidity_pct: float
    battery_pct: int
    name: str
    rssi: int
    at: float                   # time.time()


def model_of(name: str | None) -> str | None:
    return next((m for m in MODELS if name and m in name), None)


def decode(data: bytes) -> tuple[float, float, int] | None:
    """(temperature C, humidity %, battery %) from the manufacturer data, or None if it is not a reading."""
    if len(data) < 6 or data[5] & 0x80:             # too short, or the sensor reports an error
        return None
    n = int.from_bytes(data[2:5], "big")
    n, sign = n & 0x7FFFFF, -1 if n & 0x800000 else 1
    t, rh = sign * (n // 1000) / 10.0, (n % 1000) / 10.0
    if not -40.0 <= t <= 100.0 or rh > 100.0:
        return None
    return t, rh, data[5] & 0x7F


class Thermometer:
    """Listens in a background thread from ``start`` to ``stop``; ``latest`` is the last reading."""

    def __init__(self, want: str | None = None):
        self.want = want if want is not None else os.environ.get("NMR_THERMOMETER", "")
        self.heard: dict[str, Reading] = {}         # by name, the last reading of each
        self.error: str | None = None
        self._names: dict[str, str] = {}            # by address: the name does not come with every message
        self._chosen: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def on_message(self, address: str, name: str | None, manufacturer: dict[int, bytes], rssi: int) -> None:
        if model_of(name):
            self._names[address] = name  # type: ignore[assignment]
        name = self._names.get(address)
        got = decode(manufacturer.get(COMPANY_ID, b""))
        if name is None or got is None or self.want.lower() not in name.lower():
            return
        with self._lock:
            self.heard[name] = Reading(*got, name, rssi, time.time())

    async def _listen(self) -> None:
        from bleak import BleakScanner
        async with BleakScanner(lambda d, a: self.on_message(d.address, a.local_name or d.name, a.manufacturer_data, a.rssi)):
            while not self._stop.is_set():
                await asyncio.sleep(0.2)

    def _run(self) -> None:
        try:
            asyncio.run(self._listen())
        except ImportError:
            self.error = "the package bleak is not installed (py -3 -m pip install bleak)"
        except Exception as exc:  # noqa: BLE001     Bluetooth off or absent: the measurement does not depend on it
            self.error = f"Bluetooth: {exc}"

    def start(self, wait_s: float = 15.0) -> Reading | None:
        """Listen; the first reading, or None after ``wait_s`` (it goes on listening)."""
        self._thread = threading.Thread(target=self._run, name="thermometer", daemon=True)
        self._thread.start()
        end = time.monotonic() + wait_s
        while time.monotonic() < end and not self.heard and self.error is None:
            time.sleep(0.1)
        if self.heard:
            time.sleep(min(3.0, wait_s))            # others in range, to choose the strongest
        return self.latest()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def latest(self) -> Reading | None:
        with self._lock:
            if not self.heard:
                return None
            if self._chosen is None:                # and it stays the one used
                self._chosen = max(self.heard.values(), key=lambda r: r.rssi).name
            return self.heard[self._chosen]


class ScanLog:
    """The temperature at the end of every scan ``ad3`` takes, as rows of a CSV file.  The file is made with the
    first reading (scans before it get blank temperatures), so a run without a thermometer leaves none."""

    def __init__(self, ad3: Any, path: str | pathlib.Path, thermometer: Thermometer | None = None, wait_s: float = 15.0,
                 say: Callable[[str], None] = lambda s: print(s, flush=True)):
        self.ad3, self.path, self.wait_s, self.say = ad3, pathlib.Path(path), wait_s, say
        self.th = thermometer or Thermometer()
        self.rows: list[dict] = []
        self._written = 0
        self._warned = False

    def __enter__(self) -> "ScanLog":
        r = self.th.start(self.wait_s)
        if r is not None:
            others = len(self.th.heard) - 1
            self.say(f"thermometer {model_of(r.name)}: {r.temperature_c:.1f} C, {r.humidity_pct:.0f} % RH, battery {r.battery_pct} %"
                     + (f"; the strongest of {others + 1} in range (NMR_THERMOMETER picks one)" if others else ""))
        else:
            self.say(f"NO THERMOMETER: {self.th.error or 'none heard'}; the scans go on without a temperature")
        self.path.unlink(missing_ok=True)           # this run's file only
        self.ad3.on_scan = self.scan
        return self

    def __exit__(self, *exc: Any) -> None:
        self.ad3.on_scan = None
        self.th.stop()
        s = self.summary()
        if s:
            self.say(f"room {s['mean_c']:.1f} C ({s['min_c']:.1f} to {s['max_c']:.1f}) over {s['scans']} of {len(self.rows)} scans")

    def scan(self, f_tx_hz: float) -> None:
        now, r = time.time(), self.th.latest()
        row = dict.fromkeys(COLUMNS, "")
        row.update(time=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), scan=len(self.rows) + 1, f_tx_hz=round(f_tx_hz, 1))
        if r is not None:
            row["reading_age_s"] = round(now - r.at, 1)
            if now - r.at <= MAX_AGE_S:
                row.update(temperature_c=r.temperature_c, humidity_pct=r.humidity_pct, battery_pct=r.battery_pct)
        self.rows.append(row)
        if any(q["temperature_c"] != "" for q in self.rows[self._written:]) or self._written:
            self._save()

    def _save(self) -> None:
        try:
            with open(self.path, "a", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, COLUMNS)
                if not self._written:
                    w.writeheader()
                w.writerows(self.rows[self._written:])
            self._written = len(self.rows)
        except OSError as exc:                      # a locked file must not cost a scan; the rows go with the next one
            if not self._warned:
                self.say(f"thermometer: {self.path.name} not written ({exc})")
                self._warned = True

    def summary(self) -> dict | None:
        t = [q["temperature_c"] for q in self.rows if q["temperature_c"] != ""]
        return dict(mean_c=round(sum(t) / len(t), 2), min_c=min(t), max_c=max(t), scans=len(t)) if t else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Readings of a Govee Bluetooth thermometer (H5103 and relatives)")
    ap.add_argument("--log", type=pathlib.Path, help="append the readings to this CSV file")
    ap.add_argument("--every", type=float, help="seconds between readings (default 5, or 60 with --log)")
    ap.add_argument("--seconds", type=float, help="stop after this long (default: until Ctrl+C)")
    ap.add_argument("--wait", type=float, default=30.0, help="seconds to wait for the first reading (30)")
    a = ap.parse_args(argv)
    every = a.every or (60.0 if a.log else 5.0)
    th = Thermometer()
    try:
        if th.start(a.wait) is None:
            print(f"none heard in {a.wait:.0f} s" + (f": {th.error}" if th.error else
                  " (is it switched on, and within a few metres?)"))
            return 1
        for r in sorted(th.heard.values(), key=lambda r: -r.rssi):
            print(f"heard {r.name} ({r.rssi} dBm)" + ("  <- used" if r.name == th._chosen else ""))
        end = time.monotonic() + a.seconds if a.seconds else float("inf")
        while True:
            r = th.latest()
            age = time.time() - r.at
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
            print(f"{stamp}  {r.temperature_c:5.1f} C  {r.humidity_pct:4.1f} % RH  battery {r.battery_pct} %"
                  + (f"  STALE, {age:.0f} s old" if age > MAX_AGE_S else ""), flush=True)
            if a.log and age <= MAX_AGE_S:
                new = not a.log.exists()
                with open(a.log, "a", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    if new:
                        w.writerow(("time", "temperature_c", "humidity_pct", "battery_pct"))
                    w.writerow((stamp, r.temperature_c, r.humidity_pct, r.battery_pct))
            if time.monotonic() + every > end:
                return 0
            time.sleep(every)
    except KeyboardInterrupt:
        return 0
    finally:
        th.stop()


if __name__ == "__main__":
    sys.exit(main())
