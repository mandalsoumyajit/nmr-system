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


def coilcraft_pwb() -> CustomFootprint:
    """Coilcraft PWB surface-mount wideband RF transformers (Document 591-1, the course's
    'Coilcraft PWB Designer's Kit.pdf'): body 6.77 x 6.48 x 4.45 mm; recommended land
    pattern 1.52 x 1.27 mm pads, 2.54 mm pitch, 7.37 mm outer span.  Pins 1-2-3 down the
    pin-1 side (primary, 2 = centre tap on type C), 6-5-4 down the other (secondary,
    5 = centre tap on types B and C)."""
    span, pw, ph = 7.37, 1.52, 1.27
    cx = (span - pw) / 2
    pads = []
    for i, n in enumerate(("1", "2", "3")):
        pads.append(Pad(n, -cx, (i - 1) * 2.54, pw, ph))
    for i, n in enumerate(("6", "5", "4")):
        pads.append(Pad(n, cx, (i - 1) * 2.54, pw, ph))
    body = Body(-6.77 / 2, -6.48 / 2, 6.77 / 2, 6.48 / 2, 4.45, WHITE)
    terms = []
    for p in pads:
        sx = 1 if p.x > 0 else -1
        terms.append(Terminal(p.x - 0.35, p.y - 0.25, p.x + 0.35, p.y + 0.25, 0.0, 0.5))
        terms.append(Terminal(sx * 6.77 / 2 - 0.05, p.y - 0.25, sx * 6.77 / 2 + 0.05, p.y + 0.25, 0.0, 1.0))
    return CustomFootprint("Coilcraft_PWB", "Coilcraft PWB wideband RF transformer, 6.77 x 6.48 x 4.45 mm, land pattern per Doc 591-1",
                           pads, body, pin1=(-cx, -2.54 - 1.3), terminals=terms,
                           datasheet="Coilcraft Document 591 (PWB Designer's Kit)")


def write_all(lib_dir: pathlib.Path, model_dir: pathlib.Path, model_var: str, paddle_half: float) -> None:
    lib_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for fp in [coilcraft_2929sq(paddle_half), coilcraft_pwb()]:
        write_footprint(fp, lib_dir, model_dir, model_var)
