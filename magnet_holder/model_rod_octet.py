"""Eight 2-inch bars against four: whether doubling the bars removes the transverse error.

    python magnet_holder/model_rod_octet.py

model_long_rods.py found that four 2" bars fix the axial fall-off but leave a transverse spread of
tens of thousands of ppm over the water sample, scaling as R_c^-4: the r^4 cos(4 theta) harmonic
that a 4-element Halbach dipole leaves.  An 8-element dipole (bars every 45 degrees, the bar at
azimuth phi magnetised at 2 phi) cancels it, leaving r^8.  With eight elements every magnetisation
is along +-x or +-y, so every square bar sits square to the axes and is magnetised through a face;
the bars at 45 degrees point a corner at the bore.  This compares, for the 1/4" x 1/4" x 2" N45
bars in hand (ten of them: eight and two spares):
* four bars at 9.099 mm (the rev-3 holder radius) over the water sample and over smaller samples;
* eight bars at the smallest radius they fit (adjacent bars 1 mm apart: 0.707 R - 6.35 >= 1, so
  10.4 mm), wider, and at the radius that keeps the rev-3 frequency (B0 429.6 mT, 18.29 MHz).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
from spin_dynamics.fields.magnetostatics import FiniteMagnetRod  # noqa: E402

OUT = HERE.parent / "results" / "magnet_rod_octet.json"
TARGET_T = 0.4296                       # rev 3: 18.29 MHz


def ring(n_rods: int, r_c: float, br: float = mlr.BR_N45, length: float = mlr.L_LONG,
         shape: str = "square") -> list[FiniteMagnetRod]:
    """n bars at radius r_c (mm); the bar at azimuth phi magnetised at 2 phi, so B0 is along +x.

    Squares are axis-aligned, so with n = 8 (magnetisations along +-x, +-y) each is magnetised
    through a face; n = 4 the same."""
    size = {"radius": mlr.D_ROD / 2 * 1e-3} if shape == "cylinder" else {"width": mlr.D_ROD * 1e-3}
    out = []
    for k in range(n_rods):
        phi = 2 * math.pi * k / n_rods
        out.append(FiniteMagnetRod(center=(r_c * math.cos(phi) * 1e-3, r_c * math.sin(phi) * 1e-3, 0.0),
                                   length=length * 1e-3, br=(br * math.cos(2 * phi), br * math.sin(2 * phi), 0.0),
                                   shape=shape, **size))
    return out


def radius_for(m: mlr.Model, b0_t: float, n_rods: int = 8, lo: float = 10.4, hi: float = 14.0) -> float:
    """The ring radius (mm) that puts |B0| at b0_t, by bisection (B0 falls as the radius grows)."""
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        b = float(np.linalg.norm(m.field(np.zeros((1, 3)), ring(n_rods, mid))[0]))
        lo, hi = (mid, hi) if b > b0_t else (lo, mid)
    return round(0.5 * (lo + hi), 3)


def spread(m: mlr.Model, rods, r_max: float, half_z: float) -> float:
    r, t, z = np.meshgrid(np.linspace(0, r_max, 6), np.linspace(0, 2 * np.pi, 17)[:-1], np.linspace(-half_z, half_z, 9),
                          indexing="ij")
    pts = np.column_stack([(r * np.cos(t)).ravel(), (r * np.sin(t)).ravel(), z.ravel()])
    b = np.linalg.norm(m.field(pts, rods), axis=1)
    return float(np.ptp(b) / np.linalg.norm(m.field(np.zeros((1, 3)), rods)[0]) * 1e6)


def main() -> None:
    m = mlr.Model(13, 161)
    res: dict = {"four_rods_smaller_samples": {}, "rings": {}}
    four = ring(4, 9.099)
    for r_max, hz in ((2.1, 2.5), (1.5, 2.5), (1.0, 2.5), (0.5, 2.5)):
        pp = spread(m, four, r_max, hz)
        res["four_rods_smaller_samples"][f"r<={r_max}"] = pp
        print(f"4 rods at 9.099 mm, sample r <= {r_max} mm, |z| <= {hz}: {pp:7.0f} ppm", flush=True)
    r18 = radius_for(m, TARGET_T)
    res["r_c_for_18p29MHz_mm"] = r18
    for n, r_c in ((4, 9.099), (8, 10.4), (8, 11.0), (8, r18), (8, 13.0)):
        st = m.stats(ring(n, r_c), mlr.L_LONG)
        st["imaging"] = mlr.imaging(st)
        res["rings"][f"{n} rods at {r_c} mm"] = st
        print(f"{n} rods at {r_c:6.3f} mm: B0 {st['B0_mT']:6.1f} mT ({st['f0_MHz']:6.3f} MHz), angle {st['B0_angle_deg']:+.3f} deg | "
              f"water {st['water_pp_ppm']:6.0f} ppm (axial {st['water_axial_pp_ppm']:4.0f}, transverse "
              f"{st['water_transverse_pp_ppm']:6.0f}), {st['water_pp_kHz']:6.1f} kHz | coil {st['coil_pp_ppm']:7.0f} ppm | "
              f"readout distortion {st['imaging']['readout_distortion_mm']:.2f} mm", flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
