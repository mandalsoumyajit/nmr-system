"""The KiCad project for the v1.5 AFE: kicad/NMR_v15_AFE.

    <KiCad 10 python> generate_kicad_v15_afe.py [--sch]

v1's AFE with another gradient driver (docs/Gradient_Driver_v1_5_Options.md, option H): in place of the switching bridge, its
inductor and its logic, one linear loop on two 12 V batteries.  The RF half, the isolators and the AD3's analog interface are
v1's: v1's builder (generate_kicad_projects.py) writes them, with the two gradient sheets and the names replaced.  Every
replacement below must match exactly once, or the build stops.  The layout is afe_v15_board.py.

The board goes through v1's checks (ERC, DRC with schematic parity, sheet layout) and exports.  v1's files are not touched.
The new parts' pins were read from their data sheets: OPA182 (SBOS936E table 6-1), INA241 (SBOSA30D table 5-1),
TMUX7219 (SCDS407F table 4-1), THS3091 (SLOS423K table 6-1), IRLR2905 and AOD409 (DPAK: gate, drain = tab, source).
"""

from __future__ import annotations

import copy
import inspect
import json
import pathlib
import sys

import afe_v15_board as board
import afe_v2_schematic as v2s              # only its symbol helper
import generate_kicad_projects as gk
from pcbgen import board as pcb_board
from pcbgen import fab, fabrication, gate
from pcbgen import project as pj

NAME, REV, DATE = board.NAME, board.REV, board.DATE
SYM_LIB = gk.LIB_DIR / "NMR_v15_AFE.kicad_sym"
FINE = ["U_LDO", "U_LDO_5V", "U_SW"]
G, GND = gk.G, "GND_AD3"
VP, VN, V5 = "+12V_GRAD", "-12V_GRAD", "+5V_AD3"

# what v1's catalog (kicad/parts_catalog.json) does not have: LCSC number, part, maker, footprint, schematic values.
# Stock looked up on 2026-12-27
PARTS = [
    ("C4371168", "OPA182IDR", "Texas Instruments", "SOIC-8_3.9x4.9mm_P1.27mm", ["OPA182IDR"]),
    ("C22427304", "INA241A1IDR", "Texas Instruments", "SOIC-8_3.9x4.9mm_P1.27mm", ["INA241A1IDR"]),
    ("C2862901", "TMUX7219DGKR", "Texas Instruments", "MSOP-8_3x3mm_P0.65mm", ["TMUX7219DGKR"]),
    ("C3010", "IRLR2905TRPBF", "Infineon", "TO-252-2", ["IRLR2905TRPBF"]),
    ("C36220", "AOD409", "Alpha & Omega Semiconductor", "TO-252-2", ["AOD409"]),
    ("C179005", "0454002.MR", "Littelfuse", "Fuse_Littelfuse-NANO2-451_453", ["2A_SlowBlow_Littelfuse_0454002.MR"]),
    ("C32513", "SS54B", "MDD", "D_SMB", ["SS54_40V_5A"]),
    ("C3445246", "FZ470UF25V90RV0113", "KNSCHA", "CP_Elec_10x10.5", ["470uF_25V"]),
    ("C2135", "BAT54C", "Jiangsu Changjing", "SOT-23", ["BAT54C"]),
    ("C17429", "0805W8F1102T5E", "UNI-ROYAL", "R_0805_2012Metric", ["11k_1%"]),
    ("C2933391", "FRC0805F2741TS", "FOJAN", "R_0805_2012Metric", ["2.74k_1%"]),
    ("C107112", "CC0805JRNPO9BN221", "YAGEO", "C_0805_2012Metric", ["220pF_C0G"]),
    ("C181226", "THS3091DDAR", "Texas Instruments", "TI_SO-PowerPAD-8", ["THS3091DDA_+-5V"]),
    ("C2933286", "FRC0805F1101TS", "FOJAN", "R_0805_2012Metric", ["1.1k_1%"]),
    ("C37998", "0805W8F7320T5E", "UNI-ROYAL", "R_0805_2012Metric", ["732R_1%"]),
    ("C480520", "1715734", "Phoenix Contact", "TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal", ["ScrewTerm_+-12V_Grad"]),
]
# v1's choices that JLCPCB had almost run out of on that day (4 and 13 left), and what takes their place: same value, footprint
# and rating, tolerance the same or tighter.  Keyed by v1's schematic value
INSTEAD = {"909R_1%": ("C3013230", "FRC0805F9090TS", "FOJAN"), "1.5nF_C0G_2%": ("C541572", "CC0805FRNPO9BN152", "YAGEO")}
# v1's LNA bias choke, which v1's catalog leaves open and kicad/sourcing.json names.  Ratings from Murata's product page, 2026-12-27
CHOKE = {"comment": "4.7uH RF choke 1210 Murata LQH32CN4R7M53L", "manufacturer": "Murata", "mpn": "LQH32CN4R7M53L",
         "note": "the same part as on v1, soldered by hand, either way round: 4.7 uH 20%, 650 mA, 0.195 ohm max, self-resonance "
                 "43 MHz min; JLCPCB had 1 on 2026-12-27 (C98017)"}


def add_symbols() -> None:
    ic = v2s.ic
    # OUT and -IN drawn as the loop runs; NC pins are unconnected inside the part
    ic("NMR:OPA182", "U", "OPA182IDR", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "TI OPA182 zero-drift op-amp, 5 MHz, 4.5 to 36 V",
       ["2", "3", "4", "1"], ["6", "7", "5", "8"],
       {"1": "NC", "2": "-IN", "3": "+IN", "4": "V-", "5": "NC", "6": "OUT", "7": "V+", "8": "NC"})
    ic("NMR:THS3091", "U", "THS3091DDA", "Package_SO:TI_SO-PowerPAD-8", "TI THS3091 current-feedback amplifier, +-5 to +-15 V; its thermal pad touches no pin",
       ["3", "2", "1", "5", "8"], ["6", "7", "4", "9"],
       {"1": "NC", "2": "-IN", "3": "+IN", "4": "VS-", "5": "NC", "6": "OUT", "7": "VS+", "8": "NC", "9": "PAD"})
    ic("NMR:INA241", "U", "INA241A1IDR", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
       "TI INA241A1 current-sense amplifier, 10 V/V, common mode -5 to 110 V above its GND pin; pin 4 goes to that GND",
       ["8", "1", "2", "4"], ["5", "6", "7", "3"],
       {"1": "IN-", "2": "GND", "3": "REF2", "4": "RSVD", "5": "OUT", "6": "VS", "7": "REF1", "8": "IN+"})
    ic("NMR:TMUX7219", "U", "TMUX7219DGKR", "Package_SO:MSOP-8_3x3mm_P0.65mm",
       "TI TMUX7219 SPDT switch, 4.5 to 44 V (EN high: SEL low joins D and S1, SEL high joins D and S2)",
       ["1", "2", "3", "6"], ["8", "4", "5", "7"],
       {"1": "D", "2": "S1", "3": "GND", "4": "VDD", "5": "EN", "6": "SEL", "7": "VSS", "8": "S2"})
    ic("NMR:BAT54C", "D", "BAT54C", "Package_TO_SOT_SMD:SOT-23", "Dual Schottky diode, common cathode",
       ["1", "2"], ["3"], {"1": "A1", "2": "A2", "3": "K"}, bw=10.16)
    ic("NMR:Schottky", "D", "SS54", "Diode_SMD:D_SMB", "Schottky diode, 40 V 5 A, 150 A surge", ["1"], ["2"], {"1": "K", "2": "A"}, bw=10.16)
    ic("NMR:CP_Elec", "C", "470uF_25V", "Capacitor_SMD:CP_Elec_10x10.5", "Aluminium electrolytic capacitor, pad 1 positive",
       ["1"], ["2"], {"1": "+", "2": "-"}, bw=10.16)
    for sid, val, desc in (("NMR:IRLR2905", "IRLR2905TRPBF", "Infineon IRLR2905 55 V N-MOSFET, DPAK"),
                           ("NMR:AOD409", "AOD409", "AOS AOD409 -60 V P-MOSFET, DPAK")):
        d = copy.deepcopy(gk.MASTER_SYMBOLS["NMR:AO3400A"])
        number = {"D": "2", "S": "3", "G": "1"}
        d.update({"sym_id": sid, "default_val": val, "default_fp": "Package_TO_SOT_SMD:TO-252-2", "descr": desc,
                  "pins": [(number[p[1]],) + tuple(p[1:]) for p in d["pins"]]})
        gk.MASTER_SYMBOLS[sid] = d
    gk.POWER_RAIL_NETS.add(VN)
    d = copy.deepcopy(gk.MASTER_SYMBOLS["NMR:-12V_AFE"])
    d.update({"sym_id": f"NMR:{VN}", "default_val": VN, "descr": f"Global Power/Ground Symbol for {VN}"})
    d["pins"] = [("1", VN) + tuple(d["pins"][0][2:])]
    gk.MASTER_SYMBOLS[f"NMR:{VN}"] = d


def write_library() -> None:
    """v1's symbols and the ones above, written by v1's writer into this project's own library."""
    import tempfile
    saved_syms, saved_dir = gk.MASTER_SYMBOLS, gk.LIB_DIR
    with tempfile.TemporaryDirectory() as tmp:
        gk.MASTER_SYMBOLS = {k: v for k, v in saved_syms.items() if k.startswith("NMR:")}
        gk.LIB_DIR = pathlib.Path(tmp)
        try:
            gk.write_custom_symbol_library()
        finally:
            gk.MASTER_SYMBOLS, gk.LIB_DIR = saved_syms, saved_dir
        SYM_LIB.write_text((pathlib.Path(tmp) / "NMR_Custom.kicad_sym").read_text(encoding="utf-8"), encoding="utf-8")


def tables(proj_dir: pathlib.Path, proj_name: str) -> None:
    pj.write_project(proj_dir, proj_name, SYM_LIB, gk.FP_LIB_DIR, gk.NETCLASSES, board.PATTERNS, gk.DESIGN_RULES)
    pj.write_dru(proj_dir, proj_name, FINE)


# ------------------------------------------------------------------ the two gradient sheets
def gradient_sheets(root: str) -> list:
    s5 = gk.SubSheetBuilder(
        NAME, "afe_gradient_power_stage.kicad_sch", "4_Gradient_Power_Stage",
        "Sheet 5: Two Batteries, Two MOSFETs, Current Shunt and Output", 5, root, gk.det_uuid(f"{NAME}_s5_sym"),
        comment1="The N-MOSFET drives plus current, the P-MOSFET minus; 4.2 A at most",
        comment2="R_SENSE is on the driven side: it also sees a lead shorted to ground",
        ports=["GRAD_X", "GRAD_OUT_P", "GATE_DRV"])
    s5.add_box(12.0, 14.0, 283.0, 170.0, "Gradient Power Stage: +-12 V Batteries, Complementary Source Followers, 50 mOhm Shunt")
    s5.place("NMR:ScrewTerm_3Pin_R", "J_BAT_GRAD", "ScrewTerm_+-12V_Grad", G(12), G(18), {"1": "BAT_GRAD_P", "2": GND, "3": "BAT_GRAD_N"})
    s5.place("NMR:Fuse", "F_GP", "2A_SlowBlow_Littelfuse_0454002.MR", G(32), G(14), {"1": "BAT_GRAD_P", "2": VP},
             fp_override="Fuse:Fuse_Littelfuse-NANO2-451_453")
    s5.place("NMR:Fuse", "F_GN", "2A_SlowBlow_Littelfuse_0454002.MR", G(32), G(26), {"1": "BAT_GRAD_N", "2": VN},
             fp_override="Fuse:Fuse_Littelfuse-NANO2-451_453")
    # a battery connected backwards conducts through its diode and opens its fuse.  D_GN also keeps the -12 V rail
    # from rising above ground through Q_P's body diode while only the +12 V battery is connected
    s5.place("NMR:Schottky", "D_GP", "SS54_40V_5A", G(16), G(40), {"1": VP, "2": GND})
    s5.place("NMR:Schottky", "D_GN", "SS54_40V_5A", G(16), G(50), {"1": GND, "2": VN})
    s5.place("NMR:CP_Elec", "C_GP", "470uF_25V", G(36), G(40), {"1": VP, "2": GND})
    s5.place("NMR:CP_Elec", "C_GN", "470uF_25V", G(36), G(50), {"1": GND, "2": VN})
    s5.place("NMR:R_V", "R_LED_GP", "10k", G(54), G(42), {"1": VP, "2": "LED_GP_A"})
    s5.place("NMR:LED_V", "D_LED_GP", "LED_Green_0805", G(54), G(48), {"2": "LED_GP_A", "1": GND})
    s5.place("NMR:R_V", "R_LED_GN", "10k", G(66), G(42), {"1": VN, "2": "LED_GN_K"})
    s5.place("NMR:LED_V_KT", "D_LED_GN", "LED_Green_0805", G(66), G(48), {"1": "LED_GN_K", "2": GND})
    s5.place("NMR:IRLR2905", "Q_N", "IRLR2905TRPBF", G(62), G(14), {"2": VP, "3": "GRAD_X", "1": "GATE_DRV"})
    s5.place("NMR:AOD409", "Q_P", "AOD409", G(62), G(28), {"2": VN, "3": "GRAD_X", "1": "GATE_DRV"})
    s5.place("NMR:R_Shunt", "R_SENSE", "50mOhm_1W_2512", G(82), G(20), {"1": "GRAD_X", "2": "GRAD_OUT_P"})
    s5.place("NMR:R_V", "R_LOAD", "1.0k", G(90), G(26), {"1": "GRAD_OUT_P", "2": GND})
    s5.place("NMR:ScrewTerm_2Pin", "J_GRAD_OUT", "ScrewTerm_To_Probe_Grad", G(102), G(22), {"1": "GRAD_OUT_P", "2": GND})
    s5.labels("GATE_DRV")

    s6 = gk.SubSheetBuilder(
        NAME, "afe_gradient_loop.kicad_sch", "5_Gradient_Loop_And_AD3_IO",
        "Sheet 6: Current Loop, Direct AD3 2x15 Plug & M3 Holes", 6, root, gk.det_uuid(f"{NAME}_s6_sym"),
        comment1="0.84 A per volt of W2, either sign; CH2 shows 0.5 V per ampere",
        comment2="DIO8 low shorts C_INT: both gates at 0 V, no current, whatever W2 and U_CS say",
        ports=["GRAD_X", "GRAD_OUT_P", "GATE_DRV", "AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE"])
    s6.add_box(12.0, 14.0, 283.0, 170.0, "One Op-Amp Compares W2 with the Measured Current; One Switch Holds It at Rest Between Pulses")
    # the current: 50 mohm x 10 V/V = 0.5 V/A.  Its GND pin is at -12 V, so that the shunt's -6 to +6 V is inside its common-mode
    # range; its references are at ground, so that no current reads 0 V
    s6.place("NMR:INA241", "U_CS", "INA241A1IDR", G(24), G(18),
             {"8": "GRAD_X", "1": "GRAD_OUT_P", "2": VN, "4": VN, "5": "I_SENSE", "6": "V5_CS", "7": GND, "3": GND})
    s6.place("NMR:R", "R_CS5", "4.99R_1%", G(44), G(12), {"1": V5, "2": "V5_CS"})
    s6.place("NMR:R", "R_MON", "49.9R_1%", G(44), G(28), {"1": "I_SENSE", "2": "CH2_MON"})
    s6.place("NMR:Conn_SMA", "J_CH2_MON", "SMA_AD3_CH2_Coax", G(58), G(30), {"1": "CH2_MON", "2": GND})
    # both inputs of the op-amp: W2 x 0.0833 = 0.0997 V/A x the current, 4.2 A at W2's 5 V
    s6.place("NMR:R", "R_FB1", "11k_1%", G(58), G(12), {"1": "I_SENSE", "2": "EA_INN"})
    s6.place("NMR:R_V", "R_FB2", "2.74k_1%", G(66), G(16), {"1": "EA_INN", "2": GND})
    s6.place("NMR:Conn_SMA_R", "J_W2_IN", "SMA_AD3_W2_Coax", G(14), G(38), {"1": "W2_VREF", "2": GND})
    s6.place("NMR:R", "R_SP1", "10k", G(30), G(37), {"1": "W2_VREF", "2": "EA_INP"})
    s6.place("NMR:R_V", "R_SP2", "909R_1%", G(38), G(41), {"1": "EA_INP", "2": GND})
    s6.place("NMR:OPA182", "U_EA", "OPA182IDR", G(84), G(18),
             {"2": "EA_INN", "3": "EA_INP", "4": VN, "6": "EA_OUT", "7": VP, "1": "NC_EA1", "5": "NC_EA5", "8": "NC_EA8"})
    s6.place("NMR:R", "R_G", "499R_1%", G(102), G(14), {"1": "EA_OUT", "2": "GATE_DRV"})
    s6.place("NMR:C", "C_INT", "220pF_C0G", G(84), G(28), {"1": "EA_INN", "2": "EA_OUT"})
    # DIO8 reaches SEL through C_RST: a line that stays high lets go by itself after 9 to 14 ms.  D_RST keeps SEL above
    # -0.5 V when DIO8 falls.  With the AD3 off or not connected SEL is low, and the loop is at rest
    s6.place("NMR:TMUX7219", "U_SW", "TMUX7219DGKR", G(84), G(40),
             {"1": "EA_OUT", "2": "EA_INN", "3": GND, "4": VP, "5": VP, "6": "GRAD_SEL", "7": VN, "8": "NC_SW8"})
    s6.place("NMR:C", "C_RST", "1.0uF_X7R", G(54), G(40), {"1": "AD3_GRAD_EN", "2": "GRAD_SEL"})
    s6.place("NMR:R_V", "R_RST", "10k", G(64), G(44), {"1": "GRAD_SEL", "2": GND})
    s6.place("NMR:BAT54C", "D_RST", "BAT54C", G(54), G(50), {"1": GND, "2": GND, "3": "GRAD_SEL"})
    s6.labels("EA_INN", "EA_INP", "EA_OUT", "GRAD_SEL", "I_SENSE", "V5_CS", "AD3_GRAD_EN", "GRAD_X", "GRAD_OUT_P", "GATE_DRV")
    s6.place("NMR:MCP1700_3V3", "U_REG_3V3", "MCP1700-3302E_3V3", G(56), G(61), {"3": V5, "1": GND, "2": "+3V3_AD3"})
    s6.place("NMR:C_V", "C_3V3_OUT", "1.0uF_3V3_Dec", G(66), G(62), {"1": "+3V3_AD3", "2": GND})
    s6.place("NMR:Conn_AD3_2x15", "J_AD3_PLUG", "AD3_2x15_Direct_Plug", G(20), G(54),
             {"19": GND, "20": GND, "23": V5, "24": "-5V_AD3", "25": GND, "26": GND, "15": "AD3_SPI_CS", "16": "AD3_GRAD_EN",
              "13": "AD3_SPI_SCLK", "11": "AD3_SPI_SDI", "12": "AD3_TR_GATE"})
    for k, (ref, rail) in enumerate((("C_EA_P", VP), ("C_EA_N", VN), ("C_SW_P", VP), ("C_SW_N", VN), ("C_CS_P", "V5_CS"))):
        s6.place("NMR:C_V", ref, "100nF", G(72 + 7 * k), G(56), {"1": rail, "2": GND})
    for h, y, net in (("H1", 40, GND), ("H2", 44, "GND_AFE"), ("H3", 48, GND), ("H4", 52, GND)):
        s6.place("NMR:MountingHole_M3", h, "M3_Standoff", G(106), G(y), {"1": net})
    return [s5, s6]


# ------------------------------------------------------------------ v1's builder with those sheets in it
SWAPS = [
    ('proj_name = "NMR_AFE_Transceiver_Gradient"', f'proj_name = "{NAME}"'),
    ('"NMR AFE Board — Multi-Sheet Hierarchy Overview"', '"NMR AFE Board v1.5 — Multi-Sheet Hierarchy Overview"'),
    ("Domain B — Bang-Bang Gradient Driver & Direct AD3 Plug (GND_AD3)", "Domain B — Linear Gradient Driver & Direct AD3 Plug (GND_AD3)"),
    # W1's drive stage: v1 uses one half of a THS3092 here, and JLCPCB had 3 of them on 2026-12-27.  The THS3091 is the single
    # one; its feedback resistor is TI's for it (SLOS423K table 8-1: 1.15k at a gain of 2, 1k at 5), its gain v1's 2.5
    ("W1 -> 49.9R -> THS3092 x2.5", "W1 -> 49.9R -> THS3091 x2.5"),
    ('"R_TXD_G", "604R_1%"', '"R_TXD_G", "732R_1%"'), ('"R_TXD_F", "909R_1%"', '"R_TXD_F", "1.1k_1%"'),
    # 49.9 ohm in series as on TI's evaluation board (v1 has 4.99): the transformer's load is almost open, and the THS3091 needs it
    # for its phase margin (TI's chart: 38 ohm at 10 pF).  Next to no current flows, so the level stays the same.
    ('"R_TXD_S", "4.99R_1%"', '"R_TXD_S", "49.9R_1%"'),
    ('"NMR:THS3092", "U_TX_DRV", "THS3092DDA_+-5V"', '"NMR:THS3091", "U_TX_DRV", "THS3091DDA_+-5V"'),
    ('''"1": "TXD_OUT", "2": "TXD_INN", "3": "W1_RF_P", "4": "-5V_AD3",
            "5": "GND_AD3", "6": "TXD_U_INN", "7": "TXD_U_OUT", "8": "+5V_AD3", "9": "GND_AD3",''',
     '''"1": "NC_TXD1", "2": "TXD_INN", "3": "W1_RF_P", "4": "-5V_AD3",
            "5": "NC_TXD5", "6": "TXD_OUT", "7": "+5V_AD3", "8": "NC_TXD8", "9": "GND_AD3",'''),
    ('''    s7.place("NMR:R_RL", "R_TXD_U", "909R_1%", G(42), G(38), {"1": "TXD_U_OUT", "2": "TXD_U_INN"})\n''', ""),
    ("pcb_path = afe_board.build(", "pcb_path = V15_BOARD.build("),
]


def builder():
    src = inspect.getsource(gk._build_project_3_afe_board)
    marks = ["    # Sheet 5: Screw-Terminal Gradient Battery", "    # Sheet 7: the AD3's analog interface"]
    if any(src.count(m) != 1 for m in marks):
        raise SystemExit("v1's builder has moved: its sheets 5 to 7 are not where they were")
    a, b = (src.index(m) for m in marks)
    src = src[:a] + "    s5, s6 = V15_SHEETS(root_uuid)\n\n" + src[b:]
    for old, new in SWAPS:
        if src.count(old) != 1:
            raise SystemExit(f"{old!r} is in v1's builder {src.count(old)} times, not once")
        src = src.replace(old, new)
    ns = dict(vars(gk), write_project_tables_and_pro=tables, V15_SHEETS=gradient_sheets, V15_BOARD=board)
    exec(compile(src, "<v1.5 afe>", "exec"), ns)
    return ns["_build_project_3_afe_board"]


def catalog(d: pathlib.Path) -> pathlib.Path:
    """v1's catalog and this board's own parts."""
    out = json.loads(fab.CATALOG.read_text(encoding="utf-8"))
    out["_about"] = "v1's kicad/parts_catalog.json and generate_kicad_v15_afe.py's PARTS"
    for value, (lcsc, mpn, maker) in INSTEAD.items():
        (part,) = [p for p in out["parts"] if value in p["values"]]
        # v1's choice is looked up by the list of values: another list, another part
        part.update({"comment": mpn, "mpn": mpn, "manufacturer": maker, "lcsc": lcsc, "values": [value, f"{value}_v15"]})
    (part,) = [p for p in out["parts"] if "4.7uH_RF_Choke" in p["values"]]
    del part["unresolved"]
    part.update(CHOKE)
    for lcsc, mpn, maker, fp, vals in PARTS:
        out["parts"].append({"comment": mpn, "footprint": fp, "values": vals, "manufacturer": maker, "mpn": mpn, "lcsc": lcsc})
    p = d / "parts_catalog.json"
    p.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def main() -> int:
    gk.SCH_REV, gk.SCH_DATE = REV, DATE
    gk.FINE_PITCH_REFS[NAME] = FINE
    pcb_board.HAND_PADS[NAME] = {"L_BIAS": "Inductor_SMD:L_1210_3225Metric_Pad1.42x2.65mm_HandSolder"}
    fab.TITLES[NAME] = "NMR AFE v1.5: RF transceiver and linear gradient driver"
    add_symbols()
    write_library()
    gk.SCH_ONLY = "--sch" in sys.argv
    p = builder()()
    if gk.SCH_ONLY:
        import generate_kicad_v2 as v2
        r = v2.check(dict(p, insts=[]))
        print(r)
        return 0
    tables(p["dir"], p["name"])                         # saving a board rewrites the project file
    res = gk.check(p)
    checks = {k: res.get(k) for k in gate.CHECK_KEYS}
    (p["dir"] / f"{NAME}.checks.json").write_text(json.dumps(checks, indent=1) + "\n", encoding="utf-8")
    # each trace's length, plane crossings and neighbours: tests/test_v15_afe.py holds the limits
    from tools import emi_audit
    (p["dir"] / f"{NAME}.emi.json").write_text(json.dumps(emi_audit.audit(str(p["dir"] / f"{NAME}.kicad_pcb")), indent=1) + "\n", encoding="utf-8")
    rec = fab.export_assembly(p["dir"], NAME, checks, catalog=catalog(p["dir"]))
    man = fabrication.export_fabrication(p["dir"], NAME, checks)
    c = rec["counts"]
    print(f"   [{NAME}] {checks}")
    print(f"   [{NAME}] assembly: {c['smt_total']} SMT, {c['hand_solder']} hand-solder; no LCSC part: {rec['smt_without_lcsc_part']}")
    print(f"   [{NAME}] fabrication: {fabrication.summary(man)}")
    for m in rec["problems"] + man["problems"]:
        print("   PROBLEM", m)
    bad = sum(checks.values()) + len(rec["problems"]) + len(man["problems"])
    print(f"{NAME}: " + ("clean" if not bad else f"{bad} problems"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
