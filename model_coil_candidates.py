"""Quantitative comparison of zero-hand-winding RF coil architectures for a 10 mm Halbach bore.

Uses ``spin_dynamics.fields.coil_peec``, ``spin_dynamics.fields.coil_properties``,
and ``spin_dynamics.fields.magnetostatics`` from ``MRSpinDynamics`` at
f0 = 18.40 MHz (B0 = 432.1 mT).
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.fields.coil_peec import (  # noqa: E402
    Conductor,
    coil_properties_peec,
    helical_solenoid,
)
from spin_dynamics.fields.coil_properties import solenoid_properties  # noqa: E402
from spin_dynamics.fields.magnetostatics import (  # noqa: E402
    GAMMA_PROTON,
    biot_savart,
)


F0_HZ = 18.40e6          # 1H Larmor frequency at D_bore = 10 mm (B0 = 432.1 mT)
T90_TARGET_S = 7.0e-6    # Target 90-degree pulse width (7 us)
# Required transverse linearly-polarized B1 amplitude (since B1+ = B1_linear / 2):
B1_LINEAR_TARGET_T = 2.0 * (0.5 * np.pi) / (GAMMA_PROTON * T90_TARGET_S)


def segments_from_polyline(pts: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    return [(pts[i], pts[i + 1]) for i in range(pts.shape[0] - 1)]


def build_helical_solenoid_conductor(
    radius_m: float,
    length_m: float,
    turns: int,
    wire_radius_m: float,
    *,
    cross_section: str = "round",
    width_m: float | None = None,
    height_m: float | None = None,
) -> Conductor:
    """Build a continuous helical solenoid along the z-axis."""
    base = helical_solenoid(
        diameter=2.0 * radius_m,
        length=length_m,
        turns=turns,
        wire_radius=wire_radius_m,
        n_per_turn=16,
        n_radial=4,
        n_angular=8,
    )
    if cross_section == "rect":
        return Conductor(
            path_points=base.path_points,
            cross_section="rect",
            width=width_m,
            height=height_m,
            n_width=4,
            n_height=4,
        )
    return base


def build_planar_pcb_helmholtz_conductor(
    y_separation_m: float,
    r_inner_m: float,
    r_outer_m: float,
    turns_per_layer: int,
    layers_per_board: int,
    layer_spacing_m: float,
    trace_width_m: float,
    copper_thickness_m: float,
    *,
    points_per_turn: int = 16,
) -> Conductor:
    """Build a continuous polyline for a pair of planar spiral PCBs at y = +- y_separation/2.

    The spirals lie in planes normal to the y-axis (so B1 points along +y, orthogonal
    to B0 along +x and to the sample tube along +z).
    """
    pts_list: list[np.ndarray] = []
    y_boards = [-0.5 * y_separation_m, +0.5 * y_separation_m]

    for b_idx, y_base in enumerate(y_boards):
        for l_idx in range(layers_per_board):
            y_layer = y_base + (l_idx - 0.5 * (layers_per_board - 1)) * layer_spacing_m
            n_pts = turns_per_layer * points_per_turn + 1
            theta = np.linspace(0.5 * np.pi, 0.5 * np.pi + 2.0 * np.pi * turns_per_layer, n_pts)
            if l_idx % 2 == 0:
                r = np.linspace(r_outer_m, r_inner_m, n_pts)
            else:
                r = np.linspace(r_inner_m, r_outer_m, n_pts)
            # Starts/ends at theta = pi/2 -> x = +r, z = 0 (outside the sample tube!)
            x = r * np.sin(theta)
            z = r * np.cos(theta)
            y = np.full_like(x, y_layer)
            layer_pts = np.column_stack([x, y, z])
            if pts_list and np.linalg.norm(layer_pts[0] - pts_list[-1][-1]) < 1e-9:
                layer_pts = layer_pts[1:]
            pts_list.append(layer_pts)

    all_pts = np.vstack(pts_list)
    return Conductor(
        path_points=all_pts,
        cross_section="rect",
        width=trace_width_m,
        height=copper_thickness_m,
        n_width=4,
        n_height=4,
    )


def build_stacked_pcb_washer_solenoid_conductor(
    r_inner_m: float,
    r_outer_m: float,
    turns_per_layer: int,
    z_layers_m: Sequence[float],
    trace_width_m: float,
    copper_thickness_m: float,
    *,
    points_per_turn: int = 16,
) -> Conductor:
    """Build a stacked multi-layer PCB washer solenoid coaxial with z (hole along z)."""
    pts_list: list[np.ndarray] = []
    for l_idx, z_val in enumerate(z_layers_m):
        n_pts = turns_per_layer * points_per_turn + 1
        theta = np.linspace(0.0, 2.0 * np.pi * turns_per_layer, n_pts)
        if l_idx % 2 == 0:
            r = np.linspace(r_outer_m, r_inner_m, n_pts)
        else:
            r = np.linspace(r_inner_m, r_outer_m, n_pts)
        x = r * np.cos(theta)
        y = r * np.sin(theta)
        z = np.full_like(x, z_val)
        layer_pts = np.column_stack([x, y, z])
        pts_list.append(layer_pts)

    all_pts = np.vstack(pts_list)
    return Conductor(
        path_points=all_pts,
        cross_section="rect",
        width=trace_width_m,
        height=copper_thickness_m,
        n_width=4,
        n_height=4,
    )


def evaluate_coil_candidate(
    name: str,
    conductor: Conductor,
    sample_radius_m: float,
    sample_length_m: float,
    *,
    solenoid_medhurst_params: dict[str, float] | None = None,
    proximity_factor_override: float = 1.0,
) -> dict[str, float | str | np.ndarray]:
    """Compute PEEC/QOIL lumped parameters and 3-D B1 field uniformity over the sample volume."""
    props = coil_properties_peec(
        conductor,
        F0_HZ,
        formulation="chain",
        include_radiation=False,
        validity_policy="ignore",
    )

    if solenoid_medhurst_params is not None:
        qoil = solenoid_properties(
            diameter=solenoid_medhurst_params["diameter"],
            length=solenoid_medhurst_params["length"],
            turns=int(solenoid_medhurst_params["turns"]),
            wire_diameter=solenoid_medhurst_params["wire_diameter"],
            frequency=F0_HZ,
        )
        inductance_h = float(qoil.inductance_effective)
        ac_resistance_ohm = float(qoil.ac_resistance)
        q_factor = float(qoil.q_factor)
    else:
        inductance_h = float(props.inductance)
        ac_resistance_ohm = float(props.ac_resistance * proximity_factor_override)
        q_factor = float(2.0 * np.pi * F0_HZ * inductance_h / ac_resistance_ohm)

    segs = segments_from_polyline(conductor.path_points)

    # Evaluate B1/I at origin (0, 0, 0) and along z-axis
    z_line = np.linspace(-6.0e-3, 6.0e-3, 121)
    z_pts = np.column_stack([np.zeros_like(z_line), np.zeros_like(z_line), z_line])
    b1_z_vec = biot_savart(z_pts, segs, current=1.0)
    b1_perp_z = np.hypot(b1_z_vec[:, 1], b1_z_vec[:, 2])

    b1_center_vec = b1_z_vec[z_line.size // 2]
    b1_perp_center = float(np.hypot(b1_center_vec[1], b1_center_vec[2]))

    # Sample volume grid inside cylinder of radius sample_radius_m and length sample_length_m
    r_grid = np.linspace(-sample_radius_m, sample_radius_m, 9)
    z_grid = np.linspace(-0.5 * sample_length_m, 0.5 * sample_length_m, 11)
    xx, yy, zz = np.meshgrid(r_grid, r_grid, z_grid, indexing="ij")
    mask = (xx**2 + yy**2) <= sample_radius_m**2
    sample_pts = np.column_stack([xx[mask], yy[mask], zz[mask]])

    b1_vol = biot_savart(sample_pts, segs, current=1.0)
    b1_perp_vol = np.hypot(b1_vol[:, 1], b1_vol[:, 2])
    b1_rms_homogeneity_pct = float(
        100.0 * np.std(b1_perp_vol) / np.mean(b1_perp_vol)
    )
    b1_p90_over_p10 = float(
        np.percentile(b1_perp_vol, 90) / np.percentile(b1_perp_vol, 10)
    )

    # Required peak current and power for t90 = 7.0 us
    i_peak_a = B1_LINEAR_TARGET_T / b1_perp_center
    p_peak_w = 0.5 * (i_peak_a**2) * ac_resistance_ohm
    v_coil_peak_v = i_peak_a * (2.0 * np.pi * F0_HZ * inductance_h)

    # Reciprocity SNR figure of merit (including active sample volume V_sample):
    v_sample_ul = float(np.pi * (sample_radius_m**2) * sample_length_m * 1e9)
    snr_fom_per_ul = b1_perp_center / np.sqrt(ac_resistance_ohm)
    snr_fom_total = float(np.mean(b1_perp_vol) / np.sqrt(ac_resistance_ohm)) * v_sample_ul

    c_tune_pf = 1.0e12 / ((2.0 * np.pi * F0_HZ) ** 2 * inductance_h)

    return {
        "name": name,
        "sample_od_mm": round(2.0 * sample_radius_m * 1e3 + 0.8, 1),
        "sample_volume_ul": round(v_sample_ul, 1),
        "inductance_nh": round(inductance_h * 1e9, 1),
        "dc_resistance_mohm": round(props.dc_resistance * 1e3, 1),
        "ac_resistance_ohm": round(ac_resistance_ohm, 3),
        "q_factor": round(q_factor, 1),
        "tuning_cap_pf": round(c_tune_pf, 1),
        "srf_mhz": round(props.self_resonant_frequency / 1e6, 1),
        "b1_perp_mt_per_a": round(b1_perp_center * 1e3, 3),
        "b1_rms_spread_pct": round(b1_rms_homogeneity_pct, 1),
        "b1_p90_p10_ratio": round(b1_p90_over_p10, 2),
        "i_peak_7us_a": round(i_peak_a, 2),
        "p_peak_7us_w": round(p_peak_w, 2),
        "v_coil_7us_v": round(v_coil_peak_v, 1),
        "snr_fom_per_ul": round(snr_fom_per_ul * 1e3, 3),
        "snr_fom_total": round(snr_fom_total * 1e3, 2),
        "_z_mm": z_line * 1e3,
        "_b1_z_mt_per_a": b1_perp_z * 1e3,
        "_path_mm": conductor.path_points * 1e3,
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Reference: Hand-wound 10-turn AWG 24 solenoid around 5 mm NMR tube (d = 6.0 mm, l = 6.0 mm)
    c_ref = build_helical_solenoid_conductor(
        radius_m=3.0e-3,
        length_m=6.0e-3,
        turns=10,
        wire_radius_m=0.255e-3,
    )

    # 2. Option 1: Commercial Off-the-Shelf Pre-Wound SMD Air-Core Inductor (Coilcraft 2929SQ / Midi-Spring)
    # ID = 3.8 mm, mean diameter = 4.3 mm, length = 5.5 mm, 10 turns of 0.45 mm wire, fits 3 mm tube
    c_cots = build_helical_solenoid_conductor(
        radius_m=2.15e-3,
        length_m=5.5e-3,
        turns=10,
        wire_radius_m=0.225e-3,
    )

    # 3. Option 2: Stacked Rigid 4-Layer PCB "Washer" Solenoid (5.2 mm hole for 5 mm NMR tube)
    z_washer_layers = np.array([-2.1, -1.5, -0.9, -0.3, 0.3, 0.9, 1.5, 2.1]) * 1e-3
    c_washer = build_stacked_pcb_washer_solenoid_conductor(
        r_inner_m=2.8e-3,
        r_outer_m=3.9e-3,
        turns_per_layer=2,
        z_layers_m=z_washer_layers,
        trace_width_m=0.40e-3,
        copper_thickness_m=70e-6,
    )

    # 4. Option 3: Flex-PCB Wrap-Around Solenoid Sleeve (8 turns of 0.5 mm x 70 um 2-oz Cu strip)
    c_flex = build_helical_solenoid_conductor(
        radius_m=2.9e-3,
        length_m=6.0e-3,
        turns=8,
        wire_radius_m=0.15e-3,
        cross_section="rect",
        width_m=0.50e-3,
        height_m=70e-6,
    )

    # 5. Option 4: Rigid Dual-PCB Planar Helmholtz Spiral Pair straddling 5 mm NMR tube
    c_helmholtz = build_planar_pcb_helmholtz_conductor(
        y_separation_m=5.6e-3,
        r_inner_m=1.8e-3,
        r_outer_m=3.8e-3,
        turns_per_layer=4,
        layers_per_board=2,
        layer_spacing_m=0.8e-3,
        trace_width_m=0.35e-3,
        copper_thickness_m=70e-6,
    )

    results = [
        evaluate_coil_candidate(
            "Ref: Hand-Wound Solenoid (5mm tube)",
            c_ref,
            2.1e-3,
            5.0e-3,
            solenoid_medhurst_params={
                "diameter": 6.0e-3,
                "length": 6.0e-3,
                "turns": 10,
                "wire_diameter": 0.51e-3,
            },
        ),
        evaluate_coil_candidate(
            "Opt 1: COTS SMD Air-Core Inductor (3mm tube)",
            c_cots,
            1.2e-3,
            4.5e-3,
            solenoid_medhurst_params={
                "diameter": 4.3e-3,
                "length": 5.5e-3,
                "turns": 10,
                "wire_diameter": 0.45e-3,
            },
        ),
        evaluate_coil_candidate(
            "Opt 2: Stacked 4L-PCB Washer Solenoid (5mm tube)",
            c_washer,
            2.1e-3,
            4.5e-3,
            proximity_factor_override=1.6,
        ),
        evaluate_coil_candidate(
            "Opt 3: Flex-PCB Wrap Sleeve (5mm tube)",
            c_flex,
            2.1e-3,
            5.0e-3,
            proximity_factor_override=1.4,
        ),
        evaluate_coil_candidate(
            "Opt 4: Dual Rigid-PCB Helmholtz Pair (5mm tube)",
            c_helmholtz,
            2.1e-3,
            5.0e-3,
            proximity_factor_override=1.5,
        ),
    ]

    ref_snr_ul = float(results[0]["snr_fom_per_ul"])
    ref_snr_tot = float(results[0]["snr_fom_total"])
    for r in results:
        r["rel_snr_per_ul"] = round(float(r["snr_fom_per_ul"]) / ref_snr_ul, 2)
        r["rel_snr_total"] = round(float(r["snr_fom_total"]) / ref_snr_tot, 2)

    # Create comparison plot
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.2), dpi=160)
    fig.suptitle(
        "Zero-Hand-Winding RF Coil Candidates for 10 mm Halbach Bore (f0 = 18.40 MHz, B0 = 432.1 mT)",
        fontsize=12,
        fontweight="bold",
    )

    ax = axes[0]
    for r in results:
        ax.plot(r["_z_mm"], r["_b1_z_mt_per_a"], lw=2.0, label=f"{r['name']} (Q={r['q_factor']:.0f})")
    ax.axvspan(-2.5, 2.5, color="gray", alpha=0.12, label="±2.5 mm Active Sample Zone")
    ax.set_title("1. On-Axis RF Efficiency B1_perp(0, 0, z) / I")
    ax.set_xlabel("Axial Position z (mm)")
    ax.set_ylabel("Transverse RF Efficiency B1_perp / I (mT/A)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.8, loc="upper right")

    ax = axes[1]
    names_short = [
        "Ref: Hand-Wound\n(5mm tube)",
        "Opt 1: COTS SMD\n(3mm tube)",
        "Opt 2: Stacked PCB\nWasher (5mm)",
        "Opt 3: Flex-PCB\nSleeve (5mm)",
        "Opt 4: Dual-PCB\nHelmholtz (5mm)",
    ]
    x_idx = np.arange(len(results))
    width = 0.36
    rel_ul = [float(r["rel_snr_per_ul"]) for r in results]
    rel_tot = [float(r["rel_snr_total"]) for r in results]
    b1_spread = [float(r["b1_rms_spread_pct"]) for r in results]

    bars1 = ax.bar(x_idx - 0.5 * width, rel_ul, width, label="Relative SNR per uL (Sensitivity)", color="tab:blue")
    bars2 = ax.bar(x_idx + 0.5 * width, rel_tot, width, label="Relative Total SNR (Full Sample Volume)", color="tab:green")
    ax.axhline(1.0, color="k", ls="--", lw=1.0, alpha=0.6)
    ax.set_xticks(x_idx)
    ax.set_xticklabels(names_short, fontsize=8.5)
    ax.set_ylabel("Normalized Reciprocity SNR (Ref = 1.0)")
    ax.set_title("2. Reciprocity SNR Comparison at 18.40 MHz")
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend(fontsize=8.2, loc="upper right")

    for bar, spread in zip(bars2, b1_spread):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            bar.get_height() + 0.03,
            f"±{spread:.0f}% B1",
            ha="center",
            va="bottom",
            fontsize=7.5,
        )
    ax.set_ylim(0.0, 1.65)

    fig.tight_layout(rect=(0, 0, 1, 0.93))
    plot_path = out_dir / "coil_candidates_18p4mhz.png"
    fig.savefig(plot_path)
    plt.close(fig)

    json_results = [
        {k: v for k, v in r.items() if not k.startswith("_")}
        for r in results
    ]
    out_path = out_dir / "coil_candidates_18p4mhz.json"
    out_path.write_text(json.dumps(json_results, indent=2), encoding="utf-8")
    print(json.dumps(json_results, indent=2))


if __name__ == "__main__":
    main()
