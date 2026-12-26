"""Checks on the rev-4 holder's assembly jig (jig_rev4.py, build_jig_rev4.py).  Exits non-zero on any failure.

    python magnet_holder\\check_jig_rev4.py

* the loads: model_octet_assembly.py's push, draw-in and walk-out, which the jig is sized for;
* the guide: every pocket inside its channel by GUIDE_CLEAR (a channel 0.05 mm under the pocket
  must FAIL); a whole bar fits in a channel before it reaches the body; the guide clears the body
  (moved 0.12 mm sideways it must not) and sits on its end face; its skirt stays clear of every
  screw and clamp hole in the body's faces; MIN_WEB of PA12 between the channels, the notches,
  the M2 holes, the pin holes and the edges;
* the keeper pins: each crosses its own channel and no other (one 2 mm longer must FAIL); a bar
  flush with the end face is clear of its pin, and one walked out PIN_GAP + 0.3 mm must hit it;
* the push rod: in every channel it clears the guide and the body, stops (collar on the loading
  face) with its tip flush with the end face, and so touches a bar that is flush;
* the cradle: the body's bottom face on its floor and the far plate's outer face on its wall
  (both must touch 0.02 mm further), clear of the body, the far plate and the guide; an insert
  under each far-plate foot;
* the loading-face arrows: inside the tower, MIN_WEB from every channel and notch.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from build123d import Box, Pos, Rectangle, RectangleRounded, Rot, extrude

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry_rev4 as g  # noqa: E402
from magnet_holder import jig_rev4 as j  # noqa: E402
from magnet_holder.build_holder_rev4 import arrow, build_body, build_plate  # noqa: E402
from magnet_holder.build_jig_rev4 import (build_cradle, build_guide, build_rod, channel_profile, notches,  # noqa: E402
                                          pin_groove, pin_hole)
from build123d import Cylinder, Polygon  # noqa: E402

TOL = 1e-3          # mm^3 (mm^2 for faces)
RESULTS = HERE.parent / "results"


def overlap(a, b) -> float:
    try:
        return (a & b).volume
    except Exception:
        return 0.0


def area(s) -> float:
    try:
        return sum(f.area for f in s.faces())
    except Exception:
        return 0.0


def main() -> int:
    fails = []
    n = 0

    def record(name: str, ok: bool, detail: str = "") -> None:
        nonlocal n
        n += 1
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail else ""), flush=True)
        if not ok:
            fails.append(name)

    # --- the loads the jig is sized for
    asm = json.loads((RESULTS / "magnet_octet_assembly.json").read_text(encoding="utf-8"))
    push = max(st["push_N"]["0.5"] for st in asm["stages"])
    draw = max(st["drawn_in_max_N"] for st in asm["stages"])
    walk = max((w["Fz_out_max_N"], st["bar"], nm, w["mu_needed"]) for st in asm["stages"] for nm, w in st["walk_out"].items())
    record("push at mu 0.5 within a hand's push (<= 20 N)", push <= 20.0, f"{push:.1f} N")
    record("draw-in small enough that the bar never runs ahead of the rod (<= 1 N)", draw <= 1.0, f"{draw:.2f} N")
    need = max(w["mu_needed"] for st in asm["stages"] for w in st["walk_out"].values())
    record("seated bars pushed toward the open end: keeper pins needed", walk[0] > 0.0 and need > 0.5,
           f"up to {walk[0]:.2f} N; friction coefficient needed up to {need:.2f}")
    record("a whole bar fits in a channel before it reaches the body", j.GUIDE_L >= g.BAR_L + 2.0,
           f"{j.GUIDE_L:.1f} mm for {g.BAR_L:.1f}")

    body, far = build_body(), build_plate(True)
    guide, cradle = build_guide(engraved=False), build_cradle()

    # --- channels
    for k in range(8):
        pk = Polygon(*g.pocket(k), align=None)
        out = area(pk - channel_profile(k, j.GUIDE_CLEAR - 0.002))
        record(f"pocket {g.NAMES[k]} inside its channel by {j.GUIDE_CLEAR:.2f} mm", out < TOL, f"{out:.4f} mm2 outside")
    out = area(Polygon(*g.pocket(1), align=None) - channel_profile(1, -0.05))
    record("a channel 0.05 mm under its pocket MUST leave pocket outside", out > TOL, f"{out:.4f} mm2")

    # --- guide on the body
    record("guide clears the body", overlap(guide, body) < TOL, f"{overlap(guide, body):.4f} mm3")
    v = overlap(guide, Pos(j.SKIRT_CLEAR + 0.02, 0, 0) * body)
    record(f"body {j.SKIRT_CLEAR + 0.02:.2f} mm sideways MUST touch the skirt", v > TOL, f"{v:.4f} mm3")
    v = overlap(guide, Pos(0, 0, 0.02) * body)
    record("guide's face plate on the end face (0.02 mm closer MUST touch)", v > TOL, f"{v:.4f} mm3")
    z_skirt = g.Z1 - j.SKIRT_L
    worst = max(abs(s.z) + g.MAJOR_D[s.tap_d] / 2 for s in g.screws())
    record("skirt clear of every screw and clamp hole in the body's faces", worst + 0.5 <= z_skirt,
           f"holes reach |z| {worst:.2f}, skirt from {z_skirt:.2f}")
    record("a skirt 4 mm longer MUST cover a hole", worst + 0.5 > z_skirt - 4.0)

    # --- webs in the guide (sections: the tower, and the face plate with its pin and M2 holes)
    tower = RectangleRounded(2 * g.S, 2 * g.S, g.BODY_FILLET) - notches()
    outside = Rectangle(200, 200) - tower
    ch = [channel_profile(k) for k in range(8)]
    worst = (math.inf, "")
    for k in range(8):
        d = ch[k].distance_to(outside)
        worst = min(worst, (d, f"{g.NAMES[k]} to the tower's edge or a notch"))
        for m in range(k + 1, 8):
            worst = min(worst, (ch[k].distance_to(ch[m]), f"{g.NAMES[k]} to {g.NAMES[m]}"))
    record(f"channels keep {j.MIN_WEB:.1f} mm of PA12 from each other, the notches and the edge", worst[0] >= j.MIN_WEB,
           f"{worst[0]:.2f} mm ({worst[1]})")
    a, _ = g.PLATE_SCREW
    m2 = [Pos(sx * a, sy * a, g.Z1 - 0.5) * Cylinder(j.M2_CLEAR_D / 2, j.FACE_T + 1.0) for sx in (1, -1) for sy in (1, -1)]
    prisms = [Pos(0, 0, g.Z1 - 0.5) * extrude(c, j.GUIDE_L + 1.0) for c in ch]
    worst = (math.inf, "")
    for p in j.pins():
        h = pin_hole(p) + pin_groove(p)
        v = overlap(h, prisms[p.k])
        record(f"pin {p.name} crosses its channel", v > 1.0, f"{v:.2f} mm3 in it")
        for m in range(8):
            if m != p.k:
                worst = min(worst, (h.distance_to(prisms[m]), f"pin {p.name} to channel {g.NAMES[m]}"))
        for i, s in enumerate(m2):
            worst = min(worst, (h.distance_to(s), f"pin {p.name} to an M2 hole"))
    record(f"pin holes keep {j.MIN_WEB:.1f} mm from other channels and the M2 holes", worst[0] >= j.MIN_WEB,
           f"{worst[0]:.2f} mm ({worst[1]})")
    p1 = j.pins()[1]
    v = min(pin_hole(p1, extra=2.0).distance_to(prisms[m]) for m in range(8) if m != 1)
    record(f"pin {p1.name} 2 mm longer MUST break into another channel", v <= 0.0, f"{v:.2f} mm")
    lo, hi = j.PIN_Z - j.PIN_HOLE_D / 2, j.PIN_Z + j.PIN_HOLE_D / 2
    record(f"pin holes keep {j.MIN_WEB:.1f} mm of the face plate above them", g.Z1 + j.FACE_T - hi >= j.MIN_WEB,
           f"{g.Z1 + j.FACE_T - hi:.2f} mm")
    skin = [Pos((p.x0 + p.x1) / 2, (p.y0 + p.y1) / 2, (g.Z1 + lo) / 2)
            * Box(abs(p.x0 - p.x1) or 2.0, abs(p.y0 - p.y1) or 2.0, lo - g.Z1) for p in j.pins()]
    v = max(overlap(s, guide) for s in skin)
    record("no skin left between a pin hole and the end face", v < TOL, f"{v:.4f} mm3")
    v = min(overlap(Pos(0, 0, j.PIN_HOLE_D + j.PIN_GAP) * s, guide) for s in skin)
    record("the same boxes above the holes MUST find plastic", v > TOL, f"{v:.4f} mm3")

    # --- pins against the bars
    top = (j.PIN_HOLE_D - j.PIN_D) / 2                     # a pin pushed to the top of its hole
    for p in j.pins():
        b = g.bar(p.k)
        pin = pin_hole(p, d=j.PIN_D)
        bar_flush = Pos(b.cx, b.cy, g.Z1 - g.BAR_L / 2) * Box(b.w, b.w, g.BAR_L)
        ok0 = overlap(bar_flush, pin) < TOL
        out = j.PIN_GAP + top + 0.3
        ok1 = overlap(Pos(0, 0, out) * bar_flush, Pos(0, 0, top) * pin) > TOL
        record(f"pin {p.name}: a flush bar clears it, {out:.2f} mm out MUST hit it", ok0 and ok1)

    # --- the push rod
    rod = build_rod()
    for k in range(8):
        b = g.bar(k)
        r = Pos(b.cx, b.cy, g.Z1 - j.ROD_REACH) * rod
        vg, vb = overlap(r, guide), overlap(r, body)
        vc = overlap(Pos(b.cx, b.cy, g.Z1 - j.ROD_REACH - 0.02) * rod, guide)
        bar_flush = Pos(b.cx, b.cy, g.Z1 - g.BAR_L / 2) * Box(b.w, b.w, g.BAR_L)
        vt = overlap(Pos(b.cx, b.cy, g.Z1 - j.ROD_REACH - 0.02) * rod, bar_flush)
        record(f"rod in {g.NAMES[k]}: clear of guide and body; collar stops it (MUST touch 0.02 further), "
               "tip on a flush bar", vg < TOL and vb < TOL and vc > TOL and vt > TOL,
               f"{vg:.4f}/{vb:.4f}/{vc:.4f}/{vt:.4f} mm3")
    record("rod tip flush with the end face when the collar stops", abs(j.ROD_L - j.GUIDE_L - j.ROD_REACH) < 1e-9
           and j.ROD_REACH <= 0.0)

    # --- the cradle
    record("cradle clears the body, the far plate and the guide",
           max(overlap(cradle, body), overlap(cradle, far), overlap(cradle, guide)) < TOL)
    v = overlap(cradle, Pos(0, -0.02, 0) * body)
    record("body's bottom face on the floor (0.02 mm lower MUST touch)", v > TOL, f"{v:.4f} mm3")
    v = overlap(cradle, Pos(0, 0, -0.02) * far)
    record("far plate's outer face on the wall (0.02 mm further MUST touch)", v > TOL, f"{v:.4f} mm3")
    v = overlap(cradle, Pos(0, -0.02, 0) * far)
    record("only the body sits on the floor (far plate 0.02 lower clear)", v < TOL, f"{v:.4f} mm3")
    feet = sorted((x, z) for x, z in g.foot_holes() if z < 0)
    record("an insert under each far-plate foot", sorted(j.inserts()) == feet and len(feet) == 2, f"{feet}")
    w0, w1 = j.wall_z()
    d = min(abs(z - w1) - j.INSERT_D / 2 for x, z in j.inserts())
    e = min(j.FLOOR_HALF_X - abs(x) - j.INSERT_D / 2 for x, z in j.inserts())
    record(f"inserts keep {j.MIN_WEB:.1f} mm from the wall and the floor's edge", min(d, e) >= j.MIN_WEB,
           f"{d:.2f} / {e:.2f} mm")

    # --- loading-face arrows
    inner = RectangleRounded(2 * g.S, 2 * g.S, g.BODY_FILLET) - notches()
    worst = (math.inf, "")
    for k in range(8):
        cx, cy, mx, my = j.arrow_at(k)
        sk = arrow(cx, cy, mx, my, j.ARROW_L, shaft=j.ARROW_SHAFT, head_w=j.ARROW_HEAD_W, head_l=j.ARROW_HEAD_L)
        b = g.bar(k)
        record(f"arrow {g.NAMES[k]} along the bar's magnetisation", (mx, my) == (b.mx, b.my))
        worst = min(worst, (sk.distance_to(Rectangle(200, 200) - inner), f"{g.NAMES[k]} to the edge or a notch"))
        for m in range(8):
            worst = min(worst, (sk.distance_to(ch[m]) - j.LEAD_IN, f"{g.NAMES[k]} to channel {g.NAMES[m]}'s lead-in"))
    record(f"arrows keep {j.MIN_WEB:.1f} mm from the channels' lead-ins, the notches and the edge", worst[0] >= j.MIN_WEB,
           f"{worst[0]:.2f} mm ({worst[1]})")

    print(f"\n{n - len(fails)} of {n} checks pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
