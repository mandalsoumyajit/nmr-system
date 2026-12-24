"""v1 bring-up: does the magnet's own gradient explain the CPMG decay?  No hardware.
Usage: gradient_vs_train.py <out.png> <gradient run.npz> <T1 run.npz> [<T1 run.npz> ...]
The gradient run is static_gradient.py's; the T1 runs are t1_ir.py's, whose trains (all delays together, weighted by the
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


def main():
    out, gpath, paths, d = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3:], sg.water_d(20.0)
    te1 = np.load(gpath)["taus_s"]
    strong = np.argsort(te1)[:3]
    y, _, _ = tm.amplitudes(tm.load(gpath, strong), strong)
    m, err, (_, (scan, scan_err, _)) = sg.fit(te1, y, d)
    use = te1 > 1.5 * sg.TE
    sets = [(r, *decay(r)) for r in map(tm.load, paths)]
    n = sum(len(s[1]) for s in sets) - len(sets)

    def both(p):
        g, w, s0, k, t2 = p
        return np.concatenate([(sg.model(te1[use], s0, g, w, d) - m[use]) / err[use],
                               train_chi2(sets, lambda t: diffusion(t, g, w, d, k) * np.exp(-t / t2))[0]])

    one, one_e, c1 = fit(lambda p: train_chi2(sets, lambda t: np.exp(-t / p[0]))[0], [0.5], [9])
    two, two_e, c2 = fit(lambda p: train_chi2(sets, lambda t: p[2] * np.exp(-t / p[0]) + (1 - p[2]) * np.exp(-t / p[1]))[0], [0.1, 0.7, 0.25], [0.3, 9, 0.9])
    j, je, _ = fit(both, [scan[1], scan[2], scan[0], 1.2, 2.4], [20, 3, 100, 5, 60])
    r = both(j)
    cs, ct = float((r[:use.sum()] ** 2).sum()), float((r[use.sum():] ** 2).sum())
    print(f"scan alone:  median G {scan[1]:.2f} +- {scan_err[1]:.2f} T/m, rms of ln G {scan[2]:.2f} +- {scan_err[2]:.2f}")
    print(f"trains, one exponential:  T2 {one[0] * 1e3:.0f} ms, chi2 {c1:.0f} for {n - 1}")
    print(f"trains, two exponentials: {two[0] * 1e3:.0f} and {two[1] * 1e3:.0f} ms ({two[2] * 100:.0f} % fast), chi2 {c2:.0f} for {n - 3}")
    print(f"both, spread of gradients: median G {j[0]:.2f} +- {je[0]:.2f} T/m, rms of ln G {j[1]:.2f} +- {je[1]:.2f}, k {j[3]:.2f} +- {je[3]:.2f}, "
          f"T2 of the water {j[4]:.1f} +- {je[4]:.1f} s; chi2 {cs:.0f} for the scan's {use.sum()} points and {ct:.0f} for the trains' {n}")

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13.5, 5))
    tt = np.linspace(1.5 * sg.TE, te1.max(), 300)
    a1.errorbar(te1[use] * 1e3, m[use], err[use], fmt="o", color="C0", capsize=3, label="measured")
    a1.plot(te1[~use] * 1e3, m[~use], "o", mfc="none", color="C0", label="TE1 = tE: other pathways add, not fitted")
    a1.plot(tt * 1e3, sg.model(tt, *scan, d), color="C3", lw=1.8, label=f"spread of gradients, median {scan[1]:.1f} T/m")
    p1 = least_squares(lambda p: (sg.model(te1[use], *p, 0, d) - m[use]) / err[use], [20, 2]).x
    a1.plot(tt * 1e3, sg.model(tt, *p1, 0, d), "--", color="0.45", lw=1.5, label=f"one gradient, {p1[1]:.1f} T/m")
    a1.set(yscale="log", ylim=(0.15, 40), xlabel="first echo time TE1 (ms)", ylabel="signal (mV at CH1)", title="Diffusion scan")
    amps = train_chi2(sets, lambda t: diffusion(t, j[0], j[1], d, j[3]) * np.exp(-t / j[4]))[1]
    t = sets[0][0].t.mean(axis=1)
    mean = np.mean([s[1] / a for s, a in zip(sets, amps)], axis=0)
    e = np.sqrt(np.sum([(s[3] / a) ** 2 for s, a in zip(sets, amps)])) / len(sets)
    x = np.linspace(0, t.max(), 300)
    a2.errorbar(t * 1e3, mean, e, fmt=".", color="C0", ms=5, elinewidth=0.6, label=f"measured, {len(sets)} runs")
    a2.plot(x * 1e3, diffusion(x, j[0], j[1], d, j[3]) * np.exp(-x / j[4]), color="C3", lw=1.8, label="spread of gradients, fitted to both")
    band = [diffusion(x, scan[1], scan[2], d, k) * np.exp(-x / 2.4) for k in (0.9, 1.4)]
    a2.fill_between(x * 1e3, *band, color="C3", alpha=0.18, lw=0, label="predicted from the scan alone (k 0.9-1.4, T2 2.4 s)")
    ref = np.exp(-t / one[0])
    a2.plot(x * 1e3, np.exp(-x / one[0]) * (mean @ ref) / (ref @ ref), "--", color="0.45", lw=1.5, label=f"one exponential, {one[0] * 1e3:.0f} ms")
    a2.set(yscale="log", ylim=(0.25, 1.05), xlabel="time along the CPMG train (ms)", ylabel="signal / signal at 0", title="CPMG decay, tE 130 us")
    for a in (a1, a2):
        a.grid(alpha=0.3, which="both")
        a.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    out.with_suffix(".json").write_text(json.dumps(dict(
        d_m2_s=d, scan=dict(median_g=scan[1], rms_ln_g=scan[2], err=scan_err[1:].tolist()),
        one_exponential=dict(t2_s=one[0], chi2=c1), two_exponentials=dict(t2_s=two[:2].tolist(), fast=two[2], chi2=c2),
        both=dict(median_g=j[0], rms_ln_g=j[1], k=j[3], t2_s=j[4], err=je[[0, 1, 3, 4]].tolist(), chi2_scan=cs, chi2_trains=ct), train_numbers=n), indent=1) + "\n", encoding="utf-8")
    print("plot", out)


if __name__ == "__main__":
    main()
