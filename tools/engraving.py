"""Engraved text and marks for printed parts, and their check: every stroke, and every wall of
material between or inside strokes, must be at least JLC3DP's 0.8 mm (resin and nylon).

``text_sketch`` sets a label in Verdana Bold at 7 mm with 0.6 mm added letter spacing, and
``closed`` then rounds every inside corner of a mark by CLOSE_R (grow, then shrink back): a
wedge of material between two strokes (the counter of an A, the notches of N, R and 3) ends in a
0.9 mm round instead of a point, and any opening narrower than 0.9 mm is filled.  JLC3DP's review
flagged both in Arial Black: its wedge tips, and S and E openings of 0.31 mm.  Verdana's openings
are wide, so the closing changes no letter's shape, only its sharp inside corners.

The check (``report``), on the marks' 2-D faces (build123d) rasterised at 0.02 mm:
* strokes: an opening with a 0.8 mm disk; a stroke narrower than the disk vanishes, while a
  sharp outside corner (an arrow tip) loses only a sliver, so blobs up to ``BLOB_MM2`` are corners;
* material: a closing with a 0.8 mm disk; anything it fills (a gap between letters, an opening, a
  counter, a wedge tip) is material narrower than 0.8 mm.  Up to ``GAP_MM2`` is pixel noise;
* and, exactly, the clearance between separate faces (neighbouring letters, arrows).

    from tools.engraving import report, text_sketch
    r = report(text_sketch("AFE").faces())    # {"stroke_blob_mm2", "gap_blob_mm2", "face_gap_mm", "ok"}
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

MIN_W = 0.8          # JLC3DP: engraved / embossed features in resin and nylon
CLOSE_R = 0.45       # inside corners of every mark rounded to this (0.05 mm over MIN_W / 2)
BLOB_MM2 = 0.25      # a 0.8 mm disk rounding a 60-degree arrow tip loses 0.11 mm^2
GAP_MM2 = 0.02       # 50 pixels: the raster's own noise along curves after a CLOSE_R closing
FONT = Path(r"C:\Windows\Fonts\verdanab.ttf")    # Verdana Bold
SIZE, TRACK = 7.0, 0.6


CHORD = 0.05         # mm: curves become polylines this fine for the closing


def _wire_points(w) -> list[tuple[float, float]]:
    pts = []
    for e in w.order_edges():
        n = 1 if e.geom_type.name == "LINE" else max(2, int(np.ceil(e.length / CHORD)))
        pts += [(p.X, p.Y) for p in e.positions([i / n for i in range(n)])]
    return pts


def closed(sk, r: float = CLOSE_R):
    """A mark with its inside corners rounded by r: the union of its faces grown by r, then shrunk
    by r (shapely: OpenCascade's 2-D offset fails shrinking grown glyph splines).  Back as
    polyline faces, curves in CHORD-long segments."""
    from build123d import Face, Sketch, Vector, Wire
    from shapely.geometry import Polygon as SPoly
    from shapely.ops import unary_union
    shapes = [SPoly(_wire_points(f.outer_wire()), [_wire_points(w) for w in f.inner_wires()]).buffer(0) for f in sk.faces()]
    res = unary_union(shapes).buffer(r, quad_segs=16).buffer(-r, quad_segs=16)
    polys = list(res.geoms) if hasattr(res, "geoms") else [res]

    def wire(coords):
        return Wire.make_polygon([Vector(x, y, 0) for x, y in list(coords)[:-1]], close=True)
    faces = []
    for p in polys:
        if p.is_empty or p.area < 1e-6:
            continue
        f = Face(wire(p.exterior.coords), [wire(i.coords) for i in p.interiors])
        faces.append(f if f.normal_at().Z > 0 else -f)
    return Sketch(faces)


def text_sketch(txt: str, size: float = SIZE, track: float = TRACK, font: Path = FONT):
    """A label as a build123d Sketch centred on the origin, letter by letter with ``track`` mm
    added to each advance (build123d's Text has no letter spacing), its inside corners closed."""
    from build123d import Pos, Sketch, Text, TextAlign
    from PIL import ImageFont
    if not font.exists():
        raise FileNotFoundError(f"{font}: the engraving checks were tuned for Verdana Bold")
    pil = ImageFont.truetype(str(font), 1000)
    x, faces = 0.0, []
    for ch in txt:
        if ch != " ":
            glyph = Text(ch, font_size=size, font_path=str(font), text_align=(TextAlign.LEFT, TextAlign.BOTTOM))
            faces += (Pos(x, 0) * glyph).faces()
        x += pil.getlength(ch) / 1000 * size + track
    sk = closed(Sketch(faces))
    c = sk.bounding_box().center()
    return Pos(-c.X, -c.Y) * sk


def _raster(faces, px: float, pad: float):
    from PIL import Image, ImageDraw
    tris = []
    for f in faces:
        verts, idx = f.tessellate(px / 4)
        v = np.array([(p.X, p.Y) for p in verts])
        tris += [v[list(t)] for t in idx]
    allp = np.concatenate(tris)
    x0, y0 = allp.min(axis=0) - pad
    x1, y1 = allp.max(axis=0) + pad
    w, h = int((x1 - x0) / px) + 1, int((y1 - y0) / px) + 1
    img = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(img)
    for t in tris:
        d.polygon([((x - x0) / px, (y1 - y) / px) for x, y in t], fill=1)
    return np.array(img, dtype=bool)


def _disk(r_px: float):
    n = int(np.ceil(r_px))
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
    return xx * xx + yy * yy <= r_px * r_px


def _largest(mask, px: float) -> float:
    from scipy import ndimage
    lab, n = ndimage.label(mask)
    return float(np.max(ndimage.sum(mask, lab, range(1, n + 1)))) * px * px if n else 0.0


def blobs(faces, min_w: float = MIN_W, px: float = 0.02) -> tuple[float, float]:
    """(largest blob a ``min_w`` opening removes, largest blob a ``min_w`` closing fills), mm^2."""
    from scipy import ndimage
    img = _raster(list(faces), px, pad=2 * min_w)
    k = _disk(min_w / 2 / px)
    return (_largest(img & ~ndimage.binary_opening(img, k), px),
            _largest(ndimage.binary_closing(img, k) & ~img, px))


def face_gap(faces) -> float:
    """Smallest clearance (mm) between two separate faces."""
    faces = list(faces)
    best = float("inf")
    for i, a in enumerate(faces):
        ba = a.bounding_box()
        for b in faces[i + 1:]:
            bb = b.bounding_box()
            if (bb.min.X > ba.max.X + 2 or ba.min.X > bb.max.X + 2 or bb.min.Y > ba.max.Y + 2 or ba.min.Y > bb.max.Y + 2):
                continue
            best = min(best, a.distance_to(b))
    return best


def report(faces, min_w: float = MIN_W) -> dict:
    faces = list(faces)
    s, g = blobs(faces, min_w)
    r = {"stroke_blob_mm2": s, "gap_blob_mm2": g, "face_gap_mm": face_gap(faces)}
    r["ok"] = s <= BLOB_MM2 and g <= GAP_MM2 and r["face_gap_mm"] >= min_w
    return r
