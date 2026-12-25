"""The v1.5 probe boards: v1's two boards with a longer, wider paddle, a target-field gradient, and brass spacers.

What changes from v1 (docs/Magnet_v1_5_Eight_Bar_Nylon.md):
* LONGER.  The magnet's open face moves from 12.7 mm to 28.7 mm from the coil (magnet_holder/geometry_v15.py), so
  everything behind the paddle moves back by SHIFT.
* WIDER, 8.8 mm for 5.2, which the new holder's squared bore takes.
* THE GRADIENT is one winding on each board (gradients/winding_v15.py) in place of three turns.
* THE LINK between the boards is two brass M2.5 spacers instead of a 2 x 2 header.  They set the gap, which the coil
  fixes at 7.30 mm and which no header-and-socket pair in hand fits (v1's stood 11.05 mm), and their screws and ring
  pads carry the gradient's current.  A third, on the RF side, carries nothing.  Undo three screws and the boards part.

The coil, C1 and every part, pour and route of the RF half keep v1's places relative to each other.  So the layout is
not written again.  v1's own (pcbgen/probe_boards.py) runs, in v1's coordinates, on ``LongLayout``, which cuts the
board across the paddle at x = SEAM (between C1 and the magnet's face, where only the coil pair and the gradient's
leads cross, all parallel to the bore) and moves the two halves SHIFT apart.

The boards are separate projects (generate_kicad_v15.py): v1's files are not touched.
"""

from __future__ import annotations

import pathlib

import pcbnew

from magnet_holder import geometry_v15 as mh
from pcbgen import board as B
from pcbgen import layout as v1_layout
from pcbgen import probe_boards as pb

SHIFT = 15.0                    # 12.7 for the longer bars (25.4 against 12.7), the rest for the holder's cover
SEAM = 12.0                     # v1's x of the cut: behind C1's courtyard, in front of the magnet's face
ORIGIN = 100.0                  # the coil's centre stays at (100, 100) on the sheet, as v1's
REV, DATE = "1.0", "2026-12-25"
FP_LIB = "NMR_v15_Custom"
FP_DIR = pathlib.Path(__file__).resolve().parent / "kicad" / "libraries" / f"{FP_LIB}.pretty"
X_FACE = mh.Z_FACE - SHIFT      # the magnet's outer face (its cover), in v1's coordinates

PADDLE_HALF = mh.PADDLE_HALF
X_TAB = 43.0                    # the aux board's tab ends here (v1's coordinates; v1: 41)
# the spacers, v1's coordinates, main board's side: the two that carry current, and the third
SPACERS = {"P": (32.3, -12.6), "N": (38.9, -12.6)}
SPACER_FREE = (27.5, 8.7)
SPACER_FP = "MountingHole:MountingHole_2.7mm_M2.5"

# the paddle's full width must end outside the magnet: v1 left 4.8 mm from the holder's face to the flare
assert pb.X_FLARE - X_FACE > 4.0


def front(x: float) -> float:
    """v1's x -> the frame whose origin is SHIFT behind the coil: the part in the bore stays with the coil."""
    return x - SHIFT if x < SEAM else x


def back(x: float) -> float:
    return x + SHIFT if x < SEAM - SHIFT / 2 else x


class LongLayout(v1_layout.Layout):
    """v1's Layout, whose origin is (ORIGIN + SHIFT) for everything behind SEAM and ORIGIN for the rest."""

    def __init__(self, name, insts, outline, **kw):
        super().__init__(name, insts, [(front(x), y) for x, y in outline], origin=(ORIGIN + SHIFT, ORIGIN), **kw)

    def g(self, x, y):
        return super().g(front(x), y)

    def pad_xy(self, ref, num):
        x, y = super().pad_xy(ref, num)
        return back(x), y

    def _centre(self, ref):
        x, y = super()._centre(ref)
        return back(x), y

    def courtyard(self, ref):
        x0, y0, x1, y1 = super().courtyard(ref)
        return back(x0), y0, back(x1), y1


    # ---- v1's calls for parts that are different here
    def place(self, ref, x, y, rot=0.0, **kw):
        if ref in ("L_GBOT_L2", "L_GTOP_L2"):
            return super().place(ref[:-2] + "W", x, y, rot, **kw)
        if ref.startswith(("L_GBOT_L", "L_GTOP_L")):
            return None
        if ref in ("J_AUX_BOT", "J_AUX_TOP"):
            s = 1.0 if ref == "J_AUX_BOT" else -1.0
            for k, (sx, sy) in SPACERS.items():
                super().place(f"H_{k}", sx, s * sy, 0)
            return self._free_spacer(s)
        return super().place(ref, x, y, rot, **kw)

    def _free_spacer(self, s):
        fp = _load_fp(SPACER_FP)
        self.board.Add(fp)
        fp.SetReference("HS1")
        X, Y = self.g(SPACER_FREE[0], s * SPACER_FREE[1])
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(X), pcbnew.FromMM(Y)))
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY)
        fp.Reference().SetVisible(False)
        return fp

    def label_pins(self, ref, labels, **kw):
        if ref in ("J_AUX_BOT", "J_AUX_TOP"):
            for k, s in (("P", "G+"), ("N", "G-")):
                self.label_part(f"H_{k}", s)
            return None
        return super().label_pins(ref, labels, **kw)


def aux_outline():
    """The aux board in its own top view: the paddle, a block over the leads, and the tab with the two spacers, which
    lies over the main board's gradient half once the board is turned over."""
    w, yb, xe = 12.6, 17.2, pb.X_AUX_END
    xf, xb = (pb.X_FLARE + (v - PADDLE_HALF) for v in (w, yb))      # both flares run along the main board's
    return [(pb.X_TIP, -PADDLE_HALF), (pb.X_FLARE, -PADDLE_HALF), (xf, -w), (xe, -w), (xe, 3.0), (X_TAB, 3.0),
            (X_TAB, yb), (xb, yb), (pb.X_FLARE, PADDLE_HALF), (pb.X_TIP, PADDLE_HALF)]


def leads(L, prefix: str, main: bool) -> None:
    """In place of v1's links between turns: the winding's first lead to FB1, drawn; the router does the others."""
    if main:
        (ax, ay), (fx, fy) = L.pad_xy("L_GBOT_W", "1"), L.pad_xy("FB1", "2")
        L.draw("GBOT_L2_IN", "B.Cu", [(ax, ay), (fx - abs(fy - ay), ay), (fx, fy)], 1.2)


def _labels(L, main: bool) -> None:
    """v1's board labels, with this board's name and the magnet's face where the v1.5 cover's is."""
    silk, lid = ("F.SilkS", pcbnew.F_SilkS) if main else ("B.SilkS", pcbnew.B_SilkS)
    L.line([(X_FACE, -1.9), (X_FACE, 1.9)], layer=lid)
    L.text("<- INTO BORE", X_FACE + 3.3, -1.25, 0.6, layer=silk, reach=1.0)
    L.text("MAGNET FACE", X_FACE + 3.3, 1.25, 0.6, layer=silk, reach=1.0)
    if main:
        L.text("NMR PROBE v1.5 - MAIN", 70.0, -9.6, 1.0, bold=True)
        L.text(f"for the 2 in, 8-bar magnet  rev {REV}", 70.0, -7.6, 0.8)
    else:
        L.text("PROBE v1.5 AUX", 24.0, 6.0, 0.8, layer=silk, bold=True)
        L.text("top, mount flipped", 24.0, 4.6, 0.6, layer=silk)
        L.text(f"rev {REV}", 24.0, 3.4, 0.6, layer=silk)


_load_fp = B.load_fp


def _load(libname: str) -> pcbnew.FOOTPRINT:
    lib, name = libname.split(":", 1)
    if lib != FP_LIB:
        return _load_fp(libname)
    fp = pcbnew.FootprintLoad(str(FP_DIR), name)
    if fp is None:
        raise FileNotFoundError(f"footprint {libname} not found in {FP_DIR}")
    fp.SetFPIDAsString(libname)
    return fp


def install() -> None:
    """Point v1's layout code at the longer board, in this process only."""
    B.load_fp = _load
    v1_layout.Layout = LongLayout
    pb._common_labels = _labels
    pb.PADDLE_HALF = PADDLE_HALF
    x = pb.X_FLARE + 18.0 - PADDLE_HALF                             # the 45 degree flare to the board's 36 mm width
    pb.MAIN_OUTLINE = [(pb.X_TIP, -PADDLE_HALF), (pb.X_FLARE, -PADDLE_HALF), (x, -18.0), (82.0, -18.0),
                       (82.0, 18.0), (x, 18.0), (pb.X_FLARE, PADDLE_HALF), (pb.X_TIP, PADDLE_HALF)]
    pb.aux_outline = aux_outline
    pb.gradient_crossovers = leads
