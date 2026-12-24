"""A simulated WaveForms runtime: enough of an Analog Discovery 3 to run the device layer, and the
tests, with no hardware.

Every call is checked against ``dwf_api.PROTOTYPES`` with ctypes' own ``from_param``, the
conversion the real library applies through its ``argtypes``: a wrong type, a missing ``byref``
or a function the table does not declare fails here.

What is modelled:

* enumeration of one or more devices, with the AD3's six buffer configurations as enumerated on
  the bench AD3 (docs/AD3_NMR_Feasibility_Analysis.md section 2), and "already opened elsewhere";
* AutoConfigure off: every ``...Set`` is pending until the instrument's ``...Configure`` applies it,
  as on the device; ``timeline`` records what reached the pins, in order;
* AnalogOut idle level, AnalogIO V+ (enable, voltage, readback) and the USB-current monitor,
  DigitalIO output enable / value / input readback, DigitalOut idle levels;
* ``DwfParamOnClose`` on close (shutdown: supplies off, outputs released);
* fault injection: ``fail[name] = (erc, message)`` makes that call fail; ``vplus_error_v`` offsets
  the V+ readback (a sagging or shorted supply);
* AnalogIn record mode (WP4): rate quantised to f_sys / N, the 5 V / 50 V ranges, record length,
  no trigger or a trigger on W1's start; a virtual clock that advances ``ai_poll_s`` per status
  poll; W1 looped back into CH1 when it plays a sine (``ai_signal`` replaces it), with
  ``ai_noise_v`` of noise; and the stream's faults as the bench showed them: ``ai_lost`` and
  ``ai_corrupt`` ({sample index: count}, reported by FDwfAnalogInStatusRecord) and
  ``ai_drop_pages`` (sample indices where a 64 Ki-sample FIFO page vanishes with no report).
* the CPMG sequence's instruments: W1 as a carrier pattern (``funcCustomPattern``, one sample per
  1 / frequency) or a custom period (``funcCustom``) times an AM node playing custom data (the
  multiplier is 1 + AM / 100 %, plus ``w1_am_floor``: AM at -100 % does not null the
  carrier), over its run, then idle; ``FDwfDeviceTriggerPC`` starting every
  instrument armed on the PC trigger (AnalogOut, AnalogIn, DigitalOut) at one instant, with
  AnalogIn's start offset by 0 .. ``ai_start_jitter_ticks`` whole system-clock ticks drawn per
  record (the bench AD3's record start phase is random in whole 8 ns ticks, WP4); CH1 sees W1
  times ``ai_loop_gain`` (an attenuator in the loopback), channel 4 sees W1 itself; DigitalOut
  custom channels (bits LSB first, one bit per divider count of the 125 MHz clock, the data
  looping over the run, or played ``FDwfDigitalOutRepetitionSet`` times and then held at its FIRST
  bit until the run ends, as the bench AD3 does; ``FDwfDigitalOutDividerInitSet`` stretching the first
  bit to that many ticks, once; the idle level outside the run), with every run kept in ``do_runs`` and
  rendered by ``digital_out_levels``; W2 as a timer for a second segment: an AnalogOut channel
  starts its run ``FDwfAnalogOutWaitSet`` after its trigger, and W2's start is the
  ``trigsrcAnalogOut2`` event that W1, DigitalOut and AnalogIn can be armed on (one armed after
  that instant has missed it and never starts, as on the device).

The DIO pins follow the bench AD3's rules (S1, measured 2026-10-20; ``pin_levels``): a pin DigitalIO
enables is DigitalIO's; one it does not is DigitalOut's only if DigitalIO's value for it is 0 and
DigitalOut enables that channel; otherwise it reads 0 (the AFE pulls the gradient
lines down; the others read whatever the far side drives, taken as 0).  The AnalogIO channel and
node layout is the bench AD3's (see ``hardware.py``).  V+ ramps linearly to its set voltage over
``vplus_rise_s`` after it is applied (the bench AD3 reached 4.995 V within 0.2 s).
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from . import dwf_api as api

# (analog in, analog out, digital in, digital out) buffer sizes per configuration, bench AD3
AD3_CONFIGS: tuple[tuple[int, int, int, int], ...] = (
    (16_384, 16_384, 16_384, 2_048),
    (32_768, 4_096, 4_096, 2_048),
    (8_192, 32_768, 2_048, 2_048),
    (16_384, 4_096, 32_768, 2_048),
    (4_096, 4_096, 32_768, 32_768),
    (8_192, 16_384, 2_048, 2_048),
)


@dataclass
class MockDeviceSpec:
    name: str = "Analog Discovery 3"
    serial: str = "SN:210415C1188A"
    devid: int = api.DEVID_DISCOVERY3
    devver: int = 1
    configs: tuple[tuple[int, int, int, int], ...] = AD3_CONFIGS
    opened_elsewhere: bool = False


@dataclass
class _Instr:
    """Pending and applied settings of one instrument (AutoConfigure off)."""
    pending: dict = field(default_factory=dict)
    applied: dict = field(default_factory=dict)


@dataclass
class _Handle:
    device_index: int
    config_index: int
    on_close: int
    auto_configure: int = 1
    analog_out: dict[int, _Instr] = field(default_factory=lambda: {0: _Instr(), 1: _Instr()})
    analog_io: _Instr = field(default_factory=_Instr)
    digital_io: _Instr = field(default_factory=_Instr)
    digital_out: _Instr = field(default_factory=_Instr)
    analog_in: _Instr = field(default_factory=_Instr)
    ai_run: dict = field(default_factory=dict)          # the running record, if any
    ao2_fire_at: float | None = None                    # when W2 starts: the trigsrcAnalogOut2 event
    di_rise: int | None = None                          # DigitalIn's detector: rising-edge mask, once configured
    di_pending: dict = field(default_factory=dict)
    io_status: dict = field(default_factory=dict)       # last FDwf...Status snapshot


class MockDWF:
    """Drop-in for the object ``dwf_api.load_dwf()`` returns."""

    USB_V = 5.0
    USB_IDLE_A = 0.685          # the bench AD3 itself, V+ on with nothing on the header
    USB_VPLUS_LOAD_A = 0.04     # the AFE's AD3 side on V+ (an estimate)

    def __init__(self, devices: list[MockDeviceSpec] | None = None) -> None:
        self.devices = devices if devices is not None else [MockDeviceSpec()]
        self.params: dict[int, int] = {api.DWF_PARAM_ON_CLOSE: api.ON_CLOSE_STOP}
        self.handles: dict[int, _Handle] = {}
        self.calls: list[tuple[str, tuple]] = []
        self.timeline: list[tuple] = []
        self.fail: dict[str, tuple[int, str]] = {}
        self.vplus_error_v = 0.0
        self.vminus_error_v = 0.0
        self.vplus_rise_s = 0.15
        self.vplus_load_a = 0.0         # nothing on the header
        self._vplus_on_at: float | None = None
        self.clock_s = 0.0
        self.ai_poll_s = 0.002
        self.ai_signal: Callable[[int, np.ndarray, float], np.ndarray] | None = None
        self.ai_noise_v = 0.0
        self.ai_lost: dict[int, int] = {}
        self.ai_corrupt: dict[int, int] = {}
        self.ai_drop_pages: list[int] = []
        self._ai_rng = np.random.default_rng(1)
        self.ai_start_jitter_ticks = 0
        self.ai_loop_gain = 1.0
        self.ai_ch1_transfer: Callable[[float], complex] | None = None   # CH1 / W1 for a W1 sine, by frequency (a fixture)
        self.ai_ao2_lead_s = 140e-9     # a record started by W2's start starts this early against W1 (bench AD3)
        self.detector_lag_s = 0.13e-6   # W1 starts this long after the DigitalOut edge its detector fires on (bench S9)
        self.ai_detector_lead_s = 140e-9    # a record started by the detector, against a W1 started by it
        self.w1_am_floor = 8 / 8192     # what AM at -100 % leaves of the carrier (bench AD3; cpmg.GATE_CLOSED nulls it)
        self.status_poll_s = 0.002      # what one FDwfAnalogOutStatus / FDwfDigitalOutStatus costs
        self._ao_started_at: dict[int, float] = {}
        self.do_runs: list[dict] = []   # every DigitalOut run started, with its start time
        self._next_handle = 1
        self._enum_config_device = 0
        self._last_error: tuple[int, str] = (api.DWFERC_NO_ERC, "")
        self.version = "3.25.1"

    # --- the call boundary ---------------------------------------------------------------
    def __getattr__(self, name: str) -> Callable[..., int]:
        if name not in api.PROTOTYPES:
            raise AttributeError(f"{name} is not declared in dwf_api.PROTOTYPES")
        argtypes = api.PROTOTYPES[name]
        impl = getattr(self, "_" + name)

        def call(*args: Any) -> int:
            if len(args) != len(argtypes):
                raise TypeError(f"{name} takes {len(argtypes)} arguments, got {len(args)}")
            for i, (t, a) in enumerate(zip(argtypes, args)):
                try:
                    t.from_param(a)
                except (TypeError, ctypes.ArgumentError) as exc:
                    raise ctypes.ArgumentError(f"{name} argument {i + 1}: {exc}") from None
            self.calls.append((name, tuple(_val(a) for a in args)))
            if name in self.fail:
                self._last_error = self.fail[name]
                return 0
            ok = impl(*args)
            if ok and name not in ("FDwfGetLastError", "FDwfGetLastErrorMsg"):
                self._last_error = (api.DWFERC_NO_ERC, "")      # reading the error does not clear it
            return 1 if ok else 0

        return call

    def host_time(self) -> float:
        """The clock a host-side deadline is measured on (cpmg.acquire_scan's reload check): the
        virtual clock, where on the device it is the wall clock."""
        return self.clock_s

    def sleep(self, seconds: float) -> None:
        """A virtual clock for the device layer's settling waits."""
        self.clock_s += seconds
        self.timeline.append(("sleep", seconds))

    def _error(self, erc: int, msg: str) -> bool:
        self._last_error = (erc, msg)
        return False

    def _h(self, hdwf: Any) -> _Handle | None:
        return self.handles.get(_val(hdwf))

    # --- system --------------------------------------------------------------------------
    def _FDwfGetLastError(self, perc: Any) -> bool:
        _out(perc, self._last_error[0])
        return True

    def _FDwfGetLastErrorMsg(self, buf: Any) -> bool:
        _out_str(buf, self._last_error[1])
        return True

    def _FDwfGetVersion(self, buf: Any) -> bool:
        _out_str(buf, self.version)
        return True

    def _FDwfParamSet(self, param: Any, value: Any) -> bool:
        self.params[_val(param)] = _val(value)
        return True

    # --- enumeration ---------------------------------------------------------------------
    def _FDwfEnum(self, _filter: Any, pcount: Any) -> bool:
        _out(pcount, len(self.devices))
        return True

    def _dev(self, idx: Any) -> MockDeviceSpec | None:
        i = _val(idx)
        return self.devices[i] if 0 <= i < len(self.devices) else None

    def _FDwfEnumDeviceType(self, idx: Any, pid: Any, pver: Any) -> bool:
        d = self._dev(idx)
        if d is None:
            return self._error(0x10, "device index out of range")
        _out(pid, d.devid)
        _out(pver, d.devver)
        return True

    def _FDwfEnumDeviceIsOpened(self, idx: Any, pused: Any) -> bool:
        d = self._dev(idx)
        if d is None:
            return self._error(0x10, "device index out of range")
        mine = any(h.device_index == _val(idx) for h in self.handles.values())
        _out(pused, int(d.opened_elsewhere or mine))
        return True

    def _FDwfEnumDeviceName(self, idx: Any, buf: Any) -> bool:
        d = self._dev(idx)
        if d is None:
            return self._error(0x10, "device index out of range")
        _out_str(buf, d.name)
        return True

    def _FDwfEnumSN(self, idx: Any, buf: Any) -> bool:
        d = self._dev(idx)
        if d is None:
            return self._error(0x10, "device index out of range")
        _out_str(buf, d.serial)
        return True

    def _FDwfEnumConfig(self, idx: Any, pcount: Any) -> bool:
        d = self._dev(idx)
        if d is None:
            return self._error(0x10, "device index out of range")
        self._enum_config_device = _val(idx)
        _out(pcount, len(d.configs))
        return True

    def _FDwfEnumConfigInfo(self, icfg: Any, info: Any, pv: Any) -> bool:
        d = self.devices[self._enum_config_device]
        i, what = _val(icfg), _val(info)
        if not 0 <= i < len(d.configs):
            return self._error(0x10, "configuration index out of range")
        ai, ao, di, do = d.configs[i]
        table = {
            api.DECI_ANALOG_IN_CHANNEL_COUNT: 2, api.DECI_ANALOG_OUT_CHANNEL_COUNT: 2,
            api.DECI_ANALOG_IO_CHANNEL_COUNT: 4, api.DECI_DIGITAL_IN_CHANNEL_COUNT: 16,
            api.DECI_DIGITAL_OUT_CHANNEL_COUNT: 16, api.DECI_DIGITAL_IO_CHANNEL_COUNT: 16,
            api.DECI_ANALOG_IN_BUFFER_SIZE: ai, api.DECI_ANALOG_OUT_BUFFER_SIZE: ao,
            api.DECI_DIGITAL_IN_BUFFER_SIZE: di, api.DECI_DIGITAL_OUT_BUFFER_SIZE: do,
        }
        if what not in table:
            return self._error(0x11, "unknown DwfEnumConfigInfo")
        _out(pv, table[what])
        return True

    # --- device --------------------------------------------------------------------------
    def _FDwfDeviceConfigOpen(self, idx: Any, icfg: Any, phdwf: Any) -> bool:
        d = self._dev(idx)
        if d is None:
            _out(phdwf, api.HDWF_NONE)
            return self._error(0x10, "device index out of range")
        if d.opened_elsewhere or any(h.device_index == _val(idx) for h in self.handles.values()):
            _out(phdwf, api.HDWF_NONE)
            return self._error(api.DWFERC_ALREADY_OPENED, "Device already opened")
        if not 0 <= _val(icfg) < len(d.configs):
            _out(phdwf, api.HDWF_NONE)
            return self._error(0x11, "configuration index out of range")
        h = self._next_handle
        self._next_handle += 1
        self.handles[h] = _Handle(_val(idx), _val(icfg), self.params.get(api.DWF_PARAM_ON_CLOSE, 1))
        _out(phdwf, h)
        self.timeline.append(("open", _val(idx), _val(icfg)))
        return True

    def _FDwfDeviceClose(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        if h.on_close == api.ON_CLOSE_SHUTDOWN:
            h.analog_io.applied = {}
            h.digital_io.applied = {}
            h.digital_out.applied = {}
            for ao in h.analog_out.values():
                ao.applied = {}
        elif h.on_close == api.ON_CLOSE_STOP:
            h.digital_out.applied.pop("running", None)
            for ao in h.analog_out.values():
                ao.applied.pop("running", None)
        self.timeline.append(("close", h.on_close))
        del self.handles[_val(hdwf)]
        return True

    def _FDwfDeviceAutoConfigureSet(self, hdwf: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.auto_configure = _val(v)
        return True

    def _FDwfAnalogInBufferSizeInfo(self, hdwf: Any, pmin: Any, pmax: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pmin, 16)
        _out(pmax, self.devices[h.device_index].configs[h.config_index][0])
        return True

    # --- AnalogOut -----------------------------------------------------------------------
    def _ao(self, hdwf: Any, ch: Any) -> list[_Instr] | None:
        h = self._h(hdwf)
        if h is None:
            return None
        c = _val(ch)
        return list(h.analog_out.values()) if c == -1 else ([h.analog_out[c]] if c in h.analog_out else None)

    def _FDwfAnalogOutReset(self, hdwf: Any, ch: Any) -> bool:
        aos = self._ao(hdwf, ch)
        if aos is None:
            return self._error(0x11, "invalid channel")
        for a in aos:
            a.pending = {}
        return True

    def _ao_set(self, hdwf: Any, ch: Any, key: str, value: Any) -> bool:
        aos = self._ao(hdwf, ch)
        if aos is None:
            return self._error(0x11, "invalid channel")
        for a in aos:
            a.pending[key] = value
        return True

    def _FDwfAnalogOutIdleSet(self, hdwf: Any, ch: Any, idle: Any) -> bool:
        return self._ao_set(hdwf, ch, "idle", _val(idle))

    def _FDwfAnalogOutNodeEnableSet(self, hdwf: Any, ch: Any, node: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, f"node{_val(node)}_enable", _val(v))

    def _FDwfAnalogOutNodeFunctionSet(self, hdwf: Any, ch: Any, node: Any, func: Any) -> bool:
        return self._ao_set(hdwf, ch, f"node{_val(node)}_func", _val(func))

    def _FDwfAnalogOutNodeAmplitudeSet(self, hdwf: Any, ch: Any, node: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, f"node{_val(node)}_amplitude", _val(v))

    def _FDwfAnalogOutNodeOffsetSet(self, hdwf: Any, ch: Any, node: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, f"node{_val(node)}_offset", _val(v))

    def _FDwfAnalogOutConfigure(self, hdwf: Any, ch: Any, start: Any) -> bool:
        h = self._h(hdwf)
        aos = self._ao(hdwf, ch)
        if h is None or aos is None:
            return self._error(0x11, "invalid channel")
        for c, a in h.analog_out.items():
            if a in aos:
                a.applied = dict(a.pending, running=bool(_val(start)))
                self._ao_started_at.pop(c, None)
                if c == 1:
                    h.ao2_fire_at = None
                if _val(start):
                    trig = a.applied.get("trigger", api.TRIGSRC_NONE)
                    if trig == api.TRIGSRC_PC:
                        a.applied["armed"] = True
                    elif trig == api.TRIGSRC_ANALOG_OUT_2:
                        if h.ao2_fire_at is None:
                            a.applied["armed_ao2"] = True
                        elif self.clock_s <= h.ao2_fire_at:
                            self._ao_started_at[c] = h.ao2_fire_at
                    elif trig == api.TRIGSRC_DETECTOR_DIGITAL_IN:
                        fire = self.detector_fire(h)
                        if h.di_rise is None:                   # an unconfigured detector fires at once (bench S9)
                            self._ao_started_at[c] = self.clock_s
                        elif fire is None:
                            a.applied["armed_det"] = True
                        elif self.clock_s <= fire:
                            self._ao_started_at[c] = fire + self.detector_lag_s
                    else:
                        self._ao_started_at[c] = self.clock_s + float(a.applied.get("wait_s", 0.0))
                        if c == 1:
                            h.ao2_fire_at = self._ao_started_at[c]
                self.timeline.append(("analog_out", c, self.analog_out_v(_val(hdwf), c), bool(_val(start))))
        return True

    def _FDwfAnalogOutNodeDataSet(self, hdwf: Any, ch: Any, node: Any, buf: Any, n: Any) -> bool:
        k = _val(n)
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        lo, hi = self._ao_data_limits(h, _val(node))
        if not lo <= k <= hi:
            return self._error(0x11, f"{k} samples: node {_val(node)} takes {lo}..{hi}")
        data = np.ctypeslib.as_array(buf, shape=(k,)).astype(np.float64).copy()
        return self._ao_set(hdwf, ch, f"node{_val(node)}_data", np.clip(data, -1.0, 1.0))

    def _ao_data_limits(self, h: _Handle, node: int) -> tuple[int, int]:
        ao = self.devices[h.device_index].configs[h.config_index][1]
        if node == api.ANALOG_OUT_NODE_CARRIER:
            return 1, ao
        return 1, {4: 1024, 5: 8192}.get(h.config_index, 2048)     # FM/AM, as the bench AD3 lists them

    def _FDwfAnalogOutNodeDataInfo(self, hdwf: Any, ch: Any, node: Any, pmin: Any, pmax: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        lo, hi = self._ao_data_limits(h, _val(node))
        _out(pmin, lo)
        _out(pmax, hi)
        return True

    def _FDwfAnalogOutNodeFrequencyInfo(self, hdwf: Any, ch: Any, node: Any, pmin: Any, pmax: Any) -> bool:
        if self._h(hdwf) is None:
            return self._error(0x10, "invalid handle")
        _out(pmin, 1e-6)
        _out(pmax, self._sysclk())
        return True

    def _FDwfAnalogOutRunInfo(self, hdwf: Any, ch: Any, pmin: Any, pmax: Any) -> bool:
        if self._h(hdwf) is None:
            return self._error(0x10, "invalid handle")
        _out(pmin, 0.0)
        _out(pmax, 86400.0)
        return True

    def _FDwfAnalogOutWaitSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, "wait_s", float(_val(v)))

    def _FDwfAnalogOutTriggerSourceSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, "trigger", _val(v))

    def _FDwfAnalogOutStatus(self, hdwf: Any, ch: Any, psts: Any) -> bool:
        h = self._h(hdwf)
        c = _val(ch)
        if h is None or c not in h.analog_out:
            return self._error(0x11, "invalid channel")
        self.clock_s += self.status_poll_s
        a = h.analog_out[c].applied
        started = self._ao_started_at.get(c)
        if not a.get("running"):
            st = api.DWF_STATE_READY
        elif started is None or self.clock_s < started:
            st = api.DWF_STATE_ARMED
        elif a.get("run_s", 0.0) and self.clock_s >= started + float(a.get("run_s", 0.0)):
            st = api.DWF_STATE_DONE
        else:
            st = api.DWF_STATE_RUNNING
        _out(psts, st)
        return True

    def _FDwfDeviceTriggerPC(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        now = self.clock_s
        for c, a in h.analog_out.items():
            if a.applied.pop("armed", False):
                self._ao_started_at[c] = now + float(a.applied.get("wait_s", 0.0))
                if c == 1:
                    h.ao2_fire_at = self._ao_started_at[c]
        if h.ao2_fire_at is not None:
            for c, a in h.analog_out.items():
                if a.applied.pop("armed_ao2", False):
                    self._ao_started_at[c] = h.ao2_fire_at
        r = h.ai_run
        if r and r["t_trig"] is None and h.analog_in.applied.get("trigger") == api.TRIGSRC_PC:
            jitter = int(self._ai_rng.integers(0, self.ai_start_jitter_ticks + 1)) if self.ai_start_jitter_ticks else 0
            r["t_trig"] = now + jitter / self._sysclk()
            r["jitter_ticks"] = jitter
        d = h.digital_out.applied
        if d.get("armed"):
            if d.get("trigger") == api.TRIGSRC_ANALOG_OUT_2:
                if h.ao2_fire_at is not None:
                    d["armed"] = False
                    self._do_start(h, h.ao2_fire_at)
            else:
                d["armed"] = False
                self._do_start(h, now)
        fire = self.detector_fire(h)
        if fire is not None:
            for c, a in h.analog_out.items():
                if a.applied.pop("armed_det", False):
                    self._ao_started_at[c] = fire + self.detector_lag_s
        self.timeline.append(("trigger_pc", now))
        return True

    def w1_volts(self, hdwf: int, t: np.ndarray) -> np.ndarray:
        """W1's output at times ``t`` (s) after it started: the carrier node (sine, custom period or
        custom pattern) times the AM node's multiplier, over the run; the idle level outside it."""
        a = self.handles[hdwf].analog_out[0].applied
        t = np.asarray(t, dtype=np.float64)
        car, am = api.ANALOG_OUT_NODE_CARRIER, api.ANALOG_OUT_NODE_AM
        idle = self.analog_out_v(hdwf, 0)
        func = a.get(f"node{car}_func", api.FUNC_DC)
        f = float(a.get(f"node{car}_frequency", 1000.0))
        amp = float(a.get(f"node{car}_amplitude", 0.0))
        off = float(a.get(f"node{car}_offset", 0.0))
        data = a.get(f"node{car}_data")
        if func == api.FUNC_SINE:
            shape = np.sin(2 * np.pi * f * t)
        elif func == api.FUNC_CUSTOM_PATTERN and data is not None:
            shape = data[_index(t * f) % len(data)]
        elif func == api.FUNC_CUSTOM and data is not None:
            shape = data[_index(t * f * len(data)) % len(data)]
        else:
            shape = np.zeros(len(t))
        if a.get(f"node{am}_enable"):
            g = a.get(f"node{am}_data")
            fa = float(a.get(f"node{am}_frequency", 1000.0))
            if a.get(f"node{am}_func") == api.FUNC_CUSTOM and g is not None:
                gv = g[_index(t * fa * len(g)) % len(g)]
            elif a.get(f"node{am}_func") == api.FUNC_CUSTOM_PATTERN and g is not None:
                gv = g[_index(t * fa) % len(g)]
            else:
                gv = np.zeros(len(t))
            pct = float(a.get(f"node{am}_offset", 0.0)) + float(a.get(f"node{am}_amplitude", 0.0)) * gv
            shape = shape * (1.0 + pct / 100.0 + self.w1_am_floor)
        v = amp * shape + off
        run = float(a.get("run_s", 0.0))
        inside = (t >= 0) & ((t < run) if run > 0 else True)
        return np.where(inside, v, idle)

    def _FDwfAnalogOutNodeFrequencySet(self, hdwf: Any, ch: Any, node: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, f"node{_val(node)}_frequency", _val(v))

    def _FDwfAnalogOutNodeFrequencyGet(self, hdwf: Any, ch: Any, node: Any, pv: Any) -> bool:
        aos = self._ao(hdwf, ch)
        if aos is None:
            return self._error(0x11, "invalid channel")
        _out(pv, float(aos[0].pending.get(f"node{_val(node)}_frequency", 1000.0)))
        return True

    def _FDwfAnalogOutRunSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, "run_s", _val(v))

    def _FDwfAnalogOutRepeatSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ao_set(hdwf, ch, "repeat", _val(v))

    def analog_out_v(self, hdwf: int, ch: int) -> float:
        """The idle output voltage of an AnalogOut channel as applied (0 V when never configured)."""
        a = self.handles[hdwf].analog_out[ch].applied
        if not a or a.get("idle", api.ANALOG_OUT_IDLE_OFFSET) == api.ANALOG_OUT_IDLE_DISABLE:
            return 0.0
        return float(a.get(f"node{api.ANALOG_OUT_NODE_CARRIER}_offset", 0.0))

    # --- AnalogIn (record mode) ----------------------------------------------------------
    def _ai_set(self, hdwf: Any, key: str, value: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.analog_in.pending[key] = value
        return True

    def _ai_get(self, h: _Handle, key: str, default: Any) -> Any:
        return h.analog_in.pending.get(key, h.analog_in.applied.get(key, default))

    def _FDwfAnalogInReset(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.analog_in.pending = {}
        h.ai_run = {}
        return True

    def _FDwfAnalogInChannelCounts(self, hdwf: Any, preal: Any, pfilter: Any, ptotal: Any) -> bool:
        if self._h(hdwf) is None:
            return self._error(0x10, "invalid handle")
        _out(preal, 2)                  # as the bench AD3: CH1, CH2; two filter channels; W1, W2, V+, V-
        _out(pfilter, 2)
        _out(ptotal, 8)
        return True

    def _FDwfAnalogInChannelEnableSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ai_set(hdwf, f"ch{_val(ch)}_enable", _val(v))

    def _FDwfAnalogInChannelRangeSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ai_set(hdwf, f"ch{_val(ch)}_range", 5.0 if _val(v) <= 5.0 else 50.0)

    def _FDwfAnalogInChannelOffsetSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ai_set(hdwf, f"ch{_val(ch)}_offset", float(_val(v)))

    def _FDwfAnalogInChannelFilterSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        return self._ai_set(hdwf, f"ch{_val(ch)}_filter", _val(v))

    def _sysclk(self) -> float:
        return float(self.params.get(api.DWF_PARAM_FREQUENCY, 100_000_000))

    def _FDwfAnalogInFrequencyInfo(self, hdwf: Any, pmin: Any, pmax: Any) -> bool:
        if self._h(hdwf) is None:
            return self._error(0x10, "invalid handle")
        _out(pmin, self._sysclk() / 2 ** 31)
        _out(pmax, self._sysclk())
        return True

    def _FDwfAnalogInFrequencySet(self, hdwf: Any, v: Any) -> bool:
        n = max(1, round(self._sysclk() / float(_val(v))))
        return self._ai_set(hdwf, "fs", self._sysclk() / n)

    def _FDwfAnalogInFrequencyGet(self, hdwf: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, float(self._ai_get(h, "fs", self._sysclk())))
        return True

    def _FDwfAnalogInChannelRangeGet(self, hdwf: Any, ch: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, float(self._ai_get(h, f"ch{_val(ch)}_range", 5.0)))
        return True

    def _FDwfAnalogInChannelOffsetGet(self, hdwf: Any, ch: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, float(self._ai_get(h, f"ch{_val(ch)}_offset", 0.0)))
        return True

    def _FDwfAnalogInAcquisitionModeSet(self, hdwf: Any, v: Any) -> bool:
        return self._ai_set(hdwf, "mode", _val(v))

    def _FDwfAnalogInBufferSizeSet(self, hdwf: Any, v: Any) -> bool:
        return self._ai_set(hdwf, "buffer", int(_val(v)))

    def _FDwfAnalogInStatusData(self, hdwf: Any, ch: Any, buf: Any, n: Any) -> bool:
        """Single mode: the buffer's samples, in volts (as ``_ai_volts`` makes them)."""
        h = self._h(hdwf)
        if h is None or not h.ai_run.get("single"):
            return self._error(0x11, "no single-mode buffer")
        k = int(_val(n))
        v = self._ai_volts(h, int(_val(ch)), np.arange(k, dtype=np.int64), h.ai_run["fs"])
        np.ctypeslib.as_array(buf, shape=(k,))[:] = v
        return True

    def _FDwfAnalogInRecordLengthSet(self, hdwf: Any, v: Any) -> bool:
        return self._ai_set(hdwf, "length_s", float(_val(v)))

    def _FDwfAnalogInRecordLengthGet(self, hdwf: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, float(self._ai_get(h, "length_s", 0.0)))
        return True

    def _FDwfAnalogInTriggerSourceSet(self, hdwf: Any, v: Any) -> bool:
        return self._ai_set(hdwf, "trigger", _val(v))

    def _FDwfAnalogInTriggerPositionSet(self, hdwf: Any, v: Any) -> bool:
        return self._ai_set(hdwf, "trigger_position_s", float(_val(v)))

    def _FDwfAnalogInConfigure(self, hdwf: Any, reconfigure: Any, start: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        if _val(reconfigure) or not h.analog_in.applied:
            h.analog_in.applied = dict(h.analog_in.applied, **h.analog_in.pending)
        if _val(start):
            a = h.analog_in.applied
            if a.get("mode") == api.ACQMODE_SINGLE:     # one buffer, taken at once (no trigger modelled)
                fs = float(a.get("fs", self._sysclk()))
                n = int(a.get("buffer", 8192))
                h.ai_run = {"single": True, "fs": fs, "n": n, "t_trig": self.clock_s, "t_start": self.clock_s}
                self.clock_s += n / fs
                return True
            if a.get("mode") != api.ACQMODE_RECORD:
                return self._error(0x11, "the mock models record and single modes only")
            fs = float(a.get("fs", self._sysclk()))
            h.ai_run = {"fs": fs, "expected": int(round(float(a.get("length_s", 0.0)) * fs)), "next": 0,
                        "t_start": self.clock_s, "t_trig": None if a.get("trigger", 0) else self.clock_s,
                        "idx": np.zeros(0, np.int64), "lost": 0, "corrupt": 0, "done": False}
            self.timeline.append(("analog_in", "start", fs))
        return True

    def _ai_volts(self, h: _Handle, ch: int, n: np.ndarray, fs: float) -> np.ndarray:
        if self.ai_signal is not None:
            v = np.asarray(self.ai_signal(ch, n, fs), dtype=np.float64)
        else:
            v = np.zeros(len(n))
            w1 = h.analog_out[0].applied
            # CH1 through the bench's loopback cable, and channel 4, W1's on-device loopback
            if ch in (0, 4) and w1.get("running") and 0 in self._ao_started_at:
                t0 = self._ao_started_at[0] - h.ai_run["t_trig"]
                hdwf = next(k for k, v_ in self.handles.items() if v_ is h)
                car = api.ANALOG_OUT_NODE_CARRIER
                if ch == 0 and self.ai_ch1_transfer is not None and w1.get(f"node{car}_func") == api.FUNC_SINE:
                    f = float(w1.get(f"node{car}_frequency", 0.0))
                    hh = complex(self.ai_ch1_transfer(f))
                    t = n / fs - t0
                    v = float(w1.get(f"node{car}_amplitude", 0.0)) * abs(hh) * np.sin(2 * np.pi * f * t + np.angle(hh))
                else:
                    v = self.w1_volts(hdwf, n / fs - t0) * (self.ai_loop_gain if ch == 0 else 1.0)
        if self.ai_noise_v:
            v = v + self._ai_rng.normal(0.0, self.ai_noise_v, len(n))
        return v

    def _FDwfAnalogInStatus(self, hdwf: Any, read: Any, psts: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        r = h.ai_run
        if not r:
            _out(psts, api.DWF_STATE_READY)
            return True
        if r.get("single"):
            self.clock_s += self.ai_poll_s
            _out(psts, api.DWF_STATE_DONE)
            return True
        # Polling costs device time, except while a record armed on W2's start waits for a W1 the host
        # has not yet re-armed for it: on the device the host's reload takes its own wall-clock time,
        # which this virtual clock does not model, so the reader's polls must not race past the gap.
        w1 = h.analog_out[0].applied
        timed = (api.TRIGSRC_ANALOG_OUT_2, api.TRIGSRC_DETECTOR_DIGITAL_IN)
        held = (h.analog_in.applied.get("trigger") in timed
                and (r["t_trig"] is None or self.clock_s < r["t_trig"])
                and not (w1.get("running") and w1.get("trigger") == h.analog_in.applied.get("trigger")))
        if not held:
            self.clock_s += self.ai_poll_s
        if r["t_trig"] is None:
            started = self._ao_started_at.get(0)
            trig = h.analog_in.applied.get("trigger")
            if (trig == api.TRIGSRC_ANALOG_OUT_1 and started is not None
                    and started >= r["t_start"] and h.analog_out[0].applied.get("running")):
                r["t_trig"] = started
            elif trig == api.TRIGSRC_ANALOG_OUT_2 and h.ao2_fire_at is not None and h.ao2_fire_at >= r["t_start"]:
                jitter = int(self._ai_rng.integers(0, self.ai_start_jitter_ticks + 1)) if self.ai_start_jitter_ticks else 0
                r["t_trig"] = h.ao2_fire_at - self.ai_ao2_lead_s + jitter / self._sysclk()
            elif trig == api.TRIGSRC_DETECTOR_DIGITAL_IN and self.detector_fire(h) is not None \
                    and self.detector_fire(h) >= r["t_start"]:
                jitter = int(self._ai_rng.integers(0, self.ai_start_jitter_ticks + 1)) if self.ai_start_jitter_ticks else 0
                r["t_trig"] = (self.detector_fire(h) + self.detector_lag_s - self.ai_detector_lead_s
                               + jitter / self._sysclk())
            else:
                _out(psts, api.DWF_STATE_ARMED)
                return True
        total = max(r["next"], min(r["expected"], int((self.clock_s - r["t_trig"]) * r["fs"])))
        keep = np.arange(r["next"], total, dtype=np.int64)
        lost = corrupt = 0
        for at in self.ai_drop_pages:                   # vanish, unreported
            keep = keep[(keep < at) | (keep >= at + 65536)]
        for at, n in self.ai_lost.items():              # vanish, reported
            if r["next"] <= at < total:
                lost += n
            keep = keep[(keep < at) | (keep >= at + n)]
        for at, n in self.ai_corrupt.items():
            if r["next"] <= at < total:
                corrupt += n
        r.update(next=total, idx=keep, lost=lost, corrupt=corrupt)
        if total >= r["expected"] and len(keep) == 0:
            r["done"] = True
        _out(psts, api.DWF_STATE_DONE if r["done"] else api.DWF_STATE_RUNNING)
        return True

    def _FDwfAnalogInStatusRecord(self, hdwf: Any, pavail: Any, plost: Any, pcorrupt: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        r = h.ai_run
        _out(pavail, int(len(r.get("idx", ()))))
        _out(plost, int(r.get("lost", 0)))
        _out(pcorrupt, int(r.get("corrupt", 0)))
        if r and r["next"] >= r["expected"] and len(r["idx"]) == 0:
            r["done"] = True
        return True

    def _FDwfAnalogInStatusData16(self, hdwf: Any, ch: Any, buf: Any, first: Any, n: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        r, c, i0, k = h.ai_run, _val(ch), _val(first), _val(n)
        idx = r["idx"][i0:i0 + k]
        if len(idx) != k:
            return self._error(0x11, "more samples asked for than are available")
        a = h.analog_in.applied
        rng, off = float(a.get(f"ch{c}_range", 5.0)), float(a.get(f"ch{c}_offset", 0.0))
        codes = np.clip(np.round((self._ai_volts(h, c, idx, r["fs"]) - off) / rng * 65536), -32768, 32767)
        np.ctypeslib.as_array(buf, shape=(k,))[:] = codes.astype(np.int16)
        if c == 0 and i0 + k >= len(r["idx"]) and r["next"] >= r["expected"]:
            pass
        return True

    # --- AnalogIO ------------------------------------------------------------------------
    def _FDwfAnalogIOReset(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.analog_io.pending = {}
        return True

    def _FDwfAnalogIOEnableSet(self, hdwf: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.analog_io.pending["master"] = _val(v)
        return True

    def _FDwfAnalogIOChannelNodeSet(self, hdwf: Any, ch: Any, node: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.analog_io.pending[(_val(ch), _val(node))] = _val(v)
        return True

    def _FDwfAnalogIOConfigure(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        was = self.vplus_v(_val(hdwf))
        h.analog_io.applied = dict(h.analog_io.pending)
        now = self.vplus_v(_val(hdwf))
        if now and not was:
            self._vplus_on_at = self.clock_s
        self.timeline.append(("vplus", now))
        self.timeline.append(("vminus", self.vminus_v(_val(hdwf))))
        return True

    def _supply_v(self, hdwf: int, ch: int) -> float:
        a = self.handles[hdwf].analog_io.applied
        on = a.get("master", 0) and a.get((ch, 0), 0)
        return float(a.get((ch, 1), 0.0)) if on else 0.0

    def vplus_v(self, hdwf: int) -> float:
        """V+ as applied: its set voltage when the channel and the master enable are both on."""
        return self._supply_v(hdwf, 0)

    def vminus_v(self, hdwf: int) -> float:
        """V- as applied, the same way (channel 1); it ramps with V+ (enabled in the same configure)."""
        return self._supply_v(hdwf, 1)

    def _FDwfAnalogIOStatus(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        v = self.vplus_v(_val(hdwf))
        vm = self.vminus_v(_val(hdwf))
        if self._vplus_on_at is not None and self.vplus_rise_s > 0:
            ramp = min(1.0, (self.clock_s - self._vplus_on_at) / self.vplus_rise_s)
            v, vm = v * ramp, vm * ramp
        h.io_status = {
            (0, 1): v + (self.vplus_error_v if v else 0.0),
            (0, 2): self.vplus_load_a if v else 0.0,
            (1, 1): vm + (self.vminus_error_v if vm else 0.0),
            (1, 2): 0.0,
            (2, 2): self.USB_V,
            (2, 3): self.USB_IDLE_A + (self.USB_VPLUS_LOAD_A if v else 0.0),
        }
        return True

    def _FDwfAnalogIOChannelNodeStatus(self, hdwf: Any, ch: Any, node: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, h.io_status.get((_val(ch), _val(node)), 0.0))
        return True

    # --- DigitalIO -----------------------------------------------------------------------
    def _FDwfDigitalIOReset(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_io.pending = {}
        return True

    def _FDwfDigitalIOOutputEnableSet(self, hdwf: Any, mask: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_io.pending["enable"] = _val(mask)
        return True

    def _FDwfDigitalIOOutputSet(self, hdwf: Any, value: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_io.pending["output"] = _val(value)
        return True

    def _FDwfDigitalIOConfigure(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_io.applied = dict(h.digital_io.pending)
        self.timeline.append(("digital_io", h.digital_io.applied.get("enable", 0), h.digital_io.applied.get("output", 0)))
        return True

    def pin_levels(self, hdwf: int) -> int:
        """What each DIO pin carries now, by the bench AD3's rules (2026-10-20): a pin DigitalIO enables
        carries DigitalIO's value; one it does not enable carries DigitalOut's channel if DigitalIO's
        value for it is 0 and DigitalOut enables that channel (its pattern while running, else its idle
        level, "init" being the pattern's first bit); otherwise it reads 0 (undriven, or held off by a
        DigitalIO value of 1)."""
        h = self.handles[hdwf]
        en = h.digital_io.applied.get("enable", 0)
        out = h.digital_io.applied.get("output", 0)
        level = out & en
        d = h.digital_out.applied
        chans = d.get("channels", {})
        running = d.get("started_at") is not None and d.get("running") and self.do_runs
        drive = self.digital_out_levels(np.array([self.clock_s]), tuple(range(16))) if running else {}
        for ch in range(16):
            if en >> ch & 1 or out >> ch & 1 or not chans.get(ch, {}).get("enable"):
                continue
            if running and (not d["run_s"] or self.clock_s < d["started_at"] + d["run_s"]):
                v = int(drive[ch][0])
            else:
                idle = d.get("idle", {}).get(ch, api.DIGITAL_OUT_IDLE_INIT)
                data = chans[ch].get("data")
                v = 1 if idle == api.DIGITAL_OUT_IDLE_HIGH else (int(data[0]) if idle == api.DIGITAL_OUT_IDLE_INIT and data is not None else 0)
            level |= v << ch
        return level

    def _FDwfDigitalIOStatus(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.io_status["dio"] = self.pin_levels(_val(hdwf))
        return True

    def _FDwfDigitalIOInputStatus(self, hdwf: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, h.io_status.get("dio", 0))
        return True

    # --- DigitalOut ----------------------------------------------------------------------
    def _FDwfDigitalOutReset(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_out.pending = {"idle": {}}
        return True

    def _FDwfDigitalOutIdleSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        if not 0 <= _val(ch) < 16:
            return self._error(0x11, "invalid channel")
        h.digital_out.pending.setdefault("idle", {})[_val(ch)] = _val(v)
        return True

    def _FDwfDigitalOutConfigure(self, hdwf: Any, start: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        pend = h.digital_out.pending
        h.digital_out.applied = {"idle": dict(pend.get("idle", {})), "running": bool(_val(start)),
                                 "channels": {c: dict(v) for c, v in pend.get("channels", {}).items()},
                                 "run_s": float(pend.get("run_s", 0.0)), "repeat": int(pend.get("repeat", 0)),
                                 "trigger": pend.get("trigger", api.TRIGSRC_NONE), "armed": False, "started_at": None}
        if _val(start):
            trig = h.digital_out.applied["trigger"]
            if trig == api.TRIGSRC_PC:
                h.digital_out.applied["armed"] = True
            elif trig == api.TRIGSRC_ANALOG_OUT_2:
                if h.ao2_fire_at is None:
                    h.digital_out.applied["armed"] = True
                elif self.clock_s <= h.ao2_fire_at:
                    self._do_start(h, h.ao2_fire_at)
            else:
                self._do_start(h, self.clock_s)
        self.timeline.append(("digital_out", dict(h.digital_out.applied["idle"]), bool(_val(start))))
        return True

    def _do_start(self, h: _Handle, at: float) -> None:
        d = h.digital_out.applied
        d["started_at"] = at
        self.do_runs.append({"start": at, "run_s": d["run_s"], "idle": dict(d["idle"]),
                             "channels": {c: dict(v) for c, v in d["channels"].items()}})

    def _do_chan(self, hdwf: Any, ch: Any) -> dict | None:
        h = self._h(hdwf)
        if h is None or not 0 <= _val(ch) < 16:
            return None
        return h.digital_out.pending.setdefault("channels", {}).setdefault(_val(ch), {})

    def _FDwfDigitalOutEnableSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        c = self._do_chan(hdwf, ch)
        if c is None:
            return self._error(0x11, "invalid channel")
        c["enable"] = bool(_val(v))
        return True

    def _FDwfDigitalOutTypeSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        c = self._do_chan(hdwf, ch)
        if c is None:
            return self._error(0x11, "invalid channel")
        c["type"] = _val(v)
        return True

    def _FDwfDigitalOutDividerSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        c = self._do_chan(hdwf, ch)
        if c is None or _val(v) < 1:
            return self._error(0x11, "invalid channel or divider")
        c["divider"] = int(_val(v))
        return True

    def _FDwfDigitalOutDataSet(self, hdwf: Any, ch: Any, buf: Any, nbits: Any) -> bool:
        c = self._do_chan(hdwf, ch)
        k = int(_val(nbits))
        h = self._h(hdwf)
        if c is None:
            return self._error(0x11, "invalid channel")
        if not 1 <= k <= self.devices[h.device_index].configs[h.config_index][3]:
            return self._error(0x11, f"{k} bits: the DigitalOut buffer is smaller")
        raw = np.frombuffer(bytes(buf)[: (k + 7) // 8], dtype=np.uint8)
        c["data"] = np.unpackbits(raw, bitorder="little")[:k].copy()
        return True

    def _FDwfDigitalOutRepetitionSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        c = self._do_chan(hdwf, ch)
        if c is None:
            return self._error(0x11, "invalid channel")
        c["repetition"] = int(_val(v))
        return True

    def _FDwfDigitalOutDividerInitSet(self, hdwf: Any, ch: Any, v: Any) -> bool:
        c = self._do_chan(hdwf, ch)
        if c is None:
            return self._error(0x11, "invalid channel")
        c["init"] = int(_val(v))
        return True

    # --- DigitalIn: only its trigger detector -----------------------------------------------
    def _FDwfDigitalInReset(self, hdwf: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.di_rise, h.di_pending = None, {}
        return True

    def _FDwfDigitalInTriggerSet(self, hdwf: Any, low: Any, high: Any, rise: Any, fall: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        if _val(low) or _val(high) or _val(fall):
            return self._error(0x11, "the mock's detector models rising edges only")
        h.di_pending["rise"] = int(_val(rise))
        return True

    def _FDwfDigitalInConfigure(self, hdwf: Any, reconfigure: Any, start: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        if _val(reconfigure) and "rise" in h.di_pending:
            h.di_rise = h.di_pending["rise"]
        return True

    def detector_fire(self, h: _Handle) -> float | None:
        """When DigitalIn's detector fires: the first rising edge, on a line in its mask, of the
        DigitalOut run that is playing (None before that run starts, or with no such edge)."""
        d = h.digital_out.applied
        if not h.di_rise or d.get("started_at") is None or not d.get("running"):
            return None
        clk = self._sysclk()
        best = None
        for line, c in d["channels"].items():
            if not (h.di_rise >> line) & 1 or not c.get("enable") or "data" not in c:
                continue
            bits, div = c["data"], c.get("divider", 1)
            first = c.get("init") or div
            idle = 1 if d["idle"].get(line) == api.DIGITAL_OUT_IDLE_HIGH else 0
            prev = idle
            for i in range(2 * len(bits)):
                b = bits[i % len(bits)]
                if prev == 0 and b == 1:
                    t = d["started_at"] + (0 if i == 0 else first + (i - 1) * div) / clk
                    if not d["run_s"] or t < d["started_at"] + d["run_s"]:
                        best = t if best is None else min(best, t)
                    break
                prev = b
        return best

    def _FDwfDigitalOutRunSet(self, hdwf: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_out.pending["run_s"] = float(_val(v))
        return True

    def _FDwfDigitalOutRepeatSet(self, hdwf: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_out.pending["repeat"] = int(_val(v))
        return True

    def _FDwfDigitalOutTriggerSourceSet(self, hdwf: Any, v: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        h.digital_out.pending["trigger"] = _val(v)
        return True

    def _FDwfDigitalOutInternalClockInfo(self, hdwf: Any, pv: Any) -> bool:
        if self._h(hdwf) is None:
            return self._error(0x10, "invalid handle")
        _out(pv, self._sysclk())
        return True

    def _FDwfDigitalOutDividerInfo(self, hdwf: Any, ch: Any, pmin: Any, pmax: Any) -> bool:
        if self._h(hdwf) is None:
            return self._error(0x10, "invalid handle")
        _out(pmin, 1)
        _out(pmax, 2 ** 31)
        return True

    def _FDwfDigitalOutDataInfo(self, hdwf: Any, ch: Any, pv: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        _out(pv, self.devices[h.device_index].configs[h.config_index][3])
        return True

    def _FDwfDigitalOutStatus(self, hdwf: Any, psts: Any) -> bool:
        h = self._h(hdwf)
        if h is None:
            return self._error(0x10, "invalid handle")
        self.clock_s += self.status_poll_s
        d = h.digital_out.applied
        if not d.get("running"):
            st = api.DWF_STATE_READY
        elif d.get("armed"):
            st = api.DWF_STATE_ARMED
        elif d.get("started_at") is not None and d["run_s"] and self.clock_s >= d["started_at"] + d["run_s"]:
            st = api.DWF_STATE_DONE
        else:
            st = api.DWF_STATE_RUNNING
        _out(psts, st)
        return True

    def digital_out_levels(self, t: np.ndarray, lines: tuple[int, ...]) -> dict[int, np.ndarray]:
        """The level each DigitalOut line drives at absolute mock times ``t`` (s), from the runs in
        ``do_runs``: inside a run a custom channel plays its bits, looping (or its repetition count of
        times, then holding its first bit: bench AD3, 2026-10-20, spikes/s9_do_timer_bench.py); outside every run, and on a channel the
        run does not enable, the run's idle level (high = 1, else 0)."""
        t = np.asarray(t, dtype=np.float64)
        clk = self._sysclk()
        out = {}
        for line in lines:
            v = np.zeros(len(t), np.uint8)
            for run in self.do_runs:                    # later runs override earlier ones from their start
                after = t >= run["start"]
                idle = 1 if run["idle"].get(line) == api.DIGITAL_OUT_IDLE_HIGH else 0
                v[after] = idle
                c = run["channels"].get(line, {})
                if c.get("enable") and c.get("type") == api.DIGITAL_OUT_TYPE_CUSTOM and "data" in c:
                    dt = t - run["start"]
                    inside = (dt >= 0) & ((dt < run["run_s"]) if run["run_s"] else True)
                    div, init = c.get("divider", 1), c.get("init", 0)
                    ticks = dt[inside] * clk
                    if init:                            # the first bit lasts init ticks (bench S9)
                        raw = np.where(ticks < init, 0, 1 + _index((ticks - init) / div))
                    else:
                        raw = _index(ticks / div)
                    rep = c.get("repetition", 0)
                    playing = raw < rep * len(c["data"]) if rep else np.ones(len(raw), bool)
                    idx = np.flatnonzero(inside)
                    v[idx[playing]] = c["data"][raw[playing] % len(c["data"])]
                    v[idx[~playing]] = c["data"][0]
            out[line] = v
        return out


# --- ctypes helpers ----------------------------------------------------------------------
def _index(x: np.ndarray) -> np.ndarray:
    """floor() of a sample position that is meant to be exact: n / fs * f_sys lands a hair under a
    whole tick for some n, which would read the previous sample of a pattern."""
    return np.floor(x + 1e-6).astype(np.int64)


def _val(a: Any) -> Any:
    """The Python value of an argument (a ctypes scalar's .value; byref targets as-is)."""
    if isinstance(a, ctypes._SimpleCData):
        return a.value
    return a


def _out(p: Any, value: Any) -> None:
    """Write through an output pointer: byref(x), pointer(x) or None (NULL, ignored)."""
    if p is None:
        return
    if isinstance(p, ctypes._SimpleCData):     # ctypes passes a bare instance by reference
        p.value = value
        return
    target = getattr(p, "_obj", None)
    if target is None:
        target = p.contents
    target.value = value


def _out_str(buf: Any, s: str) -> None:
    raw = s.encode("ascii", errors="replace")[: ctypes.sizeof(buf) - 1]
    buf.value = raw
