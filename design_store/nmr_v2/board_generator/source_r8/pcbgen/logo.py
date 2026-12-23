"""Board artwork on the silkscreen: an NMR badge and a boxed name / revision / date label.

The badge is drawn from geometry, so it scales and needs no bitmap: a magnetisation vector M
tipped off the static field B0 and precessing about it (the cone and its rim, with an arrow
for the sense of precession), and under it the free-induction decay that precession induces
in the coil.  Line widths stay at or above 0.15 mm so the fab can print them.
"""

from __future__ import annotations

import math

import pcbnew

W_LINE = 0.18          # silk stroke
W_THIN = 0.15


def _p(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


def _seg(board, layer, a, b, w=W_LINE) -> None:
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(layer)
    s.SetStart(_p(*a))
    s.SetEnd(_p(*b))
    s.SetWidth(pcbnew.FromMM(w))
    board.Add(s)


def _poly(board, layer, pts, w=W_LINE) -> None:
    for a, b in zip(pts, pts[1:]):
        _seg(board, layer, a, b, w)


def _filled(board, layer, pts) -> None:
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_POLY)
    s.SetLayer(layer)
    s.SetPolyPoints([_p(*q) for q in pts])
    s.SetFilled(True)
    s.SetWidth(pcbnew.FromMM(0.05))
    board.Add(s)


def _circle(board, layer, c, r, w=W_LINE) -> None:
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetLayer(layer)
    s.SetCenter(_p(*c))
    s.SetEnd(_p(c[0] + r, c[1]))
    s.SetWidth(pcbnew.FromMM(w))
    board.Add(s)


def _arrow(board, layer, tail, tip, head=0.9, half=0.38, w=W_LINE) -> None:
    """A shaft from tail to the base of a filled head at tip."""
    dx, dy = tip[0] - tail[0], tip[1] - tail[1]
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    bx, by = tip[0] - ux * head, tip[1] - uy * head
    _seg(board, layer, tail, (bx, by), w)
    _filled(board, layer, [tip, (bx - uy * half, by + ux * half), (bx + uy * half, by - ux * half)])


def _text(board, layer, s, x, y, size, bold=False, justify="center") -> pcbnew.PCB_TEXT:
    t = pcbnew.PCB_TEXT(board)
    t.SetLayer(layer)
    t.SetText(s)
    t.SetPosition(_p(x, y))
    t.SetTextSize(_p(size, size))
    t.SetTextThickness(pcbnew.FromMM(max(0.12, size * (0.19 if bold else 0.14))))
    if justify == "left":
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    board.Add(t)
    return t


def nmr_badge(board, cx: float, cy: float, r: float = 6.0, layer: int = pcbnew.F_SilkS) -> None:
    """Round badge of radius r (mm) centred at (cx, cy), absolute board coordinates."""
    k = r / 6.0
    P = lambda x, y: (cx + x * k, cy + y * k)          # noqa: E731  (badge frame, y down)
    _circle(board, layer, (cx, cy), r, W_LINE)
    # B0 up the axis from the cone's apex
    apex = (0.0, 1.5)
    _arrow(board, layer, P(*apex), P(0.0, -5.2), head=0.95 * k, half=0.42 * k)
    _text(board, layer, "B", *P(1.15, -4.45), 0.95 * k, bold=True)     # (subscript drawn as its own text:
    _text(board, layer, "0", *P(1.85, -4.05), 0.6 * k, bold=True)      #  KiCad's plotter misplaces markup)
    # precession cone: rim ellipse (front half solid, back half dashed), two generators
    ecx, ecy, rx, ry = 0.0, -2.5, 3.1, 0.95
    n = 48
    rim = [P(ecx + rx * math.cos(2 * math.pi * i / n), ecy + ry * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
    for i in range(n):
        front = math.sin(2 * math.pi * (i + 0.5) / n) > 0          # +y is toward the viewer
        if front or i % 2 == 0:
            _seg(board, layer, rim[i], rim[i + 1], W_THIN)
    _seg(board, layer, P(*apex), P(ecx - rx, ecy), W_THIN)
    _seg(board, layer, P(*apex), P(ecx + rx, ecy), W_THIN)
    # M: from the apex to a point on the rim's front, with its label
    th = math.radians(38)
    m_tip = (ecx + rx * math.cos(th), ecy + ry * math.sin(th))
    _arrow(board, layer, P(*apex), P(*m_tip), head=1.0 * k, half=0.42 * k, w=0.25)
    _text(board, layer, "M", *P(3.55, -0.9), 0.8 * k, bold=True)
    # sense of precession: a small head on the rim's front, left of centre
    t0, t1 = math.radians(120), math.radians(150)
    a = (ecx + rx * math.cos(t0), ecy + ry * math.sin(t0))
    b = (ecx + rx * math.cos(t1), ecy + ry * math.sin(t1))
    _arrow(board, layer, P(*a), P(*b), head=0.7 * k, half=0.3 * k, w=W_THIN)
    # free-induction decay across the lower chord, with its time axis
    y0, x0, x1 = 3.25, -4.6, 4.6
    _seg(board, layer, P(x0, y0), P(x1, y0), W_THIN)
    pts = []
    for i in range(241):
        t = i / 240
        x = x0 + (x1 - x0) * t
        pts.append(P(x, y0 - 1.3 * math.exp(-2.3 * t) * math.sin(2 * math.pi * 5.5 * t)))
    _poly(board, layer, pts, W_THIN)


def label_block(board, x: float, y: float, lines: list[tuple[str, float, bool]], pad: float = 0.9,
                layer: int = pcbnew.F_SilkS, min_w: float = 0.0) -> tuple[float, float, float, float]:
    """A boxed, left-aligned stack of text lines with its top-left corner at (x, y), absolute
    coordinates.  ``lines`` = [(text, height, bold)].  Returns the box (x0, y0, x1, y1)."""
    texts = []
    cy = y + pad
    for s, h, bold in lines:
        t = _text(board, layer, s, x + pad, cy + h / 2, h, bold, justify="left")
        texts.append(t)
        cy += h * 1.65
    right = max(pcbnew.ToMM(t.GetBoundingBox().GetRight()) for t in texts)
    x1 = max(right + pad, x + min_w)
    y1 = cy - (lines[-1][1] * 0.65) + pad
    _poly(board, layer, [(x, y), (x1, y), (x1, y1), (x, y1), (x, y)], W_LINE)
    return x, y, x1, y1
