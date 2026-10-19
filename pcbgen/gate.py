"""The full build is the gate before a commit.

A full build (``python generate_kicad_projects.py``, all three boards) writes, for each project,
``kicad/<project>/<project>.gate.json``: a hash of the generator sources it ran, a hash of each
board and schematic file it produced, a fingerprint of its project settings, and its check
counts.  ``tools/check_gate.py`` (the git pre-commit hook) refuses a commit unless every
project's record matches the sources and files as they are now and every count is zero -- so a
board that was edited by hand, built from sources that have changed since, or built with
failing checks cannot be committed.

Hashes are taken over the text with line endings normalised, so a git checkout that rewrites
them does not invalidate a record.

The ``.kicad_pro`` is compared by its SETTINGS, not its text.  Opening a project in KiCad (or
loading its board with ``pcbnew.LoadBoard``) re-saves the file with every default setting
written out and its format versions bumped, without changing a value the build wrote; hashed
as text, that refused every commit after someone looked at a board.  So the record keeps the
path of every setting the build left in the file and a hash of their values, and the check
reads those same paths back: a setting KiCad adds is ignored, a ``meta``/``version`` field is
ignored, and a changed or missing setting (a net class's clearance, a DRC severity) refuses.
"""

from __future__ import annotations

import hashlib
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROJECTS = ("NMR_Probe_Main", "NMR_Probe_Aux_Top", "NMR_AFE_Transceiver_Gradient")
CHECK_KEYS = ("erc_errors", "erc_warnings", "drc_errors", "drc_warnings", "unconnected", "parity",
              "ignored_drc_checks", "ignored_erc_checks", "sch_layout")


def _digest(paths: list[pathlib.Path]) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
        h.update(b"\0")
    return h.hexdigest()


def source_files() -> list[pathlib.Path]:
    return ([ROOT / "generate_kicad_projects.py"] + sorted((ROOT / "pcbgen").glob("*.py"))
            + [ROOT / "tools" / "check_schematic_layout.py"])


def output_files(project: str) -> list[pathlib.Path]:
    """The board and schematic files, hashed as text (the .kicad_pro is compared by settings)."""
    d = ROOT / "kicad" / project
    return [d / f"{project}.kicad_pcb"] + sorted(d.glob("*.kicad_sch"))


def project_file(project: str) -> pathlib.Path:
    return ROOT / "kicad" / project / f"{project}.kicad_pro"


def _settings(obj, path: str = "") -> dict[str, str]:
    """Every leaf setting of a .kicad_pro as {path: JSON value}.  A list of named entries (net
    classes) is keyed by name, so KiCad reordering it changes nothing; any other list is one
    value.  ``meta`` blocks (file name and format version) are left out: KiCad rewrites them."""
    out: dict[str, str] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "meta":
                continue
            out.update(_settings(v, f"{path}/{k}"))
    elif isinstance(obj, list) and obj and all(isinstance(e, dict) and "name" in e for e in obj):
        for e in obj:
            out.update(_settings(e, f"{path}[{e['name']}]"))
    else:
        out[path] = json.dumps(obj, sort_keys=True)
    return out


def _settings_digest(values: dict[str, str], keys: list[str]) -> str:
    h = hashlib.sha256()
    for k in keys:
        h.update(k.encode())
        h.update(b"\0")
        h.update(values.get(k, "\0missing").encode())
        h.update(b"\0")
    return h.hexdigest()


def project_settings(project: str) -> dict[str, str]:
    return _settings(json.loads(project_file(project).read_text(encoding="utf-8")))


def record(project: str, checks: dict) -> pathlib.Path:
    """Written by a full build, after its checks, for one project."""
    path = ROOT / "kicad" / project / f"{project}.gate.json"
    values = project_settings(project)
    keys = sorted(values)
    path.write_text(json.dumps({
        "sources": _digest(source_files()),
        "outputs": _digest(output_files(project)),
        "project_settings": {"digest": _settings_digest(values, keys), "keys": keys},
        "checks": {k: checks.get(k) for k in CHECK_KEYS},
    }, indent=1) + "\n", encoding="utf-8")
    return path


def problems() -> list[str]:
    """Why the committed boards are not what a passing full build of these sources made."""
    out = []
    src = _digest(source_files())
    for project in PROJECTS:
        path = ROOT / "kicad" / project / f"{project}.gate.json"
        if not path.exists():
            out.append(f"{project}: no full-build record ({path.name})")
            continue
        rec = json.loads(path.read_text(encoding="utf-8"))
        if rec.get("sources") != src:
            out.append(f"{project}: the generator sources changed after its last full build")
        if rec.get("outputs") != _digest(output_files(project)):
            out.append(f"{project}: its board or schematic files differ from what the full build wrote")
        ps = rec.get("project_settings")
        if not ps:
            out.append(f"{project}: its record predates the settings check (rebuild once)")
        else:
            values = project_settings(project)
            if _settings_digest(values, ps["keys"]) != ps["digest"]:
                missing = [k for k in ps["keys"] if k not in values]
                what = f" ({len(missing)} missing, e.g. {missing[0]})" if missing else ""
                out.append(f"{project}: a project setting (.kicad_pro) differs from what the full build wrote{what}")
        bad = {k: v for k, v in rec.get("checks", {}).items() if v != 0}
        if bad:
            out.append(f"{project}: its full build did not pass: {bad}")
    return out
