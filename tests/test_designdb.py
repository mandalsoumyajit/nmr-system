"""The design database is clean, and its check catches what it exists to catch."""

import json
import shutil

import pytest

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


def file_log(log):
    return db.file_cell("lib", "part", {"checks": {"type": "checks", "files": [(log, "check.py")],
                                                   "generated_dir": "check", "provenance": {}}})


@pytest.fixture
def filed_log(tmp_path, monkeypatch):
    """A cell whose one view holds a generated log, filed in a scratch tree; the log's work copy."""
    monkeypatch.setattr(db, "design_dir", lambda root=None: tmp_path / "design")
    monkeypatch.setattr(db, "store_dir", lambda root=None: tmp_path / "design_store")
    log = tmp_path / "temp" / "fit.log"
    log.parent.mkdir()
    log.write_bytes(b"3 checks passed\n")
    file_log(log)
    return log


def test_a_filed_log_outlives_its_temporary_copy(filed_log):
    before = db.read_cell("lib", "part")
    filed_log.unlink()
    assert file_log(filed_log) == before == db.read_cell("lib", "part")


def test_a_log_that_differs_from_the_filed_one_is_refused(filed_log):
    filed_log.write_bytes(b"2 checks passed\n")
    with pytest.raises(SystemExit, match="filed with other bytes"):
        file_log(filed_log)


def test_a_log_nothing_has_filed_must_exist(filed_log):
    with pytest.raises(SystemExit, match="not filed yet"):
        file_log(filed_log.with_name("new.log"))


def test_a_damaged_filed_log_does_not_stand_in(filed_log):
    filed_log.unlink()
    kept = db.store_dir() / "lib/part/checks/check/fit.log"
    kept.write_bytes(b"4 checks passed\n")
    with pytest.raises(SystemExit, match="does not match its md5"):
        file_log(filed_log)


V2_FIRMWARE_CHANGES = {"nmr_ad3/prep.py",   # v2's split-sequence timer (DigitalOut)
                       # 2026-12-23: the helper's build finds any Visual Studio; the tools default to v1's measured f0
                       "nmr_ad3/native/build.bat", "labs/probe_tuning.py", "labs/receiver_check.py",
                       # 2026-12-24: T1 on real spins, the room thermometer
                       "nmr_ad3/cpmg.py", "nmr_ad3/mock.py", "pyproject.toml", "tests/test_prep.py",
                       # 2026-12-24: W1's gate closed at its true zero (cpmg.GATE_CLOSED)
                       "tests/test_cpmg.py",
                       # 2026-12-24: DIO12 holds W1 on through the 90 (hardware.W1_HOLD_DIO)
                       "nmr_ad3/hardware.py", "nmr_ad3/calib.py"}
V2_FIRMWARE_ADDS = {"tests/test_prep_v2.py", "nmr_ad3/thermometer.py", "tests/test_thermometer.py",
                    "tests/test_w1_hold.py"}


def test_carried_over_firmware_is_one_design():
    """v2's firmware is v1's but for what v2 changed: the bound views agree file for file, md5 for md5,
    except V2_FIRMWARE_CHANGES and test_prep_v2.py (added).  v1's cell is still bound to its first,
    bench-tested views, and v2 still holds them, unbound."""
    a, b = db.read_cell("nmr_v1", "firmware"), db.read_cell("nmr_v2", "firmware")
    assert a["bound"]["firmware"] == "firmware" and a["bound"]["checks"] == "checks"
    for t in ("firmware", "tools", "checks"):
        fa = dict((f["origin"], f["md5"]) for f in a["views"][a["bound"][t]]["files"])
        fb = dict((f["origin"], f["md5"]) for f in b["views"][b["bound"][t]]["files"])
        assert set(fb) - set(fa) == (V2_FIRMWARE_ADDS & set(fb)) and not set(fa) - set(fb)
        differ = {o for o in fa if fa[o] != fb[o]}
        assert differ == (V2_FIRMWARE_CHANGES & set(fa)), differ
        old = lambda c: sorted((f["origin"], f["md5"]) for f in c["views"][t]["files"])  # noqa: E731
        assert old(b) == old(a)                         # v2 still holds v1's first views, as filed
