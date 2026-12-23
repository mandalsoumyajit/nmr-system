"""Plan view, side elevation and underside of the base with everything on it -> results/base_layout.png.

    python base\\render_base.py section   # cuts the built tiles through the ribs
    python base/render_base.py                                                 # draws

The plan and elevation are drawn from ``geometry.py`` (no CAD kernel needed); the underside panel
from the section the first step writes, if it is there.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base import geometry as g  # noqa: E402
from magnet_holder import geometry as mh  # noqa: E402

C = {"plate": "#d9d4c7", "ad3": "#2e7d32", "adapter": "#1565c0", "afe": "#2e7d6b", "probe": "#6a1b9a",
     "holder": "#b71c1c", "coax": "#ef6c00", "ctrl": "#555555", "grad": "#c2185b"}


def rbox(ax, x0, y0, x1, y1, **kw):
    r = kw.pop("r", 0.0)
    if r:
        ax.add_patch(FancyBboxPatch((x0 + r, y0 + r), x1 - x0 - 2 * r, y1 - y0 - 2 * r,
                                    boxstyle=f"round,pad={r}", **kw))
    else:
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, **kw))


def probe_segments():
    text = g.PROBE_PCB.read_text(encoding="utf-8")
    for b in g._blocks(text, "gr_"):
        if '"Edge.Cuts"' in b:
            s = re.search(r"\(start\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)
            e = re.search(r"\(end\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)
            if s and e:
                yield (g.probe_xy(float(s.group(1)) - 100, float(s.group(2)) - 100),
                       g.probe_xy(float(e.group(1)) - 100, float(e.group(2)) - 100))


def plan(ax):
    for z in (g.ZONE1, g.ZONE2):
        rbox(ax, *z, fc=C["plate"], ec="0.4", lw=0.8, r=g.CORNER_R)
    for _, (x0, y0, x1, y1) in g.WINDOWS:
        rbox(ax, x0, y0, x1, y1, fc="white", ec="0.5", lw=0.6, r=g.WINDOW_R)
    xs = g.X_SPLIT
    ax.axvspan(xs - g.JOINT_WALL, xs + g.JOINT_WALL, color="0.6", alpha=0.25, lw=0)
    ax.axvline(xs, color="0.3", lw=0.8)
    ax.text(xs, g.ZONE1[3] + 2, "butt joint (4 x M3 + nut in slots, 2 keys)", ha="center", fontsize=7)
    for y in g.JOINT_BOLT_Y:
        ax.plot([xs - g.JOINT_WALL, xs + g.JOINT_WALL], [y, y], color="0.2", lw=2)
    ax.text((g.X_START + xs) / 2, g.ZONE1[1] - 6, "tile A", ha="center", fontsize=9, weight="bold")
    ax.text((xs + g.X_END) / 2, g.ZONE1[1] - 6, "tile B", ha="center", fontsize=9, weight="bold")
    # AD3 cradle
    half = g.AD3_W / 2 + g.AD3_CLEAR_Y
    for sy in (+1, -1):
        y0 = g.AD3_Y + sy * half
        rbox(ax, g.WALLS_X[0], min(y0, y0 + sy * g.WALL_T), g.WALLS_X[1], max(y0, y0 + sy * g.WALL_T), fc="0.45", ec="none")
    rbox(ax, g.POST_FRONT_X - g.POST_T, g.AD3_Y - g.POST_W / 2, g.POST_FRONT_X, g.AD3_Y + g.POST_W / 2, fc="0.45", ec="none")
    ax.annotate("", xy=(g.POST_FRONT_X + 6, g.AD3_Y), xytext=(g.POST_FRONT_X - g.POST_T - 6, g.AD3_Y),
                arrowprops=dict(arrowstyle="->", lw=1.4))
    xf = g.AD3_FRONT_NOM
    rbox(ax, xf - g.AD3_L, g.AD3_Y - g.AD3_W / 2, xf, g.AD3_Y + g.AD3_W / 2, fc=C["ad3"], alpha=0.25, ec=C["ad3"], lw=1.2, r=g.AD3_CORNER_R)
    ax.text(xf - 50, g.AD3_Y + 8, "AD3\n(slides +-4.5 mm;\nthumb screw pushes it home)", ha="center", fontsize=7)
    for name, dy in zip(("USB-C", "5 V"), g.AD3_BACK_PLUGS_Y):
        ax.plot([xf - g.AD3_L - 6, xf - g.AD3_L], [g.AD3_Y + dy] * 2, color="k", lw=2)
        ax.text(xf - g.AD3_L - 7, g.AD3_Y + dy, name, ha="right", va="center", fontsize=6)
    rbox(ax, xf, g.ADAPTER_Y - g.ADAPTER / 2, xf + g.ADAPTER, g.ADAPTER_Y + g.ADAPTER / 2, fc=C["adapter"], alpha=0.2,
         ec=C["adapter"], lw=1.2)
    ax.text(xf + 30, g.ADAPTER_Y, "BNC adapter\n(8 mm feet)", ha="center", fontsize=7)
    ax.plot([xf - 4, g.AFE_W * 0 + 2], [g.Y_LINE, g.Y_LINE], ls=":", color="k", lw=0.8)
    # AFE
    rbox(ax, 0, -g.AFE_H, g.AFE_W, 0, fc=C["afe"], alpha=0.18, ec=C["afe"], lw=1.2)
    ax.text(62, -50, "AFE\n(M3 x 8 mm standoffs)", ha="center", fontsize=8)
    # probe board and holder
    for (p0, p1) in probe_segments():
        ax.plot([p0[0], p1[0]], [p0[1], p1[1]], color=C["probe"], lw=1.2)
    ax.text(g.X_PROBE_REAR + 24, g.Y_BORE - 8, "main probe board\n(M2 x 15 mm)", ha="center", fontsize=7, color=C["probe"])
    h0, h1 = g.HOLDER_X
    rbox(ax, h0, g.Y_BORE - mh.HOLDER_S, h1, g.Y_BORE + mh.HOLDER_S, fc=C["holder"], alpha=0.25, ec=C["holder"], lw=1.2)
    for z0 in mh.FOOT_Z:
        x0, x1 = sorted((g.X_C - z0, g.X_C - z0 - mh.FOOT_T))
        rbox(ax, x0, g.Y_BORE - mh.FOOT_HALF_W, x1, g.Y_BORE + mh.FOOT_HALF_W, fc=C["holder"], alpha=0.35, ec="none")
    ax.text(g.X_C, g.Y_BORE + mh.FOOT_HALF_W + 3, "magnet", ha="center", fontsize=7, color=C["holder"])
    ax.plot([g.X_PROBE_REAR - 5, g.X_END], [g.Y_BORE] * 2, ls="-.", color=C["holder"], lw=0.7)
    # holes, and the 14 x 14 mm flat round each M3 insert
    for h in g.holes():
        if h.kind == "m3_insert":
            ax.add_patch(Rectangle((h.x - g.INSERT_FLAT / 2, h.y - g.INSERT_FLAT / 2), g.INSERT_FLAT, g.INSERT_FLAT,
                                   fc="none", ec="0.5", lw=0.5, ls=":"))
            ax.add_patch(Circle((h.x, h.y), g.INSERT[h.kind][0] / 2, fc="#c9a227", ec="k", lw=0.7))
        else:
            ax.add_patch(Circle((h.x, h.y), g.M2_SCREW["clear_d"] / 2, fc="white", ec="k", lw=0.7))
    # cables
    for c in g.cable_report():
        (xa, ya), (xp, yp) = c["afe_xy"], c["probe_xy"]
        col = C["coax"] if "loop_mm" in c else (C["grad"] if "GRAD" in c["afe"] else C["ctrl"])
        ax.plot([xa, xp], [ya, yp], color=col, lw=1.6, alpha=0.9)
        tag = f"{c['afe']} ~{c['loop_mm']:.0f} mm" if "loop_mm" in c else c["afe"]
        ax.text((xa + xp) / 2, (ya + yp) / 2 + 1.5, tag, fontsize=5.5, color=col, ha="center")
    ax.set_aspect("equal")
    ax.set_xlim(g.X_START - 12, g.X_END + 6)
    ax.set_ylim(g.ZONE1[1] - 12, g.ZONE1[3] + 8)
    ax.set_xlabel("X (mm): AD3 -> adapter -> AFE -> probe -> magnet")
    ax.set_ylabel("Y (mm)")
    ax.set_title("System base, plan view (plate top = Z 0)")


def elevation(ax):
    T = g.PLATE_T
    rbox(ax, g.X_START, -T, g.X_END, 0, fc=C["plate"], ec="0.4", lw=0.8)
    ax.axvline(g.X_SPLIT, color="0.4", lw=0.6, ls=":")
    xf = g.AD3_FRONT_NOM
    rbox(ax, xf - g.AD3_L, g.AD3_LIFT, xf, g.AD3_LIFT + g.AD3_H, fc=C["ad3"], alpha=0.3, ec=C["ad3"])
    rbox(ax, g.POST_FRONT_X - g.POST_T, 0, g.POST_FRONT_X, g.POST_H, fc="0.45", ec="none")
    rbox(ax, g.WALLS_X[0], 0, g.WALLS_X[1], g.WALL_H, fc="0.6", ec="none", alpha=0.6)
    rbox(ax, xf, g.ADAPTER_FOOT_H, xf + g.ADAPTER, g.ADAPTER_FOOT_H + g.ADAPTER_PCB_T, fc=C["adapter"], ec="none")
    rbox(ax, xf + g.ADAPTER - 8, 0, xf + g.ADAPTER - 4, g.ADAPTER_FOOT_H, fc=C["adapter"], alpha=0.5, ec="none")
    rbox(ax, 0, g.AFE_STANDOFF_H, g.AFE_W, g.AFE_STANDOFF_H + g.AFE_T, fc=C["afe"], ec="none")
    for x in (4.0, 112.0):
        rbox(ax, x - 2.75, 0, x + 2.75, g.AFE_STANDOFF_H, fc="#c9a227", ec="none")
    ax.text(62, g.AFE_STANDOFF_H + 4, f"AFE on {g.AFE_STANDOFF_H:.0f} mm = adapter's feet", ha="center", fontsize=7)
    x0, x1 = g.X_C - g.PROBE_BOX[2], g.X_C - g.PROBE_BOX[0]
    rbox(ax, x0, g.PROBE_STANDOFF_H, x1, g.PROBE_STANDOFF_H + g.PROBE_T, fc=C["probe"], ec="none")
    for x in (g.X_PROBE_REAR + 2.7, g.X_C - 34.6):
        rbox(ax, x - 2.0, 0, x + 2.0, g.PROBE_STANDOFF_H, fc="#c9a227", ec="none")
    h0, h1 = g.HOLDER_X
    rbox(ax, h0, mh.AXIS_HEIGHT - mh.HOLDER_S, h1, mh.AXIS_HEIGHT + mh.HOLDER_S, fc=C["holder"], alpha=0.3, ec=C["holder"])
    ax.axhline(mh.AXIS_HEIGHT, xmin=0.72, color=C["holder"], lw=0.7, ls="-.")
    ax.text(g.X_C, mh.AXIS_HEIGHT + mh.HOLDER_S + 2, f"bore axis {mh.AXIS_HEIGHT:.2f} mm", ha="center", fontsize=7, color=C["holder"])
    # coax loops: arches over the gap
    za, zp = g.AFE_STANDOFF_H + g.AFE_T, g.PROBE_STANDOFF_H + g.PROBE_T
    for c in g.cable_report():
        if "loop_mm" not in c:
            continue
        xa, xp = c["afe_xy"][0], c["probe_xy"][0]
        t = [i / 40 for i in range(41)]
        rise = 12.0 + c["span_mm"] / 2
        xs = [xa + (xp - xa) * u for u in t]
        zs = [za + (zp - za) * u + 12.0 + rise * math.sin(math.pi * u) for u in t]
        ax.plot([xa, xa], [za, za + 12], color=C["coax"], lw=1.2)
        ax.plot([xp, xp], [zp, zp + 12], color=C["coax"], lw=1.2)
        ax.plot(xs, zs, color=C["coax"], lw=1.2)
    ax.set_aspect("equal")
    ax.set_xlim(g.X_START - 12, g.X_END + 6)
    ax.set_ylim(-T - 4, 70)
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Z (mm)")
    ax.set_title("Side elevation: heights above the plate")


SECTION = HERE / "out" / "base_section.json"


def dump_section() -> None:
    """Cut both built tiles 1 mm above their underside (through the ribs) -> out/base_section.json."""
    from build123d import Box, Pos
    from base.build_base import build
    tiles, _ = build()
    z = -g.PLATE_T + 1.0
    loops = []
    for t, body in tiles.items():
        slab = body & (Pos(0, 0, z) * Box(1000, 400, 0.02))
        for f in slab.faces():
            if abs(f.normal_at().Z) < 0.99 or f.center().Z < z:
                continue
            for w in f.wires():
                loops.append({"tile": t, "pts": [[p.X, p.Y] for p in w.positions([i / 400 for i in range(401)])]})
    SECTION.write_text(json.dumps(loops))
    print("section loops:", len(loops))


def underside(ax) -> None:
    from matplotlib.patches import Polygon as MPoly
    for lp in json.loads(SECTION.read_text()):
        pts = [(x, -y) for x, y in lp["pts"]]          # seen from below: mirrored in Y
        ax.add_patch(MPoly(pts, closed=True, fc="none", ec="k", lw=0.5))
    for h in g.holes():
        ax.text(h.x, -h.y - 7, "M3 insert" if h.kind == "m3_insert" else "M2 c'bore", ha="center", fontsize=5, color="0.3")
    ax.set_aspect("equal")
    ax.set_xlim(g.X_START - 12, g.X_END + 6)
    ax.set_ylim(-g.ZONE1[3] - 6, -g.ZONE1[1] + 6)
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("-Y (mm)")
    ax.set_title(f"Underside, cut 1 mm above it: {g.SKIN:.0f} mm skin on {g.RIB:.0f} mm ribs, {g.PLATE_T:.0f} mm deep; "
                 f"the joint's end walls, bolts and keys at X = {g.X_SPLIT:.1f}")


def main() -> None:
    have = SECTION.exists()
    rows = 3 if have else 2
    fig, axes = plt.subplots(rows, 1, figsize=(16, 10.5 + (5.5 if have else 0)), dpi=130,
                             gridspec_kw={"height_ratios": [1.9, 1, 1.9][:rows]})
    plan(axes[0])
    elevation(axes[1])
    if have:
        underside(axes[2])
    fig.tight_layout()
    out = HERE.parent / "results" / "base_layout.png"
    fig.savefig(out)
    print("wrote", out)


if __name__ == "__main__":
    if sys.argv[1:] == ["section"]:
        dump_section()
    else:
        main()
