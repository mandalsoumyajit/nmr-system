"""Where KiCad is installed: $KICAD_DIR if set, else the KiCad whose Python runs this, else the newest
one under Program Files, else the one on the PATH."""

from __future__ import annotations

import os
import pathlib
import shutil
import sys


def find() -> pathlib.Path:
    if os.environ.get("KICAD_DIR"):
        return pathlib.Path(os.environ["KICAD_DIR"])
    mine = pathlib.Path(sys.executable).resolve().parent
    if any((mine / f"kicad-cli{ext}").exists() for ext in (".exe", "")):
        return mine.parent
    found = [p.parents[1] for p in (pathlib.Path(os.environ.get("ProgramFiles", "/")) / "KiCad").glob("*/bin/kicad-cli.exe")]
    if found:
        return max(found, key=lambda p: [int(x) if x.isdigit() else 0 for x in p.name.split(".")])
    on_path = shutil.which("kicad-cli")
    return pathlib.Path(on_path).resolve().parents[1] if on_path else pathlib.Path("KiCad-not-found")


KICAD_DIR = find()
KICAD_CLI = KICAD_DIR / "bin" / ("kicad-cli.exe" if os.name == "nt" else "kicad-cli")
KICAD_SHARE = KICAD_DIR / "share" / "kicad"
