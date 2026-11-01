"""Cut the gradient stack's windings into PCB traces, check them against board rules, and check their
field by Biot-Savart.

    python gradients\\cut_stack_traces.py          (a minute; reads model_gradient_stack.py's cached matrices)

writes ``results/gradient_traces.json`` and ``results/gradient_traces.png``.

Each gradient owns a PAIR of adjacent layers on one board (allocation T4 in model_gradient_stack.py):
Gz 3.88 + 4.08 on wide board 1 (4 layers: the coil's 3.68, and 4.26 left free for leads), Gx 4.29 +
4.48 and Gy 4.66 + 4.85 each on a 2-layer board of its own.  A through via pierces every layer of its
board, and on one 4-layer board 2 each pair's vias land on the other pair's copper (FOREIGN below).
A pair needs no crossover:
0. SOLVE.  A few turns per lobe are coarser than the sheet: Gz's, cut at the usual half step,
   leave Bx 8.9 % off over the water against the sheet's 5 %, and a smoother sheet sheds turns and is
   worse.  What helps is where the turns sit: every layer's turns are one current step apart, but the
   first sits at any phase of the step, so each pair of phases is tried (closed turns, Biot-Savart),
   and the best few are cut into traces; the most efficient whose traces keep 5 % is kept, tightening
   the sheet's own target only if none does.
1. TURNS.  The stream function's contours one current step apart (the step that puts the busiest
   layer's turns at the 0.35 mm pitch), oriented along J.  Phases 0.3-0.7 keep the outermost turn
   inside the keep-in.
2. LOBES.  A chain of nested turns.  Where a turn holds two or more inner turns, each inner chain is a
   lobe of its own; an inner chain of one turn is dropped (its turn cannot reach a via without
   crossing its parent's).
3. VIAS.  A lobe on the inner layer pairs with the lobe of the same circulation above it on the outer
   layer.  Their via sits at the point inside both innermost turns that is farthest from every turn;
   a turn too tight to clear the via's pad is dropped.  A lobe left without a partner (Gz's four small
   lobes on 3.88, which near the water carry half its linearity: 7.6 % without them, 3.6 % with) has
   a via of its own and returns along its ray on the board's free layer (4.26); one of a single turn,
   too small to hold a via, is cut and both its ends go down to the free layer through two vias side
   by side.  On a board with no free layer it is dropped.
4. SPIRALS.  (A turn that comes within a trace and a clearance of itself ends its chain; a spiral whose
   stub or jog does, loses that layer's innermost turn and its via is re-sited.)
   On the inner layer the lobe's turns become a spiral from the outermost turn in to the
   via; on the outer layer, from the via out.  Each turn opens a gap before the point where it crosses
   a ray from the via, and jogs to the next turn there; the gap is what keeps two jogs a trace and a
   clearance apart at that spacing (jog_gap), and no more than a fifth of the turn.  The ray is the one
   that crosses every turn once with the widest spacing ACROSS the turns: it meets them square, at the
   lobe's ends.  Both layers jog along the same ray, so the jogs'
   radial currents, inward on one layer and outward on the other, cancel.
5. DRC.  Trace to trace (other traces, and the same trace once it is NEIGH along itself) >= the
   trace width plus the clearance, centre to centre; every via pad clear of every trace on its own
   layers; the copper inside the board's keep-in; every via clear of the copper on the board's other
   layers (a through via pierces all four), and of the RF coil's footprint on board 1's coil layer.
6. FIELD.  Each gradient's spirals and via barrels, both sides, in series at 1 A, by Biot-Savart at
   the water: efficiency and linearity, against the sheet model and against the closed contours.
   Resistance of 0.20 mm traces, and of traces widened into the room each one has (to its neighbours
   less the clearance, and to the keep-in); the eddy currents of the solution that was cut.
NOT DONE here: the links between a pair's lobes and the leads to the near end (each lobe pair leaves
two outer ends; they are listed per gradient), and the pads where the board's layers meet the leads.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from matplotlib.path import Path as MPath
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from gradients import model_gradient_stack as st  # noqa: E402
from gradients import targetfield as tf  # noqa: E402

OUT = HERE.parent / "results" / "gradient_traces.json"
PNG = HERE.parent / "results" / "gradient_traces.png"
W, CLEAR, T_CU = 0.20e-3, 0.127e-3, 35e-6       # 1 oz traces, 5 mil clearance
VIA_PAD, VIA_DRILL = 0.60e-3, 0.30e-3
VIA_KEEP = VIA_PAD / 2 + CLEAR + W / 2          # via centre to a trace's centreline: 0.527 mm
GAP, NEIGH, DS = 1.6e-3, 1.2e-3, 0.02e-3        # longest jog opening (jog_gap sets each); same-trace
                                                # neighbourhood; resampling step
W_MAX = 1.0e-3                                  # widest trace counted when widening into free room
LINS = (0.05, 0.04, 0.03)                       # sheet linearity targets tried, loosest first
PHASES = (0.3, 0.4, 0.5, 0.6, 0.7)              # each layer's first turn at phase x the current step
COIL_KEEP = (3.745e-3 + 0.3e-3, 10.29e-3 / 2 + 0.3e-3)   # 2929SQ body + 0.3 mm, half extents in x and z
BOARDS = {"1": ("3.68", "3.88", "4.08", "4.26"), "2x": ("4.29", "4.48"), "2y": ("4.66", "4.85")}
BOARD_2_AS_ONE = ("4.29", "4.48", "4.66", "4.85")      # the 4-layer alternative, for its FOREIGN count
PAIRS = {"z": ("3.88", "4.08"), "x": ("4.29", "4.48"), "y": ("4.66", "4.85")}
FREE = {"z": "4.26"}            # a layer on the pair's board free for return leads (board 1)
LEAD_OUT = 0.5e-3               # a return lead ends this far beyond the lobe's outermost turn


# ------------------------------------------------------------------ geometry helpers
def closed(a: np.ndarray) -> np.ndarray:
    return a if np.allclose(a[0], a[-1]) else np.vstack([a, a[:1]])


def signed_area(a: np.ndarray) -> float:
    return 0.5 * float(np.sum(a[:-1, 0] * a[1:, 1] - a[1:, 0] * a[:-1, 1]))


def resample(a: np.ndarray, ds: float = DS) -> tuple[np.ndarray, np.ndarray]:
    """Points every ds along a polyline, and their arc length."""
    seg = np.diff(a, axis=0)
    ln = np.hypot(seg[:, 0], seg[:, 1])
    s = np.concatenate([[0.0], np.cumsum(ln)])
    t = np.arange(0.0, s[-1], ds)
    return np.column_stack([np.interp(t, s, a[:, 0]), np.interp(t, s, a[:, 1])]), t


def boundary_tree(polys):
    pts = np.vstack([resample(p, 0.01e-3)[0] for p in polys])
    return cKDTree(pts)


# ------------------------------------------------------------------ 1-3. turns, lobes, vias
def turns(plane, ci, I, phase=0.5):
    """The layer's contours as closed (x, z) polygons, oriented along J."""
    return [closed(np.column_stack([lp[:, 0], lp[:, 2]])) for lp in tf.contour_loops(plane, ci, I, phase=phase)]


def lobes(loops):
    """Chains of nested turns, each listed outer to inner, and each chain's inner children."""
    n = len(loops)
    paths = [MPath(a) for a in loops]
    area = [abs(signed_area(a)) for a in loops]
    parent = []
    for i in range(n):
        inside = [j for j in range(n) if j != i and area[j] > area[i] and paths[j].contains_point(loops[i][0])]
        parent.append(min(inside, key=lambda j: area[j]) if inside else None)
    kids = {i: [j for j in range(n) if parent[j] == i] for i in range(n)}
    starts = [i for i in range(n) if parent[i] is None or len(kids[parent[i]]) > 1]
    chains = {}
    for i in starts:
        chain = [i]
        while len(kids[chain[-1]]) == 1:
            chain.append(kids[chain[-1]][0])
        chains[i] = chain
    small = {i for i, ch in chains.items() if parent[i] is not None and len(ch) == 1 and not kids[ch[-1]]}
    out, cut_thin = [], 0
    for i, chain in chains.items():
        if i in small:
            continue
        kept = []
        for k in chain:                                       # a thin turn ends the chain: it and all inside
            if thin(loops[k]):
                break
            kept.append(k)
        cut_thin += len(chain) - len(kept)
        if not kept:
            continue
        inner = kids[kept[-1]] if len(kept) == len(chain) else []
        out.append({"loops": [loops[k] for k in kept],
                    "children": [loops[k] for k in inner if k not in small],
                    "sense": math.copysign(1.0, signed_area(loops[chain[0]]))})
    return out, len(small) + cut_thin


def via_site(inner, exclude):
    """The point inside every polygon of ``inner`` and outside every one of ``exclude`` farthest from
    all their edges, and that distance."""
    lo = np.max([p.min(axis=0) for p in inner], axis=0)
    hi = np.min([p.max(axis=0) for p in inner], axis=0)
    if np.any(hi <= lo):
        return None, 0.0
    gx, gz = np.meshgrid(np.arange(lo[0], hi[0], 0.02e-3), np.arange(lo[1], hi[1], 0.02e-3), indexing="ij")
    q = np.column_stack([gx.ravel(), gz.ravel()])
    ok = np.ones(len(q), bool)
    for p in inner:
        ok &= MPath(p).contains_points(q)
    for p in exclude:
        ok &= ~MPath(p).contains_points(q)
    if not ok.any():
        return None, 0.0
    d, _ = boundary_tree(list(inner) + list(exclude)).query(q[ok])
    k = int(np.argmax(d))
    return q[ok][k], float(d[k])


def pair_lobes(la, lb):
    """Pair inner-layer lobes with outer-layer lobes; drop innermost turns until each via clears its pad.
    Returns pairs (turns a, turns b, via, clearance), the turns dropped, and the lobes of each layer
    left without a partner."""
    pairs, dropped, used, alone_a = [], 0, set(), []
    for a in la:
        best = None
        for jb, b in enumerate(lb):
            if jb in used or b["sense"] != a["sense"]:
                continue
            v, d = via_site([a["loops"][-1], b["loops"][-1]], a["children"] + b["children"])
            if v is not None and (best is None or d > best[2]):
                best = (jb, v, d)
        if best is None:
            alone_a.append(a)
            continue
        jb, v, d = best
        b = lb[jb]
        A, B = list(a["loops"]), list(b["loops"])
        while d < VIA_KEEP and len(A) + len(B) > 2:
            # drop the innermost turn of whichever layer's turn is nearer the via
            da = boundary_tree([A[-1]]).query(v)[0] if len(A) > 1 else np.inf
            db = boundary_tree([B[-1]]).query(v)[0] if len(B) > 1 else np.inf
            (A if da <= db else B).pop()
            dropped += 1
            v, d = via_site([A[-1], B[-1]], a["children"] + b["children"])
            if v is None:
                break
        if v is None or d < VIA_KEEP:
            dropped += len(A)
            continue
        used.add(jb)
        pairs.append((A, B, v, d))
    return pairs, dropped, alone_a, [b for jb, b in enumerate(lb) if jb not in used]


def two_via(loop, others):
    """A one-turn lobe with no partner, too small for a via inside: cut it, and take both ends to the
    free layer through two vias side by side on the turn, where they are farthest from every other turn
    on its layer and on the layer the vias pierce.  (path, (via 1, via 2), clearance) or None."""
    sep = VIA_PAD + CLEAR + 0.05e-3
    pts, s = resample(loop, 0.05e-3)
    per = float(np.sum(np.hypot(*np.diff(loop, axis=0).T)))
    if per < 3 * sep:
        return None
    far = cKDTree(np.vstack([resample(o, 0.02e-3)[0] for o in others])) if others else None
    own, own_s = resample(loop, 0.02e-3)
    best = None
    for i in range(len(pts)):
        s2 = (s[i] - sep) % per
        p1, p2 = pts[i], np.array([np.interp(s2, s, pts[:, 0]), np.interp(s2, s, pts[:, 1])])
        d = far.query(np.array([p1, p2]))[0].min() if far is not None else np.inf
        for q, sq in ((p1, s[i]), (p2, s2)):           # the turn itself, away from the via's own stub
            arc = np.abs((own_s - sq + per / 2) % per - per / 2)
            m = arc > VIA_PAD
            if m.any():
                d = min(d, float(np.hypot(*(own[m] - q).T).min()))
        if best is None or d > best[0]:
            best = (d, i, p1, p2)
    d, i, p1, p2 = best
    if d < VIA_KEEP:
        return None
    ring = np.vstack([loop[:-1], loop[:-1]])
    rr, rs = resample(ring, 0.01e-3)                # points, arc length
    path = rr[(rs >= s[i]) & (rs <= s[i] + per - sep)]
    return np.vstack([p1, path, p2]), (p1, p2), d


def single(lobe):
    """A lobe with no partner: its via (inside its innermost turn, clear of its children), dropping
    innermost turns until the pad clears.  None if none is left."""
    L = list(lobe["loops"])
    while L:
        v, d = via_site([L[-1]], lobe["children"])
        if v is not None and d >= VIA_KEEP:
            return L, v, d
        L.pop()
    return None


# ------------------------------------------------------------------ 4. spirals
def ray_cross(loop, v, d):
    """(segment index, point, crossings) where the ray v + t d, t > 0, first crosses the loop; None if it
    does not."""
    p0, p1 = loop[:-1], loop[1:]
    e = p1 - p0
    den = e[:, 0] * d[1] - e[:, 1] * d[0]
    with np.errstate(divide="ignore", invalid="ignore"):
        w = p0 - v
        t = (e[:, 0] * w[:, 1] - e[:, 1] * w[:, 0]) / den        # along the ray
        u = (d[0] * w[:, 1] - d[1] * w[:, 0]) / den              # along the segment
    ok = np.isfinite(t) & (t > 0) & (u >= 0) & (u < 1)
    if not ok.any():
        return None
    k = int(np.argmin(np.where(ok, t, np.inf)))
    return k, v + t[k] * d, int(ok.sum())


def crossing_sine(loop, d, k):
    """|sin| of the angle between the ray and the turn where it crosses: spacing along the ray times this
    is the spacing across the turns."""
    e = loop[k + 1] - loop[k]
    return abs(d[0] * e[1] - d[1] * e[0]) / float(np.hypot(*e))


def gaps_across(loops, v, d):
    """Distance from the via to each turn along the ray, and the spacing ACROSS the turns between
    consecutive ones (the smaller of the two crossings' |sin|): None if a turn is not crossed once."""
    hits = [ray_cross(lp, v, d) for lp in loops]
    if any(h is None or h[2] != 1 for h in hits):
        return None
    r = [float(np.hypot(*(h[1] - v))) for h in hits]
    sn = [crossing_sine(lp, d, h[0]) for lp, h in zip(loops, hits)]
    return r, sn


def best_ray(loops, v):
    """The direction (of 64) in which every turn crosses once, with the widest least spacing ACROSS the
    turns, counting the via's stub (a ray meeting them obliquely sees them farther apart than they are)."""
    best = None
    for ang in np.linspace(0, 2 * math.pi, 64, endpoint=False):
        d = np.array([math.cos(ang), math.sin(ang)])
        g = gaps_across(loops, v, d)
        if g is None:
            continue
        r, sn = g
        o = np.argsort(r)
        across = [abs(r[o[i + 1]] - r[o[i]]) * min(sn[o[i]], sn[o[i + 1]]) for i in range(len(o) - 1)]
        score = min(across + [r[o[0]] * sn[o[0]]])
        if best is None or score > best[0]:
            best = (score, d)
    return None if best is None else best[1]


def crowds_itself(path):
    """True if an open trace comes within a trace and a clearance of itself, NEIGH or more along it."""
    q, s = resample(path)
    return any(abs(s[i] - s[j]) > NEIGH for i, j in cKDTree(q).query_pairs(W + CLEAR))


def thin(loop):
    """True if the turn comes within a trace and a clearance of itself (two points farther apart along
    it than NEIGH): a pinched or crescent turn that no single trace can follow."""
    q, s = resample(loop)
    per = s[-1]
    for i, j in cKDTree(q).query_pairs(W + CLEAR):
        a = abs(s[i] - s[j])
        if min(a, per - a) > NEIGH:
            return True
    return False


def open_at(loop, v, d, gap):
    """The loop started where the ray crosses it and stopped ``gap`` short of that point, along J."""
    k, x0, _ = ray_cross(loop, v, d)
    ring = np.vstack([x0, loop[k + 1:-1], loop[:k + 1], x0])
    pts, s = resample(ring, 0.01e-3)
    return np.vstack([x0, pts[(s > 0) & (s < s[-1] - gap)]])


def jog_gap(dr, perimeter):
    """Two consecutive jogs run dr * gap / hypot(gap, dr) apart: the gap that keeps them a trace and a
    clearance apart, with 20 % to spare, but no more than a fifth of the turn (a longer one cuts across
    a small turn)."""
    need = W + CLEAR
    g = 1.2 * dr * need / math.sqrt(dr * dr - need * need) if dr > 1.05 * need else GAP
    return float(np.clip(g, 0.3e-3, min(GAP, 0.2 * perimeter)))


def spiral(loops_outer_to_inner, v, d, inward: bool):
    """One trace: in from the outermost turn to the via (inward), or out from the via (outward)."""
    order = loops_outer_to_inner if inward else loops_outer_to_inner[::-1]
    r, sn = gaps_across(order, v, d)
    parts = []
    for k, lp in enumerate(order):
        if k + 1 < len(order):
            dr = abs(r[k] - r[k + 1]) * min(sn[k], sn[k + 1])
        else:
            dr = r[k] * sn[k] if inward else GAP                # the stub to the via; the outer end
        parts.append(open_at(lp, v, d, jog_gap(dr, float(np.sum(np.hypot(*np.diff(lp, axis=0).T))))))
    path = np.vstack(parts)                                   # consecutive parts joined by straight jogs
    return np.vstack([path, v]) if inward else np.vstack([v, path])


# ------------------------------------------------------------------ 5. DRC
def drc_layer(paths, vias, keep_x, keep_z):
    """paths: traces on one layer; vias: (x, z) of every via on the board.  Clearances in metres."""
    pts, owner, arc = [], [], []
    for i, p in enumerate(paths):
        q, s = resample(p)
        pts.append(q); owner.append(np.full(len(q), i)); arc.append(s)
    if not pts:
        return {"traces": 0}
    pts, owner, arc = np.vstack(pts), np.concatenate(owner), np.concatenate(arc)
    tree = cKDTree(pts)
    bad = []
    for i, j in tree.query_pairs(W + CLEAR):
        if owner[i] != owner[j] or abs(arc[i] - arc[j]) > NEIGH:
            bad.append((i, j))
    # least spacing found, edge to edge
    dmin = np.inf
    for i, j in tree.query_pairs(0.6e-3):
        if owner[i] != owner[j] or abs(arc[i] - arc[j]) > NEIGH:
            dmin = min(dmin, float(np.hypot(*(pts[i] - pts[j]))))
    # via pads: every trace point except the via's own stub
    via_bad, via_min = 0, np.inf
    for v in vias:
        d = np.hypot(*(pts - v).T)
        stub = d < 0.0                                            # no exemption by default
        for i, p in enumerate(paths):
            if np.allclose(p[-1], v) or np.allclose(p[0], v):
                stub |= (owner == i) & (np.abs(arc - (arc[owner == i].max() if np.allclose(p[-1], v) else 0.0)) < VIA_PAD)
        dd = d[~stub]
        if len(dd):
            via_min = min(via_min, float(dd.min()))
            via_bad += int(dd.min() < VIA_KEEP)
    edge_x = keep_x - (np.abs(pts[:, 0]).max() + W / 2)
    edge_z = keep_z - (np.abs(pts[:, 1]).max() + W / 2)
    return {"traces": len(paths), "length_mm": float(sum(np.sum(np.hypot(*np.diff(p, axis=0).T)) for p in paths) * 1e3),
            "spacing_violations": len(bad), "least_gap_mm": (dmin - W) * 1e3 if np.isfinite(dmin) else None,
            "bad_points_mm": [list(map(float, pts[i] * 1e3)) for i, _ in bad[:5]],
            "via_pad_violations": via_bad, "least_via_to_trace_mm": via_min * 1e3 - (W / 2 + VIA_PAD / 2) * 1e3,
            "edge_margin_x_mm": edge_x * 1e3, "edge_margin_z_mm": edge_z * 1e3}


def foreign_vias(vias, paths):
    """Vias that land within VIA_KEEP of copper on a layer they do not belong to."""
    if not paths or not vias:
        return 0, None
    tree = cKDTree(np.vstack([resample(p)[0] for p in paths]))
    d = tree.query(np.array(vias))[0]
    return int(np.sum(d < VIA_KEEP)), float(d.min() * 1e3)


# ------------------------------------------------------------------ 6. field
def field_check(P, paths3d, g):
    B = tf.biot_savart(P, paths3d, 1.0)
    i = "xyz".index(g)
    G = np.polyfit(P[:, i], B[:, 0], 1)[0]
    dev = B[:, 0] - G * P[:, i]
    span = tf.R_S if g != "z" else tf.Z_S
    return abs(G), float(np.max(np.abs(dev - dev.mean())) / (abs(G) * span))


def widened_R(paths3d):
    """Resistance of the traces widened into the room each has: to its nearest neighbour on its layer
    (another trace, or itself NEIGH along) less the clearance, and to the keep-in; W to W_MAX."""
    by_layer = {}
    for p in paths3d:
        for y in np.unique(np.round(p[:, 1], 7)):
            q = p[np.isclose(p[:, 1], y)][:, [0, 2]]
            by_layer.setdefault(round(float(y), 7), []).append(q)
    R = 0.0
    for paths in by_layer.values():
        pts, owner, arc = [], [], []
        for i, q in enumerate(paths):
            r, s = resample(q)
            pts.append(r); owner.append(np.full(len(r), i)); arc.append(s)
        pts, owner, arc = np.vstack(pts), np.concatenate(owner), np.concatenate(arc)
        tree = cKDTree(pts)
        room = np.full(len(pts), W_MAX + CLEAR)
        for i, j in tree.query_pairs(W_MAX + CLEAR):
            if owner[i] != owner[j] or abs(arc[i] - arc[j]) > NEIGH:
                d = float(np.hypot(*(pts[i] - pts[j])))
                room[i] = min(room[i], d); room[j] = min(room[j], d)
        edge = 2 * np.minimum(st.X_WIDE - np.abs(pts[:, 0]), st.L / 2 - np.abs(pts[:, 1]))
        w = np.clip(np.minimum(room - CLEAR, edge), W, W_MAX)
        R += float(np.sum(tf.RHO_CU * DS / (w * T_CU)))
    return R


def cut(la, lb, sp, cs, I, phases, free=None):
    """Both sides of one gradient: its traces in 3-D, the closed turns, per-layer paths and vias, and a
    summary.  With a free layer, a lobe left without a partner spirals to a via and returns along its
    ray on the free layer; without one it is dropped."""
    paths3d, closed3d, layers, info = [], [], {}, {}
    for side in (True, False):
        pa, pb = sp[(f"L{la}", side)], sp[(f"L{lb}", side)]
        ta, tb = turns(pa, cs[(pa.name, side)], I, phases[0]), turns(pb, cs[(pb.name, side)], I, phases[1])
        closed3d += [np.column_stack([lp[:, 0], np.full(len(lp), pl.y), lp[:, 1]]) for pl, tt in ((pa, ta), (pb, tb)) for lp in tt]
        (lo_a, sm_a), (lo_b, sm_b) = lobes(ta), lobes(tb)
        pairs, dropped, alone_a, alone_b = pair_lobes(lo_a, lo_b)
        singles, rings = [], []
        for ly, pl, alone, same, pierced in ((la, pa, alone_a, ta, tb), (lb, pb, alone_b, tb, ta)):
            for lobe in alone:
                s_ = single(lobe) if free else None
                if s_ is not None:
                    singles.append((ly, pl, *s_))
                    dropped += len(lobe["loops"]) - len(s_[0])
                    continue
                r_ = None
                if free and len(lobe["loops"]) == 1 and not lobe["children"]:
                    r_ = two_via(lobe["loops"][0], [x for x in same if x is not lobe["loops"][0]] + list(pierced))
                if r_ is None:
                    dropped += len(lobe["loops"])
                else:
                    rings.append((ly, pl, *r_))
        key = "+y" if side else "-y"
        clear = [d for *_, d in pairs] + [s_[-1] for s_ in singles] + [r_[-1] for r_ in rings]
        info[key] = {"turns": len(ta) + len(tb),
                     "turns_kept": sum(len(A) + len(B) for A, B, _, _ in pairs) + sum(len(s_[2]) for s_ in singles) + len(rings),
                     "turns_dropped": dropped + sm_a + sm_b, "lobe_pairs": len(pairs), "single_lobes_with_lead": len(singles),
                     "one_turn_lobes_with_two_vias": len(rings),
                     "outer_ends_to_link": 2 * (len(pairs) + len(singles) + len(rings)),
                     "least_via_clearance_mm": min(clear) * 1e3 if clear else None, "no_ray": 0}
        for ly, pl, L, v, _ in singles:
            d = best_ray(L, v)
            if d is None:
                info[key]["no_ray"] += 1
                continue
            sl = spiral(L, v, d, True)                        # in along J to the via
            r_out = float(np.hypot(*(ray_cross(L[0], v, d)[1] - v))) + LEAD_OUT
            lead = np.vstack([v, v + r_out * d])              # and back out along the ray on the free layer
            if ly == lb:                                      # an outer-layer lobe runs out from its via
                sl = spiral(L, v, d, False)
                lead = lead[::-1]
            layers.setdefault((ly, side), ([], []))[0].append(sl)
            layers[(ly, side)][1].append(v)
            layers.setdefault((free, side), ([], []))[0].append(lead)
            layers[(free, side)][1].append(v)
            yf = (1 if side else -1) * float(free) * 1e-3
            s3 = np.column_stack([sl[:, 0], np.full(len(sl), pl.y), sl[:, 1]])
            l3 = np.column_stack([lead[:, 0], np.full(len(lead), yf), lead[:, 1]])
            paths3d.append(np.vstack([s3, l3]) if ly == la else np.vstack([l3, s3]))
        for ly, pl, path, (v1, v2), _ in rings:
            layers.setdefault((ly, side), ([], []))[0].append(path)
            layers[(ly, side)][1].extend([v1, v2])
            layers.setdefault((free, side), ([], []))[1].extend([v1, v2])
            yf = (1 if side else -1) * float(free) * 1e-3
            p3 = np.column_stack([path[:, 0], np.full(len(path), pl.y), path[:, 1]])
            paths3d.append(np.vstack([[v1[0], yf, v1[1]], p3, [v2[0], yf, v2[1]]]))
        for A, B, v, _ in pairs:
            A, B = list(A), list(B)
            while True:                                       # a stub or jog too near its own trace:
                d = best_ray(A + B, v)                        # drop that layer's innermost turn, re-site
                if d is None:
                    break
                sa, sb = spiral(A, v, d, True), spiral(B, v, d, False)
                bad_a, bad_b = crowds_itself(sa), crowds_itself(sb)
                if not (bad_a or bad_b) or len(A) + len(B) <= 2:
                    break
                (A if bad_a and len(A) > 1 else B).pop()
                info[key]["turns_kept"] -= 1
                info[key]["turns_dropped"] += 1
                v, _ = via_site([A[-1], B[-1]], [])
                if v is None:
                    d = None
                    break
            if d is None:
                info[key]["no_ray"] += 1
                continue
            for ly, s_ in ((la, sa), (lb, sb)):
                layers.setdefault((ly, side), ([], []))[0].append(s_)
                layers[(ly, side)][1].append(v)
            paths3d.append(np.vstack([np.column_stack([sa[:, 0], np.full(len(sa), pa.y), sa[:, 1]]),
                                      np.column_stack([sb[:, 0], np.full(len(sb), pb.y), sb[:, 1]])]))
    return paths3d, closed3d, layers, info


def unique(vias):
    """Vias by position: a via shared by two layers' lists is one via."""
    out = []
    for v in vias:
        if not any(np.allclose(v, o, atol=1e-7) for o in out):
            out.append(v)
    return out


def errors(r):
    """Rule violations.  A via over the coil's body (board 1's coil layer) is a WARNING: tented, it sits
    0.04 mm above the coil's top; it must clear the coil's pads, at its ends, which are not modelled."""
    return (r.get("spacing_violations", 0) + r.get("via_pad_violations", 0) + r.get("foreign_vias_on_copper", 0)
            + int(r.get("edge_margin_x_mm", 1) < 0) + int(r.get("edge_margin_z_mm", 1) < 0))


def main() -> None:
    S, cols, P, M, pw = st.setup(True)
    need = st.needs()
    sheet = tf.Perimeter(inset=st.EDDY_INSET, K=48, N=80, name="eddy")
    E = st.cached("eddy2", json.dumps([st.EDDY_INSET, st.L, st.LAM_MIN, tf.XA, tf.YA, tf.XB, tf.YB]),     # as the stack's
                  lambda: {"At": sheet.field_matrix(P), "Ag": st.galerkin_rows([sheet], 0.35e-3, 0.7e-3, 0.0, st.LAM_MIN),
                           "Ac": st.galerkin_rows([sheet], 0.35e-3, 0.7e-3, 0.5, st.LAM_MIN)})
    eddy = st.Eddy(E["At"], E["Ag"], E["Ac"], sheet.pw.ravel())
    res = {"rules": {"trace_mm": W * 1e3, "clearance_mm": CLEAR * 1e3, "copper_um": T_CU * 1e6, "via_pad_mm": VIA_PAD * 1e3,
                     "via_drill_mm": VIA_DRILL * 1e3, "jog_gap_mm": GAP * 1e3, "widest_trace_mm": W_MAX * 1e3,
                     "copper_keep_in_mm": [st.X_WIDE * 1e3, st.L / 2 * 1e3]},
           "boards": BOARDS, "gradients": {}}
    all_layers = {}
    for g, (la, lb) in PAIRS.items():
        use = [la, lb]
        idx = np.concatenate([cols[n] for n in use])
        surfs = [p for n in use for p in S[n]]
        b, span = tf.target_rhs(g, P)
        tried, best = [], None
        for lin in LINS:
            c = tf.solve(M["At"][:, idx], b, pw[idx], span, lin=lin)
            if c is None:
                break
            eta, R, need_ = tf.winding(surfs, c)
            I = max(need_)                                    # A per T/m: one turn per current step
            cs = dict(zip([(s.name, s.y > 0) for s in surfs], tf.split(surfs, c)))
            sp = {(s.name, s.y > 0): s for s in surfs}
            ranked = []
            for ph in [(a, b_) for a in PHASES for b_ in PHASES]:
                loops = [lp for s in surfs for lp in tf.contour_loops(s, cs[(s.name, s.y > 0)], I,
                                                                      phase=ph[0] if s.name == f"L{la}" else ph[1])]
                ranked.append((field_check(P, loops, g)[1], ph))
            ranked.sort()
            for linc_, ph in ranked[:4]:
                paths3d, closed3d, layers, info = cut(la, lb, sp, cs, I, ph, FREE.get(g))
                Gw, linw = field_check(P, paths3d, g)
                tried.append({"target": lin, "phases": ph, "eta_sheet": eta * 1e3, "linearity_closed": linc_,
                              "eta_traces": Gw * 1e3, "linearity_traces": linw})
                print(f"G{g} target {lin * 100:.0f} %, phases {ph}: sheet {eta * 1e3:.1f}; closed turns {linc_ * 100:.1f} %, "
                      f"traces {Gw * 1e3:.1f} mT/m/A ({linw * 100:.1f} %)", flush=True)
                if linw <= tf.LIN and (best is None or Gw > best[0]):
                    best = (Gw, lin, ph, c, eta, R, I, paths3d, closed3d, layers, info, linw)
            if best is not None:
                break
        if best is None:
            raise SystemExit(f"G{g}: no traces within {tf.LIN * 100:.0f} %")
        Gw, lin, ph, c, eta, R, I, paths3d, closed3d, layers, info, linw = best
        Gc, linc = field_check(P, closed3d, g)
        e = eddy.respond(M["Ag"][:, idx] @ c)
        j = st.judge(P, g, span, eta, M["At"][:, idx] @ c, E["At"] @ e,
                     np.linalg.norm(M["Ac"][:, idx] @ c), np.linalg.norm(M["Ac"][:, idx] @ c + E["Ac"] @ e))
        length = sum(float(np.sum(np.linalg.norm(np.diff(p, axis=0), axis=1))) for p in paths3d)
        R_tr, R_wide = tf.RHO_CU * length / (W * T_CU), widened_R(paths3d)
        A_need = need[g] / Gw
        info.update({"layers": use, "linearity_target": lin, "phases": ph, "tried": tried, "turn_step_A_per_T_per_m": I,
                     "eta_sheet_mT_per_m_per_A": eta * 1e3, "R_sheet_model_ohm": R,
                     "eta_closed_turns_mT_per_m_per_A": Gc * 1e3, "linearity_closed_turns": linc,
                     "eta_traces_mT_per_m_per_A": Gw * 1e3, "linearity_traces": linw,
                     "T_per_m_at_cap": Gw * st.I_CAP, "need_T_per_m": need[g],
                     "trace_length_m": length, "R_traces_0p20_ohm": R_tr, "R_traces_widened_ohm": R_wide,
                     "A_at_need": A_need, "W_at_need_0p20": A_need ** 2 * R_tr, "W_at_need_widened": A_need ** 2 * R_wide,
                     "J_at_need_A_per_mm2": A_need / (W * T_CU) / 1e6,
                     "adiabatic_K_per_ms_at_need": tf.RHO_CU * (A_need / (W * T_CU)) ** 2 * 1e-3 / 3.45e6,
                     "eddy_same_axis": j["eddy_same_axis"], "eddy_cross_axes": j["eddy_cross_axes"],
                     "eddy_nonlinear": j["eddy_nonlinear"], "eddy_check_Bn_left": j["Bn_left_after_eddy"]})
        res["gradients"][f"G{g}"] = info
        all_layers.update(layers)
        print(f"  -> G{g} on {la}+{lb}: {Gw * 1e3:.1f} mT/m/A ({linw * 100:.1f} %), {Gw * st.I_CAP:.2f} T/m at the cap "
              f"(needs {need[g]:.2f}); R {R_tr:.2f} ohm at 0.20 mm, {R_wide:.2f} widened (sheet {R:.2f}); {A_need:.2f} A, "
              f"{A_need ** 2 * R_wide:.1f} W at need; eddy {j['eddy_same_axis'] * 100:+.0f} % own axis, "
              f"{j['eddy_nonlinear'] * 100:.1f} % nonlinear; "
              + "; ".join(f"{k}: {info[k]['turns_kept']}/{info[k]['turns']} turns, {info[k]['lobe_pairs']} lobe pairs"
                          for k in ("+y", "-y"))
              + (f"; per side, {info['+y']['single_lobes_with_lead']} lone lobes return on {FREE[g]} and "
                 f"{info['+y']['one_turn_lobes_with_two_vias']} one-turn lobes go down to it" if g in FREE else ""), flush=True)
    # DRC, board by board, both sides
    res["drc"], total, warn = {}, 0, 0
    for bname, lys in BOARDS.items():
        for side in (True, False):
            vias_b = unique([v for ly in lys for v in all_layers.get((ly, side), ([], []))[1]])
            for ly in lys:
                paths, own = all_layers.get((ly, side), ([], []))
                r = drc_layer(paths, own, st.X_WIDE, st.L / 2)
                foreign = [v for v in vias_b if not any(np.allclose(v, o) for o in own)]
                r["foreign_vias_on_copper"], r["least_foreign_via_to_trace_mm"] = foreign_vias(foreign, paths)
                if ly == "3.68":
                    r["vias_over_coil_body_warning"] = int(sum(abs(v[0]) < COIL_KEEP[0] and abs(v[1]) < COIL_KEEP[1] for v in vias_b))
                    warn += r["vias_over_coil_body_warning"]
                key = f"board {bname} layer {ly} {'+y' if side else '-y'}"
                res["drc"][key] = r
                total += errors(r)
                if side:
                    gap = r.get("least_gap_mm")
                    gap_s = "-" if gap is None else f"{gap:.3f}"
                    print(f"  {key}: {r.get('traces', 0)} traces, {r.get('length_mm', 0):.0f} mm, least gap {gap_s} mm, "
                          f"spacing {r.get('spacing_violations', 0)}, via pads {r.get('via_pad_violations', 0)}, foreign vias "
                          f"{r['foreign_vias_on_copper']}, edge margin {r.get('edge_margin_x_mm', float('nan')):.3f} / "
                          f"{r.get('edge_margin_z_mm', float('nan')):.3f} mm", flush=True)
    # the 4-layer alternative for board 2: how many vias would land on the other pair's copper
    alt = 0
    for side in (True, False):
        vias_b = unique([v for ly in BOARD_2_AS_ONE for v in all_layers.get((ly, side), ([], []))[1]])
        for ly in BOARD_2_AS_ONE:
            paths, own = all_layers.get((ly, side), ([], []))
            alt += foreign_vias([v for v in vias_b if not any(np.allclose(v, o) for o in own)], paths)[0]
    res["board_2_as_one_4_layer_foreign_vias"] = alt
    res["drc_errors"], res["drc_warnings_vias_over_coil"] = total, warn
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"DRC errors: {total}; warnings: {warn} vias over the coil's body (board 2 as one 4-layer board would put "
          f"{alt} vias on the other pair's copper)")
    draw(all_layers)
    print("wrote", OUT, PNG)


def draw(drawn):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle
    lys = [ly for g in "zxy" for ly in PAIRS[g]]
    fig, axs = plt.subplots(3, 2, figsize=(17, 11), dpi=110)
    for ax, ly in zip(axs.ravel(), lys):
        paths, vias = drawn.get((ly, True), ([], []))
        ax.add_patch(Rectangle((-st.L / 2 * 1e3, -st.X_WIDE * 1e3), st.L * 1e3, 2 * st.X_WIDE * 1e3, fill=False, ec="0.6", ls="--", lw=0.8))
        for i, p in enumerate(paths):
            ax.plot(p[:, 1] * 1e3, p[:, 0] * 1e3, lw=0.7, color=plt.cm.tab10(i % 10))
        for v in vias:
            ax.add_patch(Circle((v[1] * 1e3, v[0] * 1e3), VIA_PAD / 2 * 1e3, fc="0.2", ec="none"))
        g = next(k for k, v in PAIRS.items() if ly in v)
        ax.set_title(f"G{g}, layer y = +{ly} mm ({'in to the via' if ly == PAIRS[g][0] else 'out from the via'}); "
                     f"{len(paths)} traces", fontsize=9)
        ax.set_aspect("equal"); ax.set_xlim(-25, 25); ax.set_ylim(-9, 9)
        ax.set_xlabel("z (mm)"); ax.set_ylabel("x (mm)")
    fig.suptitle("The stack's traces (allocation T4, +y side): 0.20 mm traces at >= 0.35 mm pitch, vias (dark) "
                 "joining each lobe's two layers; dashed: the copper keep-in", fontsize=10)
    fig.tight_layout()
    fig.savefig(PNG)


if __name__ == "__main__":
    main()
