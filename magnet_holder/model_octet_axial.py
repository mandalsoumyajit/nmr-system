"""Eight square bars with groups slid along z: flattening the axial fall-off.

    python magnet_holder/model_octet_axial.py

On two radii (model_octet_radii.py) the transverse term of the eight-bar ring cancels, and what is
left over the water sample is the axial fall-off of 2" bars at a 12-13 mm radius: about 1000 ppm,
which no radius removes.  A group of bars slid along z can: a pair spread apart along z has a DIP
at its centre, which can cancel the hump of the bars left at z = 0.

To keep the centre a stationary point the bars move in OPPOSITE pairs: the bar at azimuth phi by
+dz and the one at phi + 180 deg (magnetised the same way) by -dz.  Then the magnet is symmetric
under (x, y, z) -> (-x, -y, -z), so |B| is too and no z-gradient appears at the centre (a whole
group slid one way would make one).  Patterns, by which pairs move (k = 0..7 at 45 deg steps, k
and k + 4 opposite; the axial bars are k even, the diagonal ones k odd):
* "diagonal": pairs 1/5 and 3/7 by -+dz, the axial bars at z = 0;
* "axial": pairs 0/4 and 2/6, the diagonal bars at z = 0;
* "all, same sense": every pair, bars k = 0..3 at +dz;
* "all, alternating": every pair, bars 0, 1 at +dz and 2, 3 at -dz.
Each is scanned at the two-radius optimum.  The best is then re-tuned at f0 = 16.5, 18.3, 20 and
22 MHz (the receiver's band is 15.1-22.3 MHz): sliding bars apart lowers B0, so the ring shrinks to
restore it, and a smaller ring is more uniform -- down to what the holder allows (R_AX_MIN, R_DG_MIN
below); where that caps B0 the result says so.

RECOMMENDED is the 16.5 entry, the largest ring of the four: a 3D gradient stack fills the arms of a
plus-shaped slot along x, whose height the diagonal pockets set (r_dg / sqrt2 - 4.375 mm).  The 16.5
ring's 5.11 mm holds two wide boards over the RF coil, seven gradient layers; the 20 MHz ring's
4.37 mm holds one (docs/Gradient_Set_3D.md).

Each f0 alternates "r_ax for B0" and "re-tune (r_dg, dz)" until r_ax moves less than 5 um.  An entry
can instead CYCLE, r_dg stepping between two neighbours 0.05 mm apart ("converged": false); r_ax is
then recomputed for the final r_dg, so B0 is still exact, and the r_dg +-0.05 rows of
spread_vs_error_ppm show whether that r_dg is a local minimum of the spread.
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
from magnet_holder import geometry as g  # noqa: E402
import model_octet_radii as rad  # noqa: E402
import model_rod_octet as oct8  # noqa: E402
from spin_dynamics.fields.magnetostatics import FiniteMagnetRod  # noqa: E402

OUT = HERE.parent / "results" / "magnet_octet_axial.json"
RECOMMENDED = "16.5"                   # the by_f0 entry the holder, forces, tolerance, split and map use

# The holder: the rev-3 bore (the 11.0 mm circle with the coil/board flats) cannot shrink.
# * Axial bars seat on bevels as in rev 3; the four share one radius (the ring's symmetry), so the
#   top/bottom flat sets it: r_ax >= R_C = 9.099 mm.
# * A diagonal bar is square to the axes, so it points a CORNER at the bore; a set screw along the
#   diagonal nests that corner in the pocket's 90-degree corner (self-centring).  The pocket corner
#   keeps WALL_IN from the 5.5 mm circle, and WALL_POCKET from the neighbouring axial pocket
#   (half-width POCKET_H): the corner at t = r_dg / sqrt2 - BAR_W / 2 needs t >= POCKET_H + WALL_POCKET.
WALL_POCKET = 1.5                      # mm of holder between two pockets, 2 in long: chosen for strength
R_AX_MIN = g.R_C
_T_MIN = max((g.BORE_R + g.WALL_IN) / math.sqrt(2), g.POCKET_H + WALL_POCKET)
R_DG_MIN = round((_T_MIN + g.BAR_W / 2) * math.sqrt(2), 3)
PATTERNS = {                                   # sign of each bar's z shift, k = 0..7
    "diagonal": (0, -1, 0, -1, 0, +1, 0, +1),
    "axial": (+1, 0, +1, 0, -1, 0, -1, 0),
    "all, same sense": (+1, +1, +1, +1, -1, -1, -1, -1),
    "all, alternating": (+1, +1, -1, -1, -1, -1, +1, +1),
}


def ring3(r_ax: float, r_dg: float, signs, dz: float, br: float = mlr.BR_N45) -> list[FiniteMagnetRod]:
    """ring2 with bar k slid by signs[k] * dz (mm) along z."""
    out = []
    for k in range(8):
        phi = 2 * math.pi * k / 8
        r = r_ax if k % 2 == 0 else r_dg
        out.append(FiniteMagnetRod(center=(r * math.cos(phi) * 1e-3, r * math.sin(phi) * 1e-3, signs[k] * dz * 1e-3),
                                   length=mlr.L_LONG * 1e-3, br=(br * math.cos(2 * phi), br * math.sin(2 * phi), 0.0),
                                   shape="square", width=mlr.D_ROD * 1e-3))
    return out


def main() -> None:
    m = mlr.Model(9, 81)
    base = json.loads(rad.OUT.read_text(encoding="utf-8"))["rev3_field"]
    r_ax, r_dg = base["r_ax_mm"], base["r_dg_mm"]
    res: dict = {"start": {"r_ax_mm": r_ax, "r_dg_mm": r_dg}, "scan": {}}
    print(f"start: r_ax {r_ax} mm, r_dg {r_dg} mm, water {base['stats']['water_pp_ppm']:.0f} ppm", flush=True)
    best = None
    for name, signs in PATTERNS.items():
        rows = []
        for dz in np.arange(0.0, 16.01, 1.0):
            rods = ring3(r_ax, r_dg, signs, float(dz))
            rows.append({"dz": float(dz), "water_pp_ppm": oct8.spread(m, rods, 2.1, 2.5), "B0_mT": rad.b0(m, rods) * 1e3})
        res["scan"][name] = rows
        b = min(rows, key=lambda r: r["water_pp_ppm"])
        print(f"{name:18s}: best dz {b['dz']:4.1f} mm -> water {b['water_pp_ppm']:6.0f} ppm, B0 {b['B0_mT']:5.1f} mT", flush=True)
        if best is None or b["water_pp_ppm"] < best[2]["water_pp_ppm"]:
            best = (name, PATTERNS[name], b)

    # for each f0 target: r_ax for B0 (cheap, one point), then (r_dg, dz) re-tuned for the spread at
    # that r_ax (coordinate descent inside the holder's limits, warm-started), until r_ax settles
    name, signs, b = best
    f = lambda ra, rd, dz: oct8.spread(m, ring3(ra, rd, signs, dz), 2.1, 2.5)

    def tune(ra: float, rd: float, dz: float, step_rd: float, step_dz: float) -> tuple[float, float, float]:
        cur = f(ra, rd, dz)
        for _ in range(40):
            moved = False
            for drd, ddz in ((step_rd, 0), (-step_rd, 0), (0, step_dz), (0, -step_dz)):
                if rd + drd < R_DG_MIN or dz + ddz < 0:
                    continue
                v = f(ra, rd + drd, dz + ddz)
                if v < cur:
                    rd, dz, cur, moved = rd + drd, dz + ddz, v, True
                    break
            if not moved:
                if step_rd < 0.02:
                    break
                step_rd, step_dz = step_rd / 2, step_dz / 2
        return rd, dz, cur

    def r_ax_for(b0_t: float, rd: float, dz: float) -> float:
        """r_ax giving b0_t, or R_AX_MIN when even that is too weak (the holder caps the field)."""
        if rad.b0(m, ring3(R_AX_MIN, rd, signs, dz)) < b0_t:
            return R_AX_MIN
        lo, hi = R_AX_MIN, 16.0
        for _ in range(16):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if rad.b0(m, ring3(mid, rd, signs, dz)) > b0_t else (lo, mid)
        return 0.5 * (lo + hi)

    res["holder_limits"] = {"r_ax_min_mm": R_AX_MIN, "r_dg_min_mm": R_DG_MIN, "wall_between_pockets_mm": WALL_POCKET,
                            "bore_wall_mm": g.WALL_IN, "bore": "the rev-3 11.0 mm circle with its coil/board flats"}
    res["by_f0"] = {}
    rd, dz = max(r_dg, R_DG_MIN), b["dz"]
    for f0 in (18.3, 20.0, 22.0, 16.5):              # the first three in their original order: same warm starts
        b0_t = f0 * 1e6 / mlr.GAMMA_HZ
        ra, step, converged = None, (0.2, 1.0), False
        for _ in range(20):                          # until r_ax settles: r_ax for B0 at this r_dg, then r_dg re-tuned
            ra_new = r_ax_for(b0_t, rd, dz)
            if ra is not None and abs(ra_new - ra) < 0.005:
                ra, converged = ra_new, True
                break
            ra = ra_new
            rd, dz, _ = tune(ra, rd, dz, *step)
            step = (0.05, 0.25)
        if not converged:                            # never report an r_ax that belongs to an earlier r_dg
            ra = r_ax_for(b0_t, rd, dz)
        ra, rd_r, dz_r = round(ra, 3), round(rd, 3), round(dz, 3)
        rods = ring3(ra, rd_r, signs, dz_r)
        st = mlr.Model(13, 161).stats(rods, mlr.L_LONG)
        st["imaging"] = mlr.imaging(st)
        sens = {f"dz {d:+.1f} mm (both of a pair)": f(ra, rd_r, dz_r + d) for d in (-0.5, +0.5)}
        sens.update({f"r_dg {d:+.2f} mm": f(ra, rd_r + d, dz_r) for d in (-0.05, +0.05) if rd_r + d >= R_DG_MIN})
        sens.update({f"r_ax {d:+.2f} mm": f(ra + d, rd_r, dz_r) for d in (-0.05, +0.05) if ra + d >= R_AX_MIN})
        res["by_f0"][f"{f0}"] = {"pattern": name, "r_ax_mm": ra, "r_dg_mm": rd_r, "dz_mm": dz_r,
                                 "field_capped_by_holder": ra == R_AX_MIN, "converged": converged, "stats": st,
                                 "spread_vs_error_ppm": sens}
        print(f"f0 {f0} MHz, {name}: r_ax {ra} mm, r_dg {rd_r} mm, dz {dz_r} mm: B0 {st['B0_mT']:.1f} mT ({st['f0_MHz']:.3f} MHz), "
              f"water {st['water_pp_ppm']:.0f} ppm (axial {st['water_axial_pp_ppm']:.0f}, transverse {st['water_transverse_pp_ppm']:.0f}), "
              f"{st['water_pp_kHz']:.1f} kHz | coil {st['coil_pp_ppm']:.0f} ppm | distortion {st['imaging']['readout_distortion_mm']:.2f} mm",
              flush=True)
        for k, v in sens.items():
            print(f"  {k}: water {v:.0f} ppm", flush=True)
        OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
