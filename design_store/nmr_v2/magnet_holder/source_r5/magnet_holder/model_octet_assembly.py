"""Filling the ring bar by bar: what the assembly jig must push and hold.

    python magnet_holder/model_octet_assembly.py

model_octet_forces.py gives each bar's force at each stage of filling with every bar seated, and
the LAST bar's force as it slides in.  The jig needs every stage as a bar slides in, because two
things happen while it does:

* the bar that slides in rubs on its seat with the sideways force the field gives it, so the push
  rod must beat that friction (and any force pushing it back out), and it is drawn in by up to a
  few newtons, which nothing but friction stops;
* the bars already in feel the reaction: a push along z toward the open (+z) end, which only
  friction on their seats holds until the near plate goes on.

Same model as model_octet_forces.py (surface-charge sheets, mu_r = 1, the recommended ring), with
each bar entering from +z along its pocket: dz is the moving bar's centre past its seated position,
60 mm (its leading end 4.6 mm outside the body) down to 0 (seated).  A bar's seat normal force is
its sideways force; an axial bar's two 30-degree bevels raise that by 1/cos 30.  The friction
coefficient of a nickel-plated magnet on wire-EDM aluminium is not known, so the results are given
as the push at mu = 0.2-0.5 and as the least mu that holds each seated bar.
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

import model_octet_axial as ax  # noqa: E402
import model_octet_forces as fo  # noqa: E402
import model_octet_radii as rad  # noqa: E402

OUT = HERE.parent / "results" / "magnet_octet_assembly.json"
NT, NZ = 8, 64                          # patches: 0.1 % of the 16 x 160 forces (model_octet_forces.py convergence)
DZ = (60, 55, 50, 45, 40, 35, 30, 25, 20, 15, 10, 5, 2, 0)
MUS = (0.2, 0.3, 0.5)
BEVEL = 1.0 / math.cos(math.radians(30.0))


def seat_normal(k: int, f: np.ndarray) -> float:
    """Normal force (N) on bar k's seat from in-plane force f: bevels for an axial bar."""
    side = float(np.hypot(f[0], f[1]))
    return side * BEVEL if k % 2 == 0 else side


def main() -> None:
    d = json.loads(ax.OUT.read_text(encoding="utf-8"))["by_f0"][ax.RECOMMENDED]
    ring = rad.ring2(d["r_ax_mm"], d["r_dg_mm"])
    res: dict = {"ring": {"r_ax_mm": d["r_ax_mm"], "r_dg_mm": d["r_dg_mm"]}, "order": [fo.NAMES[k] for k in fo.ORDER],
                 "dz_mm": list(DZ), "mu": list(MUS), "stages": []}
    for n in range(1, 9):
        k_new = fo.ORDER[n - 1]
        placed = list(fo.ORDER[:n - 1])
        rows = []
        for dz in DZ:
            moved = replace(ring[k_new], center=(ring[k_new].center[0], ring[k_new].center[1], dz * 1e-3))
            rods = [moved] + [ring[k] for k in placed]
            f = fo.bar_forces(rods, range(len(rods)), NT, NZ) if placed else {0: np.zeros(4)}
            fn = f[0]
            row = {"dz_mm": dz, "moving": {"Fz_N": float(fn[2]), "seat_N": seat_normal(k_new, fn),
                                           "torque_Nmm": float(fn[3] * 1e3)},
                   "placed": {}}
            for i, k in enumerate(placed, start=1):
                row["placed"][fo.NAMES[k]] = {"Fz_N": float(f[i][2]), "seat_N": seat_normal(k, f[i])}
            rows.append(row)
        # the push: friction on the seat plus any force back out (Fz > 0); drawn in where Fz < 0
        push = {str(mu): max(mu * r["moving"]["seat_N"] + r["moving"]["Fz_N"] for r in rows) for mu in MUS}
        draw = min(r["moving"]["Fz_N"] for r in rows)
        # a seated bar walks out toward +z if Fz > mu * seat: the least mu that holds it
        walk = {}
        for k in placed:
            nm = fo.NAMES[k]
            need = max((r["placed"][nm]["Fz_N"] / max(r["placed"][nm]["seat_N"], 1e-9)) for r in rows)
            fz = max(r["placed"][nm]["Fz_N"] for r in rows)
            walk[nm] = {"mu_needed": need, "Fz_out_max_N": fz}
        st = {"bar": fo.NAMES[k_new], "placed": [fo.NAMES[k] for k in placed], "rows": rows, "push_N": push,
              "drawn_in_max_N": -draw if draw < 0 else 0.0,
              "seat_max_N": max(r["moving"]["seat_N"] for r in rows),
              "torque_max_Nmm": max(abs(r["moving"]["torque_Nmm"]) for r in rows), "walk_out": walk}
        res["stages"].append(st)
        worst = max(walk.items(), key=lambda kv: kv[1]["mu_needed"]) if walk else None
        print(f"stage {n} {fo.NAMES[k_new]:5s}: seat up to {st['seat_max_N']:5.1f} N, drawn in up to "
              f"{st['drawn_in_max_N']:4.2f} N, push " + ", ".join(f"{v:5.1f} N (mu {m})" for m, v in push.items())
              + (f"; seated bars: worst {worst[0]} needs mu {worst[1]['mu_needed']:.2f} "
                 f"(pushed out up to {worst[1]['Fz_out_max_N']:.2f} N)" if worst else ""), flush=True)
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
