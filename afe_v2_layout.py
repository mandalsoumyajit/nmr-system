"""Layout of the AFE v2 (NMR_v2_AFE, afe_v2_schematic.py): placement, first pass; no routing yet.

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
MCU = (0.6, 72.0, 44.6, 108.0)
SETP = (0.6, 108.0, 44.6, 132.0)
THERM = (0.6, 132.0, 44.6, 156.0)
SUPPLY = (0.6, 156.0, 44.6, H - 0.6)
CARRIER = (46.0, YM + MOAT / 2 + 0.4, 112.0, 84.5)
ROWS = {"Z": 84.5, "X": 113.0, "Y": 141.5}               # each channel's row, 28.5 tall
ROW_H = 28.5
X_SPLIT = 88.0                                           # loop (left) | power stage (right)
TPS = (46.0, 170.0, 94.0, H - 0.6)
GSUP = (94.0, 170.0, W - 0.6, H - 0.6)
HEATER = (112.0, 78.0, W - 0.6, 84.5)          # under J_GRAD_OUT, where the heater leaves

SHEET_REGION = {
    "1_Controller_RP2354A": MCU, "2_Controller_Supplies": SUPPLY, "3_Gradient_Setpoints_And_Gates": SETP,
    "4_Thermostat": THERM, "5_AD3_Controller_Lines": AD3_TOP, "6_Controller_Test_Points": TPS,
    "7_Gradient_Supply": GSUP, "8_Gradient_Carrier_And_Safety": CARRIER,
    "15_Isolated_THS3092_BTL_RF_Transmitter": AFE_R, "16_RF_Receiver_16p50MHz": AFE_R,
    "17_AFE_Battery_LT3042_And_ISO7740": AFE_R, "18_AD3_Analog_Interface_Matched_50R": AD3_TOP,
}
for _k, _c in enumerate("ZXY"):
    _y = ROWS[_c]
    SHEET_REGION[f"{9 + 2 * _k}_G{_c}_Power_Stage"] = (X_SPLIT, _y, W - 0.6, _y + ROW_H)
    SHEET_REGION[f"{10 + 2 * _k}_G{_c}_Loop_And_Gates"] = (46.0, _y, X_SPLIT, _y + ROW_H)
# parts placed outside their sheet's region: the W2 front end beside its SMA, the isolators' AD3 sides
REF_REGION = {**{r: W2_FE for r in ("R_W2T", "C_W2", "R_W2B", "R_TRI", "R_GZ", "C_GZ1", "C_GZ2", "C_CAR")},
              "C_ISO_D1": AD3_TOP, "R_CH1_TERM": AD3_TOP,
              **{r: HEATER for r in ("Q_HTR", "F_HTR", "R_HG", "R_HGP")},
              **{r: MCU for r in ("R_V12A", "R_V12B", "C_V12")}}         # the 12 V monitor, at the ADC pin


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
            f"U_HB{c}A": (92.0, y + 7.0, 0, True), f"U_HB{c}B": (92.0, y + 21.0, 0, True),
            f"L_F{c}A": (103.0, y + 7.0, 0, True), f"L_F{c}B": (103.0, y + 21.0, 0, True),
            f"R_SH{c}": (116.0, y + 5.0, 0, True), f"U_MON{c}": (127.0, y + 9.0, 90, True),
            f"U_TR{c}": (127.0, y + 21.0, 90, True),
            f"U_OA{c}": (62.0, y + 12.0, 0, True), f"U_CMP{c}": (76.0, y + 7.0, 0, True),
            f"U_GL{c}": (78.0, y + 20.0, 90, True), f"U_RS{c}N": (51.0, y + 6.0, 0, True),
            f"U_RS{c}P": (51.0, y + 22.0, 0, True),
        })
    return a


# ---------------------------------------------------------------------------- placement
def _rect(L: Layout, ref: str) -> tuple[float, float, float, float]:
    return L.courtyard(ref)


def _overlaps(r, occ, gap) -> bool:
    x0, y0, x1, y1 = r
    return any(x0 < o[2] + gap and o[0] < x1 + gap and y0 < o[3] + gap and o[1] < y1 + gap for o in occ)


def place_rest(L: Layout, insts: list[dict], placed: set[str]) -> list[str]:
    """Every part not anchored, at the nearest free spot to what it connects to (see the docstring)."""
    rails = set(gk.POWER_RAIL_NETS) | {"GND_AD3", "GND_AFE"}
    by_net: dict[str, list[tuple[str, str]]] = {}
    for i in insts:
        for pin, net in i["pin_nets"].items():
            by_net.setdefault(net, []).append((i["ref"], pin))
    occ = {r: _rect(L, r) for r in placed}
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


def build(pcb_path: pathlib.Path, proj: str, insts: list[dict], short_map: dict[str, str]) -> dict:
    # (origin 20, 12: the board, 186 mm tall, then plots on an A4 page)
    L = Layout(proj, insts, OUTLINE, origin=(20.0, 12.0), thickness=1.6, fillet=1.0, short_map=short_map)
    pi, ppads = probe_interface()
    for ref, (x, y, rot, centred) in anchors(pi).items():
        L.place(ref, x, y, rot, center=centred)
    miss = {ref: round(mate(L, ref, ppads[pr], *anchors(pi)[ref][:2]), 4) for ref, pr in MATES.items()}
    usb_to_edge(L)
    failed = place_rest(L, insts, set(L.fps))
    L.check_all_placed()
    regions_drawing(L)
    L.tidy_silk()
    L.fill_and_save(pcb_path)
    return {"not_placed": failed, "probe_interface": {k: [round(v[0], 2), round(v[1], 2)] for k, v in pi.items()},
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
