"""Picture of the v1 holder's insertion guide (results/magnet_holder_v1_guide.png).

    python magnet_holder/render_jig_v1.py

Reads the STL files of build_jig_v1.py and build_holder.py and results/magnet_v1_assembly.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g  # noqa: E402
from magnet_holder import jig_v1 as j  # noqa: E402
from magnet_holder.render_holder_rev4 import read_stl  # noqa: E402

OUT, RES = HERE / "out", HERE.parent / "results"
HOLDER, GUIDE, ROD, BAR, BRASS, INK = "#9fc0b4", "#e8c877", "#4a86d8", "#c0504d", "#a8741a", "#222222"
Z1 = g.Z_OPEN + j.GUIDE_L

def cube(x, y, z0, w, h):
    c = np.array([[a, b, d] for a in (x - w / 2, x + w / 2) for b in (y - w / 2, y + w / 2) for d in (z0, z0 + h)])
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return np.array([[c[i] for i in t] for t in f])

def add(ax, tris, colour, alpha=1.0):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    shade = 0.62 + 0.38 * np.clip(n @ (np.array([-0.4, -0.7, 0.6]) / 1.005), 0, 1)
    rgb = np.array(matplotlib.colors.to_rgb(colour))
    ax.add_collection3d(Poly3DCollection(tris, facecolors=np.c_[shade[:, None] * rgb, np.full(len(shade), alpha)], edgecolors="none"))

def main() -> None:
    holder, guide, rod = (np.asarray(read_stl(OUT / f"{n}.stl"))[:, -3:, :] for n in ("halbach_holder", "v1_guide", "v1_push_rod"))
    bars = {b.name: b for b in g.bars()}
    fig = plt.figure(figsize=(16, 13), dpi=110)

    ax = fig.add_subplot(2, 2, 1, projection="3d", computed_zorder=False)
    x, y = j.channel(bars["top"])

    add(ax, holder, HOLDER)
    add(ax, guide, GUIDE)
    for sx, sy, _ in g.guide_screws():                          # brass screw heads
        a = np.linspace(0, 2 * np.pi, 25)
        rim = np.c_[sx + 2.75 * np.cos(a), sy + 2.75 * np.sin(a)]
        lo, hi = np.c_[rim, np.full(25, g.Z_OPEN + j.PLATE_T)], np.c_[rim, np.full(25, g.Z_OPEN + j.PLATE_T + 3)]
        top = np.tile([sx, sy, g.Z_OPEN + j.PLATE_T + 3], (24, 1))
        add(ax, np.concatenate([np.stack([lo[:-1], lo[1:], hi[1:]], 1), np.stack([lo[:-1], hi[1:], hi[:-1]], 1), np.stack([top, hi[:-1], hi[1:]], 1)]), BRASS)
    add(ax, rod + np.array([x, y, Z1 + 2 + g.BAR_L / 2]), ROD)
    add(ax, cube(x, y, Z1 + 2 - g.BAR_L / 2, g.BAR_W, g.BAR_L), BAR)
    ax.set_xlim(-32, 32), ax.set_ylim(-32, 32), ax.set_zlim(-16, 128)
    ax.set_box_aspect((64, 64, 144), zoom=1.12)
    ax.view_init(24, -62)
    ax.set_axis_off()
    ax.set_title("In use: holder standing on its far face, guide screwed on,\na magnet going into the top bar's channel", fontsize=12)

    ax = fig.add_subplot(2, 2, 2)                                # section y = 0: the right and left bars
    s, F = g.HOLDER_S, j.TAB_HALF
    ax.add_patch(Rectangle((-s, g.Z_FAR), 2 * s, g.Z_OPEN - g.Z_FAR, fc=HOLDER, ec=INK))
    ax.add_patch(Rectangle((-s, g.Z_OPEN), 2 * s, j.GUIDE_L, fc=GUIDE, ec=INK))
    ax.add_patch(Rectangle((-F, Z1 - j.TAB_T), 2 * F, j.TAB_T, fc=GUIDE, ec=INK))
    ax.add_patch(Rectangle((-j.PLATE_HALF, g.Z_OPEN), 2 * j.PLATE_HALF, j.PLATE_T, fc=GUIDE, ec=INK))
    ax.add_patch(Rectangle((-g.X_FLAT, g.Z_FLOOR), 2 * g.X_FLAT, g.Z_OPEN - g.Z_FLOOR, fc="white", ec=INK))
    ax.add_patch(Rectangle((-g.TUBE_HOLE_D / 2, g.Z_FAR), g.TUBE_HOLE_D, g.END_WALL, fc="white", ec=INK))
    pw = g.X_FLAT - j.PLUG_CLEAR
    ax.add_patch(Rectangle((-pw, g.Z_OPEN - j.PLUG_L), 2 * pw, j.PLUG_L, fc=GUIDE, ec=INK))
    for sx in (1, -1):
        a = g.FLOOR_R if sx > 0 else -g.FLOOR_R - 2 * g.POCKET_H
        c = j.FLOOR_R if sx > 0 else -j.FLOOR_R - j.CHANNEL_W
        ax.add_patch(Rectangle((a, g.Z_FLOOR), 2 * g.POCKET_H, g.Z_OPEN - g.Z_FLOOR, fc="white", ec=INK))
        ax.add_patch(Rectangle((c, g.Z_OPEN), j.CHANNEL_W, j.GUIDE_L, fc="white", ec=INK))
        for z in g.SET_SCREW_Z:
            r = g.FLOOR_R + 2 * g.POCKET_H
            ax.add_patch(Rectangle((r if sx > 0 else -s, z - 1.25), s - r, 2.5, fc="#777777", ec=INK))
    ax.add_patch(Rectangle((g.R_C - g.BAR_W / 2, g.Z_FLOOR), g.BAR_W, g.BAR_L, fc=BAR, ec=INK))
    cx = j.channel(bars["left"])[0]
    z = g.Z_OPEN + 2.5
    ax.add_patch(Rectangle((cx - g.BAR_W / 2, z), g.BAR_W, g.BAR_L, fc=BAR, ec=INK))
    ax.add_patch(Rectangle((cx - j.ROD_D / 2, z + g.BAR_L), j.ROD_D, j.ROD_L, fc=ROD, ec=INK))
    ax.add_patch(Rectangle((cx - j.HANDLE_D / 2, z + g.BAR_L + j.ROD_L), j.HANDLE_D, 14, fc=ROD, ec=INK))
    for txt, xy, at in (("push rod", (cx + 2.7, 62), (3, 68)), ("the whole magnet is inside the\nguide before it feels a pull", (cx + 3.2, 30), (3, 54)),
                        ("magnet home, held by\nits set screws", (g.R_C + 3, 4), (25, 14)), ("set screws", (s, -6.5), (25, -8)),
                        ("plug in the bore\nlocates the guide", (3, g.Z_OPEN - 3), (25, 27)), ("tabs keep\nfingers back", (F, Z1 - 2), (25, 43))):
        ax.annotate(txt, xy, at, fontsize=10, va="center", arrowprops=dict(arrowstyle="-", color=INK, lw=0.8))
    ax.set_xlim(-26, 48), ax.set_ylim(-18, 92), ax.set_aspect("equal"), ax.set_axis_off()
    ax.set_title("Cut through the two side magnets", fontsize=12)

    ax = fig.add_subplot(2, 2, 3)                                # loading face
    def rounded(w, h, r, colour, line=INK):
        ax.add_patch(matplotlib.patches.FancyBboxPatch((-w / 2 + r, -h / 2 + r), w - 2 * r, h - 2 * r, boxstyle=f"round,pad={r}", fc=colour, ec=line))
    rounded(2 * j.PLATE_HALF, 2 * j.PLATE_HALF, j.PLATE_R, "#d2ae58")
    rounded(2 * s, 2 * s, 7.0, GUIDE)
    rounded(2 * F, j.TAB_W, j.TAB_R, GUIDE)
    rounded(j.TAB_W, 2 * F, j.TAB_R, GUIDE)
    rounded(2 * s - 0.4, 2 * s - 0.4, 6.8, GUIDE, GUIDE)
    for i, name in enumerate(j.ORDER, 1):
        x, y = j.channel(bars[name])
        ax.add_patch(Rectangle((x - j.CHANNEL_W / 2, y - j.CHANNEL_W / 2), j.CHANNEL_W, j.CHANNEL_W, fc="white", ec=INK))
        ax.text(x, y, str(i), ha="center", va="center", fontsize=15, color=INK)
    for x, y, _ in g.guide_screws():
        ax.add_patch(plt.Circle((x, y), 2.75, fc=BRASS, ec=INK))
        ax.add_patch(matplotlib.patches.RegularPolygon((x, y), 6, radius=1.44, fc="#5a3d0c", ec="none"))
    for ch, x, y in j.letters():
        ax.text(x, y, ch, ha="center", va="center", fontsize=19, weight="bold", color="#b03030" if ch == "N" else "#2458a6")
    ax.set_xlim(-25, 25), ax.set_ylim(-25, 25), ax.set_aspect("equal"), ax.set_axis_off()
    ax.set_title("Loading face: fill in the order 1 to 4, each magnet's poles by the letters\n(brown: the guide's four screws, down on its flared plate)", fontsize=12)

    ax = fig.add_subplot(2, 2, 4)
    data = json.loads((RES / "magnet_v1_assembly.json").read_text())
    for s, c in zip(data["stages"], ("#8a8a8a", "#2a78d6", "#1b9e77", "#c0504d")):
        d = np.array([(r["dz_mm"] - g.BAR_L - g.OPEN_LIP, r["side_N"]) for r in s["rows"]])    # leading end above the face
        ax.plot(d[:, 0], d[:, 1], "-o", ms=4, color=c, lw=2)
        if s["placed"]:
            ax.annotate(f"{len(s['placed']) + 1}: {s['bar']}", d[0], (-6, 0), textcoords="offset points", ha="right", va="center", color=c, fontsize=11)
        else:
            ax.annotate("1: right (nothing to pull it)", d[0], (4, 6), textcoords="offset points", color=c, fontsize=10)
    ax.axvline(0, color=INK, lw=1, ls=":"), ax.axvline(j.GUIDE_L, color=INK, lw=1, ls=":")
    ax.text(0.6, 17.4, "holder's face", fontsize=10), ax.text(j.GUIDE_L - 0.6, 17.4, "guide's loading face", fontsize=10, ha="right")
    ax.set_xlim(-34, 45), ax.set_ylim(0, 18.5)
    ax.set_xlabel("magnet's leading end above the holder's face (mm)"), ax.set_ylabel("sideways pull on the magnet (N)")
    ax.spines[["top", "right"]].set_visible(False), ax.grid(alpha=0.25)
    ax.set_title("Calculated sideways pull on each magnet, on its own line", fontsize=12)
    fig.tight_layout()
    fig.savefig(RES / "magnet_holder_v1_guide.png")

if __name__ == "__main__":
    main()
