"""Continuous-time current loop for the AFE v2 gradient drivers: the same dual-EPC2152 bridge, the
same gate network and quiet-leg shunts as simulate_bipolar_gradient_driver.py, with v1's hysteretic
comparator replaced by an average-current loop and fixed-frequency PWM (docs/AFE_v2_Controller.md
section 5).

Why: a hysteretic loop's frequency wanders with the current and the supply, so its ripple and its
harmonics move through the readout band.  A fixed carrier puts both where we choose: the ripple's
sidebands at +-f_sw outside the readout's field of view, and the switch node's harmonics on a comb
that the firmware can set with f0 midway between two lines.

The loop, per channel:
  * error amplifier: a transconductance gm into Rz + Cz (the integrator and a zero at the
    plant's R/L, so the closed loop is first order) with Cp across it (a pole at 3 f_c to keep the
    sensed ripple off the modulator); clamped at +-1.05 V and reset while EN is low;
  * modulator: sign-magnitude PWM on a 0-1 V triangle at f_sw.  u > 0: DIR = 0 and leg A switches
    with duty u; u < 0: DIR = 1 and leg B switches with duty -u.  DIR is a comparator on u with
    10 mV of hysteresis, so the direction follows the loop and the host no longer schedules it;
  * K (the gate network's CMP_OUT) = (u > tri) OR (DIR AND u > -tri).  The gate network is the
    bipolar script's, unchanged: DIR = 0 gives HSIN_A = K, DIR = 1 gives HSIN_B = NOT K.

Plant: Km = VIN / 1 V of triangle, H = 0.5 V/A, 1 / (R + s L).  gm Rz = 2 pi f_c L / (Km H) and
Rz Cz = L / R give T(s) = 2 pi f_c / s, a closed loop with tau = 1 / (2 pi f_c).

    python simulate_pwm_gradient_driver.py           (Gx readout, Gz bipolar pulse)
    python simulate_pwm_gradient_driver.py --sweep   (50 mA steps at nine levels: is the speed
                                                      level-dependent?)
"""

import json
import math
import os
import pathlib
import subprocess
import sys

import numpy as np

WORKDIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(WORKDIR))
import simulate_bipolar_gradient_driver as bip  # noqa: E402  (the gate network, sense model, EPC model)

RESULTS = WORKDIR / "results"
SPICE_DIR = RESULTS / "ltspice_pwm"

V_IN = 12.0
VMID = bip.VMID
H = bip.GAIN_V_A                       # 0.5 V/A
F0 = 16.50e6                           # v2 probe's Larmor frequency (NMR_v2_Probe_Main)
N_HALF = 41.5                          # f0 midway between harmonics 41 and 42
F_SW = F0 / N_HALF                     # 397.6 kHz
V_TRI = 1.0
KM = V_IN / V_TRI
F_C = 40e3                             # crossover: f_sw / 10
L_BALLAST, R_BALLAST = 100e-6, 0.028   # Murata 1410475C, unchanged
COILS = {"Gx": (2.16, 9.2e-6, 0.338), "Gz": (2.07, 4.9e-6, 0.134)}   # T4: R, L, T/m/A
GB = 42.577e6


def plant(coil):
    r, l, _ = COILS[coil]
    return r + 0.035 + R_BALLAST + 2 * bip.R_SHUNT + 0.020, L_BALLAST + l


F_ZERO = F_C / 5                       # 8 kHz: the PI zero, set by the crossover, not by the coil


def compensation(zero="cancel"):
    """One network for every channel; the ballast dominates L on all three.

    'cancel' put the zero at Gx's R/L (3.3 kHz), making the loop first order if R/L is right.  It
    is not known ahead of time and moves with temperature: a mismatch leaves a tail of about
    (w_z - R/L) / w_c of every step, decaying at w_z (48 us), across the readout.
    'fixed' puts the zero at f_c / 5.  The closed-loop poles are then the roots of
    L s^2 + (R + Kp') s + Kp' w_z with Kp' = w_c L = 27 ohm, so R enters only beside Kp': a
    +-20 % R moves them about 2 %, and no pole sits at the plant's own slow R/L."""
    rt, lt = plant("Gx")
    rz = 10e3
    gm = 2 * math.pi * F_C * lt / (KM * H * rz)
    cz = lt / (rt * rz) if zero == "cancel" else 1 / (2 * math.pi * F_ZERO * rz)
    cp = 1 / (2 * math.pi * 3 * F_C * rz)
    return gm, rz, cz, cp


# --- set-points ------------------------------------------------------------------------------
def readout_setpoint():
    """Gx: a -1.92 A prephaser, through zero to a +1.92 A readout, down to zero, then a 0.1 A step
    (the small-signal step response)."""
    return [(0, 0), (60e-6, 0), (100e-6, -1.92), (250e-6, -1.92), (330e-6, 1.92), (660e-6, 1.92),
            (700e-6, 0), (760e-6, 0), (760.01e-6, 0.1), (860e-6, 0.1), (860.01e-6, 0), (1000e-6, 0)]


READOUT_WINDOW = (370e-6, 646e-6)       # 276 us: 32 pixels at +-58 kHz


def bipolar_setpoint():
    return bip.setpoint()


SWEEP_LEVELS = (0.0, 0.02, 0.05, 0.2, 1.0, 3.0, -0.05, -1.0, -3.0)
SWEEP_STEP = 0.05
SWEEP_SLOT = 240e-6


def sweep_setpoint():
    """Is the loop's speed level-dependent?  At each level, a +50 mA step and back, on Gz.  A level
    is reached by a 40 us ramp and held 60 us; the step lasts 70 us, the return 70 us."""
    bp, t = [(0.0, 0.0), (40e-6, 0.0)], 40e-6
    for lv in SWEEP_LEVELS:
        bp += [(t + 40e-6, lv), (t + 100e-6, lv), (t + 100.01e-6, lv + SWEEP_STEP),
               (t + 170e-6, lv + SWEEP_STEP), (t + 170.01e-6, lv), (t + SWEEP_SLOT, lv)]
        t += SWEEP_SLOT
    return bp + [(t + 40e-6, 0.0), (t + 60e-6, 0.0)]


def measure_sweep(t, d):
    tu, i = resample(t, d["i(lgrad)"])
    im = period_mean(tu, i)
    rows, t0 = [], 40e-6
    for lv in SWEEP_LEVELS:
        out = {"level_A": lv}
        for key, ts, frm, to in (("up", t0 + 100e-6, lv, lv + SWEEP_STEP), ("down", t0 + 170e-6, lv + SWEEP_STEP, lv)):
            m = (tu >= ts) & (tu <= ts + 65e-6)
            y = (im[m] - frm) / (to - frm)                  # 0 -> 1 normalised
            tt = tu[m] - ts
            r10, r90 = tt[np.argmax(y >= 0.1)], tt[np.argmax(y >= 0.9)]
            out[f"{key}_10_90_us"] = float((r90 - r10) * 1e6)
            out[f"{key}_overshoot_pct"] = float(100 * (np.max(y) - 1))
            out[f"{key}_final_err_mA"] = float(1e3 * (np.mean(im[m][-200:]) - to))
        rows.append(out)
        t0 += SWEEP_SLOT
    for r in rows:
        print("    " + ", ".join(f"{k}={v:.2f}" for k, v in r.items()))
    return rows


def iset_fn(bp):
    ts, vs = [p[0] for p in bp], [p[1] for p in bp]
    return lambda t: np.interp(t, ts, vs)


# --- netlist ---------------------------------------------------------------------------------
def netlist(name, coil, bp, t_stop, t_abort=None, t_reclamp=None, zero="cancel", r_scale=1.0, l_scale=1.0):
    """r_scale scales the coil's resistance (its temperature) and l_scale the ballast's inductance
    (its fall with current); the compensation is always designed on the nominal plant."""
    r, l, _ = COILS[coil]
    r *= r_scale
    l_ballast = L_BALLAST * l_scale
    gm, rz, cz, cp = compensation(zero)
    t_en = 40e-6
    pts = [(t, VMID + H * i) for t, i in bp if t < t_stop]
    vref = bip.pwl(pts + [(t_stop, VMID + H * float(iset_fn(bp)(t_stop)))])

    def logic(edges, v0):          # a 5 V line toggling at the given times
        pts, v = [(0.0, 5.0 * v0)], v0
        for te in edges:
            pts += [(te - 10e-9, 5.0 * v), (te, 5.0 * (1 - v))]
            v = 1 - v
        return bip.pwl(pts + [(t_stop, 5.0 * v)])

    en_edges = [t_en] + ([t_abort] if t_abort else [])
    clamp_edges = [t_en - 0.1e-6] + ([t_reclamp] if t_reclamp else [])
    gates = "\n".join(bip.b_source(*g) for g in bip.GATES)
    return f"""* Continuous-time gradient loop, dual EPC2152, {coil} ({name})
.inc "{bip.EPC_MODEL}"
.model DIDEAL D(Ron=0.1 Roff=1G Vfwd=0)
.model SHOLD SW(Ron=1 Roff=1G Vt=2.5 Vh=0)
.model SRST SW(Ron=10 Roff=1G Vt=2.5 Vh=0)
VDD vdd 0 DC 12
VIN vin 0 DC {V_IN}
XU1 hsin_a lsin_a swa vboota vdd vin 0 EPC2152_model
CbootA vboota swa 4.7u
XU2 hsin_b lsin_b swb vbootb vdd vin 0 EPC2152_model
CbootB vbootb swb 4.7u
RshA swa na {bip.R_SHUNT}
Lext na nm {l_ballast} Rser={R_BALLAST}
Lgrad nm nc {l} Rser={r + 0.035}
RshB nc swb {bip.R_SHUNT}
RsnubA swa snA 100
CsnubA snA 0 2.2n
RsnubB swb snB 100
CsnubB snB 0 2.2n
{bip.sense_block("A", "swa", "swa", "na")}
{bip.sense_block("B", "swb", "nc", "swb")}
Bvs vsense 0 V=if(V(dir)>2.5, V(sa_h), V(sb_h))
Vref vref 0 {vref}
* error amplifier: OTA into Rz + Cz, Cp across; clamped; reset while EN is low
Gpi 0 u vref vsense {gm:.6e}
Rz u nz {rz}
Cz nz 0 {cz:.6e}
Cp u 0 {cp:.6e}
Vcp vcp 0 1.05
Vcn vcn 0 -1.05
Dcp u vcp DIDEAL
Dcn vcn u DIDEAL
Ben_n en_n 0 V=5-V(en)
Srst1 u 0 en_n 0 SRST
Srst2 nz 0 en_n 0 SRST
* modulator: 0-1 V triangle at {F_SW / 1e3:.1f} kHz, sign-magnitude
Vtri tri 0 PULSE(0 {V_TRI} 0 {0.5 / F_SW:.6e} {0.5 / F_SW:.6e} 0 {1 / F_SW:.6e})
Bpos pwm_pos 0 V=if(V(u)>V(tri),5,0)
Bneg cneg 0 V=if(V(u)>-V(tri),5,0)
Adir 0 u 0 0 0 0 dir 0 SCHMITT Vt=0 Vh=0.01 Td=5n Trise=2n Tfall=2n Vhigh=5 Vlow=0
Bk cmp_out 0 V=if((V(pwm_pos)>2.5) | ((V(dir)>2.5) & (V(cneg)>2.5)),5,0)
Ven en 0 {logic(en_edges, 0)}
Vclamp clamp 0 {logic(clamp_edges, 1)}
{gates}
.save V(swa) V(swb) V(vboota) V(vbootb) V(u) V(dir) V(en) I(Lgrad)
.tran 0 {t_stop} 0 0.2u
.end
"""


def simulate(name, coil, bp, t_stop, **kw):
    from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
    from simulate_inductor_trapezoid_gradient import parse_ltspice_tran_ascii_raw

    SPICE_DIR.mkdir(parents=True, exist_ok=True)
    cir = SPICE_DIR / f"{name}.cir"
    cir.write_text(netlist(name, coil, bp, t_stop, **kw), encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
    return parse_ltspice_tran_ascii_raw(cir.with_suffix(".raw"))


# --- measurements ----------------------------------------------------------------------------
def resample(t, y, dt=10e-9):
    tu = np.arange(t[0], t[-1], dt)
    return tu, np.interp(tu, t, y)


def period_mean(tu, y):
    n = int(round(1 / F_SW / (tu[1] - tu[0])))
    return np.convolve(y, np.ones(n) / n, mode="same")


def fitted_lag(tu, i, iset, mask):
    best = None
    for lag in np.arange(0, 15e-6, 0.1e-6):
        e = np.sqrt(np.mean((i[mask] - iset(tu[mask] - lag)) ** 2))
        if best is None or e < best[1]:
            best = (lag, e)
    return best[0]


def plateau_stats(tu, i, a, b):
    m = (tu >= a) & (tu <= b)
    return float(np.mean(i[m])), float(1e3 * (np.max(i[m]) - np.min(i[m])))


def switching_khz(tu, sw, a, b):
    m = (tu >= a) & (tu <= b)
    v = sw[m]
    return float(np.count_nonzero((v[:-1] < 6) & (v[1:] >= 6)) / (b - a) / 1e3)


def readout_artefact(tu, i, eta, n_pix=32, x=2.1e-3):
    """The bipolar script's readout check, on the simulated current: image error against a
    constant current equal to the window's mean, filtered (1 MS/s then cropped) and picked."""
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
        qs = np.interp(ts, t, q)
        return (rho[None, :] * np.exp(2j * np.pi * GB * eta * np.outer(qs, xs))).sum(axis=1)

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
    return out, half_bw


def measure_readout(t, d):
    tu, i = resample(t, d["i(lgrad)"])
    _, swa = resample(t, d["v(swa)"])
    _, swb = resample(t, d["v(swb)"])
    _, dirv = resample(t, d["v(dir)"])
    iset = iset_fn(readout_setpoint())
    im = period_mean(tu, i)
    on = (tu > 60e-6) & (tu < 700e-6)
    lag = fitted_lag(tu, im, iset, on)
    resid = float(1e3 * np.max(np.abs(im[on] - iset(tu[on] - lag))))
    settle = None
    after = tu >= 330e-6
    bad = after & (tu <= 660e-6) & (np.abs(im - 1.92) > 0.005)
    if np.any(bad):
        settle = float(1e6 * (tu[bad][-1] - 330e-6))
    # small-signal step at 760 us
    s = (tu >= 760e-6) & (tu <= 855e-6)
    step = im[s]
    t10 = tu[s][np.argmax(step >= 0.01)]
    t90 = tu[s][np.argmax(step >= 0.09)]
    art, half_bw = readout_artefact(tu, i, COILS["Gx"][2])
    mean_ro, pp_ro = plateau_stats(tu, i, *READOUT_WINDOW)
    res = {
        "f_sw_set_kHz": F_SW / 1e3,
        "f_sw_meas_kHz": switching_khz(tu, swa, *READOUT_WINDOW),
        "readout_mean_A": mean_ro, "readout_ripple_mA_pp": pp_ro,
        "prephaser_ripple_mA_pp": plateau_stats(tu, i, 140e-6, 245e-6)[1],
        "prephaser_f_sw_kHz": switching_khz(tu, swb, 140e-6, 245e-6),
        "lag_us": float(lag * 1e6), "max_err_after_lag_mA": resid,
        "settle_to_5mA_after_ramp_us": settle,
        "step_rise_10_90_us": float((t90 - t10) * 1e6),
        "step_overshoot_pct": float(100 * (np.max(step) - 0.1) / 0.1),
        "dir_toggles": int(np.count_nonzero(np.diff((dirv > 2.5).astype(int)))),
        "readout_drift_mA_pp": float(1e3 * np.ptp(im[(tu >= READOUT_WINDOW[0]) & (tu <= READOUT_WINDOW[1])])),
        "readout_half_band_kHz": half_bw / 1e3,
        "readout_artefact_filtered_dB": art["filtered"], "readout_artefact_picked_dB": art["picked"],
    }
    return res, (tu, i, im, iset)


def measure_bipolar(t, d):
    tu, i = resample(t, d["i(lgrad)"])
    _, swa = resample(t, d["v(swa)"])
    _, swb = resample(t, d["v(swb)"])
    _, vba = resample(t, d["v(vboota)"])
    _, vbb = resample(t, d["v(vbootb)"])
    iset = iset_fn(bipolar_setpoint())
    im = period_mean(tu, i)
    on = (tu > 45e-6) & (tu < bip.T_ABORT)
    lag = fitted_lag(tu, im, iset, on)
    ab = (tu >= bip.T_ABORT) & (tu <= bip.T_RECLAMP)
    return {
        "plateau_pos": plateau_stats(tu, i, 200e-6, 580e-6),
        "plateau_neg": plateau_stats(tu, i, 820e-6, 1280e-6),
        "f_sw_pos_kHz": switching_khz(tu, swa, 200e-6, 580e-6),
        "f_sw_neg_kHz": switching_khz(tu, swb, 820e-6, 1280e-6),
        "lag_us": float(lag * 1e6),
        "max_err_after_lag_mA": float(1e3 * np.max(np.abs(im[on] - iset(tu[on] - lag)))),
        "min_vboot_a_V": float(np.min((vba - swa)[on])), "min_vboot_b_V": float(np.min((vbb - swb)[on])),
        "abort_swa_max_V": float(np.max(swa[ab])), "abort_swb_min_V": float(np.min(swb[ab])),
    }, (tu, i, im, iset)


def figure(ro, bp):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 2, figsize=(14, 9))
    r, (tu, i, im, iset) = ro
    a = ax[0, 0]
    a.plot(tu * 1e6, iset(tu), "k--", lw=0.9, label="set-point")
    a.plot(tu * 1e6, i, color="#1f77b4", lw=0.6, label="coil current")
    a.axvspan(READOUT_WINDOW[0] * 1e6, READOUT_WINDOW[1] * 1e6, color="#2ca02c", alpha=0.1, label="readout window")
    a.set(title=f"(a) Gx: prephaser, readout, 0.1 A step (lag {r['lag_us']:.1f} us)", xlabel="t (us)", ylabel="I (A)")
    a.legend(fontsize=8)
    a.grid(alpha=0.3)

    a = ax[0, 1]
    m = (tu >= 500e-6) & (tu <= 515e-6)
    a.plot((tu[m] - 500e-6) * 1e6, 1e3 * (i[m] - r["readout_mean_A"]), color="#1f77b4")
    a.set(title=f"(b) Readout plateau: {r['readout_ripple_mA_pp']:.0f} mA p-p at {r['f_sw_meas_kHz']:.1f} kHz; "
          f"image artefact {r['readout_artefact_picked_dB']:.0f} dB (picked)",
          xlabel="t - 500 us (us)", ylabel="I - mean (mA)")
    a.grid(alpha=0.3)

    rb, (tb, ib, imb, isetb) = bp
    a = ax[1, 0]
    a.plot(tb * 1e3, isetb(tb), "k--", lw=0.9, label="set-point")
    a.plot(tb * 1e3, ib, color="#d62728", lw=0.6, label="coil current")
    a.set(title=f"(c) Gz: +3 A through zero to -3 A, safe state at 1.8 ms (lag {rb['lag_us']:.1f} us)",
          xlabel="t (ms)", ylabel="I (A)")
    a.legend(fontsize=8)
    a.grid(alpha=0.3)

    a = ax[1, 1]
    a.axis("off")
    rows = [
        ("switching (set / measured)", f"{r['f_sw_set_kHz']:.1f} / {r['f_sw_meas_kHz']:.1f} kHz"),
        ("Gx readout ripple", f"{r['readout_ripple_mA_pp']:.0f} mA p-p"),
        ("Gx readout image artefact", f"{r['readout_artefact_filtered_dB']:.0f} dB filtered, "
                                      f"{r['readout_artefact_picked_dB']:.0f} dB picked"),
        ("loop lag / error after lag", f"{r['lag_us']:.1f} us / {r['max_err_after_lag_mA']:.0f} mA"),
        ("settle to 5 mA after ramp", f"{r['settle_to_5mA_after_ramp_us']:.0f} us"),
        ("0.1 A step: 10-90 %, overshoot", f"{r['step_rise_10_90_us']:.1f} us, {r['step_overshoot_pct']:.1f} %"),
        ("Gz ripple +3 / -3 A", f"{rb['plateau_pos'][1]:.0f} / {rb['plateau_neg'][1]:.0f} mA p-p"),
        ("Gz error after lag", f"{rb['max_err_after_lag_mA']:.0f} mA"),
        ("min VBOOT - SW (Gz)", f"{rb['min_vboot_a_V']:.1f} / {rb['min_vboot_b_V']:.1f} V"),
    ]
    tb_ = a.table(cellText=rows, loc="center", cellLoc="left", colWidths=[0.45, 0.55])
    tb_.auto_set_font_size(False)
    tb_.set_fontsize(9)
    tb_.scale(1, 1.7)
    a.set_title("(d) Measured")
    fig.suptitle(f"AFE v2 gradient driver, continuous-time loop: f_sw = f0 / {N_HALF} = {F_SW/1e3:.1f} kHz, "
                 f"f_c = {F_C/1e3:.0f} kHz (LTspice, EPC2152_model.net)")
    fig.tight_layout()
    png = RESULTS / "pwm_gradient_driver.png"
    fig.savefig(png, dpi=150)
    print(f"Saved {png}")


def main():
    gm, rz, cz, cp = compensation()
    print(f"f_sw {F_SW/1e3:.2f} kHz, gm {gm*1e6:.1f} uS, Rz {rz:.0f}, Cz {cz*1e9:.2f} nF, Cp {cp*1e12:.0f} pF")
    if "--robust" in sys.argv:
        # the plant the compensation was not designed on: coil R +-20 % (about +-50 K of copper),
        # ballast L -30 % (its fall with current); the old R/L-cancelling zero for comparison
        rows = {}
        for key, zero, rs, ls in (("cancel_nominal", "cancel", 1.0, 1.0), ("cancel_R+20", "cancel", 1.2, 1.0),
                                  ("fixed_nominal", "fixed", 1.0, 1.0), ("fixed_R+20", "fixed", 1.2, 1.0),
                                  ("fixed_R-20", "fixed", 0.8, 1.0), ("fixed_L-30", "fixed", 1.0, 0.7)):
            t, d = simulate(f"pwm_gx_robust_{key}", "Gx", readout_setpoint(), 1000e-6, zero=zero,
                            r_scale=rs, l_scale=ls)
            r = measure_readout(t, d)[0]
            rows[key] = {k: r[k] for k in ("readout_mean_A", "readout_drift_mA_pp", "settle_to_5mA_after_ramp_us",
                                            "step_rise_10_90_us", "step_overshoot_pct", "lag_us",
                                            "readout_artefact_filtered_dB", "readout_artefact_picked_dB")}
            print(f"  [{key}] " + ", ".join(f"{k}={v:.4g}" if isinstance(v, float) else f"{k}={v}"
                                          for k, v in rows[key].items()))
        (RESULTS / "pwm_gradient_driver_robust.json").write_text(json.dumps(rows, indent=2), encoding="ascii")
        return 0
    if "--sweep" in sys.argv:
        bp = sweep_setpoint()
        t, d = simulate("pwm_gz_level_sweep", "Gz", bp, bp[-1][0])
        print("  [Gz level sweep]")
        rows = measure_sweep(t, d)
        (RESULTS / "pwm_gradient_driver_sweep.json").write_text(json.dumps(rows, indent=2), encoding="ascii")
        return 0
    t, d = simulate("pwm_gx_readout", "Gx", readout_setpoint(), 1000e-6)
    ro = measure_readout(t, d)
    print("  [Gx readout]", ro[0])
    t, d = simulate("pwm_gz_bipolar", "Gz", bipolar_setpoint(), bip.T_STOP,
                    t_abort=bip.T_ABORT, t_reclamp=bip.T_RECLAMP)
    bp = measure_bipolar(t, d)
    print("  [Gz bipolar]", bp[0])
    out = {"f_sw_Hz": F_SW, "f0_Hz": F0, "crossover_Hz": F_C,
           "compensation": {"gm_S": gm, "Rz_ohm": rz, "Cz_F": cz, "Cp_F": cp},
           "gx_readout": ro[0], "gz_bipolar": bp[0]}
    (RESULTS / "pwm_gradient_driver.json").write_text(json.dumps(out, indent=2), encoding="ascii")
    figure(ro, bp)
    return 0


if __name__ == "__main__":
    os.chdir(WORKDIR)
    sys.exit(main())
