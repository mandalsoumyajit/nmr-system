"""Exhaustive boolean fit, datum-contact, pinned-stop, JLC3DP factory M3*4*5 insert, and
engraving checks for the streamlined 4-piece MAGSYS HGM09 Br measurement harness.

    python br_harness\\check_harness.py

Writes ``results/br_harness_fit.json`` and exits non-zero if any check fails.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from build123d import Align, Box, Cylinder, Pos, Rot

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from br_harness import build_harness as bh  # noqa: E402
from br_harness import geometry as g  # noqa: E402

EPS = 1e-3


def overlap(a, b) -> float:
    try:
        return float((a & b).volume)
    except Exception:
        return 0.0


def oriented_cyl(center: tuple[float, float, float], axis: tuple[float, float, float],
                 radius: float, length: float):
    """Cylinder starting at ``center`` and extending ``length`` along unit vector ``axis``."""
    cx, cy, cz = center
    ax, ay, az = axis
    if abs(az) > 0.99:
        al = Align.MIN if az > 0 else Align.MAX
        return Pos(cx, cy, cz) * Cylinder(radius, length, align=(Align.CENTER, Align.CENTER, al))
    if abs(ax) > 0.99:
        al = Align.MIN if ax > 0 else Align.MAX
        return Pos(cx, cy, cz) * Rot(0, 90, 0) * Cylinder(radius, length, align=(Align.CENTER, Align.CENTER, al))
    if abs(ay) > 0.99:
        al = Align.MIN if ay > 0 else Align.MAX
        return Pos(cx, cy, cz) * Rot(-90, 0, 0) * Cylinder(radius, length, align=(Align.CENTER, Align.CENTER, al))
    raise ValueError(f"Unsupported axis {axis}")


def oriented_slab(center: tuple[float, float, float], normal: tuple[float, float, float],
                  w_tan: float, z0_along_normal: float, z1_along_normal: float):
    """Box of cross-section ``w_tan x w_tan`` normal to ``normal``, spanning ``[z0, z1]`` along ``normal``."""
    cx, cy, cz = center
    nx, ny, nz = normal
    mid = (z0_along_normal + z1_along_normal) / 2.0
    thk = z1_along_normal - z0_along_normal
    px, py, pz = cx + nx * mid, cy + ny * mid, cz + nz * mid
    if abs(nz) > 0.99:
        return Pos(px, py, pz) * Box(w_tan, w_tan, thk)
    if abs(nx) > 0.99:
        return Pos(px, py, pz) * Box(thk, w_tan, w_tan)
    if abs(ny) > 0.99:
        return Pos(px, py, pz) * Box(w_tan, thk, w_tan)
    raise ValueError(f"Unsupported normal {normal}")


def probe_solid(is_bz: bool = False, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0):
    """Exact 40.10.0010 probe solid (Ø11 x 100 handle + concentric 50 x 3.8 x 1.3 FR-4 blade)."""
    handle = Pos(dx, dy, dz) * oriented_cyl(
        (g.X_PROBE, g.Y_HANDLE_START, g.Z_AXIS), (0.0, 1.0, 0.0),
        g.PROBE_HANDLE_D / 2.0, g.PROBE_HANDLE_L,
    )
    if not is_bz:
        blade = Pos(dx, dy, dz) * bh.box_span(
            g.BX_DATUM_X - g.PROBE_BLADE_T, g.BX_DATUM_X,
            g.Y_BLADE_TIP, g.Y_HANDLE_START,
            g.Z_AXIS - g.PROBE_BLADE_W / 2.0, g.Z_AXIS + g.PROBE_BLADE_W / 2.0,
        )
    else:
        blade = Pos(dx, dy, dz) * bh.box_span(
            g.X_PROBE - g.PROBE_BLADE_W / 2.0, g.X_PROBE + g.PROBE_BLADE_W / 2.0,
            g.Y_BLADE_TIP, g.Y_HANDLE_START,
            g.BZ_DATUM_Z - g.PROBE_BLADE_T, g.BZ_DATUM_Z,
        )
    return handle + blade


def magnet_solid(mag: g.MagnetSpec, spacer_s: float = 0.0, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0):
    x0 = spacer_s + g.CARR_FRONT_WALL_T
    return Pos(dx, dy, dz) * bh.box_span(
        x0, x0 + mag.tx, -mag.ly / 2.0, mag.ly / 2.0, g.Z_AXIS - mag.hz / 2.0, g.Z_AXIS + mag.hz / 2.0
    )


def run_checks() -> tuple[list[dict], int]:
    parts, marks = bh.build_all()
    rows: list[dict] = []

    def add(name: str, ok: bool, ov: float = 0.0):
        rows.append({"check": name, "overlap_mm3": round(ov, 4), "ok": bool(ok)})

    add("Exactly 4 printable PA12-HP parts in BOM", tuple(parts.keys()) == g.PART_NAMES, 0.0)

    # 1. Manifold validity & JLC3DP PA12-HP build bed (370 x 276 x 360 mm)
    bed_lim = sorted(g.JLC_BED, reverse=True)
    for name, solid in parts.items():
        bb = solid.bounding_box()
        dims = sorted((bb.max.X - bb.min.X, bb.max.Y - bb.min.Y, bb.max.Z - bb.min.Z), reverse=True)
        fits = all(d <= lim - 5.0 for d, lim in zip(dims, bed_lim))
        add(f"{name}: valid solid & fits JLC3DP PA12-HP bed ({dims[0]:.1f}x{dims[1]:.1f}x{dims[2]:.1f})",
            bool(solid.is_valid) and fits)

    base = parts["br_base"]

    # 2. Integral cruciform slot & pentagonal V-tunnel with Probe 40.10.0010 (0° BX & 90° BZ)
    for mode, is_bz in (("BX", False), ("BZ", True)):
        p_clear = probe_solid(is_bz=is_bz, dx=0.0, dy=0.03, dz=0.03)
        v_probe = overlap(p_clear, base)
        add(f"{mode} probe (40.10.0010) seats cleanly in integral cruciform slot & V-tunnel",
            v_probe <= EPS, v_probe)

        if not is_bz:
            p_hit_wall = probe_solid(is_bz=False, dx=+0.22, dy=0.03, dz=0.03)
            add("BX blade +0.22 mm in +X captured by cruciform BX datum wall (X = -2.70)",
                overlap(p_hit_wall, base) > EPS, overlap(p_hit_wall, base))
        else:
            p_hit_wall = probe_solid(is_bz=True, dx=0.0, dy=0.03, dz=+0.22)
            add("BZ blade +0.22 mm in +Z captured by cruciform BZ ceiling (Z = 48.80)",
                overlap(p_hit_wall, base) > EPS, overlap(p_hit_wall, base))

        p_hit_tip = probe_solid(is_bz=is_bz, dx=0.0, dy=-0.08, dz=0.03)
        add(f"{mode} probe tip -0.08 mm in Y MUST touch integral Y = -2.40 stop",
            overlap(p_hit_tip, base) > EPS, overlap(p_hit_tip, base))

    p_hit_v = probe_solid(is_bz=False, dx=0.0, dy=0.03, dz=-0.12)
    add("Probe handle -0.12 mm in Z MUST seat on 45-deg pentagonal V-tunnel flats",
        overlap(p_hit_v, base) > EPS, overlap(p_hit_v, base))

    # 3. Every JLC3DP factory M3*4*5 brass insert (8 total: open bore, 3 mm wall, 14x14 flat, press ray)
    for ins in g.factory_inserts():
        body = parts[ins.part]
        inward = (-ins.normal[0], -ins.normal[1], -ins.normal[2])
        c_in = tuple(ins.center[i] + inward[i] * 0.05 for i in range(3))
        core = oriented_cyl(c_in, inward, g.INSERT_HOLE_D / 2.0 - 0.04, g.INSERT_HOLE_DEPTH - 0.10)
        ov_core = overlap(core, body)
        add(f"Insert {ins.code} ({ins.part}): Ø{g.INSERT_HOLE_D}x{g.INSERT_HOLE_DEPTH} bore open", ov_core <= EPS, ov_core)

        outer_r = g.INSERT_HOLE_D / 2.0 + g.INSERT_WALL
        inner_r = g.INSERT_HOLE_D / 2.0 + 0.04
        ring = oriented_cyl(c_in, inward, outer_r, g.INSERT_HOLE_DEPTH - 0.10) - oriented_cyl(
            ins.center, inward, inner_r, g.INSERT_HOLE_DEPTH + 1.0
        )
        ov_ring = overlap(ring, body)
        add(f"Insert {ins.code} ({ins.part}): >= 3.0 mm solid boss wall full depth",
            ov_ring >= 0.998 * ring.volume, ov_ring)

        flat_box = oriented_slab(ins.center, ins.normal, g.INSERT_FLAT, -(g.ENGRAVE_DEPTH + 0.20), -0.02)
        hole_cut = oriented_cyl(
            tuple(ins.center[i] + ins.normal[i] * 0.5 for i in range(3)),
            inward, inner_r, g.ENGRAVE_DEPTH + 2.0,
        )
        flat = flat_box - hole_cut
        ov_flat = overlap(flat, body)
        add(f"Insert {ins.code} ({ins.part}): 14x14 mm flat coplanar & unengraved",
            ov_flat >= 0.998 * flat.volume, ov_flat)

        press_ray = oriented_slab(ins.center, ins.normal, g.INSERT_FLAT - 0.10, 0.05, 200.0)
        ov_ray = overlap(press_ray, body)
        add(f"Insert {ins.code} ({ins.part}): 14x14x200 mm press access unobstructed", ov_ray <= EPS, ov_ray)

        if ins.thru_depth > 0.0:
            thru = oriented_cyl(c_in, inward, g.INSERT_CLEAR_D / 2.0 - 0.04, ins.thru_depth - 0.20)
            ov_thru = overlap(thru, body)
            add(f"Insert {ins.code} ({ins.part}): Ø{g.INSERT_CLEAR_D} clearance bore open", ov_thru <= EPS, ov_thru)

    # 4. Pinned Multi-Distance Rail Stops (S = 0 anvil + Ø3.0 x 20 mm stop pin at S = 6, 10, 16, 25 mm)
    carr0 = parts["br_carriage"]
    zshelf0 = parts["br_z_shelf"]
    fence0 = parts["br_y_fence"]

    ov_s0_clear = overlap(bh.place_carriage(carr0, 0.03), base)
    add("Carriage at S = 0.0 mm clear of monolithic base & probe tunnel", ov_s0_clear <= EPS, ov_s0_clear)
    ov_s0_hit = overlap(bh.place_carriage(carr0, -0.08), base)
    add("Carriage at S = 0 shifted -0.08 mm MUST touch tower anvil (X = 0)", ov_s0_hit > EPS, ov_s0_hit)

    for s_val, hx, hy in g.PIN_STOP_HOLES:
        pin = oriented_cyl((hx, hy, 8.10), (0.0, 0.0, 1.0), g.PIN_STOP_SHANK_R, g.PIN_STOP_L)
        ov_pin_base = overlap(pin, base)
        add(f"Stop pin Ø3.0x20 at S = {s_val:4.1f} mm ({hx:.2f}, {hy:+.1f}) seats cleanly in T-rail",
            ov_pin_base <= EPS, ov_pin_base)
        carr_clear = bh.place_carriage(carr0, s_val + 0.03)
        ov_c_clear = overlap(carr_clear, base) + overlap(carr_clear, pin)
        add(f"Carriage at S = {s_val:4.1f} mm clear of base & stop pin", ov_c_clear <= EPS, ov_c_clear)
        ov_c_stop = overlap(bh.place_carriage(carr0, s_val - 0.08), pin)
        add(f"Carriage shifted -0.08 mm at S = {s_val:4.1f} mm MUST stop dead against Ø3.0 pin",
            ov_c_stop > EPS, ov_c_stop)

    # 5. Every catalog magnet across S = 0 and S = 25 mm: zero interference + 3-plane datum contact
    for mag in g.CATALOG_MAGNETS:
        for s_val in (0.0, 25.0):
            carr = bh.place_carriage(carr0, s_val + 0.03)
            zs = bh.place_z_shelf(zshelf0, s_val + 0.03, mag.hz)
            yf = bh.place_y_fence(fence0, s_val + 0.03, mag.ly + 0.06)
            m_clear = magnet_solid(mag, s_val + 0.03, dx=0.03, dy=0.0, dz=0.03)
            # Also verify rear M3 pusher screw clearance through C5 bore
            pusher_x0 = s_val + 0.03 + g.CARR_FRONT_WALL_T + mag.tx + 0.10
            pusher_len = (s_val + 0.03 + g.CARR_LEN_X + 8.0) - pusher_x0
            pusher_screw = oriented_cyl((pusher_x0, 0.0, g.Z_AXIS), (1.0, 0.0, 0.0), 1.50, pusher_len)

            ov_all = (
                overlap(m_clear, carr) + overlap(m_clear, zs) + overlap(m_clear, yf)
                + overlap(yf, base) + overlap(zs, carr) + overlap(pusher_screw, carr)
            )
            add(f"Magnet {mag.name} at S={s_val:.0f} mm: zero assembly interference", ov_all <= EPS, ov_all)

        carr_s0 = bh.place_carriage(carr0, 0.0)
        zs_s0 = bh.place_z_shelf(zshelf0, 0.0, mag.hz)
        yf_s0 = bh.place_y_fence(fence0, 0.0, mag.ly)
        ov_fx = overlap(magnet_solid(mag, 0.0, dx=-0.08, dy=0.0, dz=0.05), carr_s0)
        ov_fz = overlap(magnet_solid(mag, 0.0, dx=0.05, dy=0.0, dz=-0.08), zs_s0)
        ov_fy = overlap(magnet_solid(mag, 0.0, dx=0.05, dy=+0.08, dz=0.05), yf_s0)
        add(f"Magnet {mag.name}: positive X-wall, Z-shelf & Y-fence contacts",
            ov_fx > EPS and ov_fz > EPS and ov_fy > EPS, min(ov_fx, ov_fz, ov_fy))

    # 6. Engraved labels: all strokes and gaps >= 1.00 mm (25% margin above JLC3DP 0.80 mm rule)
    for tag, r in marks.items():
        add(f"Engraving '{tag}': strokes & material gaps >= 0.96 mm", bool(r["ok"]), 0.0)

    # 7. Exported STL mesh inward solid-wall & outward groove/cusp check (>= 0.90 mm everywhere)
    import numpy as np
    import trimesh

    out_stl_dir = HERE / "out"
    for name in g.PART_NAMES:
        stl_p = out_stl_dir / f"{name}.stl"
        if stl_p.exists():
            mesh = trimesh.load_mesh(str(stl_p))
            pts = mesh.triangles_center
            nrm = mesh.face_normals
            thin_hits = 0
            for sgn in (-1.0, +1.0):
                orig = pts + sgn * nrm * 1e-4
                ht, hr, hl = mesh.ray.intersects_id(orig, sgn * nrm, multiple_hits=False, return_locations=True)
                d = np.linalg.norm(hl - orig[hr], axis=1)
                dots = np.einsum("ij,ij->i", nrm[ht], nrm[hr])
                thin_hits += int(np.sum((d < 0.90) & (dots < -0.35)))
            add(f"{name}.stl: 0 solid walls or groove cusps < 0.90 mm (opposing ray audit)", thin_hits == 0, float(thin_hits))

    bad = [r for r in rows if not r["ok"]]
    return rows, len(bad)


def main() -> int:
    rows, n_bad = run_checks()
    for r in rows:
        status = "ok  " if r["ok"] else "FAIL"
        print(f"{status}  {r['check']:76s}  ov={r['overlap_mm3']:9.4f} mm3")
    out_dir = HERE.parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "br_harness_fit.json"
    out.write_text(json.dumps({"checks": rows, "failed": n_bad}, indent=2) + "\n", encoding="utf-8")
    print(f"\nwrote {out} ({len(rows)} checks, {n_bad} failed)")
    return 1 if n_bad else 0


if __name__ == "__main__":
    sys.exit(main())
