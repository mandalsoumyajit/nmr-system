"""tools/check_gate.py: the committed boards pass on any system, and a changed board still does not."""
import pathlib
import shutil
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import check_gate  # noqa: E402
from pcbgen import gate  # noqa: E402


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """The three projects' boards, schematics, settings and records, to change."""
    for p in gate.PROJECTS:
        (tmp_path / "kicad" / p).mkdir(parents=True)
        for f in [*gate.output_files(p), gate.project_file(p), ROOT / "kicad" / p / f"{p}.gate.json"]:
            shutil.copy(f, tmp_path / f.relative_to(ROOT))
    sources = gate._digest(gate.source_files())
    digest = gate._digest
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "source_files", lambda: [])
    monkeypatch.setattr(gate, "_digest", lambda paths: digest(paths) if paths else sources)
    return tmp_path / "kicad"


def test_the_committed_boards_pass():
    assert check_gate.problems() == []
    assert gate.PROJECTS == ("NMR_Probe_Main", "NMR_Probe_Aux_Top", "NMR_AFE_Transceiver_Gradient")


def test_a_changed_file_is_refused(copy):
    assert check_gate.problems() == []
    for p in gate.PROJECTS:
        for f in gate.output_files(p):
            was = f.read_bytes()
            f.write_bytes(was + b" ")
            assert [b.split(":")[0] for b in check_gate.problems()] == [p], f.name
            f.write_bytes(was)


def test_a_renamed_or_missing_sheet_is_refused(copy):
    sheet = copy / "NMR_Probe_Aux_Top" / "aux_top_gradient_coil.kicad_sch"
    sheet.rename(sheet.with_name("Aux_top_gradient_coil.kicad_sch"))
    assert len(check_gate.problems()) == 1
    sheet.with_name("Aux_top_gradient_coil.kicad_sch").unlink()
    assert len(check_gate.problems()) == 1
