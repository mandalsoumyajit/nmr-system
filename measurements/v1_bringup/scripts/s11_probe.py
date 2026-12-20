"""The probe's S11 at J_RX through the calibrated tee, switch held in RX with the clamp off."""
import datetime
import pathlib, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib

DAY = datetime.date.today().isoformat()
F0 = 17.33e6
d = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_s11"
tag = sys.argv[1] if len(sys.argv) > 1 else "probe"
cal = calib.OSLCal.load(str(d / "probe_cal.npz"))
f = list(cal.freqs_hz)
with AD3(config=0) as ad3:
    print(ad3.safe_state())
    s = calib.tuning_sweep(ad3, f, cal, f0_hz=F0, amplitude_v=0.1, n_avg=4)
    s2 = calib.tuning_sweep(ad3, f, cal, f0_hz=F0, amplitude_v=0.1, n_avg=4)
np.savez(d / f"{tag}.npz", freqs_hz=s.freqs_hz, s11=s.s11, s11_2=s2.s11)
calib.plot(s, str(d / f"{tag}.png"), "probe S11 at J_RX (switch in RX, clamp off)")
print(s.describe())
print(f"repeat differs by at most {np.max(np.abs(s.s11 - s2.s11)):.3f}")
db = s.s11_db; k = int(np.argmin(db)); g = s.at(F0)
print(f"best {db[k]:.1f} dB at {s.freqs_hz[k]/1e6:.3f} MHz; at f0 {20*np.log10(abs(g)):.1f} dB, "
      f"Z(f0) = {50*(1+g)/(1-g):.1f} ohm")
for i in range(0, len(f), 10):
    z = s.z_ohm[i]
    print(f"  {f[i]/1e6:6.2f} MHz  {db[i]:6.1f} dB  Z = {z.real:7.1f} {z.imag:+7.1f}j")
