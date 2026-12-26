"""Wall thickness of a printed part, the way a print service's review measures it: from points
spread evenly over the STL's surface, a ray goes straight in (against the surface normal) to
where it leaves the solid again; that distance is the wall there.  Thinner than ``--min``
(JLC3DP: 0.8 mm for resin and nylon) is reported, grouped into spots with their location.

    python tools\\wall_check.py base\\out\\base_tile_A.stl [more.stl ...]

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
import sys
from pathlib import Path

import numpy as np

N_POINTS = 400_000
CHUNK = 25_000


def thin_spots(path: Path, min_wall: float, n: int = N_POINTS, seed: int = 1) -> list[dict]:
    import trimesh
    mesh = trimesh.load_mesh(str(path))
    pts, tri = trimesh.sample.sample_surface_even(mesh, n, seed=seed)
    nrm = mesh.face_normals[tri]
    origins = pts - nrm * 1e-4
    t = np.full(len(pts), np.inf)
    hit_of = {}
    for c0 in range(0, len(pts), CHUNK):                 # in chunks: the intersector's arrays grow fast
        sl = slice(c0, c0 + CHUNK)
        hit_tri, hit_ray, hit_loc = mesh.ray.intersects_id(origins[sl], -nrm[sl], multiple_hits=False, return_locations=True)
        hit_ray = hit_ray + c0
        t[hit_ray] = np.linalg.norm(hit_loc - origins[hit_ray], axis=1)
        hit_of.update(zip(hit_ray, hit_tri))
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stl", nargs="+")
    ap.add_argument("--min", type=float, default=0.8)
    a = ap.parse_args()
    bad = 0
    for s in a.stl:
        spots = thin_spots(Path(s), a.min)
        print(f"{s}: {len(spots)} spot(s) thinner than {a.min} mm")
        for sp in spots[:40]:
            print(f"   {sp['min_mm']:.3f} mm at {sp['centre']} over {sp['extent']} ({sp['n']} points)")
        bad += bool(spots)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
