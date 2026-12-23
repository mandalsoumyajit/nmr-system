"""3-D printable holder for the 4-bar BX044-N52 Halbach dipole (build123d / OpenCascade).

    python magnet_holder\\build_holder.py

writes ``magnet_holder/out/halbach_holder.step`` and ``.stl`` and a few PNG views.  Every
dimension comes from ``geometry.py``, the file the B0 simulation reads, so the printed pockets
are the magnets the field was computed for.

Features (holder frame: x horizontal, y up, z along the bore, +z toward the probe base):
* four blind pockets on the axes (top, bottom, sides), open at +z where the magnets go in and
  closed at -z by an end wall that is their axial stop; oversized, with a 30-degree bevel seat
  in the two bore-side corners and rounded outer corners;
* a bore that is the 11.0 mm circle with flats above/below the boards and beside the coil, so
  a >= 1.0 mm wall stands in front of every bar;
* two M3 set-screw holes (tap drill) per bar on the outer surface, pushing it onto its seat;
* in the end wall: two slots that take the tips of the main and aux probe paddles, and a
  hole for the 5 mm NMR tube to slide in along the axis between them;
* each bar's poles engraved on its own outer face, as letters only, each letter over the side of
  the bar that pole is on: on the side faces (bars magnetised through the face) the pole that
  faces out; on the top and bottom faces (bars magnetised along x) an N and an S at the two ends.
  B0 and an arrow along it on the far face beside the tube hole: 1.0 mm
  deep, Verdana Bold, inside corners rounded, every stroke and wall >= 0.8 mm (JLC3DP's minimum).  The
  insertion face has no room: its pocket lead-ins leave only 2.1 mm strips;
* two ears on the upper corners, and two holes in the front foot, for the screws of the insertion
  guide (jig_v1.py) that keeps each bar on its line while it goes in;
* two feet that put the bore axis at the coil centre of a main probe board on 15 mm standoffs.

Printed in MJF nylon (JLC3DP PA12-HP), which takes the set screws' load without cracking.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from build123d import (Align, Axis, Box, Circle, Cylinder, Plane, Polygon, Pos, Rectangle, RectangleRounded, Rot,
                       export_step, export_stl, extrude, loft)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g  # noqa: E402
from tools.engraving import closed, text_sketch  # noqa: E402

OUT = HERE / "out"

# --- holder body and feet (geometry.py, which the base plate reads too)
S = g.HOLDER_S                                    # half-size of the square body: 16.33
OUT_RADIUS = 7.0                                  # body corner radius (the pockets sit on the axes)
Z_FLOOR, Z_OPEN, Z_FAR = g.Z_FLOOR, g.Z_OPEN, g.Z_FAR
LEAD_IN = 0.6                                     # pocket and tube entry chamfers
ENGRAVE = 1.0
EDGE_CHAMFER = 0.8                                # the body's edges round both end faces
FOOT_T, FOOT_HALF_W, FOOT_HOLE_D = g.FOOT_T, g.FOOT_HALF_W, g.FOOT_HOLE_D
Y_BASE = -g.AXIS_HEIGHT


def ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Counter-clockwise order, so the outline's normal is +z and extrude() goes the way asked."""
    area2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    return pts if area2 > 0 else pts[::-1]


def pocket_outline(b: g.Bar, grow: float = 0.0, arc_n: int = 8) -> list[tuple[float, float]]:
    """The pocket's cross-section in board (x, y) coordinates: 2h square, 30-deg bevel seats in the
    two bore-side corners, rounded outer corners; ``grow`` enlarges it (for the lead-in) on every
    side but the floor, whose 0.9 mm wall to the bore a lead-in would thin to 0.3 mm at the face."""
    ux, uy, tx, ty = g.pocket_frame(b)
    h = g.POCKET_H + grow
    r0 = g.FLOOR_R                                # floor, radial
    r1 = g.FLOOR_R + 2 * g.POCKET_H + grow        # outer face
    sw = g.SEAT_W
    sr = sw * math.tan(math.radians(g.SEAT_ANGLE_DEG))
    f = g.POCKET_FILLET
    # local (t, r) loop, counter-clockwise looking down -z... any consistent order works for Polygon
    loc = [(-h + sw, r0), (h - sw, r0), (h, r0 + sr)]
    # outer corners: fillet arcs
    for (cx, cy, a0) in ((h - f, r1 - f, 0.0), (-h + f, r1 - f, 90.0)):
        for i in range(arc_n + 1):
            a = math.radians(a0 + 90.0 * i / arc_n)
            loc.append((cx + f * math.cos(a), cy + f * math.sin(a)))
    loc.append((-h, r0 + sr))
    return ccw([(t * tx + r * ux, t * ty + r * uy) for (t, r) in loc])


def arrow(cx: float, cy: float, direction: float, length: float, shaft: float = 1.2, head_w: float = 3.2,
          head_l: float = 2.6) -> Polygon:
    """Arrow outline centred at (cx, cy), pointing along +x (direction = +1) or -x (-1)."""
    d = direction
    x0, x1 = cx - d * length / 2, cx + d * length / 2
    xb = x1 - d * head_l
    pts = [(x0, cy - shaft / 2), (xb, cy - shaft / 2), (xb, cy - head_w / 2), (x1, cy),
           (xb, cy + head_w / 2), (xb, cy + shaft / 2), (x0, cy + shaft / 2)]
    return Polygon(*ccw(pts), align=None)


# Each outer face as a plane: origin on the face at z = 0 (between the two set screws), normal
# outward, local x the reader's right with local y up (so text reads the right way round).
FACE_PLANES = {
    (0, 1): Plane(origin=(0, S, 0), x_dir=(1, 0, 0), z_dir=(0, 1, 0)),
    (0, -1): Plane(origin=(0, -S, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0)),
    (1, 0): Plane(origin=(S, 0, 0), x_dir=(0, 0, -1), z_dir=(1, 0, 0)),
    (-1, 0): Plane(origin=(-S, 0, 0), x_dir=(0, 0, 1), z_dir=(-1, 0, 0)),
}
# the far face, read from outside (from -z): the reader's right is -x
FAR_PLANE = Plane(origin=(0, 0, Z_FAR), x_dir=(-1, 0, 0), z_dir=(0, 0, -1))
B0_ARROW_Y, B0_TEXT_Y = 7.0, 12.0                 # above the tube hole and clear of the paddle slots
POLE_X = 5.0                                      # N and S either side of the set screws' line on the top/bottom faces


def marks() -> list[tuple[str, Plane, object]]:
    """(name, plane, 2-D sketch in the plane) of every engraved mark."""
    out = []
    for b in g.bars():
        ux, uy, _, _ = g.pocket_frame(b)
        plane = FACE_PLANES[(round(ux), round(uy))]
        through = b.mx * ux + b.my * uy             # magnetisation along the outward normal
        if abs(through) > 0.5:                       # through the face: the pole that faces out
            sk = text_sketch("N" if through > 0 else "S")
        else:                                        # along x: N over the end the magnetisation points to
            # (local x is +x on the top and bottom faces)
            sk = Pos(POLE_X if b.mx > 0 else -POLE_X, 0) * text_sketch("N") + \
                Pos(-POLE_X if b.mx > 0 else POLE_X, 0) * text_sketch("S")
        out.append((f"{b.name} bar", plane, sk))
    out.append(("B0 arrow", FAR_PLANE, closed(arrow(0.0, B0_ARROW_Y, -1.0, 10.0))))   # B0 along +x = the reader's left
    out.append(("B0 text", FAR_PLANE, Pos(0, B0_TEXT_Y) * text_sketch("B0")))
    return out


def engraving(plane: Plane, sk):
    """The cut that engraves ``sk`` ENGRAVE deep into the face ``plane`` lies on."""
    return extrude(plane.offset(0.01) * sk, amount=-(ENGRAVE + 0.01))


def build(engraved: bool = True):
    assert Y_BASE < -S, "standoffs too short: the holder body would sit below the base plate"
    body = Pos(0, 0, Z_FAR) * extrude(RectangleRounded(2 * S, 2 * S, OUT_RADIUS), Z_OPEN - Z_FAR)
    body = body.chamfer(EDGE_CHAMFER, None, body.edges().filter_by(Axis.Z, reverse=True).group_by(Axis.Z)[0]
                        + body.edges().filter_by(Axis.Z, reverse=True).group_by(Axis.Z)[-1])

    # feet: flanges under both ends, M3 clearance holes outside the body
    y_top = -S + 1.5                                # 1.5 mm into the body for a solid union
    for z0 in g.FOOT_Z:
        foot = Pos(0, (Y_BASE + y_top) / 2, z0 + FOOT_T / 2) * Box(2 * FOOT_HALF_W, y_top - Y_BASE, FOOT_T)
        for hx, hz in g.foot_holes():
            if z0 < hz < z0 + FOOT_T:
                foot -= Pos(hx, (Y_BASE + y_top) / 2, hz) * Rot(90, 0, 0) * Cylinder(FOOT_HOLE_D / 2, 20)
        body += foot

    # bore: the 11 mm circle with flats, from the insertion face to the end wall
    bore = Circle(g.BORE_R) & Rectangle(2 * g.X_FLAT, 2 * g.Y_FLAT)
    body -= Pos(0, 0, Z_FLOOR) * extrude(bore, Z_OPEN - Z_FLOOR + 1.0)

    # end wall: tube hole (with an entry chamfer) and the two paddle slots
    body -= Pos(0, 0, Z_FAR - 1.0) * Cylinder(g.TUBE_HOLE_D / 2, g.END_WALL + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body -= loft([Plane.XY.offset(Z_FAR - 0.01) * Circle(g.TUBE_HOLE_D / 2 + LEAD_IN),
                  Plane.XY.offset(Z_FAR + LEAD_IN) * Circle(g.TUBE_HOLE_D / 2)])
    slot_bottom = -g.X_TIP_FROM_CENTRE - g.SLOT_DEPTH_CLEAR
    sw = 2 * (g.PADDLE_HALF + g.SLOT_CLEAR)
    y_in, y_out = g.STACK_Y - g.BOARD_T - g.SLOT_CLEAR, g.STACK_Y + g.SLOT_CLEAR
    for sy in (+1, -1):
        slot = Pos(0, sy * (y_in + y_out) / 2, slot_bottom) * extrude(Rectangle(sw, y_out - y_in), Z_FLOOR - slot_bottom + 0.5)
        body -= slot

    # pockets, with a lead-in at the insertion face
    for b in g.bars():
        prof = Polygon(*pocket_outline(b), align=None)
        body -= Pos(0, 0, Z_FLOOR) * extrude(prof, Z_OPEN - Z_FLOOR + 1.0)
        body -= loft([Plane.XY.offset(Z_OPEN - LEAD_IN) * Polygon(*pocket_outline(b), align=None),
                      Plane.XY.offset(Z_OPEN + 0.01) * Polygon(*pocket_outline(b, grow=LEAD_IN), align=None)])

    # set screws: two per bar, radial, from the outer surface into the pocket's outer face
    r_from = g.FLOOR_R + 2 * g.POCKET_H - 0.3
    length = S + 2.0 - r_from
    for b in g.bars():
        ux, uy, _, _ = g.pocket_frame(b)
        rot = Rot(-90, 0, 0) if abs(uy) > 0.5 and uy > 0 else Rot(90, 0, 0) if abs(uy) > 0.5 else \
            Rot(0, 90, 0) if ux > 0 else Rot(0, -90, 0)
        for z in g.SET_SCREW_Z:
            c = r_from + length / 2
            hole = Pos(ux * c, uy * c, z) * rot * Cylinder(g.SET_SCREW_TAP_D / 2, length)
            body -= hole
            # entry chamfer for the tap
            body -= Pos(ux * S, uy * S, z) * rot * Cylinder(g.SET_SCREW_TAP_D / 2 + 0.5, 1.0)

    # the insertion guide's screws: ears on the upper corners, and holes in the ears and the front foot
    ex, ey = g.EAR
    c = S - OUT_RADIUS                                                        # the corner arc's centre
    for sx in (1, -1):
        web = Pos((ex + c) / 2, (ey + c) / 2) * Rot(0, 0, 45) * Rectangle(math.hypot(ex - c, ey - c), 2 * g.EAR_R)
        ear = Pos(ex, ey) * Circle(g.EAR_R) + web
        body += Pos(0, 0, Z_OPEN - g.EAR_T) * extrude(ear if sx > 0 else ear.mirror(Plane.YZ), g.EAR_T)
        body += Pos(sx * g.FOOT_SCREW[0], g.FOOT_SCREW[1], Z_OPEN - FOOT_T / 2) * Cylinder(g.FOOT_BOSS_R, FOOT_T)
    for x, y, t in g.guide_screws():
        body -= Pos(x, y, Z_OPEN - t / 2) * Cylinder(g.SET_SCREW_TAP_D / 2, t + 1.0)
        body -= Pos(x, y, Z_OPEN) * Cylinder(g.SET_SCREW_TAP_D / 2 + 0.3, 0.6)    # 0.3 mm deep entry for the tap

    # markings: each bar's magnetisation on its outer face, and B0 on the far face
    if engraved:
        for _, plane, sk in marks():
            body -= engraving(plane, sk)
    return body


def main() -> None:
    OUT.mkdir(exist_ok=True)
    body = build()
    ok = body.is_valid
    v = body.volume
    bb = body.bounding_box()
    print(f"valid {ok}, volume {v / 1000:.2f} cm3, bbox x {bb.min.X:.2f}..{bb.max.X:.2f}  y {bb.min.Y:.2f}..{bb.max.Y:.2f}  "
          f"z {bb.min.Z:.2f}..{bb.max.Z:.2f} mm")
    export_step(body, str(OUT / "halbach_holder.step"))
    export_stl(body, str(OUT / "halbach_holder.stl"), tolerance=0.02, angular_tolerance=0.1)
    print("wrote", OUT / "halbach_holder.step", OUT / "halbach_holder.stl")


if __name__ == "__main__":
    main()
