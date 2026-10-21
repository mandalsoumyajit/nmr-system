"""The fabrication export (pcbgen/fabrication.py): every layer is there, the drill files hold the
board's holes, the Gerbers and drill files are in the assembly CPL's frame, and the ZIP holds
what the README names."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import pathlib
import re
import zipfile
from collections import Counter

import pytest

from pcbgen import fab, fabrication

ROOT = pathlib.Path(__file__).resolve().parent.parent
BOARDS = list(fab.PROJECTS.values())
HAVE_CLI = fab.KICAD_CLI.exists()
needs_cli = pytest.mark.skipif(not HAVE_CLI, reason="kicad-cli not installed")
FUNCTIONS = ["SolderPaste,Top", "Legend,Top", "SolderMask,Top", "Copper,L1,Top", "Copper,L2,Inr", "Copper,L3,Inr",
             "Copper,L4,Bot", "SolderMask,Bot", "Legend,Bot", "SolderPaste,Bot", "Profile"]


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    """Each board exported once into a scratch directory: {name: (manifest, dir)}."""
    if not HAVE_CLI:
        pytest.skip("kicad-cli not installed")
    base = tmp_path_factory.mktemp("fabrication")
    return {n: (fabrication.export_fabrication(ROOT / "kicad" / n, n, out_dir=base / n), base / n) for n in BOARDS}


def pcb(name: str) -> pathlib.Path:
    return ROOT / "kicad" / name / f"{name}.kicad_pcb"


@needs_cli
@pytest.mark.parametrize("name", BOARDS)
def test_every_layer_file_is_there_as_gerber_x2_metric_4_6(name, exported):
    man, out = exported[name]
    assert man["problems"] == [] and man["ready_files"]
    assert [la["function"] for la in man["layers"]] == FUNCTIONS          # top to bottom, outline last
    for la in man["layers"]:
        text = (out / la["file"]).read_text(encoding="ascii")
        # X2 attributes (the job file spells three functions its own way)
        x2 = {"SolderPaste": "Paste", "SolderMask": "Soldermask", "Profile": "Profile,NP"}
        head, _, side = la["function"].partition(",")
        assert f"%TF.FileFunction,{x2.get(head, head)}{',' + side if side else ''}*%" in text
        assert "%FSLAX46Y46*%" in text and "%MOMM*%" in text               # 4.6, absolute, mm
        assert "%TF.SameCoordinates,Original*%" in text                   # not the drill/place origin
        assert text.rstrip().endswith("M02*")
    job = json.loads((out / f"{name}-job.gbrjob").read_text(encoding="utf-8"))
    assert sorted(a["Path"] for a in job["FilesAttributes"]) == sorted(la["file"] for la in man["layers"])
    for drl in (f"{name}-PTH.drl", f"{name}-NPTH.drl"):
        head = (out / drl).read_text(encoding="ascii")
        assert "METRIC" in head and "absolute / metric / decimal" in head


@needs_cli
@pytest.mark.parametrize("name", BOARDS)
def test_drill_counts_are_the_boards_holes(name, exported):
    man, out = exported[name]
    text = pcb(name).read_text(encoding="utf-8")
    # counted straight from the board text, independently of fabrication.board_holes
    plated = len(re.findall(r"^\t\(via\b", text, re.M)) + len(re.findall(r'\(pad "[^"]*" thru_hole\b', text))
    unplated = len(re.findall(r'\(pad "[^"]*" np_thru_hole\b', text))
    pth = fabrication.read_excellon((out / f"{name}-PTH.drl").read_text(encoding="ascii"))
    npth = fabrication.read_excellon((out / f"{name}-NPTH.drl").read_text(encoding="ascii"))
    assert (len(pth), len(npth)) == (plated, unplated)
    assert man["drill_counts"] == {f"{name}-PTH.drl": plated, f"{name}-NPTH.drl": unplated}
    holes = fabrication.board_holes(pcb(name))
    for hits, want in ((pth, True), (npth, False)):
        assert Counter(round(h["d"], 3) for h in hits) == Counter(round(h["d"], 3) for h in holes if h["plated"] == want)
    # KiCad's own hole report agrees
    report = (out / "drill-report.txt").read_text(encoding="ascii")
    assert f"Total plated holes count {plated}" in report and f"Total unplated holes count {unplated}" in report


def _smd_pad_centres(fp: list) -> list[tuple[float, float]]:
    at = fab._items(fp, "at")[0]
    fx, fy, fa = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
    c, s = math.cos(math.radians(fa)), math.sin(math.radians(fa))
    out = []
    for pad in fab._items(fp, "pad"):
        if pad[2] == "smd" and pad[3] != "custom":
            p = fab._items(pad, "at")[0]
            px, py = float(p[1]), float(p[2])
            out.append((fx + px * c + py * s, -(fy - px * s + py * c)))
    return out


@needs_cli
@pytest.mark.parametrize("name", BOARDS)
def test_gerbers_and_drills_are_in_the_cpl_frame(name, exported):
    man, out = exported[name]
    rows = []                                              # the per-side CPLs: every SMD part once
    for side in ("top", "bottom"):
        cpl = ROOT / "kicad" / name / "assembly" / f"{name}_CPL-JLCPCB-{side}.csv"
        rows += list(csv.DictReader(io.StringIO(cpl.read_text(encoding="utf-8")))) if cpl.exists() else []
    tree = fab.sexp(pcb(name).read_text(encoding="utf-8"))
    fps = {{p[1]: p[2] for p in fab._items(f, "property")}.get("Reference"): f for f in fab._items(tree, "footprint")}
    copper = {side: set(fabrication.read_gerber_points((out / f"{name}-{cu}.{ext}").read_text(encoding="ascii")))
              for side, cu, ext in (("Top", "F_Cu", "gtl"), ("Bottom", "B_Cu", "gbl"))}
    edge = fabrication.read_gerber_points((out / f"{name}-Edge_Cuts.gm1").read_text(encoding="ascii"))
    xs, ys = [p[0] for p in edge], [p[1] for p in edge]
    flashed = 0
    for r in rows:
        x, y = float(r["Mid X"].removesuffix("mm")), float(r["Mid Y"].removesuffix("mm"))
        assert min(xs) < x < max(xs) and min(ys) < y < max(ys), r["Designator"]      # on the board
        pads = _smd_pad_centres(fps[r["Designator"]])
        # the CPL gives the footprint origin; its SMD pads are flashed in the same frame
        hit = [p for p in pads if any(abs(p[0] - q[0]) < 1e-3 and abs(p[1] - q[1]) < 1e-3 for q in copper[r["Layer"]])]
        flashed += bool(hit)
    assert flashed == len(rows)
    assert rows or not any(f.listed and f.smd for f in fab.board_footprints(pcb(name)))
    # every via and pad hole of the board, at (x, -y), in the drill files
    hits = [h for f in (f"{name}-PTH.drl", f"{name}-NPTH.drl")
            for h in fabrication.read_excellon((out / f).read_text(encoding="ascii"))]
    for h in fabrication.board_holes(pcb(name)):
        assert any(abs(h["x"] - g["x"]) < 1e-3 and abs(-h["y"] - g["y"]) < 1e-3 for g in hits), h
    assert man["outline_check"]["found"] == man["outline_check"]["board_vertices"] > 0
    assert "NOT the drill/place file origin" in man["origin"]


@needs_cli
@pytest.mark.parametrize("name", BOARDS)
def test_the_zip_holds_what_the_readme_names(name, exported):
    man, out = exported[name]
    readme = (out / "FABRICATION-README.txt").read_text(encoding="ascii")
    named = {n.rstrip(":.") for n in re.findall(rf"\b{re.escape(name)}-[\w.]+", readme)}
    named |= {f for f in ("drill-report.txt", "export-manifest.json") if f in readme}
    with zipfile.ZipFile(out / man["zip"]) as z:
        names = set(z.namelist())
        assert names == named | {"FABRICATION-README.txt"}
        for f in names:
            assert z.getinfo(f).date_time == (2026, 1, 1, 0, 0, 0)
            assert z.read(f) == (out / f).read_bytes()
    assert man["zip"] in readme
    files = json.loads((out / "export-manifest.json").read_text(encoding="utf-8"))["files"]
    assert set(files) == names - {"export-manifest.json"}
    assert all(hashlib.sha256((out / f).read_bytes()).hexdigest() == h for f, h in files.items())
    size = man["board_size_mm"]
    assert f"{size['width']:g} x {size['height']:g} mm" in readme
    assert "DRC passed" in readme and "TOP TO BOTTOM" in readme
    assert readme.isascii()


@needs_cli
def test_export_is_byte_stable(tmp_path):
    name = "NMR_Probe_Aux_Top"
    for d in ("a", "b"):
        fabrication.export_fabrication(ROOT / "kicad" / name, name, out_dir=tmp_path / d)
    files = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert files == sorted(p.name for p in (tmp_path / "b").iterdir())
    for f in files:
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f
    assert b"CreationDate,2026" in (tmp_path / "a" / f"{name}-F_Cu.gtl").read_bytes()


@pytest.mark.parametrize("name", BOARDS)
def test_the_committed_package_is_of_the_committed_board(name):
    """The package in the repository was made from the board in the repository (no kicad-cli)."""
    out = ROOT / "kicad" / name / "fabrication"
    man = json.loads((out / "export-manifest.json").read_text(encoding="utf-8"))
    assert man["board_sha256"] == hashlib.sha256(pcb(name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert man["problems"] == [] and man["ready_files"]
    for f, h in man["files"].items():
        assert hashlib.sha256((out / f).read_bytes()).hexdigest() == h, f
    with zipfile.ZipFile(out / man["zip"]) as z:
        assert z.read("export-manifest.json") == (out / "export-manifest.json").read_bytes()


def test_read_excellon_tools_functions_and_slots():
    text = "\n".join(["M48", "METRIC", "; #@! TA.AperFunction,Plated,PTH,ViaDrill", "T1C0.300",
                      "; #@! TA.AperFunction,Plated,PTH,ComponentDrill", "T2C1.000", "%", "G90", "G05",
                      "T1", "X1.5Y-2.25", "X3Y-4", "T2", "X10.0Y-20.0G85X12.0Y-20.0", "M30"])
    hits = fabrication.read_excellon(text)
    assert [(h["tool"], h["d"], h["x"], h["y"], h["slot"]) for h in hits] == [
        (1, 0.3, 1.5, -2.25, False), (1, 0.3, 3.0, -4.0, False), (2, 1.0, 10.0, -20.0, True)]
    assert hits[0]["function"].endswith("ViaDrill") and hits[2]["function"].endswith("ComponentDrill")


def test_restamp_sets_every_export_time_to_the_revision_date(tmp_path):
    f = tmp_path / "x.gtl"
    f.write_bytes(b"%TF.CreationDate,2026-10-20T12:42:08-04:00*%\r\n"
                  b"G04 Created by KiCad (PCBNEW 10.0.6) date 2026-10-20 12:42:08*\r\n")
    assert fabrication._restamp(f) == 2
    t = f.read_bytes()
    assert b"12:42" not in t and fabrication.DATE.encode() in t and t.count(b"\r\n") == 2


def test_without_kicad_cli_it_says_why(tmp_path):
    name = "NMR_Probe_Main"
    man = fabrication.export_fabrication(ROOT / "kicad" / name, name, kicad_cli=tmp_path / "no.exe", out_dir=tmp_path)
    assert any("kicad-cli" in p for p in man["problems"]) and not man["ready_files"]
    assert not list(tmp_path.glob("*.gtl"))


@needs_cli
def test_failed_build_checks_are_a_problem(tmp_path):
    name = "NMR_Probe_Aux_Top"
    man = fabrication.export_fabrication(ROOT / "kicad" / name, name, checks={"drc_errors": 1}, out_dir=tmp_path)
    assert any("did not pass" in p for p in man["problems"])
    assert "NOT ready" in (tmp_path / "FABRICATION-README.txt").read_text(encoding="ascii")
