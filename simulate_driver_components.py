"""The AFE v2 gradient driver with its actual parts, in LTspice (docs/AFE_v2_Controller.md section 5):
the voltage-mode design of simulate_voltage_gradient_driver.py with every ideal block replaced.

Models, all shipped with LTspice or from the vendor:
  * EPC2152 x 2: EPC's behavioural model (docs/EPC2152_LTSPICE);
  * filter inductor: Coilcraft XAL6060-472ME, 4.7 uH, 14.4 mOhm max (xal60xx.pdf, 02/25/26), its
    LTspice database entry (Rpar 9.28 k) and its 21 MHz self-resonance (Cpar 12 pF);
  * the integrator, the coil-voltage difference amplifier, the u-inverter and the W2 buffer: ADA4807-4
    (one amplifier each; LTspice's ADA4807-4.sub), 5 V single supply;
  * the PWM comparators: LT1715 (LTspice's LT1715.sub), VCC 5 V, VEE 0, outputs at 3.3 V;
  * the current monitor: AD8410A (LTspice's AD8410A.lib, its own deglitch), reference GRAD_ZERO;
  * W2: a 2.5 V +- 1 V triangle through a 9 MHz pole (the AD3's Wavegen at -3 dB through the cable).
Still behavioural: the 74LVC gates (3 ns each, 3.3 V), the reset switch across the integrator, the DAC.

The modulator compares u and its inverse against ONE carrier: leg A switches on u > TRI, leg B on
(2 GRAD_ZERO - u) > TRI.  The inverter acts on u, which carries only the loop's bandwidth, not on the
1.571 MHz carrier, whose phase it would shift (a duty error between the legs).

    python simulate_driver_components.py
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
import simulate_bipolar_gradient_driver as bip   # noqa: E402  (pwl, b_source, the EPC2152 model path)
import simulate_voltage_gradient_driver as vm    # noqa: E402  (the gate network, target, measure)

RESULTS = WORKDIR / "results"
SPICE_DIR = RESULTS / "ltspice_components"
VMID = 2.5
H_V = vm.H_V                              # 2.5 V per 11 V
F_SW = vm.F_SW
# differential integrator: crossover f_v = (VIN / 1 V) H_V / (2 pi R_I C_I)
F_V = 80e3
C_I = 1e-9
R_I = vm.KM * H_V / (2 * math.pi * F_V * C_I)         # 5.43 k: 5.49 k E96
R_I_E96 = 5.49e3
# difference amplifier: gain 10 k / 44.2 k = 0.2262 (H_V = 0.2273)
R_DIN, R_DF = 44.2e3, 10.0e3
L_F, C_F, R_D, C_D = 4.7e-6, 100e-9, 6.8, 470e-9      # XAL6060-472; 100 nF C0G; damper 6.8 R + 470 nF
LF_RSER, LF_RPAR, LF_CPAR = 14.4e-3, 9280.0, 12e-12


def netlist(name, coil="Gx", r_scale=1.0, heat_per_s=0.0, v_cmd=None, t_cmd=None):
    r, l, _ = vm.COIL[coil]
    r_true = (r + vm.R_LEADS) * r_scale
    h_v = R_DF / R_DIN
    vcmd = bip.pwl([(float(a), VMID + h_v * float(b)) for a, b in zip(t_cmd, v_cmd)])
    en = bip.pwl([(0, 0), (vm.T_EN - 1e-8, 0), (vm.T_EN, 3.3), (vm.T_STOP, 3.3)])
    clamp = bip.pwl([(0, 3.3), (vm.T_EN - 1.1e-7, 3.3), (vm.T_EN - 1e-7, 0), (vm.T_STOP, 0)])
    heat = f"(1+{heat_per_s}*max(time-{60e-6},0))"
    period = 1 / F_SW
    gates = []
    for out, fn, ins in vm.GATES:                       # 3.3 V logic, 3 ns per gate
        hi = [f"(V({i.lower()})>1.65)" for i in ins]
        cond = {"not": f"!{hi[0]}", "and": " & ".join(hi), "or": " | ".join(hi)}[fn]
        o = out.lower()
        gates.append(f"B_{o} {o}_i 0 V=if({cond},3.3,0)\nR_{o} {o}_i {o} 100\nC_{o} {o} 0 30p")
    return f"""* AFE v2 gradient driver with its actual parts, {coil} ({name}): R x {r_scale}, heating {heat_per_s}/s
.inc "{bip.EPC_MODEL}"
.lib ADA4807-4.sub
.lib LT1715.sub
.lib AD8410A.lib
.model SRST SW(Ron=20 Roff=1G Vt=1.65 Vh=0)
V5 v5 0 5
V33 v33 0 3.3
VDD vdd 0 12
VIN vin 0 12
Vgz gz 0 {VMID}
* W2: the carrier, through the AD3's 9 MHz, buffered once
Vw2 w2raw 0 PULSE({VMID - 1} {VMID + 1} 0 {period / 2:.6e} {period / 2:.6e} 0 {period:.6e})
Rw2 w2raw w2 177
Cw2 w2 0 100p
XBUF w2 tri v5 0 tri ADA4807-4
* the bridge
XU1 hsin_a lsin_a swa vboota vdd vin 0 EPC2152_model
CbootA vboota swa 4.7u
XU2 hsin_b lsin_b swb vbootb vdd vin 0 EPC2152_model
CbootB vbootb swb 4.7u
CinA vin 0 10u Rser=5m
* the filter, XAL6060-472 per leg, 100 nF C0G and an R-C damper per terminal
LfA swa fa {L_F} Rser={LF_RSER} Rpar={LF_RPAR} Cpar={LF_CPAR}
CfA fa 0 {C_F} Rser=5m Lser=0.5n
RdA fa dA {R_D}
CdA dA 0 {C_D} Rser=10m
LfB swb fb {L_F} Rser={LF_RSER} Rpar={LF_RPAR} Cpar={LF_CPAR}
CfB fb 0 {C_F} Rser=5m Lser=0.5n
RdB fb dB {R_D}
CdB dB 0 {C_D} Rser=10m
* shunt and coil
Rsh fa n1 25m
Lcoil n1 n2 {l}
Bcoil n2 fb I=V(n2,fb)/({r_true}*{heat})
* AD8410A monitor on the shunt (IN- GND REF2 OUT VS REF1 IN+)
XMON n1 0 gz mon v5 gz fa AD8410A
* the coil-voltage difference amplifier: vs = GZ + (10k/44.2k)(V(fa) - V(fb)): FA on the + side
RSA fb dn {R_DIN}
RSF dn vs {R_DF}
CSF dn vs 4.7p
RSB fa dp {R_DIN}
RSG dp gz {R_DF}
XDIF dp dn v5 0 vs ADA4807-4
* the differential integrator: u = GZ + (1/RC) integral(vcmd - vs)
Vcmd vcmd 0 {vcmd}
RIP vcmd ip {R_I_E96}
CIP ip gz {C_I}
RIN vs in {R_I_E96}
CIN in u {C_I}
XINT ip in v5 0 u ADA4807-4
Ben_n en_n 0 V=3.3-V(en)
SR1 in u en_n 0 SRST
SR2 ip gz en_n 0 SRST
* the inverter on u: u_n = 2 GZ - u
RNI u nn 10k
RNF nn u_n 10k
XINV gz nn v5 0 u_n ADA4807-4
* the PWM comparators (In+ In- Vcc Vee VS+ GND OUT)
XCA u tri v5 0 v33 0 pwm_a LT1715
XCB u_n tri v5 0 v33 0 pwm_b LT1715
Ven en 0 {en}
Vclamp clamp 0 {clamp}
{chr(10).join(gates)}
.save V(fa) V(fb) V(swa) V(swb) V(vboota) V(vbootb) V(u) V(u_n) V(vs) V(vcmd) V(tri) V(mon) V(pwm_a) V(pwm_b) I(Lcoil)
.tran 0 {vm.T_STOP} 0 20n
.end
"""


def simulate(name, **kw):
    from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
    from simulate_inductor_trapezoid_gradient import parse_ltspice_tran_ascii_raw

    SPICE_DIR.mkdir(parents=True, exist_ok=True)
    cir = SPICE_DIR / f"{name}.cir"
    text = netlist(name, **kw)
    reuse = "--reuse" in sys.argv and cir.exists() and cir.with_suffix(".raw").exists() \
        and cir.read_text(encoding="ascii") == text
    if not reuse:
        cir.write_text(text, encoding="ascii")
        subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
    return parse_ltspice_tran_ascii_raw(cir.with_suffix(".raw"))


def extra(t, d):
    """What the ideal blocks could not show: the analog chain's own errors and ranges."""
    tu, vcmd = vm.resample(t, d["v(vcmd)"])
    _, vs = vm.resample(t, d["v(vs)"])
    _, u = vm.resample(t, d["v(u)"])
    _, un = vm.resample(t, d["v(u_n)"])
    _, mon = vm.resample(t, d["v(mon)"])
    _, i = vm.resample(t, d["i(lcoil)"])
    _, fa = vm.resample(t, d["v(fa)"])
    _, fb = vm.resample(t, d["v(fb)"])
    w = (tu >= vm.READOUT_WINDOW[0]) & (tu <= vm.READOUT_WINDOW[1])
    vd = vm.period_mean(tu, fa - fb)
    im = vm.period_mean(tu, i)
    monm = vm.period_mean(tu, mon)
    on = (tu > vm.T_EN + 5e-6)
    return {
        "coil_v_error_mV": float(1e3 * np.mean((vd - (vcmd - VMID) / (R_DF / R_DIN))[w])),
        "sense_scale_V_per_V": R_DF / R_DIN,
        "u_range_V": [float(np.min(u[on])), float(np.max(u[on]))],
        "u_plus_u_n_minus_5V_mV": float(1e3 * np.mean((u + un - 2 * VMID)[w])),
        "monitor_V_per_A": float(np.polyfit(im[w], monm[w], 1)[0]) if np.ptp(im[w]) > 0 else None,
        "monitor_at_readout_A": float((np.mean(monm[w]) - VMID) / 0.5),
        "coil_at_readout_A": float(np.mean(im[w])),
    }


def main():
    r_hat, l_hat = vm.r_model("Gx")
    t_cmd = np.arange(0, vm.T_STOP, 0.5e-6)
    i_t = np.interp(t_cmd, *zip(*vm.target()))
    v0 = vm.command_from_model(t_cmd, i_t, r_hat, l_hat)
    print(f"R_I {R_I:.0f} -> {R_I_E96:.0f} ohm, C_I {C_I * 1e9:.1f} nF; sense {R_DF / R_DIN:.4f} V/V")
    out = {}
    for key, rs, heat, iters in (("nominal", 1.0, 0.0, 1), ("R+20_heating", 1.2, 4.0, 3)):
        v = v0.copy()
        for it in range(iters):
            name = f"comp_gx_{key}_it{it}"
            t, d = simulate(name, r_scale=rs, heat_per_s=heat, v_cmd=v, t_cmd=t_cmd)
            res, run = vm.measure(t, d)
            res.update(extra(t, d))
            res["iteration"] = it
            out[name] = res
            print(f"  [{name}] " + ", ".join(f"{k}={v_}" if not isinstance(v_, float) else f"{k}={v_:.4g}"
                                          for k, v_ in res.items()))
            v, _ = vm.learn(t_cmd, v, run, r_hat, l_hat)
    (RESULTS / "driver_components.json").write_text(json.dumps(out, indent=2), encoding="ascii")
    return 0


if __name__ == "__main__":
    os.chdir(WORKDIR)
    sys.exit(main())
