"""Assembly files for a built board: what an assembler needs to place its parts, and what to buy.

    python -m pcbgen.fab [main] [aux] [afe]      # from the boards as last built; any Python

For each board, ``kicad/<project>/assembly/`` gets:

* ``<project>_BOM-JLCPCB-<side>.csv`` and ``<project>_CPL-JLCPCB-<side>.csv``: JLCPCB's SMT
  upload files, with JLCPCB's exact headers (Comment, Designator, Footprint, JLCPCB Part #;
  Designator, Mid X, Mid Y, Layer, Rotation), each pair holding the same references, for each
  ``<side>``: ``top`` (the SMD parts on the top: a top-side-only order, much the cheaper), ``bottom``
  and, on a board with SMD parts on both sides, ``both``.  A side with no SMD parts gets no files.
  Through-hole parts are left for hand soldering, as are mounting holes and the board-only copper
  "footprints" (the gradient coil's turns), which are on no list;
* ``<project>_JLCPCB_Assembly-<side>.zip``: each pair and the README, to upload;
* ``<project>_BOM-full.csv``: the procurement list, every part on the board, SMD and through-hole;
* ``<project>-pos-native.csv``: KiCad's own position file (``kicad-cli pcb export pos``), the
  source of every coordinate and rotation in the CPL;
* ``ASSEMBLY-README.txt``, ``assembly-validation.json`` and ``placement-audit.json``: what the
  files hold, the checks behind them, and what is still open before ordering.

What each part IS comes from ``kicad/parts_catalog.json``: every footprint must match exactly one
catalog part by its footprint name and its schematic value, or the export lists it as a problem.
Which JLCPCB/LCSC part is bought for it comes from ``kicad/lcsc_choices.json``, written by
``tools/jlc_parts.py`` from JLCPCB's library (reviewed in ``kicad/lcsc_choices.md``): its LCSC
number goes in the JLCPCB BOM's "JLCPCB Part #" column, the only thing JLCPCB matches reliably, and
its part number in the Comment.  A part with no choice keeps its catalog comment, written without
the ohm sign (``470k``, ``4.99R``): JLCPCB's search finds nothing for a text containing one, which is
why every resistor of the first BOMs came back unmatched.
The schematic values carry their role (``100nF_VDD``, ``100nF_VSS``), so the catalog is what lets
the BOM group identical parts; it also records the ratings the schematic does not state, as
assumptions, and the parts not yet chosen, as open items.

Coordinates are KiCad's absolute origin in mm, +X right and +Y up (so Y is negative), the frame
Gerbers are plotted in unless "use drill/place file origin" is set; bottom-side parts are not
mirrored.  Rotations are KiCad's, normalised to [0, 360): no vendor-library offsets are applied,
so every part's orientation has to be checked in the assembler's preview once its catalog part is
chosen.  The board is read as text (it is never loaded into pcbnew, which would re-save the
project) and ``kicad-cli`` runs on a temporary copy.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field

from . import kicad_install

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "kicad" / "parts_catalog.json"
CHOICES = ROOT / "kicad" / "lcsc_choices.json"
KICAD_CLI = kicad_install.KICAD_CLI
PROJECTS = {"main": "NMR_Probe_Main", "aux": "NMR_Probe_Aux_Top", "afe": "NMR_AFE_Transceiver_Gradient"}
TITLES = {"NMR_Probe_Main": "NMR probe, main board", "NMR_Probe_Aux_Top": "NMR probe, aux top board",
          "NMR_AFE_Transceiver_Gradient": "NMR AFE (transceiver and gradient driver)"}
JLC_BOM_HEADER = ["Comment", "Designator", "Footprint", "JLCPCB Part #\uff08optional\uff09"]
JLC_CPL_HEADER = ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]
FULL_BOM_HEADER = ["Item", "Qty", "Designators", "Comment", "Manufacturer", "MPN", "LCSC", "Footprint", "Mount",
                   "Assembly", "Schematic values", "Assumed", "Open item", "Note"]
POS_TOL_MM = 0.001
SIDES = (("top", ("Top",)), ("bottom", ("Bottom",)), ("both", ("Top", "Bottom")))
ORIGIN_AUDIT_MM = 0.05


# ------------------------------------------------------------------ reading the board
def sexp(text: str) -> list:
    """The board file as nested lists of atoms and (unquoted) strings."""
    tok = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')
    stack: list[list] = []
    cur: list = []
    for m in tok.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append(cur)
            cur = []
        elif t == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        elif t[0] == '"':
            cur.append(re.sub(r"\\(.)", r"\1", t[1:-1]))
        else:
            cur.append(t)
    return cur[0]


def _items(node: list, key: str) -> list[list]:
    return [e for e in node if isinstance(e, list) and e and e[0] == key]


@dataclass
class Footprint:
    ref: str
    value: str
    lib_id: str
    side: str                       # "Top" or "Bottom"
    x: float                        # KiCad board coordinates, mm, Y down
    y: float
    angle: float                    # the footprint's orientation as stored
    attrs: tuple[str, ...]
    origin_offset_mm: float         # distance from the origin to the centre of the courtyard (else the pads)

    @property
    def name(self) -> str:
        """The footprint's name without KiCad's "_Pad1.18x1.45mm_HandSolder": longer pads, the same part."""
        return re.sub(r"_Pad[\d.]+x[\d.]+mm_HandSolder$", "", self.lib_id.split(":")[-1])

    @property
    def smd(self) -> bool:
        return "smd" in self.attrs

    @property
    def tht(self) -> bool:
        return "through_hole" in self.attrs

    @property
    def listed(self) -> bool:
        """On a parts list at all: not a hole, a board-only copper shape, or do-not-populate."""
        return not ({"exclude_from_bom", "board_only", "dnp"} & set(self.attrs)) and (self.smd or self.tht)


def board_footprints(pcb: pathlib.Path) -> list[Footprint]:
    tree = sexp(pcb.read_text(encoding="utf-8"))
    out = []
    for fp in _items(tree, "footprint"):
        layer = _items(fp, "layer")[0][1]
        at = _items(fp, "at")[0]
        props = {p[1]: p[2] for p in _items(fp, "property")}
        attr = tuple(_items(fp, "attr")[0][1:]) if _items(fp, "attr") else ()
        off = _centre_offset(fp)
        out.append(Footprint(props.get("Reference", "?"), props.get("Value", ""), fp[1],
                             "Bottom" if layer == "B.Cu" else "Top", float(at[1]), float(at[2]),
                             float(at[3]) if len(at) > 3 else 0.0, attr, off))
    return out


def _centre_offset(fp: list) -> float:
    """How far the footprint's origin (what a position file gives) is from the middle of its body:
    the centre of its courtyard, or of its pads' extent when it has no courtyard.  (A pad extent
    alone is a poor yardstick: a SOT-89's tab pulls it 1.9 mm off a correctly centred origin.)"""
    pts = []
    for kind in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
        for g in _items(fp, kind):
            layer = _items(g, "layer")
            if not layer or not layer[0][1].endswith("CrtYd"):
                continue
            for key in ("start", "end", "mid", "center"):
                pts += [(float(e[1]), float(e[2])) for e in _items(g, key)]
            for pl in _items(g, "pts"):
                pts += [(float(e[1]), float(e[2])) for e in _items(pl, "xy")]
    if not pts:
        for pad in _items(fp, "pad"):
            pat, size = _items(pad, "at")[0], _items(pad, "size")[0]
            px, py, w, h = float(pat[1]), float(pat[2]), float(size[1]), float(size[2])
            if len(pat) > 3 and round(float(pat[3])) % 180 == 90:
                w, h = h, w
            pts += [(px - w / 2, py - h / 2), (px + w / 2, py + h / 2)]
    if not pts:
        return 0.0
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return math.hypot((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def native_positions(pcb: pathlib.Path, kicad_cli: pathlib.Path = KICAD_CLI) -> list[dict] | None:
    """KiCad's own position file for the board, run on a copy so nothing touches the project.
    None when kicad-cli is not installed."""
    if not kicad_cli.exists():
        return None
    with tempfile.TemporaryDirectory() as d:
        src = pathlib.Path(d) / pcb.name
        shutil.copyfile(pcb, src)
        out = pathlib.Path(d) / "pos.csv"
        subprocess.run([str(kicad_cli), "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
                        "-o", str(out), str(src)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8"))))


# ------------------------------------------------------------------ the catalog
@dataclass
class Part:
    comment: str
    footprint: str
    values: list[str]
    manufacturer: str = ""
    mpn: str = ""
    lcsc: str = ""
    assumed: str = ""
    unresolved: str = ""
    note: str = ""
    refs: list[Footprint] = field(default_factory=list)
    choice: dict = field(default_factory=dict)      # the JLCPCB/LCSC part chosen (lcsc_choices.json)


def choice_key(p: "Part") -> str:
    """A catalog part's key in lcsc_choices.json: its footprint and schematic values (not its
    comment, which may be rewritten)."""
    return f"{p.footprint}|{','.join(sorted(p.values))}"


def load_catalog(path: pathlib.Path = CATALOG, choices: pathlib.Path | None = CHOICES) -> list[Part]:
    """The catalog, each part with its chosen LCSC part (an "auto" or "confirmed" choice) where the
    catalog itself names none."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    parts = [Part(**{k: v for k, v in p.items()}) for p in raw["parts"]]
    chosen = json.loads(choices.read_text(encoding="utf-8")) if choices is not None and choices.exists() else {}
    for p in parts:
        c = chosen.get(choice_key(p))
        if c and c.get("status") in ("auto", "confirmed") and c.get("choice"):
            p.choice = dict(c["choice"], status=c["status"], checked=c.get("checked", ""))
            if not p.lcsc:
                p.lcsc = c["choice"]["lcsc"]
    return parts


def jlc_comment(p: Part) -> str:
    """The JLCPCB BOM's Comment: the chosen part's number, else the catalog comment without the ohm
    sign (470k, 4.99R, 50mR)."""
    if p.choice.get("mpn"):
        return p.choice["mpn"]
    return re.sub(r"(\d)(m|k|M)?\u03a9", lambda m: m.group(1) + {"m": "mR", None: "R"}.get(m.group(2), m.group(2)),
                  p.comment)


def match(parts: list[Part], fp: Footprint) -> list[Part]:
    return [p for p in parts if p.footprint == fp.name and fp.value in p.values]


# ------------------------------------------------------------------ helpers
def natural(ref: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", ref)]


def _deg(r: float) -> str:
    r = round(r % 360.0, 3) % 360.0
    return f"{r:.3f}".rstrip("0").rstrip(".")


def _csv(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    w.writerows(rows)
    return buf.getvalue()


def _write(path: pathlib.Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def _zip(path: pathlib.Path, files: list[pathlib.Path]) -> None:
    """Byte-stable from one build to the next: fixed timestamps, fixed order."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            info = zipfile.ZipInfo(f.name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())


# ------------------------------------------------------------------ the export
def export_assembly(proj_dir: pathlib.Path, name: str, checks: dict | None = None,
                    catalog: pathlib.Path = CATALOG, kicad_cli: pathlib.Path = KICAD_CLI,
                    out_dir: pathlib.Path | None = None) -> dict:
    """Write the board's assembly files and return its validation record (also written)."""
    pcb = proj_dir / f"{name}.kicad_pcb"
    out = out_dir or proj_dir / "assembly"
    out.mkdir(parents=True, exist_ok=True)
    fps = board_footprints(pcb)
    parts = load_catalog(catalog)
    problems: list[str] = []

    listed = [f for f in fps if f.listed]
    for f in listed:
        m = match(parts, f)
        if len(m) == 1:
            m[0].refs.append(f)
        elif not m:
            problems.append(f"{f.ref}: no catalog part for value {f.value!r} on footprint {f.name}")
        else:
            problems.append(f"{f.ref}: {len(m)} catalog parts match value {f.value!r} on footprint {f.name}")
    used = [p for p in parts if p.refs]
    smt = sorted((f for f in listed if f.smd), key=lambda f: natural(f.ref))
    hand = sorted((f for f in listed if not f.smd), key=lambda f: natural(f.ref))
    unlisted = sorted((f for f in fps if not f.listed), key=lambda f: natural(f.ref))

    # positions and rotations: KiCad's own export, checked against the board file
    native = native_positions(pcb, kicad_cli)
    pos: dict[str, tuple[float, float, float, str]] = {}
    cross = {"native": native is not None, "compared": 0, "max_position_error_mm": 0.0}
    if native is not None:
        by_ref = {r["Ref"]: r for r in native}
        for f in smt:
            r = by_ref.get(f.ref)
            if r is None:
                problems.append(f"{f.ref}: not in KiCad's position file")
                continue
            x, y, rot = float(r["PosX"]), float(r["PosY"]), float(r["Rot"])
            side = "Bottom" if r["Side"].strip().lower() == "bottom" else "Top"
            err = max(abs(x - f.x), abs(y + f.y))
            cross["compared"] += 1
            cross["max_position_error_mm"] = max(cross["max_position_error_mm"], round(err, 6))
            if err > POS_TOL_MM or side != f.side:
                problems.append(f"{f.ref}: KiCad's position file says {x:.4f}, {y:.4f} {side}; the board, "
                                f"{f.x:.4f}, {-f.y:.4f} {f.side}")
            pos[f.ref] = (x, y, rot, side)
        _write(out / f"{name}-pos-native.csv",
               _csv([["Ref", "Val", "Package", "PosX", "PosY", "Rot", "Side"]]
                    + [[r["Ref"], r["Val"], r["Package"], r["PosX"], r["PosY"], r["Rot"], r["Side"]] for r in native]))
    else:
        problems.append("kicad-cli is not installed: no position file (the CPL needs KiCad's rotations)")

    # the JLCPCB pairs, one per side and both together, or nothing if the board has no SMT parts
    jlc_sets: dict[str, dict] = {}
    bom_groups = 0
    for stale in list(out.glob(f"{name}_BOM-JLCPCB*.csv")) + list(out.glob(f"{name}_CPL-JLCPCB*.csv")) \
            + list(out.glob(f"{name}_JLCPCB_Assembly*.zip")):
        stale.unlink()
    if smt and native is not None:
        on = {s: [f for f in smt if f.ref in pos and pos[f.ref][3] == s] for s in ("Top", "Bottom")}
        for tag, sides in SIDES:
            sel = [f for s in sides for f in on[s]]
            if not sel or (tag == "both" and not (on["Top"] and on["Bottom"])):
                continue
            refset = {f.ref for f in sel}
            rows = [JLC_BOM_HEADER]
            for p in sorted(used, key=lambda p: natural(sorted((f.ref for f in p.refs), key=natural)[0])):
                refs = sorted((f.ref for f in p.refs if f.smd and f.ref in refset), key=natural)
                if refs:
                    rows.append([jlc_comment(p), ",".join(refs), p.footprint, p.lcsc])
            cpl = [JLC_CPL_HEADER] + [[f.ref, f"{pos[f.ref][0]:.6f}mm", f"{pos[f.ref][1]:.6f}mm", pos[f.ref][3],
                                       _deg(pos[f.ref][2])] for f in smt if f.ref in refset]
            bom_f, cpl_f = out / f"{name}_BOM-JLCPCB-{tag}.csv", out / f"{name}_CPL-JLCPCB-{tag}.csv"
            _write(bom_f, _csv(rows))
            _write(cpl_f, _csv(cpl))
            jlc_sets[tag] = {"bom": bom_f.name, "cpl": cpl_f.name, "zip": f"{name}_JLCPCB_Assembly-{tag}.zip",
                             "bom_rows": len(rows) - 1, "parts": len(cpl) - 1,
                             "without_lcsc": sorted({f.ref for p in used if not p.lcsc for f in p.refs
                                                     if f.ref in refset}, key=natural)}
            # each pair must name the same parts, once each
            bom_refs = [r for row in rows[1:] for r in row[1].split(",")]
            cpl_refs = [row[0] for row in cpl[1:]]
            if sorted(bom_refs) != sorted(cpl_refs) or len(set(bom_refs)) != len(bom_refs):
                problems.append(f"the {tag} JLCPCB BOM and CPL do not hold the same references once each")
        bom_groups = jlc_sets.get("both", jlc_sets.get("top", jlc_sets.get("bottom", {}))).get("bom_rows", 0)

    # the full procurement BOM
    full = [FULL_BOM_HEADER]
    for i, p in enumerate(sorted(used, key=lambda p: natural(sorted((f.ref for f in p.refs), key=natural)[0])), 1):
        refs = sorted(p.refs, key=lambda f: natural(f.ref))
        mount = "/".join(sorted({"SMD" if f.smd else "THT" for f in refs}))
        assembly = "/".join(sorted({f"JLCPCB SMT {f.side.lower()}" if f.smd else "hand solder" for f in refs}))
        c = p.choice
        note = p.note
        if c:
            note = "; ".join(x for x in (note, f"LCSC {c['lcsc']} {c.get('mpn', '')} ({c.get('brand', '')}), "
                                               f"{c.get('library', '')} library, {c.get('stock', '?')} in stock on "
                                               f"{c.get('checked', '?')} ({c.get('status')})") if x)
        full.append([str(i), str(len(refs)), ",".join(f.ref for f in refs), p.comment, p.manufacturer or c.get("brand", ""),
                     p.mpn or c.get("mpn", ""), p.lcsc, p.footprint, mount, assembly,
                     "; ".join(sorted({f.value for f in refs})), p.assumed, p.unresolved, note])
    _write(out / f"{name}_BOM-full.csv", _csv(full))

    # what is still open before ordering
    open_items = []
    for p in used:
        refs = ",".join(sorted((f.ref for f in p.refs), key=natural))
        if p.unresolved:
            open_items.append({"refs": refs, "comment": p.comment, "item": p.unresolved})
    no_lcsc = sorted({f.ref for p in used if not p.lcsc for f in p.refs if f.smd}, key=natural)
    assumed = [{"refs": ",".join(sorted((f.ref for f in p.refs), key=natural)), "comment": p.comment, "assumed": p.assumed}
               for p in used if p.assumed]
    notes = [{"refs": ",".join(sorted((f.ref for f in p.refs), key=natural)), "note": p.note} for p in used if p.note]
    offsets = [{"ref": f.ref, "footprint": f.name, "offset_mm": round(f.origin_offset_mm, 3)}
               for f in smt if f.origin_offset_mm > ORIGIN_AUDIT_MM]
    if checks is not None:
        bad = {k: v for k, v in checks.items() if v}
        if bad:
            problems.append(f"the board's build checks did not pass: {bad}")

    top = sum(f.side == "Top" for f in smt)
    rec = {
        "board": name,
        "board_sha256": hashlib.sha256(pcb.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "vendor": "JLCPCB",
        "smt_sides": ("Both" if top and top < len(smt) else "Top" if top else "Bottom") if smt else "none",
        "counts": {"smt_top": top, "smt_bottom": len(smt) - top, "smt_total": len(smt), "bom_groups": bom_groups,
                   "hand_solder": len(hand), "not_listed": len(unlisted), "catalog_parts": len(used)},
        "headers": {"BOM": JLC_BOM_HEADER, "CPL": JLC_CPL_HEADER},
        "jlc_sets": jlc_sets,
        "files": sorted(p.name for p in out.iterdir() if p.is_file() and p.suffix in (".csv", ".zip")) if smt else [],
        "coordinate_system": "KiCad absolute origin, mm, +X right, +Y up (Y negative); the Gerbers' frame when "
                             "plotted without the drill/place file origin. Bottom placements are not mirrored.",
        "rotation": "KiCad's position-file rotation normalised to [0, 360); no vendor-library offsets applied.",
        "native_cross_check": cross,
        "build_checks": checks,
        "problems": problems,
        "open_items": open_items,
        "smt_without_lcsc_part": no_lcsc,
        "assumed_ratings": assumed,
        "notes": notes,
        "origin_offsets": offsets,
        "hand_solder": [{"ref": f.ref, "value": f.value, "footprint": f.name} for f in hand],
        "not_listed": [{"ref": f.ref, "value": f.value, "footprint": f.name, "attrs": list(f.attrs)} for f in unlisted],
    }
    rec["ready_files"] = not problems
    _write(out / "assembly-validation.json", json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    audit = [dict(asdict(f), name=f.name, smd=f.smd, listed=f.listed,
                  catalog=(match(parts, f)[0].comment if len(match(parts, f)) == 1 else None))
             for f in sorted(fps, key=lambda f: natural(f.ref))]
    _write(out / "placement-audit.json", json.dumps(audit, indent=1, ensure_ascii=False) + "\n")
    _write(out / "ASSEMBLY-README.txt", readme(rec, smt))
    for s in jlc_sets.values():
        _zip(out / s["zip"], [out / s["bom"], out / s["cpl"], out / "ASSEMBLY-README.txt"])
    return rec


def readme(rec: dict, smt: list[Footprint]) -> str:
    c, name = rec["counts"], rec["board"]
    L = [f"{TITLES.get(name, name)} ({name}): assembly files", ""]
    if smt:
        sets = rec["jlc_sets"]
        L += [f"JLCPCB SMT assembly: {c['smt_total']} SMD parts, {c['smt_top']} on the top and {c['smt_bottom']} on the bottom.",
              "One upload set per side, and both together; upload the zip, or the BOM and CPL in it.  Each pair",
              "names the same references, once each.", ""]
        what = {"top": "TOP side only (the cheaper order)", "bottom": "BOTTOM side only", "both": "BOTH sides"}
        for tag in ("top", "bottom", "both"):
            s = sets.get(tag)
            if s:
                L += [f"  {what[tag]}: {s['zip']}",
                      f"    BOM: {s['bom']}   ({s['bom_rows']} rows)",
                      f"    CPL: {s['cpl']}   ({s['parts']} parts)"]
        if sets.get("top") and c["smt_bottom"]:
            bottom = [f.ref for f in smt if f.side == "Bottom"]
            L += ["", f"With a top-side-only order, the {len(bottom)} bottom-side SMD parts are left to solder by hand",
                  "(or to a second, bottom-side order): " + ", ".join(bottom)]
        L += [""]
    else:
        L += ["No SMD parts: nothing for SMT assembly. The board needs only hand soldering.", ""]
    if rec["hand_solder"]:
        L += [f"Hand solder ({c['hand_solder']} through-hole parts, on no assembly file):",
              "  " + ", ".join(h["ref"] for h in rec["hand_solder"]), ""]
    if rec["not_listed"]:
        L += ["On no list: " + ", ".join(h["ref"] for h in rec["not_listed"])
              + " (mounting holes, and copper shapes that are part of the board).", ""]
    L += [f"{name}_BOM-full.csv is the procurement list: every part, its manufacturer part number",
          "where one is chosen, and the ratings and open items below.", "",
          "Coordinates: " + rec["coordinate_system"],
          "Rotation: " + rec["rotation"],
          "Check every polarised part and IC's pin 1 in JLCPCB's placement preview once its part is chosen.", ""]
    x = rec["native_cross_check"]
    if x["native"]:
        L += [f"KiCad's own position file ({name}-pos-native.csv) is the source of the CPL; it agrees with the",
              f"board file for all {x['compared']} parts to {x['max_position_error_mm']:.6f} mm.", ""]
    if rec["origin_offsets"]:
        L += ["Footprints whose origin is not the centre of their pads (the CPL gives the origin; check it):"]
        L += [f"  {o['ref']} ({o['footprint']}): {o['offset_mm']:.3f} mm" for o in rec["origin_offsets"]]
        L += [""]
    if rec["build_checks"] is not None:
        bad = {k: v for k, v in rec["build_checks"].items() if v}
        L += [("The build's checks (ERC, DRC with schematic parity, schematic layout) all passed." if not bad
               else f"THE BUILD'S CHECKS DID NOT PASS: {bad}"), ""]
    if rec["problems"]:
        L += ["PROBLEMS: these files are NOT ready to upload:"] + [f"  - {p}" for p in rec["problems"]] + [""]
    L += ["Before ordering:"]
    L += ["  - the LCSC parts in the BOM were chosen by tools/jlc_parts.py from JLCPCB's library: check them in",
          "    kicad/lcsc_choices.md (stock changes; a choice fixed by hand is marked confirmed there)"]
    if rec["smt_without_lcsc_part"]:
        L += [f"  - choose a JLCPCB/LCSC part for each BOM row still without one: {len(rec['smt_without_lcsc_part'])} SMD parts "
              f"({', '.join(rec['smt_without_lcsc_part'])}); JLCPCB matches those by Comment and Footprint, which it may get "
              "wrong, or they are consigned or hand-soldered"]
    L += [f"  - {o['refs']}: {o['item']}" for o in rec["open_items"]]
    if rec["assumed_ratings"]:
        L += ["  - review the ratings assumed where the schematic does not state them:"]
        L += [f"      {a['refs']}: {a['comment']}  ({a['assumed']})" for a in rec["assumed_ratings"]]
    if rec["notes"]:
        L += ["Notes:"] + [f"  - {n['refs']}: {n['note']}" for n in rec["notes"]]
    L += ["", "Generated by pcbgen/fab.py from the board file and kicad/parts_catalog.json.",
          f"Board file sha256 (line endings normalised): {rec['board_sha256']}", ""]
    return "\r\n".join(L)


def main(argv: list[str]) -> int:
    which = [PROJECTS[a] for a in argv] if argv else list(PROJECTS.values())
    status = 0
    for name in which:
        rec = export_assembly(ROOT / "kicad" / name, name)
        c = rec["counts"]
        print(f"{name}: {c['smt_total']} SMT ({c['smt_top']} top, {c['smt_bottom']} bottom) in {c['bom_groups']} BOM rows, "
              f"{c['hand_solder']} hand-solder, {len(rec['open_items'])} open items, "
              f"{len(rec['smt_without_lcsc_part'])} SMD parts without an LCSC part")
        for p in rec["problems"]:
            print(f"   PROBLEM {p}")
        status |= bool(rec["problems"])
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
