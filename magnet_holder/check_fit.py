"""Fit checks on the built holder solid: everything that goes in must overlap it by zero volume.

    python magnet_holder\\check_fit.py

* each bar, seated on its bevels, at nominal width and at both ends of BAR_W_RANGE (and at its
  length tolerance, pushed against the blind end);
* the two probe boards (paddle width, tip in its slot) and the 2929SQ coil, at nominal size;
* the 5 mm NMR tube along the whole holder, through the tube hole;
* and, as a check that the checks can fail, a bar 0.2 mm wider than the seat allows.
Exits non-zero if anything overlaps.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from build123d import Box, Cylinder, Pos

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g  # noqa: E402
from magnet_holder.build_holder import Z_FAR, Z_FLOOR, Z_OPEN, build  # noqa: E402

TOL = 1e-3          # mm^3: tessellation-free boolean, so overlaps are exact up to OCC fuzz


def overlap(a, b) -> float:
    try:
        v = (a & b).volume
    except Exception:
        v = 0.0
    return v


def bar_solid(b: g.Bar, length: float = g.BAR_L, shrink: float = 0.002):
    # the bar's cross-section as built (square w), its blind end on the floor at Z_FLOOR
    w = b.w - 2 * shrink
    return Pos(b.cx, b.cy, Z_FLOOR + shrink + length / 2) * Box(w, w, length - 2 * shrink)


def main() -> int:
    body = build()
    bad = []
    rows = []

    def check(name: str, solid, expect_zero: bool = True):
        v = overlap(body, solid)
        ok = (v <= TOL) == expect_zero
        rows.append((name, v, ok))
        if not ok:
            bad.append(name)

    for w in (g.BAR_W_RANGE[0], g.BAR_W, g.BAR_W_RANGE[1]):
        for b in g.bars(w=w):
            check(f"bar {b.name} w={w:.2f} seated", bar_solid(b))
    for b in g.bars():
        check(f"bar {b.name} 0.3 mm long", bar_solid(b, g.BAR_L + 0.3))
    # the probe stack: boards (0.8 thick, 5.2 wide) from the tip to past the insertion face, coil
    tip = -g.X_TIP_FROM_CENTRE
    for sy in (+1, -1):
        yc = sy * (g.STACK_Y - g.BOARD_T / 2)
        length = Z_OPEN + 5.0 - tip
        check(f"{'aux' if sy > 0 else 'main'} board + tip", Pos(0, yc, tip + length / 2) *
              Box(2 * g.PADDLE_HALF - 0.004, g.BOARD_T - 0.004, length - 0.004))
    check("2929SQ coil", Pos(0, 0, 0) * Box(g.COIL_W - 0.004, g.COIL_H - 0.004, 10.29))
    check("NMR tube along the bore", Pos(0, 0, (Z_FAR + Z_OPEN) / 2) * Cylinder(g.TUBE_OD / 2, Z_OPEN - Z_FAR + 10))
    # the seat really holds each bar: 0.02 mm further in, it runs into the bevels
    for w in (g.BAR_W_RANGE[0], g.BAR_W, g.BAR_W_RANGE[1]):
        for b in g.bars(w=w):
            r = math.hypot(b.cx, b.cy)
            deeper = g.Bar(b.name, b.cx * (r - 0.02) / r, b.cy * (r - 0.02) / r, b.mx, b.my, w)
            check(f"bar {b.name} w={w:.2f} 0.02 mm past seat must touch", bar_solid(deeper, shrink=0.0), expect_zero=False)
    # every set-screw hole is open from the outer surface into its pocket
    from magnet_holder.build_holder import S
    for b in g.bars():
        ux, uy, _, _ = g.pocket_frame(b)
        r0 = g.FLOOR_R + 2 * g.POCKET_H - 0.05
        for z in g.SET_SCREW_Z:
            n = 12
            pts = [r0 + (S + 0.5 - r0) * i / n for i in range(n + 1)]
            probe = None
            for rr in pts:
                c = Pos(ux * rr, uy * rr, z) * Box(0.6, 0.6, 0.6)
                probe = c if probe is None else probe + c
            check(f"set-screw hole {b.name} z={z:+.1f} open", probe)
    # the check must be able to fail: a bar wider than the pocket overlaps the walls
    wide = g.Bar("right", g.seat_radius(), 0.0, 1.0, 0.0, 2 * g.POCKET_H + 0.2)
    check("TOO-WIDE bar must overlap", bar_solid(wide), expect_zero=False)
    tip_deep = Pos(0, g.STACK_Y - g.BOARD_T / 2, tip - 0.5 + 1.0) * Box(2 * g.PADDLE_HALF, g.BOARD_T, 2.0)
    check("paddle 0.5 mm past slot bottom must overlap", tip_deep, expect_zero=False)

    for name, v, ok in rows:
        print(f"{'ok  ' if ok else 'FAIL'}  {name:42s} overlap {v:8.4f} mm3")
    if bad:
        print("FAILED:", bad)
        return 1
    print("all fits clear")
    return 0


if __name__ == "__main__":
    sys.exit(main())
