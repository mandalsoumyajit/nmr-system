"""The v1.5 AFE's gradient stage (one DRV8412 full bridge) in LTspice: pulses, supply sequencing and faults.

    py -3 simulate_v15_gradient_stage.py            # all of it, a few minutes on 20 threads
    py -3 simulate_v15_gradient_stage.py pulse      # one group: pulse, step, order, fault

The circuit is the one on the v1.5 AFE's gradient sheets:

  * GRAD_EN goes through 1 uF into 10k and a Schmitt buffer: a hardware limit of about 10 ms on any pulse.
  * RESET_AB = limited GRAD_EN and "the AD3's 5 V is good" (STM809L, 4.63 V).  Reset low = all four FETs off.
  * PWM_A = RESET_AB and FAULT (the DRV8412's own, pulled up inside it) and the comparator's output.
  * PWM_B is grounded: half bridge B only ever holds its end of the coil low.
  * 10 uF after the ballast inductor, across the coil and its beads, carries the ripple, so the coil does not.
  * The gate supply is the battery through 10 ohm into 47 uF, so what the coil returns does not reach it.

The DRV8412 has no SPICE model from TI.  It is drawn here from its data sheet (SLES242H): 110 mohm FETs, body
diodes, 38 ns delay, 5.5 ns dead time, under-voltage lock-out 8.5 / 9.8 V, latched over-current, 1k pull-downs in
reset, bootstrap supply.  Where the data sheets do not say what a part does with too little supply, the model takes
the harmful answer: the sense amplifier reads "no current" and the comparator asks for more.
"""
from __future__ import annotations

import itertools
import json
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from simulate_gali74_ltc6269_ltspice import LTSPICE_EXE

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE / "ltspice_sim" / "v15_gradient_stage"
OUT = HERE / "results"

L_EXT, R_EXT = 100e-6, 0.028                        # Murata 1410460C
L_COIL, R_COIL = 2.1e-6, 1.21                       # v1.5's gradient coil, cold
R_SENSE, GAIN = 0.050, 20.0                         # shunt and AD8410A: 1.0 V/A
R_IN, R_DIV, R_FB = 1.0e3, 7.15e3, 45.3e3           # comparator + input: 0.86 A/V, 95 mA band, 4.35 A at 5 V
V_PG = 4.63                                         # STM809L
R_GD, C_GD, C_BULK = 10.0, 47e-6, 470e-6            # gate supply filter, bulk capacitor
C_OUT = 9e-6                                        # 10 uF X7R across the output, as it is at 6 V
C_LIM, R_LIM = 1e-6, 10e3                           # pulse limit
I_OC = 7.4                                          # 36k on OC_ADJ
C_BST = 220e-9
IDLE_A = 1e-3
TIMEOUT = 900                                       # seconds, for one LTspice run

SIGNALS = ["V(v12)", "V(gvdd)", "V(vreg)", "V(v5)", "V(e)", "V(w2)", "V(rst)", "V(pwma)", "V(swa)", "V(swb)",
           "V(vs)", "V(k)", "V(uvok)", "V(oc)", "V(bst)", "V(inp)", "I(Lext)", "I(Vcoil)"]


def pwl(points):
    return "PWL(" + " ".join(f"{t:.7e} {v:g}" for t, v in points) + ")"


def netlist(*, e, w2, v5, bat, t_end, vbat=12.6, r_bat=0.10, sink=True, r_coil=R_COIL, l_coil=L_COIL, sense=1.0,
            r_gd=R_GD, c_bulk=C_BULK, limit=True, t_por=1.0e-3, short=None, gate_fault=True, i_oc=I_OC, r_fb=R_FB,
            r_div=R_DIV, v_pg=V_PG, c_out=C_OUT):
    """One circuit.  e, w2, v5: PWL points of the AD3's lines; bat: PWL of the battery plug (1 = in)."""
    r_coil_net = f"Lcoil lx cn {l_coil} Rser={r_coil}" + (f"\nVsh shc 0 {pwl(short)}\nSsh lx cn shc 0 SWSH" if short else "")
    source = "Vb b0 0 {v}\nRb b0 b1 {r}".format(v=vbat, r=r_bat) if sink else \
        "Vb b00 0 {v}\nDb b00 b0 DS\nRb b0 b1 {r}".format(v=vbat, r=r_bat)      # a lab supply cannot take current back
    nfault = "V(fault)" if gate_fault else "V(v33)"
    return f"""* v1.5 gradient stage
{source}
Lb b1 b2 1u
Vplug plug 0 {pwl(bat)}
Splug b2 b3 plug 0 SWPLUG
Rarc b3 0 10Meg
* fuse, reverse-battery P-FET (its body diode, then its channel when the gate has charged)
Rf b3 b4 15m
Dq b4 v12 DQ
Rg1 v12 qg 470k
Rg2 qg 0 470k
Cg v12 qg 2n
Sq b4 v12 v12 qg SWQ
Cbulk v12 nb {c_bulk}
Rbulk nb 0 90m
Ccer v12 nc 14u
Rcer nc 0 4m
Rled v12 0 12k
Ripv v12 0 4.3k
* gate supply: RC from the battery; 22 mA idle once the chip's regulator runs
Rgd v12 gvdd {r_gd}
Cgd gvdd ng {C_GD}
Rcgd ng 0 0.6
Cgc gvdd 0 4u
Bidd gvdd 0 I=0.022*min(1,max(0,(V(gvdd)-1.5)/3))
Bvreg vr0 0 V=min(3.3,max(0,V(gvdd)-1.5))
Rvreg vr0 vreg 100
Cvreg vreg 0 0.1u
* under-voltage lock-out: on above 9.8 V, off below 8.5 V
Suv one uvok gvdd 0 SWUV
Vone one 0 1
Ruv uvok 0 10k
* the AD3 side: 5 V, 3.3 V regulator, supply monitor ({v_pg} V; its 140 ms minimum delay shortened to {t_por:g} s)
Vv5 v5 0 {pwl(v5)}
Bv33 v33a 0 V=min(3.3,max(0,V(v5)-0.15))
Rv33 v33a v33 1
Cv33 v33 0 2u
Bpgq pgq 0 V=if(V(v5)>{v_pg},1,0)
Rpg pgq pgd 1k
Cpg pgd 0 {t_por / 0.693 / 1e3:.4e}
Dpg pgd pgq DS
* (40 us from the 5 V's fall to its output's; below 1 V it follows the supply)
Rpgf pgq pgf 1k
Cpgf pgf 0 58n
Bpg pg 0 V=if(V(v5)<1,V(v5),V(v5)*(V(pgf)>0.5)*(V(pgd)>0.5))
* GRAD_EN (3.3 V through the AD3's 220 ohm), pulse limit, Schmitt buffer
Ve e0 0 {pwl(e)}
Re e0 e 220
Rpde e 0 10k
{"Clim e el " + str(C_LIM) if limit else "Rnolim e el 1"}
Rlim el 0 {R_LIM}
Dlim 0 el DB1
Rser el eb 1k
Cser eb 0 5p
Aeb eb 0 0 0 0 0 eok 0 SCHMITT Vt=1.35 Vh=0.25 Td=4n Trise=2n Tfall=2n
* three AND gates of the 74LVC08 (below 1.2 V of supply its outputs are taken to follow the supply)
Brst rsta 0 V=if(V(v33)<1.2,V(v33),V(v33)*(V(eok)>0.5)*(V(pg)>1.5))
Rrst rsta rst 20
Crst rst 0 20p
Rpdr rst 0 4.7k
Bpen pena 0 V=if(V(v33)<1.2,V(v33),V(v33)*(V(rst)>1.5)*({nfault}>1.5))
Rpen pena pen 20
Cpen pen 0 60p
Bpwm pwm0 0 V=if(V(v33)<1.2,V(v33),V(v33)*(V(pen)>1.5)*(V(k)>1.5))
Rpwm pwm0 pwma 1k
Cpwm pwma 0 8p
Rpdf pwm0 0 4.7k
* FAULT: 26k to VREG inside the chip, 100k to ground on the board, low in under-voltage or after an over-current
Rfl vreg fault 26k
Rfp fault 0 100k
Cfl fault 0 10p
Bfl fault 0 I=V(fault)/100*((V(uvok)<0.5)|(V(oc)>0.5))*(V(vreg)>2)
* AD3 W2 and the comparator
Vw2 w2 0 {pwl(w2)}
Rin w2 inp {R_IN}
Rdiv inp 0 {r_div}
Rfb inp k {r_fb}
Cinp inp 0 4p
Dcp inp v5 DB1
Dcn 0 inp DB1
Acmp inp vs 0 0 0 0 kd 0 SCHMITT Vt=0 Vh=3m Td=6n Trise=2n Tfall=2n
Bk k0 0 V=if(V(v5)<2.7,V(v5),V(v5)*V(kd))
Rk k0 k 30
Ck k 0 10p
* sense amplifier: one pole at 2.2 MHz; reads zero below 2.9 V of supply
Bd vd 0 V={GAIN * sense}*V(shp,swb)
Rd vd vp 1k
Cd vp 0 {1 / (2 * np.pi * 1e3 * 2.2e6):.4e}
Bs vs 0 V=if(V(v5)<2.9,0,min(max(V(vp),0.005),V(v5)-0.016))
* DRV8412: over-current latch (set by either FET pair, cleared by a rising reset), enable, half bridges
Boc ocx 0 V=if(max(abs(I(Vma)),abs(I(Vmb)))>{i_oc},1,0)
Roc ocx ocf 1k
Coc ocf 0 0.25n
Bnr nr 0 V=if(V(rst)<1.4,1,0)
Aoc ocf nr 0 0 0 0 oc 0 SRFLOP Trise=2n Tfall=2n
Ben en 0 V=if((V(rst)>1.4)&(V(uvok)>0.5)&(V(oc)<0.5),1,0)
Bpa pa 0 V=if(V(pwma)>1.4,1,0)
Apa pa 0 0 0 0 0 pd 0 SCHMITT Vt=0.5 Vh=0.1 Td=38n Trise=14n Tfall=14n
Aen en 0 0 0 0 0 ed 0 SCHMITT Vt=0.5 Vh=0.1 Td=30n Trise=2n Tfall=2n
Sbu one bsok bst swa SWBST
Rbu bsok 0 10k
Bha gha 0 V=V(ed)*V(bsok)*max(0,(V(pd)-0.7)/0.3)
Bla gla 0 V=V(ed)*max(0,(0.3-V(pd))/0.3)
Sha v12 na gha 0 SWF
Dha na v12 DB
Vma na swa 0
Sla na 0 gla 0 SWF
Dla 0 na DB
Slb nb2 0 ed 0 SWF
Dlb 0 nb2 DB
Dhb nb2 v12 DB
Vmb nb2 swb 0
Coa swa 0 500p
Cob swb 0 500p
Spa swa npa nr 0 SWP
Rpa npa 0 1k
Spb swb npb nr 0 SWP
Rpb npb 0 1k
Dbs gvdd bst DB1
Cbs bst swa {C_BST}
Bbs bst swa I=0.003*V(gha)
* load
Lext swa lx0 {L_EXT} Rser={R_EXT}
Cpx swa lx0 20p
Rlx swa lx0 50k
Lfb1 lx0 lx 0.2u Rpar=100
{r_coil_net}
Lfb2 cn cn2 0.2u Rpar=100
Rsh cn2 shq 25m
Vcoil shq shp 0
Cout lx0 co {c_out}
Rout co shp 4m
Rsense shp swb {R_SENSE}
.model SWPLUG SW(Ron=5m Roff=10Meg Vt=0.5 Vh=0)
.model SWSH SW(Ron=5m Roff=10Meg Vt=0.5 Vh=0)
.model SWQ SW(Ron=11m Roff=10Meg Vt=2.5 Vh=0.5)
.model SWUV SW(Ron=1 Roff=1G Vt=9.15 Vh=0.65)
.model SWBST SW(Ron=1 Roff=1G Vt=7 Vh=1)
.model SWF SW(Ron=0.11 Roff=1Meg Vt=0.5 Vh=-0.3)
.model SWP SW(Ron=1 Roff=10Meg Vt=0.5 Vh=0)
.model DB D(Ron=40m Roff=1Meg Vfwd=0.8)
.model DB1 D(Ron=5 Roff=100Meg Vfwd=0.65)
.model DQ D(Ron=20m Roff=10Meg Vfwd=0.7)
.model DS D(Ron=5m Roff=10Meg Vfwd=0.05)
.save {" ".join(SIGNALS)}
.options plotwinsize=0 numdgt=6
.tran 0 {t_end:.6e} 0 0.5u
.end
"""


def simulate(tag, **kw):
    WORK.mkdir(parents=True, exist_ok=True)
    cir = WORK / f"{tag}.cir"
    cir.write_text(netlist(**kw), encoding="ascii")
    raw = cir.with_suffix(".raw")
    raw.unlink(missing_ok=True)
    subprocess.run([str(LTSPICE_EXE), "-b", str(cir)], check=False, timeout=TIMEOUT)
    if not raw.exists():
        raise RuntimeError(f"{tag}: LTspice wrote no result; see {cir.with_suffix('.log')}")
    t, d = read_raw(raw)
    if t[-1] < 0.999 * kw["t_end"]:
        raise RuntimeError(f"{tag}: stopped at {t[-1]:.3e} s of {kw['t_end']:.3e}")
    raw.unlink()
    return t, d


def read_raw(path):
    """LTspice's binary .raw of a .tran: a UTF-16 header, then double time and single values."""
    blob = path.read_bytes()
    mark = "Binary:\n".encode("utf-16-le")
    at = blob.index(mark)
    head = blob[:at].decode("utf-16-le").splitlines()
    n = int(next(l for l in head if l.startswith("No. Variables")).split(":")[1])
    rows = int(next(l for l in head if l.startswith("No. Points")).split(":")[1])
    first = head.index("Variables:") + 1
    names = [head[first + k].split()[1].lower() for k in range(n)]
    rec = np.dtype([("t", "<f8"), ("v", "<f4", (n - 1,))])
    data = np.frombuffer(blob, rec, rows, at + len(mark))
    return np.abs(data["t"]), {names[k + 1]: data["v"][:, k].astype(float) for k in range(n - 1)}


def limits(t, d):
    """What must hold in every case whatever the order: each entry is a worst value over the whole run."""
    i = d["i(lext)"]
    over = d["v(pwma)"] - d["v(vreg)"]
    hot = over > 0.5
    dt = np.diff(t, append=t[-1])
    ready = d["v(v5)"] > 2.9                      # below this nothing on the AD3's side can be trusted
    return {"i_peak_A": float(np.abs(i).max()),
            "i_with_5V_low_A": float(np.abs(i[~ready]).max()) if (~ready).any() else 0.0,
            "gvdd_max_V": float(d["v(gvdd)"].max()), "pvdd_max_V": float(d["v(v12)"].max()),
            "pwm_over_vreg_V": float(over.max()), "pwm_over_us": float(dt[hot].sum() * 1e6),
            "pwm_injected_mA": float(max(0.0, (over - 0.5).max())),            # through the 1k in series
            "charge_mAs": float((np.abs(i) * dt).sum() * 1e3),
            "energy_coil_J": float((i ** 2 * dt).sum() * R_COIL), "oc_latched": bool((d["v(oc)"] > 0.5).any())}


def ramp(points, edge):
    """[(t, level), ...] as a PWL whose changes each take `edge` seconds."""
    out, last = [(0.0, points[0][1])], points[0][1]
    for t, v in points[1:]:
        out += [(t, last), (t + edge, v)]
        last = v
    return out


ON5, OFF5 = 5.0, 0.0


# ---------------------------------------------------------------- normal pulses
def pulse_case(tag, w2, width=2e-3, **kw):
    t1 = 8e-3
    t2, t3 = t1 + width, t1 + width + 2e-3
    t4 = t3 + width
    t, d = simulate("pulse_" + tag, e=ramp([(0, 0), (t1, 3.3), (t2, 0), (t3, 3.3), (t4, 0)], 5e-9), w2=[(0, 0), (1e-3, 0), (1.01e-3, w2)],
                    v5=[(0, 0), (1e-4, 5)], bat=[(0, 0), (1e-5, 0), (1.1e-5, 1)], t_end=t4 + 1e-3, **kw)
    i, dt = d["i(vcoil)"], np.diff(t, append=t[-1])                       # the coil's current, not the bridge's
    flat = (t > t1 + 0.4e-3) & (t < t2)
    q = [float((i * dt)[(t >= a - 1e-6) & (t < a + width + 0.9e-3)].sum()) for a in (t1, t3)]
    swa = d["v(swa)"]
    edges = np.count_nonzero((swa[:-1] < 6) & (swa[1:] >= 6) & flat[:-1])
    after = (t > t2) & (t < t3)
    alive = np.nonzero(after & (np.abs(i) > IDLE_A))[0]
    quiet = (t > t2 + 250e-6) & (t < t3 - 1e-6)
    idle = (t > 6e-3) & (t < t1 - 1e-6)
    return {"case": tag, "w2_V": w2, "mean_A": float((i * dt)[flat].sum() / dt[flat].sum()),
            "ripple_mA": float(np.ptp(i[flat]) * 1e3), "bridge_ripple_mA": float(np.ptp(d["v(vs)"][flat]) * 1e3), "f_sw_kHz": float(edges / (t2 - t1 - 0.4e-3) / 1e3),
            "pair_mismatch_pct": 100 * (q[1] / q[0] - 1) if q[0] > 1e-6 else 0.0, "rise_to_99_us": float((t[(t > t1) & (i > 0.99 * (i * dt)[flat].sum() / dt[flat].sum())][0] - t1) * 1e6) if w2 else 0.0,
            "decay_to_1mA_us": float((t[alive[-1]] - t2) * 1e6) if len(alive) else 0.0,
            "quiet_swa_pp_mV": float(np.ptp(swa[quiet]) * 1e3), "quiet_swb_pp_mV": float(np.ptp(d["v(swb)"][quiet]) * 1e3),
            "quiet_i_uA": float(np.abs(i[quiet]).max() * 1e6), "idle_i_uA": float(np.abs(i[idle]).max() * 1e6),
            "gvdd_min_V": float(d["v(gvdd)"][t > t1].min()), "bst_min_V": float((d["v(bst)"] - swa)[(t > t1) & (t < t2)].min()),
            **limits(t, d)}


def pulses():
    cases = [("0A3", dict(w2=0.3 / 0.86)), ("1A", dict(w2=1 / 0.86)), ("3A", dict(w2=3 / 0.86)), ("full", dict(w2=5.0)),
             ("full_low_battery_hot_coil", dict(w2=5.0, vbat=10.8, r_bat=0.2, r_coil=1.6)),
             ("full_lab_supply", dict(w2=5.0, vbat=12.0, r_bat=0.05, sink=False)),
             ("full_long_leads", dict(w2=5.0, vbat=12.6, r_bat=0.4)),
             ("full_no_output_cap", dict(w2=5.0, c_out=1e-12)), ("0A3_no_output_cap", dict(w2=0.3 / 0.86, c_out=1e-12)),
             ("no_setpoint", dict(w2=0.0)), ("too_long", dict(w2=5.0, width=20e-3)),
             ("full_no_filter_no_bulk", dict(w2=5.0, vbat=12.6, r_bat=0.1, r_gd=0.01, c_bulk=1e-9)),
             ("full_lab_no_filter_no_bulk", dict(w2=5.0, vbat=12.0, r_bat=0.05, sink=False, r_gd=0.01, c_bulk=1e-9))]
    return pool([lambda c=c: pulse_case(c[0], **c[1]) for c in cases])


# ---------------------------------------------------------------- the edges at each current
LEVELS = (0.1, 0.2, 0.35, 0.5, 1.0, 2.0, 3.0, 4.3)


def step_case(level, tag="", width=1e-3, **kw):
    t1, t2 = 6e-3, 6e-3 + width
    t, d = simulate(f"step_{level:g}{tag}", e=ramp([(0, 0), (t1, 3.3), (t2, 0)], 5e-9), w2=[(0, 0), (1e-3, 0), (1.01e-3, level / 0.86)],
                    v5=[(0, 0), (1e-4, 5)], bat=[(0, 0), (1e-5, 0), (1.1e-5, 1)], t_end=t2 + 0.8e-3, **kw)
    i, dt = d["i(vcoil)"], np.diff(t, append=t[-1])
    flat = (t > t2 - 0.5e-3) & (t < t2)
    mean = float((i * dt)[flat].sum() / dt[flat].sum())
    half = float(np.ptp(i[flat])) / 2                          # ripple, half its peak-to-peak
    up, down = (t >= t1) & (t < t2), t >= t2
    band = 0.02 * mean + half
    late = np.nonzero(up & (np.abs(i - mean) > band))[0][-1]
    gone = np.nonzero(down & (i > 0.01 * mean))[0]
    area = float((i * dt)[(t >= t1) & (t < t2 + 0.7e-3)].sum())
    keep = (t > t1 - 50e-6) & (t < t2 + 250e-6)
    grid = np.arange(t1 - 50e-6, t2 + 250e-6, 1e-6)
    return {"case": f"{level:g} A{tag}", "asked_A": level, "mean_A": mean, "ripple_mA": 2e3 * half,
            "rise_10_90_us": float((t[up & (i > 0.9 * mean)][0] - t[up & (i > 0.1 * mean)][0]) * 1e6),
            "settled_to_2pct_us": float((t[late] - t1) * 1e6), "overshoot_pct": float(100 * max(0.0, i[up].max() - mean - half) / mean),
            "undershoot_after_mA": float(-1e3 * min(0.0, i[down].min())), "fall_to_1pct_us": float((t[gone[-1]] - t2) * 1e6),
            "area_over_mean_x_width": area / (mean * width), "i_bridge_peak_A": float(d["i(lext)"].max()),
            "_t_us": [round(float(v), 3) for v in (grid - t1) * 1e6], "_i_A": [round(float(v), 5) for v in np.interp(grid, t[keep], i[keep])]}


def steps():
    jobs = [lambda v=v: step_case(v) for v in LEVELS]
    jobs += [lambda v=v: step_case(v, " low battery, hot coil", vbat=10.8, r_bat=0.2, r_coil=1.6) for v in (0.35, 4.3)]
    jobs += [lambda v=v: step_case(v, " no output capacitor", c_out=1e-12) for v in (0.35, 4.3)]
    rows = pool(jobs)
    plot_steps(rows)
    return rows


def plot_steps(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.4), dpi=130)
    colour = plt.get_cmap("viridis")
    main = [r for r in rows if r["case"].endswith(" A")]
    for n, r in enumerate(main):
        t, i = np.array(r["_t_us"]), np.array(r["_i_A"])
        c = colour(0.9 * n / (len(main) - 1))
        ax[0].plot(t, i / r["mean_A"], color=c, lw=1.3, label=f"{r['asked_A']:g} A")
        ax[1].plot(t - 1000, i / r["mean_A"], color=c, lw=1.3)
    for r, c in zip([r for r in rows if r["asked_A"] == 0.35 and "battery" not in r["case"]], ("#1f6feb", "#c2410c")):
        ax[2].plot(r["_t_us"], r["_i_A"], color=c, lw=1.0, label="10 uF fitted" if r["case"].endswith(" A") else "without it", zorder=3 if c == "#1f6feb" else 2)
    for a, title in zip(ax, ("Turn-on", "Turn-off", "0.35 A pulse, with and without the capacitor")):
        a.set_title(title, fontsize=10); a.set_xlabel("time (us)"); a.grid(alpha=0.3)
    ax[0].set_xlim(-10, 200); ax[1].set_xlim(-10, 200); ax[2].set_xlim(-20, 300)
    ax[0].set_ylabel("coil current / its settled value"); ax[2].set_ylabel("coil current (A)")
    ax[0].legend(fontsize=7, ncol=2, loc="lower right"); ax[2].legend(fontsize=8, loc="lower right")
    fig.suptitle("v1.5 gradient stage, simulated: the edges at each set current", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / "v15_gradient_step.png")


# ---------------------------------------------------------------- every order of four events, up and down
EVENTS = {"B": "battery", "V": "AD3 5 V", "E": "GRAD_EN", "W": "set-point"}


def order_case(up, down, slow, limit=True, gate_fault=True):
    """All four off; switched on in the order `up` and off in the order `down`, 3 ms apart, W2 at full scale and
    GRAD_EN never waiting for anything.  slow: the 5 V takes 2.5 ms and the plug bounces."""
    gap = 3e-3
    on = {k: 1e-3 + gap * n for n, k in enumerate(up)}
    t_mid = 1e-3 + 4 * gap + (12e-3 if limit else 3e-3)        # past the pulse limit, everything on
    pulse = (t_mid, t_mid + 1e-3)                              # one ordinary pulse, to show that it works
    down0 = t_mid + 4e-3
    off = {k: down0 + 0.5e-3 + gap / 2 * n for n, k in enumerate(down)}
    e5 = 2.5e-3 if slow else 20e-6
    v5 = [(0, 0), (on["V"], 0), (on["V"] + e5, 5), (off["V"], 5), (off["V"] + e5 / 2, 0)]
    e = ramp([(0, 0), (on["E"], 3.3), (t_mid - 1e-3, 0), (pulse[0], 3.3), (pulse[1], 0), (down0, 3.3), (off["E"], 0)], 5e-9)
    w = ramp([(0, 0), (on["W"], 5), (off["W"], 0)], 1e-6)
    b = [(0, 0)]
    for t0, a, z in ((on["B"], 0, 1), (off["B"], 1, 0)):
        if slow:
            for n in range(3):                                 # three bounces of 0.1 ms
                b += [(t0 + n * 2e-4, a), (t0 + n * 2e-4 + 1e-6, z), (t0 + n * 2e-4 + 1e-4, z), (t0 + n * 2e-4 + 1.01e-4, a)]
            t0 += 6e-4
        b += [(t0, a), (t0 + 1e-6, z)]
    tag = f"order_{''.join(up)}_{''.join(down)}_{'slow' if slow else 'fast'}{'' if limit else '_nolimit'}{'' if gate_fault else '_nogate'}"
    t, d = simulate(tag, e=e, w2=w, v5=v5, bat=b, t_end=down0 + 0.5e-3 + 2 * gap + 2e-3, limit=limit, gate_fault=gate_fault)
    i = d["i(lext)"]
    works = float(i[(t > pulse[0] + 0.5e-3) & (t < pulse[1])].mean())
    live = t < on["B"]
    if up.index("V") > up.index("B"):
        live = t < on["V"]
    return {"case": tag, "up": "".join(up), "down": "".join(down), "slow": slow, "pulse_A": works,
            "i_before_both_supplies_A": float(np.abs(i[live]).max()) if live.any() else 0.0,
            "i_end_A": float(np.abs(i[t > t[-1] - 0.2e-3]).max()), **limits(t, d)}


def orders():
    perms = list(itertools.permutations("BVEW"))
    jobs = []
    for n, up in enumerate(perms):
        # each order up is met with two different orders down, so all 24 of each kind are run at both speeds
        jobs.append(lambda u=up, q=perms[(n * 7 + 5) % 24]: order_case(u, q, False))
        jobs.append(lambda u=up, q=perms[(n * 11 + 3) % 24]: order_case(u, q, True))
    # the same with the pulse limit bridged, so that every guard stands on its own
    for up in perms:
        jobs.append(lambda u=up: order_case(u, tuple(reversed(u)), False, limit=False))
    # and with FAULT left out of the PWM gate, to show what that gate is for
    jobs.append(lambda: order_case(tuple("VWEB"), tuple("BEWV"), False, gate_fault=False))
    return pool(jobs)


# ---------------------------------------------------------------- faults in the middle of a pulse
def fault_case(tag, **kw):
    t1, t2, tf = 8e-3, 12e-3, 9e-3
    base = dict(e=ramp([(0, 0), (t1, 3.3), (t2, 0)], 5e-9), w2=[(0, 0), (1e-3, 0), (1.01e-3, 5)], v5=[(0, 0), (1e-4, 5)],
                bat=[(0, 0), (1e-5, 0), (1.1e-5, 1)], t_end=t2 + 2e-3)
    base.update(kw)
    t, d = simulate("fault_" + tag, **base)
    i = d["i(lext)"]
    return {"case": tag, "i_after_A": float(np.abs(i[t > t2 + 0.5e-3]).max()), "i_at_fault_plus_0ms5_A":
            float(np.abs(i[(t > tf + 0.5e-3) & (t < tf + 0.7e-3)]).max()), **limits(t, d)}


def faults():
    t1, tf = 8e-3, 9e-3
    on = [(0, 0), (1e-4, 5)]
    cases = [
        ("coil_short", dict(short=[(0, 0), (tf, 0), (tf + 1e-7, 1)])),
        ("coil_short_before", dict(short=[(0, 1)])),
        ("coil_open", dict(r_coil=1e6)),
        ("sense_dead", dict(sense=0.0)),
        ("sense_dead_and_enable_stuck", dict(sense=0.0, e=ramp([(0, 0), (t1, 3.3)], 5e-9), t_end=26e-3)),
        ("enable_stuck", dict(e=ramp([(0, 0), (t1, 3.3)], 5e-9), t_end=26e-3)),
        ("battery_pulled", dict(bat=[(0, 0), (1e-5, 0), (1.1e-5, 1), (tf, 1), (tf + 1e-6, 0)])),
        ("ad3_supply_lost", dict(v5=on + [(tf, 5), (tf + 1e-4, 0)])),
        ("ad3_supply_dips_to_4V", dict(v5=on + [(tf, 5), (tf + 5e-5, 4), (tf + 2e-4, 4), (tf + 2.5e-4, 5)])),
        ("ad3_supply_dips_to_2V", dict(v5=on + [(tf, 5), (tf + 5e-5, 2), (tf + 2e-4, 2), (tf + 2.5e-4, 5)])),
        ("ad3_supply_at_4V6", dict(v5=on + [(tf, 5), (tf + 5e-5, 4.65)])),
        ("ad3_supply_at_4V6_monitor_at_4V5", dict(v5=on + [(tf, 5), (tf + 5e-5, 4.51)], v_pg=4.50)),
        ("setpoint_negative", dict(w2=[(0, 0), (1e-3, 0), (1.01e-3, -5)])),
        ("battery_flat_9V", dict(vbat=9.0, r_bat=0.3)),
        ("battery_8V", dict(vbat=8.0, r_bat=0.3)),
        ("ad3_unplugged", dict(e=[(0, 0)], w2=[(0, 0)], v5=[(0, 0)])),
    ]
    return pool([lambda c=c: fault_case(c[0], **c[1]) for c in cases])


def pool(jobs, workers=6):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(lambda f: f(), jobs))


def main(which):
    for name, run in (("pulse", pulses), ("step", steps), ("order", orders), ("fault", faults)):
        if which and name not in which:
            continue
        rows = run()
        (OUT / f"v15_gradient_{name}.json").write_text(json.dumps(rows, indent=1) + "\n")
        print(f"== {name}: {len(rows)} runs")
        if name == "order":
            keys = ["i_peak_A", "i_with_5V_low_A", "i_before_both_supplies_A", "i_end_A", "gvdd_max_V", "pvdd_max_V", "pwm_over_vreg_V", "pwm_over_us", "energy_coil_J"]
            for group, sel in (("as designed", [r for r in rows if "nolimit" not in r["case"] and "nogate" not in r["case"]]),
                               ("pulse limit bridged", [r for r in rows if "nolimit" in r["case"]]),
                               ("without the FAULT gate", [r for r in rows if "nogate" in r["case"]])):
                print(f"  {group}: {len(sel)} runs, test pulse {min(r['pulse_A'] for r in sel):.3f} to {max(r['pulse_A'] for r in sel):.3f} A")
                for k in keys:
                    w = max(sel, key=lambda r: r[k])
                    print(f"    worst {k:26s} {w[k]:9.4f}   {w['case']}")
        else:
            for r in rows:
                print("  " + r["case"].ljust(30) + "  ".join(f"{k} {v:.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in r.items() if k != "case" and k[0] != "_"))


if __name__ == "__main__":
    main(sys.argv[1:])
