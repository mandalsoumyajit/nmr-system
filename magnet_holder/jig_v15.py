"""The jig that fills the v1.5 holder: an insertion guide, eight keeper pins and a push rod.  Numbers and CAD.

    python magnet_holder/jig_v15.py            writes magnet_holder/out/v15_jig_guide.* and v15_jig_rod.*

HOW IT IS USED.  The empty holder stands on its far face on a wooden or plastic bench, open end up; no cradle is
needed.  The guide screws onto its four ears with brass M3 x 10 screws and a plug centres it in the bore.  Each
bar drops into its channel 5 to 6 cm above the pockets, where the bars below pull it sideways with under 0.4 N
(results/magnet_v15.json), and is pushed straight down with the rod against up to 15 N.  Then, with the rod still
holding it down, a 1/8" brass pin goes through the guide just above the holder's face, because a later bar can
push a seated one back out with up to 2.5 N.  When all eight are in: tighten the set screws, pull the pins, take
the guide off, screw the cover on.

DETAILS
* Channels are 6.75 mm square, set so that a bar comes down 0.15 to 0.2 mm clear of its pocket's datum walls (over
  the pocket's 0.5 mm lead-in) and is pulled onto them by the field once it is in.
* Pins run along x for the +-x bars and along y for the rest, PIN_OFF off the channel's centre, so that the rod's
  tip, which is cut away on that side, can hold the bar down while the pin slides in under it.  A diagonal bar's
  pin stops short of the next channel.
* The loading end's flange carries an arrow beside every channel, along that bar's magnetisation (S to N), and is
  cut away over the four screws so that a driver reaches them.
* The rod need not be printed: a stock strip (STRIPS) held against the channel's wall opposite the pin does the same.
  A line marked STRIP_MARK from its end is level with the guide's top when a bar is home.
Brass, nylon and wood only: no steel near a loaded holder.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry_v15 as g  # noqa: E402

GUIDE_L = 56.0                  # above the holder's face: more than a bar, so it is guided before it feels the ring
FLARE_T = 5.0                   # the plate that sits on the holder's face
PLUG_L, PLUG_CLEAR = 5.0, 0.2   # into the bore, per side
CORE_R = 5.0                    # the guide is hollow round the axis
CHANNEL_W, DATUM_GAP_AX, DATUM_GAP_DG = 6.75, 0.20, 0.15
TOP_LEAD = 0.6                  # chamfer of each channel's mouth
FLANGE_T, FLANGE_OUT, FLANGE_X_HALF = 3.0, 8.0, 9.5
KEY_D = 6.6                     # clear over each screw, all the way up
SCREW_D, SCREW_HEAD_D, SCREW_HEAD_H, SCREW_L = 3.4, 5.6, 2.4, 10.0     # brass M3 x 10 pan head
ARROW_L = 5.5

PIN_D, PIN_HOLE_D, PIN_OFF = 3.175, 3.4, 1.5
Z_PIN = g.Z_OPEN + PIN_HOLE_D / 2     # in grooves open to the holder's face: no thin wall under them
PIN_PAST = 2.5                  # into the core, where nothing is behind it
PIN_KEEP = 1.0                  # else this short of the next channel
PIN_OUT = 12.0                  # sticks out of the guide, to pull

ROD_W, LUG_L, LUG_GAP = 5.8, 7.0, 0.4
ROD_L = GUIDE_L + g.OPEN_LIP + 4.0      # its head stays 4 mm off the guide when a bar is home
STRIP_MARK = GUIDE_L + g.OPEN_LIP
HEAD_D, HEAD_H = 18.0, 10.0
STRIPS = ((3 / 32 * 25.4, 6.35), (3.0, 6.0))      # stock brass or aluminium strip that does the rod's work (thickness, width)
ORDER = ("+x", "-x", "+y", "-y", "+x+y", "-x-y", "-x+y", "+x-y")       # model_v15_magnet.py's


def channel(k: int) -> tuple[float, float, float, float]:
    """(x0, x1, y0, y1) of bar k's channel."""
    w, h = CHANNEL_W, CHANNEL_W / 2
    if k % 2 == 0:
        ang = math.radians(45 * k)
        ux, uy = round(math.cos(ang)), round(math.sin(ang))
        if k in g.OUTER_SEAT:
            r1 = g.FLOOR_OUT_R - DATUM_GAP_AX
            r0 = r1 - w
        else:
            r0 = g.FLOOR_R + DATUM_GAP_AX
            r1 = r0 + w
        xs = sorted((ux * r0, ux * r1)) if ux else [-h, h]
        ys = sorted((uy * r0, uy * r1)) if uy else [-h, h]
        return (*xs, *ys)
    b = g.bar(k)
    sx, sy = math.copysign(1, b.cx), math.copysign(1, b.cy)
    xi, yo = g.D_DG - g.BAR_W / 2 + DATUM_GAP_DG, g.D_DG + g.BAR_W / 2 - DATUM_GAP_DG
    return (*sorted((sx * xi, sx * (xi + w))), *sorted((sy * yo, sy * (yo - w))))


@dataclass(frozen=True)
class Pin:
    k: int
    axis: str                   # "x" or "y"
    s: float                    # the side it comes in from
    at: float                   # its fixed coordinate across that axis
    r_in: float                 # its blind end's distance from the axis
    r_out: float                # the guide's face


def pins() -> list[Pin]:
    out = []
    for k in range(8):
        x0, x1, y0, y1 = channel(k)
        if k in (0, 4):
            out.append(Pin(k, "x", 1.0 if k == 0 else -1.0, PIN_OFF, min(abs(x0), abs(x1)) - PIN_PAST, g.S_X))
            continue
        s = 1.0 if y0 + y1 > 0 else -1.0
        r = min(abs(y0), abs(y1)) - PIN_PAST
        if k % 2:
            r = max(r, channel(0)[3] + PIN_KEEP)
        at = 0.0 if k % 2 == 0 else (x0 + x1) / 2
        off = PIN_OFF * (1.0 if k % 2 == 0 else math.copysign(1, at))
        out.append(Pin(k, "y", s, at + off, r, g.S_Y))
    return out


def rod_turn(k: int) -> float:
    """Degrees to turn the rod (its cut-away side toward its own +y) so that side faces the pin."""
    p = pins()[k]
    if p.axis == "x":
        return 0.0
    x0, x1, _, _ = channel(k)
    return -90.0 if p.at > (x0 + x1) / 2 else 90.0


# ------------------------------------------------------------------------------------------------ CAD
def pin_solid(k: int, d: float, extra: float = 0.0):
    from magnet_holder.build_holder_rev4 import hole
    p = pins()[k]
    length = p.r_out + extra - p.r_in
    if p.axis == "x":
        return hole(p.s * p.r_in, p.at, Z_PIN, p.s, 0, 0, d, length)
    return hole(p.at, p.s * p.r_in, Z_PIN, 0, p.s, 0, d, length)


def pin_groove(k: int):
    """From the pin's axis down through the guide's lower face."""
    from build123d import Align, Box, Pos
    p = pins()[k]
    length, mid = p.r_out + 1.0 - p.r_in, p.s * (p.r_out + 1.0 + p.r_in) / 2
    x, y, wx, wy = (mid, p.at, length, PIN_HOLE_D) if p.axis == "x" else (p.at, mid, PIN_HOLE_D, length)
    return Pos(x, y, Z_PIN) * Box(wx, wy, PIN_HOLE_D, align=(Align.CENTER, Align.CENTER, Align.MAX))


def arrow_at(k: int) -> tuple[float, float]:
    """Where bar k's arrow sits on the flange."""
    x0, x1, y0, y1 = channel(k)
    out = FLANGE_OUT / 2 + 0.3
    if k in (0, 4):
        return math.copysign(g.S_X + out, x0 + x1), 0.0
    return (x0 + x1) / 2, math.copysign(g.S_Y + out, y0 + y1)


def build_guide(engraved: bool = True):
    from build123d import Circle, Cylinder, Plane, Pos, Rectangle, RectangleRounded, extrude, loft
    from magnet_holder.build_holder_rev4 import arrow
    from tools.engraving import closed
    from magnet_holder.build_holder_v15 import bore_profile, body_face, ear_face
    z0, z1 = g.Z_OPEN, g.Z_OPEN + GUIDE_L
    s = Pos(0, 0, z0) * extrude(body_face() + ear_face(), FLARE_T)
    s += Pos(0, 0, z0) * extrude(RectangleRounded(2 * g.S_X, 2 * g.S_Y, 2.0), GUIDE_L)
    flange = RectangleRounded(2 * g.S_X, 2 * (g.S_Y + FLANGE_OUT), 2.0) + RectangleRounded(2 * (g.S_X + FLANGE_OUT), 2 * FLANGE_X_HALF, 2.0)
    s += Pos(0, 0, z1 - FLANGE_T) * extrude(flange, FLANGE_T)
    plug = bore_profile(-PLUG_CLEAR)
    s += Pos(0, 0, z0 - PLUG_L) * extrude(plug, PLUG_L + 0.5)
    s -= loft([Plane.XY.offset(z0 - PLUG_L - 0.01) * Circle(30), Plane.XY.offset(z0 - PLUG_L + 1.0) * Circle(30)]) - \
        loft([Plane.XY.offset(z0 - PLUG_L - 0.01) * bore_profile(-PLUG_CLEAR - 1.0), Plane.XY.offset(z0 - PLUG_L + 1.0) * bore_profile(-PLUG_CLEAR)])
    s -= Pos(0, 0, z0 + 2.0) * extrude(Circle(CORE_R), GUIDE_L)
    s -= Pos(0, 0, z0 - PLUG_L - 1) * Cylinder(2.0, 2 * (PLUG_L + 4))              # lets the powder and the air out
    for k in range(8):
        x0, x1, y0, y1 = channel(k)
        c = Pos((x0 + x1) / 2, (y0 + y1) / 2)
        s -= c * Pos(0, 0, z0 - 1) * extrude(Rectangle(CHANNEL_W, CHANNEL_W), GUIDE_L + 2)
        s -= c * loft([Plane.XY.offset(z1 - TOP_LEAD) * Rectangle(CHANNEL_W, CHANNEL_W),
                       Plane.XY.offset(z1 + 0.01) * Rectangle(CHANNEL_W + 2 * TOP_LEAD, CHANNEL_W + 2 * TOP_LEAD)])
        s -= pin_solid(k, PIN_HOLE_D, extra=1.0) + pin_groove(k)
        if engraved:
            b = g.bar(k)
            ax, ay = arrow_at(k)
            s -= Pos(0, 0, z1 - 1.0) * extrude(closed(arrow(ax, ay, b.mx, b.my, ARROW_L, shaft=1.0, head_w=2.8, head_l=2.2)), 1.01)
    for x, y in g.ears():
        s -= Pos(x, y, z0 + FLARE_T / 2) * Cylinder(SCREW_D / 2, FLARE_T + 2)
    return s


def build_rod():
    """The rod, its tip at z = 0: the tip is cut away over its +y half to pass a pin."""
    from build123d import Align, Box, Cylinder, Pos
    low = (Align.CENTER, Align.CENTER, Align.MIN)
    r = Box(ROD_W, ROD_W, ROD_L, align=low) + Pos(0, 0, ROD_L) * Cylinder(HEAD_D / 2, HEAD_H, align=low)
    y_cut = PIN_OFF - PIN_D / 2 - LUG_GAP
    return r - Pos(0, y_cut, -1) * Box(20, 20, LUG_L + 1, align=(Align.CENTER, Align.MIN, Align.MIN))


def main() -> None:
    from magnet_holder.build_holder_v15 import export
    export({"v15_jig_guide": build_guide(), "v15_jig_rod": build_rod()})


if __name__ == "__main__":
    main()
