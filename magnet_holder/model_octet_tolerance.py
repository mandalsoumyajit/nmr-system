"""How exactly an 8-bar 2-inch Halbach dipole must be built: one bar off, against the ideal ring.

    python magnet_holder/model_octet_tolerance.py

The ring is the recommended one: eight 1/4" x 1/4" x 2" N45 bars on two radii inside the rev-3
bore and wall limits, at f0 about 20.3 MHz (model_octet_axial.py RECOMMENDED), spreading B0 by about
1250 ppm over the water sample.  Each case moves one bar (the +x one; for the diagonal case the
one at 45 degrees) or changes its magnet, and reports the water sample's spread (r <= 2.1 mm, |z| <= 2.5 mm) and the shift of the centre
frequency: what the holder's positioning and the rods' matching must achieve.
"""

from __future__ import annotations

import json
import math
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

OUT = HERE.parent / "results" / "magnet_octet_tolerance.json"


def main() -> None:
    m = mlr.Model(13, 161)
    d = json.loads(ax.OUT.read_text(encoding="utf-8"))["by_f0"][ax.RECOMMENDED]
    r_c = f"r_ax {d['r_ax_mm']}, r_dg {d['r_dg_mm']}"
    ring = rad.ring2(d["r_ax_mm"], d["r_dg_mm"])
    d1x, d1y, d1z = ring[1].center
    u = 1e-3 * 0.05 / math.sqrt(2)
    base_pp = oct8.spread(m, ring, 2.1, 2.5)
    f = lambda rods: mlr.GAMMA_HZ * float(sum(v * v for v in m.field(mlr.np.zeros((1, 3)), rods)[0]) ** 0.5)
    f_base = f(ring)
    r0 = ring[0]
    cx, cy, cz = r0.center
    bx = r0.br[0]
    cases = {
        "radial +0.05 mm": replace(r0, center=(cx + 5e-5, cy, cz)),
        "sideways +0.05 mm": replace(r0, center=(cx, cy + 5e-5, cz)),
        "radial +0.01 mm": replace(r0, center=(cx + 1e-5, cy, cz)),
        "sideways +0.01 mm": replace(r0, center=(cx, cy + 1e-5, cz)),
        "axial +0.5 mm": replace(r0, center=(cx, cy, cz + 5e-4)),
        "diagonal bar radial +0.05 mm": ("dg", replace(ring[1], center=(d1x + u, d1y + u, d1z))),
        "magnetisation 1 deg off": replace(r0, br=(bx * math.cos(math.radians(1)), bx * math.sin(math.radians(1)), 0.0)),
        "Br 1 % low": replace(r0, br=(0.99 * bx, 0.0, 0.0)),
        "1 K warmer (Br -0.12 %)": replace(r0, br=((1 + mlr.TC_BR) * bx, 0.0, 0.0)),
    }
    res = {"ring": f"8 N45 bars at {r_c} mm", "ideal_water_pp_ppm": base_pp, "cases": {}}
    print(f"ideal ({r_c} mm): water {base_pp:.0f} ppm, f0 {f_base / 1e6:.4f} MHz", flush=True)
    for name, rod in cases.items():
        if isinstance(rod, tuple):
            rods = [ring[0], rod[1]] + ring[2:]
        else:
            rods = [rod] + ring[1:]
        pp = oct8.spread(m, rods, 2.1, 2.5)
        df = (f(rods) - f_base) / 1e3
        res["cases"][name] = {"water_pp_ppm": pp, "added_ppm": pp - base_pp, "df0_kHz": df}
        print(f"  {name:26s} water {pp:7.0f} ppm ({pp - base_pp:+7.0f}), df0 {df:+8.2f} kHz", flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
