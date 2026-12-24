"""2D experiments (nmr_ad3.twod): the synthetic profile, the sweeps on the mock, and the inversion
through MRSpinDynamics (skipped, with the reason, where it is not importable)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from nmr_ad3 import AD3, cpmg, twod
from nmr_ad3.mock import MockDeviceSpec, MockDWF

try:
    twod.spin_dynamics_ilt()
    import scipy  # noqa: F401
    HAVE_SD = True
except ImportError:
    HAVE_SD = False
needs_sd = pytest.mark.skipif(not HAVE_SD, reason="MRSpinDynamics (spin_dynamics.analysis) and SciPy not importable: "
                                                   "pip install -e <MRSpinDynamics>/PythonSpinDynamics or set SPIN_DYNAMICS_SRC")

S = twod.SyntheticSample.two_pools()
BASE = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, n_scans=2, phase_cycle="pap",
                       n_echoes=500, repetition_s=1.8)


def mock():
    dwf = MockDWF([MockDeviceSpec()])
    dwf.ai_loop_gain = 0.5
    dwf.ai_noise_v = 2e-3
    dwf.ai_start_jitter_ticks = 7
    return AD3(dwf=dwf, sleep=dwf.sleep, config=0).open()


def test_a_synthetic_profile_is_the_echo_cells():
    seq0 = cpmg.compile_cpmg(BASE)
    prof = S.profile(seq0.echo_times_s, lambda c: 1 - 2 * np.exp(-0.1 / c.t1_s))     # fast pool recovered, slow not
    seq = cpmg.compile_cpmg(replace(BASE, synthetic_profile=prof))
    j = np.asarray(seq.echo_periods)
    assert np.allclose(seq.gate[2 * j], prof) and min(prof) < 0 < max(prof)        # a signed, two-pool sum
    with pytest.raises(cpmg.SequenceError, match="values for"):
        cpmg.compile_cpmg(replace(BASE, synthetic_profile=prof[:-1]))
    with pytest.raises(cpmg.SequenceError, match="needs synthetic_echo"):
        cpmg.compile_cpmg(replace(BASE, synthetic_echo=0.0, synthetic_profile=prof))


@needs_sd
def test_the_inversion_finds_two_pools_in_a_noisy_matrix():
    rng = np.random.default_rng(3)
    t = 130e-6 * np.arange(1, 801)
    b = np.linspace(0, 3e9, 10)
    m = np.array([S.profile(t, lambda c, b=b: np.exp(-b * c.d_m2_s)) for b in b]) * 0.1
    ds = twod.Dataset2D("D-T2", "diffusion", b, "b", b, "b", t, m + rng.normal(0, 4e-4, m.shape), np.full(10, 4e-4))
    mp = ds.invert(30, 30)
    assert len(mp.peaks) >= 2 and 0.9 < mp.chi2 < 1.1
    fast, slow = sorted(mp.peaks[:2], key=lambda p: p.x2)
    assert fast.x1 == pytest.approx(2.3e-9, rel=0.1) and fast.x2 == pytest.approx(15e-3, rel=0.1)
    assert slow.x1 == pytest.approx(0.3e-9, rel=0.1) and slow.x2 == pytest.approx(60e-3, rel=0.1)
    assert fast.fraction == pytest.approx(0.6, abs=0.05) and slow.fraction == pytest.approx(0.4, abs=0.05)


def _t1t2():
    return twod.run_t1t2(mock(), BASE, list(np.geomspace(8e-3, 1.5, 8)), sample=S)


def test_t1t2_on_the_mock_is_a_signed_matrix_on_one_phase(tmp_path):
    ds = _t1t2()
    assert ds.signal_v.shape == (8, 500)
    assert ds.signal_v[0, 0] < 0 < ds.signal_v[-1, 0]                   # the inverted rows keep their sign
    assert all(c.ok for pt in ds.points for c in pt.pulse_checks)
    path = tmp_path / "t1t2.npz"
    ds.save(str(path))
    back = twod.Dataset2D.load(str(path))
    assert np.array_equal(back.signal_v, ds.signal_v) and back.kind == "inversion"


@needs_sd
def test_t1t2_on_the_mock_inverts_to_the_two_pools():
    mp = _t1t2().invert(30, 30)
    fast, slow = sorted(mp.peaks[:2], key=lambda p: p.x2)
    assert fast.x1 == pytest.approx(60e-3, rel=0.15) and fast.x2 == pytest.approx(15e-3, rel=0.15), mp.describe()
    assert slow.x1 == pytest.approx(300e-3, rel=0.15) and slow.x2 == pytest.approx(60e-3, rel=0.15), mp.describe()


def test_dt2_sweeps_the_lobe_length_at_fixed_echo_times():
    lobes = cpmg.GradientLobes(current_a=4.49, delta_s=6e-3, start_s=0.6e-3)
    p = replace(BASE, hahn_periods=70, n_echoes=500, repetition_s=1.3)
    ds = twod.run_dt2(mock(), p, lobes, [0, 2e-3, 4e-3, 6e-3], sample=S)
    assert ds.indirect[0] == 0 and np.all(np.diff(ds.indirect) > 0)          # b grows with delta
    assert np.all(np.diff(ds.signal_v[:, 0]) < 0)                            # and the signal falls
    lobes2 = cpmg.GradientLobes(current_a=4.0, delta_s=2e-3, start_s=0.6e-3)
    p2 = replace(BASE, ste_periods=30, n_echoes=500, n_scans=8, repetition_s=0.5)
    ds2 = twod.run_dt2(mock(), p2, lobes2, [0, 1e-3, 2e-3], method="pgste", sample=S)
    assert ds2.meta["big_delta_s"] > 0.05 and np.all(np.diff(ds2.signal_v[:, 0]) < 0)
    assert all(c.ok for pt in ds.points + ds2.points for c in pt.pulse_checks)
