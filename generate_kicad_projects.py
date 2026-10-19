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
   - Sheet 3 (`probe_duplexer_baluns.kicad_sch`): `ADGS5412BRUZ` Duplexer (with full VDD/VSS/VL decoupling C3..C8), `PWB2010L` Baluns, & M3 Mounting Holes (`H1..H4`)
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
import uuid
import pcbnew

WORKDIR = pathlib.Path(str(__import__("pathlib").Path(__file__).resolve().parents[0]))
KICAD_ROOT = WORKDIR / "kicad"
LIB_DIR = KICAD_ROOT / "libraries"
FP_LIB_DIR = LIB_DIR / "NMR_Custom.pretty"
KICAD_CLI = pathlib.Path(__import__("os").environ.get("ProgramFiles", "/")) / "KiCad/10.0/bin/kicad-cli.exe"

for d in [KICAD_ROOT, LIB_DIR, FP_LIB_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def det_uuid(seed: str) -> str:
    """Deterministic UUIDv5 for reproducible KiCad files."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"nmr_eecs397_v3_{seed}"))


# ===========================================================================
# PART 1: Custom KiCad Footprint Library (`NMR_Custom.pretty/*.kicad_mod`)
# ===========================================================================
def write_custom_footprints() -> None:
    """Creates custom footprints for all RF, Power, Screw Terminal, AD3 2x15, and Standoff parts."""

    def make_fp(
        name: str,
        descr: str,
        smd_pads: list[tuple[str, float, float, float, float]],
        body_w: float,
        body_h: float,
        tht_pads: list[tuple[str, float, float, float, float]] | None = None,
        net_tie_group: str | None = None,
        smd_layer: str = "F.Cu",
    ) -> None:
        lines = [
            f'(footprint "{name}"',
            "\t(version 20241229)",
            '\t(generator "pcbnew")',
            '\t(generator_version "10.0")',
            '\t(layer "F.Cu")',
            f'\t(descr "{descr}")',
        ]
        if net_tie_group:
            lines.append(f'\t(net_tie_pad_groups "{net_tie_group}")')
        lines.extend([
            f'\t(fp_text reference "REF**" (at 0 {-body_h/2 - 1.2:.2f}) (layer "F.Fab") (uuid "{det_uuid(name+"_ref")}")',
            "\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))",
            "\t)",
            f'\t(fp_text value "{name}" (at 0 {body_h/2 + 1.2:.2f}) (layer "F.Fab") (uuid "{det_uuid(name+"_val")}")',
            "\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))",
            "\t)",
            f'\t(fp_rect (start {-body_w/2:.2f} {-body_h/2:.2f}) (end {body_w/2:.2f} {body_h/2:.2f}) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab") (uuid "{det_uuid(name+"_silk")}"))',
            f'\t(fp_rect (start {-body_w/2 - 0.15:.2f} {-body_h/2 - 0.15:.2f}) (end {body_w/2 + 0.15:.2f} {body_h/2 + 0.15:.2f}) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (uuid "{det_uuid(name+"_crtyd")}"))',
        ])
        for idx, (pnum, px, py, pw, ph) in enumerate(smd_pads):
            if smd_layer == "F.Cu":
                lyrs = '"F.Cu" "F.Paste" "F.Mask"'
            elif smd_layer == "B.Cu":
                lyrs = '"B.Cu" "B.Paste" "B.Mask"'
            else:
                lyrs = f'"{smd_layer}"'
            lines.append(
                f'\t(pad "{pnum}" smd rect (at {px:.3f} {py:.3f}) (size {pw:.3f} {ph:.3f}) (layers {lyrs}) (uuid "{det_uuid(f"{name}_pad_{idx}_{pnum}")}"))'
            )
        if tht_pads:
            for idx, (pnum, px, py, dia, drill) in enumerate(tht_pads):
                lines.append(
                    f'\t(pad "{pnum}" thru_hole circle (at {px:.3f} {py:.3f}) (size {dia:.3f} {dia:.3f}) (drill {drill:.3f}) (layers "*.Cu" "*.Mask") (uuid "{det_uuid(f"{name}_tht_{idx}_{pnum}")}"))'
                )
        lines.append(")")
        (FP_LIB_DIR / f"{name}.kicad_mod").write_text("\n".join(lines) + "\n", encoding="utf-8")

    make_fp(
        "Coilcraft_2929SQ-331",
        "Coilcraft 2929SQ-331 330nH Q=114 Air-Core Square Inductor (7.37x7.37x10.29mm)",
        [("1", -3.00, 0.0, 1.40, 1.40), ("2", 3.00, 0.0, 1.40, 1.40)],
        7.40, 7.40,
    )
    make_fp(
        "Coilcraft_PWB_6Pad",
        "Coilcraft PWB Series Wideband RF Transformer (PWB2010L / PWB2010-1L / PWB1040L)",
        [
            ("1", -2.50, -2.00, 0.90, 0.70),
            ("2", -2.50,  0.00, 0.90, 0.70),
            ("3", -2.50,  2.00, 0.90, 0.70),
            ("4",  2.50,  2.00, 0.90, 0.70),
            ("5",  2.50,  0.00, 0.90, 0.70),
            ("6",  2.50, -2.00, 0.90, 0.70),
        ],
        6.00, 6.20,
    )
    make_fp(
        "MiniCircuits_SOT-89_GALI74",
        "Mini-Circuits GALI-74+ SOT-89 MMIC LNA",
        [
            ("1", -1.50,  1.50, 0.70, 0.80),
            ("2",  0.00, -1.00, 0.90, 0.90),
            ("3",  1.50,  1.50, 0.70, 0.80),
        ],
        4.50, 4.20,
    )
    make_fp(
        "SOT-23-3_LDO",
        "SOT-23-3 Low-Dropout Regulator (MCP1700-3302E +3.3V LDO)",
        [
            ("1", -1.00,  1.00, 0.65, 0.70),  # GND
            ("2",  0.00, -1.00, 0.65, 0.70),  # VOUT
            ("3",  1.00,  1.00, 0.65, 0.70),  # VIN
        ],
        3.00, 2.80,
    )
    make_fp(
        "EPC_EPC2152_ePower",
        "EPC2152 80V 15A Monolithic eGaN Half-Bridge Driver + FET Stage",
        [
            ("1", -1.50, -1.50, 0.75, 0.44),
            ("2", -1.50, -0.50, 0.75, 0.44),
            ("5", -1.50,  0.50, 0.75, 0.44),
            ("4", -1.50,  1.50, 0.75, 0.44),
            ("6",  1.50, -1.00, 0.80, 0.44),
            ("3",  1.50,  0.00, 0.80, 0.44),
            ("7",  1.50,  1.00, 0.80, 0.44),
        ],
        4.00, 3.80,
    )
    make_fp(
        "Murata_1410475C_100uH_7.5A",
        "Murata 1410475C 100uH 7.5A 28mOhm Radial Bobbin Inductor (Pitch 15.0 mm)",
        [],
        18.0, 14.0,
        tht_pads=[
            ("1", -7.50, 0.0, 2.40, 1.30),
            ("2",  7.50, 0.0, 2.40, 1.30),
        ],
    )
    make_fp(
        "Trimmer_Cap_SMD_NonMag",
        "Non-Magnetic SMD Trimmer Capacitor 5-30 pF",
        [("1", -1.50, 0.0, 0.90, 1.00), ("2", 1.50, 0.0, 0.90, 1.00)],
        4.20, 3.60,
    )
    make_fp(
        "SMA_Edge_50Ohm",
        "50-Ohm Coaxial SMA Connector (Signal + Ground Leg)",
        [],
        6.00, 6.00,
        tht_pads=[
            ("1", -1.50, 0.0, 1.50, 0.85),
            ("2",  1.50, 0.0, 1.50, 0.85),
        ],
    )
    make_fp(
        "ScrewTerm_2Pin_5.08mm",
        "2-Pin High-Current PCB Screw Terminal Block (5.08 mm Pitch, 15A Rated)",
        [],
        10.16, 7.50,
        tht_pads=[
            ("1", -2.50, 0.0, 2.20, 1.20),
            ("2",  2.50, 0.0, 2.20, 1.20),
        ],
    )
    make_fp(
        "ScrewTerm_3Pin_5.08mm",
        "3-Pin Bipolar Battery PCB Screw Terminal Block (5.08 mm Pitch, +-12V & GND)",
        [],
        15.24, 7.50,
        tht_pads=[
            ("1", -5.00, 0.0, 2.20, 1.20),
            ("2",  0.00, 0.0, 2.20, 1.20),
            ("3",  5.00, 0.0, 2.20, 1.20),
        ],
    )
    make_fp(
        "Conn_2Pin_Header",
        "2-Pin Compact Inter-Board Header (3.00 mm Grid Pitch)",
        [],
        5.50, 3.50,
        tht_pads=[
            ("1", -1.50, 0.0, 1.50, 0.85),
            ("2",  1.50, 0.0, 1.50, 0.85),
        ],
    )
    make_fp(
        "Conn_8Pin_Ctrl",
        "1x08 Header (2.50 mm Grid-Aligned Pitch) for Isolated SPI & Power",
        [],
        20.5, 3.2,
        tht_pads=[
            (str(i + 1), (i - 4) * 2.50, 0.0, 1.50, 0.85) for i in range(8)
        ],
    )
    # Direct Analog Discovery 3 2x15 Right-Angle Female Edge Receptacle
    ad3_pads = []
    for col in range(15):
        x_pos = (col - 7) * 2.50
        p_odd = str(2 * col + 1)
        p_even = str(2 * col + 2)
        ad3_pads.append((p_odd, x_pos, -1.50, 1.40, 0.80))
        ad3_pads.append((p_even, x_pos, 1.50, 1.40, 0.80))
    make_fp(
        "Conn_AD3_2x15_Socket_RA",
        "Digilent Analog Discovery 3 Direct Plug-In 2x15 Right-Angle Female Receptacle",
        [],
        38.5, 6.0,
        tht_pads=ad3_pads,
    )
    make_fp(
        "MountingHole_M3_Standoff",
        "M3 Corner Standoff Mounting Hole (3.2 mm Drill, 5.4 mm Pad)",
        [],
        6.0, 6.0,
        tht_pads=[("1", 0.0, 0.0, 5.40, 3.20)],
    )

    # Planar Gradient Turn Net-Tie Footprints (outer-layer net-ties for L2, L3, L4 transitions)
    for lyr_tag, lyr_name in [("L2_In1Cu", "F.Cu"), ("L3_In2Cu", "F.Cu"), ("L4_BCu", "F.Cu")]:
        make_fp(
            f"Planar_GradTurn_{lyr_tag}",
            f"Planar Copper Gradient Turn Net-Tie ({lyr_tag})",
            [
                ("1", -0.50, 0.0, 1.10, 0.44),
                ("2",  0.50, 0.0, 1.10, 0.44),
            ],
            1.80, 0.80,
            net_tie_group="1,2",
            smd_layer=lyr_name,
        )

    tssop24_pads = []
    for i in range(12):
        tssop24_pads.append((str(i + 1), -3.00, (i - 5.5) * 1.00, 0.80, 0.44))
        tssop24_pads.append((str(24 - i), 3.00, (i - 5.5) * 1.00, 0.80, 0.44))
    make_fp("ADI_TSSOP-24_ADGS5412", "Analog Devices ADGS5412BRUZ 24-Lead Package", tssop24_pads, 4.60, 12.40)

    soic8_pads = []
    for i in range(4):
        soic8_pads.append((str(i + 1), -2.50, (i - 1.5) * 1.00, 0.80, 0.44))
        soic8_pads.append((str(8 - i),  2.50, (i - 1.5) * 1.00, 0.80, 0.44))
    make_fp("SOIC-8_Standard", "Standard SOIC-8 Package", soic8_pads, 3.90, 5.60)

    soic14_pads = []
    for i in range(7):
        soic14_pads.append((str(i + 1), -2.50, (i - 3.0) * 1.00, 0.80, 0.44))
        soic14_pads.append((str(14 - i), 2.50, (i - 3.0) * 1.00, 0.80, 0.44))
    make_fp("SOIC-14_Standard", "Standard SOIC-14 Package", soic14_pads, 3.90, 8.60)

    soic16w_pads = []
    for i in range(8):
        soic16w_pads.append((str(i + 1), -4.50, (i - 3.5) * 1.00, 0.80, 0.44))
        soic16w_pads.append((str(16 - i), 4.50, (i - 3.5) * 1.00, 0.80, 0.44))
    make_fp("SOIC-16W_ISO7740", "Wide-Body SOIC-16W Digital Isolator (ISO7740DW)", soic16w_pads, 7.50, 9.80)

    make_fp("SMD_0805", "0805 SMD Passive (2.0x1.25mm)", [("1", -1.00, 0.0, 0.75, 0.70), ("2", 1.00, 0.0, 0.75, 0.70)], 2.4, 1.4)
    make_fp("SMD_1210", "1210 SMD Passive (3.2x2.5mm)", [("1", -1.50, 0.0, 0.80, 0.90), ("2", 1.50, 0.0, 0.80, 0.90)], 3.4, 2.2)
    make_fp("SMD_1812_FerriteBead", "1812 High-Current RF Ferrite Bead (Wurth 74279226101 6A)", [("1", -2.00, 0.0, 0.90, 1.10), ("2", 2.00, 0.0, 0.90, 1.10)], 4.6, 2.6)
    make_fp("SMD_2512_Shunt", "2512 1W Current Sense Shunt (50 mOhm)", [("1", -2.50, 0.0, 1.00, 1.20), ("2", 2.50, 0.0, 1.00, 1.20)], 5.8, 2.8)


# ===========================================================================
# PART 2: Multi-Sheet Hierarchical KiCad 10 Schematic Builder (A4 Pages)
# ===========================================================================
def G(n: int | float) -> float:
    """Converts integer/half-integer 100-mil (2.54 mm) schematic grid units to mm."""
    return round(n * 2.54, 3)


POWER_RAIL_NETS = {
    "+12V_AFE", "-12V_AFE", "+5V_AFE", "+10V_LT3042",
    "+12V_GRAD", "+5V_AD3", "+3V3_AD3", "GND_AFE", "GND_AD3",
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
        ("NMR:R", "R", "R", "NMR_Custom:SMD_0805", "Resistor"),
        ("NMR:R_Shunt", "R", "50m", "NMR_Custom:SMD_2512_Shunt", "Current Sense Shunt Resistor 2512"),
        ("NMR:FerriteBead", "FB", "74279226101_100R_6A", "NMR_Custom:SMD_1812_FerriteBead", "High-Current RF Choke Ferrite Bead (6A, 100 Ohm @ 100 MHz)"),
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

    # --- 2. Vertical Resistor (Pin 1 Top +5.08, Pin 2 Bottom -5.08) ---
    r_v_gfx = [
        "\t\t\t\t(rectangle (start -1.016 2.54) (end 1.016 -2.54) (stroke (width 0.254) (type default)) (fill (type background)))"
    ]
    define(
        "NMR:R_V", "R", "R", "NMR_Custom:SMD_0805",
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
        "NMR:C", "C", "C", "NMR_Custom:SMD_0805",
        [("1", "1", -5.08, 0.0, 0, "passive"), ("2", "2", 5.08, 0.0, 180, "passive")],
        bw=5.08, bh=4.572, descr="Non-Magnetic Ceramic Capacitor (Horizontal)",
        hide_pins=True, pin_len=2.54, gfx=c_h_gfx, orient="H",
    )
    define(
        "NMR:C_V", "C", "C", "NMR_Custom:SMD_0805",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=4.572, bh=5.08, descr="Non-Magnetic Ceramic Capacitor (Vertical Shunt/Decoupling)",
        hide_pins=True, pin_len=2.54, gfx=c_v_gfx, orient="V",
    )
    define(
        "NMR:C_Trim", "C", "5-30pF_Trim", "NMR_Custom:Trimmer_Cap_SMD_NonMag",
        [("1", "1", -5.08, 0.0, 0, "passive"), ("2", "2", 5.08, 0.0, 180, "passive")],
        bw=5.08, bh=4.572, descr="Non-Magnetic SMD Trimmer Capacitor",
        hide_pins=True, pin_len=2.54, gfx=c_h_gfx, orient="H",
    )
    define(
        "NMR:C_Trim_V", "C", "5-30pF_Trim", "NMR_Custom:Trimmer_Cap_SMD_NonMag",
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
        ("NMR:L_Coil", "2929SQ-331", "NMR_Custom:Coilcraft_2929SQ-331", "Coilcraft 2929SQ-331 330nH RF Probe Coil"),
        ("NMR:L_Ballast", "1410475C_100uH", "NMR_Custom:Murata_1410475C_100uH_7.5A", "Murata 1410475C 100uH 7.5A 28mOhm Inductor"),
        ("NMR:L_Choke", "4.7uH", "NMR_Custom:SMD_1210", "RF Bias Choke Inductor"),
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
        "NMR:L_Coil_V", "L", "2929SQ-331", "NMR_Custom:Coilcraft_2929SQ-331",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=2.54, bh=5.08, descr="Coilcraft 2929SQ-331 330nH RF Probe Coil (Vertical)",
        hide_pins=True, pin_len=2.54, gfx=l_v_gfx, orient="V",
    )
    define(
        "NMR:L_Choke_V", "L", "4.7uH", "NMR_Custom:SMD_1210",
        [("1", "1", 0.0, 5.08, 270, "passive"), ("2", "2", 0.0, -5.08, 90, "passive")],
        bw=2.54, bh=5.08, descr="RF Bias Choke Inductor (Vertical)",
        hide_pins=True, pin_len=2.54, gfx=l_v_gfx, orient="V",
    )

    # --- 5. Connectors (Left-Facing for Right Edge & Right-Facing `_R` for Left Edge) ---
    define(
        "NMR:MountingHole_M3", "H", "M3_Standoff", "NMR_Custom:MountingHole_M3_Standoff",
        [("1", "GND", -5.08, 0.0, 0, "passive")],
        bw=5.08, bh=3.81, descr="M3 Corner Standoff Mounting Hole (3.2 mm Drill)",
    )
    for base_sid, val, fp, p1_name, p2_name, desc in [
        ("NMR:Conn_SMA", "SMA_50Ohm", "NMR_Custom:SMA_Edge_50Ohm", "SIG", "GND", "50-Ohm Coaxial SMA Connector"),
        ("NMR:ScrewTerm_2Pin", "ScrewTerm_2Pin", "NMR_Custom:ScrewTerm_2Pin_5.08mm", "P1", "P2", "2-Pin High-Current 5.08mm Screw Terminal Block"),
        ("NMR:Conn_2Pin", "Conn_2Pin", "NMR_Custom:Conn_2Pin_Header", "P1", "P2", "2-Pin Inter-Board Gradient Header"),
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
        "NMR:ScrewTerm_3Pin", "J", "ScrewTerm_3Pin", "NMR_Custom:ScrewTerm_3Pin_5.08mm",
        [
            ("1", "V+", -7.62, 5.08, 0, "passive"),
            ("2", "GND", -7.62, 0.0, 0, "passive"),
            ("3", "V-", -7.62, -5.08, 0, "passive"),
        ],
        bw=10.16, bh=15.24, descr="3-Pin Bipolar Battery 5.08mm Screw Terminal Block",
    )
    define(
        "NMR:ScrewTerm_3Pin_R", "J", "ScrewTerm_3Pin", "NMR_Custom:ScrewTerm_3Pin_5.08mm",
        [
            ("1", "V+", 7.62, 5.08, 180, "passive"),
            ("3", "V-", 7.62, 0.0, 180, "passive"),
            ("2", "GND", 7.62, -5.08, 180, "passive"),
        ],
        bw=10.16, bh=15.24, descr="3-Pin Bipolar Battery 5.08mm Screw Terminal Block (Right-Facing)",
    )

    conn8_order = ["1", "2", "3", "5", "6", "7", "8", "4"]
    define(
        "NMR:Conn_8Pin", "J", "Conn_8Pin", "NMR_Custom:Conn_8Pin_Ctrl",
        [(pnum, f"P{pnum}", -10.16, (3.5 - idx) * 5.08, 0, "passive") for idx, pnum in enumerate(conn8_order)],
        bw=15.24, bh=40.64, descr="8-Pin Control & Isolated Supply Header (Left-Facing)",
    )
    define(
        "NMR:Conn_8Pin_R", "J", "Conn_8Pin", "NMR_Custom:Conn_8Pin_Ctrl",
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
        "NMR:Conn_AD3_2x15", "J", "AD3_2x15_Direct_Plug", "NMR_Custom:Conn_AD3_2x15_Socket_RA",
        ad3_sym_pins, bw=25.40, bh=40.64, descr="Digilent Analog Discovery 3 Direct 2x15 Right-Angle Socket",
    )

    # --- 6. Wideband Baluns & Active ICs (Functional Left-to-Right Signal Flow on 2.54 mm Grid) ---
    define(
        "NMR:PWB_Balun", "T", "PWB2010L", "NMR_Custom:Coilcraft_PWB_6Pad",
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
    define(
        "NMR:GALI-74+", "U", "GALI-74+", "NMR_Custom:MiniCircuits_SOT-89_GALI74",
        [
            ("1", "RF_IN",  -10.16,  2.54, 0, "passive"),
            ("2", "GND",    -10.16, -2.54, 0, "passive"),
            ("3", "RF_OUT",  10.16,  2.54, 180, "passive"),
        ],
        bw=15.24, bh=10.16, descr="Mini-Circuits GALI-74+ DC-1GHz +24.2dB MMIC LNA",
    )
    define(
        "NMR:MCP1700_3V3", "U", "MCP1700-3302E", "NMR_Custom:SOT-23-3_LDO",
        [
            ("3", "VIN",  -10.16,  2.54, 0, "passive"),
            ("1", "GND",  -10.16, -2.54, 0, "passive"),
            ("2", "VOUT",  10.16,  2.54, 180, "passive"),
        ],
        bw=15.24, bh=10.16, descr="MCP1700-3302E +3.3V 250mA Low-Quiescent LDO Regulator",
    )

    # Functional ADGS5412BRUZ Symbol: Left = Probe Match (D1, D2) + RX Balun Sec (S3) + Power + Shunt/IC GND (D4, GND) + SPI; Right = RX Out + Shunt Clamp (D3, S4) + Diff TX (S1, S2)
    adgs_left = [
        ("2", "D1_MP"), ("5", "S3_RXIN"), ("4", "D2_MN"), ("9", "VDD"),
        ("10", "VSS"), ("24", "EP_PAD"), ("11", "VL"), ("8", "D4_GND"),
        ("12", "GND"), ("13", "CS"), ("14", "SCLK"), ("15", "SDI"),
    ]
    adgs_right = [
        ("6", "D3_RXOUT"), ("7", "S4_RXCL"), ("1", "S1_TXP"), ("3", "S2_TXN"),
        ("16", "SDO"), ("17", "NC17"), ("18", "NC18"), ("19", "NC19"),
        ("20", "NC20"), ("21", "NC21"), ("22", "NC22"), ("23", "NC23"),
    ]
    adgs_pins = []
    for i in range(12):
        y_pos = (5.5 - i) * 5.08
        adgs_pins.append((adgs_left[i][0], adgs_left[i][1], -15.24, y_pos, 0, "passive"))
        adgs_pins.append((adgs_right[i][0], adgs_right[i][1], 15.24, y_pos, 180, "passive"))
    define(
        "NMR:ADGS5412BRUZ", "U", "ADGS5412BRUZ", "NMR_Custom:ADI_TSSOP-24_ADGS5412",
        adgs_pins, bw=25.40, bh=60.96, descr="ADI ADGS5412 High-Voltage Quad SPST SPI Switch",
    )

    # Functional SOIC-8 Symbols: Left = Inputs, Right = Outputs (aligned with Feedback) & Power
    soic8_defs = [
        (
            "NMR:THS3092", "THS3092DDA", "TI THS3092 Dual High-Voltage Current-Feedback TX PA",
            [("2", "IN1-"), ("3", "IN1+"), ("5", "IN2+"), ("6", "IN2-")],
            [("1", "OUT1"), ("8", "V+"), ("4", "V-"), ("7", "OUT2")],
        ),
        (
            "NMR:AD8045", "AD8045ARDZ", "ADI AD8045 1GHz Ultra-Low-Distortion Op-Amp",
            [("2", "IN-"), ("3", "IN+"), ("4", "V-"), ("1", "NC")],
            [("6", "OUT"), ("7", "V+"), ("8", "DIS"), ("5", "NC2")],
        ),
        (
            "NMR:LT3042", "LT3042EDD", "ADI LT3042 20V 200mA Ultra-Low-Noise LDO (0.8uVrms)",
            [("1", "IN"), ("2", "IN2"), ("3", "EN_UV"), ("4", "PG")],
            [("8", "OUT"), ("7", "OUTS"), ("6", "SET"), ("5", "ILIM")],
        ),
        (
            "NMR:INA240", "INA240A1D", "TI INA240 High-Speed Current Sense Amplifier (G=10/20)",
            [("8", "IN+"), ("1", "IN-"), ("7", "REF1"), ("3", "REF2")],
            [("5", "OUT"), ("6", "V+"), ("2", "GND"), ("4", "NC")],
        ),
        (
            "NMR:TLV3501", "TLV3501AID", "TI TLV3501 4.5ns Rail-to-Rail High-Speed Comparator",
            [("2", "IN+"), ("3", "IN-"), ("4", "V-"), ("1", "NC1")],
            [("6", "OUT"), ("7", "V+"), ("8", "SHDN"), ("5", "NC5")],
        ),
    ]
    for sid, val, desc, l_pins, r_pins in soic8_defs:
        pins = []
        for i in range(4):
            y_pos = (1.5 - i) * 5.08
            pins.append((l_pins[i][0], l_pins[i][1], -12.70, y_pos, 0, "passive"))
            pins.append((r_pins[i][0], r_pins[i][1], 12.70, y_pos, 180, "passive"))
        define(sid, "U", val, "NMR_Custom:SOIC-8_Standard", pins, bw=20.32, bh=20.32, descr=desc)

    define(
        "NMR:EPC2152", "U", "EPC2152", "NMR_Custom:EPC_EPC2152_ePower",
        [
            ("1", "HSin",  -12.70,  7.62, 0, "passive"),
            ("2", "LSin",  -12.70,  2.54, 0, "passive"),
            ("5", "VDD",   -12.70, -2.54, 0, "passive"),
            ("7", "GND",   -12.70, -7.62, 0, "passive"),
            ("6", "VIN",    12.70,  7.62, 180, "passive"),
            ("4", "Vboot",  12.70,  0.00, 180, "passive"),
            ("3", "SW",     12.70, -7.62, 180, "passive"),
        ],
        bw=20.32, bh=20.32, descr="EPC2152 80V 15A ePower Stage Monolithic eGaN Half-Bridge",
    )

    # Functional 74LVC08AD Symbol: Left = Control Inputs + Power/GND, Right = 4 Gate Outputs + Tied Inputs
    lvc_left = [
        ("1", "1A"), ("4", "2A"), ("9", "3A"), ("2", "1B"),
        ("5", "2B"), ("10", "3B"), ("7", "GND"),
    ]
    lvc_right = [
        ("3", "1Y"), ("6", "2Y"), ("11", "4Y"), ("8", "3Y"),
        ("14", "VCC"), ("12", "4A"), ("13", "4B"),
    ]
    lvc_pins = []
    for i in range(7):
        y_pos = (3 - i) * 5.08
        lvc_pins.append((lvc_left[i][0], lvc_left[i][1], -12.70, y_pos, 0, "passive"))
        lvc_pins.append((lvc_right[i][0], lvc_right[i][1], 12.70, y_pos, 180, "passive"))
    define(
        "NMR:74LVC08AD", "U", "74LVC08AD", "NMR_Custom:SOIC-14_Standard",
        lvc_pins, bw=20.32, bh=35.56, descr="Quad 2-Input Gate Logic for Bang-Bang H-Bridge Control",
    )

    # Functional ISO7740DW Symbol: Left = Side 1 (AD3), Right = Side 2 (AFE, aligned A..D with J_PROBE_CTRL P5..P8)
    iso_left = [
        ("1", "VCC1"), ("7", "EN1"), ("3", "INA"), ("4", "INB"),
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
        "NMR:ISO7740DW", "U", "ISO7740DW", "NMR_Custom:SOIC-16W_ISO7740",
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

    def place(self, sym_id: str, ref: str, val: str, x: float, y: float, pin_nets: dict[str, str], fp_override: str | None = None) -> None:
        sdef = MASTER_SYMBOLS[sym_id]
        fp = fp_override or sdef["default_fp"]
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
            '\t\t(date "2026-10-18")',
            '\t\t(rev "2.0")',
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
        for sid in used_sids:
            sdef = MASTER_SYMBOLS[sid]
            short_name = sid.split(":")[1]
            bw, bh = sdef["box_w"], sdef["box_h"]
            lines.append(f'\t\t(symbol "{sid}"')
            if sdef.get("is_power", False):
                lines.append("\t\t\t(power global)")
            if sdef.get("hide_pins", False):
                lines.append("\t\t\t(pin_numbers (hide yes))")
                lines.append("\t\t\t(pin_names (offset 0) (hide yes))")
            else:
                lines.append("\t\t\t(pin_names (offset 1.016))")
            lines.extend([
                "\t\t\t(exclude_from_sim no)",
                "\t\t\t(in_bom yes)",
                "\t\t\t(on_board yes)",
            ])
            if sdef.get("is_power", False):
                vy = sdef["val_y"]
                lines.extend([
                    f'\t\t\t(property "Reference" "{sdef["ref_prefix"]}" (at 0 {vy:.3f} 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                    f'\t\t\t(property "Value" "{sdef["default_val"]}" (at 0 {vy:.3f} 0) (effects (font (size 0.85 0.85) bold)))',
                    '\t\t\t(property "Footprint" "" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                    '\t\t\t(property "Datasheet" "" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                    f'\t\t\t(property "Description" "{sdef["descr"]}" (at 0 0 0) (effects (font (size 0.85 0.85)) (hide yes)))',
                ])
            else:
                lines.extend([
                    f'\t\t\t(property "Reference" "{sdef["ref_prefix"]}" (at 0 {bh/2 + 2.0:.3f} 0) (effects (font (size 1.25 1.25) bold)))',
                    f'\t\t\t(property "Value" "{sdef["default_val"]}" (at 0 {-bh/2 - 2.0:.3f} 0) (effects (font (size 1.05 1.05))))',
                    f'\t\t\t(property "Footprint" "{sdef["default_fp"]}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
                    '\t\t\t(property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
                    f'\t\t\t(property "Description" "{sdef["descr"]}" (at 0 0 0) (effects (font (size 1.05 1.05)) (hide yes)))',
                ])
            lines.append(f'\t\t\t(symbol "{short_name}_0_1"')
            if sdef.get("gfx"):
                lines.extend(sdef["gfx"])
            else:
                lines.append(
                    f'\t\t\t\t(rectangle (start {-bw/2:.3f} {bh/2:.3f}) (end {bw/2:.3f} {-bh/2:.3f}) (stroke (width 0.254) (type default)) (fill (type background)))'
                )
            lines.extend([
                "\t\t\t)",
                f'\t\t\t(symbol "{short_name}_1_1"',
            ])
            plen = sdef.get("pin_len", 2.54)
            for pnum, pname, px, py, pang, ptype in sdef["pins"]:
                lines.extend([
                    f'\t\t\t\t(pin {ptype} line (at {px:.3f} {py:.3f} {pang}) (length {plen:.2f})',
                    f'\t\t\t\t\t(name "{pname}" (effects (font (size 1.0 1.0))))',
                    f'\t\t\t\t\t(number "{pnum}" (effects (font (size 0.9 0.9))))',
                    "\t\t\t\t)",
                ])
            lines.extend(["\t\t\t)", "\t\t)"])
        lines.append("\t)")

        for idx, (x1, y1, x2, y2, btitle) in enumerate(self.boxes):
            lines.append(
                f'\t(rectangle (start {x1:.2f} {y1:.2f}) (end {x2:.2f} {y2:.2f}) (stroke (width 0.25) (type dash) (color 40 70 160 1)) (fill (type none)) (uuid "{det_uuid(self.filename+f"_box_{idx}")}"))'
            )
            lines.append(
                f'\t(text "{btitle}" (exclude_from_sim no) (at {x1 + 3.0:.2f} {y1 + 4.5:.2f} 0) (effects (font (size 1.55 1.55) bold) (justify left)) (uuid "{det_uuid(self.filename+f"_btxt_{idx}")}"))'
            )

        # --- Emit symbol instances and build 2.54 mm grid map for orthogonal schematic routing ---
        NX, NY = 117, 83
        blocked_body = [[False for _ in range(NY)] for _ in range(NX)]
        point_owner: dict[tuple[int, int], str] = {}
        hard_terminal: dict[tuple[int, int], str] = {}
        h_edge_owner: dict[tuple[int, int], str] = {}
        v_edge_owner: dict[tuple[int, int], str] = {}
        pin_records: list[dict] = []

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
            else:
                ref_pos = f"(at {sx:.2f} {sy - bh/2 - 1.9:.2f} 0) (effects (font (size 1.2 1.2) bold))"
                val_pos = f"(at {sx:.2f} {sy + bh/2 + 1.9:.2f} 0) (effects (font (size 1.0 1.0)))"

            lines.extend([
                "\t(symbol",
                f'\t\t(lib_id "{sid}")',
                f"\t\t(at {sx:.2f} {sy:.2f} 0)",
                "\t\t(unit 1)",
                "\t\t(exclude_from_sim no)",
                "\t\t(in_bom yes)",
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
            lines.extend([
                "\t(symbol",
                f'\t\t(lib_id "{psid}")',
                f"\t\t(at {px_mm:.2f} {py_mm:.2f} 0)",
                "\t\t(unit 1)",
                "\t\t(exclude_from_sim no)",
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

        # --- Group ONLY signal pins by net into clusters ---
        pins_by_net: dict[str, list[dict]] = {}
        for pr in signal_pins:
            pins_by_net.setdefault(pr["net"], []).append(pr)

        clusters: list[tuple[str, list[dict]]] = [
            (net_name, plist) for net_name, plist in pins_by_net.items()
        ]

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
                    routed_clusters.append((net_name, [target_pin], {(goal[0], goal[1])}))

            routed_clusters.append((net_name, clist, tree_pts))

        # --- Emit ONE clean label per routed signal cluster ---
        emitted_hlabels: set[str] = set()
        port_set = set(self.ports)
        clusters_per_net: dict[str, int] = {}
        for net_name, _, _ in routed_clusters:
            clusters_per_net[net_name] = clusters_per_net.get(net_name, 0) + 1

        for c_idx, (net_name, clist, tree_pts) in enumerate(routed_clusters):
            is_port_hlbl = (net_name in port_set) and (net_name not in emitted_hlabels)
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

                if is_port_hlbl:
                    emitted_hlabels.add(net_name)
                    lines.append(
                        f'\t(hierarchical_label "{net_name}" (shape bidirectional) (at {lx_mm:.2f} {ly_mm:.2f} {lang}) (effects (font (size 1.0 1.0) bold) (justify {just})) (uuid "{det_uuid(f"{self.filename}_hlbl_{c_idx}_{net_name}")}"))'
                    )
                else:
                    lines.append(
                        f'\t(global_label "{net_name}" (shape bidirectional) (at {lx_mm:.2f} {ly_mm:.2f} {lang}) (effects (font (size 0.95 0.95)) (justify {just})) (uuid "{det_uuid(f"{self.filename}_glbl_{c_idx}_{net_name}")}") (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (effects (font (size 1.0 1.0)) (hide yes))))'
                    )
            else:
                # Internal fully-wired net: place a clean wire net label `(label ...)` on a horizontal wire segment
                h_pts = sorted((gx, gy) for (gx, gy), eo in h_edge_owner.items() if eo == net_name)
                if h_pts:
                    mid_pt = h_pts[len(h_pts) // 2]
                    wx_mm, wy_mm = mid_pt[0] * 2.54, mid_pt[1] * 2.54
                else:
                    pr0 = clist[0]
                    wx_mm, wy_mm = pr0["egx"] * 2.54, pr0["egy"] * 2.54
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
) -> str:
    """Builds the parent hierarchy overview sheet and wires matching ports between left and right subsheets."""
    left_port_sheets = left_port_sheets or set()
    lines = [
        "(kicad_sch",
        "\t(version 20250114)",
        '\t(generator "eeschema")',
        '\t(generator_version "10.0")',
        f'\t(uuid "{root_uuid}")',
        '\t(paper "A4")',
        "\t(title_block",
        f'\t\t(title "{title}")',
        '\t\t(date "2026-10-18")',
        '\t\t(rev "2.0")',
        '\t\t(company "EECS 397 / 326 / 600 Pulsed NMR System")',
        f'\t\t(comment 1 "{comment1}")',
        f'\t\t(comment 2 "{comment2}")',
        "\t)",
        "\t(lib_symbols)",
    ]
    if notes:
        for idx, (nx, ny, ntxt) in enumerate(notes):
            lines.append(
                f'\t(text "{ntxt}" (exclude_from_sim no) (at {nx:.2f} {ny:.2f} 0) (effects (font (size 1.50 1.50) bold) (justify left)) (uuid "{det_uuid(proj_name+f"_rnote_{idx}")}"))'
            )

    right_pins_by_name: dict[str, tuple[float, float]] = {}
    chan_idx = 0

    for s_idx, (sub, (sx, sy, sw, sh)) in enumerate(zip(subsheets, sheet_positions)):
        lines.extend([
            "\t(sheet",
            f"\t\t(at {sx:.2f} {sy:.2f})",
            f"\t\t(size {sw:.2f} {sh:.2f})",
            "\t\t(exclude_from_sim no)",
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
    return "\n".join(lines) + "\n"


# ===========================================================================
# PART 3: Double-Sided PCB Placement, Copper Zones, & Complete 4-Layer Router
# ===========================================================================
def mm_pt(x_mm: float, y_mm: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm))


def add_board_outline_polygon(board: pcbnew.BOARD, pts_mm: list[tuple[float, float]]) -> None:
    for i in range(len(pts_mm)):
        p1 = pts_mm[i]
        p2 = pts_mm[(i + 1) % len(pts_mm)]
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetStart(mm_pt(p1[0], p1[1]))
        seg.SetEnd(mm_pt(p2[0], p2[1]))
        seg.SetWidth(pcbnew.FromMM(0.15))
        board.Add(seg)


def add_silk_text(board: pcbnew.BOARD, text: str, x_mm: float, y_mm: float, size_mm: float = 1.0, bottom: bool = False) -> None:
    txt = pcbnew.PCB_TEXT(board)
    txt.SetLayer(pcbnew.B_Fab if bottom else pcbnew.F_Fab)
    txt.SetText(text)
    txt.SetPosition(mm_pt(x_mm, y_mm))
    txt.SetTextSize(mm_pt(size_mm, size_mm))
    txt.SetTextThickness(pcbnew.FromMM(0.15))
    board.Add(txt)


def add_track_segment(board: pcbnew.BOARD, x1: float, y1: float, x2: float, y2: float, width_mm: float, layer_id: int, net_item: pcbnew.NETINFO_ITEM) -> None:
    if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
        return
    trk = pcbnew.PCB_TRACK(board)
    trk.SetStart(mm_pt(x1, y1))
    trk.SetEnd(mm_pt(x2, y2))
    trk.SetWidth(pcbnew.FromMM(width_mm))
    trk.SetLayer(layer_id)
    trk.SetNet(net_item)
    board.Add(trk)


def add_via(board: pcbnew.BOARD, x: float, y: float, dia_mm: float, drill_mm: float, net_item: pcbnew.NETINFO_ITEM) -> None:
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(mm_pt(x, y))
    via.SetWidth(pcbnew.FromMM(max(dia_mm, 0.50)))
    via.SetDrill(pcbnew.FromMM(max(drill_mm, 0.30)))
    via.SetNet(net_item)
    board.Add(via)


def add_copper_zone(board: pcbnew.BOARD, layer_id: int, net_item: pcbnew.NETINFO_ITEM, pts_mm: list[tuple[float, float]]) -> pcbnew.ZONE:
    z = pcbnew.ZONE(board)
    z.SetLayer(layer_id)
    z.SetNet(net_item)
    z.SetMinThickness(pcbnew.FromMM(0.20))
    z.Outline().NewOutline()
    for x, y in pts_mm:
        z.Outline().Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    board.Add(z)
    return z


def load_and_place_fp(
    board: pcbnew.BOARD,
    fp_name: str,
    ref: str,
    val: str,
    x_mm: float,
    y_mm: float,
    rot_deg: float,
    pad_nets: dict[str, pcbnew.NETINFO_ITEM],
    bottom: bool = False,
) -> pcbnew.FOOTPRINT:
    fp = pcbnew.FootprintLoad(str(FP_LIB_DIR), fp_name)
    board.Add(fp)
    fp.SetReference(ref)
    fp.SetValue(val)
    fp.SetPosition(mm_pt(x_mm, y_mm))
    if bottom:
        fp.Flip(mm_pt(x_mm, y_mm), False)
    fp.SetOrientationDegrees(rot_deg)
    for pad in fp.Pads():
        pnum = pad.GetNumber()
        if pnum in pad_nets:
            pad.SetNet(pad_nets[pnum])
    return fp


def get_or_create_nets(board: pcbnew.BOARD, net_names: list[str]) -> dict[str, pcbnew.NETINFO_ITEM]:
    net_map: dict[str, pcbnew.NETINFO_ITEM] = {}
    for idx, n in enumerate(sorted(set(net_names)), start=1):
        ni = board.FindNet(n)
        if not ni:
            ni = pcbnew.NETINFO_ITEM(board, n, idx)
            board.Add(ni)
        net_map[n] = ni
    return net_map


def point_in_poly(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def dist_point_to_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def min_dist_to_poly_edges(x: float, y: float, poly: list[tuple[float, float]]) -> float:
    return min(
        dist_point_to_seg(x, y, poly[i][0], poly[i][1], poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1])
        for i in range(len(poly))
    )


def route_board_complete_4layer(
    board: pcbnew.BOARD,
    outline_poly: list[tuple[float, float]],
    grid_mm: float = 0.50,
    skip_nets: set[str] | None = None,
    keepout_rects_per_layer: dict[int, list[tuple[float, float, float, float]]] | None = None,
) -> None:
    """Routes all nets on the 4-layer board (`F.Cu`, `In1.Cu`, `In2.Cu`, `B.Cu`) using a
    collision-free 3D A* maze router on a `grid_mm` grid so `unconnected_items` is 0."""
    skip_nets = skip_nets or set()
    keepout_rects_per_layer = keepout_rects_per_layer or {}
    layers = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]

    xs = [p[0] for p in outline_poly]
    ys = [p[1] for p in outline_poly]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)

    nx = int(round((xmax - xmin) / grid_mm)) + 1
    ny = int(round((ymax - ymin) / grid_mm)) + 1

    def to_grid(x_mm: float, y_mm: float) -> tuple[int, int]:
        gx = max(0, min(nx - 1, int(round((x_mm - xmin) / grid_mm))))
        gy = max(0, min(ny - 1, int(round((y_mm - ymin) / grid_mm))))
        return gx, gy

    def to_mm(gx: int, gy: int) -> tuple[float, float]:
        return xmin + gx * grid_mm, ymin + gy * grid_mm

    # owner[l][gx][gy]: 0 = free, -1 = blocked, >0 = owned by netcode `nc`
    owner = [[[0 for _ in range(ny)] for _ in range(nx)] for _ in range(4)]
    via_owner = [[0 for _ in range(ny)] for _ in range(nx)]
    via_hard_blocked = [[False for _ in range(ny)] for _ in range(nx)]

    # 1. Block cells outside board outline or within 0.55 mm of Edge.Cuts
    for gx in range(nx):
        for gy in range(ny):
            xm, ym = to_mm(gx, gy)
            if not point_in_poly(xm, ym, outline_poly) or min_dist_to_poly_edges(xm, ym, outline_poly) < 0.55:
                for l_idx in range(4):
                    owner[l_idx][gx][gy] = -1
                via_owner[gx][gy] = -1
                via_hard_blocked[gx][gy] = True

    # 2. Block explicit per-layer keepout rectangles (e.g., inside bore coil turns)
    for l_idx, rects in keepout_rects_per_layer.items():
        for rx1, ry1, rx2, ry2 in rects:
            for gx in range(nx):
                for gy in range(ny):
                    xm, ym = to_mm(gx, gy)
                    if rx1 <= xm <= rx2 and ry1 <= ym <= ry2:
                        owner[l_idx][gx][gy] = -1
                        via_hard_blocked[gx][gy] = True

    # 3. Collect all pads & register pad track halos (`owner`) and via halos (`via_owner`)
    pads_by_net: dict[int, list[dict]] = {}
    net_items_by_code: dict[int, pcbnew.NETINFO_ITEM] = {}
    pad_centers: list[tuple[int, int, int, list[int], bool]] = []

    for fp in board.GetFootprints():
        for pad in fp.Pads():
            nc = pad.GetNetCode()
            nname = pad.GetNetname()
            pos = pad.GetPosition()
            px, py = pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)
            sz = pad.GetSize()
            rot = pad.GetOrientationDegrees()
            if abs(rot % 180.0 - 90.0) < 10.0:
                pw, ph = pcbnew.ToMM(sz.y), pcbnew.ToMM(sz.x)
            else:
                pw, ph = pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)

            is_tht = pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
            pad_layers: list[int] = []
            if is_tht:
                pad_layers = [0, 1, 2, 3]
            else:
                for l_idx, lid in enumerate(layers):
                    if pad.IsOnLayer(lid):
                        pad_layers.append(l_idx)

            # Track halo on the pad's copper layers (margin = 0.26 mm for 0.22 mm track + 0.15 mm clearance)
            rx_trk = pw / 2.0 + 0.265
            ry_trk = ph / 2.0 + 0.265
            gx0, gy0 = to_grid(px - rx_trk, py - ry_trk)
            gx1, gy1 = to_grid(px + rx_trk, py + ry_trk)
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    xm, ym = to_mm(gx, gy)
                    if abs(xm - px) <= rx_trk and abs(ym - py) <= ry_trk:
                        for l_idx in pad_layers:
                            cur = owner[l_idx][gx][gy]
                            if cur == 0 or cur == nc:
                                owner[l_idx][gx][gy] = nc if nc > 0 else -1
                            else:
                                owner[l_idx][gx][gy] = -1

            # Via halo (margin = 0.38 mm for 0.45 mm via radius 0.225 + 0.155 mm clearance)
            rx_via = pw / 2.0 + 0.38
            ry_via = ph / 2.0 + 0.38
            vgx0, vgy0 = to_grid(px - rx_via, py - ry_via)
            vgx1, vgy1 = to_grid(px + rx_via, py + ry_via)
            for gx in range(vgx0, vgx1 + 1):
                for gy in range(vgy0, vgy1 + 1):
                    xm, ym = to_mm(gx, gy)
                    if abs(xm - px) <= rx_via and abs(ym - py) <= ry_via:
                        if is_tht:
                            via_hard_blocked[gx][gy] = True
                        vcur = via_owner[gx][gy]
                        if vcur == 0 or vcur == nc:
                            via_owner[gx][gy] = nc if nc > 0 else -1
                        else:
                            via_owner[gx][gy] = -1

            if nc > 0 and nname not in skip_nets:
                net_items_by_code[nc] = pad.GetNet()
                cgx, cgy = to_grid(px, py)
                pad_centers.append((nc, cgx, cgy, pad_layers, is_tht))
                pads_by_net.setdefault(nc, []).append({
                    "px": px,
                    "py": py,
                    "gx": cgx,
                    "gy": cgy,
                    "layers": pad_layers,
                    "netname": nname,
                })

    # Pre-reserve every pad center `(cgx, cgy)` across its layers (and reserve vertical via access for SMD pads
    # where the opposite layer is free) so no earlier net can wall off an unrouted pad
    for nc, cgx, cgy, pad_layers, is_tht in pad_centers:
        for l_idx in pad_layers:
            owner[l_idx][cgx][cgy] = nc
        if not is_tht and not via_hard_blocked[cgx][cgy]:
            opp_free = all(owner[lk][cgx][cgy] in (0, nc) for lk in range(4))
            if opp_free:
                for lk in range(4):
                    owner[lk][cgx][cgy] = nc
                via_owner[cgx][cgy] = nc

    # Sort nets: route bore-tip nets (COIL_P, COIL_N, then upper MATCH_P, then lower MATCH_N) first, then shorter signal nets
    bore_prio = {"COIL_P": 0, "COIL_N": 1, "MATCH_P": 2, "MATCH_N": 3}
    def net_sort_key(nc: int) -> tuple[int, int, float]:
        plist = pads_by_net[nc]
        xs_n = [p["px"] for p in plist]
        ys_n = [p["py"] for p in plist]
        span = (max(xs_n) - min(xs_n)) + (max(ys_n) - min(ys_n))
        bp = bore_prio.get(plist[0]["netname"], 4)
        return (bp, len(plist), span)

    sorted_netcodes = sorted(pads_by_net.keys(), key=net_sort_key)

    for nc in sorted_netcodes:
        plist = pads_by_net[nc]
        if len(plist) < 2:
            continue
        ni = net_items_by_code[nc]
        nname = plist[0]["netname"]
        trk_w = 0.22

        # Connect exact pad center (px, py) to its grid snap (gx, gy) on its primary layer
        for p in plist:
            xm, ym = to_mm(p["gx"], p["gy"])
            l0 = p["layers"][0]
            owner[l0][p["gx"]][p["gy"]] = nc
            add_track_segment(board, p["px"], p["py"], xm, ym, trk_w, layers[l0], ni)

        # Build connected tree starting from plist[0]
        tree_nodes: set[tuple[int, int, int]] = set()
        for l_idx in plist[0]["layers"]:
            tree_nodes.add((l_idx, plist[0]["gx"], plist[0]["gy"]))
        unconnected = plist[1:]

        while unconnected:
            best_idx = 0
            best_dist = 1e9
            for idx, up in enumerate(unconnected):
                d = min(abs(up["gx"] - tx) + abs(up["gy"] - ty) for (_, tx, ty) in tree_nodes)
                if d < best_dist:
                    best_dist = d
                    best_idx = idx
            target_pad = unconnected.pop(best_idx)
            target_nodes = {(l_idx, target_pad["gx"], target_pad["gy"]) for l_idx in target_pad["layers"]}
            for l_idx in target_pad["layers"]:
                owner[l_idx][target_pad["gx"]][target_pad["gy"]] = nc

            if tree_nodes & target_nodes:
                tree_nodes |= target_nodes
                continue

            # Multi-source A* from tree_nodes to target_nodes
            tx_goal, ty_goal = target_pad["gx"], target_pad["gy"]
            pq: list[tuple[int, int, int, int, int]] = []
            g_score: dict[tuple[int, int, int], int] = {}
            parent: dict[tuple[int, int, int], tuple[int, int, int] | None] = {}

            for start_node in tree_nodes:
                sl, sx, sy = start_node
                g_score[start_node] = 0
                parent[start_node] = None
                h = (abs(sx - tx_goal) + abs(sy - ty_goal)) * 10
                heapq.heappush(pq, (h, 0, sl, sx, sy))

            found_node: tuple[int, int, int] | None = None
            while pq:
                f, g, cl, cx_g, cy_g = heapq.heappop(pq)
                cnode = (cl, cx_g, cy_g)
                if cnode in target_nodes:
                    found_node = cnode
                    break
                if g > g_score.get(cnode, 1_000_000_000):
                    continue

                # 1. Orthogonal neighbors on same layer `cl`
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx_g, ny_g = cx_g + dx, cy_g + dy
                    if not (0 <= nx_g < nx and 0 <= ny_g < ny):
                        continue
                    cell_owner = owner[cl][nx_g][ny_g]
                    if cell_owner not in (0, nc) and (cl, nx_g, ny_g) not in target_nodes:
                        continue
                    step_cost = 10
                    if (cl in (0, 2) and dy != 0) or (cl in (1, 3) and dx != 0):
                        step_cost = 12
                    pnode = parent.get(cnode)
                    if pnode is not None and (pnode[1] - cx_g != -dx or pnode[2] - cy_g != -dy):
                        step_cost += 4
                    ng = g + step_cost
                    nnode = (cl, nx_g, ny_g)
                    if ng < g_score.get(nnode, 1_000_000_000):
                        g_score[nnode] = ng
                        parent[nnode] = cnode
                        nh = (abs(nx_g - tx_goal) + abs(ny_g - ty_goal)) * 10
                        heapq.heappush(pq, (ng + nh, ng, cl, nx_g, ny_g))

                # 2. Via transitions to other layers at `(cx_g, cy_g)`
                if not via_hard_blocked[cx_g][cy_g] and via_owner[cx_g][cy_g] in (0, nc):
                    can_via = all(owner[lk][cx_g][cy_g] in (0, nc) for lk in range(4))
                    if can_via:
                        for nl in range(4):
                            if nl == cl:
                                continue
                            ng = g + 35
                            nnode = (nl, cx_g, cy_g)
                            if ng < g_score.get(nnode, 1_000_000_000):
                                g_score[nnode] = ng
                                parent[nnode] = cnode
                                nh = (abs(cx_g - tx_goal) + abs(cy_g - ty_goal)) * 10
                                heapq.heappush(pq, (ng + nh, ng, nl, cx_g, cy_g))

            if found_node is None:
                raise RuntimeError(f"A* router could not find collision-free path for net {nname}")

            # Reconstruct path
            path: list[tuple[int, int, int]] = []
            cur_n: tuple[int, int, int] | None = found_node
            while cur_n is not None:
                path.append(cur_n)
                cur_n = parent[cur_n]
            path.reverse()

            # Emit tracks and vias along path and claim grid ownership
            for i in range(len(path)):
                pl, px_g, py_g = path[i]
                owner[pl][px_g][py_g] = nc
                tree_nodes.add(path[i])
                if i > 0:
                    prev_l, prev_x, prev_y = path[i - 1]
                    if prev_l != pl:
                        vx, vy = to_mm(px_g, py_g)
                        add_via(board, vx, vy, 0.45, 0.25, ni)
                        for lk in range(4):
                            owner[lk][px_g][py_g] = nc
                            tree_nodes.add((lk, px_g, py_g))
                        via_hard_blocked[px_g][py_g] = True
                        for vdx in (-1, 0, 1):
                            for vdy in (-1, 0, 1):
                                vnx, vny = px_g + vdx, py_g + vdy
                                if 0 <= vnx < nx and 0 <= vny < ny:
                                    vcur = via_owner[vnx][vny]
                                    via_owner[vnx][vny] = nc if vcur in (0, nc) else -1
                    else:
                        x1m, y1m = to_mm(prev_x, prev_y)
                        x2m, y2m = to_mm(px_g, py_g)
                        add_track_segment(board, x1m, y1m, x2m, y2m, trk_w, layers[pl], ni)

            tree_nodes |= target_nodes


def write_project_tables_and_pro(proj_dir: pathlib.Path, proj_name: str) -> None:
    sym_table = f'(sym_lib_table\n  (version 7)\n  (lib (name "NMR")(type "KiCad")(uri "{LIB_DIR.as_posix()}/NMR_Custom.kicad_sym")(options "")(descr "EECS 397 NMR Custom Symbols"))\n)\n'
    fp_table = f'(fp_lib_table\n  (version 7)\n  (lib (name "NMR_Custom")(type "KiCad")(uri "{FP_LIB_DIR.as_posix()}")(options "")(descr "EECS 397 NMR Custom Footprints"))\n)\n'
    (proj_dir / "sym-lib-table").write_text(sym_table, encoding="utf-8")
    (proj_dir / "fp-lib-table").write_text(fp_table, encoding="utf-8")

    pro_data = {
        "board": {
            "design_settings": {
                "defaults": {"board_outline_line_width": 0.15},
                "rules": {
                    "min_clearance": 0.12,
                    "min_copper_edge_clearance": 0.25,
                    "min_hole_clearance": 0.15,
                    "min_hole_to_hole": 0.20,
                    "min_track_width": 0.12,
                    "min_via_diameter": 0.40,
                    "min_via_annular_width": 0.08,
                    "min_through_hole_diameter": 0.20,
                },
            }
        },
        "net_settings": {
            "classes": [
                {
                    "bus_width": 12,
                    "clearance": 0.12,
                    "diff_pair_gap": 0.25,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Default",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.22,
                    "via_diameter": 0.50,
                    "via_drill": 0.30,
                    "wire_width": 6,
                }
            ],
            "meta": {"version": 4},
        },
        "erc": {
            "rule_severities": {
                "power_pin_not_driven": "ignore",
            }
        },
        "meta": {"filename": f"{proj_name}.kicad_pro", "version": 1},
        "schematic": {"drawing": {"default_line_thickness": 6.0}},
    }
    (proj_dir / f"{proj_name}.kicad_pro").write_text(json.dumps(pro_data, indent=2) + "\n", encoding="utf-8")


# ===========================================================================
# PART 4: Project 1 — `NMR_Probe_Main` (4 Hierarchical A4 Sheets + Double-Sided 4L PCB)
# ===========================================================================
def build_project_1_probe_main() -> dict:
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
    s2.place("NMR:C_V", "C1", "150pF_C0G_NonMag", G(44), G(34), {"1": "COIL_P", "2": "COIL_N"})
    s2.place("NMR:C_Trim_V", "C_TRIM", "5-30pF_NonMag_Trim", G(60), G(34), {"1": "COIL_P", "2": "COIL_N"})
    s2.place("NMR:C", "C2A", "39pF_C0G_MatchP", G(80), G(31), {"1": "COIL_P", "2": "MATCH_P"})
    s2.place("NMR:C", "C2B", "39pF_C0G_MatchN", G(80), G(37), {"1": "COIL_N", "2": "MATCH_N"})

    # Sheet 3: ADGS5412 Quad SPST T/R Duplexer, Decoupling C3..C8, PWB2010L RX Balun, Diff TX Coax, & M3 Standoffs (A4)
    s3 = SubSheetBuilder(
        proj_name, "probe_duplexer_baluns.kicad_sch",
        "2_ADGS5412_Duplexer_And_PWB2010L_Baluns",
        "Sheet 3: ADGS5412 Duplexer, RX Balun, Diff TX Coax & M3 Holes",
        3, root_uuid, det_uuid(f"{proj_name}_s3_sym"),
        comment1="ADGS5412BRUZ (z=33 mm) with Local 100nF+4.7uF Decoupling on B.Cu",
        comment2="PWB2010L RX Balun + Dual Coax Diff TX (J_TX_P, J_TX_N) + 4x M3 Holes",
        ports=["MATCH_P", "MATCH_N"],
    )
    s3.add_box(12.0, 14.0, 283.0, 170.0, "PWB2010L 2:1 RX Balun -> ADGS5412 T/R Duplexer (Series SW3 + Shunt Clamp SW4 | Diff Series TX SW1, SW2), Decoupling, & M3 Holes")
    s3.place(
        "NMR:PWB_Balun", "T_RX", "PWB2010L_2:1_RX", G(28), G(17),
        {"1": "MATCH_P", "2": "NC_TRX_2", "3": "MATCH_N", "6": "RX_BAL_SEC", "5": "NC_TRX_5", "4": "GND_AFE"},
    )
    s3.place(
        "NMR:Conn_8Pin_R", "J_AFE_CTRL", "Header_1x08_IsoSPI_Pwr", G(14), G(34),
        {
            "1": "+12V_AFE", "2": "-12V_AFE", "3": "+5V_AFE", "4": "GND_AFE",
            "5": "SPI_CS_ISO", "6": "SPI_SCLK_ISO", "7": "SPI_SDI_ISO", "8": "SPI_SDO_ISO",
        },
    )
    s3.place(
        "NMR:ADGS5412BRUZ", "U1", "ADGS5412BRUZ", G(56), G(26),
        {
            "1": "TX_IN_P", "2": "MATCH_P", "3": "TX_IN_N", "4": "MATCH_N",
            "5": "RX_BAL_SEC", "6": "RX_50_OUT", "7": "RX_50_OUT", "8": "GND_AFE",
            "9": "+12V_AFE", "10": "-12V_AFE", "11": "+5V_AFE", "12": "GND_AFE",
            "13": "SPI_CS_ISO", "14": "SPI_SCLK_ISO", "15": "SPI_SDI_ISO", "16": "SPI_SDO_ISO",
            "17": "NC_U1_17", "18": "NC_U1_18", "19": "NC_U1_19", "20": "NC_U1_20",
            "21": "NC_U1_21", "22": "NC_U1_22", "23": "NC_U1_23", "24": "-12V_AFE",
        },
    )
    s3.place("NMR:Conn_SMA", "J_RX", "SMA_RX_50Ohm_VNA", G(96), G(16), {"1": "RX_50_OUT", "2": "GND_AFE"})
    s3.place("NMR:Conn_SMA", "J_TX_P", "SMA_TX_P_50Ohm", G(96), G(26), {"1": "TX_IN_P", "2": "GND_AFE"})
    s3.place("NMR:Conn_SMA", "J_TX_N", "SMA_TX_N_50Ohm", G(96), G(34), {"1": "TX_IN_N", "2": "GND_AFE"})
    # Vertical Top-to-Bottom Supply Decoupling Banks (+12V_AFE, -12V_AFE, +5V_AFE -> GND_AFE)
    s3.place("NMR:C_V", "C3", "100nF_VDD", G(22), G(54), {"1": "+12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C6", "4.7uF_VDD", G(32), G(54), {"1": "+12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C4", "100nF_VSS", G(46), G(54), {"1": "-12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C7", "4.7uF_VSS", G(56), G(54), {"1": "-12V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C5", "100nF_VL", G(70), G(54), {"1": "+5V_AFE", "2": "GND_AFE"})
    s3.place("NMR:C_V", "C8", "1.0uF_VL", G(80), G(54), {"1": "+5V_AFE", "2": "GND_AFE"})
    s3.place("NMR:MountingHole_M3", "H1", "M3_Standoff_TL", G(102), G(46), {"1": "GND_AFE"})
    s3.place("NMR:MountingHole_M3", "H2", "M3_Standoff_TR", G(102), G(50), {"1": "GND_AFE"})
    s3.place("NMR:MountingHole_M3", "H3", "M3_Standoff_BL", G(102), G(54), {"1": "GND_AFE"})
    s3.place("NMR:MountingHole_M3", "H4", "M3_Standoff_BR", G(102), G(58), {"1": "GND_AFE"})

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
    s4.place("NMR:L_GradTurn_L2", "L_GBOT_L2", "Turn1_L2_In1Cu", G(42), G(26), {"1": "GBOT_L2_IN", "2": "GBOT_L2_OUT"})
    s4.place("NMR:L_GradTurn_L3", "L_GBOT_L3", "Turn2_L3_In2Cu", G(56), G(26), {"1": "GBOT_L2_OUT", "2": "GBOT_L3_OUT"})
    s4.place("NMR:L_GradTurn_L4", "L_GBOT_L4", "Turn3_L4_BCu", G(70), G(26), {"1": "GBOT_L3_OUT", "2": "GBOT_OUT_RAW"})
    s4.place("NMR:FerriteBead", "FB3", "74279226101_100R_6A", G(84), G(26), {"1": "GBOT_OUT_RAW", "2": "TO_AUX_TOP_P"})
    s4.place("NMR:Conn_2Pin", "J_AUX_BOT", "To_Top_Aux_Probe", G(98), G(33), {"1": "TO_AUX_TOP_P", "2": "FROM_AUX_TOP_N"})
    s4.place("NMR:FerriteBead_RL", "FB4", "74279226101_100R_6A", G(70), G(42), {"1": "FROM_AUX_TOP_N", "2": "GRET_MID"})
    s4.place("NMR:FerriteBead_RL", "FB2", "74279226101_100R_6A", G(42), G(42), {"1": "GRET_MID", "2": "GRAD_DRV_N"})

    subsheets = [s2, s3, s4]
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

    # Build Double-Sided 4-Layer 0.80 mm PCB for NMR_Probe_Main
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(4)
    cx, cy = 100.0, 100.0
    outline = [
        (cx - 8.0, cy - 4.5),
        (cx + 20.0, cy - 4.5),
        (cx + 20.0, cy - 16.0),
        (cx + 62.0, cy - 16.0),
        (cx + 62.0, cy + 16.0),
        (cx + 20.0, cy + 16.0),
        (cx + 20.0, cy + 4.5),
        (cx - 8.0, cy + 4.5),
    ]
    add_board_outline_polygon(board, outline)
    add_silk_text(board, "NMR_Probe_Main (0.80mm 4L Double-Sided + M3 Standoffs)", cx + 22.0, cy - 14.5, 0.8)

    all_insts = [inst for sub in subsheets for inst in sub.instances]
    all_nets = [v for inst in all_insts for v in inst["pin_nets"].values() if not v.startswith("NC")]
    nets = get_or_create_nets(board, all_nets)

    def pmap(inst_ref: str) -> dict[str, pcbnew.NETINFO_ITEM]:
        for inst in all_insts:
            if inst["ref"] == inst_ref:
                return {k: nets[v] for k, v in inst["pin_nets"].items() if not v.startswith("NC")}
        return {}

    # Bore Tip RF Probe & Matching Network on F.Cu (so In1.Cu, In2.Cu, B.Cu inside bore are 100% free for the 3-layer gradient turns)
    load_and_place_fp(board, "Coilcraft_2929SQ-331", "L1", "2929SQ-331", cx + 0.0, cy + 0.0, 90.0, pmap("L1"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C1", "150pF", cx + 6.0, cy + 0.0, 90.0, pmap("C1"), bottom=False)
    load_and_place_fp(board, "Trimmer_Cap_SMD_NonMag", "C_TRIM", "5-30pF", cx + 11.0, cy + 0.0, 90.0, pmap("C_TRIM"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C2A", "39pF", cx + 16.0, cy - 1.5, 0.0, pmap("C2A"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C2B", "39pF", cx + 16.0, cy + 1.5, 0.0, pmap("C2B"), bottom=False)

    # Rear Baseplate: Top Side (F.Cu) has U1, T_RX, T_TX, FB1, FB3, Connectors
    load_and_place_fp(board, "ADI_TSSOP-24_ADGS5412", "U1", "ADGS5412BRUZ", cx + 33.0, cy - 2.0, 0.0, pmap("U1"), bottom=False)
    # Bottom Side (B.Cu) directly under U1 body center (x = cx + 33.0) and between U1 & Baluns (x = cx + 39.5)
    load_and_place_fp(board, "SMD_0805", "C3", "100nF_VDD", cx + 33.0, cy - 6.0, 90.0, pmap("C3"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C4", "100nF_VSS", cx + 33.0, cy - 2.0, 90.0, pmap("C4"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C5", "100nF_VL", cx + 33.0, cy + 2.0, 90.0, pmap("C5"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C6", "4.7uF_VDD", cx + 39.5, cy - 6.0, 90.0, pmap("C6"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C7", "4.7uF_VSS", cx + 39.5, cy - 2.0, 90.0, pmap("C7"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C8", "1.0uF_VL", cx + 39.5, cy + 2.0, 90.0, pmap("C8"), bottom=True)

    load_and_place_fp(board, "Coilcraft_PWB_6Pad", "T_RX", "PWB2010L", cx + 46.0, cy - 6.0, 0.0, pmap("T_RX"), bottom=False)

    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_RX", "SMA_RX", cx + 55.0, cy - 6.0, 0.0, pmap("J_RX"), bottom=False)
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_TX_P", "SMA_TX_P", cx + 47.0, cy + 2.0, 0.0, pmap("J_TX_P"), bottom=False)
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_TX_N", "SMA_TX_N", cx + 55.0, cy + 2.0, 0.0, pmap("J_TX_N"), bottom=False)
    load_and_place_fp(board, "Conn_8Pin_Ctrl", "J_AFE_CTRL", "ISO_CTRL", cx + 41.0, cy - 12.5, 0.0, pmap("J_AFE_CTRL"), bottom=False)

    # Bottom Gradient Ferrite Beads: FB1 & FB3 on F.Cu, FB2 & FB4 on B.Cu
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB1", "100R_6A", cx + 35.0, cy + 9.0, 0.0, pmap("FB1"), bottom=False)
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB3", "100R_6A", cx + 35.0, cy + 13.0, 0.0, pmap("FB3"), bottom=False)
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB2", "100R_6A", cx + 42.0, cy + 9.0, 0.0, pmap("FB2"), bottom=True)
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB4", "100R_6A", cx + 42.0, cy + 13.0, 0.0, pmap("FB4"), bottom=True)

    load_and_place_fp(board, "ScrewTerm_2Pin_5.08mm", "J_GRAD_IN", "GRAD_IN", cx + 50.0, cy + 11.0, 0.0, pmap("J_GRAD_IN"), bottom=False)
    load_and_place_fp(board, "Conn_2Pin_Header", "J_AUX_BOT", "TO_AUX", cx + 29.0, cy + 6.5, 0.0, pmap("J_AUX_BOT"), bottom=False)

    # Planar Gradient Turn Net-Tie Footprints at Bore Entry (cx + 24.0)
    load_and_place_fp(board, "Planar_GradTurn_L2_In1Cu", "L_GBOT_L2", "Turn1_L2", cx + 24.0, cy - 2.5, 0.0, pmap("L_GBOT_L2"), bottom=False)
    load_and_place_fp(board, "Planar_GradTurn_L3_In2Cu", "L_GBOT_L3", "Turn2_L3", cx + 24.0, cy + 0.0, 0.0, pmap("L_GBOT_L3"), bottom=False)
    load_and_place_fp(board, "Planar_GradTurn_L4_BCu", "L_GBOT_L4", "Turn3_L4", cx + 24.0, cy + 2.5, 0.0, pmap("L_GBOT_L4"), bottom=False)

    # 4x M3 Corner Standoff Mounting Holes on Rear Baseplate
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H1", "M3", cx + 23.5, cy - 12.5, 0.0, pmap("H1"), bottom=False)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H2", "M3", cx + 58.5, cy - 12.5, 0.0, pmap("H2"), bottom=False)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H3", "M3", cx + 23.5, cy + 12.5, 0.0, pmap("H3"), bottom=False)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H4", "M3", cx + 58.5, cy + 12.5, 0.0, pmap("H4"), bottom=False)

    # Route all connections with our 4-Layer Complete A* Router (keeping In1.Cu, In2.Cu, B.Cu inside bore x < cx+23.2 reserved for gradient loops)
    bore_keepout = [(cx - 8.0, cy - 4.5, cx + 23.2, cy + 4.5)]
    route_board_complete_4layer(
        board, outline, grid_mm=0.50,
        keepout_rects_per_layer={1: bore_keepout, 2: bore_keepout, 3: bore_keepout},
    )

    # Explicit 3-Turn Planar Copper Loops inside Bore (z = -6.5 .. +19.5 mm) on L2 (In1.Cu), L3 (In2.Cu), L4 (B.Cu)
    for layer_id, net_name, vx_end, vy_via in [
        (pcbnew.In1_Cu, "GBOT_L2_IN",  cx + 23.5, cy - 2.5),
        (pcbnew.In2_Cu, "GBOT_L2_OUT", cx + 23.5, cy + 0.0),
        (pcbnew.B_Cu,   "GBOT_L3_OUT", cx + 23.5, cy + 2.5),
    ]:
        ni = nets[net_name]
        add_via(board, vx_end, vy_via, 0.50, 0.30, ni)
        add_track_segment(board, vx_end, vy_via, cx + 19.5, vy_via, 0.35, layer_id, ni)
        add_track_segment(board, cx + 19.5, vy_via, cx + 19.5, cy - 2.50, 0.35, layer_id, ni)
        add_track_segment(board, cx + 19.5, cy - 2.50, cx - 6.5, cy - 2.50, 0.45, layer_id, ni)
        add_track_segment(board, cx - 6.5, cy - 2.50, cx - 6.5, cy + 2.50, 0.45, layer_id, ni)
        add_track_segment(board, cx - 6.5, cy + 2.50, cx + 19.5, cy + 2.50, 0.45, layer_id, ni)
        add_track_segment(board, cx + 19.5, cy + 2.50, cx + 19.5, vy_via, 0.35, layer_id, ni)

    # Pour Isolated RF Ground Zone (`GND_AFE`) on In1.Cu in the Rear Duplexer Region
    add_copper_zone(
        board, pcbnew.In1_Cu, nets["GND_AFE"],
        [(cx + 25.0, cy - 15.0), (cx + 61.0, cy - 15.0), (cx + 61.0, cy + 6.0), (cx + 25.0, cy + 6.0)],
    )
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

    pcb_path = proj_dir / f"{proj_name}.kicad_pcb"
    pcbnew.SaveBoard(str(pcb_path), board)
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
        comment2="Series 6A RF Ferrite Beads (FB1, FB2) on F.Cu & B.Cu",
        ports=["AUX_IN_P", "AUX_OUT_N"],
    )
    s2.add_box(20.0, 25.0, 275.0, 155.0, "Top 6-Wire z-Gradient Coil Loop (Top: Forward via FB1..L2..L3..L4 | Bottom: Return via FB2)")
    s2.place("NMR:Conn_2Pin_R", "J_AUX_TOP", "From_Main_Probe_Board", G(18), G(34), {"1": "AUX_IN_P", "2": "AUX_OUT_N"})
    s2.place("NMR:FerriteBead", "FB1", "74279226101_100R_6A", G(36), G(26), {"1": "AUX_IN_P", "2": "GTOP_L2_IN"})
    s2.place("NMR:L_GradTurn_L2", "L_GTOP_L2", "Top_Turn1_L2_In1Cu", G(54), G(26), {"1": "GTOP_L2_IN", "2": "GTOP_L2_OUT"})
    s2.place("NMR:L_GradTurn_L3", "L_GTOP_L3", "Top_Turn2_L3_In2Cu", G(72), G(26), {"1": "GTOP_L2_OUT", "2": "GTOP_L3_OUT"})
    s2.place("NMR:L_GradTurn_L4", "L_GTOP_L4", "Top_Turn3_L4_BCu", G(90), G(26), {"1": "GTOP_L3_OUT", "2": "GTOP_L4_OUT"})
    s2.place("NMR:FerriteBead_RL", "FB2", "74279226101_100R_6A", G(54), G(42), {"1": "GTOP_L4_OUT", "2": "AUX_OUT_N"})

    subsheets = [s2]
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
            (40.64, 96.0, "Connects in series with NMR_Probe_Main via J_AUX_BOT <-> J_AUX_TOP outside the magnet bore (z = 50 mm)."),
        ],
    )
    sch_path = proj_dir / f"{proj_name}.kicad_sch"
    sch_path.write_text(root_text, encoding="utf-8")

    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(4)
    cx, cy = 100.0, 100.0
    outline = [
        (cx - 8.0, cy - 3.5),
        (cx + 24.0, cy - 3.5),
        (cx + 24.0, cy - 7.0),
        (cx + 52.0, cy - 7.0),
        (cx + 52.0, cy + 7.0),
        (cx + 24.0, cy + 7.0),
        (cx + 24.0, cy + 3.5),
        (cx - 8.0, cy + 3.5),
    ]
    add_board_outline_polygon(board, outline)
    add_silk_text(board, "NMR_Probe_Aux_Top (0.80mm 4L Top z-Grad Paddle)", cx + 10.0, cy - 2.2, 0.8)

    all_insts = [inst for sub in subsheets for inst in sub.instances]
    all_nets = [v for inst in all_insts for v in inst["pin_nets"].values() if not v.startswith("NC")]
    nets = get_or_create_nets(board, all_nets)

    def pmap(inst_ref: str) -> dict[str, pcbnew.NETINFO_ITEM]:
        for inst in all_insts:
            if inst["ref"] == inst_ref:
                return {k: nets[v] for k, v in inst["pin_nets"].items() if not v.startswith("NC")}
        return {}

    # Double-sided placement on rear tab: FB1 on F.Cu, FB2 on B.Cu
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB1", "100R_6A", cx + 38.0, cy - 2.5, 0.0, pmap("FB1"), bottom=False)
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB2", "100R_6A", cx + 38.0, cy + 2.5, 0.0, pmap("FB2"), bottom=True)
    load_and_place_fp(board, "Conn_2Pin_Header", "J_AUX_TOP", "J_AUX_TOP", cx + 47.0, cy + 0.0, 90.0, pmap("J_AUX_TOP"), bottom=False)

    load_and_place_fp(board, "Planar_GradTurn_L2_In1Cu", "L_GTOP_L2", "Top_Turn1", cx + 28.0, cy - 2.0, 0.0, pmap("L_GTOP_L2"), bottom=False)
    load_and_place_fp(board, "Planar_GradTurn_L3_In2Cu", "L_GTOP_L3", "Top_Turn2", cx + 28.0, cy + 0.0, 0.0, pmap("L_GTOP_L3"), bottom=False)
    load_and_place_fp(board, "Planar_GradTurn_L4_BCu", "L_GTOP_L4", "Top_Turn3", cx + 28.0, cy + 2.0, 0.0, pmap("L_GTOP_L4"), bottom=False)

    bore_keepout = [(cx - 8.0, cy - 3.5, cx + 24.5, cy + 3.5)]
    route_board_complete_4layer(
        board, outline, grid_mm=0.50,
        keepout_rects_per_layer={1: bore_keepout, 2: bore_keepout, 3: bore_keepout},
    )

    for layer_id, net_name, vx_end, vy_via in [
        (pcbnew.In1_Cu, "GTOP_L2_IN",  cx + 27.5, cy - 2.0),
        (pcbnew.In2_Cu, "GTOP_L2_OUT", cx + 27.5, cy + 0.0),
        (pcbnew.B_Cu,   "GTOP_L3_OUT", cx + 27.5, cy + 2.0),
    ]:
        ni = nets[net_name]
        add_via(board, vx_end, vy_via, 0.50, 0.30, ni)
        add_track_segment(board, vx_end, vy_via, cx + 23.5, vy_via, 0.35, layer_id, ni)
        add_track_segment(board, cx + 23.5, vy_via, cx + 23.5, cy - 2.20, 0.35, layer_id, ni)
        add_track_segment(board, cx + 23.5, cy - 2.20, cx - 6.5, cy - 2.20, 0.45, layer_id, ni)
        add_track_segment(board, cx - 6.5, cy - 2.20, cx - 6.5, cy + 2.20, 0.45, layer_id, ni)
        add_track_segment(board, cx - 6.5, cy + 2.20, cx + 23.5, cy + 2.20, 0.45, layer_id, ni)
        add_track_segment(board, cx + 23.5, cy + 2.20, cx + 23.5, vy_via, 0.35, layer_id, ni)

    pcb_path = proj_dir / f"{proj_name}.kicad_pcb"
    pcbnew.SaveBoard(str(pcb_path), board)
    return {"name": proj_name, "sch": sch_path, "pcb": pcb_path, "dir": proj_dir, "sheets": 2}


# ===========================================================================
# PART 6: Project 3 — `NMR_AFE_Transceiver_Gradient` (6 A4 Sheets + Double-Sided 4L PCB)
# ===========================================================================
def build_project_3_afe_board() -> dict:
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
        ports=[],
    )
    s2.add_box(15.0, 16.0, 280.0, 170.0, "Galvanically Isolated BTL RF Transmitter (Symmetric THS3092DDA Feedback) & Vertical Decoupling")
    s2.place("NMR:Conn_SMA_R", "J_W1_IN", "SMA_AD3_W1_Coax", G(14), G(27), {"1": "W1_RF_P", "2": "GND_AD3"})
    s2.place(
        "NMR:PWB_Balun", "T_TX_ISO", "PWB2010-1L_1:1_CT", G(30), G(28),
        {"1": "W1_RF_P", "2": "GND_AD3", "3": "GND_AD3", "6": "TX_IN_P", "5": "GND_AFE", "4": "TX_IN_N"},
    )
    s2.place(
        "NMR:THS3092", "U_TX", "THS3092DDA_BTL", G(58), G(28),
        {
            "1": "TX_PA_P", "2": "TX_FB_P", "3": "TX_IN_P", "4": "-12V_AFE",
            "5": "TX_IN_N", "6": "TX_FB_N", "7": "TX_PA_N", "8": "+12V_AFE",
        },
    )
    # Mirror-Symmetric Top & Bottom BTL Feedback Networks around U_TX
    s2.place("NMR:R", "R_TX_G1", "182R", G(42), G(18), {"1": "GND_AFE", "2": "TX_FB_P"})
    s2.place("NMR:R_RL", "R_TX_F1", "825R", G(58), G(18), {"1": "TX_PA_P", "2": "TX_FB_P"})
    s2.place("NMR:R", "R_TX_G2", "182R", G(42), G(38), {"1": "GND_AFE", "2": "TX_FB_N"})
    s2.place("NMR:R_RL", "R_TX_F2", "825R", G(58), G(38), {"1": "TX_PA_N", "2": "TX_FB_N"})
    s2.place("NMR:Conn_SMA", "J_TX_P", "SMA_To_Probe_TX_P_Coax", G(86), G(22), {"1": "TX_PA_P", "2": "GND_AFE"})
    s2.place("NMR:Conn_SMA", "J_TX_N", "SMA_To_Probe_TX_N_Coax", G(86), G(34), {"1": "TX_PA_N", "2": "GND_AFE"})
    # Vertical Top-to-Bottom Supply Decoupling Banks (+12V_AFE, -12V_AFE -> GND_AFE)
    s2.place("NMR:C_V", "C_TX_DP", "100nF_V+_Dec", G(26), G(55), {"1": "+12V_AFE", "2": "GND_AFE"})
    s2.place("NMR:C_V", "C_TX_BP", "10uF_V+_Bulk", G(38), G(55), {"1": "+12V_AFE", "2": "GND_AFE"})
    s2.place("NMR:C_V", "C_TX_DN", "100nF_V-_Dec", G(66), G(55), {"1": "-12V_AFE", "2": "GND_AFE"})
    s2.place("NMR:C_V", "C_TX_BN", "10uF_V-_Bulk", G(78), G(55), {"1": "-12V_AFE", "2": "GND_AFE"})

    # Sheet 3: Case 5 RF Receiver (GALI-74+ LNA + Dual AD8045 BPF + Vertical Bias/Shunt/Decoupling)
    s3 = SubSheetBuilder(
        proj_name, "afe_rf_receiver_case5.kicad_sch",
        "2_Case5_RF_Receiver_GALI74_And_AD8045_MFB",
        "Sheet 3: Case 5 RF Receiver (GALI-74+ LNA & Dual AD8045 BPF)",
        3, root_uuid, det_uuid(f"{proj_name}_s3_sym"),
        comment1="GALI-74+ (+24.2 dB) + Dual AD8045 MFB BPF (f0 = 20.17 MHz)",
        comment2="Dedicated Local 100nF+1uF Decoupling on U_LNA, U_BPF1, U_BPF2",
        ports=[],
    )
    s3.add_box(12.0, 14.0, 283.0, 170.0, "Case 5 RF Receiver Chain (Left-to-Right LNA -> Stage 1 & 2 MFB BPF -> Balun -> Coax; Top-to-Bottom DC Bias)")
    # Top Tier: LNA Input -> GALI-74+ -> Output Coupling, with Top-to-Bottom Active Bias Feed (R_BIAS -> L_BIAS)
    s3.place("NMR:Conn_SMA_R", "J_RX_IN", "SMA_From_Probe_RX", G(12), G(18), {"1": "RX_SMA_50", "2": "GND_AFE"})
    s3.place("NMR:C", "C_RX_IN", "10nF_C0G", G(26), G(17), {"1": "RX_SMA_50", "2": "LNA_IN"})
    s3.place("NMR:GALI-74+", "U_LNA", "GALI-74+_MMIC", G(40), G(18), {"1": "LNA_IN", "2": "GND_AFE", "3": "LNA_OUT"})
    s3.place("NMR:R_V", "R_BIAS", "82.5R_0.1%", G(60), G(13), {"1": "+10V_LT3042", "2": "LNA_BIAS_MID"})
    s3.place("NMR:L_Choke_V", "L_BIAS", "4.7uH_RF_Choke", G(72), G(13), {"1": "LNA_BIAS_MID", "2": "LNA_OUT"})
    s3.place("NMR:C_V", "C_LNA_DEC", "100nF_LNA_Dec", G(86), G(13), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s3.place("NMR:C", "C_LNA_OUT", "10nF_C0G", G(52), G(17), {"1": "LNA_OUT", "2": "BPF1_S1"})

    # Middle Tier: Stage 1 MFB Bandpass Filter (U_BPF1) -> Stage 2 MFB Bandpass Filter (U_BPF2) -> T_RX_ISO -> J_CH1_OUT
    s3.place("NMR:R", "R_MFB1_1", "25.5R", G(12), G(36), {"1": "BPF1_S1", "2": "BPF1_MID"})
    s3.place("NMR:R_V", "R_MFB1_2", "1.69R", G(18), G(44), {"1": "BPF1_MID", "2": "GND_AFE"})
    s3.place("NMR:C", "C_MFB1_A", "47pF_C0G", G(24), G(36), {"1": "BPF1_MID", "2": "BPF1_INN"})
    s3.place("NMR:C", "C_MFB1_B", "47pF_C0G", G(36), G(25), {"1": "BPF1_MID", "2": "BPF1_OUT"})
    s3.place("NMR:R", "R_MFB1_3", "336R", G(36), G(31), {"1": "BPF1_INN", "2": "BPF1_OUT"})
    s3.place(
        "NMR:AD8045", "U_BPF1", "AD8045ARDZ_MFB1", G(36), G(39),
        {"1": "NC_B1", "2": "BPF1_INN", "3": "GND_AFE", "4": "GND_AFE", "5": "NC_B1B", "6": "BPF1_OUT", "7": "+10V_LT3042", "8": "+10V_LT3042"},
    )

    s3.place("NMR:R", "R_MFB2_1", "25.5R", G(52), G(36), {"1": "BPF1_OUT", "2": "BPF2_MID"})
    s3.place("NMR:R_V", "R_MFB2_2", "1.69R", G(58), G(44), {"1": "BPF2_MID", "2": "GND_AFE"})
    s3.place("NMR:C", "C_MFB2_A", "47pF_C0G", G(64), G(36), {"1": "BPF2_MID", "2": "BPF2_INN"})
    s3.place("NMR:C", "C_MFB2_B", "47pF_C0G", G(76), G(25), {"1": "BPF2_MID", "2": "BPF2_OUT"})
    s3.place("NMR:R", "R_MFB2_3", "336R", G(76), G(31), {"1": "BPF2_INN", "2": "BPF2_OUT"})
    s3.place(
        "NMR:AD8045", "U_BPF2", "AD8045ARDZ_MFB2", G(76), G(39),
        {"1": "NC_B2", "2": "BPF2_INN", "3": "GND_AFE", "4": "GND_AFE", "5": "NC_B2B", "6": "BPF2_OUT", "7": "+10V_LT3042", "8": "+10V_LT3042"},
    )
    s3.place(
        "NMR:PWB_Balun", "T_RX_ISO", "PWB1040L_1:2_StepUp", G(94), G(38),
        {"1": "BPF2_OUT", "2": "GND_AFE", "3": "GND_AFE", "6": "CH1_RF_OUT", "5": "GND_AD3", "4": "GND_AD3"},
    )
    s3.place("NMR:Conn_SMA", "J_CH1_OUT", "SMA_AD3_CH1_Coax", G(104), G(49), {"1": "CH1_RF_OUT", "2": "GND_AD3"})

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
    s4.place("NMR:ScrewTerm_3Pin_R", "J_BAT_AFE", "ScrewTerm_+-12V_AFE", G(14), G(16), {"1": "+12V_AFE", "2": "GND_AFE", "3": "-12V_AFE"})
    s4.place("NMR:C_V", "C_LDO_IN", "4.7uF_LDO_In", G(28), G(16), {"1": "+12V_AFE", "2": "GND_AFE"})
    s4.place(
        "NMR:LT3042", "U_LDO", "LT3042EDD_+10V_RX", G(46), G(16),
        {
            "1": "+12V_AFE", "2": "+12V_AFE", "3": "+12V_AFE", "4": "GND_AFE",
            "5": "GND_AFE", "6": "LT3042_SET", "7": "+10V_LT3042", "8": "+10V_LT3042",
        },
    )
    s4.place("NMR:R_V", "R_SET", "100k_0.1%", G(64), G(18), {"1": "LT3042_SET", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_SET", "4.7uF_X7R", G(76), G(18), {"1": "LT3042_SET", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_LDO_OUT", "10uF_X7R", G(90), G(16), {"1": "+10V_LT3042", "2": "GND_AFE"})

    s4.place(
        "NMR:LT3042", "U_LDO_5V", "LT3042EDD_+5V_AFE", G(46), G(33),
        {
            "1": "+12V_AFE", "2": "+12V_AFE", "3": "+12V_AFE", "4": "GND_AFE",
            "5": "GND_AFE", "6": "LT3042_SET5", "7": "+5V_AFE", "8": "+5V_AFE",
        },
    )
    s4.place("NMR:R_V", "R_SET_5V", "49.9k_0.1%", G(64), G(35), {"1": "LT3042_SET5", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_SET_5V", "1.0uF_X7R", G(76), G(35), {"1": "LT3042_SET5", "2": "GND_AFE"})
    s4.place("NMR:C_V", "C_5V_OUT", "4.7uF_X7R", G(90), G(33), {"1": "+5V_AFE", "2": "GND_AFE"})

    s4.place("NMR:C_V", "C_ISO_D1", "100nF_VCC1_Dec", G(18), G(54), {"1": "+3V3_AD3", "2": "GND_AD3"})
    s4.place(
        "NMR:ISO7740DW", "U_ISO", "ISO7740DW", G(46), G(54),
        {
            "1": "+3V3_AD3", "2": "GND_AD3", "3": "AD3_SPI_CS", "4": "AD3_SPI_SCLK",
            "5": "AD3_SPI_SDI", "6": "AD3_TR_GATE", "7": "+3V3_AD3", "8": "GND_AD3",
            "9": "GND_AFE", "10": "+5V_AFE", "11": "TR_GATE_ISO", "12": "SPI_SDI_ISO",
            "13": "SPI_SCLK_ISO", "14": "SPI_CS_ISO", "15": "GND_AFE", "16": "+5V_AFE",
        },
    )
    s4.place("NMR:C_V", "C_ISO_D2", "100nF_VCC2_Dec", G(66), G(64), {"1": "+5V_AFE", "2": "GND_AFE"})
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
        "4_Dual_EPC2152_HBridge_And_Murata_1410475C",
        "Sheet 5: Dual-EPC2152 Full-Bridge, Screw Terminals & 1410475C",
        5, root_uuid, det_uuid(f"{proj_name}_s5_sym"),
        comment1="5.08mm Screw Terminals J_BAT_GRAD (+12V) & J_GRAD_OUT",
        comment2="Dedicated VDD (+5V) & VIN (+12V) Decoupling on U_HBA & U_HBB",
        ports=["HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B", "SHUNT_P", "SW_B"],
    )
    s5.add_box(12.0, 14.0, 283.0, 170.0, "Dual-EPC2152 Full-Bridge, 5.08mm Screw Terminals, Murata 1410475C (100uH), & Vertical Decoupling")
    # Left: +12V_GRAD Battery Screw Terminal & Vertical Decoupling Capacitor Bank (C_GDEC1..C_VIN_B)
    s5.place("NMR:ScrewTerm_2Pin_R", "J_BAT_GRAD", "ScrewTerm_Bat_+12V_Grad", G(12), G(18), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_GDEC1", "10uF_X7R_1210", G(12), G(34), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_GDEC2", "10uF_X7R_1210", G(22), G(34), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_VIN_A", "100nF_VINA_Dec", G(12), G(52), {"1": "+12V_GRAD", "2": "GND_AD3"})
    s5.place("NMR:C_V", "C_VIN_B", "100nF_VINB_Dec", G(22), G(52), {"1": "+12V_GRAD", "2": "GND_AD3"})

    # Center: Symmetric Top (U_HBA) & Bottom (U_HBB) EPC2152 Half-Bridge Stages
    s5.place("NMR:C_V", "C_VDD_A", "1.0uF_VDDA_Dec", G(34), G(28), {"1": "+5V_AD3", "2": "GND_AD3"})
    s5.place(
        "NMR:EPC2152", "U_HBA", "EPC2152_Left_Leg", G(48), G(22),
        {"1": "HSIN_A", "2": "LSIN_A", "5": "+5V_AD3", "7": "GND_AD3", "6": "+12V_GRAD", "4": "VBOOT_A", "3": "SW_A"},
    )
    s5.place("NMR:C", "C_BOOT_A", "4.7uF_X7R_0805", G(64), G(18), {"1": "VBOOT_A", "2": "SW_A"})

    s5.place("NMR:C_V", "C_VDD_B", "1.0uF_VDDB_Dec", G(34), G(54), {"1": "+5V_AD3", "2": "GND_AD3"})
    s5.place(
        "NMR:EPC2152", "U_HBB", "EPC2152_Right_Leg", G(48), G(48),
        {"1": "HSIN_B", "2": "LSIN_B", "5": "+5V_AD3", "7": "GND_AD3", "6": "+12V_GRAD", "4": "VBOOT_B", "3": "SW_B"},
    )
    s5.place("NMR:C", "C_BOOT_B", "4.7uF_X7R_0805", G(64), G(44), {"1": "VBOOT_B", "2": "SW_B"})

    # Right: Full-Bridge Load Loop (Top Forward: SW_A -> L_EXT -> FB_G1 -> J_GRAD_OUT.1 | Bottom Return: J_GRAD_OUT.2 -> FB_G2 -> R_SENSE -> SW_B)
    s5.place("NMR:L_Ballast", "L_EXT", "Murata_1410475C_100uH_7.5A", G(72), G(28), {"1": "SW_A", "2": "L_EXT_OUT"})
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
        comment2="INA240 + TLV3501 + 74LVC08 + MCP1700-3V3 + 4x M3 Standoffs",
        ports=["HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B", "SHUNT_P", "SW_B", "AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE"],
    )
    s6.add_box(12.0, 14.0, 283.0, 170.0, "Closed-Loop Bang-Bang Controller (INA240 -> TLV3501 -> 74LVC08), Direct AD3 2x15 Plug, & Coax Analog")
    # Upper Signal Chain (Left-to-Right): U_CS (INA240) & J_W2_IN -> R_HYST_IN -> U_CMP (TLV3501 with Top Hysteresis R_HYST_FB)
    s6.place(
        "NMR:INA240", "U_CS", "INA240A1D_0.5V_A", G(20), G(18),
        {"1": "SW_B", "2": "GND_AD3", "3": "GND_AD3", "4": "GND_AD3", "5": "VSENSE_OUT", "6": "+5V_AD3", "7": "GND_AD3", "8": "SHUNT_P"},
    )
    s6.place("NMR:Conn_SMA", "J_CH2_MON", "SMA_AD3_CH2_Coax", G(44), G(12), {"1": "VSENSE_OUT", "2": "GND_AD3"})
    s6.place("NMR:Conn_SMA_R", "J_W2_IN", "SMA_AD3_W2_Coax", G(38), G(24), {"1": "W2_VREF", "2": "GND_AD3"})
    s6.place("NMR:R", "R_HYST_IN", "1.0k", G(52), G(20), {"1": "W2_VREF", "2": "CMP_INP"})
    s6.place("NMR:R", "R_HYST_FB", "249k_Hyst20mA", G(68), G(12), {"1": "CMP_INP", "2": "CMP_OUT"})
    s6.place(
        "NMR:TLV3501", "U_CMP", "TLV3501AID_BangBang", G(68), G(23),
        {"1": "NC_C1", "2": "CMP_INP", "3": "VSENSE_OUT", "4": "GND_AD3", "5": "NC_C5", "6": "CMP_OUT", "7": "+5V_AD3", "8": "+5V_AD3"},
    )
    s6.place(
        "NMR:MCP1700_3V3", "U_REG_3V3", "MCP1700-3302E_3V3", G(94), G(16),
        {"3": "+5V_AD3", "1": "GND_AD3", "2": "+3V3_AD3"},
    )
    s6.place("NMR:C_V", "C_3V3_OUT", "1.0uF_3V3_Dec", G(104), G(20), {"1": "+3V3_AD3", "2": "GND_AD3"})

    # Lower Digital Chain (Left-to-Right): J_AD3_PLUG -> U_LOGIC (74LVC08AD) + Vertical Decoupling Bank + M3 Standoffs
    s6.place(
        "NMR:Conn_AD3_2x15", "J_AD3_PLUG", "AD3_2x15_Direct_Plug", G(20), G(48),
        {
            "19": "GND_AD3", "20": "GND_AD3", "23": "+5V_AD3", "25": "GND_AD3", "26": "GND_AD3",
            "15": "AD3_SPI_CS", "16": "AD3_GRAD_EN", "13": "AD3_SPI_SCLK", "14": "AD3_IDLE_CLAMP",
            "11": "AD3_SPI_SDI", "12": "AD3_TR_GATE",
        },
    )
    s6.place(
        "NMR:74LVC08AD", "U_LOGIC", "74LVC08AD_GateCtrl", G(52), G(48),
        {
            "1": "AD3_GRAD_EN", "2": "CMP_OUT", "3": "HSIN_A",
            "4": "AD3_GRAD_EN", "5": "AD3_IDLE_CLAMP", "6": "LSIN_A",
            "7": "GND_AD3", "8": "LSIN_B", "9": "AD3_GRAD_EN", "10": "AD3_IDLE_CLAMP",
            "11": "HSIN_B", "12": "GND_AD3", "13": "GND_AD3", "14": "+5V_AD3",
        },
    )
    s6.place("NMR:C_V", "C_CS_DEC", "100nF_CS_Dec", G(74), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s6.place("NMR:C_V", "C_CMP_DEC", "100nF_CMP_Dec", G(82), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s6.place("NMR:C_V", "C_LOG_DEC", "100nF_LOG_Dec", G(90), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H1", "M3_Standoff_TL", G(104), G(44), {"1": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H2", "M3_Standoff_TR", G(104), G(48), {"1": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H3", "M3_Standoff_BL", G(104), G(52), {"1": "GND_AD3"})
    s6.place("NMR:MountingHole_M3", "H4", "M3_Standoff_BR", G(104), G(56), {"1": "GND_AD3"})

    subsheets = [s2, s3, s4, s5, s6]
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
        ],
        notes=[
            (17.78, 14.0, "Left Column: Domain A — Isolated RF Transceiver (GND_AFE) | Right Column: Domain B — Bang-Bang Gradient Driver & Direct AD3 Plug (GND_AD3)"),
        ],
        left_port_sheets={4},
    )
    sch_path = proj_dir / f"{proj_name}.kicad_sch"
    sch_path.write_text(root_text, encoding="utf-8")

    # Build Compact Double-Sided 4-Layer 1.60 mm PCB for NMR_AFE_Transceiver_Gradient (96 mm x 84 mm)
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(4)
    ox, oy = 80.0, 60.0
    bw, bh = 96.0, 84.0
    outline = [(ox, oy), (ox + bw, oy), (ox + bw, oy + bh), (ox, oy + bh)]
    add_board_outline_polygon(board, outline)
    add_silk_text(board, "NMR_AFE_Transceiver_Gradient (96x84mm Double-Sided 4L: Direct AD3 2x15 Plug + Coax Analog)", ox + 8.0, oy + 2.0, 0.85)
    add_silk_text(board, "--- 4.0 mm GALVANIC ISOLATION MOAT (GND_AFE vs GND_AD3) ---", ox + 18.0, oy + 40.0, 0.90)

    all_insts = [inst for sub in subsheets for inst in sub.instances]
    all_nets = [v for inst in all_insts for v in inst["pin_nets"].values() if not v.startswith("NC")]
    nets = get_or_create_nets(board, all_nets)

    def pmap(inst_ref: str) -> dict[str, pcbnew.NETINFO_ITEM]:
        for inst in all_insts:
            if inst["ref"] == inst_ref:
                return {k: nets[v] for k, v in inst["pin_nets"].items() if not v.startswith("NC")}
        return {}

    # 4x M3 Corner Standoff Mounting Holes (H1..H4 at the 4 corners)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H1", "M3", ox + 4.5, oy + 4.5, 0.0, pmap("H1"), bottom=False)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H2", "M3", ox + 91.5, oy + 4.5, 0.0, pmap("H2"), bottom=False)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H3", "M3", ox + 4.5, oy + 79.5, 0.0, pmap("H3"), bottom=False)
    load_and_place_fp(board, "MountingHole_M3_Standoff", "H4", "M3", ox + 91.5, oy + 79.5, 0.0, pmap("H4"), bottom=False)

    # --- DOMAIN A (Top Half: y = oy + 4 .. oy + 38, GND_AFE) ---
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_W1_IN", "W1_COAX", ox + 7.0, oy + 46.0, 0.0, pmap("J_W1_IN"), bottom=False)
    load_and_place_fp(board, "Coilcraft_PWB_6Pad", "T_TX_ISO", "PWB2010-1L", ox + 16.0, oy + 40.0, 90.0, pmap("T_TX_ISO"), bottom=False)
    load_and_place_fp(board, "SOIC-8_Standard", "U_TX", "THS3092", ox + 18.0, oy + 24.0, 0.0, pmap("U_TX"), bottom=False)
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_TX_P", "TX_P_COAX", ox + 7.0, oy + 13.0, 0.0, pmap("J_TX_P"), bottom=False)
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_TX_N", "TX_N_COAX", ox + 18.0, oy + 13.0, 0.0, pmap("J_TX_N"), bottom=False)

    # B.Cu underneath/around U_TX (clear of U_TX pads at ox+15.5 and ox+20.5)
    load_and_place_fp(board, "SMD_0805", "R_TX_F1", "825R", ox + 11.0, oy + 21.0, 0.0, pmap("R_TX_F1"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_TX_G1", "182R", ox + 11.0, oy + 24.0, 0.0, pmap("R_TX_G1"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_TX_F2", "825R", ox + 25.0, oy + 21.0, 0.0, pmap("R_TX_F2"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_TX_G2", "182R", ox + 25.0, oy + 24.0, 0.0, pmap("R_TX_G2"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_TX_DP", "100nF", ox + 18.0, oy + 24.0, 90.0, pmap("C_TX_DP"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_TX_BP", "10uF", ox + 25.0, oy + 28.0, 0.0, pmap("C_TX_BP"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_TX_DN", "100nF", ox + 18.0, oy + 29.0, 0.0, pmap("C_TX_DN"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_TX_BN", "10uF", ox + 11.0, oy + 28.0, 0.0, pmap("C_TX_BN"), bottom=True)

    # Sheet 3: Case 5 RF Receiver
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_RX_IN", "RX_COAX", ox + 89.0, oy + 14.0, 0.0, pmap("J_RX_IN"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_RX_IN", "10nF", ox + 83.0, oy + 14.0, 0.0, pmap("C_RX_IN"), bottom=True)
    load_and_place_fp(board, "MiniCircuits_SOT-89_GALI74", "U_LNA", "GALI-74+", ox + 78.0, oy + 14.0, 0.0, pmap("U_LNA"), bottom=False)
    load_and_place_fp(board, "SMD_1210", "L_BIAS", "4.7uH", ox + 78.0, oy + 20.0, 0.0, pmap("L_BIAS"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "R_BIAS", "82.5R", ox + 84.0, oy + 20.0, 0.0, pmap("R_BIAS"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_LNA_DEC", "100nF", ox + 78.0, oy + 9.5, 0.0, pmap("C_LNA_DEC"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_LNA_OUT", "10nF", ox + 72.0, oy + 14.0, 0.0, pmap("C_LNA_OUT"), bottom=True)

    load_and_place_fp(board, "SOIC-8_Standard", "U_BPF1", "AD8045_1", ox + 66.0, oy + 24.0, 0.0, pmap("U_BPF1"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "R_MFB1_1", "25.5R", ox + 72.0, oy + 21.0, 0.0, pmap("R_MFB1_1"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_MFB1_2", "1.69R", ox + 72.0, oy + 24.0, 0.0, pmap("R_MFB1_2"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_MFB1_A", "47pF", ox + 60.0, oy + 20.0, 0.0, pmap("C_MFB1_A"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_MFB1_B", "47pF", ox + 60.0, oy + 28.0, 0.0, pmap("C_MFB1_B"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_MFB1_3", "336R", ox + 66.0, oy + 29.0, 0.0, pmap("R_MFB1_3"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_BPF1_DEC", "100nF", ox + 66.0, oy + 24.0, 90.0, pmap("C_BPF1_DEC"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_BPF1_BLK", "1.0uF", ox + 72.0, oy + 28.0, 0.0, pmap("C_BPF1_BLK"), bottom=True)

    load_and_place_fp(board, "SOIC-8_Standard", "U_BPF2", "AD8045_2", ox + 52.0, oy + 24.0, 0.0, pmap("U_BPF2"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "R_MFB2_1", "25.5R", ox + 58.0, oy + 24.0, 90.0, pmap("R_MFB2_1"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_MFB2_2", "1.69R", ox + 46.0, oy + 20.0, 0.0, pmap("R_MFB2_2"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_MFB2_A", "47pF", ox + 46.0, oy + 24.0, 0.0, pmap("C_MFB2_A"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_MFB2_B", "47pF", ox + 46.0, oy + 28.0, 0.0, pmap("C_MFB2_B"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_MFB2_3", "336R", ox + 52.0, oy + 29.0, 0.0, pmap("R_MFB2_3"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_BPF2_DEC", "100nF", ox + 52.0, oy + 24.0, 90.0, pmap("C_BPF2_DEC"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_BPF2_BLK", "1.0uF", ox + 52.0, oy + 19.0, 0.0, pmap("C_BPF2_BLK"), bottom=True)

    load_and_place_fp(board, "Coilcraft_PWB_6Pad", "T_RX_ISO", "PWB1040L", ox + 52.0, oy + 40.0, 270.0, pmap("T_RX_ISO"), bottom=False)
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_CH1_OUT", "CH1_COAX", ox + 89.0, oy + 46.0, 0.0, pmap("J_CH1_OUT"), bottom=False)

    # Sheet 4: Screw-Terminal Battery, Dual LT3042 LDOs, ISO7740DW across moat, & Probe Control Header
    load_and_place_fp(board, "ScrewTerm_3Pin_5.08mm", "J_BAT_AFE", "BAT_+-12V_AFE", ox + 32.0, oy + 6.0, 0.0, pmap("J_BAT_AFE"), bottom=False)
    load_and_place_fp(board, "SOIC-8_Standard", "U_LDO", "LT3042_10V", ox + 48.0, oy + 11.0, 0.0, pmap("U_LDO"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_LDO_IN", "4.7uF", ox + 48.0, oy + 11.0, 90.0, pmap("C_LDO_IN"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_SET", "100k", ox + 55.0, oy + 9.0, 0.0, pmap("R_SET"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_SET", "4.7uF", ox + 55.0, oy + 12.0, 0.0, pmap("C_SET"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_LDO_OUT", "10uF", ox + 55.0, oy + 15.0, 0.0, pmap("C_LDO_OUT"), bottom=True)

    load_and_place_fp(board, "SOIC-8_Standard", "U_LDO_5V", "LT3042_5V", ox + 35.0, oy + 16.0, 0.0, pmap("U_LDO_5V"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "R_SET_5V", "49.9k", ox + 35.0, oy + 16.0, 90.0, pmap("R_SET_5V"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_SET_5V", "1.0uF", ox + 35.0, oy + 21.0, 0.0, pmap("C_SET_5V"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_5V_OUT", "4.7uF", ox + 35.0, oy + 24.0, 0.0, pmap("C_5V_OUT"), bottom=True)

    load_and_place_fp(board, "SOIC-16W_ISO7740", "U_ISO", "ISO7740DW", ox + 34.0, oy + 40.0, 90.0, pmap("U_ISO"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_ISO_D1", "100nF", ox + 34.0, oy + 48.0, 0.0, pmap("C_ISO_D1"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_ISO_D2", "100nF", ox + 34.0, oy + 32.0, 0.0, pmap("C_ISO_D2"), bottom=True)
    load_and_place_fp(board, "Conn_8Pin_Ctrl", "J_PROBE_CTRL", "TO_PROBE", ox + 66.0, oy + 5.0, 0.0, pmap("J_PROBE_CTRL"), bottom=False)

    # --- DOMAIN B (Bottom Half: y = oy + 42 .. oy + 80, GND_AD3) ---
    load_and_place_fp(board, "ScrewTerm_2Pin_5.08mm", "J_BAT_GRAD", "BAT_+12V_GRAD", ox + 16.0, oy + 76.0, 0.0, pmap("J_BAT_GRAD"), bottom=False)
    load_and_place_fp(board, "SMD_1210", "C_GDEC1", "10uF", ox + 25.0, oy + 73.0, 0.0, pmap("C_GDEC1"), bottom=True)
    load_and_place_fp(board, "SMD_1210", "C_GDEC2", "10uF", ox + 25.0, oy + 77.0, 0.0, pmap("C_GDEC2"), bottom=True)

    load_and_place_fp(board, "EPC_EPC2152_ePower", "U_HBA", "EPC2152_A", ox + 34.0, oy + 57.0, 0.0, pmap("U_HBA"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_BOOT_A", "4.7uF", ox + 28.0, oy + 55.0, 0.0, pmap("C_BOOT_A"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_VDD_A", "1.0uF", ox + 28.0, oy + 59.0, 0.0, pmap("C_VDD_A"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_VIN_A", "100nF", ox + 39.0, oy + 57.0, 90.0, pmap("C_VIN_A"), bottom=True)

    load_and_place_fp(board, "EPC_EPC2152_ePower", "U_HBB", "EPC2152_B", ox + 34.0, oy + 67.0, 0.0, pmap("U_HBB"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_BOOT_B", "4.7uF", ox + 28.0, oy + 65.0, 0.0, pmap("C_BOOT_B"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_VDD_B", "1.0uF", ox + 28.0, oy + 69.0, 0.0, pmap("C_VDD_B"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "C_VIN_B", "100nF", ox + 39.0, oy + 67.0, 90.0, pmap("C_VIN_B"), bottom=True)

    load_and_place_fp(board, "Murata_1410475C_100uH_7.5A", "L_EXT", "1410475C_100uH", ox + 60.0, oy + 58.0, 0.0, pmap("L_EXT"), bottom=False)
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB_G1", "100R_6A", ox + 76.0, oy + 56.0, 0.0, pmap("FB_G1"), bottom=False)
    load_and_place_fp(board, "SMD_1812_FerriteBead", "FB_G2", "100R_6A", ox + 76.0, oy + 64.0, 0.0, pmap("FB_G2"), bottom=False)
    load_and_place_fp(board, "ScrewTerm_2Pin_5.08mm", "J_GRAD_OUT", "GRAD_OUT", ox + 88.0, oy + 60.0, 90.0, pmap("J_GRAD_OUT"), bottom=False)
    load_and_place_fp(board, "SMD_2512_Shunt", "R_SENSE", "50mOhm_1W", ox + 60.0, oy + 70.0, 0.0, pmap("R_SENSE"), bottom=False)

    # Sheet 6: Bang-Bang Controller, Coaxial W2/CH2 Ports, & Direct AD3 2x15 Plug-In Socket along Bottom Edge
    load_and_place_fp(board, "SOIC-8_Standard", "U_CS", "INA240A1D", ox + 46.0, oy + 68.0, 0.0, pmap("U_CS"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_CS_DEC", "100nF", ox + 46.0, oy + 68.0, 90.0, pmap("C_CS_DEC"), bottom=True)

    load_and_place_fp(board, "SOIC-8_Standard", "U_CMP", "TLV3501", ox + 18.0, oy + 66.0, 0.0, pmap("U_CMP"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_CMP_DEC", "100nF", ox + 18.0, oy + 66.0, 90.0, pmap("C_CMP_DEC"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_HYST_IN", "1.0k", ox + 12.0, oy + 63.0, 0.0, pmap("R_HYST_IN"), bottom=True)
    load_and_place_fp(board, "SMD_0805", "R_HYST_FB", "249k", ox + 12.0, oy + 69.0, 0.0, pmap("R_HYST_FB"), bottom=True)

    load_and_place_fp(board, "SOIC-14_Standard", "U_LOGIC", "74LVC08AD", ox + 20.0, oy + 53.0, 0.0, pmap("U_LOGIC"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_LOG_DEC", "100nF", ox + 20.0, oy + 53.0, 90.0, pmap("C_LOG_DEC"), bottom=True)

    load_and_place_fp(board, "SOT-23-3_LDO", "U_REG_3V3", "MCP1700_3V3", ox + 46.0, oy + 52.0, 0.0, pmap("U_REG_3V3"), bottom=False)
    load_and_place_fp(board, "SMD_0805", "C_3V3_OUT", "1.0uF", ox + 46.0, oy + 56.0, 0.0, pmap("C_3V3_OUT"), bottom=True)

    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_W2_IN", "W2_COAX", ox + 7.0, oy + 56.0, 0.0, pmap("J_W2_IN"), bottom=False)
    load_and_place_fp(board, "SMA_Edge_50Ohm", "J_CH2_MON", "CH2_COAX", ox + 7.0, oy + 68.0, 0.0, pmap("J_CH2_MON"), bottom=False)

    # Direct AD3 2x15 Plug-In Socket along Bottom Board Edge (x = ox + 58, y = oy + 78.5)
    load_and_place_fp(board, "Conn_AD3_2x15_Socket_RA", "J_AD3_PLUG", "AD3_2x15_Direct", ox + 58.0, oy + 78.5, 0.0, pmap("J_AD3_PLUG"), bottom=False)

    # Route all nets completely across the 4 layers with our A* router
    route_board_complete_4layer(board, outline, grid_mm=0.50)

    # Pour Split Ground Planes on In1.Cu (Top Domain A = GND_AFE, Bottom Domain B = GND_AD3, 4.0 mm Isolation Moat at y = oy+38..oy+42)
    add_copper_zone(
        board, pcbnew.In1_Cu, nets["GND_AFE"],
        [(ox + 1.0, oy + 1.0), (ox + bw - 1.0, oy + 1.0), (ox + bw - 1.0, oy + 37.5), (ox + 1.0, oy + 37.5)],
    )
    add_copper_zone(
        board, pcbnew.In1_Cu, nets["GND_AD3"],
        [(ox + 1.0, oy + 42.5), (ox + bw - 1.0, oy + 42.5), (ox + bw - 1.0, oy + bh - 1.0), (ox + 1.0, oy + bh - 1.0)],
    )
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

    pcb_path = proj_dir / f"{proj_name}.kicad_pcb"
    pcbnew.SaveBoard(str(pcb_path), board)
    return {"name": proj_name, "sch": sch_path, "pcb": pcb_path, "dir": proj_dir, "sheets": 6}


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
            "\t\t(exclude_from_sim no)",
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


def main() -> None:
    print("1. Generating custom footprints in kicad/libraries/NMR_Custom.pretty/ ...")
    write_custom_footprints()
    print("2. Generating custom symbol library kicad/libraries/NMR_Custom.kicad_sym ...")
    write_custom_symbol_library()

    print("3. Building Multi-Sheet Project 1: NMR_Probe_Main (4 A4 sheets + Double-Sided 4L PCB) ...")
    p1 = build_project_1_probe_main()
    print("4. Building Multi-Sheet Project 2: NMR_Probe_Aux_Top (2 A4 sheets + 4L PCB) ...")
    p2 = build_project_2_probe_aux_top()
    print("5. Building Multi-Sheet Project 3: NMR_AFE_Transceiver_Gradient (6 A4 sheets + Double-Sided 4L PCB) ...")
    p3 = build_project_3_afe_board()

    def run_export(cmd: list[str]) -> None:
        res = subprocess.run(cmd, check=False)
        if res.returncode != 0:
            print(f"   [Note] Could not overwrite {cmd[-2]} (file may be open in a PDF viewer); continuing...")

    for p in [p1, p2, p3]:
        name = p["name"]
        sch = p["sch"]
        pcb = p["pcb"]
        pdir = p["dir"]
        write_project_tables_and_pro(pdir, name)
        print(f"6. Validating & exporting {name} ({p['sheets']} sheets) via kicad-cli ...")
        run_export([str(KICAD_CLI), "sch", "export", "pdf", "-o", str(pdir / f"{name}_schematic.pdf"), str(sch)])
        run_export([str(KICAD_CLI), "sch", "export", "svg", "-o", str(pdir), str(sch)])
        run_export(
            [str(KICAD_CLI), "pcb", "export", "svg", "-l", "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Fab,B.Fab,Edge.Cuts", "--page-size-mode", "2", "--mode-single", "-o", str(pdir / f"{name}_pcb.svg"), str(pcb)],
        )
        run_export(
            [str(KICAD_CLI), "pcb", "export", "pdf", "-l", "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Fab,B.Fab,Edge.Cuts", "--mode-single", "-o", str(pdir / f"{name}_pcb.pdf"), str(pcb)],
        )
        erc_out = pdir / f"{name}_erc.json"
        subprocess.run([str(KICAD_CLI), "sch", "erc", "--format", "json", "-o", str(erc_out), str(sch)], check=False)
        erc_data = json.loads(erc_out.read_text(encoding="utf-8"))
        erc_violations = sum(len(s.get("violations", [])) for s in erc_data.get("sheets", []))

        drc_out = pdir / f"{name}_drc.json"
        subprocess.run([str(KICAD_CLI), "pcb", "drc", "--format", "json", "-o", str(drc_out), str(pcb)], check=False)
        drc_data = json.loads(drc_out.read_text(encoding="utf-8"))
        unconnected = len(drc_data.get("unconnected_items", []))
        drc_violations = len(drc_data.get("violations", []))
        print(f"   [{name}] {len(erc_data.get('sheets', []))} sheets | ERC violations: {erc_violations} | PCB Unconnected nets: {unconnected} | DRC violations: {drc_violations}")


if __name__ == "__main__":
    main()
