"""Single source of truth for the rev-4 holder: eight 1/4" x 1/4" x 2" N45 bars in machined aluminium.

The field models (model_octet_*.py) put the bars at R_AX (axial bars, on the x and y axes) and
R_DG (diagonal bars) -- the 16.5 MHz ring, model_octet_axial.py RECOMMENDED.  The thermal model
(model_octet_thermal.py) and the CAD (build_holder_rev4.py, check_fit_rev4.py) read this file, so
the pockets that get cut are where the field was computed.  check_fit_rev4.py asserts R_AX and
R_DG still match the field model's JSON.

Frame as rev 3 (geometry.py): origin at the magnet centre, x horizontal (B0), y up, z along the
bore, +z toward the probe base.  The bore is a plus-shaped slot for a laminated gradient stack
(docs/Gradient_Set_3D.md), WALL_SLOT from every pocket, so it follows the ring.  The ring is the
16.5 MHz one because the stack lives in the slot's x-arms, and their height (SLOT_YA, 5.11 mm, set by
the diagonal pockets) holds two wide boards over the coil; the 20 MHz ring's (4.37 mm) holds one.  The
axis is STANDOFF_H + 4.48 mm above the base plate (18 mm standoffs: rev 3 used 15), and the body,
square about the axis, sits on the plate; base/ still describes rev 3.

How each bar is held (docs/Magnet_Rev4_Eight_Bar_Halbach.md section 7, results/magnet_octet_forces.json):
* AXIAL bars seat on two 30-degree bevels, as in rev 3, which centres them sideways -- on the
  side the field pushes them, so that they stay on their datum at any temperature:
  * the +-x bars (pulled in, 2 to 45 N at every stage of filling) on bevels at the SLOT side, with
    set screws through the outer wall for the transients while the ring fills;
  * the +-y bars (pushed out, 8 to 46 N at every stage) on bevels at the OUTER side, with no
    screws: held by rigid screws against 46 N they would let go as the aluminium warms (a rigid
    set screw loses about 10 N of preload per kelvin, model_octet_thermal.py).  Their transient
    sideways loads while the ring fills are taken by the closed pocket and the assembly jig.
* DIAGONAL bars are pushed inward along x (20.9 N) and outward along y (21.6 N) at every stage,
  so each seats in the corner of its pocket between its inner-x wall (shared with the +-y
  pocket) and its outer-y wall, with a relief at that corner for the bar's edge chamfer.  Their
  206 N mm twist is more than that seat resists (135 N mm), so clamps push each one onto its x
  datum near the end of its outer-x face nearest the x axis, where they have the longest lever
  against the corner the bar would pivot on (check_fit_rev4.py checks the sense for each bar).
  The clamps must be COMPLIANT (an M5 x 6 brass set screw on a 1/16" 95A polyurethane pad;
  spring plungers have magnetic springs and balls): a rigid set screw in aluminium loses its
  preload over a few kelvin (model_octet_thermal.py).
* Pockets, slot and slit go through the whole body (wire EDM: through features, sharp corners,
  a few um on position); two printed PA12 end plates retain the bars along z with 0.1 mm of
  axial room each (enough for +-40 K of aluminium-against-NdFeB expansion).
* A 0.3 mm slit along y = 0 from the slot through the +x pocket to the outside breaks the
  aluminium ring around the RF coil (a closed ring is a shorted turn).  The end plates are
  plastic so they close no ring either.
* Feet are lugs on the printed end plates (rev 3's were printed too), with M3 screws from above
  into the base plate's inserts; only the aluminium's bottom face touches the base plate.
* The thermostat (section 13): an NTC in a 3 mm blind hole from the near end face, where
  model_octet_thermostat.py found it reads the bars best, under a slot in the near plate; and a
  film heater on each x face, which needs no feature in the body.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from magnet_holder import geometry as g3

# --- magnets: ten 1/4" x 1/4" x 2" NdFeB N45 bars in hand (eight used), magnetised through a face
BAR_W = 6.35
BAR_L = 50.8
BR_T = 1.35
BAR_W_RANGE = (6.25, 6.45)      # widths the seats take (measure the bars; NdFeB grinds to about +-0.05)

# --- the ring (model_octet_axial.py RECOMMENDED, the 16.5 MHz ring)
R_AX = 13.099
R_DG = 13.408
D_DG = R_DG / math.sqrt(2)      # diagonal bar centre: (+-D_DG, +-D_DG)

# --- pockets (wire EDM)
POCKET_CLEAR = 0.15             # per side over a nominal bar: 6.65 mm square
POCKET_H = BAR_W / 2 + POCKET_CLEAR
SEAT_ANGLE_DEG = 30.0           # axial bars: bevels to the pocket floor, as rev 3
SEAT_W = 0.45                   # bevel width across the pocket, from each side wall
DEPTH_EXTRA = 0.15              # axial pockets: radial room past a seated widest bar (6.45 rides 0.20 up the bevels)
RELIEF_R = 0.35                 # diagonal pockets: relief at the datum corner for the bar's edge chamfer
AXIAL_GAP = 0.10                # per end, bar to end plate

# --- body: square, sits on the base plate; its bottom face is the axis height below the axis
STANDOFF_H = 18.0               # M2 standoffs under the probe's main board (rev 3: 15)
AXIS_HEIGHT = STANDOFF_H + g3.BOARD_T + g3.SOLDER + g3.COIL_H / 2   # base plate to the bore axis: 22.48
S = AXIS_HEIGHT                 # half-size (outer walls 6 mm behind the axial pockets)
BODY_FILLET = 4.0               # long edges
BODY_L = BAR_L + 2 * AXIAL_GAP  # 51.0
Z0, Z1 = -BODY_L / 2, BODY_L / 2
SLIT_W = 0.30                   # wire EDM slit along y = 0, +x side

# --- end plates: printed PA12 (JLC3DP), as rev 3's body
PLATE_T = 3.0
PLATE_SCREW = (16.2, 1.1)       # M2: (|x| = |y| of the four screws, clearance radius); tapped M2 in the body
PLATE_TAP_DEPTH = 6.0
M2_TAP_D = 1.6
TUBE_HOLE_D = g3.TUBE_HOLE_D

# --- screws
M3_TAP_D, M5_TAP_D = 2.5, 4.2
M25_TAP_D = 2.05                # the +x bar's screws, either side of the slit (an M3 would leave a 0.55 mm web)
MAJOR_D = {2.05: 2.5, 2.5: 3.0, 4.2: 5.0}   # thread major diameter by tap drill
AXIAL_SCREW_Z = (-12.0, 12.0)   # two per axial bar
SLIT_BAR_SCREW_Y = 2.2          # the +x bar's four M2.5 screws sit either side of the slit
DG_CLAMP_Z = (-15.0, 0.0, 15.0)  # three M5 clamps per diagonal bar
DG_CLAMP_INSET = 2.6            # clamp axis from the bar's inner-y edge (its centre of contact)

# --- feet: printed on the end plates, as rev 3's whole holder was, so the aluminium stays one through
# profile.  Each plate grows a lug past each x face that runs back along the body's side, and an M3
# screw from above through each lug goes into the base plate's brass inserts (base/), so the holder
# comes off without lifting the plate.  Only the aluminium's bottom face touches the base plate: the
# plates and lugs stop FOOT_LIFT above it, and tightening the screw takes up that gap by bending the
# lug, which preloads the body onto the plate through the plate's M2 screws.
FOOT_W = 7.0                    # past each x face
FOOT_H = 4.0                    # lug height: its top below the heater films' lower edge (y = -15)
FOOT_IN = 5.0                   # back along the body's side from its end face (the plate adds PLATE_T)
FOOT_GAP = 0.2                  # lug to the body's x face
FOOT_LIFT = 0.2                 # plates and lugs above the body's bottom face (PA12 prints to about +-0.1)
FOOT_HOLE_D = 3.4               # M3 clearance
FOOT_HOLE_X = S + 3.5           # an M3 socket head (5.5 mm) clears the x face by 0.75 mm
M3_HEAD = (5.5, 3.0)            # socket head: diameter, height

# --- thermostat (docs/Magnet_Rev4_Eight_Bar_Halbach.md section 13, model_octet_thermostat.py)
SENSOR_XY = (4.37, -18.23)      # the NTC's blind hole: the model's best site with the fan (check_fit_rev4.py asserts it)
SENSOR_D, SENSOR_DEPTH = 3.0, 10.0   # drilled from the near (+z) end face; flat-bottomed depth
SENSOR_WEB = 0.65               # least aluminium round it (the model's 0.7 on its grid): the thinnest wall on the body
SENSOR_SLOT_CLEAR = 0.1         # near plate: a slot SENSOR_D + 2 x this wide from the hole to the bottom edge,
                                # so the NTC goes in and out with the plate on and its leads leave along +z
HEATER_FILM = (30.0, 50.0)      # polyimide film on each x face: across y, along z (centred); over the screw holes


@dataclass(frozen=True)
class Bar:
    name: str
    k: int              # azimuth index: phi = 45 k degrees
    cx: float
    cy: float
    mx: float           # magnetisation (unit)
    my: float
    w: float = BAR_W

    @property
    def axial(self) -> bool:
        return self.k % 2 == 0


NAMES = ("+x", "+x+y", "+y", "-x+y", "-x", "-x-y", "-y", "+x-y")


def _sgn(v: float) -> float:
    return 1.0 if v > 0 else -1.0


def seat_gap(w: float = BAR_W) -> float:
    """Axial bars: pocket floor to a seated bar of width w (0 once it reaches the floor)."""
    e = POCKET_H - w / 2
    return max(0.0, SEAT_W - e) * math.tan(math.radians(SEAT_ANGLE_DEG))


FLOOR_R = R_AX - BAR_W / 2 - seat_gap()          # +-x pockets' bore-side floor: a nominal bar seats at R_AX
FLOOR_OUT_R = R_AX + BAR_W / 2 + seat_gap()      # +-y pockets' outer floor: likewise
OUTER_SEAT = (2, 6)                              # the +-y bars

# --- the bore: a plus-shaped slot for the gradient stack, WALL_SLOT from every pocket
WALL_SLOT = 0.9
SLOT_XA = FLOOR_R - WALL_SLOT                                        # x-arms: |x| <= SLOT_XA for |y| <= SLOT_YA,
SLOT_YA = D_DG + BAR_W / 2 - 2 * POCKET_H - WALL_SLOT                # under the diagonal pockets' inner-y faces
SLOT_XB = D_DG - BAR_W / 2 - WALL_SLOT                               # y-arms: |x| <= SLOT_XB, inside their inner-x faces,
SLOT_YB = FLOOR_OUT_R - 2 * POCKET_H - DEPTH_EXTRA - WALL_SLOT       # for |y| <= SLOT_YB, under the +-y pockets


def slot_outline(grow: float = 0.0) -> list[tuple[float, float]]:
    """The slot, counter-clockwise; ``grow`` moves every edge outward."""
    xa, ya, xb, yb = SLOT_XA + grow, SLOT_YA + grow, SLOT_XB + grow, SLOT_YB + grow
    return [(xa, -ya), (xa, ya), (xb, ya), (xb, yb), (-xb, yb), (-xb, ya), (-xa, ya), (-xa, -ya), (-xb, -ya),
            (-xb, -yb), (xb, -yb), (xb, -ya)]


def in_slot(x, y):
    """True inside the slot (numpy arrays or floats)."""
    import numpy as np
    ax, ay = np.abs(x), np.abs(y)
    return ((ax <= SLOT_XA) & (ay <= SLOT_YA)) | ((ax <= SLOT_XB) & (ay <= SLOT_YB))


def bar(k: int, w: float = BAR_W) -> Bar:
    """Bar k (phi = 45 k deg), seated on its datum faces, for a bar of width w."""
    phi = math.radians(45.0 * k)
    mx, my = round(math.cos(2 * phi), 12), round(math.sin(2 * phi), 12)
    if k % 2 == 0:
        r = FLOOR_OUT_R - seat_gap(w) - w / 2 if k in OUTER_SEAT else FLOOR_R + seat_gap(w) + w / 2
        return Bar(NAMES[k], k, round(r * math.cos(phi), 12), round(r * math.sin(phi), 12), mx, my, w)
    sx, sy = _sgn(math.cos(phi)), _sgn(math.sin(phi))
    # datum walls: inner-x at |x| = D_DG - h, outer-y at |y| = D_DG + h (h nominal)
    h0 = BAR_W / 2
    cx = sx * (D_DG - h0 + w / 2)
    cy = sy * (D_DG + h0 - w / 2)
    return Bar(NAMES[k], k, cx, cy, mx, my, w)


def bars(w: float = BAR_W) -> list[Bar]:
    return [bar(k, w) for k in range(8)]


def axial_pocket(k: int, grow: float = 0.0) -> list[tuple[float, float]]:
    """Axial pocket outline (x, y), counter-clockwise: square 2 POCKET_H (plus DEPTH_EXTRA radially),
    bevels at the two corners of its floor (bore side for +-x, outer side for +-y); ``grow``
    enlarges every side but the floor."""
    phi = math.radians(45.0 * k)
    ux, uy = round(math.cos(phi)), round(math.sin(phi))
    tx, ty = -uy, ux
    h = POCKET_H + grow
    d = -1.0 if k in OUTER_SEAT else 1.0                     # from the floor into the pocket, radially
    r0 = FLOOR_OUT_R if k in OUTER_SEAT else FLOOR_R
    r1 = r0 + d * (2 * POCKET_H + DEPTH_EXTRA + grow)
    sw = SEAT_W
    sr = sw * math.tan(math.radians(SEAT_ANGLE_DEG))
    loc = [(-h + sw, r0), (h - sw, r0), (h, r0 + d * sr), (h, r1), (-h, r1), (-h, r0 + d * sr)]
    return _ccw([(t * tx + r * ux, t * ty + r * uy) for (t, r) in loc])


def diag_pocket(k: int, grow: float = 0.0) -> list[tuple[float, float]]:
    """Diagonal pocket outline (x, y), counter-clockwise: the datum walls (inner x, outer y) where
    a nominal bar's faces are, the other two 2 POCKET_CLEAR away; ``grow`` enlarges the two
    non-datum sides only."""
    phi = math.radians(45.0 * k)
    sx, sy = _sgn(math.cos(phi)), _sgn(math.sin(phi))
    h0 = BAR_W / 2
    x_in, y_out = D_DG - h0, D_DG + h0
    x_out, y_in = x_in + 2 * POCKET_H + grow, y_out - 2 * POCKET_H - grow
    pts = [(x_in, y_in), (x_out, y_in), (x_out, y_out), (x_in, y_out)]
    return _ccw([(sx * x, sy * y) for x, y in pts])


def relief(k: int) -> tuple[float, float, float]:
    """(x, y, r) of the relief circle at a diagonal pocket's datum corner."""
    phi = math.radians(45.0 * k)
    sx, sy = _sgn(math.cos(phi)), _sgn(math.sin(phi))
    h0 = BAR_W / 2
    return sx * (D_DG - h0), sy * (D_DG + h0), RELIEF_R


def pocket(k: int, grow: float = 0.0) -> list[tuple[float, float]]:
    return axial_pocket(k, grow) if k % 2 == 0 else diag_pocket(k, grow)


def slit_rects() -> list[tuple[float, float, float, float]]:
    """(x0, y0, x1, y1) of the slit: the slot to the +x pocket floor, and the pocket to the outside."""
    hw = SLIT_W / 2
    return [(SLOT_XA - 0.5, -hw, FLOOR_R + 0.5, hw), (FLOOR_R + 2 * POCKET_H + DEPTH_EXTRA - 0.5, -hw, S + 1.0, hw)]


@dataclass(frozen=True)
class Screw:
    name: str
    x: float            # axis passes through (x, y, z)...
    y: float
    z: float
    dx: float           # ...pointing from the outer surface into the pocket
    dy: float
    tap_d: float
    contact: tuple[float, float]   # where its axis meets the bar face (x, y)


def screws() -> list[Screw]:
    out = []
    for k in (0, 4):                                          # +-x bars: radial, through the outer wall
        phi = math.radians(45.0 * k)
        ux, uy = round(math.cos(phi)), round(math.sin(phi))
        tx, ty = -uy, ux
        face_r = FLOOR_R + seat_gap() + BAR_W                 # the seated nominal bar's outer face
        offs = (-SLIT_BAR_SCREW_Y, SLIT_BAR_SCREW_Y) if k == 0 else (0.0,)
        for z in AXIAL_SCREW_Z:
            for o in offs:
                out.append(Screw(f"{NAMES[k]} set screw", ux * face_r + tx * o, uy * face_r + ty * o, z, -ux, -uy,
                                 M25_TAP_D if k == 0 else M3_TAP_D, (ux * face_r + tx * o, uy * face_r + ty * o)))
    for k in (1, 3, 5, 7):                                    # diagonal bars: along x onto the inner-x datum
        b = bar(k)
        sx, sy = _sgn(b.cx), _sgn(b.cy)
        y = b.cy - sy * (BAR_W / 2 - DG_CLAMP_INSET)          # near the bar's inner-y edge
        x_face = b.cx + sx * BAR_W / 2                        # the bar's outer-x face
        for z in DG_CLAMP_Z:
            out.append(Screw(f"{NAMES[k]} clamp", x_face, y, z, -sx, 0.0, M5_TAP_D, (x_face, y)))
    return out


def foot_span() -> tuple[float, float]:
    """|z| range of a lug: from FOOT_IN inside the body's end face to the plate's outer face."""
    return Z1 - FOOT_IN, Z1 + PLATE_T


def foot_holes() -> list[tuple[float, float]]:
    """(x, z) of the four base-screw holes through the plates' lugs (rev 3's foot_holes(), for base/)."""
    zc = sum(foot_span()) / 2
    return [(sx * FOOT_HOLE_X, sz * zc) for sz in (-1, 1) for sx in (+1, -1)]


def sensor_slot() -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) of the near plate's slot below the sensor hole, to past the bottom edge."""
    x, y = SENSOR_XY
    hw = SENSOR_D / 2 + SENSOR_SLOT_CLEAR
    return x - hw, -S - 1.0, x + hw, y


def _ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    a2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    return pts if a2 > 0 else pts[::-1]


def _in_poly(x, y, poly) -> "bool":
    """Point-in-polygon (even-odd), vectorised over numpy arrays x, y."""
    import numpy as np
    inside = np.zeros(np.shape(x), dtype=bool)
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cond = (y0 > y) != (y1 > y)
        xi = x0 + (y - y0) * (x1 - x0) / ((y1 - y0) if y1 != y0 else 1e-30)
        inside ^= cond & (x < xi)
    return inside


def classify(x, y):
    """Material at (x, y) in the z = 0 cross-section, for numpy arrays: 0 air (slot, slit, outside,
    pocket clearance, diagonal reliefs), 1 aluminium, 2..9 bar k + 2 (nominal bars, seated).  Body
    corners are taken square (the 4 mm fillets are ignored)."""
    import numpy as np
    m = np.zeros(np.shape(x), dtype=np.int8)
    body = (np.abs(x) <= S) & (np.abs(y) <= S)
    m[body] = 1
    m[in_slot(x, y)] = 0
    for x0, y0, x1, y1 in slit_rects():
        m[(x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)] = 0
    for k in range(8):
        m[_in_poly(x, y, pocket(k))] = 0
        if k % 2:                                 # the diagonal pockets' corner reliefs
            rx, ry, rr = relief(k)
            m[np.hypot(x - rx, y - ry) <= rr] = 0
    for k, b in enumerate(bars()):
        m[(np.abs(x - b.cx) <= b.w / 2) & (np.abs(y - b.cy) <= b.w / 2)] = 2 + k
    return m
