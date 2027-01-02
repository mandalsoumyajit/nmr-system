# Measuring magnets with the Br jig

How to put the [magnet measuring jig](../br_harness/README.md) together, calibrate it and sort a batch of magnets.

> **Nobody has done this yet.**  The parts are printed, but the jig has not been assembled or used.  The steps come from the
> drawings and the gaussmeter's manual, and the numbers are calculated.  Expect to correct details the first time through.

**Contents:** [1 Safety](#1-safety) | [2 Parts](#2-the-parts-and-their-names) | [3 Assemble](#3-put-it-together) |
[4 Probe](#4-fit-the-probe) | [5 Load a magnet](#5-load-the-first-magnet) | [6 Calibrate](#6-calibrate-once) |
[7 Sort](#7-sort-a-batch) | [8 Tilt](#8-check-the-tilt-optional) | [9 Accuracy](#9-how-far-to-trust-it) |
[10 USB](#10-reading-over-usb-optional) | [11 Troubleshooting](#11-troubleshooting)

## 1. Safety

Read [how to handle the magnets](../README.md#handle-the-magnets-with-care) first.  For this jig in particular:

* Have **one loose magnet in reach.**  Keep the others in their packing, 1 m or more away; that also keeps them out of the reading.
* Keep **steel tools, screws and calipers** off the bench.
* The probe's blade is thin and breaks easily.  Hold the probe by its handle, and never turn or push the blade while it is stuck.
* The magnets are brittle, SmCo most of all.  Tighten the screws that touch them with two fingers, only until the magnet stops moving.

### Take one magnet off the stack

The magnets arrive stuck together, pole to pole.  **Do not pull or pry them apart: clamp the rest and slide the last one off along its
length.**  Do this 1 m or more from the jig, with safety glasses and gloves on.

| To part two bars | BX044 (1 in long) | NB051-2 (2 in long) |
|---|---:|---:|
| Pull straight apart | over 75 N | over 120 N |
| Slide across the short side | about 45 N, plus friction | about 75 N, plus friction |
| **Slide along the long side** | **about 10 N, plus friction** | **about 9 N, plus friction** |

*Calculated for two bars, not measured; a longer stack pulls a little harder.  Friction may add 15 to 25 N at the start, and fades as the bar slides off.*

The clamp goes straight over the stack, with wood between its steel screw and the magnets.  You need:

* **Two small aluminum C-clamps** with soft pads.  The sizes here suit one that opens to 45 mm, such as K&F Concept's desk clamp.
* **A plywood base, 3/8 in (9.5 mm) thick,** about 6 x 12 in.  It replaces the bench top, which is usually too thick for the clamp.
* **Wood blocks, 2 x 2 x 1/2 in:** two to go on top of the bars, one to take the push, and a few as spacers.  A 3 in block is too big for the top of a
  short stack: the screw then presses beside the bars, and the block tips.
* For the 12.7 mm cubes, one 3/4 in (19 mm) thick piece of wood instead of the two blocks on top.
* Thin rubber or card, and a wooden or plastic stick.

```text
   +-----------+
   |           |         clamp
   |           V
   |       +-------+
   |       | wood  |     two 1/2 in blocks, rubber or card underneath
   |       +-------+-+
   |       |1|2|3|4|5|   bars, seen from their ends; bar 5 is not under
   |   +=======================      the wood and slides out towards you
   |   |   plywood base
   |   +=======================
   |           ^     +---------
   +-----------+     |  bench
```

| In the clamp | 6.35 mm bars | 12.7 mm cubes |
|---|---:|---:|
| Plywood base | 9.5 mm | 9.5 mm |
| Magnets | 6.4 mm | 12.7 mm |
| Rubber or card, about | 1.5 mm | 1.5 mm |
| Wood on top | 25.4 mm (two blocks) | 19 mm (one piece) |
| **Total, of 45 mm** | **about 43 mm** | **about 43 mm** |

1. Let one edge of the base hang over the bench edge, far enough for the clamp's lower jaw to fit underneath.  Hold the base still with the
   second clamp, or with a helper if the bench is too thick for it.  Lay the stack on the overhanging part as a row of bars side by side, parallel to
   the bench edge, with the bar you want farthest from the edge.
2. Fix a block against the ends of all the bars **except the last one**, on the side the last bar will slide towards.  It takes the push.
3. Put the rubber or card and then the wood on top of the same bars.  Its edge goes at the last joint, and its end level with the bar ends at the
   block.  The bars differ slightly in size, and hard wood alone grips only the thickest.  Clamp it down, just until the bars do not move:
   * **Put the screw over the bars,** not over the middle of the wood.
   * **Keep steel about 20 mm or more from the magnets** on every side, the clamp's screw and pad included.  At that distance they pull on a 10 mm
     steel screw with 5 N at most (calculated for the 6.35 mm bars).  The clamp's frame should be aluminum: a steel one is pulled much harder.
   * **Press down only.**  Squeezing the row together makes the last joint harder to slide, and a bare clamp tip can crack a bar.
4. Push the last bar lengthwise, past the block, with the stick.  Keep your fingertips out of the joint.
5. **Keep hold of the bar as it comes free:** it tries to twist and snap back.  Move it on the same way until it is 20 to 30 cm from the stack.
6. Number it on a side that is not a pole, with an arrow pointing the same way along the stack on every bar.
7. Take the rest of the stack 1 m or more away before you measure.  For the next bar, move the block and the wood back by one.
   Part the last two the same way, with one of them clamped.

A plastic or wooden wedge is only a help: once the bar has slid partway, a flat spacer keeps the joint from closing again.  Two 2 in bars still
pull with about 45 N across a 3 mm spacer, and 9 N across 10 mm, so tape a 1/2 in block between any two that you store together.
If the vendor put spacers between the bars, leave them in while you slide.

Go slowest with the SmCo pieces, which chip most easily.  The 12.7 mm cube has no long side, so it is harder to slide; its force was not calculated.

## 2. The parts and their names

![The assembled jig and its section](../results/br_harness_views.png)

* **Base:** the tower with the probe's slot, the tunnel that holds the probe's handle, and the rail.
* **Carriage:** slides on the rail and holds the magnet.  Its thin front wall, with a 4 mm sighting hole, faces the tower.
* **Shelf (Z):** the magnet stands on it, inside the carriage.
* **Fence (Y):** screwed on top of the carriage; one side of the magnet rests against it.

| Screw | What it does | Hardware |
|---|---|---|
| B1 | Holds the probe's handle | Nylon thumbscrew, M3 x 20 |
| C1 | Locks the carriage to the rail | Nylon screw, M3 x 35 |
| C2 | Pushes the magnet sideways against the fence; only reaches magnets longer than 23.5 mm along the field | Nylon screw, M3 x 42, with the 10 mm standoff |
| C3, C4 | Hold the fence | Nylon screws, M3 x 16, one washer each |
| C5 | Pushes the magnet forward against the front wall | Nylon screw, M3 x 42, with the 25 mm standoff; for the 50.8 mm bar end-on, M3 x 20 alone |
| Z1, Z2 | Hold the shelf, from underneath | Nylon screws, by magnet height (below) |

**The stop S.**  The carriage stops against the tower (S = 0) or against the pin, which fits one of four holes in the rail:
S = 6, 10, 16 or 25 mm.  The hole nearest the tower is S = 6.  The sensor is then about S + 5 mm from the magnet's face.

## 3. Put it together

Do this without any magnet nearby.

1. **Check the parts.**  Run each screw into its brass insert by hand; it should turn freely.  Try the pin in all four holes: it
   should drop in and lift out.  Hold a spare magnet to the pin, away from the jig: a faint pull is fine; do not use a pin that
   jumps to the magnet.
2. **Fit the shelf, with the carriage off the rail,** because the screw heads are underneath.  Pick the stack for your magnet's height:

   | Magnet height | Z1, Z2 | On each screw, between carriage floor and shelf |
   |---|---|---|
   | 6.35 mm | M3 x 25 | 10 mm spacer and three 0.5 mm washers |
   | 12.0 mm | M3 x 20 | 8 mm spacer and one 0.5 mm washer |
   | 12.7 mm | M3 x 20 | 8 mm spacer only |

   Put a washer under each head, push the screws up through the carriage's floor, drop the stack over each one, and lower the shelf
   on, inserts down.  Tighten both screws evenly from below until the shelf sits firmly on its stacks.  Nothing has to be measured.
3. **Fit C5.**  Screw it in through the rear wall until its end shows inside the carriage.  Screw the 25 mm standoff all the way onto it,
   with the thin threaded end towards the front.  (For the 50.8 mm bar end-on, use the M3 x 20 screw without a standoff.)
   Back it out as far as it goes, to leave room for the magnet.
4. **Fit C2** the same way, with the 10 mm standoff, if your magnet is longer than 23.5 mm along the field.  Otherwise leave it out.
5. **Put the fence on,** with its flat face towards the middle of the carriage, and start C3 and C4 with a washer each.  Leave them loose.
6. **Slide the carriage onto the rail** from the end away from the tower, with the front wall facing the tower.  Start C1.
   The carriage should slide freely with C1 loose, and not move with it finger-tight.
7. If you like, bolt the base to a bench plate through its four slots (M5 or 1/4 in).  Use brass or nylon bolts.

## 4. Fit the probe

1. Raise B1 until its tip no longer shows inside the tunnel.
2. Slide the probe in from the far end of the tunnel, blade first, **with the blade upright and the probe's unmarked face towards the
   magnet.**  Guide the blade into the upright part of the cross-shaped slot; do not force it.
3. Push gently until the blade's tip touches the end of the slot.  You can see it through the window in the back of the tower.
4. Turn B1 down until it just holds the handle.  From now on, do not disturb the probe: the calibration in step 6 belongs to this position.
5. Let the gaussmeter and the magnets reach room temperature.
6. **Zero it.**  With every magnet at least 1 m away, select DC and tesla, then hold **NULL** for about 3 seconds.  Wait for
   "NULL SET" to go away, about 4 seconds more.  A short press does something else: it only clears the stored peak values.

## 5. Load the first magnet

This sets the fence, once for each kind of magnet.  Take one magnet [off the stack](#take-one-magnet-off-the-stack) first.

1. Put the pin in the S = 6 hole, slide the carriage against it and tighten C1.
2. Stand the magnet on the shelf, one pole facing the front wall.  Centre it by eye on the sighting hole, looking from the front with
   the carriage pulled back.
3. Centre it sideways with the plastic calipers: the gap from the magnet to each side wall should be

   | Width of the magnet across the carriage | Gap on each side |
   |---|---|
   | 6.35 mm | 28.8 mm |
   | 12.7 mm | 25.7 mm |
   | 25.4 mm | 19.3 mm |
   | 50 mm | 7.0 mm |
   | 50.8 mm | 6.6 mm |

   Within 0.2 mm is plenty: it changes the reading by 0.05 % at most.
4. Slide the fence lightly against the magnet and tighten C3 and C4.  The fence now stays there for the whole batch.
5. Hold the magnet against the fence and turn C5 until the magnet is flat against the front wall and stops moving.
   Then snug C2, if it is fitted.
6. **Check the reading** against this table.  Within about 10 % means that all is well.

| Magnet | S = 0 | **S = 6** | S = 10 | S = 16 | S = 25 |
|---|---:|---:|---:|---:|---:|
| BX044, N52 | 150.7 | **49.3** | 27.8 | 13.6 | 5.8 |
| NB051-2, N45, from the side | 131.2 | **46.5** | 28.5 | 15.9 | 7.8 |
| NB051-2, N45, end-on | 123.9 | **31.9** | 17.4 | 8.8 | 4.1 |
| M12CUSmCo cube | 192.9 | **65.0** | 35.9 | 17.4 | 7.4 |
| SmCo26 block, 12 x 50 x 12 | 191.9 | **89.2** | 58.9 | 34.7 | 17.9 |
| M11414BRSmCo bar | 98.3 | **24.3** | 12.9 | 6.2 | 2.7 |

*In mT, calculated for the maker's nominal Br and a sensor 5.00 mm behind the front wall's face at S = 0.*

A positive reading means that a north pole faces the probe; negative, a south pole.

## 6. Calibrate, once

This finds how deep the sensor really sits (d0, close to 5 mm).  Do it again whenever the probe has been moved.

1. Leave one good magnet in place.  Take a reading at each stop.  To change stops: loosen C1, pull the carriage back, move the pin, slide
   the carriage **up against the pin**, tighten C1.  For S = 0, take the pin out and slide the carriage against the tower.
2. Use the 1000 mT range at S = 0, and 100 mT for the rest.
3. Work out Br and d0, in Python from the repository's top folder.  Sizes are along the field, across, and up, in mm: use the maker's
   nominal ones.

   ```python
   from br_harness.fit_br import fit_multi_spacer_br

   stops    = [0, 6, 10, 16, 25]                       # mm
   readings = [127.3, 45.26, 27.91, 15.52, 7.66]       # mT, yours go here
   fit = fit_multi_spacer_br(stops, readings, tx=6.35, ly=50.8, hz=6.35)
   print(f"Br = {fit.br_t:.3f} T, d0 = {fit.d0_mm:.2f} mm, misfit {fit.rms_residual_ut:.0f} uT")
   ```

   These made-up readings print `Br = 1.327 T, d0 = 5.06 mm, misfit 24 uT`.
4. **Judge it.**  d0 should come out between about 4.6 and 5.4 mm, and the misfit should be well under 0.1 mT.  If not, see
   [troubleshooting](#11-troubleshooting).  Write d0 down with the date.

## 7. Sort a batch

1. Put the pin in the S = 6 hole, slide the carriage against it, tighten C1, and select the 100 mT range.  Do not touch C1, C3 or C4 again.
2. Zero the gaussmeter with all magnets away, as in step 4.6.
3. For each magnet:
   1. Take it [off the stack](#take-one-magnet-off-the-stack), and number it on a face that is not a pole.
   2. Drop it in against the fence, turn C5 until it is flat against the front wall, snug C2 if it is fitted, and read.
   3. Loosen, turn the magnet end for end so that the other pole faces the probe, and read again.
   4. Average the two readings without their signs.  This also cancels what is left of the zero error.
4. **Measure the first magnet again** after every ten, and at the end.  If it has drifted by more than 0.2 %, zero again and repeat the last ten.

A record like this is enough:

| No. | Pole 1 (mT) | Pole 2 (mT) | Average | Time | Notes |
|---:|---:|---:|---:|---|---|
| 1 | +45.20 | -45.90 | 45.55 | | |

**To match magnets, compare the averages.**  They already include small differences in size, which matter to the finished magnet too.  For
Br itself:

```python
from br_harness.fit_br import single_spacer_br
print(single_spacer_br(45.55, 6, d0_calibrated_mm=5.06, tx=6.35, ly=50.8, hz=6.35))     # tesla
```

In v2's eight-bar magnet, one bar with 1 % less Br costs about 420 ppm of field uniformity.  Use the best-matched eight, with equal bars
opposite each other ([the magnet's write-up](Magnet_Rev4_Eight_Bar_Halbach.md)).

## 8. Check the tilt (optional)

The probe can also measure the field across the magnet's axis, which shows whether the magnetization leans.

1. Take the magnet out.  Loosen B1 by two turns.
2. **Pull the probe back about 42 mm,** until the blade's tip is clear of the tower.  The blade cannot turn inside the slot, and forcing it
   will break it.  Hold the handle: only its front end is still in the tunnel.
3. Turn the probe by 90 degrees so that the unmarked face points **up**, slide it back in along the flat part of the slot until the tip
   touches, and tighten B1.  Zero again.
4. Load the magnet at S = 6 and read.  Then turn it upside down, **with the same pole still facing the probe,** and read again.
5. Work out the lean, up or down:

   ```python
   from br_harness.fit_br import estimate_magnetization_tilt_deg
   print(estimate_magnetization_tilt_deg(0.62, 0.18, br_t=1.10, spacer_s_mm=6, d0_mm=5.06, tx=12.7, ly=12.7, hz=12.7))   # degrees
   ```

   This example gives 0.39 degrees (the sign only says which way).  The difference between the two readings is what counts: each reading alone also contains the
   probe's own small angle.

One degree of lean moves each reading by only 0.2 to 1.2 mT, depending on the magnet: 0.6 mT for the cube and for NB051-2 from the side.

For the lean to the other side, turn the magnet by 90 degrees about its axis and repeat.  That only works for magnets as wide as they are
high: the cube, and the bars measured end-on.

Turning the probe back means a new calibration (step 6).

## 9. How far to trust it

| Source | Effect at S = 6 | Matters for |
|---|---|---|
| Gaussmeter | 0.5 % (its data sheet) | Br |
| Magnet's size, 0.1 mm off the nominal | up to 1.5 % | Br |
| Distance, 0.1 mm | 1.1 to 1.8 %; the calibration takes the constant part out | Br, and sorting if a magnet is not seated flat |
| Sideways centring, 0.2 mm | 0.05 % or less | little |
| Height of the shelf's spacer stack | 0.04 % or less | little |
| Stainless pin and nickel-plated standoffs | 0.03 % or less | nothing |
| Magnet's temperature | about 0.1 % per degree C for NdFeB, less for SmCo | sorting: do not warm them in your hand |

*Calculated, but for the gaussmeter's.*  So expect **Br to 1 or 2 %.**  Comparing magnets with each other should be several times better, because most of
these errors are the same for every magnet.  How much better, only repeated loading of one magnet will tell: **do that first,** ten times, and
do not believe differences smaller than the scatter you find.

## 10. Reading over USB (optional)

* **As a keyboard:** set the gaussmeter's USB mode to KEYBOARD in its setup menu and put the cursor in a spreadsheet.  Each press of **DATA** types the reading.
* **From Python:** set the USB mode to the serial one, and install `pyserial`.  Windows 11 needs no driver.  The manual calls this
  mode COMPUTER, but on our gaussmeter COMPUTER is another mode, which gives no serial port.  The script finds the port itself.

  ```python
  from br_harness.fit_br import HGM09SerialClient
  meter = HGM09SerialClient()
  meter.configure_dc_tesla(100)            # the 100 mT range; 1000 for S = 0
  meter.zero_null()                        # every magnet at least 1 m away; takes 5 s
  print(meter.read_mt())                   # mT; takes 4 s: 3 to settle, then the average of 10 readings
  meter.close()
  ```

  Tried on the instrument on 2026-12-27: finding the port, the four ranges and zeroing work, and the script read 1.163 mT when the
  display showed 1.16 mT.  That is one comparison, in a weak field.  Automatic range does not work over USB, so choose the range.  Do not
  use the 4500 mT range for the jig: it moves in steps of about 0.9 mT, and still read 1.7 mT after zeroing.

## 11. Troubleshooting

| What you see | Look at |
|---|---|
| Reading 10 % low or more | The magnet is not flat against the front wall; the carriage is not against the pin; the pin is in the wrong hole; the wrong face of the magnet is forward |
| Reading near zero | The probe is in the flat (tilt) position, or the magnet's side faces the probe instead of a pole |
| Sign the wrong way round | The probe's marked face is towards the magnet, or the magnet is turned around |
| "OVERFLOW" while zeroing | A magnet is too close.  The gaussmeter gives up if the field is more than 10 % of the range |
| Overflow at S = 0 | Use the 1000 mT range |
| d0 outside 4.6 to 5.4 mm | The blade's tip is not at the end of the slot; the probe is the wrong way round; a stop was mixed up; the sizes are in the wrong order |
| Misfit above 0.1 mT | Repeat the worst stop.  Push the carriage against the pin before tightening C1, and check the zero |
| The two poles differ by more than 1 % | Zero again.  If it stays, seat the magnet again both ways: one face may have a chip or a burr |
| The same magnet reads differently each time | Dirt on the front wall or the magnet; C1 loose; the probe moved: check B1 |
| The carriage binds | C1 is too tight, or there is powder left from printing in the rail |
