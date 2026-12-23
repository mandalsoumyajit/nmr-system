"""Pictures of the v2 base -> results/base_v2_layout.png, and the insert drawings the print order needs.

    python base_v2\\render_base.py section    # CAD Python: sections and meshes of the built parts -> out/base_section.json
    python base_v2/render_base.py            # draws (matplotlib)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base_v2 import geometry as g  # noqa: E402

OUT = HERE / "out"
SECTION = OUT / "base_section.json"
TILES = {t: f"base_tile_v2_{t}" for t in g.TILES}
COL = {"AD3": "#2e7d32", "adapter": "#1565c0", "AFE": "#2e7d6b", "probe": "#6a1b9a", "magnet": "#b71c1c", "fan": "#ef6c00"}


def dump() -> None:
    from build123d import Box, Pos, import_step
    d = {}
    for t, n in TILES.items():
        b = import_step(str(OUT / f"{n}.step"))
        for key, z in (("under", -g.PLATE_T + 1.0), ("top", -1.5)):
            loops, outer = [], []
            for f in (b & (Pos(0, 0, z) * Box(1500, 1500, .02))).faces():
                if f.normal_at().Z < .99:
                    continue
                for w in [f.outer_wire()] + list(f.inner_wires()):
                    pts = []
                    for e in w.order_edges():
                        k = 1 if e.geom_type.name == "LINE" else 16
                        pts += [(round(p.X, 3), round(p.Y, 3)) for p in e.positions([i / k for i in range(k + 1)])]
                    loops.append(pts)
                    outer.append(w == f.outer_wire())
            d[f"{t}_{key}"] = [[o, lp] for o, lp in zip(outer, loops)]
    SECTION.write_text(json.dumps(d))
    print("wrote", SECTION.name)


def draw() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Polygon, Rectangle
    d = json.loads(SECTION.read_text())

    def rc(ax, x0, y0, x1, y1, **k):
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, **k))

    def plate(ax, key, sy=1):
        for t in TILES:
            for solid, lp in sorted(d[f"{t}_{key}"], key=lambda q: -(max(x for x, _ in q[1]) - min(x for x, _ in q[1]))):
                ax.add_patch(Polygon([(x, sy * y) for x, y in lp], fc="#d9d4c7" if solid else "white", ec="0.35", lw=.6))
    fig, (a, b, c) = plt.subplots(3, 1, figsize=(15, 21), dpi=120, gridspec_kw={"height_ratios": [2.1, .75, 2.1]})
    plate(a, "top")
    lim = dict(xlim=(g.X_START - 10, g.X_END + 10), aspect="equal")
    xf = g.AD3_FRONT_NOM
    box = lambda n, *q: (rc(a, *q, fc=COL[n], ec=COL[n], alpha=.22), rc(a, *q, fc="none", ec=COL[n], lw=1.3))  # noqa: E731
    box("AD3", xf - g.AD3_L, g.AD3_Y - g.AD3_W / 2, xf, g.AD3_Y + g.AD3_W / 2)
    for r in g.RAILS:
        rc(a, *r, fc="0.6", ec="none", alpha=.6)
    box("adapter", xf, g.ADAPTER_Y - 30, xf + 60, g.ADAPTER_Y + 30)
    box("AFE", 0, -g.AFE_H, g.AFE_W, 0)
    segs = [[(x, y) for x, y in s] for s in _probe()]
    for (x0, y0), (x1, y1) in segs:
        a.plot([x0, x1], [y0, y1], color=COL["probe"], lw=1.6)
    box("magnet", g.HOLDER_X[0], g.Y_BORE - g.HOLDER_S, g.HOLDER_X[1], g.Y_BORE + g.HOLDER_S)
    for face, al in ((g.FAN_FACE_MAX, 1.0), (g.FAN_FACE_MIN, .35)):
        y0 = face - g.STAND["t"] - g.FAN["t"]
        rc(a, g.FAN_X - 30, y0, g.FAN_X + 30, face - g.STAND["t"], fc=COL["fan"], alpha=.22 * al, ec=COL["fan"])
        rc(a, g.FAN_X - 32, face - g.STAND["t"], g.FAN_X + 32, face, fc="0.4", alpha=al, ec="none")
    a.annotate("", (g.X_C, g.Y_BORE - g.HOLDER_S - 3), (g.X_C, g.FAN_FACE_MAX + 3), arrowprops=dict(arrowstyle="->", color=COL["fan"], lw=2))
    for h in g.holes():
        a.add_patch(Circle((h.x, h.y), 1.8, fc="#c9a227" if h.kind == "m3_insert" else "white", ec="k", lw=.8))
    for r in g.RUNS:
        p, q = g.afe_xy(*g.v1.pad_centre(g.AFE, r[0])), g.probe_xy(*g.v1.pad_centre(g.PROBE, r[1]))
        a.plot([p[0], q[0]], [p[1], q[1]], color="#ef6c00", lw=2.2)
    for x, y, s in ((xf - 50, g.AD3_Y, "AD3 on 2 mm rails"), (xf + 30, g.ADAPTER_Y, "BNC adapter"), (67, -140, "AFE v2, 134 x 186 mm\non 10 mm standoffs"),
                    (190, -10, "probe: 15 mm standoffs on 3.2 mm pads"), (g.X_C, g.Y_BORE, "magnet"),
                    (g.X_C, g.FAN_FACE_MAX - 17, "fan, 50 mm away"), (g.X_C, g.FAN_FACE_MIN - 17, "... to 99 mm")):
        a.text(x, y, s, ha="center", va="center", fontsize=9, bbox=dict(fc="white", ec="none", alpha=.75, pad=1.5))
    for t, x, y in (("A", -168, 10), ("B", 296, 10), ("C", 146, -180), ("D", 229, -180)):
        a.text(x, y, t, fontsize=20, weight="bold", ha="center", va="center")
    a.set(title="v2 base from above: four bolted tiles, everything in one line", ylim=(g.Y_BOT - 8, g.Y_TOP_AD3 + 8), xlabel="X (mm)", ylabel="Y (mm)", **lim)
    # elevation
    rc(b, g.X_START, -g.PLATE_T, g.X_END, 0, fc="#d9d4c7", ec="0.35")
    rc(b, xf - g.AD3_L, g.AD3_LIFT, xf, g.AD3_LIFT + g.AD3_H, fc=COL["AD3"], alpha=.35)
    rc(b, xf, g.ADAPTER_FOOT_H, -1, g.ADAPTER_FOOT_H + 1.6, fc=COL["adapter"])
    rc(b, 0, g.AFE_STANDOFF_H, g.AFE_W, g.AFE_STANDOFF_H + g.AFE_T, fc=COL["AFE"])
    rc(b, g.X_C - g.PROBE_BOX[2], g.PROBE_UNDER, g.X_C - g.PROBE_BOX[0], g.PROBE_UNDER + g.PROBE_T, fc=COL["probe"])
    for h in g.holes():
        if h.kind == "m2_screw":
            rc(b, h.x - 4.5, 0, h.x + 4.5, g.PROBE_PAD_H, fc="0.6")
            rc(b, h.x - 2, g.PROBE_PAD_H, h.x + 2, g.PROBE_UNDER, fc="#c9a227")
        elif h.name.startswith("AFE"):
            rc(b, h.x - 2.75, 0, h.x + 2.75, g.AFE_STANDOFF_H, fc="#c9a227")
    rc(b, g.HOLDER_X[0], 0, g.HOLDER_X[1], 2 * g.HOLDER_S, fc=COL["magnet"], alpha=.3)
    b.axhline(g.mh.AXIS_HEIGHT, xmin=.6, ls="-.", lw=.8, color=COL["magnet"])
    b.text(200, g.mh.AXIS_HEIGHT + 3, f"bore axis {g.mh.AXIS_HEIGHT:.2f} mm: the coil's centre", fontsize=9, color=COL["magnet"], ha="center")
    b.set(title="From the side", ylim=(-16, 52), xlabel="X (mm)", ylabel="Z (mm)", **lim)
    plate(c, "under", -1)
    for j in g.JOINTS:
        for v in j.bolts:
            x, y = (j.at, v) if j.axis == "x" else (v, j.at)
            dx, dy = (9, 0) if j.axis == "x" else (0, 9)
            c.plot([x - dx, x + dx], [-y + dy, -y - dy], color="#ef6c00", lw=3)
    c.set(title="Underside, cut 1 mm up: skin on ribs; orange, the nine drop-in M3 x 16 screws", ylim=(-g.Y_TOP_AD3 - 8, -g.Y_BOT + 8),
          xlabel="X (mm)", ylabel="-Y (mm)", **lim)
    fig.tight_layout()
    fig.savefig(HERE.parent / "results" / "base_v2_layout.png")
    plt.close(fig)

    # JLC3DP's insert drawings, one PDF per tile
    for t, n in TILES.items():
        rs = g.TILES[t]
        x0, y0 = min(r[0] for r in rs), min(r[1] for r in rs)
        rows = [(h.name, h.x - x0, h.y - y0, "top face, vertical") for h in g.holes() if h.kind == "m3_insert" and g.tile_of(h.x, h.y) == t]
        if t == "A":
            rows.append(("push post", g.POST_FRONT_X - g.POST_T - x0, g.AD3_Y - y0, f"post's back face, horizontal (+X), {g.PUSH_Z:.0f} mm above the top face"))
        fig, (a, b) = plt.subplots(2, 1, figsize=(16.5, 11.7), dpi=110, gridspec_kw={"height_ratios": [2.2, 1]})
        for _, lp in d[f"{t}_top"]:
            a.add_patch(Polygon([(x - x0, y - y0) for x, y in lp], fc="none", ec="k", lw=.8))
        for i, (_, x, y, _f) in enumerate(rows, 1):
            a.add_patch(Circle((x, y), 4, fc="none", ec="tab:red", lw=1.6))
            a.text(x + 5, y + 5, str(i), color="tab:red", fontsize=14, weight="bold")
        a.set(aspect="equal", xlim=(-6, max(r[2] for r in rs) - x0 + 6), ylim=(-6, max(r[3] for r in rs) - y0 + 6),
              xlabel="X from the tile's left edge (mm)", ylabel="Y from its lower edge (mm)",
              title=f"{n}.stl, top view: {len(rows)} brass threaded inserts, type {g.JLC_INSERT}")
        b.axis("off")
        dd, dep = g.INSERT["m3_insert"]
        b.text(0, 1, "\n".join([f"{'#':>2}  {'where':14s}{'X':>8}{'Y':>9}   inserted from"] + [f"{i:>2}  {m:14s}{x:8.2f}{y:9.2f}   {f}" for i, (m, x, y, f) in enumerate(rows, 1)]
               + ["", f"Every insert: {g.JLC_INSERT} (M3, 4.0 mm OD, 5.0 mm long) in a {dd} x {dep} mm hole, flush with its face; 3.4 mm clearance goes on through.",
                  "No other hole or slot takes an insert."]), family="monospace", fontsize=11, va="top", transform=b.transAxes)
        fig.tight_layout()
        fig.savefig(OUT / f"{n}_inserts.pdf")
        plt.close(fig)
    print("wrote results/base_v2_layout.png and", len(TILES), "insert drawings")


def _probe():
    import re
    for b in g.v1._blocks(g.PROBE_PCB.read_text(encoding="utf-8"), "gr_"):
        if '"Edge.Cuts"' in b:
            m = [re.search(rf"\({k}\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b) for k in ("start", "end")]
            if all(m):
                yield [g.probe_xy(float(q[1]) - 100, float(q[2]) - 100) for q in m]


if __name__ == "__main__":
    dump() if sys.argv[1:] == ["section"] else draw()
