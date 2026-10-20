"""T2-T2 exchange (docs/Preparation_Acquisition_Sequences.md, item 3) on the bench AD3: W1 -> CH1
by a cable, nothing on the header, buffer configuration 0.

Each point is a split sequence: the preparation (a 90, n1 CPMG echoes, a storing 90 at the n1-th
echo) as its own W1 run with the switch held in TX, W2 waiting t_mix, and the CPMG acquisition
started by W2 after the host has reloaded W1 inside the gap.  The storing pulse's sign alternates
with the receiver, two preparation steps under the acquisition's PAP pair.  Synthetic echoes (0.5 of
the 90, T2 = 50 ms) are scaled per step as a sample with no exchange would scale them (T1 = 250 ms
recovering during t_mix, which the cycle must cancel), so the chain down to the two T2 fits and the
separability is checked with no spins.

    python spikes/t2t2_bench.py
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

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "t2t2_bench.json"
T2, T1, T_MIX = 50e-3, 0.25, 0.05
N1 = [1, 10, 25, 50, 100, 150]
P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=T2, n_echoes=200,
                    n_scans=4, phase_cycle="pap", repetition_s=1.3, max_retries=4)


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "t2_programmed_s": T2, "t1_programmed_s": T1,
                 "t_mix_s": T_MIX, "n1": N1}
    with AD3(config=0) as ad3:
        res = prep.run_t2t2(ad3, P, N1, T_MIX, synthetic_t2_s=T2, synthetic_t1_s=T1)
    te = res.points[0].sequence["echo_spacing_s"]
    a0 = res.stored_v[0] / np.exp(-N1[0] * te / T2)                        # the n1 = 1 point fixes the scale
    expected = a0 * np.exp(-np.asarray(N1) * te / T2)
    reload = [r for pt in res.points for r in pt.reload_s if r is not None]
    out.update({
        "echo_spacing_s": te, "stored_v": res.stored_v.tolist(), "stored_expected_v": expected.tolist(),
        "t2_first_s": res.t2_first_s, "t2_first_err_s": res.t2_first_err_s,
        "t2_second_s": res.t2_second_s, "t2_second_err_s": res.t2_second_err_s, "separable": res.separable,
        "attempts": [pt.attempts for pt in res.points],
        "pulse_check_ok": [all(c.ok for c in pt.pulse_checks) for pt in res.points],
        "reload_ms": {"min": min(reload) * 1e3, "median": float(np.median(reload)) * 1e3, "max": max(reload) * 1e3,
                      "n": len(reload)},
        "describe": res.describe(),
    })
    print(res.describe())
    print(f"   stored {np.round(res.stored_v * 1e3, 2).tolist()} mV (expected {np.round(expected * 1e3, 2).tolist()}); "
          f"attempts {out['attempts']}; W1 re-armed {out['reload_ms']['min']:.2f}-{out['reload_ms']['max']:.2f} ms "
          f"after the trigger (median {out['reload_ms']['median']:.2f}); pulse checks {all(out['pulse_check_ok'])}")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
