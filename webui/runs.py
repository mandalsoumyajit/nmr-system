"""Runs on disk: saving them in the bring-up's style, and reading them back, the bring-up's own included.

A run is the files that share one stem in a folder ``<date>_<test>``: ``.npz`` (the data), ``.json`` (settings, results and the
page's plots), ``.png``, ``_temp.csv``."""

from __future__ import annotations

import json
import pathlib
import re
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np

from . import experiments as ex
from . import export
from . import views as v

REPO = pathlib.Path(__file__).resolve().parents[1]
BRINGUP = REPO / "measurements" / "v1_bringup"
DATA = REPO / "measurements" / "ui_runs"
DESCRIBES = ("title", "experiment", "date", "simulated", "status", "name", "sample", "note", "settings", "scans", "room_temperature", "instrument")
TYPES = (".npz", ".json", ".png", ".csv")
HIDDEN = {"open", "short", "50", "probe_cal"}       # S11 calibration loads, and "cal_...": nothing to look at


def safe_name(text: str) -> str:
    """A file name from what the user typed: letters, digits, - and _."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")[:40]


SAMPLE_MOST = 2000


def sample_text(text: str) -> str:
    """The sample details as they are saved: the user's own lines, without control characters."""
    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join("".join(c for c in q.replace("\t", " ") if c.isprintable()).rstrip() for q in lines).strip()


def new_stem(root: pathlib.Path, date: str, folder: str, name: str) -> pathlib.Path:
    d = root / f"{date}_{folder}"
    d.mkdir(parents=True, exist_ok=True)
    k, stem = 1, d / name
    while any(d.glob(stem.name + ".*")) or any(d.glob(stem.name + "_temp.csv")):
        k += 1
        stem = d / f"{name}_{k}"
    return stem


def save(stem: pathlib.Path, record: dict, arrays: dict, plots: list[dict], title: str) -> list[str]:
    """The data first, so a failing picture costs nothing.  They carry the sample, the settings and the rest of the description
    themselves, as JSON in ``metadata``, so an .npz that is moved away from its .json still says what it is."""
    out = []
    if arrays:
        about = {k: record[k] for k in DESCRIBES if record.get(k) is not None}
        arrays = dict(arrays, metadata=np.array(json.dumps(v.clean(about))))
        np.savez_compressed(stem.with_name(stem.name + ".npz"), **arrays)
        out.append(stem.name + ".npz")
    path = stem.with_name(stem.name + ".json")
    path.write_text(json.dumps(v.clean(dict(record, plots=plots)), indent=1) + "\n", encoding="utf-8")
    out.append(path.name)
    if v.picture(stem.with_name(stem.name + ".png"), plots, title):
        out.append(stem.name + ".png")
    return out


@dataclass(frozen=True)
class Run:
    id: str
    root: str
    folder: pathlib.Path
    stem: str
    files: tuple[pathlib.Path, ...]

    def file(self, suffix: str) -> pathlib.Path | None:
        return next((f for f in self.files if f.name == self.stem + suffix), None)

    def data(self) -> list[pathlib.Path]:
        return [f for f in self.files if f.suffix == ".npz"]


LABELS = {"cpmg": "CPMG", "t2": "CPMG (T2)", "freq_sweep": "Frequency sweep", "t1": "T1", "gradient": "Diffusion / gradient", "check": "Hardware check", "analysis": "Analysis", "s11": "Probe S11",
          "echo_shape": "Echo shape", "summary": "Summary", "nutation_volt": "Nutation: pulse voltage"}


class Library:
    """Every run under the data folder, its simulated runs, and the bring-up's."""

    def __init__(self, data: pathlib.Path = DATA, bringup: pathlib.Path = BRINGUP):
        self.roots = {"measured": data, "simulated": data / "simulated", "bringup": bringup}
        self._cache: dict[tuple, dict] = {}
        self._lock = threading.Lock()

    def list(self) -> list[dict]:
        found = sorted(self.find(), key=lambda r: max(f.stat().st_mtime for f in r.files), reverse=True)
        return sorted((self.brief(r) for r in found), key=lambda b: b["date"], reverse=True)

    def find(self) -> list[Run]:
        out = []
        for key, root in self.roots.items():
            for folder in sorted([root, *root.glob("????-??-??_*")]) if root.exists() else []:
                if not folder.is_dir():
                    continue
                groups: dict[str, list[pathlib.Path]] = {}
                for f in sorted(folder.iterdir()):
                    if f.suffix not in TYPES or not f.is_file() or (folder == root and not re.match(r"\d{4}-", f.name)):
                        continue
                    stem = re.sub(r"_temp$", "", f.stem) if f.suffix == ".csv" else f.stem
                    if re.fullmatch(r"pt\d+", stem) and (folder / "nutation.json").exists():
                        stem = "nutation"
                    groups.setdefault(stem, []).append(f)
                for stem, files in groups.items():
                    if (stem in HIDDEN or stem.startswith("cal_")) and "s11" in folder.name or all(f.suffix == ".csv" for f in files):
                        continue
                    rel = stem if folder == root else f"{folder.name}/{stem}"
                    out.append(Run(f"{key}/{rel}", key, folder, stem, tuple(files)))
        return out

    def get(self, run_id: str) -> Run | None:
        """Only a run that was found by listing: an id is never turned into a path."""
        return next((r for r in self.find() if r.id == run_id), None)

    def brief(self, r: Run) -> dict:
        in_folder = re.match(r"(\d{4}-\d\d-\d\d)_(.*)", r.folder.name)
        date, test = in_folder.groups() if in_folder else (r.stem[:10], r.stem[11:])
        label = LABELS.get(test) or ("Nutation: pulse length" if test.startswith("nutation") else "Receiver noise" if "rx_noise" in test else test.replace("_", " "))
        return dict(id=r.id, date=date, test=label, name=r.stem if in_folder else test, where=r.root)

    def view(self, run_id: str) -> dict | None:
        r = self.get(run_id)
        if r is None:
            return None
        key = (r.id, *((f.name, f.stat().st_mtime) for f in r.files))
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        from . import analysis
        try:
            got = read(r)
        except (Exception, SystemExit) as exc:  # noqa: BLE001     one odd file must not break the browser
            got = dict(plots=[], numbers=[], notes=[f"This run's data could not be drawn: {exc}"])
        got = v.clean(dict(self.brief(r), files=[f.name for f in r.files], folder=shown(r.folder), formats=self.formats(run_id), can=analysis.suits(r.file(".npz")), **got))
        with self._lock:
            self._cache[key] = got
        return got

    def formats(self, run_id: str) -> list[dict]:
        r = self.get(run_id)
        f = r and r.data()
        if not f:
            return []
        with np.load(f[0]) as d:
            return export.formats(set(d.files))

    def export(self, run_id: str, kind: str) -> tuple[bytes, str, str] | None:
        """(content, file name, media type) of a run in a standard format."""
        r = self.get(run_id)
        if r is None or kind not in [f["key"] for f in self.formats(run_id)]:
            return None
        body, ext, media = export.export(kind, r.data(), self.view(run_id))
        return body, f"{r.folder.name}_{r.stem}.{ext}" if r.folder.name[:4].isdigit() else f"{r.stem}.{ext}", media


def shown(path: pathlib.Path) -> str:
    """A folder as the page names it: from the repository down, if it is in it."""
    return path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else str(path)


# ------------------------------------------------------------------ reading a run of any age
def read(r: Run) -> dict:
    js, nz = r.file(".json"), r.file(".npz")
    j = json.loads(js.read_text(encoding="utf-8")) if js else None
    if isinstance(j, dict) and str(j.get("format", "")).startswith("nmr_ui"):
        if j.get("experiment") == "gradient" and "find" not in j.get("settings", {}) and j.get("sample") and "water" not in j["sample"].lower():
            j["notes"] = ["This run took its sample for water, so the gradient shown here means nothing. The data are good: analyse them with Diffusion 2 (one coefficient D) or 3 (D-T2 map)."]
        return {k: j[k] for k in ("plots", "numbers", "notes", "status", "simulated", "settings", "date", "sample", "note", "title", "room_temperature", "checks", "experiment") if k in j}
    if isinstance(j, list) and j and "f_tx" in j[0]:
        return _sweep(j)
    if isinstance(j, dict) and "amplitude_mv" in j and "t90_us" in j:
        x, k = np.array(j["t90_us"]), int(np.argmax(j["amplitude_mv"]))
        return dict(plots=[ex.LengthNutation.curve(x / 1e6, np.array(j["amplitude_mv"]) / 1e3, np.array(j["err_mv"]) / 1e3)],
                    numbers=[v.number("Largest signal at", x[k], unit=v.US, main=True), v.number("90\u00b0 pulse from a sine fit", j["x90_us"], j["x90_err_us"], v.US)])
    if isinstance(j, dict) and "best_v" in j:
        return dict(plots=[ex.VoltageNutation.curve(j["w1_v"], np.array(j["signal_mv"]) / 1e3, np.array(j["err_mv"]) / 1e3,
                                                    vlines=[dict(x=j["best_v"], label=f"largest: {j['best_v']:.2f} V")])],
                    numbers=[v.number("Voltage of the largest signal", j["best_v"], unit="V", main=True)])
    if nz is not None:
        with np.load(nz) as f:
            d = {k: f[k] for k in f.files}
        return _arrays(d, j if isinstance(j, dict) else {})
    return dict(plots=[], numbers=[], notes=[])


def _sweep(rows: list[dict]) -> dict:
    f = np.array([q["f_tx"] for q in rows])
    y = np.array([q["fit_a_mv"] if q["fit_a_mv"] is not None else np.nan for q in rows], float)
    e = np.array([q.get("fit_a_err_mv") or 0.0 for q in rows], float)
    k = int(np.nanargmax(y))
    p = v.plot("curve", "Frequency sweep", "transmit frequency (MHz)", "signal (mV at CH1)",
               [v.series("mean of all echoes", f / 1e6, [q["sum_mv"] for q in rows], color="2"), v.series("fitted first amplitude", f / 1e6, y, err=e)])
    return dict(plots=[p], numbers=[v.number("Largest signal at", f[k] / 1e6, unit="MHz", digits=6, main=True), v.number("Signal there", y[k], e[k], "mV")])


def _switch_noise(d: dict, j: dict) -> dict:
    """The bring-up's tx_path_noise.py: the idle noise for each choice of closed switches in the T/R switch."""
    from .tools import UV
    lines = []
    for key, name, color in (("RX_+_SW1_+_SW2", "receive and transmit switches closed", "2"), ("RX", "receive switches closed", "1"),
                             ("all_open", "all open", "3"), ("clamped", "receiver input clamped", "muted")):
        if key in d:
            f, y, _ = v.blocks(d["f"], np.sqrt(np.asarray(d[key], float)) * 1e6, 600)
            lines.append(v.series(name, f / 1e6, y, "line", color))
    k = int(np.argmin(np.abs(np.array(j["mhz"]) - 17.46)))
    return dict(plots=[v.plot("noise", "Idle noise through the T/R switch", "frequency (MHz)", f"noise at CH1 ({UV})", lines)],
                numbers=[v.number(f"{name}, at {j['mhz'][k]:g} MHz", row[k], unit=UV, main=name == "RX") for name, row in j["uv_rthz"].items()],
                notes=["Nothing was transmitted. RX is SW3 and SW4, the receiver's switches; SW1 and SW2 are the transmitter's."])


def _arrays(d: dict, j: dict) -> dict:
    if "header" in d and "signal_v" in d:
        t = d["echo_times_s"]
        k = int(np.argmax(np.abs(d["signal_v"]).sum(axis=1)))
        return dict(plots=[v.train(t, d["signal_v"][k], title="Echo train, strongest point")], numbers=[], notes=["A two-dimensional dataset: the Analysis page makes its map."])
    kind = str(d.get("kind", ""))
    if kind == "gradient":
        o = ex.Gradient.report(d, float(j.get("temperature_assumed_c", 20.0)))
        return dict(plots=o.plots, numbers=o.numbers, notes=o.notes)
    if "taus_s" in d and "signal_v" in d:
        o = ex.T1.report(d)
        k = int(np.argmax(d["taus_s"]))
        o.plots.append(v.train(d["echo_t"], d["echoes"][k], title=f"Echo train after {d['taus_s'][k]:g} s"))
        return dict(plots=o.plots, numbers=o.numbers, notes=o.notes)
    if "diff" in d or "echoes" in d and d["echoes"].ndim == 1:
        t, z = d["echo_t"], d["diff"] if "diff" in d else d["echoes"]
        sigma = float(d["noise_v"]) if "noise_v" in d else float(np.std(np.imag(z))) or None
        plain, flat = ex.try_fit(t, np.real(z), sigma=sigma), ex.try_fit(t, np.real(z), sigma=sigma, offset=True)
        ok = plain is not None and plain.amplitude > 0 and plain.t_s < 10 * t[-1]
        numbers = [v.number("T2", plain.t_s * 1e3, plain.t_err_s * 1e3 * max(1.0, plain.chi2_reduced) ** 0.5, "ms", main=True) if ok
                   else v.number("T2", "no clear decay", main=True)]
        if flat is not None and flat.t_s < 10 * t[-1]:
            numbers.append(v.number("T2 with a constant offset", flat.t_s * 1e3, flat.t_err_s * 1e3 * max(1.0, flat.chi2_reduced) ** 0.5, "ms"))
        numbers.append(v.number("First echo", float(np.real(z[0])) * 1e3, unit="mV"))
        if "f_tx" in d:
            numbers.append(v.number("Frequency", float(d["f_tx"]) / 1e6, unit="MHz", digits=6))
        shape = None
        if np.size(d.get("trace", ())):
            shape = v.echo_shape(d["trace_t"], d["trace"], t, float(d["te"]) if "te" in d else float(t[1] - t[0]))
        return dict(plots=[p for p in (v.train(t, z, [("fit", plain)] if ok else [], "Echo train" if "diff" not in d else
                    "Echo train, no-sample run subtracted"), shape) if p], numbers=numbers)
    if "s11" in d:
        f, db = d["freqs_hz"] / 1e6, 20 * np.log10(np.abs(d["s11"]))
        k = int(np.argmin(db))
        return dict(plots=[v.plot("s11", "Probe reflection", "frequency (MHz)", "|S11| (dB)", [v.series("|S11|", f, db, "line")])],
                    numbers=[v.number("Best match at", f[k], unit="MHz", digits=5, main=True), v.number("Reflection there", db[k], unit="dB")])
    if "rx" in d and "cl" in d:
        from .tools import noise_plot
        i = np.argsort(d["f"])
        return dict(plots=[noise_plot(d["f"][i], d["rx"][i], d["cl"][i], float(d["f0"]) if "f0" in d else None)], numbers=[])
    if "clamped" in d and "RX" in d and "uv_rthz" in j:
        return _switch_noise(d, j)
    if "echoes" in d and d["echoes"].ndim == 2:
        return dict(plots=[v.train(d["echo_t"], d["echoes"][-1], title="Echo train, last point")], numbers=[])
    return dict(plots=[], numbers=[], notes=["No plot for this kind of file; use the download."])
