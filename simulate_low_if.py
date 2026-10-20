"""A low-IF translator between the rev-3 AFE and the AD3: what each receive and transmit option
costs in noise or drive (docs/Low_IF_Translator_Scope.md).

Receive.  The AFE's receiver output (T_RX_ISO, at f0) goes through a commutating mixer with a
square LO at f_LO = f0 - IF (low side), an analog low-pass, and the AD3's own averaging decimation
(``filterAverage``: a boxcar of M samples at f_sys, kept at fs = f_sys / M).  Noise sources:

* the receiver's output noise, S_rx(f) = S0 |H(f)/H(f0)|^2 with S0 = (602.56 nV/rtHz)^2 and H the
  LTspice response of the built band-pass (as simulate_bandpass_sampling.py), optionally with A2's
  two extra 3 MHz 2-pole sections;
* every RF band the mixer responds to: f_LO +- x through the fundamental (per-sideband voltage
  gain g), and k f_LO +- x through the square LO's odd harmonics (g / k, counted on both sides,
  which is pessimistic for an I/Q pair);
* every alias of the kept band at fs, through the low-pass and the boxcar;
* the AD3's own floor, 128 nV/rtHz one-sided per channel (CH1 measured near f0 with the cable
  unplugged, results/w1_characterise.json); averaging decimation keeps its density.

A *real* mixer has one output: the image sideband f_LO - x lands on the signal.  An *I/Q* pair
gives z = I + jQ, where f_LO + x and f_LO - x land at +x and -x; the image leaks onto +x only by
the pair's image rejection (IRR).  For z the receiver's two-sided density is 2 g^2 S_rx and the
AD3's is its one-sided per-channel density, so the AD3 floor counts half as much as on one channel.

The penalty is the noise in the echo band IF +- 0.5 MHz against the receiver's own noise there,
the same yardstick as simulate_bandpass_sampling.py (4.1 dB band-pass sampling at 8.33 MS/s as
built, 0.4 dB with A2).

Transmit.  A real (double-sideband) up-conversion makes f_LO + IF and the image f_LO - IF in equal
measure; the THS3092 stages are voltage-limited, so whatever of the image reaches them shares the
swing.  With a fixed band-pass ahead of the PA that passes the image by r (amplitude, relative to
f0), the wanted tone gets 1 / (1 + r) of the swing.

    python simulate_low_if.py
"""

from __future__ import annotations

import json
import pathlib

import numpy as np

import simulate_bandpass_retune as rx
from simulate_bandpass_sampling import resonator2

HERE = pathlib.Path(__file__).resolve().parent
S0 = (602.56e-9) ** 2            # receiver output noise density at f0, V^2/Hz
S_ADC = (128.0e-9) ** 2          # AD3 CH1 floor near f0, cable unplugged, V^2/Hz one-sided
B = 0.5e6                        # the echo needs +- 0.5 MHz (Software scope F4)
G_SQUARE = 2 / np.pi             # per-sideband gain of an ideal commutating mixer, square LO
HARMONICS = (3, 5, 7)
F0S = {"low": rx.F0_BAND[0], "nominal": rx.F0_REV3, "high": rx.F0_BAND[1]}
CLOCKS = HERE / "results" / "ad3_clock_options.json"


class Receiver:
    def __init__(self, f: np.ndarray, h2: np.ndarray, f0: float):
        self.f, self.h2, self.h0 = f, h2, np.interp(f0, f, h2)

    def s(self, fr) -> np.ndarray:
        fr = np.abs(np.asarray(fr, dtype=float))
        return S0 * np.interp(fr, self.f, self.h2, left=0.0, right=0.0) / self.h0


def lpf2(x, fc: float, order: int) -> np.ndarray:
    return 1.0 / (1.0 + (np.abs(x) / fc) ** (2 * order))


def box2(x, m: int, fsys: float) -> np.ndarray:
    a = np.pi * np.asarray(x, dtype=float) / fsys
    with np.errstate(invalid="ignore", divide="ignore"):
        h = np.where(np.abs(a) < 1e-12, 1.0, np.sin(m * a) / (m * np.sin(a)))
    return h * h


def rx_penalty(r: Receiver, f_lo: float, f_if: float, fsys: float, m: int, fc: float, order: int,
               gain: float, mode: str, irr_db: float = 30.0) -> dict:
    """Noise penalty (dB) over the echo band for one receive configuration."""
    fs = fsys / m
    band = np.linspace(f_if - B, f_if + B, 41)
    kmax = int(fsys / 2 / fs) + 2
    filt = lambda u: lpf2(u, fc, order) * box2(u, m, fsys)

    def rf_noise(u, two_sided_image_weight):
        u = np.asarray(u, dtype=float)
        n = r.s(f_lo + u) + two_sided_image_weight * r.s(f_lo - u)
        for k in HARMONICS:
            n = n + (r.s(k * f_lo + u) + r.s(k * f_lo - u)) / k ** 2
        return n

    tot, own = [], []
    for x in band:
        if mode == "real":
            ys = np.concatenate([x + np.arange(-kmax, kmax + 1) * fs, -x + np.arange(-kmax, kmax + 1) * fs])
            ys = np.unique(np.round(ys[(ys >= 0) & (ys <= fsys / 2)], 3))
            n = gain ** 2 * np.sum(rf_noise(ys, 1.0) * filt(ys)) + S_ADC
            o = gain ** 2 * r.s(f_lo + x) * filt(x)
        else:   # I/Q pair, complex z: the image leaks onto +x by the IRR; aliases at x + k fs
            us = x + np.arange(-kmax, kmax + 1) * fs
            us = us[np.abs(us) <= fsys / 2]
            leak = 10 ** (-irr_db / 10)
            # the RF noise mapped to u (f_LO + u) plus the image leak from -u
            n = 2 * gain ** 2 * np.sum((r.s(f_lo + us) + leak * r.s(f_lo - us)
                                        + sum((r.s(k * f_lo + us) + r.s(k * f_lo - us)) / k ** 2 for k in HARMONICS))
                                       * filt(us)) + S_ADC
            o = 2 * gain ** 2 * r.s(f_lo + x) * filt(x)
        tot.append(n)
        own.append(o)
    return {"mode": mode, "f_LO_MHz": f_lo / 1e6, "IF_MHz": f_if / 1e6, "f_sys_MHz": fsys / 1e6, "M": m,
            "fs_MSps": fs / 1e6, "lpf_MHz": fc / 1e6, "lpf_order": order, "gain": gain, "irr_dB": irr_db,
            "record_MSps_total": fs / 1e6 * (1 if mode == "real" else 2),
            "penalty_dB": float(10 * np.log10(np.mean(tot) / np.mean(own)))}


def irr_db(phase_deg: float, gain_ratio: float = 1.0) -> float:
    c = np.cos(np.radians(phase_deg))
    g = gain_ratio
    return float(10 * np.log10((1 + 2 * g * c + g * g) / (1 - 2 * g * c + g * g)))


def plan(f0: float, f_if_min: float, clocks: list[float], side: str = "low") -> dict:
    """The DIO-made LO (f_sys / 4 on the measured grid) nearest f0 -+ f_if_min, on the far side of
    it.  High side keeps f_sys / 4 above f0, which W1 needs to make f0 itself (it stops dead above
    f_sys / 4: spikes/w1_sysclk.py)."""
    if side == "low":
        fsys = max(c for c in clocks if c / 4 <= f0 - f_if_min)
    else:
        fsys = min(c for c in clocks if c / 4 >= f0 + f_if_min)
    return {"side": side, "f0_MHz": f0 / 1e6, "f_sys_MHz": fsys / 1e6, "f_LO_MHz": fsys / 4e6,
            "IF_MHz": (f0 - fsys / 4) / 1e6}


def main() -> None:
    meas = rx.measure("c43_sampling", 56, 240, 43, 43, 620)
    f = np.array(meas["f_MHz"]) * 1e6
    h2 = 10 ** (np.array(meas["gain_dB"]) / 10)
    f0 = rx.F0_REV3
    rxs = {"as built": Receiver(f, h2, f0), "A2 filters": Receiver(f, h2 * resonator2(f, f0, 3e6, 2), f0)}
    clocks = json.loads(CLOCKS.read_text())["distinct_sysclk_Hz"] if CLOCKS.exists() else \
        list(np.arange(64e6, 76e6, 0.35e6))
    lo_grid = {"source": CLOCKS.name if CLOCKS.exists() else "nominal 350 kHz grid", "plans": {}}

    # --- frequency plans with the DIO LO at f_sys / 4, for complex IF >= 0.75 MHz and real IF >= 2 MHz
    wide = [c for c in clocks] + list(np.arange(50e6, 64e6, 0.35e6))   # below the mapped range: nominal
    for k, fk in F0S.items():
        lo_grid["plans"][k] = {"complex": plan(fk, 0.75e6, clocks), "complex_high": plan(fk, 0.75e6, clocks, "high"),
                               "real_2MHz": plan(fk, 2.0e6, wide)}

    # --- receive: complex low IF (I/Q) and real IF, at the nominal f0
    rows = []
    for name, r in rxs.items():
        for side in ("low", "high"):
            p = plan(f0, 0.75e6, clocks, side)
            fsys, f_lo = p["f_sys_MHz"] * 1e6, p["f_LO_MHz"] * 1e6
            f_if = f0 - f_lo
            for target_fs, fc in ((2.5e6, 1.4e6), (3.5e6, 1.6e6), (5.0e6, 1.8e6)):
                m = int(round(fsys / target_fs))
                for gain in (G_SQUARE, 4 * G_SQUARE):
                    for irr in (15.0, 20.0, 30.0):
                        if side == "high" and irr != 20.0:
                            continue
                        rows.append({"receiver": name, "side": side,
                                     **rx_penalty(r, f_lo, f_if, fsys, m, fc, 4, gain, "iq", irr)})
        for real_if in (0.75e6, 1.5e6, 2.0e6, 3.0e6, 4.0e6):
            f_lo_r = f0 - real_if
            fsys_r = 4 * f_lo_r
            fs_min = 2 * (real_if + B) * 1.25
            m = int(np.floor(fsys_r / fs_min))
            for gain in (G_SQUARE, 4 * G_SQUARE):
                rows.append({"receiver": name, **rx_penalty(r, f_lo_r, real_if, fsys_r, m, real_if + B + 0.3e6, 4,
                                                            gain, "real")})

    # --- transmit: double-sideband up-conversion, peak-limited PA
    tx = []
    for label, h in (("no filter", lambda x: np.ones_like(x)),
                     ("2 x 3 MHz 2-pole (A2's sections)", lambda x: resonator2(x, f0, 3e6, 2)),
                     ("3 x 2 MHz 2-pole", lambda x: resonator2(x, f0, 2e6, 3))):
        for f_if in (0.75e6, 1.5e6, 3.0e6, 4.3e6, 6.0e6):
            ratio = float(np.sqrt(h(np.array([f0 - 2 * f_if]))[0] / h(np.array([f0]))[0]))
            loss = 20 * np.log10(1 + ratio)
            tx.append({"prefilter": label, "IF_MHz": f_if / 1e6, "image_rel_dB": 20 * np.log10(ratio),
                       "drive_loss_dB": loss, "t90_factor": 1 + ratio})

    skew = {f"{ns} ns at {lo / 1e6:.2f} MHz": {"phase_deg": 360 * lo * ns * 1e-9, "irr_dB": irr_db(360 * lo * ns * 1e-9)}
            for ns in (0.5, 1.0, 2.0) for lo in (17.54e6,)}
    out = {"model": {"S0_nV_rtHz": 602.56, "adc_nV_rtHz": 128.0, "echo_half_bw_MHz": B / 1e6,
                     "mixer_gain_per_sideband": G_SQUARE, "harmonics": HARMONICS},
           "lo_plans": lo_grid, "rx": rows, "tx_dsb": tx, "iq_skew": skew,
           "irr_table": {f"{ph} deg, {g:+.1f} dB": irr_db(ph, 10 ** (g / 20))
                         for ph in (1, 2, 5, 10, 13) for g in (0.0, 0.5)}}
    (HERE / "results" / "low_if.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

    print("LO plans (DIO LO = f_sys/4 on the", lo_grid["source"], "):")
    for k, v in lo_grid["plans"].items():
        c, rr, ch = v["complex"], v["real_2MHz"], v["complex_high"]
        print(f"  f0 {c['f0_MHz']:.3f}: I/Q f_sys {c['f_sys_MHz']:.4f} LO {c['f_LO_MHz']:.4f} IF {c['IF_MHz']:.3f}"
              f"  | I/Q high f_sys {ch['f_sys_MHz']:.4f} LO {ch['f_LO_MHz']:.4f} IF {ch['IF_MHz']:.3f}"
              f"  | real f_sys {rr['f_sys_MHz']:.3f} LO {rr['f_LO_MHz']:.3f} IF {rr['IF_MHz']:.3f}")
    print("\nreceive penalty, dB (nominal f0):")
    for e in rows:
        if e["mode"] == "iq" and e["irr_dB"] != 20.0:
            continue
        print(f"  {e['receiver']:10s} {e['mode']:4s} {e.get('side', ''):4s} IF {e['IF_MHz']:.3f} fs {e['fs_MSps']:.2f} MS/s (M {e['M']})"
              f" LPF {e['lpf_MHz']:.1f} gain {e['gain']:.2f} IRR {e['irr_dB']:.0f}: {e['penalty_dB']:.2f} dB"
              f"   [{e['record_MSps_total']:.1f} MS/s total]")
    print("\nIRR effect (I/Q, as built, fs 5 MS/s, gain 2.55):")
    for e in rows:
        if e["mode"] == "iq" and e["side"] == "low" and e["receiver"] == "as built" and abs(e["fs_MSps"] - 5) < 0.3 and e["gain"] > 1:
            print(f"  IRR {e['irr_dB']:.0f} dB: {e['penalty_dB']:.3f} dB")
    print("\ntransmit, double sideband, PA swing shared with the image:")
    for e in tx:
        print(f"  {e['prefilter']:34s} IF {e['IF_MHz']:.2f}: image {e['image_rel_dB']:6.1f} dB, drive -{e['drive_loss_dB']:.2f} dB, "
              f"t90 x{e['t90_factor']:.2f}")
    print("\nI/Q skew:", {k: (round(v["phase_deg"], 1), round(v["irr_dB"], 1)) for k, v in skew.items()})


if __name__ == "__main__":
    main()
