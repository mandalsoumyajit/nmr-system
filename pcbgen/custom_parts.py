"""Datasheet land patterns and bodies for the parts KiCad's library does not carry.

Each entry cites its source.  Dimensions in mm, footprint origin at the body
centre unless stated, pin 1 marked.
"""

from __future__ import annotations

import pathlib

from .fpgen import Body, CustomFootprint, Pad, Terminal, write_footprint, METAL

COPPER = (0.80, 0.50, 0.20)
TAN = (0.80, 0.70, 0.55)
BLACK = (0.10, 0.10, 0.10)
GREY = (0.45, 0.45, 0.48)
BLUE = (0.20, 0.35, 0.75)
WHITE = (0.92, 0.92, 0.90)


def coilcraft_2929sq(paddle_half: float) -> CustomFootprint:
    """Coilcraft 2929SQ-331 (docs/1515sq.pdf, Document 720-2): A = 10.29 long, B = 7.49 wide,
    C = 7.24 tall; recommended land pattern D = 9.53 (pad centre spacing), E = 8.26 (pad
    length across the coil), F = 2.29 (pad width along the axis).

    E is wider than the 6.0 mm paddle that fits the bore, so the pads are trimmed to the
    paddle (0.3 mm copper-to-edge): the solder joint is the stripped bottom run of the end
    turn, which the trimmed pad still covers across the coil's inner width."""
    D, F, E = 9.53, 2.29, 8.26
    e = min(E, 2 * (paddle_half - 0.30))
    pads = [Pad("1", -D / 2, 0.0, F, e, "roundrect", rratio=0.1), Pad("2", D / 2, 0.0, F, e, "roundrect", rratio=0.1)]
    body = Body(-10.29 / 2, -7.49 / 2, 10.29 / 2, 7.49 / 2, 7.24, COPPER)
    # the coil is a hollow square solenoid: model it as the four walls of the winding
    w = 0.9
    walls = [
        Body(-10.29 / 2, -7.49 / 2, 10.29 / 2, -7.49 / 2 + w, 7.24, COPPER),
        Body(-10.29 / 2, 7.49 / 2 - w, 10.29 / 2, 7.49 / 2, 7.24, COPPER),
        Body(-10.29 / 2, -7.49 / 2, 10.29 / 2, 7.49 / 2, w, COPPER),
        Body(-10.29 / 2, -7.49 / 2, 10.29 / 2, 7.49 / 2, w, COPPER, z0=7.24 - w),
    ]
    return CustomFootprint(
        "Coilcraft_2929SQ", "Coilcraft 2929SQ square air-core inductor, 10.29 x 7.49 x 7.24 mm, land pattern per Doc 720-2 trimmed to a 6.0 mm paddle",
        pads, body, pin1=None, extra_bodies=walls, model_body=False, datasheet="docs/1515sq.pdf",
        silk_clip=(-6.0, -(paddle_half - 0.25), 6.0, paddle_half - 0.25),
    )


def coilcraft_1515sq() -> CustomFootprint:
    """Coilcraft 1515SQ-47N (docs/1515sq.pdf, Document 720-2): A = 4.06 long (along the axis),
    B = 3.56 wide, C = 3.73 tall; recommended land pattern D = 3.56 (pad centre spacing),
    E = 4.45 (pad length across the coil), F = 1.78 (pad width along the axis)."""
    D, F, E = 3.56, 1.78, 4.45
    pads = [Pad("1", -D / 2, 0.0, F, E, "roundrect", rratio=0.1), Pad("2", D / 2, 0.0, F, E, "roundrect", rratio=0.1)]
    body = Body(-4.06 / 2, -3.56 / 2, 4.06 / 2, 3.56 / 2, 3.73, COPPER)
    w = 0.5
    walls = [
        Body(-4.06 / 2, -3.56 / 2, 4.06 / 2, -3.56 / 2 + w, 3.73, COPPER),
        Body(-4.06 / 2, 3.56 / 2 - w, 4.06 / 2, 3.56 / 2, 3.73, COPPER),
        Body(-4.06 / 2, -3.56 / 2, 4.06 / 2, 3.56 / 2, w, COPPER),
        Body(-4.06 / 2, -3.56 / 2, 4.06 / 2, 3.56 / 2, w, COPPER, z0=3.73 - w),
    ]
    return CustomFootprint(
        "Coilcraft_1515SQ", "Coilcraft 1515SQ square air-core inductor, 4.06 x 3.56 x 3.73 mm, land pattern per Doc 720-2",
        pads, body, pin1=None, extra_bodies=walls, model_body=False, datasheet="docs/1515sq.pdf",
    )


def coilcraft_pwb() -> CustomFootprint:
    """Coilcraft PWB surface-mount wideband RF transformers (Document 591-1, the course's
    'Coilcraft PWB Designer's Kit.pdf'): body 6.77 x 6.48 x 4.45 mm; recommended land
    pattern 1.52 x 1.27 mm pads, 2.54 mm pitch, 7.37 mm outer span.  That leaves 0.3 mm of pad past
    the body, too little for a soldering iron, so the pads run on to a 10.0 mm outer span (1.6 mm
    past the body); their inner ends, and so the primary-to-secondary gap, are Coilcraft's.  Pins 1-2-3 down the
    pin-1 side (primary, 2 = centre tap on type C), 6-5-4 down the other (secondary,
    5 = centre tap on types B and C)."""
    span, hand_span, ph = 7.37, 10.0, 1.27
    inner = span / 2 - 1.52
    pw = hand_span / 2 - inner
    cx = inner + pw / 2
    pin = (span - 1.52) / 2                 # the part's own terminals: where Coilcraft's pads are centred
    pads = []
    for i, n in enumerate(("1", "2", "3")):
        pads.append(Pad(n, -cx, (i - 1) * 2.54, pw, ph))
    for i, n in enumerate(("6", "5", "4")):
        pads.append(Pad(n, cx, (i - 1) * 2.54, pw, ph))
    body = Body(-6.77 / 2, -6.48 / 2, 6.77 / 2, 6.48 / 2, 4.45, WHITE)
    terms = []
    for p in pads:
        sx = 1 if p.x > 0 else -1
        terms.append(Terminal(sx * pin - 0.35, p.y - 0.25, sx * pin + 0.35, p.y + 0.25, 0.0, 0.5))
        terms.append(Terminal(sx * 6.77 / 2 - 0.05, p.y - 0.25, sx * 6.77 / 2 + 0.05, p.y + 0.25, 0.0, 1.0))
    return CustomFootprint("Coilcraft_PWB", "Coilcraft PWB wideband RF transformer, 6.77 x 6.48 x 4.45 mm, land pattern per Doc 591-1 with its pads lengthened outward for hand soldering",
                           pads, body, pin1=(-cx, -2.54 - 1.3), terminals=terms,
                           datasheet="Coilcraft Document 591 (PWB Designer's Kit)",
                           top_view="Document 591-1 (revised 06/02/22), the marked top: pin 1 top left, 2 and 3 below it, "
                                    "6-5-4 down the right; its land pattern is numbered the same way")


# EPC2152 datasheet Rev. 2, Figure 2 (p. 2), "transparent top view": the pins by row, top to bottom,
# each row left to right.  The p. 11 marking puts the die's dot at pin 1's corner, top left, as here.
# NOT the numbers on p. 9: that page is a PAD VIEW (from below), upside down to this one.
EPC2152_TOP_VIEW = (("1", "5", "9"), ("2", "6", "10"), ("3", "7", "11"), ("4", "8", "12"))


def epc2152() -> CustomFootprint:
    """EPC2152 ePower stage, chip-scale 3.85 x 2.59 x 0.52 mm (docs/EPC2152_datasheet.pdf, Rev. 2):
    1 VBOOT, 2 VDD, 3 HSIN, 4 LSIN, 5/9 VIN, 6/7/10/11 SW, 8/12 GND.

    Pin positions: Figure 2 (EPC2152_TOP_VIEW); KiCad's y runs down, so the top row is y < 0.
    Sizes: solder mask openings (p. 9) and stencil openings (p. 10) 0.320 x 0.320 and
    1.250 x 0.320 mm, at x = -1.650, -0.445 and +1.185, rows 0.640 mm apart; copper (p. 10) 0.395 x 0.395 and
    1.325 x 0.395 mm, so the mask defines the pad wherever it lands within 0.0375 mm (How2AppNote 008).
    Silkscreen: corner marks and short dashes, open between them so the flux can leave (How2AppNote 008,
    AN009), and the pin-1 dot outside the die's edge beside pin 1."""
    over = 0.0375
    pads = []
    for y, row in zip((-0.960, -0.320, 0.320, 0.960), EPC2152_TOP_VIEW):
        for num, x, w in zip(row, (-1.650, -0.445, 1.185), (0.320, 1.250, 1.250)):
            pads.append(Pad(num, x, y, w + 2 * over, 0.320 + 2 * over, "roundrect", rratio=0.19, margin=-over))
    X, Y = 3.85 / 2 + 0.15, 2.59 / 2 + 0.15
    silk = []
    for s in (-1, 1):
        silk += [(-X, s * Y, -X + 0.6, s * Y), (-0.3, s * Y, 0.3, s * Y), (X - 0.6, s * Y, X, s * Y)]
        for t in (-1, 1):
            silk.append((t * X, s * Y, t * X, s * (Y - 0.5)))
    body = Body(-3.85 / 2, -2.59 / 2, 3.85 / 2, 2.59 / 2, 0.52, BLACK)
    return CustomFootprint("EPC2152", "EPC2152 80 V 15 A eGaN half-bridge ePower stage, chip-scale 3.85 x 2.59 mm, "
                           "pins per datasheet Rev. 2 Figure 2 (top view), solder mask defined pads per pp. 9-10", pads, body,
                           pin1=(-2.55, -0.96), datasheet="docs/EPC2152_datasheet.pdf", courtyard_margin=0.2,
                           silk_segs=silk, top_view="datasheet Rev. 2, p. 2, Figure 2 (transparent top view)")


def murata_1410460c() -> CustomFootprint:
    """Murata 1400-series radial bobbin inductor 1410460C, 100 uH 6.0 A 33 mOhm (docs/kmp_1400.pdf,
    KMP_1400C_E01 selection guide): a = 26.8 (over the lead flanges), b = 24.4 body diameter,
    c = 18.5 height, d = 1.20 lead diameter, f = 23.8 lead spacing, g = 2.4 recommended hole.
    The centre hole (e = 5.5) takes the non-magnetic mounting screw the datasheet recommends.
    The body is modelled as a stepped cylinder.  (The schematic's earlier 1410475C is not in
    the series; 1410460C is the 100 uH part with the lowest DCR that is not the 32 mm can.)"""
    f, g = 23.8, 2.4
    pads = [Pad("1", -f / 2, 0.0, 3.6, 3.6, "circle", drill=g), Pad("2", f / 2, 0.0, 3.6, 3.6, "circle", drill=g)]
    r = 24.4 / 2
    body = Body(-r, -r, r, r, 18.5, BLACK)
    # a cylinder of radius r from three boxes (a square and two crosses inscribed in the circle)
    cyl = [Body(-r * 0.707, -r * 0.707, r * 0.707, r * 0.707, 18.5, BLACK),
           Body(-r, -r * 0.42, r, r * 0.42, 18.5, BLACK), Body(-r * 0.42, -r, r * 0.42, r, 18.5, BLACK)]
    return CustomFootprint("Murata_1410460C", "Murata 1410460C 100 uH 6.0 A radial bobbin inductor, 24.4 mm dia x 18.5 mm, "
                           "leads 23.8 mm apart, 2.4 mm holes (KMP_1400C)", pads, body, pin1=None,
                           extra_bodies=cyl, model_body=False, attr="through_hole", datasheet="docs/kmp_1400.pdf")


def write_all(lib_dir: pathlib.Path, model_dir: pathlib.Path, model_var: str, paddle_half: float) -> None:
    lib_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for fp in [coilcraft_2929sq(paddle_half), coilcraft_1515sq(), coilcraft_pwb(), epc2152(), murata_1410460c()]:
        write_footprint(fp, lib_dir, model_dir, model_var)
