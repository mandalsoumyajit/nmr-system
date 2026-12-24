"""The experiments the page offers: their settings, the plan (every CPMG to be played, checked before anything runs), the run
itself through the package's own functions, and the analysis.

Limits kept here on top of the package's ``cpmg.check``: ``max_tx_duty`` is never a setting and stays at the package's
10 %, W1 is at most v1's full drive, and the pulses fill at most ``MAX_MEAN_DUTY`` of the time, waits included.  The wait between scans
belongs to the sample: about 5 T1."""

from __future__ import annotations

import math
import pathlib
import sys
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from nmr_ad3 import calib, cpmg, prep
from nmr_ad3.fit import FitError, fit_exponential

from . import sequence
from . import views as v
from .instrument import limits_for

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "measurements" / "v1_bringup" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.append(str(SCRIPTS))           # the bring-up scripts' analysis functions are reused, not copied

FULL_DRIVE_V = 3.8
MIN_RECOVERY_S = 0.1
WATER_RECOVERY_S = 5.0          # tap water, T1 2.5 s: shorter only for samples that recover faster
FIRST_WAIT_S = 5.0              # before a run's first scan (Instrument.RECOVERY_S)
MAX_MEAN_DUTY = 0.02            # pulse time / all the time: no thermal measurement yet, so well below the 10 % within a train
MAX_POINTS = 60
OVERHEAD_S = 0.4                            # a scan's set-up, transfer and safe state, beside its repetition time


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    default: Any
    unit: str = ""
    lo: float | None = None
    hi: float | None = None
    whole: bool = False
    options: tuple[tuple[str, str], ...] = ()
    help: str = ""
    more: bool = False                      # under "More settings"
    when: tuple[str, str] | None = None     # shown only if this other setting has this value

    def read(self, raw: Any) -> Any:
        if self.options:
            if raw not in [o[0] for o in self.options]:
                raise ValueError(f"{self.label}: {raw!r} is not one of the choices")
            return raw
        try:
            x = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{self.label}: a number is needed") from None
        if not math.isfinite(x) or (self.whole and x != int(x)):
            raise ValueError(f"{self.label}: a {'whole ' if self.whole else ''}number is needed")
        if (self.lo is not None and x < self.lo) or (self.hi is not None and x > self.hi):
            raise ValueError(f"{self.label}: {x:g} is outside {self.lo:g} to {self.hi:g} {self.unit}".rstrip())
        return int(x) if self.whole else x


F0 = Field("f_mhz", "Frequency", 17.46, "MHz", 15.0, 20.0, help="Where the probe is matched and the water signal is largest.")
W1 = Field("w1_v", "Pulse voltage", 3.8, "V", 0.05, FULL_DRIVE_V, help="W1's peak voltage. 3.8 V is full drive.", more=True)
T90 = Field("t90_us", "90\u00b0 pulse", 5.0, v.US, 0.5, 20.0, help="The nutation experiment finds it.")
T180 = Field("t180_us", "180\u00b0 pulse", 10.0, v.US, 0.5, 40.0, more=True)
TE = Field("te_us", "Echo spacing", 130.0, v.US, 60.0, 131.0, help="At most 131 \u00b5s: one spacing must fit in the AD3's pattern memory.", more=True)
CYCLE = Field("cycle", "Phase cycle", "pap_cyclops", options=(
    ("pap_cyclops", "PAP+CYCLOPS (8 scans)"), ("pap", "PAP (2 scans)"), ("cyclops", "CYCLOPS (4 scans)"), ("none", "none")),
    help="PAP pairs cancel what is left of the transmitter's leak, 1 to 3 mV. CYCLOPS cancels receiver errors.")
PAIRS = Field("cycle", "Phase cycle", "pap", options=(("pap", "PAP (2 scans)"), ("pap_cyclops", "PAP+CYCLOPS (8 scans)")),
              help="Eight scans take four times as long. The analysis tells the leak from the water by the PAP pairs, so the cycles without them are left out.")
CYCLE_SCANS = {"none": 1, "pap": 2, "cyclops": 4, "pap_cyclops": 8}
RECOVERY = Field("recovery_s", "Wait between scans", 5.0, "s", MIN_RECOVERY_S, 60.0,
                 help="About 5 times the sample's T1. Tap water (T1 2.5 s): 5 s or more. An oil with a T1 of 0.2 s: 1 s.")
PASSES = "Passes"


def echoes(default: int, **kw: Any) -> Field:
    return Field("n_echoes", "Echoes", default, "", 10, 4095, True, help="Up to 1,023 at the normal rate; longer trains use a slower rate, with more noise per echo.", **kw)


def scans(default: int, **kw: Any) -> Field:
    return Field("n_scans", "Scans", default, "", 1, 256, True, help="A whole number of phase cycles.", **kw)


@dataclass
class Plan:
    config: int
    steps: list[tuple[str, cpmg.CPMGParams, Any]]       # (what, the CPMG, its preparation or None): one per point and pass
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    phases: list[list[str]] = field(default_factory=list)       # of each scan of the cycle: the 90, the 180, the receiver
    calibration: dict | None = None                     # the gradient a diffusion run is read with (analysis.gradients)
    count: int | None = None                            # for the tools, which have no CPMGs: how many steps, and how long
    time_s: float | None = None

    @property
    def n_scans(self) -> int:
        return self.count if self.count is not None else sum(p.n_scans for _, p, _ in self.steps)

    @property
    def seconds(self) -> float:
        return self.time_s if self.time_s is not None else FIRST_WAIT_S + sum(p.n_scans * (p.repetition_s + OVERHEAD_S) for _, p, _ in self.steps)


class Context:
    """What an experiment gets to run with, and reports to."""

    def __init__(self, ad3: Any, values: dict, plan: Plan, update: Callable[..., None], temperature_c: Callable[[], float | None]):
        self.ad3, self.values, self.plan, self.update, self.temperature_c = ad3, values, plan, update, temperature_c
        self.points: list[tuple[float, cpmg.CPMGResult]] = []       # everything measured, kept if the run is stopped
        self.partial: Callable[[], Outcome | None] | None = None        # a tool's own way to keep it
        self.step: Callable[[], None] = lambda: None                    # one more step is done
        self.instrument: Any = None
        self.tuning: Any = None
        self.cables = "measure"


@dataclass
class Outcome:
    plots: list[dict]
    numbers: list[dict]
    record: dict                            # for the .json
    arrays: dict                            # for the .npz
    notes: list[str] = field(default_factory=list)


class Experiment:
    key = title = summary = folder = ""
    group, place, unit = "Experiments", "measure", "scans"          # in the menu; which tab; what the progress counts
    transmits, opens_itself = True, False
    fields: tuple[Field, ...] = ()

    def read(self, raw: dict) -> tuple[dict, list[str]]:
        out, bad = {}, []
        for f in self.fields:
            if not self.asked(f, raw):
                out[f.key] = f.default
                continue
            try:
                out[f.key] = f.read(raw.get(f.key, f.default))
            except ValueError as exc:
                bad.append(str(exc))
        return out, bad

    def asked(self, f: Field, raw: dict) -> bool:
        """Whether a setting applies: the one it hangs on has the value it needs, and applies itself."""
        if f.when is None:
            return True
        on = next(g for g in self.fields if g.key == f.when[0])
        return str(raw.get(on.key, on.default)) == f.when[1] and self.asked(on, raw)

    def base(self, x: dict, **kw: Any) -> cpmg.CPMGParams:
        """The settings every experiment shares, as the bring-up scripts set them.  ``max_tx_duty`` is left alone."""
        n = x.get("n_echoes", 200)
        p = dict(f0_hz=x["f_mhz"] * 1e6 if "f_mhz" in x else 17.46e6, t90_s=x["t90_us"] * 1e-6, tx_amplitude_v=x["w1_v"],
                 echo_spacing_s=x.get("te_us", 130.0) * 1e-6, n_echoes=n, n_scans=x.get("n_scans", CYCLE_SCANS[x.get("cycle", "pap")]), phase_cycle=x.get("cycle", "pap"),
                 repetition_s=x["recovery_s"] + (n + 1) * x.get("te_us", 130.0) * 1e-6, max_retries=8, reference="pulse180", bandwidth_hz=0.2e6, divider=70 if n > 1023 else 15)
        return cpmg.CPMGParams(**{**p, **kw})

    def config(self, x: dict) -> int:
        return 5 if x.get("n_echoes", 0) > 1023 else 0

    def steps(self, x: dict) -> list[tuple[str, cpmg.CPMGParams, Any]]:
        raise NotImplementedError

    def plan(self, raw: dict) -> tuple[dict, Plan]:
        """The settings and the plan, checked; nothing may run while ``plan.problems`` is not empty."""
        x, bad = self.read(raw)
        if bad:
            return x, Plan(0, [], bad)
        plan = Plan(self.config(x), [])
        try:
            plan.steps = self.steps(x)
        except ValueError as exc:
            plan.problems += getattr(exc, "problems", [str(exc)])
            return x, plan
        lim, seen, where = limits_for(plan.config), set(), {}
        for what, p, pre in plan.steps:
            if (p, pre) in seen:
                continue
            seen.add((p, pre))
            probs, warns, _ = cpmg.check(p, lim)
            if p.max_tx_duty > cpmg.CPMGParams.max_tx_duty or p.tx_amplitude_v > FULL_DRIVE_V or p.repetition_s < MIN_RECOVERY_S:
                probs.append("over a limit the page keeps (transmit duty, pulse voltage or recovery)")
            if not probs:
                try:
                    seq = cpmg.compile_cpmg(p, lim)
                    plan.phases = plan.phases or sequence.phases(seq)
                    warns = list(seq.warnings)          # check's, and what the phase cycle leaves in
                    if pre is not None:
                        pre.compile(seq)
                except cpmg.SequenceError as exc:
                    probs = exc.problems
            for text, bucket in [(t, "problems") for t in probs] + [(t, "warnings") for t in warns]:
                where.setdefault((bucket, text), []).append(what)
        share, on, total = max((self.pulse_s(p) / p.repetition_s, self.pulse_s(p), p.repetition_s) for _, p, _ in plan.steps)
        if share > MAX_MEAN_DUTY:
            plan.problems.append(f"The pulses would fill {share * 100:.1f} % of the time. The page allows {MAX_MEAN_DUTY * 100:.0f} %, because the probe's heating has not "
                                 f"been measured. Wait {math.ceil(10 * (on / MAX_MEAN_DUTY - total)) / 10:.1f} s longer between scans, or take fewer echoes.")
        if x.get("recovery_s", WATER_RECOVERY_S) < WATER_RECOVERY_S:
            plan.warnings.append(f"A wait of {x['recovery_s']:g} s suits samples with a T1 up to about {x['recovery_s'] / 5:.2g} s. Tap water needs 5 s or more.")
        for (bucket, text), at in where.items():
            some = f"{at[0]}: " if len(at) == 1 and len(seen) > 1 else f"{at[0]} and {len(at) - 1} more: " if len(at) < len(seen) else ""
            getattr(plan, bucket).append(some + text)
        return x, plan

    @staticmethod
    def pulse_s(p: cpmg.CPMGParams) -> float:
        """How long a scan transmits: the train, and one more 180 for a preparation."""
        return p.t90_s + (p.n_echoes + 1) * (2 * p.t90_s if p.t180_s is None else p.t180_s)

    def run(self, c: Context) -> Outcome:
        raise NotImplementedError

    def describe(self) -> dict:
        return dict(key=self.key, title=self.title, summary=self.summary, group=self.group, place=self.place, unit=self.unit, transmits=self.transmits, fields=[
            dict(key=f.key, label=f.label, default=f.default, unit=f.unit, lo=f.lo, hi=f.hi, whole=f.whole, options=f.options,
                 help=f.help, more=f.more, when=f.when) for f in self.fields])


def span(lo: float, hi: float, step: float, what: str) -> np.ndarray:
    if hi < lo:
        raise ValueError(f"{what}: the end is below the start")
    n = int(math.floor((hi - lo) / step + 1e-6)) + 1
    if not 4 <= n <= MAX_POINTS:
        raise ValueError(f"{what}: {n} points; between 4 and {MAX_POINTS} are needed")
    return np.minimum(np.round(lo + step * np.arange(n), 9), hi)    # rounded: 1.4 + 3 x 0.8 is a hair over 3.8


def try_fit(t: Any, y: Any, **kw: Any) -> Any:
    try:
        f = fit_exponential(t, y, **kw)
        return f if math.isfinite(f.t_err_s) else None
    except (FitError, np.linalg.LinAlgError, ValueError, OverflowError):
        return None


def common(res: cpmg.CPMGResult, phi_ref_deg: float) -> np.ndarray:
    """A point's echoes on another point's phase, so an inverted signal stays negative."""
    return res.echoes * np.exp(1j * math.radians(res.phase_deg - phi_ref_deg))


def quality(points: list[cpmg.CPMGResult]) -> list[dict]:
    again = sum(a - 1 for r in points for a in r.attempts)
    return [v.number("Scans repeated", str(again), help="A scan is repeated when part of its data stream was lost on the way to the computer.")]


# ------------------------------------------------------------------ CPMG
class CPMG(Experiment):
    key, title, folder = "cpmg", "CPMG (T2)", "cpmg"
    summary = "A 90\u00b0 pulse and a train of echoes. Their decay gives T2."
    fields = (F0, T90, T180, echoes(1023), CYCLE, scans(8), RECOVERY, TE, W1)

    def steps(self, x: dict) -> list:
        return [("the train", self.base(x, t180_s=x["t180_us"] * 1e-6), None)]

    @staticmethod
    def analyse(res: cpmg.CPMGResult) -> tuple[list[dict], list[dict], dict, list[str]]:
        t, y, s = res.echo_times_s, res.echoes.real, res.noise_v or None
        plain, flat = try_fit(t, y, sigma=s), try_fit(t, y, sigma=s, offset=True)
        numbers, rec, notes = [], {}, []
        for name, f, main in (("T2", plain, True), ("T2 with a constant offset", flat, False)):
            if f is not None and f.amplitude > 0 and f.t_s < 100 * t[-1]:
                stretch = math.sqrt(max(1.0, f.chi2_reduced))
                numbers.append(v.number(name, f.t_s * 1e3, f.t_err_s * stretch * 1e3, "ms", main=main))
                rec["t2" if main else "t2_offset"] = dict(t2_s=f.t_s, t2_err_s=f.t_err_s * stretch, a_mv=f.amplitude * 1e3,
                                                          offset_mv=f.offset * 1e3, chi2_reduced=f.chi2_reduced)
            elif main:
                numbers.append(v.number(name, "no decay found", main=True))
        if plain is not None and flat is not None and "t2" in rec and "t2_offset" in rec \
                and abs(plain.t_s - flat.t_s) > 3 * math.hypot(plain.t_err_s, flat.t_err_s):
            notes.append("The two fits disagree: the decay is not a single exponential to zero. In this magnet that is expected; its "
                         "own gradient, which is not the same everywhere, shapes the train.")
        numbers += [v.number("First echo", y[0] * 1e3, res.noise_v * 1e3, "mV"),
                    v.number("Noise per echo", res.noise_v * 1e3, unit="mV")]
        plots = v.result_plots(res, [("fit", plain)] if "t2" in rec else [])
        return plots, numbers, rec, notes

    def run(self, c: Context) -> Outcome:
        p = c.plan.steps[0][1]
        seq = cpmg.compile_cpmg(p, cpmg.read_limits(c.ad3))
        done: list = []
        cycle = len(seq.steps)

        def progress(k: int, scan: Any) -> None:
            done.append(scan)
            whole = len(done) // cycle * cycle
            res = cpmg.process(seq, done[:whole] if whole else done)
            if whole:
                c.points[:] = [(0.0, res)]
            note = "" if whole == len(done) else f"mean of {whole} scans; the next shows after a whole phase cycle" if whole else \
                "phase cycle not complete yet"
            plots, numbers, _, _ = self.analyse(res)
            plots[0]["note"] = note
            if not whole:                           # the numbers wait for the whole cycle
                plots[0]["series"] = [q for q in plots[0]["series"] if q["color"] != "fit"]
            c.update(plots, numbers if whole else [])

        res = cpmg.run_cpmg(c.ad3, p, progress)
        plots, numbers, rec, notes = self.analyse(res)
        if "pap" not in p.phase_cycle:
            notes.append("Without PAP pairs, what is left of the transmitter's leak (1 to 3 mV) stays in the echoes.")
        else:
            s = res.echoes_per_scan                 # the leak does not follow the 90's sign, so it changes sign from scan to scan here
            left = float(abs((s[0::2] - s[1::2]).mean()) / 2 * 1e3)
            numbers.append(v.number("Leak left", f"{left:.1f}", unit="mV", help="What the transmitter still sends at the echoes, from the PAP pairs. 1 to 3 mV is normal."))
            rec["leak_mv"] = left
            if left > 10:
                notes.append("The transmitter's leak is large: W1's gate may not close fully on this AD3. The bring-up's gate_zero.py finds the right value.")
        c.points[:] = [(0.0, res)]
        return Outcome(plots, numbers + quality([res]), dict(rec, first_echo_mv=res.echoes.real[0] * 1e3, noise_mv=res.noise_v * 1e3,
                                                             attempts=res.attempts), train_arrays(res, p), notes)


def train_arrays(res: cpmg.CPMGResult, p: cpmg.CPMGParams) -> dict:
    """The keys the bring-up scripts save a train with."""
    return dict(echo_t=res.echo_times_s, echoes=res.echoes, per_scan=res.echoes_per_scan, noise_v=res.noise_v,
                f_tx=res.sequence["f_tx_hz"], te=res.sequence["echo_spacing_s"], t90=p.t90_s, n_scans=p.n_scans, cycle=p.phase_cycle,
                trace_t=res.trace_t if res.trace_t is not None else [], trace=res.trace if res.trace is not None else [])


class Sweep(Experiment):
    """A curve of one number per point; ``value`` reads it off a point's train."""
    xlabel = ylabel = ""
    xscale = 1.0

    def live(self, c: Context, x: float, res: cpmg.CPMGResult, name: str) -> None:
        c.points.append((x, res))
        ref = max((q for _, q in c.points), key=lambda q: abs(q.echoes[:10].mean())).phase_deg
        pts = sorted(((a, float(common(q, ref).real[:10].mean()), q.noise_v / math.sqrt(10)) for a, q in c.points))
        a, b, e = np.array(pts).T
        c.update([self.curve(a, b, e, note="so far"), *v.result_plots(res, title=f"Echo train at {name}")], [])

    def curve(self, x: Any, y: Any, e: Any, extra: list = (), vlines: list = (), note: str = "") -> dict:
        return v.plot("curve", self.title, self.xlabel, self.ylabel, [*extra, v.series("first 10 echoes", np.asarray(x) * self.xscale,
                      np.asarray(y) * 1e3, err=np.asarray(e) * 1e3)], vlines=list(vlines), note=note)


def sweep_arrays(xname: str, points: list[tuple[float, cpmg.CPMGResult]]) -> dict:
    pts = sorted(points, key=lambda q: q[0])
    return {xname: [x for x, _ in pts], "echo_t": pts[0][1].echo_times_s, "echoes": np.array([r.echoes for _, r in pts]),
            "per_scan": np.array([r.echoes_per_scan for _, r in pts]), "phase_deg": [r.phase_deg for _, r in pts],
            "noise_v": [r.noise_v for _, r in pts], "f_tx": [r.sequence["f_tx_hz"] for _, r in pts]}


class FrequencySweep(Sweep):
    key, title, folder = "freq", "Frequency sweep", "freq_sweep"
    summary = "A short echo train at each frequency, to find where the water signal is largest."
    xlabel, ylabel, xscale = "transmit frequency (MHz)", "signal (mV at CH1)", 1e-6
    fields = (Field("from_mhz", "From", 17.30, "MHz", 15.0, 20.0), Field("to_mhz", "To", 17.58, "MHz", 15.0, 20.0),
              Field("step_khz", "Step", 20.0, "kHz", 2.0, 200.0), scans(4), T90, RECOVERY,
              replace(CYCLE, default="pap"), echoes(200, more=True), W1)

    def steps(self, x: dict) -> list:
        f = span(x["from_mhz"], x["to_mhz"], x["step_khz"] / 1e3, "Frequencies") * 1e6
        lim = limits_for(self.config(x))
        nominal = cpmg.compile_cpmg(self.base(x, f0_hz=float(f[len(f) // 2])), lim)
        # as calib.frequency_sweep plays them: each exactly on its frequency, by moving the echo spacing a little
        return [(f"{a / 1e6:.3f} MHz", self.base(x, f0_hz=float(a), echo_spacing_s=calib.period_for(float(a), nominal, lim)[0]), None) for a in f]

    def run(self, c: Context) -> Outcome:
        f = [p.f0_hz for _, p, _ in c.plan.steps]
        s = calib.frequency_sweep(c.ad3, self.base(c.values, f0_hz=f[len(f) // 2]), f,
                                  progress=lambda k, r: self.live(c, r.sequence["f_tx_hz"], r, f"{f[k] / 1e6:.3f} MHz"))
        best = int(np.argmax(s.amplitude_v))
        inside = f[0] < s.f0_hz < f[-1] and 0 < best < len(f) - 1 and math.isfinite(s.f0_err_hz)
        rows = [dict(f_set=a, f_tx=float(b), first10_mv=float(y) * 1e3, noise_mv=r.noise_v * 1e3, sum_mv=abs(complex(r.echoes.mean())) * 1e3,
                     fit_a_mv=r.fit.amplitude * 1e3 if r.fit else None, t2_ms=r.fit.t_s * 1e3 if r.fit else None, attempts=r.attempts)
                for a, b, y, r in zip(f, s.f_tx_hz, s.amplitude_v, s.points)]
        numbers = [v.number("Largest signal at", s.f_tx_hz[best] / 1e6, unit="MHz", digits=6, main=True),
                   v.number("Signal there", s.amplitude_v[best] * 1e3, s.amplitude_err_v[best] * 1e3, "mV")]
        notes = ["The echo follows the transmitter, because the line is wider than the pulses: the curve's shape is the probe's match, not the line's."]
        if inside:
            numbers.insert(1, v.number("Centre of the curve", s.f0_hz / 1e6, s.f0_err_hz / 1e6, "MHz"))
        else:
            notes.insert(0, "The largest point is at the end of the sweep: extend it.")
        return Outcome([self.curve(s.f_tx_hz, s.amplitude_v, s.amplitude_err_v), *v.result_plots(s.points[best], title="Echo train at the largest point")],
                       numbers + quality(s.points), dict(points=rows, f0_hz=s.f0_hz, f0_err_hz=s.f0_err_hz), sweep_arrays("f_hz", c.points), notes)


class Nutation(Sweep):
    key, title, folder = "nutation", "Nutation", "nutation"
    summary = "The signal against the pulse length or voltage. The largest signal marks the 90\u00b0 pulse."
    ylabel = "signal (mV at CH1)"
    fields = (Field("mode", "Change", "length", options=(("length", "pulse length"), ("amplitude", "pulse voltage"))),
              Field("from_us", "From", 2.0, v.US, 0.5, 20.0, when=("mode", "length")), Field("to_us", "To", 6.5, v.US, 0.5, 20.0, when=("mode", "length"),
                    help="The 180\u00b0 pulse is twice as long. At 130 \u00b5s spacing the 10 % transmit limit stops the sweep near 6.5 \u00b5s."),
              Field("step_us", "Step", 0.5, v.US, 0.1, 5.0, when=("mode", "length")),
              Field("from_v", "From", 1.4, "V", 0.05, FULL_DRIVE_V, when=("mode", "amplitude")),
              Field("to_v", "To", 3.8, "V", 0.05, FULL_DRIVE_V, when=("mode", "amplitude")),
              Field("step_v", "Step", 0.3, "V", 0.05, 2.0, when=("mode", "amplitude")),
              replace(T90, when=("mode", "amplitude")), replace(W1, more=False, when=("mode", "length")),
              F0, scans(4), RECOVERY, replace(CYCLE, default="pap"), echoes(50, more=True))

    def steps(self, x: dict) -> list:
        if x["mode"] == "length":
            t = span(x["from_us"], x["to_us"], x["step_us"], "Pulse lengths")
            return [(f"{a:.3g} {v.US}", self.base(x, t90_s=float(a) * 1e-6, t180_s=2 * float(a) * 1e-6), None) for a in t]
        return [(f"{a:.3g} V", self.base(x, tx_amplitude_v=float(a)), None) for a in span(x["from_v"], x["to_v"], x["step_v"], "Pulse voltages")]

    def run(self, c: Context) -> Outcome:
        import nutation_volt                    # the bring-up script's reading of the largest signal
        length = c.values["mode"] == "length"
        steps = [p for _, p, _ in c.plan.steps]
        xs = [p.t90_s if length else p.tx_amplitude_v for p in steps]
        kind = LengthNutation if length else VoltageNutation
        n = calib.nutation(c.ad3, steps[len(xs) // 2], xs, mode=c.values["mode"],
                           progress=lambda k, r: kind.live(c, xs[k], r, c.plan.steps[k][0]))
        k = kind.xscale
        best, inside = nutation_volt.best(np.array(xs), n.amplitude_v)
        unit, digits = (v.US, 3) if length else ("V", 3)
        numbers = [v.number(f"90\u00b0 pulse{'' if length else ' voltage'}, from the largest signal", best * k, unit=unit, digits=digits, main=True),
                   v.number("From a sine fit", n.x90 * k, n.x90_err * k, unit), v.number("Largest signal", n.amplitude_v.max() * 1e3, unit="mV")]
        notes = [] if inside else ["The largest point is at the end of the sweep, so the 90\u00b0 pulse is not found yet: extend the sweep if the limits allow it."]
        notes.append("Use the largest signal. The line is wider than the pulses, so the signal does not follow a sine, and the sine fit reads differently.")
        xx = np.linspace(min(xs), max(xs), 120)
        fit = [v.series("sine fit", xx * k, n.a_v * 1e3 * np.sin(np.pi * xx / (2 * n.x90)), "line", "muted")]
        top = int(np.argmax(n.amplitude_v))
        key = dict(t90_us=[a * 1e6 for a in xs], x90_us=n.x90 * 1e6, x90_err_us=n.x90_err * 1e6) if length else \
            dict(w1_v=xs, t90_us=steps[0].t90_s * 1e6, best_v=best, inside=inside)
        return Outcome([kind.curve(xs, n.amplitude_v, n.amplitude_err_v, fit, [dict(x=best * k, label=f"largest: {best * k:.3g} {unit}")]),
                        *v.result_plots(n.points[top], title="Echo train at the largest point")], numbers + quality(n.points),
                       dict(key, mode=c.values["mode"], amplitude_mv=n.amplitude_v * 1e3, err_mv=n.amplitude_err_v * 1e3, best=best, a_mv=n.a_v * 1e3),
                       sweep_arrays("t90_s" if length else "w1_v", c.points), notes)


class _Length(Nutation):
    title, xlabel, xscale = "Nutation: pulse length", f"length of the 90\u00b0 pulse ({v.US}); the 180\u00b0 is twice as long", 1e6


class _Voltage(Nutation):
    title, xlabel, xscale = "Nutation: pulse voltage", "W1 amplitude (V)", 1.0


LengthNutation, VoltageNutation = _Length(), _Voltage()


# ------------------------------------------------------------------ T1
TAUS = (0.012, 0.05, 0.15, 0.4, 0.8, 1.5, 2.5, 4.0, 7.0, 12.0)         # t1_ir.py's


class T1(Experiment):
    key, title, folder = "t1", "T1 recovery", "t1"
    summary = "Disturb the water, wait, then read it with an echo train. How the signal comes back gives T1."
    fields = (Field("kind", "Method", "inversion", options=(("inversion", "inversion recovery"), ("saturation", "saturation recovery"))),
              Field("passes", PASSES, 2, "", 1, 12, True, help="The delays are run long to short, then short to long, so a slow drift cancels."),
              Field("tau_max_s", "Longest delay", 12.0, "s", 2.5, 12.0), F0, T90, PAIRS, RECOVERY, echoes(1023, more=True), W1)

    def steps(self, x: dict) -> list:
        out = []
        p = self.base(x)
        for tau in [t for t in TAUS if t <= x["tau_max_s"]] * x["passes"]:
            n_prep = prep.COMB_PERIODS[-1] + 1 if x["kind"] == "saturation" else 1          # as prep.run_t1 sets it
            q = replace(p, repetition_s=x["recovery_s"] + tau + (p.n_echoes + 1 + n_prep) * p.echo_spacing_s)
            out.append((f"delay {tau:g} s", q, prep.Preparation(x["kind"], tau)))
        return out

    @staticmethod
    def curve(tau: Any, s: Any, err: Any, fit: Any = None, passes: Any = None, note: str = "", label: str = "") -> dict:
        data = []
        if passes is not None and len(passes) > 1:
            data.append(v.series("each pass", np.tile(tau, len(passes)), np.ravel(passes) * 1e3, color="muted"))
        if fit is not None:
            tt = np.geomspace(min(tau) / 1.3, max(tau) * 1.2, 160)
            data.append(v.series(label or "fit", tt, fit.model(tt) * 1e3, "line", "fit"))
        data.append(v.series("signal" if passes is None else "mean of the passes", tau, np.asarray(s) * 1e3, err=np.asarray(err) * 1e3))
        return v.plot("curve", "Recovery", "delay after the preparation (s)", "signal (mV at CH1)", data, xlog=True, note=note)

    def run(self, c: Context) -> Outcome:
        x = c.values
        taus = [t for t in TAUS if t <= x["tau_max_s"]]

        def progress(k: int, res: cpmg.CPMGResult) -> None:
            c.points.append((taus[k], res))
            ref = c.points[0][1]                                    # the longest delay: full signal, positive
            by: dict[float, list[float]] = {}
            for t, q in c.points:
                by.setdefault(t, []).append(float(common(q, ref.phase_deg).real[:200].mean()))
            t = sorted(by)
            y = np.array([np.mean(by[a]) for a in t])
            f = try_fit(np.array(t), y, offset=True, p0=(y[0] - y[-1], 2.0, y[-1])) if len(t) >= 6 else None
            shown = v.result_plots(res, title=f"Echo train after {taus[k]:g} s")
            if res is not ref:
                shown[0] = v.train(res.echo_times_s, common(res, ref.phase_deg), title=f"Echo train after {taus[k]:g} s")
            res.trace = res.trace_t = None                          # 80 traces would be kept for nothing
            c.update([self.curve(t, y, np.full(len(t), res.noise_v / math.sqrt(200)), f, note="so far; the final analysis comes at the end"), *shown],
                     [v.number("T1 so far", f.t_s, f.t_err_s, "s", main=True)] if f is not None and f.t_s < 30 else [])

        p = self.base(x)
        r = prep.run_t1(c.ad3, p, x["kind"], taus, recovery_s=x["recovery_s"], passes=x["passes"], train_weighted=True, project_leak=x["cycle"] == "pap",
                        progress=progress)
        scatter = float(np.sqrt((r.passes_v.std(axis=0, ddof=1) ** 2).mean() / len(r.passes_v))) if len(r.passes_v) > 1 else 0.0
        err = np.maximum(r.signal_err_v, scatter)
        quick = try_fit(r.taus_s, r.signal_v, sigma=err, offset=True, p0=(r.signal_v[0] - r.signal_v[-1], 2.0, r.signal_v[-1]))
        ref = r.points[int(np.argmax(taus))]
        n_e, m = p.n_echoes, 31
        arrays = dict(                                              # t1_ir.py's keys, which t1_compare.py and t1t2_map.py read
            taus_s=r.taus_s, signal_v=r.signal_v, err_v=err, noise_err_v=r.signal_err_v, passes_v=r.passes_v, weights=r.weights,
            echo_t=ref.echo_times_s, phase_deg=r.phase_deg, echoes=np.array([common(q, r.phase_deg) for q in r.points]),
            scans=np.array([[(q.echoes_per_scan @ r.weights) * np.exp(1j * math.radians(q.phase_deg)) for q in w] for w in r.sweeps]),
            f_tx=ref.sequence["f_tx_hz"], recovery_s=x["recovery_s"], kind=x["kind"], t90=p.t90_s)
        if n_e >= 10 * m:
            arrays["scan_trains"] = np.array([[q.echoes_per_scan[:, :n_e // m * m].reshape(p.n_scans, -1, m).mean(axis=2)
                                               * np.exp(1j * math.radians(q.phase_deg)) for q in w] for w in r.sweeps])
        points = [q for w in r.sweeps for q in w]
        out = self.report(arrays, quick)
        out.plots.append(v.train(ref.echo_times_s, ref.echoes, [("fit", ref.fit)], title=f"Echo train after {max(taus):g} s"))
        out.numbers += quality(points)
        out.record.update(taus_s=taus, signal_mv=r.signal_v * 1e3, err_mv=err * 1e3, attempts=[q.attempts for q in points])
        out.arrays = arrays
        return out

    @classmethod
    def report(cls, a: Any, quick: Any = None) -> Outcome:
        """T1 from a saved run's arrays: with two passes or more as t1_compare.py reads it, else the quick fit."""
        tau, notes = np.asarray(a["taus_s"], float), []
        if quick is None:
            s = np.asarray(a["signal_v"])
            quick = try_fit(tau, s, sigma=np.asarray(a["err_v"]), offset=True, p0=(s[0] - s[-1], 2.0, s[-1]))
        best = None
        if "scan_trains" in a and len(a["scans"]) > 1:
            try:
                best = weighted(a)
            except (Exception, SystemExit) as exc:  # noqa: BLE001     the script's way of refusing a run
                notes.append(f"Only the quick fit: {exc}")
        numbers, rec = [], {}
        if best is not None:
            m, err, f, y = best
            numbers.append(v.number("T1", f.t_s, f.t_err_s, "s", main=True, help="Each train read along the leak, its flat part discounted (as t1_compare.py)."))
            rec.update(t1_s=f.t_s, t1_err_s=f.t_err_s, efficiency=-f.amplitude / f.offset)
            curve = cls.curve(tau, m, err, f, y)
        else:
            curve = cls.curve(tau, a["signal_v"], a["err_v"], quick, a["passes_v"])
        if quick is not None:
            e = quick.t_err_s * math.sqrt(max(1.0, quick.chi2_reduced))
            numbers.append(v.number("T1, quick fit" if best is not None else "T1", quick.t_s, e, "s", main=best is None))
            rec["quick"] = dict(t1_s=quick.t_s, t1_err_s=e)
            if best is None:
                rec.update(t1_s=quick.t_s, t1_err_s=e, efficiency=-quick.amplitude / quick.offset)
        if "efficiency" in rec:
            numbers.append(v.number("Starting depth", rec["efficiency"] * 100, unit="%", help="200 % is a perfect inversion, 100 % a perfect saturation. "
                                    "Pulses this short invert only part of the broad line; T1 is not affected."))
        else:
            notes.append("The recovery could not be fitted.")
        return Outcome([curve], numbers, rec, {}, notes)


def weighted(a: Any) -> tuple[np.ndarray, np.ndarray, Any, np.ndarray]:
    """(mean, error, fit, passes), volts: the bring-up's best reading of a recovery run (t1t2_map.py, t1_compare.py)."""
    import t1t2_map as tm
    y = tm.amplitudes(tm_run(a))[0] / 1e3
    tau = np.asarray(a["taus_s"], float)
    m = y.mean(axis=0)
    err = np.full(len(tau), np.sqrt(y.var(axis=0, ddof=1).mean() / len(y)))
    return m, err, fit_exponential(tau, m, sigma=err, offset=True, p0=(m[0] - m[-1], 2.0, m[-1])), y


def tm_run(a: Any, strong: Any = None) -> Any:
    """The passes as ``t1t2_map.load`` reads them, from arrays in memory; ``strong``: the points with the most signal."""
    import io

    import t1t2_map as tm
    buf = io.BytesIO()
    np.savez(buf, **{k: a[k] for k in ("taus_s", "scans", "scan_trains", "echo_t", "kind", "recovery_s")})
    buf.seek(0)
    return tm.join([tm.load(buf, strong)])


def leak_free(run: Any) -> bool:
    return bool(np.all(run.leak == 1))


# ------------------------------------------------------------------ the static gradient
KNOWN = (("water", "tap or pure water"), ("other", "another sample with a known D"))
D_UNIT = "\u00d7 10\u207b\u2079 m\u00b2/s"


class Gradient(Experiment):
    key, title, folder = "gradient", "Diffusion (static gradient)", "gradient"
    summary = "Molecules that diffuse in the magnet's own gradient weaken later echoes. First measure the gradient with a sample whose diffusion is known; then any other sample's diffusion can be measured."
    fields = (Field("find", "Measure", "gradient", options=(("gradient", "1. The gradient, with a known sample"), ("d", "2. The diffusion coefficient of a sample")),
                    help="2 needs 1 to have been done once, with the same pulses."),
              Field("known", "Known sample", "water", options=KNOWN, when=("find", "gradient")),
              Field("temp_c", "Water temperature", 20.0, "\u00b0C", 5.0, 45.0, help="Sets the water's diffusion: 1 \u00b0C changes the gradient by 1.2 %. "
                    "The room thermometer is used instead if one is heard.", when=("known", "water")),
              Field("known_d", "Its D", 2.0, D_UNIT, 0.001, 20.0, when=("known", "other")),
              Field("passes", PASSES, 4, "", 2, 12, True),
              Field("te_max_ms", "Longest first echo", 8.2, "ms", 2.0, 20.0, help="8 ms suits water. Slow liquids such as oils need 15 to 20 ms."),
              F0, T90, PAIRS, RECOVERY, echoes(900, more=True), W1)

    def steps(self, x: dict) -> list:
        import static_gradient as sg
        p = self.base(x)
        ms = sg.periods(x["te_max_ms"] * 1e-3)
        return [(f"first echo at {(2 * m + 1) * p.echo_spacing_s * 1e3:.2f} ms",
                 replace(p, hahn_periods=m, repetition_s=x["recovery_s"] + (2 * m + p.n_echoes) * p.echo_spacing_s), None)
                for m in ms] * x["passes"]

    @staticmethod
    def curve(te1: Any, m: Any, err: Any, fits: Any = None, d: float = 0.0, note: str = "", name: str = "sample") -> dict:
        import static_gradient as sg
        te1, data = np.asarray(te1), []
        if fits is not None:
            tt = np.linspace(0, te1.max() * 1.02, 200)
            (one, _, _), (two, _, _) = fits
            data = [v.series("one gradient", tt * 1e3, sg.model(tt, one[0], one[1], 0.0, d), "line", "muted"),
                    v.series("a spread of gradients", tt * 1e3, sg.model(tt, two[0], two[1], two[2], d), "line", "fit")]
        return v.plot("curve", "Diffusion in the magnet's gradient", "time of the first echo (ms)", "signal (mV at CH1)",
                      [*data, v.series(name, te1 * 1e3, m, err=err)], note=note)

    @classmethod
    def report(cls, a: Any, temp_c: float, known_d: float | None = None) -> Outcome:
        """The gradient, from water at ``temp_c`` or from a sample whose D is ``known_d`` (m^2/s)."""
        import static_gradient as sg

        from .analysis import relaxation
        te1 = np.asarray(a["taus_s"], float)
        d = sg.water_d(temp_c) if known_d is None else known_d
        run = tm_run(a, np.argsort(te1)[:3])
        y = sg.first_signal(run, te1, d)[0]
        m, err, fits = sg.fit(te1, y, d)
        for _ in range(3 if known_d is not None else 0):        # water's own T2, 2 s, takes 0.4 % at 8 ms: left out, as in the bring-up script
            rate = relaxation(run, te1, fits[1][0][1], fits[1][0][2], d)[0]
            m, err, fits = sg.fit(te1, y * np.exp(rate * te1), d)
        (one, e1, c1), (two, e2, c2) = fits
        numbers = [v.number("Gradient (median)", two[1], e2[1], "T/m", main=True), v.number("Its spread (rms of ln G)", two[2], e2[2]),
                   v.number("With one gradient only", one[1], e1[1], "T/m"),
                   v.number("Misfit, one / spread", f"{c1:.1f} / {c2:.1f}", help="Chi-squared per degree of freedom: near 1 is a good fit.")]
        rec = dict(te1_s=te1, signal_mv=m, err_mv=float(err[0]), d_m2_s=d, temperature_assumed_c=temp_c if known_d is None else None,
                   known=f"water at {temp_c:.1f} \u00b0C" if known_d is None else f"D = {known_d * 1e9:g} {D_UNIT}",
                   one=dict(g_t_per_m=one[1], err=e1[1], chi2=c1), spread=dict(median_g_t_per_m=two[1], err=e2[1], rms_ln_g=two[2], spread_err=e2[2], chi2=c2))
        return Outcome([cls.curve(te1, m, err, fits, d, "the first point is not fitted: other echo pathways add to it", "water" if known_d is None else "known sample")], numbers, rec, {},
                       [f"The gradient is right only if the sample was {'water' if known_d is None else 'the one with this D'}: D was taken as {d * 1e9:.3g} {D_UNIT}."])

    def run(self, c: Context) -> Outcome:
        import io

        import static_gradient as sg
        x = c.values
        ms = sg.periods(x["te_max_ms"] * 1e-3)
        n_pass, last = x["passes"], []

        def progress(k: int, i: int, r: cpmg.CPMGResult) -> None:
            c.points.append((float(r.echo_times_s[0]), r))
            ref = c.points[0][1].phase_deg
            by: dict[float, list[float]] = {}
            for t, q in c.points:
                by.setdefault(t, []).append(float(common(q, ref).real.mean()) * 1e3)
            t = sorted(by)
            shown = v.result_plots(r, title=f"Echo train, first echo at {r.echo_times_s[0] * 1e3:.2f} ms")
            r.trace = r.trace_t = None
            last[:] = shown[:1]
            c.update([self.curve(t, [np.mean(by[a]) for a in t], [r.noise_v * 1e3 / math.sqrt(len(r.echoes))] * len(t),
                                 note="so far; the final analysis comes at the end"), *shown], [])

        p = self.base(x)
        z, te1 = sg.measure(c.ad3, p, ms, n_pass, x["recovery_s"], progress)
        buf = io.BytesIO()
        sg.save(buf, z, te1, x["recovery_s"], f_tx=p.f0_hz, t90_s=p.t90_s, w1_v=p.tx_amplitude_v)
        buf.seek(0)
        arrays = dict(np.load(buf))
        room = c.temperature_c()
        if x["find"] == "d":
            from .analysis import diffusion, reading
            out = diffusion([arrays], reading(c.plan.calibration, x["temp_c"] if room is None else room))
        else:
            out = self.report(arrays, room if room is not None else x["temp_c"], x["known_d"] * 1e-9 if x["known"] == "other" else None)
        out.arrays, out.plots = arrays, out.plots + last
        out.numbers += quality([r for _, r in c.points])
        out.record["attempts"] = [r.attempts for _, r in c.points]
        if x["find"] == "gradient" and x["known"] == "water":
            out.notes.append(f"Water temperature taken as {room if room is not None else x['temp_c']:.1f} \u00b0C ({'thermometer' if room is not None else 'as set'}).")
        return out


EXPERIMENTS: dict[str, Experiment] = {e.key: e for e in (CPMG(), FrequencySweep(), Nutation(), T1(), Gradient())}
