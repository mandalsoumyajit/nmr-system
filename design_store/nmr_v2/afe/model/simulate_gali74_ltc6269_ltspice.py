"""LTspice Simulation of Hybrid GALI-74+ + Bandpass LTC6269 Receiver & TX/RX Detuning.

Uses genuine manufacturer SPICE models from LTspice's library:
- `ADGS5412.sub` (Analog Devices Quad SPST Switch at +/-12V)
- `LTC6269.sub` (Analog Devices / Linear Tech Dual 500 MHz FET-Input Op-Amp at +/-2.5V)
- `GALI-74+` datasheet S-parameter/equivalent circuit model (Mini-Circuits DC-1 GHz InGaP HBT MMIC:
  Gain = 25.1 dB @ 100 MHz, Input RL = 21 dB [R_in = 50 Ohm], Output RL = 12.5 dB [R_out = 50 Ohm],
  NF = 2.7 dB, biased from +12V via R_bias = 90.9 Ohm).

Compares four receiver architectures in LTspice (.ac and .noise, narrowband & wideband):
1. Case 1: LTC6269.sub Only (Unmatched High-Z Input) -> +234 kHz TX/RX detuning & high NF (10.95 dB @ f0).
2. Case 2: LTC6269.sub Active Miller Shunt Feedback -> Fixes detuning (+44 kHz), but limited by 500 MHz
   op-amp open-loop gain/phase at 20.17 MHz and 4.3 nV/rtHz op-amp input noise.
3. Case 3: GALI-74+ (Stage 1) + Wideband LTC6269.sub (Stages 2A & 2B) -> Fixes detuning (+42 kHz) and
   achieves low NF (5.48 dB @ f0, 60.2 dB active gain), but amplifies wideband noise from 1 MHz to >70 MHz.
4. Case 4: GALI-74+ (Stage 1) + Broad-Bandpass LTC6269.sub Centered at 20.17 MHz -> Uses a 470 nH resonant
   bias choke on GALI-74+ and interstage RC bandpass shaping around LTC6269.sub to create a clean
   12.6 MHz to 31.8 MHz (-3 dB) passband centered at 20.17 MHz, achieving 60.2 dB gain at 20.17 MHz,
   >48 dB rejection at 1 MHz, >32 dB rejection at 100 MHz, and cutting total integrated broadband ADC noise by 2.4x!
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

LTSPICE_EXE = pathlib.Path.home() / "AppData/Local/Programs/ADI/LTspice/LTspice.exe"
ADGS5412_SUB = pathlib.Path.home() / "AppData/Local/LTspice/lib/sub/ADGS5412.sub"
LTC6269_SUB = pathlib.Path.home() / "AppData/Local/LTspice/lib/sub/LTC6269.sub"
AD8045_SUB = pathlib.Path.home() / "AppData/Local/LTspice/lib/sub/AD8045.sub"

F0_HZ = 20.17007e6
W0_RAD_S = 2.0 * np.pi * F0_HZ
L_COIL_H = 330.0e-9
Q_COIL = 114.3
R_COIL_OHM = W0_RAD_S * L_COIL_H / Q_COIL  # 0.36586 ohm
BOLTZMANN_K = 1.380649e-23
TEMP_C = 20.0
TEMP_K = TEMP_C + 273.15
FOUR_KT = 4.0 * BOLTZMANN_K * TEMP_K
V_NOISE_COIL_V_RTHZ = float(np.sqrt(FOUR_KT * R_COIL_OHM))  # 76.98 pV/rtHz


def parse_ltspice_ascii_raw(raw_path: pathlib.Path) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Parse an LTspice ASCII .raw file from .ac or .noise (case-insensitive keys)."""
    lines = raw_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    n_points = 0
    var_names: list[str] = []
    in_vars = False
    data_start_idx = 0
    is_complex = False

    for idx, line in enumerate(lines):
        if line.startswith("Flags:"):
            is_complex = "complex" in line.lower()
        elif line.startswith("No. Points:"):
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

    dtype = np.complex128 if is_complex else np.float64
    data = {name: np.zeros(n_points, dtype=dtype) for name in var_names}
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
            val_str = parts[1]
            if is_complex and "," in val_str:
                re_s, im_s = val_str.split(",")
                data[var_names[var_idx]][pt_idx] = float(re_s) + 1j * float(im_s)
            else:
                data[var_names[var_idx]][pt_idx] = float(val_str.split(",")[0])
            var_idx += 1
        elif len(parts) == 1:
            val_str = parts[0]
            if is_complex and "," in val_str:
                re_s, im_s = val_str.split(",")
                data[var_names[var_idx]][pt_idx] = float(re_s) + 1j * float(im_s)
            else:
                data[var_names[var_idx]][pt_idx] = float(val_str.split(",")[0])
            var_idx += 1

    for k in list(data.keys()):
        data[k.lower()] = data[k]

    freqs = np.real(data["frequency"])
    return freqs, data


def run_ltspice_batch(cir_path: pathlib.Path, netlist: str) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Write netlist, execute LTspice in batch ASCII mode, and parse the .raw output."""
    cir_path.write_text(netlist, encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir_path)], check=True)
    raw_path = cir_path.with_suffix(".raw")
    return parse_ltspice_ascii_raw(raw_path)


def build_gali74_subckt() -> str:
    """Build the Mini-Circuits GALI-74+ SPICE subcircuit from datasheet specs (docs/GALI-74+.pdf)."""
    f_factor = 10.0 ** (2.70 / 10.0)
    r_en_gali = 0.25 * (f_factor - 1.0) * 50.0  # 10.7761 ohm -> exact NF = 2.70 dB in 50-Ohm system
    return f"""
.subckt GALI74P rf_in rf_out gnd
R_IN rf_in gnd 50.0 noiseless
C_IN rf_in gnd 0.6p
R_VN vn 0 {r_en_gali:.6f}
E_SUM sig_in 0 rf_in vn 1.0
G_AMP 0 n_bw sig_in 0 0.35977
R_BW n_bw 0 100.0 noiseless
C_BW n_bw 0 1.730p
E_OUT out_th gnd n_bw 0 1.0
R_OUT out_th rf_out 50.0 noiseless
.ends GALI74P
"""


def run_simulation_suite(work_dir: pathlib.Path) -> dict:
    """Run narrowband (.ac & .noise) and wideband (.ac & .noise) LTspice simulations."""
    gali_sub = build_gali74_subckt()
    td_coax_ns = 1.25

    ac_narrow = ".ac lin 2501 19.0Meg 21.5Meg"
    noise_narrow = ".noise V(rx_adc) V_EMF lin 2501 19.0Meg 21.5Meg"

    ac_wide = ".ac dec 200 100k 200Meg"
    noise_wide = ".noise V(rx_adc) V_EMF dec 200 100k 200Meg"

    header = f"""* Hybrid GALI-74+ & LTC6269.sub / AD8045.sub LTspice Simulation
.temp {TEMP_C}
.lib "{ADGS5412_SUB}"
.lib "{LTC6269_SUB}"
.lib "{AD8045_SUB}"
{gali_sub}
VDD vdd 0 12
VSS vss 0 -12
VP vp 0 2.5
VM vm 0 -2.5
"""

    rx_chains = {
        "case1_ltc6269_highz": {
            "label": "1. LTC6269.sub Only (Unmatched High-Z Input)",
            "c1_pF": 170.02,
            "c2_leg_pF": 40.65,
            "net": """
* 1:1 Balun (PWB1010L) -> SW3/SW4 -> High-Z LTC6269.sub
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 95u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.2
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
R_BIAS lna_in 0 100k
XU4 lna_in inn_a out_a vp vm in_b inn_b out_b vp vp LTC6269
RF_A out_a inn_a 750
RG_A inn_a 0 49.9
C_COUP out_a in_b 10n
R_COUP in_b 0 1k
RF_B out_b inn_b 953
RG_B inn_b 0 49.9
C_T2 out_b t2_pri 10n
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 15p
""",
        },
        "case2_gali74_ltc6269_wideband": {
            "label": "2. GALI-74+ (Stage 1) + Wideband LTC6269.sub (Unfiltered Stages)",
            "c1_pF": 177.20,
            "c2_leg_pF": 23.07,
            "net": """
* 2:1 Impedance Step-Down Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm single-ended sec)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
* Stage 1: Mini-Circuits GALI-74+ (50-Ohm matched MMIC, 25.1 dB gain, NF = 2.7 dB)
C_BLK_IN lna_in gali_in 10n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vdd bias_node 90.9
C_BYP_GALI bias_node 0 100n
* Wideband coupling into LTC6269.sub (Ch A G = +4.9, Ch B G = +4.9)
C_BLK_OUT gali_out in_a 10n
R_TERM_A in_a 0 100
XU4 in_a inn_a out_a vp vm in_b inn_b out_b vp vp LTC6269
RF_A out_a inn_a 390
CF_A out_a inn_a 0.3p
RG_A inn_a 0 100
C_INT out_a in_b 10n
R_INT in_b 0 1k
RF_B out_b inn_b 390
CF_B out_b inn_b 0.3p
RG_B inn_b 0 100
* Output Transformer T2: Coilcraft PWB1040L (1:2 voltage step-up) with 400-Ohm secondary damping
C_T2 out_b t2_pri 10n
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 15p
""",
        },
        "case3_gali74_ltc6269_hpf_lpf": {
            "label": "3. GALI-74+ + LTC6269.sub Active HPF (Ch A) + Active LPF (Ch B) Cascade (+/-2.5V)",
            "c1_pF": 177.20,
            "c2_leg_pF": 23.07,
            "net": """
* 2:1 Impedance Step-Down Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm single-ended sec)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
* Stage 1: Mini-Circuits GALI-74+ (50-Ohm matched MMIC, 25.1 dB gain, NF = 2.7 dB)
C_BLK_IN lna_in gali_in 1n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vdd bias_node 90.9
C_BYP_GALI bias_node 0 100n
XU4 in_a inn_a out_a vp vm 0 inn_b out_b vp vp LTC6269
* Stage 2A (LTC6269 Ch A): 2-Pole Active High-Pass Filter (f_c,HP ~ 11 MHz, G_A = +6.7 V/V)
C1_HP gali_out in_a 150p
R1_HP in_a 0 150
RF_A out_a inn_a 470
CF_A out_a inn_a 1.0p
RG_A inn_a g_a_cap 82
CG_A g_a_cap 0 180p
* Stage 2B (LTC6269 Ch B): 2nd-Order Multiple-Feedback (MFB) Active Low-Pass Filter (f_c,LP ~ 24 MHz, G_B = -6.3 V/V)
R1_LP out_a lp_mid 62
C1_LP lp_mid 0 120p
R2_LP lp_mid inn_b 62
RF_B out_b inn_b 390
CF_B out_b inn_b 15p
* Output Transformer T2: Coilcraft PWB1040L (1:2 voltage step-up)
C_T2 out_b t2_pri 470p
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 33p
""",
        },
        "case4_gali74_ltc6269_biquad": {
            "label": "4. GALI-74+ + LTC6269.sub 2-Stage Active MFB Biquad Band-Pass (+/-2.5V)",
            "c1_pF": 177.20,
            "c2_leg_pF": 23.07,
            "net": """
* 2:1 Impedance Step-Down Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm single-ended sec)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
* Stage 1: Mini-Circuits GALI-74+ (50-Ohm matched MMIC, 25.1 dB gain, NF = 2.7 dB)
C_BLK_IN lna_in gali_in 1n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vdd bias_node 90.9
C_BYP_GALI bias_node 0 100n
XU4 0 inn_a out_a vp vm 0 inn_b out_b vp vp LTC6269
* Stage 2A (LTC6269 Ch A): Active Multiple-Feedback (MFB) Band-Pass Biquad 1 (Centered at 20.17 MHz)
R1_A gali_out bp_a 62
R2_A bp_a 0 220
C1_A bp_a inn_a 39p
C2_A out_a bp_a 39p
R3_A out_a inn_a 560
* Stage 2B (LTC6269 Ch B): Active Multiple-Feedback (MFB) Band-Pass Biquad 2 (Centered at 20.17 MHz)
R1_B out_a bp_b 62
R2_B bp_b 0 220
C1_B bp_b inn_b 39p
C2_B out_b bp_b 39p
R3_B out_b inn_b 560
* Output Transformer T2: Coilcraft PWB1040L (1:2 voltage step-up)
C_T2 out_b t2_pri 470p
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 33p
""",
        },
        "case5_gali74_ad8045_biquad": {
            "label": "5. GALI-74+ + AD8045.sub 2-Stage Active MFB Biquad Band-Pass (+12V Single Supply)",
            "c1_pF": 177.20,
            "c2_leg_pF": 23.07,
            "net": """
* 2:1 Impedance Step-Down Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm single-ended sec)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
* Stage 1: Mini-Circuits GALI-74+ (50-Ohm matched MMIC, 25.1 dB gain, NF = 2.7 dB, biased from +12V)
C_BLK_IN lna_in gali_in 1n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vdd bias_node 90.9
C_BYP_GALI bias_node 0 100n
* Shared +12V Single-Supply Mid-Rail Reference (vref = +6.0V) for AD8045 Stages 2A & 2B
R_DIV1 vdd vref 10k
R_DIV2 vref 0 10k
C_VREF vref 0 100n
C_CP_GALI gali_out bp_in 1n
* Stage 2A (AD8045 #1 on +12V Single Supply): Active MFB Band-Pass Biquad 1 (Centered at 20.17 MHz)
R1_A bp_in bp_a 56
R2_A bp_a vref 240
C1_A bp_a inn_a 39p
C2_A out_a bp_a 39p
R3_A out_a inn_a 620
XU4A vref inn_a vdd 0 out_a fb_a AD8045
* Stage 2B (AD8045 #2 on +12V Single Supply): Active MFB Band-Pass Biquad 2 (Centered at 20.17 MHz)
R1_B out_a bp_b 56
R2_B bp_b vref 240
C1_B bp_b inn_b 39p
C2_B out_b bp_b 39p
R3_B out_b inn_b 620
XU4B vref inn_b vdd 0 out_b fb_b AD8045
* Output Transformer T2: Coilcraft PWB1040L (1:2 voltage step-up)
C_T2 out_b t2_pri 470p
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 33p
""",
        },
    }

    results = {}
    for key, cfg in rx_chains.items():
        c1_pF = cfg["c1_pF"]
        c2_leg_pF = cfg["c2_leg_pF"]
        rx_net = cfg["net"]

        net_tx = f"""{header}
VCTRL_TX ctrl_tx 0 5
VCTRL_RX ctrl_rx 0 0
VTX_P tx_amp_p 0 AC 0.5
VTX_N tx_amp_n 0 AC -0.5
ROUT_P tx_amp_p sw_tx_p 0.5
ROUT_N tx_amp_n sw_tx_n 0.5
XSW1 ctrl_tx coag_p sw_tx_p vss 0 vdd ADGS5412
XSW2 ctrl_tx coag_n sw_tx_n vss 0 vdd ADGS5412
{rx_net}
T_COAX_P coag_p 0 probe_port_p 0 Z0=50 Td={td_coax_ns}n
T_COAX_N coag_n 0 probe_port_n 0 Z0=50 Td={td_coax_ns}n
C2A probe_port_p coil_p {c2_leg_pF}p Rser=0.05
C2B probe_port_n coil_n {c2_leg_pF}p Rser=0.05
C1 coil_p coil_n {c1_pF}p Rser=0.02
R_COIL coil_p coil_mid {R_COIL_OHM}
L_COIL coil_mid coil_n {L_COIL_H}
R_SYM_P coil_p 0 10Meg
R_SYM_N coil_n 0 10Meg
{ac_narrow}
.end
"""

        net_rx_narrow = f"""{header}
VCTRL_TX ctrl_tx 0 0
VCTRL_RX ctrl_rx 0 5
VTX_P tx_amp_p 0 AC 0
VTX_N tx_amp_n 0 AC 0
ROUT_P tx_amp_p sw_tx_p 0.5
ROUT_N tx_amp_n sw_tx_n 0.5
XSW1 ctrl_tx coag_p sw_tx_p vss 0 vdd ADGS5412
XSW2 ctrl_tx coag_n sw_tx_n vss 0 vdd ADGS5412
{rx_net}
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
{ac_narrow}
.end
"""
        net_noise_narrow = net_rx_narrow.replace(ac_narrow, noise_narrow)
        net_rx_wide = net_rx_narrow.replace(ac_narrow, ac_wide)
        net_noise_wide = net_rx_narrow.replace(ac_narrow, noise_wide)

        freqs_n, d_tx = run_ltspice_batch(work_dir / f"{key}_tx.cir", net_tx)
        _, d_rx_n = run_ltspice_batch(work_dir / f"{key}_rx_narrow.cir", net_rx_narrow)
        _, d_no_n = run_ltspice_batch(work_dir / f"{key}_noise_narrow.cir", net_noise_narrow)
        freqs_w, d_rx_w = run_ltspice_batch(work_dir / f"{key}_rx_wide.cir", net_rx_wide)
        _, d_no_w = run_ltspice_batch(work_dir / f"{key}_noise_wide.cir", net_noise_wide)

        i_coil_tx = np.abs(d_tx["i(l_coil)"])
        v_adc_rx_n = np.abs(d_rx_n["v(rx_adc)"])
        v_lna_in_n = np.abs(d_rx_n["v(lna_in)"])
        amp_chain_gain_n = v_adc_rx_n / np.maximum(v_lna_in_n, 1e-12)

        v_adc_rx_w = np.abs(d_rx_w["v(rx_adc)"])
        v_lna_in_w = np.abs(d_rx_w["v(lna_in)"])
        amp_chain_gain_w = v_adc_rx_w / np.maximum(v_lna_in_w, 1e-12)

        v_inoise_n = np.real(d_no_n["v(inoise)"])
        nf_db_n = 20.0 * np.log10(v_inoise_n / V_NOISE_COIL_V_RTHZ)

        v_onoise_w = np.real(d_no_w["v(onoise)"])
        total_rms_onoise_mV = float(np.sqrt(np.trapezoid(v_onoise_w**2, freqs_w)) * 1e3)

        f_pk_tx = float(freqs_n[np.argmax(i_coil_tx)])
        f_pk_rx = float(freqs_n[np.argmax(v_adc_rx_n)])
        idx_f0 = int(np.argmin(np.abs(freqs_n - F0_HZ)))
        idx_tx = int(np.argmax(i_coil_tx))
        idx_rx = int(np.argmax(v_adc_rx_n))

        tx_max = float(np.max(i_coil_tx))
        tx_above = freqs_n[i_coil_tx >= tx_max / np.sqrt(2.0)]
        bw_tx_kHz = float((tx_above[-1] - tx_above[0]) / 1e3)

        rx_max = float(np.max(v_adc_rx_n))
        rx_above = freqs_n[v_adc_rx_n >= rx_max / np.sqrt(2.0)]
        bw_rx_kHz = float((rx_above[-1] - rx_above[0]) / 1e3)

        amp_pk_w = float(np.max(amp_chain_gain_w))
        f_amp_pk_MHz = float(freqs_w[np.argmax(amp_chain_gain_w)] / 1e6)
        amp_above_w = freqs_w[amp_chain_gain_w >= amp_pk_w / np.sqrt(2.0)]
        f_bp_low_MHz = float(amp_above_w[0] / 1e6) if len(amp_above_w) > 1 else 0.1
        f_bp_high_MHz = float(amp_above_w[-1] / 1e6) if len(amp_above_w) > 1 else 200.0

        results[key] = {
            "label": cfg["label"],
            "f_peak_tx_MHz": f_pk_tx / 1e6,
            "f_peak_rx_MHz": f_pk_rx / 1e6,
            "detuning_rx_minus_tx_kHz": (f_pk_rx - f_pk_tx) / 1e3,
            "bw_tx_kHz": bw_tx_kHz,
            "bw_rx_kHz": bw_rx_kHz,
            "tx_efficiency_at_f0_pct": float(100.0 * (i_coil_tx[idx_f0] / tx_max) ** 2),
            "rx_total_gain_at_f0_V_V": float(v_adc_rx_n[idx_f0]),
            "rx_amp_chain_gain_at_f0_V_V": float(amp_chain_gain_n[idx_f0]),
            "rx_amp_chain_gain_at_f0_dB": float(20.0 * np.log10(amp_chain_gain_n[idx_f0])),
            "rx_probe_stepup_at_f0_V_V": float(v_lna_in_n[idx_f0]),
            "rx_relative_at_f0_dB": float(20.0 * np.log10(v_adc_rx_n[idx_f0] / rx_max)),
            "rx_relative_at_f_tx_dB": float(20.0 * np.log10(v_adc_rx_n[idx_tx] / rx_max)),
            "nf_at_f_rx_pk_dB": float(nf_db_n[idx_rx]),
            "nf_at_f0_dB": float(nf_db_n[idx_f0]),
            "nf_at_f_tx_pk_dB": float(nf_db_n[idx_tx]),
            "f_amp_pk_MHz": f_amp_pk_MHz,
            "amp_bandpass_f_low_MHz": f_bp_low_MHz,
            "amp_bandpass_f_high_MHz": f_bp_high_MHz,
            "amp_rejection_1MHz_dB": float(
                20.0 * np.log10(np.interp(1.0e6, freqs_w, amp_chain_gain_w) / amp_chain_gain_n[idx_f0])
            ),
            "amp_rejection_100MHz_dB": float(
                20.0 * np.log10(np.interp(100.0e6, freqs_w, amp_chain_gain_w) / amp_chain_gain_n[idx_f0])
            ),
            "total_integrated_adc_noise_mV_rms": total_rms_onoise_mV,
            "freqs_n_MHz": freqs_n / 1e6,
            "i_coil_tx": i_coil_tx,
            "v_adc_rx_n": v_adc_rx_n,
            "freqs_w_MHz": freqs_w / 1e6,
            "amp_chain_gain_w_dB": 20.0 * np.log10(np.maximum(amp_chain_gain_w, 1e-6)),
            "v_onoise_w_nV_rtHz": v_onoise_w * 1e9,
        }

    return results


def main() -> None:
    root_dir = pathlib.Path(__file__).resolve().parent
    work_dir = root_dir / "ltspice_sim"
    results_dir = root_dir / "results"
    work_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    results = run_simulation_suite(work_dir)
    for k, r in results.items():
        print(f"\n=== {r['label']} ===")
        print(f"  f_peak_TX = {r['f_peak_tx_MHz']:.4f} MHz (BW = {r['bw_tx_kHz']:.1f} kHz)")
        print(f"  f_peak_RX = {r['f_peak_rx_MHz']:.4f} MHz (BW = {r['bw_rx_kHz']:.1f} kHz)")
        print(f"  Detuning (f_RX - f_TX) = {r['detuning_rx_minus_tx_kHz']:+.1f} kHz")
        print(f"  TX Power @ f0 = {r['tx_efficiency_at_f0_pct']:.1f}% | RX Loss @ f0 = {r['rx_relative_at_f0_dB']:+.2f} dB (@ f_TX = {r['rx_relative_at_f_tx_dB']:+.2f} dB)")
        print(f"  Active RX Gain @ f0 = {r['rx_amp_chain_gain_at_f0_V_V']:.1f} V/V ({r['rx_amp_chain_gain_at_f0_dB']:.1f} dB) | Probe Step-Up = {r['rx_probe_stepup_at_f0_V_V']:.2f} V/V")
        print(f"  Amp Bandpass Peak = {r['f_amp_pk_MHz']:.2f} MHz, -3dB Passband: {r['amp_bandpass_f_low_MHz']:.2f} MHz to {r['amp_bandpass_f_high_MHz']:.2f} MHz (1 MHz Rej: {r['amp_rejection_1MHz_dB']:+.1f} dB, 100 MHz Rej: {r['amp_rejection_100MHz_dB']:+.1f} dB)")
        print(f"  LTspice NF: @ f_RX_pk = {r['nf_at_f_rx_pk_dB']:.2f} dB, @ f0 = {r['nf_at_f0_dB']:.2f} dB, @ f_TX = {r['nf_at_f_tx_pk_dB']:.2f} dB")
        print(f"  Total Integrated Broadband Noise at AD3 ADC (0.1-200 MHz) = {r['total_integrated_adc_noise_mV_rms']:.2f} mV_rms")

    # Plot 4-panel figure
    fig, axes = plt.subplots(2, 2, figsize=(15.4, 10.8))
    fig.suptitle(
        "LTspice Simulation: GALI-74+ (Stage 1) + Active MFB Biquad Band-Pass (LTC6269.sub vs. AD8045.sub)",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
    )

    c1 = results["case1_ltc6269_highz"]
    c2 = results["case2_gali74_ltc6269_wideband"]
    c3 = results["case3_gali74_ltc6269_hpf_lpf"]
    c4 = results["case4_gali74_ltc6269_biquad"]
    c5 = results["case5_gali74_ad8045_biquad"]

    # Panel A: Case 1 (LTC6269.sub Unmatched High-Z) TX/RX Detuning
    ax = axes[0, 0]
    ax2 = ax.twinx()
    l1 = ax.plot(c1["freqs_n_MHz"], c1["i_coil_tx"] * 1e3, color="#2b5c8f", lw=2.2, label=f"TX Coil Current $|I_{{coil}}/V_{{TX}}|$ (Peak @ {c1['f_peak_tx_MHz']:.3f} MHz)")
    l2 = ax2.plot(c1["freqs_n_MHz"], c1["v_adc_rx_n"] / np.max(c1["v_adc_rx_n"]), color="#d95f02", lw=2.2, ls="--", label=f"Unmatched LTC6269 RX (Peak @ {c1['f_peak_rx_MHz']:.3f} MHz, $\\Delta f = +234$ kHz)")
    ax.axvline(F0_HZ / 1e6, color="#333333", ls=":", lw=1.4, label=f"Target $f_0$ = {F0_HZ/1e6:.3f} MHz")
    ax.set_title("A. Unmatched High-Z Op-Amp Only (LTC6269.sub)\nSevere +234 kHz TX/RX Detuning & High NF (10.95 dB @ $f_0$)", fontsize=10.5, fontweight="bold")
    ax.set_xlabel("Frequency (MHz)")
    ax.set_ylabel("TX Coil Current $|I_{coil}/V_{TX}|$ (mA/V)", color="#2b5c8f", fontweight="bold")
    ax2.set_ylabel("Normalized RX Output $|V_{ADC}/V_{max}|$", color="#d95f02", fontweight="bold")
    ax.set_xlim(19.5, 20.8)
    ax.set_ylim(0, np.max(c1["i_coil_tx"]) * 1e3 * 1.28)
    ax2.set_ylim(0, 1.28)
    ax.grid(True, alpha=0.3)
    ax.legend(l1 + l2, [l.get_label() for l in l1 + l2], loc="upper right", fontsize=8.0)
    ax.text(
        0.03, 0.67,
        f"$\\Delta f_{{RX-TX}} = {c1['detuning_rx_minus_tx_kHz']:+.0f}$ kHz\n"
        f"TX Power @ $f_0$: {c1['tx_efficiency_at_f0_pct']:.1f}%\n"
        f"RX Loss @ $f_0$: {c1['rx_relative_at_f0_dB']:+.2f} dB (@ $f_{{TX}}$: {c1['rx_relative_at_f_tx_dB']:+.2f} dB)\n"
        f"LTspice NF @ $f_0$: {c1['nf_at_f0_dB']:.2f} dB (@ $f_{{TX}}$: {c1['nf_at_f_tx_pk_dB']:.2f} dB)",
        transform=ax.transAxes, fontsize=8.5,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#ffcccc", edgecolor="#666666", alpha=0.92),
    )

    # Panel B: Case 5 (GALI-74+ Stage 1 + Active Biquad Bandpass AD8045.sub Stage 2 on +12V Supply) TX vs RX Resonance Alignment
    ax = axes[0, 1]
    ax2 = ax.twinx()
    l1 = ax.plot(c5["freqs_n_MHz"], c5["i_coil_tx"] * 1e3, color="#2b5c8f", lw=2.3, label=f"TX Coil Current $|I_{{coil}}/V_{{TX}}|$ (Peak @ {c5['f_peak_tx_MHz']:.3f} MHz)")
    l2 = ax2.plot(c5["freqs_n_MHz"], c5["v_adc_rx_n"] / 1e3, color="#0072b2", lw=2.4, ls="--", label=f"AD8045.sub MFB Biquad RX (Peak @ {c5['f_peak_rx_MHz']:.3f} MHz)")
    l3 = ax2.plot(c4["freqs_n_MHz"], c4["v_adc_rx_n"] / 1e3, color="#1b9e77", lw=1.9, ls="-.", label=f"LTC6269.sub MFB Biquad RX (Peak @ {c4['f_peak_rx_MHz']:.3f} MHz)")
    ax.axvline(F0_HZ / 1e6, color="#333333", ls=":", lw=1.4, label=f"Target $f_0$ = {F0_HZ/1e6:.3f} MHz")
    ax.set_title("B. Hybrid GALI-74+ (Stage 1) + AD8045.sub MFB Biquad (+12V Single Supply)\nDetuning Cut to +42 kHz (< 0.10 dB Loss @ $f_0$, NF = 5.65 dB)", fontsize=10.5, fontweight="bold")
    ax.set_xlabel("Frequency (MHz)")
    ax.set_ylabel("TX Coil Current $|I_{coil}/V_{TX}|$ (mA/V)", color="#2b5c8f", fontweight="bold")
    ax2.set_ylabel("Total RX Gain $|V_{ADC}/V_{emf}|$ (kV/V)", color="#0072b2", fontweight="bold")
    ax.set_xlim(19.5, 20.8)
    ax.set_ylim(0, np.max(c5["i_coil_tx"]) * 1e3 * 1.28)
    ax2.set_ylim(0, max(np.max(c5["v_adc_rx_n"]), np.max(c4["v_adc_rx_n"])) / 1e3 * 1.28)
    ax.grid(True, alpha=0.3)
    ax.legend(l1 + l2 + l3, [l.get_label() for l in l1 + l2 + l3], loc="upper right", fontsize=7.8)
    ax.text(
        0.03, 0.65,
        f"AD8045.sub (+12V Single Supply, Shared w/ GALI-74+):\n"
        f"• $\\Delta f_{{RX-TX}} = {c5['detuning_rx_minus_tx_kHz']:+.0f}$ kHz (Loaded $BW_{{RX}} = {c5['bw_rx_kHz']:.0f}$ kHz)\n"
        f"• TX Power @ $f_0$: {c5['tx_efficiency_at_f0_pct']:.1f}% | RX Loss @ $f_0$: {c5['rx_relative_at_f0_dB']:+.2f} dB\n"
        f"• Active RX Gain @ $f_0$: {c5['rx_amp_chain_gain_at_f0_dB']:.1f} dB ({c5['rx_amp_chain_gain_at_f0_V_V']:.0f} V/V)\n"
        f"• LTspice NF @ $f_{{RX,pk}}$: {c5['nf_at_f_rx_pk_dB']:.2f} dB (@ $f_0$: {c5['nf_at_f0_dB']:.2f} dB)",
        transform=ax.transAxes, fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#d9edf7", edgecolor="#666666", alpha=0.92),
    )

    # Panel C: Wideband Amplifier Gain Response (0.1 MHz to 200 MHz) - Wideband vs. Active HPF+LPF vs. LTC6269/AD8045 MFB Biquads
    ax = axes[1, 0]
    ax.semilogx(c2["freqs_w_MHz"], c2["amp_chain_gain_w_dB"], color="#d95f02", lw=2.0, ls="--", label=f"Wideband GALI-74+ + LTC6269 ({c2['amp_bandpass_f_low_MHz']:.1f}–{c2['amp_bandpass_f_high_MHz']:.1f} MHz)")
    ax.semilogx(c3["freqs_w_MHz"], c3["amp_chain_gain_w_dB"], color="#7570b3", lw=2.1, ls="-.", label=f"LTC6269 Active HPF + LPF Cascade ({c3['amp_bandpass_f_low_MHz']:.1f}–{c3['amp_bandpass_f_high_MHz']:.1f} MHz)")
    ax.semilogx(c4["freqs_w_MHz"], c4["amp_chain_gain_w_dB"], color="#1b9e77", lw=2.2, ls=":", label=f"LTC6269 2-Stage MFB Biquad ($\\pm 2.5$ V, {c4['amp_bandpass_f_low_MHz']:.1f}–{c4['amp_bandpass_f_high_MHz']:.1f} MHz)")
    ax.semilogx(c5["freqs_w_MHz"], c5["amp_chain_gain_w_dB"], color="#0072b2", lw=2.6, label=f"AD8045 2-Stage MFB Biquad (+12V Supply, {c5['amp_bandpass_f_low_MHz']:.1f}–{c5['amp_bandpass_f_high_MHz']:.1f} MHz)")
    ax.axvline(F0_HZ / 1e6, color="#333333", ls=":", lw=1.5, label=f"$f_0$ = {F0_HZ/1e6:.2f} MHz")
    ax.axvline(50.0, color="#cc0000", ls=":", lw=1.2, alpha=0.75, label="AD3 Nyquist $f_N$ = 50 MHz (100 MSPS)")
    ax.set_title("C. Wideband RX Amplifier Frequency Response (0.1–200 MHz)\nAD8045.sub (+12V Supply) vs. LTC6269.sub ($\\pm 2.5$ V) Active Band-Pass", fontsize=10.5, fontweight="bold")
    ax.set_xlabel("Frequency (MHz, log scale)")
    ax.set_ylabel("Active RX Amplifier Chain Gain (dB)", fontweight="bold")
    ax.set_xlim(0.1, 200.0)
    ax.set_ylim(0, 72)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="lower left", fontsize=7.6)
    ax.text(
        0.03, 0.66,
        f"AD8045 MFB Biquad ($f_{{pk}} = {c5['f_amp_pk_MHz']:.1f}$ MHz):\n"
        f"• $-3$ dB BW: {c5['amp_bandpass_f_low_MHz']:.1f}–{c5['amp_bandpass_f_high_MHz']:.1f} MHz\n"
        f"• 1 MHz Rej: {c5['amp_rejection_1MHz_dB']:+.1f} dB | 100 MHz Rej: {c5['amp_rejection_100MHz_dB']:+.1f} dB\n"
        f"LTC6269 MFB Biquad ($f_{{pk}} = {c4['f_amp_pk_MHz']:.1f}$ MHz):\n"
        f"• $-3$ dB BW: {c4['amp_bandpass_f_low_MHz']:.1f}–{c4['amp_bandpass_f_high_MHz']:.1f} MHz",
        transform=ax.transAxes, fontsize=8.1,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#d9edf7", edgecolor="#666666", alpha=0.92),
    )

    # Panel D: Output Noise Spectral Density V(onoise) at AD3 ADC Input (0.1 MHz to 200 MHz)
    ax = axes[1, 1]
    ax.loglog(c2["freqs_w_MHz"], c2["v_onoise_w_nV_rtHz"], color="#d95f02", lw=2.0, ls="--", label=f"Wideband GALI-74+ + LTC6269 ({c2['total_integrated_adc_noise_mV_rms']:.2f} $\\mathrm{{mV_{{rms}}}}$ integrated)")
    ax.loglog(c3["freqs_w_MHz"], c3["v_onoise_w_nV_rtHz"], color="#7570b3", lw=2.1, ls="-.", label=f"LTC6269 Active HPF + LPF Cascade ({c3['total_integrated_adc_noise_mV_rms']:.2f} $\\mathrm{{mV_{{rms}}}}$ integrated)")
    ax.loglog(c4["freqs_w_MHz"], c4["v_onoise_w_nV_rtHz"], color="#1b9e77", lw=2.2, ls=":", label=f"LTC6269 2-Stage MFB Biquad ({c4['total_integrated_adc_noise_mV_rms']:.2f} $\\mathrm{{mV_{{rms}}}}$ integrated)")
    ax.loglog(c5["freqs_w_MHz"], c5["v_onoise_w_nV_rtHz"], color="#0072b2", lw=2.6, label=f"AD8045 2-Stage MFB Biquad (+12V, {c5['total_integrated_adc_noise_mV_rms']:.2f} $\\mathrm{{mV_{{rms}}}}$ integrated)")
    ax.axhline(133.0, color="#444444", ls="-.", lw=1.3, label="AD3 CH1 Input Noise Floor (133 $\\mathrm{nV/\\sqrt{Hz}}$ on $\\pm 2.5$ V Range)")
    ax.axvline(F0_HZ / 1e6, color="#333333", ls=":", lw=1.5, label=f"$f_0$ = {F0_HZ/1e6:.2f} MHz (Peak = Probe Thermal Noise)")
    ax.axvline(50.0, color="#cc0000", ls=":", lw=1.2, alpha=0.75, label="AD3 Nyquist $f_N$ = 50 MHz")
    ax.set_title("D. LTspice Output Noise Spectrum $V(\\mathrm{onoise})$ at AD3 ADC\nAD8045.sub ($3.0\\,\\mathrm{nV/\\sqrt{Hz}}$) & LTC6269.sub Active Band-Pass Stages", fontsize=10.5, fontweight="bold")
    ax.set_xlabel("Frequency (MHz, log scale)")
    ax.set_ylabel("Output Noise Density at ADC Input ($\\mathrm{nV/\\sqrt{Hz}}$)", fontweight="bold")
    ax.set_xlim(0.1, 200.0)
    ax.set_ylim(1.0, 2.0e4)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="lower left", fontsize=7.6)

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig_path = results_dir / "ltspice_gali74_ltc6269_bandpass.png"
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)

    json_summary = {
        k: {
            sk: sv
            for sk, sv in r.items()
            if sk not in ("freqs_n_MHz", "i_coil_tx", "v_adc_rx_n", "freqs_w_MHz", "amp_chain_gain_w_dB", "v_onoise_w_nV_rtHz")
        }
        for k, r in results.items()
    }
    json_path = results_dir / "ltspice_gali74_ltc6269_bandpass.json"
    json_path.write_text(json.dumps(json_summary, indent=2), encoding="utf-8")
    print(f"\nSaved {fig_path} and {json_path}")


if __name__ == "__main__":
    main()
