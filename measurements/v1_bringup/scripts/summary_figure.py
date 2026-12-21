"""v1 bring-up: the four-panel summary of 2026-12-20 (probe S11, a water echo, nutation, the T2 train),
drawn from the data filed in the 2026-12-20_* folders.  Writes 2026-12-20_summary/nmr_first_signals.png."""
import json
import pathlib

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

M = pathlib.Path(__file__).resolve().parent.parent
OUT = M / "2026-12-20_summary"
OUT.mkdir(exist_ok=True)
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "axes.edgecolor": INK2, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.titlelocation": "left",
                     "axes.titlesize": 14, "axes.titleweight": "bold", "axes.titlecolor": INK})

fig, ax = plt.subplots(2, 2, figsize=(14, 9))
(a, b), (c, d) = ax

# A: the probe's match, before and after the trimmer
s0, s1 = np.load(M / "2026-12-20_s11/probe.npz"), np.load(M / "2026-12-20_s11/live_last.npz")
db = lambda g: 20 * np.log10(np.abs(g))
a.plot(s0["freqs_hz"] / 1e6, db(s0["s11"]), color=INK2, lw=1.5, ls="--")
a.plot(s1["freqs_hz"] / 1e6, db(s1["s11"]), color=BLUE, lw=2.2)
a.annotate("as assembled", xy=(17.63, -12.6), xytext=(17.95, -13.4), color=INK2, fontsize=11,
           arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
a.text(16.15, -9.0, "after tuning", color=INK, fontsize=11)
a.annotate("", xy=(17.47, -15.3), xytext=(16.9, -9.3), arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
a.set_xlim(15.4, 19.3)
a.set_ylim(-17, 0)
a.set_xlabel("frequency (MHz)")
a.set_ylabel("|S11| (dB)")
a.set_title("1  The probe, tuned to the magnet")

# B: one averaged spin echo
z = np.load(M / "2026-12-20_cpmg/bb_1738.npz")
P = float(z["te"])
t, tr = z["trace_t"], z["trace"].astype(complex)
k = np.floor((t - P / 4 + P / 2) / P)
tm = t - P / 4 - k * P
sel = (k >= 1) & (k <= 200)
edges = np.arange(-30e-6, 30e-6 + 1e-12, 0.5e-6)
idx = np.digitize(tm[sel], edges)
cen = 0.5 * (edges[1:] + edges[:-1])
v = np.array([tr[sel][idx == i].mean() for i in range(1, len(edges))])
v = v * np.exp(-1j * np.angle(v[np.argmax(np.abs(v))]))
b.plot(cen * 1e6, v.real * 1e3, color=BLUE, lw=2.2)
b.axhline(0, color=INK2, lw=0.8)
b.set_xlim(-30, 30)
b.set_xlabel("time from the echo centre (\u00b5s)")
b.set_ylabel("signal (mV)")
b.set_title("2  A proton spin echo from water")
b.text(5, 0.8 * v.real.max() * 1e3, "200 echoes \u00d7 8 scans,\naveraged", color=INK2, fontsize=11)

# C: nutation, pulse length
n = json.loads((M / "2026-12-20_nutation_17p46/nutation.json").read_text())
x, y, e = np.array(n["t90_us"]), np.array(n["amplitude_mv"]), np.array(n["err_mv"])
c.errorbar(x, y, e, fmt="o-", color=BLUE, ms=8, lw=1.5, capsize=0)
i = int(np.argmax(y))
c.annotate(f"90\u00b0 pulse \u2248 {x[i]:.0f} \u00b5s", xy=(x[i], y[i]), xytext=(x[i] + 1.6, y[i] + 1),
           color=INK, fontsize=11, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
c.axhline(0, color=INK2, lw=0.8)
c.set_ylim(-2, 46)
c.set_xlabel("pulse length t90 (\u00b5s), t180 = 2 t90")
c.set_ylabel("echo amplitude (mV)")
c.set_title("3  Nutation: calibrating the pulses")

# D: T2 decay
z = np.load(M / "2026-12-20_t2/c5_water_minus_empty.npz")
t, yy = z["echo_t"], z["diff"].real
nb = 64
kk = len(t) // nb * nb
tb, yb = t[:kk].reshape(-1, nb).mean(1), yy[:kk].reshape(-1, nb).mean(1)
eb = z["diff"].imag[:kk].std() / np.sqrt(nb)
A, T2 = 0.03152, 0.308
d.errorbar(tb * 1e3, yb * 1e3, eb * 1e3, fmt="o", color=BLUE, ms=6, capsize=0, label="echo amplitude (64-echo means)")
tt = np.linspace(0, t.max(), 300)
d.plot(tt * 1e3, A * np.exp(-tt / T2) * 1e3, color=ORANGE, lw=2.2, label="exponential fit")
d.text(250, 27, "T2 = 308 \u00b1 16 ms", color=INK, fontsize=13, fontweight="bold")
d.text(250, 23.5, "4,095 echoes in one 0.53 s train", color=INK2, fontsize=11)
d.axhline(0, color=INK2, lw=0.8)
d.set_ylim(-3, 40)
d.set_xlabel("time (ms)")
d.set_ylabel("echo amplitude (mV)")
d.set_title("4  CPMG echo train: T2 of tap water")
d.legend(frameon=False, loc="upper right", fontsize=10, labelcolor=INK2)

fig.suptitle("First NMR signals from a home-built 17.5 MHz spectrometer", x=0.012, y=0.985, ha="left", fontsize=19,
             fontweight="bold", color=INK)
fig.text(0.012, 0.938, "5 mm tube of tap water in a 0.41 T permanent magnet; Analog Discovery 3 + custom RF front end",
         fontsize=12, color=INK2)
fig.tight_layout(rect=(0, 0, 1, 0.965), h_pad=2.2, w_pad=2.5)
fig.savefig(OUT / "nmr_first_signals.png", dpi=150, facecolor="white")
print(OUT / "nmr_first_signals.png")
