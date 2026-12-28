"""Layout of the AFE board: RF transceiver (isolated, GND_AFE) and gradient driver (GND_AD3).

Frame: origin at the board's top-left corner, x to the right, y down, mm.

The board sits between the AD3's BNC adapter and the probe, so its two ends face those two
cables:

* AD3 end (left edge): the 2x15 right-angle socket that takes the adapter's pass-through
  header, pin 1 at the top.  The adapter carries its W1/W2 BNCs on one long side and CH1/CH2
  on the other, so W1/W2 leave this board's top edge and CH1/CH2 its bottom edge, both at the
  AD3 end, each next to the adapter BNC it is cabled to.
* Probe end (right edge): TX+, TX-, RX and the control IDC of the isolated transceiver, and
  below them the gradient output terminal.

Two ground domains, split by a 2 mm moat that no copper crosses on any layer:

* AD3 domain (GND_AD3): the left column (socket, W1/W2/CH1/CH2, the isolators' AD3 sides)
  and the bottom band (bang-bang controller, EPC2152 bridge, 100 uH inductor, terminals).
* AFE domain (GND_AFE): the top-right block (THS3092 transmitter, LNA + two MFB band-pass
  stages, LT3042 rails, the isolators' AFE sides, the probe connectors).

The only things that span the moat are the three isolators: T_TX_ISO (W1 in), U_ISO (SPI)
and T_RX_ISO (CH1 out), each with one pin row on either side.
"""

from __future__ import annotations

import os

from .router import NetClass

W, H = 134.0, 92.0
XM, YM = 46.0, 57.0          # moat centre lines: vertical x = XM (y < YM), horizontal y = YM (x > XM)
MOAT = 2.0

OUTLINE = [(0.0, 0.0), (W, 0.0), (W, H), (0.0, H)]

AFE_CLASSES = {
    "sig": NetClass("sig", 0.25, 0.20, via_dia=0.45, via_drill=0.2, layers=(0, 3)),
    "rf": NetClass("rf", 0.40, 0.30, via_dia=0.5, via_drill=0.25, layers=(0, 3)),
    "grad": NetClass("grad", 1.50, 0.35, via_dia=1.0, via_drill=0.5, layers=(0, 3), via_cost=3.0),
    # the rest of a power net once its current path is drawn (sense taps, the bootstrap): GRAD's clearance
    "gsig": NetClass("gsig", 0.40, 0.35, via_dia=0.6, via_drill=0.3, layers=(0, 3)),
    "stub": NetClass("stub", 0.40, 0.20),
    # necked at the netclasses' own clearance: the router's 0.15 mm default is only right inside the
    # fine-pitch rule areas, and a trace necked for U_OR passed another of its pads at 0.19 mm
    "neck": NetClass("neck", 0.20, 0.20),
    "stitch": NetClass("stitch", 0.30, 0.20, via_dia=0.6, via_drill=0.3),
}

# regions (local coordinates), each a little inside its side of the moat
AFE = [(XM + MOAT / 2 + 0.4, 0.6), (W - 0.6, 0.6), (W - 0.6, YM - MOAT / 2 - 0.4), (XM + MOAT / 2 + 0.4, YM - MOAT / 2 - 0.4)]
AD3 = [(0.6, 0.6), (XM - MOAT / 2 - 0.4, 0.6), (XM - MOAT / 2 - 0.4, YM + MOAT / 2 + 0.4), (W - 0.6, YM + MOAT / 2 + 0.4),
       (W - 0.6, H - 0.6), (0.6, H - 0.6)]
MOAT_V = [(XM - MOAT / 2, -1.0), (XM + MOAT / 2, -1.0), (XM + MOAT / 2, YM + MOAT / 2), (XM - MOAT / 2, YM + MOAT / 2)]
MOAT_H = [(XM - MOAT / 2, YM - MOAT / 2), (W + 1.0, YM - MOAT / 2), (W + 1.0, YM + MOAT / 2), (XM - MOAT / 2, YM + MOAT / 2)]


SMA_INSET = 4.6       # vertical SMA (Amphenol 132134) centre from the board edge: its 4 legs clear it


def _edge_sma(L, ref: str, edge: str, pos: float) -> None:
    """Through-hole vertical SMA just inside the given edge, so its cable leaves from that edge."""
    if edge == "top":
        L.place(ref, pos, SMA_INSET, 0)
    elif edge == "bottom":
        L.place(ref, pos, H - SMA_INSET, 0)
    else:
        L.place(ref, W - SMA_INSET, pos, 0)


def place(L) -> None:
    # --- AD3 end -------------------------------------------------------------------------
    # 2x15 right-angle socket: mating face 12.57 mm from pin 1, at the board edge; pin 1 at top
    L.place("J_AD3_PLUG", 12.9, 20.0, 0)     # (0.3 mm in: the body's silk stays on the board)
    _edge_sma(L, "J_W1_IN", "top", 13.5)
    _edge_sma(L, "J_W2_IN", "top", 26.0)
    _edge_sma(L, "J_CH1_OUT", "bottom", 13.5)
    _edge_sma(L, "J_CH2_MON", "bottom", 26.0)
    # AD3-side logic supply and the isolators' AD3 sides
    L.place("U_REG_3V3", 22.0, 40.5, 270, center=True)     # VIN (pin 3) down to +5 V_AD3, VOUT up to the +3V3 island
    L.place("C_3V3_OUT", 26.0, 36.5, 90, center=True)
    # --- the three isolators across the vertical moat --------------------------------------
    L.place("T_TX_ISO", XM, 11.0, 0, center=True)        # pins 1-3 (W1, GND_AD3) left, 4-6 (TX pair) right
    L.place("U_ISO", XM, 30.0, 0, center=True)           # pins 1-8 side 1 (AD3) left, 9-16 side 2 right
    L.place("C_ISO_D1", 39.5, 22.0, 90, center=True)
    L.place("C_ISO_D2", 52.5, 22.0, 90, center=True)
    L.place("T_RX_ISO", XM, 46.0, 180, center=True)      # pins 1-3 (BPF out, GND_AFE) right, 4-6 (CH1) left
    L.place("R_CH1_TERM", 39.5, 46.0, 90, center=True)   # 402 ohm across the secondary, beside its CH1 pins
    # --- the AD3's analog interface, matched 50 ohm (RF doc 12.7 item 12) -----------------------
    # W1 in: the termination at its SMA, the THS3092 drive stage east of the W2 SMA and just west of
    # T_TX_ISO; its -5 V comes up a trace from the header's V- (pin 24)
    L.place("R_W1_TERM", 17.6, 10.6, 90, center=True)
    L.place("U_TX_DRV", 34.0, 14.0, 0, center=True)         # pins 1-4 west (OUT, -IN, +IN, V-), 5-8 east
    L.place("R_TXD_F", 28.6, 12.0, 90, center=True)         # OUT to -IN, beside pins 1-2
    L.place("R_TXD_G", 33.0, 9.6, 0, center=True)
    L.place("R_TXD_S", 36.6, 9.4, 0, center=True)
    L.place("R_TXD_U", 39.6, 14.0, 90, center=True)
    L.place("C_TXD_DP", 39.4, 10.0, 90, center=True)
    L.place("C_TXD_BP", 36.0, 18.4, 0, center=True)
    L.place("C_TXD_DN", 30.4, 18.4, 0, center=True)
    L.place("C_TXD_BN", 26.6, 18.4, 90, center=True)
    # CH1 out: the line driver between T_RX_ISO's secondary (input on the right) and the 50 ohm run
    # down to J_CH1_OUT (output on the left), turned 180 deg so the signal flows right to left
    L.place("U_CH1_DRV", 30.0, 50.0, 180, center=True)
    L.place("C_CHD_IN", 36.4, 50.0, 90, center=True)
    L.place("R_CHD_B", 36.4, 54.0, 90, center=True)
    L.place("R_CHD_F", 30.0, 45.6, 0, center=True)
    L.place("R_CHD_G", 32.4, 55.0, 0, center=True)
    L.place("C_CHD_G", 28.6, 55.0, 0, center=True)
    L.place("C_CHD_OUT", 24.6, 49.4, 90, center=True)
    L.place("R_CH1_BT", 24.6, 53.2, 90, center=True)
    L.place("C_CHD_DEC", 21.8, 49.6, 90, center=True)
    L.place("C_CHD_BLK", 21.8, 53.4, 90, center=True)
    L.place("R_CHD_V1", 39.6, 51.6, 90, center=True)
    L.place("R_CHD_V2", 39.6, 55.4, 90, center=True)
    L.place("C_CHD_V", 36.4, 57.6, 90, center=True)

    # --- AFE: transmitter along the top -----------------------------------------------------
    L.place("U_TX", 62.0, 14.0, 0, center=True)
    L.place("R_TX_F1", 56.5, 9.5, 0, center=True)
    L.place("R_TX_G1", 56.5, 18.5, 0, center=True)
    L.place("R_TX_F2", 67.5, 9.5, 0, center=True)
    # output isolation resistors in the strip right of the amplifier, after the feedback take-off
    L.place("R_ISO_P", 70.4, 13.4, 90, center=True)
    L.place("R_ISO_N", 72.8, 13.4, 90, center=True)
    L.place("R_TX_G2", 67.5, 18.5, 0, center=True)
    L.place("C_TX_DP", 71.5, 9.5, 90, center=True)
    L.place("C_TX_BP", 74.5, 9.5, 90, center=True)
    L.place("C_TX_DN", 62.0, 21.5, 0, center=True)
    L.place("C_TX_BN", 62.0, 24.5, 0, center=True)
    _edge_sma(L, "J_TX_P", "right", 13.5)
    _edge_sma(L, "J_TX_N", "right", 25.0)
    # crossed diodes just inside each TX SMA (RF doc 12.7 item 10): the trace from R_ISO runs on the
    # amplifier side, so almost nothing but the coax loads the diodes' switch side.  Each pair is
    # one diode each way between TX_OUT_x (left pads) and TX_COAX_x (right pads); SOD-323 pad 1 is
    # the cathode, on the left at 0 deg.
    for leg, y in (("P", 13.5), ("N", 25.0)):
        L.place(f"D_TX_{leg}1", 121.5, y - 1.2, 180, center=True)   # anode left (TX_OUT), cathode right
        L.place(f"D_TX_{leg}2", 121.5, y + 1.2, 0, center=True)     # cathode left (TX_OUT), anode right
    # battery terminal on the top edge, wire entry outward
    L.place("J_BAT_AFE", 98.0, 4.72 + 0.8, 180)
    # battery protection beside its terminal: +12 V (pin 1, right) to the right, -12 V (pin 3) to the left
    L.place("F_AFE_P", 105.0, 14.0, 0, center=True)
    L.place("Q_REV_P", 109.5, 14.4, 0, center=True)
    L.place("R_QP1", 113.6, 13.0, 0, center=True)
    L.place("R_QP2", 113.6, 16.0, 0, center=True)
    L.place("F_AFE_N", 82.0, 13.8, 0, center=True)
    L.place("Q_REV_N", 77.2, 13.6, 0, center=True)
    L.place("R_QN1", 76.0, 17.4, 0, center=True)
    L.place("R_QN2", 80.0, 17.4, 0, center=True)
    L.place("C_LDO_IN", 94.0, 13.0, 0, center=True)
    # supply LEDs (rev 4.2), each on its own pole's side of the terminal, its resistor below it
    L.place("D_LED_P", 105.0, 4.0, 0, center=True)          # cathode (pad 1) left, in the ground pour
    L.place("R_LED_P", 105.0, 6.6, 0, center=True)
    L.place("D_LED_N", 81.8, 4.0, 180, center=True)         # cathode right, over its resistor's pad 2
    L.place("R_LED_N", 81.8, 6.6, 0, center=True)
    # +10 V LT3042: IN on the +12 V side above, OUT down into the receiver
    L.place("U_LDO", 94.0, 22.0, 270, center=True)
    L.place("R_SET", 89.5, 22.0, 90, center=True)
    L.place("C_SET", 86.5, 22.0, 90, center=True)
    L.place("C_LDO_OUT", 98.5, 22.0, 90, center=True)

    # --- AFE: receiver right to left across the middle ---------------------------------------
    _edge_sma(L, "J_RX_IN", "right", 37.0)
    L.place("C_RX_IN", 123.0, 37.0, 0, center=True)
    L.place("U_LNA", 117.0, 38.0, 0, center=True)
    L.place("C_LNA_OUT", 110.5, 38.0, 0, center=True)
    L.place("L_BIAS", 114.0, 31.5, 0, center=True)
    L.place("R_BIAS", 108.5, 31.0, 90, center=True)     # 2512 (1 W), stood up between the decoupler and L_BIAS
    L.place("C_LNA_DEC", 104.5, 31.5, 90, center=True)
    # A2's two-resonator LC band-pass in the open block above the LNA bias network, input on the
    # right: the two air-core inductors at right angles (axes along x and along y) and 10 mm apart,
    # so their mutual coupling stays small against the 200 pF coupling capacitor
    L.place("C_RXF1", 111.75, 22.5, 90, center=True)
    L.place("L_RXF1", 116.0, 22.5, 0, center=True)
    L.place("C_RXF12", 108.95, 22.5, 0, center=True)
    L.place("L_RXF2", 104.5, 22.5, 90, center=True)
    L.place("C_RXF2", 101.0, 22.5, 90, center=True)
    L.place("C_RXF_DC", 103.0, 26.8, 0, center=True)
    # stage 1 (input on the right)
    L.place("U_BPF1", 97.0, 42.0, 180, center=True)
    L.place("R_MFB1_1", 105.5, 40.5, 0, center=True)
    L.place("R_MFB1_2", 105.5, 44.5, 90, center=True)
    L.place("C_MFB1_A", 102.0, 37.5, 0, center=True)
    L.place("C_MFB1_B", 97.0, 36.0, 0, center=True)
    L.place("R_MFB1_3", 97.0, 47.5, 0, center=True)
    L.place("C_BPF1_DEC", 91.5, 38.5, 90, center=True)
    L.place("C_BPF1_BLK", 91.5, 34.5, 90, center=True)
    # stage 2
    L.place("U_BPF2", 76.0, 42.0, 180, center=True)
    L.place("R_MFB2_1", 84.5, 40.5, 0, center=True)
    L.place("R_MFB2_2", 84.5, 44.5, 90, center=True)
    L.place("C_MFB2_A", 81.0, 37.5, 0, center=True)
    L.place("C_MFB2_B", 76.0, 36.0, 0, center=True)
    L.place("R_MFB2_3", 76.0, 47.5, 0, center=True)
    L.place("C_BPF2_DEC", 70.5, 38.5, 90, center=True)
    L.place("C_BPF2_BLK", 70.5, 34.5, 90, center=True)
    # the band-pass's 5 V mid-rail reference, beside stage 2, and the output coupling into T_RX_ISO
    L.place("R_VREF1", 70.5, 43.0, 90, center=True)
    L.place("R_VREF2", 70.5, 47.0, 90, center=True)
    L.place("C_VREF", 67.2, 45.0, 90, center=True)
    L.place("C_RX_T2", 55.0, 47.0, 0, center=True)
    # +5 V LT3042 for the isolator's AFE side and the probe's logic
    L.place("U_LDO_5V", 60.0, 33.0, 270, center=True)
    # its own input capacitor (rev 4) just above its IN pins (1, 2 on the top row at x 60.5-61),
    # clear of the dog-bone escape vias; both pads drop to the In2 +12 V and the GND pour beside it
    L.place("C_LDO5_IN", 61.0, 27.6, 0, center=True)
    L.place("R_SET_5V", 55.5, 33.0, 90, center=True)
    L.place("C_SET_5V", 55.5, 37.5, 90, center=True)
    L.place("C_5V_OUT", 64.5, 33.0, 90, center=True)
    # control header for the probe: rows along x, pin 1 at the left end of the lower row
    L.place("J_PROBE_CTRL", 123.0, 49.5, 90, center=True)

    # --- AD3 domain: gradient band along the bottom -------------------------------------------
    L.place("U_LOGIC", 52.0, 70.0, 0, center=True)
    L.place("C_LOG_DEC", 56.5, 63.8, 0, center=True)
    # the bridge logic's inverters west of U_LOGIC (inputs from the header side and the comparator),
    # its OR gates between U_LOGIC and the bridge (their outputs drive LSIN_A / LSIN_B), each with its
    # decoupling capacitor on the back underneath; the OR gates are turned so their VCC pin faces
    # west, because east of x = 60.4 In2 is the +12V_GRAD island and a supply via there would dangle.
    # All three gates and their decouplers are on +3V3_AD3 (rev 4), an In2 island under them.
    L.place("U_INV", 42.0, 73.1, 0, center=True)
    L.place("C_INV_DEC", 42.0, 73.1, 90, bottom=True, center=True)
    L.place("U_OR", 59.2, 69.0, 180, center=True)
    L.place("C_OR_DEC", 59.2, 69.0, 90, bottom=True, center=True)
    # (below the board's silk label block)
    L.place("R_PD_GEN", 41.0, 77.0, 90, center=True)
    L.place("R_PD_CLAMP", 43.6, 77.0, 90, center=True)
    L.place("U_CMP", 52.0, 84.5, 0, center=True)
    L.place("C_CMP_DEC", 57.5, 84.5, 90, center=True)
    # current-sense amplifier beside the comparator, on +5 V_AD3; Kelvin lines run to the shunt
    L.place("U_CS", 52.0, 77.8, 0, center=True)
    L.place("C_CS_DEC", 57.0, 77.8, 90, center=True)
    L.place("R_HYST_IN", 46.5, 82.0, 90, center=True)
    L.place("R_REF_DIV", 43.6, 82.0, 90, center=True)
    L.place("R_HYST_FB", 52.0, 89.6, 0, center=True)
    L.place("U_HBA", 70.0, 64.0, 0, center=True)
    L.place("U_HBB", 70.0, 76.0, 0, center=True)
    # (seen from above VIN and VBOOT are the chips' top row and GND the bottom one: datasheet Figure 2)
    L.place("C_VDD_A", 65.0, 64.5, 270, center=True)
    L.place("C_VDD_B", 65.0, 76.5, 270, center=True)
    L.place("C_BOOT_A", 65.5, 60.2, 0, center=True)
    L.place("C_BOOT_B", 65.5, 72.2, 0, center=True)
    # VIN-to-GND loop capacitors right under the bridge, on the back
    L.place("C_VIN_A", 70.4, 64.0, 270, bottom=True, center=True)
    L.place("C_VIN_B", 70.4, 76.0, 270, bottom=True, center=True)
    L.place("C_GDEC1", 76.0, 70.0, 90, center=True)
    L.place("C_GDEC2", 79.0, 70.0, 90, center=True)
    # battery terminal on the bottom edge, wire entry outward (+y)
    L.place("J_BAT_GRAD", 63.0, H - 4.72 - 0.8, 0)
    # gradient battery protection in the open block between the bridge and the ballast inductor
    L.place("F_GRAD", 81.4, 80.4, 0, center=True)
    L.place("Q_REV_G", 81.4, 75.2, 0, center=True)
    # (its gate divider on the back underneath: on top it had no room for its +12V_GRAD via)
    L.place("R_QG1", 80.0, 75.2, 90, bottom=True, center=True)
    L.place("R_QG2", 83.0, 75.2, 90, bottom=True, center=True)
    L.place("R_SENSE", 80.0, 86.0, 0, center=True)
    L.place("D_LED_G", 78.4, 89.6, 0, center=True)          # the gradient supply's LED, beside its terminal
    L.place("R_LED_G", 82.4, 89.6, 180, center=True)
    L.place("L_EXT", 101.5, 74.5, 0, center=True)
    # output terminal on the right edge, wire entry outward (+x): pin 1 below pin 2
    L.place("J_GRAD_OUT", W - 4.72 - 0.8, 77.0, 90)
    L.place("FB_G1", 129.0, 87.0, 0, center=True)
    L.place("FB_G2", 128.0, 63.5, 180, center=True)
    for h, (x, y) in zip(("H1", "H2", "H3", "H4"), ((4.0, 4.0), (W - 4.0, 4.0), (4.0, H - 4.0), (122.0, H - 3.5))):
        L.place(h, x, y, 0)
    L.check_all_placed()


# ---------------------------------------------------------------------------- copper
def epc_power(L, ref: str, sw: str, vin: str, gnd: str) -> None:
    """The EPC2152's power copper, drawn rather than routed (a router would neck it down to
    the 0.32 mm pads): the two VIN bars (5, 9) joined and taken out to vias, the two GND bars
    (8, 12) joined and taken out the other side to vias, and the four SW bars (6, 7, 10, 11) joined between
    their rows and carried out to the right, where the routed SW net continues at full width.
    VDD (2) gets a short lead to its own via."""
    p = {n: L.pad_xy(ref, n) for n in ("2", "5", "6", "7", "8", "9", "10", "11", "12")}
    cx = (p["5"][0] + p["9"][0]) / 2
    yv, yg = p["5"][1], p["8"][1]
    s = 1 if yv > yg else -1                             # the way out from the chip on the VIN side
    ys = (p["6"][1] + p["7"][1]) / 2
    b0, b1 = p["5"][0] - 0.625, p["9"][0] + 0.625        # bar ends (bars are 1.25 long)
    L.draw(vin, "F.Cu", [(b0 + 0.16, yv), (b1 - 0.16, yv)], 0.32)
    L.draw(vin, "F.Cu", [(cx, yv + s * 0.45), (cx, yv + s * 2.2)], 0.9)
    L.draw(gnd, "F.Cu", [(b0 + 0.16, yg), (b1 - 0.16, yg)], 0.32)
    L.draw(gnd, "F.Cu", [(cx, yg - s * 0.45), (cx, yg - s * 2.2)], 0.9)
    # SW: 0.96 between the two SW rows (its round end stays inside the bars), widening to the
    # routed width only past the VIN/GND bar ends
    L.draw(sw, "F.Cu", [(b0 + 0.48, ys), (b1 + 0.9, ys)], 0.96)
    L.draw(sw, "F.Cu", [(b1 + 0.9, ys), (b1 + 3.9, ys)], 1.5)
    L.exits[ref] = (L.layer_idx["F.Cu"], *L.g(b1 + 3.9, ys))         # the coil current leaves from here
    vx, vy = p["2"]
    L.draw(vin, "F.Cu", [(vx, vy), (vx - 1.6, vy)], 0.3)
    L.via(vin, vx - 1.6, vy, 0.6, 0.3)
    # two vias side by side inside the end of each 0.9 mm stub
    for dx in (-0.45, 0.45):
        L.via(vin, cx + dx, yv + s * 2.2, 0.6, 0.3)
        L.via(gnd, cx + dx, yg - s * 2.2, 0.6, 0.3)


def finish(L, pcb_path):
    from .project import net_clearance_map
    L.start_router(AFE_CLASSES, grid=0.1, net_clearance=net_clearance_map())
    # the moat: no copper of either domain on any layer, no pour across it
    for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
        for m in (MOAT_V, MOAT_H):
            L.keepout(layer, m)
            L.rule_area(layer, m, name="MOAT")
    # inner layers carry planes only
    for layer in ("In1.Cu", "In2.Cu"):
        L.keepout(layer, [(0, 0), (W, 0), (W, H), (0, H)], vias_ok=True)

    # fine-pitch parts: the DFN LDOs escape to their planes, the EPC2152s get drawn copper
    L.escape("U_LDO", {"GND_AFE", "+12V_AFE", "+10V_LT3042"})
    L.escape("U_LDO_5V", {"GND_AFE", "+12V_AFE", "+5V_AFE"})
    for ref, sw in (("U_HBA", "SW_A"), ("U_HBB", "SW_B")):
        L.fine_pitch_area(ref)
        epc_power(L, ref, sw, "+12V_GRAD", "GND_AD3")
    # the current-sense amplifier's pins take the full-width shunt nets (Kelvin taps)
    L.fine_pitch_area("U_CS")

    # --- planes and pours ----------------------------------------------------------------
    # AFE domain: GND on F.Cu and In1, -12 V on B.Cu, In2 split into +12 V (the rest), +10 V
    # (the receiver), +5 V (isolator side 2, the 5 V LDO and a strip under the probe header)
    # (each LT3042's PGFB, pin 6, is tied to IN but sits on the OUT side: the island below the
    # part leaves a +12 V notch for its via)
    p10 = [(67.8, 23.0), (91.6, 23.0), (91.6, 25.8), (93.4, 25.8), (93.4, 23.0), (111.6, 23.0),
           (111.6, 49.0), (67.8, 49.0)]
    p5 = [(AFE[0][0], 20.0), (54.0, 20.0), (54.0, 34.6), (57.6, 34.6), (57.6, 37.4), (59.4, 37.4),
          (59.4, 34.6), (67.0, 34.6), (67.0, 51.6), (126.6, 51.6), (126.6, AFE[2][1]), (AFE[0][0], AFE[2][1])]
    # AD3 domain: GND on F.Cu, B.Cu and In1; In2 is +5 V_AD3 with a +3V3 island (the
    # isolator side 1) and the +12 V gradient battery under the bridge
    # (from the isolator's AD3 side west to its decoupler, and down to the LDO under the socket rows;
    # rev 4: on down a 5 mm strip beside the moat (3 mm until rev 4.3, whose T_RX_ISO's longer pads put
    # their ground vias in it) to an island under the bridge logic, x 40.6-60,
    # y 58.4-75.4, which stops above the current-sense amplifier and the comparator, still +5 V)
    xa = XM - MOAT / 2 - 0.4            # 44.6, the AD3 domain's edge at the vertical moat
    ya = YM + MOAT / 2 + 0.4            # 58.4, its edge at the horizontal moat
    p3v3 = [(38.4, 17.0), (xa, 17.0), (xa, ya), (60.0, ya), (60.0, 75.4), (40.6, 75.4), (40.6, ya),
            (39.6, ya), (39.6, 40.0), (19.0, 40.0), (19.0, 31.0), (38.4, 31.0)]
    pg = [(60.4, YM + MOAT / 2 + 0.4), (W - 0.6, YM + MOAT / 2 + 0.4), (W - 0.6, H - 0.6), (60.4, H - 0.6)]
    # where In2 really is +5 V_AD3 for a via: the AD3 domain less the +12V_GRAD island (pg), which
    # has the higher priority (a +5 V via east of x = 60.4 below the moat would land in +12V_GRAD),
    # and less the rev-4 strip and logic island of +3V3 (with 0.6 mm to spare)
    p5ad3 = [(0.6, 0.6), (xa, 0.6), (xa, 39.4), (39.0, 39.4), (39.0, 76.0), (60.0, 76.0),
             (60.0, H - 0.6), (0.6, H - 0.6)]
    L.zone("F.Cu", "GND_AFE", AFE, priority=1)
    L.zone("In1.Cu", "GND_AFE", AFE, priority=1)
    L.zone("B.Cu", "-12V_AFE", AFE, priority=1)
    L.zone("In2.Cu", "+12V_AFE", AFE, priority=1, clearance=0.4, min_width=0.3)
    L.zone("In2.Cu", "+10V_LT3042", p10, priority=2, clearance=0.4, min_width=0.3)
    L.zone("In2.Cu", "+5V_AFE", p5, priority=2, clearance=0.4, min_width=0.3)
    L.zone("F.Cu", "GND_AD3", AD3, priority=1)
    L.zone("In1.Cu", "GND_AD3", AD3, priority=1)
    L.zone("B.Cu", "GND_AD3", AD3, priority=1)
    L.zone("In2.Cu", "+5V_AD3", AD3, priority=1, clearance=0.4, min_width=0.3)
    L.zone("In2.Cu", "+3V3_AD3", p3v3, priority=2, clearance=0.4, min_width=0.3)
    L.zone("In2.Cu", "+12V_GRAD", pg, priority=2, clearance=0.4, min_width=0.3)
    # -5 V_AD3 (the AD3's V-, header pin 24) to the W1 drive stage: a 2 mm In2 strip down the
    # socket's outer side and along under the stage, since pin 24 sits inside the socket's pin field
    # where no trace gets out; +5 V_AD3 stays connected round both ends of it
    pm5 = [(7.0, 16.2), (33.0, 16.2), (33.0, 19.0), (9.0, 19.0), (9.0, 46.7), (11.6, 46.7), (11.6, 49.2), (7.0, 49.2)]
    L.zone("In2.Cu", "-5V_AD3", pm5, priority=3, clearance=0.4, min_width=0.3)

    # every pad joins its pours through thermal spokes, so the board can be soldered by hand (rev 4.1),
    # but the bridge ICs and the LDOs: reflowed parts whose pads carry the pulse current or the heat
    L.solid_pads({"U_HBA", "U_HBB", "U_LDO", "U_LDO_5V"})
    L.straight_spokes("J_PROBE_CTRL")

    L.fanout("+10V_LT3042", only={"U_BPF1", "U_BPF2"}, region=p10)
    L.fanout("GND_AFE", only={"C_LDO_IN"})
    # the bridge logic sits among its own signals: its supply vias go in before the routing does
    gates = {"U_LOGIC", "U_INV", "U_OR", "C_INV_DEC", "C_OR_DEC", "C_LOG_DEC"}
    analog = {"U_CS", "C_CS_DEC", "U_CMP", "C_CMP_DEC"}
    L.fanout("+3V3_AD3", only=gates, region=p3v3)
    L.fanout("+5V_AD3", only=analog, region=p5ad3)
    L.fanout("GND_AD3", only=gates | analog)
    rf = [("W1_RF_P", "rf"), ("TX_PRI", "rf"), ("TXD_OUT", "rf"), ("TXD_INN", "rf"),
          ("CHD_INP", "rf"), ("CHD_INN", "rf"), ("CHD_GND", "rf"), ("CHD_OUT", "rf"), ("CHD_OUT_AC", "rf"), ("CH1_SMA", "rf"),
          ("TX_IN_P", "rf"), ("TX_IN_N", "rf"), ("TX_FB_P", "rf"), ("TX_FB_N", "rf"),
          ("TX_PA_P", "rf"), ("TX_PA_N", "rf"), ("TX_OUT_P", "rf"), ("TX_OUT_N", "rf"), ("TX_COAX_P", "rf"), ("TX_COAX_N", "rf"), ("RX_SMA_50", "rf"),
          ("BAT_P12", "rf"), ("BAT_P12_F", "rf"), ("BAT_N12", "rf"), ("BAT_N12_F", "rf"), ("LNA_IN", "rf"), ("LNA_OUT", "rf"),
          ("LNA_BIAS_MID", "rf"), ("RXF_IN", "rf"), ("RXF_OUT", "rf"), ("BPF1_S1", "rf"), ("BPF1_MID", "rf"), ("BPF1_INN", "rf"), ("BPF1_OUT", "rf"),
          ("BPF2_MID", "rf"), ("BPF2_INN", "rf"), ("BPF2_OUT", "rf"), ("RX_T2_PRI", "rf"), ("CH1_RF_OUT", "rf"),
          ("BPF_VREF", "rf")]
    # the bridge's current paths go down first at full width, from the end of its drawn copper: started at
    # the 0.4 mm pads the router necked them to 0.2 mm (SW_B until rev 4.3); the rest of those nets is thin
    paths = {"SW_A": (("U_HBA", "6"), ("L_EXT", "1")), "SW_B": (("U_HBB", "6"), ("R_SENSE", "2"))}
    grad = [(n, "gsig") for n in paths] + [(n, "grad") for n in ("L_EXT_OUT", "GRAD_OUT_P", "GRAD_OUT_N", "SHUNT_P", "BAT_GRAD", "BAT_GRAD_F")]
    sig = [(n, "sig") for n in ("LT3042_SET", "LT3042_SET5", "AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI",
                                "AD3_TR_GATE", "SPI_CS_ISO", "SPI_SCLK_ISO", "SPI_SDI_ISO", "TR_GATE_ISO",
                                "AD3_GRAD_EN", "AD3_IDLE_CLAMP", "CMP_OUT", "CMP_INP", "W2_VREF", "VSENSE_OUT",
                                "HSIN_A", "LSIN_A", "HSIN_B", "LSIN_B", "VBOOT_A", "VBOOT_B",
                                "CMP_OUT_N", "AD3_GRAD_EN_N", "LSA_PWM", "LSA_CLAMP", "QP_GATE", "QN_GATE", "QG_GATE",
                                "TXD_U_INN", "TXD_U_OUT", "CHD_VREF",
                                "LED_P_A", "LED_N_K", "LED_G_A")]
    epc = {"U_HBA", "U_HBB"}

    def stage():
        unrouted = []
        for net, pads in paths.items():
            order = [next(q for q in L.fps[r].Pads() if q.GetNumber() == n) for r, n in pads]
            res = L.router.route_net(L.n(net), "grad", order=order, exits=L.exits)
            if not res.ok:
                L.report.append(f"POWER FAIL {net}: {res.reason}")
                unrouted.append(net)
        unrouted += L.route_all(grad + rf + sig)
        L.fanout("GND_AFE", skip={"U_LDO", "U_LDO_5V"})
        L.fanout("GND_AD3", skip=epc)
        L.fanout("+12V_AFE", skip={"U_LDO", "U_LDO_5V"}, region=AFE)
        L.fanout("+10V_LT3042", skip={"U_LDO"}, region=p10)
        L.fanout("+5V_AFE", skip={"U_LDO_5V"}, region=p5)
        L.fanout("-12V_AFE", region=AFE)
        L.fanout("+5V_AD3", region=p5ad3)
        L.fanout("+3V3_AD3", region=p3v3)
        L.fanout("-5V_AD3", skip={"J_AD3_PLUG"}, region=pm5)
        L.fanout("+12V_GRAD", skip=epc, region=pg)
        return unrouted
    L.secure_pours(stage, classes=("sig", "rf", "grad", "gsig"))

    # via fences: each domain's ground along its side of the moat, and the AFE block's edges
    L.fence("GND_AFE", [(XM + 2.2, 0.8), (XM + 2.2, YM - 2.2), (W - 0.9, YM - 2.2)], pitch=2.0)
    L.fence("GND_AD3", [(XM - 2.2, 0.8), (XM - 2.2, YM + 2.2), (W - 0.9, YM + 2.2)], pitch=2.0)
    L.fence("GND_AFE", [(XM + 2.2, 0.9), (W - 0.9, 0.9), (W - 0.9, YM - 2.2)], pitch=2.5)
    labels(L)
    L.tidy_silk()
    if not os.environ.get("NO_PRUNE"):
        L.prune_dangling()
    L.fill_and_save(pcb_path)
    for line in L.report:
        print("   ", line)
    return pcb_path


def labels(L) -> None:
    from .logo import label_block, nmr_badge
    from .project import AFE_DATE as DATE, AFE_REV as REV
    # board artwork in the free top-side area below the AD3 socket: the NMR badge and the
    # name / revision / date label (fixed geometry; the silk placer keeps clear of both)
    nmr_badge(L.board, *L.g(9.0, 68.5), r=6.2)
    label_block(L.board, *L.g(16.6, 62.5), [
        ("NMR AFE BOARD", 1.3, True),
        ("RF transceiver + gradient driver", 0.7, False),
        ("EECS 397 low-field NMR", 0.7, False),
        ("proton 18.29 MHz  |  B0 430 mT", 0.7, False),
        (f"Rev {REV}  |  {DATE}", 0.9, True),
    ])
    L.text("ISOLATED (GND_AFE)", 70.0, 28.0, 0.8)
    L.text("AD3 DOMAIN (GND_AD3)", 20.0, 79.0, 0.8)
    L.text("<- AD3 / BNC adapter", 20.0, 16.0, 0.7)
    L.text("probe ->", 122.0, 44.0, 0.7)
    for ref, t in (("J_W1_IN", "W1"), ("J_W2_IN", "W2"), ("J_CH1_OUT", "CH1"), ("J_CH2_MON", "CH2"),
                   ("J_TX_P", "TX+"), ("J_TX_N", "TX-"), ("J_RX_IN", "RX")):
        L.label_part(ref, t)
    for ref, t in (("D_LED_P", "+12V ON"), ("D_LED_N", "-12V ON"), ("D_LED_G", "GRAD ON")):
        L.label_part(ref, t)
    L.label_pins("J_BAT_AFE", {"1": "+12V", "2": "GND", "3": "-12V"}, hint=(0.0, 1.0))
    L.label_pins("J_BAT_GRAD", {"1": "+12V", "2": "GND"}, hint=(0.0, -1.0))
    L.label_pins("J_GRAD_OUT", {"1": "G+", "2": "G-"}, hint=(-1.0, 0.0))
    L.label_pins("J_PROBE_CTRL", {"1": "+12V", "2": "-12V", "3": "+5V", "4": "GND", "5": "CS", "6": "SCK", "7": "SDI", "8": "TRG"})


def build(pcb_path, proj_name: str, insts: list[dict], short_map: dict[str, str]):
    from .layout import Layout
    L = Layout(proj_name, insts, OUTLINE, thickness=1.6, fillet=1.0, short_map=short_map)
    place(L)
    if os.environ.get("PLACE_ONLY"):
        L.tidy_silk()
        L.fill_and_save(pcb_path)
        for line in L.report:
            print("   ", line)
        return pcb_path
    return finish(L, pcb_path)
