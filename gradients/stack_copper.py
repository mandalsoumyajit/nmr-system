"""The gradient stack's windings as board copper: each board's winding as ELEMENTS in series, each a
net-tie footprint, for the v2 probe's layout (generate_kicad_v2.py).

    python gradients\\stack_copper.py      -> results/gradient_copper.json and the footprints in
                                            kicad/libraries/NMR_v2_Custom.pretty (about a minute)

The traces are cut_stack_traces.py's (allocation T4, its chosen sheet and phases, read back from
results/gradient_traces.json), with what the layout needs added:

* ELEMENTS.  A lobe pair is one footprint: its inner-layer spiral in to the centre, a plated pad
  there (pin 3, a net of its own), its outer-layer spiral out; pins 1 and 2 are its terminals.  A
  one-turn lobe (board 1 only) is a footprint whose pins 1 and 2 are its two vias down to the link
  layer.  Every element is a net tie over its pins (KiCad accepts the centre pad on its own net:
  tested), so the copper between nodes is the footprint's and every node between elements is a
  schematic net that DRC checks against every other.
* TERMINALS.  A lobe pair's pins 1 and 2 sit on its jog ray beyond both layers' outermost turns
  (pin 2 offset across the ray where the outer spiral ends), and the ray is the best-spaced one whose
  terminals and leads keep a via's clearance from every other copper of the board: other lobes on
  every layer, the coil's pads on board 1's F.Cu, the board's keep-in.
* SERIES ORDER.  Gx's and Gy's by angle about the board's centre from +X; their leads and links are
  routed by the layout.  Gz's (board 1) is gz_series's, and its links are drawn here, on B.Cu (4.26
  mm, which carries nothing else under the magnet): see "Gz's links" below.
* FIELD.  Every path is cut into 0.05 mm pieces before the Biot-Savart sum, whose segments are taken
  at their midpoints (a whole 20 mm track misstated a gradient by a point).

Boards, each in its own top view (KiCad axes, mm): X = z along the bore toward the base, and
  main  board 1 below the coil, F.Cu (3.68) toward it:       Y = -x
  aux   board 1 above the coil, turned over, F.Cu toward it: Y = +x
  gx    board 2x, one design above and below:                Y = -x (from the bottom side's traces)
  gy    board 2y, likewise
Layers: board 1 In1 3.88 (inner), In2 4.08 (outer), B.Cu 4.26 (links); gx F.Cu 4.29, B.Cu 4.48;
gy F.Cu 4.66, B.Cu 4.85.  Gx and Gy are unchanged by the 180-degree turn about the bore, so one
design serves above and below; Gz reverses, so the aux board's copper is the upper side's own.

CHECKED here: every element's copper against itself (a trace and a 5 mil clearance, as
cut_stack_traces.drc_layer), every terminal against the board's other copper, and the series
copper by Biot-Savart against cut_stack_traces' result.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from gradients import cut_stack_traces as ct  # noqa: E402
from gradients import model_gradient_stack as st  # noqa: E402
from gradients import targetfield as tf  # noqa: E402

OUT = ROOT / "results" / "gradient_copper.json"
FP_DIR = ROOT / "kicad" / "libraries" / "NMR_v2_Custom.pretty"
FP_LIB = "NMR_v2_Custom"
PAD, DRILL = 0.60, 0.30                                 # every terminal and centre pad, mm
T_OUT = ct.VIA_KEEP + 0.15e-3                              # terminal beyond the outermost turn (m)
T_SEP = (ct.VIA_PAD + ct.CLEAR + 0.08e-3)                  # pins 1 and 2 at least this far apart (m)
KEEP_Y, KEEP_X = st.X_WIDE, st.L / 2                    # copper keep-in (m)
# board 1's F.Cu under the magnet: the coil's two pads (2929SQ, at its ends along the bore) keep
# vias off; board-frame mm, (x0, y0, x1, y1)
COIL_PADS = [(-6.4, -2.6, -3.6, 2.6), (3.6, -2.6, 6.4, 2.6)]
COIL_KEEP = 0.60          # mm: the coil's net class (RF_HV) clearance, which a via's pad on F.Cu must keep
# where the Gx and Gy boards' pins go through the stack (board-frame mm): each board gets clearance
# holes for the other's.  Outside the near-end flange's bolts at X = 30 (probe_v2_boards.py): each 1x2
# header's courtyard clears the bolt's and the other header's
PINS = {"gx": [(34.4, -4.32), (34.4, -6.86)], "gy": [(38.2, -4.32), (38.2, -6.86)]}
HOLE = 1.30
BOARDS = {
    "main": {"g": "z", "side": False, "free": "4.26", "layers": {"3.88": "In1.Cu", "4.08": "In2.Cu", "4.26": "B.Cu"},
             "prefix": "GZB", "sy": -1.0},
    "aux": {"g": "z", "side": True, "free": "4.26", "layers": {"3.88": "In1.Cu", "4.08": "In2.Cu", "4.26": "B.Cu"},
            "prefix": "GZT", "sy": +1.0},
    # toward: the direction (x, z) the terminal rays should take, to the pins at the near end (+z)
    "gx": {"g": "x", "side": False, "free": None, "layers": {"4.29": "F.Cu", "4.48": "B.Cu"}, "prefix": "GX", "sy": -1.0,
           "toward": (0.0, 1.0)},
    "gy": {"g": "y", "side": False, "free": None, "layers": {"4.66": "F.Cu", "4.85": "B.Cu"}, "prefix": "GY", "sy": -1.0,
           "toward": (0.0, 1.0)},
}


def to_board(p, sy):
    """(x, z) in metres, magnet frame -> (X, Y) in mm, the board's own frame."""
    p = np.asarray(p, float)
    return np.column_stack([p[..., 1] * 1e3, sy * p[..., 0] * 1e3]) if p.ndim == 2 else np.array([p[1] * 1e3, sy * p[0] * 1e3])


def simplify(path, tol=0.004e-3):
    """Douglas-Peucker in metres: fewer segments, the same copper within 4 um."""
    if len(path) < 3:
        return path
    keep = np.zeros(len(path), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(path) - 1)]
    while stack:
        i, j = stack.pop()
        a, b = path[i], path[j]
        ab = b - a
        n = np.hypot(*ab)
        seg = path[i + 1:j]
        if not len(seg):
            continue
        d = np.abs(ab[0] * (seg[:, 1] - a[1]) - ab[1] * (seg[:, 0] - a[0])) / n if n > 0 else np.hypot(*(seg - a).T)
        k = int(np.argmax(d))
        if d[k] > tol:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return path[keep]


def ranked_rays(loops, v):
    """Every direction (of 64) that crosses each turn once, best spaced first (cut_stack_traces' score)."""
    out = []
    for ang in np.linspace(0, 2 * math.pi, 64, endpoint=False):
        d = np.array([math.cos(ang), math.sin(ang)])
        g = ct.gaps_across(loops, v, d)
        if g is None:
            continue
        r, sn = g
        o = np.argsort(r)
        across = [abs(r[o[i + 1]] - r[o[i]]) * min(sn[o[i]], sn[o[i + 1]]) for i in range(len(o) - 1)]
        out.append((min(across + [r[o[0]] * sn[o[0]]]), d))
    return [d for _, d in sorted(out, key=lambda t: -t[0])]


def toward_first(rays, toward):
    """The rays within 60 degrees of ``toward`` first, each group in its spacing order.  Where the
    terminals land decides where the leads run: a lead pair over the imaging region costs more than
    any spacing gains (gradients/check_layout_field.py)."""
    if toward is None:
        return rays
    t = np.asarray(toward, dtype=float)
    return [d for d in rays if d @ t >= 0.5] + [d for d in rays if d @ t < 0.5]


def terminals(A, B, v, d, sa, sb):
    """Pin 1 (on the inner layer, along the ray) and pin 2 (where the outer spiral ends, carried out
    parallel to the ray) beyond both layers' outermost turns; with the leads that reach them."""
    r_out = max(float(np.hypot(*(ct.ray_cross(A[0], v, d)[1] - v))), float(np.hypot(*(ct.ray_cross(B[-1], v, d)[1] - v))))
    t1 = v + (r_out + T_OUT) * d
    e = sb[-1]
    along = float((e - v) @ d)
    off = float(np.hypot(*((e - v) - along * d)))
    extra = math.sqrt(max(T_SEP ** 2 - off ** 2, 0.0))
    t2 = e + ((r_out + T_OUT + extra) - along) * d
    return t1, t2, np.vstack([t1, sa]), np.vstack([sb, t2])


def far_from(points, tree, keep):
    return tree is None or float(tree.query(np.atleast_2d(points))[0].min()) >= keep


def build(board: str, S, cols, P, M, pw, chosen) -> dict:
    cfg = BOARDS[board]
    g, side = cfg["g"], cfg["side"]
    la, lb = ct.PAIRS[g]
    idx = np.concatenate([cols[n] for n in (la, lb)])
    surfs = [p for n in (la, lb) for p in S[n]]
    b, span = tf.target_rhs(g, P)
    c = tf.solve(M["At"][:, idx], b, pw[idx], span, lin=chosen["linearity_target"])
    eta, R, need = tf.winding(surfs, c)
    I = max(need)
    cs = dict(zip([(s.name, s.y > 0) for s in surfs], tf.split(surfs, c)))
    sp = {(s.name, s.y > 0): s for s in surfs}
    pa, pb = sp[(f"L{la}", side)], sp[(f"L{lb}", side)]
    ph = chosen["phases"]
    ta, tb = ct.turns(pa, cs[(pa.name, side)], I, ph[0]), ct.turns(pb, cs[(pb.name, side)], I, ph[1])
    (lo_a, sm_a), (lo_b, sm_b) = ct.lobes(ta), ct.lobes(tb)
    pairs, dropped, alone_a, alone_b = ct.pair_lobes(lo_a, lo_b)
    elements, kept_loops = [], []
    # the board's other copper, for the terminal checks: every turn of every layer (and board 1's coil pads)
    all_turns = [ct.resample(t, 0.05e-3)[0] for t in ta + tb]
    coil = []
    if cfg["free"]:
        # grown so that a via the turn checks keep (VIA_KEEP) clears the pad by the coil's RF_HV clearance
        g_ = COIL_KEEP + PAD / 2 - ct.VIA_KEEP * 1e3
        for x0, y0, x1, y1 in COIL_PADS:
            xs, ys = np.meshgrid(np.linspace(x0 - g_, x1 + g_, 14), np.linspace(y0 - g_, y1 + g_, 14))
            coil.append(np.column_stack([cfg["sy"] * ys.ravel() * 1e-3, xs.ravel() * 1e-3]))   # board (X, Y) -> (x, z)
    for A, B, v, _ in pairs:
        A, B = list(A), list(B)
        own = {id(t) for t in A + B}
        others = [ct.resample(t, 0.05e-3)[0] for t in ta + tb if id(t) not in own]
        tree = cKDTree(np.vstack(others + coil)) if others or coil else None
        # fewest innermost turns given up first (a crowded stub or jog is an innermost turn's), and for
        # each, the best-spaced ray whose spirals keep off themselves and whose terminals are clear
        # (with a preferred direction, every drop is tried with the rays toward it before any other ray:
        # an innermost turn costs less than a lead across the imaging region)
        done, v0 = None, v
        drops = sorted(((i, j) for i in range(3) for j in range(3)), key=lambda t: (t[0] + t[1], max(t)))
        passes = (True, False) if cfg.get("toward") is not None else (False,)
        for (pref, (da, db)) in ((p, dd) for p in passes for dd in drops):
            if done is not None:
                break
            if len(A) - da < 1 or len(B) - db < 1:
                continue
            A2, B2 = A[:len(A) - da], B[:len(B) - db]
            v2, clr = (v0, ct.VIA_KEEP) if (da, db) == (0, 0) else ct.via_site([A2[-1], B2[-1]], [])
            if v2 is None or clr < ct.VIA_KEEP:
                continue
            rays = toward_first(ranked_rays(A2 + B2, v2), cfg.get("toward"))
            if pref:
                rays = [d for d in rays if d @ np.asarray(cfg["toward"]) >= 0.5]
            for d in rays:
                sa, sb = ct.spiral(A2, v2, d, True), ct.spiral(B2, v2, d, False)
                if ct.crowds_itself(sa) or ct.crowds_itself(sb):
                    continue
                t1, t2, la_, lb_ = terminals(A2, B2, v2, d, sa, sb)
                ends = np.vstack([t1, t2])
                in_keep = np.all(np.abs(ends[:, 0]) <= KEEP_Y - ct.VIA_PAD / 2) and np.all(np.abs(ends[:, 1]) <= KEEP_X - ct.VIA_PAD / 2)
                leads = np.vstack([ct.resample(la_[:2], 0.02e-3)[0], ct.resample(lb_[-2:], 0.02e-3)[0]])
                if in_keep and far_from(ends, tree, ct.VIA_KEEP) and far_from(leads, tree, ct.W + ct.CLEAR):
                    done = (d, la_, lb_, t1, t2, v2, A2, B2, da + db)
                    break
        if done is None:
            dropped += len(A) + len(B)
            continue
        d, la_, lb_, t1, t2, v, A, B, nd = done
        dropped += nd
        kept_loops += A + B
        elements.append({"kind": "lobe", "paths": {la: la_, lb: lb_}, "pins": {"1": t1, "2": t2, "3": v}})
    rings = 0
    if cfg["free"]:
        for ly, alone, same, pierced in ((la, alone_a, ta, tb), (lb, alone_b, tb, ta)):
            for lobe in alone:
                if len(lobe["loops"]) == 1 and not lobe["children"]:
                    # its vias pierce F.Cu too: the coil's pads are among what they must clear
                    r_ = ct.two_via(lobe["loops"][0], [x for x in same if x is not lobe["loops"][0]] + list(pierced) + coil)
                    if r_ is not None:
                        path, (v1, v2), _ = r_
                        elements.append({"kind": "ring", "paths": {ly: path}, "pins": {"1": v1, "2": v2}})
                        kept_loops.append(lobe["loops"][0])
                        rings += 1
                        continue
                dropped += len(lobe["loops"])
    # to the board frame (mm), and the series order by angle from +X
    for e in elements:
        e["paths"] = {ly: to_board(simplify(np.asarray(p)), cfg["sy"]) for ly, p in e["paths"].items()}
        e["pins"] = {k: to_board(p, cfg["sy"]) for k, p in e["pins"].items()}
        allp = np.vstack(list(e["paths"].values()))
        cx, cy = allp.mean(axis=0)
        e["angle"] = math.atan2(cy, cx) % (2 * math.pi)
        e["c"] = (float(cx), float(cy))
    elements.sort(key=lambda e: e["angle"])
    links = []
    if cfg["free"]:
        elements, links = gz_series(elements)
    return {"board": board, "g": g, "eta_sheet": eta * 1e3, "turn_step": I, "elements": elements, "links": links,
            "turns": len(ta) + len(tb), "turns_kept": sum(len(e["paths"]) and 0 for e in elements), "dropped": dropped,
            "lobes": len(elements) - rings, "rings": rings, "layers": cfg["layers"], "prefix": cfg["prefix"],
            "side": side, "sy": cfg["sy"]}


# ------------------------------------------------------------------ Gz's links
# Gz's eight one-turn lobes (rings) sit at the centre, over the imaging region; joined by the
# shortest links, in order of angle, the chain ran out along the bore on the +Y side and back on the
# -Y side, a current loop round the region: 10.9 % against the elements' 5.1 %.  Only current along
# the bore (board X) makes Bx; a run across it (board Y) costs nothing.  So each Y half is joined on
# its own, out and back along the bore as a pair:
#   +Y half: the lobe at +X+Y, along the inner lane (Y = +YI) to -X, diving into each quadrant's two
#   rings and back onto the lane, to the lobe at -X+Y; from it back along the outer lane (+YO) to the
#   +X end (XE), across, and along the -Y outer lane (-YO) to the lobe at -X-Y.
#   -Y half: from it along the inner lane (-YI) to +X, through the -Y quadrants, to the lobe at +X-Y.
# The lanes pair everywhere but over each quadrant's excursion.  Each excursion's paths are the first
# of a small search (ring order, L shapes, dive and return offsets, under-passes) that keeps a trace
# and the 5 mil clearance from every pad and from each other, with the least span along the lane.
# Modelled with the elements: 124.7 mT/m/A, 4.60 %.  Board mm.
YI, YO = 3.65, 4.01      # inner and outer lanes: 0.58 mm past the rings' outermost vias (VIA_KEEP 0.527)
XE = 19.2                # the +X end's crossing from the +Y outer lane to the -Y one, past the lobes' pins
STEP = 0.65              # off a lobe's terminal pair, to pass its other pin
OFFSETS = (0.0, 0.6, -0.6, 1.2, -1.2, 1.8, -1.8, 2.4, -2.4)
UNDER = (None, 0.3, 0.45, 0.6)   # an excursion's under-pass: this far inside the quadrant's lowest pin


def _segs(pts):
    pts = np.asarray(pts, float)
    return [(pts[k], pts[k + 1]) for k in range(len(pts) - 1) if np.hypot(*(pts[k + 1] - pts[k])) > 1e-9]


def _seg_pt(a, b, q):
    d = b - a
    t_ = np.clip(np.dot(q - a, d) / np.dot(d, d), 0.0, 1.0)
    return float(np.hypot(*(a + t_ * d - q)))


def _seg_seg(a, b, c, d):
    def cross(o, p_, q):
        return (p_[0] - o[0]) * (q[1] - o[1]) - (p_[1] - o[1]) * (q[0] - o[0])
    if cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0:
        return 0.0
    return min(_seg_pt(a, b, c), _seg_pt(a, b, d), _seg_pt(c, d, a), _seg_pt(c, d, b))


def _clear(paths, pads) -> int:
    """Places where a path (points, the pads it ends on) comes within a trace and the 5 mil clearance
    of a pad it does not end on, or of another path."""
    w, c = ct.W * 1e3, ct.CLEAR * 1e3
    bad = 0
    for k, (pts, own) in enumerate(paths):
        for a, b in _segs(pts):
            for q in pads:
                if not any(np.hypot(*(q - o)) < 1e-6 for o in own) and _seg_pt(a, b, q) < PAD / 2 + c + w / 2 - 1e-6:
                    bad += 1
        for pts2, _ in paths[k + 1:]:
            for a, b in _segs(pts):
                for c2, d2 in _segs(pts2):
                    if _seg_seg(a, b, c2, d2) < w + c - 1e-6:
                        bad += 1
    return bad


def _pin(e, n):
    return np.array(e["pins"][n], float)


def _excursion(rings, sy, travel, pads):
    """One quadrant's rings, entered from the inner lane (Y = sy * YI) travelling ``travel`` along X:
    (span, ring order, dive, joins, return, X of the dive, X of the return), or None."""
    import itertools
    best = None
    lo = min(abs(_pin(e, n)[1]) for e in rings for n in e["pins"])
    for order in itertools.permutations(rings):
        p1, p2 = _pin(order[0], "1"), _pin(order[-1], "2")
        for shapes in itertools.product("vh", repeat=len(order) - 1):
            mids = []
            for a, b, sh in zip(order, order[1:], shapes):
                s, t_ = tuple(_pin(a, "2")), tuple(_pin(b, "1"))
                mids.append([s, (s[0], t_[1]), t_] if sh == "v" else [s, (t_[0], s[1]), t_])
            for (dv, dun), (rv, run) in itertools.product(itertools.product(OFFSETS, UNDER), repeat=2):
                xd, xr = p1[0] + dv, p2[0] + rv
                if (xr - xd) * travel <= 0.4:                   # the lane goes on from ahead of the dive
                    continue
                if dun is not None:
                    yl = lo - dun
                    if yl < 0.35 or abs(dv) < 1e-9:
                        continue
                    dive = [(xd, sy * YI), (xd, sy * yl), (p1[0], sy * yl), tuple(p1)]
                else:
                    dive = [(xd, sy * YI), (xd, p1[1]), tuple(p1)] if abs(dv) > 1e-9 else [(xd, sy * YI), tuple(p1)]
                if run is not None:
                    yl = lo - run
                    if yl < 0.35:
                        continue
                    ret = [tuple(p2), (p2[0], sy * yl), (xr, sy * yl), (xr, sy * YI)]
                else:
                    ret = [tuple(p2), (xr, p2[1]), (xr, sy * YI)] if abs(rv) > 1e-9 else [tuple(p2), (xr, sy * YI)]
                span = abs(xr - xd)
                if best is not None and span >= best[0]:
                    continue
                paths = [(dive, [p1])] + [(m, [_pin(a, "2"), _pin(b, "1")]) for m, a, b in zip(mids, order, order[1:])] + [(ret, [p2])]
                if not _clear(paths, pads):
                    best = (span, order, dive, mids, ret, xd, xr)
    return best


def gz_series(elements):
    """Gz's elements in series order and its links (board mm), link k from element k-1's pin 2 to
    element k's pin 1.  Raises RuntimeError if a quadrant has no clear excursion."""
    quad = lambda e: (e["c"][0] >= 0, e["c"][1] >= 0)
    lobes = {quad(e): e for e in elements if e["kind"] == "lobe"}
    if len(lobes) != 4 or len([e for e in elements if e["kind"] == "lobe"]) != 4:
        raise RuntimeError("Gz's links need one lobe pair per quadrant")
    Lp, Lpm, Lmp, Lmm = lobes[(True, True)], lobes[(True, False)], lobes[(False, True)], lobes[(False, False)]
    pads = [np.asarray(v, float) for e in elements for v in e["pins"].values()]
    ring = lambda sx, sy: [e for e in elements if e["kind"] == "ring" and quad(e) == (sx > 0, sy > 0)]
    q = {k: (_excursion(ring(*k), k[1], -k[1], pads) if ring(*k) else ()) for k in ((1, 1), (-1, 1), (-1, -1), (1, -1))}
    if any(v is None for v in q.values()):
        raise RuntimeError(f"no clear excursion into Gz's quadrants {[k for k, v in q.items() if v is None]}")
    P_ = lambda e, n: tuple(float(c) for c in e["pins"][n])
    links, order = [], []

    def half(path, quads, sy, end):
        """Along the inner lane from ``path`` through each quadrant's excursion (a quadrant with no
        rings is passed by) to the lobe pin ``end``; the X of every turn on or off the lane."""
        xs = [path[-1][0]]
        for ex in quads:
            if not ex:
                continue
            links.append(path + [(ex[5], sy * YI)] + ex[2][1:])
            links.extend(ex[3])
            order.extend(ex[1])
            path = list(ex[4])
            xs += [ex[5], ex[6]]
        links.append(path + [(end[0], sy * YI), end])
        return xs + [end[0]]

    s = P_(Lp, "2")                                         # +Y half, along the inner lane to -X
    order.append(Lp)
    xa = half([s, (s[0], YI)], (q[(1, 1)], q[(-1, 1)]), 1.0, P_(Lmp, "1"))
    order += [Lmp, Lmm]
    s, t_ = P_(Lmp, "2"), P_(Lmm, "1")                      # back along the outer lanes, round the +X end
    links.append([s, (s[0], YO), (XE, YO), (XE, -YO), (t_[0], -YO), t_])
    s, u = P_(Lmm, "2"), P_(Lmm, "1")                       # -Y half: over the pin the outer lane rises to
    yu = max(s[1], u[1]) + STEP
    xb = half([s, (s[0], yu), (u[0] + STEP, yu), (u[0] + STEP, -YI)], (q[(-1, -1)], q[(1, -1)]), -1.0, P_(Lpm, "1"))
    order.append(Lpm)
    if not (all(a > b for a, b in zip(xa, xa[1:])) and all(a < b for a, b in zip(xb, xb[1:]))):
        raise RuntimeError(f"Gz's lanes run back on themselves: {xa} / {xb}")
    links = [np.array(lk, float) for lk in links]
    owners = [[_pin(a, "2"), _pin(b, "1")] for a, b in zip(order, order[1:])]
    bad = _clear(list(zip(links, owners)), pads)
    if bad:
        raise RuntimeError(f"Gz's links: {bad} places too close")
    return order, links


def link_check(bd) -> int:
    """Gz's links against every pad they do not end on and against each other (0 by construction)."""
    if not bd.get("links"):
        return 0
    els = bd["elements"]
    owners = [[_pin(a, "2"), _pin(b, "1")] for a, b in zip(els, els[1:])]
    return _clear(list(zip(bd["links"], owners)), [np.asarray(v, float) for e in els for v in e["pins"].values()])


# ------------------------------------------------------------------ checks
def self_check(el) -> int:
    """Each element's copper against itself, per layer, as cut_stack_traces checks a layer."""
    bad = 0
    for ly, p in el["paths"].items():
        r = ct.drc_layer([np.asarray(p) * 1e-3], [], 1.0, 1.0)
        bad += r.get("spacing_violations", 0)
    return bad


def board_check(bd) -> dict:
    """Elements against each other on every layer (different nets), and terminals against all copper."""
    pts, owner = [], []
    for k, e in enumerate(bd["elements"]):
        for ly, p in e["paths"].items():
            q, _ = ct.resample(np.asarray(p) * 1e-3)
            pts.append(np.column_stack([q, np.full(len(q), float(ly))]))
            owner.append(np.full(len(q), k))
    pts, owner = np.vstack(pts), np.concatenate(owner)
    gap = np.inf
    for ly in np.unique(pts[:, 2]):
        m = pts[:, 2] == ly
        tree = cKDTree(pts[m, :2])
        o = owner[m]
        for i, j in tree.query_pairs(0.8e-3):
            if o[i] != o[j]:
                gap = min(gap, float(np.hypot(*(pts[m][i, :2] - pts[m][j, :2]))))
    pin_bad = 0
    tree_all = cKDTree(pts[:, :2])
    for k, e in enumerate(bd["elements"]):
        for pn, p in e["pins"].items():
            d, i = tree_all.query(np.asarray(p) * 1e-3, k=64)
            for dd, ii in zip(d, i):
                if owner[ii] != k and dd < ct.VIA_KEEP:
                    pin_bad += 1
                    break
    return {"least_gap_between_elements_mm": (gap - ct.W) * 1e3 if np.isfinite(gap) else None, "pins_too_close": pin_bad}


def fine(paths, ds=0.05e-3):
    """Each path cut into pieces no longer than ds (m): targetfield.biot_savart takes each segment at
    its midpoint, exact only for short ones."""
    out = []
    for p in paths:
        p = np.asarray(p, float)
        pts = [p[:1]]
        for a, b in zip(p[:-1], p[1:]):
            n = max(1, int(np.ceil(np.linalg.norm(b - a) / ds)))
            pts.append(a + (b - a) * (np.arange(1, n + 1)[:, None] / n))
        out.append(np.vstack(pts))
    return out


def field(bd, top: bool):
    """A board's elements in 3-D, as the copper of the half of the gradient above (top) or below the
    coil (each element's two layers in series), with Gz's links on the free layer; cut fine.  Gx's and
    Gy's links and every lead are the layout's (gradients/check_layout_field.py)."""
    paths3d = []
    for e in bd["elements"]:
        seq = []
        for ly, p in e["paths"].items():
            q = np.asarray(p) * 1e-3                       # (X, Y) board mm -> m
            s = 1.0 if top else -1.0                        # x = +Y and y > 0 above the coil; x = -Y, y < 0 below
            seq.append(np.column_stack([s * q[:, 1], np.full(len(q), s * float(ly) * 1e-3), q[:, 0]]))
        paths3d.append(np.vstack(seq))
    s = 1.0 if top else -1.0
    h = float(BOARDS[bd["board"]]["free"] or 0.0)
    for lk in bd.get("links", []):
        q = np.asarray(lk) * 1e-3
        paths3d.append(np.column_stack([s * q[:, 1], np.full(len(q), s * h * 1e-3), q[:, 0]]))
    return fine(paths3d)


HALVES = {"z": ("main", "aux"), "x": ("gx", "gx"), "y": ("gy", "gy")}   # below, above (gx, gy: one design turned over)


def both_halves(g, bds, P):
    below, above = HALVES[g]
    return ct.field_check(P, field(bds[below], False) + field(bds[above], True), g)


def choose_gz(S, cols, P, M, pw, chosen):
    """Gz's phases for the elements themselves: the traces' choice gives 5.7 % once the inner turns a
    clear terminal costs are gone, so the best closed-turn candidates are built as elements with their
    links (gz_series), both halves checked together, and the most efficient within 5 % kept (else the
    most linear)."""
    la, lb = ct.PAIRS["z"]
    idx = np.concatenate([cols[n] for n in (la, lb)])
    surfs = [p for n in (la, lb) for p in S[n]]
    b, span = tf.target_rhs("z", P)
    trials = []
    for lin in (0.05, 0.04):
        c = tf.solve(M["At"][:, idx], b, pw[idx], span, lin=lin)
        _, _, need = tf.winding(surfs, c)
        I = max(need)
        cs = {(s.name, s.y > 0): ci for s, ci in zip(surfs, tf.split(surfs, c))}
        ranked = []
        for ph in [(a_, b_) for a_ in ct.PHASES for b_ in ct.PHASES]:
            loops = [lp for s in surfs for lp in tf.contour_loops(s, cs[(s.name, s.y > 0)], I, phase=ph[0] if s.name == f"L{la}" else ph[1])]
            ranked.append((ct.field_check(P, loops, "z")[1], ph))
        for _, ph in sorted(ranked)[:5]:
            ch = {"linearity_target": lin, "phases": list(ph)}
            try:
                bds = {k: build(k, S, cols, P, M, pw, ch) for k in ("main", "aux")}
            except RuntimeError as ex:                    # no clear links for these elements
                print(f"   Gz elements, target {lin * 100:.0f} %, phases {ph}: {ex}", flush=True)
                continue
            G, l_ = both_halves("z", bds, P)
            trials.append({"target": lin, "phases": list(ph), "eta": G * 1e3, "linearity": l_})
            print(f"   Gz elements, target {lin * 100:.0f} %, phases {ph}: {G * 1e3:.1f} mT/m/A, {l_ * 100:.1f} %", flush=True)
    ok = [t for t in trials if t["linearity"] <= tf.LIN]
    best = max(ok, key=lambda t: t["eta"]) if ok else min(trials, key=lambda t: t["linearity"])
    return {"linearity_target": best["target"], "phases": best["phases"]}, trials


# ------------------------------------------------------------------ footprints
def trim_ends(p, pads):
    """A path that ends on a pad leaves it straight: the vertices within a via's keep radius of the
    pad it ends on go, and one segment joins the pad's centre to the first vertex beyond.  A turn that
    curls into its own via otherwise leaves segments that overlap the pad without touching its
    centre, which KiCad checks as copper of another net (0.05 mm on the rings' second vias).  The
    segment stays inside that keep circle, which the other turns already clear."""
    keep = ct.VIA_KEEP * 1e3 + 0.01
    for end in (0, 1):
        q = p if end == 0 else p[::-1]
        on = [v for v in pads if np.hypot(*(q[0] - v)) < 1e-3]
        if on:
            far = np.hypot(*(q - on[0]).T) > keep
            j = int(np.argmax(far)) if far.any() else len(q) - 1
            q = np.vstack([q[:1], q[j:]])
        p = q if end == 0 else q[::-1]
    return p


def footprint_text(name, el, layers, holes=()) -> str:
    import uuid as _uuid
    u = lambda tag: str(_uuid.uuid5(_uuid.NAMESPACE_URL, f"{name}/{tag}"))
    lines = [f'(footprint "{name}"', "\t(version 20241229)", '\t(generator "pcbnew")', '\t(generator_version "10.0")',
             '\t(layer "F.Cu")',
             f'\t(descr "Gradient winding element ({el["kind"]}): cut_stack_traces.py traces, gradients/stack_copper.py")',
             f'\t(property "Reference" "REF**" (at {el["pins"]["1"][0]:.3f} {el["pins"]["1"][1] - 1.0:.3f} 0) (layer "F.Fab") (uuid "{u("ref")}")',
             "\t\t(effects (font (size 0.5 0.5) (thickness 0.08)))", "\t)",
             f'\t(property "Value" "{name}" (at {el["pins"]["1"][0]:.3f} {el["pins"]["1"][1] + 1.0:.3f} 0) (layer "F.Fab") (uuid "{u("val")}")',
             "\t\t(effects (font (size 0.5 0.5) (thickness 0.08)))", "\t)",
             # in the schematic (so parity checks it); copper art with no body, so no courtyard
             "\t(attr through_hole exclude_from_pos_files exclude_from_bom allow_missing_courtyard)",
             f'\t(net_tie_pad_groups "{",".join(sorted(el["pins"]))}")']
    k = 0
    for ly, p in el["paths"].items():
        layer = layers[ly]
        p = trim_ends(np.asarray(p, dtype=float), [np.asarray(v, dtype=float) for v in el["pins"].values()])
        for (x1, y1), (x2, y2) in zip(p[:-1], p[1:]):
            if math.hypot(x2 - x1, y2 - y1) < 1e-4:
                continue
            k += 1
            lines.append(f'\t(fp_line (start {x1:.4f} {y1:.4f}) (end {x2:.4f} {y2:.4f}) (stroke (width {ct.W * 1e3:.3f}) (type solid)) '
                         f'(layer "{layer}") (uuid "{u(f"s{k}")}"))')
    for pn, (x, y) in sorted(el["pins"].items()):
        # tented (no mask opening): they are vias, and on board 1 some sit under the coil's body
        lines.append(f'\t(pad "{pn}" thru_hole circle (at {x:.4f} {y:.4f}) (size {PAD} {PAD}) (drill {DRILL}) (layers "*.Cu") '
                     f'(uuid "{u(f"p{pn}")}"))')
    for j, (x, y) in enumerate(holes):
        lines.append(f'\t(pad "" np_thru_hole circle (at {x:.4f} {y:.4f}) (size {HOLE} {HOLE}) (drill {HOLE}) (layers "*.Cu" "*.Mask") '
                     f'(uuid "{u(f"h{j}")}"))')
    lines.append(")")
    return "\n".join(lines) + "\n"


def fp_name(board, k) -> str:
    return f"Wv2_{board}_E{k:02d}"


def main() -> None:
    S, cols, P, M, pw = st.setup(False)
    traced = json.loads((ROOT / "results" / "gradient_traces.json").read_text(encoding="utf-8"))["gradients"]
    chosen = {g: {"linearity_target": traced[f"G{g}"]["linearity_target"], "phases": traced[f"G{g}"]["phases"]} for g in "xyz"}
    chosen["z"], gz_trials = choose_gz(S, cols, P, M, pw, chosen["z"])
    FP_DIR.mkdir(parents=True, exist_ok=True)
    for old in FP_DIR.glob("Wv2_*.kicad_mod"):           # this script writes every element afresh
        old.unlink()
    out = {"frames": "each board's own top view: X along the bore toward the base, Y = -x below the coil, +x above",
           "pins": PINS, "hole_mm": HOLE, "pad_mm": PAD, "drill_mm": DRILL, "chosen": chosen, "gz_trials": gz_trials,
           "boards": {}, "gradients": {}}
    bds = {}
    for board in BOARDS:
        bd = bds[board] = build(board, S, cols, P, M, pw, chosen[BOARDS[board]["g"]])
        selfbad = sum(self_check(e) for e in bd["elements"])
        chk = board_check(bd)
        # the clearance holes: the gx board for gy's pins, the gy board for gx's
        holes = PINS["gy"] if board == "gx" else PINS["gx"] if board == "gy" else []
        recs = []
        for k, e in enumerate(bd["elements"], start=1):
            name = fp_name(board, k)
            (FP_DIR / f"{name}.kicad_mod").write_text(footprint_text(name, e, bd["layers"], holes if k == 1 else ()), encoding="ascii")
            recs.append({"name": name, "fp": f"{FP_LIB}:{name}", "kind": e["kind"],
                         "pins": {pn: [round(float(x), 4), round(float(y), 4)] for pn, (x, y) in e["pins"].items()},
                         "layers": sorted(e["paths"])})
        lkbad = link_check(bd)
        out["boards"][board] = {"gradient": bd["g"], "prefix": bd["prefix"], "elements": recs, "lobes": bd["lobes"],
                                "rings": bd["rings"], "turns_dropped": bd["dropped"], "eta_sheet_mT_per_m_per_A": bd["eta_sheet"],
                                "self_spacing_violations": selfbad, **chk, "link_spacing_violations": lkbad,
                                # Gz's links, drawn by the layout: link k from element k's pin 2 to element k+1's pin 1
                                "links": [[[round(float(x), 4), round(float(y), 4)] for x, y in lk] for lk in bd["links"]]}
        print(f"{board:4s} G{bd['g']}: {len(recs)} elements ({bd['lobes']} lobe pairs, {bd['rings']} one-turn), "
              f"{bd['dropped']} turns dropped | self-spacing violations {selfbad} | least gap between elements "
              f"{chk['least_gap_between_elements_mm']} mm | pins too close {chk['pins_too_close']} | "
              f"links drawn {len(bd['links'])}, too close {lkbad}", flush=True)
    for g in "zxy":
        G, lin = both_halves(g, bds, P)
        out["gradients"][f"G{g}"] = {"boards": list(HALVES[g]), "eta_mT_per_m_per_A": G * 1e3, "linearity": lin,
                                     "traces_eta": traced[f"G{g}"]["eta_traces_mT_per_m_per_A"],
                                     "traces_linearity": traced[f"G{g}"]["linearity_traces"]}
        print(f"G{g}: elements, both halves: {G * 1e3:.1f} mT/m/A, {lin * 100:.1f} % "
              f"(traces {traced[f'G{g}']['eta_traces_mT_per_m_per_A']:.1f}, {traced[f'G{g}']['linearity_traces'] * 100:.1f} %)")
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="ascii")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
