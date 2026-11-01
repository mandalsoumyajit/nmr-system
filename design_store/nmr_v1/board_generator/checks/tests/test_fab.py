"""The assembly export (pcbgen/fab.py): every part on the three boards is in the catalog once, and
the JLCPCB BOM and CPL agree with each other, with the board and with KiCad's own position file."""

from __future__ import annotations

import csv
import io
import json
import pathlib
import zipfile

import pytest

from pcbgen import fab

ROOT = pathlib.Path(__file__).resolve().parent.parent
BOARDS = list(fab.PROJECTS.values())
HAVE_CLI = fab.KICAD_CLI.exists()


def rows(path: pathlib.Path) -> list[list[str]]:
    return list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))


def test_sexp_reads_strings_with_escapes_and_nesting():
    t = fab.sexp('(a "x \\"y\\"" (b 1 2) (c (d "e f")))')
    assert t == ["a", 'x "y"', ["b", "1", "2"], ["c", ["d", "e f"]]]


@pytest.mark.parametrize("name", BOARDS)
def test_every_listed_part_matches_exactly_one_catalog_part(name):
    parts = fab.load_catalog()
    fps = fab.board_footprints(ROOT / "kicad" / name / f"{name}.kicad_pcb")
    bad = [(f.ref, f.value, f.name, len(fab.match(parts, f))) for f in fps if f.listed and len(fab.match(parts, f)) != 1]
    assert not bad
    # nothing on a list is neither SMD nor through-hole, and the holes and coil turns are on none
    assert all(f.ref.startswith(("H", "L_G")) for f in fps if not f.listed)


def test_the_catalog_has_no_part_twice_and_no_unused_value():
    parts = fab.load_catalog()
    keys = [(p.footprint, v) for p in parts for v in p.values]
    assert len(keys) == len(set(keys))
    on_boards = {(f.name, f.value) for n in BOARDS for f in fab.board_footprints(ROOT / "kicad" / n / f"{n}.kicad_pcb") if f.listed}
    assert set(keys) == on_boards                          # a stale entry would hide a renamed value
    assert all(p.comment for p in parts)


@pytest.mark.skipif(not HAVE_CLI, reason="kicad-cli not installed")
@pytest.mark.parametrize("name", BOARDS)
def test_export_writes_consistent_jlcpcb_files(name, tmp_path):
    rec = fab.export_assembly(ROOT / "kicad" / name, name, out_dir=tmp_path)
    assert rec["problems"] == [] and rec["ready_files"]
    fps = {f.ref: f for f in fab.board_footprints(ROOT / "kicad" / name / f"{name}.kicad_pcb")}
    smd = {r for r, f in fps.items() if f.listed and f.smd}
    if not smd:
        assert not list(tmp_path.glob(f"{name}_CPL-JLCPCB*.csv")) and (tmp_path / f"{name}_BOM-full.csv").exists()
        return
    by_side = {"top": {r for r in smd if fps[r].side == "Top"}, "bottom": {r for r in smd if fps[r].side == "Bottom"}}
    by_side["both"] = smd if by_side["top"] and by_side["bottom"] else set()
    for tag, want in by_side.items():
        if not want:                                       # a side with no SMD parts gets no files
            assert not (tmp_path / f"{name}_CPL-JLCPCB-{tag}.csv").exists()
            continue
        bom, cpl = rows(tmp_path / f"{name}_BOM-JLCPCB-{tag}.csv"), rows(tmp_path / f"{name}_CPL-JLCPCB-{tag}.csv")
        assert bom[0] == ["Comment", "Designator", "Footprint", "JLCPCB Part #\uff08optional\uff09"]
        assert cpl[0] == ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]
        bom_refs = [r for row in bom[1:] for r in row[1].split(",")]
        assert sorted(bom_refs) == sorted(r[0] for r in cpl[1:]) == sorted(want)
        for ref, x, y, layer, rot in cpl[1:]:
            f = fps[ref]
            assert x.endswith("mm") and y.endswith("mm")
            assert float(x[:-2]) == pytest.approx(f.x, abs=1e-6) and float(y[:-2]) == pytest.approx(-f.y, abs=1e-6)
            assert layer == f.side and 0 <= float(rot) < 360
            assert float(rot) == pytest.approx(f.angle % 360, abs=1e-3)      # KiCad stores what its pos file gives
        with zipfile.ZipFile(tmp_path / f"{name}_JLCPCB_Assembly-{tag}.zip") as z:
            assert sorted(z.namelist()) == sorted([f"{name}_BOM-JLCPCB-{tag}.csv", f"{name}_CPL-JLCPCB-{tag}.csv",
                                                   "ASSEMBLY-README.txt"])
    full = rows(tmp_path / f"{name}_BOM-full.csv")
    assert sum(int(r[1]) for r in full[1:]) == sum(f.listed for f in fps.values())
    rec2 = json.loads((tmp_path / "assembly-validation.json").read_text(encoding="utf-8"))
    assert rec2["counts"]["smt_total"] == len(smd) and rec2["native_cross_check"]["compared"] == len(smd)


@pytest.mark.skipif(not HAVE_CLI, reason="kicad-cli not installed")
def test_export_is_byte_stable(tmp_path):
    name = "NMR_Probe_Main"
    a, b = tmp_path / "a", tmp_path / "b"
    fab.export_assembly(ROOT / "kicad" / name, name, out_dir=a)
    fab.export_assembly(ROOT / "kicad" / name, name, out_dir=b)
    for f in a.iterdir():
        assert f.read_bytes() == (b / f.name).read_bytes(), f.name


@pytest.mark.skipif(not HAVE_CLI, reason="kicad-cli not installed")
def test_a_part_missing_from_the_catalog_or_matched_twice_is_a_problem(tmp_path):
    raw = json.loads(fab.CATALOG.read_text(encoding="utf-8"))
    gone = [p for p in raw["parts"] if "BAS16J" not in p["values"]]
    dup = raw["parts"] + [{"comment": "again", "footprint": "SOT-89-3", "values": ["GALI-74+_MMIC"]}]
    name = "NMR_AFE_Transceiver_Gradient"
    for tag, parts, needle in (("missing", gone, "no catalog part"), ("twice", dup, "2 catalog parts")):
        cat = tmp_path / f"cat_{tag}.json"
        cat.write_text(json.dumps({"parts": parts}), encoding="utf-8")
        rec = fab.export_assembly(ROOT / "kicad" / name, name, catalog=cat, out_dir=tmp_path / tag)
        assert any(needle in m for m in rec["problems"]) and not rec["ready_files"]
        assert "NOT ready" in (tmp_path / tag / "ASSEMBLY-README.txt").read_text(encoding="utf-8")


def test_without_kicad_cli_there_is_no_cpl_and_it_says_why(tmp_path):
    name = "NMR_Probe_Main"
    rec = fab.export_assembly(ROOT / "kicad" / name, name, kicad_cli=tmp_path / "no-kicad-cli.exe", out_dir=tmp_path)
    assert any("kicad-cli" in m for m in rec["problems"])
    assert not list(tmp_path.glob(f"{name}_CPL-JLCPCB*.csv")) and (tmp_path / f"{name}_BOM-full.csv").exists()


def test_failed_build_checks_block_the_files(tmp_path):
    name = "NMR_Probe_Aux_Top"
    rec = fab.export_assembly(ROOT / "kicad" / name, name, checks={"drc_errors": 2, "erc_errors": 0}, out_dir=tmp_path)
    assert any("did not pass" in m for m in rec["problems"])
