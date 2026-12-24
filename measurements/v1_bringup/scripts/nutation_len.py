"""Nutation by pulse length on water (nmr_ad3.calib.nutation, mode "length": t180 = 2 t90).
Usage: nutation_len.py <f_MHz> <W1_V> <t90_from_us> <t90_to_us> <step_us> <tag>
Saves every point's scan-averaged, phase-cycled IQ trace for the echo-shape analysis."""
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
from nmr_ad3 import AD3, calib, cpmg  # noqa: E402
from nmr_ad3.thermometer import ScanLog  # noqa: E402

DAY = datetime.date.today().isoformat()

f0, amp = float(sys.argv[1]) * 1e6, float(sys.argv[2])
xs = np.arange(float(sys.argv[3]), float(sys.argv[4]) + 1e-9, float(sys.argv[5])) * 1e-6
tag = sys.argv[6]
OUT = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_nutation_{tag}"
OUT.mkdir(parents=True, exist_ok=True)
params = cpmg.CPMGParams(f0_hz=f0, tx_amplitude_v=amp, t90_s=float(xs[len(xs) // 2]), echo_spacing_s=130e-6, n_echoes=50, max_tx_duty=0.20,
                         n_scans=8, phase_cycle="pap_cyclops", repetition_s=5.0, max_retries=4, reference="pulse180",
                         bandwidth_hz=0.5e6)


def progress(k, res):
    seq = res.sequence
    np.savez(OUT / f"pt{k:02d}.npz", t90=xs[k], trace_t=res.trace_t, trace=res.trace, echo_t=res.echo_times_s,
             echoes=res.echoes, per_scan=res.echoes_per_scan, f_tx=seq["f_tx_hz"], te=seq["echo_spacing_s"],
             phase_deg=res.phase_deg, noise_v=res.noise_v)
    a = res.fit.amplitude * 1e3 if res.fit else float("nan")
    print(f"[{time.strftime('%H:%M:%S')}] t90 {xs[k] * 1e6:5.1f} us: first echo {res.echoes.real[0] * 1e3:7.2f} mV, "
          f"fit A {a:7.2f} mV, phased by {res.phase_deg:7.1f} deg, noise/echo {res.noise_v * 1e3:.2f} mV, "
          f"per-scan |mean| {np.round([abs(complex(x[:10].mean())) * 1e3 for x in res.echoes_per_scan], 0)}", flush=True)
    time.sleep(params.repetition_s)  # T1 recovery before the next point's first scan


with AD3(config=0) as ad3, ScanLog(ad3, OUT / "room_temp.csv") as temp:
    st = ad3.safe_state()
    print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V; {len(xs)} points at {f0 / 1e6:.4f} MHz, W1 {amp} V",
          flush=True)
    time.sleep(params.repetition_s)
    nut = calib.nutation(ad3, params, list(xs), mode="length", n_sum=10, progress=progress)
print(nut.describe())
(OUT / "nutation.json").write_text(json.dumps(dict(t90_us=list(xs * 1e6), amplitude_mv=list(nut.amplitude_v * 1e3),
                                                   err_mv=list(nut.amplitude_err_v * 1e3), x90_us=nut.x90 * 1e6,
                                                   x90_err_us=nut.x90_err * 1e6, a_mv=nut.a_v * 1e3), indent=1))
fig, ax = plt.subplots(figsize=(9, 5.5))
ax.errorbar(xs * 1e6, nut.amplitude_v * 1e3, nut.amplitude_err_v * 1e3, fmt="o", label="first 10 echoes, signed")
xx = np.linspace(0, xs.max(), 300)
ax.plot(xx * 1e6, nut.a_v * 1e3 * np.sin(np.pi * xx / (2 * nut.x90)), "-", label=f"A sin(pi t / 2 t90): t90 = {nut.x90 * 1e6:.2f} us")
ax.axhline(0, color="0.6", lw=0.8)
ax.set_xlabel("t90 (us), t180 = 2 t90")
ax.set_ylabel("mV at CH1")
ax.set_title(f"Nutation (pulse length), water, {f0 / 1e6:.3f} MHz, W1 {amp} V, 8 scans PAP+CYCLOPS")
ax.grid(alpha=0.3)
ax.legend()
fig.tight_layout()
fig.savefig(OUT / "nutation.png", dpi=110)
print("plot", OUT / "nutation.png")
