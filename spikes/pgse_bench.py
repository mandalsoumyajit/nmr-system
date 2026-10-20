"""PGSE-CPMG (docs/Preparation_Acquisition_Sequences.md, item 2) on the bench AD3: W1 -> CH1 by a
cable, NOTHING on the header (GRAD_EN toggles; with the AFE attached it would drive the gradient),
buffer configuration 0.

1. lines: DigitalIn captures DIO0/8/9/10 at 5 us from the PC trigger during one PGSE scan: GRAD_EN
   and IDLE_CLAMP on the real pins (DigitalIO released them), their edges against the compiled
   lobes, nothing after the second lobe, the T/R frames still running, everything safe after.
2. w2: W2's set-point read back on its on-device loopback (AnalogIn channel 5).
3. sweep: run_pgse over five currents with synthetic echoes that fall by exp(-b D), D = 2.3e-9 m^2/s
   (water at 25 C): the fitted D, and the pulse check at every point.

    python spikes/pgse_bench.py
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
from nmr_ad3 import cpmg  # noqa: E402
from nmr_ad3 import dwf_api as api  # noqa: E402
from nmr_ad3 import hardware as hw  # noqa: E402
from nmr_ad3 import record as rec  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "pgse_bench.json"
LOBES = cpmg.GradientLobes(current_a=4.0, delta_s=2e-3, start_s=0.6e-3)
BASE = dict(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=50e-3, repetition_s=0.5,
            n_echoes=300, n_scans=4, phase_cycle="pap", hahn_periods=160, gradient=LOBES,
            synthetic_diffusion_m2_s=2.3e-9, max_retries=4)


def capture_lines(ad3: AD3, seq: cpmg.CPMGSequence) -> dict:
    raw = ctypes.cdll.dwf
    h = ad3.hdwf
    nb = c_int()
    raw.FDwfDigitalInBufferSizeInfo(h, byref(nb))
    n = nb.value
    div = 625
    sts = c_ubyte()
    try:
        cpmg.program_w2(ad3, seq)
        cpmg.program_w1(ad3, seq, seq.steps[0])
        cpmg.program_tr(ad3, seq)
        armed = ad3.status().dio_levels
        raw.FDwfDigitalInReset(h)
        raw.FDwfDigitalInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE))
        raw.FDwfDigitalInDividerSet(h, c_uint(div))
        raw.FDwfDigitalInSampleFormatSet(h, c_int(16))
        raw.FDwfDigitalInBufferSizeSet(h, c_int(n))
        raw.FDwfDigitalInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC))
        raw.FDwfDigitalInTriggerPositionSet(h, c_uint(n))
        raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1))
        for _ in range(50):
            raw.FDwfDigitalInStatus(h, c_int(0), byref(sts))
            if sts.value == api.DWF_STATE_ARMED:
                break
            time.sleep(0.002)
        raw.FDwfDeviceTriggerPC(h)
        for _ in range(500):
            raw.FDwfDigitalInStatus(h, c_int(1), byref(sts))
            if sts.value == api.DWF_STATE_DONE:
                break
            time.sleep(0.002)
        data = (ctypes.c_uint16 * n)()
        raw.FDwfDigitalInStatusData(h, data, c_int(2 * n))
        time.sleep(seq.run_s + 0.05)
    finally:
        ad3.safe_state()
    after = ad3.status().dio_levels
    x = np.frombuffer(bytes(data), dtype=np.uint16)
    dt = div / 125e6
    out = {"sample_s": dt, "span_s": n * dt, "armed": armed, "after": after, "state": int(sts.value)}
    for name in ("AD3_GRAD_EN", "AD3_IDLE_CLAMP", "AD3_TR_GATE", "AD3_SPI_CS"):
        b = ((x >> hw.DIO_BY_NAME[name].dio) & 1).astype(np.int8)
        e = np.flatnonzero(np.diff(b)) + 1
        out[name] = {"first": int(b[0]), "n_edges": int(len(e)), "edges_s": [float(i * dt) for i in e[:12]]}
    g = seq.grad
    out["programmed_lobes_s"] = [[a, a + g.delta_s] for a, _ in g.lobes_s]
    en = out["AD3_GRAD_EN"]["edges_s"]
    if len(en) >= 4:
        out["lobe_edge_error_s"] = [en[i] - out["programmed_lobes_s"][i // 2][i % 2] for i in range(4)]
    return out


def w2_readback(ad3: AD3, seq: cpmg.CPMGSequence) -> dict:
    try:
        cpmg.program_w2(ad3, seq)
        r = rec.Recorder(ad3)
        st = r.configure(seconds=0.01, divider=125, channels=(5,))
        r.start(st)
        r.wait()
        v = r.raw(5)
    finally:
        ad3.safe_state()
    return {"programmed_v": seq.grad.w2_v, "loopback_mean_v": float(v.mean()), "loopback_std_v": float(v.std()),
            "current_a_at_0.90_A_per_V": float(v.mean()) * hw.GRAD_A_PER_V}


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "lobes": LOBES.__dict__}
    with AD3(config=0) as ad3:
        seq = cpmg.compile_cpmg(cpmg.CPMGParams(**BASE), cpmg.read_limits(ad3))
        out["sequence"] = seq.summary()
        print("1. lines")
        out["lines"] = capture_lines(ad3, seq)
        L = out["lines"]
        print(f"   GRAD_EN edges {[round(e * 1e3, 3) for e in L['AD3_GRAD_EN']['edges_s']]} ms (programmed "
              f"{[[round(a * 1e3, 3), round(b * 1e3, 3)] for a, b in L['programmed_lobes_s']]}); IDLE_CLAMP first "
              f"{L['AD3_IDLE_CLAMP']['first']}, edges {[round(e * 1e3, 3) for e in L['AD3_IDLE_CLAMP']['edges_s']]} ms; "
              f"TR_GATE {L['AD3_TR_GATE']['n_edges']} edges; armed {L['armed']}; after {L['after']}")
        print("2. w2")
        out["w2"] = w2_readback(ad3, seq)
        print(f"   {out['w2']}")
        print("3. sweep")
        res = cpmg.run_pgse(ad3, cpmg.CPMGParams(**BASE), [0.0, 1.5, 2.5, 3.5, 4.4])
        out["sweep"] = {"currents_a": res.currents_a.tolist(), "b_s_per_m2": res.b_s_per_m2.tolist(),
                        "signal_v": res.signal_v.tolist(), "signal_err_v": res.signal_err_v.tolist(),
                        "d_m2_s": res.d_m2_s, "d_err_m2_s": res.d_err_m2_s, "d_programmed_m2_s": 2.3e-9,
                        "s0_v": res.s0_v, "fit_error": res.fit_error,
                        "t2_fits_s": [pt.fit.t_s if pt.fit else None for pt in res.points],
                        "pulse_check_ok": [all(c.ok for c in pt.pulse_checks) for pt in res.points],
                        "attempts": [pt.attempts for pt in res.points]}
        print("   " + res.describe().replace("\n", "\n   "))
        print("   b", [f"{b:.3g}" for b in res.b_s_per_m2], "S", [round(s * 1e3, 2) for s in res.signal_v])
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
