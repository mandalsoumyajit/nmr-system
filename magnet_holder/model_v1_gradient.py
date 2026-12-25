"""Is v1's measured static gradient (about 2.3 T/m) a sign of badly placed or badly matched bars?

    python magnet_holder/model_v1_gradient.py [trials per error size = 100]

The diffusion scans (measurements/v1_bringup/scripts/static_gradient.py) give the median |grad B| over the water that the
pulses reach, not one slope over the tube.  This works out what they should read on a perfect v1 magnet, and how large the bars'
errors may be before the scans no longer fit:

* the field: four uniformly magnetised bars (geometry.py), exact closed form, scaled to 17.46 MHz (410 mT) at the centre.
  First checked against the point-dipole result filed in results/magnet_holder_b0.json;
* the scan: hard 90 and 180 pulses (direct echo path) with the 2929SQ-331 coil's B1, transmitting and receiving; water of radius
  2.1 mm, |z| <= 7 mm; each spin loses exp(-(gamma G)^2 D TE1^3 / 12) in its own local gradient G;
* the comparison: the nine fitted points of grad1, grad2 (5 us pulses) and low1 (10 us), one free amplitude each, errors 2 % of the
  point added in quadrature.  The transmitter's offset from the centre frequency is not known, so it is free, wherever the signal is
  at least 0.6 of its largest;
* the errors: one bar off, then random errors on all four, normal, of the rms given.  The field is linear in the errors (the
  error of that is printed).

Limits: errors that cancel, or that all four bars share, do not show in the gradient.  numpy, scipy and matplotlib only.
Writes results/magnet_v1_gradient.json and .png."""

from __future__ import annotations

import json
import math
import os
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")          # the trials run in parallel instead
import numpy as np  # noqa: E402
from scipy.optimize import curve_fit  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from magnet_holder import geometry as g  # noqa: E402

RUNS = ROOT / "measurements" / "v1_bringup" / "2026-12-24_gradient"
OUT = ROOT / "results" / "magnet_v1_gradient.json"
GAMMA = 2.6752218744e8                                      # rad/s/T, 1H
HZ_PER_T = GAMMA / (2 * math.pi)
F_TX = 17.46e6                                              # Hz, the scans' transmitter
BARS = g.bars()
H = 0.02                                                    # mm, step of the finite differences
CHI2_OK = 48.0                                              # 24 degrees of freedom: chi2/dof of 2
MIN_SIGNAL = 0.6
OFFSETS = np.arange(-150, 151, 5) * 1e3                     # Hz, transmitter less centre frequency


# ------------------------------------------------------------------ field
def bar_field(p, w, length, br):
    """B (T) outside a w x w x length bar of remanence vector br, in the bar's own frame (mm)."""
    half, b = (w / 2, w / 2, length / 2), np.zeros_like(p)
    for i in range(3):
        if br[i] == 0:
            continue
        j, k = (i + 1) % 3, (i + 2) % 3
        for si in (1, -1):
            for sj in (1, -1):
                for sk in (1, -1):
                    x, y, z = p[:, i] - si * half[i], p[:, j] - sj * half[j], p[:, k] - sk * half[k]
                    r, q = np.sqrt(x * x + y * y + z * z), si * sj * sk * br[i] / (4 * math.pi)
                    b[:, i] += q * np.arctan2(y * z, x * r)
                    b[:, j] -= q * np.log(z + r)
                    b[:, k] -= q * np.log(y + r)
    return b


def rotation(v):
    t = float(np.linalg.norm(v))
    if t == 0:
        return np.eye(3)
    x, y, z = np.asarray(v) / t
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(t) * k + (1 - math.cos(t)) * k @ k


# one bar's errors: position x, y, z (mm); Br (fraction); bar tilted about x, about y (rad); magnetisation turned about z (rad)
STEPS = np.array([0.05, 0.05, 0.05, 0.01, *[math.radians(1)] * 3])


def field(p, err=None):
    """B (T) at p (mm).  ``err``: (4 bars, 7), as above; the bars in the order of geometry.bars(): right, top, left, bottom."""
    err, b = np.zeros((4, 7)) if err is None else err, np.zeros_like(p)
    for bar, e in zip(BARS, err):
        turn = rotation((e[4], e[5], 0.0))
        br = g.BR_T * (1 + e[3]) * rotation((0.0, 0.0, e[6])) @ np.array([bar.mx, bar.my, 0.0])
        b += bar_field((p - np.array([bar.cx, bar.cy, 0.0]) - e[:3]) @ turn, bar.w, g.BAR_L, br) @ turn.T
    return b


CENTRE = np.zeros((1, 3))
SCALE = F_TX / HZ_PER_T / float(np.linalg.norm(field(CENTRE)))      # to the measured field


def with_neighbours(p):
    return np.concatenate([p] + [p + s * H * np.eye(3)[a] for a in range(3) for s in (1, -1)])


def size_and_gradient(b):
    """|B| (T) and grad |B| (T/m) at n points, from B at with_neighbours(points)."""
    m = np.linalg.norm(b, axis=-1).reshape(7, -1)
    return m[0], np.stack([(m[1 + 2 * a] - m[2 + 2 * a]) / (2 * H * 1e-3) for a in range(3)], axis=1)


# ------------------------------------------------------------------ the water, the coil and the scans
def water(n, r=2.1, z=7.0, seed=1):
    u = np.random.default_rng(seed).random((n, 3))
    rad, t = r * np.sqrt(u[:, 0]), 2 * math.pi * u[:, 1]
    return np.column_stack([rad * np.cos(t), rad * np.sin(t), (2 * u[:, 2] - 1) * z])


def coil_b1(p):
    """|B1| across B0 of a 2929SQ-331 (12 square turns over 9.53 mm), 1 at the centre."""
    hx, hy, b = (7.49 - 0.72) / 2, (7.24 - 0.72) / 2, np.zeros_like(p)
    for z in np.linspace(-9.53 / 2, 9.53 / 2, 12):
        c = [np.array(v) for v in ((hx, -hy, z), (hx, hy, z), (-hx, hy, z), (-hx, -hy, z))]
        for u, v in zip(c, c[1:] + c[:1]):
            r1, r2 = p - u, p - v
            n1, n2 = np.linalg.norm(r1, axis=1), np.linalg.norm(r2, axis=1)
            b += np.cross(r1, r2) * ((n1 + n2) / (n1 * n2 * (n1 * n2 + (r1 * r2).sum(axis=1))))[:, None]
    return np.hypot(b[:, 1], b[:, 2])


P = water(30000)
B1 = coil_b1(P) / coil_b1(CENTRE)[0]


def echo_weight(df, t90):
    """Each spin's share of the first echo, off resonance by df (Hz): 90 x refocusing by t180 = 2 t90 x the coil's reception."""
    w1, dw = math.pi / 2 / t90 * B1, 2 * math.pi * df
    we = np.hypot(w1, dw)
    s, c, a = w1 / we, dw / we, we * t90
    return np.hypot(s * c * (1 - np.cos(a)), s * np.sin(a)) * s * s * (1 - np.cos(2 * a)) / 2 * B1


def load_scans():
    out = []
    for name, t90 in (("grad1", 5e-6), ("grad2", 5e-6), ("low1", 10e-6)):
        d = json.loads((RUNS / f"{name}.json").read_text(encoding="utf-8"))
        y = np.array(d["signal_mv"])[1:]                    # the point at TE1 = tE is left out, as static_gradient.py does
        out.append(dict(t90=t90, te=np.array(d["te1_s"])[1:], y=y, err=np.hypot(d["err_mv"], 0.02 * y), d=d["d_m2_s"],
                        measured=[d["spread"]["median_g_t_per_m"], d["spread"]["rms_ln_g"]]))
    return out


SCANS = load_scans()


def spread_fit(te, s, d):
    """(median G, rms of ln G): the fit of static_gradient.py to a simulated decay."""
    v = np.linspace(-3, 3, 61)
    q = np.exp(-v * v / 2) / np.exp(-v * v / 2).sum()

    def model(t, s0, med, w):
        return s0 * np.exp(-np.multiply.outer((GAMMA * med) ** 2 * d * t ** 3 / 12, np.exp(2 * w * v))) @ q
    return [float(x) for x in curve_fit(model, te, s, [1, 2, 0.6], bounds=(0, [3, 30, 3]))[0][1:]]


def simulate(b, grad, f_centre, offsets=OFFSETS):
    """For each offset: chi2 against the three scans, the signal, and a function giving the scans' own fit there."""
    g2 = (grad ** 2).sum(axis=1)
    loss = [np.exp(-np.outer(s["te"] ** 3, g2 * (GAMMA ** 2 * s["d"] / 12))) for s in SCANS]
    chi2, signal, decays = np.zeros(len(offsets)), np.zeros(len(offsets)), []
    for i, o in enumerate(offsets):
        df, row = b * HZ_PER_T - f_centre - o, []
        weights = {t90: echo_weight(df, t90) for t90 in {s["t90"] for s in SCANS}}
        for s, x in zip(SCANS, loss):
            w = weights[s["t90"]]
            m = x @ w / w.sum()
            a = (m / s["err"] ** 2 @ s["y"]) / (m / s["err"] ** 2 @ m)
            chi2[i] += (((a * m - s["y"]) / s["err"]) ** 2).sum()
            row.append(m)
            if s is SCANS[0]:
                signal[i] = w.mean()
        decays.append(row)
    return chi2, signal, lambda i: [spread_fit(SCANS[k]["te"], decays[i][k], SCANS[k]["d"]) for k in (1, 2)]


def judge(b, grad, centre_b):
    """The best-fitting offset with enough signal: chi2, offset (kHz) and what the 5 us scan would read there."""
    chi2, signal, fit = simulate(b, grad, centre_b * HZ_PER_T)
    i = int(np.argmin(np.where(signal >= MIN_SIGNAL * signal.max(), chi2, np.inf)))
    return dict(chi2=float(chi2[i]), offset_khz=float(OFFSETS[i] / 1e3), reads=fit(i)[0])


# ------------------------------------------------------------------ errors
NEAR = np.concatenate([with_neighbours(CENTRE), with_neighbours(P)])
BASE = JAC = None


def prepare():
    global BASE, JAC
    if JAC is not None:                                     # inherited from the parent process
        return
    BASE = field(NEAR) * SCALE
    JAC = np.zeros((4, 7, len(NEAR), 3), np.float32)
    for i in range(4):
        for j in range(7):
            e = np.zeros((4, 7))
            e[i, j] = STEPS[j]
            JAC[i, j] = (field(NEAR, e) - field(NEAR, -e)) * SCALE / (2 * STEPS[j])


def magnet(err):
    """judge() of the magnet with these errors, and the gradient (T/m) they make at the centre."""
    b = BASE + np.tensordot(err, JAC, 2)
    c, c_grad = size_and_gradient(b[:7])
    return dict(centre_gradient=float(np.linalg.norm(c_grad)), **judge(*size_and_gradient(b[7:]), c[0]))


KINDS = {"position": ((0, 1), 1.0, "mm rms, x and y", (0.02, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3)),
         "strength": ((3,), 0.01, "% rms of Br", (1, 2, 3, 4, 5, 8)),
         "angle": ((4, 5, 6), math.radians(1), "degrees rms, tilt and magnetisation", (0.5, 1, 1.5, 2, 4))}
ONE_BAR = {"position": (0, (0.05, 0.1, 0.15, 0.2, 0.3)), "strength": (3, (2, 4, 6, 9))}


def random_trial(job):
    kind, size, seed = job
    cols, unit, _, _ = KINDS[kind]
    err = np.zeros((4, 7))
    err[:, cols] = np.random.default_rng(seed).normal(size=(4, len(cols))) * size * unit
    return magnet(err)


# ------------------------------------------------------------------ report
def check_field():
    """This field against the filed point-dipole one: B0 and the peak-to-peak over the same sample points."""
    ref = json.loads((ROOT / "results" / "magnet_holder_b0.json").read_text(encoding="utf-8"))["rev3_holder"]
    r, t, z = np.meshgrid(np.linspace(0, 2.1, 6), np.linspace(0, 2 * np.pi, 13)[:-1], np.linspace(-2.5, 2.5, 11), indexing="ij")
    m = np.linalg.norm(field(np.column_stack([(r * np.cos(t)).ravel(), (r * np.sin(t)).ravel(), z.ravel()])), axis=1)
    b0 = float(np.linalg.norm(field(CENTRE)))
    pp = float(np.ptp(m) / b0 * 1e6)
    assert abs(b0 * 1e3 / ref["B0_mT"] - 1) < 1e-4 and abs(pp / ref["sample_pp_ppm"] - 1) < 1e-3, "field disagrees with simulate_b0.py"
    print(f"field check: B0 {b0 * 1e3:.2f} mT (filed {ref['B0_mT']:.2f}), sample {pp:.0f} ppm (filed {ref['sample_pp_ppm']:.0f})")


def perfect():
    b, grad = size_and_gradient(BASE[7:])
    mag, off = np.linalg.norm(grad, axis=1), np.array([-100, -50, -40, -30, -25, -20, -10, 0, 10, 20, 30, 50, 100]) * 1e3
    chi2, signal, fit = simulate(b, grad, F_TX, off)
    rows = []
    print("perfect magnet: the 5 us scan reads (median T/m, rms ln G) | the 10 us scan | chi2 | rms gradient along B0, vertical, bore")
    for i, o in enumerate(off):
        w = echo_weight(b * HZ_PER_T - F_TX - o, 5e-6)
        rms = np.sqrt(w @ grad ** 2 / w.sum())
        five, ten = fit(i)
        rows.append(dict(offset_khz=o / 1e3, reads_5us=five, reads_10us=ten, chi2=chi2[i], signal=signal[i], rms_xyz=rms.tolist()))
        print(f"  {o / 1e3:+5.0f} kHz  {five[0]:.2f}, {five[1]:.2f} | {ten[0]:.2f}, {ten[1]:.2f} | {chi2[i]:6.0f} | {rms.round(2)}")
    near = np.abs(P[:, 2]) <= 2.5
    print(f"  the whole sample, |z| <= 2.5 mm: median {np.median(mag[near]):.2f} T/m")
    return dict(sample_median_t_per_m=float(np.median(mag[near])), scans=rows, best=judge(b, grad, F_TX / HZ_PER_T))


def main():
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    check_field()
    prepare()
    res = dict(f_tx_mhz=F_TX / 1e6, measured=[s["measured"] for s in SCANS], chi2_ok=CHI2_OK, trials=trials, perfect=perfect())
    e = np.zeros((4, 7))
    e[:, :2] = np.random.default_rng(5).normal(size=(4, 2)) * 0.2
    lin = np.linalg.norm(BASE + np.tensordot(e, JAC, 2), axis=1) - np.linalg.norm(field(NEAR, e) * SCALE, axis=1)
    res["linear_model_error_mt"] = float(np.std(lin) * 1e3)
    print(f"linear in the errors: {res['linear_model_error_mt']:.2f} mT rms off at 0.2 mm rms")

    res["one_bar"] = []
    print("one bar (the right one) off: gradient at the centre, chi2 at the best offset, what the 5 us scan reads")
    for kind, (col, sizes) in ONE_BAR.items():
        for v in sizes:
            for sign in (1, -1):
                e = np.zeros((4, 7))
                e[0, col] = sign * v * KINDS[kind][1]
                r = magnet(e)
                res["one_bar"].append(dict(kind=kind, size=sign * v, **r))
                print(f"  {kind:8s} {sign * v:+6.2f}  {r['centre_gradient']:.2f} T/m  chi2 {r['chi2']:5.0f}  reads {r['reads'][0]:.2f} T/m")

    jobs = [(k, v, 100000 * i + 1000 * j + n) for i, (k, x) in enumerate(KINDS.items()) for j, v in enumerate(x[3]) for n in range(trials)]
    with Pool(initializer=prepare) as pool:
        got = pool.map(random_trial, jobs, chunksize=4)
    res["random"], res["by_centre_gradient"] = [], []
    print(f"random errors on all four bars, {trials} magnets each: the share that fits (chi2 < {CHI2_OK:.0f}, < {2 * CHI2_OK:.0f})")
    for k, x in KINDS.items():
        for v in x[3]:
            r = [q for q, j in zip(got, jobs) if j[:2] == (k, v)]
            c = np.array([q["chi2"] for q in r])
            row = dict(kind=k, size=v, unit=x[2], fits=float((c < CHI2_OK).mean()), fits_loosely=float((c < 2 * CHI2_OK).mean()),
                       centre_gradient_median=float(np.median([q["centre_gradient"] for q in r])),
                       reads_median=float(np.median([q["reads"][0] for q in r])))
            res["random"].append(row)
            print(f"  {k:8s} {v:5.3g} {x[2]:36s} fits {row['fits']:.2f}, {row['fits_loosely']:.2f}; centre {row['centre_gradient_median']:.2f}, "
                  f"reads {row['reads_median']:.2f} T/m")
    print("the same magnets, by the gradient their errors make at the centre")
    cg, c = np.array([q["centre_gradient"] for q in got]), np.array([q["chi2"] for q in got])
    for lo, hi in ((0, 0.5), (0.5, 1), (1, 1.5), (1.5, 2), (2, 2.5), (2.5, 3)):
        k = (cg >= lo) & (cg < hi)
        row = dict(from_t_per_m=lo, to_t_per_m=hi, n=int(k.sum()), fits=float((c[k] < CHI2_OK).mean()),
                   fits_loosely=float((c[k] < 2 * CHI2_OK).mean()), reads_median=float(np.median([q["reads"][0] for q, y in zip(got, k) if y])))
        res["by_centre_gradient"].append(row)
        print(f"  {lo:.1f}-{hi:.1f} T/m  n {row['n']:4d}  fits {row['fits']:.2f}, {row['fits_loosely']:.2f}; reads {row['reads_median']:.2f} T/m")
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    plot(OUT.with_suffix(".png"))
    print("wrote", OUT)


def plot(path):
    """|grad B| over the sample, three planes: the perfect magnet, and one bar 0.3 mm out."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.lines import Line2D
    ink, grey, orange, r = "#191919", "#666666", "#f47230", 2.1
    blues = LinearSegmentedColormap.from_list("b", ["#ffffff", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"])
    plt.rcParams.update({"font.size": 10, "text.color": ink, "axes.labelcolor": grey, "xtick.color": grey, "ytick.color": grey,
                         "axes.edgecolor": "#cccccc"})
    moved = np.zeros((4, 7))
    moved[0, 0] = 0.3
    x_, y_, z_ = "x (mm, along B0)", "y (mm, vertical)", "z (mm, along the bore)"
    planes = (("Across the bore, z = 0", 0, 1, x_, y_), ("Along the bore, y = 0", 2, 0, z_, x_), ("Along the bore, x = 0", 2, 1, z_, y_))

    def at(u, v, a, b, err):
        p = np.zeros((u.size, 3))
        p[:, a], p[:, b] = u.ravel(), v.ravel()
        return size_and_gradient(field(with_neighbours(p), err) * SCALE)

    fig, axes = plt.subplots(2, 3, figsize=(14, 8.6), dpi=160, gridspec_kw=dict(width_ratios=[1, 1.45, 1.45]), layout="constrained")
    for row, (name, err) in zip(axes, (("Perfect magnet", None), ("Right-hand bar moved out by 0.3 mm", moved))):
        f0 = float(np.linalg.norm(field(CENTRE, err))) * SCALE
        for ax, (title, a, b, la, lb) in zip(row, planes):
            across = a == 0
            half = 2.3 if across else 3.6
            u, v = np.meshgrid(np.linspace(-half, half, 161), np.linspace(-2.3, 2.3, 131))
            m, gr = at(u, v, a, b, err)
            out = np.hypot(u, v) > r if across else np.abs(v) > r
            size = np.ma.array(np.linalg.norm(gr, axis=1).reshape(u.shape), mask=out)
            im = ax.pcolormesh(u, v, size, cmap=blues, vmin=0, vmax=8, rasterized=True)
            ax.contour(u, v, size, levels=[2.3], colors=ink, linewidths=1.6)
            ax.contour(u, v, np.ma.array(((m - f0) * HZ_PER_T / 1e3).reshape(u.shape), mask=out), levels=[-50, 50], colors=orange,
                       linewidths=1.6, linestyles="--")
            qu, qv = np.meshgrid(np.arange(-half + 0.3, half, 0.55 if across else 0.6), np.arange(-1.8, 1.9, 0.45))
            k = np.hypot(qu, qv) < r - 0.1 if across else np.abs(qv) < r
            gr = at(qu[k], qv[k], a, b, err)[1]
            gr = gr / (np.linalg.norm(gr, axis=1)[:, None] + 1e-9)
            ax.quiver(qu[k], qv[k], gr[:, a], gr[:, b], color="#333333", pivot="mid", scale=26 if across else 32, width=0.004, alpha=0.75)
            if across:
                t = np.linspace(0, 2 * np.pi, 200)
                ax.plot(r * np.cos(t), r * np.sin(t), color=grey, lw=1)
                ax.text(-0.32, 1.16, name, transform=ax.transAxes, fontsize=12.5, fontweight="bold")
            else:
                for s in (1, -1):
                    ax.axhline(s * r, color=grey, lw=1)
                    ax.axvline(s * 2.5, color=grey, lw=0.8, ls=":")
            ax.set(aspect="equal", xlim=(-half, half), ylim=(-2.3, 2.3), xlabel=la, ylabel=lb)
            ax.set_title(title, fontsize=10.5, loc="left")
            ax.spines[["top", "right"]].set_visible(False)
    bar = fig.colorbar(im, ax=axes, shrink=0.7, extend="max", pad=0.015)
    bar.set_label("size of the field gradient |∇B| (T/m)", color=ink)
    bar.outline.set_visible(False)
    fig.legend(handles=[Line2D([], [], color=ink, lw=1.6, label="|∇B| = 2.3 T/m, the measured median"),
                        Line2D([], [], color=orange, lw=1.6, ls="--", label="±50 kHz from the centre: about what the pulses reach"),
                        Line2D([], [], color="#333333", marker=r"$\rightarrow$", ls="", ms=11, label="direction of ∇B (short: out of the plane)"),
                        Line2D([], [], color=grey, lw=1, label="the water (4.2 mm); dotted: |z| = 2.5 mm")],
               loc="outside lower center", ncol=4, frameon=False, fontsize=9.5)
    fig.suptitle("v1 magnet, modelled gradient over the sample (scaled to 410 mT)", x=0.01, ha="left", fontsize=14)
    fig.savefig(path)
    plt.close(fig)


if __name__ == "__main__":
    main()
