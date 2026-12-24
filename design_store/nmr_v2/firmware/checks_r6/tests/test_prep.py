"""Split-segment preparations (nmr_ad3/prep.py): the compiled preparation, the device-timed gap as
the simulated runtime plays it, a reload that comes too late, and T1 by inversion and saturation
recovery end to end; and the fixed matched-filter template the sweeps rely on."""

from __future__ import annotations

import math
import pathlib
import sys
import time
from dataclasses import replace

import numpy as np
import pytest

from nmr_ad3 import AD3, cpmg, prep
from nmr_ad3 import dwf_api as api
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


def test_a_sweep_gives_the_spins_their_recovery_before_every_scan(monkeypatch):
    """Spins need the wait a loopback does not: before a delay's first scan, and before a scan that is
    repeated because its stream was not whole (it excited the spins all the same)."""
    ad3, dwf = mock()
    starts = []
    real = dwf.FDwfDeviceTriggerPC

    def now():                                                  # the mock's waits, and the host's own time beside them
        return dwf.clock_s + time.monotonic()

    monkeypatch.setattr(dwf, "FDwfDeviceTriggerPC", lambda h: (starts.append(now()), real(h))[1], raising=False)
    taus, rec_s = [0.02, 0.5], 1.5
    prep.run_t1(ad3, P, "inversion", taus + [0.1, 0.2], recovery_s=rec_s)
    order = [0.5, 0.5, 0.2, 0.2, 0.1, 0.1, 0.02, 0.02]
    assert len(starts) == len(order)
    train = P.n_echoes * P.echo_spacing_s
    for a, b, tau in zip(starts, starts[1:], order):
        assert b - a >= (rec_s + tau + train) - 0.05                 # less the difference between two scans' arming
    # a lost page: the repeat waits as well
    starts.clear()
    dwf.ai_lost = {2000: 5}
    monkeypatch.setattr(dwf, "FDwfDeviceTriggerPC", lambda h: (starts.append(now()), len(starts) > 1 and dwf.ai_lost.clear(), real(h))[2], raising=False)
    res = cpmg.run_cpmg(ad3, replace(P, repetition_s=3.0, max_retries=2))
    assert sum(res.attempts) == 3 and len(starts) == 3
    assert min(np.diff(starts)) >= 2.9
    ad3.close()


def test_t1_from_the_whole_train_over_several_passes_and_a_gap_past_ten_seconds():
    ad3, dwf = mock(ai_noise_v=2e-3)
    taus = [0.012, 0.3, 1.0, 2.0, 4.0, 12.0]
    kw = dict(synthetic_t1_s=2.5, recovery_s=0.5, passes=2)
    few = prep.run_t1(ad3, P, "inversion", taus, n_sum=1, **kw)
    res = prep.run_t1(ad3, P, "inversion", taus, train_weighted=True, **kw)
    assert res.t1_s == pytest.approx(2.5, abs=max(4 * res.t1_err_s, 0.03)), res.describe()
    assert res.passes_v.shape == (2, 6) and np.allclose(res.passes_v.mean(axis=0), res.signal_v)
    assert res.s_inf_v == pytest.approx(few.s_inf_v * math.exp(P.echo_spacing_s / 50e-3), rel=0.03)     # the amplitude at t = 0
    assert res.t1_err_s < few.t1_err_s / 3                                # 60 echoes against one
    ad3.close()


def test_the_signal_read_along_the_leak_does_not_see_the_scans_phase_errors():
    """A leak four times the signal, 15 deg from it, each scan's phase wrong by 3 deg rms: as measured on v1."""
    rng = np.random.default_rng(3)
    s = 30.0 * np.array([-0.45, -0.2, 0.3, 0.8, 1.0])
    leak, v = 120.0 * np.exp(0.7j), np.exp(1j * (0.7 + math.radians(15)))
    err = np.exp(1j * np.radians(rng.normal(0, 3, (40, 5, 2))))
    pairs = (s[None, :, None] * v + np.array([1, -1]) * leak) * err
    got, cos = prep.along_leak(pairs, ref=4)
    plain = (pairs.mean(axis=2) * np.conj(v)).real
    assert abs(cos) == pytest.approx(math.cos(math.radians(15)), abs=0.06)
    assert np.allclose(got.mean(axis=0), s, atol=0.35)                       # signed, and on scale
    assert got.std(axis=0).mean() < 0.35 * plain.std(axis=0).mean()
    # 45 deg between them: the angle is the set-up's, so it must not carry each pair's phase error into the scale
    v45 = np.exp(1j * (0.7 + math.radians(45)))
    wide, _ = prep.along_leak((s[None, :, None] * v45 + np.array([1, -1]) * leak) * err, ref=4)
    assert (wide / wide.mean(axis=0)[4]).std(axis=0)[4] < 0.04
    alone, cos0 = prep.along_leak(np.repeat((s * v)[None, :, None], 2, axis=2), ref=4)      # no leak: read along itself
    assert cos0 == 0.0 and np.allclose(alone, s)
    across, cos1 = prep.along_leak(s[None, :, None] * v + np.array([1, -1]) * 120j * v, ref=4)      # leak at 90 deg: the same
    assert cos1 == 0.0 and np.allclose(across, s)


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


def test_the_t2_store_preparation_cycles_its_storing_pulse_against_the_receiver():
    seq = cpmg.compile_cpmg(P)
    seg = prep.compile_prep(prep.Preparation("t2_store", 0.05, n1=4), seq)
    assert seg.n_steps == 2 and seg.receivers_deg == (0.0, 180.0)
    for g, sign in zip(seg.gates, (1.0, -1.0)):
        assert np.flatnonzero(g).tolist() == [0, 1, 3, 5, 7, 8]          # 90, four 180s, the storing 90
        assert g[8] == sign and g[0] == 1.0
    assert seg.pulse_centres_s == pytest.approx((seq.c90_s + 4 * seq.period_s,))
    assert seg.wait_s == pytest.approx(seg.pulse_centres_s[-1] + 0.05 - seq.c90_s - prep.AO2_LATENCY_S)
    with pytest.raises(prep.PrepError, match="n1 >= 1"):
        prep.compile_prep(prep.Preparation("t2_store", 0.05, n1=0), seq)
    ad3, _ = mock()
    with pytest.raises(cpmg.SequenceError, match="preparation's 2 steps"):
        cpmg.run_cpmg(ad3, P, prep=prep.Preparation("t2_store", 0.05, n1=4))    # 2 scans: one storing sign only
    ad3.close()


def test_t2t2_end_to_end_cancels_the_t1_recovery_and_is_separable():
    """Synthetic: no exchange, so the matrix is a product, and both trains read the programmed T2.
    The magnetization that recovers by T1 during t_mix (here 18 % of it) would put an offset on the
    first train's decay; the storing pulse's sign cycled with the receiver removes it."""
    ad3, _ = mock(ai_noise_v=2e-3, ai_start_jitter_ticks=7)
    p = replace(P, n_scans=4)
    res = prep.run_t2t2(ad3, p, [1, 10, 30, 60, 100], 0.05, synthetic_t2_s=50e-3, synthetic_t1_s=0.25)
    assert res.t2_first_s == pytest.approx(0.05, abs=max(4 * res.t2_first_err_s, 1e-3)), res.describe()
    assert res.t2_second_s == pytest.approx(0.05, abs=max(4 * res.t2_second_err_s, 1e-3)), res.describe()
    assert res.separable > 0.999
    assert res.signal_v.shape == (5, p.n_echoes)
    assert all(c.ok for pt in res.points for c in pt.pulse_checks)
    ad3.close()


PS = replace(P, n_echoes=60, n_scans=8, ste_periods=20, repetition_s=1.0)
LOBES = cpmg.GradientLobes(current_a=2.0, delta_s=1e-3, start_s=0.6e-3)


def test_pgste_compiles_one_digitalout_run_that_times_the_gap():
    seq = cpmg.compile_cpmg(PS)
    seg = prep.compile_pgste(prep.Preparation("pgste", 0.05, gradient=LOBES), seq)
    j, fs = PS.ste_periods, seq.fs
    assert seg.n_steps == 4 and seg.receivers_deg == (0.0, 180.0, 180.0, 0.0)
    for g, (s1, s2) in zip(seg.gates, prep.PGSTE_SIGNS):
        assert np.flatnonzero(g).tolist() == [0, 2 * j] and (g[0], g[2 * j]) == (s1, s2)
    assert seg.big_delta_s == pytest.approx(j * seq.period_s + 0.05, abs=seg.lobes.divider / fs)
    assert round(seg.big_delta_s * fs) % seg.lobes.divider == 0          # lobe 2 exactly Delta after lobe 1
    assert seg.lobes.b_s_per_m2 == pytest.approx(cpmg.stejskal_tanner_b(seg.lobes.g_t_per_m, seg.lobes.delta_eff_s,
                                                                         seg.big_delta_s))
    edge = seg.do_init[prep.MARKER_DIO] / fs
    assert edge + prep.DETECTOR_LAG_S == pytest.approx(seg.big_delta_s, abs=1 / fs)
    # each T/R pattern starts on a bit where every line holds TX, and resumes the frame on time
    first = {n: seg.do_lines[n][0] for n in cpmg.TR_LINES}
    assert first == {"AD3_SPI_CS": 1, "AD3_SPI_SCLK": 0, "AD3_SPI_SDI": 0, "AD3_TR_GATE": 1}
    k = int(round(seq.tr.tx_edge_s * fs / seq.tr.divider))
    assert np.array_equal(seg.do_lines["AD3_TR_GATE"], np.roll(seq.tr.lines["AD3_TR_GATE"], -k))
    assert seg.do_init["AD3_TR_GATE"] == round(seg.big_delta_s * fs) + (k + 1) * seq.tr.divider


def test_pgste_refuses_what_cannot_be_played():
    seq = cpmg.compile_cpmg(PS)
    with pytest.raises(prep.PrepError, match="before 90_2"):
        prep.compile_pgste(prep.Preparation("pgste", 0.05, gradient=replace(LOBES, delta_s=2.5e-3)), seq)
    with pytest.raises(prep.PrepError, match="needs its gradient lobes"):
        prep.compile_pgste(prep.Preparation("pgste", 0.05), seq)
    with pytest.raises(prep.PrepError, match="ste_periods >= 1"):
        prep.compile_pgste(prep.Preparation("pgste", 0.05, gradient=LOBES), cpmg.compile_cpmg(replace(PS, ste_periods=0)))
    with pytest.raises(prep.PrepError, match="follows only a pgste"):
        prep.compile_prep(prep.Preparation("inversion", 0.05), seq)
    with pytest.raises(cpmg.SequenceError, match="no Hahn delay"):
        cpmg.compile_cpmg(replace(PS, hahn_periods=3))


def test_the_pgste_cycle_keeps_the_stimulated_echo_and_cancels_the_rest(monkeypatch):
    seq = cpmg.compile_cpmg(PS)
    seg = prep.compile_pgste(prep.Preparation("pgste", 0.05, gradient=LOBES), seq)
    checks = seg.cycle_check(seq)
    assert all(c.ok for c in checks) and all(c.wanted == pytest.approx(1.0) for c in checks), checks
    # made to fail: 90_1 and 90_2 inverted together only, so their product never changes
    monkeypatch.setattr(prep, "PGSTE_SIGNS", ((1.0, 1.0), (-1.0, -1.0)))
    bad = prep.compile_pgste(prep.Preparation("pgste", 0.05, gradient=LOBES), seq).cycle_check(seq)
    assert any("recovered in the storage" in pr for c in bad for pr in c.problems)


def test_pgste_holds_tx_through_the_preparation_and_fires_on_the_marker():
    ad3, dwf = mock()
    seq = cpmg.compile_cpmg(PS, cpmg.read_limits(ad3))
    seg = prep.compile_pgste(prep.Preparation("pgste", 0.05, gradient=LOBES), seq)
    starts = []
    real_cfg = dwf._FDwfAnalogOutConfigure

    def spy(h, ch, start):
        ok = real_cfg(h, ch, start)
        if ch.value == 0 and start.value and 0 in dwf._ao_started_at:
            starts.append(dwf._ao_started_at[0])
        return ok

    dwf._FDwfAnalogOutConfigure = spy
    t0 = dwf.clock_s
    s = cpmg.acquire_scan(ad3, seq, seq.steps[0], rec.Recorder(ad3), seg, 0)
    run = dwf.do_runs[-1]
    w1 = starts[-1]
    assert w1 - run["start"] == pytest.approx(seg.big_delta_s, abs=20e-9)     # the acquisition's W1 on the marker
    tr = {n: hw_dio(n) for n in cpmg.TR_LINES}
    t = run["start"] + np.linspace(0, seg.big_delta_s - 1e-6, 2000)
    lv = dwf.digital_out_levels(t, tuple(tr.values()))
    assert lv[tr["AD3_TR_GATE"]].all() and lv[tr["AD3_SPI_CS"]].all()        # clamped and deselected throughout
    assert not lv[tr["AD3_SPI_SCLK"]].any()
    # from the gap's end the frames are the acquisition's own, against W1 as in a plain scan
    fdo = seq.fs / seq.tr.divider
    tt = run["start"] + seg.big_delta_s + (np.arange(seq.tr.bits_per_period, 3 * seq.tr.bits_per_period) + 0.5) / fdo
    got = dwf.digital_out_levels(tt, (tr["AD3_TR_GATE"],))[tr["AD3_TR_GATE"]]
    assert np.array_equal(got, np.tile(seq.tr.lines["AD3_TR_GATE"], 2))
    assert s.reload_s is not None and t0 < w1
    ad3.close()


def hw_dio(name):
    from nmr_ad3 import hardware as hw
    return hw.DIO_BY_NAME[name].dio


def test_pgste_end_to_end_measures_d():
    ad3, _ = mock(ai_noise_v=2e-3, ai_start_jitter_ticks=7)
    res = prep.run_pgste(ad3, PS, LOBES, [0.0, 1.0, 2.0, 3.0, 4.0], 0.05, synthetic_d_m2_s=2.3e-9, synthetic_t1_s=0.25)
    assert res.d_m2_s == pytest.approx(2.3e-9, abs=max(4 * res.d_err_m2_s, 0.02e-9)), res.describe()
    assert res.signal_v[0] > res.signal_v[-1] > 0
    assert all(c.ok for pt in res.points for c in pt.pulse_checks)
    assert all(r is not None for pt in res.points for r in pt.reload_s)
    ad3.close()


def test_the_mock_digitalout_and_detector_follow_the_bench():
    """Bench S9: after its repetitions a channel holds its FIRST bit (a pattern 1 at both ends could
    not tell that from its last); a start delay stretches the first bit, once; and a W1 armed on an
    unconfigured detector starts at once."""
    from ctypes import c_double, c_int, c_ubyte, c_uint
    ad3, dwf = mock()
    h = ad3.hdwf
    dwf.FDwfDigitalOutReset(h)
    for dio, bits, init in ((4, [0, 1, 1], 0), (6, [1, 0, 0], 2500)):
        c = c_int(dio)
        dwf.FDwfDigitalOutEnableSet(h, c, c_int(1))
        dwf.FDwfDigitalOutTypeSet(h, c, c_int(1))
        dwf.FDwfDigitalOutDividerSet(h, c, c_uint(1250))
        if init:
            dwf.FDwfDigitalOutDividerInitSet(h, c, c_uint(init))
        buf = (c_ubyte * 1)(sum(b << i for i, b in enumerate(bits)))
        dwf.FDwfDigitalOutDataSet(h, c, buf, c_uint(3))
        dwf.FDwfDigitalOutRepetitionSet(h, c, c_uint(1))
    dwf.FDwfDigitalOutRunSet(h, c_double(200e-6))
    dwf.FDwfDigitalOutTriggerSourceSet(h, c_ubyte(1))
    dwf.FDwfDigitalOutConfigure(h, c_int(1))
    dwf.FDwfDeviceTriggerPC(h)
    t0 = dwf.do_runs[-1]["start"]
    lv = dwf.digital_out_levels(t0 + np.array([5, 15, 25, 35, 45, 60, 150]) * 1e-6, (4, 6))
    assert lv[4].tolist() == [0, 1, 1, 0, 0, 0, 0]                          # as the bench AD3's DIO7
    assert lv[6].tolist() == [1, 1, 0, 0, 1, 1, 1]                          # as its DIO6
    dwf.FDwfDigitalInReset(h)
    seq = cpmg.compile_cpmg(P, cpmg.read_limits(ad3))
    now = dwf.clock_s
    cpmg.load_w1(ad3, seq.carrier(seq.steps[0]), seq.gate, seq.run_s, 0.4, seq.fs, api.TRIGSRC_DETECTOR_DIGITAL_IN)
    assert dwf._ao_started_at[0] == pytest.approx(now, abs=0.1)
    ad3.close()
