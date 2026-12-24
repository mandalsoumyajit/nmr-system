"""A complete CPMG experiment on the rev-3 hardware: the sequence compiler and validator (WP3), the
T/R frames on DigitalOut (WP2), one streamed record per scan (WP4), and the processing to a T2
(WP5).

    from nmr_ad3 import AD3
    from nmr_ad3.cpmg import CPMGParams, run_cpmg
    with AD3(config=5) as ad3:
        res = run_cpmg(ad3, CPMGParams(f0_hz=18.292e6, t90_s=3.7e-6, echo_spacing_s=130e-6,
                                       n_echoes=1000, n_scans=8, phase_cycle="pap_cyclops"))
    print(res.describe())

**The sequence.**  90_x - [tau - 180_y - tau - echo]_N with tE = 2 tau, built from one echo period
P = tE.  Inside a period, at offsets from its start: the 90's centre at P/4, the 180's at 3P/4, so
echo k (k = 1 .. N) falls at P/4 of period k.  W1 makes it all from two AnalogOut nodes, as measured
on the bench AD3 (Software scope, S2):

* the carrier node plays ONE period as a custom pattern at 125 MS/s (``funcCustomPattern``, one
  sample per system-clock tick), holding both pulses with their phases and amplitudes baked in.
  The transmit frequency is rounded so a period holds a whole number of cycles,
  f_TX = round(f0 P) / P, so the pattern repeats phase-coherently for the whole train;
* the AM node plays a gate over the whole run (``funcCustom``, one period of its data = the run,
  amplitude 100 %, offset -100 %, so its data d is the multiplier), two cells per period:
  the 90's half (first half) is +-1 in period 0 and 0 after (each later period's echo sits there),
  the 180's half is 1 in periods 0 .. N-1 and 0 in period N, after the last echo.

The gate has 2 (N + 1) points, so configuration 5's 8,192 AM points allow N = 4,095 echoes; the
carrier's 16,384 points allow tE up to 131 us.  CYCLOPS rotates every pulse in the carrier pattern;
PAP inverts the 90 by the SIGN of its gate cell, not in the pattern.  That matters: the AM node at
-100 % does not quite null the carrier (-69 dBc, Software scope F5), so the 90's window, gated off,
leaked into every later period exactly where the echoes are, with the 90's phase, 200 mV against 20 of
water.  Since 2026-12-24 a closed cell is written as ``GATE_CLOSED``, which leaves 1-3 mV.  With the
inversion in the gate that leak keeps its phase while the echoes flip, and PAP cancels it; with the
inversion in the pattern it would flip with them and sit under every echo as a constant (on the
bench it lengthened a 20 ms T2 to 23 ms).  A cycle without PAP is accepted with a warning.  In
``synthetic_echo`` mode (the W1 -> CH1 loopback bench only) the 90's half of periods 1 .. N carries
s A exp(-k tE / T2) instead of 0, s the 90's sign: the 90's window replayed as a rectangular "echo"
that a phase cycle treats as it treats real echoes, so the whole chain down to the T2 fit can be
checked with no spins.

**T/R.**  DigitalOut plays one period of the ADGS5412's frames (``tr_switch``), looping for the
run: a TX frame whose CS rises ``tr_lead_s`` before each 180 starts (the switch changes on that edge,
t_ON 580 ns max), an RX frame whose CS rises ``rx_delay_s`` after it ends, and TR_GATE (the
receiver clamp) high from the TX edge to ``clamp_release_s`` after the RX edge.  The 90 needs the
switch in TX before the run starts, so a one-shot TX frame is played first.  During the 90 the
clamp is open (the periodic TR_GATE is low at P/4, where the echoes are); the receiver is then off
the match through SW3/SW4.  DigitalIO holds the AFE lines between scans (the safe state); for a
scan it releases CS, SCLK, SDI and TR_GATE to DigitalOut, and ``AD3.safe_state()`` takes them back
after it.  The hand-over, measured on the bench AD3 (Software scope S1): a line DigitalIO enables
is DigitalIO's whatever DigitalOut plays; a line it does not enable is DigitalOut's only if
DigitalIO's output VALUE for it is 0 as well (value 1 holds it off); and a DigitalOut idle level
drives only a channel DigitalOut enables.  So DigitalOut first enables the four channels, stopped,
at their safe idle levels, and DigitalIO then clears both enable and value for them at once.

**W1's switch.**  The adapter of ad3_adapter_board.py passes W1 only while TR_GATE or DIO12
(``hw.W1_HOLD_DIO``) is high, which keeps W1's idle noise out of the receiver.  TR_GATE covers every
180 and, idle high, a preparation; the 90 falls where it is low, so DIO12 goes high once per run,
round that 90 (``w1_hold``).  With another adapter nothing is on the line.

**Acquisition and phase.**  AnalogOut, DigitalOut and AnalogIn are armed on the PC trigger and
started together by ``FDwfDeviceTriggerPC``.  AnalogIn records CH1 for the whole run in one stream
(``record``), demodulated at f_TX.  The record's start phase is random from scan to scan (whole
8 ns ticks, WP4), so each scan is rotated by its own reference: the phase of the first few 180s
(``pulse180``: their breakthrough on CH1, invariant under PAP), of the 90 (``pulse90``), or of W1's
on-device loopback recorded as a second channel (``loopback``), less the phase each was programmed
with; then by the receiver phase of the cycle step.  Artefacts the cycle does not flip (ring-down,
the carrier the AM gate leaves, about -69 dBc) cancel in the sum.

**The gate as a program.**  ``gate_program`` lists the run's slot pulses (``SlotPulse``: period,
slot, role, gate value) and everything else derives from it: the gate, the pulses, where the echoes
are and their times.  A pulse can sit in any period's 180 slot, but in a 90 slot only in period 0
(the T/R frames are periodic, so later 90 slots are in RX: ``program_problems``).  The first
preparation on that grid is a Hahn delay (``hahn_periods`` = m): the first 180 in period m, so
tau1 = (m + 1/2) tE, its echo at P/4 of period 2m + 1 and the train from there (PGSE's timing;
docs/Preparation_Acquisition_Sequences.md).  The other is a stimulated-echo read (``ste_periods`` =
j, after a preparation that stored magnetization j periods after exciting it): the 90 in period 0,
whose stimulated echo is at P/4 of period j, and the train refocusing it from period j.  Each cycle step's receiver phase is the first echo's
coherence pathway's (``pathways``), and ``CPMGSequence.cycle_check`` checks the cycle against
every pathway that refocuses at the first echoes.

**PGSE.**  ``gradient`` (``GradientLobes``) puts two gradient lobes in the Hahn delay: W2 holds the
current set-point for the scan (0.90 A/V), and GRAD_EN and IDLE_CLAMP (DIO8/9) are each one
tau1-long DigitalOut pattern played twice on its own divider, so lobe 2 is exactly tau1 after
lobe 1 and the lobes are identical.  ``check`` keeps the driver's rules (current cap, bootstrap
precharge, discharge and settling clear of the RF and the echo, duty) and computes b;
``run_pgse`` sweeps the current and fits D (docs/Preparation_Acquisition_Sequences.md section 11).

**Processing.**  Each echo is integrated over a window centred on it (``box``: the mean; or
``matched``: projected on the averaged echo's own shape); the average is phased so its echoes lie
on +real (``phase_deg`` says by how much), and its real part is fitted with A exp(-t / T2) (+ C) by
``fit.fit_exponential``, the noise taken from the imaginary part.  ``pulse_check`` compares each
realised pulse on CH1 (or the loopback) with what was programmed: phase, relative amplitude, centre.

Assumed and not yet measured (to check on the bench): that a DigitalOut reset between the
pre-frame and the run does not glitch the lines (the DigitalIn capture starts at the trigger); the start
latency between AnalogOut and DigitalOut (``check`` keeps 2 us from every gate-cell edge and the
T/R edges ``tr_lead_s`` clear of each pulse).  There is no measured TX duty limit for the THS3092
bridge yet: ``max_tx_duty`` is provisional.
"""

from __future__ import annotations

import ctypes
import math
import time
from ctypes import byref, c_double, c_int, c_ubyte, c_uint
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from . import dwf_api as api
from . import hardware as hw
from . import pathways as pw
from . import record as rec
from . import tr_switch as trs
from .fit import ExpFit, FitError, fit_exponential

TR_LINES = ("AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE")
TR_MASK = sum(1 << hw.DIO_BY_NAME[n].dio for n in TR_LINES)
GRAD_LINES = ("AD3_GRAD_EN", "AD3_IDLE_CLAMP")
GRAD_MASK = sum(1 << hw.DIO_BY_NAME[n].dio for n in GRAD_LINES)
GATE_CLOSED = -8 / 8192          # the gate value at which W1 is silent: AM at -100 % is 8 of its steps short of zero
                                # (bench AD3, 2026-12-24: one step to either side leaves 60 mV at CH1, 0 leaves 200)
CELL_MARGIN_S = 2e-6            # every pulse this far from a gate-cell edge
T_ON_MARGIN_S = 100e-9
# DigitalOut's frames reach the pins this long after the PC trigger point DigitalIn records, every
# edge alike (bench AD3, 2026-10-20, spikes/cpmg_bench.py); W1's pulses reach CH1 within ~50 ns of
# where AnalogIn expects them (the pulse check), so the T/R edges run this much late against them.
DO_LATENCY_S = 112e-9
# A record started by W2's start (after a preparation, ``nmr_ad3.prep``) starts this much earlier
# against W1 than one started by the PC trigger: the pulses land 129-235 ns late in it, against
# -13-99 ns (bench AD3, 2026-10-20, 8 scans each); the scatter is the record's start jitter.
SPLIT_RECORD_LEAD_S = 140e-9
W1_HOLD_MARGIN_S = 1e-6         # DIO12 high this long before and after the 90: the adapter's switch needs 0.22 us to turn on
PHASE_CYCLES: dict[str, tuple[tuple[float, bool], ...]] = {
    "none": ((0.0, False),),
    "pap": ((0.0, False), (0.0, True)),
    "cyclops": tuple((r, False) for r in (0.0, 90.0, 180.0, 270.0)),
    "pap_cyclops": tuple((r, inv) for r in (0.0, 90.0, 180.0, 270.0) for inv in (False, True)),
}
REFERENCES = ("pulse180", "pulse90", "loopback", "none")


class SequenceError(ValueError):
    """The sequence cannot be played as asked; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("the CPMG sequence is not playable:\n  - " + "\n  - ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ parameters
@dataclass(frozen=True)
class HardwareLimits:
    """What the open device allows (``read_limits``); the defaults are buffer configuration 0 of the
    bench AD3, the one to run CPMG in (see ``check``'s note on the AnalogIn buffer)."""
    system_clock_hz: float = 125e6
    carrier_samples: int = 16_384
    am_samples: int = 2_048
    do_bits: int = 2_048
    do_clock_hz: float = 125e6
    w1_max_v: float = 5.0
    ai_buffer: int = 16_384


# The longest the native reader went between polls in these scans on the bench laptop (2026-10-20):
# 2.4-3.2 ms with W1 and DigitalOut playing.  Record mode holds only the AnalogIn buffer between
# polls (16 Ki samples in configuration 0, 8 Ki in 5, 32 Ki in 1), so at 8.33 MS/s configuration 5
# lost or corrupted 2-5 of 10 66 ms scans and configuration 0 2 of 20 133 ms scans; WP4's clean
# 180 s streams were in configuration 1.
HOST_POLL_GAP_S = 3.0e-3


def read_limits(ad3: Any) -> HardwareLimits:
    dwf, h = ad3.dwf, ad3.hdwf
    lo, car, am = c_int(), c_int(), c_int()
    api.check(dwf, dwf.FDwfAnalogOutNodeDataInfo(h, c_int(hw.W1), c_int(api.ANALOG_OUT_NODE_CARRIER), byref(lo), byref(car)),
              "FDwfAnalogOutNodeDataInfo(carrier)")
    api.check(dwf, dwf.FDwfAnalogOutNodeDataInfo(h, c_int(hw.W1), c_int(api.ANALOG_OUT_NODE_AM), byref(lo), byref(am)),
              "FDwfAnalogOutNodeDataInfo(AM)")
    ai = c_int()
    api.check(dwf, dwf.FDwfAnalogInBufferSizeInfo(h, byref(lo), byref(ai)), "FDwfAnalogInBufferSizeInfo")
    bits, clk = c_uint(), c_double()
    api.check(dwf, dwf.FDwfDigitalOutDataInfo(h, c_int(hw.DIO_BY_NAME["AD3_SPI_CS"].dio), byref(bits)), "FDwfDigitalOutDataInfo")
    api.check(dwf, dwf.FDwfDigitalOutInternalClockInfo(h, byref(clk)), "FDwfDigitalOutInternalClockInfo")
    return HardwareLimits(system_clock_hz=float(ad3.info.system_clock_hz), carrier_samples=car.value, am_samples=am.value,
                          do_bits=bits.value, do_clock_hz=clk.value, ai_buffer=ai.value)


@dataclass(frozen=True)
class GradientLobes:
    """PGSE's two gradient lobes, one on each side of the Hahn delay's 180 (hahn_periods >= 1).
    GRAD_EN goes high ``start_s`` after the run starts, for ``delta_s``, and again exactly tau1
    later, so the lobes sit symmetrically about the 180 and are identical by construction.
    IDLE_CLAMP precharges the bootstrap from the run's start to lobe 1 and again between the
    lobes; ``settle_s`` is kept clear after each lobe's 350 us discharge before the next RF pulse
    or echo window (eddy currents: not measured yet)."""
    current_a: float
    delta_s: float = 1.0e-3
    start_s: float = 0.6e-3
    settle_s: float = 0.3e-3


@dataclass(frozen=True)
class CPMGParams:
    # the pulses
    f0_hz: float = 18.292e6
    t90_s: float = 3.7e-6
    t180_s: float | None = None             # None: 2 x t90 (length-calibrated)
    tx_amplitude_v: float = 1.0             # W1's peak at full pulse amplitude (50 ohm output range)
    a90: float = 1.0                        # each pulse's amplitude as a fraction of tx_amplitude_v
    a180: float = 1.0
    ramp_s: float = 0.0                     # raised-cosine edges inside each pulse
    refocus_phase_deg: float = 90.0         # 180s against the 90: 90 = CPMG (y), 0 = CP (x)
    # the train
    echo_spacing_s: float = 130e-6          # tE = 2 tau
    n_echoes: int = 200
    hahn_periods: int = 0                   # m > 0: the first 180 comes m periods late, a Hahn-echo delay
                                            # tau1 = (m + 1/2) tE before the train (PGSE's timing)
    ste_periods: int = 0                    # j > 0: the 90 reads a stimulated echo j periods later (PGSTE, with
                                            # nmr_ad3.prep's "pgste" preparation): the train's 180s from period j
    gradient: GradientLobes | None = None   # PGSE lobes in the Hahn delay (W2 and DIO8/9)
    max_gradient_duty: float = 0.01         # lobe time / repetition_s (provisional: no thermal measurement)
    # scans
    n_scans: int = 2
    phase_cycle: str = "pap"                # none | pap | cyclops | pap_cyclops
    repetition_s: float = 1.0               # scan start to scan start (>= 5 T1)
    max_retries: int = 2                    # a scan whose stream is not whole is repeated
    # T/R
    tr_lead_s: float = 1.0e-6               # TX edge (CS rise) before each 180 starts
    rx_delay_s: float = 0.5e-6              # RX edge after each 180 ends
    clamp_release_s: float = 1.5e-6         # TR_GATE low this long after the RX edge
    do_divider: int | None = None           # DigitalOut bit = divider / 125 MHz; None: the smallest that fits
    sclk_half_bits: int = 1                 # SCLK half-period in DigitalOut bits
    sclk_max_hz: float = 10e6               # kept well under the ADGS5412's 50 MHz for the ISO7740's pulse-width distortion
    # acquisition
    divider: int = 15                       # AnalogIn at 125 MHz / divider
    bandwidth_hz: float = 0.5e6             # demodulated band, +-
    range_v: float = 5.0
    signal_channel: int = 0                 # CH1; 4 = W1's loopback (bench, no cable)
    reference: str = "pulse180"             # pulse180 | pulse90 | loopback | none
    n_reference_pulses: int = 4
    tail_s: float = 50e-6                   # recorded past the run
    # echoes and fit
    echo_window_s: float | None = None      # None: t180 + 4 / bandwidth (the demodulator's tails)
    integration: str = "matched"            # box | matched
    fit_from_echo: int = 1                  # the first echo the fit uses (1-based)
    fit_offset: bool = False
    # loopback bench only
    synthetic_echo: float = 0.0             # > 0: W1 plays echoes of this fraction of the 90 (use >= 0.3:
                                            # W1's AM is not linear near 0, bench: 1.4e-3 of full scale at 0.05)
    synthetic_t2_s: float = 20e-3
    synthetic_diffusion_m2_s: float = 0.0   # > 0: the synthetic echoes also fall by exp(-b D), b from the lobes
    synthetic_scale: float = 1.0            # multiplies the synthetic echoes (a preparation's factor; may be < 0)
    synthetic_profile: tuple[float, ...] | None = None   # with synthetic_echo > 0: echo k's amplitude (fraction of
                                            # the 90, may be < 0) in place of synthetic_echo exp(-t/T2) [exp(-b D)]:
                                            # a sample of several components (nmr_ad3.twod.SyntheticSample)
    # provisional limits
    max_tx_duty: float = 0.10               # pulse time / train time (no thermal measurement yet)
    keep_trace: bool = True                 # keep the scan-averaged IQ trace in the result

    @property
    def t180(self) -> float:
        return 2.0 * self.t90_s if self.t180_s is None else self.t180_s

    @property
    def window(self) -> float:
        return self.t180 + 4.0 / self.bandwidth_hz if self.echo_window_s is None else self.echo_window_s

    @property
    def record_channels(self) -> tuple[int, ...]:
        chans = [self.signal_channel]
        if self.reference == "loopback" and 4 not in chans:
            chans.append(4)
        return tuple(sorted(chans))


# ------------------------------------------------------------------ the compiled sequence
@dataclass(frozen=True)
class CycleStep:
    rotation_deg: float
    invert_90: bool
    phase90_deg: float              # the 90's phase as played: its pattern phase, + 180 when inverted
    phase180_deg: float
    receiver_deg: float

    @property
    def pattern90_deg(self) -> float:
        """The 90's phase in the carrier pattern (PAP inverts it by its gate cell's sign instead)."""
        return self.rotation_deg


@dataclass(frozen=True)
class TRFrames:
    """One period of the T/R lines as DigitalOut bits, and where its edges fall (s from the
    period's start)."""
    divider: int
    bits_per_period: int
    lines: dict[str, np.ndarray] = field(repr=False)
    preframe: dict[str, np.ndarray] = field(repr=False)
    tx_edge_s: float
    rx_edge_s: float
    clamp_off_s: float
    tx_frame_start_s: float
    rx_frame_start_s: float


@dataclass(frozen=True)
class GradientProgram:
    """The PGSE lobes as compiled: GRAD_EN and IDLE_CLAMP as one tau1-long DigitalOut pattern each,
    played twice on their own divider, W2's set-point, and what the lobes do to the spins."""
    divider: int
    bits_per_period: int
    lines: dict[str, np.ndarray] = field(repr=False)
    repetition: int
    w2_v: float
    current_a: float
    g_t_per_m: float
    delta_s: float                  # GRAD_EN high, as quantised to the pattern's bits
    delta_eff_s: float              # the current trapezoid's area / I
    big_delta_s: float              # lobe 1 to lobe 2 (= tau1)
    ramp_up_s: float
    ramp_down_s: float
    b_s_per_m2: float
    lobes_s: tuple[tuple[float, float], ...]    # (GRAD_EN rise, current back to zero) of each lobe, from the run's start


@dataclass(frozen=True)
class SlotPulse:
    """One pulse of the gate program: which pattern slot plays it, in which period, at what gate
    value.  The "90" slot is centred at P/4 of every period and the "180" slot at 3P/4; the gate
    opens one slot's cell in one period."""
    period: int
    slot: str                       # "90" or "180"
    role: str                       # "excite" or "refocus"
    amplitude: float = 1.0          # the gate value's magnitude

    @property
    def cell(self) -> int:
        return 2 * self.period + (0 if self.slot == "90" else 1)


def gate_program(p: CPMGParams) -> tuple[tuple[SlotPulse, ...], tuple[int, ...], int]:
    """(slot pulses, the period of each echo k = 1 .. N, periods in the run) for the parameters.

    Plain CPMG: the 90 in period 0, a 180 in each of periods 0 .. N-1, echo k at P/4 of period k.
    With a Hahn delay of m periods, the first 180 is in period m, its echo at P/4 of period
    2m + 1, and the train continues from there: 180s in periods 2m + 1 .. 2m + N - 1, echo k in
    period 2m + k."""
    m, n = p.hahn_periods, p.n_echoes
    if p.ste_periods > 0:                           # a stimulated-echo read: echo k at P/4 of period j + k
        j = p.ste_periods
        program = [SlotPulse(0, "90", "excite")] + [SlotPulse(j + i, "180", "refocus") for i in range(n)]
        return tuple(program), tuple(j + k for k in range(1, n + 1)), j + n + 1
    program = [SlotPulse(0, "90", "excite"), SlotPulse(m, "180", "refocus")]
    program += [SlotPulse(2 * m + j, "180", "refocus") for j in range(1, n)]
    echoes = tuple(2 * m + k for k in range(1, n + 1))
    return tuple(sorted(program, key=lambda q: q.cell)), echoes, 2 * m + n + 1


def program_problems(program: tuple[SlotPulse, ...]) -> list[str]:
    """What a gate program asks that the T/R frames cannot give.  The frames are periodic: the switch
    is in TX around every period's 180 slot and in RX over every 90 slot except period 0's, which the
    one-shot pre-frame covers; a pulse in a later period's 90 slot would never reach the coil."""
    out = []
    cells = [q.cell for q in program]
    if len(set(cells)) != len(cells):
        out.append("two slot pulses share one gate cell")
    for q in program:
        if q.slot == "90" and q.period > 0:
            out.append(f"a pulse in the 90 slot of period {q.period}: the switch is in RX there (only period 0 has "
                       "its 90 slot in TX), so an excitation can only open a run")
        if not 0 < q.amplitude <= 1:
            out.append(f"slot pulse in period {q.period}: gate value {q.amplitude} is outside (0, 1]")
    return out


@dataclass(frozen=True)
class Pulse:
    kind: str                       # "90" or "180": the slot that plays it
    period: int
    start_s: float                  # from the run's start
    end_s: float
    amplitude: float                # fraction of tx_amplitude_v, after the gate
    phase_deg: float                # programmed (this cycle step)

    @property
    def centre_s(self) -> float:
        return 0.5 * (self.start_s + self.end_s)


@dataclass(frozen=True)
class CPMGSequence:
    params: CPMGParams
    limits: HardwareLimits
    samples_per_period: int
    period_s: float
    f_tx_hz: float
    cycles_per_period: int
    n_periods: int
    run_s: float
    record_s: float
    p90: tuple[int, int]            # (first sample, samples) inside a period
    p180: tuple[int, int]
    gate: np.ndarray = field(repr=False)
    tr: TRFrames = field(repr=False)
    steps: tuple[CycleStep, ...] = ()
    warnings: tuple[str, ...] = ()
    program: tuple[SlotPulse, ...] = ()
    echo_periods: tuple[int, ...] = ()
    grad: GradientProgram | None = None

    @property
    def fs(self) -> float:
        return self.limits.system_clock_hz

    @property
    def c90_s(self) -> float:
        return (self.p90[0] + self.p90[1] / 2) / self.fs

    @property
    def c180_s(self) -> float:
        return (self.p180[0] + self.p180[1] / 2) / self.fs

    @property
    def echo_centres_s(self) -> np.ndarray:
        """Echo k = 1 .. N, s from the run's start: P/4 of its period."""
        return self.c90_s + self.period_s * np.asarray(self.echo_periods, dtype=np.float64)

    @property
    def echo_times_s(self) -> np.ndarray:
        """Echo k's time after the 90, the fit's axis: k tE for plain CPMG, 2 tau1 + (k - 1) tE
        after a Hahn delay."""
        return self.period_s * np.asarray(self.echo_periods, dtype=np.float64)

    def envelope(self, first: int, n: int) -> np.ndarray:
        """A pulse's envelope over its n samples: 1, with raised-cosine edges of ``ramp_s``."""
        e = np.ones(n)
        r = int(round(self.params.ramp_s * self.fs))
        if r > 0:
            edge = 0.5 - 0.5 * np.cos(np.pi * (np.arange(r) + 0.5) / r)
            e[:r] *= edge
            e[-r:] *= edge[::-1]
        return e

    def carrier(self, step: CycleStep) -> np.ndarray:
        """One period of the carrier pattern for this cycle step, in [-1, 1]."""
        m = self.samples_per_period
        k = np.arange(m)
        ph = 2 * np.pi * self.cycles_per_period * k / m
        out = np.zeros(m)
        for (first, n), a, phi in ((self.p90, self.params.a90, step.pattern90_deg),
                                   (self.p180, self.params.a180, step.phase180_deg)):
            sl = slice(first, first + n)
            out[sl] = a * self.envelope(first, n) * np.cos(ph[sl] + math.radians(phi))
        return out

    def gate_for(self, step: CycleStep, echo_factor: float = 1.0) -> np.ndarray:
        """The AM gate for this cycle step: the excitation's cell, and the synthetic echoes in the 90
        slot's cells, carry its sign; ``echo_factor`` scales the synthetic echoes (a preparation's
        cycle step: a stored magnetization's sign, say).  Real runs have no echo cells."""
        g = self.gate.copy()
        g[2::2] *= echo_factor
        if step.invert_90:
            g[0::2] = -g[0::2]
        return g

    def pulses(self, step: CycleStep) -> list[Pulse]:
        """Every pulse the run plays, from the gate program, in time order."""
        out = []
        for q in self.program:
            first, n = self.p90 if q.slot == "90" else self.p180
            a = self.params.a90 if q.slot == "90" else self.params.a180
            phi = step.pattern90_deg if q.slot == "90" else step.phase180_deg
            if q.slot == "90" and step.invert_90:
                phi += 180.0
            t0 = q.period * self.period_s + first / self.fs
            out.append(Pulse(q.slot, q.period, t0, t0 + n / self.fs, a * q.amplitude, phi % 360.0))
        return out

    def cycle_check(self, n_echoes: int = 3) -> list[pw.CycleCheck]:
        """The phase cycle against the coherence pathways of the first echoes (``pathways``): every
        pathway from the excitation that refocuses at an echo must survive whole; every other one,
        and two pseudo-pathways (an instrumental offset, and W1's AM leak of the muted 90 slot, which
        follows that slot's pattern phase but not its gate sign), should cancel."""
        out = []
        steps_pulses = [self.pulses(st) for st in self.steps]
        rx = [st.receiver_deg for st in self.steps]
        pseudo = {"an instrumental offset": [0.0] * len(self.steps),
                  "W1's AM leak of the muted 90 slot": [st.pattern90_deg for st in self.steps]}
        for k in range(1, min(n_echoes, len(self.echo_periods)) + 1):
            before = self.echo_centres_s[k - 1]
            idx = [i for i, q in enumerate(steps_pulses[0]) if q.centre_s < before]
            times = tuple(steps_pulses[0][i].centre_s for i in idx)
            if self.params.ste_periods:             # the read pulse's stimulated echo is an excitation at its own
                times = (times[0] + self.params.ste_periods * self.period_s,) + times[1:]  # time (the rest: prep)
            phases = [tuple(sp[i].phase_deg for i in idx) for sp in steps_pulses]
            out.append(pw.check_cycle(phases, times, pw.cpmg_orders(len(idx) - 1), rx=rx, pseudo=pseudo,
                                      also_wanted=pw.cpmg_wanted, time_tol_s=self.params.window / 2))
        return out

    def summary(self) -> dict:
        p = self.params
        return {
            "f0_hz": p.f0_hz, "f_tx_hz": self.f_tx_hz, "f_tx_offset_hz": self.f_tx_hz - p.f0_hz,
            "echo_spacing_s": self.period_s, "samples_per_period": self.samples_per_period,
            "cycles_per_period": self.cycles_per_period, "n_echoes": p.n_echoes, "hahn_periods": p.hahn_periods,
            "ste_periods": p.ste_periods,
            "first_echo_s": float(self.echo_times_s[0]), "run_s": self.run_s,
            "t90_s": self.p90[1] / self.fs, "t180_s": self.p180[1] / self.fs, "gate_points": len(self.gate),
            "do_divider": self.tr.divider, "do_bits_per_period": self.tr.bits_per_period,
            "tx_edge_before_180_s": self.p180[0] / self.fs - self.tr.tx_edge_s - DO_LATENCY_S,
            "rx_edge_after_180_s": self.tr.rx_edge_s + DO_LATENCY_S - (self.p180[0] + self.p180[1]) / self.fs,
            "phase_cycle": p.phase_cycle, "steps": len(self.steps), "warnings": list(self.warnings),
            "gradient": None if self.grad is None else {
                "current_a": self.grad.current_a, "g_t_per_m": self.grad.g_t_per_m, "delta_s": self.grad.delta_s,
                "delta_eff_s": self.grad.delta_eff_s, "big_delta_s": self.grad.big_delta_s,
                "b_s_per_m2": self.grad.b_s_per_m2, "w2_v": self.grad.w2_v, "do_divider": self.grad.divider,
                "lobes_s": [list(x) for x in self.grad.lobes_s]},
        }


def cycle_steps(p: CPMGParams) -> tuple[CycleStep, ...]:
    """The cycle's steps, each with the receiver phase the first echo's coherence pathway gives it
    (the excitation to p = +1, the refocusing to p = -1: -phi90 + 2 phi180, relative to step 0)."""
    cyc = PHASE_CYCLES[p.phase_cycle]
    phases = [((rot + (180.0 if inv else 0.0)) % 360.0, (rot + p.refocus_phase_deg) % 360.0) for rot, inv in cyc]
    rx = pw.receiver_phases(phases, pw.cpmg_orders(1))
    return tuple(CycleStep(rot, inv, ph[0], ph[1], r) for (rot, inv), ph, r in zip(cyc, phases, rx))


def _fir_half_s(p: CPMGParams, fs_ai: float) -> float:
    """Half the demodulator's FIR as ``record.demod_for`` designs it."""
    ntaps = int(8 * fs_ai / (1.2 * p.bandwidth_hz)) | 1
    return ntaps / 2 / fs_ai


def stejskal_tanner_b(g_t_per_m: float, delta_s: float, big_delta_s: float) -> float:
    """b = gamma^2 G^2 delta^2 (Delta - delta / 3), s/m^2, for rectangular lobes of area G delta."""
    return (hw.GAMMA_1H * g_t_per_m * delta_s) ** 2 * (big_delta_s - delta_s / 3)


def _gradient(p: CPMGParams, fs: float, m: int, period: float, p90: tuple[int, int], p180: tuple[int, int],
              window: float, do_bits: int) -> tuple[list[str], list[str], GradientProgram | None]:
    """The PGSE lobes' rules and their DigitalOut patterns.  Every time is from the run's start."""
    g = p.gradient
    probs: list[str] = []
    warns: list[str] = []
    mh = p.hahn_periods
    if mh < 1:
        return ["gradient lobes need a Hahn delay (hahn_periods >= 1) to sit in"], warns, None
    if not 0 < g.current_a <= hw.GRAD_MAX_A:
        probs.append(f"gradient current {g.current_a} A is outside (0, {hw.GRAD_MAX_A}] A (the set-point's cap)")
    if g.delta_s <= 0 or g.start_s < 0 or g.settle_s < 0:
        probs.append("gradient delta_s must be positive, start_s and settle_s not negative")
        return probs, warns, None
    # one tau1 of pattern, on a divider that divides tau1 exactly, so lobe 2 is exactly tau1 after lobe 1
    tau1_ticks = (2 * mh + 1) * m // 2
    div = max(1, math.ceil(tau1_ticks / do_bits))
    while tau1_ticks % div:
        div += 1
    n = tau1_ticks // div
    bit = div / fs
    tau1 = tau1_ticks / fs
    on = int(round(g.start_s / bit))
    width = max(1, int(round(g.delta_s / bit)))
    dis = math.ceil(hw.GRAD_DISCHARGE_S / bit - 1e-9)
    if on + width + dis > n:
        probs.append(f"lobe 1 ({(on + width) * bit * 1e3:.2f} ms with its discharge) does not end inside tau1 = {tau1 * 1e3:.2f} ms")
    en = np.zeros(n, np.uint8)
    en[on:on + width] = 1
    clamp = np.ones(n, np.uint8)
    clamp[on:on + width + dis] = 0
    t_on, t_off = on * bit, (on + width) * bit
    i = g.current_a
    up = i * hw.GRAD_INDUCTANCE_H / hw.GRAD_SUPPLY_V
    down = i * hw.GRAD_INDUCTANCE_H / hw.GRAD_DISCHARGE_V
    delta_eff = t_off - t_on - up / 2 + down / 2
    gt = i * hw.GRAD_T_PER_M_PER_A
    b = stejskal_tanner_b(gt, delta_eff, tau1)
    clear = hw.GRAD_DISCHARGE_S + g.settle_s
    s90, n90 = p90
    s180, n180 = p180
    t90_end = (s90 + n90) / fs
    t180 = mh * period + s180 / fs
    t180_end = mh * period + (s180 + n180) / fs
    echo1 = (s90 + n90 / 2) / fs + (2 * mh + 1) * period
    if t_on < hw.GRAD_PRECHARGE_S:
        probs.append(f"lobe 1 starts {t_on * 1e3:.3f} ms into the run: IDLE_CLAMP needs {hw.GRAD_PRECHARGE_S * 1e3:.1f} ms "
                     "to precharge the bootstrap before it")
    if t_on < t90_end + g.settle_s:
        probs.append("lobe 1 starts during or too soon after the 90")
    if t_off + clear > t180:
        probs.append(f"lobe 1's current is not discharged and settled ({(t_off + clear) * 1e3:.3f} ms) before the "
                     f"180 starts ({t180 * 1e3:.3f} ms): lengthen hahn_periods or shorten the lobe")
    if tau1 + t_on < t180_end + g.settle_s:
        probs.append("lobe 2 starts during or too soon after the 180")
    if tau1 + t_off + clear > echo1 - window / 2:
        probs.append(f"lobe 2's current is not discharged and settled ({(tau1 + t_off + clear) * 1e3:.3f} ms) before "
                     f"the PGSE echo's window ({(echo1 - window / 2) * 1e3:.3f} ms)")
    if tau1 - (t_off + bit * dis) + t_on < hw.GRAD_PRECHARGE_S:
        probs.append("IDLE_CLAMP has less than its 0.5 ms to precharge between the lobes")
    if t_off - t_on < 2 * up:
        warns.append(f"the lobe ({(t_off - t_on) * 1e6:.0f} us) is barely longer than its {up * 1e6:.0f} us ramp: "
                     "it has almost no flat top, and b depends on the ramp model")
    if 2 * (t_off - t_on) > p.max_gradient_duty * p.repetition_s:
        probs.append(f"gradient duty {2 * (t_off - t_on) / p.repetition_s * 100:.2f} % per repetition exceeds "
                     f"max_gradient_duty {p.max_gradient_duty * 100:.1f} %")
    lines = {"AD3_GRAD_EN": en, "AD3_IDLE_CLAMP": clamp}
    prog = GradientProgram(div, n, lines, 2, i / hw.GRAD_A_PER_V, i, gt, t_off - t_on, delta_eff, tau1, up, down, b,
                           ((t_on, t_off + down), (tau1 + t_on, tau1 + t_off + down)))
    return probs, warns, prog


def check(p: CPMGParams, limits: HardwareLimits = HardwareLimits()) -> tuple[list[str], list[str], dict]:
    """(problems, warnings, derived): everything that stops the sequence from being played as asked,
    what is legal but doubtful, and the derived timing ``compile_cpmg`` builds from."""
    probs: list[str] = []
    warns: list[str] = []
    fs = limits.system_clock_hz
    d: dict = {}
    if p.phase_cycle not in PHASE_CYCLES:
        probs.append(f"phase_cycle {p.phase_cycle!r} is not one of {sorted(PHASE_CYCLES)}")
        return probs, warns, d
    if p.reference not in REFERENCES:
        probs.append(f"reference {p.reference!r} is not one of {REFERENCES}")
    if p.integration not in ("box", "matched"):
        probs.append(f"integration {p.integration!r} is not box or matched")
    if p.n_echoes < 1:
        probs.append("n_echoes must be at least 1")
    if p.hahn_periods < 0 or p.ste_periods < 0:
        probs.append("hahn_periods and ste_periods must be 0 or more")
        return probs, warns, d
    if p.ste_periods and (p.hahn_periods or p.gradient is not None):
        probs.append("a stimulated-echo read (ste_periods) takes no Hahn delay and no acquisition gradient: PGSTE's "
                     "lobes belong to its preparation (nmr_ad3.prep)")
    ncyc = len(PHASE_CYCLES[p.phase_cycle])
    # (the phase cycle itself is checked against the coherence pathways once the program is built:
    # compile_cpmg, CPMGSequence.cycle_check)
    if p.n_scans < 1 or p.n_scans % ncyc:
        probs.append(f"n_scans = {p.n_scans} is not a whole number of {p.phase_cycle} cycles ({ncyc} steps)")
    for name, a in (("a90", p.a90), ("a180", p.a180)):
        if not 0 < a <= 1:
            probs.append(f"{name} = {a} is outside (0, 1]")
    if not 0 < p.tx_amplitude_v <= limits.w1_max_v:
        probs.append(f"tx_amplitude_v = {p.tx_amplitude_v} V is outside W1's (0, {limits.w1_max_v}] V")
    if p.synthetic_echo < 0 or p.synthetic_echo > 1:
        probs.append(f"synthetic_echo = {p.synthetic_echo} is outside [0, 1]")
    if abs(p.synthetic_scale) > 1:
        probs.append(f"synthetic_scale = {p.synthetic_scale} is outside [-1, 1]")
    if p.synthetic_profile is not None:
        if p.synthetic_echo <= 0:
            probs.append("synthetic_profile needs synthetic_echo > 0 (synthetic mode)")
        if len(p.synthetic_profile) != p.n_echoes:
            probs.append(f"synthetic_profile has {len(p.synthetic_profile)} values for {p.n_echoes} echoes")
        if p.synthetic_profile and max(abs(v) for v in p.synthetic_profile) > 1:
            probs.append("synthetic_profile values must lie in [-1, 1]")

    # the DigitalOut bit and the period, in whole bits of both clocks
    if limits.do_clock_hz != fs:
        probs.append(f"DigitalOut's clock {limits.do_clock_hz / 1e6} MHz is not the system clock {fs / 1e6} MHz")
    m_nom = p.echo_spacing_s * fs
    div = p.do_divider or max(1, math.ceil(m_nom / limits.do_bits), math.ceil(fs / (2 * p.sclk_half_bits * p.sclk_max_hz) - 1e-9))
    while p.do_divider is None and round(m_nom / (2 * div)) * 2 > limits.do_bits:
        div += 1
    m = int(round(m_nom / (2 * div))) * 2 * div
    if m <= 0:
        probs.append(f"echo_spacing_s = {p.echo_spacing_s} is too short")
        return probs, warns, d
    period = m / fs
    mdo = m // div
    d.update(divider=div, m=m, period=period, mdo=mdo)
    if abs(period - p.echo_spacing_s) > 1e-12:
        warns.append(f"tE rounded to {period * 1e6:.4f} us (a whole number of {2 * div}-tick DigitalOut bit pairs)")
    if m > limits.carrier_samples:
        probs.append(f"tE = {period * 1e6:.2f} us is {m} carrier samples; W1 holds {limits.carrier_samples} "
                     f"({limits.carrier_samples / fs * 1e6:.1f} us) in this buffer configuration")
    if mdo > limits.do_bits:
        probs.append(f"a period is {mdo} DigitalOut bits at divider {div}; the buffer holds {limits.do_bits}")
    program, echo_periods, n_periods = gate_program(p)
    probs += program_problems(program)
    d.update(program=program, echo_periods=echo_periods)
    if 2 * n_periods > limits.am_samples:
        probs.append(f"{p.n_echoes} echoes after a {p.hahn_periods}-period Hahn delay need {2 * n_periods} gate points; "
                     f"the AM node holds {limits.am_samples} "
                     f"(at most {limits.am_samples // 2 - 1} echoes)")

    cyc = int(round(p.f0_hz * period))
    f_tx = cyc / period
    d.update(cycles=cyc, f_tx=f_tx)
    if f_tx >= fs / 4:
        probs.append(f"f_TX = {f_tx / 1e6:.3f} MHz is at or above W1's f_sys / 4 = {fs / 4e6:.2f} MHz cut-off")

    # the pulses, in whole ticks, each inside its own half of the period
    n90, n180 = int(round(p.t90_s * fs)), int(round(p.t180 * fs))
    s90 = int(round(m / 4 - n90 / 2))
    s180 = int(round(3 * m / 4 - n180 / 2))
    d.update(p90=(s90, n90), p180=(s180, n180))
    if n90 < 1 or n180 < 1:
        probs.append("a pulse is shorter than one 8 ns tick")
    if 2 * int(round(p.ramp_s * fs)) > min(n90, n180):
        probs.append(f"ramp_s = {p.ramp_s * 1e6:.2f} us twice over is longer than the shorter pulse")
    mg = CELL_MARGIN_S * fs
    if s90 < mg or s90 + n90 > m / 2 - mg:
        probs.append(f"the 90 ({n90 / fs * 1e6:.2f} us at {m / 4 / fs * 1e6:.2f} us) is not {CELL_MARGIN_S * 1e6:.0f} us "
                     f"inside the first half of the {period * 1e6:.2f} us period")
    if s180 < m / 2 + mg or s180 + n180 > m - mg:
        probs.append(f"the 180 ({n180 / fs * 1e6:.2f} us at {3 * m / 4 / fs * 1e6:.2f} us) is not {CELL_MARGIN_S * 1e6:.0f} us "
                     f"inside the second half of the period")
    duty = (n180 * p.n_echoes + n90) / (n_periods * m)
    if duty > p.max_tx_duty:
        probs.append(f"TX duty {duty * 100:.1f} % exceeds max_tx_duty {p.max_tx_duty * 100:.0f} %")

    # T/R edges, in DigitalOut bits
    fdo = fs / div
    nf = trs.frame_samples(p.sclk_half_bits)
    t_s180, t_e180 = s180 / fs, (s180 + n180) / fs
    r_tx = math.floor((t_s180 - p.tr_lead_s) * fdo + 1e-9)
    r_rx = math.ceil((t_e180 + p.rx_delay_s) * fdo - 1e-9)
    off = math.ceil(r_rx + p.clamp_release_s * fdo - 1e-9)
    d.update(fdo=fdo, nf=nf, r_tx=r_tx, r_rx=r_rx, clamp_off=off)
    lead = t_s180 - (r_tx / fdo + DO_LATENCY_S)
    if lead < trs.T_ON_MAX_S + T_ON_MARGIN_S:
        probs.append(f"the TX edge is {lead * 1e9:.0f} ns before the 180 (with DigitalOut's {DO_LATENCY_S * 1e9:.0f} ns "
                     f"latency): the switch needs {trs.T_ON_MAX_S * 1e9:.0f} ns (t_ON max) + {T_ON_MARGIN_S * 1e9:.0f} ns")
    if p.rx_delay_s < 0:
        probs.append("rx_delay_s is negative: the receiver would connect during the 180")
    if p.clamp_release_s < trs.T_OFF_MAX_S:
        probs.append(f"clamp_release_s {p.clamp_release_s * 1e9:.0f} ns is shorter than the switch's t_OFF max "
                     f"{trs.T_OFF_MAX_S * 1e9:.0f} ns")
    if r_rx - nf <= r_tx:
        probs.append("the RX frame would start before the TX frame's CS edge: lengthen the 180 or rx_delay_s, "
                     "or shorten the frame (do_divider)")
    if off > mdo:
        probs.append("the clamp would still be on at the end of the period: shorten clamp_release_s or the 180")
    sclk = fdo / (2 * p.sclk_half_bits)
    if sclk > min(trs.SCLK_MAX_HZ, p.sclk_max_hz) * (1 + 1e-9):
        probs.append(f"SCLK {sclk / 1e6:.2f} MHz exceeds {min(trs.SCLK_MAX_HZ, p.sclk_max_hz) / 1e6:.1f} MHz")
    if r_tx - nf < 1:
        probs.append("the TX frame would start before the period does")

    # the echo window: after the clamp opens in the period before, before the next TX frame starts
    w = p.window
    c90 = (s90 + n90 / 2) / fs
    fs_ai = fs / p.divider
    fir = _fir_half_s(p, fs_ai)
    w_lo, w_hi = c90 - w / 2, c90 + w / 2
    d.update(window=w, fir_half=fir)
    if w <= 0:
        probs.append("echo_window_s must be positive")
    if w_hi > (r_tx - nf) / fdo:
        probs.append(f"the echo window ends {(w_hi - (r_tx - nf) / fdo) * 1e6:.2f} us after the next TX frame starts")
    clamp_open = off / fdo + DO_LATENCY_S
    if w_lo + period < clamp_open:
        probs.append("the echo window starts while the receiver is still clamped")
    elif w_lo + period - clamp_open < fir:
        warns.append(f"the echo window starts {(w_lo + period - clamp_open) * 1e6:.1f} us after the clamp opens, "
                     f"inside the demodulator's {fir * 1e6:.1f} us half-length: the 180's tail leaks in")

    # the PGSE lobes
    if p.gradient is not None:
        gp, gw, grad = _gradient(p, fs, m, period, (s90, n90), (s180, n180), w, limits.do_bits)
        probs += gp
        warns += gw
        d.update(grad=grad)
    elif p.synthetic_diffusion_m2_s:
        warns.append("synthetic_diffusion_m2_s does nothing without gradient lobes")

    # acquisition
    nch = len(p.record_channels)
    if nch > 1 and p.divider < 22:
        probs.append(f"{nch} channels at 125/{p.divider} MS/s: the record link fails above 2 x 125/22 MS/s (WP4)")
    held = limits.ai_buffer / fs_ai
    if held < 1.5 * HOST_POLL_GAP_S:
        warns.append(f"the AnalogIn buffer holds {held * 1e3:.1f} ms at 125/{p.divider} MS/s, against host poll gaps of "
                     f"up to {HOST_POLL_GAP_S * 1e3:.0f} ms: expect scans repeated for a stream that was not whole "
                     "(buffer configuration 0 holds 2.0 ms, 5 holds 1.0 ms)")
    if p.reference == "loopback" and p.signal_channel == 4:
        warns.append("signal and reference are both W1's loopback")
    run = n_periods * period
    if p.repetition_s < run + 0.05:
        probs.append(f"repetition_s {p.repetition_s} s is shorter than the run ({run * 1e3:.1f} ms) plus 50 ms")
    st = rec.RecordSettings(p.record_channels, fs, p.divider, fs_ai, run + p.tail_s, int(round((run + p.tail_s) * fs_ai)),
                            (p.range_v,) * nch, (0.0,) * nch, api.TRIGSRC_PC)
    try:
        rec.demod_for(st, f_tx, p.bandwidth_hz, channel=p.signal_channel)
    except rec.RecordError as exc:
        probs.append(str(exc))
    if p.n_reference_pulses < 1 or p.n_reference_pulses > p.n_echoes:
        probs.append("n_reference_pulses must be 1 .. n_echoes")
    if not 1 <= p.fit_from_echo <= p.n_echoes - (3 if p.fit_offset else 2):
        probs.append("fit_from_echo leaves too few echoes to fit")
    d.update(run=run, n_periods=n_periods)
    return probs, warns, d


def compile_cpmg(p: CPMGParams, limits: HardwareLimits = HardwareLimits()) -> CPMGSequence:
    """The sequence's buffers and timing, or SequenceError with every reason it cannot be played."""
    probs, warns, d = check(p, limits)
    if probs:
        raise SequenceError(probs)
    m, div, mdo, nf = d["m"], d["divider"], d["mdo"], d["nf"]
    n_periods = d["n_periods"]

    gate = np.zeros(2 * n_periods)
    for q in d["program"]:
        gate[q.cell] = q.amplitude
    if p.synthetic_echo > 0:                        # the 90 slot replays the excitation where each echo is
        j = np.asarray(d["echo_periods"])
        if p.synthetic_profile is not None:
            gate[2 * j] = np.asarray(p.synthetic_profile, dtype=np.float64)
        else:
            gate[2 * j] = p.synthetic_echo * np.exp(-j * d["period"] / p.synthetic_t2_s)
            if d.get("grad") is not None and p.synthetic_diffusion_m2_s:
                gate[2 * j] *= math.exp(-d["grad"].b_s_per_m2 * p.synthetic_diffusion_m2_s)
        gate[2 * j] *= p.synthetic_scale

    # one period of the T/R lines
    cs, sclk, sdi, tg = np.ones(mdo, np.uint8), np.zeros(mdo, np.uint8), np.zeros(mdo, np.uint8), np.zeros(mdo, np.uint8)
    for rise, word in ((d["r_tx"], trs.frame(trs.TX)), (d["r_rx"], trs.frame(trs.RX))):
        f = trs.frame_waveform(word, p.sclk_half_bits)
        cs[rise - nf:rise], sclk[rise - nf:rise], sdi[rise - nf:rise] = f["cs"], f["sclk"], f["sdi"]
    tg[d["r_tx"]:d["clamp_off"]] = 1
    pf = trs.frame_waveform(trs.frame(trs.TX), p.sclk_half_bits)
    one, zero = np.ones(1, np.uint8), np.zeros(1, np.uint8)
    pre = {"AD3_SPI_CS": np.concatenate([one, pf["cs"], one]), "AD3_SPI_SCLK": np.concatenate([zero, pf["sclk"], zero]),
           "AD3_SPI_SDI": np.concatenate([zero, pf["sdi"], zero]), "AD3_TR_GATE": np.ones(nf + 2, np.uint8)}
    fdo = d["fdo"]
    tr = TRFrames(div, mdo, {"AD3_SPI_CS": cs, "AD3_SPI_SCLK": sclk, "AD3_SPI_SDI": sdi, "AD3_TR_GATE": tg}, pre,
                  d["r_tx"] / fdo, d["r_rx"] / fdo, d["clamp_off"] / fdo, (d["r_tx"] - nf) / fdo, (d["r_rx"] - nf) / fdo)
    seq = CPMGSequence(p, limits, m, d["period"], d["f_tx"], d["cycles"], n_periods, d["run"], d["run"] + p.tail_s,
                       d["p90"], d["p180"], gate, tr, cycle_steps(p), tuple(warns), d["program"], d["echo_periods"],
                       d.get("grad"))
    # the phase cycle against the first echoes' coherence pathways: losing signal is a problem, keeping
    # an offset or W1's AM leak a warning (a cycle with no PAP step keeps the leak)
    lost, kept = [], {}
    pap = any(inv for _, inv in PHASE_CYCLES[p.phase_cycle])
    for k, chk in enumerate(seq.cycle_check(), 1):
        named = {sv.name for sv in chk.survivors}
        lost += [f"echo {k}: {msg}" for msg in chk.problems if not any(n in msg for n in named)]
        for sv in chk.survivors:
            kept[sv.name] = max(kept.get(sv.name, 0.0), sv.weight)
    if lost:
        raise SequenceError(lost)
    cyc = [f"phase_cycle {p.phase_cycle!r} keeps {w:.2f} of {name} on the echoes" + ("" if pap else ": it has no PAP step")
           for name, w in kept.items()]
    return replace(seq, warnings=tuple(warns) + tuple(cyc))


# ------------------------------------------------------------------ the instruments
def _pack(bits: np.ndarray) -> Any:
    b = np.packbits(np.asarray(bits, np.uint8), bitorder="little")
    return (c_ubyte * len(b)).from_buffer_copy(b.tobytes())


def program_w1(ad3: Any, seq: CPMGSequence, step: CycleStep, trigger: int = api.TRIGSRC_PC) -> None:
    """W1: the carrier pattern for this step times its gate, armed on ``trigger``."""
    load_w1(ad3, seq.carrier(step), seq.gate_for(step), seq.run_s, seq.params.tx_amplitude_v, seq.fs, trigger)


def w1_arrays(data: Any, gate: Any) -> tuple[Any, Any]:
    """The carrier pattern and the gate as the ctypes arrays the SDK takes (built from numpy in one
    copy: element by element, 16 Ki points cost about a millisecond, which matters inside a gap).
    A closed cell (0) is written as ``GATE_CLOSED``."""
    if not isinstance(gate, ctypes.Array):
        gate = np.where(np.asarray(gate, dtype=float) == 0.0, GATE_CLOSED, gate)
    conv = lambda a: a if isinstance(a, ctypes.Array) else (c_double * len(a)).from_buffer_copy(
        np.ascontiguousarray(a, dtype=np.float64).tobytes())
    return conv(data), conv(gate)


def load_w1(ad3: Any, data: Any, gate: Any, run_s: float, amplitude_v: float, rate_hz: float,
            trigger: int) -> None:
    """W1 as one period of carrier pattern (``data`` at ``rate_hz``) times a whole-run AM gate;
    ``data`` and ``gate`` as numpy arrays or as ``w1_arrays``' ctypes arrays."""
    data, gate = w1_arrays(data, gate)
    dwf, h, ch = ad3.dwf, ad3.hdwf, c_int(hw.W1)
    car, am = c_int(api.ANALOG_OUT_NODE_CARRIER), c_int(api.ANALOG_OUT_NODE_AM)
    chk = lambda rc, what: api.check(dwf, rc, what)
    chk(dwf.FDwfAnalogOutReset(h, ch), "FDwfAnalogOutReset")
    chk(dwf.FDwfAnalogOutNodeEnableSet(h, ch, car, c_int(1)), "carrier enable")
    chk(dwf.FDwfAnalogOutNodeFunctionSet(h, ch, car, c_ubyte(api.FUNC_CUSTOM_PATTERN)), "carrier function")
    chk(dwf.FDwfAnalogOutNodeFrequencySet(h, ch, car, c_double(rate_hz)), "carrier rate")
    chk(dwf.FDwfAnalogOutNodeAmplitudeSet(h, ch, car, c_double(amplitude_v)), "carrier amplitude")
    chk(dwf.FDwfAnalogOutNodeOffsetSet(h, ch, car, c_double(0.0)), "carrier offset")
    chk(dwf.FDwfAnalogOutNodeDataSet(h, ch, car, data, c_int(len(data))), "carrier data")
    chk(dwf.FDwfAnalogOutNodeEnableSet(h, ch, am, c_int(1)), "AM enable")
    chk(dwf.FDwfAnalogOutNodeFunctionSet(h, ch, am, c_ubyte(api.FUNC_CUSTOM)), "AM function")
    chk(dwf.FDwfAnalogOutNodeFrequencySet(h, ch, am, c_double(1.0 / run_s)), "AM frequency")
    chk(dwf.FDwfAnalogOutNodeAmplitudeSet(h, ch, am, c_double(100.0)), "AM amplitude")
    chk(dwf.FDwfAnalogOutNodeOffsetSet(h, ch, am, c_double(-100.0)), "AM offset")
    chk(dwf.FDwfAnalogOutNodeDataSet(h, ch, am, gate, c_int(len(gate))), "AM data")
    chk(dwf.FDwfAnalogOutRunSet(h, ch, c_double(run_s)), "FDwfAnalogOutRunSet")
    chk(dwf.FDwfAnalogOutRepeatSet(h, ch, c_int(1)), "FDwfAnalogOutRepeatSet")
    chk(dwf.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "FDwfAnalogOutIdleSet")
    chk(dwf.FDwfAnalogOutTriggerSourceSet(h, ch, c_ubyte(trigger)), "FDwfAnalogOutTriggerSourceSet")
    chk(dwf.FDwfAnalogOutConfigure(h, ch, c_int(1)), "FDwfAnalogOutConfigure (arm)")


def program_w2(ad3: Any, seq: CPMGSequence) -> None:
    """W2 at the lobes' current set-point for the whole scan: GRAD_EN alone gates the current, so the
    set-point needs no timing (the scan's safe state puts W2 back to 0 V)."""
    if seq.grad is None:
        return
    dwf, h, ch = ad3.dwf, ad3.hdwf, c_int(hw.W2)
    node = c_int(api.ANALOG_OUT_NODE_CARRIER)
    chk = lambda rc, what: api.check(dwf, rc, what)
    chk(dwf.FDwfAnalogOutReset(h, ch), "FDwfAnalogOutReset(W2)")
    chk(dwf.FDwfAnalogOutIdleSet(h, ch, c_int(api.ANALOG_OUT_IDLE_OFFSET)), "W2 idle")
    chk(dwf.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "W2 enable")
    chk(dwf.FDwfAnalogOutNodeFunctionSet(h, ch, node, c_ubyte(api.FUNC_DC)), "W2 function")
    chk(dwf.FDwfAnalogOutNodeAmplitudeSet(h, ch, node, c_double(0.0)), "W2 amplitude")
    chk(dwf.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(seq.grad.w2_v)), "W2 set-point")
    chk(dwf.FDwfAnalogOutConfigure(h, ch, c_int(1)), "FDwfAnalogOutConfigure(W2)")


def _digital_out(ad3: Any, lines: dict[Any, np.ndarray], divider: int, run_s: float, trigger: int,
                 start: bool = True, own: dict[Any, tuple[int, int]] | None = None,
                 init: dict[Any, int] | None = None) -> None:
    """One DigitalOut run: each line (a name, or a spare line's DIO number, idle low) a custom channel
    at ``divider`` and looping, or, for the lines in ``own``, at its own (divider, repetitions) and then
    its FIRST bit (bench S9: not the last); a line in ``init`` holds its first bit for that many clock ticks before the rest
    (``FDwfDigitalOutDividerInitSet``: bench S9, a start delay that drives the first bit, not idle)."""
    own, init = own or {}, init or {}
    dwf, h = ad3.dwf, ad3.hdwf
    chk = lambda rc, what: api.check(dwf, rc, what)
    chk(dwf.FDwfDigitalOutReset(h), "FDwfDigitalOutReset")
    for line in hw.DIO_LINES:
        idle = api.DIGITAL_OUT_IDLE_HIGH if line.safe_level else api.DIGITAL_OUT_IDLE_LOW
        chk(dwf.FDwfDigitalOutIdleSet(h, c_int(line.dio), c_int(idle)), f"FDwfDigitalOutIdleSet({line.name})")
    for name, bits in lines.items():
        c = c_int(name if isinstance(name, int) else hw.DIO_BY_NAME[name].dio)
        if isinstance(name, int):
            chk(dwf.FDwfDigitalOutIdleSet(h, c, c_int(api.DIGITAL_OUT_IDLE_LOW)), f"FDwfDigitalOutIdleSet(DIO{name})")
        chk(dwf.FDwfDigitalOutEnableSet(h, c, c_int(1)), f"FDwfDigitalOutEnableSet({name})")
        chk(dwf.FDwfDigitalOutTypeSet(h, c, c_int(api.DIGITAL_OUT_TYPE_CUSTOM)), f"FDwfDigitalOutTypeSet({name})")
        dv, reps = own.get(name, (divider, 0))
        chk(dwf.FDwfDigitalOutDividerSet(h, c, c_uint(dv)), f"FDwfDigitalOutDividerSet({name})")
        chk(dwf.FDwfDigitalOutDataSet(h, c, _pack(bits), c_uint(len(bits))), f"FDwfDigitalOutDataSet({name})")
        if reps:
            chk(dwf.FDwfDigitalOutRepetitionSet(h, c, c_uint(reps)), f"FDwfDigitalOutRepetitionSet({name})")
        if init.get(name):
            chk(dwf.FDwfDigitalOutDividerInitSet(h, c, c_uint(init[name])), f"FDwfDigitalOutDividerInitSet({name})")
    chk(dwf.FDwfDigitalOutRunSet(h, c_double(run_s)), "FDwfDigitalOutRunSet")
    chk(dwf.FDwfDigitalOutRepeatSet(h, c_uint(1)), "FDwfDigitalOutRepeatSet")
    chk(dwf.FDwfDigitalOutTriggerSourceSet(h, c_ubyte(trigger)), "FDwfDigitalOutTriggerSourceSet")
    chk(dwf.FDwfDigitalOutConfigure(h, c_int(int(start))), "FDwfDigitalOutConfigure")


def _poll_until(ad3: Any, status: Callable[[], int], want: int, what: str, timeout_s: float) -> None:
    """Poll without sleeping (each AD3 status call takes ~0.12 ms over USB): for the gap's critical
    path, where a 1 ms sleep between polls costs the gap a millisecond or more."""
    clock = getattr(ad3.dwf, "host_time", time.perf_counter)
    end = clock() + timeout_s
    while status() != want:
        if clock() > end:
            raise rec.RecordError(f"{what} did not reach state {want} in {timeout_s} s")


def _wait_state(ad3: Any, status: Callable[[], int], want: int, what: str, timeout_s: float = 1.0) -> None:
    sleep = getattr(ad3, "_sleep", time.sleep)
    waited = 0.0
    while status() != want:
        if waited >= timeout_s:
            raise rec.RecordError(f"{what} did not reach state {want} in {timeout_s} s")
        sleep(1e-3)
        waited += 1e-3


def w1_hold(seq: CPMGSequence) -> np.ndarray:
    """DIO12 over the run's first period, in the T/R lines' bits: high round the 90, to be played once
    (DigitalOut then holds the first bit, low: the 90 is always more than the margin into the period)."""
    s90, n90 = seq.p90
    mg, div = W1_HOLD_MARGIN_S * seq.fs, seq.tr.divider
    bits = np.zeros(seq.tr.bits_per_period, np.uint8)
    bits[math.floor((s90 - mg) / div):math.ceil((s90 + n90 + mg) / div)] = 1
    return bits


def program_tr(ad3: Any, seq: CPMGSequence, trigger: int = api.TRIGSRC_PC) -> None:
    """Hand the four T/R lines to DigitalOut, put the switch in TX with a one-shot frame, then arm the
    periodic frames, and W1's hold line for the 90, on the PC trigger."""
    tx_preframe(ad3, seq, seq.grad is not None)
    tr = seq.tr
    lines: dict[Any, np.ndarray] = {**tr.lines, hw.W1_HOLD_DIO: w1_hold(seq)}
    own: dict[Any, tuple[int, int]] = {hw.W1_HOLD_DIO: (tr.divider, 1)}
    if seq.grad is not None:                        # one tau1 pattern each, twice, on their own divider
        lines.update(seq.grad.lines)
        own.update({name: (seq.grad.divider, seq.grad.repetition) for name in GRAD_LINES})
    _digital_out(ad3, lines, tr.divider, seq.run_s, trigger, own=own)


def tx_preframe(ad3: Any, seq: CPMGSequence, grad: bool) -> None:
    """The T/R lines (and with ``grad`` the gradient lines, held low) handed to DigitalOut, and the
    switch put in TX with a one-shot frame; DigitalOut is left stopped."""
    dwf, h = ad3.dwf, ad3.hdwf
    chk = lambda rc, what: api.check(dwf, rc, what)
    tr = seq.tr
    fdo = seq.fs / tr.divider
    npre = len(tr.preframe["AD3_SPI_CS"])
    release = TR_MASK | (GRAD_MASK if grad else 0)
    pre = dict(tr.preframe)
    if grad:                                        # the gradient lines too, held low through the pre-frame
        pre.update({name: np.zeros(npre, np.uint8) for name in GRAD_LINES})
    # 1. DigitalOut takes the lines, stopped: an AD3 DigitalOut idle level drives only a channel that
    #    is enabled, so the pre-frame's channels are set up first and hold their safe idle levels
    _digital_out(ad3, pre, tr.divider, npre / fdo, api.TRIGSRC_NONE, start=False)
    # 2. DigitalIO lets go of them: output enable AND output value cleared, in one configure.  On the
    #    AD3 a line DigitalIO no longer enables but whose DigitalIO value is still 1 is held off, not
    #    given to DigitalOut (bench, 2026-10-20: enable 0 + value 1 reads 0 whatever DigitalOut plays)
    chk(dwf.FDwfDigitalIOOutputSet(h, c_uint(hw.DIO_SAFE_VALUE & ~release)), "FDwfDigitalIOOutputSet (release)")
    chk(dwf.FDwfDigitalIOOutputEnableSet(h, c_uint(hw.DIO_MASK & ~release)), "FDwfDigitalIOOutputEnableSet (release)")
    chk(dwf.FDwfDigitalIOConfigure(h), "FDwfDigitalIOConfigure")
    # 3. the switch to TX, once
    chk(dwf.FDwfDigitalOutConfigure(h, c_int(1)), "FDwfDigitalOutConfigure (pre-frame)")
    sts = c_ubyte()

    def do_state() -> int:
        chk(dwf.FDwfDigitalOutStatus(h, byref(sts)), "FDwfDigitalOutStatus")
        return sts.value

    _wait_state(ad3, do_state, api.DWF_STATE_DONE, "the TX pre-frame")


# ------------------------------------------------------------------ one scan
@dataclass
class ScanData:
    step: CycleStep
    iq: np.ndarray
    t: np.ndarray
    reference_rad: float
    reference_iq: np.ndarray | None       # the loopback's IQ over the reference windows, when used
    reference_t: np.ndarray | None
    report: rec.StreamReport
    attempts: int
    reload_s: float | None = None         # after a preparation: the PC trigger to W1 re-armed (host time)
    extra_receiver_deg: float = 0.0       # a preparation's cycle step adds this to the receiver phase
    record_lead_s: float = 0.0            # how much earlier than W1 the record started (its trigger's)


def _windows(t: np.ndarray, centres: np.ndarray, width: float) -> np.ndarray:
    """Index arrays (len(centres), L): an odd number L of samples spanning ``width``, centred on the
    sample nearest each centre, so every window sits the same way round its echo to within half a
    sample (edges found by comparison would move by a sample wherever an edge falls on a sample)."""
    dt = t[1] - t[0]
    half = max(0, int(round(width / dt / 2)))
    mid = np.rint((np.asarray(centres) - t[0]) / dt).astype(np.int64)
    first = np.clip(mid - half, 0, len(t) - (2 * half + 1))
    return first[:, None] + np.arange(2 * half + 1)[None, :]


def _reference_windows(seq: CPMGSequence, step: CycleStep) -> tuple[np.ndarray, np.ndarray, float]:
    """(centres, programmed phases rad, width) of the windows the reference phase is taken over."""
    p = seq.params
    pulses = [q for q in seq.pulses(step) if q.kind == ("90" if p.reference == "pulse90" else "180")]
    if p.reference != "pulse90":
        pulses = pulses[:p.n_reference_pulses]
    width = (pulses[0].end_s - pulses[0].start_s) + 2.0 / p.bandwidth_hz
    return (np.array([q.centre_s for q in pulses]), np.radians([q.phase_deg for q in pulses]), width)


def reference_phase(seq: CPMGSequence, step: CycleStep, iq: np.ndarray, t: np.ndarray) -> float:
    """The scan's start phase: the phase of the reference pulses less what they were programmed with."""
    c, ph, w = _reference_windows(seq, step)
    idx = _windows(t, c, w)
    return float(np.angle(np.sum(iq[idx] * np.exp(-1j * ph)[:, None])))


class SegmentError(rec.RecordError):
    """A split sequence's acquisition was not armed before its gap ended (the scan is repeated)."""


def wait_ready(ad3: Any, repetition_s: float) -> None:
    """Wait until the last scan's ``repetition_s`` is over, then count this scan's from now.  The time is
    kept on the open device, so it holds across a sweep's points and for a scan that is repeated: any
    scan, whole or not, has excited the spins."""
    ready = getattr(ad3, "_scan_ready_at", None)
    if ready is not None:
        wait = ready - time.monotonic()
        if wait > 0:
            getattr(ad3, "_sleep", time.sleep)(wait)
    ad3._scan_ready_at = time.monotonic() + repetition_s


def acquire_scan(ad3: Any, seq: CPMGSequence, step: CycleStep, recorder: rec.Recorder | None = None,
                 prep: Any = None, prep_step: int = 0) -> ScanData:
    """One scan: arm W1, the T/R frames and the record on the PC trigger, trigger, wait, read; the
    device is put back in its safe state whatever happens.  Repeated up to ``max_retries`` times
    if the stream is not whole.

    With ``prep`` (a compiled preparation segment, ``nmr_ad3.prep``): the record and the T/R frames
    are armed on the gap's end (``prep.trigger``: W2's start, or DigitalIn's detector on a DigitalOut
    edge) before the PC trigger, after the TX pre-frame, so the switch stays in TX through the
    preparation; the preparation arms W1 with its own pulses (and its timer) on the PC trigger; once
    W1 has played the preparation the host reloads it with the acquisition, armed on the gap's end.  If that reload ends less than
    ``prep.margin_s`` before the gap does, the scan is refused (``SegmentError``) and repeated."""
    p = seq.params
    r = recorder or rec.Recorder(ad3)
    last: Exception | None = None
    trig = api.TRIGSRC_PC if prep is None else prep.trigger
    reload_s = None
    gap_s = 0.0 if prep is None else prep.wait_s
    for attempt in range(1, p.max_retries + 2):
        wait_ready(ad3, p.repetition_s)          # the first scan of a run and a repeated one too: the spins recover
        try:
            st = r.configure(seconds=seq.record_s, divider=p.divider, channels=p.record_channels, range_v=p.range_v,
                             trigger_source=trig)
            dm = rec.demod_for(st, seq.f_tx_hz, p.bandwidth_hz, channel=p.signal_channel)
            if prep is None:
                program_w2(ad3, seq)
                program_w1(ad3, seq, step)
                program_tr(ad3, seq)
                r.start(st, dm)
                api.check(ad3.dwf, ad3.dwf.FDwfDeviceTriggerPC(ad3.hdwf), "FDwfDeviceTriggerPC")
            else:
                prep.arm_lines(ad3, seq)                # the T/R frames on the gap's end (and what else it times)
                prep.arm(ad3, prep_step)
                payload = w1_arrays(seq.carrier(step), seq.gate_for(step, prep.echo_factor(prep_step)))   # before the gap
                r.start(st, dm)
                clock = getattr(ad3.dwf, "host_time", time.perf_counter)    # the mock gives its virtual clock
                t0 = clock()
                api.check(ad3.dwf, ad3.dwf.FDwfDeviceTriggerPC(ad3.hdwf), "FDwfDeviceTriggerPC")
                _poll_until(ad3, lambda: _ao_state(ad3), api.DWF_STATE_DONE, "the preparation",
                            timeout_s=max(1.0, 2 * prep.run_s))
                load_w1(ad3, *payload, seq.run_s, p.tx_amplitude_v, seq.fs, trig)
                armed = clock() - t0
                reload_s = armed
                if armed > prep.wait_s - prep.margin_s:
                    r.stop()
                    raise SegmentError(f"W1 was re-armed {armed * 1e3:.1f} ms after the trigger, within "
                                       f"{prep.margin_s * 1e3:.1f} ms of the {prep.wait_s * 1e3:.1f} ms gap's end")
            report = r.wait(seq.record_s + gap_s + 10.0)     # the record is armed through the gap
            iq = r.iq()
            t = dm.times(len(iq))
            ref_iq = ref_t = None
            if p.reference == "loopback":
                ref_iq, ref_t = _loopback_iq(r, st, dm, seq, step)
                ref = reference_phase(seq, step, ref_iq, ref_t)
            elif p.reference == "none":
                ref = 0.0
            else:
                ref = reference_phase(seq, step, iq, t)
            _wait_state(ad3, lambda: _ao_state(ad3), api.DWF_STATE_DONE, "W1's run", timeout_s=max(1.0, seq.run_s))
            on_scan = getattr(ad3, "on_scan", None)          # e.g. the room temperature (nmr_ad3.thermometer.ScanLog)
            if on_scan is not None:
                on_scan(seq.f_tx_hz)
            return ScanData(step, iq, t, ref, ref_iq, ref_t, report, attempt, reload_s,
                            prep.receiver_deg(prep_step) if prep is not None else 0.0,
                            prep.record_lead_s if prep is not None else 0.0)
        except (rec.StreamError, SegmentError) as exc:
            last = exc
        finally:
            ad3.safe_state()
    raise rec.RecordError(f"no whole stream in {p.max_retries + 1} attempts: {last}")


def _ao_state(ad3: Any) -> int:
    sts = c_ubyte()
    api.check(ad3.dwf, ad3.dwf.FDwfAnalogOutStatus(ad3.hdwf, c_int(hw.W1), byref(sts)), "FDwfAnalogOutStatus")
    return sts.value


def _loopback_iq(r: rec.Recorder, st: rec.RecordSettings, dm: rec.Demod, seq: CPMGSequence,
                 step: CycleStep) -> tuple[np.ndarray, np.ndarray]:
    """W1's loopback channel demodulated like the signal, over the span of the reference windows."""
    c, _, w = _reference_windows(seq, step)
    d4 = replace(dm, channel=4)
    ntaps = len(dm.taps)
    lo = max(0, int((c.min() - w) * st.fs_hz) // dm.decim * dm.decim)
    hi = min(st.expected, int((c.max() + w) * st.fs_hz) + ntaps)
    volts = r.raw(channel=4, start=lo, n=hi - lo)
    z = rec.demod_reference(volts, lo, d4)
    return z, d4.times(len(z), start=lo // dm.decim)


# ------------------------------------------------------------------ processing
@dataclass(frozen=True)
class PulseCheckRow:
    kind: str
    period: int
    centre_s: float
    centre_err_s: float             # measured centroid - programmed centre
    amplitude_v: float              # mean amplitude over the pulse, from the window's integral
    amplitude_ratio: float          # against what was programmed, relative to the first pulse of its kind
    phase_err_deg: float            # measured - programmed - reference


@dataclass(frozen=True)
class PulseCheck:
    rows: tuple[PulseCheckRow, ...]
    muted_90_db: float              # the gated-off 90's window in period 1 against the 90 (synthetic off)
    ok: bool
    problems: tuple[str, ...]


def pulse_check(seq: CPMGSequence, scan: ScanData, phase_tol_deg: float = 3.0, amp_tol: float = 0.05,
                time_tol_s: float = 0.2e-6) -> PulseCheck:
    """The realised pulses against the programmed ones, on the channel the reference was taken from:
    the 90, the first four 180s and the last one."""
    p = seq.params
    if p.reference == "loopback":
        iq, t = scan.reference_iq, scan.reference_t
    else:
        iq, t = scan.iq, scan.t
    pulses = seq.pulses(scan.step)
    p90 = [q for q in pulses if q.kind == "90"]
    p180 = [q for q in pulses if q.kind == "180"]
    chosen = p90 + p180[:4] + (p180[-1:] if len(p180) > 4 else [])
    if p.reference == "loopback":                      # the loopback IQ only spans the reference windows
        c, _, w = _reference_windows(seq, scan.step)
        chosen = [q for q in chosen if c.min() - w / 2 <= q.centre_s <= c.max() + w / 2]
    dt = t[1] - t[0]
    rows, probs = [], []
    first_amp: dict[str, float] = {}
    area = {k: seq.envelope(*pp).sum() / seq.fs for k, pp in (("90", seq.p90), ("180", seq.p180))}
    for q in chosen:
        dur = q.end_s - q.start_s
        w = dur + 4.0 / p.bandwidth_hz
        idx = _windows(t, np.array([q.centre_s]), w)[0]
        z = iq[idx]
        s = z.sum()
        amp = abs(s) * dt / area[q.kind]            # the pulse's mean amplitude over its flat-top-equivalent length
        pw = np.abs(z) ** 2
        centroid = float((t[idx] * pw).sum() / pw.sum()) if pw.sum() > 0 else float("nan")
        perr = math.degrees(np.angle(s * np.exp(-1j * (math.radians(q.phase_deg) + scan.reference_rad))))
        expect = q.centre_s + scan.record_lead_s
        key = q.kind
        if key not in first_amp:
            first_amp[key] = amp / q.amplitude
        ratio = (amp / q.amplitude) / first_amp[key]
        rows.append(PulseCheckRow(q.kind, q.period, q.centre_s, centroid - expect, amp, ratio, perr))
        if abs(perr) > phase_tol_deg:
            probs.append(f"{q.kind} in period {q.period}: phase off by {perr:.2f} deg")
        if abs(ratio - 1) > amp_tol:
            probs.append(f"{q.kind} in period {q.period}: amplitude {ratio:.3f} of the first")
        if abs(centroid - expect) > time_tol_s:
            probs.append(f"{q.kind} in period {q.period}: centre {(centroid - expect) * 1e9:.0f} ns off")
    if "90" in first_amp and "180" in first_amp:
        want = (p.a90 / p.a180)
        got = first_amp["90"] / first_amp["180"]
        if abs(got / want - 1) > amp_tol:
            probs.append(f"the 90 / 180 amplitude ratio is {got:.3f} of the programmed {want:.3f}")
    muted = float("nan")
    if p.synthetic_echo == 0 and p.reference != "loopback" and p90:
        q = p90[0]
        w = (q.end_s - q.start_s) + 2.0 / p.bandwidth_hz
        idx0 = _windows(t, np.array([q.centre_s]), w)[0]
        idx1 = _windows(t, np.array([q.centre_s + seq.period_s]), w)[0]
        e0, e1 = np.sum(np.abs(iq[idx0]) ** 2), np.sum(np.abs(iq[idx1]) ** 2)
        muted = 10 * math.log10(max(e1, 1e-30) / max(e0, 1e-30))
    return PulseCheck(tuple(rows), muted, not probs, tuple(probs))


@dataclass
class CPMGResult:
    params: CPMGParams
    sequence: dict
    echo_times_s: np.ndarray
    echoes: np.ndarray                  # complex, scan-averaged and phased: echoes on +real
    echoes_per_scan: np.ndarray         # complex (n_scans, N), each scan referenced and receiver-rotated
    phase_deg: float                    # the rotation that put the average on +real
    noise_v: float                      # rms per echo, from the imaginary part
    fit: ExpFit | None
    fit_error: str
    reference_deg: np.ndarray           # each scan's start phase
    attempts: list[int]
    reports: list[rec.StreamReport]
    pulse_checks: list[PulseCheck]
    trace_t: np.ndarray | None = None   # the scan-averaged, phased IQ trace
    trace: np.ndarray | None = None
    template: tuple[np.ndarray, np.ndarray] | None = None   # the matched filter's echo shape (tau, shape)
    reload_s: list[float | None] = field(default_factory=list)  # each scan's W1 reload after a preparation

    @property
    def snr(self) -> float:
        return float(self.echoes.real[0] / self.noise_v) if self.noise_v > 0 else float("inf")

    def describe(self) -> str:
        s = self.sequence
        lines = [f"CPMG: {self.params.n_echoes} echoes at tE {s['echo_spacing_s'] * 1e6:.3f} us, f_TX {s['f_tx_hz'] / 1e6:.6f} MHz "
                 f"({s['f_tx_offset_hz']:+.0f} Hz from f0), {len(self.reports)} scans ({self.params.phase_cycle})",
                 f"first echo {self.echoes.real[0] * 1e3:.3f} mV, noise {self.noise_v * 1e3:.4f} mV rms per echo "
                 f"(SNR {self.snr:.1f}), phased by {self.phase_deg:.1f} deg",
                 f"T2 fit: {self.fit.describe()}" if self.fit else f"T2 fit failed: {self.fit_error}"]
        bad = [c for c in self.pulse_checks if not c.ok]
        if self.pulse_checks:
            lines.append(f"pulse check: {len(self.pulse_checks) - len(bad)} of {len(self.pulse_checks)} scans as programmed"
                         + (f"; first problem: {bad[0].problems[0]}" if bad else ""))
        retried = sum(a - 1 for a in self.attempts)
        if retried:
            lines.append(f"{retried} scans repeated for a stream that was not whole")
        return "\n".join(lines)


def matched_template(tau: np.ndarray, windows: np.ndarray, amplitude: np.ndarray, dt: float,
                     max_echoes: int = 200) -> tuple[np.ndarray, np.ndarray] | None:
    """The echo's shape (tau grid, shape with peak 1) from the phased, scan-averaged windows.

    The echoes fall at every fraction of an IQ sample (tE is not a whole number of samples), so
    a template averaged sample by sample is blurred by up to half a sample, and an echo projected
    on it loses a percent or so depending on where it fell.  Instead each window, divided by its
    own amplitude, is pooled at its exact offsets from the echo's centre into bins of a quarter
    sample; each echo is then matched against the shape read off at its own offsets.  Only echoes
    above a fifth of the strongest are pooled."""
    a = np.asarray(amplitude, dtype=np.float64)
    if a.size == 0 or a.max() <= 0:
        return None
    use = np.flatnonzero(a > 0.2 * a.max())[:max_echoes]
    x = tau[use].ravel()
    y = (windows[use].real / a[use, None]).ravel()
    edges = np.arange(x.min() - dt / 8, x.max() + dt / 4, dt / 4)
    which = np.digitize(x, edges) - 1
    sums = np.bincount(which, weights=y, minlength=len(edges))
    counts = np.bincount(which, minlength=len(edges))
    have = counts > 0
    grid = (edges[:-1] + dt / 8)[have[:-1]]
    shape = (sums[:-1] / np.maximum(counts[:-1], 1))[have[:-1]]
    if len(grid) < 3 or shape.max() <= 0:
        return None
    return grid, shape / shape.max()


def process(seq: CPMGSequence, scans: list[ScanData], template: tuple[np.ndarray, np.ndarray] | None = None) -> CPMGResult:
    """Reference, rotate, integrate, combine and fit (no hardware).  ``template``: a matched-filter
    shape to use instead of this experiment's own (a sweep measures every point against the
    template of its strongest point: one estimated from weak echoes is noisy, and a noisy template
    biases the amplitude it measures)."""
    p = seq.params
    centres = seq.echo_centres_s
    n = min(len(s.iq) for s in scans)
    t = scans[0].t[:n]
    idx = _windows(t, centres, p.window)
    rotated = []
    for s in scans:
        rot = np.exp(-1j * (s.reference_rad + math.radians(s.step.receiver_deg + s.extra_receiver_deg)))
        rotated.append(s.iq[:n] * rot)
    rotated = np.array(rotated)
    win = rotated[:, idx]                                  # (scans, echoes, L)
    box = win.mean(axis=2)
    avg_box = box.mean(axis=0)
    phase = float(np.angle(avg_box[: max(1, min(len(avg_box), 50))].sum()))
    rot0 = np.exp(-1j * phase)
    per_scan = box
    if p.integration == "matched":
        tau = t[idx] - centres[:, None]                       # each window's samples against its echo's centre
        if template is None:
            template = matched_template(tau, (win.mean(axis=0) * rot0), (avg_box * rot0).real, t[1] - t[0])
        if template is not None:
            tk_w = np.stack([np.interp(tau[k], template[0], template[1]) for k in range(len(centres))])
            per_scan = (win * tk_w[None]).sum(axis=2) / (tk_w ** 2).sum(axis=1)[None]
    per_scan = per_scan * rot0
    echoes = per_scan.mean(axis=0)
    noise = float(np.std(echoes.imag)) if len(echoes) > 2 else 0.0
    tk = seq.echo_times_s
    fit, err = None, ""
    k0 = p.fit_from_echo - 1
    try:
        fit = fit_exponential(tk[k0:], echoes.real[k0:], sigma=noise if noise > 0 else None, offset=p.fit_offset)
    except (FitError, np.linalg.LinAlgError) as exc:
        err = str(exc)
    checks = [pulse_check(seq, s) for s in scans] if p.reference != "none" else []
    trace = trace_t = None
    if p.keep_trace:
        trace = (rotated.mean(axis=0) * rot0).astype(np.complex64)
        trace_t = t
    return CPMGResult(p, seq.summary(), tk, echoes, per_scan, math.degrees(phase), noise, fit, err,
                      np.degrees([s.reference_rad for s in scans]), [s.attempts for s in scans],
                      [s.report for s in scans], checks, trace_t, trace, template, [s.reload_s for s in scans])


@dataclass
class PGSEResult:
    """A PGSE-CPMG sweep: one CPMG experiment per gradient current, the mean of each train's first
    ``n_sum`` phased echoes against b, and D from S(b) = S0 exp(-b D).  Every point has the same echo
    times, so the T2 decay over them is a common factor that the fit's S0 absorbs; nothing is
    extrapolated (a per-point T2 fit's A at t = 0 would carry each point's T2 error, worst at high b
    where the signal is smallest)."""
    currents_a: np.ndarray
    b_s_per_m2: np.ndarray
    signal_v: np.ndarray
    signal_err_v: np.ndarray
    d_m2_s: float
    d_err_m2_s: float
    s0_v: float
    fit_error: str
    points: list[CPMGResult]

    def describe(self) -> str:
        head = (f"PGSE-CPMG: {len(self.points)} gradient settings, b up to {self.b_s_per_m2.max():.3g} s/m^2; "
                f"Delta {self.points[-1].sequence['gradient']['big_delta_s'] * 1e3:.2f} ms" if self.points[-1].sequence["gradient"] else
                f"PGSE-CPMG: {len(self.points)} points")
        fit = (f"D = {self.d_m2_s:.4g} +- {self.d_err_m2_s:.2g} m^2/s, S0 = {self.s0_v * 1e3:.2f} mV" if not self.fit_error
               else f"D fit failed: {self.fit_error}")
        return head + "\n" + fit


def run_pgse(ad3: Any, params: CPMGParams, currents_a: list[float], n_sum: int = 10,
             progress: Callable[[int, CPMGResult], Any] | None = None) -> PGSEResult:
    """One CPMG experiment per lobe current (0 for none, with the same Hahn delay), then D.
    ``params.gradient`` gives the lobes' timing; its current is replaced point by point."""
    if params.gradient is None:
        raise SequenceError(["run_pgse needs params.gradient for the lobes' timing"])
    pts, bs, ss, es = [], [], [], []
    order = sorted(range(len(currents_a)), key=lambda k: currents_a[k])      # the weakest gradient first
    results: dict[int, CPMGResult] = {}
    template = None
    for k in order:
        i = currents_a[k]
        p = replace(params, gradient=replace(params.gradient, current_a=i) if i > 0 else None)
        results[k] = run_cpmg(ad3, p, template=template)
        if template is None:
            template = results[k].template
        if progress is not None:
            progress(k, results[k])
    for k, i in enumerate(currents_a):
        res = results[k]
        b = res.sequence["gradient"]["b_s_per_m2"] if res.sequence["gradient"] else 0.0
        pts.append(res)
        bs.append(b)
        k_sum = min(n_sum, len(res.echoes))
        ss.append(float(res.echoes.real[:k_sum].mean()))
        es.append(res.noise_v / math.sqrt(k_sum))
    b_arr, s_arr, e_arr = np.array(bs), np.array(ss), np.array(es)
    d = d_err = s0 = float("nan")
    err = ""
    try:
        f = fit_exponential(b_arr, s_arr, sigma=e_arr if np.all(e_arr > 0) else None)
        d, d_err, s0 = 1.0 / f.t_s, f.t_err_s / f.t_s ** 2, f.amplitude
    except (FitError, np.linalg.LinAlgError, ValueError) as exc:
        err = str(exc)
    return PGSEResult(np.asarray(currents_a, float), b_arr, s_arr, e_arr, d, d_err, s0, err, pts)


def run_cpmg(ad3: Any, params: CPMGParams, progress: Callable[[int, ScanData], Any] | None = None,
             prep: Any = None, template: tuple[np.ndarray, np.ndarray] | None = None) -> CPMGResult:
    """Compile against the open device, play ``n_scans`` scans ``repetition_s`` apart (``wait_ready``), process.
    ``prep``: a split-segment preparation (``nmr_ad3.prep.Preparation``) played before each scan's
    acquisition; it compiles against the acquisition (``prep.compile(seq)``)."""
    seq = compile_cpmg(params, read_limits(ad3))
    segment = prep.compile(seq) if prep is not None else None
    n_prep = segment.n_steps if segment is not None else 1
    if params.n_scans % (len(seq.steps) * n_prep):
        raise SequenceError([f"n_scans = {params.n_scans} is not a whole number of the {len(seq.steps)}-step acquisition "
                             f"cycle times the preparation's {n_prep} steps"])
    r = rec.Recorder(ad3)
    scans: list[ScanData] = []
    for i in range(params.n_scans):
        s = acquire_scan(ad3, seq, seq.steps[i % len(seq.steps)], r, segment, (i // len(seq.steps)) % n_prep)
        scans.append(s)
        if progress is not None:
            progress(i, s)
    return process(seq, scans, template)
