"""The project's logo, drawn from the badge on the AFE board's silkscreen (pcbgen/logo.py): the
magnetization M precessing about B0 on its cone, over the free-induction decay it induces.  The colours are
the board's: solder mask, gold plating, silkscreen.

    python docs/logo/make_logo.py        writes logo.svg (the badge) and logo_banner.svg (badge and name)

Lettering is drawn as outlines, so the files look the same everywhere.  Needs matplotlib.
"""

from __future__ import annotations

import math
import pathlib

from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath

HERE = pathlib.Path(__file__).resolve().parent
MASK, MASK_HI, GOLD, SILK, COPPER = "#0f3d2e", "#1b5e46", "#e9b949", "#f7f7f2", "#ff9d5c"
S = 40.0                                          # drawing units per badge unit (badge radius 6)


def text(s: str, x: float, y: float, size: float, fill: str, weight: str = "bold", anchor: str = "start",
         style: str = "normal") -> str:
    tp = TextPath((0, 0), s, size=size, prop=FontProperties(family="DejaVu Sans", weight=weight, style=style))
    if anchor == "middle":
        x -= tp.get_extents().x0 + tp.get_extents().width / 2
    d = []
    for v, code in tp.iter_segments(curves=True):
        pts = [f"{x + v[i]:.2f} {y - v[i + 1]:.2f}" for i in range(0, len(v), 2)]
        d.append({1: "M", 2: "L", 3: "Q", 4: "C"}[code] + " ".join(pts) if code != 79 else "Z")
    return f'<path fill="{fill}" d="{"".join(d)}"/>'


def line(pts, w: float, stroke: str, extra: str = "") -> str:
    d = "M" + "L".join(f"{x * S:.2f} {y * S:.2f}" for x, y in pts)
    return f'<path fill="none" stroke="{stroke}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" {extra}d="{d}"/>'


def arrow(tail, tip, w: float, head: float, half: float, colour: str) -> str:
    dx, dy = tip[0] - tail[0], tip[1] - tail[1]
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    b = (tip[0] - ux * head, tip[1] - uy * head)
    tri = [tip, (b[0] - uy * half, b[1] + ux * half), (b[0] + uy * half, b[1] - ux * half)]
    return line([tail, (b[0] + ux * 0.1, b[1] + uy * 0.1)], w, colour) + \
        f'<path fill="{colour}" d="M' + "L".join(f"{x * S:.2f} {y * S:.2f}" for x, y in tri) + 'Z"/>'


def badge() -> str:
    """The badge, centred on the origin, radius 6 S (geometry as pcbgen/logo.py's nmr_badge)."""
    apex, ex, ey, rx, ry = (0.0, 1.5), 0.0, -2.5, 3.1, 0.95
    rim = lambda deg: (ex + rx * math.cos(math.radians(deg)), ey + ry * math.sin(math.radians(deg)))   # noqa: E731
    arc = lambda a, b: [rim(a + (b - a) * i / 40) for i in range(41)]                                   # noqa: E731
    o = [f'<circle r="{6 * S}" fill="url(#mask)"/>',
         f'<circle r="{5.83 * S:.1f}" fill="none" stroke="{GOLD}" stroke-width="{0.34 * S:.1f}"/>']
    cone = [apex] + arc(180, 0)
    o.append(f'<path fill="{SILK}" fill-opacity="0.10" d="M' + "L".join(f"{x * S:.2f} {y * S:.2f}" for x, y in cone) + 'Z"/>')
    o += [line(arc(180, 360), 4.5, SILK, 'stroke-dasharray="9 11" stroke-opacity="0.75" '),
          line([apex, rim(180)], 4.5, SILK), line([apex, rim(0)], 4.5, SILK)]
    o.append(arrow(apex, (0.0, -5.05), 8, 0.95, 0.42, SILK))
    o += [line(arc(0, 180), 6, SILK), arrow(rim(128), rim(152), 6, 0.75, 0.36, SILK)]
    o.append(arrow(apex, rim(38), 12, 1.15, 0.52, COPPER))
    o += [text("B", 0.55 * S, -3.85 * S, 1.3 * S, SILK), text("0", 1.5 * S, -3.55 * S, 0.8 * S, SILK),
          text("M", 3.0 * S, -0.35 * S, 1.3 * S, COPPER)]
    y0, x0, x1 = 3.3, -4.15, 4.15
    o.append(line([(x0, y0), (x1, y0)], 3, SILK, 'stroke-opacity="0.45" '))
    fid = [(x0 + (x1 - x0) * i / 480, y0 - 1.45 * math.exp(-2.3 * i / 480) * math.sin(2 * math.pi * 5.5 * i / 480)) for i in range(481)]
    o.append(line(fid, 6.5, GOLD))
    return "\n".join(o)


def svg(w: float, h: float, x0: float, y0: float, body: str, title: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{title}">\n'
            f'<title>{title}</title>\n<defs><radialGradient id="mask" cx="0.4" cy="0.3" r="0.8"><stop offset="0" stop-color="{MASK_HI}"/>'
            f'<stop offset="1" stop-color="{MASK}"/></radialGradient></defs>\n{body}\n</svg>\n')


def main() -> None:
    (HERE / "logo.svg").write_text(svg(500, 500, -250, -250, badge(), "Desktop NMR logo"), encoding="ascii", newline="\n")
    w, h = 1600, 560
    b = [f'<rect x="-280" y="-280" width="{w}" height="{h}" rx="44" fill="{MASK}"/>', badge(),
         text("Desktop NMR", 300, 8, 122, SILK), text("Open hardware and software", 306, 84, 50, GOLD, weight="normal"),
         text("for magnetic resonance", 306, 148, 50, GOLD, weight="normal")]
    (HERE / "logo_banner.svg").write_text(svg(w, h, -280, -280, "\n".join(b), "Desktop NMR: open hardware and software for magnetic resonance"),
                                          encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
