"""The CPMG experiment: the compiler and its validator, the T/R frames against the pulses, the
instruments as the simulated runtime plays them, the processing, and whole experiments with
synthetic echoes through the W1 -> CH1 loopback the mock models."""

from __future__ import annotations

import math
from ctypes import c_int

import numpy as np
import pytest

from nmr_ad3 import AD3
from nmr_ad3 import cpmg
from nmr_ad3 import pathways as pw
from dataclasses import replace
from nmr_ad3 import dwf_api as api
from nmr_ad3 import hardware as hw
from nmr_ad3 import record as rec
from nmr_ad3 import tr_switch as trs
from nmr_ad3.fit import FitError, fit_exponential
from nmr_ad3.mock import MockDeviceSpec, MockDWF

LINES = {n: hw.DIO_BY_NAME[n].dio for n in cpmg.TR_LINES}


def open_mock(config: int = 5, **kw) -> tuple[AD3, MockDWF]:
    dwf = MockDWF([MockDeviceSpec()])
    for k, v in kw.items():
        setattr(dwf, k, v)
    return AD3(dwf=dwf, sleep=dwf.sleep, config=config).open(), dwf


# --- the compiler ----------------------------------------------------------------------------
def test_nominal_sequence_is_coherent_and_laid_out_by_quarters():
    seq = cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=300))
    m, P = seq.samples_per_period, seq.period_s
    assert m % (2 * seq.tr.divider) == 0 and m <= 16_384
    assert seq.f_tx_hz * P == pytest.approx(seq.cycles_per_period, abs=1e-6)       # whole cycles per period
    assert abs(seq.f_tx_hz - 18.292e6) <= 0.5 / P
    assert seq.c90_s == pytest.approx(P / 4, abs=8e-9) and seq.c180_s == pytest.approx(3 * P / 4, abs=8e-9)
    assert np.allclose(seq.echo_centres_s - seq.c90_s, P * np.arange(1, 301))
    g = seq.gate
    assert len(g) == 2 * 301 and g[0] == 1 and g[1] == 1 and g[2] == 0 and g[-2] == 0 and g[-1] == 0
    assert np.all(g[1:-1:2] == 1) and np.all(g[2::2] == 0)
    car = seq.carrier(seq.steps[0])
    s90, n90 = seq.p90
    s180, n180 = seq.p180
    assert np.count_nonzero(car) == n90 + n180 and np.all(car[:s90] == 0) and np.all(car[s90 + n90:s180] == 0)
    # the pattern's phase at each pulse is the one programmed: project on the carrier
    k = np.arange(m)
    ph = 2 * np.pi * seq.cycles_per_period * k / m
    for (first, n), want in ((seq.p90, seq.steps[0].phase90_deg), (seq.p180, seq.steps[0].phase180_deg)):
        z = (car[first:first + n] * np.exp(-1j * ph[first:first + n])).sum()
        assert math.degrees(np.angle(z)) == pytest.approx(want, abs=0.5)


def test_validator_lists_every_reason_at_once():
    p = cpmg.CPMGParams(echo_spacing_s=200e-6, n_echoes=5000, n_scans=3, phase_cycle="cyclops", tr_lead_s=0.2e-6,
                        reference="loopback", divider=15, tx_amplitude_v=6.0)
    with pytest.raises(cpmg.SequenceError) as e:
        cpmg.compile_cpmg(p)
    text = " ".join(e.value.problems)
    for needle in ("carrier samples", "gate points", "whole number of cyclops", "t_ON", "record link", "W1's",
                   "repetition_s"):
        assert needle in text, needle


def test_validator_refuses_a_period_too_short_for_the_pulses_and_frames():
    probs, _, _ = cpmg.check(cpmg.CPMGParams(echo_spacing_s=20e-6))
    text = " ".join(probs)
    assert "second half" in text and "TX duty" in text and "clamped" in text


def test_validator_refuses_a_buffer_configuration_that_cannot_hold_the_period():
    ad3, _ = open_mock(config=1)
    lim = cpmg.read_limits(ad3)
    assert (lim.carrier_samples, lim.am_samples, lim.do_bits, lim.do_clock_hz) == (4096, 2048, 2048, 125e6)
    with pytest.raises(cpmg.SequenceError, match="carrier samples"):
        cpmg.compile_cpmg(cpmg.CPMGParams(), lim)
    ad3.close()
    ad3, _ = open_mock(config=0)
    assert cpmg.read_limits(ad3) == cpmg.HardwareLimits()
    ad3.close()
    ad3, _ = open_mock(config=5)
    lim = cpmg.read_limits(ad3)
    assert (lim.carrier_samples, lim.am_samples, lim.ai_buffer) == (16384, 8192, 8192)
    _, warns, _ = cpmg.check(cpmg.CPMGParams(n_echoes=4000, repetition_s=1.0), lim)
    assert any("AnalogIn buffer holds 1.0 ms" in w for w in warns)
    with pytest.raises(cpmg.SequenceError, match="gate points"):
        cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=4000, repetition_s=1.0))      # configuration 0: 1,023 at most
    ad3.close()


def test_phase_cycles_keep_the_echo_on_the_receiver():
    """For a CPMG echo the phase is 2 phi_180 - phi_90 (+ a constant): the receiver phase of every
    step must follow it, so the steps add."""
    p = cpmg.CPMGParams(phase_cycle="pap_cyclops", n_scans=8)
    steps = cpmg.cycle_steps(p)
    assert len(steps) == 8 and len({(s.rotation_deg, s.invert_90) for s in steps}) == 8
    rel = {round((2 * s.phase180_deg - s.phase90_deg - s.receiver_deg) % 360, 6) for s in steps}
    assert len(rel) == 1
    inv = [s for s in steps if s.invert_90]
    assert all((s.phase90_deg - s.rotation_deg) % 360 == 180 for s in inv)


# --- T/R -------------------------------------------------------------------------------------
def test_tr_frames_switch_round_each_180_and_keep_off_the_echo():
    seq = cpmg.compile_cpmg(cpmg.CPMGParams())
    tr = seq.tr
    fdo = seq.fs / tr.divider
    frames = trs.decode(tr.lines["AD3_SPI_CS"], tr.lines["AD3_SPI_SCLK"], tr.lines["AD3_SPI_SDI"])
    assert [w for _, w in frames] == [trs.frame(trs.TX), trs.frame(trs.RX)]
    tx_rise, rx_rise = frames[0][0] / fdo, frames[1][0] / fdo
    s180, e180 = seq.p180[0] / seq.fs, (seq.p180[0] + seq.p180[1]) / seq.fs
    assert s180 - tx_rise - cpmg.DO_LATENCY_S >= trs.T_ON_MAX_S + cpmg.T_ON_MARGIN_S
    assert rx_rise >= e180 + seq.params.rx_delay_s - 1e-12
    gate = tr.lines["AD3_TR_GATE"]
    hi = np.flatnonzero(gate)
    assert hi[0] / fdo == pytest.approx(tx_rise) and (hi[-1] + 1) / fdo >= rx_rise + seq.params.clamp_release_s - 1e-12
    w = seq.params.window
    assert seq.c90_s + w / 2 <= tr.tx_frame_start_s                # no SPI clocking during the echo
    assert seq.c90_s - w / 2 + seq.period_s >= tr.clamp_off_s       # the clamp is open over it
    pre = trs.decode(tr.preframe["AD3_SPI_CS"], tr.preframe["AD3_SPI_SCLK"], tr.preframe["AD3_SPI_SDI"])
    assert [w for _, w in pre] == [trs.frame(trs.TX)]
    assert 1 / (2 * seq.params.sclk_half_bits / fdo) <= seq.params.sclk_max_hz


def test_the_mock_plays_the_frames_and_pulses_together_and_hands_the_lines_back():
    ad3, dwf = open_mock()
    seq = cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=6), cpmg.read_limits(ad3))
    step = seq.steps[0]
    cpmg.program_w1(ad3, seq, step)
    cpmg.program_tr(ad3, seq)
    st = ad3.status()
    assert st.dio_levels["AD3_GRAD_EN"] == 0 and st.dio_levels["AD3_SPI_CS"] == 1      # DigitalOut's idle: safe
    t_pre = dwf.do_runs[-1]["start"]
    assert ad3.dwf.FDwfDeviceTriggerPC(ad3.hdwf)
    t0 = dwf._ao_started_at[0]
    assert dwf.do_runs[-1]["start"] == t0 and t_pre < t0
    fdo = seq.fs / seq.tr.divider
    t = np.concatenate([t_pre + (np.arange(int((t0 - t_pre) * fdo)) + 0.5) / fdo,       # mid-bit samples
                        t0 + (np.arange(int((seq.run_s + 20e-6) * fdo)) + 0.5) / fdo])
    lv = dwf.digital_out_levels(t, tuple(LINES.values()))
    frames = trs.decode(lv[LINES["AD3_SPI_CS"]], lv[LINES["AD3_SPI_SCLK"]], lv[LINES["AD3_SPI_SDI"]])
    words = [w for _, w in frames]
    assert words[0] == trs.frame(trs.TX) and t[frames[0][0]] < t0          # the pre-frame, before the run
    run_frames = [(t[i] - t0, w) for i, w in frames[1:]]
    assert len(run_frames) == 2 * seq.n_periods
    pulses = [q for q in seq.pulses(step) if q.kind == "180"]
    for k, q in enumerate(pulses):
        tx = run_frames[2 * k]
        rx = run_frames[2 * k + 1]
        assert tx[1] == trs.frame(trs.TX) and rx[1] == trs.frame(trs.RX)
        assert q.start_s - tx[0] >= trs.T_ON_MAX_S + cpmg.T_ON_MARGIN_S - 1 / fdo
        assert rx[0] >= q.end_s
    # W1: output only inside the programmed pulses (and nothing after the run)
    tw = np.arange(int(seq.run_s * seq.fs) + 2000) / seq.fs
    v = dwf.w1_volts(ad3.hdwf.value, tw)
    inside = np.zeros(len(tw), bool)
    for q in seq.pulses(step):
        inside |= (tw >= q.start_s - 1e-12) & (tw < q.end_s - 1e-12)
    assert np.all(v[~inside] == 0) and np.abs(v[inside]).max() == pytest.approx(seq.params.tx_amplitude_v, rel=1e-3)
    assert np.abs(v[inside]).max() > 0
    ad3.safe_state()
    st = ad3.status()
    assert all(st.dio_levels[n] == hw.DIO_BY_NAME[n].safe_level for n in st.dio_levels)
    ad3.close()


# --- the processing --------------------------------------------------------------------------
def _fake_scans(seq: cpmg.CPMGSequence, amp: float, t2: float, artefact: complex, noise: float,
                rng: np.random.Generator) -> list[cpmg.ScanData]:
    """IQ as the receiver would give it: echoes that follow the cycle, a phase-locked artefact that
    does not (ring-down, the carrier AM leaves), each scan rotated by a random start phase."""
    fs_out = 125e6 / 15 / 6
    t = np.arange(int(seq.record_s * fs_out)) / fs_out
    out = []
    for i in range(seq.params.n_scans):
        step = seq.steps[i % len(seq.steps)]
        start = rng.uniform(-np.pi, np.pi)
        z = np.zeros(len(t), complex)
        for c, tk in zip(seq.echo_centres_s, seq.echo_times_s):
            z += amp * math.exp(-tk / t2) * np.exp(-0.5 * ((t - c) / 1.5e-6) ** 2)
        z = z * np.exp(1j * math.radians(step.receiver_deg)) + artefact
        z = (z + noise * (rng.normal(size=len(t)) + 1j * rng.normal(size=len(t)))) * np.exp(1j * start)
        rep_ = rec.StreamReport(len(t), len(t), 0, 0, (), len(t), 0, 0.0, 0.0, 1, "done", "")
        out.append(cpmg.ScanData(step, z.astype(np.complex64), t, start, None, None, rep_, 1))
    return out


@pytest.mark.parametrize("integration", ["box", "matched"])
def test_processing_cancels_what_the_cycle_does_not_flip_and_fits_t2(integration):
    p = cpmg.CPMGParams(n_echoes=150, n_scans=8, phase_cycle="pap_cyclops", reference="none", integration=integration)
    seq = cpmg.compile_cpmg(p)
    rng = np.random.default_rng(3)
    res = cpmg.process(seq, _fake_scans(seq, 0.01, 8e-3, artefact=0.02 + 0.01j, noise=0.002, rng=rng))
    assert res.fit is not None
    assert res.fit.t_s == pytest.approx(8e-3, abs=4 * res.fit.t_err_s)
    assert abs(res.echoes.imag).max() < 5 * res.noise_v                  # phased onto +real
    # the artefact is 2x the first echo and does not flip: it must be gone from the sum
    assert np.abs(res.echoes.real[-20:]).mean() < 0.01 * math.exp(-res.echo_times_s[-20] / 8e-3) + 5 * res.noise_v
    one = cpmg.process(seq, _fake_scans(seq, 0.01, 8e-3, artefact=0.02 + 0.01j, noise=0.002, rng=rng)[:1])
    assert abs(one.echoes.real[-1] - res.echoes.real[-1]) > 0.005           # a single step keeps it


def test_fit_exponential_recovers_its_parameters_with_honest_errors():
    rng = np.random.default_rng(7)
    t = np.linspace(0, 50e-3, 120)
    hits = 0
    for _ in range(40):
        y = 2.0 * np.exp(-t / 12e-3) + 0.1 + rng.normal(0, 0.02, len(t))
        f = fit_exponential(t, y, sigma=0.02, offset=True)
        hits += abs(f.t_s - 12e-3) < f.t_err_s
    assert 20 <= hits <= 36                    # ~68 % inside one sigma
    f = fit_exponential(t, 2.0 * np.exp(-t / 12e-3))
    assert f.t_s == pytest.approx(12e-3, rel=1e-9) and f.amplitude == pytest.approx(2.0, rel=1e-9)
    with pytest.raises(FitError):
        fit_exponential(t[:2], t[:2])


# --- whole experiments on the simulated runtime ----------------------------------------------
def test_cpmg_end_to_end_recovers_the_synthetic_t2_through_random_start_phases():
    ad3, dwf = open_mock(ai_start_jitter_ticks=7, ai_noise_v=2e-3, ai_loop_gain=0.5)
    p = cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=200, n_scans=8, phase_cycle="pap_cyclops",
                        synthetic_echo=0.05, synthetic_t2_s=10e-3, ramp_s=0.8e-6)
    res = cpmg.run_cpmg(ad3, p)
    assert res.fit.t_s == pytest.approx(10e-3, abs=max(4 * res.fit.t_err_s, 2e-4))
    assert len(set(np.round(res.reference_deg, 1))) > 2                 # the start phases did differ
    assert all(c.ok for c in res.pulse_checks), [c.problems for c in res.pulse_checks]
    assert all(r.ok for r in res.reports) and res.attempts == [1] * 8
    assert res.snr > 20
    # scans agree once referenced: every scan's first echo within noise of the mean
    first = res.echoes_per_scan[:, 0]
    assert np.abs(first - first.mean()).max() < 0.15 * abs(first.mean())
    ad3.close()


def test_cpmg_with_the_loopback_reference():
    ad3, dwf = open_mock(ai_start_jitter_ticks=7, ai_noise_v=1e-3, ai_loop_gain=0.5)
    p = cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=100, n_scans=2, reference="loopback", divider=22,
                        synthetic_echo=0.05, synthetic_t2_s=5e-3, ramp_s=0.8e-6)
    res = cpmg.run_cpmg(ad3, p)
    assert res.params.record_channels == (0, 4)
    assert res.fit.t_s == pytest.approx(5e-3, abs=max(4 * res.fit.t_err_s, 1e-4))
    assert all(c.ok for c in res.pulse_checks) and all(len(c.rows) >= 1 for c in res.pulse_checks)
    ad3.close()


def test_a_scan_whose_stream_slipped_is_repeated():
    ad3, dwf = open_mock()
    dwf.ai_lost = {5000: 64}
    real = dwf._FDwfDeviceTriggerPC
    calls = []

    def trigger(h):
        calls.append(1)
        if len(calls) == 2:
            dwf.ai_lost.clear()           # the fault hits the first attempt only
        return real(h)

    dwf._FDwfDeviceTriggerPC = trigger
    res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=20, n_scans=2, synthetic_echo=0.05))
    assert res.attempts == [2, 1] and all(r.ok for r in res.reports)
    dwf.ai_lost = {5000: 64}
    with pytest.raises(rec.RecordError, match="no whole stream"):
        cpmg.run_cpmg(ad3, cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=20, n_scans=2, max_retries=1))
    st = ad3.status()                     # and the device is back in its safe state
    assert all(st.dio_levels[n] == hw.DIO_BY_NAME[n].safe_level for n in st.dio_levels)
    ad3.close()


def test_pap_inverts_the_90_by_its_gate_so_the_am_leak_of_the_muted_90_cancels():
    """AM at -100 % leaves -69 dBc of the carrier: the gated-off 90's window leaks into every later
    period where the echoes are.  Inverted in the gate, the leak keeps its phase and PAP removes it;
    without PAP it sits under every echo and lengthens T2 (bench: 20 ms programmed, 23 ms fitted)."""
    seq = cpmg.compile_cpmg(cpmg.CPMGParams(phase_cycle="pap", synthetic_echo=0.05))
    a, b = seq.steps
    assert np.array_equal(seq.carrier(a), seq.carrier(b))            # the pattern does not change
    ga, gb = seq.gate_for(a), seq.gate_for(b)
    assert ga[0] == 1 and gb[0] == -1 and np.array_equal(ga[1::2], gb[1::2]) and np.array_equal(ga[2::2], -gb[2::2])
    assert [q.phase_deg for q in seq.pulses(b) if q.kind == "90"] == [180.0]
    fits = {}
    for cycle in ("pap", "cyclops"):
        n = 4 if cycle == "cyclops" else 2
        ad3, dwf = open_mock(ai_loop_gain=0.5, w1_am_floor=2e-3 - cpmg.GATE_CLOSED)        # -54 dBc left, to show it plainly
        res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=500, n_scans=n, phase_cycle=cycle,
                                                 synthetic_echo=0.05, synthetic_t2_s=20e-3, ramp_s=0.8e-6))
        fits[cycle] = res.fit.t_s
        ad3.close()
    assert fits["pap"] == pytest.approx(20e-3, rel=0.01)
    assert fits["cyclops"] > 20e-3 * 1.05
    warns = " ".join(cpmg.compile_cpmg(cpmg.CPMGParams(phase_cycle="cyclops", n_scans=4)).warnings)
    assert "no PAP" in warns and "AM leak" in warns
    assert not any("keeps" in w for w in cpmg.compile_cpmg(cpmg.CPMGParams(phase_cycle="pap_cyclops", n_scans=8)).warnings)


# --- the gate program and the first on-grid preparation ---------------------------------------
def test_the_receiver_phase_comes_from_the_pathway_and_equals_the_old_rule():
    for cyc, n in (("none", 1), ("pap", 2), ("cyclops", 4), ("pap_cyclops", 8)):
        for st in cpmg.cycle_steps(cpmg.CPMGParams(phase_cycle=cyc, n_scans=n)):
            assert st.receiver_deg == pytest.approx((st.rotation_deg + (180 if st.invert_90 else 0)) % 360)


def test_the_program_refuses_what_the_tr_frames_cannot_give():
    ok = (cpmg.SlotPulse(0, "90", "excite"), cpmg.SlotPulse(0, "180", "refocus"))
    assert cpmg.program_problems(ok) == []
    late = ok + (cpmg.SlotPulse(3, "90", "excite"),)
    assert any("RX there" in m for m in cpmg.program_problems(late))
    assert any("share one gate cell" in m for m in cpmg.program_problems(ok + (cpmg.SlotPulse(0, "180", "refocus"),)))


def test_a_hahn_delay_puts_the_first_echo_at_two_tau1_and_the_train_after_it():
    m, n = 40, 30
    seq = cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=n, hahn_periods=m, synthetic_echo=0.5))
    P = seq.period_s
    assert seq.n_periods == 2 * m + n + 1 and len(seq.gate) == 2 * seq.n_periods
    tau1 = (m + 0.5) * P
    assert seq.echo_times_s[0] == pytest.approx(2 * tau1 + P / 2 - P / 2, abs=1e-12)          # 2 tau1 = (2m + 1) P
    assert np.allclose(np.diff(seq.echo_times_s), P)
    pulses = seq.pulses(seq.steps[0])
    assert [q.period for q in pulses[:3]] == [0, m, 2 * m + 1] and pulses[1].kind == "180"
    assert pulses[1].centre_s - pulses[0].centre_s == pytest.approx(tau1, abs=8e-9)
    # every echo is where its coherence pathway refocuses
    for k in (1, 2, 3):
        before = [q for q in pulses if q.centre_s < seq.echo_centres_s[k - 1]]
        t = pw.refocus_time(tuple(q.centre_s for q in before), pw.cpmg_orders(len(before) - 1))
        assert t == pytest.approx(seq.echo_centres_s[k - 1], abs=10e-9)
    # the gate: the delay periods closed, synthetic echoes only in the echoes' 90 cells
    g = seq.gate
    assert g[0] == 1 and g[2 * m + 1] == 1 and not g[1:2 * m + 1:2].any() and not g[2 * m + 3:4 * m + 2:2].any()
    assert np.flatnonzero(g[2::2]).tolist() == [j - 1 for j in seq.echo_periods]
    assert all(c.ok for c in seq.cycle_check())


def test_the_hahn_delay_spends_the_gate_budget():
    with pytest.raises(cpmg.SequenceError, match="Hahn delay need"):
        cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=900, hahn_periods=100))


def test_cpmg_after_a_hahn_delay_end_to_end():
    ad3, dwf = open_mock(ai_start_jitter_ticks=7, ai_noise_v=2e-3, ai_loop_gain=0.5)
    p = cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=150, n_scans=4, phase_cycle="pap", hahn_periods=40,
                        synthetic_echo=0.5, synthetic_t2_s=20e-3, ramp_s=0.8e-6)
    res = cpmg.run_cpmg(ad3, p)
    assert res.echo_times_s[0] == pytest.approx(81 * res.sequence["echo_spacing_s"])
    assert res.fit.t_s == pytest.approx(20e-3, abs=max(4 * res.fit.t_err_s, 1e-4))
    assert all(c.ok for c in res.pulse_checks), [c.problems for c in res.pulse_checks]
    ad3.close()


# --- PGSE: the gradient lobes in the Hahn delay ------------------------------------------------
LOBES = cpmg.GradientLobes(current_a=4.0, delta_s=2e-3, start_s=0.6e-3)


def test_pgse_lobes_are_identical_and_symmetric_about_the_180():
    seq = cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=200, hahn_periods=160, gradient=LOBES))
    g = seq.grad
    en, clamp = g.lines["AD3_GRAD_EN"], g.lines["AD3_IDLE_CLAMP"]
    assert len(en) == len(clamp) == g.bits_per_period <= 2048 and g.repetition == 2
    tau1 = (2 * 160 + 1) * seq.samples_per_period / 2 / seq.fs
    assert g.bits_per_period * g.divider / seq.fs == pytest.approx(tau1, abs=1e-12)          # exactly tau1 of pattern
    hi = np.flatnonzero(en)
    assert np.all(np.diff(hi) == 1) and len(hi) * g.divider / seq.fs == pytest.approx(g.delta_s)
    assert not clamp[hi].any() and clamp[: hi[0]].all()                  # precharged before, released for the lobe
    pulses = seq.pulses(seq.steps[0])
    p90, p180 = pulses[0], pulses[1]
    (a1, _), (a2, _) = g.lobes_s
    assert a1 - p90.centre_s == pytest.approx(a2 - p180.centre_s, abs=10e-9)       # the same offset from each pulse
    assert a2 - a1 == pytest.approx(g.big_delta_s) == pytest.approx(tau1)
    assert g.b_s_per_m2 == pytest.approx(cpmg.stejskal_tanner_b(4.0 * hw.GRAD_T_PER_M_PER_A, g.delta_eff_s, tau1))
    gamma, G, d, D = 2.6752218744e8, 4.0 * 89.42e-3, g.delta_eff_s, tau1
    assert g.b_s_per_m2 == pytest.approx(gamma ** 2 * G ** 2 * d ** 2 * (D - d / 3), rel=1e-12)
    assert g.w2_v == pytest.approx(4.0 / 0.90)


def test_pgse_validator_refuses_what_the_driver_cannot_do():
    for lobes, hahn, needle in ((replace(LOBES, current_a=5.0), 160, "set-point's cap"),
                                (replace(LOBES, start_s=0.2e-3), 160, "precharge the bootstrap"),
                                (LOBES, 20, "before the 180 starts"),
                                (LOBES, 0, "need a Hahn delay")):
        with pytest.raises(cpmg.SequenceError, match=needle):
            cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=200, hahn_periods=hahn, gradient=lobes))
    with pytest.raises(cpmg.SequenceError, match="gradient duty"):
        cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=200, hahn_periods=160, gradient=LOBES, repetition_s=0.3))


def test_the_mock_plays_the_lobes_once_each_and_w2_holds_the_set_point():
    ad3, dwf = open_mock(config=0)
    seq = cpmg.compile_cpmg(cpmg.CPMGParams(n_echoes=50, hahn_periods=160, gradient=LOBES), cpmg.read_limits(ad3))
    cpmg.program_w2(ad3, seq)
    cpmg.program_w1(ad3, seq, seq.steps[0])
    cpmg.program_tr(ad3, seq)
    assert dwf.analog_out_v(ad3.hdwf.value, hw.W2) == pytest.approx(seq.grad.w2_v)
    st = ad3.status()
    assert st.dio_levels["AD3_GRAD_EN"] == 0 and st.dio_levels["AD3_SPI_CS"] == 1
    assert ad3.dwf.FDwfDeviceTriggerPC(ad3.hdwf)
    t0 = dwf._ao_started_at[0]
    t = t0 + (np.arange(int(seq.run_s / 2e-6)) + 0.5) * 2e-6
    lv = dwf.digital_out_levels(t, (8, 9))
    en, clamp = lv[8].astype(np.int8), lv[9].astype(np.int8)
    rises = (t[1:][np.diff(en) == 1] - t0)
    falls = (t[1:][np.diff(en) == -1] - t0)
    (a1, _), (a2, _) = seq.grad.lobes_s
    assert rises == pytest.approx([a1, a2], abs=2e-6) and len(falls) == 2
    assert falls - rises == pytest.approx([seq.grad.delta_s] * 2, abs=4e-6)
    assert not en[t - t0 > 2 * seq.grad.big_delta_s].any()                # nothing after the two periods
    assert clamp[(t - t0 > 0.01e-3) & (t - t0 < 0.5e-3)].all()            # precharging before lobe 1
    # after its two repetitions a channel holds its FIRST bit until the run ends (the bench AD3 does,
    # spikes/s9_do_timer_bench.py): IDLE_CLAMP's first bit is 1, so it stays asserted, GRAD_EN low
    late = (t - t0 > 2 * seq.grad.big_delta_s + 1e-4) & (t - t0 < seq.run_s - 1e-4)
    assert clamp[late].all() and not en[late].any()
    ad3.safe_state()
    assert dwf.analog_out_v(ad3.hdwf.value, hw.W2) == 0.0
    ad3.close()


def test_pgse_sweep_recovers_the_synthetic_diffusion_coefficient():
    ad3, dwf = open_mock(config=0, ai_noise_v=2e-3, ai_loop_gain=0.5, ai_start_jitter_ticks=7)
    p = cpmg.CPMGParams(tx_amplitude_v=0.4, n_echoes=200, n_scans=2, phase_cycle="pap", hahn_periods=160,
                        gradient=LOBES, synthetic_echo=0.5, synthetic_t2_s=50e-3, synthetic_diffusion_m2_s=2.3e-9,
                        ramp_s=0.8e-6)
    res = cpmg.run_pgse(ad3, p, [0.0, 2.0, 3.0, 4.0])
    assert res.b_s_per_m2[0] == 0 and np.all(np.diff(res.b_s_per_m2) > 0)
    assert res.d_m2_s == pytest.approx(2.3e-9, rel=0.03), res.describe()
    assert all(c.ok for pt in res.points for c in pt.pulse_checks)
    ad3.close()


def test_a_closed_gate_is_written_as_the_value_that_silences_w1():
    data, gate = cpmg.w1_arrays(np.zeros(4), np.array([1.0, 0.0, -1.0, 0.0]))
    assert list(gate) == [1.0, cpmg.GATE_CLOSED, -1.0, cpmg.GATE_CLOSED] and list(data) == [0.0] * 4
    assert list(cpmg.w1_arrays(data, gate)[1]) == list(gate)            # already converted: untouched
