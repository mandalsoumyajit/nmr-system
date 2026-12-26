"""The v1.5 holder: a printed nylon body for eight 1/4" x 1/4" x 2" bars, and the cover that keeps them in.

    python magnet_holder/build_holder_v15.py

writes ``magnet_holder/out/v15_holder.step``/``.stl`` and ``v15_cover.*``.  Every dimension is
geometry_v15.py's, which the field, force and stiffness models read too.  MJF nylon (JLC3DP PA12-HP), as v1.

Holder (one piece): eight blind pockets open at +z, a 3 mm vent through the end wall behind each; v1's bore,
paddle slots and tube hole; the sixteen set screws' tapped holes, all from the two side faces, so every one
can be reached with the holder on its base; four ears on the side faces that take the insertion guide's screws
(jig_v15.py) and then, with the same screws, the cover's; v1's feet, for v1's base screws; the direction of B0
engraved on the far face.
Cover: a 3 mm plate over the open face with the bore's opening and an arrow over each bar along its
magnetisation (S to N), so a filled magnet can be checked against them with one loose bar.
"""

from __future__ import annotations

import sys
from pathlib import Path

from build123d import (Align, Axis, Box, Circle, Cylinder, Plane, Polygon, Pos, Rectangle, RectangleRounded, Rot,
                       export_step, export_stl, extrude, loft)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry_v15 as g  # noqa: E402
from magnet_holder.build_holder_rev4 import arrow, hole  # noqa: E402
from tools.engraving import closed  # noqa: E402

OUT = HERE / "out"
EDGE_CHAMFER = 0.8
ENGRAVE = 1.0
Y_BASE = -g.SEAT_HEIGHT
B0_ARROW = (0.0, 6.3, 10.0)     # far face: centre and length, between the tube's hole and the +y pocket's vent
COVER_ARROW_L = 5.0


def bore_profile(grow: float = 0.0):
    return RectangleRounded(2 * (g.X_FLAT + grow), 2 * (g.Y_FLAT + grow), max(0.2, g.BORE_FILLET + grow))


def pocket_face(k: int):
    """The pocket's section, rounded at the corners where no bar edge seats, plus a diagonal's datum relief.

    An axial bar seats on the two bevels, so only the two corners away from them are rounded; a diagonal bar
    seats in one corner, which has the relief, and the other three are rounded."""
    f = Polygon(*g.pocket(k), align=None).faces()[0]
    if k % 2:
        x, y, r = g.relief(k)
        f = f.fillet_2d(g.POCKET_FILLET, [v for v in f.vertices() if abs(v.X - x) + abs(v.Y - y) > 1e-6])
        return f + Pos(x, y) * Circle(r)
    far = max if k not in g.OUTER_SEAT else min                              # the side away from the seat
    r_far = far(abs(v.X if k in (0, 4) else v.Y) for v in f.vertices())
    return f.fillet_2d(g.POCKET_FILLET, [v for v in f.vertices() if abs(abs(v.X if k in (0, 4) else v.Y) - r_far) < 1e-6])


def ear_face(hole_d: float | None = None):
    """The four ears' plan, joined to the body's side faces."""
    out = None
    for x, y in g.ears():
        s = 1 if x > 0 else -1
        web = Pos(s * (g.S_X - 2.0 + g.EAR_X) / 2, y) * Rectangle(g.EAR_X - g.S_X + 2.0, 2 * g.EAR_R)
        one = Pos(x, y) * Circle(g.EAR_R) + web
        out = one if out is None else out + one
    if hole_d:
        for x, y in g.ears():
            out -= Pos(x, y) * Circle(hole_d / 2)
    return out


def body_face():
    return RectangleRounded(2 * g.S_X, 2 * g.S_Y, g.BODY_R)


def build_holder(engraved: bool = True):
    body = Pos(0, 0, g.Z_FAR) * extrude(body_face(), g.Z_OPEN - g.Z_FAR)
    ends = body.edges().filter_by(Axis.Z, reverse=True).group_by(Axis.Z)
    body = body.chamfer(EDGE_CHAMFER, None, ends[0] + ends[-1])
    for z0 in g.FOOT_Z:
        body += Pos(0, (Y_BASE + g.FOOT_TOP) / 2, z0 + g.FOOT_T / 2) * Box(2 * g.FOOT_HALF_W, g.FOOT_TOP - Y_BASE, g.FOOT_T)
    body += Pos(0, 0, g.Z_OPEN - g.EAR_T) * extrude(ear_face(), g.EAR_T)
    for x, z in g.foot_holes():
        body -= hole(x, Y_BASE, z, 0, 1, 0, g.FOOT_HOLE_D, g.FOOT_TOP - Y_BASE + 2.0, start_out=1.0)

    # the bore, its floor where v1's is; the paddles' slots; the tube's hole, close-fitting next to the bore only
    body -= Pos(0, 0, g.Z_BORE) * extrude(bore_profile(), g.Z_OPEN - g.Z_BORE + 1.0)
    z_slot = -g.X_TIP_FROM_CENTRE - g.SLOT_DEPTH_CLEAR
    y_in, y_out = g.g1.STACK_Y - g.BOARD_T - g.SLOT_CLEAR, g.g1.STACK_Y + g.SLOT_CLEAR
    for s in (1, -1):
        body -= Pos(0, s * (y_in + y_out) / 2, z_slot) * extrude(Rectangle(2 * (g.PADDLE_HALF + g.SLOT_CLEAR), y_out - y_in),
                                                                 g.Z_BORE - z_slot + 0.5)
    body -= Pos(0, 0, z_slot) * extrude(Rectangle(g.SLOT_NOTCH, 2 * y_in + 0.2), g.Z_BORE - z_slot + 0.5)      # no thin wall beside the tube's hole
    z_land = g.Z_BORE - g.TUBE_LAND
    body -= Pos(0, 0, g.Z_FAR - 1.0) * Cylinder(g.TUBE_HOLE_D / 2, g.Z_BORE - g.Z_FAR + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    lead = (g.TUBE_RELIEF_D - g.TUBE_HOLE_D) / 2                             # a 45-degree cone into the land
    body -= Pos(0, 0, g.Z_FAR - 1.0) * Cylinder(g.TUBE_RELIEF_D / 2, z_land - lead - g.Z_FAR + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body -= loft([Plane.XY.offset(z_land - lead - 0.001) * Circle(g.TUBE_RELIEF_D / 2), Plane.XY.offset(z_land) * Circle(g.TUBE_HOLE_D / 2)])

    for k in range(8):
        b = g.bar(k)
        body -= Pos(0, 0, g.Z_FLOOR) * extrude(pocket_face(k), g.Z_OPEN - g.Z_FLOOR + 1.0)
        body -= loft([Plane.XY.offset(g.Z_OPEN - g.LEAD_IN) * Polygon(*g.pocket(k), align=None),
                      Plane.XY.offset(g.Z_OPEN + 0.01) * Polygon(*g.pocket(k, g.LEAD_IN), align=None)])
        body -= hole(b.cx, b.cy, g.Z_FAR, 0, 0, 1, g.VENT_D, g.END_WALL + 1.0, start_out=1.0)

    for s in g.screws():
        reach = g.S_X + 1.0 - abs(s.x)                                       # from 1 mm outside to the bar
        body -= hole(s.x, s.y, s.z, s.dx, 0, 0, g.SET_SCREW_TAP_D, reach + 0.2, start_out=reach)
        body -= hole(-s.dx * g.S_X, s.y, s.z, s.dx, 0, 0, g.SET_SCREW_TAP_D + 1.0, 1.0, start_out=0.5)
    for x, y in g.ears():
        body -= hole(x, y, g.Z_OPEN, 0, 0, -1, g.SET_SCREW_TAP_D, g.EAR_T + 2.0, start_out=1.0)
        body -= hole(x, y, g.Z_OPEN, 0, 0, -1, g.SET_SCREW_TAP_D + 0.6, 0.6, start_out=0.3)
    if engraved:
        x, y, l = B0_ARROW
        body -= Pos(0, 0, g.Z_FAR - 0.01) * extrude(closed(arrow(x, y, 1.0, 0.0, l, shaft=1.2, head_w=3.2, head_l=2.6)), ENGRAVE + 0.01)
    return body


def cover_arrows() -> list:
    return [closed(arrow(b.cx, b.cy, b.mx, b.my, COVER_ARROW_L, shaft=1.0, head_w=2.8, head_l=2.0)) for b in g.bars()]


def build_cover(engraved: bool = True):
    f = body_face() + ear_face(g.COVER_SCREW_D) - bore_profile(g.COVER_BORE_GROW)
    c = Pos(0, 0, g.Z_OPEN) * extrude(f, g.COVER_T)
    if engraved:
        for a in cover_arrows():
            c -= Pos(0, 0, g.Z_FACE - ENGRAVE) * extrude(a, ENGRAVE + 0.01)
    return c


def export(parts: dict) -> None:
    OUT.mkdir(exist_ok=True)
    for name, solid in parts.items():
        bb = solid.bounding_box()
        print(f"{name:14s} valid {solid.is_valid}, solids {len(solid.solids())}, {solid.volume / 1000:6.2f} cm3, x {bb.min.X:.2f}..{bb.max.X:.2f} "
              f"y {bb.min.Y:.2f}..{bb.max.Y:.2f} z {bb.min.Z:.2f}..{bb.max.Z:.2f} mm", flush=True)
        assert solid.is_valid and len(solid.solids()) == 1
        export_step(solid, str(OUT / f"{name}.step"))
        export_stl(solid, str(OUT / f"{name}.stl"), tolerance=0.02, angular_tolerance=0.1)


if __name__ == "__main__":
    export({"v15_holder": build_holder(), "v15_cover": build_cover()})
