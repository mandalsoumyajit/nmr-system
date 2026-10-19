"""Layouts of the two in-magnet boards: the main probe board and the auxiliary top board.

Frame: origin at the RF coil centre, +x along the bore toward the rear (out of
the magnet), y across the bore.  The magnet occupies -12.7 <= x <= +12.7.

The two boards sandwich the 2929SQ coil: the main board below it with F.Cu
facing up at the coil, the aux board above it flipped so its F.Cu faces down
at the coil.  The coil body (7.24 mm tall) sets the gap between the two F.Cu
faces.  Seen in its own top view each board has the same paddle, the same
gradient turns and the same lanes, so the in-bore sections line up by
construction; the stacking header that joins them sits at (X_STACK, +Y_STACK)
on the main board and (X_STACK, -Y_STACK) on the aux board, which is the same
point in space once the aux board is turned over about the bore axis.

Inside the bore (|y| <= 3, the 6.0 mm chord that clears the 11.0 mm bore at the
outer copper layer) the boards carry only the coil, C1 and the gradient turns.
Everything that must be adjusted, everything magnetic and everything tall sits
outside the magnet.
"""

from __future__ import annotations

import math

import pcbnew

from . import board as B
from .fpgen import gradient_loop_footprint
from .router import NetClass, Router

PADDLE_HALF = 2.6          # 5.2 mm wide in the bore: fits worst case (verify_bore_cross_section.py)
X_TIP = -14.0              # board tip: 1.3 mm past the magnet's far face
X_FLARE = 18.0             # paddle ends 5.3 mm outside the magnet face; the board flares at 45 deg from here
WIRE_Y = 2.05              # gradient wire half-spacing: widest the 5.2 mm paddle allows (0.3 mm to edge)
# Each turn leaves the stacked wires at 45 deg for its own lane at the side of the board, so the
# plated layer changes sit at the edges and the middle of F.Cu stays free for the RF pair.
LANES = {"In1.Cu": 7.0, "In2.Cu": 9.0, "B.Cu": 11.0}
X_LANE_PAD = 28.0
X_AUX_END = 31.0           # the aux board's lane block ends here; RF parts sit beyond it
X_STACK, Y_STACK = 36.0, 10.5   # board-to-board header centre on the main board (aux: y mirrored)

LOOP_LAYERS = {"L2": "In1.Cu", "L3": "In2.Cu", "L4": "B.Cu"}


def write_loop_footprints(lib_dir) -> None:
    for tag, layer in LOOP_LAYERS.items():
        gradient_loop_footprint(f"Gradient_Turn_{tag}_{layer.replace('.', '')}", layer, LANES[layer], lib_dir,
                                wire_y=WIRE_Y, x_tip=X_TIP + 1.0, x_fan=X_FLARE + 1.0, x_pad=X_LANE_PAD)


def loop_fp_name(tag: str) -> str:
    layer = LOOP_LAYERS[tag]
    return f"NMR_Custom:Gradient_Turn_{tag}_{layer.replace('.', '')}"


def _flare(x: float) -> float:
    return PADDLE_HALF + (x - X_FLARE)


MAIN_OUTLINE = [
    (X_TIP, -PADDLE_HALF), (X_FLARE, -PADDLE_HALF), (X_FLARE + 15.4, -18.0), (82.0, -18.0),
    (82.0, 18.0), (X_FLARE + 15.4, 18.0), (X_FLARE, PADDLE_HALF), (X_TIP, PADDLE_HALF),
]


def aux_outline() -> list[tuple[float, float]]:
    """The aux board in its own top view: the same paddle, a flare that carries the lanes
    to their vias, and a tab on the side that lies over the main board's gradient half
    (main y > 0 is aux y < 0 once the aux board is turned over)."""
    w = 12.6                     # the outer lane vias (|y| = 11) keep 0.9 mm to the edge
    xf = X_FLARE + (w - PADDLE_HALF)
    # the tab carries the stack header and the two beads, one each side of its rows; its
    # corner is cut where the main board's flare is narrower, so the aux never overhangs it
    yb = -17.2
    xc = X_FLARE + (-yb - PADDLE_HALF)        # main-board flare reaches |y| = 17.2 here
    return [
        (X_TIP, -PADDLE_HALF), (X_FLARE, -PADDLE_HALF), (xf, -w), (X_AUX_END, -w), (X_AUX_END, -15.4),
        (xc, yb), (41.0, yb), (41.0, -3.0), (X_AUX_END, -3.0), (X_AUX_END, w), (xf, w),
        (X_FLARE, PADDLE_HALF), (X_TIP, PADDLE_HALF),
    ]


PROBE_CLASSES = {
    "sig": NetClass("sig", 0.25, 0.20, via_dia=0.45, via_drill=0.2, layers=(0, 3)),
    # the coil pair (drawn whole by coil_pair; F.Cu only should anything of it ever be routed)
    "rf_hv": NetClass("rf_hv", 0.50, 0.60, via_dia=0.8, via_drill=0.4, layers=(0,)),
    "rf": NetClass("rf", 0.40, 0.30, via_dia=0.5, via_drill=0.25, layers=(0, 3)),
    "grad": NetClass("grad", 1.20, 0.35, via_dia=1.0, via_drill=0.5, layers=(1, 2, 3), via_cost=3.0),
    "stub": NetClass("stub", 0.40, 0.20),
    "stitch": NetClass("stitch", 0.30, 0.20, via_dia=0.6, via_drill=0.3),
}


# ============================================================================ main probe board
def build_main(pcb_path, proj_name: str, insts: list[dict], short_map: dict[str, str]):
    from .layout import Layout
    L = Layout(proj_name, insts, MAIN_OUTLINE, thickness=0.8, fillet=1.0, short_map=short_map)

    # --- in the bore: coil, C1, gradient turns (all on F.Cu / inner layers) -----------------
    L.place("L1", 0.0, 0.0, 0)
    # tank capacitor next to the coil: carries the tank current.  C1, C_TRIM and the C2 pair all
    # put COIL_N on the +y side and COIL_P on the -y side, so the pair runs to the match uncrossed
    L.place("C1", 9.0, 0.0, 270)
    for tag in ("L2", "L3", "L4"):
        L.place(f"L_GBOT_{tag}", 0.0, 0.0, 0)

    # --- just past the aux board, reachable with both boards mounted: trimmer and match -----
    L.place("C_TRIM", 34.0, -6.0, 270, center=True)
    L.place("C2A", 38.0, -8.6, 0, center=True)
    L.place("C2B", 38.0, -3.4, 0, center=True)

    # --- RX balun on the balanced line, beyond 45 mm (stray B0 < 0.4 mT, section 8.3) ---------
    L.place("T_RX", 47.5, -4.6, 0, center=True)

    # --- T/R switch next to the control header, so every supply's vias sit in one cluster and
    # each supply island on In2 is a single piece.  Turned 90 deg: D1 (pin 1) and D2 (pin 18)
    # are the two corners facing the incoming MATCH pair.
    ux, uy = 58.0, -6.0
    L.place("U1", ux, uy, 90)
    # decoupling on the back at the switch's corners (its escape vias leave the four sides)
    for ref, (dx, dy, r) in {"C3": (3.6, -3.3, 0), "C6": (3.6, -5.6, 0), "C4": (-3.6, -1.4, 90), "C7": (-6.2, -1.4, 90),
                             "C5": (3.6, 3.3, 0), "C8": (3.6, 5.6, 0)}.items():
        L.place(ref, ux + dx, uy + dy, r, bottom=True, center=True)
    L.place("R_SDO", ux - 4.6, uy + 5.0, 0, center=True)     # SDO pull-up, below the SPI side

    # --- connectors on the edges: TX pair and RX on the top edge, the control IDC at the rear ---
    L.place("J_TX_P", 41.5, -13.9, 0)
    L.place("J_TX_N", 50.0, -13.9, 0)
    L.place("J_RX", 69.5, -13.9, 0)
    L.place("J_AFE_CTRL", 72.0, -2.2, 90, center=True)

    # --- gradient half (y > 0): beads on the back in series order, terminal on the bottom edge --
    L.place("J_AUX_BOT", X_STACK - 1.27, Y_STACK - 1.27, 0)
    L.place("FB1", 36.0, 5.9, 180, bottom=True, center=True)    # terminal -> first turn
    L.place("FB3", 31.8, 11.4, 90, bottom=True, center=True)    # last turn -> header (to aux)
    L.place("FB4", 42.5, 11.0, 0, bottom=True, center=True)     # header (from aux) -> return
    L.place("FB2", 47.8, 14.9, 0, bottom=True, center=True)     # return -> terminal
    L.place("J_GRAD_IN", 55.5, 11.9, 0, center=True)   # wire entry (+y) faces the board edge
    for h, (x, y) in zip(("H1", "H2", "H3", "H4"), ((34.6, -15.3), (79.3, -15.3), (64.0, 15.4), (79.3, 15.3))):
        L.place(h, x, y, 0)
    L.check_all_placed()
    return finish_probe(L, pcb_path, main=True)


def build_aux(pcb_path, proj_name: str, insts: list[dict], short_map: dict[str, str]):
    from .layout import Layout
    L = Layout(proj_name, insts, aux_outline(), thickness=0.8, fillet=1.0, short_map=short_map)
    for tag in ("L2", "L3", "L4"):
        L.place(f"L_GTOP_{tag}", 0.0, 0.0, 0)
    L.place("J_AUX_TOP", X_STACK - 1.27, -Y_STACK - 1.27, 0)
    # header rows: pins 3,4 (AUX_IN_P) toward the tab's top edge, pins 1,2 (AUX_OUT_N) below them
    L.place("FB1", 35.0, -5.9, 180, bottom=True, center=True)    # header (in) -> first turn: pad 2 faces the lanes
    L.place("FB2", 35.4, -14.8, 0, bottom=True, center=True)     # last turn -> header (out)
    L.check_all_placed()
    return finish_probe(L, pcb_path, main=False)


def gradient_crossovers(L, prefix: str, main: bool) -> None:
    """The series links between the three turns, drawn rather than routed: each runs up the
    corridor just past the lane vias on its own layer and enters the next turn's via from the
    side away from that turn's own copper."""
    x = X_LANE_PAD + 1.8
    l2, l3, l4 = LANES["In1.Cu"], LANES["In2.Cu"], LANES["B.Cu"]
    L.draw(f"{prefix}_L2_OUT", "In2.Cu", [(X_LANE_PAD, l2), (x, l2), (x, -l3), (X_LANE_PAD, -l3)], 1.2)
    L.draw(f"{prefix}_L3_OUT", "In1.Cu", [(X_LANE_PAD, l3), (x, l3), (x, -l4), (X_LANE_PAD, -l4)], 1.2)
    if main:
        # into the first turn (L2, -y side) from FB1 in the gradient half, on B.Cu
        fx, fy = L.pad_xy("FB1", "2")
        xb = X_AUX_END
        L.draw(f"{prefix}_L2_IN", "B.Cu", [(X_LANE_PAD, -l2), (xb, -l2), (xb, fy - (fx - xb)), (fx, fy)], 1.2)
    else:
        # out of the last turn (L4, +y side) to FB2 on the tab (-y side), on B.Cu
        L.draw(f"{prefix}_L4_OUT", "B.Cu", [(X_LANE_PAD, l4), (x, l4), (x, -4.6)], 1.2)


def coil_pair(L) -> None:
    """COIL_P and COIL_N from the coil to the trimmer and the match pair, side by side on F.Cu
    (rf_hv, 0.5 mm) at C1's pitch down the centre of the paddle, so the two legs see the same
    layer, the same distance to the gradient turns and enclose no loop of their own.  Only the
    coil's tip lead (pad 1, at the far end of the coil) must pass under pad 2: it crosses on In1
    down the centre line, between the gradient wires, and comes up just short of C1."""
    w = 0.5
    (p1x, p1y), (n1x, n1y) = L.pad_xy("L1", "1"), L.pad_xy("L1", "2")
    (cpx, cpy), (cnx, cny) = L.pad_xy("C1", "1"), L.pad_xy("C1", "2")
    (tpx, tpy), (tnx, tny) = L.pad_xy("C_TRIM", "1"), L.pad_xy("C_TRIM", "2")
    (mpx, mpy), (mnx, mny) = L.pad_xy("C2A", "1"), L.pad_xy("C2B", "1")
    assert cny > cpy and tny > tpy and mny > mpy, "COIL_N must be on the +y side at C1, C_TRIM and C2"
    # tip lead: pad 1 -> via -> In1 under pad 2 -> via (0.7 mm off the centre line keeps 0.6 mm
    # to the In1 gradient wire) -> C1 pad 1
    xa, xb, yb = p1x + 1.75, cpx - 1.9, -0.7
    L.draw("COIL_P", "F.Cu", [(p1x, p1y), (xa, p1y)], w)
    L.via("COIL_P", xa, p1y, 0.8, 0.4)
    L.draw("COIL_P", "In1.Cu", [(xa, p1y), (xb - abs(yb), p1y), (xb, yb)], w)
    L.via("COIL_P", xb, yb, 0.8, 0.4)
    L.draw("COIL_P", "F.Cu", [(xb, yb), (xb + abs(cpy - yb), cpy), (cpx, cpy)], w)
    L.draw("COIL_N", "F.Cu", [(n1x, cny), (cnx, cny)], w)
    # the pair out of the paddle at C1's pitch; past the lane vias each leg turns 45 deg onto its
    # trimmer pad, then steps onto its match capacitor
    xp, xn = tpx - (cpy - tpy), tnx - (cny - tny)
    L.draw("COIL_P", "F.Cu", [(cpx, cpy), (xp, cpy), (tpx, tpy)], w)
    L.draw("COIL_N", "F.Cu", [(cnx, cny), (xn, cny), (tnx, tny)], w)
    L.draw("COIL_P", "F.Cu", [(tpx, tpy), (tpx + abs(mpy - tpy), mpy), (mpx, mpy)], w)
    L.draw("COIL_N", "F.Cu", [(tnx, tny), (tnx + abs(mny - tny), mny), (mnx, mny)], w)


def finish_probe(L, pcb_path, main: bool):
    from .project import net_clearance_map
    R = L.start_router(PROBE_CLASSES, grid=0.1, net_clearance=net_clearance_map())
    bore = [(X_TIP - 1, -PADDLE_HALF - 1), (X_FLARE, -PADDLE_HALF - 1), (X_FLARE, PADDLE_HALF + 1), (X_TIP - 1, PADDLE_HALF + 1)]
    # the gradient owns the inner layers in the paddle; only the coil's tip lead may cross on In1,
    # down the centre between the gradient wires
    for layer in ("In2.Cu", "B.Cu"):
        L.keepout(layer, bore, vias_ok=True)
    L.keepout("In1.Cu", [(X_TIP - 1, -PADDLE_HALF - 1), (X_FLARE, -PADDLE_HALF - 1), (X_FLARE, -1.4), (X_TIP - 1, -1.4)], vias_ok=True)
    L.keepout("In1.Cu", [(X_TIP - 1, 1.4), (X_FLARE, 1.4), (X_FLARE, PADDLE_HALF + 1), (X_TIP - 1, PADDLE_HALF + 1)], vias_ok=True)

    if main:
        # RF ground region of the base (y < ~2): planes and pours on GND_AFE
        rf = [(X_AUX_END + 0.6, -17.4), (81.4, -17.4), (81.4, 2.6), (X_AUX_END + 0.6, 2.6)]
        base = [(X_AUX_END + 0.6, -17.4), (81.4, -17.4), (81.4, 17.4), (X_AUX_END + 0.6, 17.4)]
        # In1 is the GND_AFE plane and In2 the supply islands under the RF half: no routing there
        L.keepout("In1.Cu", rf, vias_ok=True)
        L.keepout("In2.Cu", rf, vias_ok=True)
        # the gradient stays out of the RF half on every layer, and RF stays out of the gradient half
        for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
            L.keepout_class("grad", layer, [(X_AUX_END + 0.2, -18.5), (82.5, -18.5), (82.5, 3.4), (X_AUX_END + 0.2, 3.4)])
            for cls in ("rf", "rf_hv", "sig"):
                L.keepout_class(cls, layer, [(X_AUX_END + 0.2, 4.6), (82.5, 4.6), (82.5, 18.5), (X_AUX_END + 0.2, 18.5)])
        # the IDC's +5V pin (3) is an inner pin of the 2x4 and joins the B.Cu pour only from the
        # rear side of its row: keep every routed line out of that strip
        L.keepout_classes(("sig", "rf", "rf_hv"), "B.Cu", [(65.0, 0.0), (78.4, 0.0), (78.4, 2.8), (65.0, 2.8)])
        # the gradient series links and the coil pair are fixed geometry: draw them before anything is routed
        gradient_crossovers(L, "GBOT", main=True)
        coil_pair(L)
        # the fine-pitch switch escapes next: plane pins straight to vias, signal pins to stubs
        L.escape("U1", {"GND_AFE", "+12V_AFE", "-12V_AFE", "+5V_AFE"})
        # supplies and grounds: no traces, a via beside every pad down to its plane.
        #   GND_AFE  F.Cu pour over the whole base + In1 plane under the RF half
        #   +12V     In2: a band along the top edge, down the rear edge and a tongue to IDC pin 1
        #   -12V     In2: the middle of the RF half -- U1's exposed-pad vias, C4/C7, IDC pin 2.
        #            In2 carries no traces, so nothing routed can cut it off; the switch's exposed
        #            pad sits inside the ring of its own escape vias, which a pour on a routing
        #            layer cannot get through
        #   +5V      B.Cu pour under the RF half (VL, C5/C8, the SDO pull-up, IDC pin 3 from the
        #            strip behind the odd row): a logic rail with few loads, checked for islands
        #            by secure_pours like every pour
        p12 = [(49.0, -17.4), (81.4, -17.4), (81.4, 2.6), (65.0, 2.6), (65.0, 0.5), (66.9, 0.5), (66.9, -2.2),
               (69.4, -2.2), (69.4, 0.5), (78.6, 0.5), (78.6, -8.4), (49.0, -8.4)]
        pm12 = [(44.0, -7.6), (77.8, -7.6), (77.8, -0.3), (69.8, -0.3), (69.8, -2.4), (66.5, -2.4), (66.5, -0.3),
                (64.6, -0.3), (64.6, 0.6), (44.0, 0.6)]
        L.zone("In1.Cu", "GND_AFE", [(X_AUX_END + 0.6, -17.4), (81.4, -17.4), (81.4, 3.6), (X_AUX_END + 0.6, 3.6)], priority=1)
        L.zone("F.Cu", "GND_AFE", base, priority=1, thermal=False)
        L.zone("B.Cu", "+5V_AFE", rf, priority=1, thermal=False)
        L.zone("In2.Cu", "+12V_AFE", p12, priority=2, clearance=0.4, min_width=0.3, thermal=False)
        L.zone("In2.Cu", "-12V_AFE", pm12, priority=3, clearance=0.4, min_width=0.3, thermal=False)

        # the two pads whose via spots the routing used to take get them first
        L.fanout("GND_AFE", only={"T_RX"})
        L.fanout("+5V_AFE", only={"R_SDO"}, region=rf)

        def stage():
            # RF, control and the gradient route first (the series links between the gradient
            # turns are already drawn), then every supply pad takes a via beside it
            # (the coil pair is drawn whole by coil_pair: nothing of it is left to route)
            unrouted = L.route_all([("RX_BAL_SEC", "rf"), ("RX_50_OUT", "rf"),
                         ("MATCH_P", "rf"), ("MATCH_N", "rf"), ("TX_IN_P", "rf"), ("TX_IN_N", "rf"),
                         ("SPI_CS_ISO", "sig"), ("SPI_SCLK_ISO", "sig"), ("SPI_SDI_ISO", "sig"), ("ADGS_SDO", "sig"),
                         ("GBOT_OUT_RAW", "grad"), ("TO_AUX_TOP_P", "grad"), ("FROM_AUX_TOP_N", "grad"),
                         ("GRET_MID", "grad"), ("GRAD_DRV_P", "grad"), ("GRAD_DRV_N", "grad")])
            L.fanout("GND_AFE", skip={"U1"})
            L.fanout("+12V_AFE", skip={"U1", "J_AFE_CTRL"}, tht=True, region=p12, max_dist=3.2)
            L.fanout("-12V_AFE", skip={"U1", "J_AFE_CTRL"}, region=pm12, max_dist=3.2)
            # (C5/C8 sit on the B.Cu +5V pour itself: no via)
            L.fanout("+5V_AFE", skip={"U1", "J_AFE_CTRL", "C5", "C8"}, region=rf)
            return unrouted
        L.secure_pours(stage)
        # via fence along the RF/gradient boundary and the RF half's outer edges
        L.fence("GND_AFE", [(X_AUX_END + 1.2, 3.1), (81.0, 3.1)], pitch=1.6)
        L.fence("GND_AFE", [(X_AUX_END + 1.2, -16.9), (81.0, -16.9)], pitch=2.0)
        L.fence("GND_AFE", [(80.9, -16.6), (80.9, 2.8)], pitch=2.0)
        # (no interior stitching grid: its antipads would cut the supply islands on In2; the GND
        # pour reaches the In1 plane through every ground pad's via and the edge fences)
        _main_labels(L)
    else:
        gradient_crossovers(L, "GTOP", main=False)
        L.route_all([(n, "grad") for n in ("GTOP_L2_IN", "GTOP_L4_OUT", "AUX_IN_P", "AUX_OUT_N")])
        _aux_labels(L)
    _common_labels(L, main)
    L.tidy_silk(fab_refs={r for r in L.fps if r.startswith(("L_GBOT_", "L_GTOP_"))})
    if not __import__("os").environ.get("NO_PRUNE"):
        L.prune_dangling()
    L.fill_and_save(pcb_path)
    for line in L.report:
        print("   ", line)
    return pcb_path


def _common_labels(L, main: bool) -> None:
    # the side that can be read once the probe is assembled: the main board's top, the aux
    # board's back (it is mounted flipped, its F.Cu facing the coil)
    silk = "F.SilkS" if main else "B.SilkS"
    lid = __import__("pcbnew").F_SilkS if main else __import__("pcbnew").B_SilkS
    # the magnet's face across the paddle, and which way is in
    L.line([(12.7, -1.9), (12.7, 1.9)], layer=lid)
    L.text("<- INTO BORE", 15.8, -1.25, 0.6, layer=silk, reach=1.0)
    L.text("MAGNET FACE", 15.8, 1.25, 0.6, layer=silk, reach=1.0)
    if main:
        L.text("NMR PROBE - MAIN (bottom)", 70.0, 7.6, 1.0, bold=True)
        L.text("EECS 397 NMR  rev 3", 70.0, 9.6, 0.8)
    else:
        L.text("NMR PROBE - AUX", 24.0, -6.0, 0.8, layer=silk, bold=True)
        L.text("top, mount flipped", 24.0, -4.6, 0.6, layer=silk)
        L.text("rev 3", 24.0, -3.4, 0.6, layer=silk)


def _main_labels(L) -> None:
    L.label_pins("J_AFE_CTRL", {"1": "+12V", "2": "-12V", "3": "+5V", "4": "GND", "5": "CS", "6": "SCK", "7": "SDI", "8": "nc"})
    L.label_part("J_TX_P", "TX+")
    L.label_part("J_TX_N", "TX-")
    L.label_part("J_RX", "RX")
    L.label_pins("J_GRAD_IN", {"1": "G+", "2": "G-"}, hint=(0.0, -1.0))
    L.label_pins("J_AUX_BOT", {"1": "G+", "3": "G-"}, hint=(-1.0, 0.0))
    L.label_part("C_TRIM", "TUNE", 0.7)


def _aux_labels(L) -> None:
    L.label_pins("J_AUX_TOP", {"1": "G-", "3": "G+"}, hint=(-1.0, 0.0))
