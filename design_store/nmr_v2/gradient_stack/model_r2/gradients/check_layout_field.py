"""Biot-Savart over the laid-out v2 probe boards: the windings' elements AND the copper the layout added
(the leads from the pins or beads, and Gx's and Gy's links between elements), each in the direction
its current runs.  stack_copper.py checks the elements and Gz's links, which it draws itself; this
checks what will be built.

    python -m gradients.check_layout_field      (after generate_kicad_v2.py)

A lead or link is read from the board file as the copper path of its net between the element pin it
serves and the far end of the net (prune_dangling leaves the routed tree with pads at every leaf):
<P>_IN runs from the far end to element 1's pin 1, <P>_Nk from element k's pin 2 to element k+1's pin 1,
<P>_OUT from the last element's pin 2 to the far end.  The pins between the boards and the copper past
the leads (beads, headers, terminals: X > 40 mm, outside the magnet) are left out.  Writes
results/gradient_layout_field.json.
"""

from __future__ import annotations

import json
import math
import re
from collections import deque

import numpy as np

from gradients import cut_stack_traces as ct
from gradients import model_gradient_stack as st
from gradients import stack_copper as sc

ROOT = sc.ROOT
OUT = ROOT / "results" / "gradient_layout_field.json"
ORIGIN = (100.0, 100.0)                      # pcbgen.layout.Layout's default origin
PROJECTS = {"main": "NMR_v2_Probe_Main", "aux": "NMR_v2_Probe_Aux", "gx": "NMR_v2_Grad_X", "gy": "NMR_v2_Grad_Y"}
HEIGHTS = {"main": {"F.Cu": 3.68, "In1.Cu": 3.88, "In2.Cu": 4.08, "B.Cu": 4.26},
           "aux": {"F.Cu": 3.68, "In1.Cu": 3.88, "In2.Cu": 4.08, "B.Cu": 4.26},
           "gx": {"F.Cu": 4.29, "B.Cu": 4.48}, "gy": {"F.Cu": 4.66, "B.Cu": 4.85}}
PAD_REACH = 0.45                             # a track ending this close to a pin's centre is on it (mm)


def tracks(board: str) -> dict[str, list[tuple[np.ndarray, np.ndarray, str]]]:
    """{short net name: [(start, end, layer)]} in the board's local frame (mm)."""
    text = (ROOT / "kicad" / PROJECTS[board] / f"{PROJECTS[board]}.kicad_pcb").read_text(encoding="utf-8")
    out: dict[str, list] = {}
    pat = (r'\(segment\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\)\s+\(width [-\d.]+\)\s+'
           r'\(layer "([^"]+)"\)\s+\(net "([^"]+)"\)')
    for x1, y1, x2, y2, layer, net in re.findall(pat, text):
        a = np.array([float(x1) - ORIGIN[0], float(y1) - ORIGIN[1]])
        b = np.array([float(x2) - ORIGIN[0], float(y2) - ORIGIN[1]])
        out.setdefault(net.rsplit("/", 1)[-1], []).append((a, b, layer))
    return out


def net_path(segs, start: np.ndarray, end: np.ndarray | None):
    """The copper path of a net from ``start`` (an element pin) to ``end`` (another pin), or, with
    end None, to the leaf farthest from start along the copper: [(a, b, layer)] in that order."""
    key = lambda p: (round(float(p[0]), 3), round(float(p[1]), 3))
    adj: dict = {}
    for i, (a, b, _) in enumerate(segs):
        adj.setdefault(key(a), []).append((i, key(b)))
        adj.setdefault(key(b), []).append((i, key(a)))
    pts = {k: np.array(k) for k in adj}
    src = [k for k, p in pts.items() if np.hypot(*(p - start)) < PAD_REACH]
    if not src:
        raise RuntimeError(f"no track reaches the pin at {start}")
    prev = {k: None for k in src}
    dist = {k: 0.0 for k in src}
    q = deque(src)
    while q:
        k = q.popleft()
        for i, nb in adj[k]:
            if nb not in prev:
                prev[nb] = (k, i)
                dist[nb] = dist[k] + float(np.hypot(*(pts[nb] - pts[k])))
                q.append(nb)
    if end is not None:
        ends = [k for k in prev if np.hypot(*(pts[k] - end)) < PAD_REACH]
        if not ends:
            raise RuntimeError(f"no copper path from {start} to {end}")
        tip = min(ends, key=lambda k: dist[k])
    else:
        tip = max(prev, key=lambda k: dist[k])
    chain = []
    k = tip
    while prev[k] is not None:
        k0, i = prev[k]
        a, b, layer = segs[i]
        chain.append((pts[k0], pts[k], layer))
        k = k0
    return chain[::-1]


def fine(paths: list[np.ndarray], ds: float = 0.05e-3) -> list[np.ndarray]:
    """Each path cut into pieces no longer than ds.  targetfield.biot_savart takes each segment at its
    midpoint, which is exact only for short ones: the router's tracks run up to 20 mm straight, and
    taken whole they understated Gz's routed copper by a point (9.87 % for 10.88 %)."""
    out = []
    for p in paths:
        p = np.asarray(p, float)
        pts = [p[:1]]
        for a, b in zip(p[:-1], p[1:]):
            n = max(1, int(np.ceil(np.linalg.norm(b - a) / ds)))
            pts.append(a + (b - a) * (np.arange(1, n + 1)[:, None] / n))
        out.append(np.vstack(pts))
    return out


def to3d(chain, board: str, top: bool) -> list[np.ndarray]:
    """Each run of one layer as a polyline in the magnet frame (m), as stack_copper.field maps a board."""
    s = 1.0 if top else -1.0
    out = []
    for a, b, layer in chain:
        h = HEIGHTS[board][layer]
        out.append(np.array([[s * a[1], s * h, a[0]], [s * b[1], s * h, b[0]]]) * 1e-3)
    return fine(out)


def added_copper(board: str, bd: dict, top: bool) -> tuple[list[np.ndarray], dict]:
    """The leads and links of one board, oriented along the series current."""
    pre, els = bd["prefix"], bd["elements"]
    tr = tracks(board)
    pin = lambda k, n: np.asarray(els[k]["pins"][n], dtype=float)
    jobs = [(f"{pre}_IN", None, pin(0, "1"), True)]                          # from the far end into element 1
    if not bd.get("links"):              # Gz's links are stack_copper's own, in its field already
        jobs += [(f"{pre}_N{k}", pin(k - 1, "2"), pin(k, "1"), False) for k in range(1, len(els))]
    jobs += [(f"{pre}_OUT", pin(len(els) - 1, "2"), None, False)]
    paths, lengths = [], {}
    for net, a, b, reverse in jobs:
        if reverse:
            chain = [(q, p, ly) for p, q, ly in net_path(tr[net], b, None)[::-1]]
        else:
            chain = net_path(tr[net], a, b)
        chain = [(p, q, ly) for p, q, ly in chain if max(p[0], q[0]) <= 40.0]   # inside or at the magnet
        lengths[net] = round(sum(float(np.hypot(*(q - p))) for p, q, _ in chain), 2)
        paths += to3d(chain, board, top)
    return paths, lengths


def main() -> None:
    S, cols, P, M, pw = st.setup(False)
    cu = json.loads((ROOT / "results" / "gradient_copper.json").read_text(encoding="ascii"))
    bds = {b: sc.build(b, S, cols, P, M, pw, cu["chosen"][sc.BOARDS[b]["g"]]) for b in sc.BOARDS}
    for b, bd in bds.items():                  # the build reproduces what the footprints were cut from
        for e, rec in zip(bd["elements"], cu["boards"][b]["elements"]):
            for n, xy in rec["pins"].items():
                assert math.dist(e["pins"][n], xy) < 1e-3, (b, rec["name"], n)
            # stack_copper.field runs each element from its pin 1 to its pin 2, as the series chain does
            ps = list(e["paths"].values())
            assert math.dist(ps[0][0], e["pins"]["1"]) < 1e-3 and math.dist(ps[-1][-1], e["pins"]["2"]) < 1e-3, (b, rec["name"])
    out = {"note": "elements (and Gz's drawn links) as stack_copper.field; leads and the other links read from "
                   "the boards, X <= 40 mm; every path cut to 0.05 mm", "gradients": {}}
    for g, (below, above) in sc.HALVES.items():
        base = fine(sc.field(bds[below], False) + sc.field(bds[above], True))
        G0, lin0 = ct.field_check(P, base, g)
        add_b, len_b = added_copper(below, bds[below], False)
        add_t, len_t = added_copper(above, bds[above], True)
        G1, lin1 = ct.field_check(P, base + add_b + add_t, g)
        out["gradients"][f"G{g}"] = {"elements_eta_mT_per_m_per_A": G0 * 1e3, "elements_linearity": lin0,
                                     "laid_out_eta_mT_per_m_per_A": G1 * 1e3, "laid_out_linearity": lin1,
                                     "added_copper_mm": {below: len_b, **({above: len_t} if above != below else {})}}
        print(f"G{g}: elements {G0 * 1e3:.1f} mT/m/A, {lin0 * 100:.2f} % | with the leads and links "
              f"{G1 * 1e3:.1f} mT/m/A, {lin1 * 100:.2f} % | added copper {sum(len_b.values()):.1f} mm per half")
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="ascii")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
