"""v1 bring-up: where the receive noise comes from.  Nothing is transmitted.
Usage: noise_source.py <tag> [repeats=6]          about 6 s: the noise with the probe connected and with the receiver's input clamped
       noise_source.py --plot <out.png> <run.npz> [<run.npz> ...]      no hardware: the runs over one another
Take one run with everything connected, then one for each cable unplugged.  A run is written to <date>_noise_source/<tag>.npz next to
scripts/: f (Hz), rx and cl (V^2/Hz, the median of the repeats), rx_f0 and cl_f0 (each repeat's density at 17.46 MHz, V/rtHz).
--plot also compares the probe's S11 (2026-12-20, after trimming) with the shape of the first run's noise: noise that comes in through the
coil follows sqrt(1 - |S11|^2), noise that comes in where transmitter, probe and receiver meet follows |1 + S11|."""
import datetime
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
F0 = 17.46e6


def at(f, psd, f0=F0, half=50e3):
    return float(np.sqrt(np.median(psd[np.abs(f - f0) <= half])))


def measure(tag, repeats):
    from nmr_ad3 import AD3, calib
    with AD3() as ad3:
        runs = [calib.noise_spectrum(ad3, f0_hz=F0, compare_clamped=True) for _ in range(repeats)]
    f, rx, cl = runs[0].f_rf_hz, [r.psd_v2_hz for r in runs], [r.psd_clamped_v2_hz for r in runs]
    a, b = [at(f, p) for p in rx], [at(f, p) for p in cl]
    for x, y in zip(a, b):
        print(f"   at {F0 / 1e6:.2f} MHz: probe {x * 1e6:5.2f}, clamped {y * 1e6:5.2f} uV/rtHz")
    out = HERE.parent / f"{datetime.date.today().isoformat()}_noise_source"
    out.mkdir(exist_ok=True)
    np.savez_compressed(out / f"{tag}.npz", f=f, rx=np.median(rx, axis=0).astype(np.float32), cl=np.median(cl, axis=0).astype(np.float32), rx_f0=a, cl_f0=b)
    print("saved", out / f"{tag}.npz")


def shape(f, extra, s11):
    """Correlation of the extra noise, over the receiver's own, with the two ways in, 16.8-19.2 MHz."""
    g = np.linspace(16.8e6, 19.2e6, 121)
    s = np.interp(g, s11["freqs_hz"], s11["s11"].real) + 1j * np.interp(g, s11["freqs_hz"], s11["s11"].imag)
    h = np.interp(g, f, extra)
    return {k: float(np.corrcoef(q, h)[0, 1]) for k, q in (("coil", np.sqrt(np.clip(1 - abs(s) ** 2, 0, None))), ("junction", abs(1 + s)))}


def plot(out, paths):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.ndimage import median_filter
    fig, ax = plt.subplots(figsize=(10, 5.6))
    report = []
    for i, p in enumerate(paths):
        with np.load(p) as d:
            f, rx, cl = d["f"], median_filter(d["rx"], 61), median_filter(d["cl"], 61)
        ax.semilogy(f / 1e6, np.sqrt(rx) * 1e6, color=("C3", "C0", "C2", "C1")[i % 4], ls=("-", "-", "--", ":")[i % 4], lw=2, label=pathlib.Path(p).stem)
        r = dict(run=pathlib.Path(p).name, **{f"{k}_{c}_mhz_uv_rthz": round(at(f, q, c * 1e6) * 1e6, 2) for c in (17.33, 17.46, 17.85, 20.0) for k, q in (("probe", rx), ("clamped", cl))})
        if i == 0:
            r["shape"] = shape(f, np.sqrt(np.clip(rx - cl, 0, None) / cl), np.load(HERE.parent / "2026-12-20_s11" / "live_last.npz"))
        report.append(r)
        print(r)
    ax.semilogy(f / 1e6, np.sqrt(cl) * 1e6, color="0.5", lw=1.6, label="receiver alone (input clamped)")
    ax.axvline(F0 / 1e6, color="k", ls=":", lw=1.2)
    ax.set(xlim=(16.8, 20.8), ylim=(1, 60), xlabel="frequency (MHz)", ylabel="noise at CH1 (uV/rtHz)", title="Receive noise, by what is connected (dotted: where we work)")
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    pathlib.Path(out).with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "--plot":
        plot(sys.argv[2], sys.argv[3:])
    else:
        measure(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6)
