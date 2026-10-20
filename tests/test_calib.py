"""The calibration and utility sequences (nmr_ad3.calib) on the mock."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from nmr_ad3 import AD3, calib, cpmg
from nmr_ad3 import hardware as hw
from nmr_ad3 import tr_switch as trs
from nmr_ad3.mock import MockDeviceSpec, MockDWF

P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=50e-3, n_echoes=60,
                    n_scans=2, phase_cycle="pap", repetition_s=0.2)


def mock(**kw):
    dwf = MockDWF([MockDeviceSpec()])
    dwf.ai_loop_gain = 0.5
    for k, v in kw.items():
        setattr(dwf, k, v)
    return AD3(dwf=dwf, sleep=dwf.sleep, config=0).open(), dwf


def test_each_frequency_is_reached_by_moving_te_a_little():
    nominal = cpmg.compile_cpmg(P)
    grid = 1 / nominal.period_s
    for f in np.linspace(18.0e6, 18.6e6, 23):
        te, ft = calib.period_for(f, nominal, cpmg.HardwareLimits())
        assert abs(ft - f) < 0.1 * grid                                    # a tenth of the 7.7 kHz grid at worst
        assert abs(te / nominal.period_s - 1) <= 0.02
        seq = cpmg.compile_cpmg(replace(P, f0_hz=f, echo_spacing_s=te, do_divider=nominal.tr.divider))
        assert seq.f_tx_hz == pytest.approx(ft, abs=1e-3)


def test_the_frequency_sweep_finds_a_synthetic_line():
    ad3, _ = mock(ai_noise_v=1e-3)
    line = calib.SyntheticLine(18.300e6, 80e3)
    freqs = list(np.linspace(18.15e6, 18.45e6, 21))
    res = calib.frequency_sweep(ad3, P, freqs, synthetic_line=line)
    assert np.max(np.abs(res.f_tx_hz - res.target_hz)) < 1.2e3                    # an eighth of the 1 / tE grid
    assert res.f0_hz == pytest.approx(18.300e6, abs=3e3), res.describe()
    assert 50e3 < res.fwhm_hz < 120e3
    ad3.close()


def test_the_noise_spectrum_is_the_density_of_the_record_and_the_switch_is_held_in_rx():
    ad3, dwf = mock(ai_noise_v=1e-3)
    res = calib.noise_spectrum(ad3, seconds=0.05)
    white = 1e-3 / math.sqrt(res.fs_hz / 2)                                 # white noise of 1 mV rms
    assert res.density_v_rthz == pytest.approx(white, rel=0.1), res.describe()
    assert res.f_rf_hz.min() <= res.f0_hz <= res.f_rf_hz.max()
    # the RX run: one frame with the RX word, then TR_GATE low and CS high until the run ends
    rx = dwf.do_runs[-2]
    lines = {n: hw.DIO_BY_NAME[n].dio for n in cpmg.TR_LINES}
    t = rx["start"] + np.arange(0, 400) / 125e6 * rx["channels"][lines["AD3_SPI_CS"]]["divider"]
    lv = dwf.digital_out_levels(t, tuple(lines.values()))
    words = trs.decode(lv[lines["AD3_SPI_CS"]], lv[lines["AD3_SPI_SCLK"]], lv[lines["AD3_SPI_SDI"]])
    assert [w for _, w in words] == [trs.frame(trs.RX)]
    late = dwf.digital_out_levels(rx["start"] + np.array([1e-3, 0.04]), tuple(lines.values()))
    assert late[lines["AD3_TR_GATE"]].tolist() == [0, 0] and late[lines["AD3_SPI_CS"]].tolist() == [1, 1]
    after = dwf.digital_out_levels(np.array([rx["start"] + rx["run_s"] + 1e-3]), (lines["AD3_TR_GATE"],))
    assert after[lines["AD3_TR_GATE"]].tolist() == [1]                     # clamped again once the run ends
    assert dwf.do_runs[-1]["channels"][lines["AD3_TR_GATE"]]["data"].all()  # the comparison run: clamped
    ad3.close()


@pytest.mark.parametrize("mode,values,x90", [
    ("amplitude", list(np.linspace(0.1, 0.95, 12)), 0.4),           # past 180 degrees at the top
    ("excite", list(np.linspace(0.08, 1.0, 12)), 0.45),
])
def test_nutation_finds_the_90(mode, values, x90):
    ad3, _ = mock(ai_noise_v=1e-3)
    res = calib.nutation(ad3, P, values, mode=mode, synthetic_x90=x90)
    assert res.x90 == pytest.approx(x90, rel=0.03, abs=3 * res.x90_err), res.describe()
    assert res.amplitude_v[-1] < 0 < res.amplitude_v[len(values) // 3]                 # past 180 degrees: negative
    ad3.close()


def test_osl_removes_any_bilinear_fixture():
    f = np.linspace(17e6, 19.5e6, 51)
    rng = np.random.default_rng(2)
    e00 = 0.1 * (rng.normal(size=51) + 1j * rng.normal(size=51))
    e11 = 0.2 * np.exp(1j * rng.uniform(0, 6, 51))
    t = 0.3 * np.exp(1j * rng.uniform(0, 6, 51))
    meas = lambda g: e00 + t * g / (1 - e11 * g)
    cal = calib.OSLCal.from_standards(f, meas(1.0), meas(-1.0), meas(0.0))
    dut = calib.probe_s11(f)
    assert np.allclose(cal.correct(meas(dut)), dut, atol=1e-12)
    s = calib.S11Sweep(f, cal.correct(meas(dut)), 50.0, 18.292e6, True)
    assert abs(s.f_min_hz - 18.27e6) < 0.1e6 and "S11:" in s.describe()


def test_the_lockin_reads_the_loopback_ratio():
    ad3, _ = mock()
    sw = calib.lockin_sweep(ad3, [17.5e6, 18.3e6, 19.1e6], amplitude_v=0.2)
    assert np.allclose(sw.ratio, 0.5, atol=2e-3)                            # the mock's CH1 is 0.5 x W1
    assert np.allclose(sw.ref_v, 0.2, rtol=0.01)
    ad3.close()


def test_the_direct_noise_spectrum_is_unfolded():
    ad3, _ = mock(ai_noise_v=1e-3)
    res = calib.noise_spectrum(ad3, direct=True, n_buffers=8, compare_clamped=False)
    assert res.fs_hz == 125e6 and res.f_rf_hz.max() == pytest.approx(62.5e6)
    assert res.density_v_rthz == pytest.approx(1e-3 / math.sqrt(62.5e6), rel=0.15), res.describe()
    ad3.close()


def t_fixture(z_load, rs=52.0, ls=3e-9, tau=2.5e-9, z0=50.0, c_in=22e-12):
    """CH1 / W1 for the students' T: W1's EMF behind Rs + Ls, a lossless cable of delay tau, and at
    the T CH1 (1 Mohm // c_in) across the load."""
    def h(f):
        w = 2 * np.pi * f
        zl = complex(z_load(f)) if callable(z_load) else complex(z_load)
        zc = 1 / (1e-6 + 1j * w * c_in)
        zt = zc if zl == complex("inf") else zl * zc / (zl + zc)
        if zt == 0:
            return 0j                                                       # a short: nothing at the T
        a = d = np.cos(w * tau)
        b, c = 1j * z0 * np.sin(w * tau), 1j * np.sin(w * tau) / z0
        zs = rs + 1j * w * ls
        return 1 / (a + b / zt + zs * (c + d / zt))
    return h


def _probe_z(f):
    g = calib.probe_s11(np.atleast_1d(f))[0]
    return 50 * (1 + g) / (1 - g)


@pytest.mark.parametrize("loads", [["open", "short", 50.0, 100.0], ["open", 22.0, 150.0]])
def test_probe_tuning_through_the_t_recovers_the_probe(loads):
    ad3, dwf = mock(ai_noise_v=2e-4)
    f = list(np.linspace(17.0e6, 19.5e6, 41))
    ms = []
    for ld in loads:
        dwf.ai_ch1_transfer = t_fixture(float("inf") if ld == "open" else (0.0 if ld == "short" else ld))
        ms.append(calib.measure_load(ad3, f))
    cal = calib.OSLCal.from_loads(np.array(f), ms, loads)
    dwf.ai_ch1_transfer = t_fixture(_probe_z)
    n_runs = len(dwf.do_runs)
    s = calib.tuning_sweep(ad3, f, cal)
    truth = calib.probe_s11(np.array(f))
    assert np.max(np.abs(s.s11 - truth)) < 0.01, s.describe()
    assert abs(s.f_min_hz - f[int(np.argmin(np.abs(truth)))]) <= f[1] - f[0]
    # the switch held in RX and the clamp off for the whole sweep
    hold = dwf.do_runs[n_runs]
    tg = hw.DIO_BY_NAME["AD3_TR_GATE"].dio
    assert not hold["channels"][tg]["data"].any()
    assert dwf.clock_s < hold["start"] + hold["run_s"], "the sweep outlasted the RX hold"
    ad3.close()


def test_the_divider_estimate_is_exact_for_an_ideal_source():
    f = np.linspace(17e6, 19.5e6, 11)
    z = np.array([_probe_z(x) for x in f])
    m = np.array([z[i] / (z[i] + 50.0) for i in range(len(f))])
    assert np.allclose(calib.divider_impedance(m, np.ones(len(f))), z)
