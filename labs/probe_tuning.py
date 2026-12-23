"""Tune the probe with the AD3 alone (nmr_ad3.calib, "S11: tuning the probe").

The set-up: a BNC/SMA T where the probe board's J_RX will connect.  W1 (its BNC adapter jumper on
the 50 ohm output) drives the T, and CH1 reads it.  The AFE stays powered and its control cable
stays on the probe board, so the software can put the switch in RX and hold the RX clamp off.

    1. calibrate, once per cable set-up: known loads on the T where the probe goes
         python labs/probe_tuning.py cal                      (open, short, 50 ohm)
         python labs/probe_tuning.py cal --loads open,22,150  (any three or more known loads, in ohm)
    2. tune: the probe on the T, sweeping until Ctrl-C, one line per sweep and a plot
         python labs/probe_tuning.py tune --live
    or, with no loads at hand, a first estimate from the feedthrough alone:
         python labs/probe_tuning.py quick

Turn C1's trimmer until the best match sits on f0: more capacitance moves it down.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3, calib  # noqa: E402


def parse_load(s: str):
    s = s.strip().lower()
    return s if s in ("open", "short") else float(s)


def freqs(args) -> list[float]:
    return list(np.linspace(args.f0 - args.span / 2, args.f0 + args.span / 2, args.points))


def save_cal(path: pathlib.Path, cal: calib.OSLCal, loads: list) -> None:
    np.savez(path, freqs_hz=cal.freqs_hz, e00=cal.e00, e11=cal.e11, e10e01=cal.e10e01,
             loads=json.dumps([str(x) for x in loads]))


def cmd_cal(args) -> None:
    loads = [parse_load(x) for x in args.loads.split(",")]
    f = freqs(args)
    ms = []
    with AD3(config=0) as ad3:
        for ld in loads:
            what = "nothing (the open feedthrough)" if ld == "open" else ("a short" if ld == "short" else f"{ld:g} ohm")
            input(f"Put {what} on the T where the probe connects, then press Enter ")
            ms.append(calib.measure_load(ad3, f, amplitude_v=args.amplitude))
            print(f"   |m| {np.abs(ms[-1]).min():.4f}-{np.abs(ms[-1]).max():.4f}")
    cal = calib.OSLCal.from_loads(np.array(f), ms, loads)
    # how well the loads agree with one another: each one read back through the calibration
    worst = max(float(np.max(np.abs(cal.correct(m) - calib.load_gamma(ld, np.array(f))))) for m, ld in zip(ms, loads))
    save_cal(pathlib.Path(args.cal), cal, loads)
    print(f"calibration from {len(loads)} loads saved to {args.cal}; the loads read back to within {worst:.2e} "
          f"(more than about 0.01 with four or more loads: a load is not the value given, or moved)")


def cmd_tune(args) -> None:
    cal = calib.OSLCal.load(args.cal)
    f = list(cal.freqs_hz)
    with AD3(config=0) as ad3:
        input("Connect the probe to the T, then press Enter (Ctrl-C to stop) ")
        k = 0
        try:
            while True:
                s = calib.tuning_sweep(ad3, f, cal, f0_hz=args.f0, amplitude_v=args.amplitude)
                k += 1
                g = s.at(args.f0)
                print(f"[{time.strftime('%H:%M:%S')}] best {s.s11_db.min():6.1f} dB at {s.f_min_hz / 1e6:.4f} MHz; "
                      f"at f0 {20 * np.log10(max(abs(g), 1e-12)):6.1f} dB" + s.describe().split("ohm", 1)[1])
                if args.plot:
                    calib.plot(s, args.plot, f"probe S11 at J_RX, sweep {k}")
                if not args.live:
                    break
        except KeyboardInterrupt:
            pass
    print(s.describe())


def cmd_quick(args) -> None:
    f = list(freqs(args))
    with AD3(config=0) as ad3:
        input("Nothing on the T (the open feedthrough), then press Enter ")
        m_open = calib.measure_load(ad3, f, amplitude_v=args.amplitude)
        input("Connect the probe to the T, then press Enter ")
        m = calib.tuning_sweep(ad3, f, None, f0_hz=args.f0, amplitude_v=args.amplitude).s11
    z = calib.divider_impedance(m, m_open)
    g = (z - 50) / (z + 50)
    i = int(np.argmin(np.abs(g)))
    j = int(np.argmin(np.abs(np.array(f) - args.f0)))
    print(f"estimate (ideal 50 ohm source, cable and CH1 not removed): best {20 * np.log10(abs(g[i])):.1f} dB at "
          f"{f[i] / 1e6:.4f} MHz; at f0 Z = {z[j].real:.1f} {'+' if z[j].imag >= 0 else '-'} j{abs(z[j].imag):.1f} ohm")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("cal", "tune", "quick"))
    ap.add_argument("--loads", default="open,short,50", help="known loads, comma-separated: open, short, or ohms")
    ap.add_argument("--cal", default="probe_cal.npz", help="the calibration file")
    ap.add_argument("--f0", type=float, default=17.46e6, help="the target frequency, Hz (17.46 MHz is v1's as measured)")
    ap.add_argument("--span", type=float, default=3e6, help="the sweep's span, Hz")
    ap.add_argument("--points", type=int, default=101)
    ap.add_argument("--amplitude", type=float, default=0.1, help="W1, V (small: the RX clamp's range is 0-5 V)")
    ap.add_argument("--live", action="store_true", help="tune: sweep until Ctrl-C")
    ap.add_argument("--plot", default="probe_tuning.png", help="tune: the figure to write ('' for none)")
    args = ap.parse_args()
    {"cal": cmd_cal, "tune": cmd_tune, "quick": cmd_quick}[args.command](args)


if __name__ == "__main__":
    main()
