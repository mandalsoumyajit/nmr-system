"""One S11 calibration load, measured non-interactively (labs/probe_tuning.py cal, one load per call).
Same grid as probe_tuning: f0 17.33 MHz, span 4 MHz, 101 points, W1 0.1 V.  Saves the raw ratio."""
import datetime
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib  # noqa: E402

DAY = datetime.date.today().isoformat()

F0, SPAN, N, AMP, NAVG = 17.33e6, 4e6, 101, 0.1, 4
OUT = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_s11"   # measurements/v1_bringup/<date>_s11
OUT.mkdir(exist_ok=True)
name = sys.argv[1]
f = list(np.linspace(F0 - SPAN / 2, F0 + SPAN / 2, N))
with AD3(config=0) as ad3:
    m = calib.measure_load(ad3, f, amplitude_v=AMP, n_avg=NAVG)
    m2 = calib.measure_load(ad3, f, amplitude_v=AMP, n_avg=NAVG)
np.savez(OUT / f"{name}.npz", freqs_hz=np.array(f), m=m, m2=m2)
rep = float(np.max(np.abs(m - m2)))
print(f"{name}: |m| {np.abs(m).min():.4f}-{np.abs(m).max():.4f}, phase {np.degrees(np.angle(m[0])):.1f} -> "
      f"{np.degrees(np.angle(m[-1])):.1f} deg; repeat differs by at most {rep:.2e}")
for k in (0, N // 2, N - 1):
    print(f"   {f[k] / 1e6:6.2f} MHz  m = {m[k].real:+.4f} {m[k].imag:+.4f}j")
