"""v2's split sequences: the gap timed by DigitalOut and DigitalIn's detector, because v2's W2 is the
gradient drivers' PWM carrier (docs/AFE_v2_Controller.md section 9).  v1's tests (test_prep.py) are
unchanged and still pass: the default timer is v1's, W2's wait."""

from __future__ import annotations

import pathlib
import sys
from dataclasses import replace

import numpy as np
import pytest

from nmr_ad3 import cpmg, prep
from nmr_ad3 import dwf_api as api
from nmr_ad3 import hardware as hw
from nmr_ad3 import record as rec

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_prep import P, mock  # noqa: E402


def test_v1_keeps_w2_as_its_timer_by_default():
    seq = cpmg.compile_cpmg(P)
    assert prep.Preparation("inversion", 0.05).timer == "w2"
    seg = prep.compile_prep(prep.Preparation("inversion", 0.05), seq)
    assert isinstance(seg, prep.PrepSegment) and seg.trigger == api.TRIGSRC_ANALOG_OUT_2


@pytest.mark.parametrize("kw", [dict(kind="inversion", tau_s=0.05), dict(kind="saturation", tau_s=0.05),
                                dict(kind="t2_store", tau_s=0.05, n1=4)])
def test_v2_compiles_a_digitalout_timed_gap(kw):
    seq = cpmg.compile_cpmg(P)
    v1 = prep.compile_prep(prep.Preparation(**kw), seq)
    seg = prep.compile_prep(prep.Preparation(**kw, timer=prep.V2_TIMER), seq)
    fs = seq.fs
    assert isinstance(seg, prep.TimedPrepSegment) and seg.trigger == api.TRIGSRC_DETECTOR_DIGITAL_IN
    # the same preparation as v1's: its pulses, its cycle, its receiver
    assert all(np.array_equal(a, b) for a, b in zip(seg.gates, v1.gates)) and seg.receivers_deg == v1.receivers_deg
    assert seg.pulse_centres_s == v1.pulse_centres_s and seg.run_s == v1.run_s
    # tau to a tick: the acquisition's W1 starts at wait, the marker rises the detector's lag before it
    assert seg.wait_s + seq.c90_s - seg.pulse_centres_s[-1] == pytest.approx(kw["tau_s"], abs=1 / fs)
    assert seg.do_init[prep.MARKER_DIO] / fs + prep.DETECTOR_LAG_S == pytest.approx(seg.wait_s, abs=1 / fs)
    # each T/R pattern starts on a bit where every line holds TX, and resumes the frame on time
    first = {n: seg.do_lines[n][0] for n in cpmg.TR_LINES}
    assert first == {"AD3_SPI_CS": 1, "AD3_SPI_SCLK": 0, "AD3_SPI_SDI": 0, "AD3_TR_GATE": 1}
    k = int(round(seq.tr.tx_edge_s * fs / seq.tr.divider))
    assert np.array_equal(seg.do_lines["AD3_TR_GATE"], np.roll(seq.tr.lines["AD3_TR_GATE"], -k))
    assert seg.do_init["AD3_TR_GATE"] == round(seg.wait_s * fs) + (k + 1) * seq.tr.divider
    # nothing but the T/R lines and the marker: no gradient line, and W2 is not part of it
    assert set(seg.do_lines) == set(cpmg.TR_LINES) | {prep.MARKER_DIO}


def test_v2_refuses_what_cannot_be_played():
    seq = cpmg.compile_cpmg(P)
    with pytest.raises(prep.PrepError, match="is not one of"):
        prep.compile_prep(prep.Preparation("inversion", 0.05, timer="w3"), seq)
    with pytest.raises(prep.PrepError, match="min_gap_s"):
        prep.compile_prep(prep.Preparation("inversion", 0.004, timer="digital"), seq)
    with pytest.raises(prep.PrepError, match="repetition_s"):
        prep.compile_prep(prep.Preparation("inversion", 1.98, timer="digital"), seq)
    pgse = cpmg.compile_cpmg(replace(P, hahn_periods=160, n_echoes=200,
                                     gradient=cpmg.GradientLobes(current_a=3.0, delta_s=2e-3)))
    with pytest.raises(prep.PrepError, match="gradient controller"):
        prep.compile_prep(prep.Preparation("inversion", 0.05, timer="digital"), pgse)


def test_v2_never_touches_w2_and_starts_the_acquisition_on_the_marker():
    """The preparation and its gap leave W2 alone.  (The scan's safe state, after it, still puts W1
    and W2 to 0 V as v1's does: keeping v2's carrier running through it is the device layer's change,
    with the carrier itself, AFE_v2_Controller.md section 9.)"""
    ad3, dwf = mock()
    seq = cpmg.compile_cpmg(P, cpmg.read_limits(ad3))
    seg = prep.compile_prep(prep.Preparation("inversion", 0.03, timer="digital"), seq)
    w2_calls, starts, in_safe = [], [], [False]
    real_safe = ad3.safe_state

    def safe(*a, **kw):
        in_safe[0] = True
        try:
            return real_safe(*a, **kw)
        finally:
            in_safe[0] = False

    ad3.safe_state = safe
    for name in [n for n in dir(dwf) if n.startswith("_FDwfAnalogOut")]:
        real = getattr(dwf, name)

        def spy(*a, _real=real, _name=name):
            ch = getattr(a[1], "value", None) if len(a) > 1 else None
            if ch == hw.W2 and not in_safe[0]:
                w2_calls.append(_name)
            ok = _real(*a)
            if _name == "_FDwfAnalogOutConfigure" and ch == hw.W1 and a[2].value and 0 in dwf._ao_started_at:
                starts.append(dwf._ao_started_at[0])
            return ok

        setattr(dwf, name, spy)
    s = cpmg.acquire_scan(ad3, seq, seq.steps[0], rec.Recorder(ad3), seg)
    assert s.report.ok and s.reload_s is not None and s.reload_s < seg.wait_s
    assert w2_calls == []                                                   # W2 is the carrier's, untouched
    run = dwf.do_runs[-1]
    assert starts[-1] - run["start"] == pytest.approx(seg.wait_s, abs=20e-9)  # the acquisition's W1 on the marker
    tau = (starts[-1] + seq.c90_s) - (run["start"] + seg.pulse_centres_s[-1])
    assert tau == pytest.approx(0.03, abs=0.2e-6)
    tr = {n: hw.DIO_BY_NAME[n].dio for n in cpmg.TR_LINES}
    t = run["start"] + np.linspace(0, seg.wait_s - 1e-6, 2000)
    lv = dwf.digital_out_levels(t, tuple(tr.values()))
    assert lv[tr["AD3_TR_GATE"]].all() and lv[tr["AD3_SPI_CS"]].all()     # clamped and deselected throughout
    assert not lv[tr["AD3_SPI_SCLK"]].any()
    ad3.close()


def test_v2_t1_by_inversion_recovery_end_to_end():
    ad3, _ = mock(ai_noise_v=2e-3, ai_start_jitter_ticks=7)
    taus = [0.012, 0.03, 0.08, 0.2, 0.5, 1.2]
    res = prep.run_t1(ad3, P, "inversion", taus, synthetic_t1_s=0.25, timer=prep.V2_TIMER)
    assert res.t1_s == pytest.approx(0.25, abs=max(4 * res.t1_err_s, 2e-3)), res.describe()
    assert res.efficiency == pytest.approx(2.0, rel=0.02)
    assert res.signal_v[0] < 0 < res.signal_v[-1]
    assert all(c.ok for pt in res.points for c in pt.pulse_checks)
    assert all(r is not None for pt in res.points for r in pt.reload_s)
    ad3.close()
