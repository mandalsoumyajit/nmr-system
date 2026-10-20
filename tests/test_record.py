"""WP4's recorder: the demodulator's design and arithmetic, the native demodulator against its numpy
twin, and whole records on the simulated runtime, clean and with each kind of stream fault."""

from __future__ import annotations

import ctypes
from ctypes import c_double, c_int

import numpy as np
import pytest

from nmr_ad3 import AD3
from nmr_ad3 import dwf_api as api
from nmr_ad3 import record as rec
from nmr_ad3.mock import MockDeviceSpec, MockDWF

F0 = 18.292e6


def settings(divider: int = 15, seconds: float = 0.02, clock: float = 125e6) -> rec.RecordSettings:
    fs = clock / divider
    return rec.RecordSettings((0,), clock, divider, fs, seconds, int(round(seconds * fs)), (5.0,), (0.0,), 0)


def tone(n: np.ndarray, fs: float, f: float, a: float, phi: float) -> np.ndarray:
    return a * np.cos(2 * np.pi * f * n / fs + phi)


# --- the demodulator's design --------------------------------------------------------------------
def test_lowpass_gives_back_the_mixers_half():
    h = rec.lowpass_taps(8.33e6, 0.6e6, 63)
    assert len(h) % 2 == 1 and h.sum() == pytest.approx(2.0, rel=1e-6)


def test_demod_for_accepts_the_nominal_magnet_at_n15_and_refuses_a_folding_rate():
    d = rec.demod_for(settings(15), F0, 0.5e6)
    assert d.f_alias == pytest.approx((F0 / (125e6 / 15)) % 1.0)
    assert d.fs_out_hz >= 2 * 1.2 * 0.5e6
    with pytest.raises(rec.RecordError, match="Nyquist-zone edge"):
        rec.demod_for(settings(14), F0, 0.5e6)          # 125/14 = 8.93 MS/s puts f0 near 2 fs
    with pytest.raises(rec.RecordError, match="not in the record"):
        rec.demod_for(settings(15), F0, 0.5e6, channel=1)


def test_reference_demodulator_recovers_amplitude_phase_and_offset():
    st = settings(15, 0.002)
    d = rec.demod_for(st, F0, 0.5e6)
    n = np.arange(st.expected)
    for df, phi in ((0.0, 0.7), (120e3, -2.0)):
        y = rec.demod_reference(tone(n, st.fs_hz, F0 + df, 0.3, phi), 0, d)
        t = d.times(len(y))
        expect = 0.3 * np.exp(1j * (2 * np.pi * df * t + phi))
        assert np.max(np.abs(y[5:] - expect[5:])) < 3e-3 * 0.3
    # a later block, with its absolute start, continues the same phasor
    a = rec.demod_reference(tone(n, st.fs_hz, F0, 0.3, 0.7), 0, d)
    k = 40 * d.decim
    b = rec.demod_reference(tone(n[k:], st.fs_hz, F0, 0.3, 0.7), k, d)
    assert np.allclose(a[40:40 + len(b)], b[: len(a) - 40], atol=1e-5)


@pytest.mark.skipif(not rec.DLL_PATH.exists(), reason="nmr_record.dll not built")
def test_native_demodulator_matches_the_reference():
    st = settings(15, 0.003)
    d = rec.demod_for(st, F0, 0.5e6)
    rng = np.random.default_rng(3)
    n = np.arange(st.expected)
    volts = tone(n, st.fs_hz, F0 + 80e3, 0.8, 1.1) + rng.normal(0, 0.05, len(n))
    scale = st.volts_per_code(0)
    raw = np.clip(np.round(volts / scale), -32768, 32767).astype(np.int16)
    n0 = 1000 * d.decim                                   # a block that does not start at sample 0
    native = rec.NativeBackend().demod_run(raw, n0, d, scale, 0.0)
    ref = rec.demod_reference(raw.astype(np.float64) * scale, n0, d)
    assert len(native) == len(ref) > 0
    assert np.max(np.abs(native - ref)) < 1e-5 * 0.8


# --- whole records on the mock -------------------------------------------------------------------
def open_mock(**kw) -> tuple[AD3, MockDWF]:
    dwf = MockDWF([MockDeviceSpec()])
    for k, v in kw.items():
        setattr(dwf, k, v)
    ad3 = AD3(dwf=dwf, sleep=dwf.sleep).open()
    return ad3, dwf


def w1_sine(ad3: AD3, f: float, a: float) -> None:
    dwf, h = ad3.dwf, ad3.hdwf
    node = c_int(api.ANALOG_OUT_NODE_CARRIER)
    api.check(dwf, dwf.FDwfAnalogOutNodeEnableSet(h, c_int(0), node, c_int(1)), "enable")
    api.check(dwf, dwf.FDwfAnalogOutNodeFunctionSet(h, c_int(0), node, ctypes.c_ubyte(api.FUNC_SINE)), "sine")
    api.check(dwf, dwf.FDwfAnalogOutNodeFrequencySet(h, c_int(0), node, c_double(f)), "frequency")
    api.check(dwf, dwf.FDwfAnalogOutNodeAmplitudeSet(h, c_int(0), node, c_double(a)), "amplitude")
    api.check(dwf, dwf.FDwfAnalogOutNodeOffsetSet(h, c_int(0), node, c_double(0.0)), "offset")


def w1_start(ad3: AD3) -> None:
    api.check(ad3.dwf, ad3.dwf.FDwfAnalogOutConfigure(ad3.hdwf, c_int(0), c_int(1)), "start")


def test_a_clean_record_is_whole_and_demodulates_to_the_loopback_tone():
    ad3, dwf = open_mock(ai_noise_v=0.002)
    with ad3:
        w1_sine(ad3, F0, 0.5)
        w1_start(ad3)
        r = rec.Recorder(ad3)
        st = r.configure(seconds=0.03)
        assert st.fs_hz == pytest.approx(125e6 / 15) and st.expected == round(0.03 * 125e6 / 15)
        d = rec.demod_for(st, F0, 0.5e6)
        report = r.record(st, d)
        assert report.ok and report.received == st.expected and report.shortfall == 0
        iq = r.iq()
        assert len(iq) == (st.expected - len(d.taps)) // d.decim + 1
        assert np.abs(iq[10:]).mean() == pytest.approx(0.5, rel=0.01)
        assert np.ptp(np.unwrap(np.angle(iq[10:]))) < 0.02        # one phase across the whole record
        v = r.raw(0, 0, 1000)
        assert np.max(np.abs(v)) == pytest.approx(0.5, abs=0.02)


@pytest.mark.parametrize("fault, words", [
    ({"ai_lost": {50_000: 4096}}, "reported lost"),
    ({"ai_corrupt": {80_000: 100}}, "reported corrupted"),
    ({"ai_drop_pages": [100_000]}, "1.00 FIFO pages"),
])
def test_every_kind_of_slip_fails_the_scan(fault, words):
    ad3, dwf = open_mock(**fault)
    with ad3:
        r = rec.Recorder(ad3)
        st = r.configure(seconds=0.03)
        with pytest.raises(rec.StreamError, match=words) as exc:
            r.record(st, rec.demod_for(st, F0, 0.5e6))
        rep = exc.value.report
        assert not rep.ok
        if "ai_drop_pages" in fault:              # the SDK said nothing: only the count shows it
            assert rep.lost == 0 and rep.corrupted == 0 and rep.shortfall == rec.FIFO_PAGE


def test_a_record_triggered_by_w1_waits_armed_for_it():
    ad3, dwf = open_mock()
    with ad3:
        w1_sine(ad3, F0, 0.2)
        r = rec.Recorder(ad3)
        st = r.configure(seconds=0.01, trigger_source=api.TRIGSRC_ANALOG_OUT_1)
        r.start(st, rec.demod_for(st, F0, 0.5e6))
        assert r.report().state == "armed"
        w1_start(ad3)
        report = r.wait()
        assert report.ok
        iq = r.iq()
        assert np.abs(iq[10:]).mean() == pytest.approx(0.2, rel=0.02)


def test_w1_loopback_is_found_and_records_beside_ch1_as_the_scans_reference():
    ad3, dwf = open_mock()
    with ad3:
        lb = rec.w1_loopback_channel(ad3.dwf, ad3.hdwf)
        assert lb == 4                                  # 2 real + 2 filter channels, as the bench AD3
        w1_sine(ad3, F0, 0.3)
        w1_start(ad3)
        r = rec.Recorder(ad3)
        st = r.configure(seconds=0.01, divider=22, channels=(0, lb))
        d = rec.demod_for(st, F0, 0.5e6)
        assert r.record(st, d).ok
        dl = rec.Demod(1, F0, st.fs_hz, d.decim, d.taps)
        ref = rec.demod_reference(r.raw(lb, 0, 400 * d.decim + len(d.taps)), 0, dl)
        iq = r.iq()
        diff = np.angle(iq[20:300] * np.conj(ref[20:300]))
        assert np.max(np.abs(diff)) < 1e-3                # the mock's CH1 is W1 itself
