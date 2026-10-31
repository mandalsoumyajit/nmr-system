"""Forces and torques on the bars of the eight-bar ring: what the holder's walls and set screws hold.

    python magnet_holder/model_octet_forces.py

Each bar is a uniformly magnetised cuboid, so its field source is two sheets of magnetic surface
charge, sigma = Br/mu0 on the face its magnetisation leaves and -Br/mu0 on the opposite one.  The
force between two bars is the sum of the Coulomb forces between their sheets' patches:

    dF = Br_a Br_b dA_a dA_b (r_a - r_b) / (4 pi mu0 |r_a - r_b|^3)      (mu_r = 1)

and the torque about a bar's own axis is the sum of (r - centre) x dF.  This is exact up to the
patch size, also where faces nearly touch (split halves), where the point-dipole lattice of the
field models is not.  It is checked against rev 3 (simulate_b0.py, whose face sampling was fixed to
match: the side bars pulled in 13.94 N, the top/bottom bars pushed out 16.60 N) and refined.

Reported for the recommended ring (model_octet_axial.py RECOMMENDED, 20.3 MHz):
* the force and torque on each bar in the full ring, in the frame of its seat: radial (out of
  the bore) and tangential for the axial bars, x and y for the diagonal bars (whose corner seat
  takes the inward components and whose set screw must take the outward ones);
* every bar's force at each stage of filling the ring, in a stated order: the holder must hold
  the worst one, not just the full-ring one;
* the last bar's force as it slides in along z from the open end, axial and radial;
* for the split option (two 1" halves per position, 0.08 mm apart): the force pushing the halves
  apart, which a spacer and an end stop must hold.
Then the stresses: the bore-side and between-pocket walls as strips clamped at both ends, under
each bar's force spread over the wall it bears on.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
import model_octet_axial as ax  # noqa: E402
import model_octet_radii as rad  # noqa: E402
from magnet_holder import geometry as g  # noqa: E402
from spin_dynamics.fields.magnetostatics import MU0, FiniteMagnetRod  # noqa: E402

OUT = HERE.parent / "results" / "magnet_octet_forces.json"
ORDER = (0, 4, 2, 6, 1, 5, 3, 7)        # fill order: axial pairs, then diagonal pairs (k = 0..7, 45 deg steps)
NAMES = ("+x", "+x+y", "+y", "-x+y", "-x", "-x-y", "-y", "+x-y")


def _graded(a: float, b: float, n: int, fine_at: str | None) -> np.ndarray:
    """n cell edges from a to b; geometric toward one end ('a' or 'b') when fine_at is set."""
    if fine_at is None:
        return np.linspace(a, b, n + 1)
    u = (np.geomspace(1.0, 60.0, n + 1) - 1.0) / 59.0          # 0..1, finest at 0
    return a + (b - a) * u if fine_at == "a" else b - (b - a) * u


def sheets(rod: FiniteMagnetRod, n_t: int, n_z: int, fine_z: str | None = None):
    """Patch centres (m), charge weights Br*(m.n)*dA (T m^2) and the bar centre, for an axis-aligned
    square bar magnetised along a face normal."""
    c = np.array(rod.center)
    br = np.array(rod.br)
    brn = float(np.linalg.norm(br))
    m = br / brn
    h = rod.width / 2
    t = np.array([-m[1], m[0], 0.0])                          # in-plane tangent of the charged faces
    se = np.linspace(-h, h, n_t + 1)
    s = 0.5 * (se[1:] + se[:-1])
    ze = _graded(c[2] - rod.length / 2, c[2] + rod.length / 2, n_z, fine_z)
    z = 0.5 * (ze[1:] + ze[:-1])
    dA = np.outer(np.diff(se), np.diff(ze)).ravel()
    S, Z = np.meshgrid(s, z, indexing="ij")
    pts, q = [], []
    for sgn in (+1.0, -1.0):
        n = sgn * m
        P = c + n * h + np.outer(S.ravel(), t)
        P[:, 2] = Z.ravel()
        pts.append(P)
        q.append(brn * sgn * dA)
    return np.vstack(pts), np.concatenate(q), c


def force(a, b, chunk: int = 2048) -> np.ndarray:
    """Force (N) on sheet set a from sheet set b, and torque (N m) on a about its own centre's z axis."""
    Pa, qa, ca = a
    Pb, qb, _ = b
    F = np.zeros(3)
    tau = 0.0
    k = 1.0 / (4 * math.pi * MU0)
    for i in range(0, len(Pa), chunk):
        d = Pa[i:i + chunk, None, :] - Pb[None, :, :]
        r3 = np.linalg.norm(d, axis=2) ** 3
        dF = k * qa[i:i + chunk, None, None] * (qb[None, :, None] * d / r3[..., None]).sum(axis=1, keepdims=False)[:, None, :]
        dF = dF[:, 0, :]
        F += dF.sum(axis=0)
        rel = Pa[i:i + chunk] - ca
        tau += float(np.sum(rel[:, 0] * dF[:, 1] - rel[:, 1] * dF[:, 0]))
    return np.array([*F, tau])


def bar_forces(rods, idx, n_t: int, n_z: int) -> dict:
    """Force and torque on each bar in idx from every other bar in rods."""
    sh = [sheets(r, n_t, n_z) for r in rods]
    out = {}
    for i in idx:
        tot = np.zeros(4)
        for j in range(len(rods)):
            if j != i:
                tot += force(sh[i], sh[j])
        out[i] = tot
    return out


def seat_frame(k: int, f: np.ndarray) -> dict:
    """Components in the bar's seat frame."""
    phi = 2 * math.pi * k / 8
    rhat = np.array([math.cos(phi), math.sin(phi)])
    that = np.array([-math.sin(phi), math.cos(phi)])
    d = {"Fx_N": f[0], "Fy_N": f[1], "Fz_N": f[2], "F_radial_out_N": float(f[:2] @ rhat),
         "F_tangential_N": float(f[:2] @ that), "F_N": float(np.linalg.norm(f[:3])), "torque_about_axis_Nmm": f[3] * 1e3}
    if k % 2:                                                 # diagonal bar: the corner seat's two walls
        sx, sy = math.copysign(1, rhat[0]), math.copysign(1, rhat[1])
        d["F_out_along_x_N"] = float(sx * f[0])               # > 0: away from its x seat wall, held by the screw
        d["F_out_along_y_N"] = float(sy * f[1])
    return {k2: float(v) for k2, v in d.items()}


def wall_stress(force_n: float, span_mm: float, t_mm: float, length_mm: float) -> float:
    """Peak bending stress (MPa) in a wall strip clamped at both ends of its span, carrying force_n
    spread uniformly over span x length: sigma = q span^2 / (2 t^2)."""
    q = force_n / (span_mm * length_mm)                       # N/mm^2
    return q * span_mm ** 2 / (2 * t_mm ** 2)


def main() -> None:
    res: dict = {}

    # 1. the method against rev 3 (four 1" N52 bars at 9.099 mm)
    rev3 = mlr.rev3()
    f3 = bar_forces(rev3, [0, 1], 12, 48)
    res["check_rev3"] = {"side_bar_Fx_N": float(f3[0][0]), "top_bar_Fy_N": float(f3[1][1]),
                         "simulate_b0_lattice_full_face": {"side_bar_Fx_N": -13.936, "top_bar_Fy_N": 16.595}}
    print(f"rev 3: side bar Fx {f3[0][0]:+.3f} N (lattice -13.936), top bar Fy {f3[1][1]:+.3f} N (16.595)", flush=True)

    d = json.loads(ax.OUT.read_text(encoding="utf-8"))["by_f0"][ax.RECOMMENDED]
    r_ax, r_dg = d["r_ax_mm"], d["r_dg_mm"]
    ring = rad.ring2(r_ax, r_dg)
    res["ring"] = {"r_ax_mm": r_ax, "r_dg_mm": r_dg}

    # 2. convergence, then the full ring
    conv = {}
    for n_t, n_z in ((8, 64), (12, 96), (16, 160)):
        f = bar_forces(ring, [0, 1], n_t, n_z)
        conv[f"{n_t}x{n_z}"] = {"axial_bar_F_N": [float(v) for v in f[0][:3]], "diagonal_bar_F_N": [float(v) for v in f[1][:3]]}
        print(f"patches {n_t}x{n_z}: axial bar F {np.round(f[0][:3], 3)} N, diagonal bar F {np.round(f[1][:3], 3)} N", flush=True)
    res["convergence"] = conv
    NT, NZ = 12, 96
    full = bar_forces(ring, range(8), NT, NZ)
    res["full_ring"] = {NAMES[k]: seat_frame(k, full[k]) for k in range(8)}
    for k in range(8):
        s = res["full_ring"][NAMES[k]]
        extra = (f", out along x {s['F_out_along_x_N']:+.2f}, out along y {s['F_out_along_y_N']:+.2f}" if k % 2 else "")
        print(f"full ring {NAMES[k]:5s}: F {s['F_N']:6.2f} N (radial out {s['F_radial_out_N']:+7.2f}, tangential "
              f"{s['F_tangential_N']:+7.2f}{extra}), torque {s['torque_about_axis_Nmm']:+7.2f} N mm", flush=True)

    # 3. filling the ring: every bar present at every stage
    stages = []
    worst = {}
    for n in range(2, 9):
        present = list(ORDER[:n])
        sub = [ring[k] for k in present]
        f = bar_forces(sub, range(n), NT, NZ)
        st = {NAMES[k]: seat_frame(k, f[i]) for i, k in enumerate(present)}
        stages.append({"bars": [NAMES[k] for k in present], "forces": st})
        for name, v in st.items():
            if name not in worst or v["F_N"] > worst[name]["F_N"]:
                worst[name] = {**v, "stage_bars": n}
        print(f"stage {n} ({NAMES[ORDER[n - 1]]} in): " + ", ".join(f"{k} {v['F_N']:.1f}" for k, v in st.items()), flush=True)
    res["fill_order"] = [NAMES[k] for k in ORDER]
    res["stages"] = stages
    res["worst_while_filling"] = worst

    # 4. the last bar of each kind sliding in along z (from the open end, +z)
    slide = {}
    for k in (7, 6):                                          # last diagonal bar; an axial bar inserted last
        others = [ring[j] for j in range(8) if j != k]
        rows = []
        for dz in (0, 2, 5, 10, 15, 20, 25, 30, 40, 50, 60):
            moved = replace(ring[k], center=(ring[k].center[0], ring[k].center[1], dz * 1e-3))
            f = bar_forces([moved] + others, [0], NT, NZ)[0]
            s = seat_frame(k, f)
            rows.append({"dz_mm": dz, **s})
        slide[NAMES[k]] = rows
        peak = max(rows, key=lambda r: abs(r["Fz_N"]))
        print(f"slide-in {NAMES[k]}: peak axial force {peak['Fz_N']:+.2f} N at dz {peak['dz_mm']} mm "
              f"(+: pushed back out); full |F| at dz 0 {rows[0]['F_N']:.2f} N", flush=True)
    res["slide_in"] = slide

    # 5. split option: two 1" halves per position, 0.08 mm apart
    gap = 0.08
    half = mlr.L_LONG / 2
    halves = []
    for r in ring:
        for s in (+1, -1):
            halves.append(replace(r, length=half * 1e-3, center=(r.center[0], r.center[1], s * (half + gap) / 2 * 1e-3)))
    # the +z half of the +x bar (index 0), graded toward the gap; the -z half (index 1) graded toward it too
    sh = [sheets(h, NT, 96, fine_z=("a" if h.center[2] > 0 else "b")) for h in halves]
    f_pair = force(sh[0], sh[1])
    f_all = sum(force(sh[0], sh[j]) for j in range(1, len(sh)))
    res["split_halves"] = {"gap_mm": gap, "Fz_on_+z_half_from_its_partner_N": float(f_pair[2]),
                           "F_on_+z_half_total_N": [float(v) for v in f_all[:3]]}
    print(f"split halves (gap {gap} mm): +z half of the +x bar pushed {f_pair[2]:+.2f} N along z by its partner, "
          f"{f_all[2]:+.2f} N in total (F total {np.round(f_all[:3], 2)})", flush=True)

    # 6. walls: each bar's worst inward force on the wall in front of it, as a clamped strip
    span = 2 * g.POCKET_H                                     # 7.05 mm pocket width
    walls = {}
    for name, v in worst.items():
        k = NAMES.index(name)
        if k % 2 == 0:
            inward = max(0.0, -v["F_radial_out_N"])
            walls[name] = {"wall": "bore-side, 0.90 mm", "inward_N": inward,
                           "stress_MPa": wall_stress(inward, span, g.WALL_IN, mlr.L_LONG)}
        else:
            for ax_ in ("x", "y"):
                inward = max(0.0, -v[f"F_out_along_{ax_}_N"])
                walls[f"{name} ({ax_} wall)"] = {"wall": f"between pockets, {ax.WALL_POCKET} mm", "inward_N": inward,
                                                 "stress_MPa": wall_stress(inward, span, ax.WALL_POCKET, mlr.L_LONG)}
    res["wall_stress"] = walls
    for k_, v in walls.items():
        print(f"wall {k_:16s}: {v['inward_N']:5.2f} N inward -> {v['stress_MPa']:.2f} MPa ({v['wall']})", flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
