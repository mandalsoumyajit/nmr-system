"""The filing recipe: which work files make each cell of the two system libraries.

    python -m designdb file          (re-filing unchanged files is a no-op; changed bytes are refused)

nmr_v1  the system that was fabricated.  The boards' fabrication and assembly packages were exported on
        2026-10-20 and 21 and the printed parts' on 10-22; JLCPCB's assembly order record is dated
        10-21 and is NOT filed (it holds a contact's name and phone).  Every file below is unchanged
        since then except the procurement lists (10-31) and the fit-check scripts' evidence logs.  The
        generator and the boards' work files have since moved on (2026-11-03, the boards' copper unchanged).
        The AFE was re-spun as rev 4 for its reorder (2026-11-07: the bridge logic on +3V3_AD3, an input
        capacitor for the +5 V LT3042), filed as afe_board's _r2 views with board_generator's source_r2
        and bound; rev 3's views stay filed.  Thermal reliefs for hand soldering (2026-12-23) made AFE
        rev 4.1 (_r3 views) and probe main rev 3.1 (_r2 views), with source_r3, doc_r3 and
        procurement_r2; power LEDs (2026-12-23) made AFE rev 4.2 (_r4 views, with source_r4, doc_r4 and
        procurement_r3); longer transformer pads (2026-12-23) made AFE rev 4.3 (_r5) and probe main rev
        3.2 (_r3), with source_r5, library_r4 and doc_r5.  Bound and NOT yet fabricated; every earlier view stays filed.  The aux board
        is not re-filed: its record keeps the fabricated bytes.  The magnet holder gained two ears
        and four screw holes for an insertion guide (2026-12-23: _r3 and guide_ _r2 views, bound, NOT yet
        printed; the _r2 and first guide_ views, with the screws between the pockets, stay filed).
nmr_v2  the eight-bar redesign: magnet, aluminium holder, thermostat and gradient stack, designed and
        checked to the level each record states; the four probe boards laid out and checked (2026-11-02);
        the firmware is v1's but for prep.py, whose split sequences v2 times with DigitalOut (its W2 is
        the gradient drivers' carrier; 2026-11-02).  What v2 does not have yet is its top cell's
        ``pending`` list.
A view's bytes never change once filed: when a work file changes, its view is re-filed under a new
name (``_r2``) and bound in place of the old one, which stays filed and is listed here unbound, or
(when its bytes no longer exist at HEAD) is left out of the recipe and kept by file_cell.
Every other attempt stays in the work directories and is listed in design/ATTEMPTS.md.
"""

from __future__ import annotations

import os
from pathlib import Path

from designdb.db import ROOT, file_cell, git, write_json, design_dir

CHECK_LOGS = Path(os.environ.get("TEMP", "/tmp")) / "nmr_checks"      # the fit checks' output (README);
# only a view not filed yet needs its log there: a filed one is read from the store when the folder has been cleared
FILED = "designdb/file_designs.py, 2026-11-01"
FILED_R2 = "designdb/file_designs.py, 2026-11-02"
FILED_R3 = "designdb/file_designs.py, 2026-11-02, the AFE v2 drawn"
FILED_R4 = "designdb/file_designs.py, 2026-11-03, the AFE v2 laid out"
FILED_R5 = "designdb/file_designs.py, 2026-11-03, the holder's clamps chosen"
FILED_R6 = "designdb/file_designs.py, 2026-11-03, the holder's assembly jig drafted"
FILED_R7 = "designdb/file_designs.py, 2026-11-07, the v1 AFE re-spun as rev 4"
FILED_R8 = "designdb/file_designs.py, 2026-12-23, thermal reliefs on the v1 AFE and probe main board"
FILED_R10 = "designdb/file_designs.py, 2026-12-23, power LEDs on both AFE boards"
FILED_R11 = "designdb/file_designs.py, 2026-12-23, longer transformer pads and the base's drop-in joint"
FILED_R12 = "designdb/file_designs.py, 2026-12-23, thermal reliefs on the v2 probe's main board"
FILED_R13 = "designdb/file_designs.py, 2026-12-23, the v2 base"
FILED_R14 = "designdb/file_designs.py, 2026-12-23, the v1 build guide"
FILED_R15 = "designdb/file_designs.py, 2026-12-23, the probe's pin 8 label"
FILED_R16 = "designdb/file_designs.py, 2026-12-24, T1 on water and the room thermometer"
FILED_R17 = "designdb/file_designs.py, 2026-12-24, the T1-T2 maps sharpened"
FILED_R18 = "designdb/file_designs.py, 2026-12-24, the static gradient measured"
FILED_R19 = "designdb/file_designs.py, 2026-12-24, W1's gate closed at its true zero"
FILED_R20 = "designdb/file_designs.py, 2026-12-24, the static gradient corrected"
FILED_R21 = "designdb/file_designs.py, 2026-12-24, DIO12 holds W1 on through the 90"
FILED_R22 = "designdb/file_designs.py, 2026-12-25, longer trimmer pads on the v2 probe's main board"
FILED_R23 = "designdb/file_designs.py, 2026-12-25, v1's gate on Linux and its magnet's gradient"
FILED_R24 = "designdb/file_designs.py, 2026-12-25, the v1 magnet's gradient models"
FILED_R25 = "designdb/file_designs.py, 2026-12-25, the wall check every printed part must pass"
FILED_R26 = "designdb/file_designs.py, 2026-12-26, no thin walls in v2's insertion guide"
FILED_R9 = "designdb/file_designs.py, 2026-12-23, the v1 magnet's insertion guide"


def tracked(*paths, exclude=()) -> list[str]:
    out = [p for p in git("ls-files", "--", *paths).splitlines() if p]
    return [p for p in out if not any(x in p for x in exclude)]


def view(vtype, files, note, bound=True, generated_dir=None, filed=FILED, **kw) -> dict:
    spec = {"type": vtype, "files": files, "bound": bound, "provenance": {"from": filed, "note": note, **kw}}
    if generated_dir:
        spec["generated_dir"] = generated_dir             # where a generated file (a check log) is filed
    return spec


def board(lib, cell, d, note, r="", filed=FILED) -> None:
    """A generated KiCad board: its project, checks, and the packages the board house worked from.
    ``r``: the re-spin suffix of the five views.  JLCPCB's order records and the assembler's location
    sheets are untracked (personal details, and the board house's own drawing), so never filed."""
    every = tracked(f"kicad/{d}", exclude=("-backups/", "JLCPCB_assembly_"))
    fab = [p for p in every if "/fabrication/" in p]
    asm = [p for p in every if "/assembly/" in p]
    chk = [p for p in every if p.endswith(("_drc.json", "_erc.json", ".gate.json"))]
    proj = [p for p in every if p.endswith((".kicad_pro", ".kicad_sch", ".kicad_pcb", ".kicad_dru", "-lib-table"))]
    drw = [p for p in every if p not in fab + asm + chk + proj]
    file_cell(lib, cell, {
        "kicad" + r: view("kicad", proj, "the KiCad project as generated by generate_kicad_projects.py (nmr_v1/board_generator); "
                          "its library tables point at kicad/libraries (nmr_v1/kicad_libraries)", filed=filed),
        "checks" + r: view("checks", chk, "KiCad DRC and ERC reports and the build gate's verdict for this board", filed=filed),
        "fabrication" + r: view("fabrication", fab, "Gerber X2 and Excellon, as zipped for the board house", filed=filed),
        "assembly" + r: view("assembly", asm, "JLCPCB BOM and CPL (top, bottom, both) and the full BOM", filed=filed),
        "drawing" + r: view("drawing", drw, "schematic and layout plots", filed=filed),
    }, bom=[f"{lib}/board_generator", f"{lib}/kicad_libraries"], note=note)


def v2_board(lib, cell, d, note, extra_drawings=(), filed=FILED_R2, extra=None, r="") -> None:
    """A v2 board, laid out and checked: its project, its checks, its plots.  No fabrication or assembly
    package yet (nmr_v2/nmr_system pending).  ``extra``: more views (the AFE's simulations); ``r``: the
    re-spin suffix of the three views."""
    every = tracked(f"kicad/{d}", exclude=("-backups/",))
    chk = [p for p in every if p.endswith(("_drc.json", "_erc.json", ".pcb_check.json", ".sch_check.json",
                                            ".place_check.json"))]
    proj = [p for p in every if p.endswith((".kicad_pro", ".kicad_sch", ".kicad_pcb", ".kicad_dru", "-lib-table"))]
    drw = [p for p in every if p not in chk + proj] + list(extra_drawings)
    file_cell(lib, cell, {
        "kicad" + r: view("kicad", proj, "the KiCad project as generated by generate_kicad_v2.py (nmr_v2/board_generator); "
                          "its library tables point at kicad/libraries (nmr_v2/kicad_libraries)", filed=filed),
        "checks" + r: view("checks", chk, "ERC, DRC with schematic parity, the schematic-layout check and their counts "
                           "(.sch_check.json, .pcb_check.json)", filed=filed),
        "drawing" + r: view("drawing", drw, "schematic and layout plots", filed=filed),
        **(extra or {}),
    }, bom=[f"{lib}/board_generator", f"{lib}/kicad_libraries"], note=note)


def firmware(lib, note, r="", filed=FILED, extra_tests=(), pkg_r=None, pkg_filed=None, tools_r="", tools_filed=None, doc_r="", doc_filed=None) -> None:
    """The host software.  ``r``: the re-spin suffix of the views whose bytes changed (firmware and
    checks); results are unchanged and keep their name.  ``pkg_r``, ``tools_r``, ``doc_r``: the package's,
    the tools' and the write-ups' own suffixes, when they alone have changed again."""
    pkg_r, pkg_filed = pkg_r or r, pkg_filed or filed
    file_cell(lib, "firmware", {
        "firmware" + pkg_r: view("firmware", tracked("nmr_ad3", "pyproject.toml"),
                         "the host package that runs the AD3 (device layer and safe state, record and demodulation, "
                         "CPMG, preparation sequences, 2-D experiments, calibration) and its native record reader "
                         "(nmr_ad3/native/nmr_record.c); f0 is a parameter, defaulting to v1's 18.292 MHz",
                         filed=pkg_filed),
        "tools" + tools_r: view("tools", tracked("labs"), "bench utilities: probe tuning, receiver check",
                                 filed=(tools_filed or pkg_filed) if tools_r else FILED),
        "checks" + r: view("checks", tracked(*(f"tests/test_{t}.py" for t in
                                               ("calib", "cpmg", "device", "pathways", "prep", "record", "twod")
                                               + tuple(extra_tests))),
                           "the package's tests (python -m pytest tests)", filed=filed),
        "results": view("results", tracked(*(f"results/{r}" for r in (
            "cpmg_bench.json", "cpmg_loopback_report.json", "cpmg_loopback_verification.png", "cpmg_report_data.json",
            "calib_bench.json", "calib2_bench.json", "hahn_cpmg_bench.json", "pgse_bench.json", "pgste_bench.json",
            "t1_bench.json", "t2t2_bench.json", "twod_bench.json", "wp4_record_bench.json", "s3_record_stream_c.json"))),
            "bench runs on the AD3: CPMG, calibration, Hahn, PGSE/PGSTE, T1, T2-T2, 2-D, the record stream"),
        "doc" + doc_r: view("doc", ["docs/Software_Interface_Scope.md", "docs/Preparation_Acquisition_Sequences.md",
                            "docs/CPMG_Software_Architecture.html", "docs/CPMG_Software_Architecture.template.html"],
                    "the software's scope, the sequences, and the CPMG architecture report", filed=(doc_filed or filed) if doc_r else FILED),
    }, note=note)


def nmr_v1() -> None:
    L = "nmr_v1"
    write_json(design_dir() / L / "lib.json", {
        "library": L, "status": "fabricated",
        "project": "the EECS 397 NMR system as fabricated: four K&J BX044-N52 bars in a printed Halbach holder "
                   "(B0 429.6 mT, f0 18.29 MHz), the AFE transceiver and gradient board, the two probe boards, the "
                   "printed base, and the AD3 host software",
        "note": "Boards exported 2026-10-20/21 (JLCPCB order record dated 10-21, not filed: it holds a contact's "
                "details); printed parts exported 2026-10-22 for JLC3DP.  Every design file is unchanged since but "
                "the AFE, re-spun as rev 4 for its reorder (2026-11-07: the bridge logic on +3V3_AD3, an input "
                "capacitor for the +5 V LT3042) and with the probe main board given thermal reliefs (2026-12-23: AFE "
                "rev 4.1, probe main rev 3.1, not yet fabricated); the procurement lists were added 10-31.  "
                "Superseded attempts: "
                "design/ATTEMPTS.md."})
    file_cell(L, "halbach_magnet", {
        # (the first "model" and "model_r2" stay filed, unbound: geometry.py now has the insertion guide's screws too; and so do
        # "model_r3" and the first "results", without the static gradient)
        "model_r4": view("model", [f"magnet_holder/{f}.py" for f in ("simulate_b0", "geometry", "model_v1_gradient",
                                                                     "model_v1_pulse_length", "model_v1_size_scaling",
                                                                     "geometry_rev4")],
                      "as model_r3 (B0 from the holder's own pocket positions, forces, tolerances), plus the static gradient "
                      "(doc sections 5.9 to 5.11): what a perfect magnet and misplaced bars read, longer pulses, and the "
                      "magnet's size, with the v2 module that one imports; it checks itself against nmr_v2/halbach_magnet's "
                      "results", filed=FILED_R24),
        "results_r2": view("results", ["results/magnet_holder_b0.json", "results/magnet_holder_b0.png",
                                       *(f"results/magnet_v1_{n}.{e}" for n in ("gradient", "pulse_length", "size_scaling")
                                         for e in ("json", "png")),
                                       *(f"measurements/v1_bringup/2026-12-24_gradient/{n}.json" for n in ("grad1", "grad2", "low1"))],
                        "B0 429.6 mT, f0 18.29 MHz, the spread over the water sample; the static gradient models' runs, and "
                        "the three diffusion scans they are compared with", filed=FILED_R24),
        # (the first "doc" and "doc_r2" to "doc_r5" stay filed, unbound: corrected 2026-11-08, the guide, the measured field and
        # sections 5.9 to 5.11 added since)
        "doc_r6": view("doc", ["docs/Halbach_Magnet_and_Coil_Analysis.md"], "the magnet and RF coil analysis; section 5 is this "
                       "magnet, 5.8 its insertion guide, 5.9 to 5.11 its static gradient: the design's own, not misplaced bars; "
                       "longer pulses; the magnet's size", filed=FILED_R23),
    }, note="Four K&J BX044-N52 bars (1 x 1/4 x 1/4 in) at Rc 9.099 mm, held by nmr_v1/magnet_holder.")
    file_cell(L, "magnet_holder", {
        # (the first "source", "cad", "drawing" and "checks" stay filed, unbound: the holder as printed, 2026-10-22,
        # without the insertion guide's screw holes; and so do the "_r2" and first "guide_" views, whose guide had its
        # screws between the pockets, where a steel key comes too near the bars when the guide is taken off)
        "source_r3": view("source", [f"magnet_holder/{f}" for f in ("geometry.py", "build_holder.py", "check_fit.py",
                                                                    "render_holder.py", "jig_v1.py", "build_jig_v1.py",
                                                                    "check_jig_v1.py", "render_jig_v1.py",
                                                                    "model_v1_assembly.py")],
                          "geometry.py holds the holder's dimensions, jig_v1.py the guide's; build123d writes the solids",
                          filed=FILED_R9),
        "cad_r3": view("cad", ["magnet_holder/out/halbach_holder.step", "magnet_holder/out/halbach_holder.stl"],
                       "the holder with two ears and four M3 tap-drill holes for the guide, otherwise as printed; "
                       "not yet printed", filed=FILED_R9),
        "drawing_r3": view("drawing", ["results/magnet_holder_views.png"], "views, the z = 0 section, the engraved face",
                           filed=FILED_R9),
        "checks_r3": view("checks", [(CHECK_LOGS / "magnet_holder_check_fit_r3.py.log", "magnet_holder/check_fit.py, run 2026-12-23")],
                          "the fit checks on the built solid", generated_dir="check_fit", filed=FILED_R9),
        "guide_cad_r2": view("cad", [f"magnet_holder/out/v1_{p}.{e}" for p in ("guide", "push_rod") for e in ("step", "stl")],
                          "the insertion guide and the push rod, PA12; not yet printed", filed=FILED_R9),
        "guide_drawing_r2": view("drawing", ["results/magnet_holder_v1_guide.png"], "the guide in use, in section, its loading "
                              "face, and the pull on each bar", filed=FILED_R9),
        "guide_results": view("results", ["results/magnet_v1_assembly.json"], "each bar slid in with the ones before it seated: "
                              "up to 16.6 N sideways, push 5-10 N; and two loose bars' pull against their gap", filed=FILED_R9),
        "guide_checks_r2": view("checks", [(CHECK_LOGS / "magnet_holder_check_jig_v1_r2.py.log", "magnet_holder/check_jig_v1.py, run 2026-12-23")],
                             "41 checks, all passing: the loads, the plug, every bar from channel to pocket, the rod, the screws, "
                             "the letters, and the checks that must fail", generated_dir="check_jig", filed=FILED_R9),
    }, note="PA12, printed; the rev-3 holder of docs/Halbach_Magnet_and_Coil_Analysis.md section 5.  The one in use is the first "
            "\"cad\", without the guide's holes.")
    file_cell(L, "system_base", {
        # (the first "source", "cad", "drawing" and "checks" stay filed, unbound: the tiles as printed, whose
        # end walls have holes for the joint's screws, not slots)
        "source_r2": view("source", tracked("base/geometry.py", "base/build_base.py", "base/check_fit.py",
                                         "base/render_base.py", "base/insert_drawing.py"), "the two-tile printed base plate, its "
                          "joint's screws dropped in from the underside", filed=FILED_R11),
        "cad_r2": view("cad", tracked("base/out/base_tile_A.step", "base/out/base_tile_A.stl", "base/out/base_tile_B.step",
                                   "base/out/base_tile_B.stl"), "the two SLA tiles, with the drop-in joint; not yet printed", filed=FILED_R11),
        "drawing_r2": view("drawing", tracked("base/out/base_tile_A_inserts.pdf", "base/out/base_tile_A_inserts.png",
                                           "base/out/base_tile_B_inserts.pdf", "base/out/base_tile_B_inserts.png",
                                           "results/base_layout.png"), "insert drawings for the print order, layout",
                           filed=FILED_R11),
        "checks_r2": view("checks", ["results/base_fit.json",
                                  (CHECK_LOGS / "base_check_fit_r2.py.log", "base/check_fit.py, run 2026-12-23")],
                       "the base's fit checks, the joint's assembly included", generated_dir="check_fit",
                       filed=FILED_R11),
    }, note="Carries the AD3, the AFE board, the probe and the magnet holder (its inserts take the holder's feet).")
    # board_generator and the three boards: filed 2026-11-01 from the bytes the boards were fabricated from.
    # pcbgen has moved on for the AFE v2 (2026-11-03: the layer count, search windows, a via's landing),
    # and the full build the gate asks for rewrote the three boards' files with new UUIDs; their copper is
    # unchanged (every track, via, footprint position and zone compared with the fabricated files).  So
    # the probe boards are not re-filed: file_cell would refuse the new bytes, and the records keep the
    # old ones.  The AFE was re-spun as rev 4 for its reorder (2026-11-07, docs/Minimal_RF_Frontend_Analysis.md
    # section 12.8): its _r2 views and board_generator's source_r2.  Thermal reliefs (2026-12-23, section
    # 12.9) made AFE rev 4.1 (_r3), probe main rev 3.1 (_r2) and source_r3; a power LED on each
    # battery rail (2026-12-23, section 12.10) made AFE rev 4.2 (_r4) and source_r4; and longer
    # transformer pads (2026-12-23, section 12.11) AFE rev 4.3 (_r5), probe main rev 3.2 (_r3) and source_r5; and the
    # label of the probe's pin 8 (section 12.12) probe main rev 3.3 (_r4) and source_r6.  The last are bound (source_r9, the same generators,
    # for source_r6); the rest stay filed.
    file_cell(L, "board_generator", {
        # (the first "source" and "source_r2" to "source_r5" stay filed, unbound: the generators of rev 3, AFE rev 4, 4.1, 4.2, 4.3;
        # and "source_r6", whose tools/check_gate.py refused on Linux a gate record made on Windows; and "source_r7", whose
        # tools/wall_check.py took a printed wall down to 0.8 mm; and "source_r8", whose wall check still named v2's insertion guide
        # as not ready to print.  The generators are still source_r6's)
        "source_r9": view("source", ["generate_kicad_projects.py", *tracked("pcbgen"),
                                     *(f"tools/{t}.py" for t in ("check_gate", "check_gradient_logic",
                                                                 "check_schematic_layout", "engraving", "hand_parts",
                                                                 "jlc_parts", "wall_check"))],
                          "the generator as it built AFE rev 4.3 and probe main rev 3.3 (pin 8's label, longer transformer pads, on "
                          "4.2's power LEDs and the thermal reliefs of 4.1 and 3.1; the revisions in pcbgen/project.py) and the aux "
                          "board, unchanged; pcbgen as it now is, shared with nmr_v2/board_generator; source_r6 but for the "
                          "commit gate (tools/check_gate.py), which now takes a record made on Windows or Linux, and the printed "
                          "parts' wall check (tools/wall_check.py), at 0.9 mm and over every part, none of them held back any more", filed=FILED_R26),
        "checks": view("checks", tracked(*(f"tests/test_{t}.py" for t in
                                            ("fab", "fabrication", "hand_parts", "jlc_parts", "sources"))),
                       "the fabrication, assembly and sourcing tests"),
    }, note="Changing it requires a full KiCad build before committing (the pre-commit gate).")
    # (the AFE is not re-filed either: its record keeps rev 4.3's bytes (_r5).  The build that made probe main
    # rev 3.3 wrote the same AFE, with new UUIDs.  Compared again 2026-12-25: every track, via, pad, drill, label
    # and zone outline is the same; three pours on In2.Cu lost 0.26 and gained 0.04 mm2, no edge moved over 0.07 mm)
    # (the aux board is not re-filed: its record keeps the fabricated bytes.  Compared 2026-12-25: the rebuilt file has
    # the same tracks, via, pads, drills, outline and labels; what differs is UUIDs, their order in the Gerbers, KiCad
    # 10.0.8 for 10.0.6, two design rules for connectors it does not have, and its header's line in the full BOM)
    board(L, "probe_main", "NMR_Probe_Main",
          "Probe main board rev 3.3 (2026-12-23, not yet fabricated): rev 3.2 with the label of J_AFE_CTRL's pin 8 corrected from "
          "nc to TRG (section 12.12).  Rev 3.2: rev 3.1 with the transformer's pads lengthened for "
          "hand soldering (docs/Minimal_RF_Frontend_Analysis.md section 12.11), itself rev 3 with thermal reliefs (section "
          "12.9), the circuit, parts and placement unchanged: the coil, its balanced match at 18.29 MHz, the ADGS5412 "
          "duplexer and the bottom z-gradient winding.  Rev 3's views (kicad, checks, fabrication, assembly, drawing), as "
          "fabricated, rev 3.1's (_r2) and rev 3.2's (_r3) stay filed, unbound.",
          r="_r4", filed=FILED_R15)
    file_cell(L, "kicad_libraries", {
        # (NMR_AD3_Adapter, the BNC adapter's symbols, belongs to neither system's filed boards)
        # (kicad/libraries now also holds v2's NMR_v2 symbols and footprints: nmr_v2/kicad_libraries)
        # (the first "library" stays filed, unbound: KiCad's stock LFCSP-24 has since moved its pin-1 mark;
        # "library_r2", which lacks the power LED's symbols, and "library_r3", with the transformers' short pads)
        "library_r4": view("library", tracked("kicad/libraries", exclude=("NMR_v2", "NMR_v15", "NMR_AD3_Adapter")), "NMR_Custom footprints and "
                           "symbols, with the power LED's and the transformers' longer pads", filed=FILED_R11),
    })
    # firmware: filed 2026-11-01 from the bytes bench-tested on 2026-10-20 (WP1-WP6) and frozen.  nmr_ad3
    # has moved on for v2 (prep.py's DigitalOut timer), so v1's cell is not re-filed; file_cell would
    # refuse the new bytes, and the record keeps the old ones.  v1's filed checks pass against the new
    # package (2026-11-02: 94 passed, 2 skipped), because v1's default timer is unchanged.
    file_cell(L, "nmr_system", {
        # (the first "doc" and "doc_r2" to "doc_r8" stay filed, unbound: the RF front end's write-up has since
        # gained rev 4 to 4.3 and the base's new joint; "procurement" named a value no v1 board has used since rev 4, and
        # "procurement_r2" lacks the power LED)
        "doc_r9": view("doc", ["docs/Build_v1.md", "docs/AD3_NMR_Feasibility_Analysis.md", "docs/Minimal_RF_Frontend_Analysis.md"],
                       "how to build it, and why the system is built this way; the AFE's rev 4 in section 12.8, the "
                       "thermal reliefs in 12.9, the power LEDs in 12.10, the transformer pads "
                       "in 12.11, the probe's pin 8 label in 12.12, the base's drop-in joint in 13", filed=FILED_R19),
        "procurement_r3": view("procurement", tracked("kicad/sourcing.json", "kicad/parts_catalog.json", "kicad/lcsc_choices.json",
                                                    "kicad/lcsc_choices.md", "kicad/hand_parts.csv", "kicad/carts"),
                            "parts JLCPCB placed, the parts it would not (with sources), and the carts", filed=FILED_R10),
    }, bom=[f"{L}/{c}" for c in ("halbach_magnet", "magnet_holder", "system_base", "afe_board", "probe_main",
                                  "probe_aux_top", "firmware")],
        note="The fabricated system.  Bought, not designed: the Analog Discovery 3, the bars, the 2929SQ coil.")


def nmr_v2() -> None:
    L = "nmr_v2"
    write_json(design_dir() / L / "lib.json", {
        "library": L, "status": "designed, not built",
        "project": "the eight-bar redesign: eight 1/4 x 1/4 x 2 in N45 bars on two radii in an aluminium holder "
                   "(B0 387.5 mT, f0 16.50 MHz, 1,657 ppm over the water), a thermostat, and a laminated 3-D "
                   "gradient stack in the holder's plus-shaped slot",
        "note": "Magnet, holder, thermostat and gradient stack are designed and checked to the level each record "
                "states (2026-11-01); the four probe boards are laid out, ERC/DRC/parity clean, and their copper's "
                "field measured (2026-11-02); the firmware is v1's but for its split sequences' timer (DigitalOut, "
                "since v2's W2 is the gradient drivers' carrier); the AFE v2's schematic is drawn and checked "
                "(2026-11-02) and its board laid out and routed on six layers (2026-11-03).  The top cell's pending "
                "list is what v2 does not have yet.  Superseded attempts: design/ATTEMPTS.md."})
    mh = "magnet_holder"
    file_cell(L, "halbach_magnet", {
        # (the 2026-11-01 "model" and "model_r2" stay filed, unbound: geometry.py has the v1 insertion guide's screws since)
        "model_r3": view("model", [f"{mh}/{f}" for f in ("model_long_rods.py", "model_rod_octet.py", "model_octet_radii.py",
                                                       "model_octet_axial.py", "model_octet_split.py", "model_octet_tolerance.py",
                                                       "model_octet_forces.py", "plot_long_rods.py", "geometry.py")],
                      "the four- and eight-bar models, the two-radius ring, the f0 choice, split halves, tolerances, "
                      "forces; geometry.py (rev 3) supplies the sample and coil volumes", filed=FILED_R9),
        "results": view("results", [f"results/{f}" for f in ("magnet_long_rods.json", "magnet_rod_octet.json",
                                                              "magnet_octet_radii.json", "magnet_octet_axial.json",
                                                              "magnet_octet_split.json", "magnet_octet_tolerance.json",
                                                              "magnet_octet_forces.json", "magnet_long_rods_maps.json",
                                                              "magnet_long_rods_maps.png")],
                        "the recommended ring is magnet_octet_axial.json by_f0['16.5']"),
        # (the 2026-11-01 "doc", "doc_r2", "doc_r3" and "doc_r4" stay filed, unbound: the write-up has changed since)
        # ("doc_r5", filed before v2 had its own base, and "doc_r6", with the insertion guide's thin walls, stay filed, unbound)
        "doc_r7": view("doc", ["docs/Magnet_Rev4_Eight_Bar_Halbach.md"],
                       "the design write-up, with the thermostat's hardware as adopted for the AFE v2, the "
                       "diagonal clamps chosen (brass set screws on polyurethane pads), the assembly jig "
                       "drafted, its guide with no thin walls, and a handling warning", filed=FILED_R26),
    }, note="r_ax 13.099 mm, r_dg 13.408 mm: B0 387.5 mT, f0 16.501 MHz, 1,657 ppm over the water.")
    file_cell(L, "magnet_holder", {
        # (the 2026-11-01 "source" stays filed, unbound: its comments named spring plungers for the clamps;
        # the dimensions, the CAD and the checks are unchanged; and so do "source_r2",
        # which had no jig, "source_r3" and "source_r4": geometry.py has the v1 insertion guide's screws since; and "source_r5",
        # "jig_cad", "jig_drawing" and "jig_checks", whose guide had walls down to 0.4 mm and knife edges)
        "source_r6": view("source", [f"{mh}/{f}" for f in ("geometry_rev4.py", "build_holder_rev4.py", "check_fit_rev4.py",
                                                            "render_holder_rev4.py", "geometry.py", "jig_rev4.py",
                                                            "build_jig_rev4.py", "check_jig_rev4.py", "render_jig_rev4.py",
                                                            "model_octet_assembly.py")],
                          "geometry_rev4.py holds every dimension; build_holder_rev4.py (build123d) writes the three "
                          "parts; the clamps are brass set screws on polyurethane pads; jig_rev4.py and "
                          "build_jig_rev4.py the assembly jig, sized by model_octet_assembly.py, its guide with no wall under 1 mm", filed=FILED_R26),
        "cad": view("cad", [f"{mh}/out/rev4_{p}.{e}" for p in ("body", "plate_far", "plate_near") for e in ("step", "stl")],
                    "the wire-EDM aluminium body and the two printed PA12 end plates"),
        "drawing": view("drawing", ["results/magnet_holder_rev4_views.png"], "views and sections"),
        "jig_cad_r2": view("cad", [f"{mh}/out/rev4_jig_{p}.{e}" for p in ("guide", "rod", "cradle") for e in ("step", "stl")],
                        "the assembly jig, printed PA12: the guide with eight channels and keeper-pin holes open to the "
                        "end face, the push rod, the cradle; no wall under 1 mm; not printed", filed=FILED_R26),
        "jig_drawing_r2": view("drawing", ["results/magnet_holder_rev4_jig.png"], "the jig on the holder, the guide's "
                            "loading face, and the loads per stage of filling", filed=FILED_R26),
        "jig_results": view("results", ["results/magnet_octet_assembly.json"], "each bar slid in with the ones before "
                            "it seated: push 6-15 N (friction 0.2-0.5), draw-in at most 0.6 N, seated bars pushed "
                            "out by up to 2.3 N", filed=FILED_R6),
        "checks": view("checks", [(CHECK_LOGS / "magnet_holder_check_fit_rev4.py.log", "magnet_holder/check_fit_rev4.py, run 2026-11-01")],
                       "167 checks, all passing: placement against the field model, seats, webs, clamps, feet, the "
                       "thermostat's hole, the gradient stack's envelope, and the checks that must fail", generated_dir="check_fit"),
        "jig_checks_r2": view("checks", [(CHECK_LOGS / "magnet_holder_check_jig_rev4_r2.py.log",
                                       "magnet_holder/check_jig_rev4.py, run 2026-12-26")],
                           "64 checks, all passing: the loads, channels over the pockets, webs, keeper pins, the rod's "
                           "stop, the cradle's seats, the arrows, and the checks that must fail", generated_dir="check_jig",
                           filed=FILED_R26),
    },
        note="Its pocket radii are asserted equal to the field model's; its NTC hole to the thermostat model's best site.")
    file_cell(L, "thermostat", {
        # (the 2026-11-01 "model" stays filed, unbound: geometry_rev4.py's comments have changed since)
        "model_r2": view("model", [f"{mh}/model_octet_thermal.py", f"{mh}/model_octet_thermostat.py", f"{mh}/geometry_rev4.py"],
                         "thermal expansion, heat from the slot, the thermostat's cooling, heaters, sensor site and loop",
                         filed=FILED_R5),
        "results": view("results", ["results/magnet_octet_thermal.json", "results/magnet_octet_thermostat.json",
                                    "results/magnet_octet_thermostat.png"], "section 13 of the magnet doc"),
    }, note="Modelled, not built: two film heaters on the x faces, a fan, an NTC in the body, PI or MPC in the host.")
    model = ["gradients/targetfield.py", "gradients/model_gradient_study.py", "gradients/model_gradient_stack.py",
             "gradients/cut_stack_traces.py", "gradients/draw_plus_slot.py", f"{mh}/geometry_rev4.py"]
    results = ["results/gradient_study.json", "results/gradient_stack.json", "results/gradient_traces.json",
               "results/gradient_traces.png", "results/gradient_plus_slot.png"]
    file_cell(L, "gradient_stack", {
        # the r2 views add the windings as board elements and the laid-out boards' field; the 2026-11-01
        # views stay filed (their "doc" and "model" are left out here: Gradient_Set_3D.md and
        # geometry_rev4.py have changed since), and so do "doc_r2" (left out: section 8's drivers have
        # changed since) and "model_r2" (left out: geometry_rev4.py's comments have changed since)
        "model_r3": view("model", model + ["gradients/stack_copper.py", "gradients/check_layout_field.py"],
                         "as model_r2: the windings cut into board elements with Gz's links drawn half by half "
                         "(stack_copper.py) and Biot-Savart over the laid-out boards' leads and links "
                         "(check_layout_field.py); geometry_rev4.py as the holder now has it", filed=FILED_R5),
        "results_r2": view("results", results + ["results/gradient_copper.json", "results/gradient_layout_field.json"],
                           "as results, plus the elements, pins and links the boards were cut from, and the field with "
                           "every lead and link: Gz 124.8 mT/m/A 4.61 %, Gx 325.6 4.20 %, Gy 251.5 4.42 %", filed=FILED_R2),
        "doc_r3": view("doc", ["docs/Gradient_Set_3D.md"], "the gradient set's write-up, with the laid-out boards "
                       "and the drivers as voltage sources (section 8)", filed=FILED_R2),
        "results": view("results", results, "allocation T4 cut into traces: Gz 131, Gx 325, Gy 248 mT/m/A, each within "
                        "5 %, 0 DRC errors", bound=False),
    }, note="Board 1 (4 layers, with the RF coil) carries Gz; boards 2x and 2y (2 layers each) Gx and Gy.  Laid out as "
            "nmr_v2/probe_main, probe_aux, grad_x and grad_y: with every lead and link each gradient is within 5 %.")
    file_cell(L, "board_generator", {
        # (the first "source" and "source_r2" to "source_r9" stay filed, unbound: afe_v2_layout.py
        # has since laid out the AFE v2, on a pcbgen that takes six layers; and v1's AFE rev 4 (2026-11-07)
        # and its and the probe's thermal reliefs (2026-12-23) changed pcbgen; the AFE v2 was
        # rebuilt with its power LEDs, thermal reliefs and longer transformer pads on 2026-12-23, and the probe's
        # main board with the reliefs and the pads; v2's other boards were not; nor "source_r10": the probe's
        # trimmer has longer pads since)
        "source_r11": view("source", ["generate_kicad_v2.py", "probe_v2_boards.py", "probe_v2_interface_sketch.py",
                                     "afe_v2_schematic.py", "afe_v2_layout.py", *tracked("pcbgen")],
                          "the four v2 boards' schematics (generate_kicad_v2.py) and layouts (probe_v2_boards.py); the "
                          "probe-AFE interface sketch; the AFE v2's schematic (afe_v2_schematic.py) and its placement "
                          "and routing on six layers (afe_v2_layout.py); and pcbgen as it now is, with the layer "
                          "count, search windows and a via's landing check that the AFE v2 needed, and v1's AFE "
                          "rev 4 (pcbgen/afe_board.py, AFE_REV in pcbgen/project.py; nmr_v1/board_generator "
                          "source_r2) thermal reliefs (its source_r3) power LEDs (its source_r4) and longer transformer pads (its source_r5) and the probe's pin 8 label (its source_r6)", filed=FILED_R22),
    }, bom=["nmr_v1/board_generator", f"{L}/gradient_stack"],
        note="Run with KiCad's Python: generate_kicad_v2.py [main aux gx gy afe] [--afe-pcb].  The windings' "
             "footprints come from results/gradient_copper.json (nmr_v2/gradient_stack); generate_kicad_projects.py "
             "and tools/ are v1's (nmr_v1/board_generator); pcbgen is this cell's.")
    file_cell(L, "kicad_libraries", {
        # (the first "library", "library_r2" and "library_r3" stay filed, unbound: NMR_v2.kicad_sym has since
        # grown the gradient drivers' parts, and NMR_Custom's LFCSP-24 moved its pin-1 mark; nor
        # "library_r4": NMR_Custom and NMR_v2_AFE have the power LED's symbols since; nor "library_r5": the
        # transformers' pads are longer since; nor "library_r6": NMR_v2_Custom has the trimmer with longer pads since)
        "library_r7": view("library", tracked("kicad/libraries", exclude=("NMR_v15", "NMR_AD3_Adapter")), "NMR_Custom (v1's, the same bytes), NMR_v2 (the "
                           "winding elements as net-tie footprints, the M2 slot, the trimmer with pads to hand-solder, the v2 symbols, the AFE v2's "
                           "parts with the gradient drivers') and NMR_v2_AFE (v1's symbols plus the controller's "
                           "rails)", filed=FILED_R22),
    })
    v2_board(L, "probe_main", "NMR_v2_Probe_Main",
             "Board 1 below the coil (4 layers, 0.6 mm): the 2929SQ coil and its balanced match at 16.50 MHz, v1's "
             "ADGS5412 duplexer, balun and clamp, the bottom Gz winding, three gradient channels' RF chokes, the "
             "thermostat's pass-throughs; the AFE interface in one window on the rear edge (RX, TX+, TX- SMAs, the "
             "control IDC, J_GRAD: Micro-Fit 2x5, pins k and k+5 a pair: Gz, Gx, Gy, heater, NTC).  The balun's "
             "pads were lengthened, and every pad but the switch's given thermal reliefs, for hand soldering on "
             "2026-12-23, and the trimmer's pads were lengthened on 2026-12-25; the first views, _r2 (without the "
             "reliefs) and _r3 (short trimmer pads) stay filed, unbound.",
             extra_drawings=["results/probe_v2_interface.png"], filed=FILED_R22, r="_r4")
    v2_board(L, "probe_aux", "NMR_v2_Probe_Aux", "Board 1 above the coil, mounted turned over: the top Gz winding, "
             "the three stacking headers, the pins to the Gx and Gy boards above.")
    v2_board(L, "grad_x", "NMR_v2_Grad_X", "Board 2x (2 layers, 0.2 mm): the Gx winding and its two pins; one design "
             "above and below the coil.")
    v2_board(L, "grad_y", "NMR_v2_Grad_Y", "Board 2y (2 layers, 0.2 mm): the Gy winding and its two pins; one design "
             "above and below the coil.")
    sims = ["simulate_bipolar_gradient_driver.py", "simulate_pwm_gradient_driver.py", "simulate_voltage_gradient_driver.py",
            "simulate_driver_components.py", "simulate_rx_v2_retune.py", "simulate_rx_a2.py", "simulate_bandpass_retune.py",
            "simulate_gali74_ltc6269_ltspice.py", "simulate_inductor_trapezoid_gradient.py"]
    # (its 2026-11-02 "kicad", "checks" and "drawing" stay filed, unbound: the schematic alone)
    v2_board(L, "afe", "NMR_v2_AFE",
             "The AFE v2: the RP2354A controller, its supplies, set-point DAC, safety gating and thermostat; three "
             "voltage-mode gradient drivers on W2's carrier; v1's RF with the receiver's band-pass retuned to "
             "16.50 MHz; a power LED on each incoming supply.  461 parts on 18 sheets, ERC 0/0, every new IC's pins checked against its datasheet "
             "(docs/AFE_v2_Controller.md sections 5, 11, 12).  Laid out on 134 x 186 mm, six layers, and routed: "
             "DRC 0 errors, 0 unconnected, parity 0 (section 13).  Pads joined through thermal "
             "reliefs, and the transformers' pads lengthened, for hand soldering.  The _r2 views, without the LEDs, and _r3, without the reliefs, stay filed, "
             "unbound.",
             filed=FILED_R11, r="_r4", extra={
                 "model": view("model", sims, "the gradient driver's four designs (hysteretic, PWM current loop, "
                               "voltage mode with ideal blocks, with its actual parts) and the receiver at 16.50 MHz, "
                               "with the v1 modules they import; LTspice", filed=FILED_R3),
                 "results": view("results", tracked("results/bipolar_gradient_driver.json", "results/bipolar_gradient_driver.png",
                                                    "results/pwm_gradient_driver.json", "results/pwm_gradient_driver.png",
                                                    "results/pwm_gradient_driver_robust.json",
                                                    "results/pwm_gradient_driver_sweep.json",
                                                    "results/voltage_gradient_driver.json", "results/driver_components.json",
                                                    "results/rx_v2_retune.json", "results/rx_a2.json"),
                                 "the drivers' runs (with parts, Gx calibrated: -0.042 %, -75 dB) and the receiver "
                                 "retune (62.0 dB at 16.50 MHz, 0.42 dB across 15.97-17.01 MHz)", filed=FILED_R3)})
    # (the 2026-11-01 "firmware" and "checks" stay filed, unbound: v1's bytes)
    firmware(L, "v1's host software, run at f0 = 16.50 MHz (a parameter), but for prep.py: v2's split sequences "
                "time their gap with DigitalOut and DigitalIn's detector (Preparation(timer=\"digital\")), "
                "because v2's W2 is the gradient drivers' PWM carrier (docs/AFE_v2_Controller.md section 9).",
             r="_r6", filed=FILED_R21, extra_tests=("prep_v2", "thermometer", "w1_hold"),
             # DIO12 holds W1 on through the 90, for the adapter that switches W1 off in receive; before that (_r5,
             # FILED_R19) W1's gate closed at its true zero; before that (_r4) the T1 sweep on real spins, the room thermometer; before that (_r3, FILED_R14) the helper's build finds
             # any Visual Studio, and the tools default to v1's measured frequency
             pkg_r="_r6", pkg_filed=FILED_R21, tools_r="_r2", tools_filed=FILED_R14, doc_r="_r6", doc_filed=FILED_R20)
    file_cell(L, "system_base", {
        "source": view("source", tracked("base_v2/geometry.py", "base_v2/build_base.py", "base_v2/check_fit.py", "base_v2/render_base.py",
                                         "base/geometry.py", "base/build_base.py", "tools/engraving.py"),
                       "the four-tile printed base and the fan's stand, with the v1 modules they import", filed=FILED_R13),
        "cad": view("cad", tracked(*(f"base_v2/out/{n}.{e}" for n in ("base_tile_v2_A", "base_tile_v2_B", "base_tile_v2_C",
                                                                    "base_tile_v2_D", "fan_stand_v2") for e in ("step", "stl"))),
                    "the four SLA tiles and the fan's stand; not printed", filed=FILED_R13),
        "drawing": view("drawing", tracked(*(f"base_v2/out/base_tile_v2_{t}_inserts.pdf" for t in "ABCD"), "results/base_v2_layout.png"),
                        "insert drawings for the print order, layout", filed=FILED_R13),
        "checks": view("checks", ["results/base_v2_fit.json", "base_v2/out/marks.json",
                                  (CHECK_LOGS / "base_v2_check_fit.py.log", "base_v2/check_fit.py, run 2026-12-23")],
                       "the base's 367 fit checks and its engraving's", generated_dir="check_fit", filed=FILED_R13),
    }, note="Carries the AD3, the AFE v2, the probe, the rev-4 magnet and the thermostat's fan.")
    file_cell(L, "nmr_system", {
        # (the 2026-11-01 "doc", "doc_r2", "doc_r3", "doc_r4", "doc_r5", "doc_r6", "doc_r7", "doc_r8", "doc_r9", "doc_r10", "doc_r11", "doc_r12" and "doc_r13" stay filed: the
        # write-ups have changed since)
        "doc_r14": view("doc", ["docs/Base_v2.md", "docs/Magnet_Rev4_Eight_Bar_Halbach.md", "docs/Gradient_Set_3D.md",
                               "docs/AFE_v2_Controller.md"],
                       "the system's design write-ups, and the AFE v2: controller, gradient drivers and RF as drawn, "
                       "and its board as laid out and routed (section 13); the holder's diagonal clamps chosen and its "
                       "assembly jig drafted, with a handling warning; the power LEDs, thermal reliefs and transformer pads; the base; the "
                       "insertion guide with no thin walls", filed=FILED_R26),
    }, bom=[f"{L}/{c}" for c in ("halbach_magnet", "magnet_holder", "thermostat", "gradient_stack", "probe_main",
                                  "probe_aux", "grad_x", "grad_y", "afe", "system_base", "firmware")],
        pending=[
            {"what": "the probe boards' fabrication and assembly packages",
             "why": "laid out and checked (nmr_v2/probe_main, probe_aux, grad_x, grad_y); no Gerbers, BOM or CPL yet"},
            {"what": "the AFE v2's fabrication and assembly packages",
             "why": "the board is laid out and routed on six layers (nmr_v2/afe: DRC 0 errors, 0 unconnected, "
                    "parity 0); no Gerbers, BOM or CPL yet.  Open: the CONFIRM values (docs/AFE_v2_Controller.md "
                    "section 11), the six-layer cost, the Micro-Fit's rating against Gz's 3.1 A with 0.6 mm "
                    "necks into its GX and GY pins, and DRC's six warnings (section 13)"},
            {"what": "the base's print, and its fan",
             "why": "nmr_v2/system_base is designed and fit-checked, not printed; the fan's dimensions are the usual "
                    "60 mm ones, not measured (docs/Base_v2.md)"},
            {"what": "the thermostat's hardware and its loop in the host software",
             "why": "modelled only (nmr_v2/thermostat); the probe carries its pass-throughs"},
            {"what": "the firmware's three gradient channels and its pre-emphasis, and W2 as the drivers' carrier",
             "why": "nmr_v2/firmware drives v1's one gradient channel; its split sequences already time their gap "
                    "with DigitalOut, but nothing configures the carrier yet and every scan's safe state puts W2 "
                    "to 0 V (docs/AFE_v2_Controller.md section 9)"},
        ], note="Designed, not built.")


def main() -> None:
    nmr_v1()
    nmr_v2()
    print("filed nmr_v1 and nmr_v2")


if __name__ == "__main__":
    main()
