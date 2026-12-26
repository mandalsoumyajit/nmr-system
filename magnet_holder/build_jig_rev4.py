"""Rev-4 holder's assembly jig: the guide, the push rod and the cradle (printed PA12).

    python magnet_holder\\build_jig_rev4.py

writes ``magnet_holder/out/rev4_jig_guide.step`` / ``.stl``, ``rev4_jig_rod.*`` and
``rev4_jig_cradle.*``.  Every dimension comes from ``jig_rev4.py`` and ``geometry_rev4.py``;
check_jig_rev4.py checks the parts against the body, the far plate and each other.  The guide and
the cradle are built in the holder's frame (where they sit during assembly); the rod with its tip
at the origin, pointing -z.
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
from magnet_holder import jig_rev4 as j  # noqa: E402
from magnet_holder.build_holder_rev4 import arrow, hole  # noqa: E402

OUT = HERE / "out"


def channel_profile(k: int, clear: float = j.GUIDE_CLEAR):
    return Polygon(*j.channel(k, clear), align=None)


def notches():
    """The tower's corners over the M2 heads: cut away square, so no knife edge is left beside them."""
    a, _ = g.PLATE_SCREW
    out = None
    for sx in (1, -1):
        for sy in (1, -1):
            r, far = j.NOTCH_R, g.S - a + 2.0                      # from the screw to past the tower's side
            n = Pos(sx * a, sy * a) * Circle(r) + \
                Pos(sx * (a + far / 2), sy * (a + (far - r) / 2)) * Rectangle(far, far + r) + \
                Pos(sx * (a + (far - r) / 2), sy * (a + far / 2)) * Rectangle(far + r, far)
            out = n if out is None else out + n
    return out


def pin_hole(p: j.Pin, d: float = j.PIN_HOLE_D, extra: float = 0.0):
    """Pin p's hole, from 1 mm outside the face plate to its blind end (``extra`` longer)."""
    L = math.hypot(p.x1 - p.x0, p.y1 - p.y0)
    ux, uy = (p.x1 - p.x0) / L, (p.y1 - p.y0) / L
    return hole(p.x0, p.y0, p.z, ux, uy, 0.0, d, L + 1.0 + extra, start_out=1.0)


def pin_groove(p: j.Pin):
    """From pin p's axis down to the end face, the hole's width and length: no thin wall under the hole."""
    d, z = j.PIN_HOLE_D, (g.Z1 + p.z) / 2
    if p.y0 == p.y1:
        x0 = p.x0 + math.copysign(1.0, p.x0 - p.x1)
        return Pos((x0 + p.x1) / 2, p.y0, z) * Box(abs(x0 - p.x1), d, p.z - g.Z1)
    y0 = p.y0 + math.copysign(1.0, p.y0 - p.y1)
    return Pos(p.x0, (y0 + p.y1) / 2, z) * Box(d, abs(y0 - p.y1), p.z - g.Z1)


def build_guide(clear: float = j.GUIDE_CLEAR, engraved: bool = True):
    z_face, z_top = g.Z1 + j.FACE_T, g.Z1 + j.GUIDE_L
    so = g.S + j.SKIRT_T
    outer = RectangleRounded(2 * so, 2 * so, g.BODY_FILLET + j.SKIRT_T)
    si = g.S + j.SKIRT_CLEAR
    skirt = Pos(0, 0, g.Z1 - j.SKIRT_L) * extrude(outer - RectangleRounded(2 * si, 2 * si, g.BODY_FILLET + j.SKIRT_CLEAR),
                                                  j.SKIRT_L)
    face = Pos(0, 0, g.Z1) * extrude(outer, j.FACE_T)
    tower = Pos(0, 0, z_face) * extrude(RectangleRounded(2 * g.S, 2 * g.S, g.BODY_FILLET) - notches(), j.GUIDE_L - j.FACE_T)
    guide = skirt + face + tower
    for k in range(8):
        guide -= Pos(0, 0, g.Z1 - 0.5) * extrude(channel_profile(k, clear), j.GUIDE_L + 1.0)
        guide -= loft([Plane.XY.offset(z_top - j.LEAD_IN) * channel_profile(k, clear),
                       Plane.XY.offset(z_top + 0.01) * channel_profile(k, clear + j.LEAD_IN + 0.01)])
    a, _ = g.PLATE_SCREW
    for sx in (1, -1):
        for sy in (1, -1):
            guide -= Pos(sx * a, sy * a, g.Z1 - 0.5) * Cylinder(j.M2_CLEAR_D / 2, j.FACE_T + 1.0,
                                                               align=(Align.CENTER, Align.CENTER, Align.MIN))
    for p in j.pins():
        guide -= pin_hole(p) + pin_groove(p)
    if engraved:
        for k in range(8):
            cx, cy, mx, my = j.arrow_at(k)
            sk = arrow(cx, cy, mx, my, j.ARROW_L, shaft=j.ARROW_SHAFT, head_w=j.ARROW_HEAD_W, head_l=j.ARROW_HEAD_L)
            guide -= Pos(0, 0, z_top - j.ENGRAVE) * extrude(sk, j.ENGRAVE + 0.01)
    return guide


def build_rod():
    """Push rod, tip at z = 0 pointing -z: the rod, its collar (stops on the loading face) and a handle."""
    r = j.ROD_D / 2
    c = j.ROD_TIP_CHAMFER
    rod = loft([Plane.XY * Circle(r - c), Plane.XY.offset(c) * Circle(r)])
    rod += Pos(0, 0, c) * Cylinder(r, j.ROD_L - c, align=(Align.CENTER, Align.CENTER, Align.MIN))
    rod += Pos(0, 0, j.ROD_L) * Cylinder(j.COLLAR[0] / 2, j.COLLAR[1], align=(Align.CENTER, Align.CENTER, Align.MIN))
    rod += Pos(0, 0, j.ROD_L + j.COLLAR[1]) * Cylinder(j.HANDLE[0] / 2, j.HANDLE[1], align=(Align.CENTER, Align.CENTER, Align.MIN))
    return rod


def rod_in(k: int, reach: float = j.ROD_REACH):
    """The rod in channel k, pushed home (collar on the loading face), centred on the seated bar."""
    b = g.bar(k)
    return Pos(b.cx, b.cy, g.Z1 - reach) * Rot(0, 0, 0) * build_rod()


def build_cradle():
    z_lip, z_front = j.floor_z()
    w0, w1 = j.wall_z()
    y_top = -g.S
    cradle = Pos(0, y_top - j.FLOOR_T / 2, (z_lip + z_front) / 2) * Box(2 * j.FLOOR_HALF_X, j.FLOOR_T, z_front - z_lip)
    cradle += Pos(0, y_top + j.WALL_H / 2, (w0 + w1) / 2) * Box(2 * j.FLOOR_HALF_X, j.WALL_H, w1 - w0)
    for x, z in j.inserts():
        cradle -= hole(x, y_top, z, 0.0, -1.0, 0.0, j.INSERT_D, j.INSERT_DEPTH + 1.0, start_out=1.0)
    return cradle


def main() -> None:
    OUT.mkdir(exist_ok=True)
    parts = {"rev4_jig_guide": build_guide(), "rev4_jig_rod": build_rod(), "rev4_jig_cradle": build_cradle()}
    for name, solid in parts.items():
        bb = solid.bounding_box()
        print(f"{name:16s} valid {solid.is_valid}, volume {solid.volume / 1000:6.2f} cm3, x {bb.min.X:.2f}..{bb.max.X:.2f} "
              f"y {bb.min.Y:.2f}..{bb.max.Y:.2f} z {bb.min.Z:.2f}..{bb.max.Z:.2f} mm", flush=True)
        export_step(solid, str(OUT / f"{name}.step"))
        export_stl(solid, str(OUT / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.1)
    print("wrote", ", ".join(str(OUT / f"{n}.step") for n in parts))


if __name__ == "__main__":
    main()
