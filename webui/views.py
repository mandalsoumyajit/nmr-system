"""What the page draws, as plain data: plots (lines, points, a heat map) and numbers.  The live page, the past runs and the
saved picture all draw the same description, so they cannot disagree."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

US, PM = "\u00b5s", "\u00b1"


def clean(x: Any) -> Any:
    """Plain JSON values, 6 significant digits, no NaN."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [clean(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(f"{x:.6g}") if math.isfinite(x) else None
    return x


def series(name: str, x: Any, y: Any, kind: str = "points", color: str = "1", err: Any = None) -> dict:
    """``color``: "1", "2", "3" (data), "fit", or "muted" (context)."""
    s = dict(name=name, kind=kind, color=color, x=np.asarray(x, float), y=np.asarray(y, float))
    if err is not None:
        s["err"] = np.broadcast_to(np.asarray(err, float), s["x"].shape)
    return s


def plot(pid: str, title: str, xlabel: str, ylabel: str, data: list[dict], xlog: bool = False, vlines: list | None = None,
         note: str = "", ylim: tuple | None = None) -> dict:
    return dict(id=pid, title=title, xlabel=xlabel, ylabel=ylabel, xlog=xlog, series=data, vlines=vlines or [], note=note, ylim=ylim)


def number(label: str, value: Any, err: Any = None, unit: str = "", digits: int = 3, main: bool = False, help: str = "") -> dict:
    """One result, its error deciding the decimals: 2.40 +- 0.02 s."""
    if isinstance(value, str):
        text = value
    elif value is None or not math.isfinite(value):
        text = "no value"
    elif err is not None and math.isfinite(err) and err > 0:
        nd = max(0, min(6, 1 - int(math.floor(math.log10(err)))))
        if float(f"{err:.1e}"[0:3]) >= 3 and nd > 0:
            nd -= 1
        text = f"{value:.{nd}f} {PM} {err:.{nd}f}"
    else:
        text = f"{value:.{digits}g}"
    return dict(label=label, text=text, unit=unit, main=main, help=help)


def blocks(t: np.ndarray, y: np.ndarray, most: int = 260) -> tuple[np.ndarray, np.ndarray, int]:
    """Means over neighbours, so a train of 4,095 echoes is at most ``most`` points."""
    m = max(1, -(-len(t) // most))
    n = len(t) // m * m
    return t[:n].reshape(-1, m).mean(axis=1), y[:n].reshape(-1, m).mean(axis=1), m


def train(t_s: Any, echoes: Any, fits: list[tuple[str, Any]] = (), title: str = "Echo train", note: str = "") -> dict:
    t, z = np.asarray(t_s, float), np.asarray(echoes) * 1e3
    tb, yb, m = blocks(t, z)
    data = []
    if np.iscomplexobj(z):
        data.append(series("out of phase (noise)", tb * 1e3, yb.imag, color="muted"))
    data.append(series("echoes" if m == 1 else f"echoes, means of {m}", tb * 1e3, np.real(yb)))
    tt = np.linspace(t[0], t[-1], 200)
    for name, f in fits:
        if f is not None:
            data.append(series(name, tt * 1e3, f.model(tt) * 1e3, "line", "fit"))
    return plot("train", title, "time after the 90 (ms)", "echo (mV at CH1)", data, note=note)


def fold(trace_t: Any, trace: Any, echo_t: Any, period_s: float, centre_s: float | None = None, half_s: float = 20e-6,
         first: int = 200) -> tuple[np.ndarray, np.ndarray]:
    """The averaged echo: the phased trace read around each of the first echoes and averaged."""
    tau = np.linspace(-half_s, half_s, 161)
    c = np.asarray(echo_t)[:first] + (period_s / 4 if centre_s is None else centre_s)
    at = c[:, None] + tau
    t, z = np.asarray(trace_t, float), np.asarray(trace)
    return tau, (np.interp(at, t, z.real) + 1j * np.interp(at, t, z.imag)).mean(axis=0)


def echo_shape(trace_t: Any, trace: Any, echo_t: Any, period_s: float) -> dict | None:
    if trace is None or np.size(trace) == 0:
        return None
    tau, z = fold(trace_t, trace, echo_t, period_s)
    return plot("shape", "Echo shape", f"time from the echo's centre ({US})", "mV at CH1", [
        series("out of phase", tau * 1e6, z.imag * 1e3, "line", "muted"), series("in phase", tau * 1e6, z.real * 1e3, "line")],
        note=f"mean of the first {min(200, len(echo_t))} echoes")


def result_plots(res: Any, fits: list = (), title: str = "Echo train", note: str = "") -> list[dict]:
    """A ``cpmg.CPMGResult``'s train and echo shape."""
    out = [train(res.echo_times_s, res.echoes, fits, title, note),
           echo_shape(res.trace_t, res.trace, res.echo_times_s, res.sequence["echo_spacing_s"])]
    return [p for p in out if p]


def heat(pid: str, title: str, xlabel: str, ylabel: str, x: Any, y: Any, z: Any, marks: list | None = None, note: str = "") -> dict:
    return dict(id=pid, kind="heat", title=title, xlabel=xlabel, ylabel=ylabel, x=x, y=y, z=z, marks=marks or [], note=note)


def smith(pid: str, title: str, f_hz: Any, gamma: Any, mark_hz: float, mark: complex) -> dict:
    """A reflection on the Smith chart, with the target frequency marked."""
    g = np.asarray(gamma)
    return dict(id=pid, kind="smith", title=title, f=np.asarray(f_hz, float) / 1e6, re=g.real, im=g.imag,
                mark=dict(f=mark_hz / 1e6, re=mark.real, im=mark.imag), note="the centre is a perfect 50 \u03a9 match")


def picture(path: Any, plots: list[dict], title: str) -> bool:
    """The plots as a PNG for a report.  Needs matplotlib; without it there is no picture and nothing else changes."""
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except ImportError:
        return False
    plots = [p for p in plots if p.get("series") or p.get("kind") == "heat"]
    if not plots:
        return False
    colour = {"1": "#257de0", "2": "#f47230", "3": "#00b894", "fit": "#191919", "muted": "#b9b9b9"}
    fig = Figure(figsize=(6.6 * len(plots), 4.8))
    FigureCanvasAgg(fig)
    for k, p in enumerate(plots):
        ax = fig.add_subplot(1, len(plots), k + 1)
        if p.get("kind") == "heat":
            ax.pcolormesh(p["x"], p["y"], p["z"], cmap="Blues", shading="nearest")
            for m in p["marks"]:
                ax.plot(m["x"], m["y"], "+", color=colour["2"], ms=12, mew=2, label=m["label"])
            ax.set(title=p["title"], xlabel=p["xlabel"], ylabel=p["ylabel"], xscale="log", yscale="log")
            ax.set_aspect("equal")                  # a decade is as long on one axis as on the other, as on the page
            if p["marks"]:
                ax.legend(fontsize=8)
            continue
        for s in p.get("series", []):
            x, y, c = np.asarray(s["x"], float), np.asarray(s["y"], float), colour[s["color"]]
            if s["kind"] == "line":
                ax.plot(x, y, color=c, lw=1.8, label=s["name"])
            else:
                ax.errorbar(x, y, s.get("err"), fmt="o", ms=4, color=c, capsize=3 if "err" in s else 0, label=s["name"])
        for v in p.get("vlines", []):
            ax.axvline(v["x"], color="0.5", ls="--", lw=1, label=v["label"])
        if p.get("xlog"):
            ax.set_xscale("log")
        ax.set(title=p["title"], xlabel=p["xlabel"], ylabel=p["ylabel"])
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    return True
