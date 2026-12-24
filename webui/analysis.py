"""Processing of saved runs, no hardware: two-dimensional maps (T1-T2, D-T2, and the package's own 2D datasets) and diffusion.

A result is saved as a run of its own in ``<date>_analysis``, so it is listed, opened and exported like any other."""

from __future__ import annotations

import importlib.util
import json
import math
import os
import pathlib
import threading
import time
from typing import Any

import numpy as np
from scipy.optimize import curve_fit

from . import runs
from . import views as v
from .experiments import Gradient, Outcome, leak_free, tm_run

NEEDS_MRSD = {"t1t2", "dt2", "stored"}
TITLES = {"t1t2": "T1-T2 map", "dt2": "D-T2 map", "diffusion": "Diffusion coefficient", "gradient": "Gradient from a known sample", "stored": "2D map"}


def maps_available() -> bool:
    """MR Spin Dynamics installed, or named by SPIN_DYNAMICS_SRC; looked up without importing it."""
    src = os.environ.get("SPIN_DYNAMICS_SRC")
    return importlib.util.find_spec("spin_dynamics") is not None or bool(src and (pathlib.Path(src) / "spin_dynamics").is_dir())


def suits(f: pathlib.Path | None) -> list[str]:
    """The analyses a data file can be used for."""
    if f is None:
        return []
    try:
        with np.load(f) as d:
            names = set(d.files)
            if {"header", "signal_v", "indirect", "echo_times_s"} <= names:
                return ["stored"]
            if not {"scan_trains", "kind", "scans", "taus_s"} <= names or d["scans"].shape[0] < 2:
                return []
            kind = str(d["kind"])
            if kind == "gradient":
                return ["diffusion", "dt2"] + (["gradient"] if may_be_known(d) else [])
            return ["t1t2"] if kind in ("inversion", "saturation") and len(d["taus_s"]) > 5 else []
    except (OSError, ValueError, KeyError):
        return []


def may_be_known(d: Any) -> bool:
    """Whether a diffusion run can give the gradient: not one made to find D, and not an older one on a sample that is not water."""
    about = json.loads(str(d["metadata"])) if "metadata" in d.files else {}
    find, sample = (about.get("settings") or {}).get("find"), about.get("sample") or ""
    return find == "gradient" or find is None and (not sample or "water" in sample.lower())


# ------------------------------------------------------------------ the gradients measured so far
def gradients(library: runs.Library, simulated: bool) -> list[dict]:
    """Every gradient measured with a known sample, the newest first.  A simulated one is never used for a real run, nor the reverse."""
    out = []
    for r in library.find():
        js = r.file(".json")
        if (r.root == "simulated") != simulated or js is None or not r.folder.name.endswith(("_gradient", "_analysis")):
            continue
        try:
            j = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        s = j.get("spread") if isinstance(j, dict) else None
        if not isinstance(s, dict) or s.get("median_g_t_per_m") is None or not (r.root == "bringup" or j.get("known") and j.get("status") == "done"):
            continue                                            # before "known" was kept, any sample was taken for water
        nz = r.file(".npz")
        out.append(dict(id=r.id, name=r.stem, date=str(j.get("date") or r.folder.name[:10]), where=r.root, g=s["median_g_t_per_m"], g_err=s["err"], spread=s["rms_ln_g"],
                        known=j.get("known") or f"water at {j.get('temperature_assumed_c', 20):g} \u00b0C", pulses=j.get("pulses") or (pulses(nz) if nz else None), made=js.stat().st_mtime))
    return sorted(out, key=lambda q: (q["date"][:10], q["where"] != "bringup", q["made"], q["name"]), reverse=True)


def pulses(f: Any) -> list[float]:
    """(90 in us, W1 in V, MHz) of a diffusion run; the first bring-up runs, which do not say, had these."""
    with np.load(f) as d:
        return [float(d[k]) * u if k in d.files else other for k, u, other in (("t90_s", 1e6, 5.0), ("w1_v", 1.0, 3.8), ("f_tx", 1e-6, 17.46))]


def same_pulses(a: Any, b: Any) -> bool:
    return bool(a and b) and abs(a[0] / b[0] - 1) < 0.05 and abs(a[1] / b[1] - 1) < 0.05 and abs(a[2] - b[2]) < 0.03


def choose(found: list[dict], used: Any) -> dict | None:
    """The newest gradient measured with these pulses, or else the newest."""
    return next((q for q in found if same_pulses(q["pulses"], used)), found[0] if found else None)


def told(c: dict, used: Any = None) -> str:
    text = f"Gradient {c['g']:.2f} \u00b1 {c['g_err']:.2f} T/m, spread {c['spread']:.2f}, from {c['name']} ({c['known']}, {c['date']})."
    return text if used is None or same_pulses(c["pulses"], used) else text + " It was measured with other pulses, which see another part of the magnet's field: measure it again with these."


def reading(c: dict, temp_c: float, used: Any = None) -> dict:
    return dict(g=c["g"], g_err=c["g_err"], spread=c["spread"], temp_c=temp_c, gradient_from=c["id"], told=told(c, used))


NO_GRADIENT = "Measure the gradient first: run Diffusion with 1, the gradient, on water or another sample whose D is known."


# ------------------------------------------------------------------ the analyses
def together(arrays: list[dict], strong: Any = None) -> Any:
    """Runs of the same measurement put together, as the bring-up script joins them with +."""
    import t1t2_map as tm
    got = [tm_run(a, strong) for a in arrays]
    if len({leak_free(r) for r in got}) > 1:
        raise ValueError("these runs were made before and after the transmitter's leak was removed, so they cannot be put together")
    return tm.join(got)


def share(m: Any) -> dict:
    return v.number("Its share of the signal", m.peaks[0].fraction * 100, unit="%")


def t1t2(arrays: list[dict], x: dict) -> Outcome:
    import t1t2_map as tm
    m, q = tm.process(together(arrays))
    p = m.peaks[0]
    plot = v.heat("map", "T1-T2 map", "T2 (ms)", "T1 (s)", m.grid2 * 1e3, m.grid1, m.f_v / m.f_v.max(),
                  [dict(x=q["t2_s"] * 1e3, y=q["t1_s"], label="one-exponential fits")])
    numbers = [v.number("T1 of the main peak", p.x1, q["err"][0], "s", main=True), v.number("T2 of the main peak, on average", p.x2 * 1e3, q["err"][1] * 1e3, "ms"), share(m),
               v.number("T1 from a simple fit", q["t1_s"], unit="s"), v.number("Smoothing chosen", m.strength, digits=2)]
    return Outcome([plot], numbers, dict(peaks=[vars(k) for k in m.peaks], strength=m.strength, chi2=m.chi2),
                   dict(map=m.f_v, map_t1_s=m.grid1, map_t2_s=m.grid2),
                   ["The smoothing widens every peak, and on water most of the spread in T2 is diffusion in the magnet's own gradient."])


EARLY_S = 25e-3
IN_TRAIN = 1.5          # diffusion between the imperfect 180s of a train, against ideal ones (the bring-up's water run: 1.49)
TURNS = 4               # of the D-T2 map, each putting the data right with the one before
D_MOST = 1e-8           # no liquid here diffuses faster; water 2e-9


def weights(spread: float) -> tuple[np.ndarray, np.ndarray]:
    """G^2 over its median's square, and how much of the sample has it: the log-normal of ``static_gradient.model``."""
    u = np.linspace(-3, 3, 61)
    w = np.exp(-u * u / 2)
    return np.exp(2 * spread * u), w / w.sum()


def relaxation(run: Any, te1: np.ndarray, g: float, spread: float, d: float) -> tuple[float, float]:
    """(1/s, its error): how fast the signal also relaxes during the first echo.  In an oil that is no small part of what is lost
    there, and would pass for diffusion.  Read from the start of the trains after the short first echoes, where 130 us between the
    180s leaves little diffusion; that little is taken off."""
    import static_gradient as sg
    t = run.t.mean(axis=1)
    early = t < max(EARLY_S, t[min(4, len(t)) - 1] * 1.001)
    short = [i for i in np.argsort(te1) if te1[i] > 1.5 * sg.TE][:3]
    r, w = weights(spread)
    lost = np.exp(-IN_TRAIN * (sg.GAMMA * g) ** 2 * d * sg.TE ** 2 / 12 * np.outer(t[early], r)) @ w
    y = run.passes[:, short][:, :, early].mean(axis=1) / lost
    if early.sum() < 3 or (y.mean(axis=0) <= 0).any():
        return 0.0, 0.0
    line = lambda q: -np.polyfit(t[early], np.log(q), 1)[0]
    n = len(y)
    each = [line(q) for q in ((y.sum(axis=0) - p) / (n - 1) for p in y) if (q > 0).all()] if n > 1 else []     # one pass left out at a time
    err = math.sqrt((n - 1) * np.var(each)) if len(each) == n else 0.0
    return max(0.0, float(line(y.mean(axis=0)))), err


def longer(x: float, te_ms: float) -> str:
    """What to say if too little signal is lost to diffusion; ``x``: ln of the loss at the longest first echo."""
    want = min(20.0, te_ms * (3 / max(x, 1e-3)) ** (1 / 3))
    return (f"Diffusion took only {(1 - math.exp(-x)) * 100:.0f} % of the signal at the longest first echo ({te_ms:.1f} ms), so other small losses matter, such as "
            f"the coupling between the protons of an oil, and D may read too high. " + (f"Repeat with a longest first echo of about {want:.0f} ms." if want > te_ms * 1.1 else ""))


def diffusion(arrays: list[dict], x: dict) -> Outcome:
    """D of the sample, the gradient and its spread being known (from a run on a known sample)."""
    import static_gradient as sg
    te1 = np.asarray(arrays[0]["taus_s"], float)
    run = together(arrays, np.argsort(te1)[:3])
    # the D given here only scales the gradient of the trains' own fit, not the signals it returns
    y = sg.first_signal(run, te1, sg.water_d(x["temp_c"]))[0]
    m, err = y.mean(axis=0), np.full(len(te1), np.sqrt(y.var(axis=0, ddof=1).mean() / len(y)))
    use = te1 > 1.5 * sg.TE
    g, spread, g_err = x["g"], x["spread"], x.get("g_err", 0.0)
    f = lambda t, s, d9: sg.model(t, s, g, spread, d9 * 1e-9)

    def fitted(rate: float) -> tuple:
        up = np.exp(rate * te1)
        v0, last = (m * up)[use].max(), max((m * up)[use][-1], err[0])
        half = te1[use][-1] if last > v0 / math.e else te1[use][np.argmin(np.abs(m[use] * up[use] / v0 - 1 / math.e))]
        d0 = 12 * max(0.02, min(1.0, math.log(v0 / last))) / ((sg.GAMMA * g) ** 2 * half ** 3) * 1e9
        p, c = curve_fit(f, te1[use], (m * up)[use], [v0, min(d0, 50.0)], sigma=(err * up)[use], absolute_sigma=True, bounds=(0, [np.inf, 100.0]))
        return p, c, up

    rate, r_err, p = 0.0, 0.0, fitted(0.0)[0]
    for _ in range(4):
        rate, r_err = relaxation(run, te1, g, spread, p[1] * 1e-9)
        p, c, up = fitted(rate)
    m, err = m * up, err * up
    chi2 = float((((m[use] - f(te1[use], *p)) / err[use]) ** 2).sum() / max(1, use.sum() - 2))
    total = math.sqrt(c[1, 1] * max(1.0, chi2) + (2 * p[1] * g_err / g) ** 2 + (fitted(rate + r_err)[0][1] - p[1]) ** 2)
    tt = np.linspace(0, te1.max() * 1.02, 200)
    water = sg.water_d(x["temp_c"]) * 1e9
    plot = v.plot("curve", "Signal lost to diffusion", "time of the first echo (ms)", "signal (mV at CH1)",
                  [v.series(f"free water at {x['temp_c']:g} \u00b0C", tt * 1e3, sg.model(tt, p[0], g, spread, water * 1e-9), "line", "muted"),
                   v.series(f"fit, D = {p[1]:.2g}", tt * 1e3, f(tt, *p), "line", "fit"), v.series("sample", te1 * 1e3, m, err=err)],
                  note="T2 decay during the first echo is taken off; the first point is not fitted: other echo pathways add to it")
    notes = [x["told"]] if x.get("told") else []
    lost = math.log(p[0] / max(f(te1.max(), *p), 1e-9))
    if lost < 0.8:
        notes.append(longer(lost, te1.max() * 1e3).strip())
    if chi2 > 3:
        notes.append("The curve does not fit well: the sample probably has more than one D (make its D-T2 map), or the gradient does not suit this run.")
    unit = "\u00d7 10\u207b\u2079 m\u00b2/s"
    return Outcome([plot], [v.number("D", p[1], total, unit, main=True), v.number("Free water at that temperature", water, unit=unit), v.number("Gradient used", g, g_err or None, "T/m"),
                            v.number("T2 decay taken off", (math.exp(rate * te1.max()) - 1) / math.exp(rate * te1.max()) * 100, unit="%", digits=2, help="Of the signal, at the longest first echo."),
                            v.number("Misfit", chi2, digits=2, help="Chi-squared per degree of freedom: near 1 is a good fit.")],
                   dict(d_m2_s=p[1] * 1e-9, d_err_m2_s=total * 1e-9, g_t_per_m=g, rms_ln_g=spread, gradient_from=x.get("gradient_from"), relaxation_per_s=rate, relaxation_err_per_s=r_err, chi2=chi2),
                   dict(taus_s=te1, signal_v=m / 1e3, err_v=err / 1e3), notes)


def gradient(arrays: list[dict], x: dict) -> Outcome:
    """The gradient, the sample being water at the temperature given, or one whose D is."""
    a = dict(arrays[0])
    if len(arrays) > 1:
        together(arrays, np.argsort(a["taus_s"])[:3])       # refuses runs that do not belong together
        for k in ("scans", "scan_trains"):
            a[k] = np.concatenate([q[k] for q in arrays])
    o = Gradient.report(a, x["temp_c"], x["known_d"] * 1e-9 if x.get("known") == "other" else None)
    o.record["pulses"] = [float(a[k]) * u if k in a else other for k, u, other in (("t90_s", 1e6, 5.0), ("w1_v", 1.0, 3.8), ("f_tx", 1e-6, 17.46))]
    return o


def dt2(arrays: list[dict], x: dict) -> Outcome:
    """D-T2, from a run in the magnet's gradient: the first echo at TE1 loses < exp(-(gamma G)^2 D TE1^3 / 12) >, averaged over the
    measured spread of G, so that the spread does not pass for one of D.  Two losses depend on both axes, which the inversion cannot
    take: T2 decay during TE1, and diffusion along the train, where the strongest gradients die first.  The data are put right for
    them with the map found so far, and inverted again."""
    import static_gradient as sg
    import t1t2_map as tm
    from nmr_ad3 import twod
    te1 = np.asarray(arrays[0]["taus_s"], float)
    run = together(arrays, np.argsort(te1)[:3])
    n = len(run.passes)
    own, common = tm.noise(run.passes)
    w = tm.whitener(own / math.sqrt(n), common / math.sqrt(n), run.t.shape[0])
    use = te1 > 1.5 * sg.TE                         # at TE1 = tE other echo pathways add
    b = (sg.GAMMA * x["g"]) ** 2 * te1[use] ** 3 / 12
    y = run.passes.mean(axis=0)[use]
    g1, g2 = np.geomspace(0.05 / b.max(), D_MOST, 36), np.geomspace(4 * run.t[0].mean(), 30 * run.t.max(), 36)
    r, share_of = weights(x["spread"])
    k1 = np.exp(-b[:, None, None] * g1[None, :, None] * r) @ share_of
    decay = twod.kernel("t2", run.t.ravel(), g2).reshape(*run.t.shape, len(g2)).mean(axis=1)
    k2, during = w @ decay, np.exp(-te1[use][:, None] / g2)
    along = b[:, None] + (sg.GAMMA * x["g"]) ** 2 * IN_TRAIN * sg.TE ** 2 * run.t.mean(axis=1) / 12         # b of the first echo and the train so far
    lasts = np.exp(-along[:, :, None, None] * g1[:, None] * r) @ share_of                                   # (points, blocks, D)
    u1, u2 = twod._compress(k1, 1e-4, 20)[0], twod._compress(k2, 1e-4, 20)[0]

    def invert(data: np.ndarray, strength: float | None = None) -> tuple:
        """Smoothed as t1t2_map.invert chooses it: the strongest that costs no more than 4 in the total chi-squared."""
        if strength is not None:
            return twod.ilt2d(k1, k2, data, 1.0, g1, g2, strengths=[strength])
        f = twod.ilt2d(k1, k2, data, 1.0, g1, g2, strengths=[1e-4])[0]
        least = float(np.mean((u1.T @ (data - k1 @ f @ k2.T) @ u2) ** 2))
        target = least + 4 * max(least, 1.0) / (u1.shape[1] * u2.shape[1])
        f, strength, chi2 = twod.ilt2d(k1, k2, data, math.sqrt(target), g1, g2, strengths=tm.STRENGTHS)
        return f, strength, chi2 * target

    up = np.exp(relaxation(run, te1, x["g"], x["spread"], 0.0)[0] * te1[use])[:, None]
    f, strength, chi2 = invert((y * up) @ w.T)
    for k in range(TURNS):
        up = np.clip((k1 @ f @ decay.T) / np.maximum(np.einsum("itd,dc,tc,ic->it", lasts, f, decay, during, optimize=True), 1e-12), 1.0, 10.0)
        f, strength, chi2 = invert((y * up) @ w.T, strength if k < TURNS - 1 else None)
    peaks = twod._peaks(f, g1, g2, 0.05)
    if not peaks:
        raise ValueError("no peak was found: too little signal in this run")
    over_d = np.cumsum(f.sum(axis=1)) / f.sum()
    low, mid, high = (float(np.exp(np.interp(q, over_d, np.log(g1)))) * 1e9 for q in (0.1, 0.5, 0.9))
    d = sg.water_d(x["temp_c"]) * 1e9
    p = peaks[0]
    marks = [dict(x=p.x2 * 1e3, y=d, label=f"free water at {x['temp_c']:g} \u00b0C")] if p.x1 * 1e9 > d / 10 else []
    plot = v.heat("map", "D-T2 map", "T2 (ms)", "D (10\u207b\u2079 m\u00b2/s)", g2 * 1e3, g1 * 1e9, f / f.max(), marks)
    unit = "\u00d7 10\u207b\u2079 m\u00b2/s"
    notes = ([x["told"]] if x.get("told") else []) + ["The spread of the magnet's gradient is allowed for. The smoothing still widens every peak, so even a liquid with a single D shows a range."]
    lost = -math.log(max(float((k1[-1] @ f).sum() / f.sum()), 1e-9))
    if lost < 0.8:
        notes.append(longer(lost, te1.max() * 1e3).strip())
    floor = 0.2 / b.max()
    if f[g1 < floor].sum() > 0.1 * f.sum():
        notes.append(f"This run cannot tell a D below about {floor * 1e9:.2g} {unit} from none: what the map shows there is uncertain.")
    return Outcome([plot], [v.number("D of the main peak, on average", p.x1 * 1e9, unit=unit, main=True), v.number("T2 of the main peak, on average", p.x2 * 1e3, unit="ms"),
                            v.number("Its share of the signal", p.fraction * 100, unit="%"), v.number("D of the middle of the signal", mid, unit=unit),
                            v.number("80 % of the signal has a D of", f"{low:.2g} to {high:.2g}", unit=unit), v.number("Gradient used", x["g"], x.get("g_err") or None, "T/m"),
                            v.number("Smoothing chosen", strength, digits=2)],
                   dict(peaks=[vars(k) for k in peaks], strength=strength, chi2=chi2, g_t_per_m=x["g"], rms_ln_g=x["spread"], gradient_from=x.get("gradient_from"), d_10_50_90_m2_s=[q * 1e-9 for q in (low, mid, high)]),
                   dict(map=f, map_d_m2_s=g1, map_t2_s=g2, b_s_per_m2=b), notes)


def stored(path: pathlib.Path) -> Outcome:
    """A dataset saved by ``nmr_ad3.twod.Dataset2D.save``: T1-T2, D-T2 or T2-T2."""
    from nmr_ad3 import twod
    data = twod.Dataset2D.load(str(path))
    m = data.invert()
    name, unit = twod.AXES[m.kind]
    k, unit = (1e3, "ms") if unit == "s" else (1e9, "\u00d7 10\u207b\u2079 m\u00b2/s")
    numbers = []
    for i, p in enumerate(m.peaks[:4]):
        numbers += [v.number(f"Peak {i + 1}: {name}", p.x1 * k, unit=unit, main=i == 0), v.number("T2", p.x2 * 1e3, unit="ms"), v.number("share", p.fraction * 100, unit="%")]
    return Outcome([v.heat("map", data.experiment, "T2 (ms)", f"{name} ({unit})", m.grid2 * 1e3, m.grid1 * k, m.f_v / m.f_v.max())], numbers,
                   dict(peaks=[vars(p) for p in m.peaks], strength=m.strength, chi2=m.chi2), dict(map=m.f_v, map_indirect=m.grid1, map_t2_s=m.grid2), [])


def number(x: dict, key: str, lo: float, hi: float, default: float, what: str) -> float:
    try:
        y = float(x.get(key, default))
    except (TypeError, ValueError):
        raise ValueError(f"{what}: a number is needed") from None
    if not lo <= y <= hi:                           # also refuses a NaN
        raise ValueError(f"{what}: {y:g} is outside {lo:g} to {hi:g}")
    return y


class Analyst:
    """One analysis at a time, in its own thread."""

    def __init__(self, library: runs.Library):
        self.library = library
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.state: dict = dict(state="none")
        self._suits: dict[tuple, list[str]] = {}

    def choices(self) -> dict:
        """What can be done, and with which runs."""
        out: dict[str, list] = {k: [] for k in TITLES}
        for r in self.library.find():
            f = r.file(".npz")
            if f is None or r.folder.name.endswith("_analysis"):
                continue
            key = (str(f), f.stat().st_mtime)
            if key not in self._suits:
                self._suits[key] = suits(f)
            for k in self._suits[key]:
                out[k].append(self.library.brief(r))
        return dict(maps=maps_available(), needs=sorted(NEEDS_MRSD), titles=TITLES, runs={k: sorted(q, key=lambda b: b["date"], reverse=True) for k, q in out.items()},
                    gradients=[dict(q, simulated=sim) for sim in (False, True) for q in gradients(self.library, sim)])

    def start(self, kind: str, ids: list, raw: dict, name: str = "") -> None:
        if kind not in TITLES:
            raise ValueError("no such analysis")
        if kind in NEEDS_MRSD and not maps_available():
            raise ValueError("2D maps need MR Spin Dynamics, which was not found")
        found = [self.library.get(str(i)) for i in ids]
        if not found or None in found or len(found) > 8 or (kind == "stored" and len(found) > 1):
            raise ValueError("choose a run")
        if any(kind not in suits(r.file(".npz")) for r in found):
            raise ValueError("this run cannot be used for that analysis")
        x = dict(temp_c=number(raw, "temp_c", 0, 60, 20, "Temperature"), known=str(raw.get("known", "water")), known_d=number(raw, "known_d", 0.001, 20, 2, "Its D"))
        if x["known"] not in ("water", "other"):
            raise ValueError("Known sample: not one of the choices")
        if kind in ("diffusion", "dt2"):
            sims = {r.root == "simulated" for r in found}
            if len(sims) > 1:
                raise ValueError("simulated and real runs cannot be put together")
            have, used, want = gradients(self.library, sims.pop()), pulses(found[0].file(".npz")), str(raw.get("gradient") or "")
            c = next((q for q in have if q["id"] == want), None) if want else choose(have, used)
            if c is None:
                raise ValueError("that gradient was not found" if want and have else NO_GRADIENT)
            x.update(reading(c, x["temp_c"], used))
        with self._lock:
            if self.state["state"] == "working":
                raise ValueError("another analysis is still running")
            self.state = dict(state="working", kind=kind, started=time.time())
        self._thread = threading.Thread(target=self._work, args=(kind, found, x, name), name="analysis", daemon=True)
        self._thread.start()

    def _work(self, kind: str, found: list, x: dict, name: str) -> None:
        try:
            files = [r.file(".npz") for r in found]
            if kind == "stored":
                o = stored(files[0])
            else:
                arrays = []
                for f in files:
                    with np.load(f) as d:
                        arrays.append({k: d[k] for k in d.files})
                o = dict(t1t2=t1t2, dt2=dt2, diffusion=diffusion, gradient=gradient)[kind](arrays, x)
            sim = any(r.root == "simulated" for r in found)
            title = f"{'SIMULATED ' if sim else ''}{TITLES[kind]}"
            stem = runs.new_stem(self.library.roots["simulated" if sim else "measured"], time.strftime("%Y-%m-%d"), "analysis",
                                 runs.safe_name(name) or runs.safe_name(f"{kind}_{found[0].stem}"))
            used = {"t1t2": (), "stored": (), "gradient": ("known", "temp_c" if x["known"] == "water" else "known_d")}.get(kind, ("temp_c", "g", "g_err", "spread", "gradient_from"))
            samples = list(dict.fromkeys(s for s in ((self.library.view(r.id) or {}).get("sample") for r in found) if s))     # each once
            record = dict(o.record, sample="\n---\n".join(samples), format="nmr_ui 1", experiment=f"analysis_{kind}", title=title, simulated=sim, status="done", date=time.strftime("%Y-%m-%d %H:%M"),
                          settings=dict(runs=", ".join(r.id for r in found), **{k: x[k] for k in used}), numbers=o.numbers, notes=o.notes)
            runs.save(stem, record, o.arrays or dict(done=1), o.plots, f"{title}  {', '.join(r.stem for r in found)}")
            out = dict(state="done", id=f"{'simulated' if sim else 'measured'}/{stem.parent.name}/{stem.name}", record={k: o.record.get(k) for k in ("one", "spread")})
        except (Exception, SystemExit) as exc:  # noqa: BLE001     also the scripts' way of refusing a run
            out = dict(state="failed", message=str(exc) or type(exc).__name__)
        with self._lock:
            self.state = v.clean(dict(out, kind=kind))

    def join(self, timeout_s: float = 60.0) -> None:
        if self._thread is not None:
            self._thread.join(timeout_s)
