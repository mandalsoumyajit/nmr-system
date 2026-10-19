"""The printed system base, in two half-lapped tiles (build123d / OpenCascade).

    python base\\build_base.py

writes ``base/out/base_tile_A.step``/``.stl`` (AD3 cradle, adapter, AFE's AD3 end) and
``base_tile_B.step``/``.stl`` (AFE's probe end, probe board, magnet holder).  Every position is
``geometry.py``'s, which reads the holes from the board files and the holder geometry.

Features (base frame: X along the line, Y across, Z up from the plate's top face):
* a 7 mm plate whose top face is the datum everything stands on;
* the AD3 cradle: two side walls on the case's flat sides (1.0 mm clearance each side) and a
  push post behind its back face, between the USB-C socket and the 5 V jack, with an M3 insert
  for a thumb screw that pushes the AD3 and the adapter home into the AFE's socket;
* brass heat-set insert holes: M3 for the AFE's four 8 mm standoffs and the holder's four feet,
  M2 for the probe board's four 15 mm standoffs;
* a half-lap joint under the AFE: three M3 countersunk screws from the top into hex nuts
  trapped in the underside of tile A;
* engraved outlines and labels showing where each part goes; lightening windows where nothing
  stands.
"""

from __future__ import annotations

import sys
from pathlib import Path

from build123d import (Align, Box, Cone, Cylinder, Polygon, Pos, Rectangle, RectangleRounded, RegularPolygon, Rot,
                       Text, export_step, export_stl, extrude)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from base import geometry as g  # noqa: E402

OUT = HERE / "out"
T = g.PLATE_T
ENGRAVE = 0.4
GROOVE = 0.6
LAP_GAP_Z = 0.05        # each tongue stops this short of the plate's mid-plane
LAP_GAP_X = 0.2         # and this short of the other tile's step


def box(x0: float, y0: float, x1: float, y1: float, z0: float, z1: float):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def groove(p0: tuple[float, float], p1: tuple[float, float]):
    """A straight engraved line on the top face."""
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    n = (dx * dx + dy * dy) ** 0.5
    if n < 1e-6:
        return None
    nx, ny = -dy / n * GROOVE / 2, dx / n * GROOVE / 2
    pts = [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]
    area2 = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    pts = pts if area2 > 0 else pts[::-1]
    return Pos(0, 0, -ENGRAVE) * extrude(Polygon(*pts, align=None), ENGRAVE + 0.01)


def rect_grooves(x0, y0, x1, y1):
    return [groove(a, b) for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)))]


def label(text: str, x: float, y: float, size: float = 5.0, rot: float = 0.0):
    return Pos(x, y, -ENGRAVE) * Rot(0, 0, rot) * extrude(Text(text, font_size=size), ENGRAVE + 0.01)


def probe_outline_segments() -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The main probe board's Edge.Cuts, in the base frame (arcs as chords): its shadow."""
    import re
    text = g.PROBE_PCB.read_text(encoding="utf-8")
    segs = []
    for b in g._blocks(text, "gr_"):
        if '"Edge.Cuts"' not in b:
            continue
        s = re.search(r"\(start\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)
        e = re.search(r"\(end\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)
        if s and e:
            p0 = g.probe_xy(float(s.group(1)) - g.KICAD_ORIGIN, float(s.group(2)) - g.KICAD_ORIGIN)
            p1 = g.probe_xy(float(e.group(1)) - g.KICAD_ORIGIN, float(e.group(2)) - g.KICAD_ORIGIN)
            segs.append((p0, p1))
    return segs


def plate():
    z1, z2 = g.ZONE1, g.ZONE2
    body = box(z1[0], z1[1], z1[2], z1[3], -T, 0.0) + box(z2[0], z2[1], z2[2], z2[3], -T, 0.0)
    try:
        body = body.fillet(g.CORNER_R, body.edges().filter_by(lambda e: abs(e.tangent_at(0).Z) > 0.99))
    except Exception:                       # a concave corner the kernel will not round: leave it square
        pass

    # --- AD3 cradle
    half = g.AD3_W / 2 + g.AD3_CLEAR_Y
    for sy in (+1, -1):
        y0 = g.AD3_Y + sy * half
        body += box(g.WALLS_X[0], min(y0, y0 + sy * g.WALL_T), g.WALLS_X[1], max(y0, y0 + sy * g.WALL_T), -0.5, g.WALL_H)
    x_post0, x_post1 = g.POST_FRONT_X - g.POST_T, g.POST_FRONT_X
    body += box(x_post0, g.AD3_Y - g.POST_W / 2, x_post1, g.AD3_Y + g.POST_W / 2, -0.5, g.POST_H)
    # the push screw: M3 insert pressed in from the back face, clearance on to the front face
    d_ins, l_ins = g.INSERT["m3_insert"]
    body -= Pos(x_post0 - 0.01, g.AD3_Y, g.PUSH_Z) * Rot(0, 90, 0) * Cylinder(d_ins / 2, l_ins, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body -= Pos(x_post0 - 1.0, g.AD3_Y, g.PUSH_Z) * Rot(0, 90, 0) * Cylinder(1.7, g.POST_T + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    if g.AD3_LIFT > 0:
        body += box(g.POST_FRONT_X, g.AD3_Y - half, g.WALLS_X[1], g.AD3_Y + half, -0.5, g.AD3_LIFT)

    # --- lightening windows
    for _, (x0, y0, x1, y1) in g.WINDOWS:
        body -= Pos((x0 + x1) / 2, (y0 + y1) / 2, -T - 1.0) * extrude(RectangleRounded(x1 - x0, y1 - y0, g.WINDOW_R), T + 2.0)

    # --- insert holes
    for h in g.holes():
        d, depth = g.INSERT[h.kind]
        body -= Pos(h.x, h.y, 0.01) * Cylinder(d / 2, depth + 0.01, align=(Align.CENTER, Align.CENTER, Align.MAX))
        # a 0.4 mm lead-in so the insert starts square
        body -= Pos(h.x, h.y, 0.01) * Cone(d / 2 + 0.4, d / 2, 0.4, align=(Align.CENTER, Align.CENTER, Align.MAX))
        # and a clearance hole on through the plate: a male-female standoff's thread (6 mm on an
        # M3) passes through the insert instead of bottoming before the standoff seats, and the
        # air escapes when the insert is pressed in
        body -= Pos(h.x, h.y, -T - 1.0) * Cylinder(g.INSERT_CLEAR[h.kind] / 2, T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN))

    # --- engraved placement marks
    marks = []
    xf = g.AD3_FRONT_NOM
    marks += rect_grooves(xf - g.AD3_L, g.AD3_Y - g.AD3_W / 2, xf, g.AD3_Y + g.AD3_W / 2)
    marks += rect_grooves(xf, g.ADAPTER_Y - g.ADAPTER / 2, xf + g.ADAPTER, g.ADAPTER_Y + g.ADAPTER / 2)
    marks += rect_grooves(0.0, -g.AFE_H, g.AFE_W, 0.0)
    marks += [groove(a, b) for a, b in probe_outline_segments()]
    hx0, hx1 = g.HOLDER_X
    marks += rect_grooves(hx0, g.Y_BORE - g.HOLDER_FOOT_W / 2, hx1, g.Y_BORE + g.HOLDER_FOOT_W / 2)
    marks += [label("AD3", xf - 60.0, g.AD3_Y + 40.0, 7.0), label("push", g.POST_FRONT_X + 9.0, g.AD3_Y + 12.0, 3.5),
              label("BNC ADAPTER", xf + 30.0, g.ADAPTER_Y + 22.0, 4.0),
              label("AFE  (M3 x 8 mm standoffs)", 62.0, -8.5, 4.0),
              label("PROBE (M2 x 15 mm)", g.X_PROBE_REAR + 26.0, g.Y_BORE + 0.0, 3.5),
              label("MAGNET", g.X_C, g.Y_BORE + g.HOLDER_FOOT_W / 2 + 2.6, 3.5)]
    for m in marks:
        if m is not None:
            body -= m
    return body


def lap_keep(tile: str):
    """The region of the full plate that belongs to a tile (generous in Y and Z)."""
    xs, lap = g.X_SPLIT, g.LAP / 2
    ys = (g.ZONE1[1] - 10.0, g.ZONE1[3] + 10.0)
    if tile == "A":
        return (box(g.X_START - 10.0, ys[0], xs - lap, ys[1], -T - 5.0, 50.0)
                + box(xs - lap - 0.01, ys[0], xs + lap - LAP_GAP_X, ys[1], -T - 5.0, -T / 2 - LAP_GAP_Z))
    return (box(xs + lap, ys[0], g.X_END + 10.0, ys[1], -T - 5.0, 50.0)
            + box(xs - lap + LAP_GAP_X, ys[0], xs + lap + 0.01, ys[1], -T / 2 + LAP_GAP_Z, 50.0))


def lap_screws(tile: str):
    out = None
    s = g.LAP_SCREW
    for y in g.LAP_SCREW_Y:
        cut = Pos(g.X_SPLIT, y, -T - 1.0) * Cylinder(s["clear_d"] / 2, T + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        if tile == "B":     # 90-degree countersink from the top face
            depth = (s["csk_d"] - s["clear_d"]) / 2
            cut += Pos(g.X_SPLIT, y, 0.01) * Cone(s["csk_d"] / 2, s["clear_d"] / 2, depth + 0.01, align=(Align.CENTER, Align.CENTER, Align.MAX))
        else:               # hex nut trap in the underside
            hexagon = RegularPolygon(s["nut_af"] / 3 ** 0.5, 6)
            cut += Pos(g.X_SPLIT, y, -T - 0.01) * extrude(hexagon, s["nut_t"] + 0.01)
        out = cut if out is None else out + cut
    return out


def build() -> dict:
    full = plate()
    tiles = {}
    for t in ("A", "B"):
        tile = full & lap_keep(t)
        tile -= lap_screws(t)
        tiles[t] = tile
    return tiles


def main() -> None:
    OUT.mkdir(exist_ok=True)
    tiles = build()
    for t, body in tiles.items():
        bb = body.bounding_box()
        print(f"tile {t}: valid {body.is_valid}, volume {body.volume / 1000:.1f} cm3 (~{body.volume / 1000 * 1.24:.0f} g PLA solid), "
              f"bbox {bb.max.X - bb.min.X:.1f} x {bb.max.Y - bb.min.Y:.1f} x {bb.max.Z - bb.min.Z:.1f} mm")
        export_step(body, str(OUT / f"base_tile_{t}.step"))
        export_stl(body, str(OUT / f"base_tile_{t}.stl"), tolerance=0.02, angular_tolerance=0.1)
    print("wrote", ", ".join(str(OUT / f"base_tile_{t}.step") for t in tiles))


if __name__ == "__main__":
    main()
