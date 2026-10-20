"""T1 by inversion and saturation recovery (docs/Preparation_Acquisition_Sequences.md, item 3) on
the bench AD3: W1 -> CH1 by a cable, nothing on the header, buffer configuration 0.

Each point is a split sequence: the preparation (one 180, or a comb of six 90s) as its own W1 run,
W2 waiting the gap, and the CPMG acquisition started by W2 after the host has reloaded W1 inside
the gap.  Synthetic echoes (0.5 of the 90, T2 = 50 ms) are scaled by the programmed recovery
factor for T1 = 250 ms, so the whole chain down to the T1 fit is checked with no spins.  Also: how
long the host takes, from the PC trigger, to re-arm W1 (the shortest gap a split sequence can have).

    python spikes/t1_bench.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import cpmg, prep  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "t1_bench.json"
T1 = 0.25
TAUS = [0.012, 0.03, 0.08, 0.2, 0.5, 1.2]
P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=50e-3, n_echoes=300,
                    n_scans=4, phase_cycle="pap", repetition_s=1.3, max_retries=4)


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "t1_programmed_s": T1, "taus_s": TAUS, "runs": {}}
    with AD3(config=0) as ad3:
        for kind in ("inversion", "saturation"):
            res = prep.run_t1(ad3, P, kind, TAUS, synthetic_t1_s=T1)
            expected = [prep.recovery_factor(kind, t, T1) for t in TAUS]
            reload = [r for pt in res.points for r in pt.reload_s if r is not None]
            out["runs"][kind] = {
                "t1_s": res.t1_s, "t1_err_s": res.t1_err_s, "s_inf_v": res.s_inf_v, "a_v": res.a_v,
                "efficiency": res.efficiency, "signal_v": res.signal_v.tolist(), "signal_err_v": res.signal_err_v.tolist(),
                "recovery_programmed": expected,
                "residual_v": (res.signal_v - res.s_inf_v * np.array(expected)).tolist(),
                "attempts": [pt.attempts for pt in res.points],
                "pulse_check_ok": [all(c.ok for c in pt.pulse_checks) for pt in res.points],
                "reload_ms": {"min": min(reload) * 1e3, "median": float(np.median(reload)) * 1e3, "max": max(reload) * 1e3,
                              "n": len(reload)},
                "describe": res.describe(),
            }
            r = out["runs"][kind]
            print(res.describe())
            print(f"   S {np.round(res.signal_v * 1e3, 2).tolist()} mV; attempts {r['attempts']}; "
                  f"W1 re-armed {r['reload_ms']['min']:.2f}-{r['reload_ms']['max']:.2f} ms after the trigger "
                  f"(median {r['reload_ms']['median']:.2f}); pulse checks {all(r['pulse_check_ok'])}")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
