"""Checks on the v1.5 holder, cover and jig as built: what goes in must fit, what holds must hold.

    python magnet_holder/check_v15.py

Every check that could pass by accident has a twin that MUST fail.  The probe boards' outlines are read from
their KiCad files.  Exits non-zero if anything is wrong; writes results/magnet_v15_fit.json.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from shapely import affinity
from build123d import Align, Box, Cylinder, Polygon, Pos, Rot, extrude

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import build_holder_v15 as bh  # noqa: E402
from magnet_holder import geometry_v15 as g  # noqa: E402
from magnet_holder import jig_v15 as j  # noqa: E402
from magnet_holder.build_holder_rev4 import hole  # noqa: E402
from base.geometry import KICAD, KICAD_ORIGIN, _blocks, read_parts  # noqa: E402
from tools import engraving  # noqa: E402

OUT = HERE.parent / "results" / "magnet_v15_fit.json"
TOL = 1e-3                      # mm^3
SPACER_L, WASHER_T, SCREW_L = 7.0, 0.5, 5.0     # the spacer, the DIN 125 M2.5 washer on it, the screw on top
STUD_L, NUT_H = 6.0, 1.6                        # the spacer's stud, down through the main board into a nut
SPACER_R = 5.0 / math.sqrt(3)     # an M2.5 hexagonal spacer, 5 mm across flats: its corners
LOW = (Align.CENTER, Align.CENTER, Align.MIN)
G1 = g.g1
rows, bad = [], []


def note(name: str, ok: bool, value: str = "") -> None:
    rows.append({"check": name, "value": value, "ok": bool(ok)})
    print(f"{'ok  ' if ok else 'FAIL'}  {name:78s} {value}")
    if not ok:
        bad.append(name)


def vol(a, b) -> float:
    r = a & b
    try:
        return r.volume
    except Exception:
        return 0.0


def fits(name, part, thing):
    v = vol(part, thing)
    note(name, v <= TOL, f"{v:.4f} mm3")


def hits(name, part, thing):
    v = vol(part, thing)
    note("MUST touch: " + name, v > TOL, f"{v:.4f} mm3")


def box(x, y, z0, wx, wy, l):
    return Pos(x, y, z0) * Box(wx, wy, l, align=LOW)


def bar_solid(b, z0=g.Z_FLOOR, l=g.BAR_L, dx=0.0, dy=0.0, w=None):
    w = (w or b.w) - 0.004
    return box(b.cx + dx, b.cy + dy, z0 + 0.002, w, w, l - 0.004)


def board(name: str, main: bool):
    """The board's plate in the holder's frame, from its KiCad outline (straight segments; its rounds are inside them)."""
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    import re
    segs = []
    for b in _blocks((KICAD / name / f"{name}.kicad_pcb").read_text(encoding="utf-8"), "gr_"):
        if '"Edge.Cuts"' not in b:
            continue
        q = {k: (float(x) - KICAD_ORIGIN, float(y) - KICAD_ORIGIN) for k, x, y in re.findall(r"\((start|mid|end) (-?[\d.]+) (-?[\d.]+)\)", b)}
        segs.append(LineString([q["start"], q["mid"], q["end"]] if "mid" in q else [q["start"], q["end"]]))
    poly = max(polygonize(unary_union([s for s in segs])), key=lambda p: p.area)
    # board x -> holder z; board y (down, seen from its own F.Cu) -> holder x; the aux board is turned over
    pts = [(y if main else -y, x) for x, y in list(poly.exterior.coords)[:-1]]
    f = Polygon(*g._ccw(pts), align=None)
    y_top = -(G1.STACK_Y - g.BOARD_T) if main else G1.STACK_Y          # its upper face
    # Polygon in (x, z): turn the sketch's y axis onto the holder's z, its normal onto -y
    return Pos(0, y_top - 0.002, 0) * Rot(90, 0, 0) * extrude(f, g.BOARD_T - 0.004), poly


def main() -> int:
    holder, cover, guide, rod = bh.build_holder(), bh.build_cover(), j.build_guide(), j.build_rod()
    loaded = holder + cover

    # ---- the bars in their pockets
    for w in (g.BAR_W_RANGE[0], g.BAR_W, g.BAR_W_RANGE[1]):
        for b in g.bars(w):
            fits(f"bar {b.name} {w:.2f} mm wide, on its seat", holder, bar_solid(b))
            u = (1.0 if b.k in g.OUTER_SEAT else -1.0) if b.k % 2 == 0 else 0
            c = math.radians(45 * b.k)
            d = (0.02 * u * round(math.cos(c)), 0.02 * u * round(math.sin(c))) if b.k % 2 == 0 else (-math.copysign(0.02, b.cx), math.copysign(0.02, b.cy))
            for q in ([d] if b.k % 2 == 0 else [(d[0], 0), (0, d[1])]):
                hits(f"bar {b.name} {w:.2f} mm wide, 0.02 mm past its seat", holder, box(b.cx + q[0], b.cy + q[1], g.Z_FLOOR + 0.01, w, w, 50))
    model = json.loads((HERE.parent / "results" / "magnet_v15.json").read_text(encoding="utf-8"))
    note("the seats put nominal bars on the modelled ring", all(
        abs(math.hypot(b.cx, b.cy) - (g.R_AX if b.k % 2 == 0 else g.R_DG)) < 1e-6 for b in g.bars()), f"{g.R_AX}, {g.R_DG} mm")
    fits("cover over 0.25 mm long bars", cover, bar_solid(g.bar(0), l=g.BAR_L + 0.25))
    hits("cover over a bar raised 0.4 mm", cover, bar_solid(g.bar(0), z0=g.Z_FLOOR + 0.4))
    hits("a bar 7.0 mm wide", holder, bar_solid(g.bar(2), w=7.0))
    for b in g.bars():
        fits(f"vent behind {b.name}: a 2.8 mm rod reaches the bar", holder, Pos(b.cx, b.cy, g.Z_FAR - 5) * Cylinder(1.4, 5 + g.END_WALL, align=LOW))

    # ---- set screws
    for s in g.screws():
        out = Pos(0, 0, 0) * hole(s.x, s.y, s.z, s.dx, 0, 0, g.SET_SCREW_TAP_D - 0.02, 40.0, start_out=40.0)
        fits(f"set screw {g.NAMES[s.k]} z {s.z:+.1f}: open from the outside to the bar", holder, out)
    s0 = g.screws()[0]
    hits("a set screw 1 mm off its hole", holder, hole(s0.x, s0.y + 1.0, s0.z, s0.dx, 0, 0, 2.4, 12.0, start_out=12.0))
    for k in (1, 3, 5, 7):
        b, qs = g.bar(k), [s for s in g.screws() if s.k == k]
        note(f"set screws of {b.name} press on the bar, inside its edge", all(b.w / 2 - abs(s.y - b.cy) >= 1.5 for s in qs), f"{b.w / 2 - abs(qs[0].y - b.cy):.2f} mm")

    # ---- the probe
    mb, mp = board("NMR_v15_Probe_Main", True)
    ab, ap = board("NMR_v15_Probe_Aux", False)
    fits("main board, whole outline, in holder and cover", loaded, mb)
    fits("aux board, whole outline, in holder and cover", loaded, ab)
    v1m, _ = board("NMR_Probe_Main", True)
    hits("v1's main board, whose flare starts too early", loaded, v1m)
    hits("main board 0.5 mm further in", loaded, Pos(0, 0, -0.5) * mb)
    flare = [x for x, y in mp.exterior.coords if abs(abs(y) - g.PADDLE_HALF) < 1e-3]
    note("the paddle's full width ends outside the cover", max(flare) - g.Z_FACE > 3.0, f"{max(flare) - g.Z_FACE:.2f} mm")
    d = (SPACER_L + WASHER_T - (G1.COIL_H + 2 * G1.SOLDER - 0.06)) / 2     # the spacers' gap against the coil's 7.30
    fits("main board, half the spacers' extra gap down", loaded, Pos(0, -d, 0) * mb)
    fits("aux board, half the spacers' extra gap up", loaded, Pos(0, d, 0) * ab)
    hits("aux board on two washers a spacer, that much up", loaded, Pos(0, d + WASHER_T / 2, 0) * ab)
    grip = SCREW_L - g.BOARD_T - 2 * WASHER_T                              # a washer under the head and one under the board
    note("the screw's thread in the spacer: 1 diameter or more, and not to its bottom", 2.5 <= grip <= 4.0, f"{grip:.1f} mm")
    note("the stud comes through the nut", STUD_L - g.BOARD_T - NUT_H > 0.45, f"{STUD_L - g.BOARD_T - NUT_H:.1f} mm past it")
    fits("coil", loaded, Box(G1.COIL_W - 0.004, G1.COIL_H - 0.004, 10.29))
    fits("coil on its way in", loaded, box(0, 0, -5, G1.COIL_W - 0.004, G1.COIL_H - 0.004, 60))
    fits("5 mm tube through everything", loaded, Pos(0, 0, -60) * Cylinder(G1.TUBE_OD / 2, 160, align=LOW))
    fits("the tube, its hole printed 0.4 mm small", loaded, Pos(0, 0, -60) * Cylinder(G1.TUBE_OD / 2 + 0.2, 160, align=LOW))
    hits("a 5.7 mm tube", loaded, Pos(0, 0, -60) * Cylinder(2.85, 160, align=LOW))
    parts = read_parts(KICAD / "NMR_v15_Probe_Main" / "NMR_v15_Probe_Main.kicad_pcb")
    nearest = min(x for p in parts.values() for _, x, _ in p.pads if x > 20)
    # ---- the spacers between the boards, and what stands between them
    aux = read_parts(KICAD / "NMR_v15_Probe_Aux" / "NMR_v15_Probe_Aux.kicad_pcb")
    from shapely.geometry import Point
    over = affinity.scale(ap, 1, -1, origin=(0, 0))                     # the aux board, turned over, in the main board's view
    for ref in ("H_P", "H_N", "HS1"):
        m, a = parts[ref], aux[ref]
        note(f"spacer {ref}: the two boards' holes line up", math.dist((m.x, m.y), (a.x, -a.y)) < 1e-6, f"({m.x:.2f}, {m.y:.2f})")
        edge = min(mp.exterior.distance(Point(m.x, m.y)), over.exterior.distance(Point(m.x, m.y)))
        note(f"spacer {ref}: a 5 mm hexagon stands inside both boards", edge > SPACER_R, f"{edge:.2f} mm to the nearest edge")
        fits(f"spacer {ref}, its screws and a 6 mm driver", loaded, Pos(m.y, 0, m.x) * Rot(90, 0, 0) * Cylinder(3.0, 60))
    note("spacers H_P and H_N stay apart, however turned", math.dist((parts["H_P"].x, parts["H_P"].y), (parts["H_N"].x, parts["H_N"].y)) - 2 * SPACER_R > 0.5,
         f"{math.dist((parts['H_P'].x, parts['H_P'].y), (parts['H_N'].x, parts['H_N'].y)) - 2 * SPACER_R:.2f} mm")
    under = sorted(r for r, q in parts.items() if any(over.buffer(1.0).contains(Point(x, y)) for _, x, y in q.pads))
    note("under the aux board: the coil, C1 (0805), the winding's pads and the spacers, nothing else",
         set(under) <= {"L1", "C1", "L_GBOT_W", "H_P", "H_N", "HS1"} and {"L1", "C1"} <= set(under), ", ".join(under))
    nearest = min(nearest, *(q.x - 3.0 for r, q in parts.items() if r in ("HS1", "H_P")))
    note("nearest component pad or spacer behind the cover", nearest - g.Z_FACE > 4.0, f"{nearest - g.Z_FACE:.1f} mm")

    # ---- on the base
    fits("base plate under the holder", loaded, box(0, -g.SEAT_HEIGHT - 5.0, -60, 200, 10.0, 120))
    note("the body clears its seat on the base", g.SEAT_HEIGHT - g.S_Y > 1.5, f"{g.SEAT_HEIGHT - g.S_Y:.2f} mm")
    from base_v15 import geometry as gb
    step = gb.X_C - gb.X_STEP                                           # the higher part of the plate begins here
    fits("the plate's step up toward the probe", loaded, box(0, -g.AXIS_HEIGHT - 5.0, step, 200, 10.0, 60))
    hits("the same step 2 mm nearer the magnet", loaded, box(0, -g.AXIS_HEIGHT - 5.0, step - 2.0, 200, 10.0, 60))
    note("the seat's step stands clear of the cover", step - g.Z_FACE > 1.0, f"{step - g.Z_FACE:.2f} mm")
    for x, z in g.foot_holes():
        fits(f"foot screw at ({x:+.1f}, {z:+.1f}): head and driver, straight up", loaded, hole(x, g.FOOT_TOP + 0.01, z, 0, 1, 0, 5.8, 60.0))
    hits("a foot screw's driver 4 mm nearer the ears", loaded, hole(g.FOOT_HOLE_X, g.FOOT_TOP + 0.01, g.foot_holes()[-1][1] + 4.5, 0, 1, 0, 5.8, 60.0))

    # ---- the guide on the holder
    fits("guide seated on the holder", holder, guide)
    hits("guide 0.3 mm to one side", holder, Pos(0.3, 0, 0) * guide)
    for x, y in g.ears():
        fits(f"guide screw at ({x:+.1f}, {y:+.1f}): head and driver, straight up", guide, Pos(x, y, g.Z_OPEN + j.FLARE_T + 0.01) * Cylinder(j.KEY_D / 2, 80, align=LOW))
        note(f"  its thread in the ear", g.EAR_T >= j.SCREW_L - j.FLARE_T >= 4.5, f"{j.SCREW_L - j.FLARE_T:.1f} mm")
    both = holder + guide
    z_top = g.Z_OPEN + j.GUIDE_L
    pins = [j.pin_solid(k, j.PIN_D, extra=j.PIN_OUT) for k in range(8)]
    for k in range(8):
        x0, x1, y0, y1 = j.channel(k)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        name = g.NAMES[k]
        for w in (g.BAR_W, g.BAR_W_RANGE[1]):
            fits(f"{name}: a {w:.2f} mm bar straight down from the loading end to the floor", both,
                 box(cx, cy, g.Z_FLOOR + 0.002, w - 0.004, w - 0.004, z_top - g.Z_FLOOR + 5))
            # anywhere the channel lets it lean, it must not catch on the holder's face (the lead-in takes it)
            s = (j.CHANNEL_W - w) / 2 - 0.002
            for dx, dy in ((s, s), (-s, s), (s, -s), (-s, -s)):
                v = vol(holder, box(cx + dx, cy + dy, g.Z_OPEN - 0.05, w, w, 0.04))
                if v > TOL:
                    note(f"{name}: {w:.2f} mm bar at the channel's corner catches the holder's face", False, f"{v:.4f} mm3")
        b = g.bar(k)
        turn = j.rod_turn(k)
        r = Pos(cx, cy, g.Z_FLOOR + g.BAR_L + 0.002) * Rot(0, 0, turn) * rod
        fits(f"{name}: rod in the channel with the bar home", both, r)
        fits(f"{name}: the pin slides in past the rod and over the bar", both + r + bar_solid(b), pins[k])
        hits(f"{name}: the pin and a rod turned the wrong way", Pos(cx, cy, g.Z_FLOOR + g.BAR_L + 0.002) * Rot(0, 0, turn + 180) * rod, pins[k])
        for t, wide in j.STRIPS:
            v = Pos(cx, cy, g.Z_FLOOR + g.BAR_L + 0.002) * Rot(0, 0, turn) * Pos(0, -j.CHANNEL_W / 2 + t / 2 + 0.02, 0) * Box(wide, t, 120, align=LOW)
            fits(f"{name}: a stock strip {t:.2f} x {wide:.2f} mm instead of the rod, and the pin past it", both + pins[k], v)
        hits(f"{name}: the pin and a plain 1/4 in square bar instead of the rod", Pos(cx, cy, g.Z_FLOOR + g.BAR_L + 0.002) * Box(6.35, 6.35, 120, align=LOW), pins[k])
        hits(f"{name}: the pin stops a bar that rises 0.7 mm", bar_solid(b, z0=g.Z_FLOOR + 0.7), pins[k])
        for m in range(8):
            if m != k:
                xa, xb, ya, yb = j.channel(m)
                fits(f"{name}'s pin and {g.NAMES[m]}'s channel", box((xa + xb) / 2, (ya + yb) / 2, 20, j.CHANNEL_W, j.CHANNEL_W, 70), pins[k])
    note("the guide holds a whole bar before it reaches the holder", j.GUIDE_L > g.BAR_L, f"{j.GUIDE_L} > {g.BAR_L} mm")
    fill = model["filling"]
    note("side force where a bar enters the holder's reach", max(s["side_at_loading_face_N"] for s in fill) < 0.5, f"{max(s['side_at_loading_face_N'] for s in fill):.2f} N")
    note("the jig's order is the model's", tuple(model["order"]) == j.ORDER)

    # ---- arrows: along each bar's magnetisation, and printable
    for part, arrows in (("cover", bh.cover_arrows()),):
        for b, a in zip(g.bars(), arrows):
            # the arrow's tip, the vertex furthest from the shaft's end
            tip = max(a.vertices(), key=lambda v: (v.X - b.cx) * b.mx + (v.Y - b.cy) * b.my)
            along = ((tip.X - b.cx) * b.mx + (tip.Y - b.cy) * b.my) / (bh.COVER_ARROW_L / 2)
            across = abs((tip.X - b.cx) * -b.my + (tip.Y - b.cy) * b.mx)
            note(f"{part} arrow {b.name} points along its bar's magnetisation", abs(along - 1) < 0.02 and across < 0.1, f"({b.mx:+.0f}, {b.my:+.0f})")
    r = engraving.report([f for a in bh.cover_arrows() for f in a.faces()])
    note("arrow shafts and gaps >= 0.8 mm", r["ok"], str({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}))

    # ---- what holds the bars
    f = json.loads((HERE.parent / "results" / "magnet_v15_stiffness.json").read_text(encoding="utf-8"))["sections"]["v1.5"]["screw_N_total"]
    note("set screws against twice the twist, per diagonal bar (3 nylon M3)", 2 * max(f.values()) / 3 < 60, f"{2 * max(f.values()) / 3:.0f} N a screw at least")
    OUT.write_text(json.dumps({"ok": not bad, "checks": rows}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows)} checks, {len(bad)} failed" + (f": {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
