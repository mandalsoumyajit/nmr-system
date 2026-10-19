"""The full build is the gate before a commit.

A full build (``python generate_kicad_projects.py``, all three boards) writes, for each project,
``kicad/<project>/<project>.gate.json``: a hash of the generator sources it ran, a hash of each
board and schematic file it produced, and its check counts.  ``tools/check_gate.py`` (the git
pre-commit hook) refuses a commit unless every project's record matches the sources and files
as they are now and every count is zero -- so a board that was edited by hand, built from
sources that have changed since, or built with failing checks cannot be committed.

Hashes are taken over the text with line endings normalised, so a git checkout that rewrites
them does not invalidate a record.
"""

from __future__ import annotations

import hashlib
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROJECTS = ("NMR_Probe_Main", "NMR_Probe_Aux_Top", "NMR_AFE_Transceiver_Gradient")
CHECK_KEYS = ("erc_errors", "erc_warnings", "drc_errors", "drc_warnings", "unconnected", "parity",
              "ignored_drc_checks", "ignored_erc_checks")


def _digest(paths: list[pathlib.Path]) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
        h.update(b"\0")
    return h.hexdigest()


def source_files() -> list[pathlib.Path]:
    return [ROOT / "generate_kicad_projects.py"] + sorted((ROOT / "pcbgen").glob("*.py"))


def output_files(project: str) -> list[pathlib.Path]:
    d = ROOT / "kicad" / project
    return [d / f"{project}.kicad_pcb"] + sorted(d.glob("*.kicad_sch")) + [d / f"{project}.kicad_pro"]


def record(project: str, checks: dict) -> pathlib.Path:
    """Written by a full build, after its checks, for one project."""
    path = ROOT / "kicad" / project / f"{project}.gate.json"
    path.write_text(json.dumps({
        "sources": _digest(source_files()),
        "outputs": _digest(output_files(project)),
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
        bad = {k: v for k, v in rec.get("checks", {}).items() if v != 0}
        if bad:
            out.append(f"{project}: its full build did not pass: {bad}")
    return out
