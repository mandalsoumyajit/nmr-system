"""Check the gradient bridge logic AS BUILT: read the AFE board's pads and nets, evaluate the
gate network for every GRAD_EN / IDLE_CLAMP / CMP_OUT combination, and compare with the intended
drive (docs/Minimal_RF_Frontend_Analysis.md section 11.6):

    GRAD_EN = 1:  HSIN_A = CMP_OUT, LSIN_A = not CMP_OUT, LSIN_B = 1, HSIN_B = 0
    GRAD_EN = 0:  HSIN_A = 0, LSIN_A = LSIN_B = IDLE_CLAMP, HSIN_B = 0

and that no state commands both FETs of one half-bridge on, and that the pull-downs make the
undriven state "all off".  Plain Python, no KiCad needed.

    python tools/check_gradient_logic.py
"""

from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from base.geometry import _blocks  # noqa: E402

PCB = ROOT / "kicad" / "NMR_AFE_Transceiver_Gradient" / "NMR_AFE_Transceiver_Gradient.kicad_pcb"
# gate pin maps by part value prefix: (inputs) -> output
GATES = {
    "74LVC08": ("and", [(("1", "2"), "3"), (("4", "5"), "6"), (("9", "10"), "8"), (("12", "13"), "11")]),
    "74LVC2G04": ("not", [(("1",), "6"), (("3",), "4")]),
    "74LVC2G32": ("or", [(("1", "2"), "7"), (("5", "6"), "3")]),
}


def board_parts() -> dict[str, tuple[str, dict[str, str]]]:
    s = PCB.read_text(encoding="utf-8")
    out = {}
    for b in _blocks(s, "footprint "):
        ref = re.search(r'\(property "Reference" "([^"]+)"', b).group(1)
        val = re.search(r'\(property "Value" "([^"]+)"', b).group(1)
        pins = {}
        for p in _blocks(b, "pad "):
            n = re.match(r'\(pad "([^"]*)"', p).group(1)
            net = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', p)
            if net:
                pins[n] = net.group(1).split("/")[-1]
        out[ref] = (val, pins)
    return out


def evaluate(parts, e: int, c: int, k: int) -> dict[str, int]:
    v = {"AD3_GRAD_EN": e, "AD3_IDLE_CLAMP": c, "CMP_OUT": k, "GND_AD3": 0, "+5V_AD3": 1}
    gates = []
    for ref, (val, pins) in parts.items():
        for pre, (fn, gs) in GATES.items():
            if val.startswith(pre):
                for ins, out in gs:
                    gates.append((ref, fn, [pins.get(i) for i in ins], pins.get(out)))
    for _ in range(len(gates) + 1):            # settle (the network is acyclic)
        for ref, fn, ins, out in gates:
            if out is None or any(n not in v for n in ins):
                continue
            a = [v[n] for n in ins]
            v[out] = {"and": int(all(a)), "or": int(any(a)), "not": 1 - a[0]}[fn]
    return v


def main() -> int:
    parts = board_parts()
    bad = []
    print(" E C K | HSIN_A LSIN_A HSIN_B LSIN_B | expected")
    for e, c, k in itertools.product((0, 1), repeat=3):
        v = evaluate(parts, e, c, k)
        got = tuple(v.get(n) for n in ("HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B"))
        want = (k, 1 - k, 0, 1) if e else (0, c, 0, c)
        flag = "" if got == want else "  <-- WRONG"
        if got != want:
            bad.append((e, c, k, got, want))
        if got[0] and got[1] or got[2] and got[3]:
            bad.append((e, c, k, "both FETs of a half-bridge commanded on"))
            flag += "  <-- SHOOT-THROUGH"
        print(f" {e} {c} {k} |   {got[0]}      {got[1]}      {got[2]}      {got[3]}    | {want}{flag}")
    # pull-downs: both AD3 gradient lines have a resistor to GND_AD3, so undriven = (0, 0)
    for net in ("AD3_GRAD_EN", "AD3_IDLE_CLAMP"):
        pulls = [r for r, (val, pins) in parts.items() if r.startswith("R") and set(pins.values()) == {net, "GND_AD3"}]
        print(f"pull-down on {net}: {pulls or 'NONE'}")
        if not pulls:
            bad.append(("no pull-down", net))
    print("bridge logic as built:", "OK" if not bad else f"{len(bad)} PROBLEM(S): {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
