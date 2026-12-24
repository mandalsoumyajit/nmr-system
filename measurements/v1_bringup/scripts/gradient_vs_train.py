"""v1 bring-up: does the magnet's own gradient explain the CPMG decay?  No hardware.
Usage: gradient_vs_train.py <out.png> <gradient run.npz>[+<gradient run.npz>...] <T1 run.npz> [<T1 run.npz> ...]
The gradient runs are static_gradient.py's, each fitted with its own S0; the T1 runs are t1_ir.py's, whose trains (all delays together, weighted by the
recovery) give the decay at tE = 130 us.  With a log-normal spread of gradients P(G), diffusion gives
    first echo     S(TE1) = S0 < exp(-(gamma G)^2 D TE1^3 / 12) >
    train          S(t)   = A  < exp(-k (gamma G)^2 D tE^2 t / 12) > exp(-t / T2)
k = 1 for ideal pulses; a random-walk simulation of our 5 and 10 us pulses gives 0.9 to 1.4 (50 to 400 kHz lines).
Printed: P(G) from the scan alone, then from both with k and the water's T2 free, against sums of exponentials."""
import json
import math
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.optimize import least_squares

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import static_gradient as sg  # noqa: E402
import t1t2_map as tm  # noqa: E402

U = np.linspace(-3, 3, 41)
P = np.exp(-U * U / 2) / np.exp(-U * U / 2).sum()


def decay(run):
    """(the decay of the fully recovered signal, its whitener, one block's error), every delay used."""
    own, common = tm.noise(run.passes)
    y = run.passes.mean(axis=0)
    _, t1, _, c = tm.one_component(run, y)
    k = tm.recovery_kernel(run.kind, run.tau, np.array([t1]), run.recovery_s, c)[:, 0]
    f = 1 / math.sqrt((k @ k) * len(run.passes))
    return (k @ y) / (k @ k), tm.whitener(own * f, common * f, y.shape[1]), own * f


def diffusion(t, g, spread, d, k=1.0):
    return np.exp(-np.multiply.outer(t, k * (sg.GAMMA * g * np.exp(spread * U)) ** 2 * d * sg.TE ** 2 / 12)) @ P


def train_chi2(sets, shape):
    """Residuals of every train for shape(t), each with its own amplitude; and the amplitudes."""
    res, amp = [], []
    for run, z, w, _ in sets:
        a, b = w @ shape(run.t).mean(axis=1), w @ z
        amp.append(float(a @ b / (a @ a)))
        res.append(b - amp[-1] * a)
    return np.concatenate(res), amp


def fit(fun, p0, hi):
    b = least_squares(fun, p0, bounds=(1e-4, hi), x_scale=np.abs(p0))
    return b.x, np.sqrt(np.diag(np.linalg.pinv(b.jac.T @ b.jac))), float(2 * b.cost)


def scan_points(path):
    """(TE1, signal, error, whether it is fitted) of one gradient run."""
    te1 = np.load(path)["taus_s"]
    strong = np.argsort(te1)[:3]
    y, _ = sg.first_signal(tm.load(path, strong), te1, sg.water_d(20.0))
    return te1, y.mean(axis=0), np.full(len(te1), math.sqrt(y.var(axis=0, ddof=1).mean() / len(y))), te1 > 1.5 * sg.TE


def scan_chi2(scans, shape):
    """Residuals of every gradient run's fitted points for shape(TE1), each run with its own S0; and the S0s."""
    res, amp = [], []
    for te1, m, err, use in scans:
        a, b = shape(te1[use]) / err[use], m[use] / err[use]
        amp.append(float(a @ b / (a @ a)))
        res.append(b - amp[-1] * a)
    return np.concatenate(res), amp


def main():
    out, d = pathlib.Path(sys.argv[1]), sg.water_d(20.0)
    scans, paths = [scan_points(p) for p in sys.argv[2].split("+")], sys.argv[3:]
    sets = [(r, *decay(r)) for r in map(tm.load, paths)]
    n, n1 = sum(len(s[1]) for s in sets) - len(sets), sum(int(s[3].sum()) for s in scans)

    def both(p):
        g, w, k, t2 = p
        return np.concatenate([scan_chi2(scans, lambda t: sg.model(t, 1.0, g, w, d))[0],
                               train_chi2(sets, lambda t: diffusion(t, g, w, d, k) * np.exp(-t / t2))[0]])

    single, _, c0 = fit(lambda p: scan_chi2(scans, lambda t: sg.model(t, 1.0, p[0], 0.0, d))[0], [2.0], [20])
    scan, scan_e, c = fit(lambda p: scan_chi2(scans, lambda t: sg.model(t, 1.0, *p, d))[0], [2.0, 0.6], [20, 3])
    one, _, c1 = fit(lambda p: train_chi2(sets, lambda t: np.exp(-t / p[0]))[0], [0.5], [9])
    two, _, c2 = fit(lambda p: train_chi2(sets, lambda t: p[2] * np.exp(-t / p[0]) + (1 - p[2]) * np.exp(-t / p[1]))[0], [0.1, 0.7, 0.25], [0.3, 9, 0.9])
    j, je, _ = fit(both, [*scan, 1.2, 2.4], [20, 3, 5, 60])
    r = both(j)
    cs, ct = float((r[:n1] ** 2).sum()), float((r[n1:] ** 2).sum())
    print(f"scans alone, one gradient: {single[0]:.2f} T/m, chi2 {c0:.0f} for {n1} points")
    print(f"scans alone, a spread:     median G {scan[0]:.2f} +- {scan_e[0]:.2f} T/m, rms of ln G {scan[1]:.2f} +- {scan_e[1]:.2f}, chi2 {c:.1f}")
    print(f"trains, one exponential:  T2 {one[0] * 1e3:.0f} ms, chi2 {c1:.0f} for {n - 1}")
    print(f"trains, two exponentials: {two[0] * 1e3:.0f} and {two[1] * 1e3:.0f} ms ({two[2] * 100:.0f} % fast), chi2 {c2:.0f} for {n - 3}")
    print(f"both, a spread:            median G {j[0]:.2f} +- {je[0]:.2f} T/m, rms of ln G {j[1]:.2f} +- {je[1]:.2f}, k {j[2]:.2f} +- {je[2]:.2f}, "
          f"T2 of the water {j[3]:.1f} +- {je[3]:.1f} s; chi2 {cs:.1f} for the scans' {n1} points and {ct:.0f} for the trains' {n}")

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13.5, 5))
    s1, s2 = (scan_chi2(scans, lambda t: sg.model(t, 1.0, *p, d))[1] for p in ((single[0], 0.0), scan))
    tt = np.linspace(1.5 * sg.TE, max(s[0].max() for s in scans), 300)
    for i, (te1, m, err, use) in enumerate(scans):
        q = s2[0] / s2[i]                                       # on the first run's scale
        a1.errorbar(te1[use] * 1e3, m[use] * q, err[use] * q, fmt="os^"[i % 3], color=("C0", "C2", "C1")[i % 3], capsize=3, label=f"measured, scan {i + 1}")
        a1.plot(te1[~use] * 1e3, m[~use] * q, "os^"[i % 3], mfc="none", color=("C0", "C2", "C1")[i % 3],
                label=None if i else "TE1 = tE: other pathways add, not fitted")
    a1.plot(tt * 1e3, sg.model(tt, s2[0], *scan, d), color="C3", lw=1.8, label=f"spread of gradients, median {scan[0]:.1f} T/m")
    a1.plot(tt * 1e3, sg.model(tt, s1[0], single[0], 0, d), "--", color="0.45", lw=1.5, label=f"one gradient, {single[0]:.1f} T/m")
    a1.set(yscale="log", ylim=(0.15, 40), xlabel="first echo time TE1 (ms)", ylabel="signal (mV at CH1)", title="Diffusion scan")
    amps = train_chi2(sets, lambda t: diffusion(t, j[0], j[1], d, j[2]) * np.exp(-t / j[3]))[1]
    t = sets[0][0].t.mean(axis=1)
    mean = np.mean([s[1] / a for s, a in zip(sets, amps)], axis=0)
    e = np.sqrt(np.sum([(s[3] / a) ** 2 for s, a in zip(sets, amps)])) / len(sets)
    x = np.linspace(0, t.max(), 300)
    a2.errorbar(t * 1e3, mean, e, fmt=".", color="C0", ms=5, elinewidth=0.6, label=f"measured, {len(sets)} runs")
    a2.plot(x * 1e3, diffusion(x, j[0], j[1], d, j[2]) * np.exp(-x / j[3]), color="C3", lw=1.8, label="spread of gradients, fitted to both")
    band = [diffusion(x, scan[0], scan[1], d, k) * np.exp(-x / 2.4) for k in (0.9, 1.4)]
    a2.fill_between(x * 1e3, *band, color="C3", alpha=0.18, lw=0, label="predicted from the scans alone (k 0.9-1.4, T2 2.4 s)")
    ref = np.exp(-t / one[0])
    a2.plot(x * 1e3, np.exp(-x / one[0]) * (mean @ ref) / (ref @ ref), "--", color="0.45", lw=1.5, label=f"one exponential, {one[0] * 1e3:.0f} ms")
    a2.set(yscale="log", ylim=(0.25, 1.05), xlabel="time along the CPMG train (ms)", ylabel="signal / signal at 0", title="CPMG decay, tE 130 us")
    for a in (a1, a2):
        a.grid(alpha=0.3, which="both")
        a.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    out.with_suffix(".json").write_text(json.dumps(dict(
        d_m2_s=d, scan=dict(median_g=scan[0], rms_ln_g=scan[1], err=scan_e.tolist(), chi2=c, points=n1, one_gradient=single[0], one_gradient_chi2=c0),
        one_exponential=dict(t2_s=one[0], chi2=c1), two_exponentials=dict(t2_s=two[:2].tolist(), fast=two[2], chi2=c2),
        both=dict(median_g=j[0], rms_ln_g=j[1], k=j[2], t2_s=j[3], err=je.tolist(), chi2_scan=cs, chi2_trains=ct), train_numbers=n), indent=1) + "\n", encoding="utf-8")
    print("plot", out)


if __name__ == "__main__":
    main()
