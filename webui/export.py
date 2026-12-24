"""A run in a standard format: HDF5, MATLAB, CSV, and Touchstone for S11.  Every array goes out with its unit and what it is."""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import zipfile
from typing import Any

import numpy as np

# name in the .npz: (name in the export, unit, what it is)
MEANING = {
    "echo_t": ("echo_time", "s", "time of each echo after the 90 degree pulse"),
    "echoes": ("echoes", "V", "phased echo amplitudes at CH1, complex: real is in phase; one row per point if two-dimensional"),
    "per_scan": ("echoes_per_scan", "V", "echo amplitudes of every scan, before averaging"),
    "trace_t": ("trace_time", "s", "time axis of the averaged trace"),
    "trace": ("trace", "V", "averaged, phased and demodulated CH1 signal"),
    "noise_v": ("noise", "V", "rms noise of one echo amplitude"),
    "f_tx": ("transmit_frequency", "Hz", "transmit frequency"),
    "te": ("echo_spacing", "s", "echo spacing"), "t90": ("pulse_90_length", "s", "length of the 90 degree pulse"),
    "t90_s": ("pulse_90_length", "s", "length of the 90 degree pulse"), "w1_v": ("pulse_voltage", "V", "W1 peak voltage"),
    "f_hz": ("frequency", "Hz", "frequency asked for"), "phase_deg": ("receiver_phase", "deg", "phase taken off the echoes"),
    "taus_s": ("delay", "s", "delay after the preparation, or time of the first echo in a gradient run"),
    "signal_v": ("signal", "V", "signal at each delay"), "err_v": ("signal_error", "V", "error of the signal"),
    "noise_err_v": ("signal_noise_error", "V", "error of the signal from random noise alone"),
    "passes_v": ("signal_per_pass", "V", "signal at each delay (columns) in each pass (rows)"),
    "scans": ("scans", "V", "signal of every scan"), "scan_trains": ("scan_trains", "V", "echo train of every scan"),
    "weights": ("echo_weights", "", "weight of each echo in the signal"), "recovery_s": ("recovery", "s", "wait after each scan"),
    "f": ("frequency", "Hz", "frequency axis of the noise"), "rx": ("noise_probe_connected", "V^2/Hz", "noise power density at CH1, probe connected"),
    "cl": ("noise_input_clamped", "V^2/Hz", "noise power density at CH1, receiver input clamped"),
    "rx_all": ("noise_probe_connected_repeats", "V^2/Hz", "the same for every repeat"), "cl_all": ("noise_input_clamped_repeats", "V^2/Hz", "the same for every repeat"),
    "fs": ("sampling_rate", "Hz", "sampling rate"), "f0": ("centre_frequency", "Hz", "frequency the noise is read at"),
    "freqs_hz": ("frequency", "Hz", "frequency"), "s11": ("s11", "", "reflection coefficient, complex, 50 ohm"),
    "first_s11": ("s11_first_sweep", "", "reflection coefficient of the first sweep"), "target_hz": ("target_frequency", "Hz", "frequency to tune to"),
    "z0_ohm": ("reference_impedance", "ohm", "reference impedance"), "e00": ("cal_directivity", "", "calibration: directivity"),
    "e11": ("cal_source_match", "", "calibration: source match"), "e10e01": ("cal_tracking", "", "calibration: reflection tracking"),
    "history": ("history", "", "time (s) and |S11| at the target (dB) of every sweep"),
}
FORMATS = {
    "h5": ("HDF5 (.h5)", "Python, MATLAB, Origin, Igor", "application/x-hdf5"),
    "mat": ("MATLAB (.mat)", "MATLAB, Octave", "application/octet-stream"),
    "csv": ("CSV (.zip)", "Excel and anything else", "application/zip"),
    "s1p": ("Touchstone (.s1p)", "network analyzer and RF design programs", "text/plain"),
}


def formats(names: set[str]) -> list[dict]:
    """What a run with these arrays can be saved as."""
    out = [k for k in FORMATS if k != "s1p" or {"freqs_hz", "s11"} <= names]
    if importlib.util.find_spec("h5py") is None:
        out.remove("h5")
    return [dict(key=k, name=FORMATS[k][0], use=FORMATS[k][1]) for k in out]


def gather(npz: list[Any], view: dict) -> dict:
    """{"about", "settings", "results", "data"}; data maps a name to (array, unit, what)."""
    data: dict[str, tuple] = {}
    for f in npz:
        with np.load(f) as d:
            for k in d.files:
                name, unit, what = MEANING.get(k, (k, "", ""))
                if d[k].dtype.kind not in "OU" and d[k].size:
                    data[(f"{f.stem}_" if len(npz) > 1 else "") + name] = (d[k], unit, what)
    about = {k: view[k] for k in ("title", "test", "name", "date", "sample", "note", "status") if view.get(k)}
    about["simulated"] = "yes" if view.get("simulated") or view.get("where") == "simulated" else "no"
    room = view.get("room_temperature") or {}
    if room.get("mean_c") is not None:
        about["room_temperature_C"] = room["mean_c"]
    return dict(about=about, settings=view.get("settings") or {}, data=data, notes=view.get("notes") or [],
                results=[(n["label"], n["text"], n["unit"]) for n in view.get("numbers") or []],
                checks=view.get("checks") or [], plots=[p for p in view.get("plots") or [] if p.get("series")])


def hdf5(g: dict) -> bytes:
    import h5py
    buf = io.BytesIO()
    with h5py.File(buf, "w") as f:
        f.attrs.update(g["about"])
        f.create_group("settings").attrs.update(g["settings"])
        r = f.create_group("results")
        for label, text, unit in g["results"]:
            r.attrs[label.replace("/", " per ")] = f"{text} {unit}".strip()
        if g["notes"]:
            f.attrs["remarks"] = "\n".join(g["notes"])
        if g["checks"]:
            f.attrs["checks"] = json.dumps(g["checks"])
        d = f.create_group("data")
        for name, (a, unit, what) in g["data"].items():
            s = d.create_dataset(name, data=a, **(dict(compression="gzip", shuffle=True) if a.size > 1000 else {}))
            s.attrs["units"], s.attrs["description"] = unit, what
    return buf.getvalue()


def _word(text: str) -> str:
    """A MATLAB name: letters, digits and _, at most 31."""
    s = "".join(c if c.isascii() and c.isalnum() else "_" for c in text).strip("_")
    return (s if s[:1].isalpha() else "x" + s)[:31] or "x"


def mat(g: dict) -> bytes:
    from scipy.io import savemat
    buf = io.BytesIO()
    savemat(buf, dict(
        about={_word(k): x for k, x in g["about"].items()} | dict(remarks="\n".join(g["notes"]) or "none"),
        settings={_word(k): x for k, x in g["settings"].items()} or dict(none=0),
        results={_word(a): f"{t} {u}".strip() for a, t, u in g["results"]} or dict(none=0),
        units={_word(k): u or "-" for k, (_, u, _) in g["data"].items()} or dict(none=0),
        data={_word(k): a for k, (a, _, _) in g["data"].items()} or dict(none=0)), do_compression=True, oned_as="column")
    return buf.getvalue()


def _table(rows: list[list]) -> bytes:
    s = io.StringIO()
    csv.writer(s, lineterminator="\r\n").writerows(rows)
    return s.getvalue().encode("utf-8-sig")         # with its mark, Excel reads the micro sign


def _columns(name: str, a: np.ndarray, unit: str) -> tuple[list[str], np.ndarray]:
    a = a.reshape(len(a), -1)
    u = f" ({unit})" if unit else ""
    tags = [name] if a.shape[1] == 1 else [f"{name} {k + 1}" for k in range(a.shape[1])]
    if np.iscomplexobj(a):
        return [f"{t} {p}{u}" for t in tags for p in ("real", "imag")], np.stack([a.real, a.imag], axis=2).reshape(len(a), -1)
    return [t + u for t in tags], a


def csv_zip(g: dict) -> bytes:
    """One table per plot (what the page shows), then the data: arrays that share their length share a table."""
    files = {"about.csv": _table([["", ""], *[[k, x] for k, x in g["about"].items()], *[["setting: " + k, x] for k, x in g["settings"].items()],
                                  *[["remark", x] for x in g["notes"]]]),
             "results.csv": _table([["result", "value", "unit"], *g["results"]])}
    if g["checks"]:
        files["checks.csv"] = _table([["group", "check", "state", "value", "expected", "advice"], *[[c[k] for k in ("group", "name", "state", "value", "expected", "advice")] for c in g["checks"]]])
    for p in g["plots"]:
        rows = [["series", p["xlabel"], p["ylabel"], "error"]]
        for s in p["series"]:
            err = s.get("err") or [""] * len(s["x"])
            rows += [[s["name"], x, y, e] for x, y, e in zip(s["x"], s["y"], err)]
        files[f"plot_{p['id']}.csv"] = _table(rows)
    tables: dict[int, list] = {}
    for name, (a, unit, _) in g["data"].items():
        if a.ndim == 0:
            tables.setdefault(0, []).append([name, a.item(), unit])
            continue
        n = max(a.shape)                            # samples go down the page, whichever way the array lies
        b = np.moveaxis(a, int(np.argmax(a.shape)), 0)
        tables.setdefault(n, []).append(_columns(name, b, unit))
    if 0 in tables:
        files["data_values.csv"] = _table([["name", "value", "unit"], *tables.pop(0)])
    for n, cols in tables.items():
        cols.sort(key=lambda c: (not any(w in c[0][0] for w in ("time", "frequency", "delay", "pulse")), len(c[0])))
        head = [h for c in cols for h in c[0]]
        body = np.hstack([c[1] for c in cols])
        files[f"data_{n}_rows.csv"] = _table([head, *[[f"{x:.9g}" for x in row] for row in body.tolist()]])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, b in files.items():
            z.writestr(name, b)
    return buf.getvalue()


def s1p(g: dict) -> bytes:
    """Touchstone version 1: one port, real and imaginary parts, 50 ohm."""
    f, s = g["data"]["frequency"][0], g["data"]["s11"][0]
    about = "; ".join(f"{k}: {x}" for k, x in g["about"].items()).encode("ascii", "replace").decode().replace("\n", " ").replace("\r", " ")
    lines = [f"! {about}", "# HZ S RI R 50", *(f"{a:.3f} {z.real:.8f} {z.imag:.8f}" for a, z in zip(f, s))]
    return ("\n".join(lines) + "\n").encode("ascii")


def export(kind: str, npz: list[Any], view: dict) -> tuple[bytes, str, str]:
    """(content, file extension, media type)"""
    g = gather(npz, view)
    make = {"h5": hdf5, "mat": mat, "csv": csv_zip, "s1p": s1p}[kind]
    return make(g), "zip" if kind == "csv" else kind, FORMATS[kind][2]
