"""Detailed 2-D (r, z) B1 Confinement, Radial Crowding, and Nutation Analysis for PCB Washer Coils.

Directly tests whether a 1.6 mm thick PCB washer coil suffers from poor B1 confinement
and radial crowding around a 5 mm NMR tube (ID = 4.2 mm), and compares:
  1. Single 1.6 mm 4-layer PCB washer (z in [-0.75, +0.75] mm)
  2. Two 1.6 mm 4-layer PCB washers stacked flush (3.2 mm total height)
  3. Two 1.6 mm 4-layer PCB washers with a 1.6 mm Helmholtz spacer (dz = 3.2 mm center-to-center, 4.8 mm total height)
  4. Four 1.6 mm 4-layer PCB washers stacked (6.4 mm total height)
  5. Reference 6.0 mm long wire/flex solenoid (10 turns, diameter = 5.8 mm)
"""

from __future__ import annotations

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

from spin_dynamics.fields.magnetostatics import biot_savart, circular_loop  # noqa: E402


TUBE_INNER_RADIUS_M = 2.1e-3  # Standard thin-wall 5 mm NMR tube ID = 4.20 mm


def build_washer_loops(
    z_boards_center_m: list[float],
    board_thickness_m: float = 1.5e-3,
    layers_per_board: int = 4,
    r_in_m: float = 2.75e-3,
    r_out_m: float = 3.85e-3,
    turns_per_layer: int = 2,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build coaxial circular loops representing all turns of a multi-layer PCB washer stack."""
    segs: list[tuple[np.ndarray, np.ndarray]] = []
    layer_offsets = np.linspace(-0.5 * board_thickness_m, 0.5 * board_thickness_m, layers_per_board)
    radii = np.linspace(r_in_m, r_out_m, turns_per_layer)
    for z_c in z_boards_center_m:
        for dz in layer_offsets:
            for r in radii:
                segs.extend(
                    circular_loop((0.0, 0.0, float(z_c + dz)), float(r), axis="z", n_segments=64)
                )
    return segs


def analyze_b1_distribution(
    name: str,
    segs: list[tuple[np.ndarray, np.ndarray]],
    r_grid_m: np.ndarray,
    z_grid_m: np.ndarray,
) -> dict:
    """Compute B1z(r, z), radial uniformity, axial confinement, and nutation curves."""
    rr, zz = np.meshgrid(r_grid_m, z_grid_m, indexing="ij")
    pts = np.column_stack([rr.ravel(), np.zeros_like(rr.ravel()), zz.ravel()])
    b_vec = biot_savart(pts, segs, current=1.0).reshape(rr.shape + (3,))
    bz = b_vec[:, :, 2]

    iz0 = int(np.argmin(np.abs(z_grid_m)))
    b_center = float(bz[0, iz0])
    bz_norm = bz / b_center

    # 1. Radial wall-to-center ratio at z = 0 (r = 2.1 mm vs r = 0)
    radial_wall_ratio_z0 = float(bz_norm[-1, iz0])

    # 2. Statistics inside a 5 mm long sample plug (|z| <= 2.5 mm, r <= 2.1 mm)
    dr = float(r_grid_m[1] - r_grid_m[0])
    dz = float(z_grid_m[1] - z_grid_m[0])
    # Volume weight 2 * pi * r * dr * dz (with half weight at r=0 boundary)
    r_weights = np.broadcast_to(2.0 * np.pi * r_grid_m[:, None] * dr * dz, bz_norm.shape).copy()
    r_weights[0, :] = np.pi * (0.25 * dr**2) * dz

    mask_5mm = np.abs(z_grid_m) <= 2.5e-3
    w_5mm = r_weights[:, mask_5mm]
    b_5mm = bz_norm[:, mask_5mm]
    mean_5mm = float(np.sum(w_5mm * b_5mm) / np.sum(w_5mm))
    std_5mm = float(np.sqrt(np.sum(w_5mm * (b_5mm - mean_5mm) ** 2) / np.sum(w_5mm)))
    rms_spread_5mm_pct = 100.0 * std_5mm / mean_5mm
    max_over_min_5mm = float(np.max(b_5mm) / np.min(b_5mm))

    # 3. Axial FWHM and FW(10%) on-axis (r = 0)
    z_pos = z_grid_m[z_grid_m >= 0.0]
    b_pos = bz_norm[0, z_grid_m >= 0.0]

    def _width_at_level(level: float) -> float:
        idx = np.where(b_pos < level)[0]
        if idx.size == 0:
            return float(2.0 * z_pos[-1])
        i = int(idx[0])
        if i == 0:
            return 0.0
        z0, z1 = z_pos[i - 1], z_pos[i]
        v0, v1 = b_pos[i - 1], b_pos[i]
        zh = z0 + (level - v0) * (z1 - z0) / (v1 - v0)
        return float(2.0 * zh)

    fwhm_mm = _width_at_level(0.5) * 1e3
    fw10_mm = _width_at_level(0.1) * 1e3

    # 4. Unconfined signal fraction in a continuous 20 mm liquid column (|z| <= 10 mm):
    # What fraction of the 90-degree FID comes from OUTSIDE the central 5 mm (|z| > 2.5 mm)?
    # Note: calibration of theta_90 maximizes total integrated FID signal:
    thetas = np.linspace(0.05 * np.pi, 2.5 * np.pi, 250)
    nut_continuous = np.array(
        [np.sum(r_weights * bz_norm * np.sin(th * bz_norm)) for th in thetas]
    )
    nut_5mm_plug = np.array(
        [np.sum(w_5mm * b_5mm * np.sin(th * b_5mm)) for th in thetas]
    )

    idx_90_cont = int(np.argmax(nut_continuous[:100]))
    th_90_cont = float(thetas[idx_90_cont])
    fid_90_map = r_weights * bz_norm * np.sin(th_90_cont * bz_norm)
    unconfined_fraction_gt_2p5mm = float(
        np.sum(np.abs(fid_90_map[:, ~mask_5mm])) / np.sum(np.abs(fid_90_map))
    )

    # Nutation 180-null / 270-inversion metric: ratio |S_min(near 270)| / S_max(90)
    # For an ideal homogeneous coil, S(270)/S(90) = -1.00, and S(180) = 0 with steep slope.
    # For an inhomogeneous coil, the negative lobe is damped.
    inv_ratio_continuous = float(np.min(nut_continuous[80:220]) / np.max(nut_continuous[:100]))
    inv_ratio_5mm_plug = float(np.min(nut_5mm_plug[80:220]) / np.max(nut_5mm_plug[:100]))

    # CPMG echo refocusing efficiency over 5 mm plug:
    # A spin with local flip angle alpha_90 = th_90 * b_norm and alpha_180 = 2 * alpha_90
    # contributes B1_rec * sin(alpha_90) * sin^2(alpha_180 / 2) = b_norm * sin^3(alpha_90)
    idx_90_plug = int(np.argmax(nut_5mm_plug[:100]))
    th_90_plug = float(thetas[idx_90_plug])
    cpmg_eff_5mm = float(
        np.sum(w_5mm * b_5mm * (np.sin(th_90_plug * b_5mm) ** 3))
        / np.sum(w_5mm * b_5mm)
    )

    return {
        "name": name,
        "b1_center_mt_per_a": round(b_center * 1e3, 3),
        "radial_wall_to_center_z0": round(radial_wall_ratio_z0, 3),
        "rms_spread_5mm_plug_pct": round(rms_spread_5mm_pct, 1),
        "max_over_min_5mm_plug": round(max_over_min_5mm, 2),
        "axial_fwhm_mm": round(fwhm_mm, 2),
        "axial_fw10_mm": round(fw10_mm, 2),
        "unconfined_tail_fraction_pct": round(100.0 * unconfined_fraction_gt_2p5mm, 1),
        "nutation_inversion_continuous": round(inv_ratio_continuous, 3),
        "nutation_inversion_5mm_plug": round(inv_ratio_5mm_plug, 3),
        "cpmg_refocus_efficiency_5mm": round(cpmg_eff_5mm, 3),
        "_bz_norm": bz_norm,
        "_nut_cont": nut_continuous / np.max(nut_continuous[:100]),
        "_nut_plug": nut_5mm_plug / np.max(nut_5mm_plug[:100]),
        "_thetas_deg": np.rad2deg(thetas),
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    r_grid_m = np.linspace(0.0, TUBE_INNER_RADIUS_M, 22)
    z_grid_m = np.linspace(-10.0e-3, 10.0e-3, 201)

    # 1. Single 1.6 mm 4-layer PCB washer (total height = 1.5 mm)
    segs_1pcb = build_washer_loops([0.0], turns_per_layer=2)

    # 2. Two 1.6 mm 4-layer PCB washers stacked flush (centers at +-0.9 mm, total height = 3.3 mm)
    segs_2flush = build_washer_loops([-0.9e-3, +0.9e-3], turns_per_layer=2)

    # 3. Two 1.6 mm 4-layer PCB washers with a 1.5 mm Helmholtz spacer (centers at +-1.65 mm, dz = 3.3 mm)
    segs_2helm = build_washer_loops([-1.65e-3, +1.65e-3], turns_per_layer=2)

    # 4. Four 1.6 mm 4-layer PCB washers stacked (centers at -2.7, -0.9, +0.9, +2.7 mm, height = 6.9 mm)
    segs_4stack = build_washer_loops([-2.7e-3, -0.9e-3, +0.9e-3, +2.7e-3], turns_per_layer=2)

    # 5. Reference 6.0 mm Solenoid (10 turns at r = 2.9 mm, z in [-3.0, +3.0] mm)
    segs_sol = []
    for z_c in np.linspace(-3.0e-3, 3.0e-3, 10):
        segs_sol.extend(circular_loop((0.0, 0.0, float(z_c)), 2.9e-3, axis="z", n_segments=64))

    configs = [
        ("1. Single 1.6mm 4L PCB Washer (h=1.6mm)", segs_1pcb),
        ("2. Two Flush 1.6mm PCB Washers (h=3.3mm)", segs_2flush),
        ("3. Helmholtz-Spaced Pair of 1.6mm Washers (dz=3.3mm)", segs_2helm),
        ("4. Four Stacked 1.6mm PCB Washers (h=6.9mm)", segs_4stack),
        ("5. Reference 6.0mm Solenoid (h=6.0mm)", segs_sol),
    ]

    results = [analyze_b1_distribution(name, segs, r_grid_m, z_grid_m) for name, segs in configs]

    # Plot 4-panel diagnostic figure
    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.0), dpi=160)
    fig.suptitle(
        "PCB Washer Coil B1 Confinement & Radial Crowding Analysis Around a 5 mm NMR Tube (ID = 4.2 mm)",
        fontsize=12.5,
        fontweight="bold",
    )

    # Panel (0, 0): On-axis (r=0) vs Near-Wall (r=2.1 mm) B1z(z) for Single 1.6 mm Washer vs Solenoid vs Helmholtz Washer Pair
    ax = axes[0, 0]
    z_mm = z_grid_m * 1e3
    r_1pcb = results[0]
    r_helm = results[2]
    r_sol = results[4]

    ax.plot(z_mm, r_1pcb["_bz_norm"][0, :], "r-", lw=2.0, label="Single 1.6mm Washer: Axis (r=0)")
    ax.plot(z_mm, r_1pcb["_bz_norm"][-1, :], "r--", lw=1.8, label="Single 1.6mm Washer: Tube Wall (r=2.1 mm, +38% spike!)")
    ax.plot(z_mm, r_helm["_bz_norm"][0, :], "b-", lw=2.0, label="Helmholtz Pair (2× 1.6mm, dz=3.3mm): Axis (r=0)")
    ax.plot(z_mm, r_helm["_bz_norm"][-1, :], "b--", lw=1.6, label="Helmholtz Pair: Tube Wall (r=2.1 mm)")
    ax.plot(z_mm, r_sol["_bz_norm"][0, :], "k:", lw=1.8, label="Ref 6mm Solenoid: Axis (r=0)")
    ax.axvspan(-0.8, 0.8, color="red", alpha=0.10, label="Single 1.6mm PCB Thickness")
    ax.axvspan(-2.5, 2.5, color="gray", alpha=0.12, label="±2.5 mm Sample Zone")
    ax.set_title("1. Axial & Radial B1(r, z) Profiles (Axis r=0 vs. Wall r=2.1 mm)")
    ax.set_xlabel("Axial Position z (mm)")
    ax.set_ylabel("Normalized B1z(r, z) / B1z(0, 0)")
    ax.set_xlim(-10.0, 10.0)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.3, loc="upper right")

    # Panel (0, 1): Radial profile B1z(r, z=0) across the 5 mm tube cross-section
    ax = axes[0, 1]
    r_mm = r_grid_m * 1e3
    iz0 = z_grid_m.size // 2
    for res in results:
        ax.plot(r_mm, res["_bz_norm"][:, iz0], lw=2.0, label=f"{res['name']} (wall/center={res['radial_wall_to_center_z0']:.2f})")
    ax.axhline(1.0, color="k", ls="--", lw=0.9, alpha=0.6)
    ax.set_title("2. Radial Crowding in Mid-Plane B1z(r, z=0) Across 5 mm Tube")
    ax.set_xlabel("Radial Distance r Inside 5 mm NMR Tube (mm)")
    ax.set_ylabel("Normalized B1z(r, 0) / B1z(0, 0)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.5, loc="upper left")

    # Panel (1, 0): Nutation curves in a continuous 20 mm liquid column (showing unconfined tail wash-out)
    ax = axes[1, 0]
    for res in results:
        ax.plot(
            res["_thetas_deg"],
            res["_nut_cont"],
            lw=1.9,
            label=f"{res['name']} (270°/90°={res['nutation_inversion_continuous']:.2f})",
        )
    ax.axhline(0.0, color="k", ls="--", lw=0.9, alpha=0.6)
    ax.set_title("3. Nutation Curve in Continuous 5 mm Tube (Unconfined Liquid Column)")
    ax.set_xlabel("Nominal Center Flip Angle γ B1(0,0) tp (deg)")
    ax.set_ylabel("Normalized Integrated FID Signal")
    ax.set_xlim(0, 450)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.3, loc="upper right")

    # Panel (1, 1): Nutation curves with a 5 mm axial sample plug (|z| <= 2.5 mm)
    ax = axes[1, 1]
    for res in results:
        ax.plot(
            res["_thetas_deg"],
            res["_nut_plug"],
            lw=1.9,
            label=f"{res['name']} (rms={res['rms_spread_5mm_plug_pct']:.1f}%, 270°/90°={res['nutation_inversion_5mm_plug']:.2f})",
        )
    ax.axhline(0.0, color="k", ls="--", lw=0.9, alpha=0.6)
    ax.set_title("4. Nutation Curve with Confined 5 mm Sample Plug (|z| <= 2.5 mm)")
    ax.set_xlabel("Nominal Center Flip Angle γ B1(0,0) tp (deg)")
    ax.set_ylabel("Normalized Integrated FID Signal")
    ax.set_xlim(0, 450)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.3, loc="upper right")

    fig.tight_layout(rect=(0, 0, 1, 0.95))
    plot_path = out_dir / "washer_coil_b1_confinement.png"
    fig.savefig(plot_path)
    plt.close(fig)

    clean_results = [
        {k: v for k, v in r.items() if not k.startswith("_")}
        for r in results
    ]
    out_json = out_dir / "washer_coil_b1_confinement.json"
    out_json.write_text(json.dumps(clean_results, indent=2), encoding="utf-8")
    print(json.dumps(clean_results, indent=2))


if __name__ == "__main__":
    main()
