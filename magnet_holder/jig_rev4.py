"""Single source of truth for the rev-4 holder's assembly jig: a guide, keeper pins, a push rod and a cradle.

The bars go in one at a time from the near (+z) end, with the far plate on, in the force model's
fill order (+x, -x, +y, -y, then the diagonal pairs).  model_octet_assembly.py slides each bar in
with the ones before it seated, and finds what the jig must do:

* push: each bar rubs on its seat with up to 30 N sideways, so it takes 6-15 N along z
  (friction coefficient 0.2-0.5, not known); it is drawn in by at most 0.6 N, so it never runs
  ahead of the rod and nothing slams;
* hold: the bars already seated are pushed back toward the open end, by up to 2.3 N, while each
  later bar slides in.  Friction holds most of them (the +-y bars need a coefficient of 0.14),
  but not the +x bar while the -x bar goes in (its seat force is then 0.1 N), so every filled
  pocket gets a keeper pin until the near plate goes on.

Parts (build_jig_rev4.py; checks in check_jig_rev4.py):
* GUIDE (PA12): a block on the near end face with eight channels, each its pocket's outline
  0.1 mm bigger all round, long enough to hold a whole bar before it reaches the body.  A skirt
  round the body's end locates it (0.1 mm clearance on the EDM outline) and the near plate's four
  M2 holes hold it; the tower's corners are cut away over the screw heads.  The loading face
  carries each bar's magnetisation arrow beside its channel, as the end plates do.
* KEEPER PINS: 1/8" brass rod through a cross hole in the guide's face plate, across each
  channel just outside the end face, so a seated bar can walk out by at most PIN_GAP + 0.2 mm.
  Each hole is open to the end face below: PIN_GAP of PA12 there would be too thin to print.
* PUSH ROD (PA12): round, with a collar that stops on the loading face when its tip is flush with
  the body's end face, so the rod never pushes a bar into the far plate.
* CRADLE (PA12): a floor the body's bottom face sits on and a wall the far plate's outer face
  bears on, which takes the push; the far plate's feet screw into two brass inserts in the floor,
  as they will into the base plate, so the off-axis push cannot tip the body.  The x faces stay
  free, for the set screws and the diagonal clamps as each bar goes in.
Nothing in the jig is magnetic: PA12, brass pins, brass inserts and brass screws.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from magnet_holder import geometry_rev4 as g

# --- guide
GUIDE_CLEAR = 0.10              # channel over the pocket's outline, all round
GUIDE_L = 55.0                  # body end face to loading face: a 50.8 mm bar fits whole before it enters
FACE_T = 5.0                    # face plate on the end face (holds the M2 heads and the pin holes)
SKIRT_T, SKIRT_L, SKIRT_CLEAR = 3.0, 6.0, 0.10   # round the body's end: wall, length down the sides, clearance
LEAD_IN = 0.6                   # chamfer at each channel's loading end
NOTCH_R = 2.6                   # the tower's corners, cut away this far round the M2 heads (socket head 3.8 mm)
M2_CLEAR_D = 2.4
MIN_WEB = 1.0                   # PA12 between channels, notches, pin holes and the tower's edge

# --- keeper pins: 1/8" brass rod
PIN_D = 3.175
PIN_HOLE_D = 3.4
PIN_GAP = 0.4                   # end face to the bottom of the pin hole's round; a groove opens it to the face
PIN_Z = g.Z1 + PIN_GAP + PIN_HOLE_D / 2
PIN_BLIND = 1.5                 # the hole runs this far past its channel
PIN_L = 25.0

# --- push rod
ROD_D = 5.0
ROD_TIP_CHAMFER = 0.5
ROD_REACH = 0.0                 # tip below the end face with the collar on the loading face: flush
ROD_L = GUIDE_L + ROD_REACH     # tip to collar
COLLAR = (12.0, 4.0)            # diameter, height
HANDLE = (10.0, 35.0)

# --- loading-face arrows
ARROW_L, ARROW_HEAD_W, ARROW_HEAD_L, ARROW_SHAFT = 3.1, 2.6, 1.6, 0.9
ARROW_SET = LEAD_IN + 1.05      # arrow to its channel: 1.05 mm of wall left beside the lead-in
ENGRAVE = 0.6

# --- cradle
FLOOR_T = 8.0
FLOOR_HALF_X = g.S + g.FOOT_W + 6.0
FLOOR_FRONT_GAP = 1.0           # floor's front end to the guide's skirt
WALL_T, WALL_H = 6.0, 26.0
LIP = 15.0                      # floor behind the wall, to clamp to the bench
INSERT_D, INSERT_DEPTH = 4.0, 6.0   # M3 heat-set brass insert (hole per its maker), under each far-plate foot


def offset_convex(poly: list[tuple[float, float]], d: float) -> list[tuple[float, float]]:
    """A convex counter-clockwise polygon with every edge moved outward by d."""
    n = len(poly)
    lines = []
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        L = math.hypot(x1 - x0, y1 - y0)
        nx, ny = (y1 - y0) / L, -(x1 - x0) / L
        lines.append((x0 + nx * d, y0 + ny * d, x1 - x0, y1 - y0))
    out = []
    for i in range(n):
        ax, ay, adx, ady = lines[i - 1]
        bx, by, bdx, bdy = lines[i]
        den = adx * bdy - ady * bdx
        t = ((bx - ax) * bdy - (by - ay) * bdx) / den
        out.append((ax + t * adx, ay + t * ady))
    return out


def channel(k: int, clear: float = GUIDE_CLEAR) -> list[tuple[float, float]]:
    """Channel k's outline: pocket k's, every edge moved out by ``clear``."""
    return offset_convex(g.pocket(k), clear)


def _axis(k: int) -> tuple[float, float, float, float]:
    """(ux, uy, ox, oy): the pin's direction, outward, and a point on its axis.  Axial pockets:
    radial through the bar's centre line; diagonal pockets: along x at the bar's centre."""
    b = g.bar(k)
    if k % 2 == 0:
        phi = math.radians(45.0 * k)
        return round(math.cos(phi)), round(math.sin(phi)), 0.0, 0.0
    return math.copysign(1.0, b.cx), 0.0, 0.0, b.cy


@dataclass(frozen=True)
class Pin:
    name: str
    k: int
    x0: float           # outer end of the hole (on the face plate's side)
    y0: float
    x1: float           # blind end
    y1: float
    z: float


def pins() -> list[Pin]:
    out = []
    outer = g.S + SKIRT_T
    for k in range(8):
        ux, uy, ox, oy = _axis(k)
        s_in = min(x * ux + y * uy for x, y in channel(k))            # the channel's inner end along the pin
        s_end = s_in - PIN_BLIND
        out.append(Pin(g.NAMES[k], k, ox + ux * outer, oy + uy * outer, ox + ux * s_end, oy + uy * s_end, PIN_Z))
    return out


def arrow_at(k: int) -> tuple[float, float, float, float]:
    """(cx, cy, mx, my): bar k's magnetisation arrow on the loading face, outward of its channel."""
    b = g.bar(k)
    ux, uy, ox, oy = _axis(k)
    s_out = max(x * ux + y * uy for x, y in channel(k))
    along = abs(b.mx * ux + b.my * uy) * ARROW_L / 2 + abs(b.mx * uy - b.my * ux) * ARROW_HEAD_W / 2
    s = s_out + ARROW_SET + along
    if k % 2 == 0:
        return ux * s, uy * s, b.mx, b.my
    return ux * s, b.cy, b.mx, b.my


def floor_z() -> tuple[float, float]:
    """Cradle floor's z range: from behind the wall (the lip) to just short of the guide's skirt."""
    return wall_z()[0] - LIP, g.Z1 - SKIRT_L - FLOOR_FRONT_GAP


def wall_z() -> tuple[float, float]:
    """Cradle wall's z range: its front face on the far plate's outer face."""
    z1 = g.Z0 - g.PLATE_T
    return z1 - WALL_T, z1


def inserts() -> list[tuple[float, float]]:
    """(x, z) of the cradle's inserts: under the far plate's two feet."""
    return [(x, z) for x, z in g.foot_holes() if z < 0]
