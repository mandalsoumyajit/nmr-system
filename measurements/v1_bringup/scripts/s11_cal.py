import datetime
import json, pathlib, sys
import numpy as np
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import calib

DAY = datetime.date.today().isoformat()
d = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_s11"
loads = ["open", "short", 50.0]
z = [np.load(d / f"{n}.npz") for n in ("open", "short", "50")]
f = z[0]["freqs_hz"]
cal = calib.OSLCal.from_loads(f, [x["m"] for x in z], loads)
np.savez(d / "probe_cal.npz", freqs_hz=cal.freqs_hz, e00=cal.e00, e11=cal.e11, e10e01=cal.e10e01,
         loads=json.dumps([str(x) for x in loads]))
# the repeats read through the calibration: how far each lands from its known value
for x, ld in zip(z, loads):
    g = cal.correct(x["m2"]); g0 = calib.load_gamma(ld, f)
    print(f"{str(ld):>5}: repeat reads back within {np.max(np.abs(g - g0)):.3f} of its Gamma")
k = len(f) // 2
print(f"e00 {abs(cal.e00[k]):.3f}  e11 {abs(cal.e11[k]):.3f}  |e10e01| {abs(cal.e10e01[k]):.3f} at {f[k]/1e6:.2f} MHz")
