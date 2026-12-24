"""Processing of saved runs, no hardware: two-dimensional maps (T1-T2, D-T2, and the package's own 2D datasets) and diffusion.

A result is saved as a run of its own in ``<date>_analysis``, so it is listed, opened and exported like any other."""

from __future__ import annotations

import importlib.util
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
TITLES = {"t1t2": "T1-T2 map", "dt2": "D-T2 map", "diffusion": "Diffusion coefficient", "gradient": "Gradient from water", "stored": "2D map"}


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
                return ["diffusion", "gradient", "dt2"]
            return ["t1t2"] if kind in ("inversion", "saturation") and len(d["taus_s"]) > 5 else []
    except (OSError, ValueError, KeyError):
        return []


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


def dt2(arrays: list[dict], x: dict) -> Outcome:
    """Gradient runs as D-T2: in a steady gradient G the first echo at TE1 has b = (gamma G)^2 TE1^3 / 12."""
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
    y = run.passes.mean(axis=0)[use] @ w.T
    g1, g2 = np.geomspace(0.05 / b.max(), 5 / b.min(), 36), np.geomspace(4 * run.t[0].mean(), 10 * run.t.max(), 36)
    k1 = twod.kernel("diffusion", b, g1)
    k2 = w @ twod.kernel("t2", run.t.ravel(), g2).reshape(*run.t.shape, len(g2)).mean(axis=1)
    # smoothing as t1t2_map.invert chooses it: the strongest that costs no more than 4 in the total chi-squared
    u1, u2 = twod._compress(k1, 1e-4, 20)[0], twod._compress(k2, 1e-4, 20)[0]
    f = twod.ilt2d(k1, k2, y, 1.0, g1, g2, strengths=[1e-4])[0]
    least = float(np.mean((u1.T @ (y - k1 @ f @ k2.T) @ u2) ** 2))
    target = least + 4 * max(least, 1.0) / (u1.shape[1] * u2.shape[1])
    f, strength, chi2 = twod.ilt2d(k1, k2, y, math.sqrt(target), g1, g2, strengths=tm.STRENGTHS)
    peaks = twod._peaks(f, g1, g2, 0.05)
    d = sg.water_d(x["temp_c"])
    marks = [dict(x=peaks[0].x2 * 1e3, y=d * 1e9, label=f"free water at {x['temp_c']:g} \u00b0C")] if peaks else []
    plot = v.heat("map", "D-T2 map", "T2 (ms)", "D (10\u207b\u2079 m\u00b2/s)", g2 * 1e3, g1 * 1e9, f / f.max(), marks)
    p = peaks[0]
    return Outcome([plot], [v.number("D of the main peak, on average", p.x1 * 1e9, unit="\u00d7 10\u207b\u2079 m\u00b2/s", main=True), v.number("T2 of the main peak, on average", p.x2 * 1e3, unit="ms"),
                            v.number("Its share of the signal", p.fraction * 100, unit="%"), v.number("Gradient used", x["g"], unit="T/m"), v.number("Smoothing chosen", strength, digits=2)],
                   dict(peaks=[vars(k) for k in peaks], strength=strength, chi2=chi2 * target, g_t_per_m=x["g"]), dict(map=f, map_d_m2_s=g1, map_t2_s=g2, b_s_per_m2=b),
                   [f"The map takes the gradient as {x['g']:g} T/m everywhere. In this magnet it varies over the sample, so even plain water is drawn out along D."])


def diffusion(arrays: list[dict], x: dict) -> Outcome:
    """D of the sample, the gradient and its spread being known (from a run on water)."""
    import static_gradient as sg
    te1 = np.asarray(arrays[0]["taus_s"], float)
    # the D given here only scales the gradient of the trains' own fit, not the signals it returns
    y = sg.first_signal(together(arrays, np.argsort(te1)[:3]), te1, sg.water_d(x["temp_c"]))[0]
    m, err = y.mean(axis=0), np.full(len(te1), np.sqrt(y.var(axis=0, ddof=1).mean() / len(y)))
    use = te1 > 1.5 * sg.TE
    g, spread, g_err = x["g"], x["spread"], x.get("g_err", 0.0)
    f = lambda t, s, d9: sg.model(t, s, g, spread, d9 * 1e-9)
    p, c = curve_fit(f, te1[use], m[use], [m[use].max(), 2.0], sigma=err[use], absolute_sigma=True, bounds=(0, [np.inf, 100.0]))
    chi2 = float((((m[use] - f(te1[use], *p)) / err[use]) ** 2).sum() / max(1, use.sum() - 2))
    fit_err = math.sqrt(c[1, 1] * max(1.0, chi2))
    total = math.hypot(fit_err, 2 * p[1] * g_err / g)
    tt = np.linspace(0, te1.max() * 1.02, 200)
    water = sg.water_d(x["temp_c"]) * 1e9
    plot = v.plot("curve", "Signal lost to diffusion", "time of the first echo (ms)", "signal (mV at CH1)",
                  [v.series(f"free water at {x['temp_c']:g} \u00b0C", tt * 1e3, sg.model(tt, p[0], g, spread, water * 1e-9), "line", "muted"),
                   v.series(f"fit, D = {p[1]:.2f}", tt * 1e3, f(tt, *p), "line", "fit"), v.series("sample", te1 * 1e3, m, err=err)],
                  note="the first point is not fitted: other echo pathways add to it")
    notes = ["D goes with 1/G\u00b2, so an error in the gradient counts twice."]
    if chi2 > 5:
        notes.insert(0, "The curve does not fit well: the gradient or its spread may be wrong for this run, or the sample has more than one D.")
    return Outcome([plot], [v.number("D", p[1], total, "\u00d7 10\u207b\u2079 m\u00b2/s", main=True), v.number("Free water at that temperature", water, unit="\u00d7 10\u207b\u2079 m\u00b2/s"),
                            v.number("Gradient used", g, g_err or None, "T/m"), v.number("Misfit", chi2, digits=2, help="Chi-squared per degree of freedom: near 1 is a good fit.")],
                   dict(d_m2_s=p[1] * 1e-9, d_err_m2_s=total * 1e-9, g_t_per_m=g, rms_ln_g=spread, chi2=chi2), dict(taus_s=te1, signal_v=m / 1e3, err_v=err / 1e3), notes)


def gradient(arrays: list[dict], x: dict) -> Outcome:
    """The gradient, D being water's at the temperature given."""
    a = dict(arrays[0])
    if len(arrays) > 1:
        together(arrays, np.argsort(a["taus_s"])[:3])       # refuses runs that do not belong together
        for k in ("scans", "scan_trains"):
            a[k] = np.concatenate([q[k] for q in arrays])
    return Gradient.report(a, x["temp_c"])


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
        return dict(maps=maps_available(), needs=sorted(NEEDS_MRSD), titles=TITLES, runs={k: sorted(q, key=lambda b: b["date"], reverse=True) for k, q in out.items()})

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
        x = dict(temp_c=number(raw, "temp_c", 0, 60, 20, "Temperature"), g=number(raw, "g", 0.05, 50, 2.32, "Gradient"),
                 spread=number(raw, "spread", 0, 2.5, 0.71, "Spread"), g_err=number(raw, "g_err", 0, 50, 0, "Error of the gradient"))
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
            used = {"t1t2": (), "stored": (), "gradient": ("temp_c",), "dt2": ("temp_c", "g"), "diffusion": ("temp_c", "g", "g_err", "spread")}[kind]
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
