"""The gradient bang-bang loop as built on the AFE, before and after the 2026-10-19 logic fix.

    python simulate_gradient_logic_fix.py

`simulate_bangbang_gradient_controller.py` drove the bridge with ideal logic equations (the
INTENDED behaviour) and an idealised sensor (10 V/V, 25 ns).  The board did something else:
its 74LVC08 gave HSIN_A = E*K, LSIN_A = LSIN_B = E*C, HSIN_B = 0 (E = GRAD_EN, C = IDLE_CLAMP,
K = CMP_OUT), which cannot ramp the current (a +G pulse needs LSIN_B = 1, which also sets
LSIN_A, and K = 1 then puts both inputs of half-bridge A high: the EPC2152 lockout turns both
FETs off).  This runs the loop with the gates the boards actually carry, each with its delay:

    as built : HSIN_A = E.K          LSIN_A = E.C              LSIN_B = E.C      HSIN_B = 0
    fixed    : HSIN_A = E.K          LSIN_A = E./K + /E.C      LSIN_B = E + C    HSIN_B = 0
               (74LVC08 + 74LVC2G04 + 74LVC2G32)

with the current-sense amplifier modelled at its datasheet bandwidth (INA240A1: 20 V/V, 400 kHz,
2 V/us; AD8410A: 20 V/V, 2.2 MHz, 10 V/us), the comparator's real input network (W2 through 1k,
249k hysteresis from the output, 9.09k divider leg to ground: 4.49 A at W2 = 5 V) and the
EPC2152 behavioural model.  Writes results/gradient_logic_fix.json and .png.
"""

from __future__ import annotations

import json
import pathlib
import subprocess

import numpy as np

from simulate_bangbang_gradient_controller import (EPC_MODEL_PATH, L_GRAD_H, R_GRAD_OHM, R_LEADS_PCB_OHM,
                                                    R_SENSE_OHM)
from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE
from simulate_inductor_trapezoid_gradient import parse_ltspice_tran_ascii_raw

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE / "ltspice_sim" / "gradient_logic_fix"
L_EXT_H, R_EXT_OHM = 100e-6, 0.028          # Murata 1410460C ballast (100 uH)
SENSE_GAIN = 20.0                           # INA240A1 and AD8410A: 20 V/V -> 1.0 V/A on 50 mOhm
R_IN, R_FB, R_DIV = 1.0e3, 249e3, 9.09e3    # comparator +IN network
T_GATE = 3.0e-9                             # 74LVC propagation at 5 V
T_CMP = 4.5e-9                              # TLV3501
SENSORS = {"INA240A1": (400e3, 2.0e6), "AD8410A": (2.2e6, 10.0e6)}   # (f_-3dB, slew V/s)


def v_ref_gain() -> float:
    """W2 -> comparator +IN with the output low: R_DIV || R_FB against R_IN."""
    par = R_DIV * R_FB / (R_DIV + R_FB)
    return par / (R_IN + par)


def hyst_v() -> float:
    """Output 0 -> 5 V moves +IN by this much (the band, in volts = amps at 1 V/A)."""
    par = R_IN * R_DIV / (R_IN + R_DIV)
    return 5.0 * par / (par + R_FB)


def netlist(name: str, logic: str, sensor: str, w2_v: float, vin: float, t_pulse: float) -> str:
    f3, slew = SENSORS[sensor]
    c_s = 1.0 / (2 * np.pi * 1e3 * f3)
    t_clamp_off, t1, t2 = 0.60e-3, 0.62e-3, 0.62e-3 + t_pulse
    t_reclamp = t2 + 0.35e-3
    gates = {
        "as_built": ["Bha hsin_a 0 V=5*(V(e_d)>2.5)*(V(k_d)>2.5)",
                     "Bla lsin_a 0 V=5*(V(e_d)>2.5)*(V(c_d)>2.5)",
                     "Blb lsin_b 0 V=5*(V(e_d)>2.5)*(V(c_d)>2.5)"],
        # fixed: K -> 2G04 -> 08 -> 2G32 for LSIN_A (three gate delays), K -> 08 for HSIN_A (one)
        "fixed": ["Bkn kn 0 V=5*(V(k)<2.5)", "Ben en 0 V=5*(V(e)<2.5)",
                  "Bkn_d kn_d 0 V=delay(V(kn),{T_GATE})".format(T_GATE=T_GATE),
                  "Ben_d en_d 0 V=delay(V(en),{T_GATE})".format(T_GATE=T_GATE),
                  "Bha hsin_a 0 V=5*(V(e_d)>2.5)*(V(k_d)>2.5)",
                  "Bp1 p1 0 V=5*(V(e_d)>2.5)*(V(kn_d)>2.5)",
                  "Bp2 p2 0 V=5*(V(en_d)>2.5)*(V(c_d)>2.5)",
                  "Bp1d p1d 0 V=delay(V(p1),{T_GATE})".format(T_GATE=T_GATE),
                  "Bp2d p2d 0 V=delay(V(p2),{T_GATE})".format(T_GATE=T_GATE),
                  "Bla_raw la_raw 0 V=5*((V(p1d)>2.5)|(V(p2d)>2.5))",
                  "Bla lsin_a 0 V=delay(V(la_raw),{T_GATE})".format(T_GATE=T_GATE),
                  "Blb lsin_b 0 V=5*((V(e_d)>2.5)|(V(c_d)>2.5))"],
    }[logic]
    return f"""* gradient loop, {name}: {logic} logic, {sensor}
.inc "{EPC_MODEL_PATH}"
VDD vdd 0 DC {vin}
VIN vin 0 DC {vin}
XU1 hsin_a lsin_a swa VbootA vdd vin 0 EPC2152_model
CbootA VbootA swa 4.7u
XU2 hsin_b lsin_b swb VbootB vdd vin 0 EPC2152_model
CbootB VbootB swb 4.7u
Lext swa n_mid {L_EXT_H} Rser={R_EXT_OHM}
Lgrad n_mid n_coil {L_GRAD_H} Rser={R_GRAD_OHM + R_LEADS_PCB_OHM}
Rsense n_coil swb {R_SENSE_OHM}
RsnA swa nsa 100
CsnA nsa 0 2.2n
RsnB swb nsb 100
CsnB nsb 0 2.2n
* current-sense amplifier: 20 V/V, one pole at f_-3dB, slew-limited, output 5 mV .. 4.984 V
Bdiff vd 0 V={SENSE_GAIN}*V(n_coil,swb)
Rp vd vp 1k
Cp vp 0 {c_s:.4e}
Bslew vs_raw 0 V=V(vp)
Bsense vsense 0 V=min(max(V(vs_raw),0.005),4.984)
* AD3 W2 set-point and the comparator +IN network (1k in, 9.09k to ground, 249k from the output)
Vw2 w2 0 DC {w2_v}
Rin w2 inp {R_IN}
Rdiv inp 0 {R_DIV}
Rfb inp k {R_FB}
Acmp inp vsense 0 0 0 0 k_raw 0 SCHMITT Vt=0 Vh=0.2m Td={T_CMP} Trise=2n Tfall=2n Vhigh=5 Vlow=0
Bk k 0 V=V(k_raw)
* AD3 DIO: IDLE_CLAMP high (bootstrap precharge) until just before GRAD_EN, released for the pulse
* and the 350 us discharge, then re-asserted
Ve e 0 PWL(0 0 {t1:.6e} 0 {t1 + 5e-9:.6e} 5 {t2:.6e} 5 {t2 + 5e-9:.6e} 0)
Vc c 0 PWL(0 5 {t_clamp_off:.6e} 5 {t_clamp_off + 5e-9:.6e} 0 {t_reclamp:.6e} 0 {t_reclamp + 5e-9:.6e} 5)
Bk_d k_d 0 V=delay(V(k),{T_GATE})
Be_d e_d 0 V=delay(V(e),{T_GATE})
Bc_d c_d 0 V=delay(V(c),{T_GATE})
{chr(10).join(gates)}
Vhb hsin_b 0 0
.save V(swa) V(swb) V(VbootA) V(vsense) V(k) V(hsin_a) V(lsin_a) V(lsin_b) I(Lgrad)
.tran 0 {t_reclamp + 0.2e-3:.6e} 0 20n
.end
"""


def run(name: str, logic: str, sensor: str, w2_v: float = 3.5, vin: float = 12.0, t_pulse: float = 1.5e-3) -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    cir = WORK / f"{name}.cir"
    cir.write_text(netlist(name, logic, sensor, w2_v, vin, t_pulse), encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
    t, d = parse_ltspice_tran_ascii_raw(cir.with_suffix(".raw"))
    i = d["i(lgrad)"]
    t1, t2 = 0.62e-3, 0.62e-3 + t_pulse
    flat = (t > t1 + 0.4e-3) & (t < t2 - 20e-6)
    ha, la = d["v(hsin_a)"] > 2.5, d["v(lsin_a)"] > 2.5
    both = ha & la
    swa = d["v(swa)"]
    edges = np.where((swa[:-1] < 6.0) & (swa[1:] >= 6.0) & flat[:-1])[0]
    dur = t[flat][-1] - t[flat][0] if flat.any() else 1.0
    after = (t > t2 + 0.35e-3)
    target = v_ref_gain() * w2_v
    out = {"name": name, "logic": logic, "sensor": sensor, "w2_V": w2_v, "vin_V": vin,
           "target_A_low_threshold": target, "band_A": hyst_v(),
           "I_peak_A": float(i.max()), "I_flat_mean_A": float(i[flat].mean()) if flat.any() else 0.0,
           "I_flat_pp_mA": float(1e3 * (i[flat].max() - i[flat].min())) if flat.any() else 0.0,
           "f_sw_kHz": float(len(edges) / dur * 1e-3) if len(edges) > 1 else 0.0,
           "min_Vboot_A_V": float((d["v(vboota)"] - swa)[(t > t1) & (t < t2)].min()),
           "time_both_inputs_high_us": float(np.sum(np.diff(t)[both[:-1]]) * 1e6),
           "I_after_discharge_A": float(abs(i[after]).max()) if after.any() else None}
    out["_trace"] = (t, i, d["v(vsense)"])
    return out


def main() -> None:
    cases = [
        run("as_built_ina240", "as_built", "INA240A1"),
        run("fixed_ina240", "fixed", "INA240A1"),
        run("fixed_ad8410a", "fixed", "AD8410A"),
        run("fixed_ad8410a_sag", "fixed", "AD8410A", vin=11.0),
        run("fixed_ad8410a_w2max", "fixed", "AD8410A", w2_v=5.0),
    ]
    for c in cases:
        print(f"{c['name']:22s} peak {c['I_peak_A']:6.3f} A  flat {c['I_flat_mean_A']:6.3f} A  ripple {c['I_flat_pp_mA']:6.1f} mA  "
              f"f_sw {c['f_sw_kHz']:6.1f} kHz  min Vboot {c['min_Vboot_A_V']:5.2f} V  both-high {c['time_both_inputs_high_us']:8.2f} us  "
              f"after discharge {c['I_after_discharge_A']}")
    rows = [{k: v for k, v in c.items() if not k.startswith("_")} for c in cases]
    (HERE / "results" / "gradient_logic_fix.json").write_text(json.dumps(rows, indent=1) + "\n")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.8), dpi=140)
    for c in cases:
        t, i, _ = c["_trace"]
        a1.plot(t * 1e3, i, lw=1.1, label=f"{c['name']}: flat {c['I_flat_mean_A']:.2f} A")
        z = (t > 1.40e-3) & (t < 1.43e-3)
        if c["logic"] == "fixed" and c["vin_V"] == 12.0 and c["w2_V"] == 3.5:
            a2.plot(t[z] * 1e6, i[z] * 1e3, lw=1.2, label=f"{c['sensor']}: {c['I_flat_pp_mA']:.0f} mA p-p, {c['f_sw_kHz']:.0f} kHz")
    a1.set_xlabel("t (ms)"); a1.set_ylabel("gradient current (A)"); a1.grid(alpha=0.3); a1.legend(fontsize=7)
    a1.set_title("As built the current never ramps; fixed it regulates")
    a2.set_xlabel("t (us)"); a2.set_ylabel("current (mA)"); a2.grid(alpha=0.3); a2.legend(fontsize=8)
    a2.set_title("Flat-top ripple: sensor bandwidth sets it")
    fig.tight_layout(); fig.savefig(HERE / "results" / "gradient_logic_fix.png")
    print("wrote results/gradient_logic_fix.json and .png")


if __name__ == "__main__":
    main()
