"""The room thermometer: its message decoded, and a temperature for every scan, with or without the sensor."""
import csv

import pytest

from nmr_ad3 import cpmg, thermometer as th
from test_prep import P, mock

# a real H5103's message, from the tests of github.com/Bluetooth-Devices/govee-ble, which reads it as 21.7 C, 40.6 %
H5103 = bytes.fromhex("010103513e64")


class Heard(th.Thermometer):
    """No radio: the messages are handed over."""

    def __init__(self, *messages, want=""):
        super().__init__(want)
        for m in messages:
            self.on_message(*m)

    def start(self, wait_s=0.0):
        return self.latest()


def test_a_message_is_decoded():
    assert th.decode(H5103) == (21.7, 40.6, 100)
    assert th.decode(bytes([1, 1]) + (0x800000 | 52405).to_bytes(3, "big") + b"\x32") == (-5.2, 40.5, 50)     # below zero
    assert th.decode(H5103[:5] + b"\xe4") is None               # the sensor's error flag
    assert th.decode(b"") is None and th.decode(H5103[:4]) is None


def test_the_strongest_thermometer_is_used_and_kept_and_others_are_ignored():
    t = Heard(("a", None, {1: H5103}, -30),                     # no name yet: another maker's device may look like this
              ("b", "GVH5103_0001", {1: H5103}, -80), ("c", "GVH5103_5A4E", {1: H5103}, -50), ("d", "Speaker", {1: H5103}, -20))
    assert set(t.heard) == {"GVH5103_0001", "GVH5103_5A4E"} and t.latest().name == "GVH5103_5A4E"
    t.on_message("b", None, {1: H5103}, -10)                    # known by its address, and nearer now
    assert t.heard["GVH5103_0001"].rssi == -10 and t.latest().name == "GVH5103_5A4E"
    assert Heard(("b", "GVH5103_0001", {1: H5103}, -80), ("c", "GVH5103_5A4E", {1: H5103}, -50), want="0001").latest().name == "GVH5103_0001"


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_every_scan_gets_a_temperature(tmp_path):
    ad3, _ = mock()
    said, t = [], Heard()
    with th.ScanLog(ad3, tmp_path / "t.csv", t, say=said.append) as log:
        res = cpmg.run_cpmg(ad3, P)                             # nothing heard yet
        n = len(res.echoes_per_scan)
        assert "NO THERMOMETER" in said[0] and not (tmp_path / "t.csv").exists()
        t.on_message("c", "GVH5103_5A4E", {1: H5103}, -50)
        cpmg.run_cpmg(ad3, P)
    rows = read(tmp_path / "t.csv")
    assert [r["temperature_c"] for r in rows] == [""] * n + ["21.7"] * n
    assert [int(r["scan"]) for r in rows] == list(range(1, 2 * n + 1))
    assert float(rows[-1]["f_tx_hz"]) == pytest.approx(res.sequence["f_tx_hz"], abs=1)
    assert log.summary() == dict(mean_c=21.7, min_c=21.7, max_c=21.7, scans=n)
    cpmg.run_cpmg(ad3, P)                                       # after the block, nothing more is logged
    assert len(read(tmp_path / "t.csv")) == 2 * n
    ad3.close()


def test_a_thermometer_gone_quiet_gives_no_temperature(tmp_path, monkeypatch):
    class Dev:
        on_scan = None
    dev, t = Dev(), Heard(("c", "GVH5103_5A4E", {1: H5103}, -50))
    with th.ScanLog(dev, tmp_path / "t.csv", t, say=lambda s: None):
        dev.on_scan(17.46e6)
        real = th.time.time
        monkeypatch.setattr(th.time, "time", lambda: real() + 2 * th.MAX_AGE_S)
        dev.on_scan(17.46e6)
    a, b = read(tmp_path / "t.csv")
    assert a["temperature_c"] == "21.7" and b["temperature_c"] == "" and float(b["reading_age_s"]) >= 2 * th.MAX_AGE_S


def test_a_locked_file_does_not_cost_a_scan(tmp_path):
    class Dev:
        on_scan = None
    dev, said = Dev(), []
    with th.ScanLog(dev, tmp_path / "no_such_folder" / "t.csv", Heard(("c", "GVH5103_5A4E", {1: H5103}, -50)), say=said.append) as log:
        dev.on_scan(17.46e6)
        dev.on_scan(17.46e6)
        assert sum("not written" in s for s in said) == 1
        log.path = tmp_path / "t.csv"
        dev.on_scan(17.46e6)
    assert len(read(tmp_path / "t.csv")) == 3


def test_without_bleak_the_reason_is_given(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "bleak", None)
    t = th.Thermometer()
    assert t.start(5.0) is None and "bleak is not installed" in t.error
    t.stop()
