"""A2 for the rev-3 AFE: the receiver's extra band-pass and gain for band-pass sampling at
8.33 MS/s (Software scope F4, option A2; docs/Low_IF_Translator_Scope.md section 10).

The idealised A2 of simulate_bandpass_sampling.py (two extra 3 MHz 2-pole sections and +8 dB) cut
the folding penalty at 8.33 MS/s from ~4 dB to ~0.4 dB.  This sizes a real one.  The full
receiver (50-ohm source, GALI-74+, the band-pass, the two MFB stages, C_RX_T2, the PWB1040L into
the AD3's 400 ohm || 33 pF, with the board's 10 nF couplings) runs in LTspice with the AD8045
vendor model, and each design is scored by the quantity that matters: the folding penalty at
fs = 125/N at the low, nominal and high end of the magnet tolerance, with

* the receiver's noise at the AD3 from an LTspice .noise run of the same chain (not a scaled copy
  of the as-built one), so every stage's own noise and shaping are in it;
* the AD3's measured 788.2 uV rms floor over its Nyquist band, which the extra gain buries.

Two ways were compared (the optimiser runs are not part of this script; their results are the
constants below):

* **chosen**: a two-resonator LC band-pass between the LNA and stage 1 (Coilcraft 1515SQ-47N
  air-core inductors resonating with ~1.5 nF straight into ~50 ohm, top-C coupled), with the
  two built MFB stages re-valued for +4.5 dB each (C 43 -> 33 pF, R3 620 -> 1.00 k).  L and C
  set the band, so it does not move with the op-amp;
* two more AD8045 MFB stages: as good on paper, but only by designing each stage for ~26.6 MHz
  and letting the AD8045's phase lag pull it down to f0 (R2 = 13.6 ohm), so the band would move
  with the op-amp's unit-to-unit bandwidth.

The CH1 interface is modelled three ways: the lumped 400 ohm || 33 pF of every earlier receiver
model; the coax as built until 2026-10-20, a lossless 50-ohm line open into the AD3's 1 Mohm ||
24 pF (its length moves the gain by ~1 dB); and the matched line driver that replaced it
(RF doc section 12.7 item 12), which makes the response independent of the cable.

The Monte Carlo varies L +-2 %, C +-2 % and R +-1 % on the board as built (matched, 0.5 m); the
inductor's Q at 18 MHz is not in its datasheet (230 at 400 MHz), so Q = 50 and 200 bracket the
nominal 100.

    python simulate_rx_a2.py [n_monte_carlo]       (default 40; ~6 s per run)
"""

from __future__ import annotations

import json
import pathlib

import numpy as np

import simulate_bandpass_retune as rx
from simulate_gali74_ltc6269_ltspice import AD8045_SUB, build_gali74_subckt, run_ltspice_batch

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE / "ltspice_sim" / "rx_a2"
FS_ADC = 125e6
P_ADC = (788.2e-6) ** 2
B = 0.5e6
F0S = {"low": rx.F0_BAND[0], "nominal": rx.F0_REV3, "high": rx.F0_BAND[1]}
BUILT = (56, 240, 43, 620)            # R1, R2, C (pF), R3 of the two built stages
NS = (15, 16, 19, 22, 25)


def stage(tag: str, inp: str, out: str, r1, r2, c, r3) -> str:
    return f"""R1_{tag} {inp} mid_{tag} {r1}
R2_{tag} mid_{tag} vref {r2}
C1_{tag} mid_{tag} inn_{tag} {c}p
C2_{tag} {out} mid_{tag} {c}p
R3_{tag} {out} inn_{tag} {r3}
XU_{tag} vref inn_{tag} vrx 0 {out} fb_{tag} AD8045
"""


def lc_filter(lc: dict | None) -> tuple[str, str]:
    """Two shunt L-C resonators, top-C coupled, between the GALI-74+'s coupling capacitor and stage 1,
    with a DC block after it (stage 1's input sits at the 5 V mid-rail through R1 and R2)."""
    if not lc:
        return "", "bp_in"
    w0 = 2 * np.pi * rx.F0_REV3
    rs = w0 * lc["L_nH"] * 1e-9 / lc["Qu"]
    return (f"""L_F1 bp_in 0 {lc['L_nH']}n Rser={rs:.4f}
C_F1 bp_in 0 {lc['C1_pF']}p
C_F12 bp_in lc_out {lc['Cc_pF']}p
L_F2 lc_out 0 {lc['L_nH']}n Rser={rs:.4f}
C_F2 lc_out 0 {lc['C2_pF']}p
C_F_DC lc_out bp_s1 10n
""", "bp_s1")


C_PER_M, VF = 95e-12, 0.695       # RG-316 (the usual SMA-BNC jumper): 50 ohm, ~95 pF/m, 0.695 c
AD3_IN = (1e6, 24e-12)              # AD3 scope input, 1 Mohm || 24 pF (Analog Discovery 3 datasheet)


def output_net(node: str, cable_m: float | None, matched: bool = False) -> str:
    """T_RX_ISO's secondary to the AD3.  None: the lumped 400 ohm || 33 pF every earlier receiver
    model used.  Otherwise R_CH1_TERM (402 ohm) at the transformer, then cable_m of 50-ohm coax,
    lossless, open into the AD3's 1 Mohm || 24 pF at the far end, where the samples are taken.

    ``matched``: the CH1 line driver of RF doc section 12.7 item 12 between them.  An AD8045 on
    +5V_AD3 (mid-rail biased, AC-coupled in and out), gain 2 (499 / 499 to an AC ground), behind a
    49.9 ohm back-termination, into the cable and a 50 ohm feed-through at the AD3, so the AD3 sees
    the secondary's voltage whatever the cable's length."""
    if matched:
        td = (cable_m or 0.0) / (VF * 299792458.0)
        line = (f"T_CBL cbl_in 0 ad3_in 0 Z0=50 Td={td * 1e9:.4f}n\n" if td > 0 else "R_CBL0 cbl_in ad3_in 1m\n")
        return (f"R_TERM {node} 0 402\nV5 v5 0 5\nR_V1 v5 vref5 10k\nR_V2 vref5 0 10k\nC_V5 vref5 0 100n\n"
                f"C_CHD_IN {node} chd_inp 10n\nR_CHD_B chd_inp vref5 10k\n"
                f"XU_D chd_inp chd_inn v5 0 chd_out fb_d AD8045\n"
                f"R_CHD_F chd_out chd_inn 499\nR_CHD_G chd_inn chd_g 499\nC_CHD_G chd_g 0 10n\n"
                f"C_CHD_OUT chd_out chd_oac 10n\nR_BT chd_oac cbl_in 49.9\n{line}"
                f"R_FT ad3_in 0 50\nR_AD3 ad3_in 0 {AD3_IN[0]:g}\nC_AD3 ad3_in 0 {AD3_IN[1] * 1e12:g}p\n")
    if cable_m is None:
        return f"R_AD3 {node} 0 400\nC_AD3 {node} 0 33p\n"
    if cable_m <= 0:
        return f"R_TERM {node} 0 402\nR_AD3 {node} 0 {AD3_IN[0]:g}\nC_AD3 {node} 0 {AD3_IN[1] * 1e12:g}p\n"
    td = cable_m / (VF * 299792458.0)
    return (f"R_TERM {node} 0 402\nT_CBL {node} 0 ad3_in 0 Z0=50 Td={td * 1e9:.4f}n\n"
            f"R_AD3 ad3_in 0 {AD3_IN[0]:g}\nC_AD3 ad3_in 0 {AD3_IN[1] * 1e12:g}p\n")


def out_node(cable_m: float | None, matched: bool) -> str:
    return "ad3_in" if matched or cable_m else "rx_adc"


def netlist(extra: list[tuple], analysis: str, lc: dict | None = None, built: tuple = BUILT,
            cable_m: float | None = None, matched: bool = False) -> str:
    lc_text, s1 = lc_filter(lc)
    stages = lc_text + stage("A", s1, "out_a", *built) + stage("B", "out_a", "out_b", *built)
    prev = "out_b"
    for i, p in enumerate(extra):
        tag = "CDEFG"[i]
        nxt = f"out_{tag.lower()}"
        stages += stage(tag, prev, nxt, *p)
        prev = nxt
    return f"""* receiver with {len(extra)} extra MFB stages
.temp 20
.lib "{AD8045_SUB}"
{build_gali74_subckt()}
VRX vrx 0 {rx.VRX}
VSRC src 0 AC 1
RSRC src lna_in 50
C_BLK_IN lna_in gali_in 10n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vrx bias_node 66.5
C_BYP_GALI bias_node 0 100n
R_DIV1 vrx vref 10k
R_DIV2 vref 0 10k
C_VREF vref 0 100n
C_CP_GALI gali_out bp_in 10n
{stages}C_T2 {prev} t2_pri 470p
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
{output_net("rx_adc", cable_m, matched)}{analysis.replace("rx_adc", out_node(cable_m, matched))}
.end
"""


def run(tag: str, extra: list[tuple], lc: dict | None = None, built: tuple = BUILT,
        cable_m: float | None = None, matched: bool = False) -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    out = out_node(cable_m, matched)
    f, d = run_ltspice_batch(WORK / f"{tag}_ac.cir", netlist(extra, ".ac dec 200 100k 100Meg", lc, built, cable_m, matched))
    h2 = np.abs(d[f"v({out})"]) ** 2
    fn, dn = run_ltspice_batch(WORK / f"{tag}_noise.cir",
                               netlist(extra, ".noise V(rx_adc) VSRC dec 200 100k 100Meg", lc, built, cable_m, matched))
    s_out = np.abs(dn["v(onoise)"]) ** 2
    return {"f": f, "h2": h2, "fn": fn, "s_out": s_out}


def aliases(x: float, fs: float) -> np.ndarray:
    fb = x % fs
    fb = min(fb, fs - fb)
    ks = np.arange(0, int(FS_ADC / 2 / fs) + 2)
    c = np.concatenate([ks * fs + fb, ks * fs - fb])
    return c[(c > 0) & (c <= FS_ADC / 2)]


def penalty(sim: dict, f0: float, n: int) -> float:
    fs = FS_ADC / n
    s = lambda x: np.interp(x, sim["fn"], sim["s_out"], left=0.0, right=0.0)
    band = np.linspace(f0 - B, f0 + B, 21)
    own = np.array([s(x) for x in band])
    fold = np.array([s(aliases(x, fs)).sum() for x in band])
    return float(10 * np.log10((fold.mean() + P_ADC / (fs / 2)) / own.mean()))


def summary(sim: dict) -> dict:
    g = 10 * np.log10(np.maximum(sim["h2"], 1e-30))
    f = sim["f"]
    at = lambda x: float(np.interp(x, f, g))
    i = int(np.argmax(g))
    above = np.where(g >= g[i] - 3.0)[0]
    band = [at(x) for x in np.linspace(*rx.F0_BAND, 25)]
    pen = {k: {str(n): penalty(sim, f0, n) for n in NS} for k, f0 in F0S.items()}
    return {"peak_MHz": float(f[i] / 1e6), "peak_dB": float(g[i]), "gain_f0_dB": at(rx.F0_REV3),
            "f3dB_MHz": [float(f[above[0]] / 1e6), float(f[above[-1]] / 1e6)],
            "ripple_f0_band_dB": float(max(band) - min(band)),
            "noise_f0_nV": float(np.sqrt(np.interp(rx.F0_REV3, sim["fn"], sim["s_out"])) * 1e9),
            "noise_total_mV": float(np.sqrt(np.trapezoid(sim["s_out"], sim["fn"])) * 1e3),
            "penalty_dB": pen}


def ideal(q: float, h0: float, c_pf: float, f0: float) -> tuple:
    """Equal-C MFB: Q = 0.5 sqrt(R3 / (R1 || R2)), H0 = R3 / (2 R1), w0 = 1 / (C sqrt(R3 (R1 || R2)))."""
    c = c_pf * 1e-12
    w0 = 2 * np.pi * f0
    rp_r3 = 1 / (w0 * c) ** 2           # R3 * Rp
    rp = np.sqrt(rp_r3 / (4 * q * q))
    r3 = 4 * q * q * rp
    r1 = r3 / (2 * h0)
    r2 = 1 / (1 / rp - 1 / r1)
    return r1, r2, c_pf, r3


# The chosen design (an optimiser over the LC values and the built stages' C and R3, scored as
# summary() scores, landed at C1 1492, Cc 192, C2 1219 pF, C 32.1 pF, R3 1048 ohm; snapped to E12/E24 here, R3 to 1.00k for the flattest
# gain across the magnet tolerance)
LC = {"L_nH": 47.0, "Qu": 100.0, "C1_pF": 1500.0, "Cc_pF": 200.0, "C2_pF": 1200.0}
BUILT_A2 = (56, 240, 33, 1000)
# The rejected all-active alternative: two more AD8045 stages, same optimiser (it reaches 0.54 dB
# only by designing each stage for ~26.6 MHz and letting the AD8045's phase lag pull it to f0)
ACTIVE = (365.6, 13.6, 33, 2504.2)


def monte_carlo(n: int, seed: int = 1) -> list[dict]:
    """L +-2 % (Coilcraft G tolerance), C +-2 % (C0G), R +-1 %, uniform; the board as built, with
    the matched CH1 driver and 0.5 m of coax."""
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n):
        u = lambda tol: 1 + tol * (2 * rng.random() - 1)
        lc = {"L_nH": LC["L_nH"] * u(0.02), "Qu": LC["Qu"], "C1_pF": LC["C1_pF"] * u(0.02),
              "Cc_pF": LC["Cc_pF"] * u(0.02), "C2_pF": LC["C2_pF"] * u(0.02)}
        built = (BUILT_A2[0] * u(0.01), BUILT_A2[1] * u(0.01), BUILT_A2[2] * u(0.02), BUILT_A2[3] * u(0.01))
        sm = summary(run("mc", [], lc, built, 0.5, True))
        out.append({k2: sm[k2] for k2 in ("gain_f0_dB", "ripple_f0_band_dB", "f3dB_MHz", "penalty_dB")})
    return out


def main() -> None:
    import sys
    n_mc = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    base = summary(run("as_built", []))
    rows = {"as built": base,
            "A2: LC two-resonator + built stages at C 33 pF, R3 1.00k": summary(run("a2_lc", [], LC, BUILT_A2)),
            "alternative: two more AD8045 stages": summary(run("a2_active", [ACTIVE, ACTIVE]))}
    # the CH1 interface: the open coax into the AD3's 1 Mohm || 24 pF, against the matched line driver
    for cab in (0.15, 1.0):
        rows[f"A2, open coax {cab:.2f} m into 1 Mohm || 24 pF"] = summary(run(f"a2_open{cab}", [], LC, BUILT_A2, cab))
    for cab in (0.0, 0.5, 2.0):
        rows[f"A2 as built: matched CH1 driver, {cab:.2f} m"] = summary(run(f"a2_m{cab}", [], LC, BUILT_A2, cab, True))
    for q in (50.0, 200.0):
        rows[f"A2 with inductor Q {q:.0f}"] = summary(run(f"a2_q{q:.0f}", [], {**LC, "Qu": q}, BUILT_A2))
    g0 = base["gain_f0_dB"]
    print(f"{'design':58s} {'gain':>6s} {'dG':>5s} {'-3 dB band':>12s} {'ripple':>6s} {'noise@f0':>8s} {'rms':>6s} | N=15 low/nom/high, worst N 15-25")
    for name, sm in rows.items():
        pn = sm["penalty_dB"]
        worst = max(v for k in pn for v in pn[k].values())
        print(f"{name:58s} {sm['gain_f0_dB']:6.1f} {sm['gain_f0_dB'] - g0:+5.1f} {sm['f3dB_MHz'][0]:5.2f}-{sm['f3dB_MHz'][1]:5.2f} "
              f"{sm['ripple_f0_band_dB']:6.2f} {sm['noise_f0_nV']:7.0f}n {sm['noise_total_mV']:5.2f}m | "
              f"{pn['low']['15']:.2f}/{pn['nominal']['15']:.2f}/{pn['high']['15']:.2f}, {worst:.2f}")
    mc = monte_carlo(n_mc) if n_mc else []
    if mc:
        pen = np.array([[m["penalty_dB"][k]["15"] for k in F0S] for m in mc])
        rip = np.array([m["ripple_f0_band_dB"] for m in mc])
        gn = np.array([m["gain_f0_dB"] for m in mc])
        print(f"Monte Carlo ({n_mc}): N=15 penalty mean {pen.mean():.2f}, worst {pen.max():.2f} dB; ripple median "
              f"{np.median(rip):.2f}, worst {rip.max():.2f} dB; gain {gn.min() - g0:+.1f}..{gn.max() - g0:+.1f} dB")
    out = {"lc": LC, "built_a2": BUILT_A2, "active_alternative": ACTIVE,
           "rows": rows, "monte_carlo": mc}
    (HERE / "results" / "rx_a2.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
