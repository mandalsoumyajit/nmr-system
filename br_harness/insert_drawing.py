"""Generates the 2-D factory threaded-insert engineering drawings required by JLC3DP's
threaded-insert service (one PDF + PNG per part receiving M3*4*5 inserts — 3 parts, 8 inserts
total — plus a combined 4-panel summary sheet ``br_harness/out/br_harness_inserts_summary.png``):

* ``br_harness/out/br_base_inserts.pdf`` / ``.png`` (1 x M3*4*5: B1 on probe tunnel roof)
* ``br_harness/out/br_carriage_inserts.pdf`` / ``.png`` (5 x M3*4*5: C1, C2 on -Y; C3, C4 on +Z; C5 on +X)
* ``br_harness/out/br_z_shelf_inserts.pdf`` / ``.png`` (2 x M3*4*5: Z1, Z2 on -Z underside)

    python br_harness\\insert_drawing.py

Follows the exact convention of ``base/insert_drawing.py``.  Run ``build_harness.py`` first.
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
from br_harness import geometry as g  # noqa: E402

OUT = HERE / "out"
HOLE_DESC = f"{g.INSERT_HOLE_D:.1f} mm x {g.INSERT_HOLE_DEPTH:.1f} mm deep"


def section_loops(step_path: Path, axis: str, coord: float):
    """Slice ``step_path`` with a thin slab at ``axis = coord`` and return 2-D loops + bounding box."""
    from build123d import Box, Pos, import_step

    body = import_step(str(step_path))
    bb = body.bounding_box()
    if axis == "Z":
        slab = body & (Pos(0, 0, coord) * Box(600, 600, 0.02))
    elif axis == "Y":
        slab = body & (Pos(0, coord, 0) * Box(600, 0.02, 600))
    elif axis == "X":
        slab = body & (Pos(coord, 0, 0) * Box(0.02, 600, 600))
    else:
        raise ValueError(axis)

    loops = []
    for f in slab.faces():
        n = f.normal_at()
        if axis == "Z" and (abs(n.Z) < 0.99 or f.center().Z < coord):
            continue
        if axis == "Y" and (abs(n.Y) < 0.99 or f.center().Y < coord):
            continue
        if axis == "X" and (abs(n.X) < 0.99 or f.center().X < coord):
            continue
        for w in f.wires():
            pts = []
            for e in w.order_edges():
                num = 1 if e.geom_type.name == "LINE" else 24
                for p in e.positions([i / num for i in range(num + 1)]):
                    if axis == "Z":
                        pts.append((p.X, p.Y))
                    elif axis == "Y":
                        pts.append((p.X, p.Z))
                    else:
                        pts.append((p.Y, p.Z))
            loops.append(pts)
    return loops, bb


def draw_insert_marker(ax, u: float, v: float, label: str, dx: float = 8.0, dy: float = 8.0):
    ax.add_patch(Circle((u, v), 2.0, fc="#fff3cd", ec="tab:red", lw=1.6, zorder=5))
    ax.add_patch(
        Rectangle(
            (u - g.INSERT_FLAT / 2.0, v - g.INSERT_FLAT / 2.0),
            g.INSERT_FLAT, g.INSERT_FLAT,
            fc="none", ec="tab:red", lw=0.8, ls=":", zorder=4,
        )
    )
    ax.annotate(
        label, xy=(u, v), xytext=(u + dx, v + dy),
        color="tab:red", fontsize=10.5, weight="bold", zorder=6,
        arrowprops=dict(arrowstyle="->", color="tab:red", lw=1.0),
    )


def render_view_on_ax(ax, step_p: Path, ins_list: list[g.InsertSpec], vw: dict, short_label: bool = False):
    loops, _ = section_loops(step_p, vw["axis"], vw["coord"])
    for lp in loops:
        ax.add_patch(MPoly(lp, closed=True, fc="#f4f3ef", ec="#222222", lw=0.8))
    if "extra_coords" in vw:
        for ec in vw["extra_coords"]:
            extra_lps, _ = section_loops(step_p, vw["axis"], ec)
            for lp in extra_lps:
                ax.add_patch(MPoly(lp, closed=True, fc="none", ec="0.55", lw=0.55, ls="--"))

    for ins in ins_list:
        if ins.code not in vw["codes"]:
            continue
        cx, cy, cz = ins.center
        u, v = (cx, cy) if vw["axis"] == "Z" else ((cx, cz) if vw["axis"] == "Y" else (cy, cz))
        off = vw.get("offsets", {}).get(ins.code, (9.0, 8.0))
        lbl = ins.code if short_label else f"{ins.code} ({g.JLC_INSERT})"
        draw_insert_marker(ax, u, v, lbl, dx=off[0], dy=off[1])

    ax.set_aspect("equal")
    ax.grid(alpha=0.25)
    ax.set_xlabel(vw["xlabel"], fontsize=9.0)
    ax.set_ylabel(vw["ylabel"], fontsize=9.0)
    ax.set_title(vw["title"], fontsize=9.8, weight="bold")
    ax.margins(0.18)


def make_part_drawing(part: str, views: list[dict]) -> None:
    step_p = OUT / f"{part}.step"
    ins_list = [i for i in g.factory_inserts() if i.part == part]

    fig = plt.figure(figsize=(16.0, 10.5), dpi=120)
    n_v = len(views)
    gap = 0.035 if n_v > 1 else 0.0
    w_frac = (0.90 - gap * (n_v - 1)) / n_v
    for idx, vw in enumerate(views):
        ax = fig.add_axes([0.05 + idx * (w_frac + gap), 0.37, w_frac, 0.54])
        render_view_on_ax(ax, step_p, ins_list, vw, short_label=(n_v >= 3))

    fig.suptitle(
        f"{part}.stl — JLC3DP Factory Brass Threaded-Insert Specification ({len(ins_list)} x {g.JLC_INSERT})",
        fontsize=13, weight="bold", y=0.97,
    )

    _, bb = section_loops(step_p, views[0]["axis"], views[0]["coord"])
    tx = fig.add_axes([0.05, 0.03, 0.90, 0.28])
    tx.axis("off")
    lines = [
        f"{'ID':4s}  {'Type':8s}  {'STL X':>8s}  {'STL Y':>8s}  {'STL Z':>8s}  "
        f"{'From Corner (dX, dY, dZ)':26s}  {'Entry Face & Outward Normal':34s}  Role",
        "-" * 132,
    ]
    for ins in ins_list:
        cx, cy, cz = ins.center
        dx, dy, dz = cx - bb.min.X, cy - bb.min.Y, cz - bb.min.Z
        n_str = f"({ins.normal[0]:+.0f},{ins.normal[1]:+.0f},{ins.normal[2]:+.0f})"
        lines.append(
            f"{ins.code:4s}  {g.JLC_INSERT:8s}  {cx:8.2f}  {cy:8.2f}  {cz:8.2f}  "
            f"({dx:6.2f}, {dy:6.2f}, {dz:6.2f}) mm   {ins.face_desc + ' ' + n_str:34s}  {ins.role}"
        )
    lines += [
        "",
        f"Insert spec: {g.JLC_INSERT} (C36000 brass, M3 internal thread, 4.0 mm OD x 5.0 mm length) heat-set flush into",
        f"each {HOLE_DESC} hole.  Dashed red squares show the required {g.INSERT_FLAT:.0f} x {g.INSERT_FLAT:.0f} mm unengraved",
        "coplanar press flat around each insert.  Every insert enters along an unobstructed exterior face normal.",
    ]
    tx.text(0.0, 1.0, "\n".join(lines), family="monospace", fontsize=9.2, va="top")

    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{part}_inserts.{ext}")
    plt.close(fig)
    print(f"wrote {OUT / (part + '_inserts.pdf')} ({len(ins_list)} inserts)")


def main() -> None:
    base_views = [
        {
            "axis": "Z", "coord": 59.5, "extra_coords": [4.0, 15.0],
            "codes": ["B1"],
            "xlabel": "STL X (mm)", "ylabel": "STL Y (mm)",
            "title": f"br_base.stl — Top View (+Z = {g.TUNNEL_TOP_Z:.1f} mm Tunnel Roof): B1 Probe Clamp",
            "offsets": {"B1": (14.0, -10.0)},
        }
    ]
    carr_views = [
        {
            "axis": "Y", "coord": -45.0, "extra_coords": [0.0],
            "codes": ["C1", "C2"],
            "xlabel": "STL X (mm)", "ylabel": "STL Z (mm)",
            "title": "Side View (-Y = -47.0 mm): C1 & C2",
            "offsets": {"C1": (12.0, -4.0), "C2": (12.0, 6.0)},
        },
        {
            "axis": "Z", "coord": g.CARR_TOP_Z - 2.0, "extra_coords": [22.0],
            "codes": ["C3", "C4"],
            "xlabel": "STL X (mm)", "ylabel": "STL Y (mm)",
            "title": f"Top View (+Z = {g.CARR_TOP_Z:.1f} mm): C3 & C4",
            "offsets": {"C3": (-12.0, -24.0), "C4": (6.0, -24.0)},
        },
        {
            "axis": "X", "coord": g.CARR_LEN_X - 2.0, "extra_coords": [25.0],
            "codes": ["C5"],
            "xlabel": "STL Y (mm)", "ylabel": "STL Z (mm)",
            "title": f"Rear View (+X = {g.CARR_LEN_X:.1f} mm): C5 Pusher",
            "offsets": {"C5": (12.0, 7.0)},
        },
    ]
    zshelf_views = [
        {
            "axis": "Z", "coord": 1.5,
            "codes": ["Z1", "Z2"],
            "xlabel": "STL X (mm)", "ylabel": "STL Y (mm)",
            "title": "br_z_shelf.stl — Underside (-Z = 0.0 mm): Z1 & Z2 Blind Inserts",
            "offsets": {"Z1": (-24.0, 7.0), "Z2": (-24.0, -10.0)},
        }
    ]

    make_part_drawing("br_base", base_views)
    make_part_drawing("br_carriage", carr_views)
    make_part_drawing("br_z_shelf", zshelf_views)

    # 4-panel summary sheet showing every single one of the 8 factory inserts clearly!
    sum_fig, sum_axes = plt.subplots(2, 2, figsize=(15.5, 11.5), dpi=125)
    render_view_on_ax(
        sum_axes[0, 0], OUT / "br_base.step",
        [i for i in g.factory_inserts() if i.part == "br_base"],
        base_views[0], short_label=False,
    )
    render_view_on_ax(
        sum_axes[0, 1], OUT / "br_carriage.step",
        [i for i in g.factory_inserts() if i.part == "br_carriage"],
        {**carr_views[0], "title": "br_carriage.stl (-Y Wall): C1 (Rail Lock) & C2 (Side Snug)"},
        short_label=False,
    )
    render_view_on_ax(
        sum_axes[1, 0], OUT / "br_carriage.step",
        [i for i in g.factory_inserts() if i.part == "br_carriage"],
        {**carr_views[1], "title": "br_carriage.stl (+Z Deck & +X Rear): C3, C4 (+ C5 at X=70, Y=0, Z=48)"},
        short_label=False,
    )
    # Mark C5 edge location on the top view as a helpful reference note
    sum_axes[1, 0].annotate(
        "C5 on +X=70 rear wall\n(Y=0, Z=48, +X normal)",
        xy=(70.0, 0.0), xytext=(24.0, -8.0),
        color="#8b0000", fontsize=8.8, weight="bold",
        arrowprops=dict(arrowstyle="->", color="#8b0000", lw=1.1),
    )
    render_view_on_ax(
        sum_axes[1, 1], OUT / "br_z_shelf.step",
        [i for i in g.factory_inserts() if i.part == "br_z_shelf"],
        zshelf_views[0], short_label=False,
    )

    sum_fig.suptitle(
        f"4-Piece MAGSYS HGM09 Br Harness — Complete JLC3DP Factory Brass Insert Summary (8 x {g.JLC_INSERT}; br_y_fence has 0 inserts)",
        fontsize=12.8, weight="bold",
    )
    sum_fig.tight_layout(rect=[0, 0, 1, 0.96])
    sum_out = OUT / "br_harness_inserts_summary.png"
    sum_fig.savefig(sum_out)
    plt.close(sum_fig)
    print(f"wrote {sum_out}")


if __name__ == "__main__":
    main()
