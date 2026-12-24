"""Coherence pathways: echo times, receiver phases and the phase-cycle check."""

from __future__ import annotations

import pytest

from nmr_ad3 import pathways as pw

TAU = 65e-6


def cpmg_times(k: int) -> tuple[float, ...]:
    return (0.0,) + tuple(TAU + 2 * TAU * j for j in range(k))


def test_hahn_and_cpmg_echoes_refocus_where_they_should():
    assert pw.refocus_time((0.0, TAU), (1, -1)) == pytest.approx(2 * TAU)
    for k in (1, 2, 3, 4):
        assert pw.cpmg_orders(k)[-1] == -1
        assert pw.refocus_time(cpmg_times(k), pw.cpmg_orders(k)) == pytest.approx(2 * TAU * k)
    assert pw.refocus_time((0.0, TAU), (0, -1)) is None         # the 180's own FID: no echo
    assert pw.refocus_time((0.0, TAU), (-1, -1)) is None        # dephasing the wrong way


def test_hahn_echo_phase_is_two_refocusing_minus_excitation():
    assert pw.phase_deg((1, -1), (30.0, 100.0)) == pytest.approx((-30 + 200) % 360)


def test_pap_cyclops_keeps_cpmg_and_cancels_offset_and_am_leak():
    steps, leak = [], []
    for rot in (0, 90, 180, 270):
        for inv in (False, True):
            p90 = rot + (180 if inv else 0)
            steps.append((p90, rot + 90, rot + 90, rot + 90))
            leak.append(rot)                 # the muted 90 slot: its pattern phase, no gate sign
    for k in (1, 2, 3):
        st = [s[:k + 1] for s in steps]
        chk = pw.check_cycle(st, cpmg_times(k), pw.cpmg_orders(k), pseudo={"offset": [0.0] * 8, "am_leak": leak},
                             also_wanted=pw.cpmg_wanted)
        assert chk.ok, chk.problems
        assert pw.receiver_phases(st, pw.cpmg_orders(k)) == [(rot + (180 if inv else 0)) % 360 for rot in (0, 90, 180, 270) for inv in (False, True)]


def test_a_cycle_without_pap_keeps_the_am_leak():
    steps = [(rot, rot + 90) for rot in (0, 90, 180, 270)]
    chk = pw.check_cycle(steps, cpmg_times(1), pw.cpmg_orders(1), pseudo={"am_leak": [0, 90, 180, 270]})
    assert not chk.ok and chk.survivors[0].name == "am_leak" and chk.survivors[0].weight == pytest.approx(1)


def test_a_cycle_of_the_180s_alone_loses_the_even_echoes():
    """Alternating the refocusing phase by 90 deg moves the odd echoes by 180 but not the even
    ones: a receiver that follows echo 1 cancels echo 2."""
    steps = [(0.0, 90.0, 90.0), (0.0, 180.0, 180.0)]
    rx = pw.receiver_phases([s[:2] for s in steps], pw.cpmg_orders(1))
    chk = pw.check_cycle(steps, cpmg_times(2), pw.cpmg_orders(2), rx=rx, also_wanted=pw.cpmg_wanted)
    assert not chk.ok and chk.wanted == pytest.approx(0, abs=1e-9)


def test_cpmg_stimulated_pathways_count_as_signal_and_survive():
    steps = [(p90, 90.0, 90.0) for p90 in (0.0, 180.0)]
    chk = pw.check_cycle(steps, cpmg_times(2), pw.cpmg_orders(2), also_wanted=pw.cpmg_wanted)
    assert chk.ok and chk.checked >= 1          # (+1, 0, -1) refocuses at the second echo too
