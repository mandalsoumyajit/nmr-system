"""v1 bring-up: a water CPMG train minus a no-sample train at the same settings (both from
t2_scan.py), echo by echo as vectors in their common reference frame (the per-scan echoes, before the
processing's own phasing, averaged over the cycle), then phased and fitted with and without an offset.
Usage: t2_subtract.py <water.npz> <empty.npz> <out_tag>   (paths as given; the output goes next to the water file)"""
import pathlib
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3.fit import fit_exponential  # noqa: E402

w_path, c_path, tag = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
w, c = np.load(w_path), np.load(c_path)
out = w_path.resolve().parent
t = w["echo_t"]
aw, ac = w["per_scan"].mean(0), c["per_scan"].mean(0)
for name, a in (("water", aw), ("empty", ac)):
    m = a.mean()
    print(f"{name}: mean over the train {abs(m) * 1e3:.2f} mV at {np.degrees(np.angle(m)):.1f} deg; "
          f"first 50 {abs(a[:50].mean()) * 1e3:.2f} mV at {np.degrees(np.angle(a[:50].mean())):.1f} deg")
d = aw - ac
dr = d * np.exp(-1j * np.angle(d[:100].mean()))
print(f"difference: imag mean {dr.imag.mean() * 1e3:+.2f} mV, imag rms {dr.imag.std() * 1e3:.2f} mV")
f0 = fit_exponential(t, dr.real, offset=False)
f1 = fit_exponential(t, dr.real, offset=True)
print("no offset:  ", f0.describe())
print("with offset:", f1.describe())
np.savez(out / f"{tag}.npz", echo_t=t, diff=dr)

# 64-echo means, for the eye
nb = 64
k = len(t) // nb * nb
tb, yb = t[:k].reshape(-1, nb).mean(1), dr.real[:k].reshape(-1, nb).mean(1)
eb = dr.imag[:k].std() / np.sqrt(nb)
fig, ax = plt.subplots(figsize=(10, 5.5))
ax.plot(t * 1e3, dr.real * 1e3, ".", ms=1.5, color="C0", alpha=0.25, label="water minus no-sample (real), each echo")
ax.errorbar(tb * 1e3, yb * 1e3, eb * 1e3, fmt="o", ms=4, color="C0", label=f"means of {nb} echoes")
tt = np.linspace(0, t.max(), 400)
ax.plot(tt * 1e3, f0.model(tt) * 1e3, "r-", lw=2,
        label=f"A exp(-t/T2): T2 = {f0.t_s * 1e3:.0f} +- {f0.t_err_s * 1e3:.0f} ms, A = {f0.amplitude * 1e3:.1f} mV")
ax.plot(tt * 1e3, f1.model(tt) * 1e3, "C2--", lw=1.5,
        label=f"+ C: T2 = {f1.t_s * 1e3:.0f} +- {f1.t_err_s * 1e3:.0f} ms, C = {f1.offset * 1e3:.1f} +- {f1.offset_err * 1e3:.1f} mV")
ax.axhline(0, color="0.7", lw=0.8)
lim = 1.6 * max(abs(yb).max(), f0.amplitude) * 1e3
ax.set_ylim(-0.5 * lim, lim)
ax.set_xlabel("time after the 90 (ms)")
ax.set_ylabel("mV at CH1")
ax.set_title(f"CPMG, water minus no-sample, {len(t)} echoes, f_TX {float(w['f_tx']) / 1e6:.4f} MHz, "
             f"t90 {float(w['t90']) * 1e6:.1f} us")
ax.legend(fontsize=9)
ax.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(out / f"{tag}.png", dpi=110)
print("plot", out / f"{tag}.png")
