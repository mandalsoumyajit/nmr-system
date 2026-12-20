"""The averaged echo shape and the signal frequency from a saved CPMG trace.
Usage: echo_shape.py <run.npz> [<control.npz>|-] <out_tag> [echoes_from] [echoes_to]
The trace (scan-averaged, phase-cycled IQ, demodulated at f_TX; a tone at f_TX + df comes out as
exp(+j 2 pi df t) in this zone) is folded on the echo period: every sample placed at its offset
from its echo's centre, echoes k = from..to averaged in 0.25 us bins.  A control run (no sample, same
f_TX and timing) is subtracted when given.  The frequency comes from the echo's spectrum (zero-
padded FFT of the folded echo between the 180s): the |S|^2-weighted centroid and the peak."""
import datetime
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

run = np.load(sys.argv[1])
ctl = np.load(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] != "-" else None
tag = sys.argv[3]
k0 = int(sys.argv[4]) if len(sys.argv) > 4 else 1
k1 = int(sys.argv[5]) if len(sys.argv) > 5 else 10**9
out = pathlib.Path(__file__).resolve().parent.parent / f"{datetime.date.today().isoformat()}_echo_shape"
out.mkdir(exist_ok=True)
P = float(run["te"]) if "te" in run.files else float(run["echo_t"][1] - run["echo_t"][0])
f_tx = float(run["f_tx"])
t90 = float(run["t90"]) if "t90" in run.files else 4e-6
PARITY = sys.argv[7] if len(sys.argv) > 7 else "all"
half_gap = float(sys.argv[6]) * 1e-6 if len(sys.argv) > 6 else 40e-6   # the window kept: clear of each 180 and the receiver recovery after it


def folded(z):
    t, tr = z["trace_t"], z["trace"].astype(complex)
    k = np.floor((t - P / 4 + P / 2) / P)
    tm = t - P / 4 - k * P
    n = len(z["echo_t"])
    sel = (k >= k0) & (k <= min(k1, n))
    if PARITY in ("odd", "even"):
        sel &= (k % 2 == (1 if PARITY == "odd" else 0))
    edges = np.arange(-P / 2, P / 2 + 1e-12, 0.25e-6)
    idx = np.digitize(tm[sel], edges)
    c = 0.5 * (edges[1:] + edges[:-1])
    v = np.array([tr[sel][idx == i].mean() if np.any(idx == i) else np.nan for i in range(1, len(edges))])
    return c, v


c, v = folded(run)
if ctl is not None:
    _, vc = folded(ctl)
    v = v - vc
ok = np.isfinite(v) & (np.abs(c) < half_gap)
cc, vv = c[ok], v[ok]
# the echo centre: the |v|-weighted mean time over the window
w = np.abs(vv) ** 2
tc = float((w * cc).sum() / w.sum())
# spectrum: the folded echo (between the 180s) zero-padded, its time origin at the echo centre
dt = 0.25e-6
nfft = 1 << 14
seg = np.nan_to_num(vv)
spec = np.fft.fftshift(np.fft.fft(seg * np.exp(0j), nfft)) * np.exp(-2j * np.pi * np.fft.fftshift(np.fft.fftfreq(nfft, dt)) * (cc[0] - tc))
fr = np.fft.fftshift(np.fft.fftfreq(nfft, dt))
band = np.abs(fr) < 300e3
p2 = np.abs(spec[band]) ** 2
df_centroid = float((fr[band] * p2).sum() / p2.sum())
df_peak = float(fr[band][np.argmax(p2)])
# phase slope across the echo, |v|-weighted, over the central part
core = np.abs(vv) > 0.5 * np.abs(vv).max()
ph = np.unwrap(np.angle(vv[core]))
A = np.vstack([cc[core], np.ones(core.sum())]).T
sl = np.linalg.lstsq(A * np.abs(vv[core])[:, None], ph * np.abs(vv[core]), rcond=None)[0][0]
df_slope = sl / (2 * np.pi)
fwhm = np.ptp(cc[np.abs(vv) > 0.5 * np.abs(vv).max()])
print(f"{sys.argv[1]}: f_TX {f_tx / 1e6:.5f} MHz, tE {P * 1e6:.3f} us, echoes {k0}..{min(k1, len(run['echo_t']))}"
      + (f", control subtracted" if ctl is not None else ""))
print(f"   echo peak |v| {np.abs(vv).max() * 1e3:.2f} mV at {tc * 1e6:+.2f} us from the nominal centre, |v| > half max over {fwhm * 1e6:.1f} us")
print(f"   offset from f_TX: spectrum centroid {df_centroid / 1e3:+.1f} kHz, spectrum peak {df_peak / 1e3:+.1f} kHz, "
      f"phase slope across the echo {df_slope / 1e3:+.1f} kHz")
print(f"   -> signal at {(f_tx + df_centroid) / 1e6:.4f} MHz (centroid), {(f_tx + df_peak) / 1e6:.4f} MHz (peak)")

fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5))
a1.plot(c * 1e6, np.abs(v) * 1e3, "k", lw=1.5, label="|echo|")
a1.plot(c * 1e6, v.real * 1e3, lw=1, label="real")
a1.plot(c * 1e6, v.imag * 1e3, lw=1, label="imag")
a1.axvspan(-P / 2 * 1e6, -half_gap * 1e6, color="0.9")
a1.axvspan(half_gap * 1e6, P / 2 * 1e6, color="0.9")
lim = 1.3 * np.abs(vv).max() * 1e3
a1.set_ylim(-lim, lim)
a1.set_xlabel("time from the echo centre (us); grey: the 180s")
a1.set_ylabel("mV at CH1")
a1.set_title(f"averaged echo, echoes {k0}-{min(k1, len(run['echo_t']))}, f_TX {f_tx / 1e6:.4f} MHz"
             + (" (minus no-sample control)" if ctl is not None else ""))
a1.legend()
a1.grid(alpha=0.3)
a2.plot((f_tx + fr[band]) / 1e6, np.abs(spec[band]) / np.abs(spec[band]).max(), "C0")
a2.axvline(f_tx / 1e6, color="0.5", ls=":", label="f_TX")
a2.axvline((f_tx + df_centroid) / 1e6, color="C3", ls="--", label=f"centroid {(f_tx + df_centroid) / 1e6:.4f} MHz")
a2.set_xlabel("frequency (MHz)")
a2.set_ylabel("|spectrum of the echo| (normalised)")
a2.set_title("echo spectrum (zero-padded)")
a2.legend()
a2.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(out / f"{tag}.png", dpi=110)
print("   plot", out / f"{tag}.png")
