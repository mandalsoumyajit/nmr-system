"""Single source of truth for the 4-bar Halbach magnet holder.

Both the B0 simulation (``simulate_b0.py``, MRSpinDynamics) and the CAD model
(``build_holder.py``, build123d) import these numbers, so the magnets the field is
computed for are the pockets that get printed.

Holder frame (mm): origin at the magnet centre; **x horizontal** (across the probe board
width, the direction B0 must point for the dBx/dx gradient of the probe boards); **y
vertical** (up); **z along the bore**, +z toward the probe board's base (the open end,
where the boards enter and the magnets are inserted).  The far end (-z) is closed by an
end wall that takes the paddle tips and lets the NMR tube in.

Halbach k = 2 rule (MRSpinDynamics ``halbach_dipole_magnets``): a bar at azimuth phi is
magnetised at 2*phi - field_angle.  For B0 along +x (field_angle = 0) the bars at
phi = 0 and 180 deg (right, left) point +x and the bars at phi = 90 and 270 deg (top,
bottom) point -x: all four horizontal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# --- magnets: K&J Magnetics BX044-N52, 1" x 1/4" x 1/4", magnetised through a 1/4" side
BAR_W = 6.35
BAR_L = 25.4
BR_T = 1.48
BAR_TOL = 0.10                 # K&J dimensional tolerance (+-0.004")

# --- what has to pass through the bore (the probe stack; see verify_bore_cross_section.py)
COIL_W, COIL_H = 7.49, 7.24     # Coilcraft 2929SQ body: width (across the board), height
BOARD_T = 0.80
SOLDER = 0.06
PADDLE_HALF = 2.6               # 5.2 mm paddle
STACK_Y = COIL_H / 2 + SOLDER + BOARD_T      # outer faces of the two boards: 4.48
COIL_X = COIL_W / 2                          # coil sides: 3.745
BORE_R = 5.5                                 # the 11.0 mm round bore the stack was fitted to
TUBE_OD = 4.95                               # standard 5 mm NMR tube

# --- bore: the 11.0 mm circle, with flats where the stack does not need the circle (above
# and below the boards, beside the coil), so the wall in front of each bar can sit inside
# the circle instead of pushing the bars outward by its full thickness
# Printed in MJF nylon (JLC3DP PA12-HP), which holds about +-0.3 mm and prints holes small, so
# each flat has 0.1 mm more than the board and coil tolerances need; the walls below are 0.1 mm
# thinner to match, which leaves every bar where the B0 simulation put it (FLOOR_R unchanged).
CLEAR_Y = 0.40                  # board face to top/bottom flat (board/coil tolerances RSS 0.15, worst 0.21)
CLEAR_X = 0.50                  # coil side to side flat (coil width tolerance +-0.25 -> +-0.13 a side)
Y_FLAT = STACK_Y + CLEAR_Y      # 4.88
X_FLAT = COIL_X + CLEAR_X       # 4.245

# --- printed walls (JLC3DP's minimum for nylon is 0.8 mm)
WALL_IN = 0.90                  # thinnest bore-side wall (in front of the top/bottom bars)
# Pockets are oversized: sintered NdFeB bars are often off their nominal size by more than the
# catalogue +-0.10 mm.  A bar is held by two inward set screws against a SEAT: the pocket's two
# bore-side corners are 30-degree bevels, which the bar's two inner edges land on, so it is
# centred sideways whatever its width (a bar loose in an oversized pocket could slide 0.35 mm
# sideways; one bar off-centre that far doubles the field spread over the sample, all four
# sliding the same way tilts B0 by 4 deg).  The bevels are also the slot-corner stress relief.
POCKET_CLEAR = 0.35             # pocket over a nominal bar, per side: 7.05 mm square
SEAT_ANGLE_DEG = 30.0           # bevel to the pocket floor: a width error moves the bar only 0.58x as far radially
SEAT_W = 0.60                   # bevel width across the pocket, from each side wall
POCKET_FILLET = 0.7             # outer pocket corners: clear of a seated 6.60 mm bar (0.8 grazes it)
BAR_W_RANGE = (6.10, 6.60)      # bar widths the seat centres (narrower ones reach the floor)
WALL_OUT = 3.5                  # outer wall behind each bar: M3 set screws need ~6 threads
END_WALL = 3.2                  # closed far end of the blind pockets (paddle slots cut 1.5 mm into it)
OPEN_LIP = 0.3                  # holder face past the magnets' open-end faces

# Bar position, with each bar SEATED: its inner edges on the two bevels, pushed there by its set
# screws.  Left loose, the magnetic forces would put the side bars (pulled in, 14 N) and the
# top/bottom bars (pushed out, 16 N) a pocket clearance apart and break the symmetry.
# All four bars sit at one radius (the four-fold symmetric layout: the field over the sample is
# as uniform as rev 2's; putting the side bars nearer the coil would raise B0 but double the
# spread -- see results/magnet_holder_b0.json "layout_tradeoff"), so the side walls, where the
# coil is narrower than the boards are tall, come out thicker than WALL_IN.
FLOOR_R = Y_FLAT + WALL_IN      # pocket floor (bore-side face) radius, all four pockets: 5.78
POCKET_H = BAR_W / 2 + POCKET_CLEAR


def seat_gap(w: float = BAR_W) -> float:
    """Gap between the pocket floor and a seated bar of width w (0 when it reaches the floor)."""
    e = POCKET_H - w / 2                        # this bar's clearance to each side wall
    return max(0.0, SEAT_W - e) * math.tan(math.radians(SEAT_ANGLE_DEG))


def seat_radius(w: float = BAR_W) -> float:
    """Centre radius of a seated bar of width (and thickness) w."""
    return FLOOR_R + seat_gap(w) + w / 2


R_C = seat_radius()             # nominal bar: 9.099
R_V = R_C
R_H = R_C


@dataclass(frozen=True)
class Bar:
    name: str
    cx: float
    cy: float
    mx: float          # magnetisation direction (unit), in the x-y plane
    my: float
    w: float = BAR_W   # cross-section (square)

    @property
    def phi_deg(self) -> float:
        return math.degrees(math.atan2(self.cy, self.cx)) % 360


def bars(r_h: float | None = None, r_v: float | None = None, w: float = BAR_W) -> list[Bar]:
    """The four bars, magnetised by the k = 2 Halbach rule for B0 along +x; seated at their
    pockets' bevels unless radii are given."""
    r_h = seat_radius(w) if r_h is None else r_h
    r_v = seat_radius(w) if r_v is None else r_v
    out = []
    for name, phi, r in (("right", 0.0, r_h), ("top", 90.0, r_v), ("left", 180.0, r_h), ("bottom", 270.0, r_v)):
        p = math.radians(phi)
        a = 2 * p                                   # field_angle = 0  ->  B0 along +x
        out.append(Bar(name, r * math.cos(p) + 0.0, r * math.sin(p) + 0.0, round(math.cos(a), 12), round(math.sin(a), 12), w))
    return out


# --- far end: the paddle tips and the tube
X_TIP_FROM_CENTRE = 14.0        # probe paddle tip 14.0 mm beyond the coil centre (probe_boards.X_TIP)
SLOT_CLEAR = 0.15               # paddle slot over the board, per side
SLOT_DEPTH_CLEAR = 0.3          # tip to slot bottom
TUBE_HOLE_D = 5.3               # tube 4.95 + clearance

# --- legs: the bore axis at the coil centre of a main probe board on standoffs
STANDOFF_H = 15.0               # standard M2 standoff under the main probe board
AXIS_HEIGHT = STANDOFF_H + BOARD_T + SOLDER + COIL_H / 2   # base plate to bore axis: 19.48

# --- holder body and feet (build_holder.py builds them; the base plate, base/, takes the feet's screws)
HOLDER_S = FLOOR_R + 2 * POCKET_H + WALL_OUT     # half-size of the square body: 16.33
Z_FLOOR = -BAR_L / 2                            # blind end of the pockets: the bars' axial stop
Z_OPEN = BAR_L / 2 + OPEN_LIP                   # insertion face (+z, toward the probe base)
Z_FAR = Z_FLOOR - END_WALL                      # far face (paddle tips, tube entry)
FOOT_T = 5.0                                    # thickness along z
FOOT_HALF_W = HOLDER_S + 6.0                    # flanges past the body for the base screws
FOOT_HOLE_D = 3.4                               # M3 clearance
FOOT_HOLE_X = HOLDER_S + 3.0                    # base screws at x = +-19.33
FOOT_Z = (Z_FAR, Z_OPEN - FOOT_T)               # each foot spans z0 .. z0 + FOOT_T


def foot_holes() -> list[tuple[float, float]]:
    """(x, z) of the four base-screw holes, holder frame (z = the probe frame's x)."""
    return [(sx * FOOT_HOLE_X, z0 + FOOT_T / 2) for z0 in FOOT_Z for sx in (+1, -1)]


# --- set screws
SET_SCREW_TAP_D = 2.5           # M3 tap drill (tap after printing, or use self-tapping nylon screws)
SET_SCREW_Z = (-6.5, 6.5)       # two per bar, along its length

# --- insertion guide's screws (jig_v1.py): four short M3 screws outside the body, so that a steel key
# stays away from the bars: two in ears on the upper corners, two in the front foot, inboard of its
# base screws.  Holes along z, right through, tapped like the set screws
EAR = (17.0, 17.0)              # ears at x = +-17, y = +17
EAR_R, EAR_T = 3.75, 8.0        # radius; thickness along z, back from the insertion face
FOOT_SCREW, FOOT_BOSS_R = (13.6, -16.4), 3.0    # in a boss where the foot meets the body, clear of the base screws' heads


def guide_screws() -> list[tuple[float, float, float]]:
    """(x, y, thread length) of the guide's four screws."""
    return [(sx * x, y, t) for (x, y), t in ((EAR, EAR_T), (FOOT_SCREW, FOOT_T)) for sx in (1, -1)]


def pocket_frame(b: Bar) -> tuple[float, float, float, float]:
    """(ux, uy, tx, ty): outward radial and tangential unit vectors of a bar's pocket."""
    r = math.hypot(b.cx, b.cy)
    ux, uy = b.cx / r, b.cy / r
    return ux, uy, -uy, ux


def pocket_box(b: Bar) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) of a bar's pocket (axis-aligned: the pockets sit on the axes)."""
    ux, uy, tx, ty = pocket_frame(b)
    c = FLOOR_R + POCKET_H
    px, py = ux * c, uy * c
    return px - POCKET_H, py - POCKET_H, px + POCKET_H, py + POCKET_H


def wall_report() -> dict:
    """The material that holds the bars: bore-side walls and the webs between adjacent pockets."""
    bs = {b.name: b for b in bars()}
    r, t = pocket_box(bs["right"]), pocket_box(bs["top"])
    # inner corners of adjacent pockets (right pocket's top-inner corner, top pocket's right-inner corner),
    # less the corner fillets (which add material there)
    web = math.hypot(r[0] - t[2], t[1] - r[3])
    return {
        "R_bar_nominal_mm": R_C,
        "R_bar_range_mm": [seat_radius(BAR_W_RANGE[0]), seat_radius(BAR_W_RANGE[1])],
        "pocket_mm": 2 * POCKET_H, "seat_gap_nominal_mm": seat_gap(),
        "bore_flat_y_mm": Y_FLAT, "bore_flat_x_mm": X_FLAT,
        "wall_in_top_bottom_mm": t[1] - Y_FLAT,
        "wall_in_sides_mm": r[0] - X_FLAT,
        "web_between_pockets_mm": web,
        "wall_out_mm": WALL_OUT,
        "end_wall_mm": END_WALL,
        "stack_to_flat_y_mm": Y_FLAT - STACK_Y,
        "coil_to_flat_x_mm": X_FLAT - COIL_X,
        "board_corner_to_bore_mm": BORE_R - math.hypot(PADDLE_HALF, STACK_Y),
        "coil_corner_to_bore_mm": BORE_R - math.hypot(COIL_X, COIL_H / 2),
    }
