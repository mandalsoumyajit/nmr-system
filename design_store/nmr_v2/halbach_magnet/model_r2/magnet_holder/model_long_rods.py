"""B0 uniformity of a 4-bar Halbach dipole of 2-inch NdFeB bars, against the rev-3 magnet.

    python magnet_holder/model_long_rods.py

The candidate: the bars in hand, 1/4" x 1/4" square x 2" long N45, magnetised through a 1/4"
face (a Halbach dipole needs that; bars magnetised along their length make no transverse field),
in the rev-3 layout: on the x and y axes at one centre radius, the side bars magnetised +x and the
top and bottom bars -x (the k = 2 rule), so B0 lies along +x.  The baseline is rev 3 itself: four
1" x 1/4" x 1/4" N52 square bars at 9.099 mm (magnet_holder/geometry.py); a 1" N45 bar at the
same radius separates the effect of the length from that of the grade.

For each it reports B0 at the centre and f0, the on-axis +-100 ppm and +-1000 ppm lengths, and the
spread of |B| (peak to peak and rms, ppm) over two volumes:
* the water in a 5 mm NMR tube (r <= 2.1 mm, |z| <= 2.5 mm), the rev-3 figure of merit;
* the 2929SQ coil's interior (|x| <= 3.0, |y| <= 2.9, |z| <= 3.65 mm), the whole sensitive volume;
split into its axial part (on axis) and its transverse part (the z = 0 plane).

Then what it means for imaging with frequency encoding: the spread in kHz against what the probe's
gradient makes across the sample (89.42 mT/m/A at the 4.49 A cap), and the readout distortion
(the B0 error over the gradient, mm).  And what a holder must hold: the change in the centre
frequency and in the spread for one rod 0.1 mm out radially or sideways, 0.5 mm along z, its
magnetisation 1 degree off, or 1 K warmer (-0.12 %/K for NdFeB Br).

The rods are point-dipole lattices (MRSpinDynamics finite_magnet_array_b0); the lattice is refined
until the ppm figures settle, and the result says how far they moved.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, __import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics") + "/PythonSpinDynamics/src")

from magnet_holder import geometry as g  # noqa: E402
from spin_dynamics.fields.magnetostatics import GAMMA_PROTON, FiniteMagnetRod, finite_magnet_array_b0  # noqa: E402

OUT = HERE.parent / "results" / "magnet_long_rods.json"
IN = 25.4
D_ROD = 0.25 * IN                  # 6.35 mm
L_LONG = 2.0 * IN                  # 50.8 mm
BR_N42 = 1.30                      # N42: Br 1.28-1.32 T (13.2 kG nominal); 1.30 used
BR_N45 = 1.35                      # N45 (the rods in hand): Br 1.32-1.38 T; 1.35 used
BR_N52 = g.BR_T                    # 1.48
TC_BR = -0.0012                    # NdFeB Br, per K
G_PER_A = 89.42e-3                 # T/m/A, the probe's z gradient (RF doc 12.2)
I_MAX = 4.49                       # A, the driver's cap
GAMMA_HZ = GAMMA_PROTON / (2 * math.pi)


# ------------------------------------------------------------------ geometry
def halbach(r_c: float, length: float, br: float, shape: str, size: float) -> list[FiniteMagnetRod]:
    """Four rods on the axes at radius r_c (mm): +x and -x rods magnetised +x, +y and -y rods -x."""
    out = []
    for phi in (0, 90, 180, 270):
        c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
        m = 1.0 if phi in (0, 180) else -1.0
        kw = {"radius": size / 2 * 1e-3} if shape == "cylinder" else {"width": size * 1e-3}
        out.append(FiniteMagnetRod(center=(r_c * c * 1e-3, r_c * s * 1e-3, 0.0), length=length * 1e-3,
                                   br=(m * br, 0.0, 0.0), shape=shape, **kw))
    return out


def new_design(r_c: float = g.R_C, length: float = L_LONG, br: float = BR_N45) -> list[FiniteMagnetRod]:
    """The bars in hand: 1/4 in square, N45."""
    return halbach(r_c, length, br, "square", D_ROD)


def rev3() -> list[FiniteMagnetRod]:
    return halbach(g.R_C, g.BAR_L, BR_N52, "square", g.BAR_W)


# ------------------------------------------------------------------ sample volumes
def water_points(n_r: int = 6, n_t: int = 16, n_z: int = 11) -> np.ndarray:
    r, t, z = np.meshgrid(np.linspace(0, 2.1, n_r), np.linspace(0, 2 * np.pi, n_t + 1)[:-1],
                          np.linspace(-2.5, 2.5, n_z), indexing="ij")
    return np.unique(np.column_stack([(r * np.cos(t)).ravel(), (r * np.sin(t)).ravel(), z.ravel()]).round(9), axis=0)


def coil_points(n: int = 9, n_z: int = 13) -> np.ndarray:
    x, y, z = np.meshgrid(np.linspace(-3.0, 3.0, n), np.linspace(-2.9, 2.9, n), np.linspace(-3.65, 3.65, n_z), indexing="ij")
    return np.column_stack([x.ravel(), y.ravel(), z.ravel()])


class Model:
    def __init__(self, n_cross: int = 13, n_length: int = 161):
        self.n_cross, self.n_length = n_cross, n_length

    def field(self, pts_mm: np.ndarray, rods: list[FiniteMagnetRod]) -> np.ndarray:
        return finite_magnet_array_b0(np.asarray(pts_mm, float) * 1e-3, rods, n_cross=self.n_cross,
                                      n_length=self.n_length, chunk_size=64)

    def stats(self, rods: list[FiniteMagnetRod], length_mm: float) -> dict:
        b0v = self.field(np.zeros((1, 3)), rods)[0]
        b0 = float(np.linalg.norm(b0v))
        out = {"B0_mT": b0 * 1e3, "f0_MHz": GAMMA_HZ * b0 / 1e6,
               "B0_angle_deg": float(math.degrees(math.atan2(b0v[1], b0v[0])))}
        z = np.linspace(0, min(0.5 * length_mm + 10, 40), 401)
        bz = np.linalg.norm(self.field(np.column_stack([0 * z, 0 * z, z]), rods), axis=1)
        dev = np.abs(bz - b0) / b0
        for tol, key in ((1e-4, "axial_100ppm_mm"), (1e-3, "axial_1000ppm_mm")):
            idx = np.where(dev > tol)[0]
            out[key] = float(2 * z[idx[0]]) if idx.size else float(2 * z[-1])
        for name, pts in (("water", water_points()), ("coil", coil_points())):
            b = np.linalg.norm(self.field(pts, rods), axis=1)
            ppm = (b - b0) / b0 * 1e6
            out[f"{name}_pp_ppm"] = float(ppm.max() - ppm.min())
            out[f"{name}_rms_ppm"] = float(np.sqrt(np.mean((ppm - ppm.mean()) ** 2)))
            ax = np.abs(pts[:, 0]) + np.abs(pts[:, 1]) < 1e-9
            pl = np.abs(pts[:, 2]) < 1e-9
            out[f"{name}_axial_pp_ppm"] = float(np.ptp(ppm[ax]))
            out[f"{name}_transverse_pp_ppm"] = float(np.ptp(ppm[pl]))
            out[f"{name}_pp_kHz"] = out[f"{name}_pp_ppm"] * 1e-6 * GAMMA_HZ * b0 / 1e3
        return out


def imaging(st: dict) -> dict:
    """The B0 spread against the gradient's spread over the sample (readout distortion)."""
    g_max = G_PER_A * I_MAX                                   # T/m
    span = 5.0e-3                                             # the 5 mm sample
    grad_khz = GAMMA_HZ * g_max * span / 1e3
    d_b = st["water_pp_ppm"] * 1e-6 * st["B0_mT"] * 1e-3      # T
    return {"gradient_T_per_m": g_max, "gradient_spread_over_5mm_kHz": grad_khz,
            "B0_spread_over_water_kHz": st["water_pp_kHz"],
            "ratio_B0_to_gradient_spread": st["water_pp_kHz"] / grad_khz,
            "readout_distortion_mm": d_b / g_max * 1e3,
            "pixels_across_5mm_at_1px_distortion": span / (d_b / g_max) if d_b > 0 else float("inf")}


def perturbations(m: Model, base_rods: list[FiniteMagnetRod], base: dict) -> dict:
    """One rod (the +x side rod) off by each tolerance: the change in f0 and in the water spread."""
    out = {}
    r0 = base_rods[0]
    cx, cy, cz = r0.center
    cases = {
        "radial_+0.1mm": replace(r0, center=(cx + 1e-4, cy, cz)),
        "sideways_+0.1mm": replace(r0, center=(cx, cy + 1e-4, cz)),
        "axial_+0.5mm": replace(r0, center=(cx, cy, cz + 5e-4)),
        "magnetisation_1deg": replace(r0, br=(r0.br[0] * math.cos(math.radians(1)), r0.br[0] * math.sin(math.radians(1)), 0.0)),
        "1K_warmer": replace(r0, br=tuple(v * (1 + TC_BR) for v in r0.br)),
    }
    for name, rod in cases.items():
        st = m.stats([rod] + base_rods[1:], L_LONG)
        out[name] = {"df0_kHz": (st["f0_MHz"] - base["f0_MHz"]) * 1e3,
                     "water_pp_ppm": st["water_pp_ppm"], "dwater_pp_ppm": st["water_pp_ppm"] - base["water_pp_ppm"],
                     "B0_angle_deg": st["B0_angle_deg"]}
        print(f"  {name:20s} df0 {out[name]['df0_kHz']:+8.2f} kHz, water spread {st['water_pp_ppm']:8.0f} ppm "
              f"({out[name]['dwater_pp_ppm']:+.0f}), B0 tilt {st['B0_angle_deg']:+.3f} deg", flush=True)
    all_warm = new_design(br=BR_N45 * (1 + TC_BR))
    st = m.stats(all_warm, L_LONG)
    out["all_1K_warmer"] = {"df0_kHz": (st["f0_MHz"] - base["f0_MHz"]) * 1e3}
    return out


def main() -> None:
    res: dict = {"assumptions": {
        "bars": "1/4 x 1/4 x 2 in NdFeB N45 squares, magnetised through a 1/4 in face (needed for a Halbach dipole)",
        "Br_N45_T": BR_N45, "Br_rev3_N52_T": BR_N52, "r_c_mm": g.R_C,
        "water": "r <= 2.1 mm, |z| <= 2.5 mm", "coil": "|x| <= 3.0, |y| <= 2.9, |z| <= 3.65 mm (2929SQ interior)"}}

    # the lattice: refine until the ppm figures settle
    conv = {}
    for nc, nl in ((9, 81), (13, 161), (17, 241)):
        st = Model(nc, nl).stats(new_design(), L_LONG)
        conv[f"{nc}x{nl}"] = {k: st[k] for k in ("B0_mT", "water_pp_ppm", "coil_pp_ppm", "axial_100ppm_mm")}
        print(f"lattice {nc}x{nl}: B0 {st['B0_mT']:.3f} mT, water {st['water_pp_ppm']:.0f} ppm, coil {st['coil_pp_ppm']:.0f} ppm",
              flush=True)
    res["convergence"] = conv
    m = Model(13, 161)

    designs = {
        "rev3: 1in N52 square bars": (rev3(), g.BAR_L),
        "1in N45 square bars (same radius)": (new_design(length=IN), IN),
        "2in N45 square bars (the bars in hand)": (new_design(), L_LONG),
    }
    res["designs"] = {}
    for name, (rods, length) in designs.items():
        st = m.stats(rods, length)
        st["imaging"] = imaging(st)
        res["designs"][name] = st
        print(f"{name:38s} B0 {st['B0_mT']:6.1f} mT, f0 {st['f0_MHz']:6.3f} MHz, axial +-100 ppm {st['axial_100ppm_mm']:5.2f} mm, "
              f"+-1000 ppm {st['axial_1000ppm_mm']:5.2f} mm | water {st['water_pp_ppm']:6.0f} ppm pp "
              f"(axial {st['water_axial_pp_ppm']:5.0f}, transverse {st['water_transverse_pp_ppm']:5.0f}), {st['water_pp_kHz']:6.1f} kHz | "
              f"coil {st['coil_pp_ppm']:6.0f} ppm pp, {st['coil_rms_ppm']:5.0f} rms", flush=True)

    res["radius_sweep"] = {}
    for r_c in (7.5, 8.0, 8.5, 9.099, 9.5, 10.0, 11.0, 12.0):
        st = m.stats(new_design(r_c=r_c), L_LONG)
        res["radius_sweep"][f"{r_c:.3f}"] = {k: st[k] for k in ("B0_mT", "f0_MHz", "water_pp_ppm", "coil_pp_ppm",
                                                                  "water_axial_pp_ppm", "water_transverse_pp_ppm")}
        print(f"  R_c {r_c:6.3f} mm: B0 {st['B0_mT']:6.1f} mT ({st['f0_MHz']:6.3f} MHz), water {st['water_pp_ppm']:6.0f} ppm "
              f"(axial {st['water_axial_pp_ppm']:5.0f}, transverse {st['water_transverse_pp_ppm']:5.0f}), coil {st['coil_pp_ppm']:6.0f}",
              flush=True)

    base = res["designs"]["2in N45 square bars (the bars in hand)"]
    print("tolerances (one rod):", flush=True)
    res["tolerances"] = perturbations(m, new_design(), base)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
