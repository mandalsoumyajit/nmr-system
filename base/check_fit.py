"""Boolean fit checks of the printed base against the parts that stand on it.

    python base\\check_fit.py

Each part is a solid placed where ``geometry.py`` puts it; a check intersects it with the tiles.
"clear" checks must find no overlap, "touch"/"must fail" checks MUST find one (so the clear
checks are known to be able to fail), and every insert hole must be open with material round it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from build123d import Align, Cylinder, Pos, RectangleRounded, extrude

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base import build_base as bb  # noqa: E402
from base import geometry as g  # noqa: E402
from magnet_holder import geometry as mh  # noqa: E402

EPS = 1e-3


def ad3(front: float, lift: float = g.AD3_LIFT):
    """The AD3 case, front (header) face at X = front, standing on the cradle floor."""
    return Pos(front - g.AD3_L / 2, g.AD3_Y, lift) * extrude(RectangleRounded(g.AD3_L, g.AD3_W, g.AD3_CORNER_R), g.AD3_H)


def overlap(a, b) -> float:
    try:
        return (a & b).volume
    except Exception:
        return 0.0


def main() -> int:
    tiles = bb.build()
    both = tiles["A"] + tiles["B"]
    rows = []

    def check(name, solid, want_overlap=False, where=None):
        v = sum(overlap(solid, t) for t in (tiles.values() if where is None else [tiles[where]]))
        ok = (v > EPS) if want_overlap else (v <= EPS)
        rows.append({"check": name, "overlap_mm3": round(v, 4), "ok": ok})

    # --- the AD3 over its whole travel, and the post bounding it
    lo, hi = g.AD3_FRONT_RANGE
    for f in (lo, g.AD3_FRONT_NOM, hi):
        check(f"AD3 front at X = {f:.1f} clear of the cradle", ad3(f))
    check("AD3 pushed 1.5 mm past its travel MUST hit the post", ad3(lo - g.PUSH_GAP_MIN - 1.5), want_overlap=True)
    check("AD3 1.2 mm off in Y MUST hit a wall", Pos(0, 1.2, 0) * ad3(g.AD3_FRONT_NOM), want_overlap=True)
    check("AD3 0.9 mm off in Y clear (header sets Y)", Pos(0, 0.9, 0) * ad3(g.AD3_FRONT_NOM))
    # the adapter at both ends of the travel: its PCB on its 8 mm feet, BNCs above it
    for f in (lo, hi):
        pcb = bb.box(f, g.ADAPTER_Y - g.ADAPTER / 2, f + g.ADAPTER, g.ADAPTER_Y + g.ADAPTER / 2, 0.01, g.ADAPTER_FOOT_H + 16.0)
        check(f"BNC adapter (and BNCs) with the AD3 at {f:.1f} clear", pcb)
    # --- the AFE on its standoffs, and the standoffs
    afe = bb.box(0.0, -g.AFE_H, g.AFE_W, 0.0, g.AFE_STANDOFF_H, g.AFE_STANDOFF_H + g.AFE_T + 12.0)
    check("AFE board and its parts clear", afe)
    # --- the probe board on 15 mm standoffs (its outline's bounding box, parts above and below)
    x0, x1 = g.X_C - g.PROBE_BOX[2], g.X_C - g.PROBE_BOX[0]
    pb = bb.box(x0, g.Y_BORE + g.PROBE_BOX[1], x1, g.Y_BORE + g.PROBE_BOX[3], 4.0, g.PROBE_STANDOFF_H + 12.0)
    check("probe board, its underside parts (4 mm up) and the aux board clear", pb)
    # --- the magnet holder: body and feet standing on the plate
    h0, h1 = g.HOLDER_X
    z_body0 = mh.AXIS_HEIGHT - mh.HOLDER_S
    body = bb.box(h0, g.Y_BORE - mh.HOLDER_S, h1, g.Y_BORE + mh.HOLDER_S, z_body0, mh.AXIS_HEIGHT + mh.HOLDER_S)
    check("magnet holder body clear", body)
    feet = bb.box(h0, g.Y_BORE - mh.FOOT_HALF_W, h1, g.Y_BORE + mh.FOOT_HALF_W, 0.01, z_body0 + 1.5)
    check("holder feet clear (standing on the plate)", feet)
    check("holder feet 0.05 mm low MUST touch the plate", Pos(0, 0, -0.06) * feet, want_overlap=True)

    # --- every insert hole is open, with material round it
    for h in g.holes():
        d, depth = g.INSERT[h.kind]
        core = Pos(h.x, h.y, -0.05) * Cylinder(d / 2 - 0.1, depth - 0.2, align=(Align.CENTER, Align.CENTER, Align.MAX))
        ring = Pos(h.x, h.y, -0.05) * Cylinder(d / 2 + 2.5, depth - 0.2, align=(Align.CENTER, Align.CENTER, Align.MAX)) - core
        check(f"{h.name} insert hole open", core)
        thru = Pos(h.x, h.y, 0.5) * Cylinder(g.INSERT_CLEAR[h.kind] / 2 - 0.1, g.PLATE_T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MAX))
        check(f"{h.name} clear through the plate", thru)
        rows.append({"check": f"{h.name} wall round the insert", "overlap_mm3": round(overlap(ring, both), 2),
                     "ok": overlap(ring, both) > 0.95 * ring.volume})
    # the push screw's insert and clearance are open on the screw axis
    axis = Pos(g.POST_FRONT_X - g.POST_T - 1.0, g.AD3_Y, g.PUSH_Z) * Pos(0, 0, 0) * \
        __import__("build123d").Rot(0, 90, 0) * Cylinder(1.2, g.POST_T + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    check("push screw axis open through the post", axis)

    # --- the two tiles: disjoint, each on the bed
    rows.append({"check": "tiles A and B do not overlap", "overlap_mm3": round(overlap(tiles["A"], tiles["B"]), 4),
                 "ok": overlap(tiles["A"], tiles["B"]) <= EPS})
    for t, body in tiles.items():
        b = body.bounding_box()
        size = sorted((b.max.X - b.min.X, b.max.Y - b.min.Y), reverse=True)
        rows.append({"check": f"tile {t} fits a {g.BED[0]:.0f} x {g.BED[1]:.0f} bed ({size[0]:.1f} x {size[1]:.1f})",
                     "overlap_mm3": 0.0, "ok": size[0] <= g.BED[0] - 5 and size[1] <= g.BED[1] - 5})

    # --- windows keep 6 mm from every hole and off the lap
    for name, (wx0, wy0, wx1, wy1) in g.WINDOWS:
        near = [h.name for h in g.holes() if wx0 - 6 < h.x < wx1 + 6 and wy0 - 6 < h.y < wy1 + 6]
        lap = wx1 > g.X_SPLIT - g.LAP / 2 - 6 and wx0 < g.X_SPLIT + g.LAP / 2 + 6
        rows.append({"check": f"window {name}: 6 mm from holes and the lap", "overlap_mm3": 0.0,
                     "ok": not near and not lap, "near": near})

    bad = [r for r in rows if not r["ok"]]
    for r in rows:
        print(f"{'ok  ' if r['ok'] else 'FAIL'}  {r['check']:62s} overlap {r['overlap_mm3']:10.4f} mm3")
    cables = g.cable_report()
    print("\nprobe <-> AFE runs (plan view):")
    for c in cables:
        extra = f", coax loop ~{c['loop_mm']:.0f} mm" if "loop_mm" in c else ""
        print(f"  {c['afe']:13s} {c['afe_xy']} -> {c['probe']:11s} {c['probe_xy']}: span {c['span_mm']:.1f} mm{extra}")
    out = HERE.parent / "results" / "base_fit.json"
    out.write_text(json.dumps({"checks": rows, "cables": cables}, indent=1) + "\n")
    print("\n" + ("all fits clear" if not bad else f"{len(bad)} FAILED"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
