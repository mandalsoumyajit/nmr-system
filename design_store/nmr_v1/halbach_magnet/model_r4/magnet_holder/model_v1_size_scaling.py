"""Why larger Halbach dipoles look so much more uniform: v1's design scaled up round the same 5 mm tube.

    python magnet_holder/model_v1_size_scaling.py

Every dimension of v1's four bars is multiplied by a factor, the water staying the same (radius 2.1 mm, |z| <= 2.5 mm), then the bars'
length, their section and their number are changed one at a time, and v2's ring (geometry_rev4.py) is added.  For each: B0, the
spread of |B| over the water on model_long_rods.py's points, the median and 90th percentile of |grad B| over it, and the gradient
that one bar 0.1 mm out, or 1 % strong, makes at the centre.  Exact closed-form bars (model_v1_gradient.py), Br as each design has it
(1.48 T for v1's N52, 1.35 T for v2's N45), otherwise perfect.  v1's and v2's spreads are checked against the filed ones.
Writes results/magnet_v1_size_scaling.json and .png."""

from __future__ import annotations

import json
import math

import numpy as np

import model_v1_gradient as m
from magnet_holder import geometry_rev4 as g4

g = m.g
OUT = m.ROOT / "results" / "magnet_v1_size_scaling.json"
WATER = m.water(40000, 2.1, 2.5)
FACTORS = (1, 1.25, 1.5, 2, 3, 4)


def grid():
    """The points of model_long_rods.water_points()."""
    r, t, z = np.meshgrid(np.linspace(0, 2.1, 6), np.linspace(0, 2 * np.pi, 17)[:-1], np.linspace(-2.5, 2.5, 11), indexing="ij")
    return np.column_stack([(r * np.cos(t)).ravel(), (r * np.sin(t)).ravel(), z.ravel()])


def ring(radii, w=g.BAR_W, length=g.BAR_L, br=g.BR_T):
    """Bars evenly round the bore at these radii (mm), the first on +x, sides along x and y, magnetised at twice their azimuth."""
    out = []
    for k, r in enumerate(radii):
        a = 2 * math.pi * k / len(radii)
        out.append(dict(c=np.array([r * math.cos(a), r * math.sin(a), 0.0]), w=w, length=length,
                        br=br * np.array([round(math.cos(2 * a), 12), round(math.sin(2 * a), 12), 0.0])))
    return out


def field(p, bars):
    return sum(m.bar_field(p - b["c"], b["w"], b["length"], b["br"]) for b in bars)


def study(bars):
    centre = field(m.CENTRE, bars)[0]
    b0 = float(np.linalg.norm(centre))
    size = np.linalg.norm(m.size_and_gradient(field(m.with_neighbours(WATER), bars))[1], axis=1)

    def error_gradient(**change):
        off = [dict(bars[0], **change), *bars[1:]]
        return float(np.linalg.norm(m.size_and_gradient(field(m.with_neighbours(m.CENTRE), off))[1]))
    face = min(float(np.hypot(*np.maximum(abs(b["c"][:2]) - b["w"] / 2, 0))) for b in bars)      # nearest magnet from the axis
    return dict(b0_mt=b0 * 1e3, spread_ppm=float(np.ptp(np.linalg.norm(field(grid(), bars), axis=1)) / b0 * 1e6),
                median_g=float(np.median(size)), g90=float(np.percentile(size, 90)), water_over_face=2.1 / face,
                g_bar_out_0p1mm=error_gradient(c=bars[0]["c"] + [0.1, 0, 0]), g_bar_1pct=error_gradient(br=1.01 * bars[0]["br"]),
                magnet_cm3=len(bars) * bars[0]["w"] ** 2 * bars[0]["length"] / 1e3)


def main():
    r, w, n = g.R_C, g.BAR_W, g.BAR_L
    cases = {f"v1 x {f:g}": ring([f * r] * 4, f * w, f * n) for f in FACTORS}
    cases |= {"v1, bars twice as long": ring([r] * 4, w, 2 * n), "v1, bars four times as long": ring([r] * 4, w, 4 * n),
              "v1, section x 2, same length": ring([2 * r] * 4, 2 * w, n),
              "eight v1 bars, ring of 11 mm": ring([11.0] * 8), "eight, 11 mm, twice as long": ring([11.0] * 8, w, 2 * n),
              "v2 (eight, 13.1 / 13.4 mm, 2 in)": ring([g4.R_AX, g4.R_DG] * 4, g4.BAR_W, g4.BAR_L, g4.BR_T)}
    res = {k: study(v) for k, v in cases.items()}
    v1, v2 = res["v1 x 1"], res["v2 (eight, 13.1 / 13.4 mm, 2 in)"]
    rods, octet = (json.loads((m.ROOT / "results" / f"magnet_{f}.json").read_text(encoding="utf-8")) for f in ("long_rods", "octet_axial"))
    for name, q, filed in (("v1", v1, rods["designs"]["rev3: 1in N52 square bars"]["water_pp_ppm"]), ("v2", v2, octet["by_f0"]["16.5"]["stats"]["water_pp_ppm"])):
        print(f"check, {name}: {q['spread_ppm']:.0f} ppm, filed {filed:.0f}")
        assert abs(q["spread_ppm"] / filed - 1) < 0.02
    for k, q in res.items():
        print(f"{k:34s} B0 {q['b0_mt']:4.0f} mT  spread {q['spread_ppm']:6.0f} ppm  |G| median {q['median_g']:.3f}, 90 % {q['g90']:.3f} T/m"
              f"  | 0.1 mm {q['g_bar_out_0p1mm']:.3f}, 1 % {q['g_bar_1pct']:.3f} T/m | water {100 * q['water_over_face']:.0f} % of the way  {q['magnet_cm3']:.1f} cm3")
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    plot(res)
    print("wrote", OUT)


def plot(res):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, grey, blue = "#191919", "#666666", "#257de0"
    plt.rcParams.update({"font.size": 10, "text.color": ink, "axes.labelcolor": grey, "xtick.color": grey, "ytick.color": grey,
                         "axes.edgecolor": "#cccccc"})
    fig, (a, b) = plt.subplots(1, 2, figsize=(13.5, 5), dpi=160, layout="constrained", width_ratios=[1, 1.15])
    rows = [res[f"v1 x {f:g}"] for f in FACTORS]
    for key, c, label in (("median_g", blue, "perfect magnet:\nmedian over the water"), ("g_bar_out_0p1mm", "#f47230", "one bar 0.1 mm out:\nadded at the centre"),
                          ("g_bar_1pct", "#00b894", "one bar 1 % strong:\nadded at the centre")):
        y = [q[key] for q in rows]
        a.plot(FACTORS, y, color=c, lw=2, marker="o", ms=5)
        a.text(4.2, y[-1], label, va="center", fontsize=9, linespacing=0.95)
    a.set(xscale="log", yscale="log", xlim=(0.93, 8.6), ylim=(0.03, 5), xlabel="size of the magnet, times v1's", ylabel="field gradient (T/m)")
    a.set_xticks([1, 1.5, 2, 3, 4], ["1", "1.5", "2", "3", "4"])
    a.set_yticks([0.03, 0.1, 0.3, 1, 3], ["0.03", "0.1", "0.3", "1", "3"])
    a.minorticks_off()
    a.grid(axis="y", color="#eeeeee")
    a.set_title("v1's design scaled up round the same 5 mm tube, B0 unchanged", loc="left", fontsize=11)
    names = ["v1 x 1", "v1, bars twice as long", "v1, section x 2, same length", "eight v1 bars, ring of 11 mm", "eight, 11 mm, twice as long", "v1 x 2",
             "v2 (eight, 13.1 / 13.4 mm, 2 in)"]
    y = np.arange(len(names))[::-1]
    v = [res[k]["median_g"] for k in names]
    b.barh(y, v, height=0.55, color=blue)
    for i, k in zip(y, names):
        b.text(res[k]["median_g"] + 0.05, i, f"{res[k]['median_g']:.2f} T/m, {res[k]['b0_mt']:.0f} mT", va="center", fontsize=9)
    b.set_yticks(y, ["v1", *names[1:5], "v1, everything x 2", names[6]], color=ink)
    b.tick_params(axis="y", length=0)
    b.set(xlim=(0, max(v) * 1.3), xlabel="median |∇B| over the water (T/m)")
    b.set_title("Length or number of bars alone helps little", loc="left", fontsize=11)
    for x in (a, b):
        x.spines[["top", "right"]].set_visible(False)
    fig.savefig(OUT.with_suffix(".png"))
    plt.close(fig)


if __name__ == "__main__":
    main()
