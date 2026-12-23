NMR probe, aux top board (NMR_Probe_Aux_Top): PCB fabrication files
Exported with KiCad 10.0.8 by pcbgen/fabrication.py.

Upload NMR_Probe_Aux_Top_Gerber_Drill.zip; it holds every file named below.

Board: 55 x 29.8 mm (outline extent), 0.8 mm thick, 4 copper layers.

Layer stack, TOP TO BOTTOM:
  NMR_Probe_Aux_Top-F_Paste.gtp       top paste (SMT stencil only)
  NMR_Probe_Aux_Top-F_Silkscreen.gto  top silkscreen
  NMR_Probe_Aux_Top-F_Mask.gts        top solder mask
  NMR_Probe_Aux_Top-F_Cu.gtl          L1 top copper (F.Cu)
  NMR_Probe_Aux_Top-In1_Cu.g1         L2 inner copper (In1.Cu)
  NMR_Probe_Aux_Top-In2_Cu.g2         L3 inner copper (In2.Cu)
  NMR_Probe_Aux_Top-B_Cu.gbl          L4 bottom copper (B.Cu)
  NMR_Probe_Aux_Top-B_Mask.gbs        bottom solder mask
  NMR_Probe_Aux_Top-B_Silkscreen.gbo  bottom silkscreen
  NMR_Probe_Aux_Top-B_Paste.gbp       bottom paste (SMT stencil only)
  NMR_Probe_Aux_Top-Edge_Cuts.gm1     board outline
  NMR_Probe_Aux_Top-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).

Drill files (Excellon):
  NMR_Probe_Aux_Top-PTH.drl: 11 plated holes (1 x 0.50 mm vias, 6 x 0.70 mm component holes, 4 x 1.00 mm component holes)
  NMR_Probe_Aux_Top-NPTH.drl: 0 unplated holes
  drill-report.txt: KiCad's hole report.
Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.

Formats: Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; silkscreen clipped against solder-mask openings.
         Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files.
Origin: KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of assembly/NMR_Probe_Aux_Top_CPL-JLCPCB-<side>.csv; the Gerbers and drill files share it.
Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,
and all 52 outline vertices are in the Edge.Cuts Gerber.
Dates: KiCad's export-time stamps set to 2026-10-19T00:00:00+00:00 (pcbgen.project.DATE, the board revision date) so a rebuild of the same board writes the same bytes.

DRC passed on the build that wrote this board: kicad-cli pcb drc --schematic-parity --severity-all with
zones refilled -- 0 errors, 0 warnings, 0 unconnected, 0 schematic-parity issues; ERC and the schematic-layout check also 0.
The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.
This package is bare-PCB fabrication data; the assembly files are in ../assembly/.

Board file sha256 (line endings normalised): 3a6f84dd92226b2390ff70d3f82830ef619fc2557d16e004411e713ad99e5d84
export-manifest.json holds each file's sha256.
