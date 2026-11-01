"""The design database is clean, and its check catches what it exists to catch."""

import json
import shutil

from designdb import db


def test_tree_is_clean():
    assert db.check() == []


def copy_cell(tmp_path, lib="nmr_v1", cell="kicad_libraries"):
    for sub in ("design", "design_store"):
        src = db.ROOT / sub / lib / cell
        shutil.copytree(src, tmp_path / sub / lib / cell)
    shutil.copy(db.ROOT / "design" / lib / "lib.json", tmp_path / "design" / lib / "lib.json")
    return tmp_path


def test_copy_is_clean(tmp_path):
    assert db.check(copy_cell(tmp_path)) == []


def test_a_changed_byte_is_refused(tmp_path):
    root = copy_cell(tmp_path)
    f = next(p for p in (root / "design_store").rglob("*") if p.is_file())
    data = bytearray(f.read_bytes())
    data[len(data) // 2] ^= 0x01                      # same size, one bit
    f.write_bytes(bytes(data))
    assert any("does not match its md5" in b for b in db.check(root))


def test_an_unqualified_or_dangling_bom_is_refused(tmp_path):
    root = copy_cell(tmp_path)
    rec = root / "design" / "nmr_v1" / "kicad_libraries" / "cell.json"
    blob = json.loads(rec.read_text())
    blob["bom"] = ["board_generator", "nmr_v1/nothing_here"]
    rec.write_text(json.dumps(blob))
    bad = db.check(root)
    assert any("not a fully qualified" in b for b in bad)
    assert any("does not resolve" in b for b in bad)


def test_an_unbound_view_type_is_refused(tmp_path):
    root = copy_cell(tmp_path)
    rec = root / "design" / "nmr_v1" / "kicad_libraries" / "cell.json"
    blob = json.loads(rec.read_text())
    blob["bound"] = {}
    rec.write_text(json.dumps(blob))
    assert any("none bound" in b for b in db.check(root))


def test_carried_over_firmware_is_one_design():
    """v2's firmware is v1's: the same files with the same md5, which is a fact the records state."""
    a, b = db.read_cell("nmr_v1", "firmware"), db.read_cell("nmr_v2", "firmware")
    for v in ("firmware", "tools", "checks"):
        fa = sorted((f["origin"], f["md5"]) for f in a["views"][v]["files"])
        fb = sorted((f["origin"], f["md5"]) for f in b["views"][v]["files"])
        assert fa == fb
