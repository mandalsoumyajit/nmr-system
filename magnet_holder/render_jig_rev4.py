"""Pictures of the rev-4 holder's assembly jig (results/magnet_holder_rev4_jig.png).

    python magnet_holder\\render_jig_rev4.py

Reads the STL files build_jig_rev4.py and build_holder_rev4.py wrote, jig_rev4.py's geometry and
results/magnet_octet_assembly.json.  Panels: the jig assembled on the holder, a bar in a channel
and the rod behind it (guide drawn transparent); the guide's loading face with its channels,
arrows, notches and keeper pins; the push each bar needs, per stage of filling; and the largest
push toward the open end on a bar already seated, which the keeper pins hold.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
sys.path.insert(0, str(HERE.parent))
from magnet_holder.render_holder_rev4 import read_stl  # noqa: E402

PNG = HERE.parent / "results" / "magnet_holder_rev4_jig.png"
BLUE = "#2a78d6"            # single-series bars
INK, INK2 = "#0b0b0b", "#52514e"


def rounded_square(h: float, r: float, n: int = 12) -> list[tuple[float, float]]:
    pts = []
    for cx, cy, a0 in ((h - r, h - r, 0), (-h + r, h - r, 90), (-h + r, -h + r, 180), (h - r, -h + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def tower_outline(h: float, a: float, r: float, n: int = 12) -> list[tuple[float, float]]:
    """The square tower with its corners cut away over the screws at (+-a, +-a)."""
    corner = [(h, a - r)] + [(a - r * math.sin(t), a - r * math.cos(t)) for t in
                             (math.pi / 2 * i / n for i in range(n + 1))] + [(a - r, h)]
    out = []
    for q in range(4):
        c, s = ((1, 0), (0, 1), (-1, 0), (0, -1))[q]
        out += [(x * c - y * s, x * s + y * c) for x, y in corner]
    return out


def arrow_pts(cx, cy, ux, uy, length, shaft, head_w, head_l):
    """build_holder_rev4.arrow()'s outline, without the CAD kernel."""
    vx, vy = -uy, ux
    pts = [(-length / 2, -shaft / 2), (length / 2 - head_l, -shaft / 2), (length / 2 - head_l, -head_w / 2),
           (length / 2, 0.0), (length / 2 - head_l, head_w / 2), (length / 2 - head_l, shaft / 2), (-length / 2, shaft / 2)]
    return [(cx + a * ux + b * vx, cy + a * uy + b * vy) for a, b in pts]


def main() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.patches import Circle, Polygon as MPoly
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from magnet_holder import geometry_rev4 as g
    from magnet_holder import jig_rev4 as j

    fig = plt.figure(figsize=(17, 13), dpi=120)

    # --- 1. assembled: cradle, body, far plate, guide (transparent), a bar in a channel and the rod
    ax = fig.add_subplot(2, 2, 1, projection="3d")
    rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)          # (x, y, z) -> (x, -z, y): y up
    light = np.array([0.4, -0.6, 0.7]) / np.linalg.norm([0.4, -0.6, 0.7])
    kb = 1                                                            # the bar shown: +x+y
    b = g.bar(kb)
    z_bar = g.Z1 + 18.0 + g.BAR_L / 2                                 # 18 mm short of the end face
    corners = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float)
    quads = [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]]
    bar_v = corners * [b.w / 2, b.w / 2, g.BAR_L / 2] + [b.cx, b.cy, z_bar]
    bar_tri = np.array([[bar_v[q[0]], bar_v[q[1]], bar_v[q[2]]] for q in quads] +
                       [[bar_v[q[0]], bar_v[q[2]], bar_v[q[3]]] for q in quads])
    parts = [("rev4_jig_cradle", (0, 0, 0), (0.82, 0.78, 0.66), 1.0, None),
             ("rev4_body", (0, 0, 0), (0.62, 0.64, 0.68), 1.0, None),
             ("rev4_plate_far", (0, 0, 0), (0.35, 0.35, 0.38), 1.0, None),
             (None, None, (0.85, 0.25, 0.22), 1.0, bar_tri),
             ("rev4_jig_rod", (b.cx, b.cy, z_bar + g.BAR_L / 2), (0.2, 0.45, 0.8), 1.0, None),
             ("rev4_jig_guide", (0, 0, 0), (0.82, 0.78, 0.66), 0.28, None)]
    for name, off, base, alpha, tri in parts:
        if tri is None:
            tri = read_stl(OUT / f"{name}.stl") + np.array(off)
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
        shade = 0.35 + 0.65 * np.abs((nrm @ rot.T) @ light)
        col = np.clip(np.outer(shade, base) + 0.12, 0, 1)
        ax.add_collection3d(Poly3DCollection(tri @ rot.T, facecolors=np.c_[col, np.full(len(col), alpha)], edgecolors="none"))
    ax.set_xlim(-40, 40); ax.set_ylim(-160, 55); ax.set_zlim(-32, 32)
    ax.set_box_aspect((80, 215, 64)); ax.view_init(elev=24, azim=-38); ax.set_axis_off()
    ax.set_title("the jig on the holder: cradle, guide (transparent), a bar in the +x+y channel, the push rod",
                 fontsize=10, color=INK)

    # --- 2. the loading face
    ax = fig.add_subplot(2, 2, 2)
    so = g.S + j.SKIRT_T
    ax.add_patch(MPoly(rounded_square(so, g.BODY_FILLET + j.SKIRT_T), closed=True, fc="0.93", ec="0.55", lw=0.8))
    a, _ = g.PLATE_SCREW
    ax.add_patch(MPoly(tower_outline(g.S, a, j.NOTCH_R), closed=True, fc="0.85", ec=INK, lw=1.0))
    for sx in (1, -1):
        for sy in (1, -1):
            ax.add_patch(Circle((sx * a, sy * a), 1.9, fc="0.6", ec="0.3", lw=0.6))
    for k in range(8):
        ax.add_patch(MPoly(j.channel(k), closed=True, fc="white", ec=INK, lw=0.9))
        cx, cy, mx, my = j.arrow_at(k)
        ax.add_patch(MPoly(arrow_pts(cx, cy, mx, my, j.ARROW_L, j.ARROW_SHAFT, j.ARROW_HEAD_W, j.ARROW_HEAD_L),
                           closed=True, fc="tab:red", ec="none"))
        bk = g.bar(k)
        ax.text(bk.cx, bk.cy, g.NAMES[k], ha="center", va="center", fontsize=7, color=INK2)
    for p in j.pins():
        ax.plot([p.x0, p.x1], [p.y0, p.y1], color=BLUE, lw=2.2, alpha=0.75, solid_capstyle="butt")
    ax.text(-so, so + 4.2, "white: the channels, and the corners cut away over the M2 heads;  "
            "red: magnetisation;", fontsize=8, color=INK)
    ax.text(-so, so + 2.2, f"blue: keeper-pin holes ({j.PIN_HOLE_D:.1f} mm, for 1/8\" brass rod, "
            f"{j.PIN_GAP + j.PIN_HOLE_D / 2:.1f} mm above the end face)", fontsize=8, color=INK)
    ax.set_aspect("equal"); ax.set_xlim(-27, 27); ax.set_ylim(-27, 31.5); ax.grid(alpha=0.15)
    ax.set_title("the guide's loading face", fontsize=10, color=INK)
    ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")

    # --- 3 and 4. the loads, per stage of filling
    asm = json.loads((HERE.parent / "results" / "magnet_octet_assembly.json").read_text(encoding="utf-8"))
    st = asm["stages"]
    names = [f"{i + 1}\n{s['bar']}" for i, s in enumerate(st)]
    x = np.arange(len(st))
    ax = fig.add_subplot(2, 2, 3)
    mid = np.array([s["push_N"]["0.3"] for s in st])
    lo = np.array([s["push_N"]["0.2"] for s in st])
    hi = np.array([s["push_N"]["0.5"] for s in st])
    ax.bar(x, mid, width=0.55, color=BLUE, zorder=2)
    ax.errorbar(x, mid, yerr=[mid - lo, hi - mid], fmt="none", ecolor=INK2, elinewidth=1.0, capsize=4, zorder=3)
    for xi, v in zip(x, hi):
        ax.text(xi, v + 0.4, f"{v:.0f}", ha="center", fontsize=8, color=INK2)
    ax.set_xticks(x, names, fontsize=8)
    ax.set_ylabel("peak push on the rod (N)")
    ax.set_xlabel("stage of filling, and the bar that slides in")
    ax.grid(axis="y", alpha=0.25, zorder=0); ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("push to slide each bar home: friction coefficient 0.3 (whiskers 0.2-0.5, labelled at 0.5); "
                 f"drawn in by at most {max(s['drawn_in_max_N'] for s in st):.1f} N", fontsize=10, color=INK)

    ax = fig.add_subplot(2, 2, 4)
    vals, labs = [], []
    for s in st:
        if s["walk_out"]:
            nm, w = max(s["walk_out"].items(), key=lambda kv: kv[1]["Fz_out_max_N"])
            vals.append(max(w["Fz_out_max_N"], 0.0))
            labs.append(f"{nm}\nmu {w['mu_needed']:.2f}" if w["mu_needed"] < 1 else f"{nm}\nmu {w['mu_needed']:.1f}")
        else:
            vals.append(0.0); labs.append("")
    ax.bar(x, vals, width=0.55, color=BLUE, zorder=2)
    for xi, v, lb in zip(x, vals, labs):
        ax.text(xi, v + 0.04, lb, ha="center", va="bottom", fontsize=7.5, color=INK2)
    ax.set_xticks(x, names, fontsize=8)
    ax.set_ylim(0, max(vals) * 1.35)
    ax.set_ylabel("largest push toward the open end on a seated bar (N)")
    ax.set_xlabel("stage of filling, and the bar that slides in")
    ax.grid(axis="y", alpha=0.25, zorder=0); ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("what the keeper pins hold: the seated bar pushed hardest, and the friction coefficient it needs",
                 fontsize=10, color=INK)

    fig.tight_layout()
    fig.savefig(PNG)
    print("wrote", PNG)


if __name__ == "__main__":
    main()
