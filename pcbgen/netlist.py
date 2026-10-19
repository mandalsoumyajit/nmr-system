"""Read the schematic's own netlist so the board's nets are exactly the schematic's.

KiCad names a net that stays on one sheet by its sheet path
(``/1_RF_Probe.../COIL_P``) and a net reaching a global label or power symbol by
its bare name.  Assigning pad nets from the exported netlist reproduces
"Update PCB from Schematic", so DRC's schematic-parity check holds by
construction.  Layout code keeps using the short names (the last path element);
``short_to_full`` translates them and refuses an ambiguous short name.
"""

from __future__ import annotations

import pathlib
import re
import subprocess

KICAD_CLI = __import__("os").environ.get("ProgramFiles", "/") + "/KiCad/10.0/bin/kicad-cli.exe"


def export(sch: pathlib.Path, out: pathlib.Path) -> pathlib.Path:
    subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(sch)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


def _sexpr(text: str):
    tokens = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', text)
    stack: list[list] = [[]]
    for t in tokens:
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t[1:-1].replace('\\"', '"') if t.startswith('"') else t)
    return stack[0][0]


def parse(path: pathlib.Path) -> dict[tuple[str, str], str]:
    """{(ref, pin): full net name}"""
    tree = _sexpr(path.read_text(encoding="utf-8"))
    nets = next(x for x in tree if isinstance(x, list) and x and x[0] == "nets")
    out: dict[tuple[str, str], str] = {}
    for net in nets[1:]:
        fields = {x[0]: x for x in net[1:] if isinstance(x, list)}
        name = fields["name"][1]
        for node in (x for x in net[1:] if isinstance(x, list) and x[0] == "node"):
            nf = {y[0]: y[1] for y in node[1:] if isinstance(y, list) and len(y) > 1}
            out[(nf["ref"], nf["pin"])] = name
    return out


def verify_intent(insts: list[dict], pins: dict[tuple[str, str], str]) -> list[str]:
    """The schematic's connectivity against the pin map the generator placed: every pin of one
    intended net on one exported net, and no exported net holding pins of two intended nets.
    apply() takes the exported netlist as the truth, and DRC's parity compares the board with it,
    so without this a label that failed to join (or a wire that touched the wrong pin) would carry
    a split or a short into the board with every check clean."""
    intended: dict[str, set[tuple[str, str]]] = {}
    for inst in insts:
        for pin, net in inst["pin_nets"].items():
            if not net.startswith("NC"):
                intended.setdefault(net, set()).add((inst["ref"], pin))
    exported_of_intended: dict[str, set[str]] = {}
    intended_of_exported: dict[str, set[str]] = {}
    out = []
    for net, members in intended.items():
        for key in members:
            full = pins.get(key)
            if full is None:
                out.append(f"{key[0]}.{key[1]} ({net}) is on no net in the schematic")
                continue
            exported_of_intended.setdefault(net, set()).add(full)
            intended_of_exported.setdefault(full, set()).add(net)
    for net, fulls in sorted(exported_of_intended.items()):
        if len(fulls) > 1:
            out.append(f"{net} is split in the schematic: {sorted(fulls)}")
    for full, nets in sorted(intended_of_exported.items()):
        if len(nets) > 1:
            out.append(f"schematic net {full} shorts {sorted(nets)}")
    return out


def apply(insts: list[dict], pins: dict[tuple[str, str], str]) -> dict[str, str]:
    """Rewrite each instance's pin_nets with the schematic's full net names; return short->full."""
    short: dict[str, set[str]] = {}
    for inst in insts:
        new = {}
        for pin, net in inst["pin_nets"].items():
            full = pins.get((inst["ref"], pin))
            if full is None:
                continue
            new[pin] = full
            short.setdefault(full.rsplit("/", 1)[-1], set()).add(full)
        # pins the generator never named (NC) but the schematic netlist lists
        for (ref, pin), full in pins.items():
            if ref == inst["ref"] and pin not in new:
                new[pin] = full
        inst["pin_nets"] = new
    out = {}
    for s, fulls in short.items():
        if len(fulls) == 1:
            out[s] = next(iter(fulls))
    return out
