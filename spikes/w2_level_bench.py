"""Can W2 change its level in the middle of a scan?  For opposite-sign gradient lobes on the v1.5 AFE, on the bench AD3.

Safe with the v1 AFE connected and its batteries off: W1 stays at 0 V, W2 stays between -0.2 and +2 V, the gradient
lines (DIO8, DIO9) stay low, and only the spare line DIO3 plays a pattern.

1. How many points W2 has of its own while W1 keeps its pattern and gate.
2. How long after DigitalOut W2 starts, both armed on the PC trigger: DigitalIn, triggered by W2's start, looks at DIO3.
3. Whether W2 keeps playing when W1 is reloaded in the middle, as PGSTE does.
4. Whether W2's steps come out where they should: they leak into CH1 or CH2 a little, averaged over many shots.

    python spikes/w2_level_bench.py
"""

from __future__ import annotations

import ctypes
import json
import pathlib
import sys
import time
from ctypes import byref, c_double, c_int, c_ubyte, c_uint

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3, cpmg  # noqa: E402
from nmr_ad3 import dwf_api as api  # noqa: E402
from nmr_ad3 import hardware as hw  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "w2_level_bench.json"
raw = ctypes.cdll.dwf
CAR = c_int(api.ANALOG_OUT_NODE_CARRIER)
W2 = c_int(hw.W2)
FS = 125e6


def ok(rc: int, what: str) -> None:
    api.check(raw, rc, what)


def arm_w2(h, volts: np.ndarray, run_s: float) -> None:
    """W2 plays ``volts`` once over ``run_s`` from the PC trigger, then goes back to 0 V."""
    assert -0.2 <= volts.min() and volts.max() <= 2.0
    data = (c_double * len(volts))(*(volts / 2.0))
    ok(raw.FDwfAnalogOutReset(h, W2), "W2 reset")
    ok(raw.FDwfAnalogOutIdleSet(h, W2, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "W2 idle")
    ok(raw.FDwfAnalogOutNodeEnableSet(h, W2, CAR, c_int(1)), "W2 enable")
    ok(raw.FDwfAnalogOutNodeFunctionSet(h, W2, CAR, c_ubyte(api.FUNC_CUSTOM)), "W2 function")
    ok(raw.FDwfAnalogOutNodeFrequencySet(h, W2, CAR, c_double(1.0 / run_s)), "W2 frequency")
    ok(raw.FDwfAnalogOutNodeAmplitudeSet(h, W2, CAR, c_double(2.0)), "W2 amplitude")
    ok(raw.FDwfAnalogOutNodeOffsetSet(h, W2, CAR, c_double(0.0)), "W2 offset")
    ok(raw.FDwfAnalogOutNodeDataSet(h, W2, CAR, data, c_int(len(volts))), "W2 data")
    ok(raw.FDwfAnalogOutRunSet(h, W2, c_double(run_s)), "W2 run")
    ok(raw.FDwfAnalogOutRepeatSet(h, W2, c_int(1)), "W2 repeat")
    ok(raw.FDwfAnalogOutTriggerSourceSet(h, W2, c_ubyte(api.TRIGSRC_PC)), "W2 trigger")
    ok(raw.FDwfAnalogOutConfigure(h, W2, c_int(1)), "W2 arm")


def w2_state(h) -> int:
    s = c_ubyte()
    ok(raw.FDwfAnalogOutStatus(h, W2, byref(s)), "W2 status")
    return s.value


def until(read, want: int, timeout_s: float = 2.0) -> None:
    end = time.perf_counter() + timeout_s
    while read() != want:
        if time.perf_counter() > end:
            raise RuntimeError(f"state {read()} instead of {want}")


def start_offset(h, reps: int = 30) -> list[float]:
    """DIO3 rises with DigitalOut's first bit; DigitalIn is triggered by W2's start.  The rise against that, in ns."""
    n, found = 4096, []
    for _ in range(reps):
        arm_w2(h, np.zeros(64), 1e-3)
        cpmg._digital_out(AD3_, {3: np.array([1] * 8 + [0] * 8, np.uint8)}, 125, 1e-3, api.TRIGSRC_PC)
        ok(raw.FDwfDigitalInReset(h), "DI reset")
        ok(raw.FDwfDigitalInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE)), "DI mode")
        ok(raw.FDwfDigitalInDividerSet(h, c_uint(1)), "DI divider")
        ok(raw.FDwfDigitalInSampleFormatSet(h, c_int(16)), "DI format")
        ok(raw.FDwfDigitalInBufferSizeSet(h, c_int(n)), "DI buffer")
        ok(raw.FDwfDigitalInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_ANALOG_OUT_2)), "DI trigger")
        ok(raw.FDwfDigitalInTriggerPositionSet(h, c_uint(n // 2)), "DI position")
        ok(raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1)), "DI arm")
        s = c_ubyte()

        def di(read: int = 0) -> int:
            ok(raw.FDwfDigitalInStatus(h, c_int(read), byref(s)), "DI status")
            return s.value

        until(di, api.DWF_STATE_ARMED)
        ok(raw.FDwfDeviceTriggerPC(h), "PC trigger")
        until(di, api.DWF_STATE_DONE)
        di(1)
        data = (ctypes.c_uint16 * n)()
        ok(raw.FDwfDigitalInStatusData(h, data, c_int(2 * n)), "DI data")
        x = (np.frombuffer(data, np.uint16) >> 3) & 1
        up = np.flatnonzero(np.diff(x.astype(int)) == 1)
        found.append(float((up[0] + 1 - n // 2) / FS * 1e9) if len(up) else float("nan"))
    return found


def reload_w1(h, run_s: float) -> dict:
    """W1 reloaded (at zero amplitude) 5 ms into W2's run."""
    levels = np.where(np.arange(16384) < 8192, 1.0, -0.2)
    arm_w2(h, levels, run_s)
    pattern, gate = np.zeros(16384), np.zeros(64)
    s0 = w2_state(h)
    t0 = time.perf_counter()
    ok(raw.FDwfDeviceTriggerPC(h), "PC trigger")
    time.sleep(5e-3)
    before = w2_state(h)
    t1 = time.perf_counter()
    cpmg.load_w1(AD3_, pattern, gate, 1e-3, 0.0, FS, api.TRIGSRC_PC)
    t2 = time.perf_counter()
    after = w2_state(h)
    until(lambda: w2_state(h), api.DWF_STATE_DONE)
    return {"state_armed": s0, "state_before": before, "state_after": after, "reload_ms": (t2 - t1) * 1e3,
            "w2_ran_ms": (time.perf_counter() - t0) * 1e3, "asked_ms": run_s * 1e3}


def leak(h, shots: int = 300) -> dict:
    """W2 steps 0, 2, -0.2, 0 V in a 100 us run: the averaged CH1 and CH2 from the PC trigger."""
    n, run_s = 16384, 100e-6
    x = np.arange(16384) / 16384
    volts = np.where((x > 0.2) & (x < 0.5), 2.0, np.where((x >= 0.5) & (x < 0.8), -0.2, 0.0))
    mean = {}
    for play in (True, False):
        total = np.zeros((2, n))
        ok(raw.FDwfAnalogInReset(h), "AI reset")
        for ch in (0, 1):
            ok(raw.FDwfAnalogInChannelEnableSet(h, c_int(ch), c_int(1)), "AI enable")
            ok(raw.FDwfAnalogInChannelRangeSet(h, c_int(ch), c_double(5.0)), "AI range")
        ok(raw.FDwfAnalogInFrequencySet(h, c_double(FS)), "AI rate")
        ok(raw.FDwfAnalogInBufferSizeSet(h, c_int(n)), "AI buffer")
        ok(raw.FDwfAnalogInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC)), "AI trigger")
        ok(raw.FDwfAnalogInTriggerPositionSet(h, c_double(n / FS / 2)), "AI position")
        s = c_ubyte()

        def ai(read: int = 0) -> int:
            ok(raw.FDwfAnalogInStatus(h, c_int(read), byref(s)), "AI status")
            return s.value

        for _ in range(shots):
            arm_w2(h, volts if play else np.zeros(16384), run_s)
            ok(raw.FDwfAnalogInConfigure(h, c_int(1), c_int(1)), "AI arm")
            until(ai, api.DWF_STATE_ARMED)
            ok(raw.FDwfDeviceTriggerPC(h), "PC trigger")
            until(ai, api.DWF_STATE_DONE)
            ai(1)
            for ch in (0, 1):
                d = (c_double * n)()
                ok(raw.FDwfAnalogInStatusData(h, c_int(ch), d, c_int(n)), "AI data")
                total[ch] += np.frombuffer(d)
        mean[play] = total / shots
    diff = mean[True] - mean[False]
    t = np.arange(n) / FS * 1e6
    out = {}
    for ch in (0, 1):
        y = diff[ch]
        step = np.convolve(y, np.r_[np.ones(100), -np.ones(100)] / 100, "same")
        noise = float(np.std(step[(t > 105) & (t < 128)]))
        peaks = [float(t[(a := np.flatnonzero((t > c - 6) & (t < c + 6)))[np.argmax(abs(step[a]))]]) for c in (20, 50, 80)]
        size = [float(max(abs(step[(t > c - 6) & (t < c + 6)])) / noise) for c in (20, 50, 80)]
        out[f"CH{ch + 1}"] = {"edges_us": peaks, "over_noise": size, "noise_uV": noise * 1e6}
    return out


if __name__ == "__main__":
    with AD3(config=0) as AD3_:
        h = AD3_.hdwf
        result: dict = {"device": AD3_.info.name}
        lo, points = c_int(), {}
        for name, ch, node in (("W1 pattern", hw.W1, api.ANALOG_OUT_NODE_CARRIER), ("W1 gate", hw.W1, api.ANALOG_OUT_NODE_AM),
                               ("W2 pattern", hw.W2, api.ANALOG_OUT_NODE_CARRIER)):
            hi = c_int()
            ok(raw.FDwfAnalogOutNodeDataInfo(h, c_int(ch), c_int(node), byref(lo), byref(hi)), name)
            points[name] = hi.value
        result["points"] = points
        off = start_offset(h)
        result["dio3_after_w2_start_ns"] = {"mean": float(np.mean(off)), "min": min(off), "max": max(off)}
        result["reload"] = reload_w1(h, 46e-3)
        result["leak"] = leak(h)
        AD3_.safe_state()
    result["close_errors"] = AD3_.close_errors
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    print(json.dumps(result, indent=1))
