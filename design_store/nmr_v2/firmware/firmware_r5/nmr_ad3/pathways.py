"""Coherence pathways: where a sequence's echoes form, what receiver phase each phase-cycle step
needs, and whether a cycle keeps the wanted signal and cancels the rest (WP3/WP5,
docs/Preparation_Acquisition_Sequences.md section 5).

A pathway is the coherence order p (-1, 0 or +1 for a spin-1/2) after each pulse, starting from
p = 0 (longitudinal) before the first; the receiver detects p = -1.  Between pulses a coherence of
order p dephases at p times its offset frequency, so with free precession after the last pulse a
pathway refocuses (forms an echo) when

    sum_i p_i (t_{i+1} - t_i) + p_last (t - t_last) = 0,

and a pulse of phase phi that changes the order by dp adds -dp * phi to the signal's phase.  So the
receiver phase a cycle step needs is -sum_i dp_i phi_i, up to a constant that is the same for every
step (the autophase removes it).  For CPMG echo k the excitation makes p = -(-1)^k and each
refocusing pulse flips it: the odd echoes come from p = +1 after the 90, the even ones from p = -1.

``check_cycle`` enumerates every pathway through the pulses before an echo, keeps those that
refocus at that echo, and measures how much of each survives the cycle once each step is rotated
by its receiver phase: 1 for a wanted pathway, 0 for one the cycle cancels.  Several pathways can
be wanted at once: with imperfect 180s a CPMG echo also carries stimulated-echo pathways (through
p = 0 between refocusing pulses) that refocus at the same time, and they are signal, so for CPMG
every refocusing pathway that carries the excitation's coherence is wanted (``cpmg_wanted``), and
each must survive whole, i.e. vary with the cycle exactly as the receiver does.  Pseudo-pathways
stand for signals no coherence order describes: an instrumental offset (no phase dependence at
all), or W1's AM leak of a muted slot (it follows that slot's pattern phase but not its gate sign).
"""

from __future__ import annotations

import cmath
import itertools
import math
from dataclasses import dataclass, field
from typing import Callable


def phase_deg(orders: tuple[int, ...], phases_deg: tuple[float, ...]) -> float:
    """The phase (deg) a pathway picks up from its pulses: -sum dp_i phi_i, p starting at 0."""
    total, prev = 0.0, 0
    for p, phi in zip(orders, phases_deg):
        total -= (p - prev) * phi
        prev = p
    return total % 360.0


def refocus_time(times_s: tuple[float, ...], orders: tuple[int, ...]) -> float | None:
    """When the pathway refocuses after its last pulse, or None if it never does there
    (detected order 0, or the dephasing it carries out of the last pulse has the wrong sign)."""
    p_last = orders[-1]
    if p_last == 0:
        return None
    acc = sum(p * (times_s[i + 1] - times_s[i]) for i, p in enumerate(orders[:-1]))
    if acc == 0:
        return None                       # an FID of the last pulse: no echo
    t = times_s[-1] - acc / p_last
    return t if t > times_s[-1] else None


def cpmg_orders(n_refocus: int) -> tuple[int, ...]:
    """The orders of CPMG echo k = n_refocus: after the excitation, then after each refocusing."""
    p = -(-1) ** n_refocus
    out = [p]
    for _ in range(n_refocus):
        p = -p
        out.append(p)
    return tuple(out)


def cpmg_wanted(orders: tuple[int, ...]) -> bool:
    """A CPMG echo's signal: any pathway that leaves the excitation as a coherence."""
    return orders[0] != 0


def receiver_phases(steps: list[tuple[float, ...]], orders: tuple[int, ...]) -> list[float]:
    """Each step's receiver phase (deg) for the pathway, relative to step 0's."""
    ref = phase_deg(orders, steps[0])
    return [(phase_deg(orders, s) - ref) % 360.0 for s in steps]


@dataclass(frozen=True)
class Survivor:
    name: str                             # the orders, or a pseudo-pathway's name
    weight: float                         # |mean over steps of exp(i(phase - receiver))|


@dataclass(frozen=True)
class CycleCheck:
    wanted: float
    survivors: tuple[Survivor, ...]       # unwanted pathways and pseudo-pathways over the tolerance
    checked: int                          # refocusing pathways compared
    tolerance: float
    problems: tuple[str, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.problems


def _weight(phases: list[float], rx: list[float]) -> float:
    return abs(sum(cmath.exp(1j * math.radians(p - r)) for p, r in zip(phases, rx))) / len(rx)


def check_cycle(steps: list[tuple[float, ...]], times_s: tuple[float, ...], wanted: tuple[int, ...],
                rx: list[float] | None = None, pseudo: dict[str, list[float]] | None = None,
                also_wanted: Callable[[tuple[int, ...]], bool] | None = None,
                time_tol_s: float = 1e-9, tolerance: float = 1e-6) -> CycleCheck:
    """``steps``: each step's pulse phases (deg), in pulse order; ``times_s``: the pulses' centres;
    ``wanted``: the pathway the receiver follows (its echo is where it refocuses); ``rx``: the
    receiver phases (default: the wanted pathway's own); ``pseudo``: {name: phase per step} for
    signals that are not coherence pathways, all unwanted; ``also_wanted``: which other pathways
    refocusing at the same echo are signal too (each must then survive whole)."""
    if rx is None:
        rx = receiver_phases(steps, wanted)
    t_echo = refocus_time(times_s, wanted)
    problems = []
    if t_echo is None:
        problems.append(f"the wanted pathway {wanted} does not refocus after its last pulse")
    w = _weight([phase_deg(wanted, s) for s in steps], rx)
    if abs(w - 1) > tolerance:
        problems.append(f"the cycle loses the wanted pathway {wanted}: {w:.3f} of it survives")
    survivors, checked = [], 0
    n = len(times_s)
    for head in itertools.product((-1, 0, 1), repeat=n - 1):
        orders = head + (-1,)
        if orders == wanted:
            continue
        t = refocus_time(times_s, orders)
        if t is None or t_echo is None or abs(t - t_echo) > time_tol_s:
            continue
        checked += 1
        sw = _weight([phase_deg(orders, s) for s in steps], rx)
        if also_wanted is not None and also_wanted(orders):
            if abs(sw - 1) > tolerance:
                problems.append(f"the cycle loses part of the wanted pathway {orders}: {sw:.3f} of it survives")
        elif sw > tolerance:
            survivors.append(Survivor(str(orders), sw))
    for name, phases in (pseudo or {}).items():
        sw = _weight(phases, rx)
        if sw > tolerance:
            survivors.append(Survivor(name, sw))
    problems += [f"the cycle keeps {s.weight:.3f} of {s.name}" for s in survivors]
    return CycleCheck(w, tuple(survivors), checked, tolerance, tuple(problems))
