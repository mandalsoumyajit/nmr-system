"""python -m designdb check [--no-bytes] | list | file | restore <library>/<cell> <dir> [--deep]"""

from __future__ import annotations

import sys
from pathlib import Path

from designdb import db


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "check"
    if cmd == "check":
        bad = db.check(verify_bytes="--no-bytes" not in argv)
        for b in bad:
            print("FAIL", b)
        n = sum(len(db.cells(L)) for L in db.libraries())
        print(f"{n} cells in {len(db.libraries())} libraries: " + ("clean" if not bad else f"{len(bad)} complaints"))
        return 1 if bad else 0
    if cmd == "list":
        for L in db.libraries():
            meta = db.read_lib(L)
            print(f"{L}  [{meta['status']}]  {meta['project']}")
            for c in db.cells(L):
                blob = db.read_cell(L, c)
                views = ", ".join(f"{v}:{len(blob['views'][v]['files'])}" for v in sorted(blob["views"]))
                print(f"  {c:16s} {views}")
                for b in blob.get("bom") or []:
                    print(f"  {'':16s}   uses {b}")
                for p in blob.get("pending") or []:
                    print(f"  {'':16s}   PENDING {p['what']}")
        return 0
    if cmd == "file":
        from designdb import file_designs
        file_designs.main()
        return 0
    if cmd == "restore":
        target, deep = Path(argv[2]), "--deep" in argv
        todo, done, n = [argv[1]], set(), 0
        while todo:
            r = todo.pop()
            if r in done:
                continue
            done.add(r)
            L, c = r.split("/")
            n += db.restore(L, c, target)
            if deep:
                todo += db.read_cell(L, c).get("bom") or []
        print(f"restored {n} files of {', '.join(sorted(done))} into {target}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
