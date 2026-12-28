"""Where a board's traces lose their return path, detour, or run beside one another.

Reads a built .kicad_pcb (KiCad's Python) and measures, for every routed net:
  length against the straight-line distance between its pads, the layers and the number of vias;
  over how much of it the nearest plane (F.Cu: In1, B.Cu: In2) is missing, and how many times it crosses from one plane net
  to another;
  the distance from each of its vias to the nearest ground via of the same ground (the return current changes plane there);
For four-layer boards with planes only on the inner layers (v1 and v1.5; the v2 AFE has traces inside and is refused).
And for every pair of nets on one layer, the length over which they run within --gap mm of each other, edge to edge.
Supply and ground nets have their planes; for them it lists each trace over 5 mm on one layer (a stub to a via is 1 to 3 mm), and
for every supply pin of an integrated circuit the nearest capacitor on that supply, pad centre to pad centre.

    "C:/Program Files/KiCad/10.0/bin/python.exe" tools/emi_audit.py kicad/NMR_v15_AFE/NMR_v15_AFE.kicad_pcb [--json out.json]
"""

from __future__ import annotations

import argparse
import collections
import json
import math

import pcbnew as pn

STEP = 0.25                                   # sampling along a trace, mm
PLANE = {"F.Cu": "In1.Cu", "B.Cu": "In2.Cu"}


def mst(points) -> float:
    """Length of the shortest tree over the pads: what the net needs at least."""
    pts, total = list(points), 0.0
    if len(pts) < 2:
        return 0.0
    seen, rest = [pts[0]], pts[1:]
    while rest:
        d, p = min((min(math.dist(p, q) for q in seen), p) for p in rest)
        total += d
        seen.append(p)
        rest.remove(p)
    return total


def seg_dist(p, a, b) -> float:
    (x, y), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) or 1.0)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


def audit(path: str, gap: float = 0.6) -> dict:
    b = pn.LoadBoard(path)
    box = b.GetBoardEdgesBoundingBox()
    ox, oy = box.GetLeft() / 1e6, box.GetTop() / 1e6
    ox, oy = round(ox, 1), round(oy, 1)
    xy = lambda v: (v.x / 1e6 - ox, v.y / 1e6 - oy)
    short = lambda n: n.rsplit("/", 1)[-1]
    fills = collections.defaultdict(list)
    for z in b.Zones():
        if z.GetIsRuleArea():
            continue
        for lid in z.GetLayerSet().Seq():
            fills[b.GetLayerName(lid)].append((short(z.GetNetname()), z.GetFilledPolysList(lid)))

    def plane_at(layer, p):
        v = pn.VECTOR2I(int((p[0] + ox) * 1e6), int((p[1] + oy) * 1e6))
        for net, poly in fills[layer]:
            if poly.Contains(v):
                return net
        return None

    pads, segs, vias = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.GetNetname():
                pads[short(p.GetNetname())].append(xy(p.GetPosition()))
                if p.GetAttribute() == pn.PAD_ATTRIB_PTH and short(p.GetNetname()).startswith("GND"):
                    vias[short(p.GetNetname())].append(xy(p.GetPosition()))
    for t in b.GetTracks():
        n = short(t.GetNetname())
        if t.GetClass() == "PCB_VIA":
            vias[n].append(xy(t.GetPosition()))
        else:
            segs[n].append((b.GetLayerName(t.GetLayer()), xy(t.GetStart()), xy(t.GetEnd()), t.GetWidth() / 1e6))
    inside = sorted({s[0] for ss in segs.values() for s in ss} - set(PLANE))
    if inside:
        raise SystemExit(f"{path}: traces on {inside}: this audit knows only F.Cu over In1 and B.Cu over In2")
    planes = {net for lst in fills.values() for net, _ in lst}
    out = {}
    for n, ss in segs.items():
        if n in planes:
            continue
        length = collections.Counter()
        none, cross, where = 0.0, 0, []
        for layer, p, q, w in ss:
            L = math.dist(p, q)
            length[layer] += L
            k = max(1, int(L / STEP))
            last = "start"
            for i in range(k + 1):
                pt = (p[0] + (q[0] - p[0]) * i / k, p[1] + (q[1] - p[1]) * i / k)
                net = plane_at(PLANE[layer], pt)
                if net is None:
                    none += L / (k + 1)
                    continue
                if last not in ("start", net):
                    cross += 1
                    where.append((layer, round(pt[0], 1), round(pt[1], 1), last, net))
                last = net
        grounds = [v for g in vias if g.startswith("GND") for v in vias[g]]
        far = sorted(((round(min(math.dist(v, g) for g in grounds), 1), round(v[0], 1), round(v[1], 1)) for v in vias.get(n, ())), reverse=True)
        out[n] = {"length": round(sum(length.values()), 1), "need": round(mst(pads[n]), 1), "back": round(length["B.Cu"], 1),
                  "vias": len(vias.get(n, ())), "no_plane": round(none, 1), "crossings": cross, "where": where, "ground_via": far[:3]}
    return {"nets": out, "pairs": side_by_side(segs, planes, gap), "supply_traces": supply_traces(segs, planes), "bypass": bypass(b, planes)}


def supply_traces(segs, planes, limit: float = 5.0) -> list:
    """The pieces of trace of the plane nets, joined end to end on one layer, that are longer than ``limit``."""
    out = []
    for n in sorted(planes & set(segs)):
        rest = list(segs[n])
        while rest:
            group, grew = [rest.pop()], True
            while grew:
                near = [s for s in rest if any(s[0] == g[0] and min(math.dist(a, c) for a in s[1:3] for c in g[1:3]) < 0.01 for g in group)]
                rest = [s for s in rest if s not in near]
                group += near
                grew = bool(near)
            length = sum(math.dist(s[1], s[2]) for s in group)
            if length > limit:
                xs, ys = [p[0] for s in group for p in s[1:3]], [p[1] for s in group for p in s[1:3]]
                out.append({"net": n, "layer": group[0][0], "length": round(length, 1),
                            "box": [round(v, 1) for v in (min(xs), min(ys), max(xs), max(ys))]})
    return out


def bypass(b, planes) -> dict:
    """{"U_TX.8": [net, nearest capacitor, distance]} for the supply pins of the integrated circuits."""
    caps = [(p.GetNetname(), p.GetPosition(), f.GetReference()) for f in b.GetFootprints() if f.GetReference().startswith("C_") for p in f.Pads()]
    out = {}
    for f in b.GetFootprints():
        for p in f.Pads() if f.GetReference().startswith("U_") else ():
            n = p.GetNetname()
            if n.rsplit("/", 1)[-1] in planes and "GND" not in n:
                near = [(math.hypot(q.x - p.GetPosition().x, q.y - p.GetPosition().y) / 1e6, r) for m, q, r in caps if m == n]
                if near:
                    d, r = min(near)
                    key = f"{f.GetReference()}.{p.GetNumber()}"
                    if key not in out or d < out[key][2]:
                        out[key] = [n.rsplit("/", 1)[-1], r, round(d, 1)]
    return dict(sorted(out.items()))


def side_by_side(segs, planes, gap: float) -> dict:
    pairs = collections.Counter()
    items = [(n, s) for n, ss in segs.items() if n not in planes for s in ss]
    for i, (n, (layer, p, q, w)) in enumerate(items):
        L = math.dist(p, q)
        k = max(1, int(L / STEP))
        for m, (la, a, c, u) in items:
            if m == n or la != layer:
                continue
            reach = gap + (w + u) / 2
            if min(p[0], q[0]) - reach > max(a[0], c[0]) or max(p[0], q[0]) + reach < min(a[0], c[0]) \
                    or min(p[1], q[1]) - reach > max(a[1], c[1]) or max(p[1], q[1]) + reach < min(a[1], c[1]):
                continue
            hit = sum(seg_dist((p[0] + (q[0] - p[0]) * (j + .5) / k, p[1] + (q[1] - p[1]) * (j + .5) / k), a, c) < reach for j in range(k))
            pairs[tuple(sorted((n, m))) + (layer,)] += hit * L / k / 2
    return {" ".join(k): round(v, 1) for k, v in pairs.items() if v >= 2.0}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("--gap", type=float, default=0.6)
    ap.add_argument("--json")
    a = ap.parse_args()
    r = audit(a.board, a.gap)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(r, f, indent=1)
    print(f"{'net':16s} {'mm':>6s} {'need':>6s} {'back':>6s} {'vias':>4s} {'none':>5s} {'cross':>5s}  farthest ground via (mm, x, y)")
    for n, d in sorted(r["nets"].items(), key=lambda kv: -kv[1]["length"]):
        print(f"{n:16s} {d['length']:6.1f} {d['need']:6.1f} {d['back']:6.1f} {d['vias']:4d} {d['no_plane']:5.1f} {d['crossings']:5d}  {d['ground_via'][:2]}")
        for w in d["where"]:
            print("      crosses", *w)
    print("side by side:")
    for k, v in sorted(r["pairs"].items(), key=lambda kv: -kv[1]):
        print(f"  {v:6.1f} mm  {k}")
    print("supply traces over 5 mm:")
    for t in r["supply_traces"]:
        print("  ", t)
    print("nearest capacitor to each supply pin:")
    for k, v in r["bypass"].items():
        print(f"  {k:14s} {v[0]:14s} {v[1]:12s} {v[2]} mm")


if __name__ == "__main__":
    main()
