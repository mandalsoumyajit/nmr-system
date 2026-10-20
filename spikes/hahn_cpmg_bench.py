"""CPMG after an on-grid Hahn-echo delay (docs/Preparation_Acquisition_Sequences.md, item 1) on the
bench AD3, W1 -> CH1 by a cable, nothing on the header, buffer configuration 0.

Plain CPMG (the regression after the gate became a program) and CPMG behind Hahn delays of m = 10
and 40 periods (tau1 = (m + 1/2) tE: the first echo at 2.7 and 10.5 ms), synthetic echoes at 0.5
of the 90 with T2 = 20 ms, PAP x CYCLOPS: the fitted T2, the first echo's time, the pulse check
(the delayed 180 included) and the phase cycle's pathway check.

    python spikes/hahn_cpmg_bench.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import cpmg  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "hahn_cpmg_bench.json"
BASE = dict(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=20e-3, repetition_s=0.25,
            n_echoes=300, n_scans=8, phase_cycle="pap_cyclops", max_retries=4)


def main() -> None:
    out = {"date": time.strftime("%Y-%m-%d %H:%M"), "base": BASE, "runs": []}
    with AD3(config=0) as ad3:
        for m in (0, 10, 40):
            res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(**BASE, hahn_periods=m))
            seq = cpmg.compile_cpmg(res.params, cpmg.read_limits(ad3))
            rows = res.pulse_checks[0].rows
            run = {
                "hahn_periods": m, "first_echo_s": float(res.echo_times_s[0]),
                "t2_fit_s": res.fit.t_s, "t2_err_s": res.fit.t_err_s, "amplitude_v": res.fit.amplitude,
                "snr": res.snr, "noise_v": res.noise_v, "attempts": res.attempts,
                "pulse_check_ok": [c.ok for c in res.pulse_checks],
                "max_phase_err_deg": max(abs(r.phase_err_deg) for c in res.pulse_checks for r in c.rows),
                "max_centre_err_ns": max(abs(r.centre_err_s) * 1e9 for c in res.pulse_checks for r in c.rows),
                "checked_pulse_periods": [r.period for r in rows],
                "cycle_check": [{"wanted": c.wanted, "pathways_checked": c.checked, "ok": c.ok} for c in seq.cycle_check()],
                "warnings": [w for w in seq.warnings if "keeps" in w],
                "describe": res.describe(),
            }
            out["runs"].append(run)
            print(f"m = {m}: first echo {run['first_echo_s'] * 1e3:.3f} ms; " + res.describe().replace("\n", "\n   "))
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
