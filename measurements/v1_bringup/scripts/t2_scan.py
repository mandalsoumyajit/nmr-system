"""v1 bring-up: a long CPMG train for T2 at the working point (17.46 MHz, t90 5.0 us, W1 3.8 V).
Usage: t2_scan.py <tag> [n_scans] [cycle] [f_MHz] [t90_us] [n_echoes] [config] [divider]
by default 1,023 echoes at tE 130 us (133 ms, the longest train buffer configuration 0's AM gate holds;
configuration 5 holds 4,095, 532 ms, with half the AnalogIn buffer, so more scans are repeated),
demodulated +-200 kHz.  With one scan (cycle "none") nothing cancels the leak at the echo times, so
the fit takes a constant offset as well.  Writes <date>_t2/<tag>.png/.npz next to scripts/."""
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
from nmr_ad3.fit import fit_exponential  # noqa: E402
from nmr_ad3.thermometer import ScanLog  # noqa: E402

DAY = datetime.date.today().isoformat()
tag = sys.argv[1]
n_scans = int(sys.argv[2]) if len(sys.argv) > 2 else 1
cycle = sys.argv[3] if len(sys.argv) > 3 else "none"
f0 = float(sys.argv[4]) * 1e6 if len(sys.argv) > 4 else 17.46e6
t90 = float(sys.argv[5]) * 1e-6 if len(sys.argv) > 5 else 5.0e-6
n_echoes = int(sys.argv[6]) if len(sys.argv) > 6 else 1023
config = int(sys.argv[7]) if len(sys.argv) > 7 else 0
divider = int(sys.argv[8]) if len(sys.argv) > 8 else 15   # 70 (1.79 MS/s) keeps configuration 5's 8 Ki buffer ahead of the host
OUT = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_t2"
OUT.mkdir(exist_ok=True)
p = cpmg.CPMGParams(f0_hz=f0, t90_s=t90, tx_amplitude_v=3.8, echo_spacing_s=130e-6, n_echoes=n_echoes, n_scans=n_scans,
                    phase_cycle=cycle, repetition_s=5.0, max_retries=8, reference="pulse180", bandwidth_hz=0.2e6,
                    fit_offset=True, divider=divider)

with AD3(config=config) as ad3, ScanLog(ad3, OUT / f"{tag}_temp.csv") as temp:
    st = ad3.safe_state()
    lim = cpmg.read_limits(ad3)
    probs, warns, _ = cpmg.check(p, lim)
    if probs:
        sys.exit(f"refused: {probs}")
    time.sleep(p.repetition_s)  # T1 recovery since the last run
    res = cpmg.run_cpmg(ad3, p)
seq = res.sequence
print(res.describe())
print("attempts per scan:", res.attempts)
t, e = res.echo_times_s, res.echoes
# the fit without the offset as well, for comparison
try:
    f_no = fit_exponential(t, e.real, offset=False)
except Exception as exc:  # noqa: BLE001
    f_no = None
    print("fit without offset failed:", exc)
if f_no is not None:
    print(f"without offset: {f_no.describe()}")
np.savez(OUT / f"{tag}.npz", echo_t=t, echoes=e, per_scan=res.echoes_per_scan, noise_v=res.noise_v,
         f_tx=seq["f_tx_hz"], te=seq["echo_spacing_s"], t90=t90, n_scans=n_scans, cycle=cycle,
         trace_t=res.trace_t, trace=res.trace)

fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 5.5))
a1.plot(t * 1e3, e.real * 1e3, ".", ms=3, label="echo (real, phased)")
a1.plot(t * 1e3, e.imag * 1e3, ".", ms=2, alpha=0.4, color="0.6", label="imag (noise)")
tt = np.linspace(0, t.max(), 400)
if res.fit is not None:
    a1.plot(tt * 1e3, res.fit.model(tt) * 1e3, "r-", lw=2,
            label=f"A exp(-t/T2) + C: T2 = {res.fit.t_s * 1e3:.0f} +- {res.fit.t_err_s * 1e3:.0f} ms, "
                  f"A = {res.fit.amplitude * 1e3:.1f} mV, C = {res.fit.offset * 1e3:.1f} mV")
if f_no is not None:
    a1.plot(tt * 1e3, f_no.model(tt) * 1e3, "C2--", lw=1.5, label=f"no offset: T2 = {f_no.t_s * 1e3:.0f} ms")
a1.axhline(0, color="0.7", lw=0.8)
a1.set_xlabel("time after the 90 (ms)")
a1.set_ylabel("mV at CH1")
a1.set_title(f"CPMG, water, {seq['f_tx_hz'] / 1e6:.4f} MHz, t90 {t90 * 1e6:.1f} us, {n_echoes} echoes, "
             f"config {config}, 125/{divider} MS/s, {n_scans} scan{'s' if n_scans > 1 else ''} ({cycle})")
a1.legend(fontsize=9)
a1.grid(alpha=0.3)
if res.trace is not None:
    tr_t, tr = res.trace_t, res.trace
    sel = tr_t < 0.0012
    a2.plot(tr_t[sel] * 1e6, np.abs(tr[sel]) * 1e3, lw=0.8, label="|IQ|")
    a2.plot(tr_t[sel] * 1e6, tr[sel].real * 1e3, lw=0.6, alpha=0.7, label="real (phased)")
    lim = 4 * max(abs(e[:5]).max() * 1e3, 1.0)
    a2.set_ylim(-lim, lim)
    a2.set_xlabel("record time (us)")
    a2.set_ylabel("mV")
    a2.set_title("the trace, first 1.2 ms (the bursts are the 180s)")
    a2.legend()
    a2.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(OUT / f"{tag}.png", dpi=110)
print("plot", OUT / f"{tag}.png")
