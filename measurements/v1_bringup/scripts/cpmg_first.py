"""First water signal: one short CPMG on the v1 system.  Usage: cpmg_first.py <f0_MHz> <W1_V> <t90_us> [tag] [reference] [n_scans] [cycle]"""
import datetime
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

f0 = float(sys.argv[1]) * 1e6
amp = float(sys.argv[2])
t90 = float(sys.argv[3]) * 1e-6
tag = sys.argv[4] if len(sys.argv) > 4 else "first"
OUT = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_cpmg"
OUT.mkdir(exist_ok=True)
p = cpmg.CPMGParams(f0_hz=f0, t90_s=t90, tx_amplitude_v=amp, ramp_s=0.0, echo_spacing_s=130e-6, n_echoes=200,
                    n_scans=int(sys.argv[6]) if len(sys.argv) > 6 else 2,
                    phase_cycle=sys.argv[7] if len(sys.argv) > 7 else "pap",
                    reference=sys.argv[5] if len(sys.argv) > 5 else "pulse180", repetition_s=5.0, max_retries=4)

with AD3(config=0) as ad3, ScanLog(ad3, OUT / f"{tag}_temp.csv") as temp:
    st = ad3.safe_state()
    print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V, USB {st.usb_a * 1e3:.0f} mA")
    lim = cpmg.read_limits(ad3)
    probs, warns, d = cpmg.check(p, lim)
    for w in warns:
        print("warning:", w)
    if probs:
        print("REFUSED:", probs)
        sys.exit(1)
    seq = cpmg.compile_cpmg(p, lim)
    print(f"f_TX {seq.f_tx_hz / 1e6:.6f} MHz, W1 {amp} V, t90 {t90 * 1e6:.2f} us, t180 {p.t180 * 1e6:.2f} us, "
          f"{p.n_echoes} echoes at {p.echo_spacing_s * 1e6:.0f} us")
    time.sleep(p.repetition_s)  # T1 recovery since the last run
    t0 = time.time()
    res = cpmg.run_cpmg(ad3, p)
    print(f"ran in {time.time() - t0:.1f} s")
print(res.describe())
e = res.echoes
print("first 10 echoes (mV, phased):", np.round(e[:10].real * 1e3, 4))
print("their imag (mV):            ", np.round(e[:10].imag * 1e3, 4))
print(f"per-scan echo 1-10 mean |.| (mV): {[round(float(np.abs(x[:10].mean()) * 1e3), 4) for x in res.echoes_per_scan]}")
np.savez(OUT / f"{tag}.npz", echo_t=res.echo_times_s, echoes=e, per_scan=res.echoes_per_scan,
         trace_t=res.trace_t if res.trace_t is not None else [], trace=res.trace if res.trace is not None else [],
         noise_v=res.noise_v, f_tx=seq.f_tx_hz, te=seq.period_s, t90=t90)

fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 8))
if res.trace is not None:
    t = res.trace_t * 1e6
    sel = t < 1000
    a1.plot(t[sel], np.abs(res.trace[sel]) * 1e3, lw=0.8, label="|IQ|")
    a1.plot(t[sel], res.trace[sel].real * 1e3, lw=0.6, alpha=0.7, label="real (phased)")
    for k in range(1, 8):
        a1.axvline(res.echo_times_s[k - 1] * 1e6, color="0.8", ls=":", lw=0.8)
    a1.set_xlabel("time (us)")
    a1.set_ylabel("mV")
    a1.set_ylim(-3 * max(1e-3, float(np.abs(e[:5]).max()) * 1e3), 3 * max(1e-3, float(np.abs(e[:5]).max()) * 1e3))
    a1.legend()
    a1.set_title(f"averaged trace, first 1 ms (echo times dotted); f_TX {seq.f_tx_hz / 1e6:.4f} MHz")
a2.plot(res.echo_times_s * 1e3, e.real * 1e3, ".", label="real")
a2.plot(res.echo_times_s * 1e3, e.imag * 1e3, ".", alpha=0.5, label="imag (noise)")
a2.set_xlabel("time (ms)")
a2.set_ylabel("echo (mV)")
a2.legend()
a2.set_title(res.describe().splitlines()[1])
fig.tight_layout()
fig.savefig(OUT / f"{tag}.png", dpi=110)
print("plot", OUT / f"{tag}.png")
print("reference_deg per scan:", np.round(res.reference_deg, 1))
for c in res.pulse_checks[:2]:
    print("pulse check:", "; ".join(c.problems[:3]) if c.problems else "ok")
ps = res.echoes_per_scan
print("per-scan mean of echoes 1-20 (mV, after its own reference and receiver rotation):")
for i, x in enumerate(ps):
    m = x[:20].mean()
    print(f"   scan {i}: |{abs(m) * 1e3:7.2f}| at {np.degrees(np.angle(m)):7.1f} deg")
