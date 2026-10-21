"""Engraved text for printed parts, and its check: every stroke, and the material between
strokes, must be at least JLC3DP's 0.8 mm (resin and nylon).

``text_sketch`` sets a label in Arial Black at 7 mm with 0.6 mm added letter spacing, the
smallest that passes: strokes about 1.2 mm, letters 0.92 mm apart, counters 0.82 mm across (at
6 mm the counters of B, 8 and 0 close to 0.71 mm; the default letter spacing leaves 0.32 mm).

* strokes: the marks' 2-D faces (build123d) are rasterised at 0.02 mm and opened with a disk of
  the minimum width; a stroke narrower than the disk vanishes, while a sharp convex corner (an
  arrow tip) loses only a sliver, so blobs up to ``BLOB_MM2`` are corners, not strokes;
* material between strokes: the clearance between separate faces (neighbouring letters, arrows),
  and the widest disk that fits in each enclosed island (the counters of A, B, 8, 0 ...).

    from tools.engraving import report, text_sketch
    r = report(text_sketch("AFE").faces())    # {"stroke_blob_mm2", "face_gap_mm", "counter_mm", "ok"}
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

MIN_W = 0.8          # JLC3DP: engraved / embossed features in resin and nylon
BLOB_MM2 = 0.25      # a 0.8 mm disk rounding a 60-degree arrow tip loses 0.11 mm^2, Arial Black's tightest corner 0.21
FONT = Path(r"C:\Windows\Fonts\ariblk.ttf")      # Arial Black
SIZE, TRACK = 7.0, 0.6


def text_sketch(txt: str, size: float = SIZE, track: float = TRACK, font: Path = FONT):
    """A label as a build123d Sketch centred on the origin, letter by letter with ``track`` mm
    added to each advance (build123d's Text has no letter spacing)."""
    from build123d import Pos, Sketch, Text, TextAlign
    from PIL import ImageFont
    if not font.exists():
        raise FileNotFoundError(f"{font}: the engraving checks were tuned for Arial Black")
    pil = ImageFont.truetype(str(font), 1000)
    x, faces = 0.0, []
    for ch in txt:
        if ch != " ":
            glyph = Text(ch, font_size=size, font_path=str(font), text_align=(TextAlign.LEFT, TextAlign.BOTTOM))
            faces += (Pos(x, 0) * glyph).faces()
        x += pil.getlength(ch) / 1000 * size + track
    sk = Sketch(faces)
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


def stroke_blob(faces, min_w: float = MIN_W, px: float = 0.02) -> float:
    """Largest blob (mm^2) a ``min_w`` opening removes, for planar faces in their XY."""
    from scipy import ndimage
    img = _raster(list(faces), px, pad=2 * min_w)
    lost = img & ~ndimage.binary_opening(img, _disk(min_w / 2 / px))
    lab, n = ndimage.label(lost)
    return float(np.max(ndimage.sum(lost, lab, range(1, n + 1)))) * px * px if n else 0.0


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


def counter_width(faces, px: float = 0.02) -> float:
    """Narrowest enclosed island (mm): twice the largest inscribed radius of each inner wire."""
    from build123d import Face
    from scipy import ndimage
    best = float("inf")
    for f in faces:
        for w in f.inner_wires():
            img = _raster([Face(w)], px, pad=0.1)
            best = min(best, 2 * float(ndimage.distance_transform_edt(img).max()) * px)
    return best


def report(faces, min_w: float = MIN_W) -> dict:
    faces = list(faces)
    r = {"stroke_blob_mm2": stroke_blob(faces, min_w), "face_gap_mm": face_gap(faces), "counter_mm": counter_width(faces)}
    r["ok"] = r["stroke_blob_mm2"] <= BLOB_MM2 and r["face_gap_mm"] >= min_w and r["counter_mm"] >= min_w
    return r
