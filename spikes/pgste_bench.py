"""PGSTE-CPMG (docs/Preparation_Acquisition_Sequences.md, item 3) on the bench AD3: W1 -> CH1 by a
cable, NOTHING on the header (GRAD_EN toggles; with the AFE attached it would drive the gradient),
buffer configuration 0.

1. lines: one PGSTE scan with DigitalIn recording DIO0/3/8/9/10 from the PC trigger (its detector
   still set on DIO3, as the scan needs it): the two lobes Delta apart on either side of the gap, the
   switch held in TX (CS high, TR_GATE clamped) through the preparation and the storage, the marker,
   and the T/R frames from the gap's end; CH1, recorded from the PC trigger too, shows 90_1, 90_2 and
   the acquisition's 90_3 on one time axis (90_1 to 90_3 must be Delta).
2. sweep: run_pgste over five currents with synthetic echoes that fall by exp(-b D), D = 2.3e-9 m^2/s,
   half the magnetization stored and T1 = 250 ms recovering in the storage (which the four-step
   cycle must cancel): the fitted D, the pulse check at every point, and the reload times.

    python spikes/pgste_bench.py
"""

from __future__ import annotations

import ctypes
import json
import pathlib
import sys
import time
from ctypes import byref, c_int, c_ubyte, c_uint

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import cpmg, prep  # noqa: E402
from nmr_ad3 import dwf_api as api  # noqa: E402
from nmr_ad3 import hardware as hw  # noqa: E402
from nmr_ad3 import record as rec  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "pgste_bench.json"
LOBES = cpmg.GradientLobes(current_a=4.0, delta_s=1e-3, start_s=0.6e-3)
TAU_MIX = 0.05
P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=50e-3, n_echoes=200,
                    n_scans=8, phase_cycle="pap", ste_periods=20, repetition_s=0.3, max_retries=4)
CURRENTS = [0.0, 1.0, 2.0, 3.0, 4.0]


def capture_lines(ad3: AD3, seq: cpmg.CPMGSequence, seg: prep.PGSTESegment) -> dict:
    raw = ctypes.cdll.dwf
    h = ad3.hdwf
    nb = c_int()
    raw.FDwfDigitalInBufferSizeInfo(h, byref(nb))
    n = nb.value
    span = seg.big_delta_s + 5e-3
    div = int(np.ceil(span * 125e6 / n))
    sts = c_ubyte()
    r = rec.Recorder(ad3)
    step = seq.steps[0]
    try:
        st = r.configure(seconds=span, divider=15, channels=(0,), trigger_source=api.TRIGSRC_PC)
        seg.arm_lines(ad3, seq)
        raw.FDwfDigitalInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE))      # the detector stays set
        raw.FDwfDigitalInDividerSet(h, c_uint(div))
        raw.FDwfDigitalInSampleFormatSet(h, c_int(16))
        raw.FDwfDigitalInBufferSizeSet(h, c_int(n))
        raw.FDwfDigitalInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC))
        raw.FDwfDigitalInTriggerPositionSet(h, c_uint(n))
        raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1))
        seg.arm(ad3, 0)
        payload = cpmg.w1_arrays(seq.carrier(step), seq.gate_for(step))
        r.start(st)
        for _ in range(50):
            raw.FDwfDigitalInStatus(h, c_int(0), byref(sts))
            if sts.value == api.DWF_STATE_ARMED:
                break
            time.sleep(0.002)
        t0 = time.perf_counter()
        raw.FDwfDeviceTriggerPC(h)
        while True:
            raw.FDwfAnalogOutStatus(h, c_int(0), byref(sts))
            if sts.value == api.DWF_STATE_DONE:
                break
        cpmg.load_w1(ad3, *payload, seq.run_s, P.tx_amplitude_v, seq.fs, seg.trigger)
        reload_s = time.perf_counter() - t0
        rep = r.wait(check=False)
        for _ in range(500):
            raw.FDwfDigitalInStatus(h, c_int(1), byref(sts))
            if sts.value == api.DWF_STATE_DONE:
                break
            time.sleep(0.002)
        data = (ctypes.c_uint16 * n)()
        raw.FDwfDigitalInStatusData(h, data, c_int(2 * n))
        v = r.raw(0)
        time.sleep(seq.run_s + 0.05)
    finally:
        ad3.safe_state()
    after = ad3.status().dio_levels
    x = np.frombuffer(bytes(data), dtype=np.uint16)
    dt = div / 125e6
    out = {"sample_s": dt, "span_s": n * dt, "after": after, "reload_s": reload_s, "stream_ok": rep.ok}
    for name, dio in (("AD3_GRAD_EN", 8), ("AD3_IDLE_CLAMP", 9), ("AD3_TR_GATE", 10), ("AD3_SPI_CS", 0),
                      ("MARKER", prep.MARKER_DIO)):
        b = ((x >> dio) & 1).astype(np.int8)
        e = np.flatnonzero(np.diff(b)) + 1
        out[name] = {"first": int(b[0]), "n_edges": int(len(e)), "edges_s": [float(i * dt) for i in e[:6]]}
        k = int(seg.big_delta_s / dt) - 2
        out[name]["held_before_gap_end"] = int(b[1:k].min()) if b[1:k].min() == b[1:k].max() else None
    out["programmed_lobes_s"] = [[a, a + seg.lobes.delta_s] for a, _ in seg.lobes.lobes_s]
    en = out["AD3_GRAD_EN"]["edges_s"]
    if len(en) >= 4:
        out["lobe_edge_error_s"] = [en[i] - out["programmed_lobes_s"][i // 2][i % 2] for i in range(4)]
    # CH1 from the PC trigger: the start of each RF burst (gaps over 20 us split them)
    idx = np.flatnonzero(np.abs(v) > 0.05)
    starts = [int(idx[0])] + [int(j) for i, j in zip(idx[:-1], idx[1:]) if j - i > 20e-6 * st.fs_hz] if len(idx) else []
    rf = [k / st.fs_hz for k in starts]
    out["rf_bursts_s"] = rf[:4]
    if len(rf) >= 3:
        out["rf_90_1_to_90_2_s"] = rf[1] - rf[0]
        out["rf_90_1_to_90_3_s"] = rf[2] - rf[0]
        out["rf_delta_error_ns"] = (rf[2] - rf[0] - seg.big_delta_s) * 1e9
    return out


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "lobes": LOBES.__dict__, "tau_mix_s": TAU_MIX}
    with AD3(config=0) as ad3:
        seq = cpmg.compile_cpmg(P, cpmg.read_limits(ad3))
        seg = prep.compile_pgste(prep.Preparation("pgste", TAU_MIX, gradient=LOBES), seq)
        out["segment"] = {"big_delta_s": seg.big_delta_s, "tau1_s": seg.tau1_s, "tau_mix_s": seg.tau_mix_s,
                          "b_s_per_m2": seg.lobes.b_s_per_m2, "lobes_s": seg.lobes.lobes_s,
                          "cycle_check_ok": all(c.ok for c in seg.cycle_check(seq))}
        print("1. lines")
        L = out["lines"] = capture_lines(ad3, seq, seg)
        print(f"   GRAD_EN edges {[round(e * 1e3, 3) for e in L['AD3_GRAD_EN']['edges_s']]} ms (programmed "
              f"{[[round(a * 1e3, 3), round(b * 1e3, 3)] for a, b in L['programmed_lobes_s']]}); "
              f"held before the gap's end: TR_GATE {L['AD3_TR_GATE']['held_before_gap_end']}, CS "
              f"{L['AD3_SPI_CS']['held_before_gap_end']}; marker rises {L['MARKER']['edges_s'][:1]} s "
              f"(Delta {seg.big_delta_s:.6f}); TR_GATE first edge after "
              f"{[round(e * 1e3, 4) for e in L['AD3_TR_GATE']['edges_s'][:2]]} ms; RF bursts "
              f"{[round(x * 1e3, 4) for x in L['rf_bursts_s']]} ms: 90_1 to 90_3 off Delta by "
              f"{L.get('rf_delta_error_ns', float('nan')):.0f} ns; "
              f"reload {L['reload_s'] * 1e3:.2f} ms; after {L['after']}")
        print("2. sweep")
        res = prep.run_pgste(ad3, P, LOBES, CURRENTS, TAU_MIX, synthetic_d_m2_s=2.3e-9, synthetic_t1_s=0.25)
    reload = [r for pt in res.points for r in pt.reload_s if r is not None]
    rows = [c for pt in res.points for c in pt.pulse_checks]
    errs = [row.centre_err_s for c in rows for row in c.rows] if rows and hasattr(rows[0], "rows") else []
    out["sweep"] = {"b_s_per_m2": res.b_s_per_m2.tolist(), "signal_v": res.signal_v.tolist(),
                    "signal_err_v": res.signal_err_v.tolist(), "d_m2_s": res.d_m2_s, "d_err_m2_s": res.d_err_m2_s,
                    "s0_v": res.s0_v, "attempts": [pt.attempts for pt in res.points],
                    "pulse_check_ok": [all(c.ok for c in pt.pulse_checks) for pt in res.points],
                    "pulse_centre_err_ns": [round(e * 1e9, 1) for e in errs][:40],
                    "reload_ms": {"min": min(reload) * 1e3, "median": float(np.median(reload)) * 1e3,
                                  "max": max(reload) * 1e3, "n": len(reload)},
                    "describe": res.describe()}
    S = out["sweep"]
    print(res.describe())
    print(f"   S {np.round(res.signal_v * 1e3, 3).tolist()} mV; attempts {S['attempts']}; pulse checks "
          f"{S['pulse_check_ok']}; W1 re-armed {S['reload_ms']['min']:.2f}-{S['reload_ms']['max']:.2f} ms after the "
          f"trigger; pulse centre errors (ns) {S['pulse_centre_err_ns'][:12]}")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
