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
    kind: str           # "m3_insert" | "m2_insert"


def holes() -> list[Hole]:
    out = []
    for ref in ("H1", "H2", "H3", "H4"):
        x, y = afe_xy(AFE[ref].x, AFE[ref].y)
        out.append(Hole(f"AFE {ref}", x, y, "m3_insert"))
    for ref in ("H1", "H2", "H3", "H4"):
        x, y = probe_xy(PROBE[ref].x, PROBE[ref].y)
        out.append(Hole(f"probe {ref}", x, y, "m2_insert"))
    for i, (x, y) in enumerate(holder_holes()):
        out.append(Hole(f"holder foot {i + 1}", x, y, "m3_insert"))
    return out


# heat-set inserts (brass, so nothing near the magnet is magnetic): hole diameter, depth
INSERT = {"m3_insert": (4.0, 5.8), "m2_insert": (3.2, 4.2)}
INSERT_CLEAR = {"m3_insert": 3.4, "m2_insert": 2.4}     # on through the plate below the insert

# ============================================================================ the plate
PLATE_T = 7.0
MARGIN = 3.0
CORNER_R = 4.0
X_START = POST_FRONT_X - POST_T - MARGIN
X_END = HOLDER_X[1] + MARGIN + 2.0
_ad3_y = (AD3_Y - AD3_W / 2 - AD3_CLEAR_Y - WALL_T, AD3_Y + AD3_W / 2 + AD3_CLEAR_Y + WALL_T)
# zone 1: AD3, adapter and AFE; zone 2: the probe and the magnet (narrower)
ZONE1 = (X_START, min(_ad3_y[0], -AFE_H) - MARGIN, AFE_W + MARGIN, max(_ad3_y[1], 0.0) + MARGIN)
ZONE2 = (AFE_W, Y_BORE - HOLDER_FOOT_W / 2 - MARGIN - 1.0, X_END, Y_BORE + HOLDER_FOOT_W / 2 + MARGIN + 1.0)

# Two tiles, half-lapped: no common printer takes 420 mm.  The joint falls under the AFE, between
# its two pairs of holes, so the AFE board bridges it as well as the screws do.
BED = (250.0, 210.0)            # Prusa MK4 / Core One class; 256 x 256 printers take it too
LAP = 20.0
X_SPLIT = (X_START + X_END) / 2
LAP_SCREW_Y = (ZONE1[1] + 8.0, (ZONE1[1] + ZONE1[3]) / 2, ZONE1[3] - 8.0)
LAP_SCREW = {"clear_d": 3.4, "csk_d": 6.4, "nut_af": 5.7, "nut_t": 2.6}   # M3 countersunk + hex nut

# lightening windows where nothing stands (checked against every hole and the lap)
WINDOWS = [
    # inside the AD3's footprint over its whole travel, clear of its corner feet
    ("under the AD3", (AD3_FRONT_RANGE[1] - AD3_L + 15.0, AD3_Y - 35.0, AD3_FRONT_RANGE[0] - 15.0, AD3_Y + 35.0)),
    ("under the AFE", (X_SPLIT + LAP / 2 + 8.0, -AFE_H + 14.0, AFE_W - 16.0, -14.0)),
]
WINDOW_R = 5.0


def tile_ranges() -> dict[str, tuple[float, float]]:
    return {"A": (X_START, X_SPLIT + LAP / 2), "B": (X_SPLIT - LAP / 2, X_END)}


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
