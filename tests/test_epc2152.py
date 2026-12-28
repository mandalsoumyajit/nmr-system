"""The gradient bridge's EPC2152s: the land pattern was a mirror image until AFE rev 4.4 and v2's 2026-12-27
build (12 V on the chips' ground pins), so the built boards are read back against the datasheet's top view."""
import math
import pathlib
import re
import sys
from dataclasses import replace

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from base.geometry import _blocks  # noqa: E402
from pcbgen import custom_parts, fpgen  # noqa: E402

# datasheet Rev. 2, p. 2, Figure 2 (transparent top view): row from the top, column from the left, function
FIGURE_2 = {"1": (0, 0, "VBOOT"), "5": (0, 1, "VIN"), "9": (0, 2, "VIN"), "2": (1, 0, "VDD"), "6": (1, 1, "SW"), "10": (1, 2, "SW"),
            "3": (2, 0, "HSIN"), "7": (2, 1, "SW"), "11": (2, 2, "SW"), "4": (3, 0, "LSIN"), "8": (3, 1, "GND"), "12": (3, 2, "GND")}
X, OPENING = (-1.650, -0.445, 1.185), ((0.320, 0.320), (1.250, 0.320), (1.250, 0.320))      # mm, pp. 9 and 10
AFES = {"NMR_AFE_Transceiver_Gradient": 2, "NMR_v2_AFE": 6}
# the parts JLCPCB does not place on v1's boards and that need pad to show: how much of it (mm)
HAND = {"NMR_AFE_Transceiver_Gradient": (0.55, "L_BIAS R_QG1 R_QG2 C_INV_DEC C_OR_DEC C_VIN_A C_VIN_B T_TX_ISO T_RX_ISO"),
        "NMR_Probe_Main": (0.55, "C_TRIM L1 T_RX C3 C4 C6 C7 R_BLEED_P R_BLEED_N FB1 FB2 FB3 FB4")}


def _nums(key, text):
    return [float(v) for v in re.search(rf"\({key} ([^)]+)\)", text).group(1).split()]


def footprints(board):
    text = (ROOT / "kicad" / board / f"{board}.kicad_pcb").read_text(encoding="utf-8")
    return {re.search(r'"Reference" "([^"]+)"', b).group(1): b for b in _blocks(text, "footprint ")}


def pads(block):
    return [(re.match(r'\(pad "([^"]*)"', p).group(1), p) for p in _blocks(block, "pad ")]


def check_pads(block):
    seen = {}
    for num, p in pads(block):
        row, col, _ = FIGURE_2[num]
        x, y = _nums("at", p)[:2]
        assert (x, y) == pytest.approx((X[col], (row - 1.5) * 0.640), abs=1e-3), num
        w, h = _nums("size", p)
        margin = _nums("solder_mask_margin", p)[0]
        assert margin == _nums("solder_paste_margin", p)[0] < -0.03          # the copper is larger than the opening
        assert (w + 2 * margin, h + 2 * margin) == pytest.approx(OPENING[col], abs=1e-3), num
        seen[num] = p
    assert set(seen) == set(FIGURE_2)
    return seen


def test_the_library_footprint_is_figure_2():
    check_pads((ROOT / "kicad/libraries/NMR_Custom.pretty/EPC2152.kicad_mod").read_text(encoding="utf-8"))


@pytest.mark.parametrize("board", AFES)
def test_every_bridge_chip_has_its_supply_and_ground_on_the_right_pins(board):
    chips = {r: b for r, b in footprints(board).items() if r.startswith("U_HB")}
    assert len(chips) == AFES[board]
    for ref, b in chips.items():
        assert '(layer "F.Cu")' in b.split("(property", 1)[0], ref          # on the bottom it would be mirrored
        net = {n: re.search(r'\(net "([^"]*)"\)', p).group(1).split("/")[-1] for n, p in check_pads(b).items()}
        for n, (_, _, what) in FIGURE_2.items():
            want = {"VIN": r"\+12V_GRAD|\+12V_G\w*", "GND": r"GND_\w+", "VDD": r"\+12V_G\w*", "SW": r".*SW.*",
                    "VBOOT": r".*BOOT.*|.*BT.*", "HSIN": r"(?!GND|\+).*", "LSIN": r"(?!GND|\+).*"}[what]
            assert re.fullmatch(want, net[n]), (ref, n, what, net[n])


def test_a_part_with_a_pin_1_must_say_which_drawing_is_its_top_view(tmp_path):
    fp = replace(custom_parts.epc2152(), top_view="")
    with pytest.raises(ValueError, match="top"):
        fpgen.write_footprint(fp, tmp_path, tmp_path, "x")


@pytest.mark.parametrize("board", HAND)
def test_hand_soldered_pads_reach_past_the_part(board):
    least, refs = HAND[board]
    fps = footprints(board)
    for ref in refs.split():
        body = [(abs(float(x)), abs(float(y))) for kind in ("fp_line\n", "fp_rect\n", "fp_poly\n") for g in _blocks(fps[ref], kind)
                if '.Fab")' in g for x, y in re.findall(r"\((?:start|end|xy) ([\d.-]+) ([\d.-]+)\)", g)]
        bx = max(x for x, _ in body)
        for num, p in pads(fps[ref]):
            assert abs(_nums("at", p)[0]) + _nums("size", p)[0] / 2 - bx >= least, (ref, num)


# ---- the bridge's output current: how narrow its copper gets
def _seg(p, q):
    return math.dist(p, q)


def _to_seg(p, a, b):
    n = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
    t = 0 if n == 0 else max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / n))
    return _seg(p, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))


def _copper(board, short):
    text = (ROOT / "kicad" / board / f"{board}.kicad_pcb").read_text(encoding="utf-8")
    out = []                                                                # (a, b, width, layer; None for a via)
    for kind, body in re.findall(r"\n\t\((segment|via)\s(.*?)\n\t\)", text, re.S):
        if re.search(r'\(net "([^"]*)"\)', body).group(1).split("/")[-1] != short:
            continue
        if kind == "via":
            at = tuple(_nums("at", body))
            out.append((at, at, _nums("size", body)[0], None))
        else:
            out.append((tuple(_nums("start", body)), tuple(_nums("end", body)), _nums("width", body)[0],
                        re.search(r'\(layer "([^"]+)"', body).group(1)))
    return out


def _pads_at(block, nums):
    x0, y0, *rot = _nums("at", block)
    a = math.radians(rot[0] if rot else 0)
    for num, p in pads(block):
        if num in nums:
            x, y = _nums("at", p)[:2]
            w, h = _nums("size", p)
            if round(abs(math.sin(a))):
                w, h = h, w
            yield x0 + x * math.cos(a) + y * math.sin(a), y0 - x * math.sin(a) + y * math.cos(a), w / 2, h / 2


def narrowest(board, net, start, end):
    """The width of the widest path from a pad of ``start`` to one of ``end`` over the net's tracks and vias."""
    cu, fps = _copper(board, net), footprints(board)

    def on(c, part):
        pts = [(c[0][0] + (c[1][0] - c[0][0]) * k / 20, c[0][1] + (c[1][1] - c[0][1]) * k / 20) for k in range(21)]
        return any(math.hypot(max(abs(x - px) - hw, 0), max(abs(y - py) - hh, 0)) < c[2] / 2 - 0.02
                   for px, py, hw, hh in _pads_at(fps[part[0]], part[1]) for x, y in pts)

    def joined(c, d):
        if c[3] and d[3] and c[3] != d[3]:
            return False
        gap = min(_to_seg(c[0], d[0], d[1]), _to_seg(c[1], d[0], d[1]), _to_seg(d[0], c[0], c[1]), _to_seg(d[1], c[0], c[1]))
        return gap < min(c[2], d[2]) / 2 - 0.02
    for w in sorted({c[2] for c in cu if c[3]}, reverse=True):
        left = [c for c in cu if c[3] is None or c[2] >= w - 1e-6]
        reach = [c for c in left if on(c, start)]
        left = [c for c in left if c not in reach]
        for c in reach:                                                     # grows as it runs
            new = [d for d in left if joined(c, d)]
            reach += new
            left = [d for d in left if d not in new]
        if any(on(c, end) for c in reach):
            return w
    return 0.0


SW = ("6", "7", "10", "11")
PATHS = [("NMR_AFE_Transceiver_Gradient", "SW_A", ("U_HBA", SW), ("L_EXT", ("1",))),
         ("NMR_AFE_Transceiver_Gradient", "SW_B", ("U_HBB", SW), ("R_SENSE", ("2",)))]
PATHS += [("NMR_v2_AFE", f"G{c}_SW_{leg}", (f"U_HB{c}{leg}", SW), (f"L_F{c}{leg}", ("1",))) for c in "XYZ" for leg in "AB"]


@pytest.mark.parametrize("board, net, start, end", PATHS)
def test_the_bridges_output_current_has_wide_copper_all_the_way(board, net, start, end):
    assert narrowest(board, net, start, end) >= 0.95                        # it was 0.2 mm: necked at the pads
