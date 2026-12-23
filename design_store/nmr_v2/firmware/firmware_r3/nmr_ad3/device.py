"""The AD3 device layer: open into a safe state, hold it, and return to it on close or on error.

    from nmr_ad3 import AD3
    with AD3() as ad3:              # opened, safe state driven and verified
        print(ad3.info, ad3.status())
    # closed: DIO released, V+ off, outputs at 0 V, device shut down

Opening, in this order (each step's reason in ``hardware.py``):

1. ``DwfParamOnClose`` = shutdown, so that a crash or a lost USB link leaves the supplies and
   outputs off, not running; and the system clock (``DwfParamFrequency``) to 125 MHz, so AnalogIn
   runs at up to 125 MS/s with rates 125/N.  The AD3 defaults to 100 MHz, and the setting persists
   from one program to the next (found on the bench, Software scope F4), so it is set every time;
2. refuse a device another program holds (the WaveForms GUI and Python cannot share it) or one
   that is not an AD3;
3. open the chosen buffer configuration with AutoConfigure off: nothing changes on the pins until
   an instrument's ``Configure`` is called;
4. W1 and W2 to 0 V; DigitalOut stopped with each AFE line's idle level at its safe level;
5. V+ to 5.0 V, then poll its readback until it has ramped into tolerance (about 0.2 s);
6. only then drive the six AFE lines to their safe levels with DigitalIO, and read them back.

Closing reverses 4-6: put every AFE line at high impedance (DigitalIO released and DigitalOut
idle Z; the AFE's own defaults are the same safe levels), then turn V+ off, so no line held high
back-powers an unpowered input; then W1/W2 to 0 V, and close.  Every step is attempted even if an earlier one fails,
and an open device is closed at interpreter exit.
"""

from __future__ import annotations

import atexit
import ctypes
import time
import weakref
from ctypes import byref, c_double, c_int, c_uint, create_string_buffer
from dataclasses import dataclass
from typing import Any, Callable

from . import dwf_api as api
from . import hardware as hw


class DeviceError(RuntimeError):
    """The device cannot be used as asked (absent, held elsewhere, not an AD3, unsafe)."""


class SafeStateError(DeviceError):
    """The safe state could not be established or verified."""


@dataclass(frozen=True)
class BufferConfig:
    index: int
    analog_in: int
    analog_out: int
    digital_in: int
    digital_out: int


@dataclass(frozen=True)
class DeviceInfo:
    name: str
    serial: str
    devid: int
    config: BufferConfig
    dwf_version: str
    system_clock_hz: int


@dataclass(frozen=True)
class Status:
    vplus_v: float
    vplus_a: float
    vminus_v: float
    vminus_a: float
    usb_v: float
    usb_a: float
    dio_levels: dict[str, int]


def list_configs(dwf: Any, device_index: int = 0) -> list[BufferConfig]:
    """The device's buffer configurations (FDwfEnumConfig / FDwfEnumConfigInfo)."""
    n = c_int()
    api.check(dwf, dwf.FDwfEnumConfig(c_int(device_index), byref(n)), "FDwfEnumConfig")
    out = []
    for i in range(n.value):
        sizes = []
        for info in (api.DECI_ANALOG_IN_BUFFER_SIZE, api.DECI_ANALOG_OUT_BUFFER_SIZE,
                     api.DECI_DIGITAL_IN_BUFFER_SIZE, api.DECI_DIGITAL_OUT_BUFFER_SIZE):
            v = c_int()
            api.check(dwf, dwf.FDwfEnumConfigInfo(c_int(i), c_int(info), byref(v)), "FDwfEnumConfigInfo")
            sizes.append(v.value)
        out.append(BufferConfig(i, *sizes))
    return out


def choose_config(configs: list[BufferConfig], analog_in: int = 0, analog_out: int = 0,
                  digital_in: int = 0, digital_out: int = 0) -> BufferConfig:
    """The configuration meeting every minimum with the largest AnalogIn buffer (acquisition memory
    is the scarce resource, Software scope F4); the lowest index among equals."""
    ok = [c for c in configs if c.analog_in >= analog_in and c.analog_out >= analog_out
          and c.digital_in >= digital_in and c.digital_out >= digital_out]
    if not ok:
        raise DeviceError(f"no buffer configuration has analog_in >= {analog_in}, analog_out >= "
                          f"{analog_out}, digital_in >= {digital_in}, digital_out >= {digital_out}: {configs}")
    return max(ok, key=lambda c: (c.analog_in, -c.index))


_OPEN_DEVICES: "weakref.WeakSet[AD3]" = weakref.WeakSet()


@atexit.register
def _close_all() -> None:
    for dev in list(_OPEN_DEVICES):
        dev.close()


class AD3:
    """One Analog Discovery 3 driving the rev-3 AFE."""

    def __init__(self, device_index: int = 0, config: int | None = None, *, dwf: Any | None = None,
                 sleep: Callable[[float], None] = time.sleep, require_ad3: bool = True,
                 analog_in: int = 0, analog_out: int = 0, digital_in: int = 0, digital_out: int = 0,
                 system_clock_hz: int = 125_000_000) -> None:
        """``config`` picks a buffer configuration by index; left out, the one with the largest
        AnalogIn buffer that meets the ``analog_in``/``analog_out``/``digital_*`` minima."""
        self.dwf = dwf if dwf is not None else api.load_dwf()
        self.device_index = device_index
        self._config_request = config
        self._minima = dict(analog_in=analog_in, analog_out=analog_out, digital_in=digital_in, digital_out=digital_out)
        self._sleep = sleep
        self._require_ad3 = require_ad3
        self._system_clock_hz = int(system_clock_hz)
        self.hdwf = c_int(api.HDWF_NONE)
        self.info: DeviceInfo | None = None
        self.vplus_rise_s: float | None = None

    # --- open / close --------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.hdwf.value != api.HDWF_NONE

    def open(self) -> "AD3":
        if self.is_open:
            return self
        dwf = self.dwf
        api.check(dwf, dwf.FDwfParamSet(c_int(api.DWF_PARAM_ON_CLOSE), c_int(api.ON_CLOSE_SHUTDOWN)),
                  "FDwfParamSet(OnClose)")
        api.check(dwf, dwf.FDwfParamSet(c_int(api.DWF_PARAM_FREQUENCY), c_int(self._system_clock_hz)),
                  "FDwfParamSet(Frequency)")
        n = c_int()
        api.check(dwf, dwf.FDwfEnum(c_int(api.ENUMFILTER_ALL), byref(n)), "FDwfEnum")
        if not 0 <= self.device_index < n.value:
            raise DeviceError(f"no WaveForms device {self.device_index} on USB ({n.value} found)")
        idx = c_int(self.device_index)
        name_buf, sn_buf = create_string_buffer(32), create_string_buffer(32)
        devid, devver, used = c_int(), c_int(), c_int()
        api.check(dwf, dwf.FDwfEnumDeviceName(idx, name_buf), "FDwfEnumDeviceName")
        api.check(dwf, dwf.FDwfEnumSN(idx, sn_buf), "FDwfEnumSN")
        api.check(dwf, dwf.FDwfEnumDeviceType(idx, byref(devid), byref(devver)), "FDwfEnumDeviceType")
        api.check(dwf, dwf.FDwfEnumDeviceIsOpened(idx, byref(used)), "FDwfEnumDeviceIsOpened")
        name = name_buf.value.decode("ascii", errors="replace")
        serial = sn_buf.value.decode("ascii", errors="replace").removeprefix("SN:")
        if used.value:
            raise DeviceError(f"{name} {serial} is open in another program (the WaveForms application or "
                              "another Python session); close it there first")
        if self._require_ad3 and devid.value != api.DEVID_DISCOVERY3:
            raise DeviceError(f"device {self.device_index} is {name} (DEVID {devid.value}), not an Analog Discovery 3")

        configs = list_configs(dwf, self.device_index)
        if self._config_request is None:
            cfg = choose_config(configs, **self._minima)
        else:
            if not 0 <= self._config_request < len(configs):
                raise DeviceError(f"buffer configuration {self._config_request} does not exist: {configs}")
            cfg = configs[self._config_request]
        ver = create_string_buffer(32)
        dwf.FDwfGetVersion(ver)

        api.check(dwf, dwf.FDwfDeviceConfigOpen(idx, c_int(cfg.index), byref(self.hdwf)), "FDwfDeviceConfigOpen")
        _OPEN_DEVICES.add(self)
        self.info = DeviceInfo(name, serial, devid.value, cfg, ver.value.decode("ascii", errors="replace"),
                               self._system_clock_hz)
        try:
            api.check(dwf, dwf.FDwfDeviceAutoConfigureSet(self.hdwf, c_int(0)), "FDwfDeviceAutoConfigureSet")
            self.safe_state()
        except BaseException:
            self.close()
            raise
        return self

    def close(self) -> None:
        """Release the DIO lines, V+ and V- off, outputs to 0 V, close.  Never raises; errors are
        kept in ``close_errors``."""
        self.close_errors: list[str] = []
        if not self.is_open:
            return
        dwf, h = self.dwf, self.hdwf
        # every AFE line high-impedance (DigitalIO released, DigitalOut idle Z) before the supplies go off,
        # so no line high back-powers the ISO7740 or the logic through its input
        steps = (
            ("release DIO", lambda: (dwf.FDwfDigitalIOOutputEnableSet(h, c_uint(0)), dwf.FDwfDigitalIOConfigure(h))),
            ("digital out to Z", lambda: (dwf.FDwfDigitalOutReset(h),
                                          *(dwf.FDwfDigitalOutIdleSet(h, c_int(line.dio), c_int(api.DIGITAL_OUT_IDLE_ZET))
                                            for line in hw.DIO_LINES),
                                          dwf.FDwfDigitalOutConfigure(h, c_int(0)))),
            ("V+ and V- off", lambda: (dwf.FDwfAnalogIOChannelNodeSet(h, c_int(hw.AIO_VPLUS), c_int(hw.AIO_NODE_ENABLE), c_double(0.0)),
                                       dwf.FDwfAnalogIOChannelNodeSet(h, c_int(hw.AIO_VMINUS), c_int(hw.AIO_NODE_ENABLE), c_double(0.0)),
                                       dwf.FDwfAnalogIOEnableSet(h, c_int(0)), dwf.FDwfAnalogIOConfigure(h))),
            ("analog outputs to 0 V", lambda: self._analog_outputs_safe()),
        )
        for what, fn in steps:
            try:
                rc = fn()
                if rc is not None and not all(_as_tuple(rc)):
                    self.close_errors.append(f"{what}: {api.last_error(dwf)[1]}")
            except Exception as exc:          # keep going: the rest still has to happen
                self.close_errors.append(f"{what}: {exc}")
        try:
            dwf.FDwfDeviceClose(h)
        finally:
            self.hdwf = c_int(api.HDWF_NONE)
            _OPEN_DEVICES.discard(self)

    def __enter__(self) -> "AD3":
        return self.open()

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # --- safe state ----------------------------------------------------------------------
    def _analog_outputs_safe(self) -> tuple[int, ...]:
        dwf, h = self.dwf, self.hdwf
        rcs = []
        for ch in (hw.W1, hw.W2):
            c = c_int(ch)
            node = c_int(api.ANALOG_OUT_NODE_CARRIER)
            rcs += [
                dwf.FDwfAnalogOutReset(h, c),
                dwf.FDwfAnalogOutIdleSet(h, c, c_int(api.ANALOG_OUT_IDLE_OFFSET)),
                dwf.FDwfAnalogOutNodeEnableSet(h, c, node, c_int(1)),
                dwf.FDwfAnalogOutNodeFunctionSet(h, c, node, ctypes.c_ubyte(api.FUNC_DC)),
                dwf.FDwfAnalogOutNodeAmplitudeSet(h, c, node, c_double(0.0)),
                dwf.FDwfAnalogOutNodeOffsetSet(h, c, node, c_double(hw.ANALOG_OUT_SAFE_V)),
                dwf.FDwfAnalogOutConfigure(h, c, c_int(0)),
            ]
        return tuple(rcs)

    def safe_state(self) -> Status:
        """Drive the safe state (steps 4-6 of the module docstring) and verify it."""
        if not self.is_open:
            raise DeviceError("device is not open")
        dwf, h = self.dwf, self.hdwf
        if not all(self._analog_outputs_safe()):
            api.check(dwf, 0, "analog outputs to 0 V")
        # With the supplies already up (any safe state after the first), DigitalIO takes the lines at
        # their safe levels BEFORE DigitalOut lets go of them: reset first, a line DigitalOut stops
        # driving reads low until DigitalIO drives it, 20.8 ms here, which unclamped the RX input and
        # selected the switch's SPI (bench AD3, DigitalIn capture, 2026-10-20).  On the first open the
        # supplies are off, and the lines stay undriven until they are up (step 6).
        if self._supplies_up():
            self._drive_dio_safe()
        api.check(dwf, dwf.FDwfDigitalOutReset(h), "FDwfDigitalOutReset")
        for line in hw.DIO_LINES:
            idle = api.DIGITAL_OUT_IDLE_HIGH if line.safe_level else api.DIGITAL_OUT_IDLE_LOW
            api.check(dwf, dwf.FDwfDigitalOutIdleSet(h, c_int(line.dio), c_int(idle)), f"FDwfDigitalOutIdleSet({line.name})")
        api.check(dwf, dwf.FDwfDigitalOutConfigure(h, c_int(0)), "FDwfDigitalOutConfigure")

        api.check(dwf, dwf.FDwfAnalogIOChannelNodeSet(h, c_int(hw.AIO_VPLUS), c_int(hw.AIO_NODE_VOLTAGE), c_double(hw.V_PLUS)), "V+ voltage")
        api.check(dwf, dwf.FDwfAnalogIOChannelNodeSet(h, c_int(hw.AIO_VPLUS), c_int(hw.AIO_NODE_ENABLE), c_double(1.0)), "V+ enable")
        api.check(dwf, dwf.FDwfAnalogIOChannelNodeSet(h, c_int(hw.AIO_VMINUS), c_int(hw.AIO_NODE_VOLTAGE), c_double(hw.V_MINUS)), "V- voltage")
        api.check(dwf, dwf.FDwfAnalogIOChannelNodeSet(h, c_int(hw.AIO_VMINUS), c_int(hw.AIO_NODE_ENABLE), c_double(1.0)), "V- enable")
        api.check(dwf, dwf.FDwfAnalogIOEnableSet(h, c_int(1)), "FDwfAnalogIOEnableSet")
        api.check(dwf, dwf.FDwfAnalogIOConfigure(h), "FDwfAnalogIOConfigure")
        waited = 0.0
        while True:                      # the supplies ramp; wait for both to arrive (hardware.py)
            self._sleep(hw.V_PLUS_POLL_S)
            waited += hw.V_PLUS_POLL_S
            vplus = self._read_aio(hw.AIO_VPLUS, hw.AIO_NODE_VOLTAGE)
            vminus = self._read_aio(hw.AIO_VMINUS, hw.AIO_NODE_VOLTAGE)
            ok_p = abs(vplus - hw.V_PLUS) <= hw.V_PLUS_TOLERANCE
            ok_m = abs(vminus - hw.V_MINUS) <= hw.V_PLUS_TOLERANCE
            if ok_p and ok_m:
                break
            if waited >= hw.V_PLUS_TIMEOUT_S - 1e-9:
                which, v, want = ("V+", vplus, hw.V_PLUS) if not ok_p else ("V-", vminus, hw.V_MINUS)
                raise SafeStateError(f"{which} reads {v:.3f} V {waited:.2f} s after it was enabled, not "
                                     f"{want:.2f} +- {hw.V_PLUS_TOLERANCE:.2f} V: the AFE's AD3 side may be "
                                     "shorted; the DIO lines were not driven")
        self.vplus_rise_s = waited

        self._drive_dio_safe()
        st = self.status()
        wrong = {n: v for n, v in st.dio_levels.items() if v != hw.DIO_BY_NAME[n].safe_level}
        if wrong:
            raise SafeStateError(f"DIO lines read back at the wrong level: {wrong}")
        return st

    # --- readback ------------------------------------------------------------------------
    def _drive_dio_safe(self) -> None:
        """DigitalIO drives the AFE lines at their safe levels: value first, then enable, so no line
        passes through the wrong level."""
        dwf, h = self.dwf, self.hdwf
        api.check(dwf, dwf.FDwfDigitalIOOutputSet(h, c_uint(hw.DIO_SAFE_VALUE)), "FDwfDigitalIOOutputSet")
        api.check(dwf, dwf.FDwfDigitalIOOutputEnableSet(h, c_uint(hw.DIO_MASK)), "FDwfDigitalIOOutputEnableSet")
        api.check(dwf, dwf.FDwfDigitalIOConfigure(h), "FDwfDigitalIOConfigure")

    def _supplies_up(self) -> bool:
        """V+ and V- both already in tolerance (so the AFE's isolator inputs may be driven)."""
        try:
            vp = self._read_aio(hw.AIO_VPLUS, hw.AIO_NODE_VOLTAGE)
            vm = self._read_aio(hw.AIO_VMINUS, hw.AIO_NODE_VOLTAGE)
        except Exception:
            return False
        return abs(vp - hw.V_PLUS) <= hw.V_PLUS_TOLERANCE and abs(vm - hw.V_MINUS) <= hw.V_PLUS_TOLERANCE

    def _read_aio(self, ch: int, node: int) -> float:
        dwf, h = self.dwf, self.hdwf
        api.check(dwf, dwf.FDwfAnalogIOStatus(h), "FDwfAnalogIOStatus")
        v = c_double()
        api.check(dwf, dwf.FDwfAnalogIOChannelNodeStatus(h, c_int(ch), c_int(node), byref(v)), "FDwfAnalogIOChannelNodeStatus")
        return v.value

    def status(self) -> Status:
        """V+ and V- (voltage, current) and USB readback, and the level of every AFE line."""
        dwf, h = self.dwf, self.hdwf
        api.check(dwf, dwf.FDwfAnalogIOStatus(h), "FDwfAnalogIOStatus")
        vals = []
        for ch, node in ((hw.AIO_VPLUS, hw.AIO_NODE_VOLTAGE), (hw.AIO_VPLUS, hw.AIO_NODE_CURRENT),
                         (hw.AIO_VMINUS, hw.AIO_NODE_VOLTAGE), (hw.AIO_VMINUS, hw.AIO_NODE_CURRENT),
                         (hw.AIO_SYSMON, hw.AIO_NODE_USB_VOLTAGE), (hw.AIO_SYSMON, hw.AIO_NODE_USB_CURRENT)):
            v = c_double()
            api.check(dwf, dwf.FDwfAnalogIOChannelNodeStatus(h, c_int(ch), c_int(node), byref(v)), "FDwfAnalogIOChannelNodeStatus")
            vals.append(v.value)
        api.check(dwf, dwf.FDwfDigitalIOStatus(h), "FDwfDigitalIOStatus")
        pins = c_uint()
        api.check(dwf, dwf.FDwfDigitalIOInputStatus(h, byref(pins)), "FDwfDigitalIOInputStatus")
        levels = {line.name: pins.value >> line.dio & 1 for line in hw.DIO_LINES}
        return Status(*vals, levels)


def _as_tuple(x: Any) -> tuple:
    return x if isinstance(x, tuple) else (x,)
