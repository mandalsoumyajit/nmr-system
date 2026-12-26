# v1.5: v2's eight bars in a printed nylon holder, on v1's electronics

![Cross-section, side view, jig and loading face](../results/magnet_v15_holder.png)

v1.5 sits between v1 and v2.  It keeps v1's AFE, software, RF coil and tile A, and replaces the magnet, the two probe
boards and tile B.  **It is designed and checked in software only: nothing has been made, and nothing here is measured
unless it says so.**

| | v1 | v1.5 |
|---|---|---|
| Magnet | four 1/4 x 1/4 x 1 in bars | eight 1/4 x 1/4 x 2 in N45 bars (ten in hand) |
| Holder | printed nylon | printed nylon |
| Frequency | 17.46 MHz, measured | 17.5 MHz expected (18.3 on paper; v1 was drawn for 18.29) |
| Median field gradient in the sample, same placement errors | 3.5 T/m | 0.8 T/m |
| Gradient coil | three thin turns a board, 88 mT/m per ampere | one target-field winding a board, 180 mT/m per ampere |
| Heat in the coil at 0.4 T/m | 18.3 W | 5.5 W |
| Boards joined by | a 2 x 2 header, soldered through | two brass spacers that carry the current, and a third |

"Same placement errors" is 0.1 mm at each end of each bar, 2 % in strength and 1 degree; v1's own measured gradient was
about 2.2 T/m.  With 0.05 mm, 1 % and 1 degree, v1.5 gives 0.5 T/m.  The eight-bar ring is still limited by how well the
bars are placed, not by its design: perfect bars would give 0.21 T/m.

## Can the holder stay nylon?  Yes

v2 chose aluminium for two reasons, and neither applies here.  Its field had to stay uniform enough for
frequency-encoded imaging, and the slot for its three-gradient stack leaves a wall of only 0.9 mm in front of the bars.
v1.5's bore is a plain rectangle, and its bars rest on thick material on the side the field pushes them.

`magnet_holder/model_v15_stiffness.py` puts the full magnetic forces (57 N on the axial bars; 30 N and a 0.23 N m twist
on the diagonal ones) on a finite-element model of the cross-section:

| | At once | After years (assumed) |
|---|---|---|
| Largest movement of a bar | 7 um | 20 um |
| Median gradient, from 0.21 T/m with perfect bars | 0.24 T/m | 0.32 T/m |
| Stress, against a strength of 48 MPa | 1.0 MPa | 1.0 MPa |

* These movements are small next to the 50 to 100 um by which the bars will be misplaced anyway.
* **The long-term column is a guess.**  We found no published creep figure for printed PA12 over years, so it takes a
  third of the short-term stiffness.  To check it, log the frequency for the first weeks.
* In aluminium the same shape would move 25 times less.  That would not improve the gradient noticeably, because
  placement dominates.
* The field falls 25.7 kHz per kelvin, nearly all of it the magnets' own.  Nylon adds 3.8.
* Nylon conducts heat badly, so one side of the ring can run warmer.  A 1 K difference adds 0.03 T/m.

**Eddy currents.**  Nylon carries none, so v1.5 needs none of v2's shielding or pre-emphasis for the holder.  The bars are
the only bulk metal near the winding.  Currents in a 1/4 in square NdFeB bar die away in about 2 us, against gradient ramps
of tens of microseconds or more.

## The gradient winding

![The winding's three layers, and its field against v1's](../results/gradient_v15.png)

v1 used three 0.5 mm turns on each board.  v1.5 uses the method v2 uses (`gradients/targetfield.py`): work out the current
sheet that gives the best gradient for the least heat, then cut it into turns.  With one gradient instead of three, each
board needs only one winding (`gradients/winding_v15.py`).

* Layers 2 and 3 carry the same spiral in parallel, inward.  Layer 4 brings the current back out through the same turns.
* **The paddle is wider, 8.8 mm instead of 5.2.**  In the old width no winding does much better than v1's.  The bore was
  already nearly wide enough; its corners are now square instead of round.
* From the finished board files: 180 mT/m per ampere, within 10.5 % of linear over the sample (v1's: 26 %).  The driver's
  4.49 A limit gives 0.81 T/m (v1: 0.40).
* The probe's resistance is 1.21 ohm (v1's: 1.06) and its inductance 2.1 uH, next to the driver's 100 uH.  v1's driver
  needs no change, but **the software's calibration does**: set `GRAD_T_PER_M_PER_A` in `nmr_ad3/hardware.py` to 0.180 on a
  system with these boards, then calibrate it on water.
* The narrowest trace is 0.175 mm.  At the full 4.49 A it heats by about 3 K per millisecond, so keep full-current pulses
  to a few milliseconds.  At equal gradient it heats half as fast as v1's.

## Joining the two probe boards

In v1 the gap between the boards is fixed by the coil: 7.30 mm, give or take 0.29.  The header and socket first chosen
stand 11.05 mm apart, so v1's posts have to be soldered straight through the upper board, for good.

v1.5 has no header.  **Three M2.5 brass spacers** stand between the boards, outside the magnet, 42 to 54 mm from the coil.
Two of them (`H_P`, `H_N`) sit on plated pads and carry the gradient's current.  The third (`HS1`) only holds.

| Part | Qty | From |
|---|---|---|
| Brass M2.5 spacer, 7 mm body, 6 mm stud (Wurth 971070154) | 3 | [Mouser 710-971070154](https://www.mouser.com/ProductDetail/Wurth-Elektronik/971070154) |
| Brass M2.5 nut, 1.6 mm high | 3 | [McMaster 93187A112](https://www.mcmaster.com/93187A112/) |
| Brass M2.5 flat washer, DIN 125, 0.5 mm thick | 6 | [McMaster 91635A180](https://www.mcmaster.com/91635A180/) |
| Brass M2.5 x 5 pan-head screw | 3 | [McMaster 90928A205](https://www.mcmaster.com/90928A205/) |

* Put each spacer's stud down through the main board, and a nut on it underneath.  These stay on.
* Put one washer on top of each spacer, then the aux board, then a screw with a second washer under its head.  Undo the
  three screws and the boards come apart.  If a screw stops before it clamps, put another washer under its head.
* The boards then stand 7.5 mm apart.  That takes a coil at the top of its tolerance, and the magnet's slots, which take up to
  7.6 mm.  Nothing has to be measured, cut or filed.  A nominal coil has 0.2 mm free above it, and the gradient is 3.6 %
  weaker than at 7.3 mm.
* The washer goes at the aux board's end only.  At the main board's it could slide over the ground copper beside `H_P` and `H_N`.
* Try every part with a magnet first.  Some "brass" ones are plated steel, which jumps to it; nickel plating on brass pulls
  faintly at most, and does no harm here.
* Tighten the two current-carrying ones properly.  A loose one adds resistance and heats up.

## The base

![The base with the new tile B](../results/base_v15_layout.png)

Tile A is v1's, so one already printed is used as it is.  Tile B is new (`base_v15/`).

* **The magnet's seat is 3 mm lower than the rest of the plate.**  The probe therefore keeps its 15 mm standoffs.  The holder
  uses the room for 4.9 mm of nylon behind the top and bottom bars and 2 mm of air underneath.
* **More room at the joint.**  All four bays behind tile B's end wall are now 28 mm long; the middle two had 10 mm.
  * With a tile A printed from the present files, the screws drop into slots from below, washers and nut already on.
  * With an older tile A, which has round holes, put the screws in **from tile B's side**: drop a washer in tile B's
    groove, lower the screw into the bay with its tip clear of the joint, slide it through both walls, and hold the nut in tile A with a 5.5 mm wrench.  The
    2.5 mm hex key turns it from tile B.  No filing is needed.

## Assembly

Wear eye protection, keep fingers from between bars, and keep steel tools away.  Use brass, nylon and wood.

1. **Mark the bars.**  Find each bar's S-to-N direction across its width with a compass and draw an arrow on its end.  If a
   bar turns out to be magnetised along its length, stop: this design cannot use it.
2. **Prepare the holder.**  Tap the 16 set-screw holes and the four ear holes M3.  Try every pocket with an unmagnetised
   6.35 mm square rod if you have one.
3. **Screw on the guide** with four brass M3 x 10 screws, the holder standing on its far end on a wooden bench.
4. **Load the bars in the order on the picture**, 1 to 8, each arrow matching the one on the guide.  Push each down against
   up to 15 N with the **push strip**: stock brass or aluminium, 3/32 x 1/4 in or 3 x 6 mm, about 150 mm long, ends filed
   smooth.  Hold it against the channel's wall opposite the pin hole.  A line marked 56.3 mm from its end is level with the
   guide's top when the bar is home.  Still pushing, slide in the bar's 1/8 in brass pin past the strip.  A later bar can push a seated one back up
   with up to 2.5 N; the pin stops it.
5. **Lock them.**  Put in the 16 nylon set screws, finger tight and then a quarter turn.  Pull the pins, take off the guide and
   screw on the cover.
6. **Mount it on tile B** with four nylon M3 x 12 screws.  Mount the probe first and slide the magnet over it, as in v1.
7. **Trim the field.**  A 0.1 mm shim behind one bar changes the gradient by about 0.2 T/m, and `results/magnet_v15.json` lists
   the direction for each bar.  Shim the worst direction first and measure again.

The tube goes in from the far end.  Its hole is 5.45 mm, 0.15 mm more than v1's, which was drawn 5.3 mm but printed very snug
round a standard 5 mm tube (4.95 mm).  The tube still clears the coil, whose opening is 5.8 mm.  To ease a v1 holder, turn a
5.5 mm drill bit in its hole by hand, with the probe and tube out, and clear out the dust.  That face is now 29.0 mm from the coil's centre instead of 15.9, so **move the depth
stop 13.1 mm**.  (The holder as first sent to JLC3DP has 0.4 mm thinner end walls and fits the same base: its far face is 28.6 mm
from the coil's centre, so move the stop 12.7 mm.  Their check flagged its 0.80 mm walls, and their review then accepted them.)

## Files

| To make | File |
|---|---|
| Holder, cover (MJF PA12) | `magnet_holder/out/v15_holder.stl`, `v15_cover.stl` |
| Jig: guide | `magnet_holder/out/v15_jig_guide.stl` |
| Jig: push rod, only if you have no stock strip | `magnet_holder/out/v15_jig_rod.stl` |
| Tile B (SLA resin, with inserts) | `base_v15/out/base_v15_tile_B.stl`, `base_v15_tile_B_inserts.pdf` |
| Probe boards, **0.8 mm thick**, 4 layers | `kicad/NMR_v15_Probe_Main/fabrication/`, `kicad/NMR_v15_Probe_Aux/fabrication/` |
| Main probe board's parts: 16 placed by JLCPCB, the rest by hand (its README lists them) | `kicad/NMR_v15_Probe_Main/assembly/` |

Also needed: a brass or aluminium push strip, 3/32 x 1/4 in or 3 x 6 mm; eight brass pins, 1/8 in; 16 nylon M3 set screws; four brass M3 x 10; four nylon M3 x 12; the spacers' parts
in the table above.

To rebuild and check everything:

| Script | What it does |
|---|---|
| `magnet_holder/model_v15_magnet.py`, `model_v15_stiffness.py` | field, forces, errors; nylon |
| `gradients/winding_v15.py` | the winding, and its KiCad footprints |
| `generate_kicad_v15.py` | both boards (needs KiCad) |
| `assembly_v15.py` | the main board's BOM and CPL again, from the finished board |
| `magnet_holder/model_v15_probe.py` | reads the boards back: gradient, resistance, tuning |
| `magnet_holder/build_holder_v15.py`, `jig_v15.py`, `check_v15.py` | CAD and fit checks |
| `base_v15/run.py build`, `check`, `draw` | tile B |
| `tools/wall_check.py --all` | **last, before ordering any print:** every part's walls, at least 0.9 mm (the print shop's limit is 0.8) |

## What to check first on the bench

* **The frequency.**  17.5 MHz assumes this magnet falls short of its calculation by as much as v1's did.  The trimmer covers
  17.2 to 18.3 MHz on paper, with C1 and the trimmer together between 234 and 205 pF.
* **The coil's Q.**  There is more copper above and below the coil than in v1.  Its effect on Q is not modelled; measure Q
  with the bare coil and again between the boards.
* **The balun.**  The new magnet's stray field there is about 0.9 mT, over the 0.4 mT v1 was held to.  Compare transmit level
  and receive noise with the magnet on and off the probe.
* **The gap.**  Slide the probe in by hand before mounting it.  If it binds, check that there is one washer, not two, between each spacer and the aux board, and that both boards sit flat on them.
