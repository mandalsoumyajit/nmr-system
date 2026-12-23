NMR probe, main board (NMR_Probe_Main): PCB fabrication files
Exported with KiCad 10.0.8 by pcbgen/fabrication.py.

Upload NMR_Probe_Main_Gerber_Drill.zip; it holds every file named below.

Board: 96 x 36 mm (outline extent), 0.8 mm thick, 4 copper layers.

Layer stack, TOP TO BOTTOM:
  NMR_Probe_Main-F_Paste.gtp       top paste (SMT stencil only)
  NMR_Probe_Main-F_Silkscreen.gto  top silkscreen
  NMR_Probe_Main-F_Mask.gts        top solder mask
  NMR_Probe_Main-F_Cu.gtl          L1 top copper (F.Cu; zones: GND_AFE)
  NMR_Probe_Main-In1_Cu.g1         L2 inner copper (In1.Cu; zones: GND_AFE)
  NMR_Probe_Main-In2_Cu.g2         L3 inner copper (In2.Cu; zones: +12V_AFE, -12V_AFE)
  NMR_Probe_Main-B_Cu.gbl          L4 bottom copper (B.Cu; zones: +5V_AFE)
  NMR_Probe_Main-B_Mask.gbs        bottom solder mask
  NMR_Probe_Main-B_Silkscreen.gbo  bottom silkscreen
  NMR_Probe_Main-B_Paste.gbp       bottom paste (SMT stencil only)
  NMR_Probe_Main-Edge_Cuts.gm1     board outline
  NMR_Probe_Main-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).

Drill files (Excellon):
  NMR_Probe_Main-PTH.drl: 164 plated holes (10 x 0.20 mm vias, 7 x 0.25 mm vias, 69 x 0.30 mm vias, 32 x 0.40 mm component holes, 2 x 0.40 mm vias, 5 x 0.50 mm vias, 6 x 0.70 mm component holes, 12 x 1.00 mm component holes, 2 x 1.30 mm component holes, 3 x 1.50 mm component holes, 12 x 1.70 mm component holes, 4 x 2.20 mm component holes)
  NMR_Probe_Main-NPTH.drl: 0 unplated holes
  drill-report.txt: KiCad's hole report.
Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.

Formats: Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; silkscreen clipped against solder-mask openings.
         Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files.
Origin: KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of assembly/NMR_Probe_Main_CPL-JLCPCB-<side>.csv; the Gerbers and drill files share it.
Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,
and all 32 outline vertices are in the Edge.Cuts Gerber.
Dates: KiCad's export-time stamps set to 2026-10-19T00:00:00+00:00 (pcbgen.project.DATE, the board revision date) so a rebuild of the same board writes the same bytes.

DRC passed on the build that wrote this board: kicad-cli pcb drc --schematic-parity --severity-all with
zones refilled -- 0 errors, 0 warnings, 0 unconnected, 0 schematic-parity issues; ERC and the schematic-layout check also 0.
The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.
This package is bare-PCB fabrication data; the assembly files are in ../assembly/.

Board file sha256 (line endings normalised): 31ceec344cc06b6cfb3dbcb5774449be2a5fe9ec569303ca6d729dd2be2ef2cd
export-manifest.json holds each file's sha256.
