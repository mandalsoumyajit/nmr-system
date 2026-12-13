"""v1 bring-up, receiver noise repeated (argument: repeats per mode): repeat the RX/clamped noise measurement several times in each mode, to see
whether the probe-connected noise is stationary.  Nothing transmitted."""
import sys
import time

import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib  # noqa: E402

F0 = 17.33e6
N = int(sys.argv[1]) if len(sys.argv) > 1 else 4


def stats(s, clamped):
    p = s.psd_clamped_v2_hz if clamped else s.psd_v2_hz
    f = s.f_rf_hz
    pk = (f > 17.6e6) & (f < 18.2e6)
    off = (f > 19.5e6) & (f < 20.5e6)
    return (np.sqrt(np.median(p[np.abs(f - F0) <= 50e3])) * 1e6, np.sqrt(np.median(p[pk])) * 1e6,
            np.sqrt(np.median(p[off])) * 1e6)


t0 = time.time()
with AD3() as ad3:
    for k in range(N):
        for direct in (False, True):
            s = calib.noise_spectrum(ad3, f0_hz=F0, compare_clamped=True, direct=direct)
            r, c = stats(s, False), stats(s, True)
            print(f"t={time.time() - t0:5.1f} s {'direct  ' if direct else 'bandpass'}  "
                  f"RX f0 {r[0]:6.2f} 17.6-18.2 {r[1]:6.2f} 19.5-20.5 {r[2]:6.2f} | "
                  f"clamped f0 {c[0]:5.2f} 17.6-18.2 {c[1]:5.2f} 19.5-20.5 {c[2]:5.2f}  (uV/rtHz, medians)", flush=True)
