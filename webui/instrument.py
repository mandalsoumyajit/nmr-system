"""The hardware side of the page: an AD3 that can be stopped, and the one thread that owns it.

Every WaveForms call is made by the worker thread, one job at a time, and the AD3 is opened for a job and closed after
it, so between runs another program can use it.  A stop is an exception raised in the worker at the next wait (between
scans, or while a record is awaited); it passes through ``cpmg.acquire_scan``, whose ``finally`` puts the safe state back,
and through ``session`` here, which drives and reads back the safe state once more before closing."""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Any, Callable, Iterator

from nmr_ad3 import AD3
from nmr_ad3 import hardware as hw
from nmr_ad3 import record as rec

from .simulator import SimDWF, SimThermometer


class RunStopped(Exception):
    """The user pressed Stop."""


class StoppableAD3(AD3):
    """``speed``: how much faster than the clock the simulated instrument's waits pass (0: no waiting)."""

    def __init__(self, stop: threading.Event, dwf: Any | None = None, config: int | None = 0, speed: Callable[[], float] | None = None):
        super().__init__(dwf=dwf, config=config, sleep=self._nap)
        self.stop, self.speed, self._held = stop, speed, 0

    def _nap(self, seconds: float) -> None:
        held = self._held > 0                       # inside the safe state nothing may interrupt
        if self.speed is not None:
            self.dwf.sleep(seconds)                 # the simulated clock
            k = self.speed()
            seconds = seconds / k if k > 0 else 0.0
        if held:
            time.sleep(seconds)
        elif self.stop.wait(seconds) or self.stop.is_set():
            raise RunStopped

    def safe_state(self) -> Any:
        self._held += 1
        try:
            return super().safe_state()
        finally:
            self._held -= 1


class StoppableRecorder(rec.Recorder):
    """Waits for the record in short steps, so a stop also works in the long delay of a T1 point.  Without it the train
    after the delay would still be transmitted, up to 12 s after the user pressed Stop."""

    def wait(self, timeout_s: float | None = None, check: bool = True) -> rec.StreamReport:
        stop = getattr(self.ad3, "stop", None)
        end = time.monotonic() + (timeout_s if timeout_s is not None else 10.0 + (self.settings.seconds if self.settings else 0.0))
        while stop is not None and time.monotonic() < end:
            if self.backend.wait(0.1) != -1:        # done (or failed): the package's own checks take over
                break
            if stop.is_set():
                self.backend.stop()                 # same thread as the wait: the native helper needs that
                raise RunStopped
        return super().wait(max(0.0, end - time.monotonic()), check)


@contextlib.contextmanager
def _stoppable_records() -> Iterator[None]:
    """``cpmg.run_cpmg`` makes its own ``rec.Recorder``; for the length of a job that name is the stoppable one."""
    real = rec.Recorder
    rec.Recorder = StoppableRecorder  # type: ignore[misc]
    try:
        yield
    finally:
        rec.Recorder = real  # type: ignore[misc]


class SharedThermometer:
    """One listener for the whole session, handed to each run's ``ScanLog``, which would otherwise start and stop its own."""

    def __init__(self, real: Any):
        self._real = real

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    def start(self, wait_s: float = 0.0) -> Any:
        return self._real.latest()

    def stop(self) -> None:
        pass


class Instrument:
    """The AD3, real or simulated, and the job running on it."""

    RECOVERY_S = 5.0                # before the first scan too: whatever ran before left the spins saturated

    def __init__(self, hardware: bool = False, speed: float = 20.0, sim: SimDWF | None = None, thermometer: bool = True):
        self.hardware, self.speed = hardware, speed
        self.sim = None if hardware else (sim or SimDWF())
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.job: str | None = None
        self._thread: threading.Thread | None = None
        self.status: dict = dict(state="not checked", message="", at=None)
        self.thermometer: Any = None
        if not hardware:
            self.thermometer = SimThermometer()
        elif thermometer:
            from nmr_ad3.thermometer import Thermometer
            real = Thermometer()
            threading.Thread(target=real.start, args=(0.0,), daemon=True).start()
            self.thermometer = SharedThermometer(real)

    # ---- one owner
    @property
    def busy(self) -> bool:
        return self.job is not None

    def submit(self, name: str, work: Callable[[], None]) -> bool:
        """Run ``work`` in the worker thread; False if a job is already there."""
        with self.lock:
            if self.job is not None:
                return False
            self.job = name
            self.stop_event.clear()

        def body() -> None:
            try:
                work()
            finally:
                with self.lock:
                    self.job = None

        self._thread = threading.Thread(target=body, name="instrument", daemon=False)
        self._thread.start()
        return True

    def stop(self) -> None:
        self.stop_event.set()

    def join(self, timeout_s: float = 30.0) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout_s)
            return not t.is_alive()
        return True

    # ---- in the worker thread
    @contextlib.contextmanager
    def session(self, config: int = 0) -> Iterator[StoppableAD3]:
        """The AD3 open in its safe state; on the way out, however that happens, back in it, read back, and closed."""
        ad3 = StoppableAD3(self.stop_event, self.sim, config, None if self.hardware else (lambda: self.speed))
        try:
            ad3.open()
        except Exception as exc:
            self.status = dict(state="error", message=str(exc), at=time.time())
            raise
        try:
            self._note(ad3, "open")
            ad3._scan_ready_at = time.monotonic() + self.RECOVERY_S      # cpmg.wait_ready waits for it
            with _stoppable_records():
                yield ad3
        finally:
            problem = ""
            try:
                ad3.safe_state()
                self._note(ad3, "safe")
            except Exception as exc:  # noqa: BLE001     closing below still turns the supplies and outputs off
                problem = f"the safe state could not be read back: {exc}"
            ad3.close()
            problem = "; ".join([problem] * bool(problem) + ad3.close_errors)
            if problem:
                self.status.update(state="error", message=problem, safe=False, at=time.time())
            else:
                self.status.update(state="closed", at=time.time())

    def _note(self, ad3: AD3, state: str) -> None:
        st = ad3.status()
        self.status = dict(
            state=state, message="", at=time.time(), name=ad3.info.name, serial=ad3.info.serial, waveforms=ad3.info.dwf_version,
            vplus_v=st.vplus_v, vminus_v=st.vminus_v, usb_v=st.usb_v, usb_a=st.usb_a,
            safe=all(st.dio_levels[n.name] == n.safe_level for n in hw.DIO_LINES))

    def check(self) -> None:
        """Open, read the supplies, close.  Nothing is transmitted."""
        with contextlib.suppress(Exception):        # the reason is in ``status``
            if self.hardware and not rec.DLL_PATH.exists():
                self.status = dict(state="error", at=time.time(),
                                   message="the streaming helper is not built: run nmr_ad3/native/build.bat")
                return
            with self.session():
                pass

    def describe(self) -> dict:
        r = self.thermometer.latest() if self.thermometer else None
        room = None
        if r is not None:
            room = dict(temperature_c=r.temperature_c, humidity_pct=r.humidity_pct, battery_pct=r.battery_pct,
                        age_s=max(0.0, time.time() - r.at))
        return dict(self.status, hardware=self.hardware, busy=self.busy, job=self.job, stopping=self.stop_event.is_set() and self.busy,
                    speed=None if self.hardware else self.speed, room=room,
                    room_error=getattr(self.thermometer, "error", None) if self.thermometer else "not listening")


def limits_for(config: int) -> Any:
    """What a buffer configuration allows, for checking a plan without the instrument (the bench AD3's sizes)."""
    from nmr_ad3 import cpmg
    from nmr_ad3.mock import MockDWF
    if config not in _LIMITS:
        dwf = MockDWF()
        with AD3(dwf=dwf, sleep=dwf.sleep, config=config) as ad3:
            _LIMITS[config] = cpmg.read_limits(ad3)
    return _LIMITS[config]


_LIMITS: dict[int, Any] = {}
__all__ = ["Instrument", "RunStopped", "StoppableAD3", "limits_for"]
