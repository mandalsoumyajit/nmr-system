"""v1 bring-up: gradient scans at different pulse lengths, side by side, no hardware.
Usage: gradient_compare.py <out.png> <run.npz> <run.npz> [...]      (static_gradient.py's files)
Each run is fitted on its own with a log-normal spread of gradients and drawn over its S0.  Runs with the first one's delays are
also compared without any model: if diffusion acts alike in both, their signals differ by one factor only."""
import json
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import static_gradient as sg  # noqa: E402
import gradient_vs_train as gt  # noqa: E402


def same_shape(a, b, ea, eb):
    """(factor b / a, chi2 of 'b = factor x a', degrees of freedom), by total least squares."""
    from scipy.optimize import minimize_scalar
    c2 = lambda q: float(((b - q * a) ** 2 / (eb ** 2 + (q * ea) ** 2)).sum())      # noqa: E731
    r = minimize_scalar(c2, bounds=(0.01, 10), method="bounded")
    return float(r.x), c2(r.x), len(a) - 1


def main():
    out, paths, d = pathlib.Path(sys.argv[1]), [pathlib.Path(p) for p in sys.argv[2:]], sg.water_d(20.0)
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    first, report = None, []
    for i, p in enumerate(paths):
        with np.load(p) as f:
            t90, v = float(f["t90_s"]) * 1e6 if "t90_s" in f else 5.0, float(f["w1_v"]) if "w1_v" in f else 3.8
        te1, m, err, use = gt.scan_points(p)
        fun = lambda q: gt.scan_chi2([(te1, m, err, use)], lambda t: sg.model(t, 1.0, *q, d))      # noqa: B023, E731
        (g, w), (ge, we), c = gt.fit(lambda q: fun(q)[0], [2.0, 0.6], [20, 3])
        one, _, c1 = gt.fit(lambda q: fun((q[0], 0.0))[0], [2.0], [20])
        s0, n = fun((g, w))[1][0], int(use.sum())
        print(f"{p.name}: t90 {t90:g} us, W1 {v:g} V: S0 {s0:.1f} mV, TE1 = tE {m[0]:.1f} mV, median G {g:.2f} +- {ge:.2f} T/m, rms of ln G {w:.2f} +- {we:.2f}, "
              f"chi2 {c:.1f} for {n} points; one gradient {one[0]:.2f} T/m, chi2 {c1:.0f}")
        rec = dict(run=p.name, t90_us=t90, w1_v=v, s0_mv=s0, median_g=g, median_err=ge, rms_ln_g=w, rms_err=we, chi2=c, one_gradient=one[0], one_chi2=c1)
        if first is None:
            first = (p.name, te1, m, err, use)
        elif len(te1) == len(first[1]) and np.allclose(te1, first[1], atol=2e-6):
            q, x, k = same_shape(first[2][use], m[use], first[3][use], err[use])
            print(f"   against {first[0]}, no model: factor {q:.3f}, chi2 {x:.1f} for {k}")
            rec["against_first"] = dict(factor=q, chi2=x, dof=k)
        report.append(rec)
        col, tt = f"C{(0, 3, 2, 1, 4)[i % 5]}", np.linspace(1.5 * sg.TE, te1.max(), 300)
        ax.errorbar(te1[use] * 1e3, m[use] / s0, err[use] / s0, fmt="osD^v"[i % 5], color=col, capsize=3, label=f"t90 {t90:g} us ({p.stem}): median {g:.2f} T/m, spread {w:.2f}")
        ax.plot(tt * 1e3, sg.model(tt, 1.0, g, w, d), color=col, lw=1.5)
    ax.set(yscale="log", ylim=(0.004, 1.4), xlabel="first echo time TE1 (ms)", ylabel="signal / S0", title="Diffusion in the magnet's own gradient, by pulse length")
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    out.with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("plot", out)


if __name__ == "__main__":
    main()
