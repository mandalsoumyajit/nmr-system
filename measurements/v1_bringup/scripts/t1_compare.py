"""v1 bring-up: T1 from t1_ir.py's saved runs, inversion and saturation side by side, no hardware.
Usage: t1_compare.py <out.png> <run.npz>[+<run.npz>...] [<run.npz> ...]     (+ joins runs of one measurement)
Each run's scan pairs are read along the leak (nmr_ad3.prep.along_leak), each pass scaled to the same leak, averaged over the passes and fitted with
S(tau) = S_inf + A exp(-tau/T1).  Also printed: each pass on its own, the plain readout, and T1 from the first and
the second half of the train alone, which must agree if one T1 describes the signal."""
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3.fit import fit_exponential  # noqa: E402
from nmr_ad3.prep import along_leak  # noqa: E402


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
    ds = [np.load(p) for p in files]
    d = {k: ds[0][k] for k in ("taus_s", "kind", "f_tx")}
    if any(str(q["kind"]) != str(d["kind"]) or not np.array_equal(q["taus_s"], d["taus_s"]) for q in ds):
        sys.exit("runs joined by + must share kind and delays")
    d.update({k: np.concatenate([q[k] for q in ds]) for k in ("scans", "scan_trains")})
    tau, kind = d["taus_s"], str(d["kind"])
    ref = int(np.argmax(tau))
    leak = np.abs(d["scans"][:, :, 0] - d["scans"][:, :, 1]).mean(axis=1, keepdims=True) / 2
    scale = leak.mean() / leak                      # each pass at the same leak: the overall gain drifts
    y, cos = along_leak(d["scans"] * 1e3, ref)
    y = y * scale
    known = cos if cos else None
    m, err, f = fit(tau, y)
    per = [fit_exponential(tau, r, offset=True, p0=(r[0] - r[-1], 2.0, r[-1])).t_s for r in y]
    z = d["scans"].mean(axis=2) * 1e3
    v = z[:, ref].mean()
    _, _, fp = fit(tau, (z * np.conj(v / abs(v))).real)
    tr = d["scan_trains"] * 1e3                     # passes, delays, scans, blocks of 31 echoes
    half = tr.shape[-1] // 2
    h = [fit(tau, along_leak(tr[..., s].mean(axis=-1), ref, known)[0] * scale)[2] for s in (slice(0, half), slice(half, None))]
    print(f"{'+'.join(p.name for p in files)}: {kind}, T1 = {f.t_s:.3f} +- {f.t_err_s:.3f} s, S_inf {f.offset:.2f} mV, "
          f"-A/S_inf {-f.amplitude / f.offset:.3f}, chi2/dof {f.chi2_reduced:.2f}, cos {cos:.3f}")
    print(f"   passes {np.round(per, 2)} s (mean {np.mean(per):.3f} +- {np.std(per, ddof=1) / np.sqrt(len(per)):.3f}); plain readout "
          f"{fp.t_s:.3f} +- {fp.t_err_s:.3f} s; halves of the train {h[0].t_s:.2f} +- {h[0].t_err_s:.2f}, {h[1].t_s:.2f} +- {h[1].t_err_s:.2f} s")
    tt = np.geomspace(tau.min() / 1.5, tau.max() * 1.3, 300)
    a.plot(np.broadcast_to(tau, y.shape).ravel(), y.ravel(), ".", color="0.7", ms=5, label="each pass")
    a.plot(tt, f.model(tt), "-", color="C3", lw=1.8, label=f"T1 = {f.t_s:.2f} +- {f.t_err_s:.2f} s")
    a.errorbar(tau, m, err, fmt="o", color="C0", capsize=3, label=f"mean of {len(y)} passes")
    a.axhline(0, color="0.6", lw=0.8)
    a.set_xscale("log")
    a.set_ylabel("water signal, whole CPMG train (mV at CH1)")
    a.set_title(f"{kind} recovery, {ds[0]['weights'].size:,} echoes, {float(d['f_tx']) / 1e6:.3f} MHz")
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
