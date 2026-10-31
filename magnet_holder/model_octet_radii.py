"""Eight square bars on TWO radii: the diagonal bars' radius as the knob that restores uniformity.

    python magnet_holder/model_octet_radii.py

With eight 1/4" square bars every magnetisation is along +-x or +-y, so every bar sits square to
the axes: the four on the axes face the bore with a flat, the four on the diagonals with a corner.
The ring is then only four-fold symmetric in SHAPE, and the r^4 cos(4 theta) term that eight
equal elements cancel comes back (model_rod_octet.py: 2202 ppm over the water at 18.29 MHz, against
about 1000 ppm for round rods).  Putting the diagonal bars at their own radius r_dg gives one
knob for that one harmonic.  This scans (r_ax, r_dg), reports the water spread and B0, and for the
best pair at the rev-3 field (429.6 mT, 18.29 MHz) the full statistics and the spread's
sensitivity to r_dg (how finely an adjustable holder must set it).

Bars must not touch: adjacent axis-aligned squares at (r_ax, 0) and (r_dg/sqrt2, r_dg/sqrt2) clear
by 1 mm in y or in x.  The 9 x 81 lattice agrees with 13 x 161 to 0.01 % for these squares.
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
import model_rod_octet as oct8  # noqa: E402
from spin_dynamics.fields.magnetostatics import FiniteMagnetRod  # noqa: E402

OUT = HERE.parent / "results" / "magnet_octet_radii.json"
GAP = 1.0                                               # mm between adjacent bars


def ring2(r_ax: float, r_dg: float, br: float = mlr.BR_N45) -> list[FiniteMagnetRod]:
    """Eight axis-aligned square bars: on the axes at r_ax, on the diagonals at r_dg (mm)."""
    out = []
    for k in range(8):
        phi = 2 * math.pi * k / 8
        r = r_ax if k % 2 == 0 else r_dg
        out.append(FiniteMagnetRod(center=(r * math.cos(phi) * 1e-3, r * math.sin(phi) * 1e-3, 0.0),
                                   length=mlr.L_LONG * 1e-3, br=(br * math.cos(2 * phi), br * math.sin(2 * phi), 0.0),
                                   shape="square", width=mlr.D_ROD * 1e-3))
    return out


def fits(r_ax: float, r_dg: float) -> bool:
    d = r_dg / math.sqrt(2)
    return d - mlr.D_ROD >= GAP or abs(r_ax - d) - mlr.D_ROD >= GAP


def b0(m: mlr.Model, rods) -> float:
    return float(np.linalg.norm(m.field(np.zeros((1, 3)), rods)[0]))


def main() -> None:
    m = mlr.Model(9, 81)
    res: dict = {"scan": {}}
    best_by_rax = {}
    for r_ax in (11.0, 11.5, 12.0, 12.5, 13.0, 13.5):
        rows = []
        for r_dg in np.arange(r_ax - 2.0, r_ax + 2.01, 0.25):
            r_dg = round(float(r_dg), 3)
            if not fits(r_ax, r_dg):
                continue
            rods = ring2(r_ax, r_dg)
            rows.append({"r_dg": r_dg, "water_pp_ppm": oct8.spread(m, rods, 2.1, 2.5), "B0_mT": b0(m, rods) * 1e3})
        res["scan"][f"{r_ax}"] = rows
        best = min(rows, key=lambda r: r["water_pp_ppm"])
        best_by_rax[r_ax] = best
        print(f"r_ax {r_ax:5.2f}: best r_dg {best['r_dg']:5.2f} -> water {best['water_pp_ppm']:6.0f} ppm, B0 {best['B0_mT']:5.1f} mT "
              f"(equal radii: {next((r['water_pp_ppm'] for r in rows if r['r_dg'] == r_ax), float('nan')):6.0f} ppm)", flush=True)

    # refine: for each r_ax, the r_dg that minimises the spread (golden section), then the r_ax that gives 429.6 mT
    def best_dg(r_ax: float) -> tuple[float, float]:
        a, b = best_by_rax_near(r_ax) - 0.4, best_by_rax_near(r_ax) + 0.4
        f = lambda x: oct8.spread(m, ring2(r_ax, x), 2.1, 2.5)
        gr = (math.sqrt(5) - 1) / 2
        c, d = b - gr * (b - a), a + gr * (b - a)
        fc, fd = f(c), f(d)
        for _ in range(12):
            if fc < fd:
                b, d, fd = d, c, fc
                c = b - gr * (b - a)
                fc = f(c)
            else:
                a, c, fc = c, d, fd
                d = a + gr * (b - a)
                fd = f(d)
        x = 0.5 * (a + b)
        return x, f(x)

    def best_by_rax_near(r_ax: float) -> float:
        keys = sorted(best_by_rax)
        k0 = min(keys, key=lambda k: abs(k - r_ax))
        return best_by_rax[k0]["r_dg"] + (r_ax - k0)

    lo, hi = 11.0, 13.5
    for _ in range(9):
        mid = 0.5 * (lo + hi)
        x, _ = best_dg(mid)
        lo, hi = (mid, hi) if b0(m, ring2(mid, x)) > oct8.TARGET_T else (lo, mid)
    r_ax = round(0.5 * (lo + hi), 3)
    r_dg, _ = best_dg(r_ax)
    r_dg = round(r_dg, 3)
    rods = ring2(r_ax, r_dg)
    mf = mlr.Model(13, 161)
    st = mf.stats(rods, mlr.L_LONG)
    st["imaging"] = mlr.imaging(st)
    sens = {}
    for d in (-0.1, -0.05, +0.05, +0.1):
        sens[f"r_dg {d:+.2f} mm"] = oct8.spread(m, ring2(r_ax, r_dg + d), 2.1, 2.5)
    for d in (-0.1, +0.1):
        sens[f"r_ax {d:+.2f} mm"] = oct8.spread(m, ring2(r_ax + d, r_dg), 2.1, 2.5)
    res["rev3_field"] = {"r_ax_mm": r_ax, "r_dg_mm": r_dg, "stats": st, "spread_vs_radius_error_ppm": sens}
    print(f"at 18.29 MHz: r_ax {r_ax} mm, r_dg {r_dg} mm: B0 {st['B0_mT']:.1f} mT ({st['f0_MHz']:.3f} MHz), "
          f"water {st['water_pp_ppm']:.0f} ppm (axial {st['water_axial_pp_ppm']:.0f}, transverse {st['water_transverse_pp_ppm']:.0f}), "
          f"{st['water_pp_kHz']:.1f} kHz | coil {st['coil_pp_ppm']:.0f} ppm | distortion {st['imaging']['readout_distortion_mm']:.2f} mm",
          flush=True)
    for k, v in sens.items():
        print(f"  {k}: water {v:.0f} ppm", flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
