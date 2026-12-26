"""The design database: library / cell / view, records in git, bytes in the store, joined by md5.

    design/<library>/lib.json                 what the library holds, and its status
    design/<library>/<cell>/cell.json         every view's files (md5, bytes, origin, commit), the bound
                                              view of each type, the bill of materials, what is pending
    design_store/<library>/<cell>/<view>/...  the bytes, each at its origin's repository path

The model is spec2si's (spec2si-tsmc65 ADR 0003, adopted in spec2si-tsmc28):
* identity is LIBRARY / CELL / VIEW.  A library holds one system generation (nmr_v1: the system that
  was fabricated; nmr_v2: the eight-bar redesign); a cell name repeats across libraries and means a
  different design in each; a part carried over unchanged appears in both with ONE md5;
* a re-spin is a NEW VIEW, never an edit of a filed one: ``file_cell`` refuses to change the bytes of
  a view it has filed;
* a bill of materials is a list of fully qualified ``<library>/<cell>`` references, with no search
  order;
* every byte is checked against its md5; an origin must be committed and clean when it is filed, and
  its commit is recorded.
Unlike spec2si's, the store is inside the repository and in git, holding each file's COMMITTED blob (not this
checkout's line endings; .gitattributes keeps it -text); git keeps identical bytes once, so
filing an unchanged work file costs the repository nothing.  The work directories (kicad/, base/,
magnet_holder/, gradients/, nmr_ad3/, ...) go on changing; the store does not.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIEW_TYPES = {
    "source": "scripts that generate the design",
    "model": "physics models that size or verify it",
    "results": "what those models and the bench measured",
    "doc": "the design's write-up",
    "cad": "mechanical solids (STEP, STL)",
    "drawing": "pictures and drawings",
    "kicad": "a KiCad project: schematic, layout, rules and library tables",
    "checks": "rule checks and their verdicts (DRC, ERC, gates, fit checks, tests)",
    "fabrication": "what the board house makes from (Gerber, drill)",
    "assembly": "what the assembler places from (BOM, CPL)",
    "library": "symbols, footprints, 3-D models",
    "firmware": "the software that runs the system",
    "tools": "bench utilities",
    "procurement": "parts, sources and orders",
}
PRIVATE = ("JLCPCB_assembly_",)     # order records with a contact's name and phone: never filed
MAX_PATH = 250                     # Windows


def design_dir(root=ROOT) -> Path:
    return Path(root) / "design"


def store_dir(root=ROOT) -> Path:
    return Path(root) / "design_store"


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def libraries(root=ROOT) -> list[str]:
    d = design_dir(root)
    return sorted(p.name for p in d.iterdir() if (p / "lib.json").exists()) if d.exists() else []


def cells(lib: str, root=ROOT) -> list[str]:
    return sorted(p.name for p in (design_dir(root) / lib).iterdir() if (p / "cell.json").exists())


def read_lib(lib: str, root=ROOT) -> dict:
    return json.loads((design_dir(root) / lib / "lib.json").read_text(encoding="utf-8"))


def read_cell(lib: str, cell: str, root=ROOT) -> dict:
    return json.loads((design_dir(root) / lib / cell / "cell.json").read_text(encoding="utf-8"))


def write_json(path: Path, blob: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(blob, indent=1, sort_keys=True) + "\n"
    assert all(ord(c) < 128 for c in text), path
    path.write_text(text, encoding="ascii", newline="\n")


def ref(lib: str, cell: str) -> str:
    return f"{lib}/{cell}"


# ------------------------------------------------------------------ check
def check(root=ROOT, verify_bytes: bool = True) -> list[str]:
    """-> every complaint across the tree; [] is clean."""
    bad, known, refs = [], set(), {}
    root = Path(root)
    for L in libraries(root):
        meta = read_lib(L, root)
        for k in ("project", "status"):
            if not meta.get(k):
                bad.append(f"library {L} does not declare its {k}")
        for c in cells(L, root):
            known.add(ref(L, c))
    filed = set()
    for L in libraries(root):
        for c in cells(L, root):
            r = ref(L, c)
            blob = read_cell(L, c, root)
            if blob.get("library") != L or blob.get("cell") != c:
                bad.append(f"{r}: cell.json names {blob.get('library')}/{blob.get('cell')}")
            views = blob.get("views") or {}
            if not views:
                bad.append(f"{r} has no views")
            for vname, v in sorted(views.items()):
                if v.get("type") not in VIEW_TYPES:
                    bad.append(f"{r} view {vname} has type {v.get('type')!r}, not a view type")
                if not v.get("provenance", {}).get("from"):
                    bad.append(f"{r} view {vname} does not say where it came from")
                if not v.get("files"):
                    bad.append(f"{r} view {vname} has no files")
                for f in v.get("files", []):
                    p = f["path"]
                    if not p.startswith(f"{L}/{c}/{vname}/"):
                        bad.append(f"{r} view {vname}: {p} is not under {L}/{c}/{vname}/")
                    if any(s in p for s in PRIVATE):
                        bad.append(f"{r} view {vname}: {p} is a private order record")
                    full = store_dir(root) / p
                    filed.add(full.resolve())
                    if len(str(full)) > MAX_PATH:
                        bad.append(f"{r}: {p} is {len(str(full))} characters with the store's path, over {MAX_PATH}")
                    if not verify_bytes:
                        continue
                    if not full.exists():
                        bad.append(f"{r} view {vname}: {p} is missing from the store")
                    elif full.stat().st_size != f["bytes"] or md5(full) != f["md5"]:
                        bad.append(f"{r} view {vname}: {p} does not match its md5 -- refused")
            types = {v.get("type") for v in views.values()}
            bound = blob.get("bound") or {}
            for t in sorted(types):
                if t not in bound:
                    bad.append(f"{r} has views of type {t} and none bound")
                elif bound[t] not in views or views[bound[t]].get("type") != t:
                    bad.append(f"{r} binds {t} to {bound[t]!r}, which is not a view of that type")
            for t in sorted(set(bound) - types):
                bad.append(f"{r} binds {t} but has no view of that type")
            refs[r] = list(blob.get("bom") or [])
            for b in refs[r]:
                if "/" not in b:
                    bad.append(f"{r} BOM entry {b!r} is not a fully qualified <library>/<cell>")
                elif b not in known:
                    bad.append(f"{r} BOM entry {b} does not resolve")
                elif b == r:
                    bad.append(f"{r} lists itself")
            for p in blob.get("pending") or []:
                if not p.get("what") or not p.get("why"):
                    bad.append(f"{r} pending entry {p} needs both what and why")
    # cycles
    def visit(n, path):
        for b in refs.get(n, []):
            if b in path:
                bad.append("BOM cycle: " + " -> ".join(path + [b]))
            elif b in refs:
                visit(b, path + [b])
    for r in refs:
        visit(r, [r])
    # orphans: bytes in the store that no record claims
    if verify_bytes and store_dir(root).exists():
        for p in store_dir(root).rglob("*"):
            if p.is_file() and p.resolve() not in filed:
                bad.append(f"{p.relative_to(store_dir(root)).as_posix()} is in the store but in no record")
    return bad


# ------------------------------------------------------------------ filing
def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def origin_commit(rel: str) -> str:
    """The commit that last changed a tracked, clean work file; refuses anything else."""
    if not git("ls-files", "--", rel):
        raise SystemExit(f"{rel} is not tracked: commit it before filing it")
    if git("status", "--porcelain", "--", rel):
        raise SystemExit(f"{rel} has uncommitted changes: commit them before filing it")
    return git("log", "-1", "--format=%h %ad", "--date=short", "--", rel)


def blob(rel: str) -> bytes:
    """A tracked file's bytes as committed at HEAD (git's own form, whatever this checkout's endings)."""
    return subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=ROOT, capture_output=True, check=True).stdout


def generated_bytes(src: Path, rel: str, prev: dict | None) -> bytes:
    """A generated file's bytes.  Its work copy sits in a temporary folder that gets cleared, so once a
    view has filed it, a missing copy is read from the store, if it still matches its recorded md5.  A copy
    that exists is always the one used, and a file no view holds must exist."""
    if src.is_file():
        return src.read_bytes()
    filed = next((f for f in (prev or {}).get("files", []) if f["path"] == rel), None)
    if filed is None:
        raise SystemExit(f"{rel} is not filed yet and {src} does not exist: run its check and save the output there")
    kept = store_dir() / filed["path"]
    data = kept.read_bytes() if kept.is_file() else None
    if data is None or hashlib.md5(data).hexdigest() != filed["md5"]:
        raise SystemExit(f"{src} does not exist, and the filed copy of {rel} is missing or does not match its md5")
    return data


def file_cell(lib: str, cell: str, views: dict, bom=(), pending=(), note: str = "") -> dict:
    """File a cell.  views: name -> {"type", "files": [repo-relative origins, or (path, origin label)],
    "provenance": {...}, "bound": bool}.  A filed view's bytes never change: re-filing the same bytes is
    a no-op, different bytes are refused (a re-spin is a new view).  A generated file already filed need
    not exist outside the store (generated_bytes)."""
    rec_path = design_dir() / lib / cell / "cell.json"
    old = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.exists() else {}
    out = {"library": lib, "cell": cell, "views": {}, "bound": {}, "bom": list(bom), "pending": list(pending)}
    if note:
        out["note"] = note
    for vname, spec in views.items():
        prev = (old.get("views") or {}).get(vname)
        files = []
        for item in spec["files"]:
            if isinstance(item, tuple):                       # a generated file: (path, origin label)
                src, label, commit = Path(item[0]), item[1], "generated"
                rel = f"{spec.get('generated_dir', 'generated')}/{src.name}"
                data = generated_bytes(src, f"{lib}/{cell}/{vname}/{rel}", prev)
            else:                                             # the COMMITTED bytes, not this checkout's:
                rel, label = item, item                       # git may give a work file CRLF endings here
                commit = origin_commit(item)                  # and LF elsewhere; the store (-text in
                data = blob(item)                             # .gitattributes) keeps the blob as it is
            files.append({"path": f"{lib}/{cell}/{vname}/{rel}", "origin": label, "commit": commit,
                          "bytes": len(data), "md5": hashlib.md5(data).hexdigest(), "_data": data})
        if prev is not None:
            same = sorted((f["path"], f["md5"]) for f in prev["files"]) == sorted((f["path"], f["md5"]) for f in files)
            if not same:
                raise SystemExit(f"{lib}/{cell} view {vname} is filed with other bytes: file a re-spin as a new view")
            out["views"][vname] = prev
        else:
            for f in files:
                dst = store_dir() / f["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(f["_data"])
            out["views"][vname] = {"type": spec["type"], "provenance": spec["provenance"],
                                   "files": [{k: v for k, v in f.items() if k != "_data"} for f in files]}
        if spec.get("bound", True):
            out["bound"].setdefault(spec["type"], vname)
    for vname in set(old.get("views") or {}) - set(views):        # a view filed earlier stays filed
        out["views"][vname] = old["views"][vname]
    write_json(rec_path, out)
    return out


def restore(lib: str, cell: str, target: Path, views=None) -> int:
    """Write a cell's bound views (or the named ones) into ``target`` at their origin paths: the work
    tree as it was filed.  Returns the number of files written."""
    blob = read_cell(lib, cell)
    names = views or sorted(set(blob["bound"].values()))
    n = 0
    for vname in names:
        for f in blob["views"][vname]["files"]:
            rel = f["path"].split("/", 3)[3]
            dst = Path(target) / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(store_dir() / f["path"], dst)
            n += 1
    return n
