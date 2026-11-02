"""Layouts of the nmr_v2 probe boards: main and aux (board 1, below and above the coil) and the Gx,
Gy boards (2x, 2y).  Called by generate_kicad_v2.py with each project's schematic instances.

Frames: each board in its own top view, X along the bore toward the probe base (z), Y = -x on the
boards below the coil and +x on the aux board above it (mounted turned over); the coil centre is the
origin.  The windings are the element footprints of gradients/stack_copper.py, placed at the origin
unturned: their copper is already in this frame.

The leads and the links between elements are separate nets the router joins (pcbgen/router.py);
everything a winding draws is an obstacle to them.  The router's own reading of a net-tie footprint
gives a segment the net of the pad it touches and the rest pad 1's, which for a winding would let
a lead run over the turns it is in series with, so here every segment that does not touch a pad is
re-stamped as a plain obstacle (Layout below).
"""

from __future__ import annotations

import json
import pathlib
import subprocess

import pcbnew

from pcbgen import board as B
from pcbgen.layout import LAYER_IDX, Layout
from pcbgen.router import LAYERS, NetClass, Shape

ROOT = pathlib.Path(__file__).resolve().parent
FP_LIB = "NMR_v2_Custom"
FP_DIR = ROOT / "kicad" / "libraries" / f"{FP_LIB}.pretty"
COPPER = json.loads((ROOT / "results" / "gradient_copper.json").read_text(encoding="ascii"))
PINS = {k: [tuple(p) for p in v] for k, v in COPPER["pins"].items()}

X_TIP, HALF = -24.5, 8.70        # every board's paddle: |Y| <= 8.70 (the EDM slot) from the tip
GRAD_X1 = 40.0                    # boards 2x, 2y end 0.95 mm past the Gy pins' pads
X_FLARE = 29.0                    # main: the paddle ends 0.5 mm past the holder's near face (z = 28.5)
HOLE_KEEP = 0.25 - 0.127 + 0.03   # a hole's 0.25 clearance less the class's own, and a margin
# Option C (docs/Gradient_Set_3D.md): the stack is one bonded block, bolted at its near end through
# every board and the near-end flange's spacer between main and aux.  Two M2 holes, the same point
# in space on all four boards (symmetric in Y, so the turned-over aux and its main agree); none
# inside the magnet.
FLANGE_HOLES = [(30.0, 6.5), (30.0, -6.5)]       # their courtyards clear the Gx pins' (PINS, X = 34.4)
# stacking headers (2x2, one per gradient) under the aux board: centres at (X_STK[c], -Y_STK) on main,
# (X_STK[c], +Y_STK) on the aux; their pin rows are the Gx/Gy pins' rows.  Courtyards abut: the first
# clears the Gy pins' (X = 38.2), and they are 6.2 mm apart
X_STK = {"Z": 43.2, "X": 49.4, "Y": 55.6}
Y_STK = 5.6
X_AUX_END = 58.6                  # the aux board ends 0.9 mm past the last header's pads
DX = X_AUX_END - 31.0             # v1's RF block (pcbgen/probe_boards.py) moved back as far as the aux grew
Y_RF_EDGE, Y_GRAD_EDGE, X_END = 18.0, -25.0, 122.0

_load_fp = B.load_fp


def _load_v2(libname: str) -> pcbnew.FOOTPRINT:
    """v1's loader knows NMR_Custom and KiCad's libraries; the windings are in NMR_v2_Custom."""
    lib, name = libname.split(":", 1)
    if lib != FP_LIB:
        return _load_fp(libname)
    fp = pcbnew.FootprintLoad(str(FP_DIR), name)
    if fp is None:
        raise FileNotFoundError(f"footprint {libname} not found in {FP_DIR}")
    fp.SetFPIDAsString(libname)
    return fp


B.load_fp = _load_v2


class V2Layout(Layout):
    def start_router(self, *a, **kw):
        R = super().start_router(*a, **kw)
        for fp in self.board.GetFootprints():
            for p in fp.Pads():
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:      # a bare hole: hole clearance 0.25
                    c, r = p.GetPosition(), pcbnew.ToMM(p.GetDrillSize().x) / 2 + HOLE_KEEP
                    for li in range(len(LAYERS)):
                        R.stamp(Shape("circle", (pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), r), li), -1)
            if not fp.GetFPIDAsString().startswith(FP_LIB + ":"):
                continue
            pads = [p.GetPosition() for p in fp.Pads()]
            for gi in fp.GraphicalItems():
                lid = gi.GetLayer()
                if lid not in LAYERS or gi.GetClass() != "PCB_SHAPE" or gi.GetShape() != pcbnew.SHAPE_T_SEGMENT:
                    continue
                s, e = gi.GetStart(), gi.GetEnd()
                if any((abs(c.x - q.x) < 1000 and abs(c.y - q.y) < 1000) for c in pads for q in (s, e)):
                    continue
                R.stamp(Shape("seg", (pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y),
                                      pcbnew.ToMM(gi.GetWidth())), LAYERS.index(lid)), -1)
        return R


# leads and links: 10 mil, the windings' 5 mil clearance; F.Cu-only and B.Cu-only variants so a lead
# and its return can be laid one over the other
WIND_CLASSES = {
    "wind": NetClass("wind", 0.25, 0.127, via_dia=0.6, via_drill=0.3, layers=(0, 3)),
    "wind_f": NetClass("wind_f", 0.25, 0.127, via_dia=0.6, via_drill=0.3, layers=(0,)),
    "wind_b": NetClass("wind_b", 0.25, 0.127, via_dia=0.6, via_drill=0.3, layers=(3,)),
    # Gz's radial links (B.Cu), each held to a lane beside the link that carries the current back
    "lane_hi": NetClass("lane_hi", 0.25, 0.127, via_dia=0.6, via_drill=0.3, layers=(3,)),
    "lane_lo": NetClass("lane_lo", 0.25, 0.127, via_dia=0.6, via_drill=0.3, layers=(3,)),
}

# Current the layout adds must not add field (gradients/check_layout_field.py measures it).  A lead
# and its return run as a pair along a corridor, one over the other on boards 2x, 2y; beside each
# other on board 1, where Gz's four links from the lobes' outer ends to the rings at the centre run
# two inward and two outward.  Free to route, a Gy pair parted to Y = +2.6 and -2.75 past the lobes
# (6.3 % against 4.5 %), and the Gz links took Gz from 5.2 % to 10.3 %.
LEAD_CORRIDOR = {"X": (24.5, 32.5), "Y": (13.5, 36.0)}      # boards 2x, 2y: X range, |Y| <= 0.3 (past the terminals)
GZ_LANES = (3.5, 16.5)                                     # |X| range; lane_hi at Y 0.2..0.5, lane_lo mirrored


def lead_corridor(L: Layout, ch: str) -> None:
    xa, xb = LEAD_CORRIDOR[ch]
    for cls, layer in (("wind_f", "F.Cu"), ("wind_b", "B.Cu")):
        L.keepout_class(cls, layer, [(xa, 0.3), (xb, 0.3), (xb, HALF + 1), (xa, HALF + 1)])
        L.keepout_class(cls, layer, [(xa, -HALF - 1), (xb, -HALF - 1), (xb, -0.3), (xa, -0.3)])


def gz_lanes(L: Layout) -> None:
    a, b = GZ_LANES
    for x0, x1 in ((a, b), (-b, -a)):
        L.keepout_class("lane_hi", "B.Cu", [(x0, -HALF - 1), (x1, -HALF - 1), (x1, 0.2), (x0, 0.2)])
        L.keepout_class("lane_hi", "B.Cu", [(x0, 0.5), (x1, 0.5), (x1, HALF + 1), (x0, HALF + 1)])
        L.keepout_class("lane_lo", "B.Cu", [(x0, HALF + 1), (x1, HALF + 1), (x1, -0.2), (x0, -0.2)])
        L.keepout_class("lane_lo", "B.Cu", [(x0, -0.5), (x1, -0.5), (x1, -HALF - 1), (x0, -HALF - 1)])


def gz_link_jobs(prefix: str, n: int) -> list[tuple[str, str]]:
    """Gz's links in series order; the four radial ones (lobe to ring and back: N1, N5 on the +Y side,
    N7, N11 on the -Y side, as stack_copper orders the elements by angle) in their lanes."""
    lane = {1: "lane_hi", 5: "lane_hi", 7: "lane_lo", 11: "lane_lo"}
    assert n == 12, "the lanes are for stack_copper's 4 lobe pairs and 8 rings"
    return [(f"{prefix}_N{k}", lane.get(k, "wind_b")) for k in range(1, n)]


def place_elements(L: Layout, prefix: str) -> list[str]:
    refs = sorted(r for r in L.insts if r.startswith(f"L_{prefix}_E"))
    for r in refs:
        L.place(r, 0.0, 0.0, 0)
    return refs


def place_pins(L: Layout, ref: str, at: list[tuple[float, float]]) -> None:
    """A 1x2 header with pin 1 at at[0] and pin 2 at at[1] (the stack's pins, PINS)."""
    (x1, y1), (x2, y2) = at
    assert abs(x1 - x2) < 1e-6 and abs(abs(y1 - y2) - 2.54) < 1e-6
    L.place(ref, x1, y1, 180 if y2 < y1 else 0)
    for pn, (x, y) in zip("12", at):
        px, py = L.pad_xy(ref, pn)
        assert abs(px - x) < 1e-3 and abs(py - y) < 1e-3, (ref, pn, px, py, x, y)


def flange_holes(L: Layout) -> None:
    """The near-end bolts (FLANGE_HOLES): plain M2 holes, board-only (mechanical, in no schematic)."""
    for k, (x, y) in enumerate(FLANGE_HOLES, start=1):
        fp = B.load_fp("MountingHole:MountingHole_2.2mm_M2")
        L.board.Add(fp)
        fp.SetReference(f"HF{k}")
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x + L.ox), pcbnew.FromMM(y + L.oy)))
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY)
        fp.Reference().SetVisible(False)


def v2_clearances() -> dict[str, float]:
    import generate_kicad_v2 as v2
    by_name = {nc["name"]: nc["clearance"] for nc in v2.NETCLASSES}
    return {p: by_name[cls] for cls, pats in v2._PATTERNS for p in pats}


# ============================================================================ boards 2x, 2y
def build_grad(pcb_path: pathlib.Path, proj: str, insts: list[dict], short_map: dict[str, str], ch: str) -> pathlib.Path:
    c = ch.lower()
    outline = [(X_TIP, -HALF), (GRAD_X1, -HALF), (GRAD_X1, HALF), (X_TIP, HALF)]
    L = V2Layout(proj, insts, outline, thickness=0.2, fillet=0.5, short_map=short_map)
    L.board.SetCopperLayerCount(2)
    place_elements(L, f"G{ch}")
    place_pins(L, f"J_G{ch}", PINS[f"g{c}"])
    flange_holes(L)
    L.check_all_placed()
    L.start_router(WIND_CLASSES, grid=0.05, net_clearance={"G*": 0.127})
    lead_corridor(L, ch)
    # the lead in on F.Cu and the lead out on B.Cu, one over the other where they can be: the pair
    # then encloses no area of its own
    n = len(COPPER["boards"][f"g{c}"]["elements"])
    jobs = [(f"G{ch}_IN", "wind_f"), (f"G{ch}_OUT", "wind_b")] + [(f"G{ch}_N{k}", "wind") for k in range(1, n)]
    L.route_all(jobs)
    L.text(f"NMR v2 G{c}", 27.5, 2.6, 1.0, bold=True, reach=2.0)
    L.text(f"2{c} rev 2.0", 27.5, -2.4, 0.8, reach=4.0)
    return save(L, pcb_path)


def save(L: Layout, pcb_path: pathlib.Path) -> pathlib.Path:
    L.tidy_silk(fab_refs={r for r in L.fps if r.startswith("L_")})
    L.prune_dangling()
    L.fill_and_save(pcb_path)
    for line in L.report:
        print("   ", line)
    return pcb_path


# ============================================================================ board 1: aux and main
def v2_classes() -> dict[str, NetClass]:
    from pcbgen.probe_boards import PROBE_CLASSES
    return {**PROBE_CLASSES, **WIND_CLASSES,
            # a winding's lead from its bead or header: as wide as the pins 0.7 mm apart allow
            "lead": NetClass("lead", 0.50, 0.15, via_dia=0.8, via_drill=0.4, layers=(1, 2, 3), via_cost=4.0),
            # the same into the stacking headers, at the GRAD class's clearance those nets carry
            # (these two may also use F.Cu short of the base's ground pour, X_POUR: the stacked Gz lead
            # pair leaves only In2 free under the headers otherwise)
            "lead_g": NetClass("lead_g", 0.50, 0.35, via_dia=0.8, via_drill=0.4, layers=(0, 1, 2, 3), via_cost=4.0),
            "htr": NetClass("htr", 0.40, 0.20, via_dia=0.6, via_drill=0.3, layers=(0, 1, 2, 3), via_cost=4.0)}


GRAD_CLASSES = ("grad", "lead", "lead_g", "htr", "wind", "wind_b", "wind_f", "lane_hi", "lane_lo")
RF_CLASSES = ("sig", "rf", "rf_top", "rf_hv", "stub", "stitch")


def place_stack(L: Layout, main: bool) -> None:
    """The 2x2 stacking headers: pin 1 at (X - 1.27, -Y_STK - 1.27) on main and (X - 1.27, Y_STK - 1.27)
    on the aux, so main's pins 1, 2 (to the aux) meet the aux's 3, 4 (its winding's lead in)."""
    for ch, xs in X_STK.items():
        L.place(f"J_STK{ch}_{'BOT' if main else 'TOP'}", xs - 1.27, (-Y_STK if main else Y_STK) - 1.27, 0)


def build_aux(pcb_path: pathlib.Path, proj: str, insts: list[dict], short_map: dict[str, str]) -> pathlib.Path:
    outline = [(X_TIP, -HALF), (X_AUX_END, -HALF), (X_AUX_END, HALF), (X_TIP, HALF)]
    L = V2Layout(proj, insts, outline, thickness=0.6, fillet=1.0, short_map=short_map)
    place_elements(L, "GZT")
    place_stack(L, main=False)
    place_pins(L, "J_GX_TOP", PINS["gx"])
    place_pins(L, "J_GY_TOP", PINS["gy"])
    flange_holes(L)
    L.check_all_placed()
    L.start_router(v2_classes(), grid=0.05, net_clearance=v2_clearances())
    gz_lanes(L)
    n = len(COPPER["boards"]["aux"]["elements"])
    L.route_all(gz_link_jobs("GZT", n) + [("GZT_IN", "lead"), ("GZT_OUT", "lead")]
                # (a 1.2 mm track cannot reach the headers' outer row between their pads: 0.5 mm, wider
                # than the windings' own 0.2 mm)
                + [(f"G{c}T_{d}", "lead") for c in "XY" for d in ("IN", "OUT")])
    # mounted turned over: its back is the side that can be read
    L.text("NMR v2 PROBE - AUX", 41.0, -2.2, 1.0, layer="B.SilkS", bold=True, reach=2.0)
    L.text("above the coil, mount turned over  rev 2.0", 41.0, -0.6, 0.8, layer="B.SilkS", reach=2.0)
    return save(L, pcb_path)


def main_outline() -> list[tuple[float, float]]:
    """The paddle, then 45-degree flares to the base: wider on the gradient side (-Y), which carries
    three channels and the thermostat's pass-throughs."""
    return [(X_TIP, -HALF), (X_FLARE, -HALF), (X_FLARE + (-Y_GRAD_EDGE - HALF), Y_GRAD_EDGE), (X_END, Y_GRAD_EDGE),
            (X_END, Y_RF_EDGE), (X_FLARE + (Y_RF_EDGE - HALF), Y_RF_EDGE), (X_FLARE, HALF), (X_TIP, HALF)]


# the gradient half: per channel a terminal on the -Y edge and its four beads on the back above it,
# FB1/FB2 (the drive pair) next to the terminal, FB3/FB4 (to and from the aux) toward the headers;
# every bead beyond 45 mm from the coil (Minimal_RF_Frontend_Analysis.md section 8.3)
CH_XC = {"Z": 63.0, "X": 74.4, "Y": 85.8, "H": 97.2, "N": 108.6}   # 11.4 apart: the terminals' courtyards are 11.17 wide
Y_TERM = Y_GRAD_EDGE + 0.7 + 10.81 / 2          # the terminal's courtyard centre, 0.7 mm in from the edge
Y_FB_NEAR, Y_FB_FAR = -13.0, -6.5               # bead rows (rotated 90 deg: 6 mm courtyards along Y)
BEAD_DX = 2.3


def coil_pair_v2(L: Layout) -> None:
    """v1's coil pair (pcbgen/probe_boards.coil_pair), but the coil's tip lead cannot cross under
    pad 2 on an inner layer: Gz's copper fills In1 and In2 under the coil and leaves no room for a
    via.  It goes round pad 2 on F.Cu instead, 3.75 mm off the centre line (0.9 mm from pad 2 and
    0.66 mm from the nearest ring's via, past the coil's 0.6), and comes down onto C1 at 45 degrees."""
    w = 0.5
    (p1x, p1y), (n1x, n1y) = L.pad_xy("L1", "1"), L.pad_xy("L1", "2")
    (cpx, cpy), (cnx, cny) = L.pad_xy("C1", "1"), L.pad_xy("C1", "2")
    (tpx, tpy), (tnx, tny) = L.pad_xy("C_TRIM", "1"), L.pad_xy("C_TRIM", "2")
    (mpx, mpy), (mnx, mny) = L.pad_xy("C2A", "1"), L.pad_xy("C2B", "1")
    side = 1.0 if cpy > cny else -1.0
    assert (tpy - tny) * side > 0 and (mpy - mny) * side > 0, "COIL_P must be on one side at C1, C_TRIM and C2"
    assert p1x < n1x, "pad 1 is the coil's tip end"
    yd = 3.75 * side
    xd = cpx - abs(yd - cpy)
    L.draw("COIL_P", "F.Cu", [(p1x, p1y), (p1x, yd), (xd, yd), (cpx, cpy)], w)
    L.draw("COIL_N", "F.Cu", [(n1x, n1y), (n1x, cny), (cnx, cny)], w)
    xp, xn = tpx - abs(cpy - tpy), tnx - abs(cny - tny)
    L.draw("COIL_P", "F.Cu", [(cpx, cpy), (xp, cpy), (tpx, tpy)], w)
    L.draw("COIL_N", "F.Cu", [(cnx, cny), (xn, cny), (tnx, tny)], w)
    L.draw("COIL_P", "F.Cu", [(tpx, tpy), (tpx + abs(mpy - tpy), mpy), (mpx, mpy)], w)
    L.draw("COIL_N", "F.Cu", [(tnx, tny), (tnx + abs(mny - tny), mny), (mnx, mny)], w)


def build_main(pcb_path: pathlib.Path, proj: str, insts: list[dict], short_map: dict[str, str]) -> pathlib.Path:
    L = V2Layout(proj, insts, main_outline(), thickness=0.6, fillet=1.0, short_map=short_map)

    # --- in the magnet: coil, tank capacitor, Gz below it ------------------------------------
    L.place("L1", 0.0, 0.0, 0)
    L.place("C1", 9.0, 0.0, 90)
    place_elements(L, "GZB")
    # --- under the aux, outside the magnet: the Gx/Gy pins and the stacking headers ----------
    place_pins(L, "J_GX_BOT", PINS["gx"])
    place_pins(L, "J_GY_BOT", PINS["gy"])
    place_stack(L, main=True)
    flange_holes(L)

    # --- v1's RF block, moved back by DX (pcbgen/probe_boards.build_main) --------------------
    L.place("C_TRIM", 34.0 + DX, 6.0, 90, center=True)
    L.place("C2A", 38.0 + DX, 8.6, 0, center=True)
    L.place("C2B", 38.0 + DX, 3.4, 0, center=True)
    L.place("T_RX", 47.5 + DX, 4.6, 180, center=True)
    ux, uy = 59.0 + DX, 6.0
    L.place("U1", ux, uy, 270)
    for ref, (dx, dy, r) in {"C3": (-3.6, 3.3, 180), "C6": (-3.6, 5.6, 180), "C4": (3.6, 1.4, 270), "C7": (6.2, 1.4, 270),
                             "C5": (-3.6, -3.3, 180), "C8": (-3.6, -5.6, 180)}.items():
        L.place(ref, ux + dx, uy + dy, r, bottom=True, center=True)
    L.place("R_SDO", ux + 4.5, uy + 4.0, 90, center=True)
    L.place("U_CLAMP", 59.5 + DX, 15.5, 0, center=True)
    L.place("C_CLAMP_DEC", 59.5 + DX, 12.3, 0, center=True)
    L.place("R_BLEED_P", 36.0 + DX, 10.4, 0, bottom=True, center=True)
    L.place("R_BLEED_N", 38.0 + DX, 1.6, 0, bottom=True, center=True)
    L.place("J_TX_P", 41.5 + DX, 13.9, 0)
    L.place("J_TX_N", 50.0 + DX, 13.9, 0)
    L.place("J_RX", 69.5 + DX, 13.9, 0)
    L.place("J_AFE_CTRL", 72.0 + DX, 2.2, 270, center=True)
    # base holes: slots along the bore, so the flange alone locates the block along it (Option C)
    # (H1 clear of the TX+ SMA's courtyard and inside the In1 plane, 0.5 mm in from its edge)
    for h, (x, y) in {"H1": (61.0, 14.8), "H2": (X_END - 4.0, 14.8), "H3": (53.0, Y_GRAD_EDGE + 3.5),
                      "H4": (X_END - 4.0, Y_GRAD_EDGE + 3.0)}.items():
        L.place(h, x, y, 0)

    # --- the gradient half ------------------------------------------------------------------
    for ch in "ZXY":
        xc = CH_XC[ch]
        L.place(f"J_G{ch}_IN", xc, Y_TERM, 180, center=True)       # wire entry faces the edge
        # turned 180 deg the terminal has pin 1 (DRV_P) on the +X side: FB1 there, FB3 above it
        L.place(f"FB_{ch}1", xc + BEAD_DX, Y_FB_NEAR, 90, bottom=True, center=True)
        L.place(f"FB_{ch}2", xc - BEAD_DX, Y_FB_NEAR, 90, bottom=True, center=True)
        L.place(f"FB_{ch}3", xc + BEAD_DX, Y_FB_FAR, 90, bottom=True, center=True)
        L.place(f"FB_{ch}4", xc - BEAD_DX, Y_FB_FAR, 90, bottom=True, center=True)
    for term, beads, xc in (("J_HTR_IN", ("FB_H1", "FB_H2"), CH_XC["H"]), ("J_NTC_OUT", ("FB_N1", "FB_N2"), CH_XC["N"])):
        L.place(term, xc, Y_TERM, 180, center=True)
        L.place(beads[0], xc + BEAD_DX, Y_FB_NEAR, 90, bottom=True, center=True)
        L.place(beads[1], xc - BEAD_DX, Y_FB_NEAR, 90, bottom=True, center=True)
    # the films' and the NTC's wires land on the flare, beside the holder and clear of the aux
    # (in a row, pin 2 toward the edge: their courtyards are 3.6 mm square plus the pitch)
    for k, ref in enumerate(("J_HTR_A", "J_HTR_B", "J_NTC")):
        L.place(ref, 40.0 + 3.7 * k, -11.5, 180)
    L.check_all_placed()
    return finish_main(L, pcb_path)


def finish_main(L: Layout, pcb_path: pathlib.Path) -> pathlib.Path:
    x0 = X_AUX_END + 0.6
    xe = X_END - 0.6
    rf = [(x0, -2.6), (81.4 + DX, -2.6), (81.4 + DX, 17.4), (x0, 17.4)]
    paddle = [(X_TIP - 1, -HALF - 1), (X_FLARE, -HALF - 1), (X_FLARE, HALF + 1), (X_TIP - 1, HALF + 1)]
    h3_pour = [(49.4, Y_GRAD_EDGE - 1), (x0, Y_GRAD_EDGE - 1), (x0, Y_GRAD_EDGE + 7.6), (49.4, Y_GRAD_EDGE + 7.6)]

    def keepouts():
        for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
            L.keepout_classes(RF_CLASSES + ("grad", "htr"), layer, paddle)     # the paddle: Gz, its leads, the coil pair
            # the gradient and the thermostat stay out of the RF half, and RF out of the gradient half
            L.keepout_classes(GRAD_CLASSES + ("htr",), layer, [(X_FLARE, -3.4), (X_END + 1, -3.4), (X_END + 1, 19.0), (X_FLARE, 19.0)])
            L.keepout_classes(("sig", "rf", "rf_hv", "rf_top"), layer, [(x0 - 0.4, Y_GRAD_EDGE - 1), (X_END + 1, Y_GRAD_EDGE - 1),
                                                                       (X_END + 1, -4.6), (x0 - 0.4, -4.6)])
        L.keepout("In1.Cu", rf, vias_ok=True)
        L.keepout("In2.Cu", rf, vias_ok=True)
        L.keepout_classes(("sig", "rf", "rf_hv"), "B.Cu", [(65.0 + DX, -2.8), (78.4 + DX, -2.8), (78.4 + DX, 0.0), (65.0 + DX, 0.0)])
        L.keepout_classes(("lead_g", "htr"), "F.Cu", [(x0 - 0.8, Y_GRAD_EDGE - 1), (X_END + 1, Y_GRAD_EDGE - 1),
                                                     (X_END + 1, 19.0), (x0 - 0.8, 19.0)])
        L.keepout_classes(("lead_g", "htr"), "F.Cu", h3_pour)

    # the coil pair is fixed geometry: drawn first.  Then Gz's links and leads on a 0.05 mm grid (its
    # pins are 0.7 mm apart), and the rest on v1's 0.1 mm grid: at 0.05 the router's search limit
    # stops the long RF and header routes short (MATCH_P, G?_FROM_AUX)
    n = len(COPPER["boards"]["main"]["elements"])
    L.start_router(v2_classes(), grid=0.05, edge_clearance=0.4, net_clearance=v2_clearances())
    keepouts()
    gz_lanes(L)
    coil_pair_v2(L)
    L.route_all(gz_link_jobs("GZB", n) + [("GZB_IN", "lead"), ("GZB_OUT", "lead")])
    L.start_router(v2_classes(), grid=0.1, edge_clearance=0.4, net_clearance=v2_clearances())
    keepouts()
    L.escape("U1", {"GND_AFE", "+12V_AFE", "-12V_AFE", "+5V_AFE"})
    x1, y1 = L.pad_xy("J_AFE_CTRL", "1")
    t0, t1 = x1 - 1.21, x1 + 1.29
    n0, n1 = x1 - 1.61, x1 + 1.69
    assert t1 < 78.6 + DX - 0.4 and n1 < 77.8 + DX, "IDC pin 1 too close to the +12V rear strip"
    p12 = [(49.0 + DX, 8.4), (78.6 + DX, 8.4), (78.6 + DX, -0.5), (t1, -0.5), (t1, y1 + 1.27), (t0, y1 + 1.27), (t0, -0.5),
           (65.0 + DX, -0.5), (65.0 + DX, -2.6), (81.4 + DX, -2.6), (81.4 + DX, 17.4), (49.0 + DX, 17.4)]
    pm12 = [(44.0 + DX, -0.6), (64.6 + DX, -0.6), (64.6 + DX, 0.3), (n0, 0.3), (n0, y1 + 1.47), (n1, y1 + 1.47), (n1, 0.3),
            (77.8 + DX, 0.3), (77.8 + DX, 7.6), (44.0 + DX, 7.6)]
    # GND_AFE: F.Cu over the base (round the gradient terminals too, as v1) and the In1 plane under the RF half
    # (and round H3, which sits short of it: F.Cu between the two carries the header and thermostat routes)
    base = [(x0, 17.4), (xe, 17.4), (xe, Y_GRAD_EDGE + 0.6), (h3_pour[0][0], Y_GRAD_EDGE + 0.6), (h3_pour[0][0], h3_pour[2][1]),
            (x0, h3_pour[2][1])]
    # (In1's plane starts 3 mm short of the RF half at the RF edge, round H1)
    L.zone("In1.Cu", "GND_AFE", [(x0, -3.6), (81.4 + DX, -3.6), (81.4 + DX, 17.4), (x0 - 3.2, 17.4), (x0 - 3.2, 11.0), (x0, 11.0)],
           priority=1)
    L.zone("F.Cu", "GND_AFE", base, priority=1, thermal=False)
    L.zone("B.Cu", "+5V_AFE", rf, priority=1, thermal=False)
    L.zone("In2.Cu", "+12V_AFE", p12, priority=2, clearance=0.4, min_width=0.3, thermal=False)
    L.zone("In2.Cu", "-12V_AFE", pm12, priority=3, clearance=0.4, min_width=0.3, thermal=False)
    L.fanout("GND_AFE", only={"T_RX"})
    L.fanout("+5V_AFE", only={"R_SDO"}, region=rf)

    def stage():
        # each block's own short connections first, kept while the rest routes: the long routes from
        # the outer blocks (the Gx/Gy leads, the headers', the thermostat's) otherwise wall them in on
        # every layer, and the rip-up passes end on an order that leaves them unrouted
        unrouted = L.route_all([(f"G{c}_{s}", "grad") for c in "ZXY" for s in ("RET_MID", "DRV_P", "DRV_N")]
                               + [(s, "htr") for s in ("HTR_P_IN", "HTR_N_IN", "NTC_A_OUT", "NTC_B_OUT")])
        unrouted += L.route_all(
            [("RX_BAL_P", "rf_top"), ("RX_BAL_N", "rf_top"), ("RX_50_OUT", "rf_top"), ("TR_GATE_ISO", "sig"),
               ("MATCH_P", "rf"), ("MATCH_N", "rf"), ("TX_IN_P", "rf"), ("TX_IN_N", "rf"),
               ("SPI_CS_ISO", "sig"), ("SPI_SCLK_ISO", "sig"), ("SPI_SDI_ISO", "sig"), ("ADGS_SDO", "sig")]
            + [(f"G{c}B_{d}", "lead") for c in "XY" for d in ("IN", "OUT")]
            # (to and from the aux: 0.5 mm, as on the aux, into the headers' inner row beside the RF half)
            + [(f"G{c}_{s}", "lead_g") for c in "ZXY" for s in ("TO_AUX", "FROM_AUX")]
            + [(s, "htr") for s in ("HTR_P", "HTR_N", "NTC_A", "NTC_B")])
        L.fanout("GND_AFE", skip={"U1"})
        L.fanout("+12V_AFE", skip={"U1", "J_AFE_CTRL"}, tht=True, region=p12, max_dist=3.2)
        L.fanout("-12V_AFE", skip={"U1", "J_AFE_CTRL"}, region=pm12, max_dist=3.2)
        L.fanout("+5V_AFE", skip={"U1", "J_AFE_CTRL", "C5", "C8"}, region=rf)
        return unrouted
    L.secure_pours(stage)
    L.fence("GND_AFE", [(x0 + 0.6, -3.1), (81.0 + DX, -3.1)], pitch=1.6)
    L.fence("GND_AFE", [(64.6, 16.9), (81.0 + DX, 16.9)], pitch=2.0)              # from past H1
    L.fence("GND_AFE", [(80.9 + DX, -2.8), (80.9 + DX, 16.6)], pitch=2.0)
    L.label_pins("J_AFE_CTRL", {"1": "+12V", "2": "-12V", "3": "+5V", "4": "GND", "5": "CS", "6": "SCK", "7": "SDI", "8": "nc"})
    L.label_part("J_TX_P", "TX+")
    L.label_part("J_TX_N", "TX-")
    L.label_part("J_RX", "RX")
    L.label_part("C_TRIM", "TUNE", 0.7)
    for ch in "ZXY":
        L.label_part(f"J_G{ch}_IN", f"G{ch.lower()}")
    L.label_part("J_HTR_IN", "HEAT")
    L.label_part("J_NTC_OUT", "NTC")
    # the top of the gradient half above the bead rows (the beads are on the back) is free
    L.text("NMR v2 PROBE - MAIN (below the coil)", 80.0, -6.0, 1.0, bold=True)
    L.text("EECS 397 NMR  rev 2.0", 80.0, -8.0, 0.8)
    L.line([(25.5, -1.9), (25.5, 1.9)])
    L.text("<- MAGNET", 27.0, -2.6, 0.8, reach=1.0)
    return save(L, pcb_path)


# ============================================================================ check
ACCEPTED_WHY = ("pth_inside_courtyard: a Gz element's via under the coil's body (L1).  The rings sit where "
                "the field puts them, under the coil; their vias are tented and keep the coil pads' 0.6 mm")


def accepted(x: dict) -> bool:
    """The one DRC finding accepted by name: a winding element's via inside L1's courtyard."""
    d = [i.get("description", "") for i in x.get("items", [])]
    return (x.get("type") == "pth_inside_courtyard" and len(d) == 2
            and any(" of L_GZ" in s and "PTH pad" in s for s in d) and any(s == "Footprint L1" for s in d))


def drc(name: str, pcb: pathlib.Path, cli: str) -> dict:
    """DRC with schematic parity and a plot, as v1's check() does for a board."""
    d = pcb.parent
    out = d / f"{name}_drc.json"
    subprocess.run([cli, "pcb", "drc", "--format", "json", "--schematic-parity", "--severity-all", "--refill-zones",
                    "--save-board", "-o", str(out), str(pcb)], check=False, stdout=subprocess.DEVNULL)
    r = json.loads(out.read_text(encoding="utf-8"))
    n_cu = pcbnew.LoadBoard(str(pcb)).GetCopperLayerCount()
    layers = ",".join((["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"] if n_cu == 4 else ["F.Cu", "B.Cu"]) + ["F.SilkS", "B.SilkS", "Edge.Cuts"])
    for kind, ext in (("svg", "svg"), ("pdf", "pdf")):
        subprocess.run([cli, "pcb", "export", kind, "-l", layers, "--mode-single", "-o", str(d / f"{name}_pcb.{ext}"), str(pcb)]
                       + (["--page-size-mode", "2"] if kind == "svg" else []), check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    v = [x for x in r.get("violations", []) if not accepted(x)]
    res = {"drc_errors": sum(x["severity"] == "error" for x in v), "drc_warnings": sum(x["severity"] == "warning" for x in v),
           "unconnected": len(r.get("unconnected_items", [])), "parity": len(r.get("schematic_parity", [])),
           "ignored_drc_checks": len(r.get("ignored_checks", [])),
           "accepted": len(r.get("violations", [])) - len(v), "accepted_why": ACCEPTED_WHY}
    print(f"   [{name}] DRC {res['drc_errors']} err / {res['drc_warnings']} warn | unconnected {res['unconnected']} | "
          f"parity {res['parity']} | ignored DRC checks {res['ignored_drc_checks']} | accepted {res['accepted']}")
    for x in (v + r.get("unconnected_items", []) + r.get("schematic_parity", []))[:15]:
        print(f"      {x.get('severity', '')} {x.get('type', '')}: {x.get('description', '')} | "
              + "; ".join(i.get("description", "") for i in x.get("items", [])[:2]))
    return res
