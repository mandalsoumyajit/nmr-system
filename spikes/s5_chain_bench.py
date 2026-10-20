"""S5 (docs/Preparation_Acquisition_Sequences.md section 7): a device-timed gap between two
segments, on the bench AD3 (W1 -> CH1 by a cable, nothing on the header, buffer configuration 0).

On one PC trigger: W1 plays a short "preparation" burst at f0, and W2 starts waiting tau
(``FDwfAnalogOutWaitSet``, a DC 0 V run after the wait).  As soon as W1's burst is done the host
reloads W1 with a second burst armed on ``trigsrcAnalogOut2``, and DigitalOut with a marker pulse on
DIO3 (no AFE line) armed the same way.  CH1 and DigitalIn record from the PC trigger, so the record
shows the time from the first burst to the second, and DigitalIn the marker's.  For each tau, 10
repetitions: the gap against tau, its scatter, how long the host took to reload W1 (the shortest
gap this can make), and any second burst that never came.

    python spikes/s5_chain_bench.py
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
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import dwf_api as api  # noqa: E402
from nmr_ad3 import record as rec  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "s5_chain_bench.json"
F0 = 18.292e6
BURST_S = 10e-6
TRIG_AO2 = 8                        # trigsrcAnalogOut2
raw = ctypes.cdll.dwf


def burst(h, trigger: int) -> None:
    ch, car = c_int(0), c_int(api.ANALOG_OUT_NODE_CARRIER)
    raw.FDwfAnalogOutReset(h, ch)
    raw.FDwfAnalogOutNodeEnableSet(h, ch, car, c_int(1))
    raw.FDwfAnalogOutNodeFunctionSet(h, ch, car, c_ubyte(api.FUNC_SINE))
    raw.FDwfAnalogOutNodeFrequencySet(h, ch, car, c_double(F0))
    raw.FDwfAnalogOutNodeAmplitudeSet(h, ch, car, c_double(0.4))
    raw.FDwfAnalogOutNodeOffsetSet(h, ch, car, c_double(0.0))
    raw.FDwfAnalogOutRunSet(h, ch, c_double(BURST_S))
    raw.FDwfAnalogOutRepeatSet(h, ch, c_int(1))
    raw.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET))
    raw.FDwfAnalogOutTriggerSourceSet(h, ch, c_ubyte(trigger))
    api.check(raw, raw.FDwfAnalogOutConfigure(h, ch, c_int(1)), "W1 arm")


def timer(h, tau: float) -> None:
    ch, car = c_int(1), c_int(api.ANALOG_OUT_NODE_CARRIER)
    raw.FDwfAnalogOutReset(h, ch)
    raw.FDwfAnalogOutNodeEnableSet(h, ch, car, c_int(1))
    raw.FDwfAnalogOutNodeFunctionSet(h, ch, car, c_ubyte(api.FUNC_DC))
    raw.FDwfAnalogOutNodeOffsetSet(h, ch, car, c_double(0.0))
    raw.FDwfAnalogOutWaitSet(h, ch, c_double(tau))
    raw.FDwfAnalogOutRunSet(h, ch, c_double(1e-3))
    raw.FDwfAnalogOutRepeatSet(h, ch, c_int(1))
    raw.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET))
    raw.FDwfAnalogOutTriggerSourceSet(h, ch, c_ubyte(api.TRIGSRC_PC))
    api.check(raw, raw.FDwfAnalogOutConfigure(h, ch, c_int(1)), "W2 arm")


def marker(h) -> None:
    """DigitalOut: DIO3 high for 20 us at its start, armed on W2's start."""
    raw.FDwfDigitalOutReset(h)
    raw.FDwfDigitalOutEnableSet(h, c_int(3), c_int(1))
    raw.FDwfDigitalOutTypeSet(h, c_int(3), c_int(api.DIGITAL_OUT_TYPE_CUSTOM))
    raw.FDwfDigitalOutIdleSet(h, c_int(3), c_int(api.DIGITAL_OUT_IDLE_LOW))
    raw.FDwfDigitalOutDividerSet(h, c_int(3), c_uint(1250))             # 10 us bits
    raw.FDwfDigitalOutDataSet(h, c_int(3), (c_ubyte * 1)(0x03), c_uint(8))
    raw.FDwfDigitalOutRunSet(h, c_double(80e-6))
    raw.FDwfDigitalOutRepeatSet(h, c_uint(1))
    raw.FDwfDigitalOutTriggerSourceSet(h, c_ubyte(TRIG_AO2))
    api.check(raw, raw.FDwfDigitalOutConfigure(h, c_int(1)), "DO arm")


def digital_in(h, span_s: float) -> tuple[int, float]:
    nb = c_int()
    raw.FDwfDigitalInBufferSizeInfo(h, byref(nb))
    n = nb.value
    div = max(1, int(np.ceil(span_s * 125e6 / n)))
    raw.FDwfDigitalInReset(h)
    raw.FDwfDigitalInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE))
    raw.FDwfDigitalInDividerSet(h, c_uint(div))
    raw.FDwfDigitalInSampleFormatSet(h, c_int(16))
    raw.FDwfDigitalInBufferSizeSet(h, c_int(n))
    raw.FDwfDigitalInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC))
    raw.FDwfDigitalInTriggerPositionSet(h, c_uint(n))
    raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1))
    return n, div / 125e6


def bursts(v: np.ndarray, fs: float) -> list[float]:
    """Start times of the bursts in a raw CH1 record."""
    a = np.abs(v) > 0.1
    idx = np.flatnonzero(a)
    if not len(idx):
        return []
    starts = [idx[0]] + [j for i, j in zip(idx[:-1], idx[1:]) if j - i > 200]
    return [s / fs for s in starts]


def one(ad3: AD3, r: rec.Recorder, tau: float) -> dict:
    h = ad3.hdwf
    st = r.configure(seconds=tau + 3e-3, divider=15, channels=(0,), trigger_source=api.TRIGSRC_PC)
    burst(h, api.TRIGSRC_PC)
    timer(h, tau)
    n_di, dt_di = digital_in(h, tau + 3e-3)
    r.start(st)
    sts = c_ubyte()
    for _ in range(50):
        raw.FDwfDigitalInStatus(h, c_int(0), byref(sts))
        if sts.value == api.DWF_STATE_ARMED:
            break
        time.sleep(0.001)
    t_trig = time.perf_counter()
    raw.FDwfDeviceTriggerPC(h)
    while True:                                     # W1's first burst done
        raw.FDwfAnalogOutStatus(h, c_int(0), byref(sts))
        if sts.value == api.DWF_STATE_DONE:
            break
    t_done = time.perf_counter()
    burst(h, TRIG_AO2)
    marker(h)
    t_armed = time.perf_counter()
    rep = r.wait(check=False)
    for _ in range(500):
        raw.FDwfDigitalInStatus(h, c_int(1), byref(sts))
        if sts.value == api.DWF_STATE_DONE:
            break
        time.sleep(0.001)
    data = (ctypes.c_uint16 * n_di)()
    raw.FDwfDigitalInStatusData(h, data, c_int(2 * n_di))
    v = r.raw(0)
    ad3.safe_state()
    b = bursts(v, st.fs_hz)
    x = (np.frombuffer(bytes(data), dtype=np.uint16) >> 3) & 1
    m = np.flatnonzero(np.diff(x.astype(np.int8)) == 1)
    return {"tau_s": tau, "bursts_s": b, "gap_s": (b[1] - b[0]) if len(b) >= 2 else None,
            "marker_s": float((m[0] + 1) * dt_di) if len(m) else None, "di_sample_s": dt_di,
            "host_after_trigger_to_w1_done_s": t_done - t_trig, "host_reload_s": t_armed - t_done,
            "host_trigger_to_armed_s": t_armed - t_trig, "stream_ok": rep.ok}


def main() -> None:
    out = {"date": time.strftime("%Y-%m-%d %H:%M"), "runs": []}
    with AD3(config=0) as ad3:
        r = rec.Recorder(ad3)
        for tau in (50e-3, 20e-3, 10e-3, 5e-3, 3e-3, 2e-3):
            rows = [one(ad3, r, tau) for _ in range(10)]
            gaps = [x["gap_s"] for x in rows if x["gap_s"] is not None]
            marks = [x["marker_s"] for x in rows if x["marker_s"] is not None]
            reload = [x["host_trigger_to_armed_s"] for x in rows]
            s = {"tau_s": tau, "second_burst": f"{len(gaps)}/10",
                 "gap_minus_tau_us": [round((g - tau) * 1e6, 3) for g in gaps],
                 "marker_minus_tau_us": [round((mk - tau) * 1e6, 1) for mk in marks],
                 "host_trigger_to_armed_ms": [round(x * 1e3, 2) for x in reload], "rows": rows}
            out["runs"].append(s)
            g = np.array(gaps) - tau if gaps else np.array([np.nan])
            print(f"tau {tau * 1e3:5.1f} ms: second burst {len(gaps)}/10; gap - tau {np.mean(g) * 1e6:8.3f} us "
                  f"(spread {np.ptp(g) * 1e9:6.1f} ns); marker - tau {np.mean(np.array(marks) - tau) * 1e6 if marks else float('nan'):7.1f} us; "
                  f"host armed {min(reload) * 1e3:.2f}-{max(reload) * 1e3:.2f} ms after the trigger")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
