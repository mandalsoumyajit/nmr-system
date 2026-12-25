"""Pictures of v1.5: results/magnet_v15_holder.png (section, assembled probe, jig) and results/gradient_v15.png.

    python magnet_holder/render_v15.py

Reads the STL files and results the v1.5 scripts wrote and the two geometry files; needs no CAD kernel.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import PolyCollection  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from magnet_holder import geometry_v15 as g  # noqa: E402
from magnet_holder import jig_v15 as j  # noqa: E402
from magnet_holder.render_holder_rev4 import read_stl  # noqa: E402
from magnet_holder.render_jig_rev4 import arrow_pts  # noqa: E402

RES = ROOT / "results"
BLUE, ORANGE, INK, INK2 = "#2a78d6", "#eb6834", "#0b0b0b", "#52514e"
NYLON, METAL, BOARD = "#d9d4c5", "#b9bcc4", "#4d8f63"
G1 = g.g1


def rounded(ax, x0, y0, x1, y1, r, **kw):
    ax.add_patch(FancyBboxPatch((x0 + r, y0 + r), x1 - x0 - 2 * r, y1 - y0 - 2 * r, boxstyle=f"round,pad={r}", **kw))


def section(ax):
    kw = dict(fc=NYLON, ec=INK2, lw=0.8)
    for s in (1, -1):
        ax.add_patch(Rectangle((min(s * g.S_X * 0.9, s * g.FOOT_HALF_W), -g.SEAT_HEIGHT), g.FOOT_HALF_W - g.S_X * 0.9, g.FOOT_TOP + g.SEAT_HEIGHT, **kw))
    rounded(ax, -g.S_X, -g.S_Y, g.S_X, g.S_Y, g.BODY_R, **kw)
    ax.add_patch(Rectangle((-34, -g.SEAT_HEIGHT - 6), 68, 6, fc="0.8", ec=INK2, lw=0.8))
    ax.text(0, -g.SEAT_HEIGHT - 3, "base, 3 mm lower here than under the probe", ha="center", va="center", fontsize=8, color=INK)
    for k in range(8):
        ax.add_patch(Polygon(g.pocket(k), fc="white", ec=INK2, lw=0.6))
        b = g.bar(k)
        ax.add_patch(Rectangle((b.cx - b.w / 2, b.cy - b.w / 2), b.w, b.w, fc=METAL, ec=INK, lw=0.8))
        ax.add_patch(Polygon(arrow_pts(b.cx, b.cy, b.mx, b.my, 4.8, 0.9, 2.4, 1.8), fc=INK, ec="none"))
    for s in g.screws():
        ax.plot([s.x, -s.dx * g.S_X], [s.y, s.y], color="white", lw=5, solid_capstyle="butt")
        ax.plot([s.x, -s.dx * g.S_X], [s.y, s.y], color=INK2, lw=0.8, ls=(0, (4, 2)))
    rounded(ax, -g.X_FLAT, -g.Y_FLAT, g.X_FLAT, g.Y_FLAT, g.BORE_FILLET, fc="white", ec=INK2, lw=0.8)
    for s in (1, -1):
        y = s * G1.STACK_Y
        ax.add_patch(Rectangle((-g.PADDLE_HALF, min(y, y - s * g.BOARD_T)), 2 * g.PADDLE_HALF, g.BOARD_T, fc=BOARD, ec="none"))
    ax.add_patch(Rectangle((-G1.COIL_W / 2, -G1.COIL_H / 2), G1.COIL_W, G1.COIL_H, fc="none", ec=ORANGE, lw=1.6))
    ax.add_patch(Circle((0, 0), G1.TUBE_OD / 2, fc="#dcebfb", ec=BLUE, lw=1.0))
    ax.annotate("B0", xy=(33, 8), xytext=(25, 8), fontsize=10, va="center", color=INK, arrowprops=dict(arrowstyle="->", color=INK, lw=1.2))
    for txt, xy, at in (("coil", (G1.COIL_W / 2, -2.2), (27, -5)), ("probe boards, 8.8 mm wide", (-4, G1.STACK_Y - 0.4), (-16, 24)),
                        ("5 mm tube", (1.2, 1.8), (13, 24)), ("nylon set screws", (-18, 7), (-33, 14))):
        ax.annotate(txt, xy=xy, xytext=at, fontsize=8, color=INK, ha="center", arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7))
    ax.set_xlim(-36, 36); ax.set_ylim(-30, 27); ax.set_aspect("equal"); ax.set_axis_off()
    ax.set_title("Cross-section: eight 1/4 x 1/4 x 2 in bars in printed nylon", fontsize=11, color=INK)


def solids(ax, items, lim, box, view):
    rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    light = np.array([0.4, -0.6, 0.7]) / np.linalg.norm([0.4, -0.6, 0.7])
    for tri, base, alpha in items:
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        shade = 0.35 + 0.65 * np.abs((n @ rot.T) @ light)
        col = np.clip(np.outer(shade, base) + 0.1, 0, 1)
        ax.add_collection3d(Poly3DCollection(tri @ rot.T, facecolors=np.c_[col, np.full(len(col), alpha)], edgecolors="none"))
    ax.set_xlim(*lim[0]); ax.set_ylim(*lim[1]); ax.set_zlim(*lim[2])
    ax.set_box_aspect(box, zoom=1.12); ax.view_init(*view); ax.set_axis_off()


def bar_tri(x, y, z, w, l):
    c = np.array([[a, b, e] for a in (-1, 1) for b in (-1, 1) for e in (-1, 1)], float) * [w / 2, w / 2, l / 2] + [x, y, z]
    q = [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]]
    return np.array([[c[a], c[b], c[d]] for a, b, d, _ in q] + [[c[a], c[d], c[e]] for a, _, d, e in q])


def jig(ax):
    k = 1
    x0, x1, y0, y1 = j.channel(k)
    x, y, z = (x0 + x1) / 2, (y0 + y1) / 2, g.Z_OPEN + 22 + g.BAR_L / 2
    rod = read_stl(HERE / "out" / "v15_jig_rod.stl")
    a = math.radians(j.rod_turn(k))
    rod = rod @ np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]).T + [x, y, z + g.BAR_L / 2]
    items = [(read_stl(HERE / "out" / "v15_holder.stl"), (0.80, 0.77, 0.68), 1.0), (bar_tri(x, y, z, g.BAR_W, g.BAR_L), (0.85, 0.25, 0.22), 1.0),
             (rod, (0.2, 0.45, 0.8), 1.0), (read_stl(HERE / "out" / "v15_jig_guide.stl"), (0.62, 0.64, 0.68), 0.22)]
    solids(ax, items, ((-32, 32), (-150, 30), (-30, 30)), (64, 180, 60), (22, -40))
    ax.set_title("The jig: guide (transparent) on the holder,\none bar in its channel, the push rod (or a stock strip) behind it", fontsize=11, color=INK, y=0.96)


def loading_face(ax):
    for w, h in ((g.S_X, g.S_Y + j.FLANGE_OUT), (g.S_X + j.FLANGE_OUT, j.FLANGE_X_HALF)):
        rounded(ax, -w, -h, w, h, 2.0, fc=NYLON, ec="none")
    rounded(ax, -g.S_X, -g.S_Y, g.S_X, g.S_Y, 2.0, fc=NYLON, ec="none")
    ax.add_patch(Circle((0, 0), j.CORE_R, fc="white", ec=INK2, lw=0.8))
    for k in range(8):
        x0, x1, y0, y1 = j.channel(k)
        b = g.bar(k)
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="white", ec=INK2, lw=0.8))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, str(j.ORDER.index(g.NAMES[k]) + 1), ha="center", va="center", fontsize=12, color=INK)
        ax.add_patch(Polygon(arrow_pts(*j.arrow_at(k), b.mx, b.my, j.ARROW_L, 1.0, 2.8, 2.2), fc=INK, ec="none"))
    for x, y in g.ears():
        ax.add_patch(Circle((x, y), j.SCREW_HEAD_D / 2, fc="#c9a227", ec=INK2, lw=0.8))
    ax.set_xlim(-32, 32); ax.set_ylim(-32, 32); ax.set_aspect("equal"); ax.set_axis_off()
    ax.set_title("Loading face: the order, and the arrow each bar's S-to-N must match", fontsize=11, color=INK)


def assembled(ax):
    """Side view: what stands where along the bore."""
    y0 = -g.SEAT_HEIGHT
    xs = 1.35 + g.Z_FACE
    ax.add_patch(Polygon([(-40, y0), (xs, y0), (xs, -g.AXIS_HEIGHT), (100, -g.AXIS_HEIGHT), (100, -g.AXIS_HEIGHT - 6), (-40, -g.AXIS_HEIGHT - 6)], fc="0.8", ec=INK2, lw=0.8))
    ax.add_patch(Rectangle((g.Z_FAR, -g.S_Y), g.Z_OPEN - g.Z_FAR, 2 * g.S_Y, fc=NYLON, ec=INK2, lw=0.8))
    ax.add_patch(Rectangle((g.Z_OPEN, -g.S_Y), g.COVER_T, 2 * g.S_Y, fc="#c4bda6", ec=INK2, lw=0.8))
    for z in g.FOOT_Z:
        ax.add_patch(Rectangle((z, y0), g.FOOT_T, g.FOOT_TOP - y0, fc="#c4bda6", ec=INK2, lw=0.8))
    for k in (2, 6):
        b = g.bar(k)
        ax.add_patch(Rectangle((g.Z_FLOOR, b.cy - b.w / 2), g.BAR_L, b.w, fc=METAL, ec=INK, lw=0.8))
        ax.text(-14, b.cy, "2 in bar", ha="center", va="center", fontsize=8)
    ax.add_patch(Rectangle((g.Z_BORE, -g.Y_FLAT), g.Z_OPEN + g.COVER_T - g.Z_BORE, 2 * g.Y_FLAT, fc="white", ec=INK2, lw=0.8))
    ax.add_patch(Rectangle((-G1.X_TIP_FROM_CENTRE, -G1.STACK_Y), 82 + 15 + G1.X_TIP_FROM_CENTRE, g.BOARD_T, fc=BOARD, ec="none"))
    ax.add_patch(Rectangle((-G1.X_TIP_FROM_CENTRE, G1.STACK_Y - g.BOARD_T), 58 + G1.X_TIP_FROM_CENTRE, g.BOARD_T, fc=BOARD, ec="none"))
    ax.add_patch(Rectangle((-5.15, -G1.COIL_H / 2), 10.3, G1.COIL_H, fc="none", ec=ORANGE, lw=1.6))
    for x in (42.5, 47.3, 53.9):
        ax.add_patch(Rectangle((x - 2.5, -G1.STACK_Y + g.BOARD_T), 5, 2 * (G1.STACK_Y - g.BOARD_T), fc="#c9a227", ec=INK2, lw=0.6))
    for x in (54, 93):
        ax.add_patch(Rectangle((x - 2, -g.AXIS_HEIGHT), 4, g.STANDOFF_H, fc="#c9a227", ec=INK2, lw=0.6))
    ax.add_patch(Rectangle((-90, -2.5), 90 + 25, 5, fc="#dcebfb", ec=BLUE, lw=0.8, alpha=0.6))
    for t, xy, at in (("brass spacers, 7.3 mm:\nthey set the gap and carry\nthe gradient's current", (48, 3), (66, 17)), ("15 mm standoffs, as v1", (93, -12), (82, -28)),
                      ("coil", (3, 3.6), (18, 27)), ("cover", (27, 14), (36, 26))):
        ax.annotate(t, xy=xy, xytext=at, fontsize=8, ha="center", color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7))
    ax.set_xlim(-42, 102); ax.set_ylim(-32, 30); ax.set_aspect("equal"); ax.set_axis_off()
    ax.set_title("Side view on the base: magnet, probe and spacers", fontsize=11, color=INK)


def gradient():
    from gradients import winding_v15 as wv
    from gradients.winding_v15 import FP_DIR
    from magnet_holder import model_v15_probe as mp
    t = (FP_DIR / "Winding_v15_Main.kicad_mod").read_text(encoding="utf-8")
    fig = plt.figure(figsize=(14, 9.5), dpi=130)
    gs = fig.add_gridspec(3, 2, width_ratios=[1.75, 1], hspace=0.32, wspace=0.16)
    for i, (ly, name) in enumerate((("In1.Cu", "Layer 2 (in parallel with layer 3)"), ("In2.Cu", "Layer 3"), ("B.Cu", "Layer 4 (back out)"))):
        ax = fig.add_subplot(gs[i, 0])
        ax.add_patch(Rectangle((-14, -g.PADDLE_HALF), 40, 2 * g.PADDLE_HALF, fc="#eef4ee", ec=INK2, lw=0.8))
        polys = []
        for a in re.findall(rf'start (\S+) (\S+)\) \(end (\S+) (\S+)\) \(stroke \(width (\S+)\) \(type solid\)\) \(layer "{ly}"', t):
            x1, y1, x2, y2, w = map(float, a)
            d = math.hypot(x2 - x1, y2 - y1)
            nx, ny = -(y2 - y1) / d * w / 2, (x2 - x1) / d * w / 2
            polys.append([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)])
            ax.add_patch(Circle((x2, y2), w / 2, fc=BLUE, ec="none"))
        ax.add_collection(PolyCollection(polys, fc=BLUE, ec="none"))
        for x, y in wv.VIAS:
            ax.add_patch(Circle((x, y), 0.3, fc=INK, ec="none"))
        ax.set_xlim(-15, 18); ax.set_ylim(5, -5); ax.set_aspect("equal"); ax.tick_params(labelsize=8, colors=INK2)
        ax.set_title(name, fontsize=10, color=INK, loc="left")
        for s in ax.spines.values():
            s.set_visible(False)
        if i == 2:
            ax.set_xlabel("along the bore (mm); the coil's centre is 0", fontsize=9, color=INK2)
    x = np.linspace(-2.4, 2.4, 25)
    ax = fig.add_subplot(gs[:2, 1])
    for v, c, y in (("v1", ORANGE, None), ("v1.5", BLUE, None)):
        p = mp.paths(v)
        b = np.array([mp.field(p, np.array([q * 1e-3, 0, 0]))[0] for q in x]) * 1e6
        b *= np.sign(b[-1] - b[0])
        ax.plot(x, b - b[12], color=c, lw=2)
        ax.text(2.45, (b - b[12])[-1], v, color=INK, fontsize=10, va="center")
    ax.axhline(0, color="0.8", lw=0.8, zorder=0); ax.axvline(0, color="0.8", lw=0.8, zorder=0)
    ax.set_xlim(-2.6, 2.95)
    ax.set_xlabel("across the tube, along B0 (mm)", fontsize=9, color=INK2); ax.set_ylabel("field added to B0 (uT per ampere)", fontsize=9, color=INK2)
    ax.set_title("Field across the sample, from the board files", fontsize=10, color=INK, loc="left")
    ax.tick_params(labelsize=8, colors=INK2)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.suptitle("The v1.5 gradient winding: one on each board, dBx/dx", fontsize=12, color=INK, y=0.96)
    fig.savefig(RES / "gradient_v15.png", bbox_inches="tight")


def main() -> None:
    fig = plt.figure(figsize=(16, 13), dpi=120)
    section(fig.add_subplot(2, 2, 1))
    assembled(fig.add_subplot(2, 2, 2))
    jig(fig.add_subplot(2, 2, 3, projection="3d"))
    loading_face(fig.add_subplot(2, 2, 4))
    fig.tight_layout()
    fig.savefig(RES / "magnet_v15_holder.png")
    gradient()
    print("wrote", RES / "magnet_v15_holder.png", RES / "gradient_v15.png")


if __name__ == "__main__":
    main()
