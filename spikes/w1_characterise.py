"""W1 at f0, through the W1 -> CH1 loopback: its idle noise, and how much it can drive.

Two questions the transmit design depends on (Software scope F5):

1. Idle noise.  In receive, SW1/SW2 are open but leak the THS3092 outputs into the match at the
   ADGS5412's off isolation (about -33 dB at 18.3 MHz, datasheet Figure 18), and the THS3092
   amplifies W1 by 5.53.  So W1's noise density near f0 in the state receive leaves it in matters.
   Measured in three states: idle at 0 V (configured, not running: the device layer's safe state),
   running at zero amplitude, and reset.  CH1 at 125 MS/s on the +-2.5 V range, Welch-averaged;
   the AD3's own CH1 floor near 20 MHz is 95.7 nV/rtHz (RF doc section 4), and is subtracted in
   power to estimate W1's share.

2. Drive at f0.  The transmit budget (RF doc section 3) needs about 3.7 V pk from W1 at f0 (20.4 V
   pk differential through the 1:1 transformer and two non-inverting stages of 1 + 825/182).  W1
   sine at f0 and at 1 MHz, 0.25-5 V, CH1 on the +-25 V range: the ratio shows the roll-off, and a
   ratio that falls with amplitude shows slew limiting.  W1 and CH1 are measured together.

    python spikes/w1_characterise.py
"""

from __future__ import annotations

import json
import pathlib
import sys
from ctypes import byref, c_double, c_int, c_ubyte

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nmr_ad3 import AD3                        # noqa: E402
from nmr_ad3 import dwf_api as api             # noqa: E402

FS = 125e6
F0 = 18.292e6
N = 16_384
AD3_FLOOR_NV = 95.7             # CH1 near 20 MHz, +-2.5 V range, bench AD3 (RF doc section 4)


def ai_setup(d, h, range_v: float) -> None:
    for rc, what in (
        (d.FDwfAnalogInReset(h), "AI reset"),
        (d.FDwfAnalogInChannelEnableSet(h, c_int(0), c_int(1)), "AI ch1"),
        (d.FDwfAnalogInChannelEnableSet(h, c_int(1), c_int(0)), "AI ch2 off"),
        (d.FDwfAnalogInChannelRangeSet(h, c_int(0), c_double(range_v)), "AI range"),
        (d.FDwfAnalogInChannelFilterSet(h, c_int(0), c_int(api.FILTER_DECIMATE)), "AI decimate"),
        (d.FDwfAnalogInFrequencySet(h, c_double(FS)), "AI rate"),
        (d.FDwfAnalogInBufferSizeSet(h, c_int(N)), "AI buffer"),
        (d.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE)), "AI single"),
        (d.FDwfAnalogInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_NONE)), "AI no trigger"),
        (d.FDwfAnalogInConfigure(h, c_int(1), c_int(0)), "AI configure"),
    ):
        api.check(d, rc, what)
    capture(d, h)                     # the first buffer after configuring is not valid


def capture(d, h) -> np.ndarray:
    sts = c_ubyte()
    api.check(d, d.FDwfAnalogInConfigure(h, c_int(0), c_int(1)), "AI start")
    while True:
        api.check(d, d.FDwfAnalogInStatus(h, c_int(1), byref(sts)), "AI status")
        if sts.value == api.DWF_STATE_DONE:
            break
    buf = (c_double * N)()
    api.check(d, d.FDwfAnalogInStatusData(h, c_int(0), buf, c_int(N)), "AI data")
    return np.frombuffer(buf).copy()


def psd(d, h, n_avg: int = 64) -> tuple[np.ndarray, np.ndarray]:
    """One-sided PSD, V^2/Hz, Hann window, averaged over n_avg buffers."""
    w = np.hanning(N)
    acc = np.zeros(N // 2 + 1)
    for _ in range(n_avg):
        x = capture(d, h)
        X = np.fft.rfft((x - x.mean()) * w)
        acc += np.abs(X) ** 2
    acc /= n_avg
    s = 2 * acc / (FS * np.sum(w ** 2))
    return np.fft.rfftfreq(N, 1 / FS), s


def band(f, s, lo, hi) -> float:
    m = (f >= lo) & (f <= hi)
    return float(np.sqrt(np.mean(s[m])) * 1e9)            # nV/rtHz


def w1(d, h, func: int | None, freq: float = 0.0, amp: float = 0.0, run: bool = True) -> float:
    ch, node = c_int(0), c_int(api.ANALOG_OUT_NODE_CARRIER)
    api.check(d, d.FDwfAnalogOutReset(h, ch), "AO reset")
    if func is None:                                         # reset only
        api.check(d, d.FDwfAnalogOutConfigure(h, ch, c_int(0)), "AO configure")
        return 0.0
    for rc, what in (
        (d.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "AO idle offset"),
        (d.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "AO enable"),
        (d.FDwfAnalogOutNodeFunctionSet(h, ch, node, c_ubyte(func)), "AO function"),
        (d.FDwfAnalogOutNodeFrequencySet(h, ch, node, c_double(freq)), "AO frequency"),
        (d.FDwfAnalogOutNodeAmplitudeSet(h, ch, node, c_double(amp)), "AO amplitude"),
        (d.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(0.0)), "AO offset"),
        (d.FDwfAnalogOutRunSet(h, ch, c_double(0.0)), "AO continuous"),
        (d.FDwfAnalogOutConfigure(h, ch, c_int(1 if run else 0)), "AO configure"),
    ):
        api.check(d, rc, what)
    got = c_double()
    d.FDwfAnalogOutNodeFrequencyGet(h, ch, node, byref(got))
    return got.value


def tone(x: np.ndarray, f: float) -> tuple[float, float]:
    """Amplitude at f and the worst harmonic (2nd-5th, below Nyquist) relative to it, dB."""
    t = np.arange(x.size) / FS

    def amp_at(fx):
        M = np.column_stack([np.cos(2 * np.pi * fx * t), np.sin(2 * np.pi * fx * t), np.ones_like(t)])
        c, *_ = np.linalg.lstsq(M, x, rcond=None)
        return float(np.hypot(c[0], c[1]))
    a1 = amp_at(f)
    hs = [amp_at(k * f) for k in range(2, 6) if k * f < FS / 2 - 1e6]
    return a1, float(20 * np.log10(max(hs) / a1)) if hs else float("nan")


def floor_only() -> None:
    """``python spikes/w1_characterise.py floor``, with the loopback cable unplugged: CH1's own
    floor (an open 1 Mohm input adds almost nothing at 18 MHz: its 24 pF shunts it), so that the
    loopback figures can be split into W1's share and CH1's."""
    path = ROOT / "results" / "w1_characterise.json"
    out = json.loads(path.read_text(encoding="utf-8"))
    with AD3(config=0) as ad3:
        d, h = ad3.dwf, ad3.hdwf
        ai_setup(d, h, 5.0)
        f, s = psd(d, h, n_avg=128)
        r = {"at_f0_nV": band(f, s, F0 - 0.5e6, F0 + 0.5e6), "10_30MHz_nV": band(f, s, 10e6, 30e6),
             "1_5MHz_nV": band(f, s, 1e6, 5e6), "rms_uV": float(np.sqrt(np.trapezoid(s, f)) * 1e6),
             "spectrum_MHz": (f[::64] / 1e6).tolist(), "spectrum_nV": (np.sqrt(s[::64]) * 1e9).tolist()}
    loop = out["idle_noise"]["idle at 0 V (configured, stopped)"]
    w1_f0 = float(np.sqrt(max(loop["at_f0_nV"] ** 2 - r["at_f0_nV"] ** 2, 0.0)))
    w1_band = float(np.sqrt(max(loop["10_30MHz_nV"] ** 2 - r["10_30MHz_nV"] ** 2, 0.0)))
    r["w1_idle_at_f0_nV"] = w1_f0
    r["w1_idle_10_30MHz_nV"] = w1_band
    out["ch1_floor_unplugged"] = r
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"CH1 alone (cable unplugged): at f0 +-0.5 MHz {r['at_f0_nV']:.1f} nV/rtHz, 10-30 MHz {r['10_30MHz_nV']:.1f}, "
          f"1-5 MHz {r['1_5MHz_nV']:.1f}, total {r['rms_uV']:.0f} uV rms")
    print(f"with the loopback, W1 idle at 0 V: at f0 {loop['at_f0_nV']:.1f} nV/rtHz -> W1's own idle noise at f0 "
          f"{w1_f0:.1f} nV/rtHz (10-30 MHz: {w1_band:.1f})")
    print(f"wrote {path}")


def w1_am_zero(d, h, carrier_v: float, run: bool = True) -> None:
    """W1 as a pulse sequence leaves it between pulses: the carrier at f0 with `carrier_v` of
    amplitude (which picks the output range: the AD3's AWG has a +-1.25 V and a +-5 V range), the AM
    node holding the envelope at -100 %, so the output is nominally zero."""
    ch = c_int(0)
    car, am = c_int(api.ANALOG_OUT_NODE_CARRIER), c_int(api.ANALOG_OUT_NODE_AM)
    for rc, what in (
        (d.FDwfAnalogOutReset(h, ch), "AO reset"),
        (d.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "AO idle offset"),
        (d.FDwfAnalogOutNodeEnableSet(h, ch, car, c_int(1)), "carrier enable"),
        (d.FDwfAnalogOutNodeFunctionSet(h, ch, car, c_ubyte(api.FUNC_SINE)), "carrier sine"),
        (d.FDwfAnalogOutNodeFrequencySet(h, ch, car, c_double(F0)), "carrier f0"),
        (d.FDwfAnalogOutNodeAmplitudeSet(h, ch, car, c_double(carrier_v)), "carrier amplitude"),
        (d.FDwfAnalogOutNodeOffsetSet(h, ch, car, c_double(0.0)), "carrier offset"),
        (d.FDwfAnalogOutNodeEnableSet(h, ch, am, c_int(1)), "AM enable"),
        (d.FDwfAnalogOutNodeFunctionSet(h, ch, am, c_ubyte(api.FUNC_DC)), "AM DC"),
        (d.FDwfAnalogOutNodeAmplitudeSet(h, ch, am, c_double(0.0)), "AM amplitude"),
        (d.FDwfAnalogOutNodeOffsetSet(h, ch, am, c_double(-100.0)), "AM -100 %"),
        (d.FDwfAnalogOutRunSet(h, ch, c_double(0.0)), "AO continuous"),
        (d.FDwfAnalogOutConfigure(h, ch, c_int(1 if run else 0)), "AO configure"),
    ):
        api.check(d, rc, what)


def ranges() -> None:
    """``python spikes/w1_characterise.py range``, loopback connected: W1's idle noise at f0 in
    each output range, in the states a sequence leaves it in."""
    path = ROOT / "results" / "w1_characterise.json"
    out = json.loads(path.read_text(encoding="utf-8"))
    ch1 = out["ch1_floor_unplugged"]["at_f0_nV"]
    rows = {}
    with AD3(config=0) as ad3:
        d, h = ad3.dwf, ad3.hdwf
        ai_setup(d, h, 5.0)
        for label, v, run in (("low range: carrier 1.0 V, AM -100 %, running", 1.0, True),
                              ("high range: carrier 2.4 V, AM -100 %, running", 2.4, True),
                              ("high range: carrier 5.0 V, AM -100 %, running", 5.0, True),
                              ("high range: carrier 2.4 V configured, stopped (idle)", 2.4, False)):
            w1_am_zero(d, h, v, run)
            f, s = psd(d, h, n_avg=64)
            m = (f >= F0 - 0.5e6) & (f <= F0 + 0.5e6)
            med = float(np.sqrt(np.median(s[m]) / 0.993) * 1e9)       # median of a 64-average PSD, bias-corrected
            k = int(np.argmin(np.abs(f - F0)))
            line_v = float(np.sqrt(np.max(s[max(k - 3, 0):k + 4]) * FS / N * 1.5) )   # Hann ENBW 1.5 bins
            w1_nv = float(np.sqrt(max(med ** 2 - ch1 ** 2, 0.0)))
            rows[label] = {"carrier_V": v, "running": run, "at_f0_median_nV": med, "w1_share_nV": w1_nv,
                           "line_at_f0_uV": line_v * 1e6, "10_30MHz_nV": band(f, s, 10e6, 30e6)}
            print(f"{label:52s} CH1 at f0 {med:6.1f} nV/rtHz -> W1 {w1_nv:6.1f} nV/rtHz; carrier left at f0 "
                  f"{line_v * 1e6:8.1f} uV", flush=True)
        w1(d, h, None)
    out["idle_noise_by_range"] = rows
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path}")


def main() -> None:
    if sys.argv[1:] == ["floor"]:
        floor_only()
        return
    if sys.argv[1:] == ["range"]:
        ranges()
        return
    out: dict = {}
    with AD3(config=0) as ad3:
        d, h = ad3.dwf, ad3.hdwf
        # 1. idle noise near f0
        ai_setup(d, h, 5.0)
        rows = {}
        for label, args in (("idle at 0 V (configured, stopped)", (api.FUNC_DC, 0.0, 0.0, False)),
                            ("running, zero amplitude", (api.FUNC_SINE, F0, 0.0, True)),
                            ("reset", (None,))):
            w1(d, h, *args)
            f, s = psd(d, h)
            at_f0 = band(f, s, F0 - 0.5e6, F0 + 0.5e6)
            rows[label] = {"at_f0_nV": at_f0, "10_30MHz_nV": band(f, s, 10e6, 30e6),
                           "1_5MHz_nV": band(f, s, 1e6, 5e6),
                           "w1_share_at_f0_nV": float(np.sqrt(max(at_f0 ** 2 - AD3_FLOOR_NV ** 2, 0.0))),
                           "rms_uV": float(np.sqrt(np.trapezoid(s, f)) * 1e6)}
            r = rows[label]
            print(f"{label:36s} CH1 at f0 +-0.5 MHz {r['at_f0_nV']:7.1f} nV/rtHz (W1 share ~{r['w1_share_at_f0_nV']:6.1f}), "
                  f"10-30 MHz {r['10_30MHz_nV']:7.1f}, 1-5 MHz {r['1_5MHz_nV']:7.1f}, total {r['rms_uV']:7.0f} uV rms", flush=True)
        out["idle_noise"] = rows
        # 2. drive at f0 against 1 MHz, CH1 on +-25 V
        ai_setup(d, h, 50.0)
        rows = []
        for amp in (0.25, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0):
            fa = w1(d, h, api.FUNC_SINE, 1e6, amp)
            capture(d, h)
            a_lo, _ = tone(capture(d, h), fa)
            fb = w1(d, h, api.FUNC_SINE, F0, amp)
            capture(d, h)
            a_hi, hd = tone(capture(d, h), fb)
            rows.append({"set_V": amp, "out_1MHz_V": a_lo, "out_f0_V": a_hi, "ratio_dB": float(20 * np.log10(a_hi / a_lo)),
                         "worst_harmonic_dBc": hd})
            print(f"W1 set {amp:4.2f} V: CH1 sees {a_lo:5.3f} V at 1 MHz, {a_hi:5.3f} V at f0 "
                  f"({20 * np.log10(a_hi / a_lo):6.2f} dB), worst harmonic {hd:6.1f} dBc", flush=True)
        out["drive"] = rows
        w1(d, h, None)
    path = ROOT / "results" / "w1_characterise.json"
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
