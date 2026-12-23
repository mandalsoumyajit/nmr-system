"""The printed base that holds the whole system: one source of truth for its geometry.

The base is a flat plate the parts stand on, in one line:

    AD3 -> Digilent BNC adapter -> AFE board  ~~ short coax loops ~~>  main probe board -> magnet

The AD3 plugs into the AFE through the BNC adapter with no cable, so nothing but the base keeps
the two headers from being the mounts.  The adapter's own BOM (``docs/discovery_bnc_sch.pdf``,
F3/F4 "8mm Foot Height") puts it on two 8 mm feet at its pass-through end with the AD3's header
carrying the other end: the AD3 and the adapter stand on one flat surface, and the AFE, whose
socket takes the adapter's pass-through header, then sits level with the adapter on 8 mm
standoffs.  So the plate's top face is the one datum: the AD3 stands on it in a cradle, the
adapter's feet stand on it, the AFE stands on it on M3 x 8 mm standoffs, the probe board on its
M2 x 15 mm standoffs and the magnet holder on its feet (which put the bore axis at the probe
coil's centre for exactly that 15 mm, ``magnet_holder/geometry.py``).

Printed in SLA resin (JLC3DP 9600), with JLC3DP's brass insert service for the M3 holes.

Base frame: X along the line, origin at the AFE's left edge (the AD3 socket edge); Y = -(the AFE's
KiCad y), so Y = 0 is the AFE's top edge (its W1/W2 and RF-to-probe side) and the AFE spans
Y = -92 .. 0; Z up from the plate's top face.

Every hole the boards and the holder need is READ from the committed board files and the
holder geometry, not copied here; what no file records is marked ASSUMED below, with the
measurement that would settle it.
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from magnet_holder import geometry as mh  # noqa: E402

KICAD = ROOT / "kicad"
AFE_PCB = KICAD / "NMR_AFE_Transceiver_Gradient" / "NMR_AFE_Transceiver_Gradient.kicad_pcb"
PROBE_PCB = KICAD / "NMR_Probe_Main" / "NMR_Probe_Main.kicad_pcb"
KICAD_ORIGIN = 100.0            # pcbgen's Layout puts a board's local (0, 0) at (100, 100) mm


# ============================================================================ board files
def _blocks(text: str, head: str) -> list[str]:
    """Every top-level s-expression block of the board that starts with ``(head``."""
    out, i = [], 0
    key = "(" + head
    while True:
        i = text.find(key, i)
        if i < 0:
            return out
        depth, j = 0, i
        while True:
            c = text[j]
            depth += (c == "(") - (c == ")")
            j += 1
            if depth == 0:
                break
        out.append(text[i:j])
        i = j


_AT = re.compile(r"\(at\s+(-?[\d.]+)\s+(-?[\d.]+)(?:\s+(-?[\d.]+))?\)")


@dataclass(frozen=True)
class Part:
    ref: str
    x: float            # board-local mm (KiCad x, y less the origin), KiCad y down
    y: float
    rot: float
    pads: tuple[tuple[str, float, float], ...]     # (number, board-local x, y)


def read_parts(pcb: Path) -> dict[str, Part]:
    text = pcb.read_text(encoding="utf-8")
    parts = {}
    for b in _blocks(text, "footprint "):
        m = re.search(r'\(property "Reference" "([^"]+)"', b)
        at = _AT.search(b)
        if not (m and at):
            continue
        x0, y0 = float(at.group(1)) - KICAD_ORIGIN, float(at.group(2)) - KICAD_ORIGIN
        rot = float(at.group(3) or 0.0)
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pads = []
        for p in _blocks(b, "pad "):
            n = re.match(r'\(pad "([^"]*)"', p).group(1)
            pa = _AT.search(p)
            px, py = float(pa.group(1)), float(pa.group(2))
            # KiCad (y down): a footprint turned by +rot maps its local (px, py) to
            # (px cos + py sin, -px sin + py cos)
            pads.append((n, x0 + px * c + py * s, y0 - px * s + py * c))
        parts[m.group(1)] = Part(m.group(1), x0, y0, rot, tuple(pads))
    return parts


def edge_bbox(pcb: Path) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) board-local of the Edge.Cuts outline."""
    text = pcb.read_text(encoding="utf-8")
    xs, ys = [], []
    for b in _blocks(text, "gr_"):
        if '"Edge.Cuts"' not in b:
            continue
        for m in re.finditer(r"\((?:start|end|mid|xy)\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b):
            xs.append(float(m.group(1)) - KICAD_ORIGIN)
            ys.append(float(m.group(2)) - KICAD_ORIGIN)
    return min(xs), min(ys), max(xs), max(ys)


AFE = read_parts(AFE_PCB)
PROBE = read_parts(PROBE_PCB)
AFE_BOX = edge_bbox(AFE_PCB)                    # (0, 0, 124, 92)
PROBE_BOX = edge_bbox(PROBE_PCB)                # (-14, -18, 82, 18): coil at (0, 0)
AFE_W, AFE_H = AFE_BOX[2] - AFE_BOX[0], AFE_BOX[3] - AFE_BOX[1]
AFE_T = 1.60                                    # NMR_AFE_Transceiver_Gradient: 1.60 mm 4-layer
PROBE_T = mh.BOARD_T                            # 0.80 mm


def afe_xy(x: float, y: float) -> tuple[float, float]:
    """AFE board-local -> base."""
    return x - AFE_BOX[0], -(y - AFE_BOX[1])


# ============================================================================ the AD3 chain
# AD3 case: Digilent datasheet, Physical Characteristics: 10.0 x 10.0 x 2.0 cm
AD3_L = AD3_W = 100.0
AD3_H = 20.0
AD3_CORNER_R = 12.0             # ASSUMED from the reference-manual photos (plan view); the cradle
                                # touches only the flat 76 mm of each side, so it does not matter
# The header is not on the case's centre line: in the reference manual's straight-on photo of
# the header face the slot's centre sits about 2.0 mm to the viewer's left of the case's.
# Looking at the header from the adapter (-X), the viewer's left is -Y.
AD3_HDR_OFFSET = 2.0            # ASSUMED (photo): measure the header's centre from the case side
AD3_CLEAR_Y = 1.0               # per side: the header, not the cradle, sets the AD3's Y
# The AD3 front face -> AFE left edge along X: the adapter (6.0 cm, Digilent) plus how far its
# two right-angle headers stand off its edges.  No drawing gives it, so the cradle lets the AD3
# slide over a range and a thumb screw at its back pushes it, and the adapter, into the AFE.
SPAN_NOM = 61.0                 # ASSUMED: 60 mm adapter + ~1 mm of header standoff
SPAN_RANGE = (56.0, 65.0)       # the push screw covers this
ADAPTER = 60.0                  # BNC adapter PCB, square (Digilent reference manual)
ADAPTER_PCB_T = 1.60            # ASSUMED (standard)
ADAPTER_FOOT_H = 8.0            # Digilent BOM, F3/F4: "8mm Foot Height"
# The AFE socket's pins and the adapter's pass-through pins are both right-angle parts on
# their boards' top faces, so the two boards are level when their bottoms are: the AFE stands
# where the adapter's feet put the adapter.
AFE_STANDOFF_H = ADAPTER_FOOT_H + ADAPTER_PCB_T - AFE_T      # 8.0: M3 x 8 mm standoffs
AD3_LIFT = 0.0                  # raise the cradle floor if the adapter's feet do not touch with the
                                # AD3 on the plate (the 8 mm feet were set for the AD2's case)

# The header's line is the AFE socket's: its pads' centre (base frame)
_sock = AFE["J_AD3_PLUG"]
Y_LINE = sum(afe_xy(px, py)[1] for _, px, py in _sock.pads) / len(_sock.pads)
AD3_Y = Y_LINE + AD3_HDR_OFFSET                # case centre: the header sits 2 mm to its -Y side
AD3_FRONT_NOM = -SPAN_NOM
AD3_FRONT_RANGE = (-SPAN_RANGE[1], -SPAN_RANGE[0])
ADAPTER_Y = Y_LINE                             # the adapter's two headers are on its centre line (ASSUMED)

# AD3 cradle: side walls along the case's flat sides, a push post behind its back face (between
# the USB-C socket and the 5 V jack, which the reference manual's back-face photo puts about 22 mm
# either side of the centre), and an open front for the adapter.
WALL_T, WALL_H = 3.0, 10.0
PUSH_GAP_MIN = 1.0              # post face to the AD3's back face at the far end of its travel
POST_W, POST_T, POST_H = 14.0, 8.0, 15.0
PUSH_Z = 9.0                    # screw axis: about mid-height of the 20 mm case
AD3_BACK_PLUGS_Y = (+22.3, -21.5)   # USB-C and the 5 V jack, from the AD3's centre (photo, ASSUMED)
POST_FRONT_X = AD3_FRONT_RANGE[0] - AD3_L - PUSH_GAP_MIN
WALLS_X = (POST_FRONT_X, AD3_FRONT_RANGE[0] - 5.0)


# ============================================================================ probe and magnet
GAP = 15.0                      # AFE right edge to the probe board's rear edge: room for the IDC
                                # plug and the screw-terminal wires to turn; the coax loops above
X_PROBE_REAR = AFE_W + GAP
X_C = X_PROBE_REAR + PROBE_BOX[2]              # coil centre = bore axis (probe x = 0)
RF_PAIRS = (("J_TX_P", "J_TX_P"), ("J_TX_N", "J_TX_N"), ("J_RX_IN", "J_RX"))   # AFE ref, probe ref


def probe_xy(x: float, y: float) -> tuple[float, float]:
    """Probe board-local (coil at 0, 0; +x toward its rear) -> base.  The probe faces the AFE
    with its rear, i.e. turned 180 degrees about Z: X = X_C - x, Y = Y_BORE + y."""
    return X_C - x, Y_BORE + y


# The probe sits across the line where its three RF SMAs (one row along its edge) face the AFE's
# three (one column along its right edge): the short coax loops run straight across the gap.
Y_BORE = (sum(afe_xy(AFE[a].x, AFE[a].y)[1] for a, _ in RF_PAIRS)
          - sum(PROBE[p].y for _, p in RF_PAIRS)) / len(RF_PAIRS)

PROBE_STANDOFF_H = mh.STANDOFF_H                # 15 mm: the holder's AXIS_HEIGHT assumes it
HOLDER_FOOT_W = 2 * mh.FOOT_HALF_W              # across the bore
HOLDER_X = (X_C - mh.Z_OPEN, X_C - mh.Z_FAR)    # holder frame z = probe frame x


def holder_holes() -> list[tuple[float, float]]:
    return [(X_C - hz, Y_BORE + hx) for hx, hz in mh.foot_holes()]


# ============================================================================ holes in the plate
@dataclass(frozen=True)
class Hole:
    name: str
    x: float
    y: float
    kind: str           # "m3_insert" | "m2_screw"


def holes() -> list[Hole]:
    out = []
    for ref in ("H1", "H2", "H3", "H4"):
        x, y = afe_xy(AFE[ref].x, AFE[ref].y)
        out.append(Hole(f"AFE {ref}", x, y, "m3_insert"))
    for ref in ("H1", "H2", "H3", "H4"):
        x, y = probe_xy(PROBE[ref].x, PROBE[ref].y)
        out.append(Hole(f"probe {ref}", x, y, "m2_screw"))
    for i, (x, y) in enumerate(holder_holes()):
        out.append(Hole(f"holder foot {i + 1}", x, y, "m3_insert"))
    return out


# M3: brass inserts that JLC3DP installs (https://jlc3dp.com/help/article/threaded-insert-service),
# type M3*4*5 (4.0 mm OD, 5.0 mm long): a 3.6 mm hole 7.0 mm deep, a 3.0 mm wall round it and a
# 14 x 14 mm flat with nothing engraved.  Brass, so nothing near the magnet is magnetic.
JLC_INSERT = "M3*4*5"
INSERT = {"m3_insert": (3.6, 7.0)}                      # hole diameter, depth
INSERT_CLEAR = {"m3_insert": 3.4}                       # on through the plate below the insert
INSERT_WALL = 3.0
INSERT_FLAT = 14.0
# M2: JLC has no M2 insert, so the probe board's female-female M2 x 15 standoffs take brass M2 x 12
# pan-head screws from a counterbore in the underside (9 mm of plate, 3 mm into the standoff)
M2_SCREW = {"clear_d": 2.4, "cbore_d": 4.6, "cbore_h": 3.0}
BOSS_D = {"m3_insert": INSERT["m3_insert"][0] + 2 * INSERT_WALL + 0.4, "m2_screw": 9.0}

# ============================================================================ the plate
# SLA resin warps where a section is thick or changes thickness, so the plate is a 3 mm skin on
# 3 mm ribs, open underneath: every wall about the same thickness.  12 mm deep, one 27.5 mm bay
# (skin and one rib) has I = 976 mm^4 against 786 mm^4 for the same width of the 7 mm solid plate
# it replaces (10 mm deep it would be 566).  The top face is still Z = 0.
PLATE_T = 12.0
SKIN = 3.0
RIB = 3.0                       # ribs, the rim round the edge and round the windows
RIB_PITCH = 28.0                # cross ribs (constant X) from the joint outward
POCKET_R = 1.5                  # pockets narrower than 2 x this are left solid; it rounds their corners
MARGIN = 3.0
CORNER_R = 5.0                  # every corner of the outline, the inside one included
X_START = POST_FRONT_X - POST_T - MARGIN
# past the holder's far feet: their inserts' 14 x 14 mm flats clear of the rounded corners
X_END = HOLDER_X[1] + MARGIN + 2.0 + CORNER_R
_ad3_y = (AD3_Y - AD3_W / 2 - AD3_CLEAR_Y - WALL_T, AD3_Y + AD3_W / 2 + AD3_CLEAR_Y + WALL_T)
# zone 1: AD3, adapter and AFE; zone 2: the probe and the magnet (narrower).  Both are wide enough
# for a full 14 x 14 mm flat round the AFE's and the holder's inserts (AFE H4 is 6.5 mm from the
# AFE's edge, the holder's feet 7.0 mm from theirs).
ZONE1 = (X_START, min(_ad3_y[0], -AFE_H) - MARGIN - 1.0, AFE_W + MARGIN, max(_ad3_y[1], 0.0) + MARGIN)
ZONE2 = (AFE_W, Y_BORE - HOLDER_FOOT_W / 2 - MARGIN - 1.5, X_END, Y_BORE + HOLDER_FOOT_W / 2 + MARGIN + 1.5)

# Ribs along X (constant Y): zone 1 in four equal bays, zone 2 in two (one rib on the bore axis)
def _bays(y0: float, y1: float, n: int) -> list[float]:
    """n + 1 rib centres from rim to rim (the first and last are the rims' inner edges)."""
    return [y0 + RIB + k * (y1 - y0 - 2 * RIB) / n for k in range(n + 1)]


RIBS_Y = {"zone1": _bays(ZONE1[1], ZONE1[3], 4)[1:-1], "zone2": _bays(ZONE2[1], ZONE2[3], 2)[1:-1]}

# Two tiles: the plate is 429 mm long.  A butt joint under the AFE, between its two pairs of holes,
# so the AFE board bridges it too: each tile ends in a 5 mm wall, the two walls are bolted together
# by an M3 x 16 screw and nut in each zone-1 bay, and two printed keys on tile A, in sockets in tile B,
# set the top faces flush.  The screws go through slots open to the underside, not holes: the bays are
# too short to feed a screw in along its own axis and hold a nut on its end.  With the base upside down,
# each screw is put together in the fingers (washer, screw, washer, nut a few turns on) and dropped in.
# The washers sit in shallow grooves in the walls, two cheeks in tile B keep the nut from turning, and a
# 2.5 mm hex key's short arm turns the socket head in tile A.
BED = (250.0, 210.0)            # still fits a Prusa MK4 / Core One class bed, if printed in FDM
X_SPLIT = (X_START + X_END) / 2
JOINT_WALL = 5.0
JOINT_GAP = 0.1                 # between the two end walls
_b = _bays(ZONE1[1], ZONE1[3], 4)
JOINT_BOLT_Y = tuple((a + b) / 2 for a, b in zip(_b, _b[1:]))    # one per bay
JOINT_BOLT_Z = -6.5             # a nut's corners clear the skin (-3.0) and the plate's underside
JOINT_BOLT = {"clear_d": 3.4, "head_d": 5.5, "head_h": 3.0, "l": 16.0}     # M3 x 16 socket head (DIN 912)
JOINT_WASHER = {"d": 7.0, "t": 0.5, "groove_w": 7.5, "groove_d": 0.8}      # M3 (DIN 125); a groove in each wall
JOINT_NUT = {"af": 5.5, "t": 2.4, "gap": 5.8, "cheek_t": 3.0, "cheek_l": 4.0}   # M3 (DIN 934) between two cheeks
JOINT_KEY_TOOL = {"af": 2.5, "short": 18.0, "long": 56.0}         # the 2.5 mm hex key (ISO 2936)
JOINT_KEY_Y = (RIBS_Y["zone1"][0], RIBS_Y["zone1"][2])           # where a rib backs each
JOINT_KEY = {"w": 8.0, "h": 3.0, "l": 3.0, "clear": 0.15}        # across Y, Z, X; socket clearance per side

# lightening windows where nothing stands (checked against every hole and the joint)
WINDOWS = [
    # inside the AD3's footprint over its whole travel, clear of its corner feet
    ("under the AD3", (AD3_FRONT_RANGE[1] - AD3_L + 15.0, AD3_Y - 35.0, AD3_FRONT_RANGE[0] - 15.0, AD3_Y + 35.0)),
    # its rim 10 mm clear of tile B's end wall: room for the joint nuts
    ("under the AFE", (X_SPLIT + JOINT_WALL + 10.0 + RIB, -AFE_H + 14.0, AFE_W - 16.0, -14.0)),
]
WINDOW_R = 8.0

# cross ribs: from each tile's end wall outward, every RIB_PITCH
RIBS_X = sorted([X_SPLIT - JOINT_WALL - RIB / 2 - k * RIB_PITCH for k in range(1, 8)
                 if X_SPLIT - JOINT_WALL - k * RIB_PITCH > X_START + MARGIN + RIB]
                + [X_SPLIT + JOINT_WALL + RIB / 2 + k * RIB_PITCH for k in range(1, 9)
                   if X_SPLIT + JOINT_WALL + k * RIB_PITCH < X_END - MARGIN - RIB]
                + [ZONE2[0] + RIB / 2])          # where zone 1 narrows to zone 2


def tile_ranges() -> dict[str, tuple[float, float]]:
    return {"A": (X_START, X_SPLIT + JOINT_KEY["l"]), "B": (X_SPLIT, X_END)}


# ============================================================================ cables
def pad_centre(parts: dict[str, Part], ref: str) -> tuple[float, float]:
    """Board-local centre of a part's pads (a connector's footprint origin is often pin 1)."""
    ps = parts[ref].pads
    return sum(p[1] for p in ps) / len(ps), sum(p[2] for p in ps) / len(ps)


def cable_report() -> list[dict]:
    """The probe-to-AFE runs: plan-view span and, for the coax, a loop length estimate."""
    out = []
    z_afe = AFE_STANDOFF_H + AFE_T
    z_probe = PROBE_STANDOFF_H + PROBE_T
    for a, p in RF_PAIRS + (("J_PROBE_CTRL", "J_AFE_CTRL"), ("J_GRAD_OUT", "J_GRAD_IN")):
        xa, ya = afe_xy(*pad_centre(AFE, a))
        xp, yp = probe_xy(*pad_centre(PROBE, p))
        span = math.hypot(xp - xa, yp - ya)
        row = {"afe": a, "probe": p, "afe_xy": (round(xa, 1), round(ya, 1)), "probe_xy": (round(xp, 1), round(yp, 1)),
               "span_mm": round(span, 1)}
        if (a, p) in RF_PAIRS:
            # two vertical SMAs: up out of each plug (~12 mm of plug and boot), an arch over the
            # span, and the difference in board heights
            row["loop_mm"] = round(2 * 12.0 + math.pi * span / 2 + abs(z_probe - z_afe), 0)
        out.append(row)
    return out


if __name__ == "__main__":
    print(f"Y_LINE {Y_LINE:.2f}  AD3_Y {AD3_Y:.2f}  Y_BORE {Y_BORE:.2f}  X_C {X_C:.2f}")
    print(f"plate X {X_START:.1f} .. {X_END:.1f} ({X_END - X_START:.1f} mm), zone1 {ZONE1}, zone2 {ZONE2}")
    print("tiles", {k: (round(a, 1), round(b, 1), round(b - a, 1)) for k, (a, b) in tile_ranges().items()})
    for h in holes():
        print(f"  {h.name:16s} {h.kind:10s} ({h.x:7.2f}, {h.y:7.2f})")
    for r in cable_report():
        print("  ", r)
