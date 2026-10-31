"""Why sliding whole 2" bars along z does not flatten the axial field, and what split bars would do.

    python magnet_holder/model_octet_split.py

model_octet_axial.py slid opposite pairs of the eight-bar ring along z (+dz / -dz, which keeps
|B| symmetric through the centre) and found dz = 0 best for every pattern up to 16 mm.  This
extends that to 30 mm, where a spread-apart pair should start to dip at its centre: the inversion
symmetry those pairs keep still allows xz and yz terms, and they grow faster than the dip helps.

A z-MIRROR-symmetric change has no such terms: two pieces at each position, one at +z and one at
-z, with a gap between them (the bars in hand are single 2" pieces, so this is what 1" pieces, or
2" bars cut in half, would allow).  This scans the gap at the recommended (20.3 MHz) ring of
model_octet_axial.py, where removing a thin slab of magnet at z = 0 puts a dip in the axial
profile that cancels the bars' fall-off.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
import model_octet_axial as ax  # noqa: E402
import model_octet_radii as rad  # noqa: E402
import model_rod_octet as oct8  # noqa: E402

OUT = HERE.parent / "results" / "magnet_octet_split.json"


def split(r_ax: float, r_dg: float, gap: float) -> list:
    """Each bar of the ring replaced by two 1" halves at +-z with `gap` (mm) between them."""
    half = mlr.L_LONG / 2
    out = []
    for r in ax.ring3(r_ax, r_dg, (0,) * 8, 0.0):
        for s in (1, -1):
            out.append(replace(r, length=half * 1e-3, center=(r.center[0], r.center[1], s * (half + gap) / 2 * 1e-3)))
    return out


def main() -> None:
    base = json.loads(ax.OUT.read_text(encoding="utf-8"))["by_f0"][ax.RECOMMENDED]
    ra, rd = base["r_ax_mm"], base["r_dg_mm"]
    res: dict = {"ring": {"r_ax_mm": ra, "r_dg_mm": rd}, "staggered_far": {}, "split_gap": {}}
    m = mlr.Model(9, 81)
    for name in ("diagonal", "axial", "all, same sense"):
        for dz in (18, 21, 24, 27, 30):
            rods = ax.ring3(ra, rd, ax.PATTERNS[name], dz)
            pp, b = oct8.spread(m, rods, 2.1, 2.5), rad.b0(m, rods) * 1e3
            res["staggered_far"][f"{name}, dz {dz}"] = {"water_pp_ppm": pp, "B0_mT": b}
            print(f"staggered {name:16s} dz {dz:2d} mm: water {pp:7.0f} ppm, B0 {b:5.1f} mT", flush=True)
    m = mlr.Model(9, 161)                   # the halves need the finer z lattice
    for gap in (0.0, 0.05, 0.08, 0.1, 0.12, 0.15, 0.2, 0.3, 0.5):
        st = m.stats(split(ra, rd, gap), mlr.L_LONG + gap)
        res["split_gap"][f"{gap}"] = {k: st[k] for k in ("B0_mT", "f0_MHz", "water_pp_ppm", "water_axial_pp_ppm",
                                                         "water_transverse_pp_ppm", "coil_pp_ppm")}
        print(f"split, gap {gap:4.2f} mm: B0 {st['B0_mT']:5.1f} mT ({st['f0_MHz']:6.3f} MHz), water {st['water_pp_ppm']:6.0f} ppm "
              f"(axial {st['water_axial_pp_ppm']:5.0f}, transverse {st['water_transverse_pp_ppm']:4.0f}), coil {st['coil_pp_ppm']:6.0f}",
              flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
