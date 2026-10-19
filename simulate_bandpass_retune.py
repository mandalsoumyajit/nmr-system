"""Retune the Case 5 receiver band-pass (GALI-74+ + two AD8045 MFB biquads) for the rev-3 magnet.

The rev-3 magnet holder puts B0 at 429.6 mT: f0 = 18.29 MHz (17.71-18.85 MHz with the bar-size
tolerance; magnet_holder/simulate_b0.py).  The Case 5 band-pass of section 7 was centred on
20.17 MHz (R1 = 56, R2 = 240 to the mid-rail, C1 = C2 = 39 pF, R3 = 620 per stage).

This runs the receiver from a 50-ohm source at the GALI-74+ input to the AD3 input, in LTspice
with the AD8045.sub vendor model, on the AFE board's +10 V LT3042 rail (mid-rail 5 V), and
reports the peak, gain, -3 dB band and the gain across the magnet's f0 band for the 20.17 MHz
design and for E24 capacitor choices for 18.29 MHz.

    python simulate_bandpass_retune.py
"""

from __future__ import annotations

import json
import pathlib

import numpy as np

from simulate_gali74_ltc6269_ltspice import AD8045_SUB, build_gali74_subckt, run_ltspice_batch

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE / "ltspice_sim" / "bandpass_retune"
F0_REV3 = 18.292e6
F0_BAND = (17.708e6, 18.853e6)      # bar width 6.10 .. 6.60 mm
F0_REV2 = 20.170e6
VRX = 10.0                          # +10V_LT3042


def netlist(r1: float, r2: float, c1: float, c2: float, r3: float) -> str:
    return f"""* Case 5 receiver band-pass, R1={r1} R2={r2} C1={c1}p C2={c2}p R3={r3}
.temp 20
.lib "{AD8045_SUB}"
{build_gali74_subckt()}
VRX vrx 0 {VRX}
VSRC src 0 AC 1
RSRC src lna_in 50
* GALI-74+, biased from the +10 V rail (66.5 ohm, GALI-74+ datasheet p. 3 for Vcc = 10 V; 4.7 uH choke)
C_BLK_IN lna_in gali_in 1n
XGALI gali_in gali_out 0 GALI74P
L_RFC gali_out bias_node 4.7u Rser=0.2
R_BIAS_GALI vrx bias_node 66.5
C_BYP_GALI bias_node 0 100n
* mid-rail reference for the two single-supply AD8045 stages
R_DIV1 vrx vref 10k
R_DIV2 vref 0 10k
C_VREF vref 0 100n
C_CP_GALI gali_out bp_in 1n
* stage 1
R1_A bp_in bp_a {r1}
R2_A bp_a vref {r2}
C1_A bp_a inn_a {c1}p
C2_A out_a bp_a {c2}p
R3_A out_a inn_a {r3}
XU4A vref inn_a vrx 0 out_a fb_a AD8045
* stage 2
R1_B out_a bp_b {r1}
R2_B bp_b vref {r2}
C1_B bp_b inn_b {c1}p
C2_B out_b bp_b {c2}p
R3_B out_b inn_b {r3}
XU4B vref inn_b vrx 0 out_b fb_b AD8045
* T2: PWB1040L 1:2 into the AD3 input
C_T2 out_b t2_pri 470p
R_T2P t2_pri t2_p 10.0
L_T2P t2_p 0 38u
L_T2S rx_adc 0 152u
K_T2 L_T2P L_T2S 0.9995
R_AD3 rx_adc 0 400
C_AD3 rx_adc 0 33p
.ac dec 400 1Meg 100Meg
.end
"""


def measure(tag: str, r1, r2, c1, c2, r3) -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    f, d = run_ltspice_batch(WORK / f"{tag}.cir", netlist(r1, r2, c1, c2, r3))
    h = np.abs(d["v(rx_adc)"])
    g = 20 * np.log10(np.maximum(h, 1e-30))
    i = int(np.argmax(g))
    above = np.where(g >= g[i] - 3.0)[0]
    lo, hi = f[above[0]], f[above[-1]]

    def at(fx):
        return float(np.interp(fx, f, g))
    band = [at(x) for x in np.linspace(*F0_BAND, 25)]
    return {"tag": tag, "R1": r1, "R2": r2, "C1_pF": c1, "C2_pF": c2, "R3": r3,
            "peak_MHz": float(f[i] / 1e6), "peak_gain_dB": float(g[i]),
            "f3dB_MHz": [float(lo / 1e6), float(hi / 1e6)],
            "gain_at_18p29_dB": at(F0_REV3), "gain_at_20p17_dB": at(F0_REV2),
            "ripple_over_f0_band_dB": float(max(band) - min(band)),
            "rejection_1MHz_dB": at(1e6) - float(g[i]), "rejection_100MHz_dB": at(99e6) - float(g[i]),
            "f_MHz": (f / 1e6).tolist(), "gain_dB": g.tolist()}


def main() -> None:
    rows = [measure("rev2_39p", 56, 240, 39, 39, 620)]
    for c in (43, 47):
        rows.append(measure(f"c{c}", 56, 240, c, c, 620))
    print(f"{'design':10s} {'peak MHz':>9s} {'gain dB':>8s} {'-3 dB band MHz':>16s} {'@18.29':>7s} {'@20.17':>7s} "
          f"{'f0-band ripple':>14s} {'rej 1 MHz':>9s} {'rej 100 MHz':>11s}")
    for r in rows:
        print(f"{r['tag']:10s} {r['peak_MHz']:9.2f} {r['peak_gain_dB']:8.2f} {r['f3dB_MHz'][0]:7.2f}-{r['f3dB_MHz'][1]:6.2f}  "
              f"{r['gain_at_18p29_dB']:7.2f} {r['gain_at_20p17_dB']:7.2f} {r['ripple_over_f0_band_dB']:14.2f} "
              f"{r['rejection_1MHz_dB']:9.1f} {r['rejection_100MHz_dB']:11.1f}")
    out = HERE / "results" / "bandpass_retune.json"
    out.write_text(json.dumps([{k: v for k, v in r.items() if k not in ("f_MHz", "gain_dB")} for r in rows], indent=1) + "\n")
    plot(rows)


def plot(rows) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.8), dpi=140)
    for r in rows:
        lab = f"C = {r['C1_pF']} pF: peak {r['peak_MHz']:.2f} MHz, {r['peak_gain_dB']:.1f} dB"
        a1.semilogx(r["f_MHz"], r["gain_dB"], lw=1.6, label=lab)
        a2.plot(r["f_MHz"], r["gain_dB"], lw=1.6, label=lab)
    for a in (a1, a2):
        a.axvspan(F0_BAND[0] / 1e6, F0_BAND[1] / 1e6, color="tab:green", alpha=0.15, label="rev-3 magnet f0 band")
        a.axvline(F0_REV3 / 1e6, color="tab:green", lw=1)
        a.axvline(F0_REV2 / 1e6, color="0.5", lw=1, ls="--")
        a.grid(alpha=0.3, which="both"); a.set_xlabel("f (MHz)"); a.set_ylabel("50-ohm source to AD3 input (dB)")
    a1.set_title("Receiver band-pass, 1-100 MHz"); a1.legend(fontsize=7)
    a2.set_xlim(10, 30); a2.set_ylim(rows[0]["peak_gain_dB"] - 12, rows[0]["peak_gain_dB"] + 2)
    a2.set_title("Around f0 (green: 17.71-18.85 MHz)")
    fig.tight_layout()
    fig.savefig(HERE / "results" / "bandpass_retune.png")


if __name__ == "__main__":
    main()
