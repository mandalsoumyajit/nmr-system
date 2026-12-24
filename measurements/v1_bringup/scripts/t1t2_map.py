"""v1 bring-up: a T1-T2 map from t1_ir.py's saved runs (inversion or saturation recovery with a CPMG train at each
delay), no hardware.  The inversion is MR Spin Dynamics' regularised 2D inverse Laplace transform, through
nmr_ad3.twod.ilt2d (nonnegative Tikhonov).  The smoothing is the strongest that costs no more than 4 in the
total chi-squared (2 standard deviations) over the best fit any distribution on the grid gives.
Usage: t1t2_map.py <out.png> <run.npz>[+<run.npz>...] [<run.npz> ...]
Runs joined by + are the same measurement, continued: their passes are put together.
MR Spin Dynamics (github.com/supertjhok/MRSpinDynamics) must be installed, or SPIN_DYNAMICS_SRC must name its
PythonSpinDynamics/src folder.

What a measured run needs beyond the ideal S(tau, t) = sum F (1 - 2 e^-tau/T1) e^-t/T2:
* the transmitter's leak is several times the water, and differs a little from scan to scan in phase and size.  Each
  scan pair is put on the leak's phase and read along it, where a phase error does not show;
* what is left of the leak is FLAT along a train (to 0.3 %), and the water decays.  The rms of that flat part and each
  block's own noise are measured from the scatter of the passes, and the data are whitened with them;
* the overall scale changes from pass to pass and from run to run (by up to 20 % between runs), the leak's with
  the signal's, so each pass is scaled to the same leak;
* the preparation is not ideal.  The train leaves no magnetisation, W = recovery_s follows it, and a pulse of
  efficiency c inverts what has come back:  1 - [1 + c (1 - e^-W/T1)] e^-tau/T1.  A saturation comb leaves a
  fraction 1 - e of the full signal:  1 - e e^-tau/T1.  c (or e) is fitted with the map, over T1 above 8 of the
  shortest delays (0.1 s): a part that recovers faster would look the same as a weaker preparation.
Each peak's error is a jackknife over the passes.  The smoothing widens every peak: the same inversion of one exact
(T1, T2) with the run's noise is drawn as a dashed outline to compare with.  T2 here is the train's effective one; on
water most of its spread is diffusion in the magnet's own gradient (gradient_vs_train.py).
Writes the picture, and <out>.json with the peaks."""
import json
import pathlib
import sys
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize_scalar, nnls

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import twod  # noqa: E402
from nmr_ad3.fit import fit_exponential  # noqa: E402


@dataclass
class Run:
    kind: str
    tau: np.ndarray             # s
    t: np.ndarray               # (blocks, echoes in one), s
    passes: np.ndarray          # (passes, delays, blocks), mV
    recovery_s: float
    leak: np.ndarray            # (passes,), mV: the scale each pass was taken at
    angle_deg: float = 0.0      # between the water and the leak


def load(path, strong=None) -> Run:
    """``strong``: the points with the most signal, which give the water's direction (the three longest delays)."""
    d = np.load(path)
    w, tr = d["scans"] * 1e3, d["scan_trains"] * 1e3            # passes, delays, scans(, blocks)
    tau, nb = d["taus_s"], tr.shape[-1]
    m = len(d["echo_t"]) // nb
    leak = (w[:, :, 0] - w[:, :, 1]) / 2
    pick = np.argsort(tau)[-3:] if strong is None else strong
    ref = w[:, pick].mean(axis=(1, 2))                          # each pass's water, where it is strongest
    if np.abs(leak).mean() < np.abs(ref).mean() / 2:            # W1's gate trimmed (cpmg.GATE_CLOSED): water alone
        z = tr.mean(axis=2) * np.exp(-1j * np.angle(ref))[:, None, None]
        return Run(str(d["kind"]), tau, d["echo_t"][: nb * m].reshape(nb, m), z.real, float(d["recovery_s"]), np.ones(len(w)))
    # on the leak's phase, pair by pair: what is left of the leak is then flat, and across
    z = tr.mean(axis=2) * np.conj(leak / np.abs(leak))[..., None]
    # the water's direction from what decays, which the leak does not
    q = (z - z.mean(axis=-1, keepdims=True))[:, pick].mean(axis=(0, 1))
    v = np.exp(0.5j * np.angle((q ** 2).sum()))
    v = v if (q * np.conj(v)).real @ np.linspace(1, -1, nb) > 0 else -v
    if abs(v.real) < 0.5:
        raise SystemExit(f"{path}: the leak lies {np.degrees(np.arccos(abs(v.real))):.0f} deg from the water, too far to read along it")
    return Run(str(d["kind"]), tau, d["echo_t"][: nb * m].reshape(nb, m), z.real / v.real, float(d["recovery_s"]),
               np.abs(leak).mean(axis=1), float(np.degrees(np.arctan(v.imag / v.real))))


def join(runs) -> Run:
    a = runs[0]
    for b in runs[1:]:
        if b.kind != a.kind or b.recovery_s != a.recovery_s or not np.array_equal(a.tau, b.tau) or not np.array_equal(a.t, b.t):
            raise SystemExit("runs joined by + must share kind, delays, recovery and echoes")
    leak = np.concatenate([r.leak for r in runs])
    y = np.concatenate([r.passes for r in runs]) * (leak.mean() / leak)[:, None, None]
    return Run(a.kind, a.tau, a.t, y, a.recovery_s, np.full(len(leak), leak.mean()),
               float(np.mean([r.angle_deg for r in runs])))


def noise(y):
    """(rms of one block, rms of the flat part common to a train), of one pass."""
    r = y - y.mean(axis=0)
    dof = (y.shape[0] - 1) * y.shape[1]
    flat = r.mean(axis=-1)
    own = np.sqrt(((r - flat[..., None]) ** 2).sum() / dof / (y.shape[2] - 1))
    return float(own), float(np.sqrt(max((flat ** 2).sum() / dof - own ** 2 / y.shape[2], 0.0)))


def whitener(own, common, nb):
    """W with W C W^T = 1 for C = own^2 1 + common^2 (all ones): it discounts the flat part of a train as far as
    the leak makes it uncertain, and keeps what decays."""
    u = np.full(nb, 1 / np.sqrt(nb))
    return (np.eye(nb) - np.outer(u, u)) / own + np.outer(u, u) / np.sqrt(own ** 2 + common ** 2 * nb)


def amplitudes(run, strong=None):
    """(passes, delays): each train's size at t = 0, by least squares on the decay's shape (from the three longest
    delays, or the points ``strong``) with that noise; and the block noise and flat noise."""
    own, common = noise(run.passes)
    x = np.linspace(-1, 1, run.passes.shape[2])
    top = run.passes[:, np.argsort(run.tau)[-3:] if strong is None else strong].mean(axis=(0, 1))
    shape = np.polyval(np.polyfit(x, top, 4), x)
    shape = shape / np.polyval(np.polyfit(x, shape, 4), -1)
    w = whitener(own, common, len(x))
    g = w @ shape
    return (run.passes @ w.T) @ g / (g @ g), own, common


def recovery_kernel(kind, tau, t1, recovery_s, c):
    e = np.exp(-np.outer(tau, 1 / t1))
    amp = c * np.ones_like(t1) if kind == "saturation" else 1 + c * (1 - np.exp(-recovery_s / t1))
    return 1 - amp * e


def one_component(run, y, s=None):
    """The best single (amplitude, T1, T2) and the preparation's c, from two one-exponential fits."""
    tm = run.t.mean(axis=1)
    ref = int(np.argmax(run.tau))
    f2 = fit_exponential(tm, y[ref])
    s = amplitudes(run)[0].mean(axis=0) if s is None else s
    f1 = fit_exponential(run.tau, s, offset=True, p0=(s[0] - s[-1], np.median(run.tau) * 2, s[-1]))
    c = -f1.amplitude / f1.offset
    if run.kind != "saturation":
        c = (c - 1) / (1 - np.exp(-run.recovery_s / f1.t_s))
    return f1.offset, f1.t_s, f2.t_s, float(c)


def grids(run, n=36):
    t = run.t
    return np.geomspace(4 * run.tau.min(), 2 * run.tau.max(), n), np.geomspace(4 * t[0].mean(), 10 * t.max(), n)


STRENGTHS = np.logspace(-3, 1, 9)           # above 10 the smoothing itself moves a peak to longer T1 (2026-12-24: 2.4 s read 3.6)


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
    least = least_misfit(run, y, c, w, g1, g2)[0]
    target = least + 4 * max(least, 1.0) / n
    f, a, chi2 = twod.ilt2d(k1, k2, d, float(np.sqrt(target)), g1, g2, strengths=STRENGTHS)
    chi2 *= target                              # in units of the noise again
    return twod.Map2D(run.kind, g1, g2, f, a, chi2, twod._peaks(f, g1, g2, 0.05))


def decay_shape(run, y, w, g2):
    """chi-squared per degree of freedom of the three longest delays' mean train: one exponential, and any
    nonnegative sum over the grid (no smoothing).  Two different numbers mean more than one T2."""
    top = w @ y[np.argsort(run.tau)[-3:]].mean(axis=0)
    k = w @ twod.kernel("t2", run.t.ravel(), g2).reshape(*run.t.shape, len(g2)).mean(axis=1)
    f, rn = nnls(k, top)

    def one(logt):
        e = w @ np.exp(-run.t / np.exp(logt)).mean(axis=1)
        return float(((top - e * (e @ top) / (e @ e)) ** 2).sum())

    best = minimize_scalar(one, bounds=(np.log(g2[0]), np.log(g2[-1])), method="bounded")
    return dict(one=best.fun / (len(top) - 2), any=float(rn ** 2 / (len(top) - 2 * max(1, (f > 0).sum() // 2))))


def process(run, n=36, seed=0):
    y = run.passes.mean(axis=0)
    n_p = len(run.passes)
    s0, t1, t2, c1 = one_component(run, y)
    own, common = noise(run.passes)
    nb = run.t.shape[0]
    g1, g2 = grids(run, n)
    w = whitener(own / np.sqrt(n_p), common / np.sqrt(n_p), nb)
    c = efficiency(run, y, w, g1, g2)
    m = invert(run, y, c, w, g1, g2)
    decay = decay_shape(run, y, whitener(own / np.sqrt(3 * n_p), common / np.sqrt(3 * n_p), nb), g2)
    # leave one pass out at a time (c again from what is left)
    wj = whitener(own / np.sqrt(n_p - 1), common / np.sqrt(n_p - 1), nb)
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
        + rng.normal(0, common / np.sqrt(n_p), (len(run.tau), 1))
    return m, dict(t1_s=t1, t2_s=t2, s0_mv=s0, c=c, c_fit=c1, own=own, common=common, err=err, decay=decay, one=invert(run, ideal, c1, w, g1, g2, m.strength))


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
              f"{q['own']:.2f} mV a block and {q['common']:.2f} mV flat along a train, per pass; leak {run.angle_deg:.0f} deg from the water; {what} {q['c']:.3f} ({q['c_fit']:.3f} from the fit)")
        print(f"  one-exponential fits: T1 {q['t1_s']:.3f} s, T2 {q['t2_s'] * 1e3:.0f} ms, {q['s0_mv']:.1f} mV")
        k = q["decay"]
        print(f"  the decay of the three longest delays: chi2/dof {k['one']:.2f} as one exponential, {k['any']:.2f} as any sum of them")
        print(f"  map: smoothing {m.strength:.2g}, residual {m.chi2:.2f} x the noise power")
        for k, p in enumerate(m.peaks):
            e = f" (+- {q['err'][0]:.2f} s, {q['err'][1] * 1e3:.0f} ms, {q['err'][2]:.1f} mV over the passes)" if k == 0 else ""
            print(f"  peak {k + 1}: {p.fraction * 100:.1f} %, T1 {p.x1:.3f} s, T2 {p.x2 * 1e3:.0f} ms, {p.amplitude_v:.1f} mV{e}")
        o = q["one"].peaks[0]
        print(f"  one exact component at the fits' T1 and T2, with this noise, reads T1 {o.x1:.3f} s, T2 {o.x2 * 1e3:.0f} ms, {o.amplitude_v:.1f} mV")
        report[name] = dict(kind=run.kind, decay_chi2=q["decay"], c=q["c"], strength=m.strength, residual=m.chi2, noise_block_mv=q["own"], noise_common_mv=q["common"],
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
