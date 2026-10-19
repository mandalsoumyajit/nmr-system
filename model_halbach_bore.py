"""4-Bar Square Halbach Dipole Model using K&J Magnetics BX044-N52 Bar Magnets.

Uses ``spin_dynamics.fields.magnetostatics`` from ``MRSpinDynamics`` to
compute the 3-D and on-axis magnetic field distribution B0(z) as a function of
the inner diameter of the bore (D_bore) for four 1" x 1/4" x 1/4" N52 square
bar magnets (K&J Magnetics SKU: bx044-n52), and compares them against the
1/4" x 1" cylindrical magnets (d4x0dia-n52).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
import numpy as np

# Import magnetostatics functions directly from MRSpinDynamics
MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.fields.magnetostatics import (  # noqa: E402
    GAMMA_PROTON,
    finite_magnet_array_b0,
    halbach_dipole_magnets,
    sample_halbach_dipole_field,
)


# K&J Magnetics BX044-N52 (1" x 1/4" x 1/4" bar) & D4X0DIA-N52 (1/4" x 1" cylinder) specs
BAR_WIDTH_M = 0.25 * 25.4e-3        # 1/4" = 6.35 mm
HALF_WIDTH_M = 0.5 * BAR_WIDTH_M    # 3.175 mm
BAR_LENGTH_M = 1.00 * 25.4e-3       # 1.0" = 25.40 mm
N52_REMANENCE_T = 1.48              # Br_max = 14,800 Gauss = 1.48 T
BX044_PRICE_USD = 3.30              # $3.30 each ($13.20 for 4 bars)


def bore_to_center_radius(d_bore_m: float | np.ndarray) -> float | np.ndarray:
    """Convert clear inscribed bore diameter D_bore to bar-center radius R_c."""
    return 0.5 * d_bore_m + HALF_WIDTH_M


def min_square_bore_diameter_m(min_corner_gap_m: float = 0.0) -> float:
    """Minimum bore diameter before adjacent axis-aligned square bars touch at corners.

    Inner corners of adjacent bars are at (D_bore/2, w/2) and (w/2, D_bore/2).
    Non-overlapping requires D_bore >= w + sqrt(2) * min_corner_gap.
    """
    return float(BAR_WIDTH_M + np.sqrt(2.0) * min_corner_gap_m)


def compute_on_axis_profile(
    d_bore_m: float,
    z_axis_m: np.ndarray,
    *,
    rod_shape: Literal["square", "cylinder"] = "square",
    remanence_t: float = N52_REMANENCE_T,
    n_cross: int = 9,
    n_length: int = 41,
) -> dict[str, np.ndarray | float]:
    """Evaluate on-axis B0(0, 0, z) for a given bore inner diameter using MRSpinDynamics."""
    r_center_m = float(bore_to_center_radius(d_bore_m))
    rods = halbach_dipole_magnets(
        center_radius=r_center_m,
        length=BAR_LENGTH_M,
        remanence=remanence_t,
        rod_shape=rod_shape,
        rod_radius=HALF_WIDTH_M if rod_shape == "cylinder" else None,
        rod_width=BAR_WIDTH_M if rod_shape == "square" else None,
        field_angle=0.0,
    )
    pts = np.column_stack(
        [np.zeros_like(z_axis_m), np.zeros_like(z_axis_m), z_axis_m]
    )
    b_vec = finite_magnet_array_b0(
        pts,
        rods,
        n_cross=n_cross,
        n_length=n_length,
    )
    b_mag = np.linalg.norm(b_vec, axis=-1)
    bx = b_vec[:, 0]
    larmor_mhz = (GAMMA_PROTON / (2.0 * np.pi * 1e6)) * b_mag

    iz0 = int(np.argmin(np.abs(z_axis_m)))
    b0_center = float(b_mag[iz0])
    f0_center_mhz = float(larmor_mhz[iz0])

    # Second derivative d^2 B0 / dz^2 at z = 0 using central quadratic fit over |z| <= 1.5 mm
    mask_center = np.abs(z_axis_m) <= 1.5e-3
    poly = np.polyfit(z_axis_m[mask_center], b_mag[mask_center], 2)
    d2b_dz2_t_per_m2 = float(2.0 * poly[0])

    # Axial homogeneous lengths where |B0(z) - B0(0)| / B0(0) <= threshold
    frac_dev = np.abs(b_mag - b0_center) / b0_center
    z_pos = z_axis_m[z_axis_m >= 0.0]
    dev_pos = frac_dev[z_axis_m >= 0.0]

    def _full_width_at_tol(tol: float) -> float:
        idx = np.where(dev_pos > tol)[0]
        if idx.size == 0:
            return float(2.0 * z_pos[-1])
        i = int(idx[0])
        if i == 0:
            return 0.0
        z0, z1 = z_pos[i - 1], z_pos[i]
        d0, d1 = dev_pos[i - 1], dev_pos[i]
        z_half = z0 + (tol - d0) * (z1 - z0) / max(d1 - d0, 1e-30)
        return float(2.0 * z_half)

    dz_1000ppm_mm = _full_width_at_tol(1e-3) * 1e3  # 0.1%
    dz_1pct_mm = _full_width_at_tol(1e-2) * 1e3     # 1.0%
    dz_fwhm_mm = _full_width_at_tol(0.5) * 1e3      # FWHM (50% drop)

    # Peak-to-peak variation over central 5 mm sample length (|z| <= 2.5 mm)
    mask_5mm = np.abs(z_axis_m) <= 2.5e-3
    droop_5mm_mt = float((b0_center - np.min(b_mag[mask_5mm])) * 1e3)
    droop_5mm_pct = float(100.0 * (b0_center - np.min(b_mag[mask_5mm])) / b0_center)
    bandwidth_5mm_khz = float((f0_center_mhz - np.min(larmor_mhz[mask_5mm])) * 1e3)

    # Minimum corner-to-corner gap between adjacent square bars
    corner_gap_mm = float(((d_bore_m - BAR_WIDTH_M) / np.sqrt(2.0)) * 1e3)

    return {
        "d_bore_mm": float(d_bore_m * 1e3),
        "r_center_mm": float(r_center_m * 1e3),
        "corner_gap_mm": corner_gap_mm,
        "b0_center_mt": b0_center * 1e3,
        "f0_center_mhz": f0_center_mhz,
        "d2b_dz2_mt_per_mm2": d2b_dz2_t_per_m2 * 1e-3,
        "dz_1000ppm_mm": dz_1000ppm_mm,
        "dz_1pct_mm": dz_1pct_mm,
        "dz_fwhm_mm": dz_fwhm_mm,
        "droop_5mm_mt": droop_5mm_mt,
        "droop_5mm_pct": droop_5mm_pct,
        "bandwidth_5mm_khz": bandwidth_5mm_khz,
        "b_mag_mt": b_mag * 1e3,
        "bx_mt": bx * 1e3,
        "larmor_mhz": larmor_mhz,
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    z_axis_m = np.linspace(-30.0e-3, 30.0e-3, 601)

    # 1. Representative discrete bore diameters (mm) >= 6.35 mm (square corner contact limit)
    representative_bores_mm = [6.35, 7.5, 8.5, 10.0, 11.5, 13.0, 15.0, 20.0, 25.0]
    sq_profiles = {
        d_mm: compute_on_axis_profile(d_mm * 1e-3, z_axis_m, rod_shape="square")
        for d_mm in representative_bores_mm
    }
    cyl_profiles = {
        d_mm: compute_on_axis_profile(d_mm * 1e-3, z_axis_m, rod_shape="cylinder")
        for d_mm in representative_bores_mm
    }

    # 2. Continuous sweep from D_bore = 6.35 mm (closed square box limit) to 28.0 mm
    d_min_sq_mm = min_square_bore_diameter_m(0.0) * 1e3
    d_min_sq_print_mm = min_square_bore_diameter_m(0.8e-3) * 1e3  # 0.8 mm corner post
    sweep_bores_mm = np.linspace(d_min_sq_mm, 28.0, 55)
    sweep_sq = [
        compute_on_axis_profile(d_mm * 1e-3, z_axis_m, rod_shape="square", n_cross=7, n_length=31)
        for d_mm in sweep_bores_mm
    ]
    sweep_cyl = [
        compute_on_axis_profile(d_mm * 1e-3, z_axis_m, rod_shape="cylinder", n_cross=7, n_length=31)
        for d_mm in sweep_bores_mm
    ]

    # 3. 3-D field map of a 10.0 mm bore with square BX044-N52 bars using sample_halbach_dipole_field
    d_nominal_mm = 10.0
    r_c_nominal_m = float(bore_to_center_radius(d_nominal_mm * 1e-3))
    xy_fov_m = 9.0e-3
    xy_axis = np.linspace(-0.5 * xy_fov_m, 0.5 * xy_fov_m, 41)
    z_map_axis = np.linspace(-20.0e-3, 20.0e-3, 35)
    field_maps_10mm_sq = sample_halbach_dipole_field(
        xy_axis,
        xy_axis,
        z_map_axis,
        center_radius=r_c_nominal_m,
        length=BAR_LENGTH_M,
        remanence=N52_REMANENCE_T,
        rod_shape="square",
        rod_width=BAR_WIDTH_M,
        field_angle=0.0,
        n_cross=9,
        n_length=41,
    )

    b_surface_mt = np.array([res["b_mag_mt"] for res in sweep_sq])

    # Generate 6-panel comparison figure
    fig, axes = plt.subplots(2, 3, figsize=(17.0, 10.0), dpi=160)
    fig.suptitle(
        "4-Bar Square Halbach Dipole Model — K&J Magnetics BX044-N52 (1\" × 1/4\" × 1/4\" N52 Bars, Br = 1.48 T)\n"
        "Computed with MRSpinDynamics (spin_dynamics.fields.magnetostatics)",
        fontsize=13,
        fontweight="bold",
    )

    # Panel (0, 0): On-axis field distribution B0(0, 0, z) for square BX044-N52 bars
    ax = axes[0, 0]
    cmap = plt.cm.plasma(np.linspace(0.05, 0.92, len(representative_bores_mm)))
    for color, d_mm in zip(cmap, representative_bores_mm):
        prof = sq_profiles[d_mm]
        ax.plot(
            z_axis_m * 1e3,
            prof["b_mag_mt"],
            color=color,
            lw=1.8,
            label=(
                f"D={d_mm:4.1f} mm: {prof['b0_center_mt']:5.0f} mT "
                f"({prof['f0_center_mhz']:4.1f} MHz)"
            ),
        )
    ax.axvspan(-12.7, 12.7, color="gray", alpha=0.12, label="Magnet length (±12.7 mm)")
    ax.set_title("1. Square Bar On-Axis Field B0(0, 0, z) vs. Bore ID")
    ax.set_xlabel("Axial Position z (mm)")
    ax.set_ylabel("On-Axis |B0(0, 0, z)| (mT)")
    ax.set_xlim(-30.0, 30.0)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.3, loc="upper right")

    # Panel (0, 1): Direct Comparison at D_bore = 10 mm & 8.5 mm (BX044-N52 Square vs D4X0DIA-N52 Cylinder)
    ax = axes[0, 1]
    for d_mm, col in [(6.35, "tab:purple"), (8.5, "tab:blue"), (10.0, "tab:red"), (15.0, "tab:green")]:
        p_sq = sq_profiles[d_mm]
        p_cy = cyl_profiles[d_mm]
        ratio = p_sq["b0_center_mt"] / p_cy["b0_center_mt"]
        ax.plot(
            z_axis_m * 1e3,
            p_sq["b_mag_mt"],
            color=col,
            lw=2.0,
            label=f"Square BX044 (D={d_mm} mm): {p_sq['b0_center_mt']:.0f} mT ({ratio:.2f}× cyl)",
        )
        ax.plot(
            z_axis_m * 1e3,
            p_cy["b_mag_mt"],
            color=col,
            ls="--",
            lw=1.4,
            alpha=0.75,
            label=f"Cylinder D4X0DIA (D={d_mm} mm): {p_cy['b0_center_mt']:.0f} mT",
        )
    ax.set_title("2. Square (BX044) vs. Cylinder (D4X0DIA) Field Boost")
    ax.set_xlabel("Axial Position z (mm)")
    ax.set_ylabel("On-Axis |B0(0, 0, z)| (mT)")
    ax.set_xlim(-28.0, 28.0)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.0, loc="upper right")

    # Panel (0, 2): Center B0(0) & Larmor Frequency vs. Bore ID (Square vs Cylinder)
    ax = axes[0, 2]
    b0_sq_mt = np.array([r["b0_center_mt"] for r in sweep_sq])
    b0_cy_mt = np.array([r["b0_center_mt"] for r in sweep_cyl])
    f0_sq_mhz = np.array([r["f0_center_mhz"] for r in sweep_sq])

    ax.plot(sweep_bores_mm, b0_sq_mt, "b-", lw=2.3, label="Square Bars BX044-N52 (4/π = 1.273× area)")
    ax.plot(sweep_bores_mm, b0_cy_mt, "k--", lw=1.6, alpha=0.75, label="Cylindrical Rods D4X0DIA-N52")
    ax.axvline(d_min_sq_mm, color="tab:red", ls=":", lw=1.3, label=f"Corner Touch Limit ({d_min_sq_mm:.2f} mm)")
    ax.axvline(d_min_sq_print_mm, color="tab:orange", ls="-.", lw=1.3, label=f"Min 0.8 mm Corner Post ({d_min_sq_print_mm:.2f} mm)")
    ax.plot([10.0], [sq_profiles[10.0]["b0_center_mt"]], "ro", ms=7, label=f"D=10 mm: {sq_profiles[10.0]['b0_center_mt']:.1f} mT ({sq_profiles[10.0]['f0_center_mhz']:.2f} MHz)")
    ax.set_title("3. Center Field B0(0) & Larmor Freq vs. Bore ID")
    ax.set_xlabel("Bore Inner Diameter D_bore (mm)")
    ax.set_ylabel("Center Field B0(0) (mT)", color="b")
    ax.tick_params(axis="y", labelcolor="b")
    ax.set_xlim(6.0, 28.0)
    ax.grid(True, alpha=0.3)

    ax_freq = ax.twinx()
    ax_freq.plot(sweep_bores_mm, f0_sq_mhz, color="none")
    ax_freq.set_ylabel("1H Larmor Frequency f0(0) (MHz)", color="tab:purple")
    ax_freq.tick_params(axis="y", labelcolor="tab:purple")
    ax_freq.set_ylim(ax.get_ylim()[0] * (GAMMA_PROTON / (2 * np.pi * 1e9)), ax.get_ylim()[1] * (GAMMA_PROTON / (2 * np.pi * 1e9)))
    ax.legend(fontsize=7.3, loc="upper right")

    # Panel (1, 0): 2-D Contour Map of B0(z, D_bore) for BX044-N52 Square Bars
    ax = axes[1, 0]
    zz_grid, dd_grid = np.meshgrid(z_axis_m * 1e3, sweep_bores_mm)
    im = ax.pcolormesh(zz_grid, dd_grid, b_surface_mt, shading="auto", cmap="viridis")
    cs = ax.contour(
        zz_grid,
        dd_grid,
        b_surface_mt,
        levels=[150, 250, 350, 450, 550, 700, 850],
        colors="white",
        linewidths=0.9,
    )
    ax.clabel(cs, fmt="%d mT", fontsize=7.5)
    ax.axhline(10.0, color="cyan", ls="--", lw=1.2, label="D_bore = 10.0 mm")
    ax.set_title("4. Square-Bar On-Axis Field Map B0(z, D_bore) (mT)")
    ax.set_xlabel("Axial Position z (mm)")
    ax.set_ylabel("Bore Inner Diameter D_bore (mm)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="|B0(0, 0, z)| (mT)")

    # Panel (1, 1): Axial Homogeneity Zone & 5 mm Sample Droop vs. Bore ID
    ax = axes[1, 1]
    dz_1pct = np.array([r["dz_1pct_mm"] for r in sweep_sq])
    dz_1000ppm = np.array([r["dz_1000ppm_mm"] for r in sweep_sq])
    droop_5mm_pct = np.array([r["droop_5mm_pct"] for r in sweep_sq])

    ax.plot(sweep_bores_mm, dz_1pct, "tab:blue", lw=2.0, label="Axial ±1.0% Zone Width Δz (mm)")
    ax.plot(sweep_bores_mm, dz_1000ppm, "tab:cyan", lw=2.0, label="Axial ±0.1% (1000 ppm) Width Δz (mm)")
    ax.axvline(10.0, color="gray", ls=":", lw=1.2)
    ax.set_title("5. Axial Homogeneous Zone & 5 mm Sample Droop")
    ax.set_xlabel("Bore Inner Diameter D_bore (mm)")
    ax.set_ylabel("Axial Homogeneous Zone Width Δz (mm)", color="tab:blue")
    ax.tick_params(axis="y", labelcolor="tab:blue")
    ax.grid(True, alpha=0.3)

    ax_droop = ax.twinx()
    ax_droop.plot(sweep_bores_mm, droop_5mm_pct, "tab:red", ls="--", lw=1.8, label="Axial Droop over 5 mm Sample (%)")
    ax_droop.set_ylabel("Field Droop over 5 mm Length (%)", color="tab:red")
    ax_droop.tick_params(axis="y", labelcolor="tab:red")

    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax_droop.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, fontsize=7.5, loc="upper right")

    # Panel (1, 2): Mid-plane cross-section (z = 0) showing the 4 square BX044-N52 bars and 10 mm bore
    ax = axes[1, 2]
    iz_mid = int(np.argmin(np.abs(z_map_axis)))
    b_mid_mt = field_maps_10mm_sq.b0_magnitude[:, :, iz_mid] * 1e3
    extent_xy = [xy_axis[0] * 1e3, xy_axis[-1] * 1e3, xy_axis[0] * 1e3, xy_axis[-1] * 1e3]
    im_xy = ax.imshow(
        b_mid_mt.T,
        origin="lower",
        extent=extent_xy,
        cmap="magma",
        aspect="equal",
    )
    skip = 4
    ax.quiver(
        xy_axis[::skip] * 1e3,
        xy_axis[::skip] * 1e3,
        field_maps_10mm_sq.b0_vector[::skip, ::skip, iz_mid, 0].T,
        field_maps_10mm_sq.b0_vector[::skip, ::skip, iz_mid, 1].T,
        color="white",
        scale=4.8,
        width=0.005,
    )
    r_bore_mm = 0.5 * d_nominal_mm
    r_c_mm = r_c_nominal_m * 1e3
    w_mm = BAR_WIDTH_M * 1e3
    ax.add_patch(
        Circle((0.0, 0.0), r_bore_mm, fill=False, ls="--", lw=1.6, edgecolor="cyan", label="10 mm Bore ID")
    )
    for rod in field_maps_10mm_sq.rods:
        cx_mm, cy_mm = rod.center[0] * 1e3, rod.center[1] * 1e3
        ax.add_patch(
            Rectangle(
                (cx_mm - 0.5 * w_mm, cy_mm - 0.5 * w_mm),
                w_mm,
                w_mm,
                facecolor="lightgray",
                edgecolor="k",
                lw=1.3,
                alpha=0.88,
            )
        )
        br_vec = np.array(rod.br[:2])
        br_unit = br_vec / np.linalg.norm(br_vec)
        ax.annotate(
            "",
            xy=(cx_mm + 0.34 * w_mm * br_unit[0], cy_mm + 0.34 * w_mm * br_unit[1]),
            xytext=(cx_mm - 0.34 * w_mm * br_unit[0], cy_mm - 0.34 * w_mm * br_unit[1]),
            arrowprops=dict(arrowstyle="->", color="red", lw=2.0),
        )
    lim_mm = r_c_mm + 0.5 * w_mm + 1.5
    ax.set_xlim(-lim_mm, lim_mm)
    ax.set_ylim(-lim_mm, lim_mm)
    ax.set_title("6. Square-Bar Mid-Plane Geometry (D_bore = 10 mm)")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    fig.colorbar(im_xy, ax=ax, fraction=0.046, pad=0.04, label="Mid-plane |B0| (mT)")

    fig.tight_layout(rect=(0, 0, 1, 0.95))
    plot_path = out_dir / "halbach_bx044_n52_bore_analysis.png"
    fig.savefig(plot_path)
    plt.close(fig)

    summary_table = []
    for d_mm in representative_bores_mm:
        p_sq = sq_profiles[d_mm]
        p_cy = cyl_profiles[d_mm]
        summary_table.append(
            {
                "d_bore_mm": p_sq["d_bore_mm"],
                "r_center_mm": round(p_sq["r_center_mm"], 3),
                "corner_gap_mm": round(p_sq["corner_gap_mm"], 3),
                "b0_square_mt": round(p_sq["b0_center_mt"], 2),
                "b0_cylinder_mt": round(p_cy["b0_center_mt"], 2),
                "square_vs_cylinder_ratio": round(p_sq["b0_center_mt"] / p_cy["b0_center_mt"], 4),
                "f0_square_mhz": round(p_sq["f0_center_mhz"], 3),
                "d2b_dz2_mt_per_mm2": round(p_sq["d2b_dz2_mt_per_mm2"], 4),
                "dz_1000ppm_mm": round(p_sq["dz_1000ppm_mm"], 2),
                "dz_1pct_mm": round(p_sq["dz_1pct_mm"], 2),
                "dz_fwhm_mm": round(p_sq["dz_fwhm_mm"], 2),
                "droop_5mm_mt": round(p_sq["droop_5mm_mt"], 2),
                "droop_5mm_pct": round(p_sq["droop_5mm_pct"], 3),
                "bandwidth_5mm_khz": round(p_sq["bandwidth_5mm_khz"], 1),
            }
        )

    report = {
        "magnet_sku": "K&J Magnetics BX044-N52",
        "bar_dimensions_mm": [25.4, 6.35, 6.35],
        "remanence_t": N52_REMANENCE_T,
        "total_magnet_cost_usd": round(4 * BX044_PRICE_USD, 2),
        "min_bore_corner_touch_mm": round(d_min_sq_mm, 3),
        "min_bore_0p8mm_corner_post_mm": round(d_min_sq_print_mm, 3),
        "representative_bores": summary_table,
        "plot_path": str(plot_path),
    }
    report_path = out_dir / "halbach_bx044_n52_bore_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
