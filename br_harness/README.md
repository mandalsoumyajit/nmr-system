# Magnet measuring jig

A small 3D-printed jig that holds one bar magnet at a fixed distance from a gaussmeter's probe, so that
magnets can be compared with each other and their remanence (Br) worked out.  A Halbach magnet needs
well-matched bars, and a hand-held probe cannot tell them apart: at 11 mm from the face, 0.1 mm of extra
distance already changes the reading by about 1.5 %.  The jig sets that distance with a printed wall and a pin.

**To put it together and use it, follow the [user guide](../docs/Br_Jig_User_Guide.md).**  Why it is built this
way is in the [design notes](../docs/MAGSYS_Br_Measurement_Harness.md).

![The jig: assembled view, section, probe slot and calculated readings](../results/br_harness_views.png)

> **Status, 2026-12-27.**  The four parts have been printed and delivered.  The jig has not been assembled yet and has
> measured nothing: every reading, fit and accuracy figure here is calculated.

## What it does

* **Remanence.**  Five fixed distances give Br and the probe's true depth together; after that, one reading per magnet is enough.
* **Sorting.**  Drop a magnet in, tighten one or two screws, read, repeat.
* **Tilt.**  With the probe turned by 90 degrees, two readings show how far the magnetization leans from the magnet's axis.

It is set up for these six pieces.  Others from 4 x 5 x 6 mm to 55 x 60 x 26 mm fit the printed parts, but may need other
screws and spacers ([limits](../docs/MAGSYS_Br_Measurement_Harness.md#43-commercial-hardware-stock-parts-revised-2026-12-27)).

| Magnet | Size along the field x width x height (mm) | Used in |
|---|---|---|
| BX044 | 6.35 x 25.4 x 6.35 | v1's magnet |
| NB051-2, from the side | 6.35 x 50.8 x 6.35 | v1.5's and v2's magnets |
| NB051-2, end-on | 50.8 x 6.35 x 6.35 | the same bar size, magnetized along its length |
| M12CUSmCo cube | 12.7 x 12.7 x 12.7 | our ESR magnet |
| SmCo26 block | 12 x 50 x 12 | our ESR magnet |
| M11414BRSmCo bar | 25.4 x 6.35 x 6.35 | our ESR magnet |

## What you need

* **Gaussmeter:** MAGSYS HGM09s with its standard transverse probe, 40.10.0010.  The slot is cut for this probe's 1.3 x 3.8 mm blade
  and 11 mm handle; another probe needs other dimensions in `geometry.py`.
* **Four printed parts,** from `out/`:

  | Print | Brass inserts (M3\*4\*5) | Insert drawing |
  |---|---:|---|
  | `br_base.stl` | 1 | `br_base_inserts.pdf` |
  | `br_carriage.stl` | 5 | `br_carriage_inserts.pdf` |
  | `br_z_shelf.stl` | 2 | `br_z_shelf_inserts.pdf` |
  | `br_y_fence.stl` | 0 | none |

  We ordered them from JLC3DP in PA12-HP nylon (MJF), with the inserts fitted at the factory: upload each part's drawing
  with it.  Choose the sandblasted or dyed finish.  Do not have them painted, sanded or polished: that closes the slots or
  spoils the flat faces the magnet and carriage rest on.
* **Screws, spacers and stop pin:** the lines marked "Magnet jig" in the [Mouser](../docs/orders/Mouser_order.xlsx) and
  [McMaster](../docs/orders/McMaster_order.xlsx) lists, nylon and brass but for one stainless pin.  Nothing has to be cut or filed.
* **Plastic calipers** that read to 0.2 mm, and a plastic, brass or other non-magnetic screwdriver.

## The files

| File | What it does | Needs |
|---|---|---|
| `geometry.py` | Every dimension, and the magnets | |
| `fit_br.py` | The field of a bar magnet, the Br and tilt calculations, and an untried USB reader for the gaussmeter.  Run it for a table of expected readings | `numpy`, `scipy`; `pyserial` for USB |
| `build_harness.py` | Builds the parts and the assembly into `out/` (STEP and STL) | `build123d` |
| `check_harness.py` | 93 checks: fits, contacts, stops, inserts, engraving | `build123d`, `trimesh`, `rtree` |
| `check_walls.py` | Wall thickness of the four parts, 0.9 mm or more everywhere | `trimesh`, `rtree`, `scipy` |
| `insert_drawing.py` | The insert drawings for the print order | `build123d`, `matplotlib` |
| `render_harness.py` | The picture above | `matplotlib` |

Run them from the repository's top folder, for example `python br_harness\check_harness.py`.  After changing a dimension, run
build, both checks, both drawings and then `python -m pytest tests\test_br_harness.py`, in that order.  The results are
in `results/br_harness_fit.json` and `results/br_harness_walls.json`.
