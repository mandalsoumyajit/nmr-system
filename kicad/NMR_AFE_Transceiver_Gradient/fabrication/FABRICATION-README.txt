NMR AFE (transceiver and gradient driver) (NMR_AFE_Transceiver_Gradient): PCB fabrication files
Exported with KiCad 10.0.8 by pcbgen/fabrication.py.

Upload NMR_AFE_Transceiver_Gradient_Gerber_Drill.zip; it holds every file named below.

Board: 134 x 92 mm (outline extent), 1.6 mm thick, 4 copper layers.

Layer stack, TOP TO BOTTOM:
  NMR_AFE_Transceiver_Gradient-F_Paste.gtp       top paste (SMT stencil only)
  NMR_AFE_Transceiver_Gradient-F_Silkscreen.gto  top silkscreen
  NMR_AFE_Transceiver_Gradient-F_Mask.gts        top solder mask
  NMR_AFE_Transceiver_Gradient-F_Cu.gtl          L1 top copper (F.Cu; zones: GND_AD3, GND_AFE)
  NMR_AFE_Transceiver_Gradient-In1_Cu.g1         L2 inner copper (In1.Cu; zones: GND_AD3, GND_AFE)
  NMR_AFE_Transceiver_Gradient-In2_Cu.g2         L3 inner copper (In2.Cu; zones: +10V_LT3042, +12V_AFE, +12V_GRAD, +3V3_AD3, +5V_AD3, +5V_AFE, -5V_AD3)
  NMR_AFE_Transceiver_Gradient-B_Cu.gbl          L4 bottom copper (B.Cu; zones: -12V_AFE, GND_AD3)
  NMR_AFE_Transceiver_Gradient-B_Mask.gbs        bottom solder mask
  NMR_AFE_Transceiver_Gradient-B_Silkscreen.gbo  bottom silkscreen
  NMR_AFE_Transceiver_Gradient-B_Paste.gbp       bottom paste (SMT stencil only)
  NMR_AFE_Transceiver_Gradient-Edge_Cuts.gm1     board outline
  NMR_AFE_Transceiver_Gradient-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).

Drill files (Excellon):
  NMR_AFE_Transceiver_Gradient-PTH.drl: 561 plated holes (57 x 0.20 mm vias, 27 x 0.25 mm vias, 356 x 0.30 mm vias, 32 x 0.50 mm component holes, 3 x 0.50 mm vias, 38 x 1.00 mm component holes, 7 x 1.30 mm component holes, 7 x 1.50 mm component holes, 28 x 1.70 mm component holes, 2 x 2.40 mm component holes, 4 x 3.20 mm component holes)
  NMR_AFE_Transceiver_Gradient-NPTH.drl: 0 unplated holes
  drill-report.txt: KiCad's hole report.
Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.

Formats: Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; silkscreen clipped against solder-mask openings.
         Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files.
Origin: KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of assembly/NMR_AFE_Transceiver_Gradient_CPL-JLCPCB-<side>.csv; the Gerbers and drill files share it.
Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,
and all 16 outline vertices are in the Edge.Cuts Gerber.
Dates: KiCad's export-time stamps set to 2026-10-19T00:00:00+00:00 (pcbgen.project.DATE, the board revision date) so a rebuild of the same board writes the same bytes.

DRC passed on the build that wrote this board: kicad-cli pcb drc --schematic-parity --severity-all with
zones refilled -- 0 errors, 0 warnings, 0 unconnected, 0 schematic-parity issues; ERC and the schematic-layout check also 0.
Put in the order notes: the pads of U_HBA and U_HBB are SOLDER-MASK DEFINED, on purpose (the copper is
0.0375 mm larger than the mask opening all round).  Do not enlarge their mask openings.  ENIG finish, not HASL;
solder mask 25 um thick at most; vias beside these chips tented; stencil 0.1 mm, laser cut.

The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.
This package is bare-PCB fabrication data; the assembly files are in ../assembly/.

Board file sha256 (line endings normalised): 4eb4a861a670753307b602c0496da847fa7a30724b2301eda33177b5a267fe87
export-manifest.json holds each file's sha256.
