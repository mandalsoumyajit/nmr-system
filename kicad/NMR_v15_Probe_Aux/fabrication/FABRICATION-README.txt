NMR probe v1.5, aux top board (NMR_v15_Probe_Aux): PCB fabrication files
Exported with KiCad 10.0.6 by pcbgen/fabrication.py.

Upload NMR_v15_Probe_Aux_Gerber_Drill.zip; it holds every file named below.

Board: 72 x 29.8 mm (outline extent), 0.8 mm thick, 4 copper layers.

Layer stack, TOP TO BOTTOM:
  NMR_v15_Probe_Aux-F_Paste.gtp       top paste (SMT stencil only)
  NMR_v15_Probe_Aux-F_Silkscreen.gto  top silkscreen
  NMR_v15_Probe_Aux-F_Mask.gts        top solder mask
  NMR_v15_Probe_Aux-F_Cu.gtl          L1 top copper (F.Cu)
  NMR_v15_Probe_Aux-In1_Cu.g1         L2 inner copper (In1.Cu)
  NMR_v15_Probe_Aux-In2_Cu.g2         L3 inner copper (In2.Cu)
  NMR_v15_Probe_Aux-B_Cu.gbl          L4 bottom copper (B.Cu)
  NMR_v15_Probe_Aux-B_Mask.gbs        bottom solder mask
  NMR_v15_Probe_Aux-B_Silkscreen.gbo  bottom silkscreen
  NMR_v15_Probe_Aux-B_Paste.gbp       bottom paste (SMT stencil only)
  NMR_v15_Probe_Aux-Edge_Cuts.gm1     board outline
  NMR_v15_Probe_Aux-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).

Drill files (Excellon):
  NMR_v15_Probe_Aux-PTH.drl: 23 plated holes (3 x 0.30 mm component holes, 16 x 0.50 mm component holes, 2 x 0.70 mm component holes, 2 x 2.70 mm component holes)
  NMR_v15_Probe_Aux-NPTH.drl: 1 unplated holes (1 x 2.70 mm component holes)
  drill-report.txt: KiCad's hole report.
Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.

Formats: Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; silkscreen clipped against solder-mask openings.
         Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files.
Origin: KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of assembly/NMR_v15_Probe_Aux_CPL-JLCPCB-<side>.csv; the Gerbers and drill files share it.
Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,
and all 40 outline vertices are in the Edge.Cuts Gerber.
Dates: KiCad's export-time stamps set to 2026-10-19T00:00:00+00:00 (pcbgen.project.DATE, the board revision date) so a rebuild of the same board writes the same bytes.

DRC passed on the build that wrote this board: kicad-cli pcb drc --schematic-parity --severity-all with
zones refilled -- 0 errors, 0 warnings, 0 unconnected, 0 schematic-parity issues; ERC and the schematic-layout check also 0.
The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.
This package is bare-PCB fabrication data; the assembly files are in ../assembly/.

Board file sha256 (line endings normalised): 3ab12bfde8f14e5be1eb13f0f7157498a8c25a45bba3ce969de0326d9b244d7c
export-manifest.json holds each file's sha256.
