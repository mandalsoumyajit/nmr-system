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
from ctypes import c_double, c_int, c_ubyte
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from . import cpmg
from . import dwf_api as api
from . import hardware as hw
from .fit import ExpFit, FitError, fit_exponential

AO2_LATENCY_S = 0.148e-6            # the acquisition starts this long after W2's wait (bench S5)
KINDS = ("inversion", "saturation")
COMB_PERIODS = (0, 13, 23, 30, 35, 38)   # the saturation comb's 90s, in tE periods: spacings 13, 10, 7, 5, 3


@dataclass(frozen=True)
class Preparation:
    kind: str                           # "inversion" or "saturation"
    tau_s: float                        # the preparation's last pulse to the acquisition's 90, centre to centre
    comb_periods: tuple[int, ...] = COMB_PERIODS
    min_gap_s: float = 10e-3            # after the preparation ends: bench, the host re-arms W1 4-6 ms later (12 at worst)
    margin_s: float = 1e-3              # W1 must be re-armed this long before the gap ends

    def compile(self, seq: cpmg.CPMGSequence) -> "PrepSegment":
        return compile_prep(self, seq)


@dataclass(frozen=True)
class PrepSegment:
    prep: Preparation
    carrier: np.ndarray = field(repr=False)
    gate: np.ndarray = field(repr=False)
    run_s: float
    pulse_centres_s: tuple[float, ...]
    wait_s: float                       # W2's wait: the PC trigger to the acquisition's start
    amplitude_v: float
    rate_hz: float

    @property
    def margin_s(self) -> float:
        return self.prep.margin_s

    def arm(self, ad3: Any) -> None:
        """W1 with the preparation and W2 with the gap, both armed on the PC trigger."""
        cpmg.load_w1(ad3, self.carrier, self.gate, self.run_s, self.amplitude_v, self.rate_hz, api.TRIGSRC_PC)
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


class PrepError(cpmg.SequenceError):
    pass


def compile_prep(prep: Preparation, seq: cpmg.CPMGSequence) -> PrepSegment:
    probs = []
    p = seq.params
    if prep.kind not in KINDS:
        probs.append(f"preparation kind {prep.kind!r} is not one of {KINDS}")
    if seq.grad is not None:
        probs.append("a split sequence uses W2 as its timer, so the acquisition can carry no gradient lobes")
    if p.reference == "loopback":
        probs.append("the loopback reference is not supported after a preparation yet")
    if prep.kind == "inversion":
        cells = {1: 1.0}                                    # the 180 slot of period 0
        centres = (seq.c180_s,)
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
    wait = centres[-1] + prep.tau_s - seq.c90_s - AO2_LATENCY_S
    if wait < run + prep.min_gap_s:              # the reload can only start once W1 has played the preparation
        probs.append(f"tau = {prep.tau_s * 1e3:.2f} ms leaves a {wait * 1e3:.2f} ms gap: the preparation lasts "
                     f"{run * 1e3:.2f} ms and the host then needs {prep.min_gap_s * 1e3:.0f} ms to reload W1 (min_gap_s)")
    if p.repetition_s < wait + seq.run_s + 0.05:
        probs.append(f"repetition_s {p.repetition_s} s is shorter than the gap and the run ({(wait + seq.run_s) * 1e3:.1f} ms) "
                     "plus 50 ms")
    if probs:
        raise PrepError(probs)
    gate = np.zeros(2 * n_periods)
    for cell, v in cells.items():
        gate[cell] = v
    return PrepSegment(prep, seq.carrier(seq.steps[0]), gate, run, centres, wait, p.tx_amplitude_v, seq.fs)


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
    points: list[cpmg.CPMGResult]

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


def run_t1(ad3: Any, params: cpmg.CPMGParams, kind: str, taus_s: list[float], n_sum: int = 10,
           synthetic_t1_s: float | None = None, comb_periods: tuple[int, ...] = COMB_PERIODS,
           progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> T1Result:
    """Inversion or saturation recovery: one CPMG acquisition per tau, after its own preparation.
    ``synthetic_t1_s`` (W1 -> CH1 bench only) scales each point's synthetic echoes by the recovery
    factor, so the chain down to the T1 fit can be checked with no spins."""
    # the longest delay first (the strongest, positive signal): its matched-filter template for the rest
    order = sorted(range(len(taus_s)), key=lambda k: -taus_s[k])
    results: dict[int, cpmg.CPMGResult] = {}
    template = None
    for k in order:
        tau = taus_s[k]
        p = params
        if synthetic_t1_s is not None:
            p = replace(params, synthetic_scale=recovery_factor(kind, tau, synthetic_t1_s))
        results[k] = cpmg.run_cpmg(ad3, p, prep=Preparation(kind, tau, comb_periods), template=template)
        if template is None:
            template = results[k].template
        if progress is not None:
            progress(k, results[k])
    pts = [results[k] for k in range(len(taus_s))]
    # one phase for every point: the longest delay's (fully recovered, positive), so the sign stays
    ref = int(np.argmax(taus_s))
    phi_ref = math.radians(pts[ref].phase_deg)
    ss, es = [], []
    for res in pts:
        z = res.echoes * np.exp(1j * (math.radians(res.phase_deg) - phi_ref))
        k_sum = min(n_sum, len(z))
        ss.append(float(z.real[:k_sum].mean()))
        es.append(res.noise_v / math.sqrt(k_sum))
    taus, s, e = np.asarray(taus_s, float), np.array(ss), np.array(es)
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
    return T1Result(kind, taus, s, e, t1, t1e, s_inf, a, fit, err, pts[ref].phase_deg, pts)
