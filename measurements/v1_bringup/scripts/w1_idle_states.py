"""v1 bring-up: is there a state of the idle W1 output that is quieter in receive?  About 20 s.  Nothing is transmitted.
Usage: w1_idle_states.py          prints the noise at CH1 (uV/rtHz, probe connected) at 17.46, 17.85 and 20 MHz in each state
W1 stays at DC throughout, within 10 mV of zero: the transmitter's input is DC coupled to a transformer, so no larger offset.
W1 cannot be turned off: the AD3 refuses the idle mode 'disabled' and ignores the node's enable (both read back as they were), and
DwfParamAnalogOut, documented for the ADP3X50 only, reads back 0 but changes nothing."""
import pathlib
import sys
from ctypes import byref, c_double, c_int, c_ubyte

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib  # noqa: E402

api, hold_rx = calib.api, calib.hold_rx
W1, CARRIER = c_int(0), c_int(api.ANALOG_OUT_NODE_CARRIER)
ANALOG_OUT_PARAM = 7            # DwfParamAnalogOut


def show(ad3, name, setup=None, divider=15):
    """One reading; ``setup(dwf, h)`` puts W1 in its state after noise_spectrum's own safe state."""
    def held(*a, **k):
        if setup:
            setup(ad3.dwf, ad3.hdwf)
        return hold_rx(*a, **k)
    calib.hold_rx = held
    try:
        s = calib.noise_spectrum(ad3, f0_hz=17.46e6, seconds=0.1, divider=divider, compare_clamped=False)
        print(f"{name:32s}" + "".join(f"{np.sqrt(np.median(s.psd_v2_hz[np.abs(s.f_rf_hz - f) < 5e4])) * 1e6:8.2f}" for f in (17.46e6, 17.85e6, 20e6)), flush=True)
    except calib.rec.StreamError as e:
        print(f"{name:32s} no reading: {e}", flush=True)
    finally:
        calib.hold_rx = hold_rx


def dc(offset_v, run=1):
    assert abs(offset_v) <= 0.0101

    def setup(d, h):
        for ok in (d.FDwfAnalogOutNodeFunctionSet(h, W1, CARRIER, c_ubyte(api.FUNC_DC)), d.FDwfAnalogOutNodeAmplitudeSet(h, W1, CARRIER, c_double(0.0)),
                   d.FDwfAnalogOutNodeOffsetSet(h, W1, CARRIER, c_double(offset_v)), d.FDwfAnalogOutConfigure(h, W1, c_int(run))):
            assert ok
    return setup


def idle(mode):
    def setup(d, h):
        got = c_int()
        for ok in (d.FDwfAnalogOutIdleSet(h, W1, c_int(mode)), d.FDwfAnalogOutConfigure(h, W1, c_int(0)), d.FDwfAnalogOutIdleGet(h, W1, byref(got))):
            assert ok
        assert got.value == mode
    return setup


def main():
    print(f"{'':32s}   17.46   17.85   20 MHz")
    with AD3() as ad3:
        show(ad3, "safe state (as in use)")
        show(ad3, "idle: initial value", idle(2))
        show(ad3, "idle: hold", idle(3))
        try:
            ad3.dwf.FDwfDeviceParamSet(ad3.hdwf, c_int(ANALOG_OUT_PARAM), c_int(0))
            show(ad3, "outputs 'disabled' (parameter 7)")
        finally:
            ad3.dwf.FDwfDeviceParamSet(ad3.hdwf, c_int(ANALOG_OUT_PARAM), c_int(1))
        for mv in (0, 0.3, 1, 3, 10, -0.3, -1, -3, -10):
            show(ad3, f"running, DC {mv:+g} mV", dc(mv * 1e-3))
    for c in range(6):
        with AD3(config=c) as ad3:
            show(ad3, f"buffer configuration {c}")
    with AD3(system_clock_hz=100_000_000) as ad3:
        show(ad3, "system clock 100 MHz", divider=12)
    with AD3() as ad3:
        show(ad3, "safe state, reopened")


if __name__ == "__main__":
    main()
