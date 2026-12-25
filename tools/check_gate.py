"""Pre-commit gate: refuse a commit whose boards are not what a passing full build of the current
sources produced (see pcbgen/gate.py).  Plain Python, no KiCad needed.

Install once per clone:   python tools/check_gate.py --install
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbgen import gate  # noqa: E402

HOOK = """#!/bin/sh
# full-build gate (tools/check_gate.py)
exec python "$(git rev-parse --show-toplevel)/tools/check_gate.py"
"""


def problems() -> list[str]:
    """gate.problems(), whichever system the build ran on.

    A record's hash depends on the order of the files, which the gate takes from sorted(): Windows ignores case there
    (NMR_... after afe_...) and Linux does not, so a record made on one was refused on the other.  Both orders are tried
    for every project.  Each hash still covers every file's name and bytes, so a changed file matches neither.
    (Not in pcbgen/gate.py: that file is one of the sources the records hash.)"""
    names, files = gate.PROJECTS, gate.output_files
    orders = (lambda p: p.name, lambda p: p.name.lower())
    out = []
    try:
        for name in names:
            gate.PROJECTS = (name,)
            tries = []
            for key in orders:
                gate.output_files = lambda project, key=key: sorted(files(project), key=lambda p: (p.suffix != ".kicad_pcb", key(p)))
                tries.append(gate.problems())
            out += min(tries, key=len)
    finally:
        gate.PROJECTS, gate.output_files = names, files
    return out


def main() -> int:
    if "--install" in sys.argv:
        hook = ROOT / ".git" / "hooks" / "pre-commit"
        hook.write_text(HOOK, encoding="ascii", newline="\n")
        print(f"installed {hook}")
        return 0
    bad = problems()
    if bad:
        print("commit refused -- the boards are not from a passing full build of these sources:")
        for b in bad:
            print("  -", b)
        print("run the full build:  <KiCad python> generate_kicad_projects.py   (all three boards)")
        return 1
    print("full-build gate: all three boards match a passing full build of the current sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())
