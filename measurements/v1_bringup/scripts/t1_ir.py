"""v1 bring-up: T1 by inversion recovery with a CPMG readout (nmr_ad3.prep.run_t1), at the working point
(17.46 MHz, t90 5.0 us, W1 3.8 V, tE 130 us).
Usage: t1_ir.py <tag> [passes] [kind] [recovery_s] [f_MHz] [n_echoes] [t90_us] [config] [divider] [tau_max_s] [t180_us] [W1_90_V]
Each point: a 180 (kind "inversion") or a comb of six 90s ("saturation"), the delay tau, then a CPMG train of
1,023 echoes, 2 scans PAP (the 90's sign alternates, which cancels the transmitter's leak).  The train's
echoes are summed with the weights exp(-t/T2) of the longest delay's train, and read along the leak's
direction, where the scans' phase errors do not show (nmr_ad3.prep.along_leak).  ``recovery_s`` (5) is waited
between a train and the next preparation, the same for every delay.  The delays are swept long to short,
then short to long, and so on, so a steady drift cancels.  About 3 minutes a pass.
t180_us (2 t90 if not given) is the length of every 180, the inversion's too, at 3.8 V; W1_90_V is the 90's own voltage
(3.8).  With t90 = t180 the train detects only spins the inversion can reach (nutation_volt.py finds the voltage).
Writes <date>_t1/<tag>.npz/.json/.png next to scripts/, and <tag>_temp.csv with the room temperature at every
scan if a thermometer is heard (nmr_ad3.thermometer)."""
import datetime
import json
import pathlib
import sys
import time

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, cpmg, prep  # noqa: E402
from nmr_ad3.fit import fit_exponential  # noqa: E402
from nmr_ad3.thermometer import ScanLog  # noqa: E402

DAY = datetime.date.today().isoformat()


def arg(k, default, cast=float):
    return cast(sys.argv[k]) if len(sys.argv) > k else default


tag = arg(1, "t1", str)
passes = arg(2, 4, int)
kind = arg(3, "inversion", str)
recovery = arg(4, 5.0)
f0 = arg(5, 17.46) * 1e6
n_echoes = arg(6, 1023, int)
t90 = arg(7, 5.0) * 1e-6
config = arg(8, 0, int)
divider = arg(9, 15, int)
tau_max = arg(10, 12.0)
t180 = arg(11, 2e6 * t90) * 1e-6
w1_90 = arg(12, 3.8)
TAUS = [t for t in (0.012, 0.05, 0.15, 0.4, 0.8, 1.5, 2.5, 4.0, 7.0, 12.0) if t <= tau_max]
OUT = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_t1"
OUT.mkdir(exist_ok=True)
p = cpmg.CPMGParams(f0_hz=f0, t90_s=t90, t180_s=t180, tx_amplitude_v=3.8, a90=w1_90 / 3.8, echo_spacing_s=130e-6, n_echoes=n_echoes, n_scans=2,
                    phase_cycle="pap", repetition_s=recovery, max_retries=8, reference="pulse180", bandwidth_hz=0.2e6,
                    divider=divider, keep_trace=False)
T0 = time.time()
log = []
raw = []            # every point's echoes, saved if anything after the measurement fails


def progress(k, res):
    row = dict(t_s=time.time() - T0, tau_s=TAUS[k], first50_mv=float(np.abs(res.echoes[:50].mean())) * 1e3,
               phase_deg=res.phase_deg, noise_mv=res.noise_v * 1e3, attempts=res.attempts,
               reload_ms=[1e3 * r for r in res.reload_s])
    log.append(row)
    raw.append((TAUS[k], res.phase_deg, res.echoes_per_scan))
    print(f"{row['t_s']:6.0f} s  tau {row['tau_s'] * 1e3:7.0f} ms  |first 50| {row['first50_mv']:6.2f} mV at {row['phase_deg']:7.1f} deg"
          f"  noise/echo {row['noise_mv']:5.2f} mV  attempts {row['attempts']}  W1 re-armed {np.round(row['reload_ms'], 1)} ms", flush=True)


def analyse(res):
    """Mean over the passes, its error from the passes' scatter or the noise (the larger, per sweep), the fit,
    and the residuals."""
    s, e = res.signal_v, res.signal_err_v
    n = len(res.passes_v)
    scatter = float(np.sqrt((res.passes_v.std(axis=0, ddof=1) ** 2).mean() / n)) if n > 1 else 0.0
    err = np.maximum(e, scatter)
    fit = fit_exponential(res.taus_s, s, sigma=err, offset=True, p0=(s[0] - s[-1], 2.0, s[-1]))
    return s, err, fit, scatter


with AD3(config=config) as ad3, ScanLog(ad3, OUT / f"{tag}_temp.csv") as temp:
    st = ad3.safe_state()
    print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V, USB {st.usb_a * 1e3:.0f} mA", flush=True)
    probs, warns, _ = cpmg.check(p, cpmg.read_limits(ad3))
    if probs:
        sys.exit(f"refused: {probs}")
    n_s = sum(TAUS) + len(TAUS) * (recovery + n_echoes * 130e-6)
    print(f"{kind}: {len(TAUS)} delays x {passes} passes x 2 scans, about {2 * passes * n_s / 60:.0f} min", flush=True)
    time.sleep(recovery)        # whatever ran before
    try:
        res = prep.run_t1(ad3, p, kind, TAUS, recovery_s=recovery, passes=passes, train_weighted=True,
                          project_leak=True, progress=progress)
    except BaseException:
        if raw:
            np.savez(OUT / f"{tag}_raw.npz", taus_s=[r[0] for r in raw], phase_deg=[r[1] for r in raw],
                     echoes=np.array([r[2] for r in raw]), kind=kind, recovery_s=recovery)
            print(f"stopped after {len(raw)} points, saved in {OUT / (tag + '_raw.npz')}", flush=True)
        raise

s, err, fit, scatter = analyse(res)
eff = -fit.amplitude / fit.offset
per = []
for row in res.passes_v:
    try:
        per.append(fit_exponential(res.taus_s, row, offset=True, p0=(row[0] - row[-1], 2.0, row[-1])).t_s)
    except Exception:  # noqa: BLE001
        per.append(float("nan"))
stretch = float(np.sqrt(max(1.0, fit.chi2_reduced)))
ref = res.points[int(np.argmax(TAUS))]
t2 = ref.fit
print(res.describe())
print(f"T1 = {fit.t_s:.3f} +- {fit.t_err_s * stretch:.3f} s, S_inf {fit.offset * 1e3:.2f} mV, -A/S_inf {eff:.3f}, "
      f"chi2/dof {fit.chi2_reduced:.2f}; per pass {np.round(per, 3)} s")
print(f"noise error per point {res.signal_err_v.mean() * 1e3:.3f} mV, from the passes' scatter {scatter * 1e3:.3f} mV; "
      f"train weights T2 = {t2.t_s * 1e3:.0f} ms")
np.savez(OUT / f"{tag}.npz", taus_s=res.taus_s, signal_v=s, err_v=err, noise_err_v=res.signal_err_v, passes_v=res.passes_v,
         weights=res.weights, echo_t=ref.echo_times_s, phase_deg=res.phase_deg,
         echoes=np.array([q.echoes * np.exp(1j * np.radians(q.phase_deg - res.phase_deg)) for q in res.points]),
         # every scan, summed over its train with the weights: (passes, delays, scans), receiver phase applied, on the
         # reference pulses' phase; and its train in means of 31 echoes
         scans=np.array([[(q.echoes_per_scan @ res.weights) * np.exp(1j * np.radians(q.phase_deg)) for q in sw] for sw in res.sweeps]),
         scan_trains=np.array([[q.echoes_per_scan[:, : n_echoes // 31 * 31].reshape(p.n_scans, -1, 31).mean(axis=2)
                                * np.exp(1j * np.radians(q.phase_deg)) for q in sw] for sw in res.sweeps]),
         f_tx=ref.sequence["f_tx_hz"], recovery_s=recovery, kind=kind, t90=t90, t180=t180, w1_90_v=w1_90)
(OUT / f"{tag}.json").write_text(json.dumps(dict(
    kind=kind, date=time.strftime("%Y-%m-%d %H:%M"), f_tx_hz=ref.sequence["f_tx_hz"], t90_s=t90, t180_s=t180, w1_v=3.8, w1_90_v=w1_90, n_echoes=n_echoes,
    passes=passes, recovery_s=recovery, taus_s=TAUS, signal_mv=(s * 1e3).tolist(), err_mv=(err * 1e3).tolist(),
    t1_s=fit.t_s, t1_err_s=fit.t_err_s * stretch, s_inf_mv=fit.offset * 1e3, a_mv=fit.amplitude * 1e3, efficiency=eff,
    chi2_reduced=fit.chi2_reduced, t1_per_pass_s=per, room_temperature=temp.summary(), scans=log), indent=1) + "\n", encoding="utf-8")

fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 5.5))
tt = np.geomspace(min(TAUS) / 1.5, max(TAUS) * 1.3, 300)
for row in res.passes_v:
    a1.plot(TAUS, row * 1e3, ".", color="0.7", ms=5, zorder=1)
a1.errorbar(TAUS, s * 1e3, err * 1e3, fmt="o", color="C0", capsize=3, zorder=3, label=f"mean of {passes} passes (grey: each)")
a1.plot(tt, fit.model(tt) * 1e3, "r-", lw=1.8, zorder=2, label=f"T1 = {fit.t_s:.2f} +- {fit.t_err_s * stretch:.2f} s")
a1.set_xscale("log")
a1.axhline(0, color="0.6", lw=0.8)
a1.set_xlabel("delay after the preparation, tau (s)")
a1.set_ylabel("train-weighted signal (mV at CH1)")
a1.set_title(f"{kind}-recovery CPMG, {ref.sequence['f_tx_hz'] / 1e6:.3f} MHz, {n_echoes} echoes, recovery {recovery:g} s")
a1.legend()
a1.grid(alpha=0.3)
m = max(1, n_echoes // 40)
for k in np.linspace(0, len(TAUS) - 1, min(6, len(TAUS))).round().astype(int):
    q = res.points[k]
    z = (q.echoes * np.exp(1j * np.radians(q.phase_deg - res.phase_deg))).real[: n_echoes // m * m].reshape(-1, m).mean(axis=1)
    a2.plot(q.echo_times_s[: n_echoes // m * m].reshape(-1, m).mean(axis=1) * 1e3, z * 1e3, ".-", ms=4, lw=0.8, label=f"{TAUS[k]:g} s")
a2.axhline(0, color="0.6", lw=0.8)
a2.set_xlabel("time after the 90 (ms)")
a2.set_ylabel(f"echo amplitude, means of {m} (mV)")
a2.set_title("the CPMG trains, first pass")
a2.legend(title="tau", fontsize=9)
a2.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(OUT / f"{tag}.png", dpi=110)
print("plot", OUT / f"{tag}.png")
