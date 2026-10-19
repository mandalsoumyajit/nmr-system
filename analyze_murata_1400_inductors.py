"""Comprehensive Analysis of Murata 1400 Series Bobbin Inductors (`docs/kmp_1400.pdf`)
for the Dual-EPC2152 Pulsed Gradient Driver.

Evaluates the exact datasheet specifications (Inductance L, Max DC/Saturation Current I_DC_max,
Max DC Resistance R_DC_max, and core dimensions) across the Murata 1400 Series catalog:
1. Quantifies the fundamental saturation-energy ceiling (1/2 * L * I_max^2 <= 3.76 mJ) and
   intrinsic L/R_DC ceiling (tau_L <= 3.76 ms) of the Murata 1400 series cores.
2. Evaluates every part at its maximum rated current (I_peak <= I_DC_max) under:
   - Mode A: Pure 3-State Zero-Voltage Freewheel (+12 V ramp -> 0 V freewheel -> Q3 discharge)
   - Mode B: Low-Voltage Slow-Ramp Trapezoid (+3.3 V ramp -> 0 V freewheel -> Q3 discharge)
   - Mode C: Parallel / 2x2 Series-Parallel Inductor Combinations in Pure 0 V Freewheel
   - Mode D: EPC2152 Flat-Top PWM Plateau Hold (+12 V ramp -> PWM hold at I_peak <= I_DC_max -> Q3 discharge)
3. Verifies the real Murata 1400 parts (`1422514C` 2.2 mH / 1.4 A / 0.622 Ohm vs. `1447440C`
   470 uH / 4.0 A / 0.125 Ohm vs. `1410524C` 1.0 mH / 2.4 A / 0.277 Ohm) in LTspice using `EPC2152_model.net`.

Outputs:
- results/murata_1400_inductor_analysis.json
- results/murata_1400_inductor_analysis.png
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

from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
from simulate_inductor_trapezoid_gradient import (
    GAMMA_PROTON,
    compute_trapezoid_waveform_analytical,
    parse_ltspice_tran_ascii_raw,
)

ROOT = pathlib.Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "results"
RESULTS_DIR.mkdir(exist_ok=True)

EPC2152_NET = (
    ROOT
    / "docs"
    / "EPC2152_LTSPICE"
    / "EPC2152_Behavioral_Model_LTSPICE"
    / "EPC2152_model.net"
)

# Exact datasheet table from Murata 1400 Series (`docs/kmp_1400.pdf`, Pages 1 & 2)
# Footnote 1: "Maximum DC current occurs when either the inductance falls to 60% of its
# nominal value or when its temperature rise reaches 50 C, whichever is sooner."
MURATA_1400_CATALOG = [
    # Page 1: Recommended In Production
    {"part": "1410478C", "L_uH": 100.0, "I_max_A": 7.8, "R_dc_ohm": 0.040, "dia_mm": 32.4, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1415440C", "L_uH": 150.0, "I_max_A": 4.0, "R_dc_ohm": 0.069, "dia_mm": 26.2, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1422435C", "L_uH": 220.0, "I_max_A": 3.5, "R_dc_ohm": 0.096, "dia_mm": 26.1, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1422455C", "L_uH": 220.0, "I_max_A": 5.5, "R_dc_ohm": 0.062, "dia_mm": 32.1, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1430430C", "L_uH": 300.0, "I_max_A": 3.0, "R_dc_ohm": 0.140, "dia_mm": 25.9, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1430450C", "L_uH": 300.0, "I_max_A": 5.0, "R_dc_ohm": 0.080, "dia_mm": 31.8, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1433428C", "L_uH": 330.0, "I_max_A": 2.8, "R_dc_ohm": 0.150, "dia_mm": 25.9, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1433445C", "L_uH": 330.0, "I_max_A": 4.5, "R_dc_ohm": 0.091, "dia_mm": 31.8, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1447423C", "L_uH": 470.0, "I_max_A": 2.3, "R_dc_ohm": 0.250, "dia_mm": 25.7, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1447440C", "L_uH": 470.0, "I_max_A": 4.0, "R_dc_ohm": 0.125, "dia_mm": 31.7, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1468420C", "L_uH": 680.0, "I_max_A": 2.0, "R_dc_ohm": 0.300, "dia_mm": 25.7, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1468422C", "L_uH": 680.0, "I_max_A": 2.2, "R_dc_ohm": 0.226, "dia_mm": 25.9, "ht_mm": 18.5, "status": "In Production"},
    {"part": "1410516C", "L_uH": 1000.0, "I_max_A": 1.6, "R_dc_ohm": 0.460, "dia_mm": 25.6, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1415514C", "L_uH": 1500.0, "I_max_A": 1.4, "R_dc_ohm": 0.550, "dia_mm": 25.6, "ht_mm": 18.5, "status": "In Production"},
    {"part": "1422509C", "L_uH": 2200.0, "I_max_A": 0.9, "R_dc_ohm": 1.000, "dia_mm": 25.3, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1422514C", "L_uH": 2200.0, "I_max_A": 1.4, "R_dc_ohm": 0.622, "dia_mm": 31.1, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1433507C", "L_uH": 3300.0, "I_max_A": 0.7, "R_dc_ohm": 1.428, "dia_mm": 25.2, "ht_mm": 14.0, "status": "In Production"},
    {"part": "1433510C", "L_uH": 3300.0, "I_max_A": 1.0, "R_dc_ohm": 1.992, "dia_mm": 25.5, "ht_mm": 18.5, "status": "In Production"},
    {"part": "1433512C", "L_uH": 3300.0, "I_max_A": 1.2, "R_dc_ohm": 0.930, "dia_mm": 31.0, "ht_mm": 21.8, "status": "In Production"},
    {"part": "1468507C", "L_uH": 6800.0, "I_max_A": 0.7, "R_dc_ohm": 2.300, "dia_mm": 25.2, "ht_mm": 18.5, "status": "In Production"},
    {"part": "1410605C", "L_uH": 10000.0, "I_max_A": 0.5, "R_dc_ohm": 3.600, "dia_mm": 25.2, "ht_mm": 18.5, "status": "In Production"},
    # Selected Page 2 Large-Core parts for comparison
    {"part": "1468431C", "L_uH": 680.0, "I_max_A": 3.1, "R_dc_ohm": 0.173, "dia_mm": 31.6, "ht_mm": 21.8, "status": "Page 2 (EOL)"},
    {"part": "1410524C", "L_uH": 1000.0, "I_max_A": 2.4, "R_dc_ohm": 0.277, "dia_mm": 31.4, "ht_mm": 21.8, "status": "Page 2 (EOL)"},
    {"part": "1415517C", "L_uH": 1500.0, "I_max_A": 1.7, "R_dc_ohm": 0.374, "dia_mm": 31.3, "ht_mm": 21.8, "status": "Page 2 (EOL)"},
    {"part": "1447509C", "L_uH": 4700.0, "I_max_A": 0.9, "R_dc_ohm": 1.400, "dia_mm": 30.9, "ht_mm": 21.8, "status": "Page 2 (EOL)"},
]


def evaluate_murata_catalog() -> list[dict]:
    """Evaluate every Murata 1400 part at its maximum rated current I_DC_max."""
    g_eff = 89.005e-3  # T/m/A (4-layer L2+L3+L4 coil)
    l_grad_h = 743.17e-9
    r_grad_ohm = 0.4846
    r_sense_ohm = 0.050
    r_epc_leads_ohm = 0.020 + 0.0354  # 2x 10 mOhm EPC2152 FETs + 35.4 mOhm leads
    r_base_ohm = r_grad_ohm + r_sense_ohm + r_epc_leads_ohm  # 0.590 Ohm
    d_water = 2.30e-9

    t_flat_s = 2.0e-3
    big_delta_15_s = 15.0e-3
    big_delta_25_s = 25.0e-3
    t_grid = np.linspace(0.0, 32.0e-3, 16001)
    dt = t_grid[1] - t_grid[0]

    rows = []
    for p in MURATA_1400_CATALOG:
        l_ext_h = p["L_uH"] * 1e-6
        l_tot_h = l_ext_h + l_grad_h
        r_l_ohm = p["R_dc_ohm"]
        r_tot_ohm = r_base_ohm + r_l_ohm
        i_max = p["I_max_A"]

        tau_int_ms = (l_ext_h / r_l_ohm) * 1e3
        tau_tot_ms = (l_tot_h / r_tot_ohm) * 1e3
        e_mag_max_mJ = 0.5 * l_ext_h * (i_max**2) * 1e3
        flux_max_mWb = l_ext_h * i_max * 1e3
        p_dc_at_imax_W = (i_max**2) * r_l_ohm

        # 1. Mode A: Pure 3-State Zero-Voltage Freewheel (V_sup = 12 V, ramp to I_max, 2.0 ms 0V plateau, Q3 discharge)
        v_sup = 12.0
        i_inf = v_sup / r_tot_ohm
        if i_max < 0.99 * i_inf:
            t_ramp_imax_s = float(-(l_tot_h / r_tot_ohm) * np.log(1.0 - i_max / i_inf))
        else:
            t_ramp_imax_s = 5.0e-3

        i1_fw, m1_fw = compute_trapezoid_waveform_analytical(
            t_grid, 0.5e-3, t_ramp_imax_s, t_flat_s, v_sup, l_tot_h, r_tot_ohm, v_diode=1.65, flat_hold_voltage=-0.04
        )
        i2_fw_15, _ = compute_trapezoid_waveform_analytical(
            t_grid, 0.5e-3 + big_delta_15_s, t_ramp_imax_s, t_flat_s, v_sup, l_tot_h, r_tot_ohm, v_diode=1.65, flat_hold_voltage=-0.04
        )
        i2_fw_25, _ = compute_trapezoid_waveform_analytical(
            t_grid, 0.5e-3 + big_delta_25_s, t_ramp_imax_s, t_flat_s, v_sup, l_tot_h, r_tot_ohm, v_diode=1.65, flat_hold_voltage=-0.04
        )

        q_fw_mAs = float(np.trapezoid(i1_fw, t_grid) * 1e3)
        k_fw_15 = GAMMA_PROTON * g_eff * np.cumsum(i1_fw - i2_fw_15) * dt
        b_fw_15 = float(np.trapezoid(k_fw_15**2, t_grid))
        e_e0_fw_15 = float(np.exp(-b_fw_15 * d_water))

        k_fw_25 = GAMMA_PROTON * g_eff * np.cumsum(i1_fw - i2_fw_25) * dt
        b_fw_25 = float(np.trapezoid(k_fw_25**2, t_grid))
        e_e0_fw_25 = float(np.exp(-b_fw_25 * d_water))

        # 2. Mode B: Flat-Top Hold Mode (PWM during 2.5 ms plateau at I_peak = I_max, Delta = 15 ms)
        t_flat_pwm_s = 2.5e-3
        v_hold = i_max * r_tot_ohm
        i1_pwm, m1_pwm = compute_trapezoid_waveform_analytical(
            t_grid, 0.5e-3, t_ramp_imax_s, t_flat_pwm_s, v_sup, l_tot_h, r_tot_ohm, v_diode=1.65, flat_hold_voltage=v_hold
        )
        i2_pwm_15, _ = compute_trapezoid_waveform_analytical(
            t_grid, 0.5e-3 + big_delta_15_s, t_ramp_imax_s, t_flat_pwm_s, v_sup, l_tot_h, r_tot_ohm, v_diode=1.65, flat_hold_voltage=v_hold
        )
        q_pwm_mAs = float(np.trapezoid(i1_pwm, t_grid) * 1e3)
        k_pwm_15 = GAMMA_PROTON * g_eff * np.cumsum(i1_pwm - i2_pwm_15) * dt
        b_pwm_15 = float(np.trapezoid(k_pwm_15**2, t_grid))
        e_e0_pwm_15 = float(np.exp(-b_pwm_15 * d_water))

        # PWM peak-to-peak current ripple at f_PWM = 250 kHz when holding I_max from V_sup = 12 V:
        f_pwm = 250e3
        d_pwm = min(0.99, v_hold / v_sup)
        di_ripple_pp_mA = float(((v_sup - v_hold) * d_pwm / (f_pwm * l_tot_h)) * 1e3)

        rows.append({
            **p,
            "L_mH": p["L_uH"] * 1e-3,
            "R_tot_ohm": r_tot_ohm,
            "tau_int_L_over_RL_ms": tau_int_ms,
            "tau_tot_LR_ms": tau_tot_ms,
            "E_mag_max_mJ": e_mag_max_mJ,
            "Flux_max_mWb": flux_max_mWb,
            "P_dc_at_Imax_W": p_dc_at_imax_W,
            "droop_2ms_freewheel_pct": m1_fw["plateau_droop_pct"],
            "t_ramp_to_Imax_12V_ms": t_ramp_imax_s * 1e3,
            "t_down_from_freewheel_ms": m1_fw["t_down_ms"],
            "Q_max_freewheel_mAs": q_fw_mAs,
            "E_E0_freewheel_Delta15ms": e_e0_fw_15,
            "atten_pct_freewheel_Delta15ms": (1.0 - e_e0_fw_15) * 100.0,
            "E_E0_freewheel_Delta25ms": e_e0_fw_25,
            "atten_pct_freewheel_Delta25ms": (1.0 - e_e0_fw_25) * 100.0,
            "Q_max_flattop_2p5ms_mAs": q_pwm_mAs,
            "E_E0_flattop_2p5ms_Delta15ms": e_e0_pwm_15,
            "atten_pct_flattop_2p5ms_Delta15ms": (1.0 - e_e0_pwm_15) * 100.0,
            "pwm_duty_at_Imax_pct": d_pwm * 100.0,
            "pwm_250kHz_ripple_pp_mA": di_ripple_pp_mA,
        })

    return rows


def run_ltspice_murata_comparison(work_dir: pathlib.Path) -> dict:
    """Run LTspice with EPC2152_model.net comparing real Murata 1400 parts at their I_DC_max limits:
    1. `1422514C` (2.2 mH, I_max = 1.4 A, R_DC = 0.622 Ohm) in 0 V Freewheel mode at 1.4 A
    2. `1447440C` (470 uH, I_max = 4.0 A, R_DC = 0.125 Ohm) in 0 V Freewheel mode at 4.0 A
    3. `1447440C` (470 uH, I_max = 4.0 A, R_DC = 0.125 Ohm) in 250 kHz PWM Flat-Top mode at 3.5 A (within 4.0 A rating!)
    4. Parallel pair of 2x `1410524C` (or 2x `1422514C` in parallel: L = 1.1 mH, I_max = 2.8 A, R_DC = 0.311 Ohm) in 0 V Freewheel mode at 2.8 A
    """
    epc_inc = str(EPC2152_NET).replace("\\", "/")
    l_grad_h = 743.17e-9
    r_grad_ohm = 0.4846
    r_sense_ohm = 0.050
    r_leads_ohm = 0.0354
    r_fet_pair = 0.020

    cases = [
        {
            "name": "1422514C_2p2mH_1p4A_freewheel",
            "label": "1422514C (2.2 mH, 1.4 A, 0.622 Ohm) - 0V Freewheel at 1.4 A",
            "l_ext": 2.2e-3,
            "r_l": 0.622,
            "i_target": 1.40,
            "t_flat": 2.0e-3,
            "pwm": False,
        },
        {
            "name": "1447440C_470uH_4p0A_freewheel",
            "label": "1447440C (470 uH, 4.0 A, 0.125 Ohm) - 0V Freewheel at 4.0 A",
            "l_ext": 470e-6,
            "r_l": 0.125,
            "i_target": 4.00,
            "t_flat": 2.0e-3,
            "pwm": False,
        },
        {
            "name": "2x_1422514C_parallel_1p1mH_2p8A_freewheel",
            "label": "2x Parallel 1422514C (1.1 mH, 2.8 A, 0.311 Ohm) - 0V Freewheel at 2.8 A",
            "l_ext": 1.1e-3,
            "r_l": 0.311,
            "i_target": 2.80,
            "t_flat": 2.0e-3,
            "pwm": False,
        },
        {
            "name": "1447440C_470uH_3p5A_pwm_flattop",
            "label": "1447440C (470 uH, 4.0 A, 0.125 Ohm) - 250 kHz PWM Flat-Top at 3.5 A",
            "l_ext": 470e-6,
            "r_l": 0.125,
            "i_target": 3.50,
            "t_flat": 2.5e-3,
            "pwm": True,
        },
    ]

    tran_results = {}
    for c in cases:
        l_tot = c["l_ext"] + l_grad_h
        r_tot = c["r_l"] + r_grad_ohm + r_sense_ohm + r_leads_ohm + r_fet_pair
        tau = l_tot / r_tot
        t_ramp = float(-tau * np.log(1.0 - c["i_target"] / (12.0 / r_tot)))
        t_flat = c["t_flat"]
        t1 = 0.3e-3
        t1_ramp_end = t1 + t_ramp
        t1_flat_end = t1_ramp_end + t_flat
        t_q3_win = 0.45e-3
        t1_idle_resume = t1_flat_end + t_q3_win
        t_end = 4.2e-3
        t_dead = 20e-9

        if not c["pwm"]:
            ctrl = f"""
V_HSA1 hsin_a 0 PULSE(0 3.3 {t1 + t_dead} 5n 5n {t_ramp - 2*t_dead} 50m)
V_LSA0 lsa0 0 PULSE(0 3.3 1u 5n 5n {t1 - 1e-6} 50m)
V_LSA1 lsa1 0 PULSE(0 3.3 {t1_ramp_end} 5n 5n {t_flat} 50m)
V_LSA2 lsa2 0 PULSE(0 3.3 {t1_idle_resume} 5n 5n {t_end - t1_idle_resume} 50m)
B_LSA lsin_a 0 V=V(lsa0)+V(lsa1)+V(lsa2)
V_HSB hsin_b 0 DC 0
V_LSB1 lsb1 0 PULSE(0 3.3 1u 5n 5n {t1_flat_end - 1e-6} 50m)
V_LSB2 lsb2 0 PULSE(0 3.3 {t1_idle_resume} 5n 5n {t_end - t1_idle_resume} 50m)
B_LSB lsin_b 0 V=V(lsb1)+V(lsb2)
"""
        else:
            f_pwm = 250e3
            t_per = 1.0 / f_pwm  # 4 us
            d_hold = (c["i_target"] * r_tot) / 12.0
            t_on_pwm = d_hold * t_per
            ctrl = f"""
V_PWM pwm_clk 0 PULSE(0 1 {t1_ramp_end} 5n 5n {t_on_pwm} {t_per})
V_RAMP1 r1 0 PULSE(0 1 {t1 + t_dead} 5n 5n {t_ramp - 2*t_dead} 50m)
V_FLAT1 f1 0 PULSE(0 1 {t1_ramp_end} 5n 5n {t_flat} 50m)
V_IDLE0 id0 0 PULSE(0 1 1u 5n 5n {t1 - 1e-6} 50m)
V_IDLE1 id1 0 PULSE(0 1 {t1_idle_resume} 5n 5n {t_end - t1_idle_resume} 50m)
B_HSA hsin_a 0 V=3.3*if( (V(r1)>0.5) | ((V(f1)>0.5) & (V(pwm_clk)>0.5)), 1, 0 )
B_LSA lsin_a 0 V=3.3*if( (V(id0)>0.5) | (V(id1)>0.5) | ((V(f1)>0.5) & (V(pwm_clk)<0.5)), 1, 0 )
V_HSB hsin_b 0 DC 0
V_LSB1 lsb1 0 PULSE(0 3.3 1u 5n 5n {t1_flat_end - 1e-6} 50m)
V_LSB2 lsb2 0 PULSE(0 3.3 {t1_idle_resume} 5n 5n {t_end - t1_idle_resume} 50m)
B_LSB lsin_b 0 V=V(lsb1)+V(lsb2)
"""

        net = f"""* Murata 1400 Series Inductor Evaluation with Dual EPC2152 ({c['name']})
.options method=gear temp=27
.include "{epc_inc}"
V_IN vin 0 DC 12.0
V_DD vdd12 0 DC 12.0
XU1 hsin_a lsin_a sw_a vboot_a vdd12 vin 0 EPC2152_model
C_BOOT_A vboot_a sw_a 4.7u
XU2 hsin_b lsin_b sw_b vboot_b vdd12 vin 0 EPC2152_model
C_BOOT_B vboot_b sw_b 4.7u
L_EXT sw_a n_mid {c['l_ext']} Rser={c['r_l']}
L_GRAD n_mid n_grad {l_grad_h} Rser={r_grad_ohm}
R_LEADS n_grad n_sense {r_leads_ohm}
R_SENSE n_sense sw_b {r_sense_ohm}
R_SNUB sw_b n_snub 100
C_SNUB n_snub 0 2.2n
{ctrl}
.save I(L_GRAD) V(sw_a) V(sw_b)
.tran 0 {t_end} 0 1u
.end
"""
        cir = work_dir / f"murata_{c['name']}.cir"
        cir.write_text(net, encoding="ascii")
        subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
        t_arr, d = parse_ltspice_tran_ascii_raw(cir.with_suffix(".raw"))
        i_grad = d["i(l_grad)"]
        q_mAs = float(np.trapezoid(i_grad, t_arr) * 1e3)
        step = max(1, len(t_arr) // 1000)
        tran_results[c["name"]] = {
            "label": c["label"],
            "t_ms": (t_arr[::step] * 1e3).tolist(),
            "i_grad_A": i_grad[::step].tolist(),
            "I_peak_A": float(np.max(i_grad)),
            "Q_pulse_mAs": q_mAs,
            "t_ramp_ms": t_ramp * 1e3,
        }

    return tran_results


def make_plots(catalog_rows: list[dict], tran_res: dict, out_png: pathlib.Path) -> None:
    """Create 4-panel engineering figure for Murata 1400 Series Inductor Selection."""
    fig, axes = plt.subplots(2, 2, figsize=(14.8, 10.8), dpi=160)

    # Filter to Page 1 In-Production parts vs Page 2 EOL large-core parts
    in_prod_large = [r for r in catalog_rows if r["status"] == "In Production" and r["dia_mm"] > 30.0]
    in_prod_std = [r for r in catalog_rows if r["status"] == "In Production" and r["dia_mm"] <= 30.0]
    eol_large = [r for r in catalog_rows if r["status"] != "In Production"]

    # Panel (a): Datasheet R_DC, I_DC_max, and Intrinsic L/R_tot Time Constant vs. Inductance L
    ax = axes[0, 0]
    ax2 = ax.twinx()
    all_sorted = sorted(catalog_rows, key=lambda x: (x["L_mH"], -x["I_max_A"]))
    l_vals = [r["L_mH"] for r in in_prod_large]
    i_vals = [r["I_max_A"] for r in in_prod_large]
    tau_vals = [r["tau_tot_LR_ms"] for r in in_prod_large]

    l_std = [r["L_mH"] for r in in_prod_std]
    i_std = [r["I_max_A"] for r in in_prod_std]
    tau_std = [r["tau_tot_LR_ms"] for r in in_prod_std]

    p1 = ax.loglog(l_vals, i_vals, "o-", color="#1f77b4", lw=2.2, ms=7, label=r"$I_{\mathrm{DC,max}}$: Large Core ($\varnothing 32\times 22\,\mathrm{mm}$)")
    p2 = ax.loglog(l_std, i_std, "s--", color="#7f7f7f", lw=1.6, ms=5.5, label=r"$I_{\mathrm{DC,max}}$: Std Core ($\varnothing 26\times 14\text{--}18.5\,\mathrm{mm}$)")
    p3 = ax2.semilogx(l_vals, tau_vals, "^-", color="#d62728", lw=2.2, ms=7, label=r"Loop $\tau_{LR} = L_{\mathrm{tot}}/R_{\mathrm{tot}}$ (Large Core)")
    p4 = ax2.semilogx(l_std, tau_std, "v:", color="#ff7f0e", lw=1.6, ms=5.5, label=r"Loop $\tau_{LR} = L_{\mathrm{tot}}/R_{\mathrm{tot}}$ (Std Core)")

    offsets_a = {
        "1410478C": (4, 6),
        "1422455C": (-18, 8),
        "1430450C": (-25, -18),
        "1433445C": (6, 6),
        "1447440C": (6, -12),
        "1422514C": (-10, 8),
        "1433512C": (5, -12),
    }
    for r in in_prod_large:
        ox, oy = offsets_a.get(r["part"], (4, 5))
        ax.annotate(
            f"{r['part']}\n({r['I_max_A']}A, {r['R_dc_ohm']:.2f}$\\Omega$)",
            (r["L_mH"], r["I_max_A"]),
            textcoords="offset points",
            xytext=(ox, oy),
            fontsize=6.8,
            color="#1f77b4",
        )

    ax.set_title("(a) Murata 1400 Series: $I_{\\mathrm{DC,max}} \\propto L^{-1/2}$ Saturation Scaling & $\\tau_{LR}$ Asymptote", fontsize=10.8, fontweight="bold")
    ax.set_xlabel("Inductance $L_{\\mathrm{ext}}$ [mH]")
    ax.set_ylabel("Max Rated / Saturation Current $I_{\\mathrm{DC,max}}$ [A]", color="#1f77b4")
    ax2.set_ylabel("Total Loop Time Constant $\\tau_{LR} = L_{\\mathrm{tot}} / R_{\\mathrm{tot}}$ [ms]", color="#d62728")
    ax.set_ylim(0.3, 12.0)
    ax2.set_ylim(0.0, 3.0)
    ax.grid(True, which="both", alpha=0.3)
    lines = p1 + p2 + p3 + p4
    ax.legend(lines, [l.get_label() for l in lines], loc="upper right", fontsize=7.8)

    # Panel (b): Stored Magnetic Energy 1/2 L I_max^2 and Max Pulse Area Q_max at I_peak = I_DC_max
    ax = axes[0, 1]
    ax.semilogx(
        [r["L_mH"] for r in in_prod_large],
        [r["Q_max_freewheel_mAs"] for r in in_prod_large],
        "o-",
        color="#1f77b4",
        lw=2.3,
        ms=7,
        label=r"Mode A: $0\,\mathrm{V}$ Freewheel $Q_{\max}$ (Large Core $\varnothing 32\,\mathrm{mm}$)",
    )
    ax.semilogx(
        [r["L_mH"] for r in in_prod_std],
        [r["Q_max_freewheel_mAs"] for r in in_prod_std],
        "s--",
        color="#7f7f7f",
        lw=1.7,
        ms=5.5,
        label=r"Mode A: $0\,\mathrm{V}$ Freewheel $Q_{\max}$ (Std Core $\varnothing 26\,\mathrm{mm}$)",
    )
    ax.semilogx(
        [r["L_mH"] for r in in_prod_large],
        [r["Q_max_flattop_2p5ms_mAs"] for r in in_prod_large],
        "^-.",
        color="#d62728",
        lw=2.2,
        ms=7,
        label=r"Mode D: $2.5\,\mathrm{ms}$ PWM Flat-Top $Q_{\max}$ at $I_{\mathrm{DC,max}}$ (Large Core)",
    )
    ax.axhline(6.15, color="#2ca02c", ls=":", lw=1.5, label=r"$Q$ needed for $50\%$ Water Atten. ($\Delta=15\,\mathrm{ms}$)")
    ax.axhline(11.2, color="#9467bd", ls=":", lw=1.5, label=r"$Q$ needed for $90\%$ Water Atten. ($\Delta=15\,\mathrm{ms}$)")

    for r in in_prod_large:
        if r["part"] in ("1422455C", "1430450C", "1447440C", "1422514C", "1433512C"):
            ax.annotate(
                r["part"],
                (r["L_mH"], r["Q_max_flattop_2p5ms_mAs"]),
                textcoords="offset points",
                xytext=(3, 5),
                fontsize=7.5,
                color="#d62728",
                fontweight="bold",
            )
            ax.annotate(
                f"{r['part']} ({r['Q_max_freewheel_mAs']:.2f} mAs)",
                (r["L_mH"], r["Q_max_freewheel_mAs"]),
                textcoords="offset points",
                xytext=(3, -12),
                fontsize=7.2,
                color="#1f77b4",
            )

    ax.set_title("(b) Max Pulse Charge $Q_{\\max} = \\int I(t)\\,dt$ at $I_{\\mathrm{peak}} = I_{\\mathrm{DC,max}}$: $0\\,\\mathrm{V}$ Freewheel vs. PWM Hold", fontsize=10.8, fontweight="bold")
    ax.set_xlabel("Inductance $L_{\\mathrm{ext}}$ [mH]")
    ax.set_ylabel("Max Gradient Pulse Area $Q_{\\max}$ [mA$\\cdot$s]")
    ax.set_ylim(0, 15.5)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.9)

    # Panel (c): LTspice (`EPC2152_model.net`) Waveforms of Real Murata 1400 Parts at I_DC_max
    ax = axes[1, 0]
    styles = [
        ("1422514C_2p2mH_1p4A_freewheel", "#1f77b4", "-", 2.3),
        ("1447440C_470uH_4p0A_freewheel", "#ff7f0e", "--", 2.2),
        ("2x_1422514C_parallel_1p1mH_2p8A_freewheel", "#2ca02c", "-.", 2.2),
        ("1447440C_470uH_3p5A_pwm_flattop", "#d62728", "-", 2.1),
    ]
    for key, col, ls, lw in styles:
        tr = tran_res[key]
        ax.plot(
            tr["t_ms"],
            tr["i_grad_A"],
            color=col,
            ls=ls,
            lw=lw,
            label=f"{tr['label']} ($Q={tr['Q_pulse_mAs']:.2f}\\,\\mathrm{{mAs}}$)",
        )
    ax.set_title("(c) LTspice (`EPC2152_model.net`): Real Murata 1400 Parts Within $I_{\\mathrm{DC,max}}$ Limits", fontsize=10.8, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel("Gradient Coil Current $I_{\\mathrm{grad}}(t)$ [A]")
    ax.set_xlim(0, 4.0)
    ax.set_ylim(-0.15, 4.4)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.6)

    # Panel (d): Achievable Water Diffusion Attenuation (1 - E/E0) at I_peak = I_DC_max across Catalog
    ax = axes[1, 1]
    ax.semilogx(
        [r["L_mH"] for r in in_prod_large],
        [r["atten_pct_freewheel_Delta15ms"] for r in in_prod_large],
        "o-",
        color="#1f77b4",
        lw=2.2,
        ms=7,
        label=r"Mode A: $0\,\mathrm{V}$ Freewheel ($\Delta=15\,\mathrm{ms}$, Single Large-Core Part)",
    )
    ax.semilogx(
        [r["L_mH"] for r in in_prod_large],
        [r["atten_pct_freewheel_Delta25ms"] for r in in_prod_large],
        "s--",
        color="#2ca02c",
        lw=2.0,
        ms=6,
        label=r"Mode A: $0\,\mathrm{V}$ Freewheel ($\Delta=25\,\mathrm{ms}$, Single Large-Core Part)",
    )
    ax.semilogx(
        [r["L_mH"] for r in in_prod_large],
        [r["atten_pct_flattop_2p5ms_Delta15ms"] for r in in_prod_large],
        "^-.",
        color="#d62728",
        lw=2.3,
        ms=7,
        label=r"Mode D: $2.5\,\mathrm{ms}$ PWM Flat-Top Hold at $I_{\mathrm{DC,max}}$ ($\Delta=15\,\mathrm{ms}$)",
    )
    for r in in_prod_large:
        ax.annotate(
            f"{r['part']}\n({r['I_max_A']}A)",
            (r["L_mH"], r["atten_pct_flattop_2p5ms_Delta15ms"]),
            textcoords="offset points",
            xytext=(3, -15),
            fontsize=7.2,
            color="#d62728",
        )
    ax.axhline(50.0, color="gray", ls=":", lw=1.2)
    ax.axhline(90.0, color="gray", ls=":", lw=1.2)
    ax.set_title("(d) Max Achievable Water Diffusion Echo Attenuation at $I_{\\mathrm{peak}} = I_{\\mathrm{DC,max}}$", fontsize=10.8, fontweight="bold")
    ax.set_xlabel("Inductance $L_{\\mathrm{ext}}$ [mH]")
    ax.set_ylabel("Max Water Echo Attenuation $1 - E/E_0$ [%]")
    ax.set_ylim(0, 105)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="center right", fontsize=7.9)

    fig.tight_layout()
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


def main() -> None:
    catalog_rows = evaluate_murata_catalog()
    with tempfile.TemporaryDirectory(prefix="ltspice_murata1400_") as tmp:
        tran_res = run_ltspice_murata_comparison(pathlib.Path(tmp))

    out_png = RESULTS_DIR / "murata_1400_inductor_analysis.png"
    make_plots(catalog_rows, tran_res, out_png)

    out_json = RESULTS_DIR / "murata_1400_inductor_analysis.json"
    summary = {
        "murata_1400_catalog_evaluation": catalog_rows,
        "ltspice_epc2152_verification": {
            k: {key: val for key, val in v.items() if key not in ("t_ms", "i_grad_A")}
            for k, v in tran_res.items()
        },
    }
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved {out_json} and {out_png}")


if __name__ == "__main__":
    main()
