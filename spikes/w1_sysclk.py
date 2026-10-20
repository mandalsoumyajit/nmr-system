"""W1's amplitude at f0 when the system clock is lowered for a DIO-made LO (Low-IF scope, TX T0).

A DIO LO at f_sys / 4 puts f_sys near 70 MHz, and W1's DDS then makes f0 = 18.29 MHz with about
3.8 samples per cycle instead of 6.8.  This plays the same sine on W1 at f_sys = 125 MHz and at the
DIO-LO clock for the nominal magnet, captures it on CH1 through the W1 -> CH1 loopback at the same
clock, and compares the fitted amplitude at f0 against 1 MHz (which the clock change does not
touch).  Found on the first run: W1 stops dead above f_sys / 4 (1.4 mV at 18.0 MHz against 537 mV
at 17.5 MHz with f_sys = 70.14 MHz), so the sweep and the high-side clocks are recorded too.

    python spikes/w1_sysclk.py
"""

from __future__ import annotations

import json
import pathlib
import time
from ctypes import byref, c_byte, c_double, c_int, cdll

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "w1_sysclk.json"
F0 = 18.292e6
# 125 MHz reference; the low-side DIO-LO clock for the nominal magnet (f_sys/4 = f0 - 0.76 MHz);
# high-side clocks (f_sys/4 = f0 + 0.75..1.34 MHz) on the measured grid
CLOCKS = (125_000_000, 70_138_889, 76_171_875, 77_343_750, 78_515_625)
SWEEP = (1e6, 8e6, 12e6, 16e6, 17.0e6, 17.5e6, 18.0e6, 18.292e6, 20e6)
N = 8192


def run(dwf, h, fsys_req: int, f: float, amp: float) -> dict:
    dwf.FDwfDeviceParamSet(h, c_int(8), c_int(fsys_req))
    clk = c_double()
    dwf.FDwfAnalogInFrequencyInfo(h, byref(c_double()), byref(clk))
    fsys = clk.value
    dwf.FDwfAnalogOutNodeEnableSet(h, c_int(0), c_int(0), c_int(1))
    dwf.FDwfAnalogOutNodeFunctionSet(h, c_int(0), c_int(0), c_byte(1))          # funcSine
    dwf.FDwfAnalogOutNodeFrequencySet(h, c_int(0), c_int(0), c_double(f))
    dwf.FDwfAnalogOutNodeAmplitudeSet(h, c_int(0), c_int(0), c_double(amp))
    dwf.FDwfAnalogOutNodeOffsetSet(h, c_int(0), c_int(0), c_double(0.0))
    dwf.FDwfAnalogOutConfigure(h, c_int(0), c_int(1))
    dwf.FDwfAnalogInChannelEnableSet(h, c_int(0), c_int(1))
    dwf.FDwfAnalogInChannelRangeSet(h, c_int(0), c_double(5.0))
    dwf.FDwfAnalogInFrequencySet(h, c_double(fsys))
    dwf.FDwfAnalogInBufferSizeSet(h, c_int(N))
    dwf.FDwfAnalogInTriggerSourceSet(h, c_byte(0))
    time.sleep(0.2)
    amps = []
    for i in range(4):                       # the first buffer after configuring is stale
        dwf.FDwfAnalogInConfigure(h, c_int(1), c_int(1))
        st = c_byte()
        while True:
            dwf.FDwfAnalogInStatus(h, c_int(1), byref(st))
            if st.value == 2:
                break
        buf = (c_double * N)()
        dwf.FDwfAnalogInStatusData(h, c_int(0), buf, c_int(N))
        x = np.array(buf)
        if i == 0:
            continue
        t = np.arange(N) / fsys
        a = np.column_stack([np.cos(2 * np.pi * f * t), np.sin(2 * np.pi * f * t), np.ones(N)])
        c, *_ = np.linalg.lstsq(a, x, rcond=None)
        amps.append(float(np.hypot(c[0], c[1])))
    dwf.FDwfAnalogOutConfigure(h, c_int(0), c_int(0))
    return {"f_sys_Hz": fsys, "f_Hz": f, "set_V": amp, "ch1_amp_V": float(np.mean(amps)), "spread_V": float(np.ptp(amps))}


def main() -> None:
    dwf = cdll.LoadLibrary("dwf.dll")
    n = c_int()
    dwf.FDwfEnum(c_int(0), byref(n))
    dwf.FDwfParamSet(c_int(8), c_int(125_000_000))
    h = c_int()
    if not dwf.FDwfDeviceConfigOpen(c_int(0), c_int(1), byref(h)) or not h.value:
        raise SystemExit("could not open the AD3")
    rows, sweep = [], []
    try:
        for fsys in CLOCKS:
            for f in (1.0e6, F0):
                rows.append(run(dwf, h, fsys, f, 2.0))
        for f in SWEEP:                      # the low-side clock: where W1 stops
            sweep.append(run(dwf, h, CLOCKS[1], f, 1.0))
    finally:
        dwf.FDwfAnalogOutReset(h, c_int(0))
        dwf.FDwfDeviceParamSet(h, c_int(8), c_int(125_000_000))
        dwf.FDwfDeviceClose(h)
        dwf.FDwfParamSet(c_int(8), c_int(125_000_000))
    ref = {}
    for r in rows:
        ref.setdefault(round(r["f_sys_Hz"]), {})[r["f_Hz"]] = r["ch1_amp_V"]
    base = ref[125_000_000][F0] / ref[125_000_000][1.0e6]
    summary = {f"{fs / 1e6:.4f} MHz (f_sys/4 {fs / 4e6:.3f})": 20 * np.log10(v[F0] / v[1.0e6] / base) for fs, v in ref.items()}
    out = {"date": time.strftime("%Y-%m-%d"), "rows": rows, "low_side_sweep": sweep,
           "f0_drive_vs_125MHz_dB": summary}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for r in rows + sweep:
        print(f"f_sys {r['f_sys_Hz'] / 1e6:8.4f} MHz  f {r['f_Hz'] / 1e6:6.3f} MHz  set {r['set_V']:.1f} V: "
              f"CH1 {r['ch1_amp_V']:.4f} V (spread {r['spread_V'] * 1e3:.2f} mV)")
    for k, v in summary.items():
        print(f"W1 at f0 with f_sys {k}: {v:+.2f} dB against 125 MHz")

if __name__ == "__main__":
    main()
