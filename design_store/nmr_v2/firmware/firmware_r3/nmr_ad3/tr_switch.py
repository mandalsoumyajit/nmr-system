"""WP2: the probe's T/R switch (ADGS5412) as SPI frames on DigitalOut, and the receiver clamp.

The ADGS5412 (docs/ADGS5412.pdf) powers up in address mode: one frame is CS low, 16 SCLK cycles,
CS high; SDI is captured on SCLK's rising edge (SPI mode 0: SCLK idles low); the first bit is
R/W (0 = write), the next seven the register address, the last eight the data, MSB first.  The
SCLK-count error check is on by default (ERR_CONFIG = 0x06), so a frame must have exactly 16
clocks.  The switches change on CS's rising edge: t_ON 460 / 580 ns (typ / max), t_OFF 185 / 270 ns.

The probe's wiring (generate_kicad_projects.py, probe U1): SW1 = MATCH_P - TX_IN_P, SW2 = MATCH_N -
TX_IN_N, SW3 = MATCH_P - RX_BAL_P, SW4 = MATCH_N - RX_BAL_N, so TX is SW1 + SW2 and RX is SW3 + SW4.
The SDO line goes to a pull-up only: the state cannot be read back (Software scope F1).

``TR_GATE`` (DIO10, through the ISO7740) drives the TS5A3166 clamp on the 50 ohm RX line: high =
clamped.  It is a plain level, no frame.
"""

from __future__ import annotations

import numpy as np

SW_DATA = 0x01
TX = 0x03                   # SW1 + SW2 closed: the transmitter on the match, the receiver off it
RX = 0x0C                   # SW3 + SW4 closed
OPEN = 0x00
T_ON_MAX_S = 580e-9
T_OFF_MAX_S = 270e-9
SCLK_MAX_HZ = 50e6          # t1 = 20 ns min


def frame(data: int, register: int = SW_DATA, write: bool = True) -> int:
    """The 16-bit address-mode word: R/W, 7-bit address, 8-bit data."""
    if not 0 <= register < 0x80 or not 0 <= data < 0x100:
        raise ValueError("register is 7 bits and data 8 bits")
    return ((0 if write else 1) << 15) | (register << 8) | data


def frame_waveform(word: int, half_clock: int = 1, lead: int = 1, lag: int = 1) -> dict[str, np.ndarray]:
    """CS, SCLK and SDI as DigitalOut samples for one frame, MSB first, SPI mode 0.

    Each SCLK half-period is ``half_clock`` samples: SDI changes while SCLK is low and is captured
    on the rising edge.  ``lead`` samples of CS low before the first rising edge, ``lag`` after the
    last one (t4, t7 >= 10 ns; at DigitalOut rates of ~10 MS/s one sample is plenty)."""
    h = half_clock
    n = lead + 32 * h + lag
    cs = np.zeros(n, np.uint8)
    sclk = np.zeros(n, np.uint8)
    sdi = np.zeros(n, np.uint8)
    for i in range(16):
        bit = (word >> (15 - i)) & 1
        s = lead + 2 * h * i
        sdi[s:s + 2 * h] = bit
        sclk[s + h:s + 2 * h] = 1
    return {"cs": cs, "sclk": sclk, "sdi": sdi}


def frame_samples(half_clock: int = 1, lead: int = 1, lag: int = 1) -> int:
    return lead + 32 * half_clock + lag


def decode(cs: np.ndarray, sclk: np.ndarray, sdi: np.ndarray) -> list[tuple[int, int]]:
    """Frames found in sampled lines: (sample index of CS rising edge, 16-bit word).  A frame with a
    clock count other than 16 is returned with word -1 (the switch would reject it)."""
    out = []
    cs = np.asarray(cs).astype(np.int8)
    sclk = np.asarray(sclk).astype(np.int8)
    sdi = np.asarray(sdi).astype(np.int8)
    falls = np.flatnonzero((cs[:-1] == 1) & (cs[1:] == 0)) + 1
    if len(cs) and cs[0] == 0:
        falls = np.concatenate([[0], falls])
    for f in falls:
        rest = np.flatnonzero(cs[f:] == 1)
        if not len(rest):
            break
        r = f + rest[0]
        rises = np.flatnonzero((sclk[f:r - 1] == 0) & (sclk[f + 1:r] == 1)) + f + 1
        if len(rises) != 16:
            out.append((int(r), -1))
            continue
        word = 0
        for k in rises:
            word = (word << 1) | int(sdi[k])
        out.append((int(r), word))
    return out
