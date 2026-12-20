"""Live probe S11 at J_RX through the calibrated tee: one line per sweep until Ctrl-C.
Turn C1's trimmer up to move the match down to f0.  Each sweep is also saved (s11/live_last.npz)."""
import datetime
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib  # noqa: E402

DAY = datetime.date.today().isoformat()

F0 = 17.33e6
d = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_s11"
cal = calib.OSLCal.load(str(d / "probe_cal.npz"))
f = list(cal.freqs_hz)
log = open(d / "live_log.txt", "a")
print("live S11 at J_RX, target f0 = 17.330 MHz.  Trimmer UP moves the match DOWN.  Ctrl-C to stop.")
with AD3(config=0) as ad3:
    ad3.safe_state()
    k = 0
    try:
        while True:
            s = calib.tuning_sweep(ad3, f, cal, f0_hz=F0, amplitude_v=0.1, n_avg=2)
            k += 1
            db = s.s11_db
            i = int(np.argmin(db))
            g = s.at(F0)
            z = 50 * (1 + g) / (1 - g)
            off = (s.freqs_hz[i] - F0) / 1e3
            line = (f"[{time.strftime('%H:%M:%S')}] #{k:3d}  best {db[i]:6.1f} dB at {s.freqs_hz[i] / 1e6:7.3f} MHz "
                    f"({off:+5.0f} kHz from f0)   at f0 {20 * np.log10(abs(g)):6.1f} dB, Z {z.real:6.1f} {z.imag:+6.1f}j ohm")
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()
            np.savez(d / "live_last.npz", freqs_hz=s.freqs_hz, s11=s.s11)
    except KeyboardInterrupt:
        print("stopped")
