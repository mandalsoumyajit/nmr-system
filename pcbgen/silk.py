"""Silkscreen text placement: every label and reference designator lands where DRC
has nothing to say about it.

Each text gets an ordered list of candidate positions (a pin label walks outward
from its pin, a board note spirals out from where it was asked for, a reference
designator tries the four sides and corners of its part) and a list of sizes,
largest first.  It takes the first candidate whose box clears, on its own side
of the board:

* every pad on that side's copper (silk is clipped by the mask opening),
* every part's courtyard (text under a part body cannot be read once it is fitted),
* every footprint silk line and every text already placed,
* the board edge, by ``EDGE`` (fillets included: the edge is read from Edge.Cuts).

A reference that fits nowhere moves to the fab layer, where the assembly
drawing still carries it, and the report says so.
"""

from __future__ import annotations

import math

import numpy as np
import pcbnew

PAD_GAP = 0.15        # silk to a mask opening
SILK_GAP = 0.12       # silk to silk
CRT_GAP = 0.05        # text to a courtyard
EDGE = 0.40           # text to the board edge
SIZES = (0.8, 0.7, 0.6)   # 0.6 mm is the board's min_text_height


def _mm(v: int) -> float:
    return pcbnew.ToMM(v)


def _box(item) -> tuple[float, float, float, float]:
    bb = item.GetBoundingBox()
    return _mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom())


def _edge_segments(board) -> np.ndarray:
    segs = []
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        if d.GetShape() == pcbnew.SHAPE_T_ARC:
            c = d.GetCenter()
            r = _mm(d.GetRadius())
            a0 = math.radians(d.GetArcAngleStart().AsDegrees())
            sweep = math.radians(d.GetArcAngle().AsDegrees())
            n = max(4, int(abs(sweep) * r / 0.1))
            pts = [(_mm(c.x) + r * math.cos(a0 + sweep * k / n), _mm(c.y) + r * math.sin(a0 + sweep * k / n)) for k in range(n + 1)]
            segs += [(*pts[k], *pts[k + 1]) for k in range(n)]
        else:
            s, e = d.GetStart(), d.GetEnd()
            segs.append((_mm(s.x), _mm(s.y), _mm(e.x), _mm(e.y)))
    return np.array(segs, dtype=float)


class SilkPlacer:
    def __init__(self, board, outline: list[tuple[float, float]]) -> None:
        self.board = board
        self.outline = outline
        self.edges = _edge_segments(board)
        self.report: list[str] = []
        self.obst = {"F": [], "B": []}       # (x0, y0, x1, y1) boxes already inflated
        self._collect()

    # ------------------------------------------------------------------ obstacles
    def drop_offboard_silk(self) -> int:
        """Remove footprint silk that cannot be printed: any line of a part's outline that runs
        past the board edge (a right-angle socket's overhang, a connector body over the edge)."""
        n = 0
        for fp in self.board.GetFootprints():
            for g in list(fp.GraphicalItems()):
                if g.GetLayer() not in (pcbnew.F_SilkS, pcbnew.B_SilkS) or g.GetClass() == "PCB_TEXT":
                    continue
                if not self._inside(_box(g), edge=0.0):
                    fp.Remove(g)
                    n += 1
        return n

    def _collect(self) -> None:
        for d in self.board.GetDrawings():
            if d.GetClass() == "PCB_SHAPE" and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                self._add("F" if d.GetLayer() == pcbnew.F_SilkS else "B", _box(d), SILK_GAP)
        for fp in self.board.GetFootprints():
            for side, cu, silk, crt in (("F", pcbnew.F_Cu, pcbnew.F_SilkS, pcbnew.F_CrtYd),
                                        ("B", pcbnew.B_Cu, pcbnew.B_SilkS, pcbnew.B_CrtYd)):
                for p in fp.Pads():
                    if p.IsOnLayer(cu) or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                        self._add(side, _box(p), PAD_GAP)
                for g in fp.GraphicalItems():
                    if g.GetLayer() == silk and g.GetClass() != "PCB_TEXT":
                        self._add(side, _box(g), SILK_GAP)
                cy = fp.GetCourtyard(crt)
                if cy.OutlineCount():
                    bb = cy.BBox()
                    self._add(side, (_mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom())), CRT_GAP)

    def _add(self, side: str, b, gap: float) -> None:
        x0, y0, x1, y1 = b
        self.obst[side].append((x0 - gap, y0 - gap, x1 + gap, y1 + gap))

    # ------------------------------------------------------------------ tests
    def _clear(self, side: str, b) -> bool:
        x0, y0, x1, y1 = b
        if self.obst[side]:
            o = np.asarray(self.obst[side])
            if np.any((o[:, 0] < x1) & (o[:, 2] > x0) & (o[:, 1] < y1) & (o[:, 3] > y0)):
                return False
        return self._inside(b)

    def _inside(self, b, edge: float = EDGE) -> bool:
        from .router import _poly_inside
        x0, y0, x1, y1 = b
        # sample the box perimeter: every point inside the outline and EDGE from every edge piece
        n = max(2, int(max(x1 - x0, y1 - y0) / 0.2) + 1)
        t = np.linspace(0.0, 1.0, n)
        px = np.concatenate([x0 + (x1 - x0) * t, x0 + (x1 - x0) * t, np.full(n, x0), np.full(n, x1)])
        py = np.concatenate([np.full(n, y0), np.full(n, y1), y0 + (y1 - y0) * t, y0 + (y1 - y0) * t])
        if not np.all(_poly_inside(px, py, self.outline)):
            return False
        e = self.edges
        dx, dy = e[:, 2] - e[:, 0], e[:, 3] - e[:, 1]
        l2 = np.maximum(dx * dx + dy * dy, 1e-12)
        tt = np.clip(((px[:, None] - e[None, :, 0]) * dx + (py[:, None] - e[None, :, 1]) * dy) / l2, 0, 1)
        d = np.hypot(px[:, None] - (e[None, :, 0] + tt * dx), py[:, None] - (e[None, :, 1] + tt * dy))
        return bool(d.min() >= edge)

    # ------------------------------------------------------------------ placement
    def _try(self, item, side: str, cands, sizes) -> bool:
        for size in sizes:
            item.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
            item.SetTextThickness(pcbnew.FromMM(max(0.10, size * 0.15)))
            for (x, y) in cands:
                item.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
                b = _box(item)
                if __import__("os").environ.get("SILK_DEBUG") == item.GetText():
                    o = np.asarray(self.obst[side])
                    hit = (o[:, 0] < b[2]) & (o[:, 2] > b[0]) & (o[:, 1] < b[3]) & (o[:, 3] > b[1])
                    print("SILKDBG", size, [round(v - 100, 2) for v in b], int(hit.sum()), self._inside(b))
                if self._clear(side, b):
                    self._add(side, b, SILK_GAP)
                    return True
        return False

    def place_text(self, item, side: str, cands, sizes=SIZES, name: str = "") -> bool:
        ok = self._try(item, side, cands, sizes)
        if not ok:
            # keep it where it was asked for, at the smallest size, and say so
            x, y = cands[0]
            item.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
            self.report.append(f"SILK no clear spot for text {name or item.GetText()!r}")
        return ok

    def place_refs(self, skip: set[str] = frozenset()) -> None:
        fps = sorted(self.board.GetFootprints(), key=lambda f: -_area(f))
        for fp in fps:
            ref = fp.GetReference()
            r = fp.Reference()
            side = "B" if fp.IsFlipped() else "F"
            if ref in skip:
                # parts with no body to label (net ties): the fab drawing carries the reference
                r.SetLayer(pcbnew.B_Fab if side == "B" else pcbnew.F_Fab)
                continue
            if not r.IsVisible():
                continue
            r.SetLayer(pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS)
            r.SetMirrored(side == "B")
            r.SetTextAngleDegrees(0)
            r.SetKeepUpright(True)
            cy = fp.GetCourtyard(pcbnew.B_CrtYd if side == "B" else pcbnew.F_CrtYd)
            bb = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
            x0, y0, x1, y1 = _mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom())
            if self._try(r, side, _ref_cands(x0, y0, x1, y1), SIZES):
                continue
            r.SetLayer(pcbnew.B_Fab if side == "B" else pcbnew.F_Fab)
            r.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM((x0 + x1) / 2), pcbnew.FromMM((y0 + y1) / 2)))
            self.report.append(f"SILK {ref}: no clear spot, reference on the fab layer only")


def _area(fp) -> float:
    bb = fp.GetBoundingBox(False)
    return _mm(bb.GetWidth()) * _mm(bb.GetHeight())


def _ref_cands(x0, y0, x1, y1):
    """Centres to try for a reference beside a part's courtyard box: above, below, left,
    right, then the corners, each a little further out on every round."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    out = []
    for g in (0.55, 0.85, 1.2, 1.6, 2.1):
        # the text box is about 0.8 tall and up to ~3 wide: offsets clear the courtyard by g
        out += [(cx, y0 - g), (cx, y1 + g), (x0 - g - 1.0, cy), (x1 + g + 1.0, cy),
                (x0 - g, y0 - g), (x1 + g, y0 - g), (x0 - g, y1 + g), (x1 + g, y1 + g)]
    return out


def spiral(x: float, y: float, rmax: float = 4.0, step: float = 0.3) -> list[tuple[float, float]]:
    out = [(x, y)]
    r = step
    while r <= rmax + 1e-9:
        n = max(8, int(2 * math.pi * r / step))
        out += [(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
        r += step
    return out


def ray(x: float, y: float, ux: float, uy: float, d0: float, d1: float, step: float = 0.15) -> list[tuple[float, float]]:
    n = int((d1 - d0) / step) + 1
    return [(x + ux * (d0 + k * step), y + uy * (d0 + k * step)) for k in range(n)]
