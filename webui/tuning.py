"""The guided calibration of the tuning set-up: a short, an open and a 50 ohm load, one at a time, each judged as it is measured.

It also remembers that the cables are set for tuning, so that no pulse is played until the user says they are back."""

from __future__ import annotations

import pathlib
import time
from typing import Any

import numpy as np

from nmr_ad3 import calib

LOADS: dict[str, Any] = {"short": "short", "open": "open", "50": 50.0}
NAMES = {"short": "the short", "open": "the open end", "50": "the 50 \u03a9 load"}
SPANS = (1.0, 2.0, 4.0)
POINTS = 101
AMPLITUDE_V = 0.1


def judge(loads: dict[str, np.ndarray], name: str, repeat: float) -> str:
    """What looks wrong with a load just measured, or "": the levels are the bench's (open 0.62, 50 ohm 0.26, short under 0.01 of W1)."""
    level = {k: float(np.median(np.abs(m))) for k, m in loads.items()}
    x = level[name]
    for other, y in level.items():
        if other != name and float(np.median(np.abs(loads[name] - loads[other]))) < 0.05:
            return f"This reads the same as {NAMES[other]}. Was the load changed?"
    if name == "short" and x > 0.2:
        return "Too high for a short. Is it screwed on all the way?"
    if name == "open" and x < 0.42:
        return "Too low for an open end. Is the 50 \u03a9 feed-through still on CH1, or something on the cable's end?"
    if name == "50" and not 0.12 < x < 0.42:
        return "Not what a 50 \u03a9 load reads. Is W1's jumper set to 50 \u03a9?"
    if repeat > 0.03:
        return "Two sweeps did not agree. Tighten the connectors, keep the cables still, and measure it again."
    return ""


class Tuning:
    def __init__(self, instrument: Any, root: pathlib.Path):
        self.instrument, self.root = instrument, root
        self.mark = root / ".cables_set_for_tuning"
        self.loads: dict[str, dict] = {}
        self.cal: calib.OSLCal | None = None
        self.cal_at: float | None = None
        self.worst: float | None = None
        self.measuring = ""
        self.error = ""
        self._reuse()

    # ---- which way the cables are
    @property
    def cables(self) -> str:
        return "tune" if self.mark.exists() else "measure"

    def set_cables(self, how: str) -> None:
        if how == "tune":
            self.root.mkdir(parents=True, exist_ok=True)
            self.mark.write_text("the web page plays no pulse while this file is here\n", encoding="ascii")
        else:
            self.mark.unlink(missing_ok=True)

    def attach(self, what: str) -> None:
        self.set_cables("tune")
        if self.instrument.sim is not None:
            self.instrument.sim.attached = what         # the simulated user has just screwed it on

    # ---- the calibration
    def _folder(self) -> pathlib.Path:
        return self.root / f"{time.strftime('%Y-%m-%d')}_s11"

    def _reuse(self) -> None:
        """Today's last calibration, if there is one: an older one is not to be trusted."""
        for f in sorted(self._folder().glob("cal_*.npz"), reverse=True)[:1]:
            try:
                with np.load(f) as d:
                    self.cal = calib.OSLCal(d["freqs_hz"], d["e00"], d["e11"], d["e10e01"])
                    self.worst = float(d["worst"])
                self.cal_at = f.stat().st_mtime
            except (OSError, KeyError, ValueError):
                self.cal = None

    def reset(self) -> None:
        self.loads, self.cal, self.cal_at, self.worst, self.error = {}, None, None, None, ""

    def measure(self, name: str, centre_hz: float, span_hz: float) -> None:
        """In the instrument's thread."""
        f = np.linspace(centre_hz - span_hz / 2, centre_hz + span_hz / 2, POINTS)
        if self.loads and not np.allclose(next(iter(self.loads.values()))["f"], f):
            self.reset()                                # another range: every load again
        self.measuring, self.error = name, ""
        self.attach(name)
        try:
            with self.instrument.session(0) as ad3:
                m, m2 = (calib.measure_load(ad3, list(f), amplitude_v=AMPLITUDE_V, n_avg=4) for _ in range(2))
            repeat = float(np.max(np.abs(m - m2)))
            self.loads[name] = dict(f=f, m=m, m2=m2, at=time.time(), repeat=repeat, warning="")
            self.loads[name]["warning"] = judge({k: q["m"] for k, q in self.loads.items()}, name, repeat)
            self._solve()
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc) or "Stopped."
        finally:
            self.measuring = ""

    def _solve(self) -> None:
        self.cal = None
        if set(self.loads) != set(LOADS) or any("same as" in q["warning"] for q in self.loads.values()):
            return
        f = self.loads["open"]["f"]
        cal = calib.OSLCal.from_loads(f, [self.loads[k]["m"] for k in LOADS], list(LOADS.values()))
        self.worst = max(float(np.max(np.abs(cal.correct(self.loads[k]["m2"]) - calib.load_gamma(ld, f)))) for k, ld in LOADS.items())
        self.cal, self.cal_at = cal, time.time()
        self._folder().mkdir(parents=True, exist_ok=True)
        np.savez(self._folder() / f"cal_{time.strftime('%H%M%S')}.npz", freqs_hz=f, e00=cal.e00, e11=cal.e11, e10e01=cal.e10e01, worst=self.worst,
                 **{f"{a}_{k}": q[a] for k, q in self.loads.items() for a in ("m", "m2")})

    def describe(self) -> dict:
        sim = self.instrument.sim
        return dict(
            cables=self.cables, measuring=self.measuring, error=self.error, spans=SPANS,
            loads={k: dict(level=float(np.median(np.abs(q["m"]))), repeat=q["repeat"], warning=q["warning"], at=q["at"]) for k, q in list(self.loads.items())},
            cal=None if self.cal is None else dict(at=self.cal_at, worst=self.worst, from_mhz=self.cal.freqs_hz[0] / 1e6, to_mhz=self.cal.freqs_hz[-1] / 1e6),
            trimmer=None if sim is None else sim.trimmer)
