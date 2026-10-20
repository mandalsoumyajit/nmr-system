"""The package's tables against their sources: the SDK header and the AFE schematic generator."""

from __future__ import annotations

import ctypes
import pathlib
import re

import pytest

from nmr_ad3 import dwf_api as api
from nmr_ad3 import hardware as hw

ROOT = pathlib.Path(__file__).resolve().parent.parent
DWF_H = pathlib.Path(__import__("os").environ.get("ProgramFiles(x86)", "/")) / "Digilent/WaveFormsSDK/inc/dwf.h"
INT_TYPES = {"HDWF", "ENUMFILTER", "DEVID", "DEVVER", "DwfParam", "DwfEnumConfigInfo", "AnalogOutNode",
             "DwfAnalogOutIdle", "DwfDigitalOutIdle", "DwfDigitalOutType", "DWFERC", "ACQMODE", "FILTER", "int"}
UBYTE_TYPES = {"FUNC", "TRIGSRC", "DwfState"}


def _ctype(decl: str):
    decl = decl.strip()
    if "[" in decl or re.match(r"char\s*\*", decl):
        return ctypes.c_char_p
    base = decl.replace("*", " ").split()[0]
    if base == "void" and "*" in decl:
        return ctypes.c_void_p
    if base == "unsigned":
        t = ctypes.c_uint if "int" in decl.split("*")[0] else ctypes.c_ubyte
    elif base in UBYTE_TYPES:
        t = ctypes.c_ubyte
    elif base == "short":
        t = ctypes.c_short
    elif base == "double":
        t = ctypes.c_double
    elif base in INT_TYPES:
        t = ctypes.c_int
    else:
        raise AssertionError(f"type not handled: {decl}")
    return ctypes.POINTER(t) if "*" in decl else t


@pytest.mark.skipif(not DWF_H.exists(), reason="WaveForms SDK header not installed")
def test_prototypes_match_dwf_h():
    h = DWF_H.read_text(encoding="latin-1")
    for name, argtypes in api.PROTOTYPES.items():
        m = re.search(r"DWFAPI int " + name + r"\((.*?)\);", h)
        assert m, f"{name} is not in dwf.h"
        params = [p for p in m.group(1).split(",") if p.strip()]
        assert tuple(_ctype(p) for p in params) == tuple(argtypes), name


@pytest.mark.skipif(not DWF_H.exists(), reason="WaveForms SDK header not installed")
def test_constants_match_dwf_h():
    h = DWF_H.read_text(encoding="latin-1")
    for c_name, value in (("hdwfNone", api.HDWF_NONE), ("enumfilterAll", api.ENUMFILTER_ALL),
                          ("devidDiscovery3", api.DEVID_DISCOVERY3), ("DwfParamOnClose", api.DWF_PARAM_ON_CLOSE), ("DwfParamFrequency", api.DWF_PARAM_FREQUENCY),
                          ("DECIAnalogInBufferSize", api.DECI_ANALOG_IN_BUFFER_SIZE),
                          ("DECIDigitalOutBufferSize", api.DECI_DIGITAL_OUT_BUFFER_SIZE),
                          ("AnalogOutNodeCarrier", api.ANALOG_OUT_NODE_CARRIER), ("funcDC", api.FUNC_DC),
                          ("DwfAnalogOutIdleOffset", api.ANALOG_OUT_IDLE_OFFSET),
                          ("DwfDigitalOutIdleLow", api.DIGITAL_OUT_IDLE_LOW),
                          ("DwfDigitalOutIdleHigh", api.DIGITAL_OUT_IDLE_HIGH),
                          ("DwfDigitalOutIdleZet", api.DIGITAL_OUT_IDLE_ZET),
                          ("dwfercAlreadyOpened", api.DWFERC_ALREADY_OPENED),
                          ("acqmodeSingle", api.ACQMODE_SINGLE), ("acqmodeRecord", api.ACQMODE_RECORD),
                          ("filterDecimate", api.FILTER_DECIMATE), ("filterAverage", api.FILTER_AVERAGE),
                          ("trigsrcNone", api.TRIGSRC_NONE), ("trigsrcAnalogOut1", api.TRIGSRC_ANALOG_OUT_1),
                          ("funcSine", api.FUNC_SINE), ("funcCustom", api.FUNC_CUSTOM),
                          ("funcCustomPattern", api.FUNC_CUSTOM_PATTERN),
                          ("DwfDigitalOutTypePulse", api.DIGITAL_OUT_TYPE_PULSE),
                          ("DwfDigitalOutTypeCustom", api.DIGITAL_OUT_TYPE_CUSTOM),
                          ("DwfStateArmed", api.DWF_STATE_ARMED), ("DwfStateDone", api.DWF_STATE_DONE),
                          ("DwfStateReady", api.DWF_STATE_READY), ("DwfStateRunning", api.DWF_STATE_RUNNING),
                          ("DwfStateConfig", api.DWF_STATE_CONFIG), ("DwfStatePrefill", api.DWF_STATE_PREFILL),
                          ("trigsrcPC", api.TRIGSRC_PC), ("trigsrcDigitalOut", api.TRIGSRC_DIGITAL_OUT),
                          ("trigsrcAnalogOut2", api.TRIGSRC_ANALOG_OUT_2)):
        m = re.search(r"\b" + c_name + r"\s*=\s*(\d+)", h)
        assert m, f"{c_name} is not in dwf.h"
        assert int(m.group(1)) == value, c_name


def test_dio_map_matches_the_afe_schematic():
    """Each line's AD3 header pin carries that net on J_AD3_PLUG, and that pin is that DIO."""
    src = (ROOT / "generate_kicad_projects.py").read_text(encoding="utf-8")
    sym = dict(re.findall(r'\("(\d+)", "DIO_(\d+)"\)', src[src.index("ad3_left = ["):src.index("ad3_sym_pins.append")]))
    place = src[src.index('"J_AD3_PLUG", "AD3_2x15_Direct_Plug"'):]
    pin_map = dict(re.findall(r'"(\d+)": "([A-Z0-9_+]+)"', place[:place.index("},")]))
    for line in hw.DIO_LINES:
        assert pin_map.get(str(line.header_pin)) == line.name, line
        assert int(sym[str(line.header_pin)]) == line.dio, line
    # every AD3_* net the AFE puts on a DIO pin is in the table
    on_dio = {net for pin, net in pin_map.items() if pin in sym and net.startswith("AD3_")}
    assert on_dio == {line.name for line in hw.DIO_LINES}
