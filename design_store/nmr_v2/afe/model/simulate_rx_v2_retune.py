"""The receiver retuned for the v2 probe's f0 = 16.50 MHz (docs/AFE_v2_Controller.md section 12).

v1's receiver (A2: simulate_rx_a2.py) was designed for the rev-3 magnet's 18.29 MHz.  The v2 probe
is tuned to the eight-bar ring's 16.50 MHz (docs/Magnet_Rev4_Eight_Bar_Halbach.md), where v1's
band-pass sits on its lower skirt.  This runs simulate_rx_a2's own netlist and scoring (LTspice,
AD8045 vendor model, the matched CH1 driver and 0.5 m of coax) at 16.50 MHz, with the magnet band
taken as v1's relative bar tolerance (-3.2 / +3.1 %, 15.97-17.01 MHz):

* v1's values as built;
* the retune: the same 1515SQ-47N inductors, the LC capacitors scaled by (18.29 / 16.5)^2 and the
  MFB capacitors by 18.29 / 16.5, then the E24 neighbours compared (the grid is in the json); the
  chosen one, 1.8 nF / 220 pF / 1.5 nF and 36 pF, is the flattest across the band;
* its Monte Carlo (simulate_rx_a2.monte_carlo: L, C +-2 %, R +-1 %) and the inductor Q bracket.

The penalty is the folding penalty of band-pass sampling at fs = 125 MS/s / N; at 16.50 MHz the
best N is 13 (9.62 MS/s), not v1's 15, which would put f0 167 kHz from DC.

    python simulate_rx_v2_retune.py            (~3 min; writes results/rx_v2_retune.json)
"""

from __future__ import annotations

import itertools
import json
import pathlib

import numpy as np

import simulate_bandpass_retune as rx
import simulate_rx_a2 as a2

HERE = pathlib.Path(__file__).resolve().parent
F0 = 16.50e6
rx.F0_REV3 = F0                                     # simulate_rx_a2 reads its f0 and band from here
rx.F0_BAND = (F0 * 17.708 / 18.292, F0 * 18.853 / 18.292)
a2.F0S = {"low": rx.F0_BAND[0], "nominal": F0, "high": rx.F0_BAND[1]}
a2.NS = tuple(range(13, 26))
a2.WORK = HERE / "ltspice_sim" / "rx_a2"
L_NH, R1, R2, R3 = 47.0, 56, 240, 1000
CHOSEN_LC = {"L_nH": L_NH, "Qu": 100.0, "C1_pF": 1800, "Cc_pF": 220, "C2_pF": 1500}
CHOSEN_C = 36


def score(tag: str, lc: dict, c_pf: float) -> dict:
    sm = a2.summary(a2.run(tag, [], lc, (R1, R2, c_pf, R3), 0.5, True))
    pn = sm["penalty_dB"]
    worst, n = min((max(pn[k][str(n)] for k in pn), n) for n in a2.NS)
    sm["best_N"], sm["best_N_penalty_dB"] = n, worst
    return sm


def line(name: str, sm: dict) -> str:
    return (f"{name:34s} {sm['gain_f0_dB']:5.1f} dB  peak {sm['peak_MHz']:5.2f}  -3 dB {sm['f3dB_MHz'][0]:5.2f}-"
            f"{sm['f3dB_MHz'][1]:5.2f}  ripple {sm['ripple_f0_band_dB']:4.2f}  N {sm['best_N']} ({sm['best_N_penalty_dB']:.2f} dB)")


def main() -> None:
    rows = {"v1 as built (18.29 MHz values)": score("v2_v1", a2.LC, a2.BUILT_A2[2])}
    k = 18.292 / 16.5
    rows["scaled exactly"] = score("v2_scaled", {"L_nH": L_NH, "Qu": 100.0, "C1_pF": 1500 * k * k,
                                                 "Cc_pF": 200 * k * k, "C2_pF": 1200 * k * k}, 33 * k)
    grid = {}
    for c1, cc, c2, c in itertools.product((1600, 1800, 2000), (220, 240, 270), (1300, 1500, 1600), (36, 39)):
        sm = score("v2_grid", {"L_nH": L_NH, "Qu": 100.0, "C1_pF": c1, "Cc_pF": cc, "C2_pF": c2}, c)
        grid[f"{c1}/{cc}/{c2} pF, {c} pF"] = {kk: sm[kk] for kk in ("gain_f0_dB", "f3dB_MHz", "ripple_f0_band_dB",
                                                                   "best_N", "best_N_penalty_dB")}
    rows["chosen: 1.8 nF / 220 pF / 1.5 nF, 36 pF"] = score("v2_chosen", CHOSEN_LC, CHOSEN_C)
    for q in (50.0, 200.0):
        rows[f"chosen, inductor Q {q:.0f}"] = score(f"v2_q{q:.0f}", {**CHOSEN_LC, "Qu": q}, CHOSEN_C)
    for name, sm in rows.items():
        print(line(name, sm))
    a2.LC, a2.BUILT_A2 = CHOSEN_LC, (R1, R2, CHOSEN_C, R3)
    mc = a2.monte_carlo(40)
    g = np.array([m["gain_f0_dB"] for m in mc])
    rip = np.array([m["ripple_f0_band_dB"] for m in mc])
    pen = np.array([max(m["penalty_dB"][kk]["13"] for kk in m["penalty_dB"]) for m in mc])
    print(f"Monte Carlo (40): gain {g.min():.1f}..{g.max():.1f} dB; ripple median {np.median(rip):.2f}, worst "
          f"{rip.max():.2f} dB; N=13 penalty worst {pen.max():.2f} dB")
    keep = ("gain_f0_dB", "peak_MHz", "f3dB_MHz", "ripple_f0_band_dB", "noise_f0_nV", "best_N", "best_N_penalty_dB")
    out = {"f0_MHz": F0 / 1e6, "band_MHz": [x / 1e6 for x in rx.F0_BAND], "chosen_lc": CHOSEN_LC, "chosen_mfb_C_pF": CHOSEN_C,
           "rows": {n: {kk: sm[kk] for kk in keep} for n, sm in rows.items()}, "grid": grid,
           "monte_carlo": {"gain_dB": [float(g.min()), float(g.max())], "ripple_median_dB": float(np.median(rip)),
                           "ripple_worst_dB": float(rip.max()), "penalty_N13_worst_dB": float(pen.max())}}
    (HERE / "results" / "rx_v2_retune.json").write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
