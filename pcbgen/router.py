"""Octilinear (0/45/90 degree) grid router for the generated NMR boards.

The router works in configuration space: for every copper layer and every
track "radius class" (half track width + clearance) it keeps a raster in which
each cell holds the net code of the only copper that lies within that radius
of the cell centre, 0 if no copper does, and -1 if copper of two different
nets (or the board edge / a keep-out) does.  A track of that class may be
centred on a cell for net ``n`` exactly when the cell holds 0 or ``n``.  Every
piece of copper the router or the placement code adds is stamped into all
classes, so the rasters stay exact as routing proceeds.

Search is A* over (layer, x, y, heading) with octile moves, a turn penalty
that makes 45 degree bends cheap and 90 degree bends expensive, and a via
cost.  Paths are merged into the fewest straight segments before they are
written to the board, so the result is the long straight runs with 45 degree
corners a person would draw rather than a staircase.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np
import pcbnew



def copper_stack(n: int) -> list[int]:
    """KiCad's copper layer ids of an ``n``-layer board, top to bottom."""
    return [pcbnew.F_Cu] + [getattr(pcbnew, f"In{k}_Cu") for k in range(1, n - 1)] + [pcbnew.B_Cu]


LAYERS = copper_stack(4)           # the four-layer stack every board had before the AFE v2's six
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
SQRT2 = math.sqrt(2.0)


@dataclass
class NetClass:
    name: str
    width: float          # track width, mm
    clearance: float      # copper-to-copper clearance, mm
    via_dia: float = 0.60
    via_drill: float = 0.30
    layers: tuple[int, ...] = tuple(range(32))   # indices into the board's stack (default: all)
    via_cost: float = 6.0


@dataclass
class RouteResult:
    net: str
    ok: bool
    length_mm: float = 0.0
    vias: int = 0
    reason: str = ""


def _seg_dist(px: np.ndarray, py: np.ndarray, x1: float, y1: float, x2: float, y2: float) -> np.ndarray:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return np.hypot(px - x1, py - y1)
    t = np.clip(((px - x1) * dx + (py - y1) * dy) / l2, 0.0, 1.0)
    return np.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _poly_inside(px: np.ndarray, py: np.ndarray, poly: list[tuple[float, float]]) -> np.ndarray:
    inside = np.zeros(px.shape, dtype=bool)
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        cond = ((yi > py) != (yj > py)) & (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi)
        inside ^= cond
        j = i
    return inside


def _poly_dist(px: np.ndarray, py: np.ndarray, poly: list[tuple[float, float]]) -> np.ndarray:
    """Distance from points to a closed polygon (0 inside)."""
    d = np.full(px.shape, np.inf)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        d = np.minimum(d, _seg_dist(px, py, x1, y1, x2, y2))
    d[_poly_inside(px, py, poly)] = 0.0
    return d


SAFETY = 0.04    # mm added to every clearance raster: a grid path can cut a pad corner by ~grid/4


@dataclass
class Shape:
    """A piece of copper on one layer, in mm."""
    kind: str                                   # 'seg' | 'circle' | 'poly'
    data: tuple
    layer: int                                  # index into the board's copper stack

    def bbox(self) -> tuple[float, float, float, float]:
        if self.kind == "seg":
            x1, y1, x2, y2, w = self.data
            r = w / 2
            return min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r
        if self.kind == "circle":
            x, y, r = self.data
            return x - r, y - r, x + r, y + r
        xs = [p[0] for p in self.data[0]]
        ys = [p[1] for p in self.data[0]]
        return min(xs), min(ys), max(xs), max(ys)

    def dist(self, px: np.ndarray, py: np.ndarray) -> np.ndarray:
        if self.kind == "seg":
            x1, y1, x2, y2, w = self.data
            return np.maximum(_seg_dist(px, py, x1, y1, x2, y2) - w / 2, 0.0)
        if self.kind == "circle":
            x, y, r = self.data
            return np.maximum(np.hypot(px - x, py - y) - r, 0.0)
        return _poly_dist(px, py, self.data[0])


class Router:
    OK_EXPANDED: list[int] = []      # expansions of every successful search (all routers, this run)

    def __init__(
        self,
        board: pcbnew.BOARD,
        outline: list[tuple[float, float]],
        classes: dict[str, NetClass],
        grid: float = 0.1,
        edge_clearance: float = 0.30,
        n_layers: int = 4,
        no_extra: set[str] | None = None,
    ) -> None:
        self.board = board
        # UUIDs of copper laid without net-class inflation (fine-pitch escapes); shared with the
        # caller so a rebuilt router sees that copper the same way
        self.no_extra: set[str] = no_extra if no_extra is not None else set()
        self.outline = outline
        self.grid = grid
        self.classes = classes
        self.n_layers = n_layers
        self.layers = copper_stack(n_layers)
        # the search can be held to a window: ``window`` (grid indices x0, y0, x1, y1) for every
        # net, or ``margin`` mm round each net's own pads; ``route_expand`` caps route_net's search
        self.window: tuple[int, int, int, int] | None = None
        self.margin: float | None = None
        self.route_expand: int | None = None
        # every board gets a neck-down class for the last stretch into a fine-pitch pad
        self.classes = dict(classes)
        self.classes.setdefault("neck", NetClass("neck", 0.20, 0.15))
        classes = self.classes
        self.h_weight = 1.5      # weighted A*: a little path optimality for a lot of speed
        xs = [p[0] for p in outline]
        ys = [p[1] for p in outline]
        self.x0, self.y0 = min(xs) - 1.0, min(ys) - 1.0
        self.nx = int(math.ceil((max(xs) + 1.0 - self.x0) / grid)) + 1
        self.ny = int(math.ceil((max(ys) + 1.0 - self.y0) / grid)) + 1
        # radius classes: one per net class plus one per via size
        radii = set()
        for nc in classes.values():
            radii.add(round(nc.width / 2 + nc.clearance, 4))
            radii.add(round(nc.via_dia / 2 + nc.clearance, 4))
        self.radii = sorted(radii)
        # clearance part of each radius class, so copper of a net with a larger clearance
        # (e.g. the 125 V coil tank) is inflated by the difference
        self.r_clear: dict[float, float] = {}
        for nc in classes.values():
            self.r_clear[round(nc.width / 2 + nc.clearance, 4)] = nc.clearance
            self.r_clear[round(nc.via_dia / 2 + nc.clearance, 4)] = nc.clearance
        self.net_clearance: dict[int, float] = {}
        self.holes: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        self.hole_gap = 0.30         # drill edge to drill edge (DRC min_hole_to_hole 0.25 + margin)
        self.dil = {
            (l, r): np.zeros((self.ny, self.nx), dtype=np.int32)
            for l in range(n_layers) for r in self.radii
        }
        # exact copper owner per layer (no inflation): used to find a net's own copper
        self.cu = [np.zeros((self.ny, self.nx), dtype=np.int32) for _ in range(n_layers)]
        # track-only keep-outs (planes): tracks may not run there, vias may pass through
        self.track_ko = [np.zeros((self.ny, self.nx), dtype=bool) for _ in range(n_layers)]
        self.smd_pad = np.zeros((self.ny, self.nx), dtype=bool)     # cells under SMD pad copper
        # regions a given net class may not run tracks in (e.g. gradient copper under the RF half)
        self.class_ko: dict[str, list[np.ndarray]] = {}
        self.net_codes: dict[str, int] = {}
        self.net_items: dict[int, pcbnew.NETINFO_ITEM] = {}
        # (collected from the copper: GetNetsByName() does not survive SWIG on a loaded board)
        items = [p.GetNet() for fp in board.GetFootprints() for p in fp.Pads()] + [t.GetNet() for t in board.GetTracks()]
        for ni in items:
            if ni is not None and ni.GetNetCode() > 0:
                self.net_codes[ni.GetNetname()] = ni.GetNetCode()
                self.net_items[ni.GetNetCode()] = ni
        self._stamp_edges(edge_clearance)

    # ------------------------------------------------------------------ grid helpers
    def to_idx(self, x: float, y: float) -> tuple[int, int]:
        return int(round((x - self.x0) / self.grid)), int(round((y - self.y0) / self.grid))

    def to_mm(self, ix: int, iy: int) -> tuple[float, float]:
        return self.x0 + ix * self.grid, self.y0 + iy * self.grid

    def _window(self, bb: tuple[float, float, float, float], pad: float):
        x1, y1, x2, y2 = bb
        ix1 = max(0, int(math.floor((x1 - pad - self.x0) / self.grid)))
        iy1 = max(0, int(math.floor((y1 - pad - self.y0) / self.grid)))
        ix2 = min(self.nx - 1, int(math.ceil((x2 + pad - self.x0) / self.grid)))
        iy2 = min(self.ny - 1, int(math.ceil((y2 + pad - self.y0) / self.grid)))
        if ix2 < ix1 or iy2 < iy1:
            return None
        xs = self.x0 + np.arange(ix1, ix2 + 1) * self.grid
        ys = self.y0 + np.arange(iy1, iy2 + 1) * self.grid
        px, py = np.meshgrid(xs, ys)
        return (slice(iy1, iy2 + 1), slice(ix1, ix2 + 1)), px, py

    def _stamp_edges(self, edge_clearance: float) -> None:
        xs = self.x0 + np.arange(self.nx) * self.grid
        ys = self.y0 + np.arange(self.ny) * self.grid
        px, py = np.meshgrid(xs, ys)
        inside = _poly_inside(px, py, self.outline)
        d_edge = np.full(px.shape, np.inf)
        n = len(self.outline)
        for i in range(n):
            x1, y1 = self.outline[i]
            x2, y2 = self.outline[(i + 1) % n]
            d_edge = np.minimum(d_edge, _seg_dist(px, py, x1, y1, x2, y2))
        for (l, r), arr in self.dil.items():
            # the edge rule constrains the copper edge, so a centre needs edge_clearance + half width
            arr[(~inside) | (d_edge < edge_clearance + self._half_width_of(r))] = -1

    def _half_width_of(self, r: float) -> float:
        for nc in self.classes.values():
            if abs(nc.width / 2 + nc.clearance - r) < 1e-4:
                return nc.width / 2
            if abs(nc.via_dia / 2 + nc.clearance - r) < 1e-4:
                return nc.via_dia / 2
        return 0.0

    # ------------------------------------------------------------------ stamping
    def stamp(self, shape: Shape, net: int, extra_ok: bool = True) -> None:
        """Mark copper of ``net`` (0 < net) or a non-net obstacle (net = -1)."""
        rmax = max(self.radii)
        win = self._window(shape.bbox(), rmax + self.grid)
        if win is None:
            return
        sl, px, py = win
        d = shape.dist(px, py)
        l = shape.layer
        own = self.cu[l][sl]
        m0 = d <= self.grid * 0.5
        if net > 0:
            own[m0 & (own == 0)] = net
            own[m0 & (own != net) & (own != 0)] = -1
        else:
            own[m0] = -1
        extra = self.net_clearance.get(net, 0.0) if extra_ok else 0.0
        for r in self.radii:
            arr = self.dil[(l, r)][sl]
            # SAFETY: emitted geometry leaves the cell centres at pads and on merged diagonals
            m = d < r + SAFETY + max(0.0, extra - self.r_clear.get(r, 0.0))
            if net > 0:
                arr[m & (arr == 0)] = net
                arr[m & (arr != net) & (arr != -1) & (arr != 0)] = -1
            else:
                arr[m] = -1

    def keepout_rect(self, layer: int, x1: float, y1: float, x2: float, y2: float) -> None:
        self.stamp(Shape("poly", ([(x1, y1), (x2, y1), (x2, y2), (x1, y2)],), layer), -1)

    def keepout_class(self, cls: str, layer: int, poly: list[tuple[float, float]]) -> None:
        masks = self.class_ko.setdefault(cls, [np.zeros((self.ny, self.nx), dtype=bool) for _ in range(self.n_layers)])
        win = self._window(Shape("poly", (poly,), layer).bbox(), 0.0)
        if win is None:
            return
        sl, px, py = win
        masks[layer][sl] |= _poly_inside(px, py, poly)

    def keepout_poly(self, layer: int, poly: list[tuple[float, float]], vias_ok: bool = False) -> None:
        if not vias_ok:
            self.stamp(Shape("poly", (poly,), layer), -1)
            return
        win = self._window(Shape("poly", (poly,), layer).bbox(), max(self.radii))
        if win is None:
            return
        sl, px, py = win
        # block track centres whose copper (with the widest class halo) would reach into the region
        self.track_ko[layer][sl] |= _poly_dist(px, py, poly) < 0.35

    @staticmethod
    def pad_shapes(pad: pcbnew.PAD, layers: list[int] = LAYERS) -> list[Shape]:
        out: list[Shape] = []
        is_tht = pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
        for li, lid in enumerate(layers):
            if not (is_tht or pad.IsOnLayer(lid)):
                continue
            poly = pad.GetEffectivePolygon(lid, pcbnew.ERROR_INSIDE)
            if poly.OutlineCount() == 0:
                # NPTH with no copper: still a mechanical obstacle (the hole)
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    c = pad.GetPosition()
                    r = pcbnew.ToMM(max(pad.GetDrillSize().x, pad.GetDrillSize().y)) / 2
                    out.append(Shape("circle", (pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), r), li))
                continue
            for oi in range(poly.OutlineCount()):
                ol = poly.Outline(oi)
                pts = [(pcbnew.ToMM(ol.CPoint(k).x), pcbnew.ToMM(ol.CPoint(k).y)) for k in range(ol.PointCount())]
                out.append(Shape("poly", (pts,), li))
        return out

    def stamp_board(self) -> None:
        """Stamp every pad, track, via and filled zone already on the board."""
        for fp in self.board.GetFootprints():
            for pad in fp.Pads():
                nc = pad.GetNetCode()
                sz = pad.GetSize()
                # fine-pitch pads keep only the routing class clearance (a DRC rule area relaxes
                # the net-class clearance inside those parts' courtyards)
                fine = min(pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)) < self.NECK_PAD
                for sh in self.pad_shapes(pad, self.layers):
                    self.stamp(sh, nc if nc > 0 else -1, extra_ok=not fine)
                    if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                        win = self._window(sh.bbox(), 0.4)
                        if win is not None:
                            sl, px, py = win
                            self.smd_pad[sl] |= sh.dist(px, py) < 0.35
                if pad.HasHole():
                    c = pad.GetPosition()
                    self.add_hole(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), pcbnew.ToMM(max(pad.GetDrillSize().x, pad.GetDrillSize().y)))
            # copper drawn inside a footprint (net-tie gradient loops): a segment that ends on
            # a pad belongs to that pad's net, the rest to pad 1's net
            pads = list(fp.Pads())
            for gi in fp.GraphicalItems():
                lid = gi.GetLayer()
                if lid not in self.layers or gi.GetClass() != "PCB_SHAPE" or gi.GetShape() != pcbnew.SHAPE_T_SEGMENT:
                    continue
                s, e = gi.GetStart(), gi.GetEnd()
                net = pads[0].GetNetCode() if pads else -1
                for p in pads:
                    c = p.GetPosition()
                    if (abs(c.x - s.x) < 1000 and abs(c.y - s.y) < 1000) or (abs(c.x - e.x) < 1000 and abs(c.y - e.y) < 1000):
                        net = p.GetNetCode()
                        break
                self.stamp(Shape("seg", (pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y),
                                         pcbnew.ToMM(gi.GetWidth())), self.layers.index(lid)), net if net > 0 else -1)
        # copper already on the board: a rebuilt router must see it exactly as the router that
        # laid it did -- escape copper (``no_extra``) without the net-class inflation, and every
        # via's drill in the hole-to-hole registry
        for t in self.board.GetTracks():
            nc = t.GetNetCode() if t.GetNetCode() > 0 else -1
            ok = t.m_Uuid.AsString() not in self.no_extra
            if t.GetClass() == "PCB_VIA":
                c = t.GetPosition()
                r = pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2
                for li in range(self.n_layers):
                    self.stamp(Shape("circle", (pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), r), li), nc, extra_ok=ok)
                self.add_hole(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), pcbnew.ToMM(t.GetDrillValue()))
            else:
                li = self.layers.index(t.GetLayer())
                s, e = t.GetStart(), t.GetEnd()
                self.stamp(Shape("seg", (pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), pcbnew.ToMM(t.GetWidth())), li),
                           nc, extra_ok=ok)

    # ------------------------------------------------------------------ emitting copper
    def add_track(self, net: int, layer: int, x1: float, y1: float, x2: float, y2: float, width: float,
                  extra_ok: bool = True) -> None:
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
            return
        t = pcbnew.PCB_TRACK(self.board)
        t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
        t.SetWidth(pcbnew.FromMM(width))
        t.SetLayer(self.layers[layer])
        t.SetNet(self.net_items[net])
        self.board.Add(t)
        if not extra_ok:
            self.no_extra.add(t.m_Uuid.AsString())
        self.stamp(Shape("seg", (x1, y1, x2, y2, width), layer), net, extra_ok=extra_ok)

    def hole_ok(self, x: float, y: float, drill: float) -> bool:
        k = (int(x // 2), int(y // 2))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for (hx, hy, hd) in self.holes.get((k[0] + dx, k[1] + dy), ()):
                    if math.hypot(hx - x, hy - y) < (hd + drill) / 2 + self.hole_gap:
                        return False
        return True

    def add_hole(self, x: float, y: float, drill: float) -> None:
        self.holes.setdefault((int(x // 2), int(y // 2)), []).append((x, y, drill))

    def add_via(self, net: int, x: float, y: float, dia: float, drill: float, extra_ok: bool = True) -> None:
        v = pcbnew.PCB_VIA(self.board)
        v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        v.SetWidth(pcbnew.FromMM(dia))
        v.SetDrill(pcbnew.FromMM(drill))
        v.SetNet(self.net_items[net])
        self.board.Add(v)
        if not extra_ok:
            self.no_extra.add(v.m_Uuid.AsString())
        self.add_hole(x, y, drill)
        for li in range(self.n_layers):
            self.stamp(Shape("circle", (x, y, dia / 2), li), net, extra_ok=extra_ok)

    # ------------------------------------------------------------------ search
    def _pads_of(self, netname: str) -> list[pcbnew.PAD]:
        nc = self.net_codes[netname]
        return [p for fp in self.board.GetFootprints() for p in fp.Pads() if p.GetNetCode() == nc]

    def _pad_cells(self, pad: pcbnew.PAD) -> set[tuple[int, int, int]]:
        cells: set[tuple[int, int, int]] = set()
        for sh in self.pad_shapes(pad, self.layers):
            win = self._window(sh.bbox(), 0.0)
            if win is None:
                continue
            sl, px, py = win
            inside = sh.dist(px, py) <= 1e-9
            iy0, ix0 = sl[0].start, sl[1].start
            for yy, xx in zip(*np.nonzero(inside)):
                cells.add((sh.layer, ix0 + int(xx), iy0 + int(yy)))
        if not cells:   # pad smaller than a cell: use its centre
            c = pad.GetPosition()
            ix, iy = self.to_idx(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y))
            for sh in self.pad_shapes(pad, self.layers):
                cells.add((sh.layer, ix, iy))
        return cells

    def _free(self, l: int, ix: int, iy: int, r: float, net: int) -> bool:
        if not (0 <= ix < self.nx and 0 <= iy < self.ny):
            return False
        v = self.dil[(l, r)][iy, ix]
        return v == 0 or v == net

    def _via_free(self, ix: int, iy: int, rv: float, net: int) -> bool:
        return all(self._free(l, ix, iy, rv, net) for l in range(self.n_layers))

    NECK_PAD = 0.60     # pads narrower than this get a neck-down zone
    # a path that changes layer at a via goes on at the track's width, so its landing cell must also
    # clear the track on the new layer (the via alone is narrower than a 1.2 mm track).  Off by
    # default: the boards routed before it was found keep their copper exactly.
    check_via_landing = False
    NECK_REACH = 3.0    # mm beyond the pad edge in which the neck width may be used (clears the escape vias)

    def _neck_cells(self, pads: list[pcbnew.PAD], nc: NetClass) -> set[tuple[int, int]]:
        if nc.width <= self.classes["neck"].width:
            return set()
        out: set[tuple[int, int]] = set()
        for pad in pads:
            sz = pad.GetSize()
            if min(pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)) >= self.NECK_PAD:
                continue
            c = pad.GetPosition()
            cx, cy = self.to_idx(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y))
            reach = int((max(pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)) / 2 + self.NECK_REACH) / self.grid)
            for dx in range(-reach, reach + 1):
                for dy in range(-reach, reach + 1):
                    out.add((cx + dx, cy + dy))
        return out

    # a search that has expanded this many cells has failed: over all three boards the largest
    # successful search took 303 k expansions (99th percentile 168 k, median 223), while a search
    # with no path floods the board's reachable cells (~850 k on the AFE board) before giving up
    MAX_EXPAND = 500_000

    def _astar(self, net: int, nc: NetClass, sources: set, targets: set, max_expand: int = MAX_EXPAND,
               necks: set | None = None):
        necks = necks or set()
        r = round(nc.width / 2 + nc.clearance, 4)
        rv = round(nc.via_dia / 2 + nc.clearance, 4)
        layers = [l for l in nc.layers if l < self.n_layers]
        # the search runs in the window's own indices (ox, oy its corner), so a small window
        # costs a small raster copy as well as a small search
        win = self.window
        ox, oy, ex, ey = (0, 0, self.nx, self.ny) if win is None else (
            max(0, win[0]), max(0, win[1]), min(self.nx, win[2]), min(self.ny, win[3]))
        sl = (slice(oy, ey), slice(ox, ex))
        if win is not None:
            sources = {(l, x - ox, y - oy) for l, x, y in sources if ox <= x < ex and oy <= y < ey}
            targets = {(l, x - ox, y - oy) for l, x, y in targets if ox <= x < ex and oy <= y < ey}
            necks = {(x - ox, y - oy) for x, y in necks}
            if not sources or not targets:
                self.last_expanded = 0
                return None
        tx = np.array([t[1] for t in targets], dtype=float)
        ty = np.array([t[2] for t in targets], dtype=float)
        tcx, tcy = float(tx.mean()), float(ty.mean())
        tset = targets

        def h(ix: int, iy: int) -> float:
            dx, dy = abs(ix - tcx), abs(iy - tcy)
            return (max(dx, dy) + (SQRT2 - 1) * min(dx, dy)) * self.h_weight

        # plain nested lists index ~5x faster than numpy scalars in this loop
        cko = self.class_ko.get(nc.name)
        def blocked(l):
            return self.track_ko[l] | cko[l] if cko is not None else self.track_ko[l]
        grids = {l: np.where(blocked(l)[sl], -1, self.dil[(l, r)][sl]).tolist() for l in layers}
        nk = self.classes["neck"]
        rn = round(nk.width / 2 + nk.clearance, 4)
        ngrids = {l: np.where(blocked(l)[sl], -1, self.dil[(l, rn)][sl]).tolist() for l in layers} if necks else grids
        vgrids = [self.dil[(l, rv)][sl] for l in range(self.n_layers)]
        smd = self.smd_pad[sl]
        nxg, nyg = ex - ox, ey - oy
        pq: list = []
        g: dict = {}
        parent: dict = {}
        head: dict = {}          # heading on the best path into a cell (-1: none / after a via)
        turn_cost = {1: 0.3 / self.grid, 2: 1.5 / self.grid, 3: 6.0 / self.grid, 4: 30.0 / self.grid}
        for (l, ix, iy) in sources:
            if l not in layers:
                continue
            st = (l, ix, iy)
            g[st] = 0.0
            parent[st] = None
            head[st] = -1
            heapq.heappush(pq, (h(ix, iy), 0.0, st))
        expanded = 0
        while pq:
            f, gc, st = heapq.heappop(pq)
            if gc > g.get(st, 1e18) + 1e-9:
                continue
            l, ix, iy = st
            d = head[st]
            if st in tset and parent[st] is not None:
                self.last_expanded = expanded
                Router.OK_EXPANDED.append(expanded)
                path = []
                while st is not None:
                    path.append((st[0], st[1] + ox, st[2] + oy, 0))
                    st = parent[st]
                path.reverse()
                return path
            expanded += 1
            if expanded > max_expand:
                self.last_expanded = expanded
                return None
            for nd, (dx, dy) in enumerate(DIRS):
                jx, jy = ix + dx, iy + dy
                if not (0 <= jx < nxg and 0 <= jy < nyg):
                    continue
                cell = (l, jx, jy)
                intgt = cell in tset
                arr = ngrids[l] if (jx, jy) in necks else grids[l]
                if not intgt:
                    v = arr[jy][jx]
                    if v != 0 and v != net:
                        continue
                    if dx and dy:
                        # a diagonal step also sweeps the two orthogonal neighbours' corner
                        v1 = arr[iy][jx]
                        v2 = arr[jy][ix]
                        if (v1 != 0 and v1 != net) or (v2 != 0 and v2 != net):
                            continue
                step = SQRT2 if (dx and dy) else 1.0
                if d >= 0 and nd != d:
                    # penalties in mm of track: 45 deg bends are cheap, 90 deg ones are not
                    step += turn_cost[min((nd - d) % 8, (d - nd) % 8)]
                ns = cell
                ng = gc + step
                if ng < g.get(ns, 1e18):
                    g[ns] = ng
                    parent[ns] = st
                    head[ns] = nd
                    heapq.heappush(pq, (ng + h(jx, jy), ng, ns))
            # via
            if len(layers) > 1 and not smd[iy, ix] and all(int(vg[iy, ix]) in (0, net) for vg in vgrids) and self.hole_ok(self.x0 + (ix + ox) * self.grid, self.y0 + (iy + oy) * self.grid, nc.via_drill):
                for nl in layers:
                    if nl == l:
                        continue
                    if self.check_via_landing and (nl, ix, iy) not in tset:
                        v = (ngrids[nl] if (ix, iy) in necks else grids[nl])[iy][ix]
                        if v != 0 and v != net:
                            continue
                    ns = (nl, ix, iy)
                    ng = gc + nc.via_cost / self.grid   # via_cost is in mm of track
                    if ng < g.get(ns, 1e18):
                        g[ns] = ng
                        parent[ns] = st
                        head[ns] = -1
                        heapq.heappush(pq, (ng + h(ix, iy), ng, ns))
        self.last_expanded = expanded
        return None

    def route_net(self, netname: str, ncname: str, order: list[pcbnew.PAD] | None = None,
                  exits: dict[str, tuple[int, float, float]] | None = None) -> RouteResult:
        """``exits``: {part: (layer, x, y)}, the free end (board mm) of copper drawn out from that
        part's pads.  The route starts there at its full width, not at the pads, where it would neck."""
        nc = self.classes[ncname]
        if netname not in self.net_codes:
            return RouteResult(netname, False, reason="no such net")
        net = self.net_codes[netname]
        pads = order or self._pads_of(netname)
        if len(pads) < 2:
            return RouteResult(netname, True)
        exits = exits or {}
        out = [exits.get(p.GetParentFootprint().GetReference()) for p in pads]
        pad_cells = [self._pad_cells(p) if e is None else {(e[0], *self.to_idx(e[1], e[2]))} for p, e in zip(pads, out)]
        necks = self._neck_cells([p for p, e in zip(pads, out) if e is None], nc)
        if self.margin is not None:
            m = int(round(self.margin / self.grid))
            xs = [c[1] for cs in pad_cells for c in cs]
            ys = [c[2] for cs in pad_cells for c in cs]
            outer = self.window
            self.window = (min(xs) - m, min(ys) - m, max(xs) + m + 1, max(ys) + m + 1)
            try:
                return self._route_tree(netname, nc, net, pads, pad_cells, necks)
            finally:
                self.window = outer
        return self._route_tree(netname, nc, net, pads, pad_cells, necks)

    def _route_tree(self, netname, nc, net, pads, pad_cells, necks) -> RouteResult:
        # include copper already on the board for this net (e.g. pre-drawn tracks)
        tree = set(pad_cells[0])
        remaining = list(range(1, len(pads)))
        total_len = 0.0
        vias = 0
        while remaining:
            # nearest remaining pad to the tree (by centre distance)
            def dist_to_tree(i: int) -> float:
                c = pads[i].GetPosition()
                cx, cy = self.to_idx(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y))
                return min(abs(cx - t[1]) + abs(cy - t[2]) for t in tree)
            remaining.sort(key=dist_to_tree)
            i = remaining.pop(0)
            targets = pad_cells[i]
            if tree & targets:
                tree |= targets
                continue
            kw = {"max_expand": self.route_expand} if self.route_expand else {}
            path = self._astar(net, nc, tree, targets, necks=necks, **kw)
            if path is None:
                return RouteResult(netname, False, total_len, vias, f"no path to {pads[i].GetParentFootprint().GetReference()}.{pads[i].GetNumber()} (expanded {getattr(self, 'last_expanded', -1)}, sources {len(tree)})")
            L, V = self._emit(net, nc, path, necks)
            total_len += L
            vias += V
            for (l, ix, iy, _) in path:
                tree.add((l, ix, iy))
            tree |= targets
        return RouteResult(netname, True, total_len, vias)

    def _emit(self, net: int, nc: NetClass, path: list, necks: set | None = None) -> tuple[float, int]:
        """Write a path as merged straight segments and vias; neck-down inside ``necks``."""
        necks = necks or set()
        length = 0.0
        vias = 0
        run_start = path[0]
        prev = path[0]
        prev_dir = None
        pts: list[tuple[int, int, int]] = [(path[0][0], path[0][1], path[0][2])]
        for st in path[1:]:
            l, ix, iy, _ = st
            pl, px, py = prev[0], prev[1], prev[2]
            if l != pl:
                pts.append(("via", px, py))
                pts.append((l, ix, iy))
                prev_dir = None
            else:
                d = (ix - px, iy - py)
                same_zone = ((px, py) in necks) == ((ix, iy) in necks)
                if d == prev_dir and pts and pts[-1][0] == l and same_zone:
                    pts[-1] = (l, ix, iy)
                else:
                    pts.append((l, ix, iy))
                prev_dir = d
            prev = st
        # turn the point list into tracks
        cur = None
        for p in pts:
            if p[0] == "via":
                x, y = self.to_mm(p[1], p[2])
                self.add_via(net, x, y, nc.via_dia, nc.via_drill)
                vias += 1
                cur = None
                continue
            if cur is not None and cur[0] == p[0]:
                x1, y1 = self.to_mm(cur[1], cur[2])
                x2, y2 = self.to_mm(p[1], p[2])
                w = self.classes["neck"].width if ((cur[1], cur[2]) in necks or (p[1], p[2]) in necks) else nc.width
                self.add_track(net, p[0], x1, y1, x2, y2, w)
                length += math.hypot(x2 - x1, y2 - y1)
            cur = p
        return length, vias

    # ------------------------------------------------------------------ plane fan-out
    def fanout_to_plane(self, netname: str, ncname: str, max_dist: float = 2.5, skip_tht: bool = True,
                        skip_refs: set[str] | None = None, region: list[tuple[float, float]] | None = None,
                        only_refs: set[str] | None = None, skip_pads: set[str] | None = None) -> list[str]:
        """Give every SMD pad of ``netname`` a short stub and a via down to its plane.

        The via goes to the nearest spot within ``max_dist`` where a via fits (clear of other
        nets on every layer, clear of other holes, off the pad unless it is an exposed pad),
        and the stub is routed to it on the pad's layer, necked down at fine-pitch pads.
        Returns the pads that could not be fanned out."""
        nc = self.classes[ncname]
        nk = self.classes["neck"]
        net = self.net_codes.get(netname)
        failed: list[str] = []
        if net is None:
            return failed
        rv = round(nc.via_dia / 2 + nc.clearance, 4)
        for pad in self._pads_of(netname):
            is_tht = pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
            if is_tht and skip_tht:
                continue
            ref_ = pad.GetParentFootprint().GetReference()
            if skip_refs and ref_ in skip_refs:
                continue
            if only_refs is not None and ref_ not in only_refs:
                continue
            if skip_pads and f"{ref_}.{pad.GetNumber()}" in skip_pads:
                continue
            # a through-hole pin gets its stub on the back, where connectors leave room
            li = (self.n_layers - 1) if is_tht else (0 if pad.IsOnLayer(pcbnew.F_Cu) else self.n_layers - 1)
            c = pad.GetPosition()
            pxm, pym = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
            cix, ciy = self.to_idx(pxm, pym)
            sz = pad.GetSize()
            pw, ph = pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)
            fine = min(pw, ph) < self.NECK_PAD
            exposed = min(pw, ph) >= 2.0
            stub = nk if fine else nc
            # candidate via spots
            R = int(max_dist / self.grid)
            ys, xs = np.mgrid[max(0, ciy - R):min(self.ny, ciy + R + 1), max(0, cix - R):min(self.nx, cix + R + 1)]
            ok = np.ones(xs.shape, dtype=bool)
            for l in range(self.n_layers):
                v = self.dil[(l, rv)][ys, xs]
                ok &= (v == 0) | (v == net)
            if not exposed:
                # off the pad: the via's edge clears the pad copper by 0.1 mm
                own = self.cu[li][ys, xs] == net
                ok &= ~own
                dx_mm = np.abs(xs - cix) * self.grid
                dy_mm = np.abs(ys - ciy) * self.grid
                ok &= ~((dx_mm < pw / 2 + nc.via_dia / 2 + 0.1) & (dy_mm < ph / 2 + nc.via_dia / 2 + 0.1))
            if region is not None:
                # the via must land inside its rail's plane region, clear of the region edge
                gx_mm = self.x0 + xs * self.grid
                gy_mm = self.y0 + ys * self.grid
                ok &= _poly_inside(gx_mm, gy_mm, region) & (_poly_dist(gx_mm, gy_mm, region) == 0)
                inner = _poly_inside(gx_mm, gy_mm, region)
                d_edge = np.full(xs.shape, np.inf)
                for i_ in range(len(region)):
                    (ax, ay), (bx, by) = region[i_], region[(i_ + 1) % len(region)]
                    d_edge = np.minimum(d_edge, _seg_dist(gx_mm, gy_mm, ax, ay, bx, by))
                ok &= inner & (d_edge > nc.via_dia / 2 + 0.45)
            cand = [(int(x), int(y)) for y, x in zip(ys[ok], xs[ok])]
            cand.sort(key=lambda t: (t[0] - cix) ** 2 + (t[1] - ciy) ** 2)
            cand = [t for t in cand[:400] if self.hole_ok(*self.to_mm(*t), nc.via_drill)]
            if not cand:
                failed.append(f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}")
                continue
            if exposed:
                vx, vy = self.to_mm(*cand[0])
                self.add_via(net, vx, vy, nc.via_dia, nc.via_drill)
                continue
            src = {(li, t[1], t[2]) for t in self._pad_cells(pad) if t[0] == li}
            tgt = {(li, x, y) for (x, y) in cand[:120]}
            one_layer = NetClass(stub.name, stub.width, stub.clearance, stub.via_dia, stub.via_drill, layers=(li,))
            path = self._astar(net, one_layer, src, tgt, max_expand=60_000)
            if path is None:
                failed.append(f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}")
                continue
            self._emit(net, one_layer, path)
            ex, ey = path[-1][1], path[-1][2]
            vx, vy = self.to_mm(ex, ey)
            self.add_via(net, vx, vy, nc.via_dia, nc.via_drill)
        return failed
