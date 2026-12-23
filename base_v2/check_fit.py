"""Fit checks of the v2 base's built parts (base_v2/out/*.step) against what stands on them.

    python base_v2\\check_fit.py       # -> results/base_v2_fit.json

As v1's (base/check_fit.py): "clear" checks must find no overlap, "MUST" checks must find one, so the clear ones
are known to be able to fail.  One process per tile.
"""

from __future__ import annotations

import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from build123d import Align, Box, Cylinder, Pos, RectangleRounded, RegularPolygon, Rot, extrude, import_step

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base.build_base import box  # noqa: E402
from base_v2 import build_base as bb  # noqa: E402
from base_v2 import geometry as g  # noqa: E402
from tools import engraving  # noqa: E402

EPS, T = 1e-3, g.PLATE_T
DOWN, UP = bb.DOWN, bb.UP


def load(name: str):
    return import_step(str(HERE / "out" / f"{name}.step"))


def vol(a, b) -> float:
    r = a & b
    return 0.0 if r is None else sum(s.volume for s in r.solids())


def axial(x0, y, z, r, length):
    return Pos(x0, y, z) * Rot(0, 90, 0) * Cylinder(r, length, align=UP)


def stand_at(face: float, stand):
    """The fan's stand with its front at Y = face (its foot points to +Y, the magnet), and the fan behind it."""
    f, s = g.FAN, g.STAND
    fan = box(g.FAN_X - f["w"] / 2, face - s["t"] - f["t"], g.FAN_X + f["w"] / 2, face - s["t"], s["zc"] - f["w"] / 2, s["zc"] + f["w"] / 2)
    return Pos(g.FAN_X, face, 0.01) * stand, fan


def things() -> list[tuple[str, object]]:
    """Everything that stands on the plate, as solids."""
    lo, hi = g.AD3_FRONT_RANGE
    out = [(f"AD3, front at X {f:.0f}, on its rails", Pos(f - g.AD3_L / 2, g.AD3_Y, g.AD3_LIFT + .01)
            * extrude(RectangleRounded(g.AD3_L, g.AD3_W, g.AD3_CORNER_R), g.AD3_H)) for f in (lo, g.AD3_FRONT_NOM, hi)]
    out += [(f"BNC adapter, AD3 at {f:.0f}", box(f, g.ADAPTER_Y - 30, f + 60, g.ADAPTER_Y + 30, 4.0, 26.0)) for f in (lo, hi)]
    out.append(("AFE and 4 mm of leads under it", box(0, -g.AFE_H, g.AFE_W, 0, g.AFE_STANDOFF_H - 4, g.AFE_STANDOFF_H + 14)))
    out.append(("probe board and 6 mm of leads under it", box(g.X_C - g.PROBE_BOX[2], g.Y_BORE + g.PROBE_BOX[1], g.X_C - g.PROBE_BOX[0],
                                                             g.Y_BORE + g.PROBE_BOX[3], g.PROBE_UNDER - 6, g.PROBE_UNDER + 12)))
    out.append(("holder body on the plate", box(g.HOLDER_X[0], g.Y_BORE - g.HOLDER_S, g.HOLDER_X[1], g.Y_BORE + g.HOLDER_S, .01, 2 * g.HOLDER_S)))
    out.append(("holder lugs", box(g.HOLDER_X[0], g.Y_BORE - g.LUG_Y, g.HOLDER_X[1], g.Y_BORE + g.LUG_Y, g.mh.FOOT_LIFT, 4.2)))
    return out


def bolt(j, b, dz, slack, turn=0.0):
    """A joint screw with its washers and nut on, dz below its place, gripping 2 x slack more than the walls."""
    B, w, n, z = g.JOINT_BOLT, g.JOINT_WASHER, g.JOINT_NUT, g.JOINT_BOLT_Z + dz
    c = g.JOINT_WALL - w["groove_d"] + slack
    h = -c - w["t"]
    nut = Pos(c + w["t"], 0, z) * Rot(turn, 0, 0) * Rot(0, 90, 0) * extrude(RegularPolygon(n["af"] / 2, 6, major_radius=False), n["t"])
    s = (axial(h, 0, z, 1.5, B["l"]) + axial(h - B["head_h"], 0, z, B["head_d"] / 2, B["head_h"]) + axial(h, 0, z, w["d"] / 2, w["t"])
         + axial(c, 0, z, w["d"] / 2, w["t"]) + nut)
    return bb.frame(j, b) * s


def tile_rows(t: str) -> list[dict]:
    body, rows = load(f"base_tile_v2_{t}"), []

    def check(name, solid, want=False, against=None):
        v = vol(solid, body if against is None else against)
        rows.append({"tile": t, "check": name, "overlap_mm3": round(v, 4), "ok": v > EPS if want else v <= EPS})

    def full(name, part):
        v = vol(part, body)
        rows.append({"tile": t, "check": name, "overlap_mm3": round(v, 3), "ok": v >= .999 * part.volume})

    rows.append({"tile": t, "check": "one valid solid, inside a 250 x 210 bed", "overlap_mm3": 0.0, "ok": bool(
        body.is_valid and len(body.solids()) == 1 and body.bounding_box().size.X <= g.BED[0] - 5 and body.bounding_box().size.Y <= g.BED[1] - 5)})
    for name, s in things():
        check(f"{name}: clear", s)
    stand = load("fan_stand_v2")
    if t in "BD":
        for y in (g.FAN_FACE_MAX, g.FAN_FACE_MIN):
            a, f = stand_at(y, stand)
            check(f"fan's stand, front at Y {y:.0f}: clear", a)
            check(f"fan itself, front at Y {y:.0f}: clear", f)
    if t == "A":
        ad3 = things()[1][1]
        check("AD3 0.05 mm low MUST touch its rails", Pos(0, 0, -.06) * ad3, True)
        check("AD3 0.9 mm off in Y: clear", Pos(0, .9, 0) * ad3)
        check("AD3 1.2 mm off in Y MUST hit a wall", Pos(0, 1.2, 0) * ad3, True)
        check("AD3 1.5 mm past its travel MUST hit the post", Pos(-1.5 - g.PUSH_GAP_MIN, 0, 0) * things()[0][1], True)
        d, dep = g.INSERT["m3_insert"]
        xb = g.POST_FRONT_X - g.POST_T
        check("push screw's insert open", axial(xb + .05, g.AD3_Y, g.PUSH_Z, d / 2 - .05, dep - .1))
        check("push screw's axis open through the post", axial(xb - 1, g.AD3_Y, g.PUSH_Z, g.INSERT_CLEAR["m3_insert"] / 2 - .05, g.POST_T + 2))
        full("push insert: 3 mm wall round it", axial(xb + .05, g.AD3_Y, g.PUSH_Z, d / 2 + g.INSERT_WALL, dep) - axial(xb, g.AD3_Y, g.PUSH_Z, d / 2 + .05, dep + 1))
        full("AD3's rails at their height", sum((box(*r, .1, g.AD3_LIFT - .01) for r in g.RAILS[1:]), box(*g.RAILS[0], .1, g.AD3_LIFT - .01)))
    if t == "B":
        check("holder 0.05 mm low MUST touch the plate", Pos(0, 0, -.06) * things()[-2][1], True)
    for h in bb.tile_holes(t):
        if h.kind == "m3_insert":
            d, dep = g.INSERT[h.kind]
            check(f"{h.name}: insert hole open", Pos(h.x, h.y, -.05) * Cylinder(d / 2 - .05, dep - .1, align=DOWN))
            check(f"{h.name}: clear through", Pos(h.x, h.y, .5) * Cylinder(g.INSERT_CLEAR[h.kind] / 2 - .05, T + 1, align=DOWN))
            full(f"{h.name}: 3 mm wall, full depth", Pos(h.x, h.y, 0) * Cylinder(d / 2 + g.INSERT_WALL, T - .05, align=DOWN) - Pos(h.x, h.y, .1) * Cylinder(d / 2 + .05, T + 1, align=DOWN))
            full(f"{h.name}: 14 x 14 mm flat, nothing engraved", Pos(h.x, h.y, 0) * Box(g.INSERT_FLAT, g.INSERT_FLAT, 1.2, align=DOWN) - Pos(h.x, h.y, .1) * Cylinder(d / 2 + .05, 5, align=DOWN))
        else:
            s, p = g.M2_SCREW, g.PROBE_PAD_H
            check(f"{h.name}: M2 hole open", Pos(h.x, h.y, 5) * Cylinder(s["clear_d"] / 2 - .05, T + 6, align=DOWN))
            check(f"{h.name}: counterbore open", Pos(h.x, h.y, -T - .5) * Cylinder(s["cbore_d"] / 2 - .05, s["cbore_h"] + .45, align=UP))
            full(f"{h.name}: pad and boss to {p} mm", Pos(h.x, h.y, -T + s["cbore_h"] + .02) * Cylinder(g.BOSS_D[h.kind] / 2 - .05, T - s["cbore_h"] + p - .05, align=UP)
                 - Pos(h.x, h.y, -T) * Cylinder(s["clear_d"] / 2 + .05, T + 9, align=UP))
            check(f"{h.name}: a standoff on the pad: clear", Pos(h.x, h.y, p + .01) * Cylinder(2.3, 15, align=UP) - Pos(h.x, h.y, 0) * Cylinder(1.2, 30, align=UP))
            check(f"{h.name}: a standoff 0.05 mm low MUST touch", Pos(h.x, h.y, p - .05) * Cylinder(2.3, 15, align=UP), True)
    # the joints: only this tile's end, 45 mm deep (the whole tile takes minutes)
    k, z = g.JOINT_KEY, g.JOINT_BOLT_Z
    for j in (j for j in g.JOINTS if t in (j.lo, j.hi)):
        q = (j.at - 45, -500, j.at + 45, 500) if j.axis == "x" else (-500, j.at - 45, 500, j.at + 45)
        end, tag = body & box(*q, -T - 5, 5), f"joint {j.lo}-{j.hi}"
        for y in j.keys:
            key = lambda e: bb.frame(j, y) * box(.2, -k["w"] / 2 - e, k["l"], k["w"] / 2 + e, z - k["h"] / 2, z + k["h"] / 2)  # noqa: E731
            if t == j.hi:
                check(f"{tag}, key at {y:.1f}: clear in its socket", key(0), against=end)
                check(f"{tag}, key at {y:.1f}, 0.25 mm wider, MUST hit", key(.25), True, against=end)
            else:
                full(f"{tag}, key at {y:.1f}: there", key(-.01))
        for y in j.bolts:
            check(f"{tag}, screw at {y:.1f}: tightened, clear", bolt(j, y, 0, .02), against=end)
            for dz in (-2, -4, -6, -8, -10):
                check(f"{tag}, screw at {y:.1f}: dropping in, {-dz} mm to go", bolt(j, y, dz, .3), against=end)
            check(f"{tag}, screw at {y:.1f}: gripped 0.3 mm short MUST hit", bolt(j, y, 0, -.15), True, against=end)
            if t == j.hi:
                check(f"{tag}, screw at {y:.1f}: its nut turned 20 degrees MUST hit", bolt(j, y, 0, .02, 20), True, against=end)
            else:
                K = g.JOINT_KEY_TOOL
                x0 = -g.JOINT_WALL + g.JOINT_WASHER["groove_d"] - g.JOINT_WASHER["t"] - g.JOINT_BOLT["head_h"] - K["short"] + 1.3
                r = K["af"] / 2 / math.cos(math.radians(30))
                for turn in (-35, 0, 35):
                    arm = Pos(x0, 0, z) * Rot(turn, 0, 0) * Rot(180, 0, 0) * Cylinder(r, K["long"], align=UP)
                    check(f"{tag}, screw at {y:.1f}: hex key at {turn:+d} degrees", bb.frame(j, y) * (arm + axial(x0, 0, z, r, K["short"] - 1.3)), against=end)
    # walls: sections through the skin's engraving, the ribs, the screws and the counterbores hold no material under 0.8 mm wide
    for zc in (-.5, -2.0, -4.0, -6.5, -9.5, -11.5):
        faces = [f for f in (body & (Pos(0, 0, zc) * Box(1500, 1500, .02))).faces() if f.normal_at().Z > .99]
        thin = max(engraving.blobs([f], px=0.08)[0] for f in faces)
        rows.append({"tile": t, "check": f"section at Z {zc}: no wall under 0.8 mm (largest corner sliver {thin:.2f} mm2)", "overlap_mm3": 0.0, "ok": thin <= engraving.BLOB_MM2})
    for q in g.WINDOWS[t]:
        near = [h.name for h in g.holes() if q[0] - 6 < h.x < q[2] + 6 and q[1] - 6 < h.y < q[3] + 6]
        rows.append({"tile": t, "check": f"window at X {q[0]:.0f}..{q[2]:.0f}: 6 mm from every hole", "overlap_mm3": 0.0, "ok": not near})
    return rows


def system_rows() -> list[dict]:
    """Checks between the parts, not against a tile."""
    rows = []

    def add(name, ok, v=0.0):
        rows.append({"tile": "-", "check": name, "overlap_mm3": round(v, 4), "ok": bool(ok)})
    stand, th = load("fan_stand_v2"), dict(things())
    add("fan's stand: one valid solid", stand.is_valid and len(stand.solids()) == 1)
    for y in (g.FAN_FACE_MAX, g.FAN_FACE_MIN):
        a, f = stand_at(y, stand)
        v = sum(vol(p, q) for p in (a, f) for q in th.values())
        add(f"fan and stand, front at Y {y:.0f}: clear of every part", v <= EPS, v)
        add(f"fan behind its stand at Y {y:.0f}: clear of it, on tile D", vol(a, f) <= EPS and y - g.STAND["t"] - g.FAN["t"] >= g.Y_BOT)
    # every distance in the range has a row of inserts under the slots
    ok = all(any(y + g.STAND_SLOT["y0"] - 1e-6 <= r <= y + g.STAND_SLOT["y1"] + 1e-6 for r in g.FAN_ROWS)
             for y in (g.FAN_FACE_MIN + i * (g.FAN_FACE_MAX - g.FAN_FACE_MIN) / 200 for i in range(201)))
    add("fan's slots reach a pair of inserts at every distance", ok)
    a, _ = stand_at(g.FAN_ROWS[0] - 10, stand)
    for s in (-1, 1):
        v = vol(Pos(g.FAN_X + s * g.STAND_SLOT["x"], g.FAN_ROWS[0], g.STAND["foot_t"] + .02) * Cylinder(3.5, 60, align=UP), a)
        add(f"fan's foot screw and its driver, side {s:+d}: clear", v <= EPS, v)
    add("fan at least 50 mm from the holder", g.Y_BORE - g.HOLDER_S - g.FAN_FACE_MAX >= 50 - 1e-6)
    axis = g.PROBE_PAD_H + g.PROBE_STANDOFF_H + g.PROBE_T + g.COIL_TOP
    add(f"coil's centre on the bore axis ({axis:.2f} against {g.mh.AXIS_HEIGHT:.2f} mm)", abs(axis - g.mh.AXIS_HEIGHT) < .005)
    v = vol(th["AFE and 4 mm of leads under it"], th["probe board and 6 mm of leads under it"])
    add("AFE and probe apart", v <= EPS, v)
    for c in g.cable_report():
        add(f"{c['afe']} to {c['probe']}: straight across ({c['across_mm']:+.2f} mm)", abs(c["across_mm"]) < .05)
    m = json.loads((HERE / "out" / "marks.json").read_text())
    add(f"engraving: {len(m['labels'])} labels and the outlines, every stroke and gap at least 0.8 mm", m["ok"])
    a, b = load("base_tile_v2_A"), load("base_tile_v2_B")
    c, d = load("base_tile_v2_C"), load("base_tile_v2_D")
    for n, p, q in (("A, B", a, b), ("C, A", c, a), ("C, B", c, b), ("D, B", d, b)):
        v = vol(p, q)
        add(f"tiles {n}: no overlap", v <= EPS, v)
    return rows


def run(what: str) -> list[dict]:
    return system_rows() if what == "-" else tile_rows(what)


def main() -> int:
    with ProcessPoolExecutor(max_workers=5) as pool:
        rows = [r for part in pool.map(run, ["B", "A", "C", "D", "-"]) for r in part]
    for r in rows:
        print(f"{'ok  ' if r['ok'] else 'FAIL'}  {r['tile']}  {r['check']:72s} {r['overlap_mm3']:10.3f}")
    bad = [r for r in rows if not r["ok"]]
    out = HERE.parent / "results" / "base_v2_fit.json"
    out.write_text(json.dumps({"checks": rows, "cables": g.cable_report()}, indent=1) + "\n")
    print(f"\n{len(rows) - len(bad)} of {len(rows)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
