"""v1 bring-up: a T1-T2 map from t1_ir.py's saved runs (inversion or saturation recovery with a CPMG train at each
delay), no hardware.  The inversion is MR Spin Dynamics' regularised 2D inverse Laplace transform, through
nmr_ad3.twod.ilt2d (nonnegative Tikhonov).  The smoothing is the strongest whose misfit is within one standard
deviation of the least any distribution on the grid reaches, or of the noise if that is more, up to a limit.
Usage: t1t2_map.py <out.png> <run.npz>[+<run.npz>...] [<run.npz> ...]
Runs joined by + are the same measurement, continued: their passes are put together.
MR Spin Dynamics (github.com/supertjhok/MRSpinDynamics) must be installed, or SPIN_DYNAMICS_SRC must name its
PythonSpinDynamics/src folder.

What a measured run needs beyond the ideal S(tau, t) = sum F (1 - 2 e^-tau/T1) e^-t/T2:
* the signal is read along the transmitter's leak, block by block of the train (nmr_ad3.prep.along_leak);
* the overall scale changes from pass to pass and from run to run (by up to 20 % between runs), the leak's with
  the signal's, so each pass is scaled to the same leak;
* the preparation is not ideal.  The train leaves no magnetisation, W = recovery_s follows it, and a pulse of
  efficiency c inverts what has come back:  1 - [1 + c (1 - e^-W/T1)] e^-tau/T1.  A saturation comb leaves a
  fraction 1 - e of the full signal:  1 - e e^-tau/T1.  c (or e) is fitted with the map, over T1 above 8 of the
  shortest delays (0.1 s): a part that recovers faster would look the same as a weaker preparation;
* the noise has a part common to a whole train (scan-to-scan changes) as well as each block's own.  Both are
  measured from the scatter of the passes, and the data are whitened with them before the inversion.
Each peak's error is a jackknife over the passes.  A peak's WIDTH is the smoothing's, not the sample's: the same
inversion of one exact (T1, T2) with the run's noise is drawn as a dashed outline to compare with.
Writes the picture, and <out>.json with the peaks."""
import json
import pathlib
import sys
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize_scalar

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import twod  # noqa: E402
from nmr_ad3.fit import fit_exponential  # noqa: E402
from nmr_ad3.prep import along_leak  # noqa: E402


@dataclass
class Run:
    kind: str
    tau: np.ndarray             # s
    t: np.ndarray               # (blocks, echoes in one), s
    passes: np.ndarray          # (passes, delays, blocks), mV
    recovery_s: float
    leak: np.ndarray            # (passes,), mV: the scale each pass was taken at


def load(path) -> Run:
    d = np.load(path)
    tr = d["scan_trains"] * 1e3                 # passes, delays, scans, blocks
    tau, nb = d["taus_s"], tr.shape[-1]
    ref = int(np.argmax(tau))
    m = len(d["echo_t"]) // nb
    _, cos = along_leak(d["scans"] * 1e3, ref)              # the angle from the whole trains
    if cos == 0.0:                              # no leak to read along: on the water's own direction
        v = tr[:, ref].mean(axis=(0, 1))[: max(1, nb // 3)].mean()
        y = (tr.mean(axis=2) * np.conj(v / abs(v))).real
    else:
        y = np.stack([along_leak(tr[..., b], ref, cos)[0] for b in range(nb)], axis=-1)
    return Run(str(d["kind"]), tau, d["echo_t"][: nb * m].reshape(nb, m), y, float(d["recovery_s"]),
               np.abs(d["scans"][:, :, 0] - d["scans"][:, :, 1]).mean(axis=1) * 1e3 / 2)


def join(runs) -> Run:
    a = runs[0]
    for b in runs[1:]:
        if b.kind != a.kind or b.recovery_s != a.recovery_s or not np.array_equal(a.tau, b.tau) or not np.array_equal(a.t, b.t):
            raise SystemExit("runs joined by + must share kind, delays, recovery and echoes")
    leak = np.concatenate([r.leak for r in runs])
    y = np.concatenate([r.passes for r in runs]) * (leak.mean() / leak)[:, None, None]
    return Run(a.kind, a.tau, a.t, y, a.recovery_s, np.full(len(leak), leak.mean()))


def noise(y, shape):
    """(rms of one block, rms of the part common to a train, along ``shape`` with rms 1), of one pass."""
    r = y - y.mean(axis=0)
    dof = (y.shape[0] - 1) * y.shape[1]
    u = shape / np.linalg.norm(shape)
    along = r @ u
    own = np.sqrt((r - along[..., None] * u).__pow__(2).sum() / dof / (len(u) - 1))
    common = np.sqrt(max((along ** 2).sum() / dof - own ** 2, 0.0) / len(u))
    return float(own), float(common)


def whitener(own, common, shape):
    """W with W C W^T = 1 for C = own^2 1 + common^2 s s^T, s = ``shape`` scaled to rms 1."""
    u = shape / np.linalg.norm(shape)
    big = np.sqrt(own ** 2 + common ** 2 * len(u))
    return (np.eye(len(u)) - np.outer(u, u)) / own + np.outer(u, u) / big


def recovery_kernel(kind, tau, t1, recovery_s, c):
    e = np.exp(-np.outer(tau, 1 / t1))
    amp = c * np.ones_like(t1) if kind == "saturation" else 1 + c * (1 - np.exp(-recovery_s / t1))
    return 1 - amp * e


def one_component(run, y):
    """The best single (amplitude, T1, T2) and the preparation's c, from two one-exponential fits."""
    tm = run.t.mean(axis=1)
    ref = int(np.argmax(run.tau))
    f2 = fit_exponential(tm, y[ref])
    s = y @ np.exp(-tm / f2.t_s) / np.sum(np.exp(-2 * tm / f2.t_s))
    f1 = fit_exponential(run.tau, s, offset=True, p0=(s[0] - s[-1], np.median(run.tau) * 2, s[-1]))
    c = -f1.amplitude / f1.offset
    if run.kind != "saturation":
        c = (c - 1) / (1 - np.exp(-run.recovery_s / f1.t_s))
    return f1.offset, f1.t_s, f2.t_s, float(c)


def grids(run, n=30):
    t = run.t
    return np.geomspace(max(run.tau.min(), 0.02), 2 * run.tau.max(), n), np.geomspace(4 * t[0].mean(), 10 * t.max(), n)


STRENGTHS = np.logspace(-2, 1, 7)           # above 10 the smoothing itself moves a peak to longer T1 (2026-12-24: 2.4 s read 3.6)


def problem(run, y, c, w, g1, g2):
    """The whitened (K1, K2, data) and the numbers those data amount to, for these kernels."""
    k1 = recovery_kernel(run.kind, run.tau, g1, run.recovery_s, c)
    k2 = w @ twod.kernel("t2", run.t.ravel(), g2).reshape(*run.t.shape, len(g2)).mean(axis=1)       # each block's mean
    return k1, k2, y @ w.T, twod._compress(k1, 1e-4, 20)[0].shape[1] * twod._compress(k2, 1e-4, 20)[0].shape[1]


def least_misfit(run, y, c, w, g1, g2):
    """Mean square, in units of the noise, of what no distribution on the grid explains; and how many numbers."""
    k1, k2, d, n = problem(run, y, c, w, g1, g2)
    u1, u2 = twod._compress(k1, 1e-4, 20)[0], twod._compress(k2, 1e-4, 20)[0]
    f = twod.ilt2d(k1, k2, d, 1.0, g1, g2, strengths=[1e-4])[0]
    return float(np.mean((u1.T @ (d - k1 @ f @ k2.T) @ u2) ** 2)), n


def efficiency(run, y, w, g1, g2):
    """The preparation's c: the best fit over all distributions with no T1 under 8 of the shortest delays.  (A
    part that has recovered before the first delay cannot be told from a weaker preparation.)"""
    slow = g1[g1 >= 8 * run.tau.min()]
    return float(minimize_scalar(lambda c: least_misfit(run, y, c, w, slow, g2)[0], bounds=(0.0, 1.2), method="bounded",
                                 options=dict(xatol=0.003)).x)


def invert(run, y, c, w, g1, g2, strength=None):
    """``strength`` given: that smoothing, not a search for it."""
    k1, k2, d, n = problem(run, y, c, w, g1, g2)
    if strength is not None:
        f, a, chi2 = twod.ilt2d(k1, k2, d, 1.0, g1, g2, strengths=[strength])
        return twod.Map2D(run.kind, g1, g2, f, a, chi2, twod._peaks(f, g1, g2, 0.05))
    target = max(least_misfit(run, y, c, w, g1, g2)[0], 1.0) * (1 + np.sqrt(2 / n))
    f, a, chi2 = twod.ilt2d(k1, k2, d, float(np.sqrt(target)), g1, g2, strengths=STRENGTHS)
    chi2 *= target                              # in units of the noise again
    return twod.Map2D(run.kind, g1, g2, f, a, chi2, twod._peaks(f, g1, g2, 0.05))


def process(run, n=30, seed=0):
    y = run.passes.mean(axis=0)
    n_p = len(run.passes)
    s0, t1, t2, c1 = one_component(run, y)
    shape = np.exp(-run.t.mean(axis=1) / t2)
    own, common = noise(run.passes, shape)
    g1, g2 = grids(run, n)
    w = whitener(own / np.sqrt(n_p), common / np.sqrt(n_p), shape)
    c = efficiency(run, y, w, g1, g2)
    m = invert(run, y, c, w, g1, g2)
    # leave one pass out at a time (c again from what is left)
    wj = whitener(own / np.sqrt(n_p - 1), common / np.sqrt(n_p - 1), shape)
    jack = []
    for k in range(n_p):
        z = np.delete(run.passes, k, axis=0).mean(axis=0)
        p = invert(run, z, efficiency(run, z, wj, g1, g2), wj, g1, g2, m.strength).peaks[0]
        jack.append((p.x1, p.x2, p.amplitude_v))
    err = np.sqrt((n_p - 1) * np.var(jack, axis=0))
    # one exact component with this run's noise, inverted the same way
    rng = np.random.default_rng(seed)
    ideal = recovery_kernel(run.kind, run.tau, np.array([t1]), run.recovery_s, c1) * s0 * np.exp(-run.t / t2).mean(axis=1)
    ideal = ideal + rng.normal(0, own / np.sqrt(n_p), ideal.shape) \
        + rng.normal(0, common / np.sqrt(n_p), (len(run.tau), 1)) * shape / np.sqrt(np.mean(shape ** 2))
    return m, dict(t1_s=t1, t2_s=t2, s0_mv=s0, c=c, c_fit=c1, own=own, common=common, err=err, one=invert(run, ideal, c1, w, g1, g2, m.strength))


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out, paths = pathlib.Path(sys.argv[1]), sys.argv[2:]
    cols = min(2, len(paths))
    rows = -(-len(paths) // cols)
    fig = plt.figure(figsize=(7.2 * cols, 6.4 * rows))
    outer = fig.add_gridspec(rows, cols, wspace=0.2, hspace=0.22)
    report = {}
    for col, path in enumerate(paths):
        files = [pathlib.Path(p) for p in path.split("+")]
        run, name = join([load(p) for p in files]), "+".join(p.name for p in files)
        m, q = process(run)
        what = "inversion efficiency" if run.kind != "saturation" else "saturation"
        print(f"{name}: {run.kind}, {run.passes.shape[1]} delays x {run.passes.shape[2]} blocks, {len(run.passes)} passes; noise "
              f"{q['own']:.2f} mV a block and {q['common']:.2f} mV common to a train, per pass; {what} {q['c']:.3f} ({q['c_fit']:.3f} from the fit)")
        print(f"  one-exponential fits: T1 {q['t1_s']:.3f} s, T2 {q['t2_s'] * 1e3:.0f} ms, {q['s0_mv']:.1f} mV")
        print(f"  map: smoothing {m.strength:.2g}, residual {m.chi2:.2f} x the noise power")
        for k, p in enumerate(m.peaks):
            e = f" (+- {q['err'][0]:.2f} s, {q['err'][1] * 1e3:.0f} ms, {q['err'][2]:.1f} mV over the passes)" if k == 0 else ""
            print(f"  peak {k + 1}: {p.fraction * 100:.1f} %, T1 {p.x1:.3f} s, T2 {p.x2 * 1e3:.0f} ms, {p.amplitude_v:.1f} mV{e}")
        o = q["one"].peaks[0]
        print(f"  one exact component at the fits' T1 and T2, with this noise, reads T1 {o.x1:.3f} s, T2 {o.x2 * 1e3:.0f} ms, {o.amplitude_v:.1f} mV")
        report[name] = dict(kind=run.kind, c=q["c"], strength=m.strength, residual=m.chi2, noise_block_mv=q["own"], noise_common_mv=q["common"],
                                 fit=dict(t1_s=q["t1_s"], t2_s=q["t2_s"], s0_mv=q["s0_mv"]), first_peak_err=q["err"].tolist(),
                                 exact_component_reads=dict(t1_s=o.x1, t2_s=o.x2, amplitude_mv=o.amplitude_v),
                                 peaks=[dict(fraction=p.fraction, t1_s=p.x1, t2_s=p.x2, amplitude_mv=p.amplitude_v) for p in m.peaks])
        gs = outer[col // cols, col % cols].subgridspec(2, 2, width_ratios=[4, 1], height_ratios=[1, 4], wspace=0.04, hspace=0.05)
        ax = fig.add_subplot(gs[1, 0])
        top, side = fig.add_subplot(gs[0, 0], sharex=ax), fig.add_subplot(gs[1, 1], sharey=ax)
        x, yv, z = m.grid2 * 1e3, m.grid1, m.f_v / m.f_v.max()
        ax.contourf(x, yv, z, levels=np.linspace(0.05, 1, 20), cmap="Blues")
        one = q["one"].f_v
        ax.contour(x, yv, one / one.max(), levels=[0.5], colors="0.25", linestyles="--", linewidths=1.2)
        ax.plot([], [], "--", color="0.25", lw=1.2, label="half height of one exact component\nwith this run's noise")
        ax.plot(q["t2_s"] * 1e3, q["t1_s"], "+", color="C3", ms=13, mew=2, label="one-exponential fits")
        lo, hi = max(x[0] * 1e-3, yv[0]), min(x[-1] * 1e-3, yv[-1])
        ax.plot([lo * 1e3, hi * 1e3], [lo, hi], ":", color="0.5", lw=1, label="T1 = T2")
        ax.axvline(run.t.max() * 1e3, color="0.75", lw=0.8)
        ax.text(run.t.max() * 1e3 * 0.95, yv[-1] * 0.85, "train's end", rotation=90, ha="right", va="top", color="0.4", fontsize=8)
        ax.set(xscale="log", yscale="log", xlabel="T2 (ms)", ylabel="T1 (s)")
        ax.legend(loc="lower right", fontsize=8)
        ax.grid(alpha=0.25)
        top.plot(x, m.f_v.sum(axis=0), color="C0")
        side.plot(m.f_v.sum(axis=1), yv, color="C0")
        for a in (top, side):
            a.tick_params(labelbottom=False, labelleft=False, left=False, bottom=False)
            for s in a.spines.values():
                s.set_visible(False)
        p = m.peaks[0]
        top.set_title(f"{run.kind} recovery, {run.t.size:,} echoes: T1 {p.x1:.2f} s, T2 {p.x2 * 1e3:.0f} ms ({p.fraction * 100:.0f} %)", fontsize=11)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    out.with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("plot", out)


if __name__ == "__main__":
    main()
