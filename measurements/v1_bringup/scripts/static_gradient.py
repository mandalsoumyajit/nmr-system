"""v1 bring-up: the magnet's own (static) gradient over the sample, from water's diffusion.
Usage: static_gradient.py <tag> [passes=4] [TE1 max ms=8.2] [recovery_s=5] [f_MHz=17.46] [n_echoes=900] [t90_us=5] [W1_V=3.8]
       static_gradient.py --fit <out.png> <run.npz>[+<run.npz>...] [temperature C]          no hardware

A 90, a first echo at TE1 = (2 m + 1) tE (``hahn_periods`` = m), then a CPMG train at tE 130 us.  In a steady
gradient G the first echo is weakened by diffusion,
    S(TE1) = S0 exp(-(gamma G)^2 D TE1^3 / 12),
and the train, the same after every TE1, only reads it: all its echoes add up.  The point at TE1 = tE (m = 0) is measured but not
fitted: there every pathway through the imperfect 180s refocuses together, and at all longer TE1 only the direct one does,
which costs 7 % (50 kHz line) to 27 % (200 kHz) without any diffusion (hard-pulse simulation), the same at every m >= 1.  Two scans PAP a point; passes run
short to long, then long to short.  G follows from water's D, 2.02e-9 m^2/s at 20 C, + 2.6 % a degree, so 1 C is 1.2 % of G.

The trains are read as t1t2_map.py reads them (along the leak if there is one; its flat part discounted), but each with its own decay
(first_signal): along a train, too, the water in the strongest gradients dies first, so trains after a short and a long TE1 differ in
shape, and one shape for all reads G wrong (simulated: 7-10 % low without a leak, up to 30 % high with an unsteady one).  Two fits are printed: one
gradient, and a log-normal spread of gradients, since a curved log S against TE1^3 means the field is not one linear slope.  A transverse relaxation during TE1 (T2 of 2 s: 0.4 % at 8 ms) is left out.
Longer pulses at less voltage (t180 = 2 t90) excite a thinner slice; find the voltage with nutation_volt.py first.
Writes <date>_gradient/<tag>.npz/.json/.png next to scripts/, and <tag>_temp.csv if a thermometer is heard."""
import datetime
import json
import math
import pathlib
import sys
import time
from dataclasses import replace

import numpy as np
from scipy.optimize import curve_fit, least_squares

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2]), str(HERE)]
import t1t2_map as tm  # noqa: E402

GAMMA = 2.6752218744e8          # rad/s/T, 1H
TE = 130e-6


def water_d(temp_c):
    """Self-diffusion of water, m^2/s (Holz, Heil and Sacco 2000: D0 [T/Ts - 1]^gamma)."""
    return 1.635e-8 * ((temp_c + 273.15) / 215.05 - 1) ** 2.063


def model(te1, s0, g, spread=0.0, d=water_d(20.0)):
    """``g``: the (median) gradient; ``spread``: the rms of ln G over a log-normal distribution of gradients."""
    x = (GAMMA * g) ** 2 * d * np.asarray(te1, float) ** 3 / 12
    if spread <= 0:
        return s0 * np.exp(-x)
    u = np.linspace(-3, 3, 61)
    w = np.exp(-u * u / 2) / np.exp(-u * u / 2).sum()
    return s0 * np.exp(-np.multiply.outer(x, np.exp(2 * spread * u))) @ w


def first_signal(run, te1, d):
    """((passes, points): each train's signal at its start, mV; the train's own fit (S0, G, rms ln G, k, R)).
    Delay and train are fitted together to  S0 < exp(-(gamma G)^2 D (TE1^3 + k tE^2 t) / 12) > exp(-R t), over a log-normal spread
    of G, with free k (1: diffusion between ideal 180s) and R.  Each point is then read with the decay this gives it."""
    own, common = tm.noise(run.passes)
    w = tm.whitener(own, common, run.passes.shape[2])
    t, use, n = run.t.mean(axis=1), te1 > 1.5 * TE, math.sqrt(len(run.passes))
    y = run.passes.mean(axis=0) @ w.T
    u = np.linspace(-3, 3, 41)
    q = np.exp(-u * u / 2) / np.exp(-u * u / 2).sum()

    def trains(p, at):
        g2 = (GAMMA * p[1] * np.exp(p[2] * u)) ** 2 * d / 12
        return p[0] * (np.exp(-np.outer(at ** 3, g2)) * q) @ np.exp(-np.outer(t, p[3] * g2 * TE ** 2) - p[4] * t[:, None]).T

    top = float(run.passes[:, np.argsort(te1)[1:3], :3].mean())
    fits = [least_squares(lambda p: ((trains(p, te1[use]) @ w.T - y[use]) * n).ravel(), [top, g, 0.5, k, 0.4], x_scale=[top, g, 0.5, 1, 0.5],
                          bounds=([0, 0.05, 0.01, 0, 0], [20 * top, 20, 2.5, 20, 20])) for g in (0.7, 2.0, 5.0) for k in (1.0, 3.0)]
    p = min(fits, key=lambda b: b.cost).x
    at0 = p[0] * np.exp(-np.outer(te1 ** 3, (GAMMA * p[1] * np.exp(p[2] * u)) ** 2 * d / 12)) @ q
    s = trains(p, te1) / at0[:, None] @ w.T                 # each train's decay, 1 at t = 0
    return np.einsum("pib,ib->pi", run.passes @ w.T, s) / (s ** 2).sum(axis=1), p


def fit(te1, y, d):
    """The mean over the passes, its error (the passes' scatter, pooled), and the two fits as (values, errors, chi2/dof).
    The point at TE1 = tE is left out: there the other echo pathways add to the direct one (see the top)."""
    m = y.mean(axis=0)
    err = np.full(len(te1), np.sqrt(y.var(axis=0, ddof=1).mean() / len(y)))
    use = te1 > 1.5 * TE
    t, v, e = te1[use], m[use], err[use]
    half = t[np.argmin(np.abs(v / v.max() - math.exp(-1)))]
    g0 = math.sqrt(12 / d / half ** 3) / GAMMA
    out = []
    for f, p0, hi in ((lambda t, s, g: model(t, s, g, 0.0, d), [v.max(), g0], [np.inf, np.inf]),
                      (lambda t, s, g, w: model(t, s, g, w, d), [v.max(), g0, 0.4], [np.inf, np.inf, 3.0])):
        p, c = curve_fit(f, t, v, p0, sigma=e, absolute_sigma=True, bounds=(0, hi))
        out.append((p, np.sqrt(np.diag(c)), float((((v - f(t, *p)) / e) ** 2).sum() / (len(v) - len(p)))))
    return m, err, out


def analyse(paths, out, temp_c=20.0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    te1 = np.load(paths[0])["taus_s"]
    strong = np.argsort(te1)[:3]
    run = tm.join([tm.load(p, strong) for p in paths])
    d = water_d(temp_c)
    y, train = first_signal(run, te1, d)
    m, err, (one, two) = fit(te1, y, d)
    print(f"{len(y)} passes, scatter of a pass {err[0] * math.sqrt(len(y)):.2f} mV, leak {run.angle_deg:.0f} deg from the water; "
          f"D = {d * 1e9:.2f}e-9 m^2/s at {temp_c:g} C")
    for t, a in zip(te1, m):
        print(f"   TE1 {t * 1e3:6.3f} ms  {a:7.2f} +- {err[0]:.2f} mV")
    (s1, g1), (_, e1), c1 = one
    (s2, g2, w2), (_, e2, ew), c2 = two
    print(f"one gradient:          G = {g1:.3f} +- {e1:.3f} T/m, S0 {s1:.1f} mV, chi2/dof {c1:.2f}")
    print(f"a spread of gradients: median G = {g2:.3f} +- {e2:.3f} T/m, rms of ln G {w2:.2f} +- {ew:.2f}, S0 {s2:.1f} mV, chi2/dof {c2:.2f}")
    print(f"the trains: k = {train[3]:.2f}, R = {train[4]:.2f} /s")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5))
    tt = np.linspace(0, te1.max() * 1.02, 300)
    for a, x, xx, lab in ((a1, te1 * 1e3, tt * 1e3, "first echo time TE1 (ms)"), (a2, (te1 * 1e3) ** 3, (tt * 1e3) ** 3, "TE1^3 (ms^3)")):
        a.plot(xx, model(tt, s1, g1, 0, d), color="C3", lw=1.8, label=f"one gradient: {g1:.2f} T/m (chi2/dof {c1:.1f})")
        a.plot(xx, model(tt, s2, g2, w2, d), "--", color="0.3", lw=1.5, label=f"spread: median {g2:.2f} T/m, rms ln G {w2:.2f} (chi2/dof {c2:.1f})")
        a.errorbar(x, m, err, fmt="o", color="C0", capsize=3, label=f"water, mean of {len(y)} passes")
        a.set_xlabel(lab)
        a.set_ylabel("signal (mV at CH1)")
        a.grid(alpha=0.3)
    a1.axhline(0, color="0.6", lw=0.8)
    a1.legend()
    a2.set_yscale("log")
    a2.set_ylim(max(0.3, err[0] / 2), m.max() * 1.3)
    a2.set_title("a straight line means one gradient")
    a1.set_title(f"diffusion in the magnet's own gradient, D for {temp_c:g} C")
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)
    pathlib.Path(out).with_suffix(".json").write_text(json.dumps(dict(
        runs=[pathlib.Path(p).name for p in paths], te1_s=te1.tolist(), signal_mv=m.tolist(), err_mv=float(err[0]), d_m2_s=d,
        temperature_assumed_c=temp_c, one=dict(g_t_per_m=g1, err=e1, chi2=c1),
        spread=dict(median_g_t_per_m=g2, err=e2, rms_ln_g=w2, spread_err=ew, chi2=c2)), indent=1) + "\n", encoding="utf-8")
    print("plot", out)
    return one, two


def pulses(t90_us=5.0, w1_v=3.8, f_mhz=17.46, n_echoes=900):
    """The scan's CPMGParams.  The 10 % limit on transmit time is raised to 16 % (a 20 us 180 at tE 130 us) only for trains up to
    900 echoes at 3 V or less.  The THS3092 bridge itself turns about 1 W to heat while it transmits, much the same at half and
    at full drive (24 V x the mean current, less the output), so that is 19 mJ a scan, against 42 mJ in the 4,095-echo T1 runs."""
    from nmr_ad3 import cpmg
    return cpmg.CPMGParams(f0_hz=f_mhz * 1e6, t90_s=t90_us * 1e-6, tx_amplitude_v=w1_v, echo_spacing_s=TE, n_echoes=n_echoes,
                           n_scans=2, phase_cycle="pap", max_retries=8, reference="pulse180", bandwidth_hz=0.2e6, keep_trace=False,
                           max_tx_duty=0.16 if w1_v <= 3.0 and n_echoes <= 900 else 0.10)


def periods(te1_max):
    """m of each point: 0 to 3, then six more in equal ratios up to TE1 max.  8.2 ms covers 0.3 to 8 T/m."""
    top = int((te1_max / TE - 1) / 2)
    return sorted({0, 1, 2, 3} | {int(round(m)) for m in np.geomspace(4.6, top, 6)})


def measure(ad3, p, ms, passes, recovery_s, progress=None, sample=None):
    """(passes, points, scans, echoes): each scan's echoes, on the reference pulses' phase, volts; and TE1.
    ``sample`` (m -> echo profile) plays synthetic echoes, for the simulated AD3."""
    from nmr_ad3 import cpmg
    order = list(range(len(ms)))
    z, te1, template = np.zeros((passes, len(ms), p.n_scans, p.n_echoes), complex), np.zeros(len(ms)), None
    for k in range(passes):
        for i in order if k % 2 == 0 else order[::-1]:
            q = replace(p, hahn_periods=ms[i], repetition_s=recovery_s + (2 * ms[i] + p.n_echoes) * p.echo_spacing_s)
            if sample is not None:
                q = replace(q, synthetic_profile=sample(ms[i]))
            r = cpmg.run_cpmg(ad3, q, template=template)
            template = template or r.template                    # the strongest point's: the first
            z[k, i] = r.echoes_per_scan * np.exp(1j * math.radians(r.phase_deg))
            te1[i] = r.echo_times_s[0]
            if progress:
                progress(k, i, r)
    return z, te1


def save(path, z, te1, recovery_s, block=30, **more):
    n = z.shape[-1] // block * block
    b = z[..., :n].reshape(*z.shape[:3], -1, block).mean(axis=-1)
    np.savez(path, taus_s=te1, scans=b.mean(axis=-1), scan_trains=b, echo_t=np.arange(1, n + 1) * TE, kind="gradient",
             recovery_s=recovery_s, **more)


def main():
    if sys.argv[1] == "--fit":
        analyse(sys.argv[3].split("+"), sys.argv[2], float(sys.argv[4]) if len(sys.argv) > 4 else 20.0)
        return
    from nmr_ad3 import AD3, cpmg
    from nmr_ad3.thermometer import ScanLog

    def arg(k, default, cast=float):
        return cast(sys.argv[k]) if len(sys.argv) > k else default

    tag, passes, te_max, recovery = sys.argv[1], arg(2, 4, int), arg(3, 8.2) * 1e-3, arg(4, 5.0)
    out = HERE.parent / f"{datetime.date.today().isoformat()}_gradient"
    out.mkdir(exist_ok=True)
    p = pulses(arg(7, 5.0), arg(8, 3.8), arg(5, 17.46), arg(6, 900, int))
    ms, t0 = periods(te_max), time.time()

    def progress(k, i, r):
        print(f"{time.time() - t0:5.0f} s  pass {k + 1}  TE1 {r.echo_times_s[0] * 1e3:6.3f} ms  |first 50| {abs(r.echoes[:50].mean()) * 1e3:6.2f} mV"
              f"  noise/echo {r.noise_v * 1e3:.2f} mV  attempts {r.attempts}", flush=True)

    with AD3(config=0) as ad3, ScanLog(ad3, out / f"{tag}_temp.csv") as temp:
        st = ad3.safe_state()
        print(f"supplies V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V; t90 {p.t90_s * 1e6:g} us, W1 {p.tx_amplitude_v:g} V; {len(ms)} first echoes x {passes} passes x 2 scans, about "
              f"{2 * passes * len(ms) * (recovery + 0.8) / 60:.0f} min", flush=True)
        for m in ms:
            probs, _, _ = cpmg.check(replace(p, hahn_periods=m), cpmg.read_limits(ad3))
            if probs:
                sys.exit(f"refused at hahn_periods {m}: {probs}")
        time.sleep(recovery)
        z, te1 = measure(ad3, p, ms, passes, recovery, progress)
    save(out / f"{tag}.npz", z, te1, recovery, f_tx=p.f0_hz, t90_s=p.t90_s, w1_v=p.tx_amplitude_v)
    room = temp.summary()
    analyse([out / f"{tag}.npz"], out / f"{tag}.png", room["mean_c"] if room else 20.0)


if __name__ == "__main__":
    main()
