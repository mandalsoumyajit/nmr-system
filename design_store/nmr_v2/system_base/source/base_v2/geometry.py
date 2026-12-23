"""The printed base for the v2 system: one source of truth for its geometry.

v1's line (base/geometry.py), with v2's parts on it:

    AD3 -> Digilent BNC adapter -> AFE v2  ~~ short cables ~~>  probe v2 -> rev-4 magnet  <- fan (across the bore)

Base frame as v1: X along the line, origin at the AFE's left edge; Y = -(the AFE's KiCad y); Z up from the
plate's top face, on which everything stands.  Hole positions are READ from the v2 board files and from
magnet_holder/geometry_rev4.py; what no file records is marked ASSUMED.

What differs from v1:
* the AFE is 134 x 186 mm, so the plate is FOUR tiles, none larger than about v1's: A (AD3, adapter, the AFE's
  upper left), B (the AFE's upper right, probe, magnet), C (the AFE's lower half) and D (the fan);
* heights are the parts v1 was built with: 10 mm standoffs under the AFE and the adapter, and the AD3 raised
  2 mm, here by two printed rails instead of rubber discs;
* the probe's main board is 0.6 mm thick, not the 0.8 mm the holder's 18 mm standoff figure assumes: its
  underside belongs 18.2 mm up.  Stock 15 mm standoffs on 3.2 mm printed pads put it there (the gradient stack
  has only 0.15 mm of room in the holder's slot);
* every joint takes v1's drop-in screws (base/geometry.py), and the fan stands on a slotted foot, off the
  magnet's tile and at least 50 mm from the holder.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from base import geometry as v1  # noqa: E402
from magnet_holder import geometry_rev4 as mh  # noqa: E402

AFE_PCB = v1.KICAD / "NMR_v2_AFE" / "NMR_v2_AFE.kicad_pcb"
PROBE_PCB = v1.KICAD / "NMR_v2_Probe_Main" / "NMR_v2_Probe_Main.kicad_pcb"
AFE, PROBE = v1.read_parts(AFE_PCB), v1.read_parts(PROBE_PCB)
AFE_BOX, PROBE_BOX = v1.edge_bbox(AFE_PCB), v1.edge_bbox(PROBE_PCB)
AFE_W, AFE_H = AFE_BOX[2] - AFE_BOX[0], AFE_BOX[3] - AFE_BOX[1]
AFE_T, PROBE_T = 1.60, 0.60                     # the boards' files


def afe_xy(x: float, y: float) -> tuple[float, float]:
    return x - AFE_BOX[0], -(y - AFE_BOX[1])


# ============================================================================ the AD3 chain (v1's, at the heights it was built with)
AD3_L, AD3_W, AD3_H, AD3_CORNER_R, AD3_CLEAR_Y = v1.AD3_L, v1.AD3_W, v1.AD3_H, v1.AD3_CORNER_R, v1.AD3_CLEAR_Y
ADAPTER = v1.ADAPTER
ADAPTER_FOOT_H = 10.0           # M3 x 10 standoffs in place of its 8 mm feet, as v1 was built
AFE_STANDOFF_H = ADAPTER_FOOT_H + v1.ADAPTER_PCB_T - AFE_T      # 10.0: M3 x 10+6
AD3_LIFT = 2.0                  # ... which raises the AD3 with them
Y_LINE = sum(afe_xy(px, py)[1] for _, px, py in AFE["J_AD3_PLUG"].pads) / len(AFE["J_AD3_PLUG"].pads)
AD3_Y, ADAPTER_Y = Y_LINE + v1.AD3_HDR_OFFSET, Y_LINE
AD3_FRONT_NOM, AD3_FRONT_RANGE = v1.AD3_FRONT_NOM, v1.AD3_FRONT_RANGE
WALL_T, WALL_H = v1.WALL_T, v1.WALL_H + AD3_LIFT
PUSH_GAP_MIN, POST_W, POST_T = v1.PUSH_GAP_MIN, v1.POST_W, v1.POST_T
POST_H, PUSH_Z = v1.POST_H + AD3_LIFT, v1.PUSH_Z + AD3_LIFT
POST_FRONT_X = AD3_FRONT_RANGE[0] - AD3_L - PUSH_GAP_MIN
WALLS_X = (POST_FRONT_X, AD3_FRONT_RANGE[0] - 5.0)
# the rails: under the band 2 to 14 mm in from the case's long sides, nearly its whole length
RAILS = [(AD3_FRONT_NOM - AD3_L + 2.0, AD3_Y + a, AD3_FRONT_NOM - 2.0, AD3_Y + b) for a, b in ((36.0, 48.0), (-48.0, -36.0))]

# ============================================================================ probe and magnet
GAP = v1.GAP
X_PROBE_REAR = AFE_W + GAP
X_C = X_PROBE_REAR + PROBE_BOX[2]               # the coil's centre: probe x = 0
RF_PAIRS = v1.RF_PAIRS
RUNS = RF_PAIRS + (("J_PROBE_CTRL", "J_AFE_CTRL"), ("J_GRAD_OUT", "J_GRAD"))
Y_BORE = sum(afe_xy(AFE[a].x, AFE[a].y)[1] - PROBE[p].y for a, p in RF_PAIRS) / len(RF_PAIRS)


def probe_xy(x: float, y: float) -> tuple[float, float]:
    """Probe board-local -> base: turned 180 degrees, its rear facing the AFE."""
    return X_C - x, Y_BORE + y


COIL_TOP = mh.g3.COIL_H / 2 + mh.g3.SOLDER      # the main board's coil face, below the bore axis
PROBE_UNDER = mh.AXIS_HEIGHT - COIL_TOP - PROBE_T       # 18.20: its underside, above the plate
PROBE_STANDOFF_H = 15.0                         # stock M2 x 15 (v1's)
PROBE_PAD_H = round(PROBE_UNDER - PROBE_STANDOFF_H, 3)  # 3.20: the printed pad under each
HOLDER_S = mh.S
HOLDER_X = (X_C - (mh.Z1 + mh.PLATE_T), X_C + (mh.Z1 + mh.PLATE_T))
LUG_Y = mh.S + mh.FOOT_W                        # the lugs' outer edge, from the bore axis


def holder_holes() -> list[tuple[float, float]]:
    """The four M3 screws through the end plates' lugs (holder z = probe x; the pattern is symmetric in x)."""
    return [(X_C - hz, Y_BORE - hx) for hx, hz in mh.foot_holes()]


# ============================================================================ the fan
# A 60 x 60 x 25 mm 12 V 4-wire fan.  ASSUMED: the usual 50 mm hole square and 4.3 mm holes; measure the fan first.
FAN = {"w": 60.0, "t": 25.0, "pitch": 50.0, "hole_d": 3.4, "bore_d": 57.0}
FAN_GAP_MIN = 50.0              # holder's x face to the fan: its motor has magnets and steel (nothing steel within 50 mm)
STAND = {"w": 64.0, "t": 4.0, "h": 65.0, "foot_l": 27.0, "foot_t": 4.0, "zc": 33.0, "gusset_t": 3.0, "gusset": 22.0}
STAND_SLOT = {"x": 10.0, "y0": 5.0, "y1": 22.0, "w": 3.4}        # screw centres, from the upright's front face
FAN_FACE_MAX = Y_BORE - HOLDER_S - FAN_GAP_MIN  # the upright's front face, at its nearest
FAN_ROWS = tuple(FAN_FACE_MAX + STAND_SLOT["y0"] - 16.0 * k for k in range(3))
FAN_FACE_MIN = FAN_ROWS[-1] - STAND_SLOT["y1"]
FAN_X = X_C


def fan_holes() -> list[tuple[float, float]]:
    return [(FAN_X + s * STAND_SLOT["x"], y) for y in FAN_ROWS for s in (-1, 1)]


# ============================================================================ holes in the plate
Hole = v1.Hole


def holes() -> list[Hole]:
    out = [Hole(f"AFE {r}", *afe_xy(AFE[r].x, AFE[r].y), "m3_insert") for r in ("H1", "H2", "H3", "H4")]
    out += [Hole(f"probe {r}", *probe_xy(PROBE[r].x, PROBE[r].y), "m2_screw") for r in ("H1", "H2", "H3", "H4", "H5")]
    out += [Hole(f"holder foot {i}", x, y, "m3_insert") for i, (x, y) in enumerate(holder_holes(), 1)]
    out += [Hole(f"fan {i}", x, y, "m3_insert") for i, (x, y) in enumerate(fan_holes(), 1)]
    return out


JLC_INSERT, INSERT, INSERT_CLEAR = v1.JLC_INSERT, v1.INSERT, v1.INSERT_CLEAR
INSERT_WALL, INSERT_FLAT, BOSS_D = v1.INSERT_WALL, v1.INSERT_FLAT, v1.BOSS_D
# M2 x 12 pan heads, as v1: 9 mm of plate and pad above the counterbore, 3 mm into the standoff
M2_SCREW = {**v1.M2_SCREW, "cbore_h": v1.M2_SCREW["cbore_h"] + PROBE_PAD_H}

# ============================================================================ the plate: v1's skin and ribs
PLATE_T, SKIN, RIB, RIB_PITCH, POCKET_R, CORNER_R = v1.PLATE_T, v1.SKIN, v1.RIB, v1.RIB_PITCH, v1.POCKET_R, v1.CORNER_R
WINDOW_R, JOINT_WALL, JOINT_GAP, JOINT_BOLT_Z = v1.WINDOW_R, v1.JOINT_WALL, v1.JOINT_GAP, v1.JOINT_BOLT_Z
JOINT_BOLT, JOINT_WASHER, JOINT_NUT, JOINT_KEY, JOINT_KEY_TOOL = (v1.JOINT_BOLT, v1.JOINT_WASHER, v1.JOINT_NUT, v1.JOINT_KEY,
                                                               v1.JOINT_KEY_TOOL)
BED = v1.BED
EDGE = 5.0                                      # the AFE's edge to the plate's: H3's flat clears a rounded corner
_half = AD3_W / 2 + AD3_CLEAR_Y + WALL_T
X_START = POST_FRONT_X - POST_T - v1.MARGIN
X_END = X_C + max(hz for _, hz in mh.foot_holes()) + INSERT_FLAT / 2 + 3.0
Y_TOP_AD3, Y_TOP = AD3_Y + _half + v1.MARGIN, EDGE
X_STEP = AD3_FRONT_NOM + 6.0                     # where the plate narrows past the AD3's cradle
Y_BOT = -AFE_H - EDGE
X_SPLIT = 62.0                                  # A | B, under the AFE
Y_SPLIT = round(AD3_Y - _half) - 3.0            # A, B | C, D: under the AFE, clear of the cradle's wall
X_C_TILE = (-EDGE, AFE_W + EDGE)
X_D_TILE = (X_C - (X_END - X_C), X_END)
_h = JOINT_GAP / 2
TILES = {                                       # each tile's plan, as rectangles
    "A": [(X_START, Y_SPLIT + _h, X_STEP, Y_TOP_AD3), (X_START, Y_SPLIT + _h, X_SPLIT - _h, Y_TOP)],
    "B": [(X_SPLIT + _h, Y_SPLIT + _h, X_END, Y_TOP)],
    "C": [(X_C_TILE[0], Y_BOT, X_C_TILE[1], Y_SPLIT - _h)],
    "D": [(X_D_TILE[0], Y_BOT, X_D_TILE[1], Y_SPLIT - _h)],
}

# ribs: across X every 28 mm from the A | B joint, as v1; along X three bays in each half
_left = [X_SPLIT - JOINT_WALL - RIB / 2 - k * RIB_PITCH for k in range(1, 9)]
_right = [X_SPLIT + JOINT_WALL + RIB / 2 + k * RIB_PITCH for k in range(1, 10)]
_ya, _yc = v1._bays(Y_SPLIT, Y_TOP, 3), v1._bays(Y_BOT, Y_SPLIT, 3)
# (at the fan's tile, through its inserts' bosses, so that the joint's screws have the bays outside them)
_fan = [FAN_X - STAND_SLOT["x"], FAN_X + STAND_SLOT["x"]]
RIBS_X = {"A": [x for x in _left if x > X_START + 6], "B": [x for x in _right if x < X_D_TILE[0] + 1] + _fan,
          "C": [_left[0], X_SPLIT, _right[0], _right[1]], "D": _fan}
RIBS_Y = {"A": _ya[1:-1] + [Y_TOP - RIB / 2], "B": _ya[1:-1], "C": _yc[1:-1], "D": _yc[1:-1]}


@dataclass(frozen=True)
class Joint:
    """A butt joint: ``lo``'s end wall (screw heads, printed keys) against ``hi``'s (nuts, sockets)."""
    lo: str
    hi: str
    axis: str                   # the screws' direction, lo -> hi: "x" or "y"
    at: float
    bolts: tuple[float, ...]    # along the joint
    keys: tuple[float, ...]     # where ribs back them


_mid = lambda a, b: round((a + b) / 2, 2)  # noqa: E731
JOINTS = [
    Joint("A", "B", "x", X_SPLIT, tuple(_mid(a, b) for a, b in zip(_ya, _ya[1:])), tuple(_ya[1:-1])),
    Joint("C", "A", "y", Y_SPLIT, (_mid(_left[1], _left[0]), _mid(_left[0], X_SPLIT - JOINT_WALL)), (_left[0],)),
    Joint("C", "B", "y", Y_SPLIT, (_mid(X_SPLIT + JOINT_WALL, _right[0]), _mid(_right[0], _right[1])), (_right[0],)),
    Joint("D", "B", "y", Y_SPLIT, (_mid(X_D_TILE[0] + RIB, _fan[0] - 5.1), _mid(_fan[1] + 5.1, X_END - RIB)), tuple(_fan)),
]
WINDOWS = {
    "A": [(AD3_FRONT_RANGE[1] - AD3_L + 15.0, AD3_Y - 32.0, AD3_FRONT_RANGE[0] - 15.0, AD3_Y + 32.0)],
    "B": [(X_SPLIT + JOINT_WALL + 13.0, Y_SPLIT + JOINT_WALL + 13.0, AFE_W - 16.0, -14.0), (178.0, -60.0, 202.0, -14.0)],
    "C": [(16.0, -AFE_H + 14.0, AFE_W - 16.0, Y_SPLIT - JOINT_WALL - 27.0)],
    "D": [],
}


def tile_of(x: float, y: float) -> str:
    return next(t for t, rs in TILES.items() if any(a <= x <= c and b <= y <= d for a, b, c, d in rs))


def cable_report() -> list[dict]:
    out, dz = [], (PROBE_UNDER + PROBE_T) - (AFE_STANDOFF_H + AFE_T)
    for a, p in RUNS:
        xa, ya = afe_xy(*v1.pad_centre(AFE, a))
        xp, yp = probe_xy(*v1.pad_centre(PROBE, p))
        row = {"afe": a, "probe": p, "span_mm": round(math.hypot(xp - xa, yp - ya), 1), "across_mm": round(yp - ya, 2)}
        if (a, p) in RF_PAIRS:
            row["loop_mm"] = round(24.0 + math.pi * row["span_mm"] / 2 + abs(dz))
        out.append(row)
    return out


if __name__ == "__main__":
    print(f"Y_BORE {Y_BORE:.2f}  X_C {X_C:.2f}  probe underside {PROBE_UNDER:.2f} = {PROBE_STANDOFF_H:.0f} + pad {PROBE_PAD_H}")
    print(f"fan to holder {FAN_GAP_MIN:.0f} .. {Y_BORE - HOLDER_S - FAN_FACE_MIN:.0f} mm; Y splits {Y_SPLIT}, bottom {Y_BOT}, stand's fan back "
          f"{FAN_FACE_MIN - STAND['t'] - FAN['t']:.1f}")
    for t, rs in TILES.items():
        print(t, [tuple(round(v, 1) for v in r) for r in rs])
    for j in JOINTS:
        print(j)
    for h in holes():
        print(f"  {h.name:14s} {h.kind:10s} ({h.x:7.2f}, {h.y:7.2f}) {tile_of(h.x, h.y)}")
    print(*cable_report(), sep="\n")
