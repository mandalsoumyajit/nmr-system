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
  `nmr_v1` and `nmr_v2` with the same bytes, which the test suite asserts.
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
in KiCad as it did (its footprint table points at `kicad/libraries` by absolute path).  The fit checks
filed as evidence were run with the CAD environment:
`python magnet_holder/check_fit.py` (and `base/check_fit.py`,
`magnet_holder/check_fit_rev4.py`), their output kept in `%TEMP%\nmr_checks\`.

## The libraries

### `nmr_v1`: the system that was fabricated

Four K&J BX044-N52 bars in a printed Halbach holder (B0 429.6 mT, f0 18.29 MHz).  The boards'
fabrication and assembly packages were exported on 2026-10-20 and 21 (JLCPCB's assembly order record is
dated 10-21 and is not filed: it holds a contact's details) and the printed parts' on 10-22; every
design file is unchanged since.

| Cell | What | Views |
|---|---|---|
| `nmr_system` | the top: uses every cell below | doc, procurement |
| `halbach_magnet` | the four-bar dipole and its B0 model | model, results, doc |
| `magnet_holder` | the printed PA12 holder | source, cad, drawing, checks |
| `system_base` | the two-tile printed base plate | source, cad, drawing, checks |
| `afe_board` | AFE rev 3: transmitter, receiver, gradient driver, AD3 interface | kicad, checks, fabrication, assembly, drawing |
| `probe_main` | the coil, its match at 18.29 MHz, duplexer, z gradient | kicad, checks, fabrication, assembly, drawing |
| `probe_aux_top` | the probe's top auxiliary board | kicad, checks, fabrication, assembly, drawing |
| `board_generator` | the generator of all three boards, and its gate | source, checks |
| `kicad_libraries` | NMR_Custom footprints and symbols | library |
| `firmware` | `nmr_ad3`, the AD3 host software, bench-tested | firmware, tools, checks, results, doc |

### `nmr_v2`: the eight-bar redesign (designed, not built)

Eight 1/4 x 1/4 x 2 in N45 bars on two radii in an aluminium holder (B0 387.5 mT, f0 16.50 MHz,
1,657 ppm over the water), a thermostat, and a laminated 3-D gradient stack in the holder's
plus-shaped slot.

| Cell | What | Views |
|---|---|---|
| `nmr_system` | the top, and what v2 does not have yet (`pending`) | doc |
| `halbach_magnet` | the eight-bar ring and its models | model, results, doc |
| `magnet_holder` | the wire-EDM aluminium body and PA12 end plates (167 checks pass) | source, cad, drawing, checks |
| `thermostat` | heaters, fan, NTC and loop, modelled | model, results |
| `gradient_stack` | Gz, Gx, Gy on three boards, cut into traces, design-rule checked | model, results, doc |
| `firmware` | v1's, the same bytes, run at f0 = 16.50 MHz | firmware, tools, checks, results, doc |

Pending in `nmr_v2/nmr_system`: the RF coil board and the match at 16.50 MHz, the gradient stack as
KiCad projects, three gradient drivers, the base plate's inserts for the v2 feet, the thermostat's
hardware and loop, and the firmware's gradient channels and pre-emphasis.
