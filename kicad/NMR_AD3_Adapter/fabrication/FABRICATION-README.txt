NMR_AD3_Adapter (NMR_AD3_Adapter): PCB fabrication files
Exported with KiCad 10.0.8 by pcbgen/fabrication.py.

Upload NMR_AD3_Adapter_Gerber_Drill.zip; it holds every file named below.

Board: 60 x 60 mm (outline extent), 1.6 mm thick, 4 copper layers.

Layer stack, TOP TO BOTTOM:
  NMR_AD3_Adapter-F_Paste.gtp       top paste (SMT stencil only)
  NMR_AD3_Adapter-F_Silkscreen.gto  top silkscreen
  NMR_AD3_Adapter-F_Mask.gts        top solder mask
  NMR_AD3_Adapter-F_Cu.gtl          L1 top copper (F.Cu; zones: GND_AD3)
  NMR_AD3_Adapter-In1_Cu.g1         L2 inner copper (In1.Cu; zones: GND_AD3)
  NMR_AD3_Adapter-In2_Cu.g2         L3 inner copper (In2.Cu; zones: GND_AD3)
  NMR_AD3_Adapter-B_Cu.gbl          L4 bottom copper (B.Cu; zones: GND_AD3)
  NMR_AD3_Adapter-B_Mask.gbs        bottom solder mask
  NMR_AD3_Adapter-B_Silkscreen.gbo  bottom silkscreen
  NMR_AD3_Adapter-B_Paste.gbp       bottom paste (SMT stencil only)
  NMR_AD3_Adapter-Edge_Cuts.gm1     board outline
  NMR_AD3_Adapter-job.gbrjob: the Gerber job file (each file's function, the board size and thickness).

Drill files (Excellon):
  NMR_AD3_Adapter-PTH.drl: 228 plated holes (101 x 0.30 mm vias, 2 x 0.40 mm vias, 32 x 0.50 mm component holes, 8 x 0.89 mm component holes, 73 x 1.00 mm component holes, 8 x 2.01 mm component holes, 4 x 3.20 mm component holes)
  NMR_AD3_Adapter-NPTH.drl: 0 unplated holes
  drill-report.txt: KiCad's hole report.
Hole diameters are finished-hole design targets; the fab applies its plating/tool compensation.

Formats: Gerber X2, metric (mm), format 4.6, absolute, leading zeros omitted; silkscreen clipped against solder-mask openings.
         Excellon, metric (mm), decimal, absolute, unmirrored, PTH and NPTH in separate files.
Origin: KiCad absolute origin, +Y up (Y negative), NOT the drill/place file origin: the frame of assembly/NMR_AD3_Adapter_CPL-JLCPCB-<side>.csv; the Gerbers and drill files share it.
Checked: every board hole is in the drill files at (x, -y), the drill counts by diameter are the board's,
and all 16 outline vertices are in the Edge.Cuts Gerber.
Dates: KiCad's export-time stamps set to 2026-10-19T00:00:00+00:00 (pcbgen.project.DATE, the board revision date) so a rebuild of the same board writes the same bytes.

DRC passed on the build that wrote this board: kicad-cli pcb drc --schematic-parity --severity-all with
zones refilled -- 0 errors, 1 warnings, 0 unconnected, 0 schematic-parity issues; ERC and the schematic-layout check also 0.
The paste layers are for JLCPCB's SMT stencil; a bare-board order ignores them.
This package is bare-PCB fabrication data; the assembly files are in ../assembly/.

Board file sha256 (line endings normalised): 7ab796453bb5fc97e5f05dbef20407e9739ffe5442d696ea9f32e1e2fc000a05
export-manifest.json holds each file's sha256.
