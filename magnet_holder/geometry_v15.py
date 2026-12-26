"""Single source of truth for the v1.5 holder: v2's eight 2" bars in a printed nylon holder round v1's probe.

v1.5 keeps v1's probe stack (coil, board spacing, 5 mm tube, 15 mm standoffs), its electronics and its material,
and replaces the four 1" bars with eight of the 1/4" x 1/4" x 2" N45 bars in hand.  The field and force
models (model_v15_magnet.py), the stiffness model (model_v15_stiffness.py), the CAD (build_holder_v15.py),
the jig (jig_v15.py) and the base (base_v15/) read this file.

Frame as v1 (geometry.py): origin at the magnet centre, x horizontal (B0), y up, z along the bore, +z toward
the probe's base (the open end, where the boards enter and the bars are inserted).

* THE RING is the filed 18.3 MHz one (results/magnet_octet_axial.json).  v1 was drawn for 18.29 MHz too and
  reads 17.46: real bars come out weaker than the catalogue's Br.  The same shortfall puts this ring at about
  17.5 MHz, where v1's probe and receiver work today.
* NYLON (MJF PA12, as v1).  v2 needed aluminium for a wall v1.5 does not have: its plus-shaped slot for the
  3D gradient stack leaves 0.9 mm in front of the bars; here the least wall round the bore is 1.4 mm, at
  the diagonal pockets' corners, which the bars do not press on (model_v15_stiffness.py).  Plastic also needs no slit, since it closes no conducting ring round the coil.
* HOW EACH BAR IS HELD: on the side the field pushes it, as v2, so the load never changes its seat:
  +-x bars (pulled in) on 30-degree bevels at the bore side, two set screws each;
  +-y bars (pushed out) on bevels at the outer side, no screws (the bottom ones could not be reached);
  diagonal bars (in along x, out along y) in the corner between those two walls, with three set screws each
  along x near the bar's inner-y edge against the twist.  All screws are v1's M3 nylon grub screws.
* THE BORE FLOOR.  The bore is no deeper than v1's: beyond z = -12.7 it is solid but for the tube's hole, so
  the paddle tips sit in slots exactly where v1's do and the boards only grow at the rear.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from magnet_holder import geometry as g1

# --- magnets: 1/4" x 1/4" x 2" NdFeB N45, magnetised through a 1/4" face (ten in hand, eight used)
BAR_W, BAR_L, BR_T = 6.35, 50.8, 1.35
BAR_W_RANGE = (6.15, 6.55)      # widths the seats take

# --- the ring (results/magnet_octet_axial.json, by_f0 "18.3")
R_AX, R_DG = 12.377, 12.833
D_DG = R_DG / math.sqrt(2)      # diagonal bar centres: (+-D_DG, +-D_DG)

# --- pockets
POCKET_CLEAR = 0.30             # per side over a nominal bar: 6.95 mm square (v1: 0.35)
POCKET_H = BAR_W / 2 + POCKET_CLEAR
SEAT_ANGLE_DEG = 30.0
SEAT_W = 0.55
POCKET_FILLET = 0.4             # the corners no bar edge seats in (0.5 grazes a 6.55 mm bar on its datum wall)
RELIEF_R = 0.5                  # at each diagonal pocket's datum corner, for the bar's edge
LEAD_IN = 0.5                   # every pocket's mouth, all round

# --- bore: v1's height; a little wider, and its corners squared, for the wider paddle (gradients/winding_v15.py)
PADDLE_HALF = 4.4               # 8.8 mm paddle (v1: 5.2)
Y_FLAT, X_FLAT, BORE_FILLET = g1.Y_FLAT, 4.7, 0.5      # v1: 4.88 x 4.245 inside an 11.0 mm circle
END_WALL = 3.6                  # behind the bars (their axial stop)
OPEN_LIP = 0.3
VENT_D = 3.0                    # through the end wall behind each bar: lets the powder out, and a rod push a bar back
Z_FLOOR = -BAR_L / 2
Z_OPEN = BAR_L / 2 + OPEN_LIP
Z_FAR = Z_FLOOR - END_WALL
Z_BORE = g1.Z_FLOOR             # the bore's floor, where v1's is
X_TIP_FROM_CENTRE, SLOT_CLEAR, SLOT_DEPTH_CLEAR = g1.X_TIP_FROM_CENTRE, g1.SLOT_CLEAR, g1.SLOT_DEPTH_CLEAR
# v1's hole was drawn 5.3 mm and printed so small that a 4.95 mm tube was very snug; prints vary by tenths, so 0.15 more
# (the walls between it and the boards' slots would be 0.8 mm in the middle: SLOT_NOTCH opens them there)
TUBE_HOLE_D, TUBE_LAND = g1.TUBE_HOLE_D + 0.15, 3.2      # the close-fitting part, next to the bore
TUBE_RELIEF_D = 6.3             # wider from there to the far face, so a long printed hole cannot bind the tube

SLOT_NOTCH = 3.0                # the slots' inner walls are cut away this wide, where the round hole comes nearest; 1.25 mm is left beside it

BOARD_T = g1.BOARD_T

# --- body and feet.  The probe keeps v1's 15 mm standoffs, and its axis v1's height over the plate; the plate is
# SEAT_DROP lower where the magnet stands (base_v15/), which gives the holder its bottom wall and the air under it
STANDOFF_H, AXIS_HEIGHT = g1.STANDOFF_H, g1.AXIS_HEIGHT        # 15.0, 19.48
SEAT_DROP = 3.0
SEAT_HEIGHT = AXIS_HEIGHT + SEAT_DROP                           # the axis above the magnet's own seat: 22.48
S_X, S_Y = 19.5, 20.5           # half-width and half-height: 4.9 mm behind the +-y bars; 1.98 of air underneath
BODY_R = 5.0
FOOT_T = 5.8                    # 1.2 mm of wall each side of a screw hole (5.0 left 0.80: JLC3DP's review flags that)
FOOT_TOP = -14.83 - SEAT_DROP   # as thick as v1's: v1's nylon M3 x 12 base screws fit
FOOT_HALF_W = S_X + 6.0
FOOT_HOLE_D = 3.4
FOOT_HOLE_X = S_X + 3.0
FOOT_Z = (Z_FAR, 8.1)           # the far foot flush with the far face, the front one clear of the ears

# --- set screws: M3 nylon, tapped after printing (as v1)
SET_SCREW_TAP_D = g1.SET_SCREW_TAP_D
AX_SCREW_Z = (-12.7, 12.7)
DG_SCREW_Z = (-15.0, 0.0, 15.0)
DG_SCREW_INSET = 2.6            # from the bar's inner-y edge

# --- ears for the guide's and then the cover's screws, on the side faces, away from the bars
EAR_X, EAR_Y, EAR_R, EAR_T = S_X + 4.0, 14.0, 3.75, 8.0

# --- cover: keeps the bars in and iron out once the guide is off
COVER_T = 3.0
COVER_BORE_GROW = 0.3
COVER_SCREW_D = 3.4
Z_FACE = Z_OPEN + COVER_T       # what the probe's paddle must reach past

NAMES = ("+x", "+x+y", "+y", "-x+y", "-x", "-x-y", "-y", "+x-y")
OUTER_SEAT = (2, 6)             # the +-y bars


def _sgn(v: float) -> float:
    return 1.0 if v > 0 else -1.0


@dataclass(frozen=True)
class Bar:
    name: str
    k: int                      # azimuth phi = 45 k degrees
    cx: float
    cy: float
    mx: float
    my: float
    w: float = BAR_W


def seat_gap(w: float = BAR_W) -> float:
    e = POCKET_H - w / 2
    return max(0.0, SEAT_W - e) * math.tan(math.radians(SEAT_ANGLE_DEG))


FLOOR_R = R_AX - BAR_W / 2 - seat_gap()          # +-x pockets' floor, bore side
FLOOR_OUT_R = R_AX + BAR_W / 2 + seat_gap()      # +-y pockets' floor, outer side


def bar(k: int, w: float = BAR_W) -> Bar:
    """Bar k on its datum faces, for a bar of width w."""
    phi = math.radians(45.0 * k)
    mx, my = round(math.cos(2 * phi), 12) + 0.0, round(math.sin(2 * phi), 12) + 0.0
    if k % 2 == 0:
        r = FLOOR_OUT_R - seat_gap(w) - w / 2 if k in OUTER_SEAT else FLOOR_R + seat_gap(w) + w / 2
        return Bar(NAMES[k], k, round(r * math.cos(phi), 12) + 0.0, round(r * math.sin(phi), 12) + 0.0, mx, my, w)
    sx, sy, h = _sgn(math.cos(phi)), _sgn(math.sin(phi)), BAR_W / 2
    return Bar(NAMES[k], k, sx * (D_DG - h + w / 2), sy * (D_DG + h - w / 2), mx, my, w)


def bars(w: float = BAR_W) -> list[Bar]:
    return [bar(k, w) for k in range(8)]


def _ccw(pts):
    a2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    return pts if a2 > 0 else pts[::-1]


def pocket(k: int, grow: float = 0.0) -> list[tuple[float, float]]:
    """Pocket outline (x, y), counter-clockwise; ``grow`` moves every side outward."""
    phi = math.radians(45.0 * k)
    if k % 2 == 0:
        ux, uy = round(math.cos(phi)), round(math.sin(phi))
        tx, ty = -uy, ux
        d = -1.0 if k in OUTER_SEAT else 1.0                 # from the floor into the pocket
        r0 = (FLOOR_OUT_R if k in OUTER_SEAT else FLOOR_R) - d * grow
        r1 = r0 + d * (2 * POCKET_H + 2 * grow)
        h, sr = POCKET_H + grow, SEAT_W * math.tan(math.radians(SEAT_ANGLE_DEG))
        loc = [(-h + SEAT_W, r0), (h - SEAT_W, r0), (h, r0 + d * sr), (h, r1), (-h, r1), (-h, r0 + d * sr)]
        return _ccw([(t * tx + r * ux, t * ty + r * uy) for t, r in loc])
    sx, sy = _sgn(math.cos(phi)), _sgn(math.sin(phi))
    x_in, y_out = D_DG - BAR_W / 2 - grow, D_DG + BAR_W / 2 + grow
    x_out, y_in = x_in + 2 * POCKET_H + 2 * grow, y_out - 2 * POCKET_H - 2 * grow
    return _ccw([(sx * x, sy * y) for x, y in ((x_in, y_in), (x_out, y_in), (x_out, y_out), (x_in, y_out))])


def relief(k: int) -> tuple[float, float, float]:
    """(x, y, r) of the relief at a diagonal pocket's datum corner."""
    b = bar(k)
    return _sgn(b.cx) * (D_DG - BAR_W / 2), _sgn(b.cy) * (D_DG + BAR_W / 2), RELIEF_R


@dataclass(frozen=True)
class Screw:
    k: int
    x: float                    # where its axis meets the seated nominal bar
    y: float
    z: float
    dx: float                   # direction, from outside in


def screws() -> list[Screw]:
    out = [Screw(k, s * (FLOOR_R + seat_gap() + BAR_W), 0.0, z, -s) for k, s in ((0, 1.0), (4, -1.0)) for z in AX_SCREW_Z]
    for k in (1, 3, 5, 7):
        b = bar(k)
        sx, sy = _sgn(b.cx), _sgn(b.cy)
        out += [Screw(k, b.cx + sx * BAR_W / 2, b.cy - sy * (BAR_W / 2 - DG_SCREW_INSET), z, -sx) for z in DG_SCREW_Z]
    return out


def ears() -> list[tuple[float, float]]:
    return [(sx * EAR_X, sy * EAR_Y) for sx in (1, -1) for sy in (1, -1)]


def foot_holes() -> list[tuple[float, float]]:
    """(x, z) of the four base-screw holes (v1's foot_holes(), for the base)."""
    return [(sx * FOOT_HOLE_X, z0 + FOOT_T / 2) for z0 in FOOT_Z for sx in (+1, -1)]
