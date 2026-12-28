"""Footprints and 3D models for the parts KiCad's own libraries do not cover.

Every footprint written here carries what a library footprint carries: copper
pads at the datasheet land pattern, a silkscreen body outline that stays clear
of the pads, a filled pin-1 dot on the silkscreen, a fab-layer body with a
chamfered pin-1 corner, a courtyard, and a 3D model.  The 3D models are
written as simple VRML (body box, pin-1 dot, terminals) into
``NMR_Custom.3dshapes`` next to the footprint library, so a board with these
parts renders complete in the 3D viewer and in ``kicad-cli pcb render``.
"""

from __future__ import annotations

import math
import pathlib
import uuid
from dataclasses import dataclass, field

from . import kicad_install

KICAD_SHARE = kicad_install.KICAD_SHARE
STD_FP_DIR = KICAD_SHARE / "footprints"
STD_3D_DIR = KICAD_SHARE / "3dmodels"

SILK_W = 0.12
SILK_PAD_GAP = 0.20        # silkscreen keeps this far from any pad copper
DOT_R = 0.25


def _uuid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"nmr_pcbgen_{seed}"))


@dataclass
class Pad:
    num: str
    x: float
    y: float
    w: float
    h: float
    shape: str = "roundrect"          # rect | roundrect | circle | oval
    drill: float | None = None        # None: SMD
    layers: str = "F"                 # SMD side
    rratio: float = 0.25
    margin: float = 0.0               # mask and paste openings less the copper, per side; < 0: mask defined


@dataclass
class Body:
    """Component body in footprint coordinates (mm) and its height."""
    x1: float
    y1: float
    x2: float
    y2: float
    height: float
    color: tuple[float, float, float] = (0.15, 0.15, 0.15)
    z0: float = 0.0                   # standoff above the board


@dataclass
class Terminal:
    """A visible metal terminal for the 3D model (box)."""
    x1: float
    y1: float
    x2: float
    y2: float
    z1: float
    z2: float


@dataclass
class CustomFootprint:
    name: str
    descr: str
    pads: list[Pad]
    body: Body
    pin1: tuple[float, float] | None = None       # where the silk dot goes; None = no polarity
    terminals: list[Terminal] = field(default_factory=list)
    extra_bodies: list[Body] = field(default_factory=list)
    attr: str = "smd"                              # smd | through_hole | board_only
    datasheet: str = ""
    courtyard_margin: float = 0.25
    keep_silk_inside: bool = False                 # draw silk on the body edge even under pads (never used on copper)
    exclude_bom: bool = False
    model: bool = True
    model_body: bool = True                        # False: the 3D model is the extra bodies only
    silk_clip: tuple[float, float, float, float] | None = None   # keep silkscreen inside this box (board edge)
    silk_segs: list[tuple[float, float, float, float]] | None = None   # the outline, given instead of derived
    top_view: str = ""                             # the drawing the pin positions follow, seen from ABOVE


# ---------------------------------------------------------------------------- silkscreen
def _pad_rects(pads: list[Pad]) -> list[tuple[float, float, float, float]]:
    return [(p.x - p.w / 2 - SILK_PAD_GAP, p.y - p.h / 2 - SILK_PAD_GAP,
             p.x + p.w / 2 + SILK_PAD_GAP, p.y + p.h / 2 + SILK_PAD_GAP) for p in pads]


def _clip_segment(x1, y1, x2, y2, rects) -> list[tuple[float, float, float, float]]:
    """Remove the parts of an axis-aligned segment that fall inside any rect."""
    horiz = abs(y1 - y2) < 1e-9
    a, b = (min(x1, x2), max(x1, x2)) if horiz else (min(y1, y2), max(y1, y2))
    c = y1 if horiz else x1
    pieces = [(a, b)]
    for rx1, ry1, rx2, ry2 in rects:
        lo, hi, cmin, cmax = (rx1, rx2, ry1, ry2) if horiz else (ry1, ry2, rx1, rx2)
        if not (cmin - SILK_W / 2 <= c <= cmax + SILK_W / 2):
            continue
        nxt = []
        for s, e in pieces:
            if e <= lo or s >= hi:
                nxt.append((s, e))
                continue
            if s < lo:
                nxt.append((s, lo))
            if e > hi:
                nxt.append((hi, e))
        pieces = nxt
    out = []
    for s, e in pieces:
        if e - s < 0.15:
            continue
        out.append((s, c, e, c) if horiz else (c, s, c, e))
    return out


def silk_outline(body: Body, pads: list[Pad], grow: float = 0.0) -> list[tuple[float, float, float, float]]:
    x1, y1, x2, y2 = body.x1 - grow, body.y1 - grow, body.x2 + grow, body.y2 + grow
    rects = _pad_rects(pads)
    segs = []
    for s in [(x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)]:
        segs += _clip_segment(*s, rects)
    return segs


def _dot_clear(x: float, y: float, pads: list[Pad]) -> bool:
    for p in pads:
        if (p.x - p.w / 2 - SILK_PAD_GAP - DOT_R < x < p.x + p.w / 2 + SILK_PAD_GAP + DOT_R and
                p.y - p.h / 2 - SILK_PAD_GAP - DOT_R < y < p.y + p.h / 2 + SILK_PAD_GAP + DOT_R):
            return False
    return True


# ---------------------------------------------------------------------------- writer
def write_footprint(fp: CustomFootprint, lib_dir: pathlib.Path, model_dir: pathlib.Path, model_var: str) -> None:
    # a footprint is a top view.  A pin-side ("pad", "bottom") drawing is its mirror image, and pads that
    # are symmetric hide the mistake from the assembler (the EPC2152 of AFE rev 3 to 4.3)
    if fp.pin1 is not None and not fp.top_view:
        raise ValueError(f"{fp.name}: name the top view its pin numbers were taken from (top_view)")
    lines = [
        f'(footprint "{fp.name}"',
        "\t(version 20241229)",
        '\t(generator "pcbnew")',
        '\t(generator_version "10.0")',
        '\t(layer "F.Cu")',
        f'\t(descr "{fp.descr}{(" -- " + fp.datasheet) if fp.datasheet else ""}")',
        f'\t(tags "{fp.name}")',
    ]
    b = fp.body
    ref_y = min(b.y1, min((p.y - p.h / 2 for p in fp.pads), default=b.y1)) - 1.0
    val_y = max(b.y2, max((p.y + p.h / 2 for p in fp.pads), default=b.y2)) + 1.0
    lines += [
        f'\t(property "Reference" "REF**" (at 0 {ref_y:.3f} 0) (layer "F.SilkS") (uuid "{_uuid(fp.name + "ref")}")',
        "\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))\n\t)",
        f'\t(property "Value" "{fp.name}" (at 0 {val_y:.3f} 0) (layer "F.Fab") (uuid "{_uuid(fp.name + "val")}")',
        "\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))\n\t)",
    ]
    attrs = {"smd": "smd", "through_hole": "through_hole", "board_only": "smd board_only exclude_from_pos_files"}[fp.attr]
    if fp.exclude_bom:
        attrs += " exclude_from_bom"
    lines.append(f"\t(attr {attrs})")
    # fab body with chamfered pin-1 corner
    ch = min(1.0, 0.25 * min(b.x2 - b.x1, b.y2 - b.y1))
    if fp.pin1 is not None:
        # chamfer the body corner nearest pin 1
        cx = b.x1 if fp.pin1[0] <= (b.x1 + b.x2) / 2 else b.x2
        cy = b.y1 if fp.pin1[1] <= (b.y1 + b.y2) / 2 else b.y2
        corners = [(b.x1, b.y1), (b.x2, b.y1), (b.x2, b.y2), (b.x1, b.y2)]
        poly = []
        for i, (x, y) in enumerate(corners):
            if (x, y) != (cx, cy):
                poly.append((x, y))
                continue
            for (ox, oy) in (corners[i - 1], corners[(i + 1) % 4]):
                d = math.hypot(ox - x, oy - y)
                poly.append((x + (ox - x) * ch / d, y + (oy - y) * ch / d))
        pts_s = " ".join(f"(xy {x:.3f} {y:.3f})" for x, y in poly)
        lines.append(f'\t(fp_poly (pts {pts_s}) (stroke (width 0.10) (type solid)) (fill no) (layer "F.Fab") (uuid "{_uuid(fp.name + "fab")}"))')
    else:
        lines.append(f'\t(fp_rect (start {b.x1:.3f} {b.y1:.3f}) (end {b.x2:.3f} {b.y2:.3f}) (stroke (width 0.10) (type solid)) (fill no) (layer "F.Fab") (uuid "{_uuid(fp.name + "fab")}"))')
    lines.append(f'\t(fp_text user "${{REFERENCE}}" (at {(b.x1 + b.x2) / 2:.3f} {(b.y1 + b.y2) / 2:.3f} 0) (layer "F.Fab") (uuid "{_uuid(fp.name + "fabref")}")\n\t\t(effects (font (size {min(0.8, 0.3 * (b.y2 - b.y1)):.2f} {min(0.8, 0.3 * (b.y2 - b.y1)):.2f}) (thickness 0.1)))\n\t)')
    # silkscreen outline, clipped around pads; grown slightly so it sits just outside the body
    if fp.attr != "board_only":
        segs = silk_outline(b, fp.pads, grow=0.1) if fp.silk_segs is None else fp.silk_segs
        if fp.silk_clip:
            cx1, cy1, cx2, cy2 = fp.silk_clip
            clipped = []
            for (x1, y1, x2, y2) in segs:
                if abs(y1 - y2) < 1e-9:
                    if cy1 <= y1 <= cy2:
                        a, c = max(min(x1, x2), cx1), min(max(x1, x2), cx2)
                        if c - a > 0.15:
                            clipped.append((a, y1, c, y1))
                else:
                    if cx1 <= x1 <= cx2:
                        a, c = max(min(y1, y2), cy1), min(max(y1, y2), cy2)
                        if c - a > 0.15:
                            clipped.append((x1, a, x1, c))
            segs = clipped
        for i, (x1, y1, x2, y2) in enumerate(segs):
            lines.append(f'\t(fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) (stroke (width {SILK_W}) (type solid)) (layer "F.SilkS") (uuid "{_uuid(fp.name + f"silk{i}")}"))')
    if fp.pin1 is not None:
        dx, dy = fp.pin1
        if not _dot_clear(dx, dy, fp.pads):
            # walk outward from the body until the dot clears every pad
            cx, cy = (b.x1 + b.x2) / 2, (b.y1 + b.y2) / 2
            vx, vy = dx - cx, dy - cy
            n = math.hypot(vx, vy) or 1.0
            for k in range(1, 60):
                tx, ty = dx + vx / n * 0.1 * k, dy + vy / n * 0.1 * k
                if _dot_clear(tx, ty, fp.pads):
                    dx, dy = tx, ty
                    break
        lines.append(f'\t(fp_circle (center {dx:.3f} {dy:.3f}) (end {dx + DOT_R:.3f} {dy:.3f}) (stroke (width 0.1) (type solid)) (fill yes) (layer "F.SilkS") (uuid "{_uuid(fp.name + "dot")}"))')
    # courtyard around body and pads
    xs = [b.x1, b.x2] + [p.x - p.w / 2 for p in fp.pads] + [p.x + p.w / 2 for p in fp.pads]
    ys = [b.y1, b.y2] + [p.y - p.h / 2 for p in fp.pads] + [p.y + p.h / 2 for p in fp.pads]
    for eb in fp.extra_bodies:
        xs += [eb.x1, eb.x2]
        ys += [eb.y1, eb.y2]
    m = fp.courtyard_margin

    def g(v: float, up: bool) -> float:
        return (math.ceil if up else math.floor)(v / 0.05) * 0.05
    lines.append(f'\t(fp_rect (start {g(min(xs) - m, False):.3f} {g(min(ys) - m, False):.3f}) (end {g(max(xs) + m, True):.3f} {g(max(ys) + m, True):.3f}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd") (uuid "{_uuid(fp.name + "crt")}"))')
    for i, p in enumerate(fp.pads):
        if p.drill is None:
            lyr = '"F.Cu" "F.Paste" "F.Mask"' if p.layers == "F" else '"B.Cu" "B.Paste" "B.Mask"'
            kind = "smd"
            drill = ""
        else:
            lyr = '"*.Cu" "*.Mask"'
            kind = "thru_hole"
            drill = f" (drill {p.drill:.3f})"
        shape = p.shape
        rr = f" (roundrect_rratio {p.rratio})" if shape == "roundrect" else ""
        mg = f" (solder_mask_margin {p.margin}) (solder_paste_margin {p.margin})" if p.margin else ""
        lines.append(f'\t(pad "{p.num}" {kind} {shape} (at {p.x:.3f} {p.y:.3f}) (size {p.w:.3f} {p.h:.3f}){drill} (layers {lyr}){rr}{mg} (uuid "{_uuid(fp.name + f"pad{i}")}"))')
    if fp.model:
        lines.append(f'\t(model "{model_var}/{fp.name}.wrl"\n\t\t(offset (xyz 0 0 0))\n\t\t(scale (xyz 1 1 1))\n\t\t(rotate (xyz 0 0 0))\n\t)')
        write_vrml(fp, model_dir / f"{fp.name}.wrl")
    lines.append(")")
    (lib_dir / f"{fp.name}.kicad_mod").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------- gradient turns
def gradient_loop_footprint(name: str, layer: str, lane_y: float, lib_dir: pathlib.Path, *,
                            wire_y: float = 2.40, width: float = 0.50, x_tip: float = -13.0,
                            x_fan: float = 19.0, x_pad: float = 24.0, pad_d: float = 1.4,
                            drill: float = 0.7, chamfer: float = 0.6, mirror: bool = False) -> None:
    """One planar U-turn of the four-wire z-gradient, as a net-tie footprint.

    Footprint origin = RF coil centre, +x toward the board's rear (out of the
    magnet).  Current enters at pad 1 (lane -lane_y), runs tip-ward along
    y = -wire_y, crosses at x_tip and returns rear-ward along y = +wire_y to pad 2
    (lane +lane_y); ``mirror`` reflects the turn across the bore axis (pad 1 at +lane_y),
    which a rotation of the footprint cannot do.  The copper is footprint graphics on ``layer`` so the turn is a
    real component in the schematic and real copper on the board; the pads are
    plated holes that carry the turn to the series connection.
    """
    # the copper stops just inside the pad's lane-side edge, so tracks joining the pad from
    # its far side never touch the turn's (netless) footprint copper
    x_end = x_pad - pad_d / 2 + width / 2 + 0.05
    pts_fwd = [(x_end, -lane_y)]
    if lane_y > wire_y + 1e-6:
        # leave the stacked wire at 45 deg to this layer's own lane
        pts_fwd += [(x_fan + (lane_y - wire_y), -lane_y), (x_fan, -wire_y)]
    pts_fwd += [(x_tip + chamfer, -wire_y), (x_tip, -wire_y + chamfer)]
    pts = pts_fwd + [(x, -y) for (x, y) in reversed(pts_fwd)]
    m = -1.0 if mirror else 1.0
    pts = [(x, m * y) for (x, y) in pts]
    lines = [
        f'(footprint "{name}"', "\t(version 20241229)", '\t(generator "pcbnew")', '\t(generator_version "10.0")',
        '\t(layer "F.Cu")',
        f'\t(descr "Planar z-gradient turn on {layer}: wires at y=+-{wire_y} mm, {width} mm wide, U-turn at x={x_tip} mm; net tie between its two ends")',
        f'\t(property "Reference" "REF**" (at {x_pad + 1.6:.2f} 0 90) (layer "F.Fab") (uuid "{_uuid(name + "ref")}")\n\t\t(effects (font (size 0.6 0.6) (thickness 0.09)))\n\t)',
        f'\t(property "Value" "{name}" (at {x_pad + 2.6:.2f} 0 90) (layer "F.Fab") (uuid "{_uuid(name + "val")}")\n\t\t(effects (font (size 0.6 0.6) (thickness 0.09)))\n\t)',
        "\t(attr through_hole board_only exclude_from_pos_files exclude_from_bom)",
        '\t(net_tie_pad_groups "1,2")',
    ]
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        lines.append(f'\t(fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) (stroke (width {width}) (type solid)) (layer "{layer}") (uuid "{_uuid(name + f"seg{i}")}"))')
    # fab outline of the turn so it shows on assembly drawings
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        lines.append(f'\t(fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) (stroke (width 0.05) (type dash)) (layer "F.Fab") (uuid "{_uuid(name + f"fab{i}")}"))')
    # courtyard only around the two plated ends (the turn itself is copper, not a body)
    for k, y in enumerate((-m * lane_y, m * lane_y)):
        lines.append(f'\t(fp_rect (start {x_pad - 0.65:.2f} {y - 0.65:.2f}) (end {x_pad + 0.65:.2f} {y + 0.65:.2f}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd") (uuid "{_uuid(name + f"crt{k}")}"))')
    for num, y in (("1", -m * lane_y), ("2", m * lane_y)):
        lines.append(f'\t(pad "{num}" thru_hole circle (at {x_pad:.3f} {y:.3f}) (size {pad_d} {pad_d}) (drill {drill}) (layers "*.Cu" "*.Mask") (uuid "{_uuid(name + "pad" + num)}"))')
    lines.append(")")
    (lib_dir / f"{name}.kicad_mod").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------- 3D (VRML 2.0)
def _box(x1, y1, z1, x2, y2, z2, rgb, shin=0.3) -> str:
    # KiCad VRML units: 1 unit = 0.1 inch = 2.54 mm; +y in footprint (down on screen) is -y in 3D
    s = 1 / 2.54
    cx, cy, cz = (x1 + x2) / 2 * s, -(y1 + y2) / 2 * s, (z1 + z2) / 2 * s
    sx, sy, sz = abs(x2 - x1) * s, abs(y2 - y1) * s, abs(z2 - z1) * s
    r, g, b = rgb
    return (f"Transform {{ translation {cx:.5f} {cy:.5f} {cz:.5f} children [ Shape {{ "
            f"appearance Appearance {{ material Material {{ diffuseColor {r} {g} {b} specularColor 0.3 0.3 0.3 shininess {shin} }} }} "
            f"geometry Box {{ size {sx:.5f} {sy:.5f} {sz:.5f} }} }} ] }}\n")


def _cyl(x, y, z1, z2, rad, rgb) -> str:
    s = 1 / 2.54
    r, g, b = rgb
    return (f"Transform {{ translation {x * s:.5f} {-y * s:.5f} {(z1 + z2) / 2 * s:.5f} rotation 1 0 0 1.5708 children [ Shape {{ "
            f"appearance Appearance {{ material Material {{ diffuseColor {r} {g} {b} }} }} "
            f"geometry Cylinder {{ radius {rad * s:.5f} height {(z2 - z1) * s:.5f} }} }} ] }}\n")


METAL = (0.80, 0.80, 0.82)
GOLD = (0.85, 0.70, 0.30)
WHITE = (0.95, 0.95, 0.95)


def write_vrml(fp: CustomFootprint, path: pathlib.Path) -> None:
    parts = ["#VRML V2.0 utf8\n"]
    for bd in ([fp.body] if fp.model_body else []) + fp.extra_bodies:
        parts.append(_box(bd.x1, bd.y1, bd.z0, bd.x2, bd.y2, bd.z0 + bd.height, bd.color))
    for t in fp.terminals:
        parts.append(_box(t.x1, t.y1, t.z1, t.x2, t.y2, t.z2, METAL, 0.6))
    if not fp.terminals:
        for p in fp.pads:
            if p.drill is None:
                parts.append(_box(p.x - p.w * 0.4, p.y - p.h * 0.4, 0.0, p.x + p.w * 0.4, p.y + p.h * 0.4, 0.05, METAL, 0.6))
            else:
                parts.append(_cyl(p.x, p.y, -1.8, 0.4, p.drill * 0.4, METAL))
    if fp.pin1 is not None:
        b = fp.body
        # pin-1 dot on the top face, inset into the pin-1 quadrant
        cx = b.x1 + 0.18 * (b.x2 - b.x1) if fp.pin1[0] <= (b.x1 + b.x2) / 2 else b.x2 - 0.18 * (b.x2 - b.x1)
        cy = b.y1 + 0.18 * (b.y2 - b.y1) if fp.pin1[1] <= (b.y1 + b.y2) / 2 else b.y2 - 0.18 * (b.y2 - b.y1)
        rad = 0.12 * min(b.x2 - b.x1, b.y2 - b.y1)
        top = b.z0 + b.height
        parts.append(_box(cx - rad, cy - rad, top, cx + rad, cy + rad, top + 0.02, WHITE))
    path.write_text("".join(parts), encoding="utf-8")
