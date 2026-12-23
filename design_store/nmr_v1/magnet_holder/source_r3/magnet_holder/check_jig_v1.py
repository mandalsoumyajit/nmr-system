"""Checks on the v1 holder's insertion guide and push rod.  Exits non-zero on any failure.

    python magnet_holder/check_jig_v1.py

Each check that could pass by accident has a twin that must fail.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from build123d import Box, Circle, Cylinder, Polygon, Pos, Rectangle, Rot, extrude

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g  # noqa: E402
from magnet_holder import jig_v1 as j  # noqa: E402
from magnet_holder.build_holder import LEAD_IN, build, marks, pocket_outline  # noqa: E402
from magnet_holder.build_jig_v1 import build_guide, build_rod, screw_xy  # noqa: E402
from tools import engraving  # noqa: E402

TOL = 1e-3


def vol(a, b) -> float:
    r = a & b
    return 0.0 if r is None else sum(s.volume for s in r.solids())


def area(s) -> float:
    return 0.0 if s is None else sum(f.area for f in s.faces())


def bar_at(x: float, y: float, z_low: float, w: float = g.BAR_W):
    return Pos(x, y, z_low + g.BAR_L / 2) * Box(w, w, g.BAR_L)


def mouth_miss(b: g.Bar, w: float, shift: float) -> float:
    """Area (mm2) of the bar's end that lands outside its pocket's mouth, worst case over the bar pushed
    into each corner of its channel and the guide off by ``shift`` in x and y each way."""
    x, y = j.channel(b)
    p = (j.CHANNEL_W - w) / 2
    mouth = Polygon(*pocket_outline(b, grow=LEAD_IN), align=None)
    return max(area(Pos(x + a * (p + shift), y + c * (p + shift)) * Rectangle(w, w) - mouth) for a in (-1, 1) for c in (-1, 1))


def main() -> int:
    fails, n = [], 0

    def record(name: str, ok: bool, detail: str = "") -> None:
        nonlocal n
        n += 1
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail else ""), flush=True)
        if not ok:
            fails.append(name)

    holder, guide, plain, rod = build(engraved=False), build_guide(), build_guide(engraved=False), build_rod()
    z_load = g.Z_OPEN + j.GUIDE_L
    record("guide and rod are one valid solid each", guide.is_valid and rod.is_valid and len(guide.solids()) == len(rod.solids()) == 1)

    # --- the loads
    st = json.loads((HERE.parent / "results" / "magnet_v1_assembly.json").read_text())["stages"]
    record("fill order is the modelled one", tuple(s["bar"] for s in st) == j.ORDER)
    push = max(s["push_N"]["0.5"] for s in st)
    record("push within a hand's (<= 20 N) at friction 0.5", push <= 20, f"{push:.1f} N")
    far = max(max(r["side_N"], abs(r["pull_in_N"])) for s in st for r in s["rows"] if r["dz_mm"] >= g.BAR_L / 2 + j.GUIDE_L)
    record("at the loading face a bar on its line feels under 0.5 N", far < 0.5, f"{far:.2f} N")
    record("a whole bar fits in the guide before it reaches the holder", j.GUIDE_L >= g.BAR_L + 5)

    # --- guide on holder
    record("guide clears the holder", vol(guide, holder) < TOL)
    record("guide sits on its face (0.02 mm lower MUST touch)", vol(Pos(0, 0, -0.02) * guide, holder) > TOL)
    for name, d in (("x", (1, 0)), ("y", (0, 1))):
        a, c = j.PLUG_CLEAR - 0.02, j.PLUG_CLEAR + 0.05
        record(f"plug locates it in {name}: free to {a:.2f} mm, stopped by {c:.2f}",
               vol(Pos(d[0] * a, d[1] * a) * guide, holder) < TOL < vol(Pos(d[0] * c, d[1] * c) * guide, holder))

    # --- bars
    for b in g.bars():
        x, y = j.channel(b)
        big = max(vol(bar_at(x, y, g.Z_OPEN + 1, g.BAR_W_RANGE[1]), guide), vol(bar_at(b.cx, b.cy, g.Z_FLOOR), guide))
        record(f"{b.name}: the widest bar slides in its channel; a seated bar clears the guide", big < TOL)
        miss = max(mouth_miss(b, w, j.PLUG_CLEAR + 0.1) for w in (g.BAR_W, g.BAR_W_RANGE[1]))
        record(f"{b.name}: lands in its pocket's mouth from anywhere in the channel, guide {j.PLUG_CLEAR + 0.1:.1f} mm off",
               miss < TOL, f"{miss:.4f} mm2 outside")
        record(f"{b.name}: guide 1 mm off MUST miss", mouth_miss(b, g.BAR_W, 1.0) > TOL)
        r = Pos(x, y, g.Z_OPEN - g.OPEN_LIP) * rod
        record(f"{b.name}: rod reaches the bar when it is home, clear of guide and holder",
               vol(r, guide) < TOL and vol(r, holder) < TOL and vol(Pos(0, 0, -0.05) * r, bar_at(b.cx, b.cy, g.Z_FLOOR)) > TOL)

    # --- screws
    bars = [bar_at(b.cx, b.cy, g.Z_FLOOR) for b in g.bars(w=g.BAR_W_RANGE[1])]
    pockets = [Pos(j.channel(b)[0], j.channel(b)[1], g.Z_OPEN + j.GUIDE_L / 2) * Box(j.CHANNEL_W, j.CHANNEL_W, j.GUIDE_L) for b in g.bars()]
    base_holes = [Pos(hx, -g.AXIS_HEIGHT, hz) * Rot(90, 0, 0) * Cylinder(g.FOOT_HOLE_D / 2, 40) for hx, hz in g.foot_holes()]
    for x, y, t in g.guide_screws():
        hole = Pos(x, y, g.Z_OPEN - t / 2) * Cylinder(g.SET_SCREW_TAP_D / 2 - 0.01, t + 0.5)
        ring = Pos(x, y, g.Z_OPEN - t / 2) * (Cylinder(g.SET_SCREW_TAP_D / 2 + 1.5, t - 1.2) - Cylinder(g.SET_SCREW_TAP_D / 2 + 0.02, t))
        key = Pos(x, y, g.Z_OPEN + j.PLATE_T + 60) * Cylinder(2.75, 119.9)
        steel = min((Pos(x, y, g.Z_OPEN + j.PLATE_T + 60) * Cylinder(1.45, 119.9)).distance_to(b) for b in bars)      # a 2.5 mm hex key
        web = min((Pos(x, y, g.Z_OPEN + j.GUIDE_L / 2) * Cylinder(j.HEAD_D / 2, j.GUIDE_L)).distance_to(p) for p in pockets)
        full = vol(ring, holder) / ring.volume
        to_base = min(hole.distance_to(b) for b in base_holes)
        record(f"screw ({x:+.1f}, {y:+.1f}): holder's hole open, 1.5 mm of nylon all round it, head and key clear",
               vol(hole, holder) < TOL and full > 0.999 and vol(key, guide) < TOL and min(web, to_base) >= j.MIN_WEB,
               f"{full:.4f} solid; {web:.2f} mm to a channel, {to_base:.2f} to a base screw")
        record(f"   its key stays >= 9.5 mm from every bar; thread >= {g.FOOT_T:.0f} mm", steel >= 9.5 and min(t, j.SCREW_L - j.PLATE_T) >= g.FOOT_T,
               f"{steel:.1f} mm")

    # --- letters
    for (ch, x, y) in j.letters():
        sk = Pos(x, y, 0) * engraving.text_sketch(ch)
        cut = Pos(x, y, z_load - j.ENGRAVE - 0.8) * extrude(engraving.text_sketch(ch), j.ENGRAVE + 0.79)
        solid_under = vol(cut, plain) / cut.volume
        edge = j.TAB_HALF - max(abs(v) for v in (sk.bounding_box().max.X, sk.bounding_box().min.X, sk.bounding_box().max.Y, sk.bounding_box().min.Y))
        gap = min(sk.distance_to(Pos(*j.channel(b)) * Rectangle(j.CHANNEL_W + 2 * j.LEAD_IN, j.CHANNEL_W + 2 * j.LEAD_IN)) for b in g.bars())
        gap = min(gap, min(((Pos(x - sx, y - sy) * engraving.text_sketch(ch)).distance_to(Pos(0, 0, 0) * Circle(j.HEAD_D / 2)))
                           for sx, sy in screw_xy()))
        record(f"letter {ch} at ({x:+.1f}, {y:+.1f}): on solid material, >= 0.8 mm round it", solid_under > 0.999 and min(edge, gap) >= 0.8,
               f"{min(edge, gap):.2f} mm")
    outer = {(b.name): b for b in g.bars()}
    heads = [Pos(hx, -g.HOLDER_S + 1.5 + 5, hz) * Rot(90, 0, 0) * Cylinder(3.0, 9.9) for hx, hz in g.foot_holes()]
    record("the base screws' heads (6 mm) still clear the holder", max(vol(h, holder) for h in heads) < TOL)
    record("letters agree with the holder's", len(marks()) == 6 and
           {(c, round(x), round(y)) for c, x, y in j.letters()} == {("N", 18, 0), ("S", -18, 0), ("N", -5, 18), ("S", 5, 18), ("N", -5, -18), ("S", 5, -18)}
           and outer["right"].mx > 0 > outer["top"].mx)

    print(f"\n{n - len(fails)} of {n} checks pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
