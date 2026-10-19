"""Exact Model of Coilcraft 2929SQ & 2222SQ Square Air-Core Inductors in an 11 mm Halbach Bore.

Uses exact dimensions and electrical specs from ``docs/1515sq.pdf`` (Document 720-1/2/3)
and ``spin_dynamics.fields.magnetostatics`` / ``coil_peec`` from ``MRSpinDynamics``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
import numpy as np

MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.fields.magnetostatics import (  # noqa: E402
    GAMMA_PROTON,
    biot_savart,
    finite_magnet_array_b0,
    halbach_dipole_magnets,
)


def square_solenoid_segments(
    mean_width_x_m: float,
    mean_height_y_m: float,
    length_z_m: float,
    turns: int,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build straight-segment loops of a square-cross-section air-core solenoid coaxial with z."""
    segs: list[tuple[np.ndarray, np.ndarray]] = []
    hx = 0.5 * mean_width_x_m
    hy = 0.5 * mean_height_y_m
    z_turns = np.linspace(-0.5 * length_z_m, 0.5 * length_z_m, turns)
    for z in z_turns:
        c0 = np.array([+hx, -hy, z], dtype=np.float64)
        c1 = np.array([+hx, +hy, z], dtype=np.float64)
        c2 = np.array([-hx, +hy, z], dtype=np.float64)
        c3 = np.array([-hx, -hy, z], dtype=np.float64)
        segs.extend([(c0, c1), (c1, c2), (c2, c3), (c3, c0)])
    return segs


# Datasheet specs from docs/1515sq.pdf (Document 720-1 & 720-2):
# Note: Q_50MHz is tabulated at 50 MHz; from Page 3 "Typical Q vs Frequency" curve,
# Q(f) scales as sqrt(f) between 10 MHz and 50 MHz: Q(f0) = Q_50MHz * sqrt(f0 / 50 MHz).
COILCRAFT_PARTS = [
    {
        "part": "2222SQ-161",
        "series": "2222SQ",
        "L_nh": 160.0,
        "Q_50mhz": 140.0,
        "srf_ghz": 1.00,
        "dcr_mohm": 8.25,
        "irms_a": 5.7,
        "A_length_mm": 7.37,
        "B_width_mm": 5.59,
        "C_height_mm": 5.69,
        "D_wind_mm": 6.60,
        "turns": 10,
        "wire_diam_mm": 0.60,
        "fits_tube_od_mm": 4.0,
        "sample_id_mm": 3.2,
    },
    {
        "part": "2222SQ-221",
        "series": "2222SQ",
        "L_nh": 220.0,
        "Q_50mhz": 140.0,
        "srf_ghz": 1.00,
        "dcr_mohm": 11.0,
        "irms_a": 5.0,
        "A_length_mm": 9.91,
        "B_width_mm": 5.59,
        "C_height_mm": 5.69,
        "D_wind_mm": 9.14,
        "turns": 14,
        "wire_diam_mm": 0.60,
        "fits_tube_od_mm": 4.0,
        "sample_id_mm": 3.2,
    },
    {
        "part": "2929SQ-331",
        "series": "2929SQ",
        "L_nh": 330.0,
        "Q_50mhz": 180.0,
        "srf_ghz": 0.66,
        "dcr_mohm": 12.5,
        "irms_a": 4.7,
        "A_length_mm": 10.29,
        "B_width_mm": 7.49,
        "C_height_mm": 7.24,
        "D_wind_mm": 9.53,
        "turns": 12,
        "wire_diam_mm": 0.72,
        "fits_tube_od_mm": 5.0,  # Clear inner opening = 6.05 x 5.80 mm -> fits standard 5 mm NMR tube!
        "sample_id_mm": 4.2,
    },
    {
        "part": "2929SQ-391",
        "series": "2929SQ",
        "L_nh": 390.0,
        "Q_50mhz": 180.0,
        "srf_ghz": 0.59,
        "dcr_mohm": 14.5,
        "irms_a": 4.4,
        "A_length_mm": 12.32,
        "B_width_mm": 7.49,
        "C_height_mm": 7.24,
        "D_wind_mm": 11.56,
        "turns": 14,
        "wire_diam_mm": 0.72,
        "fits_tube_od_mm": 5.0,
        "sample_id_mm": 4.2,
    },
    {
        "part": "2929SQ-431",
        "series": "2929SQ",
        "L_nh": 430.0,
        "Q_50mhz": 180.0,
        "srf_ghz": 0.55,
        "dcr_mohm": 15.5,
        "irms_a": 4.2,
        "A_length_mm": 13.21,
        "B_width_mm": 7.49,
        "C_height_mm": 7.24,
        "D_wind_mm": 12.45,
        "turns": 15,
        "wire_diam_mm": 0.72,
        "fits_tube_od_mm": 5.0,
        "sample_id_mm": 4.2,
    },
    {
        "part": "2929SQ-501",
        "series": "2929SQ",
        "L_nh": 500.0,
        "Q_50mhz": 180.0,
        "srf_ghz": 0.50,
        "dcr_mohm": 16.5,
        "irms_a": 4.3,
        "A_length_mm": 14.00,
        "B_width_mm": 7.49,
        "C_height_mm": 7.24,
        "D_wind_mm": 13.21,
        "turns": 17,
        "wire_diam_mm": 0.68,
        "fits_tube_od_mm": 5.0,
        "sample_id_mm": 4.2,
    },
]


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Evaluate 11.0 mm bore with 4 BX044-N52 square bars
    d_bore_m = 11.0e-3
    w_bar_m = 6.35e-3
    l_bar_m = 25.4e-3
    r_c_m = 0.5 * d_bore_m + 0.5 * w_bar_m  # 8.675 mm
    rods = halbach_dipole_magnets(
        center_radius=r_c_m,
        length=l_bar_m,
        remanence=1.48,
        rod_shape="square",
        rod_width=w_bar_m,
    )
    z_axis_m = np.linspace(-15.0e-3, 15.0e-3, 301)
    b0_on_axis = finite_magnet_array_b0(
        np.column_stack([np.zeros_like(z_axis_m), np.zeros_like(z_axis_m), z_axis_m]),
        rods,
        n_cross=11,
        n_length=51,
    )
    b0_mag = np.linalg.norm(b0_on_axis, axis=-1)
    b0_center_t = float(b0_mag[z_axis_m.size // 2])
    f0_hz = float(GAMMA_PROTON * b0_center_t / (2.0 * np.pi))

    t90_target_s = 7.0e-6
    b1_linear_target_t = 2.0 * (0.5 * np.pi) / (GAMMA_PROTON * t90_target_s)

    part_results = []
    for p in COILCRAFT_PARTS:
        mean_wx_m = (p["B_width_mm"] - p["wire_diam_mm"]) * 1e-3
        mean_hy_m = (p["C_height_mm"] - p["wire_diam_mm"]) * 1e-3
        clear_id_x_mm = p["B_width_mm"] - 2.0 * p["wire_diam_mm"]
        clear_id_y_mm = p["C_height_mm"] - 2.0 * p["wire_diam_mm"]
        outer_diag_mm = float(np.hypot(p["B_width_mm"], p["C_height_mm"]))

        segs = square_solenoid_segments(
            mean_wx_m,
            mean_hy_m,
            p["D_wind_mm"] * 1e-3,
            p["turns"],
        )

        # On-axis B1z(z) profile
        z_pts = np.column_stack([np.zeros_like(z_axis_m), np.zeros_like(z_axis_m), z_axis_m])
        b1_z = biot_savart(z_pts, segs, current=1.0)[:, 2]
        b1_center = float(b1_z[z_axis_m.size // 2])

        # Radial & axial homogeneity inside a 5 mm long sample plug
        r_sample_m = 0.5 * p["sample_id_mm"] * 1e-3
        grid_1d = np.linspace(-r_sample_m, r_sample_m, 9)
        z_plug = np.linspace(-2.5e-3, 2.5e-3, 11)
        xx, yy, zz = np.meshgrid(grid_1d, grid_1d, z_plug, indexing="ij")
        mask = (xx**2 + yy**2) <= r_sample_m**2
        vol_pts = np.column_stack([xx[mask], yy[mask], zz[mask]])
        b1_vol = biot_savart(vol_pts, segs, current=1.0)[:, 2]
        b1_rms_spread_pct = float(100.0 * np.std(b1_vol) / np.mean(b1_vol))

        # Midplane wall-to-center ratio
        b1_wall = float(
            biot_savart(np.array([[r_sample_m, 0.0, 0.0]]), segs, current=1.0)[0, 2]
        )
        wall_to_center = b1_wall / b1_center

        # Q at f0_hz from Coilcraft datasheet curve (skin-effect scaling from 50 MHz):
        q_at_f0 = float(p["Q_50mhz"] * np.sqrt((f0_hz / 1e6) / 50.0))
        l_h = p["L_nh"] * 1e-9
        r_ac_ohm = float(2.0 * np.pi * f0_hz * l_h / q_at_f0)
        c_tune_pf = float(1.0e12 / ((2.0 * np.pi * f0_hz) ** 2 * l_h))

        i_peak_a = b1_linear_target_t / b1_center
        p_peak_w = 0.5 * (i_peak_a**2) * r_ac_ohm
        v_peak_v = i_peak_a * (2.0 * np.pi * f0_hz * l_h)

        # Axial FWHM
        z_pos = z_axis_m[z_axis_m >= 0]
        b_pos = b1_z[z_axis_m >= 0] / b1_center
        fwhm_mm = float(2.0 * z_pos[np.argmin(np.abs(b_pos - 0.5))] * 1e3)

        part_results.append(
            {
                "part": p["part"],
                "L_nh": p["L_nh"],
                "length_A_mm": p["A_length_mm"],
                "outer_BxC_mm": f"{p['B_width_mm']:.2f} x {p['C_height_mm']:.2f}",
                "outer_diag_mm": round(outer_diag_mm, 2),
                "clear_inner_ID_mm": f"{clear_id_x_mm:.2f} x {clear_id_y_mm:.2f}",
                "fits_nmr_tube_od_mm": p["fits_tube_od_mm"],
                "Q_at_20MHz": round(q_at_f0, 1),
                "R_ac_ohm": round(r_ac_ohm, 3),
                "C_tune_pF": round(c_tune_pf, 1),
                "b1_center_mt_per_a": round(b1_center * 1e3, 3),
                "wall_to_center_ratio": round(wall_to_center, 3),
                "b1_rms_spread_5mm_pct": round(b1_rms_spread_pct, 1),
                "axial_fwhm_mm": round(fwhm_mm, 2),
                "i_peak_7us_a": round(i_peak_a, 2),
                "p_peak_7us_w": round(p_peak_w, 3),
                "v_coil_7us_v": round(v_peak_v, 1),
                "_b1_z_mt_per_a": b1_z * 1e3,
            }
        )

    # Create 2-panel visualization of 2929SQ inside the 11 mm BX044-N52 Halbach bore
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.5), dpi=160)
    fig.suptitle(
        f"Coilcraft 2929SQ Air-Core Inductors Inside 11.0 mm BX044-N52 Halbach Bore "
        f"(B0 = {b0_center_t*1e3:.1f} mT, f0 = {f0_hz/1e6:.2f} MHz)",
        fontsize=12,
        fontweight="bold",
    )

    # Panel 1: Mechanical Cross-Section in the xy plane showing 4 BX044-N52 bars, 11 mm bore,
    # Coilcraft 2929SQ (7.49 x 7.24 mm outer, 6.05 x 5.80 mm inner), and 5 mm NMR tube (4.95 mm OD)
    ax = axes[0]
    w_mm = w_bar_m * 1e3
    rc_mm = r_c_m * 1e3
    for rod in rods:
        cx_mm, cy_mm = rod.center[0] * 1e3, rod.center[1] * 1e3
        ax.add_patch(
            Rectangle(
                (cx_mm - 0.5 * w_mm, cy_mm - 0.5 * w_mm),
                w_mm,
                w_mm,
                facecolor="lightgray",
                edgecolor="k",
                lw=1.4,
            )
        )
        br_u = np.array(rod.br[:2]) / np.linalg.norm(rod.br[:2])
        ax.annotate(
            "",
            xy=(cx_mm + 0.35 * w_mm * br_u[0], cy_mm + 0.35 * w_mm * br_u[1]),
            xytext=(cx_mm - 0.35 * w_mm * br_u[0], cy_mm - 0.35 * w_mm * br_u[1]),
            arrowprops=dict(arrowstyle="->", color="red", lw=2.0),
        )
    # 11.0 mm Bore Circle
    ax.add_patch(
        Circle((0, 0), 5.5, fill=False, ls="--", lw=1.4, edgecolor="tab:blue", label="11.0 mm Bore Circle")
    )
    # Coilcraft 2929SQ outer & inner square outlines
    ax.add_patch(
        Rectangle(
            (-7.49 / 2, -7.24 / 2),
            7.49,
            7.24,
            facecolor="tab:orange",
            edgecolor="darkorange",
            alpha=0.35,
            lw=1.8,
            label="Coilcraft 2929SQ Outer (7.49 × 7.24 mm)",
        )
    )
    ax.add_patch(
        Rectangle(
            (-6.05 / 2, -5.80 / 2),
            6.05,
            5.80,
            facecolor="white",
            edgecolor="darkorange",
            ls=":",
            lw=1.4,
            label="2929SQ Clear ID (6.05 × 5.80 mm)",
        )
    )
    # Standard 5 mm NMR tube (OD = 4.95 mm, ID = 4.20 mm)
    ax.add_patch(
        Circle((0, 0), 4.95 / 2, facecolor="lightcyan", edgecolor="teal", lw=1.6, label="5 mm Glass NMR Tube (4.95 mm OD)")
    )
    ax.add_patch(
        Circle((0, 0), 4.20 / 2, facecolor="deepskyblue", edgecolor="none", alpha=0.45, label="Sample Volume (4.20 mm ID)")
    )
    ax.set_xlim(-13.5, 13.5)
    ax.set_ylim(-13.5, 13.5)
    ax.set_aspect("equal")
    ax.set_title("1. Cross-Section: 5 mm NMR Tube Inside 2929SQ Inside 11 mm Bore")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=7.3, loc="upper right")

    # Panel 2: On-Axis B1z(z)/I and B0(z) Profiles for 2929SQ & 2222SQ
    ax = axes[1]
    z_mm = z_axis_m * 1e3
    for pr in part_results:
        ls = "-" if pr["part"].startswith("2929SQ") else "--"
        ax.plot(
            z_mm,
            pr["_b1_z_mt_per_a"],
            ls=ls,
            lw=1.9,
            label=(
                f"{pr['part']} ({pr['L_nh']:.0f} nH, L={pr['length_A_mm']:.1f} mm): "
                f"±{pr['b1_rms_spread_5mm_pct']:.1f}% B1, P={pr['p_peak_7us_w']:.2f} W"
            ),
        )
    ax.axvspan(-2.5, 2.5, color="gray", alpha=0.13, label="±2.5 mm Active Sample Zone")
    ax.set_title("2. On-Axis B1(z)/I Profiles of Coilcraft 2929SQ & 2222SQ Inductors")
    ax.set_xlabel("Axial Position z (mm)")
    ax.set_ylabel("Axial RF Field Efficiency B1z(0, 0, z) / I (mT/A)")
    ax.set_xlim(-15.0, 15.0)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.4, loc="upper right")

    fig.tight_layout(rect=(0, 0, 1, 0.93))
    plot_path = out_dir / "coilcraft_2929sq_11mm_bore.png"
    fig.savefig(plot_path)
    plt.close(fig)

    clean_parts = [
        {k: v for k, v in p.items() if not k.startswith("_")}
        for p in part_results
    ]
    report = {
        "bore_diameter_mm": 11.0,
        "bar_center_radius_mm": 8.675,
        "corner_post_gap_mm": round((11.0 - 6.35) / np.sqrt(2.0), 3),
        "b0_center_mt": round(b0_center_t * 1e3, 2),
        "f0_center_mhz": round(f0_hz / 1e6, 3),
        "parts": clean_parts,
        "plot_path": str(plot_path),
    }
    out_json = out_dir / "coilcraft_2929sq_11mm_bore.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
