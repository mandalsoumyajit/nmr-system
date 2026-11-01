"""Pre-commit gate: refuse a commit whose boards are not what a passing full build of the current
sources produced (see pcbgen/gate.py).  Plain Python, no KiCad needed.

Install once per clone:   python tools/check_gate.py --install
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbgen.gate import problems  # noqa: E402

HOOK = """#!/bin/sh
# full-build gate (tools/check_gate.py)
exec python "$(git rev-parse --show-toplevel)/tools/check_gate.py"
"""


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
