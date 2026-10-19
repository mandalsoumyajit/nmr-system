"""Band-pass sampling of the rev-3 receiver at fs = 125/N MS/s: where the echo lands, and what the
noise folding costs (Software scope F4, option A).

The AD3's AnalogIn runs at 125 MS/s; with ``filterDecimate`` it keeps every N-th sample with no
filtering, so everything from 0 to 62.5 MHz folds into the kept band 0..fs/2.  Two noise sources
fold:

* the receiver's own output noise, taken as its in-band density at f0 shaped by the receiver's
  response: S_rx(f) = S0 |H(f)/H(f0)|^2, with S0 = (602.56 nV/rtHz)^2 (RF doc section 11, LTspice,
  clean +10 V rail) and H from the LTspice model of the built band-pass (C1 = C2 = 43 pF,
  simulate_bandpass_retune.py).  At each point of the echo band, every alias of it inside
  0..62.5 MHz adds its S_rx;
* the AD3's own input noise: 788.2 uV rms over the whole Nyquist band (measured on the bench AD3,
  CH1, +-2.5 V range; RF doc section 4).  Decimation keeps all of that power, spread over fs/2.

The penalty is the noise at the echo after decimation against the receiver's own noise there
(the analog chain's noise figure is the reference), averaged over the echo band f0 +- 0.5 MHz.  An
fs is usable only if that band sits inside one Nyquist zone (else the echo folds onto itself).
Record mode is specified at about 10 MS/s in total (Digilent), so N >= 13 for one channel.

    python simulate_bandpass_sampling.py
"""

from __future__ import annotations

import json
import pathlib

import numpy as np

import simulate_bandpass_retune as rx

HERE = pathlib.Path(__file__).resolve().parent
FS_ADC = 125e6
S0 = (602.56e-9) ** 2            # receiver output noise density at f0, V^2/Hz
P_ADC = (788.2e-6) ** 2          # AD3 CH1 noise power over its Nyquist band, V^2
ECHO_HALF_BW = 0.5e6             # the echo needs f0 +- 0.5 MHz (scope F4)
RECORD_LIMIT = 10e6              # record mode, samples/s in total (Digilent AD3 specifications)
F0S = {"low": rx.F0_BAND[0], "nominal": rx.F0_REV3, "high": rx.F0_BAND[1]}


def aliases(f: float, fs: float) -> np.ndarray:
    """Every frequency in 0..62.5 MHz that lands where f does after sampling at fs."""
    fb = f % fs
    fb = min(fb, fs - fb)                         # its image in 0..fs/2
    ks = np.arange(0, int(FS_ADC / 2 / fs) + 2)
    cand = np.concatenate([ks * fs + fb, ks * fs - fb])
    return cand[(cand > 0) & (cand <= FS_ADC / 2)]


def one_zone(f0: float, fs: float) -> bool:
    z_lo = np.floor((f0 - ECHO_HALF_BW) / (fs / 2))
    z_hi = np.floor((f0 + ECHO_HALF_BW) / (fs / 2))
    return z_lo == z_hi


def evaluate(f: np.ndarray, h2: np.ndarray, f0: float, n: int) -> dict:
    fs = FS_ADC / n
    h2_at = lambda x: np.interp(x, f, h2, left=0.0, right=0.0)
    band = np.linspace(f0 - ECHO_HALF_BW, f0 + ECHO_HALF_BW, 21)
    s_own = S0 * h2_at(band) / h2_at(f0)
    s_fold = np.array([S0 * h2_at(aliases(x, fs)).sum() / h2_at(f0) for x in band])
    s_adc = P_ADC / (fs / 2) * np.ones_like(band)
    rx_fold_db = 10 * np.log10(np.mean(s_fold) / np.mean(s_own))
    total_db = 10 * np.log10(np.mean(s_fold + s_adc) / np.mean(s_own))
    zone = int(np.floor(f0 / (fs / 2)))
    return {"N": n, "fs_MHz": fs / 1e6, "zone": zone,
            "zone_MHz": [zone * fs / 2e6, (zone + 1) * fs / 2e6],
            "echo_in_one_zone": bool(one_zone(f0, fs)),
            "record_ok_one_channel": fs <= RECORD_LIMIT, "record_ok_two_channels": 2 * fs <= RECORD_LIMIT,
            "rx_fold_dB": float(rx_fold_db), "adc_density_nV": float(np.sqrt(P_ADC / (fs / 2)) * 1e9),
            "penalty_dB": float(total_db)}


def resonator2(f: np.ndarray, f0: float, bw: float, order: int) -> np.ndarray:
    """|H|^2 of `order` cascaded second-order band-pass sections, each of -3 dB width bw at f0."""
    q = f0 / bw
    x = q * (np.maximum(f, 1.0) / f0 - f0 / np.maximum(f, 1.0))
    return (1.0 / (1.0 + x * x)) ** order


def what_if(f: np.ndarray, h2: np.ndarray) -> list[dict]:
    """The two remedies, at the nominal f0: a narrower analog band ahead of the AD3 (an extra
    tuned stage, which folds less receiver noise in), and more gain ahead of it (which lowers the
    AD3's folded floor relative to the receiver's noise)."""
    f0 = rx.F0_REV3
    out = []
    for label, extra in (("as built", None), ("+ one 2-pole section, 2 MHz wide", (2e6, 1)),
                         ("+ two 2-pole sections, 2 MHz wide each", (2e6, 2)),
                         ("+ two 2-pole sections, 3 MHz wide each", (3e6, 2))):
        hh = h2 if extra is None else h2 * resonator2(f, f0, *extra)
        for gain_db in (0.0, 8.0):
            global P_ADC
            keep = P_ADC
            P_ADC = keep / 10 ** (gain_db / 10)       # more receiver gain = a lower relative AD3 floor
            try:
                for n in (5, 15, 16, 19, 22, 25):
                    e = evaluate(f, hh, f0, n)
                    out.append({"variant": label, "extra_gain_dB": gain_db, **e})
            finally:
                P_ADC = keep
    return out


def main() -> None:
    r = rx.measure("c43_sampling", 56, 240, 43, 43, 620)
    f = np.array(r["f_MHz"]) * 1e6
    h2 = 10 ** (np.array(r["gain_dB"]) / 10)
    # the noise model's own check: S0 |H/H0|^2 integrated against the 1.553 mV rms the RF doc's
    # .noise analysis gives at the ADC over 0.1-100 MHz
    m = (f >= 1e5) & (f <= 1e8)
    integ = np.sqrt(np.trapezoid(S0 * h2[m] / np.interp(rx.F0_REV3, f, h2), f[m]))
    rows = {k: [evaluate(f, h2, f0, n) for n in range(1, 31)] for k, f0 in F0S.items()}
    remedies = what_if(f, h2)
    out = {"remedies": remedies, "model": {"S0_nV_rtHz": 602.56, "adc_rms_uV": 788.2, "echo_half_bw_MHz": ECHO_HALF_BW / 1e6,
                     "record_limit_MSps": RECORD_LIMIT / 1e6,
                     "integrated_rx_noise_mVrms_model": float(integ * 1e3), "integrated_rx_noise_mVrms_ltspice": 1.553},
           "f0_MHz": {k: v / 1e6 for k, v in F0S.items()}, "rows": rows}
    (HERE / "results" / "bandpass_sampling.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

    print(f"noise model check: {integ * 1e3:.3f} mV rms integrated vs 1.553 mV rms (LTspice .noise)")
    print(f"{'N':>3s} {'fs MS/s':>8s} | " + " | ".join(f"{k:^30s}" for k in F0S))
    print(f"{'':>3s} {'':>8s} | " + " | ".join(f"{'zone MHz':>12s} {'rx':>5s} {'tot dB':>6s} {'ok':>3s}" for _ in F0S))
    for i in range(30):
        n = i + 1
        cells = []
        for k in F0S:
            e = rows[k][i]
            ok = "yes" if e["echo_in_one_zone"] else "no"
            cells.append(f"{e['zone_MHz'][0]:5.2f}-{e['zone_MHz'][1]:5.2f} {e['rx_fold_dB']:5.2f} {e['penalty_dB']:6.2f} {ok:>3s}")
        rec = "  rec 1ch" if rows["nominal"][i]["record_ok_one_channel"] else ""
        rec += " 2ch" if rows["nominal"][i]["record_ok_two_channels"] else ""
        print(f"{n:3d} {FS_ADC / n / 1e6:8.3f} | " + " | ".join(cells) + rec)
    print("\nremedies at f0 = 18.29 MHz: penalty dB (receiver fold) for N =", sorted({e["N"] for e in remedies}))
    for label in dict.fromkeys(e["variant"] for e in remedies):
        for g in (0.0, 8.0):
            es = [e for e in remedies if e["variant"] == label and e["extra_gain_dB"] == g]
            print(f"  {label:42s} gain +{g:.0f} dB: " + "  ".join(
                f"{e['N']}:{e['penalty_dB']:.2f}({e['rx_fold_dB']:.2f})" for e in es))


if __name__ == "__main__":
    main()
