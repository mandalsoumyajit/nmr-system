"""2D experiments (docs/Preparation_Acquisition_Sequences.md section 14) on the bench AD3: W1 -> CH1
by a cable, NOTHING on the header (GRAD_EN toggles), buffer configuration 0.

Each is a preparation swept over its timing, a CPMG train at every point, stacked into a 2D dataset
and inverted with MRSpinDynamics (set SPIN_DYNAMICS_SRC to .../PythonSpinDynamics/src if it is not
installed).  W1 plays the echoes a two-pool sample would give (``SyntheticSample.two_pools``: 60 %
T1 60 ms, T2 15 ms, D 2.3e-9; 40 % T1 300 ms, T2 60 ms, D 0.3e-9), so each map has a known answer.

  t1t2    inversion recovery, tau from 8 ms to 1.5 s (12 points), 800 echoes
  pgse    PGSE-CPMG, the lobes' length delta from 0 to 6 ms at 4.49 A (Delta = tau1 = 9.2 ms)
  pgste   PGSTE-CPMG, delta from 0 to 2 ms at 4.0 A (tau1 3.9 ms, storage 50 ms: Delta 53.9 ms)

    python spikes/twod_bench.py [t1t2 pgse pgste]
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import cpmg, twod  # noqa: E402

RES = pathlib.Path(__file__).resolve().parent.parent / "results"
S = twod.SyntheticSample.two_pools()
BASE = dict(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, phase_cycle="pap", max_retries=4)


def experiments(ad3: AD3) -> dict:
    return {
        "t1t2": lambda: twod.run_t1t2(ad3, cpmg.CPMGParams(n_echoes=800, n_scans=4, repetition_s=1.8, **BASE),
                                      list(np.geomspace(8e-3, 1.5, 12)), sample=S),
        "pgse": lambda: twod.run_dt2(ad3, cpmg.CPMGParams(n_echoes=800, n_scans=4, hahn_periods=70, repetition_s=1.3, **BASE),
                                     cpmg.GradientLobes(current_a=4.49, delta_s=6e-3, start_s=0.6e-3),
                                     [0.0, 0.5e-3, 1e-3, 1.5e-3, 2e-3, 2.5e-3, 3e-3, 4e-3, 5e-3, 6e-3], sample=S),
        "pgste": lambda: twod.run_dt2(ad3, cpmg.CPMGParams(n_echoes=800, n_scans=8, ste_periods=30, repetition_s=0.5, **BASE),
                                      cpmg.GradientLobes(current_a=4.0, delta_s=2e-3, start_s=0.6e-3),
                                      [0.0, 0.4e-3, 0.6e-3, 0.8e-3, 1.0e-3, 1.2e-3, 1.4e-3, 1.7e-3, 2.0e-3],
                                      method="pgste", tau_s=0.05, sample=S),
    }


def expected(name: str, ds: twod.Dataset2D) -> list[dict]:
    """Each pool's position and share as the map should show it (PGSTE weights each by its T1 decay
    over the storage)."""
    w = [c.fraction * (np.exp(-ds.meta["tau_mix_s"] / c.t1_s) if name == "pgste" else 1.0) for c in S.components]
    return [{"x1": c.t1_s if name == "t1t2" else c.d_m2_s, "t2_s": c.t2_s, "fraction": wi / sum(w)}
            for c, wi in zip(S.components, w)]


def main() -> None:
    which = sys.argv[1:] or ["t1t2", "pgse", "pgste"]
    out_path = RES / "twod_bench.json"
    out = json.loads(out_path.read_text()) if out_path.exists() else {}
    with AD3(config=0) as ad3:
        ex = experiments(ad3)
        for name in which:
            t0 = time.time()
            ds = ex[name]()
            took = time.time() - t0
            ds.save(str(RES / f"twod_{name}.npz"))
            t1 = time.time()
            m = ds.invert(30, 30)
            inv_s = time.time() - t1
            twod.plot_map(m, str(RES / f"twod_{name}.png"), f"{ds.experiment}, bench AD3 (synthetic two-pool sample)", S)
            reload = [r for pt in ds.points for r in pt.reload_s if r is not None]
            out[name] = {
                "date": time.strftime("%Y-%m-%d %H:%M"), "experiment": ds.experiment, "shape": list(ds.signal_v.shape),
                "indirect": ds.indirect.tolist(), "setting": ds.setting.tolist(), "setting_name": ds.setting_name,
                "noise_uv": ds.sigma_v * 1e6, "acquire_s": took, "invert_s": inv_s,
                "strength": m.strength, "residual_vs_noise": m.chi2,
                "peaks": [p.__dict__ for p in m.peaks], "expected": expected(name, ds),
                "attempts": [pt.attempts for pt in ds.points],
                "pulse_check_ok": all(c.ok for pt in ds.points for c in pt.pulse_checks),
                "reload_ms": [min(reload) * 1e3, max(reload) * 1e3] if reload else None, "meta": ds.meta,
            }
            print(ds.describe(), f"[{took:.0f} s]")
            print(m.describe(), f"[inverted in {inv_s:.1f} s]")
            print("  expected", [f"{e['fraction'] * 100:.1f} % at {e['x1']:.3g}, T2 {e['t2_s'] * 1e3:.0f} ms"
                                 for e in out[name]["expected"]],
                  "; pulse checks", out[name]["pulse_check_ok"], "; retries",
                  sum(a - 1 for pt in ds.points for a in pt.attempts))
            out_path.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", out_path)


if __name__ == "__main__":
    main()
