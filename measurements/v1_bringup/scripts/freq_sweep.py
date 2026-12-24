"""CPMG frequency sweep on water: at each f_TX one phase-cycled CPMG (PAP, 4 scans), the echoes
summed (complex mean of all echoes, after the phase cycle) and fitted (A exp(-t/T2), initial
amplitude A).  Usage: freq_sweep.py <f_start_MHz> <f_stop_MHz> <step_kHz> <W1_V> <t90_us> <tag>"""
import datetime
import json
import pathlib
import sys
import time

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, cpmg  # noqa: E402
from nmr_ad3.thermometer import ScanLog  # noqa: E402

DAY = datetime.date.today().isoformat()

fa, fb, step = float(sys.argv[1]) * 1e6, float(sys.argv[2]) * 1e6, float(sys.argv[3]) * 1e3
amp, t90, tag = float(sys.argv[4]), float(sys.argv[5]) * 1e-6, sys.argv[6]
OUT = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_freq_sweep"
OUT.mkdir(exist_ok=True)
freqs = np.arange(fa, fb + step / 2, step)
base = dict(t90_s=t90, tx_amplitude_v=amp, echo_spacing_s=130e-6, n_echoes=200, n_scans=int(sys.argv[7]) if len(sys.argv) > 7 else 4,
            phase_cycle=sys.argv[8] if len(sys.argv) > 8 else "pap",
            repetition_s=5.0, max_retries=4, reference="pulse180", bandwidth_hz=0.2e6)
rows = []
with AD3(config=0) as ad3, ScanLog(ad3, OUT / f"{tag}_temp.csv") as temp:
    st = ad3.safe_state()
    print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V; {len(freqs)} points, W1 {amp} V, t90 {t90 * 1e6} us",
          flush=True)
    lim = cpmg.read_limits(ad3)
    for f in freqs:
        p = cpmg.CPMGParams(f0_hz=float(f), **base)
        seq = cpmg.compile_cpmg(p, lim)
        time.sleep(base["repetition_s"])  # T1 recovery since the previous point's last scan
        res = cpmg.run_cpmg(ad3, p)
        e = res.echoes
        s = complex(e.mean())
        fit = res.fit
        row = dict(f_set=float(f), f_tx=float(seq.f_tx_hz), sum_mv=abs(s) * 1e3, first10_mv=abs(complex(e[:10].mean())) * 1e3,
                   fit_a_mv=(fit.amplitude * 1e3 if fit else float("nan")), fit_a_err_mv=(fit.amplitude_err * 1e3 if fit else float("nan")),
                   t2_ms=(fit.t_s * 1e3 if fit else float("nan")), noise_mv=res.noise_v * 1e3,
                   per_scan_mv=[abs(complex(x.mean())) * 1e3 for x in res.echoes_per_scan], attempts=list(res.attempts))
        rows.append(row)
        print(f"{row['f_tx'] / 1e6:9.4f} MHz  sum {row['sum_mv']:7.2f} mV  fit A {row['fit_a_mv']:7.2f} +- {row['fit_a_err_mv']:5.2f}  "
              f"T2 {row['t2_ms']:9.1f} ms  noise/echo {row['noise_mv']:5.2f}  per-scan {np.round(row['per_scan_mv'], 0)}",
              flush=True)
        (OUT / f"{tag}.json").write_text(json.dumps(rows, indent=1))

f = np.array([r["f_tx"] for r in rows]) / 1e6
fig, ax = plt.subplots(figsize=(10, 6))
a = np.array([r["fit_a_mv"] for r in rows])
ae = np.array([r["fit_a_err_mv"] for r in rows])
ax.errorbar(f, a, ae, fmt="o-", label="fitted initial amplitude A (after PAP)")
ax.plot(f, [r["sum_mv"] for r in rows], "s--", alpha=0.7, label="|mean of all 200 echoes| (after PAP)")
ax.plot(f, np.array([r["noise_mv"] for r in rows]) / np.sqrt(200), ":", color="0.5", label="noise of the 200-echo mean")
ax.axvline(17.33, color="red", ls="--", lw=1)
ax.set_xlabel("f_TX (MHz)")
ax.set_ylabel("mV at CH1")
ax.set_title(f"CPMG frequency sweep, water, W1 {amp} V, t90 {t90 * 1e6:.1f} us, {base['n_scans']} scans {base['phase_cycle']}")
ax.grid(alpha=0.3)
ax.legend()
fig.tight_layout()
fig.savefig(OUT / f"{tag}.png", dpi=110)
print("plot", OUT / f"{tag}.png")
