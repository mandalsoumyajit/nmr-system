"""Rev-4 holder for the eight-bar Halbach ring: a machined aluminium body and two printed end plates.

    python magnet_holder\\build_holder_rev4.py

writes ``magnet_holder/out/rev4_body.step`` / ``.stl``, ``rev4_plate_far.*`` and
``rev4_plate_near.*``.  Every dimension comes from ``geometry_rev4.py``, the file the thermal model
reads and check_fit_rev4.py checks against the field model's bar positions.

Body (aluminium 6061-T6; every cavity runs the full length, so the whole profile is one wire-EDM
contour set plus drilled-and-tapped holes):
* eight pockets: the four axial ones with 30-degree bevel seats (bore side for +-x, outer side
  for +-y: where the field pushes each bar), the four
  diagonal ones with datum walls (inner x, outer y) and a relief at that corner;
* the bore: a plus-shaped slot for the laminated gradient stack, 0.9 mm from every pocket
  (docs/Gradient_Set_3D.md);
* a 0.3 mm slit along y = 0 from the slot through the +x pocket to the outside;
* set-screw holes into the +-x pockets (M3; M2.5 either side of the slit; the +-y bars, pushed
  onto their outer seats by the field, have none) and M5 clamp holes into the diagonal pockets
  (for brass set screws on polyurethane pads: see geometry_rev4.py);
* four M2 tapped holes in each end face for the end plates;
* the thermostat's NTC hole: 3 mm, 10 mm deep from the near end face, below the -y pocket.  The
  heater films stick on the x faces and need no feature.
End plates (PA12, printed): they retain the bars along z and carry each bar's magnetisation as an
engraved arrow over its pocket; the far plate (-z) has the tube hole and a long B0 arrow below the
-y pocket, the near plate (+z) the slot's opening the gradient stack goes through and a slot from the
NTC hole to its bottom edge (the far plate's B0 arrow is where the hole would be).  Each plate
carries the feet: a lug past each x face, 4 mm high, running 5 mm back along the body's side, with
an M3 clearance hole for a screw from above into the base plate's brass inserts.  The plates and
lugs stop 0.2 mm above the body's bottom face, so only the aluminium sets the axis height.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from build123d import (Align, Box, Circle, Cylinder, Plane, Polygon, Pos, Rectangle, RectangleRounded, Rot, export_step,
                       export_stl, extrude, loft)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry_rev4 as g  # noqa: E402

OUT = HERE / "out"
ENGRAVE = 0.6                  # plate engraving depth (of 3.0)
LEAD_IN = 0.5                  # tube-hole entry chamfer
CBORE_D, CBORE_H = 4.2, 1.6    # M2 socket head counterbores in the plates
B0_ARROW_Y = -17.25            # far plate: the B0 arrow, between the -y pocket and the plate edge


def arrow(cx: float, cy: float, ux: float, uy: float, length: float, shaft: float = 0.9, head_w: float = 2.6,
          head_l: float = 1.8) -> Polygon:
    """Arrow outline centred at (cx, cy) pointing along the unit vector (ux, uy)."""
    vx, vy = -uy, ux
    pts = [(-length / 2, -shaft / 2), (length / 2 - head_l, -shaft / 2), (length / 2 - head_l, -head_w / 2),
           (length / 2, 0.0), (length / 2 - head_l, head_w / 2), (length / 2 - head_l, shaft / 2), (-length / 2, shaft / 2)]
    out = [(cx + a * ux + b * vx, cy + a * uy + b * vy) for a, b in pts]
    return Polygon(*g._ccw(out), align=None)


def _through(profile, z0: float = g.Z0 - 1.0, z1: float = g.Z1 + 1.0):
    return Pos(0, 0, z0) * extrude(profile, z1 - z0)


def bore_profile(grow: float = 0.0):
    """The bore: the plus-shaped slot, every edge moved out by ``grow``."""
    return Polygon(*g.slot_outline(grow), align=None)


def hole(x: float, y: float, z: float, dx: float, dy: float, dz: float, d: float, length: float, start_out: float = 0.0):
    """A cylinder of diameter d along (dx, dy, dz), from start_out behind (x, y, z) for `length`."""
    rot = Rot(0, 90, 0) if abs(dx) > 0.5 else Rot(90, 0, 0) if abs(dy) > 0.5 else Rot(0, 0, 0)
    c = length / 2 - start_out
    return Pos(x + dx * c, y + dy * c, z + dz * c) * rot * Cylinder(d / 2, length)


def build_body():
    body = Pos(0, 0, g.Z0) * extrude(RectangleRounded(2 * g.S, 2 * g.S, g.BODY_FILLET), g.BODY_L)
    body -= _through(bore_profile())
    for k in range(8):
        body -= _through(Polygon(*g.pocket(k), align=None))
        if k % 2:
            x, y, r = g.relief(k)
            body -= _through(Pos(x, y) * Circle(r))
    for x0, y0, x1, y1 in g.slit_rects():
        body -= _through(Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0))
    # screws: from the outer surface (1 mm outside it) to 0.5 mm into the pocket
    for s in g.screws():
        reach = abs(s.x) if abs(s.dx) > 0.5 else abs(s.y)       # contact point's distance from the axis along the screw
        length = (g.S + 1.0) - reach + 0.5
        body -= hole(s.x, s.y, s.z, s.dx, s.dy, 0.0, s.tap_d, length, start_out=(g.S + 1.0) - reach)
    # end plates: M2 tapped into both end faces
    a, _ = g.PLATE_SCREW
    for sx in (1, -1):
        for sy in (1, -1):
            for z, dz in ((g.Z0, 1.0), (g.Z1, -1.0)):
                body -= hole(sx * a, sy * a, z, 0.0, 0.0, dz, g.M2_TAP_D, g.PLATE_TAP_DEPTH + 1.0, start_out=1.0)
    body -= sensor_hole()
    return body


def sensor_hole(dx: float = 0.0, dy: float = 0.0, extra: float = 0.0):
    """The NTC's blind hole from the near end face (``extra`` deeper; moved by dx, dy for the checks)."""
    x, y = g.SENSOR_XY
    return hole(x + dx, y + dy, g.Z1, 0.0, 0.0, -1.0, g.SENSOR_D, g.SENSOR_DEPTH + extra + 1.0, start_out=1.0)


def plate_marks(far: bool) -> list:
    """Arrows over each pocket, along its bar's magnetisation, and B0 on the far plate.  Plain polygons:
    their only inside corners are the square ones where the head meets the shaft (no wedge for
    tools.engraving.closed() to round), and the 0.9 mm shaft is over JLC3DP's 0.8 mm minimum."""
    out = []
    for b in g.bars():
        out.append(arrow(b.cx, b.cy, b.mx, b.my, 4.6))
    if far:
        out.append(arrow(0.0, B0_ARROW_Y, 1.0, 0.0, 18.0, shaft=1.0, head_w=2.8, head_l=2.4))
    return out


def build_plate(far: bool, engraved: bool = True):
    """End plate: its inner face on the body's end face, PLATE_T thick outward."""
    z_in = g.Z0 if far else g.Z1
    out_dir = -1.0 if far else 1.0
    z_lo = z_in - g.PLATE_T if far else z_in
    lift = g.FOOT_LIFT
    plate = Pos(0, lift / 2, z_lo) * extrude(RectangleRounded(2 * g.S, 2 * g.S - lift, g.BODY_FILLET), g.PLATE_T)
    # feet: a lug past each x face, through the plate's thickness and back along the body's side
    za, zb = g.foot_span()
    y0 = -g.S + lift
    x_in, x_out = g.S + g.FOOT_GAP, g.S + g.FOOT_W
    for sx in (1, -1):
        plate += Pos(sx * (x_in + x_out) / 2, y0 + g.FOOT_H / 2, out_dir * (za + zb) / 2) * \
            Box(x_out - x_in, g.FOOT_H, zb - za)
        x_web = g.S - g.BODY_FILLET                           # from inside the plate's rounded corner
        plate += Pos(sx * (x_web + x_out) / 2, y0 + g.FOOT_H / 2, z_lo + g.PLATE_T / 2) * \
            Box(x_out - x_web, g.FOOT_H, g.PLATE_T)
        for hx, hz in g.foot_holes():
            if hx * sx > 0 and hz * out_dir > 0:
                plate -= hole(hx, y0, hz, 0.0, 1.0, 0.0, g.FOOT_HOLE_D, g.FOOT_H + 2.0, start_out=1.0)
    a, r = g.PLATE_SCREW
    for sx in (1, -1):
        for sy in (1, -1):
            plate -= Pos(sx * a, sy * a, z_lo - 1) * Cylinder(r, g.PLATE_T + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
            z_c = z_in + out_dir * g.PLATE_T                  # counterbore from the outer face
            plate -= Pos(sx * a, sy * a, z_c - (CBORE_H if not far else 0.0)) * \
                Cylinder(CBORE_D / 2, CBORE_H, align=(Align.CENTER, Align.CENTER, Align.MIN))
    if far:
        plate -= Pos(0, 0, z_lo - 1) * Cylinder(g.TUBE_HOLE_D / 2, g.PLATE_T + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
        plate -= loft([Plane.XY.offset(z_lo - 0.01) * Circle(g.TUBE_HOLE_D / 2 + LEAD_IN),
                       Plane.XY.offset(z_lo + LEAD_IN) * Circle(g.TUBE_HOLE_D / 2)])
    else:
        plate -= Pos(0, 0, z_lo - 1) * extrude(bore_profile(0.2), g.PLATE_T + 2)
        x0, y0, x1, y1 = g.sensor_slot()
        slot = Pos(*g.SENSOR_XY) * Circle(g.SENSOR_D / 2 + g.SENSOR_SLOT_CLEAR) + \
            Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0)
        plate -= Pos(0, 0, z_lo - 1) * extrude(slot, g.PLATE_T + 2)
    if engraved:
        z_face = z_in + out_dir * g.PLATE_T
        for sk in plate_marks(far):
            if far:
                plate -= Pos(0, 0, z_face - 0.01) * extrude(sk, ENGRAVE + 0.01)
            else:
                plate -= Pos(0, 0, z_face - ENGRAVE) * extrude(sk, ENGRAVE + 0.01)
    return plate


def main() -> None:
    OUT.mkdir(exist_ok=True)
    parts = {"rev4_body": build_body(), "rev4_plate_far": build_plate(True), "rev4_plate_near": build_plate(False)}
    for name, solid in parts.items():
        bb = solid.bounding_box()
        print(f"{name:16s} valid {solid.is_valid}, volume {solid.volume / 1000:6.2f} cm3, x {bb.min.X:.2f}..{bb.max.X:.2f} "
              f"y {bb.min.Y:.2f}..{bb.max.Y:.2f} z {bb.min.Z:.2f}..{bb.max.Z:.2f} mm", flush=True)
        export_step(solid, str(OUT / f"{name}.step"))
        export_stl(solid, str(OUT / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.1)
    print("wrote", ", ".join(str(OUT / f"{n}.step") for n in parts))


if __name__ == "__main__":
    main()
