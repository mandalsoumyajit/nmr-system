"""The two-way gradient loop for v1.5: two 12 V batteries, one op-amp, one current-sense amplifier, one switch, two MOSFETs.

    py -3 simulate_v15_two_battery_loop.py          # about a minute

W2 is a scaled replica of the current: it sets when, which way and how much.  The 50 mohm shunt sits on the driven side of the
coil, so it also sees a lead shorted to ground.  Between pulses DIO8 is low and the switch shorts the loop's capacitor.  The
op-amp then holds both gates at 0 V whatever the sense amplifier says, and every pulse starts from the same place.

The op-amp, sense amplifier and switch follow their data sheets (OPA182, INA241A1, TMUX7219); the MOSFETs are approximate.
Nothing here has been built.
"""
import itertools
import numpy as np
import simulate_v15_gradient_stage as b
from simulate_v15_gradient_stage import pwl, ramp

b.WORK = b.HERE / "ltspice_sim" / "v15_linear_stage"
b.TIMEOUT = 40
A_PER_V = 0.8357                        # amps per volt of W2: (909 / 10909) / V_PER_A
V_PER_A = 0.09971                       # at the op-amp: 50 mohm x 10, times 2.74k / 13.74k
T, W, GAP = 1e-3, 1e-3, 4e-4            # first pulse, pulse length, time between pulses (s)
KICK = (1.4e-6, 1.7e-6)                 # plus, minus: W2 at full scale this long at each start brings the gate close to turning on


def netlist(*, w2, dio, t_end, plus=((0, 5),), minus=((0, 5),), v5=((0, 5),), vbat=12.6, c=220e-12, r_coil=1.21, l_lead=0.5e-6,
            short=None, sense="1", offset=0.0, vtn=1.6, vtp=1.9):
    """plus, minus: battery connected (5) or not (0); sense: "1" works, "0" reads nothing, "hi" or "lo" is stuck at a rail."""
    sensed = {"1": "10*V(x,sh)", "0": "0", "hi": "20", "lo": "-20"}[sense]
    k = V_PER_A * A_PER_V
    return f"""* v1.5 gradient loop on two batteries
Vbp bp 0 {vbat}
Vcp cp 0 {pwl(plus)}
Sbp bp p cp 0 BAT
Cp p 0 470u
Vbn 0 bn {vbat}
Vcn cn 0 {pwl(minus)}
Sbn bn n cn 0 BAT
Cn n 0 470u
V5 v5 0 {pwl(v5)}
Bload p n I=10m*tanh(max(V(p,n),0))
Vw2 w2 0 {pwl(w2)}
Rw1 w2 sp0 10k
Rw2 sp0 0 {10e3 * k / (1 - k):.1f}
Vos sp0 sp {offset}
Vdio dio 0 {pwl(dio)}
Ct dio en 1u
Rt en 0 10k
Dt 0 en DS
Bsw sw 0 V=if(V(p,n)>4.5 & V(en)<1.4, 5, 0)
Rsw sw sw1 100
Csw sw1 0 1n
Srst inv o sw1 0 SRST
Gea 0 g1 VALUE={{1e-4*tanh({2 * np.pi * 5e6 * 1e-11 / 1e-4}*(V(sp)-V(inv)))}}
Cea g1 0 10p
Rog g1 0 1G
Dh g1 hi DI
Dl lo g1 DI
Bhi hi 0 V=max(V(p)-0.1, V(n)+0.2)
Blo lo 0 V=V(n)+0.1
Eo o0 0 g1 0 1
Ro o0 o 60
Bsen s1 0 V=if(V(v5,n)>2.7, max(min({sensed}, V(v5)-0.2), V(n)+0.05), 0)
Rsen s1 mon 159
Csen mon 0 1n
Rd1 mon inv 11k
Rd2 inv 0 2.74k
Cint inv o {c}
Rg o g 499
Mn p g x x NF
Mp n g x x PF
Rsh x sh 0.05
Vcoil sh l0 0
L1 l0 0 {2.1e-6 + l_lead} Rser={r_coil + 0.1}
Rlp l0 0 1k
{f"Ssh sh 0 sc 0 SHORT" if short else ""}
{f"Vsc sc 0 PWL(0 0 {short} 0 {short + 1e-6} 5)" if short else "Vsc sc 0 0"}
.model BAT SW(Ron=0.1 Roff=100Meg Vt=2.5 Vh=0)
.model SHORT SW(Ron=20m Roff=1Meg Vt=2.5 Vh=0)
.model SRST SW(Ron=5 Roff=1G Vt=2.5 Vh=-1)
.model NF VDMOS(Rg=2 Vto={vtn} Rd=15m Rs=8m Rb=10m Kp=30 mtriode=1 ksubthres=0.1 lambda=.01 Cgdmax=700p Cgdmin=60p Cgs=1.5n Cjo=600p Is=1p)
.model PF VDMOS(pchan Rg=2 Vto=-{vtp} Rd=30m Rs=15m Rb=10m Kp=15 mtriode=1 ksubthres=0.1 lambda=.01 Cgdmax=700p Cgdmin=60p Cgs=3.0n Cjo=600p Is=1p)
.model DI D(Ron=10 Roff=1G Vfwd=0)
.model DS D(Ron=5 Roff=10Meg Vfwd=0.3)
.save V(o) V(x) V(p) V(n) V(mon) V(en) I(Vcoil) I(Rsh)
.options plotwinsize=0 numdgt=6
.tran 0 {t_end:.6e} 0 0.2u
.end
"""


b.netlist = netlist


def pulses(tag, amps, signs=(1, -1, 1), width=W, kick=KICK, w2_off=0.0, tail=3e-4, **k):
    """The current for a train of pulses: time, coil current, start times.  DIO8 goes high 1 us before W2."""
    starts = [T + n * (width + GAP) for n in range(len(signs))]
    w2, dio = [(0, w2_off)], [(0, 0)]
    for a, s in zip(starts, signs):
        level = s * amps / A_PER_V
        first = kick[0 if s > 0 else 1] if kick else 0
        w2 += [(a, s * 5 if kick else level)] + ([(a + first, level)] if kick else []) + [(a + width, w2_off)]
        dio += [(a - 1e-6, 3.3), (a + width, 0)]
    t, d = b.simulate("two_" + tag, w2=ramp(w2, 1e-7), dio=ramp(dio, 1e-7), t_end=starts[-1] + width + tail, **k)
    return t, d, starts


def train(tag, amps, **k):
    t, d, starts = pulses(tag, amps, **k)
    i, area, half, off, over = d["i(vcoil)"], [], [], [], []
    for a in starts:
        m = (t >= a - 5e-6) & (t < a + W + 2.9e-4)
        top = i[(t > a + W - 1e-4) & (t < a + W - 1e-6)].mean()
        area.append(np.trapezoid(i[m], t[m]) * 1e6)
        half.append((t[m][np.nonzero(abs(i[m]) > abs(top) / 2)[0][0]] - a) * 1e6)
        late = m & (t > a + W) & (abs(i) > 0.01 * abs(top))
        off.append((t[late][-1] - a - W) * 1e6 if late.any() else 0)
        over.append(100 * (np.max(i[m] * np.sign(top)) / abs(top) - 1))
    return (f"{amps} A {tag:12s} top {top:+.4f} A, half way after {half[0]:.1f}/{half[1]:.1f}/{half[2]:.1f} us, off to 1 % in {max(off):.0f} us, "
            f"overshoot {max(over):.1f} %, areas {area[0]:.2f} {area[1]:.2f} {area[2]:.2f} A.us: "
            f"first pair {100 * (area[0] + area[1]) / area[0]:+.3f} %, next pair {100 * (area[1] + area[2]) / area[2]:+.3f} %")


def held(tag, amps, signs, **k):
    """W2 only holds the level: it is there from the start and changes in the middle of the gaps; DIO8 alone makes the pulses."""
    starts = [T + n * (W + GAP) for n in range(len(signs))]
    level = amps / A_PER_V
    w2, dio = [(0, signs[0] * level)], [(0, 0)]
    for n, a in enumerate(starts):
        if n and signs[n] != signs[n - 1]:
            w2.append((a - GAP / 2, signs[n] * level))
        dio += [(a, 3.3), (a + W, 0)]
    t, d = b.simulate("two_held_" + tag, w2=ramp(w2, 1e-7), dio=ramp(dio, 1e-7), t_end=starts[-1] + W + 3e-4, **k)
    i, area, between = d["i(vcoil)"], [], t < starts[0] - 1e-6
    for a in starts:
        m = (t >= a - 5e-6) & (t < a + W + 2.9e-4)
        area.append(np.trapezoid(i[m], t[m]) * 1e6)
        between |= (t > a + W + 2e-5) & (t < a + W + GAP - 1e-6)
    return (f"W2 held, DIO8 gates, {amps} A {tag}: areas {' '.join(f'{x:.2f}' for x in area)} A.us, "
            f"between the pulses at most {1e6 * abs(i[between]).max():.1f} uA")


def fault(tag, amps, **k):
    t, d, starts = pulses(tag, amps, signs=(1,), tail=2e-3, **k)
    i = d["i(rsh)"]
    on = t[abs(i) > 0.05]
    return f"{tag:12s} {amps} A: peak {abs(i).max():.2f} A, current lasts {(on[-1] - starts[0]) * 1e3 if len(on) else 0:.2f} ms, 2 ms later {1e3 * abs(i[-1]):.3f} mA"


def order(up, down):
    """Connect the batteries and the AD3 1 ms apart in one order, pulse, then take them away in another."""
    on = {x: 1e-3 * (n + 1) for n, x in enumerate(up)}
    off = {x: 7e-3 + 1e-3 * n for n, x in enumerate(down)}
    p, n, v = (ramp([(0, 0), (on[x], 5), (off[x], 0)], 1e-5) for x in "PNA")
    a = 5e-3
    w2 = ramp([(0, 0), (on["A"], 0.01), (a, 1 / A_PER_V), (a + W, 0.01), (off["A"], 0)], 1e-7)
    dio = ramp([(0, 0), (a - 1e-6, 3.3), (a + W, 0)], 1e-7)
    t, d = b.simulate(f"two_order_{up}_{down}", w2=w2, dio=dio, plus=p, minus=n, v5=v, t_end=1.1e-2)
    i = abs(d["i(vcoil)"])
    pulse = (t > a - 1e-6) & (t < a + W + 1e-4)
    return i[~pulse].max(), i[pulse].max()


def lost(side, amps=4.2):
    """One battery comes off in the middle of a pulse of its own sign."""
    gone = ramp([(0, 5), (T + W / 2, 0)], 1e-6)
    t, d, _ = pulses(f"lost_{side}", amps, signs=(1 if side == "plus" else -1,), **{side: gone})
    i = abs(d["i(vcoil)"])
    return f"{side} battery lost in a {amps} A pulse: peak {i.max():.2f} A, after the pulse {1e3 * i[t > T + W + 1e-4].max():.3f} mA"


def orders():
    names = ["".join(x) for x in itertools.permutations("PNA")]
    found = b.pool([lambda u=u, d=d: order(u, d) for u in names for d in names])
    return f"{len(found)} orders of two batteries and the AD3: outside the pulse at most {1e3 * max(x[0] for x in found):.3f} mA, " \
           f"in the 1 A pulse {min(x[1] for x in found):.3f} to {max(x[1] for x in found):.3f} A"


def plot():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), dpi=130)
    for amps, colour in ((4.2, "#2a78d6"), (1.0, "#eb6834"), (0.1, "#1baf7a")):
        t, d, starts = pulses(f"plot{amps}".replace(".", "p"), amps)
        for ax, scale in zip(axes, (1e3, 1e6)):
            ax.plot((t - starts[0]) * scale, d["i(vcoil)"] / amps, color=colour, lw=2, label=f"{amps:g} A")
    axes[0].set(title="Plus, minus, plus", xlabel="time (ms)", ylabel="coil current / set current", xlim=(-0.2, 4.2))
    axes[1].set(title="Start of the first pulse", xlabel="time (us)", xlim=(-5, 80))
    for ax in axes:
        ax.grid(color="#e4e4e0")
        ax.spines[["top", "right"]].set_visible(False)
    axes[1].legend(frameon=False, loc="lower right")
    fig.suptitle("v1.5 gradient loop on two batteries, simulated")
    fig.tight_layout()
    fig.savefig(b.HERE / "results" / "v15_two_battery_loop.png")


def attempt(f):
    try:
        return f()
    except (RuntimeError, IndexError) as e:
        return f"NO RESULT: {str(e)[:110]}"


def main():
    far = dict(vtn=1.0, vtp=2.4)
    jobs = [lambda a=a, k=k, n=n: train(f"{n}{a}".replace(".", "p"), a, kick=k) for n, k in (("plain", None), ("kick", KICK)) for a in (0.1, 0.35, 1.0, 4.2)]
    jobs += [lambda a=a: train(f"far{a}".replace(".", "p"), a, kick=None, **far) for a in (0.1, 1.0)]
    jobs += [lambda a=a: train(f"farkick{a}".replace(".", "p"), a, kick=(0.9e-6, 2.5e-6), **far) for a in (0.1, 1.0)]
    jobs += [lambda: train("longleads", 4.2, l_lead=3e-6), lambda: train("lowbatt", 4.2, vbat=10.8, r_coil=1.6),
             lambda: train("w2off", 0.1, w2_off=0.01), lambda: train("shorted", 1.0, r_coil=0.0, l_lead=0.0)]
    jobs += [lambda a=a, g=g, n=n, k=k: held(f"{n}{a}".replace(".", "p"), a, g, **k)
             for n, g, k in (("same", (1, 1, 1), {}), ("alternate", (1, -1, 1), {}), ("lowvt", (1, -1, 1), dict(vtn=0.7, vtp=0.9)))
             for a in (0.1, 1.0, 4.2)]
    jobs += [lambda s=s, a=a: fault(f"sense_{s}{a}".replace(".", "p"), a, sense=s) for s in ("0", "hi", "lo") for a in (1.0,)]
    jobs += [lambda: fault("stuck_on", 4.2, width=30e-3), lambda: fault("lead_earth", 4.2, short=T + W / 2),
             lambda: lost("plus"), lambda: lost("minus")]
    for line in b.pool([lambda f=f: attempt(f) for f in jobs]):
        print(line)
    print(attempt(orders))
    plot()


if __name__ == "__main__":
    main()
