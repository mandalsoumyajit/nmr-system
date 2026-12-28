"""The v1.5 AFE's gradient driver, read back from the built board (kicad/NMR_v15_AFE)."""
import json
import pathlib
import re

import pytest

from test_epc2152 import footprints, pads

ROOT = pathlib.Path(__file__).resolve().parents[1]
BOARD = "NMR_v15_AFE"
P, N, GND = "+12V_GRAD", "-12V_GRAD", "GND_AD3"
# pin: net, by each data sheet's pin table (OPA182 6-1, INA241 5-1, TMUX7219 4-1, THS3091 6-1; DPAK: gate, drain = tab, source)
PINS = {
    "U_EA": {"2": "EA_INN", "3": "EA_INP", "4": N, "6": "EA_OUT", "7": P},
    "U_CS": {"1": "GRAD_OUT_P", "2": N, "3": GND, "4": N, "5": "I_SENSE", "6": "V5_CS", "7": GND, "8": "GRAD_X"},
    "U_SW": {"1": "EA_OUT", "2": "EA_INN", "3": GND, "4": P, "5": P, "6": "GRAD_SEL", "7": N},
    "U_TX_DRV": {"2": "TXD_INN", "3": "W1_RF_P", "4": "-5V_AD3", "6": "TXD_OUT", "7": "+5V_AD3", "9": GND},
    "R_TXD_F": {"1": "TXD_OUT", "2": "TXD_INN"}, "R_TXD_G": {"1": GND, "2": "TXD_INN"},
    "Q_N": {"1": "GATE_DRV", "2": P, "3": "GRAD_X"}, "Q_P": {"1": "GATE_DRV", "2": N, "3": "GRAD_X"},
    "D_GP": {"1": P, "2": GND}, "D_GN": {"1": GND, "2": N}, "C_GP": {"1": P, "2": GND}, "C_GN": {"1": GND, "2": N},
    "D_RST": {"1": GND, "2": GND, "3": "GRAD_SEL"}, "R_SENSE": {"1": "GRAD_X", "2": "GRAD_OUT_P"},
    "J_BAT_GRAD": {"1": "BAT_GRAD_P", "2": GND, "3": "BAT_GRAD_N"}, "J_GRAD_OUT": {"1": "GRAD_OUT_P", "2": GND},
}


@pytest.fixture(scope="module")
def parts():
    return footprints(BOARD)


def nets(block):
    out = {}
    for num, p in pads(block):
        m = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', p)
        if num and m:
            out[num] = m.group(1).rsplit("/", 1)[-1]
    return out


@pytest.mark.parametrize("ref", PINS)
def test_each_pin_is_on_its_net(parts, ref):
    got = nets(parts[ref])
    assert {k: got.get(k) for k in PINS[ref]} == PINS[ref]


def test_the_checks_are_all_zero():
    checks = json.loads((ROOT / "kicad" / BOARD / f"{BOARD}.checks.json").read_text(encoding="utf-8"))
    assert set(checks.values()) == {0}, checks


def test_nothing_is_on_the_back_and_nothing_of_the_bridge_is_left(parts):
    assert not [r for r, b in parts.items() if '(layer "B.Cu")' in b.split("(property", 1)[0]]
    assert not [r for r in parts if r.startswith(("U_HB", "U_CMP", "U_LOGIC", "L_EXT"))]


def test_the_pulse_current_never_runs_in_a_thin_track():
    text = (ROOT / "kicad" / BOARD / f"{BOARD}.kicad_pcb").read_text(encoding="utf-8")
    widths = {}
    for m in re.finditer(r'\(segment\s.*?\(width ([\d.]+)\).*?\(net (?:\d+ )?"([^"]*)"\)', text, re.S):
        widths.setdefault(m.group(2).rsplit("/", 1)[-1], []).append(float(m.group(1)))
    assert min(widths["GRAD_X"]) == 0.25 and max(widths["GRAD_X"]) == 2.0        # the thin one is the sense line, below
    for net in ("GRAD_X", "GRAD_OUT_P", "BAT_GRAD_P", "BAT_GRAD_N"):
        assert max(widths[net]) >= 1.5, net


def test_the_sense_lines_carry_no_pulse_current():
    """Only one thin track ends at each input of the sense amplifier, and it comes from the shunt's pad."""
    text = (ROOT / "kicad" / BOARD / f"{BOARD}.kicad_pcb").read_text(encoding="utf-8")
    seg = [(tuple(map(float, m.group(1, 2))), tuple(map(float, m.group(3, 4))), float(m.group(5)), m.group(6).rsplit("/", 1)[-1])
           for m in re.finditer(r'\(segment\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\)\s+\(width ([\d.]+)\).*?\(net (?:\d+ )?"([^"]*)"\)', text, re.S)]
    at = {}
    for ref in ("U_CS", "R_SENSE"):
        b = footprints(BOARD)[ref]
        x0, y0, *rot = [float(v) for v in re.search(r"\(at ([^)]+)\)", b).group(1).split()]
        for num, p in pads(b):
            x, y = [float(v) for v in re.search(r"\(at ([^)]+)\)", p).group(1).split()][:2]
            s = -1 if rot and rot[0] % 360 == 180 else 1
            at[ref, num] = (x0 + s * x, y0 + s * y)
    for pin, pad, net in (("8", "1", "GRAD_X"), ("1", "2", "GRAD_OUT_P")):
        (ax, ay), (sx, sy) = at["U_CS", pin], at["R_SENSE", pad]
        ends = [w for a, b, w, n in seg if n == net and any(abs(q[0] - ax) < 1.0 and abs(q[1] - ay) < 0.6 for q in (a, b))]
        assert ends == [0.25], net
        assert any(n == net and w == 0.25 and any(abs(q[0] - sx) < 0.7 and abs(q[1] - sy) < 1.7 for q in (a, b)) for a, b, w, n in seg), net


def test_no_signal_runs_far_or_over_a_gap_in_its_plane():
    """The set-point and the monitor stay short; they, the loop and the probe's control lines never cross from one plane to another."""
    r = json.loads((ROOT / "kicad" / BOARD / f"{BOARD}.emi.json").read_text(encoding="utf-8"))
    nets = r["nets"]
    assert nets["W2_VREF"]["length"] < 25 and nets["CH2_MON"]["length"] < 30
    for net in ("W2_VREF", "CH2_MON", "AD3_GRAD_EN", "GRAD_SEL", "I_SENSE", "EA_INN", "EA_INP", "EA_OUT", "GATE_DRV", "GRAD_X", "GRAD_OUT_P",
                "SPI_CS_ISO", "SPI_SCLK_ISO", "SPI_SDI_ISO", "TR_GATE_ISO"):
        assert nets[net]["crossings"] == 0, (net, nets[net]["where"])
    digital = ("SPI_", "TR_GATE", "AD3_")
    receiver = ("LNA_", "RXF_", "BPF", "RX_", "CH1_", "CHD_", "W2_VREF", "CH2_MON", "I_SENSE")
    for pair in r["pairs"]:
        a, b, _ = pair.split()
        assert not any(x.startswith(digital) and y.startswith(receiver) for x, y in ((a, b), (b, a))), pair


def test_supplies_reach_their_planes_and_capacitors_directly():
    """No supply trace wanders (v1 has a 44 mm one round the transmit amplifier), and that amplifier's capacitors are within TI's 6.35 mm."""
    r = json.loads((ROOT / "kicad" / BOARD / f"{BOARD}.emi.json").read_text(encoding="utf-8"))
    assert r["supply_traces"] == []
    assert r["bypass"]["U_TX.4"][1] == "C_TX_DN" and r["bypass"]["U_TX.4"][2] < 6.35
    assert r["bypass"]["U_TX.8"][1] == "C_TX_DP" and r["bypass"]["U_TX.8"][2] < 6.35


def test_w1s_drive_stage_is_a_ths3091_with_ti_s_feedback(parts):
    """Gain 2.5 as on v1, with the higher feedback resistor the THS3091 needs (SLOS423K table 8-1); short at the inverting input."""
    value = {r: re.search(r'\(property "Value" "([^"]*)"', parts[r]).group(1) for r in ("U_TX_DRV", "U_TX", "R_TXD_F", "R_TXD_G", "R_TXD_S")}
    assert value["U_TX_DRV"].startswith("THS3091") and value["U_TX"].startswith("THS3092")
    assert value["R_TXD_F"] == "1.1k_1%" and value["R_TXD_G"] == "732R_1%"
    assert value["R_TXD_S"] == "49.9R_1%"                          # the stage's phase margin; its load is almost open
    assert "R_TXD_U" not in parts
    r = json.loads((ROOT / "kicad" / BOARD / f"{BOARD}.emi.json").read_text(encoding="utf-8"))
    assert r["nets"]["TXD_INN"]["length"] < 7 and r["nets"]["TXD_OUT"]["length"] < 30
    assert r["nets"]["TXD_OUT"]["back"] == 0


def test_every_smd_part_has_been_chosen():
    """Only the two generic connectors are left open; the LNA's bias choke is the one v1 uses."""
    import csv
    with open(ROOT / "kicad/NMR_v15_AFE/assembly/NMR_v15_AFE_BOM-full.csv", encoding="utf-8-sig", newline="") as f:
        head, *rows = csv.reader(f)
    assert len(rows) > 50
    ref, item, mpn = (head.index(c) for c in ("Designators", "Open item", "MPN"))
    assert {r[ref] for r in rows if r[item] or not r[mpn]} == {"J_AD3_PLUG", "J_PROBE_CTRL"}
    (choke,) = [r for r in rows if "L_BIAS" in r]
    sourcing = json.loads((ROOT / "kicad/sourcing.json").read_text(encoding="utf-8"))
    assert sourcing["parts"]["L_1210_3225Metric|4.7uH_RF_Choke"]["mpn"] in choke
