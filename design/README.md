# The design database

The finished, self-consistent versions of the system are archived here: each design's records in git
under `design/`, its bytes in `design_store/`, joined by md5.  The work directories (`kicad/`,
`magnet_holder/`, `base/`, `gradients/`, `nmr_ad3/`, ...) are where design goes on and are never
treated as the record; every attempt that was not filed stays there and is listed in
[ATTEMPTS.md](ATTEMPTS.md).

## The model

The same as the spec2si repositories' (ADR 0003 in `spec2si-tsmc65`, adopted in `spec2si-tsmc28`):

* **Identity is library / cell / view.**  A library is one system generation; a cell name repeats
  across libraries and means a different design in each; a view is one kind of file of that design.
* **A part carried over unchanged appears in both libraries with ONE md5.**  The firmware is filed in
  `nmr_v1` and `nmr_v2` with the same bytes but for what has changed since (first `nmr_ad3/prep.py`,
  its split sequences' DigitalOut timer; `tests/test_designdb.py` lists them all), which the test
  suite asserts.  v1's firmware stays bound to its bench-tested views; v2's is bound to its latest
  re-spin (`firmware_r6` / `checks_r6`).
* **Nothing filed is edited.**  `file_cell` refuses to change a filed view's bytes; a re-spin is a new
  view (and binding it, a deliberate edit of `bound`).
* **A bill of materials is fully qualified** (`nmr_v1/afe_board`), with no search order.
* **Every byte is checked**: `python -m designdb check` refuses a file whose md5 does not match, a
  view type with no bound view, a BOM entry that does not resolve, a file in the store no record
  claims, and an order record with personal details.
* **Provenance.**  Every file records the work file it came from and the commit that last changed it;
  filing refuses an untracked or uncommitted origin.

Unlike spec2si's, the store is inside the repository.  It holds each file as COMMITTED (its git blob,
not this checkout's line endings) and `.gitattributes` keeps it byte for byte (`-text`), so the md5s
hold on any checkout; and since git keeps identical bytes once, archiving an unchanged work file costs
the repository nothing.

```
design/<library>/lib.json                 the generation: project, status, note
design/<library>/<cell>/cell.json         views (files: path, md5, bytes, origin, commit), bound, bom, pending
design_store/<library>/<cell>/<view>/...  the bytes, each at its origin's repository path
```

View types: `source`, `model`, `results`, `doc`, `cad`, `drawing`, `kicad`, `checks`, `fabrication`,
`assembly`, `library`, `firmware`, `tools`, `procurement` (`designdb/db.py VIEW_TYPES`).

## Commands

```
python -m designdb check              # every record against its bytes, BOM, bindings
python -m designdb list               # libraries, cells, views, BOMs, what is pending
python -m designdb file               # the filing recipe (designdb/file_designs.py)
python -m designdb restore nmr_v1/nmr_system <dir> --deep    # the whole fabricated system, as filed
python -m pytest tests/test_designdb.py
```

`restore` writes a cell's bound views at their original repository paths, so a restored board opens
in KiCad as it did (its library tables point at `kicad/libraries`).  The fit checks
filed as evidence were run with the CAD environment:
`python magnet_holder/check_fit.py` (and `base/check_fit.py`,
`magnet_holder/check_fit_rev4.py`), their output kept in `%TEMP%\nmr_checks\`.
Only a new view needs its log there: once filed, a log is read from the store when that folder has
been cleared.

## The libraries

### `nmr_v1`: the system that was fabricated

Four K&J BX044-N52 bars in a printed Halbach holder (B0 429.6 mT, f0 18.29 MHz).  The boards'
fabrication and assembly packages were exported on 2026-10-20 and 21 (JLCPCB's assembly order record is
dated 10-21 and is not filed: it holds a contact's details) and the printed parts' on 10-22; the
records hold those bytes.  The generator (`pcbgen`) has since moved on for the AFE v2 and the build
rewrote the three boards' work files (2026-11-03): their copper is unchanged, track by track, and
they were not re-filed for it.  The AFE was re-spun as **rev 4** for its reorder (2026-11-07: the
gradient bridge logic moved to +3V3_AD3, an input capacitor for the +5 V LT3042;
`docs/Minimal_RF_Frontend_Analysis.md` section 12.8): `afe_board` gained `kicad_r2`, `checks_r2`,
`fabrication_r2`, `assembly_r2` and `drawing_r2`, `board_generator` `source_r2` and `nmr_system`
`doc_r2`, all bound; rev 3's views, the bytes JLCPCB first made, stay filed, unbound.  The reorder
package was `afe_board`'s `fabrication_r2` and `assembly_r2`.  On 2026-12-23 the AFE and the probe's main
board gained **thermal reliefs** for hand soldering (section 12.9), every track, via and part unchanged:
AFE rev 4.1 is `afe_board`'s `_r3` views, probe main rev 3.1 is `probe_main`'s `_r2` views, with
`source_r3`, `doc_r3` and `procurement_r2`.  The same day AFE rev 4.2 gained a power LED on each battery
rail (`_r4`; section 12.10), AFE rev 4.3 and probe main rev 3.2 longer transformer pads (`_r5` and `_r3`;
section 12.11), and probe main rev 3.3 the right label on pin 8 (`_r4`; section 12.12).  **AFE rev 4.1 to
4.3 and probe main rev 3.1 to 3.3 are not yet fabricated**: the boards on the bench are earlier views,
which stay filed, unbound.  The aux board has not changed: its record keeps the fabricated bytes.  Its
work files and the AFE's have been rebuilt since they were filed; compared on 2026-12-25, every track,
via, pad, drill and label is the same (`designdb/file_designs.py` says what differs).

On 2026-12-23 the magnet holder gained the insertion guide and the base its drop-in joint, and on
2026-12-25 `halbach_magnet` gained the static gradient (`model_r4`, `results_r2`, `doc_r6`).  On 2026-12-26 `board_generator`
was re-filed (`source_r9`) for its wall check alone.  The bound
views, earlier ones staying filed:

| Cell | What | Views |
|---|---|---|
| `nmr_system` | the top: uses every cell below; the build guide and the write-ups | doc_r9, procurement_r3 |
| `halbach_magnet` | the four-bar dipole, its B0 model and its static gradient models | model_r4, results_r2, doc_r6 |
| `magnet_holder` | the printed PA12 holder, with ears for the insertion guide, and the guide; not yet printed (the holder in use is the first `cad`) | source_r3, cad_r3, drawing_r3, checks_r3, guide_cad_r2, guide_drawing_r2, guide_results, guide_checks_r2 |
| `system_base` | the two-tile printed base plate, with a drop-in joint; not yet printed (the tiles in use are the first `cad`) | source_r2, cad_r2, drawing_r2, checks_r2 |
| `afe_board` | AFE rev 4.3, not yet fabricated: transmitter, receiver, gradient driver, AD3 interface | kicad_r5, checks_r5, fabrication_r5, assembly_r5, drawing_r5 |
| `probe_main` | rev 3.3, not yet fabricated: the coil, its match at 18.29 MHz, duplexer, z gradient | kicad_r4, checks_r4, fabrication_r4, assembly_r4, drawing_r4 |
| `probe_aux_top` | the probe's top auxiliary board, as fabricated | kicad, checks, fabrication, assembly, drawing |
| `board_generator` | the generator of all three boards, and its gate | source_r9, checks |
| `kicad_libraries` | NMR_Custom footprints and symbols | library_r4 |
| `firmware` | `nmr_ad3`, the AD3 host software, as bench-tested on 2026-10-20 | firmware, tools, checks, results, doc |

### `nmr_v2`: the eight-bar redesign (designed, not built)

Eight 1/4 x 1/4 x 2 in N45 bars on two radii in an aluminium holder (B0 387.5 mT, f0 16.50 MHz,
1,657 ppm over the water), a thermostat, a laminated 3-D gradient stack in the holder's plus-shaped
slot, and the four probe boards that carry it and the RF coil, laid out and checked (2026-11-02).
The AFE v2's schematic is drawn and checked (2026-11-02), and its board laid out and routed on six
layers: DRC 0 errors, 0 unconnected, parity 0 (2026-11-03).

| Cell | What | Views |
|---|---|---|
| `nmr_system` | the top, and what v2 does not have yet (`pending`); its write-ups include the base and the AFE v2: controller, drivers, RF, layout | doc_r14 |
| `halbach_magnet` | the eight-bar ring and its models | model_r3, results, doc_r7 |
| `magnet_holder` | the wire-EDM aluminium body and PA12 end plates (167 checks pass); brass set screws on polyurethane pads clamp the diagonal bars; the PA12 assembly jig (64 checks pass) | source_r6, cad, drawing, checks, jig_cad_r2, jig_drawing_r2, jig_results, jig_checks_r2 |
| `thermostat` | heaters, fan, NTC and loop, modelled | model_r2, results |
| `gradient_stack` | Gz, Gx, Gy on three boards: traces, board elements and links, the laid-out field (Gz 4.61, Gx 4.20, Gy 4.42 %) | model_r3, results_r2, doc_r3 |
| `probe_main` | board 1 below the coil: the coil and match at 16.50 MHz, duplexer, bottom Gz, chokes, the AFE interface on its rear edge; thermal reliefs, and longer balun and trimmer pads, for hand soldering | kicad_r4, checks_r4, drawing_r4 |
| `probe_aux` | board 1 above the coil: the top Gz, the stacking headers | kicad, checks, drawing |
| `grad_x`, `grad_y` | boards 2x and 2y: the Gx and Gy windings | kicad, checks, drawing |
| `afe` | the AFE v2: controller, three voltage-mode gradient drivers, v1's RF with the receiver retuned to 16.50 MHz, laid out and routed on six layers; power LEDs, thermal reliefs and longer transformer pads; the drivers' and receiver's simulations | kicad_r4, checks_r4, drawing_r4, model, results |
| `system_base` | the four-tile printed base and the fan's stand (367 fit checks); not printed | source, cad, drawing, checks |
| `board_generator` | `generate_kicad_v2.py`, `probe_v2_boards.py`, the interface sketch, the AFE v2's schematic and layout (`afe_v2_schematic.py`, `afe_v2_layout.py`), and `pcbgen` as it now is | source_r11 |
| `kicad_libraries` | NMR_Custom (v1's bytes), NMR_v2 (the winding elements, the M2 slot, the trimmer with longer pads, the v2 symbols and the AFE v2's parts) and NMR_v2_AFE | library_r7 |
| `firmware` | v1's, run at f0 = 16.50 MHz, with split sequences timed by DigitalOut (v2's W2 is the gradient drivers' carrier), and what the host software gained since: T1 on water, the room thermometer, W1's gate and DIO12's hold | firmware_r6, tools_r2, checks_r6, results, doc_r6 |

`gradient_stack` and `nmr_system` were re-filed on 2026-11-02 as new views (`model_r2`, `results_r2`,
`doc_r2`), bound in place of the 2026-11-01 ones, which stay filed.  Later the same day the AFE v2's
work changed more of v2's files, so `halbach_magnet` (`doc_r2`), `gradient_stack` and `nmr_system`
(`doc_r3`), `board_generator` (`source_r2`), `kicad_libraries` (`library_r2`) and `firmware`
(`firmware_r2`, `checks_r2`) were re-filed again; every earlier view stays filed, unbound.  The bound
files behind their work files are all v1's, on purpose: `firmware` (kept as bench-tested),
`probe_aux_top` (kept as fabricated) and `afe_board` (rebuilt since, the same board).  Drawing the AFE v2's drivers and RF then re-filed `board_generator` (`source_r3`),
`kicad_libraries` (`library_r3`) and `nmr_system` (`doc_r4`) and added the `afe` cell.  Laying the
AFE v2 out (2026-11-03) re-filed `afe` (`kicad_r2`, `checks_r2`, `drawing_r2`), `board_generator`
(`source_r4`, which now carries `pcbgen`) and `nmr_system` (`doc_r5`).  Choosing the holder's
diagonal clamps (brass set screws on polyurethane pads, 2026-11-03) re-filed `halbach_magnet`
(`doc_r3`), `magnet_holder` (`source_r2`), `thermostat` (`model_r2`), `gradient_stack` (`model_r3`)
and `nmr_system` (`doc_r6`): the write-up and `geometry_rev4.py`'s comments changed, not the CAD.
Drafting the assembly jig (2026-11-03) re-filed `halbach_magnet` (`doc_r4`), `magnet_holder`
(`source_r3`, and the new `jig_cad`, `jig_drawing`, `jig_results` and `jig_checks`) and `nmr_system`
(`doc_r7`); the holder's own files are unchanged.  Since then, to 2026-12-25: `afe` (`_r3` power LEDs,
`_r4` thermal reliefs and longer transformer pads), `probe_main` (`_r2` longer balun pads, `_r3` thermal
reliefs, `_r4` longer trimmer pads), the new `system_base`, the host software (`firmware_r6`), and the
sources, libraries and write-ups that go with them.  On 2026-12-26 the insertion guide lost its thin
walls: `magnet_holder` (`source_r6`, `jig_cad_r2`, `jig_drawing_r2`, `jig_checks_r2`),
`halbach_magnet` (`doc_r7`) and `nmr_system` (`doc_r14`).  The comments in `designdb/file_designs.py` say why
each view was re-filed.

Pending in `nmr_v2/nmr_system`: the probe boards' fabrication and assembly packages; the AFE v2's
packages (its board is laid out and routed; the CONFIRM values, the six-layer cost and the
Micro-Fit's current rating remain, `docs/AFE_v2_Controller.md` sections 11 and 13); the base's
print, and its fan's measured dimensions; the thermostat's hardware and loop; and the firmware's gradient channels, pre-emphasis
and W2 as the drivers' carrier.
