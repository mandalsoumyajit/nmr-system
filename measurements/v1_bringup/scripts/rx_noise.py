"""v1 bring-up, receiver noise (python measurements/v1_bringup/scripts/rx_noise.py <tag>): AFE load (USB current with V+/V- off vs on) and the receiver noise with the T/R
switch in RX vs the RX input clamped, band-pass sampled as an acquisition records it, and direct at
125 MS/s.  W1 and W2 stay at 0 V; nothing is transmitted.  Writes <date>_rx_noise_<tag>.png/.npz one folder up."""
import datetime
import pathlib
import sys
import time
from ctypes import byref, c_double, c_int

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib  # noqa: E402
from nmr_ad3 import hardware as hw  # noqa: E402

F0 = 17.33e6
OUT = str(pathlib.Path(__file__).resolve().parent.parent)   # measurements/v1_bringup
TAG = sys.argv[1] if len(sys.argv) > 1 else "run"     # e.g. li_ion, bench_supply
STEM = f"{datetime.date.today().isoformat()}_rx_noise_{TAG}"


def usb_ma(ad3, n=10):
    vals = []
    for _ in range(n):
        ad3.dwf.FDwfAnalogIOStatus(ad3.hdwf)
        v = c_double()
        ad3.dwf.FDwfAnalogIOChannelNodeStatus(ad3.hdwf, c_int(hw.AIO_SYSMON), c_int(hw.AIO_NODE_USB_CURRENT), byref(v))
        vals.append(v.value)
        time.sleep(0.05)
    return 1e3 * float(np.median(vals))


def peak(s, clamped=False):
    p = s.psd_clamped_v2_hz if clamped else s.psd_v2_hz
    sel = (s.f_rf_hz > 15e6) & (s.f_rf_hz < 21e6)
    k = np.argmax(np.where(sel, p, 0))
    return s.f_rf_hz[k], np.sqrt(p[k])


with AD3() as ad3:
    on = usb_ma(ad3)
    ad3.dwf.FDwfDigitalIOOutputEnableSet(ad3.hdwf, 0)
    ad3.dwf.FDwfDigitalIOConfigure(ad3.hdwf)
    ad3.dwf.FDwfDigitalOutReset(ad3.hdwf)
    ad3.dwf.FDwfDigitalOutConfigure(ad3.hdwf, c_int(0))
    for ch in (hw.AIO_VPLUS, hw.AIO_VMINUS):
        ad3.dwf.FDwfAnalogIOChannelNodeSet(ad3.hdwf, c_int(ch), c_int(hw.AIO_NODE_ENABLE), c_double(0.0))
    ad3.dwf.FDwfAnalogIOConfigure(ad3.hdwf)
    time.sleep(0.5)
    off = usb_ma(ad3)
    ad3.safe_state()
    print(f"USB current: supplies on {on:.0f} mA, off {off:.0f} mA: the AFE's AD3 side takes about {on - off:.0f} mA")

    ns = calib.noise_spectrum(ad3, f0_hz=F0, compare_clamped=True)
    print(ns.describe())
    nd = calib.noise_spectrum(ad3, f0_hz=F0, compare_clamped=True, direct=True)
    print("direct, 125 MS/s:")
    print(nd.describe())

for name, s in (("band-pass", ns), ("direct", nd)):
    fr, ar = peak(s)
    fc, ac = peak(s, True)
    print(f"{name} peaks 15-21 MHz: RX {ar * 1e6:.2f} uV/rtHz at {fr / 1e6:.3f} MHz; clamped {ac * 1e6:.2f} uV/rtHz at {fc / 1e6:.3f} MHz")

np.savez(OUT + rf"\{STEM}.npz", f=ns.f_rf_hz, rx=ns.psd_v2_hz, cl=ns.psd_clamped_v2_hz,
         fd=nd.f_rf_hz, rxd=nd.psd_v2_hz, cld=nd.psd_clamped_v2_hz, fs=ns.fs_hz)
fig, ax = plt.subplots(2, 1, figsize=(10, 8))
for a, s, title in ((ax[0], ns, f"band-pass sampled ({ns.fs_hz / 1e6:.3f} MS/s), the zone holding f0"),
                    (ax[1], nd, "direct, 125 MS/s")):
    a.semilogy(s.f_rf_hz / 1e6, np.sqrt(s.psd_v2_hz) * 1e9, lw=0.7, label="switch in RX (probe)")
    a.semilogy(s.f_rf_hz / 1e6, np.sqrt(s.psd_clamped_v2_hz) * 1e9, lw=0.7, label="RX input clamped")
    a.axvline(F0 / 1e6, color="k", ls=":", lw=0.8)
    a.set_xlabel("RF frequency (MHz)")
    a.set_ylabel("CH1 noise (nV/rtHz)")
    a.set_title(f"{TAG}: {title}")
    a.legend()
    a.grid(True, which="both", alpha=0.3)
fig.tight_layout()
fig.savefig(OUT + rf"\{STEM}.png", dpi=110)
print("plot:", OUT + rf"\{STEM}.png")
