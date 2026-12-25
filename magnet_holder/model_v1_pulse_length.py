"""Do longer, more selective pulses find a smaller gradient in v1's magnet?

    python magnet_holder/model_v1_pulse_length.py

The magnet, coil and pulses of model_v1_gradient.py, with the 90 from 2.5 to 160 us (the 180 always 2 t90, the RF field lowered to
match, so the RF power goes as 1 / t90^2).  For each: the gradients |grad B| over the signal (median, 10th and 90th percentile, rms of ln G), what static_gradient.py's
fit would read, and the signal, as a share of what the coil would give with all its water on resonance.  A perfect magnet with the transmitter at
its centre frequency and 25 kHz below it (where the recorded scans fit), one bar 0.1 and 0.3 mm out, and a small sample
(r <= 1 mm, |z| <= 1 mm).  Relaxation and diffusion during the pulses are left out, which matters for the longest ones.
Writes results/magnet_v1_pulse_length.json and .png."""

from __future__ import annotations

import json
import math

import numpy as np

import model_v1_gradient as m

OUT = m.ROOT / "results" / "magnet_v1_pulse_length.json"
T90 = (2.5, 5, 10, 20, 40, 80, 160)                         # us
HARD, DIFF = m.SCANS[1], m.SCANS[1]["d"]


def moved(mm):
    e = np.zeros((4, 7))
    e[0, 0] = mm
    return e


CASES = (("perfect, at the centre frequency", 0.0, 0, 2.1, 7.0), ("perfect, 25 kHz below it", 0.0, -25e3, 2.1, 7.0),
         ("one bar 0.1 mm out, at the centre", 0.1, 0, 2.1, 7.0), ("one bar 0.3 mm out, at the centre", 0.3, 0, 2.1, 7.0),
         ("perfect, small sample, at the centre", 0.0, 0, 1.0, 1.0))


def percentile(x, w, q):
    i = np.argsort(x)
    c = np.cumsum(w[i])
    return np.interp(q, c / c[-1], x[i])


def sweep(mm, offset, r, z, n=300000):
    p = m.water(n, r, z)
    m.B1 = m.coil_b1(p) / m.coil_b1(m.CENTRE)[0]
    b, grad = m.size_and_gradient(m.field(m.with_neighbours(p), moved(mm)) * m.SCALE)
    size = np.linalg.norm(grad, axis=1)
    centre = float(np.linalg.norm(m.field(m.CENTRE, moved(mm)))) * m.SCALE
    df, rows, weights = (b - centre) * m.HZ_PER_T - offset, [], []
    for t in T90:
        w = m.echo_weight(df, t * 1e-6)
        lg = np.log(size)
        mean = np.average(lg, weights=w)
        s = np.array([(w * np.exp(-(m.GAMMA * size) ** 2 * DIFF * te ** 3 / 12)).sum() for te in HARD["te"]]) / w.sum()
        rows.append(dict(t90_us=t, rf_power_over_5us=(5 / t) ** 2, g10_50_90=percentile(size, w, [0.1, 0.5, 0.9]).tolist(),
                         rms_ln_g=float(math.sqrt(np.average((lg - mean) ** 2, weights=w))), scan_reads=m.spread_fit(HARD["te"], s, DIFF),
                         signal_share=float(w.sum() / m.echo_weight(0 * df, t * 1e-6).sum())))
        weights.append(w)
    return rows, size, weights


def main():
    res, keep = dict(measured={"5": m.SCANS[1]["measured"], "10": m.SCANS[2]["measured"]}, cases={}), None
    for name, *case in CASES:
        rows, size, weights = sweep(*case)
        keep = keep or (size, weights)
        res["cases"][name] = rows
        print(name)
        for q in rows:
            print(f"  t90 {q['t90_us']:5g} us  RF power x{q['rf_power_over_5us']:<7.2g} |G| 10/50/90 % " + " ".join(f"{v:.2f}" for v in q["g10_50_90"])
                  + f"  rms ln G {q['rms_ln_g']:.2f}  scan reads {q['scan_reads'][0]:.2f}, {q['scan_reads'][1]:.2f}  signal {q['signal_share']:.3f}")
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    plot(res, *keep)
    print("wrote", OUT)


def plot(res, size, weights):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    ink, grey = "#191919", "#666666"
    plt.rcParams.update({"font.size": 10, "text.color": ink, "axes.labelcolor": grey, "xtick.color": grey, "ytick.color": grey,
                         "axes.edgecolor": "#cccccc"})
    fig = plt.figure(figsize=(14, 7.9), dpi=160, layout="constrained")
    top, low = fig.subfigures(2, 1, height_ratios=[1.75, 1])
    a1, a2, a3 = top.subplots(1, 3, width_ratios=[1.35, 1.1, 0.95])
    shown = list(zip(list(res["cases"])[:4], ("#257de0", "#f47230", "#00b894", "#f2a600"),
                     ("perfect magnet,\nat the centre", "perfect, 25 kHz\nbelow the centre", "one bar\n0.1 mm out", "one bar\n0.3 mm out"),
                     (0, 0.12, -0.13, 0)))
    for name, c, label, dy in shown:
        y = [q["g10_50_90"][1] for q in res["cases"][name]]
        a1.plot(T90, y, color=c, lw=2, marker="o", ms=5)
        a1.text(T90[-1] * 1.12, y[-1] + dy, label, va="center", fontsize=9, linespacing=0.95)
    a1.plot([5, 10], [res["measured"][k][0] for k in ("5", "10")], "D", color=ink, ms=8, mec="white", mew=1.5, zorder=5)
    a1.annotate("measured", (10, res["measured"]["10"][0]), (13, 2.62), fontsize=9, arrowprops=dict(arrowstyle="-", color=grey, lw=0.8))
    a1.set(xscale="log", xlim=(2.2, 620), ylim=(0, 3.7), xlabel="length of the 90° pulse (µs)", ylabel="median |∇B| over the signal (T/m)")
    a1.set_title("The median keeps falling only for a\nperfect magnet, exactly at its centre", loc="left", fontsize=11)
    edges = np.linspace(0, 8, 41)
    for t, c, lw in ((5, "#84b9f3", 2), (20, "#338ced", 2), (160, "#0e3d7e", 2)):
        h = np.histogram(size, edges, weights=weights[T90.index(t)] / weights[T90.index(t)].sum() / (edges[1] - edges[0]))[0]
        a2.stairs(h, edges, color=c, lw=lw, label=f"90° of {t} µs")
    a2.legend(frameon=False)
    a2.set(xlabel="|∇B| (T/m)", ylabel="share of the signal per T/m", xlim=(0, 8), ylim=(0, None))
    a2.set_title("Perfect magnet, at the centre:\nthe strong gradients stay", loc="left", fontsize=11)
    q = [100 * v["signal_share"] for v in res["cases"][list(res["cases"])[0]]]
    a3.plot(T90, q, color="#257de0", lw=2, marker="o", ms=5)
    for t, v in zip(T90, q):
        if t in (5, 10, 160):
            a3.annotate(f"{v:.0f} %", (t, v), (6, 6), textcoords="offset points", fontsize=9)
    a3.set(xscale="log", xlim=(2.2, 260), ylim=(0, None), xlabel="length of the 90° pulse (µs)", ylabel="signal (% of all the water on resonance)")
    a3.set_title("Perfect magnet, at the centre:\nmost of the coil is not excited", loc="left", fontsize=11)
    for a in (a1, a3):
        a.set_xticks([5, 10, 20, 40, 80, 160], ["5", "10", "20", "40", "80", "160"])
        a.minorticks_off()
        a.grid(axis="y", color="#eeeeee")
    maps = low.subplots(1, 4, sharey=True)
    u, v = np.meshgrid(np.linspace(-5, 5, 301), np.linspace(-2.1, 2.1, 127))
    p = np.column_stack([v.ravel(), 0 * v.ravel(), u.ravel()])
    m.B1 = m.coil_b1(p) / m.coil_b1(m.CENTRE)[0]
    size_b = np.linalg.norm(m.field(p) * m.SCALE, axis=1)
    blues = LinearSegmentedColormap.from_list("b", ["#ffffff", "#cce3fd", "#6aabf1", "#2370cd", "#0e3d7e"])
    df = size_b * m.HZ_PER_T - m.F_TX
    for a, t in zip(maps, (5, 10, 40, 160)):
        im = a.pcolormesh(u, v, m.echo_weight(df, t * 1e-6).reshape(u.shape), cmap=blues, vmin=0, vmax=1, rasterized=True)
        a.set(aspect="equal", xlabel="z (mm, along the bore)")
        a.set_title(f"90° of {t} µs", loc="left", fontsize=10.5)
    maps[0].set_ylabel("x (mm, along B0)")
    bar = low.colorbar(im, ax=maps, shrink=0.6, pad=0.01)
    bar.set_label("signal per volume")
    bar.outline.set_visible(False)
    low.suptitle("Where the signal comes from (perfect magnet, at the centre frequency, plane y = 0): an X through the centre, out to the glass",
                 x=0.01, ha="left", fontsize=11)
    for a in (a1, a2, a3, *maps):
        a.spines[["top", "right"]].set_visible(False)
    fig.savefig(OUT.with_suffix(".png"))
    plt.close(fig)


if __name__ == "__main__":
    main()
