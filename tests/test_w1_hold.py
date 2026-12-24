"""DIO12, the line that keeps W1 connected through the 90 on the adapter that switches W1 off in receive
(ad3_adapter_board.py passes W1 while TR_GATE or DIO12 is high): every pulse of every sequence gets
through, and W1 is off in every echo window."""

from __future__ import annotations

import pathlib
import sys
from dataclasses import replace

import numpy as np
import pytest

from nmr_ad3 import calib, cpmg, prep
from nmr_ad3 import hardware as hw
from nmr_ad3 import record as rec

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_prep import LOBES, PS, P, mock  # noqa: E402

TR_GATE = hw.DIO_BY_NAME["AD3_TR_GATE"].dio
SWITCH_ON_S, SWITCH_OFF_S = 0.22e-6, 0.30e-6        # the adapter's, worst case (its schematic's note)
LATE_S = cpmg.DO_LATENCY_S


def w1_enabled(dwf, t):
    lv = dwf.digital_out_levels(np.asarray(t).ravel(), (TR_GATE, hw.W1_HOLD_DIO))
    return (lv[TR_GATE] | lv[hw.W1_HOLD_DIO]).astype(bool)


def test_the_line_is_not_one_of_the_afes():
    assert hw.W1_HOLD_DIO not in {line.dio for line in hw.DIO_LINES} | {prep.MARKER_DIO}


SEQUENCES = {
    "cpmg": (P, None), "cpmg equal pulses": (replace(P, t90_s=10e-6, t180_s=10e-6), None), "cpmg short": (replace(P, t90_s=2.5e-6), None),
    "hahn": (replace(P, hahn_periods=20), None),
    "pgse": (replace(P, hahn_periods=160, n_echoes=200, gradient=cpmg.GradientLobes(current_a=3.0, delta_s=2e-3)), None),
    "pgste": (PS, prep.Preparation("pgste", 0.05, gradient=LOBES)),
    **{f"{k} {tm}": (P, prep.Preparation(k, 0.05, timer=tm, **kw)) for tm in prep.TIMERS
       for k, kw in (("inversion", {}), ("saturation", {}), ("t2_store", {"n1": 4}))},
}


@pytest.mark.parametrize("name", SEQUENCES)
def test_every_pulse_passes_and_w1_is_off_at_every_echo(name):
    p, pr = SEQUENCES[name]
    ad3, dwf = mock()
    seq = cpmg.compile_cpmg(p, cpmg.read_limits(ad3))
    seg = prep.compile_prep(pr, seq) if pr else None
    s = cpmg.acquire_scan(ad3, seq, seq.steps[0], rec.Recorder(ad3), seg, 0)
    assert s.report.ok
    # W1's start: the armed DigitalOut run's (a DigitalOut-timed preparation starts that run a gap earlier)
    start = dwf.do_runs[-1]["start"] + (seg.wait_s if hasattr(seg, "do_lines") else 0.0)
    pulses = [(start + q.start_s, start + q.end_s) for q in seq.pulses(seq.steps[0])]
    if seg is not None:
        for c in np.flatnonzero(seg.gates[0]):
            (a, w), t0 = (seq.p90 if c % 2 == 0 else seq.p180), start - seg.wait_s + (c // 2) * seq.period_s
            pulses.append((t0 + a / seq.fs, t0 + (a + w) / seq.fs))
    for a, b in pulses:                             # on before the pulse, with the line's latency and the switch's delay
        assert w1_enabled(dwf, np.linspace(a - SWITCH_ON_S - LATE_S, b, 200)).all(), (name, a - start)
    half = seq.params.window / 2
    t = start + np.array(seq.echo_centres_s)[:, None] + np.linspace(-half - SWITCH_OFF_S - LATE_S, half, 41)
    assert not w1_enabled(dwf, t).any()
    ad3.close()


def test_the_hold_is_one_pulse_a_run():
    ad3, dwf = mock()
    seq = cpmg.compile_cpmg(P, cpmg.read_limits(ad3))
    cpmg.acquire_scan(ad3, seq, seq.steps[0], rec.Recorder(ad3))
    run = dwf.do_runs[-1]
    t = run["start"] + (np.arange(4 * seq.tr.bits_per_period) + 0.5) * seq.tr.divider / seq.fs
    lv = dwf.digital_out_levels(t, (hw.W1_HOLD_DIO,))[hw.W1_HOLD_DIO].astype(int)
    assert np.count_nonzero(np.diff(lv) == 1) == 1 and lv[0] == lv[-1] == 0
    after = dwf.digital_out_levels(np.array([run["start"] + run["run_s"] + 1e-3]), (hw.W1_HOLD_DIO,))
    assert not after[hw.W1_HOLD_DIO].any()
    ad3.close()


def test_receive_noise_is_taken_with_w1_off_and_the_probes_s11_with_w1_on():
    ad3, dwf = mock(ai_noise_v=1e-3)
    calib.noise_spectrum(ad3, seconds=0.01, compare_clamped=False)
    run = dwf.do_runs[-1]
    assert not w1_enabled(dwf, run["start"] + np.array([1e-3, 5e-3])).any()
    calib.hold_rx(ad3, 0.05, w1_on=True)
    run = dwf.do_runs[-1]
    t = run["start"] + np.array([1e-3, 0.02])
    assert w1_enabled(dwf, t).all() and not dwf.digital_out_levels(t, (TR_GATE,))[TR_GATE].any()
    ad3.close()
