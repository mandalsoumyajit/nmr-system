"""Parametric CAD builder (build123d) for the streamlined 4-piece MAGSYS HGM09 Br harness.

    python br_harness\\build_harness.py

Writes the 4 printable PA12-HP parts (``br_base``, ``br_carriage``, ``br_z_shelf``,
``br_y_fence``) as ``.step`` and ``.stl`` into ``br_harness/out/``, plus
``br_harness_assembly.step``.  All dimensions come from ``br_harness/geometry.py``; all
surface markings go through ``tools/engraving.py`` so every stroke and material gap is
>= 0.80 mm (JLC3DP MJF PA12-HP minimum).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from build123d import (
    Align,
    Box,
    Compound,
    Cylinder,
    Face,
    Polygon,
    Pos,
    Rot,
    Sketch,
    SlotCenterToCenter,
    Text,
    TextAlign,
    Vector,
    Wire,
    export_step,
    export_stl,
    extrude,
)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from br_harness import geometry as g  # noqa: E402
from tools.engraving import FONT, _wire_points, report as engrave_report  # noqa: E402

OUT = HERE / "out"
STL_TOL = (0.01, 0.1)    # (linear_mm, angular_deg)


def box_span(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    """Axis-aligned Box spanning [x0, x1] x [y0, y1] x [z0, z1]."""
    return Pos((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0) * Box(
        x1 - x0, y1 - y0, z1 - z0
    )


def cut_bore(solid, center: tuple[float, float, float], inward: tuple[float, float, float],
             diam: float, depth: float, lead_out: float = 0.60):
    """Cut a cylindrical bore starting ``lead_out`` outside ``center`` and going ``depth`` along ``inward``."""
    cx, cy, cz = center
    ix, iy, iz = inward
    r = diam / 2.0
    total = depth + lead_out
    sx, sy, sz = cx - ix * lead_out, cy - iy * lead_out, cz - iz * lead_out
    if abs(iz) > 0.99:
        al = Align.MIN if iz > 0 else Align.MAX
        cyl = Pos(sx, sy, sz) * Cylinder(r, total, align=(Align.CENTER, Align.CENTER, al))
    elif abs(ix) > 0.99:
        al = Align.MIN if ix > 0 else Align.MAX
        cyl = Pos(sx, sy, sz) * Rot(0, 90, 0) * Cylinder(r, total, align=(Align.CENTER, Align.CENTER, al))
    elif abs(iy) > 0.99:
        al = Align.MIN if iy > 0 else Align.MAX
        cyl = Pos(sx, sy, sz) * Rot(-90, 0, 0) * Cylinder(r, total, align=(Align.CENTER, Align.CENTER, al))
    else:
        raise ValueError(f"Non-orthogonal axis: {inward}")
    return solid - cyl


def cut_insert(solid, ins: g.InsertSpec):
    """Cut JLC3DP M3*4*5 factory brass insert bore (3.6 x 7.0 mm) + optional 3.4 mm clearance."""
    inward = (-ins.normal[0], -ins.normal[1], -ins.normal[2])
    solid = cut_bore(solid, ins.center, inward, g.INSERT_HOLE_D, g.INSERT_HOLE_DEPTH)
    if ins.thru_depth > 0.0:
        solid = cut_bore(solid, ins.center, inward, g.INSERT_CLEAR_D, ins.thru_depth)
    return solid


def dfm_text_sketch(
    txt: str,
    size: float = 9.0,
    track: float = 0.80,
    r_close: float = 0.54,
    r_open: float = 0.52,
) -> tuple[Sketch, dict]:
    """Build a DFM-hardened Verdana Bold label sketch with BOTH morphological closing and opening.

    * Closing by ``r_close`` (0.52 mm -> Ø1.04 mm) rounds every solid nylon wedge/notch and fills
      any narrow solid sliver < 1.04 mm.
    * Opening by ``r_open`` (0.50 mm -> Ø1.00 mm) rounds every acute groove tip and removes any
      pinched groove/cusp < 1.00 mm (eliminating the <0.80 mm cusps & islands possible when
      running ``tools.engraving.text_sketch`` at small sizes without morphological opening).
    """
    from PIL import ImageFont
    from shapely.geometry import Polygon as SPoly, box as sbox
    from shapely.ops import unary_union

    if not FONT.exists():
        raise FileNotFoundError(f"Missing font {FONT}")
    pil = ImageFont.truetype(str(FONT), 1000)
    x_adv, raw_faces = 0.0, []
    for ch in txt:
        if ch != " ":
            glyph = Text(ch, font_size=size, font_path=str(FONT), text_align=(TextAlign.LEFT, TextAlign.BOTTOM))
            raw_faces += (Pos(x_adv, 0.0) * glyph).faces()
        x_adv += pil.getlength(ch) / 1000.0 * size + track

    raw_sk = Sketch(raw_faces)
    shapes = [
        SPoly(_wire_points(f.outer_wire()), [_wire_points(w) for w in f.inner_wires()]).buffer(0)
        for f in raw_sk.faces()
    ]
    g_poly = unary_union(shapes)
    g_poly = g_poly.buffer(+r_close, quad_segs=24).buffer(-r_close, quad_segs=24)
    g_poly = g_poly.buffer(-r_open, quad_segs=24).buffer(+r_open, quad_segs=24)
    g_poly = g_poly.simplify(0.004, preserve_topology=True)

    # Exact Shapely opening/closing verification at Ø0.96 mm (20% margin over JLC3DP's 0.80 mm rule)
    r_chk = 0.48
    minx, miny, maxx, maxy = g_poly.bounds
    lost_groove = g_poly.difference(g_poly.buffer(-r_chk, quad_segs=24).buffer(+r_chk, quad_segs=24)).area
    outer_box = sbox(minx - 5.0, miny - 5.0, maxx + 5.0, maxy + 5.0)
    plate = outer_box.difference(g_poly)
    corner_loss = 4.0 * (r_chk ** 2) * (1.0 - math.pi / 4.0)
    lost_solid = max(0.0, plate.difference(plate.buffer(-r_chk, quad_segs=24).buffer(+r_chk, quad_segs=24)).area - corner_loss)

    polys = list(g_poly.geoms) if hasattr(g_poly, "geoms") else [g_poly]

    def _wire(coords):
        return Wire.make_polygon([Vector(px, py, 0.0) for px, py in list(coords)[:-1]], close=True)

    out_faces = []
    for p in polys:
        if p.is_empty or p.area < 1e-5:
            continue
        f = Face(_wire(p.exterior.coords), [_wire(i.coords) for i in p.interiors])
        out_faces.append(f if f.normal_at().Z > 0 else -f)

    sk = Sketch(out_faces)
    c = sk.bounding_box().center()
    sk = Pos(-c.X, -c.Y) * sk
    rep = engrave_report(sk.faces())
    rep["lost_groove_lt_0p96_mm2"] = round(float(lost_groove), 5)
    rep["lost_solid_lt_0p96_mm2"] = round(float(lost_solid), 5)
    rep["ok"] = bool(rep["ok"] and lost_groove < 0.02 and lost_solid < 0.02)
    return sk, rep


def engrave_top_z(solid, txt: str, x: float, y: float, z_top: float,
                  size: float = 9.0, rot_deg: float = 0.0, mark_log: dict | None = None, tag: str = ""):
    """Engrave ``txt`` into a +Z horizontal top face ``z_top`` to depth ``ENGRAVE_DEPTH``."""
    sk, rep = dfm_text_sketch(txt, size=size)
    if mark_log is not None:
        mark_log[tag or txt] = rep
    placed = Pos(x, y, z_top - g.ENGRAVE_DEPTH) * Rot(0, 0, rot_deg) * extrude(sk, g.ENGRAVE_DEPTH + 0.15)
    return solid - placed


# ---------------------------------------------------------------------------
# Piece 1: Monolithic Base, Pinned T-Rail, Cruciform Tower & Probe Tunnel
# ---------------------------------------------------------------------------
def build_base(mark_log: dict | None = None):
    rail_floor = box_span(g.TOWER_X0, g.RAIL_X1, -g.RAIL_BED_HALF_Y, g.RAIL_BED_HALF_Y, 0.0, g.BASE_T)
    spine_floor = box_span(g.TUNNEL_X0, g.TUNNEL_X1, g.RAIL_BED_HALF_Y, g.TUNNEL_Y1, 0.0, g.BASE_T)

    # Stepped 90-deg T-rail on [0, RAIL_X1]
    rail_neck = box_span(0.0, g.RAIL_X1, -g.RAIL_NECK_HALF_Y, g.RAIL_NECK_HALF_Y, g.RAIL_NECK_Z0, g.RAIL_NECK_Z1)
    rail_head = box_span(0.0, g.RAIL_X1, -g.RAIL_HEAD_HALF_Y, g.RAIL_HEAD_HALF_Y, g.RAIL_NECK_Z1, g.RAIL_HEAD_Z1)

    # Central zero-stop anvil & integral cruciform blade-guide tower [-20, 0] x [-24, +38] x [0, 58]
    tower = box_span(g.TOWER_X0, g.TOWER_ANVIL_X, g.TOWER_Y0, g.TOWER_Y1, 0.0, g.TOWER_TOP_Z)

    # Rigid spine connecting tower (+38) to probe tunnel (+56) behind X = -8 mm
    bridge_web = box_span(g.TOWER_X0, -8.0, g.TOWER_Y1, g.TUNNEL_Y0, 0.0, 38.0)

    # Integral pentagonal V-bottomed Ø11 mm probe tunnel [-20, +13] x [+56, +110] x [0, 62]
    tunnel = box_span(g.TUNNEL_X0, g.TUNNEL_X1, g.TUNNEL_Y0, g.TUNNEL_Y1, 0.0, g.TUNNEL_TOP_Z)

    body = rail_floor + spine_floor + rail_neck + rail_head + tower + bridge_web + tunnel

    # Cut pentagonal V-bottomed probe handle tunnel (90°/135° obtuse interior angles, zero acute edges)
    r_h = g.PROBE_HANDLE_D / 2.0
    z_apex = g.Z_AXIS - r_h * math.sqrt(2.0)           # 40.2218 mm
    dx_flat = g.TUNNEL_FLAT_W / 2.0                    # 1.50 mm
    z_flat = z_apex + dx_flat                          # 41.7218 mm
    z_side = z_apex + g.TUNNEL_HALF_W                  # 45.9718 mm (meets vertical walls at 135 deg)
    pent_pts = [
        (g.X_PROBE - g.TUNNEL_HALF_W, g.TUNNEL_CEIL_Z),
        (g.X_PROBE - g.TUNNEL_HALF_W, z_side),
        (g.X_PROBE - dx_flat, z_flat),
        (g.X_PROBE + dx_flat, z_flat),
        (g.X_PROBE + g.TUNNEL_HALF_W, z_side),
        (g.X_PROBE + g.TUNNEL_HALF_W, g.TUNNEL_CEIL_Z),
    ]
    tunnel_cut = (
        Pos(0.0, g.TUNNEL_Y0 - 1.0, 0.0)
        * Rot(90, 0, 0)
        * extrude(Polygon(*pent_pts, align=None), -(g.TUNNEL_Y1 - g.TUNNEL_Y0 + 2.0))
    )
    body -= tunnel_cut

    # Cut integral cruciform (+-shaped) 0-deg BX / 90-deg BZ blade slot stopping at Y = -2.40 mm
    body -= box_span(g.CRUC_V_X[0], g.CRUC_V_X[1], g.Y_BLADE_TIP, g.TOWER_Y1 + 1.0, g.CRUC_V_Z[0], g.CRUC_V_Z[1])
    body -= box_span(g.CRUC_H_X[0], g.CRUC_H_X[1], g.Y_BLADE_TIP, g.TOWER_Y1 + 1.0, g.CRUC_H_Z[0], g.CRUC_H_Z[1])

    # Cut -X tip-sighting & soft bias window at Y in [-2.40, +8.00], Z in [45.00, 51.00]
    body -= box_span(g.TOWER_X0 - 1.0, g.CRUC_V_X[0] + 0.05, g.Y_BLADE_TIP, 8.00, g.Z_AXIS - 3.00, g.Z_AXIS + 3.00)

    # Cut 4 staggered Ø3.15 x 10.0 mm vertical stop-pin holes for S = 6, 10, 16, 25 mm
    for _, hx, hy in g.PIN_STOP_HOLES:
        body = cut_bore(body, (hx, hy, g.RAIL_HEAD_Z1), (0.0, 0.0, -1.0), g.PIN_STOP_D, 10.0)

    # Cut 4 x M5 bench-bolting slots in base flanges (25 mm / 1" breadboard compatible)
    for x_slot in (35.0, 98.0):
        for sy in (-1.0, 1.0):
            sl = Pos(x_slot, sy * 33.5, -0.5) * extrude(
                SlotCenterToCenter(8.0, g.M5_BENCH_SLOT_W), g.BASE_T + 1.0
            )
            body -= sl

    # Cut JLC3DP factory M3*4*5 insert B1 on probe tunnel roof
    for ins in g.factory_inserts():
        if ins.part == "br_base":
            body = cut_insert(body, ins)

    # Engrave model label cleanly between the two -Y bolt slots (>= 1.0 mm stroke & island everywhere)
    body = engrave_top_z(
        body, "HGM09", x=66.5, y=-29.0, z_top=g.BASE_T,
        size=9.5, rot_deg=0.0, mark_log=mark_log, tag="base_hgm09",
    )
    return body


# ---------------------------------------------------------------------------
# Piece 2: Monolithic Sliding Magnet Carriage (br_carriage)
# ---------------------------------------------------------------------------
def build_carriage(mark_log: dict | None = None):
    deck = box_span(0.0, g.CARR_LEN_X, g.CARR_OUTER_Y_NEG, g.CARR_OUTER_Y_POS, g.CARR_FLOOR_Z0, g.CARR_FLOOR_Z1)

    y_head_in = g.RAIL_HEAD_HALF_Y + g.RAIL_SLIDE_CLEAR     # 16.15 mm
    y_neck_in = g.RAIL_NECK_HALF_Y + g.RAIL_SLIDE_CLEAR     # 11.15 mm
    z_lip_top = g.RAIL_NECK_Z1 - g.RAIL_SLIDE_CLEAR         # 12.85 mm

    pos_claw_web = box_span(0.0, g.CARR_LEN_X, y_head_in, g.CARR_CLAW_OUTER_Y, g.CARR_CLAW_Z0, g.CARR_FLOOR_Z0)
    pos_claw_lip = box_span(0.0, g.CARR_LEN_X, y_neck_in, g.CARR_CLAW_OUTER_Y, g.CARR_CLAW_Z0, z_lip_top)

    neg_claw_web = box_span(0.0, g.CARR_LEN_X, -g.CARR_CLAW_OUTER_Y, -y_head_in, g.CARR_CLAW_Z0, g.CARR_FLOOR_Z0)
    neg_claw_lip = box_span(0.0, g.CARR_LEN_X, -g.CARR_CLAW_OUTER_Y, -y_neck_in, g.CARR_CLAW_Z0, z_lip_top)
    # C1 boss block over X in [0, 22], leaving X = 35.0 completely open underneath for Z-shelf screws!
    neg_c1_block = box_span(0.0, 22.0, g.CARR_OUTER_Y_NEG, -y_head_in, g.CARR_CLAW_Z0, g.CARR_FLOOR_Z0)

    cheek_neg = box_span(0.0, g.CARR_LEN_X, g.CARR_OUTER_Y_NEG, -g.CARR_BAY_HALF_Y, g.CARR_FLOOR_Z1, g.CARR_TOP_Z)
    cheek_pos = box_span(0.0, g.CARR_LEN_X, g.CARR_BAY_HALF_Y, g.CARR_OUTER_Y_POS, g.CARR_FLOOR_Z1, g.CARR_TOP_Z)

    front_wall = box_span(0.0, g.CARR_FRONT_WALL_T, -g.CARR_BAY_HALF_Y, g.CARR_BAY_HALF_Y, g.CARR_FLOOR_Z1, g.CARR_BRIDGE_Z0)
    front_bridge = box_span(0.0, g.CARR_BRIDGE_X1, -g.CARR_BAY_HALF_Y, g.CARR_BAY_HALF_Y, g.CARR_BRIDGE_Z0, g.CARR_TOP_Z)

    # Integral 11.0 mm rear pusher wall [59, 70] x [-32, +32] x [25, 66]
    rear_wall = box_span(g.CARR_REAR_X0, g.CARR_LEN_X, -g.CARR_BAY_HALF_Y, g.CARR_BAY_HALF_Y, g.CARR_FLOOR_Z1, g.CARR_TOP_Z)

    part = (
        deck + pos_claw_web + pos_claw_lip + neg_claw_web + neg_claw_lip
        + neg_c1_block + cheek_neg + cheek_pos + front_wall + front_bridge + rear_wall
    )

    # Ø4.00 mm optical centering bore at (Y = 0, Z = Z_AXIS = 48.00)
    part = cut_bore(part, (0.0, 0.0, g.Z_AXIS), (1.0, 0.0, 0.0), g.WINDOW_D, g.CARR_FRONT_WALL_T + 1.0)

    # Two vertical M3 clearance holes through floor for br_z_shelf height-setting screws
    for sy in (-1.0, 1.0):
        part = cut_bore(
            part, (g.ZSHELF_SCREW_X, sy * g.ZSHELF_SCREW_Y, g.CARR_FLOOR_Z0),
            (0.0, 0.0, 1.0), 3.60, g.CARR_FLOOR_Z1 - g.CARR_FLOOR_Z0 + 1.0,
        )

    # Cut JLC3DP factory M3*4*5 inserts C1..C5
    for ins in g.factory_inserts():
        if ins.part == "br_carriage":
            part = cut_insert(part, ins)

    # Engrave "CAR" on -Y top deck (well clear of all 5 insert flats, >= 1.0 mm strokes & gaps!)
    part = engrave_top_z(
        part, "CAR", x=35.0, y=-39.5, z_top=g.CARR_TOP_Z,
        size=8.5, mark_log=mark_log, tag="carr_id",
    )
    return part


# ---------------------------------------------------------------------------
# Piece 3: Adjustable Z-Shelf (br_z_shelf) — local Z in [0, 8.50]
# ---------------------------------------------------------------------------
def build_z_shelf(mark_log: dict | None = None):
    part = box_span(g.ZSHELF_X0, g.ZSHELF_X1, -g.ZSHELF_HALF_Y, g.ZSHELF_HALF_Y, 0.0, g.ZSHELF_T)
    for ins in g.factory_inserts():
        if ins.part == "br_z_shelf":
            part = cut_insert(part, ins)
    part = engrave_top_z(part, "Z", x=52.0, y=0.0, z_top=g.ZSHELF_T, size=9.0, mark_log=mark_log, tag="zshelf_z")
    return part


# ---------------------------------------------------------------------------
# Piece 4: Top-Locking +Y Batch Reference Fence (br_y_fence)
# ---------------------------------------------------------------------------
def build_y_fence(mark_log: dict | None = None):
    """Built with active -Y datum face at local Y = 0.00 (place at Pos(S, +Ly/2, 0))."""
    plate = box_span(g.FENCE_X0, g.FENCE_X1, 0.0, g.FENCE_PLATE_T, g.FENCE_Z0, g.FENCE_ARM_Z1)
    arm_y1 = 42.50
    arm = box_span(g.FENCE_X0, g.FENCE_X1, 0.0, arm_y1, g.CARR_TOP_Z + 0.05, g.FENCE_ARM_Z1)
    part = plate + arm

    # Two transverse M3 clamping slots at X = 16.0 and X = 42.0 covering Y_local in [9.0, 37.5] (Ly = 5..60 mm)
    slot_len = 37.50 - 9.00
    slot_ymid = (37.50 + 9.00) / 2.0
    for sx in (g.C3_XY[0], g.C4_XY[0]):
        sl = (
            Pos(sx, slot_ymid, g.CARR_TOP_Z - 0.5)
            * Rot(0, 0, 90)
            * extrude(SlotCenterToCenter(slot_len, 3.50), (g.FENCE_ARM_Z1 - g.CARR_TOP_Z) + 1.5)
        )
        part -= sl

    part = engrave_top_z(part, "Y", x=29.0, y=slot_ymid, z_top=g.FENCE_ARM_Z1, size=8.5, mark_log=mark_log, tag="fence_y")
    return part


# ---------------------------------------------------------------------------
# Placement Helpers for Assembly & Interference Verification
# ---------------------------------------------------------------------------
def place_carriage(carr, spacer_s: float = 0.0):
    return Pos(spacer_s, 0.0, 0.0) * carr


def place_z_shelf(zshelf, spacer_s: float = 0.0, hz: float = 12.70):
    z0 = g.Z_AXIS - hz / 2.0 - g.ZSHELF_T
    return Pos(spacer_s, 0.0, z0) * zshelf


def place_y_fence(fence, spacer_s: float = 0.0, ly: float = 12.70):
    return Pos(spacer_s, ly / 2.0, 0.0) * fence


def build_all() -> tuple[dict[str, object], dict[str, dict]]:
    """Build all 4 printable PA12-HP solids and return ``(parts_dict, engraving_reports)``."""
    marks: dict[str, dict] = {}
    parts: dict[str, object] = {
        "br_base": build_base(marks),
        "br_carriage": build_carriage(marks),
        "br_z_shelf": build_z_shelf(marks),
        "br_y_fence": build_y_fence(marks),
    }
    return parts, marks


def build_assembly(parts: dict[str, object], spacer_s: float = 6.0, mag: g.MagnetSpec | None = None):
    """Assemble the 4-piece harness at stop ``spacer_s`` with ``mag`` (default: 12.7 mm SmCo cube)."""
    if mag is None:
        mag = g.CATALOG_MAGNETS[3]
    items = [
        parts["br_base"],
        place_carriage(parts["br_carriage"], spacer_s),
        place_z_shelf(parts["br_z_shelf"], spacer_s, mag.hz),
        place_y_fence(parts["br_y_fence"], spacer_s, mag.ly),
    ]
    return Compound(children=items)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    parts, marks = build_all()
    for name, solid in parts.items():
        step_p = OUT / f"{name}.step"
        stl_p = OUT / f"{name}.stl"
        export_step(solid, str(step_p))
        export_stl(solid, str(stl_p), tolerance=STL_TOL[0], angular_tolerance=STL_TOL[1])
        bb = solid.bounding_box()
        dims = (bb.max.X - bb.min.X, bb.max.Y - bb.min.Y, bb.max.Z - bb.min.Z)
        print(f"wrote {name:16s}  valid={str(solid.is_valid):5s}  bbox={dims[0]:6.2f} x {dims[1]:6.2f} x {dims[2]:6.2f} mm")

    asm = build_assembly(parts, spacer_s=6.0)
    export_step(asm, str(OUT / "br_harness_assembly.step"))
    print(f"wrote br_harness_assembly.step ({len(parts)} printable parts)")

    bad_marks = [k for k, r in marks.items() if not r["ok"]]
    print(f"engraving checks: {len(marks)} labels, {len(bad_marks)} failed")
    for k in bad_marks:
        print("  FAIL:", k, marks[k])
    return 1 if bad_marks else 0


if __name__ == "__main__":
    sys.exit(main())
