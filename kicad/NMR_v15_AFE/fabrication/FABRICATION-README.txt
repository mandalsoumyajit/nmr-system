NMR AFE v1.5: RF transceiver and linear gradient driver (NMR_v15_AFE): PCB fabrication files
Exported with KiCad 10.0.8 by pcbgen/fabrication.py.

Upload NMR_v15_AFE_Gerber_Drill.zip; it holds every file named below.

Board: 134 x 92 mm (outline extent), 1.6 mm thick, 4 copper layers.

Layer stack, TOP TO BOTTOM:
  NMR_v15_AFE-F_Paste.gtp       top paste (SMT stencil only)
  NMR_v15_AFE-F_Silkscreen.gto  top silkscreen
  NMR_v15_AFE-F_Mask.gts        top solder mask
  NMR_v15_AFE-F_Cu.gtl          L1 top copper (F.Cu; zones: +12V_GRAD, -12V_GRAD, GND_AD3, GND_AFE)
  NMR_v15_AFE-In1_Cu.g1         L2 inner copper (In1.Cu; zones: GND_AD3, GND_AFE)
  NMR_v15_AFE-In2_Cu.g2         L3 inner copper (In2.Cu; zones: +10V_LT3042, +12V_AFE, +12V_GRAD, +3V3_AD3, +5V_AD3, +5V_AFE, -12V_GRAD, -5V_AD3)
  NMR_v15_AFE-B_Cu.gbl          L4 bottom copper (B.Cu; zones: -12V_AFE, GND_AD3)
  NMR_v15_AFE-B_Mask.gbs        bottom solder mask
  NMR_v15_AFE-B_Silkscreen.gbo  bottom silkscreen
  NMR_v15_AFE-B_Paste.gbp       bottom paste (SMT stencil only)
  NMR_v15_AFE-Edge_Cuts.gm1     board outline
  NMR_v15_AFE-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).

Drill files (Excellon):
  NMR_v15_AFE-PTH.drl: 550 plated holes (31 x 0.20 mm vias, 27 x 0.25 mm vias, 375 x 0.30 mm vias, 32 x 0.50 mm component holes, 38 x 1.00 mm component holes, 8 x 1.30 mm component holes, 7 x 1.50 mm component holes, 28 x 1.70 mm component holes, 4 x 3.20 mm component holes)
  NMR_v15_AFE-NPTH.drl: 0 unplated holes
  drill-report.txt: KiCad's hole report.
Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.

Formats: Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; silkscreen clipped against solder-mask openings.
         Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files.
Origin: KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of assembly/NMR_v15_AFE_CPL-JLCPCB-<side>.csv; the Gerbers and drill files share it.
Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,
and all 16 outline vertices are in the Edge.Cuts Gerber.
Dates: KiCad's export-time stamps set to 2026-10-19T00:00:00+00:00 (pcbgen.project.DATE, the board revision date) so a rebuild of the same board writes the same bytes.

DRC passed on the build that wrote this board: kicad-cli pcb drc --schematic-parity --severity-all with
zones refilled -- 0 errors, 0 warnings, 0 unconnected, 0 schematic-parity issues; ERC and the schematic-layout check also 0.
The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.
This package is bare-PCB fabrication data; the assembly files are in ../assembly/.

Board file sha256 (line endings normalised): 13840b41dd10bf9f209eb4c3c46231c2ffaa7b1604e7fe3f654f648de1fddcef
export-manifest.json holds each file's sha256.
