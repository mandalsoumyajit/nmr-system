"""Split-segment preparations (nmr_ad3/prep.py): the compiled preparation, the device-timed gap as
the simulated runtime plays it, a reload that comes too late, and T1 by inversion and saturation
recovery end to end; and the fixed matched-filter template the sweeps rely on."""

from __future__ import annotations

import math
import pathlib
import sys
from dataclasses import replace

import numpy as np
import pytest

from nmr_ad3 import AD3, cpmg, prep
from nmr_ad3 import record as rec
from nmr_ad3.mock import MockDeviceSpec, MockDWF

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_cpmg import _fake_scans  # noqa: E402

P = cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=60, n_scans=2, phase_cycle="pap", synthetic_echo=0.5,
                    synthetic_t2_s=50e-3, ramp_s=0.8e-6, repetition_s=2.0)


def mock(**kw):
    dwf = MockDWF([MockDeviceSpec()])
    dwf.ai_loop_gain = 0.5
    for k, v in kw.items():
        setattr(dwf, k, v)
    return AD3(dwf=dwf, sleep=dwf.sleep, config=0).open(), dwf


def test_the_preparations_compile_to_their_pulses_and_the_gap():
    seq = cpmg.compile_cpmg(P)
    inv = prep.compile_prep(prep.Preparation("inversion", 0.05), seq)
    assert np.flatnonzero(inv.gate).tolist() == [1] and inv.run_s == pytest.approx(seq.period_s)
    assert inv.wait_s == pytest.approx(seq.c180_s + 0.05 - seq.c90_s - prep.AO2_LATENCY_S)
    sat = prep.compile_prep(prep.Preparation("saturation", 0.05), seq)
    assert np.flatnonzero(sat.gate).tolist() == [2 * k for k in prep.COMB_PERIODS]        # all in the 90 slot
    assert sat.pulse_centres_s[-1] == pytest.approx(seq.c90_s + prep.COMB_PERIODS[-1] * seq.period_s)
    assert np.array_equal(inv.carrier, seq.carrier(seq.steps[0]))


def test_the_preparations_refuse_what_cannot_be_played():
    seq = cpmg.compile_cpmg(P)
    for kw, needle in (({"kind": "inversion", "tau_s": 0.004}, "min_gap_s"),
                       ({"kind": "saturation", "tau_s": 0.05, "comb_periods": (0, 5, 10)}, "must all differ"),
                       ({"kind": "cosy", "tau_s": 0.05}, "is not one of")):
        with pytest.raises(prep.PrepError, match=needle):
            prep.compile_prep(prep.Preparation(**kw), seq)
    with pytest.raises(prep.PrepError, match="repetition_s"):
        prep.compile_prep(prep.Preparation("inversion", 1.98), seq)
    pgse = cpmg.compile_cpmg(replace(P, hahn_periods=160, n_echoes=200,
                                     gradient=cpmg.GradientLobes(current_a=3.0, delta_s=2e-3)))
    with pytest.raises(prep.PrepError, match="W2 as its timer"):
        prep.compile_prep(prep.Preparation("inversion", 0.05), pgse)


def test_the_gap_is_device_timed_and_the_acquisition_starts_on_w2():
    ad3, dwf = mock()
    seq = cpmg.compile_cpmg(P, cpmg.read_limits(ad3))
    seg = prep.compile_prep(prep.Preparation("inversion", 0.03), seq)
    seen = {"w1": []}
    real_cfg, real_trig = dwf._FDwfAnalogOutConfigure, dwf._FDwfDeviceTriggerPC

    def spy(h, ch, start):
        ok = real_cfg(h, ch, start)
        if ch.value == 0 and start.value and 0 in dwf._ao_started_at:
            seen["w1"].append(dwf._ao_started_at[0])
        return ok

    def trig(h):
        ok = real_trig(h)
        seen["prep"] = dwf._ao_started_at[0]
        seen["fire"] = dwf.handles[ad3.hdwf.value].ao2_fire_at
        return ok

    dwf._FDwfAnalogOutConfigure, dwf._FDwfDeviceTriggerPC = spy, trig
    s = cpmg.acquire_scan(ad3, seq, seq.steps[0], rec.Recorder(ad3), seg)
    assert s.report.ok and s.reload_s is not None and s.reload_s < seg.wait_s
    assert seen["fire"] - seen["prep"] == pytest.approx(seg.wait_s)
    assert seen["w1"][-1] == pytest.approx(seen["fire"])                     # the acquisition's W1 on W2's start
    tau = (seen["fire"] + seq.c90_s) - (seen["prep"] + seg.pulse_centres_s[-1])
    assert tau == pytest.approx(0.03, abs=0.2e-6)
    ad3.close()


def test_a_reload_that_comes_too_late_is_refused():
    ad3, dwf = mock(status_poll_s=0.02)                  # each status poll costs 20 ms of device time
    seq = cpmg.compile_cpmg(replace(P, max_retries=1), cpmg.read_limits(ad3))
    seg = prep.compile_prep(prep.Preparation("inversion", 0.012), seq)
    with pytest.raises(rec.RecordError, match="re-armed"):
        cpmg.acquire_scan(ad3, seq, seq.steps[0], rec.Recorder(ad3), seg)
    st = ad3.status()
    assert st.dio_levels["AD3_SPI_CS"] == 1 and st.dio_levels["AD3_GRAD_EN"] == 0
    ad3.close()


@pytest.mark.parametrize("kind,efficiency", [("inversion", 2.0), ("saturation", 1.0)])
def test_t1_by_recovery_end_to_end(kind, efficiency):
    ad3, dwf = mock(ai_noise_v=2e-3, ai_start_jitter_ticks=7)
    taus = [0.012, 0.03, 0.08, 0.2, 0.5, 1.2]
    res = prep.run_t1(ad3, P, kind, taus, synthetic_t1_s=0.25)
    assert res.t1_s == pytest.approx(0.25, abs=max(4 * res.t1_err_s, 2e-3)), res.describe()
    assert res.efficiency == pytest.approx(efficiency, rel=0.02)
    if kind == "inversion":
        assert res.signal_v[0] < 0 < res.signal_v[-1]                        # the inverted points keep their sign
    assert all(c.ok for pt in res.points for c in pt.pulse_checks)
    assert all(r is not None for pt in res.points for r in pt.reload_s)
    ad3.close()


def test_a_fixed_template_measures_weak_echoes_without_bias():
    """A matched filter normalised to the peak of a template estimated from weak, noisy echoes reads
    their amplitude high (the noisy peak is high); a sweep therefore integrates every point with
    its strongest point's template."""
    p = cpmg.CPMGParams(n_echoes=100, n_scans=2, phase_cycle="pap", reference="none")
    seq = cpmg.compile_cpmg(p)
    clean = cpmg.process(seq, _fake_scans(seq, 0.005, 1e3, 0j, 0.0, np.random.default_rng(5)))
    own, fixed = [], []
    for s in range(20):
        scans = _fake_scans(seq, 0.005, 1e3, 0j, 0.002, np.random.default_rng(1000 + s))
        for out, tpl in ((own, None), (fixed, clean.template)):
            res = cpmg.process(seq, scans, tpl)
            out.append((res.echoes * np.exp(1j * math.radians(res.phase_deg - clean.phase_deg))).real[:10].mean())
    truth = clean.echoes.real[:10].mean()
    assert np.mean(fixed) == pytest.approx(truth, abs=3 * np.std(fixed) / math.sqrt(20))
    assert np.mean(own) > truth * 1.04                                      # the self-template's bias, as found
