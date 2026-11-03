"""LTspice & Spin-Dynamics Analysis of the Pre-Charged Inductor Trapezoidal Gradient Driver.

Evaluates the switched-inductor (asymmetric H-bridge: 2 MOSFETs + 2 Diodes) pulsed gradient
driver where a series ballast inductor L_ext >> L_grad is:
1. Pre-charged to the target current I_peak using fixed supply voltage +V_sup for a
   programmable ramp-up time t_ramp (dI/dt = (V_sup - I*R_tot) / L_tot),
2. Switched to zero voltage (freewheeling) during the pulse plateau t_flat, and
3. Switched to reverse voltage (-V_sup via regeneration diodes back to +V_sup) after the
   pulse to discharge I(t) rapidly to 0 A (automatically clamping at I = 0 A when diodes
   reverse-bias).

Outputs:
- results/inductor_trapezoid_gradient_analysis.json
- results/inductor_trapezoid_gradient_analysis.png
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.special import j1

ROOT = pathlib.Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "results"
RESULTS_DIR.mkdir(exist_ok=True)

from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
TEMP_C = 25.0
GAMMA_PROTON = 2.6752218744e8  # rad/(s*T)


def parse_ltspice_tran_ascii_raw(raw_path: pathlib.Path) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Parse an ASCII LTspice .raw file from .tran analysis."""
    text = raw_path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    n_vars = 0
    n_points = 0
    var_names: list[str] = []
    values_start = 0

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("No. Variables:"):
            n_vars = int(line.split(":", 1)[1].strip())
        elif line.startswith("No. Points:"):
            n_points = int(line.split(":", 1)[1].strip())
        elif line.startswith("Variables:"):
            for k in range(n_vars):
                parts = lines[i + 1 + k].strip().split()
                var_names.append(parts[1].lower())
            i += n_vars
        elif line.startswith("Values:"):
            values_start = i + 1
            break
        i += 1

    data = np.zeros((n_points, n_vars), dtype=np.float64)
    idx = values_start
    for p in range(n_points):
        first_parts = lines[idx].strip().split()
        val0 = float(first_parts[1])
        data[p, 0] = val0
        idx += 1
        for v in range(1, n_vars):
            val_str = lines[idx].strip()
            data[p, v] = float(val_str)
            idx += 1

    t = data[:, 0]
    out = {var_names[v]: data[:, v] for v in range(1, n_vars)}
    return t, out


def compute_trapezoid_waveform_analytical(
    t_grid: np.ndarray,
    t_start: float,
    t_ramp: float,
    t_flat: float,
    v_sup: float,
    l_tot: float,
    r_tot: float,
    v_diode: float = 0.35,
    flat_hold_voltage: float = 0.0,
) -> tuple[np.ndarray, dict]:
    """Compute exact piecewise RL current waveform for the 3-state inductor driver.

    State 1 (t_start <= t < t_start + t_ramp):
        V_applied = +v_sup
        I(t) = (v_sup / r_tot) * (1 - exp(-(t - t_start) / tau))
    State 2 (t_start + t_ramp <= t < t_start + t_ramp + t_flat):
        V_applied = flat_hold_voltage - v_diode_freewheel (if synchronous NMOS freewheel, v_fw = 0)
        I(t) = I_inf_flat + (I_peak - I_inf_flat) * exp(-(t - t_start - t_ramp) / tau)
    State 3 (t >= t_start + t_ramp + t_flat until I(t) hits 0):
        V_applied = -(v_sup + 2 * v_diode)
        I(t) = I_inf_down + (I_end_flat - I_inf_down) * exp(-(t - t_start - t_ramp - t_flat) / tau)
        Clamped at I(t) = 0 once I(t) <= 0 (automatic diode turn-off!).
    """
    tau = l_tot / r_tot
    i_inf_up = v_sup / r_tot
    i_peak = i_inf_up * (1.0 - np.exp(-t_ramp / tau))

    i_inf_flat = flat_hold_voltage / r_tot
    i_end_flat = i_inf_flat + (i_peak - i_inf_flat) * np.exp(-t_flat / tau)

    v_rev = -(v_sup + 2.0 * v_diode)
    i_inf_down = v_rev / r_tot  # negative asymptote
    # Exact ramp-down time until I(t) == 0:
    # 0 = i_inf_down + (i_end_flat - i_inf_down) * exp(-t_down / tau)
    if i_end_flat > 0:
        t_down = float(tau * np.log((i_end_flat - i_inf_down) / (-i_inf_down)))
    else:
        t_down = 0.0

    i_wave = np.zeros_like(t_grid)
    t1 = t_start + t_ramp
    t2 = t1 + t_flat
    t3 = t2 + t_down

    m_up = (t_grid >= t_start) & (t_grid < t1)
    m_flat = (t_grid >= t1) & (t_grid < t2)
    m_down = (t_grid >= t2) & (t_grid < t3)

    i_wave[m_up] = i_inf_up * (1.0 - np.exp(-(t_grid[m_up] - t_start) / tau))
    i_wave[m_flat] = i_inf_flat + (i_peak - i_inf_flat) * np.exp(-(t_grid[m_flat] - t1) / tau)
    i_wave[m_down] = np.maximum(
        0.0, i_inf_down + (i_end_flat - i_inf_down) * np.exp(-(t_grid[m_down] - t2) / tau)
    )

    droop_pct = float((1.0 - i_end_flat / max(i_peak, 1e-12)) * 100.0)
    e_peak_mJ = 0.5 * l_tot * (i_peak**2) * 1e3

    return i_wave, {
        "tau_LR_ms": tau * 1e3,
        "t_ramp_ms": t_ramp * 1e3,
        "t_flat_ms": t_flat * 1e3,
        "t_down_ms": t_down * 1e3,
        "t_total_ms": (t_ramp + t_flat + t_down) * 1e3,
        "I_peak_A": float(i_peak),
        "I_end_flat_A": float(i_end_flat),
        "plateau_droop_pct": droop_pct,
        "peak_magnetic_energy_mJ": float(e_peak_mJ),
    }


def run_inductor_gradient_analysis(work_dir: pathlib.Path) -> dict:
    """Evaluate inductor sizing, LTspice .tran verification, and Stejskal-Tanner b-value sweep."""
    # 4-layer (L2+L3+L4, 1 oz Cu) gradient coil parameters:
    g_eff_t_per_m_per_a = 89.005e-3  # 89.01 mT/m/A
    l_grad_h = 743.17e-9  # 0.743 uH
    r_grad_ohm = 0.4846  # 484.6 mOhm
    r_sense_ohm = 0.050  # 50 mOhm current sense resistor
    r_sw_leads_ohm = 0.0654  # 2x low-Rds(on) MOSFETs (2x 15 mOhm) + leads (35.4 mOhm)
    r_base_ohm = r_grad_ohm + r_sense_ohm + r_sw_leads_ohm  # 0.600 Ohm before L_ext DCR

    d_water_m2_s = 2.30e-9
    r_sample_m = 2.10e-3
    big_delta_s = 15.0e-3  # 15 ms pulse separation
    v_sup = 5.0  # Fixed +5.0 V precharge/discharge rail (or +12.0 V)

    # Let's compare both V_sup = 5.0 V and V_sup = 12.0 V across commercial power inductors
    # Realistic DCR values for shielded high-current drum/toroid inductors (I_sat >= 4.5 A):
    inductor_catalog = [
        {"L_mH": 0.47, "R_L_ohm": 0.060, "part_example": "Bourns SRR1210-471M / Coilcraft MSS1278-474 (470 uH, 4.5 A)"},
        {"L_mH": 1.00, "R_L_ohm": 0.090, "part_example": "Bourns SRR1210-102M / Wurth WE-PD 1.0 mH (90 mOhm, 4.0 A)"},
        {"L_mH": 2.20, "R_L_ohm": 0.140, "part_example": "Murata 1422455C / Toroid 2.2 mH (140 mOhm, 4.5 A)"},
        {"L_mH": 4.70, "R_L_ohm": 0.220, "part_example": "Hammond / Toroid 4.7 mH (220 mOhm, 4.5 A)"},
        {"L_mH": 10.00, "R_L_ohm": 0.350, "part_example": "High-Q Toroid 10.0 mH (350 mOhm, 4.0 A)"},
    ]

    # Target trapezoid plateau duration t_flat = 2.0 ms (so total width with ramps is ~2.5 - 3.5 ms)
    t_flat_s = 2.0e-3
    t_grid = np.linspace(0.0, 22.0e-3, 11001)
    dt = t_grid[1] - t_grid[0]

    inductor_sweep_results = {}

    for v_rail in [5.0, 12.0]:
        rail_key = f"Vsup_{v_rail:.0f}V"
        inductor_sweep_results[rail_key] = {}

        for item in inductor_catalog:
            l_ext_h = item["L_mH"] * 1e-3
            l_tot_h = l_ext_h + l_grad_h
            r_tot_ohm = r_base_ohm + item["R_L_ohm"]
            tau_s = l_tot_h / r_tot_ohm

            # 1. What ramp time t_ramp is needed to reach I_peak = 3.0 A from v_rail?
            i_target = 3.0
            i_max_dc = v_rail / r_tot_ohm
            if i_target < 0.98 * i_max_dc:
                t_ramp_3A_s = float(-tau_s * np.log(1.0 - i_target / i_max_dc))
            else:
                t_ramp_3A_s = float("nan")

            # 2. Sweep t_ramp to find exact t_ramp and I_peak needed for 50% and 90% water echo attenuation
            # with t_flat = 2.0 ms and Delta = 15.0 ms (using synchronous active freewheeling v_fw = 0):
            t_ramp_max = float(-tau_s * np.log(1.0 - min(0.95, 7.5 / i_max_dc)))
            t_ramp_candidates = np.linspace(0.02e-3, min(3.5e-3, t_ramp_max), 90)
            b_vals = []
            i_peaks = []
            q_areas = []
            t_downs = []
            droops = []

            for tr in t_ramp_candidates:
                i1, m1 = compute_trapezoid_waveform_analytical(
                    t_grid, 0.5e-3, tr, t_flat_s, v_rail, l_tot_h, r_tot_ohm
                )
                i2, _ = compute_trapezoid_waveform_analytical(
                    t_grid, 0.5e-3 + big_delta_s, tr, t_flat_s, v_rail, l_tot_h, r_tot_ohm
                )
                g_net = g_eff_t_per_m_per_a * (i1 - i2)
                k_t = GAMMA_PROTON * np.cumsum(g_net) * dt
                b_val = float(np.trapezoid(k_t**2, t_grid))
                b_vals.append(b_val)
                i_peaks.append(m1["I_peak_A"])
                q_areas.append(float(np.trapezoid(i1, t_grid)))
                t_downs.append(m1["t_down_ms"])
                droops.append(m1["plateau_droop_pct"])

            b_arr = np.array(b_vals)
            atten_arr = np.exp(-b_arr * d_water_m2_s)

            # Interpolate t_ramp and I_peak for 50% (E/E0 = 0.5) and 90% (E/E0 = 0.1) attenuation:
            b_50 = -np.log(0.50) / d_water_m2_s
            b_90 = -np.log(0.10) / d_water_m2_s

            t_ramp_50_ms = float(np.interp(b_50, b_arr, t_ramp_candidates * 1e3)) if b_arr[-1] >= b_50 else float("nan")
            i_peak_50_A = float(np.interp(b_50, b_arr, i_peaks)) if b_arr[-1] >= b_50 else float("nan")
            t_down_50_ms = float(np.interp(b_50, b_arr, t_downs)) if b_arr[-1] >= b_50 else float("nan")

            t_ramp_90_ms = float(np.interp(b_90, b_arr, t_ramp_candidates * 1e3)) if b_arr[-1] >= b_90 else float("nan")
            i_peak_90_A = float(np.interp(b_90, b_arr, i_peaks)) if b_arr[-1] >= b_90 else float("nan")
            t_down_90_ms = float(np.interp(b_90, b_arr, t_downs)) if b_arr[-1] >= b_90 else float("nan")

            inductor_sweep_results[rail_key][f"{item['L_mH']:.2f}mH"] = {
                "L_ext_mH": item["L_mH"],
                "R_L_mOhm": item["R_L_ohm"] * 1e3,
                "R_tot_mOhm": r_tot_ohm * 1e3,
                "tau_LR_ms": tau_s * 1e3,
                "plateau_droop_in_2ms_pct": float((1.0 - np.exp(-t_flat_s / tau_s)) * 100.0),
                "t_ramp_for_3A_ms": t_ramp_3A_s * 1e3,
                "t_ramp_for_50pct_atten_ms": t_ramp_50_ms,
                "I_peak_for_50pct_atten_A": i_peak_50_A,
                "t_down_for_50pct_atten_ms": t_down_50_ms,
                "t_ramp_for_90pct_atten_ms": t_ramp_90_ms,
                "I_peak_for_90pct_atten_A": i_peak_90_A,
                "t_down_for_90pct_atten_ms": t_down_90_ms,
                "part_example": item["part_example"],
                "sweep_t_ramp_ms": (t_ramp_candidates * 1e3).tolist(),
                "sweep_I_peak_A": i_peaks,
                "sweep_atten_E_E0": atten_arr.tolist(),
            }

    # 3. Run LTspice .tran Simulation of the Asymmetric Half-Bridge (2-MOSFET + 2-Diode)
    # Switched-Inductor Trapezoidal Gradient Driver for L_ext = 2.2 mH (and 4.7 mH), V_sup = 5.0 V (or 12.0 V)
    # Let's simulate V_sup = 5.0 V with L_ext = 2.2 mH (tau_LR = 2.97 ms) and L_ext = 4.7 mH (tau_LR = 5.73 ms),
    # plus Flat-Top PWM Hold mode on L_ext = 2.2 mH!
    l_ext_nom = 2.2e-3
    r_l_ext_nom = 0.140
    l_ext_hi = 4.7e-3
    r_l_ext_hi = 0.220

    # With V_sup = 5.0 V, L_ext = 2.2 mH (R_tot = 0.740 Ohm, I_max = 6.76 A, tau = 2.974 ms):
    # To reach I_peak = 3.00 A, t_ramp = -2.974 ms * ln(1 - 3.00 / 6.757) = 1.747 ms (at V_sup = 5V)
    # Or with V_sup = 12.0 V (I_max = 16.22 A, tau = 2.974 ms):
    # To reach I_peak = 3.00 A, t_ramp = -2.974 ms * ln(1 - 3.00 / 16.216) = 0.6095 ms!
    # Look how clean V_sup = 12.0 V is: t_ramp = 0.610 ms, t_flat = 2.000 ms, t_down = 0.365 ms -> total pulse width = 2.975 ms!
    v_sup_tran = 12.0
    r_tot_2p2 = r_base_ohm + r_l_ext_nom  # 0.740 Ohm
    tau_2p2 = (l_ext_nom + l_grad_h) / r_tot_2p2
    t_ramp_2p2 = float(-tau_2p2 * np.log(1.0 - 3.0 / (v_sup_tran / r_tot_2p2)))  # 0.6095 ms
    t_flat_2p2 = 2.0e-3
    t_s2_2p2 = t_ramp_2p2 + t_flat_2p2  # S2 stays ON for ramp + flat, then turns OFF to apply -12V!

    r_tot_4p7 = r_base_ohm + r_l_ext_hi  # 0.820 Ohm
    tau_4p7 = (l_ext_hi + l_grad_h) / r_tot_4p7
    t_ramp_4p7 = float(-tau_4p7 * np.log(1.0 - 3.0 / (v_sup_tran / r_tot_4p7)))  # 1.320 ms
    t_flat_4p7 = 2.0e-3
    t_s2_4p7 = t_ramp_4p7 + t_flat_4p7

    # Also simulate Circuit 3: L_ext = 2.2 mH with active flat-top hold voltage V_hold = I_peak * R_tot = 2.22 V
    # during the 2.0 ms plateau so there is 0% droop during the flat top!
    v_hold_2p2 = 3.0 * r_tot_2p2  # 2.22 V

    net_tran = f"""* Switched-Inductor Trapezoidal Pulsed Gradient Driver (Asymmetric Half-Bridge)
.options temp={TEMP_C}
V_SUP v_sup 0 DC {v_sup_tran}

* ==============================================================================
* Circuit 1: L_ext = 2.2 mH (Zero-Voltage Freewheel Plateau, V_sup = 12 V)
* State 1 (0 <= dt < {t_ramp_2p2*1e3:.4f} ms): S1=ON, S2=ON -> V_AB = +12 V (Ramp Up to 3.0 A)
* State 2 ({t_ramp_2p2*1e3:.4f} ms <= dt < {t_s2_2p2*1e3:.4f} ms): S1=OFF, S2=ON, S_FW=ON -> V_AB = 0 V (Plateau)
* State 3 (dt >= {t_s2_2p2*1e3:.4f} ms): S1=OFF, S2=OFF, S_FW=OFF -> D1 & D2 conduct into +12V -> V_AB = -12.7 V (Ramp Down to 0 A!)
* ==============================================================================
S_TOP1 v_sup node_a1 ctrl_s1_a 0 SW_MOS
S_FW1 0 node_a1 ctrl_fw_a 0 SW_MOS
D_BOT1 0 node_a1 D_SCHOTTKY
L_EXT1 node_a1 n_mid1 {l_ext_nom} Rser={r_l_ext_nom}
L_GRAD1 n_mid1 n_grad1 {l_grad_h} Rser={r_grad_ohm}
R_LEADS1 n_grad1 node_b1 {r_sw_leads_ohm - 0.030:.6f}
S_BOT1 node_b1 sense1 ctrl_s2_a 0 SW_MOS
R_SENSE1 sense1 0 {r_sense_ohm}
D_TOP1 node_b1 v_sup D_SCHOTTKY

* ==============================================================================
* Circuit 2: L_ext = 4.7 mH (Zero-Voltage Freewheel Plateau, V_sup = 12 V)
* ==============================================================================
S_TOP2 v_sup node_a2 ctrl_s1_b 0 SW_MOS
S_FW2 0 node_a2 ctrl_fw_b 0 SW_MOS
D_BOT2 0 node_a2 D_SCHOTTKY
L_EXT2 node_a2 n_mid2 {l_ext_hi} Rser={r_l_ext_hi}
L_GRAD2 n_mid2 n_grad2 {l_grad_h} Rser={r_grad_ohm}
R_LEADS2 n_grad2 node_b2 {r_sw_leads_ohm - 0.030:.6f}
S_BOT2 node_b2 sense2 ctrl_s2_b 0 SW_MOS
R_SENSE2 sense2 0 {r_sense_ohm}
D_TOP2 node_b2 v_sup D_SCHOTTKY

* ==============================================================================
* Circuit 3: L_ext = 2.2 mH with I*R Hold Compensation (V_hold = {v_hold_2p2:.3f} V during plateau -> Flat-Top Trapezoid!)
* ==============================================================================
V_HOLD v_hold 0 DC {v_hold_2p2}
S_TOP3 v_sup node_a3 ctrl_s1_a 0 SW_MOS
S_HOLD3 v_hold node_a3 ctrl_fw_a 0 SW_MOS
D_BOT3 0 node_a3 D_SCHOTTKY
L_EXT3 node_a3 n_mid3 {l_ext_nom} Rser={r_l_ext_nom}
L_GRAD3 n_mid3 n_grad3 {l_grad_h} Rser={r_grad_ohm}
R_LEADS3 n_grad3 node_b3 {r_sw_leads_ohm - 0.030:.6f}
S_BOT3 node_b3 sense3 ctrl_s2_a 0 SW_MOS
R_SENSE3 sense3 0 {r_sense_ohm}
D_TOP3 node_b3 v_sup D_SCHOTTKY

* Pulse 1 at t = 0.5 ms, Pulse 2 at t = 6.5 ms (180-deg RF pulse at t = 5.5 ms)
V_S1A_P1 s1a_p1 0 PULSE(0 5 0.5m 50n 50n {t_ramp_2p2} 50m)
V_S1A_P2 s1a_p2 0 PULSE(0 5 6.5m 50n 50n {t_ramp_2p2} 50m)
B_S1A ctrl_s1_a 0 V=V(s1a_p1)+V(s1a_p2)

V_FWA_P1 fwa_p1 0 PULSE(0 5 {0.5e-3 + t_ramp_2p2} 50n 50n {t_flat_2p2} 50m)
V_FWA_P2 fwa_p2 0 PULSE(0 5 {6.5e-3 + t_ramp_2p2} 50n 50n {t_flat_2p2} 50m)
B_FWA ctrl_fw_a 0 V=V(fwa_p1)+V(fwa_p2)

V_S2A_P1 s2a_p1 0 PULSE(0 5 0.5m 50n 50n {t_s2_2p2} 50m)
V_S2A_P2 s2a_p2 0 PULSE(0 5 6.5m 50n 50n {t_s2_2p2} 50m)
B_S2A ctrl_s2_a 0 V=V(s2a_p1)+V(s2a_p2)

* Control signals for Circuit 2 (4.7 mH)
V_S1B_P1 s1b_p1 0 PULSE(0 5 0.5m 50n 50n {t_ramp_4p7} 50m)
V_S1B_P2 s1b_p2 0 PULSE(0 5 6.5m 50n 50n {t_ramp_4p7} 50m)
B_S1B ctrl_s1_b 0 V=V(s1b_p1)+V(s1b_p2)

V_FWB_P1 fwb_p1 0 PULSE(0 5 {0.5e-3 + t_ramp_4p7} 50n 50n {t_flat_4p7} 50m)
V_FWB_P2 fwb_p2 0 PULSE(0 5 {6.5e-3 + t_ramp_4p7} 50n 50n {t_flat_4p7} 50m)
B_FWB ctrl_fw_b 0 V=V(fwb_p1)+V(fwb_p2)

V_S2B_P1 s2b_p1 0 PULSE(0 5 0.5m 50n 50n {t_s2_4p7} 50m)
V_S2B_P2 s2b_p2 0 PULSE(0 5 6.5m 50n 50n {t_s2_4p7} 50m)
B_S2B ctrl_s2_b 0 V=V(s2b_p1)+V(s2b_p2)

.model SW_MOS SW(Ron=15m Roff=10Meg Vt=2.5 Vh=0.1)
.model D_SCHOTTKY D(Is=1e-6 Rs=0.02 N=1.05)
.tran 0 12m 0 2u
.end
"""
    cir_path = work_dir / "inductor_trapezoid_tran.cir"
    cir_path.write_text(net_tran, encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir_path)], check=True)
    t_tran, d_tran = parse_ltspice_tran_ascii_raw(cir_path.with_suffix(".raw"))

    i_2p2_fw = d_tran["i(l_grad1)"]
    v_ab_2p2 = d_tran["v(node_a1)"] - d_tran["v(node_b1)"]
    i_4p7_fw = d_tran["i(l_grad2)"]
    i_2p2_flat = d_tran["i(l_grad3)"]

    # Compute spin-echo phase accrual and residual charge mismatch Q1 - Q2 at t_echo = 11.5 ms
    # (180-deg RF pulse at t_180 = 5.5 ms):
    sign_refocus = np.where(t_tran < 5.5e-3, +1.0, -1.0)
    dt_arr = np.gradient(t_tran)

    q_net_2p2_fw = np.cumsum(i_2p2_fw * sign_refocus * dt_arr)
    q_net_4p7_fw = np.cumsum(i_4p7_fw * sign_refocus * dt_arr)
    q_net_2p2_flat = np.cumsum(i_2p2_flat * sign_refocus * dt_arr)

    def cylinder_echo_coherence(q_res_a_s: float) -> float:
        k_res_rad_per_m = GAMMA_PROTON * g_eff_t_per_m_per_a * abs(q_res_a_s)
        arg = k_res_rad_per_m * r_sample_m
        if arg < 1e-9:
            return 1.0
        return float(abs(2.0 * j1(arg) / arg))

    return {
        "inductor_sweep": inductor_sweep_results,
        "ltspice_tran": {
            "t_ms": (t_tran * 1e3).tolist(),
            "i_2p2mH_freewheel_A": i_2p2_fw.tolist(),
            "v_ab_2p2mH_V": v_ab_2p2.tolist(),
            "i_4p7mH_freewheel_A": i_4p7_fw.tolist(),
            "i_2p2mH_flattop_A": i_2p2_flat.tolist(),
            "q_net_2p2mH_freewheel_mAs": (q_net_2p2_fw * 1e3).tolist(),
            "q_net_4p7mH_freewheel_mAs": (q_net_4p7_fw * 1e3).tolist(),
            "q_net_2p2mH_flattop_mAs": (q_net_2p2_flat * 1e3).tolist(),
            "summary_metrics": {
                "L_2p2mH_freewheel": {
                    "t_ramp_ms": t_ramp_2p2 * 1e3,
                    "t_flat_ms": t_flat_2p2 * 1e3,
                    "I_peak_A": float(np.max(i_2p2_fw)),
                    "I_end_flat_A": float(
                        i_2p2_fw[int(np.argmin(np.abs(t_tran - (0.5e-3 + t_s2_2p2))))]
                    ),
                    "Q1_mAs": float(np.max(q_net_2p2_fw) * 1e3),
                    "residual_dQ_mAs": float(q_net_2p2_fw[-1] * 1e3),
                    "echo_coherence": cylinder_echo_coherence(float(q_net_2p2_fw[-1])),
                },
                "L_4p7mH_freewheel": {
                    "t_ramp_ms": t_ramp_4p7 * 1e3,
                    "t_flat_ms": t_flat_4p7 * 1e3,
                    "I_peak_A": float(np.max(i_4p7_fw)),
                    "I_end_flat_A": float(
                        i_4p7_fw[int(np.argmin(np.abs(t_tran - (0.5e-3 + t_s2_4p7))))]
                    ),
                    "Q1_mAs": float(np.max(q_net_4p7_fw) * 1e3),
                    "residual_dQ_mAs": float(q_net_4p7_fw[-1] * 1e3),
                    "echo_coherence": cylinder_echo_coherence(float(q_net_4p7_fw[-1])),
                },
                "L_2p2mH_flattop_hold": {
                    "t_ramp_ms": t_ramp_2p2 * 1e3,
                    "t_flat_ms": t_flat_2p2 * 1e3,
                    "I_peak_A": float(np.max(i_2p2_flat)),
                    "I_end_flat_A": float(
                        i_2p2_flat[int(np.argmin(np.abs(t_tran - (0.5e-3 + t_s2_2p2))))]
                    ),
                    "Q1_mAs": float(np.max(q_net_2p2_flat) * 1e3),
                    "residual_dQ_mAs": float(q_net_2p2_flat[-1] * 1e3),
                    "echo_coherence": cylinder_echo_coherence(float(q_net_2p2_flat[-1])),
                },
            },
        },
    }


def make_plots(res: dict, out_png: pathlib.Path) -> None:
    """Create 4-panel figure analyzing the Switched-Inductor Trapezoidal Gradient Driver."""
    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.5), dpi=160)
    tr = res["ltspice_tran"]
    t_ms = np.array(tr["t_ms"])

    # Panel (a): LTspice .tran Current Waveforms I(t) for PGSE Pulse Pair
    ax = axes[0, 0]
    ax.plot(
        t_ms,
        tr["i_2p2mH_freewheel_A"],
        color="#1f77b4",
        lw=2.3,
        label=r"$L_{\mathrm{ext}}=2.2\,\mathrm{mH}$ ($0\,\mathrm{V}$ Freewheel, $t_{\mathrm{ramp}}=0.61\,\mathrm{ms}$)",
    )
    ax.plot(
        t_ms,
        tr["i_4p7mH_freewheel_A"],
        color="#2ca02c",
        lw=2.1,
        ls="--",
        label=r"$L_{\mathrm{ext}}=4.7\,\mathrm{mH}$ ($0\,\mathrm{V}$ Freewheel, $t_{\mathrm{ramp}}=1.32\,\mathrm{ms}$)",
    )
    ax.plot(
        t_ms,
        tr["i_2p2mH_flattop_A"],
        color="#d62728",
        lw=2.0,
        ls="-.",
        label=r"$L_{\mathrm{ext}}=2.2\,\mathrm{mH}$ ($V_{\mathrm{hold}}=I R_{\mathrm{tot}}=2.22\,\mathrm{V}$ Flat-Top)",
    )
    ax.axvline(5.5, color="#9467bd", ls=":", lw=1.6, label=r"$180^\circ$ RF Refocusing Pulse ($t=5.5\,\mathrm{ms}$)")
    ax.set_title(r"(a) LTspice .tran: Pre-Charged Inductor Trapezoidal Pulses ($V_{\mathrm{sup}}=12\,\mathrm{V}$)", fontsize=11, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel(r"Gradient Coil Current $I_{\mathrm{grad}}(t)$ [A]")
    ax.set_xlim(0, 11.5)
    ax.set_ylim(-0.15, 3.4)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8.3)

    # Panel (b): Applied Bridge Voltage V_AB(t) & Net Spin Phase Integral Q_net(t)
    ax = axes[0, 1]
    ax2 = ax.twinx()
    l1 = ax.plot(
        t_ms,
        tr["v_ab_2p2mH_V"],
        color="#ff7f0e",
        lw=1.6,
        alpha=0.85,
        label=r"Bridge Voltage $V_{AB}(t)$ ($+12\,\mathrm{V} \to 0\,\mathrm{V} \to -12.7\,\mathrm{V}$)",
    )
    l2 = ax2.plot(
        t_ms,
        tr["q_net_2p2mH_freewheel_mAs"],
        color="#1f77b4",
        lw=2.3,
        label=r"Net Phase Integral $Q_{\mathrm{net}}(t)$ ($2.2\,\mathrm{mH}$ Freewheel: $\Delta Q = 0.00\,\mathrm{mAs}$)",
    )
    l3 = ax2.plot(
        t_ms,
        tr["q_net_2p2mH_flattop_mAs"],
        color="#d62728",
        lw=2.0,
        ls="-.",
        label=r"Net Phase Integral $Q_{\mathrm{net}}(t)$ ($2.2\,\mathrm{mH}$ Flat-Top: $\Delta Q = 0.00\,\mathrm{mAs}$)",
    )
    ax.axvline(5.5, color="#9467bd", ls=":", lw=1.4)
    ax.set_title(r"(b) 3-State Bridge Voltage $V_{AB}(t)$ & Exact Spin-Echo Refocusing ($Q_1 = Q_2$)", fontsize=11, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel(r"Applied Bridge Voltage $V_{AB}(t)$ [V]", color="#ff7f0e")
    ax2.set_ylabel(r"Net Effective Charge $Q_{\mathrm{net}}(t) = \int s(t) I(t)\,dt$ [mA$\cdot$s]", color="#1f77b4")
    ax.set_xlim(0, 11.5)
    ax.set_ylim(-15, 16)
    ax2.set_ylim(-0.5, 9.6)
    ax.grid(True, alpha=0.3)
    lines = l1 + l2 + l3
    labels = [l.get_label() for l in lines]
    ax.legend(lines, labels, loc="upper right", fontsize=8.0)

    # Panel (c): Water Diffusion Attenuation E/E0 vs. Programmable Ramp Time t_ramp (at V_sup = 12 V)
    ax = axes[1, 0]
    sw12 = res["inductor_sweep"]["Vsup_12V"]
    colors = {"0.47mH": "#7f7f7f", "1.00mH": "#ff7f0e", "2.20mH": "#1f77b4", "4.70mH": "#2ca02c", "10.00mH": "#9467bd"}
    for k, d in sw12.items():
        ax.plot(
            d["sweep_t_ramp_ms"],
            d["sweep_atten_E_E0"],
            lw=2.2,
            color=colors.get(k, "#000000"),
            label=(
                f"$L_{{\\mathrm{{ext}}}}={d['L_ext_mH']:.2f}\\,\\mathrm{{mH}}$ "
                f"($\\tau_{{LR}}={d['tau_LR_ms']:.1f}\\,\\mathrm{{ms}}$, "
                f"$t_{{\\mathrm{{ramp}},50\\%}}={d['t_ramp_for_50pct_atten_ms']:.2f}\\,\\mathrm{{ms}}$)"
            ),
        )
    ax.axhline(0.50, color="gray", ls=":", lw=1.2)
    ax.axhline(0.10, color="gray", ls=":", lw=1.2)
    ax.set_title(r"(c) PGSE Water Diffusion Decay vs. Digital Ramp Time $t_{\mathrm{ramp}}$ ($V_{\mathrm{sup}}=12\,\mathrm{V}, t_{\mathrm{flat}}=2\,\mathrm{ms}$)", fontsize=11, fontweight="bold")
    ax.set_xlabel(r"Programmable Pre-Charge Ramp Duration $t_{\mathrm{ramp}}$ [ms]")
    ax.set_ylabel(r"Water Diffusion Echo Attenuation $E / E_0 = \exp(-b D)$")
    ax.set_xlim(0, 2.5)
    ax.set_ylim(0.0, 1.05)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8.3)

    # Panel (d): Water Diffusion Attenuation E/E0 vs. Peak Current I_peak (comparing L_ext values)
    ax = axes[1, 1]
    for k, d in sw12.items():
        ax.plot(
            d["sweep_I_peak_A"],
            d["sweep_atten_E_E0"],
            lw=2.2,
            color=colors.get(k, "#000000"),
            label=(
                f"$L_{{\\mathrm{{ext}}}}={d['L_ext_mH']:.2f}\\,\\mathrm{{mH}}$ "
                f"(droop {d['plateau_droop_in_2ms_pct']:.0f}% in 2 ms, "
                f"$I_{{50\\%}}={d['I_peak_for_50pct_atten_A']:.2f}\\,\\mathrm{{A}}$)"
            ),
        )
    ax.axhline(0.50, color="gray", ls=":", lw=1.2)
    ax.axhline(0.10, color="gray", ls=":", lw=1.2)
    ax.set_title(r"(d) PGSE Water Diffusion Decay vs. Peak Current $I_{\mathrm{peak}}$ ($t_{\mathrm{flat}}=2\,\mathrm{ms}, \Delta=15\,\mathrm{ms}$)", fontsize=11, fontweight="bold")
    ax.set_xlabel(r"Pre-Charged Inductor Peak Current $I_{\mathrm{peak}}$ [A]")
    ax.set_ylabel(r"Water Diffusion Echo Attenuation $E / E_0 = \exp(-b D)$")
    ax.set_xlim(0, 5.0)
    ax.set_ylim(0.0, 1.05)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8.3)

    fig.tight_layout()
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="ltspice_ind_grad_") as tmp:
        work_dir = pathlib.Path(tmp)
        res = run_inductor_gradient_analysis(work_dir)

    out_png = RESULTS_DIR / "inductor_trapezoid_gradient_analysis.png"
    make_plots(res, out_png)

    # Save compact JSON summary
    summary = {
        "inductor_sweep_Vsup_12V": {
            k: { key: val for key, val in v.items() if not key.startswith("sweep_") }
            for k, v in res["inductor_sweep"]["Vsup_12V"].items()
        },
        "inductor_sweep_Vsup_5V": {
            k: { key: val for key, val in v.items() if not key.startswith("sweep_") }
            for k, v in res["inductor_sweep"]["Vsup_5V"].items()
        },
        "ltspice_tran_summary": res["ltspice_tran"]["summary_metrics"],
    }
    out_json = RESULTS_DIR / "inductor_trapezoid_gradient_analysis.json"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved {out_json} and {out_png}")


if __name__ == "__main__":
    main()
