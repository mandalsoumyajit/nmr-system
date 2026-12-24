"""v1 bring-up: how well the 180 inverts, for inversion-recovery runs with different pulses, no hardware.
Usage: inversion_compare.py <out.png> <run.npz>[+<run.npz>...] [<run.npz> ...]      (t1_ir.py's files)
The efficiency c is the fraction of the magnetisation present that the 180 turns over (1: all of it).  It is fitted with T1, and
allows for what comes back in the recovery wait:  S(tau) = S_inf (1 - [1 + c (1 - e^-W/T1)] e^-tau/T1).  "Best possible" is the
start of the curve a perfect 180 would give after the same wait."""
import json
import math
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.optimize import curve_fit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t1t2_map as tm  # noqa: E402


def curve(tau, s_inf, t1, c, wait):
    return s_inf * (1 - (1 + c * (1 - np.exp(-wait / t1))) * np.exp(-tau / t1))


def fit(run):
    """(signal, its error, (S_inf, T1, c), their errors, chi2/dof), errors from the passes' scatter."""
    y, _, _ = tm.amplitudes(run)
    m, err = y.mean(axis=0), np.full(len(run.tau), math.sqrt(y.var(axis=0, ddof=1).mean() / len(y)))
    f = lambda t, s, t1, c: curve(t, s, t1, c, run.recovery_s)      # noqa: E731
    p, v = curve_fit(f, run.tau, m, [m.max(), 2.4, 0.5], sigma=err, absolute_sigma=True)
    return m, err, p, np.sqrt(np.diag(v)), float((((m - f(run.tau, *p)) / err) ** 2).sum() / (len(m) - 3))


def main():
    out, report = pathlib.Path(sys.argv[1]), []
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    for i, path in enumerate(sys.argv[2:]):
        files = [pathlib.Path(p) for p in path.split("+")]
        run = tm.join([tm.load(p) for p in files])
        with np.load(files[0]) as z:
            t90, t180 = float(z["t90"]) * 1e6, float(z["t180"] if "t180" in z else 2 * z["t90"]) * 1e6
        m, err, (s, t1, c), e, x = fit(run)
        w = 1 - math.exp(-run.recovery_s / t1)
        name = "+".join(p.stem for p in files)
        print(f"{name}: 90 {t90:g} us, 180 {t180:g} us: efficiency {c:.3f} +- {e[2]:.3f}, T1 {t1:.3f} +- {e[1]:.3f} s, S_inf {s:.1f} mV, "
              f"chi2/dof {x:.2f}; the curve starts at {-c * w * 100:.0f} % of S_inf (best possible {-w * 100:.0f} %), leak {run.angle_deg:.0f} deg")
        report.append(dict(run=name, t90_us=t90, t180_us=t180, efficiency=c, efficiency_err=e[2], t1_s=t1, t1_err_s=e[1], s_inf_mv=s, chi2=x))
        col, tt = f"C{(0, 3, 2, 1)[i % 4]}", np.geomspace(run.tau.min() / 1.5, run.tau.max() * 1.3, 300)
        ax.errorbar(run.tau, m / s, err / s, fmt="osD^"[i % 4], color=col, capsize=3, label=f"90 {t90:g} us, 180 {t180:g} us: efficiency {c:.2f}")
        ax.plot(tt, curve(tt, 1.0, t1, c, run.recovery_s), color=col, lw=1.6)
    ax.plot(tt, curve(tt, 1.0, t1, 1.0, run.recovery_s), "--", color="0.5", lw=1.3, label="a perfect 180")
    ax.axhline(0, color="0.6", lw=0.8)
    ax.set(xscale="log", xlabel="delay tau (s)", ylabel="signal / S_inf", title="Inversion recovery on water, by pulse lengths")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    out.with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("plot", out)


if __name__ == "__main__":
    main()
