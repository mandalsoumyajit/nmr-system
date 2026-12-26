"""NMR_AD3_Adapter: a drop-in replacement for Digilent's BNC adapter that gates W1.

    "%ProgramFiles%\\KiCad\\10.0\\bin\\python.exe" ad3_adapter_board.py [--sch]

Why: the AD3's W1 output is noisy even when idle, and the AFE amplifies that noise and leaks it into
the receiver; it is most of the receive noise (measurements/v1_bringup/README.md, "The receive noise
comes from W1").  The AD3 cannot turn W1 off, so this board does, between the AD3 and the W1 cable.

What it keeps of Digilent's adapter (docs/discovery_bnc_sch.pdf, not redistributed here): the 2x15
socket on the AD3 side and the 2x15 header on the AFE side, pin for pin, with pins 21, 22 and 27-30
(W1, W2 and the scope inputs) not passed on; four BNC jacks, W1 and W2 on one edge, CH1 and CH2 on
the other; the 60 x 60 mm outline; the AC/DC jumpers on CH1 and CH2 and the 50/0 ohm one on W2.

What it changes:

* W1 passes through an ADG619 (one SPDT switch, datasheet rev. D: 4 ohm typical, 8.6 at most; on in
  155 ns and off in 90 ns at most; about 46 dB of isolation at 17.5 MHz, figure 12, where 25 is
  enough).  IN high connects W1 (S2); IN low connects 49.9 ohm to ground (S1) instead, so the W1
  cable stays terminated while W1 is off.
* W1 is on if either of two lines is high, through a dual diode; with neither, it is off.
  - TR_GATE (DIO10) covers every 180, and whatever a preparation plays before the T/R frames start.
    It is low for the 90 that opens a CPMG run, which plays in a receive slot (nmr_ad3/cpmg.py).
  - DIO12, which neither AFE uses, is the software's own.  It MUST be high across that 90, or the
    switch blocks it and there is no signal: nmr_ad3 drives it (cpmg.w1_hold, 2026-12-24).  It also
    holds W1 on for the probe's S11, taken with the AFE in receive (calib.tuning_sweep).
  - Timing, worst case: on 0.22 us after either line rises (62 ns of it the diode and its loads, 155
    the switch), off 0.30 us after both fall (206 ns the 4.7k pull-down, 90 the switch).  The software
    leads each 180 by 0.9 us and holds TR_GATE 2 us past it; the echo window opens 48 us later.
* JP_W1 overrides both by hand: a cap on ON or on OFF; no cap, or one parked on a single pin, is
  automatic.
* W1's source resistor is 47 ohm: with the switch's 4 the output is 51 ohm, so the W1 voltage for a
  given pulse changes by 1 %.
* CH1 and CH2 have a 50 ohm termination on a jumper: CH1's replaces the feed-through.

The switch clamps a signal to its supplies while they are off, so it runs from the AD3's own V+ and
V-, which nmr_ad3 turns on before it drives any line and off after it lets go.

Every part is in stock at JLCPCB (tools/jlc_parts.py's search, 2026-12-24): PARTS below.  The BNC
footprint is KiCad's for the Amphenol B6252HB-NPP3G-50; the Kinghelm KH-BNC50-3511 that JLCPCB
stocks has the same holes to 0.05 mm (its drawing, KH-801-0038 rev. B).

The board is its own project: v1's generator (generate_kicad_projects.py, pcbgen/) and v2's
(generate_kicad_v2.py) are imported, not changed, so their boards and v1's full-build gate are
untouched.
"""

from __future__ import annotations

import copy
import json
import pathlib
import sys
import tempfile

import generate_kicad_v2 as v2                       # sets NMR_SCH_ONLY before it imports v1's generator
from pcbgen import project as pj

gk, afe = v2.gk, v2.afe
G = gk.G

NAME = "NMR_AD3_Adapter"
REV, DATE = "1.0", "2026-12-24"
SYM_LIB = gk.LIB_DIR / "NMR_AD3_Adapter.kicad_sym"
GND, VP, VN = "GND_AD3", "+5V_AD3", "-5V_AD3"
BNC_FP = "Connector_Coaxial:BNC_Amphenol_B6252HB-NPP3G-50_Horizontal"
HEADER_FP = "Connector_PinHeader_2.54mm:PinHeader_2x15_P2.54mm_Horizontal"

# the AD3's header, pin by pin (AD3 reference manual p. 5; Digilent's J2)
DIO_PINS = {**{str(15 - 2 * k): f"DIO{k}" for k in range(8)}, **{str(16 - 2 * k): f"DIO{8 + k}" for k in range(8)}}
COMMON = {**DIO_PINS, "17": "TRIG1", "18": "TRIG2", "19": GND, "20": GND, "23": VP, "24": VN, "25": GND, "26": GND}
AD3_PINS = {**COMMON, "21": "W1_RF", "22": "W2_RF", "27": "CH2_RF", "28": GND, "29": "CH1_RF", "30": GND}
AD3_NAMES = {"17": "T1", "18": "T2", "19": "GND", "20": "GND", "21": "W1", "22": "W2", "23": "V+", "24": "V-", "25": "GND",
             "26": "GND", "27": "2+", "28": "2-", "29": "1+", "30": "1-"}
GATE, HOLD = "DIO10", "DIO12"                        # TR_GATE; the software's own W1 enable

PATTERNS = [{"netclass": c, "pattern": q} for c, pats in (("RF", ["W1_RF*", "W2_RF*", "CH1_RF*", "CH2_RF*"]),
                                                         ("PWR", ["+*", "-*", "GND_*"]))
            for p in pats for q in (p, "*/" + p)]
# at most 5 V anywhere: the RF nets need no more than 0.20, which is what the switch's 0.65 mm pitch allows
NETCLASSES = [c for c in pj.NETCLASSES if c["name"] != "RF"] + [pj.netclass("RF", 0.40, 0.20)]
CLEARANCE = {"W1_RF*": 0.20, "W2_RF*": 0.20, "CH1_RF*": 0.20, "CH2_RF*": 0.20, "+*": 0.20, "-*": 0.20, "GND_*": 0.20}

# every part, as searched on JLCPCB on 2026-12-24: LCSC number, part number, maker, footprint, the
# schematic's values for it, note.  Surface-mount parts are JLCPCB's to place, the rest are soldered by hand
PARTS = [
    ("C141957", "ADG619BRMZ-REEL7", "Analog Devices", "MSOP-8_3x3mm_P0.65mm", ["ADG619BRMZ"], "941 in stock"),
    ("C37704", "BAT54C,215", "Nexperia", "SOT-23", ["BAT54C"], ""),
    ("C17714", "0805W8F470JT5E", "UNI-ROYAL", "R_0805_2012Metric", ["47R_1%"], ""),
    ("C17720", "0805W8F499JT5E", "UNI-ROYAL", "R_0805_2012Metric", ["49.9R_1%"], ""),
    ("C17513", "0805W8F1001T5E", "UNI-ROYAL", "R_0805_2012Metric", ["1.0k"], ""),
    ("C17673", "0805W8F4701T5E", "UNI-ROYAL", "R_0805_2012Metric", ["4.7k"], ""),
    ("C49678", "CC0805KRX7R9BB104", "YAGEO", "C_0805_2012Metric", ["100nF_50V"], ""),
    ("C28323", "CL21B105KBFNNNE", "Samsung", "C_0805_2012Metric", ["1.0uF_50V"], ""),
    ("C2837587", "KH-BNC50-3511", "Kinghelm", BNC_FP.split(":")[1], ["BNC_W1", "BNC_W2", "BNC_CH1", "BNC_CH2"],
     "or TE 5227161-9 from Mouser; same holes as the Amphenol B6252HB-NPP3G-50 (none in stock)"),
    ("C22373938", "HC-PM254-8.5H-2x15PW", "Hong Cheng", "PinSocket_2x15_P2.54mm_Horizontal", ["AD3_2x15_Socket"],
     "2,606 in stock; or Sullins PPPC152LJBN-RC, as on the AFE"),
    ("C56434820", "YXY-PZ2.54-2X15PIN-DIPWZ", "YIXINYING", "PinHeader_2x15_P2.54mm_Horizontal", ["AFE_2x15_Header"],
     "or Amphenol 10129382-930001BLF from Mouser; both drawings match the footprint"),
    ("C32713268", "PZ2.54-1x2P", "hanxia", "PinHeader_1x02_P2.54mm_Vertical",
     ["Jumper_W2_0ohm", "Jumper_CH1_50ohm", "Jumper_CH2_50ohm", "Jumper_CH1_DC", "Jumper_CH2_DC"], "with a jumper cap each, C5305; or Wurth 61300211121 and Harwin M7582-05 from Mouser"),
    ("C32713269", "PZ2.54-1x3P", "hanxia", "PinHeader_1x03_P2.54mm_Vertical", ["Jumper_W1_On_Off"], "with a jumper cap, C5305; or Wurth 61300311121 and Harwin M7582-05 from Mouser"),
]


# ------------------------------------------------------------------ symbols and tables
def add_symbols() -> None:
    afe.ic("NMR:ADG619", "U", "ADG619BRMZ", "Package_SO:MSOP-8_3x3mm_P0.65mm",
           "Analog Devices ADG619 SPDT switch, 4 ohm, +-5 V (IN high: D to S2; low: D to S1)",
           ["8", "2", "6"], ["1", "5"],
           {"1": "D", "2": "S1", "3": "GND", "4": "VDD", "5": "NC", "6": "IN", "7": "VSS", "8": "S2"},
           top=["4"], bottom=["3", "7"])
    afe.ic("NMR:BAT54C", "D", "BAT54C", "Package_TO_SOT_SMD:SOT-23", "Dual Schottky diode, common cathode",
           ["1", "2"], ["3"], {"1": "A1", "2": "A2", "3": "K"}, bw=10.16)
    # v1's header symbol with its rows 5.08 apart: W1, W2 and CH2 are labelled right below ground pins
    old = gk.MASTER_SYMBOLS["NMR:Conn_AD3_2x15"]
    afe.ic("NMR:AD3_Header", "J", "AD3_2x15", old["default_fp"], "The AD3's 2x15 header, 2.54 mm, right-angle",
           [str(n) for n in range(1, 30, 2)], [str(n) for n in range(2, 31, 2)],
           {str(n): AD3_NAMES.get(str(n), DIO_PINS.get(str(n), "")) for n in range(1, 31)})
    afe.ic("NMR:Jumper_3Pin", "JP", "Jumper_3Pin", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
           "3-pin jumper", ["1", "2", "3"], [], {"1": "ON", "2": "IN", "3": "OFF"}, bw=10.16)
    for sid in ("NMR:Conn_SMA", "NMR:Conn_SMA_R"):
        s = copy.deepcopy(gk.MASTER_SYMBOLS[sid])
        new = sid.replace("SMA", "BNC")
        s.update({"sym_id": new, "default_val": "BNC_50Ohm", "default_fp": BNC_FP,
                  "descr": "50-ohm BNC jack, right-angle, through-hole (Amphenol B6252HB-NPP3G-50)"})
        gk.MASTER_SYMBOLS[new] = s


def write_library() -> None:
    saved_syms, saved_dir = gk.MASTER_SYMBOLS, gk.LIB_DIR
    with tempfile.TemporaryDirectory() as tmp:
        gk.MASTER_SYMBOLS = {k: v for k, v in saved_syms.items() if k.startswith("NMR:")}
        gk.LIB_DIR = pathlib.Path(tmp)
        try:
            gk.write_custom_symbol_library()
        finally:
            gk.MASTER_SYMBOLS, gk.LIB_DIR = saved_syms, saved_dir
        SYM_LIB.write_text((pathlib.Path(tmp) / "NMR_Custom.kicad_sym").read_text(encoding="utf-8"), encoding="utf-8")


def tables(d: pathlib.Path) -> None:
    pj.write_project(d, NAME, SYM_LIB, gk.FP_LIB_DIR, NETCLASSES, PATTERNS, pj.DESIGN_RULES)
    pj.write_dru(d, NAME, [])


# ------------------------------------------------------------------ schematic
def sheets(root: str) -> list:
    s1 = v2.sheet(NAME, root, "adapter_headers.kicad_sch", "1_AD3_And_AFE_Headers",
                  "Sheet 2: AD3 Socket and AFE Header, Pin for Pin", 2,
                  "As Digilent's BNC adapter: pins 21, 22 and 27-30 are not passed on",
                  "DIO10 = TR_GATE also gates W1; DIO12 lets software hold W1 on")
    s1.add_box(12.0, 14.0, 283.0, 170.0, "Pass-Through of the AD3's 2x15 Header (GND_AD3)")
    s1.place("NMR:AD3_Header", "J_AD3", "AD3_2x15_Socket", G(28), G(36), AD3_PINS)
    s1.place("NMR:AD3_Header", "J_AFE", "AFE_2x15_Header", G(70), G(36), COMMON, fp_override=HEADER_FP)
    s1.labels(*(n for n in set(AD3_PINS.values()) if n not in (GND, VP, VN)))
    for h, y in (("H1", 24), ("H2", 30), ("H3", 36), ("H4", 42)):
        s1.place("NMR:MountingHole_M3", h, "M3_Standoff", G(100), G(y), {"1": GND})

    s2 = v2.sheet(NAME, root, "adapter_w1_switch.kicad_sch", "2_W1_Switch", "Sheet 3: W1 Through the Switch", 3,
                  "W1 on = DIO10 (TR_GATE) high OR DIO12 high; JP_W1 overrides by hand",
                  "DIO12 must be high for the 90 that opens a run: TR_GATE is low then")
    s2.add_box(12.0, 14.0, 283.0, 170.0, "ADG619 Between the AD3's W1 and the W1 Jack: Off in Receive")
    s2.place("NMR:R", "R_W1S", "47R_1%", G(24), G(14), {"1": "W1_RF", "2": "W1_RF_SRC"})
    s2.place("NMR:R", "R_OFF", "49.9R_1%", G(24), G(20), {"1": GND, "2": "W1_RF_OFF"})
    s2.place("NMR:ADG619", "U_SW", "ADG619BRMZ", G(64), G(22),
             {"1": "W1_RF_OUT", "2": "W1_RF_OFF", "3": GND, "4": VP, "5": "NC_SW", "6": "SW_IN", "7": VN, "8": "W1_RF_SRC"})
    s2.place("NMR:Conn_BNC", "J_W1", "BNC_W1", G(96), G(22), {"1": "W1_RF_OUT", "2": GND})
    # the OR: 3.3 V less a diode at 0.7 mA is 3.0 V, and the switch takes 2.4 as high; 4.7k pulls the
    # node low in about 0.1 us.  The 1k into IN limits the current if the switch has no supply
    s2.place("NMR:BAT54C", "D_OR", "BAT54C", G(26), G(38), {"1": HOLD, "2": GATE, "3": "SW_OR"})
    s2.place("NMR:R_V", "R_PD", "4.7k", G(42), G(44), {"1": "SW_OR", "2": GND})
    s2.place("NMR:R", "R_IN", "1.0k", G(54), G(37), {"1": "SW_OR", "2": "SW_IN"})
    s2.place("NMR:R", "R_JP", "1.0k", G(24), G(52), {"1": VP, "2": "JP_ON"})
    # past R_IN, so that OFF cannot short a line of the AD3 to ground; ON gives IN 4.2 V
    s2.place("NMR:Jumper_3Pin", "JP_W1", "Jumper_W1_On_Off", G(52), G(54), {"1": "JP_ON", "2": "SW_IN", "3": GND})
    s2.labels("W1_RF", "W1_RF_SRC", "W1_RF_OFF", "W1_RF_OUT", GATE, HOLD, "SW_OR", "SW_IN", "JP_ON")
    for k, (ref, val, rail) in enumerate((("C_VP1", "100nF_50V", VP), ("C_VP2", "1.0uF_50V", VP),
                                          ("C_VN1", "100nF_50V", VN), ("C_VN2", "1.0uF_50V", VN))):
        s2.place("NMR:C_V", ref, val, G(72 + 8 * k), G(48), {"1": rail, "2": GND})

    s3 = v2.sheet(NAME, root, "adapter_w2_scope.kicad_sch", "3_W2_CH1_CH2", "Sheet 4: W2, CH1 and CH2 Jacks", 4,
                  "CH1, CH2: jumper in = 50 ohm termination; jumper in = DC coupled",
                  "W2: jumper out = 50 ohm source, in = 0 ohm (as Digilent's)")
    s3.add_box(12.0, 14.0, 283.0, 170.0, "The Other Three Channels, as on Digilent's Adapter, with 50 Ohm Terminations")
    s3.place("NMR:R", "R_W2S", "49.9R_1%", G(30), G(12), {"1": "W2_RF", "2": "W2_RF_OUT"})
    s3.place("NMR:Conn_2Pin", "JP_W2_0R", "Jumper_W2_0ohm", G(56), G(13), {"1": "W2_RF", "2": "W2_RF_OUT"})
    s3.place("NMR:Conn_BNC", "J_W2", "BNC_W2", G(92), G(13), {"1": "W2_RF_OUT", "2": GND})
    s3.labels("W2_RF", "W2_RF_OUT")
    for ch, y in (("CH1", 28), ("CH2", 48)):
        i, a, t = f"{ch}_RF_IN", f"{ch}_RF", f"{ch}_RF_T"
        s3.place("NMR:Conn_BNC_R", f"J_{ch}", f"BNC_{ch}", G(12), G(y + 2), {"1": i, "2": GND})
        s3.place("NMR:Conn_2Pin", f"JP_{ch}_50R", f"Jumper_{ch}_50ohm", G(34), G(y + 1), {"1": i, "2": t})
        s3.place("NMR:R_V", f"R_{ch}_T", "49.9R_1%", G(48), G(y + 5), {"1": t, "2": GND})
        s3.place("NMR:C", f"C_{ch}_AC", "100nF_50V", G(66), G(y), {"1": i, "2": a})
        s3.place("NMR:Conn_2Pin", f"JP_{ch}_DC", f"Jumper_{ch}_DC", G(92), G(y + 1), {"1": i, "2": a})
        s3.labels(i, a, t)
    return [s1, s2, s3]


def build_schematic() -> dict:
    d = gk.KICAD_ROOT / NAME
    d.mkdir(parents=True, exist_ok=True)
    tables(d)
    root = gk.det_uuid(f"{NAME}_root")
    return v2.finish(NAME, d, root, sheets(root), "NMR AD3 Adapter - Overview",
                     "Drop-in for Digilent's BNC adapter: W1 is off while the instrument receives",
                     "ADG619 between the AD3's W1 and its jack, on TR_GATE; 50 ohm terminations on CH1 and CH2",
                     [(40.64, 40.64, 116.84, 22.86), (40.64, 76.20, 116.84, 22.86), (40.64, 111.76, 116.84, 22.86)],
                     [(40.64, 28.0, "NMR_AD3_Adapter: between the AD3 and the AFE, v1 or v2")])


# ------------------------------------------------------------------ layout
W = H = 60.0
Y1 = H / 2 - 7 * 2.54                                # pin 1 of both headers: they sit on the centre line
X_SOCKET = 12.9                                      # as the AFE's own socket: its face 0.33 mm inside the edge
X_HEADER = W + 0.8 - 6.58                            # the header's face 0.8 mm outside the edge, so it meets the
#                                                      AFE's socket before the boards meet
BNC_IN = 12.7 + 0.2                                  # the jack's flange just inside the edge
X_W2 = X_CH2 = 22.9
X_W1 = X_CH1 = 44.2                                  # the two that are used, on the AFE's side


def lanes(L) -> None:
    """The pass-through, drawn: each row's odd pin runs straight across on B.Cu and its even pin on
    In2.Cu, stepping past the odd pin between two rows.  In the middle both keep to the row's own
    height (the top two rows dip under the W jacks' pins), so a jumper or a via half a row lower
    clears them all.  Below them the two supplies run side by side."""
    from pcbgen.router import Router
    lo, li, ro, re = X_SOCKET, X_SOCKET - 2.54, X_HEADER, X_HEADER + 2.54
    names = {**DIO_PINS, "17": "TRIG1", "18": "TRIG2"}
    for r in range(9):
        y = Y1 + 2.54 * r
        m = {0: 14.62, 1: 15.17}.get(r, y)
        d = abs(m - y)
        L.draw(names[str(2 * r + 1)], "B.Cu", [(lo, y), (lo + 1.5, y), (lo + 1.5 + d, m), (ro - 1.5 - d, m), (ro - 1.5, y), (ro, y)], 0.25)
        g = y + 1.27
        d = abs(m - g)
        L.draw(names[str(2 * r + 2)], "In2.Cu", [(li, y), (li + 1.27, g), (lo + 1.27, g), (lo + 1.27 + d, m), (ro - 1.27 - d, m),
                                                 (ro - 1.27, g), (re - 1.27, g), (re, y)], 0.25)
    for net, row, pad, dy in ((HOLD, 3, "1", 1.27), (GATE, 5, "2", -1.27)):
        y, (px, py) = Y1 + 2.54 * row, L.pad_xy("D_OR", pad)
        L.draw(net, "In2.Cu", [(25.4, y), (25.4, y + dy)], 0.25)
        L.via(net, 25.4, y + dy)
        L.draw(net, "F.Cu", [(25.4, y + dy), (25.4 + abs(py - y - dy), py), (px, py)], 0.25)
    yv = Y1 + 2.54 * 11
    supply = {VP: [(lo, yv), (15.4, yv), (15.4, 35.0), (51.7, 35.0), (51.7, yv), (ro, yv)],
              VN: [(li, yv), (li + 1.27, yv + 1.27), (16.2, yv + 1.27), (16.2, 36.0), (50.9, 36.0), (50.9, yv + 1.27),
                   (re - 1.27, yv + 1.27), (re, yv)]}
    cells = {}
    for net, pts in supply.items():
        L.draw(net, "B.Cu", pts, 0.40)
        y = {VP: 35.0, VN: 36.0}[net]
        cells[net] = {(3, *L.router.to_idx(*L.g(18.0 + 0.1 * k, y))) for k in range(310)}
    # W1 along the bottom of the lanes and up into its resistor; the switch's middle pins
    L.draw("W1_RF", "F.Cu", [(lo, Y1 + 25.4), (X_W1 - 1.0, Y1 + 25.4), (X_W1, Y1 + 24.4), L.pad_xy("R_W1S", "1")], 0.40)
    # W2 between pins 19 and 21 and up beside the socket, so the ground pins keep the pour around them
    yw, (jx, jy) = Y1 + 25.4, L.pad_xy("JP_W2_0R", "1")
    L.draw("W2_RF", "F.Cu", [(li, yw), (li + 1.27, yw - 1.27), (lo + 1.27, yw - 1.27), (15.6, yw - 2.7), (15.6, jy + jx - 15.6), (jx, jy)], 0.40)
    # ground vias in the strips of pour between the lanes, and in the pocket right of pin 25
    for r in range(2, 9):
        L.via(GND, 48.5, Y1 + 2.54 * r + 1.27)
    L.via(GND, 24.0, Y1 + 2.54 * 8 + 1.27)
    L.via(GND, 15.2, 43.5)
    (x6, y6), (x7, y7), (rx, ry), (cx, cy) = (L.pad_xy(*q) for q in (("U_SW", "6"), ("U_SW", "7"), ("R_IN", "2"), ("C_VN1", "1")))
    L.draw("SW_IN", "F.Cu", [(x6, y6), (x6, ry + 0.6), (x6 - 0.6, ry), (rx, ry)], 0.25)
    L.draw(VN, "F.Cu", [(x7, y7), (x7, y7 + 1.4), (x7 - (cy - y7 - 1.4), cy), (cx, cy)], 0.30)
    joined = {("U_SW", "6"): ("R_IN", "2"), ("U_SW", "7"): ("C_VN1", "1"), ("J_AD3", "22"): ("JP_W2_0R", "1")}
    # the router starts from pads: let it start a supply from anywhere on its lane too
    pad_cells = Router._pad_cells

    def with_lanes(self, pad):
        c = pad_cells(self, pad)
        other = joined.get((pad.GetParentFootprint().GetReference(), pad.GetNumber()))
        if other:
            return set(c) | set(pad_cells(self, L.fps[other[0]].FindPadByNumber(other[1])))
        if pad.GetParentFootprint().GetReference() in ("J_AD3", "J_AFE"):
            for net, more in cells.items():
                if pad.GetNetname() == L.n(net):
                    return set(c) | more
        return c
    Router._pad_cells = with_lanes


def build_board(p: dict) -> pathlib.Path:
    from pcbgen.layout import Layout
    from pcbgen.router import NetClass
    pcb = p["dir"] / f"{NAME}.kicad_pcb"
    L = Layout(NAME, p["insts"], [(0.0, 0.0), (W, 0.0), (W, H), (0.0, H)], thickness=1.6, fillet=1.0,
               short_map=p["short_map"])
    L.place("J_AD3", X_SOCKET, Y1, 0)
    L.place("J_AFE", X_HEADER, Y1, 0)
    L.place("J_W2", X_W2, BNC_IN, 0)
    L.place("J_W1", X_W1, BNC_IN, 0)
    L.place("J_CH2", X_CH2, H - BNC_IN, 180)
    L.place("J_CH1", X_CH1, H - BNC_IN, 180)
    for h, x, y in (("H1", 3.9, 3.9), ("H2", W - 3.9, 3.9), ("H3", 3.9, H - 3.9), ("H4", W - 3.9, H - 3.9)):
        L.place(h, x, y, 0)
    # W1: along the middle from pin 21, up through the switch, which stands with D below its jack's pin
    L.place("U_SW", X_W1 - 0.975, 23.6, 270, center=True)
    L.place("R_W1S", X_W1, 29.4, 90, center=True)
    L.place("R_OFF", 41.4, 18.2, 90, center=True)          # pin 2, S1
    L.place("C_VP1", 37.6, 21.4, 180, center=True)         # pin 4
    L.place("C_VP2", 37.6, 19.0, 180, center=True)
    L.place("C_VN1", 38.8, 28.4, 180, center=True)         # pin 7
    L.place("C_VN2", 38.8, 30.8, 180, center=True)
    L.place("R_IN", 37.6, 23.9, 0, center=True)            # pin 6
    L.place("D_OR", 28.6, Y1 + 4 * 2.54, 0, center=True)
    L.place("R_PD", 30.4, 25.2, 180, center=True)
    L.place("JP_W1", 24.0, Y1 + 6.5 * 2.54, 180, center=True)
    L.place("R_JP", 28.2, Y1 + 7.5 * 2.54, 180, center=True)
    # W2 beside its jack
    L.place("JP_W2_0R", 17.4, Y1 + 4 * 2.54, 0, center=True)
    L.place("R_W2S", 21.4, 21.6, 90, center=True)
    # CH1 and CH2 above their jacks
    for ch, x in (("CH2", X_CH2), ("CH1", X_CH1)):
        L.place(f"JP_{ch}_50R", x + 4.0, 40.6, 0, center=True)
        L.place(f"R_{ch}_T", x + 7.2, 40.6, 90, center=True)
        L.place(f"JP_{ch}_DC", x - 4.6, 40.6, 0, center=True)
        L.place(f"C_{ch}_AC", x, 40.6, 90, center=True)
    L.check_all_placed()

    classes = {
        "rf": NetClass("rf", 0.40, 0.20, via_dia=0.6, via_drill=0.3, layers=(0, 3), via_cost=30.0),
        "sig": NetClass("sig", 0.25, 0.20, via_dia=0.6, via_drill=0.3, layers=(0, 3)),
        "pwr": NetClass("pwr", 0.45, 0.20, via_dia=0.8, via_drill=0.4, layers=(0, 3)),
        "stub": NetClass("stub", 0.40, 0.20),
        "stitch": NetClass("stitch", 0.30, 0.20, via_dia=0.6, via_drill=0.3),
        "neck": NetClass("neck", 0.25, 0.20, layers=(0, 3)),
    }
    L.start_router(classes, net_clearance=CLEARANCE)
    all_board = [(0.6, 0.6), (W - 0.6, 0.6), (W - 0.6, H - 0.6), (0.6, H - 0.6)]
    for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
        L.zone(layer, GND, all_board, priority=1)
    rf = [(n, "rf") for n in ("W1_RF_SRC", "W1_RF_OUT", "W1_RF_OFF", "CH1_RF_IN", "CH1_RF", "CH2_RF_IN", "CH2_RF",
                              "W2_RF_OUT", "W2_RF", "CH1_RF_T", "CH2_RF_T")]
    ctl = [(n, "sig") for n in ("SW_OR", "SW_IN", "JP_ON")]
    L.solid_pads({"U_SW"})
    for ref in ("J_AD3", "J_AFE"):
        L.straight_spokes(ref)
    lanes(L)
    L.fanout(GND, only={"U_SW", "R_OFF", "C_VP1", "C_VP2", "C_VN1", "C_VN2", "R_PD", "R_CH1_T", "R_CH2_T"})
    L.route_all(rf + [(VP, "pwr"), (VN, "pwr")] + ctl)
    L.fanout(GND)
    L.stitch(GND, all_board, pitch=5.0)

    L.text("NMR AD3 ADAPTER", 33.5, 43.4, 0.9, bold=True, reach=8.0)
    L.text(f"Rev {REV}", 33.5, 47.5, 0.8, reach=8.0)
    L.text(DATE, 33.5, 49.3, 0.8, reach=8.0)
    L.text("AD3", 4.0, 9.0, 0.9)
    L.text("AFE", 56.0, 9.0, 0.9)
    for ref, t in (("J_W1", "W1"), ("J_W2", "W2"), ("J_CH1", "CH1"), ("J_CH2", "CH2"),
                   ("JP_W2_0R", "0R"), ("JP_CH1_50R", "50R"), ("JP_CH2_50R", "50R"), ("JP_CH1_DC", "DC"), ("JP_CH2_DC", "DC")):
        L.label_part(ref, t)
    L.label_pins("JP_W1", {"1": "W1 ON", "2": "AUTO", "3": "OFF"}, size=0.8, hint=(-1.0, 0.0))
    L.tidy_silk(fab_refs={r for r in L.fps if r.startswith(("J_", "JP_", "H"))})
    L.prune_dangling()
    L.fill_and_save(pcb)
    for line in L.report:
        print("   ", line)
    return pcb


HEADER_SILK = ("lib_footprint_mismatch: J_AFE's outline runs past the board edge, as a right-angle header's must, "
               "and what cannot be printed is taken off its silkscreen")


def header_silk(x: dict) -> bool:
    d = [i.get("description", "") for i in x.get("items", [])]
    return x.get("type") == "lib_footprint_mismatch" and d == ["Footprint J_AFE"]


def outputs(d: pathlib.Path, checks: dict) -> int:
    """The order files, as v1's boards have them: Gerbers and drills, JLCPCB's BOM and placement list."""
    from pcbgen import fab, fabrication
    cat = d / "parts_catalog.json"
    cat.write_text(json.dumps({"_about": "Written by ad3_adapter_board.py (PARTS)", "parts": [
        {"comment": mpn, "footprint": fp, "values": vals, "manufacturer": maker, "mpn": mpn, "lcsc": lcsc, "note": note}
        for lcsc, mpn, maker, fp, vals, note in PARTS]}, indent=1) + "\n", encoding="utf-8")
    man = fabrication.export_fabrication(d, NAME, checks)
    rec = fab.export_assembly(d, NAME, checks, catalog=cat)
    bad = man["problems"] + rec["problems"] + rec["smt_without_lcsc_part"]
    for x in bad:
        print("      order files:", x)
    print(f"   [{NAME}] order files: {rec['counts']['smt_total']} parts for JLCPCB to place, {rec['counts']['hand_solder']} by hand")
    return len(bad)


def main() -> int:
    gk.SCH_REV, gk.SCH_DATE = REV, DATE
    add_symbols()
    write_library()
    p = build_schematic()
    r = v2.check(p)
    bad = r["erc_errors"] + r["erc_warnings"] + r["sch_layout"] + r["ignored_erc_checks"]
    if "--sch" not in sys.argv:
        import probe_v2_boards as pb
        pcb = build_board(p)
        tables(p["dir"])                             # saving a board rewrites the project file with KiCad's defaults
        pb.accepted = header_silk
        r = pb.drc(NAME, pcb, str(gk.KICAD_CLI))
        r["accepted_why"] = HEADER_SILK
        (p["dir"] / f"{NAME}.pcb_check.json").write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
        bad += r["drc_errors"] + r["drc_warnings"] + r["unconnected"] + r["parity"] + r["ignored_drc_checks"]
        if not bad:
            from pcbgen import gate
            bad += outputs(p["dir"], {k: r.get(k) for k in gate.CHECK_KEYS})
    print(f"{NAME}: " + ("clean" if not bad else f"{bad} problems"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
