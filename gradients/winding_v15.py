"""The v1.5 probe's gradient, dBx/dx, wound by the target-field method (docs/Magnet_v1_5_Eight_Bar_Nylon.md).

    python gradients/winding_v15.py [search]   # results/gradient_v15.json and the two KiCad footprints, or the survey

v1 has one 0.5 mm turn on each of three layers, at the edges of a 5.2 mm paddle.  v1.5's paddle is 8.8 mm wide, and
its three layers are filled with copper along a stream function solved by v2's method (targetfield.py): least power
for a field within ``lin`` of a uniform gradient over the water (r <= 2.1, |z| <= 2.5 mm).

THE COPPER, the same on both boards:
* In1 and In2 carry one spiral in parallel (0.5 oz each), wound inward from the rear;
* a row of vias at its centre, in front of the coil, takes the current to B.Cu;
* B.Cu (1 oz) spirals outward, turning the same way, and ends where In1 and In2 began, so the two leads run to the
  rear one over the other, beside the RF pair and not under it, and their fields cancel.
A turn is the band between two contours of the stream function, less the gap, so it is as wide as its place allows.

The aux board's footprint is the mirror image with the pins exchanged.  Turned over, it lies exactly over the main
board's and carries the current the other way round, which is what makes dBx/dx (v1 wires its boards the same way).

Frame here: X along the bore toward the rear, Y across, the main board's own top view; mm.
"""

from __future__ import annotations

import json
import math
import sys
import uuid
from pathlib import Path

import contourpy
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "gradients")]
import targetfield as tf  # noqa: E402

OUT = ROOT / "results" / "gradient_v15.json"
FP_DIR = ROOT / "kicad" / "libraries" / "NMR_v15_Custom.pretty"
Y_LAYER = {"In1.Cu": 3.805, "In2.Cu": 4.285, "B.Cu": 4.485}     # from the bore's axis, as v1's stack
W, L = 4.10, 27.2                   # the winding's window: 0.3 mm inside the 8.8 mm paddle and its tip
GAP, W_MIN, W_MAX = 0.13, 0.20, 1.6
VIAS = [(-7.7, -0.75), (-7.7, 0.0), (-7.7, 0.75)]               # clear of the coil's pads (which end at X = -6.4)
VIA_D, VIA_DRILL = 0.6, 0.3
CORE = (8.7, 1.2)                   # |X|, |Y|: no turns here
Y_LEAD, W_LEAD, X_FAN = -2.9, 1.8, 38.0
PADS = {"1": (45.5, -4.9), "2": (45.5, -7.5)}                  # 1: In1 and In2; 2: B.Cu
PAD_D, PAD_DRILL = 1.4, 0.7
# In1 also carries the coil's tip lead (pcbgen/probe_boards.coil_pair): its centre line, and what to keep from it
COIL_LEAD = [(-3.015, 0.0), (6.4, 0.0), (7.1, 0.7)]
COIL_KEEP = 0.40 + 0.60             # its via's radius and the RF net's clearance
RHO = 1.72e-8
T_CU = 35e-6                        # In1 and In2 together, or B.Cu
CURRENT_CAP = 4.49                  # A, v1's driver


class Sheets:
    """The field and power matrices of the two sheets (In1 and In2 as one, B.Cu), even modes only."""

    def __init__(self, m=6, n=20):
        self.P = tf.targets(4, 12, 5)
        self.b, self.span = tf.target_rhs("x", self.P)
        kw = dict(M=2 * m, N=2 * n, dx=0.15e-3)
        F = {}
        for ly, y in Y_LAYER.items():
            up, dn = (tf.Plane(s * y * 1e-3, W * 1e-3, L * 1e-3, **kw) for s in (1, -1))
            F[ly] = up.field_matrix(self.P) - dn.field_matrix(self.P)
        self.pl, k = up, np.arange(4 * m * n).reshape(2 * m, 2 * n)[::2, ::2].ravel()
        self.k = k
        self.A = np.hstack([((F["In1.Cu"] + F["In2.Cu"]) / 2)[:, k], F["B.Cu"][:, k]])
        self.D = np.diag(up.pw.ravel()[k])
        # the current density on a grid (one quarter does), to weight the power where turns would crowd or must not be
        x, z = np.arange(0.05, W, 0.1) * 1e-3, np.arange(0.1, L / 2, 0.2) * 1e-3
        a, c = x[:, None] + up.W, z[:, None] + up.L / 2
        sx, cx, sz, cz = np.sin(a * up.kx), np.cos(a * up.kx) * up.kx, np.sin(c * up.kz), np.cos(c * up.kz) * up.kz
        self.gx, self.gz = (np.einsum("ai,bj->abij", u, v).reshape(len(x) * len(z), -1)[:, k] for u, v in ((cx, sz), (sx, cz)))
        self.dA = 4 * 0.1e-3 * 0.2e-3
        self.core = ((x[:, None] < CORE[1] * 1e-3) & (z[None] < CORE[0] * 1e-3)).ravel()

    def density(self, ci):
        return np.hypot(self.gx @ ci, self.gz @ ci) * 1e-3                # A/mm at 1 T/m

    def solve(self, lin: float, step: float, core=300.0, rounds=10):
        """Least real power within ``lin`` of linear, for turns of ``step`` A at 1 T/m.  Where the sheet's current is
        J a turn is step / J wide, less the gap: its resistance is 1 / (1 - GAP J / step) times the sheet's.  That
        weight comes from the last round's J; a few rounds settle it."""
        n = len(self.k)
        wt, c = [1.0 + core * self.core] * 2, None
        for _ in range(rounds):
            T = np.zeros((2 * n, 2 * n))
            for q, w in enumerate(wt):
                Q = ((self.gx * w[:, None]).T @ self.gx + (self.gz * w[:, None]).T @ self.gz) * self.dA
                T[q * n:(q + 1) * n, q * n:(q + 1) * n] = np.linalg.inv(np.linalg.cholesky(Q + 1e-9 * np.trace(Q) / n * np.eye(n))).T
            U, s, Vt = np.linalg.svd(self.A @ T, full_matrices=False)
            ub, best = U.T @ self.b, None
            for lam in s[0] ** 2 * np.logspace(-12, 0.5, 76):
                x = Vt.T @ (s / (s ** 2 + lam) * ub)
                B = self.A @ (T @ x)
                g = B @ self.b / (self.b @ self.b)                       # the gradient it makes, then its deviation
                if np.abs(B / g - self.b).max() <= lin * self.span:
                    best = x / g
            if best is None:
                return None
            c = T @ best
            new = [1.0 / (1.0 - np.clip(self.density(ci) * GAP / step, 0, 0.85)) + core * self.core for ci in (c[:n], c[n:])]
            wt = [np.sqrt(a * b) for a, b in zip(wt, new)]
        psi = []
        for ci in (c[:n], c[n:]):
            full = np.zeros(self.pl.nb); full[self.k] = ci
            x, z, p, *_ = self.pl.psi_grad(full, nx=165, nz=545)
            psi.append((z * 1e3, x * 1e3, p * np.sign(p.flat[np.abs(p).argmax()])))
        return psi, 2 * RHO / T_CU * float(sum(ci @ self.D @ ci for ci in (c[:n], c[n:])))


class Family:
    """The contours of one stream function as curves C(level, s): s is the fraction of the way round from the ray
    that leaves the centre toward the leads."""

    def __init__(self, psi, turn: int):
        X, Y, p = psi
        self.top, self.levels, self.s = float(p.max()), None, np.linspace(0, 1, 721)
        gen = contourpy.contour_generator(X, Y, p)
        v = np.array(VIAS).mean(axis=0)
        ray = np.arctan2(Y_LEAD - v[1], L / 2 - v[0])
        rows, lv = [], []
        for f in np.concatenate([[0.002], np.linspace(0.01, 0.97, 97)]):
            ls = gen.lines(f * self.top)
            if len(ls) != 1:
                break
            q = ls[0][:-1]
            th = np.unwrap(np.arctan2(q[:, 1] - v[1], q[:, 0] - v[0]))
            if abs(abs(th[-1] - th[0]) - 2 * np.pi) > 0.5:
                break                                              # the centre is not inside this contour
            if th[-1] < th[0]:
                q = q[::-1]
            if turn < 0:
                q = q[::-1]
            a = np.arctan2(q[:, 1] - v[1], q[:, 0] - v[0])
            k = int(np.argmin(np.abs(np.angle(np.exp(1j * (a - ray))))))
            q = np.vstack([q[k:], q[:k + 1]])
            d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
            rows.append(np.column_stack([np.interp(self.s, d / d[-1], q[:, i]) for i in (0, 1)]))
            lv.append(f * self.top)
        if len(rows) < 12:
            raise ValueError("not one lobe round the vias")
        self.levels, self.C = np.array(lv), np.array(rows)
        front = self.C[len(lv) // 2]
        self.front = float(self.s[np.argmin(front[:, 0] + 0.2 * np.abs(front[:, 1]))])

    def at(self, level, s):
        s = np.asarray(s) % 1.0
        j = np.clip(np.searchsorted(self.levels, level) - 1, 0, len(self.levels) - 2)
        t = np.clip((level - self.levels[j]) / (self.levels[j + 1] - self.levels[j]), 0, 1)
        i = np.clip((s * 720).astype(int), 0, 719)
        u = s * 720 - i
        f = lambda a: self.C[a, i] * (1 - u)[:, None] + self.C[a, i + 1] * u[:, None]
        return f(j) * (1 - t)[:, None] + f(j + 1) * t[:, None]


def spiral(fam: Family, step: float, turns: int, keep_lead: bool):
    """Centre line from the leads to the vias, and its width at each point."""
    end = turns + fam.front
    u = np.linspace(0, end, int(end * 420))
    line = fam.at((u + 0.5) * step, u)
    ub = np.linspace(0, end + 1, int((end + 1) * 900))
    edge = np.vstack([fam.at(ub * step, ub), fam.C[0]])           # the band's two edges, and the window's
    d = cKDTree(edge).query(line)[0]
    w = 2 * (d - GAP / 2)
    if keep_lead:
        q = np.vstack([np.linspace(a, b, 200) for a, b in zip(COIL_LEAD, COIL_LEAD[1:])])
        w = np.minimum(w, 2 * (cKDTree(q).query(line)[0] - COIL_KEEP))
    return line, np.clip(w, 0, W_MAX), (fam.levels[-1] - (end + 1) * step)


def lead(pad: str):
    x, y = PADS[pad]
    return np.array([(x, y), (X_FAN + abs(y - Y_LEAD), y), (X_FAN, Y_LEAD), (L / 2 - 1.0, Y_LEAD)])


def dense(p, ds=0.1):
    out = [p[:1]]
    for a, b in zip(p, p[1:]):
        n = max(1, int(math.ceil(np.hypot(*(b - a)) / ds)))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.vstack(out)


def build(lin: float, turns_in: int, turns_out: int, step: float, psi):
    """One board's copper: {layer: (points, widths)}, in along In1/In2 and out along B.Cu."""
    fi, fo = Family(psi[0], +1), Family(psi[1], -1)
    out, spare = {}, []
    for ly, fam, n, pad in (("In1.Cu", fi, turns_in, "1"), ("In2.Cu", fi, turns_in, "1"), ("B.Cu", fo, turns_out, "2")):
        p, w, sp = spiral(fam, step, n, ly == "In1.Cu")
        spare.append(sp / step)
        ld = dense(lead(pad))
        ld = ld[ld[:, 0] > p[0, 0]]
        tail = dense(np.vstack([p[-1:], VIAS[0], VIAS[-1]]))[1:]
        wl = np.full(len(ld), W_LEAD)
        out[ly] = (np.vstack([ld, p, tail]), np.concatenate([wl, w, np.full(len(tail), 0.45)]), len(ld), len(ld) + len(p))
    return out, min(spare)


def space(board):
    """Both halves in the magnet's frame (m), as (path along the current, share of the current)."""
    out = []
    for up in (-1, 1):
        for ly, (p, *_rest) in board.items():
            q = np.column_stack([-p[:, 1], np.full(len(p), up * Y_LAYER[ly]), p[:, 0]]) * 1e-3
            fwd = ly != "B.Cu"                                     # pin 1 to the vias, then to pin 2
            if up > 0:
                fwd = not fwd
            out.append((q if fwd else q[::-1], 0.5 if ly != "B.Cu" else 1.0))
    return out


def field(paths, P):
    return sum(k * tf.biot_savart(P, [q]) for q, k in paths)


def score(paths):
    P = tf.targets(5, 12, 7)
    b, span = tf.target_rhs("x", P)
    B = field(paths, P)
    g = float(B[:, 0] @ b / (b @ b))
    return abs(g) * 1e3, float(np.abs(B[:, 0] - g * b).max() / (abs(g) * span)), float(np.abs(field(paths, np.zeros((1, 3))))[0, 0])


def resistance(board) -> float:
    """Ohms for both boards: In1 and In2 in parallel, then the vias, then B.Cu."""
    r = {}
    for ly, (p, w, *_r) in board.items():
        ds = np.hypot(*np.diff(p, axis=0).T)
        r[ly] = RHO / (T_CU / (1 if ly == "B.Cu" else 2)) * float((ds / np.minimum(w[1:], w[:-1])).sum())
    via = RHO * 0.8e-3 / (math.pi * VIA_DRILL * 1e-3 * 20e-6) / len(VIAS)
    return 2 * (1 / (1 / r["In1.Cu"] + 1 / r["In2.Cu"]) + r["B.Cu"] + via)


def inductance(paths, w=0.6e-3, h=0.5e-3) -> float:
    a, m = [], []
    for q, k in paths:
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        t = np.linspace(0, d[-1], int(d[-1] / h) + 1)
        q = np.column_stack([np.interp(t, d, q[:, i]) for i in range(3)])
        a.append(np.diff(q, axis=0) * k); m.append((q[1:] + q[:-1]) / 2)
    a, m = np.concatenate(a), np.concatenate(m)
    d2 = ((m[:, None] - m[None]) ** 2).sum(-1) + (0.2235 * w) ** 2
    return 1e-7 * float(((a @ a.T) / np.sqrt(d2)).sum())


def summary(lin, ni, no, step, psi):
    b, spare = build(lin, ni, no, step, psi)
    if spare < 0:
        return None
    mid = [w[i0:i1] for _, w, i0, i1 in b.values()]
    sp = space(b)
    eta, dev, _ = score(sp)
    R = resistance(b) if min(w.min() for w in mid) > 0.05 else float("inf")
    return {"lin_target": lin, "turns_in": ni, "turns_out": no, "step": step, "mt_per_m_per_a": eta, "linearity": dev,
            "ohm": R, "w_at_0.4_t_m": (400 / eta) ** 2 * R, "least_trace_mm": [round(float(w.min()), 3) for w in mid]}


# lin_target, turns in, turns out, solver step (A at 1 T/m): the pick of search(), three turns each way because that
# keeps v1's resistance, so v1's driver serves unchanged
CHOSEN = (0.12, 3, 3, 3.8)


def _try(a):
    lin, ni, no, step = a
    r = _S.solve(lin, step)
    if r is None:
        return []
    try:
        fams = [Family(r[0][0], +1), Family(r[0][1], -1)]
    except ValueError:
        return []
    out = []
    for m in (0.7, 0.8, 0.9, 1.0):                         # the contour step against the solver's
        smax = min(f.levels[-1] / (n + 1 + f.front) for f, n in zip(fams, (ni, no)))
        s = summary(lin, ni, no, m * smax, r[0])
        if s:
            out.append(s | {"solver_step": step, "sheet_w": r[1] * 0.16})
    return out


def search():
    """Turns, linearity asked of the sheet, and the size of a turn; what the traces then give is what counts."""
    from multiprocessing import Pool
    jobs = [(lin, ni, no, st) for lin in (0.06, 0.09, 0.12, 0.16) for ni, no in ((2, 1), (2, 2), (3, 2), (3, 3), (4, 3))
            for st in (1e3 / (43 * (ni + no) + 5),)]
    with Pool(4) as p:
        return [r for q in p.imap(_try, jobs) for r in q]


def footprint(name: str, board, mirror: bool) -> str:
    """The winding as one net-tie part: a segment of each layer's band at a time, each as wide as the band there."""
    m = -1.0 if mirror else 1.0
    pin = {"1": "2", "2": "1"} if mirror else {"1": "1", "2": "2"}
    u = lambda s: uuid.uuid5(uuid.NAMESPACE_URL, f"nmr-v15/{name}/{s}")
    f = [f'(footprint "{name}"', "\t(version 20241229)", '\t(generator "pcbnew")', '\t(generator_version "10.0")', '\t(layer "F.Cu")',
         '\t(descr "dBx/dx winding: In1 and In2 in parallel spiral in, B.Cu spirals out (gradients/winding_v15.py)")']
    for prop, val, y in (("Reference", "REF**", 0.0), ("Value", name, 1.2)):
        f.append(f'\t(property "{prop}" "{val}" (at {PADS["1"][0] - 3:.2f} {m * (PADS["2"][1] - 1.6 + y / 2):.2f} 0) (layer "F.Fab") (uuid "{u(prop)}")\n'
                 '\t\t(effects (font (size 0.6 0.6) (thickness 0.09)))\n\t)')
    f += ["\t(attr through_hole exclude_from_pos_files exclude_from_bom allow_missing_courtyard)", '\t(net_tie_pad_groups "1,2,3")']
    for ly, (p, w, *_r) in board.items():
        i = 0
        while i < len(p) - 1:                              # merge samples while the line stays straight and as wide
            j = i + 1
            while j + 1 < len(p) and _straight(p[i:j + 2]) and abs(w[i:j + 2].max() - w[i:j + 2].min()) < 0.03:
                j += 1
            f.append(f'\t(fp_line (start {p[i, 0]:.4f} {m * p[i, 1]:.4f}) (end {p[j, 0]:.4f} {m * p[j, 1]:.4f}) '
                     f'(stroke (width {w[i:j + 1].min():.3f}) (type solid)) (layer "{ly}") (uuid "{u(f"{ly}{i}")}"))')
            i = j
    for n, (x, y) in PADS.items():
        f.append(f'\t(pad "{pin[n]}" thru_hole circle (at {x} {m * y}) (size {PAD_D} {PAD_D}) (drill {PAD_DRILL}) (layers "*.Cu" "*.Mask") (uuid "{u("pad" + n)}"))')
    for k, (x, y) in enumerate(VIAS):                       # tented
        f.append(f'\t(pad "3" thru_hole circle (at {x} {m * y}) (size {VIA_D} {VIA_D}) (drill {VIA_DRILL}) (layers "*.Cu") (uuid "{u(f"via{k}")}"))')
    return "\n".join(f + [")"]) + "\n"


def _straight(q, tol=0.004) -> bool:
    d = q[-1] - q[0]
    n = np.hypot(*d)
    return n < 1.5 and n > 0 and bool(np.all(np.abs(d[0] * (q[:, 1] - q[0, 1]) - d[1] * (q[:, 0] - q[0, 0])) / n < tol))


def least_gap(board) -> float:
    """The least gap (mm) inside a winding: each layer's band against itself, two gaps or more apart along it, and
    against the vias, but for the stretch that ends on them."""
    from shapely.geometry import LineString, Point
    from shapely.strtree import STRtree
    worst = 9.9
    for p, w, i0, i1 in board.values():
        segs = [LineString(p[i:i + 2]).buffer(min(w[i], w[i + 1]) / 2) for i in range(len(p) - 1)]
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        tree = STRtree(segs)
        for i, q in enumerate(segs):
            for j in tree.query(q.buffer(0.3)):
                if s[j] - s[i + 1] > 3.0:
                    worst = min(worst, q.distance(segs[j]))
        for v in VIAS:
            c = Point(v).buffer(VIA_D / 2)
            worst = min([worst] + [c.distance(q) for q, a in zip(segs[:i1], s) if s[i1 - 1] - a > 1.5])
    return worst


def v1_winding() -> dict:
    """v1's turns on the same measure: 0.5 mm wires at 2.05 mm, one turn a layer."""
    out = {}
    for ly in Y_LAYER:
        q = dense(np.array([(28.0, 2.05), (-13.0, 2.05), (-13.0, -2.05), (28.0, -2.05)]))
        out[ly] = q
    sp = []
    for up in (-1, 1):
        for ly, q in out.items():
            r = np.column_stack([-q[:, 1], np.full(len(q), up * Y_LAYER[ly]), q[:, 0]]) * 1e-3
            sp.append((r if up < 0 else r[::-1], 1.0))
    eta, dev, _ = score(sp)
    probe = json.loads((ROOT / "results" / "probe_v15.json").read_text(encoding="utf-8"))
    return {"mt_per_m_per_a": eta, "linearity": dev, "ohm": probe["v1"]["turns_mohm"] / 1e3, "nh": probe["v1"]["nh"]}


def bars_eddy() -> float:
    """Slowest decay (s) of currents round a 1/4 inch square bar of NdFeB, the only bulk metal near: mu0 sigma a^2 / (2 pi^2)."""
    return tf.MU0 * (1 / 1.5e-6) * 6.35e-3 ** 2 / (2 * math.pi ** 2)


def main() -> None:
    lin, ni, no, step = CHOSEN
    psi, sheet = Sheets().solve(lin, step)
    fams = [Family(psi[0], +1), Family(psi[1], -1)]
    s = min(f.levels[-1] / (n + 1 + f.front) for f, n in zip(fams, (ni, no)))
    board, _ = build(lin, ni, no, s, psi)
    r = summary(lin, ni, no, s, psi)
    sp = space(board)
    r |= {"nh": inductance(sp) * 1e9, "sheet_w_at_0.4_t_m": sheet * 0.16}
    r["least_gap_mm"] = least_gap(board)
    assert r["least_gap_mm"] >= 0.125, r["least_gap_mm"]           # what the board house takes: 5 mil
    r["max_t_per_m"] = r["mt_per_m_per_a"] * CURRENT_CAP / 1e3
    v1 = v1_winding()
    v1["w_at_0.4_t_m"] = (400 / v1["mt_per_m_per_a"]) ** 2 * v1["ohm"]
    bore = sum(np.hypot(*np.diff(board["In1.Cu"][0], axis=0).T)) * 1e-3
    r["field_off_the_centre_ut_per_a"] = score(sp)[2] * 1e6
    OUT.write_text(json.dumps({"v1.5": r, "v1": v1, "copper": {"gap_mm": GAP, "inner": "0.5 oz x 2 in parallel", "outer": "1 oz",
                   "trace_length_in1_mm": bore * 1e3}, "bar_eddy_decay_us": bars_eddy() * 1e6}, indent=1, default=float) + "\n", encoding="utf-8")
    FP_DIR.mkdir(parents=True, exist_ok=True)
    for name, mir in (("Winding_v15_Main", False), ("Winding_v15_Aux", True)):
        (FP_DIR / f"{name}.kicad_mod").write_text(footprint(name, board, mir), encoding="utf-8")
    for n, d in (("v1.5", r), ("v1", v1)):
        print(f"{n:5s}", ", ".join(f"{k} {v:.3g}" if isinstance(v, (float, np.floating)) else f"{k} {v}" for k, v in d.items()))
    print(f"eddy currents in the bars die in {bars_eddy() * 1e6:.1f} us")


if __name__ == "__main__":
    if "search" in sys.argv:
        _S = Sheets()
        for r in sorted(search(), key=lambda r: (r["turns_in"], r["turns_out"], r["linearity"])):
            print(" ".join(f"{k}={v:.3g}" if isinstance(v, float) else f"{k}={v}" for k, v in r.items()))
    else:
        main()
