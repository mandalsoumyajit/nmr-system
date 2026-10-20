"""WP4's recorder on the bench AD3, through the W1 -> CH1 loopback (nothing else on the AD3).

1. scale: one single-mode buffer read both as volts (FDwfAnalogInStatusData) and as raw codes
   (StatusData16): the volts-per-code the recorder assumes (range / 65536) against the device's own.
2. long: one native record at 125/15 = 8.33 MS/s with demodulation, W1 playing a continuous sine at
   f0: the stream's accounting, and the demodulated phase across the whole record (a slip shows as
   a step; a clean stream has none).
3. triggered: repeated short records triggered by W1's start, the recorder armed first and W1
   started from Python while the native reader polls: each scan must be whole; and the tone's
   phase at the start of each scan, which the first run found NOT to repeat: the record starts a
   whole number of 8 ns ticks after W1, so it lands on a ladder of 360 * f0 / 125 MHz = 52.7 deg.
4. pc: the same with both AnalogOut and AnalogIn armed on one PC trigger, to see whether a common
   trigger makes the relative start deterministic (it does not).

    python spikes/wp4_record_bench.py [long_seconds]
"""

from __future__ import annotations

import ctypes
import json
import pathlib
import sys
import time
from ctypes import byref, c_double, c_int

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import dwf_api as api  # noqa: E402
from nmr_ad3 import record as rec  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "wp4_record_bench.json"
F0 = 18.292e6
TONE_V = 0.2


def w1(ad3: AD3, start: bool, amp: float = TONE_V) -> float:
    dwf, h = ad3.dwf, ad3.hdwf
    node = c_int(api.ANALOG_OUT_NODE_CARRIER)
    ch = c_int(0)
    api.check(dwf, dwf.FDwfAnalogOutReset(h, ch), "AO reset")
    api.check(dwf, dwf.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "AO enable")
    api.check(dwf, dwf.FDwfAnalogOutNodeFunctionSet(h, ch, node, ctypes.c_ubyte(api.FUNC_SINE)), "AO sine")
    api.check(dwf, dwf.FDwfAnalogOutNodeFrequencySet(h, ch, node, c_double(F0)), "AO frequency")
    api.check(dwf, dwf.FDwfAnalogOutNodeAmplitudeSet(h, ch, node, c_double(amp)), "AO amplitude")
    api.check(dwf, dwf.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(0.0)), "AO offset")
    api.check(dwf, dwf.FDwfAnalogOutRunSet(h, ch, c_double(0.0)), "AO continuous")
    api.check(dwf, dwf.FDwfAnalogOutRepeatSet(h, ch, c_int(0)), "AO repeat")
    api.check(dwf, dwf.FDwfAnalogOutConfigure(h, ch, c_int(int(start))), "AO configure")
    f = c_double()
    api.check(dwf, dwf.FDwfAnalogOutNodeFrequencyGet(h, ch, node, byref(f)), "AO frequency get")
    return f.value


def triggered_scans(ad3: AD3, r: rec.Recorder, n: int, pc: bool) -> dict:
    dwf, h = ad3.dwf, ad3.hdwf
    rows = []
    for _ in range(n):
        f = w1(ad3, start=False)
        if pc:
            api.check(dwf, dwf.FDwfAnalogOutTriggerSourceSet(h, c_int(0), ctypes.c_ubyte(api.TRIGSRC_PC)), "AO trigger")
            api.check(dwf, dwf.FDwfAnalogOutConfigure(h, c_int(0), c_int(1)), "AO arm")
        st = r.configure(seconds=0.2, trigger_source=api.TRIGSRC_PC if pc else api.TRIGSRC_ANALOG_OUT_1)
        d = rec.demod_for(st, f, 0.5e6)
        r.start(st, d)
        armed = r.report().state
        if pc:
            api.check(dwf, dwf.FDwfDeviceTriggerPC(h), "trigger PC")
        else:
            w1_start(ad3)
        rp = r.wait()
        iq = r.iq()
        rows.append({"armed_state": armed, "ok": rp.ok, "received": rp.received, "expected": rp.expected,
                     "phase0_deg": float(np.degrees(np.angle(iq[20:220].mean()))),
                     "phase_end_deg": float(np.degrees(np.angle(iq[-300:-100].mean()))),
                     "amp_V": float(abs(iq[20:220].mean())), "max_backlog": rp.max_backlog})
        w1_stop(ad3)
    p0 = np.array([x["phase0_deg"] for x in rows])
    tick = 360.0 * F0 / 125e6
    within = np.array([np.degrees(np.angle(np.exp(1j * np.radians(x["phase_end_deg"] - x["phase0_deg"])))) for x in rows])
    return {"scans": rows, "all_ok": all(x["ok"] for x in rows),
            "phase0_spread_deg": float(np.ptp(np.degrees(np.unwrap(np.radians(np.sort(p0)))))),
            "phase0_mod_tick_deg": sorted(round(float(v), 2) for v in np.mod(p0, tick)),
            "max_phase_change_within_scan_deg": float(np.max(np.abs(within)))}


def w1_start(ad3: AD3) -> None:
    api.check(ad3.dwf, ad3.dwf.FDwfAnalogOutConfigure(ad3.hdwf, c_int(0), c_int(1)), "AO start")


def w1_stop(ad3: AD3) -> None:
    api.check(ad3.dwf, ad3.dwf.FDwfAnalogOutConfigure(ad3.hdwf, c_int(0), c_int(0)), "AO stop")


def scale_check(ad3: AD3) -> dict:
    dwf, h = ad3.dwf, ad3.hdwf
    n = 8192
    api.check(dwf, dwf.FDwfAnalogInReset(h), "AI reset")
    api.check(dwf, dwf.FDwfAnalogInChannelEnableSet(h, c_int(0), c_int(1)), "AI enable")
    api.check(dwf, dwf.FDwfAnalogInChannelRangeSet(h, c_int(0), c_double(5.0)), "AI range")
    api.check(dwf, dwf.FDwfAnalogInFrequencySet(h, c_double(125e6 / 15)), "AI rate")
    api.check(dwf, dwf.FDwfAnalogInBufferSizeSet(h, c_int(n)), "AI buffer")
    api.check(dwf, dwf.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE)), "AI single")
    api.check(dwf, dwf.FDwfAnalogInTriggerSourceSet(h, ctypes.c_ubyte(api.TRIGSRC_NONE)), "AI trigger")
    rows = []
    for i in range(3):                              # the first buffer after configuring is stale
        api.check(dwf, dwf.FDwfAnalogInConfigure(h, c_int(1 if i == 0 else 0), c_int(1)), "AI start")
        sts = ctypes.c_ubyte()
        while True:
            api.check(dwf, dwf.FDwfAnalogInStatus(h, c_int(1), byref(sts)), "AI status")
            if sts.value == api.DWF_STATE_DONE:
                break
        v = (c_double * n)()
        r = (ctypes.c_short * n)()
        api.check(dwf, dwf.FDwfAnalogInStatusData(h, c_int(0), v, c_int(n)), "AI data")
        api.check(dwf, dwf.FDwfAnalogInStatusData16(h, c_int(0), r, c_int(0), c_int(n)), "AI data16")
        if i == 0:
            continue
        v, r = np.array(v), np.array(r, dtype=np.float64)
        a = np.column_stack([r, np.ones(n)])
        (k, off), *_ = np.linalg.lstsq(a, v, rcond=None)
        rng, o = c_double(), c_double()
        api.check(dwf, dwf.FDwfAnalogInChannelRangeGet(h, c_int(0), byref(rng)), "AI range get")
        api.check(dwf, dwf.FDwfAnalogInChannelOffsetGet(h, c_int(0), byref(o)), "AI offset get")
        rows.append({"volts_per_code_fit": k, "offset_fit_V": off, "range_V": rng.value, "offset_V": o.value,
                     "assumed_volts_per_code": rng.value / 65536, "fit_residual_mV": float(np.std(v - a @ [k, off]) * 1e3),
                     "tone_rms_V": float(np.std(v))})
    return {"rows": rows}


def phase_steps(iq: np.ndarray, block: int) -> dict:
    """The demodulated tone's phase per block of outputs: its steps between blocks and its drift."""
    nb = len(iq) // block
    z = iq[: nb * block].reshape(nb, block).mean(axis=1)
    ph = np.unwrap(np.angle(z))
    steps = np.degrees(np.abs(np.diff(ph)))
    return {"blocks": nb, "max_step_deg": float(steps.max()) if nb > 1 else 0.0,
            "drift_deg": float(np.degrees(ph[-1] - ph[0])) if nb > 1 else 0.0,
            "amp_V": float(np.abs(z).mean()), "amp_rel_spread": float(np.ptp(np.abs(z)) / np.abs(z).mean())}


def main() -> None:
    long_s = float(sys.argv[1]) if len(sys.argv) > 1 else 180.0
    out: dict = {"date": time.strftime("%Y-%m-%d"), "f0_Hz": F0, "tone_V": TONE_V}
    with AD3() as ad3:
        out["device"] = {"serial": ad3.info.serial, "dwf": ad3.info.dwf_version, "config": ad3.info.config.index}
        f_w1 = w1(ad3, start=True)
        out["w1_frequency_Hz"] = f_w1
        out["scale"] = scale_check(ad3)
        print("scale:", out["scale"]["rows"][-1])

        r = rec.Recorder(ad3, backend="native")
        # 2. one long record, W1 already running
        st = r.configure(seconds=long_s)
        d = rec.demod_for(st, f_w1, 0.5e6)
        t = time.time()
        rep = r.record(st, d, timeout_s=long_s + 30)
        wall = time.time() - t
        iq = r.iq()
        ph = phase_steps(iq, 4096)
        out["long"] = {"seconds": long_s, "fs_Hz": st.fs_hz, "decim": d.decim, "ntaps": len(d.taps),
                       "report": rep.__dict__ | {"gaps": list(rep.gaps)}, "ok": rep.ok, "wall_s": wall,
                       "iq_outputs": len(iq), "phase": ph}
        print(f"long {long_s:.0f} s: {rep.describe()}; IQ {len(iq)} outputs, phase max step {ph['max_step_deg']:.3f} deg, "
              f"drift {ph['drift_deg']:.3f} deg, amplitude {ph['amp_V'] * 1e3:.2f} mV")

        # 3. triggered by W1's start, W1 started from Python while the native reader polls
        w1_stop(ad3)
        for key, pc in (("triggered", False), ("pc_trigger", True)):
            res = triggered_scans(ad3, r, 30, pc)
            out[key] = res
            print(f"{key}: 30 scans all whole {res['all_ok']}; start phase over {res['phase0_spread_deg']:.1f} deg, "
                  f"mod one 8 ns tick: {sorted(set(round(v) for v in res['phase0_mod_tick_deg']))} deg; "
                  f"within a scan at most {res['max_phase_change_within_scan_deg']:.3f} deg")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
