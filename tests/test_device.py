"""The device layer against the simulated runtime (nmr_ad3.mock): no hardware needed."""

from __future__ import annotations

import ctypes
from ctypes import byref, c_double, c_int

import pytest

from nmr_ad3 import AD3, DeviceError, DwfError, SafeStateError, choose_config, device, hardware as hw
from nmr_ad3 import dwf_api as api
from nmr_ad3.mock import AD3_CONFIGS, MockDeviceSpec, MockDWF


def make(**spec) -> tuple[AD3, MockDWF]:
    dwf = MockDWF([MockDeviceSpec(**spec)])
    return AD3(dwf=dwf, sleep=dwf.sleep), dwf


def events(dwf: MockDWF, kind: str) -> list[int]:
    return [i for i, e in enumerate(dwf.timeline) if e[0] == kind]


# --- opening into the safe state -------------------------------------------------------------
def test_open_drives_and_verifies_the_safe_state():
    ad3, dwf = make()
    with ad3:
        h = ad3.hdwf.value
        assert dwf.pin_levels(h) & hw.DIO_MASK == hw.DIO_SAFE_VALUE
        assert dwf.vplus_v(h) == pytest.approx(hw.V_PLUS)
        assert dwf.vminus_v(h) == pytest.approx(hw.V_MINUS)
        assert dwf.analog_out_v(h, hw.W1) == 0.0 and dwf.analog_out_v(h, hw.W2) == 0.0
        assert dwf.handles[h].on_close == api.ON_CLOSE_SHUTDOWN
        assert dwf.params[api.DWF_PARAM_FREQUENCY] == 125_000_000 and ad3.info.system_clock_hz == 125_000_000
        st = ad3.status()
        assert st.dio_levels == {line.name: line.safe_level for line in hw.DIO_LINES}
        assert st.dio_levels["AD3_TR_GATE"] == 1 and st.dio_levels["AD3_GRAD_EN"] == 0
        assert st.vplus_v == pytest.approx(5.0) and st.vminus_v == pytest.approx(-5.0)
        assert ad3.info.serial == "210415C1188A" and ad3.info.name == "Analog Discovery 3"


def test_open_picks_the_largest_analog_in_buffer():
    ad3, _ = make()
    with ad3:
        assert ad3.info.config.index == 1 and ad3.info.config.analog_in == 32_768


def test_safe_state_order_outputs_then_vplus_then_dio():
    ad3, dwf = make()
    with ad3:
        pass
    t = dwf.timeline
    ao = events(dwf, "analog_out")
    vplus_on = next(i for i, e in enumerate(t) if e[0] == "vplus" and e[1] > 0)
    dio_on = next(i for i, e in enumerate(t) if e[0] == "digital_io" and e[1] == hw.DIO_MASK)
    sleep = next(i for i, e in enumerate(t) if e[0] == "sleep")
    assert ad3.vplus_rise_s == pytest.approx(0.16)                       # 0.15 s ramp, 20 ms polls
    assert {t[i][1] for i in ao if i < vplus_on} == {hw.W1, hw.W2}        # both at 0 V first
    assert all(t[i][2] == 0.0 for i in ao)
    assert any(i < vplus_on for i in events(dwf, "digital_out"))          # DigitalOut idles set first
    assert vplus_on < sleep < dio_on                                      # V+ settles before any line is driven


def test_a_later_safe_state_takes_the_lines_before_digitalout_lets_go():
    """Bench AD3: a line DigitalOut stops driving reads low until DigitalIO drives it (20.8 ms after
    a scan, unclamping the RX input).  Once the supplies are up, DigitalIO goes first."""
    ad3, dwf = make()
    with ad3:
        dwf.calls.clear()
        ad3.safe_state()
        names = [c[0] for c in dwf.calls]
        first_dio = names.index("FDwfDigitalIOOutputEnableSet")
        assert first_dio < names.index("FDwfDigitalOutReset")
        assert dwf.calls[first_dio][1][1] == hw.DIO_MASK
    ad3, dwf = make()                                                    # the first open: the supplies come first
    with ad3:
        pass
    names = [c[0] for c in dwf.calls]
    assert names.index("FDwfDigitalOutReset") < names.index("FDwfDigitalIOOutputEnableSet")


def test_close_releases_lines_before_vplus_off():
    ad3, dwf = make()
    ad3.open()
    n = len(dwf.timeline)
    ad3.close()
    t = dwf.timeline[n:]
    release = next(i for i, e in enumerate(t) if e[0] == "digital_io" and e[1] == 0)
    zed = next(i for i, e in enumerate(t) if e[0] == "digital_out"
               and all(v == api.DIGITAL_OUT_IDLE_ZET for v in e[1].values()) and len(e[1]) == len(hw.DIO_LINES))
    vplus_off = next(i for i, e in enumerate(t) if e[0] == "vplus" and e[1] == 0.0)
    assert release < vplus_off and zed < vplus_off
    assert t[-1] == ("close", api.ON_CLOSE_SHUTDOWN)
    assert not ad3.is_open and not dwf.handles and ad3.close_errors == []


def test_an_exception_inside_the_block_still_closes():
    ad3, dwf = make()
    with pytest.raises(ZeroDivisionError):
        with ad3:
            1 / 0
    assert not dwf.handles and dwf.timeline[-1][0] == "close"


def test_atexit_closes_an_open_device():
    ad3, dwf = make()
    ad3.open()
    device._close_all()
    assert not dwf.handles


# --- refusing to open ------------------------------------------------------------------------
def test_a_device_held_elsewhere_is_refused_without_opening():
    ad3, dwf = make(opened_elsewhere=True)
    with pytest.raises(DeviceError, match="another program"):
        ad3.open()
    assert not any(name == "FDwfDeviceConfigOpen" for name, _ in dwf.calls)


def test_a_device_that_is_not_an_ad3_is_refused():
    ad3, _ = make(name="Analog Discovery 2", devid=3)
    with pytest.raises(DeviceError, match="not an Analog Discovery 3"):
        ad3.open()
    dwf = MockDWF([MockDeviceSpec(name="Analog Discovery 2", devid=3)])
    with AD3(dwf=dwf, sleep=dwf.sleep, require_ad3=False) as other:
        assert other.info.devid == 3


def test_no_device_on_usb():
    dwf = MockDWF([])
    with pytest.raises(DeviceError, match="no WaveForms device"):
        AD3(dwf=dwf, sleep=dwf.sleep).open()


def test_an_sdk_failure_carries_the_sdk_message():
    ad3, dwf = make()
    dwf.fail["FDwfDeviceConfigOpen"] = (api.DWFERC_ALREADY_OPENED, "Device already opened")
    with pytest.raises(DwfError, match="DWFERC 3.*Device already opened"):
        ad3.open()
    assert not ad3.is_open


# --- a bad safe state ------------------------------------------------------------------------
def test_a_sagging_vplus_stops_before_any_line_is_driven():
    ad3, dwf = make()
    dwf.vplus_error_v = -1.2          # e.g. a short on the AFE's +5V_AD3
    with pytest.raises(SafeStateError, match="V\\+ reads 3.800 V 1.00 s after"):
        ad3.open()
    assert not any(e[0] == "digital_io" and e[1] == hw.DIO_MASK for e in dwf.timeline)
    assert not dwf.handles and dwf.timeline[-1][0] == "close"


def test_a_sagging_vminus_stops_before_any_line_is_driven():
    ad3, dwf = make()
    dwf.vminus_error_v = 1.0          # e.g. a short on the W1 input stage's -5 V
    with pytest.raises(SafeStateError, match="V- reads -4.000 V 1.00 s after"):
        ad3.open()
    assert not any(e[0] == "digital_io" and e[1] == hw.DIO_MASK for e in dwf.timeline)
    assert not dwf.handles and dwf.timeline[-1][0] == "close"


def test_close_turns_both_supplies_off():
    ad3, dwf = make()
    with ad3:
        pass
    vm = [e[1] for e in dwf.timeline if e[0] == "vminus"]
    vp = [e[1] for e in dwf.timeline if e[0] == "vplus"]
    assert hw.V_MINUS in vm and vm[-1] == 0.0 and hw.V_PLUS in vp and vp[-1] == 0.0


def test_a_slow_vplus_is_waited_for_and_a_dead_one_is_not():
    ad3, dwf = make()
    dwf.vplus_rise_s = 0.6
    with ad3:
        assert ad3.vplus_rise_s == pytest.approx(0.58)       # in tolerance at 95 % of the ramp, 0.57 s
    ad3, dwf = make()
    dwf.vplus_rise_s = 1e9                   # never arrives
    with pytest.raises(SafeStateError, match="1.00 s after it was enabled"):
        ad3.open()
    assert not any(e[0] == "digital_io" and e[1] == hw.DIO_MASK for e in dwf.timeline)


def test_a_line_read_back_at_the_wrong_level_fails_the_open(monkeypatch):
    ad3, dwf = make()
    real = dwf.pin_levels
    tr = hw.DIO_BY_NAME["AD3_TR_GATE"].dio
    monkeypatch.setattr(dwf, "pin_levels", lambda h: real(h) & ~(1 << tr))   # TR_GATE held low
    with pytest.raises(SafeStateError, match="AD3_TR_GATE"):
        ad3.open()
    assert not dwf.handles


def test_close_keeps_going_past_a_failing_step():
    ad3, dwf = make()
    ad3.open()
    dwf.fail["FDwfAnalogIOConfigure"] = (1, "USB transfer failed")
    ad3.close()
    assert any("V+ and V- off" in e and "USB transfer failed" in e for e in ad3.close_errors)
    assert not dwf.handles                                   # still closed


# --- buffer configurations -------------------------------------------------------------------
def test_choose_config_meets_every_minimum():
    configs = [device.BufferConfig(i, *c) for i, c in enumerate(AD3_CONFIGS)]
    assert choose_config(configs).index == 1
    assert choose_config(configs, analog_out=16_384).index in (0,)       # 16 Ki in, 16 Ki out
    assert choose_config(configs, digital_out=32_768).index == 4
    with pytest.raises(DeviceError):
        choose_config(configs, analog_in=32_768, analog_out=32_768)


def test_an_explicit_config_that_does_not_exist_is_refused():
    dwf = MockDWF()
    with pytest.raises(DeviceError, match="does not exist"):
        AD3(config=9, dwf=dwf, sleep=dwf.sleep).open()


# --- the mock is as strict as the library ----------------------------------------------------
def test_the_mock_rejects_what_the_real_library_would():
    dwf = MockDWF()
    h = c_int(1)
    with pytest.raises(ctypes.ArgumentError):                  # double parameter given a c_int
        dwf.FDwfAnalogIOChannelNodeSet(h, c_int(0), c_int(1), c_int(5))
    with pytest.raises(ctypes.ArgumentError):                  # output parameter given a value
        dwf.FDwfEnum(c_int(0), 5)
    with pytest.raises(ctypes.ArgumentError):                  # wrong pointer type
        dwf.FDwfAnalogIOChannelNodeStatus(h, c_int(0), c_int(1), byref(c_int()))
    with pytest.raises(TypeError):                             # wrong argument count
        dwf.FDwfDeviceClose()
    with pytest.raises(AttributeError):                        # not declared in PROTOTYPES
        dwf.FDwfAnalogImpedanceStatus
    n = c_int()
    assert dwf.FDwfEnum(c_int(0), byref(n)) == 1 and n.value == 1
    assert dwf.FDwfAnalogIOChannelNodeStatus(h, c_int(0), c_int(1), byref(c_double())) == 0   # no such handle


def test_settings_reach_the_pins_only_on_configure():
    dwf = MockDWF()
    h = c_int()
    dwf.FDwfDeviceConfigOpen(c_int(0), c_int(0), byref(h))
    dwf.FDwfDigitalIOOutputSet(h, 0x0001)
    dwf.FDwfDigitalIOOutputEnableSet(h, 0x0001)
    assert dwf.pin_levels(h.value) == 0
    dwf.FDwfDigitalIOConfigure(h)
    assert dwf.pin_levels(h.value) == 1
