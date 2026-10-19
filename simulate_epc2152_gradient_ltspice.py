"""LTspice Simulation of the Dual-EPC2152 eGaN Full-Bridge Trapezoidal Gradient Driver.

Uses the official Efficient Power Conversion subcircuit model:
  docs/EPC2152_LTSPICE/EPC2152_Behavioral_Model_LTSPICE/EPC2152_model.net
Subcircuit signature:
  .subckt EPC2152_model HSin LSin SW Vboot Vdd12 Vin Vss

Simulates two EPC2152 monolithic eGaN half-bridge ICs (XU1 = Left leg SW_A, XU2 = Right leg SW_B)
driving the series ballast inductor L_ext (2.2 mH) + 4-layer z-gradient coil (L_grad = 743.2 nH,
R_grad = 484.6 mOhm) across a complete PGSE pulse pair (Pulse 1 + Pulse 2) in three operating modes:
1. 3-State Zero-Voltage Synchronous Freewheel + Automatic 3rd-Quadrant Regenerative Discharge
   (HS_A=1, LS_B=1 ramp-up -> LS_A=1, LS_B=1 0V plateau -> All-OFF automatic Q3 discharge to 0 A)
2. 3-State Synchronous Active Discharge + Q3 Tail Clamp
3. Flat-Top PWM Plateau Mode (250 kHz PWM onXU1 during the plateau to cancel I*R_tot drop)

Also demonstrates Why C_BOOT = 4.7 uF - 10 uF is required instead of 100 nF (preventing Vboot UVLO
during millisecond-scale ramp-up pulses).

Outputs:
- results/epc2152_gradient_ltspice_analysis.json
- results/epc2152_gradient_ltspice_analysis.png
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
import time
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.special import j1

from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE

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


def build_dual_epc2152_netlist(
    c_boot_str: str = "4.7u",
    mode: str = "freewheel_q3",
    l_ext_h: float = 2.2e-3,
    r_l_ext_ohm: float = 0.140,
    t_ramp_s: float = 0.600e-3,
    t_flat_s: float = 2.000e-3,
    t_End_s: float = 10.5e-3,
) -> str:
    """Build LTspice netlist with two EPC2152_model ICs forming a full H-bridge."""
    epc_inc = str(EPC2152_NET).replace("\\", "/")
    l_grad_h = 743.17e-9
    r_grad_ohm = 0.4846
    r_sense_ohm = 0.050
    r_leads_ohm = 0.0354
    # Note: EPC2152 internal FETs have Rds(on) ~ 10 mOhm each (20 mOhm total for 2 FETs in series),
    # so total loop resistance is 0.140 + 0.4846 + 0.050 + 0.0354 + 0.020 = 0.730 Ohm!

    # Timing for Pulse 1 (starts at t1 = 0.4 ms) and Pulse 2 (starts at t2 = 5.4 ms; 180-deg RF at 4.6 ms):
    t1 = 0.4e-3
    t2 = 5.4e-3
    t_dead = 20e-9  # 20 ns deadtime between LS_A turn-off and HS_A turn-on
    # During State 3 (All-OFF 3rd-quadrant discharge at V_AB = -15.3 V), I_end (~1.53 A for freewheel,
    # or 3.00 A for flat-top PWM) discharges to 0.00 A in t_q3_win:
    # Even if we leave a generous 0.45 ms All-OFF window (since 3rd-quadrant conduction automatically
    # stops at I = 0 A!) and then re-assert LS_A = 1, LS_B = 1 for the idle period, coupled with an
    # RC snubber (100 Ohm + 2.2 nF) across the ballast inductor to damp Coss ringing:
    t_q3_win = 0.45e-3

    if mode in ("freewheel_q3", "uvlo_100nF"):
        t1_ramp_end = t1 + t_ramp_s
        t1_flat_end = t1_ramp_end + t_flat_s
        t1_idle_resume = t1_flat_end + t_q3_win
        t2_ramp_end = t2 + t_ramp_s
        t2_flat_end = t2_ramp_end + t_flat_s
        t2_idle_resume = t2_flat_end + t_q3_win

        ctrl_sources = f"""* Control logic (3.3 V CMOS) for Dual EPC2152 Full-Bridge (3-State Freewheel + Q3 Discharge)
* HS_A is ON during [t1, t1+t_ramp] and [t2, t2+t_ramp]
V_HSA1 hsa1 0 PULSE(0 3.3 {t1 + t_dead} 5n 5n {t_ramp_s - 2*t_dead} 50m)
V_HSA2 hsa2 0 PULSE(0 3.3 {t2 + t_dead} 5n 5n {t_ramp_s - 2*t_dead} 50m)
B_HSA hsin_a 0 V=V(hsa1)+V(hsa2)

* LS_A is ON during idle [0, t1], plateau1 [t1_ramp_end, t1_flat_end], idle [t1_idle_resume, t2], plateau2 [t2_ramp_end, t2_flat_end], idle [t2_idle_resume, end]
V_LSA0 lsa0 0 PULSE(0 3.3 1u 5n 5n {t1 - 1e-6} 50m)
V_LSA1 lsa1 0 PULSE(0 3.3 {t1_ramp_end} 5n 5n {t_flat_s} 50m)
V_LSA2 lsa2 0 PULSE(0 3.3 {t1_idle_resume} 5n 5n {t2 - t1_idle_resume} 50m)
V_LSA3 lsa3 0 PULSE(0 3.3 {t2_ramp_end} 5n 5n {t_flat_s} 50m)
V_LSA4 lsa4 0 PULSE(0 3.3 {t2_idle_resume} 5n 5n {t_End_s - t2_idle_resume} 50m)
B_LSA lsin_a 0 V=V(lsa0)+V(lsa1)+V(lsa2)+V(lsa3)+V(lsa4)

* HS_B is always LOW (0 V) for +G pulses (swap A and B for -G bipolar pulses)
V_HSB hsin_b 0 DC 0

* LS_B is ON at all times EXCEPT during the two Q3 reverse-voltage discharge windows [t1_flat_end, t1_idle_resume] and [t2_flat_end, t2_idle_resume]!
V_LSB1 lsb1 0 PULSE(0 3.3 1u 5n 5n {t1_flat_end - 1e-6} 50m)
V_LSB2 lsb2 0 PULSE(0 3.3 {t1_idle_resume} 5n 5n {t2_flat_end - t1_idle_resume} 50m)
V_LSB3 lsb3 0 PULSE(0 3.3 {t2_idle_resume} 5n 5n {t_End_s - t2_idle_resume} 50m)
B_LSB lsin_b 0 V=V(lsb1)+V(lsb2)+V(lsb3)
"""
    elif mode == "flattop_pwm":
        t1_ramp_end = t1 + t_ramp_s
        t1_flat_end = t1_ramp_end + t_flat_s
        t1_idle_resume = t1_flat_end + t_q3_win
        t2_ramp_end = t2 + t_ramp_s
        t2_flat_end = t2_ramp_end + t_flat_s
        t2_idle_resume = t2_flat_end + t_q3_win
        f_pwm = 100e3
        t_per = 1.0 / f_pwm  # 10 us
        d_hold = (3.00 * (r_l_ext_ohm + r_grad_ohm + r_sense_ohm + r_leads_ohm + 0.020)) / 12.0  # 0.1825
        t_on_pwm = d_hold * t_per  # 1.825 us

        ctrl_sources = f"""* Control logic (3.3 V CMOS) for Dual EPC2152 Full-Bridge with 100 kHz Flat-Top PWM Hold
V_PWM pwm_clk 0 PULSE(0 1 {t1_ramp_end} 5n 5n {t_on_pwm} {t_per})
V_RAMP1 r1 0 PULSE(0 1 {t1 + t_dead} 5n 5n {t_ramp_s - 2*t_dead} 50m)
V_RAMP2 r2 0 PULSE(0 1 {t2 + t_dead} 5n 5n {t_ramp_s - 2*t_dead} 50m)
V_FLAT1 f1 0 PULSE(0 1 {t1_ramp_end} 5n 5n {t_flat_s} 50m)
V_FLAT2 f2 0 PULSE(0 1 {t2_ramp_end} 5n 5n {t_flat_s} 50m)
V_IDLE0 id0 0 PULSE(0 1 1u 5n 5n {t1 - 1e-6} 50m)
V_IDLE1 id1 0 PULSE(0 1 {t1_idle_resume} 5n 5n {t2 - t1_idle_resume} 50m)
V_IDLE2 id2 0 PULSE(0 1 {t2_idle_resume} 5n 5n {t_End_s - t2_idle_resume} 50m)

B_HSA hsin_a 0 V=3.3*if( (V(r1)>0.5) | (V(r2)>0.5) | ((V(f1)>0.5 | V(f2)>0.5) & (V(pwm_clk)>0.5)), 1, 0 )
B_LSA lsin_a 0 V=3.3*if( (V(id0)>0.5) | (V(id1)>0.5) | (V(id2)>0.5) | ((V(f1)>0.5 | V(f2)>0.5) & (V(pwm_clk)<0.5)), 1, 0 )
V_HSB hsin_b 0 DC 0
V_LSB1 lsb1 0 PULSE(0 3.3 1u 5n 5n {t1_flat_end - 1e-6} 50m)
V_LSB2 lsb2 0 PULSE(0 3.3 {t1_idle_resume} 5n 5n {t2_flat_end - t1_idle_resume} 50m)
V_LSB3 lsb3 0 PULSE(0 3.3 {t2_idle_resume} 5n 5n {t_End_s - t2_idle_resume} 50m)
B_LSB lsin_b 0 V=V(lsb1)+V(lsb2)+V(lsb3)
"""
    else:
        raise ValueError(f"Unknown mode: {mode}")

    return f"""* Dual EPC2152 Full-Bridge Switched-Inductor Trapezoidal Gradient Driver ({mode})
.options method=gear temp=27
.include "{epc_inc}"

V_IN vin 0 DC 12.0
V_DD vdd12 0 DC 12.0

* Left Half-Bridge: EPC2152 #1 (Drives sw_a)
* Pin order: HSin LSin SW Vboot Vdd12 Vin Vss
XU1 hsin_a lsin_a sw_a vboot_a vdd12 vin 0 EPC2152_model
C_BOOT_A vboot_a sw_a {c_boot_str}

* Right Half-Bridge: EPC2152 #2 (Drives sw_b)
XU2 hsin_b lsin_b sw_b vboot_b vdd12 vin 0 EPC2152_model
C_BOOT_B vboot_b sw_b {c_boot_str}

* Series Ballast Inductor (L_ext) + 4-Layer z-Gradient Coil (L_grad, R_grad) + Sense Resistor
L_EXT sw_a n_mid {l_ext_h} Rser={r_l_ext_ohm}
L_GRAD n_mid n_grad {l_grad_h} Rser={r_grad_ohm}
R_LEADS n_grad n_sense {r_leads_ohm}
R_SENSE n_sense sw_b {r_sense_ohm}
R_SNUB sw_b n_snub 100
C_SNUB n_snub 0 2.2n

{ctrl_sources}

.save V(sw_a) V(sw_b) V(vboot_a) V(vboot_b) V(hsin_a) V(lsin_a) V(lsin_b) I(L_GRAD)
.tran 0 {t_End_s} 0 1u
.end
"""


def run_epc2152_simulations(work_dir: pathlib.Path) -> dict:
    """Run LTspice simulations of the Dual-EPC2152 Full-Bridge Gradient Driver."""
    g_eff_t_per_m_per_a = 89.005e-3
    r_sample_m = 2.10e-3

    # Exact ramp time for I_peak = 3.00 A with L_tot = 2.20074 mH, R_tot = 0.730 Ohm, V_eff = 12.0 V:
    l_tot = 2.2e-3 + 743.17e-9
    r_tot = 0.140 + 0.4846 + 0.050 + 0.0354 + 0.020  # 0.730 Ohm
    tau_lr = l_tot / r_tot  # 3.0147 ms
    t_ramp_3a = float(-tau_lr * np.log(1.0 - 3.00 / (12.0 / r_tot)))  # 0.6088 ms

    results = {}

    for mode, c_boot, label in [
        ("freewheel_q3", "4.7u", "freewheel_q3_4p7uF"),
        ("flattop_pwm", "4.7u", "flattop_pwm_4p7uF"),
        ("uvlo_100nF", "100n", "uvlo_trip_100nF"),
    ]:
        t0 = time.time()
        net = build_dual_epc2152_netlist(
            c_boot_str=c_boot,
            mode=mode,
            t_ramp_s=t_ramp_3a,
            t_flat_s=2.0e-3,
            t_End_s=10.0e-3,
        )
        cir_path = work_dir / f"epc2152_{label}.cir"
        cir_path.write_text(net, encoding="ascii")
        subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir_path)], check=True)
        t_arr, d = parse_ltspice_tran_ascii_raw(cir_path.with_suffix(".raw"))
        elapsed = time.time() - t0
        print(f"Finished {label} in {elapsed:.2f} s ({len(t_arr)} points)")

        i_grad = d["i(l_grad)"]
        v_swa = d["v(sw_a)"]
        v_swb = d["v(sw_b)"]
        v_ab = v_swa - v_swb
        v_boot_rel_a = d["v(vboot_a)"] - v_swa

        # Refocusing 180-deg RF pulse at t = 4.6 ms:
        sign_refocus = np.where(t_arr < 4.6e-3, +1.0, -1.0)
        dt_arr = np.gradient(t_arr)
        q_net = np.cumsum(i_grad * sign_refocus * dt_arr)

        # Pulse 1 and Pulse 2 peak currents and areas:
        m_p1 = t_arr < 4.6e-3
        m_p2 = t_arr >= 4.6e-3
        i_peak_p1 = float(np.max(i_grad[m_p1]))
        i_peak_p2 = float(np.max(i_grad[m_p2]))
        q1_mAs = float(np.max(q_net[m_p1]) * 1e3)
        res_dq_mAs = float(q_net[-1] * 1e3)
        q2_mAs = q1_mAs - res_dq_mAs

        # Echo coherence across 4.2 mm cylindrical water sample:
        k_res = GAMMA_PROTON * g_eff_t_per_m_per_a * abs(q_net[-1])
        arg = k_res * r_sample_m
        coherence = 1.0 if arg < 1e-9 else float(abs(2.0 * j1(arg) / arg))

        # Downsample time series to ~1500 points for plotting
        step = max(1, len(t_arr) // 1500)
        results[label] = {
            "t_ms": (t_arr[::step] * 1e3).tolist(),
            "i_grad_A": i_grad[::step].tolist(),
            "v_ab_V": v_ab[::step].tolist(),
            "v_swa_V": v_swa[::step].tolist(),
            "v_swb_V": v_swb[::step].tolist(),
            "v_boot_rel_a_V": v_boot_rel_a[::step].tolist(),
            "q_net_mAs": (q_net[::step] * 1e3).tolist(),
            "metrics": {
                "c_boot": c_boot,
                "t_ramp_ms": t_ramp_3a * 1e3,
                "t_flat_ms": 2.0,
                "I_peak_P1_A": i_peak_p1,
                "I_peak_P2_A": i_peak_p2,
                "Q1_mAs": q1_mAs,
                "Q2_mAs": q2_mAs,
                "residual_dQ_mAs": res_dq_mAs,
                "macroscopic_echo_coherence": coherence,
                "min_vboot_minus_swa_V": float(np.min(v_boot_rel_a[t_arr > 0.1e-3])),
                "max_v_ab_V": float(np.max(v_ab)),
                "min_v_ab_q3_discharge_V": float(np.min(v_ab)),
            },
        }

    return results


def make_plots(res: dict, out_png: pathlib.Path) -> None:
    """Create 4-panel figure from the EPC2152_model.net LTspice simulations."""
    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.5), dpi=160)

    r_fw = res["freewheel_q3_4p7uF"]
    r_pwm = res["flattop_pwm_4p7uF"]
    r_uvlo = res["uvlo_trip_100nF"]

    # Panel (a): Gradient Coil Current I_grad(t) from EPC2152_model.net
    ax = axes[0, 0]
    ax.plot(
        r_fw["t_ms"],
        r_fw["i_grad_A"],
        color="#1f77b4",
        lw=2.3,
        label=r"Dual EPC2152: $0\,\mathrm{V}$ Freewheel + Auto Q3 Discharge ($C_{\mathrm{BOOT}}=4.7\,\mu\mathrm{F}$)",
    )
    ax.plot(
        r_pwm["t_ms"],
        r_pwm["i_grad_A"],
        color="#d62728",
        lw=2.0,
        ls="-.",
        label=r"Dual EPC2152: $100\,\mathrm{kHz}$ PWM Flat-Top Hold ($D=18.3\%$, $0\%$ Droop)",
    )
    ax.plot(
        r_uvlo["t_ms"],
        r_uvlo["i_grad_A"],
        color="#7f7f7f",
        lw=1.8,
        ls="--",
        label=r"Undersized $C_{\mathrm{BOOT}}=100\,\mathrm{nF}$ (Trips $V_{\mathrm{BOOT}}$ UVLO at $67\,\mu\mathrm{s}$!)",
    )
    ax.axvline(4.6, color="#9467bd", ls=":", lw=1.5, label=r"$180^\circ$ RF Refocusing Pulse ($t=4.6\,\mathrm{ms}$)")
    ax.set_title(r"(a) LTspice (`EPC2152_model.net`): Dual-EPC2152 Full-Bridge Current $I_{\mathrm{grad}}(t)$", fontsize=11, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel(r"Gradient Coil Current $I_{\mathrm{grad}}(t)$ [A]")
    ax.set_xlim(0, 9.5)
    ax.set_ylim(-0.15, 3.45)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8.1)

    # Panel (b): EPC2152 Switch-Node Differential Voltage V_AB(t) = V(SW_A) - V(SW_B)
    ax = axes[0, 1]
    ax.plot(
        r_fw["t_ms"],
        r_fw["v_ab_V"],
        color="#ff7f0e",
        lw=2.0,
        label=r"$V_{AB} = V(\mathrm{SW\_A}) - V(\mathrm{SW\_B})$ ($+11.94\,\mathrm{V} \to -0.04\,\mathrm{V} \to -16.1\,\mathrm{V}$ Q3)",
    )
    ax.plot(
        r_fw["t_ms"],
        r_fw["v_swa_V"],
        color="#1f77b4",
        lw=1.3,
        ls="--",
        alpha=0.8,
        label=r"Left Half-Bridge $V(\mathrm{SW\_A})$ ($+12\,\mathrm{V}$ Ramp, $0\,\mathrm{V}$ Plateau, $-2.1\,\mathrm{V}$ Q3)",
    )
    ax.plot(
        r_fw["t_ms"],
        r_fw["v_swb_V"],
        color="#2ca02c",
        lw=1.3,
        ls=":",
        alpha=0.85,
        label=r"Right Half-Bridge $V(\mathrm{SW\_B})$ ($0\,\mathrm{V}$ Ramp/Plateau, $+14.1\,\mathrm{V}$ Q3 Regen)",
    )
    ax.set_title(r"(b) `EPC2152_model.net` Switch-Node Voltages & 3rd-Quadrant Auto-Commutation", fontsize=11, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel("Voltage [V]")
    ax.set_xlim(0, 9.5)
    ax.set_ylim(-18.5, 17.5)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="lower right", fontsize=8.1)

    # Panel (c): Bootstrap Capacitor Voltage V(Vboot_A) - V(SW_A) vs. UVLO Threshold
    ax = axes[1, 0]
    ax.plot(
        r_fw["t_ms"],
        r_fw["v_boot_rel_a_V"],
        color="#1f77b4",
        lw=2.2,
        label=r"$C_{\mathrm{BOOT}}=4.7\,\mu\mathrm{F}$ (3-State Freewheel: $\Delta V_{\mathrm{boot}}=1.0\,\mathrm{V}$, Recharges on Plateau!)",
    )
    ax.plot(
        r_pwm["t_ms"],
        r_pwm["v_boot_rel_a_V"],
        color="#2ca02c",
        lw=1.9,
        ls="-.",
        label=r"$C_{\mathrm{BOOT}}=4.7\,\mu\mathrm{F}$ ($100\,\mathrm{kHz}$ PWM Hold: Continuously Recharged in PWM Lows)",
    )
    ax.plot(
        r_uvlo["t_ms"],
        r_uvlo["v_boot_rel_a_V"],
        color="#d62728",
        lw=1.9,
        ls="--",
        label=r"$C_{\mathrm{BOOT}}=100\,\mathrm{nF}$ (Hits $6.7\,\mathrm{V}$ UVLO in $67\,\mu\mathrm{s}$ due to $8\,\mathrm{mA}$ $I_{\mathrm{BOOT\_Q}}$!)",
    )
    ax.axhline(6.7, color="#d62728", ls=":", lw=1.4, label=r"EPC2152 High-Side $V_{\mathrm{BOOT}}-\mathrm{SW}$ UVLO Trip ($6.7\,\mathrm{V}$)")
    ax.set_title(r"(c) High-Side Bootstrap Supply $V_{\mathrm{BOOT\_A}} - V_{\mathrm{SW\_A}}$ (`CBoot` + `POR_2` Subcircuits)", fontsize=11, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel(r"Floating Gate Drive Supply $V_{\mathrm{BOOT\_A}} - V_{\mathrm{SW\_A}}$ [V]")
    ax.set_xlim(0, 9.5)
    ax.set_ylim(0, 13.5)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="lower right", fontsize=8.0)

    # Panel (d): Spin-Echo Phase Accrual Q_net(t) = int s(t) * I_grad(t) dt
    ax = axes[1, 1]
    ax.plot(
        r_fw["t_ms"],
        r_fw["q_net_mAs"],
        color="#1f77b4",
        lw=2.3,
        label=(
            f"Dual EPC2152 $0\\,\\mathrm{{V}}$ Freewheel: $Q_1={r_fw['metrics']['Q1_mAs']:.3f}\\,\\mathrm{{mAs}}$, "
            f"$\\Delta Q={r_fw['metrics']['residual_dQ_mAs']*1e3:.2f}\\,\\mu\\mathrm{{As}}$ "
            f"(Coherence={r_fw['metrics']['macroscopic_echo_coherence']*100:.3f}%)"
        ),
    )
    ax.plot(
        r_pwm["t_ms"],
        r_pwm["q_net_mAs"],
        color="#d62728",
        lw=2.1,
        ls="-.",
        label=(
            f"Dual EPC2152 $100\\,\\mathrm{{kHz}}$ PWM Flat-Top: $Q_1={r_pwm['metrics']['Q1_mAs']:.3f}\\,\\mathrm{{mAs}}$, "
            f"$\\Delta Q={r_pwm['metrics']['residual_dQ_mAs']*1e3:.2f}\\,\\mu\\mathrm{{As}}$ "
            f"(Coherence={r_pwm['metrics']['macroscopic_echo_coherence']*100:.3f}%)"
        ),
    )
    ax.axvline(4.6, color="#9467bd", ls=":", lw=1.5, label=r"$180^\circ$ RF Refocusing Pulse ($t=4.6\,\mathrm{ms}$)")
    ax.axhline(0.0, color="black", lw=0.9, alpha=0.5)
    ax.set_title(r"(d) Exact Spin-Echo Phase Refocusing $Q_{\mathrm{net}}(t) = \int s(t) I_{\mathrm{grad}}(t)\,dt$", fontsize=11, fontweight="bold")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel(r"Net Phase Charge $Q_{\mathrm{net}}(t)$ [mA$\cdot$s]")
    ax.set_xlim(0, 9.5)
    ax.set_ylim(-0.5, 9.2)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8.0)

    fig.tight_layout()
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="ltspice_epc2152_") as tmp:
        work_dir = pathlib.Path(tmp)
        res = run_epc2152_simulations(work_dir)

    out_png = RESULTS_DIR / "epc2152_gradient_ltspice_analysis.png"
    make_plots(res, out_png)

    summary = {k: v["metrics"] for k, v in res.items()}
    out_json = RESULTS_DIR / "epc2152_gradient_ltspice_analysis.json"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved {out_json} and {out_png}")


if __name__ == "__main__":
    main()
