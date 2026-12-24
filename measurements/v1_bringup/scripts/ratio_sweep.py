"""v1 bring-up: the length of the 180 that gives the largest echo, on water, with the 90 fixed and both at full drive.
Usage: ratio_sweep.py <tag> [passes=6] [t90_us=5] [ratios=1,1.2,1.4,1.6,1.8,2,2.2] [f_MHz=17.46]
In a gradient a 180 shorter than two 90s refocuses a wider band, so the best t180/t90 is expected below 2.  Every point is a
CPMG train of 4,092 echoes at tE 130 us, 2 scans PAP, 5 s apart; the sweep runs up, then down, and so on, so a steady drift
cancels.  About 1.3 minutes a pass.
The leak: at every echo's centre W1's pattern plays the 90 again behind a closed gate, and about 200 mV of that burst comes
through, against 20 mV of water.  A PAP pair cancels it but for the change of phase or gain between its two scans; the rest is
told from the water by its sharpness (water).  On simulated echoes with a real burst added this changes the ratios below by under
1 % for a 200 kHz line, and by up to 8 % (at the shortest 180s) for a line much wider than the pulses.
Three numbers from the water's echo at the start of the train:
  peak   its height (it depends on the demodulator's band, +-400 kHz here),
  area   its integral: the spins on resonance,
  snr    the root of its energy: the signal-to-noise a matched filter gets.
All relative to a ratio of 2; errors from the scatter of the passes.
Writes <date>_ratio/<tag>.npz/.json/.png next to scripts/.  --fit <run.npz> repeats the analysis without hardware."""
import datetime
import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import cpmg, record as rec  # noqa: E402

RECOVERY_S = 5.0
GRID = np.arange(-25e-6, 25.01e-6, 0.5e-6)       # clear of the 180s and of the receiver's recovery
BAND = (230e3, 350e3)                           # (Hz) the burst's first side lobe: hardly any water
BLOCK = 124                                     # echoes averaged into one shape: 33 blocks a train


def params(t90_us, ratio, f_mhz=17.46, **kw):
    base = dict(f0_hz=f_mhz * 1e6, t90_s=t90_us * 1e-6, t180_s=t90_us * ratio * 1e-6, tx_amplitude_v=3.8, echo_spacing_s=130e-6,
                n_echoes=4092, n_scans=2, phase_cycle="pap", repetition_s=RECOVERY_S, max_retries=8, reference="pulse180",
                bandwidth_hz=0.4e6, divider=30, keep_trace=False)
    return cpmg.CPMGParams(**{**base, **kw})


def shape_of(iq, t, centres_s):
    """(blocks, GRID): the echoes about their nominal centres, averaged in blocks of BLOCK."""
    n = len(centres_s) // BLOCK * BLOCK
    z = np.array([np.interp(c + GRID, t, iq) for c in centres_s[:n]])
    return z.reshape(-1, BLOCK, len(GRID)).mean(axis=1)


def leaky(scans):
    """Whether each ratio's scans hold the leak's burst, more of it than of water (runs before cpmg.GATE_CLOSED)."""
    burst = np.abs((scans[:, :, 0] - scans[:, :, 1]).mean(axis=(0, 2))).max(axis=1) / 2
    return burst > np.abs(scans.mean(axis=(0, 2, 3))).max(axis=1)


def water(scans):
    """The water's echo at the train's start, the leak removed, from scans (passes, ratios, 2, blocks, GRID).
    Each scan is first turned to the phase of its burst, which the whole scan shares.  Half the pair's difference is then the burst.
    What the pair's mean holds of it, and of its slope (a shift in time between the scans), is fitted where only a sharp burst reaches,
    BAND from the carrier, block by block.  The blocks are averaged with the weights of the decay beside the burst."""
    sign = np.array([1, -1])[None, None, :, None, None]
    hot, side = np.abs(GRID) < 2e-6, (np.abs(GRID) > 5e-6) & (np.abs(GRID) < 16e-6)
    f = np.abs(np.fft.fftfreq(len(GRID), GRID[1] - GRID[0]))
    band = (f >= BAND[0]) & (f <= BAND[1])
    ref = (scans * sign).mean(axis=(0, 2, 3))
    turn = np.einsum("pkibg,kg->pki", (scans * sign)[..., hot], ref[:, hot].conj())
    old = leaky(scans)
    scans = scans * np.exp(-1j * np.angle(np.where(old[None, :, None], turn, 1.0)))[..., None, None]
    mean, burst = scans.mean(axis=2), ((scans[:, :, 0] - scans[:, :, 1]) / 2).mean(axis=(0, 2))
    clean = np.zeros_like(mean)
    for k in range(mean.shape[1]):
        if not old[k]:
            clean[:, k] = mean[:, k]
            continue
        parts = np.array([burst[k], np.gradient(burst[k])])
        y = mean[:, k].reshape(-1, len(GRID))
        c = np.linalg.lstsq(np.fft.fft(parts)[:, band].T, np.fft.fft(y)[:, band].T, rcond=None)[0]
        clean[:, k] = (y - c.T @ parts).reshape(mean[:, k].shape)
    first = clean[:, :, :8].mean(axis=(0, 2))
    d = np.einsum("pkbg,kg->kb", clean[..., side], first[:, side].conj()).real
    d = d / d[:, :3].mean(axis=1, keepdims=True)
    return np.einsum("pkbg,kb->pkg", clean, d) / (d ** 2).sum(axis=1)[None, :, None], np.abs(burst).max(axis=1), d


def measure(ad3, t90_us, ratios, passes, f_mhz=17.46, progress=print, save=None, **kw):
    """Every scan's echo shape, receiver phase applied: (passes, ratios, 2 scans, blocks, GRID)."""
    lim = cpmg.read_limits(ad3)
    ps = [params(t90_us, r, f_mhz, **kw) for r in ratios]
    out = np.zeros((passes, len(ratios), 2, ps[0].n_echoes // BLOCK, len(GRID)), complex)
    for p in ps:
        probs = cpmg.check(p, lim)[0]
        if probs:
            raise SystemExit(f"refused: {probs}")
    centres = [cpmg.compile_cpmg(p, lim).echo_centres_s for p in ps]
    for n in range(passes):
        for k in (range(len(ratios)) if n % 2 == 0 else reversed(range(len(ratios)))):
            def keep(i, scan):
                rot = np.exp(-1j * (scan.reference_rad + np.radians(scan.step.receiver_deg)))
                out[n, k, i] = shape_of(scan.iq * rot, scan.t, centres[k])
            for again in (True, True, False):
                try:
                    res = cpmg.run_cpmg(ad3, ps[k], progress=keep)
                    break
                except rec.RecordError as exc:          # the PC lost samples: the pair is measured again
                    progress(f"pass {n + 1} t180/t90 {ratios[k]:.2f}: {exc}")
                    if not again:
                        raise
            z, side = out[n, k], np.argmin(np.abs(np.abs(GRID) - 8e-6))      # beside the burst
            progress(f"pass {n + 1} t180/t90 {ratios[k]:.2f}: leak {np.abs(z[0] - z[1]).max() / 2 * 1e3:4.0f} mV, water 8 us beside it "
                     f"{np.abs(z.mean(axis=0)[:4, side].mean()) * 1e3:5.1f} mV, attempts {res.attempts}")
        if save is not None:
            save(out[: n + 1])
    return out


def analyse(ratios, scans):
    """{name: (value, error)} per ratio, relative to the ratio nearest 2; the mean shapes; the burst (V)."""
    leak = np.abs((scans[:, :, 0] - scans[:, :, 1]).mean(axis=2)).max(axis=2).mean(axis=1) / 2
    shapes, burst, _ = water(scans)
    shapes = shapes * np.exp(-1j * np.angle(shapes[..., np.abs(GRID) < 6e-6].sum(axis=-1)))[..., None]
    if leaky(scans).all():
        shapes = shapes * (leak.mean() / leak)[:, None, None]   # the receiver's gain, pass by pass
    mean = shapes.mean(axis=0)
    ref = int(np.argmin(np.abs(np.asarray(ratios) - 2.0)))
    norm = np.sqrt((np.abs(mean) ** 2).sum(axis=1))
    top = np.argmax(np.abs(mean), axis=1)
    k = np.arange(len(ratios))
    sign = lambda z: np.exp(-1j * np.angle(z))       # noqa: E731
    per = {"peak": (shapes[:, k, top] * sign(mean[k, top])).real,
           "area": (shapes.sum(axis=2) * sign(mean.sum(axis=1))).real,
           "snr": (shapes * mean.conj()[None]).sum(axis=2).real / norm}
    out = {}
    for name, y in per.items():
        m = y.mean(axis=0)
        e = y.std(axis=0, ddof=1) / np.sqrt(len(y)) if len(y) > 1 else np.zeros(len(m))
        out[name] = (m / m[ref], e / m[ref])
    return out, mean, burst


def best(ratios, y, e):
    """(ratio of the largest value, its error) from a parabola through all the points."""
    r = np.asarray(ratios, float)
    w = 1 / np.maximum(e, 0.002)
    draws = np.random.default_rng(1).normal(0, 1, (400, len(r))) / w
    tops = []
    for d in np.vstack([np.zeros(len(r)), draws]):
        c = np.polyfit(r - 1.6, y + d, 3, w=w)
        g = np.linspace(r.min(), r.max(), 601)
        tops.append(g[np.argmax(np.polyval(c, g - 1.6))])
    return float(tops[0]), float(np.std(tops[1:]))


def report(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with np.load(path) as z:
        ratios, scans, t90 = z["ratios"], z["scans"], float(z["t90_us"])
        vals, mean, burst = analyse(ratios, scans.astype(complex))
    print("the leak's burst (mV):", np.round(burst * 1e3))
    rows = {}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5))
    for (name, (y, e)), col, lab in zip(vals.items(), ("C0", "C2", "C3"), ("peak of the echo", "area of the echo", "signal-to-noise, matched filter")):
        b, be = best(ratios, y, e)
        rows[name] = dict(value=y.tolist(), error=e.tolist(), best_ratio=b, best_ratio_err=be)
        print(f"{name:5s} " + "  ".join(f"{r:g}: {v:.3f}+-{s:.3f}" for r, v, s in zip(ratios, y, e)) + f"   largest at {b:.2f} +- {be:.2f}")
        a1.errorbar(ratios, y, e, fmt="o-", color=col, capsize=3, label=lab)
    a1.axvline(2, color="0.6", ls="--", lw=1)
    a1.set(xlabel="t180 / t90", ylabel="relative to a ratio of 2", title=f"Water, t90 {t90:g} us, both pulses at full drive")
    a1.grid(alpha=0.3)
    a1.legend()
    for r, c in ((1.0, "C1"), (1.4, "C2"), (1.6, "C3"), (2.0, "C0")):
        k = int(np.argmin(np.abs(ratios - r)))
        a2.plot(GRID * 1e6, np.abs(mean[k]) * 1e3, color=c, label=f"t180 {ratios[k] * t90:g} us (ratio {ratios[k]:g})")
    a2.set(xlabel="time from the echo's nominal centre (us)", ylabel="|echo| (mV at CH1)", title="The water's echo at the start of the train, leak removed")
    a2.grid(alpha=0.3)
    a2.legend()
    fig.tight_layout()
    fig.savefig(path.with_suffix(".png"), dpi=110)
    path.with_suffix(".json").write_text(json.dumps(dict(t90_us=t90, ratios=ratios.tolist(), passes=len(scans), burst_mv=(burst * 1e3).tolist(), **rows), indent=1) + "\n",
                                         encoding="utf-8")
    print("plot", path.with_suffix(".png"))


def main():
    if sys.argv[1] == "--fit":
        return report(pathlib.Path(sys.argv[2]))
    from nmr_ad3 import AD3
    from nmr_ad3.thermometer import ScanLog
    a = sys.argv[1:] + [None] * 5
    tag, passes, t90 = a[0], int(a[1] or 6), float(a[2] or 5)
    ratios = [float(x) for x in (a[3] or "1,1.2,1.4,1.6,1.8,2,2.2").split(",")]
    out = pathlib.Path(__file__).resolve().parent.parent / f"{datetime.date.today().isoformat()}_ratio"
    out.mkdir(exist_ok=True)
    with AD3(config=5) as ad3, ScanLog(ad3, out / f"{tag}_temp.csv"):
        st = ad3.safe_state()
        print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V; {len(ratios)} ratios x {passes} passes, about "
              f"{len(ratios) * passes * 2 * RECOVERY_S / 60:.0f} min", flush=True)
        time.sleep(RECOVERY_S)
        path = out / f"{tag}.npz"

        def save(scans):                        # after every pass
            np.savez(path, ratios=ratios, scans=scans.astype(np.complex64), t90_us=t90, grid_s=GRID, block_s=BLOCK * 130e-6)
        measure(ad3, t90, ratios, passes, float(a[4] or 17.46), progress=lambda s: print(s, flush=True), save=save)
    report(path)


if __name__ == "__main__":
    main()
