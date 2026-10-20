"""S9 (docs/Preparation_Acquisition_Sequences.md section 12, PGSTE): DigitalOut as the gap's timer,
freeing W2 for the gradient set-point, on the bench AD3 (W1 -> CH1 by a cable, nothing on the
header, buffer configuration 0; only the spare lines DIO3-5 are driven).

On one PC trigger: W1 plays a short "preparation" burst at f0, and DigitalOut starts with
``FDwfDigitalOutDividerInitSet`` delaying channels by tau:
  DIO3  the marker: 0 for one 10 us bit, then 1 for two -- rises at tau + 10 us;
  DIO4  a delayed periodic channel, 1/0 at 10 us bits from tau (what does it drive before tau?);
  DIO5  the same pattern with no delay, the control.
DigitalIn records the lines from the PC trigger, and its trigger detector watches for DIO3 rising.
As soon as W1's first burst is done the host reloads W1 with a second burst armed on that detector
(trigsrcDetectorDigitalIn).  CH1 records from the PC trigger: the second burst's start against the
first gives the detector's latency on an 8 ns grid; for each tau, 10 repetitions.

    python spikes/s9_do_timer_bench.py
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

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "s9_do_timer_bench.json"
F0 = 18.292e6
BURST_S = 10e-6
TRIG_DETECTOR_DI = 3                # trigsrcDetectorDigitalIn
BIT_TICKS = 1250                    # 10 us bits on the 125 MHz DigitalOut clock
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


def digital_out(h, tau: float, fclk: float) -> int:
    """DIO3-5 as above, armed on the PC trigger; returns the delay in clock ticks."""
    init = int(round(tau * fclk))
    raw.FDwfDigitalOutReset(h)
    for dio, bits, delay in ((3, [0, 1, 1, 0], init), (4, [1, 0], init), (5, [1, 0], 0)):
        c = c_int(dio)
        raw.FDwfDigitalOutEnableSet(h, c, c_int(1))
        raw.FDwfDigitalOutTypeSet(h, c, c_int(api.DIGITAL_OUT_TYPE_CUSTOM))
        raw.FDwfDigitalOutIdleSet(h, c, c_int(api.DIGITAL_OUT_IDLE_LOW))
        raw.FDwfDigitalOutDividerSet(h, c, c_uint(BIT_TICKS))
        api.check(raw, raw.FDwfDigitalOutDividerInitSet(h, c, c_uint(delay)), f"DIO{dio} divider init")
        packed = sum(b << i for i, b in enumerate(bits))
        raw.FDwfDigitalOutDataSet(h, c, (c_ubyte * 1)(packed), c_uint(len(bits)))
        if dio == 3:
            raw.FDwfDigitalOutRepetitionSet(h, c, c_uint(1))        # once, then hold the FIRST bit (0)
    raw.FDwfDigitalOutRunSet(h, c_double(tau + 1e-3))
    raw.FDwfDigitalOutRepeatSet(h, c_uint(1))
    raw.FDwfDigitalOutTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC))
    api.check(raw, raw.FDwfDigitalOutConfigure(h, c_int(1)), "DO arm")
    return init


def digital_in(h, span_s: float) -> tuple[int, float]:
    """DigitalIn records from the PC trigger, and its detector looks for DIO3 rising."""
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
    api.check(raw, raw.FDwfDigitalInTriggerSet(h, c_uint(0), c_uint(0), c_uint(1 << 3), c_uint(0)), "DI detector")
    raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1))
    return n, div / 125e6


def bursts(v: np.ndarray, fs: float) -> list[float]:
    a = np.abs(v) > 0.1
    idx = np.flatnonzero(a)
    if not len(idx):
        return []
    starts = [idx[0]] + [j for i, j in zip(idx[:-1], idx[1:]) if j - i > 200]
    return [s / fs for s in starts]


def edges(x: np.ndarray, dt: float) -> dict:
    d = np.diff(x.astype(np.int8))
    return {"initial": int(x[0]), "first_rise_s": float((np.flatnonzero(d == 1)[0] + 1) * dt) if (d == 1).any() else None,
            "first_fall_s": float((np.flatnonzero(d == -1)[0] + 1) * dt) if (d == -1).any() else None}


def one(ad3: AD3, r: rec.Recorder, tau: float, fclk: float) -> dict:
    h = ad3.hdwf
    st = r.configure(seconds=tau + 3e-3, divider=15, channels=(0,), trigger_source=api.TRIGSRC_PC)
    burst(h, api.TRIGSRC_PC)
    init = digital_out(h, tau, fclk)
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
    while True:
        raw.FDwfAnalogOutStatus(h, c_int(0), byref(sts))
        if sts.value == api.DWF_STATE_DONE:
            break
    burst(h, TRIG_DETECTOR_DI)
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
    raw.FDwfDigitalOutReset(h)
    raw.FDwfDigitalOutConfigure(h, c_int(0))
    ad3.safe_state()
    b = bursts(v, st.fs_hz)
    words = np.frombuffer(bytes(data), dtype=np.uint16)
    lines = {f"dio{k}": edges((words >> k) & 1, dt_di) for k in (3, 4, 5)}
    return {"tau_s": tau, "init_ticks": init, "bursts_s": b, "gap_s": (b[1] - b[0]) if len(b) >= 2 else None,
            "di_sample_s": dt_di, "lines": lines, "host_trigger_to_armed_s": t_armed - t_trig, "stream_ok": rep.ok}


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "runs": []}
    with AD3(config=0) as ad3:
        h = ad3.hdwf
        hz, dmin, dmax = c_double(), c_uint(), c_uint()
        raw.FDwfDigitalOutInternalClockInfo(h, byref(hz))
        raw.FDwfDigitalOutDividerInfo(h, c_int(3), byref(dmin), byref(dmax))
        fclk = hz.value
        out.update({"do_clock_hz": fclk, "do_divider_max": dmax.value})
        print(f"DigitalOut clock {fclk / 1e6:.1f} MHz, divider up to {dmax.value} ({dmax.value / fclk:.1f} s as a start delay)")
        r = rec.Recorder(ad3)
        for tau in (50e-3, 20e-3, 6e-3, 3e-3):
            rows = [one(ad3, r, tau, fclk) for _ in range(10)]
            gaps = np.array([x["gap_s"] for x in rows if x["gap_s"] is not None])
            # the marker rises one bit after its delay: the second burst's lag on that edge
            lag = gaps - (tau + BIT_TICKS / fclk) if len(gaps) else np.array([np.nan])
            l3 = [x["lines"]["dio3"]["first_rise_s"] for x in rows]
            l4 = [x["lines"]["dio4"] for x in rows]
            l5 = [x["lines"]["dio5"] for x in rows]
            s = {"tau_s": tau, "second_burst": f"{len(gaps)}/10", "lag_on_marker_us": (lag * 1e6).round(4).tolist(),
                 "rows": rows}
            out["runs"].append(s)
            print(f"tau {tau * 1e3:5.1f} ms: second burst {len(gaps)}/10, lag on the marker edge "
                  f"{np.mean(lag) * 1e9:7.1f} ns (spread {np.ptp(lag) * 1e9:5.1f} ns); DIO3 rise at "
                  f"{np.mean([x for x in l3 if x]) * 1e3 if any(l3) else float('nan'):.4f} ms; "
                  f"DIO4 starts {l4[0]['initial']} then rises {l4[0]['first_rise_s']} falls {l4[0]['first_fall_s']}; "
                  f"DIO5 starts {l5[0]['initial']} falls {l5[0]['first_fall_s']}; "
                  f"host armed {min(x['host_trigger_to_armed_s'] for x in rows) * 1e3:.2f}-"
                  f"{max(x['host_trigger_to_armed_s'] for x in rows) * 1e3:.2f} ms")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
