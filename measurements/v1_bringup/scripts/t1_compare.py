"""v1 bring-up: T1 from t1_ir.py's saved runs, inversion and saturation side by side, no hardware.
Usage: t1_compare.py <out.png> <run.npz>[+<run.npz>...] [<run.npz> ...]     (+ joins runs of one measurement)
Each run is read as t1t2_map.py reads it: along the leak, every pass scaled to the same leak, and each train's size
by least squares with the measured noise, which discounts the flat part of a train (the leak's) against the part that
decays (the water's).  Averaged over the passes and fitted with S(tau) = S_inf + A exp(-tau/T1).  Also printed: each
pass on its own, and T1 from the decaying part alone and from the plain mean of the train, which must agree."""
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t1t2_map as tm  # noqa: E402
from nmr_ad3.fit import fit_exponential  # noqa: E402


def fit(tau, y):
    """(mean over the passes, its error, the fit); the error is the passes' scatter, pooled over the delays."""
    m = y.mean(axis=0)
    err = np.full(len(tau), np.sqrt(y.var(axis=0, ddof=1).mean() / len(y)))
    return m, err, fit_exponential(tau, m, sigma=err, offset=True, p0=(m[0] - m[-1], 2.0, m[-1]))


out, runs = pathlib.Path(sys.argv[1]), sys.argv[2:]
fig, axes = plt.subplots(2, len(runs), figsize=(5.5 * len(runs), 6), sharex=True, squeeze=False,
                         gridspec_kw=dict(height_ratios=[3, 1]))
for (a, b), path in zip(axes.T, runs):
    files = [pathlib.Path(p) for p in path.split("+")]
    run = tm.join([tm.load(p) for p in files])
    tau = run.tau
    y, own, common = tm.amplitudes(run)
    m, err, f = fit(tau, y)
    per = [fit_exponential(tau, r, offset=True, p0=(r[0] - r[-1], 2.0, r[-1])).t_s for r in y]
    top = run.passes[:, np.argsort(tau)[-3:]].mean(axis=(0, 1))
    decays = (run.passes - run.passes.mean(axis=-1, keepdims=True)) @ (top - top.mean())
    others = [fit(tau, q / abs(q.mean(axis=0)).max())[2] for q in (decays, run.passes.mean(axis=-1))]
    print(f"{'+'.join(p.name for p in files)}: {run.kind}, T1 = {f.t_s:.3f} +- {f.t_err_s:.3f} s, S_inf {f.offset:.2f} mV, "
          f"-A/S_inf {-f.amplitude / f.offset:.3f}, chi2/dof {f.chi2_reduced:.2f}, leak {run.angle_deg:.0f} deg")
    print(f"   passes {np.round(per, 2)} s; the decaying part alone {others[0].t_s:.3f} +- {others[0].t_err_s:.3f} s, "
          f"the plain mean {others[1].t_s:.3f} +- {others[1].t_err_s:.3f} s; scatter of a pass {err[0] * np.sqrt(len(y)):.2f} mV")
    tt = np.geomspace(tau.min() / 1.5, tau.max() * 1.3, 300)
    a.plot(np.broadcast_to(tau, y.shape).ravel(), y.ravel(), ".", color="0.7", ms=5, label="each pass")
    a.plot(tt, f.model(tt), "-", color="C3", lw=1.8, label=f"T1 = {f.t_s:.2f} +- {f.t_err_s:.2f} s")
    a.errorbar(tau, m, err, fmt="o", color="C0", capsize=3, label=f"mean of {len(y)} passes")
    a.axhline(0, color="0.6", lw=0.8)
    a.set_xscale("log")
    a.set_ylabel("water signal at the start of the train (mV at CH1)")
    a.set_title(f"{run.kind} recovery, {run.t.size:,} echoes")
    a.legend()
    a.grid(alpha=0.3)
    b.errorbar(tau, m - f.model(tau), err, fmt="o", color="C0", capsize=3)
    b.axhline(0, color="0.6", lw=0.8)
    b.set_ylabel("residual (mV)")
    b.set_xlabel("delay tau (s)")
    b.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(out, dpi=110)
print("plot", out)
