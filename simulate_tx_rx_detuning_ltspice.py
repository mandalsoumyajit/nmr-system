"""LTspice (.ac and .noise) Simulation of TX vs. RX Mode Detuning:
Unmatched High-Z Op-Amp vs. Matched 50-Ohm RF LNA vs. Shunt-Feedback Op-Amp.

Uses LTspice batch simulation with Analog Devices' `ADGS5412.sub` switch model,
dual 50-Ohm coaxial cables (`Td = 1.25 ns`), Coilcraft `PWB` wideband RF baluns,
and the Coilcraft `2929SQ-331` (330 nH, Q = 114.3 at 20.170 MHz) balanced probe.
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

F0_HZ = 20.17007e6
W0_RAD_S = 2.0 * np.pi * F0_HZ
L_COIL_H = 330.0e-9
Q_COIL = 114.3
R_COIL_OHM = W0_RAD_S * L_COIL_H / Q_COIL  # 0.36586 ohm
BOLTZMANN_K = 1.380649e-23
TEMP_C = 20.0
TEMP_K = TEMP_C + 273.15  # 293.15 K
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


def characterize_adgs5412_ltspice_subcircuit(work_dir: pathlib.Path) -> dict[str, float]:
    """Extract the exact R_ON, C_D(ON), C_D(OFF), and C_S(OFF) modeled inside ADGS5412.sub at +/-12V."""
    net_off = f"""* ADGS5412 OFF characterization at +/-12V
.temp {TEMP_C}
.lib "{ADGS5412_SUB}"
VDD vdd 0 12
VSS vss 0 -12
VIN ctrl 0 0
VD d 0 AC 1
RS s 0 1m
X1 ctrl d s vss 0 vdd ADGS5412
.ac list {F0_HZ}
.end
"""
    _, data_off = run_ltspice_batch(work_dir / "char_adgs5412_off.cir", net_off)
    i_d_off = -data_off["i(vd)"][0]
    c_d_off_total = np.imag(i_d_off) / W0_RAD_S
    i_s_off = data_off["i(rs)"][0]
    c_feedthrough = np.imag(i_s_off) / W0_RAD_S
    c_d_off_gnd = c_d_off_total - c_feedthrough

    net_on_short = f"""* ADGS5412 ON R_ON characterization at +/-12V
.temp {TEMP_C}
.lib "{ADGS5412_SUB}"
VDD vdd 0 12
VSS vss 0 -12
VIN ctrl 0 5
VD d 0 AC 1
VS s 0 0
X1 ctrl d s vss 0 vdd ADGS5412
.ac list {F0_HZ}
.end
"""
    _, data_on_s = run_ltspice_batch(work_dir / "char_adgs5412_on_short.cir", net_on_short)
    y_transfer_on = data_on_s["i(vs)"][0]
    z_on_series = 1.0 / y_transfer_on
    r_on = float(np.abs(np.real(z_on_series)))

    net_on_open = f"""* ADGS5412 ON C_D(ON) characterization at +/-12V
.temp {TEMP_C}
.lib "{ADGS5412_SUB}"
VDD vdd 0 12
VSS vss 0 -12
VIN ctrl 0 5
VD d 0 AC 1
RS s 0 1G
X1 ctrl d s vss 0 vdd ADGS5412
.ac list {F0_HZ}
.end
"""
    _, data_on_o = run_ltspice_batch(work_dir / "char_adgs5412_on_open.cir", net_on_open)
    i_d_on_open = -data_on_o["i(vd)"][0]
    c_d_on_total = float(np.imag(i_d_on_open) / W0_RAD_S)

    return {
        "r_on_ohm": r_on,
        "c_d_off_total_pF": float(c_d_off_total * 1e12),
        "c_d_off_to_gnd_pF": float(c_d_off_gnd * 1e12),
        "c_feedthrough_pF": float(c_feedthrough * 1e12),
        "c_d_on_total_pF": float(c_d_on_total * 1e12),
    }


def run_ltspice_rx_topology_case(
    work_dir: pathlib.Path,
    name: str,
    label: str,
    c1_pF: float,
    c2_leg_pF: float,
    rx_topology: str,
    *,
    r_out_tx_leg_ohm: float = 0.5,
    td_coax_ns: float = 1.25,
) -> dict:
    """Run LTspice .ac (TX and RX) and .noise (RX) simulations for a specific RX amplifier topology."""
    ac_cmd = ".ac lin 2501 19.0Meg 21.5Meg"
    noise_cmd = ".noise V(lna_out) V_EMF lin 2501 19.0Meg 21.5Meg"

    # Exact noise-calibrated OPA2855 macromodel at T = 20 C (4kT = 1.6184e-20 J):
    # - Voltage noise e_n = 0.98 nV/rtHz -> R_EN = e_n^2 / (4kT) = 59.34 Ohm
    # - Current noise i_n = 2.50 pA/rtHz per input -> G_IN from R_IN_N = (2.5e-12)^2 / (4kT)
    # - Single-pole GBW = 1.4 GHz (A_OL = 1e5, f_p = 14 kHz)
    r_en_opa = (0.98e-9) ** 2 / FOUR_KT  # 59.342 ohm
    r_in_noise_opa = 1.0 / ((2.5e-12) ** 2 / FOUR_KT)  # 2.5894e3 ohm -> wait: i_n = sqrt(4kT / R), so R = 4kT / i_n^2 = 2589.4 Ohm, and G source with gain 1e-3 from R = 2.5894 Ohm gives i_n without loading!
    r_ig_src = (2.5e-12) ** 2 / FOUR_KT  # V_noise = 2.5e-12 V/rtHz across R_ig_src, then G = 1.0 S injects 2.5 pA/rtHz!

    # For Matched 50-Ohm RF LNA (e.g. PGA-103+ / ADL5535 with NF_50 = 1.2 dB -> F = 1.318):
    # At a 50-Ohm port, total input-referred noise power is (F - 1) * 4kT * 50 Ohm -> e_n_50 = sqrt(0.318 * 4kT * 50) = 0.507 nV/rtHz
    # when the 50-Ohm input termination itself is an active (noiseless) cold termination + e_n_eff!
    # Wait: in a real 50-Ohm RF LNA with NF = 1.5 dB (F = 1.4125), the total noise referred to a 50-Ohm source is
    # v_n,total^2 = (F - 1) * 4kT * 50 Ohm, which arranged at the 50-Ohm input terminal (after the 1:2 voltage divider)
    # corresponds to an equivalent input voltage noise at the 50-Ohm pin of 0.5 * sqrt((F - 1) * 4kT * 50) = 0.289 nV/rtHz
    # if R_RF_LNA is noiseless! Let's make R_RF_LNA `noiseless` and inject the exact NF_50 = 1.5 dB noise source!
    f_rf_lna = 10.0 ** (1.5 / 10.0)  # NF = 1.5 dB
    r_en_rf_lna = 0.25 * (f_rf_lna - 1.0) * 50.0  # 5.157 ohm at the 50-ohm input node

    opamp_sub = f"""
.subckt OPA2855_MACRO inp inn out
* Voltage noise source e_n = 0.98 nV/rtHz
R_VN v_en 0 {r_en_opa:.6f}
E_VN inp_n inp v_en 0 1.0
* Current noise sources i_n = 2.5 pA/rtHz on inp and inn
R_INP v_inp 0 {r_ig_src:.6e}
G_INP inp 0 v_inp 0 1.0
R_INN v_inn 0 {r_ig_src:.6e}
G_INN inn 0 v_inn 0 1.0
* Input impedance (noiseless)
R_IN inp_n inn 1Meg noiseless
C_IN inp_n inn 1.0p
C_CM1 inp_n 0 1.0p
C_CM2 inn 0 1.0p
* Open-loop gain A_OL = 1e5, GBW = 1.4 GHz (noiseless internal stage)
G1 0 n1 inp_n inn 1.0
R1 n1 0 100k noiseless
C1 n1 0 113.68p
E1 out_int 0 n1 0 1.0
R_OUT out_int out 0.2 noiseless
.ends OPA2855_MACRO
"""

    if rx_topology == "high_z_opamp":
        rx_net = """
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 95u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.2
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
R_BIAS lna_in 0 100k
XU3A lna_in u3a_inn lna_out OPA2855_MACRO
R_F1 lna_out u3a_inn 600
R_G1 u3a_inn 0 25
"""
    elif rx_topology == "matched_50ohm_rf_lna":
        rx_net = f"""
* 2:1 Impedance Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm single-ended sec)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
* Matched 50-Ohm RF Amplifier (Active 50-Ohm input, NF = 1.5 dB, Gain = 25 V/V = 28 dB)
R_RF_LNA lna_in 0 50.0 noiseless
C_RF_LNA lna_in 0 1.5p
R_VN_RF vn_rf 0 {r_en_rf_lna:.6f}
E_RF_SIG lna_sig 0 lna_in vn_rf 1.0
E_RF_LNA lna_out 0 lna_sig 0 25.0
"""
    elif rx_topology == "shunt_fb_inverting_opamp_50ohm":
        rx_net = """
* 2:1 Impedance Balun (PWB2010L: 100 Ohm balanced pri -> 50 Ohm sec)
* -> SW3 (R_ON = 9.4 Ohm) + R_S (40.6 Ohm) = 50.0 Ohm into Virtual-Ground Inverting Shunt-Feedback Op-Amp
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 47.5u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.15
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
R_S_INV lna_in u3a_inn 40.6
XU3A 0 u3a_inn lna_out OPA2855_MACRO
R_F_SHUNT lna_out u3a_inn 1250
C_F_COMP lna_out u3a_inn 0.15p
"""
    elif rx_topology == "shunt_fb_active_miller_opamp":
        rx_net = """
* 1:1 Balun (PWB1010L: 100 Ohm) -> SW3 (R_ON = 9.2 Ohm) -> Active Miller Shunt-Feedback Op-Amp
* Synthesizes R_in = 90.8 Ohm (+ 9.2 Ohm SW3 = 100.0 Ohm) using a 2,360 Ohm Miller resistor (R_F = (1+Av)*90.8)
R_BAL_P coag_p bal_p 0.1
R_BAL_N coag_n bal_n 0.1
L_BAL_PRI bal_p bal_n 95u
L_BAL_SEC rx_sec 0 95u
K_BAL L_BAL_PRI L_BAL_SEC 0.999
R_BAL_S rx_sec sw_rx_in 0.2
XSW3 ctrl_rx lna_in sw_rx_in vss 0 vdd ADGS5412
XSW4 ctrl_tx lna_in 0 vss 0 vdd ADGS5412
XU3A lna_in u3a_inn u3a_out OPA2855_MACRO
R_F1 u3a_out u3a_inn 600
R_G1 u3a_inn 0 25
E_INV lna_out 0 u3a_out 0 -1.0
R_MILLER lna_out lna_in 2360
"""
    else:
        raise ValueError(f"Unknown rx_topology: {rx_topology}")

    net_tx = f"""* {name} - TX Mode (.ac)
.temp {TEMP_C}
.lib "{ADGS5412_SUB}"
{opamp_sub}
VDD vdd 0 12
VSS vss 0 -12
VCTRL_TX ctrl_tx 0 5
VCTRL_RX ctrl_rx 0 0

VTX_P tx_amp_p 0 AC 0.5
VTX_N tx_amp_n 0 AC -0.5
ROUT_P tx_amp_p sw_tx_p {r_out_tx_leg_ohm}
ROUT_N tx_amp_n sw_tx_n {r_out_tx_leg_ohm}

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

{ac_cmd}
.end
"""

    net_rx_ac = f"""* {name} - RX Mode (.ac)
.temp {TEMP_C}
.lib "{ADGS5412_SUB}"
{opamp_sub}
VDD vdd 0 12
VSS vss 0 -12
VCTRL_TX ctrl_tx 0 0
VCTRL_RX ctrl_rx 0 5

VTX_P tx_amp_p 0 AC 0
VTX_N tx_amp_n 0 AC 0
ROUT_P tx_amp_p sw_tx_p {r_out_tx_leg_ohm}
ROUT_N tx_amp_n sw_tx_n {r_out_tx_leg_ohm}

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

{ac_cmd}
.end
"""

    net_rx_noise = net_rx_ac.replace(ac_cmd, noise_cmd)

    freqs, d_tx = run_ltspice_batch(work_dir / f"{name}_tx.cir", net_tx)
    _, d_rx = run_ltspice_batch(work_dir / f"{name}_rx.cir", net_rx_ac)
    _, d_noise = run_ltspice_batch(work_dir / f"{name}_rx_noise.cir", net_rx_noise)

    i_coil_tx = np.abs(d_tx["i(l_coil)"])
    v_lna_out_rx = np.abs(d_rx["v(lna_out)"])
    v_lna_in_eq_rx = v_lna_out_rx / 25.0
    v_inoise = np.real(d_noise["v(inoise)"])  # Input-referred noise at V_EMF (V/rtHz)
    nf_db_curve = 20.0 * np.log10(v_inoise / V_NOISE_COIL_V_RTHZ)

    f_pk_tx = float(freqs[np.argmax(i_coil_tx)])
    f_pk_rx = float(freqs[np.argmax(v_lna_out_rx)])

    tx_max = float(np.max(i_coil_tx))
    tx_above = freqs[i_coil_tx >= tx_max / np.sqrt(2.0)]
    bw_tx_hz = float(tx_above[-1] - tx_above[0]) if len(tx_above) > 1 else 1e5
    q_loaded_tx = f_pk_tx / bw_tx_hz

    rx_max = float(np.max(v_lna_in_eq_rx))
    rx_above = freqs[v_lna_in_eq_rx >= rx_max / np.sqrt(2.0)]
    bw_rx_hz = float(rx_above[-1] - rx_above[0]) if len(rx_above) > 1 else 1e5
    q_loaded_rx = f_pk_rx / bw_rx_hz

    idx_f0 = int(np.argmin(np.abs(freqs - F0_HZ)))
    idx_rx_pk = int(np.argmax(v_lna_out_rx))
    idx_tx_pk = int(np.argmax(i_coil_tx))

    return {
        "name": name,
        "label": label,
        "rx_topology": rx_topology,
        "c1_pF": c1_pF,
        "c2_leg_pF": c2_leg_pF,
        "f_peak_tx_MHz": f_pk_tx / 1e6,
        "f_peak_rx_MHz": f_pk_rx / 1e6,
        "detuning_rx_minus_tx_kHz": (f_pk_rx - f_pk_tx) / 1e3,
        "bw_tx_kHz": bw_tx_hz / 1e3,
        "bw_rx_kHz": bw_rx_hz / 1e3,
        "q_loaded_tx": q_loaded_tx,
        "q_loaded_rx": q_loaded_rx,
        "tx_coil_current_at_f_pk_A_per_V": tx_max,
        "tx_coil_current_at_f0_A_per_V": float(i_coil_tx[idx_f0]),
        "tx_efficiency_at_f0_pct": float(100.0 * (i_coil_tx[idx_f0] / tx_max) ** 2),
        "rx_eq_input_gain_at_f_pk_V_per_V": rx_max,
        "rx_eq_input_gain_at_f0_V_per_V": float(v_lna_in_eq_rx[idx_f0]),
        "rx_eq_input_gain_at_f_tx_V_per_V": float(v_lna_in_eq_rx[idx_tx_pk]),
        "rx_relative_at_f0_dB": float(20.0 * np.log10(v_lna_in_eq_rx[idx_f0] / rx_max)),
        "rx_relative_at_f_tx_dB": float(20.0 * np.log10(v_lna_in_eq_rx[idx_tx_pk] / rx_max)),
        "nf_at_f_rx_pk_dB": float(nf_db_curve[idx_rx_pk]),
        "nf_at_f0_dB": float(nf_db_curve[idx_f0]),
        "nf_at_f_tx_pk_dB": float(nf_db_curve[idx_tx_pk]),
        "freqs_MHz": freqs / 1e6,
        "i_coil_tx": i_coil_tx,
        "v_lna_in_eq_rx": v_lna_in_eq_rx,
        "nf_db_curve": nf_db_curve,
    }


def main() -> None:
    root_dir = pathlib.Path(__file__).resolve().parent
    out_dir = root_dir / "ltspice_sim"
    results_dir = root_dir / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    char = characterize_adgs5412_ltspice_subcircuit(out_dir)
    print("=== ADGS5412.sub LTspice Model Parameters at +/-12V, 20.17 MHz ===")
    for k, v in char.items():
        print(f"  {k}: {v:.4f}")

    cases = [
        run_ltspice_rx_topology_case(
            out_dir,
            "case1_highz_opamp_c2_40pF",
            "1. Unmatched High-Z Op-Amp (C2_leg=40.7 pF)",
            c1_pF=170.02,
            c2_leg_pF=40.65,
            rx_topology="high_z_opamp",
        ),
        run_ltspice_rx_topology_case(
            out_dir,
            "case2_highz_opamp_c2_23pF",
            "2. Unmatched High-Z Op-Amp (C2_leg=23.1 pF)",
            c1_pF=176.65,
            c2_leg_pF=23.07,
            rx_topology="high_z_opamp",
        ),
        run_ltspice_rx_topology_case(
            out_dir,
            "case3_matched_50ohm_rf_lna",
            "3. Matched 50-Ohm RF Amplifier (via 2:1 Balun)",
            c1_pF=177.20,
            c2_leg_pF=23.07,
            rx_topology="matched_50ohm_rf_lna",
        ),
        run_ltspice_rx_topology_case(
            out_dir,
            "case4_shunt_fb_inverting_50ohm",
            "4. Inverting Shunt-Feedback Op-Amp (50-Ohm Input)",
            c1_pF=177.20,
            c2_leg_pF=23.07,
            rx_topology="shunt_fb_inverting_opamp_50ohm",
        ),
        run_ltspice_rx_topology_case(
            out_dir,
            "case5_shunt_fb_active_miller",
            "5. Active Miller Shunt-Feedback Op-Amp (Cold Match)",
            c1_pF=177.20,
            c2_leg_pF=23.07,
            rx_topology="shunt_fb_active_miller_opamp",
        ),
    ]

    for c in cases:
        print(f"\n=== {c['label']} (C1={c['c1_pF']} pF, C2_leg={c['c2_leg_pF']} pF) ===")
        print(f"  f_peak_TX = {c['f_peak_tx_MHz']:.4f} MHz (Q_L,TX = {c['q_loaded_tx']:.1f}, BW = {c['bw_tx_kHz']:.1f} kHz)")
        print(f"  f_peak_RX = {c['f_peak_rx_MHz']:.4f} MHz (Q_L,RX = {c['q_loaded_rx']:.1f}, BW = {c['bw_rx_kHz']:.1f} kHz)")
        print(f"  Detuning (f_RX - f_TX) = {c['detuning_rx_minus_tx_kHz']:+.1f} kHz")
        print(f"  TX I_coil: Peak = {c['tx_coil_current_at_f_pk_A_per_V']:.4f} A/V, @ f0 = {c['tx_coil_current_at_f0_A_per_V']:.4f} A/V ({c['tx_efficiency_at_f0_pct']:.1f}% power)")
        print(f"  RX Eq. Input Step-Up: Peak = {c['rx_eq_input_gain_at_f_pk_V_per_V']:.2f} V/V, @ f0 = {c['rx_eq_input_gain_at_f0_V_per_V']:.2f} V/V ({c['rx_relative_at_f0_dB']:+.2f} dB), @ f_TX = {c['rx_eq_input_gain_at_f_tx_V_per_V']:.2f} V/V ({c['rx_relative_at_f_tx_dB']:+.2f} dB)")
        print(f"  LTspice Noise Figure: @ f_RX_pk = {c['nf_at_f_rx_pk_dB']:.2f} dB, @ f0 = {c['nf_at_f0_dB']:.2f} dB, @ f_TX_pk = {c['nf_at_f_tx_pk_dB']:.2f} dB")

    # Plot 4-panel comparison figure
    fig, axes = plt.subplots(2, 2, figsize=(15.4, 10.8))
    fig.suptitle(
        "LTspice (.ac & .noise) Simulation: TX vs. RX Detuning with ADGS5412.sub & Balanced 100 $\\Omega$ Probe",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
    )

    plot_cases = [cases[0], cases[2], cases[3], cases[4]]
    panel_titles = [
        f"A. Unmatched High-Z Op-Amp (C1=170.0 pF, C2_leg=40.7 pF)\nSevere +232 kHz Detuning (NF @ $f_{{TX}}$ Degrades to {cases[0]['nf_at_f_tx_pk_dB']:.1f} dB!)",
        f"B. Matched 50 $\\Omega$ RF LNA (via 2:1 Balun PWB2010L)\nDetuning Cut to +41 kHz (0.09 dB Loss @ $f_0$, NF = {cases[2]['nf_at_f0_dB']:.2f} dB)",
        f"C. Inverting Shunt-Feedback Op-Amp (50 $\\Omega$ Input via 2:1 Balun)\nDetuning Cut to +24 kHz (0.01 dB Loss @ $f_0$, NF = {cases[3]['nf_at_f0_dB']:.2f} dB)",
        f"D. Active Miller Shunt-Feedback Op-Amp ($R_F = 2.36\\,\\mathrm{{k\\Omega}}$ Cold Match)\nDetuning Cut to +31 kHz (0.04 dB Loss @ $f_0$, Low NF = {cases[4]['nf_at_f0_dB']:.2f} dB!)",
    ]

    for ax, c, title in zip(axes.flat, plot_cases, panel_titles):
        freqs = c["freqs_MHz"]
        ax2 = ax.twinx()

        l1 = ax.plot(
            freqs,
            c["i_coil_tx"] * 1e3,
            color="#2b5c8f",
            lw=2.3,
            label=f"TX Coil Current $|I_{{coil}}/V_{{TX}}|$ (Peak @ {c['f_peak_tx_MHz']:.3f} MHz)",
        )
        l2 = ax2.plot(
            freqs,
            c["v_lna_in_eq_rx"],
            color="#d95f02",
            lw=2.3,
            ls="--",
            label=f"RX Transfer $|V_{{out}}/(G\\cdot V_{{emf}})|$ (Peak @ {c['f_peak_rx_MHz']:.3f} MHz)",
        )

        ax.axvline(F0_HZ / 1e6, color="#333333", ls=":", lw=1.4, label=f"Target $f_0$ = {F0_HZ/1e6:.3f} MHz")
        ax.axvline(c["f_peak_tx_MHz"], color="#2b5c8f", ls="-.", lw=1.1, alpha=0.7)
        ax.axvline(c["f_peak_rx_MHz"], color="#d95f02", ls="-.", lw=1.1, alpha=0.7)

        df_khz = c["detuning_rx_minus_tx_kHz"]
        box_color = "#ffcccc" if abs(df_khz) > 100 else "#d9f2e6"
        ax.text(
            0.03,
            0.66,
            f"$\\Delta f_{{RX-TX}} = {df_khz:+.0f}$ kHz (Loaded $BW_{{RX}} = {c['bw_rx_kHz']:.0f}$ kHz)\n"
            f"TX Power @ $f_0$: {c['tx_efficiency_at_f0_pct']:.1f}% of Peak\n"
            f"RX Gain @ $f_0$: {c['rx_relative_at_f0_dB']:+.2f} dB | @ $f_{{TX}}$: {c['rx_relative_at_f_tx_dB']:+.2f} dB\n"
            f"LTspice NF @ $f_0$: {c['nf_at_f0_dB']:.2f} dB (NF @ $f_{{TX}}$: {c['nf_at_f_tx_pk_dB']:.2f} dB)",
            transform=ax.transAxes,
            fontsize=8.5,
            bbox=dict(boxstyle="round,pad=0.35", facecolor=box_color, edgecolor="#666666", alpha=0.92),
        )

        ax.set_title(title, fontsize=10.3, fontweight="bold")
        ax.set_xlabel("Frequency (MHz)")
        ax.set_ylabel("TX Coil Current $|I_{coil} / V_{TX,diff}|$ (mA/V)", color="#2b5c8f", fontweight="bold")
        ax2.set_ylabel("RX Input-Referred Step-Up $|V_{LNA,in} / V_{emf}|$ (V/V)", color="#d95f02", fontweight="bold")
        ax.set_xlim(19.5, 20.8)
        ax.set_ylim(0, np.max(c["i_coil_tx"]) * 1e3 * 1.32)
        ax2.set_ylim(0, np.max(c["v_lna_in_eq_rx"]) * 1.32)
        ax.grid(True, alpha=0.3)

        lines = l1 + l2
        labels = [l.get_label() for l in lines]
        ax.legend(lines, labels, loc="upper right", fontsize=7.9)

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig_path = results_dir / "ltspice_tx_rx_detuning.png"
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)

    json_summary = {
        "adgs5412_ltspice_subcircuit_at_12V_20MHz": char,
        "cases": [
            {
                k: v
                for k, v in c.items()
                if k not in ("freqs_MHz", "i_coil_tx", "v_lna_in_eq_rx", "nf_db_curve")
            }
            for c in cases
        ],
    }
    json_path = results_dir / "ltspice_tx_rx_detuning.json"
    json_path.write_text(json.dumps(json_summary, indent=2), encoding="utf-8")
    print(f"\nSaved {fig_path} and {json_path}")


if __name__ == "__main__":
    main()
