"""The part of the Digilent WaveForms SDK (dwf) this package calls: constants and prototypes.

Every value and prototype here is copied from the SDK's ``inc/dwf.h`` (WaveForms SDK installed at
``WaveFormsSDK``, reference manual dated 2026-03-04).

``PROTOTYPES`` is the one place a function's argument types are written down.  ``load_dwf``
installs them as the real library's ``argtypes``, and the mock backend (``nmr_ad3.mock``) checks
every call against the same table through ctypes' own ``from_param``, so a call the real library
would reject (a ``c_int`` where the SDK wants a ``double``, a missing ``byref``) fails in the
tests as well, not first on the bench.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import POINTER, c_char_p, c_double, c_int, c_short, c_ubyte, c_uint, c_void_p
from typing import Any


class DwfError(RuntimeError):
    """A WaveForms SDK call returned failure; the message carries FDwfGetLastErrorMsg."""


# --- constants (dwf.h) -------------------------------------------------------------------
HDWF_NONE = 0
ENUMFILTER_ALL = 0
DEVID_DISCOVERY3 = 10

# FDwfEnumConfigInfo
DECI_ANALOG_IN_CHANNEL_COUNT = 1
DECI_ANALOG_OUT_CHANNEL_COUNT = 2
DECI_ANALOG_IO_CHANNEL_COUNT = 3
DECI_DIGITAL_IN_CHANNEL_COUNT = 4
DECI_DIGITAL_OUT_CHANNEL_COUNT = 5
DECI_DIGITAL_IO_CHANNEL_COUNT = 6
DECI_ANALOG_IN_BUFFER_SIZE = 7
DECI_ANALOG_OUT_BUFFER_SIZE = 8
DECI_DIGITAL_IN_BUFFER_SIZE = 9
DECI_DIGITAL_OUT_BUFFER_SIZE = 10

# FDwfParamSet
DWF_PARAM_ON_CLOSE = 4          # 0 continue, 1 stop outputs, 2 shutdown
DWF_PARAM_FREQUENCY = 8         # system clock, Hz (AD3: default 100 MHz)
ON_CLOSE_CONTINUE, ON_CLOSE_STOP, ON_CLOSE_SHUTDOWN = 0, 1, 2

# AnalogOut
ANALOG_OUT_NODE_CARRIER = 0
ANALOG_OUT_NODE_FM = 1
ANALOG_OUT_NODE_AM = 2
FUNC_DC = 0
ANALOG_OUT_IDLE_DISABLE = 0
ANALOG_OUT_IDLE_OFFSET = 1
ANALOG_OUT_IDLE_INITIAL = 2

# DigitalOut idle levels
DIGITAL_OUT_IDLE_INIT = 0
DIGITAL_OUT_IDLE_LOW = 1
DIGITAL_OUT_IDLE_HIGH = 2
DIGITAL_OUT_IDLE_ZET = 3
# DwfDigitalOutType
DIGITAL_OUT_TYPE_PULSE = 0
DIGITAL_OUT_TYPE_CUSTOM = 1

# AnalogIn
ACQMODE_SINGLE = 0
ACQMODE_RECORD = 3
FILTER_DECIMATE = 0
FILTER_AVERAGE = 1
TRIGSRC_NONE = 0
TRIGSRC_PC = 1
TRIGSRC_DETECTOR_DIGITAL_IN = 3
TRIGSRC_DIGITAL_OUT = 6
TRIGSRC_ANALOG_OUT_1 = 7
TRIGSRC_ANALOG_OUT_2 = 8
FUNC_SINE = 1
FUNC_CUSTOM_PATTERN = 28
FUNC_CUSTOM = 30
DWF_STATE_READY = 0
DWF_STATE_ARMED = 1
DWF_STATE_DONE = 2
DWF_STATE_RUNNING = 3
DWF_STATE_CONFIG = 4
DWF_STATE_PREFILL = 5

# DWFERC (FDwfGetLastError)
DWFERC_NO_ERC = 0
DWFERC_ALREADY_OPENED = 3

# --- prototypes (dwf.h) ------------------------------------------------------------------
# HDWF, ENUMFILTER, DEVID, DEVVER, DwfParam, DwfEnumConfigInfo, AnalogOutNode, DwfAnalogOutIdle,
# DwfDigitalOutIdle, DwfDigitalOutType, DWFERC, ACQMODE and FILTER are all `int`; FUNC, TRIGSRC and
# DwfState are `unsigned char`; DigitalOut's bit buffer is `void *`.
P_INT = POINTER(c_int)
P_UBYTE = POINTER(c_ubyte)
P_SHORT = POINTER(c_short)
P_UINT = POINTER(c_uint)
P_DOUBLE = POINTER(c_double)

PROTOTYPES: dict[str, tuple[Any, ...]] = {
    "FDwfGetLastError": (P_INT,),
    "FDwfGetLastErrorMsg": (c_char_p,),
    "FDwfGetVersion": (c_char_p,),
    "FDwfParamSet": (c_int, c_int),
    "FDwfEnum": (c_int, P_INT),
    "FDwfEnumDeviceType": (c_int, P_INT, P_INT),
    "FDwfEnumDeviceIsOpened": (c_int, P_INT),
    "FDwfEnumDeviceName": (c_int, c_char_p),
    "FDwfEnumSN": (c_int, c_char_p),
    "FDwfEnumConfig": (c_int, P_INT),
    "FDwfEnumConfigInfo": (c_int, c_int, P_INT),
    "FDwfDeviceConfigOpen": (c_int, c_int, P_INT),
    "FDwfDeviceClose": (c_int,),
    "FDwfDeviceAutoConfigureSet": (c_int, c_int),
    "FDwfAnalogInBufferSizeInfo": (c_int, P_INT, P_INT),
    "FDwfAnalogOutReset": (c_int, c_int),
    "FDwfAnalogOutConfigure": (c_int, c_int, c_int),
    "FDwfAnalogOutIdleSet": (c_int, c_int, c_int),
    "FDwfAnalogOutNodeEnableSet": (c_int, c_int, c_int, c_int),
    "FDwfAnalogOutNodeFunctionSet": (c_int, c_int, c_int, c_ubyte),
    "FDwfAnalogOutNodeAmplitudeSet": (c_int, c_int, c_int, c_double),
    "FDwfAnalogOutNodeOffsetSet": (c_int, c_int, c_int, c_double),
    "FDwfAnalogIOReset": (c_int,),
    "FDwfAnalogIOConfigure": (c_int,),
    "FDwfAnalogIOStatus": (c_int,),
    "FDwfAnalogIOEnableSet": (c_int, c_int),
    "FDwfAnalogIOChannelNodeSet": (c_int, c_int, c_int, c_double),
    "FDwfAnalogIOChannelNodeStatus": (c_int, c_int, c_int, P_DOUBLE),
    "FDwfDigitalIOReset": (c_int,),
    "FDwfDigitalIOConfigure": (c_int,),
    "FDwfDigitalIOStatus": (c_int,),
    "FDwfDigitalIOOutputEnableSet": (c_int, c_uint),
    "FDwfDigitalIOOutputSet": (c_int, c_uint),
    "FDwfDigitalIOInputStatus": (c_int, P_UINT),
    "FDwfDigitalOutReset": (c_int,),
    "FDwfDigitalOutConfigure": (c_int, c_int),
    "FDwfDigitalOutIdleSet": (c_int, c_int, c_int),
    # AnalogIn (the S3 spikes, WP4)
    "FDwfAnalogInReset": (c_int,),
    "FDwfAnalogInConfigure": (c_int, c_int, c_int),
    "FDwfAnalogInStatus": (c_int, c_int, P_UBYTE),
    "FDwfAnalogInStatusData": (c_int, c_int, P_DOUBLE, c_int),
    "FDwfAnalogInStatusData16": (c_int, c_int, P_SHORT, c_int, c_int),
    "FDwfAnalogInStatusRecord": (c_int, P_INT, P_INT, P_INT),
    "FDwfAnalogInStatusSamplesValid": (c_int, P_INT),
    "FDwfAnalogInFrequencyInfo": (c_int, P_DOUBLE, P_DOUBLE),
    "FDwfAnalogInFrequencySet": (c_int, c_double),
    "FDwfAnalogInFrequencyGet": (c_int, P_DOUBLE),
    "FDwfAnalogInBufferSizeSet": (c_int, c_int),
    "FDwfAnalogInBufferSizeGet": (c_int, P_INT),
    "FDwfAnalogInChannelCounts": (c_int, P_INT, P_INT, P_INT),
    "FDwfAnalogInChannelEnableSet": (c_int, c_int, c_int),
    "FDwfAnalogInChannelRangeSet": (c_int, c_int, c_double),
    "FDwfAnalogInChannelRangeGet": (c_int, c_int, P_DOUBLE),
    "FDwfAnalogInChannelOffsetSet": (c_int, c_int, c_double),
    "FDwfAnalogInChannelOffsetGet": (c_int, c_int, P_DOUBLE),
    "FDwfAnalogInChannelFilterSet": (c_int, c_int, c_int),
    "FDwfAnalogInAcquisitionModeSet": (c_int, c_int),
    "FDwfAnalogInRecordLengthSet": (c_int, c_double),
    "FDwfAnalogInRecordLengthGet": (c_int, P_DOUBLE),
    "FDwfAnalogInTriggerSourceSet": (c_int, c_ubyte),
    "FDwfAnalogInTriggerPositionSet": (c_int, c_double),
    # AnalogOut playback (the S3 spikes)
    "FDwfAnalogOutNodeFrequencySet": (c_int, c_int, c_int, c_double),
    "FDwfAnalogOutNodeFrequencyGet": (c_int, c_int, c_int, P_DOUBLE),
    "FDwfAnalogOutNodeDataSet": (c_int, c_int, c_int, P_DOUBLE, c_int),
    "FDwfAnalogOutNodeDataInfo": (c_int, c_int, c_int, P_INT, P_INT),
    "FDwfAnalogOutRunSet": (c_int, c_int, c_double),
    "FDwfAnalogOutRepeatSet": (c_int, c_int, c_int),
    "FDwfAnalogOutWaitSet": (c_int, c_int, c_double),
    "FDwfAnalogOutTriggerSourceSet": (c_int, c_int, c_ubyte),
    "FDwfDeviceTriggerPC": (c_int,),
    "FDwfAnalogOutStatus": (c_int, c_int, P_UBYTE),
    "FDwfAnalogOutNodeFrequencyInfo": (c_int, c_int, c_int, P_DOUBLE, P_DOUBLE),
    "FDwfAnalogOutRunInfo": (c_int, c_int, P_DOUBLE, P_DOUBLE),
    # DigitalOut patterns (WP2: the T/R frames)
    "FDwfDigitalOutStatus": (c_int, P_UBYTE),
    "FDwfDigitalOutInternalClockInfo": (c_int, P_DOUBLE),
    "FDwfDigitalOutTriggerSourceSet": (c_int, c_ubyte),
    "FDwfDigitalOutRunSet": (c_int, c_double),
    "FDwfDigitalOutRepeatSet": (c_int, c_uint),
    "FDwfDigitalOutEnableSet": (c_int, c_int, c_int),
    "FDwfDigitalOutTypeSet": (c_int, c_int, c_int),
    "FDwfDigitalOutDividerInfo": (c_int, c_int, P_UINT, P_UINT),
    "FDwfDigitalOutDividerSet": (c_int, c_int, c_uint),
    "FDwfDigitalOutDataInfo": (c_int, c_int, P_UINT),
    "FDwfDigitalOutDataSet": (c_int, c_int, c_void_p, c_uint),
    "FDwfDigitalOutRepetitionSet": (c_int, c_int, c_uint),
    "FDwfDigitalOutDividerInitSet": (c_int, c_int, c_uint),
    "FDwfDigitalInReset": (c_int,),
    "FDwfDigitalInTriggerSet": (c_int, c_uint, c_uint, c_uint, c_uint),
    "FDwfDigitalInConfigure": (c_int, c_int, c_int),
}


def load_dwf() -> Any:
    """The installed WaveForms runtime, with this package's prototypes applied."""
    try:
        if sys.platform.startswith("win"):
            lib = ctypes.cdll.dwf
        elif sys.platform.startswith("darwin"):
            lib = ctypes.cdll.LoadLibrary("/Library/Frameworks/dwf.framework/dwf")
        else:
            lib = ctypes.cdll.LoadLibrary("libdwf.so")
    except OSError as exc:
        raise DwfError("could not load the WaveForms runtime (dwf); is WaveForms installed?") from exc
    for name, argtypes in PROTOTYPES.items():
        fn = getattr(lib, name)
        fn.argtypes = list(argtypes)
        fn.restype = c_int
    return lib


def last_error(dwf: Any) -> tuple[int, str]:
    """(DWFERC, message) of the last failed call."""
    erc = c_int(DWFERC_NO_ERC)
    dwf.FDwfGetLastError(ctypes.byref(erc))
    buf = ctypes.create_string_buffer(512)
    dwf.FDwfGetLastErrorMsg(buf)
    return erc.value, buf.value.decode("utf-8", errors="replace").strip()


def check(dwf: Any, rc: int, what: str) -> None:
    """Raise DwfError if an SDK call returned 0 (failure)."""
    if rc == 0:
        erc, msg = last_error(dwf)
        raise DwfError(f"{what} failed (DWFERC {erc}): {msg or 'no message'}")
