"""v1 holder's insertion guide and push rod (dimensions: jig_v1.py; checks: check_jig_v1.py).

    python magnet_holder/build_jig_v1.py

writes ``magnet_holder/out/v1_guide.step`` / ``.stl`` and ``v1_push_rod.*``.  The guide is built in the
holder's frame, where it sits in use; the rod with its tip at the origin, pointing -z.
"""

from __future__ import annotations

import sys
from pathlib import Path

from build123d import (Align, Circle, Cylinder, Plane, Pos, Rectangle, RectangleRounded, export_step, export_stl, extrude,
                       loft)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g  # noqa: E402
from magnet_holder import jig_v1 as j  # noqa: E402
from magnet_holder.build_holder import OUT_RADIUS  # noqa: E402
from tools.engraving import text_sketch  # noqa: E402

OUT = HERE / "out"
UP = (Align.CENTER, Align.CENTER, Align.MIN)


def screw_xy() -> list[tuple[float, float]]:
    return [(x, y) for x, y, _ in g.guide_screws()]


def bore(inset: float):
    return Circle(g.BORE_R - inset) & Rectangle(2 * (g.X_FLAT - inset), 2 * (g.Y_FLAT - inset))


def build_guide(engraved: bool = True):
    z0, z1 = g.Z_OPEN, g.Z_OPEN + j.GUIDE_L
    s = g.HOLDER_S
    guide = Pos(0, 0, z0) * extrude(RectangleRounded(2 * s, 2 * s, OUT_RADIUS), j.GUIDE_L)
    guide += Pos(0, 0, z0) * extrude(RectangleRounded(2 * j.PLATE_HALF, 2 * j.PLATE_HALF, j.PLATE_R), j.PLATE_T)
    for w, h in ((2 * j.TAB_HALF, j.TAB_W), (j.TAB_W, 2 * j.TAB_HALF)):
        guide += Pos(0, 0, z1 - j.TAB_T) * extrude(RectangleRounded(w, h, j.TAB_R), j.TAB_T)
    guide += Pos(0, 0, z0 - j.PLUG_L + j.PLUG_CHAMFER) * extrude(bore(j.PLUG_CLEAR), j.PLUG_L - j.PLUG_CHAMFER)
    guide += loft([Plane.XY.offset(z0 - j.PLUG_L) * bore(j.PLUG_CLEAR + j.PLUG_CHAMFER),
                   Plane.XY.offset(z0 - j.PLUG_L + j.PLUG_CHAMFER) * bore(j.PLUG_CLEAR)])
    for b in g.bars():
        x, y = j.channel(b)
        w, wl = j.CHANNEL_W, j.CHANNEL_W + 2 * j.LEAD_IN
        guide -= Pos(x, y, z0 - 0.5) * extrude(RectangleRounded(w, w, j.CHANNEL_FILLET), j.GUIDE_L + 1.0)
        guide -= loft([Plane.XY.offset(z1 - j.LEAD_IN) * Pos(x, y) * RectangleRounded(w, w, j.CHANNEL_FILLET),
                       Plane.XY.offset(z1 + 0.01) * Pos(x, y) * RectangleRounded(wl, wl, j.CHANNEL_FILLET + j.LEAD_IN)])
    for x, y in screw_xy():
        guide -= Pos(x, y, z0 - 0.5) * Cylinder(j.SCREW_CLEAR_D / 2, j.GUIDE_L + 1.0, align=UP)
        guide -= Pos(x, y, z0 + j.PLATE_T) * Cylinder(j.HEAD_D / 2, j.GUIDE_L, align=UP)
    if engraved:
        for ch, x, y in j.letters():
            guide -= Pos(x, y, z1 - j.ENGRAVE) * extrude(text_sketch(ch), j.ENGRAVE + 0.01)
    return guide


def build_rod():
    r, c = j.ROD_D / 2, j.ROD_CHAMFER
    rod = loft([Plane.XY * Circle(r - c), Plane.XY.offset(c) * Circle(r)])
    rod += Pos(0, 0, c) * Cylinder(r, j.ROD_L - c, align=UP)
    return rod + Pos(0, 0, j.ROD_L) * Cylinder(j.HANDLE_D / 2, j.HANDLE_L, align=UP)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, solid in (("v1_guide", build_guide()), ("v1_push_rod", build_rod())):
        bb = solid.bounding_box()
        print(f"{name:12s} valid {solid.is_valid}, {len(solid.solids())} solid, {solid.volume / 1000:.2f} cm3, "
              f"{bb.size.X:.1f} x {bb.size.Y:.1f} x {bb.size.Z:.1f} mm", flush=True)
        export_step(solid, str(OUT / f"{name}.step"))
        export_stl(solid, str(OUT / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.1)


if __name__ == "__main__":
    main()
