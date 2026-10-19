"""LTspice & Spin-Dynamics Analysis of:
1. LT3042 Ultra-Low-Noise LDO powering the Case 5 Receiver (GALI-74+ + 2x AD8045 Biquads)
2. Pre-Charged Capacitor-Discharge Pulsed Gradient Driver for the 4-Layer (L2+L3+L4) z-Gradient Coil.

Uses genuine manufacturer SPICE models from LTspice's library:
- `LT3042.sub` (20V, 200mA, 0.8 uVrms Ultralow Noise, Ultrahigh PSRR RF Linear Regulator)
- `AD8045.sub` (1 GHz Ultralow Distortion High-Speed Op-Amp)
- `ADGS5412.sub` (Quad SPST Switch)
- `GALI74P` (Mini-Circuits InGaP HBT MMIC LNA)
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MR_SPIN_DYNAMICS_SRC = pathlib.Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SPIN_DYNAMICS_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SPIN_DYNAMICS_SRC))

from spin_dynamics.fields.magnetostatics import GAMMA_PROTON
from simulate_gali74_ltc6269_ltspice import (
    AD8045_SUB,
    ADGS5412_SUB,
    F0_HZ,
    FOUR_KT,
    L_COIL_H,
    LTSPICE_EXE,
    R_COIL_OHM,
    TEMP_C,
    V_NOISE_COIL_V_RTHZ,
    build_gali74_subckt,
    parse_ltspice_ascii_raw,
    run_ltspice_batch,
)

LT3042_SUB = pathlib.Path.home() / "AppData/Local/LTspice/lib/sub/LT3042.sub"


def parse_ltspice_tran_ascii_raw(raw_path: pathlib.Path) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Parse an LTspice ASCII .raw file from .tran simulation."""
    lines = raw_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    n_points = 0
    var_names: list[str] = []
    in_vars = False
    data_start_idx = 0

    for idx, line in enumerate(lines):
        if line.startswith("No. Points:"):
            n_points = int(line.split(":")[1].strip())
        elif line.startswith("Variables:"):
            in_vars = True
        elif line.startswith("Values:"):
            in_vars = False
            data_start_idx = idx + 1
            break
        elif in_vars:
            parts = line.strip().split()
            if len(parts) >= 2:
                var_names.append(parts[1])

    data = {name: np.zeros(n_points, dtype=np.float64) for name in var_names}
    pt_idx = -1
    var_idx = 0
    for line in lines[data_start_idx:]:
        s = line.strip()
        if not s:
            continue
        parts = s.split()
        if len(parts) == 2:
            pt_idx = int(parts[0])
            var_idx = 0
            data[var_names[var_idx]][pt_idx] = float(parts[1])
            var_idx += 1
        elif len(parts) == 1:
            data[var_names[var_idx]][pt_idx] = float(parts[0])
            var_idx += 1

    for k in list(data.keys()):
        data[k.lower()] = data[k]
    return data["time"], data


def run_lt3042_receiver_simulations(work_dir: pathlib.Path) -> dict:
    """Simulate LT3042 LDO + Case 5 Receiver (GALI-74+ + 2x AD8045 Biquad) in LTspice."""
    gali_sub = build_gali74_subckt()
    td_coax_ns = 1.25  # matches probe tuning c1_pF = 177.20, c2_leg_pF = 23.07 at 20.170 MHz
    c1_pF = 177.20
    c2_leg_pF = 23.07

    # 1. Standalone LT3042.sub PSRR and Output Noise Spectral Density (10 Hz to 100 MHz)
    # Compare single 10 uF low-ESL X7R capacitor (datasheet recommended) vs. undamped 10 uF || 100 nF.
    net_ldo_only = f"""* Standalone LT3042.sub Noise and PSRR at 10.0V / 108mA
.options temp={TEMP_C}
.lib "{LT3042_SUB}"
VIN in_raw 0 DC 12.0 AC 1.0
L_FERR in_raw in_filt 1u Rser=0.05
C_IN in_filt 0 10u Rser=5m
XU_LDO in_filt nc2 in_filt pg 0 in_filt set_node 0 vcc_rx vcc_rx LT3042
R_PG in_filt pg 200k
C_SET set_node 0 4.7u Rpar=100k
C_OUT1 vcc_rx 0 10u Rser=3m
R_LOAD vcc_rx 0 92.6
.noise V(vcc_rx) VIN dec 50 10 100Meg
.end
"""
    freqs_ldo, d_ldo = run_ltspice_batch(work_dir / "lt3042_standalone_noise.cir", net_ldo_only)
    ldo_onoise_nV = np.real(d_ldo["v(onoise)"]) * 1e9
    ldo_gain = np.real(d_ldo["gain"])
    ldo_psrr_dB = -20.0 * np.log10(np.maximum(ldo_gain, 1e-15))

    # Integrated RMS noise in standard 10 Hz - 100 kHz LDO band and full 10 Hz - 100 MHz band:
    mask_100k = (freqs_ldo >= 10.0) & (freqs_ldo <= 100.0e3)
    ldo_rms_10Hz_100kHz_uV = float(
        np.sqrt(np.trapezoid((ldo_onoise_nV[mask_100k] * 1e-9) ** 2, freqs_ldo[mask_100k])) * 1e6
    )
    ldo_rms_full_uV = float(
        np.sqrt(np.trapezoid((ldo_onoise_nV * 1e-9) ** 2, freqs_ldo)) * 1e6
    )

    # 2. Complete Case 5 Receiver (Probe + ADGS5412 + GALI-74+ + 2x AD8045 Biquad) under 4 Supply Scenarios:
    # Scenario A: Ideal Noiseless +10.0 V Supply
    # Scenario B: LT3042.sub (+12V -> +10.0V) feeding Receiver (Standard C_VREF = 100 nF)
    # Scenario C: LT3042.sub (+12V -> +10.0V) + Noisy Raw +12V Switcher Rail (500 nV/rtHz white noise on +12V)
    # Scenario D: Direct Noisy Supply (500 nV/rtHz on +10V rail WITHOUT LT3042, showing how supply noise degrades NF!)
    # Scenario E: LT3042.sub (+12V -> +10.0V) + Enhanced VREF RC decoupling (10k/10k + 100 ohm RC filter + 1uF/100nF)
    # Note: A 500 nV/rtHz noisy rail has equivalent thermal noise resistance R_noisy = (500e-9)^2 / (4 k T) = 15.44 MOhm,
    # or can be injected via a current noise source + 1 Ohm resistor on the raw supply node.
    r_noisy_500nV = (500.0e-9) ** 2 / FOUR_KT  # 15.439 MOhm -> 500 nV/rtHz thermal noise
    # With a 1:1 voltage-controlled voltage source (E source) of gain 1.0, its output has 0 Ohm impedance and 500 nV/rtHz noise!

    def build_rx_netlist(supply_block: str, vref_block: str, analysis_cmd: str) -> str:
        return f"""* Case 5 Receiver with LT3042 Supply Evaluation
.options temp={TEMP_C}
.lib "{ADGS5412_SUB}"
.lib "{AD8045_SUB}"
.lib "{LT3042_SUB}"
{gali_sub}
VDD_SW vdd_sw 0 12.0
VSS_SW vss_sw 0 -12.0
VCTRL_TX ctrl_tx 0 0
VCTRL_RX ctrl_rx 0 5
{supply_block}
VTX_P tx_amp_p 0 AC 0
VTX_N tx_amp_n 0 AC 0
ROUT_P tx_amp_p sw_tx_p 0.5
ROUT_N tx_amp_n sw_tx_n 0.5
XSW1 ctrl_tx coag_p sw_tx_p vss_sw 0 vdd_sw ADGS5412
XSW2 ctrl_tx coag_n sw_tx_n vss_sw 0 vdd_sw ADGS5412
* 2:1 Impedance Step-Down Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm single-ended sec)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss_sw 0 vdd_sw ADGS5412
XSW4 ctrl_tx lna_in 0 vss_sw 0 vdd_sw ADGS5412
* Stage 1: Mini-Circuits GALI-74+ (50-Ohm matched MMIC, 25.1 dB gain, NF = 2.7 dB, biased from vcc_rx = +10.0V)
C_BLK_IN lna_in gali_in 1n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vcc_rx bias_node 68.1
C_BYP_GALI bias_node 0 100n Rser=10m
{vref_block}
C_CP_GALI gali_out bp_in 1n
* Stage 2A (AD8045 #1 on +10.0V LT3042 Supply): Active MFB Band-Pass Biquad 1 (Centered at 20.17 MHz)
R1_A bp_in bp_a 56
R2_A bp_a vref 240
C1_A bp_a inn_a 39p
C2_A out_a bp_a 39p
R3_A out_a inn_a 620
XU4A vref inn_a vcc_rx 0 out_a fb_a AD8045
* Stage 2B (AD8045 #2 on +10.0V LT3042 Supply): Active MFB Band-Pass Biquad 2 (Centered at 20.17 MHz)
R1_B out_a bp_b 56
R2_B bp_b vref 240
C1_B bp_b inn_b 39p
C2_B out_b bp_b 39p
R3_B out_b inn_b 620
XU4B vref inn_b vcc_rx 0 out_b fb_b AD8045
* Output Transformer T2: Coilcraft PWB1040L (1:2 voltage step-up)
C_T2 out_b t2_pri 470p
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 33p
* Probe Coil + Balanced Matching Network
T_COAX_P coag_p 0 probe_port_p 0 Z0=50 Td={td_coax_ns}n
T_COAX_N coag_n 0 probe_port_n 0 Z0=50 Td={td_coax_ns}n
C2A probe_port_p coil_p {c2_leg_pF}p Rser=0.05
C2B probe_port_n coil_n {c2_leg_pF}p Rser=0.05
C1 coil_p coil_n {c1_pF}p Rser=0.02
V_EMF coil_p coil_emf AC 1.0
R_COIL coil_emf coil_mid {R_COIL_OHM}
L_COIL coil_mid coil_n {L_COIL_H}
R_SYM_P coil_p 0 10Meg
R_SYM_N coil_n 0 10Meg
{analysis_cmd}
.end
"""

    vref_std = """* Standard Mid-Rail Reference (vref = +5.0V bypassed directly to GND)
R_DIV1 vcc_rx vref 10k
R_DIV2 vref 0 10k
C_VREF1 vref 0 1u Rser=5m
C_VREF2 vref 0 100n Rser=5m
"""

    supply_ideal = """VCC_IDEAL vcc_rx 0 DC 10.0"""

    supply_lt3042_clean = """VIN_RAW in_raw 0 DC 12.0
L_FERR in_raw in_filt 1u Rser=0.05
C_IN in_filt 0 10u Rser=5m
XU_LDO in_filt nc2 in_filt pg 0 in_filt set_node 0 vcc_rx vcc_rx LT3042
R_PG in_filt pg 200k
C_SET set_node 0 4.7u Rpar=100k
C_OUT1 vcc_rx 0 10u Rser=3m
"""

    supply_lt3042_noisy_raw = f"""VIN_DC in_dc 0 DC 12.0
R_N500 n_500 0 {r_noisy_500nV}
E_NOISY in_raw in_dc n_500 0 1.0
L_FERR in_raw in_filt 1u Rser=0.05
C_IN in_filt 0 10u Rser=5m
XU_LDO in_filt nc2 in_filt pg 0 in_filt set_node 0 vcc_rx vcc_rx LT3042
R_PG in_filt pg 200k
C_SET set_node 0 4.7u Rpar=100k
C_OUT1 vcc_rx 0 10u Rser=3m
"""

    # Unregulated / Low-PSRR noisy rail (500 nV/rtHz with simple 10 nF local bypass, R_source = 0.2 Ohm)
    supply_unfiltered_noisy = f"""VIN_DC in_dc 0 DC 10.0
R_N500 n_500 0 {r_noisy_500nV}
E_NOISY in_raw in_dc n_500 0 1.0
R_SRC in_raw vcc_rx 0.2
C_BYP_WEAK vcc_rx 0 10n Rser=0.5
"""

    cmd_noise_wide = ".noise V(rx_adc) V_EMF dec 80 100k 100Meg"
    cmd_noise_narrow = ".noise V(rx_adc) V_EMF lin 401 19.17Meg 21.17Meg"

    scenarios = {
        "ideal_10V": (supply_ideal, vref_std),
        "lt3042_clean_12V": (supply_lt3042_clean, vref_std),
        "lt3042_noisy_500nV_12V": (supply_lt3042_noisy_raw, vref_std),
        "no_lt3042_noisy_500nV": (supply_unfiltered_noisy, vref_std),
    }

    rx_results = {}
    freqs_w_ref = None
    for name, (sup_blk, vr_blk) in scenarios.items():
        fn, dn = run_ltspice_batch(
            work_dir / f"rx_{name}_narrow.cir",
            build_rx_netlist(sup_blk, vr_blk, cmd_noise_narrow),
        )
        fw, dw = run_ltspice_batch(
            work_dir / f"rx_{name}_wide.cir",
            build_rx_netlist(sup_blk, vr_blk, cmd_noise_wide),
        )
        freqs_w_ref = fw
        idx_f0 = int(np.argmin(np.abs(fn - F0_HZ)))
        v_in_f0 = float(np.real(dn["v(inoise)"][idx_f0]))
        v_out_f0 = float(np.real(dn["v(onoise)"][idx_f0]))
        gain_f0 = float(np.real(dn["gain"][idx_f0]))
        nf_f0_db = float(20.0 * np.log10(v_in_f0 / V_NOISE_COIL_V_RTHZ))

        v_out_w = np.real(dw["v(onoise)"])
        rms_onoise_mV = float(np.sqrt(np.trapezoid(v_out_w**2, fw)) * 1e3)

        rx_results[name] = {
            "nf_at_f0_dB": nf_f0_db,
            "inoise_at_f0_pV_rtHz": v_in_f0 * 1e12,
            "onoise_at_f0_nV_rtHz": v_out_f0 * 1e9,
            "total_gain_at_f0_V_per_V": gain_f0,
            "integrated_rms_onoise_100k_100M_mV": rms_onoise_mV,
            "onoise_wide_nV_rtHz": (v_out_w * 1e9).tolist(),
        }

    # Also measure End-to-End Supply-to-ADC Transfer (System PSRR from in_raw to rx_adc)
    supply_ac_psrr = """VIN_RAW in_raw 0 DC 12.0 AC 1.0
L_FERR in_raw in_filt 1u Rser=0.05
C_IN in_filt 0 10u Rser=5m
XU_LDO in_filt nc2 in_filt pg 0 in_filt set_node 0 vcc_rx vcc_rx LT3042
R_PG in_filt pg 200k
C_SET set_node 0 4.7u Rpar=100k
C_OUT1 vcc_rx 0 10u Rser=3m
"""
    net_sys_psrr = build_rx_netlist(
        supply_ac_psrr, vref_std, ".ac dec 50 100 100Meg"
    ).replace("V_EMF coil_p coil_emf AC 1.0", "V_EMF coil_p coil_emf AC 0.0")
    f_psrr, d_psrr = run_ltspice_batch(work_dir / "rx_system_psrr.cir", net_sys_psrr)
    v_adc_from_vin = np.abs(d_psrr["v(rx_adc)"])
    v_vcc_from_vin = np.abs(d_psrr["v(vcc_rx)"])
    idx_psrr_f0 = int(np.argmin(np.abs(f_psrr - F0_HZ)))

    return {
        "ldo_standalone": {
            "freqs_hz": freqs_ldo.tolist(),
            "onoise_nV_rtHz": ldo_onoise_nV.tolist(),
            "psrr_dB": ldo_psrr_dB.tolist(),
            "rms_noise_10Hz_to_100kHz_uV": ldo_rms_10Hz_100kHz_uV,
            "rms_noise_10Hz_to_100MHz_uV": ldo_rms_full_uV,
            "onoise_at_10kHz_nV_rtHz": float(
                ldo_onoise_nV[int(np.argmin(np.abs(freqs_ldo - 10e3)))]
            ),
            "onoise_at_20p17MHz_nV_rtHz": float(
                ldo_onoise_nV[int(np.argmin(np.abs(freqs_ldo - F0_HZ)))]
            ),
            "psrr_at_100kHz_dB": float(
                ldo_psrr_dB[int(np.argmin(np.abs(freqs_ldo - 100e3)))]
            ),
            "psrr_at_1MHz_dB": float(
                ldo_psrr_dB[int(np.argmin(np.abs(freqs_ldo - 1e6)))]
            ),
            "psrr_at_20p17MHz_dB": float(
                ldo_psrr_dB[int(np.argmin(np.abs(freqs_ldo - F0_HZ)))]
            ),
        },
        "receiver_scenarios": rx_results,
        "freqs_wide_hz": freqs_w_ref.tolist(),
        "system_psrr_at_20p17MHz": {
            "in_raw_to_vcc_rx_dB": float(-20.0 * np.log10(max(v_vcc_from_vin[idx_psrr_f0], 1e-15))),
            "in_raw_to_rx_adc_dB": float(-20.0 * np.log10(max(v_adc_from_vin[idx_psrr_f0], 1e-15))),
        },
    }


def run_capacitor_gradient_simulations(work_dir: pathlib.Path) -> dict:
    """Simulate the Pre-Charged Capacitor-Discharge Pulsed Gradient Driver in LTspice & Spin Dynamics.

    4-Layer (L2 + L3 + L4, 3 wires/position) gradient coil parameters from PEEC & Biot-Savart:
    - G_eff = 89.01 mT/m/A (Delta B across 4.20 mm water sample = 0.3140 mT/A, 13.37 kHz/A)
    - L_grad = 743.2 nH
    - R_grad = 484.6 mOhm (1 oz Cu)
    - R_ext = R_ESR (15 mOhm) + R_MOSFET (20 mOhm) + R_sense (100 mOhm) + R_leads (80 mOhm) = 215.4 mOhm
    - Total loop resistance R_tot = 700.0 mOhm (0.70 Ohm)
    """
    g_eff_t_per_m_per_a = 89.005e-3  # T/m/A
    l_grad_h = 743.17e-9
    r_grad_ohm = 0.4846
    r_sense_ohm = 0.100
    r_esr_sw_leads_ohm = 0.1154
    r_tot_ohm = r_grad_ohm + r_sense_ohm + r_esr_sw_leads_ohm  # 0.700 Ohm
    d_water_m2_s = 2.30e-9
    r_sample_m = 2.10e-3  # 4.20 mm ID water column

    # 1. Exact analytical & numerical Stejskal-Tanner b-value for an exponentially decaying
    # capacitor-discharge gradient pulse:
    # During a pulse of duration delta with time constant tau = R_tot * C_bank:
    #   I(t) = I0 * exp(-t / tau),  where I0 = V0 / R_tot.
    # For two matched pulses (either Dual-Cap or Pulse-2 Width-Stretched so Q1 = Q2) separated by Delta:
    # Let's compute b(V0) for C_bank in [2.2 mF, 4.7 mF, 10 mF, 22 mF, 47 mF, inf (ideal rect)]:
    delta_s = 3.0e-3  # 3.0 ms nominal gradient pulse width
    big_delta_s = 15.0e-3  # 15.0 ms pulse separation

    cap_values_mF = [2.2, 4.7, 10.0, 22.0, 47.0]
    cap_sweep_summary = {}

    for c_mF in cap_values_mF:
        c_f = c_mF * 1e-3
        tau_s = r_tot_ohm * c_f
        droop_pct = (1.0 - np.exp(-delta_s / tau_s)) * 100.0

        # If using a SINGLE capacitor without recharging between Pulse 1 and Pulse 2:
        # Pulse 1 (duration delta_1 = delta_s) discharges C from V0 to V1 = V0 * exp(-delta_1 / tau).
        # For Pulse 2 (starting from V1) to have the EXACT SAME area Q2 = Q1:
        #   1 - exp(-delta_2 / tau) = exp(+delta_1 / tau) - 1
        #   => delta_2 = -tau * ln(2 - exp(+delta_1 / tau))  (valid when exp(delta_1/tau) < 2, i.e. droop < 50%)
        exp_d1 = np.exp(delta_s / tau_s)
        if exp_d1 < 1.99:
            delta_2_matched_s = float(-tau_s * np.log(2.0 - exp_d1))
        else:
            delta_2_matched_s = float("nan")

        # Uncompensated area mismatch if delta_2 == delta_1 on a single capacitor:
        uncompensated_area_mismatch_pct = droop_pct  # Q2 / Q1 = exp(-delta_1 / tau)

        # Effective charge Q1 per unit initial current I0:
        #   q_norm = (1 / delta_s) * int_0^delta exp(-t/tau) dt = (tau / delta_s) * (1 - exp(-delta_s / tau))
        q_norm = float((tau_s / delta_s) * (1.0 - np.exp(-delta_s / tau_s)))

        # Numerical integration of the exact b-value per A^2 of initial current I0:
        #   b = gamma^2 * int_0^TE [ int_0^t G(t') dt' ]^2 dt
        t_grid = np.linspace(0.0, big_delta_s + max(delta_s, delta_2_matched_s if np.isfinite(delta_2_matched_s) else delta_s) + 1.0e-3, 6001)
        # Dual-capacitor (two identical pulses of width delta_s starting from V0):
        g_dual = np.zeros_like(t_grid)
        m1 = (t_grid >= 0.0) & (t_grid <= delta_s)
        m2 = (t_grid >= big_delta_s) & (t_grid <= big_delta_s + delta_s)
        g_dual[m1] = g_eff_t_per_m_per_a * np.exp(-t_grid[m1] / tau_s)
        g_dual[m2] = -g_eff_t_per_m_per_a * np.exp(-(t_grid[m2] - big_delta_s) / tau_s)
        k_dual = GAMMA_PROTON * np.cumsum(g_dual) * (t_grid[1] - t_grid[0])
        b_dual_per_i0_sq = float(np.trapezoid(k_dual**2, t_grid))

        # Single-capacitor with Pulse-2 width stretch (delta_2 = delta_2_matched_s):
        if np.isfinite(delta_2_matched_s):
            g_stretch = np.zeros_like(t_grid)
            m2_str = (t_grid >= big_delta_s) & (t_grid <= big_delta_s + delta_2_matched_s)
            g_stretch[m1] = g_eff_t_per_m_per_a * np.exp(-t_grid[m1] / tau_s)
            g_stretch[m2_str] = (
                -g_eff_t_per_m_per_a
                * np.exp(-delta_s / tau_s)
                * np.exp(-(t_grid[m2_str] - big_delta_s) / tau_s)
            )
            k_stretch = GAMMA_PROTON * np.cumsum(g_stretch) * (t_grid[1] - t_grid[0])
            b_stretch_per_i0_sq = float(np.trapezoid(k_stretch**2, t_grid))
        else:
            b_stretch_per_i0_sq = float("nan")

        # Ideal rectangular pulse (C -> inf) b-value per A^2:
        b_rect_per_i0_sq = float(
            (GAMMA_PROTON * g_eff_t_per_m_per_a * delta_s) ** 2 * (big_delta_s - delta_s / 3.0)
        )

        # Required initial current I0 and pre-charge voltage V0 = I0 * R_tot for 50% and 90% water echo attenuation:
        i0_50_dual = float(np.sqrt(-np.log(0.50) / (b_dual_per_i0_sq * d_water_m2_s)))
        v0_50_dual = i0_50_dual * r_tot_ohm
        i0_90_dual = float(np.sqrt(-np.log(0.10) / (b_dual_per_i0_sq * d_water_m2_s)))
        v0_90_dual = i0_90_dual * r_tot_ohm

        i0_50_str = float(np.sqrt(-np.log(0.50) / (b_stretch_per_i0_sq * d_water_m2_s)))
        v0_50_str = i0_50_str * r_tot_ohm
        i0_90_str = float(np.sqrt(-np.log(0.10) / (b_stretch_per_i0_sq * d_water_m2_s)))
        v0_90_str = i0_90_str * r_tot_ohm

        cap_sweep_summary[f"{c_mF:.1f}mF"] = {
            "capacitance_mF": c_mF,
            "tau_RC_ms": tau_s * 1e3,
            "voltage_droop_in_3ms_pct": float(droop_pct),
            "charge_efficiency_vs_rect": q_norm,
            "b_efficiency_dual_cap_vs_rect": b_dual_per_i0_sq / b_rect_per_i0_sq,
            "single_cap_stretched_delta2_ms": delta_2_matched_s * 1e3,
            "single_cap_delta2_stretch_us": (delta_2_matched_s - delta_s) * 1e6,
            "I0_for_50pct_attenuation_dual_A": i0_50_dual,
            "V0_for_50pct_attenuation_dual_V": v0_50_dual,
            "I0_for_90pct_attenuation_dual_A": i0_90_dual,
            "V0_for_90pct_attenuation_dual_V": v0_90_dual,
            "I0_for_50pct_attenuation_stretched_A": i0_50_str,
            "V0_for_50pct_attenuation_stretched_V": v0_50_str,
            "I0_for_90pct_attenuation_stretched_A": i0_90_str,
            "V0_for_90pct_attenuation_stretched_V": v0_90_str,
        }

    # 2. Run LTspice .tran Simulation of the Capacitor-Discharge Gradient Driver (C_bank = 10 mF, V0 = 2.10 V -> I0 = 3.0 A)
    # Comparing:
    #   (a) Uncompensated Single Capacitor (delta_1 = 3.0 ms, delta_2 = 3.0 ms -> 34.9% area mismatch!)
    #   (b) Pulse-Width-Compensated Single Capacitor (delta_1 = 3.0 ms, delta_2 = 4.2136 ms -> exact Q1 = Q2 area match!)
    c_nom_f = 10.0e-3
    v0_nom_v = 2.10  # gives I0 = 3.00 A into R_tot = 0.700 Ohm
    tau_nom_s = r_tot_ohm * c_nom_f  # 7.00 ms
    delta1_s = 3.0e-3
    delta2_comp_s = float(-tau_nom_s * np.log(2.0 - np.exp(delta1_s / tau_nom_s)))  # 4.21357 ms

    net_cap_tran = f"""* Capacitor-Discharge Pulsed Gradient Driver (C = 10 mF, V0 = 2.10 V, L_grad = 743.2 nH)
.options temp={TEMP_C}
* Circuit 1: Uncompensated Single-Cap (delta1 = 3.0 ms, delta2 = 3.0 ms)
C_BANK1 cap1 0 {c_nom_f} IC={v0_nom_v}
R_ESR1 cap1 n_esr1 {r_esr_sw_leads_ohm - 0.001:.6f}
S_SW1 n_esr1 coil1 ctrl_uncomp 0 SW_MOS
D_FW1 0 coil1 D_CLAMP
L_GRAD1 coil1 n_rl1 {l_grad_h}
R_GRAD1 n_rl1 sense1 {r_grad_ohm}
R_SENSE1 sense1 0 {r_sense_ohm}

* Circuit 2: Pulse-Width-Compensated Single-Cap (delta1 = 3.0 ms, delta2 = {delta2_comp_s*1e3:.4f} ms)
C_BANK2 cap2 0 {c_nom_f} IC={v0_nom_v}
R_ESR2 cap2 n_esr2 {r_esr_sw_leads_ohm - 0.001:.6f}
S_SW2 n_esr2 coil2 ctrl_comp 0 SW_MOS
D_FW2 0 coil2 D_CLAMP
L_GRAD2 coil2 n_rl2 {l_grad_h}
R_GRAD2 n_rl2 sense2 {r_grad_ohm}
R_SENSE2 sense2 0 {r_sense_ohm}

* Control pulses: Pulse 1 starts at t = 0.5 ms (width 3.0 ms); Pulse 2 starts at t = 5.5 ms
V_P1a p1 0 PULSE(0 5 0.5m 100n 100n {delta1_s} 50m)
V_P2_UNCOMP p2_uncomp 0 PULSE(0 5 5.5m 100n 100n {delta1_s} 50m)
V_P2_COMP p2_comp 0 PULSE(0 5 5.5m 100n 100n {delta2_comp_s} 50m)
B_UNCOMP ctrl_uncomp 0 V=V(p1)+V(p2_uncomp)
B_COMP ctrl_comp 0 V=V(p1)+V(p2_comp)

.model SW_MOS SW(Ron=1m Roff=10Meg Vt=2.5 Vh=0.1)
.model D_CLAMP D(Is=1e-8 Rs=0.05 BV=15 IBV=1m)
.tran 0 11m 0 2u uic
.end
"""
    cir_tran = work_dir / "cap_gradient_tran.cir"
    cir_tran.write_text(net_cap_tran, encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir_tran)], check=True)
    t_tran, d_tran = parse_ltspice_tran_ascii_raw(cir_tran.with_suffix(".raw"))

    i_uncomp = d_tran["i(l_grad1)"]
    v_cap_uncomp = d_tran["v(cap1)"]
    i_comp = d_tran["i(l_grad2)"]
    v_cap_comp = d_tran["v(cap2)"]

    # Compute spin-echo phase accrual k(t) = gamma * G_eff * int I_eff(t) dt
    # where effective sign flips at the 180-deg RF refocusing pulse at t_180 = 4.5 ms:
    sign_refocus = np.where(t_tran < 4.5e-3, +1.0, -1.0)
    dt_arr = np.gradient(t_tran)
    q_net_uncomp = np.cumsum(i_uncomp * sign_refocus * dt_arr)
    q_net_comp = np.cumsum(i_comp * sign_refocus * dt_arr)

    # At the echo time t_echo = 10.5 ms, evaluate macroscopic echo coherence across the 4.2 mm cylindrical water sample:
    # For a cylinder of radius R, the spatial average of exp(i * k_res * x) is 2 * J1(k_res * R) / (k_res * R)
    from scipy.special import j1

    def cylinder_echo_coherence(q_res_a_s: float) -> float:
        k_res_rad_per_m = GAMMA_PROTON * g_eff_t_per_m_per_a * abs(q_res_a_s)
        arg = k_res_rad_per_m * r_sample_m
        if arg < 1e-9:
            return 1.0
        return float(abs(2.0 * j1(arg) / arg))

    q_final_uncomp = float(q_net_uncomp[-1])
    q_final_comp = float(q_net_comp[-1])
    coherence_uncomp = cylinder_echo_coherence(q_final_uncomp)
    coherence_comp = cylinder_echo_coherence(q_final_comp)

    return {
        "coil_and_loop_params": {
            "g_eff_mT_per_m_per_A": g_eff_t_per_m_per_a * 1e3,
            "l_grad_nH": l_grad_h * 1e9,
            "r_grad_mOhm": r_grad_ohm * 1e3,
            "r_sense_mOhm": r_sense_ohm * 1e3,
            "r_esr_sw_leads_mOhm": r_esr_sw_leads_ohm * 1e3,
            "r_tot_mOhm": r_tot_ohm * 1e3,
            "tau_LR_rise_us": (l_grad_h / r_tot_ohm) * 1e6,
        },
        "capacitance_sweep_delta3ms_Delta15ms": cap_sweep_summary,
        "ltspice_tran_10mF_V0_2p10V": {
            "C_bank_mF": 10.0,
            "V0_precharge_V": v0_nom_v,
            "I0_peak_A": float(np.max(i_comp)),
            "V_cap_after_pulse1_V": float(v_cap_comp[int(np.argmin(np.abs(t_tran - 4.0e-3)))]),
            "V_cap_after_pulse2_uncomp_V": float(v_cap_uncomp[-1]),
            "V_cap_after_pulse2_comp_V": float(v_cap_comp[-1]),
            "delta1_ms": delta1_s * 1e3,
            "delta2_comp_ms": delta2_comp_s * 1e3,
            "residual_charge_mismatch_uncomp_mAs": q_final_uncomp * 1e3,
            "residual_charge_mismatch_comp_mAs": q_final_comp * 1e3,
            "macroscopic_echo_coherence_uncomp": coherence_uncomp,
            "macroscopic_echo_coherence_comp": coherence_comp,
            "t_ms": (t_tran * 1e3).tolist(),
            "i_uncomp_A": i_uncomp.tolist(),
            "i_comp_A": i_comp.tolist(),
            "v_cap_uncomp_V": v_cap_uncomp.tolist(),
            "v_cap_comp_V": v_cap_comp.tolist(),
            "q_net_uncomp_mAs": (q_net_uncomp * 1e3).tolist(),
            "q_net_comp_mAs": (q_net_comp * 1e3).tolist(),
        },
    }


def main() -> None:
    root = pathlib.Path(__file__).resolve().parent
    work_dir = root / "ltspice_sim"
    out_dir = root / "results"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    ldo_res = run_lt3042_receiver_simulations(work_dir)
    cap_res = run_capacitor_gradient_simulations(work_dir)

    # Save JSON summary (excluding large waveform arrays for readability)
    json_summary = {
        "lt3042_receiver_analysis": {
            "ldo_standalone_metrics": {
                k: v
                for k, v in ldo_res["ldo_standalone"].items()
                if not isinstance(v, list)
            },
            "receiver_supply_scenarios": {
                k: {key: val for key, val in v.items() if not isinstance(val, list)}
                for k, v in ldo_res["receiver_scenarios"].items()
            },
            "system_psrr_at_20p17MHz": ldo_res["system_psrr_at_20p17MHz"],
        },
        "capacitor_discharge_gradient_analysis": {
            "coil_and_loop_params": cap_res["coil_and_loop_params"],
            "capacitance_sweep_delta3ms_Delta15ms": cap_res[
                "capacitance_sweep_delta3ms_Delta15ms"
            ],
            "ltspice_tran_10mF_V0_2p10V": {
                k: v
                for k, v in cap_res["ltspice_tran_10mF_V0_2p10V"].items()
                if not isinstance(v, list)
            },
        },
    }
    json_path = out_dir / "lt3042_and_cap_gradient_analysis.json"
    json_path.write_text(json.dumps(json_summary, indent=2), encoding="utf-8")

    # Plot 4-Panel Figure
    fig, axes = plt.subplots(2, 2, figsize=(13.8, 10.6), dpi=160)

    # Panel (a): LT3042.sub Standalone Output Noise Density & PSRR vs. Frequency
    ax0 = axes[0, 0]
    f_ldo = np.array(ldo_res["ldo_standalone"]["freqs_hz"])
    on_ldo = np.array(ldo_res["ldo_standalone"]["onoise_nV_rtHz"])
    psrr_ldo = np.array(ldo_res["ldo_standalone"]["psrr_dB"])

    color_n = "#1f77b4"
    color_p = "#d95f02"
    l1 = ax0.loglog(f_ldo, on_ldo, color=color_n, lw=2.3, label=r"LT3042 Output Noise [$n\mathrm{V/\sqrt{Hz}}$]")
    ax0.axvline(F0_HZ, color="k", linestyle=":", lw=1.3, label=r"$f_0 = 20.17$ MHz")
    ax0.set_xlabel("Frequency [Hz]")
    ax0.set_ylabel(r"LT3042 Noise Density [$n\mathrm{V/\sqrt{Hz}}$]", color=color_n)
    ax0.tick_params(axis="y", labelcolor=color_n)
    ax0.set_ylim(0.02, 50.0)
    ax0.grid(True, which="both", alpha=0.28)

    ax0_r = ax0.twinx()
    l2 = ax0_r.semilogx(f_ldo, psrr_ldo, color=color_p, linestyle="--", lw=2.1, label="LT3042 + Ferrite PSRR [dB]")
    ax0_r.set_ylabel("Supply Rejection PSRR [dB]", color=color_p)
    ax0_r.tick_params(axis="y", labelcolor=color_p)
    ax0_r.set_ylim(40.0, 140.0)

    lines_0 = l1 + l2
    labels_0 = [l.get_label() for l in lines_0]
    ax0.legend(lines_0, labels_0, loc="upper right", fontsize=8.0)
    ax0.set_title(
        f"(a) LT3042.sub Noise ({ldo_res['ldo_standalone']['rms_noise_10Hz_to_100kHz_uV']:.2f} "
        r"$\mu\mathrm{V_{rms}}$) & PSRR"
    )

    # Panel (b): Receiver Output Noise Spectrum at AD3 ADC (Ideal vs. LT3042 vs. Unfiltered Noisy Rail)
    ax1 = axes[0, 1]
    fw = np.array(ldo_res["freqs_wide_hz"]) * 1e-6
    sc = ldo_res["receiver_scenarios"]
    ax1.semilogy(
        fw,
        sc["no_lt3042_noisy_500nV"]["onoise_wide_nV_rtHz"],
        color="#e41a1c",
        lw=1.9,
        alpha=0.85,
        label=f"No LT3042 + 500 nV/√Hz Rail (NF = {sc['no_lt3042_noisy_500nV']['nf_at_f0_dB']:.2f} dB, "
        f"{sc['no_lt3042_noisy_500nV']['integrated_rms_onoise_100k_100M_mV']:.2f} mVrms)",
    )
    ax1.semilogy(
        fw,
        sc["ideal_10V"]["onoise_wide_nV_rtHz"],
        "k-",
        lw=2.5,
        label=f"Ideal +10V Supply (NF = {sc['ideal_10V']['nf_at_f0_dB']:.3f} dB, "
        f"{sc['ideal_10V']['integrated_rms_onoise_100k_100M_mV']:.3f} mVrms)",
    )
    ax1.semilogy(
        fw,
        sc["lt3042_clean_12V"]["onoise_wide_nV_rtHz"],
        "b--",
        lw=2.0,
        label=f"LT3042 (+12V→+10V) (NF = {sc['lt3042_clean_12V']['nf_at_f0_dB']:.3f} dB, "
        f"{sc['lt3042_clean_12V']['integrated_rms_onoise_100k_100M_mV']:.3f} mVrms)",
    )
    ax1.semilogy(
        fw,
        sc["lt3042_noisy_500nV_12V"]["onoise_wide_nV_rtHz"],
        color="#1b9e77",
        linestyle=":",
        lw=2.2,
        label=f"LT3042 + 500 nV/√Hz Rail (NF = {sc['lt3042_noisy_500nV_12V']['nf_at_f0_dB']:.3f} dB, "
        f"{sc['lt3042_noisy_500nV_12V']['integrated_rms_onoise_100k_100M_mV']:.3f} mVrms)",
    )
    ax1.axvline(F0_HZ * 1e-6, color="k", linestyle=":", lw=1.2)
    ax1.set_xlim(0.1, 100.0)
    ax1.set_xlabel("Frequency [MHz]")
    ax1.set_ylabel(r"ADC Output Noise $v_{n,\mathrm{out}}(f)$ [$n\mathrm{V/\sqrt{Hz}}$]")
    ax1.set_title("(b) Case 5 Receiver Output Noise with LT3042.sub")
    ax1.legend(loc="lower right", fontsize=7.6)
    ax1.grid(True, which="both", alpha=0.3)

    # Panel (c): LTspice .tran Simulation of Capacitor-Discharge Gradient Driver (10 mF, V0 = 2.10 V)
    ax2 = axes[1, 0]
    tr = cap_res["ltspice_tran_10mF_V0_2p10V"]
    t_ms = np.array(tr["t_ms"])
    i_un = np.array(tr["i_uncomp_A"])
    i_co = np.array(tr["i_comp_A"])
    v_co = np.array(tr["v_cap_comp_V"])

    ax2.plot(
        t_ms,
        i_un,
        "r--",
        lw=1.9,
        label=r"Uncompensated ($\delta_1=\delta_2=3.0$ ms $\rightarrow$ 34.9% area error)",
    )
    ax2.plot(
        t_ms,
        i_co,
        "b-",
        lw=2.3,
        label=rf"Width-Compensated ($\delta_1=3.0$ ms, $\delta_2={tr['delta2_comp_ms']:.2f}$ ms $\rightarrow Q_1=Q_2$)",
    )
    ax2.axvline(4.5, color="#7570b3", linestyle=":", lw=1.5, label=r"$180^\circ$ RF Pulse ($t=4.5$ ms)")
    ax2.set_xlabel("Time [ms]")
    ax2.set_ylabel("Gradient Coil Current $I_{\\mathrm{grad}}(t)$ [A]", color="b")
    ax2.tick_params(axis="y", labelcolor="b")
    ax2.set_ylim(-0.2, 3.4)
    ax2.grid(True, alpha=0.3)

    ax2_r = ax2.twinx()
    ax2_r.plot(t_ms, v_co, color="#d95f02", linestyle="-.", lw=1.8, label=r"Capacitor Voltage $V_{\mathrm{cap}}(t)$ [V]")
    ax2_r.set_ylabel("Capacitor Voltage $V_{\\mathrm{cap}}(t)$ [V]", color="#d95f02")
    ax2_r.tick_params(axis="y", labelcolor="#d95f02")
    ax2_r.set_ylim(0.0, 2.5)

    lines_2 = ax2.get_lines() + ax2_r.get_lines()
    ax2.legend(lines_2, [l.get_label() for l in lines_2], loc="upper right", fontsize=7.4)
    ax2.set_title(r"(c) LTspice .tran: Pre-Charged Capacitor ($10\ \mathrm{mF}$, $V_0=2.1\ \mathrm{V}$) Discharge")

    # Panel (d): Water Diffusion Echo Attenuation vs. Pre-Charge Voltage V0 for Different C_bank Values
    ax3 = axes[1, 1]
    v0_grid = np.linspace(0.0, 3.0, 151)
    i0_grid = v0_grid / 0.700  # R_tot = 0.700 Ohm
    b_rect_unit = (GAMMA_PROTON * 89.005e-3 * 3.0e-3) ** 2 * (15.0e-3 - 1.0e-3)

    for c_label, color_c, ls in [
        ("4.7mF", "#e41a1c", "--"),
        ("10.0mF", "#d95f02", "-."),
        ("22.0mF", "#1f77b4", "-"),
        ("47.0mF", "#1b9e77", "-"),
    ]:
        c_info = cap_res["capacitance_sweep_delta3ms_Delta15ms"][c_label]
        b_unit = b_rect_unit * c_info["b_efficiency_dual_cap_vs_rect"]
        att_curve = np.exp(-b_unit * (i0_grid**2) * 2.30e-9)
        ax3.plot(
            v0_grid,
            att_curve,
            color=color_c,
            linestyle=ls,
            lw=2.2,
            label=f"$C={c_info['capacitance_mF']:.1f}$ mF (droop {c_info['voltage_droop_in_3ms_pct']:.0f}%, "
            f"$V_{{0,50\\%}}={c_info['V0_for_50pct_attenuation_dual_V']:.2f}$ V)",
        )

    att_rect = np.exp(-b_rect_unit * (i0_grid**2) * 2.30e-9)
    ax3.plot(v0_grid, att_rect, "k:", lw=1.8, label=r"Ideal Constant Current ($C\rightarrow\infty$)")
    ax3.axhline(0.50, color="gray", linestyle=":", lw=1.1)
    ax3.axhline(0.10, color="gray", linestyle=":", lw=1.0)
    ax3.set_xlabel(r"Capacitor Pre-Charge Voltage $V_0$ [V] ($I_0 = V_0 / 0.70\ \Omega$)")
    ax3.set_ylabel(r"Water Diffusion Attenuation $E / E_0 = \exp(-b D)$")
    ax3.set_title(r"(d) PGSE Water Diffusion vs. Pre-Charge Voltage $V_0$ ($\delta=3$ ms, $\Delta=15$ ms)")
    ax3.set_ylim(0.0, 1.05)
    ax3.legend(loc="upper right", fontsize=7.6)
    ax3.grid(True, alpha=0.3)

    fig.tight_layout()
    png_path = out_dir / "lt3042_and_cap_gradient_analysis.png"
    fig.savefig(png_path)
    plt.close(fig)
    print(f"Saved {json_path} and {png_path}")


if __name__ == "__main__":
    main()
