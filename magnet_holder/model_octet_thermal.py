"""Thermal effects on the eight-bar ring in the rev-4 holder: expansion, gradients, clamps.

    python magnet_holder/model_octet_thermal.py

The ring is geometry_rev4.py's: eight 1/4" x 1/4" x 2" N45 bars seated on datum faces in a
machined aluminium body.  Every geometric number comes from that file.

1. A UNIFORM temperature change.  The holder's datum faces move with the holder's expansion
   (aluminium 23.6 ppm/K; PA12 about 100 ppm/K for comparison), the bars grow with NdFeB's own
   (anisotropic: +5.2 ppm/K along the magnetisation, -0.8 ppm/K across it; the mean 2.2 ppm/K is
   used for the square section, -0.8 for the length), and Br falls 0.12 %/K.  Each effect alone and
   together, for +10 K: the change in f0 and in the spread over the water sample.
2. HEAT FROM INSIDE THE BORE (the gradient traces on the probe boards: 485 mOhm, 9.8 W at the
   4.49 A cap while on; RF is negligible).  A 2-D steady conduction solve on the z = 0 section,
   0.1 mm grid: aluminium (167 W/m K) or PA12 (0.2), NdFeB 9, air 0.026 in the pocket clearances;
   1 W per body length in at the bore, out by convection (10 W/m^2 K, natural convection plus
   radiation) from the outer faces; the end faces are ignored (they add about 20 % area, so the
   rises are slightly high).  Cases: heat in uniformly round the bore, through the two board flats,
   and through the top flat alone.  Reported per watt: each bar's mean rise, the spread between
   bars, and what that does to the field (each bar's Br at its temperature, and its datum moved by
   the holder's mean expansion along its ray from the centre: an approximation adequate because
   the expansion term is the small one).  And the lumped time constant of the whole magnet.
3. MISMATCH between aluminium and NdFeB where they are held together: the change in clamp
   preload per kelvin for a rigid set screw and for a spring plunger, the shear strain per kelvin
   in a bond along the bar, and the axial room the bars need.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
import model_rod_octet as oct8  # noqa: E402
from magnet_holder import geometry_rev4 as g  # noqa: E402
from spin_dynamics.fields.magnetostatics import FiniteMagnetRod  # noqa: E402

OUT = HERE.parent / "results" / "magnet_octet_thermal.json"

A_AL, A_PA12 = 23.6e-6, 100e-6        # 1/K, holder materials
A_PAR, A_PERP = 5.2e-6, -0.8e-6       # sintered NdFeB, along / across the magnetisation
A_BAR_W = 0.5 * (A_PAR + A_PERP)      # the square section (one side each way)
A_SS = 16e-6                          # 316 stainless set screw
TC_BR = -0.0012                       # 1/K
K_AL, K_PA12, K_NDFEB, K_AIR = 167.0, 0.2, 9.0, 0.026   # W/m K
H_CONV = 10.0                         # W/m^2 K, outer faces
RHO_C = {"Al": 2700 * 896, "PA12": 1010 * 1600, "NdFeB": 7500 * 440}   # J/m^3 K


# ------------------------------------------------------------------ the ring as field sources
def rods(dT_bars=None, holder_alpha: float = 0.0, dT_holder=0.0, br_tc: bool = True) -> list[FiniteMagnetRod]:
    """The seated bars after a temperature change.  dT_bars: per-bar temperature change (K) for Br
    and the bar's own size; dT_holder: the holder's change (K), scalar or per-bar (that bar's
    datum moves with the holder's expansion along its ray)."""
    dT_bars = np.zeros(8) if dT_bars is None else np.broadcast_to(np.asarray(dT_bars, float), (8,))
    dT_hold = np.broadcast_to(np.asarray(dT_holder, float), (8,))
    out = []
    h0 = g.BAR_W / 2
    for k in range(8):
        sh = 1.0 + holder_alpha * dT_hold[k]
        w = g.BAR_W * (1.0 + A_BAR_W * dT_bars[k])
        length = g.BAR_L * (1.0 + A_PERP * dT_bars[k])
        phi = math.radians(45.0 * k)
        if k % 2 == 0:
            e = g.POCKET_H * sh - w / 2
            gap = max(0.0, g.SEAT_W * sh - e) * math.tan(math.radians(g.SEAT_ANGLE_DEG))
            r = g.FLOOR_OUT_R * sh - gap - w / 2 if k in g.OUTER_SEAT else g.FLOOR_R * sh + gap + w / 2
            cx, cy = r * math.cos(phi), r * math.sin(phi)
        else:
            sx, sy = math.copysign(1, math.cos(phi)), math.copysign(1, math.sin(phi))
            cx = sx * ((g.D_DG - h0) * sh + w / 2)
            cy = sy * ((g.D_DG + h0) * sh - w / 2)
        br = g.BR_T * (1.0 + (TC_BR * dT_bars[k] if br_tc else 0.0))
        out.append(FiniteMagnetRod(center=(cx * 1e-3, cy * 1e-3, 0.0), length=length * 1e-3,
                                   br=(br * math.cos(2 * phi), br * math.sin(2 * phi), 0.0),
                                   shape="square", width=w * 1e-3))
    return out


def field_case(m, rs) -> dict:
    st = m.stats(rs, g.BAR_L)
    return {"f0_MHz": st["f0_MHz"], "water_pp_ppm": st["water_pp_ppm"], "water_axial_pp_ppm": st["water_axial_pp_ppm"],
            "water_transverse_pp_ppm": st["water_transverse_pp_ppm"], "B0_mT": st["B0_mT"]}


# ------------------------------------------------------------------ 2-D conduction
def assemble(holder_k: float, h: float = 0.1, ends: bool = False) -> dict:
    """The z = 0 section's conduction matrix (W/m K per unit length) and its boundaries.  ends:
    also lose heat through the two end faces (each cell to ambient at H_CONV over its share of the
    end area, 2 h^2 / BODY_L per unit length), which makes the section's total conductance the
    lumped model's."""
    n = int(round(2 * g.S / h))
    xs = -g.S + h * (np.arange(n) + 0.5)
    X, Y = np.meshgrid(xs, xs, indexing="xy")              # row i is y, column j is x
    mat = g.classify(X, Y)
    inside = (np.abs(X) <= g.S) & (np.abs(Y) <= g.S)
    bore = (X * X + Y * Y <= g.BORE_R ** 2) & (np.abs(X) <= g.X_FLAT) & (np.abs(Y) <= g.Y_FLAT)
    solid = inside & ~bore                                  # conduction domain: everything but the bore
    k = np.where(mat == 1, holder_k, np.where(mat >= 2, K_NDFEB, K_AIR))
    idx = -np.ones(mat.shape, dtype=np.int64)
    idx[solid] = np.arange(solid.sum())
    N = int(solid.sum())
    rows, cols, vals = [], [], []
    g_amb = np.zeros(N)                                     # conductance to ambient, per cell
    hm = h * 1e-3
    edge_cells, outer_cells = [], []                        # (p, x, y) at the bore; (p, x, y, di, dj) outside
    for i, j in zip(*np.nonzero(solid)):
        p = idx[i, j]
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ii, jj = i + di, j + dj
            if 0 <= ii < n and 0 <= jj < n and solid[ii, jj]:
                kk = 2 * k[i, j] * k[ii, jj] / (k[i, j] + k[ii, jj])     # harmonic mean; face/len = 1 in 2-D
                rows.append(p)
                cols.append(idx[ii, jj])
                vals.append(-kk)
            elif 0 <= ii < n and 0 <= jj < n and bore[ii, jj]:
                edge_cells.append((p, X[i, j], Y[i, j]))
            else:                                                       # outer face: convection
                g_amb[p] += H_CONV * hm
                outer_cells.append((p, X[i, j], Y[i, j], di, dj))
    if ends:
        g_amb += H_CONV * 2 * hm * hm / (g.BODY_L * 1e-3)
    vals = np.asarray(vals)
    diag = g_amb + np.bincount(np.asarray(rows), weights=-vals, minlength=N)
    A = sp.csr_matrix((np.concatenate([vals, diag]), (np.concatenate([rows, np.arange(N)]), np.concatenate([cols, np.arange(N)]))),
                      shape=(N, N))
    return {"A": A, "g_amb": g_amb, "n": n, "h": h, "X": X, "Y": Y, "mat": mat, "solid": solid, "idx": idx,
            "edge": np.array(edge_cells), "outer": np.array(outer_cells)}


def bore_source(sys_: dict, source: str) -> np.ndarray:
    """Per-cell share (sums to 1) of heat put in at the bore wall."""
    edge, h = sys_["edge"], sys_["h"]
    if source == "uniform":
        w = np.ones(len(edge))
    elif source == "flats":
        w = (np.abs(edge[:, 2]) >= g.Y_FLAT - 2 * h).astype(float)
    elif source == "top flat":
        w = (edge[:, 2] >= g.Y_FLAT - 2 * h).astype(float)
    else:
        raise ValueError(source)
    b = np.zeros(sys_["A"].shape[0])
    np.add.at(b, edge[:, 0].astype(int), w / w.sum())
    return b


def solve(holder_k: float, source: str, h: float = 0.1, p_per_len: float = 1.0 / (g.BODY_L * 1e-3)):
    """Steady temperature rise (K) on the z = 0 section for p_per_len W/m in at the bore."""
    s = assemble(holder_k, h)
    n, X, Y, mat, solid = s["n"], s["X"], s["Y"], s["mat"], s["solid"]
    T = spla.spsolve(s["A"].tocsc(), p_per_len * bore_source(s, source))
    field = np.full(mat.shape, np.nan)
    field[solid] = T
    out = {"bars_K": [float(np.nanmean(field[mat == 2 + kk])) for kk in range(8)],
           "mean_K": float(np.nanmean(field[solid])), "max_K": float(np.nanmax(field)), "min_K": float(np.nanmin(field))}
    # mean holder temperature along each bar's ray, origin to the bar centre (for its datum's expansion)
    ray = []
    for b in g.bars():
        t = np.linspace(0, 1, 200)
        px, py = b.cx * t, b.cy * t
        jj = np.clip(((px + g.S) / h).astype(int), 0, n - 1)
        ii = np.clip(((py + g.S) / h).astype(int), 0, n - 1)
        v = field[ii, jj]
        ray.append(float(np.nanmean(v)))
    out["ray_mean_K"] = ray
    return out


def lumped(holder: str) -> dict:
    """Heat capacity, conductance to air and time constant of the whole magnet (body, bars, ends)."""
    h = 0.1
    xs = -g.S + h * (np.arange(int(2 * g.S / h)) + 0.5)
    X, Y = np.meshgrid(xs, xs)
    mat = g.classify(X, Y)
    a_cell = (h * 1e-3) ** 2
    L = g.BODY_L * 1e-3
    v_hold = float((mat == 1).sum()) * a_cell * L
    v_bar = 8 * (g.BAR_W * 1e-3) ** 2 * g.BAR_L * 1e-3
    C = v_hold * RHO_C[holder] + v_bar * RHO_C["NdFeB"]
    area = 4 * (2 * g.S * 1e-3) * L + 2 * (2 * g.S * 1e-3) ** 2
    G = H_CONV * area
    return {"C_J_per_K": C, "G_W_per_K": G, "tau_min": C / G / 60, "rise_K_per_W": 1 / G,
            "holder_mass_g": v_hold * (2700 if holder == "Al" else 1010) * 1e3}


def main() -> None:
    res: dict = {"assumptions": {
        "alpha_Al": A_AL, "alpha_PA12": A_PA12, "alpha_NdFeB_par": A_PAR, "alpha_NdFeB_perp": A_PERP,
        "Br_tc_per_K": TC_BR, "k_W_per_mK": {"Al": K_AL, "PA12": K_PA12, "NdFeB": K_NDFEB, "air": K_AIR},
        "h_conv_W_per_m2K": H_CONV}}
    m = mlr.Model(9, 81)

    # 1. uniform +10 K
    dT = 10.0
    base = field_case(m, rods())
    cases = {
        "aluminium expansion only": rods(dT_bars=dT, holder_alpha=A_AL, dT_holder=dT, br_tc=False),
        "PA12 expansion only": rods(dT_bars=dT, holder_alpha=A_PA12, dT_holder=dT, br_tc=False),
        "Br only": rods(dT_bars=dT, br_tc=True) if False else _br_only(dT),
        "aluminium, all": rods(dT_bars=dT, holder_alpha=A_AL, dT_holder=dT, br_tc=True),
    }
    res["uniform"] = {"dT_K": dT, "base": base, "cases": {}}
    print(f"base: f0 {base['f0_MHz']:.4f} MHz, water {base['water_pp_ppm']:.0f} ppm", flush=True)
    for name, rs in cases.items():
        c = field_case(m, rs)
        d = {"df0_kHz_per_K": (c["f0_MHz"] - base["f0_MHz"]) * 1e3 / dT,
             "dB0_ppm_per_K": (c["B0_mT"] / base["B0_mT"] - 1) * 1e6 / dT,
             "dwater_pp_ppm": c["water_pp_ppm"] - base["water_pp_ppm"], **c}
        res["uniform"]["cases"][name] = d
        print(f"+{dT:.0f} K, {name:26s}: df0 {d['df0_kHz_per_K']:+7.2f} kHz/K ({d['dB0_ppm_per_K']:+7.1f} ppm/K), "
              f"water {c['water_pp_ppm']:6.0f} ppm ({d['dwater_pp_ppm']:+.1f})", flush=True)

    # 2. heat from the bore, 1 W
    res["bore_heat_1W"] = {}
    for holder, kh, alpha in (("aluminium", K_AL, A_AL), ("PA12", K_PA12, A_PA12)):
        for source in ("uniform", "flats", "top flat"):
            s = solve(kh, source)
            tb = np.array(s["bars_K"])
            rs = rods(dT_bars=tb, holder_alpha=alpha, dT_holder=np.array(s["ray_mean_K"]), br_tc=True)
            rs_br = rods(dT_bars=tb, br_tc=True)
            rs_flat = rods(dT_bars=np.full(8, tb.mean()), holder_alpha=alpha, dT_holder=np.full(8, tb.mean()), br_tc=True)
            c, c_br, c_flat = field_case(m, rs), field_case(m, rs_br), field_case(m, rs_flat)
            s.update({"bar_spread_K": float(tb.max() - tb.min()), "bar_mean_K": float(tb.mean()),
                      "df0_kHz": (c["f0_MHz"] - base["f0_MHz"]) * 1e3,
                      "water_pp_ppm": c["water_pp_ppm"], "dwater_pp_ppm": c["water_pp_ppm"] - base["water_pp_ppm"],
                      "dwater_pp_ppm_Br_only": c_br["water_pp_ppm"] - base["water_pp_ppm"],
                      "dwater_pp_ppm_if_bars_all_at_their_mean": c_flat["water_pp_ppm"] - base["water_pp_ppm"]})
            res["bore_heat_1W"][f"{holder}, {source}"] = s
            print(f"1 W, {holder:9s} {source:9s}: bars +{tb.mean():6.3f} K mean, {s['bar_spread_K']:.4f} K between bars "
                  f"(section {s['min_K']:.3f}..{s['max_K']:.3f} K) -> df0 {s['df0_kHz']:+8.2f} kHz, water "
                  f"{s['dwater_pp_ppm']:+7.1f} ppm (Br alone {s['dwater_pp_ppm_Br_only']:+7.1f}, uniform at the mean "
                  f"{s['dwater_pp_ppm_if_bars_all_at_their_mean']:+6.1f})", flush=True)
    res["lumped"] = {"aluminium": lumped("Al"), "PA12": lumped("PA12")}
    for k_, v in res["lumped"].items():
        print(f"lumped, {k_}: C {v['C_J_per_K']:.0f} J/K, G {v['G_W_per_K']:.3f} W/K -> {v['rise_K_per_W']:.1f} K/W, "
              f"tau {v['tau_min']:.0f} min, holder {v['holder_mass_g']:.0f} g", flush=True)

    # 3. mismatch where aluminium holds NdFeB
    w, L = g.BAR_W, g.BAR_L
    thread = g.S - (g.D_DG + g.BAR_W / 2 + 2 * g.POCKET_CLEAR)       # diagonal clamp's thread length in the body
    dx = ((A_AL - A_BAR_W) * w + (A_AL - A_SS) * thread) * 1e3      # um/K: datum-to-thread grows more than bar + screw
    k_rigid = 50.0                                                  # N/um: steel set screw on NdFeB (ESTIMATE)
    k_plunger = 40.0 / 1000.0                                       # N/um: a plunger giving 40 N over 1 mm of stroke
    res["mismatch"] = {
        "clamp_opening_um_per_K": dx,
        "rigid_set_screw": {"stiffness_N_per_um_ESTIMATE": k_rigid, "preload_change_N_per_K": -k_rigid * dx},
        "spring_plunger_40N_1mm": {"preload_change_N_per_K": -k_plunger * dx},
        "bond_full_length_50um": {"shear_strain_per_K": (A_AL - A_PERP) * (L / 2) / 0.05},
        "axial_growth_difference_um_per_K": (A_AL - A_PERP) * L * 1e3,
        "axial_room_per_end_mm": g.AXIAL_GAP,
        "axial_room_covers_K": g.AXIAL_GAP * 2 / ((A_AL - A_PERP) * L),
    }
    mm = res["mismatch"]
    print(f"clamp opens {dx:.3f} um/K: rigid set screw {mm['rigid_set_screw']['preload_change_N_per_K']:+.1f} N/K, "
          f"spring plunger {mm['spring_plunger_40N_1mm']['preload_change_N_per_K']:+.4f} N/K; full-length 50 um bond "
          f"{mm['bond_full_length_50um']['shear_strain_per_K']:.4f} shear/K; bars {mm['axial_growth_difference_um_per_K']:.2f} um/K "
          f"shorter than the body, 2 x {g.AXIAL_GAP} mm covers {mm['axial_room_covers_K']:.0f} K", flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


def _br_only(dT: float) -> list[FiniteMagnetRod]:
    """Br at +dT, geometry unchanged."""
    return [replace(r, br=tuple(v * (1 + TC_BR * dT) for v in r.br)) for r in rods()]


if __name__ == "__main__":
    main()
