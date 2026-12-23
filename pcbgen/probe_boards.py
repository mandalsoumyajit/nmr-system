"""Layouts of the two in-magnet boards: the main probe board and the auxiliary top board.

Frame: origin at the RF coil centre, +x along the bore toward the rear (out of
the magnet), y across the bore.  The magnet occupies -12.7 <= x <= +12.7.

The two boards sandwich the 2929SQ coil: the main board below it with F.Cu
facing up at the coil, the aux board above it flipped so its F.Cu faces down
at the coil.  The coil body (7.24 mm tall) sets the gap between the two F.Cu
faces.  Seen in its own top view each board has the same paddle, the same
gradient turns and the same lanes, so the in-bore sections line up by
construction; the stacking header that joins them sits at (X_STACK, -Y_STACK)
on the main board and (X_STACK, +Y_STACK) on the aux board, which is the same
point in space once the aux board is turned over about the bore axis.

The RF half of the main board is at y > 0 and the gradient half at y < 0.  The
probe stands on the system base (base/) with its rear edge toward the AFE, turned
180 degrees, and this way round its RF SMAs face the AFE's RF connectors and its
gradient terminal the AFE's gradient terminal, so the gradient pair does not cross
the coax loops.  (Rev 3 until 2026-10-19 had the halves the other way round.)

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
    # mirrored: each turn's pad 1 on the +y (RF-half) lane, pad 2 on the -y lane
    for tag, layer in LOOP_LAYERS.items():
        gradient_loop_footprint(f"Gradient_Turn_{tag}_{layer.replace('.', '')}", layer, LANES[layer], lib_dir,
                                wire_y=WIRE_Y, x_tip=X_TIP + 1.0, x_fan=X_FLARE + 1.0, x_pad=X_LANE_PAD, mirror=True)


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
    (main y < 0 is aux y > 0 once the aux board is turned over)."""
    w = 12.6                     # the outer lane vias (|y| = 11) keep 0.9 mm to the edge
    xf = X_FLARE + (w - PADDLE_HALF)
    # the tab carries the stack header and the two beads, one each side of its rows; its
    # corner is cut where the main board's flare is narrower, so the aux never overhangs it
    yb = 17.2
    xc = X_FLARE + (yb - PADDLE_HALF)         # main-board flare reaches |y| = 17.2 here
    return [
        (X_TIP, -PADDLE_HALF), (X_FLARE, -PADDLE_HALF), (xf, -w), (X_AUX_END, -w), (X_AUX_END, 3.0),
        (41.0, 3.0), (41.0, yb), (xc, yb), (X_AUX_END, 15.4), (X_AUX_END, w), (xf, w),
        (X_FLARE, PADDLE_HALF), (X_TIP, PADDLE_HALF),
    ]


PROBE_CLASSES = {
    "sig": NetClass("sig", 0.25, 0.20, via_dia=0.45, via_drill=0.2, layers=(0, 3)),
    # the coil pair (drawn whole by coil_pair; F.Cu only should anything of it ever be routed)
    "rf_hv": NetClass("rf_hv", 0.50, 0.60, via_dia=0.8, via_drill=0.4, layers=(0,)),
    "rf": NetClass("rf", 0.40, 0.30, via_dia=0.5, via_drill=0.25, layers=(0, 3)),
    # the RX lines between the match, the balun, the switch and the RX SMA: F.Cu only, so they do not
    # cut the +5V pour that B.Cu carries under the RF half
    "rf_top": NetClass("rf_top", 0.40, 0.30, via_dia=0.5, via_drill=0.25, layers=(0,)),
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
    # put COIL_P on the +y side and COIL_N on the -y side, so the pair runs to the match uncrossed
    L.place("C1", 9.0, 0.0, 90)
    for tag in ("L2", "L3", "L4"):
        L.place(f"L_GBOT_{tag}", 0.0, 0.0, 0)

    # --- just past the aux board, reachable with both boards mounted: trimmer and match -----
    L.place("C_TRIM", 34.0, 6.0, 90, center=True)
    L.place("C2A", 38.0, 8.6, 0, center=True)
    L.place("C2B", 38.0, 3.4, 0, center=True)

    # --- RX balun on the balanced line, beyond 45 mm (stray B0 < 0.4 mT, section 8.3) ---------
    # (PWB-2-BLC, 1:2: turned 180 deg, its balanced pins 4/6 on the side that faces the match)
    L.place("T_RX", 47.5, 4.6, 180, center=True)

    # --- T/R switch next to the control header, so every supply's vias sit in one cluster and
    # each supply island on In2 is a single piece.  A rotation cannot mirror the package, so the
    # switch, its decoupling and its SDO pull-up are one cluster turned 180 deg about the switch
    # (270 deg): each supply pin and its capacitors then face their own island as before (+12V
    # pin 15 toward the RF edge's band, -12V pin 3 and the exposed pad over the middle island),
    # and the SPI side faces the IDC.  D1 (pin 1) and D2 (pin 18) are the corners on the +x side.
    # (1 mm further to the rear than before, so C6 on the back clears the TX- SMA's leg)
    ux, uy = 59.0, 6.0
    L.place("U1", ux, uy, 270)
    # decoupling on the back at the switch's corners (its escape vias leave the four sides)
    for ref, (dx, dy, r) in {"C3": (-3.6, 3.3, 180), "C6": (-3.6, 5.6, 180), "C4": (3.6, 1.4, 270), "C7": (6.2, 1.4, 270),
                             "C5": (-3.6, -3.3, 180), "C8": (-3.6, -5.6, 180)}.items():
        L.place(ref, ux + dx, uy + dy, r, bottom=True, center=True)
    # SDO pull-up stood up in the gap above the IDC's shroud, between U1 and the RX SMA (0.8 mm to
    # each courtyard); its SDO pad (2) at the U1 end
    L.place("R_SDO", ux + 4.5, uy + 4.0, 90, center=True)
    # the RX shunt clamp on the 50 ohm line between the TX- and RX SMAs, and the tank's DC bleeders on
    # the back under the match capacitors
    L.place("U_CLAMP", 59.5, 15.5, 0, center=True)
    L.place("C_CLAMP_DEC", 59.5, 12.3, 0, center=True)
    L.place("R_BLEED_P", 36.0, 10.4, 0, bottom=True, center=True)
    L.place("R_BLEED_N", 38.0, 1.6, 0, bottom=True, center=True)

    # --- connectors on the edges: TX pair and RX on the RF (+y) edge, the control IDC at the rear.
    # The IDC is turned 270 deg so its odd row (+12V, +5V, CS, SDI) stays next to the gradient
    # boundary and its even row (-12V, GND, SCK) inside the RF half; pin 1 is now at its rear end.
    L.place("J_TX_P", 41.5, 13.9, 0)
    L.place("J_TX_N", 50.0, 13.9, 0)
    L.place("J_RX", 69.5, 13.9, 0)
    L.place("J_AFE_CTRL", 72.0, 2.2, 270, center=True)

    # --- gradient half (y < 0): beads on the back in series order, terminal on the -y edge -----
    # (the 2x2 header at the mirrored centre keeps its pin-for-pin match with the aux board's)
    L.place("J_AUX_BOT", X_STACK - 1.27, -Y_STACK - 1.27, 0)
    # the beads in one row on the back, all beyond 45 mm from the coil (section 8.3's distance for
    # ferrite in the magnet's stray field); FB1 first, so the drawn lead into the first turn reaches it
    # along the row without passing under another bead
    L.place("FB1", 47.5, -5.6, 180, bottom=True, center=True)   # terminal -> first turn
    L.place("FB3", 54.1, -5.6, 0, bottom=True, center=True)     # last turn -> header (to aux)
    L.place("FB4", 60.7, -5.6, 0, bottom=True, center=True)     # header (from aux) -> return
    L.place("FB2", 67.3, -5.6, 0, bottom=True, center=True)     # return -> terminal
    L.place("J_GRAD_IN", 55.5, -11.9, 180, center=True)  # wire entry (-y) faces the board edge
    for h, (x, y) in zip(("H1", "H2", "H3", "H4"), ((34.6, 15.3), (79.3, 15.3), (64.0, -15.4), (79.3, -15.3))):
        L.place(h, x, y, 0)
    L.check_all_placed()
    return finish_probe(L, pcb_path, main=True)


def build_aux(pcb_path, proj_name: str, insts: list[dict], short_map: dict[str, str]):
    from .layout import Layout
    L = Layout(proj_name, insts, aux_outline(), thickness=0.8, fillet=1.0, short_map=short_map)
    for tag in ("L2", "L3", "L4"):
        L.place(f"L_GTOP_{tag}", 0.0, 0.0, 0)
    L.place("J_AUX_TOP", X_STACK - 1.27, Y_STACK - 1.27, 0)
    # header rows: pins 1,2 (the last turn's lead out) toward the lanes, pins 3,4 (the first turn's
    # lead in) toward the tab's edge; no beads on this board (main FB3/FB4 bound this turn group)
    L.check_all_placed()
    return finish_probe(L, pcb_path, main=False)


def gradient_crossovers(L, prefix: str, main: bool) -> None:
    """The series links between the three turns, drawn rather than routed: each runs up the
    corridor just past the lane vias on its own layer and enters the next turn's via from the
    side away from that turn's own copper."""
    x = X_LANE_PAD + 1.8
    l2, l3, l4 = LANES["In1.Cu"], LANES["In2.Cu"], LANES["B.Cu"]
    # (the turns are mirrored: each enters at its +y lane and leaves at its -y lane)
    L.draw(f"{prefix}_L2_OUT", "In2.Cu", [(X_LANE_PAD, -l2), (x, -l2), (x, l3), (X_LANE_PAD, l3)], 1.2)
    L.draw(f"{prefix}_L3_OUT", "In1.Cu", [(X_LANE_PAD, -l3), (x, -l3), (x, l4), (X_LANE_PAD, l4)], 1.2)
    if main:
        # into the first turn (L2, +y side) from FB1 in the gradient half (-y), on B.Cu: down the
        # corridor at the lane block's end, then along the bead row to FB1's pad
        fx, fy = L.pad_xy("FB1", "2")
        xb = X_AUX_END
        L.draw(f"{prefix}_L2_IN", "B.Cu", [(X_LANE_PAD, l2), (xb, l2), (xb, fy), (fx, fy)], 1.2)
    else:
        # out of the last turn (L4, -y side) to FB2 on the tab (+y side), on B.Cu
        L.draw(f"{prefix}_L4_OUT", "B.Cu", [(X_LANE_PAD, -l4), (x, -l4), (x, 4.6)], 1.2)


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
    side = math.copysign(1.0, cpy - cny)          # the side COIL_P is on
    assert (tpy - tny) * side > 0 and (mpy - mny) * side > 0, "COIL_P must be on one side at C1, C_TRIM and C2"
    # tip lead: pad 1 -> via -> In1 under pad 2 -> via (0.7 mm off the centre line keeps 0.6 mm
    # to the In1 gradient wire) -> C1 pad 1
    xa, xb, yb = p1x + 1.75, cpx - 1.9, 0.7 * side
    L.draw("COIL_P", "F.Cu", [(p1x, p1y), (xa, p1y)], w)
    L.via("COIL_P", xa, p1y, 0.8, 0.4)
    L.draw("COIL_P", "In1.Cu", [(xa, p1y), (xb - abs(yb), p1y), (xb, yb)], w)
    L.via("COIL_P", xb, yb, 0.8, 0.4)
    L.draw("COIL_P", "F.Cu", [(xb, yb), (xb + abs(cpy - yb), cpy), (cpx, cpy)], w)
    L.draw("COIL_N", "F.Cu", [(n1x, cny), (cnx, cny)], w)
    # the pair out of the paddle at C1's pitch; past the lane vias each leg turns 45 deg onto its
    # trimmer pad, then steps onto its match capacitor
    xp, xn = tpx - abs(cpy - tpy), tnx - abs(cny - tny)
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
        # RF ground region of the base (y > ~-2): planes and pours on GND_AFE
        rf = [(X_AUX_END + 0.6, -2.6), (81.4, -2.6), (81.4, 17.4), (X_AUX_END + 0.6, 17.4)]
        base = [(X_AUX_END + 0.6, -17.4), (81.4, -17.4), (81.4, 17.4), (X_AUX_END + 0.6, 17.4)]
        # In1 is the GND_AFE plane and In2 the supply islands under the RF half: no routing there
        L.keepout("In1.Cu", rf, vias_ok=True)
        L.keepout("In2.Cu", rf, vias_ok=True)
        # the gradient stays out of the RF half on every layer, and RF stays out of the gradient half
        for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
            L.keepout_class("grad", layer, [(X_AUX_END + 0.2, -3.4), (82.5, -3.4), (82.5, 18.5), (X_AUX_END + 0.2, 18.5)])
            for cls in ("rf", "rf_hv", "sig"):
                L.keepout_class(cls, layer, [(X_AUX_END + 0.2, -18.5), (82.5, -18.5), (82.5, -4.6), (X_AUX_END + 0.2, -4.6)])
        # the IDC's +5V pin (3) is an inner pin of the 2x4 and joins the B.Cu pour only from the
        # boundary side of its row: keep every routed line out of that strip
        L.keepout_classes(("sig", "rf", "rf_hv"), "B.Cu", [(65.0, -2.8), (78.4, -2.8), (78.4, 0.0), (65.0, 0.0)])
        # the gradient series links and the coil pair are fixed geometry: draw them before anything is routed
        gradient_crossovers(L, "GBOT", main=True)
        coil_pair(L)
        # the fine-pitch switch escapes next: plane pins straight to vias, signal pins to stubs
        L.escape("U1", {"GND_AFE", "+12V_AFE", "-12V_AFE", "+5V_AFE"})
        # supplies and grounds: no traces, a via beside every pad down to its plane.
        #   GND_AFE  F.Cu pour over the whole base + In1 plane under the RF half
        #   +12V     In2: a band along the RF edge, along the rear edge and a tongue to IDC pin 1
        #   -12V     In2: the middle of the RF half -- U1's exposed-pad vias, C4/C7, IDC pin 2.
        #            In2 carries no traces, so nothing routed can cut it off; the switch's exposed
        #            pad sits inside the ring of its own escape vias, which a pour on a routing
        #            layer cannot get through
        #   +5V      B.Cu pour under the RF half (VL, C5/C8, the SDO pull-up, IDC pin 3 from the
        #            strip behind the odd row): a logic rail with few loads, checked for islands
        #            by secure_pours like every pour
        # the tongue and the -12V island's notch round it are drawn from IDC pin 1 itself (turned
        # 270 deg, the IDC runs its odd row toward -x from pin 1)
        x1, y1 = L.pad_xy("J_AFE_CTRL", "1")
        t0, t1 = x1 - 1.21, x1 + 1.29             # tongue: 1.2 mm either side of the pin
        n0, n1 = x1 - 1.61, x1 + 1.69             # notch: the tongue + 0.4 mm
        assert t1 < 78.6 - 0.4 and n1 < 77.8, "IDC pin 1 too close to the +12V rear strip"
        p12 = [(49.0, 8.4), (78.6, 8.4), (78.6, -0.5), (t1, -0.5), (t1, y1 + 1.27), (t0, y1 + 1.27), (t0, -0.5),
               (65.0, -0.5), (65.0, -2.6), (81.4, -2.6), (81.4, 17.4), (49.0, 17.4)]
        pm12 = [(44.0, -0.6), (64.6, -0.6), (64.6, 0.3), (n0, 0.3), (n0, y1 + 1.47), (n1, y1 + 1.47), (n1, 0.3),
                (77.8, 0.3), (77.8, 7.6), (44.0, 7.6)]
        L.zone("In1.Cu", "GND_AFE", [(X_AUX_END + 0.6, -3.6), (81.4, -3.6), (81.4, 17.4), (X_AUX_END + 0.6, 17.4)], priority=1)
        L.zone("F.Cu", "GND_AFE", base, priority=1)
        L.zone("B.Cu", "+5V_AFE", rf, priority=1)
        L.zone("In2.Cu", "+12V_AFE", p12, priority=2, clearance=0.4, min_width=0.3)
        L.zone("In2.Cu", "-12V_AFE", pm12, priority=3, clearance=0.4, min_width=0.3)
        # every pad joins its pours through thermal spokes, so the board can be soldered by hand
        # (rev 3.1), but the switch: a reflowed LFCSP that sheds its heat through its pads
        L.solid_pads({"U1"})
        L.straight_spokes("J_AFE_CTRL")

        # the two pads whose via spots the routing used to take get them first
        L.fanout("GND_AFE", only={"T_RX"})
        L.fanout("+5V_AFE", only={"R_SDO"}, region=rf)

        def stage():
            # RF, control and the gradient route first (the series links between the gradient
            # turns are already drawn), then every supply pad takes a via beside it
            # (the coil pair is drawn whole by coil_pair: nothing of it is left to route)
            unrouted = L.route_all([("RX_BAL_P", "rf_top"), ("RX_BAL_N", "rf_top"), ("RX_50_OUT", "rf_top"), ("TR_GATE_ISO", "sig"),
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
        L.fence("GND_AFE", [(X_AUX_END + 1.2, -3.1), (81.0, -3.1)], pitch=1.6)
        L.fence("GND_AFE", [(X_AUX_END + 1.2, 16.9), (81.0, 16.9)], pitch=2.0)
        L.fence("GND_AFE", [(80.9, -2.8), (80.9, 16.6)], pitch=2.0)
        # (no interior stitching grid: its antipads would cut the supply islands on In2; the GND
        # pour reaches the In1 plane through every ground pad's via and the edge fences)
        _main_labels(L)
    else:
        gradient_crossovers(L, "GTOP", main=False)
        L.route_all([(n, "grad") for n in ("GTOP_L2_IN", "GTOP_L4_OUT")])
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
        from .project import PROBE_MAIN_REV
        L.text("NMR PROBE - MAIN (bottom)", 70.0, -9.6, 1.0, bold=True)
        L.text(f"EECS 397 NMR  rev {PROBE_MAIN_REV}", 70.0, -7.6, 0.8)
    else:
        L.text("NMR PROBE - AUX", 24.0, 6.0, 0.8, layer=silk, bold=True)
        L.text("top, mount flipped", 24.0, 4.6, 0.6, layer=silk)
        L.text("rev 3", 24.0, 3.4, 0.6, layer=silk)


def _main_labels(L) -> None:
    L.label_pins("J_AFE_CTRL", {"1": "+12V", "2": "-12V", "3": "+5V", "4": "GND", "5": "CS", "6": "SCK", "7": "SDI", "8": "TRG"})
    L.label_part("J_TX_P", "TX+")
    L.label_part("J_TX_N", "TX-")
    L.label_part("J_RX", "RX")
    L.label_pins("J_GRAD_IN", {"1": "G+", "2": "G-"}, hint=(0.0, 1.0))
    L.label_pins("J_AUX_BOT", {"1": "G+", "3": "G-"}, hint=(-1.0, 0.0))
    L.label_part("C_TRIM", "TUNE", 0.7)


def _aux_labels(L) -> None:
    L.label_pins("J_AUX_TOP", {"1": "G-", "3": "G+"}, hint=(-1.0, 0.0))
