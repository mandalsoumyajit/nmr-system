# The v2 base: four printed tiles

![The v2 base from above, from the side and from below](../results/base_v2_layout.png)

The base holds the AD3, its BNC adapter, the AFE v2, the probe, the rev-4 magnet and the thermostat's fan.  It is
v1's design ([Minimal_RF_Frontend_Analysis.md](Minimal_RF_Frontend_Analysis.md) section 13) with v2's parts on
it: a 3 mm skin on 3 mm ribs, 12 mm deep, in SLA resin with JLC3DP's brass inserts.  `base_v2/geometry.py` reads
every hole from the v2 board files and `magnet_holder/geometry_rev4.py`.  **Designed and checked in CAD; not printed.**

## The tiles

| Tile | Carries | Size (mm) | Resin | Inserts |
|---|---|---|---|---|
| A | AD3, adapter, the AFE's upper left | 242 x 114 x 29 | 143 cm3 | 2 |
| B | the AFE's upper right, probe, magnet | 243 x 98 x 15 | 126 cm3 | 5 |
| C | the AFE's lower half | 144 x 101 x 12 | 60 cm3 | 2 |
| D | the fan | 69 x 101 x 12 | 40 cm3 | 6 |
| Fan stand | a 60 mm fan | 64 x 31 x 65 | 14 cm3 | none |

The AFE v2 is 186 mm deep, twice v1's.  Two tiles would each have been over 200 mm wide, and wide thin plates warp;
four keep close to the sizes JLC3DP printed for v1, and the AFE's board spans the joints under it.

Nine M3 x 16 screws join them.  Each goes together in the fingers with its washers and nut, drops into a slot
from the underside, and turns with a 2.5 mm hex key; blocks hold the nut (v1's section 13.2).

## Heights

* **The probe: 15 mm standoffs on 3.2 mm printed pads.**  The holder's axis height was worked out for 18 mm
  standoffs and a 0.8 mm board, but v2's main board is 0.6 mm.  On 18 mm the coil would sit 0.2 mm low, and the
  gradient stack has only 0.15 mm of room in the holder's slot.  Its underside belongs 18.2 mm up.
  * JLC3DP prints to +-0.2 mm, no better than that room.  Measure each pad against the magnet's seat before
    assembly; sand a high one, shim a low one, and slide the stack in without force.
* **The AFE and the adapter: 10 mm standoffs**, the parts v1 was built with.  **The AD3 stands on two 2 mm printed
  rails**, which replace v1's rubber discs.

## Cables

The AFE and the probe face each other, so all five cables run straight across the 15 mm gap: three coax loops of
about 69 mm (one 100 mm SMA jumper each), the control ribbon (27 mm) and the Micro-Fit cable (37 mm).

## The fan

It stands on its own tile and blows across the magnet.  Its motor contains magnets and steel, so it starts 50 mm
from the holder.  Slots in its foot and three rows of inserts let it move back to 99 mm.

1. Watch the NMR frequency and switch the fan on and off.
2. If the frequency moves, slide the fan back and try again.

**Measure the fan before printing the stand.**  It is drawn for a 60 x 60 x 25 mm, 12 V, 4-wire fan with holes on a
50 mm square.  Those are the usual dimensions, not taken from a data sheet.  The lead to `J_FAN`, on the AFE's far
side, needs about 450 mm.

## Hardware

| Where | Qty | Part |
|---|---|---|
| Joints | 9 + 18 + 9 | M3 x 16 socket-head screws, washers, nuts.  The two on tile D are 31 mm from the holder: brass, titanium or nylon, not steel |
| AFE | 4 + 4 | M3 x 10+6 brass standoffs, M3 x 6 screws |
| Adapter | 2 + 2 | M3 x 10 brass standoffs, M3 x 6 screws |
| Probe | 5 + 5 + 5 | M2 x 15 brass standoffs, M2 x 12 pan heads from below, M2 x 5 on top |
| Holder | 4 | M3 x 10 brass or nylon, with washers |
| Fan's foot | 2 | M3 x 10 brass or nylon, with washers |
| Fan to its stand | 4 | M3 brass or nylon; the length depends on the fan |
| AD3 push | 1 | M3 x 20 nylon |

**Bolt the tiles together before the magnet goes on.**  The hex key is steel, and tile D's screws are close to where
the magnet stands.

## Checks

`base_v2/check_fit.py` tests the built parts against everything that stands on them: 367 of 367 pass
(`results/base_v2_fit.json`).  Some must fail, and do: the holder 0.05 mm low, a nut turned 20 degrees.  Sections at six
heights show no wall under 0.8 mm.  `tools/wall_check.py`, which scans each STL from 400,000 points as JLC3DP's review
does, finds none in the four tiles or the fan's stand either (2026-12-23).

Two faults it caught in the first version are fixed: a fan insert blocked the hex key for one of tile D's screws, and
an engraved line ran 0.5 mm from tile A's edge.

Not checked:

* The holder's heat loss into the plate, which the thermostat's model leaves out.
* What section 13.4 of v1's write-up assumes about the AD3 and the adapter.  v1's build shows whether they hold.

## Rebuilding it

```
python base_v2\build_base.py             # CAD Python (build123d): base_v2/out/
python base_v2\check_fit.py
python tools\wall_check.py base_v2\out\base_tile_v2_A.stl    # and the other four; needs trimesh and rtree
python base_v2\render_base.py section
python base_v2\render_base.py            # matplotlib: the picture, and each tile's insert drawing for the order
```
