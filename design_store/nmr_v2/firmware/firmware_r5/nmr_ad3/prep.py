"""Split-segment preparations before a CPMG acquisition: T1 by inversion or saturation recovery
(docs/Preparation_Acquisition_Sequences.md sections 3.2 and 12).

A preparation that leaves the magnetization along z needs no RF phase relation to what follows, so
it is its own W1 run, and the gap is timed by the device: W2 waits ``wait_s`` after the PC trigger
and its start (``trigsrcAnalogOut2``) starts the acquisition's W1, T/R frames and record together
(bench S5: 0.15 us after the wait, the same every time; ``spikes/s5_chain_bench.py``).  W1 is
reloaded with the acquisition inside the gap, which the host does 3-7 ms after the trigger, so a
gap must be longer than that (``min_gap_s``) and a scan whose reload came too late is repeated
(``cpmg.SegmentError``).  The switch stays in TX through the preparation (only the pre-frame is
sent before it), and the T/R frames and the record are armed before the trigger, so only W1 is
reloaded.  W2 is the timer, so a split sequence carries no gradient lobes.

v2 (the AFE v2, docs/AFE_v2_Controller.md section 9): W2 plays the gradient drivers' PWM carrier
for the whole session, so it cannot be the timer.  ``Preparation(timer="digital")`` times the gap
as PGSTE does instead: one DigitalOut run from the PC trigger holds the T/R lines in their TX state
through the preparation (a start delay holds a channel's first bit) and raises a marker on DIO3,
whose edge fires DigitalIn's detector, which starts the reloaded W1 and the record (bench S9:
0.13 us after the edge).  It never touches W2.  The default, ``timer="w2"``, is v1's timer exactly as
bench-tested; v2 passes "digital" (``V2_TIMER``).

The preparation's pulses are slot pulses of the acquisition's own carrier pattern (the same
f_TX, pulse lengths and amplitudes), gated to just the preparation's: an inversion is the 180 slot
of one period; a saturation comb is the 90 slot of several periods, unevenly spaced so that no
pair of them refocuses into an echo.  tau runs from the centre of the preparation's last pulse to
the centre of the acquisition's 90.

    res = run_t1(ad3, CPMGParams(...), "inversion", taus=[0.01, 0.03, 0.1, 0.3, 1, 3])
    print(res.describe())
"""

from __future__ import annotations

import math
from ctypes import c_double, c_int, c_ubyte, c_uint
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from . import cpmg
from . import dwf_api as api
from . import hardware as hw
from . import pathways as pw
from .fit import ExpFit, FitError, fit_exponential

AO2_LATENCY_S = 0.148e-6            # the acquisition starts this long after W2's wait (bench S5)
KINDS = ("inversion", "saturation", "t2_store", "pgste")
DETECTOR_LAG_S = 0.13e-6            # W1 starts this long after the DigitalOut edge DigitalIn's detector fires on (bench S9)
DETECTOR_RECORD_LEAD_S = 140e-9     # a record started by the detector, against a W1 started by it (provisional)
MARKER_DIO = 3                      # a spare line (no AFE line): the gap's end, for DigitalIn's detector
PGSTE_SIGNS = ((1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0))     # 90_1 and 90_2, against the receiver
COMB_PERIODS = (0, 13, 23, 30, 35, 38)   # the saturation comb's 90s, in tE periods: spacings 13, 10, 7, 5, 3
TIMERS = ("w2", "digital")          # what times a split sequence's gap: W2's wait (v1), or DigitalOut (v2)
V2_TIMER = "digital"                # v2's W2 is the gradient drivers' carrier


@dataclass(frozen=True)
class Preparation:
    kind: str                           # "inversion", "saturation" or "t2_store"
    tau_s: float                        # the preparation's last pulse to the acquisition's 90, centre to centre
    comb_periods: tuple[int, ...] = COMB_PERIODS
    n1: int = 0                         # t2_store: the first CPMG's echoes before the storing 90
    gradient: cpmg.GradientLobes | None = None   # pgste: the lobes (start_s from the run's start), one each side
    synthetic_factors: tuple[float, ...] | None = None   # bench only: each preparation step's synthetic-echo factor
    min_gap_s: float = 6e-3             # after the preparation ends (bench: W1 re-armed 3.0-3.6 ms after the trigger)
    margin_s: float = 1e-3              # W1 must be re-armed this long before the gap ends
    timer: str = "w2"                   # "w2": v1, W2's wait; "digital": v2, DigitalOut and DigitalIn's detector

    def compile(self, seq: cpmg.CPMGSequence) -> "PrepSegment":
        return compile_prep(self, seq)


@dataclass(frozen=True)
class PrepSegment:
    prep: Preparation
    carrier: np.ndarray = field(repr=False)
    gates: tuple[np.ndarray, ...] = field(repr=False)    # one per preparation cycle step
    receivers_deg: tuple[float, ...]
    run_s: float
    pulse_centres_s: tuple[float, ...]
    wait_s: float                       # W2's wait: the PC trigger to the acquisition's start
    amplitude_v: float
    rate_hz: float

    @property
    def gate(self) -> np.ndarray:
        return self.gates[0]

    @property
    def n_steps(self) -> int:
        return len(self.gates)

    @property
    def margin_s(self) -> float:
        return self.prep.margin_s

    def receiver_deg(self, k: int) -> float:
        return self.receivers_deg[k]

    def echo_factor(self, k: int) -> float:
        f = self.prep.synthetic_factors
        return 1.0 if f is None else f[k]

    @property
    def trigger(self) -> int:
        return api.TRIGSRC_ANALOG_OUT_2

    @property
    def record_lead_s(self) -> float:
        return cpmg.SPLIT_RECORD_LEAD_S

    def arm_lines(self, ad3: Any, seq: cpmg.CPMGSequence) -> None:
        """The TX pre-frame, then the T/R frames armed on W2's start."""
        cpmg.program_tr(ad3, seq, trigger=api.TRIGSRC_ANALOG_OUT_2)

    def arm(self, ad3: Any, k: int = 0) -> None:
        """W1 with the preparation (cycle step k) and W2 with the gap, both armed on the PC trigger."""
        cpmg.load_w1(ad3, self.carrier, self.gates[k], self.run_s, self.amplitude_v, self.rate_hz, api.TRIGSRC_PC)
        dwf, h, ch = ad3.dwf, ad3.hdwf, c_int(hw.W2)
        node = c_int(api.ANALOG_OUT_NODE_CARRIER)
        chk = lambda rc, what: api.check(dwf, rc, what)
        chk(dwf.FDwfAnalogOutReset(h, ch), "FDwfAnalogOutReset(W2)")
        chk(dwf.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "W2 idle")
        chk(dwf.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "W2 enable")
        chk(dwf.FDwfAnalogOutNodeFunctionSet(h, ch, node, c_ubyte(api.FUNC_DC)), "W2 function")
        chk(dwf.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(0.0)), "W2 offset")
        chk(dwf.FDwfAnalogOutWaitSet(h, ch, c_double(self.wait_s)), "W2 wait (the gap)")
        chk(dwf.FDwfAnalogOutRunSet(h, ch, c_double(1e-3)), "W2 run")
        chk(dwf.FDwfAnalogOutRepeatSet(h, ch, c_int(1)), "W2 repeat")
        chk(dwf.FDwfAnalogOutTriggerSourceSet(h, ch, c_ubyte(api.TRIGSRC_PC)), "W2 trigger")
        chk(dwf.FDwfAnalogOutConfigure(h, ch, c_int(1)), "FDwfAnalogOutConfigure(W2, the timer)")


@dataclass(frozen=True)
class TimedPrepSegment:
    """A split preparation whose gap DigitalOut times (v2, ``timer="digital"``): W1 plays the
    preparation from the PC trigger; one DigitalOut run, also from the trigger, holds the T/R lines in
    their TX state until the gap ends and then plays the acquisition's frames, and raises the marker
    on DIO3, whose edge fires DigitalIn's detector, which starts the reloaded W1 and the record.  The
    same timer as PGSTE's (bench S9), without its lobes; W2 is not touched."""
    prep: Preparation
    carrier: np.ndarray = field(repr=False)
    gates: tuple[np.ndarray, ...] = field(repr=False)
    receivers_deg: tuple[float, ...]
    run_s: float
    pulse_centres_s: tuple[float, ...]
    wait_s: float                       # the PC trigger to the acquisition's W1 start
    amplitude_v: float
    rate_hz: float
    do_lines: dict[Any, np.ndarray] = field(repr=False)
    do_own: dict[Any, tuple[int, int]] = field(repr=False)
    do_init: dict[Any, int] = field(repr=False)
    do_run_s: float = 0.0

    trigger = api.TRIGSRC_DETECTOR_DIGITAL_IN
    record_lead_s = DETECTOR_RECORD_LEAD_S

    @property
    def gate(self) -> np.ndarray:
        return self.gates[0]

    @property
    def n_steps(self) -> int:
        return len(self.gates)

    @property
    def margin_s(self) -> float:
        return self.prep.margin_s

    def receiver_deg(self, k: int) -> float:
        return self.receivers_deg[k]

    def echo_factor(self, k: int) -> float:
        f = self.prep.synthetic_factors
        return 1.0 if f is None else f[k]

    def arm_lines(self, ad3: Any, seq: cpmg.CPMGSequence) -> None:
        """The TX pre-frame, DigitalIn's detector on the marker's rising edge (configured before
        anything is armed on it: an unconfigured detector fires at once, bench S9), then the one
        DigitalOut run, armed on the PC trigger."""
        dwf, h = ad3.dwf, ad3.hdwf
        chk = lambda rc, what: api.check(dwf, rc, what)
        cpmg.tx_preframe(ad3, seq, True)
        chk(dwf.FDwfDigitalInReset(h), "FDwfDigitalInReset")
        chk(dwf.FDwfDigitalInTriggerSet(h, c_uint(0), c_uint(0), c_uint(1 << MARKER_DIO), c_uint(0)),
            "FDwfDigitalInTriggerSet (the marker's rise)")
        chk(dwf.FDwfDigitalInConfigure(h, c_int(1), c_int(0)), "FDwfDigitalInConfigure (the detector)")
        cpmg._digital_out(ad3, self.do_lines, seq.tr.divider, self.do_run_s, api.TRIGSRC_PC,
                          own=self.do_own, init=self.do_init)

    def arm(self, ad3: Any, k: int = 0) -> None:
        """W1 with the preparation (cycle step k), armed on the PC trigger."""
        cpmg.load_w1(ad3, self.carrier, self.gates[k], self.run_s, self.amplitude_v, self.rate_hz, api.TRIGSRC_PC)


class PrepError(cpmg.SequenceError):
    pass


def _tx_hold_bit(seq: cpmg.CPMGSequence, probs: list[str]) -> int:
    """The first bit of the T/R frame, from the TX edge on, where every line is in its TX hold (CS
    high, SCLK and SDI low, TR_GATE clamped): a DigitalOut-timed gap starts each T/R pattern there and
    holds it through the preparation with a start delay."""
    tr = seq.tr
    hold = (tr.lines["AD3_SPI_CS"] == 1) & (tr.lines["AD3_SPI_SCLK"] == 0) & (tr.lines["AD3_SPI_SDI"] == 0) \
        & (tr.lines["AD3_TR_GATE"] == 1)
    r_tx = int(round(tr.tx_edge_s * seq.fs / tr.divider))
    cand = [r for r in range(r_tx, tr.bits_per_period) if hold[r]] + [r for r in range(r_tx) if hold[r]]
    if not cand:
        probs.append("no bit of the T/R frame has every line in its TX hold state")
        cand = [0]
    return cand[0]


def compile_prep(prep: Preparation, seq: cpmg.CPMGSequence) -> "PrepSegment | TimedPrepSegment | PGSTESegment":
    if prep.kind == "pgste":
        return compile_pgste(prep, seq)
    probs = []
    p = seq.params
    if seq.params.ste_periods:
        probs.append("a stimulated-echo read (ste_periods) follows only a pgste preparation")
    if prep.kind not in KINDS:
        probs.append(f"preparation kind {prep.kind!r} is not one of {KINDS}")
    if prep.timer not in TIMERS:
        probs.append(f"timer {prep.timer!r} is not one of {TIMERS}")
    digital = prep.timer == "digital"
    if seq.grad is not None and digital:
        probs.append("the acquisition's gradient lobes are v1's (W2's set-point); v2's come from the gradient "
                     "controller, which the host does not drive yet (AFE_v2_Controller.md section 9)")
    elif seq.grad is not None:
        probs.append("a split sequence uses W2 as its timer, so the acquisition can carry no gradient lobes")
    if p.reference == "loopback":
        probs.append("the loopback reference is not supported after a preparation yet")
    signs = (1.0,)
    if prep.kind == "inversion":
        cells = {1: 1.0}                                    # the 180 slot of period 0
        centres = (seq.c180_s,)
    elif prep.kind == "t2_store":
        if prep.n1 < 1:
            probs.append("t2_store needs n1 >= 1 echoes before the storing 90")
        n1 = max(prep.n1, 1)
        cells = {0: 1.0}                                    # the excitation, the first train's 180s, then the
        cells.update({2 * j + 1: 1.0 for j in range(n1)})   # storing 90 in the 90 slot of period n1 (echo n1)
        cells[2 * n1] = 1.0
        centres = (seq.c90_s + n1 * seq.period_s,)
        signs = (1.0, -1.0)                                 # the storing pulse's sign, against the receiver
        duty = (n1 * seq.p180[1] + 2 * seq.p90[1]) / ((n1 + 1) * seq.samples_per_period)
        if duty > p.max_tx_duty:
            probs.append(f"the first train's TX duty {duty * 100:.1f} % exceeds max_tx_duty {p.max_tx_duty * 100:.0f} %")
    else:
        if len(prep.comb_periods) < 2 or sorted(prep.comb_periods) != list(prep.comb_periods) or prep.comb_periods[0] != 0:
            probs.append("comb_periods must be increasing from 0, at least two pulses")
        d = np.diff(prep.comb_periods)
        if len(set(d.tolist())) != len(d):
            probs.append("the comb's spacings must all differ, or pairs of its pulses refocus into echoes")
        cells = {2 * k: 1.0 for k in prep.comb_periods}
        centres = tuple(seq.c90_s + k * seq.period_s for k in prep.comb_periods)
    n_periods = (max(cells) // 2) + 1
    run = n_periods * seq.period_s
    if 2 * n_periods > seq.limits.am_samples:
        probs.append(f"the preparation needs {2 * n_periods} gate points; the AM node holds {seq.limits.am_samples}")
    if digital:
        return _compile_timed(prep, seq, cells, centres, signs, run, probs)
    wait = centres[-1] + prep.tau_s - seq.c90_s - AO2_LATENCY_S
    if wait < run + prep.min_gap_s:              # the reload can only start once W1 has played the preparation
        probs.append(f"tau = {prep.tau_s * 1e3:.2f} ms leaves a {wait * 1e3:.2f} ms gap: the preparation lasts "
                     f"{run * 1e3:.2f} ms and the host then needs {prep.min_gap_s * 1e3:.0f} ms to reload W1 (min_gap_s)")
    if p.repetition_s < wait + seq.run_s + 0.05:
        probs.append(f"repetition_s {p.repetition_s} s is shorter than the gap and the run ({(wait + seq.run_s) * 1e3:.1f} ms) "
                     "plus 50 ms")
    if prep.synthetic_factors is not None and len(prep.synthetic_factors) != len(signs):
        probs.append(f"synthetic_factors needs one factor per preparation step ({len(signs)})")
    if probs:
        raise PrepError(probs)
    gates = []
    for sg in signs:
        gate = np.zeros(2 * n_periods)
        for cell, v in cells.items():
            gate[cell] = v
        if prep.kind == "t2_store":
            gate[2 * prep.n1] = sg
        gates.append(gate)
    receivers = tuple(0.0 if sg > 0 else 180.0 for sg in signs)
    return PrepSegment(prep, seq.carrier(seq.steps[0]), tuple(gates), receivers, run, centres, wait,
                       p.tx_amplitude_v, seq.fs)


def _gates(prep: Preparation, cells: dict[int, float], signs: tuple[float, ...], n_periods: int) -> list[np.ndarray]:
    gates = []
    for sg in signs:
        gate = np.zeros(2 * n_periods)
        for cell, v in cells.items():
            gate[cell] = v
        if prep.kind == "t2_store":
            gate[2 * prep.n1] = sg
        gates.append(gate)
    return gates


def _compile_timed(prep: Preparation, seq: cpmg.CPMGSequence, cells: dict[int, float],
                   centres: tuple[float, ...], signs: tuple[float, ...], run: float,
                   probs: list[str]) -> TimedPrepSegment:
    """The DigitalOut-timed gap (v2).  The acquisition's W1 starts ``big`` system-clock ticks after
    the PC trigger, so that tau (the preparation's last pulse to the acquisition's 90) is ``tau_s`` to
    a tick (8 ns): the marker rises DETECTOR_LAG_S earlier, and the T/R frames resume from their TX
    hold bit as PGSTE's do."""
    p, fs, tr = seq.params, seq.fs, seq.tr
    if seq.limits.do_clock_hz != fs:
        probs.append("DigitalOut's clock is not the system clock: the gap cannot be counted in W1's ticks")
    big = int(round((centres[-1] + prep.tau_s - seq.c90_s) * fs))
    wait = big / fs
    if wait < run + prep.min_gap_s:              # the reload can only start once W1 has played the preparation
        probs.append(f"tau = {prep.tau_s * 1e3:.2f} ms leaves a {wait * 1e3:.2f} ms gap: the preparation lasts "
                     f"{run * 1e3:.2f} ms and the host then needs {prep.min_gap_s * 1e3:.0f} ms to reload W1 (min_gap_s)")
    if p.repetition_s < wait + seq.run_s + 0.05:
        probs.append(f"repetition_s {p.repetition_s} s is shorter than the gap and the run ({(wait + seq.run_s) * 1e3:.1f} ms) "
                     "plus 50 ms")
    if prep.synthetic_factors is not None and len(prep.synthetic_factors) != len(signs):
        probs.append(f"synthetic_factors needs one factor per preparation step ({len(signs)})")
    r = _tx_hold_bit(seq, probs)
    init_tr = big + (r + 1) * tr.divider
    if init_tr >= 2 ** 31:
        probs.append(f"the gap ({wait:.1f} s) is past DigitalOut's longest start delay (2^31 ticks)")
    if probs:
        raise PrepError(probs)
    names = cpmg.TR_LINES
    do_lines: dict[Any, np.ndarray] = {n: np.roll(tr.lines[n], -r) for n in names}
    do_lines[MARKER_DIO] = np.array([0, 1], np.uint8)
    do_own: dict[Any, tuple[int, int]] = {MARKER_DIO: (1250, 1)}     # high for 10 us, then back to low
    do_init = {n: init_tr for n in names}
    do_init[MARKER_DIO] = big - int(round(DETECTOR_LAG_S * fs))
    n_periods = (max(cells) // 2) + 1
    receivers = tuple(0.0 if sg > 0 else 180.0 for sg in signs)
    return TimedPrepSegment(prep, seq.carrier(seq.steps[0]), tuple(_gates(prep, cells, signs, n_periods)), receivers,
                            run, centres, wait, p.tx_amplitude_v, fs, do_lines, do_own, do_init,
                            wait + seq.run_s + 1e-3)


# ------------------------------------------------------------------ T1
def recovery_factor(kind: str, tau_s: float, t1_s: float) -> float:
    """The z-magnetization at tau after the preparation, as a fraction of equilibrium."""
    e = math.exp(-tau_s / t1_s)
    return 1.0 - 2.0 * e if kind == "inversion" else 1.0 - e


@dataclass
class T1Result:
    """A recovery sweep: one CPMG experiment per tau, the mean of each train's first ``n_sum``
    echoes on one common phase (so an inverted point keeps its sign), and T1 from
    S(tau) = S_inf + A exp(-tau / T1) (inversion: A ~ -2 S_inf; saturation: A ~ -S_inf)."""
    kind: str
    taus_s: np.ndarray
    signal_v: np.ndarray
    signal_err_v: np.ndarray
    t1_s: float
    t1_err_s: float
    s_inf_v: float
    a_v: float
    fit: ExpFit | None
    fit_error: str
    phase_deg: float
    points: list[cpmg.CPMGResult]                   # the first pass's
    passes_v: np.ndarray | None = None              # (passes, taus): each pass's signal
    weights: np.ndarray | None = None               # (echoes,): the train's weights, sum(w e) = the signal
    sweeps: list[list[cpmg.CPMGResult]] = field(default_factory=list)    # every pass's points

    @property
    def efficiency(self) -> float:
        """-A / S_inf: 2 for a perfect inversion, 1 for a perfect saturation."""
        return -self.a_v / self.s_inf_v if self.s_inf_v else float("nan")

    def describe(self) -> str:
        head = (f"{self.kind}-recovery CPMG: {len(self.points)} delays, {self.taus_s.min() * 1e3:.1f} ms to "
                f"{self.taus_s.max() * 1e3:.1f} ms")
        if self.fit_error:
            return head + f"\nT1 fit failed: {self.fit_error}"
        return (head + f"\nT1 = {self.t1_s * 1e3:.4g} +- {self.t1_err_s * 1e3:.2g} ms, S_inf = {self.s_inf_v * 1e3:.2f} mV, "
                f"A = {self.a_v * 1e3:.2f} mV (-A / S_inf = {self.efficiency:.3f})")


def along_leak(pairs: np.ndarray, ref: int, cos: float | None = None) -> tuple[np.ndarray, float]:
    """The signal of PAP scan pairs, immune to an error in each scan's phase.

    ``pairs`` (passes, taus, 2): each scan's train sum with the receiver phase applied, so the signal S
    adds and what does not follow the 90 (the transmitter's leak L) alternates.  Half the difference is
    L.  Where L is several times S, a phase error d of one scan leaves about d L / 2 in the pair's mean, at
    right angles to L (v1, 2026-12-24: 2-3 deg on 120-200 mV, against 30 mV of water).  So the signal is
    read along L, where that error does not show, and divided by the cosine of the angle between S and L.  That
    angle belongs to the set-up, not to a scan: ONE is fitted to all the points (S across L against S along it), so
    an error in it changes the scale of every point alike, and no time constant.

    Returns S (passes, taus), positive at the delay ``ref`` (the longest), and that cosine, with its sign, to be
    given as ``cos`` for another part of the same trains.  It is 0 when S is read along its own direction instead:
    too little leak to project on, or a leak more than 60 deg from S."""
    mean, leak = pairs.mean(axis=2), (pairs[:, :, 0] - pairs[:, :, 1]) / 2
    if cos is None:
        v = mean[:, ref].mean()
        v = v / abs(v)
        plain = (mean * np.conj(v)).real
        if np.abs(leak).mean() < abs(mean[:, ref].mean()):
            return plain, 0.0
    q = mean * np.conj(leak / np.abs(leak))
    if cos is None:
        x, y = q.real - q.real.mean(), q.imag - q.imag.mean()
        cos = float(np.cos(np.arctan2(abs((x * y).sum()), (x * x).sum())) * np.sign(q.real[:, ref].mean()))
        if abs(cos) < 0.5:                      # never an error: the measurement is already made
            return plain, 0.0
    return q.real / cos, cos


def run_t1(ad3: Any, params: cpmg.CPMGParams, kind: str, taus_s: list[float], n_sum: int = 10,
           synthetic_t1_s: float | None = None, comb_periods: tuple[int, ...] = COMB_PERIODS,
           progress: Callable[[int, cpmg.CPMGResult], Any] | None = None, timer: str = "w2",
           recovery_s: float | None = None, passes: int = 1, train_weighted: bool = False,
           project_leak: bool = False) -> T1Result:
    """Inversion or saturation recovery: one CPMG acquisition per tau, after its own preparation.
    ``recovery_s``: the wait from each train's end to the next preparation, the same for every tau
    (``repetition_s`` is then set per tau).  The train leaves the spins saturated, so a wait short of
    5 T1 only lowers the inversion's -A / S_inf: the curve is still one exponential in T1.
    ``passes``: the sweep repeated, longest tau first, then shortest first, and so on, so a steady drift
    cancels in the mean.  ``train_weighted``: every echo, weighted by the decay of the longest tau's train
    (the matched filter over the train), in place of the mean of the first ``n_sum``.
    ``project_leak`` (PAP pairs only): the signal read along the transmitter's leak (``along_leak``).
    ``synthetic_t1_s`` (W1 -> CH1 bench only) scales each point's synthetic echoes by the recovery
    factor, so the chain down to the T1 fit can be checked with no spins.  ``timer``: the gap's
    (``TIMERS``; v2 passes ``V2_TIMER``)."""
    # the longest delay first (the strongest, positive signal): its matched-filter template for the rest
    if project_leak and (params.phase_cycle != "pap" or params.n_scans % 2):
        raise PrepError(["project_leak works on the scan pairs of phase_cycle 'pap'"])
    if passes < 1:
        raise PrepError([f"passes = {passes}: at least one"])
    order = sorted(range(len(taus_s)), key=lambda k: -taus_s[k])
    sweeps: list[list[cpmg.CPMGResult]] = []
    template = None
    for n in range(passes):
        results: dict[int, cpmg.CPMGResult] = {}
        for k in (order if n % 2 == 0 else order[::-1]):
            tau = taus_s[k]
            p = params
            if synthetic_t1_s is not None:
                p = replace(p, synthetic_scale=recovery_factor(kind, tau, synthetic_t1_s))
            if recovery_s is not None:
                n_prep = comb_periods[-1] + 1 if kind == "saturation" else 1
                p = replace(p, repetition_s=recovery_s + tau + (p.n_echoes + 1 + n_prep) * p.echo_spacing_s)
            results[k] = cpmg.run_cpmg(ad3, p, prep=Preparation(kind, tau, comb_periods, timer=timer), template=template)
            if template is None:
                template = results[k].template
            if progress is not None:
                progress(k, results[k])
        sweeps.append([results[k] for k in range(len(taus_s))])
    pts = sweeps[0]
    # one phase for every point: the longest delay's (fully recovered, positive), so the sign stays
    ref = int(np.argmax(taus_s))
    phi_ref = math.radians(pts[ref].phase_deg)
    n_e = len(pts[ref].echoes)
    w = np.where(np.arange(n_e) < n_sum, 1.0, 0.0)
    if train_weighted:
        f = pts[ref].fit
        if f is None:
            raise PrepError([f"train_weighted needs the longest delay's T2 fit, which failed: {pts[ref].fit_error}"])
        w = np.exp(-pts[ref].echo_times_s / f.t_s)
    w = w / (w ** 2).sum()                          # the amplitude the weights' own shape would have
    per_pass = np.array([[float((res.echoes * np.exp(1j * (math.radians(res.phase_deg) - phi_ref))).real @ w)
                          for res in sweep] for sweep in sweeps])
    err = np.array([[res.noise_v for res in sweep] for sweep in sweeps]) * math.sqrt((w ** 2).sum())
    if project_leak:
        z = np.array([[(res.echoes_per_scan @ w) * np.exp(1j * math.radians(res.phase_deg)) for res in sweep] for sweep in sweeps])
        n_p, n_t, n_s = z.shape
        # each pair of every point is one more "pass" for the projection, then averaged
        pairs = np.moveaxis(z.reshape(n_p, n_t, n_s // 2, 2), 2, 1).reshape(n_p * (n_s // 2), n_t, 2)
        s_pairs, cos = along_leak(pairs, ref)
        per_pass = s_pairs.reshape(n_p, n_s // 2, n_t).mean(axis=1)
        err = err / abs(cos or 1.0)
    taus, s, e = np.asarray(taus_s, float), per_pass.mean(axis=0), np.sqrt((err ** 2).sum(axis=0)) / passes
    fit, err = None, ""
    t1 = t1e = s_inf = a = float("nan")
    try:
        s_inf0 = s[ref]
        a0 = (s.min() - s_inf0) if kind == "inversion" else (s.min() - s_inf0)
        guess = float(np.median(taus))
        fit = fit_exponential(taus, s, sigma=e if np.all(e > 0) else None, offset=True, p0=(a0, guess, s_inf0))
        t1, t1e, s_inf, a = fit.t_s, fit.t_err_s, fit.offset, fit.amplitude
    except (FitError, np.linalg.LinAlgError, ValueError) as exc:
        err = str(exc)
    return T1Result(kind, taus, s, e, t1, t1e, s_inf, a, fit, err, pts[ref].phase_deg, pts, per_pass, w, sweeps)


# ------------------------------------------------------------------ T2-T2
def store_factors(n1: int, te_s: float, t_mix_s: float, t2_s: float, t1_s: float) -> tuple[float, float]:
    """Synthetic-echo factors for the two storing-pulse signs, with no exchange: the stored part
    s exp(-n1 tE / T2) exp(-t_mix / T1), plus what recovers by T1 during t_mix, which does not flip."""
    stored = math.exp(-n1 * te_s / t2_s) * math.exp(-t_mix_s / t1_s)
    recovered = 1.0 - math.exp(-t_mix_s / t1_s)
    return (stored + recovered, -stored + recovered)


@dataclass
class T2T2Result:
    """A T2-T2 exchange sweep: one CPMG acquisition per n1 (the first train's length), after the
    stored magnetization has mixed for t_mix, all on one phase.  ``signal_v`` is the echo matrix
    (n1 by acquisition echo).  With no exchange it is separable, a product of the first train's decay
    and the acquisition's: ``separable`` is the leading singular value's share of the matrix's energy
    (1 for no exchange; a 2D inverse Laplace transform is the next step for real samples)."""
    n1: np.ndarray
    first_echo_times_s: np.ndarray      # n1 tE: the first train's time axis
    echo_times_s: np.ndarray            # the acquisition's
    t_mix_s: float
    signal_v: np.ndarray
    stored_v: np.ndarray                # the mean of each row's first n_sum echoes against n1
    t2_first_s: float
    t2_first_err_s: float
    t2_second_s: float
    t2_second_err_s: float
    separable: float
    fit_error: str
    points: list[cpmg.CPMGResult]

    def describe(self) -> str:
        head = (f"T2-T2: {len(self.n1)} first-train lengths ({self.n1.min()} to {self.n1.max()} echoes), "
                f"t_mix {self.t_mix_s * 1e3:.1f} ms, {self.signal_v.shape[1]} acquisition echoes")
        if self.fit_error:
            return head + f"\nfit failed: {self.fit_error}"
        return (head + f"\nT2 from the first train {self.t2_first_s * 1e3:.4g} +- {self.t2_first_err_s * 1e3:.2g} ms, "
                f"from the acquisition {self.t2_second_s * 1e3:.4g} +- {self.t2_second_err_s * 1e3:.2g} ms; "
                f"separable {self.separable:.5f}")


def run_t2t2(ad3: Any, params: cpmg.CPMGParams, n1_list: list[int], t_mix_s: float, n_sum: int = 10,
             synthetic_t2_s: float | None = None, synthetic_t1_s: float | None = None,
             progress: Callable[[int, cpmg.CPMGResult], Any] | None = None, timer: str = "w2") -> T2T2Result:
    """T2-T2 exchange: for each n1, a 90 and n1 CPMG echoes, a storing 90 at the n1-th echo, t_mix
    along z, then the CPMG acquisition.  The storing pulse's sign alternates with the receiver (so the
    magnetization that recovers by T1 during t_mix cancels): n_scans must be a whole number of the
    acquisition's cycle times two.  ``synthetic_t2_s`` / ``synthetic_t1_s`` (W1 -> CH1 bench only)
    scale each step's synthetic echoes as a sample with no exchange would.  ``timer``: the gap's
    (``TIMERS``; v2 passes ``V2_TIMER``)."""
    order = sorted(range(len(n1_list)), key=lambda k: n1_list[k])          # the shortest first train first
    results: dict[int, cpmg.CPMGResult] = {}
    template = None
    te = None
    for k in order:
        factors = None
        if synthetic_t2_s is not None and synthetic_t1_s is not None:
            if te is None:
                te = cpmg.compile_cpmg(params).period_s
            factors = store_factors(n1_list[k], te, t_mix_s, synthetic_t2_s, synthetic_t1_s)
        prep = Preparation("t2_store", t_mix_s, n1=n1_list[k], synthetic_factors=factors, timer=timer)
        results[k] = cpmg.run_cpmg(ad3, params, prep=prep, template=template)
        if template is None:
            template = results[k].template
        if progress is not None:
            progress(k, results[k])
    pts = [results[k] for k in range(len(n1_list))]
    ref = order[0]
    phi_ref = math.radians(pts[ref].phase_deg)
    rows = np.array([(res.echoes * np.exp(1j * (math.radians(res.phase_deg) - phi_ref))).real for res in pts])
    te = pts[0].sequence["echo_spacing_s"]
    n1 = np.asarray(n1_list)
    stored = rows[:, :n_sum].mean(axis=1)
    err = ""
    t2a = t2ae = t2b = t2be = float("nan")
    try:
        f = fit_exponential(n1 * te, stored)
        t2a, t2ae = f.t_s, f.t_err_s
        g = pts[ref].fit
        t2b, t2be = (g.t_s, g.t_err_s) if g else (float("nan"), float("nan"))
    except (FitError, np.linalg.LinAlgError, ValueError) as exc:
        err = str(exc)
    sv = np.linalg.svd(rows, compute_uv=False)
    sep = float(sv[0] ** 2 / (sv ** 2).sum()) if sv.size else float("nan")
    return T2T2Result(n1, n1 * te, pts[ref].echo_times_s, t_mix_s, rows, stored, t2a, t2ae, t2b, t2be, sep, err, pts)


# ------------------------------------------------------------------ PGSTE
@dataclass(frozen=True)
class STELobes:
    """PGSTE's two lobes as compiled: GRAD_EN and IDLE_CLAMP as one Delta-long DigitalOut pattern
    each, played twice from the PC trigger, so lobe 2 is exactly Delta (90_1 to 90_3) after lobe 1."""
    divider: int
    lines: dict[str, np.ndarray] = field(repr=False)
    w2_v: float
    current_a: float
    g_t_per_m: float
    delta_s: float
    delta_eff_s: float
    big_delta_s: float
    b_s_per_m2: float
    lobes_s: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class PGSTESegment:
    """A PGSTE preparation: 90_1, lobe 1 and the storing 90_2 (tau1 = j tE apart) as W1's first run;
    the gap is timed by DigitalOut, which plays from the PC trigger the lobes (Delta-long patterns,
    twice), the T/R lines (the acquisition's frames, held in their TX state until the gap ends: a
    start delay holds a channel's first bit, so each pattern starts at the TX edge, bench S9) and a
    marker on DIO3, whose edge fires DigitalIn's detector, which starts the reloaded W1 and the
    record (``trigsrcDetectorDigitalIn``).  W2 holds the lobes' set-point throughout.  The cycle is
    four steps, 90_1 and 90_2 each inverted, the receiver following their product, which keeps the
    stimulated echo and cancels what 90_3 reads of the magnetization that recovered in the storage."""
    prep: Preparation
    carrier: np.ndarray = field(repr=False)
    gates: tuple[np.ndarray, ...] = field(repr=False)
    receivers_deg: tuple[float, ...]
    run_s: float
    pulse_centres_s: tuple[float, ...]
    wait_s: float                       # the PC trigger to the acquisition's W1 start
    amplitude_v: float
    rate_hz: float
    tau1_s: float
    tau_mix_s: float                    # 90_2 to 90_3, centre to centre, as quantised
    big_delta_s: float
    lobes: STELobes
    do_lines: dict[Any, np.ndarray] = field(repr=False)
    do_own: dict[Any, tuple[int, int]] = field(repr=False)
    do_init: dict[Any, int] = field(repr=False)
    do_run_s: float = 0.0

    trigger = api.TRIGSRC_DETECTOR_DIGITAL_IN
    record_lead_s = DETECTOR_RECORD_LEAD_S

    @property
    def gate(self) -> np.ndarray:
        return self.gates[0]

    @property
    def n_steps(self) -> int:
        return len(self.gates)

    @property
    def margin_s(self) -> float:
        return self.prep.margin_s

    def receiver_deg(self, k: int) -> float:
        return self.receivers_deg[k]

    def echo_factor(self, k: int) -> float:
        f = self.prep.synthetic_factors
        return 1.0 if f is None else f[k]

    def arm_lines(self, ad3: Any, seq: cpmg.CPMGSequence) -> None:
        """W2 at the set-point, the TX pre-frame, DigitalIn's detector on the marker's rising edge
        (configured before anything is armed on it: an unconfigured detector fires at once, bench
        S9), then the one DigitalOut run, armed on the PC trigger."""
        dwf, h = ad3.dwf, ad3.hdwf
        chk = lambda rc, what: api.check(dwf, rc, what)
        ch, node = c_int(hw.W2), c_int(api.ANALOG_OUT_NODE_CARRIER)
        chk(dwf.FDwfAnalogOutReset(h, ch), "FDwfAnalogOutReset(W2)")
        chk(dwf.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "W2 idle")
        chk(dwf.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "W2 enable")
        chk(dwf.FDwfAnalogOutNodeFunctionSet(h, ch, node, c_ubyte(api.FUNC_DC)), "W2 function")
        chk(dwf.FDwfAnalogOutNodeAmplitudeSet(h, ch, node, c_double(0.0)), "W2 amplitude")
        chk(dwf.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(self.lobes.w2_v)), "W2 set-point")
        chk(dwf.FDwfAnalogOutConfigure(h, ch, c_int(1)), "FDwfAnalogOutConfigure(W2)")
        cpmg.tx_preframe(ad3, seq, True)
        chk(dwf.FDwfDigitalInReset(h), "FDwfDigitalInReset")
        chk(dwf.FDwfDigitalInTriggerSet(h, c_uint(0), c_uint(0), c_uint(1 << MARKER_DIO), c_uint(0)),
            "FDwfDigitalInTriggerSet (the marker's rise)")
        chk(dwf.FDwfDigitalInConfigure(h, c_int(1), c_int(0)), "FDwfDigitalInConfigure (the detector)")
        cpmg._digital_out(ad3, self.do_lines, seq.tr.divider, self.do_run_s, api.TRIGSRC_PC,
                          own=self.do_own, init=self.do_init)

    def arm(self, ad3: Any, k: int = 0) -> None:
        """W1 with 90_1 and 90_2 (cycle step k), armed on the PC trigger."""
        cpmg.load_w1(ad3, self.carrier, self.gates[k], self.run_s, self.amplitude_v, self.rate_hz, api.TRIGSRC_PC)

    def cycle_check(self, seq: cpmg.CPMGSequence, n_echoes: int = 3) -> list[pw.CycleCheck]:
        """The whole cycle (preparation steps x acquisition steps) against every coherence pathway
        through 90_1, 90_2, 90_3 and the train that refocuses at the first echoes: the stimulated
        echo's (the order -a after 90_1, 0 in the storage, then the train's), and every other one
        leaving 90_1 as -a and 90_3 as a, must survive whole; everything else, an instrumental
        offset, W1's AM leak and what 90_3 reads of the magnetization that recovered in the storage,
        should cancel."""
        out = []
        acq = [seq.pulses(st) for st in seq.steps]
        phi0 = acq[0][0].phase_deg                          # the 90 slot's phase in the carrier of step 0
        combos = [(s1, s2, k) for (s1, s2) in PGSTE_SIGNS for k in range(len(seq.steps))]
        rx = [(seq.steps[k].receiver_deg + (0.0 if s1 * s2 > 0 else 180.0)) % 360.0 for s1, s2, k in combos]
        for e in range(1, min(n_echoes, len(seq.echo_periods)) + 1):
            before = seq.echo_centres_s[e - 1]
            idx = [i for i, q in enumerate(acq[0]) if q.centre_s < before]
            times = self.pulse_centres_s + tuple(self.big_delta_s + acq[0][i].centre_s for i in idx)
            phases = [((phi0 + (180.0 if s1 < 0 else 0.0)) % 360.0, (phi0 + (180.0 if s2 < 0 else 0.0)) % 360.0)
                      + tuple(acq[k][i].phase_deg for i in idx) for s1, s2, k in combos]
            tail = pw.cpmg_orders(len(idx) - 1)
            wanted = (-tail[0], 0) + tail
            pseudo = {"an instrumental offset": [0.0] * len(combos),
                      "W1's AM leak of the muted 90 slot": [seq.steps[k].pattern90_deg for _, _, k in combos],
                      "what 90_3 reads of the magnetization recovered in the storage":
                          [pw.phase_deg(tail, ph[2:]) for ph in phases]}
            out.append(pw.check_cycle(phases, times, wanted, rx=rx, pseudo=pseudo,
                                      also_wanted=lambda o: o[1] == 0 and o[2] != 0 and o[0] == -o[2],
                                      time_tol_s=seq.params.window / 2))
        return out


def _ste_lobes(prep: Preparation, seq: cpmg.CPMGSequence, n_ticks: int, probs: list[str],
               warns: list[str]) -> tuple[int, int, STELobes | None]:
    """(divider, Delta in ticks as quantised to it, the lobes) for a Delta of about ``n_ticks``."""
    g, p, fs = prep.gradient, seq.params, seq.fs
    div = max(1, math.ceil(n_ticks / seq.limits.do_bits))
    n = max(1, int(round(n_ticks / div)))
    big = n * div
    bit = div / fs
    if g is None:
        probs.append("pgste needs its gradient lobes (Preparation.gradient; current_a = 0 for none)")
        return div, big, None
    if not 0 <= g.current_a <= hw.GRAD_MAX_A:
        probs.append(f"gradient current {g.current_a} A is outside [0, {hw.GRAD_MAX_A}] A (the set-point's cap)")
    if g.delta_s <= 0 or g.start_s < 0 or g.settle_s < 0:
        probs.append("gradient delta_s must be positive, start_s and settle_s not negative")
        return div, big, None
    on = int(round(g.start_s / bit))
    width = max(1, int(round(g.delta_s / bit)))
    dis = math.ceil(hw.GRAD_DISCHARGE_S / bit - 1e-9)
    en = np.zeros(n, np.uint8)
    clamp = np.ones(n, np.uint8)
    if g.current_a > 0:
        en[on:on + width] = 1
        clamp[on:on + width + dis] = 0
    t_on, t_off = on * bit, (on + width) * bit
    i = g.current_a
    up = i * hw.GRAD_INDUCTANCE_H / hw.GRAD_SUPPLY_V
    down = i * hw.GRAD_INDUCTANCE_H / hw.GRAD_DISCHARGE_V
    delta_eff = t_off - t_on - up / 2 + down / 2
    gt = i * hw.GRAD_T_PER_M_PER_A
    big_s = big / fs
    b = cpmg.stejskal_tanner_b(gt, delta_eff, big_s) if i > 0 else 0.0
    clear = hw.GRAD_DISCHARGE_S + g.settle_s
    s90, n90 = seq.p90
    tau1 = p.ste_periods * seq.period_s
    if t_on < hw.GRAD_PRECHARGE_S:
        probs.append(f"lobe 1 starts {t_on * 1e3:.3f} ms into the run: IDLE_CLAMP needs {hw.GRAD_PRECHARGE_S * 1e3:.1f} ms "
                     "to precharge the bootstrap before it")
    if t_on < (s90 + n90) / fs + g.settle_s:
        probs.append("lobe 1 starts during or too soon after 90_1 (and lobe 2 after 90_3)")
    if t_off + clear > tau1 + s90 / fs:
        probs.append(f"lobe 1's current is not discharged and settled ({(t_off + clear) * 1e3:.3f} ms) before 90_2 "
                     f"({(tau1 + s90 / fs) * 1e3:.3f} ms): lengthen ste_periods or shorten the lobe")
    if t_off + clear > tau1 + seq.c90_s - p.window / 2:
        probs.append("lobe 2's current is not discharged and settled before the stimulated echo's window")
    if big_s - (t_off + bit * dis) + t_on < hw.GRAD_PRECHARGE_S:
        probs.append("IDLE_CLAMP has less than its 0.5 ms to precharge between the lobes")
    if i > 0 and t_off - t_on < 2 * up:
        warns.append(f"the lobe ({(t_off - t_on) * 1e6:.0f} us) is barely longer than its {up * 1e6:.0f} us ramp")
    if 2 * (t_off - t_on) > p.max_gradient_duty * p.repetition_s:
        probs.append(f"gradient duty {2 * (t_off - t_on) / p.repetition_s * 100:.2f} % per repetition exceeds "
                     f"max_gradient_duty {p.max_gradient_duty * 100:.1f} %")
    lobes = STELobes(div, {"AD3_GRAD_EN": en, "AD3_IDLE_CLAMP": clamp}, i / hw.GRAD_A_PER_V, i, gt, t_off - t_on,
                     delta_eff, big_s, b, ((t_on, t_off + down), (big_s + t_on, big_s + t_off + down)))
    return div, big, lobes


def compile_pgste(prep: Preparation, seq: cpmg.CPMGSequence) -> PGSTESegment:
    """PGSTE's preparation against its acquisition (``ste_periods`` = j): 90_1 at P/4 of period 0,
    90_2 at P/4 of period j, the gap ``tau_s`` from 90_2 to 90_3 (quantised so that Delta, 90_1 to
    90_3, is a whole number of the lobe pattern's bits)."""
    probs: list[str] = []
    warns: list[str] = []
    p, fs, tr = seq.params, seq.fs, seq.tr
    j = p.ste_periods
    if j < 1:
        probs.append("pgste needs a stimulated-echo read: the acquisition's ste_periods >= 1 (tau1 = j tE)")
        j = 1
    if p.reference == "loopback":
        probs.append("the loopback reference is not supported after a preparation yet")
    if seq.limits.do_clock_hz != fs:
        probs.append("DigitalOut's clock is not the system clock: the gap cannot be counted in W1's ticks")
    tau1_ticks = j * seq.samples_per_period
    div, big, lobes = _ste_lobes(prep, seq, tau1_ticks + int(round(prep.tau_s * fs)), probs, warns)
    tau_mix = (big - tau1_ticks) / fs
    # the T/R frames rotated to start at a bit where every line is in its TX hold (CS high, SCLK and
    # SDI low, TR_GATE clamped), held there through the preparation by the start delay
    names = cpmg.TR_LINES
    r = _tx_hold_bit(seq, probs)
    edge = big - int(round(DETECTOR_LAG_S * fs))
    init_tr = big + (r + 1) * tr.divider
    if init_tr >= 2 ** 31:
        probs.append(f"the gap ({big / fs:.1f} s) is past DigitalOut's longest start delay (2^31 ticks)")
    wait = big / fs                                     # the PC trigger to the acquisition's W1 start
    run = (j + 1) * seq.period_s
    if wait < run + prep.min_gap_s:
        probs.append(f"tau = {tau_mix * 1e3:.2f} ms leaves a {wait * 1e3:.2f} ms gap from the trigger: 90_1 and 90_2 last "
                     f"{run * 1e3:.2f} ms and the host then needs {prep.min_gap_s * 1e3:.0f} ms to reload W1 (min_gap_s)")
    if p.repetition_s < wait + seq.run_s + 0.05:
        probs.append(f"repetition_s {p.repetition_s} s is shorter than the gap and the run ({(wait + seq.run_s) * 1e3:.1f} ms) "
                     "plus 50 ms")
    if 2 * (j + 1) > seq.limits.am_samples:
        probs.append(f"the preparation needs {2 * (j + 1)} gate points; the AM node holds {seq.limits.am_samples}")
    if prep.synthetic_factors is not None and len(prep.synthetic_factors) != len(PGSTE_SIGNS):
        probs.append(f"synthetic_factors needs one factor per preparation step ({len(PGSTE_SIGNS)})")
    if probs:
        raise PrepError(probs)
    gates = []
    for s1, s2 in PGSTE_SIGNS:
        g = np.zeros(2 * (j + 1))
        g[0], g[2 * j] = s1, s2
        gates.append(g)
    receivers = tuple(0.0 if s1 * s2 > 0 else 180.0 for s1, s2 in PGSTE_SIGNS)
    do_lines: dict[Any, np.ndarray] = {n: np.roll(tr.lines[n], -r) for n in names}
    do_lines.update(lobes.lines)
    do_lines[MARKER_DIO] = np.array([0, 1], np.uint8)
    do_own = {n: (div, 2) for n in cpmg.GRAD_LINES}
    do_own[MARKER_DIO] = (1250, 1)                      # high for 10 us, then back to its first bit (low)
    do_init = {n: init_tr for n in names}
    do_init[MARKER_DIO] = edge
    centres = (seq.c90_s, seq.c90_s + j * seq.period_s)
    return PGSTESegment(prep, seq.carrier(seq.steps[0]), tuple(gates), receivers, run, centres, wait,
                        p.tx_amplitude_v, fs, j * seq.period_s, tau_mix, big / fs, lobes, do_lines, do_own, do_init,
                        wait + seq.run_s + 1e-3)


def ste_factors(b_s_per_m2: float, d_m2_s: float, t_mix_s: float, t1_s: float) -> tuple[float, ...]:
    """Synthetic-echo factors for the four PGSTE steps: the stimulated echo (half the stored
    magnetization, attenuated by b D and by T1 in the storage) with the sign of 90_1 times 90_2,
    plus what recovers by T1 in the storage, which does not flip."""
    stored = 0.5 * math.exp(-b_s_per_m2 * d_m2_s) * math.exp(-t_mix_s / t1_s)
    recovered = 1.0 - math.exp(-t_mix_s / t1_s)
    return tuple(s1 * s2 * stored + recovered for s1, s2 in PGSTE_SIGNS)


@dataclass
class PGSTEResult:
    """A PGSTE-CPMG sweep: one stimulated-echo CPMG per lobe current, the mean of each train's first
    ``n_sum`` phased echoes against b, and D from S(b) = S0 exp(-b D) (as ``cpmg.run_pgse``)."""
    currents_a: np.ndarray
    b_s_per_m2: np.ndarray
    signal_v: np.ndarray
    signal_err_v: np.ndarray
    d_m2_s: float
    d_err_m2_s: float
    s0_v: float
    big_delta_s: float
    tau1_s: float
    tau_mix_s: float
    fit_error: str
    points: list[cpmg.CPMGResult]

    def describe(self) -> str:
        head = (f"PGSTE-CPMG: {len(self.points)} gradient settings, b up to {self.b_s_per_m2.max():.3g} s/m^2; "
                f"Delta {self.big_delta_s * 1e3:.2f} ms (tau1 {self.tau1_s * 1e3:.3f} ms, storage {self.tau_mix_s * 1e3:.2f} ms)")
        fit = (f"D = {self.d_m2_s:.4g} +- {self.d_err_m2_s:.2g} m^2/s, S0 = {self.s0_v * 1e3:.2f} mV" if not self.fit_error
               else f"D fit failed: {self.fit_error}")
        return head + "\n" + fit


def run_pgste(ad3: Any, params: cpmg.CPMGParams, gradient: cpmg.GradientLobes, currents_a: list[float], tau_s: float,
              n_sum: int = 10, synthetic_d_m2_s: float | None = None, synthetic_t1_s: float | None = None,
              progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> PGSTEResult:
    """One PGSTE-CPMG per lobe current (``gradient`` gives the lobes' timing), then D; the weakest
    gradient first, its matched-filter template reused for the rest.  ``params.ste_periods`` sets
    tau1 and ``tau_s`` the storage.  ``synthetic_d_m2_s`` / ``synthetic_t1_s`` (W1 -> CH1 bench only)
    scale each step's synthetic echoes as a sample would."""
    seq = cpmg.compile_cpmg(params, cpmg.read_limits(ad3))
    order = sorted(range(len(currents_a)), key=lambda k: currents_a[k])
    results: dict[int, cpmg.CPMGResult] = {}
    segs: dict[int, PGSTESegment] = {}
    template = None
    for k in order:
        prep = Preparation("pgste", tau_s, gradient=replace(gradient, current_a=currents_a[k]))
        seg = compile_pgste(prep, seq)
        if synthetic_d_m2_s is not None and synthetic_t1_s is not None:
            prep = replace(prep, synthetic_factors=ste_factors(seg.lobes.b_s_per_m2, synthetic_d_m2_s, seg.tau_mix_s,
                                                               synthetic_t1_s))
            seg = compile_pgste(prep, seq)
        segs[k] = seg
        results[k] = cpmg.run_cpmg(ad3, params, prep=prep, template=template)
        if template is None:
            template = results[k].template
        if progress is not None:
            progress(k, results[k])
    ref = order[0]
    phi_ref = math.radians(results[ref].phase_deg)
    bs, ss, es = [], [], []
    for k in range(len(currents_a)):
        res = results[k]
        k_sum = min(n_sum, len(res.echoes))
        ss.append(float((res.echoes * np.exp(1j * (math.radians(res.phase_deg) - phi_ref))).real[:k_sum].mean()))
        es.append(res.noise_v / math.sqrt(k_sum))
        bs.append(segs[k].lobes.b_s_per_m2)
    b_arr, s_arr, e_arr = np.array(bs), np.array(ss), np.array(es)
    d = d_err = s0 = float("nan")
    err = ""
    try:
        f = fit_exponential(b_arr, s_arr, sigma=e_arr if np.all(e_arr > 0) else None)
        d, d_err, s0 = 1.0 / f.t_s, f.t_err_s / f.t_s ** 2, f.amplitude
    except (FitError, np.linalg.LinAlgError, ValueError) as exc:
        err = str(exc)
    s_ref = segs[ref]
    return PGSTEResult(np.asarray(currents_a, float), b_arr, s_arr, e_arr, d, d_err, s0, s_ref.big_delta_s,
                       s_ref.tau1_s, s_ref.tau_mix_s, err, [results[k] for k in range(len(currents_a))])

