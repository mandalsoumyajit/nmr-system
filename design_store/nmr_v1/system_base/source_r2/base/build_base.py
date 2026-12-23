"""The printed system base, in two butt-jointed tiles (build123d / OpenCascade).

    python base\\build_base.py

writes ``base/out/base_tile_A.step``/``.stl`` (AD3 cradle, adapter, AFE's AD3 end) and
``base_tile_B.step``/``.stl`` (AFE's probe end, probe board, magnet holder).  Every position is
``geometry.py``'s, which reads the holes from the board files and the holder geometry.

Printed in SLA resin (JLC3DP 9600 resin), which warps where a section is thick or changes
thickness.  Features (base frame: X along the line, Y across, Z up from the plate's top face):
* a 3 mm top skin on 3 mm ribs, 10 mm deep, open underneath: every wall about the same
  thickness; the top face is the datum everything stands on, and every corner is rounded;
* the AD3 cradle: two side walls on the case's flat sides (1.0 mm clearance each side) and a
  push post behind its back face, between the USB-C socket and the 5 V jack, with an M3 insert
  for a thumb screw that pushes the AD3 and the adapter home into the AFE's socket; the walls
  and the post are rounded into the plate and stand on solid strips;
* M3 holes for JLC3DP's brass insert service (type M3*4*5): the AFE's four 8 mm standoffs, the
  holder's four feet and the push screw, each in a boss with a 3 mm wall and a 14 x 14 mm flat
  with nothing engraved; the probe board's four M2 standoffs take screws from counterbores in the
  underside (JLC has no M2 insert);
* a butt joint under the AFE: the tiles' 5 mm end walls bolted together by four M3 screws and
  nuts dropped into slots from the underside, each nut held between two cheeks, and two printed keys that set the top faces flush;
* engraved outlines and labels, 1.0 mm wide and deep (labels in Verdana Bold, 7 mm), every
  inside corner rounded, every stroke and every wall between or inside strokes >= 0.8 mm (JLC3DP's
  minimum); lightening windows where nothing stands.
"""

from __future__ import annotations

import sys
from pathlib import Path

from build123d import (Align, Box, Circle, Cylinder, Face, Kind, Polygon, Pos, Rectangle, RectangleRounded, Rot, Sketch,
                       export_step, export_stl, extrude, offset)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base import geometry as g  # noqa: E402
from tools import engraving  # noqa: E402

OUT = HERE / "out"
T = g.PLATE_T
ENGRAVE = 1.0
GROOVE = 1.0
ROOT_R = 2.0            # fillet where the cradle walls and the post meet the plate


def box(x0: float, y0: float, x1: float, y1: float, z0: float, z1: float):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def rect(x0: float, y0: float, x1: float, y1: float):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0)


# ============================================================================ 2-D layout
def outline() -> Face:
    """The plate's plan: both zones, every corner (the inside one too) rounded."""
    f = (rect(*g.ZONE1) + rect(*g.ZONE2)).faces()[0]
    return f.fillet_2d(g.CORNER_R, f.vertices())


def window(x0: float, y0: float, x1: float, y1: float, grow: float = 0.0):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2) * RectangleRounded(x1 - x0 + 2 * grow, y1 - y0 + 2 * grow, g.WINDOW_R + grow)


def cradle_footprints() -> list[tuple[float, float, float, float]]:
    """(x0, y0, x1, y1) of the two cradle walls and the push post."""
    half = g.AD3_W / 2 + g.AD3_CLEAR_Y
    out = []
    for sy in (+1, -1):
        y0 = g.AD3_Y + sy * half
        out.append((g.WALLS_X[0], min(y0, y0 + sy * g.WALL_T), g.WALLS_X[1], max(y0, y0 + sy * g.WALL_T)))
    out.append((g.POST_FRONT_X - g.POST_T, g.AD3_Y - g.POST_W / 2, g.POST_FRONT_X, g.AD3_Y + g.POST_W / 2))
    return out


def _opened(f: Face, r: float) -> list[Face]:
    """Morphological opening of a face (erode, then dilate, by r): drops pockets and slivers
    narrower than 2r (they stay solid) and rounds the corners of the rest."""
    try:
        er = offset(f, -r, kind=Kind.ARC)
    except Exception:
        return []               # narrower than 2r everywhere
    if not er.faces() or er.area < 1e-6:
        return []
    return list(offset(er, r, kind=Kind.ARC).faces())


def pockets() -> Sketch:
    """The underside pockets: inside the rim, between the ribs, bosses, window rims, the joint's
    end walls and the solid strips under the cradle."""
    plan = outline()
    inner = Face(plan.outer_wire().offset_2d(-g.RIB))
    solid = []
    for x in g.RIBS_X:
        solid.append(rect(x - g.RIB / 2, g.ZONE1[1] - 5, x + g.RIB / 2, g.ZONE1[3] + 5))
    for y in g.RIBS_Y["zone1"]:
        solid.append(rect(g.X_START - 5, y - g.RIB / 2, g.ZONE2[0] + g.RIB, y + g.RIB / 2))
    for y in g.RIBS_Y["zone2"]:
        solid.append(rect(g.ZONE2[0], y - g.RIB / 2, g.X_END + 5, y + g.RIB / 2))
    solid.append(rect(g.X_SPLIT - g.JOINT_WALL, g.ZONE1[1] - 5, g.X_SPLIT + g.JOINT_WALL, g.ZONE1[3] + 5))
    for _, w in g.WINDOWS:
        solid.append(window(*w, grow=g.RIB))
    for h in g.holes():
        solid.append(Pos(h.x, h.y) * Circle(g.BOSS_D[h.kind] / 2))
    for (x0, y0, x1, y1) in cradle_footprints():
        solid.append(rect(x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0))
    region = Sketch([inner])
    for s in solid:
        region -= s
    faces = []
    for f in region.faces():
        faces += _opened(f, g.POCKET_R)
    return Sketch(faces)


# ============================================================================ engraving
def groove(p0: tuple[float, float], p1: tuple[float, float]):
    """A straight engraved line, round-ended so that lines meeting at a corner leave no notch."""
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    n = (dx * dx + dy * dy) ** 0.5
    caps = Pos(x0, y0) * Circle(GROOVE / 2) + Pos(x1, y1) * Circle(GROOVE / 2)
    if n < 1e-6:
        return caps
    nx, ny = -dy / n * GROOVE / 2, dx / n * GROOVE / 2
    pts = [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]
    area2 = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    pts = pts if area2 > 0 else pts[::-1]
    return Polygon(*pts, align=None) + caps


def rect_grooves(x0, y0, x1, y1, sides: str = "tbrl"):
    lines = {"b": ((x0, y0), (x1, y0)), "r": ((x1, y0), (x1, y1)), "t": ((x1, y1), (x0, y1)), "l": ((x0, y1), (x0, y0))}
    return [groove(*lines[s]) for s in sides]


def probe_outline_segments() -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The main probe board's Edge.Cuts, in the base frame (arcs as chords): its shadow."""
    import re
    text = g.PROBE_PCB.read_text(encoding="utf-8")
    segs = []
    for b in g._blocks(text, "gr_"):
        if '"Edge.Cuts"' not in b:
            continue
        s = re.search(r"\(start\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)
        e = re.search(r"\(end\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)
        if s and e:
            p0 = g.probe_xy(float(s.group(1)) - g.KICAD_ORIGIN, float(s.group(2)) - g.KICAD_ORIGIN)
            p1 = g.probe_xy(float(e.group(1)) - g.KICAD_ORIGIN, float(e.group(2)) - g.KICAD_ORIGIN)
            segs.append((p0, p1))
    return segs


def labels() -> list[tuple[str, object]]:
    xf = g.AD3_FRONT_NOM
    rows = [("AD3", Pos(xf - 60.0, g.AD3_Y + 40.0) * engraving.text_sketch("AD3", size=10.0)),
            # beside the post, reading along Y: the AD3 window takes the room in front of it
            ("PUSH", Pos(g.POST_FRONT_X + 11.0, g.AD3_Y) * Rot(0, 0, 90) * engraving.text_sketch("PUSH")),
            ("ADAPTER", Pos(xf + 30.0, g.ADAPTER_Y + 22.0) * engraving.text_sketch("ADAPTER")),
            ("AFE", Pos(85.0, -8.5) * engraving.text_sketch("AFE")),
            ("PROBE", Pos(g.X_PROBE_REAR + 24.0, g.Y_BORE) * engraving.text_sketch("PROBE"))]
    return rows


def insert_flats():
    """The 14 x 14 mm flat (plus 0.5 mm) round each M3 insert, which JLC needs and nothing is engraved on."""
    s = g.INSERT_FLAT + 1.0
    return [Pos(h.x, h.y) * Rectangle(s, s) for h in g.holes() if h.kind == "m3_insert"]


def marks() -> tuple[Sketch, dict]:
    """All engraved marks as one 2-D sketch on the top face, and their checks."""
    lines = []
    xf = g.AD3_FRONT_NOM
    lines += rect_grooves(xf - g.AD3_L, g.AD3_Y - g.AD3_W / 2, xf, g.AD3_Y + g.AD3_W / 2)
    # the adapter's top and bottom only (its left side is the AD3's front, its right 1 mm from the
    # AFE's edge), stopped 1 mm short so 1 mm of material stands between them and the AFE's groove
    lines += rect_grooves(xf, g.ADAPTER_Y - g.ADAPTER / 2, xf + g.ADAPTER - 1.0, g.ADAPTER_Y + g.ADAPTER / 2, sides="tb")
    lines += rect_grooves(0.0, -g.AFE_H, g.AFE_W, 0.0)
    lines += [groove(a, b) for a, b in probe_outline_segments()]
    hx0, hx1 = g.HOLDER_X
    lines += rect_grooves(hx0, g.Y_BORE - g.HOLDER_FOOT_W / 2, hx1, g.Y_BORE + g.HOLDER_FOOT_W / 2)
    grooves = Sketch([])
    for ln in lines:
        grooves += ln
    texts = labels()
    sk = grooves
    for _, t in texts:
        sk += t
    for m in insert_flats():
        sk -= m
    # round the inside corners where grooves meet or cross at a sharp angle (the probe's outline),
    # as the labels' already are: no wedge of material between two grooves ends in a point
    sk = engraving.closed(sk)

    # checks: each label's strokes, gaps and counters; labels 0.8 mm off the grooves; the marks
    # 0.8 mm inside the plate's edge and off every window and hole
    rep = {"labels": {}}
    for name, t in texts:
        r = engraving.report(t.faces())
        r["to_grooves_mm"] = t.distance_to(grooves)
        rep["labels"][name] = r
    forbidden = (Pos(0, 0) * Rectangle(2000, 2000)) - Sketch([outline()])
    for _, w in g.WINDOWS:
        forbidden += window(*w)
    for h in g.holes():
        if h.kind != "m3_insert":
            forbidden += Pos(h.x, h.y) * Circle(g.M2_SCREW["clear_d"] / 2)
    rep["to_edges_mm"] = sk.distance_to(forbidden)
    rep["between_marks_mm"] = engraving.face_gap(sk.faces())
    # every wall inside the marks (where grooves meet, cross, or end at an insert's flat), by the
    # same closing test as the labels', face by face
    rep["gap_blob_mm2"] = max(engraving.blobs([f], px=0.04)[1] for f in sk.faces())
    rep["ok"] = (all(r["ok"] and r["to_grooves_mm"] >= engraving.MIN_W for r in rep["labels"].values())
                 and rep["to_edges_mm"] >= engraving.MIN_W and rep["between_marks_mm"] >= engraving.MIN_W
                 and rep["gap_blob_mm2"] <= 4 * engraving.GAP_MM2)      # 4x: at 0.04 mm pixels
    return sk, rep


# ============================================================================ the plate
def plate():
    body = Pos(0, 0, -T) * extrude(outline(), T)

    # --- AD3 cradle, rounded into the plate
    walls = cradle_footprints()
    for i, (x0, y0, x1, y1) in enumerate(walls):
        body += box(x0, y0, x1, y1, -0.5, g.POST_H if i == len(walls) - 1 else g.WALL_H)
    if g.AD3_LIFT > 0:
        half = g.AD3_W / 2 + g.AD3_CLEAR_Y
        body += box(g.POST_FRONT_X, g.AD3_Y - half, g.WALLS_X[1], g.AD3_Y + half, -0.5, g.AD3_LIFT)

    # The walls' inner faces stay square (the AD3 has only 1.0 mm a side, its lower edges would ride
    # on a fillet); the post's front, which the AD3 stops 1.0 mm short of, takes a 0.8 mm one.
    half = g.AD3_W / 2 + g.AD3_CLEAR_Y

    def root(e) -> str | None:
        c = e.center()
        if abs(c.Z) > 1e-6 or not any(x0 - 0.01 <= c.X <= x1 + 0.01 and y0 - 0.01 <= c.Y <= y1 + 0.01
                                      for (x0, y0, x1, y1) in walls):
            return None
        if abs(abs(c.Y - g.AD3_Y) - half) < 0.01:
            return "inner"
        if abs(c.X - g.POST_FRONT_X) < 0.01:
            return "front"
        return "outer"
    try:
        body = body.fillet(ROOT_R, [e for e in body.edges() if root(e) == "outer"])
        body = body.fillet(0.8, [e for e in body.edges() if root(e) == "front"])
    except Exception as exc:                 # keep the square roots rather than fail the build
        print("warning: cradle root fillets failed:", exc)

    # --- the underside: pockets between the ribs
    body -= Pos(0, 0, -T - 1.0) * extrude(pockets(), T + 1.0 - g.SKIN)

    # --- lightening windows
    for _, w in g.WINDOWS:
        body -= Pos(0, 0, -T - 1.0) * extrude(window(*w), T + 2.0)

    # --- holes
    for h in g.holes():
        if h.kind == "m3_insert":
            d, depth = g.INSERT[h.kind]
            body -= Pos(h.x, h.y, 0.01) * Cylinder(d / 2, depth + 0.01, align=(Align.CENTER, Align.CENTER, Align.MAX))
            # on through the plate: a male-female standoff's 6 mm thread passes through the 5 mm insert
            body -= Pos(h.x, h.y, -T - 1.0) * Cylinder(g.INSERT_CLEAR[h.kind] / 2, T + 1.0,
                                                       align=(Align.CENTER, Align.CENTER, Align.MIN))
        else:
            s = g.M2_SCREW
            body -= Pos(h.x, h.y, -T - 1.0) * Cylinder(s["clear_d"] / 2, T + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            body -= Pos(h.x, h.y, -T - 1.0) * Cylinder(s["cbore_d"] / 2, s["cbore_h"] + 1.0,
                                                       align=(Align.CENTER, Align.CENTER, Align.MIN))
    # the push screw: an M3 insert from the post's back face, clearance on to its front face
    d, depth = g.INSERT["m3_insert"]
    x_back = g.POST_FRONT_X - g.POST_T
    body -= Pos(x_back - 0.01, g.AD3_Y, g.PUSH_Z) * Rot(0, 90, 0) * Cylinder(d / 2, depth + 0.01, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body -= Pos(x_back - 1.0, g.AD3_Y, g.PUSH_Z) * Rot(0, 90, 0) * Cylinder(g.INSERT_CLEAR["m3_insert"] / 2, g.POST_T + 2.0,
                                                                          align=(Align.CENTER, Align.CENTER, Align.MIN))

    # --- engraved placement marks
    sk, rep = marks()
    body -= Pos(0, 0, -ENGRAVE) * extrude(sk, ENGRAVE + 0.01)
    return body, rep


def joint(tile: str):
    """Tile A: its keys (to add).  Tile B: its key sockets (to cut).  Both: the bolts' slots, open to the underside, and
    their washers' grooves (to cut)."""
    k = g.JOINT_KEY
    xa = g.X_SPLIT - g.JOINT_GAP / 2
    xb = g.X_SPLIT + g.JOINT_GAP / 2
    z = g.JOINT_BOLT_Z
    keys = None
    for y in g.JOINT_KEY_Y:
        if tile == "A":
            kb = box(xa - 0.5, y - k["w"] / 2, xb + k["l"], y + k["w"] / 2, z - k["h"] / 2, z + k["h"] / 2)
        else:
            c = k["clear"]
            kb = box(xb - 0.5, y - k["w"] / 2 - c, xb + k["l"] + c, y + k["w"] / 2 + c, z - k["h"] / 2 - c, z + k["h"] / 2 + c)
        keys = kb if keys is None else keys + kb
    bolts = None
    for y in g.JOINT_BOLT_Y:
        w = g.JOINT_WASHER
        b = slot(g.X_SPLIT - g.JOINT_WALL - 1.0, g.X_SPLIT + g.JOINT_WALL + 1.0, y, g.JOINT_BOLT["clear_d"])
        for x0, x1 in ((g.X_SPLIT - g.JOINT_WALL - 0.01, g.X_SPLIT - g.JOINT_WALL + w["groove_d"]),
                       (g.X_SPLIT + g.JOINT_WALL - w["groove_d"], g.X_SPLIT + g.JOINT_WALL + 0.01)):
            b += slot(x0, x1, y, w["groove_w"])
        bolts = b if bolts is None else bolts + b
    return keys, bolts


def slot(x0: float, x1: float, y: float, w: float):
    """A round-topped slot along X at the bolts' height, open to the plate's underside."""
    z = g.JOINT_BOLT_Z
    return Pos(x0, y, z) * Rot(0, 90, 0) * Cylinder(w / 2, x1 - x0, align=(Align.CENTER, Align.CENTER, Align.MIN)) \
        + box(x0, y - w / 2, x1, y + w / 2, -T - 1.0, z)


def nut_cheeks():
    """Tile B: a pair of blocks behind the end wall at each bolt, from the skin to the underside."""
    n, x0, out = g.JOINT_NUT, g.X_SPLIT + g.JOINT_WALL, None
    for y in g.JOINT_BOLT_Y:
        for s in (+1, -1):
            ya, yb = sorted((y + s * n["gap"] / 2, y + s * (n["gap"] / 2 + n["cheek_t"])))
            c = box(x0 - 0.5, ya, x0 + n["cheek_l"], yb, -T, -g.SKIN + 0.5)
            out = c if out is None else out + c
    return out


def build() -> tuple[dict, dict]:
    full, rep = plate()
    big = (g.ZONE1[1] - 10.0, g.ZONE1[3] + 10.0)
    tiles = {"A": full & box(g.X_START - 10.0, big[0], g.X_SPLIT - g.JOINT_GAP / 2, big[1], -T - 5.0, 50.0),
             "B": full & box(g.X_SPLIT + g.JOINT_GAP / 2, big[0], g.X_END + 10.0, big[1], -T - 5.0, 50.0)}
    keys, bolts = joint("A")
    tiles["A"] = tiles["A"] + keys - bolts
    sockets, _ = joint("B")
    tiles["B"] = tiles["B"] + nut_cheeks() - sockets - bolts
    return tiles, rep


def main() -> int:
    OUT.mkdir(exist_ok=True)
    tiles, rep = build()
    for name, r in rep["labels"].items():
        print(f"label {name:8s} stroke blob {r['stroke_blob_mm2']:.3f} mm2, closing fills {r['gap_blob_mm2']:.3f} mm2, "
              f"letter gap {r['face_gap_mm']:.2f}, to grooves {r['to_grooves_mm']:.2f} mm: {'ok' if r['ok'] else 'FAIL'}")
    print(f"marks to edges/windows/holes {rep['to_edges_mm']:.2f} mm, between marks {rep['between_marks_mm']:.2f} mm, "
          f"closing fills {rep['gap_blob_mm2']:.3f} mm2: {'ok' if rep['ok'] else 'FAIL'}")
    for t, body in tiles.items():
        bb = body.bounding_box()
        print(f"tile {t}: valid {body.is_valid}, volume {body.volume / 1000:.1f} cm3 (~{body.volume / 1000 * 1.15:.0f} g resin), "
              f"bbox {bb.max.X - bb.min.X:.1f} x {bb.max.Y - bb.min.Y:.1f} x {bb.max.Z - bb.min.Z:.1f} mm")
        export_step(body, str(OUT / f"base_tile_{t}.step"))
        export_stl(body, str(OUT / f"base_tile_{t}.stl"), tolerance=0.02, angular_tolerance=0.1)
    print("wrote", ", ".join(str(OUT / f"base_tile_{t}.step") for t in tiles))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
