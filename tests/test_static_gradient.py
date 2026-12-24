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


def bench(g_of, tmp_path, seed=0, passes=4):
    """What the bench gives: water weakened at each TE1, 130 mV of leak 17 deg from it, 3 deg and 1 % of wobble, noise."""
    rng = np.random.default_rng(seed)
    ms = sg.periods(8.2e-3)
    te1 = (2 * np.array(ms) + 1) * sg.TE
    n = 900
    s = 31 * np.array([np.mean([math.exp(-(sg.GAMMA * g) ** 2 * sg.water_d(20) * t ** 3 / 12) for g in g_of]) for t in te1])
    decay = 0.25 * np.exp(-np.arange(n) * sg.TE / 0.1) + 0.75 * np.exp(-np.arange(n) * sg.TE / 0.76)
    leak = 130 * (1 + rng.normal(0, 0.01, (passes, len(ms), 2, 1))) * np.array([1, -1])[:, None]
    z = s[:, None, None] * decay * -np.exp(-1j * np.radians(17)) + leak
    z = z * np.exp(1j * np.radians(rng.normal(0, 3, (passes, len(ms), 2, 1)))) + rng.normal(0, 2.5, (*leak.shape[:3], n, 2)) @ [1, 1j]
    sg.save(tmp_path / "r.npz", z / 1e3, te1, 5.0)
    return sg.analyse([tmp_path / "r.npz"], tmp_path / "r.png")


@pytest.mark.parametrize("g", [0.7, 1.0, 1.5])
def test_one_gradient_is_found(g, tmp_path):
    one, _ = bench([g], tmp_path)
    assert one[0][1] == pytest.approx(g, rel=0.03) and one[2] < 3


def test_a_spread_of_gradients_shows(tmp_path):
    gs = np.linspace(0.6, 1.4, 81)
    one, two = bench(gs, tmp_path)
    assert one[2] > 2 * two[2] and two[0][2] > 0.2
    assert two[0][1] == pytest.approx(math.sqrt(np.mean(gs ** 2)), rel=0.08)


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
