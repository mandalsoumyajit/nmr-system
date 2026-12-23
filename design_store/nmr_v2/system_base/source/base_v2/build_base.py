"""The v2 system base: four bolted tiles and the fan's stand (build123d).

    python base_v2\\build_base.py      # writes base_v2/out/base_tile_v2_{A,B,C,D}.step/.stl and fan_stand_v2.*

v1's construction (base/build_base.py): a 3 mm skin on 3 mm ribs, open underneath, JLC3DP brass inserts in
bosses, 1 mm engraving, and butt joints whose screws drop in from the underside with their washers and nuts on.
"""

from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from build123d import (Align, Box, Circle, Cylinder, Face, Plane, Pos, Polygon, Rectangle, Rot, Sketch, export_step, export_stl,
                       extrude)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base.build_base import ENGRAVE, _opened, box, groove, rect, rect_grooves, slot, window  # noqa: E402
from base_v2 import geometry as g  # noqa: E402
from tools import engraving  # noqa: E402

OUT = HERE / "out"
T = g.PLATE_T
DOWN = (Align.CENTER, Align.CENTER, Align.MAX)
UP = (Align.CENTER, Align.CENTER, Align.MIN)


def on_joint(x: float, y: float) -> bool:
    """A tile's corner that meets another tile stays square."""
    near = [t for t, rs in g.TILES.items() if any(a - 0.2 <= x <= c + 0.2 and b - 0.2 <= y <= d + 0.2 for a, b, c, d in rs)]
    return len(near) > 1


def outline(t: str) -> Face:
    sk = rect(*g.TILES[t][0])
    for r in g.TILES[t][1:]:
        sk += rect(*r)
    f = sk.faces()[0]
    return f.fillet_2d(g.CORNER_R, [v for v in f.vertices() if not on_joint(v.X, v.Y)])


def cradle() -> list[tuple[float, float, float, float]]:
    half = g.AD3_W / 2 + g.AD3_CLEAR_Y
    out = []
    for s in (1, -1):
        y0, y1 = sorted((g.AD3_Y + s * half, g.AD3_Y + s * (half + g.WALL_T)))
        out.append((g.WALLS_X[0], y0, g.WALLS_X[1], y1))
    return out + [(g.POST_FRONT_X - g.POST_T, g.AD3_Y - g.POST_W / 2, g.POST_FRONT_X, g.AD3_Y + g.POST_W / 2)]


def tile_holes(t: str):
    return [h for h in g.holes() if g.tile_of(h.x, h.y) == t]


def frame(j: g.Joint, b: float):
    """Local x along the screw from the joint's plane, y along the joint -> base."""
    return Pos(j.at, b, 0) if j.axis == "x" else Pos(b, j.at, 0) * Rot(0, 0, 90)


def pockets(t: str) -> Sketch:
    big, w = 1000.0, g.RIB / 2
    region = Sketch([Face(outline(t).outer_wire().offset_2d(-g.RIB))])
    solid = [rect(x - w, -big, x + w, big) for x in g.RIBS_X[t]] + [rect(-big, y - w, big, y + w) for y in g.RIBS_Y[t]]
    for j in g.JOINTS:
        if t in (j.lo, j.hi):
            a, c = j.at - g.JOINT_WALL, j.at + g.JOINT_WALL
            solid.append(rect(a, -big, c, big) if j.axis == "x" else rect(-big, a, big, c))
    solid += [window(*q, grow=g.RIB) for q in g.WINDOWS[t]]
    solid += [Pos(h.x, h.y) * Circle(g.BOSS_D[h.kind] / 2) for h in tile_holes(t)]
    if t == "A":
        solid += [rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1) for x0, y0, x1, y1 in cradle()]
    for s in solid:
        region -= s
    return Sketch([f for r in region.faces() for f in _opened(r, g.POCKET_R)])


def probe_segments():
    for b in g.v1._blocks(g.PROBE_PCB.read_text(encoding="utf-8"), "gr_"):
        if '"Edge.Cuts"' in b:
            s, e = (re.search(rf"\({k}\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b) for k in ("start", "end"))
            if s and e:
                yield tuple(g.probe_xy(float(m[1]) - g.v1.KICAD_ORIGIN, float(m[2]) - g.v1.KICAD_ORIGIN) for m in (s, e))


def labels() -> dict:
    up = Rot(0, 0, 90)
    tx = engraving.text_sketch
    return {"AD3": Pos(g.AD3_FRONT_NOM - 9.5, g.AD3_Y) * up * tx("AD3"), "PUSH": Pos(g.POST_FRONT_X + 11, g.AD3_Y) * up * tx("PUSH"),
            "ADAPTER": Pos(g.AD3_FRONT_NOM + 30, g.ADAPTER_Y + 22) * tx("ADAPTER"), "AFE v2": Pos(97, -7.5) * tx("AFE v2"),
            "PROBE": Pos(216, -78) * tx("PROBE"), "MAGNET": Pos(g.X_C, g.Y_BORE) * tx("MAGNET"),
            "FAN": Pos(g.FAN_X, g.Y_BOT + 14) * tx("FAN")}


def marks(check: bool = True) -> tuple[Sketch, dict]:
    """The engraving, all tiles' as one sketch, and its checks (each at least JLC3DP's 0.8 mm)."""
    xf = g.AD3_FRONT_NOM
    lines = rect_grooves(xf - g.AD3_L, g.AD3_Y - g.AD3_W / 2, xf, g.AD3_Y + g.AD3_W / 2)
    lines += rect_grooves(xf, g.ADAPTER_Y - g.ADAPTER / 2, xf + g.ADAPTER - 1, g.ADAPTER_Y + g.ADAPTER / 2, sides="tb")
    lines += rect_grooves(0.0, -g.AFE_H, g.AFE_W, 0.0) + [groove(a, b) for a, b in probe_segments() if max(a[0], b[0]) < g.HOLDER_X[0] - 0.2]
    lines += rect_grooves(g.HOLDER_X[0], g.Y_BORE - g.HOLDER_S, g.HOLDER_X[1], g.Y_BORE + g.HOLDER_S)
    grooves = Sketch([])
    for ln in lines:
        grooves += ln
    texts, sk = labels(), grooves
    for x in texts.values():
        sk += x
    for h in g.holes():         # JLC's flat round an insert, and the probe's raised pads, carry no engraving
        sk -= Pos(h.x, h.y) * (Rectangle(g.INSERT_FLAT + 1, g.INSERT_FLAT + 1) if h.kind == "m3_insert" else Circle(g.BOSS_D[h.kind] / 2 + 1))
    sk = engraving.closed(sk)
    if not check:
        return sk, {}
    rep = {n: {**engraving.report(x.faces()), "to_grooves_mm": x.distance_to(grooves)} for n, x in texts.items()}
    bad = Pos(0, 0) * Rectangle(2000, 2000)
    for t in g.TILES:
        bad -= Sketch([outline(t)])
    for q in (q for w in g.WINDOWS.values() for q in w):
        bad += window(*q)
    # (outlines cross the joints: only the labels must stay off the tiles' edges there)
    lab = Sketch([])
    for x in texts.values():
        lab += x
    return sk, {"labels": rep, "labels_to_edges_mm": lab.distance_to(bad),
                "between_marks_mm": engraving.face_gap(sk.faces()), "gap_blob_mm2": max(engraving.blobs([f], px=0.04)[1] for f in sk.faces())}


def joint_parts(j: g.Joint):
    """(keys to add to lo, cheeks to add to hi, sockets to cut from hi, slots to cut from both), as v1's joint."""
    k, w, n, z = g.JOINT_KEY, g.JOINT_WASHER, g.JOINT_NUT, g.JOINT_BOLT_Z
    e, W, c = g.JOINT_GAP / 2, g.JOINT_WALL, k["clear"]
    keys = [frame(j, b) * box(-e - 0.5, -k["w"] / 2, e + k["l"], k["w"] / 2, z - k["h"] / 2, z + k["h"] / 2) for b in j.keys]
    socks = [frame(j, b) * box(e - 0.5, -k["w"] / 2 - c, e + k["l"] + c, k["w"] / 2 + c, z - k["h"] / 2 - c, z + k["h"] / 2 + c) for b in j.keys]
    cheeks, slots = [], []
    for b in j.bolts:
        for s in (1, -1):
            y0, y1 = sorted((s * n["gap"] / 2, s * (n["gap"] / 2 + n["cheek_t"])))
            cheeks.append(frame(j, b) * box(W - 0.5, y0, W + n["cheek_l"], y1, -T, -g.SKIN + 0.5))
        slots += [frame(j, b) * slot(*q) for q in ((-W - 1, W + 1, 0.0, g.JOINT_BOLT["clear_d"]), (-W - 0.01, -W + w["groove_d"], 0.0, w["groove_w"]),
                                                  (W - w["groove_d"], W + 0.01, 0.0, w["groove_w"]))]
    return keys, cheeks, socks, slots


def tile(t: str, sk: Sketch):
    plan = outline(t)
    body = Pos(0, 0, -T) * extrude(plan, T)
    if t == "A":
        walls = cradle()
        for i, (x0, y0, x1, y1) in enumerate(walls):
            body += box(x0, y0, x1, y1, -0.5, g.POST_H if i == 2 else g.WALL_H)
        half = g.AD3_W / 2 + g.AD3_CLEAR_Y

        def outer(e) -> bool:
            c = e.center()
            return (abs(c.Z) < 1e-6 and any(x0 - .01 <= c.X <= x1 + .01 and y0 - .01 <= c.Y <= y1 + .01 for x0, y0, x1, y1 in walls)
                    and abs(abs(c.Y - g.AD3_Y) - half) > .01 and abs(c.X - g.POST_FRONT_X) > .01)
        body = body.fillet(2.0, [e for e in body.edges() if outer(e)])
        for r in g.RAILS:
            body += box(*r, -0.5, g.AD3_LIFT)
    hs = tile_holes(t)
    for h in hs:
        if h.kind == "m2_screw":
            body += Pos(h.x, h.y, -0.5) * Cylinder(g.BOSS_D[h.kind] / 2, g.PROBE_PAD_H + 0.5, align=UP)
    body -= Pos(0, 0, -T - 1) * extrude(pockets(t), T + 1 - g.SKIN)
    for q in g.WINDOWS[t]:
        body -= Pos(0, 0, -T - 1) * extrude(window(*q), T + 2)
    for h in hs:
        if h.kind == "m3_insert":
            d, depth = g.INSERT[h.kind]
            body -= Pos(h.x, h.y, .01) * Cylinder(d / 2, depth + .01, align=DOWN)
            body -= Pos(h.x, h.y, -T - 1) * Cylinder(g.INSERT_CLEAR[h.kind] / 2, T + 1, align=UP)
        else:
            s = g.M2_SCREW
            body -= Pos(h.x, h.y, -T - 1) * Cylinder(s["clear_d"] / 2, T + 10, align=UP)
            body -= Pos(h.x, h.y, -T - 1) * Cylinder(s["cbore_d"] / 2, s["cbore_h"] + 1, align=UP)
    if t == "A":
        d, depth = g.INSERT["m3_insert"]
        xb = g.POST_FRONT_X - g.POST_T
        body -= Pos(xb - .01, g.AD3_Y, g.PUSH_Z) * Rot(0, 90, 0) * Cylinder(d / 2, depth + .01, align=UP)
        body -= Pos(xb - 1, g.AD3_Y, g.PUSH_Z) * Rot(0, 90, 0) * Cylinder(g.INSERT_CLEAR["m3_insert"] / 2, g.POST_T + 2, align=UP)
    mine = sk & Sketch([plan])
    if mine.faces():
        body -= Pos(0, 0, -ENGRAVE) * extrude(mine, ENGRAVE + .01)
    for j in g.JOINTS:
        keys, cheeks, socks, slots = joint_parts(j)
        if t == j.lo:
            for p in keys:
                body += p
        if t == j.hi:
            for p in cheeks:
                body += p
            for p in socks:
                body -= p
        if t in (j.lo, j.hi):
            for p in slots:
                body -= p & box(*half_plane(j, t), -T - 2, 5)
    return body


def half_plane(j: g.Joint, t: str) -> tuple[float, float, float, float]:
    """The side of a joint its tile is on (a slot must not cut the third tile's wall beyond)."""
    big = 1000.0
    lo = t == j.lo
    if j.axis == "x":
        return (-big, -big, j.at, big) if lo else (j.at, -big, big, big)
    return (-big, -big, big, j.at) if lo else (-big, j.at, big, big)


def fan_stand():
    """Upright (the fan bolts to its back) on a slotted foot toward the magnet; front face at y = 0, on z = 0."""
    s, f, q = g.STAND, g.FAN, g.STAND_SLOT
    w = s["w"] / 2
    b = box(-w, -s["t"], w, 0, 0, s["h"]) + box(-w, -s["t"], w, s["foot_l"], 0, s["foot_t"])
    for x0 in (-w, w - s["gusset_t"]):
        tri = Polygon((-0.5, s["foot_t"] - 0.5), (s["gusset"], s["foot_t"] - 0.5), (-0.5, s["foot_t"] + s["gusset"]), align=None)
        b += Pos(x0, 0, 0) * (Plane.YZ * extrude(tri, s["gusset_t"]))
    b -= Pos(0, 5, s["zc"]) * Rot(90, 0, 0) * Cylinder(f["bore_d"] / 2, 20, align=UP)
    for x in (-1, 1):
        for z in (-1, 1):
            b -= Pos(x * f["pitch"] / 2, 5, s["zc"] + z * f["pitch"] / 2) * Rot(90, 0, 0) * Cylinder(f["hole_d"] / 2, 20, align=UP)
        r = q["w"] / 2
        b -= box(x * q["x"] - r, q["y0"], x * q["x"] + r, q["y1"], -1, 10)
        for y in (q["y0"], q["y1"]):
            b -= Pos(x * q["x"], y, -1) * Cylinder(r, 11, align=UP)
    return b


def make(name: str) -> tuple[str, str, dict | None]:
    """One part, built and exported (or the engraving's checks): run side by side, one process each."""
    if name == "marks":
        return name, "", marks()[1]
    b = fan_stand() if name == "fan_stand_v2" else tile(name[-1], marks(check=False)[0])
    s = b.bounding_box().size
    export_step(b, str(OUT / f"{name}.step"))
    export_stl(b, str(OUT / f"{name}.stl"), tolerance=0.02, angular_tolerance=0.1)
    ok = b.is_valid and len(b.solids()) == 1
    return name, f"{'ok' if ok else 'FAIL'}  {b.volume / 1000:.1f} cm3, {s.X:.1f} x {s.Y:.1f} x {s.Z:.1f} mm", None


PARTS = [f"base_tile_v2_{t}" for t in g.TILES] + ["fan_stand_v2"]


def main() -> int:
    OUT.mkdir(exist_ok=True)
    good = True
    with ProcessPoolExecutor(max_workers=4) as pool:
        for name, line, rep in pool.map(make, ["marks"] + PARTS):
            if rep:
                rep["ok"] = (all(r["ok"] and r["to_grooves_mm"] >= .8 for r in rep["labels"].values())
                             and min(rep["labels_to_edges_mm"], rep["between_marks_mm"]) >= .8 and rep["gap_blob_mm2"] <= .08)
                (OUT / "marks.json").write_text(json.dumps(rep, indent=1) + "\n")
                line = f"{'ok' if rep['ok'] else 'FAIL'}  " + str({k: v if isinstance(v, bool) else round(v, 3) for k, v in rep.items() if k != "labels"})
            print(f"{name}: {line}", flush=True)
            good &= line.startswith("ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
