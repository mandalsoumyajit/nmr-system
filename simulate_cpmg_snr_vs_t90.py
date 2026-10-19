"""Estimate CPMG Single-Scan SNR After Matched Filtering vs. T90 Pulse Length
for Water Samples in Enclosed (Halbach) and Single-Sided (NMR-MOUSE) Geometries.

Adapts the complete enclosed and single-sided water-sample workflows in
``MRSpinDynamics\\PythonSpinDynamics`` and ``MATLABSpinDynamics``:
  1. Enclosed Halbach Geometry:
     - ``spin_dynamics.workflows.portable_halbach`` (``PortableHalbachMRIConfig``,
       ``summarize_portable_halbach_design``, ``RFPulseLengthSweep``,
       ``_solenoid_segments``, ``sample_halbach_dipole_field``, ``biot_savart``,
       ``circular_b1_component_magnitude``)
     - ``examples/plot_portable_halbach_adaptive_mri.py``
  2. Single-Sided (NMR-MOUSE) Open Geometry:
     - ``spin_dynamics.workflows.single_sided`` & ``examples/plot_nmr_mouse_fields.py``
     - ``examples/plot_nmr_mouse_depth_profile_solved.py`` & ``plot_nmr_mouse_thermal.py``
     - ``MATLABSpinDynamics/Version_3/code/Z_Magnetization_Single_Sided/set_params_matched_SS.m``
  3. Water Sample, Spin Noise & Matched-Probe CPMG Engine:
     - ``spin_dynamics.sample`` (``water_sample``, ``cylinder_geometry``, ``cuboid_geometry``)
     - ``spin_dynamics.spin_noise`` (``SampleCoupling`` coupled into
       ``matched_probe_output_noise_density``)
     - ``spin_dynamics.probes.matched`` (``matching_network_design2``, ``find_coil_current``)
     - ``spin_dynamics.workflows.acquisition.calc_macq_matched_probe_relax4``
     - ``spin_dynamics.noise`` (``NoiseSpec``, ``matched_probe_output_noise_density``,
       ``add_received_noise``, ``estimate_matched_filter_snr``)
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Import MRSpinDynamics without modifying it
MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.core.numerics import trapezoid  # noqa: E402
from spin_dynamics.core.rotations import calc_rotation_matrix  # noqa: E402
from spin_dynamics.fields.magnetostatics import (  # noqa: E402
    FiniteMagnetRod,
    GAMMA_PROTON,
    biot_savart,
    circular_loop,
    finite_magnet_array_b0,
    halbach_dipole_magnets,
    nmr_mouse_magnets,
    sample_magnet_field,
)
from spin_dynamics.motion import circular_b1_component_magnitude  # noqa: E402
from spin_dynamics.noise import (  # noqa: E402
    NoiseSpec,
    add_received_noise,
    estimate_matched_filter_snr,
    matched_probe_output_noise_density,
)
from spin_dynamics.phase_cycling import cpmg_two_step_phase_cycle  # noqa: E402
from spin_dynamics.probes.matched import (  # noqa: E402
    find_coil_current,
    matching_network_design2,
)
from spin_dynamics.sample import (  # noqa: E402
    cuboid_geometry,
    cylinder_geometry,
    water_sample,
)
from spin_dynamics.spin_noise import (  # noqa: E402
    MU0,
    SampleCoupling,
    sample_coupling_from_sample,
)
from spin_dynamics.workflows.acquisition import (  # noqa: E402
    calc_macq_matched_probe_relax4,
)


# ---------------------------------------------------------------------------
# Physical & Hardware Constants for the EECS 397 20.17 MHz NMR Spectrometer
# ---------------------------------------------------------------------------
BOLTZMANN_K = 1.380649e-23
HBAR = 1.054571817e-34
TEMP_K = 293.15  # 20 C room temperature (matches PortableHalbachMRIConfig)

# Magnet: 4x K&J BX044-N52 (25.4 x 6.35 x 6.35 mm) with 11.0 mm clear bore
BORE_DIAMETER_M = 11.0e-3
BAR_WIDTH_M = 6.35e-3
BAR_LENGTH_M = 25.4e-3
N52_REMANENCE_T = 1.48
B0_CENTER_T = 0.473729
F0_HZ = (GAMMA_PROTON / (2.0 * np.pi)) * B0_CENTER_T  # 20.170 MHz
W0_RAD_S = 2.0 * np.pi * F0_HZ

# Coilcraft 2929SQ-331 Air-Core Probe Coil inside 11.0 mm bore
COIL_L_H = 330.0e-9
COIL_Q_UNLOADED = 114.3
COIL_RC_OHM = W0_RAD_S * COIL_L_H / COIL_Q_UNLOADED  # 0.3660 Ohm
COIL_B1_PER_A_T = 1.1803e-3  # Linear B1_xy / I at center (T/A)
COIL_B1_PLUS_PER_A_T = 0.5 * COIL_B1_PER_A_T  # Rotating-frame B1+ / I (T/A)
COIL_LENGTH_M = 10.29e-3
COIL_EQ_RADIUS_M = 0.5 * 6.60e-3
COIL_TURNS = 10

# Balanced 100-Ohm Matching Network + ADGS5412 Duplexer + PWB2010L (100:50 Balun)
R_DIFF_MATCH_OHM = 100.0
ADGS5412_RON_OHM = 9.20  # From ADGS5412.sub at +/-12V supply, 25 C
ADGS5412_I_PULSED_MAX_A = 0.261  # Table 8 of ADGS5412 datasheet
THS3092_V_LEG_MAX_PK_V = 10.20   # Max unclipped single-ended swing on +/-12V
THS3092_V_DIFF_MAX_PK_V = 2.0 * THS3092_V_LEG_MAX_PK_V  # 20.4 V_pk (40.8 V_pp)

# Effective probe Q including the slight series loss of the ADGS5412 switch
COIL_Q_EFFECTIVE = 101.6
COIL_RC_EFFECTIVE_OHM = W0_RAD_S * COIL_L_H / COIL_Q_EFFECTIVE  # 0.4117 Ohm

# Case 5 Receiver Chain: GALI-74+ (50 Ohm) + 2-Stage AD8045 MFB Biquad (+12V)
R_LNA_IN_OHM = 50.0
CASE5_ACTIVE_GAIN_V_V = 765.4      # 57.68 dB at 20.17 MHz from LTspice Case 5
CASE5_NF_AT_F0_DB = 5.52           # LTspice .noise NF at passband center
CASE5_BPF_F_CENTER_HZ = 20.18e6
CASE5_BPF_BW_3DB_HZ = 7.67e6       # 16.60 MHz to 24.27 MHz (-3 dB)


def _solenoid_segments_z(
    radius: float, length: float, turns: int, *, points_per_turn: int = 48
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build 3D Biot-Savart wire segments for a solenoid along the z axis
    (adapted from `spin_dynamics.workflows.portable_halbach._solenoid_segments`).
    """
    segments: list[tuple[np.ndarray, np.ndarray]] = []
    positions = np.linspace(-0.5 * length, 0.5 * length, turns)
    for z_pos in positions:
        segments.extend(
            circular_loop(
                (0.0, 0.0, float(z_pos)),
                radius,
                axis="z",
                n_segments=points_per_turn,
            )
        )
    return segments


def build_enclosed_halbach_water_model(
    freq_offsets_hz: np.ndarray,
    *,
    tube_id_m: float = 4.20e-3,
    sample_length_m: float = 8.00e-3,
    remanence_mismatch_rms: float = 0.0,
    mismatch_seed: int = 19,
    t1_s: float = 2.0,
    t2_s: float = 2.0,
) -> dict[str, Any]:
    """Build the 3D enclosed Halbach + solenoid water-sample model adapting
    `spin_dynamics.workflows.portable_halbach` and `spin_dynamics.sample.water_sample`.
    """
    r_center_m = 0.5 * BORE_DIAMETER_M + 0.5 * BAR_WIDTH_M

    if remanence_mismatch_rms > 0.0:
        # Adapted directly from `portable_halbach._field_maps`
        mismatch = np.random.default_rng(mismatch_seed).normal(size=4)
        mismatch -= np.mean(mismatch)
        mismatch *= remanence_mismatch_rms / max(
            float(np.sqrt(np.mean(mismatch**2))), 1e-30
        )
        rods = []
        for k, frac_err in enumerate(mismatch):
            phi = k * (np.pi / 2.0)
            rem = N52_REMANENCE_T * (1.0 + float(frac_err))
            mag_angle = 2.0 * phi
            rods.append(
                FiniteMagnetRod(
                    center=(r_center_m * np.cos(phi), r_center_m * np.sin(phi), 0.0),
                    length=BAR_LENGTH_M,
                    br=(rem * np.cos(mag_angle), rem * np.sin(mag_angle), 0.0),
                    shape="square",
                    width=BAR_WIDTH_M,
                )
            )
    else:
        rods = halbach_dipole_magnets(
            center_radius=r_center_m,
            length=BAR_LENGTH_M,
            remanence=N52_REMANENCE_T,
            rod_shape="square",
            rod_width=BAR_WIDTH_M,
            field_angle=0.0,
        )

    # Create cylindrical water sample using `spin_dynamics.sample.water_sample`
    radius_m = 0.5 * tube_id_m
    geom = cylinder_geometry(radius=radius_m, length=sample_length_m)
    sample_obj = water_sample(geom, temperature=TEMP_K, t1=t1_s, t2=t2_s)

    # 3D cylindrical (r, phi, z) cubature inside the water cylinder
    nr = 40
    nphi = 24
    nz = 90
    dr = radius_m / nr
    dphi = 2.0 * np.pi / nphi
    dz = sample_length_m / nz
    rs = (np.arange(nr, dtype=np.float64) + 0.5) * dr
    phis = (np.arange(nphi, dtype=np.float64) + 0.5) * dphi
    zs = ((np.arange(nz, dtype=np.float64) + 0.5) / nz - 0.5) * sample_length_m
    rr, pp, zz = np.meshgrid(rs, phis, zs, indexing="ij")
    xx = rr * np.cos(pp)
    yy = rr * np.sin(pp)
    pts = np.column_stack([xx.ravel(), yy.ravel(), zz.ravel()])
    dv_voxels_m3 = (rr * dr * dphi * dz).ravel()

    # 3D B0 vector map from `finite_magnet_array_b0`
    b0_vec = finite_magnet_array_b0(pts, rods, n_cross=7, n_length=31)
    b0_mag = np.linalg.norm(b0_vec, axis=-1)
    b0_center_vec = finite_magnet_array_b0(
        np.array([[0.0, 0.0, 0.0]]), rods, n_cross=7, n_length=31
    )[0]
    b0_center = float(np.linalg.norm(b0_center_vec))
    df_voxels_hz = (GAMMA_PROTON / (2.0 * np.pi)) * (b0_mag - b0_center)

    # 3D B1 vector map from `biot_savart` + `circular_b1_component_magnitude`
    # (exact method used in `portable_halbach._field_maps`)
    coil_segments = _solenoid_segments_z(
        COIL_EQ_RADIUS_M, COIL_LENGTH_M, COIL_TURNS, points_per_turn=48
    )
    b1_vec = biot_savart(pts, coil_segments, current=1.0)
    b1_vec_center = biot_savart(
        np.array([[0.0, 0.0, 0.0]]), coil_segments, current=1.0
    )
    b1_plus_raw = circular_b1_component_magnitude(b0_vec, b1_vec)
    b1_plus_center_raw = float(
        circular_b1_component_magnitude(b0_center_vec[np.newaxis, :], b1_vec_center)[0]
    )
    # Normalize 3D relative profile w_1(r) = B1+(r) / B1+(0) and scale to 2929SQ-331 center B1+
    w1_voxels = b1_plus_raw / max(b1_plus_center_raw, 1e-30)
    b1_plus_voxels_t_per_a = w1_voxels * COIL_B1_PLUS_PER_A_T
    b1_lin_voxels_t_per_a = 2.0 * b1_plus_voxels_t_per_a

    # Local Curie magnetization M0(r) [A/m] for each voxel from `water_sample`
    m0_center = sample_obj.magnetization_density(b0_center)
    m0_voxels = m0_center * (b0_mag / b0_center)

    # Reciprocity weight of each voxel: V_emf,k = omega_0 * B1_lin(r_k) * M0(r_k) * dV_k
    voxel_emf_pk_v = (
        (2.0 * np.pi * F0_HZ)
        * (b0_mag / b0_center)
        * b1_lin_voxels_t_per_a
        * m0_voxels
        * dv_voxels_m3
    )
    v_emf_total_pk_v = float(np.sum(voxel_emf_pk_v))
    vol_eff_m3 = float(np.sum(w1_voxels * ((b0_mag / b0_center) ** 2) * dv_voxels_m3))
    dv_m3 = dv_voxels_m3

    # Map the 3D voxels onto the 1D `freq_offsets_hz` spectral grid with
    # kernel smoothing (width sigma_k = 22 kHz) for both p(df) and effective w_1(df)
    sigma_k = 22.0e3
    diffs = freq_offsets_hz[:, np.newaxis] - df_voxels_hz[np.newaxis, :]
    kernels = np.exp(-0.5 * (diffs / sigma_k) ** 2) / (np.sqrt(2.0 * np.pi) * sigma_k)

    reciprocity_weights = voxel_emf_pk_v / max(v_emf_total_pk_v, 1e-30)
    p_df = np.sum(kernels * reciprocity_weights[np.newaxis, :], axis=1)
    norm_p = float(trapezoid(p_df, freq_offsets_hz))
    if norm_p > 0:
        p_df = p_df / norm_p

    # Average transmit relative B1 profile w_1(df) at each frequency offset bin
    denom_k = np.maximum(np.sum(kernels, axis=1), 1e-30)
    w1_of_df = np.sum(kernels * w1_voxels[np.newaxis, :], axis=1) / denom_k

    # Construct `SampleCoupling` for `matched_probe_output_noise_density` using
    # the inhomogeneous linewidth T2* across the Halbach water sample
    fill_factor = float(
        (COIL_B1_PER_A_T**2) * vol_eff_m3 / (MU0 * COIL_L_H)
    )
    t2_star_s = float(np.interp(0.0, freq_offsets_hz, p_df) * np.pi)
    sample_for_spin_noise = water_sample(
        geom, temperature=TEMP_K, t1=t1_s, t2=max(t2_star_s, 1.0e-6)
    )
    sample_coupling = sample_coupling_from_sample(
        sample_for_spin_noise,
        field_tesla=b0_center,
        fill_factor=min(max(fill_factor, 1e-9), 1.0),
        inductance=COIL_L_H,
    )

    return {
        "geometry_name": (
            "enclosed_halbach_ideal"
            if remanence_mismatch_rms == 0.0
            else f"enclosed_halbach_mismatch_{remanence_mismatch_rms*100:.1f}pct"
        ),
        "sample": sample_obj,
        "sample_coupling": sample_coupling,
        "b0_center_t": b0_center,
        "f0_center_hz": float((GAMMA_PROTON / (2.0 * np.pi)) * b0_center),
        "tube_id_mm": tube_id_m * 1e3,
        "sample_length_mm": sample_length_m * 1e3,
        "sample_volume_uL": sample_obj.volume * 1e9,
        "effective_b1_weighted_volume_uL": vol_eff_m3 * 1e9,
        "number_of_spins": sample_obj.number_of_spins,
        "m0_A_per_m": m0_center,
        "spin_noise_resistance_Rn0_uOhm": sample_coupling.r_n0 * 1e6,
        "v_emf_total_in_phase_uV_pk": v_emf_total_pk_v * 1e6,
        "df_std_khz": float(np.std(df_voxels_hz) / 1e3),
        "df_iqr_khz": float(
            (np.percentile(df_voxels_hz, 90) - np.percentile(df_voxels_hz, 10)) / 1e3
        ),
        "p_df_peak_per_mhz": float(np.max(p_df) * 1e6),
        "p_df_at_0_per_mhz": float(np.interp(0.0, freq_offsets_hz, p_df) * 1e6),
        "p_df_hz_inv": p_df,
        "w1_of_df": w1_of_df,
        "df_voxels_hz": df_voxels_hz,
        "w1_voxels": w1_voxels,
        "voxel_volume_m3": dv_m3,
    }


def build_single_sided_mouse_water_model(
    freq_offsets_hz: np.ndarray,
    *,
    t1_s: float = 2.0,
    t2_s: float = 2.0,
) -> dict[str, Any]:
    """Build a Single-Sided (NMR-MOUSE) open-magnet water-sample model adapting
    `spin_dynamics.fields.magnetostatics.nmr_mouse_magnets`, `sample_magnet_field`,
    `examples/plot_nmr_mouse_fields.py`, `examples/plot_nmr_mouse_thermal.py`, and
    `MATLABSpinDynamics/.../set_params_matched_SS.m`.
    """
    # Use `nmr_mouse_magnets` with NdFeB N52 remanence (1.48 T) and 8 mm gap so that
    # the 20.170 MHz (473.73 mT) iso-B0 sweet slice sits at depth ~2.1 mm above the poles
    magnet_w = 14.0e-3
    magnet_h = 20.0e-3
    gap = 8.0e-3
    bars, yoke_y = nmr_mouse_magnets(
        magnet_width=magnet_w,
        magnet_height=magnet_h,
        gap=gap,
        remanence=N52_REMANENCE_T,
    )

    # Multi-turn planar/surface solenoid coil (radius 4.0 mm, 8 turns) sitting at y = magnet_h
    coil_radius_m = 4.0e-3
    surface_turns = 8
    surface_coil = []
    for _ in range(surface_turns):
        surface_coil.extend(
            circular_loop((0.0, magnet_h, 0.0), coil_radius_m, axis="y", n_segments=48)
        )

    # Sample field on (x, y) grid above the magnet surface (y from magnet_h + 0.5 mm to magnet_h + 4.5 mm)
    x_axis = np.linspace(-3.5e-3, 3.5e-3, 41)
    y_axis = np.linspace(magnet_h + 0.4e-3, magnet_h + 4.4e-3, 161)
    fm = sample_magnet_field(
        x_axis, y_axis, bars, yoke_y=yoke_y, coil_segments=surface_coil, coil_current=1.0
    )

    # Locate resonant depth y0 where on-axis B0(0, y0) matches F0_HZ = 20.170 MHz (473.73 mT)
    ix0 = x_axis.size // 2
    b0_on_axis = fm.b0_magnitude[ix0, :]
    iy0 = int(np.argmin(np.abs(b0_on_axis - B0_CENTER_T)))
    y0_m = float(y_axis[iy0])
    depth_above_pole_mm = (y0_m - magnet_h) * 1e3
    b0_slice_t = float(b0_on_axis[iy0])
    local_grad_t_per_m = float(fm.b0_gradient[ix0, iy0])
    local_grad_khz_per_mm = (GAMMA_PROTON / (2.0 * np.pi)) * local_grad_t_per_m / 1e6

    # Water slab of footprint 7.0 mm x 7.0 mm x 2.5 mm thickness around the resonant depth
    # (covering +/- 1.25 mm around y0, i.e. > +/- 1 MHz across the static gradient)
    slab_w_m = 7.0e-3
    slab_d_m = 2.5e-3
    sample_obj = water_sample(
        cuboid_geometry(slab_w_m, slab_d_m, slab_w_m),
        temperature=TEMP_K,
        t1=t1_s,
        t2=t2_s,
    )
    m0_slice = sample_obj.magnetization_density(B0_CENTER_T)

    # B1+ efficiency at the resonant depth slice (x=0, y=y0)
    b1_trans_slice_t_per_a = float(fm.b1_transverse[ix0, iy0])

    # Spectral density p(df) [Hz^-1] across the water slab:
    # Because the static gradient G_y ~ 18-22 T/m (~800 kHz/mm) is nearly constant across
    # the +/- 1 MHz passband, each 1 Hz frequency interval corresponds to a slice thickness
    # dy / d(df) = 1 / (gamma/(2*pi) * G_y) and volume dV / d(df) = A_eff / (gamma/(2*pi) * G_y).
    # We compute the exact 2D (x, y) histogram weighted by B0^2 * B1^2 as in
    # `examples/plot_nmr_mouse_depth_profile_solved.py`!
    sub_mask = np.abs(y_axis - y0_m) <= 0.5 * slab_d_m
    b0_sub = fm.b0_magnitude[:, sub_mask]
    b1_sub = fm.b1_transverse[:, sub_mask]
    df_sub_hz = (GAMMA_PROTON / (2.0 * np.pi)) * (b0_sub - b0_slice_t)

    # Effective lateral cross-section weighted by lateral B1(x) falloff
    w1_sub = b1_sub / max(b1_trans_slice_t_per_a, 1e-30)
    dv_cell_m3 = (x_axis[1] - x_axis[0]) * (y_axis[1] - y_axis[0]) * slab_w_m
    cell_emf_pk_v = (
        W0_RAD_S
        * (b0_sub / B0_CENTER_T)
        * b1_sub
        * (m0_slice * (b0_sub / B0_CENTER_T))
        * dv_cell_m3
    )
    v_emf_slab_total_pk_v = float(np.sum(cell_emf_pk_v))

    sigma_k = 12.0e3
    diffs = freq_offsets_hz[:, np.newaxis] - df_sub_hz.ravel()[np.newaxis, :]
    kernels = np.exp(-0.5 * (diffs / sigma_k) ** 2) / (np.sqrt(2.0 * np.pi) * sigma_k)
    weights = cell_emf_pk_v.ravel() / max(v_emf_slab_total_pk_v, 1e-30)
    p_df = np.sum(kernels * weights[np.newaxis, :], axis=1)
    norm_p = float(trapezoid(p_df, freq_offsets_hz))
    if norm_p > 0:
        p_df = p_df / norm_p

    denom_k = np.maximum(np.sum(kernels, axis=1), 1e-30)
    w1_of_df = np.sum(kernels * np.clip(w1_sub.ravel(), 0.2, 2.0)[np.newaxis, :], axis=1) / denom_k

    fill_factor_ss = float(
        (b1_trans_slice_t_per_a**2) * sample_obj.volume / (MU0 * COIL_L_H)
    )
    sample_coupling = sample_coupling_from_sample(
        sample_obj,
        field_tesla=B0_CENTER_T,
        fill_factor=min(max(fill_factor_ss, 1e-9), 1.0),
        inductance=COIL_L_H,
    )

    return {
        "geometry_name": "single_sided_nmr_mouse",
        "sample": sample_obj,
        "sample_coupling": sample_coupling,
        "b0_center_t": B0_CENTER_T,
        "f0_center_hz": F0_HZ,
        "sensitive_depth_above_magnet_mm": depth_above_pole_mm,
        "local_gradient_T_per_m": local_grad_t_per_m,
        "local_gradient_kHz_per_mm": local_grad_khz_per_mm,
        "surface_coil_radius_mm": coil_radius_m * 1e3,
        "surface_coil_turns": surface_turns,
        "b1_linear_at_slice_mT_per_A": b1_trans_slice_t_per_a * 1e3,
        "sample_volume_uL": sample_obj.volume * 1e9,
        "m0_A_per_m": m0_slice,
        "v_emf_total_in_phase_uV_pk": v_emf_slab_total_pk_v * 1e6,
        "p_df_peak_per_mhz": float(np.max(p_df) * 1e6),
        "p_df_at_0_per_mhz": float(np.interp(0.0, freq_offsets_hz, p_df) * 1e6),
        "p_df_hz_inv": p_df,
        "w1_of_df": w1_of_df,
        "df_voxels_hz": df_sub_hz.ravel(),
        "w1_voxels": w1_sub.ravel(),
        "voxel_volume_m3": dv_cell_m3,
    }


def case5_biquad_transfer_mag_sq(freqs_hz: np.ndarray) -> np.ndarray:
    """Normalized magnitude-squared response |H_BPF(f)|^2 of the 2-stage AD8045 MFB biquad."""
    q_stage = 1.85
    f0_bpf = CASE5_BPF_F_CENTER_HZ
    x = freqs_hz / f0_bpf
    h1_sq = 1.0 / (1.0 + (q_stage**2) * ((x - 1.0 / np.maximum(x, 1e-12)) ** 2))
    return h1_sq**2


def compute_tx_power_and_voltage_for_t90(
    t90_s: float,
    *,
    b1_lin_per_a_t: float = COIL_B1_PER_A_T,
    coil_rc_ohm: float = COIL_RC_OHM,
    coil_l_h: float = COIL_L_H,
) -> dict[str, float]:
    """Correlate T90 pulse length to coil current, peak RF power, and TX voltage swing."""
    b1_lin_t = np.pi / (GAMMA_PROTON * t90_s)
    i_coil_pk_a = b1_lin_t / b1_lin_per_a_t
    v_coil_pk_v = i_coil_pk_a * W0_RAD_S * coil_l_h

    # Power dissipated in the coil's intrinsic AC resistance R_c during the pulse
    p_coil_pk_w = 0.5 * (i_coil_pk_a**2) * coil_rc_ohm

    # Power delivered into the balanced 100-Ohm probe port through two ADGS5412 switches
    r_loop_total_ohm = R_DIFF_MATCH_OHM + 2.0 * ADGS5412_RON_OHM  # 118.4 Ohm
    i_tx_loop_pk_a = np.sqrt(2.0 * p_coil_pk_w / R_DIFF_MATCH_OHM)
    v_probe_diff_pk_v = i_tx_loop_pk_a * R_DIFF_MATCH_OHM
    v_tx_diff_pk_v = i_tx_loop_pk_a * r_loop_total_ohm
    v_tx_diff_pp_v = 2.0 * v_tx_diff_pk_v
    v_tx_leg_pk_v = 0.5 * v_tx_diff_pk_v
    p_tx_amp_pk_w = 0.5 * (i_tx_loop_pk_a**2) * r_loop_total_ohm
    p_switch_loss_pk_w = p_tx_amp_pk_w - p_coil_pk_w

    return {
        "t90_us": float(t90_s * 1e6),
        "t180_us": float(2.0 * t90_s * 1e6),
        "nutation_freq_khz": float(1.0 / (4.0 * t90_s) / 1e3),
        "B1_linear_mT": float(b1_lin_t * 1e3),
        "I_coil_pk_A": float(i_coil_pk_a),
        "V_coil_pk_V": float(v_coil_pk_v),
        "I_tx_loop_pk_mA": float(i_tx_loop_pk_a * 1e3),
        "V_probe_diff_pk_V": float(v_probe_diff_pk_v),
        "V_tx_leg_pk_V": float(v_tx_leg_pk_v),
        "V_tx_diff_pk_V": float(v_tx_diff_pk_v),
        "V_tx_diff_pp_V": float(v_tx_diff_pp_v),
        "P_coil_pk_W": float(p_coil_pk_w),
        "P_tx_amp_pk_W": float(p_tx_amp_pk_w),
        "P_tx_amp_pk_dBm": float(10.0 * np.log10(max(p_tx_amp_pk_w * 1e3, 1e-12))),
        "P_switch_loss_pk_W": float(p_switch_loss_pk_w),
        "within_THS3092_12V_voltage_limit": bool(
            v_tx_diff_pk_v <= THS3092_V_DIFF_MAX_PK_V
        ),
        "within_ADGS5412_pulsed_current_limit": bool(
            i_tx_loop_pk_a <= ADGS5412_I_PULSED_MAX_A
        ),
    }


def simulate_single_t90_cpmg(
    t90_s: float,
    freq_offsets_hz: np.ndarray,
    enclosed_ideal_info: dict[str, Any],
    enclosed_mismatch_info: dict[str, Any],
    single_sided_info: dict[str, Any],
    *,
    t_echo_spacing_s: float = 200.0e-6,
    t_acq_window_s: float = 120.0e-6,
    t_dwell_s: float = 0.1e-6,
    t1_s: float = 2.0,
    t2_s: float = 2.0,
    n_mc_trials: int = 250,
    seed: int = 42,
) -> dict[str, Any]:
    """Run MRSpinDynamics matched-probe CPMG simulation for one T90 value across
    Enclosed Halbach (ideal & mismatched) and Single-Sided (NMR-MOUSE) water geometries.
    """
    t180_s = 2.0 * t90_s
    w1_max = (np.pi / 2.0) / t90_s  # rad/s
    del_w = (2.0 * np.pi * freq_offsets_hz) / w1_max
    numpts = int(del_w.size)
    maxoffs = float(np.max(np.abs(del_w)))

    # 1. Design matched probe network via MRSpinDynamics `matching_network_design2`
    c1, c2 = matching_network_design2(
        COIL_L_H, COIL_Q_EFFECTIVE, F0_HZ, R_LNA_IN_OHM
    )
    r_coil_eff = 2.0 * np.pi * F0_HZ * COIL_L_H / COIL_Q_EFFECTIVE

    trd_s = 6.0e-6
    tcorr_s = -(2.0 / np.pi) * t90_s
    pre_delay_s = 0.5 * (t_echo_spacing_s - t180_s)
    post_delay_s = pre_delay_s

    w1_profile = np.ones_like(del_w)

    sp: dict[str, Any] = {
        "k": BOLTZMANN_K,
        "T": TEMP_K,
        "gamma": GAMMA_PROTON,
        "f0": F0_HZ,
        "fin": F0_HZ,
        "L": COIL_L_H,
        "Q": COIL_Q_EFFECTIVE,
        "R": r_coil_eff,
        "Rs": R_LNA_IN_OHM,
        "Rin": R_LNA_IN_OHM,
        "NF": CASE5_NF_AT_F0_DB,
        "C1": c1,
        "C2": c2,
        "numpts": numpts,
        "maxoffs": maxoffs,
        "del_w": del_w,
        "del_wg": np.zeros_like(del_w),
        "w_1": w1_profile,
        "w_1r": w1_profile,
        "T1": np.full_like(del_w, t1_s),
        "T2": np.full_like(del_w, t2_s),
        "m0": np.ones_like(del_w),
        "mth": np.ones_like(del_w),
    }

    pp_base: dict[str, Any] = {
        "N": 16,
        "T_90": t90_s,
        "T_180": t180_s,
        "psi": 0.0,
        "preDelay": pre_delay_s,
        "postDelay": post_delay_s,
        "texc": np.array([t90_s], dtype=np.float64),
        "pexc": np.array([np.pi / 2.0], dtype=np.float64),
        "aexc": np.array([1.0], dtype=np.float64),
        "tcorr": tcorr_s,
        "trd": trd_s,
        "tref": np.array([pre_delay_s, t180_s, post_delay_s], dtype=np.float64),
        "pref": np.array([0.0, 0.0, 0.0], dtype=np.float64),
        "aref": np.array([0.0, 1.0, 0.0], dtype=np.float64),
        "tacq": np.array([t_acq_window_s], dtype=np.float64),
        "tdw": t_dwell_s,
        "amp_zero": 1e-4,
    }

    # 2. Solve matched-probe transient coil currents (`find_coil_current`)
    phase_cycle = cpmg_two_step_phase_cycle()
    exc_phases = phase_cycle.pulse_phases("excitation")

    def solve_pulse(duration_s: float, phase_rad: float):
        pp_curr = {
            **pp_base,
            "tp": np.array([duration_s, trd_s], dtype=np.float64),
            "phi": np.array([phase_rad, 0.0], dtype=np.float64),
            "amp": np.array([1.0, 0.0], dtype=np.float64),
        }
        tv_p, icr, tf1_out, tf2_out = find_coil_current(sp, pp_curr)
        delt = (np.pi / 2.0) * (tv_p[1] - tv_p[0]) / t90_s
        tp_norm = delt * np.ones(tv_p.size, dtype=np.float64)
        phi_p = np.arctan2(np.imag(icr), np.real(icr))
        amp_p = np.abs(icr)
        amp_p[amp_p < 1e-4] = 0.0
        delay_norm = (np.pi / 2.0) * trd_s / t90_s
        return (
            np.concatenate([tp_norm, [-delay_norm]]),
            np.concatenate([phi_p, [0.0]]),
            np.concatenate([amp_p, [0.0]]),
            tf1_out,
            tf2_out,
            icr,
        )

    exc_y_tp, exc_y_phi, exc_y_amp, tf1, tf2, icr_90 = solve_pulse(
        t90_s, float(exc_phases[0])
    )
    exc_my_tp, exc_my_phi, exc_my_amp, _, _, _ = solve_pulse(
        t90_s, float(exc_phases[1])
    )
    ref_x_tp, ref_x_phi, ref_x_amp, _, _, icr_180 = solve_pulse(t180_s, 0.0)
    ref_y_tp, ref_y_phi, ref_y_amp, _, _, _ = solve_pulse(t180_s, np.pi / 2.0)

    # 3. Build rotation matrices and propagate initial CPMG echo via
    #    `calc_macq_matched_probe_relax4` (isolating the refocused initial echo at t = 0)
    rtot = [
        calc_rotation_matrix(del_w, sp["w_1"], exc_y_tp, exc_y_phi, exc_y_amp),
        calc_rotation_matrix(del_w, sp["w_1"], exc_my_tp, exc_my_phi, exc_my_amp),
        calc_rotation_matrix(del_w, sp["w_1"], ref_x_tp, ref_x_phi, ref_x_amp),
        calc_rotation_matrix(del_w, sp["w_1"], ref_y_tp, ref_y_phi, ref_y_amp),
    ]
    tfp_norm = (np.pi / 2.0) * (pre_delay_s + post_delay_s) / (2.0 * t90_s)
    tcorr_norm = (np.pi / 2.0) * tcorr_s / t90_s

    sp["tf1"] = tf1
    sp["tf2"] = tf2

    pp_common = {
        "T_90": t90_s,
        "tp": np.array(
            [np.pi / 2.0, tcorr_norm, tfp_norm, np.pi, tfp_norm], dtype=np.float64
        ),
        "amp": np.array([1.0, 0.0, 0.0, 1.0, 0.0], dtype=np.float64),
        "acq": np.array([0, 0, 0, 0, 1], dtype=np.int64),
        "grad": np.zeros(5, dtype=np.float64),
        "Rtot": rtot,
    }
    branch_mrx_x = []
    branch_mrx_y = []
    for branch_idx in range(2):
        pp_branch_x = {
            **pp_common,
            "pul": np.array([branch_idx + 1, 0, 0, 3, 0], dtype=np.int64),
        }
        _macq_bx, mrx_bx = calc_macq_matched_probe_relax4(sp, pp_branch_x, num_workers=1)
        branch_mrx_x.append(mrx_bx[0, :])

        pp_branch_y = {
            **pp_common,
            "pul": np.array([branch_idx + 1, 0, 0, 4, 0], dtype=np.int64),
        }
        _macq_by, mrx_by = calc_macq_matched_probe_relax4(sp, pp_branch_y, num_workers=1)
        branch_mrx_y.append(mrx_by[0, :])

    mrx_unit = 0.5 * (
        phase_cycle.combine(branch_mrx_x) - phase_cycle.combine(branch_mrx_y)
    )  # Dimensionless single-scan refocused initial-echo spectrum

    # Compute active water sample volume & effective slice thickness (as in `portable_halbach.py`)
    df_vox = enclosed_ideal_info["df_voxels_hz"]
    w1_vox = enclosed_ideal_info["w1_voxels"]
    tx_prof_vox = np.abs(np.sinc(df_vox * t90_s)) * w1_vox * float(np.max(np.abs(icr_90)))
    active_vox_mask = tx_prof_vox >= 0.5
    dv_arr = np.asarray(enclosed_ideal_info["voxel_volume_m3"], dtype=np.float64)
    if dv_arr.ndim == 0:
        active_water_volume_uL = float(np.count_nonzero(active_vox_mask) * dv_arr * 1e9)
    else:
        active_water_volume_uL = float(np.sum(dv_arr[active_vox_mask]) * 1e9)

    # Physical open-circuit EMF spectral density [V_rms / Hz] -> Case 5 ADC input [V_rms / Hz]
    freqs_abs_hz = F0_HZ + freq_offsets_hz
    bpf_mag_sq = case5_biquad_transfer_mag_sq(freqs_abs_hz)
    bpf_mag = np.sqrt(bpf_mag_sq)

    def build_adc_spectrum(geom_info: dict[str, Any]) -> np.ndarray:
        v_emf_rms = geom_info["v_emf_total_in_phase_uV_pk"] * 1e-6 / np.sqrt(2.0)
        return (
            v_emf_rms
            * geom_info["p_df_hz_inv"]
            * mrx_unit
            * CASE5_ACTIVE_GAIN_V_V
            * bpf_mag
        )

    s_adc_v_per_hz = build_adc_spectrum(enclosed_ideal_info)
    s_adc_mismatch_v_per_hz = build_adc_spectrum(enclosed_mismatch_info)
    s_adc_single_sided_v_per_hz = build_adc_spectrum(single_sided_info)

    # 4. Non-white (colored) output noise power spectral density S_vn(f) [V^2 / Hz]
    #    using `matched_probe_output_noise_density` WITH `sample=SampleCoupling(...)`
    pnoise_lna_in, _ = matched_probe_output_noise_density(
        sp,
        pp_base,
        tf1=tf1,
        sample=enclosed_ideal_info["sample_coupling"],
    )
    pnoise_adc = pnoise_lna_in * (CASE5_ACTIVE_GAIN_V_V**2) * bpf_mag_sq

    fn_lin = 10.0 ** (CASE5_NF_AT_F0_DB / 10.0)
    pnoise_coil_adc = (
        4.0 * BOLTZMANN_K * TEMP_K * r_coil_eff * (np.abs(tf1) ** 2)
        * (CASE5_ACTIVE_GAIN_V_V**2)
        * bpf_mag_sq
    )
    pnoise_rx_excess_adc = (
        BOLTZMANN_K * TEMP_K * R_LNA_IN_OHM * (fn_lin - 1.0)
        * (CASE5_ACTIVE_GAIN_V_V**2)
        * bpf_mag_sq
    )

    # 5. Reconstruct physical time-domain initial spin echo v_echo(t) over [-T_acq/2, +T_acq/2]
    n_acq = int(round(t_acq_window_s / t_dwell_s)) + 1
    t_echo_s = np.linspace(-0.5 * t_acq_window_s, 0.5 * t_acq_window_s, n_acq)
    df_step_hz = float(freq_offsets_hz[1] - freq_offsets_hz[0])
    fourier_mat = np.exp(
        1j * 2.0 * np.pi * t_echo_s[:, np.newaxis] * freq_offsets_hz[np.newaxis, :]
    )
    v_echo_t = (fourier_mat @ s_adc_v_per_hz) * df_step_hz

    # 6. Matched Filtering & SNR Evaluation
    noisy_spectra_list = []
    for trial_idx in range(n_mc_trials):
        spec_n, _ = add_received_noise(
            s_adc_v_per_hz,
            NoiseSpec(model="probe", seed=seed + trial_idx * 17),
            pnoise=pnoise_adc,
            frequencies=freqs_abs_hz,
            sample_axis=freqs_abs_hz,
        )
        noisy_spectra_list.append(spec_n)
    noisy_spectra = np.stack(noisy_spectra_list, axis=0)

    mf2_res = estimate_matched_filter_snr(
        s_adc_v_per_hz,
        noisy_spectra,
        pnoise=pnoise_adc,
        frequencies=freqs_abs_hz,
        offsets=freqs_abs_hz,
    )
    mf1_res = estimate_matched_filter_snr(
        s_adc_v_per_hz,
        noisy_spectra,
        pnoise=pnoise_adc,
        frequencies=freqs_abs_hz,
        offsets=freqs_abs_hz,
        matched_filter=np.conj(s_adc_v_per_hz),
    )

    # Helper to evaluate time-domain matched-filtered initial echo RMS / colored baseline noise RMS
    def contiguous_main_lobe_slice(waveform: np.ndarray, frac: float = 0.50) -> slice:
        pk_i = int(np.argmax(np.abs(waveform)))
        pk_v = float(np.abs(waveform[pk_i]))
        l_i = pk_i
        while l_i > 0 and float(np.abs(waveform[l_i])) >= frac * pk_v:
            l_i -= 1
        r_i = pk_i
        while r_i < waveform.size - 1 and float(np.abs(waveform[r_i])) >= frac * pk_v:
            r_i += 1
        return slice(l_i, r_i + 1)

    def eval_lobe_snr(spec_adc: np.ndarray, whitened: bool = False) -> tuple[float, float, float, slice, np.ndarray, np.ndarray]:
        if whitened:
            w_raw = np.conj(spec_adc) / pnoise_adc
            h_mf = w_raw / max(float(np.max(np.abs(w_raw))), 1e-30)
        else:
            h_mf = np.conj(spec_adc) / max(float(np.max(np.abs(spec_adc))), 1e-30)
        v_mf_t = (fourier_mat @ (spec_adc * h_mf)) * df_step_hz
        sl = contiguous_main_lobe_slice(v_mf_t, frac=0.50)
        echo_lobe_rms = float(np.sqrt(np.mean(np.abs(v_mf_t[sl]) ** 2)))
        base_noise_rms = float(
            np.sqrt(trapezoid(pnoise_adc * (np.abs(h_mf) ** 2), freqs_abs_hz))
        )
        return echo_lobe_rms / base_noise_rms, echo_lobe_rms, base_noise_rms, sl, v_mf_t, h_mf

    (
        snr_initial_echo_lobe_rms_std,
        echo_rms_initial_lobe_v,
        baseline_noise_rms_mf_std_v,
        lobe_sl,
        v_echo_mf_std_t,
        h_mf_std,
    ) = eval_lobe_snr(s_adc_v_per_hz, whitened=False)

    (
        snr_initial_echo_lobe_rms_whitened,
        _,
        _,
        _,
        _,
        _,
    ) = eval_lobe_snr(s_adc_v_per_hz, whitened=True)

    # Evaluate Enclosed Halbach with 1.5% N52 remanence mismatch (from `portable_halbach.py`)
    (
        snr_enclosed_mismatch_lobe_rms,
        echo_rms_mismatch_v,
        noise_rms_mismatch_v,
        _,
        _,
        _,
    ) = eval_lobe_snr(s_adc_mismatch_v_per_hz, whitened=False)
    mf2_mismatch_res = estimate_matched_filter_snr(
        s_adc_mismatch_v_per_hz,
        noisy_spectra,
        pnoise=pnoise_adc,
        frequencies=freqs_abs_hz,
        offsets=freqs_abs_hz,
    )

    # Evaluate Single-Sided (NMR-MOUSE) water slab geometry (from `single_sided.py` & `plot_nmr_mouse_fields.py`)
    (
        snr_single_sided_lobe_rms,
        echo_rms_single_sided_v,
        noise_rms_single_sided_v,
        _,
        v_echo_mf_ss_t,
        _,
    ) = eval_lobe_snr(s_adc_single_sided_v_per_hz, whitened=False)
    mf2_ss_res = estimate_matched_filter_snr(
        s_adc_single_sided_v_per_hz,
        noisy_spectra,
        pnoise=pnoise_adc,
        frequencies=freqs_abs_hz,
        offsets=freqs_abs_hz,
    )

    echo_rms_full_window_v = float(np.sqrt(np.mean(np.abs(v_echo_mf_std_t) ** 2)))
    echo_peak_mf_std_v = float(np.max(np.abs(v_echo_mf_std_t)))
    active_lobe_width_us = float(
        (t_echo_s[lobe_sl.stop - 1] - t_echo_s[lobe_sl.start]) * 1e6
    )

    baseline_noise_rms_white_floor_only_v = float(
        np.sqrt(trapezoid(pnoise_rx_excess_adc * (np.abs(h_mf_std) ** 2), freqs_abs_hz))
    )

    # Monte Carlo time-domain verification of baseline noise RMS from `noisy_spectra`
    noisy_mf_std_t = (
        (noisy_spectra - s_adc_v_per_hz[np.newaxis, :]) * h_mf_std[np.newaxis, :]
    ) @ fourier_mat.T * df_step_hz
    mc_baseline_noise_rms_v = float(np.sqrt(np.mean(np.abs(noisy_mf_std_t) ** 2)))

    snr_full_window_rms_std = echo_rms_full_window_v / baseline_noise_rms_mf_std_v
    snr_mf_peak_colored = float(mf2_res.predicted_snr)
    snr_mf_peak_std = float(mf1_res.predicted_snr)
    snr_mf_peak_mc_measured = float(mf2_res.measured_snr)

    enbw_mf_khz = float(trapezoid(np.abs(h_mf_std) ** 2, freqs_abs_hz) / 1e3)

    tx_metrics = compute_tx_power_and_voltage_for_t90(t90_s)
    tx_metrics_single_sided = compute_tx_power_and_voltage_for_t90(
        t90_s,
        b1_lin_per_a_t=single_sided_info["b1_linear_at_slice_mT_per_A"] * 1e-3,
    )

    return {
        **tx_metrics,
        "peak_delivered_normalized_coil_current": float(np.max(np.abs(icr_90))),
        "active_water_volume_uL": active_water_volume_uL,
        "active_echo_lobe_width_us": active_lobe_width_us,
        "matched_filter_ENBW_kHz": enbw_mf_khz,
        "V_echo_raw_peak_ADC_mV": float(np.max(np.abs(v_echo_t)) * 1e3),
        "V_echo_raw_lobe_rms_ADC_mV": float(
            np.sqrt(np.mean(np.abs(v_echo_t[lobe_sl]) ** 2)) * 1e3
        ),
        "V_echo_mf_peak_ADC_mV": float(echo_peak_mf_std_v * 1e3),
        "V_echo_mf_lobe_rms_ADC_mV": float(echo_rms_initial_lobe_v * 1e3),
        "V_echo_mf_full_win_rms_ADC_mV": float(echo_rms_full_window_v * 1e3),
        "V_baseline_noise_mf_rms_ADC_mV": float(baseline_noise_rms_mf_std_v * 1e3),
        "V_baseline_noise_mc_rms_ADC_mV": float(mc_baseline_noise_rms_v * 1e3),
        "V_baseline_noise_white_floor_only_mV": float(
            baseline_noise_rms_white_floor_only_v * 1e3
        ),
        "colored_to_white_floor_noise_ratio": float(
            baseline_noise_rms_mf_std_v / baseline_noise_rms_white_floor_only_v
        ),
        "SNR_initial_echo_rms_over_baseline_std": float(snr_initial_echo_lobe_rms_std),
        "SNR_initial_echo_rms_over_baseline_whitened": float(
            snr_initial_echo_lobe_rms_whitened
        ),
        "SNR_full_window_rms_over_baseline": float(snr_full_window_rms_std),
        "SNR_mf_peak_over_baseline_whitened": snr_mf_peak_colored,
        "SNR_mf_peak_over_baseline_std": snr_mf_peak_std,
        "SNR_mf_peak_mc_measured": snr_mf_peak_mc_measured,
        # Enclosed Halbach with 1.5% N52 block remanence mismatch (`portable_halbach.py`)
        "V_echo_mf_lobe_rms_mismatch_mV": float(echo_rms_mismatch_v * 1e3),
        "SNR_enclosed_mismatch_initial_echo_rms": float(snr_enclosed_mismatch_lobe_rms),
        "SNR_enclosed_mismatch_mf_peak": float(mf2_mismatch_res.predicted_snr),
        # Single-Sided (NMR-MOUSE) water slab geometry (`single_sided.py`)
        "V_echo_mf_lobe_rms_single_sided_mV": float(echo_rms_single_sided_v * 1e3),
        "V_baseline_noise_single_sided_mV": float(noise_rms_single_sided_v * 1e3),
        "SNR_single_sided_initial_echo_rms": float(snr_single_sided_lobe_rms),
        "SNR_single_sided_mf_peak": float(mf2_ss_res.predicted_snr),
        "P_tx_amp_pk_single_sided_W": tx_metrics_single_sided["P_tx_amp_pk_W"],
        "V_tx_diff_pp_single_sided_V": tx_metrics_single_sided["V_tx_diff_pp_V"],
        "SNR_64_echo_train_rms": float(snr_initial_echo_lobe_rms_std * np.sqrt(64.0)),
        "_waveforms": {
            "t_echo_us": (t_echo_s[::2] * 1e6).tolist(),
            "v_echo_raw_mV": (np.real(v_echo_t[::2]) * 1e3).tolist(),
            "v_echo_mf_mV": (np.real(v_echo_mf_std_t[::2]) * 1e3).tolist(),
            "v_echo_mf_ss_mV": (np.real(v_echo_mf_ss_t[::2]) * 1e3).tolist(),
            "v_echo_noisy_mf_mV": (
                np.real(v_echo_mf_std_t[::2] + noisy_mf_std_t[0, ::2]) * 1e3
            ).tolist(),
            "s_adc_uV_per_kHz": (np.abs(s_adc_v_per_hz) * 1e9).tolist(),
            "h_mf_std": np.abs(h_mf_std).tolist(),
            "pnoise_adc_nV_rtHz": (np.sqrt(pnoise_adc) * 1e9).tolist(),
            "pnoise_coil_adc_nV_rtHz": (np.sqrt(pnoise_coil_adc) * 1e9).tolist(),
            "pnoise_rx_excess_adc_nV_rtHz": (
                np.sqrt(pnoise_rx_excess_adc) * 1e9
            ).tolist(),
        },
    }


def make_summary_plot(
    sweep_rows: list[dict[str, Any]],
    freq_offsets_hz: np.ndarray,
    out_path: Path,
) -> None:
    """Create a 4-panel engineering figure correlating T90, RF Power/Voltage, Colored Noise,
    and Water-Sample CPMG SNR for Enclosed Halbach and Single-Sided (NMR-MOUSE) geometries.
    """
    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.2), dpi=160)

    t90_us = np.array([r["t90_us"] for r in sweep_rows])
    snr_lobe_rms = np.array(
        [r["SNR_initial_echo_rms_over_baseline_std"] for r in sweep_rows]
    )
    snr_lobe_whitened = np.array(
        [r["SNR_initial_echo_rms_over_baseline_whitened"] for r in sweep_rows]
    )
    snr_lobe_mismatch = np.array(
        [r["SNR_enclosed_mismatch_initial_echo_rms"] for r in sweep_rows]
    )
    snr_lobe_ss = np.array(
        [r["SNR_single_sided_initial_echo_rms"] for r in sweep_rows]
    )
    snr_peak_mf2 = np.array(
        [r["SNR_mf_peak_over_baseline_whitened"] for r in sweep_rows]
    )
    snr_peak_mc = np.array([r["SNR_mf_peak_mc_measured"] for r in sweep_rows])

    p_tx_w = np.array([r["P_tx_amp_pk_W"] for r in sweep_rows])
    p_coil_w = np.array([r["P_coil_pk_W"] for r in sweep_rows])
    v_diff_pp = np.array([r["V_tx_diff_pp_V"] for r in sweep_rows])

    r_loop = R_DIFF_MATCH_OHM + 2.0 * ADGS5412_RON_OHM
    i_loop_max = THS3092_V_DIFF_MAX_PK_V / r_loop
    p_coil_max = 0.5 * (i_loop_max**2) * R_DIFF_MATCH_OHM
    i_coil_max = np.sqrt(2.0 * p_coil_max / COIL_RC_OHM)
    t90_min_100ohm_us = (
        np.pi / (GAMMA_PROTON * COIL_B1_PER_A_T * i_coil_max) * 1e6
    )

    # Panel 1: Single-Scan CPMG SNR vs. T90 (Enclosed Halbach vs. Single-Sided Water Sample)
    ax1 = axes[0, 0]
    ax1.plot(
        t90_us,
        snr_lobe_rms,
        "o-",
        color="#1b9e77",
        lw=2.5,
        ms=5,
        label="Enclosed Halbach (Ideal N52): Initial Echo RMS / Colored Baseline",
    )
    ax1.plot(
        t90_us,
        snr_lobe_whitened,
        "--",
        color="#006d2c",
        lw=1.8,
        label="Enclosed Halbach: Pre-Whitened (mf_type=2) Echo RMS / Baseline",
    )
    ax1.plot(
        t90_us,
        snr_lobe_mismatch,
        "s-.",
        color="#7570b3",
        lw=2.0,
        ms=4.5,
        label="Enclosed Halbach (1.5% N52 Mismatch, portable_halbach.py): Echo RMS / Baseline",
    )
    ax1.plot(
        t90_us,
        snr_peak_mf2,
        "^:",
        color="#386cb0",
        lw=2.0,
        ms=5,
        label="Enclosed Halbach: MF Peak / Baseline (MRSpinDynamics mf_type=2)",
    )
    ax1.plot(
        t90_us,
        snr_peak_mc,
        "x",
        color="#d95f02",
        ms=6,
        mew=1.6,
        label="Monte Carlo Realized MF Peak SNR (250 Colored-Noise Trials)",
    )
    ax1.plot(
        t90_us,
        snr_lobe_ss * 5.0,
        "d-",
        color="#e7298a",
        lw=2.0,
        ms=4.5,
        label="Single-Sided NMR-MOUSE Water Slab (×5 scale, G = 21.8 T/m): Echo RMS / Baseline",
    )
    ax1.axvline(
        t90_min_100ohm_us,
        color="#d95f02",
        ls="--",
        lw=1.8,
        label=f"Min Unclipped T90 on ±12V BTL ({t90_min_100ohm_us:.2f} µs @ 40.8 V_pp, 1.76 W)",
    )
    ax1.axvspan(0.0, t90_min_100ohm_us, color="#d95f02", alpha=0.08)
    ax1.set_title(
        "1. Water-Sample Single-Scan CPMG SNR vs. T90 (Enclosed vs. Single-Sided)",
        fontweight="bold",
    )
    ax1.set_xlabel("90° Pulse Length T90 (µs)   [T180 = 2 × T90]")
    ax1.set_ylabel("Single-Scan CPMG Echo SNR (V_rms / V_rms)")
    ax1.set_xlim(1.0, 25.5)
    ax1.set_ylim(0, max(float(np.max(snr_peak_mf2)) * 1.15, 10.0))
    ax1.grid(True, alpha=0.3)
    ax1.legend(fontsize=7.0, loc="upper right")

    # Panel 2: Peak RF Power (W) and TX Differential Voltage Swing (V_pp) vs. T90
    ax2 = axes[0, 1]
    ax2.semilogy(
        t90_us,
        p_tx_w,
        "o-",
        color="#386cb0",
        lw=2.3,
        ms=5,
        label="Total TX Amplifier Peak Output Power P_tx,pk (W)",
    )
    ax2.semilogy(
        t90_us,
        p_coil_w,
        "s--",
        color="#1b9e77",
        lw=2.0,
        ms=4,
        label="Net Power Delivered to 2929SQ-331 Coil P_coil,pk (W)",
    )
    ax2.axhline(
        1.76,
        color="#386cb0",
        ls=":",
        lw=1.5,
        label="Max Unclipped BTL Power into 118.4 Ω Loop (1.76 W @ ±10.2 V/leg)",
    )
    ax2_v = ax2.twinx()
    ax2_v.plot(
        t90_us,
        v_diff_pp,
        "^-.",
        color="#d95f02",
        lw=2.2,
        ms=5,
        label="TX Differential Voltage Swing V_tx,diff,pp (V_pp)",
    )
    ax2_v.axhline(
        40.8,
        color="#d95f02",
        ls="--",
        lw=1.6,
        label="THS3092 ±12V BTL Clipping Limit (40.8 V_pp = ±10.2 V_pk/leg)",
    )
    ax2.axvline(t90_min_100ohm_us, color="#666666", ls="--", lw=1.4)
    ax2.set_title(
        "2. Peak RF Power & TX Differential Voltage Swing vs. T90",
        fontweight="bold",
    )
    ax2.set_xlabel("90° Pulse Length T90 (µs)")
    ax2.set_ylabel(
        "Peak RF Power (W) [Log Scale]", color="#386cb0", fontweight="bold"
    )
    ax2_v.set_ylabel(
        "TX Differential Swing V_tx,diff (V_pp)",
        color="#d95f02",
        fontweight="bold",
    )
    ax2.set_xlim(1.0, 25.5)
    ax2.set_ylim(2e-2, 2.5e1)
    ax2_v.set_ylim(0, 98)
    ax2.grid(True, which="both", alpha=0.3)
    lines_2a, labels_2a = ax2.get_legend_handles_labels()
    lines_2b, labels_2b = ax2_v.get_legend_handles_labels()
    ax2.legend(lines_2a + lines_2b, labels_2a + labels_2b, fontsize=7.4, loc="upper right")

    # Panel 3: Colored (Non-White) Noise PSD at ADC Input & Matched Filter Passbands
    ax3 = axes[1, 0]
    df_khz = freq_offsets_hz / 1e3
    ref_row = sweep_rows[0]["_waveforms"]
    ax3.plot(
        df_khz,
        ref_row["pnoise_adc_nV_rtHz"],
        color="k",
        lw=2.4,
        label="Total Colored Noise PSD √S_vn(f) at ADC (Coil + Spin Noise + RX Excess)",
    )
    ax3.plot(
        df_khz,
        ref_row["pnoise_coil_adc_nV_rtHz"],
        color="#1b9e77",
        ls="--",
        lw=1.9,
        label="Lorentzian Probe Tank Thermal Noise 4kTR_c|tf1(f)|² (BW = 353 kHz)",
    )
    ax3.plot(
        df_khz,
        ref_row["pnoise_rx_excess_adc_nV_rtHz"],
        color="#d95f02",
        ls=":",
        lw=1.9,
        label="Receiver Excess Noise Floor √[kTR_in(F-1)] × G_BPF(f)",
    )

    ax3_s = ax3.twinx()
    colors_t90 = {3.5: "#e7298a", 5.5: "#386cb0", 12.0: "#7570b3"}
    for target_t90, col in colors_t90.items():
        idx = int(np.argmin(np.abs(t90_us - target_t90)))
        row_w = sweep_rows[idx]["_waveforms"]
        actual_t = sweep_rows[idx]["t90_us"]
        ax3_s.plot(
            df_khz,
            row_w["h_mf_std"],
            color=col,
            lw=1.7,
            alpha=0.85,
            label=f"Matched Filter |H_MF(f)| for T90 = {actual_t:.1f} µs (ENBW = {sweep_rows[idx]['matched_filter_ENBW_kHz']:.0f} kHz)",
        )
    ax3.set_title(
        "3. Non-White (Colored) Noise Spectral Density & Matched Filter Passbands",
        fontweight="bold",
    )
    ax3.set_xlabel("Frequency Offset from f0 = 20.170 MHz (kHz)")
    ax3.set_ylabel(
        "Output Noise Density at ADC (nV/√Hz)", color="k", fontweight="bold"
    )
    ax3_s.set_ylabel(
        "Normalized Matched Filter |H_MF(f)|", color="#386cb0", fontweight="bold"
    )
    ax3.set_xlim(-500, 500)
    ax3.set_ylim(0, 820)
    ax3_s.set_ylim(0, 1.18)
    ax3.grid(True, alpha=0.3)
    l1, lb1 = ax3.get_legend_handles_labels()
    l2, lb2 = ax3_s.get_legend_handles_labels()
    ax3.legend(l1 + l2, lb1 + lb2, fontsize=7.1, loc="upper right")

    # Panel 4: Time-Domain Matched-Filtered Initial Spin Echo & Colored Baseline Noise
    ax4 = axes[1, 1]
    idx_nom = int(np.argmin(np.abs(t90_us - 5.5)))
    idx_long = int(np.argmin(np.abs(t90_us - 12.0)))
    w_nom = sweep_rows[idx_nom]["_waveforms"]
    w_long = sweep_rows[idx_long]["_waveforms"]
    t_vec = np.array(w_nom["t_echo_us"])

    ax4.plot(
        t_vec,
        w_nom["v_echo_noisy_mf_mV"],
        color="#a6bddb",
        lw=1.1,
        label=f"Single-Scan Noisy MF Output (T90 = {sweep_rows[idx_nom]['t90_us']:.1f} µs, Colored Noise)",
    )
    ax4.plot(
        t_vec,
        w_nom["v_echo_mf_mV"],
        color="#386cb0",
        lw=2.4,
        label=(
            f"Enclosed Halbach Clean MF Echo (T90 = {sweep_rows[idx_nom]['t90_us']:.1f} µs, "
            f"{sweep_rows[idx_nom]['P_tx_amp_pk_W']:.2f} W, {sweep_rows[idx_nom]['V_tx_diff_pp_V']:.1f} V_pp): "
            f"Echo RMS = {sweep_rows[idx_nom]['V_echo_mf_lobe_rms_ADC_mV']:.2f} mV, "
            f"Noise = {sweep_rows[idx_nom]['V_baseline_noise_mf_rms_ADC_mV']:.3f} mV "
            f"→ SNR = {sweep_rows[idx_nom]['SNR_initial_echo_rms_over_baseline_std']:.1f}"
        ),
    )
    ax4.plot(
        t_vec,
        w_long["v_echo_mf_mV"],
        color="#7570b3",
        ls="--",
        lw=2.1,
        label=(
            f"Enclosed Halbach Clean MF Echo (T90 = {sweep_rows[idx_long]['t90_us']:.1f} µs, "
            f"{sweep_rows[idx_long]['P_tx_amp_pk_W']:.2f} W, {sweep_rows[idx_long]['V_tx_diff_pp_V']:.1f} V_pp): "
            f"Echo RMS = {sweep_rows[idx_long]['V_echo_mf_lobe_rms_ADC_mV']:.2f} mV, "
            f"Noise = {sweep_rows[idx_long]['V_baseline_noise_mf_rms_ADC_mV']:.3f} mV "
            f"→ SNR = {sweep_rows[idx_long]['SNR_initial_echo_rms_over_baseline_std']:.1f}"
        ),
    )
    ax4.plot(
        t_vec,
        np.array(w_nom["v_echo_mf_ss_mV"]) * 5.0,
        color="#e7298a",
        ls="-.",
        lw=1.9,
        label=(
            f"Single-Sided NMR-MOUSE Clean MF Echo (×5 scale, T90 = {sweep_rows[idx_nom]['t90_us']:.1f} µs): "
            f"Echo RMS = {sweep_rows[idx_nom]['V_echo_mf_lobe_rms_single_sided_mV']:.2f} mV "
            f"→ SNR = {sweep_rows[idx_nom]['SNR_single_sided_initial_echo_rms']:.2f}"
        ),
    )
    ax4.set_title(
        "4. Time-Domain Initial Echo After Matched Filtering (at AD3 ADC Input)",
        fontweight="bold",
    )
    ax4.set_xlabel("Time Relative to Initial Spin-Echo Center t - tE (µs)")
    ax4.set_ylabel("Matched-Filtered Echo Voltage at ADC (mV)")
    ax4.set_xlim(-60, 60)
    ax4.grid(True, alpha=0.3)
    ax4.legend(fontsize=7.0, loc="upper right")

    fig.suptitle(
        f"MRSpinDynamics Water-Sample Matched-Probe CPMG SNR vs. T90 (f0 = {F0_HZ/1e6:.3f} MHz, "
        f"2929SQ-331 Coil, GALI-74+ + 2× AD8045 Biquad, NF = {CASE5_NF_AT_F0_DB:.2f} dB)",
        fontsize=11.5,
        fontweight="bold",
        y=0.992,
    )
    fig.tight_layout(rect=[0, 0, 1, 0.972])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main() -> None:
    results_dir = Path(
        str(__import__("pathlib").Path(__file__).resolve().parents[0] / "results")
    )
    results_dir.mkdir(parents=True, exist_ok=True)

    # Frequency offset grid spanning +/- 1.0 MHz around f0 = 20.170 MHz (1 kHz step)
    freq_offsets_hz = np.linspace(-1.0e6, 1.0e6, 2001)

    # Build the three MRSpinDynamics water-sample models:
    # 1. Enclosed 4-Rod Halbach Bore (Ideal matched N52 blocks)
    enclosed_ideal_info = build_enclosed_halbach_water_model(
        freq_offsets_hz, remanence_mismatch_rms=0.0
    )
    # 2. Enclosed 4-Rod Halbach Bore (1.5% RMS block remanence mismatch, as in `portable_halbach.py`)
    enclosed_mismatch_info = build_enclosed_halbach_water_model(
        freq_offsets_hz, remanence_mismatch_rms=0.015, mismatch_seed=19
    )
    # 3. Single-Sided NMR-MOUSE Open Geometry (antiparallel N52 bars on iron yoke + surface coil)
    single_sided_info = build_single_sided_mouse_water_model(freq_offsets_hz)

    t90_list_us = [
        1.5,
        2.0,
        2.5,
        3.0,
        3.5,
        4.0,
        4.5,
        4.94,
        5.5,
        6.0,
        7.0,
        8.0,
        10.0,
        12.0,
        15.0,
        18.0,
        20.0,
        25.0,
    ]

    sweep_rows: list[dict[str, Any]] = []
    print(
        "T90(us) | P_tx(W) | V_diff(Vpp) | Vol_act(uL) | Enc_Ideal_SNR | Enc_Mismatch_SNR | SingleSided_SNR | Enc_MF_Peak"
    )
    print("-" * 114)
    for idx, t90_us in enumerate(t90_list_us):
        row = simulate_single_t90_cpmg(
            t90_us * 1e-6,
            freq_offsets_hz,
            enclosed_ideal_info,
            enclosed_mismatch_info,
            single_sided_info,
            seed=100 + idx * 31,
        )
        sweep_rows.append(row)
        print(
            f"{row['t90_us']:7.2f} | "
            f"{row['P_tx_amp_pk_W']:7.3f} | "
            f"{row['V_tx_diff_pp_V']:11.2f} | "
            f"{row['active_water_volume_uL']:11.1f} | "
            f"{row['SNR_initial_echo_rms_over_baseline_std']:13.2f} | "
            f"{row['SNR_enclosed_mismatch_initial_echo_rms']:16.2f} | "
            f"{row['SNR_single_sided_initial_echo_rms']:15.2f} | "
            f"{row['SNR_mf_peak_over_baseline_whitened']:11.2f}"
        )

    plot_path = results_dir / "cpmg_snr_vs_t90_analysis.png"
    make_summary_plot(sweep_rows, freq_offsets_hz, plot_path)

    def clean_meta(info: dict[str, Any]) -> dict[str, Any]:
        return {
            k: v
            for k, v in info.items()
            if k
            not in {
                "sample",
                "sample_coupling",
                "p_df_hz_inv",
                "w1_of_df",
                "df_voxels_hz",
                "w1_voxels",
                "voxel_volume_m3",
            }
        }

    json_rows = [
        {k: v for k, v in r.items() if k != "_waveforms"} for r in sweep_rows
    ]
    summary_payload = {
        "enclosed_halbach_ideal_water_sample": clean_meta(enclosed_ideal_info),
        "enclosed_halbach_mismatch_water_sample": clean_meta(enclosed_mismatch_info),
        "single_sided_nmr_mouse_water_sample": clean_meta(single_sided_info),
        "receiver_case5": {
            "active_gain_v_per_v": CASE5_ACTIVE_GAIN_V_V,
            "active_gain_db": float(20.0 * np.log10(CASE5_ACTIVE_GAIN_V_V)),
            "nf_at_f0_db": CASE5_NF_AT_F0_DB,
            "lna_input_impedance_ohm": R_LNA_IN_OHM,
            "coil_L_nH": COIL_L_H * 1e9,
            "coil_Q_unloaded": COIL_Q_UNLOADED,
            "coil_Q_effective_with_switch": COIL_Q_EFFECTIVE,
        },
        "t90_sweep": json_rows,
    }
    json_path = results_dir / "cpmg_snr_vs_t90_analysis.json"
    json_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
    print(f"\nSaved JSON: {json_path}")
    print(f"Saved Plot: {plot_path}")


if __name__ == "__main__":
    main()
