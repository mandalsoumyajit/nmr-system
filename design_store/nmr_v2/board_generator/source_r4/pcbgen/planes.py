"""Split a power layer into per-rail islands around the vias that feed each rail.

Supplies are not routed as traces: every supply pad drops through an adjacent
via to its rail's island on the power layer.  The islands are a Voronoi
partition of a region by rail: each point of the region belongs to the rail
whose nearest via is closest, with a strip of ``gap`` left empty wherever two
rails meet.  The partition is rasterised, each island's outline is traced and
simplified (Douglas-Peucker), and one zone is emitted per island.  Smaller
islands get higher fill priority, so an island enclosed by another one still
fills.
"""

from __future__ import annotations

import math
from collections import deque

import numpy as np

from .router import _poly_inside


def _trace_boundary(mask: np.ndarray) -> list[tuple[int, int]]:
    """Outer boundary of a 4-connected cell set, as a vertex loop on the cell-corner lattice."""
    ny, nx = mask.shape
    # directed boundary edges, keeping the region on the left (counter-clockwise in index space)
    edges: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def add(a, b):
        edges.setdefault(a, []).append(b)
    ys, xs = np.nonzero(mask)
    cells = set(zip(xs.tolist(), ys.tolist()))
    for (x, y) in cells:
        if (x, y - 1) not in cells:
            add((x + 1, y), (x, y))
        if (x, y + 1) not in cells:
            add((x, y + 1), (x + 1, y + 1))
        if (x - 1, y) not in cells:
            add((x, y), (x, y + 1))
        if (x + 1, y) not in cells:
            add((x + 1, y + 1), (x + 1, y))
    # walk the loop with the largest extent (the outer boundary)
    best: list[tuple[int, int]] = []
    seen_edges: set = set()
    for start in list(edges.keys()):
        for nxt0 in edges[start]:
            if (start, nxt0) in seen_edges:
                continue
            loop = [start]
            a, b = start, nxt0
            while True:
                seen_edges.add((a, b))
                loop.append(b)
                outs = [c for c in edges.get(b, []) if (b, c) not in seen_edges]
                if not outs:
                    break
                # prefer turning left at a pinch point so loops stay simple
                dx, dy = b[0] - a[0], b[1] - a[1]
                outs.sort(key=lambda c: ((c[0] - b[0]) * dy - (c[1] - b[1]) * dx))
                a, b = b, outs[0]
                if b == start:
                    seen_edges.add((a, b))
                    break
            if len(loop) > len(best):
                best = loop
    return best


def _dp(points: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    if len(points) < 3:
        return points
    (x1, y1), (x2, y2) = points[0], points[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1e-12
    dmax, idx = 0.0, 0
    for i in range(1, len(points) - 1):
        px, py = points[i]
        d = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / L
        if d > dmax:
            dmax, idx = d, i
    if dmax > tol:
        return _dp(points[: idx + 1], tol)[:-1] + _dp(points[idx:], tol)
    return [points[0], points[-1]]


def _components(mask: np.ndarray) -> np.ndarray:
    """4-connected component labels (1..n) of a boolean mask; 0 outside it."""
    comp = np.zeros(mask.shape, dtype=np.int32)
    n = 0
    ny, nx = mask.shape
    for y0_, x0_ in zip(*np.nonzero(mask)):
        if comp[y0_, x0_]:
            continue
        n += 1
        q = deque([(y0_, x0_)])
        comp[y0_, x0_] = n
        while q:
            cy, cx = q.popleft()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = cy + dy, cx + dx
                if 0 <= yy < ny and 0 <= xx < nx and mask[yy, xx] and not comp[yy, xx]:
                    comp[yy, xx] = n
                    q.append((yy, xx))
    return comp


def _bfs01(label, comp, src_id, dst_ids, k, forbidden):
    """Cheapest 4-connected path from component src_id to any of dst_ids, where stepping on
    another rail's cell costs 1 and on this rail's cell 0.  Returns the cells (iy, ix)."""
    ny, nx = label.shape
    INF = 1 << 30
    cost = np.full(label.shape, INF, dtype=np.int64)
    prev = {}
    dq = deque()
    for y_, x_ in zip(*np.nonzero(comp == src_id)):
        cost[y_, x_] = 0
        dq.append((y_, x_))
    while dq:
        cy, cx = dq.popleft()
        if comp[cy, cx] in dst_ids:
            path = []
            node = (cy, cx)
            while node in prev:
                path.append(node)
                node = prev[node]
            return path
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            yy, xx = cy + dy, cx + dx
            if not (0 <= yy < ny and 0 <= xx < nx) or forbidden[yy, xx] or label[yy, xx] < 0:
                continue
            w = 0 if label[yy, xx] == k else 1
            c = cost[cy, cx] + w
            if c < cost[yy, xx]:
                cost[yy, xx] = c
                prev[(yy, xx)] = (cy, cx)
                if w == 0:
                    dq.appendleft((yy, xx))
                else:
                    dq.append((yy, xx))
    return []


def partition(region: list[tuple[float, float]], sites: dict[str, list[tuple[float, float]]],
              gap: float = 0.8, cell: float = 0.2, tol: float = 0.35,
              keepouts: list[list[tuple[float, float]]] | None = None) -> dict[str, list[list[tuple[float, float]]]]:
    """Return {rail: [polygon, ...]} covering ``region`` (minus ``keepouts``)."""
    xs = [p[0] for p in region]
    ys = [p[1] for p in region]
    x0, y0 = min(xs), min(ys)
    nx = int(math.ceil((max(xs) - x0) / cell)) + 1
    ny = int(math.ceil((max(ys) - y0) / cell)) + 1
    gx = x0 + (np.arange(nx) + 0.5) * cell
    gy = y0 + (np.arange(ny) + 0.5) * cell
    px, py = np.meshgrid(gx, gy)
    inside = _poly_inside(px, py, region)
    for ko in keepouts or []:
        inside &= ~_poly_inside(px, py, ko)
    rails = [r for r in sites if sites[r]]
    dist = np.full((len(rails), ny, nx), np.inf)
    for k, r in enumerate(rails):
        for (sx, sy) in sites[r]:
            dist[k] = np.minimum(dist[k], np.hypot(px - sx, py - sy))
    label = np.argmin(dist, axis=0)
    label[~inside] = -1

    # one island per rail: where a rail's area comes out in pieces, carve a corridor to join
    # them through the neighbouring rails' area, keeping clear of those rails' vias
    site_idx = {k: [(int((sx - x0) / cell), int((sy - y0) / cell)) for (sx, sy) in sites[r]] for k, r in enumerate(rails)}
    keep_clear = int(round(0.9 / cell))
    half_w = max(1, int(round(0.6 / cell)))
    for k, r in enumerate(rails):
        for _ in range(len(site_idx[k])):
            comp = _components(label == k)
            ids = sorted({int(comp[iy, ix]) for (ix, iy) in site_idx[k]
                          if 0 <= ix < nx and 0 <= iy < ny and comp[iy, ix] > 0})
            if len(ids) < 2:
                break
            forbidden = np.zeros(label.shape, dtype=bool)
            for k2, pts in site_idx.items():
                if k2 == k:
                    continue
                for (ix, iy) in pts:
                    forbidden[max(0, iy - keep_clear):iy + keep_clear + 1, max(0, ix - keep_clear):ix + keep_clear + 1] = True
            path = _bfs01(label, comp, ids[0], set(ids[1:]), k, forbidden | ~inside)
            if not path:
                break
            for (iy, ix) in path:
                sl = (slice(max(0, iy - half_w), iy + half_w + 1), slice(max(0, ix - half_w), ix + half_w + 1))
                sub = label[sl]
                sub[(sub >= 0) & ~forbidden[sl]] = k

    # the gap: any cell with a different rail within gap/2 is left empty
    g = max(1, int(round(gap / 2 / cell)))
    base = label.copy()
    for dy in range(-g, g + 1):
        for dx in range(-g, g + 1):
            if dx * dx + dy * dy > g * g:
                continue
            sh = np.full(base.shape, -1)
            ys_ = slice(max(0, dy), ny + min(0, dy))
            yd_ = slice(max(0, -dy), ny + min(0, -dy))
            xs_ = slice(max(0, dx), nx + min(0, dx))
            xd_ = slice(max(0, -dx), nx + min(0, -dx))
            sh[yd_, xd_] = base[ys_, xs_]
            label[(sh >= 0) & (sh != base) & (base >= 0)] = -1
    out: dict[str, list[list[tuple[float, float]]]] = {r: [] for r in rails}
    for k, r in enumerate(rails):
        m = label == k
        seen = np.zeros_like(m)
        for (sy, sx) in zip(*np.nonzero(m)):
            if seen[sy, sx]:
                continue
            comp = np.zeros_like(m)
            q = deque([(sy, sx)])
            seen[sy, sx] = True
            while q:
                cy, cx = q.popleft()
                comp[cy, cx] = True
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny2, nx2 = cy + dy, cx + dx
                    if 0 <= ny2 < ny and 0 <= nx2 < nx and m[ny2, nx2] and not seen[ny2, nx2]:
                        seen[ny2, nx2] = True
                        q.append((ny2, nx2))
            # keep only components that actually contain one of the rail's vias
            has_site = False
            for (sx_mm, sy_mm) in sites[r]:
                ix = int((sx_mm - x0) / cell)
                iy = int((sy_mm - y0) / cell)
                if 0 <= ix < nx and 0 <= iy < ny and comp[iy, ix]:
                    has_site = True
                    break
            if not has_site:
                continue
            loop = _trace_boundary(comp)
            pts = [(x0 + vx * cell, y0 + vy * cell) for (vx, vy) in loop]
            # Douglas-Peucker on the closed loop: split at the far point
            if len(pts) > 4:
                far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
                a = _dp(pts[: far + 1], tol)
                b = _dp(pts[far:] + [pts[0]], tol)
                pts = a[:-1] + b[:-1]
            out[r].append(pts)
    return out
