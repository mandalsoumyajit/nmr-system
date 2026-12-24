"""One measuring session: checks a request, runs it on the instrument's thread, keeps what the page shows, saves the result."""

from __future__ import annotations

import threading
import time
from typing import Any

from nmr_ad3.thermometer import ScanLog

from . import runs, views
from .experiments import EXPERIMENTS, Context, Outcome, Plan, sweep_arrays, train_arrays
from .instrument import Instrument, RunStopped


class Refused(Exception):
    """The request cannot be run; the message is for the user."""


class Session:
    def __init__(self, instrument: Instrument, library: runs.Library):
        self.instrument, self.library = instrument, library
        self._lock = threading.Lock()
        self.run: dict = dict(state="none", version=0)

    def _set(self, **kw: Any) -> None:
        with self._lock:
            self.run = dict(self.run, **kw, version=self.run["version"] + 1)

    # ---- before a run
    def check(self, key: str, raw: dict) -> dict:
        if key not in EXPERIMENTS:
            raise Refused("no such experiment")
        _, plan = EXPERIMENTS[key].plan(raw)
        return dict(problems=plan.problems, warnings=plan.warnings, seconds=plan.seconds if plan.steps else None, scans=plan.n_scans,
                    points=len(plan.steps))

    def start(self, key: str, raw: dict, name: str = "", note: str = "", confirmed: bool = False) -> None:
        if key not in EXPERIMENTS:
            raise Refused("no such experiment")
        e = EXPERIMENTS[key]
        values, plan = e.plan(raw)                  # checked here again, whatever the page showed
        if plan.problems:
            raise Refused("; ".join(plan.problems))
        if self.instrument.hardware and not confirmed:
            raise Refused("a run on the real instrument transmits, and has to be confirmed first")
        if not self.instrument.submit(e.title, lambda: self._work(e, values, plan, name, str(note)[:500])):
            raise Refused("the instrument is busy")

    def check_instrument(self) -> None:
        if not self.instrument.submit("instrument check", self.instrument.check):
            raise Refused("the instrument is busy")

    # ---- in the instrument's thread
    def _work(self, e: Any, values: dict, plan: Plan, name: str, note: str) -> None:
        sim = not self.instrument.hardware
        t0 = time.time()
        date = time.strftime("%Y-%m-%d")
        title = f"{'SIMULATED ' if sim else ''}{e.title}"
        self._set(state="running", key=e.key, title=e.title, simulated=sim, started=t0, ended=None, scans=plan.n_scans, scans_done=0,
                  seconds=plan.seconds, plots=[], numbers=[], notes=[], files=[], id=None, message="", warnings=plan.warnings, name=name)
        stem, out, log, ctx = None, None, None, None
        state, message = "done", ""
        try:
            root = self.library.roots["simulated" if sim else "measured"]
            stem = runs.new_stem(root, date, e.folder, runs.safe_name(name) or time.strftime(f"{e.key}_%H%M%S"))
            with self.instrument.session(plan.config) as ad3:
                th = self.instrument.thermometer
                log = ScanLog(ad3, stem.with_name(stem.name + "_temp.csv"), th, wait_s=0.0, say=lambda s: None) if th else None

                def temperature() -> float | None:
                    s = log.summary() if log else None
                    return s["mean_c"] if s else None

                ctx = Context(ad3, values, plan, lambda plots, numbers: self._set(plots=views.clean(plots), numbers=numbers), temperature)
                if log is not None:
                    log.__enter__()
                room = ad3.on_scan if log is not None else None

                def scanned(f_tx: float) -> None:
                    if room is not None:
                        room(f_tx)
                    self._set(scans_done=self.run["scans_done"] + 1)

                ad3.on_scan = scanned
                try:
                    out = e.run(ctx)
                finally:
                    ad3.on_scan = None
        except RunStopped:
            state, message = "stopped", "Stopped before the end."
        except (Exception, SystemExit) as exc:  # noqa: BLE001     whatever happened, the page says it and the data are kept
            state, message = "failed", str(exc) or type(exc).__name__
        if self.instrument.status.get("state") == "error":
            message = f"{message} The instrument: {self.instrument.status['message']}".strip()
        try:
            self._finish(e, values, plan, out, ctx, log, stem, state, message, dict(title=title, simulated=sim, name=name, note=note, t0=t0))
        except Exception as exc:  # noqa: BLE001
            self._set(state="failed", message=f"{message} Not saved: {exc}".strip(), ended=time.time())

    def _finish(self, e: Any, values: dict, plan: Plan, out: Outcome | None, ctx: Context | None, log: Any, stem: Any, state: str,
                message: str, about: dict) -> None:
        plots, numbers, notes, arrays, record = self.run["plots"], self.run["numbers"], [], {}, {}
        if out is not None:
            plots, numbers, notes, arrays, record = out.plots, out.numbers, out.notes, out.arrays, out.record
        elif ctx is not None and ctx.points:
            arrays = train_arrays(ctx.points[-1][1], plan.steps[0][1]) if e.key == "cpmg" else sweep_arrays("x", ctx.points)
            notes = [f"Only {self.run['scans_done']} of {plan.n_scans} scans were taken; the plots show what was measured by then."]
        files, run_id = [], None
        if stem is not None and arrays:
            record = dict(record, format="nmr_ui 1", experiment=e.key, title=about["title"], simulated=about["simulated"], status=state, message=message,
                          date=time.strftime("%Y-%m-%d %H:%M", time.localtime(about["t0"])), name=about["name"], note=about["note"], settings=values,
                          scans=self.run["scans_done"], duration_s=time.time() - about["t0"], warnings=plan.warnings, numbers=numbers, notes=notes,
                          room_temperature=log.summary() if log else None, instrument=self.instrument.status.get("name"))
            files = runs.save(stem, record, arrays, plots, f"{about['title']}  {stem.parent.name}/{stem.name}")
            run_id = f"{'simulated' if about['simulated'] else 'measured'}/{stem.parent.name}/{stem.name}"
        if not files:
            message = f"{message} Nothing was saved: no point was complete.".strip()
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
        return dict(instrument=self.instrument.describe(), run=r, now=time.time())
