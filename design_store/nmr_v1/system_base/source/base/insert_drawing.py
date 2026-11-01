"""The 2-D insert drawings JLC3DP's threaded-insert service asks for with the order, one per tile:
``base/out/base_tile_A_inserts.pdf``/``.png`` and ``base_tile_B_inserts.pdf``/``.png``.

    python base\\insert_drawing.py

Each shows the tile's top face (cut from the exported STEP 1.5 mm below the top, under the
engraving), every insert numbered with its type and position from the tile's corner, and for tile
A the push post's insert, which goes in sideways.  Run build_base.py first.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Polygon as MPoly, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base import geometry as g  # noqa: E402

OUT = HERE / "out"
HOLE = f"{g.INSERT['m3_insert'][0]} mm x {g.INSERT['m3_insert'][1]} mm deep"


def top_loops(tile: str):
    """The tile's outline, windows and holes, 1.5 mm below its top face; and its bounding box."""
    from build123d import Box, Pos, import_step
    body = import_step(str(OUT / f"base_tile_{tile}.step"))
    z = -1.5
    slab = body & (Pos(0, 0, z) * Box(1000, 400, 0.02))
    loops = []
    for f in slab.faces():
        if abs(f.normal_at().Z) < 0.99 or f.center().Z < z:
            continue
        for w in f.wires():
            pts = []
            for e in w.order_edges():               # straight edges by their ends, so corners stay square
                n = 1 if e.geom_type.name == "LINE" else 24
                pts += [(p.X, p.Y) for p in e.positions([i / n for i in range(n + 1)])]
            loops.append(pts)
    return loops, body.bounding_box()


def inserts(tile: str) -> list[dict]:
    lo, hi = g.tile_ranges()[tile]
    out = [{"name": h.name, "x": h.x, "y": h.y, "face": "top face", "axis": "vertical (-Z)"}
           for h in g.holes() if h.kind == "m3_insert" and lo <= h.x <= hi]
    if lo <= g.POST_FRONT_X <= hi:
        out.append({"name": "push post", "x": g.POST_FRONT_X - g.POST_T, "y": g.AD3_Y,
                    "face": "post's back face", "axis": f"horizontal (+X), {g.PUSH_Z:.1f} mm above the top face"})
    return out


def draw(tile: str) -> None:
    loops, bb = top_loops(tile)
    x0, y0 = bb.min.X, bb.min.Y
    rows = inserts(tile)
    fig = plt.figure(figsize=(16.5, 11.7), dpi=110)             # A3 landscape
    ax = fig.add_axes([0.04, 0.33, 0.92, 0.6])
    for lp in loops:
        ax.add_patch(MPoly([(x - x0, y - y0) for x, y in lp], closed=True, fc="none", ec="k", lw=0.7))
    for i, r in enumerate(rows, 1):
        x, y = r["x"] - x0, r["y"] - y0
        if r["face"] == "top face":
            ax.add_patch(Circle((x, y), 4.0, fc="none", ec="tab:red", lw=1.6))
            ax.add_patch(Rectangle((x - g.INSERT_FLAT / 2, y - g.INSERT_FLAT / 2), g.INSERT_FLAT, g.INSERT_FLAT,
                                   fc="none", ec="tab:red", lw=0.6, ls=":"))
            ax.annotate(f"{i}", xy=(x, y), xytext=(x + 10, y + 10), color="tab:red", fontsize=14, weight="bold",
                        arrowprops=dict(arrowstyle="-", color="tab:red", lw=1.0))
        else:
            ax.add_patch(Rectangle((x - 2, y - g.POST_W / 2), 2 + g.POST_T, g.POST_W, fc="none", ec="tab:red", lw=1.6))
            ax.annotate(f"{i} (side)", xy=(x, y), xytext=(x + 18, y + 18), color="tab:red", fontsize=14, weight="bold",
                        arrowprops=dict(arrowstyle="->", color="tab:red", lw=1.0))
    ax.set_aspect("equal")
    ax.set_xlim(-8, bb.max.X - x0 + 8)
    ax.set_ylim(-8, bb.max.Y - y0 + 8)
    ax.grid(alpha=0.25)
    ax.set_xlabel("X from the tile's left edge (mm)")
    ax.set_ylabel("Y from the tile's bottom edge (mm)")
    ax.set_title(f"base_tile_{tile}.stl, top view: {len(rows)} brass threaded inserts, type {g.JLC_INSERT} "
                 f"(JLC3DP threaded-insert service)", fontsize=14, weight="bold")

    tx = fig.add_axes([0.04, 0.02, 0.6, 0.27])
    tx.axis("off")
    lines = [f"{'#':>2}  {'type':8s}  {'X (mm)':>7}  {'Y (mm)':>7}  {'inserted from':18s}  axis",
             "-" * 92]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i:>2}  {g.JLC_INSERT:8s}  {r['x'] - x0:7.2f}  {r['y'] - y0:7.2f}  {r['face']:18s}  {r['axis']}")
    lines += ["",
              f"Every insert: {g.JLC_INSERT} (M3, 4.0 mm OD, 5.0 mm long) in a {HOLE} hole, pressed in flush with the",
              "face it enters from.  The holes continue at 3.4 mm through the part: that is clearance, not part of the insert.",
              f"X, Y from the tile's lower-left corner in the STL's own frame (its corner is at X {x0:.2f}, Y {y0:.2f} there).",
              "No other hole takes an insert: the 2.4 mm holes (probe board, M2 screws) and the joint's 3.4 mm side holes",
              "are plain clearance holes."]
    tx.text(0, 1, "\n".join(lines), family="monospace", fontsize=10.5, va="top")

    if any(r["face"] != "top face" for r in rows):
        # side elevation of the push post, seen from -X
        dx = fig.add_axes([0.70, 0.03, 0.26, 0.26])
        dx.add_patch(Rectangle((-g.POST_W / 2, 0), g.POST_W, g.POST_H, fc="0.9", ec="k"))
        dx.add_patch(Rectangle((-30, -g.PLATE_T), 60, g.PLATE_T, fc="0.95", ec="k"))
        dx.add_patch(Circle((0, g.PUSH_Z), g.INSERT["m3_insert"][0] / 2, fc="white", ec="tab:red", lw=1.6))
        dx.annotate(f"{len(rows)}: {g.JLC_INSERT}, {HOLE}\ninto the post's back face, axis +X",
                    xy=(0, g.PUSH_Z), xytext=(-29, g.POST_H + 5), color="tab:red", fontsize=9,
                    arrowprops=dict(arrowstyle="->", color="tab:red"))
        dx.plot([9, 9], [0, g.PUSH_Z], color="0.3", lw=0.8)
        dx.text(10, g.PUSH_Z / 2, f"{g.PUSH_Z:.1f}", fontsize=8, va="center")
        dx.set_aspect("equal")
        dx.set_xlim(-31, 31)
        dx.set_ylim(-g.PLATE_T - 2, g.POST_H + 14)
        dx.set_title("push post, seen from behind (-X); Z from the top face", fontsize=9)
        dx.axis("off")

    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"base_tile_{tile}_inserts.{ext}")
    plt.close(fig)
    print("wrote", OUT / f"base_tile_{tile}_inserts.pdf", f"({len(rows)} inserts)")


if __name__ == "__main__":
    for t in ("A", "B"):
        draw(t)
