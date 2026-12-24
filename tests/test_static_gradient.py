"""measurements/v1_bringup/scripts/static_gradient.py: the sequence on the simulated AD3 and the fit on known gradients."""
import importlib.util
import math
import pathlib
import sys

import numpy as np
import pytest

from nmr_ad3 import cpmg
from test_prep import mock

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "measurements" / "v1_bringup" / "scripts"
_spec = importlib.util.spec_from_file_location("static_gradient", SCRIPTS / "static_gradient.py")
sg = importlib.util.module_from_spec(_spec)
sys.modules["static_gradient"] = sg
_spec.loader.exec_module(sg)


def test_water_diffusion():
    assert sg.water_d(25.0) == pytest.approx(2.299e-9, rel=0.01) and sg.water_d(20.0) == pytest.approx(2.025e-9, rel=0.01)


def bench(g_of, tmp_path, seed=0, passes=4, leak_mv=130.0, k=1.5):
    """What the bench gives: water weakened at each TE1 and along the train, more where the gradient is stronger; ``leak_mv`` of
    leak 17 deg from it, 3 deg and 0.3 % of wobble, a receiver phase of its own, noise."""
    rng = np.random.default_rng(seed)
    ms = sg.periods(8.2e-3)
    te1, n = (2 * np.array(ms) + 1) * sg.TE, 900
    x = (sg.GAMMA * np.asarray(g_of, float)) ** 2 * sg.water_d(20) / 12
    t = np.arange(1, n + 1) * sg.TE
    s = 31 * np.exp(-np.multiply.outer(te1 ** 3, x)) @ np.exp(-np.outer(t, k * sg.TE ** 2 * x) - 0.3 * t[:, None]).T / len(x)
    s[1:] *= 0.75                                               # the pathways lost at TE1 > tE
    leak = leak_mv * (1 + rng.normal(0, 0.003, (passes, len(ms), 2, 1))) * np.array([1, -1])[:, None]
    z = s[:, None] * -np.exp(-1j * np.radians(17)) + leak
    z = z * np.exp(1j * np.radians(140 + rng.normal(0, 3, (passes, len(ms), 2, 1)))) + rng.normal(0, 2.5, (*leak.shape[:3], n, 2)) @ [1, 1j]
    sg.save(tmp_path / "r.npz", z / 1e3, te1, 5.0)
    return sg.analyse([tmp_path / "r.npz"], tmp_path / "r.png")


@pytest.mark.parametrize("leak_mv", [130.0, 2.0])
@pytest.mark.parametrize("g", [0.7, 1.5, 5.0])
def test_one_gradient_is_found(g, leak_mv, tmp_path):
    one, _ = bench([g], tmp_path, leak_mv=leak_mv)
    assert one[0][1] == pytest.approx(g, rel=0.03) and one[2] < 3


@pytest.mark.parametrize("leak_mv, seed", [(130.0, 0), (130.0, 1), (2.0, 0), (2.0, 1)])
def test_a_spread_of_gradients_shows(leak_mv, seed, tmp_path):
    """As measured: 2.2 T/m, rms ln G 0.68.  One shape for every train read 2.0 without the leak."""
    gs = 2.2 * np.exp(0.68 * np.linspace(-3, 3, 61))
    gs = np.repeat(gs, np.round(200 * np.exp(-np.linspace(-3, 3, 61) ** 2 / 2)).astype(int))
    one, two = bench(gs, tmp_path, seed, leak_mv=leak_mv)
    assert one[2] > 2 * two[2]
    assert two[0][1] == pytest.approx(2.2, rel=0.08 if leak_mv > 10 else 0.03) and two[0][2] == pytest.approx(0.68, abs=0.08)


def test_the_train_and_the_first_echo_share_one_law():
    """Diffusion weakens a train after a time t as it does a first echo with TE1^3 = tE^2 t, for any spread of gradients."""
    import gradient_vs_train as gt
    t, d = np.array([0.05, 0.2, 0.5]), sg.water_d(20)
    assert gt.diffusion(t, 2.2, 0.66, d) == pytest.approx(sg.model((sg.TE ** 2 * t) ** (1 / 3), 1.0, 2.2, 0.66, d), rel=2e-3)
    assert gt.diffusion(t, 2.2, 0.66, d, 2.0) == pytest.approx(gt.diffusion(2 * t, 2.2, 0.66, d), rel=1e-9)


def test_the_sequence_on_the_simulated_ad3():
    """Synthetic echoes weakened as a gradient of 1 T/m would: the echo times and the signal come back."""
    ad3, _ = mock()
    te, n, ms = 130e-6, 60, [0, 10, 20]
    p = cpmg.CPMGParams(f0_hz=17.46e6, t90_s=5e-6, tx_amplitude_v=1.0, echo_spacing_s=te, n_echoes=n, n_scans=2, phase_cycle="pap",
                        signal_channel=4, reference="loopback", synthetic_echo=0.5, max_tx_duty=0.2)
    w = lambda m: math.exp(-(sg.GAMMA * 1.0) ** 2 * sg.water_d(20) * ((2 * m + 1) * te) ** 3 / 12)      # noqa: E731
    z, te1 = sg.measure(ad3, p, ms, 2, 0.1, sample=lambda m: tuple(0.6 * w(m) * np.exp(-np.arange(n) * te / 0.05)))
    ad3.close()
    assert te1 == pytest.approx([(2 * m + 1) * te for m in ms], abs=2e-6)
    s = np.abs(z.mean(axis=(0, 2))[:, :5].mean(axis=1))
    assert s / s[0] == pytest.approx([w(m) / w(0) for m in ms], rel=0.03)


def test_two_scans_of_one_shape_are_told_from_two_shapes():
    import gradient_compare as gc
    t, rng = np.array([0.4, 0.9, 1.4, 2.0, 2.7, 3.8, 5.6]) * 1e-3, np.random.default_rng(3)
    a, e = sg.model(t, 22.0, 2.2, 0.68), np.full(7, 0.1)
    same = [gc.same_shape(a + rng.normal(0, e), 0.6 * a + rng.normal(0, e), e, e) for _ in range(20)]
    assert np.mean([s[0] for s in same]) == pytest.approx(0.6, abs=0.01) and np.mean([s[1] for s in same]) == pytest.approx(6, abs=2.5)
    assert gc.same_shape(a, sg.model(t, 13.0, 2.2, 0.2), e, e)[1] > 50


def test_the_low_power_scan_is_allowed_and_only_that():
    """t90 10 us at under 3 V passes the checks at every delay; at full drive, or with a longer train, it is refused."""
    from dataclasses import replace
    ad3, _ = mock()
    lim = cpmg.read_limits(ad3)
    ad3.close()
    p = sg.pulses(10.0, 2.0)
    assert p.t180 == pytest.approx(20e-6)
    for m in sg.periods(8.2e-3):
        assert cpmg.check(replace(p, hahn_periods=m), lim)[0] == []
    for bad in (sg.pulses(10.0, 3.8), sg.pulses(10.0, 2.0, n_echoes=1000)):
        assert any("TX duty" in b for b in cpmg.check(bad, lim)[0])
    assert sg.pulses().max_tx_duty == 0.10 and cpmg.check(sg.pulses(), lim)[0] == []


def test_the_pulse_voltage_is_found():
    """The calibration on the simulated AD3: synthetic echoes that peak at 2.0 V."""
    import nutation_volt as nv
    from dataclasses import replace
    from nmr_ad3 import calib
    v = np.arange(1.4, 2.91, 0.25)
    assert nv.best(v, np.sin(np.pi * v / 4.0))[0] == pytest.approx(2.0, abs=0.05) and nv.best(v, v)[1] is False
    ad3, _ = mock()
    assert cpmg.check(nv.params(10.0, 2.9), cpmg.read_limits(ad3))[0] == []
    q = nv.params(10.0, 1.9, t180_us=10.0)                      # the 90's voltage alone, the 180s at full drive
    assert q.t180 == pytest.approx(10e-6) and q.tx_amplitude_v == 3.8 and q.a90 == pytest.approx(0.5) and q.a180 == 1.0
    assert cpmg.check(q, cpmg.read_limits(ad3))[0] == []
    p = replace(nv.params(10.0, 2.0), signal_channel=4, reference="loopback", synthetic_echo=0.5, synthetic_t2_s=50e-3, repetition_s=0.1)
    nut = calib.nutation(ad3, p, list(v), mode="amplitude", n_sum=10, synthetic_x90=2.0)
    ad3.close()
    assert nv.best(v, nut.amplitude_v)[0] == pytest.approx(2.0, abs=0.1)
