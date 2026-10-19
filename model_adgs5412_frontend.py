"""Simulation of the Galvanically Isolated +/-12V Battery-Powered ADGS5412 Front-End.

Models the complete isolated NMR front-end architecture:
1. AD3 + Digilent BNC Adapter Board (on USB/FPGA ground `GND_AD3`)
2. Galvanic Isolation Barrier:
   - TX Analog Isolation: Coilcraft `PWB1010-1L` 1:1 wideband RF transformer (0.03-250 MHz,
     300 V isolation, 0.20 dB max insertion loss, L_m = 95 uH, DCR = 0.20 ohm)
   - RX Analog Isolation: Coilcraft `PWB1010-1L` (or 1:2 step-up `PWB1040L`) wideband RF transformer
   - Digital SPI Isolation: Capacitive quad digital isolator (`ISO7730` / `ISO7741` / `Si8641`)
3. Isolated Front-End Board (on clean +/-12V Li-ion battery ground `GND_BAT`):
   - TX Power Amplifier (`THS3092` / `ADA4870` on +/-12V rails, swinging up to +/-9.5 V_pk)
   - Active T/R Duplexer: Analog Devices `ADGS5412` on +/-12V rails (R_ON = 10.5 ohm per switch at
     +/-12V from Fig 6 of docs/ADGS5412.pdf; SW1||SW2 = 5.25 ohm for TX, SW3 = series RX, SW4 = shunt LNA clamp)
   - Probe: Coilcraft `2929SQ-331` (330 nH, Q = 114.3 at 20.17 MHz) with switch-compensated C1, C2
   - RX LNA: Dual ultralow-noise op-amp (`ADA4897-2` / `OPA2855` / `ADA4898-2`, G = 20 x 20 = 400 V/V)

Uses MRSpinDynamics:
- spin_dynamics.probes.matched (matching_network_design2, find_coil_current)
- spin_dynamics.receiver_frontend (PassiveTwoPort, series_impedance_two_port,
  shunt_admittance_two_port, ideal_transformer_two_port)
- spin_dynamics.receiver_network (ActiveReceiverNetwork, LNAInputModel, BOLTZMANN_J_PER_K)
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import minimize

MR_SPIN_DYNAMICS_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.probes.matched import find_coil_current, matching_network_design2
from spin_dynamics.receiver_frontend import (
    PassiveTwoPort,
    ideal_transformer_two_port,
    series_impedance_two_port,
    shunt_admittance_two_port,
)
from spin_dynamics.receiver_network import (
    ActiveReceiverNetwork,
    BOLTZMANN_J_PER_K,
    LNAInputModel,
)

# Constants & Operating Point (BX044-N52 11.0 mm bore + Coilcraft 2929SQ-331)
GAMMA_1H_RAD_S_T = 2.0 * np.pi * 42.577478518e6
HBAR_J_S = 1.054571817e-34
PROTON_DENSITY_WATER_M3 = 6.69e28
TEMP_K = 293.15

B0_T = 0.473726
F0_HZ = (GAMMA_1H_RAD_S_T / (2.0 * np.pi)) * B0_T  # 20.17007 MHz
W0_RAD_S = 2.0 * np.pi * F0_HZ

# Coilcraft 2929SQ-331 parameters at 20.17 MHz
L_COIL_H = 330.0e-9
Q_COIL = 114.3
R_COIL_OHM = W0_RAD_S * L_COIL_H / Q_COIL  # 0.3659 ohm
X_COIL_OHM = W0_RAD_S * L_COIL_H           # 41.823 ohm
B1_PER_A_T = 1.1803e-3

# ADGS5412 Datasheet Parameters at +/-12V Dual Supply (from docs/ADGS5412.pdf Fig 6 & Table 1)
ADGS5412_RON_12V_OHM = 10.5
ADGS5412_CS_OFF_F = 18.0e-12
ADGS5412_CD_OFF_F = 18.0e-12
ADGS5412_CD_ON_F = 57.0e-12
ADGS5412_C_FEEDTHROUGH_F = 3.5e-12

# Coilcraft PWB1010-1L Datasheet Parameters (from Coilcraft PWB Designer's Kit.pdf Page 2)
PWB1010_1L_LM_H = 95.0e-6
PWB1010_1L_DCR_OHM = 0.200
PWB1010_1L_IL_DB = 0.20


def build_pwb_transformer_two_port(
    f_hz: float,
    *,
    turns_ratio_pri_to_sec: float = 1.0,
    l_mag_h: float = PWB1010_1L_LM_H,
    dcr_pri_ohm: float = PWB1010_1L_DCR_OHM,
    dcr_sec_ohm: float = PWB1010_1L_DCR_OHM,
    insertion_loss_db: float = PWB1010_1L_IL_DB,
    reference_impedance_ohm: float = 50.0,
) -> PassiveTwoPort:
    """Build the reciprocal PassiveTwoPort of a Coilcraft PWB wideband RF transformer."""
    w = 2.0 * np.pi * f_hz
    # Effective AC core/winding loss resistance matching datasheet 0.20 dB insertion loss in 50 ohm
    il_linear = 10.0 ** (insertion_loss_db / 20.0)
    r_tot_loss = 2.0 * reference_impedance_ohm * (il_linear - 1.0)
    r_extra = max(0.0, r_tot_loss - (dcr_pri_ohm + dcr_sec_ohm))

    z_pri = (dcr_pri_ohm + 0.5 * r_extra) + 0j
    z_sec = (dcr_sec_ohm + 0.5 * r_extra) + 0j
    y_mag = 1.0 / (1j * w * l_mag_h)

    tp_pri = series_impedance_two_port(
        z_pri, reference_impedance_ohm=reference_impedance_ohm, label="PWB_Zpri"
    )
    tp_mag = shunt_admittance_two_port(
        y_mag, reference_impedance_ohm=reference_impedance_ohm, label="PWB_Lm"
    )
    tp_ideal = ideal_transformer_two_port(
        turns_ratio_pri_to_sec,
        reference_impedance_ohm=reference_impedance_ohm,
        label="PWB_Turns",
    )
    tp_sec = series_impedance_two_port(
        z_sec, reference_impedance_ohm=reference_impedance_ohm, label="PWB_Zsec"
    )
    return tp_pri.cascade(tp_mag, tp_ideal, tp_sec, label="Coilcraft_PWB1010_1L")


def compute_sample_emf() -> dict[str, float]:
    m0 = (
        PROTON_DENSITY_WATER_M3
        * (GAMMA_1H_RAD_S_T**2)
        * (HBAR_J_S**2)
        * B0_T
        / (4.0 * BOLTZMANN_J_PER_K * TEMP_K)
    )
    vol_m3 = np.pi * ((0.5 * 4.2e-3) ** 2) * 5.0e-3
    v_emf_full_pk = W0_RAD_S * B1_PER_A_T * m0 * vol_m3
    v_emf_eff_pk = v_emf_full_pk * 0.62
    return {
        "V_emf_pk_uV": float(v_emf_eff_pk * 1e6),
        "V_emf_rms_V": float(v_emf_eff_pk / np.sqrt(2.0)),
    }


def build_adgs5412_rx_two_port(
    f_hz: float,
    c1_shunt_f: float,
    c2_series_f: float,
    *,
    r_on_rx_ohm: float = ADGS5412_RON_12V_OHM,
    c_probe_node_shunt_f: float = 2.0 * ADGS5412_CD_OFF_F + 0.5 * ADGS5412_CD_ON_F,
    c_lna_node_shunt_f: float = 0.5 * ADGS5412_CD_ON_F + ADGS5412_CD_OFF_F,
    c_q: float = 1000.0,
    reference_impedance_ohm: float = 50.0,
) -> PassiveTwoPort:
    """Build the PassiveTwoPort from coil terminals to LNA input through the ADGS5412 at +/-12V."""
    w = 2.0 * np.pi * f_hz
    y_c1 = w * c1_shunt_f * (1.0 / c_q + 1j)
    z_c2 = (1.0 / (w * c2_series_f)) * (1.0 / c_q - 1j)

    tp_c1 = shunt_admittance_two_port(
        y_c1, reference_impedance_ohm=reference_impedance_ohm, label="C1_shunt"
    )
    tp_c2 = series_impedance_two_port(
        z_c2, reference_impedance_ohm=reference_impedance_ohm, label="C2_series"
    )
    tp_sw_in = shunt_admittance_two_port(
        1j * w * c_probe_node_shunt_f,
        reference_impedance_ohm=reference_impedance_ohm,
        label="ADGS5412_probe_C",
    )
    tp_sw_on = series_impedance_two_port(
        r_on_rx_ohm + 0j,
        reference_impedance_ohm=reference_impedance_ohm,
        label="ADGS5412_SW3_Ron",
    )
    tp_sw_out = shunt_admittance_two_port(
        1j * w * c_lna_node_shunt_f,
        reference_impedance_ohm=reference_impedance_ohm,
        label="ADGS5412_LNA_C",
    )
    return tp_c1.cascade(tp_c2, tp_sw_in, tp_sw_on, tp_sw_out, label="ADGS5412_RX_Chain")


def design_switch_compensated_match(
    l_h: float,
    q_coil: float,
    f0_hz: float,
    r_target_ohm: float,
    c_shunt_switch_f: float,
    r_series_switch_ohm: float,
) -> tuple[float, float]:
    """Find (C1, C2) so that the probe + ADGS5412 switch capacitance presents r_target_ohm."""
    w0 = 2.0 * np.pi * f0_hz
    r_c = w0 * l_h / q_coil
    z_coil = r_c + 1j * w0 * l_h

    c1_init, c2_init = matching_network_design2(
        l_h, q_coil, f0_hz, max(r_target_ohm - r_series_switch_ohm, 5.0)
    )

    def obj(x: np.ndarray) -> float:
        c1, c2 = x[0] * 1e-12, x[1] * 1e-12
        if c1 <= 1e-15 or c2 <= 1e-15:
            return 1e9
        z_tank = 1.0 / (1.0 / z_coil + 1j * w0 * c1)
        z_after_c2 = z_tank + 1.0 / (1j * w0 * c2)
        z_after_csw = 1.0 / (1.0 / z_after_c2 + 1j * w0 * c_shunt_switch_f)
        z_total = z_after_csw + r_series_switch_ohm
        return float(
            (np.real(z_total) - r_target_ohm) ** 2 + (np.imag(z_total)) ** 2
        )

    res = minimize(
        obj,
        x0=np.array([c1_init * 1e12, c2_init * 1e12]),
        method="Nelder-Mead",
        options={"xatol": 1e-6, "fatol": 1e-10, "maxiter": 2000},
    )
    return float(res.x[0] * 1e-12), float(res.x[1] * 1e-12)


def analyze_tx_to_rx_isolation_at_20mhz(v_tx_pk: float = 8.5) -> dict[str, float]:
    """Calculate TX-to-LNA feedthrough voltage at 20.17 MHz for 1 switch vs Series-Shunt (SW3 + SW4)."""
    z_c_ft = 1.0 / (1j * W0_RAD_S * ADGS5412_C_FEEDTHROUGH_F)

    z_lna_470 = 470.0 / (1.0 + 1j * W0_RAD_S * 470.0 * (ADGS5412_CD_OFF_F + 2e-12))
    v_leak_single_470 = v_tx_pk * abs(z_lna_470 / (z_c_ft + z_lna_470))
    iso_single_470_db = -20.0 * np.log10(v_leak_single_470 / v_tx_pk)

    y_shunt_on = (1.0 / ADGS5412_RON_12V_OHM) + 1j * W0_RAD_S * (ADGS5412_CD_ON_F + 2e-12)
    z_shunt_on = 1.0 / y_shunt_on
    v_leak_tee = v_tx_pk * abs(z_shunt_on / (z_c_ft + z_shunt_on))
    iso_tee_db = -20.0 * np.log10(v_leak_tee / v_tx_pk)

    return {
        "V_tx_pk_V": v_tx_pk,
        "X_feedthrough_ohm_at_20MHz": float(abs(z_c_ft)),
        "single_switch_470ohm_isolation_dB": float(iso_single_470_db),
        "single_switch_470ohm_V_lna_mV_pk": float(v_leak_single_470 * 1e3),
        "series_shunt_SW3_SW4_isolation_dB": float(iso_tee_db),
        "series_shunt_SW3_SW4_V_lna_mV_pk": float(v_leak_tee * 1e3),
    }


def evaluate_isolated_adgs5412_frontend() -> dict:
    emf = compute_sample_emf()
    v_emf_rms = emf["V_emf_rms_V"]
    z_coil_mat = np.array([[R_COIL_OHM + 1j * X_COIL_OHM]], dtype=np.complex128)
    rx_bw_hz = 50.0e3

    # Output transformer T2 (`PWB1010-1L`, 0.20 dB loss = 0.977x voltage transfer)
    tp_t2 = build_pwb_transformer_two_port(F0_HZ)
    t2_v_transfer = float(np.abs(tp_t2.voltage_transfer_to_load(1.0e6)))  # into AD3 1 MOhm CH1 BNC
    t2_il_db = float(tp_t2.matched_insertion_loss_db)

    # AD3 ADC noise floor referred before T2
    ad3_adc_noise = 22.0e-9 / max(t2_v_transfer, 0.9)

    c_sw_probe_node = 2.0 * ADGS5412_CD_OFF_F + 0.5 * ADGS5412_CD_ON_F  # 64.5 pF
    c_sw_lna_node = 0.5 * ADGS5412_CD_ON_F + ADGS5412_CD_OFF_F          # 46.5 pF
    c1_uncomp, c2_uncomp = matching_network_design2(L_COIL_H, Q_COIL, F0_HZ, 50.0)

    # Compare 3 +/-12V Isolated Front-End Configurations:
    # Config A: 50-ohm Probe Match + +/-12V TX Amp (V_tx = 8.5 V_pk, I_tx = 170 mA_pk) + ADGS5412 + Dual LNA
    # Config B: 75-ohm Probe Match + +/-12V TX Amp (V_tx = 9.0 V_pk, I_tx = 120 mA_pk) + ADGS5412 + Dual LNA
    # Config C: 100-ohm Probe Match + +/-12V TX Amp (V_tx = 9.5 V_pk, I_tx = 95 mA_pk) + ADGS5412 + Dual LNA
    configs = {
        "Isolated_50ohm_Match_12V_TX": {
            "label": "50 ohm Switch-Compensated Match + +/-12V TX Amp (8.5 V_pk) + ADGS5412 + Dual LNA",
            "r_match_ohm": 50.0,
            "v_tx_amp_pk_V": 8.5,
            "lna_rin_ohm": 470.0,
        },
        "Isolated_75ohm_Match_12V_TX": {
            "label": "75 ohm Switch-Compensated Match + +/-12V TX Amp (9.0 V_pk) + ADGS5412 + Dual LNA",
            "r_match_ohm": 75.0,
            "v_tx_amp_pk_V": 9.0,
            "lna_rin_ohm": 680.0,
        },
        "Isolated_100ohm_Match_12V_TX": {
            "label": "100 ohm Switch-Compensated Match + +/-12V TX Amp (9.5 V_pk) + ADGS5412 + Dual LNA",
            "r_match_ohm": 100.0,
            "v_tx_amp_pk_V": 9.5,
            "lna_rin_ohm": 1000.0,
        },
    }

    r_on_rx = ADGS5412_RON_12V_OHM
    r_on_tx = 0.5 * ADGS5412_RON_12V_OHM  # SW1 || SW2 = 5.25 ohm at +/-12V

    out_configs = {}
    freqs_sweep = np.linspace(F0_HZ - 2.0e6, F0_HZ + 2.0e6, 401)

    for key, cfg in configs.items():
        r_m = cfg["r_match_ohm"]
        lna_rin = cfg["lna_rin_ohm"]
        v_src_pk = cfg["v_tx_amp_pk_V"]

        c1_f, c2_f = design_switch_compensated_match(
            L_COIL_H,
            Q_COIL,
            F0_HZ,
            r_m,
            c_sw_probe_node + c_sw_lna_node,
            r_on_rx,
        )

        tp_rx = build_adgs5412_rx_two_port(
            F0_HZ,
            c1_f,
            c2_f,
            r_on_rx_ohm=r_on_rx,
            c_probe_node_shunt_f=c_sw_probe_node,
            c_lna_node_shunt_f=c_sw_lna_node,
            reference_impedance_ohm=r_m,
        )
        lna_model = LNAInputModel(
            input_resistance_ohm=lna_rin,
            input_capacitance_f=2.0e-12,
            voltage_noise_density_v_per_sqrt_hz=1.0e-9,
            current_noise_density_a_per_sqrt_hz=2.0e-12,
            voltage_gain_v_per_v=400.0 * t2_v_transfer,
            output_noise_density_v_per_sqrt_hz=ad3_adc_noise,
        )
        net = ActiveReceiverNetwork(
            frequency_hz=F0_HZ,
            coil_impedance_ohm=z_coil_mat,
            lna_input_models=lna_model,
            front_end_two_ports=tp_rx,
            temperature_k=TEMP_K,
            noise_bandwidth_hz=rx_bw_hz,
        )
        sol = net.solve(np.array([[v_emf_rms]], dtype=np.complex128))

        # TX performance with +/-12V TX Amplifier (`THS3092` / `ADA4870`)
        i_tx_pk = v_src_pk / r_m
        i_per_switch_pk = 0.5 * i_tx_pk  # Split equally across SW1 and SW2
        p_in_pk = 0.5 * (i_tx_pk**2) * r_m
        p_sw_loss = 0.5 * (i_tx_pk**2) * r_on_tx
        p_coil_pk = max(p_in_pk - p_sw_loss, 1e-6)
        i_coil_pk = np.sqrt(2.0 * p_coil_pk / R_COIL_OHM)
        b1_lin_t = B1_PER_A_T * i_coil_pk
        t90_achieved_us = (np.pi / (GAMMA_1H_RAD_S_T * b1_lin_t)) * 1e6

        # Sweep RX voltage gain vs frequency
        rx_gain_sweep = []
        rx_gain_uncomp_sweep = []
        for f_pt in freqs_sweep:
            w_pt = 2.0 * np.pi * f_pt
            z_c_pt = np.array([[R_COIL_OHM + 1j * w_pt * L_COIL_H]], dtype=np.complex128)
            tp_pt = build_adgs5412_rx_two_port(
                float(f_pt),
                c1_f,
                c2_f,
                r_on_rx_ohm=r_on_rx,
                c_probe_node_shunt_f=c_sw_probe_node,
                c_lna_node_shunt_f=c_sw_lna_node,
                reference_impedance_ohm=r_m,
            )
            net_pt = ActiveReceiverNetwork(
                frequency_hz=float(f_pt),
                coil_impedance_ohm=z_c_pt,
                lna_input_models=lna_model,
                front_end_two_ports=tp_pt,
                temperature_k=TEMP_K,
                noise_bandwidth_hz=1.0,
            )
            rx_gain_sweep.append(float(np.abs(net_pt.transfer_matrix[0, 0])))

            if key == "Isolated_50ohm_Match_12V_TX":
                tp_un = build_adgs5412_rx_two_port(
                    float(f_pt),
                    c1_uncomp,
                    c2_uncomp,
                    r_on_rx_ohm=r_on_rx,
                    c_probe_node_shunt_f=c_sw_probe_node,
                    c_lna_node_shunt_f=c_sw_lna_node,
                    reference_impedance_ohm=50.0,
                )
                net_un = ActiveReceiverNetwork(
                    frequency_hz=float(f_pt),
                    coil_impedance_ohm=z_c_pt,
                    lna_input_models=lna_model,
                    front_end_two_ports=tp_un,
                    temperature_k=TEMP_K,
                    noise_bandwidth_hz=1.0,
                )
                rx_gain_uncomp_sweep.append(float(np.abs(net_un.transfer_matrix[0, 0])))

        v_lna_in_pk = float(np.abs(sol.input_transfer_matrix[0, 0]) * v_emf_rms * np.sqrt(2.0))
        v_adc_in_pk = float(np.abs(sol.effective_sensitivities[0, 0]) * np.sqrt(2.0))
        tot_noise_rms = float(np.sqrt(np.real(sol.noise_covariance_v2[0, 0])))
        coil_noise_rms = float(np.sqrt(np.real(sol.source_noise_covariance_v2[0, 0])))
        sw_noise_rms = float(np.sqrt(np.real(sol.front_end_noise_covariance_v2[0, 0])))
        lna_noise_rms = float(
            np.sqrt(
                np.real(
                    sol.lna_voltage_noise_covariance_v2[0, 0]
                    + sol.lna_current_noise_covariance_v2[0, 0]
                )
            )
        )
        snr_single = float(np.abs(sol.effective_sensitivities[0, 0]) / tot_noise_rms)

        out_configs[key] = {
            "label": cfg["label"],
            "R_match_ohm": r_m,
            "C1_pF": float(c1_f * 1e12),
            "C2_pF": float(c2_f * 1e12),
            "C1_uncompensated_pF": float(c1_uncomp * 1e12),
            "C2_uncompensated_pF": float(c2_uncomp * 1e12),
            "V_tx_amp_pk_V": v_src_pk,
            "I_tx_total_pk_mA": float(i_tx_pk * 1e3),
            "I_tx_per_ADGS5412_switch_pk_mA": float(i_per_switch_pk * 1e3),
            "ADGS5412_single_switch_limit_mA": 261.0,
            "P_coil_delivered_W": float(p_coil_pk),
            "P_switch_loss_W": float(p_sw_loss),
            "I_coil_pk_A": float(i_coil_pk),
            "t90_achieved_us": float(t90_achieved_us),
            "t180_achieved_us": float(2.0 * t90_achieved_us),
            "passive_step_up_V_LNA_over_V_emf": float(np.abs(sol.input_transfer_matrix[0, 0])),
            "V_LNA_in_uV_pk": float(v_lna_in_pk * 1e6),
            "V_ADC_in_mV_pk": float(v_adc_in_pk * 1e3),
            "coil_noise_ADC_nV_rtHz": float(coil_noise_rms / np.sqrt(rx_bw_hz) * 1e9),
            "switch_Ron_noise_ADC_nV_rtHz": float(sw_noise_rms / np.sqrt(rx_bw_hz) * 1e9),
            "lna_noise_ADC_nV_rtHz": float(lna_noise_rms / np.sqrt(rx_bw_hz) * 1e9),
            "total_noise_ADC_nV_rtHz": float(tot_noise_rms / np.sqrt(rx_bw_hz) * 1e9),
            "system_NF_dB": float(sol.noise_figure_db[0]),
            "single_echo_SNR_50kHz": snr_single,
            "cpmg_64_echo_SNR": float(snr_single * np.sqrt(64.0)),
            "sweep_freq_MHz": (freqs_sweep / 1e6).tolist(),
            "sweep_rx_gain": rx_gain_sweep,
            "sweep_rx_gain_uncompensated": rx_gain_uncomp_sweep,
        }

    return {
        "operating_point": {
            "B0_T": B0_T,
            "f0_MHz": F0_HZ / 1e6,
            "coil": "Coilcraft 2929SQ-331 (330 nH, Q=114.3)",
            "sample_emf_uV_pk": emf["V_emf_pk_uV"],
            "battery_supply": "+/-12 V Li-ion Pack (2x 3S 11.1-12.6 V)",
        },
        "isolation_components": {
            "tx_rx_rf_transformers": "2x Coilcraft PWB1010-1L (1:1, 0.03-250 MHz, 0.20 dB max IL, 95 uH, 300 V isolation)",
            "pwb1010_1L_simulated_IL_dB": t2_il_db,
            "spi_digital_isolator": "TI ISO7730 / ISO7741 (or Skyworks Si8641) Quad Capacitive Isolator (100 Mbps, 5000 Vrms)",
        },
        "adgs5412_at_pm12V_specs": {
            "R_ON_typ_ohm": ADGS5412_RON_12V_OHM,
            "R_ON_2ch_parallel_ohm": 0.5 * ADGS5412_RON_12V_OHM,
            "C_S_off_pF": ADGS5412_CS_OFF_F * 1e12,
            "C_D_off_pF": ADGS5412_CD_OFF_F * 1e12,
            "C_D_on_pF": ADGS5412_CD_ON_F * 1e12,
            "t_ON_ns": 460,
            "t_OFF_ns": 185,
            "t_BBM_ns": 245,
        },
        "isolation_analysis_20MHz": analyze_tx_to_rx_isolation_at_20mhz(v_tx_pk=8.5),
        "configurations": out_configs,
    }


def plot_adgs5412_analysis(res: dict, out_path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.3), dpi=160)
    cfgs = res["configurations"]
    c50 = cfgs["Isolated_50ohm_Match_12V_TX"]
    c75 = cfgs["Isolated_75ohm_Match_12V_TX"]
    c100 = cfgs["Isolated_100ohm_Match_12V_TX"]

    # Panel 1: Effect of ADGS5412 C_D(On)=57 pF on Tuning & Switch-Compensated Matching
    ax1 = axes[0]
    f_mhz = np.array(c50["sweep_freq_MHz"])
    ax1.plot(
        f_mhz,
        np.array(c50["sweep_rx_gain_uncompensated"]) / 1e3,
        color="#d95f02",
        ls="--",
        lw=2.0,
        label=f"Uncompensated 50 Ω Match (C1={c50['C1_uncompensated_pF']:.1f} pF, C2={c50['C2_uncompensated_pF']:.1f} pF)\n-> Detuned by ADGS5412 C_D(On)=57 pF!",
    )
    ax1.plot(
        f_mhz,
        np.array(c50["sweep_rx_gain"]) / 1e3,
        color="#386cb0",
        lw=2.2,
        label=f"50 Ω Switch-Compensated (C1={c50['C1_pF']:.1f} pF, C2={c50['C2_pF']:.1f} pF)\n-> Gain = 3.55 kV/V, NF = {c50['system_NF_dB']:.2f} dB, t90 = {c50['t90_achieved_us']:.1f} µs",
    )
    ax1.plot(
        f_mhz,
        np.array(c75["sweep_rx_gain"]) / 1e3,
        color="#7570b3",
        lw=2.2,
        label=f"75 Ω Switch-Compensated (C1={c75['C1_pF']:.1f} pF, C2={c75['C2_pF']:.1f} pF)\n-> Gain = 4.44 kV/V, NF = {c75['system_NF_dB']:.2f} dB, t90 = {c75['t90_achieved_us']:.1f} µs",
    )
    ax1.plot(
        f_mhz,
        np.array(c100["sweep_rx_gain"]) / 1e3,
        color="#1b9e77",
        lw=2.2,
        label=f"100 Ω Switch-Compensated (C1={c100['C1_pF']:.1f} pF, C2={c100['C2_pF']:.1f} pF)\n-> Gain = 5.09 kV/V, NF = {c100['system_NF_dB']:.2f} dB, t90 = {c100['t90_achieved_us']:.1f} µs",
    )
    ax1.axvline(res["operating_point"]["f0_MHz"], color="k", ls=":", alpha=0.6)
    ax1.set_title(
        "ADGS5412 Capacitance Compensation & RX Gain",
        fontweight="bold",
        fontsize=10.5,
    )
    ax1.set_xlabel("Frequency (MHz)")
    ax1.set_ylabel("Total RX Gain |V_ADC / V_coil,emf| (× 1000 V/V)")
    ax1.set_ylim(0, 6.6)
    ax1.grid(True, alpha=0.3)
    ax1.legend(fontsize=7.6, loc="upper left")

    # Panel 2: Performance Comparison Across 50, 75, and 100 ohm Matches on +/-12V Battery
    ax2 = axes[1]
    labels = [
        "50 Ω Match\n(8.5 V_pk TX, 85 mA/sw)\nt90 = 5.3 µs",
        "75 Ω Match\n(9.0 V_pk TX, 60 mA/sw)\nt90 = 6.0 µs",
        "100 Ω Match\n(9.5 V_pk TX, 48 mA/sw)\nt90 = 6.5 µs",
    ]
    x = np.arange(len(labels))
    width = 0.25

    snrs = [c50["single_echo_SNR_50kHz"], c75["single_echo_SNR_50kHz"], c100["single_echo_SNR_50kHz"]]
    nfs = [c50["system_NF_dB"], c75["system_NF_dB"], c100["system_NF_dB"]]
    t90s = [c50["t90_achieved_us"], c75["t90_achieved_us"], c100["t90_achieved_us"]]

    b1 = ax2.bar(x - width, snrs, width, color="#1b9e77", label="Single-Echo SNR (50 kHz BW)")
    ax2_t = ax2.twinx()
    b2 = ax2_t.bar(x, nfs, width, color="#d95f02", label="System Noise Figure (dB)")
    b3 = ax2_t.bar(x + width, t90s, width, color="#386cb0", label="90° Pulse Width t90 (µs)")

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.5)
    ax2.set_ylabel("Single-Echo Water SNR", color="#1b9e77", fontweight="bold")
    ax2_t.set_ylabel("Noise Figure (dB)  /  t90 Pulse Width (µs)", fontweight="bold")
    ax2.set_ylim(0, 330)
    ax2_t.set_ylim(0, 10)
    ax2.set_title(
        "Isolated ±12V Battery Front-End: SNR, NF & Pulse Width",
        fontweight="bold",
        fontsize=10.5,
    )
    ax2.grid(True, axis="y", alpha=0.25)

    for r in b1:
        h = r.get_height()
        ax2.text(r.get_x() + r.get_width() / 2, h + 5, f"{h:.0f}", ha="center", fontsize=8, fontweight="bold", color="#1b9e77")
    for r in b2:
        h = r.get_height()
        ax2_t.text(r.get_x() + r.get_width() / 2, h + 0.2, f"{h:.2f} dB", ha="center", fontsize=7.5, fontweight="bold", color="#d95f02")
    for r in b3:
        h = r.get_height()
        ax2_t.text(r.get_x() + r.get_width() / 2, h + 0.2, f"{h:.1f} µs", ha="center", fontsize=7.5, fontweight="bold", color="#386cb0")

    l1, lb1 = ax2.get_legend_handles_labels()
    l2, lb2 = ax2_t.get_legend_handles_labels()
    ax2_t.legend(l1 + l2, lb1 + lb2, fontsize=8, loc="upper right")

    fig.suptitle(
        "Galvanically Isolated ±12V Li-Ion Front-End (Coilcraft PWB1010-1L + ISO7730 + THS3092 + ADGS5412)",
        fontsize=11.5,
        fontweight="bold",
        y=0.99,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = evaluate_isolated_adgs5412_frontend()
    json_path = out_dir / "adgs5412_frontend_analysis.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    plot_path = out_dir / "adgs5412_frontend_analysis.png"
    plot_adgs5412_analysis(res, plot_path)

    print(f"Saved {json_path} and {plot_path}")
    iso = res["isolation_analysis_20MHz"]
    print(
        f"\n--- ADGS5412 TX-to-LNA Isolation at 20.17 MHz (V_TX = {iso['V_tx_pk_V']:.1f} V_pk) ---\n"
        f"  Single SPST switch (SW3 open) into 470 ohm LNA: Isolation = {iso['single_switch_470ohm_isolation_dB']:.1f} dB "
        f"(V_leak = {iso['single_switch_470ohm_V_lna_mV_pk']:.1f} mV_pk)\n"
        f"  Series-Shunt Tee (SW3 open + SW4 closed to GND): Isolation = {iso['series_shunt_SW3_SW4_isolation_dB']:.1f} dB "
        f"(V_leak = {iso['series_shunt_SW3_SW4_V_lna_mV_pk']:.1f} mV_pk)"
    )
    for k, v in res["configurations"].items():
        lbl_ascii = v["label"].replace("\u03a9", "ohm")
        print(
            f"\n[{k}] {lbl_ascii}\n"
            f"  Switch-Compensated Match: C1 = {v['C1_pF']:.2f} pF, C2 = {v['C2_pF']:.2f} pF\n"
            f"  TX (+/-12V Amp): V_tx = {v['V_tx_amp_pk_V']:.1f} V_pk, I_tot = {v['I_tx_total_pk_mA']:.1f} mA_pk "
            f"({v['I_tx_per_ADGS5412_switch_pk_mA']:.1f} mA_pk per switch vs 261 mA rating)\n"
            f"  Delivered P_coil = {v['P_coil_delivered_W']:.3f} W (Switch loss = {v['P_switch_loss_W']:.3f} W) "
            f"-> t90 = {v['t90_achieved_us']:.1f} us, t180 = {v['t180_achieved_us']:.1f} us\n"
            f"  RX (incl. PWB1010-1L): V_LNA_in = {v['V_LNA_in_uV_pk']:.1f} uV_pk, V_ADC_in = {v['V_ADC_in_mV_pk']:.2f} mV_pk\n"
            f"  System NF = {v['system_NF_dB']:.2f} dB | Single-Echo SNR = {v['single_echo_SNR_50kHz']:.1f} "
            f"(64-Echo CPMG SNR = {v['cpmg_64_echo_SNR']:.0f})"
        )
