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
* engraved arrows on the insertion face showing each bar's magnetisation and B0;
* two feet that put the bore axis at the coil centre of a main probe board on 15 mm standoffs.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from build123d import (Align, Axis, Box, Circle, Cylinder, Plane, Polygon, Pos, Rectangle, RectangleRounded, Rot,
                       Text, export_step, export_stl, extrude, loft)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g  # noqa: E402

OUT = HERE / "out"

# --- holder body
S = g.FLOOR_R + 2 * g.POCKET_H + g.WALL_OUT       # half-size of the square body: 16.33
OUT_RADIUS = 7.0                                  # body corner radius (the pockets sit on the axes)
Z_FLOOR = -g.BAR_L / 2                            # blind end of the pockets: the bars' axial stop
Z_OPEN = g.BAR_L / 2 + g.OPEN_LIP                 # insertion face
Z_FAR = Z_FLOOR - g.END_WALL                      # far face (paddle tips, tube entry)
LEAD_IN = 0.6                                     # pocket and tube entry chamfers
ENGRAVE = 0.5
# --- feet
FOOT_T = 5.0                                      # thickness along z
FOOT_HALF_W = S + 6.0                             # flanges past the body for the base screws
FOOT_HOLE_D = 3.4                                 # M3 clearance
Y_BASE = -g.AXIS_HEIGHT


def ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Counter-clockwise order, so the outline's normal is +z and extrude() goes the way asked."""
    area2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    return pts if area2 > 0 else pts[::-1]


def pocket_outline(b: g.Bar, grow: float = 0.0, arc_n: int = 8) -> list[tuple[float, float]]:
    """The pocket's cross-section in board (x, y) coordinates: 2h square, 30-deg bevel seats in the
    two bore-side corners, rounded outer corners; ``grow`` enlarges it (for the lead-in)."""
    ux, uy, tx, ty = g.pocket_frame(b)
    h = g.POCKET_H + grow
    r0 = g.FLOOR_R - grow                         # floor, radial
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


def arrow(cx: float, cy: float, direction: float, length: float, shaft: float = 0.8, head_w: float = 2.2,
          head_l: float = 1.8) -> Polygon:
    """Arrow outline centred at (cx, cy), pointing along +x (direction = +1) or -x (-1)."""
    d = direction
    x0, x1 = cx - d * length / 2, cx + d * length / 2
    xb = x1 - d * head_l
    pts = [(x0, cy - shaft / 2), (xb, cy - shaft / 2), (xb, cy - head_w / 2), (x1, cy),
           (xb, cy + head_w / 2), (xb, cy + shaft / 2), (x0, cy + shaft / 2)]
    return Polygon(*ccw(pts), align=None)


def build():
    assert Y_BASE < -S, "standoffs too short: the holder body would sit below the base plate"
    body = Pos(0, 0, Z_FAR) * extrude(RectangleRounded(2 * S, 2 * S, OUT_RADIUS), Z_OPEN - Z_FAR)
    body = body.chamfer(0.8, None, body.edges().filter_by(Axis.Z, reverse=True).group_by(Axis.Z)[0]
                        + body.edges().filter_by(Axis.Z, reverse=True).group_by(Axis.Z)[-1])

    # feet: flanges under both ends, M3 clearance holes outside the body
    y_top = -S + 1.5                                # 1.5 mm into the body for a solid union
    for z0 in (Z_FAR, Z_OPEN - FOOT_T):
        foot = Pos(0, (Y_BASE + y_top) / 2, z0 + FOOT_T / 2) * Box(2 * FOOT_HALF_W, y_top - Y_BASE, FOOT_T)
        for sx in (+1, -1):
            foot -= Pos(sx * (S + 3.0), (Y_BASE + y_top) / 2, z0 + FOOT_T / 2) * Rot(90, 0, 0) * Cylinder(FOOT_HOLE_D / 2, 20)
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

    # markings on the insertion face: each bar's magnetisation, and B0
    marks = []
    y_strip = (g.FLOOR_R + 2 * g.POCKET_H + S) / 2
    for b in g.bars():
        d = 1.0 if b.mx > 0 else -1.0
        if b.name in ("top", "bottom"):
            marks.append(arrow(0.0, math.copysign(y_strip, b.cy), d, 7.0))
        else:
            marks.append(arrow(math.copysign(10.6, b.cx), 5.3, d, 6.0))
    marks.append(arrow(-10.6, -6.6, 1.0, 6.0, shaft=1.0, head_w=2.6, head_l=2.0))
    for m in marks:
        body -= Pos(0, 0, Z_OPEN) * extrude(m, -ENGRAVE)
    label = Pos(-10.6, -10.2, Z_OPEN) * extrude(Text("B0", font_size=3.2), -ENGRAVE)
    body -= label
    label = Pos(10.6, -9.0, Z_OPEN) * extrude(Text("arrows: S->N", font_size=1.6), -ENGRAVE)
    body -= label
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
