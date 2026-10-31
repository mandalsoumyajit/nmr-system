"""Field maps of the 2-inch-bar Halbach dipoles over the RF coil.

    python magnet_holder/plot_long_rods.py

Plots |B| (ppm from the centre) in the z = 0 plane and the y = 0 plane over the 2929SQ coil's
interior for four bars at 9.099 mm and for the recommended eight-bar ring (two radii inside the
rev-3 bore and wall limits, f0 about 20.3 MHz: model_octet_axial.py RECOMMENDED), with the water sample's outline.
The bars are the 1/4" square N45 ones in hand (ten: eight plus two spares).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
import model_octet_axial as oax  # noqa: E402
import model_octet_radii as rad  # noqa: E402
import model_rod_octet as oct8  # noqa: E402

PNG = HERE.parent / "results" / "magnet_long_rods_maps.png"
OUT = HERE.parent / "results" / "magnet_long_rods_maps.json"


def main() -> None:
    m = mlr.Model(13, 161)
    b0 = lambda rods: float(np.linalg.norm(m.field(np.zeros((1, 3)), rods)[0]))
    d = json.loads(oax.OUT.read_text(encoding="utf-8"))["by_f0"][oax.RECOMMENDED]
    designs = {"4 bars, R = 9.10 mm": oct8.ring(4, 9.099),
               f"8 bars, R = {d['r_ax_mm']:.2f} / {d['r_dg_mm']:.2f} mm": rad.ring2(d["r_ax_mm"], d["r_dg_mm"])}
    xs = np.linspace(-3.0, 3.0, 31)
    zs = np.linspace(-3.65, 3.65, 31)
    fig, axs = plt.subplots(2, 2, figsize=(10.5, 8.6), dpi=120)
    maps = {}
    for col, (name, rods) in enumerate(designs.items()):
        c = b0(rods)
        X, Y = np.meshgrid(xs, np.linspace(-2.9, 2.9, 31), indexing="xy")
        bxy = np.linalg.norm(m.field(np.column_stack([X.ravel(), Y.ravel(), 0 * X.ravel()]), rods), axis=1).reshape(X.shape)
        X2, Z2 = np.meshgrid(xs, zs, indexing="xy")
        bxz = np.linalg.norm(m.field(np.column_stack([X2.ravel(), 0 * X2.ravel(), Z2.ravel()]), rods), axis=1).reshape(X2.shape)
        for row, (A, B, F, lab) in enumerate(((X, Y, bxy, "y (mm)"), (X2, Z2, bxz, "z (mm)"))):
            ppm = (F - c) / c * 1e6
            ax = axs[row, col]
            lim = float(np.max(np.abs(ppm)))
            cs = ax.contourf(A, B, ppm, levels=np.linspace(-lim, lim, 41), cmap="RdBu_r")
            ax.contour(A, B, ppm, levels=[-1000, -100, 100, 1000], colors="k", linewidths=0.6)
            if row == 0:
                t = np.linspace(0, 2 * np.pi, 200)
                ax.plot(2.1 * np.cos(t), 2.1 * np.sin(t), "w--", lw=1)
            else:
                ax.plot([-2.1, 2.1, 2.1, -2.1, -2.1], [-2.5, -2.5, 2.5, 2.5, -2.5], "w--", lw=1)
            ax.set_aspect("equal")
            ax.set_xlabel("x (mm, along B0)")
            ax.set_ylabel(lab)
            ax.set_title(f"{name}: {'z = 0' if row == 0 else 'y = 0'}, B0 {c * 1e3:.0f} mT", fontsize=9)
            fig.colorbar(cs, ax=ax, label="|B| - B0 (ppm)")
            maps[f"{name} {'xy' if row == 0 else 'xz'}"] = {"min_ppm": float(ppm.min()), "max_ppm": float(ppm.max())}
    fig.suptitle("1/4 in square x 2 in N45 bars over the 2929SQ coil interior (black: \u00b1100 and \u00b11000 ppm; white: the water sample)",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(PNG)
    OUT.write_text(json.dumps({"eight_bar_ring": {"r_ax_mm": d["r_ax_mm"], "r_dg_mm": d["r_dg_mm"]}, "maps": maps}, indent=1) + "\n",
                   encoding="utf-8")
    print("wrote", PNG, OUT)


if __name__ == "__main__":
    main()
