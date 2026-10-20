"""How short can a split sequence's gap be?  On the bench AD3 (W1 -> CH1 by a cable, nothing on
the header, buffer configuration 0): inversion preparations with the minimum-gap rule off
(min_gap_s = 0, margin_s = 0.3 ms), tau from 1.5 to 6 ms, ten scans each, the acquisition a
100-echo CPMG (16,256 carrier points + 202 gate points to reload).  For each tau: how many scans the
host re-armed W1 in time, and how long after the PC trigger it did.

    python spikes/split_gap_bench.py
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
from nmr_ad3 import record as rec  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "split_gap_bench.json"
P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, n_echoes=100, n_scans=2,
                    phase_cycle="pap", repetition_s=0.3, max_retries=0)


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "runs": []}
    with AD3(config=0) as ad3:
        seq = cpmg.compile_cpmg(P, cpmg.read_limits(ad3))
        r = rec.Recorder(ad3)
        for tau in (6e-3, 4e-3, 3e-3, 2e-3, 1.5e-3):
            seg = prep.compile_prep(prep.Preparation("inversion", tau, min_gap_s=0.0, margin_s=0.3e-3), seq)
            ok, late, reload = 0, 0, []
            for k in range(10):
                t0 = time.monotonic()
                try:
                    s = cpmg.acquire_scan(ad3, seq, seq.steps[k % 2], r, seg)
                    ok += 1
                    reload.append(s.reload_s)
                except rec.RecordError as exc:
                    late += 1
                    msg = str(exc)
                    if "re-armed" in msg:
                        reload.append(float(msg.split("re-armed ")[1].split(" ms")[0]) * 1e-3)
                time.sleep(max(0.0, P.repetition_s - (time.monotonic() - t0)))
            rl = np.array(reload) * 1e3
            row = {"tau_s": tau, "gap_s": seg.wait_s, "in_time": ok, "late": late,
                   "reload_ms": rl.round(3).tolist(),
                   "reload_ms_median": float(np.median(rl)) if len(rl) else None,
                   "reload_ms_max": float(rl.max()) if len(rl) else None}
            out["runs"].append(row)
            print(f"tau {tau * 1e3:4.1f} ms (gap {seg.wait_s * 1e3:5.2f} ms): {ok}/10 in time; W1 re-armed "
                  f"{rl.min():.2f}-{rl.max():.2f} ms after the trigger (median {np.median(rl):.2f})")
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
