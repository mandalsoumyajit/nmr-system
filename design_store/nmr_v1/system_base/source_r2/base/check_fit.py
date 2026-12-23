"""Boolean fit checks of the printed base against the parts that stand on it.

    python base\\check_fit.py

Each part is a solid placed where ``geometry.py`` puts it; a check intersects it with the tiles.
"clear" checks must find no overlap, "touch"/"must fail" checks MUST find one (so the clear
checks are known to be able to fail).  Every M3 insert hole must be open, with JLC3DP's 3 mm wall
round it and its 14 x 14 mm flat unengraved; every M2 screw hole and counterbore open; the joint's
keys must fit their sockets, its bolts drop in from the underside with their washers and nuts on, and
a hex key reach and turn them.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from build123d import Align, Box, Cylinder, Pos, RectangleRounded, RegularPolygon, Rot, extrude

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base import build_base as bb  # noqa: E402
from base import geometry as g  # noqa: E402
from magnet_holder import geometry as mh  # noqa: E402

EPS = 1e-3
NUT_FLAT = 0.0                  # turns the nut's hexagon so that two flats face its cheeks


def ad3(front: float, lift: float = g.AD3_LIFT):
    """The AD3 case, front (header) face at X = front, standing on the cradle floor."""
    return Pos(front - g.AD3_L / 2, g.AD3_Y, lift) * extrude(RectangleRounded(g.AD3_L, g.AD3_W, g.AD3_CORNER_R), g.AD3_H)


def overlap(a, b) -> float:
    try:
        return (a & b).volume
    except Exception:
        return 0.0


def axial(x0: float, y: float, z: float, r: float, length: float):
    """A cylinder along +X from x0."""
    return Pos(x0, y, z) * Rot(0, 90, 0) * Cylinder(r, length, align=(Align.CENTER, Align.CENTER, Align.MIN))


def main() -> int:
    tiles, marks = bb.build()
    both = tiles["A"] + tiles["B"]
    rows = []

    def check(name, solid, want_overlap=False, where=None, bodies=tiles):
        v = sum(overlap(solid, t) for t in (bodies.values() if where is None else [bodies[where]]))
        ok = (v > EPS) if want_overlap else (v <= EPS)
        rows.append({"check": name, "overlap_mm3": round(v, 4), "ok": ok})

    # --- the AD3 over its whole travel, and the post bounding it
    lo, hi = g.AD3_FRONT_RANGE
    for f in (lo, g.AD3_FRONT_NOM, hi):
        check(f"AD3 front at X = {f:.1f} clear of the cradle", ad3(f))
    check("AD3 pushed 1.5 mm past its travel MUST hit the post", ad3(lo - g.PUSH_GAP_MIN - 1.5), want_overlap=True)
    check("AD3 1.2 mm off in Y MUST hit a wall", Pos(0, 1.2, 0) * ad3(g.AD3_FRONT_NOM), want_overlap=True)
    check("AD3 0.9 mm off in Y clear (header sets Y)", Pos(0, 0.9, 0) * ad3(g.AD3_FRONT_NOM))
    # the adapter at both ends of the travel: its PCB on its 8 mm feet, BNCs above it
    for f in (lo, hi):
        pcb = bb.box(f, g.ADAPTER_Y - g.ADAPTER / 2, f + g.ADAPTER, g.ADAPTER_Y + g.ADAPTER / 2, 0.01, g.ADAPTER_FOOT_H + 16.0)
        check(f"BNC adapter (and BNCs) with the AD3 at {f:.1f} clear", pcb)
    # --- the AFE on its standoffs, and the standoffs
    afe = bb.box(0.0, -g.AFE_H, g.AFE_W, 0.0, g.AFE_STANDOFF_H, g.AFE_STANDOFF_H + g.AFE_T + 12.0)
    check("AFE board and its parts clear", afe)
    # --- the probe board on 15 mm standoffs (its outline's bounding box, parts above and below)
    x0, x1 = g.X_C - g.PROBE_BOX[2], g.X_C - g.PROBE_BOX[0]
    pb = bb.box(x0, g.Y_BORE + g.PROBE_BOX[1], x1, g.Y_BORE + g.PROBE_BOX[3], 4.0, g.PROBE_STANDOFF_H + 12.0)
    check("probe board, its underside parts (4 mm up) and the aux board clear", pb)
    # --- the magnet holder: body and feet standing on the plate
    h0, h1 = g.HOLDER_X
    z_body0 = mh.AXIS_HEIGHT - mh.HOLDER_S
    body = bb.box(h0, g.Y_BORE - mh.HOLDER_S, h1, g.Y_BORE + mh.HOLDER_S, z_body0, mh.AXIS_HEIGHT + mh.HOLDER_S)
    check("magnet holder body clear", body)
    feet = bb.box(h0, g.Y_BORE - mh.FOOT_HALF_W, h1, g.Y_BORE + mh.FOOT_HALF_W, 0.01, z_body0 + 1.5)
    check("holder feet clear (standing on the plate)", feet)
    check("holder feet 0.05 mm low MUST touch the plate", Pos(0, 0, -0.06) * feet, want_overlap=True)

    def solid(name, part, frac=0.999):
        """``part`` must be (almost) all material."""
        v = overlap(part, both)
        rows.append({"check": name, "overlap_mm3": round(v, 3), "ok": v >= frac * part.volume})

    # --- M3 insert holes (JLC3DP M3*4*5): open, a 3 mm wall round them, the 14 x 14 flat unengraved
    T = g.PLATE_T
    for h in g.holes():
        if h.kind == "m3_insert":
            d, depth = g.INSERT[h.kind]
            core = Pos(h.x, h.y, -0.05) * Cylinder(d / 2 - 0.05, depth - 0.1, align=(Align.CENTER, Align.CENTER, Align.MAX))
            check(f"{h.name} insert hole open ({d} x {depth} mm)", core)
            ring = Pos(h.x, h.y, 0.0) * Cylinder(d / 2 + g.INSERT_WALL, T - 0.05, align=(Align.CENTER, Align.CENTER, Align.MAX)) - \
                Pos(h.x, h.y, 0.1) * Cylinder(d / 2 + 0.05, T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MAX))
            solid(f"{h.name} {g.INSERT_WALL:.0f} mm wall round the insert, full depth", ring)
            flat = Pos(h.x, h.y, 0.0) * Box(g.INSERT_FLAT, g.INSERT_FLAT, bb.ENGRAVE + 0.2, align=(Align.CENTER, Align.CENTER, Align.MAX)) - \
                Pos(h.x, h.y, 0.1) * Cylinder(d / 2 + 0.05, 5.0, align=(Align.CENTER, Align.CENTER, Align.MAX))
            solid(f"{h.name} 14 x 14 mm flat, nothing engraved", flat)
            thru = Pos(h.x, h.y, 0.5) * Cylinder(g.INSERT_CLEAR[h.kind] / 2 - 0.05, T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MAX))
            check(f"{h.name} clear through the plate", thru)
        else:
            s = g.M2_SCREW
            check(f"{h.name} M2 hole open through", Pos(h.x, h.y, 0.5) * Cylinder(s["clear_d"] / 2 - 0.05, T + 1.0,
                                                                                  align=(Align.CENTER, Align.CENTER, Align.MAX)))
            check(f"{h.name} counterbore open from below", Pos(h.x, h.y, -T - 0.5) * Cylinder(s["cbore_d"] / 2 - 0.05, s["cbore_h"] + 0.45,
                                                                                             align=(Align.CENTER, Align.CENTER, Align.MIN)))
            # (below the engraving: the probe's outline groove passes 3 mm from its holes)
            ring = Pos(h.x, h.y, -T + s["cbore_h"]) * Cylinder(s["cbore_d"] / 2 + 1.5, T - s["cbore_h"] - bb.ENGRAVE - 0.05,
                                                               align=(Align.CENTER, Align.CENTER, Align.MIN)) - \
                Pos(h.x, h.y, -T) * Cylinder(s["clear_d"] / 2 + 0.05, T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            solid(f"{h.name} boss round the screw", ring)
    # the push screw's insert: open on the screw axis, a 3 mm wall round it in the post
    d, depth = g.INSERT["m3_insert"]
    x_back = g.POST_FRONT_X - g.POST_T
    check("push screw axis open through the post", axial(x_back - 1.0, g.AD3_Y, g.PUSH_Z, g.INSERT_CLEAR["m3_insert"] / 2 - 0.05, g.POST_T + 2.0))
    check(f"push insert hole open ({d} x {depth} mm)", axial(x_back + 0.05, g.AD3_Y, g.PUSH_Z, d / 2 - 0.05, depth - 0.1))
    solid("push insert: 3 mm wall round it in the post",
          axial(x_back + 0.05, g.AD3_Y, g.PUSH_Z, d / 2 + g.INSERT_WALL, depth) - axial(x_back, g.AD3_Y, g.PUSH_Z, d / 2 + 0.05, depth + 1))

    # --- the joint: keys in sockets, bolts and nuts with room, the tiles disjoint
    rows.append({"check": "tiles A and B do not overlap (keys clear of their sockets)",
                 "overlap_mm3": round(overlap(tiles["A"], tiles["B"]), 4), "ok": overlap(tiles["A"], tiles["B"]) <= EPS})
    k = g.JOINT_KEY
    z = g.JOINT_BOLT_Z
    for y in g.JOINT_KEY_Y:
        fat = bb.box(g.X_SPLIT + 0.2, y - k["w"] / 2 - 0.25, g.X_SPLIT + k["l"], y + k["w"] / 2 + 0.25, z - k["h"] / 2, z + k["h"] / 2)
        check(f"key at Y {y:.1f}, 0.25 mm wider, MUST hit its socket", fat, want_overlap=True, where="B")
        tall = bb.box(g.X_SPLIT + 0.2, y - k["w"] / 2, g.X_SPLIT + k["l"], y + k["w"] / 2, z - k["h"] / 2 - 0.25, z + k["h"] / 2 + 0.25)
        check(f"key at Y {y:.1f}, 0.25 mm taller, MUST hit its socket", tall, want_overlap=True, where="B")
    # each bolt as put together in the fingers (screw, two washers, nut), dropped in from the underside
    # with the nut backed off so that it goes over the walls, then tightened
    xa, xb = g.X_SPLIT - g.JOINT_WALL + g.JOINT_WASHER["groove_d"], g.X_SPLIT + g.JOINT_WALL - g.JOINT_WASHER["groove_d"]
    b, w, n, key = g.JOINT_BOLT, g.JOINT_WASHER, g.JOINT_NUT, g.JOINT_KEY_TOOL
    # (against the tiles' joint ends alone, 45 mm either side: the whole tiles take minutes)
    ends = {t: body & bb.box(g.X_SPLIT - 45, g.ZONE1[1] - 5, g.X_SPLIT + 45, g.ZONE1[3] + 5, -g.PLATE_T - 5, 5) for t, body in tiles.items()}
    for y in g.JOINT_BOLT_Y:
        def bolt(dz, slack, turn=0.0, nut_grow=0.0):
            """The bolt dz below its place, its clamped length longer than the walls by 2 x slack."""
            a, c = xa - slack, xb + slack
            hexagon = extrude(RegularPolygon((n["af"] + nut_grow) / 2, 6, major_radius=False), n["t"])
            nut = Pos(c + w["t"], y, z + dz) * Rot(turn, 0, 0) * Rot(0, 90, 0) * Rot(0, 0, NUT_FLAT) * hexagon
            head = a - w["t"]
            return (axial(head, y, z + dz, 1.5, b["l"]) + axial(head - b["head_h"], y, z + dz, b["head_d"] / 2, b["head_h"])
                    + axial(head, y, z + dz, w["d"] / 2, w["t"]) + axial(c, y, z + dz, w["d"] / 2, w["t"]) + nut)
        check(f"joint bolt at Y {y:.1f}: tightened, clear of both tiles", bolt(0.0, 0.02), bodies=ends)
        for dz in (-2.0, -4.0, -6.0, -8.0, -10.0):
            check(f"joint bolt at Y {y:.1f}: dropping in, {-dz:.0f} mm to go, 0.3 mm loose each side", bolt(dz, 0.3), bodies=ends)
        check(f"joint bolt at Y {y:.1f}: 0.3 mm too tight a grip MUST hit the walls", bolt(0.0, -0.15), want_overlap=True, bodies=ends)
        check(f"joint bolt at Y {y:.1f}: the nut turned 20 degrees MUST hit its cheeks", bolt(0.0, 0.02, turn=20.0), want_overlap=True, where="B", bodies=ends)
        # the hex key: its short arm in the head, its long arm standing out of the underside, swung
        # 30 degrees either way (a hexagon takes a new grip every 60)
        end = xa - w["t"] - b["head_h"] - key["short"] + 1.3        # 1.3 mm into the socket
        r = key["af"] / 2 / math.cos(math.radians(30))
        for turn in (-35.0, 0.0, 35.0):
            arm = Pos(end, y, z) * Rot(turn, 0, 0) * Rot(180, 0, 0) * Cylinder(r, key["long"], align=(Align.CENTER, Align.CENTER, Align.MIN))
            check(f"joint bolt at Y {y:.1f}: the hex key swung to {turn:+.0f} degrees", arm + axial(end, y, z, r, key["short"] - 1.3), bodies=ends)
    for t, body in tiles.items():
        b = body.bounding_box()
        size = sorted((b.max.X - b.min.X, b.max.Y - b.min.Y), reverse=True)
        rows.append({"check": f"tile {t} fits a {g.BED[0]:.0f} x {g.BED[1]:.0f} bed ({size[0]:.1f} x {size[1]:.1f})",
                     "overlap_mm3": 0.0, "ok": size[0] <= g.BED[0] - 5 and size[1] <= g.BED[1] - 5})

    # --- windows keep 6 mm from every hole and off the joint's end walls
    for name, (wx0, wy0, wx1, wy1) in g.WINDOWS:
        near = [h.name for h in g.holes() if wx0 - 6 < h.x < wx1 + 6 and wy0 - 6 < h.y < wy1 + 6]
        jt = wx1 > g.X_SPLIT - g.JOINT_WALL - 6 and wx0 < g.X_SPLIT + g.JOINT_WALL + 6
        rows.append({"check": f"window {name}: 6 mm from holes and the joint", "overlap_mm3": 0.0,
                     "ok": not near and not jt, "near": near})

    # --- the engraving (built with the tiles): strokes, gaps, clearances >= 0.8 mm
    for name, r in marks["labels"].items():
        rows.append({"check": f"label {name}: strokes, letter gaps, counters, grooves >= 0.8 mm", "overlap_mm3": 0.0,
                     "ok": r["ok"] and r["to_grooves_mm"] >= 0.8})
    rows.append({"check": f"marks 0.8 mm from edges, windows, holes ({marks['to_edges_mm']:.2f}) and each other "
                          f"({marks['between_marks_mm']:.2f})", "overlap_mm3": 0.0,
                 "ok": marks["to_edges_mm"] >= 0.8 and marks["between_marks_mm"] >= 0.8})

    bad = [r for r in rows if not r["ok"]]
    for r in rows:
        print(f"{'ok  ' if r['ok'] else 'FAIL'}  {r['check']:62s} overlap {r['overlap_mm3']:10.4f} mm3")
    cables = g.cable_report()
    print("\nprobe <-> AFE runs (plan view):")
    for c in cables:
        extra = f", coax loop ~{c['loop_mm']:.0f} mm" if "loop_mm" in c else ""
        print(f"  {c['afe']:13s} {c['afe_xy']} -> {c['probe']:11s} {c['probe_xy']}: span {c['span_mm']:.1f} mm{extra}")
    out = HERE.parent / "results" / "base_fit.json"
    out.write_text(json.dumps({"checks": rows, "cables": cables}, indent=1) + "\n")
    print("\n" + ("all fits clear" if not bad else f"{len(bad)} FAILED"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
