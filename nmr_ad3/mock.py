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
  the V+ readback (a sagging or shorted supply).

Assumptions, to check on the bench (S1): when a pin is enabled in DigitalIO, DigitalIO sets it;
otherwise a configured DigitalOut idle level does; otherwise it reads 0 (the AFE pulls the gradient
lines down; the others read whatever the far side drives, taken as 0).  The AnalogIO channel and
node layout is the bench AD3's (see ``hardware.py``).  V+ ramps linearly to its set voltage over
``vplus_rise_s`` after it is applied (the bench AD3 reached 4.995 V within 0.2 s).
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
from typing import Any, Callable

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
                self.timeline.append(("analog_out", c, self.analog_out_v(_val(hdwf), c), bool(_val(start))))
        return True

    def analog_out_v(self, hdwf: int, ch: int) -> float:
        """The idle output voltage of an AnalogOut channel as applied (0 V when never configured)."""
        a = self.handles[hdwf].analog_out[ch].applied
        if not a or a.get("idle", api.ANALOG_OUT_IDLE_OFFSET) == api.ANALOG_OUT_IDLE_DISABLE:
            return 0.0
        return float(a.get(f"node{api.ANALOG_OUT_NODE_CARRIER}_offset", 0.0))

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
        """What each DIO pin carries now (see the module docstring for the assumptions)."""
        h = self.handles[hdwf]
        en = h.digital_io.applied.get("enable", 0)
        out = h.digital_io.applied.get("output", 0)
        level = out & en
        idle = h.digital_out.applied.get("idle", {})
        for ch, v in idle.items():
            if not en >> ch & 1 and v == api.DIGITAL_OUT_IDLE_HIGH:
                level |= 1 << ch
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
        h.digital_out.applied = {"idle": dict(h.digital_out.pending.get("idle", {})), "running": bool(_val(start))}
        self.timeline.append(("digital_out", dict(h.digital_out.applied["idle"]), bool(_val(start))))
        return True


# --- ctypes helpers ----------------------------------------------------------------------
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
