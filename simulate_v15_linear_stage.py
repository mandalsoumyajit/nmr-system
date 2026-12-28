"""The two-way linear gradient driver for the v1.5 AFE in LTspice: speed, stability, zero, faults and every power order.

    py -3 simulate_v15_linear_stage.py              # all of it, about two minutes
    py -3 simulate_v15_linear_stage.py step         # one group: step, margin, zero, pair, fault, order

One 12 V battery, one 50 mohm sense resistor on the high side, one sense amplifier (INA240A1, zero drift), and the coil between
two identical halves.  Each half is the usual loop, an integrator (half an OPA2182, zero drift) driving a MOSFET as a source
follower, plus a MOSFET that holds its end of the coil at ground whenever the half is idle.  DIO8 gives a plus pulse, DIO9 a
minus pulse, W2 the size.  All four MOSFETs are the same part, IRLR2905.

Between pulses three small FETs per half, driven by one node that the battery pulls up, turn the half off: one is the
inverter for DIO8 or DIO9, one shorts the loop's capacitor, one holds the follower's gate at ground.  One more, in series
with both inverters, keeps everything off without the AD3's 5 V.  1 uF and 10k in each DIO line end any pulse after about 10 ms.

The amplifiers are drawn from their data sheets (gain-bandwidth, slew rate, rails, offset); the MOSFETs are approximate.
Where a data sheet does not say what a part does with too little supply, the model takes the harmful answer: the sense
amplifier reads "no current".
"""
from __future__ import annotations

import itertools
import json
import subprocess
import sys

import numpy as np

import simulate_v15_gradient_stage as bridge
from simulate_v15_gradient_stage import HERE, LTSPICE_EXE, OUT, pool, pwl, ramp

bridge.WORK = HERE / "ltspice_sim" / "v15_linear_stage"

L_COIL, R_COIL, L_LEAD, R_LEAD = 2.1e-6, 1.21, 0.5e-6, 0.10
R_SENSE = 0.050                                     # with 20 V/V: 1.0 V/A
R_W1, R_W2 = 1.0e3, 5.23e3                          # 0.84 A/V: 4.2 A at 5 V, inside the sense amplifier's range
A_PER_V = R_W2 / (R_W1 + R_W2)
R_INT, C_INT, R_GATE = 10e3, 470e-12, 1e3
SIGNALS = ["V(v12)", "V(vsw)", "V(vc)", "V(lxa)", "V(lxb)", "V(mon)", "V(v5)", "V(rst)", "V(oa)", "V(ob)", "V(e1a)", "V(e1b)",
           "I(Vcoil)", "I(Vqaa)", "I(Vqba)", "I(Vqab)", "I(Vqbb)", "I(Rsense)", "V(gla)", "V(glb)"]


def netlist(*, e, w2, v5, bat, t_end, d=None, vbat=12.6, r_bat=0.10, r_coil=R_COIL, l_coil=L_COIL, l_lead=L_LEAD, r_lead=R_LEAD, sense=1.0,
            limit=True, short=None, open_=None, earth=None, shorted=None, low_open=False, vos=0.0, sos=0.0, vth=1.6, vth_b=None,
            temp=27, ac=False, gear=False):
    """e: when a pulse is asked for; d: high asks for a minus pulse (the software then raises DIO9, not DIO8)."""
    guess = w2[-1][1] * A_PER_V * (r_coil + r_lead + 0.02)      # where the .ac run should look for its operating point

    def half(x):
        """One direction: its DIO line, the clamps, the integrator, the follower, and the FET to ground at the same end."""
        if ac and x == "b":                                     # loop gain: the idle half is only its FET to ground
            return "Rglb v12 glb 10k\nMlb lxb glb 0 0 MPb\nVqab ob 0 0\nVqbb e1b 0 0"
        en="V(e0)*(V(d0)<1.65)" if x=="a" else "V(e0)*(V(d0)>=1.65)"
        return f"""Be{x} en0{x} 0 V={en}
Re{x} en0{x} en1{x} 220
{f'Ct{x} en1{x} en{x} 1u' if limit and not ac else f'Rct{x} en1{x} en{x} 1'}
Rt{x} en{x} 0 10k
Dt{x} 0 en{x} DS
Rgl{x} v12 gl{x} 10k
Sgl{x} gl{x} com en{x} com SWN
{f"Rop{x} lx{x} 0 10Meg" if low_open and x=="b" else f"Ml{x} lx{x} gl{x} 0 0 MP{x}"}
{f'Dtop{x} lx{x} v12 DFAST' if not ac else '* .'}
Srs{x} inv{x} o{x} gl{x} inv{x} SWCL
Sgc{x} e1{x} 0 gl{x} 0 SWCL
Vos{x} set setp{x} {vos if x=="a" else -vos}
Gea{x} 0 g1{x} VALUE={{ 1e-4*tanh({2*np.pi*5e6*1e-11/1e-4}*(V(setp{x})-V(inv{x})))*V(oklive) }}
Cea{x} g1{x} 0 10p
Rog{x} g1{x} 0 1G
Dh{x} g1{x} hi DI
Dl{x} lo g1{x} DI
Bo{x} o0{x} 0 V=V(g1{x})*V(oklive)
Ro{x} o0{x} o{x} 60
Rint{x} monb inv{x} {R_INT}
Cint{x} inv{x} o{x} {C_INT}
Rg{x} o{x} e1{x} {R_GATE}
M1{x} vc e1{x} qa{x} qa{x} MP{x}
Vqa{x} qa{x} lx{x} 0
Vqb{x} qb{x} lx{x} 0
Rqb{x} qb{x} 0 1G"""
    f=(f"\nVsh shc 0 {pwl(short)}\nSsh lc lxb shc 0 SWSH" if short else "")+(f"\nVpt ptc 0 {pwl(shorted)}\nSpt vc lxa ptc 0 SWSH" if shorted else "")+(f"\nVgn gnc 0 {pwl(earth)}\nSgn lc 0 gnc 0 SWSH" if earth else "")
    op=f"Vop opc 0 {pwl(open_)}\nSop l0 l1 opc 0 SWSH" if open_ else "Rop l0 l1 1m"
    return f"""* v1.5 two-way linear gradient stage
Vb b0 0 {vbat}
Rb b0 b1 {r_bat}
Lb b1 b2 1u
Vplug plug 0 {pwl(bat)}
Splug b2 b3 plug 0 SWPLUG
Rarc b3 0 10Meg
Rf b3 b4 15m
Dq b4 v12 DQ
Rg1 v12 qg 470k
Rg2 qg 0 470k
Cg v12 qg 2n
Sq b4 v12 v12 qg SWQ
Cbulk v12 nb 470u
Rbulk nb 0 90m
Ccer v12 nc 14u
Rcer nc 0 4m
Rled v12 0 12k
Rjoin v12 vsw 1u
Vv5 v5 0 {pwl(v5)}
Ve e0 0 {pwl(e)}
Vd d0 0 {pwl(d or [(0,0)])}
Brst rst 0 V=V(e0)
Vw2 w2 0 {pwl(w2)}
Rw1 w2 set {R_W1}
Rw2 set 0 {R_W2}
Cset set 0 1n
Rg5a v5 g5 20k
Rg5b g5 0 10k
Cg5 g5 0 100p
Scom com 0 g5 0 SWN
Vlo lo 0 0.02
Bhi hi 0 V=max(0.05,V(v12)-0.1)
Blive oklive0 0 V=min(1,max(0,(V(v12)-3.5)/1))
Rlive oklive0 oklive 1k
Clive oklive 0 1n
{half("a")}
{half("b")}
Vcoil lxa l0 0
{op}
Llead l1 lc {l_lead}
Rlead lc lc2 {r_lead}
Rlp l1 lc 1k
Lcoil lc2 lxb {l_coil} Rser={r_coil}{f}
Rsense vsw vc {R_SENSE}
Gsa 0 m1 VALUE={{ 2e-6*tanh({2*np.pi*400e3*1e-12/2e-6}*({20*sense}*(V(vsw,vc)+{sos})-V(m1))) }}
Csa m1 0 1p
Bm mon0 0 V=if(V(v5)<2.7,0,min(max(V(m1),0.005),V(v5)-0.2))
Rm mon0 mon 5
Vac mon monb AC 1
.model MPa VDMOS(Rg=2 Vto={vth} Rd=15m Rs=8m Rb=10m Kp=30 mtriode=1 ksubthres=0.1 lambda=.01 Cgdmax=700p Cgdmin=60p Cgs=1.5n Cjo=600p Is=1p)
.model MPb VDMOS(Rg=2 Vto={vth_b or vth} Rd=15m Rs=8m Rb=10m Kp=30 mtriode=1 ksubthres=0.1 lambda=.01 Cgdmax=700p Cgdmin=60p Cgs=1.5n Cjo=600p Is=1p)
.model DFAST D(IS=5n N=1.7 RS=40m CJO=30p TT=30n)
.model DS D(Ron=5 Roff=10Meg Vfwd=0.3)
.model DI D(Ron=10 Roff=1G Vfwd=0)
.model DQ D(Ron=20m Roff=10Meg Vfwd=0.7)
.model SWPLUG SW(Ron=5m Roff=10Meg Vt=0.5 Vh=0)
.model SWSH SW(Ron=5m Roff=10Meg Vt=0.5 Vh=0)
.model SWQ SW(Ron=11m Roff=10Meg Vt=2.5 Vh=0.5)
.model SWN SW(Ron=3 Roff=100Meg Vt=1.4 Vh=-0.4)
.model SWCL SW(Ron=3 Roff=100Meg Vt=1.4 Vh=-0.4)
.temp {temp}
{f".nodeset V(lxa)={guess:.3g} V(oa)={guess + 2:.3g} V(e1a)={guess + 2:.3g}" if ac else ""}
.save {" ".join(SIGNALS + (["V(monb)"] if ac else []))}
.options plotwinsize=0 numdgt=6{" method=gear cshunt=1e-13" if gear else ""}
{".ac dec 60 1k 10meg" if ac else f".tran 0 {t_end:.6e} 0 0.2u"}
.end
"""

def simulate(tag, **kw):
    """One run; if LTspice's usual integration stalls, once more with its Gear method."""
    bridge.netlist, bridge.TIMEOUT = netlist, 25
    try:
        return bridge.simulate(tag, **kw)
    except subprocess.TimeoutExpired:
        print(f"  {tag}: stalled, run again with Gear integration", file=sys.stderr)
        return bridge.simulate(tag, gear=True, **kw)


ON = [(0, 0), (1e-4, 5)]
PLUG = [(0, 0), (1e-5, 0), (1.1e-5, 1)]
T1 = 5e-3


def quiet(level=0.0):
    return dict(v5=ON, bat=PLUG, w2=[(0, 0), (1e-3, 0), (1.01e-3, abs(level) / A_PER_V)], d=[(0, 0), (1e-3, 0), (1.001e-3, 3.3 if level < 0 else 0)])


def average(t, y):
    return float(np.trapezoid(y, t) / (t[-1] - t[0]))


def stress(d):
    """Watts in the hottest of the four pass transistors."""
    return np.max([(d["v(vc)"] - d[f"v(lx{x})"]) * np.maximum(np.abs(d[f"i(vqa{x})"]), np.abs(d[f"i(vqb{x})"])) for x in "ab"], axis=0)


# ---------------------------------------------------------------- the edges at each current
LEVELS = (0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 1.0, 2.0, 3.0, 4.2)


def step_case(level, tag="", width=1e-3, **kw):
    t2 = T1 + width
    t, d = simulate(f"step_{level:g}{tag}", e=ramp([(0, 0), (T1, 3.3), (t2, 0)], 5e-9), t_end=t2 + 0.5e-3, **quiet(level), **kw)
    x, i = ("b", -d["i(vcoil)"]) if level < 0 else ("a", d["i(vcoil)"])
    level = abs(level)
    flat, up, down, idle = (t > t2 - 0.2e-3) & (t < t2), (t >= T1) & (t < t2), t >= t2, (t > 3e-3) & (t < T1)
    mean = average(t[flat], i[flat])
    out = {"case": f"{level:g} A{tag}" if x == "a" else f"-{level:g} A{tag}", "asked_A": level, "mean_A": mean, "error_mA": 1e3 * (mean - level),
           "ripple_mA": float(np.ptp(i[flat])) * 1e3, "idle_uA": float(np.abs(i[idle]).max()) * 1e6,
           "after_uA": float(np.abs(i[t > t2 + 100e-6]).max()) * 1e6}
    if level:
        off = lambda e: float((t[np.nonzero(up & (np.abs(i - mean) > e * mean))[0][-1]] - T1) * 1e6)                 # noqa: E731
        out.update(half_us=float((t[up & (i > 0.5 * mean)][0] - T1) * 1e6), settled_2pct_us=off(0.02), settled_0p1pct_us=off(0.001),
                   overshoot_pct=float(100 * max(0.0, i[up].max() / mean - 1)),
                   fall_1pct_us=float((t[np.nonzero(down & (i > 0.01 * mean))[0][-1]] - t2) * 1e6),
                   kick_start_mA=float(1e3 * np.abs(i[(t >= T1) & (t < T1 + 2e-6)]).max()), undershoot_mA=float(-1e3 * min(0.0, i[down].min())), hotter_pass_W=float(stress(d)[flat].max()),
                   vce_V=float((d["v(vc)"] - d[f"v(e1{x})"])[flat].min()))
        grid = np.arange(T1 - 50e-6, t2 + 250e-6, 0.5e-6)
        out.update(_t_us=[round(float(v), 3) for v in (grid - T1) * 1e6], _i_A=[round(float(v), 6) for v in np.interp(grid, t, i)])
    return out


WEAK = dict(vbat=10.8, r_bat=0.2, r_coil=1.6, vth=2.0)


def steps():
    jobs = [lambda v=v: step_case(v) for v in LEVELS + tuple(-v for v in LEVELS)]
    jobs += [lambda v=v: step_case(v, " low battery, hot coil, highest threshold", **WEAK) for v in (0.1, 1.0, 4.2, -4.2)]
    jobs += [lambda v=v, n=n, k=k: step_case(v, n, **k) for v in (0.1, 4.2) for n, k in (
        (" long leads", dict(l_lead=3e-6, r_lead=0.4)), (" 0 C", dict(temp=0)), (" 85 C", dict(temp=85)))]
    return pool(jobs)


# ---------------------------------------------------------------- loop gain
def margin_case(level, tag="", **kw):
    """Loop gain with the stage held on: the source sits between the sense amplifier and the integrator's resistor."""
    text = netlist(e=[(0, 3.3), (1, 3.3)], t_end=1, ac=True, limit=False, v5=[(0, 5), (1, 5)], bat=[(0, 1), (1, 1)],
                   w2=[(0, level / A_PER_V), (1, level / A_PER_V)], **kw)
    cir = bridge.WORK / f"margin_{level:g}{tag}.cir"
    cir.write_text(text, encoding="ascii")
    raw = cir.with_suffix(".raw")
    raw.unlink(missing_ok=True)
    subprocess.run([str(LTSPICE_EXE), "-b", str(cir)], check=False, timeout=30)
    blob = raw.read_bytes()
    mark = "Binary:\n".encode("utf-16-le")
    head = blob[:blob.index(mark)].decode("utf-16-le")
    names = [x.split()[1].lower() for x in head.split("Variables:\n")[-1].splitlines() if x.strip()]
    a = np.frombuffer(blob[blob.index(mark) + len(mark):], dtype=complex).reshape(-1, len(names))
    f, gain = a[:, 0].real, -a[:, names.index("v(mon)")] / a[:, names.index("v(monb)")]
    phase = np.degrees(np.unwrap(np.angle(gain)))
    phase += 360 * round((-90 - phase[0]) / 360)
    x, g = np.nonzero(abs(gain) < 1)[0][0], np.nonzero(phase < -180)[0]
    return {"case": f"{level:g} A{tag}", "crossover_kHz": float(f[x] / 1e3), "phase_margin_deg": float(180 + phase[x]),
            "gain_margin_dB": float(-20 * np.log10(abs(gain[g[0]]))) if len(g) else 99.0}


def margins():
    jobs = [lambda v=v: margin_case(v) for v in (0.02, 0.1, 1.0, 4.2)]
    jobs += [lambda v=v, n=n, k=k: margin_case(v, n, **k) for v in (0.1, 4.2) for n, k in (
        (" low battery, hot coil, highest threshold", WEAK), (" long leads", dict(l_lead=3e-6, r_lead=0.4)),
        (" leads shorted at the coil", dict(l_coil=1e-9, r_coil=1e-3)))]
    return pool(jobs)


# ---------------------------------------------------------------- does zero in give zero out?
def zeros():
    cases = [("typical", {}), ("85 C", dict(temp=85)), ("85 C, transistors 120 C", dict(temp=120)), ("0 C", dict(temp=0)),
             ("offsets at their limits, up", dict(vos=-4e-6, sos=-25e-6)), ("offsets at their limits, down", dict(vos=4e-6, sos=25e-6))]
    jobs = [lambda n=n, k=k: dict(step_case(0.0, " zero, " + n, **k)) for n, k in cases]
    jobs += [lambda n=n, k=k: dict(step_case(1.0, " " + n, **k)) for n, k in cases[4:]]
    return pool(jobs)


# ---------------------------------------------------------------- the two pulses of a pair
def pair_case(level, tag="", gap=10e-3, w=2e-3, **kw):
    """A pulse one way, then the other way `gap` later, W2 constant throughout: by how much do their areas differ?"""
    t3 = T1 + w + gap
    t, d = simulate(f"pair_{level:g}_{gap * 1e6:.0f}us{tag}", e=ramp([(0, 0), (T1, 3.3), (T1 + w, 0), (t3, 3.3), (t3 + w, 0)], 5e-9), t_end=t3 + w + 0.5e-3,
                    **{**quiet(level), "d": ramp([(0, 0), (T1 + w + gap / 2, 3.3)], 5e-9)}, **kw)
    i = d["i(vcoil)"]
    cut_at = T1 + w + gap / 2
    q = [float(np.trapezoid(i[m], t[m])) for m in ((t >= T1) & (t < cut_at), t >= cut_at)]
    top = [average(t[m], i[m]) for m in ((t > a + w - 0.5e-3) & (t < a + w) for a in (T1, t3))]
    out = {"case": f"{level:g} A, {gap * 1e6:.0f} us apart{tag}", "area_mAms": q[0] * 1e6, "sum_ppm": 1e6 * (q[0] + q[1]) / q[0], "tops_differ_uA": 1e6 * (top[0] + top[1]),
           "i_peak_A": float(np.abs(i).max())}
    if gap <= 100e-6:
        grid = np.arange(T1 - 100e-6, t3 + w + 200e-6, 1e-6)
        out.update(_t_us=[round(float(v), 3) for v in (grid - T1) * 1e6], _i_A=[round(float(v), 6) for v in np.interp(grid, t, i)])
    return out


def pairs():
    jobs = [lambda v=v, n=n, k=k: pair_case(v, n, **k) for n, k in (("", {}), (" low battery, hot coil, highest threshold", WEAK))
            for v in (0.1, 0.35, 1.0, 4.2)]
    jobs += [lambda v=v, g=g: pair_case(v, gap=g, w=0.5e-3) for v in (0.1, 1.0, 4.2) for g in (20e-6, 50e-6, 100e-6)]
    jobs += [lambda v=v: pair_case(v, " offsets at their limits", vos=4e-6, sos=25e-6) for v in (0.1, 1.0)]
    jobs += [lambda v=v: pair_case(v, " the two thresholds at opposite limits", vth=1.0, vth_b=2.0) for v in (0.1, 1.0, 4.2)]
    return pool(jobs)


# ---------------------------------------------------------------- limits in every fault and order
def limits(t, d):
    i = d["i(vcoil)"]
    ready = d["v(v5)"] > 2.9
    pw = stress(d)
    return {"i_peak_A": float(np.abs(i).max()), "i_with_5V_low_A": float(np.abs(i[~ready]).max()) if (~ready).any() else 0.0,
            "over_5A_us": float(np.sum(np.diff(t, append=t[-1])[np.abs(i) > 5]) * 1e6), "hotter_pass_peak_W": float(pw.max()), "hotter_pass_J": float(np.trapezoid(pw, t)),
            "coil_J": float(np.trapezoid(i ** 2, t) * R_COIL), "v12_max_V": float(d["v(v12)"].max()),
            "reverse_be_V": float(max((d[f"v(lx{x})"] - d[f"v(e1{x})"]).max() for x in "ab")),
            "shunt_peak_A": float(np.abs(d["i(rsense)"]).max()),
            "shunt_over_20A_us": float(np.sum(np.diff(t, append=t[-1])[np.abs(d["i(rsense)"]) > 20]) * 1e6),
            "shunt_A2s": float(np.trapezoid(d["i(rsense)"] ** 2 * (np.abs(d["i(rsense)"]) > 20), t)),
            "through_J": float(np.trapezoid(np.maximum(0, d["i(rsense)"] - np.abs(i)) * d["v(vc)"], t))}


def fault_case(tag, **kw):
    t2, tf = T1 + 4e-3, T1 + 1e-3
    base = dict(quiet(4.2), e=ramp([(0, 0), (T1, 3.3), (t2, 0)], 5e-9), t_end=t2 + 2e-3)
    base.update(kw)
    t, d = simulate("fault_" + tag, **base)
    i = d["i(vcoil)"]
    return {"case": tag, "i_after_A": float(np.abs(i[t > t2 + 0.5e-3]).max()),
            "i_at_fault_plus_0ms5_A": float(np.abs(i[(t > tf + 0.5e-3) & (t < tf + 0.7e-3)]).max()), **limits(t, d)}


def faults():
    tf = T1 + 1e-3
    stuck = dict(e=ramp([(0, 0), (T1, 3.3)], 5e-9), t_end=T1 + 18e-3)
    hit = [(0, 0), (tf, 0), (tf + 1e-7, 1)]
    cases = [
        ("coil_short", dict(short=hit)), ("coil_short_before", dict(short=[(0, 1)])),
        ("coil_short_and_enable_stuck", dict(short=[(0, 1)], **stuck)),
        ("coil_opens", dict(open_=[(0, 1), (tf, 1), (tf + 1e-7, 0)])),
        ("coil_opens_and_returns", dict(open_=[(0, 1), (tf, 1), (tf + 1e-7, 0), (tf + 1e-3, 0), (tf + 1.0001e-3, 1)])),
        ("sense_dead", dict(sense=0.0)), ("sense_dead_and_enable_stuck", dict(sense=0.0, **stuck)), ("enable_stuck", stuck),
        ("pass_transistor_shorted", dict(shorted=hit)),
        ("battery_pulled", dict(bat=PLUG + [(tf, 1), (tf + 1e-6, 0)])),
        ("ad3_supply_lost", dict(v5=ON + [(tf, 5), (tf + 1e-4, 0)])),
        ("ad3_supply_dips_to_4V", dict(v5=ON + [(tf, 5), (tf + 5e-5, 4), (tf + 2e-4, 4), (tf + 2.5e-4, 5)])),
        ("ad3_supply_dips_to_2V", dict(v5=ON + [(tf, 5), (tf + 5e-5, 2), (tf + 2e-4, 2), (tf + 2.5e-4, 5)])),
        ("ad3_supply_at_4V65", dict(v5=ON + [(tf, 5), (tf + 5e-5, 4.65)])),
        ("ad3_supply_at_4V5", dict(v5=ON + [(tf, 5), (tf + 5e-5, 4.51)])),
        ("setpoint_negative_backwards", dict(w2=[(0, 0), (1e-3, 0), (1.01e-3, -5)], d=[(0, 3.3)])),
        ("sense_dead_backwards", dict(sense=0.0, d=[(0, 3.3)])),
        ("direction_flips_in_the_pulse", dict(d=ramp([(0, 0), (tf, 3.3)], 5e-9))),
        ("direction_chatters", dict(d=ramp([(0, 0)] + [(tf + n * 5e-6, 3.3 * (1 - n % 2)) for n in range(40)], 5e-9))),
        ("near_lead_to_ground", dict(earth=hit)), ("near_lead_to_ground_backwards", dict(earth=hit, d=[(0, 3.3)])),
        ("low_side_fet_open", dict(low_open=True)), ("low_side_fet_open_backwards", dict(low_open=True, d=[(0, 3.3)])),
        ("pass_transistor_shorted_then_backwards", dict(shorted=[(0, 1)], d=[(0, 3.3)])),
        ("setpoint_negative", dict(w2=[(0, 0), (1e-3, 0), (1.01e-3, -5)])),
        ("battery_9V", dict(vbat=9.0, r_bat=0.3)), ("battery_6V", dict(vbat=6.0, r_bat=0.3)),
        ("ad3_unplugged", dict(e=[(0, 0)], w2=[(0, 0)], v5=[(0, 0)])),
    ]
    return pool([lambda c=c: fault_case(c[0], **c[1]) for c in cases])


def order_case(up, down, slow, limit=True, flip=0):
    """Battery, 5 V, enable and set-point switched on in the order `up` and off in the order `down`, 3 ms apart, W2 at
    full scale and GRAD_EN never waiting for anything.  The direction line goes high after `flip` of the four are on (4: never).  slow: the 5 V takes 2.5 ms and the battery plug bounces."""
    gap = 3e-3
    on = {k: 1e-3 + gap * n for n, k in enumerate(up)}
    mid = 1e-3 + 4 * gap + (12e-3 if limit else 3e-3)
    down0 = mid + 4e-3
    off = {k: down0 + 0.5e-3 + gap / 2 * n for n, k in enumerate(down)}
    e5 = 2.5e-3 if slow else 20e-6
    b = [(0, 0)]
    for t0, a, z in ((on["B"], 0, 1), (off["B"], 1, 0)):
        if slow:
            for n in range(3):
                b += [(t0 + n * 2e-4, a), (t0 + n * 2e-4 + 1e-6, z), (t0 + n * 2e-4 + 1e-4, z), (t0 + n * 2e-4 + 1.01e-4, a)]
            t0 += 6e-4
        b += [(t0, a), (t0 + 1e-6, z)]
    tag = f"order_{''.join(up)}_{''.join(down)}_{'slow' if slow else 'fast'}{'' if limit else '_nolimit'}"
    t, d = simulate(tag, bat=b, limit=limit, t_end=down0 + 0.5e-3 + 2 * gap + 2e-3,
                    e=ramp([(0, 0), (on["E"], 3.3), (mid - 1e-3, 0), (mid, 3.3), (mid + 1e-3, 0), (down0, 3.3), (off["E"], 0)], 5e-9),
                    d=ramp([(0, 0), (1.5e-3 + gap * flip, 3.3)], 5e-9) if flip < 4 else None,
                    w2=ramp([(0, 0), (on["W"], 5), (off["W"], 0)], 1e-6),
                    v5=[(0, 0), (on["V"], 0), (on["V"] + e5, 5), (off["V"], 5), (off["V"] + e5 / 2, 0)])
    i = d["i(vcoil)"]
    before = t < max(on["B"], on["V"], on["E"], on["W"])
    return {"case": tag, "up": "".join(up), "down": "".join(down), "slow": slow,
            "pulse_A": float(abs(i[(t > mid + 0.5e-3) & (t < mid + 1e-3)].mean())), "backwards": bool(i[(t > mid + 0.5e-3) & (t < mid + 1e-3)].mean() < 0),
            "i_before_all_four_A": float(np.abs(i[before]).max()), "i_end_A": float(np.abs(i[t > t[-1] - 0.2e-3]).max()), **limits(t, d)}


def orders():
    perms = list(itertools.permutations("BVEW"))
    jobs = []
    for n, up in enumerate(perms):
        jobs.append(lambda n=n, u=up, q=perms[(n * 7 + 5) % 24]: order_case(u, q, False, flip=n % 5))
        jobs.append(lambda n=n, u=up, q=perms[(n * 11 + 3) % 24]: order_case(u, q, True, flip=(n + 2) % 5))
        jobs.append(lambda n=n, u=up: order_case(u, tuple(reversed(u)), False, limit=False, flip=(n + 4) % 5))
    return pool(jobs)


def plot_two_way():
    """Pulses of both signs back to back, and the start of a pulse at each current."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pair = {r["case"]: r for r in json.loads((OUT / "v15_linear_pair.json").read_text())}
    step = {r["case"]: r for r in json.loads((OUT / "v15_linear_step.json").read_text())}
    ink, grid = "#1f2937", "#e5e7eb"
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8), dpi=130)
    for level, c in ((4.2, "#2a78d6"), (1.0, "#eb6834"), (0.1, "#1baf7a")):
        p, q = pair[f"{level:g} A, 50 us apart"], step[f"{level:g} A"]
        ax[0].plot(p["_t_us"], np.array(p["_i_A"]) / level, color=c, lw=2, label=f"{level:g} A")
        ax[1].plot(q["_t_us"], np.array(q["_i_A"]) / level, color=c, lw=2, label=f"{level:g} A")
    ax[0].set_title("Plus, then minus 50 us later", fontsize=11, color=ink)
    ax[1].set_title("Start of a pulse", fontsize=11, color=ink)
    ax[1].set_xlim(-10, 120)
    ax[1].set_ylim(-0.1, 1.1)
    for a in ax:
        a.set_xlabel("time (us)")
        a.set_ylabel("coil current / set current")
        a.legend(fontsize=9, frameon=False, loc="lower left" if a is ax[0] else "lower right")
        a.grid(color=grid, lw=0.8)
        a.spines[["top", "right"]].set_visible(False)
        a.tick_params(colors=ink)
    fig.suptitle("v1.5 gradient driver, two-way linear loop, simulated", fontsize=12, color=ink)
    fig.tight_layout()
    fig.savefig(OUT / "v15_linear_two_way.png")


GROUPS = {"step": steps, "margin": margins, "zero": zeros, "pair": pairs, "fault": faults, "order": orders}


def main(which):
    bridge.WORK.mkdir(parents=True, exist_ok=True)
    for name in which or GROUPS:
        rows = GROUPS[name]()
        (OUT / f"v15_linear_{name}.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="ascii")
        print(f"== {name}: {len(rows)} runs")
        if name == "order":
            print(f"  test pulse {min(r['pulse_A'] for r in rows):.4f} to {max(r['pulse_A'] for r in rows):.4f} A")
            for k in rows[0]:
                if isinstance(rows[0][k], float) and k != "pulse_A":
                    w = max(rows, key=lambda r: r[k])
                    print(f"    worst {k:<24}{w[k]:10.5f}   {w['case']}")
            continue
        for r in rows:
            print(f"  {r['case']:<44}" + "  ".join(f"{k} {v:.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in r.items()
                                                  if k not in ("case", "asked_A") and k[0] != "_"))
    plot_two_way()


if __name__ == "__main__":
    main(sys.argv[1:])
