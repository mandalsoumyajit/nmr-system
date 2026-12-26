"""Every printed part's walls have been measured, as the file now is, and are thick enough (tools/wall_check.py --all)."""
import json

from tools import wall_check as w

RECORD = json.loads(w.RECORD.read_text(encoding="utf-8"))


def faults(record, parts):
    """What stops the parts from being ordered: not scanned, changed since the scan, or thin."""
    out = []
    for path in parts:
        k = w.name(path)
        r = record.get(k)
        if r is None:
            out.append((k, "not scanned"))
        elif r["sha256"] != w.digest(path):
            out.append((k, "changed since its scan"))
        elif r["limit_mm"] < w.ALLOWED.get(k, (w.MIN_WALL, ""))[0]:
            out.append((k, "scanned with too low a limit"))
        elif r["thin_spots"]:
            out.append((k, "thin"))
    return out


def test_every_printed_part_has_passed():
    """Run tools/wall_check.py --all after building a part; a part that fails must be fixed, or named as not ready."""
    assert len(w.parts()) >= 21
    assert faults(RECORD, w.parts()) == [(k, "thin") for k in sorted(w.NOT_READY)]


def test_it_catches_a_new_part_a_changed_one_and_a_thin_one():
    part = next(p for p in w.parts() if p.name == "v15_holder.stl")
    k = w.name(part)
    assert faults(RECORD, [part]) == []
    assert faults({}, [part]) == [(k, "not scanned")]
    assert faults({k: {**RECORD[k], "sha256": "0"}}, [part]) == [(k, "changed since its scan")]
    assert faults({k: {**RECORD[k], "limit_mm": 0.8}}, [part]) == [(k, "scanned with too low a limit")]
    assert faults({k: {**RECORD[k], "thin_spots": [{"min_mm": 0.8}]}}, [part]) == [(k, "thin")]


def test_the_limit_is_above_the_print_shops():
    """JLC3DP flagged v1.5's holder for walls drawn at exactly its 0.8 mm limit."""
    assert w.MIN_WALL >= 0.9
