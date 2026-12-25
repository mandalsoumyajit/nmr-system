"""v1.5's magnet: field, gradient, build errors, stray field, the force on every bar, and filling the ring.

    python magnet_holder/model_v15_magnet.py

The bars are exact uniformly magnetised cuboids (model_v1_gradient.py), mu_r = 1.  The force on a bar is the
integral of its surface charge, Br.n / mu0, times the other bars' exact field over its two charged faces
(Gauss-Legendre); the torque is about its own axis.  Checked against the filed v2 forces
(results/magnet_octet_forces.json, a different method) and v1's.

Reported, and written to results/magnet_v15.json for the stiffness model, the CAD checks and the jig:
* B0, f0 for the catalogue's Br and for v1's measured shortfall, the spread and |grad B| over the water;
* the same with random build errors: position, bar tilt, Br and magnetisation angle, all bars;
* what 0.1 mm of shim under each bar's seat does to the gradient at the centre, as a vector;
* the stray field along the probe, where its ferrites sit;
* forces in the full ring and at every stage of filling, and each bar's slide in from the guide's loading face.
"""

from __future__ import annotations

import json
import math
import sys

import numpy as np

import model_v1_gradient as m
import model_v1_size_scaling as s
from magnet_holder import geometry_rev4 as g4
from magnet_holder import geometry_v15 as g

OUT = m.ROOT / "results" / "magnet_v15.json"
MU0 = 4e-7 * math.pi
ORDER = (0, 4, 2, 6, 1, 5, 3, 7)                            # v2's: +x -x +y -y, then the diagonal pairs
V1_REAL = 17.46 / 18.29                                     # v1 as measured, over v1 as drawn
DZ = (57, 54, 51, 48, 45, 40, 35, 30, 25, 20, 15, 10, 5, 2, 0)
MUS = (0.2, 0.3, 0.5)
WATER = m.water(6000, 2.1, 2.5)


def ring(br=g.BR_T):
    return [dict(c=np.array([b.cx, b.cy, 0.0]), w=g.BAR_W, length=g.BAR_L, br=br * np.array([b.mx, b.my, 0.0])) for b in g.bars()]


# ------------------------------------------------------------------ forces
def charge(b, nt=12, nz=48):
    """Quadrature points (mm) and charge x area / mu0 (A m) on the two faces bar b's magnetisation crosses."""
    x, wx = np.polynomial.legendre.leggauss(nt)
    z, wz = np.polynomial.legendre.leggauss(nz)
    br = float(np.linalg.norm(b["br"]))
    n = b["br"] / br
    t = np.array([-n[1], n[0], 0.0])
    h, L = b["w"] / 2, b["length"] / 2
    X, Z = np.meshgrid(x * h, z * L, indexing="ij")
    dA = np.outer(wx * h, wz * L).ravel() * 1e-6
    p = np.outer(X.ravel(), t) + np.outer(Z.ravel(), [0, 0, 1.0])
    return np.concatenate([b["c"] + n * h + p, b["c"] - n * h + p]), np.concatenate([dA, -dA]) * br / MU0


def force(b, others):
    """(Fx, Fy, Fz in N, torque about its own axis in N mm) on bar b."""
    if not others:
        return np.zeros(4)
    p, q = charge(b)
    dF = q[:, None] * s.field(p, others)
    r = p - b["c"]
    return np.array([*dF.sum(0), float(np.sum(r[:, 0] * dF[:, 1] - r[:, 1] * dF[:, 0]))])


def check_forces():
    filed = json.loads((m.ROOT / "results" / "magnet_octet_forces.json").read_text(encoding="utf-8"))["full_ring"]
    r4 = s.ring([g4.R_AX, g4.R_DG] * 4, g4.BAR_W, g4.BAR_L, g4.BR_T)
    for k in (0, 1, 2):
        f, q = force(r4[k], [b for j, b in enumerate(r4) if j != k]), filed[g.NAMES[k]]
        want = np.array([q["Fx_N"], q["Fy_N"], q["Fz_N"], q["torque_about_axis_Nmm"]])
        print(f"check, v2's {g.NAMES[k]:5s} bar: F {np.round(f, 2)}, filed {np.round(want, 2)}")
        assert np.all(abs(f - want) < 0.02 * np.abs(want).max() + 1e-6)
    v1 = s.ring([s.g.R_C] * 4)
    f = [force(v1[k], [b for j, b in enumerate(v1) if j != k]) for k in (0, 1)]
    print(f"check, v1: side bar {f[0][0]:+.2f} N, top bar {f[1][1]:+.2f} N (filed -13.94, +16.60)")
    assert abs(f[0][0] + 13.94) < 0.1 and abs(f[1][1] - 16.60) < 0.1


def seat(k, f):
    """Normal force on bar k's seat: an axial bar's two bevels raise it."""
    side = float(np.hypot(f[0], f[1]))
    return side / math.cos(math.radians(g.SEAT_ANGLE_DEG)) if k % 2 == 0 else side


def filling(bars):
    """Each stage of filling: the new bar slides in along z with the ones before it seated."""
    stages = []
    for n, k in enumerate(ORDER):
        placed, rows = list(ORDER[:n]), []
        for dz in DZ:
            new = dict(bars[k], c=bars[k]["c"] + [0, 0, dz])
            f = force(new, [bars[j] for j in placed])
            old = {j: force(bars[j], [new] + [bars[i] for i in placed if i != j]) for j in placed}
            rows.append(dict(dz_mm=dz, side_N=float(np.hypot(*f[:2])), seat_N=seat(k, f), Fz_N=float(f[2]), torque_Nmm=float(f[3]),
                             F=[float(v) for v in f],
                             placed={g.NAMES[j]: dict(F=[float(v) for v in q], seat_N=seat(j, q)) for j, q in old.items()}))
        # friction only acts over the length already in the pocket or guide: all of it, so take the whole seat force
        push = {str(mu): max(mu * r["seat_N"] + r["Fz_N"] for r in rows) for mu in MUS}
        walk = {g.NAMES[j]: max(r["placed"][g.NAMES[j]]["F"][2] for r in rows) for j in placed}
        stages.append(dict(bar=g.NAMES[k], placed=[g.NAMES[j] for j in placed], rows=rows, push_N=push, pull_in_N=max(0.0, -min(r["Fz_N"] for r in rows)),
                           side_at_loading_face_N=rows[0]["side_N"], walk_out_N=walk))
        print(f"fill {n + 1} {g.NAMES[k]:5s}: side force {rows[0]['side_N']:.2f} N at the loading face, up to {max(r['side_N'] for r in rows):.1f} N; "
              f"push {push['0.2']:.1f}-{push['0.5']:.1f} N; drawn in by up to {stages[-1]['pull_in_N']:.1f} N; "
              f"seated bars pushed out by up to {max(walk.values(), default=0):.1f} N", flush=True)
    return stages


# ------------------------------------------------------------------ field quality
def median_g(bars, pts):
    size = np.linalg.norm(m.size_and_gradient(tilted(pts, bars))[1], axis=1)
    return float(np.median(size))


def tilted(p, bars):
    """The bars' field, each turned by its ``turn`` (rad about x and y) if it has one."""
    b = np.zeros_like(p)
    for q in bars:
        R = m.rotation((*q["turn"], 0.0)) if "turn" in q else np.eye(3)
        b += m.bar_field((p - q["c"]) @ R, q["w"], q["length"], q["br"]) @ R.T
    return b


def wrong(bars, rng, pos, br, deg):
    """Bars with random errors: each END out by ``pos`` mm rms in x and y, Br by ``br``, magnetisation by ``deg``."""
    out = []
    for q in bars:
        a, b = rng.normal(size=(2, 2)) * pos
        mid, tilt = (a + b) / 2, (a - b) / q["length"]
        out.append(dict(q, c=q["c"] + [*mid, 0.0], turn=(-tilt[1], tilt[0]),
                        br=m.rotation((0, 0, math.radians(deg) * rng.normal())) @ q["br"] * (1 + br * rng.normal())))
    return out


def main():
    check_forces()
    bars, res = ring(), {}
    q = s.study(bars)
    f0 = q["b0_mt"] * 1e-3 * m.HZ_PER_T / 1e6
    res["ring"] = dict(q, r_ax_mm=g.R_AX, r_dg_mm=g.R_DG, br_t=g.BR_T, f0_mhz=f0, f0_with_v1_shortfall_mhz=f0 * V1_REAL)
    print(f"\nperfect: B0 {q['b0_mt']:.1f} mT, f0 {f0:.2f} MHz ({f0 * V1_REAL:.2f} with v1's shortfall); spread {q['spread_ppm']:.0f} ppm; |G| median "
          f"{q['median_g']:.3f}, 90 % {q['g90']:.3f} T/m; one bar 0.1 mm out {q['g_bar_out_0p1mm']:.3f}, 1 % strong {q['g_bar_1pct']:.3f} T/m")
    assert abs(f0 - 18.3) < 0.05                             # the filed ring is the 18.3 MHz one

    pts, rng = m.with_neighbours(WATER[:800]), np.random.default_rng(3)
    v1 = [dict(b) for b in s.ring([s.g.R_C] * 4)]
    res["errors"] = {}
    for pos, br, deg, name in ((0.05, 0.01, 1.0, "small"), (0.1, 0.02, 1.0, "v1's limit"), (0.15, 0.03, 1.5, "poor")):
        t = [np.percentile([median_g(wrong(b, rng, pos, br, deg), pts) for _ in range(120)], (10, 50, 90)) for b in (bars, v1)]
        res["errors"][name] = dict(end_mm=pos, br=br, deg=deg, v15_g=[float(v) for v in t[0]], v1_g=[float(v) for v in t[1]])
        print(f"errors, {name:11s} (ends {pos} mm, Br {100 * br:.0f} %, {deg} deg): median |G| {t[0][1]:.2f} T/m (80 % within {t[0][0]:.2f}-{t[0][2]:.2f}); "
              f"v1 with the same {t[1][1]:.2f} ({t[1][0]:.2f}-{t[1][2]:.2f})", flush=True)

    c = m.with_neighbours(m.CENTRE)
    base = m.size_and_gradient(s.field(c, bars))[1][0]
    res["shim_0p1mm"] = {}
    for k, b in enumerate(bars):
        out = b["c"] / np.linalg.norm(b["c"])
        d = 0.1 * (-out if k in g.OUTER_SEAT else out) if k % 2 == 0 else 0.1 * np.array([math.copysign(1, b["c"][0]), 0, 0])
        v = m.size_and_gradient(s.field(c, [dict(x, c=x["c"] + d) if j == k else x for j, x in enumerate(bars)]))[1][0] - base
        res["shim_0p1mm"][g.NAMES[k]] = [round(float(x), 4) for x in v[:2]]
    print("a 0.1 mm shim under one bar's seat adds (d|B|/dx, d|B|/dy) T/m:", res["shim_0p1mm"])

    x = np.array([28.7, 45, 49, 53, 60, 62.5, 70, 82.3, 97])
    b = {n: np.linalg.norm(s.field(np.column_stack([0 * x, 0 * x, x]), r), axis=1) * 1e3 for n, r in (("v15", bars), ("v1", v1))}
    res["stray_on_axis_mt"] = {n: {f"{a:g}": round(float(v), 3) for a, v in zip(x, q_)} for n, q_ in b.items()}
    print("stray field on the axis (mT):", res["stray_on_axis_mt"])

    full = [force(q_, [o for o in bars if o is not q_]) for q_ in bars]
    res["full_ring"] = {g.NAMES[k]: [float(v) for v in f] for k, f in enumerate(full)}
    print("full ring (Fx, Fy, Fz N; torque N mm):", {k: np.round(v, 1).tolist() for k, v in res["full_ring"].items()})
    res["order"], res["filling"] = [g.NAMES[k] for k in ORDER], filling(bars)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    sys.exit(main())
