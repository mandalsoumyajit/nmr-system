"""Fabrication files for a built board: what a PCB fab needs to make the bare board.

    python -m pcbgen.fabrication [main] [aux] [afe]   # from the boards as last built; any Python

For each board, ``kicad/<project>/fabrication/`` gets:

* ``<project>-<layer>.<ext>``: Gerber X2, metric, 4.6, absolute coordinates, for the four copper
  layers, both solder masks (silkscreen clipped against their openings), both silkscreens, both
  paste layers (JLCPCB cuts its SMT stencil from them; a bare-board order ignores them) and
  Edge.Cuts, plus ``<project>-job.gbrjob``, the Gerber job file naming each file's function;
* ``<project>-PTH.drl`` and ``<project>-NPTH.drl``: Excellon, metric, decimal, absolute, plated
  and unplated holes in separate files, unmirrored;
* ``drill-report.txt``: KiCad's hole report (tools, diameters, counts);
* ``FABRICATION-README.txt``: the layer stack top to bottom with each file, the board size, the
  holes by diameter and the result of the build's DRC;
* ``export-manifest.json``: the board file's sha256, the drill counts, each file's sha256 and
  every check below;
* ``<project>_Gerber_Drill.zip``: all of the above, to upload.

Every coordinate is in KiCad's absolute origin, mm (+Y up in the Gerber and Excellon files, as
in the assembly CPL), NOT the drill/place file origin: the Gerbers, the drill files and
``assembly/<project>_CPL-JLCPCB-<side>.csv`` share one frame.  The export checks that: every hole in the
drill files is a via or pad hole of the board at (x, -y), every corner of the board's outline is
a vertex of the Edge.Cuts Gerber at (x, -y), and the drill counts by diameter are the board's.

``kicad-cli`` runs on a temporary copy of the board (the project is never loaded or re-saved),
without refilling zones: the build's DRC already refilled and saved them.  KiCad stamps the
export time into every Gerber, drill, job and report header; the export sets those stamps to the
board's revision date (``pcbgen.project.DATE``) and writes the ZIP with fixed timestamps, so the
same board always gives the same bytes.  The DRC result is the build's: the checks passed in by
the build, or, run standalone, the full-build gate record when it is the record of this board.
"""

from __future__ import annotations

import hashlib
import json
import math
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

from pcbgen import fab, gate
from pcbgen.project import DATE

ROOT = fab.ROOT
KICAD_CLI = fab.KICAD_CLI
PROJECTS = fab.PROJECTS


def copper_names(n: int) -> list[str]:
    """The copper layers of an ``n``-layer board, top to bottom."""
    return ["F.Cu"] + [f"In{k}.Cu" for k in range(1, n - 1)] + ["B.Cu"]


def gerber_layers(n: int) -> str:
    return ",".join(copper_names(n) + ["F.Paste", "B.Paste", "F.SilkS", "B.SilkS", "F.Mask", "B.Mask", "Edge.Cuts"])


def stack(n: int) -> list[tuple[str, str]]:
    """Top to bottom, by the job file's FileFunction (the outline last)."""
    cu = ([("Copper,L1,Top", "L1 top copper")] + [(f"Copper,L{k},Inr", f"L{k} inner copper") for k in range(2, n)]
          + [(f"Copper,L{n},Bot", f"L{n} bottom copper")])
    return ([("SolderPaste,Top", "top paste (SMT stencil only)"), ("Legend,Top", "top silkscreen"),
             ("SolderMask,Top", "top solder mask")] + cu
            + [("SolderMask,Bot", "bottom solder mask"), ("Legend,Bot", "bottom silkscreen"),
               ("SolderPaste,Bot", "bottom paste (SMT stencil only)"), ("Profile", "board outline")])


def copper_count(pcb: pathlib.Path) -> int:
    """The board's copper layers, from the layer table of its .kicad_pcb."""
    import re
    return len(set(re.findall(r'\(\d+ "((?:F|B|In\d+)\.Cu)"', pcb.read_text(encoding="utf-8"))))


LAYERS = gerber_layers(4)
STACK = stack(4)
COPPER = copper_names(4)
STAMP = f"{DATE}T00:00:00+00:00"
FIXED = ("FABRICATION-README.txt", "export-manifest.json", "drill-report.txt")
TOL_MM = 0.001


# ------------------------------------------------------------------ the board's holes and outline
def board_holes(pcb: pathlib.Path) -> list[dict]:
    """Every drilled hole of the board: vias and through-hole pads, at KiCad board coordinates
    (Y down), with diameter and plating.  An oval hole is listed by its width and height."""
    tree = fab.sexp(pcb.read_text(encoding="utf-8"))
    out = []
    for v in fab._items(tree, "via"):
        at, drill = fab._items(v, "at")[0], fab._items(v, "drill")[0]
        out.append({"x": float(at[1]), "y": float(at[2]), "d": float(drill[1]), "plated": True, "kind": "via",
                    "ref": ""})
    for fp in fab._items(tree, "footprint"):
        at = fab._items(fp, "at")[0]
        fx, fy, fa = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        props = {p[1]: p[2] for p in fab._items(fp, "property")}
        c, s = math.cos(math.radians(fa)), math.sin(math.radians(fa))
        for pad in fab._items(fp, "pad"):
            if pad[2] not in ("thru_hole", "np_thru_hole"):
                continue
            pat = fab._items(pad, "at")[0]
            drill = fab._items(pad, "drill")[0]
            px, py = float(pat[1]), float(pat[2])
            off = fab._items(drill, "offset")
            if off:
                # the hole offset is in the pad's own frame, which is rotated by the pad's angle
                pa = math.radians(float(pat[3]) - fa if len(pat) > 3 else 0.0)
                ox, oy = float(off[0][1]), float(off[0][2])
                px += ox * math.cos(pa) + oy * math.sin(pa)
                py += -ox * math.sin(pa) + oy * math.cos(pa)
            # KiCad stores pad positions in the footprint's own frame; a footprint angle is
            # counter-clockwise on screen, with Y down
            x, y = fx + px * c + py * s, fy - px * s + py * c
            dims = [e for e in drill[1:] if not isinstance(e, list)]
            oval = dims[0] == "oval"
            nums = [float(e) for e in dims[1:]] if oval else [float(dims[0])]
            out.append({"x": x, "y": y, "d": nums[0], "h": nums[1] if oval and len(nums) > 1 else nums[0],
                        "plated": pad[2] == "thru_hole", "kind": "pad", "ref": f"{props.get('Reference', '?')}.{pad[1]}"})
    return out


def board_outline_points(pcb: pathlib.Path) -> list[tuple[float, float]]:
    """The start and end points of the board's own Edge.Cuts drawings, KiCad board coordinates."""
    tree = fab.sexp(pcb.read_text(encoding="utf-8"))
    pts = []
    for kind in ("gr_line", "gr_arc", "gr_rect"):
        for g in fab._items(tree, kind):
            layer = fab._items(g, "layer")
            if layer and layer[0][1] == "Edge.Cuts":
                pts += [(float(e[1]), float(e[2])) for key in ("start", "end") for e in fab._items(g, key)]
    return pts


# ------------------------------------------------------------------ reading what KiCad wrote
def read_excellon(text: str) -> list[dict]:
    """Every hit of an Excellon file as {tool, d, function, x, y, slot}: ``T<n>C<d>`` tools with
    KiCad's ``TA.AperFunction`` comment before each, then ``T<n>`` selections and ``X..Y..``
    hits (a ``G85`` slot is one hit at its start)."""
    tools, func, pending, hits = {}, {}, "", []
    body, tool, x, y = False, None, 0.0, 0.0
    for line in text.splitlines():
        line = line.strip()
        if not body:
            if line.startswith("; #@! TA.AperFunction,"):
                pending = line.split(",", 1)[1]
            m = re.fullmatch(r"T(\d+)C([\d.]+)", line)
            if m:
                tools[int(m.group(1))], func[int(m.group(1))] = float(m.group(2)), pending
            if line == "%":
                body = True
            continue
        m = re.fullmatch(r"T(\d+)", line)
        if m:
            tool = int(m.group(1))
            continue
        if line.startswith(("X", "Y")):
            start = line.split("G85")[0]
            mx, my = re.search(r"X(-?[\d.]+)", start), re.search(r"Y(-?[\d.]+)", start)
            x = float(mx.group(1)) if mx else x
            y = float(my.group(1)) if my else y
            hits.append({"tool": tool, "d": tools[tool], "function": func[tool], "x": x, "y": y, "slot": "G85" in line})
    return hits


def read_gerber_points(text: str) -> list[tuple[float, float]]:
    """Every coordinate a Gerber file draws to or flashes at, in mm (format 4.6, absolute)."""
    m = re.search(r"%FSLAX(\d)(\d)Y(\d)(\d)\*%", text)
    scale = 10 ** int(m.group(2)) if m else 10 ** 6
    pts, x, y = [], 0, 0
    for line in text.splitlines():
        if not re.match(r"[XY]-?\d", line):
            continue
        mx, my = re.search(r"X(-?\d+)", line), re.search(r"Y(-?\d+)", line)
        x = int(mx.group(1)) if mx else x
        y = int(my.group(1)) if my else y
        pts.append((x / scale, y / scale))
    return pts


def _restamp(path: pathlib.Path) -> int:
    """Set KiCad's export-time stamps in a Gerber, drill, job or report file to the board's
    revision date.  Returns how many it replaced."""
    text = path.read_bytes().decode("ascii")
    n = 0
    for pat, rep in ((r"%TF\.CreationDate,[^*]*\*%", f"%TF.CreationDate,{STAMP}*%"),
                     (r"(G04 Created by KiCad \([^)]*\) date )[^*]*\*", rf"\g<1>{DATE} 00:00:00*"),
                     (r"(; DRILL file KiCad \S+ date )\S+", rf"\g<1>{DATE}T00:00:00"),
                     (r"(; #@! TF\.CreationDate,)\S+", rf"\g<1>{STAMP}"),
                     (r'("CreationDate": ")[^"]*"', rf'\g<1>{STAMP}"'),
                     (r"(Created on )\S+", rf"\g<1>{DATE}T00:00:00")):
        text, k = re.subn(pat, rep, text)
        n += k
    path.write_bytes(text.encode("ascii"))
    return n


def _sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _mm(v: str) -> float:
    return float(str(v).split()[0])


# ------------------------------------------------------------------ the build's checks
def build_checks(proj_dir: pathlib.Path, name: str, checks: dict | None) -> tuple[dict | None, str]:
    """The check counts that vouch for this board, and where they came from: the build's own
    (passed in), or the full-build gate record when it was written for this very board."""
    if checks is not None:
        return {k: checks.get(k) for k in gate.CHECK_KEYS}, "the build that wrote this board"
    rec_path = proj_dir / f"{name}.gate.json"
    if not rec_path.exists():
        return None, f"no full-build record ({rec_path.name})"
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    if proj_dir.resolve() == (ROOT / "kicad" / name).resolve() and rec.get("outputs") != gate._digest(gate.output_files(name)):
        return None, f"{rec_path.name} is not the record of this board (it was edited or rebuilt since)"
    return rec.get("checks"), f"the full build that wrote this board ({rec_path.name})"


# ------------------------------------------------------------------ the export
def export_fabrication(proj_dir: pathlib.Path, name: str, checks: dict | None = None,
                       kicad_cli: pathlib.Path = KICAD_CLI, out_dir: pathlib.Path | None = None) -> dict:
    """Write the board's Gerber and drill package and return its manifest (also written)."""
    pcb = proj_dir / f"{name}.kicad_pcb"
    n_cu = copper_count(pcb)
    out = out_dir or proj_dir / "fabrication"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.iterdir():
        if f.is_file() and (f.name.startswith((f"{name}-", f"{name}_")) or f.name in FIXED):
            f.unlink()
    problems: list[str] = []
    zip_name = f"{name}_Gerber_Drill.zip"
    man: dict = {"board": name, "board_sha256": hashlib.sha256(pcb.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                 "board_sha256_note": "sha256 of the .kicad_pcb with line endings normalised, as in assembly-validation.json"}
    if not kicad_cli.exists():
        problems.append("kicad-cli is not installed: no Gerber or drill files")
        man.update(problems=problems, ready_files=False)
        fab._write(out / "export-manifest.json", json.dumps(man, indent=1) + "\n")
        return man

    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        src = tmp / pcb.name
        shutil.copyfile(pcb, src)
        g = tmp / "out"
        g.mkdir()

        def run(*args: str) -> None:
            subprocess.run([str(kicad_cli), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        run("pcb", "export", "gerbers", "-l", gerber_layers(n_cu), "--subtract-soldermask", "--precision", "6", "-o", str(g), str(src))
        run("pcb", "export", "drill", "--format", "excellon", "--drill-origin", "absolute", "--excellon-units", "mm",
            "--excellon-zeros-format", "decimal", "--excellon-oval-format", "alternate", "--excellon-separate-th",
            "--generate-report", "--report-path", str(g / "drill-report.txt"), "-o", str(g), str(src))
        run("pcb", "export", "stats", "--format", "json", "--units", "mm", "-o", str(tmp / "stats.json"), str(src))
        stats = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
        version = subprocess.run([str(kicad_cli), "version"], capture_output=True, text=True).stdout.strip()
        stamps = {f.name: _restamp(f) for f in sorted(g.iterdir())}
        for f in g.iterdir():
            shutil.copyfile(f, out / f.name)

    # the layers, top to bottom, from KiCad's own job file
    job_name = f"{name}-job.gbrjob"
    job = json.loads((out / job_name).read_text(encoding="utf-8"))
    by_func = {a["FileFunction"]: a["Path"] for a in job["FilesAttributes"]}
    layers = []
    for func, what in stack(n_cu):
        path = by_func.pop(func, None)
        if path is None or not (out / path).exists():
            problems.append(f"no Gerber for {func} ({what})")
            continue
        layers.append({"file": path, "function": func, "what": what})
    if by_func:
        problems.append(f"Gerbers the README does not describe: {sorted(by_func.values())}")
    for f, n in stamps.items():
        if n == 0:
            problems.append(f"{f}: found no export-time stamp to fix")

    # zones on each copper layer, to say what the inner layers are
    tree = fab.sexp(pcb.read_text(encoding="utf-8"))
    zone_nets: dict[str, set[str]] = {}
    for z in fab._items(tree, "zone"):
        # KiCad 10 names the net, (net "GND"); older files number it and add (net_name "GND")
        net = [n[1] for n in fab._items(z, "net_name") + fab._items(z, "net") if len(n) > 1 and not n[1].isdigit()]
        lays = [e for ln in fab._items(z, "layers") + fab._items(z, "layer") for e in ln[1:]]
        for ln in lays:
            if net and net[0]:
                zone_nets.setdefault(ln, set()).add(net[0])
    for la in layers:
        if la["function"].startswith("Copper"):
            cu = copper_names(n_cu)[int(la["function"].split(",")[1][1:]) - 1]
            la["layer"] = cu
            nets = sorted(zone_nets.get(cu, set()) | zone_nets.get("*.Cu", set()))
            if nets:
                la["zones"] = nets

    # the drill files, against the board's holes
    holes = board_holes(pcb)
    drills = {}
    for kind, plated in (("PTH", True), ("NPTH", False)):
        fname = f"{name}-{kind}.drl"
        if not (out / fname).exists():
            problems.append(f"no {fname}")
            continue
        hits = read_excellon((out / fname).read_text(encoding="ascii"))
        tools: dict[tuple[float, str], int] = {}
        for h in hits:
            key = (h["d"], h["function"].split(",")[-1])
            tools[key] = tools.get(key, 0) + 1
        drills[fname] = {"plated": plated, "holes": len(hits), "slots": sum(h["slot"] for h in hits),
                         "by_diameter": [{"diameter_mm": d, "function": fn, "count": n}
                                         for (d, fn), n in sorted(tools.items())]}
        want = [h for h in holes if h["plated"] == plated]
        got = {}
        for h in hits:
            got.setdefault(f"{h['d']:.3f}", []).append((h["x"], h["y"]))
        need = {}
        for h in want:
            need.setdefault(f"{h['d']:.3f}", []).append((h["x"], -h["y"]))
        counts_got = {k: len(v) for k, v in sorted(got.items())}
        counts_need = {k: len(v) for k, v in sorted(need.items())}
        if counts_got != counts_need:
            problems.append(f"{fname}: holes by diameter {counts_got}, the board has {counts_need}")
        missing = [(k, p) for k, ps in need.items() for p in ps
                   if not any(abs(p[0] - q[0]) <= TOL_MM and abs(p[1] - q[1]) <= TOL_MM for q in got.get(k, []))]
        if missing:
            problems.append(f"{fname}: {len(missing)} board holes are not at (x, -y) in the drill file, e.g. {missing[0]}")
        drills[fname]["positions_checked"] = len(want) - len(missing)

    # the outline, against the board's
    edge = [la["file"] for la in layers if la["function"] == "Profile"]
    outline = {"board_vertices": 0, "found": 0}
    if edge:
        gp = read_gerber_points((out / edge[0]).read_text(encoding="ascii"))
        bp = board_outline_points(pcb)
        found = sum(any(abs(x - gx) <= TOL_MM and abs(-y - gy) <= TOL_MM for gx, gy in gp) for x, y in bp)
        outline = {"board_vertices": len(bp), "found": found}
        if not bp or found != len(bp):
            problems.append(f"{edge[0]}: {len(bp) - found} of the board's {len(bp)} outline vertices are not at (x, -y)")
        xs, ys = [p[0] for p in gp], [p[1] for p in gp]
        outline["extent_mm"] = {"x": [min(xs), max(xs)], "y": [min(ys), max(ys)]}

    # the checks that vouch for the board
    chk, source = build_checks(proj_dir, name, checks)
    drc_path = proj_dir / f"{name}_drc.json"
    drc = None
    if drc_path.exists():
        r = json.loads(drc_path.read_text(encoding="utf-8"))
        drc = {"errors": sum(v["severity"] == "error" for v in r.get("violations", [])),
               "warnings": sum(v["severity"] == "warning" for v in r.get("violations", [])),
               "unconnected": len(r.get("unconnected_items", [])), "parity": len(r.get("schematic_parity", [])),
               "ignored_checks": len(r.get("ignored_checks", []))}
    if chk is None:
        problems.append(f"no check result vouches for this board: {source}")
    elif any(v for v in chk.values()):
        problems.append(f"the board's build checks did not pass: { {k: v for k, v in chk.items() if v} }")

    man.update({
        "title": fab.TITLES.get(name, name),
        "kicad": version,
        "board_size_mm": {"width": _mm(stats["board"]["width"]), "height": _mm(stats["board"]["height"]),
                          "thickness": _mm(stats["board"]["board_thickness"])},
        "format": {"gerber": "Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; "
                             "silkscreen clipped against solder-mask openings",
                   "drill": "Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files"},
        "origin": "KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of "
                  "assembly/" + f"{name}_CPL-JLCPCB-<side>.csv",
        "creation_date": f"KiCad's export-time stamps set to {STAMP} (pcbgen.project.DATE, the board revision date) "
                         "so a rebuild of the same board writes the same bytes",
        "layers": layers,
        "drill_counts": {k: v["holes"] for k, v in drills.items()},
        "drills": drills,
        "outline_check": outline,
        "checks": chk, "checks_from": source, "drc": drc,
        "zip": zip_name,
    })
    problems_now = list(problems)
    man["problems"] = problems_now
    man["ready_files"] = not problems_now
    fab._write(out / "FABRICATION-README.txt", readme(man))
    contents = [la["file"] for la in layers] + [job_name] + sorted(drills) + ["drill-report.txt", "FABRICATION-README.txt"]
    man["files"] = {f: _sha(out / f) for f in contents}
    fab._write(out / "export-manifest.json", json.dumps(man, indent=1) + "\n")
    fab._zip(out / zip_name, [out / f for f in contents + ["export-manifest.json"]])
    return man


def _holes_line(spec: dict) -> str:
    groups = [f"{g['count']} x {g['diameter_mm']:.2f} mm {'vias' if g['function'] == 'ViaDrill' else 'component holes' if g['function'] == 'ComponentDrill' else g['function']}"
              for g in spec["by_diameter"]]
    return ", ".join(groups) if groups else "none"


# boards whose EPC2152s sit on solder-mask-defined pads: what to tell the board house (EPC's How2AppNote 008
# and AN009; the datasheet's p. 10 for the stencil)
MASK_DEFINED = {"NMR_AFE_Transceiver_Gradient": "U_HBA and U_HBB"}


def readme(man: dict) -> str:
    name, size = man["board"], man["board_size_mm"]
    L = [f"{man['title']} ({name}): PCB fabrication files", f"Exported with KiCad {man['kicad']} by pcbgen/fabrication.py.", "",
         f"Upload {man['zip']}; it holds every file named below.", "",
         f"Board: {size['width']:g} x {size['height']:g} mm (outline extent), {size['thickness']:g} mm thick, "
         f"{sum(la['function'].startswith('Copper') for la in man['layers'])} copper layers.", "",
         "Layer stack, TOP TO BOTTOM:"]
    w = max(len(la["file"]) for la in man["layers"]) if man["layers"] else 0
    for la in man["layers"]:
        extra = f" ({la['layer']}; zones: {', '.join(la['zones'])})" if la.get("zones") else (f" ({la['layer']})" if la.get("layer") else "")
        L.append(f"  {la['file']:<{w}}  {la['what']}{extra}")
    L += [f"  {name}-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).", ""]
    L += ["Drill files (Excellon):"]
    for f, spec in man["drills"].items():
        kind = "plated" if spec["plated"] else "unplated"
        L.append(f"  {f}: {spec['holes']} {kind} holes" + (f" ({_holes_line(spec)})" if spec["holes"] else ""))
    L += ["  drill-report.txt: KiCad's hole report.",
          "Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.", "",
          "Formats: " + man["format"]["gerber"] + ".",
          "         " + man["format"]["drill"] + ".",
          "Origin: " + man["origin"] + "; the Gerbers and drill files share it.",
          f"Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,",
          f"and all {man['outline_check']['board_vertices']} outline vertices are in the Edge.Cuts Gerber.",
          "Dates: " + man["creation_date"] + ".", ""]
    chk, drc = man["checks"], man["drc"]
    if chk is not None and not any(v for v in chk.values()):
        L.append(f"DRC passed on {man['checks_from']}: kicad-cli pcb drc --schematic-parity --severity-all with")
        L.append("zones refilled -- " + (f"{drc['errors']} errors, {drc['warnings']} warnings, {drc['unconnected']} unconnected, "
                                         f"{drc['parity']} schematic-parity issues" if drc else "0 violations")
                 + "; ERC and the schematic-layout check also 0.")
    else:
        L.append(f"DRC: {man['checks_from']}: {chk}")
    if name in MASK_DEFINED:
        L += [f"Put in the order notes: the pads of {MASK_DEFINED[name]} are SOLDER-MASK DEFINED, on purpose (the copper is",
              "0.0375 mm larger than the mask opening all round).  Do not enlarge their mask openings.  ENIG finish, not HASL;",
              "solder mask 25 um thick at most; vias beside these chips tented; stencil 0.1 mm, laser cut.", ""]
    L += ["The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.",
          "This package is bare-PCB fabrication data; the assembly files are in ../assembly/.", ""]
    if man["problems"]:
        L += ["PROBLEMS: these files are NOT ready to upload:"] + [f"  - {p}" for p in man["problems"]] + [""]
    L += [f"Board file sha256 (line endings normalised): {man['board_sha256']}",
          "export-manifest.json holds each file's sha256.", ""]
    return "\r\n".join(L)


def main(argv: list[str]) -> int:
    which = [PROJECTS[a] for a in argv] if argv else list(PROJECTS.values())
    status = 0
    for name in which:
        man = export_fabrication(ROOT / "kicad" / name, name)
        print(summary(man))
        for p in man["problems"]:
            print(f"   PROBLEM {p}")
        status |= bool(man["problems"])
    return status


def summary(man: dict) -> str:
    if "layers" not in man:
        return f"{man['board']}: no fabrication files"
    s = man["board_size_mm"]
    return (f"{man['board']}: {len(man['layers'])} Gerbers, " + ", ".join(f"{k} {v}" for k, v in man["drill_counts"].items())
            + f" holes, {s['width']:g} x {s['height']:g} mm -> {man['zip']}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
