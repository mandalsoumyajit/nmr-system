"""KiCad projects for the nmr_v2 probe: the SCHEMATICS (the layout follows once they are agreed).

    "%ProgramFiles%\\KiCad\\10.0\\bin\\python.exe" generate_kicad_v2.py

The v2 probe is the v1 sandwich round the RF coil -- a main board below it, an aux board above it
turned over, joined outside the magnet by stacking headers -- grown to the gradient stack of
docs/Gradient_Set_3D.md (allocation T4).  Four projects:

* NMR_v2_Probe_Main  board 1 below the coil (4 layers): the 2929SQ coil and its balanced match,
                     retuned to f0 = 16.50 MHz; v1's duplexer, RX balun, clamp and control header;
                     the THREE gradient channels, each with four RF chokes as v1's one; the bottom
                     Gz winding; the pins to the Gx and Gy boards below; and the thermostat's
                     pass-throughs: heater power to the two films, the NTC's pair out to its
                     converter.  Heater switching and the NTC converter are on the AFE side.  The
                     three channels, the heater and the NTC leave by ONE Micro-Fit 2x5 (J_GRAD, a
                     pair per column), beside the SMAs and the control IDC on the board's rear edge
                     (results/probe_v2_interface.png).
* NMR_v2_Probe_Aux   board 1 above the coil: the top Gz winding, the three stacking headers, the
                     pins to the Gx and Gy boards above.
* NMR_v2_Grad_X/_Y   boards 2x and 2y (2 layers, about 0.2 mm): one winding and its two pins each,
                     the same design above and below the coil (Gx and Gy are unchanged by the
                     180-degree turn about the bore); their pins are soldered through the stack
                     outside the magnet, as v1's stacking header is.

v1's generator (generate_kicad_projects.py, pcbgen/) is imported, not changed, so v1's boards and
their full-build gate are untouched.  Every winding is drawn as its ELEMENTS in series
(gradients/stack_copper.py, results/gradient_copper.json): a lobe pair (NMR_v2:L_Lobe: in, out and
its centre pad, a net of its own) or a one-turn lobe (NMR_v2:L_Winding), each a net-tie footprint in
NMR_v2_Custom.pretty, so every node between elements is a net that DRC checks.  The symbols are in
kicad/libraries/NMR_v2.kicad_sym.  The v2 projects carry their own net classes and rules: the
windings' nets keep a 5 mil (0.127 mm) clearance, as the traces were cut to.

Each schematic is exported to a netlist and checked against what was placed (netlist.verify_intent),
then ERC (kicad-cli) and the sheet layout check (tools/check_schematic_layout.py) run; the counts are
written to kicad/<project>/<project>.sch_check.json.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile

os.environ["NMR_SCH_ONLY"] = "1"                     # v1's builders stop before any board
import generate_kicad_projects as gk  # noqa: E402
import afe_v2_schematic as afe  # noqa: E402

G = gk.G
F0_MHZ = 16.50
REV, DATE = "v2.0", "2026-11-01"
CHANNELS = ("Z", "X", "Y")                         # Gz on board 1 itself; Gx, Gy on boards 2x, 2y
BEAD = "74279226101_100R_6A"


# ------------------------------------------------------------------ the v2 symbol library
def add_v2_symbols() -> None:
    """NMR_v2:L_Winding: a gradient winding drawn in board copper (its footprint is generated with
    the layout from gradients/cut_stack_traces.py's traces); not a bought part."""
    w = copy.deepcopy(gk.MASTER_SYMBOLS["NMR:L_GradTurn_L2"])
    w.update({"sym_id": "NMR_v2:L_Winding", "default_val": "Winding", "default_fp": "NMR_v2_Custom:Winding_v2_Gx",
              "descr": "Gradient winding in board copper (spirals joined through vias; cut_stack_traces.py)",
              "in_bom": False})
    gk.MASTER_SYMBOLS["NMR_v2:L_Winding"] = w
    lobe = copy.deepcopy(w)
    lobe.update({"sym_id": "NMR_v2:L_Lobe", "default_val": "Lobe",
                 "descr": "Gradient lobe pair in board copper: spiral in, centre via (pin 3), spiral out",
                 "pins": list(w["pins"]) + [("3", "C", 0.0, -5.08, 90, "passive")]})
    gk.MASTER_SYMBOLS["NMR_v2:L_Lobe"] = lobe
    # the probe's gradient and thermostat interface: Micro-Fit 3.0 2x5, pins k and k + 5 one pair
    # (one column of the connector, one twisted pair of the cable), listed pair by pair
    conn = copy.deepcopy(gk.MASTER_SYMBOLS["NMR:Conn_8Pin_R"])
    order = [p for k in range(1, 6) for p in (str(k), str(k + 5))]
    conn.update({"sym_id": "NMR_v2:Conn_10Pin_R", "default_val": "Conn_10Pin",
                 "default_fp": "Connector_Molex:Molex_Micro-Fit_3.0_43045-1012_2x05_P3.00mm_Vertical",
                 "descr": "10-pin interface header, five pairs (Micro-Fit 3.0 2x5, vertical; right-facing)",
                 "pins": [(p, f"P{p}", 10.16, (4.5 - i) * 5.08, 180, "passive") for i, p in enumerate(order)],
                 "box_h": 50.8})
    gk.MASTER_SYMBOLS["NMR_v2:Conn_10Pin_R"] = conn
    afe.add_symbols()                                  # the AFE v2's controller parts and rails


def write_v2_library() -> pathlib.Path:
    """Write NMR_v2.kicad_sym with v1's writer, pointed at the v2 symbols and a scratch directory."""
    saved_syms, saved_dir = gk.MASTER_SYMBOLS, gk.LIB_DIR
    with tempfile.TemporaryDirectory() as tmp:
        gk.MASTER_SYMBOLS = {k: v for k, v in saved_syms.items() if k.startswith("NMR_v2:")}
        gk.LIB_DIR = pathlib.Path(tmp)
        try:
            gk.write_custom_symbol_library()
        finally:
            gk.MASTER_SYMBOLS, gk.LIB_DIR = saved_syms, saved_dir
        out = gk.LIB_DIR / "NMR_v2.kicad_sym"
        out.write_text((pathlib.Path(tmp) / "NMR_Custom.kicad_sym").read_text(encoding="utf-8"), encoding="utf-8")
    return out


FP_LIB = "NMR_v2_Custom"
SLOT_FP = "MountingSlot_M2_2.2x4.2_Pad"


def write_slot_footprint() -> None:
    """The main board's base holes as slots along the bore (Option C): the near-end flange alone
    locates the block along z, and the base only holds it down.  A plated pad on GND_AFE, as v1's
    round holes were."""
    d = gk.LIB_DIR / f"{FP_LIB}.pretty"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{SLOT_FP}.kicad_mod").write_text(
        f'(footprint "{SLOT_FP}"\n\t(version 20241229)\n\t(generator "pcbnew")\n\t(generator_version "10.0")\n'
        '\t(layer "F.Cu")\n\t(descr "M2 slot 2.2 x 4.2 mm along X (2 mm of travel), plated, pad 6.2 x 4.2 mm")\n'
        '\t(property "Reference" "REF**" (at 0 -3.2 0) (layer "F.SilkS")\n\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))\n\t)\n'
        f'\t(property "Value" "{SLOT_FP}" (at 0 3.2 0) (layer "F.Fab")\n\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))\n\t)\n'
        '\t(attr exclude_from_pos_files exclude_from_bom)\n'
        '\t(fp_rect (start -3.35 -2.35) (end 3.35 2.35) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))\n'
        '\t(fp_rect (start -3.35 -2.35) (end 3.35 2.35) (stroke (width 0.05) (type solid)) (fill no) (layer "B.CrtYd"))\n'
        '\t(pad "1" thru_hole oval (at 0 0) (size 6.2 4.2) (drill oval 4.2 2.2) (layers "*.Cu" "*.Mask"))\n)\n',
        encoding="ascii")


COPPER =json.loads((pathlib.Path(__file__).resolve().parent / "results" / "gradient_copper.json").read_text(encoding="ascii"))

# net classes and rules: v1's, plus the windings' (a trace and 5 mil, as stack_copper.py cut them);
# the drive, header and bead nets stay in v1's GRAD class.  First match wins.
from pcbgen import project as pj  # noqa: E402
NETCLASSES = pj.NETCLASSES + [pj.netclass("WIND", 0.25, 0.127, color="rgba(40, 170, 170, 0.800)"),
                              pj.netclass("HTR", 0.40, 0.20, color="rgba(200, 60, 160, 0.800)")]
_PATTERNS = [
    ("RF_HV", ["COIL_*"]),
    ("RF", ["MATCH_*", "TX_*", "RX_*"]),
    ("GRAD", ["G?_DRV_*", "G?_TO_AUX", "G?_FROM_AUX", "G?_RET_MID"]),
    ("WIND", ["G?B_*", "G?T_*", "GX_*", "GY_*"]),
    ("HTR", ["HTR_*"]),
    ("PWR", ["+*", "-*", "GND_*"]),
]
PATTERNS = [{"netclass": cls, "pattern": pat} for cls, pats in _PATTERNS for q in pats for pat in (q, "*/" + q)]
RULES = dict(pj.DESIGN_RULES, min_clearance=0.127)
FINE_PITCH = {"NMR_v2_Probe_Main": ["U1"]}


def tables(proj_dir: pathlib.Path, proj_name: str, nmr_lib: pathlib.Path | None = None,
           patterns: list[dict] | None = None, fine: list[str] | None = None,
           one_spoke: tuple[str, ...] = ()) -> None:
    """``nmr_lib``: the file the project's "NMR" symbols come from (v1's NMR_Custom unless the project
    needs rails v1 does not have: afe_v2_schematic.AFE_LIB).  ``patterns``, ``fine``: the project's
    own net-class patterns and fine-pitch parts (the AFE's: afe_v2_layout), else the probe boards'.  ``one_spoke``: parts whose
    pads may join a pour by one thermal spoke."""
    pj.write_project(proj_dir, proj_name, nmr_lib or gk.LIB_DIR / "NMR_Custom.kicad_sym", gk.FP_LIB_DIR, NETCLASSES,
                     patterns or PATTERNS, RULES)
    pj.write_dru(proj_dir, proj_name, fine if fine is not None else FINE_PITCH.get(proj_name, []))
    # a winding's copper has no net (net-tie graphics) and its centre pad KiCad's unconnected net, both
    # in the Default class: between the windings and their leads the WIND class's 5 mil holds
    dru = proj_dir / f"{proj_name}.kicad_dru"
    wind = "(A.memberOfFootprint('L_G*') || A.hasNetclass('WIND'))"
    dru.write_text(dru.read_text(encoding="utf-8") + f'(rule "windings and their leads"\n  (condition "{wind} && '
                   f'{wind.replace("A.", "B.")}")\n  (constraint clearance (min 0.127mm)))\n', encoding="utf-8")
    with dru.open("a", encoding="utf-8") as fh:
        for ref in one_spoke:
            fh.write(f'(rule "one spoke {ref}"\n  (condition "A.memberOfFootprint(\'{ref}\') || B.memberOfFootprint(\'{ref}\')")\n'
                     "  (constraint min_resolved_spokes 1))\n")
    for table, nick, uri, descr in (
            ("sym-lib-table", "NMR_v2", pj.library_uri(gk.LIB_DIR / "NMR_v2.kicad_sym", proj_dir), "EECS 397 NMR v2 symbols"),
            ("fp-lib-table", FP_LIB, pj.library_uri(gk.LIB_DIR / f"{FP_LIB}.pretty", proj_dir), "EECS 397 NMR v2 footprints (windings)")):
        t = proj_dir / table
        text = t.read_text(encoding="utf-8")
        entry = f'  (lib (name "{nick}")(type "KiCad")(uri "{uri}")(options "")(descr "{descr}"))\n'
        if f'(name "{nick}")' not in text:
            t.write_text(text.rstrip().rstrip(")") + entry + ")\n", encoding="utf-8")


def new_project(name: str, nmr_lib: pathlib.Path | None = None):
    d = gk.KICAD_ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    tables(d, name, nmr_lib)
    return d, gk.det_uuid(f"{name}_root")


def sheet(proj, root, fname, sname, title, page, c1, c2, ports=()):
    return gk.SubSheetBuilder(proj, fname, sname, title, page, root, gk.det_uuid(f"{proj}_s{page}_sym"),
                              comment1=c1, comment2=c2, ports=list(ports))


def finish(proj, d, root, subsheets, title, c1, c2, positions, notes, left=None) -> dict:
    gk.prune_single_ports(subsheets)
    for sub in subsheets:
        (d / sub.filename).write_text(sub.render(), encoding="utf-8")
    sch = d / f"{proj}.kicad_sch"
    sch.write_text(gk.build_root_sheet_text(proj, root, title, c1, c2, subsheets, positions, notes=notes,
                                            left_port_sheets=left or set()), encoding="utf-8")
    insts = [i for s in subsheets for i in s.instances]
    pins = gk.netlist.parse(gk.netlist.export(sch, d / f"{proj}.net"))
    bad = gk.netlist.verify_intent(insts, pins)
    if bad:
        raise SystemExit(f"{proj}: the schematic does not connect what the generator placed:\n  " + "\n  ".join(bad))
    short_map = gk.netlist.apply(insts, pins)           # the board takes the schematic's full net names
    return {"name": proj, "sch": sch, "dir": d, "insts": insts, "short_map": short_map}


# ------------------------------------------------------------------ windings
def chain(board: str):
    """(symbol, ref, value, pin nets, footprint) for each element of a board's winding, in series:
    <P>_IN -> E1 -> <P>_N1 -> ... -> <P>_OUT.  A lobe's centre pad is a no-connect pin: KiCad names its
    net (unconnected-...), which the board's pad takes, so the net tie holds and parity agrees."""
    bd = COPPER["boards"][board]
    pre, els = bd["prefix"], bd["elements"]
    out = []
    for k, e in enumerate(els, start=1):
        a = f"{pre}_IN" if k == 1 else f"{pre}_N{k - 1}"
        b = f"{pre}_OUT" if k == len(els) else f"{pre}_N{k}"
        nets = {"1": a, "2": b}
        if e["kind"] == "lobe":
            nets["3"] = f"NC_{pre}_C{k}"            # one pad: no-connect in the schematic, its own net on the board
        out.append(("NMR_v2:L_Lobe" if e["kind"] == "lobe" else "NMR_v2:L_Winding", f"L_{pre}_E{k:02d}", e["name"], nets, e["fp"]))
    return out


def winding_sheet(P, root, board, fname, sname, title, page, c1, c2):
    s = sheet(P, root, fname, sname, title, page, c1, c2)
    bd = COPPER["boards"][board]
    s.add_box(12.0, 14.0, 283.0, 170.0, f"G{bd['gradient']} winding, {len(bd['elements'])} elements in series "
              f"({bd['lobes']} lobe pairs, {bd['rings']} one-turn lobes): {bd['prefix']}_IN -> ... -> {bd['prefix']}_OUT")
    for k, (sym, ref, val, nets, fp) in enumerate(chain(board)):
        r, c = divmod(k, 4)
        s.place(sym, ref, val, G(20 + 24 * c), G(16 + 16 * r), nets, fp_override=fp)
        s.labels(*(n for n in nets.values() if not n.startswith("NC_")))
    return s


# ------------------------------------------------------------------ NMR_v2_Probe_Main
def rf_match_sheet(P, root):
    s = sheet(P, root, "probe_rf_match.kicad_sch", "1_RF_Probe_And_Balanced_100Ohm_Match",
              "Sheet 2: Balanced 100-Ohm RF Probe & Matching Network", 2,
              "2929SQ-331 on board 1's F.Cu, under the gradient stack's copper (0.26 mm above it)",
              f"Tuned to f0 = {F0_MHZ:.2f} MHz: C1 258 pF, C2a = C2b 52.8 pF (switch-compensated)",
              ports=["MATCH_P", "MATCH_N"])
    s.add_box(20.0, 20.0, 275.0, 165.0, "Balanced 100-Ohm RF Probe Tank (L1 || C1 || C_TRIM) & Symmetric "
              "Capacitive Match (C2A, C2B), retuned to 16.50 MHz")
    # design_balanced_100ohm_match (model_balanced_isolated_frontend.py) at 16.50 MHz: C1 258.1 pF,
    # C2a = C2b 52.8 pF (15.9-17.1 MHz: C1 279-240 pF).  240 pF + the 5-30 pF trimmer spans 245-270 pF
    # with the nominal setting at 18 pF; the gradient copper over the coil moves its L and Q, so the
    # trimmer is centred rather than set near an end as v1's (28 of 30 pF) was
    s.place("NMR:L_Coil_V", "L1", "2929SQ-331_330nH", G(28), G(34), {"1": "COIL_P", "2": "COIL_N"})
    s.place("NMR:C_V", "C1", "240pF_C0G_250V_NonMag", G(44), G(34), {"1": "COIL_P", "2": "COIL_N"})
    s.place("NMR:C_Trim_V", "C_TRIM", "5-30pF_NonMag_Trim", G(60), G(34), {"1": "COIL_P", "2": "COIL_N"},
            fp_override="NMR_v2_Custom:C_Trimmer_Voltronics_JZ")           # KiCad's, with longer pads to hand-solder
    s.place("NMR:C", "C2A", "51pF_C0G_100V_MatchP", G(80), G(31), {"1": "COIL_P", "2": "MATCH_P"})
    s.place("NMR:C", "C2B", "51pF_C0G_100V_MatchN", G(80), G(37), {"1": "COIL_N", "2": "MATCH_N"})
    return s


def duplexer_sheet(P, root):
    """v1's sheet 3, unchanged: the T/R switch, RX balun and clamp, SMAs, control header, holes."""
    s = sheet(P, root, "probe_duplexer_baluns.kicad_sch", "2_ADGS5412_Duplexer_And_PWB2010L_Baluns",
              "Sheet 3: ADGS5412 Duplexer, RX Balun, Diff TX Coax & M2 Holes", 3,
              "As v1 (NMR_Probe_Main sheet 3): ADGS5412 T/R switch, PWB-2-BLC RX balun, TS5A3166 clamp",
              "Control IDC unchanged: +-12V, +5V, GND, isolated SPI, TR_GATE", ports=["MATCH_P", "MATCH_N"])
    s.add_box(12.0, 14.0, 283.0, 170.0, "ADGS5412 T/R Switch (TX: SW1, SW2 | RX: SW3, SW4 in MATCH_P/N) -> "
              "PWB-2-BLC 1:2 RX Balun -> TS5A3166 RX Clamp, & M2 Holes")
    s.place("NMR:ADGS5412", "U1", "ADGS5412BCPZ", G(46), G(32), {
        "1": "MATCH_P", "2": "TX_IN_P", "18": "MATCH_N", "17": "TX_IN_N",
        "14": "MATCH_P", "13": "RX_BAL_P", "5": "MATCH_N", "6": "RX_BAL_N",
        "21": "SPI_CS_ISO", "22": "SPI_SCLK_ISO", "23": "SPI_SDI_ISO", "20": "ADGS_SDO",
        "15": "+12V_AFE", "3": "-12V_AFE", "25": "-12V_AFE", "9": "+5V_AFE", "4": "GND_AFE", "11": "GND_AFE",
        "7": "NC_U1_7", "8": "NC_U1_8", "10": "NC_U1_10", "12": "NC_U1_12", "16": "NC_U1_16",
        "19": "NC_U1_19", "24": "NC_U1_24"})
    s.place("NMR:R_V", "R_BLEED_P", "100k_Bleed", G(28), G(25), {"1": "MATCH_P", "2": "GND_AFE"})
    s.place("NMR:R_V", "R_BLEED_N", "100k_Bleed", G(32), G(29), {"1": "MATCH_N", "2": "GND_AFE"})
    s.place("NMR:Conn_8Pin_R", "J_AFE_CTRL", "IDC_2x04_IsoSPI_Pwr", G(14), G(37), {
        "1": "+12V_AFE", "2": "-12V_AFE", "3": "+5V_AFE", "4": "GND_AFE",
        "5": "SPI_CS_ISO", "6": "SPI_SCLK_ISO", "7": "SPI_SDI_ISO", "8": "TR_GATE_ISO"})
    s.place("NMR:R", "R_SDO", "10k", G(31), G(44), {"1": "+5V_AFE", "2": "ADGS_SDO"})
    sma = "Connector_Coaxial:SMA_Amphenol_132134_Vertical"
    s.place("NMR:Conn_SMA", "J_TX_P", "SMA_TX_P_50Ohm", G(106), G(17), {"1": "TX_IN_P", "2": "GND_AFE"}, fp_override=sma)
    s.place("NMR:Conn_SMA", "J_TX_N", "SMA_TX_N_50Ohm", G(106), G(23), {"1": "TX_IN_N", "2": "GND_AFE"}, fp_override=sma)
    s.place("NMR:PWB_Balun_R", "T_RX", "PWB-2-BLC_1:2_RX", G(68), G(31),
            {"4": "RX_BAL_P", "5": "GND_AFE", "6": "RX_BAL_N", "3": "RX_50_OUT", "2": "NC_TRX_2", "1": "GND_AFE"})
    s.place("NMR:TS5A3166", "U_CLAMP", "TS5A3166DBVR_RX_Clamp", G(88), G(32),
            {"2": "RX_50_OUT", "1": "GND_AFE", "3": "GND_AFE", "4": "TR_GATE_ISO", "5": "+5V_AFE"})
    s.place("NMR:C_V", "C_CLAMP_DEC", "100nF_Clamp_Dec", G(99), G(33), {"1": "+5V_AFE", "2": "GND_AFE"})
    s.place("NMR:Conn_SMA", "J_RX", "SMA_RX_50Ohm_VNA", G(90), G(23), {"1": "RX_50_OUT", "2": "GND_AFE"}, fp_override=sma)
    s.labels("TR_GATE_ISO", "TX_IN_P", "TX_IN_N")
    for ref, val, x, net in (("C3", "100nF_VDD", 22, "+12V_AFE"), ("C6", "4.7uF_25V_X7R_VDD", 32, "+12V_AFE"),
                             ("C4", "100nF_VSS", 46, "-12V_AFE"), ("C7", "4.7uF_25V_X7R_VSS", 56, "-12V_AFE"),
                             ("C5", "100nF_VL", 70, "+5V_AFE"), ("C8", "1.0uF_VL", 80, "+5V_AFE")):
        s.place("NMR:C_V", ref, val, G(x), G(54), {"1": net, "2": "GND_AFE"})
    hole = f"{FP_LIB}:{SLOT_FP}"                      # slots along the bore (Option C); v1's were round
    # (H5 between the control IDC and J_GRAD: their mating force on the 0.6 mm board)
    for h, y, nm in (("H1", 46, "TL"), ("H2", 50, "TR"), ("H3", 54, "BL"), ("H4", 58, "BR"), ("H5", 62, "Rear")):
        s.place("NMR:MountingHole_M3", h, f"M2_Standoff_{nm}", G(102), G(y), {"1": "GND_AFE"}, fp_override=hole)
    return s


INTERFACE = {"1": "GZ_DRV_P", "6": "GZ_DRV_N", "2": "GX_DRV_P", "7": "GX_DRV_N", "3": "GY_DRV_P", "8": "GY_DRV_N",
             "4": "HTR_P_IN", "9": "HTR_N_IN", "5": "NTC_A_OUT", "10": "NTC_B_OUT"}


def gradient_sheet(P, root):
    """Three channels, each as v1's one: J_GRAD -> FB1 -> bottom winding -> FB3 -> stacking header
    (to the aux board's top winding and back) -> FB4 -> FB2 -> J_GRAD.  The beads sit beyond 45 mm
    from the coil (Minimal_RF_Frontend_Analysis.md section 8.3) and bound the aux board's group too.
    J_GRAD (INTERFACE) also carries the thermostat's two pairs, which its own sheet takes by label."""
    s = sheet(P, root, "probe_gradients.kicad_sch", "3_Three_Gradient_Channels_And_RF_Ferrites",
              "Sheet 4: Gz, Gx, Gy Loops & 6A RF Ferrite Beads", 4,
              "Gz: board 1's copper (3.88/4.08, leads 4.26); Gx, Gy: boards 2x, 2y by pins",
              "Per channel: a J_GRAD pair, 4x 6A beads >= 45 mm out, 2x2 header to the aux")
    s.add_box(10.0, 14.0, 287.0, 192.0, "Three Gradient Loops, each: J_GRAD -> FB1 -> Bottom Winding -> FB3 "
              "-> Header (Aux / Top Winding) -> FB4 -> FB2 -> J_GRAD")
    s.place("NMR_v2:Conn_10Pin_R", "J_GRAD", "MicroFit_2x5_Grad_Heater_NTC", G(10), G(38), INTERFACE)
    s.labels(*INTERFACE.values())
    for k, ch in enumerate(CHANNELS):
        y0 = 12 + 22 * k                       # forward row; return row at y0 + 8
        c = ch.lower()
        fwd_in, b_in, b_out, to_aux, from_aux, ret = (f"G{ch}_DRV_P", f"G{ch}B_IN", f"G{ch}B_OUT", f"G{ch}_TO_AUX",
                                                      f"G{ch}_FROM_AUX", f"G{ch}_RET_MID")
        s.place("NMR:FerriteBead", f"FB_{ch}1", BEAD, G(30), G(y0), {"1": fwd_in, "2": b_in})
        if ch == "Z":
            s.labels(b_in, b_out)                    # to the Gz winding's own sheet
        else:
            # two pins soldered down through board 2{c} below; its winding is NMR_v2_Grad_{ch}
            s.place("NMR:Conn_2Pin", f"J_G{ch}_BOT", f"Pins_To_G{c}_Board_Below", G(52), G(y0 + 1),
                    {"1": b_in, "2": b_out})
        s.place("NMR:FerriteBead", f"FB_{ch}3", BEAD, G(66), G(y0), {"1": b_out, "2": to_aux})
        s.place("NMR:Conn_Stack_2x2", f"J_STK{ch}_BOT", f"Stack_2x2_G{c}_To_Aux", G(88), G(y0 + 4),
                {"1": to_aux, "2": to_aux, "3": from_aux, "4": from_aux})
        s.place("NMR:FerriteBead_RL", f"FB_{ch}4", BEAD, G(66), G(y0 + 8), {"1": from_aux, "2": ret})
        s.place("NMR:FerriteBead_RL", f"FB_{ch}2", BEAD, G(30), G(y0 + 8), {"1": ret, "2": f"G{ch}_DRV_N"})
    return s


def thermostat_sheet(P, root):
    """Pass-throughs only (the switching MOSFET and the NTC's converter are on the AFE side): heater
    power through two RF chokes to the two films in parallel; the NTC's pair through two more."""
    s = sheet(P, root, "probe_thermostat.kicad_sch", "4_Thermostat_Heater_And_NTC",
              "Sheet 5: Thermostat Pass-Throughs: Heater Films & NTC", 5,
              "Heater: 12 V, switched on the AFE side (DIO11); two ~72 ohm films in parallel, 4 W",
              "NTC: 10 k, read by a 24-bit converter on the AFE side; isolated from GND_AFE")
    s.add_box(12.0, 14.0, 283.0, 170.0, "Heater Power In -> 2x 6A RF Chokes -> Two Films in Parallel (x faces)  |  "
              "NTC Pair In Holder -> 2x RF Chokes -> Out to Converter")
    s.labels("HTR_P_IN", "HTR_N_IN", "NTC_A_OUT", "NTC_B_OUT")     # from J_GRAD (sheet 4)
    s.place("NMR:FerriteBead", "FB_H1", BEAD, G(32), G(18), {"1": "HTR_P_IN", "2": "HTR_P"})
    s.place("NMR:FerriteBead", "FB_H2", BEAD, G(32), G(26), {"1": "HTR_N_IN", "2": "HTR_N"})
    s.place("NMR:Conn_2Pin", "J_HTR_A", "Heater_Film_A_+x_Face", G(60), G(20), {"1": "HTR_P", "2": "HTR_N"})
    s.place("NMR:Conn_2Pin", "J_HTR_B", "Heater_Film_B_-x_Face", G(60), G(30), {"1": "HTR_P", "2": "HTR_N"})
    s.place("NMR:FerriteBead", "FB_N1", BEAD, G(32), G(44), {"1": "NTC_A_OUT", "2": "NTC_A"})
    s.place("NMR:FerriteBead", "FB_N2", BEAD, G(32), G(52), {"1": "NTC_B_OUT", "2": "NTC_B"})
    s.place("NMR:Conn_2Pin", "J_NTC", "NTC_10k_In_Holder", G(60), G(48), {"1": "NTC_A", "2": "NTC_B"})
    return s


def build_main() -> dict:
    P = "NMR_v2_Probe_Main"
    d, root = new_project(P)
    subs = [rf_match_sheet(P, root), duplexer_sheet(P, root), gradient_sheet(P, root), thermostat_sheet(P, root),
            winding_sheet(P, root, "main", "probe_gz_winding.kicad_sch", "5_Gz_Winding_Elements",
                          "Sheet 6: Gz Winding Below the Coil (Elements)", 6,
                          "Spirals on In1/In2 (3.88/4.08 mm); one-turn lobes' vias and the links on B.Cu (4.26)",
                          "Each element a net-tie footprint (gradients/stack_copper.py)")]
    return finish(P, d, root, subs, "NMR v2 Main Probe Board (Below Coil) - Overview",
                  "4-Layer 0.6 mm: F.Cu coil & match | In1, In2 Gz | B.Cu Gz leads",
                  "f0 16.50 MHz | Gz here, Gx/Gy boards by pins | thermostat pass-throughs",
                  [(25.4, 30.48, 91.44, 22.86), (162.56, 30.48, 91.44, 22.86),
                   (25.4, 71.12, 91.44, 22.86), (162.56, 71.12, 91.44, 22.86), (25.4, 111.76, 91.44, 17.78)],
                  [(25.4, 18.0, "NMR_v2_Probe_Main (nmr_v2): v1's probe main board grown to the gradient stack's board 1"),
                   (25.4, 142.0, "Interface to the AFE, all on the rear edge: TX+, TX-, RX (SMA), control IDC (as v1),"),
                   (25.4, 148.0, "J_GRAD (Micro-Fit 2x5: Gz, Gx, Gy, heater, NTC pairs).  Stacking headers: one 2x2 per gradient."),
                   (25.4, 154.0, "Retuned for f0 = 16.50 MHz (design_balanced_100ohm_match).")],
                  left={1})


# ------------------------------------------------------------------ NMR_v2_Probe_Aux
def build_aux() -> dict:
    P = "NMR_v2_Probe_Aux"
    d, root = new_project(P)
    s = sheet(P, root, "aux_gradients.kicad_sch", "1_Top_Windings_And_Stacking_Headers",
              "Sheet 2: Top Gz Winding, Gx/Gy Pins & Headers", 2,
              "Board 1 above the coil, mounted turned over (its F.Cu faces the coil)",
              "Header pins 3/4 land on the main board's 1/2 (to the aux) and 1/2 on its 3/4 (back)")
    s.add_box(14.0, 20.0, 283.0, 170.0, "Per gradient: Header (from Main) -> Top Winding or Pins to the Board Above "
              "-> Header (back to Main); no beads here: the main board's FB3/FB4 bound this group")
    for k, ch in enumerate(CHANNELS):
        y0 = 16 + 18 * k
        c = ch.lower()
        t_in, t_out = f"G{ch}T_IN", f"G{ch}T_OUT"
        s.labels(t_in, t_out)
        s.place("NMR:Conn_Stack_2x2_R", f"J_STK{ch}_TOP", f"Stack_2x2_G{c}_From_Main", G(18), G(y0 + 4),
                {"1": t_out, "2": t_out, "3": t_in, "4": t_in})
        if ch == "Z":
            pass                                     # the top Gz winding: its own sheet (the upper side's copper)
        else:
            s.place("NMR:Conn_2Pin", f"J_G{ch}_TOP", f"Pins_To_G{c}_Board_Above", G(58), G(y0 + 4),
                    {"1": t_in, "2": t_out})
    w = winding_sheet(P, root, "aux", "aux_gz_winding.kicad_sch", "2_Gz_Winding_Elements",
                      "Sheet 3: Gz Winding Above the Coil (Elements)", 3,
                      "The upper side's own copper: Gz reverses under the turn about the bore",
                      "Spirals on In1/In2, one-turn lobes' vias and the links on B.Cu")
    return finish(P, d, root, [s, w], "NMR v2 Aux Probe Board (Above Coil) - Overview",
                  "4-Layer 0.6 mm, mounted turned over above the 2929SQ",
                  "Top Gz winding; Gx/Gy boards above by pins; 3x 2x2 stacking headers",
                  [(40.64, 45.72, 116.84, 22.86), (40.64, 86.36, 116.84, 22.86)],
                  [(40.64, 28.0, "NMR_v2_Probe_Aux (nmr_v2): the top half of every gradient loop"),
                   (40.64, 128.0, "Joins NMR_v2_Probe_Main through J_STKx_TOP <-> J_STKx_BOT outside the magnet, pins soldered through both boards.")])


# ------------------------------------------------------------------ NMR_v2_Grad_X / _Y
def build_grad(ch: str) -> dict:
    c = ch.lower()
    P = f"NMR_v2_Grad_{ch}"
    d, root = new_project(P)
    s = sheet(P, root, f"grad_{c}_winding.kicad_sch", f"1_G{c}_Winding",
              f"Sheet 2: G{c} Winding (Board 2{c}) and Its Two Pins", 2,
              f"2-layer, about 0.2 mm: G{c} spirals on both layers, joined by a via at each lobe's centre",
              "One design above and below the coil: Gx, Gy are unchanged by the turn")
    s.add_box(20.0, 25.0, 275.0, 155.0, f"G{c} Winding: Pin 1 (in) -> Spirals -> Pin 2 (out); pins soldered "
              "through the stack outside the magnet")
    s.place("NMR:Conn_2Pin_R", f"J_G{ch}", f"Pins_G{c}_To_Board_1", G(24), G(34), {"1": f"G{ch}_IN", "2": f"G{ch}_OUT"})
    for k, (sym, ref, val, nets, fp) in enumerate(chain(f"g{c}")):
        s.place(sym, ref, val, G(56 + 22 * k), G(33), nets, fp_override=fp)
        s.labels(*(n for n in nets.values() if not n.startswith("NC_")))
    return finish(P, d, root, [s], f"NMR v2 G{c} Board (Board 2{c}) - Overview",
                  "2-Layer about 0.2 mm (or 2-layer flex); one design above and below",
                  f"T4: G{c} on 4.{'29' if ch == 'X' else '66'} + 4.{'48' if ch == 'X' else '85'} mm",
                  [(40.64, 45.72, 116.84, 30.48)],
                  [(40.64, 28.0, f"NMR_v2_Grad_{ch} (nmr_v2): board 2{c} of the gradient stack")])


# ------------------------------------------------------------------ checks
def check(p: dict) -> dict:
    """Plots, ERC and the sheet layout check: the schematic half of v1's check()."""
    name, sch, d = p["name"], p["sch"], p["dir"]
    cli = str(gk.KICAD_CLI)
    subprocess.run([cli, "sch", "export", "pdf", "-o", str(d / f"{name}_schematic.pdf"), str(sch)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([cli, "sch", "export", "svg", "-o", str(d), str(sch)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    erc_out = d / f"{name}_erc.json"
    subprocess.run([cli, "sch", "erc", "--format", "json", "--severity-all", "-o", str(erc_out), str(sch)],
                   check=False, stdout=subprocess.DEVNULL)
    erc = json.loads(erc_out.read_text(encoding="utf-8"))
    v = [x for s in erc.get("sheets", []) for x in s.get("violations", [])]
    spec = importlib.util.spec_from_file_location("check_schematic_layout",
                                                  pathlib.Path(__file__).resolve().parent / "tools" / "check_schematic_layout.py")
    lay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lay)
    lay_problems = [f"{sh.name}: {m}" for sh in sorted(d.glob("*.kicad_sch")) if sh != sch for m in lay.check_sheet(sh)[0]]
    res = {"erc_errors": sum(x["severity"] == "error" for x in v), "erc_warnings": sum(x["severity"] == "warning" for x in v),
           "ignored_erc_checks": len(erc.get("ignored_checks", [])), "sch_layout": len(lay_problems),
           "symbols": len(p["insts"])}
    (d / f"{name}.sch_check.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(f"   [{name}] {res['symbols']} symbols | ERC {res['erc_errors']} err / {res['erc_warnings']} warn | "
          f"ignored ERC checks {res['ignored_erc_checks']} | schematic layout {res['sch_layout']}")
    for x in v[:12]:
        print(f"      ERC {x['severity']}: {x.get('description')} "
              + "; ".join(i.get("description", "") for i in x.get("items", [])[:2]))
    for m in lay_problems[:12]:
        print(f"      layout: {m}")
    return res


def layout(p: dict) -> dict:
    """The board (probe_v2_boards.py), then the project file again -- saving a board rewrites it with
    KiCad's default rules, as v1's generator also finds -- then DRC with schematic parity."""
    import probe_v2_boards as pb
    name, d = p["name"], p["dir"]
    pcb = d / f"{name}.kicad_pcb"
    if name.startswith("NMR_v2_Grad_"):
        pb.build_grad(pcb, name, p["insts"], p["short_map"], name[-1])
    elif name == "NMR_v2_Probe_Aux":
        pb.build_aux(pcb, name, p["insts"], p["short_map"])
    else:
        pb.build_main(pcb, name, p["insts"], p["short_map"])
    tables(d, name)
    res = pb.drc(name, pcb, str(gk.KICAD_CLI))
    (d / f"{name}.pcb_check.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    return res


def main() -> None:
    """python generate_kicad_v2.py [main aux gx gy afe] [--sch] [--afe-pcb]: the named projects (default
    all); --sch stops at the schematics.  The AFE (afe_v2_schematic.py) is placed, not routed, and only
    with --afe-pcb (afe_v2_layout.py); its placement check is reported, not counted below."""
    import sys
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sch_only = "--sch" in sys.argv
    gk.SCH_REV, gk.SCH_DATE = REV, DATE
    add_v2_symbols()
    write_v2_library()
    afe.write_library()
    write_slot_footprint()
    bad = 0
    builders = {"main": build_main, "aux": build_aux, "gx": lambda: build_grad("X"), "gy": lambda: build_grad("Y"),
                "afe": lambda: afe.build(new_project, sheet, finish)}
    for key, build in builders.items():
        if args and key not in args:
            continue
        p = build()
        r = check(p)
        bad += r["erc_errors"] + r["erc_warnings"] + r["sch_layout"] + r["ignored_erc_checks"]
        if not sch_only and key != "afe":
            r = layout(p)
            bad += r["drc_errors"] + r["drc_warnings"] + r["unconnected"] + r["parity"]
        if key == "afe" and "--afe-pcb" in sys.argv:
            import afe_v2_layout as al
            pcb = p["dir"] / f"{p['name']}.kicad_pcb"
            tables(p["dir"], p["name"], afe.AFE_LIB, al.PATTERNS, al.FINE, al.ONE_SPOKE)
            res = al.build(pcb, p["name"], p["insts"], p["short_map"], do_route="--place-only" not in sys.argv)
            tables(p["dir"], p["name"], afe.AFE_LIB, al.PATTERNS, al.FINE, al.ONE_SPOKE)
            res.update(al.placement_check(p["name"], pcb, str(gk.KICAD_CLI)))
            (p["dir"] / f"{p['name']}.place_check.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
            print(f"   not placed: {res['not_placed']}")
            if "--place-only" not in sys.argv:
                import probe_v2_boards as pb
                r = pb.drc(p["name"], pcb, str(gk.KICAD_CLI))
                (p["dir"] / f"{p['name']}.pcb_check.json").write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    print("v2 projects: " + ("clean" if not bad else f"{bad} problems"))


if __name__ == "__main__":
    main()
