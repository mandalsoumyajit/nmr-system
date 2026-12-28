"""Project files (.kicad_pro, library tables) with every DRC and ERC check enabled.

KiCad ships several checks set to "ignore" by default (missing courtyard,
footprint type mismatch, four-way junctions, single global labels, ...).  A
board that reports zero violations with those waived proves nothing about
them, so every check here is an error or a warning, and the generator fixes
what they find instead of waiving it.
"""

from __future__ import annotations

import json
import os
import pathlib
import time

DRC_SEVERITIES = {
    "annular_width": "error",
    "clearance": "error",
    "connection_width": "warning",
    "copper_edge_clearance": "error",
    "copper_sliver": "warning",
    "courtyards_overlap": "error",
    "creepage": "error",
    "diff_pair_gap_out_of_range": "error",
    "diff_pair_uncoupled_length_too_long": "error",
    "drill_out_of_range": "error",
    "duplicate_footprints": "error",
    "extra_footprint": "error",
    "footprint": "error",
    "footprint_filters_mismatch": "warning",       # KiCad default: ignore
    "footprint_symbol_mismatch": "error",
    "footprint_type_mismatch": "error",            # KiCad default: ignore
    "hole_clearance": "error",
    "hole_near_hole": "error",
    "hole_to_hole": "error",
    "holes_co_located": "error",
    "invalid_outline": "error",
    "isolated_copper": "warning",
    "item_on_disabled_layer": "error",
    "items_not_allowed": "error",
    "length_out_of_range": "error",
    "lib_footprint_issues": "warning",
    "lib_footprint_mismatch": "warning",
    "malformed_courtyard": "error",
    "microvia_drill_out_of_range": "error",
    "mirrored_text_on_front_layer": "error",
    "missing_courtyard": "error",                  # KiCad default: ignore
    "missing_footprint": "error",
    "net_conflict": "error",
    "nonmirrored_text_on_back_layer": "error",
    "npth_inside_courtyard": "warning",            # KiCad default: ignore
    "padstack": "warning",
    "pth_inside_courtyard": "warning",             # KiCad default: ignore
    "shorting_items": "error",
    "silk_edge_clearance": "warning",
    "silk_over_copper": "warning",
    "silk_overlap": "warning",
    "skew_out_of_range": "error",
    "solder_mask_bridge": "error",
    "starved_thermal": "error",
    "text_height": "warning",
    "text_thickness": "warning",
    "through_hole_pad_without_hole": "error",
    "too_many_vias": "error",
    "track_angle": "error",
    "track_dangling": "error",
    "track_not_centered_on_via": "warning",        # KiCad default: ignore
    "track_segment_length": "error",
    "track_width": "error",
    "tracks_crossing": "error",
    "tuning_profile_track_geometries": "warning",  # KiCad default: ignore
    "unconnected_items": "error",
    "unresolved_variable": "error",
    "via_dangling": "error",
    "zones_intersect": "error",
}

ERC_SEVERITIES = {
    "bus_definition_conflict": "error",
    "bus_entry_needed": "error",
    "bus_to_bus_conflict": "error",
    "bus_to_net_conflict": "error",
    "conflicting_netclasses": "error",
    "different_unit_footprint": "error",
    "different_unit_net": "error",
    "duplicate_reference": "error",
    "duplicate_sheet_names": "error",
    "endpoint_off_grid": "warning",
    "extra_units": "error",
    "footprint_filter": "warning",                 # KiCad default: ignore
    "footprint_link_issues": "error",
    "four_way_junction": "warning",                # KiCad default: ignore
    "global_label_dangling": "error",
    "hier_label_mismatch": "error",
    "label_dangling": "error",
    "label_multiple_wires": "warning",
    "lib_symbol_issues": "warning",
    "lib_symbol_mismatch": "warning",
    "missing_bidi_pin": "warning",
    "missing_input_pin": "warning",
    "missing_power_pin": "error",
    "missing_unit": "warning",
    "multiple_net_names": "warning",
    "net_not_bus_member": "warning",
    "no_connect_connected": "error",
    "no_connect_dangling": "error",
    "pin_not_connected": "error",
    "pin_not_driven": "error",
    "pin_to_pin": "warning",
    "power_pin_not_driven": "error",               # was explicitly ignored by the old generator
    "same_local_global_label": "warning",
    "similar_label_and_power": "warning",
    "similar_labels": "warning",
    "similar_power": "warning",
    "simulation_model_issue": "warning",           # KiCad default: ignore
    "single_global_label": "warning",              # KiCad default: ignore
    "unannotated": "error",
    "unconnected_wire_endpoint": "error",
    "unit_value_mismatch": "error",
    "unresolved_variable": "error",
    "wire_dangling": "error",
}


def library_uri(lib: pathlib.Path, proj_dir: pathlib.Path) -> str:
    """A library's path relative to the project, so the tables hold on any computer."""
    return "${KIPRJMOD}/" + pathlib.Path(os.path.relpath(lib, proj_dir)).as_posix()


def write_project(proj_dir: pathlib.Path, proj_name: str, sym_lib: pathlib.Path, fp_lib: pathlib.Path,
                  netclasses: list[dict], netclass_patterns: list[dict], rules: dict,
                  text_vars: dict | None = None) -> None:
    sym_table = (f'(sym_lib_table\n  (version 7)\n  (lib (name "NMR")(type "KiCad")(uri "{library_uri(sym_lib, proj_dir)}")'
                 f'(options "")(descr "EECS 397 NMR symbols"))\n)\n')
    fp_table = (f'(fp_lib_table\n  (version 7)\n  (lib (name "NMR_Custom")(type "KiCad")(uri "{library_uri(fp_lib, proj_dir)}")'
                f'(options "")(descr "EECS 397 NMR footprints for parts KiCad does not carry"))\n)\n')
    (proj_dir / "sym-lib-table").write_text(sym_table, encoding="utf-8")
    (proj_dir / "fp-lib-table").write_text(fp_table, encoding="utf-8")
    pro = {
        "board": {
            "design_settings": {
                "defaults": {"board_outline_line_width": 0.1, "silk_line_width": 0.12, "silk_text_size_h": 0.8,
                             "silk_text_size_v": 0.8, "silk_text_thickness": 0.12},
                "rule_severities": DRC_SEVERITIES,
                "rules": rules,
                "track_widths": [0.0] + sorted({nc["track_width"] for nc in netclasses}),
                "via_dimensions": [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.6, "drill": 0.3}],
            }
        },
        "erc": {"rule_severities": ERC_SEVERITIES},
        "net_settings": {
            "classes": netclasses,
            "meta": {"version": 4},
            "netclass_patterns": netclass_patterns,
        },
        "meta": {"filename": f"{proj_name}.kicad_pro", "version": 3},
        "schematic": {"drawing": {"default_line_thickness": 6.0}},
        "text_variables": text_vars or {},
    }
    write_retrying(proj_dir / f"{proj_name}.kicad_pro", json.dumps(pro, indent=2) + "\n")


def write_retrying(path: pathlib.Path, text: str, tries: int = 8) -> None:
    """Write a file that something else may hold for a moment: the checkout may be in a synced folder, which
    opens a file it sees change to sync it, and a rewrite inside that window fails with EINVAL
    (Errno 22) -- twice running for the aux board, whose pcbnew save lands under a second before."""
    for k in range(tries):
        try:
            path.write_text(text, encoding="utf-8")
            return
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(0.5 * (k + 1))


def netclass(name: str, track: float, clearance: float, via_d: float = 0.6, via_drill: float = 0.3,
             color: str = "rgba(0, 0, 0, 0.000)") -> dict:
    return {
        "bus_width": 12, "clearance": clearance, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
        "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
        "name": name, "pcb_color": color, "schematic_color": "rgba(0, 0, 0, 0.000)",
        "track_width": track, "via_diameter": via_d, "via_drill": via_drill, "wire_width": 6, "priority": 0,
    }


# ----------------------------------------------------------------------------- shared net classes
NETCLASSES = [
    netclass("Default", 0.25, 0.20),
    netclass("RF_HV", 0.50, 0.60, 0.8, 0.4, color="rgba(220, 60, 60, 0.800)"),     # coil tank: ~125 V peak
    netclass("RF", 0.40, 0.30, color="rgba(230, 140, 40, 0.800)"),
    netclass("GRAD", 1.20, 0.35, 1.0, 0.5, color="rgba(60, 120, 220, 0.800)"),     # gradient: 3.5 A pulses
    netclass("PWR", 0.40, 0.20, color="rgba(140, 60, 200, 0.800)"),
]
_PATTERNS = [
    ("RF_HV", ["COIL_*"]),
    ("RF", ["MATCH_*", "TX_*", "RX_*", "LNA_*", "BPF*", "W1_RF*", "CH1_RF*"]),
    ("GRAD", ["GRAD_*", "GBOT_*", "GTOP_*", "TO_AUX_*", "FROM_AUX_*", "AUX_*", "GRET_*", "SW_A", "SW_B",
              "L_EXT_OUT", "SHUNT_P", "+12V_GRAD"]),
    ("PWR", ["+*", "-*", "GND_*"]),
]
# KiCad matches patterns against the full (sheet-path) net name, so each short pattern is
# also given with a leading wildcard
NETCLASS_PATTERNS = [{"netclass": cls, "pattern": pat} for cls, pats in _PATTERNS for p in pats
                     for pat in (p, "*/" + p)]
# revision and date shared by the schematic title blocks and the board labels
REV = "3.0"
DATE = "2026-10-19"
# the AFE board's own revision (its schematic title blocks and board label): rev 4 runs the bridge
# logic on +3V3_AD3 and gives the +5 V LT3042 its own input capacitor; 4.1 adds thermal reliefs, the circuit unchanged;
# 4.2 adds an LED on each battery rail; 4.3 lengthens the transformers' pads for hand soldering;
# 4.4 corrects the EPC2152's footprint, mirrored until then (12 V on the gradient bridge's ground pins), carries the
# bridge's output current at full width, and lengthens the pads of the other SMD parts soldered by hand
AFE_REV = "4.4"
AFE_DATE = "2026-12-27"
# the probe's main board: rev 3 with thermal reliefs (3.1) and longer transformer pads (3.2), pin 8's label corrected (3.3) and longer pads for the trimmer and the other hand-soldered parts (3.4) (the aux board has no pours, and stays rev 3)
PROBE_MAIN_REV = "3.4"
PROBE_MAIN_DATE = "2026-12-27"

DESIGN_RULES = {
    "min_clearance": 0.15, "min_copper_edge_clearance": 0.30, "min_hole_clearance": 0.20,
    "min_hole_to_hole": 0.25, "min_track_width": 0.15, "min_via_diameter": 0.45,
    "min_via_annular_width": 0.10, "min_through_hole_diameter": 0.20, "min_silk_clearance": 0.05,
    "min_text_height": 0.6, "min_text_thickness": 0.08, "solder_mask_to_copper_clearance": 0.0,
}


def net_clearance_map() -> dict[str, float]:
    """{short-name pattern: clearance} for the router (first match wins, as in KiCad)."""
    by_name = {nc["name"]: nc["clearance"] for nc in NETCLASSES}
    return {p: by_name[cls] for cls, pats in _PATTERNS for p in pats}


def write_dru(proj_dir: pathlib.Path, proj_name: str, fine_pitch_refs: list[str]) -> None:
    """Custom rules: inside the courtyard of a fine-pitch part the pins themselves set the
    spacing (0.5 mm pitch LFCSP/DFN, EPC2152 bumps), so the net-class clearance (0.3 mm RF,
    0.6 mm coil) is relaxed to the fab minimum there and only there."""
    lines = ["(version 1)"]
    for ref in fine_pitch_refs:
        lines.append(f'(rule "fine pitch {ref}"\n  (condition "A.intersectsArea(\'ESC_{ref}\') && B.intersectsArea(\'ESC_{ref}\')")\n'
                     f"  (constraint clearance (min 0.15mm)))")
    # the 2x4 control header's pins stand 0.84 mm apart, too close for a spoke between them, so its inner
    # pins get one spoke per pour, outward: enough for the probe's supplies.  Every other pad needs two.
    for ref in ("J_PROBE_CTRL", "J_AFE_CTRL"):
        lines.append(f'(rule "one spoke {ref}"\n  (condition "A.memberOfFootprint(\'{ref}\') || B.memberOfFootprint(\'{ref}\')")\n'
                     "  (constraint min_resolved_spokes 1))")
    (proj_dir / f"{proj_name}.kicad_dru").write_text("\n".join(lines) + "\n", encoding="utf-8")
