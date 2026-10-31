# Revision 4 candidate: an eight-bar Halbach dipole of 2" N45 bars

**Status: modelled only (2026-10-31).**  No holder has been drawn, and the bars' magnetisation
direction is not yet confirmed (see below).  This compares the magnets in hand against rev 3
([Halbach_Magnet_and_Coil_Analysis.md](Halbach_Magnet_and_Coil_Analysis.md) section 5).  The goal is a
field uniform enough for frequency-encoded imaging instead of pure phase encoding.

The magnets in hand are **ten 1/4" x 1/4" x 2" NdFeB N45 bars** with a square cross-section.  Br is
taken as 1.35 T (N45 is 1.32-1.38 T).  They are assumed to be **magnetised through a 1/4" face**: a
Halbach dipole needs that, and bars magnetised along their length make no transverse field.
*Confirm this before designing the holder.*

**Summary.**  The table compares spread over the water sample.  The probe's gradient spreads 85 kHz
across 5 mm.

| Layout | Water spread | In kHz | Readout distortion | Imaging |
|---|---|---|---|---|
| Rev 3 | 28,460 ppm | 520 kHz | 30 mm | Phase encoding only |
| Four 2" bars in the rev-3 holder | 17,630 ppm | 307 kHz | 18 mm | Frequency encoding impossible |
| **Eight 2" bars on two radii, 20.3 MHz, same bore** | **1,251 ppm** | **25 kHz** | **1.5 mm** | About 3 pixels across 5 mm |
| Eight positions of two 1" halves, 0.08 mm gap | 340 ppm | 7 kHz | 0.4 mm | About 12 pixels (needs shorter bars) |

In the eight-bar ring, the axial bars sit at 11.69 mm and the diagonal bars at 12.28 mm.

Sliding whole 2" bars along z makes things worse.  The holder must place bars to about 10 um across
the axis, lock their rotation, and hold them at a uniform temperature.  The bars should be matched
in Br.

The forces are four times rev 3's: 69-71 N on the axial bars, and 30 N plus a 263 N mm twist on
the diagonal bars.  Each bar should seat on the side the field pushes it, the diagonal bars must be
clamped or bonded against the twist, and the thin bore wall favours aluminium (section 7).

The field figures are from MRSpinDynamics' point-dipole lattice (`finite_magnet_array_b0`).  For
square bars the 9 x 81 lattice agrees with 13 x 161 to 0.01 %.  The forces (section 7) use an exact
face-to-face charge sum instead.

The two volumes are:

* **water**: the water in a 5 mm tube, r <= 2.1 mm, |z| <= 2.5 mm.  This is rev 3's figure of merit.
* **coil**: the 2929SQ interior, |x| <= 3.0, |y| <= 2.9, |z| <= 3.65 mm.

"Distortion" is the water spread divided by the probe's gradient at its current cap: 89.42 mT/m/A
x 4.49 A = 0.40 T/m, which spreads 85 kHz across 5 mm.

| Script | Result | What |
|---|---|---|
| `magnet_holder/model_long_rods.py` | `results/magnet_long_rods.json` | Four bars against rev 3: lattice convergence, radius sweep, tolerances |
| `magnet_holder/model_rod_octet.py` | `results/magnet_rod_octet.json` | Four bars over smaller samples; eight bars on one radius |
| `magnet_holder/model_octet_radii.py` | `results/magnet_octet_radii.json` | Eight bars on two radii (axial bars and diagonal bars) |
| `magnet_holder/model_octet_axial.py` | `results/magnet_octet_axial.json` | Holder limits, axial bar shifts, the ring at 18.3, 20.3 and 22.3 MHz |
| `magnet_holder/model_octet_split.py` | `results/magnet_octet_split.json` | Why shifting whole bars fails, and what split bars would do |
| `magnet_holder/model_octet_tolerance.py` | `results/magnet_octet_tolerance.json` | One bar off, against the recommended ring |
| `magnet_holder/plot_long_rods.py` | `results/magnet_long_rods_maps.png` | Field maps, four bars against eight |
| `magnet_holder/model_octet_forces.py` | `results/magnet_octet_forces.json` | Forces and torques on each bar: full ring, while filling, sliding in, split halves |

## 1. Four 2" bars in the rev-3 holder: longer bars fix the axis, not the cross-section

| Four bars at R = 9.099 mm | B0 | f0 | Axial +-100 / +-1000 ppm length | Water p-p (axial / transverse) | Water kHz | Coil p-p |
|---|---|---|---|---|---|---|
| rev 3: 1" N52 | 429.6 mT | 18.29 MHz | 0.57 / 1.82 mm | 28,460 ppm (8,656 / 20,671) | 520.6 | 195,455 ppm |
| 1" N45 | 391.9 mT | 16.69 MHz | 0.57 / 1.82 mm | 28,460 ppm | 474.9 | 195,455 ppm |
| **2" N45 (in hand)** | **408.5 mT** | **17.39 MHz** | **2.65 / 7.96 mm** | **17,630 ppm (380 / 17,270)** | **306.7** | **176,702 ppm** |

Doubling the length cuts the axial part of the water spread 23-fold (8,656 to 380 ppm).  It adds
only 4 % to B0.  But the transverse part stays: a four-element Halbach dipole leaves an
r^4 cos 4theta term.  Over the water that is 17,000 ppm, a 17.9 mm readout distortion across a
5 mm sample, so frequency encoding is impossible.

Shrinking the sample shows the r^4 term: 17,632 ppm at r <= 2.1 mm, 4,898 at 1.5 mm, 1,286 at
1.0 mm and 441 at 0.5 mm.

Changing the radius does not fix it either.  From 7.5 to 12 mm the water spread goes 18,121 ->
19,624 -> 19,243 -> 17,632 -> 16,288 -> 14,581 -> 11,538 -> 9,220 ppm while B0 falls from
590 to 236 mT.  The square bars' own shape partly offsets the four-element term, so the spread barely
changes between 7.5 and 9.1 mm.

## 2. Eight bars: the four-element term cancels, the bars' squareness brings part of it back

An eight-element k = 2 dipole puts a bar every 45 degrees and magnetises the bar at azimuth phi at
2 phi.  That cancels the r^4 term and leaves r^8.  Ten bars are enough: eight plus two spares.

With eight elements every magnetisation lies along +-x or +-y, so **every square bar sits square to
the axes and is magnetised through a face**.  The four axial bars face the bore with a flat; the
four diagonal bars point a corner at it.  Square pockets limit rotation, which matters: a 1-degree error costs more than a 0.05 mm shift
(section 5).  The diagonal bars also carry a torque that an oversize pocket does not resist
(section 7).

Because the axial and diagonal bars differ in shape, the ring is only four-fold symmetric, and the
transverse term partly returns.

| Eight bars, one radius | B0 | f0 | Water p-p (axial / transverse) | Water kHz | Coil p-p | Distortion |
|---|---|---|---|---|---|---|
| 10.4 mm | 635.9 mT | 27.08 MHz | 5,589 ppm (568 / 5,034) | 151.3 | 61,475 ppm | 8.85 mm |
| 11.0 mm | 567.4 mT | 24.16 MHz | 3,919 ppm (673 / 3,261) | 94.7 | 38,330 ppm | 5.54 mm |
| 12.605 mm | 429.6 mT | 18.29 MHz | 2,202 ppm (992 / 1,230) | 40.3 | 14,725 ppm | 2.36 mm |
| 13.0 mm | 403.2 mT | 17.17 MHz | 2,070 ppm (1,077 / 1,014) | 35.5 | 12,417 ppm | 2.08 mm |

**Putting the diagonal bars on their own radius cancels that term.**  This is one knob for one
harmonic.  The best diagonal radius for each axial radius:

| r_ax | Best r_dg | Water p-p | B0 | Same ring on one radius |
|---|---|---|---|---|
| 11.0 mm | 11.75 mm | 1,071 ppm | 530.9 mT | 3,919 ppm |
| 11.5 mm | 12.25 mm | 1,345 ppm | 486.3 mT | 3,085 ppm |
| 12.0 mm | 12.50 mm | 1,367 ppm | 455.8 mT | 2,564 ppm |
| 12.5 mm | 13.00 mm | 1,504 ppm | 419.9 mT | 2,249 ppm |
| 13.0 mm | 13.25 mm | 1,681 ppm | 395.4 mT | 2,070 ppm |

What remains is mostly the axial fall-off of 2" bars at a 11-13 mm radius, which no radius removes.
A smaller ring has the better ratio of length to radius, so it is more uniform in ppm.

## 3. The holder's limits, and the choice of f0

The rev-3 bore does not change: the 11.0 mm circle with flats for the coil and boards
(`magnet_holder/geometry.py`).  The holder's limits are:

* **Axial bars** sit behind the 0.90 mm bore wall, at rev 3's radius or further out.  All four share
  one radius to keep the ring's symmetry, so the top/bottom flat sets the limit: **r_ax >= 9.10 mm**.
* **Diagonal bars** point a corner at the bore.
  * The pocket corner keeps 0.90 mm from the 5.5 mm bore circle.
  * The pocket keeps **1.5 mm of holder between it and each neighbouring pocket**.  I chose 1.5 mm
    for strength along a 2" pocket, and it is the limit that binds: **r_dg >= 11.60 mm**.

These limits assume the diagonal pocket's inner corner meets the bar's.  Where each bar should
actually seat is set by the forces (section 7).  At the recommended radii the wall between pockets
is 1.99 mm, so a 0.35 mm pocket clearance on the inner sides still leaves 1.6 mm.

The frequency is free above rev 3's 18.29 MHz, up to the receiver band's 22.3 MHz edge (15.1-22.3
MHz: the passband and band-pass sampling at 25 MS/s).  Each ring is re-tuned within those limits:

| f0 | r_ax | r_dg | B0 | Water p-p (axial / transverse) | Water kHz | Coil p-p | Distortion |
|---|---|---|---|---|---|---|---|
| 18.30 MHz | 12.377 mm | 12.833 mm | 429.8 mT | 1,444 ppm (991 / 453) | 26.4 | 6,448 ppm | 1.55 mm |
| **20.30 MHz** | **11.688 mm** | **12.283 mm** | **476.8 mT** | **1,251 ppm (861 / 389)** | **25.4** | **6,257 ppm** | **1.49 mm** |
| 22.27 MHz | 11.094 mm | 11.821 mm | 523.0 mT | 1,094 ppm (757 / 337) | 24.4 | 6,231 ppm | 1.43 mm |

**The spread in kHz hardly depends on f0**: 26 to 24 kHz across the band, while the ppm figure falls
by a quarter.  The ppm figure falls only as fast as B0 rises.  So the imaging distortion, about
1.5 mm across 5 mm, is the same for every choice.  The frequency is chosen for SNR and receiver
margin, not uniformity.

**Recommended: the 20.3 MHz ring.**  It sits mid-band, close to rev 2's 20.17 MHz RF design
point, and both radii clear the holder limits by about 0.7 mm.  22.27 MHz gains 13 % in ppm, but
sits on the band edge.

![|B| over the coil interior: four bars in the rev-3 holder against the recommended eight-bar ring](../results/magnet_long_rods_maps.png)

*|B| in ppm from the centre over the 2929SQ coil interior.  Left: four 2" bars at 9.10 mm.  Right:
the recommended eight-bar ring.  Top: the z = 0 plane.  Bottom: the y = 0 plane.  The black contours
are +-100 and +-1000 ppm; the white outline is the water sample.  The colour scales differ by
30-fold.  Left, the four-element term fills the sample.  Right, the axial fall-off (bottom) is what
remains.*

## 4. Sliding bars along z

The axial term is now the larger part.  Each slide moves an opposite pair: the bar at phi by +dz and
the bar at phi + 180 degrees by -dz.  That keeps |B| symmetric through the centre, which the model
confirms to 1e-9 ppm.  A whole group slid one way would put a z-gradient at the sample.

Four patterns were tried: diagonal pairs only, axial pairs only, all pairs in the same sense, and
all pairs alternating.  For every pattern the best offset was **dz = 0**, from 0 to 16 mm.  From
18 to 30 mm the spread grows to 15,000-300,000 ppm.

The reason: a pair spread apart along z does dip at its centre, but inversion symmetry still
allows xz and yz shear terms.  Those grow faster than the dip helps.

A z-mirror-symmetric change has no shear: **two pieces at each position, one at +z and one at -z,
with a gap between them.**  The bars in hand are single 2" pieces, so this needs 1" bars, or 2" bars
cut in half.  At the recommended 20.3 MHz ring, with two 1" halves per position:

| Gap between halves | B0 | f0 | Water p-p (axial / transverse) | Coil p-p | Distortion |
|---|---|---|---|---|---|
| 0 (one 2" bar) | 476.8 mT | 20.30 MHz | 1,251 ppm (862 / 390) | 6,256 ppm | 1.49 mm |
| 0.05 mm | 475.2 mT | 20.23 MHz | 673 ppm (453 / 220) | 4,831 ppm | 0.80 mm |
| **0.08 mm** | **474.2 mT** | **20.19 MHz** | **340 ppm (207 / 178)** | **4,612 ppm** | **0.40 mm** |
| 0.10 mm | 473.6 mT | 20.16 MHz | 382 ppm (49 / 216) | 4,853 ppm | 0.45 mm |
| 0.12 mm | 472.9 mT | 20.14 MHz | 621 ppm (123 / 271) | 5,391 ppm | 0.73 mm |
| 0.15 mm | 472.0 mT | 20.10 MHz | 979 ppm (372 / 431) | 6,203 ppm | 1.15 mm |
| 0.20 mm | 470.4 mT | 20.03 MHz | 1,580 ppm (789 / 698) | 7,563 ppm | 1.85 mm |

A gap of about 0.08 mm, roughly 0.003" shim stock, cuts the water spread almost fourfold to 340 ppm
(0.4 mm distortion, about 12 pixels across 5 mm).  It also trims the transverse term.  It is a
sharp knob: +-0.02 mm moves the spread by about 300 ppm.  At that scale the bars' end-face
flatness, chamfers and end-region magnetisation matter as much as the model, so the gap would be
set by shimming on the NMR signal, not taken from this table.

Opposite pairs slid far apart get no better at the 20.3 MHz ring.  From dz = 18 to 30 mm the water
spread is 15,000-281,000 ppm: 23,851-97,347 ppm for the axial pairs alone, and 40,743-281,197 ppm
with every pair slid in the same sense.

## 5. How exactly the holder must place the bars

One bar moved or changed at a time, on the recommended 20.3 MHz ring (ideal: 1,251 ppm over the
water, f0 20.299 MHz):

| One bar | Water p-p | Added | Delta f0 |
|---|---|---|---|
| Axial bar radial +0.05 mm | 2,100 ppm | +849 | -23.13 kHz |
| Axial bar sideways +0.05 mm | 2,336 ppm | +1,085 | -0.13 kHz |
| Axial bar radial +0.01 mm | 1,340 ppm | +89 | -4.65 kHz |
| Axial bar sideways +0.01 mm | 1,400 ppm | +149 | -0.01 kHz |
| Diagonal bar radial +0.05 mm | 2,053 ppm | +802 | -20.33 kHz |
| Axial bar along z +0.5 mm | 1,268 ppm | +17 | +0.03 kHz |
| Magnetisation 1 degree off | 2,731 ppm | +1,480 | -0.39 kHz |
| Br 1 % low | 1,847 ppm | +596 | -28.62 kHz |
| 1 K warmer (Br -0.12 %) | 1,295 ppm | +44 | -3.43 kHz |

The bars must be placed to about 10 um across the axis.  Along the axis they are forgiving
(0.5 mm costs 17 ppm).  A 1-degree magnetisation error, which comes from the magnet itself as well
as from rotation in the pocket, costs more than any position error here.

For the four-bar rev-3-style layout the same cases are 5-10 times larger: +4,416 ppm for 0.1 mm
radial and +3,637 ppm for 1 degree (`results/magnet_long_rods.json`).

## 6. What this means for the holder and the rest of the system

* **Positioning at the 10 um level, or adjustable.**  One bar 0.05 mm off adds 800-1,100 ppm
  to the 1,251.  Pockets that seat each bar against datum faces on the side the field pushes it
  (section 7) are the minimum.  Radial adjustment per bar,
  or per diagonal group, makes r_dg a shim knob.
* **Matched bars.**  One bar with 1 % less Br costs about 600 ppm.  Measure all ten bars with
  a Hall probe in a fixed jig, use the eight closest, and put equal pairs opposite each other
  (phi and phi + 180, magnetised the same way).
* **Rotation.**  A 1-degree error costs about 1,500 ppm.  The diagonal bars' torque needs clamping or
  bonding (section 7).  The ten bars' magnetisation-angle spread is worth measuring too.
* **Temperature.**  Br falls 0.12 %/K, so the whole magnet drifts 24 kHz/K at 20.3 MHz.  The WP6
  f0 tracker follows slow drift.  A temperature difference between bars adds about 45 ppm per bar
  per K, so an aluminium holder's thermal uniformity helps.
* **An aluminium holder** brings two problems:
  * **Eddy currents.** Gradient pulses induce them in a closed metal ring.  Slit the holder
    lengthwise so it is not a closed loop.
  * **Coil loading.** At 20 MHz aluminium's skin depth is about 18 um, so a metal bore wall near the
    coil acts as a shield and lowers the coil's inductance and Q.  Keep the metal several mm from
    the coil, or line the bore with plastic.
* **Room for gradients.**  At 20.3 MHz the axial bars' inner faces sit 8.5 mm from the axis and the
  diagonal bars' corners 7.8 mm, against rev 3's 5.9 mm.  3D imaging needs x and y gradient coils as well
  as the z one, and the bore stays the rev-3 one.  Whether they fit in the bore wall or need a
  bigger bore is the next trade.

## 7. Forces: four times rev 3, and the diagonal bars twist

### Method

Each bar's field source is two sheets of magnetic surface charge, +-Br/mu0, on the faces its
magnetisation crosses.  The force between two bars is the Coulomb sum over the sheets' patches;
the torque about a bar's own axis is the sum of (r - centre) x dF.  It is exact up to the patch
size, so it also covers faces that nearly touch.

It is checked three ways:

* **Against rev 3.**  The rev-3 forces are 13.96 / 16.57 N here and 13.94 / 16.60 N from
  `simulate_b0.py`.
* **Against the dipole limit.**  Two bars 200 mm apart give 0.00014 N, equal to the dipole formula.
* **Convergence.**  Going from 8 x 64 to 16 x 160 patches changes the forces by 0.1 %.

The rev-3 check also found a flaw in `simulate_b0.py`: it had sampled only 90 % of each face.  Its
forces were 10 % low (12.9 / 14.8 N, now 13.9 / 16.6 N); the rev-3 document is corrected.

### On each bar, recommended 20.3 MHz ring

| Bar | Full ring | Direction | While the ring fills | Torque about its own axis |
|---|---|---|---|---|
| +-x (axial, on B0) | **69.4 N** | pulled **in** at every stage (3 to 69 N) | up to 35 N sideways | 0 in the full ring; up to 182 N mm while filling |
| +-y (axial, across B0) | **70.7 N** | pushed **out** at every stage (11 to 71 N) | up to 35 N sideways | 0 in the full ring; up to 147 N mm while filling |
| Diagonal | **30.1 N** | sideways toward the +-y neighbour (see below) | 19 to 30 N | **263 N mm** (up to 287 while filling) |

A diagonal bar's force has two parts:

* 20.9 N into the wall shared with the neighbouring axial pocket;
* 21.7 N away from the wall on its other side.

Order used: +x, -x, +y, -y, then the diagonal pairs.

### Inserting the last bar along z

A bar inserted last, sliding in along z, feels at most 3.3 N along z.  An axial bar is drawn in;
a diagonal bar is pushed back out by 0.4 N.

The sideways forces build as the bar enters: for a +-y bar, 40 N at half depth.  So the bar drags
on its seat with friction, and needs a non-magnetic push rod and a jig.  Bars at 70 N pinch
fingers and chip.

### Split halves

Two 1" halves 0.08 mm apart **attract** with 13.5 N.  This bar shape, four times longer than it is
wide, attracts end to end, even though far apart the same pair repels as two dipoles.  So a shim
spacer between the halves stays in compression and needs no end stop.

### What this means for the holder

* **Seat each bar on the side the field pushes it.**  Every force keeps its direction while the
  ring fills, so the magnets seat themselves and the set screws only take the transients:
  * the +-x bars on bore-side datum faces;
  * the +-y bars on outer-side datum faces;
  * each diagonal bar in the corner between its shared wall and its outer wall.

  Rev 3's scheme (every bar seated on the bore side, screws pushing in) would make the +-y bars'
  screws hold 71 N.
* **The diagonal bars need clamping against torque, not just force.**  Pushed into their corner
  they resist only (20.9 + 21.7) N x 3.18 mm = 135 N mm of the 263.  Unclamped they rock until a
  corner meets the pocket wall: up to 6.7 degrees in rev 3's 0.35 mm-oversize pockets, where
  1 degree already costs 1,480 ppm.  Options:
  * about 120 N of extra screw clamping per bar (two or three screws along the bar);
  * a close-fitting machined pocket plus adhesive (low-viscosity epoxy, wicked in after shimming),
    as Halbach arrays are usually built.
* **The bore-side wall under the +-x bars.**  It carries 69 N over a 7.05 mm span: 5.9 MPa in a
  0.90 mm wall, clamped at both ends.
  * In PA12 (E about 1.7 GPa) the wall deflects about 12 um before it creeps, which is the same
    size as the position tolerance.
  * In aluminium (E 69 GPa) it deflects 0.3 um.

  This and the torque are the strongest arguments for a machined aluminium holder, slit as in
  section 6.  The 1.5 mm walls between pockets see 20.9 N: 0.6 MPa.
* **Set screws** in aluminium can be 316 stainless (non-magnetic) or brass.  In PA12 a tapped M3
  would carry the 70 N loads poorly; with self-seating it only needs to hold the transients.

## 8. Assumptions and limits of the model

* **Br.**  1.35 T for every bar, uniform through the bar, with mu_r = 1.  Real NdFeB has mu_r about
  1.05, which shifts B0 by a few percent and the ppm figures less.  Real grades vary by a few
  percent, which section 5 prices.
* **Magnetisation.**  Through a 1/4" face, exactly along a face normal.  Not yet confirmed for the
  bars in hand.
* **Geometry.**  The bars are perfect 6.35 x 6.35 x 50.8 mm cuboids at their nominal positions.
  Pocket clearance and seating appear in the field figures only through the tolerance cases.
* **Holder.**  The holder is not magnetic, and no metal near the bars is modelled: not the set screws
  or anything nearby.
* **Water sample.**  r <= 2.1 mm, |z| <= 2.5 mm: a 5 mm tube's water inside the 2929SQ coil.
* **Spread.**  "Spread" is peak to peak, a conservative measure.  The rms figures in the result
  files are about a quarter of it.
* **Gradient.**  0.40 T/m, the probe's z gradient at its 4.49 A cap.  It is used only to translate
  ppm into readout distortion.
* **Split halves.**  The halves are perfect cuboids.  At a 0.08 mm gap, real chamfers and end-face
  flatness matter as much as the gap itself (section 4).

## 9. Reproducing the results

The project's usual Python with MRSpinDynamics on the path, from the repository root.  Run them in
this order, because each later script reads an earlier script's JSON:

```
python magnet_holder/model_long_rods.py          # four bars vs rev 3; lattice convergence
python magnet_holder/model_rod_octet.py          # four bars over smaller samples; eight bars on one radius
python magnet_holder/model_octet_radii.py        # eight bars on two radii         -> magnet_octet_radii.json
python magnet_holder/model_octet_axial.py        # holder limits, z shifts, f0     -> magnet_octet_axial.json
python magnet_holder/model_octet_split.py        # reads magnet_octet_axial.json (RECOMMENDED ring)
python magnet_holder/model_octet_tolerance.py    # reads magnet_octet_axial.json
python magnet_holder/plot_long_rods.py           # reads magnet_octet_axial.json
python magnet_holder/model_octet_forces.py       # reads magnet_octet_axial.json
```

`RECOMMENDED` in `model_octet_axial.py` names the ring the last four use ("20.0": the 20.3 MHz
ring).  The two optimisation scripts take tens of minutes each; the others take minutes.

## 10. Open items

1. **Confirm the magnetisation direction** of the bars in hand: through a face, not along the 2"
   length.  Everything above depends on it.
2. **Measure the ten bars**: field at a fixed distance in a jig (Br), and the direction of that field
   (magnetisation angle).  Use the best-matched eight, with equal bars opposite each other.
3. **Holder design** (rev 4), from sections 3, 6 and 7:
   * machined aluminium, slit lengthwise;
   * bars seated on the side the field pushes them;
   * diagonal bars clamped or bonded against their twist;
   * radial adjustment or shims for at least the diagonal pair radius;
   * non-magnetic screws;
   * an assembly jig.
4. **RF retune to about 20.3 MHz.**  Rev 2's coil and match were designed for 20.17 MHz and rev 3
   retuned them to 18.29 MHz.
5. **x and y gradient coils** for 3D imaging: whether they fit between the 5.5 mm bore and the bars
   (7.8-8.5 mm from the axis), or need a larger bore.
6. **Split halves (optional)**: 16 one-inch N45 bars would allow the 0.08 mm-gap axial shim
   (340 ppm).  Buy them rather than cutting 2" bars; NdFeB machining dust is flammable and the
   cut face is unplated.
7. **Thermal**: the whole magnet drifts 24 kHz/K, and a temperature difference between bars costs
   about 45 ppm per bar per K.  An enclosure, or the aluminium holder's thermal mass, keeps the
   bars together, and the WP6 f0 tracker follows the rest.
