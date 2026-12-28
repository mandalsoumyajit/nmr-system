"""
KiCad 10 Multi-Sheet Project Generator for the EECS 397/326/600 Pulsed NMR + Gradient Front-End
================================================================================================
Generates three complete, hierarchical multi-sheet KiCad 10.0 (`10.0.6`) projects on A4 sheets
with double-sided (`F.Cu` + `B.Cu`) component placement, full IC supply-pin decoupling, M3 corner
standoff mounting holes, screw-terminal battery connectors, direct Analog Discovery 3 (`2x15`)
digital plug-in header + coaxial SMA analog connectors, and 100% complete 4-layer PCB routing
(`0` unconnected items in `kicad-cli pcb drc` and `0` violations in `kicad-cli sch erc`):

1. `kicad/NMR_Probe_Main/` (4 A4 Sheets + Double-Sided 4-Layer 0.80 mm PCB):
   - Sheet 1 (`NMR_Probe_Main.kicad_sch`): System Hierarchy Overview & Inter-Sheet Connections
   - Sheet 2 (`probe_rf_match.kicad_sch`): Balanced 100-Ohm RF Probe (`2929SQ-331`, C1, C_TRIM, C2A, C2B)
   - Sheet 3 (`probe_duplexer_baluns.kicad_sch`): `ADGS5412BCPZ` Duplexer (with full VDD/VSS/VL decoupling C3..C8), `PWB2010L` Baluns, & M2 Mounting Holes (`H1..H4`)
   - Sheet 4 (`probe_bottom_gradient.kicad_sch`): Bottom 6-Wire z-Gradient Coil (L2+L3+L4), 4x 6A RF Choke Ferrite Beads (`FB1..FB4`), & Screw Terminal `J_GRAD_IN`

2. `kicad/NMR_Probe_Aux_Top/` (2 A4 Sheets + 4-Layer 0.80 mm PCB):
   - Sheet 1 (`NMR_Probe_Aux_Top.kicad_sch`): Top Auxiliary Probe Overview
   - Sheet 2 (`aux_top_gradient_coil.kicad_sch`): Top 6-Wire z-Gradient Coil (L2+L3+L4) & 2x 6A RF Choke Ferrite Beads (`FB1, FB2`)

3. `kicad/NMR_AFE_Transceiver_Gradient/` (6 A4 Sheets + Double-Sided 4-Layer 1.60 mm Compact PCB):
   - Sheet 1 (`NMR_AFE_Transceiver_Gradient.kicad_sch`): Dual-Domain AFE Architecture Overview (`GND_AFE` vs `GND_AD3`)
   - Sheet 2 (`afe_rf_transmitter.kicad_sch`): Galvanically Isolated `THS3092DDA` BTL RF Transmitter + Supply Decoupling (`C_TX_DP/DN`, `C_TX_BP/BN`)
   - Sheet 3 (`afe_rf_receiver_case5.kicad_sch`): Case 5 RF Receiver (`GALI-74+` LNA + 2-Stage `AD8045` MFB BPF + `PWB1040L`) + Supply Decoupling (`C_LNA_DEC`, `C_BPF1_DEC/BLK`, `C_BPF2_DEC/BLK`)
   - Sheet 4 (`afe_power_and_isolation.kicad_sch`): Screw Terminal `J_BAT_AFE`, Dual `LT3042EDD` LDOs (`+10.0 V` RX & `+5.0 V` Iso Logic), `ISO7740DW` SPI Isolator + Full Decoupling
   - Sheet 5 (`afe_gradient_hbridge_stage.kicad_sch`): Screw Terminals (`J_BAT_GRAD`, `J_GRAD_OUT`), Dual-`EPC2152` Full-Bridge (with `VDD` & `VIN` Decoupling), Murata `1410475C` (100 uH), & 6A RF Ferrite Beads
   - Sheet 6 (`afe_gradient_bangbang_ctrl.kicad_sch`): Direct AD3 `2x15` Plug-In Connector (`J_AD3_PLUG`), Coaxial SMA Analog Ports (`J_W2_IN`, `J_CH2_MON`), `MCP1700-3302E` +3.3V LDO, `INA240A1D` + `TLV3501AID` + `74LVC08AD` Bang-Bang Controller (all with dedicated decoupling), & 4x Corner M3 Standoff Holes (`H1..H4`)
"""

from __future__ import annotations

import heapq
import json
import math
import os
import pathlib
import subprocess
import sys
import uuid

WORKDIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(WORKDIR))

import pcbnew  # noqa: E402  (KiCad's own Python: run this script with KiCad's python.exe)

from pcbgen import afe_board, custom_parts, netlist, probe_boards  # noqa: E402
from pcbgen.timing import stage, summary  # noqa: E402
from pcbgen import gate  # noqa: E402
from pcbgen import fab  # noqa: E402
from pcbgen import fabrication  # noqa: E402
from pcbgen import kicad_install  # noqa: E402
from pcbgen import board as pcb_board  # noqa: E402
from pcbgen.project import (AFE_DATE, AFE_REV, DATE, DESIGN_RULES, NETCLASS_PATTERNS, NETCLASSES,  # noqa: E402
                            PROBE_MAIN_DATE, PROBE_MAIN_REV, REV,
                            write_dru, write_project)

KICAD_ROOT = WORKDIR / "kicad"
LIB_DIR = KICAD_ROOT / "libraries"
FP_LIB_DIR = LIB_DIR / "NMR_Custom.pretty"
MODEL_DIR = LIB_DIR / "NMR_Custom.3dshapes"
MODEL_VAR = "${KIPRJMOD}/../libraries/NMR_Custom.3dshapes"
KICAD_CLI = kicad_install.KICAD_CLI

for d in [KICAD_ROOT, LIB_DIR, FP_LIB_DIR, MODEL_DIR]:
    d.mkdir(parents=True, exist_ok=True)
pcb_board.CUSTOM_FP_DIR = FP_LIB_DIR


def det_uuid(seed: str) -> str:
    """Deterministic UUIDv5 for reproducible KiCad files."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"nmr_eecs397_v3_{seed}"))


# ===========================================================================
# PART 1: Footprints and 3D models for parts KiCad's library does not carry
# ===========================================================================
def write_custom_footprints() -> None:
    """Datasheet land patterns (pcbgen/custom_parts.py) and the gradient turns."""
    for old in FP_LIB_DIR.glob("*.kicad_mod"):
        old.unlink()
    custom_parts.write_all(FP_LIB_DIR, MODEL_DIR, MODEL_VAR, probe_boards.PADDLE_HALF)
    pcb_board.write_fixed_copies(FP_LIB_DIR)
    probe_boards.write_loop_footprints(FP_LIB_DIR)


# ===========================================================================
# PART 2: Multi-Sheet Hierarchical KiCad 10 Schematic Builder (A4 Pages)
# ===========================================================================
def G(n: int | float) -> float:
    """Converts integer/half-integer 100-mil (2.54 mm) schematic grid units to mm."""
    return round(n * 2.54, 3)


POWER_RAIL_NETS = {
    "+12V_AFE", "-12V_AFE", "+5V_AFE", "+10V_LT3042",
    "+12V_GRAD", "+5V_AD3", "-5V_AD3", "+3V3_AD3", "GND_AFE", "GND_AD3",
}


def get_master_symbol_defs() -> dict[str, dict]:
    """Returns the dictionary of all symbol definitions used across the three projects.
    All pin coordinates are exact multiples of 2.54 mm (100-mil schematic grid),
    with functional left-to-right signal flow and vertical top-to-bottom DC/shunt variants."""
    defs: dict[str, dict] = {}

    def define(
        sid: str,
        pref: str,
        val: str,
        fp: str,
        pins: list,
        bw: float = 10.16,
        bh: float = 10.16,
        descr: str = "",
        hide_pins: bool = False,
        pin_len: float = 2.54,
        gfx: list[str] | None = None,
        orient: str = "H",
    ) -> None:
        defs[sid] = {
            "sym_id": sid,
            "ref_prefix": pref,
            "default_val": val,
            "default_fp": fp,
            "pins": pins,
            "box_w": bw,
            "box_h": bh,
            "descr": descr or val,
            "hide_pins": hide_pins,
            "pin_len": pin_len,
            "gfx": gfx,
            "orient": orient,
        }

    # --- 1. Horizontal Resistors & Ferrite Beads (Pin 1 Left -5.08, Pin 2 Right +5.08) ---
    r_h_gfx = [
        "\t\t\t\t(rectangle (start -2.54 1.016) (end 2.54 -1.016) (stroke (width 0.254) (type default)) (fill (type background)))"
    ]
    for sid, pref, val, fp, desc in [
        ("NMR:R", "R", "R", "Resistor_SMD:R_0805_2012Metric", "Resistor"),
        ("NMR:R_Shunt", "R", "50m", "Resistor_SMD:R_2512_6332Metric", "Current Sense Shunt Resistor 2512"),
        ("NMR:FerriteBead", "FB", "74279226101_100R_6A", "Inductor_SMD:L_1812_4532Metric", "High-Current RF Choke Ferrite Bead (6A, 100 Ohm @ 100 MHz)"),
    ]:
        define(
            sid, pref, val, fp,
            [("1", "1", -5.08, 0.0, 0, "passive"), ("2", "2", 5.08, 0.0, 180, "passive")],
            bw=5.08, bh=2.032, descr=desc, hide_pins=True, pin_len=2.54, gfx=r_h_gfx, orient="H",
        )
        define(
            f"{sid}_RL", pref, val, fp,
            [("1", "1", 5.08, 0.0, 180, "passive"), ("2", "2", -5.08, 0.0, 0, "passive")],
            bw=5.08, bh=2.032, descr=desc + " (Right-to-Left)", hide_pins=True, pin_len=2.54, gfx=r_h_gfx, orient="H",
        )

    # --- 1b. Horizontal diode, anode left (pin 2) and cathode right (pin 1), the SOD-323 footprint's
    # numbering; _RL is the same part drawn cathode left, for the reversed half of a crossed pair ---
    for sid, sgn, pins in (
        ("NMR:D", 1.0, [("2", "A", -5.08, 0.0, 0, "passive"), ("1", "K", 5.08, 0.0, 180, "passive")]),
        ("NMR:D_RL", -1.0, [("1", "K", -5.08, 0.0, 0, "passive"), ("2", "A", 5.08, 0.0, 180, "passive")]),
    ):
        b, t = -1.27 * sgn, 1.27 * sgn         # triangle base (anode side) and tip (cathode bar)
        d_gfx = [
            f"\t\t\t\t(polyline (pts (xy {b} 1.27) (xy {b} -1.27) (xy {t} 0) (xy {b} 1.27)) (stroke (width 0.254) (type default)) (fill (type background)))",
            f"\t\t\t\t(polyline (pts (xy {t} 1.27) (xy {t} -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))",
            f"\t\t\t\t(polyline (pts (xy -2.54 0) (xy -1.27 0)) (stroke (width 0.20) (type default)) (fill (type none)))",
            f"\t\t\t\t(polyline (pts (xy 1.27 0) (xy 2.54 0)) (stroke (width 0.20) (type default)) (fill (type none)))",
        ]
        define(sid, "D", "BAS16J", "Diode_SMD:D_SOD-323", pins, bw=5.08, bh=2.54,
               descr="Nexperia BAS16J 100 V 250 mA switching diode, SOD-323F, Cd 1.5 pF", hide_pins=True,
               pin_len=2.54, gfx=d_gfx, orient="H")

    # --- 1c. Vertical LED (supply indicators), pin 1 cathode as the LED_0805 footprint: _V anode at the top
    # (a positive rail, current down to ground), _V_KT cathode at the top (a negative rail) ---
    for sid, sgn, pins in (
        ("NMR:LED_V", 1.0, [("2", "A", 0.0, 5.08, 270, "passive"), ("1", "K", 0.0, -5.08, 90, "passive")]),
        ("NMR:LED_V_KT", -1.0, [("1", "K", 0.0, 5.08, 270, "passive"), ("2", "A", 0.0, -5.08, 90, "passive")]),
    ):
        b, t = 1.27 * sgn, -1.27 * sgn         # triangle base (anode side) and tip (cathode bar)
        arrow = "\t\t\t\t(polyline (pts (xy -1.4 {0}) (xy -2.5 {1})) (stroke (width 0.20) (type default)) (fill (type none)))"
        head = "\t\t\t\t(polyline (pts (xy -2.0 {0}) (xy -2.5 {0}) (xy -2.5 {1})) (stroke (width 0.20) (type default)) (fill (type none)))"
        led_gfx = [
            f"\t\t\t\t(polyline (pts (xy -1.27 {b}) (xy 1.27 {b}) (xy 0 {t}) (xy -1.27 {b})) (stroke (width 0.254) (type default)) (fill (type background)))",
            f"\t\t\t\t(polyline (pts (xy -1.27 {t}) (xy 1.27 {t})) (stroke (width 0.254) (type default)) (fill (type none)))",
            "\t\t\t\t(polyline (pts (xy 0 2.54) (xy 0 1.27)) (stroke (width 0.20) (type default)) (fill (type none)))",
            "\t\t\t\t(polyline (pts (xy 0 -1.27) (xy 0 -2.54)) (stroke (width 0.20) (type default)) (fill (type none)))",
            arrow.format(0.4, -0.7), head.format(-0.7, -0.2), arrow.format(1.3, 0.2), head.format(0.2, 0.7),
        ]
        define(sid, "D", "LED_Green_0805", "LED_SMD:LED_0805_2012Metric", pins, bw=2.54, bh=5.08,
               descr="Supply indicator LED, green, 0805", hide_pins=True, pin_len=2.54, gfx=led_gfx, orient="V")

    # --- 2. Vertical Resistor (Pin 1 Top +5.08, Pin 2 Bottom -5.08) ---
    r_v_gfx = [
        "\t\t\t\t(rectangle (start -1.016 2.54) (end 1.016 -2.54) (stroke (width 0.254) (type default)) (fill (type background)))"
    ]
    define(
        "NMR:R_V", "R", "R", "Resistor_SMD:R_0805_2012Metric",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=2.032, bh=5.08, descr="Vertical Resistor (Top-to-Bottom DC/Shunt Path)",
        hide_pins=True, pin_len=2.54, gfx=r_v_gfx, orient="V",
    )

    # --- 3. Horizontal & Vertical Capacitors (True Parallel-Plate Graphics) ---
    c_h_gfx = [
        "\t\t\t\t(polyline (pts (xy -0.889 -2.286) (xy -0.889 2.286)) (stroke (width 0.35) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy 0.889 -2.286) (xy 0.889 2.286)) (stroke (width 0.35) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -2.54 0) (xy -0.889 0)) (stroke (width 0.20) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy 0.889 0) (xy 2.54 0)) (stroke (width 0.20) (type default)) (fill (type none)))",
    ]
    c_v_gfx = [
        "\t\t\t\t(polyline (pts (xy -2.286 0.889) (xy 2.286 0.889)) (stroke (width 0.35) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -2.286 -0.889) (xy 2.286 -0.889)) (stroke (width 0.35) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy 0 2.54) (xy 0 0.889)) (stroke (width 0.20) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy 0 -0.889) (xy 0 -2.54)) (stroke (width 0.20) (type default)) (fill (type none)))",
    ]
    ctrim_v_gfx = c_v_gfx + [
        "\t\t\t\t(polyline (pts (xy -2.286 -2.032) (xy 2.286 2.032)) (stroke (width 0.22) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy 1.27 2.032) (xy 2.286 2.032) (xy 2.286 1.016)) (stroke (width 0.22) (type default)) (fill (type none)))",
    ]
    define(
        "NMR:C", "C", "C", "Capacitor_SMD:C_0805_2012Metric",
        [("1", "1", -5.08, 0.0, 0, "passive"), ("2", "2", 5.08, 0.0, 180, "passive")],
        bw=5.08, bh=4.572, descr="Non-Magnetic Ceramic Capacitor (Horizontal)",
        hide_pins=True, pin_len=2.54, gfx=c_h_gfx, orient="H",
    )
    define(
        "NMR:C_V", "C", "C", "Capacitor_SMD:C_0805_2012Metric",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=4.572, bh=5.08, descr="Non-Magnetic Ceramic Capacitor (Vertical Shunt/Decoupling)",
        hide_pins=True, pin_len=2.54, gfx=c_v_gfx, orient="V",
    )
    define(
        "NMR:C_Trim", "C", "5-30pF_Trim", "Capacitor_SMD:C_Trimmer_Voltronics_JZ",
        [("1", "1", -5.08, 0.0, 0, "passive"), ("2", "2", 5.08, 0.0, 180, "passive")],
        bw=5.08, bh=4.572, descr="Non-Magnetic SMD Trimmer Capacitor",
        hide_pins=True, pin_len=2.54, gfx=c_h_gfx, orient="H",
    )
    define(
        "NMR:C_Trim_V", "C", "5-30pF_Trim", "Capacitor_SMD:C_Trimmer_Voltronics_JZ",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=4.572, bh=5.08, descr="Non-Magnetic SMD Trimmer Capacitor (Vertical)",
        hide_pins=True, pin_len=2.54, gfx=ctrim_v_gfx, orient="V",
    )

    # --- 4. Horizontal & Vertical Inductors (True 4-Arc Coil Graphics) ---
    l_h_gfx = [
        "\t\t\t\t(arc (start -2.54 0) (mid -1.905 0.889) (end -1.27 0) (stroke (width 0.28) (type default)) (fill (type none)))",
        "\t\t\t\t(arc (start -1.27 0) (mid -0.635 0.889) (end 0 0) (stroke (width 0.28) (type default)) (fill (type none)))",
        "\t\t\t\t(arc (start 0 0) (mid 0.635 0.889) (end 1.27 0) (stroke (width 0.28) (type default)) (fill (type none)))",
        "\t\t\t\t(arc (start 1.27 0) (mid 1.905 0.889) (end 2.54 0) (stroke (width 0.28) (type default)) (fill (type none)))",
    ]
    l_v_gfx = [
        "\t\t\t\t(arc (start 0 2.54) (mid 0.889 1.905) (end 0 1.27) (stroke (width 0.28) (type default)) (fill (type none)))",
        "\t\t\t\t(arc (start 0 1.27) (mid 0.889 0.635) (end 0 0) (stroke (width 0.28) (type default)) (fill (type none)))",
        "\t\t\t\t(arc (start 0 0) (mid 0.889 -0.635) (end 0 -1.27) (stroke (width 0.28) (type default)) (fill (type none)))",
        "\t\t\t\t(arc (start 0 -1.27) (mid 0.889 -1.905) (end 0 -2.54) (stroke (width 0.28) (type default)) (fill (type none)))",
    ]
    for sid, val, fp, desc in [
        ("NMR:L_Coil", "2929SQ-331", "NMR_Custom:Coilcraft_2929SQ", "Coilcraft 2929SQ-331 330nH RF Probe Coil"),
        ("NMR:L_Ballast", "1410460C_100uH", "NMR_Custom:Murata_1410460C", "Murata 1410460C 100uH 6.0A 33mOhm radial inductor (KMP_1400C)"),
        ("NMR:L_Choke", "4.7uH", "Inductor_SMD:L_1210_3225Metric", "RF Bias Choke Inductor"),
        ("NMR:L_GradTurn_L2", "Grad_Turn_L2", "NMR_Custom:Planar_GradTurn_L2_In1Cu", "PCB Copper Gradient Coil Turn on L2 (In1.Cu)"),
        ("NMR:L_GradTurn_L3", "Grad_Turn_L3", "NMR_Custom:Planar_GradTurn_L3_In2Cu", "PCB Copper Gradient Coil Turn on L3 (In2.Cu)"),
        ("NMR:L_GradTurn_L4", "Grad_Turn_L4", "NMR_Custom:Planar_GradTurn_L4_BCu", "PCB Copper Gradient Coil Turn on L4 (B.Cu)"),
    ]:
        define(
            sid, "L", val, fp,
            [("1", "1", -5.08, 0.0, 0, "passive"), ("2", "2", 5.08, 0.0, 180, "passive")],
            bw=5.08, bh=2.54, descr=desc, hide_pins=True, pin_len=2.54, gfx=l_h_gfx, orient="H",
        )
    define(
        "NMR:L_Coil_V", "L", "2929SQ-331", "NMR_Custom:Coilcraft_2929SQ",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=2.54, bh=5.08, descr="Coilcraft 2929SQ-331 330nH RF Probe Coil (Vertical)",
        hide_pins=True, pin_len=2.54, gfx=l_v_gfx, orient="V",
    )
    define(
        "NMR:L_Choke_V", "L", "4.7uH", "Inductor_SMD:L_1210_3225Metric",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=2.54, bh=5.08, descr="RF Bias Choke Inductor (Vertical)",
        hide_pins=True, pin_len=2.54, gfx=l_v_gfx, orient="V",
    )

    # --- 5. Connectors (Left-Facing for Right Edge & Right-Facing `_R` for Left Edge) ---
    define(
        "NMR:MountingHole_M3", "H", "M3_Standoff", "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
        [("1", "GND", -5.08, 0.0, 0, "passive")],
        bw=5.08, bh=3.81, descr="M3 Corner Standoff Mounting Hole (3.2 mm Drill)",
    )
    for base_sid, val, fp, p1_name, p2_name, desc in [
        ("NMR:Conn_SMA", "SMA_50Ohm", "Connector_Coaxial:SMA_Amphenol_132134_Vertical", "SIG", "GND", "50-Ohm Coaxial SMA Jack, PCB Vertical, Through-Hole"),
        ("NMR:ScrewTerm_2Pin", "ScrewTerm_2Pin", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal", "P1", "P2", "2-Pin High-Current 5.08mm Screw Terminal Block"),
        ("NMR:Conn_2Pin", "Conn_2Pin", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", "P1", "P2", "2-Pin Inter-Board Gradient Header"),
    ]:
        define(
            base_sid, "J", val, fp,
            [("1", p1_name, -7.62, 2.54, 0, "passive"), ("2", p2_name, -7.62, -2.54, 0, "passive")],
            bw=10.16, bh=8.89, descr=desc,
        )
        define(
            f"{base_sid}_R", "J", val, fp,
            [("1", p1_name, 7.62, 2.54, 180, "passive"), ("2", p2_name, 7.62, -2.54, 180, "passive")],
            bw=10.16, bh=8.89, descr=desc + " (Right-Facing Input)",
        )

    define(
        "NMR:ScrewTerm_3Pin", "J", "ScrewTerm_3Pin", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
        [
            ("1", "V+", -7.62, 5.08, 0, "passive"),
            ("2", "GND", -7.62, 0.0, 0, "passive"),
            ("3", "V-", -7.62, -5.08, 0, "passive"),
        ],
        bw=10.16, bh=15.24, descr="3-Pin Bipolar Battery 5.08mm Screw Terminal Block",
    )
    define(
        "NMR:ScrewTerm_3Pin_R", "J", "ScrewTerm_3Pin", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
        [
            ("1", "V+", 7.62, 5.08, 180, "passive"),
            ("3", "V-", 7.62, 0.0, 180, "passive"),
            ("2", "GND", 7.62, -5.08, 180, "passive"),
        ],
        bw=10.16, bh=15.24, descr="3-Pin Bipolar Battery 5.08mm Screw Terminal Block (Right-Facing)",
    )

    # Board-to-board stacking header (2 x 2, 2.54 mm): pins soldered through both probe boards,
    # two pins per gradient lead
    for sfx, px_, ang_ in (("", -7.62, 0), ("_R", 7.62, 180)):
        define(
            f"NMR:Conn_Stack_2x2{sfx}", "J", "Stack_2x2", "Connector_PinHeader_2.54mm:PinHeader_2x02_P2.54mm_Vertical",
            [("1", "A", px_, 5.08, ang_, "passive"), ("2", "A", px_, 2.54, ang_, "passive"),
             ("3", "B", px_, -2.54, ang_, "passive"), ("4", "B", px_, -5.08, ang_, "passive")],
            bw=10.16, bh=15.24, descr="2x2 2.54 mm board-stacking header (gradient interconnect)",
        )

    conn8_order = ["1", "2", "3", "5", "6", "7", "8", "4"]
    define(
        "NMR:Conn_8Pin", "J", "Conn_8Pin", "Connector_IDC:IDC-Header_2x04_P2.54mm_Vertical",
        [(pnum, f"P{pnum}", -10.16, (3.5 - idx) * 5.08, 0, "passive") for idx, pnum in enumerate(conn8_order)],
        bw=15.24, bh=40.64, descr="8-Pin Control & Isolated Supply Header (Left-Facing)",
    )
    define(
        "NMR:Conn_8Pin_R", "J", "Conn_8Pin", "Connector_IDC:IDC-Header_2x04_P2.54mm_Vertical",
        [(pnum, f"P{pnum}", 10.16, (3.5 - idx) * 5.08, 180, "passive") for idx, pnum in enumerate(conn8_order)],
        bw=15.24, bh=40.64, descr="8-Pin Control & Isolated Supply Header (Right-Facing)",
    )

    # Analog Discovery 3 / Discovery BNC Adapter 2x15 Connector Symbol (Exact 1..29 odd left / 2..30 even right per discovery_bnc_sch.pdf)
    ad3_sym_pins = []
    ad3_left = [
        ("1", "DIO_7"), ("3", "DIO_6"), ("5", "DIO_5"), ("7", "DIO_4"), ("9", "DIO_3"),
        ("11", "DIO_2"), ("13", "DIO_1"), ("15", "DIO_0"), ("17", "TRIG_1"), ("19", "GND"),
        ("21", "VOUT_AWG1"), ("23", "VOUT5V0_USR"), ("25", "GND"), ("27", "VIN_SC2_P"), ("29", "VIN_SC1_P"),
    ]
    ad3_right = [
        ("2", "DIO_15"), ("4", "DIO_14"), ("6", "DIO_13"), ("8", "DIO_12"), ("10", "DIO_11"),
        ("12", "DIO_10"), ("14", "DIO_9"), ("16", "DIO_8"), ("18", "TRIG_2"), ("20", "GND"),
        ("22", "VOUT_AWG2"), ("24", "VOUT-5V0_USR"), ("26", "GND"), ("28", "SGND"), ("30", "SGND"),
    ]
    for i in range(15):
        y_pos = (7 - i) * 2.54
        ad3_sym_pins.append((ad3_left[i][0], ad3_left[i][1], -15.24, y_pos, 0, "passive"))
        ad3_sym_pins.append((ad3_right[i][0], ad3_right[i][1], 15.24, y_pos, 180, "passive"))
    define(
        "NMR:Conn_AD3_2x15", "J", "AD3_2x15_Direct_Plug", "Connector_PinSocket_2.54mm:PinSocket_2x15_P2.54mm_Horizontal",
        ad3_sym_pins, bw=25.40, bh=40.64, descr="Digilent Analog Discovery 3 Direct 2x15 Right-Angle Socket",
    )

    # --- 6. Wideband Baluns & Active ICs (Functional Left-to-Right Signal Flow on 2.54 mm Grid) ---
    define(
        "NMR:PWB_Balun", "T", "PWB2010L", "NMR_Custom:Coilcraft_PWB",
        [
            ("1", "PRI_1", -12.70,  5.08, 0, "passive"),
            ("2", "PRI_CT", -12.70, 0.00, 0, "passive"),
            ("3", "PRI_3", -12.70, -5.08, 0, "passive"),
            ("6", "SEC_6",  12.70,  5.08, 180, "passive"),
            ("5", "SEC_CT", 12.70,  0.00, 180, "passive"),
            ("4", "SEC_4",  12.70, -5.08, 180, "passive"),
        ],
        bw=20.32, bh=15.24, descr="Coilcraft PWB Series Wideband RF Balun / Transformer",
    )
    # the same part drawn the other way round, for a balun whose balanced winding faces left: the
    # secondary (6, 4) on the left, its centre tap (5) on the bottom edge (left of the value text)
    # where its ground symbol hangs clear of the two lines, the primary (3, 2, 1) on the right
    define(
        "NMR:PWB_Balun_R", "T", "PWB2010L", "NMR_Custom:Coilcraft_PWB",
        [
            ("6", "SEC_6", -12.70,  2.54, 0, "passive"),
            ("4", "SEC_4", -12.70, -2.54, 0, "passive"),
            ("5", "SEC_CT", -7.62, -10.16, 90, "passive"),
            ("3", "PRI_3",  12.70,  2.54, 180, "passive"),
            ("2", "PRI_CT", 12.70,  0.00, 180, "passive"),
            ("1", "PRI_1",  12.70, -2.54, 180, "passive"),
        ],
        bw=20.32, bh=15.24, descr="Coilcraft PWB Series Wideband RF Balun / Transformer",
    )
    define(
        "NMR:GALI-74+", "U", "GALI-74+", "Package_TO_SOT_SMD:SOT-89-3",
        [
            ("1", "RF_IN",  -10.16,  2.54, 0, "passive"),
            ("2", "GND",    -10.16, -2.54, 0, "passive"),
            ("3", "RF_OUT",  10.16,  2.54, 180, "passive"),
        ],
        bw=15.24, bh=10.16, descr="Mini-Circuits GALI-74+ DC-1GHz +24.2dB MMIC LNA",
    )
    define(
        "NMR:MCP1700_3V3", "U", "MCP1700-3302E", "Package_TO_SOT_SMD:SOT-23",
        [
            ("3", "VIN",  -10.16,  2.54, 0, "passive"),
            ("1", "GND",  -10.16, -2.54, 0, "passive"),
            ("2", "VOUT",  10.16,  2.54, 180, "passive"),
        ],
        bw=15.24, bh=10.16, descr="MCP1700-3302E +3.3V 250mA Low-Quiescent LDO Regulator",
    )

    # ADGS5412BCPZ: the part is made only in the 24-lead 4 x 4 mm LFCSP (CP-24-17); pin numbers
    # from docs/ADGS5412.pdf Table 9.  The exposed pad (footprint pad 25) is tied to VSS per the
    # datasheet.  Drawn for the probe's signal flow: left = the match side of each switch (D1 and S3
    # on MATCH_P, D2 and S4 on MATCH_N, side by side) and SPI; right = the TX inputs (S1, S2), the
    # RX outputs to the balun (D4 above D3, as the balun's pins lie) and the supplies.  Slots are
    # 5.08 mm apart, +6 at the top; the not-connected pins fill the gaps between groups.
    adgs_left = [
        (6, "1", "D1"), (5, "14", "S3"), (4, "7", "NIC"), (3, "18", "D2"), (2, "5", "S4"),
        (1, "8", "NIC"), (0, "10", "NIC"), (-1, "12", "NIC"),
        (-2, "21", "~{CS}"), (-3, "22", "SCLK"), (-4, "23", "SDI"), (-6, "20", "SDO"),
    ]
    adgs_right = [
        (6, "2", "S1"), (5, "16", "NIC"), (4, "17", "S2"), (3, "19", "NIC"), (2, "24", "NIC"),
        (1, "6", "D4"), (0, "13", "D3"),
        (-1, "15", "VDD"), (-2, "3", "VSS"), (-3, "25", "EP(VSS)"), (-4, "9", "RESET/VL"), (-5, "4", "GND"), (-6, "11", "GND"),
    ]
    adgs_pins = []
    for k, pn, nm in adgs_left:
        adgs_pins.append((pn, nm, -15.24, k * 5.08, 0, "no_connect" if nm == "NIC" else "passive"))
    for k, pn, nm in adgs_right:
        adgs_pins.append((pn, nm, 15.24, k * 5.08, 180, "no_connect" if nm == "NIC" else "passive"))
    define(
        "NMR:ADGS5412", "U", "ADGS5412BCPZ", "Package_CSP:LFCSP-24-1EP_4x4mm_P0.5mm_EP2.5x2.5mm",
        adgs_pins, bw=25.40, bh=71.12, descr="ADI ADGS5412 +-15 V quad SPST switch, SPI controlled, LFCSP-24",
    )

    # Pin numbers per each part's datasheet, every pin of the package listed (exposed pads too):
    #   THS3092DDA  TI SLOS423: 1 VOUT1, 2 VIN1-, 3 VIN1+, 4 VS-, 5 VIN2+, 6 VIN2-, 7 VOUT2, 8 VS+,
    #               PowerPAD (footprint pad 9) to VS-
    #   AD8045ARDZ  ADI RD-8-1 SOIC_N_EP: 1 FEEDBACK, 2 -IN, 3 +IN, 4 -VS, 5 NC, 6 OUTPUT, 7 +VS,
    #               8 NC, 9 exposed paddle (to -VS, or floating)
    #   LT3042EDD   ADI LT3042 Rev. C, DD 10-lead 3 x 3 DFN: 1, 2 IN, 3 EN/UV, 4 PG, 5 ILIM,
    #               6 PGFB, 7 SET, 8 GND, 9 OUTS, 10 OUT, 11 exposed pad GND
    #   INA240A1D   TI SBOS662C, SOIC-8: 1 IN-, 2 GND, 3 REF2, 4 NC, 5 OUT, 6 VS, 7 REF1, 8 IN+
    #   TLV3501AID  TI SBOS321E, SOIC-8: 1 NC, 2 -IN, 3 +IN, 4 V-, 5 NC, 6 OUT, 7 V+, 8 SHDN
    #               (enabled more than 1.7 V below V+, shut down within 0.9 V of it)
    #   AD8410AWBRZ ADI AD8410A Rev. D (docs/ad8410a.pdf) Table 7, 8-lead SOIC: 1 -IN, 2 GND,
    #               3 VREF2, 4 NC, 5 OUT, 6 VS, 7 VREF1, 8 +IN (the INA240's pinout); 20 V/V,
    #               2.2 MHz, 10 V/us, -2 V to +70 V common mode (-20 V to +85 V survival)
    #   74LVC2G04   dual inverter, SOT-23-6 (DBV): 1 1A, 2 GND, 3 2A, 4 2Y, 5 VCC, 6 1Y
    #   74LVC2G32   dual OR, SSOP-8 (DCT): 1 1A, 2 1B, 3 2Y, 4 GND, 5 2A, 6 2B, 7 1Y, 8 VCC
    #               (both as in KiCad's 74xGxx library; TI datasheets not in docs/)
    ic_defs = [
        ("NMR:THS3092", "THS3092DDA", "Package_SO:TI_SO-PowerPAD-8", "TI THS3092 Dual High-Voltage Current-Feedback TX PA",
         [("3", "IN1+"), ("2", "IN1-"), ("5", "IN2+"), ("6", "IN2-")],
         [("1", "OUT1"), ("7", "OUT2"), ("8", "VS+"), ("4", "VS-"), ("9", "PAD(VS-)")]),
        ("NMR:AD8045", "AD8045ARDZ", "Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm", "ADI AD8045 1GHz Ultra-Low-Distortion Op-Amp",
         [("3", "+IN"), ("2", "-IN"), ("1", "FEEDBACK"), ("5", "NC"), ("8", "NC")],
         [("6", "OUT"), ("7", "+VS"), ("4", "-VS"), ("9", "EP")]),
        ("NMR:LT3042", "LT3042EDD", "Package_DFN_QFN:DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm", "ADI LT3042 20V 200mA Ultra-Low-Noise LDO (0.8uVrms)",
         [("1", "IN"), ("2", "IN"), ("3", "EN/UV"), ("6", "PGFB"), ("5", "ILIM"), ("8", "GND")],
         [("10", "OUT"), ("9", "OUTS"), ("7", "SET"), ("4", "PG"), ("11", "EP(GND)")]),
        ("NMR:INA240", "INA240A1D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "TI INA240 High-Speed Current Sense Amplifier",
         [("8", "IN+"), ("1", "IN-"), ("7", "REF1"), ("3", "REF2")],
         [("5", "OUT"), ("6", "VS"), ("2", "GND"), ("4", "NC")]),
        # (-IN above +IN, and SHDN beside V-: the sense line comes in on top and the set-point divider
        # hangs below +IN without crossing it)
        ("NMR:TLV3501", "TLV3501AID", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "TI TLV3501 4.5ns Rail-to-Rail High-Speed Comparator",
         [("2", "-IN"), ("3", "+IN"), ("1", "NC"), ("5", "NC")],
         [("6", "OUT"), ("7", "V+"), ("4", "V-"), ("8", "~{SHDN}")]),
        ("NMR:AD8410A", "AD8410AWBRZ", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "ADI AD8410A 2.2 MHz Current-Sense Amplifier, G = 20 V/V",
         [("8", "+IN"), ("1", "-IN"), ("7", "VREF1"), ("3", "VREF2")],
         [("5", "OUT"), ("6", "VS"), ("2", "GND"), ("4", "NC")]),
        ("NMR:74LVC2G04", "SN74LVC2G04DBVR", "Package_TO_SOT_SMD:SOT-23-6", "Dual Inverter, Low-Voltage CMOS",
         [("1", "1A"), ("3", "2A"), ("2", "GND")],
         [("6", "1Y"), ("4", "2Y"), ("5", "VCC")]),
        # TI TS5A3166 (docs/ts5a3166.pdf, SCDS186E) DBV SOT-23-5: 1 NO, 2 COM, 3 GND, 4 IN (high = ON), 5 V+
        ("NMR:TS5A3166", "TS5A3166DBVR", "Package_TO_SOT_SMD:SOT-23-5", "TI TS5A3166 0.9 ohm SPST Analog Switch",
         [("2", "COM"), ("4", "IN"), ("3", "GND")],
         [("5", "V+"), ("1", "NO")]),
        ("NMR:Fuse", "Fuse", "Fuse:Fuse_1206_3216Metric", "Fuse",
         [("1", "1")], [("2", "2")]),
    ]
    for sid, val, fp_, desc, l_pins, r_pins in ic_defs:
        n = max(len(l_pins), len(r_pins))
        pins = []
        for i, (pn, nm) in enumerate(l_pins):
            pins.append((pn, nm, -12.70, ((n - 1) / 2 - i) * 5.08, 0, "no_connect" if nm == "NC" else "passive"))
        for i, (pn, nm) in enumerate(r_pins):
            pins.append((pn, nm, 12.70, ((n - 1) / 2 - i) * 5.08, 180, "no_connect" if nm == "NC" else "passive"))
        define(sid, "U", val, fp_, pins, bw=20.32, bh=n * 5.08 + 2.54, descr=desc)
    # Alpha & Omega (docs/ao3407a.pdf, ao3400a.pdf) SOT-23: 1 G, 2 S, 3 D; docs/ao4407a.pdf SOIC-8: 1-3 S,
    # 4 G, 5-8 D.  The SOT-23 parts are drawn drain left, source right and the gate on the bottom edge
    # (right of the value text), so the gate divider hangs below the transistor in line
    for sid_, val_, desc_ in (("NMR:AO3407A", "AO3407A", "AOS AO3407A -30 V -4.3 A P-MOSFET (VGS +-20 V)"),
                              ("NMR:AO3400A", "AO3400A", "AOS AO3400A 30 V 5.7 A N-MOSFET (VGS +-12 V)")):
        define(sid_, "Q", val_, "Package_TO_SOT_SMD:SOT-23",
               [("3", "D", -12.70, 0.0, 0, "passive"), ("2", "S", 12.70, 0.0, 180, "passive"),
                ("1", "G", 7.62, -7.62, 90, "passive")],
               bw=20.32, bh=10.16, descr=desc_)
    # 74LVC2G32 dual OR, drawn so that 1A and 1B sit 10.16 mm apart, level with the 74LVC08 outputs
    # that drive them (2Y and 3Y), and 2A/2B below them
    define(
        "NMR:74LVC2G32", "U", "SN74LVC2G32DCTR", "Package_SO:SSOP-8_2.95x2.8mm_P0.65mm",
        [("1", "1A", -12.70, 12.70, 0, "passive"), ("2", "1B", -12.70, 2.54, 0, "passive"),
         ("5", "2A", -12.70, -2.54, 0, "passive"), ("6", "2B", -12.70, -7.62, 0, "passive"),
         ("4", "GND", -12.70, -12.70, 0, "passive"),
         ("7", "1Y", 12.70, 7.62, 180, "passive"), ("3", "2Y", 12.70, -5.08, 180, "passive"),
         ("8", "VCC", 12.70, -12.70, 180, "passive")],
        bw=20.32, bh=33.02, descr="Dual 2-Input OR Gate, Low-Voltage CMOS",
    )
    # AO4407A with its four drain pins stacked at one point and its three source pins at another (one
    # electrical pin each, as for any power MOSFET): drawn as a column, the sheet router joined them with
    # a wire that a label stub then met in a four-way junction
    define(
        "NMR:AO4407A", "U", "AO4407A", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("5", "D", -12.70, 2.54, 0, "passive"), ("6", "D", -12.70, 2.54, 0, "passive"),
         ("7", "D", -12.70, 2.54, 0, "passive"), ("8", "D", -12.70, 2.54, 0, "passive"),
         ("4", "G", -12.70, -2.54, 0, "passive"),
         ("1", "S", 12.70, 2.54, 180, "passive"), ("2", "S", 12.70, 2.54, 180, "passive"),
         ("3", "S", 12.70, 2.54, 180, "passive")],
        bw=20.32, bh=10.16, descr="AOS AO4407A -30 V -12 A P-MOSFET",
    )

    # EPC2152 (docs/EPC2152_datasheet.pdf Rev. 2, pinout table and Figure 2, the top view): 1 VBOOT,
    # 2 VDD (11-13 V), 3 HSIN, 4 LSIN, 5/9 VIN, 6/7/10/11 SW, 8/12 GND
    define(
        "NMR:EPC2152", "U", "EPC2152", "NMR_Custom:EPC2152",
        [
            ("3", "HSIN",  -12.70,  7.62, 0, "passive"),
            ("4", "LSIN",  -12.70,  2.54, 0, "passive"),
            ("2", "VDD",   -12.70, -2.54, 0, "passive"),
            ("8", "GND",   -12.70, -7.62, 0, "passive"),
            ("12", "GND",  -12.70, -10.16, 0, "passive"),
            ("5", "VIN",    12.70,  10.16, 180, "passive"),
            ("9", "VIN",    12.70,  7.62, 180, "passive"),
            ("1", "VBOOT",  12.70,  2.54, 180, "passive"),
            ("6", "SW",     12.70, -2.54, 180, "passive"),
            ("7", "SW",     12.70, -5.08, 180, "passive"),
            ("10", "SW",    12.70, -7.62, 180, "passive"),
            ("11", "SW",    12.70, -10.16, 180, "passive"),
        ],
        bw=20.32, bh=25.40, descr="EPC2152 80V 15A ePower Stage Monolithic eGaN Half-Bridge",
    )

    # 74LVC08AD drawn gate by gate: the inputs of gates 1-4 down the left in pairs (A over B), each
    # output on the right level with the middle of its pair, GND and VCC at the bottom corners
    lvc_pins = [
        ("1", "1A", -12.70, 20.32, 0, "passive"), ("2", "1B", -12.70, 15.24, 0, "passive"),
        ("4", "2A", -12.70, 10.16, 0, "passive"), ("5", "2B", -12.70, 5.08, 0, "passive"),
        ("9", "3A", -12.70, 0.0, 0, "passive"), ("10", "3B", -12.70, -5.08, 0, "passive"),
        ("12", "4A", -12.70, -10.16, 0, "passive"), ("13", "4B", -12.70, -15.24, 0, "passive"),
        ("7", "GND", -12.70, -20.32, 0, "passive"),
        ("3", "1Y", 12.70, 17.78, 180, "passive"), ("6", "2Y", 12.70, 7.62, 180, "passive"),
        ("8", "3Y", 12.70, -2.54, 180, "passive"), ("11", "4Y", 12.70, -12.70, 180, "passive"),
        ("14", "VCC", 12.70, -20.32, 180, "passive"),
    ]
    define(
        "NMR:74LVC08AD", "U", "74LVC08AD", "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
        lvc_pins, bw=20.32, bh=48.26, descr="Quad 2-Input Gate Logic for Bang-Bang H-Bridge Control",
    )

    # Functional ISO7740DW Symbol: Left = Side 1 (AD3), Right = Side 2 (AFE, aligned A..D with J_PROBE_CTRL P5..P8)
    iso_left = [
        ("1", "VCC1"), ("7", "NC"), ("3", "INA"), ("4", "INB"),
        ("5", "INC"), ("6", "IND"), ("2", "GND1_A"), ("8", "GND1_B"),
    ]
    iso_right = [
        ("16", "VCC2"), ("10", "EN2"), ("14", "OUTA"), ("13", "OUTB"),
        ("12", "OUTC"), ("11", "OUTD"), ("9", "GND2_B"), ("15", "GND2_A"),
    ]
    iso_pins = []
    for i in range(8):
        y_pos = (3.5 - i) * 5.08
        iso_pins.append((iso_left[i][0], iso_left[i][1], -15.24, y_pos, 0, "passive"))
        iso_pins.append((iso_right[i][0], iso_right[i][1], 15.24, y_pos, 180, "passive"))
    define(
        "NMR:ISO7740DW", "U", "ISO7740DW", "Package_SO:SOIC-16W_7.5x10.3mm_P1.27mm",
        iso_pins, bw=25.40, bh=40.64, descr="TI ISO7740DW Quad-Channel High-Speed Digital Isolator",
    )

    # --- 7. Global Power & Ground Symbols (Standard Upward Supply Arrows & Distinct Downward Ground Symbols) ---
    gnd_earth_gfx = [
        "\t\t\t\t(polyline (pts (xy 0 0) (xy 0 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -1.27 -1.27) (xy 1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -0.762 -1.778) (xy 0.762 -1.778)) (stroke (width 0.254) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -0.254 -2.286) (xy 0.254 -2.286)) (stroke (width 0.254) (type default)) (fill (type none)))",
    ]
    gnd_tri_gfx = [
        "\t\t\t\t(polyline (pts (xy 0 0) (xy 0 -1.016)) (stroke (width 0.254) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -1.143 -1.016) (xy 1.143 -1.016) (xy 0 -2.286) (xy -1.143 -1.016)) (stroke (width 0.254) (type default)) (fill (type none)))",
    ]
    pwr_up_gfx = [
        "\t\t\t\t(polyline (pts (xy 0 0) (xy 0 1.524)) (stroke (width 0.254) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -0.889 1.524) (xy 0.889 1.524)) (stroke (width 0.30) (type default)) (fill (type none)))",
        "\t\t\t\t(polyline (pts (xy -0.635 0.889) (xy 0 1.524) (xy 0.635 0.889)) (stroke (width 0.22) (type default)) (fill (type none)))",
    ]
    for pnet in sorted(POWER_RAIL_NETS):
        is_gnd = pnet.startswith("GND")
        gfx_p = (gnd_earth_gfx if pnet == "GND_AFE" else gnd_tri_gfx) if is_gnd else pwr_up_gfx
        pang_p = 270 if is_gnd else 90
        defs[f"NMR:{pnet}"] = {
            "sym_id": f"NMR:{pnet}",
            "ref_prefix": "#PWR",
            "default_val": pnet,
            "default_fp": "",
            "pins": [("1", pnet, 0.0, 0.0, pang_p, "power_in")],
            "box_w": 2.54,
            "box_h": 2.54,
            "descr": f"Global Power/Ground Symbol for {pnet}",
            "hide_pins": True,
            "pin_len": 0.0,
            "gfx": gfx_p,
            "orient": "P",
            "is_power": True,
            "is_gnd": is_gnd,
            "val_y": -2.85 if is_gnd else 2.20,
        }

    return defs


MASTER_SYMBOLS = get_master_symbol_defs()
# board-only items: holes and the copper gradient turns are not bought parts
for _sid in ("NMR:MountingHole_M3", "NMR:L_GradTurn_L2", "NMR:L_GradTurn_L3", "NMR:L_GradTurn_L4"):
    MASTER_SYMBOLS[_sid]["in_bom"] = False
MASTER_SYMBOLS["NMR:PWR_FLAG"] = {
    "sym_id": "NMR:PWR_FLAG", "ref_prefix": "#FLG", "default_val": "PWR_FLAG", "default_fp": "",
    "pins": [("1", "pwr", 0.0, 0.0, 90, "power_out")], "box_w": 2.54, "box_h": 2.54,
    "descr": "Marks a rail as driven for ERC", "hide_pins": True, "pin_len": 0.0,
    "gfx": [
        "\t\t\t\t(polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54) (xy 1.016 1.905) (xy 0 1.27)) (stroke (width 0) (type default)) (fill (type none)))",
    ],
    "orient": "P", "is_power": True, "is_flag": True, "is_gnd": False, "val_y": 3.30,
}

FLAGGED_RAILS: dict[str, set[str]] = {}

SCH_DATE = DATE
SCH_REV = REV


def _lib_symbol_lines(sid: str) -> list[str]:
    """The (symbol ...) block for a sheet's lib_symbols section."""
    sdef = MASTER_SYMBOLS[sid]
    short_name = sid.split(":")[1]
    bw, bh = sdef["box_w"], sdef["box_h"]
    out = [f'\t\t(symbol "{sid}"']
    if sdef.get("is_power", False):
        out.append("\t\t\t(power global)")
    if sdef.get("hide_pins", False):
        out.append("\t\t\t(pin_numbers (hide yes))")
        out.append("\t\t\t(pin_names (offset 0) (hide yes))")
    else:
        out.append("\t\t\t(pin_names (offset 1.016))")
    # these schematics document the boards; the circuits are simulated in LTspice, not here
    out.extend(["\t\t\t(exclude_from_sim yes)", f"\t\t\t(in_bom {'no' if (sdef.get('is_power') or not sdef.get('in_bom', True)) else 'yes'})", "\t\t\t(on_board yes)"])
    if sdef.get("is_power", False):
        vy = sdef["val_y"]
        out.extend([
            f'\t\t\t(property "Reference" "{sdef["ref_prefix"]}" (at 0 {vy:.3f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
            f'\t\t\t(property "Value" "{sdef["default_val"]}" (at 0 {vy:.3f} 0) (effects (font (size 0.85 0.85) bold)))',
            '\t\t\t(property "Footprint" "" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
            '\t\t\t(property "Datasheet" "" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
            f'\t\t\t(property "Description" "{sdef["descr"]}" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
        ])
    else:
        out.extend([
            f'\t\t\t(property "Reference" "{sdef["ref_prefix"]}" (at 0 {bh/2 + 2.0:.3f} 0) (effects (font (size 1.25 1.25) bold)))',
            f'\t\t\t(property "Value" "{sdef["default_val"]}" (at 0 {-bh/2 - 2.0:.3f} 0) (effects (font (size 1.05 1.05))))',
            f'\t\t\t(property "Footprint" "{sdef["default_fp"]}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
            f'\t\t\t(property "Datasheet" "{sdef.get("datasheet", "~")}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
            f'\t\t\t(property "Description" "{sdef["descr"]}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
        ])
    out.append(f'\t\t\t(symbol "{short_name}_0_1"')
    if sdef.get("gfx"):
        out.extend(sdef["gfx"])
    else:
        out.append(f'\t\t\t\t(rectangle (start {-bw/2:.3f} {bh/2:.3f}) (end {bw/2:.3f} {-bh/2:.3f}) (stroke (width 0.254) (type default)) (fill (type background)))')
    out.extend(["\t\t\t)", f'\t\t\t(symbol "{short_name}_1_1"'])
    plen = sdef.get("pin_len", 2.54)
    for pnum, pname, px, py, pang, ptype in sdef["pins"]:
        out.extend([
            f'\t\t\t\t(pin {ptype} line (at {px:.3f} {py:.3f} {pang}) (length {plen:.2f})',
            f'\t\t\t\t\t(name "{pname}" (effects (font (size 1.0 1.0))))',
            f'\t\t\t\t\t(number "{pnum}" (effects (font (size 0.9 0.9))))',
            "\t\t\t\t)",
        ])
    out.extend(["\t\t\t)", "\t\t)"])
    return out


def _power_instance_lines(proj_name: str, root_uuid: str, sid: str, ref: str, val: str, x: float, y: float,
                          seed: str, sheet_path: str, rot: int = 0) -> list[str]:
    sdef = MASTER_SYMBOLS[sid]
    vy = y + (sdef["val_y"] if rot == 0 else -sdef["val_y"]) if not sdef.get("is_gnd") else y + 2.85
    if sdef.get("is_flag"):
        vy = y - 3.3 if rot == 0 else y + 3.3
    return [
        "\t(symbol",
        f'\t\t(lib_id "{sid}")',
        f"\t\t(at {x:.2f} {y:.2f} {rot})",
        "\t\t(unit 1)",
        "\t\t(exclude_from_sim yes)",
        "\t\t(in_bom no)",
        "\t\t(on_board yes)",
        "\t\t(dnp no)",
        f'\t\t(uuid "{det_uuid(proj_name + seed)}")',
        f'\t\t(property "Reference" "{ref}" (at {x:.2f} {vy:.2f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
        f'\t\t(property "Value" "{val}" (at {x:.2f} {vy:.2f} 0) (effects (font (size 0.85 0.85) bold)))',
        f'\t\t(property "Footprint" "" (at {x:.2f} {y:.2f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
        f'\t\t(property "Datasheet" "" (at {x:.2f} {y:.2f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
        f'\t\t(pin "1" (uuid "{det_uuid(proj_name + seed + "_p1")}"))',
        "\t\t(instances",
        f'\t\t\t(project "{proj_name}"',
        f'\t\t\t\t(path "{sheet_path}"',
        f'\t\t\t\t\t(reference "{ref}")',
        "\t\t\t\t\t(unit 1)",
        "\t\t\t\t)",
        "\t\t\t)",
        "\t\t)",
        "\t)",
    ]


# Title block of the A4 drawing sheet (bottom right, from its left / top edge, mm): nothing is routed
# there.  A signal net whose pins span more than SCH_LABEL_SPAN grid steps (x + y) is drawn as labels.
SCH_TITLE_BLOCK = (175.26, 162.56)
SCH_LABEL_SPAN = 60
# KiCad's stroke font, average advance per character over its size (capitals and digits)
SCH_CHAR_W = 0.85


class SubSheetBuilder:
    """Builds a spacious A4 child schematic sheet (`.kicad_sch`) with convention-driven
    symbol orientations, a 2.54 mm grid orthogonal wire router, automatic T-junctions,
    and clean hierarchical/global/local labels."""

    def __init__(
        self,
        proj_name: str,
        filename: str,
        sheet_name: str,
        title: str,
        page_num: int,
        root_uuid: str,
        sheet_sym_uuid: str,
        comment1: str = "",
        comment2: str = "",
        ports: list[str] | None = None,
    ) -> None:
        self.proj_name = proj_name
        self.filename = filename
        self.sheet_name = sheet_name
        self.title = title
        self.page_num = page_num
        self.root_uuid = root_uuid
        self.sheet_sym_uuid = sheet_sym_uuid
        self.sheet_uuid = det_uuid(f"{proj_name}_{filename}_sch")
        self.comment1 = comment1
        self.comment2 = comment2
        self.ports = ports or []
        self.instances: list[dict] = []
        self.boxes: list[tuple[float, float, float, float, str]] = []
        self.notes: list[tuple[float, float, str]] = []
        # nets drawn as a short stub and a label at every pin instead of a wire between them
        self.label_nets: set[str] = set()
        # nets that also appear on another sheet of the project (set by prune_single_ports): their
        # labels must be global; a net only this sheet uses gets local labels
        self.shared_nets: set[str] = set()

    def place(self, sym_id: str, ref: str, val: str, x: float, y: float, pin_nets: dict[str, str], fp_override: str | None = None) -> None:
        sdef = MASTER_SYMBOLS[sym_id]
        fp = pcb_board.lib_fp(pcb_board.HAND_PADS.get(self.proj_name, {}).get(ref) or fp_override or sdef["default_fp"])
        # Snap placement to nearest 2.54 mm schematic grid point
        gx = round(x / 2.54) * 2.54
        gy = round(y / 2.54) * 2.54
        self.instances.append({
            "sym_id": sym_id,
            "ref": ref,
            "val": val,
            "fp": fp,
            "x": gx,
            "y": gy,
            "pin_nets": pin_nets,
        })

    def add_box(self, x1: float, y1: float, x2: float, y2: float, title: str) -> None:
        self.boxes.append((x1, y1, x2, y2, title))

    def labels(self, *nets: str) -> None:
        """Connect these nets by labels at their pins, not by wires (long or cross-sheet runs)."""
        self.label_nets.update(nets)

    def render(self) -> str:
        lines = [
            "(kicad_sch",
            "\t(version 20250114)",
            '\t(generator "eeschema")',
            '\t(generator_version "10.0")',
            f'\t(uuid "{self.sheet_uuid}")',
            '\t(paper "A4")',
            "\t(title_block",
            f'\t\t(title "{self.title}")',
            f'\t\t(date "{SCH_DATE}")',
            f'\t\t(rev "{SCH_REV}")',
            '\t\t(company "EECS 397 / 326 / 600 Pulsed NMR System")',
            f'\t\t(comment 1 "{self.comment1}")',
            f'\t\t(comment 2 "{self.comment2}")',
            "\t)",
            "\t(lib_symbols",
        ]
        used_sids = sorted(
            {inst["sym_id"] for inst in self.instances}
            | {f"NMR:{net}" for inst in self.instances for net in inst["pin_nets"].values() if net in POWER_RAIL_NETS}
        )
        if any(MASTER_SYMBOLS[s_].get("is_power") for s_ in used_sids):
            used_sids.append("NMR:PWR_FLAG")
        for sid in used_sids:
            lines.extend(_lib_symbol_lines(sid))
        lines.append("\t)")

        for idx, (x1, y1, x2, y2, btitle) in enumerate(self.boxes):
            lines.append(
                f'\t(rectangle (start {x1:.2f} {y1:.2f}) (end {x2:.2f} {y2:.2f}) (stroke (width 0.25) (type dash) (color 40 70 160 1)) (fill (type none)) (uuid "{det_uuid(self.filename+f"_box_{idx}")}"))'
            )
            lines.append(
                f'\t(text "{btitle}" (exclude_from_sim yes) (at {x1 + 3.0:.2f} {y1 + 4.5:.2f} 0) (effects (font (size 1.55 1.55) bold) (justify left)) (uuid "{det_uuid(self.filename+f"_btxt_{idx}")}"))'
            )

        # --- Emit symbol instances and build 2.54 mm grid map for orthogonal schematic routing ---
        NX, NY = 117, 83
        blocked_body = [[False for _ in range(NY)] for _ in range(NX)]
        point_owner: dict[tuple[int, int], str] = {}
        hard_terminal: dict[tuple[int, int], str] = {}
        h_edge_owner: dict[tuple[int, int], str] = {}
        v_edge_owner: dict[tuple[int, int], str] = {}
        pin_records: list[dict] = []

        # drawn extents (mm: x0, y0, x1, y1) of symbol bodies and visible text, so that a net label
        # can be put where it covers nothing
        occupied: list[tuple[float, float, float, float]] = []

        def text_rect(s_: str, x_: float, y_: float, size_: float, just_: str) -> tuple[float, float, float, float]:
            w_ = len(s_) * size_ * SCH_CHAR_W
            x0_ = x_ if just_ == "left" else (x_ - w_ if just_ == "right" else x_ - w_ / 2)
            return (x0_, y_ - size_ * 0.6, x0_ + w_, y_ + size_ * 0.6)

        def is_free(r_: tuple[float, float, float, float]) -> bool:
            return all(min(r_[2], o[2]) - max(r_[0], o[0]) <= 0.1 or min(r_[3], o[3]) - max(r_[1], o[1]) <= 0.1
                       for o in occupied)

        def add_grid_seg(gx1: int, gy1: int, gx2: int, gy2: int, net: str) -> None:
            point_owner[(gx1, gy1)] = net
            point_owner[(gx2, gy2)] = net
            if gy1 == gy2:
                x_lo, x_hi = min(gx1, gx2), max(gx1, gx2)
                for x in range(x_lo, x_hi):
                    h_edge_owner[(x, gy1)] = net
                    point_owner[(x, gy1)] = net
            elif gx1 == gx2:
                y_lo, y_hi = min(gy1, gy2), max(gy1, gy2)
                for y in range(y_lo, y_hi):
                    v_edge_owner[(gx1, y)] = net
                    point_owner[(gx1, y)] = net

        for inst in self.instances:
            sid = inst["sym_id"]
            sdef = MASTER_SYMBOLS[sid]
            ref = inst["ref"]
            val = inst["val"]
            fp = inst["fp"]
            sx, sy = inst["x"], inst["y"]
            bw, bh = sdef["box_w"], sdef["box_h"]
            orient = sdef.get("orient", "H")
            iuuid = det_uuid(f"{self.proj_name}_{self.filename}_inst_{ref}")

            if orient == "V":
                ref_pos = f"(at {sx + bw/2 + 1.8:.2f} {sy - 1.3:.2f} 0) (effects (font (size 1.15 1.15) bold) (justify left))"
                val_pos = f"(at {sx + bw/2 + 1.8:.2f} {sy + 1.3:.2f} 0) (effects (font (size 1.0 1.0)) (justify left))"
                occupied.append(text_rect(ref, sx + bw / 2 + 1.8, sy - 1.3, 1.15, "left"))
                occupied.append(text_rect(val, sx + bw / 2 + 1.8, sy + 1.3, 1.0, "left"))
            else:
                ref_pos = f"(at {sx:.2f} {sy - bh/2 - 1.9:.2f} 0) (effects (font (size 1.2 1.2) bold))"
                val_pos = f"(at {sx:.2f} {sy + bh/2 + 1.9:.2f} 0) (effects (font (size 1.0 1.0)))"
                occupied.append(text_rect(ref, sx, sy - bh / 2 - 1.9, 1.2, "center"))
                occupied.append(text_rect(val, sx, sy + bh / 2 + 1.9, 1.0, "center"))
            occupied.append((sx - bw / 2, sy - bh / 2, sx + bw / 2, sy + bh / 2))

            lines.extend([
                "\t(symbol",
                f'\t\t(lib_id "{sid}")',
                f"\t\t(at {sx:.2f} {sy:.2f} 0)",
                "\t\t(unit 1)",
                "\t\t(exclude_from_sim yes)",
                f"\t\t(in_bom {'yes' if sdef.get('in_bom', True) else 'no'})",
                "\t\t(on_board yes)",
                "\t\t(dnp no)",
                f'\t\t(uuid "{iuuid}")',
                f'\t\t(property "Reference" "{ref}" {ref_pos})',
                f'\t\t(property "Value" "{val}" {val_pos})',
                f'\t\t(property "Footprint" "{fp}" (at {sx:.2f} {sy:.2f} 0) (effects (font (size 1.0 1.0)) (hide yes)))',
                f'\t\t(property "Datasheet" "~" (at {sx:.2f} {sy:.2f} 0) (effects (font (size 1.0 1.0)) (hide yes)))',
            ])
            for pnum, _, _, _, _, _ in sdef["pins"]:
                lines.append(f'\t\t(pin "{pnum}" (uuid "{det_uuid(f"{self.proj_name}_{ref}_p{pnum}")}"))')
            lines.extend([
                "\t\t(instances",
                f'\t\t\t(project "{self.proj_name}"',
                f'\t\t\t\t(path "/{self.root_uuid}/{self.sheet_sym_uuid}"',
                f'\t\t\t\t\t(reference "{ref}")',
                "\t\t\t\t\t(unit 1)",
                "\t\t\t\t)",
                "\t\t\t)",
                "\t\t)",
                "\t)",
            ])

            # Block symbol graphical body interior on the 2.54 mm grid so no wires route across symbols
            gx0 = max(0, int(math.ceil((sx - bw / 2.0 - 0.5) / 2.54)))
            gx1 = min(NX - 1, int(math.floor((sx + bw / 2.0 + 0.5) / 2.54)))
            gy0 = max(0, int(math.ceil((sy - bh / 2.0 - 0.5) / 2.54)))
            gy1 = min(NY - 1, int(math.floor((sy + bh / 2.0 + 0.5) / 2.54)))
            for bx in range(gx0, gx1 + 1):
                for by in range(gy0, gy1 + 1):
                    blocked_body[bx][by] = True

            for pnum, _, px, py, pang, _ in sdef["pins"]:
                net_name = inst["pin_nets"].get(pnum, f"NC_{ref}_{pnum}")
                x_pin = sx + px
                y_pin = sy - py
                pgx = int(round(x_pin / 2.54))
                pgy = int(round(y_pin / 2.54))
                if net_name.startswith("NC"):
                    blocked_body[pgx][pgy] = True
                    lines.append(
                        f'\t(no_connect (at {x_pin:.2f} {y_pin:.2f}) (uuid "{det_uuid(f"{self.filename}_nc_{ref}_{pnum}")}"))'
                    )
                    continue
                if pang == 0:
                    egx, egy = pgx - 1, pgy
                elif pang == 180:
                    egx, egy = pgx + 1, pgy
                elif pang == 270:
                    egx, egy = pgx, pgy - 1
                else:
                    egx, egy = pgx, pgy + 1

                blocked_body[pgx][pgy] = True
                hard_terminal[(pgx, pgy)] = net_name
                hard_terminal[(egx, egy)] = net_name
                add_grid_seg(pgx, pgy, egx, egy, net_name)
                pin_records.append({
                    "ref": ref,
                    "pnum": pnum,
                    "net": net_name,
                    "pgx": pgx,
                    "pgy": pgy,
                    "egx": egx,
                    "egy": egy,
                    "pang": pang,
                })

        # Routing window: nothing is drawn outside the sheet's dashed box, under the box's title or in
        # the title block (bottom right of the A4 frame), so a wire that cannot find a way inside
        # becomes a pair of labels instead of a detour round the sheet
        if self.boxes:
            bx1, by1, bx2, by2, _ = self.boxes[0]
            win = (int(math.ceil(bx1 / 2.54)) + 1, int(math.ceil((by1 + 6.5) / 2.54)),
                   int(math.floor(bx2 / 2.54)) - 1, int(math.floor(by2 / 2.54)) - 1)
        else:
            win = (4, 4, NX - 5, NY - 5)
        for wx in range(NX):
            for wy in range(NY):
                in_tb = wx * 2.54 >= SCH_TITLE_BLOCK[0] and wy * 2.54 >= SCH_TITLE_BLOCK[1]
                if in_tb or not (win[0] <= wx <= win[2] and win[1] <= wy <= win[3]):
                    blocked_body[wx][wy] = True

        # Unblock escape points so the router can enter/exit them freely for their own net
        for pr in pin_records:
            blocked_body[pr["egx"]][pr["egy"]] = False

        # --- Place Local Power & Ground Symbols directly at Power/Ground Pins (No Long Power/Ground Wires) ---
        power_pins = [pr for pr in pin_records if pr["net"] in POWER_RAIL_NETS]
        signal_pins = [pr for pr in pin_records if pr["net"] not in POWER_RAIL_NETS]

        # Group consecutive same-net power/ground pins on the same side of the same component
        power_pins.sort(key=lambda p: (p["ref"], p["pang"], p["egx"], p["egy"]))
        power_groups: list[list[dict]] = []
        for pr in power_pins:
            if (
                power_groups
                and power_groups[-1][-1]["ref"] == pr["ref"]
                and power_groups[-1][-1]["pang"] == pr["pang"]
                and power_groups[-1][-1]["egx"] == pr["egx"]
                and power_groups[-1][-1]["net"] == pr["net"]
                and abs(pr["egy"] - power_groups[-1][-1]["egy"]) <= 2
            ):
                power_groups[-1].append(pr)
            else:
                power_groups.append([pr])

        pwr_keepout: set[tuple[int, int]] = set()
        pwr_idx = 0
        for grp in power_groups:
            net_name = grp[0]["net"]
            pang = grp[0]["pang"]
            is_gnd = net_name.startswith("GND")
            psid = f"NMR:{net_name}"
            psdef = MASTER_SYMBOLS[psid]

            # If multiple adjacent pins on the same IC share this rail, tie them vertically along egx
            if len(grp) > 1:
                gx_tie = grp[0]["egx"]
                y_lo = min(p["egy"] for p in grp)
                y_hi = max(p["egy"] for p in grp)
                add_grid_seg(gx_tie, y_lo, gx_tie, y_hi, net_name)

            if pang in (90, 270):
                # Vertical pin: place power/ground symbol directly at the escape point (egx, egy)
                sx_g, sy_g = grp[0]["egx"], grp[0]["egy"]
            else:
                # Horizontal pin/group: step outward by 1, 3, 5, 7 grid units from egx so symbols clear component text
                dx = -1 if pang == 0 else 1
                ax_g = grp[0]["egx"]
                ay_g = max(p["egy"] for p in grp) if is_gnd else min(p["egy"] for p in grp)
                sx_g, sy_g = ax_g + dx, ay_g
                for step in (1, 4, 7, 10):
                    cand_x = ax_g + step * dx
                    body_y1 = ay_g + 1 if is_gnd else ay_g - 1
                    body_y2 = ay_g + 2 if is_gnd else ay_g - 2
                    path_ok = True
                    for tx in range(min(ax_g, cand_x), max(ax_g, cand_x) + 1):
                        po = point_owner.get((tx, ay_g))
                        if (po is not None and po != net_name) or blocked_body[tx][ay_g]:
                            path_ok = False
                            break
                    if not path_ok:
                        continue
                    if (
                        (cand_x, ay_g) not in pwr_keepout
                        and (cand_x, body_y1) not in pwr_keepout
                        and (cand_x, body_y2) not in pwr_keepout
                        and not blocked_body[cand_x][body_y1]
                        and point_owner.get((cand_x, body_y1)) is None
                        and (point_owner.get((cand_x, body_y2)) is None or point_owner.get((cand_x, body_y2)) == net_name)
                    ):
                        sx_g = cand_x
                        break
                if sx_g != ax_g:
                    add_grid_seg(ax_g, ay_g, sx_g, ay_g, net_name)

            hard_terminal[(sx_g, sy_g)] = net_name
            blocked_body[sx_g][sy_g] = True
            by1 = sy_g + 1 if is_gnd else sy_g - 1
            by2 = sy_g + 2 if is_gnd else sy_g - 2
            for kx in range(sx_g - 2, sx_g + 3):
                if 0 <= kx < NX:
                    if 0 <= by1 < NY:
                        if abs(kx - sx_g) <= 1:
                            blocked_body[kx][by1] = True
                        pwr_keepout.add((kx, by1))
                    if 0 <= by2 < NY:
                        pwr_keepout.add((kx, by2))
            pwr_keepout.add((sx_g, sy_g))

            pwr_idx += 1
            pwr_ref = f"#PWR{self.page_num:02d}{pwr_idx:02d}"
            pwr_uuid = det_uuid(f"{self.proj_name}_{self.filename}_{pwr_ref}")
            px_mm, py_mm = sx_g * 2.54, sy_g * 2.54
            val_y_mm = py_mm + 2.85 if is_gnd else py_mm - 2.20
            occupied.append(text_rect(net_name, px_mm, val_y_mm, 0.85, "center"))
            lines.extend([
                "\t(symbol",
                f'\t\t(lib_id "{psid}")',
                f"\t\t(at {px_mm:.2f} {py_mm:.2f} 0)",
                "\t\t(unit 1)",
                "\t\t(exclude_from_sim yes)",
                "\t\t(in_bom yes)",
                "\t\t(on_board yes)",
                "\t\t(dnp no)",
                f'\t\t(uuid "{pwr_uuid}")',
                f'\t\t(property "Reference" "{pwr_ref}" (at {px_mm:.2f} {val_y_mm:.2f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                f'\t\t(property "Value" "{net_name}" (at {px_mm:.2f} {val_y_mm:.2f} 0) (effects (font (size 0.85 0.85) bold)))',
                f'\t\t(property "Footprint" "" (at {px_mm:.2f} {py_mm:.2f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                f'\t\t(property "Datasheet" "" (at {px_mm:.2f} {py_mm:.2f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                f'\t\t(pin "1" (uuid "{det_uuid(f"{self.proj_name}_{pwr_ref}_p1")}"))',
                "\t\t(instances",
                f'\t\t\t(project "{self.proj_name}"',
                f'\t\t\t\t(path "/{self.root_uuid}/{self.sheet_sym_uuid}"',
                f'\t\t\t\t\t(reference "{pwr_ref}")',
                "\t\t\t\t\t(unit 1)",
                "\t\t\t\t)",
                "\t\t\t)",
                "\t\t)",
                "\t)",
            ])
            # The first appearance of each rail in a project carries its PWR_FLAG, on the same
            # point as the rail symbol: every rail comes from a battery, the AD3 or an LDO output,
            # all passive pins here, so without a flag ERC cannot see that it is driven.
            flagged = FLAGGED_RAILS.setdefault(self.proj_name, set())
            if net_name not in flagged:
                flagged.add(net_name)
                flg_ref = f"#FLG{self.page_num:02d}{pwr_idx:02d}"
                lines.extend(_power_instance_lines(
                    self.proj_name, self.root_uuid, "NMR:PWR_FLAG", flg_ref, "PWR_FLAG", px_mm, py_mm,
                    f"_{self.filename}_{flg_ref}", sheet_path=f"/{self.root_uuid}/{self.sheet_sym_uuid}",
                    rot=0 if is_gnd else 180))
                if "NMR:PWR_FLAG" not in used_sids:
                    flag_lib_needed.append(True)

        # --- Group ONLY signal pins by net into clusters ---
        label_mode_nets: set[str] = set()
        pins_by_net: dict[str, list[dict]] = {}
        for pr in signal_pins:
            pins_by_net.setdefault(pr["net"], []).append(pr)

        clusters: list[tuple[str, list[dict]]] = []
        for net_name, plist in pins_by_net.items():
            xs_n = [p["egx"] for p in plist]
            ys_n = [p["egy"] for p in plist]
            span_n = (max(xs_n) - min(xs_n)) + (max(ys_n) - min(ys_n))
            if len(plist) > 1 and (net_name in self.label_nets or span_n > SCH_LABEL_SPAN):
                # one singleton cluster per pin: each gets its stub and label below
                label_mode_nets.add(net_name)
                clusters.extend((net_name, [p_]) for p_ in plist)
            else:
                clusters.append((net_name, plist))

        # Sort signal clusters: compact span first, then longer signal nets
        def cluster_sort_key(item: tuple[str, list[dict]]) -> tuple[float, str]:
            nname, clist = item
            xs_c = [p["egx"] for p in clist]
            ys_c = [p["egy"] for p in clist]
            span = (max(xs_c) - min(xs_c)) + (max(ys_c) - min(ys_c))
            return (span, nname)

        clusters.sort(key=cluster_sort_key)

        # --- Route every multi-pin signal cluster with 2D Orthogonal A* on the 2.54 mm grid ---
        def can_cross_perpendicular(gx: int, gy: int, dx: int, dy: int, my_net: str) -> bool:
            """Checks if `(gx, gy)` is owned by another net only as a straight perpendicular wire
            with no pin, corner, or T-junction at `(gx, gy)`."""
            owner = point_owner.get((gx, gy))
            if owner is None or owner == my_net:
                return True
            if (gx, gy) in hard_terminal:
                return False
            if dx != 0:
                has_v_up = v_edge_owner.get((gx, gy - 1)) == owner
                has_v_dn = v_edge_owner.get((gx, gy)) == owner
                has_h_l = h_edge_owner.get((gx - 1, gy)) is not None
                has_h_r = h_edge_owner.get((gx, gy)) is not None
                return has_v_up and has_v_dn and not has_h_l and not has_h_r
            else:
                has_h_l = h_edge_owner.get((gx - 1, gy)) == owner
                has_h_r = h_edge_owner.get((gx, gy)) == owner
                has_v_up = v_edge_owner.get((gx, gy - 1)) is not None
                has_v_dn = v_edge_owner.get((gx, gy)) is not None
                return has_h_l and has_h_r and not has_v_up and not has_v_dn

        def cell_free_for_net(gx: int, gy: int, my_net: str) -> bool:
            if not (4 <= gx < NX - 4 and 4 <= gy < NY - 4):
                return False
            if blocked_body[gx][gy] and hard_terminal.get((gx, gy)) != my_net:
                return False
            ht = hard_terminal.get((gx, gy))
            if ht is not None and ht != my_net:
                return False
            po = point_owner.get((gx, gy))
            return po is None or po == my_net

        def edge_free_for_net(gx1: int, gy1: int, gx2: int, gy2: int, my_net: str) -> bool:
            if gy1 == gy2:
                eo = h_edge_owner.get((min(gx1, gx2), gy1))
            else:
                eo = v_edge_owner.get((gx1, min(gy1, gy2)))
            return eo is None or eo == my_net

        routed_clusters: list[tuple[str, list[dict], set[tuple[int, int]]]] = []
        for net_name, clist in clusters:
            tree_pts: set[tuple[int, int]] = {(clist[0]["egx"], clist[0]["egy"])}
            unconnected = clist[1:]

            while unconnected:
                best_idx = 0
                best_d = 1_000_000
                for idx, up in enumerate(unconnected):
                    d = min(abs(up["egx"] - tx) + abs(up["egy"] - ty) for (tx, ty) in tree_pts)
                    if d < best_d:
                        best_d = d
                        best_idx = idx
                target_pin = unconnected.pop(best_idx)
                goal = (target_pin["egx"], target_pin["egy"])
                if goal in tree_pts:
                    continue

                pq: list[tuple[int, int, int, int, int, int]] = []
                g_score: dict[tuple[int, int, int, int], int] = {}
                parent: dict[tuple[int, int, int, int], tuple[int, int, int, int] | None] = {}

                for sx_g, sy_g in tree_pts:
                    state = (sx_g, sy_g, 0, 0)
                    g_score[state] = 0
                    parent[state] = None
                    h = (abs(sx_g - goal[0]) + abs(sy_g - goal[1])) * 10
                    heapq.heappush(pq, (h, 0, sx_g, sy_g, 0, 0))

                found_state: tuple[int, int, int, int] | None = None
                while pq:
                    f, g, cx_g, cy_g, pdx, pdy = heapq.heappop(pq)
                    cstate = (cx_g, cy_g, pdx, pdy)
                    if (cx_g, cy_g) == goal:
                        found_state = cstate
                        break
                    if g > g_score.get(cstate, 1_000_000_000):
                        continue

                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        if pdx != 0 or pdy != 0:
                            if dx == -pdx and dy == -pdy:
                                continue
                        nx_g, ny_g = cx_g + dx, cy_g + dy
                        if not (4 <= nx_g < NX - 4 and 4 <= ny_g < NY - 4):
                            continue
                        if blocked_body[nx_g][ny_g] and (nx_g, ny_g) != goal:
                            continue
                        if not edge_free_for_net(cx_g, cy_g, nx_g, ny_g, net_name):
                            continue

                        bend_cost = 0 if (pdx == 0 and pdy == 0) or (dx == pdx and dy == pdy) else 16
                        if cell_free_for_net(nx_g, ny_g, net_name):
                            ng = g + 10 + bend_cost
                            nstate = (nx_g, ny_g, dx, dy)
                            if ng < g_score.get(nstate, 1_000_000_000):
                                g_score[nstate] = ng
                                parent[nstate] = cstate
                                nh = (abs(nx_g - goal[0]) + abs(ny_g - goal[1])) * 10
                                heapq.heappush(pq, (ng + nh, ng, nx_g, ny_g, dx, dy))
                        elif can_cross_perpendicular(nx_g, ny_g, dx, dy, net_name):
                            nx2, ny2 = nx_g + dx, ny_g + dy
                            if (
                                cell_free_for_net(nx2, ny2, net_name)
                                and edge_free_for_net(nx_g, ny_g, nx2, ny2, net_name)
                            ):
                                ng = g + 20 + bend_cost + 95
                                nstate = (nx2, ny2, dx, dy)
                                if ng < g_score.get(nstate, 1_000_000_000):
                                    g_score[nstate] = ng
                                    parent[nstate] = cstate
                                    nh = (abs(nx2 - goal[0]) + abs(ny2 - goal[1])) * 10
                                    heapq.heappush(pq, (ng + nh, ng, nx2, ny2, dx, dy))

                if found_state is not None:
                    path_pts: list[tuple[int, int]] = []
                    cur_s: tuple[int, int, int, int] | None = found_state
                    while cur_s is not None:
                        path_pts.append((cur_s[0], cur_s[1]))
                        cur_s = parent[cur_s]
                    path_pts.reverse()
                    for i in range(len(path_pts) - 1):
                        p1x, p1y = path_pts[i]
                        p2x, p2y = path_pts[i + 1]
                        add_grid_seg(p1x, p1y, p2x, p2y, net_name)
                        tree_pts.add((p1x, p1y))
                        tree_pts.add((p2x, p2y))
                        if 0 < i < len(path_pts) - 1:
                            prev_x, prev_y = path_pts[i - 1]
                            if (p1x - prev_x == 0) != (p2x - p1x == 0):
                                hard_terminal[(p1x, p1y)] = net_name
                else:
                    # no way through: this net is drawn as labels at its pieces
                    label_mode_nets.add(net_name)
                    routed_clusters.append((net_name, [target_pin], {(goal[0], goal[1])}))

            routed_clusters.append((net_name, clist, tree_pts))

        # --- Emit ONE clean label per routed signal cluster ---
        emitted_hlabels: set[str] = set()
        wired_labels: list[tuple[int, str, list[dict]]] = []
        port_set = set(self.ports)
        clusters_per_net: dict[str, int] = {}
        for net_name, _, _ in routed_clusters:
            clusters_per_net[net_name] = clusters_per_net.get(net_name, 0) + 1

        for c_idx, (net_name, clist, tree_pts) in enumerate(routed_clusters):
            # a port net drawn as labels gets a hierarchical label at every pin
            is_port_hlbl = (net_name in port_set) and (net_name not in emitted_hlabels or net_name in label_mode_nets)
            needs_flag = is_port_hlbl or (net_name in port_set) or (clusters_per_net[net_name] > 1) or (len(clist) == 1)

            if needs_flag:
                best_lbl_pt: tuple[int, int, int] | None = None
                for pr in clist:
                    ex_g, ey_g, pang = pr["egx"], pr["egy"], pr["pang"]
                    if pang == 0:
                        lx_g, ly_g, lang = ex_g - 1, ey_g, 180
                    elif pang == 180:
                        lx_g, ly_g, lang = ex_g + 1, ey_g, 0
                    elif pang == 270:
                        lx_g, ly_g, lang = ex_g, ey_g - 1, 90
                    else:
                        lx_g, ly_g, lang = ex_g, ey_g + 1, 270
                    if (
                        cell_free_for_net(lx_g, ly_g, net_name)
                        and point_owner.get((lx_g, ly_g)) is None
                        and edge_free_for_net(ex_g, ey_g, lx_g, ly_g, net_name)
                    ):
                        add_grid_seg(ex_g, ey_g, lx_g, ly_g, net_name)
                        hard_terminal[(lx_g, ly_g)] = net_name
                        best_lbl_pt = (lx_g, ly_g, lang)
                        break

                if best_lbl_pt is None:
                    pr0 = clist[0]
                    lang = 180 if pr0["pang"] == 0 else (0 if pr0["pang"] == 180 else (90 if pr0["pang"] == 270 else 270))
                    best_lbl_pt = (pr0["egx"], pr0["egy"], lang)

                lx_mm, ly_mm = best_lbl_pt[0] * 2.54, best_lbl_pt[1] * 2.54
                lang = best_lbl_pt[2]
                just = "right" if lang == 180 else ("left" if lang == 0 else ("left" if lang == 90 else "right"))
                lw_ = len(net_name) * 0.95 * SCH_CHAR_W + 1.5
                occupied.append({0: (lx_mm, ly_mm - 0.7, lx_mm + lw_, ly_mm + 0.7),
                                 180: (lx_mm - lw_, ly_mm - 0.7, lx_mm, ly_mm + 0.7),
                                 90: (lx_mm - 0.7, ly_mm - lw_, lx_mm + 0.7, ly_mm),
                                 270: (lx_mm - 0.7, ly_mm, lx_mm + 0.7, ly_mm + lw_)}[lang])

                if net_name in label_mode_nets and net_name not in port_set and net_name not in self.shared_nets:
                    ljust = "right bottom" if lang in (180, 270) else "left bottom"
                    lines.append(
                        f'\t(label "{net_name}" (at {lx_mm:.2f} {ly_mm:.2f} {lang}) (effects (font (size 0.95 0.95)) (justify {ljust})) (uuid "{det_uuid(f"{self.filename}_llbl_{c_idx}_{net_name}")}"))'
                    )
                elif is_port_hlbl:
                    emitted_hlabels.add(net_name)
                    lines.append(
                        f'\t(hierarchical_label "{net_name}" (shape bidirectional) (at {lx_mm:.2f} {ly_mm:.2f} {lang}) (effects (font (size 1.0 1.0) bold) (justify {just})) (uuid "{det_uuid(f"{self.filename}_hlbl_{c_idx}_{net_name}")}"))'
                    )
                else:
                    lines.append(
                        f'\t(global_label "{net_name}" (shape bidirectional) (at {lx_mm:.2f} {ly_mm:.2f} {lang}) (effects (font (size 0.95 0.95)) (justify {just})) (uuid "{det_uuid(f"{self.filename}_glbl_{c_idx}_{net_name}")}") (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (effects (font (size 1.0 1.0)) (hide yes))))'
                    )
            else:
                wired_labels.append((c_idx, net_name, clist))

        # Internal fully-wired nets, after every flag is down: a label on one of the net's horizontal
        # runs, the longest first, at the first spot along it where the text covers no symbol, text or
        # label (else at the start of the longest run)
        for c_idx, net_name, clist in wired_labels:
            h_set = {pt for pt, eo in h_edge_owner.items() if eo == net_name}
            runs: list[tuple[int, int, int]] = []
            for (gx, gy) in h_set:
                if (gx - 1, gy) in h_set:
                    continue
                n_run = 0
                while (gx + n_run, gy) in h_set:
                    n_run += 1
                runs.append((n_run, gx, gy))
            runs.sort(key=lambda r_: (-r_[0], r_[2], r_[1]))
            tw_ = len(net_name) * 0.85 * SCH_CHAR_W
            spot: tuple[float, float] | None = None
            for n_run, gx, gy in runs:
                for k_ in range(n_run):
                    x_mm = (gx + k_) * 2.54 + 0.5
                    if x_mm + tw_ > (gx + n_run) * 2.54 + 0.01:
                        break
                    r_ = (x_mm, gy * 2.54 - 1.3, x_mm + tw_, gy * 2.54 - 0.1)
                    if is_free(r_):
                        spot = (x_mm, gy * 2.54)
                        break
                if spot is not None:
                    break
            if spot is None:
                if runs:
                    n_run, gx, gy = runs[0]
                    spot = ((gx + (1 if n_run > 2 else 0)) * 2.54 + 0.5, gy * 2.54)
                else:
                    spot = (clist[0]["egx"] * 2.54, clist[0]["egy"] * 2.54)
            wx_mm, wy_mm = spot
            occupied.append((wx_mm, wy_mm - 1.3, wx_mm + tw_, wy_mm - 0.1))
            lines.append(
                f'\t(label "{net_name}" (at {wx_mm:.2f} {wy_mm:.2f} 0) (fields_autoplaced yes) (effects (font (size 0.85 0.85)) (justify left bottom)) (uuid "{det_uuid(f"{self.filename}_nlbl_{c_idx}_{net_name}")}"))'
            )

        # --- Emit merged maximal collinear `(wire ...)` segments and automatic `(junction ...)` dots ---
        all_nets_on_sheet = sorted(set( list(h_edge_owner.values()) + list(v_edge_owner.values()) ))
        w_idx = 0
        j_idx = 0
        for net_name in all_nets_on_sheet:
            # Find degree of each grid vertex for `net_name`
            deg: dict[tuple[int, int], int] = {}
            for (gx, gy), eo in h_edge_owner.items():
                if eo == net_name:
                    deg[(gx, gy)] = deg.get((gx, gy), 0) + 1
                    deg[(gx + 1, gy)] = deg.get((gx + 1, gy), 0) + 1
            for (gx, gy), eo in v_edge_owner.items():
                if eo == net_name:
                    deg[(gx, gy)] = deg.get((gx, gy), 0) + 1
                    deg[(gx, gy + 1)] = deg.get((gx, gy + 1), 0) + 1

            junction_pts: set[tuple[int, int]] = {pt for pt, d in deg.items() if d >= 3}
            for jx, jy in sorted(junction_pts):
                j_idx += 1
                lines.append(
                    f'\t(junction (at {jx * 2.54:.2f} {jy * 2.54:.2f}) (diameter 0) (color 0 0 0 0) (uuid "{det_uuid(f"{self.filename}_junc_{j_idx}")}"))'
                )

            # Merge horizontal runs for `net_name` (splitting at junction_pts or hard_terminal pins)
            for gy in range(NY):
                gx = 0
                while gx < NX - 1:
                    if h_edge_owner.get((gx, gy)) == net_name:
                        x_start = gx
                        gx += 1
                        while (
                            gx < NX - 1
                            and h_edge_owner.get((gx, gy)) == net_name
                            and (gx, gy) not in junction_pts
                            and (gx, gy) not in hard_terminal
                        ):
                            gx += 1
                        x_end = gx
                        w_idx += 1
                        lines.append(
                            f'\t(wire (pts (xy {x_start * 2.54:.2f} {gy * 2.54:.2f}) (xy {x_end * 2.54:.2f} {gy * 2.54:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(f"{self.filename}_mw_{w_idx}")}"))'
                        )
                    else:
                        gx += 1

            # Merge vertical runs for `net_name` (splitting at junction_pts or hard_terminal pins)
            for gx in range(NX):
                gy = 0
                while gy < NY - 1:
                    if v_edge_owner.get((gx, gy)) == net_name:
                        y_start = gy
                        gy += 1
                        while (
                            gy < NY - 1
                            and v_edge_owner.get((gx, gy)) == net_name
                            and (gx, gy) not in junction_pts
                            and (gx, gy) not in hard_terminal
                        ):
                            gy += 1
                        y_end = gy
                        w_idx += 1
                        lines.append(
                            f'\t(wire (pts (xy {gx * 2.54:.2f} {y_start * 2.54:.2f}) (xy {gx * 2.54:.2f} {y_end * 2.54:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(f"{self.filename}_mw_{w_idx}")}"))'
                        )
                    else:
                        gy += 1

        lines.append(")")
        return "\n".join(lines) + "\n"


def prune_single_ports(subsheets: list) -> None:
    """A sheet port that no other sheet shares connects to nothing: drop it (its net stays
    local to its sheet)."""
    counts: dict[str, int] = {}
    for sub in subsheets:
        for p_ in set(sub.ports):
            counts[p_] = counts.get(p_, 0) + 1
    for sub in subsheets:
        sub.ports = [p_ for p_ in sub.ports if counts[p_] > 1]
    sheets_of: dict[str, set[int]] = {}
    for i_, sub in enumerate(subsheets):
        for inst in sub.instances:
            for n_ in inst["pin_nets"].values():
                sheets_of.setdefault(n_, set()).add(i_)
    for sub in subsheets:
        sub.shared_nets = {n_ for n_, ss in sheets_of.items() if len(ss) > 1}


def build_root_sheet_text(
    proj_name: str,
    root_uuid: str,
    title: str,
    comment1: str,
    comment2: str,
    subsheets: list[SubSheetBuilder],
    sheet_positions: list[tuple[float, float, float, float]],
    notes: list[tuple[float, float, str]] | None = None,
    left_port_sheets: set[int] | None = None,
    flag_origin: tuple[float, float] = (25.4, 170.18),
) -> str:
    """Builds the parent hierarchy overview sheet and wires matching ports between left and right subsheets.

    Every supply rail and ground used anywhere in the project gets one PWR_FLAG here: the
    rails arrive from batteries, the AD3 or LDO outputs, all of which are passive pins in
    these symbols, so without a flag ERC cannot tell a rail is driven."""
    left_port_sheets = left_port_sheets or set()
    used_power: list[str] = []      # rails are flagged on the sub-sheets (SubSheetBuilder.render)
    lib_lines: list[str] = []
    for sid in [f"NMR:{n}" for n in used_power] + ["NMR:PWR_FLAG"]:
        lib_lines.extend(_lib_symbol_lines(sid))
    lines = [
        "(kicad_sch",
        "\t(version 20250114)",
        '\t(generator "eeschema")',
        '\t(generator_version "10.0")',
        f'\t(uuid "{root_uuid}")',
        '\t(paper "A4")',
        "\t(title_block",
        f'\t\t(title "{title}")',
        f'\t\t(date "{SCH_DATE}")',
        f'\t\t(rev "{SCH_REV}")',
        '\t\t(company "EECS 397 / 326 / 600 Pulsed NMR System")',
        f'\t\t(comment 1 "{comment1}")',
        f'\t\t(comment 2 "{comment2}")',
        "\t)",
        "\t(lib_symbols",
        *lib_lines,
        "\t)",
    ]
    # Power-flag row: rail symbol on top, a short wire, the flag below
    fx0, fy0 = flag_origin
    for i, net in enumerate(used_power):
        x = fx0 + i * 15.24
        is_gnd = net.startswith("GND")
        y_sym = fy0
        y_flag = fy0      # flag pin on the rail symbol pin: they connect without a wire
        lines.extend(_power_instance_lines(proj_name, root_uuid, f"NMR:{net}", f"#PWR0{i + 1:03d}", net, x, y_sym, f"root_pwr_{net}", sheet_path=f"/{root_uuid}"))
        lines.extend(_power_instance_lines(proj_name, root_uuid, "NMR:PWR_FLAG", f"#FLG0{i + 1:03d}", "PWR_FLAG", x, y_flag, f"root_flg_{net}", sheet_path=f"/{root_uuid}", rot=0 if is_gnd else 180))
    if notes:
        for idx, (nx, ny, ntxt) in enumerate(notes):
            lines.append(
                f'\t(text "{ntxt}" (exclude_from_sim yes) (at {nx:.2f} {ny:.2f} 0) (effects (font (size 1.50 1.50) bold) (justify left)) (uuid "{det_uuid(proj_name+f"_rnote_{idx}")}"))'
            )

    right_pins_by_name: dict[str, tuple[float, float]] = {}
    chan_idx = 0

    for s_idx, (sub, (sx, sy, sw, sh)) in enumerate(zip(subsheets, sheet_positions)):
        lines.extend([
            "\t(sheet",
            f"\t\t(at {sx:.2f} {sy:.2f})",
            f"\t\t(size {sw:.2f} {sh:.2f})",
            "\t\t(exclude_from_sim yes)",
            "\t\t(in_bom yes)",
            "\t\t(on_board yes)",
            "\t\t(dnp no)",
            "\t\t(fields_autoplaced yes)",
            "\t\t(stroke (width 0.254) (type solid))",
            "\t\t(fill (color 245 248 255 1.0000))",
            f'\t\t(uuid "{sub.sheet_sym_uuid}")',
            f'\t\t(property "Sheetname" "{sub.sheet_name}" (at {sx:.2f} {sy - 1.5:.2f} 0) (effects (font (size 1.45 1.45) bold) (justify left bottom)))',
            f'\t\t(property "Sheetfile" "{sub.filename}" (at {sx:.2f} {sy + sh + 1.5:.2f} 0) (effects (font (size 1.15 1.15)) (justify left top)))',
        ])
        for pidx, pname in enumerate(sub.ports):
            py = sy + 7.62 + pidx * 5.08
            is_cross_col = (
                s_idx in left_port_sheets
                and pname in right_pins_by_name
                and right_pins_by_name[pname][0] < sx - 15.0
            )
            if is_cross_col:
                px = sx
                pang = 180
                pjust = "left"
            else:
                px = sx + sw
                pang = 0
                pjust = "right"
            lines.extend([
                f'\t\t(pin "{pname}" bidirectional',
                f"\t\t\t(at {px:.2f} {py:.2f} {pang})",
                f"\t\t\t(effects (font (size 1.10 1.10)) (justify {pjust}))",
                f'\t\t\t(uuid "{det_uuid(proj_name+f"_spin_{sub.filename}_{pname}")}")',
                "\t\t)",
            ])
        lines.extend([
            "\t\t(instances",
            f'\t\t\t(project "{proj_name}"',
            f'\t\t\t\t(path "/{root_uuid}"',
            f'\t\t\t\t\t(page "{sub.page_num}")',
            "\t\t\t\t)",
            "\t\t\t)",
            "\t\t)",
            "\t)",
        ])
        for pidx, pname in enumerate(sub.ports):
            py = sy + 7.62 + pidx * 5.08
            is_cross_col = (
                s_idx in left_port_sheets
                and pname in right_pins_by_name
                and right_pins_by_name[pname][0] < sx - 15.0
            )
            if is_cross_col:
                px1, py1 = right_pins_by_name[pname]
                px2, py2 = sx, py
                if abs(py1 - py2) < 0.01:
                    lines.append(
                        f'\t(wire (pts (xy {px1:.2f} {py1:.2f}) (xy {px2:.2f} {py2:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(proj_name+f"_rwire_dir_{sub.filename}_{pname}")}"))'
                    )
                else:
                    mx = round((px1 + 15.24 + chan_idx * 2.54) / 2.54) * 2.54
                    chan_idx += 1
                    lines.append(
                        f'\t(wire (pts (xy {px1:.2f} {py1:.2f}) (xy {mx:.2f} {py1:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(proj_name+f"_rwire_a_{sub.filename}_{pname}")}"))'
                    )
                    lines.append(
                        f'\t(wire (pts (xy {mx:.2f} {py1:.2f}) (xy {mx:.2f} {py2:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(proj_name+f"_rwire_b_{sub.filename}_{pname}")}"))'
                    )
                    lines.append(
                        f'\t(wire (pts (xy {mx:.2f} {py2:.2f}) (xy {px2:.2f} {py2:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(proj_name+f"_rwire_c_{sub.filename}_{pname}")}"))'
                    )
            else:
                px = sx + sw
                x_end = px + 7.62
                right_pins_by_name[pname] = (x_end, py)
                lines.append(
                    f'\t(wire (pts (xy {px:.2f} {py:.2f}) (xy {x_end:.2f} {py:.2f})) (stroke (width 0) (type default)) (uuid "{det_uuid(proj_name+f"_rw_{sub.filename}_{pname}")}"))'
                )
                lines.append(
                    f'\t(global_label "{pname}" (shape bidirectional) (at {x_end:.2f} {py:.2f} 0) (effects (font (size 1.05 1.05) bold) (justify left)) (uuid "{det_uuid(proj_name+f"_rgl_{sub.filename}_{pname}")}") (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes))))'
                )

    lines.append("\t(sheet_instances")
    lines.append('\t\t(path "/" (page "1"))')
    for sub in subsheets:
        lines.append(f'\t\t(path "/{sub.sheet_sym_uuid}" (page "{sub.page_num}"))')
    lines.append("\t)")
    lines.append(")")
    # A port that only one sheet uses gets a local label, not a global one: a global label
    # that appears once connects to nothing and ERC (rightly) warns about it.
    import re as _re
    names = _re.findall(r'\(global_label "([^"]+)"', "\n".join(lines))
    singles = {n for n in names if names.count(n) == 1}
    out = []
    for ln in lines:
        m = _re.match(r'(\s*)\(global_label "([^"]+)" \(shape \w+\) (\(at [^)]*\)) (\(effects .*?\)) (\(uuid "[^"]+"\))', ln)
        if m and m.group(2) in singles:
            ln = f'{m.group(1)}(label "{m.group(2)}" {m.group(3)} {m.group(4)} {m.group(5)})'
        out.append(ln)
    return "\n".join(out) + "\n"


# ===========================================================================
# PART 3: Project files — net classes, design rules, every DRC/ERC check enabled
# ===========================================================================
def write_project_tables_and_pro(proj_dir: pathlib.Path, proj_name: str) -> None:
    write_project(proj_dir, proj_name, LIB_DIR / "NMR_Custom.kicad_sym", FP_LIB_DIR,
                  NETCLASSES, NETCLASS_PATTERNS, DESIGN_RULES)
    write_dru(proj_dir, proj_name, FINE_PITCH_REFS.get(proj_name, []))


FINE_PITCH_REFS = {
    "NMR_Probe_Main": ["U1"],
    "NMR_AFE_Transceiver_Gradient": ["U_HBA", "U_HBB", "U_LDO", "U_LDO_5V", "U_CS"],
}


# ===========================================================================
# PART 4: Project 1 — `NMR_Probe_Main` (4 Hierarchical A4 Sheets + Double-Sided 4L PCB)
# ===========================================================================
def build_project_1_probe_main() -> dict:
    """The probe's main board, under its own revision (PROBE_MAIN_REV): 3.1 added thermal reliefs."""
    global SCH_REV, SCH_DATE
    saved = (SCH_REV, SCH_DATE)
    SCH_REV, SCH_DATE = PROBE_MAIN_REV, PROBE_MAIN_DATE
    try:
        return _build_project_1_probe_main()
    finally:
        SCH_REV, SCH_DATE = saved


def _build_project_1_probe_main() -> dict:
    proj_name = "NMR_Probe_Main"
    proj_dir = KICAD_ROOT / proj_name
    proj_dir.mkdir(parents=True, exist_ok=True)
    write_project_tables_and_pro(proj_dir, proj_name)
    root_uuid = det_uuid(f"{proj_name}_root")

    # Sheet 2: Balanced 100-Ohm RF Probe & Matching Network (A4) — Symmetric Tank (L1 || C1 || C_TRIM Vertical) + Series Match (C2A, C2B)
    s2 = SubSheetBuilder(
        proj_name, "probe_rf_match.kicad_sch",
        "1_RF_Probe_And_Balanced_100Ohm_Match",
        "Sheet 2: Balanced 100-Ohm RF Probe & Matching Network",
        2, root_uuid, det_uuid(f"{proj_name}_s2_sym"),
        comment1="Bore Tip (z = 0 mm) on Top/Bottom (F.Cu & B.Cu, GND_AFE)",
        comment2="Tuned to f0 = 20.170 MHz (100 Ohm Diff Match, Q = 114.3)",
        ports=["MATCH_P", "MATCH_N"],
    )
    s2.add_box(20.0, 20.0, 275.0, 165.0, "Balanced 100-Ohm RF Probe Tank (Vertical L1 || C1 || C_TRIM) & Symmetric Capacitive Match (C2A, C2B)")
    s2.place("NMR:L_Coil_V", "L1", "2929SQ-331_330nH_Q114", G(28), G(34), {"1": "COIL_P", "2": "COIL_N"})
    # probe tank and match retuned for the rev-3 magnet (f0 18.29 MHz): C1 needs 208 pF there (the
    # 180 pF fixed + 5-30 pF trimmer spans 185-210 pF), C2a = C2b 46.1 pF -> 47 pF (RF doc section 7.4)
    # voltage ratings: ~100 V pk across C1 and the trimmer at full TX drive (RF doc section 1), ~32 V pk
    # across each series match capacitor
    s2.place("NMR:C_V", "C1", "180pF_C0G_250V_NonMag", G(44), G(34), {"1": "COIL_P", "2": "COIL_N"})
    s2.place("NMR:C_Trim_V", "C_TRIM", "5-30pF_NonMag_Trim", G(60), G(34), {"1": "COIL_P", "2": "COIL_N"})
    s2.place("NMR:C", "C2A", "47pF_C0G_100V_MatchP", G(80), G(31), {"1": "COIL_P", "2": "MATCH_P"})
    s2.place("NMR:C", "C2B", "47pF_C0G_100V_MatchN", G(80), G(37), {"1": "COIL_N", "2": "MATCH_N"})

    # Sheet 3: ADGS5412 Quad SPST T/R Duplexer, Decoupling C3..C8, PWB-2-BLC RX Balun, Diff TX Coax, & M2 Standoffs (A4)
    s3 = SubSheetBuilder(
        proj_name, "probe_duplexer_baluns.kicad_sch",
        "2_ADGS5412_Duplexer_And_PWB2010L_Baluns",
        "Sheet 3: ADGS5412 Duplexer, RX Balun, Diff TX Coax & M2 Holes",
        3, root_uuid, det_uuid(f"{proj_name}_s3_sym"),
        comment1="ADGS5412BCPZ (LFCSP-24) 28 mm from the coil, decoupled on F.Cu at its pins",
        comment2="PWB-2-BLC 1:2 RX balun + TS5A3166 RX clamp + differential TX coax + 4x M2 holes",
        ports=["MATCH_P", "MATCH_N"],
    )
    s3.add_box(12.0, 14.0, 283.0, 170.0, "ADGS5412 T/R Switch (TX: SW1, SW2 | RX: SW3, SW4 in MATCH_P/N) -> PWB-2-BLC 1:2 RX Balun -> TS5A3166 RX Clamp, & M2 Holes")
    # Left to right: the match (ports MATCH_P/N) and its bleeders, the switch, then the TX coax at
    # the top right of it and the RX path below: balun, clamp, RX SMA.  The control header sits at
    # the left with its SPI rows level with the switch's SPI pins.
    # docs/ADGS5412.pdf Table 9: SW1 = D1/S1, SW2 = D2/S2, SW3 = D3/S3, SW4 = D4/S4; EP to VSS.
    # RX: SW3 and SW4 are series switches in MATCH_P and MATCH_N ahead of the balun (each OFF switch
    # sees only its own leg, about +-8.5 V pk in TX, inside the +-12 V rails; with the switch after the
    # balun it saw the full ~17 V pk differential to ground), and a TS5A3166 shunts the 50 ohm RX
    # line to ground during TX, driven straight from AD3 DIO10 through the isolator (TR_GATE_ISO, high
    # = TX = clamp on; the ISO7740's outputs default high, so an undriven AD3 leaves it clamped).
    s3.place(
        "NMR:ADGS5412", "U1", "ADGS5412BCPZ", G(46), G(32),
        {
            "1": "MATCH_P", "2": "TX_IN_P", "18": "MATCH_N", "17": "TX_IN_N",
            "14": "MATCH_P", "13": "RX_BAL_P", "5": "MATCH_N", "6": "RX_BAL_N",
            "21": "SPI_CS_ISO", "22": "SPI_SCLK_ISO", "23": "SPI_SDI_ISO", "20": "ADGS_SDO",
            "15": "+12V_AFE", "3": "-12V_AFE", "25": "-12V_AFE", "9": "+5V_AFE", "4": "GND_AFE", "11": "GND_AFE",
            "7": "NC_U1_7", "8": "NC_U1_8", "10": "NC_U1_10", "12": "NC_U1_12", "16": "NC_U1_16",
            "19": "NC_U1_19", "24": "NC_U1_24",
        },
    )
    # DC path for the tank in RX (C2A/C2B block DC); the balun's grounded centre tap is a second
    # one only while SW3/SW4 are on
    s3.place("NMR:R_V", "R_BLEED_P", "100k_Bleed", G(28), G(25), {"1": "MATCH_P", "2": "GND_AFE"})
    s3.place("NMR:R_V", "R_BLEED_N", "100k_Bleed", G(32), G(29), {"1": "MATCH_N", "2": "GND_AFE"})
    s3.place(
        "NMR:Conn_8Pin_R", "J_AFE_CTRL", "IDC_2x04_IsoSPI_Pwr", G(14), G(37),
        {
            "1": "+12V_AFE", "2": "-12V_AFE", "3": "+5V_AFE", "4": "GND_AFE",
            "5": "SPI_CS_ISO", "6": "SPI_SCLK_ISO", "7": "SPI_SDI_ISO", "8": "TR_GATE_ISO",
        },
    )
    # SDO is open drain (Table 9): pulled up to VL.  Nothing carries it off the board (the IDC's
    # pin 8 is TR_GATE), so register readback means probing R_SDO's pad
    s3.place("NMR:R", "R_SDO", "10k", G(31), G(44), {"1": "+5V_AFE", "2": "ADGS_SDO"})
    s3.place("NMR:Conn_SMA", "J_TX_P", "SMA_TX_P_50Ohm", G(106), G(17), {"1": "TX_IN_P", "2": "GND_AFE"}, fp_override="Connector_Coaxial:SMA_Amphenol_132134_Vertical")
    s3.place("NMR:Conn_SMA", "J_TX_N", "SMA_TX_N_50Ohm", G(106), G(23), {"1": "TX_IN_N", "2": "GND_AFE"}, fp_override="Connector_Coaxial:SMA_Amphenol_132134_Vertical")
    # The balun is a Coilcraft PWB-2-BLC (Doc 591-2, type B, 1:2: 0.20-400 MHz, 0.35 dB), so the
    # match sees the GALI-74+ 50 ohm as the 100 ohm section 6 designed for; primary (pins 1-3) on
    # the 50 ohm side, secondary (6-4) on the balanced side with its centre tap (5) grounded.  Which
    # end of each winding is which only sets the RX phase, so the pins are the ones that keep each
    # net on the pad it had before, with the part turned 180 deg on the board.
    s3.place(
        "NMR:PWB_Balun_R", "T_RX", "PWB-2-BLC_1:2_RX", G(68), G(31),
        {"4": "RX_BAL_P", "5": "GND_AFE", "6": "RX_BAL_N", "3": "RX_50_OUT", "2": "NC_TRX_2", "1": "GND_AFE"},
    )
    s3.place("NMR:TS5A3166", "U_CLAMP", "TS5A3166DBVR_RX_Clamp", G(88), G(32),
             {"2": "RX_50_OUT", "1": "GND_AFE", "3": "GND_AFE", "4": "TR_GATE_ISO", "5": "+5V_AFE"})
    s3.place("NMR:C_V", "C_CLAMP_DEC", "100nF_Clamp_Dec", G(99), G(33), {"1": "+5V_AFE", "2": "GND_AFE"})
    s3.place("NMR:Conn_SMA", "J_RX", "SMA_RX_50Ohm_VNA", G(90), G(23), {"1": "RX_50_OUT", "2": "GND_AFE"}, fp_override="Connector_Coaxial:SMA_Amphenol_132134_Vertical")
    s3.labels("TR_GATE_ISO", "TX_IN_P", "TX_IN_N")
    # Vertical Top-to-Bottom Supply Decoupling Banks (+12V_AFE, -12V_AFE, +5V_AFE -> GND_AFE)
    s3.place("NMR:C_V", "C3", "100nF_VDD", G(22), G(54), {"1": "+12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C6", "4.7uF_25V_X7R_VDD", G(32), G(54), {"1": "+12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C4", "100nF_VSS", G(46), G(54), {"1": "-12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C7", "4.7uF_25V_X7R_VSS", G(56), G(54), {"1": "-12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C5", "100nF_VL", G(70), G(54), {"1": "+5V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C8", "1.0uF_VL", G(80), G(54), {"1": "+5V_AFE", "2": "GND_AFE"})
    s3.place("NMR:MountingHole_M3", "H1", "M2_Standoff_TL", G(102), G(46), {"1": "GND_AFE"}, fp_override="MountingHole:MountingHole_2.2mm_M2_Pad_Via")
    s3.place("NMR:MountingHole_M3", "H2", "M2_Standoff_TR", G(102), G(50), {"1": "GND_AFE"}, fp_override="MountingHole:MountingHole_2.2mm_M2_Pad_Via")
    s3.place("NMR:MountingHole_M3", "H3", "M2_Standoff_BL", G(102), G(54), {"1": "GND_AFE"}, fp_override="MountingHole:MountingHole_2.2mm_M2_Pad_Via")
    s3.place("NMR:MountingHole_M3", "H4", "M2_Standoff_BR", G(102), G(58), {"1": "GND_AFE"}, fp_override="MountingHole:MountingHole_2.2mm_M2_Pad_Via")

    # Sheet 4: Bottom 6-Wire z-Gradient Coil, Series 6A RF Choke Ferrite Beads, & Screw Terminal (A4)
    s4 = SubSheetBuilder(
        proj_name, "probe_bottom_gradient.kicad_sch",
        "3_Bottom_6Wire_zGradient_And_RF_Ferrites",
        "Sheet 4: Bottom 6-Wire z-Gradient & 6A RF Ferrite Beads",
        4, root_uuid, det_uuid(f"{proj_name}_s4_sym"),
        comment1="3 Stacked Turns/Corner on L2 (In1), L3 (In2), L4 (B.Cu)",
        comment2="5.08mm Screw Terminal J_GRAD_IN + 4x 6A RF Ferrite Beads",
        ports=["GRAD_DRV_P", "GRAD_DRV_N", "TO_AUX_TOP_P", "FROM_AUX_TOP_N"],
    )
    s4.add_box(15.0, 20.0, 280.0, 165.0, "Bottom 6-Wire z-Gradient Coil Loop (Top: Forward via FB1..L2..L3..L4..FB3 | Bottom: Return via FB4..FB2)")
    s4.place("NMR:ScrewTerm_2Pin_R", "J_GRAD_IN", "ScrewTerm_Grad_From_AFE", G(14), G(33), {"1": "GRAD_DRV_P", "2": "GRAD_DRV_N"})
    s4.place("NMR:FerriteBead", "FB1", "74279226101_100R_6A", G(28), G(26), {"1": "GRAD_DRV_P", "2": "GBOT_L2_IN"})
    s4.place("NMR:L_GradTurn_L2", "L_GBOT_L2", "Turn1_L2_In1Cu", G(42), G(26), {"1": "GBOT_L2_IN", "2": "GBOT_L2_OUT"}, fp_override=probe_boards.loop_fp_name("L2"))
    s4.place("NMR:L_GradTurn_L3", "L_GBOT_L3", "Turn2_L3_In2Cu", G(56), G(26), {"1": "GBOT_L2_OUT", "2": "GBOT_L3_OUT"}, fp_override=probe_boards.loop_fp_name("L3"))
    s4.place("NMR:L_GradTurn_L4", "L_GBOT_L4", "Turn3_L4_BCu", G(70), G(26), {"1": "GBOT_L3_OUT", "2": "GBOT_OUT_RAW"}, fp_override=probe_boards.loop_fp_name("L4"))
    s4.place("NMR:FerriteBead", "FB3", "74279226101_100R_6A", G(84), G(26), {"1": "GBOT_OUT_RAW", "2": "TO_AUX_TOP_P"})
    # 2 x 2 stacking header: two pins per gradient lead (3.5 A), soldered through both boards
    s4.place("NMR:Conn_Stack_2x2", "J_AUX_BOT", "Stack_2x2_To_Aux", G(98), G(33),
             {"1": "TO_AUX_TOP_P", "2": "TO_AUX_TOP_P", "3": "FROM_AUX_TOP_N", "4": "FROM_AUX_TOP_N"})
    s4.place("NMR:FerriteBead_RL", "FB4", "74279226101_100R_6A", G(70), G(42), {"1": "FROM_AUX_TOP_N", "2": "GRET_MID"})
    s4.place("NMR:FerriteBead_RL", "FB2", "74279226101_100R_6A", G(42), G(42), {"1": "GRET_MID", "2": "GRAD_DRV_N"})

    subsheets = [s2, s3, s4]
    prune_single_ports(subsheets)
    for sub in subsheets:
        (proj_dir / sub.filename).write_text(sub.render(), encoding="utf-8")

    root_text = build_root_sheet_text(
        proj_name, root_uuid,
        "NMR Main Probe Board (Bottom) — Hierarchy Overview",
        "Double-Sided 4-Layer 0.80 mm FR-4 with M3 Corner Standoffs",
        "Galvanic Isolation: L1 RF (GND_AFE) vs L2-L4 Grad (GND_AD3)",
        subsheets,
        [
            (25.4, 30.48, 91.44, 27.94),
            (162.56, 30.48, 91.44, 43.18),
            (25.4, 96.52, 91.44, 33.02),
        ],
        notes=[
            (25.4, 18.0, "NMR_Probe_Main Hierarchy (3 Functional Sub-Sheets on A4 Pages, Inter-Sheet Ports Wired):"),
            (25.4, 148.0, "Double-Sided Layout: Decoupling C3..C8 and Ferrite Beads FB2/FB4 placed on B.Cu."),
        ],
        left_port_sheets={1},
    )
    sch_path = proj_dir / f"{proj_name}.kicad_sch"
    sch_path.write_text(root_text, encoding="utf-8")

    all_insts = [inst for sub in subsheets for inst in sub.instances]
    net_pins = netlist.parse(netlist.export(sch_path, proj_dir / f"{proj_name}.net"))
    bad_nets = netlist.verify_intent(all_insts, net_pins)
    if bad_nets:
        raise SystemExit(f"{proj_name}: the schematic does not connect what the generator placed:\n  "
                         + "\n  ".join(bad_nets))
    short_map = netlist.apply(all_insts, net_pins)
    if SCH_ONLY:
        return {"name": proj_name, "sch": sch_path, "pcb": None, "dir": proj_dir}
    pcb_path = probe_boards.build_main(proj_dir / f"{proj_name}.kicad_pcb", proj_name, all_insts, short_map)
    return {"name": proj_name, "sch": sch_path, "pcb": pcb_path, "dir": proj_dir, "sheets": 4}


# ===========================================================================
# PART 5: Project 2 — `NMR_Probe_Aux_Top` (2 Hierarchical A4 Sheets + 4-Layer PCB)
# ===========================================================================
def build_project_2_probe_aux_top() -> dict:
    proj_name = "NMR_Probe_Aux_Top"
    proj_dir = KICAD_ROOT / proj_name
    proj_dir.mkdir(parents=True, exist_ok=True)
    write_project_tables_and_pro(proj_dir, proj_name)
    root_uuid = det_uuid(f"{proj_name}_root")

    s2 = SubSheetBuilder(
        proj_name, "aux_top_gradient_coil.kicad_sch",
        "1_Top_6Wire_zGradient_And_RF_Ferrites",
        "Sheet 2: Top 6-Wire z-Gradient & 6A RF Ferrite Beads",
        2, root_uuid, det_uuid(f"{proj_name}_s2_sym"),
        comment1="4-Layer 0.80 mm FR-4 (6.4 mm wide paddle): L2 + L3 + L4",
        comment2="No ferrite beads here: the main board's FB3/FB4 (>= 45 mm out) bound this turn group",
        ports=["GTOP_L2_IN", "GTOP_L4_OUT"],
    )
    s2.add_box(20.0, 25.0, 275.0, 155.0, "Top 6-Wire z-Gradient Coil Loop (Forward: header..L2..L3..L4..header)")
    # The aux board is turned over onto the main board, so its header pins 1/2 land on main pins 3/4.
    # Its beads sat 35 mm from the coil, inside the 45 mm the magnet's field allows ferrite (section
    # 8.3), and the tab cannot reach further out; the main board's FB3 (to the aux) and FB4 (from it),
    # now past 45 mm, bound the aux turn group at RF.
    s2.place("NMR:Conn_Stack_2x2_R", "J_AUX_TOP", "Stack_2x2_From_Main", G(18), G(34),
             {"1": "GTOP_L4_OUT", "2": "GTOP_L4_OUT", "3": "GTOP_L2_IN", "4": "GTOP_L2_IN"})
    s2.place("NMR:L_GradTurn_L2", "L_GTOP_L2", "Top_Turn1_L2_In1Cu", G(54), G(26), {"1": "GTOP_L2_IN", "2": "GTOP_L2_OUT"}, fp_override=probe_boards.loop_fp_name("L2"))
    s2.place("NMR:L_GradTurn_L3", "L_GTOP_L3", "Top_Turn2_L3_In2Cu", G(72), G(26), {"1": "GTOP_L2_OUT", "2": "GTOP_L3_OUT"}, fp_override=probe_boards.loop_fp_name("L3"))
    s2.place("NMR:L_GradTurn_L4", "L_GTOP_L4", "Top_Turn3_L4_BCu", G(90), G(26), {"1": "GTOP_L3_OUT", "2": "GTOP_L4_OUT"}, fp_override=probe_boards.loop_fp_name("L4"))

    subsheets = [s2]
    prune_single_ports(subsheets)
    for sub in subsheets:
        (proj_dir / sub.filename).write_text(sub.render(), encoding="utf-8")

    root_text = build_root_sheet_text(
        proj_name, root_uuid,
        "NMR Auxiliary Probe Board (Top) — Hierarchy Overview",
        "4-Layer 0.80 mm FR-4 Paddle Above 2929SQ-331 in 11 mm Bore",
        "Combined: G/I = 89.01 mT/m/A, L = 743.2 nH, R = 484.6 mOhm",
        subsheets,
        [(40.64, 45.72, 116.84, 30.48)],
        notes=[
            (40.64, 28.0, "NMR_Probe_Aux_Top Hierarchy (Top 6-Wire z-Gradient Daughterboard):"),
            (40.64, 96.0, "Connects in series with NMR_Probe_Main via J_AUX_BOT <-> J_AUX_TOP outside the magnet bore (z = 31 mm), pins soldered through both boards."),
        ],
    )
    sch_path = proj_dir / f"{proj_name}.kicad_sch"
    sch_path.write_text(root_text, encoding="utf-8")

    all_insts = [inst for sub in subsheets for inst in sub.instances]
    net_pins = netlist.parse(netlist.export(sch_path, proj_dir / f"{proj_name}.net"))
    bad_nets = netlist.verify_intent(all_insts, net_pins)
    if bad_nets:
        raise SystemExit(f"{proj_name}: the schematic does not connect what the generator placed:\n  "
                         + "\n  ".join(bad_nets))
    short_map = netlist.apply(all_insts, net_pins)
    if SCH_ONLY:
        return {"name": proj_name, "sch": sch_path, "pcb": None, "dir": proj_dir}
    pcb_path = probe_boards.build_aux(proj_dir / f"{proj_name}.kicad_pcb", proj_name, all_insts, short_map)
    return {"name": proj_name, "sch": sch_path, "pcb": pcb_path, "dir": proj_dir, "sheets": 2}


# ===========================================================================
# PART 6: Project 3 — `NMR_AFE_Transceiver_Gradient` (6 A4 Sheets + Double-Sided 4L PCB)
# ===========================================================================
def build_project_3_afe_board() -> dict:
    """The AFE board, under its own revision (AFE_REV, AFE_DATE): rev 4 moved the bridge logic to
    +3V3_AD3 and gave the +5 V LT3042 its own input capacitor; 4.1 added thermal reliefs; 4.2 added
    an LED on each battery rail."""
    global SCH_REV, SCH_DATE
    saved = (SCH_REV, SCH_DATE)
    SCH_REV, SCH_DATE = AFE_REV, AFE_DATE
    try:
        return _build_project_3_afe_board()
    finally:
        SCH_REV, SCH_DATE = saved


def _build_project_3_afe_board() -> dict:
    proj_name = "NMR_AFE_Transceiver_Gradient"
    proj_dir = KICAD_ROOT / proj_name
    proj_dir.mkdir(parents=True, exist_ok=True)
    write_project_tables_and_pro(proj_dir, proj_name)
    root_uuid = det_uuid(f"{proj_name}_root")

    # Sheet 2: Galvanically Isolated RF Transmitter (THS3092DDA BTL + Symmetric Top/Bottom Feedback + Vertical Decoupling)
    s2 = SubSheetBuilder(
        proj_name, "afe_rf_transmitter.kicad_sch",
        "1_Isolated_THS3092_BTL_RF_Transmitter",
        "Sheet 2: Galvanically Isolated RF Transmit Chain (THS3092 BTL)",
        2, root_uuid, det_uuid(f"{proj_name}_s2_sym"),
        comment1="20.4 V_pk,diff (2.08 W_pk) on +-12 V_AFE -> t_90 = 3.32 us",
        comment2="Includes Local 100nF + 10uF Supply Decoupling on V+ and V- (B.Cu)",
        ports=["TX_PRI"],
    )
    s2.add_box(15.0, 16.0, 280.0, 170.0, "Galvanically Isolated BTL RF Transmitter (Symmetric THS3092DDA Feedback) & Vertical Decoupling")
    s2.place(
        "NMR:PWB_Balun", "T_TX_ISO", "PWB2010-1L_1:1_CT", G(30), G(28),
        {"1": "TX_PRI", "2": "GND_AD3", "3": "GND_AD3", "6": "TX_IN_P", "5": "GND_AFE", "4": "TX_IN_N"},
    )
    s2.place(
        "NMR:THS3092", "U_TX", "THS3092DDA_BTL", G(58), G(28),
        {
            "1": "TX_PA_P", "2": "TX_FB_P", "3": "TX_IN_P", "4": "-12V_AFE",
            "5": "TX_IN_N", "6": "TX_FB_N", "7": "TX_PA_N", "8": "+12V_AFE", "9": "-12V_AFE",
        },
    )
    # Mirror-Symmetric Top & Bottom BTL Feedback Networks around U_TX
    # Gain 1 + 634/84.5 = 8.50 per stage (was 1 + 825/182 = 5.53): W1 rolls off to 2.52 V pk at f0
    # (-6 dB; the AD3's AWG is -3 dB at 12 MHz), and the full 20.4 V pk differential needs 2.40 V pk.
    # The feedback resistor follows TI's table for this current-feedback part (715 ohm at G = 5,
    # 604 ohm at G = 10; SLOS428), not just the ratio (RF doc section 12.7 item 9).
    s2.place("NMR:R", "R_TX_G1", "84.5R_1%", G(42), G(18), {"1": "GND_AFE", "2": "TX_FB_P"})
    s2.place("NMR:R_RL", "R_TX_F1", "634R_1%", G(58), G(18), {"1": "TX_PA_P", "2": "TX_FB_P"})
    s2.place("NMR:R", "R_TX_G2", "84.5R_1%", G(42), G(38), {"1": "GND_AFE", "2": "TX_FB_N"})
    s2.place("NMR:R_RL", "R_TX_F2", "634R_1%", G(58), G(38), {"1": "TX_PA_N", "2": "TX_FB_N"})
    # R_ISO after the feedback take-off (THS3092 SLOS428B Figures 58-60): in RX the switches are open and
    # each output sees only the coax and the switch's OFF capacitance, ~30 pF.  4.99 ohm (TI's Figure 59
    # value) costs 0.7 dB of drive; Figure 58 wants ~27 ohm at 30 pF (3.3 dB), and a 20-50 ohm-at-100 MHz
    # ferrite (Figure 60) isolates at the oscillation frequency for almost nothing at 18 MHz: the 0805
    # pads take either if a bench test of the open-coax case shows ringing
    s2.place("NMR:R", "R_ISO_P", "4.99R_1%", G(72), G(22), {"1": "TX_PA_P", "2": "TX_OUT_P"})
    s2.place("NMR:R", "R_ISO_N", "4.99R_1%", G(72), G(34), {"1": "TX_PA_N", "2": "TX_OUT_N"})
    # Crossed diodes in series with each leg (RF doc section 12.7 item 10): in TX the drive turns them
    # on (about 1 dB of amplitude); in RX the THS3092's noise and W1's idle noise (95 nV/rtHz x 8.5)
    # are millivolts, far below turn-on, so each pair is ~3 pF in series, and with the coax and the
    # open ADGS5412 behind it the leak into the match falls from -38 to -60 dB or better
    # (simulate_tx_isolation.py).  On the AFE side of the coax: its capacitance completes the divider.
    s2.place("NMR:D", "D_TX_P1", "BAS16J", G(81), G(20), {"2": "TX_OUT_P", "1": "TX_COAX_P"})
    s2.place("NMR:D_RL", "D_TX_P2", "BAS16J", G(81), G(24), {"1": "TX_OUT_P", "2": "TX_COAX_P"})
    s2.place("NMR:D", "D_TX_N1", "BAS16J", G(81), G(32), {"2": "TX_OUT_N", "1": "TX_COAX_N"})
    s2.place("NMR:D_RL", "D_TX_N2", "BAS16J", G(81), G(36), {"1": "TX_OUT_N", "2": "TX_COAX_N"})
    s2.place("NMR:Conn_SMA", "J_TX_P", "SMA_To_Probe_TX_P_Coax", G(96), G(23), {"1": "TX_COAX_P", "2": "GND_AFE"})
    s2.place("NMR:Conn_SMA", "J_TX_N", "SMA_To_Probe_TX_N_Coax", G(96), G(35), {"1": "TX_COAX_N", "2": "GND_AFE"})
    # Vertical Top-to-Bottom Supply Decoupling Banks (+12V_AFE, -12V_AFE -> GND_AFE)
    s2.place("NMR:C_V", "C_TX_DP", "100nF_V+_Dec", G(26), G(55), {"1": "+12V_AFE", "2": "GND_AFE"})
    s2.place("NMR:C_V", "C_TX_BP", "10uF_25V_X7R_V+_Bulk", G(38), G(55), {"1": "+12V_AFE", "2": "GND_AFE"})
    s2.place("NMR:C_V", "C_TX_DN", "100nF_V-_Dec", G(66), G(55), {"1": "-12V_AFE", "2": "GND_AFE"})
    s2.place("NMR:C_V", "C_TX_BN", "10uF_25V_X7R_V-_Bulk", G(78), G(55), {"1": "-12V_AFE", "2": "GND_AFE"})

    # Sheet 3: Case 5 RF Receiver (GALI-74+ LNA + Dual AD8045 BPF + Vertical Bias/Shunt/Decoupling)
    s3 = SubSheetBuilder(
        proj_name, "afe_rf_receiver_case5.kicad_sch",
        "2_Case5_RF_Receiver_GALI74_And_AD8045_MFB",
        "Sheet 3: Case 5 RF Receiver (GALI-74+ LNA & Dual AD8045 BPF)",
        3, root_uuid, det_uuid(f"{proj_name}_s3_sym"),
        comment1="GALI-74+ + 2-resonator LC BPF + Dual AD8045 MFB BPF (f0 = 18.29 MHz, +61 dB)",
        comment2="Dedicated Local 100nF+1uF Decoupling on U_LNA, U_BPF1, U_BPF2",
        ports=["CH1_RF_OUT"],
    )
    s3.add_box(12.0, 14.0, 283.0, 170.0, "RF Receiver Chain (LNA -> 2-Resonator LC BPF -> Stage 1 & 2 MFB BPF -> Balun -> Coax; Top-to-Bottom DC Bias)")
    # Top Tier: LNA Input -> GALI-74+ -> Output Coupling, with Top-to-Bottom Active Bias Feed (R_BIAS -> L_BIAS)
    s3.place("NMR:Conn_SMA_R", "J_RX_IN", "SMA_From_Probe_RX", G(12), G(18), {"1": "RX_SMA_50", "2": "GND_AFE"})
    s3.place("NMR:C", "C_RX_IN", "10nF_C0G", G(26), G(17), {"1": "RX_SMA_50", "2": "LNA_IN"})
    s3.place("NMR:GALI-74+", "U_LNA", "GALI-74+_MMIC", G(40), G(18), {"1": "LNA_IN", "2": "GND_AFE", "3": "LNA_OUT"})
    # GALI-74+ bias from +10 V: datasheet p. 3 gives 66.5 ohm for 80 mA at Vcc = 10 V (82.5 ohm
    # gave 63 mA); it dissipates (10 - 4.8 V) x 78 mA = 0.41 W, so a 1 W 2512, not an 0805
    s3.place("NMR:R_V", "R_BIAS", "66.5R_1%_1W", G(60), G(13), {"1": "+10V_LT3042", "2": "LNA_BIAS_MID"},
             fp_override="Resistor_SMD:R_2512_6332Metric")
    s3.place("NMR:L_Choke_V", "L_BIAS", "4.7uH_RF_Choke", G(72), G(13), {"1": "LNA_BIAS_MID", "2": "LNA_OUT"})
    s3.place("NMR:C_V", "C_LNA_DEC", "100nF_LNA_Dec", G(86), G(13), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s3.place("NMR:C", "C_LNA_OUT", "10nF_C0G", G(52), G(17), {"1": "LNA_OUT", "2": "RXF_IN"})
    # A2 (Software scope F4; simulate_rx_a2.py): a two-resonator LC band-pass between the LNA and
    # stage 1, top-C coupled, ~2 MHz wide at f0 with the MFB pair, so band-pass sampling at 8.33 MS/s
    # folds ~0.5 dB of noise instead of ~4.4 dB.  Air-core 1515SQ-47N (Q ~50-100 at 18 MHz, 2 %)
    # resonate with ~1.5 nF straight into the LNA's and stage 1's ~50 ohm, no taps.  The shunt
    # inductors sit at DC ground, so C_RXF_DC blocks stage 1's 5 V mid-rail from them.
    s3.place("NMR:C_V", "C_RXF1", "1.5nF_C0G_2%", G(16), G(62), {"1": "RXF_IN", "2": "GND_AFE"})
    s3.place("NMR:L_Choke_V", "L_RXF1", "47nH_1515SQ-47NGE", G(25), G(62), {"1": "RXF_IN", "2": "GND_AFE"},
             fp_override="NMR_Custom:Coilcraft_1515SQ")
    s3.place("NMR:C", "C_RXF12", "200pF_C0G_2%", G(32), G(60), {"1": "RXF_IN", "2": "RXF_OUT"})
    s3.place("NMR:L_Choke_V", "L_RXF2", "47nH_1515SQ-47NGE", G(39), G(62), {"1": "RXF_OUT", "2": "GND_AFE"},
             fp_override="NMR_Custom:Coilcraft_1515SQ")
    s3.place("NMR:C_V", "C_RXF2", "1.2nF_C0G_2%", G(48), G(62), {"1": "RXF_OUT", "2": "GND_AFE"})
    s3.place("NMR:C", "C_RXF_DC", "10nF_C0G", G(56), G(60), {"1": "RXF_OUT", "2": "BPF1_S1"})

    # Middle Tier: Stage 1 MFB Bandpass Filter (U_BPF1) -> Stage 2 MFB Bandpass Filter (U_BPF2) -> T_RX_ISO -> J_CH1_OUT
    # Case 5 of section 7 (simulate_gali74_ltc6269_ltspice.py), retuned for the rev-3 magnet's
    # f0 = 18.29 MHz (17.71-18.85 MHz with the bar tolerance) in simulate_bandpass_retune.py
    # (C1 = C2 = 43 pF, R3 = 620), and for A2 in simulate_rx_a2.py: R1 = 56, R2 = 240 to the
    # mid-rail, C1 = C2 = 33 pF, R3 = 1.00 k per stage, +4.5 dB each, which with the LC band-pass
    # puts the chain at +61 dB (+9.1 dB on Case 5; the echo ~0.15 V pk at CH1).  Single supply on +10V_LT3042: +IN and the R2 shunts sit on a 5 V mid-rail reference
    # (BPF_VREF), and the output is AC-coupled into T_RX_ISO so the bias drives no DC into it.
    s3.place("NMR:R", "R_MFB1_1", "56R", G(12), G(36), {"1": "BPF1_S1", "2": "BPF1_MID"})
    s3.place("NMR:R_V", "R_MFB1_2", "240R", G(18), G(44), {"1": "BPF1_MID", "2": "BPF_VREF"})
    s3.place("NMR:C", "C_MFB1_A", "33pF_C0G_2%", G(24), G(36), {"1": "BPF1_MID", "2": "BPF1_INN"})
    s3.place("NMR:C", "C_MFB1_B", "33pF_C0G_2%", G(36), G(25), {"1": "BPF1_MID", "2": "BPF1_OUT"})
    s3.place("NMR:R", "R_MFB1_3", "1.00k_1%", G(36), G(31), {"1": "BPF1_INN", "2": "BPF1_OUT"})
    s3.place(
        "NMR:AD8045", "U_BPF1", "AD8045ARDZ_MFB1", G(36), G(39),
        {"1": "NC_B1", "2": "BPF1_INN", "3": "BPF_VREF", "4": "GND_AFE", "5": "NC_B1B", "6": "BPF1_OUT", "7": "+10V_LT3042", "8": "NC_B1C", "9": "GND_AFE"},
    )

    s3.place("NMR:R", "R_MFB2_1", "56R", G(52), G(36), {"1": "BPF1_OUT", "2": "BPF2_MID"})
    s3.place("NMR:R_V", "R_MFB2_2", "240R", G(58), G(44), {"1": "BPF2_MID", "2": "BPF_VREF"})
    s3.place("NMR:C", "C_MFB2_A", "33pF_C0G_2%", G(64), G(36), {"1": "BPF2_MID", "2": "BPF2_INN"})
    s3.place("NMR:C", "C_MFB2_B", "33pF_C0G_2%", G(76), G(25), {"1": "BPF2_MID", "2": "BPF2_OUT"})
    s3.place("NMR:R", "R_MFB2_3", "1.00k_1%", G(76), G(31), {"1": "BPF2_INN", "2": "BPF2_OUT"})
    s3.place(
        "NMR:AD8045", "U_BPF2", "AD8045ARDZ_MFB2", G(76), G(39),
        {"1": "NC_B2", "2": "BPF2_INN", "3": "BPF_VREF", "4": "GND_AFE", "5": "NC_B2B", "6": "BPF2_OUT", "7": "+10V_LT3042", "8": "NC_B2C", "9": "GND_AFE"},
    )
    s3.place("NMR:C", "C_RX_T2", "470pF_C0G", G(86), G(32), {"1": "BPF2_OUT", "2": "RX_T2_PRI"})
    s3.place(
        "NMR:PWB_Balun", "T_RX_ISO", "PWB1040L_1:2_StepUp", G(94), G(38),
        {"1": "RX_T2_PRI", "2": "GND_AFE", "3": "GND_AFE", "6": "CH1_RF_OUT", "5": "GND_AD3", "4": "GND_AD3"},
    )
    # the 400 ohm across the secondary that every receiver simulation has (simulate_gali74_ltc6269_
    # ltspice.py, simulate_bandpass_retune.py): without it the PWB1040L drives the AD3's 1 Mohm input
    # through an unterminated cable and the response is not the simulated one
    s3.place("NMR:R_V", "R_CH1_TERM", "402R_1%", G(106), G(39), {"1": "CH1_RF_OUT", "2": "GND_AD3"})
    # the 5 V mid-rail reference for both stages
    s3.place("NMR:R_V", "R_VREF1", "10k", G(88), G(58), {"1": "+10V_LT3042", "2": "BPF_VREF"})
    s3.place("NMR:R_V", "R_VREF2", "10k", G(94), G(58), {"1": "BPF_VREF", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C_VREF", "100nF", G(100), G(58), {"1": "BPF_VREF", "2": "GND_AFE"})

    # Bottom Tier: Per-Stage +10V_LT3042 Decoupling Capacitors (Vertical Top-to-Bottom)
    s3.place("NMR:C_V", "C_BPF1_DEC", "100nF_BPF1_Dec", G(30), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C_BPF1_BLK", "1.0uF_BPF1_Bulk", G(42), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C_BPF2_DEC", "100nF_BPF2_Dec", G(68), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C_BPF2_BLK", "1.0uF_BPF2_Bulk", G(80), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})

    # Sheet 4: Screw-Terminal AFE Battery Connector, Dual LT3042 LDOs (+10V & +5V_AFE), & ISO7740DW SPI Isolator (A4)
    s4 = SubSheetBuilder(
        proj_name, "afe_power_and_isolation.kicad_sch",
        "3_LT3042_LDO_And_ISO7740_SPI_Isolator",
        "Sheet 4: Screw-Terminal Battery, Dual LT3042 LDOs & ISO7740",
        4, root_uuid, det_uuid(f"{proj_name}_s4_sym"),
        comment1="5.08mm Screw Terminal J_BAT_AFE + LT3042 (+10V RX & +5V Iso)",
        comment2="ISO7740DW with Dedicated 100nF Decoupling on VCC1 & VCC2",
        ports=["AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE"],
    )
    s4.add_box(12.0, 14.0, 283.0, 170.0, "5.08mm Screw-Terminal AFE Battery, Dual LT3042 LDOs (+10V & +5V_AFE), & ISO7740DW Quad Isolator")
    # battery protection: a fuse, then a MOSFET whose body diode conducts only for the right polarity and
    # whose channel then turns on (gate held at half the rail by 470k/470k, 6 V on a full 12.6 V pack:
    # within the AO3400A's +-12 V, and both are specified on at 4.5 V, a 9 V pack)
    s4.place("NMR:ScrewTerm_3Pin_R", "J_BAT_AFE", "ScrewTerm_+-12V_AFE", G(14), G(16), {"1": "BAT_P12", "2": "GND_AFE", "3": "BAT_N12"})
    # (left column, below the battery terminal: fuse -> MOSFET -> rail, the gate divider under each;
    # the terminal's two battery leads reach the fuses by label)
    s4.place("NMR:Fuse", "F_AFE_P", "2A_Fast_Littelfuse_0466002.NR", G(16), G(32), {"1": "BAT_P12", "2": "BAT_P12_F"})
    s4.place("NMR:AO3407A", "Q_REV_P", "AO3407A_RevPol", G(32), G(32), {"3": "BAT_P12_F", "2": "+12V_AFE", "1": "QP_GATE"})
    s4.place("NMR:R", "R_QP1", "470k", G(39), G(36), {"1": "QP_GATE", "2": "+12V_AFE"})
    s4.place("NMR:R_V", "R_QP2", "470k", G(35), G(39), {"1": "QP_GATE", "2": "GND_AFE"})
    s4.place("NMR:Fuse", "F_AFE_N", "2A_Fast_Littelfuse_0466002.NR", G(16), G(48), {"1": "BAT_N12", "2": "BAT_N12_F"})
    s4.place("NMR:AO3400A", "Q_REV_N", "AO3400A_RevPol", G(32), G(48), {"3": "BAT_N12_F", "2": "-12V_AFE", "1": "QN_GATE"})
    s4.place("NMR:R", "R_QN1", "470k", G(39), G(52), {"1": "QN_GATE", "2": "-12V_AFE"})
    s4.place("NMR:R_V", "R_QN2", "470k", G(35), G(55), {"1": "QN_GATE", "2": "GND_AFE"})
    # a green LED on each rail, after the fuse and the MOSFET: a flat, reversed or missing battery and a
    # blown fuse all leave it dark.  About 0.9 mA each; two, since one battery can fail alone
    s4.place("NMR:R_V", "R_LED_P", "10k", G(16), G(56), {"1": "+12V_AFE", "2": "LED_P_A"})
    s4.place("NMR:LED_V", "D_LED_P", "LED_Green_0805", G(16), G(61), {"2": "LED_P_A", "1": "GND_AFE"})
    s4.place("NMR:R_V", "R_LED_N", "10k", G(25), G(56), {"1": "-12V_AFE", "2": "LED_N_K"})
    s4.place("NMR:LED_V_KT", "D_LED_N", "LED_Green_0805", G(25), G(61), {"1": "LED_N_K", "2": "GND_AFE"})
    s4.labels("BAT_P12", "BAT_N12")
    # each LT3042 has its own input capacitor beside its IN pins (3042fa p.12: "requires a bypass
    # capacitor at the IN pin"; p.16: stable with >= 4.7 uF there).  10 uF 25 V X7R 0805, since a
    # 4.7 uF 0805 keeps under 2 uF at 12-14 V of bias (rev 4; rev 3 had one 4.7 uF, by U_LDO only)
    s4.place("NMR:C_V", "C_LDO_IN", "10uF_X7R", G(28), G(16), {"1": "+12V_AFE", "2": "GND_AFE"})
    s4.place(
        "NMR:LT3042", "U_LDO", "LT3042EDD_+10V_RX", G(52), G(16),
        {
            "1": "+12V_AFE", "2": "+12V_AFE", "3": "+12V_AFE", "4": "NC_LDO_PG", "5": "GND_AFE",
            "6": "+12V_AFE", "7": "LT3042_SET", "8": "GND_AFE", "9": "+10V_LT3042", "10": "+10V_LT3042", "11": "GND_AFE",
        },
    )
    s4.place("NMR:R_V", "R_SET", "100k_0.1%", G(70), G(18), {"1": "LT3042_SET", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_SET", "4.7uF_X7R", G(82), G(18), {"1": "LT3042_SET", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_LDO_OUT", "10uF_X7R", G(96), G(16), {"1": "+10V_LT3042", "2": "GND_AFE"})

    s4.place(
        "NMR:LT3042", "U_LDO_5V", "LT3042EDD_+5V_AFE", G(52), G(33),
        {
            "1": "+12V_AFE", "2": "+12V_AFE", "3": "+12V_AFE", "4": "NC_LDO5_PG", "5": "GND_AFE",
            "6": "+12V_AFE", "7": "LT3042_SET5", "8": "GND_AFE", "9": "+5V_AFE", "10": "+5V_AFE", "11": "GND_AFE",
        },
    )
    s4.place("NMR:C_V", "C_LDO5_IN", "10uF_X7R", G(82), G(44), {"1": "+12V_AFE", "2": "GND_AFE"})
    s4.place("NMR:R_V", "R_SET_5V", "49.9k_0.1%", G(70), G(35), {"1": "LT3042_SET5", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_SET_5V", "1.0uF_X7R", G(82), G(35), {"1": "LT3042_SET5", "2": "GND_AFE"})
    # the LT3042 needs >= 4.7 uF at its output; a 4.7 uF X7R 0805 keeps about 3 uF at 5 V of bias
    s4.place("NMR:C_V", "C_5V_OUT", "10uF_16V_X7R", G(96), G(33), {"1": "+5V_AFE", "2": "GND_AFE"})

    s4.place("NMR:C_V", "C_ISO_D1", "100nF_VCC1_Dec", G(44), G(58), {"1": "+3V3_AD3", "2": "GND_AD3"})
    s4.place(
        "NMR:ISO7740DW", "U_ISO", "ISO7740DW", G(62), G(54),
        {
            "1": "+3V3_AD3", "2": "GND_AD3", "3": "AD3_SPI_CS", "4": "AD3_SPI_SCLK",
            "5": "AD3_SPI_SDI", "6": "AD3_TR_GATE", "7": "+3V3_AD3", "8": "GND_AD3",
            "9": "GND_AFE", "10": "+5V_AFE", "11": "TR_GATE_ISO", "12": "SPI_SDI_ISO",
            "13": "SPI_SCLK_ISO", "14": "SPI_CS_ISO", "15": "GND_AFE", "16": "+5V_AFE",
        },
    )
    # (VCC2 decoupling drawn right of the header, clear of the four channel lines)
    s4.place("NMR:C_V", "C_ISO_D2", "100nF_VCC2_Dec", G(104), G(52), {"1": "+5V_AFE", "2": "GND_AFE"})
    s4.place(
        "NMR:Conn_8Pin", "J_PROBE_CTRL", "Header_To_Probe_IsoSPI", G(96), G(52),
        {
            "1": "+12V_AFE", "2": "-12V_AFE", "3": "+5V_AFE", "4": "GND_AFE",
            "5": "SPI_CS_ISO", "6": "SPI_SCLK_ISO", "7": "SPI_SDI_ISO", "8": "TR_GATE_ISO",
        },
    )

    # Sheet 5: Screw-Terminal Gradient Battery, Dual-EPC2152 Full-Bridge, Decoupling, & Murata 1410475C (A4)
    s5 = SubSheetBuilder(
        proj_name, "afe_gradient_hbridge_stage.kicad_sch",
        "4_Dual_EPC2152_HBridge_And_Murata_1410460C",
        "Sheet 5: Dual-EPC2152 Full-Bridge, Screw Terminals & 1410475C",
        5, root_uuid, det_uuid(f"{proj_name}_s5_sym"),
        comment1="5.08mm Screw Terminals J_BAT_GRAD (+12V) & J_GRAD_OUT",
        comment2="Dedicated VDD (+5V) & VIN (+12V) Decoupling on U_HBA & U_HBB",
        ports=["HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B", "SHUNT_P", "SW_B"],
    )
    s5.add_box(12.0, 14.0, 283.0, 170.0, "Dual-EPC2152 Full-Bridge, 5.08mm Screw Terminals, Murata 1410475C (100uH), & Vertical Decoupling")
    # Left: +12V_GRAD Battery Screw Terminal & Vertical Decoupling Capacitor Bank (C_GDEC1..C_VIN_B)
    # gradient battery: 7 A slow-blow fuse and a P-MOSFET; the channel conducts both ways once on, so
    # the current the bridge returns to the battery at the end of a pulse (third-quadrant discharge,
    # section 11.6) still flows, which a series diode would block
    s5.place("NMR:ScrewTerm_2Pin_R", "J_BAT_GRAD", "ScrewTerm_Bat_+12V_Grad", G(12), G(18), {"1": "BAT_GRAD", "2": "GND_AD3"})
    s5.place("NMR:Fuse", "F_GRAD", "7A_SlowBlow_Littelfuse_0454007.MR", G(12), G(62), {"1": "BAT_GRAD", "2": "BAT_GRAD_F"},
             fp_override="Fuse:Fuse_Littelfuse-NANO2-451_453")
    s5.place("NMR:AO4407A", "Q_REV_G", "AO4407A_RevPol", G(32), G(62),
             {"5": "BAT_GRAD_F", "6": "BAT_GRAD_F", "7": "BAT_GRAD_F", "8": "BAT_GRAD_F",
              "1": "+12V_GRAD", "2": "+12V_GRAD", "3": "+12V_GRAD", "4": "QG_GATE"})
    s5.place("NMR:R_V", "R_QG1", "470k", G(50), G(61), {"1": "+12V_GRAD", "2": "QG_GATE"})
    s5.place("NMR:R_V", "R_QG2", "470k", G(58), G(61), {"1": "QG_GATE", "2": "GND_AD3"})
    # the gradient supply's LED, as the two on sheet 4 (rev 4.2)
    s5.place("NMR:R_V", "R_LED_G", "10k", G(92), G(12), {"1": "+12V_GRAD", "2": "LED_G_A"})
    s5.place("NMR:LED_V", "D_LED_G", "LED_Green_0805", G(92), G(17), {"2": "LED_G_A", "1": "GND_AD3"})
    s5.place("NMR:C_V", "C_GDEC1", "10uF_25V_X7R_1210", G(12), G(34), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_GDEC2", "10uF_25V_X7R_1210", G(22), G(34), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_VIN_A", "100nF_VINA_Dec", G(12), G(52), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_VIN_B", "100nF_VINB_Dec", G(22), G(52), {"1": "+12V_GRAD", "2": "GND_AD3"})

    # Center: Symmetric Top (U_HBA) & Bottom (U_HBB) EPC2152 Half-Bridge Stages
    s5.place("NMR:C_V", "C_VDD_A", "1.0uF_VDDA_Dec", G(34), G(28), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place(
        "NMR:EPC2152", "U_HBA", "EPC2152_Left_Leg", G(48), G(22),
        {"1": "VBOOT_A", "2": "+12V_GRAD", "3": "HSIN_A", "4": "LSIN_A", "5": "+12V_GRAD", "9": "+12V_GRAD",
         "6": "SW_A", "7": "SW_A", "10": "SW_A", "11": "SW_A", "8": "GND_AD3", "12": "GND_AD3"},
    )
    s5.place("NMR:C", "C_BOOT_A", "4.7uF_X7R_0805", G(64), G(18), {"1": "VBOOT_A", "2": "SW_A"})

    s5.place("NMR:C_V", "C_VDD_B", "1.0uF_VDDB_Dec", G(34), G(54), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place(
        "NMR:EPC2152", "U_HBB", "EPC2152_Right_Leg", G(48), G(48),
        {"1": "VBOOT_B", "2": "+12V_GRAD", "3": "HSIN_B", "4": "LSIN_B", "5": "+12V_GRAD", "9": "+12V_GRAD",
         "6": "SW_B", "7": "SW_B", "10": "SW_B", "11": "SW_B", "8": "GND_AD3", "12": "GND_AD3"},
    )
    s5.place("NMR:C", "C_BOOT_B", "4.7uF_X7R_0805", G(64), G(44), {"1": "VBOOT_B", "2": "SW_B"})

    # Right: Full-Bridge Load Loop (Top Forward: SW_A -> L_EXT -> FB_G1 -> J_GRAD_OUT.1 | Bottom Return: J_GRAD_OUT.2 -> FB_G2 -> R_SENSE -> SW_B)
    s5.place("NMR:L_Ballast", "L_EXT", "Murata_1410460C_100uH_6.0A", G(72), G(28), {"1": "SW_A", "2": "L_EXT_OUT"})
    s5.place("NMR:FerriteBead", "FB_G1", "74279226101_100R_6A", G(86), G(28), {"1": "L_EXT_OUT", "2": "GRAD_OUT_P"})
    s5.place("NMR:ScrewTerm_2Pin", "J_GRAD_OUT", "ScrewTerm_To_Probe_Grad", G(102), G(38), {"1": "GRAD_OUT_P", "2": "GRAD_OUT_N"})
    s5.place("NMR:FerriteBead_RL", "FB_G2", "74279226101_100R_6A", G(86), G(54), {"1": "GRAD_OUT_N", "2": "SHUNT_P"})
    s5.place("NMR:R_Shunt_RL", "R_SENSE", "50mOhm_1W_2512", G(70), G(54), {"1": "SHUNT_P", "2": "SW_B"})

    # Sheet 6: Direct AD3 2x15 Plug-In Connector, Coaxial Analog Ports, Bang-Bang Controller, Decoupling, & M3 Holes (A4)
    s6 = SubSheetBuilder(
        proj_name, "afe_gradient_bangbang_ctrl.kicad_sch",
        "5_BangBang_Current_Controller_And_AD3_IO",
        "Sheet 6: Bang-Bang Controller, Direct AD3 2x15 Plug & M3 Holes",
        6, root_uuid, det_uuid(f"{proj_name}_s6_sym"),
        comment1="Direct AD3 2x15 Socket J_AD3_PLUG (Digital) + Coaxial SMA Analog",
        comment2="AD8410A + TLV3501 + 74LVC08 / 2G04 / 2G32 + MCP1700-3V3 + 4x M3 Standoffs",
        ports=["HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B", "SHUNT_P", "SW_B", "AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE"],
    )
    s6.add_box(12.0, 14.0, 283.0, 170.0, "Closed-Loop Bang-Bang Controller (AD8410A -> TLV3501 -> 74LVC08 / 2G04 / 2G32), Direct AD3 2x15 Plug, & Coax Analog")
    # Upper Signal Chain (Left-to-Right): U_CS (INA240) & J_W2_IN -> R_HYST_IN -> U_CMP (TLV3501 with Top Hysteresis R_HYST_FB)
    # AD8410A (20 V/V, 1.0 V/A on the 50 mOhm shunt): 2.2 MHz and 10 V/us against the INA240's
    # 400 kHz and 2 V/us, so the loop's sensing delay no longer sets the ripple (simulate_gradient_logic_fix.py);
    # its inputs see 0 V during a pulse (LS_B on) and ~VIN + 2.5 V while the current discharges into
    # the battery, inside its -2 V .. +70 V range; same pinout as the INA240
    s6.place(
        "NMR:AD8410A", "U_CS", "AD8410AWBRZ_1.0V_A", G(16), G(19),
        {"1": "SW_B", "2": "GND_AD3", "3": "GND_AD3", "4": "NC_CS4", "5": "VSENSE_OUT", "6": "+5V_AD3", "7": "GND_AD3", "8": "SHUNT_P"},
    )
    s6.place("NMR:Conn_SMA", "J_CH2_MON", "SMA_AD3_CH2_Coax", G(30), G(29), {"1": "VSENSE_OUT", "2": "GND_AD3"})
    s6.place("NMR:Conn_SMA_R", "J_W2_IN", "SMA_AD3_W2_Coax", G(32), G(21), {"1": "W2_VREF", "2": "GND_AD3"})
    # comparator +IN: W2 through 1k, a 9.09k leg to ground and 249k of hysteresis from the output.
    # The divider caps the set-point at 0.90 A/V x 5 V = 4.49 A, below the sense output's 4.98 V
    # ceiling (above it the loop cannot see the current and HS_A would stay on) and the 6 A parts;
    # the band is 18 mV = 18 mA
    s6.place("NMR:R", "R_HYST_IN", "1.0k", G(41), G(18), {"1": "W2_VREF", "2": "CMP_INP"})
    # (hysteresis resistor hanging from +IN beside the divider; its far end joins CMP_OUT by label)
    s6.place("NMR:R_V", "R_HYST_FB", "249k_Hyst18mA", G(52), G(21), {"1": "CMP_INP", "2": "CMP_OUT"})
    s6.place("NMR:R_V", "R_REF_DIV", "9.09k_Imax4.5A", G(45), G(21), {"1": "CMP_INP", "2": "GND_AD3"})
    s6.place(
        "NMR:TLV3501", "U_CMP", "TLV3501AID_BangBang", G(62), G(19),
        {"1": "NC_C1", "3": "CMP_INP", "2": "VSENSE_OUT", "4": "GND_AD3", "5": "NC_C5", "6": "CMP_OUT", "7": "+5V_AD3", "8": "GND_AD3"},
    )
    s6.place(
        "NMR:MCP1700_3V3", "U_REG_3V3", "MCP1700-3302E_3V3", G(94), G(16),
        {"3": "+5V_AD3", "1": "GND_AD3", "2": "+3V3_AD3"},
    )
    s6.place("NMR:C_V", "C_3V3_OUT", "1.0uF_3V3_Dec", G(104), G(20), {"1": "+3V3_AD3", "2": "GND_AD3"})

    # Lower Digital Chain (Left-to-Right): J_AD3_PLUG -> U_LOGIC (74LVC08AD) + Vertical Decoupling Bank + M3 Standoffs
    s6.place(
        "NMR:Conn_AD3_2x15", "J_AD3_PLUG", "AD3_2x15_Direct_Plug", G(20), G(50),
        {
            "19": "GND_AD3", "20": "GND_AD3", "23": "+5V_AD3", "24": "-5V_AD3", "25": "GND_AD3", "26": "GND_AD3",
            "15": "AD3_SPI_CS", "16": "AD3_GRAD_EN", "13": "AD3_SPI_SCLK", "14": "AD3_IDLE_CLAMP",
            "11": "AD3_SPI_SDI", "12": "AD3_TR_GATE",
        },
    )
    # Bridge logic (E = GRAD_EN, C = IDLE_CLAMP, K = CMP_OUT):
    #   HSIN_A = E.K   LSIN_A = E./K + /E.C   LSIN_B = E + C   HSIN_B = 0
    # GRAD_EN high: A follows the comparator (drive / synchronous freewheel, which also recharges
    # the bootstrap) and B's low side holds SW_B at 0 V.  GRAD_EN low and IDLE_CLAMP low: all four
    # FETs off, the current discharges into the battery (~350 us).  IDLE_CLAMP high with GRAD_EN low:
    # both low sides on (the idle clamp; it also precharges C_BOOT_A before a pulse).  No input state
    # commands both FETs of one half-bridge on.  The pull-downs make the unpowered or undriven AD3
    # state "all off".  (Rev 3 until 2026-10-19 had LSIN_A = LSIN_B = E.C, which cannot make a pulse.)
    # The three gates run on +3V3_AD3 (rev 4): the AD3's DIO are 3.3 V LVCMOS, and at VCC = 5 V the
    # LVC2G parts need VIH >= 0.7 VCC = 3.5 V (SCES195N / SCES201N 6.3) while the 74LVC08A is
    # specified only to 3.6 V (Nexperia rev 11, table 5).  At 3.3 V, VIH is 2.0 V on all three, their
    # inputs still take the comparator's 5 V (rated to 5.5 V at any VCC), and their ~3.2 V high
    # clears the EPC2152's 2.4 V VIH (it is specified for 3.3 V or 5 V logic).
    s6.place(
        "NMR:74LVC08AD", "U_LOGIC", "74LVC08AD_GateCtrl", G(58), G(40),
        {
            "1": "AD3_GRAD_EN", "2": "CMP_OUT", "3": "HSIN_A",
            "4": "AD3_GRAD_EN", "5": "CMP_OUT_N", "6": "LSA_PWM",
            "7": "GND_AD3", "8": "LSA_CLAMP", "9": "AD3_GRAD_EN_N", "10": "AD3_IDLE_CLAMP",
            "11": "HSIN_B", "12": "GND_AD3", "13": "GND_AD3", "14": "+3V3_AD3",
        },
    )
    s6.place(
        "NMR:74LVC2G04", "U_INV", "74LVC2G04_Inv", G(38), G(40),
        {"1": "CMP_OUT", "6": "CMP_OUT_N", "3": "AD3_GRAD_EN", "4": "AD3_GRAD_EN_N", "2": "GND_AD3", "5": "+3V3_AD3"},
    )
    s6.place(
        "NMR:74LVC2G32", "U_OR", "74LVC2G32_Or", G(80), G(42),
        {"1": "LSA_PWM", "2": "LSA_CLAMP", "7": "LSIN_A", "5": "AD3_GRAD_EN", "6": "AD3_IDLE_CLAMP", "3": "LSIN_B",
         "4": "GND_AD3", "8": "+3V3_AD3"},
    )
    s6.place("NMR:C_V", "C_INV_DEC", "100nF_INV_Dec", G(47), G(57), {"1": "+3V3_AD3", "2": "GND_AD3"})
    s6.place("NMR:C_V", "C_OR_DEC", "100nF_OR_Dec", G(61), G(57), {"1": "+3V3_AD3", "2": "GND_AD3"})
    s6.place("NMR:R_V", "R_PD_GEN", "10k_PullDown", G(34), G(57), {"1": "AD3_GRAD_EN", "2": "GND_AD3"})
    s6.place("NMR:R_V", "R_PD_CLAMP", "10k_PullDown", G(40), G(57), {"1": "AD3_IDLE_CLAMP", "2": "GND_AD3"})
    s6.place("NMR:C_V", "C_CS_DEC", "100nF_CS_Dec", G(68), G(57), {"1": "+5V_AD3", "2": "GND_AD3"})
    s6.place("NMR:C_V", "C_CMP_DEC", "100nF_CMP_Dec", G(75), G(57), {"1": "+5V_AD3", "2": "GND_AD3"})
    s6.place("NMR:C_V", "C_LOG_DEC", "100nF_LOG_Dec", G(54), G(57), {"1": "+3V3_AD3", "2": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H1", "M3_Standoff_TL", G(104), G(44), {"1": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H2", "M3_Standoff_TR", G(104), G(48), {"1": "GND_AFE"})   # in the AFE domain
    s6.place("NMR:MountingHole_M3", "H3", "M3_Standoff_BL", G(104), G(52), {"1": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H4", "M3_Standoff_BR", G(104), G(56), {"1": "GND_AD3"})
    # the enable, the idle clamp and the comparator output each reach four to six pins across the
    # sheet: drawn as labels at their pins
    s6.labels("AD3_GRAD_EN", "AD3_IDLE_CLAMP", "CMP_OUT")

    # Sheet 7: the AD3's analog interface, matched 50 ohm both ways (RF doc section 12.7 item 12).
    # Both coax runs between the AFE and the BNC adapter are terminated at the receiving end, so
    # their length (their capacitance) no longer enters either response.
    s7 = SubSheetBuilder(
        proj_name, "afe_ad3_analog_interface.kicad_sch",
        "6_AD3_Analog_Interface_Matched_50R",
        "Sheet 7: AD3 Analog Interface, Matched 50 Ohm (W1 In, CH1 Out)",
        7, root_uuid, det_uuid(f"{proj_name}_s7_sym"),
        comment1="W1 -> 49.9R -> THS3092 x2.5 (+-5 V) -> T_TX_ISO; T_RX_ISO -> AD8045 x2 -> 49.9R -> CH1",
        comment2="BNC adapter W1 jumper at 50R; 50R feed-through at the AD3's CH1 BNC",
        ports=["TX_PRI", "CH1_RF_OUT"],
    )
    s7.add_box(12.0, 14.0, 283.0, 170.0, "AD3 Analog Interface (GND_AD3): Terminated W1 Input + x2.5 Drive Stage, Back-Terminated CH1 Line Driver")
    # W1 in: the BNC adapter's W1 output set to 50 ohm (its jumper) into R_W1_TERM, so the cable is
    # matched at both ends; W1 then gives at most ~1.26 V pk here at f0 (19 mA at full drive, inside
    # its 30 mA), and U_TX_DRV (one THS3092 half on the AD3's +-5 V, TI's 909 ohm feedback at G = 2,
    # SLOS428 p. 6) brings it to the 2.40 V pk the gain-8.50 stages need, with 2.4 dB to spare.
    # Rg = 909 ohm instead gives G = 2.0 if the bench measurement of the receive leak (section 12.7
    # item 10) wants the lower noise gain.  The other half is a grounded follower.
    s7.place("NMR:Conn_SMA_R", "J_W1_IN", "SMA_AD3_W1_Coax", G(10), G(24), {"1": "W1_RF_P", "2": "GND_AD3"})
    s7.place("NMR:R_V", "R_W1_TERM", "49.9R_1%", G(18), G(28), {"1": "W1_RF_P", "2": "GND_AD3"})
    s7.place("NMR:R", "R_TXD_G", "604R_1%", G(26), G(14), {"1": "GND_AD3", "2": "TXD_INN"})
    s7.place("NMR:R_RL", "R_TXD_F", "909R_1%", G(42), G(14), {"1": "TXD_OUT", "2": "TXD_INN"})
    s7.place(
        "NMR:THS3092", "U_TX_DRV", "THS3092DDA_+-5V", G(36), G(26),
        {
            "1": "TXD_OUT", "2": "TXD_INN", "3": "W1_RF_P", "4": "-5V_AD3",
            "5": "GND_AD3", "6": "TXD_U_INN", "7": "TXD_U_OUT", "8": "+5V_AD3", "9": "GND_AD3",
        },
    )
    s7.place("NMR:R_RL", "R_TXD_U", "909R_1%", G(42), G(38), {"1": "TXD_U_OUT", "2": "TXD_U_INN"})
    s7.place("NMR:R", "R_TXD_S", "4.99R_1%", G(50), G(22), {"1": "TXD_OUT", "2": "TX_PRI"})
    # CH1 out: T_RX_ISO's secondary keeps its 402 ohm load (R_CH1_TERM, sheet 3) and drives U_CH1_DRV,
    # an AD8045 on +5V_AD3 biased at mid-rail like the receiver's stages, gain 2 (DC gain 1), into a
    # 49.9 ohm back-termination and the cable to a 50 ohm feed-through at the AD3: the AD3 sees the
    # secondary's voltage for any cable length (simulate_rx_a2.py: 62.09-62.10 dB from 0 to 2 m).
    s7.place("NMR:C", "C_CHD_IN", "10nF_C0G", G(64), G(30), {"1": "CH1_RF_OUT", "2": "CHD_INP"})
    s7.place("NMR:R_V", "R_CHD_B", "10k", G(70), G(38), {"1": "CHD_INP", "2": "CHD_VREF"})
    s7.place("NMR:R", "R_CHD_G", "499R_1%", G(70), G(18), {"1": "CHD_GND", "2": "CHD_INN"})
    s7.place("NMR:C_V", "C_CHD_G", "10nF_C0G", G(62), G(20), {"1": "CHD_GND", "2": "GND_AD3"})
    s7.place("NMR:R", "R_CHD_F", "499R_1%", G(84), G(22), {"1": "CHD_INN", "2": "CHD_OUT"})
    s7.place(
        "NMR:AD8045", "U_CH1_DRV", "AD8045ARDZ_CH1_Driver", G(84), G(32),
        {"1": "NC_D1", "2": "CHD_INN", "3": "CHD_INP", "4": "GND_AD3", "5": "NC_D2", "6": "CHD_OUT", "7": "+5V_AD3", "8": "NC_D3", "9": "GND_AD3"},
    )
    s7.place("NMR:C", "C_CHD_OUT", "10nF_C0G", G(96), G(30), {"1": "CHD_OUT", "2": "CHD_OUT_AC"})
    s7.place("NMR:R", "R_CH1_BT", "49.9R_1%", G(102), G(30), {"1": "CHD_OUT_AC", "2": "CH1_SMA"})
    s7.place("NMR:Conn_SMA", "J_CH1_OUT", "SMA_AD3_CH1_Coax", G(108), G(36), {"1": "CH1_SMA", "2": "GND_AD3"})
    s7.place("NMR:R_V", "R_CHD_V1", "10k", G(76), G(50), {"1": "+5V_AD3", "2": "CHD_VREF"})
    s7.place("NMR:R_V", "R_CHD_V2", "10k", G(82), G(50), {"1": "CHD_VREF", "2": "GND_AD3"})
    s7.place("NMR:C_V", "C_CHD_V", "100nF", G(88), G(50), {"1": "CHD_VREF", "2": "GND_AD3"})
    # decoupling, one pair per rail per amplifier
    s7.place("NMR:C_V", "C_TXD_DP", "100nF_TXD_V+", G(14), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s7.place("NMR:C_V", "C_TXD_BP", "4.7uF_TXD_V+", G(22), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s7.place("NMR:C_V", "C_TXD_DN", "100nF_TXD_V-", G(30), G(52), {"1": "-5V_AD3", "2": "GND_AD3"})
    s7.place("NMR:C_V", "C_TXD_BN", "4.7uF_TXD_V-", G(38), G(52), {"1": "-5V_AD3", "2": "GND_AD3"})
    s7.place("NMR:C_V", "C_CHD_DEC", "100nF_CHD_Dec", G(56), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s7.place("NMR:C_V", "C_CHD_BLK", "1.0uF_CHD_Bulk", G(64), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})

    subsheets = [s2, s3, s4, s5, s6, s7]
    prune_single_ports(subsheets)
    for sub in subsheets:
        (proj_dir / sub.filename).write_text(sub.render(), encoding="utf-8")

    root_text = build_root_sheet_text(
        proj_name, root_uuid,
        "NMR AFE Board — Multi-Sheet Hierarchy Overview",
        "Double-Sided 4L PCB: Direct AD3 2x15 Plug + Coax Analog + Screw Terms",
        "100% Decoupled ICs, 4x M3 Standoff Holes, & Complete 4-Layer Routing",
        subsheets,
        [
            (17.78, 22.86, 91.44, 22.86),
            (17.78, 55.88, 91.44, 22.86),
            (17.78, 88.90, 91.44, 33.02),
            (162.56, 22.86, 91.44, 40.64),
            (162.56, 76.20, 91.44, 60.96),
            (17.78, 129.54, 91.44, 22.86),
        ],
        notes=[
            (17.78, 14.0, "Left Column: Domain A — Isolated RF Transceiver (GND_AFE) | Right Column: Domain B — Bang-Bang Gradient Driver & Direct AD3 Plug (GND_AD3)"),
        ],
        left_port_sheets={4},
    )
    sch_path = proj_dir / f"{proj_name}.kicad_sch"
    sch_path.write_text(root_text, encoding="utf-8")

    all_insts = [inst for sub in subsheets for inst in sub.instances]
    net_pins = netlist.parse(netlist.export(sch_path, proj_dir / f"{proj_name}.net"))
    bad_nets = netlist.verify_intent(all_insts, net_pins)
    if bad_nets:
        raise SystemExit(f"{proj_name}: the schematic does not connect what the generator placed:\n  "
                         + "\n  ".join(bad_nets))
    short_map = netlist.apply(all_insts, net_pins)
    if SCH_ONLY:
        return {"name": proj_name, "sch": sch_path, "pcb": None, "dir": proj_dir}
    pcb_path = afe_board.build(proj_dir / f"{proj_name}.kicad_pcb", proj_name, all_insts, short_map)
    return {"name": proj_name, "sch": sch_path, "pcb": pcb_path, "dir": proj_dir, "sheets": 7}


def write_custom_symbol_library() -> None:
    lines = [
        "(kicad_symbol_lib",
        "\t(version 20250114)",
        '\t(generator "kicad_symbol_editor")',
        '\t(generator_version "10.0")',
    ]
    for sid, sdef in MASTER_SYMBOLS.items():
        short_name = sid.split(":")[1]
        bw, bh = sdef["box_w"], sdef["box_h"]
        lines.append(f'\t(symbol "{short_name}"')
        if sdef.get("is_power", False):
            lines.append("\t\t(power global)")
        if sdef.get("hide_pins", False):
            lines.append("\t\t(pin_numbers (hide yes))")
            lines.append("\t\t(pin_names (offset 0) (hide yes))")
        else:
            lines.append("\t\t(pin_names (offset 1.016))")
        lines.extend([
            "\t\t(exclude_from_sim yes)",
            "\t\t(in_bom yes)",
            "\t\t(on_board yes)",
        ])
        if sdef.get("is_power", False):
            vy = sdef["val_y"]
            lines.extend([
                f'\t\t(property "Reference" "{sdef["ref_prefix"]}" (at 0 {vy:.3f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                f'\t\t(property "Value" "{sdef["default_val"]}" (at 0 {vy:.3f} 0) (effects (font (size 0.85 0.85) bold)))',
                '\t\t(property "Footprint" "" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                '\t\t(property "Datasheet" "" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                f'\t\t(property "Description" "{sdef["descr"]}" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
            ])
        else:
            lines.extend([
                f'\t\t(property "Reference" "{sdef["ref_prefix"]}" (at 0 {bh/2 + 2.0:.3f} 0) (effects (font (size 1.25 1.25) bold)))',
                f'\t\t(property "Value" "{sdef["default_val"]}" (at 0 {-bh/2 - 2.0:.3f} 0) (effects (font (size 1.05 1.05))))',
                f'\t\t(property "Footprint" "{sdef["default_fp"]}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
                '\t\t(property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
                f'\t\t(property "Description" "{sdef["descr"]}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
            ])
        lines.append(f'\t\t(symbol "{short_name}_0_1"')
        if sdef.get("gfx"):
            for gline in sdef["gfx"]:
                lines.append(gline[1:] if gline.startswith("\t") else gline)
        else:
            lines.append(
                f'\t\t\t(rectangle (start {-bw/2:.3f} {bh/2:.3f}) (end {bw/2:.3f} {-bh/2:.3f}) (stroke (width 0.254) (type default)) (fill (type background)))'
            )
        lines.extend([
            "\t\t)",
            f'\t\t(symbol "{short_name}_1_1"',
        ])
        plen = sdef.get("pin_len", 2.54)
        for pnum, pname, px, py, pang, ptype in sdef["pins"]:
            lines.extend([
                f'\t\t\t(pin {ptype} line (at {px:.3f} {py:.3f} {pang}) (length {plen:.2f})',
                f'\t\t\t\t(name "{pname}" (effects (font (size 1.0 1.0))))',
                f'\t\t\t\t(number "{pnum}" (effects (font (size 0.9 0.9))))',
                "\t\t\t)",
            ])
        lines.extend(["\t\t)", "\t)"])
    lines.append(")")
    (LIB_DIR / "NMR_Custom.kicad_sym").write_text("\n".join(lines) + "\n", encoding="utf-8")


def check(p: dict) -> dict:
    """ERC, DRC with schematic parity, and the plots, for one project.  Returns the counts."""
    name, sch, pcb, pdir = p["name"], p["sch"], p["pcb"], p["dir"]

    def run(cmd: list[str]) -> None:
        if subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            print(f"   [note] {cmd[2]} {cmd[3]} failed for {name} (file open in a viewer?)")

    with stage(f"plots: {name}"):
        run([str(KICAD_CLI), "sch", "export", "pdf", "-o", str(pdir / f"{name}_schematic.pdf"), str(sch)])
        run([str(KICAD_CLI), "sch", "export", "svg", "-o", str(pdir), str(sch)])
        layers = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Fab,Edge.Cuts"
        run([str(KICAD_CLI), "pcb", "export", "svg", "-l", layers, "--page-size-mode", "2", "--mode-single", "-o", str(pdir / f"{name}_pcb.svg"), str(pcb)])
        run([str(KICAD_CLI), "pcb", "export", "pdf", "-l", layers, "--mode-single", "-o", str(pdir / f"{name}_pcb.pdf"), str(pcb)])
    erc_out = pdir / f"{name}_erc.json"
    with stage(f"erc: {name}"):
        subprocess.run([str(KICAD_CLI), "sch", "erc", "--format", "json", "--severity-all", "-o", str(erc_out), str(sch)],
                       check=False, stdout=subprocess.DEVNULL)
    erc = json.loads(erc_out.read_text(encoding="utf-8"))
    erc_v = [v for s in erc.get("sheets", []) for v in s.get("violations", [])]
    drc_out = pdir / f"{name}_drc.json"
    with stage(f"drc: {name}"):
        subprocess.run([str(KICAD_CLI), "pcb", "drc", "--format", "json", "--schematic-parity", "--severity-all",
                        "--refill-zones", "--save-board",
                        "-o", str(drc_out), str(pcb)], check=False, stdout=subprocess.DEVNULL)
    drc = json.loads(drc_out.read_text(encoding="utf-8"))
    res = {
        "erc_errors": sum(v["severity"] == "error" for v in erc_v),
        "erc_warnings": sum(v["severity"] == "warning" for v in erc_v),
        "drc_errors": sum(v["severity"] == "error" for v in drc.get("violations", [])),
        "drc_warnings": sum(v["severity"] == "warning" for v in drc.get("violations", [])),
        "unconnected": len(drc.get("unconnected_items", [])),
        "parity": len(drc.get("schematic_parity", [])),
        "ignored_drc_checks": len(drc.get("ignored_checks", [])),
        "ignored_erc_checks": len(erc.get("ignored_checks", [])),
    }
    # what ERC does not look at: every sheet inside its frame, no symbol, field or label over
    # another (tools/check_schematic_layout.py, which also runs on its own)
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "check_schematic_layout", pathlib.Path(__file__).resolve().parent / "tools" / "check_schematic_layout.py")
    lay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lay)
    lay_problems = []
    for sheet in sorted(pdir.glob("*.kicad_sch")):
        if sheet != sch:
            lay_problems += [f"{sheet.name}: {m}" for m in lay.check_sheet(sheet)[0]]
    res["sch_layout"] = len(lay_problems)
    for m in lay_problems[:10]:
        print(f"   [layout] {m}")
    print(f"   [{name}] ERC {res['erc_errors']} err / {res['erc_warnings']} warn | DRC {res['drc_errors']} err / "
          f"{res['drc_warnings']} warn | unconnected {res['unconnected']} | parity {res['parity']} | "
          f"ignored checks DRC {res['ignored_drc_checks']} ERC {res['ignored_erc_checks']} | "
          f"schematic layout {res['sch_layout']}")
    return res


# NMR_SCH_ONLY=1: write the schematics and check their connectivity against the pin map, no board
# (a schematic layout iteration; never a gate record)
SCH_ONLY = os.environ.get("NMR_SCH_ONLY") == "1"


def main() -> None:
    which = set(sys.argv[1:]) or {"main", "aux", "afe"}
    print("1. Footprints and 3D models for the parts KiCad does not carry ...")
    write_custom_footprints()
    print("2. Symbol library ...")
    write_custom_symbol_library()
    builders = [("main", build_project_1_probe_main), ("aux", build_project_2_probe_aux_top), ("afe", build_project_3_afe_board)]
    for key, fn in builders:
        if key not in which:
            continue
        print(f"3. Building {key} ...")
        with stage(f"build: {key}"):
            p = fn()
        if SCH_ONLY:
            continue
        write_project_tables_and_pro(p["dir"], p["name"])
        res = check(p)
        # only a build of every board is a gate record: a partial build cannot vouch for the rest
        if which == {"main", "aux", "afe"}:
            gate.record(p["name"], res)
        # the assembly files (BOM, CPL) for the board as checked: kicad/<project>/assembly/
        with stage(f"assembly: {p['name']}"):
            rec = fab.export_assembly(p["dir"], p["name"], {k: res.get(k) for k in gate.CHECK_KEYS})
        c = rec["counts"]
        print(f"   [{p['name']}] assembly: {c['smt_total']} SMT ({c['smt_top']} top / {c['smt_bottom']} bottom), "
              f"{c['bom_groups']} BOM rows, {c['hand_solder']} hand-solder, {len(rec['open_items'])} open items")
        for m in rec["problems"]:
            print(f"   [assembly] PROBLEM {m}")
        # the bare-board files (Gerber X2, Excellon, ZIP) in the CPL's frame: kicad/<project>/fabrication/
        with stage(f"fabrication: {p['name']}"):
            man = fabrication.export_fabrication(p["dir"], p["name"], {k: res.get(k) for k in gate.CHECK_KEYS})
        print(f"   [{p['name']}] fabrication: {fabrication.summary(man)}")
        for m in man["problems"]:
            print(f"   [fabrication] PROBLEM {m}")
    print("   [time] totals: " + summary())
    ok = sorted(probe_boards.Router.OK_EXPANDED)
    if ok:
        print(f"   [router] {len(ok)} successful searches: median {ok[len(ok) // 2]}, 99th pct {ok[int(len(ok) * 0.99)]}, max {ok[-1]} expansions")


if __name__ == "__main__":
    main()
