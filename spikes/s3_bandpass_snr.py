"""Spike S3, part 1: the SNR cost of band-pass sampling, measured on the AD3 (W1 -> CH1 loopback).

The receiver is not built yet, so W1 plays what it would deliver to CH1: a spin echo at f0 plus
the receiver's output noise, synthesised from its computed spectrum (602.56 nV/rtHz at f0 shaped
by the LTspice response of the built band-pass; RF doc section 11, simulate_bandpass_retune.py).
The W1 DAC, the cable, the CH1 input and ADC and the AD3's decimation are real.

The loopback is not transparent, so it is measured first and accounted for:

* its transfer L(f), bin by bin, by playing a periodic flat multitone and capturing exactly one
  period at 125 MS/s (W1 rolls off: -5.8 dB at f0 on the bench AD3).  The test waveforms are
  pre-equalised by 1/L where |L| >= 0.15 (to about 30 MHz), so CH1 sees the intended spectrum
  there;
* its floor: W1 playing zeros at the test's amplitude setting adds its own noise to the AD3's
  (1.4 mV rms against the AD3's 0.79 mV on the bench), which the real receiver will not.  40
  floor buffers at 125 MS/s are recorded.

For each fs = 125/N MS/s (``filterDecimate``) the same processing runs on every capture:
demodulate at f0, matched-filter with the echo's Gaussian envelope; an echo-only capture gives the
echo amplitude, 40 noise realisations the noise variance in echo-free windows.  SNR(N) = |A|^2 /
s2; the penalty is SNR(1)/SNR(N).

Prediction: the expected CH1 waveform (the target spectrum, times L where it was not
equalised), plus a recorded floor buffer, sampled every N-th sample in software.  Agreement means
the AD3's decimation is plain sample picking and the folding model holds; the penalty for the
real receiver then follows from the model with the AD3's own floor (simulate_bandpass_sampling.py).

Two receivers: "as built", and "A2": two more 2-pole band-pass sections 3 MHz wide and 8 dB more
gain (echo and noise 8 dB larger against the floor).

Bench facts this relies on (found while writing it): the AD3's system clock (DwfParamFrequency)
defaults to 100 MHz and persists between programs, so it is set to 125 MHz here; the first
AnalogIn buffer after configuring is not valid, so one is discarded after every change.

    python spikes/s3_bandpass_snr.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from ctypes import byref, c_double, c_int, c_ubyte

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import simulate_bandpass_retune as rx          # noqa: E402
import simulate_bandpass_sampling as bps       # noqa: E402
from nmr_ad3 import AD3                        # noqa: E402
from nmr_ad3 import dwf_api as api             # noqa: E402

DWF_PARAM_FREQUENCY = 8
FS = 125e6
N_AO = 16_384                   # W1 buffer (configuration 0): one period = 131 us
N_AI = 16_384
F0 = rx.F0_REV3
SIGMA_T = 1.0 / (2 * np.pi * 135.2e3)   # echo envelope from the field spread over the sample
ECHO_V = 0.050                  # echo peak at CH1 with the as-built gain (RF doc section 4 table)
RANGE_V = 5.0                   # CH1 +-2.5 V
NS = (1, 5, 15, 16, 19, 22, 25)
REALISATIONS = 40
L_MIN = 0.15                    # equalise only where the loopback passes at least this
GUARD_S = 12e-6                 # noise windows stay this far from every echo
WINDOW_STEP_S = 8e-6            # and this far apart (the filter spans about +-4.7 us)


def receiver_h2():
    r = rx.measure("c43_s3", 56, 240, 43, 43, 620)
    f = np.array(r["f_MHz"]) * 1e6
    h2 = 10 ** (np.array(r["gain_dB"]) / 10)
    return f, h2 / np.interp(F0, f, h2)


def target_spectra(f_sim, h2_sim, variant: str, rng, n_real: int):
    """rfft spectra (volts at CH1) of the echo alone and of n_real echo + noise buffers."""
    scale = 10 ** (8 / 20) if variant == "A2" else 1.0
    t = np.arange(N_AO) / FS
    te = N_AO / 2 / FS
    echo = ECHO_V * scale * np.exp(-0.5 * ((t - te) / SIGMA_T) ** 2) * np.cos(2 * np.pi * F0 * (t - te))
    f = np.fft.rfftfreq(N_AO, 1 / FS)
    h2 = np.interp(f, f_sim, h2_sim, left=0.0, right=0.0)
    if variant == "A2":
        h2 = h2 * bps.resonator2(f, F0, 3e6, 2)
    shape = np.sqrt(bps.S0 * h2) * scale
    E = np.fft.rfft(echo)
    noisy = [E + np.fft.rfft(rng.standard_normal(N_AO) * np.sqrt(FS / 2)) * shape for _ in range(n_real)]
    return E, noisy


# --- hardware -------------------------------------------------------------------------------
class Rig:
    def __init__(self, ad3: AD3) -> None:
        self.dwf, self.h = ad3.dwf, ad3.hdwf
        self.n_cfg = None
        lo, hi = c_int(), c_int()
        api.check(self.dwf, self.dwf.FDwfAnalogOutNodeDataInfo(self.h, c_int(0), c_int(api.ANALOG_OUT_NODE_CARRIER), byref(lo), byref(hi)), "NodeDataInfo")
        if hi.value < N_AO:
            raise RuntimeError(f"W1 buffer holds {hi.value} samples, need {N_AO} (use configuration 0)")

    def load_w1(self, wave: np.ndarray, amp: float | None = None) -> tuple[float, float]:
        d, h, ch, node = self.dwf, self.h, c_int(0), c_int(api.ANALOG_OUT_NODE_CARRIER)
        amp = amp or float(np.max(np.abs(wave))) * 1.02
        if np.max(np.abs(wave)) > amp:
            raise ValueError("waveform exceeds the amplitude setting")
        data = (c_double * N_AO).from_buffer_copy(np.ascontiguousarray(wave / amp, dtype=np.float64))
        for rc, what in (
            (d.FDwfAnalogOutReset(h, ch), "AO reset"),
            (d.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "AO enable"),
            (d.FDwfAnalogOutNodeFunctionSet(h, ch, node, c_ubyte(api.FUNC_CUSTOM)), "AO custom"),
            (d.FDwfAnalogOutNodeDataSet(h, ch, node, data, c_int(N_AO)), "AO data"),
            (d.FDwfAnalogOutNodeFrequencySet(h, ch, node, c_double(FS / N_AO)), "AO frequency"),
            (d.FDwfAnalogOutNodeAmplitudeSet(h, ch, node, c_double(amp)), "AO amplitude"),
            (d.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(0.0)), "AO offset"),
            (d.FDwfAnalogOutRunSet(h, ch, c_double(0.0)), "AO run continuous"),
            (d.FDwfAnalogOutRepeatSet(h, ch, c_int(0)), "AO repeat"),
            (d.FDwfAnalogOutConfigure(h, ch, c_int(0)), "AO configure"),
        ):
            api.check(d, rc, what)
        got = c_double()
        d.FDwfAnalogOutNodeFrequencyGet(h, ch, node, byref(got))
        return got.value * N_AO, amp

    def _configure_ai(self, n: int) -> float:
        d, h = self.dwf, self.h
        fs = FS / n
        for rc, what in (
            (d.FDwfAnalogInReset(h), "AI reset"),
            (d.FDwfAnalogInChannelEnableSet(h, c_int(0), c_int(1)), "AI ch1"),
            (d.FDwfAnalogInChannelEnableSet(h, c_int(1), c_int(0)), "AI ch2 off"),
            (d.FDwfAnalogInChannelRangeSet(h, c_int(0), c_double(RANGE_V)), "AI range"),
            (d.FDwfAnalogInChannelOffsetSet(h, c_int(0), c_double(0.0)), "AI offset"),
            (d.FDwfAnalogInChannelFilterSet(h, c_int(0), c_int(api.FILTER_DECIMATE)), "AI decimate"),
            (d.FDwfAnalogInFrequencySet(h, c_double(fs)), "AI rate"),
            (d.FDwfAnalogInBufferSizeSet(h, c_int(N_AI)), "AI buffer"),
            (d.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE)), "AI single"),
            (d.FDwfAnalogInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_ANALOG_OUT_1)), "AI trigger W1"),
            (d.FDwfAnalogInTriggerPositionSet(h, c_double(0.5 * N_AI / fs)), "AI trigger position"),
            (d.FDwfAnalogInConfigure(h, c_int(1), c_int(0)), "AI configure"),
        ):
            api.check(d, rc, what)
        got = c_double()
        d.FDwfAnalogInFrequencyGet(h, byref(got))
        if abs(got.value - fs) > 1e-6 * fs:
            raise RuntimeError(f"AnalogIn gave {got.value / 1e6:.4f} MS/s for {fs / 1e6:.4f}: is the system clock 125 MHz?")
        self.n_cfg = n
        self._acquire()                               # the first buffer after configuring is not valid
        return got.value

    def _acquire(self) -> np.ndarray:
        d, h = self.dwf, self.h
        sts = c_ubyte()
        api.check(d, d.FDwfAnalogInConfigure(h, c_int(0), c_int(1)), "AI arm")
        t0 = time.perf_counter()
        while True:
            api.check(d, d.FDwfAnalogInStatus(h, c_int(0), byref(sts)), "AI status")
            if sts.value == api.DWF_STATE_ARMED:
                break
            if time.perf_counter() - t0 > 2:
                raise RuntimeError("AnalogIn never armed")
        api.check(d, d.FDwfAnalogOutConfigure(h, c_int(0), c_int(1)), "W1 start")
        t0 = time.perf_counter()
        while True:
            api.check(d, d.FDwfAnalogInStatus(h, c_int(1), byref(sts)), "AI status")
            if sts.value == api.DWF_STATE_DONE:
                break
            if time.perf_counter() - t0 > 2:
                raise RuntimeError("no trigger from W1")
        buf = (c_double * N_AI)()
        api.check(d, d.FDwfAnalogInStatusData(h, c_int(0), buf, c_int(N_AI)), "AI data")
        api.check(d, d.FDwfAnalogOutConfigure(h, c_int(0), c_int(0)), "W1 stop")
        return np.frombuffer(buf, dtype=np.float64).copy()

    def capture(self, n: int) -> tuple[np.ndarray, float]:
        fs = self._configure_ai(n) if self.n_cfg != n else FS / n
        return self._acquire(), fs


# --- processing (identical for hardware and the software prediction) -----------------------
def matched(x: np.ndarray, fs: float) -> np.ndarray:
    """Demodulate at f0 and filter with the echo's Gaussian envelope, at every sample."""
    t = np.arange(x.size) / fs
    y = x * np.exp(-2j * np.pi * F0 * t)
    k = np.arange(-int(4 * SIGMA_T * fs) - 1, int(4 * SIGMA_T * fs) + 2)
    g = np.exp(-0.5 * (k / fs / SIGMA_T) ** 2)
    return np.convolve(y, g, mode="same")


def echo_positions(a_echo: np.ndarray, fs: float, period_s: float) -> list[int]:
    per = period_s * fs
    first = int(np.argmax(np.abs(a_echo[: int(per) + 1])))
    out, k = [], 0
    while True:
        c = int(round(first + k * per))
        if c >= a_echo.size - 2:
            break
        lo, hi = max(c - 2, 0), min(c + 3, a_echo.size)
        out.append(lo + int(np.argmax(np.abs(a_echo[lo:hi]))))
        k += 1
    return out


def noise_windows(n_samples: int, fs: float, echoes: list[int]) -> np.ndarray:
    guard, step, edge = GUARD_S * fs, WINDOW_STEP_S * fs, 6 * SIGMA_T * fs
    cand = np.arange(edge, n_samples - edge, step).astype(int)
    return np.array([c for c in cand if min(abs(c - e) for e in echoes) > guard], dtype=int)


def snr_from(echo_cap: np.ndarray, noise_caps: list[np.ndarray], fs: float, period_s: float) -> dict:
    a0 = matched(echo_cap, fs)
    pos = echo_positions(a0, fs, period_s)
    amp2 = float(np.mean(np.abs(a0[pos]) ** 2))
    win = noise_windows(echo_cap.size, fs, pos)
    floor_var = float(np.mean(np.abs(a0[win]) ** 2))
    vals = np.concatenate([np.abs(matched(c, fs)[win]) ** 2 for c in noise_caps])
    var = float(np.mean(vals))
    per_period = max(1, int(np.sum(win < period_s * fs)))      # each period repeats the noise
    n_indep = per_period * len(noise_caps)
    return {"snr_dB": float(10 * np.log10(amp2 / var)), "floor_only_snr_dB": float(10 * np.log10(amp2 / floor_var)),
            "echo_amp": float(np.sqrt(amp2)), "n_echoes": len(pos), "n_windows": int(vals.size),
            "n_independent": n_indep, "sigma_dB": float(10 * np.log10(1 + 1 / np.sqrt(n_indep)))}


def pick(x125: np.ndarray, n: int, offset: int = 0) -> np.ndarray:
    """Every n-th sample of a periodic 125 MS/s record, N_AI of them."""
    reps = int(np.ceil((N_AI * n + offset) / x125.size)) + 1
    return np.tile(x125, reps)[offset: offset + N_AI * n: n]


def main() -> None:
    f_sim, h2_sim = receiver_h2()
    rng = np.random.default_rng(20261019)
    dwf = api.load_dwf()
    api.check(dwf, dwf.FDwfParamSet(c_int(DWF_PARAM_FREQUENCY), c_int(int(FS))), "system clock 125 MHz")
    results = {"setup": {"f0_MHz": F0 / 1e6, "echo_mV": ECHO_V * 1e3, "sigma_t_us": SIGMA_T * 1e6, "range_V": RANGE_V,
                         "realisations": REALISATIONS, "W1_buffer": N_AO, "AI_buffer": N_AI, "L_min": L_MIN}}
    with AD3(config=0, dwf=dwf) as ad3:
        rig = Rig(ad3)
        results["device"] = {"serial": ad3.info.serial, "config": ad3.info.config.index, "dwf": ad3.info.dwf_version}
        f = np.fft.rfftfreq(N_AO, 1 / FS)

        # 1. the loopback's transfer, bin by bin
        ph = rng.uniform(0, 2 * np.pi, f.size)
        X = np.exp(1j * ph)
        X[0] = X[-1] = 0
        probe = np.fft.irfft(X, N_AO)
        probe *= 0.2 / np.max(np.abs(probe))
        play, amp = rig.load_w1(probe)
        y = np.mean([rig.capture(1)[0] for _ in range(16)], axis=0)
        L = np.fft.rfft(y) / np.fft.rfft(probe)
        lmag = np.abs(L)
        k0 = int(round(F0 / (FS / N_AO)))
        print(f"W1 playback {play / 1e6:.4f} MS/s; loopback |L| at f0 {lmag[k0]:.3f} ({20 * np.log10(lmag[k0]):.2f} dB), "
              f"|L| >= {L_MIN} up to {f[np.where(lmag >= L_MIN)[0][-1]] / 1e6:.1f} MHz", flush=True)
        eq = np.where(lmag >= L_MIN, 1 / np.where(lmag > 0, L, 1), 1.0)
        through = np.where(lmag >= L_MIN, 1.0 + 0j, L)          # what reaches CH1, against the target
        results["loopback"] = {"f_MHz": (f[::16] / 1e6).tolist(), "L_dB": (20 * np.log10(np.maximum(lmag[::16], 1e-6))).tolist(),
                               "L_at_f0_dB": float(20 * np.log10(lmag[k0]))}

        for variant in ("as built", "A2"):
            E, noisy = target_spectra(f_sim, h2_sim, variant, rng, REALISATIONS)
            plays = [np.fft.irfft(E * eq, N_AO)] + [np.fft.irfft(S * eq, N_AO) for S in noisy]
            amp = float(max(np.max(np.abs(p)) for p in plays)) * 1.02
            expect = [np.fft.irfft(E * through, N_AO)] + [np.fft.irfft(S * through, N_AO) for S in noisy]

            # 2. the floor at this amplitude setting: W1 playing zeros
            rig.load_w1(np.zeros(N_AO), amp)
            floors = [rig.capture(1)[0] for _ in range(REALISATIONS + 1)]
            floor_rms = float(np.std(np.concatenate(floors)))
            print(f"{variant}: W1 amplitude setting {amp * 1e3:.0f} mV; loopback floor {floor_rms * 1e6:.0f} uV rms "
                  f"(the AD3 alone: 788 uV)", flush=True)

            rows = []
            for n in NS:
                rig.load_w1(plays[0], amp)
                e_cap, fs = rig.capture(n)
                n_caps = []
                for p in plays[1:]:
                    rig.load_w1(p, amp)
                    n_caps.append(rig.capture(n)[0])
                meas = snr_from(e_cap, n_caps, fs, N_AO / play)
                sw_e = pick(expect[0], n) + pick(floors[0], n)
                sw_n = [pick(x, n) + pick(fl, n) for x, fl in zip(expect[1:], floors[1:])]
                sw = snr_from(sw_e, sw_n, FS / n, N_AO / FS)
                rows.append({"N": n, "fs_MHz": fs / 1e6, "measured": meas, "software": sw})
                print(f"  N={n:2d} fs={fs / 1e6:7.3f}  measured SNR {meas['snr_dB']:6.2f} +-{meas['sigma_dB']:.2f} dB "
                      f"(floor alone {meas['floor_only_snr_dB']:6.2f})   software {sw['snr_dB']:6.2f} dB "
                      f"[{meas['n_echoes']} echoes, {meas['n_independent']} independent windows]", flush=True)
            ref_m, ref_s = rows[0]["measured"]["snr_dB"], rows[0]["software"]["snr_dB"]
            for r in rows:
                r["penalty_measured_dB"] = ref_m - r["measured"]["snr_dB"]
                r["penalty_software_dB"] = ref_s - r["software"]["snr_dB"]
            results[variant] = {"amplitude_V": amp, "floor_rms_uV": floor_rms * 1e6, "rows": rows}

    out = ROOT / "results" / "s3_bandpass_snr.json"
    out.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    print("\npenalty against 125 MS/s, dB: measured / predicted by sample picking in software")
    for variant in ("as built", "A2"):
        print(f"  {variant:9s} " + "  ".join(f"N={r['N']}: {r['penalty_measured_dB']:.2f}/{r['penalty_software_dB']:.2f}"
                                             for r in results[variant]["rows"]))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
