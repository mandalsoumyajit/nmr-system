"""measurements/v1_bringup/scripts/t1t2_map.py on made-up runs whose answer is known: the preparation's
efficiency, noise common to a train, and one and two components."""
import importlib.util
import pathlib

import numpy as np
import pytest

from nmr_ad3 import twod

try:
    twod.spin_dynamics_ilt()
except ImportError:
    pytest.skip("needs MR Spin Dynamics (SPIN_DYNAMICS_SRC)", allow_module_level=True)

_spec = importlib.util.spec_from_file_location(
    "t1t2_map", pathlib.Path(__file__).resolve().parents[1] / "measurements" / "v1_bringup" / "scripts" / "t1t2_map.py")
tm = importlib.util.module_from_spec(_spec)
import sys  # noqa: E402
sys.modules["t1t2_map"] = tm                    # dataclasses look their module up
_spec.loader.exec_module(tm)

TAU = np.array([0.012, 0.05, 0.15, 0.4, 0.8, 1.5, 2.5, 4.0, 7.0, 12.0])


def made_up(kind, comps, c, own=0.5, common=0.4, passes=4, n_echoes=4092, seed=1):
    """``comps``: (mV, T1, T2).  Every spin's own recovery between scans, as on the bench."""
    rng = np.random.default_rng(seed)
    t = (np.arange(1, n_echoes + 1) * 130e-6).reshape(-1, 31)
    y = sum(a * tm.recovery_kernel(kind, TAU, np.array([t1]), 5.0, c) * np.exp(-t / t2).mean(axis=1) for a, t1, t2 in comps)
    z = y + rng.normal(0, own, (passes, *y.shape)) + rng.normal(0, common, (passes, len(TAU), 1))      # the leak's part is flat
    return tm.Run(kind, TAU, t, z, 5.0, np.full(passes, 120.0))


@pytest.mark.parametrize("kind, c", [("inversion", 0.52), ("inversion", 1.0), ("saturation", 1.0)])
def test_one_component(kind, c):
    m, q = tm.process(made_up(kind, [(30.0, 2.5, 0.32)], c))
    p = m.peaks[0]
    assert q["c"] == pytest.approx(c, abs=0.04)
    assert p.fraction > 0.93, m.describe()
    assert p.x1 == pytest.approx(2.5, rel=0.08) and p.x2 == pytest.approx(0.32, rel=0.08) and p.amplitude_v == pytest.approx(30, rel=0.06)
    assert q["own"] == pytest.approx(0.5, rel=0.05) and q["common"] == pytest.approx(0.4, rel=0.35)


@pytest.mark.parametrize("kind, c", [("inversion", 0.52), ("saturation", 1.0)])
def test_two_components_are_told_apart(kind, c):
    m, _ = tm.process(made_up(kind, [(18.0, 2.5, 0.35), (12.0, 0.25, 0.04)], c))
    a, b = m.peaks[:2]
    assert a.fraction + b.fraction > 0.9, m.describe()
    assert a.x1 == pytest.approx(2.5, rel=0.15) and a.x2 == pytest.approx(0.35, rel=0.15) and a.amplitude_v == pytest.approx(18, rel=0.15)
    assert b.x1 == pytest.approx(0.25, rel=0.3) and b.x2 == pytest.approx(0.04, rel=0.3) and b.amplitude_v == pytest.approx(12, rel=0.2)


def test_the_ideal_kernel_would_misread_an_imperfect_inversion():
    """Why the efficiency is in the kernel: 1 - 2 e^-tau/T1 puts signal where there is none."""
    run = made_up("inversion", [(30.0, 2.5, 0.32)], 0.52, own=0.1, common=0.05)
    w = tm.whitener(0.05, 0.025, run.t.shape[0])
    g = tm.grids(run)
    right = tm.invert(run, run.passes.mean(axis=0), 0.52, w, *g)
    k2 = w @ twod.kernel("t2", run.t.ravel(), g[1]).reshape(*run.t.shape, -1).mean(axis=1)
    wrong = twod.ilt2d(twod.kernel("inversion", TAU, g[0]), k2, run.passes.mean(axis=0) @ w.T, 1.0, *g, strengths=[1.0])
    assert right.chi2 < 1.5 and wrong[2] > 10 * right.chi2


def test_a_leak_that_wobbles_is_taken_out(tmp_path):
    """A saved run as t1_ir.py writes it: 150 mV of leak on 30 mV of water, 17 deg apart, each scan's phase wrong by 3 deg
    and its leak by 1 %."""
    rng = np.random.default_rng(5)
    clean = made_up("inversion", [(30.0, 2.5, 0.4)], 0.5, own=0.0, common=0.0)
    n_p, n_t, nb = clean.passes.shape
    leak = 150 * np.exp(0.6j) * (1 + rng.normal(0, 0.01, (n_p, n_t, 2, 1)))
    z = clean.passes[:, :, None, :] * np.exp(1j * (0.6 + np.pi - np.radians(17))) + np.array([1, -1])[:, None] * leak
    z = z * np.exp(1j * np.radians(rng.normal(0, 3, (n_p, n_t, 2, 1)))) + rng.normal(0, 1.2, (n_p, n_t, 2, nb, 2)) @ [1, 1j]
    np.savez(tmp_path / "r.npz", scans=z.mean(axis=-1) / 1e3, scan_trains=z / 1e3, taus_s=TAU, echo_t=clean.t.ravel(), kind="inversion", recovery_s=5.0)
    run = tm.load(tmp_path / "r.npz")
    assert abs(run.angle_deg) == pytest.approx(17, abs=4)
    s, own, common = tm.amplitudes(run)
    assert common > 0.6                                         # the leak's scatter is there
    assert np.sqrt(s.var(axis=0, ddof=1).mean()) < 0.6 * common         # and mostly gone from the amplitudes
    m, q = tm.process(run)
    assert q["t1_s"] == pytest.approx(2.5, rel=0.05) and m.peaks[0].x1 == pytest.approx(2.5, rel=0.08) and m.peaks[0].x2 == pytest.approx(0.4, rel=0.08)


def test_joined_runs_must_be_alike():
    a = made_up("inversion", [(30.0, 2.5, 0.32)], 0.5, passes=2)
    b = tm.Run(a.kind, a.tau, a.t, 1.2 * a.passes, 5.0, 1.2 * a.leak)       # the same run at a higher gain
    j = tm.join([a, b])
    assert j.passes.shape[0] == 4 and np.allclose(j.passes[:2], j.passes[2:]) and np.allclose(j.passes[0], 1.1 * a.passes[0])
    with pytest.raises(SystemExit):
        tm.join([a, made_up("saturation", [(30.0, 2.5, 0.32)], 1.0, passes=2)])


def test_the_inversion_efficiency_is_found(monkeypatch):
    monkeypatch.syspath_prepend(str(pathlib.Path(tm.__file__).parent))
    import inversion_compare as ic
    for c in (0.51, 0.68):
        run = made_up("inversion", [(31.0, 2.4, 0.45)], c, own=0.5, common=0.3)
        _, _, p, e, x = ic.fit(run)
        assert p[2] == pytest.approx(c, abs=0.03) and p[1] == pytest.approx(2.4, rel=0.05) and x < 4
