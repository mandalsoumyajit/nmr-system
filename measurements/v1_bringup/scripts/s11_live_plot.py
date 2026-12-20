"""Live probe S11 at J_RX as a graph: the current sweep against the first one, f0 marked, and the
history of the match at f0.  Close the window (or Ctrl-C) to stop.  Trimmer UP moves the dip LEFT."""
import datetime
import pathlib
import sys
import time

import numpy as np
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3, calib  # noqa: E402

DAY = datetime.date.today().isoformat()

F0 = 17.33e6
d = pathlib.Path(__file__).resolve().parent.parent / f"{DAY}_s11"
cal = calib.OSLCal.load(str(d / "probe_cal.npz"))
f = list(cal.freqs_hz)
fm = np.array(f) / 1e6
log = open(d / "live_log.txt", "a")

plt.ion()
fig, (ax, axh) = plt.subplots(1, 2, figsize=(13, 6), gridspec_kw={"width_ratios": [2, 1]})
fig.canvas.manager.set_window_title("Probe S11 live - close this window to stop")
ax.axvline(F0 / 1e6, color="red", lw=2, ls="--")
ax.text(F0 / 1e6, -1.5, " f0 17.33 MHz", color="red", fontsize=12, va="bottom")
ax.set_xlabel("frequency (MHz)", fontsize=12)
ax.set_ylabel("|S11| (dB)", fontsize=12)
ax.set_ylim(-30, 0)
ax.set_xlim(fm[0], fm[-1])
ax.grid(alpha=0.3)
first, = ax.plot([], [], color="0.75", lw=1.5, label="first sweep")
cur, = ax.plot([], [], color="C0", lw=2.5, label="now")
dot, = ax.plot([], [], "o", color="C0", ms=10)
ax.legend(loc="lower left", fontsize=11)
ax.annotate("trimmer UP moves the dip LEFT", xy=(0.98, 0.03), xycoords="axes fraction", ha="right", fontsize=11)
axh.set_title("at f0 (dB): lower is better", fontsize=12)
axh.set_xlabel("seconds", fontsize=12)
axh.grid(alpha=0.3)
hist, = axh.plot([], [], color="C3", lw=2)
big = fig.suptitle("", fontsize=18)

t0 = time.time()
ts, hs = [], []
k = 0
with AD3(config=0) as ad3:
    ad3.safe_state()
    try:
        while plt.fignum_exists(fig.number):
            s = calib.tuning_sweep(ad3, f, cal, f0_hz=F0, amplitude_v=0.1, n_avg=2)
            k += 1
            db = s.s11_db
            i = int(np.argmin(db))
            g = s.at(F0)
            at0 = 20 * np.log10(abs(g))
            off = (s.freqs_hz[i] - F0) / 1e3
            if k == 1:
                first.set_data(fm, db)
            cur.set_data(fm, db)
            dot.set_data([fm[i]], [db[i]])
            ts.append(time.time() - t0)
            hs.append(at0)
            hist.set_data(ts, hs)
            axh.relim()
            axh.autoscale_view()
            big.set_text(f"dip {fm[i]:.3f} MHz ({off:+.0f} kHz from f0)     at f0: {at0:.1f} dB")
            big.set_color("green" if abs(off) <= 20 and at0 < -12 else "black")
            fig.canvas.draw_idle()
            plt.pause(0.05)
            line = (f"[{time.strftime('%H:%M:%S')}] #{k:3d}  best {db[i]:6.1f} dB at {fm[i]:7.3f} MHz "
                    f"({off:+5.0f} kHz)   at f0 {at0:6.1f} dB")
            log.write(line + "\n")
            log.flush()
            np.savez(d / "live_last.npz", freqs_hz=s.freqs_hz, s11=s.s11)
    except KeyboardInterrupt:
        pass
print("stopped")
