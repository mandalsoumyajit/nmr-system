"""Calibration and utility sequences (WP6): find f0, look at the receiver's noise, calibrate the
pulse amplitude, and tune the probe.

    frequency_sweep   a CPMG at each f_TX; the first echoes' amplitude against frequency, and the
                      peak (f0 and the line's width)
    noise_spectrum    the receiver with the switch in RX and W1 off: CH1's noise density around f0,
                      its spurs, and the same with the RX input clamped for comparison
    nutation          a CPMG at each drive amplitude (or the 90 alone, or the pulse length); the
                      first echoes against it, and the drive that makes a 90
    s11_sweep         the probe's reflection through an external fixture, measured with W1 and two
                      AnalogIn channels as a stepped-sine lock-in, corrected by an open / short /
                      load calibration (``OSLCal``); ``tuning_sweep`` through the students' T
    receiver_tf       the receiver's S21 (matched 50 ohm in and out), W1 into the AFE's RX input
                      against a through; with ``receiver_compression`` and ``noise_figure``, the
                      receiver gain and noise check, which also catches CH1's missing feed-through
    track_f0          f0 followed over time by a three-point frequency step (the magnet drifts
                      ~22 kHz/K at 18.3 MHz)
    hahn_decay        a Hahn echo at each delay, and T2 (Hahn) from its decay

**The frequency grid.**  W1's carrier is one echo period of pattern, so f_TX is a whole number of
cycles per period: a grid of 1 / tE (7.7 kHz at tE = 130 us).  ``frequency_sweep`` lands on each
requested frequency anyway by choosing, for each point, the echo period near the nominal one (in
steps of the T/R frames' DigitalOut bit pair) whose whole number of cycles comes closest; tE moves
by at most ``te_tolerance`` (2 %), which the first echoes' amplitude does not notice, and the
achieved f_TX is reported: within about 1 kHz of the target (930 Hz at worst in a 300 kHz sweep
near tE = 130 us, where W1's 16,384-sample buffer leaves only 8 longer periods), against lines
tens of kHz wide.

**S11: tuning the probe.**  The AD3's network analyzer cannot be used, and the probe's tuning port
(the probe board's ``J_RX`` SMA, in RX mode: Minimal_RF_Frontend_Analysis section 8) has no coupler
behind it.  The students' fixture is a T: W1, in its 50 ohm output setting (the BNC adapter's
jumper), drives the port through the T, and CH1 reads the T.  CH1 against W1's on-device loopback
is then Z / (Z + Z_source) behind the cable and CH1's own input capacitance: a bilinear function of
the port's reflection.  So three or more known loads put on the T where the probe will go (the
"direct feedthrough": nothing, a short, 50 ohm, or any resistors whose values are known) fix the
three error terms (``OSLCal.from_loads``), and the probe's impedance follows exactly
(``tuning_sweep``).  ``divider_impedance`` gives a first estimate from the feedthrough alone,
taking the source as an ideal 50 ohm.  The source must be the 50 ohm output: behind a low output
impedance the T's voltage barely depends on the load.

Two things on the probe board shape the sweep: the RX clamp (``TS5A3166``) shorts ``J_RX`` whenever
TR_GATE is high, and the isolator's outputs default high, so ``tuning_sweep`` holds the switch in
RX with TR_GATE low (``hold_rx``) for the whole sweep; and the clamp's signal range is 0 V to its
5 V supply, so W1's sine, which swings negative, stays small (0.1 V by default) to keep its body
diode off.  Any other linear fixture (a return-loss bridge, a directional coupler) is calibrated
the same way.
"""

from __future__ import annotations

import math
import time
from ctypes import byref, c_double, c_int, c_ubyte, c_uint
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from . import cpmg
from . import dwf_api as api
from . import hardware as hw
from . import record as rec
from . import tr_switch as trs
from .fit import fit_exponential


# ------------------------------------------------------------------ helpers
def _first_echoes(res: cpmg.CPMGResult, n_sum: int, phi_ref_deg: float | None = None) -> tuple[float, float]:
    """(signed amplitude, its error): the mean of the first n_sum echoes, on ``phi_ref_deg`` (the
    point's own phase if None, which makes it a magnitude)."""
    phi = res.phase_deg if phi_ref_deg is None else phi_ref_deg
    z = res.echoes * np.exp(1j * math.radians(res.phase_deg - phi))
    k = min(n_sum, len(z))
    return float(z.real[:k].mean()), res.noise_v / math.sqrt(k)


def period_for(f_hz: float, nominal: cpmg.CPMGSequence, limits: cpmg.HardwareLimits,
               te_tolerance: float = 0.02) -> tuple[float, float]:
    """(echo period s, the f_TX it gives) nearest ``f_hz``: periods in steps of the T/R frames'
    bit pair within ``te_tolerance`` of the nominal one, each with the whole number of carrier
    cycles nearest f_hz."""
    fs, div, m0 = nominal.fs, nominal.tr.divider, nominal.samples_per_period
    step = 2 * div
    k = int(te_tolerance * m0 / step)
    best = None
    for i in range(-k, k + 1):
        m = m0 + i * step
        if m <= 0 or m > limits.carrier_samples or m // div > limits.do_bits:
            continue
        cyc = max(1, round(f_hz * m / fs))
        f = cyc * fs / m
        key = (abs(f - f_hz), abs(i))
        if best is None or key < best[0]:
            best = (key, m / fs, f)
    if best is None:
        raise cpmg.SequenceError([f"no echo period within {te_tolerance * 100:.0f} % of {nominal.period_s * 1e6:.2f} us fits"])
    return best[1], best[2]


def _peak_fit(x: np.ndarray, y: np.ndarray, frac: float = 0.5) -> tuple[float, float, float, float]:
    """(centre, its error, FWHM, peak) from a parabola through ln y over the points above ``frac``
    of the maximum (a Gaussian's log); nan where fewer than three points qualify."""
    i = int(np.argmax(y))
    keep = y > frac * y[i]
    # the contiguous run of qualifying points around the maximum
    lo = i
    while lo > 0 and keep[lo - 1]:
        lo -= 1
    hi = i
    while hi < len(y) - 1 and keep[hi + 1]:
        hi += 1
    xs, ys = x[lo:hi + 1], y[lo:hi + 1]
    if len(xs) < 3:
        return float(x[i]), float("nan"), float("nan"), float(y[i])
    x0 = xs.mean()
    c, cov = np.polyfit(xs - x0, np.log(ys), 2, cov=True) if len(xs) > 3 else (np.polyfit(xs - x0, np.log(ys), 2), None)
    a, b, _ = c
    if a >= 0:
        return float(x[i]), float("nan"), float("nan"), float(y[i])
    centre = -b / (2 * a)
    sigma = math.sqrt(-1 / (2 * a))
    err = float("nan")
    if cov is not None:
        j = np.array([b / (2 * a * a), -1 / (2 * a), 0.0])           # d centre / d (a, b, c)
        err = float(math.sqrt(max(j @ cov @ j, 0.0)))
    peak = float(np.exp(np.polyval(c, centre)))
    return float(centre + x0), err, 2 * math.sqrt(2 * math.log(2)) * sigma, peak


# ------------------------------------------------------------------ 1. frequency sweep
@dataclass(frozen=True)
class SyntheticLine:
    """Bench only: a Lorentzian line at ``f0_hz`` of full width ``fwhm_hz``, as the synthetic echoes'
    scale at each f_TX (W1's replayed echoes do not depend on frequency by themselves)."""
    f0_hz: float
    fwhm_hz: float
    drift_hz_per_s: float = 0.0         # the line moves this fast (``track_f0``'s bench test)

    def centre(self, t_s: float = 0.0) -> float:
        return self.f0_hz + self.drift_hz_per_s * t_s

    def scale(self, f_hz: float, t_s: float = 0.0) -> float:
        return 1.0 / (1.0 + ((f_hz - self.centre(t_s)) / (self.fwhm_hz / 2)) ** 2)


@dataclass
class FrequencySweep:
    target_hz: np.ndarray
    f_tx_hz: np.ndarray             # what each point played
    echo_spacing_s: np.ndarray
    amplitude_v: np.ndarray         # the first n_sum echoes' mean, each point on its own phase
    amplitude_err_v: np.ndarray
    phase_deg: np.ndarray
    f0_hz: float                    # the peak, from a parabola through ln A over the points above half maximum
    f0_err_hz: float
    fwhm_hz: float
    points: list[cpmg.CPMGResult] = field(repr=False)

    def describe(self) -> str:
        worst = float(np.max(np.abs(self.f_tx_hz - self.target_hz)))
        return (f"frequency sweep: {len(self.f_tx_hz)} points, {self.f_tx_hz.min() / 1e6:.4f} to {self.f_tx_hz.max() / 1e6:.4f} MHz "
                f"(f_TX within {worst:.0f} Hz of each target)\npeak at {self.f0_hz / 1e6:.5f} MHz +- {self.f0_err_hz / 1e3:.2f} kHz, "
                f"FWHM {self.fwhm_hz / 1e3:.1f} kHz (Gaussian on the points above half maximum); largest point "
                f"{self.amplitude_v.max() * 1e3:.3f} mV at {self.f_tx_hz[np.argmax(self.amplitude_v)] / 1e6:.5f} MHz")


def frequency_sweep(ad3: Any, params: cpmg.CPMGParams, freqs_hz: list[float], n_sum: int = 10, exact: bool = True,
                    te_tolerance: float = 0.02, synthetic_line: SyntheticLine | None = None,
                    progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> FrequencySweep:
    """A CPMG at each frequency (``exact``: on it, by moving tE a little; else on the 1 / tE grid),
    and the first echoes' amplitude against f_TX.  Off resonance the echoes turn in phase, so each
    point is measured on its own phase (an amplitude, biased up by the noise where there is no
    signal, which leaves the peak where it is)."""
    limits = cpmg.read_limits(ad3)
    nominal = cpmg.compile_cpmg(params, limits)
    pts, ft, te, a, e, ph = [], [], [], [], [], []
    for k, f in enumerate(freqs_hz):
        p = replace(params, f0_hz=f, do_divider=nominal.tr.divider)
        if exact:
            period, _ = period_for(f, nominal, limits, te_tolerance)
            p = replace(p, echo_spacing_s=period)
        if synthetic_line is not None:
            seq = cpmg.compile_cpmg(p, limits)
            p = replace(p, synthetic_scale=synthetic_line.scale(seq.f_tx_hz))
        res = cpmg.run_cpmg(ad3, p)
        amp, err = _first_echoes(res, n_sum)
        pts.append(res)
        ft.append(res.sequence["f_tx_hz"])
        te.append(res.sequence["echo_spacing_s"])
        a.append(amp)
        e.append(err)
        ph.append(res.phase_deg)
        if progress is not None:
            progress(k, res)
    ft_a, a_a = np.array(ft), np.array(a)
    order = np.argsort(ft_a)
    c, ce, w, _ = _peak_fit(ft_a[order], a_a[order])
    return FrequencySweep(np.asarray(freqs_hz, float), ft_a, np.array(te), a_a, np.array(e), np.array(ph), c, ce, w, pts)


# ------------------------------------------------------------------ 2. noise spectrum
def hold_rx(ad3: Any, run_s: float, clamped: bool = False, divider: int = 8, half_clock: int = 1, w1_on: bool = False) -> None:
    """The T/R lines to DigitalOut, one SPI frame putting the switch in RX (``clamped``: in TX with
    the RX input clamped, the receiver's own floor) and the lines held there for ``run_s``: each
    channel plays its pattern once and then holds its first bit (bench S9), CS high, SCLK and SDI
    low, TR_GATE low (RX) or high (clamped).  Back to the safe idle levels when the run ends.
    ``w1_on``: DIO12 high too, so the adapter that switches W1 off in RX passes it (``hw.W1_HOLD_DIO``)."""
    dwf, h = ad3.dwf, ad3.hdwf
    chk = lambda rc, what: api.check(dwf, rc, what)
    pf = trs.frame_waveform(trs.frame(trs.TX if clamped else trs.RX), half_clock)
    one, zero = np.ones(1, np.uint8), np.zeros(1, np.uint8)
    n = len(pf["cs"]) + 2
    lines = {"AD3_SPI_CS": np.concatenate([one, pf["cs"], one]), "AD3_SPI_SCLK": np.concatenate([zero, pf["sclk"], zero]),
             "AD3_SPI_SDI": np.concatenate([zero, pf["sdi"], zero]),
             "AD3_TR_GATE": np.ones(n, np.uint8) if clamped else np.zeros(n, np.uint8)}
    if w1_on:
        lines[hw.W1_HOLD_DIO] = np.ones(n, np.uint8)
    own = {name: (divider, 1) for name in lines}
    cpmg._digital_out(ad3, lines, divider, run_s, api.TRIGSRC_NONE, start=False, own=own)
    release = cpmg.TR_MASK
    chk(dwf.FDwfDigitalIOOutputSet(h, c_uint(hw.DIO_SAFE_VALUE & ~release)), "FDwfDigitalIOOutputSet (release)")
    chk(dwf.FDwfDigitalIOOutputEnableSet(h, c_uint(hw.DIO_MASK & ~release)), "FDwfDigitalIOOutputEnableSet (release)")
    chk(dwf.FDwfDigitalIOConfigure(h), "FDwfDigitalIOConfigure")
    chk(dwf.FDwfDigitalOutConfigure(h, c_int(1)), "FDwfDigitalOutConfigure (RX hold)")


def welch_psd(v: np.ndarray, fs: float, nperseg: int = 16384) -> tuple[np.ndarray, np.ndarray]:
    """One-sided PSD (V^2/Hz) by Welch's method, Hann windows, half overlap."""
    v = np.asarray(v, dtype=np.float64) - np.mean(v)
    nperseg = min(nperseg, len(v))
    w = np.hanning(nperseg)
    step = nperseg // 2
    segs = [v[i:i + nperseg] for i in range(0, len(v) - nperseg + 1, step)]
    acc = np.zeros(nperseg // 2 + 1)
    for s in segs:
        acc += np.abs(np.fft.rfft(s * w)) ** 2
    psd = acc / len(segs) / (fs * (w ** 2).sum())
    psd[1:-1] *= 2
    return np.fft.rfftfreq(nperseg, 1 / fs), psd


def rf_axis(fb: np.ndarray, fs: float, f0_hz: float) -> np.ndarray:
    """The RF frequency each baseband bin stands for in the Nyquist zone that holds f0 (the AFE's
    band-pass picks that zone): zones alternate in direction."""
    k = int(f0_hz // (fs / 2))
    return k * fs / 2 + fb if k % 2 == 0 else (k + 1) * fs / 2 - fb


@dataclass
class NoiseSpectrum:
    fs_hz: float
    f_rf_hz: np.ndarray             # the zone holding f0, increasing
    psd_v2_hz: np.ndarray           # CH1, one-sided
    psd_clamped_v2_hz: np.ndarray | None
    f0_hz: float
    band_hz: float
    density_v_rthz: float           # the median over f0 +- band / 2
    density_clamped_v_rthz: float
    rms_in_band_v: float
    spurs: list[tuple[float, float]]    # (RF Hz, dB above the local floor), largest first
    rx_gain_db: float | None

    @property
    def probe_excess_db(self) -> float:
        """RX over clamped at f0: what the probe adds to the receiver's own noise."""
        if not self.density_clamped_v_rthz:
            return float("nan")
        return 20 * math.log10(self.density_v_rthz / self.density_clamped_v_rthz)

    def describe(self) -> str:
        out = [f"noise spectrum: CH1 at {self.fs_hz / 1e6:.4f} MS/s, the zone {self.f_rf_hz.min() / 1e6:.3f}-"
               f"{self.f_rf_hz.max() / 1e6:.3f} MHz; at f0 = {self.f0_hz / 1e6:.4f} MHz +- {self.band_hz / 2e3:.0f} kHz: "
               f"{self.density_v_rthz * 1e9:.1f} nV/rtHz at CH1 ({self.rms_in_band_v * 1e6:.1f} uV rms in the band)"]
        if self.rx_gain_db is not None:
            vin = self.density_v_rthz / 10 ** (self.rx_gain_db / 20)
            kt = math.sqrt(4 * 1.380649e-23 * 295 * 50) / 2              # a matched 50 ohm source into 50 ohm
            out.append(f"  referred to the receiver's input ({self.rx_gain_db:.1f} dB): {vin * 1e9:.3f} nV/rtHz, "
                       f"{20 * math.log10(vin / kt):.2f} dB over a matched 50 ohm source's {kt * 1e9:.3f} nV/rtHz")
        if self.psd_clamped_v2_hz is not None:
            out.append(f"  RX input clamped: {self.density_clamped_v_rthz * 1e9:.1f} nV/rtHz; the probe adds "
                       f"{self.probe_excess_db:+.2f} dB")
        if self.spurs:
            out.append("  spurs: " + ", ".join(f"{f / 1e6:.4f} MHz +{d:.1f} dB" for f, d in self.spurs[:6]))
        return "\n".join(out)


def _spurs(f: np.ndarray, psd: np.ndarray, threshold_db: float, width: int = 101) -> list[tuple[float, float]]:
    pad = width // 2
    p = np.pad(psd, pad, mode="edge")
    floor = np.array([np.median(p[i:i + width]) for i in range(len(psd))])
    r = 10 * np.log10(psd / floor)
    out = []
    for i in range(1, len(psd) - 1):
        if r[i] > threshold_db and psd[i] >= psd[i - 1] and psd[i] >= psd[i + 1]:
            out.append((float(f[i]), float(r[i])))
    return sorted(out, key=lambda x: -x[1])


def _single_buffers(ad3: Any, n_buffers: int, range_v: float, nperseg: int) -> tuple[float, np.ndarray, np.ndarray]:
    """(fs, f, PSD): CH1 at 125 MS/s, ``n_buffers`` single-mode buffers (the AD3's whole AnalogIn
    buffer each), one PSD per buffer, averaged; the first buffer after configuring is discarded."""
    dwf, h = ad3.dwf, ad3.hdwf
    chk = lambda rc, what: api.check(dwf, rc, what)
    lo, hi = c_int(), c_int()
    chk(dwf.FDwfAnalogInBufferSizeInfo(h, byref(lo), byref(hi)), "FDwfAnalogInBufferSizeInfo")
    n = hi.value
    fs = 125e6
    chk(dwf.FDwfAnalogInReset(h), "FDwfAnalogInReset")
    chk(dwf.FDwfAnalogInChannelEnableSet(h, c_int(0), c_int(1)), "CH1 on")
    chk(dwf.FDwfAnalogInChannelEnableSet(h, c_int(1), c_int(0)), "CH2 off")
    chk(dwf.FDwfAnalogInChannelRangeSet(h, c_int(0), c_double(range_v)), "CH1 range")
    chk(dwf.FDwfAnalogInChannelFilterSet(h, c_int(0), c_int(api.FILTER_DECIMATE)), "CH1 decimate")
    chk(dwf.FDwfAnalogInFrequencySet(h, c_double(fs)), "AnalogIn rate")
    chk(dwf.FDwfAnalogInBufferSizeSet(h, c_int(n)), "AnalogIn buffer")
    chk(dwf.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE)), "AnalogIn single")
    chk(dwf.FDwfAnalogInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_NONE)), "AnalogIn no trigger")
    chk(dwf.FDwfAnalogInConfigure(h, c_int(1), c_int(0)), "AnalogIn configure")
    buf = (c_double * n)()
    sts = c_ubyte()
    acc, f = None, None
    for k in range(n_buffers + 1):
        chk(dwf.FDwfAnalogInConfigure(h, c_int(0), c_int(1)), "AnalogIn start")
        while True:
            chk(dwf.FDwfAnalogInStatus(h, c_int(1), byref(sts)), "FDwfAnalogInStatus")
            if sts.value == api.DWF_STATE_DONE:
                break
        chk(dwf.FDwfAnalogInStatusData(h, c_int(0), buf, c_int(n)), "FDwfAnalogInStatusData")
        if k == 0:
            continue
        f, p = welch_psd(np.frombuffer(buf).copy(), fs, min(nperseg, n))
        acc = p if acc is None else acc + p
    return fs, f, acc / n_buffers


def noise_spectrum(ad3: Any, f0_hz: float = 18.292e6, seconds: float = 0.2, divider: int = 15, band_hz: float = 100e3,
                   range_v: float = 0.5, compare_clamped: bool = True, rx_gain_db: float | None = None,
                   nperseg: int = 16384, spur_db: float = 10.0, direct: bool = False, n_buffers: int = 64) -> NoiseSpectrum:
    """CH1's noise with W1 and W2 off and the switch held in RX (and, with ``compare_clamped``, again
    with the RX input clamped: the receiver's own floor), as PSDs over the Nyquist zone holding f0.

    By default it is recorded as the acquisitions record it (125 / ``divider``, band-pass sampled),
    which counts the noise of every zone the AFE's band-pass lets through.  ``direct`` takes
    ``n_buffers`` single buffers at 125 MS/s instead: f0 in the first zone, nothing folded, the
    spectrum to 62.5 MHz (each buffer is only the AD3's 16 Ki samples, 131 us: 30 kHz bins at the
    default ``nperseg`` of 4096).  Without the AFE (the W1 -> CH1 bench) the two differ by the
    folding."""
    out: dict[bool, tuple[np.ndarray, np.ndarray]] = {}
    fs = None
    for clamped in ([False, True] if compare_clamped else [False]):
        r = rec.Recorder(ad3)
        try:
            ad3.safe_state()                            # W1 and W2 idle at 0 V, GRAD_EN low
            if direct:
                hold_rx(ad3, 2.0 + n_buffers * 5e-3, clamped)
                getattr(ad3, "_sleep", time.sleep)(2e-3)
                fs, fb, p = _single_buffers(ad3, n_buffers, range_v, min(nperseg, 4096))
                out[clamped] = (fb, p)
                continue
            st = r.configure(seconds=seconds, divider=divider, channels=(0,), range_v=range_v)
            hold_rx(ad3, seconds + 0.05, clamped)
            getattr(ad3, "_sleep", time.sleep)(2e-3)    # the frame has gone out and the switch settled
            r.start(st)
            r.wait()
            v = r.raw(0)
        finally:
            ad3.safe_state()
        fs = st.fs_hz
        out[clamped] = welch_psd(v, fs, nperseg)
    fb, psd = out[False]
    f_rf = rf_axis(fb, fs, f0_hz)
    order = np.argsort(f_rf)
    f_rf, psd = f_rf[order], psd[order]
    band = np.abs(f_rf - f0_hz) <= band_hz / 2
    dens = math.sqrt(float(np.median(psd[band]))) if band.any() else float("nan")
    rms = math.sqrt(float(np.sum(psd[band]) * (f_rf[1] - f_rf[0]))) if band.any() else float("nan")
    psd_c, dens_c = None, 0.0
    if True in out:
        psd_c = out[True][1][order]
        dens_c = math.sqrt(float(np.median(psd_c[band])))
    return NoiseSpectrum(fs, f_rf, psd, psd_c, f0_hz, band_hz, dens, dens_c, rms, _spurs(f_rf, psd, spur_db), rx_gain_db)


# ------------------------------------------------------------------ 3. nutation
MODES = ("amplitude", "excite", "length")


@dataclass
class Nutation:
    mode: str
    values: np.ndarray              # W1 V (amplitude), the 90's gate value (excite), or t90 s (length)
    amplitude_v: np.ndarray         # signed, on the strongest point's phase
    amplitude_err_v: np.ndarray
    x90: float                      # the value that makes a 90 (the first maximum of A sin(pi x / (2 x90)))
    x90_err: float
    a_v: float
    points: list[cpmg.CPMGResult] = field(repr=False)

    def describe(self) -> str:
        unit = {"amplitude": "V", "excite": "(gate)", "length": "s"}[self.mode]
        v = f"{self.x90 * 1e6:.3f} us +- {self.x90_err * 1e6:.3f}" if self.mode == "length" else f"{self.x90:.4f} +- {self.x90_err:.4f} {unit}"
        return (f"nutation ({self.mode}): {len(self.values)} points, {self.values.min():.4g} to {self.values.max():.4g} {unit}\n"
                f"a 90 at {v}; A = {self.a_v * 1e3:.3f} mV (fit: A sin(pi x / (2 x90)))")


def _sine_fit(x: np.ndarray, y: np.ndarray, sigma: np.ndarray) -> tuple[float, float, float]:
    """(x90, its error, A) for y = A sin(pi x / (2 x90)): x90 by a grid then golden search, A linear."""
    w = 1 / np.maximum(sigma, 1e-15) ** 2

    def chi(x90: float) -> tuple[float, float]:
        s = np.sin(np.pi * x / (2 * x90))
        a = float((w * s * y).sum() / max((w * s * s).sum(), 1e-300))
        return float((w * (y - a * s) ** 2).sum()), a

    grid = np.linspace(x.max() / 8, 4 * x.max(), 400)
    vals = [chi(g)[0] for g in grid]
    i = int(np.argmin(vals))
    lo, hi = grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]
    g = (math.sqrt(5) - 1) / 2
    for _ in range(80):
        a1, b1 = hi - g * (hi - lo), lo + g * (hi - lo)
        if chi(a1)[0] < chi(b1)[0]:
            hi = b1
        else:
            lo = a1
    x90 = 0.5 * (lo + hi)
    c0, a = chi(x90)
    h = 1e-4 * x90
    curv = (chi(x90 + h)[0] - 2 * c0 + chi(x90 - h)[0]) / h ** 2      # d2 chi2 / d x90^2 (A refit: profile)
    err = math.sqrt(2 / curv) if curv > 0 else float("nan")
    return x90, err, a


def nutation(ad3: Any, params: cpmg.CPMGParams, values: list[float], mode: str = "amplitude", n_sum: int = 10,
             synthetic_x90: float | None = None,
             progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> Nutation:
    """A CPMG at each value and the first echoes against it.

    ``amplitude`` (the default and the cleanest): W1's peak drive, every pulse scaled together, set
    by W1's output amplitude, which is linear (the AM gate is not, near 0).  ``excite``: the 90's
    gate value alone, the 180s left as they are (a 180 slightly off still refocuses a CPMG's y
    component), so the signal follows sin of the 90's flip angle.  ``length``: t90, with t180 = 2 t90.
    Every point is measured with the strongest point's matched-filter template on its phase, so the
    points past 180 degrees come out negative.  ``synthetic_x90`` (W1 -> CH1 bench only): the
    synthetic echoes follow sin(pi x / (2 x90)); they replay the carrier's 90 slot, so they also
    carry its drive, gate value or length, which is divided out."""
    if mode not in MODES:
        raise cpmg.SequenceError([f"mode {mode!r} is not one of {MODES}"])
    xs = np.asarray(values, float)
    runs = []
    for x in xs:
        if mode == "amplitude":
            p = replace(params, tx_amplitude_v=x)
        elif mode == "excite":
            p = replace(params, a90=x)
        else:
            p = replace(params, t90_s=x, t180_s=2 * x)
        if synthetic_x90 is not None:
            s = math.sin(math.pi * x / (2 * synthetic_x90))
            s *= xs.min() / x                               # the echoes replay the 90 slot: its drive, gate or length too
            p = replace(p, synthetic_scale=s)
        runs.append(p)
    first = int(np.argmin(np.abs(xs - (synthetic_x90 if synthetic_x90 else xs[len(xs) // 2]))))
    results: dict[int, cpmg.CPMGResult] = {}
    template = None
    for k in [first] + [i for i in range(len(xs)) if i != first]:
        results[k] = cpmg.run_cpmg(ad3, runs[k], template=template)
        if template is None:
            template = results[k].template
        if progress is not None:
            progress(k, results[k])
    pts = [results[k] for k in range(len(xs))]
    phi = pts[first].phase_deg
    amp = np.array([_first_echoes(r, n_sum, phi)[0] for r in pts])
    err = np.array([_first_echoes(r, n_sum, phi)[1] for r in pts])
    x90, x90e, a = _sine_fit(xs, amp, err)
    return Nutation(mode, xs, amp, err, x90, x90e, a, pts)


# ------------------------------------------------------------------ 4. S11 through a fixture
def w1_sine(ad3: Any, f_hz: float, amplitude_v: float) -> None:
    """W1 a continuous sine, started now."""
    dwf, h, ch = ad3.dwf, ad3.hdwf, c_int(hw.W1)
    car = c_int(api.ANALOG_OUT_NODE_CARRIER)
    chk = lambda rc, what: api.check(dwf, rc, what)
    chk(dwf.FDwfAnalogOutReset(h, ch), "FDwfAnalogOutReset(W1)")
    chk(dwf.FDwfAnalogOutNodeEnableSet(h, ch, car, c_int(1)), "W1 enable")
    chk(dwf.FDwfAnalogOutNodeFunctionSet(h, ch, car, c_ubyte(api.FUNC_SINE)), "W1 sine")
    chk(dwf.FDwfAnalogOutNodeFrequencySet(h, ch, car, c_double(f_hz)), "W1 frequency")
    chk(dwf.FDwfAnalogOutNodeAmplitudeSet(h, ch, car, c_double(amplitude_v)), "W1 amplitude")
    chk(dwf.FDwfAnalogOutNodeOffsetSet(h, ch, car, c_double(0.0)), "W1 offset")
    chk(dwf.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "W1 idle")
    chk(dwf.FDwfAnalogOutRunSet(h, ch, c_double(0.0)), "W1 run (continuous)")
    chk(dwf.FDwfAnalogOutTriggerSourceSet(h, ch, c_ubyte(api.TRIGSRC_NONE)), "W1 trigger")
    chk(dwf.FDwfAnalogOutConfigure(h, ch, c_int(1)), "FDwfAnalogOutConfigure(W1)")


def lockin_dividers(f_hz: float, dividers: range = range(22, 64), margin: float = 0.08) -> list[int]:
    """The dividers (two channels in record mode: >= 22) whose rate puts f's alias at least
    ``margin`` of the rate from DC and from Nyquist, nearest to 22 first."""
    out = []
    for d in dividers:
        fa = (f_hz * d / 125e6) % 1.0
        if min(fa, 1 - fa) > margin and abs(fa - 0.5) > margin:
            out.append(d)
    if not out:
        raise rec.RecordError(f"no divider in {dividers.start}..{dividers.stop - 1} keeps {f_hz / 1e6:.3f} MHz off DC and Nyquist")
    return out


def lockin_divider(f_hz: float, dividers: range = range(22, 64), margin: float = 0.08) -> int:
    return lockin_dividers(f_hz, dividers, margin)[0]


def _phasor(v: np.ndarray, f_hz: float, fs: float) -> complex:
    """The complex amplitude of the tone at f in v (sample index from 0), Hann-windowed."""
    n = np.arange(len(v))
    w = np.hanning(len(v))
    return complex(2 * np.sum(w * v * np.exp(-2j * np.pi * f_hz * n / fs)) / w.sum())


@dataclass
class LockinSweep:
    freqs_hz: np.ndarray
    ratio: np.ndarray               # meas / ref, complex
    ref_v: np.ndarray               # |ref|
    meas_channel: int
    ref_channel: int

    def describe(self) -> str:
        return (f"lock-in: {len(self.freqs_hz)} points {self.freqs_hz.min() / 1e6:.3f}-{self.freqs_hz.max() / 1e6:.3f} MHz, "
                f"|m| {np.abs(self.ratio).min():.4f}-{np.abs(self.ratio).max():.4f}, ref {self.ref_v.mean() * 1e3:.1f} mV")


def lockin_sweep(ad3: Any, freqs_hz: list[float], amplitude_v: float = 0.2, meas_channel: int = 0,
                 ref_channel: int | None = None, dwell_s: float = 0.5e-3, range_v: float = 2.0,
                 settle_s: float = 1e-3, n_avg: int = 1, retries: int = 3) -> LockinSweep:
    """W1 a sine at each frequency; the complex ratio of ``meas_channel`` to ``ref_channel`` (default:
    W1's on-device loopback), sampled together, so W1's phase and the record's start cancel.

    Each record stays short (``dwell_s``): two channels at 125/22 fill buffer configuration 0's
    AnalogIn buffer in 2.9 ms, and a 5 ms record came back with 4,090 corrupted samples (bench).
    For more averaging, ``n_avg`` records per frequency, combined as sum(b a*) / sum(|a|^2); a record
    whose stream is not whole is taken again, up to ``retries`` times."""
    fmax = 125e6 / 4
    if max(freqs_hz) >= fmax:
        raise rec.RecordError(f"{max(freqs_hz) / 1e6:.2f} MHz is at or above W1's f_sys / 4 = {fmax / 1e6:.2f} MHz "
                              "(its loopback read 0 at 31.5-40 MHz on the bench, as the CPMG validator expects)")
    if ref_channel is None:
        ref_channel = rec.w1_loopback_channel(ad3.dwf, ad3.hdwf)
    chans = tuple(sorted({meas_channel, ref_channel}))
    sleep = getattr(ad3, "_sleep", time.sleep)
    ratios, refs = [], []
    try:
        # a warm-up point, thrown away: the first record after opening the device read 0.05 where every
        # later one read 0.60 (bench AD3, 2026-10-20), as AnalogIn's first buffer after a set-up is stale
        for k, f in enumerate([freqs_hz[0]] + list(freqs_hz)):
            w1_sine(ad3, f, amplitude_v)
            sleep(settle_s)
            num, den, amp = 0j, 0.0, 0.0
            divs = lockin_dividers(f)
            for _ in range(n_avg if k else 1):
                for attempt in range(retries + 1):
                    r = rec.Recorder(ad3)
                    st = r.configure(seconds=dwell_s, divider=divs[min(attempt, len(divs) - 1)], channels=chans,
                                     range_v=range_v)
                    r.start(st)
                    try:
                        r.wait()
                    except rec.StreamError:
                        if attempt == retries:
                            raise
                        continue
                    a = _phasor(r.raw(ref_channel), f, st.fs_hz)
                    # a reference far from W1's set amplitude is not trusted: taken again at the next divider
                    # (above f_sys / 4 the loopback read 0 at some dividers and not others, bench AD3)
                    if ref_channel != rec.w1_loopback_channel(ad3.dwf, ad3.hdwf) or abs(a) > 0.5 * amplitude_v:
                        break
                    if attempt == retries:
                        raise rec.RecordError(f"W1's loopback reads {abs(a) * 1e3:.2f} mV at {f / 1e6:.3f} MHz for "
                                              f"{amplitude_v * 1e3:.1f} mV set, at every divider tried")
                b = _phasor(r.raw(meas_channel), f, st.fs_hz)
                num += b * a.conjugate()
                den += abs(a) ** 2
                amp += abs(a)
            if k:
                ratios.append(num / den)
                refs.append(amp / n_avg)
    finally:
        ad3.safe_state()
    return LockinSweep(np.asarray(freqs_hz, float), np.array(ratios), np.array(refs), meas_channel, ref_channel)


@dataclass
class OSLCal:
    """The one-port error terms at each frequency, from open, short and load at the port:
    m = e00 + e10e01 G / (1 - e11 G)."""
    freqs_hz: np.ndarray
    e00: np.ndarray
    e11: np.ndarray
    e10e01: np.ndarray

    @staticmethod
    def from_standards(freqs_hz: np.ndarray, m_open: np.ndarray, m_short: np.ndarray, m_load: np.ndarray) -> "OSLCal":
        e00 = np.asarray(m_load, complex)
        mo, ms = np.asarray(m_open, complex) - e00, np.asarray(m_short, complex) - e00
        e11 = (mo + ms) / (mo - ms)
        t = mo * (1 - e11)
        return OSLCal(np.asarray(freqs_hz, float), e00, e11, t)

    @staticmethod
    def from_loads(freqs_hz: np.ndarray, measured: list[np.ndarray], loads: list[Any], z0_ohm: float = 50.0) -> "OSLCal":
        """The three error terms from three or more known loads (``load_gamma``: "open", "short", an
        impedance in ohm, or a function of frequency giving one), least squares at each frequency on
        m = e00 + (G m) e11 - G (e00 e11 - e10e01), which is linear in the three unknowns."""
        f = np.asarray(freqs_hz, float)
        if len(measured) != len(loads) or len(loads) < 3:
            raise ValueError("at least three known loads, each with its measurement")
        g = np.array([load_gamma(ld, f, z0_ohm) for ld in loads])               # (k, nf)
        m = np.array([np.asarray(x, complex) for x in measured])
        e00, e11, ee = (np.empty(len(f), complex) for _ in range(3))
        for i in range(len(f)):
            a = np.stack([np.ones(len(loads)), g[:, i] * m[:, i], -g[:, i]], axis=1)
            x, *_ = np.linalg.lstsq(a, m[:, i], rcond=None)
            e00[i], e11[i] = x[0], x[1]
            ee[i] = x[0] * x[1] - x[2]
        return OSLCal(f, e00, e11, ee)

    def correct(self, m: np.ndarray) -> np.ndarray:
        d = np.asarray(m, complex) - self.e00
        return d / (self.e10e01 + self.e11 * d)

    def save(self, path: str) -> None:
        np.savez(path, freqs_hz=self.freqs_hz, e00=self.e00, e11=self.e11, e10e01=self.e10e01)

    @staticmethod
    def load(path: str) -> "OSLCal":
        z = np.load(path)
        return OSLCal(z["freqs_hz"], z["e00"], z["e11"], z["e10e01"])


@dataclass
class S11Sweep:
    freqs_hz: np.ndarray
    s11: np.ndarray
    z0_ohm: float
    f0_hz: float
    calibrated: bool

    @property
    def s11_db(self) -> np.ndarray:
        return 20 * np.log10(np.maximum(np.abs(self.s11), 1e-12))

    @property
    def z_ohm(self) -> np.ndarray:
        return self.z0_ohm * (1 + self.s11) / (1 - self.s11)

    @property
    def f_min_hz(self) -> float:
        return float(self.freqs_hz[int(np.argmin(np.abs(self.s11)))])

    def at(self, f_hz: float) -> complex:
        return complex(np.interp(f_hz, self.freqs_hz, self.s11.real) + 1j * np.interp(f_hz, self.freqs_hz, self.s11.imag))

    def describe(self) -> str:
        g = self.at(self.f0_hz)
        z = self.z0_ohm * (1 + g) / (1 - g)
        i = int(np.argmin(np.abs(self.s11)))
        hint = ""
        if abs(self.f_min_hz - self.f0_hz) > 2 * (self.freqs_hz[1] - self.freqs_hz[0]):
            hint = ("; the match sits above f0: add tuning capacitance (C1's trimmer up)" if self.f_min_hz > self.f0_hz
                    else "; the match sits below f0: take tuning capacitance off (C1's trimmer down)")
        return (f"S11{'' if self.calibrated else ' (UNCALIBRATED)'}: best {self.s11_db[i]:.1f} dB at {self.f_min_hz / 1e6:.4f} MHz; "
                f"at f0 = {self.f0_hz / 1e6:.4f} MHz {20 * math.log10(max(abs(g), 1e-12)):.1f} dB, Z = {z.real:.1f} "
                f"{'+' if z.imag >= 0 else '-'} j{abs(z.imag):.1f} ohm{hint}")


def s11_sweep(ad3: Any, freqs_hz: list[float], cal: OSLCal | None, f0_hz: float = 18.292e6, z0_ohm: float = 50.0,
              **lockin: Any) -> S11Sweep:
    """The port's reflection through the fixture, corrected by ``cal`` (measured at the same
    frequencies).  Without a calibration the raw ratio is returned, labelled as such."""
    sw = lockin_sweep(ad3, freqs_hz, **lockin)
    if cal is not None and (len(cal.freqs_hz) != len(sw.freqs_hz) or not np.allclose(cal.freqs_hz, sw.freqs_hz)):
        raise ValueError("the calibration was measured at other frequencies")
    s = cal.correct(sw.ratio) if cal is not None else sw.ratio
    return S11Sweep(sw.freqs_hz, s, z0_ohm, f0_hz, cal is not None)


def load_gamma(load: Any, freqs_hz: np.ndarray, z0_ohm: float = 50.0) -> np.ndarray:
    """A known load's reflection: "open" (+1), "short" (-1), an impedance in ohm (a number), or a
    function of frequency (Hz) giving the impedance."""
    f = np.asarray(freqs_hz, float)
    if isinstance(load, str):
        if load == "open":
            return np.ones(len(f), complex)
        if load == "short":
            return -np.ones(len(f), complex)
        raise ValueError(f"load {load!r}: 'open', 'short', ohms or a function of frequency")
    z = np.asarray(load(f) if callable(load) else np.full(len(f), complex(load)), complex)
    return (z - z0_ohm) / (z + z0_ohm)


def divider_impedance(m: np.ndarray, m_open: np.ndarray, rs_ohm: float = 50.0) -> np.ndarray:
    """A first estimate with no calibration but the feedthrough: the T read against its reading with
    nothing on it, the source taken as an ideal ``rs_ohm`` (W1's 50 ohm output), so
    m / m_open = Z / (Z + Rs).  The cable and CH1's capacitance are not removed: use the known loads."""
    r = np.asarray(m, complex) / np.asarray(m_open, complex)
    return rs_ohm * r / (1 - r)


def tuning_sweep(ad3: Any, freqs_hz: list[float], cal: OSLCal | None = None, f0_hz: float = 18.292e6,
                 z0_ohm: float = 50.0, amplitude_v: float = 0.1, hold: bool = True, **lockin: Any) -> S11Sweep:
    """The probe's reflection at ``J_RX`` through the students' T (see the module docstring): the
    switch held in RX and TR_GATE low (``hold``) for the whole sweep, W1 small, each point CH1
    against W1's loopback, corrected by ``cal`` (from ``OSLCal.from_loads`` at the same
    frequencies).  Without ``cal`` the raw ratio comes back, labelled uncalibrated."""
    if hold:
        hold_rx(ad3, 2.0 + 0.02 * len(freqs_hz), w1_on=True)         # released by the sweep's closing safe state
        getattr(ad3, "_sleep", time.sleep)(2e-3)
    return s11_sweep(ad3, freqs_hz, cal, f0_hz, z0_ohm, amplitude_v=amplitude_v, **lockin)


def measure_load(ad3: Any, freqs_hz: list[float], amplitude_v: float = 0.1, **lockin: Any) -> np.ndarray:
    """One known load's raw ratio, for ``OSLCal.from_loads`` (put the load where the probe goes)."""
    return lockin_sweep(ad3, freqs_hz, amplitude_v=amplitude_v, **lockin).ratio


def probe_s11(freqs_hz: np.ndarray, l_h: float = 330e-9, q: float = 50.0, c1_f: float = 208e-12, c2_f: float = 47e-12,
              z0_ohm: float = 50.0) -> np.ndarray:
    """The rev-3 probe's S11 at the 50 ohm port as a model: the coil (L, Q) with C1 across it, a C2
    in series in each leg (balanced, 100 ohm), then the 1:2 balun to 50 ohm (RF doc sections 7.4, 8)."""
    w = 2 * np.pi * np.asarray(freqs_hz, float)
    zl = 1j * w * l_h + w * l_h / q
    ztank = 1 / (1 / zl + 1j * w * c1_f)
    zbal = ztank + 2 / (1j * w * c2_f)
    z = zbal / 2
    return (z - z0_ohm) / (z + z0_ohm)


# ------------------------------------------------------------------ 5. the receiver
@dataclass
class ReceiverTF:
    """The receiver's S21: CH1 (behind its 50 ohm feed-through) per volt at the RX input when a
    matched 50 ohm source drives it, from W1 into the AFE's RX input against a through (the AFE
    replaced by a barrel: the same attenuator and cables straight into CH1's feed-through).  The
    LTspice design figure is per volt of the source's EMF: S21 + 6.02 dB."""
    freqs_hz: np.ndarray
    s21: np.ndarray
    f0_hz: float
    calibrated: bool

    @property
    def gain_db(self) -> np.ndarray:
        return 20 * np.log10(np.maximum(np.abs(self.s21), 1e-15))

    def gain_at_db(self, f_hz: float) -> float:
        return float(np.interp(f_hz, self.freqs_hz, self.gain_db))

    @property
    def peak(self) -> tuple[float, float]:
        i = int(np.argmax(self.gain_db))
        return float(self.freqs_hz[i]), float(self.gain_db[i])

    @property
    def band_3db_hz(self) -> tuple[float, float]:
        """The -3 dB edges around the peak, interpolated (nan where the sweep does not reach one)."""
        g, f = self.gain_db, self.freqs_hz
        i = int(np.argmax(g))
        lvl = g[i] - 3.0
        lo = hi = float("nan")
        for k in range(i, 0, -1):
            if g[k - 1] < lvl <= g[k]:
                lo = float(np.interp(lvl, [g[k - 1], g[k]], [f[k - 1], f[k]]))
                break
        for k in range(i, len(g) - 1):
            if g[k + 1] < lvl <= g[k]:
                hi = float(np.interp(lvl, [g[k + 1], g[k]], [f[k + 1], f[k]]))
                break
        return lo, hi

    def group_delay_s(self, f_hz: float) -> float:
        ph = np.unwrap(np.angle(self.s21))
        gd = -np.gradient(ph, 2 * np.pi * self.freqs_hz)
        return float(np.interp(f_hz, self.freqs_hz, gd))

    def check(self, expected_s21_db: float, tol_db: float = 1.5) -> str:
        """The gain at f0 against what this receiver should have: about +6 dB means CH1 has no 50 ohm
        feed-through (the back-terminated output then sees an open: the scope reads double)."""
        d = self.gain_at_db(self.f0_hz) - expected_s21_db
        if abs(d) <= tol_db:
            return f"ok: S21 at f0 is {d:+.2f} dB from the expected {expected_s21_db:.2f} dB"
        if abs(d - 6.02) <= tol_db:
            return (f"CH1 reads {d:+.2f} dB high: its 50 ohm feed-through is missing (the AFE's output is "
                    "back-terminated, so an unterminated scope input reads double)")
        return f"S21 at f0 is {d:+.2f} dB from the expected {expected_s21_db:.2f} dB: look at the receiver and its cables"

    def describe(self) -> str:
        fp, gp = self.peak
        lo, hi = self.band_3db_hz
        g0 = self.gain_at_db(self.f0_hz)
        return (f"receiver S21{'' if self.calibrated else ' (no through: includes the attenuator and cables)'}: "
                f"{g0:.2f} dB at f0 = {self.f0_hz / 1e6:.4f} MHz ({g0 + 6.02:.2f} dB from the source's EMF, the "
                f"LTspice convention); peak {gp:.2f} dB at {fp / 1e6:.3f} MHz; -3 dB band {lo / 1e6:.2f}-{hi / 1e6:.2f} MHz; "
                f"group delay at f0 {self.group_delay_s(self.f0_hz) * 1e9:.1f} ns")


def receiver_tf(ad3: Any, freqs_hz: list[float], through: np.ndarray | None, f0_hz: float = 18.292e6,
                amplitude_v: float = 0.3, **lockin: Any) -> ReceiverTF:
    """The receiver's S21 (``ReceiverTF``).  ``through``: ``measure_load``'s ratio at the same
    frequencies and amplitude with the AFE replaced by a barrel.  Drive it through an attenuator
    (40 dB for ~50 dB of receiver gain) so CH1 stays well inside its range."""
    m = lockin_sweep(ad3, freqs_hz, amplitude_v=amplitude_v, **lockin).ratio
    return ReceiverTF(np.asarray(freqs_hz, float), m / through if through is not None else m, f0_hz, through is not None)


def _compression_point(level_v: np.ndarray, gain_db: np.ndarray, drop_db: float = 1.0) -> float:
    """The input level at which the gain has fallen ``drop_db`` below its small-signal value (the
    mean of the lowest three levels), interpolated; nan if it never does."""
    o = np.argsort(level_v)
    x, g = np.asarray(level_v, float)[o], np.asarray(gain_db, float)[o]
    ref = float(np.mean(g[:3]))
    for k in range(1, len(g)):
        if g[k] <= ref - drop_db < g[k - 1]:
            return float(np.interp(ref - drop_db, [g[k], g[k - 1]], [x[k], x[k - 1]]))
    return float("nan")


@dataclass
class Compression:
    f_hz: float
    input_v: np.ndarray             # peak at the RX input
    output_v: np.ndarray            # peak at CH1
    gain_db: np.ndarray
    p1db_input_v: float

    def describe(self) -> str:
        return (f"compression at {self.f_hz / 1e6:.3f} MHz: small-signal {np.mean(np.sort(self.gain_db)[::-1][:3]):.2f} dB; "
                f"1 dB down at {self.p1db_input_v * 1e3:.3f} mV pk in" if self.p1db_input_v == self.p1db_input_v
                else f"compression at {self.f_hz / 1e6:.3f} MHz: within 1 dB up to {self.input_v.max() * 1e3:.3f} mV pk in "
                     f"({self.output_v.max():.3f} V pk at CH1)")


def receiver_compression(ad3: Any, f_hz: float, amplitudes_v: list[float], through_ratio: complex,
                         **lockin: Any) -> Compression:
    """The gain at one frequency against the drive: W1's amplitude stepped, each step against the
    through's ratio there (the attenuator is linear), up to where the receiver or CH1 clips."""
    ins, outs, gains = [], [], []
    for a in amplitudes_v:
        sw = lockin_sweep(ad3, [f_hz], amplitude_v=a, **lockin)
        g = sw.ratio[0] / through_ratio
        ins.append(a * abs(through_ratio))
        outs.append(a * abs(sw.ratio[0]))
        gains.append(20 * math.log10(max(abs(g), 1e-15)))
    x, gd = np.array(ins), np.array(gains)
    return Compression(f_hz, x, np.array(outs), gd, _compression_point(x, gd))


def noise_figure(noise: "NoiseSpectrum", tf: ReceiverTF, temperature_k: float = 295.0) -> dict:
    """The receiver's noise figure at f0 with a matched 50 ohm source on its input (a terminator, or
    a tuned probe): CH1's noise density referred to the input by S21, against a matched 50 ohm
    source's sqrt(k T 50) at the input node."""
    g = 10 ** (tf.gain_at_db(noise.f0_hz) / 20)
    vin = noise.density_v_rthz / g
    kt = math.sqrt(1.380649e-23 * temperature_k * 50.0)
    return {"input_referred_v_rthz": vin, "matched_source_v_rthz": kt, "nf_db": 20 * math.log10(vin / kt),
            "s21_db": tf.gain_at_db(noise.f0_hz)}


# ------------------------------------------------------------------ 6. f0 drift
@dataclass
class F0Track:
    t_s: np.ndarray
    f0_hz: np.ndarray               # the estimate after each step
    amplitude_v: np.ndarray         # at the centre point
    drift_hz_per_s: float           # fitted over the second half of the updates (the first may still be converging)
    drift_k_per_s: float            # the magnet's NdFeB temperature coefficient, about -0.12 %/K

    def describe(self) -> str:
        return (f"f0 tracked {len(self.t_s)} times over {self.t_s[-1] - self.t_s[0]:.1f} s: {self.f0_hz[0] / 1e6:.5f} -> "
                f"{self.f0_hz[-1] / 1e6:.5f} MHz, drift {self.drift_hz_per_s:+.1f} Hz/s "
                f"({self.drift_k_per_s * 1e3:+.2f} mK/s of magnet temperature at -0.12 %/K)")


def track_f0(ad3: Any, params: cpmg.CPMGParams, f_start_hz: float, step_hz: float, n_updates: int = 10,
             interval_s: float = 0.0, n_sum: int = 10, synthetic_line: SyntheticLine | None = None,
             progress: Callable[[int, float], Any] | None = None, clock: Callable[[], float] | None = None) -> F0Track:
    """Follow f0: at each update the first echoes at f - step, f and f + step (each f_TX landed by
    ``period_for``), the vertex of a parabola through their logarithms (a Gaussian line's), the move
    limited to one step.  ``step_hz`` about half the line's FWHM.  ``synthetic_line`` (bench only)
    may drift (``drift_hz_per_s``), timed on ``clock`` (default: the host's, or the mock's virtual
    one, which runs at a rate set by its reader thread's polls: the tests pass their own)."""
    limits = cpmg.read_limits(ad3)
    nominal = cpmg.compile_cpmg(params, limits)
    clock = clock or getattr(ad3.dwf, "host_time", time.perf_counter)
    sleep = getattr(ad3, "_sleep", time.sleep)
    t0 = clock()
    f = f_start_hz
    ts, fs_, amps = [], [], []
    for k in range(n_updates):
        a = []
        for df in (-step_hz, 0.0, step_hz):
            te, ftx = period_for(f + df, nominal, limits)
            p = replace(params, f0_hz=f + df, echo_spacing_s=te, do_divider=nominal.tr.divider)
            if synthetic_line is not None:
                p = replace(p, synthetic_scale=synthetic_line.scale(ftx, clock() - t0))
            a.append(max(_first_echoes(cpmg.run_cpmg(ad3, p), n_sum)[0], 1e-12))
        lm, l0, lp = (math.log(x) for x in a)
        den = 2 * (2 * l0 - lm - lp)
        shift = step_hz * (lp - lm) / den if den > 0 else (step_hz if lp > lm else -step_hz)
        f += float(np.clip(shift, -step_hz, step_hz))
        ts.append(clock() - t0)
        fs_.append(f)
        amps.append(a[1])
        if progress is not None:
            progress(k, f)
        if interval_s:
            sleep(interval_s)
    t, fa = np.array(ts), np.array(fs_)
    h = len(t) // 2                                     # the drift from the second half, once it has caught up
    rate = float(np.polyfit(t[h:], fa[h:], 1)[0]) if len(t) - h > 1 else 0.0
    return F0Track(t, fa, np.array(amps), rate, rate / (-0.0012 * f_start_hz))


# ------------------------------------------------------------------ 7. Hahn echo
@dataclass
class HahnDecay:
    echo_time_s: np.ndarray         # 2 tau1, the 90 to the echo
    amplitude_v: np.ndarray
    amplitude_err_v: np.ndarray
    t2_s: float
    t2_err_s: float
    a_v: float
    points: list[cpmg.CPMGResult] = field(repr=False)

    def describe(self) -> str:
        return (f"Hahn echo: {len(self.echo_time_s)} delays, echo at {self.echo_time_s.min() * 1e3:.2f}-"
                f"{self.echo_time_s.max() * 1e3:.1f} ms; T2 (Hahn) {self.t2_s * 1e3:.3f} +- {self.t2_err_s * 1e3:.3f} ms, "
                f"A {self.a_v * 1e3:.3f} mV")


def hahn_decay(ad3: Any, params: cpmg.CPMGParams, hahn_periods: list[int], n_echoes: int = 4,
               progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> HahnDecay:
    """A Hahn echo (90, tau1, 180, tau1) at each delay m (tau1 = (m + 1/2) tE: the 180 in period m),
    its amplitude against the echo time 2 tau1, and an exponential T2.  Each run carries a few more
    CPMG echoes (the validator's fit wants them); only the first, the Hahn echo, is used.  The
    shortest delay is measured first and its template used for the rest.  Unlike the CPMG T2 this
    decay includes diffusion through the magnet's background gradient."""
    ms = list(hahn_periods)
    first = int(np.argmin(ms))
    order = [first] + [k for k in range(len(ms)) if k != first]
    results: dict[int, cpmg.CPMGResult] = {}
    template = None
    for k in order:
        results[k] = cpmg.run_cpmg(ad3, replace(params, hahn_periods=ms[k], n_echoes=n_echoes), template=template)
        if template is None:
            template = results[k].template
        if progress is not None:
            progress(k, results[k])
    pts = [results[k] for k in range(len(ms))]
    phi = pts[first].phase_deg
    t = np.array([r.echo_times_s[0] for r in pts])
    a = np.array([_first_echoes(r, 1, phi)[0] for r in pts])
    e = np.array([_first_echoes(r, 1, phi)[1] for r in pts])
    fit = fit_exponential(t, a, sigma=e if np.all(e > 0) else None)
    return HahnDecay(t, a, e, fit.t_s, fit.t_err_s, fit.amplitude, pts)


# ------------------------------------------------------------------ pictures
def plot(result: Any, path: str, title: str = "") -> None:
    """A quick figure of any of the four results (needs matplotlib)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if isinstance(result, ReceiverTF):
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4.2), dpi=120)
        a1.plot(result.freqs_hz / 1e6, result.gain_db)
        a1.axvline(result.f0_hz / 1e6, color="r", ls=":", lw=1)
        a1.set_xlabel("f (MHz)")
        a1.set_ylabel("S21 (dB)")
        a1.grid(alpha=0.3)
        a2.plot(result.freqs_hz / 1e6, np.degrees(np.unwrap(np.angle(result.s21))))
        a2.set_xlabel("f (MHz)")
        a2.set_ylabel("phase (deg)")
        a2.grid(alpha=0.3)
        fig.suptitle(title, fontsize=10)
        fig.tight_layout()
        fig.savefig(path)
        plt.close(fig)
        return
    if isinstance(result, S11Sweep):
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4.2), dpi=120)
        a1.plot(result.freqs_hz / 1e6, result.s11_db)
        a1.axvline(result.f0_hz / 1e6, color="r", ls=":", lw=1)
        a1.set_xlabel("f (MHz)")
        a1.set_ylabel("|S11| (dB)")
        a1.grid(alpha=0.3)
        t = np.linspace(0, 2 * np.pi, 200)
        a2.plot(np.cos(t), np.sin(t), "k", lw=0.6)
        a2.plot(result.s11.real, result.s11.imag)
        g = result.at(result.f0_hz)
        a2.plot(g.real, g.imag, "ro", ms=4)
        a2.set_aspect("equal")
        a2.set_xlim(-1.05, 1.05)
        a2.set_ylim(-1.05, 1.05)
        a2.set_title("reflection plane", fontsize=9)
    else:
        fig, a1 = plt.subplots(figsize=(6.4, 4.2), dpi=120)
        if isinstance(result, FrequencySweep):
            o = np.argsort(result.f_tx_hz)
            a1.errorbar(result.f_tx_hz[o] / 1e6, result.amplitude_v[o] * 1e3, result.amplitude_err_v[o] * 1e3, fmt="o-", ms=3)
            a1.axvline(result.f0_hz / 1e6, color="r", ls=":", lw=1)
            a1.set_xlabel("f_TX (MHz)")
            a1.set_ylabel("first echoes (mV)")
        elif isinstance(result, Nutation):
            scale = 1e6 if result.mode == "length" else 1.0
            a1.errorbar(result.values * scale, result.amplitude_v * 1e3, result.amplitude_err_v * 1e3, fmt="o", ms=3)
            xx = np.linspace(result.values.min(), result.values.max(), 300)
            a1.plot(xx * scale, result.a_v * np.sin(np.pi * xx / (2 * result.x90)) * 1e3, "-", lw=1)
            a1.axvline(result.x90 * scale, color="r", ls=":", lw=1)
            a1.axhline(0, color="k", lw=0.5)
            a1.set_xlabel({"amplitude": "W1 drive (V)", "excite": "90 gate value", "length": "t90 (us)"}[result.mode])
            a1.set_ylabel("first echoes (mV)")
        elif isinstance(result, F0Track):
            a1.plot(result.t_s, result.f0_hz / 1e6, "o-", ms=3)
            a1.set_xlabel("t (s)")
            a1.set_ylabel("f0 (MHz)")
        elif isinstance(result, HahnDecay):
            a1.errorbar(result.echo_time_s * 1e3, result.amplitude_v * 1e3, result.amplitude_err_v * 1e3, fmt="o", ms=3)
            tt = np.linspace(0, result.echo_time_s.max(), 200)
            a1.plot(tt * 1e3, result.a_v * np.exp(-tt / result.t2_s) * 1e3, "-", lw=1)
            a1.set_xlabel("echo time 2 tau1 (ms)")
            a1.set_ylabel("Hahn echo (mV)")
        elif isinstance(result, NoiseSpectrum):
            a1.semilogy(result.f_rf_hz / 1e6, np.sqrt(result.psd_v2_hz) * 1e9, lw=0.6, label="RX")
            if result.psd_clamped_v2_hz is not None:
                a1.semilogy(result.f_rf_hz / 1e6, np.sqrt(result.psd_clamped_v2_hz) * 1e9, lw=0.6, label="RX clamped")
            a1.axvline(result.f0_hz / 1e6, color="r", ls=":", lw=1)
            a1.set_xlabel("RF frequency in the zone holding f0 (MHz)")
            a1.set_ylabel("CH1 (nV/rtHz)")
            a1.legend(fontsize=8)
        a1.grid(alpha=0.3)
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
