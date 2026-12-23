NMR AFE (transceiver and gradient driver) (NMR_AFE_Transceiver_Gradient): assembly files

JLCPCB SMT assembly: 134 SMD parts, 128 on the top and 6 on the bottom.
One upload set per side, and both together; upload the zip, or the BOM and CPL in it.  Each pair
names the same references, once each.

  TOP side only (the cheaper order): NMR_AFE_Transceiver_Gradient_JLCPCB_Assembly-top.zip
    BOM: NMR_AFE_Transceiver_Gradient_BOM-JLCPCB-top.csv   (54 rows)
    CPL: NMR_AFE_Transceiver_Gradient_CPL-JLCPCB-top.csv   (128 parts)
  BOTTOM side only: NMR_AFE_Transceiver_Gradient_JLCPCB_Assembly-bottom.zip
    BOM: NMR_AFE_Transceiver_Gradient_BOM-JLCPCB-bottom.csv   (2 rows)
    CPL: NMR_AFE_Transceiver_Gradient_CPL-JLCPCB-bottom.csv   (6 parts)
  BOTH sides: NMR_AFE_Transceiver_Gradient_JLCPCB_Assembly-both.zip
    BOM: NMR_AFE_Transceiver_Gradient_BOM-JLCPCB-both.csv   (54 rows)
    CPL: NMR_AFE_Transceiver_Gradient_CPL-JLCPCB-both.csv   (134 parts)

With a top-side-only order, the 6 bottom-side SMD parts are left to solder by hand
(or to a second, bottom-side order): C_INV_DEC, C_OR_DEC, C_VIN_A, C_VIN_B, R_QG1, R_QG2

Hand solder (13 through-hole parts, on no assembly file):
  J_AD3_PLUG, J_BAT_AFE, J_BAT_GRAD, J_CH1_OUT, J_CH2_MON, J_GRAD_OUT, J_PROBE_CTRL, J_RX_IN, J_TX_N, J_TX_P, J_W1_IN, J_W2_IN, L_EXT

On no list: H1, H2, H3, H4 (mounting holes, and copper shapes that are part of the board).

NMR_AFE_Transceiver_Gradient_BOM-full.csv is the procurement list: every part, its manufacturer part number
where one is chosen, and the ratings and open items below.

Coordinates: KiCad absolute origin, mm, +X right, +Y up (Y negative); the Gerbers' frame when plotted without the drill/place file origin. Bottom placements are not mirrored.
Rotation: KiCad's position-file rotation normalised to [0, 360); no vendor-library offsets applied.
Check every polarised part and IC's pin 1 in JLCPCB's placement preview once its part is chosen.

KiCad's own position file (NMR_AFE_Transceiver_Gradient-pos-native.csv) is the source of the CPL; it agrees with the
board file for all 134 parts to 0.000000 mm.

Footprints whose origin is not the centre of their pads (the CPL gives the origin; check it):
  U_LNA (SOT-89-3): 0.300 mm

The build's checks (ERC, DRC with schematic parity, schematic layout) all passed.

Before ordering:
  - the LCSC parts in the BOM were chosen by tools/jlc_parts.py from JLCPCB's library: check them in
    kicad/lcsc_choices.md (stock changes; a choice fixed by hand is marked confirmed there)
  - choose a JLCPCB/LCSC part for each BOM row still without one: 2 SMD parts (L_BIAS, T_TX_ISO); JLCPCB matches those by Comment and Footprint, which it may get wrong, or they are consigned or hand-soldered
  - L_BIAS: part to choose: the schematic gives the inductance only (needs SRF well above 18.3 MHz and the LNA's bias current)
  - U_INV: confirm the pin order against TI's DBV pinout before ordering (the symbol follows it: 1 1A, 2 GND, 3 2A, 4 2Y, 5 VCC, 6 1Y)
  - U_OR: confirm the pin order against TI's DCT pinout before ordering (the symbol follows it: 1 1A, 2 1B, 3 2Y, 4 GND, 5 2A, 6 2B, 7 1Y, 8 VCC)
  - J_PROBE_CTRL: generic part: any shrouded 2x4 2.54 mm box header
  - J_AD3_PLUG: generic part: a 2x15 2.54 mm right-angle socket that mates with the AD3's header
  - review the ratings assumed where the schematic does not state them:
      C_BPF1_DEC,C_BPF2_DEC,C_CHD_DEC,C_CHD_V,C_CMP_DEC,C_CS_DEC,C_INV_DEC,C_ISO_D1,C_ISO_D2,C_LNA_DEC,C_LOG_DEC,C_OR_DEC,C_TXD_DN,C_TXD_DP,C_TX_DN,C_TX_DP,C_VIN_A,C_VIN_B,C_VREF: 100nF 50V X7R 10% 0805  (50 V, X7R, 10%: the schematic gives the value only)
      C_3V3_OUT,C_BPF1_BLK,C_BPF2_BLK,C_CHD_BLK,C_SET_5V,C_VDD_A,C_VDD_B: 1uF 25V X7R 10% 0805  (25 V, X7R, 10%)
      C_BOOT_A,C_BOOT_B,C_SET,C_TXD_BN,C_TXD_BP: 4.7uF 25V X7R 10% 0805  (25 V and 10% where not stated)
      C_GDEC1,C_GDEC2,C_LDO5_IN,C_LDO_IN,C_LDO_OUT,C_TX_BN,C_TX_BP: 10uF 25V X7R 10% 0805  (25 V and 10% where not stated)
      C_5V_OUT: 10uF 16V X7R 10% 0805  (10%)
      C_CHD_G,C_CHD_IN,C_CHD_OUT,C_LNA_OUT,C_RXF_DC,C_RX_IN: 10nF 50V C0G 5% 0805  (50 V, 5%)
      C_RX_T2: 470pF 50V C0G 5% 0805  (50 V, 5%)
      C_MFB1_A,C_MFB1_B,C_MFB2_A,C_MFB2_B: 33pF 50V C0G 2% 0805  (50 V)
      C_RXF12: 200pF 50V C0G 2% 0805  (50 V)
      C_RXF2: 1.2nF 50V C0G 2% 0805  (50 V)
      C_RXF1: 1.5nF 50V C0G 2% 0805  (50 V)
      R_HYST_IN,R_MFB1_3,R_MFB2_3: 1kΩ 1% 0805  (1% where not stated)
      R_CHD_B,R_CHD_V1,R_CHD_V2,R_LED_G,R_LED_N,R_LED_P,R_PD_CLAMP,R_PD_GEN,R_VREF1,R_VREF2: 10kΩ 1% 0805  (1%)
      R_MFB1_2,R_MFB2_2: 240Ω 1% 0805  (1%)
      R_HYST_FB: 249kΩ 1% 0805  (1%)
      R_QG1,R_QG2,R_QN1,R_QN2,R_QP1,R_QP2: 470kΩ 1% 0805  (1%)
      R_MFB1_1,R_MFB2_1: 56Ω 1% 0805  (1%)
      R_REF_DIV: 9.09kΩ 1% 0805  (1%)
      R_SENSE: 50mΩ 1% 1W 2512 current sense  (1%)
Notes:
  - C_BOOT_A,C_BOOT_B,C_SET,C_TXD_BN,C_TXD_BP: 0805 X7R loses much of its capacitance at DC bias: check the parts on the +-15 V and +12 V rails
  - C_GDEC1,C_GDEC2,C_LDO5_IN,C_LDO_IN,C_LDO_OUT,C_TX_BN,C_TX_BP: C_GDEC1/C_GDEC2 are valued 10uF_25V_X7R_1210 but placed on 0805 footprints; 10 uF 25 V X7R in 0805 is scarce and derates heavily at 12 V. Decide between X5R 0805 and a 1210 footprint before ordering
  - D_LED_G,D_LED_N,D_LED_P: supply indicators, about 0.9 mA through 10k from 12 V; 30 mA and 5 V reverse at most. KiCad's pad 1 is the CATHODE, the end with the green corner mark; Kento's own drawing numbers it 2, so check the polarity in the assembler's preview
  - U_HBA,U_HBB: chip-scale GaN half-bridge (LGA): confirm the assembler handles it, or hand-place
  - U_REG_3V3: /TT is the SOT-23 package the footprint is
  - U_OR: DCT is the 2.95 x 2.8 mm SSOP-8 the footprint is (not DCU, the smaller VSSOP-8)
  - R_SET: LT3042 SET resistor: its tempco sets the output's drift
  - R_SET_5V: LT3042 SET resistor: its tempco sets the output's drift

Generated by pcbgen/fab.py from the board file and kicad/parts_catalog.json.
Board file sha256 (line endings normalised): 14387250f33dd8d07dca0b5f4d36fb670e2cf4d973aa1a0cc1f93656d345b05e
