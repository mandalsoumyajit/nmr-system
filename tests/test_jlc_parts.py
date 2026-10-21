"""The LCSC part choices (tools/jlc_parts.py) and their use in the JLCPCB BOM (pcbgen/fab.py),
offline: no request to JLCPCB."""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import jlc_parts as jp  # noqa: E402
from pcbgen import fab  # noqa: E402

OHM = "Ω"


def test_the_comment_carries_no_ohm_sign_and_names_the_chosen_part():
    p = fab.Part(f"470k{OHM} 1% 0805", "R_0805_2012Metric", ["470k"])
    assert fab.jlc_comment(p) == "470k 1% 0805"                       # JLCPCB's search finds nothing with the sign
    assert fab.jlc_comment(fab.Part(f"4.99{OHM} 1% 0805", "R", [])) == "4.99R 1% 0805"
    assert fab.jlc_comment(fab.Part(f"50m{OHM} 1% 1W 2512", "R", [])) == "50mR 1% 1W 2512"
    p.choice = {"mpn": "0805W8F4703T5E"}
    assert fab.jlc_comment(p) == "0805W8F4703T5E"


def test_choices_fill_the_lcsc_column_unless_the_catalog_names_one(tmp_path):
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps({"parts": [
        {"comment": "a", "footprint": "SOT-23", "values": ["X"]},
        {"comment": "b", "footprint": "SOT-23", "values": ["Y"], "lcsc": "C1"},
        {"comment": "c", "footprint": "SOT-23", "values": ["Z"]}]}))
    ch = tmp_path / "ch.json"
    ch.write_text(json.dumps({
        "SOT-23|X": {"status": "auto", "choice": {"lcsc": "C10", "mpn": "M10"}},
        "SOT-23|Y": {"status": "auto", "choice": {"lcsc": "C20", "mpn": "M20"}},
        "SOT-23|Z": {"status": "manual", "candidates": [{"lcsc": "C30"}]}}))
    a, b, c = fab.load_catalog(cat, ch)
    assert (a.lcsc, b.lcsc, c.lcsc) == ("C10", "C1", "")                # a manual one is not used
    assert a.choice["mpn"] == "M10"


def test_a_part_in_the_wrong_package_is_refused():
    assert jp.package_ok("SOIC-8_3.9x4.9mm_P1.27mm", "SOT-23-6") is False      # TLV3501AIDBVR for TLV3501AID
    assert jp.package_ok("SOIC-8_3.9x4.9mm_P1.27mm", "SOP-8") is True
    assert jp.package_ok("SOIC-8-1EP_3.9x4.9mm_P1.27mm", "SOIC-8-EP") is True
    assert jp.package_ok("SOIC-8-1EP_3.9x4.9mm_P1.27mm", "SOIC-8") is False    # the pad underneath matters
    assert jp.package_ok("SSOP-8_2.95x2.8mm_P0.65mm", "MSOP-8") is True        # TI's DCT, as JLCPCB lists it
    assert jp.package_ok("Coilcraft_PWB", "anything") is None


def test_the_part_number_core_allows_packaging_suffixes():
    assert jp._core_re("ADGS5412BCPZ").search("ADGS5412BCPZ-RL7")
    assert jp._core_re("LT3042EDD#PBF").search("LT3042EDD#TRPBF")
    assert not jp._core_re("AO3400A").search("AO3401A")


def test_uniroyal_codes():
    assert jp.uniroyal_code(402, "0805") == "0805W8F4020T5E"
    assert jp.uniroyal_code(49.9, "0805") == "0805W8F499JT5E"
    assert jp.uniroyal_code(4.99, "0805") == "0805W8F499KT5E"
    assert jp.uniroyal_code(470e3, "0805") == "0805W8F4703T5E"
    assert jp.uniroyal_code(1e3, "0603") is None


def test_passive_filters():
    r = jp.resistor(f"4.99{OHM} 1% 0805")
    ok = {"componentSpecificationEn": "0805", "componentBrandEn": "FOJAN",
          "describe": f"125mW 150V 4.99{OHM} Thick Film Resistor ±1% 0805 Chip Resistor"}
    assert jp._ok_passive(r, ok)
    assert not jp._ok_passive(r, dict(ok, describe=ok["describe"].replace(f"4.99{OHM}", f"4.99k{OHM}")))   # 4.99k
    assert not jp._ok_passive(r, dict(ok, describe=ok["describe"].replace("±1%", "±5%")))
    c = jp.capacitor("100nF 50V X7R 10% 0805")
    cap = {"componentSpecificationEn": "0805", "componentBrandEn": "YAGEO",
           "describe": "100nF 50V X7R ±10% 0805 Multilayer Ceramic Capacitors"}
    assert jp._ok_passive(c, cap)
    assert not jp._ok_passive(c, dict(cap, describe=cap["describe"].replace("50V", "25V")))
    assert not jp._ok_passive(c, dict(cap, describe=cap["describe"].replace("X7R", "X5R")))
    assert not jp._ok_passive(c, dict(cap, componentBrandEn="JLCPCB Assembly"))


def test_the_committed_choices_name_the_footprints_packages():
    """Every automatic choice in lcsc_choices.json has a package of its footprint's family."""
    ch = json.loads((ROOT / "kicad" / "lcsc_choices.json").read_text(encoding="utf-8"))
    for k, r in ch.items():
        if r["status"] == "auto":
            assert jp.package_ok(r["footprint"], r["choice"]["package"]) is not False, (k, r["choice"])
