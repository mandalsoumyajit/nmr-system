"""KiCad projects for the v1.5 probe: kicad/NMR_v15_Probe_Main and kicad/NMR_v15_Probe_Aux.

    <KiCad 10 python> generate_kicad_v15.py [main aux]

The RF circuit is v1's, pin for pin: the schematics are written by v1's own builders (generate_kicad_projects.py),
with the names and notes, the gradient's turns (one winding a board) and the link between the boards (brass spacers)
replaced; every replacement below must match, or the build stops.  The layout is v1's with a longer, wider paddle (probe_v15_boards.py).  Each board
then goes through v1's checks (ERC, DRC with schematic parity, sheet layout) and v1's assembly and fabrication
exports.  v1's projects, libraries and build record are not touched; v1's generator must have run once in this
checkout, which the committed kicad/libraries satisfy.
"""

from __future__ import annotations

import inspect
import json
import sys

import assembly_v15
import generate_kicad_projects as gk
import probe_v15_boards as v15
from pcbgen import fab, fabrication, gate
from pcbgen import project as pj

NAMES = {"main": "NMR_v15_Probe_Main", "aux": "NMR_v15_Probe_Aux"}
TITLES = {"NMR_v15_Probe_Main": "NMR probe v1.5, main board", "NMR_v15_Probe_Aux": "NMR probe v1.5, aux top board"}
# (v1's text, v1.5's): only names and notes, each found exactly once
SWAPS = {
    "main": [('proj_name = "NMR_Probe_Main"', f'proj_name = "{NAMES["main"]}"'),
             ("Tuned to f0 = 20.170 MHz (100 Ohm Diff Match, Q = 114.3)", "Tune at the magnet as built (about 17.5 MHz)"),
             ("28 mm from the coil", "74 mm from the coil"),
             ("NMR Main Probe Board (Bottom) — Hierarchy Overview", "NMR Main Probe Board v1.5 (Bottom) — Hierarchy Overview"),
             ("NMR_Probe_Main Hierarchy", "NMR_v15_Probe_Main: v1's circuit; longer paddle, new gradient winding. Hierarchy"),
             ('"C_TRIM", "5-30pF_NonMag_Trim", G(60), G(34), {"1": "COIL_P", "2": "COIL_N"})',     # longer pads, to hand-solder
              '"C_TRIM", "5-30pF_NonMag_Trim", G(60), G(34), {"1": "COIL_P", "2": "COIL_N"}, fp_override="NMR_v15_Custom:C_Trimmer_Voltronics_JZ")'),
             ("Sheet 4: Bottom 6-Wire z-Gradient & 6A RF Ferrite Beads", "Sheet 4: Bottom dBx/dx Winding & 6A RF Ferrite Beads"),
             ("3 Stacked Turns/Corner on L2 (In1), L3 (In2), L4 (B.Cu)", "Target-field winding: In1 // In2 spiral in, B.Cu out (gradients/winding_v15.py)"),
             ("Bottom 6-Wire z-Gradient Coil Loop (Top: Forward via FB1..L2..L3..L4..FB3 | Bottom: Return via FB4..FB2)",
              "Bottom dBx/dx winding (top: forward via FB1, winding, FB3 | bottom: return via FB4, FB2)"),
             ('s4.place("NMR:L_GradTurn_L2", "L_GBOT_L2", "Turn1_L2_In1Cu", G(42), G(26), {"1": "GBOT_L2_IN", "2": "GBOT_L2_OUT"}, fp_override=probe_boards.loop_fp_name("L2"))',
              's4.place("NMR:L_GradTurn_L2", "L_GBOT_W", "Winding_dBxdx", G(56), G(26), {"1": "GBOT_L2_IN", "2": "GBOT_OUT_RAW"}, fp_override="NMR_v15_Custom:Winding_v15_Main")'),
             ('s4.place("NMR:L_GradTurn_L3", "L_GBOT_L3", "Turn2_L3_In2Cu", G(56), G(26), {"1": "GBOT_L2_OUT", "2": "GBOT_L3_OUT"}, fp_override=probe_boards.loop_fp_name("L3"))', "pass"),
             ('s4.place("NMR:L_GradTurn_L4", "L_GBOT_L4", "Turn3_L4_BCu", G(70), G(26), {"1": "GBOT_L3_OUT", "2": "GBOT_OUT_RAW"}, fp_override=probe_boards.loop_fp_name("L4"))', "pass"),
             ("# 2 x 2 stacking header: two pins per gradient lead (3.5 A), soldered through both boards", "# the brass spacers that join the boards"),
             ('s4.place("NMR:Conn_Stack_2x2", "J_AUX_BOT", "Stack_2x2_To_Aux", G(98), G(33),\n             {"1": "TO_AUX_TOP_P", "2": "TO_AUX_TOP_P", "3": "FROM_AUX_TOP_N", "4": "FROM_AUX_TOP_N"})',
              's4.place("NMR:MountingHole_M3", "H_P", "M2.5_Brass_Spacer_G+", G(100), G(26), {"1": "TO_AUX_TOP_P"}, fp_override="MountingHole:MountingHole_2.7mm_M2.5_Pad_Via")\n'
              '    s4.place("NMR:MountingHole_M3", "H_N", "M2.5_Brass_Spacer_G-", G(100), G(42), {"1": "FROM_AUX_TOP_N"}, fp_override="MountingHole:MountingHole_2.7mm_M2.5_Pad_Via")')],
    "aux": [('proj_name = "NMR_Probe_Aux_Top"', f'proj_name = "{NAMES["aux"]}"'),
            ("4-Layer 0.80 mm FR-4 (6.4 mm wide paddle): L2 + L3 + L4", "4-layer 0.80 mm FR-4, 8.8 mm paddle. Target-field winding: B.Cu in, In1 // In2 out"),
            ("(>= 45 mm out)", "(>= 60 mm out)"),
            ("NMR Auxiliary Probe Board (Top) — Hierarchy Overview", "NMR Auxiliary Probe Board v1.5 (Top) — Hierarchy Overview"),
            ("Combined: G/I = 89.01 mT/m/A, L = 743.2 nH, R = 484.6 mOhm", "Gradient set: results/gradient_v15.json (gradients/winding_v15.py)"),
            ("NMR_Probe_Aux_Top Hierarchy", "NMR_v15_Probe_Aux: longer paddle, new gradient winding. Hierarchy"),
            ("Sheet 2: Top 6-Wire z-Gradient & 6A RF Ferrite Beads", "Sheet 2: Top dBx/dx Winding"),
            ("Top 6-Wire z-Gradient Coil Loop (Forward: header..L2..L3..L4..header)", "Top dBx/dx winding, between the two brass spacers"),
            ("(Top 6-Wire z-Gradient Daughterboard)", "(top dBx/dx winding)"),
            ("in 11 mm Bore", "in the v1.5 magnet's bore"),
            ("via J_AUX_BOT <-> J_AUX_TOP outside the magnet bore (z = 31 mm), pins soldered through both boards.", "through two brass M2.5 spacers, 7.3 mm, outside the magnet (x = 47 and 54 mm)."),
            ("Connects in series with NMR_Probe_Main", "Connects in series with NMR_v15_Probe_Main"),
            ('s2.place("NMR:Conn_Stack_2x2_R", "J_AUX_TOP", "Stack_2x2_From_Main", G(18), G(34),\n             {"1": "GTOP_L4_OUT", "2": "GTOP_L4_OUT", "3": "GTOP_L2_IN", "4": "GTOP_L2_IN"})',
             's2.place("NMR:MountingHole_M3", "H_P", "M2.5_Brass_Spacer_G+", G(36), G(26), {"1": "GTOP_L2_IN"}, fp_override="MountingHole:MountingHole_2.7mm_M2.5_Pad_Via")\n'
             '    s2.place("NMR:MountingHole_M3", "H_N", "M2.5_Brass_Spacer_G-", G(102), G(26), {"1": "GTOP_L4_OUT"}, fp_override="MountingHole:MountingHole_2.7mm_M2.5_Pad_Via")'),
            ('s2.place("NMR:L_GradTurn_L2", "L_GTOP_L2", "Top_Turn1_L2_In1Cu", G(54), G(26), {"1": "GTOP_L2_IN", "2": "GTOP_L2_OUT"}, fp_override=probe_boards.loop_fp_name("L2"))',
             's2.place("NMR:L_GradTurn_L2", "L_GTOP_W", "Winding_dBxdx", G(72), G(26), {"1": "GTOP_L2_IN", "2": "GTOP_L4_OUT"}, fp_override="NMR_v15_Custom:Winding_v15_Aux")'),
            ('s2.place("NMR:L_GradTurn_L3", "L_GTOP_L3", "Top_Turn2_L3_In2Cu", G(72), G(26), {"1": "GTOP_L2_OUT", "2": "GTOP_L3_OUT"}, fp_override=probe_boards.loop_fp_name("L3"))', "pass"),
            ('s2.place("NMR:L_GradTurn_L4", "L_GTOP_L4", "Top_Turn3_L4_BCu", G(90), G(26), {"1": "GTOP_L3_OUT", "2": "GTOP_L4_OUT"}, fp_override=probe_boards.loop_fp_name("L4"))', "pass")],
}
BUILDERS = {"main": gk._build_project_1_probe_main, "aux": gk.build_project_2_probe_aux_top}


def tables(proj_dir, proj_name: str) -> None:
    """v1's project files, and v1.5's own footprints."""
    pj.write_project(proj_dir, proj_name, gk.LIB_DIR / "NMR_Custom.kicad_sym", gk.FP_LIB_DIR, gk.NETCLASSES,
                     gk.NETCLASS_PATTERNS, gk.DESIGN_RULES)
    pj.write_dru(proj_dir, proj_name, ["U1"] if proj_name == NAMES["main"] else [])
    # a winding's copper has no net, so its own centre vias would count as strangers' holes; the gaps inside it are
    # checked where it is made (gradients/winding_v15.py)
    own = " && ".join(f"{s}.memberOfFootprint('L_G*_W')" for s in "AB")
    with (proj_dir / f"{proj_name}.kicad_dru").open("a", encoding="utf-8") as fh:
        fh.write(f'(rule "a winding and its own vias"\n  (condition "{own}")\n  (constraint hole_clearance (min 0mm))\n  (severity ignore))\n')
    t = proj_dir / "fp-lib-table"
    entry = (f'  (lib (name "{v15.FP_LIB}")(type "KiCad")(uri "{pj.library_uri(v15.FP_DIR, proj_dir)}")'
             '(options "")(descr "EECS 397 NMR v1.5 footprints"))\n')
    t.write_text(t.read_text(encoding="utf-8").rstrip().rstrip(")") + entry + ")\n", encoding="utf-8")


def builder(key: str):
    """v1's builder with SWAPS made in its source, in a copy of its own namespace."""
    src = inspect.getsource(BUILDERS[key])
    for old, new in SWAPS[key]:
        if src.count(old) != 1:
            raise SystemExit(f"{key}: {old!r} is in v1's builder {src.count(old)} times, not once")
        src = src.replace(old, new)
    ns = dict(vars(gk), write_project_tables_and_pro=tables)
    exec(compile(src, f"<v1.5 {key}>", "exec"), ns)
    return ns[BUILDERS[key].__name__]


def main() -> int:
    which = sys.argv[1:] or list(NAMES)
    gk.SCH_REV, gk.SCH_DATE = v15.REV, v15.DATE
    fab.TITLES.update(TITLES)
    v15.install()
    bad = 0
    for key in which:
        p = builder(key)()
        tables(p["dir"], p["name"])                     # saving a board rewrites the project file
        res = {k: v for k, v in gk.check(p).items()}
        checks = {k: res.get(k) for k in gate.CHECK_KEYS}
        (p["dir"] / f"{p['name']}.checks.json").write_text(json.dumps(checks, indent=1) + "\n", encoding="utf-8")
        rec = fab.export_assembly(p["dir"], p["name"], checks)
        if key == "main" and not rec["problems"]:
            rec = assembly_v15.leave_out(p["dir"] / "assembly", rec)
        man = fabrication.export_fabrication(p["dir"], p["name"], checks)
        c = rec["counts"]
        print(f"   [{p['name']}] assembly: {c['smt_total']} SMT, {c['hand_solder']} hand-solder, open items {len(rec['open_items'])}")
        print(f"   [{p['name']}] fabrication: {fabrication.summary(man)}")
        for m in rec["problems"] + man["problems"]:
            print("   PROBLEM", m)
        bad += sum(checks.values()) + len(rec["problems"]) + len(man["problems"])
    print("v1.5 probe boards: " + ("clean" if not bad else f"{bad} problems"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
