"""Can v1.5's holder be nylon?  How far the bars move as the plastic gives, and what that does to the field.

    python magnet_holder/model_v15_stiffness.py        (after model_v15_magnet.py)

Plane-strain finite elements (four-node squares) on the holder's cross-section, loaded where each bar bears on
it by the full ring's forces: an axial bar on the two bevels of its seat, a diagonal bar on its two datum walls
at the corner its twist pivots on, with the set screws that stop the twist pushing back on the outer wall.
The bars are rigid; the length along the bore carries the load evenly.  The same code runs on v2's section
(0.9 mm walls beside its gradient slot), which is why v2 is aluminium, and is checked against a clamped strip.

Two moduli for MJF PA12: 1700 MPa (HP's data sheet, short term) and a third of it for years under load.  The
second is an ASSUMPTION: HP publishes no creep modulus.  The movements then go through the field model:
* as they are: every bar of a kind moves alike, so they mostly shift f0;
* with each bar's movement scaled by its own random +-30 % (rms), for uneven printing or creep: this makes a gradient.
Also: the nylon's thermal expansion, and one side of the holder warmer than the other.
Writes results/magnet_v15_stiffness.json.
"""

from __future__ import annotations

import json
import math

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

import model_v1_gradient as m
import model_v1_size_scaling as s
import model_v15_magnet as mg
from magnet_holder import geometry_rev4 as g4
from magnet_holder import geometry_v15 as g

OUT = m.ROOT / "results" / "magnet_v15_stiffness.json"
E_SHORT, CREEP, NU = 1700.0, 3.0, 0.40                      # MPa; ASSUMED ratio; PA12
CTE = 100e-6                                                # per K, PA12
TC_BR = -0.0012                                             # NdFeB, per K
STRENGTH = 48.0                                             # MPa, HP data sheet, tensile
N_SCREW, SCREW_A, SCREW_L = 3, math.pi / 4 * 2.4 ** 2, 6.0     # M3 nylon grub screws on each diagonal bar (taken as stiff as the PA12)


def quad(h):
    """Stiffness of an h x h plane-strain element of unit modulus with incompatible bending modes, and its centre B."""
    D = np.array([[1 - NU, NU, 0], [NU, 1 - NU, 0], [0, 0, (1 - 2 * NU) / 2]]) / ((1 + NU) * (1 - 2 * NU))
    xy = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])

    def B(a, b):
        dx, dy = xy[:, 0] * (1 + xy[:, 1] * b) / 4 * 2 / h, xy[:, 1] * (1 + xy[:, 0] * a) / 4 * 2 / h
        out = np.zeros((3, 12))
        out[0, 0:8:2], out[1, 1:8:2], out[2, 0:8:2], out[2, 1:8:2] = dx, dy, dy, dx
        qx, qy = -2 * a * 2 / h, -2 * b * 2 / h                                       # modes 1 - a^2 and 1 - b^2
        out[0, 8], out[2, 9], out[2, 10], out[1, 11] = qx, qx, qy, qy
        return out
    p = 1 / math.sqrt(3)
    K = sum(B(a, b).T @ D @ B(a, b) for a in (-p, p) for b in (-p, p)) * h * h / 4
    return K[:8, :8] - K[:8, 8:] @ np.linalg.solve(K[8:, 8:], K[8:, :8]), D @ B(0, 0)[:, :8]


class Section:
    def __init__(self, half_x, half_y, inside, h):
        """``inside(x, y)``: True where there is material."""
        self.h, self.nx, self.ny = h, round(2 * half_x / h), round(2 * half_y / h)
        self.x0, self.y0 = -half_x, -half_y
        cx, cy = self.x0 + (np.arange(self.nx) + 0.5) * h, self.y0 + (np.arange(self.ny) + 0.5) * h
        X, Y = np.meshgrid(cx, cy, indexing="ij")
        self.solid = inside(X, Y)
        i, j = np.nonzero(self.solid)
        n = lambda a, b: a * (self.ny + 1) + b
        nodes = np.stack([n(i, j), n(i + 1, j), n(i + 1, j + 1), n(i, j + 1)], 1)
        self.used, self.el = np.unique(nodes, return_inverse=True)
        self.el = self.el.reshape(-1, 4)
        self.xy = np.column_stack([self.x0 + (self.used // (self.ny + 1)) * h, self.y0 + (self.used % (self.ny + 1)) * h])
        self.centres = np.column_stack([cx[i], cy[j]])
        K, self.S = quad(h)
        dof = np.stack([2 * self.el, 2 * self.el + 1], 2).reshape(-1, 8)
        self.dof = dof
        self.K = coo_matrix((np.tile(K.ravel(), len(dof)), (np.repeat(dof, 8, 1).ravel(), np.tile(dof, (1, 8)).ravel()))).tocsr()

    def near(self, box):
        """Nodes on a material surface inside box (x0, x1, y0, y1)."""
        e = 1e-6
        x, y = self.xy.T
        hit = np.nonzero((x > box[0] - e) & (x < box[1] + e) & (y > box[2] - e) & (y < box[3] + e))[0]
        count = np.bincount(self.el.ravel(), minlength=len(self.xy))
        hit = hit[count[hit] < 4]
        assert len(hit), f"no surface node in {box}"
        return hit

    def solve(self, loads, clamp=None):
        """Displacements (mm at unit modulus) under loads [(nodes, (fx, fy) N per mm of length)]: rigid motion removed,
        or with the nodes in ``clamp`` held."""
        f = np.zeros(2 * len(self.xy))
        for nodes, (fx, fy) in loads:
            f[2 * nodes] += fx / len(nodes)
            f[2 * nodes + 1] += fy / len(nodes)
        x, y = (self.xy - self.xy.mean(0)).T
        R = np.zeros((len(f), 3))
        R[0::2, 0], R[1::2, 1], R[0::2, 2], R[1::2, 2] = 1, 1, -y, x
        R /= np.linalg.norm(R, axis=0)
        self.residual = float(np.abs(R.T @ f).max() / np.abs(f).sum())
        if clamp is None:
            f -= R @ (R.T @ f)
        a, b = int(np.argmin(x + y)), int(np.argmax(x - y))                         # three supports; the loads balance
        fixed = np.array([2 * a, 2 * a + 1, 2 * b + 1]) if clamp is None else np.concatenate([2 * clamp, 2 * clamp + 1])
        keep = np.setdiff1d(np.arange(len(f)), fixed)
        u = np.zeros(len(f))
        u[keep] = spsolve(self.K[keep][:, keep].tocsc(), f[keep])
        if clamp is None:
            u -= R @ np.linalg.lstsq(R, u, rcond=None)[0]
        return u.reshape(-1, 2)

    def von_mises(self, u):
        """At the element centres (MPa: the displacements were at unit modulus, so the stress is the true one)."""
        sx, sy, t = (u.reshape(-1)[self.dof] @ self.S.T).T
        sz = NU * (sx + sy)
        return np.sqrt(((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) / 2 + 3 * t ** 2)


def check_strip():
    """A 7 x 0.9 mm strip clamped at both ends under 1 N/mm: w = q L^4 / 384 EI, plus shear."""
    L, t, h = 7.0, 0.9, 0.05
    sec = Section(6.0, 3.0, lambda x, y: (np.abs(x) > L / 2) | (np.abs(y) < t / 2), h)
    top = sec.near((-L / 2 + h, L / 2 - h, t / 2, t / 2))
    mid = sec.near((-h, h, -t / 2, -t / 2))
    got = -float(sec.solve([(top, (0.0, -1.0))], clamp=np.nonzero(np.abs(sec.xy[:, 0]) > L / 2 - 1e-6)[0])[mid, 1].mean())
    beam = 1.0 * L ** 3 / (384 * t ** 3 / 12) * (1 - NU ** 2)
    shear = 1.0 * L / 8 / (5 / 6 * t / (2 * (1 + NU)))
    print(f"check, clamped strip: {got:.2f} per unit modulus; beam {beam:.2f} + shear {shear:.2f} = {beam + shear:.2f}")
    assert abs(got / (beam + shear) - 1) < 0.05


def pivot_reactions(b, F, tau, contacts, h):
    """A diagonal bar held against its twist by the least screw force: (that force, and the corner it turns about).

    As check_fit_rev4.clamp_force(): the twist would turn the bar about its outer corner, so it bears on the outer-y
    wall there and on the inner-x wall at that wall's outer-y end.  The field's pushes on the two walls resist the
    twist, and the screws, near the other end of the bar's face, do the rest."""
    sx, sy = math.copysign(1, b.cx), math.copysign(1, b.cy)
    px, py = b.cx + sx * h, b.cy + sy * h
    turn = tau + (b.cx - px) * F[1] - (b.cy - py) * F[0]                            # about the corner
    arm = float(np.mean([sx * (qy - py) for _, qy in contacts]))                    # torque per newton of screw, which pushes along -sx
    P = -turn / arm
    assert P > 0, "the screws push the wrong way"
    return P, (px, py)


def check_pivot():
    """v2's diagonal bar at twice its twist: check_fit_rev4.py and the v2 document need 74 N."""
    q = json.loads((m.ROOT / "results" / "magnet_octet_forces.json").read_text(encoding="utf-8"))["full_ring"]["+x+y"]
    P, _ = pivot_reactions(g4.bar(1), (q["Fx_N"], q["Fy_N"]), 2 * q["torque_about_axis_Nmm"], [c.contact for c in g4.screws() if c.name == "+x+y clamp"], g4.BAR_W / 2)
    print(f"check, v2's clamps at twice the twist: {P:.1f} N a bar (filed 74)")
    assert abs(P - 74) < 1


def loads_for(sec, bars, forces, length, pocket_box, screws, outer):
    """Every bar's push on the holder, N per mm of length, and the node sets that carry it."""
    h, out, seats, P_all = sec.h, [], {}, {}
    for b in bars:
        F, tau = np.array(forces[b.name][:2]), forces[b.name][3]
        x0, x1, y0, y1 = pocket_box(b)
        if b.k % 2 == 0:
            a = 0 if b.k in (0, 4) else 1                                           # the radial axis
            r = math.copysign(1, (b.cx, b.cy)[a])
            sign = r if b.k in outer else -r                                        # the way it is pushed
            wall = ((x1 if sign > 0 else x0) if a == 0 else (y1 if sign > 0 else y0))
            lo, hi = (y0, y1) if a == 0 else (x0, x1)
            sets = []
            for e, d in ((lo, -1.0), (hi, 1.0)):
                rng = (e, e + 0.6) if d < 0 else (e - 0.6, e)
                box = (wall - h / 2, wall + h / 2, *rng) if a == 0 else (*rng, wall - h / 2, wall + h / 2)
                n = sec.near(box)
                v = np.zeros(2)
                v[a], v[1 - a] = F[a] / 2, d * abs(F[a]) / 2 * math.tan(math.radians(30))
                out.append((n, v / length))
                sets.append(n)
            seats[b.name] = sets
        else:
            w = b.w / 2
            P, (px, py) = pivot_reactions(b, F, tau, screws[b.name], w)
            sx, sy = math.copysign(1, b.cx), math.copysign(1, b.cy)
            xin, xout = (x0, x1) if sx > 0 else (x1, x0)
            yout = y1 if sy > 0 else y0
            in_y = (py - 0.8, py) if py > b.cy else (py, py + 0.8)
            in_x = (px - 0.8, px) if px > b.cx else (px, px + 0.8)
            nx = sec.near((xin - h / 2, xin + h / 2, *in_y))
            ny = sec.near((*in_x, yout - h / 2, yout + h / 2))
            q = screws[b.name][0][1]
            ns = sec.near((xout - h / 2, xout + h / 2, q - 1.5, q + 1.5))
            out += [(nx, np.array([F[0] - sx * P, 0.0]) / length), (ny, np.array([0.0, F[1]]) / length), (ns, np.array([sx * P, 0.0]) / length)]
            seats[b.name] = [nx, ny, ns]
            P_all[b.name] = (P, (px, py), q)
    return out, seats, P_all


def movements(bars, seats, u, P_all):
    """Each bar's (dx, dy, turn) at unit modulus from where its seat went."""
    out = {}
    for b in bars:
        if b.k % 2 == 0:
            d = np.mean([u[n].mean(0) for n in seats[b.name]], 0)
            out[b.name] = [*d, 0.0]
        else:
            nx, ny, ns = seats[b.name]
            P, (px, py), q = P_all[b.name]
            ux, uy, us = u[nx, 0].mean(), u[ny, 1].mean(), u[ns, 0].mean()
            tip = -math.copysign(1, b.cx) * -P / N_SCREW * SCREW_L / SCREW_A        # the nylon screws shorten too: the bar follows them outward
            turn = -(us + tip - ux) / (q - py)                                      # the screws' ends against the corner
            out[b.name] = [float(ux - turn * (b.cy - py)), float(uy + turn * (b.cx - px)), float(turn)]
    return {k: [float(x) for x in v] for k, v in out.items()}


def v15_section(h):
    outl = [np.array(g.pocket(k)) for k in range(8)]
    boxes = {g.NAMES[k]: (*np.round(np.array([o[:, 0].min(), o[:, 0].max()]) / h) * h, *np.round(np.array([o[:, 1].min(), o[:, 1].max()]) / h) * h)
             for k, o in enumerate(outl)}

    def inside(x, y):
        hit = (np.abs(x) < g.X_FLAT) & (np.abs(y) < g.Y_FLAT)
        for x0, x1, y0, y1 in boxes.values():
            hit |= (x > x0) & (x < x1) & (y > y0) & (y < y1)
        return ~hit
    sec = Section(g.S_X, g.S_Y, inside, h)
    scr = {n: [(q.x, q.y) for q in g.screws() if g.NAMES[q.k] == n] for n in g.NAMES}
    return sec, g.bars(), (lambda b: boxes[b.name]), scr, g.OUTER_SEAT, g.BAR_L


def v2_section(h):
    outl = [np.array(g4.pocket(k)) for k in range(8)]
    snap = lambda v: np.round(np.asarray(v) / h) * h
    boxes = {g4.NAMES[k]: (*snap([o[:, 0].min(), o[:, 0].max()]), *snap([o[:, 1].min(), o[:, 1].max()])) for k, o in enumerate(outl)}
    sxa, sya, sxb, syb = snap([g4.SLOT_XA, g4.SLOT_YA, g4.SLOT_XB, g4.SLOT_YB])

    def inside(x, y):
        ax, ay = np.abs(x), np.abs(y)
        hit = ((ax < sxa) & (ay < sya)) | ((ax < sxb) & (ay < syb))
        for x0, x1, y0, y1 in boxes.values():
            hit |= (x > x0) & (x < x1) & (y > y0) & (y < y1)
        return ~hit
    S = round(g4.S / h) * h
    sec = Section(S, S, inside, h)
    scr = {n: [q.contact for q in g4.screws() if q.name.startswith(n + " clamp")] for n in g4.NAMES}
    return sec, g4.bars(), (lambda b: boxes[b.name]), scr, g4.OUTER_SEAT, g4.BAR_L


def run(make, forces, h):
    sec, bars, box, scr, outer, L = make(h)
    loads, seats, P = loads_for(sec, bars, forces, L, box, scr, outer)
    u = sec.solve(loads)
    return sec, bars, movements(bars, seats, u, P), {k: v[0] for k, v in P.items()}, sec.von_mises(u)


def moved(base, move, scale):
    out = []
    for q, name in zip(base, g.NAMES):
        dx, dy, t = np.array(move[name]) * scale[name]
        # the turn acts on the bar's body too, but near the axis only its magnetisation matters to first order
        out.append(dict(q, c=q["c"] + [dx, dy, 0.0], br=m.rotation((0, 0, t)) @ q["br"]))
    return out


def main():
    check_strip()
    check_pivot()
    f15 = json.loads(mg.OUT.read_text(encoding="utf-8"))["full_ring"]
    f4 = {k: [v["Fx_N"], v["Fy_N"], v["Fz_N"], v["torque_about_axis_Nmm"]]
          for k, v in json.loads((m.ROOT / "results" / "magnet_octet_forces.json").read_text(encoding="utf-8"))["full_ring"].items()}
    res = {"E_short_MPa": E_SHORT, "creep_factor_ASSUMED": CREEP, "sections": {}}
    for name, make, forces, hs in (("v1.5", v15_section, f15, (0.25, 0.125)), ("v2's shape", v2_section, f4, (0.25, 0.125))):
        rows = []
        for h in hs:
            sec, bars, mv, P, vm = run(make, forces, h)
            rows.append((mv, P, float(np.percentile(vm, 99.9))))
        coarse, (mv, P, peak) = rows[0][0], rows[1]
        res["sections"][name] = dict(move_um_per_GPa={k: [v[0] * 1.0, v[1] * 1.0, math.degrees(v[2]) / 1e3] for k, v in mv.items()},
                                     screw_N_total=P, peak_stress_MPa=peak, load_imbalance=sec.residual)
        show = lambda k, E: f"({mv[k][0] / E * 1e3:+.1f}, {mv[k][1] / E * 1e3:+.1f}) um, {math.degrees(mv[k][2]) / E:+.3f} deg"
        for what, E in (("nylon, at once", E_SHORT), ("nylon, after years (ASSUMED)", E_SHORT / CREEP), ("aluminium", 69000.0)):
            print(f"{name:10s} {what:29s} +x {show('+x', E)};  +y {show('+y', E)};  +x+y {show('+x+y', E)}")
        print(f"{'':10s} coarse mesh, nylon at once: +x {coarse['+x'][0] / E_SHORT * 1e3:+.1f} um, +y {coarse['+y'][1] / E_SHORT * 1e3:+.1f} um; "
              f"screws hold {max(P.values()):.0f} N per diagonal bar; stress up to {peak:.1f} MPa of {STRENGTH:.0f}")

    sec, bars, mv, P, _ = run(v15_section, f15, 0.125)

    ring = mg.ring()
    pts, rng = m.with_neighbours(mg.WATER[:1500]), np.random.default_rng(4)
    centre = lambda r: float(np.linalg.norm(s.field(m.CENTRE, r)))
    b0, g0 = centre(ring), mg.median_g(ring, pts)
    res["field"] = {}
    for what, E in (("at once", E_SHORT), ("after years", E_SHORT / CREEP)):
        even = moved(ring, mv, {k: 1 / E for k in g.NAMES})
        rough = [moved(ring, mv, {k: (1 + 0.3 * rng.normal()) / E for k in g.NAMES}) for _ in range(60)]
        c = m.with_neighbours(m.CENTRE)
        gc = [float(np.linalg.norm(m.size_and_gradient(s.field(c, r))[1])) for r in rough]
        q = dict(f0_shift_khz=(centre(even) / b0 - 1) * b0 * m.HZ_PER_T / 1e3, spread_ppm=s.study(even)["spread_ppm"], median_g=mg.median_g(even, pts),
                 uneven_median_g=float(np.median([mg.median_g(r, pts) for r in rough])), uneven_centre_g_rms=float(np.sqrt(np.mean(np.square(gc)))))
        res["field"][what] = q
        print(f"field, {what:11s}: f0 {q['f0_shift_khz']:+.0f} kHz, spread {q['spread_ppm']:.0f} ppm (rigid {s.study(ring)['spread_ppm']:.0f}), median |G| {q['median_g']:.3f} "
              f"(rigid {g0:.3f}); movements uneven by 30 %: {q['uneven_median_g']:.3f}, {q['uneven_centre_g_rms']:.3f} T/m rms at the centre")

    warm = [dict(q, c=q["c"] * (1 + CTE), br=q["br"] * (1 + TC_BR)) for q in ring]
    per_k = (centre(warm) - b0) * m.HZ_PER_T / 1e3
    nylon = (centre([dict(q, c=q["c"] * (1 + CTE)) for q in ring]) - b0) * m.HZ_PER_T / 1e3
    side = [dict(q, br=q["br"] * (1 + TC_BR * q["c"][0] / g.R_AX / 2), c=q["c"] * (1 + CTE * q["c"][0] / g.R_AX / 2)) for q in ring]
    gs = float(np.linalg.norm(m.size_and_gradient(s.field(m.with_neighbours(m.CENTRE), side))[1]))
    res["thermal"] = dict(f0_khz_per_k=per_k, of_which_nylon_khz_per_k=nylon, side_to_side_g_per_k=gs)
    print(f"thermal: f0 {per_k:+.1f} kHz/K, of which the nylon {nylon:+.1f}; one side 1 K warmer than the other: {gs:.4f} T/m")
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
