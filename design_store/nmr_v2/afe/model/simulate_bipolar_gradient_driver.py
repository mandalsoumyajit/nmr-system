"""Bipolar gradient driver for the AFE v2: the bridge logic, checked exhaustively, then the loop in
LTspice with EPC's EPC2152 model (docs/AFE_v2_Controller.md section 5, "Bipolar").

v1's bridge is one-directional: leg B's low side holds SW_B at 0 V and leg A follows the comparator
(HSIN_B tied low).  Phase encoding and readout need both signs.  The v2 driver keeps v1's loop and
adds a DIR line per channel:

  DIR = 0: leg B holds its low side, leg A follows the comparator: +VIN or coast (v1).
  DIR = 1: leg A holds its low side, leg B follows the comparator's inverse: -VIN or coast.

Each leg has its own 25 mOhm shunt beside its switch node, each read by an AD8410A, and DIR picks
the shunt on the leg that is NOT switching.  The reason is the AD8410A's deglitch: after a large
input common-mode step it holds its output for about 1 us (Rev D, Theory of Operation), so a shunt
on a switching leg is read 1 us late after every edge.  A held leg is a low side, so neither
bootstrap is left to drain: the EPC2152 draws 9 mA (typ) from VBOOT with its high side idle, and
4.7 uF would reach the 5.75 V UVLO in about 3 ms if a high side were held on instead.

Which DIR a segment needs follows from the two slopes each DIR offers.  DIR = 0 gives +VIN and a
coast toward zero, DIR = 1 gives -VIN and the same coast; the setpoint's slope s must lie between
the two.  The coast's slope is -I R / L, so

  DIR = 1  exactly when  s < -I_set R / L        (the current must fall faster than it coasts)

which is the sign of the current on a plateau and the host compiler's rule on a ramp.  The runs
below test that rule, the naive one (DIR = sign of the set-point), and a single shunt on leg B.

    python simulate_bipolar_gradient_driver.py          (LTspice, three runs of 2.2 ms)
    python simulate_bipolar_gradient_driver.py --logic  (the truth table only)
"""

import itertools
import json
import os
import pathlib
import subprocess
import sys

import numpy as np

# ---------------------------------------------------------------------------
# 1. The gate network, one per channel, as the driver sheet will draw it:
#    74LVC08 (4 AND), 74LVC00 (4 NAND), 74LVC2G04 (2 NOT), 74LVC1G32 (1 OR).
#    Inputs: EN and CLAMP (each already ANDed with SAFE on the controller sheet), DIR, CMP_OUT.
# ---------------------------------------------------------------------------
GATES = [
    ("DIR_N", "not", ("DIR",)),
    ("CMP_N", "not", ("CMP_OUT",)),
    ("EN_FWD", "and", ("EN", "DIR_N")),
    ("EN_REV", "and", ("EN", "DIR")),
    ("HSA_N", "nand", ("EN_FWD", "CMP_OUT")),
    ("HSIN_A", "nand", ("HSA_N", "HSA_N")),
    ("HSB_N", "nand", ("EN_REV", "CMP_N")),
    ("HSIN_B", "nand", ("HSB_N", "HSB_N")),
    ("ACTIVE", "or", ("EN", "CLAMP")),
    ("LSIN_A", "and", ("ACTIVE", "HSA_N")),
    ("LSIN_B", "and", ("ACTIVE", "HSB_N")),
]
FN = {
    "not": lambda a: 1 - a[0],
    "and": lambda a: int(all(a)),
    "nand": lambda a: 1 - int(all(a)),
    "or": lambda a: int(any(a)),
}
OUTS = ("HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B")


def evaluate(e, c, d, k):
    v = {"EN": e, "CLAMP": c, "DIR": d, "CMP_OUT": k}
    for out, fn, ins in GATES:              # listed in dependency order
        v[out] = FN[fn]([v[i] for i in ins])
    return tuple(v[o] for o in OUTS)


def intended(e, c, d, k):
    """(HSIN_A, LSIN_A, HSIN_B, LSIN_B) the driver is meant to apply."""
    if not e:
        return (0, c, 0, c)                 # all off, or the idle clamp (both low sides)
    if not d:
        return (k, 1 - k, 0, 1)             # B held low; A: +VIN when below the set-point, else coast
    return (0, 1, 1 - k, k)                 # A held low; B: -VIN when above the set-point, else coast


def check_logic(verbose=True):
    bad = []
    if verbose:
        print(" EN CLAMP DIR K | HSIN_A LSIN_A HSIN_B LSIN_B")
    for e, c, d, k in itertools.product((0, 1), repeat=4):
        got = evaluate(e, c, d, k)
        flag = ""
        if got != intended(e, c, d, k):
            bad.append(((e, c, d, k), got, intended(e, c, d, k)))
            flag += "  <-- WRONG"
        if (got[0] and got[1]) or (got[2] and got[3]):
            bad.append(((e, c, d, k), "both FETs of one half-bridge commanded on"))
            flag += "  <-- SHOOT-THROUGH"
        if verbose:
            print(f"  {e}    {c}    {d}  {k} |   {got[0]}      {got[1]}      {got[2]}      {got[3]}{flag}")
    if evaluate(0, 0, 0, 0) != (0, 0, 0, 0):
        bad.append("undriven inputs (pull-downs) do not give all off")
    print("bipolar bridge logic:", "OK, 16 of 16 states" if not bad else f"{len(bad)} PROBLEM(S): {bad}")
    return bad


# ---------------------------------------------------------------------------
# 2. LTspice
# ---------------------------------------------------------------------------
WORKDIR = pathlib.Path(__file__).resolve().parent
RESULTS = WORKDIR / "results"
SPICE_DIR = RESULTS / "ltspice_bipolar"
EPC_MODEL = WORKDIR / "docs" / "EPC2152_LTSPICE" / "EPC2152_Behavioral_Model_LTSPICE" / "EPC2152_model.net"

V_IN = 12.0
VMID = 2.5                     # the zero-current level: the DAC's spare channel at mid-scale
GAIN_V_A = 20 * 0.025          # AD8410A, 20 V/V on 25 mOhm: 0.5 V/A
BAND_A = 0.018                 # hysteresis band, as v1 (18 mA)
R_SHUNT = 0.025
L_EXT, R_EXT = 100e-6, 0.028   # Murata 1410475C, as v1's board
L_COIL, R_COIL = 4.9e-6, 2.07  # Gz, the T4 stack (docs/Gradient_Set_3D.md): the highest current
R_LEADS = 0.035
R_FETS = 0.020
R_TOT = R_COIL + R_LEADS + R_EXT + 2 * R_SHUNT + R_FETS
L_TOT = L_EXT + L_COIL
T_DEGLITCH = 1e-6              # AD8410A Rev D: output held about 1 us after a common-mode step


def setpoint():
    """Breakpoints (t, I_set): +3 A, through zero to -3 A, back to zero, then a -2 A pulse that
    the safe state cuts (EN and CLAMP both low: the current discharges into the supply)."""
    return [
        (0.0, 0.0), (40e-6, 0.0),
        (120e-6, 3.0), (600e-6, 3.0),          # 0.0375 A/us up
        (740e-6, -3.0), (1300e-6, -3.0),       # 0.043 A/us through zero
        (1380e-6, 0.0), (1480e-6, 0.0),        # 0.0375 A/us back up to zero
        (1540e-6, -2.0), (2200e-6, -2.0),
    ]


T_EN, T_ABORT, T_RECLAMP, T_STOP = 40e-6, 1800e-6, 1950e-6, 2100e-6


def iset_at(t):
    bp = setpoint()
    return np.interp(t, [p[0] for p in bp], [p[1] for p in bp])


def dir_schedule(t, rule):
    """DIR at each t.  'slope': DIR = 1 when ds/dt < -I_set R / L.  'sign': DIR = 1 when I_set < 0."""
    i = iset_at(t)
    if rule == "sign":
        return (i < 0).astype(int)
    s = np.gradient(i, t)
    return (s < -i * R_TOT / L_TOT).astype(int)        # on a plateau: the sign of the current


def pwl(points):
    return "PWL(" + " ".join(f"{t:.9g} {v:.9g}" for t, v in points) + ")"


def logic_pwl(t, bits, edge=10e-9):
    pts = [(0.0, 5.0 * bits[0])]
    for j in range(1, len(t)):
        if bits[j] != bits[j - 1]:
            pts += [(t[j] - edge, 5.0 * bits[j - 1]), (t[j], 5.0 * bits[j])]
    pts.append((T_STOP, 5.0 * bits[-1]))
    return pwl(pts)


def b_source(out, fn, ins):
    hi = [f"(V({i.lower()})>2.5)" for i in ins]
    cond = {"not": f"!{hi[0]}", "and": " & ".join(hi), "nand": "!(" + " & ".join(hi) + ")",
            "or": " | ".join(hi)}[fn]
    return f"B_{out.lower()} {out.lower()} 0 V=if({cond},5,0)"


def sense_block(tag, sw, plus, minus):
    """AD8410A: 20 V/V about VMID, a 2.2 MHz pole, and its deglitch: a step on the switch node
    (sw) fires a 1 us one-shot that holds the output."""
    t = tag
    return f"""
E{t} s{t}_raw 0 VALUE={{ {VMID} + 20*V({plus},{minus}) }}
R{t}f s{t}_raw s{t}_f 100
C{t}f s{t}_f 0 723p
C{t}d {sw} d{t} 10p
R{t}d d{t} 0 1k
B{t}e e{t} 0 V=if(abs(V(d{t}))>2,5,0)
D{t}o e{t} o{t} DIDEAL
C{t}o o{t} 0 1n
R{t}o o{t} 0 {T_DEGLITCH / np.log(2) / 1e-9:.1f}
B{t}t trk{t} 0 V=5-V(o{t})
S{t}h s{t}_f s{t}_h trk{t} 0 SHOLD
C{t}h s{t}_h 0 100p"""


def netlist(name, rule, two_shunts):
    t = np.arange(0.0, T_STOP, 0.5e-6)
    iset = iset_at(t)
    d = dir_schedule(t, rule)
    vref = [(tb, VMID + GAIN_V_A * ib) for tb, ib in setpoint() if tb <= T_STOP]
    vref.append((T_STOP, VMID + GAIN_V_A * float(iset[-1])))
    en = ((t >= T_EN) & (t < T_ABORT)).astype(int)
    clamp = ((t < T_EN - 0.1e-6) | (t >= T_RECLAMP)).astype(int)
    vsense = "if(V(dir)>2.5, V(sa_h), V(sb_h))" if two_shunts else "V(sb_h)"
    gates = "\n".join(b_source(*g) for g in GATES)
    return f"""* Bipolar gradient driver, dual EPC2152 ({name}: DIR rule '{rule}', {'two shunts' if two_shunts else 'one shunt on leg B'})
.inc "{EPC_MODEL}"
.model DIDEAL D(Ron=0.1 Roff=1G Vfwd=0)
.model SHOLD SW(Ron=1 Roff=1G Vt=2.5 Vh=0)
VDD vdd 0 DC 12
VIN vin 0 DC {V_IN}
XU1 hsin_a lsin_a swa vboota vdd vin 0 EPC2152_model
CbootA vboota swa 4.7u
XU2 hsin_b lsin_b swb vbootb vdd vin 0 EPC2152_model
CbootB vbootb swb 4.7u
* load: SW_A - shunt A - ballast - coil - shunt B - SW_B
RshA swa na {R_SHUNT}
Lext na nm {L_EXT} Rser={R_EXT}
Lgrad nm nc {L_COIL} Rser={R_COIL + R_LEADS}
RshB nc swb {R_SHUNT}
RsnubA swa snA 100
CsnubA snA 0 2.2n
RsnubB swb snB 100
CsnubB snB 0 2.2n
{sense_block("A", "swa", "swa", "na")}
{sense_block("B", "swb", "nc", "swb")}
Bvs vsense 0 V={vsense}
Vref vref 0 {pwl(vref)}
Acomp vref vsense 0 0 0 cmp_n_int cmp_out 0 SCHMITT Vt=0 Vh={0.5 * BAND_A * GAIN_V_A:.5f} Td=10n Trise=5n Tfall=5n Vhigh=5 Vlow=0
Ven en 0 {logic_pwl(t, en)}
Vclamp clamp 0 {logic_pwl(t, clamp)}
Vdir dir 0 {logic_pwl(t, d)}
{gates}
.save V(swa) V(swb) V(vboota) V(vbootb) V(vref) V(vsense) V(dir) V(oA) V(oB) I(Lgrad)
.tran 0 {T_STOP} 0 0.5u
.end
"""


def run(name, rule, two_shunts):
    from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
    from simulate_inductor_trapezoid_gradient import parse_ltspice_tran_ascii_raw

    SPICE_DIR.mkdir(parents=True, exist_ok=True)
    cir = SPICE_DIR / f"{name}.cir"
    cir.write_text(netlist(name, rule, two_shunts), encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
    t, d = parse_ltspice_tran_ascii_raw(cir.with_suffix(".raw"))
    return measure(name, rule, two_shunts, t, d)


def window(t, a, b):
    return (t >= a) & (t <= b)


def plateau(t, i, a, b, swa, swb, d_on):
    m = window(t, a, b)
    v = (swb if d_on else swa)[m]
    rises = np.count_nonzero((v[:-1] < 6.0) & (v[1:] >= 6.0))
    return {"mean_A": float(np.mean(i[m])), "pp_mA": float(1e3 * (np.max(i[m]) - np.min(i[m]))),
            "f_sw_kHz": float(rises / (b - a) / 1e3)}


def measure(name, rule, two_shunts, t, d):
    i = d["i(lgrad)"]
    swa, swb = d["v(swa)"], d["v(swb)"]
    err = i - iset_at(t)
    on = window(t, T_EN + 5e-6, T_ABORT)
    hold_a, hold_b = d["v(oa)"] > 2.5, d["v(ob)"] > 2.5
    dirv = d["v(dir)"] > 2.5
    active_hold = np.where(dirv, hold_a, hold_b) if two_shunts else hold_b
    res = {
        "name": name, "dir_rule": rule, "two_shunts": two_shunts,
        "plateau_pos": plateau(t, i, 200e-6, 580e-6, swa, swb, False),
        "plateau_neg": plateau(t, i, 820e-6, 1280e-6, swa, swb, True),
        "max_err_ramp_through_zero_mA": float(1e3 * np.max(np.abs(err[window(t, 600e-6, 800e-6)]))),
        "max_err_ramp_to_zero_mA": float(1e3 * np.max(np.abs(err[window(t, 1300e-6, 1440e-6)]))),
        "max_err_while_enabled_mA": float(1e3 * np.max(np.abs(err[on]))),
        "sense_held_pct_neg_plateau": float(100 * np.mean(active_hold[window(t, 820e-6, 1280e-6)])),
        "min_vboot_a_V": float(np.min((d["v(vboota)"] - swa)[on])),
        "min_vboot_b_V": float(np.min((d["v(vbootb)"] - swb)[on])),
        "abort_swa_max_V": float(np.max(swa[window(t, T_ABORT, T_RECLAMP)])),
        "abort_swb_min_V": float(np.min(swb[window(t, T_ABORT, T_RECLAMP)])),
        "abort_decay_us": float(1e6 * (t[window(t, T_ABORT, T_RECLAMP) & (np.abs(i) < 0.01)][0] - T_ABORT))
        if np.any(window(t, T_ABORT, T_RECLAMP) & (np.abs(i) < 0.01)) else None,
    }
    print(f"  [{name}] " + ", ".join(f"{k}={v}" for k, v in res.items() if k not in ("name",)))
    return res, (t, i, dirv)


def figure(runs):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 2, figsize=(14, 9))
    (res, (t, i, dirv)) = runs["slope_two_shunts"]
    a = ax[0, 0]
    a.plot(t * 1e3, iset_at(t), "k--", lw=0.9, label="set-point")
    a.plot(t * 1e3, i, color="#1f77b4", lw=1.0, label="coil current")
    a.fill_between(t * 1e3, -3.6, 3.6, where=dirv, color="#ff7f0e", alpha=0.12, label="DIR = 1")
    a.axvline(T_ABORT * 1e3, color="#d62728", lw=0.8, ls=":", label="safe state (EN, CLAMP low)")
    a.set(title="(a) Gz, two shunts, DIR by the slope rule", xlabel="t (ms)", ylabel="I (A)", ylim=(-3.6, 3.6))
    a.legend(fontsize=8, loc="lower left")
    a.grid(alpha=0.3)

    a = ax[0, 1]
    for key, col, lbl in (("slope_two_shunts", "#1f77b4", "two shunts (quiet leg read)"),
                          ("slope_one_shunt", "#d62728", "one shunt on leg B (deglitched after each edge)")):
        r, (tt, ii, _) = runs[key]
        m = window(tt, 1000e-6, 1040e-6)
        a.plot((tt[m] - 1000e-6) * 1e6, ii[m], color=col, lw=1.0,
               label=f"{lbl}: {r['plateau_neg']['pp_mA']:.0f} mA p-p, {r['plateau_neg']['f_sw_kHz']:.0f} kHz")
    a.axhline(-3.0, color="k", ls="--", lw=0.8)
    a.set(title="(b) The -3 A plateau (DIR = 1, leg B switching)", xlabel="t - 1.000 ms (us)", ylabel="I (A)")
    a.legend(fontsize=8)
    a.grid(alpha=0.3)

    a = ax[1, 0]
    for key, col, lbl in (("slope_two_shunts", "#1f77b4", "DIR by the slope rule"),
                          ("sign_two_shunts", "#2ca02c", "DIR = sign of the set-point")):
        r, (tt, ii, _) = runs[key]
        m = window(tt, 580e-6, 1460e-6)
        a.plot(tt[m] * 1e3, 1e3 * (ii[m] - iset_at(tt[m])), color=col, lw=0.9, label=lbl)
    a.set(title="(c) Tracking error through the two ramps", xlabel="t (ms)", ylabel="I - I_set (mA)")
    a.legend(fontsize=8)
    a.grid(alpha=0.3)

    a = ax[1, 1]
    rows = [("", "slope, 2 shunts", "sign, 2 shunts", "slope, 1 shunt")]
    keys = ("slope_two_shunts", "sign_two_shunts", "slope_one_shunt")
    for lbl, f in (("+3 A ripple (mA p-p)", lambda r: f"{r['plateau_pos']['pp_mA']:.0f}"),
                   ("-3 A ripple (mA p-p)", lambda r: f"{r['plateau_neg']['pp_mA']:.0f}"),
                   ("-3 A switching (kHz)", lambda r: f"{r['plateau_neg']['f_sw_kHz']:.0f}"),
                   ("ramp through 0, max err (mA)", lambda r: f"{r['max_err_ramp_through_zero_mA']:.0f}"),
                   ("ramp to 0, max err (mA)", lambda r: f"{r['max_err_ramp_to_zero_mA']:.0f}"),
                   ("sense held, -3 A (%)", lambda r: f"{r['sense_held_pct_neg_plateau']:.0f}"),
                   ("min VBOOT-SW A / B (V)", lambda r: f"{r['min_vboot_a_V']:.1f} / {r['min_vboot_b_V']:.1f}"),
                   ("safe state: SW_A max, SW_B min (V)", lambda r: f"{r['abort_swa_max_V']:.1f}, {r['abort_swb_min_V']:.1f}")):
        rows.append((lbl,) + tuple(f(runs[k][0]) for k in keys))
    a.axis("off")
    tb = a.table(cellText=rows, loc="center", cellLoc="center", colWidths=[0.40, 0.2, 0.2, 0.2])
    tb.auto_set_font_size(False)
    tb.set_fontsize(8.5)
    tb.scale(1, 1.6)
    a.set_title("(d) Measured")
    fig.suptitle("AFE v2 bipolar gradient driver: dual EPC2152, DIR per channel (LTspice, EPC2152_model.net)")
    fig.tight_layout()
    png = RESULTS / "bipolar_gradient_driver.png"
    fig.savefig(png, dpi=150)
    print(f"Saved {png}")


def main():
    if check_logic():
        return 1
    if "--logic" in sys.argv:
        return 0
    runs = {}
    for key, rule, two in (("slope_two_shunts", "slope", True), ("sign_two_shunts", "sign", True),
                           ("slope_one_shunt", "slope", False)):
        runs[key] = run(f"bipolar_{key}", rule, two)
    out = {"logic": "16 of 16 states as intended, no shoot-through",
           "parameters": {"V_IN": V_IN, "R_total_ohm": R_TOT, "L_total_H": L_TOT, "gain_V_A": GAIN_V_A,
                          "band_A": BAND_A, "deglitch_s": T_DEGLITCH, "coil": "Gz T4: 2.07 ohm, 4.9 uH"},
           "runs": {k: v[0] for k, v in runs.items()}}
    (RESULTS / "bipolar_gradient_driver.json").write_text(json.dumps(out, indent=2), encoding="ascii")
    figure(runs)
    return 0


if __name__ == "__main__":
    os.chdir(WORKDIR)
    sys.path.insert(0, str(WORKDIR))
    sys.exit(main())
