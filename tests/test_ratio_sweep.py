"""measurements/v1_bringup/scripts/ratio_sweep.py: its pulses, a run on the simulated AD3, and its analysis on made-up echoes."""
import pathlib
import sys

import numpy as np
import pytest

from nmr_ad3 import AD3, cpmg
from test_prep import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "measurements" / "v1_bringup" / "scripts"))
import ratio_sweep as rs  # noqa: E402

RATIOS = [1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.2]


def test_only_the_180_changes():
    first_open, dwf = mock()
    first_open.close()
    ad3 = AD3(dwf=dwf, sleep=dwf.sleep, config=5).open()           # the long train's memory
    lim = cpmg.read_limits(ad3)
    first = []
    for r in RATIOS:
        p = rs.params(5.0, r)
        assert cpmg.check(p, lim)[0] == [] and p.max_tx_duty == 0.10
        seq = cpmg.compile_cpmg(p, lim)
        assert seq.p180[1] / seq.fs == pytest.approx(5e-6 * r, abs=0.06e-6)
        assert seq.p90[1] / seq.fs == pytest.approx(5e-6, abs=0.06e-6)
        first.append(seq.echo_centres_s[0] - seq.c90_s)
        assert 65e-6 - p.t180 / 2 > -rs.GRID[0] + 15e-6            # the window stays clear of the pulses
    assert np.ptp(first) < 0.1e-6
    ad3.close()


def test_a_run_on_the_simulated_ad3():
    ad3, _ = mock(ai_noise_v=1e-3)
    s = rs.measure(ad3, 5.0, [1.6, 2.0], 2, progress=lambda m: None, tx_amplitude_v=0.4, n_echoes=250, signal_channel=4, divider=15,
                   synthetic_echo=0.5, synthetic_t2_s=0.5, repetition_s=0.2, reference="loopback")
    assert s.shape == (2, 2, 2, 2, len(rs.GRID)) and np.abs(s).max() > 0.05
    ad3.close()


@pytest.mark.parametrize("leak_v", [0.2, 1e-3])
def test_the_best_ratio_is_found_under_the_leak(leak_v):
    """A leak seven times the water, on top of its echo, 8 deg off from scan to scan, and a receiver gain that drifts."""
    rng = np.random.default_rng(3)
    r, block_s = np.array(RATIOS), rs.BLOCK * 130e-6
    amp = 30e-3 * (1 - 0.15 * (r - 1.6) ** 2)
    echo = np.exp(-(rs.GRID / 7e-6) ** 2 + 0.4j)
    # the 90's 5 us burst, through the demodulator's band
    f = np.fft.fftfreq(len(rs.GRID), 0.5e-6)
    burst = np.fft.ifft(np.fft.fft((np.abs(rs.GRID) <= 2.5e-6) * 1.0) * (np.abs(f) < 4e5)) * leak_v * np.exp(-0.3j)
    d = np.exp(-(np.arange(33) + 0.5) * block_s / 0.35)
    gain = np.array([1.0, 1.05, 0.93, 1.02] if leak_v > 0.1 else [1.0] * 4)[:, None, None, None]
    w = gain * amp[None, :, None, None] * d[None, None, :, None] * echo
    scans = np.stack([w + gain * burst, w - gain * burst], axis=2) * np.exp(1j * np.radians(rng.normal(0, 8, (4, len(r), 2, 1, 1))))
    scans = scans + 0.2e-3 * (rng.normal(size=scans.shape) + 1j * rng.normal(size=scans.shape))
    vals, _, b = rs.analyse(r, scans)
    assert leak_v < 0.1 or b == pytest.approx(np.abs(burst).max(), rel=0.05)
    for name in ("peak", "area", "snr"):
        y, e = vals[name]
        assert y == pytest.approx(amp / amp[5], abs=0.03) and y[5] == 1.0
        assert rs.best(r, y, e)[0] == pytest.approx(1.6, abs=0.15)
