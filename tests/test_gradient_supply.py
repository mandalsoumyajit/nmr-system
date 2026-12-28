"""The gradient's first power-up (labs/gradient_supply.py), on a simulated supply."""
import re

import pytest

from labs import gradient_supply as gs


class FakeGPP:
    """CH1 of a GPP-3323 into a load: ``amps(volts)`` is what the board draws."""

    def __init__(self, amps):
        self.amps, self.v, self.i, self.on, self.ovp, self.ovp_on = amps, 12.0, 0.010, False, 35.0, "OFF"
        self.sent, self.reply, self.closed, self.peak_a = [], b"", False, 0.0
        self.deaf = 1                       # it drops the first message of a connection

    def out(self):
        if not self.on:
            return 0.0, 0.0
        v = self.v
        while v > 0 and self.amps(v) > self.i:
            v -= 0.001
        self.peak_a = max(self.peak_a, self.amps(v))
        return max(v, 0.0), min(self.amps(v), self.i)

    def write(self, data):
        if self.deaf:
            self.deaf, self.reply = self.deaf - 1, b""
            return
        c = data.decode().strip()
        self.sent.append(c)
        ans = {"*IDN?": "GW INSTEK,GPP-3323,SN:X,V1.17", ":OUTPut1:STATe?": "ON" if self.on else "OFF", "VSET1?": f"{self.v:.3f}",
               "ISET1?": f"{self.i:.4f}", ":MEASure1:ALL?": "%.4f,%.4f,0" % self.out(), ":OUTPut1:OVP?": str(self.ovp),
               ":OUTPut1:OVP:STATe?": self.ovp_on}
        self.reply = (ans[c] + "\n").encode() if c in ans else b""
        if m := re.fullmatch(r"VSET1:([\d.]+)", c):
            self.v = float(m[1])
        elif m := re.fullmatch(r"ISET1:([\d.]+)", c):
            self.i = float(m[1])
        elif m := re.fullmatch(r":OUTPut1:OVP ([\d.]+)", c):
            self.ovp = float(m[1])
        elif c == ":OUTPut1:OVP:STATe ON":
            self.ovp_on = "ON"
        elif m := re.fullmatch(r":OUTPut1:STATe (ON|OFF)", c):
            self.on = m[1] == "ON"

    def readline(self):
        return self.reply

    def reset_input_buffer(self):
        self.reply = b""

    def close(self):
        self.closed = True


def run(amps, monkeypatch):
    monkeypatch.setattr(gs.time, "sleep", lambda s: None)
    fake = FakeGPP(amps)
    psu = gs.GPP3323(fake)
    try:
        rows = gs.ramp(psu)
    finally:
        psu.close()
    assert not fake.on and fake.closed and fake.peak_a <= gs.LIMIT_A
    assert all("2" not in c.split(":")[0] for c in fake.sent if c.startswith(("VSET", "ISET")))      # CH1 only
    return rows, gs.verdict(rows)


def test_good_board_reaches_12_v(monkeypatch):
    rows, says = run(lambda v: 0.029 if v > 6 else 0.002 * v, monkeypatch)
    assert rows[-1][0] == 12.0 and "good" in says


def test_even_the_datasheet_maximum_does_not_trip(monkeypatch):
    rows, says = run(lambda v: 0.043 if v > 6 else 0.002 * v, monkeypatch)
    assert rows[-1][0] == 12.0 and "good" in says


def test_short_stops_at_the_first_volts(monkeypatch):
    rows, says = run(lambda v: v / 0.5, monkeypatch)
    assert len(rows) == 1 and "SHORT" in says


def test_reversed_chip_stops_early(monkeypatch):
    rows, says = run(lambda v: max(0.0, v - 4.0) / 0.1, monkeypatch)      # two GaN reverse drops, then a short
    assert rows[-1][0] <= 6.0 and "SHORT" in says


def test_open_wire_is_not_called_good(monkeypatch):
    assert "powered" in run(lambda v: 0.0, monkeypatch)[1]


def test_reading_the_state_changes_nothing():
    fake = FakeGPP(lambda v: 0.0)
    psu = gs.GPP3323(fake)
    psu.is_on(), psu.setpoint()
    psu.close()
    assert all(c.endswith("?") or c == ":SYSTem:LOCal" for c in fake.sent)


def test_refuses_an_output_that_is_already_on():
    fake = FakeGPP(lambda v: 0.0)
    fake.on = True
    with pytest.raises(RuntimeError):
        gs.ramp(gs.GPP3323(fake))
