"""What the AD3 offers as an LO source for a low-IF translator (Low-IF scope, section 4).

1. The system clock (DwfParamFrequency) is tunable, "Fine System Frequency Adjustment 50 MHz to
   125 MHz" in Digilent's specification, and the DigitalOut clock follows it.  A DigitalOut
   channel toggling every 2 ticks makes f_sys / 4, and a second one started 1 tick later makes the
   quadrature copy, so the grid of achievable f_sys is the grid of DIO-made LOs.  This maps it
   from 64 to 80 MHz (LO 16-20 MHz), retuning the open device live.
2. The reference clock out on Trigger 1 (DwfParamClockMode = 1 at DwfParamExtFreq): whether the
   parameters are accepted and read back.  The pin itself is not measured here (T1 is not wired to
   a scope input on the bench).

Nothing is driven on the DIO header.  The system clock and ClockMode are restored at the end.

    python spikes/ad3_clock_options.py
"""

from __future__ import annotations

import json
import pathlib
import time
from ctypes import byref, c_double, c_int, cdll

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "ad3_clock_options.json"
P_FREQUENCY, P_EXTFREQ, P_CLOCKMODE = 8, 9, 10


def main() -> None:
    dwf = cdll.LoadLibrary("dwf.dll")
    n = c_int()
    dwf.FDwfEnum(c_int(0), byref(n))
    dwf.FDwfParamSet(c_int(P_FREQUENCY), c_int(125_000_000))
    h = c_int()
    if not dwf.FDwfDeviceConfigOpen(c_int(0), c_int(1), byref(h)) or not h.value:
        raise SystemExit("could not open the AD3")

    def digout_clock() -> float:
        d = c_double()
        dwf.FDwfDigitalOutInternalClockInfo(h, byref(d))
        return d.value

    def get(p: int) -> int:
        v = c_int(-1)
        dwf.FDwfDeviceParamGet(h, c_int(p), byref(v))
        return v.value

    try:
        t = time.perf_counter()
        dwf.FDwfDeviceParamSet(h, c_int(P_FREQUENCY), c_int(72_000_000))
        retune_s = time.perf_counter() - t
        grid = []
        for f in range(64_000_000, 80_000_001, 20_000):
            dwf.FDwfDeviceParamSet(h, c_int(P_FREQUENCY), c_int(f))
            grid.append([f, digout_clock()])
        distinct = sorted({round(v, 1) for _, v in grid})
        steps = [b - a for a, b in zip(distinct, distinct[1:])]

        refout = []
        for ext in (10_000_000, 12_500_000, 25_000_000):
            ok_f = dwf.FDwfDeviceParamSet(h, c_int(P_EXTFREQ), c_int(ext))
            ok_m = dwf.FDwfDeviceParamSet(h, c_int(P_CLOCKMODE), c_int(1))
            refout.append({"ext_freq_set": ext, "accepted": bool(ok_f and ok_m),
                           "clock_mode_read": get(P_CLOCKMODE), "ext_freq_read": get(P_EXTFREQ)})
    finally:
        dwf.FDwfDeviceParamSet(h, c_int(P_CLOCKMODE), c_int(0))
        dwf.FDwfDeviceParamSet(h, c_int(P_FREQUENCY), c_int(125_000_000))
        dwf.FDwfDeviceClose(h)
        dwf.FDwfParamSet(c_int(P_FREQUENCY), c_int(125_000_000))

    out = {"date": time.strftime("%Y-%m-%d"), "retune_live_s": retune_s,
           "sysclk_requested_vs_digout_clock_Hz": grid, "distinct_sysclk_Hz": distinct,
           "lo_step_max_kHz": max(steps) / 4e3, "lo_step_median_kHz": sorted(steps)[len(steps) // 2] / 4e3,
           "trigger1_refout": refout}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"live retune {retune_s * 1e3:.0f} ms; {len(distinct)} distinct clocks in 64-80 MHz; "
          f"LO = f_sys/4 steps: max {out['lo_step_max_kHz']:.1f} kHz, median {out['lo_step_median_kHz']:.1f} kHz")
    for r in refout:
        print("  T1 ref out:", r)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
