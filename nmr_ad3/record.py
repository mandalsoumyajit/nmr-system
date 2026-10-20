"""WP4: one AnalogIn record per scan, streamed by native threads (Software scope F4).

The data path is native (``nmr_ad3/native/nmr_record.c``, built to ``nmr_record.dll``): a
time-critical reader thread drains AnalogIn record mode into a raw ring, and a second thread mixes
one channel down at its band-pass alias and decimates it to complex baseband.  Python only

* configures AnalogIn and reads back what was really set (``configure``),
* designs the demodulator (``demod_for``) and hands it to the helper,
* starts the helper and waits for it, then reads the rings, and
* checks the stream's accounting (``StreamReport``): the samples received plus those the SDK
  reports lost must equal the record length, with nothing lost and nothing corrupted.  In the S3
  spike every slip, including those the SDK did not report, showed as a shortfall of whole
  64 Ki-sample FIFO pages, so the count catches it (results/s3_record_stream.json).

``PythonBackend`` is the same algorithm in Python threads: the reference the C is tested against,
and the backend used with the mock (``nmr_ad3.mock``), where no native call can reach.  It is not
for streaming from a real AD3 above ~2 MS/s (S3: the Python reader stalls past the FIFO).

    rec = Recorder(ad3)
    st = rec.configure(seconds=0.5)                         # 125/15 = 8.33 MS/s on CH1
    dm = demod_for(st, f_rf_hz=18.292e6, bandwidth_hz=0.5e6)
    rec.start(st, dm)                                       # armed; now start the sequence
    report = rec.wait()                                     # raises StreamError on a slip
    iq, t = rec.iq(), dm.times(rec.iq_count())
"""

from __future__ import annotations

import ctypes
import math
import pathlib
import threading
import time
from ctypes import POINTER, Structure, byref, c_char, c_double, c_float, c_int, c_int32, c_int64, c_short
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from . import dwf_api as api

NATIVE_DIR = pathlib.Path(__file__).resolve().parent / "native"
DLL_PATH = NATIVE_DIR / "nmr_record.dll"
ABI = 2
FIFO_PAGE = 65_536                  # the AD3's record FIFO: slips come in pages of this size
RAW_RING_MAX = 1 << 29              # samples per channel (1 GiB of int16)

ST_IDLE, ST_STARTING, ST_ARMED, ST_RUNNING, ST_DONE, ST_ERROR, ST_STOPPED = range(7)
STATE_NAMES = {ST_IDLE: "idle", ST_STARTING: "starting", ST_ARMED: "armed", ST_RUNNING: "running",
               ST_DONE: "done", ST_ERROR: "error", ST_STOPPED: "stopped"}
F_PRIORITY, F_MMCSS, F_DEMOD, F_START = 1, 2, 4, 8


class RecordError(RuntimeError):
    """The recorder could not be set up or started."""


class StreamError(RecordError):
    """A scan's stream is not whole; ``report`` says how."""

    def __init__(self, report: "StreamReport") -> None:
        super().__init__(report.describe())
        self.report = report


# ------------------------------------------------------------------ settings
@dataclass(frozen=True)
class RecordSettings:
    """What AnalogIn was set to, as read back from the device."""
    channels: tuple[int, ...]
    system_clock_hz: float
    divider: int
    fs_hz: float
    seconds: float
    expected: int                       # samples per channel in the record
    range_v: tuple[float, ...]
    offset_v: tuple[float, ...]
    trigger_source: int

    def volts_per_code(self, i: int) -> float:
        """Raw 16-bit sample to volts: the AD3's ADC is left-justified across the full range."""
        return self.range_v[i] / 65536.0


@dataclass(frozen=True)
class Demod:
    """Mix one channel down at the band-pass alias of ``f_rf_hz``, low-pass and decimate:

        iq[m] = sum_k taps[k] * v[m*decim + k] * exp(-j 2 pi f_alias (m*decim + k))

    with v in volts and the sample index absolute from the record's first sample, so a tone at
    f_rf of amplitude A and phase phi (at sample 0) comes out as A exp(j phi) whatever the scan."""
    channel: int
    f_rf_hz: float
    fs_hz: float
    decim: int
    taps: np.ndarray = field(repr=False)
    bandwidth_hz: float = 0.0

    @property
    def f_alias(self) -> float:
        """The alias in cycles per sample, in [0, 1)."""
        return (self.f_rf_hz / self.fs_hz) % 1.0

    @property
    def fs_out_hz(self) -> float:
        return self.fs_hz / self.decim

    @property
    def delay_samples(self) -> float:
        return (len(self.taps) - 1) / 2.0

    def times(self, n: int, start: int = 0) -> np.ndarray:
        """The time (s, from the record's first sample) of outputs start .. start + n - 1."""
        m = np.arange(start, start + n, dtype=np.float64)
        return (m * self.decim + self.delay_samples) / self.fs_hz


def lowpass_taps(fs_hz: float, cutoff_hz: float, ntaps: int) -> np.ndarray:
    """A Blackman-windowed sinc low-pass, scaled to a DC gain of 2: mixing a real tone down keeps
    half its amplitude, and this gives it back."""
    if ntaps % 2 == 0:
        ntaps += 1
    n = np.arange(ntaps) - (ntaps - 1) / 2
    fc = cutoff_hz / fs_hz
    h = 2 * fc * np.sinc(2 * fc * n) * np.blackman(ntaps)
    return (2.0 * h / h.sum()).astype(np.float32)


def demod_for(settings: RecordSettings, f_rf_hz: float, bandwidth_hz: float = 0.5e6, channel: int = 0,
              decim: int | None = None, ntaps: int | None = None) -> Demod:
    """A demodulator for a signal within f_rf +- bandwidth.  Refuses a rate at which that band does
    not sit inside one Nyquist zone (it would fold onto itself) or at which the conjugate image left
    by the real mixer falls inside the pass band."""
    fs = settings.fs_hz
    if channel not in settings.channels:
        raise RecordError(f"channel {channel} is not in the record ({settings.channels})")
    lo, hi = f_rf_hz - bandwidth_hz, f_rf_hz + bandwidth_hz
    if math.floor(lo / (fs / 2)) != math.floor(hi / (fs / 2)):
        raise RecordError(f"{f_rf_hz / 1e6:.3f} MHz +- {bandwidth_hz / 1e6:.2f} MHz spans a Nyquist-zone edge at "
                          f"fs = {fs / 1e6:.4f} MS/s: pick another divider")
    if decim is None:
        decim = max(1, int(fs // (2.5 * bandwidth_hz)))
    cutoff = 1.2 * bandwidth_hz
    if ntaps is None:
        ntaps = int(8 * fs / cutoff) | 1                  # transition band ~ cutoff / 2 with Blackman
    fa = (f_rf_hz / fs) % 1.0
    image = (2 * fa) % 1.0                               # the conjugate image sits at -2 f_alias
    gap = min(image, 1.0 - image) * fs
    if gap < cutoff + bandwidth_hz:
        raise RecordError(f"the mixer's image is {gap / 1e6:.2f} MHz from the signal at fs = {fs / 1e6:.4f} MS/s, "
                          f"inside the {cutoff / 1e6:.2f} MHz low-pass: pick another divider")
    if fs / decim < 2 * cutoff:
        raise RecordError(f"decimating by {decim} leaves {fs / decim / 1e6:.3f} MS/s, under twice the {cutoff / 1e6:.2f} MHz cutoff")
    return Demod(channel, f_rf_hz, fs, decim, lowpass_taps(fs, cutoff, ntaps), bandwidth_hz)


def demod_reference(volts: np.ndarray, n0: int, d: Demod) -> np.ndarray:
    """The C demodulator in numpy, on a block whose first sample has absolute index n0 (a multiple
    of decim): the outputs m = n0 / decim onward that the block holds whole."""
    ntaps = len(d.taps)
    if len(volts) < ntaps:
        return np.zeros(0, np.complex64)
    n = n0 + np.arange(len(volts), dtype=np.float64)
    ph = 2 * np.pi * np.mod(d.f_alias * n, 1.0)
    z = volts.astype(np.float64) * np.exp(-1j * ph)
    win = np.lib.stride_tricks.sliding_window_view(z, ntaps)[::d.decim]
    return (win @ d.taps.astype(np.float64)).astype(np.complex64)


def reference_phase(iq: np.ndarray, d: Demod, t0_s: float, t1_s: float) -> float:
    """The carrier phase (rad) of a phase-locked feature between t0 and t1 of a record (an RF pulse's
    breakthrough, its carrier feedthrough, or W1's loopback channel demodulated the same way): the
    per-scan reference.  The AD3 starts a record a whole number of 8 ns ticks
    after the sequence that triggers it, differently every scan (wp4_record_bench: 52.7 deg per tick
    at f0, spread over the full circle), so each scan is rotated by its own reference before
    scans are averaged; the shift is a time shift, so the echo's phase against its pulse is exact."""
    t = d.times(len(iq))
    sel = (t >= t0_s) & (t < t1_s)
    if not sel.any():
        raise RecordError(f"no IQ samples between {t0_s} and {t1_s} s")
    return float(np.angle(iq[sel].sum()))


def w1_loopback_channel(dwf: Any, hdwf: Any) -> int:
    """The AnalogIn index of W1's on-device loopback.  The SDK orders AnalogIn channels as the real
    inputs, then the FIR/IIR filter channels, then the AWG loopbacks (its AnalogIn_Filter sample);
    on the bench AD3: 2 real, 2 filter, so W1 is channel 4.  Recorded with CH1 it is each scan's
    phase reference: CH1 against it held 127.8 deg to 0.2 deg over 12 triggered acquisitions while
    each acquisition's own start phase moved over the full circle."""
    real, filt, total = c_int(), c_int(), c_int()
    api.check(dwf, dwf.FDwfAnalogInChannelCounts(hdwf, byref(real), byref(filt), byref(total)), "FDwfAnalogInChannelCounts")
    idx = real.value + filt.value
    if idx >= total.value:
        raise RecordError(f"no AWG loopback channel ({real.value} real, {filt.value} filter, {total.value} in all)")
    return idx


def configure(dwf: Any, hdwf: Any, seconds: float, divider: int = 15, channels: tuple[int, ...] = (0,),
              range_v: float = 5.0, offset_v: float = 0.0, trigger_source: int = api.TRIGSRC_NONE,
              system_clock_hz: float | None = None) -> RecordSettings:
    """Set AnalogIn up for one record of ``seconds`` at f_sys / divider (no on-device filter:
    ``filterDecimate`` keeps every divider-th sample), and read back what the device took."""
    h = hdwf
    chk = lambda rc, what: api.check(dwf, rc, what)
    if system_clock_hz is None:
        f = c_double()
        chk(dwf.FDwfAnalogInFrequencyInfo(h, byref(c_double()), byref(f)), "FDwfAnalogInFrequencyInfo")
        system_clock_hz = f.value
    chk(dwf.FDwfAnalogInReset(h), "FDwfAnalogInReset")
    for c in sorted(set((0, 1)) | set(channels)):
        chk(dwf.FDwfAnalogInChannelEnableSet(h, c_int(c), c_int(int(c in channels))), "FDwfAnalogInChannelEnableSet")
    for c in channels:
        chk(dwf.FDwfAnalogInChannelRangeSet(h, c_int(c), c_double(range_v)), "FDwfAnalogInChannelRangeSet")
        chk(dwf.FDwfAnalogInChannelOffsetSet(h, c_int(c), c_double(offset_v)), "FDwfAnalogInChannelOffsetSet")
        chk(dwf.FDwfAnalogInChannelFilterSet(h, c_int(c), c_int(api.FILTER_DECIMATE)), "FDwfAnalogInChannelFilterSet")
    chk(dwf.FDwfAnalogInFrequencySet(h, c_double(system_clock_hz / divider)), "FDwfAnalogInFrequencySet")
    chk(dwf.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_RECORD)), "FDwfAnalogInAcquisitionModeSet")
    chk(dwf.FDwfAnalogInRecordLengthSet(h, c_double(seconds)), "FDwfAnalogInRecordLengthSet")
    chk(dwf.FDwfAnalogInTriggerSourceSet(h, ctypes.c_ubyte(trigger_source)), "FDwfAnalogInTriggerSourceSet")
    chk(dwf.FDwfAnalogInConfigure(h, c_int(1), c_int(0)), "FDwfAnalogInConfigure")
    fs, length = c_double(), c_double()
    chk(dwf.FDwfAnalogInFrequencyGet(h, byref(fs)), "FDwfAnalogInFrequencyGet")
    chk(dwf.FDwfAnalogInRecordLengthGet(h, byref(length)), "FDwfAnalogInRecordLengthGet")
    if abs(fs.value - system_clock_hz / divider) > 1e-6 * fs.value:
        raise RecordError(f"AnalogIn took {fs.value / 1e6:.6f} MS/s, not {system_clock_hz / divider / 1e6:.6f}")
    ranges, offsets = [], []
    for c in channels:
        r, o = c_double(), c_double()
        chk(dwf.FDwfAnalogInChannelRangeGet(h, c_int(c), byref(r)), "FDwfAnalogInChannelRangeGet")
        chk(dwf.FDwfAnalogInChannelOffsetGet(h, c_int(c), byref(o)), "FDwfAnalogInChannelOffsetGet")
        ranges.append(r.value)
        offsets.append(o.value)
    return RecordSettings(tuple(channels), system_clock_hz, divider, fs.value, length.value,
                          int(round(length.value * fs.value)), tuple(ranges), tuple(offsets), trigger_source)


# ------------------------------------------------------------------ the report
@dataclass(frozen=True)
class StreamReport:
    expected: int
    received: int
    lost: int
    corrupted: int
    gaps: tuple[tuple[int, int], ...]
    iq_written: int
    max_backlog: int
    max_gap_ms: float
    max_status_ms: float
    polls: int
    state: str
    error: str

    @property
    def shortfall(self) -> int:
        """Samples neither received nor reported lost: the SDK's silent slips."""
        return self.expected - self.received - self.lost

    @property
    def ok(self) -> bool:
        return (self.state == "done" and not self.error and self.lost == 0 and self.corrupted == 0
                and self.shortfall == 0)

    def describe(self) -> str:
        if self.ok:
            return f"stream whole: {self.received} samples, backlog peak {self.max_backlog}, longest poll gap {self.max_gap_ms:.1f} ms"
        why = []
        if self.error:
            why.append(self.error)
        if self.state != "done":
            why.append(f"state {self.state}")
        if self.lost:
            why.append(f"{self.lost} samples reported lost in {len(self.gaps)} gaps")
        if self.corrupted:
            why.append(f"{self.corrupted} samples reported corrupted")
        if self.shortfall:
            why.append(f"{self.shortfall} samples missing without a report ({self.shortfall / FIFO_PAGE:.2f} FIFO pages)")
        return "stream not whole: " + "; ".join(why) + f" (received {self.received} of {self.expected})"


# ------------------------------------------------------------------ backends
class _NativeStatus(Structure):
    _fields_ = [("expected", c_int64), ("written", c_int64), ("lost", c_int64), ("corrupted", c_int64),
                ("iq_written", c_int64), ("max_backlog", c_int64), ("polls", c_int64), ("max_demod_lag", c_int64),
                ("max_gap_ms", c_double), ("max_status_ms", c_double), ("t_first_data_s", c_double),
                ("t_end_s", c_double), ("state", c_int32), ("channels", c_int32), ("n_gaps", c_int32),
                ("flags", c_int32), ("error", c_char * 256)]


class NativeBackend:
    """``nmr_record.dll`` through ctypes: the helper drives the device handle Python opened (one
    process, one dwf.dll)."""
    _lib: Any = None

    def __init__(self, path: pathlib.Path = DLL_PATH) -> None:
        if NativeBackend._lib is None:
            if not path.exists():
                raise RecordError(f"{path} is not built: run nmr_ad3/native/build.bat (MSVC x64)")
            api.load_dwf()                       # dwf.dll loaded first, so the helper binds to the same instance
            lib = ctypes.CDLL(str(path))
            P_I16, P_F32, P_I64 = POINTER(c_short), POINTER(c_float), POINTER(c_int64)
            sig = {
                "nmr_rec_abi": ([], c_int), "nmr_rec_alloc": ([c_int, POINTER(c_int), c_int64, c_int64], c_int),
                "nmr_rec_demod_setup": ([c_int, c_double, c_int, P_F32, c_int, c_double, c_double], c_int),
                "nmr_rec_start": ([c_int, c_int64, c_int], c_int), "nmr_rec_status": ([POINTER(_NativeStatus)], c_int),
                "nmr_rec_wait": ([c_double], c_int), "nmr_rec_stop": ([], c_int), "nmr_rec_free": ([], None),
                "nmr_rec_gap": ([c_int, P_I64, P_I64], c_int),
                "nmr_rec_copy_raw": ([c_int, c_int64, c_int64, P_I16], c_int64),
                "nmr_rec_copy_iq": ([c_int64, c_int64, P_F32], c_int64),
                "nmr_demod_run": ([P_I16, c_int64, c_int64, P_F32, c_int64], c_int64),
            }
            for name, (args, res) in sig.items():
                fn = getattr(lib, name)
                fn.argtypes, fn.restype = args, res
            if lib.nmr_rec_abi() != ABI:
                raise RecordError(f"{path} is ABI {lib.nmr_rec_abi()}, this package wants {ABI}: rebuild it")
            NativeBackend._lib = lib
        self.lib = NativeBackend._lib

    def alloc(self, channels: tuple[int, ...], raw_cap: int, iq_cap: int) -> None:
        idx = (c_int * len(channels))(*channels)
        if not self.lib.nmr_rec_alloc(len(channels), idx, raw_cap, iq_cap):
            raise RecordError(f"could not allocate {len(channels)} x {raw_cap} raw and {iq_cap} IQ samples")

    def demod_setup(self, d: Demod, scale: float, offset: float, ring: int = 0) -> None:
        taps = np.ascontiguousarray(d.taps, np.float32)
        ok = self.lib.nmr_rec_demod_setup(ring, d.f_alias, d.decim, taps.ctypes.data_as(POINTER(c_float)),
                                          len(taps), scale, offset)
        if not ok:
            raise RecordError("the helper refused the demodulator")

    def start(self, hdwf: int, expected: int, flags: int) -> None:
        if not self.lib.nmr_rec_start(hdwf, expected, flags):
            raise RecordError(f"the helper did not start: {self.status()['error'] or 'busy or not allocated'}")

    def status(self) -> dict:
        st = _NativeStatus()
        self.lib.nmr_rec_status(byref(st))
        d = {name: getattr(st, name) for name, _ in _NativeStatus._fields_}
        d["error"] = st.error.decode("ascii", errors="replace")
        return d

    def gaps(self, n: int) -> list[tuple[int, int]]:
        out = []
        for i in range(n):
            at, lost = c_int64(), c_int64()
            if self.lib.nmr_rec_gap(i, byref(at), byref(lost)):
                out.append((at.value, lost.value))
        return out

    def wait(self, timeout_s: float) -> int:
        return self.lib.nmr_rec_wait(timeout_s)

    def stop(self) -> int:
        return self.lib.nmr_rec_stop()

    def copy_raw(self, ch: int, start: int, n: int) -> np.ndarray:
        out = np.empty(n, np.int16)
        if self.lib.nmr_rec_copy_raw(ch, start, n, out.ctypes.data_as(POINTER(c_short))) != n:
            raise RecordError(f"raw samples {start}..{start + n} are not in the ring")
        return out

    def copy_iq(self, start: int, n: int) -> np.ndarray:
        out = np.empty(2 * n, np.float32)
        if self.lib.nmr_rec_copy_iq(start, n, out.ctypes.data_as(POINTER(c_float))) != n:
            raise RecordError(f"IQ samples {start}..{start + n} are not in the ring")
        return out.view(np.complex64)

    def demod_run(self, raw: np.ndarray, n0: int, d: Demod, scale: float, offset: float) -> np.ndarray:
        """The C demodulator on a buffer, no device: what the tests compare with demod_reference."""
        self.demod_setup(d, scale, offset)
        raw = np.ascontiguousarray(raw, np.int16)
        nmax = (len(raw) - len(d.taps)) // d.decim + 1
        out = np.empty(2 * max(nmax, 0), np.float32)
        n = self.lib.nmr_demod_run(raw.ctypes.data_as(POINTER(c_short)), len(raw), n0,
                                   out.ctypes.data_as(POINTER(c_float)), nmax)
        return out[: 2 * max(n, 0)].view(np.complex64)


class PythonBackend:
    """The helper's two threads in Python, on any ``dwf`` (the real one or the mock): the reference
    for the native code and the backend for tests.  Same interface as NativeBackend."""

    def __init__(self, dwf: Any, poll_sleep_s: float = 0.0) -> None:
        self.dwf = dwf
        self.poll_sleep_s = poll_sleep_s
        self.raw: list[np.ndarray] = []
        self.iq = np.zeros(0, np.complex64)
        self._st = {"state": ST_IDLE, "error": ""}
        self._threads: list[threading.Thread] = []
        self._demod: tuple[Demod, float, float] | None = None

    def alloc(self, channels: tuple[int, ...], raw_cap: int, iq_cap: int) -> None:
        self.chan = tuple(channels)
        self.raw = [np.zeros(raw_cap, np.int16) for _ in channels]
        self.iq = np.zeros(iq_cap, np.complex64)

    def demod_setup(self, d: Demod, scale: float, offset: float, ring: int = 0) -> None:
        self._demod = (d, scale, offset, ring)

    def start(self, hdwf: int, expected: int, flags: int) -> None:
        self._stop = False
        self._st = dict(expected=expected, written=0, lost=0, corrupted=0, iq_written=0, max_backlog=0, polls=0,
                        max_demod_lag=0, max_gap_ms=0.0, max_status_ms=0.0, state=ST_STARTING, error="", gaps=[],
                        channels=len(self.raw), n_gaps=0, flags=flags)
        self._threads = [threading.Thread(target=self._reader, args=(hdwf, flags), daemon=True)]
        if flags & F_DEMOD:
            self._threads.append(threading.Thread(target=self._demod_loop, daemon=True))
        for t in self._threads:
            t.start()

    def _reader(self, hdwf: int, flags: int) -> None:
        st, dwf = self._st, self.dwf
        try:
            if flags & F_START:
                api.check(dwf, dwf.FDwfAnalogInConfigure(c_int(hdwf), c_int(0), c_int(1)), "FDwfAnalogInConfigure (start)")
            sts, avail, lost, corrupt = ctypes.c_ubyte(), c_int(), c_int(), c_int()
            cap = len(self.raw[0])
            while not self._stop and st["written"] + st["lost"] < st["expected"]:
                api.check(dwf, dwf.FDwfAnalogInStatus(c_int(hdwf), c_int(1), byref(sts)), "FDwfAnalogInStatus")
                if sts.value in (api.DWF_STATE_CONFIG, api.DWF_STATE_PREFILL, api.DWF_STATE_ARMED):
                    if st["state"] == ST_STARTING:
                        st["state"] = ST_ARMED
                    if self.poll_sleep_s:
                        time.sleep(self.poll_sleep_s)
                    continue
                st["state"] = ST_RUNNING
                st["polls"] += 1
                api.check(dwf, dwf.FDwfAnalogInStatusRecord(c_int(hdwf), byref(avail), byref(lost), byref(corrupt)),
                          "FDwfAnalogInStatusRecord")
                if lost.value:
                    st["gaps"].append((st["written"], lost.value))
                    st["lost"] += lost.value
                    st["n_gaps"] = len(st["gaps"])
                st["corrupted"] += corrupt.value
                a = avail.value
                if a == 0:
                    if sts.value == api.DWF_STATE_DONE:
                        break
                    continue
                st["max_backlog"] = max(st["max_backlog"], a)
                w = st["written"]
                p = w % cap
                first = min(a, cap - p)
                for ci, ring in zip(self.chan, self.raw):
                    seg = ring[p:p + first]
                    api.check(dwf, dwf.FDwfAnalogInStatusData16(c_int(hdwf), c_int(ci), seg.ctypes.data_as(POINTER(c_short)),
                                                               c_int(0), c_int(first)), "FDwfAnalogInStatusData16")
                    if first < a:
                        seg2 = ring[: a - first]
                        api.check(dwf, dwf.FDwfAnalogInStatusData16(c_int(hdwf), c_int(ci), seg2.ctypes.data_as(POINTER(c_short)),
                                                                   c_int(first), c_int(a - first)), "FDwfAnalogInStatusData16")
                st["written"] = w + a
            st["state"] = ST_STOPPED if self._stop else ST_DONE
        except Exception as exc:              # the stream reports it; nothing escapes the thread
            st["error"] = str(exc)
            st["state"] = ST_ERROR

    def _absolute(self, s: int) -> int:
        return s + sum(lost for at, lost in self._st["gaps"] if at <= s)

    def _demod_loop(self) -> None:
        st = self._st
        d, scale, offset, ring = self._demod
        ntaps, D = len(d.taps), d.decim
        cap = len(self.raw[ring])
        m = 0
        try:
            while True:
                w = st["written"]
                need = m * D
                st["max_demod_lag"] = max(st["max_demod_lag"], w - need)
                avail_out = (w - ntaps) // D + 1 - m if w >= ntaps else 0
                if avail_out <= 0:
                    if st["state"] in (ST_DONE, ST_ERROR, ST_STOPPED):
                        break
                    time.sleep(0.001)
                    continue
                nout = min(avail_out, 4096)
                nin = (nout - 1) * D + ntaps
                idx = (need + np.arange(nin)) % cap
                v = self.raw[ring][idx].astype(np.float64) * scale + offset
                y = demod_reference(v, self._absolute(need), d)[:nout]
                self.iq[(m + np.arange(nout)) % len(self.iq)] = y
                m += nout
                st["iq_written"] = m
        except Exception as exc:
            st["error"] = st["error"] or f"demodulator: {exc}"
            st["state"] = ST_ERROR

    def status(self) -> dict:
        return dict(self._st)

    def gaps(self, n: int) -> list[tuple[int, int]]:
        return list(self._st.get("gaps", []))[:n]

    def wait(self, timeout_s: float) -> int:
        end = None if timeout_s < 0 else time.monotonic() + timeout_s
        for t in self._threads:
            t.join(None if end is None else max(0.0, end - time.monotonic()))
            if t.is_alive():
                return -1
        return self._st["state"]

    def stop(self) -> int:
        self._stop = True
        return self.wait(5.0)

    def copy_raw(self, ch: int, start: int, n: int) -> np.ndarray:
        w, cap = self._st["written"], len(self.raw[ch])
        if start < 0 or start + n > w or start < w - cap:
            raise RecordError(f"raw samples {start}..{start + n} are not in the ring")
        return self.raw[ch][(start + np.arange(n)) % cap].copy()

    def copy_iq(self, start: int, n: int) -> np.ndarray:
        w, cap = self._st["iq_written"], len(self.iq)
        if start < 0 or start + n > w or start < w - cap:
            raise RecordError(f"IQ samples {start}..{start + n} are not in the ring")
        return self.iq[(start + np.arange(n)) % cap].copy()


# ------------------------------------------------------------------ the recorder
class Recorder:
    """One scan's AnalogIn record on an open AD3 (``nmr_ad3.device.AD3``)."""

    def __init__(self, ad3: Any, backend: str = "auto") -> None:
        self.ad3 = ad3
        if backend == "auto":
            from .mock import MockDWF
            backend = "python" if isinstance(ad3.dwf, MockDWF) else "native"
        self.backend = NativeBackend() if backend == "native" else PythonBackend(ad3.dwf)
        self.settings: RecordSettings | None = None
        self.demod: Demod | None = None

    def configure(self, seconds: float, divider: int = 15, channels: tuple[int, ...] = (0,), range_v: float = 5.0,
                  offset_v: float = 0.0, trigger_source: int = api.TRIGSRC_NONE) -> RecordSettings:
        info = getattr(self.ad3, "info", None)
        clock = float(info.system_clock_hz) if info is not None else None
        self.settings = configure(self.ad3.dwf, self.ad3.hdwf, seconds, divider, channels, range_v, offset_v,
                                  trigger_source, clock)
        return self.settings

    def start(self, settings: RecordSettings | None = None, demod: Demod | None = None, priority: bool = True,
              mmcss: bool = True, raw_ring: int | None = None, armed_timeout_s: float = 2.0) -> None:
        """Allocate, start the helper (which starts AnalogIn) and return once AnalogIn is armed or
        running: the sequence that triggers it can start now."""
        st = settings or self.settings
        if st is None:
            raise RecordError("configure first")
        self.settings, self.demod = st, demod
        raw_cap = raw_ring or min(max(st.expected + FIFO_PAGE, FIFO_PAGE), RAW_RING_MAX)
        iq_cap = (st.expected // demod.decim + 1024) if demod else 1024
        self.backend.alloc(st.channels, raw_cap, iq_cap)
        flags = F_START | (F_PRIORITY if priority else 0) | (F_MMCSS if mmcss else 0)
        if demod is not None:
            i = st.channels.index(demod.channel)
            self.backend.demod_setup(demod, st.volts_per_code(i), st.offset_v[i], i)
            flags |= F_DEMOD
        self.backend.start(int(getattr(self.ad3.hdwf, "value", self.ad3.hdwf)), st.expected, flags)
        end = time.monotonic() + armed_timeout_s
        while True:
            s = self.backend.status()
            if s["state"] in (ST_ARMED, ST_RUNNING, ST_DONE):
                return
            if s["state"] == ST_ERROR:
                raise RecordError(f"the record did not start: {s['error']}")
            if time.monotonic() > end:
                self.backend.stop()
                raise RecordError(f"AnalogIn not armed after {armed_timeout_s} s")
            time.sleep(0.001)

    def report(self) -> StreamReport:
        s = self.backend.status()
        return StreamReport(s["expected"], s["written"], s["lost"], s["corrupted"], tuple(self.backend.gaps(s["n_gaps"])),
                            s["iq_written"], s["max_backlog"], s["max_gap_ms"], s["max_status_ms"], s["polls"],
                            STATE_NAMES.get(s["state"], str(s["state"])), s["error"])

    def wait(self, timeout_s: float | None = None, check: bool = True) -> StreamReport:
        """Wait for the record to finish; with ``check``, raise StreamError unless it is whole."""
        if timeout_s is None:
            timeout_s = (self.settings.seconds if self.settings else 0.0) + 10.0
        if self.backend.wait(timeout_s) == -1:
            self.backend.stop()
            rep = self.report()
            raise StreamError(StreamReport(**{**rep.__dict__, "error": rep.error or f"timed out after {timeout_s} s"}))
        rep = self.report()
        if check and not rep.ok:
            raise StreamError(rep)
        return rep

    def stop(self) -> StreamReport:
        self.backend.stop()
        return self.report()

    def iq_count(self) -> int:
        return int(self.backend.status()["iq_written"])

    def iq(self, start: int = 0, n: int | None = None) -> np.ndarray:
        if n is None:
            n = self.iq_count() - start
        return self.backend.copy_iq(start, n)

    def raw(self, channel: int = 0, start: int = 0, n: int | None = None, volts: bool = True) -> np.ndarray:
        st = self.settings
        if n is None:
            n = int(self.backend.status()["written"]) - start
        i = st.channels.index(channel)
        x = self.backend.copy_raw(i, start, n)
        return x * st.volts_per_code(i) + st.offset_v[i] if volts else x

    def record(self, settings: RecordSettings, demod: Demod | None = None, go: Callable[[], Any] | None = None,
               timeout_s: float | None = None) -> StreamReport:
        """start, ``go()`` (start the sequence that triggers the record), wait and check."""
        self.start(settings, demod)
        if go is not None:
            go()
        return self.wait(timeout_s)
