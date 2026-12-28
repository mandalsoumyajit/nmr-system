"""Layout of the AFE v2 (NMR_v2_AFE, afe_v2_schematic.py): placement and routing, on six layers.

    "%ProgramFiles%\\KiCad\\10.0\\bin\\python.exe" generate_kicad_v2.py afe --afe-pcb

Frame: as v1's AFE (pcbgen/afe_board.py), origin at the board's top-left corner, x to the right
(toward the probe), y down, mm.  134 mm wide like v1, so the AD3 -> AFE -> probe line keeps v1's
length; 186 mm tall, sized from the parts: their courtyards cover 7,760 mm2, and at 31 % of the
board they are a little sparser than v1's 35 %, which routed on four layers with planes inside.

* The probe end (right edge) mirrors the v2 probe's rear window, read from its board file: RX, TX+
  and TX- SMAs, the control IDC, the Micro-Fit to J_GRAD.  AFE y = -Y_BORE - probe y, as
  base/geometry.probe_xy has it, with v1's Y_BORE until the v2 base plate sets its own.
* The AD3 end (left edge) is v1's: the 2x15 socket at v1's place, so the adapter and the cradle
  still fit.
* Two ground domains as v1, split by a 2 mm moat no copper crosses: GND_AFE, the RF block at the
  top right (RX along the top, since the probe puts RX above TX; TX below it; the battery and
  LT3042s), and GND_AD3, everything else: the AD3's analog interface and the W2 front end in the
  left column's top, the controller below them, and the gradients in the bottom right (the carrier
  guard and SAFE, then a row per channel, loop on the left and power stage on the right toward
  J_GRAD_OUT, then the gradient supply and the test points along the bottom).
  The isolators span the moat: T_TX_ISO, T_RX_ISO, U_ISO.

Placement: each block's ICs and connectors are placed by hand (ANCHORS); every other part is put
by place_rest() at the nearest free spot to the pads it connects to, inside its block's region,
a decoupler beside its IC's supply pin.

Routing (route_board), on six layers: F.Cu, In1 ground, In2 and In3 signal (ground in the RF block),
In4 the rails as islands, B.Cu.  In order, each step taking the room before the next:
* the fine-pitch ICs' pins each to a via (fan_escape: the RP2354A, the DAC, the ADC, the watchdog...);
* the gradient current paths at 1.2 mm (route_power);
* every rail pad to its plane, and the escape vias: a via at each pad inside a module of a net that
  leaves it (escape_vias), so the module's own routing cannot wall it in;
* the supply pads off their rail's island joined to their rail (stray());
* each module's own nets inside its own box (split_modules, Layout.route_all(window=...)), then the
  nets between modules, first in a corridor round each net's pads, then across the board;
* the pours checked for islands (Layout.secure_pours), the vias the routing did not use taken out.
"""

from __future__ import annotations

import json
import math
import pathlib
import subprocess

import pcbnew

import generate_kicad_projects as gk
from pcbgen.layout import Layout

ROOT = pathlib.Path(__file__).resolve().parent
PROBE_PCB = ROOT / "kicad" / "NMR_v2_Probe_Main" / "NMR_v2_Probe_Main.kicad_pcb"
W, H = 134.0, 186.0
XM, YM, MOAT = 46.0, 67.0, 2.0          # moat centre lines: x = XM for y < YM, y = YM for x > XM
OUTLINE = [(0.0, 0.0), (W, 0.0), (W, H), (0.0, H)]
SMA_INSET = 4.6                         # as v1 and the probe: a vertical SMA's legs clear the edge
GAP = 0.5                               # between courtyards, for the router


MATES = {"J_PROBE_CTRL": "J_AFE_CTRL", "J_GRAD_OUT": "J_GRAD"}     # AFE header -> the probe's


def probe_interface() -> tuple[dict[str, tuple[float, float]], dict[str, dict[str, tuple[float, float]]]]:
    """The probe's interface parts, courtyard centres mapped to the AFE (x in from its right edge,
    y), and the two headers' pads mapped the same way (x as the probe's x, which only the pad-to-pad
    offsets use)."""
    from base import geometry as bg
    b = pcbnew.LoadBoard(str(PROBE_PCB))
    out, pads = {}, {}
    for fp in b.GetFootprints():
        r = fp.GetReference()
        if r in ("J_RX", "J_TX_P", "J_TX_N", "J_AFE_CTRL", "J_GRAD"):
            c = fp.GetCourtyard(pcbnew.F_CrtYd).BBox().Centre()
            px, py = pcbnew.ToMM(c.x) - 100.0, pcbnew.ToMM(c.y) - 100.0
            out[r] = (122.0 - px, -bg.Y_BORE - py)          # probe_v2_boards.X_END = 122
            pads[r] = {q.GetNumber(): (pcbnew.ToMM(q.GetPosition().x) - 100.0, pcbnew.ToMM(q.GetPosition().y) - 100.0)
                       for q in fp.Pads() if q.GetNumber()}
    return out, pads


def mate(L: Layout, ref: str, probe_pads: dict[str, tuple[float, float]], x: float, y: float) -> float:
    """Turn an interface header so that each pin lies where a straight cable puts it: the probe's
    header translated across the gap in the base frame (the probe is turned 180 degrees, so its
    pad at probe (px, py) needs one at AFE (c - px, -Y_BORE - py)).  Returns the worst miss, mm."""
    best = None
    for rot in (0, 90, 180, 270):
        _move(L, ref, x, y, rot)
        ax = {n: L.pad_xy(ref, n) for n in probe_pads}
        cx = sum(ax[n][0] + probe_pads[n][0] for n in ax) / len(ax)
        cy = sum(ax[n][1] + probe_pads[n][1] for n in ax) / len(ax)
        miss = max(max(abs(ax[n][0] + probe_pads[n][0] - cx), abs(ax[n][1] + probe_pads[n][1] - cy)) for n in ax)
        if best is None or miss < best[0]:
            best = (miss, rot)
    _fresh(L, ref, x, y, best[1])
    return best[0]


# ---------------------------------------------------------------------------- regions
AFE_R = (XM + MOAT / 2 + 0.4, 0.6, W - 0.6, YM - MOAT / 2 - 0.4)
AD3_TOP = (0.6, 0.6, XM - MOAT / 2 - 0.4, 56.0)
W2_FE = (0.6, 56.0, XM - MOAT / 2 - 0.4, 72.0)
X_CTL, X_GRAD = 43.4, 47.4                              # the channel between controller and gradients
MCU = (0.6, 72.0, X_CTL, 108.0)
SETP = (0.6, 108.0, X_CTL, 132.0)
THERM = (0.6, 132.0, X_CTL, 156.0)
SUPPLY = (0.6, 156.0, X_CTL, H - 0.6)
CARRIER = (X_GRAD, YM + MOAT / 2 + 0.4, 112.0, 84.5)
X_STAGE_END = 128.0                                     # x 128-133.4: the outputs' channel up the right edge
ROWS = {"Z": 84.5, "X": 113.0, "Y": 141.5}               # each channel's row, 28.5 tall
ROW_H = 28.5
X_SPLIT = 88.0                                           # loop (left) | power stage (right)
TPS = (X_GRAD, 170.0, 94.0, H - 0.6)
GSUP = (94.0, 170.0, W - 0.6, H - 0.6)
HEATER = (112.0, 78.0, X_STAGE_END - 0.5, 84.5)          # under J_GRAD_OUT, where the heater leaves

SHEET_REGION = {
    "1_Controller_RP2354A": MCU, "2_Controller_Supplies": SUPPLY, "3_Gradient_Setpoints_And_Gates": SETP,
    "4_Thermostat": THERM, "5_AD3_Controller_Lines": AD3_TOP, "6_Controller_Test_Points": TPS,
    "7_Gradient_Supply": GSUP, "8_Gradient_Carrier_And_Safety": CARRIER,
    "15_Isolated_THS3092_BTL_RF_Transmitter": AFE_R, "16_RF_Receiver_16p50MHz": AFE_R,
    "17_AFE_Battery_LT3042_And_ISO7740": AFE_R, "18_AD3_Analog_Interface_Matched_50R": AD3_TOP,
}
for _k, _c in enumerate("ZXY"):
    _y = ROWS[_c]
    SHEET_REGION[f"{9 + 2 * _k}_G{_c}_Power_Stage"] = (X_SPLIT, _y, X_STAGE_END, _y + ROW_H)
    SHEET_REGION[f"{10 + 2 * _k}_G{_c}_Loop_And_Gates"] = (X_GRAD, _y, X_SPLIT, _y + ROW_H)
# parts placed outside their sheet's region: the W2 front end beside its SMA, the isolators' AD3 sides
REF_REGION = {**{r: W2_FE for r in ("R_W2T", "C_W2", "R_W2B", "R_TRI", "R_GZ", "C_GZ1", "C_GZ2", "C_CAR")},
              "C_ISO_D1": AD3_TOP, "R_CH1_TERM": AD3_TOP,
              **{r: HEATER for r in ("Q_HTR", "F_HTR", "R_HG", "R_HGP")},
              **{r: MCU for r in ("R_V12A", "R_V12B", "C_V12")},         # the 12 V monitor, at the ADC pin
              **{f"TP_G{c}_{f}": (X_GRAD, ROWS[c], X_SPLIT, ROWS[c] + ROW_H) for c in "ZXY"
                 for f in ("SET", "EN", "CLAMP", "IMON", "VS", "U")},
              **{f"TP_{n}": CARRIER for n in ("GRAD_ZERO", "TRI", "CARRIER_OK", "GRAD_TRIP_OK", "GRAD_SAFE")}}


def anchors(pi: dict[str, tuple[float, float]]) -> dict[str, tuple]:
    """(x, y, rot, centred) of each hand-placed part.  centred: the courtyard centre at (x, y),
    else the footprint origin (the SMAs' centre pin, the terminals' pin 1, as v1 places them)."""
    a = {
        # --- the probe end
        "J_RX_IN": (W - SMA_INSET, pi["J_RX"][1], 0, False),
        "J_TX_P": (W - SMA_INSET, pi["J_TX_P"][1], 0, False),
        "J_TX_N": (W - SMA_INSET, pi["J_TX_N"][1], 0, False),
        "J_PROBE_CTRL": (W - pi["J_AFE_CTRL"][0], pi["J_AFE_CTRL"][1], 0, True),      # turned by mate()
        "J_GRAD_OUT": (W - pi["J_GRAD"][0], pi["J_GRAD"][1], 0, True),
        # --- the isolators across the moat (v1's orientations)
        "T_RX_ISO": (XM, 22.0, 180, True), "T_TX_ISO": (XM, 42.0, 0, True), "U_ISO": (XM, 57.0, 0, True),
        # --- RF: the receiver along the top, right to left (v1's relative placement, moved up)
        "C_RX_IN": (123.0, pi["J_RX"][1], 0, True), "U_LNA": (117.0, 24.0, 0, True),
        "C_LNA_OUT": (110.5, 24.0, 0, True), "L_BIAS": (114.0, 17.5, 0, True), "R_BIAS": (108.5, 17.0, 90, True),
        "C_LNA_DEC": (104.5, 17.5, 90, True),
        "C_RXF1": (111.75, 9.0, 90, True), "L_RXF1": (116.0, 9.0, 0, True), "C_RXF12": (108.95, 9.0, 0, True),
        "L_RXF2": (104.5, 9.0, 90, True), "C_RXF2": (101.0, 9.0, 90, True), "C_RXF_DC": (103.0, 13.3, 0, True),
        "C_RX_T2": (55.0, 22.0, 0, True), "R_VREF1": (70.5, 27.0, 90, True), "R_VREF2": (70.5, 31.0, 90, True),
        "C_VREF": (67.2, 29.0, 90, True),
        "R_SET": (83.5, 10.0, 90, True), "C_SET": (80.5, 10.0, 90, True), "C_LDO_OUT": (92.5, 10.0, 90, True),
        "R_SET_5V": (95.5, 58.0, 90, True), "C_SET_5V": (95.5, 62.5, 90, True), "C_5V_OUT": (104.5, 58.0, 90, True),
        # --- RF: the transmitter below it (v1's relative placement, moved down), its diodes at the SMAs
        "U_TX": (62.0, 44.0, 0, True), "R_TX_F1": (56.5, 39.5, 0, True), "R_TX_G1": (56.5, 48.5, 0, True),
        "R_TX_F2": (67.5, 39.5, 0, True), "R_TX_G2": (67.5, 48.5, 0, True), "R_ISO_P": (70.4, 43.4, 90, True),
        "R_ISO_N": (72.8, 43.4, 90, True), "C_TX_DP": (71.5, 39.5, 90, True), "C_TX_BP": (74.5, 39.5, 90, True),
        "C_TX_DN": (62.0, 51.5, 0, True), "C_TX_BN": (62.0, 54.5, 0, True),
        "D_TX_P1": (121.5, pi["J_TX_P"][1] - 1.2, 180, True), "D_TX_P2": (121.5, pi["J_TX_P"][1] + 1.2, 0, True),
        "D_TX_N1": (121.5, pi["J_TX_N"][1] - 1.2, 180, True), "D_TX_N2": (121.5, pi["J_TX_N"][1] + 1.2, 0, True),
        # --- RF: the battery on the top edge (v1's terminal, wire entry outward), the two LT3042s
        "J_BAT_AFE": (64.0, 4.72 + 0.8, 180, False), "U_LDO": (88.0, 10.0, 270, True),
        "U_LDO_5V": (100.0, 58.0, 270, True), "C_ISO_D2": (52.5, 48.5, 90, True),
        # --- AD3 end: v1's socket; CH1 out on the top edge, W1 and W2 in on the left edge below it
        "J_AD3_PLUG": (12.9, 20.0, 0, False),
        "J_W1_IN": (13.5, SMA_INSET, 0, False), "J_CH1_OUT": (26.0, SMA_INSET, 0, False),
        "J_W2": (SMA_INSET, 63.0, 0, False),
        "U_CH1_DRV": (30.0, 22.0, 180, True), "R_CH1_TERM": (39.5, 22.0, 90, True), "U_TX_DRV": (30.0, 44.0, 0, True),
        "C_ISO_D1": (39.5, 48.5, 90, True), "U_CAR": (28.0, 64.0, 0, True),
        # --- controller column
        "U_MCU": (26.0, 90.0, 0, True), "U_DAC": (14.0, 116.0, 0, True), "U_AND1": (30.0, 118.0, 0, True),
        "U_AND2": (40.0, 118.0, 0, True), "U_ADC": (14.0, 140.0, 0, True), "U_CMP": (32.0, 140.0, 0, True),
        "J_PWR_CTL": (14.0, H - 4.72 - 0.8, 0, False), "U_5V": (32.0, 166.0, 0, True),
        # --- gradients: carrier guard and SAFE
        "U_CG": (54.0, 76.0, 0, True), "U_CGT": (66.0, 76.0, 0, True), "U_INVT": (78.0, 76.0, 0, True),
        "U_ORT": (88.0, 76.0, 0, True), "U_AND3": (102.0, 76.0, 90, True),
        # --- gradient supply on the bottom edge
        "J_GRAD_PWR": (118.0, H - 4.72 - 0.8, 0, False), "C_GBULK": (104.0, 179.5, 0, True),
        # --- the supply LEDs, each with its resistor, beside its terminal, in room the placement left free:
        # +12V_AFE right of the RF battery and -12V_AFE below its -12 V end, +12V_GRAD, +12V_CTL
        "D_LED_P": (77.0, 2.8, 0, True), "R_LED_P": (77.0, 5.2, 0, True),
        "R_LED_N": (62.6, 13.4, 180, True), "D_LED_N": (58.4, 13.4, 180, True),
        "R_LED_G": (112.8, 179.5, 0, True), "D_LED_G": (112.8, 184.2, 0, True),
        "R_LED_C": (25.4, 180.6, 0, True), "D_LED_C": (25.4, 183.2, 0, True),
        # --- mounting holes, as v1's corners
        "H1": (4.0, 4.0, 0, False), "H2": (W - 4.0, 4.0, 0, False), "H3": (4.0, H - 4.0, 0, False),
        "H4": (W - 4.0, H - 4.0, 0, False),
    }
    for n, x in ((1, 97.0), (2, 76.0)):   # the MFB stages, v1's relative placement, input on the right
        a.update({f"U_BPF{n}": (x, 26.0, 180, True), f"R_MFB{n}_1": (x + 8.5, 24.5, 0, True),
                  f"R_MFB{n}_2": (x + 8.5, 28.5, 90, True), f"C_MFB{n}_A": (x + 5.0, 21.5, 0, True),
                  f"C_MFB{n}_B": (x, 20.0, 0, True), f"R_MFB{n}_3": (x, 31.5, 0, True),
                  f"C_BPF{n}_DEC": (x - 5.5, 22.5, 90, True), f"C_BPF{n}_BLK": (x - 5.5, 18.5, 90, True)})
    for c, y in ROWS.items():          # each channel: the power stage flows left to right into its outputs
        a.update({
            f"U_HB{c}A": (X_EPC, y + 7.0, 0, True), f"U_HB{c}B": (X_EPC, y + 21.0, 0, True),
            f"L_F{c}A": (106.0, y + 7.0, 0, True), f"L_F{c}B": (106.0, y + 21.0, 0, True),
            f"R_SH{c}": (117.0, y + 5.0, 0, True), f"U_MON{c}": (124.5, y + 9.0, 90, True),
            f"U_TR{c}": (124.5, y + 21.0, 90, True),
            **{f"C_BK{c}{k + 1}": (98.0 + 3.6 * k, y + 14.0, 90, True) for k in range(4)},
            f"U_OA{c}": (62.0, y + 12.0, 0, True), f"U_CMP{c}": (76.0, y + 7.0, 0, True),
            f"U_GL{c}": (78.0, y + 20.0, 90, True), f"U_RS{c}N": (51.0, y + 6.0, 0, True),
            f"U_RS{c}P": (51.0, y + 22.0, 0, True),
        })
        for leg, ly in (("A", y + 7.0), ("B", y + 21.0)):
            # seen from above VIN and VBOOT are the EPC2152's top row, GND its bottom one (datasheet Figure 2)
            a.update({f"C_VD{c}{leg}": (X_EPC - 5.0, ly + 0.5, 270, True),
                      f"C_BT{c}{leg}": (X_EPC - 4.5, ly - 4.3, 0, True),
                      f"C_VI{c}{leg}": (X_EPC + 0.4, ly, 270, True, True)})
    return a


X_EPC = 94.0


def keep_clear(L: Layout) -> list[tuple[float, float, float, float]]:
    """Ground no other part may take: each EPC2152's drawn power copper (pcbgen.afe_board.epc_power:
    the VIN and GND stubs and vias above and below it, the SW bar 4 mm out to the right), and a ring
    round the RP2354A and the DAC for their fan-outs (qfn_fan)."""
    out = []
    for c in "ZXY":
        for leg in "AB":
            x0, y0, x1, y1 = L.courtyard(f"U_HB{c}{leg}")
            out.append((x0 - 0.5, y0 - 3.0, x1 + 6.5, y1 + 3.0))
    # qfn_fan's via rows, round the fanned parts placed by hand (place_rest places the rest later;
    # fan_escape leaves a pin whose fan-out a neighbour blocks to the router)
    for ref, m in [("U_MCU", 3.4)] + [(r, 1.5) for r in FANS if r != "U_MCU" and r in L.fps]:
        x0, y0, x1, y1 = L.courtyard(ref)
        out.append((x0 - m, y0 - m, x1 + m, y1 + m))
    return out


# ---------------------------------------------------------------------------- placement
def _rect(L: Layout, ref: str) -> tuple[float, float, float, float]:
    return L.courtyard(ref)


def _overlaps(r, occ, gap) -> bool:
    x0, y0, x1, y1 = r
    return any(x0 < o[2] + gap and o[0] < x1 + gap and y0 < o[3] + gap and o[1] < y1 + gap for o in occ)


def place_rest(L: Layout, insts: list[dict], placed: set[str], keep=()) -> list[str]:
    """Every part not anchored, at the nearest free spot to what it connects to (see the docstring)."""
    rails = set(gk.POWER_RAIL_NETS) | {"GND_AD3", "GND_AFE"}
    by_net: dict[str, list[tuple[str, str]]] = {}
    for i in insts:
        for pin, net in i["pin_nets"].items():
            by_net.setdefault(net, []).append((i["ref"], pin))
    occ = {r: _rect(L, r) for r in placed}
    occ.update({f"_keep{k}": r for k, r in enumerate(keep)})
    load: dict[tuple[str, str], int] = {}
    kind = lambda r: 0 if r.startswith(("U_", "T_", "J_", "Q_", "Y", "L_", "SW_")) else 1    # noqa: E731
    sig_of = {i["ref"]: {n for n in i["pin_nets"].values() if n not in rails and not n.startswith("NC")} for i in insts}
    todo = sorted((i for i in insts if i["ref"] not in placed),
                  key=lambda i: (i["sheet"], kind(i["ref"]), not sig_of[i["ref"]]))
    done = set(placed)

    def links(i) -> int:                # signal pins it shares with parts already down
        return sum(1 for n in sig_of[i["ref"]] for r, _ in by_net.get(n, []) if r in done and r != i["ref"])

    def order():                        # next: the most links to what is placed; else the list's order
        while todo:
            best = max(range(len(todo)), key=lambda k: (links(todo[k]), -k))
            yield todo.pop(best)

    failed = []
    for i in order():
        ref = i["ref"]
        done.add(ref)
        region = REF_REGION.get(ref) or SHEET_REGION[i["sheet"]]
        nets = [n for n in i["pin_nets"].values() if not n.startswith("NC")]
        sig = [n for n in nets if n not in rails]
        pts = [L.pad_xy(r, p) for n in sig for r, p in by_net.get(n, []) if r in L.fps and r != ref]
        if pts:
            tx, ty = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        else:                       # a decoupler: beside the least-served supply pin of its sheet's parts
            rail = next((n for n in nets if n not in ("GND_AD3", "GND_AFE")), None)
            cand = [(r, p) for r, p in by_net.get(rail, []) if r in L.fps and r != ref
                    and L.insts[r].get("sheet") == i["sheet"] and r.startswith(("U_", "J_", "Y", "T_"))]
            if cand:
                r, p = min(cand, key=lambda rp: load.get(rp, 0))
                load[(r, p)] = load.get((r, p), 0) + 1
                tx, ty = L.pad_xy(r, p)
            else:
                tx, ty = (region[0] + region[2]) / 2, (region[1] + region[3]) / 2
        tx, ty = min(max(tx, region[0]), region[2]), min(max(ty, region[1]), region[3])
        L.place(ref, tx, ty, 0, center=True)
        x0, y0, x1, y1 = _rect(L, ref)
        w, h = x1 - x0, y1 - y0
        best = None
        for d in [k * 0.5 for k in range(0, 120)]:
            ring = [(tx + dx, ty + dy) for dx in _steps(d) for dy in _steps(d)
                    if max(abs(dx), abs(dy)) >= d - 1e-9]
            ring.sort(key=lambda p: math.hypot(p[0] - tx, p[1] - ty))
            for cx, cy in ring:
                for rot, (ww, hh) in ((0, (w, h)), (90, (h, w))):
                    r = (cx - ww / 2, cy - hh / 2, cx + ww / 2, cy + hh / 2)
                    if r[0] < region[0] or r[1] < region[1] or r[2] > region[2] or r[3] > region[3]:
                        continue
                    if _overlaps(r, occ.values(), GAP):
                        continue
                    best = (cx, cy, rot)
                    break
                if best:
                    break
            if best:
                break
        if best is None:
            failed.append(ref)
            _move(L, ref, W + 20.0, 10.0 + 4.0 * len(failed), 0)
            continue
        _move(L, ref, *best)
        occ[ref] = _rect(L, ref)
    return failed


def _move(L: Layout, ref: str, x: float, y: float, rot: float) -> None:
    """Turn a placed part and put its courtyard centre at (x, y), without loading it again (KiCad's
    footprint loader gives out after a few hundred loads in one process)."""
    fp = L.fps[ref]
    fp.SetOrientationDegrees(rot)
    fp.BuildCourtyardCaches()
    c = fp.GetCourtyard(pcbnew.F_CrtYd).BBox().Centre()
    X, Y = L.g(x, y)
    fp.Move(pcbnew.VECTOR2I(pcbnew.FromMM(X) - c.x, pcbnew.FromMM(Y) - c.y))
    fp.BuildCourtyardCaches()


def _steps(d: float) -> list[float]:
    n = int(round(d / 0.5))
    return [k * 0.5 for k in range(-n, n + 1)]


def usb_to_edge(L: Layout, y: float = 82.0) -> None:
    """J_USB turned so its mouth faces the left edge (its contact row away from it) and set flush."""
    best = None
    L.place("J_USB", 20.0, y, 0, center=True)
    for rot in (90, 270):
        _move(L, "J_USB", 20.0, y, rot)
        cx = (L.courtyard("J_USB")[0] + L.courtyard("J_USB")[2]) / 2
        px = sum(L.pad_xy("J_USB", n)[0] for n in ("A1", "A4", "A5", "A6", "A7", "A8")) / 6
        if px > cx:
            best = rot
    _move(L, "J_USB", 20.0, y, best)
    x0 = L.courtyard("J_USB")[0]
    _fresh(L, "J_USB", 20.0 - x0 - 0.25, y, best)


def _fresh(L: Layout, ref: str, x: float, y: float, rot: float) -> None:
    """Load a part again, turned once: the trial turns that chose ``rot`` leave rounding in its pads
    that DRC reports as a footprint differing from its library copy."""
    L.board.Remove(L.fps.pop(ref))
    L.place(ref, x, y, rot, center=True)


def regions_drawing(L: Layout) -> None:
    """Each block's region on Dwgs.User, and the moat, for review."""
    regs = {"AFE (GND_AFE)": AFE_R, "AD3 analog i/f": AD3_TOP, "W2 front end": W2_FE, "MCU": MCU, "set-points": SETP,
            "thermostat": THERM, "supplies": SUPPLY, "carrier + SAFE": CARRIER, "test points": TPS,
            "grad supply": GSUP, "heater": HEATER}
    for c, y in ROWS.items():
        regs[f"G{c.lower()} loop"] = (46.0, y, X_SPLIT, y + ROW_H)
        regs[f"G{c.lower()} stage"] = (X_SPLIT, y, W - 0.6, y + ROW_H)
    for name, (x0, y0, x1, y1) in regs.items():
        L.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], 0.1, pcbnew.Dwgs_User)
        t = pcbnew.PCB_TEXT(L.board)
        t.SetText(name)
        t.SetLayer(pcbnew.Dwgs_User)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        X, Y = L.g(x0 + 0.8, y0 + 1.0)
        t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(X), pcbnew.FromMM(Y)))
        L.board.Add(t)


# ---------------------------------------------------------------------------- routing
# The AFE's own net classes (the probe boards' patterns take GX_* and GY_* for windings)
_PATTERNS = [
    ("RF", ["TX_*", "RX_*", "LNA_*", "BPF*", "RXF_*", "W1_RF*", "CH1_*", "CHD_*", "TXD_*", "BAT_*"]),
    ("GRAD", ["G?_SW_?", "G?_FA", "G?_DRV_?", "G?_DA", "G?_DB", "V12G_*", "+12V_GRAD"]),
    ("HTR", ["HTR_P_IN", "HTR_N_IN"]),
    ("PWR", ["+*", "-*", "GND_*"]),
]
PATTERNS = [{"netclass": cls, "pattern": pat} for cls, pats in _PATTERNS for q in pats for pat in (q, "*/" + q)]
CLEARANCE = {"RF": 0.30, "GRAD": 0.35, "HTR": 0.20, "PWR": 0.20}
JOB_CLASS = {"RF": "rf", "GRAD": "grad", "HTR": "htr", "PWR": "pwr"}


COPPER = ("F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu")
SIGNAL = (0, 2, 3, 5)                    # the layers a thin net may take


def _classes():
    from pcbgen.router import NetClass
    return {
        # six layers: F.Cu, In1 GND, In2 and In3 signal, In4 the rails, B.Cu (SIGNAL); the
        # gradient current and RF stay on the outer layers' heavier copper and ground reference
        "sig": NetClass("sig", 0.25, 0.20, via_dia=0.45, via_drill=0.2, layers=SIGNAL),
        "rf": NetClass("rf", 0.40, 0.30, via_dia=0.5, via_drill=0.25, layers=(0, 5)),
        "grad": NetClass("grad", 1.20, 0.35, via_dia=1.0, via_drill=0.5, layers=(0, 5), via_cost=3.0),
        "htr": NetClass("htr", 0.40, 0.20, via_dia=0.6, via_drill=0.3, layers=SIGNAL),
        "pwr": NetClass("pwr", 0.40, 0.20, via_dia=0.6, via_drill=0.3, layers=SIGNAL),
        # the GRAD netclass's clearance (0.35) for the thin parts of its nets: the sense taps of a
        # power path (gsig), +12V_GRAD's stray links (gpwr), the neck into the header (gneck)
        "gsig": NetClass("gsig", 0.25, 0.35, via_dia=0.45, via_drill=0.2, layers=SIGNAL),
        "gpwr": NetClass("gpwr", 0.40, 0.35, via_dia=0.6, via_drill=0.3, layers=SIGNAL),
        "gneck": NetClass("gneck", 0.60, 0.35, via_dia=1.0, via_drill=0.5, layers=(0, 5)),
        "stub": NetClass("stub", 0.40, 0.20),
        "stitch": NetClass("stitch", 0.30, 0.20, via_dia=0.6, via_drill=0.3),
    }


CHANNELS = "ZXY"
# fine-pitch parts: a named rule area each (the project's .kicad_dru relaxes clearance inside it)
FINE = (["U_MCU", "U_DAC", "U_ADC", "U_LDO", "U_LDO_5V", "J_USB", "U_CG", "U_CGT", "U_WDT", "U_CAR"]
        + [f"{p}{c}" for c in CHANNELS for p in ("U_CMP", "U_OA")]
        + [f"U_HB{c}{leg}" for c in CHANNELS for leg in "AB"])

# pads joined solidly to their pours; ONE_SPOKE: signal grounds hemmed in by their neighbours, where a
# single spoke in a pour is enough (J_SWD's pin and the monitors' vias also reach the In1 plane; R_HGP is
# the heater gate's 100 k pull-down, 0.1 mA, tied to Q_HTR's source too; C_BKX4, one of Gx's four bulk
# capacitors, has its own via to the In1 plane beside the pad)
SOLID = {f"U_HB{c}{leg}" for c in CHANNELS for leg in "AB"} | {"U_LDO", "U_LDO_5V", "U_5V"}
ONE_SPOKE = ("J_SWD", "R_HGP", "C_BKX4", *(f"U_MON{c}" for c in CHANNELS))

# planes.  GND on In1 in each domain, on F.Cu and B.Cu as pours (B.Cu is -12 V in the RF block, as
# v1); In4 carries the domain's rails as islands, and a supply pad off its rail's island is routed
# to the nearest pad of its rail that is on one (stray()).  In2 and In3 are signal layers in the
# AD3 domain and ground in the RF block, which keeps v1's four-layer arrangement round its signals.
AD3P = [(0.6, 0.6), (XM - MOAT / 2 - 0.4, 0.6), (XM - MOAT / 2 - 0.4, YM + MOAT / 2 + 0.4),
        (W - 0.6, YM + MOAT / 2 + 0.4), (W - 0.6, H - 0.6), (0.6, H - 0.6)]
AFEP = [(AFE_R[0], AFE_R[1]), (AFE_R[2], AFE_R[1]), (AFE_R[2], AFE_R[3]), (AFE_R[0], AFE_R[3])]
MOAT_V = [(XM - MOAT / 2, -1.0), (XM + MOAT / 2, -1.0), (XM + MOAT / 2, YM + MOAT / 2), (XM - MOAT / 2, YM + MOAT / 2)]
MOAT_H = [(XM - MOAT / 2, YM - MOAT / 2), (W + 1.0, YM - MOAT / 2), (W + 1.0, YM + MOAT / 2), (XM - MOAT / 2, YM + MOAT / 2)]
_GB = YM + MOAT / 2 + 0.4
# +5V_CTL: the W2 front end, the gradients round +12V_GRAD, the test points, and the thermostat and
# supplies, joined through the channel at x 43.4-47.4 (one polygon, so one fan-out region)
P5CTL = [(0.6, 56.0), (XM - MOAT / 2 - 0.4, 56.0), (XM - MOAT / 2 - 0.4, _GB), (W - 0.6, _GB), (W - 0.6, 170.0),
         (121.0, 170.0), (121.0, 84.5), (88.5, 84.5), (88.5, 170.0), (94.0, 170.0), (94.0, H - 0.6), (0.6, H - 0.6),
         (0.6, 132.0), (X_CTL, 132.0), (X_CTL, 72.0), (0.6, 72.0)]
P3V3 = [(0.6, 72.0), (X_CTL, 72.0), (X_CTL, 132.0), (0.6, 132.0)]
P12G = [(88.5, 84.5), (121.0, 84.5), (121.0, 170.0), (W - 0.6, 170.0), (W - 0.6, H - 0.6), (94.0, H - 0.6),
        (94.0, 170.0), (88.5, 170.0)]
P5AD3 = [(0.6, 0.6), (XM - MOAT / 2 - 0.4, 0.6), (XM - MOAT / 2 - 0.4, 56.0), (0.6, 56.0)]
P10 = [(62.0, 11.2), (85.4, 11.2), (85.4, 14.0), (87.4, 14.0), (87.4, 11.2), (125.0, 11.2), (125.0, 33.5), (62.0, 33.5)]
P5AFE = [(AFE_R[0], 50.0), (112.0, 50.0), (112.0, AFE_R[3]), (AFE_R[0], AFE_R[3])]
# (rail, layer, priority, region): later rows fill over earlier ones
PLANES = [
    ("GND_AFE", "F.Cu", 1, AFEP), ("GND_AFE", "In1.Cu", 1, AFEP), ("-12V_AFE", "B.Cu", 1, AFEP),
    ("GND_AFE", "In2.Cu", 1, AFEP), ("GND_AFE", "In3.Cu", 1, AFEP),
    ("+12V_AFE", "In4.Cu", 1, AFEP), ("+10V_LT3042", "In4.Cu", 2, P10), ("+5V_AFE", "In4.Cu", 2, P5AFE),
    ("GND_AD3", "F.Cu", 1, AD3P), ("GND_AD3", "In1.Cu", 1, AD3P), ("GND_AD3", "B.Cu", 1, AD3P),
    ("+3V3_CTL", "In4.Cu", 1, P3V3), ("+5V_CTL", "In4.Cu", 1, P5CTL), ("+5V_AD3", "In4.Cu", 1, P5AD3),
    ("+12V_GRAD", "In4.Cu", 1, P12G),
]
# the In4 island each plane rail's vias must land in (the region where it is the top zone)
_R12 = [[(AFE_R[0], 0.6), (AFE_R[2], 0.6), (AFE_R[2], 11.2), (87.4, 11.2), (87.4, 14.0), (85.4, 14.0), (85.4, 11.2),
         (AFE_R[0], 11.2)],
        [(AFE_R[0], 11.2), (62.0, 11.2), (62.0, 50.0), (AFE_R[0], 50.0)],
        [(125.0, 11.2), (AFE_R[2], 11.2), (AFE_R[2], 50.0), (125.0, 50.0)],
        [(62.0, 33.5), (125.0, 33.5), (125.0, 50.0), (62.0, 50.0)],
        [(112.0, 50.0), (AFE_R[2], 50.0), (AFE_R[2], AFE_R[3]), (112.0, AFE_R[3])]]
# the In4 islands where each plane rail is the top zone, as polygons its vias must land in
ISLANDS = {"+12V_AFE": _R12, "+10V_LT3042": [P10], "+5V_AFE": [P5AFE], "+3V3_CTL": [P3V3], "+5V_CTL": [P5CTL],
       "+5V_AD3": [P5AD3], "+12V_GRAD": [P12G]}
# the rails poured over a whole domain, whose pads each take a via to the pour: the grounds on
# In1, and -12V_AFE on the RF block's B.Cu (left out, its seven F.Cu pads were never joined)
POURS = {"GND_AFE": [AFEP], "GND_AD3": [AD3P], "-12V_AFE": [AFEP]}


def _inside(x: float, y: float, poly) -> bool:
    c = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            c = not c
    return c


def _top_island(x: float, y: float) -> str | None:
    """The In4 rail at (x, y)."""
    return next((rail for rail, polys in ISLANDS.items() if any(_inside(x, y, q) for q in polys)), None)


def fan(L: Layout, net: str, polys, only: set[str] | None = None) -> None:
    """Every SMD pad of a plane rail to a via in the island its pad stands in; a pad standing in no
    island of its rail is left to stray()."""
    full = L.n(net)
    if full not in L.router.net_codes:
        return
    groups: dict[int, list] = {}
    for pd in L.router._pads_of(full):
        if pd.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
            continue
        key = (pd.GetParentFootprint().GetReference(), pd.GetNumber())
        if (only is not None and key[0] not in only) or f"{key[0]}.{key[1]}" in FANNED:
            continue
        x, y = L.pad_xy(*key)
        k = next((i for i, q in enumerate(polys) if _inside(x, y, q)), None)
        if k is None:
            L._fanout_fail.append(key)
        else:
            groups.setdefault(k, []).append(key)
    every = {f"{r}.{n}" for g in groups.values() for r, n in g}
    for k, keys in groups.items():
        mine = {f"{r}.{n}" for r, n in keys}
        failed = L.router.fanout_to_plane(full, "stub", region=L.poly(polys[k]), only_refs={r for r, _ in keys},
                                          skip_pads=every - mine)
        for f in failed:
            L._fanout_fail.append(tuple(f.split(".", 1)))
        FANNED.update(mine - set(failed))


def jobs(L: Layout) -> list[tuple[str, str]]:
    """Every net the router draws: the signal nets by class, and the rails that are no plane."""
    import fnmatch
    planes = {r for r, *_ in PLANES}
    out = []
    for full in sorted(L.nets):
        short = full.rsplit("/", 1)[-1]
        if short.startswith(("unconnected-", "NC_")) or full in planes:
            continue
        cls = next((c for c, pats in _PATTERNS for q in pats if fnmatch.fnmatchcase(short, q)), None)
        out.append((short if full == short else full, JOB_CLASS.get(cls, "sig")))
    order = {"grad": 0, "rf": 1, "htr": 2, "pwr": 3, "sig": 4}
    return sorted(out, key=lambda j: order[j[1]])


FANNED: set[str] = set()          # pads fanned before the routing (fan(only=...)): skipped later
EARLY = {"U_MCU", "U_DAC"}          # their nets route first (wrap_order)
# every pin fanned to a via before the routing (qfn_fan): the controller's fine-pitch parts and each
# channel's comparator and loop amplifier (the third attempt lost U_OAZ.5, the fourth's MCU-only
# test U_WDT.2, each boxed in before its net was routed)
FANS = sorted(EARLY | {"U_WDT", "U_ADC", "U_CG", "U_CGT", "U_CAR"}
              | {f"{p}{c}" for c in "ZXY" for p in ("U_CMP", "U_OA")})


def qfn_fan(pads, cx: float, cy: float, pitch: float = 0.7, stub_w: float = 0.2, via_d: float = 0.45,
            start: float = 0.2, gap: float = 0.15):
    """Every connected pin of a QFN to its own via, as geometry: ([(key, net, [points], width)],
    [(key, net, x, y)]).  ``pads`` [(key, net, x, y, w, h)], local mm, w and h as the footprint
    draws them.

    Why: routed one net at a time, the RP2354A's nets left their pins and ran round the package to
    the side their parts are on, and the rings boxed in the pins routed after them (20 of 37 nets
    unrouted on the third attempt).  With a via at every pin before anything is routed, each net
    starts on both layers outside the package.

    A side's pins go straight out ``start`` past the pad, then out at 45 degrees to ``pitch`` apart
    (centred where the side's pins were), and end in one row of vias.  An outer pin starts its
    diagonal before its inner neighbour by ``gap`` per ``pitch`` less the pin pitch of spread, so
    two diagonals side by side are the pin pitch plus ``gap`` apart along the side: at 0.4 mm
    pitch, 0.39 mm square to them, which leaves two 0.2 mm stubs 0.19 mm apart (the fine-pitch
    rule area's minimum is 0.15).  The exposed pad gets vias in it on a 1 mm grid."""
    segs, vias = [], []
    sides: dict[tuple[int, int], list] = {}
    for key, net, x, y, w, h in pads:
        if min(w, h) >= 0.75:                      # the exposed pad
            n = max(1, int((min(w, h) - via_d - 0.3) // 1.0) + 1)
            offs = [(i - (n - 1) / 2) * 1.0 for i in range(n)]
            vias += [(None, net, x + a, y + b) for a in offs for b in offs]
            continue
        dx, dy = x - cx, y - cy
        nrm = (1 if dx > 0 else -1, 0) if abs(dx) > abs(dy) else (0, 1 if dy > 0 else -1)
        sides.setdefault(nrm, []).append((-x * nrm[1] + y * nrm[0], key, net, x, y, max(w, h) / 2))
    for nrm, pins in sides.items():
        tx, ty = -nrm[1], nrm[0]
        pins.sort(key=lambda q: q[0])
        ts = [p[0] for p in pins]
        s = min((b - a for a, b in zip(ts, ts[1:])), default=pitch)
        tgt = list(ts)
        for _ in range(50 * len(tgt)):
            moved = False
            for i in range(1, len(tgt)):
                if tgt[i] - tgt[i - 1] < pitch - 1e-6:
                    push = (pitch - (tgt[i] - tgt[i - 1])) / 2
                    tgt[i - 1] -= push
                    tgt[i] += push
                    moved = True
            if not moved:
                break
        dmax = max(abs(b - a) for a, b in zip(ts, tgt))
        k = min(1.0, gap / (pitch - s)) if pitch > s + 1e-6 else 0.0
        for (t0, key, net, x, y, half), t1 in zip(pins, tgt):
            dt = t1 - t0
            rb = half + start + k * (dmax - abs(dt))
            rv = half + start + dmax + 0.4
            p1 = (x + nrm[0] * rb, y + nrm[1] * rb)
            p2 = (p1[0] + nrm[0] * abs(dt) + tx * dt, p1[1] + nrm[1] * abs(dt) + ty * dt)
            p3 = (x + nrm[0] * rv + tx * dt, y + nrm[1] * rv + ty * dt)
            segs.append((key, net, [(x, y), p1, p2, p3], stub_w))
            vias.append((key, net, *p3))
    return segs, vias


FAN_VIAS: dict[tuple[str, str], tuple[float, float]] = {}   # (ref, pin) -> its fan via, absolute mm


def fan_escape(L: Layout, ref: str) -> list[str]:
    """qfn_fan() drawn as fixed copper (kept through every rip-up); returns the pins fanned.  Each
    via is moved onto the router's grid (a row moves as one, its pitch being whole grid steps), and
    FAN_VIAS lets the router start the pin's net from it on any layer: the router joins layers
    only through vias it places, and none fits beside one already there.  A pin whose stub or via
    would come within 0.15 mm of another net's copper (a part placed in the way) is left to the
    router, and reported.  A part with an exposed pad gets an F.Cu keep-out inside its pad ring:
    the router ran a ring of +1V1_CORE between the RP2354A's pads and its exposed pad."""
    cx, cy = L._centre(ref)
    pads = []
    for pd in L.fps[ref].Pads():
        n = pd.GetNetname()
        if not pd.GetNumber() or not n or n.startswith("unconnected-"):
            continue
        sz = pd.GetSize()
        pads.append(((ref, pd.GetNumber()), n, *L.pad_xy(ref, pd.GetNumber()), pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)))
    segs, vias = qfn_fan(pads, cx, cy)
    R = L.router

    def snap(x, y):
        X, Y = L.g(x, y)
        return (R.x0 + round((X - R.x0) / R.grid) * R.grid, R.y0 + round((Y - R.y0) / R.grid) * R.grid)
    rn = round(R.classes["neck"].width / 2 + R.classes["neck"].clearance, 4)   # a 0.2 stub, 0.15 clear
    rv = round(R.classes["pwr"].width / 2 + R.classes["pwr"].clearance, 4)     # 0.4 >= 0.225 + 0.15

    halves = {(ref, num): max(w, h) / 2 for (_, num), _, _, _, w, h in pads}

    def clear(code, ab, via, half=0.0):
        # the stub's run over its own pad (and 0.1 mm past its end) is not checked: it is narrower
        # than the pad and on its axis, so it adds no copper edge.  The raster saw a middle pin of
        # a 0.5 mm-pitch part as blocked from end to end (its 0.04 mm margin and the pads' half-cell
        # offset take 0.09 mm off a 0.225 mm gap), and skipped every one: all 8 of the watchdog's
        for (xa, ya), (xb, yb) in zip(ab, ab[1:]):
            n = max(1, int(math.hypot(xb - xa, yb - ya) / 0.05))
            for i in range(n + 1):
                px, py = xa + (xb - xa) * i / n, ya + (yb - ya) * i / n
                if math.hypot(px - ab[0][0], py - ab[0][1]) <= half + 0.1:
                    continue
                if not R._free(0, *R.to_idx(px, py), rn, code):
                    return False
        X, Y = via
        return R._via_free(*R.to_idx(X, Y), rv, code) and R.hole_ok(X, Y, 0.2)

    done, skipped = [], []
    by_key = {k: (n, pts, w) for k, n, pts, w in segs}
    # every pin is checked against the board BEFORE any of the part's own fan copper goes down,
    # and against its neighbours exactly: on the raster, two neighbouring 45-degree stubs 0.19 mm
    # apart came out about 0.07 mm closer, and every second pin of a side was skipped (21 of the
    # RP2354A's 60)
    cand = []
    for key, net, x, y in vias:
        if key and net in ISLANDS and _top_island(x, y) != net:
            continue            # its via would stand in another rail's island: fan() takes the pin
        code = R.net_codes[net]
        # a via that does not fit (a neighbour's pad of another net) moves along its last leg: in
        # first (the watchdog's vias stood 0.6 mm from a decoupler's pad), then out
        for ext in ((0.0, "in", 0.3, 0.6) if key else (0.0,)):
            ab = []
            if key:
                pts = by_key[key][1]
                (ax, ay), (bx, by) = pts[-2], pts[-1]
                d = math.hypot(bx - ax, by - ay) or 1.0
                if ext == "in":                 # as far back as leaves a 0.15 mm leg
                    ext = 0.15 - d
                    if ext > -0.05:
                        continue
                X, Y = snap(bx + (bx - ax) / d * ext, by + (by - ay) / d * ext)
                ab = [L.g(*q) for q in pts[:-1]] + [(X, Y)]
            else:
                X, Y = L.g(x, y)
            if clear(code, ab, (X, Y), halves.get(key, 0.0)):
                cand.append((key, net, code, X, Y, ab))
                break
        else:
            skipped.append(f"{key[1] if key else 'EP'} (board)")
    kept = []
    for c in cand:
        if all(c[1] == k[1] or _fan_gap(c, k, by_key) >= 0.15 - 1e-6 for k in kept):
            kept.append(c)
        else:
            skipped.append(f"{c[0][1] if c[0] else 'EP'} (neighbour)")
    for key, net, code, X, Y, ab in kept:
        for (xa, ya), (xb, yb) in zip(ab, ab[1:]):
            if math.hypot(xb - xa, yb - ya) > 1e-6:
                R.add_track(code, 0, xa, ya, xb, yb, by_key[key][2], extra_ok=False)
        R.add_via(code, X, Y, 0.45, 0.2, extra_ok=False)
        if key:
            FAN_VIAS[key] = (X, Y)
            FAN_STUBS[key] = list(zip(ab, ab[1:]))
            done.append(key[1])
        else:
            done += [q.GetNumber() for q in L.fps[ref].Pads() if q.GetNumber() and q.GetNetname() == net
                     and min(pcbnew.ToMM(q.GetSize().x), pcbnew.ToMM(q.GetSize().y)) >= 0.75]
    if skipped:
        L.report.append(f"FAN SKIP {ref}: pins {sorted(set(skipped))} left to the router")
    side = [(a, b, max(w, h) / 2) for _, _, a, b, w, h in pads if min(w, h) < 0.75]
    if len(side) < len(pads):                    # an exposed pad: nothing on F.Cu inside the ring
        inner = min(max(abs(a - cx), abs(b - cy)) - h for a, b, h in side) - 0.05
        L.keepout("F.Cu", [(cx - inner, cy - inner), (cx + inner, cy - inner), (cx + inner, cy + inner),
                           (cx - inner, cy + inner)])
    return sorted(set(done))


FAN_STUBS: dict[tuple[str, str], list] = {}   # (ref, pin) -> its stub's segments, absolute mm


def drop_unused_fans(L: Layout) -> int:
    """Take out each fan via the routing did not use, with its stub: a signal net routed from the
    pin on F.Cu leaves its via joined on one layer only (50 dangling vias on the first six-layer
    board).  A via is used when copper of its net on another layer ends at it, or a plane of its
    net is there (the ground domains on In1, its own In4 island); a via with another F.Cu track
    ending at it keeps its stub, which that track reaches the pin through.  Returns the vias taken."""
    def near(p, q):
        return abs(p[0] - q[0]) < 0.06 and abs(p[1] - q[1]) < 0.06
    by_net: dict[int, list] = {}
    for t in L.board.GetTracks():
        by_net.setdefault(t.GetNetCode(), []).append(t)
    n = 0
    for key, (X, Y) in FAN_VIAS.items():
        items = by_net.get(L.router.net_codes.get(next((q.GetNetname() for q in L.fps[key[0]].Pads()
                                                         if q.GetNumber() == key[1]), ""), -9), [])
        via = next((t for t in items if t.GetClass() == "PCB_VIA"
                    and near((pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y)), (X, Y))), None)
        if via is None:
            continue
        net = via.GetNetname()
        if net in POURS or (net in ISLANDS and _top_island(X - L.ox, Y - L.oy) == net):
            continue
        ends = []
        for t in items:
            if t.GetClass() == "PCB_VIA":
                continue
            for e in (t.GetStart(), t.GetEnd()):
                if near((pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)), (X, Y)):
                    ends.append(t)
        if any(t.GetLayer() != pcbnew.F_Cu for t in ends):
            continue
        segs = set(FAN_STUBS.get(key, []))

        def is_stub(t):
            s = (pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y))
            e = (pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y))
            return t.GetLayer() == pcbnew.F_Cu and any((near(s, a) and near(e, b)) or (near(s, b) and near(e, a))
                                                      for a, b in segs)
        L.board.Remove(via)
        n += 1
        if not any(not is_stub(t) for t in ends):
            for t in [t for t in items if t.GetClass() != "PCB_VIA" and is_stub(t)]:
                L.board.Remove(t)
    return n


def _seg_gap(p, q, a, b) -> float:
    """Distance between segments pq and ab (0 where they cross)."""
    def pt(c, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        u = 0.0 if l2 == 0 else max(0.0, min(1.0, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / l2))
        return math.hypot(c[0] - a[0] - u * dx, c[1] - a[1] - u * dy)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    if cross(p, q, a) * cross(p, q, b) < 0 and cross(a, b, p) * cross(a, b, q) < 0:
        return 0.0
    return min(pt(p, a, b), pt(q, a, b), pt(a, p, q), pt(b, p, q))


def _fan_gap(c, k, by_key) -> float:
    """Copper-to-copper gap between two fan candidates (key, net, code, X, Y, stub points)."""
    def caps(e):
        key, _, _, X, Y, ab = e
        out = [((X, Y), (X, Y), 0.225)]
        if key:
            w = by_key[key][2] / 2
            out += [(a, b, w) for a, b in zip(ab, ab[1:])]
        return out
    return min(_seg_gap(a, b, p, q) - r1 - r2 for a, b, r1 in caps(c) for p, q, r2 in caps(k))


NECK_BOXES: list[tuple[int, int, int, int]] = []    # the fine-pitch rule areas, grid indices


def _with_area_necks(orig):
    """A net whose clearance is wider than the neck's (GRAD 0.35, RF 0.30) necks down only inside
    a fine-pitch rule area, where the project's DRC rules allow it: the router's own reach (3 mm
    round any narrow pad of the net) put a GRAD sense tap 0.33 mm from a 0402 outside one."""
    def neck_cells(self, pads, nc):
        cells = orig(self, pads, nc)
        if not cells or not pads or self.net_clearance.get(pads[0].GetNetCode(), 0.0) <= self.classes["neck"].clearance:
            return cells
        return {(x, y) for x, y in cells if any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in NECK_BOXES)}
    neck_cells.area = True
    return neck_cells


def _with_fan_vias(orig):
    def pad_cells(self, pad):
        cells = orig(self, pad)
        v = FAN_VIAS.get((pad.GetParentFootprint().GetReference(), pad.GetNumber()))
        if v is not None:
            ix, iy = self.to_idx(*v)
            cells = cells | {(l, ix, iy) for l in range(self.n_layers)}
        return cells
    pad_cells.fan = True
    return pad_cells


def power_paths() -> dict[str, list[tuple[str, str]]]:
    """Each gradient power net's current path, drawn at the GRAD width before the rest of the net
    (its sense taps to the AD8410A and the difference amplifier) is routed thin."""
    out = {}
    for c, (pp, pn) in zip("ZXY", (("1", "6"), ("2", "7"), ("3", "8"))):
        for leg in "AB":
            out[f"G{c}_SW_{leg}"] = [(f"U_HB{c}{leg}", "6"), (f"L_F{c}{leg}", "1")]
        out[f"G{c}_FA"] = [(f"L_F{c}A", "2"), (f"C_F{c}A", "1"), (f"R_SH{c}", "1")]
        out[f"G{c}_DRV_P"] = [(f"R_SH{c}", "2"), ("J_GRAD_OUT", pp)]
        out[f"G{c}_DRV_N"] = [(f"L_F{c}B", "2"), (f"C_F{c}B", "1"), ("J_GRAD_OUT", pn)]
    return out


def route_power(L: Layout) -> list[str]:
    """The power paths at the GRAD width.  J_GRAD_OUT's middle pins (7, 8: GX_DRV_N, GY_DRV_N)
    have 1.5 mm between pads on every side and the moat above them, where 1.2 mm of GRAD track
    needs 1.9 mm: a path that fails is tried again from its last part to the header, necked to
    0.6 mm (class gneck) within 5 mm of the header pin and 1.2 mm beyond.  The retries go highest
    pin first: pin 8's only way out is the channel between the rows, which pin 7 took when it went
    first (the fourth attempt), while pin 7 can also leave to the right."""
    R = L.router
    failed, retry = [], []
    for net, pads in power_paths().items():
        order = [next(q for q in L.fps[r].Pads() if q.GetNumber() == n) for r, n in pads]
        res = R.route_net(L.n(net), "grad", order=order, exits=L.exits)
        if not res.ok and pads[-1][0] == "J_GRAD_OUT":
            retry.append((-int(pads[-1][1]), net, order, res))
        elif not res.ok:
            failed.append(net)
            L.report.append(f"POWER FAIL {net}: {res.reason}")
    for _, net, order, res in sorted(retry, key=lambda r: r[0]):
        saved = (R.classes["neck"], R.NECK_PAD, R.NECK_REACH, R._neck_cells)
        orig = R._neck_cells
        R.classes["neck"], R.NECK_PAD, R.NECK_REACH = R.classes["gneck"], 1.6, 5.0
        R._neck_cells = lambda ps, nc: orig([q for q in ps if q.GetParentFootprint().GetReference() == "J_GRAD_OUT"], nc)
        try:
            res = R.route_net(L.n(net), "grad", order=order[-2:])
        finally:
            R.classes["neck"], R.NECK_PAD, R.NECK_REACH, R._neck_cells = saved
        if res.ok:
            L.report.append(f"POWER NECK {net}: 0.6 mm into J_GRAD_OUT")
        if not res.ok:
            failed.append(net)
            L.report.append(f"POWER FAIL {net}: {res.reason}")
    return failed


def stray(L: Layout) -> list[str]:
    """Each supply pad that found no via on its own island (an SMD pad whose fan-out failed, or a
    through-hole pin standing in another rail's island) is routed to the nearest pad of its rail
    that did get one.  Returns those it could not route."""
    fails = set(L._fanout_fail)
    for fp in L.board.GetFootprints():
        for pd in fp.Pads():
            n = pd.GetNetname()
            if pd.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and n in ISLANDS:
                x, y = L.pad_xy(fp.GetReference(), pd.GetNumber())
                if _top_island(x, y) != n:
                    fails.add((fp.GetReference(), pd.GetNumber()))
    fails = {k for k in fails if f"{k[0]}.{k[1]}" not in FANNED}      # joined by an earlier round
    left = []
    joined: set[tuple[str, str]] = set()
    # nearest first to the copper already on its rail, so a cluster (a row's 3.3 V logic) chains
    for ref, num in sorted(fails, key=lambda k: min(
            (math.hypot(L.pad_xy(*k)[0] - L.pad_xy(*g)[0], L.pad_xy(*k)[1] - L.pad_xy(*g)[1])
             for g in [(q.GetParentFootprint().GetReference(), q.GetNumber())
                       for q in L.router._pads_of(next(p_ for p_ in L.fps[k[0]].Pads() if p_.GetNumber() == k[1]).GetNetname())]
             if g not in fails), default=1e9)):
        pad = next(q for q in L.fps[ref].Pads() if q.GetNumber() == num)
        net = pad.GetNetname()
        x, y = L.pad_xy(ref, num)
        good = [q for q in L.router._pads_of(net)
                if (k := (q.GetParentFootprint().GetReference(), q.GetNumber())) not in fails or k in joined]
        good.sort(key=lambda q: math.hypot(pcbnew.ToMM(q.GetPosition().x) - L.ox - x,
                                           pcbnew.ToMM(q.GetPosition().y) - L.oy - y))
        res = None
        cls = "gpwr" if L.router.net_clearance.get(L.router.net_codes[net], 0.0) >= 0.35 else "pwr"
        for q in good[:6]:
            res = L.router.route_net(net, cls, order=[q, pad])
            if res.ok:
                joined.add((ref, num))
                FANNED.add(f"{ref}.{num}")
                break
        if res is None or not res.ok:
            left.append(f"{ref}.{num}: {res.reason if res else 'no pad of its rail on a plane'}")
    L._fanout_fail = []
    for s in left:
        L.report.append(f"STRAY FAIL {s}")
    return left


# the modules, smallest first so a part in a small box inside a large one belongs to the small one
MODULES = sorted({*SHEET_REGION.values(), *REF_REGION.values()}, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))


def module_at(x: float, y: float):
    return next((r for r in MODULES if r[0] <= x <= r[2] and r[1] <= y <= r[3]), None)


def split_modules(L: Layout, jobs_: list[tuple[str, str]]):
    """{module box: the jobs whose every pad is in it}, and the jobs between modules.  A module's
    nets route inside its own box, where a search is small and cannot wander off across the board
    into another module's room; the nets between modules then route over what the modules left.
    By pad, not by part: an isolator straddles the moat, and its AFE-side net is the AFE's."""
    local: dict[tuple, list] = {}
    between = []
    for net, cls in jobs_:
        full = L.n(net)
        pads = L.router._pads_of(full) if full in L.router.net_codes else []
        mods = {module_at(*L.pad_xy(q.GetParentFootprint().GetReference(), q.GetNumber())) for q in pads}
        if len(mods) == 1 and None not in mods:
            local.setdefault(mods.pop(), []).append((net, cls))
        else:
            between.append((net, cls))
    return local, between


ESCAPES: set[tuple[str, str]] = set()      # the pins escape_vias() gave a via (in FAN_VIAS too)


def escape_vias(L: Layout, between: list[tuple[str, str]]) -> int:
    """Each pad inside a module of a net that leaves it gets a stub and a via before the module's
    own nets are routed, so the net can still get out on an inner layer: routed after the modules,
    U_TX's input, R_IHZ1 and U_TRZ found their pads walled in by their modules' nets.  The router
    starts the net from the via (FAN_VIAS); drop_unused_fans() takes out the ones it did not use.
    Returns the vias placed."""
    R = L.router
    n = 0
    for net, cls in between:
        full = L.n(net)
        if full not in R.net_codes:
            continue
        pads = R._pads_of(full)
        for q in pads:
            ref, num = q.GetParentFootprint().GetReference(), q.GetNumber()
            if (ref, num) in FAN_VIAS or q.GetAttribute() != pcbnew.PAD_ATTRIB_SMD or module_at(*L.pad_xy(ref, num)) is None:
                continue
            if ref.startswith("U_HB"):      # the EPC2152's logic pins, 0.64 mm apart among its drawn
                continue                    # power copper: LSIN's escape walled HSIN's pin in
            others = {f"{ref}.{o.GetNumber()}" for o in pads
                      if o.GetParentFootprint().GetReference() == ref and o.GetNumber() != num}
            before = {t.m_Uuid.AsString() for t in L.board.GetTracks()}
            c = cls if cls in ("sig", "rf", "pwr", "htr", "gsig", "gpwr") else "gsig"
            if R.fanout_to_plane(full, c, max_dist=2.0, only_refs={ref}, skip_pads=others):
                continue
            new = [t for t in L.board.GetTracks() if t.m_Uuid.AsString() not in before]
            via = next((t for t in new if t.GetClass() == "PCB_VIA"), None)
            if via is None:
                continue
            FAN_VIAS[(ref, num)] = (pcbnew.ToMM(via.GetPosition().x), pcbnew.ToMM(via.GetPosition().y))
            FAN_STUBS[(ref, num)] = [((pcbnew.ToMM(s.GetStart().x), pcbnew.ToMM(s.GetStart().y)),
                                      (pcbnew.ToMM(s.GetEnd().x), pcbnew.ToMM(s.GetEnd().y)))
                                     for s in new if s.GetClass() != "PCB_VIA"]
            ESCAPES.add((ref, num))
            n += 1
    return n


def wrap_order(L: Layout, ref: str, nets: set[str]) -> dict[str, float]:
    """For each of ``nets`` on ``ref``'s pins: the angle round the package from its pin to the
    centre of its other pads.  Routed one at a time, the nets of a QFN take the shortest way round
    its fan-out, hugging it; routed smallest angle first, the net nearest the corner it turns goes
    innermost and each later one takes the next lane out, where in any other order a net routed
    early boxes in the pins further round (the fan-out alone left 8 of 60 unrouted)."""
    cx, cy = L._centre(ref)
    out = {}
    for full in nets:
        if full not in L.router.net_codes:
            continue
        pads = L.router._pads_of(full)
        mine = [q for q in pads if q.GetParentFootprint().GetReference() == ref]
        rest = [L.pad_xy(q.GetParentFootprint().GetReference(), q.GetNumber()) for q in pads
                if q.GetParentFootprint().GetReference() != ref]
        if not mine or not rest:
            continue
        px, py = L.pad_xy(ref, mine[0].GetNumber())
        dx, dy = sum(q[0] for q in rest) / len(rest), sum(q[1] for q in rest) / len(rest)
        a = math.degrees(math.atan2(py - cy, px - cx)) - math.degrees(math.atan2(dy - cy, dx - cx))
        out[full] = abs((a + 180.0) % 360.0 - 180.0)
    return out


def route_board(L: Layout) -> dict:
    from pcbgen.afe_board import epc_power
    from pcbgen.router import Router
    # a long net across this board needs more than the router's 500,000 A* expansions (the first
    # attempt's failures were mostly that limit, not a blocked board); set for this process only
    Router._astar.__defaults__ = (4_000_000, None)
    L.start_router(_classes(), grid=0.1, net_clearance={p: CLEARANCE[c] for c, pats in _PATTERNS for p in pats})
    for layer in COPPER:
        for m in (MOAT_V, MOAT_H):
            L.keepout(layer, m)
            L.rule_area(layer, m, name="MOAT")
    for layer in ("In1.Cu", "In4.Cu"):                       # the plane layers
        L.keepout(layer, OUTLINE, vias_ok=True)
    for layer in ("In2.Cu", "In3.Cu"):                       # ground, not signal, in the RF block
        L.keepout(layer, AFEP, vias_ok=True)
    # -12V_AFE's way out of the probe's header on B.Cu, from its pin 2 down to the pour along the moat: a
    # +12V_AFE link across it, with SPI_SDI above, once cut the header off from the rest of the pour
    x, y = L._centre("J_PROBE_CTRL")
    L.keepout("B.Cu", [(x - 2.5, y + 4.7), (x - 0.1, y + 4.7), (x - 0.1, MOAT_H[0][1] - 0.2), (x - 2.5, MOAT_H[0][1] - 0.2)])
    L.escape("U_LDO", {"GND_AFE", "+12V_AFE", "+10V_LT3042"})
    L.escape("U_LDO_5V", {"GND_AFE", "+5V_AFE"})          # in the +5V_AFE island: +12V_AFE is stray()'s
    for c in CHANNELS:
        for leg in "AB":
            L.fine_pitch_area(f"U_HB{c}{leg}")
            epc_power(L, f"U_HB{c}{leg}", f"G{c}_SW_{leg}", "+12V_GRAD", "GND_AD3")
    for ref in FINE:
        if ref not in ("U_LDO", "U_LDO_5V") and not ref.startswith("U_HB"):
            L.fine_pitch_area(ref)
    # the copper drawn so far (the LDOs' escapes, the EPC2152s' power bars and stubs) all lies in
    # fine-pitch rule areas, where the DRC asks 0.15 mm: seen with +12V_GRAD's 0.35 the router
    # walled GY_HSIN_B's pin in between two of an EPC2152's stubs
    for t_ in L.board.GetTracks():
        L._no_extra.add(t_.m_Uuid.AsString())
    L._rebuild_router()
    if not getattr(Router._pad_cells, "fan", False):
        Router._pad_cells = _with_fan_vias(Router._pad_cells)
    Router.check_via_landing = True       # class default for this process: every rebuilt router too
    if not getattr(Router._neck_cells, "area", False):
        Router._neck_cells = _with_area_necks(Router._neck_cells)
    NECK_BOXES.clear()
    for z in L.board.Zones():
        if z.GetIsRuleArea() and z.GetZoneName().startswith("ESC_"):
            bb = z.GetBoundingBox()
            x0, y0 = L.router.to_idx(pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()))
            x1, y1 = L.router.to_idx(pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
            NECK_BOXES.append((x0 + 1, y0 + 1, x1 - 1, y1 - 1))
    FAN_VIAS.clear()
    FAN_STUBS.clear()
    fanned = {f"{r}.{n}" for r in FANS for n in fan_escape(L, r)}
    print(f"   [fan] {len(fanned)} pins fanned; {[s for s in L.report if s.startswith('FAN SKIP')]}", flush=True)
    # the fanned parts' decouplers: their vias go down before any routing, as the pins' did
    near = [L._centre(r) for r in FANS]
    caps = {r for r in L.fps if r.startswith("C_") and len(L.fps[r].Pads()) == 2
            and any(math.hypot(L._centre(r)[0] - a, L._centre(r)[1] - b) < 8.0 for a, b in near)}
    for rail, layer, prio, poly in PLANES:
        if layer == "In4.Cu":
            L.zone(layer, rail, poly, priority=prio, clearance=0.4, min_width=0.3)
        else:
            L.zone(layer, rail, poly, priority=prio)
    # every pad joins its pours through thermal spokes, so the board can be soldered by hand (as v1's rev 4.1),
    # but the bridge ICs, the regulators and every exposed pad: reflowed, carrying the pulse current or heat
    L.solid_pads(SOLID)
    for ref, fp in L.fps.items():
        if ref.startswith("U_"):
            for pad in fp.Pads():
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and min(pcbnew.ToMM(pad.GetSize().x), pcbnew.ToMM(pad.GetSize().y)) >= 1.2:
                    pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    L.straight_spokes("J_PROBE_CTRL")
    todo = jobs(L)
    stats = {}

    import os
    passes, rounds = int(os.environ.get("AFE_PASSES", "2")), int(os.environ.get("AFE_ROUNDS", "3"))

    early = {L.n(n) for r in EARLY for n in L.insts[r]["pin_nets"].values()}
    wrap = wrap_order(L, "U_MCU", early)
    # the core rail (four pins, one per side) and the nets for the far side go first, across
    # under the package on B.Cu while it is empty; then the rest innermost first
    def rank(full):
        a = wrap.get(full, 360.0)
        return (0, 0.0) if full.endswith("+1V1_CORE") else (1, -a) if 135.0 < a <= 180.0 else (2, a)
    todo.sort(key=lambda j: (L.n(j[0]) not in early, rank(L.n(j[0]))))
    power = set(power_paths())
    # the dampers' nodes (6.8 R + 470 nF across each filter) carry ripple, not the coil current: the
    # GRAD clearance at 0.4 mm, where at 1.2 mm one walled in its own 0805
    damper = {f"G{c}_D{leg}" for c in CHANNELS for leg in "AB"}
    todo[:] = [(n, "gsig" if n in power else "gpwr" if n.rsplit("/", 1)[-1] in damper else c) for n, c in todo]
    if os.environ.get("AFE_ONLY") == "early":            # a quick look at the fan-outs alone
        todo[:] = [j for j in todo if L.n(j[0]) in early]

    def stage():
        FANNED.clear()
        FANNED.update(fanned)
        for rail, polys in {**POURS, **ISLANDS}.items():
            fan(L, rail, polys, only=caps)
        pfail = route_power(L)
        print(f"   [stage] power paths unrouted {len(pfail)}: {pfail}", flush=True)
        # every rail pad to its plane before any signal: fanned after the routing, 19 supply pads
        # found their neighbourhood already full and no way out to a via
        for rail, polys in {**POURS, **ISLANDS}.items():
            fan(L, rail, polys)
        print(f"   [stage] fan-out misses before routing {len(set(L._fanout_fail))}: "
              f"{sorted('.'.join(k) for k in set(L._fanout_fail))}", flush=True)
        # a power path that failed stays unrouted: route_all would finish it at 0.25 mm
        rest = [j for j in todo if j[0] not in pfail]
        local, between = split_modules(L, rest)
        for k in ESCAPES:                            # a restarted stage starts without them
            FAN_VIAS.pop(k, None)
            FAN_STUBS.pop(k, None)
        ESCAPES.clear()
        print(f"   [stage] escape vias for the nets between modules {escape_vias(L, between)}", flush=True)
        # and the supply pads off their rail's island (the gradient rows' 3.3 V logic stands in
        # the +5V_CTL island) are joined to their rail now, before the signals take the room,
        # and after the escapes: joined first, U_IVY's 3.3 V wrapped round its own GY_HSIN_B pin
        L.router.margin, L.router.route_expand = 8.0, 600_000
        try:
            left0 = stray(L)
        finally:
            L.router.margin, L.router.route_expand = None, None
        print(f"   [stage] supply pads joined before routing; unrouted {len(left0)}: {left0[:12]}", flush=True)
        missed = []
        for box, js in sorted(local.items()):
            f = L.route_all(js, passes=passes, window=(box[0] - 1.5, box[1] - 1.5, box[2] + 1.5, box[3] + 1.5),
                            max_expand=300_000)
            print(f"   [module] {box}: {len(js)} nets, unrouted {len(f)} {f[:8]}", flush=True)
            missed += f
        # between the modules (and a module's own misses): first in a corridor round each net's
        # pads, then what is left across the whole board
        rank_ = {j[0]: k for k, j in enumerate(todo)}
        between = sorted(between + [j for j in rest if j[0] in set(missed)], key=lambda j: rank_[j[0]])
        f1 = L.route_all(between, passes=passes, margin=10.0, max_expand=1_000_000)
        print(f"   [between] {len(between)} nets, unrouted in corridors {len(f1)}", flush=True)
        f2 = L.route_all([j for j in between if j[0] in set(f1)], passes=1) if f1 else []
        unrouted = f2 + pfail
        print(f"   [stage] unrouted {len(unrouted)}: {unrouted[:40]}", flush=True)
        L._fanout_fail = []                          # a second try for the misses, round the routing
        for rail, polys in {**POURS, **ISLANDS}.items():
            fan(L, rail, polys)
        print(f"   [stage] fan-out misses {len(L._fanout_fail)}", flush=True)
        L.router.margin, L.router.route_expand = 8.0, 600_000
        try:
            left = stray(L)
        finally:
            L.router.margin, L.router.route_expand = None, None
        print(f"   [stage] strays unrouted {len(left)}: {left[:20]}", flush=True)
        stats["unrouted"], stats["stray_fail"] = unrouted, left
        return unrouted + [s.split(":")[0] for s in left]
    L.secure_pours(stage, rounds=rounds, classes=("sig", "rf", "grad", "pwr", "htr", "gsig", "gpwr"))
    print(f"   [stage] unused fan vias taken out {drop_unused_fans(L)}", flush=True)
    L.fence("GND_AFE", [(XM + 2.2, 0.8), (XM + 2.2, YM - 2.2), (W - 0.9, YM - 2.2)], pitch=2.0)
    L.fence("GND_AD3", [(XM - 2.2, 0.8), (XM - 2.2, YM + 2.2), (W - 0.9, YM + 2.2)], pitch=2.0)
    return stats


def build(pcb_path: pathlib.Path, proj: str, insts: list[dict], short_map: dict[str, str], do_route: bool = False) -> dict:
    # (origin 20, 12: the board, 186 mm tall, then plots on an A4 page)
    L = Layout(proj, insts, OUTLINE, origin=(20.0, 12.0), thickness=1.6, fillet=1.0, short_map=short_map,
               copper=len(COPPER))
    pi, ppads = probe_interface()
    for ref, (x, y, rot, centred, *back) in anchors(pi).items():
        L.place(ref, x, y, rot, bottom=bool(back and back[0]), center=centred)
    miss = {ref: round(mate(L, ref, ppads[pr], *anchors(pi)[ref][:2]), 4) for ref, pr in MATES.items()}
    usb_to_edge(L)
    failed = place_rest(L, insts, set(L.fps), keep_clear(L))
    L.check_all_placed()
    regions_drawing(L)
    stats = {}
    if do_route:
        stats = route_board(L)
        L.prune_dangling()
    for ref, t in (("D_LED_P", "+12V ON"), ("D_LED_N", "-12V ON"), ("D_LED_G", "GRAD"), ("D_LED_C", "CTL ON")):
        L.label_part(ref, t)
    L.tidy_silk()
    L.fill_and_save(pcb_path)
    for line in L.report:
        print("   ", line)
    return {"not_placed": failed, **stats, "probe_interface": {k: [round(v[0], 2), round(v[1], 2)] for k, v in pi.items()},
            "header_pin_miss_mm": miss,
            "header_rotation": {r: L.fps[r].GetOrientationDegrees() for r in MATES}}


def placement_check(name: str, pcb: pathlib.Path, cli: str) -> dict:
    """DRC, keeping what placement alone answers for: courtyards, the edge, holes, silk.  The
    unrouted connections (all of them, so far) are counted, not judged."""
    d = pcb.parent
    out = d / f"{name}_place_drc.json"
    subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-all", "-o", str(out), str(pcb)],
                   check=False, stdout=subprocess.DEVNULL)
    r = json.loads(out.read_text(encoding="utf-8"))
    kinds: dict[str, int] = {}
    for x in r.get("violations", []):
        kinds[x["type"]] = kinds.get(x["type"], 0) + 1
    for kind, ext in (("pdf", "pdf"),):
        subprocess.run([cli, "pcb", "export", kind, "-l", "F.Courtyard,B.Courtyard,F.Fab,Edge.Cuts,Dwgs.User",
                        "--mode-single", "-o", str(d / f"{name}_placement.{ext}"), str(pcb)],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    res = {"violations": kinds, "unconnected": len(r.get("unconnected_items", []))}
    print(f"   [{name}] placement: {kinds} | unconnected (unrouted) {res['unconnected']}")
    return res
