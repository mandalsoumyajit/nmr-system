"""Voltage-mode gradient drive for the AFE v2 (adopted 2026-11-02, docs/AFE_v2_Controller.md
section 5): the dual-EPC2152 bridge as a filtered, voltage-regulated source; the coil's current
follows from its own resistance.

Why it suits the v2 coils: their L/R is 2.2-4.1 us (2.0-2.3 ohm, 4.9-9.2 uH), so beyond a few
microseconds the coil is a resistor and I = V / R.  v1's bang-bang loop existed for the opposite
case, a low-loss coil with a long L/R whose rise times the loop had to force.  What a voltage
source leaves is R itself: known by calibration, and corrected slowly for temperature.  The
self-heating within a pulse and the eddy currents are repeatable, so they are learnt during
calibration and played as part of each voltage command.

The driver, per channel:
  * bridge: unipolar PWM, both legs switching about 50 % duty (no minimum-pulse dead zone near zero
    output), on a +-1 V triangle at f_sw = f0 / 10.5 = 1.571 MHz: the nearest switching line is
    786 kHz from f0, outside the whole +-0.5 MHz echo band;
  * filter: per leg L_F in series and C_F to ground at each coil terminal (250 kHz), with an R-C
    damper on each terminal: it damps the common mode, which the coil cannot, and keeps an open
    coil safe;
  * voltage loop: an integrator (gm into C_I) on the filtered differential voltage, crossing over
    at 80 kHz, clamped and reset while EN is low;
  * one 25 mOhm shunt after the filter, read by the AD8410A, as a monitor and the overcurrent trip;
    its common mode is the filtered terminal voltage, so its 1 us deglitch never fires;
  * gate network: per leg HSIN = EN.PWM, LSIN = (EN + CLAMP).~HSIN (74LVC08, 74LVC2G04, 74LVC1G32:
    v1's part set).

    python simulate_voltage_gradient_driver.py --logic   (the gate network, 16 states)
    python simulate_voltage_gradient_driver.py           (LTspice: Gx readout, learning, R and heating)
    python simulate_voltage_gradient_driver.py --reuse   (re-measure; reruns only a changed netlist)
"""

import itertools
import json
import math
import os
import pathlib
import subprocess
import sys

import numpy as np

WORKDIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(WORKDIR))
import simulate_bipolar_gradient_driver as bip  # noqa: E402  (b_source, pwl, the EPC2152 model path)

RESULTS = WORKDIR / "results"
SPICE_DIR = RESULTS / "ltspice_voltage"

# --- the gate network ------------------------------------------------------------------------
GATES = [
    ("HSIN_A", "and", ("EN", "PWM_A")),
    ("HSIN_B", "and", ("EN", "PWM_B")),
    ("HSA_N", "not", ("HSIN_A",)),
    ("HSB_N", "not", ("HSIN_B",)),
    ("ACTIVE", "or", ("EN", "CLAMP")),
    ("LSIN_A", "and", ("ACTIVE", "HSA_N")),
    ("LSIN_B", "and", ("ACTIVE", "HSB_N")),
]
OUTS = ("HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B")


def evaluate(e, c, pa, pb):
    v = {"EN": e, "CLAMP": c, "PWM_A": pa, "PWM_B": pb}
    for out, fn, ins in GATES:
        v[out] = bip.FN[fn]([v[i] for i in ins])
    return tuple(v[o] for o in OUTS)


def check_logic():
    bad = []
    for e, c, pa, pb in itertools.product((0, 1), repeat=4):
        got = evaluate(e, c, pa, pb)
        want = (pa, 1 - pa, pb, 1 - pb) if e else (0, c, 0, c)
        if got != want:
            bad.append(((e, c, pa, pb), got, want))
        if (got[0] and got[1]) or (got[2] and got[3]):
            bad.append(((e, c, pa, pb), "shoot-through"))
    if evaluate(0, 0, 0, 0) != (0, 0, 0, 0):
        bad.append("undriven inputs do not give all off")
    print("voltage-mode bridge logic:", "OK, 16 of 16 states" if not bad else f"{len(bad)} PROBLEM(S): {bad}")
    return bad


# --- parameters ------------------------------------------------------------------------------
V_IN = 12.0
VMID = bip.VMID
F0 = 16.50e6
F_SW = F0 / 10.5                       # 1.571 MHz
KM = V_IN / 1.0                        # unipolar on a +-1 V triangle: V_out = u VIN
H_V = 2.5 / 11.0                       # differential sense: +-11 V full scale onto +-2.5 V
F_V = 80e3                             # voltage loop crossover
C_I = 1e-9
GM = 2 * math.pi * F_V * C_I / (KM * H_V)
L_F, R_LF = 4.7e-6, 0.010              # per leg
C_F = 1 / ((2 * math.pi * 250e3) ** 2 * L_F)
R_D = math.sqrt(L_F / C_F)             # damper: R = Z0, C = 4 C_F
C_D = 4 * C_F
R_SHUNT = 0.025
R_LEADS = 0.035
COIL = {"Gx": (2.16, 9.2e-6, 0.338)}   # T4: R, L, T/m/A
GB = 42.577e6
I_RO = 1.92
READOUT_WINDOW = (300e-6, 576e-6)      # 276 us, 60 us after the ramp: 32 pixels at +-58 kHz
T_EN, T_STOP = 40e-6, 860e-6


def target():
    """Gx current wanted: a -1.92 A prephaser, through zero to the +1.92 A readout, down, then a
    0.1 A step.  Ramps are 20 us (40 us through zero): the coil, not a ballast, sets the pace."""
    return [(0, 0), (60e-6, 0), (80e-6, -I_RO), (200e-6, -I_RO), (240e-6, I_RO), (600e-6, I_RO),
            (620e-6, 0), (700e-6, 0), (702e-6, 0.1), (800e-6, 0.1), (802e-6, 0), (T_STOP, 0)]


def r_model(coil):
    r, l, _ = COIL[coil]
    return r + R_LEADS + R_SHUNT, l       # what the regulated voltage drives


def command_from_model(t, i_t, r_hat, l_hat):
    """The calibrated feed-forward: V = R^ I + L^ dI/dt."""
    return r_hat * i_t + l_hat * np.gradient(i_t, t)


# --- netlist ---------------------------------------------------------------------------------
def netlist(name, coil, t_cmd, v_cmd, r_scale=1.0, heat_per_s=0.0):
    r, l, _ = COIL[coil]
    r_true = (r + R_LEADS) * r_scale
    vcmd = bip.pwl([(float(a), VMID + H_V * float(b)) for a, b in zip(t_cmd, v_cmd)])
    en = bip.pwl([(0, 0), (T_EN - 1e-8, 0), (T_EN, 5), (T_STOP, 5)])
    clamp = bip.pwl([(0, 5), (T_EN - 1.1e-7, 5), (T_EN - 1e-7, 0), (T_STOP, 0)])
    gates = "\n".join(bip.b_source(*g) for g in GATES)
    heat = f"(1+{heat_per_s}*max(time-{60e-6},0))"
    return f"""* Voltage-mode gradient drive, dual EPC2152, {coil} ({name}): R x {r_scale}, heating {heat_per_s}/s
.inc "{bip.EPC_MODEL}"
.model DIDEAL D(Ron=0.1 Roff=1G Vfwd=0)
.model SRST SW(Ron=10 Roff=1G Vt=2.5 Vh=0)
VDD vdd 0 DC 12
VIN vin 0 DC {V_IN}
XU1 hsin_a lsin_a swa vboota vdd vin 0 EPC2152_model
CbootA vboota swa 4.7u
XU2 hsin_b lsin_b swb vbootb vdd vin 0 EPC2152_model
CbootB vbootb swb 4.7u
* output filter and dampers, per leg
LfA swa fa {L_F} Rser={R_LF}
CfA fa 0 {C_F:.4e}
RdA fa dA {R_D:.3f}
CdA dA 0 {C_D:.4e}
LfB swb fb {L_F} Rser={R_LF}
CfB fb 0 {C_F:.4e}
RdB fb dB {R_D:.3f}
CdB dB 0 {C_D:.4e}
* shunt, coil (its resistance as a behavioural element, so that it can heat)
Rsh fa n1 {R_SHUNT}
Lcoil n1 n2 {l}
Bcoil n2 fb I=V(n2,fb)/({r_true}*{heat})
* voltage loop: differential sense (5 MHz), integrator, clamp, reset while EN is low
Evs vs_raw 0 VALUE={{ {VMID} + {H_V}*V(fa,fb) }}
Rvs vs_raw vs 100
Cvs vs 0 318p
Vcmd vcmd 0 {vcmd}
Gi 0 u vcmd vs {GM:.6e}
Ci u 0 {C_I}
Vcp vcp 0 1.0
Vcn vcn 0 -1.0
Dcp u vcp DIDEAL
Dcn vcn u DIDEAL
Ben_n en_n 0 V=5-V(en)
Srst u 0 en_n 0 SRST
* modulator: +-1 V triangle at {F_SW / 1e3:.1f} kHz, unipolar
Vtri tri 0 PULSE(-1 1 0 {0.5 / F_SW:.6e} {0.5 / F_SW:.6e} 0 {1 / F_SW:.6e})
Bpa pwm_a 0 V=if(V(u)>V(tri),5,0)
Bpb pwm_b 0 V=if(-V(u)>V(tri),5,0)
Ven en 0 {en}
Vclamp clamp 0 {clamp}
{gates}
.save V(fa) V(fb) V(swa) V(swb) V(vboota) V(vbootb) V(u) I(Lcoil)
.tran 0 {T_STOP} 0 0.05u
.end
"""


def simulate(name, coil, t_cmd, v_cmd, **kw):
    from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
    from simulate_inductor_trapezoid_gradient import parse_ltspice_tran_ascii_raw

    SPICE_DIR.mkdir(parents=True, exist_ok=True)
    cir = SPICE_DIR / f"{name}.cir"
    text = netlist(name, coil, t_cmd, v_cmd, **kw)
    reuse = "--reuse" in sys.argv and cir.exists() and cir.with_suffix(".raw").exists() \
        and cir.read_text(encoding="ascii") == text      # only a raw made by this very netlist
    if not reuse:
        cir.write_text(text, encoding="ascii")
        subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
    return parse_ltspice_tran_ascii_raw(cir.with_suffix(".raw"))


# --- measurements ----------------------------------------------------------------------------
def resample(t, y, dt=5e-9):
    tu = np.arange(t[0], t[-1], dt)
    return tu, np.interp(tu, t, y)


def period_mean(tu, y):
    n = int(round(1 / F_SW / (tu[1] - tu[0])))
    return np.convolve(y, np.ones(n) / n, mode="same")


def readout_artefact(tu, i, eta, n_pix=32, x=2.1e-3):
    """The image error of a 1-D readout under the simulated current, against a constant current
    at the window's mean (as simulate_pwm_gradient_driver.py): filtered and sample-picked."""
    a, b = READOUT_WINDOW
    m = (tu >= a) & (tu <= b)
    t, cur = tu[m] - 0.5 * (a + b), i[m]
    i0 = float(np.mean(cur))
    half_bw = GB * eta * i0 * x
    xs = np.linspace(-x, x, 421)
    rho = (np.abs(xs) < 1.8e-3) * 1.0 + (np.abs(xs - 0.9e-3) < 0.15e-3) * 0.5

    def signal(ts, cur_t):
        q = np.concatenate(([0.0], np.cumsum(0.5 * (cur_t[1:] + cur_t[:-1]) * np.diff(t))))
        q -= np.interp(0.0, t, q)
        return (rho[None, :] * np.exp(2j * np.pi * GB * eta * np.outer(np.interp(ts, t, q), xs))).sum(axis=1)

    out = {}
    for mode, fs in (("filtered", 1.0e6), ("picked", 2 * half_bw)):
        n = int(round((b - a) * fs))
        ts = (np.arange(n) - n // 2) / fs
        rec = lambda s: np.abs(np.fft.fftshift(np.fft.fft(np.fft.ifftshift(s))))  # noqa: E731
        img, ref = rec(signal(ts, cur)), rec(signal(ts, np.full_like(cur, i0)))
        if mode == "filtered":
            k = slice(n // 2 - n_pix // 2, n // 2 + n_pix // 2)
            img, ref = img[k], ref[k]
        out[mode] = 20 * math.log10(np.max(np.abs(img - ref)) / np.max(ref))
    return out


def measure(t, d):
    tu, i = resample(t, d["i(lcoil)"])
    _, fa = resample(t, d["v(fa)"])
    _, fb = resample(t, d["v(fb)"])
    _, swa = resample(t, d["v(swa)"])
    _, swb = resample(t, d["v(swb)"])
    _, vba = resample(t, d["v(vboota)"])
    _, vbb = resample(t, d["v(vbootb)"])
    tg = np.interp(tu, *zip(*target()))
    im = period_mean(tu, i)
    w = (tu >= READOUT_WINDOW[0]) & (tu <= READOUT_WINDOW[1])
    on = (tu > T_EN + 5e-6) & (tu < T_STOP - 5e-6)
    after_ramp = (tu >= 240e-6) & (tu <= 580e-6)     # stop short of the ramp down, which a learnt
    #                                                  command (Q-filtered) anticipates by ~10 us
    bad = after_ramp & (np.abs(im - I_RO) > 0.005)
    s = (tu >= 702e-6) & (tu <= 798e-6)
    step = (im[s] - 0.0) / 0.1
    art = readout_artefact(tu, i, COIL["Gx"][2])
    sw = swa[w]
    return {
        "f_sw_meas_kHz": float(np.count_nonzero((sw[:-1] < 6) & (sw[1:] >= 6)) / (READOUT_WINDOW[1] - READOUT_WINDOW[0]) / 1e3),
        "readout_mean_err_pct": float(100 * (np.mean(i[w]) - I_RO) / I_RO),
        # slow drift: the slope of the period-mean, and the spread of its 46 us block means (the
        # period-mean's own p-p is dominated by what a one-period boxcar leaves of the ripple)
        "readout_slope_mA_per_ms": float(np.polyfit(tu[w] - READOUT_WINDOW[0], im[w], 1)[0]),
        "readout_block_means_mA_pp": float(1e3 * np.ptp([np.mean(im[(tu >= lo) & (tu < lo + 46e-6)])
                                                         for lo in np.arange(READOUT_WINDOW[0], READOUT_WINDOW[1] - 1e-6, 46e-6)])),
        "coil_ripple_mA_pp": float(1e3 * np.ptp(i[w] - im[w])),
        "terminal_cm_ripple_mV_pp": float(1e3 * np.ptp((0.5 * (fa + fb) - period_mean(tu, 0.5 * (fa + fb)))[w])),
        "settle_to_5mA_after_ramp_us": float(1e6 * (tu[bad][-1] - 240e-6)) if np.any(bad) else 0.0,
        "ramp_overshoot_mA": float(1e3 * (np.max(im[after_ramp]) - I_RO)),
        "max_err_mA": float(1e3 * np.max(np.abs((im - tg)[on]))),
        "step_rise_10_90_us": float((tu[s][np.argmax(step >= 0.9)] - tu[s][np.argmax(step >= 0.1)]) * 1e6),
        "step_overshoot_pct": float(100 * (np.max(step) - 1)),
        "min_vboot_V": float(min(np.min((vba - swa)[on]), np.min((vbb - swb)[on]))),
        "readout_artefact_filtered_dB": art["filtered"], "readout_artefact_picked_dB": art["picked"],
    }, (tu, i, im, tg)


SIGMA_Q = 3e-6                        # the learning's zero-phase low-pass (Gaussian, sigma 3 us)


def q_filter(t, y):
    dt = t[1] - t[0]
    k = np.arange(-int(4 * SIGMA_Q / dt), int(4 * SIGMA_Q / dt) + 1) * dt
    g = np.exp(-0.5 * (k / SIGMA_Q) ** 2)
    return np.convolve(np.pad(y, len(k) // 2, mode="edge"), g / g.sum(), mode="valid")


def learn(t_cmd, v_cmd, run, r_hat, l_hat):
    """One calibration iteration: V <- V + Q[R^ e + L^ de/dt], e = target - measured (period
    mean), R^ refitted from the measured plateaus (what a calibration scan measures).  Q, a
    zero-phase low-pass, keeps the learning off what the loop cannot follow (a 2 us step): without
    it each iteration sharpened the step's edge and its overshoot grew, 7 -> 28 -> 41 %."""
    tu, _, im, tg = run
    i_m = np.interp(t_cmd, tu, im)
    i_t = np.interp(t_cmd, *zip(*target()))
    plateau = np.abs(i_m) > 0.5
    r_fit = float(np.sum(v_cmd[plateau] * i_m[plateau]) / np.sum(i_m[plateau] ** 2))
    # learn toward a target the loop can follow: the corners rounded by the same Q.  Against the
    # sharp corner the learnt command overshot the readout's ramp end (65 -> 115 mA)
    e = q_filter(t_cmd, i_t) - i_m
    e[(t_cmd < T_EN + 5e-6)] = 0.0
    e = q_filter(t_cmd, e)
    return v_cmd + q_filter(t_cmd, r_fit * e + l_hat * np.gradient(e, t_cmd)), r_fit


def main():
    if check_logic():
        return 1
    if "--logic" in sys.argv:
        return 0
    r_hat, l_hat = r_model("Gx")
    print(f"f_sw {F_SW/1e3:.1f} kHz; C_F {C_F*1e9:.1f} nF, damper {R_D:.2f} ohm + {C_D*1e9:.0f} nF; "
          f"gm {GM*1e6:.1f} uS; R^ {r_hat:.3f} ohm, L^ {l_hat*1e6:.1f} uH")
    t_cmd = np.arange(0, T_STOP, 0.5e-6)
    i_t = np.interp(t_cmd, *zip(*target()))
    v0 = command_from_model(t_cmd, i_t, r_hat, l_hat)
    out = {}
    cases = (("nominal", 1.0, 0.0), ("R+20_heating", 1.2, 4.0))   # 4 /s: 0.4 %/ms, Gz's 1 K/ms
    for key, rs, heat in cases:
        v = v0.copy()
        for it in range(3 if key != "nominal" else 2):
            name = f"vm_gx_{key}_it{it}"
            r = simulate(name, "Gx", t_cmd, v, r_scale=rs, heat_per_s=heat)
            res, run = measure(*r)
            res["iteration"] = it
            out[name] = res
            print(f"  [{name}] " + ", ".join(f"{k}={v_:.4g}" for k, v_ in res.items()))
            v, r_fit = learn(t_cmd, v, run, r_hat, l_hat)
            out[name]["r_fit_ohm"] = r_fit
    (RESULTS / "voltage_gradient_driver.json").write_text(json.dumps(out, indent=2), encoding="ascii")
    return 0


if __name__ == "__main__":
    os.chdir(WORKDIR)
    sys.exit(main())
