"""The gradient and the probe's tuning as the v1.5 boards were drawn, against v1's.

    python magnet_holder/model_v15_probe.py

GRADIENT.  The copper is read back from the board files of both versions: v1's six turns, v1.5's two windings
(designed in gradients/winding_v15.py), and the tracks of the gradient nets.  For v1.5 the way the current runs is
followed through the nets, FB1 -> main winding -> FB3 -> spacer P -> aux winding -> spacer N, so a winding drawn or
joined the wrong way round shows here as a gradient near zero.  Resistance: rho l / (w t) at 25 C, inner layers
0.5 oz, outer 1 oz.  Field: Biot-Savart along the centre lines, at the layers' heights in the assembled probe.
Checks: straight 25.4 mm wires must give the filed 89.0 mT/m/A (results/four_wire_z_gradient_analysis.json; that
analysis's 485 mOhm counted only those wires), and v1.5's boards must give what the winding was designed for.

TUNING.  The trimmer and the match capacitors sit 15 mm further from the coil, on a pair of 0.5 mm tracks; C1
stays at the coil.  The pair's inductance and capacitance are added to v1's circuit, and the trimmer setting
for the best match to 100 ohm is found for both lengths.
Writes results/probe_v15.json.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from base.geometry import KICAD, _blocks, read_parts  # noqa: E402

OUT = ROOT / "results" / "probe_v15.json"
RHO = 1.72e-8
THICK = {"In1.Cu": 17.5e-6, "In2.Cu": 17.5e-6, "F.Cu": 35e-6, "B.Cu": 35e-6}
Y_LAYER = {"In1.Cu": 3.805, "In2.Cu": 4.285, "B.Cu": 4.485}      # mm from the bore's axis (four_wire analysis)
MU = 4e-7 * math.pi
BOARDS = {"v1": ("NMR_Probe_Main", "NMR_Probe_Aux_Top"), "v1.5": ("NMR_v15_Probe_Main", "NMR_v15_Probe_Aux")}
GRAD = re.compile(r"(GRAD_|GBOT_|GTOP_|TO_AUX|FROM_AUX|GRET_)")


def segments(text: str, head: str):
    for b in _blocks(text, head):
        s, e = (re.search(rf"\({w}\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b) for w in ("start", "end"))
        w = re.search(r"\(width\s+([\d.]+)\)", b)
        lay = re.search(r'\(layer "([^"]+)"\)', b)
        net = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', b)
        if s and e and w and lay:
            yield tuple(map(float, s.groups())), tuple(map(float, e.groups())), float(w.group(1)), lay.group(1), net.group(1) if net else ""


def chain(seg):
    """The segments, saved in any order and sense, as one line from pad 1 (the +y lane) to pad 2."""
    ends = [p for s in seg for p in s]
    start = max((p for p in ends if ends.count(p) == 1), key=lambda p: p[1])
    line, left = [start], list(seg)
    while left:
        s = next(s for s in left if line[-1] in s)
        left.remove(s)
        line.append(s[1] if s[0] == line[-1] else s[0])
    return line


def turns(board: str):
    """{layer: [points]} of the three turns, board x along the bore, y across."""
    out = {}
    for f in _blocks((KICAD / board / f"{board}.kicad_pcb").read_text(encoding="utf-8"), "footprint "):
        if "Gradient_Turn" not in f[:80]:
            continue
        seg = [s for s in segments(f, "fp_line") if s[3] in Y_LAYER]
        lay = seg[0][3]
        out[lay] = chain([(s[0], s[1]) for s in seg])
    assert set(out) == set(Y_LAYER)
    return out


def windings():
    """v1.5's two windings in space: [(line (n, 3) in m, share of the current, widths (m), thickness)], the current's way."""
    out, post = [], {}
    for up, board, first in ((-1, "NMR_v15_Probe_Main", "FB1"), (1, "NMR_v15_Probe_Aux", "H_P")):
        text = (KICAD / board / f"{board}.kicad_pcb").read_text(encoding="utf-8")
        parts = read_parts(KICAD / board / f"{board}.kicad_pcb")
        post[board] = {k: (parts[k].x, -up * parts[k].y) for k in ("H_P", "H_N")}
        f = next(f for f in _blocks(text, "footprint ") if ":Winding_v15" in f[:80])
        pads = {}
        for b in _blocks(f, "pad "):
            net = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', b)
            if net and not b.startswith('(pad "3"'):
                pads[tuple(map(float, re.search(r"\(at (-?[\d.]+) (-?[\d.]+)", b).groups()))] = net.group(1)
        g_ = next(f for f in _blocks(text, "footprint ") if re.search(rf'"Reference" "{first}"', f))
        nets = set(re.findall(r'\(net (?:\d+ )?"([^"]*)"\)', g_))
        entry = [p for p, n in pads.items() if n in nets]
        assert len(pads) == 2 and len(entry) == 1, (board, pads, nets)
        for lay in Y_LAYER:
            seg = [s for s in segments(f, "fp_line") if s[3] == lay]
            by_end = {}
            for s in seg:
                by_end.setdefault(s[0], []).append((s[1], s[2]))
            line, w = [max((p for s in seg for p in s[:2]), key=lambda p: p[0])], []
            for _ in seg:                                        # drawn in order, each from where the last one ended
                e = by_end[line[-1]].pop(0)
                line.append(e[0]); w.append(e[1])
            pad = min(pads, key=lambda p: math.dist(p, line[0]))
            assert math.dist(pad, line[0]) < 0.01, (board, lay)
            q = np.array([(-up * y, up * Y_LAYER[lay], x) for x, y in line]) * 1e-3
            if pad != entry[0]:
                q, w = q[::-1], w[::-1]
            out.append((q, 1.0 if lay == "B.Cu" else 0.5, np.array(w) * 1e-3, THICK[lay]))
    a, b = post.values()
    assert all(math.dist(a[k], b[k]) < 1e-6 for k in a), f"the spacers' holes do not line up: {post}"
    return out


def length(p):
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def resistance(version: str) -> dict:
    turn = track = 0.0
    if version == "v1.5":
        turn = sum(k * k * RHO * float((np.linalg.norm(np.diff(q, axis=0), axis=1) / w).sum()) / t for q, k, w, t in windings())
    for board in BOARDS[version]:
        for lay, p in turns(board).items() if version == "v1" else ():
            turn += RHO * length(p) * 1e-3 / (0.5e-3 * THICK[lay])
        for a, b, w, lay, net in segments((KICAD / board / f"{board}.kicad_pcb").read_text(encoding="utf-8"), "segment"):
            if GRAD.search(net):
                track += RHO * math.dist(a, b) / (w * THICK[lay])
    return {"turns_mohm": turn * 1e3, "tracks_mohm": track * 1e3, "total_mohm": (turn + track) * 1e3}


def paths(version: str, straight: float | None = None):
    """The six turns as 3-D lines (across, up, along the bore; metres) with their currents' senses."""
    out = []
    if version == "v1.5":
        return [q for q, *_ in windings()], [k for _, k, *_ in windings()]
    for up, board in zip((-1, 1), BOARDS[version]):
        for lay, p in turns(board).items():
            q = np.array([(y, up * Y_LAYER[lay], x) for x, y in p]) * 1e-3
            if straight:
                x0 = 2.4e-3
                q = [np.array([(s * x0, up * Y_LAYER[lay] * 1e-3, -s * straight / 2), (s * x0, up * Y_LAYER[lay] * 1e-3, s * straight / 2)]) for s in (1, -1)]
                out += [r if up > 0 else r[::-1] for r in q]
                continue
            # both boards' turns run the same way round seen in their own top view; the aux board is turned over
            if up > 0:
                q = q * [-1, 1, 1]
            out.append(q)
    return out, [1.0] * len(out)


def field(paths_, r):
    B = np.zeros(3)
    for p, share in zip(*paths_):
        for a, b in zip(p, p[1:]):
            d, l = b - a, np.linalg.norm(b - a)
            u = d / l
            ra, rb = r - a, r - b
            perp = ra - u * (ra @ u)
            h2 = perp @ perp
            c = np.cross(u, perp)
            B += share * MU / (4 * math.pi) * c / h2 * (ra @ u / np.linalg.norm(ra) - rb @ u / np.linalg.norm(rb))
    return B


def gradient(paths_) -> float:
    """|d(Bx)/dx|, mT/m per ampere, at the coil's centre (B0 along the first axis)."""
    e = np.array([1e-4, 0, 0])
    return abs((field(paths_, e) - field(paths_, -e))[0]) / 2e-4 * 1e3


def inductance(paths_, h=0.4e-3, w=0.5e-3) -> float:
    """Neumann's double sum with the geometric mean distance of a flat strip for each line with itself."""
    a, m = [], []
    for p, share in zip(*paths_):
        for s, e in zip(p, p[1:]):
            n = max(1, round(np.linalg.norm(e - s) / h))
            t = np.linspace(0, 1, n + 1)
            q = s + (e - s) * t[:, None]
            a.append(share * np.diff(q, axis=0)); m.append((q[1:] + q[:-1]) / 2)
    a, m = np.concatenate(a), np.concatenate(m)
    gmd = 0.2235 * w
    d2 = ((m[:, None] - m[None]) ** 2).sum(-1)
    return MU / (4 * math.pi) * float(((a @ a.T) / np.sqrt(d2 + gmd ** 2)).sum())


def tuning() -> dict:
    """C1 plus trimmer (pF) for the best match to 100 ohm, for each version's lead length.

    The filed receive chain (model_balanced_isolated_frontend.py): coil 330 nH, Q 114.3 at 20.17 MHz; C1 and the
    trimmer across it; 47 pF in each leg; 0.25 m of 100 ohm line; the closed switch, 37.5 pF, 10.5 ohm, 37.5 pF.
    With no leads it must give the filed 208.0 pF and 223.4 pF at 18.29 and 17.71 MHz."""
    parts = {v: read_parts(KICAD / b[0] / f"{b[0]}.kicad_pcb") for v, b in BOARDS.items()}
    pitch = abs(parts["v1"]["C1"].pads[0][2] - parts["v1"]["C1"].pads[1][2])
    l_m = MU / math.pi * math.log(pitch / (0.2235 * 0.535))          # H/m: two flat tracks side by side
    c_m = 2.7 / (299792458.0 ** 2 * l_m)                             # half air, half FR-4
    c1 = np.arange(160.0, 260.0, 0.05)

    def best(f, lead):
        """The trimmer adds to 180 pF at the coil; both are given as their sum."""
        w = 2 * math.pi * f
        zl = w * 330e-9 * (math.sqrt(20.17e6 / f) / 114.3 + 1j)
        r = RHO * 2 * lead / (0.5e-3 * 2 * math.sqrt(RHO / (math.pi * f * MU)))
        z = 1 / (1 / zl + 1j * w * (180e-12 + c_m * lead / 2) * (1 - 1e-3j)) + (r + 1j * w * l_m * lead if lead else 0)
        z = 1 / (1 / z + 1j * w * ((c1 - 180) * 1e-12 + c_m * lead / 2) * (1 - 1e-3j)) + (1e-3 - 1j) / (w * 23.5e-12)
        a = 0.06 * 0.25 / 8.686 + 1j * w * 0.25 / 2e8
        z = 100 * (z + 100 * np.tanh(a)) / (100 + z * np.tanh(a))
        ys = 1j * w * 37.5e-12
        z = 1 / (1 / (1 / (1 / z + ys) + 10.5) + ys)
        s = np.abs((z - 100) / (z + 100))
        k = int(np.argmin(s))
        return float(c1[k]), float(20 * math.log10(s[k]))
    for f, c in ((18.29e6, 208.0), (17.71e6, 223.4)):
        got = best(f, 0.0)
        print(f"check, filed circuit at {f / 1e6:.2f} MHz: C1 {got[0]:.1f} pF, {got[1]:.1f} dB (filed {c})")
        assert abs(got[0] - c) < 0.5
    out = {"pair_nh_per_mm": l_m * 1e6, "pair_pf_per_mm": c_m * 1e9}
    for v, p in parts.items():
        lead = (p["C_TRIM"].x - p["C1"].x) * 1e-3
        out[v] = {"lead_mm": lead * 1e3} | {f"{f:.2f}": best(f * 1e6, lead) for f in (17.2, 17.46, 17.7, 18.3)}
    return out


def main() -> None:
    filed = json.loads((ROOT / "results" / "four_wire_z_gradient_analysis.json").read_text(encoding="utf-8"))["per_layer_contributions_at_x0_2p40mm"]
    want = sum(v["g_center_x_mT_per_m_per_A"] for k, v in filed.items() if k.startswith("L") and "y" in k)
    got = gradient(paths("v1", straight=25.4e-3))
    print(f"check, straight 25.4 mm wires at 2.4 mm: {got:.2f} mT/m/A (filed {want:.2f})")
    assert abs(got / want - 1) < 0.01
    res = {"check_mt_m_a": got}
    for v in BOARDS:
        p = paths(v)
        res[v] = dict(resistance(v), mt_per_m_per_a=float(gradient(p)), nh=inductance(p) * 1e9)
        print(f"{v:5s}", {k: round(x, 1) for k, x in res[v].items()})
    want = json.loads((ROOT / "results" / "gradient_v15.json").read_text(encoding="utf-8"))["v1.5"]
    for k, a, b in (("mT/m/A", res["v1.5"]["mt_per_m_per_a"], want["mt_per_m_per_a"]), ("ohm", res["v1.5"]["turns_mohm"] / 1e3, want["ohm"])):
        print(f"check, v1.5's boards against the winding's design: {a:.3g} {k} (designed {b:.3g})")
        assert abs(a / b - 1) < 0.03                            # each drawn piece is as wide as its band's narrowest point
    res["tuning"] = tuning()
    q = res["tuning"]
    print(f"pair: {q['pair_nh_per_mm']:.2f} nH/mm, {q['pair_pf_per_mm']:.3f} pF/mm")
    for v in BOARDS:
        print(f"{v:5s} C1 + trimmer for the best match, leads {q[v]['lead_mm']:.0f} mm:", {k: f"{x[0]:.1f} pF, {x[1]:.0f} dB" for k, x in q[v].items() if k != "lead_mm"})
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
