"""Layout of the v1.5 AFE: v1's board with the linear gradient driver in the gradient band.

v1's own layout (pcbgen/afe_board.py) runs for the RF half, the isolators, the AD3's analog interface and the connectors.
Here are the places of the gradient's parts and the changes to v1's planes, nets and labels; each replaced text must be found
exactly once in v1's module, or the build stops.  Same frame, outline, mounting holes and RF connector places as v1.

v1 has W2 and CH2 at the AD3 end, each beside the adapter's BNC.  Here they stand on the bottom edge under the loop they
serve: a coaxial cable carries the signal over that distance better than 90 to 150 mm of trace does.

The gradient band (below y = 58) reads from left to right: battery terminal, fuses, bulk capacitors, the two MOSFETs, the
shunt, the output terminal, with the loop's three chips above the shunt.  Its two rails share the In2 layer.
"""

from __future__ import annotations

import inspect
import os

from pcbgen import afe_board as A
from pcbgen import project as pj
from pcbgen.layout import Layout
from pcbgen.router import NetClass

NAME, REV, DATE = "NMR_v15_AFE", "1.2", "2026-12-27"
W, H = A.W, A.H
VP, VN = "+12V_GRAD", "-12V_GRAD"
_PATTERNS = [(c, (p + ["-12V_GRAD", "BAT_GRAD_*"]) if c == "GRAD" else p) for c, p in pj._PATTERNS]
PATTERNS = [{"netclass": c, "pattern": q} for c, ps in _PATTERNS for p in ps for q in (p, "*/" + p)]


def clearances() -> dict[str, float]:
    by = {n["name"]: n["clearance"] for n in pj.NETCLASSES}
    return {p: by[c] for c, ps in _PATTERNS for p in ps}


# ref: x, y, rotation, of each part's middle (terminals: of pin 1)
TERMINALS = {"J_BAT_GRAD": (60.0, H - 5.52, 0), "J_GRAD_OUT": (W - 5.52, 81.4, 90),
             "J_CH2_MON": (103.15, H - A.SMA_INSET, 0), "J_W2_IN": (113.9, H - A.SMA_INSET, 0)}
PLACES = {
    # the transmit amplifier's 100 nF capacitors: TI asks for less than 0.25 inch from the supply pins (ths3092.pdf p. 21), and
    # v1 has 6.9 mm on the +12 V side
    "C_TX_DP": (63.4, 9.0, 180), "C_TX_DN": (60.6, 19.2, 0),
    # W1's drive stage, a THS3091: out on the right (pin 6), both gain resistors at the inverting input on the left (pin 2),
    # the +5 V capacitor over the part
    "U_TX_DRV": (34.0, 14.0, 0), "R_TXD_F": (28.9, 12.4, 270), "R_TXD_G": (26.8, 12.4, 270), "R_TXD_S": (40.05, 6.4, 0),
    "C_TXD_DP": (36.6, 10.2, 180),
    "F_GP": (60.0, 74.2, 90), "F_GN": (70.2, 74.2, 90),                     # pad 1 (battery) down
    "D_GP": (64.0, 63.7, 0), "C_GP": (78.0, 65.4, 0),
    "D_GN": (80.0, 85.0, 180), "C_GN": (80.3, 76.4, 0),
    "Q_N": (93.0, 65.2, 180), "Q_P": (93.0, 77.8, 180),                     # leads to the right
    "R_LED_GP": (61.6, 68.4, 0), "D_LED_GP": (65.8, 68.4, 180),
    "R_LED_GN": (91.0, 85.4, 0), "D_LED_GN": (95.2, 85.4, 0),
    "R_SENSE": (108.0, 74.0, 0), "R_LOAD": (113.4, 78.4, 90), "R_G": (102.6, 80.1, 180),
    # the sense amplifier stands on the shunt: pins 8 and 1 face its two ends
    "U_CS": (108.0, 66.2, 180), "C_CS_P": (102.6, 65.4, 270), "R_MON": (104.1, 61.9, 180), "R_CS5": (52.6, 63.0, 0),
    "R_FB1": (113.2, 62.0, 90), "R_FB2": (113.2, 66.0, 90), "C_EA_N": (113.2, 70.2, 90),
    "U_EA": (118.2, 66.0, 0), "C_INT": (118.2, 61.9, 0), "C_EA_P": (123.4, 62.4, 90),
    "R_SP1": (116.9, 70.4, 0), "R_SP2": (120.8, 70.4, 0),
    "U_SW": (128.2, 64.6, 0), "C_SW_P": (124.8, 69.2, 90), "C_SW_N": (131.1, 69.2, 90),
    "C_RST": (127.4, 60.9, 0), "R_RST": (131.2, 60.9, 0), "D_RST": (127.8, 70.4, 0),      # DIO8 arrives along the top
}
GONE = {"R_TXD_U", "U_LOGIC", "C_LOG_DEC", "U_INV", "C_INV_DEC", "U_OR", "C_OR_DEC", "R_PD_GEN", "R_PD_CLAMP", "U_CMP", "C_CMP_DEC", "C_CS_DEC",
        "R_HYST_IN", "R_REF_DIV", "R_HYST_FB", "U_HBA", "U_HBB", "C_VDD_A", "C_VDD_B", "C_BOOT_A", "C_BOOT_B", "C_VIN_A", "C_VIN_B",
        "C_GDEC1", "C_GDEC2", "F_GRAD", "Q_REV_G", "R_QG1", "R_QG2", "D_LED_G", "R_LED_G", "L_EXT", "FB_G1", "FB_G2"}

X0, Y0, X1, Y1 = 56.4, 58.4, W - 0.6, H - 0.6
# the two rails on In2: +12 V over the N-MOSFET, along the top edge and down between the op-amp and the switch; -12 V the rest.
# 0.5 mm apart: with 0.8 a strip of the +5 V plane under them ran along the whole gap, joined at one end only
POS = [(X0, Y0), (X1, Y0), (X1, 62.8), (127.6, 62.8), (127.6, 71.6), (121.8, 71.6), (121.8, 62.8), (112.0, 62.8), (112.0, 61.0),
       (99.6, 61.0), (99.6, 70.2), (66.8, 70.2), (66.8, 75.6), (X0, 75.6)]
NEG = [(X0, 76.1), (67.3, 76.1), (67.3, 70.7), (100.1, 70.7), (100.1, 61.5), (111.5, 61.5), (111.5, 63.3), (121.3, 63.3),
       (121.3, 72.1), (128.1, 72.1), (128.1, 63.3), (X1, 63.3), (X1, Y1), (X0, Y1)]
# and on the top side, where the pulse current flows and the MOSFETs' tabs lose their heat
POS_TOP = [(57.8, 60.6), (96.2, 60.6), (96.2, 69.8), (66.4, 69.8), (66.4, 75.0), (57.8, 75.0)]
NEG_TOP = [(67.8, 71.2), (96.2, 71.2), (96.2, 82.6), (86.4, 82.6), (86.4, 87.4), (74.6, 87.4), (74.6, 75.0), (67.8, 75.0)]


class V15Layout(Layout):
    """v1's Layout, which passes over the parts that are gone and puts the gradient's where they are above."""

    def place(self, ref, x, y, rot=0.0, **kw):
        if ref in GONE or ref in PLACES or ref in TERMINALS:
            return None
        return super().place(ref, x, y, rot, **kw)

    def net_pad_xy(self, ref, net):
        (num,) = [p.GetNumber() for p in self.fps[ref].Pads() if p.GetNetname() == self.n(net)]
        return self.pad_xy(ref, num)

    def check_all_placed(self):
        for ref, (x, y, r) in TERMINALS.items():
            super().place(ref, x, y, r)
        for ref, (x, y, r) in PLACES.items():
            super().place(ref, x, y, r, center=True)
        super().check_all_placed()


def rails(L) -> None:
    for net, inner, top in ((VP, POS, POS_TOP), (VN, NEG, NEG_TOP)):
        L.zone("In2.Cu", net, inner, priority=2, clearance=0.4, min_width=0.3)
        L.zone("F.Cu", net, top, priority=2, clearance=0.4, min_width=0.3)
    # the two layers of each rail joined where the current goes over: at the fuse and beside the MOSFET's tab
    for net, spots in ((VP, [(62.0 + 1.2 * k, 71.8) for k in range(4)] + [(87.2, 62.4 + 1.2 * k) for k in range(6)]),
                       (VN, [(73.0 + 1.2 * k, 71.9) for k in range(3)] + [(88.0, 73.0 + 1.2 * k) for k in range(3)] + [(95.6, 81.8), (94.4, 81.8), (93.2, 81.8), (92.0, 81.8)])):
        for x, y in spots:
            L.via(net, x, y, 0.6, 0.3)
    # the pulse current: each MOSFET's source to the shunt on its own wide copper.  The sense amplifier's two lines are thin and
    # start at the shunt's pads, so that they carry no part of it (a few milliohms of shared trace would count as shunt, and
    # for one sign only)
    (nx, ny), (px, py), (sx, sy), (tx, ty) = (L.pad_xy(*q) for q in (("Q_N", "3"), ("Q_P", "3"), ("R_SENSE", "1"), ("R_SENSE", "2")))
    L.draw("GRAD_X", "F.Cu", [(nx, ny), (100.5, ny), (100.5, 74.6), (sx, 74.6)], 2.0)
    L.draw("GRAD_X", "F.Cu", [(px, py), (100.5, py)], 1.2)
    for pin, net, x, y in (("8", "GRAD_X", sx, sy), ("1", "GRAD_OUT_P", tx, ty)):
        ax, ay = L.pad_xy("U_CS", pin)
        L.draw(net, "F.Cu", [(ax, ay), (ax, y - 1.7 - abs(ax - x)), (x, y - 1.7), (x, y - 1.2)], 0.25)
    # nothing small may cut the rails' copper on the top side
    for area in (POS_TOP, NEG_TOP):
        L.keepout_class("under", "F.Cu", area)
    # the transmit amplifier's exposed pad straight down to the -12 V plane.  Left to the fan-out, one of its four parts got a
    # via that only a 44 mm trace round the amplifier's inputs could reach (v1 has that loop)
    for p in L.fps["U_TX"].Pads():
        if p.GetNumber() == "9":
            x, y = p.GetPosition().x / 1e6 - L.ox, p.GetPosition().y / 1e6 - L.oy
            L.via("-12V_AFE", x, y, 0.6, 0.3)
    L._fanned.add("U_TX.9")
    (x, y), (cx, cy) = L.pad_xy("U_TX", "8"), L.pad_xy("C_TX_DP", "1")
    L.draw("+12V_AFE", "F.Cu", [(cx, cy), (x, cy + x - cx), (x, y)], 0.4)
    # W1's drive stage: +5 V to its capacitor, the output to the transformer's resistor, and from there over the part to the
    # feedback resistor, all on the top side over solid ground
    (x, y), (cx, cy) = L.pad_xy("U_TX_DRV", "7"), L.pad_xy("C_TXD_DP", "1")
    L.draw("+5V_AD3", "F.Cu", [(x, y), (38.2, y), (38.2, cy + 38.2 - cx), (cx, cy)], 0.4)
    L.via("+5V_AD3", 38.2, cy + 38.2 - cx, 0.6, 0.3)
    L._fanned.add("U_TX_DRV.7")
    (x, y), (rx, ry), (fx, fy) = L.pad_xy("U_TX_DRV", "6"), L.pad_xy("R_TXD_S", "1"), L.pad_xy("R_TXD_F", "1")
    L.draw("TXD_OUT", "F.Cu", [(x, y), (rx - 0.8, y), (rx, y - 0.8), (rx, ry)], 0.4)
    L.draw("TXD_OUT", "F.Cu", [(rx, 8.7), (fx + 1.2, 8.7), (fx, 9.9), (fx, fy)], 0.25)
    (x, y), (fx, fy), (gx, gy) = L.pad_xy("U_TX_DRV", "2"), L.pad_xy("R_TXD_F", "2"), L.pad_xy("R_TXD_G", "2")
    L.draw("TXD_INN", "F.Cu", [(x, y), (fx, fy), (gx, gy)], 0.25)
    # the switch's EN (pin 5) tied to VDD (pin 4), straight across under the part
    L.draw(VP, "F.Cu", [L.pad_xy("U_SW", "4"), L.pad_xy("U_SW", "5")], 0.25)
    # the sense amplifier's -12 V and ground pins alternate: a short lead and a via for each
    for pin, net in (("2", VN), ("3", "GND_AD3"), ("4", VN)):
        x, y = L.pad_xy("U_CS", pin)
        L.draw(net, "F.Cu", [(x, y), (111.85, y)], 0.4)
        L.via(net, 111.85, y, 0.6, 0.3)
    L._fanned |= {"U_SW.5", "U_CS.2", "U_CS.3", "U_CS.4"}
    # W2 and CH2 straight down to their connectors on the bottom side, all the way over the -12 V plane
    x, y = L.pad_xy("R_SP1", "1")
    cx, cy = L.pad_xy("J_W2_IN", "1")
    L.draw("W2_VREF", "F.Cu", [(114.65, y), (x, y)], 0.25)
    L.via("W2_VREF", 114.65, y, 0.6, 0.3)
    L.draw("W2_VREF", "B.Cu", [(114.65, y), (114.65, 82.0), (cx, 82.0 + 114.65 - cx), (cx, cy)], 0.25)
    x, y = L.pad_xy("R_MON", "2")
    cx, cy = L.pad_xy("J_CH2_MON", "1")
    L.draw("CH2_MON", "F.Cu", [(x, y), (x, 63.2)], 0.25)
    L.via("CH2_MON", x, 63.2, 0.6, 0.3)
    L.draw("CH2_MON", "B.Cu", [(x, 63.2), (cx, 63.2 + abs(cx - x)), (cx, cy)], 0.25)
    # DIO8: under CH1's trace on the bottom side, then on the top side over solid ground, along the moat
    x, y = L.pad_xy("J_AD3_PLUG", "16")
    L.draw("AD3_GRAD_EN", "B.Cu", [(x, y), (x + 1.27, y + 1.27), (14.6, y + 1.27), (14.6, 48.6), (25.9, 59.9), (28.3, 59.9)], 0.25)
    L.via("AD3_GRAD_EN", 28.3, 59.9, 0.6, 0.3)
    x, y = L.pad_xy("C_RST", "1")
    L.draw("AD3_GRAD_EN", "F.Cu", [(28.3, 59.9), (x - 1.0, 59.9), (x, y)], 0.25)
    # the probe's four control lines: down from the isolator and along the moat, over the isolator's own +5 V plane all the way
    # (v1 has them across the receiver, and over up to five edges of the planes)
    for net, pin, vx, hy, tap in (("SPI_SDI_ISO", "7", 52.1, 53.95, 0.0), ("TR_GATE_ISO", "8", 52.65, 53.35, -1.27),
                                  ("SPI_CS_ISO", "5", 53.2, 52.75, 0.0), ("SPI_SCLK_ISO", "6", 53.75, 52.15, -1.27)):
        x, y = L.net_pad_xy("U_ISO", net)
        L.draw(net, "F.Cu", [(x, y), (vx, y)], 0.25)
        L.via(net, vx, y, 0.45, 0.2)
        cx, cy = L.pad_xy("J_PROBE_CTRL", pin)
        end = [(cx, cy)] if not tap else [(cx + tap, cy - tap), (cx, cy)]
        L.draw(net, "B.Cu", [(vx, y), (vx, hy - 0.6), (vx + 0.6, hy), (cx + tap - 0.6, hy), (cx + tap, hy - 0.6)] + end, 0.25)
    # ground vias: beside the signals that change sides, and in the corners of the top-side pour that nothing else reaches
    for net, x, y in (("GND_AD3", 104.15, 63.3), ("GND_AD3", 105.6, 80.0), ("GND_AD3", 28.3, 61.0), ("GND_AD3", 28.6, 40.0), ("GND_AFE", 78.6, 10.0)):
        L.via(net, x, y, 0.6, 0.3)


SWAPS = {
    "finish": [
        ("from .project import net_clearance_map", "net_clearance_map = V15.clearances"),
        ('for ref, sw in (("U_HBA", "SW_A"), ("U_HBB", "SW_B")):', "for ref, sw in ():"),
        ('L.fine_pitch_area("U_CS")', 'L.fine_pitch_area("U_SW")'),
        ("p3v3 = [(38.4, 17.0), (xa, 17.0), (xa, ya), (60.0, ya), (60.0, 75.4), (40.6, 75.4), (40.6, ya),\n"
         "            (39.6, ya), (39.6, 40.0), (19.0, 40.0), (19.0, 31.0), (38.4, 31.0)]",
         "p3v3 = [(38.4, 17.0), (xa, 17.0), (xa, 40.0), (19.0, 40.0), (19.0, 31.0), (38.4, 31.0)]"),
        ("p5ad3 = [(0.6, 0.6), (xa, 0.6), (xa, 39.4), (39.0, 39.4), (39.0, 76.0), (60.0, 76.0),\n"
         "             (60.0, H - 0.6), (0.6, H - 0.6)]",
         "p5ad3 = [(0.6, 0.6), (xa, 0.6), (xa, ya), (55.6, ya), (55.6, H - 0.6), (0.6, H - 0.6)]"),
        # the +5 V under the probe's control lines reaches past their last pin
        ("(126.6, 51.6), (126.6, AFE[2][1])", "(127.8, 51.6), (127.8, AFE[2][1])"),
        ('L.zone("In2.Cu", "+12V_GRAD", pg, priority=2, clearance=0.4, min_width=0.3)', "V15.rails(L)"),
        ('L.solid_pads({"U_HBA", "U_HBB", "U_LDO", "U_LDO_5V"})', 'L.solid_pads({"Q_N", "Q_P", "U_LDO", "U_LDO_5V"})'),
        ('gates = {"U_LOGIC", "U_INV", "U_OR", "C_INV_DEC", "C_OR_DEC", "C_LOG_DEC"}', "gates = set()"),
        ('analog = {"U_CS", "C_CS_DEC", "U_CMP", "C_CMP_DEC"}', 'analog = {"U_CS", "U_EA", "U_SW", "R_FB2", "R_SP2", "C_EA_N", "C_EA_P", "C_SW_P", "C_SW_N", "C_CS_P"}'),
        ('L.fanout("+3V3_AD3", only=gates, region=p3v3)', 'L.fanout("+12V_GRAD", only=analog, region=V15.POS)'),
        ('L.fanout("+5V_AD3", only=analog, region=p5ad3)', 'L.fanout("-12V_GRAD", only=analog, region=V15.NEG)'),
        ('paths = {"SW_A": (("U_HBA", "6"), ("L_EXT", "1")), "SW_B": (("U_HBB", "6"), ("R_SENSE", "2"))}', 'paths = {"GRAD_OUT_P": (("R_SENSE", "2"), ("J_GRAD_OUT", "1"), ("R_LOAD", "1"))}'),
        ('("L_EXT_OUT", "GRAD_OUT_P", "GRAD_OUT_N", "SHUNT_P", "BAT_GRAD", "BAT_GRAD_F")', '("BAT_GRAD_P", "BAT_GRAD_N")'),
        ('"AD3_GRAD_EN", "AD3_IDLE_CLAMP", "CMP_OUT", "CMP_INP", "W2_VREF", "VSENSE_OUT",',
         '"EA_INN", "EA_INP", "I_SENSE", "GRAD_SEL",'),
        ('"AD3_TR_GATE", "SPI_CS_ISO", "SPI_SCLK_ISO", "SPI_SDI_ISO", "TR_GATE_ISO",', '"AD3_TR_GATE",'),
        ('"HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B", "VBOOT_A", "VBOOT_B",', ""),
        ('"CMP_OUT_N", "AD3_GRAD_EN_N", "LSA_PWM", "LSA_CLAMP", "QP_GATE", "QN_GATE", "QG_GATE",', '"QP_GATE", "QN_GATE",'),
        ('("TXD_OUT", "rf"), ("TXD_INN", "rf"),', ""),               # drawn in rails()
        ('"TXD_U_INN", "TXD_U_OUT", "CHD_VREF",', '"CHD_VREF",'),
        ('"LED_P_A", "LED_N_K", "LED_G_A"', '"LED_P_A", "LED_N_K", "LED_GP_A", "LED_GN_K"'),
        ('grad = [(n, "gsig") for n in paths] + ', "grad = "),      # GRAD_OUT_P's other pad is on its sense line
        ("sig = [(n, \"sig\") for n in", "sig = [(n, \"gsig\") for n in (\"EA_OUT\", \"GATE_DRV\")] + [(n, \"under\") for n in (\"V5_CS\",)] + [(n, \"sig\") for n in"),
        ('L.fanout("+12V_GRAD", skip=epc, region=pg)', 'L.fanout("+12V_GRAD", region=V15.POS)\n        L.fanout("-12V_GRAD", region=V15.NEG)'),
    ],
    "labels": [
        ("from .project import AFE_DATE as DATE, AFE_REV as REV", "DATE, REV = V15.DATE, V15.REV"),
        ('"NMR AFE BOARD"', '"NMR AFE v1.5"'),
        ("proton 18.29 MHz  |  B0 430 mT", "gradient: two 12 V batteries, 0.84 A/V of W2"),
        ('("D_LED_G", "GRAD ON")', '("D_LED_GP", "G +12V ON"), ("D_LED_GN", "G -12V ON")'),
        ('L.label_pins("J_BAT_GRAD", {"1": "+12V", "2": "GND"}, hint=(0.0, -1.0))',
         'L.label_pins("J_BAT_GRAD", {"1": "+12V", "2": "GND", "3": "-12V"}, hint=(0.0, -1.0))'),
    ],
}


def _swapped() -> dict:
    import sys
    ns = dict(vars(A), V15=sys.modules[__name__])
    ns["AFE_CLASSES"] = dict(A.AFE_CLASSES, under=NetClass("under", 0.25, 0.20, via_dia=0.45, via_drill=0.2, layers=(0, 3)))
    for fn, pairs in SWAPS.items():
        src = inspect.getsource(getattr(A, fn))
        for old, new in pairs:
            if src.count(old) != 1:
                raise SystemExit(f"afe_board.{fn}: {old!r} is there {src.count(old)} times, not once")
            src = src.replace(old, new)
        exec(compile(src, f"<v1.5 {fn}>", "exec"), ns)
    return ns


def build(pcb_path, proj_name: str, insts: list[dict], short_map: dict[str, str]):
    ns = _swapped()
    L = V15Layout(proj_name, insts, A.OUTLINE, thickness=1.6, fillet=1.0, short_map=short_map)
    A.place(L)
    if os.environ.get("PLACE_ONLY"):
        L.tidy_silk()
        L.fill_and_save(pcb_path)
        for line in L.report:
            print("   ", line)
        return pcb_path
    return ns["finish"](L, pcb_path)
