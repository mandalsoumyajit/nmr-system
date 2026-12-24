"""One measuring session: checks a request, runs it on the instrument's thread, keeps what the page shows, saves the result."""

from __future__ import annotations

import threading
import time
from typing import Any

from nmr_ad3.thermometer import ScanLog

from . import analysis, runs, sequence, views
from .experiments import EXPERIMENTS as NMR
from .experiments import Context, Outcome, Plan, sweep_arrays, train_arrays
from .instrument import Instrument, RunStopped
from .tools import BoardCheck, Noise, Tune
from .tuning import LOADS, SPANS, Tuning

EXPERIMENTS = {**NMR, **{e.key: e for e in (Noise(), BoardCheck(), Tune())}}
CABLES = "The cables are still set for tuning. Put them back (Tune probe, step 4) and say so there."


class Refused(Exception):
    """The request cannot be run; the message is for the user."""


class Session:
    def __init__(self, instrument: Instrument, library: runs.Library):
        self.instrument, self.library = instrument, library
        self._lock = threading.Lock()
        self.run: dict = dict(state="none", version=0)
        self.tuning = Tuning(instrument, library.roots["measured" if instrument.hardware else "simulated"])
        self.analyst = analysis.Analyst(library)

    def _set(self, **kw: Any) -> None:
        with self._lock:
            self.run = dict(self.run, **kw, version=self.run["version"] + 1)

    # ---- before a run
    def check(self, key: str, raw: dict) -> dict:
        if key not in EXPERIMENTS:
            raise Refused("no such experiment")
        x, plan = EXPERIMENTS[key].plan(raw)
        self.calibrate(key, x, plan)
        return dict(problems=plan.problems + self.blocked(key), using=plan.calibration and plan.calibration["told"], warnings=plan.warnings, seconds=None if plan.problems else plan.seconds, scans=plan.n_scans,
                    points=len(plan.steps), sequence=None if plan.problems or not plan.steps else sequence.describe(key, x, plan))

    def calibrate(self, key: str, x: dict, plan: Plan) -> None:
        """A diffusion coefficient needs a gradient that was measured before."""
        if key != "gradient" or plan.problems or x["find"] != "d":
            return
        used = [x["t90_us"], x["w1_v"], x["f_mhz"]]
        c = analysis.choose(analysis.gradients(self.library, not self.instrument.hardware), used)
        if c is None:
            plan.problems.append(analysis.NO_GRADIENT)
        else:
            plan.calibration = dict(c, told=analysis.told(c, used))

    def blocked(self, key: str) -> list[str]:
        """What the cables or the calibration forbid."""
        if key == "s11":
            return [] if self.tuning.cal is not None else ["Calibrate first: short, open and 50 \u03a9."]
        return [CABLES] if key != "check" and self.tuning.cables == "tune" else []

    def start(self, key: str, raw: dict, name: str = "", note: str = "", confirmed: bool = False, sample: str = "") -> None:
        if key not in EXPERIMENTS:
            raise Refused("no such experiment")
        e = EXPERIMENTS[key]
        values, plan = e.plan(raw)                  # checked here again, whatever the page showed
        self.calibrate(key, values, plan)
        problems = plan.problems + self.blocked(key)
        if key == "s11" and not problems and not self.tuning.cal.freqs_hz[0] <= values["f_mhz"] * 1e6 <= self.tuning.cal.freqs_hz[-1]:
            problems.append("The target is outside the calibrated range: calibrate again around it.")
        sample = runs.sample_text(sample)
        if len(sample) > runs.SAMPLE_MOST:
            problems.append(f"The sample details are too long: {len(sample)} characters, at most {runs.SAMPLE_MOST}.")
        if problems:
            raise Refused("; ".join(problems))
        if self.instrument.hardware and e.transmits and not confirmed:
            raise Refused("a run on the real instrument transmits, and has to be confirmed first")
        if not self.instrument.submit(e.title, lambda: self._work(e, values, plan, name, str(note)[:500], sample)):
            raise Refused("the instrument is busy")

    def measure_load(self, name: str, raw: dict, confirmed: bool) -> None:
        try:
            f, span = float(raw.get("f_mhz", 17.46)), float(raw.get("span_mhz", 4.0))
        except (TypeError, ValueError):
            raise Refused("a frequency is needed") from None
        if name not in LOADS or not 15 <= f <= 20 or span not in SPANS:
            raise Refused("no such load, or a frequency outside 15 to 20 MHz")
        if self.instrument.hardware and not confirmed:
            raise Refused("this plays a 0.1 V test signal, and has to be confirmed first")
        if not self.instrument.submit("S11 calibration", lambda: self.tuning.measure(name, f * 1e6, span * 1e6)):
            raise Refused("the instrument is busy")

    def cables_back(self) -> None:
        if self.instrument.busy:
            raise Refused("the instrument is busy")
        self.tuning.set_cables("measure")

    # ---- in the instrument's thread
    def _work(self, e: Any, values: dict, plan: Plan, name: str, note: str, sample: str) -> None:
        sim = not self.instrument.hardware
        t0 = time.time()
        date = time.strftime("%Y-%m-%d")
        title = f"{'SIMULATED ' if sim else ''}{e.title}"
        self._set(state="running", key=e.key, title=e.title, simulated=sim, started=t0, ended=None, scans=plan.n_scans, scans_done=0,
                  seconds=plan.seconds, plots=[], numbers=[], notes=[], files=[], id=None, message="", warnings=plan.warnings, name=name, note=note, sample=sample, values=values,
                  unit=e.unit, place=e.place, checks=[])
        stem, out, log, ctx = None, None, None, None
        held: dict = {}                             # what a run that is stopped or fails leaves behind
        state, message = "done", ""
        try:
            root = self.library.roots["simulated" if sim else "measured"]
            stem = runs.new_stem(root, date, e.folder, runs.safe_name(name) or time.strftime(f"{e.key}_%H%M%S"))
            def update(plots: list, numbers: list, **more: Any) -> None:
                self._set(plots=views.clean(plots), numbers=numbers, **more)

            def one_more(*_: Any) -> None:
                self._set(scans_done=self.run["scans_done"] + 1)

            if e.opens_itself:
                ctx = Context(None, values, plan, update, lambda: None)
                ctx.instrument, ctx.tuning, ctx.cables = self.instrument, self.tuning, self.tuning.cables
                out = e.run(ctx)
            else:
                out, ctx, log = self._measure(e, values, plan, stem, update, one_more, held)
        except RunStopped:
            state, message = "stopped", "Stopped before the end."
        except (Exception, SystemExit) as exc:  # noqa: BLE001     whatever happened, the page says it and the data are kept
            state, message = "failed", str(exc) or type(exc).__name__
        ctx, log = ctx or held.get("ctx"), log or held.get("log")
        if self.instrument.status.get("state") == "error" and not (out is not None and "checks" in out.record):
            message = f"{message} The instrument: {self.instrument.status['message']}".strip()
        try:
            self._finish(e, values, plan, out, ctx, log, stem, state, message, dict(title=title, simulated=sim, name=name, note=note, sample=sample, t0=t0))
        except Exception as exc:  # noqa: BLE001
            self._set(state="failed", message=f"{message} Not saved: {exc}".strip(), ended=time.time())

    def _measure(self, e: Any, values: dict, plan: Plan, stem: Any, update: Any, one_more: Any, held: dict) -> tuple:
        with self.instrument.session(plan.config) as ad3:
            th = self.instrument.thermometer
            log = ScanLog(ad3, stem.with_name(stem.name + "_temp.csv"), th, wait_s=0.0, say=lambda s: None) if th and not e.place == "tune" else None

            def temperature() -> float | None:
                s = log.summary() if log else None
                return s["mean_c"] if s else None

            ctx = held["ctx"] = Context(ad3, values, plan, update, temperature)
            ctx.step, ctx.instrument, ctx.tuning, ctx.cables = one_more, self.instrument, self.tuning, self.tuning.cables
            held["log"] = log
            if log is not None:
                log.__enter__()
            room = ad3.on_scan if log is not None else None

            def scanned(f_tx: float) -> None:
                if room is not None:
                    room(f_tx)
                one_more()

            ad3.on_scan = scanned
            try:
                return e.run(ctx), ctx, log
            finally:
                ad3.on_scan = None

    def _finish(self, e: Any, values: dict, plan: Plan, out: Outcome | None, ctx: Context | None, log: Any, stem: Any, state: str,
                message: str, about: dict) -> None:
        plots, numbers, notes, arrays, record = self.run["plots"], self.run["numbers"], [], {}, {}
        if out is None and ctx is not None and ctx.partial is not None:
            out = ctx.partial()
        if out is not None:
            plots, numbers, notes, arrays, record = out.plots, out.numbers, out.notes, out.arrays, out.record
        elif ctx is not None and ctx.points:
            arrays = train_arrays(ctx.points[-1][1], plan.steps[0][1]) if e.key == "cpmg" else sweep_arrays("x", ctx.points)
            notes = [f"Only {self.run['scans_done']} of {plan.n_scans} scans were taken; the plots show what was measured by then."]
        files, run_id = [], None
        if stem is not None and (arrays or "checks" in record):
            record = dict(record, format="nmr_ui 1", experiment=e.key, title=about["title"], simulated=about["simulated"], status=state, message=message,
                          date=time.strftime("%Y-%m-%d %H:%M", time.localtime(about["t0"])), name=about["name"], sample=about["sample"], note=about["note"], settings=values,
                          scans=self.run["scans_done"], duration_s=time.time() - about["t0"], warnings=plan.warnings, numbers=numbers, notes=notes,
                          room_temperature=log.summary() if log else None, instrument=self.instrument.status.get("name"))
            files = runs.save(stem, record, arrays, plots, f"{about['title']}  {stem.parent.name}/{stem.name}")
            run_id = f"{'simulated' if about['simulated'] else 'measured'}/{stem.parent.name}/{stem.name}"
        if not files:
            message = f"{message} Nothing was saved: no point was complete.".strip()
        self._set(checks=record.get("checks", []), folder=str(runs.shown(stem.parent)) if files else "", formats=self.library.formats(run_id) if run_id else [])
        self._set(state=state, message=message, plots=views.clean(plots), numbers=numbers, notes=notes, files=files, id=run_id, ended=time.time())

    def close(self) -> bool:
        """Stop what runs and wait for the safe state."""
        self.instrument.stop()
        return self.instrument.join()

    def state(self, seen: int = -1) -> dict:
        """What the page polls; the plots only when they are new to it."""
        with self._lock:
            r = dict(self.run)
        if r["version"] == seen:
            r = dict(version=seen, unchanged=True)
        return dict(instrument=self.instrument.describe(), run=r, tuning=views.clean(self.tuning.describe()), analysis=self.analyst.state, now=time.time())
