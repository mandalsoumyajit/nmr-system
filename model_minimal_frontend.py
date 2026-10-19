"""Minimal-Component RF Front-End Design & Simulation for the AD3 NMR Spectrometer.

Uses the existing simulation modules in MRSpinDynamics:
- spin_dynamics.probes.matched (matching_network_design2, find_coil_current, matched_probe_rx)
- spin_dynamics.receiver_frontend (PassiveTwoPort, series_impedance_two_port,
  shunt_admittance_two_port)
- spin_dynamics.receiver_network (ActiveReceiverNetwork, LNAInputModel)

Evaluates the complete transmit and receive signal/noise chain for the
11.0 mm bore BX044-N52 Halbach magnet (B0 = 473.73 mT, f0 = 20.170 MHz)
with Coilcraft 2929SQ-331 (330 nH) and 2929SQ-501 (500 nH) air-core inductors
interfaced to the Digilent Analog Discovery 3 (AD3).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.probes.matched import (
    find_coil_current,
    matching_network_design2,
)
from spin_dynamics.receiver_frontend import (
    PassiveTwoPort,
    series_impedance_two_port,
    shunt_admittance_two_port,
)
from spin_dynamics.receiver_network import (
    ActiveReceiverNetwork,
    BOLTZMANN_J_PER_K,
    LNAInputModel,
)

# Physical constants
GAMMA_1H_RAD_S_T = 2.0 * np.pi * 42.577478518e6
HBAR_J_S = 1.054571817e-34
PROTON_DENSITY_WATER_M3 = 6.69e28  # 1H spins/m^3 in liquid H2O at 293.15 K
TEMP_K = 293.15

# System operating point from Halbach BX044-N52 (11.0 mm bore) + Coilcraft 2929SQ analysis
B0_T = 0.473726
F0_HZ = (GAMMA_1H_RAD_S_T / (2.0 * np.pi)) * B0_T  # 20.17007 MHz
W0_RAD_S = 2.0 * np.pi * F0_HZ


def build_matched_l_network_two_port(
    f_hz: float,
    c1_shunt_f: float,
    c2_series_f: float,
    *,
    c_q: float = 1000.0,
    reference_impedance_ohm: float = 50.0,
) -> PassiveTwoPort:
    """Build the reciprocal PassiveTwoPort from coil port (port 1) to matched port (port 2)."""
    w = 2.0 * np.pi * f_hz
    y_c1 = w * c1_shunt_f * (1.0 / c_q + 1j)
    z_c2 = (1.0 / (w * c2_series_f)) * (1.0 / c_q - 1j)
    shunt_c1 = shunt_admittance_two_port(
        y_c1, reference_impedance_ohm=reference_impedance_ohm, label="C1_shunt"
    )
    series_c2 = series_impedance_two_port(
        z_c2, reference_impedance_ohm=reference_impedance_ohm, label="C2_series"
    )
    return shunt_c1.cascade(series_c2, label="L_match_C1_C2")


def build_lumped_quarter_wave_duplexer_two_port(
    f_hz: float,
    f0_hz: float,
    *,
    z0_ohm: float = 50.0,
    inductor_q: float = 90.0,
    capacitor_q: float = 1000.0,
    shunt_diode_off_c_f: float = 1.5e-12,
    shunt_diode_off_r_ohm: float = 200e3,
    tx_off_isolation_c_f: float = 1.5e-12,
    tx_driver_off_r_ohm: float = 10.0,
    reference_impedance_ohm: float = 50.0,
) -> PassiveTwoPort:
    """Build the RX-mode PassiveTwoPort of a lumped quarter-wave pi duplexer."""
    w0 = 2.0 * np.pi * f0_hz
    w = 2.0 * np.pi * f_hz

    l_pi = z0_ohm / w0
    c_pi = 1.0 / (w0 * z0_ohm)

    # 1. TX off-state parasitic shunt admittance at probe port (BAV99 off capacitance ~1.5 pF)
    z_tx_off = tx_driver_off_r_ohm + 1.0 / (1j * w * tx_off_isolation_c_f)
    y_tx_off = 1.0 / z_tx_off

    # 2. Lumped pi-section: shunt C_pi -> series L_pi -> shunt C_pi
    y_c_pi = w * c_pi * (1.0 / capacitor_q + 1j)
    z_l_pi = w * l_pi * (1.0 / inductor_q + 1j)

    # 3. RX shunt clipper off-state admittance at LNA port (BAV99 off capacitance ~1.5 pF)
    y_rx_diode_off = (1.0 / shunt_diode_off_r_ohm) + 1j * w * shunt_diode_off_c_f

    port1_shunt = shunt_admittance_two_port(
        y_tx_off + y_c_pi,
        reference_impedance_ohm=reference_impedance_ohm,
        label="TX_off_and_Cpi1",
    )
    series_l = series_impedance_two_port(
        z_l_pi, reference_impedance_ohm=reference_impedance_ohm, label="L_pi"
    )
    port2_shunt = shunt_admittance_two_port(
        y_c_pi + y_rx_diode_off,
        reference_impedance_ohm=reference_impedance_ohm,
        label="Cpi2_and_RX_clipper",
    )
    return port1_shunt.cascade(series_l, port2_shunt, label="QuarterWave_Duplexer_RX")


def compute_sample_emf_and_flux(
    b1_per_amp_t: float,
    *,
    sample_id_m: float = 4.2e-3,
    effective_length_m: float = 5.0e-3,
    inhomogeneity_factor: float = 0.62,
) -> dict[str, float]:
    """Compute equilibrium proton magnetization M0 and open-circuit coil EMF via Hoult reciprocity."""
    m0_a_per_m = (
        PROTON_DENSITY_WATER_M3
        * (GAMMA_1H_RAD_S_T**2)
        * (HBAR_J_S**2)
        * B0_T
        / (4.0 * BOLTZMANN_J_PER_K * TEMP_K)
    )
    sample_volume_m3 = np.pi * ((0.5 * sample_id_m) ** 2) * effective_length_m
    v_emf_full_pk = W0_RAD_S * b1_per_amp_t * m0_a_per_m * sample_volume_m3
    v_emf_effective_pk = v_emf_full_pk * inhomogeneity_factor
    return {
        "M0_A_per_m": float(m0_a_per_m),
        "sample_volume_uL": float(sample_volume_m3 * 1e9),
        "V_emf_full_open_circuit_uV_pk": float(v_emf_full_pk * 1e6),
        "V_emf_effective_open_circuit_uV_pk": float(v_emf_effective_pk * 1e6),
        "V_emf_effective_open_circuit_uV_rms": float(
            v_emf_effective_pk * 1e6 / np.sqrt(2.0)
        ),
    }


def evaluate_probe_and_frontend() -> dict:
    coils = {
        "2929SQ-331": {
            "L_H": 330e-9,
            "Q": 114.3,
            "B1_per_A_T": 1.1803e-3,
            "turns": 12,
            "length_mm": 6.40,
        },
        "2929SQ-501": {
            "L_H": 500e-9,
            "Q": 114.3,
            "B1_per_A_T": 1.3418e-3,
            "turns": 14,
            "length_mm": 6.40,
        },
    }

    ad3_adc_noise_v_per_sqrt_hz = 22.0e-9
    rx_bw_hz = 50.0e3

    # Compare three architectural options for matching + duplexer + LNA:
    # Option 1: Conventional 50-ohm Probe Match + 50-ohm Duplexer + 50-ohm Terminated Dual LNA (G=400)
    # Option 2: Conventional 50-ohm Probe Match + 50-ohm Duplexer + High-Z (470 ohm) Dual LNA (G=400)
    # Option 3 (Optimal +/-5V Op-Amp TX/RX): 15-ohm Probe Match + 50-ohm Step-Up Duplexer
    #           (transforms 15 ohm -> 167 ohm at LNA!) + 220-ohm Damped Dual LNA (G=400)
    arch_configs = {
        "Arch_A_50ohm_Terminated": {
            "description": "50-ohm L-Match + 50-ohm Pi-Duplexer + 50-ohm Terminated Dual LNA (G=400)",
            "R_match_ohm": 50.0,
            "Z0_duplexer_ohm": 50.0,
            "lna_rin_ohm": 50.0,
            "lna_gain": 400.0,
        },
        "Arch_B_50ohm_HighZ_LNA": {
            "description": "50-ohm L-Match + 50-ohm Pi-Duplexer + 470-ohm Damped Dual LNA (G=400)",
            "R_match_ohm": 50.0,
            "Z0_duplexer_ohm": 50.0,
            "lna_rin_ohm": 470.0,
            "lna_gain": 400.0,
        },
        "Arch_C_15ohm_TX_StepUp_RX": {
            "description": "15-ohm L-Match (Low-V TX) + 50-ohm Step-Up Pi-Duplexer (167-ohm RX) + 220-ohm LNA (G=400)",
            "R_match_ohm": 15.0,
            "Z0_duplexer_ohm": 50.0,
            "lna_rin_ohm": 220.0,
            "lna_gain": 400.0,
        },
    }

    results: dict = {
        "operating_point": {
            "B0_T": B0_T,
            "f0_MHz": F0_HZ / 1e6,
            "temperature_K": TEMP_K,
            "ad3_adc_noise_nV_per_rtHz": ad3_adc_noise_v_per_sqrt_hz * 1e9,
            "rx_effective_bandwidth_kHz": rx_bw_hz / 1e3,
        },
        "coils": {},
    }

    for coil_name, cinfo in coils.items():
        L = cinfo["L_H"]
        Q = cinfo["Q"]
        b1_per_a = cinfo["B1_per_A_T"]
        r_coil = W0_RAD_S * L / Q
        x_coil = W0_RAD_S * L
        sample_emf = compute_sample_emf_and_flux(b1_per_a)
        v_emf_rms = sample_emf["V_emf_effective_open_circuit_uV_rms"] * 1e-6
        z_coil_matrix = np.array([[r_coil + 1j * x_coil]], dtype=np.complex128)

        arch_results = {}
        for arch_key, ainfo in arch_configs.items():
            r_match = ainfo["R_match_ohm"]
            z0_dup = ainfo["Z0_duplexer_ohm"]
            lna_rin = ainfo["lna_rin_ohm"]
            lna_gain = ainfo["lna_gain"]

            c1_f, c2_f = matching_network_design2(L, Q, F0_HZ, r_match)
            match_tp = build_matched_l_network_two_port(
                F0_HZ, c1_f, c2_f, reference_impedance_ohm=z0_dup
            )
            dup_tp = build_lumped_quarter_wave_duplexer_two_port(
                F0_HZ, F0_HZ, z0_ohm=z0_dup, reference_impedance_ohm=z0_dup
            )
            tot_tp = match_tp.cascade(dup_tp, label=arch_key)

            lna_model = LNAInputModel(
                input_resistance_ohm=lna_rin,
                input_capacitance_f=2.0e-12,
                voltage_noise_density_v_per_sqrt_hz=1.0e-9,
                current_noise_density_a_per_sqrt_hz=2.0e-12,
                voltage_gain_v_per_v=lna_gain,
                output_noise_density_v_per_sqrt_hz=ad3_adc_noise_v_per_sqrt_hz,
            )

            net = ActiveReceiverNetwork(
                frequency_hz=F0_HZ,
                coil_impedance_ohm=z_coil_matrix,
                lna_input_models=lna_model,
                front_end_two_ports=tot_tp,
                temperature_k=TEMP_K,
                noise_bandwidth_hz=rx_bw_hz,
            )
            sol = net.solve(np.array([[v_emf_rms]], dtype=np.complex128))

            # TX drive requirements for t90 = 7.5 us (and 8.0 us)
            tx_reqs = {}
            for t90_us in (7.0, 7.5, 8.0, 10.0):
                b1_lin = np.pi / (GAMMA_1H_RAD_S_T * (t90_us * 1e-6))
                i_coil_pk = b1_lin / b1_per_a
                p_pk_w = 0.5 * (i_coil_pk**2) * r_coil
                # Include 1.5 ohm ON resistance of TX series diode + 1.67k shunt loss of duplexer
                p_dup_shunt_w = (r_match / ((z0_dup**2) / 1.5)) * p_pk_w
                p_total_port_w = p_pk_w + p_dup_shunt_w
                v_port_pk = np.sqrt(2.0 * p_total_port_w * r_match)
                i_port_pk = v_port_pk / r_match
                # Op-amp output voltage before BAV99 diode drop (~0.75 V at ~200 mA)
                v_opamp_pk = v_port_pk + 0.75
                tx_reqs[f"t90_{t90_us:.1f}us"] = {
                    "t90_us": t90_us,
                    "t180_us": 2.0 * t90_us,
                    "I_coil_pk_A": float(i_coil_pk),
                    "P_coil_pk_W": float(p_pk_w),
                    "V_matched_port_pk_V": float(v_port_pk),
                    "V_opamp_out_pk_V": float(v_opamp_pk),
                    "I_opamp_out_pk_mA": float(i_port_pk * 1e3),
                    "fits_single_ended_pm5V_OPA2677": bool(
                        v_opamp_pk <= 4.0 and (i_port_pk * 1e3) <= 500.0
                    ),
                    "fits_BTL_pm5V_OPA2677": bool(
                        v_opamp_pk <= 7.8 and (i_port_pk * 1e3) <= 500.0
                    ),
                }

            # Simulate transient coil current using find_coil_current from spin_dynamics.probes.matched
            t_90_sim = 7.5e-6
            t_rd_sim = 18.0e-6
            sp_sim = {
                "L": L,
                "Q": Q,
                "f0": F0_HZ,
                "Rs": r_match,
                "Rin": r_match,
                "NF": 2.0,
                "C1": c1_f,
                "C2": c2_f,
                "fin": F0_HZ,
                "k": BOLTZMANN_J_PER_K,
                "T": TEMP_K,
                "del_w": np.linspace(-10.0, 10.0, 201),
                "mf_type": 1,
            }
            pp_sim = {
                "T_90": t_90_sim,
                "tp": np.array([t_90_sim, t_rd_sim]),
                "phi": np.array([0.0, 0.0]),
                "amp": np.array([1.0, 0.0]),
                "N": 16,
                "psi": 0.0,
                "segment_fraction": 0.5,
                "amp_zero": 1e-4,
            }
            tvec_s, icr_norm, _tf1, _tf2 = find_coil_current(sp_sim, pp_sim)

            # Frequency sweep around f0 (+/- 1.5 MHz)
            freqs_sweep = np.linspace(F0_HZ - 1.5e6, F0_HZ + 1.5e6, 301)
            s11_db_list = []
            rx_gain_list = []
            for f_pt in freqs_sweep:
                w_pt = 2.0 * np.pi * f_pt
                z_c_pt = r_coil + 1j * w_pt * L
                tp_m = build_matched_l_network_two_port(
                    f_pt, c1_f, c2_f, reference_impedance_ohm=z0_dup
                )
                a, b = tp_m.abcd[0]
                c, d = tp_m.abcd[1]
                z_in_port = (d * z_c_pt + b) / (c * z_c_pt + a)
                gamma = (z_in_port - r_match) / (z_in_port + r_match)
                s11_db_list.append(float(20.0 * np.log10(max(abs(gamma), 1e-12))))

                tp_d = build_lumped_quarter_wave_duplexer_two_port(
                    f_pt, F0_HZ, z0_ohm=z0_dup, reference_impedance_ohm=z0_dup
                )
                net_pt = ActiveReceiverNetwork(
                    frequency_hz=float(f_pt),
                    coil_impedance_ohm=np.array([[z_c_pt]], dtype=np.complex128),
                    lna_input_models=lna_model,
                    front_end_two_ports=tp_m.cascade(tp_d),
                    temperature_k=TEMP_K,
                    noise_bandwidth_hz=1.0,
                )
                rx_gain_list.append(float(np.abs(net_pt.transfer_matrix[0, 0])))

            v_lna_in_rms = float(np.abs(sol.input_transfer_matrix[0, 0]) * v_emf_rms)
            v_adc_in_rms = float(np.abs(sol.effective_sensitivities[0, 0]))
            total_noise_adc_rms = float(np.sqrt(np.real(sol.noise_covariance_v2[0, 0])))
            coil_noise_adc_rms = float(
                np.sqrt(np.real(sol.source_noise_covariance_v2[0, 0]))
            )
            single_shot_snr = v_adc_in_rms / total_noise_adc_rms

            arch_results[arch_key] = {
                "description": ainfo["description"],
                "R_match_ohm": r_match,
                "C1_tune_shunt_pF": float(c1_f * 1e12),
                "C2_match_series_pF": float(c2_f * 1e12),
                "L_pi_nH": float((z0_dup / W0_RAD_S) * 1e9),
                "C_pi_pF": float((1.0 / (W0_RAD_S * z0_dup)) * 1e12),
                "LNA_Rin_ohm": lna_rin,
                "LNA_gain_V_per_V": lna_gain,
                "LNA_gain_dB": float(20.0 * np.log10(lna_gain)),
                "passive_step_up_V_LNA_over_V_emf": float(
                    np.abs(sol.input_transfer_matrix[0, 0])
                ),
                "V_signal_LNA_in_uV_pk": float(v_lna_in_rms * np.sqrt(2.0) * 1e6),
                "V_signal_ADC_in_mV_pk": float(v_adc_in_rms * np.sqrt(2.0) * 1e3),
                "total_noise_ADC_in_nV_per_rtHz": float(
                    total_noise_adc_rms / np.sqrt(rx_bw_hz) * 1e9
                ),
                "coil_noise_ADC_in_nV_per_rtHz": float(
                    coil_noise_adc_rms / np.sqrt(rx_bw_hz) * 1e9
                ),
                "system_NF_dB": float(sol.noise_figure_db[0]),
                "single_echo_SNR_50kHz": float(single_shot_snr),
                "cpmg_64_echo_SNR": float(single_shot_snr * np.sqrt(64.0)),
                "tx_requirements": tx_reqs,
                "transient_t_us": (tvec_s * 1e6).tolist(),
                "transient_icr_mag": (
                    np.abs(icr_norm) / np.max(np.abs(icr_norm))
                ).tolist(),
                "sweep_freq_MHz": (freqs_sweep / 1e6).tolist(),
                "sweep_s11_dB": s11_db_list,
                "sweep_rx_gain": rx_gain_list,
            }

        results["coils"][coil_name] = {
            "L_nH": L * 1e9,
            "Q_unloaded": Q,
            "R_coil_ohm": float(r_coil),
            "X_coil_ohm": float(x_coil),
            "sample_emf": sample_emf,
            "architectures": arch_results,
        }

    return results


def plot_frontend_analysis(res: dict, out_path: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.5), dpi=160)
    coil_key = "2929SQ-331"
    cdata = res["coils"][coil_key]
    archs = cdata["architectures"]

    colors = {
        "Arch_A_50ohm_Terminated": "#d95f02",
        "Arch_B_50ohm_HighZ_LNA": "#7570b3",
        "Arch_C_15ohm_TX_StepUp_RX": "#1b9e77",
    }
    labels = {
        "Arch_A_50ohm_Terminated": "Arch A: 50 Ω Match + 50 Ω Terminated LNA",
        "Arch_B_50ohm_HighZ_LNA": "Arch B: 50 Ω Match + 470 Ω High-Z LNA",
        "Arch_C_15ohm_TX_StepUp_RX": "Arch C: 15 Ω TX Match + λ/4 Step-Up (167 Ω) + 220 Ω LNA",
    }

    # Panel 1: TX Return Loss |S11| vs Frequency
    ax1 = axes[0, 0]
    for k, a in archs.items():
        ax1.plot(
            a["sweep_freq_MHz"],
            a["sweep_s11_dB"],
            color=colors[k],
            lw=2.0,
            label=f"{labels[k]}\n(C1={a['C1_tune_shunt_pF']:.1f} pF, C2={a['C2_match_series_pF']:.1f} pF)",
        )
    ax1.axvline(res["operating_point"]["f0_MHz"], color="k", ls="--", alpha=0.5)
    ax1.set_title(f"TX Port Return Loss |S11| ({coil_key}, f0 = 20.17 MHz)", fontweight="bold")
    ax1.set_xlabel("Frequency (MHz)")
    ax1.set_ylabel("Return Loss |S11| (dB)")
    ax1.set_ylim(-45, 0)
    ax1.grid(True, alpha=0.3)
    ax1.legend(fontsize=8, loc="lower left")

    # Panel 2: Total RX Voltage Transfer |V_ADC / V_emf| vs Frequency
    ax2 = axes[0, 1]
    for k, a in archs.items():
        ax2.plot(
            a["sweep_freq_MHz"],
            np.array(a["sweep_rx_gain"]) / 1e3,
            color=colors[k],
            lw=2.0,
            label=f"{labels[k]}\n(Peak = {a['passive_step_up_V_LNA_over_V_emf']*a['LNA_gain_V_per_V']/1e3:.2f} kV/V, NF = {a['system_NF_dB']:.2f} dB)",
        )
    ax2.axvline(res["operating_point"]["f0_MHz"], color="k", ls="--", alpha=0.5)
    ax2.set_title(
        "Total RX Voltage Gain |V_ADC / V_coil,emf| (with G_LNA = 400 V/V)",
        fontweight="bold",
    )
    ax2.set_xlabel("Frequency (MHz)")
    ax2.set_ylabel("Total Gain |V_ADC / V_emf| (× 1000 V/V)")
    ax2.grid(True, alpha=0.3)
    ax2.legend(fontsize=8, loc="upper right")

    # Panel 3: Coil Current Ring-Up and Ring-Down Transient (find_coil_current)
    ax3 = axes[1, 0]
    a_c = archs["Arch_C_15ohm_TX_StepUp_RX"]
    t_us = np.array(a_c["transient_t_us"])
    ic_mag = np.array(a_c["transient_icr_mag"])
    ax3.plot(t_us, ic_mag, color="#1b9e77", lw=2.2, label="Normalized Rotating-Frame |I_coil(t)|")
    ax3.axvline(7.5, color="#d95f02", ls="--", lw=1.5, label="Pulse End (t90 = 7.5 µs)")
    ax3.axhline(0.01, color="gray", ls=":", label="1% Residual Ringdown (~11.5 µs)")
    ax3.set_title(
        "Matched Probe Coil Current Transient (MRSpinDynamics find_coil_current)",
        fontweight="bold",
    )
    ax3.set_xlabel("Time (µs)")
    ax3.set_ylabel("Normalized Coil Current |I_coil / I_ss|")
    ax3.set_xlim(0, 25)
    ax3.set_ylim(-0.03, 1.08)
    ax3.grid(True, alpha=0.3)
    ax3.legend(fontsize=8.5, loc="upper right")

    # Panel 4: Noise Figure, Single-Echo SNR, and Required TX Op-Amp Voltage Comparison
    ax4 = axes[1, 1]
    arch_names_short = [
        "Arch A\n(50Ω Match,\n50Ω Term LNA)",
        "Arch B\n(50Ω Match,\n470Ω High-Z LNA)",
        "Arch C (Optimal)\n(15Ω TX Match,\nλ/4 Step-Up RX)",
    ]
    snrs = [archs[k]["single_echo_SNR_50kHz"] for k in archs]
    nfs = [archs[k]["system_NF_dB"] for k in archs]
    v_opamps = [
        archs[k]["tx_requirements"]["t90_7.5us"]["V_opamp_out_pk_V"] for k in archs
    ]

    x = np.arange(len(arch_names_short))
    width = 0.26
    b1 = ax4.bar(x - width, snrs, width, color="#1b9e77", label="Single-Echo SNR (50 kHz BW)")
    ax4_twin = ax4.twinx()
    b2 = ax4_twin.bar(x, nfs, width, color="#d95f02", label="System Noise Figure (dB)")
    b3 = ax4_twin.bar(
        x + width,
        v_opamps,
        width,
        color="#386cb0",
        label="Req. TX Op-Amp V_pk (t90=7.5 µs)",
    )
    ax4_twin.axhline(
        3.9,
        color="#386cb0",
        ls="--",
        lw=1.3,
        label="Single-Ended ±5V Op-Amp Max Swing (~3.9 V_pk)",
    )

    ax4.set_xticks(x)
    ax4.set_xticklabels(arch_names_short, fontsize=8.5)
    ax4.set_ylabel("Single-Echo Water SNR (5 mm Tube)", color="#1b9e77", fontweight="bold")
    ax4_twin.set_ylabel("Noise Figure (dB)  /  TX Peak Voltage (V_pk)", fontweight="bold")
    ax4.set_ylim(0, 340)
    ax4_twin.set_ylim(0, 10.5)
    ax4.set_title("Architecture Comparison: SNR, Noise Figure & ±5V TX Feasibility", fontweight="bold")
    ax4.grid(True, axis="y", alpha=0.25)

    for rect in b1:
        h = rect.get_height()
        ax4.text(
            rect.get_x() + rect.get_width() / 2.0,
            h + 5,
            f"{h:.0f}",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            color="#1b9e77",
        )
    for rect in b2:
        h = rect.get_height()
        ax4_twin.text(
            rect.get_x() + rect.get_width() / 2.0,
            h + 0.2,
            f"{h:.1f} dB",
            ha="center",
            va="bottom",
            fontsize=7.5,
            fontweight="bold",
            color="#d95f02",
        )
    for rect in b3:
        h = rect.get_height()
        ax4_twin.text(
            rect.get_x() + rect.get_width() / 2.0,
            h + 0.2,
            f"{h:.2f} V",
            ha="center",
            va="bottom",
            fontsize=7.5,
            fontweight="bold",
            color="#386cb0",
        )

    lines1, labels1 = ax4.get_legend_handles_labels()
    lines2, labels2 = ax4_twin.get_legend_handles_labels()
    ax4_twin.legend(lines1 + lines2, labels1 + labels2, fontsize=7.5, loc="upper right")

    fig.suptitle(
        "Minimal-Component AD3 NMR Front-End Analysis (BX044-N52 11 mm Bore @ 20.17 MHz + Coilcraft 2929SQ)",
        fontsize=12.5,
        fontweight="bold",
        y=0.99,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.965))
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = evaluate_probe_and_frontend()
    json_path = out_dir / "minimal_frontend_analysis.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    plot_path = out_dir / "minimal_frontend_analysis.png"
    plot_frontend_analysis(res, plot_path)

    print(f"Saved JSON to {json_path} and plot to {plot_path}")
    for cname, cdata in res["coils"].items():
        print(f"\n==================== {cname} (L = {cdata['L_nH']:.0f} nH) ====================")
        for ak, av in cdata["architectures"].items():
            tx75 = av["tx_requirements"]["t90_7.5us"]
            print(
                f"  [{ak}] {av['description']}\n"
                f"    C1 = {av['C1_tune_shunt_pF']:.2f} pF, C2 = {av['C2_match_series_pF']:.2f} pF | "
                f"L_pi = {av['L_pi_nH']:.1f} nH, C_pi = {av['C_pi_pF']:.1f} pF\n"
                f"    TX (t90=7.5 us): P_coil = {tx75['P_coil_pk_W']:.3f} W, V_port = {tx75['V_matched_port_pk_V']:.2f} V_pk, "
                f"V_opamp = {tx75['V_opamp_out_pk_V']:.2f} V_pk ({tx75['I_opamp_out_pk_mA']:.1f} mA_pk) | "
                f"Single-Ended ±5V OK? {tx75['fits_single_ended_pm5V_OPA2677']}\n"
                f"    RX: Passive Step-Up = {av['passive_step_up_V_LNA_over_V_emf']:.2f}x, "
                f"V_LNA_in = {av['V_signal_LNA_in_uV_pk']:.1f} uV_pk, "
                f"V_ADC_in = {av['V_signal_ADC_in_mV_pk']:.2f} mV_pk\n"
                f"    Noise: NF = {av['system_NF_dB']:.2f} dB, "
                f"Single-Echo SNR = {av['single_echo_SNR_50kHz']:.1f} "
                f"(64-Echo CPMG SNR = {av['cpmg_64_echo_SNR']:.0f})"
            )
