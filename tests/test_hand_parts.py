"""The list of parts JLCPCB will not populate (tools/hand_parts.py) holds exactly those parts."""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import hand_parts  # noqa: E402
from pcbgen import fab  # noqa: E402


def test_the_list_is_every_part_jlcpcb_does_not_place_and_nothing_else():
    order = json.loads(hand_parts.SOURCING.read_text(encoding="utf-8"))["order"]
    parts = fab.load_catalog()
    want, placed = set(), set()
    for key, name in fab.PROJECTS.items():
        for f in fab.board_footprints(ROOT / "kicad" / name / f"{name}.kicad_pcb"):
            if not f.listed:
                continue
            p = fab.match(parts, f)[0]
            ref = f"{hand_parts.BOARD_NAMES[key]}:{f.ref}"
            if p.mpn in order["consigned"] or (f.smd and f.side in order["jlcpcb_sides"] and p.lcsc):
                placed.add(ref)
            else:
                want.add(ref)
    got = set()
    for r in hand_parts.collect():
        for chunk in r["Board: refs"].split("; "):
            board, refs = chunk.split(": ")
            got |= {f"{board}:{x}" for x in refs.split(",")}
        assert r["Qty"] == len(r["Board: refs"].replace("; ", ",").split(",")) and r["Order qty"] >= r["Qty"]
    assert got == want and not (got & placed)
    assert not any(ref.endswith(("U_HBA", "U_HBB")) for ref in got)          # the consigned EPC2152s
    assert {"AFE:L_BIAS", "probe main:C1", "probe main:L1", "AFE:R_QG1"} <= got


def test_every_line_has_a_source():
    for r in hand_parts.collect():
        assert not r["Evidence"].startswith("no sourcing entry"), r["Part"]
        assert r["Digi-Key PN"] or r["Mouser PN"] or "Coilcraft" in r["Evidence"], r["Part"]
