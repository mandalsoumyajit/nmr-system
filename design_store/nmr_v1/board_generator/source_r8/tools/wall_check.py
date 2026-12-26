"""Wall thickness of a printed part, the way a print service's review measures it: from points
spread evenly over the STL's surface, a ray goes straight in (against the surface normal) to
where it leaves the solid again; that distance is the wall there.  Thinner than ``--min``
is reported, grouped into spots with their location.

    python tools\\wall_check.py --all                       every printed part in the repository
    python tools\\wall_check.py base\\out\\base_tile_A.stl [more.stl ...]

THE LIMIT is 0.9 mm: JLC3DP's 0.8 (resin and nylon) and 0.1 over it.  Walls drawn at exactly 0.80 pass a
0.8 mm limit here and are still flagged by JLC3DP, as v1.5's holder was on 2026-12-25.

EVERY PRINTED PART HAS TO PASS.  ``--all`` scans the STLs in PARTS' folders and writes results/print_walls.json,
with each file's hash; tests/test_print_walls.py fails for an STL that is not in it, has changed since, or has a
thin wall.  ALLOWED lists the parts with a lower limit, and why; NOT_READY those that fail and must not be ordered yet.

A ray that starts beside an edge can run along the face that meets it there and out through
that face's tessellation, however thick the part is; it leaves through a face roughly
perpendicular to the one it started on, while a ray across a real wall, or into the tip of a
wedge of material up to 120 degrees, leaves through a face turned more than 60 degrees from it.
So exits through faces within 60 degrees of perpendicular are edges, not walls, and skipped.
(It found every thin spot JLC3DP's review flagged in tile A's lettering, and the 0.3 mm lips the
holder's pocket lead-ins left against the bore.)  Exits non-zero if any part has a thin spot.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "results" / "print_walls.json"
PARTS = ("base*/out/*.stl", "magnet_holder/out/*.stl")
MIN_WALL = 0.9
ALLOWED = {
    "base/out/base_tile_B.stl": (0.85, "resin; one 0.87 mm spot between engraved marks, past JLC3DP's 0.8"),
    "magnet_holder/out/halbach_holder.stl": (0.79, "v1's holder as printed and in use: 0.80 mm beside the foot screws"),
    "magnet_holder/out/rev4_body.stl": (0.75, "wire-cut aluminium, not printed (docs/Magnet_Rev4_Eight_Bar_Halbach.md)"),
}
NOT_READY = {
    "magnet_holder/out/rev4_jig_guide.stl": "0.4 mm under the pin holes and knife edges at the outer corners: fix before ordering",
}
N_POINTS = 400_000
CHUNK = 25_000


def parts() -> list[Path]:
    """Every printed part's STL in the repository."""
    return sorted(p for pattern in PARTS for p in ROOT.glob(pattern))


def name(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_hits(mesh, origins, dirs, reach: float):
    """(distance, triangle) where each ray first leaves the solid, within ``reach``; inf and -1 beyond it.

    Only triangles whose box meets the ray's first ``reach`` mm are tried, so the scan takes seconds, not minutes."""
    ends = origins + dirs * reach
    ids, counts = mesh.triangles_tree.intersection_v(np.minimum(origins, ends), np.maximum(origins, ends))
    ray = np.repeat(np.arange(len(origins)), counts.astype(int))
    tri = np.asarray(ids, dtype=int)
    a, b, c = (mesh.triangles[tri, i] for i in range(3))
    o, d, e1, e2 = origins[ray], dirs[ray], b - a, c - a
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - a
    u = inv * np.einsum("ij,ij->i", s, h)
    q = np.cross(s, e1)
    v = inv * np.einsum("ij,ij->i", d, q)
    t = inv * np.einsum("ij,ij->i", e2, q)
    ok &= (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9) & (t <= reach)
    ray, tri, t = ray[ok], tri[ok], t[ok]
    order = np.lexsort((t, ray))
    ray, tri, t = ray[order], tri[order], t[order]
    ray, first = np.unique(ray, return_index=True)
    dist, hit = np.full(len(origins), np.inf), np.full(len(origins), -1)
    dist[ray], hit[ray] = t[first], tri[first]
    return dist, hit


def thin_spots(path: Path, min_wall: float, n: int = N_POINTS, seed: int = 1) -> list[dict]:
    import trimesh
    mesh = trimesh.load_mesh(str(path))
    pts, tri = trimesh.sample.sample_surface_even(mesh, n, seed=seed)
    nrm = mesh.face_normals[tri]
    origins = pts - nrm * 1e-4
    t, hit_of = np.full(len(pts), np.inf), np.full(len(pts), -1)
    for c0 in range(0, len(pts), CHUNK):
        sl = slice(c0, c0 + CHUNK)
        t[sl], hit_of[sl] = first_hits(mesh, origins[sl], -nrm[sl], min_wall)
    thin = np.where(t < min_wall)[0]
    if not len(thin):
        return []
    # an edge, not a wall: the ray left through a face nearly perpendicular to the one it started on
    keep = [i for i in thin if abs(float(np.dot(mesh.face_normals[hit_of[i]], nrm[i]))) >= 0.5]
    if not keep:
        return []
    # group into spots (points within 2 mm of each other)
    from scipy.cluster.hierarchy import fcluster, linkage
    P = pts[keep]
    lab = fcluster(linkage(P, "single"), 2.0, "distance") if len(P) > 1 else np.array([1])
    spots = []
    for k in np.unique(lab):
        m = lab == k
        idx = np.array(keep)[m]
        lo, hi = P[m].min(axis=0), P[m].max(axis=0)
        spots.append({"n": int(m.sum()), "min_mm": float(t[idx].min()), "centre": ((lo + hi) / 2).round(2).tolist(),
                      "extent": (hi - lo).round(2).tolist()})
    return sorted(spots, key=lambda s: s["min_mm"])


def scan(path: Path, limit: float) -> tuple[Path, float, list[dict]]:
    return path, limit, thin_spots(path, limit)


def show(path: Path, limit: float, spots: list[dict]) -> None:
    print(f"{path}: {len(spots)} spot(s) thinner than {limit} mm", flush=True)
    for sp in spots[:40]:
        print(f"   {sp['min_mm']:.3f} mm at {sp['centre']} over {sp['extent']} ({sp['n']} points)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stl", nargs="*")
    ap.add_argument("--min", type=float, default=MIN_WALL)
    ap.add_argument("--all", action="store_true", help="every printed part, and write results/print_walls.json")
    a = ap.parse_args()
    if a.all == bool(a.stl):
        ap.error("name the STLs, or --all")
    if not a.all:
        bad = 0
        for s in a.stl:
            _, _, spots = scan(Path(s), a.min)
            show(Path(s), a.min, spots)
            bad += bool(spots)
        return 1 if bad else 0
    todo = [(p, ALLOWED.get(name(p), (MIN_WALL, ""))[0]) for p in parts()]
    record = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for path, limit, spots in pool.map(scan, *zip(*todo)):
            show(Path(name(path)), limit, spots)
            record[name(path)] = {"sha256": digest(path), "limit_mm": limit, "why_lower": ALLOWED.get(name(path), (0, ""))[1],
                                  "points": N_POINTS, "thin_spots": spots}
    RECORD.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    bad = [k for k, r in record.items() if r["thin_spots"]]
    print(f"{len(record)} parts, {len(bad)} with thin walls")
    for k in bad:
        print(f"   DO NOT ORDER {k}: {NOT_READY.get(k, 'new')}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
