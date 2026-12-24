"""The pulse sequence as a drawing: what the page shows before a run.  Not to scale; a loop is the usual pair of brackets.

An item is a pulse, a gap, an echo or a loop of items; ``swept`` marks what the experiment changes from point to point."""

from __future__ import annotations

from typing import Any

from . import views as v

AXIS = {0: "x", 90: "y", 180: "\u2212x", 270: "\u2212y"}


def pulse(angle: str, us: float, phase: str = "", swept: str = "") -> dict:
    return dict(k="pulse", label=f"{angle}\u00b0", sub=swept or f"{us:g} {v.US}", phase=phase, tall=angle == "180", swept=bool(swept))


def gap(label: str, sub: str = "", swept: bool = False) -> dict:
    return dict(k="gap", label=label, sub=sub, swept=swept)


def loop(n: Any, *items: dict) -> dict:
    return dict(k="loop", n=f"{n:,}" if isinstance(n, int) else str(n), items=list(items))


ECHO = dict(k="echo", label="echo")


def describe(key: str, x: dict, plan: Any) -> dict | None:
    if not plan.steps:
        return None
    p = plan.steps[0][1]
    t90, t180 = p.t90_s * 1e6, (p.t180_s or 2 * p.t90_s) * 1e6
    te, half = f"{p.echo_spacing_s * 1e6:.0f} {v.US}", "tE/2"
    by_length = key == "nutation" and x["mode"] == "length"
    exc = pulse("90", t90, "\u03c61", "length changes" if by_length else "voltage changes" if key == "nutation" else "")
    ref = pulse("180", t180, "\u03c62", "twice the 90" if by_length else "")
    train = loop(p.n_echoes, ref, gap(half), ECHO, gap(half))
    items, repeat = [exc, gap(half), train], []
    n_points = len({(q, pre) for _, q, pre in plan.steps})
    if key == "t1":
        if x["kind"] == "inversion":
            first = [pulse("180", t180)]
        else:
            from nmr_ad3 import prep
            first = [loop(len(prep.COMB_PERIODS), pulse("90", t90), gap("", "shorter each time"))]
        items = [*first, gap("delay \u03c4", "changes", True), *items]
        repeat.append(f"{n_points} delays")
    elif key == "gradient":
        items = [exc, gap("TE1/2", "changes", True), dict(ref), gap("TE1/2", "", True), ECHO, gap(half), train]
        repeat.append(f"{n_points} first-echo times")
    elif key == "freq":
        repeat.append(f"{n_points} frequencies")
    elif key == "nutation":
        repeat.append(f"{n_points} pulse {'lengths' if by_length else 'voltages'}")
    items.append(gap("wait", f"{x['recovery_s']:g} s"))
    repeat.insert(0, f"{p.n_scans} scan{'s' * (p.n_scans != 1)}")
    if x.get("passes", 1) > 1:
        repeat.append(f"{x['passes']} passes")
    return dict(items=items, repeat=repeat, te=te, frequency="changes" if key == "freq" else f"{p.f0_hz / 1e6:.3f} MHz", phases=plan.phases)


def phases(seq: Any) -> list[list[str]]:
    """One row a scan of the cycle: the 90's, the 180's and the receiver's phase."""
    word = lambda d: AXIS.get(round(d) % 360, f"{d:g}\u00b0")
    return [[word(s.phase90_deg), word(s.phase180_deg), word(s.receiver_deg)] for s in seq.steps]
