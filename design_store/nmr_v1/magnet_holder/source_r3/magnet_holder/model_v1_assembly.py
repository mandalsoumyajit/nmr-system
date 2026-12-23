"""Filling the v1 (four-bar) holder: the forces on each bar as it goes in, and how hard loose bars pull.

    python magnet_holder/model_v1_assembly.py        writes results/magnet_v1_assembly.json

The v1 twin of model_octet_assembly.py (same surface-charge model, mu_r = 1): each bar slides in along
z from the open end, on its pocket's centre line, with the ones before it seated.  dz is its centre past
the seated position: 0 is home, 25.7 mm is its leading end at the holder's face.  "side" is the force
across the pocket, which pulls an unguided bar off line; "pull_in" the force along z into the holder
(negative: pushed back out); "push" what the rod must give at a friction coefficient of 0.2 and 0.5.

Then two loose bars facing pole to pole, against the gap between them, for the handling warning: v1's
bars and v2's.  Gaps under 1 mm are not given: the pull is higher still, but the patches are too coarse.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
import model_octet_assembly as oa  # noqa: E402
import model_octet_axial as ax  # noqa: E402
import model_octet_forces as fo  # noqa: E402
import model_octet_radii as rad  # noqa: E402

OUT = HERE.parent / "results" / "magnet_v1_assembly.json"
NAMES = ("right", "top", "left", "bottom")                   # geometry.py bars(), and mlr.rev3()'s order
ORDER = ("right", "left", "top", "bottom")                   # opposite pairs, as v2's jig
DZ = (0, 2, 5, 10, 15, 20, 25.7, 30, 35, 40, 45, 50, 60, 70)
MUS = (0.2, 0.5)
NT, NZ = 10, 48
GAPS = (1, 2, 5, 10, 20, 30, 50)


def fill(order=ORDER) -> list[dict]:
    ring = dict(zip(NAMES, mlr.rev3()))
    stages = []
    for n, name in enumerate(order):
        b, placed = ring[name], [ring[p] for p in order[:n]]
        rows = []
        for dz in DZ:
            f = np.zeros((n + 1, 4))
            if placed:
                rods = [replace(b, center=(b.center[0], b.center[1], dz * 1e-3))] + placed
                r = fo.bar_forces(rods, range(n + 1), NT, NZ)
                f = np.array([r[i] for i in range(n + 1)])
            rows.append({"dz_mm": dz, "Fx_N": float(f[0][0]), "Fy_N": float(f[0][1]), "side_N": float(np.hypot(*f[0][:2])),
                         "pull_in_N": float(-f[0][2]), "seated_pushed_out_N": {p: float(f[i + 1][2]) for i, p in enumerate(order[:n])}})
        # on two 30-degree bevels at worst, as an axial bar of v2
        push = {str(m): max(m * oa.BEVEL * r["side_N"] - r["pull_in_N"] for r in rows) for m in MUS}
        stages.append({"bar": name, "placed": list(order[:n]), "rows": rows, "push_N": push,
                       "side_max_N": max(r["side_N"] for r in rows), "pull_in_max_N": max(r["pull_in_N"] for r in rows),
                       "pushed_out_max_N": max(-r["pull_in_N"] for r in rows)})
    return stages


def facing(rod) -> dict[str, float]:
    """Pull (N) between two of these bars, pole face to pole face, at each gap (mm)."""
    m = np.array(rod.br) / np.linalg.norm(rod.br)
    out = {}
    for gap in GAPS:
        a = replace(rod, center=(0.0, 0.0, 0.0))
        d = m * (rod.width + gap * 1e-3)
        out[str(gap)] = float(abs(fo.force(fo.sheets(a, 32, 96), fo.sheets(replace(rod, center=tuple(d)), 32, 96))[:3] @ m))
    return out


def main() -> None:
    d = json.loads(ax.OUT.read_text(encoding="utf-8"))["by_f0"][ax.RECOMMENDED]
    v2bar = rad.ring2(d["r_ax_mm"], d["r_dg_mm"])[0]
    res = {"order": list(ORDER), "stages": fill(), "facing_bars_pull_N": {"v1_bar": facing(mlr.rev3()[0]), "v2_bar": facing(v2bar)}}
    for s in res["stages"]:
        print(f"{s['bar']:6s} after {s['placed']}: side up to {s['side_max_N']:.1f} N, pulled in {s['pull_in_max_N']:.1f}, pushed out "
              f"{s['pushed_out_max_N']:.1f}, push {s['push_N']['0.2']:.1f}-{s['push_N']['0.5']:.1f} N")
        print("   dz:side/pull_in " + "  ".join(f"{r['dz_mm']}:{r['side_N']:.1f}/{r['pull_in_N']:+.1f}" for r in s["rows"]))
        print("   seated pushed out, max " + str({p: round(max(r["seated_pushed_out_N"][p] for r in s["rows"]), 2) for p in s["placed"]}))
    print("facing pull (N) by gap (mm):", {k: {g: round(v, 1) for g, v in x.items()} for k, x in res["facing_bars_pull_N"].items()})
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
