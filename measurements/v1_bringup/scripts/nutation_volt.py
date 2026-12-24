"""v1 bring-up: the W1 voltage that makes a 90 of a given length, on water (nmr_ad3.calib.nutation, mode "amplitude").
Usage: nutation_volt.py <t90_us> <from_V> <to_V> <step_V> [f_MHz=17.46] [t180_us]
Without t180_us: t180 = 2 t90, and both pulses take the voltage.  With it: the 180s stay at the full 3.8 V and only the 90's
voltage is swept (its gate value, a90 = V / 3.8).  50 echoes, 4 scans PAP a point, 5 s apart: 7 points take about 3 minutes.  The voltage is where the first ten
echoes are largest (a parabola through the top three points): on a line wider than the pulses the signal does not follow a sine, and
the crossed diodes in the transmit path make B1 fall faster than W1.  10 % off costs under 5 % of the signal (hard-pulse simulation).
Writes <date>_nutation_volt/<t90>us.json/.png next to scripts/."""
import datetime
import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import calib, cpmg  # noqa: E402

RECOVERY_S = 5.0
FULL_V = 3.8


def params(t90_us, w1_v, f_mhz=17.46, t180_us=None):
    """50 echoes a scan: 16 % transmit time for 7 ms, as the pulse-length nutation of 2026-12-20 ran at full drive."""
    return cpmg.CPMGParams(f0_hz=f_mhz * 1e6, t90_s=t90_us * 1e-6, t180_s=None if t180_us is None else t180_us * 1e-6,
                           tx_amplitude_v=w1_v if t180_us is None else FULL_V, a90=1.0 if t180_us is None else w1_v / FULL_V, echo_spacing_s=130e-6, n_echoes=50, n_scans=4,
                           phase_cycle="pap", repetition_s=RECOVERY_S, max_retries=8, reference="pulse180", bandwidth_hz=0.2e6,
                           keep_trace=False, max_tx_duty=0.16)


def best(v, y):
    """(the voltage of the largest signal, whether it lies inside the sweep)."""
    k = int(np.argmax(y))
    if k in (0, len(v) - 1):
        return float(v[k]), False
    a, b, _ = np.polyfit(v[k - 1:k + 2], y[k - 1:k + 2], 2)
    return float(-b / (2 * a)), True


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from nmr_ad3 import AD3
    from nmr_ad3.thermometer import ScanLog
    t90, lo, hi, step = map(float, sys.argv[1:5])
    v = np.arange(lo, hi + 1e-9, step)
    t180 = float(sys.argv[6]) if len(sys.argv) > 6 else None
    name = f"{t90:g}us" + ("" if t180 is None else f"_t180_{t180:g}us")
    out = pathlib.Path(__file__).resolve().parent.parent / f"{datetime.date.today().isoformat()}_nutation_volt"
    out.mkdir(exist_ok=True)
    p = params(t90, float(v[len(v) // 2]), float(sys.argv[5]) if len(sys.argv) > 5 else 17.46, t180)

    def progress(k, r):
        print(f"W1 {v[k]:.2f} V: first ten echoes {abs(r.echoes[:10].mean()) * 1e3:6.2f} mV, noise/echo {r.noise_v * 1e3:.2f} mV, "
              f"attempts {r.attempts}", flush=True)

    with AD3(config=0) as ad3, ScanLog(ad3, out / f"{name}_temp.csv"):
        st = ad3.safe_state()
        print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V; {len(v)} voltages, t90 {t90:g} us, t180 {t180 or 2 * t90:g} us, about "
              f"{len(v) * p.n_scans * RECOVERY_S / 60:.0f} min", flush=True)
        time.sleep(RECOVERY_S)
        nut = calib.nutation(ad3, p, list(v if t180 is None else v / FULL_V), mode="amplitude" if t180 is None else "excite", n_sum=10, progress=progress)
    y, e = nut.amplitude_v * 1e3, nut.amplitude_err_v * 1e3
    v90, inside = best(v, y)
    print(f"largest signal {y.max():.1f} mV at W1 = {v90:.2f} V" + ("" if inside else ": at the END of the sweep, extend it"))
    (out / f"{name}.json").write_text(json.dumps(dict(t90_us=t90, t180_us=t180 or 2 * t90, only_the_90=t180 is not None, w1_v=v.tolist(), signal_mv=y.tolist(), err_mv=e.tolist(), best_v=v90,
                                                         inside=inside), indent=1) + "\n", encoding="utf-8")
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.errorbar(v, y, e, fmt="o", color="C0", capsize=3, label="first ten echoes")
    ax.axvline(v90, color="C3", lw=1.5, label=f"largest at {v90:.2f} V")
    ax.set(xlabel="W1 amplitude (V)" if t180 is None else "W1 amplitude of the 90 (V), 180s at 3.8 V", ylabel="mV at CH1", title=f"Pulse voltage, water, t90 {t90:g} us, t180 {t180 or 2 * t90:g} us")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / f"{name}.png", dpi=110)
    print("plot", out / f"{name}.png")


if __name__ == "__main__":
    main()
