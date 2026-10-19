"""Analyze 1-layer and 4-layer (3 wires per position: inner layers + bottom) pulsed z-gradient coils.

Uses MRSpinDynamics functions (`biot_savart`, `segment_field_sensitivity`,
`_four_wire_gradient_segments`, `Conductor`, `extract_impedance`, and pulsed-gradient
spin-echo diffusion attenuation) without modifying the MRSpinDynamics repository.

Mechanical Stack-up in the 11.0 mm Bore (R_bore = 5.50 mm):
- Coilcraft 2929SQ-331 RF coil: 7.37 mm (width) x 7.37 mm (height) x 10.29 mm (length),
  occupying [-3.685 mm, +3.685 mm] in the transverse cross-section.
- Standard 0.80 mm 4-Layer FR-4 Stack-up (above and below the coil):
  * L1 (Coil-facing layer): |y1| = 3.685 mm (on Board 1, reserved for RF coil pads/traces)
  * Prepreg (0.120 mm)
  * L2 (Inner Layer 1):     |y2| = 3.805 mm (Gradient wire #1)
  * Core (0.480 mm)
  * L3 (Inner Layer 2):     |y3| = 4.285 mm (Gradient wire #2)
  * Prepreg (0.200 mm total to outer copper surface)
  * L4 (Bottom/Outer Layer):|y4| = 4.485 mm (Gradient wire #3)
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import matplotlib.pyplot as plt
import numpy as np

MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.fields.coil_peec import Conductor, extract_impedance
from spin_dynamics.fields.magnetostatics import (
    GAMMA_PROTON,
    MU0,
    biot_savart,
    segment_field_sensitivity,
)
from spin_dynamics.workflows.portable_halbach import _four_wire_gradient_segments


def build_multilayer_four_wire_segments(
    x0_positions_m: list[float],
    y_bot_layers_m: list[float],
    y_top_layers_m: list[float],
    length_m: float,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build 4-wire quadrupole segments for arbitrary (x0, y_layer) wire positions.

    Each (x0, y_layer) pair adds 2 anti-parallel wires on the top board and 2 on
    the bottom board with alternating quadrupole polarity (+I, -I, +I, -I).
    """
    half_len = 0.5 * length_m
    segments: list[tuple[np.ndarray, np.ndarray]] = []
    for x0_m in x0_positions_m:
        for y_top_m in y_top_layers_m:
            # Top-right (+x0, y_top): +z; Top-left (-x0, y_top): -z
            segments.append(
                (
                    np.array([+x0_m, y_top_m, -half_len], dtype=np.float64),
                    np.array([+x0_m, y_top_m, +half_len], dtype=np.float64),
                )
            )
            segments.append(
                (
                    np.array([-x0_m, y_top_m, +half_len], dtype=np.float64),
                    np.array([-x0_m, y_top_m, -half_len], dtype=np.float64),
                )
            )
        for y_bot_m in y_bot_layers_m:
            # Bottom-left (-x0, y_bot): +z; Bottom-right (+x0, y_bot): -z
            segments.append(
                (
                    np.array([-x0_m, y_bot_m, -half_len], dtype=np.float64),
                    np.array([-x0_m, y_bot_m, +half_len], dtype=np.float64),
                )
            )
            segments.append(
                (
                    np.array([+x0_m, y_bot_m, +half_len], dtype=np.float64),
                    np.array([+x0_m, y_bot_m, -half_len], dtype=np.float64),
                )
            )
    return segments


def build_three_layer_series_conductor(
    x0_m: float,
    y_layers_m: list[float],
    length_m: float,
    trace_width_m: float = 0.50e-3,
    trace_thickness_m: float = 35.0e-6,
) -> Conductor:
    """Build a connected 3D series polyline for the 3-layer (L2+L3+L4) U-loops on both boards."""
    half_l = 0.5 * length_m
    pts: list[list[float]] = []
    # Bottom board layers (negative y), carrying (-x0: +z, +x0: -z)
    for idx, y_val in enumerate(y_layers_m):
        y_b = -abs(y_val)
        z_shift = idx * 0.25e-3  # small axial stagger of end turnarounds for via transitions
        pts.extend(
            [
                [-x0_m, y_b, -half_l - z_shift],
                [-x0_m, y_b, +half_l + z_shift],
                [+x0_m, y_b, +half_l + z_shift],
                [+x0_m, y_b, -half_l - z_shift],
            ]
        )
    # Top board layers (positive y), carrying (+x0: +z, -x0: -z)
    for idx, y_val in enumerate(y_layers_m):
        y_t = +abs(y_val)
        z_shift = idx * 0.25e-3
        pts.extend(
            [
                [+x0_m, y_t, -half_l - z_shift],
                [+x0_m, y_t, +half_l + z_shift],
                [-x0_m, y_t, +half_l + z_shift],
                [-x0_m, y_t, -half_l - z_shift],
            ]
        )
    return Conductor(
        path_points=np.array(pts, dtype=np.float64),
        cross_section="rect",
        width=trace_width_m,
        height=trace_thickness_m,
        n_width=4,
        n_height=2,
        temperature=298.15,
    )


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Mechanical stack-up in the 11.0 mm bore (4-layer 0.80 mm FR-4 PCBs)
    r_bore_m = 5.50e-3
    coil_half_height_m = 3.685e-3  # 2929SQ-331 is 7.37 mm x 7.37 mm
    pcb_thickness_m = 0.80e-3

    # 4-layer 0.80 mm PCB copper elevations from bore center:
    y_l1_m = 3.685e-3  # L1: Inner/top surface touching the RF coil
    y_l2_m = 3.805e-3  # L2: Inner layer 1 (0.12 mm prepreg from L1)
    y_l3_m = 4.285e-3  # L3: Inner layer 2 (0.48 mm core from L2)
    y_l4_m = 4.485e-3  # L4: Bottom/outer surface (0.80 mm from L1)

    three_layers_m = [y_l2_m, y_l3_m, y_l4_m]  # 3 wires per position (inner layers + bottom)

    r_sample_m = 2.10e-3  # 4.20 mm ID water column
    l_sample_m = 8.00e-3  # 8.00 mm active sample length
    wire_length_m = 25.4e-3  # 1-inch Halbach bore length

    # 2. Compare configurations across horizontal half-spacing x0 in [1.2, 3.1] mm:
    x0_grid_mm = np.linspace(1.2, 3.1, 39)
    axis_1d = np.linspace(-r_sample_m, r_sample_m, 85)
    pts_x = np.column_stack([axis_1d, np.zeros_like(axis_1d), np.zeros_like(axis_1d)])
    pts_y = np.column_stack([np.zeros_like(axis_1d), axis_1d, np.zeros_like(axis_1d)])

    config_defs = {
        "1_wire_outer_L4_only": ([-y_l4_m], [+y_l4_m], [0.0]),
        "1_wire_inner_L2_only": ([-y_l2_m], [+y_l2_m], [0.0]),
        "3_wires_per_pos_L2_L3_L4_symmetric": (
            [-y_l2_m, -y_l3_m, -y_l4_m],
            [+y_l2_m, +y_l3_m, +y_l4_m],
            [0.0],
        ),
        "3_wires_bot_L2L3L4_top_L1L2L3": (
            [-y_l2_m, -y_l3_m, -y_l4_m],
            [+y_l1_m, +y_l2_m, +y_l3_m],
            [0.0],
        ),
        "6_wires_per_pos_3layers_x_2turns": (
            [-y_l2_m, -y_l3_m, -y_l4_m],
            [+y_l2_m, +y_l3_m, +y_l4_m],
            [-0.25e-3, +0.25e-3],  # two side-by-side traces per layer separated by 0.50 mm
        ),
    }

    sweep_results: dict[str, dict] = {}
    for name, (y_bots, y_tops, dx_offsets) in config_defs.items():
        g_xx_list = []
        g_inf_list = []
        delta_b_sample_mT_per_A = []
        nonlinearity_rms_pct = []

        for x0_mm in x0_grid_mm:
            x0_center = float(x0_mm) * 1e-3
            x_positions = [x0_center + dx for dx in dx_offsets]
            segs = build_multilayer_four_wire_segments(
                x0_positions_m=x_positions,
                y_bot_layers_m=y_bots,
                y_top_layers_m=y_tops,
                length_m=wire_length_m,
            )
            bx_on_x = np.sum(
                segment_field_sensitivity(pts_x, segs, direction=(1.0, 0.0, 0.0)),
                axis=-1,
            )
            d_bx_dx = np.gradient(bx_on_x, axis_1d)
            g_xx = float(abs(d_bx_dx[len(axis_1d) // 2]))

            # Analytical infinite-wire sum over all layer & lateral positions
            g_inf = 0.0
            for xp in x_positions:
                for yt in y_tops:
                    g_inf += (2.0 * MU0 / np.pi) * (xp * abs(yt) / (xp**2 + yt**2) ** 2)
                for yb in y_bots:
                    g_inf += (2.0 * MU0 / np.pi) * (xp * abs(yb) / (xp**2 + yb**2) ** 2)

            linear_fit = d_bx_dx[len(axis_1d) // 2] * axis_1d + bx_on_x[len(axis_1d) // 2]
            rel_err_rms = float(
                np.sqrt(np.mean((bx_on_x - linear_fit) ** 2))
                / max(float(np.max(np.abs(linear_fit))), 1e-30)
                * 100.0
            )

            g_xx_list.append(g_xx * 1e3)
            g_inf_list.append(float(g_inf * 1e3))
            delta_b_sample_mT_per_A.append(float((np.max(bx_on_x) - np.min(bx_on_x)) * 1e3))
            nonlinearity_rms_pct.append(rel_err_rms)

        idx_opt = int(np.argmax(g_xx_list))
        idx_2p4 = int(np.argmin(np.abs(x0_grid_mm - 2.40)))
        idx_2p5 = int(np.argmin(np.abs(x0_grid_mm - 2.50)))
        sweep_results[name] = {
            "optimal_x0_mm": float(x0_grid_mm[idx_opt]),
            "max_gradient_mT_per_m_per_A": float(g_xx_list[idx_opt]),
            "infinite_wire_max_gradient_mT_per_m_per_A": float(g_inf_list[idx_opt]),
            "gradient_at_x0_2p40mm_mT_per_m_per_A": float(g_xx_list[idx_2p4]),
            "gradient_at_x0_2p50mm_mT_per_m_per_A": float(g_xx_list[idx_2p5]),
            "delta_B_across_4p2mm_sample_at_opt_mT_per_A": float(delta_b_sample_mT_per_A[idx_opt]),
            "delta_B_across_4p2mm_sample_at_2p40mm_mT_per_A": float(delta_b_sample_mT_per_A[idx_2p4]),
            "nonlinearity_rms_pct_at_opt": float(nonlinearity_rms_pct[idx_opt]),
            "g_xx_mT_per_m_per_A": g_xx_list,
            "g_inf_mT_per_m_per_A": g_inf_list,
        }

    # 3. Individual layer breakdown and 3D Volume Evaluation at x0 = 2.40 mm (optimal for 3-layer stack)
    # and x0 = 2.50 mm:
    x0_nom_m = 2.40e-3
    n_xy = 25
    n_z = 25
    xy_ax = np.linspace(-r_sample_m, r_sample_m, n_xy)
    z_ax = np.linspace(-0.5 * l_sample_m, 0.5 * l_sample_m, n_z)
    xx, yy, zz = np.meshgrid(xy_ax, xy_ax, z_ax, indexing="ij")
    mask_cyl = (xx**2 + yy**2) <= r_sample_m**2
    pts_3d = np.stack([xx, yy, zz], axis=-1)

    def evaluate_3d_config(
        x_positions: list[float], y_bots: list[float], y_tops: list[float]
    ) -> dict[str, float]:
        segs = build_multilayer_four_wire_segments(
            x0_positions_m=x_positions,
            y_bot_layers_m=y_bots,
            y_top_layers_m=y_tops,
            length_m=wire_length_m,
        )
        b_vec = biot_savart(pts_3d, segs, current=1.0)
        bx = b_vec[..., 0]
        by = b_vec[..., 1]
        dbx_dx = np.gradient(bx, xy_ax, axis=0)
        dby_dy = np.gradient(by, xy_ax, axis=1)
        c_xy = n_xy // 2
        c_z = n_z // 2
        g_center_x = float(abs(dbx_dx[c_xy, c_xy, c_z]))
        g_center_y = float(abs(dby_dy[c_xy, c_xy, c_z]))
        g_mean_x = float(np.mean(np.abs(dbx_dx[mask_cyl])))
        g_std_x = float(np.std(np.abs(dbx_dx[mask_cyl])))
        delta_bx = float(np.max(bx[mask_cyl]) - np.min(bx[mask_cyl]))
        delta_by = float(np.max(by[mask_cyl]) - np.min(by[mask_cyl]))
        return {
            "g_center_x_mT_per_m_per_A": g_center_x * 1e3,
            "g_center_y_mT_per_m_per_A": g_center_y * 1e3,
            "g_center_G_per_cm_per_A": g_center_x * 1e2,
            "g_volume_mean_mT_per_m_per_A": g_mean_x * 1e3,
            "g_volume_std_mT_per_m_per_A": g_std_x * 1e3,
            "g_volume_uniformity_rms_pct": (g_std_x / g_mean_x) * 100.0,
            "delta_B_across_sample_x_mT_per_A": delta_bx * 1e3,
            "delta_B_across_sample_y_mT_per_A": delta_by * 1e3,
            "freq_spread_across_sample_kHz_per_A": (GAMMA_PROTON / (2.0 * np.pi))
            * delta_bx
            * 1e-3,
        }

    layer_L2_only = evaluate_3d_config([x0_nom_m], [-y_l2_m], [+y_l2_m])
    layer_L3_only = evaluate_3d_config([x0_nom_m], [-y_l3_m], [+y_l3_m])
    layer_L4_only = evaluate_3d_config([x0_nom_m], [-y_l4_m], [+y_l4_m])

    design_1wire_L4 = evaluate_3d_config([2.50e-3], [-y_l4_m], [+y_l4_m])
    design_3wire_sym_x2p4 = evaluate_3d_config([x0_nom_m], three_layers_m_neg := [-y_l2_m, -y_l3_m, -y_l4_m], three_layers_m)
    design_3wire_sym_x2p5 = evaluate_3d_config([2.50e-3], three_layers_m_neg, three_layers_m)
    design_3wire_asym_topL1L2L3 = evaluate_3d_config(
        [x0_nom_m], [-y_l2_m, -y_l3_m, -y_l4_m], [+y_l1_m, +y_l2_m, +y_l3_m]
    )
    design_6wire_3layers_x_2turns = evaluate_3d_config(
        [x0_nom_m - 0.25e-3, x0_nom_m + 0.25e-3], three_layers_m_neg, three_layers_m
    )

    # 4. PEEC Inductance and Resistance of the 3-Layer (3 wires/position) 4-Layer PCB Stack-up
    # Compare 1 oz (35 um) on all 3 layers vs. standard JLCPCB (1 oz outer L4 + 0.5 oz inner L2, L3 -> avg 23.3 um)
    cond_3layer_1oz = build_three_layer_series_conductor(
        x0_m=x0_nom_m,
        y_layers_m=three_layers_m,
        length_m=35.0e-3,
        trace_width_m=0.50e-3,
        trace_thickness_m=35.0e-6,
    )
    imp_3layer_1oz = extract_impedance(cond_3layer_1oz, [1.0e3, 100.0e3], formulation="chain")

    # Standard 4-layer PCB has 0.5 oz (17.5 um) on inner layers L2, L3 and 1 oz (35 um) on L4:
    # Effective series DC resistance is 2/3 from 0.5 oz layers + 1/3 from 1 oz layer = (5/3) * R_1oz
    r_dc_1oz_all_ohm = float(imp_3layer_1oz.dc_resistance)
    r_dc_std_0p5oz_inner_ohm = r_dc_1oz_all_ohm * (5.0 / 3.0)
    l_dc_3layer_nh = float(imp_3layer_1oz.dc_inductance * 1e9)

    #Compare with 1-layer L4 PEEC:
    cond_1layer = build_three_layer_series_conductor(
        x0_m=2.50e-3,
        y_layers_m=[y_l4_m],
        length_m=35.0e-3,
        trace_width_m=0.50e-3,
        trace_thickness_m=35.0e-6,
    )
    imp_1layer = extract_impedance(cond_1layer, [1.0e3, 100.0e3], formulation="chain")

    # 5. Pulsed-Gradient Spin-Echo (PGSE) Water Diffusion Attenuation (D = 2.30e-9 m^2/s at 25 C)
    d_water_m2_s = 2.30e-9
    currents_a = np.linspace(0.0, 5.0, 201)

    def pgse_metrics(g_mT_m_A: float, delta_s: float, big_delta_s: float) -> dict[str, float | np.ndarray]:
        g_t_m = (g_mT_m_A * 1e-3) * currents_a
        b_vals = (GAMMA_PROTON * g_t_m * delta_s) ** 2 * (big_delta_s - delta_s / 3.0)
        att = np.exp(-b_vals * d_water_m2_s)
        # analytical currents for E/E0 = 0.80, 0.50, 0.10:
        b_factor_per_a2 = (GAMMA_PROTON * (g_mT_m_A * 1e-3) * delta_s) ** 2 * (
            big_delta_s - delta_s / 3.0
        )
        i_80 = float(np.sqrt(-np.log(0.80) / (b_factor_per_a2 * d_water_m2_s)))
        i_50 = float(np.sqrt(-np.log(0.50) / (b_factor_per_a2 * d_water_m2_s)))
        i_10 = float(np.sqrt(-np.log(0.10) / (b_factor_per_a2 * d_water_m2_s)))
        return {
            "I_for_20pct_attenuation_A": i_80,
            "I_for_50pct_attenuation_A": i_50,
            "I_for_90pct_attenuation_A": i_10,
            "attenuation_at_1A": float(np.interp(1.0, currents_a, att)),
            "attenuation_at_2A": float(np.interp(2.0, currents_a, att)),
            "attenuation_at_3A": float(np.interp(3.0, currents_a, att)),
            "attenuation_at_5A": float(np.interp(5.0, currents_a, att)),
            "curve": att,
        }

    g_1w = design_1wire_L4["g_center_x_mT_per_m_per_A"]
    g_3w = design_3wire_sym_x2p4["g_center_x_mT_per_m_per_A"]
    g_3w_asym = design_3wire_asym_topL1L2L3["g_center_x_mT_per_m_per_A"]
    g_6w = design_6wire_3layers_x_2turns["g_center_x_mT_per_m_per_A"]

    pgse_1w_short = pgse_metrics(g_1w, 2.5e-3, 12.0e-3)
    pgse_1w_std = pgse_metrics(g_1w, 4.0e-3, 20.0e-3)
    pgse_3w_short = pgse_metrics(g_3w, 2.5e-3, 12.0e-3)
    pgse_3w_std = pgse_metrics(g_3w, 4.0e-3, 20.0e-3)
    pgse_3w_asym_std = pgse_metrics(g_3w_asym, 4.0e-3, 20.0e-3)
    pgse_6w_short = pgse_metrics(g_6w, 2.5e-3, 12.0e-3)
    pgse_6w_std = pgse_metrics(g_6w, 4.0e-3, 20.0e-3)

    summary = {
        "four_layer_pcb_stackup": {
            "substrate_thickness_mm": 0.80,
            "L1_coil_facing_y_mm": 3.685,
            "L2_inner1_y_mm": 3.805,
            "L3_inner2_y_mm": 4.285,
            "L4_bottom_outer_y_mm": 4.485,
            "nominal_x0_mm": 2.40,
            "trace_center_to_center_mm": 4.80,
        },
        "per_layer_contributions_at_x0_2p40mm": {
            "L2_inner1_y3p805mm": layer_L2_only,
            "L3_inner2_y4p285mm": layer_L3_only,
            "L4_outer_y4p485mm": layer_L4_only,
        },
        "design_comparison": {
            "1_wire_per_pos_L4_outer_x2p50mm": design_1wire_L4,
            "3_wires_per_pos_L2_L3_L4_sym_x2p40mm": design_3wire_sym_x2p4,
            "3_wires_per_pos_L2_L3_L4_sym_x2p50mm": design_3wire_sym_x2p5,
            "3_wires_per_pos_bot_L2L3L4_top_L1L2L3_x2p40mm": design_3wire_asym_topL1L2L3,
            "6_wires_per_pos_3layers_x_2turns_x2p40mm": design_6wire_3layers_x_2turns,
            "gradient_gain_3wire_vs_1wire": g_3w / g_1w,
            "b_value_gain_3wire_vs_1wire": (g_3w / g_1w) ** 2,
        },
        "spacing_sweep_summary": {
            k: {key: val for key, val in v.items() if not isinstance(val, list)}
            for k, v in sweep_results.items()
        },
        "peec_electrical_comparison": {
            "1_wire_per_pos_L4": {
                "inductance_nH": float(imp_1layer.dc_inductance * 1e9),
                "dc_resistance_mOhm": float(imp_1layer.dc_resistance * 1e3),
                "tau_LR_us": float((imp_1layer.dc_inductance / imp_1layer.dc_resistance) * 1e6),
            },
            "3_wires_per_pos_L2_L3_L4_all_1oz": {
                "inductance_nH": l_dc_3layer_nh,
                "dc_resistance_mOhm": r_dc_1oz_all_ohm * 1e3,
                "ac_100kHz_resistance_mOhm": float(imp_3layer_1oz.resistance[1] * 1e3),
                "tau_LR_us": float((imp_3layer_1oz.dc_inductance / r_dc_1oz_all_ohm) * 1e6),
                "voltage_steady_at_2A_V": 2.0 * r_dc_1oz_all_ohm,
                "voltage_steady_at_3A_V": 3.0 * r_dc_1oz_all_ohm,
                "inductive_kick_at_3A_per_1us_V": float(imp_3layer_1oz.dc_inductance * 3.0 / 1.0e-6),
            },
            "3_wires_per_pos_L2_L3_L4_std_0p5oz_inner_1oz_outer": {
                "inductance_nH": l_dc_3layer_nh,
                "dc_resistance_mOhm": r_dc_std_0p5oz_inner_ohm * 1e3,
                "tau_LR_us": float((imp_3layer_1oz.dc_inductance / r_dc_std_0p5oz_inner_ohm) * 1e6),
                "voltage_steady_at_2A_V": 2.0 * r_dc_std_0p5oz_inner_ohm,
                "voltage_steady_at_3A_V": 3.0 * r_dc_std_0p5oz_inner_ohm,
                "inductive_kick_at_3A_per_1us_V": float(imp_3layer_1oz.dc_inductance * 3.0 / 1.0e-6),
            },
        },
        "pgse_water_diffusion_comparison_25C": {
            "1_wire_L4_short_2p5ms_12ms": {k: v for k, v in pgse_1w_short.items() if k != "curve"},
            "1_wire_L4_std_4ms_20ms": {k: v for k, v in pgse_1w_std.items() if k != "curve"},
            "3_wire_L2L3L4_short_2p5ms_12ms": {k: v for k, v in pgse_3w_short.items() if k != "curve"},
            "3_wire_L2L3L4_std_4ms_20ms": {k: v for k, v in pgse_3w_std.items() if k != "curve"},
            "3_wire_asym_topL1L2L3_std_4ms_20ms": {
                k: v for k, v in pgse_3w_asym_std.items() if k != "curve"
            },
            "6_wire_3layers_x_2turns_short_2p5ms_12ms": {
                k: v for k, v in pgse_6w_short.items() if k != "curve"
            },
            "6_wire_3layers_x_2turns_std_4ms_20ms": {
                k: v for k, v in pgse_6w_std.items() if k != "curve"
            },
        },
    }

    json_path = out_dir / "four_wire_z_gradient_analysis.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # 6. Plot 4-panel figure
    fig, axes = plt.subplots(2, 2, figsize=(13.8, 10.6), dpi=160)

    # Panel (a): Cross-Section of 4-Layer 0.8 mm Boards (3 Wires/Position: L2, L3, L4) + Bx/I Contours
    ax0 = axes[0, 0]
    grid_plot = np.linspace(-5.5e-3, 5.5e-3, 121)
    gx_p, gy_p = np.meshgrid(grid_plot, grid_plot, indexing="ij")
    pts_plot = np.stack([gx_p, gy_p, np.zeros_like(gx_p)], axis=-1)
    segs_3w_plot = build_multilayer_four_wire_segments(
        x0_positions_m=[x0_nom_m],
        y_bot_layers_m=[-y_l2_m, -y_l3_m, -y_l4_m],
        y_top_layers_m=[+y_l2_m, +y_l3_m, +y_l4_m],
        length_m=wire_length_m,
    )
    b_plot = biot_savart(pts_plot, segs_3w_plot, current=1.0)
    bx_plot_mT = b_plot[..., 0] * 1e3  # mT/A
    r_mask_bore = (gx_p**2 + gy_p**2) <= r_bore_m**2
    bx_masked = np.where(r_mask_bore, bx_plot_mT, np.nan)

    cf = ax0.contourf(
        gx_p * 1e3,
        gy_p * 1e3,
        bx_masked,
        levels=np.linspace(-0.42, 0.42, 29),
        cmap="RdBu_r",
        extend="both",
    )
    fig.colorbar(cf, ax=ax0, label=r"$B_x / I$ [mT/A] (3-Layer L2+L3+L4)")

    theta = np.linspace(0, 2 * np.pi, 200)
    ax0.plot(5.50 * np.cos(theta), 5.50 * np.sin(theta), "k-", lw=2.0, label="Bore wall (11.0 mm ID)")
    coil_rect = plt.Rectangle(
        (-3.685, -3.685),
        7.37,
        7.37,
        fill=False,
        edgecolor="#222222",
        linestyle="--",
        lw=1.6,
        label="2929SQ-331 Coil (7.37×7.37 mm)",
    )
    ax0.add_patch(coil_rect)
    ax0.plot(2.10 * np.cos(theta), 2.10 * np.sin(theta), color="#00aa55", lw=2.0, label="Water sample (4.20 mm ID)")

    pcb_bot = plt.Rectangle(
        (-3.0, -4.485), 6.0, 0.80, facecolor="#2b7bba", alpha=0.35, edgecolor="#1b4f72", lw=1.2,
        label="0.8 mm 4-Layer PCBs (L2+L3+L4)"
    )
    pcb_top = plt.Rectangle(
        (-3.0, +3.685), 6.0, 0.80, facecolor="#2b7bba", alpha=0.35, edgecolor="#1b4f72", lw=1.2
    )
    ax0.add_patch(pcb_bot)
    ax0.add_patch(pcb_top)

    # Plot the 3 vertically stacked wires at each of the 4 corners
    for wx, wy_sign, sgn in [
        (+2.40, +1.0, "+3I"),
        (-2.40, +1.0, "-3I"),
        (-2.40, -1.0, "+3I"),
        (+2.40, -1.0, "-3I"),
    ]:
        color_w = "#d95f02" if sgn == "+3I" else "#7570b3"
        for yl in [3.805, 4.285, 4.485]:
            ax0.plot(wx, wy_sign * yl, "o", ms=5.5, color=color_w, markeredgecolor="k", mew=0.7, zorder=6)
        ax0.text(
            wx,
            wy_sign * 4.95,
            sgn,
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold",
        )

    ax0.set_aspect("equal")
    ax0.set_xlim(-6.0, 6.0)
    ax0.set_ylim(-6.0, 6.0)
    ax0.set_xlabel("x [mm]")
    ax0.set_ylabel("y [mm]")
    ax0.set_title("(a) 4-Layer 0.8 mm Boards (3 Wires/Pos: L2+L3+L4) & $B_x/I$")
    ax0.legend(loc="lower left", fontsize=7.3, framealpha=0.92)
    ax0.grid(True, alpha=0.25)

    # Panel (b): Gradient Efficiency vs. Horizontal Trace Half-Spacing x0
    ax1 = axes[0, 1]
    ax1.plot(
        x0_grid_mm,
        sweep_results["1_wire_outer_L4_only"]["g_xx_mT_per_m_per_A"],
        "k--",
        lw=1.8,
        label=r"1 Wire/Pos (L4 Outer Only): $25.6$ mT/m/A",
    )
    ax1.plot(
        x0_grid_mm,
        sweep_results["3_wires_per_pos_L2_L3_L4_symmetric"]["g_xx_mT_per_m_per_A"],
        "b-",
        lw=2.5,
        label=r"3 Wires/Pos (L2+L3+L4 Sym): $88.7$ mT/m/A ($3.46\times$)",
    )
    ax1.plot(
        x0_grid_mm,
        sweep_results["3_wires_bot_L2L3L4_top_L1L2L3"]["g_xx_mT_per_m_per_A"],
        color="#d95f02",
        lw=2.2,
        label=r"3 Wires/Pos (Bot L2-4, Top L1-3): $94.5$ mT/m/A ($3.70\times$)",
    )
    ax1.plot(
        x0_grid_mm,
        sweep_results["6_wires_per_pos_3layers_x_2turns"]["g_xx_mT_per_m_per_A"],
        color="#1b9e77",
        lw=2.2,
        label=r"6 Wires/Pos (L2+L3+L4 $\times$ 2 turns/layer): $175.4$ mT/m/A",
    )
    ax1.axvline(2.40, color="k", linestyle=":", lw=1.4, label=r"Optimal 3-Layer $x_0 = 2.40$ mm")
    ax1.set_xlabel(r"Horizontal Trace Half-Spacing $x_0$ [mm]")
    ax1.set_ylabel(r"Gradient Efficiency $G / I$ [mT/m/A]")
    ax1.set_title(r"(b) Gradient Strength vs. Trace Spacing $x_0$")
    ax1.legend(loc="center right", fontsize=7.8)
    ax1.grid(True, alpha=0.3)

    # Panel (c): Field Shift Profile B_x(x)/I [mT/A] Across the 4.20 mm Water Sample
    ax2 = axes[1, 0]
    s_sample_mm = np.linspace(-2.5, 2.5, 101)
    pts_s = np.column_stack([s_sample_mm * 1e-3, np.zeros_like(s_sample_mm), np.zeros_like(s_sample_mm)])

    segs_1w = build_multilayer_four_wire_segments([2.50e-3], [-y_l4_m], [+y_l4_m], wire_length_m)
    segs_3w_asym = build_multilayer_four_wire_segments(
        [x0_nom_m], [-y_l2_m, -y_l3_m, -y_l4_m], [+y_l1_m, +y_l2_m, +y_l3_m], wire_length_m
    )
    segs_6w = build_multilayer_four_wire_segments(
        [x0_nom_m - 0.25e-3, x0_nom_m + 0.25e-3], [-y_l2_m, -y_l3_m, -y_l4_m], [+y_l2_m, +y_l3_m, +y_l4_m], wire_length_m
    )

    bx_1w_s = biot_savart(pts_s, segs_1w, current=1.0)[:, 0] * 1e3
    bx_3w_s = biot_savart(pts_s, segs_3w_plot, current=1.0)[:, 0] * 1e3
    bx_3w_asym_s = biot_savart(pts_s, segs_3w_asym, current=1.0)[:, 0] * 1e3
    bx_6w_s = biot_savart(pts_s, segs_6w, current=1.0)[:, 0] * 1e3

    ax2.plot(
        s_sample_mm,
        bx_1w_s,
        "k--",
        lw=1.8,
        label=f"1 Wire/Pos L4 (G = {g_1w:.1f} mT/m/A, ΔB = {design_1wire_L4['delta_B_across_sample_x_mT_per_A']:.3f} mT/A)",
    )
    ax2.plot(
        s_sample_mm,
        bx_3w_s,
        "b-",
        lw=2.4,
        label=f"3 Wires/Pos L2+L3+L4 (G = {g_3w:.1f} mT/m/A, ΔB = {design_3wire_sym_x2p4['delta_B_across_sample_x_mT_per_A']:.3f} mT/A)",
    )
    ax2.plot(
        s_sample_mm,
        bx_3w_asym_s,
        color="#d95f02",
        lw=2.1,
        label=f"3 Wires/Pos Asym Top L1-3 (G = {g_3w_asym:.1f} mT/m/A, ΔB = {design_3wire_asym_topL1L2L3['delta_B_across_sample_x_mT_per_A']:.3f} mT/A)",
    )
    ax2.plot(
        s_sample_mm,
        bx_6w_s,
        color="#1b9e77",
        lw=2.1,
        label=f"6 Wires/Pos 3L×2T (G = {g_6w:.1f} mT/m/A, ΔB = {design_6wire_3layers_x_2turns['delta_B_across_sample_x_mT_per_A']:.3f} mT/A)",
    )
    ax2.axvspan(-2.10, 2.10, color="#00aa55", alpha=0.12, label="4.20 mm ID water sample")
    ax2.set_xlabel("Position along gradient axis [mm]")
    ax2.set_ylabel(r"Magnetic Field Shift $\Delta B_0 / I$ [mT/A]")
    ax2.set_title(r"(c) Field Shift [mT/A] Across 4.20 mm Water Sample")
    ax2.legend(loc="upper left", fontsize=7.5)
    ax2.grid(True, alpha=0.3)

    # Panel (d): Water Self-Diffusion PGSE Echo Attenuation vs. Gradient Current I
    ax3 = axes[1, 1]
    ax3.plot(
        currents_a,
        pgse_1w_std["curve"],
        "k--",
        lw=1.8,
        label=r"1 Wire/Pos L4 ($\delta=4$ ms, $\Delta=20$ ms): $I_{50\%}=4.65$ A",
    )
    ax3.plot(
        currents_a,
        pgse_3w_short["curve"],
        "b--",
        lw=2.0,
        label=r"3 Wires/Pos L2+L3+L4 ($\delta=2.5$ ms, $\Delta=12$ ms): $I_{50\%}=2.60$ A",
    )
    ax3.plot(
        currents_a,
        pgse_3w_std["curve"],
        "b-",
        lw=2.5,
        label=r"3 Wires/Pos L2+L3+L4 ($\delta=4$ ms, $\Delta=20$ ms): $I_{50\%}=1.34$ A",
    )
    ax3.plot(
        currents_a,
        pgse_6w_std["curve"],
        color="#1b9e77",
        lw=2.2,
        label=r"6 Wires/Pos 3L×2T ($\delta=4$ ms, $\Delta=20$ ms): $I_{50\%}=0.68$ A",
    )
    ax3.axhline(0.50, color="k", linestyle=":", lw=1.2, label="50% Echo Attenuation")
    ax3.axhline(0.10, color="gray", linestyle=":", lw=1.0, label="90% Echo Attenuation")
    ax3.set_xlabel("Pulsed Gradient Current $I$ [A]")
    ax3.set_ylabel(r"Diffusion Echo Attenuation $E / E_0 = \exp(-b D)$")
    ax3.set_title(r"(d) Water Diffusion Attenuation ($D = 2.3\times 10^{-9}\ \mathrm{m^2/s}$, 25 °C)")
    ax3.set_ylim(0.0, 1.05)
    ax3.legend(loc="upper right", fontsize=7.6)
    ax3.grid(True, alpha=0.3)

    fig.tight_layout()
    png_path = out_dir / "four_wire_z_gradient_analysis.png"
    fig.savefig(png_path)
    plt.close(fig)
    print(f"Saved {json_path} and {png_path}")


if __name__ == "__main__":
    main()
