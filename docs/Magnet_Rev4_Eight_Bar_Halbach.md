# Revision 4 candidate: an eight-bar Halbach dipole of 2" N45 bars

**Status: modelled, holder drafted (2026-10-31).**  The aluminium holder exists as CAD and passes its
checks (section 12), but nothing has been made, and the bars' magnetisation direction is not yet
confirmed (see below).  This compares the magnets in hand against rev 3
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

In aluminium the bars stay within 0.2 K of each other per watt of heat from the bore, against 20 K
in PA12.  The magnet as a whole drifts 25 kHz/K, and each average watt in the bore warms it 9 K.
Rigid set screws lose about 10 N of preload per kelvin, so the clamps must be compliant
(section 11).  The drafted holder is a wire-EDM aluminium body with printed end plates; it
passes 149 fit, web and clamp checks (section 12).

A thermostat makes gradient heating a fixed budget instead of a drift (section 13).  It holds the
body 5 K above the room with film heaters on the two x faces, read by a sensor in a hole beside the
-y pocket, and runs through the AD3.  The loop gives the heater back each scan's average gradient
power in advance.  With that, a 0.39 W imaging run moves f0 by 0.1-0.2 kHz instead of 89 kHz, and a
2 K room change by 0.5-1 kHz instead of 47 kHz.  A slow outer loop on f0 itself removes what is
left in steady state.  The 0.54 W of headroom at a 5 K set point is the limit: a sequence averaging
more than that needs a higher set point (about 9 K per watt).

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
| `magnet_holder/model_octet_thermal.py` | `results/magnet_octet_thermal.json` | Thermal expansion, heat from the bore (aluminium against PA12), clamp and bond mismatch |
| `magnet_holder/model_octet_thermostat.py` | `results/magnet_octet_thermostat.json`, `.png` | Thermostat: heater layout, sensor site, four sensors, the loop over a day |
| `magnet_holder/geometry_rev4.py`, `build_holder_rev4.py` | `magnet_holder/out/rev4_*.step`, `.stl` | The rev-4 holder: aluminium body, two PA12 end plates |
| `magnet_holder/check_fit_rev4.py` | (exit status) | 149 checks on the rev-4 holder |
| `magnet_holder/render_holder_rev4.py` | `results/magnet_holder_rev4_views.png` | Views and sections of the rev-4 holder |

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
  * **Eddy currents.** A closed metal ring round the bore is a shorted turn for the RF solenoid,
    whose axis is the bore's.  Slit the holder lengthwise so it is not a closed loop (section 12).
    The z gradient (dBx/dz) puts no net flux through that ring, so the slit does not stop the
    gradient's own eddy currents.  Those flow in local loops in the bore wall, and are to be
    measured once the holder exists.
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
  screws hold 71 N.  In aluminium the threads would carry it, but a rigid screw loses about 10 N of
  preload per kelvin (section 11), so the bar would leave its seat as the holder warms.
* **The diagonal bars need clamping against torque, not just force.**  Pushed into their corner
  they resist only (20.9 + 21.7) N x 3.18 mm = 135 N mm of the 263.  Unclamped they rock until a
  corner meets the pocket wall: up to 6.7 degrees in rev 3's 0.35 mm-oversize pockets, where
  1 degree already costs 1,480 ppm.  Options:
  * 104-131 N of clamping per bar at a safety factor of 2 (three M5 clamps, 35-44 N each, in the
    rev-4 design: section 12).  The clamps must be compliant, such as spring plungers or a set screw
    on an elastomer pad; section 11 shows why;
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
  A rigid screw's preload also changes about 10 N per kelvin (section 11), so no position or
  clamp may depend on one.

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
python magnet_holder/model_octet_thermal.py      # reads geometry_rev4.py
python magnet_holder/model_octet_thermostat.py   # reads magnet_octet_thermal.json (f0 per kelvin)
python magnet_holder/build_holder_rev4.py
python magnet_holder/check_fit_rev4.py      # reads the axial and forces JSON
python magnet_holder/render_holder_rev4.py section
python magnet_holder/render_holder_rev4.py
```

`RECOMMENDED` in `model_octet_axial.py` names the ring the last four use ("20.0": the 20.3 MHz
ring).  The two optimisation scripts take tens of minutes each; the others take minutes.

## 10. Open items

1. **Confirm the magnetisation direction** of the bars in hand: through a face, not along the 2"
   length.  Everything above depends on it.
2. **Measure the ten bars**: field at a fixed distance in a jig (Br), and the direction of that field
   (magnetisation angle).  Use the best-matched eight, with equal bars opposite each other.
3. **Holder (rev 4): drafted, section 12.**  Still open:
   * a quote for the wire-EDM body;
   * the clamps (non-magnetic heavy spring plungers, or set screws on elastomer pads);
   * shims for the diagonal pair radius;
   * the assembly jig;
   * the base plate's new mounting holes (`base/` still describes rev 3);
   * the slit ring's deflection under the 70 N loads (not computed; the loads sit next to the
     pocket walls that carry them).
4. **RF retune to about 20.3 MHz.**  Rev 2's coil and match were designed for 20.17 MHz and rev 3
   retuned them to 18.29 MHz.
5. **x and y gradient coils** for 3D imaging: whether they fit between the 5.5 mm bore and the bars
   (7.8-8.5 mm from the axis), or need a larger bore.
6. **Split halves (optional)**: 16 one-inch N45 bars would allow the 0.08 mm-gap axial shim
   (340 ppm).  Buy them rather than cutting 2" bars; NdFeB machining dust is flammable and the
   cut face is unplated.
7. **Thermal (sections 11 and 13)**:
   * The whole magnet drifts 25 kHz/K.
   * Each average watt dissipated in the bore warms it about 9 K, with a 28-minute time constant.
   * Aluminium keeps the bars within 0.2 K of each other per watt.
   * The thermostat (section 13) is modelled, not built.  Still open:
     * the sensor hole in the body and its lead's hole through the near end plate (not yet in
       the CAD);
     * the heater films (bifilar, about 72 ohm each);
     * the converter board and the MOSFET;
     * the heater's stray field, measured as f0 with the heater on and off;
     * the sequence validator's check of average gradient power against the headroom;
     * the water sample's own temperature, which the magnet's thermostat does not hold.

## 11. Thermal effects with an aluminium holder

`model_octet_thermal.py` covers three effects on the rev-4 holder's geometry (section 12).

### Uniform temperature change

The holder's datum faces move with its expansion: aluminium 23.6 ppm/K, PA12 about 100 for
comparison.  The bars grow with NdFeB's own expansion: +5.2 ppm/K along the magnetisation and
-0.8 across it.  Br falls 0.12 %/K.  Each effect alone, for +10 K:

| Effect | Delta f0 | In ppm/K | Water spread |
|---|---|---|---|
| Aluminium expansion | -0.88 kHz/K | -44 | +2.6 ppm per 10 K |
| PA12 expansion (comparison) | -4.03 kHz/K | -199 | +11.3 ppm per 10 K |
| Br | -24.36 kHz/K | -1,200 | 0 |
| **Aluminium, all together** | **-25.23 kHz/K** | **-1,243** | **+2.6 ppm per 10 K** |

The aluminium's expansion adds 3.6 % to the Br drift.  It does not change the uniformity, because
it scales the whole ring.

### Heat from inside the bore

The gradient traces on the probe boards are the heat source: 485 mOhm, 9.8 W at the 4.49 A cap
while on.  Average power is 0.485 I^2 x duty: for example 0.39 W for a 4 A readout of 5 ms every
100 ms.

The model is a steady 2-D conduction solve on the z = 0 section at a 0.1 mm grid:

* aluminium 167 W/m K or PA12 0.2, NdFeB 9, air in the pocket clearances;
* heat in at the bore;
* heat out by 10 W/m^2 K convection from the four outer faces.

Per watt:

| Holder, where the heat enters | Bars' mean rise | Spread between bars | Delta f0 | Water spread |
|---|---|---|---|---|
| Aluminium, uniformly round the bore | 12.6 K | 0.02 K | -318 kHz | +3 ppm |
| Aluminium, through the two board flats | 12.6 K | 0.01 K | -318 kHz | +3 ppm |
| Aluminium, through the top flat only | 12.6 K | 0.19 K | -318 kHz | +15 ppm |
| PA12, uniformly | 20.0 K | 0.78 K | -575 kHz | +35 ppm |
| PA12, through the two flats | 20.0 K | 3.7 K | -578 kHz | +384 ppm |
| PA12, through the top flat only | 20.0 K | 19.6 K | -578 kHz | **+5,543 ppm** |

Two conclusions:

* **The magnet's mean temperature is set by convection, whatever the holder.**  The 2-D model
  leaves out the end faces.  Counting them, the lumped model gives **9.1 K per watt (about
  -230 kHz) with a 28-minute time constant** (187 J/K, 0.11 W/K).  Average gradient power is
  therefore an f0 budget.  The WP6 tracker follows the drift, and a fan or a heat path to the base
  plate would lower the 9.1 K/W.
* **Aluminium keeps the bars together.**  Per watt they differ by at most 0.19 K and 15 ppm.
  A nylon holder would let one-sided heating spread them by 20 K and 5,500 ppm.

### Where aluminium holds NdFeB

* **Rigid set screws let go as the aluminium warms.**  Over a bar's width plus the screw's thread,
  the aluminium grows 0.19 um/K more than the NdFeB and the stainless screw.  A rigid set screw
  on NdFeB is stiff, about 50 N/um (an ESTIMATE), so it loses about **10 N of preload per kelvin**.
  A 44 N clamp is gone after about 5 K.
  * A spring plunger giving 40 N over 1 mm of stroke changes by 0.008 N/K.
  * Hence the rev-4 rules: every position is set by the field pushing a bar onto its datum
    faces, and every clamp that matters (the diagonal bars') is compliant.
* **A rigid bond along the bar fails.**  A 50 um epoxy line the full length of the bar shears
  1.2 % per kelvin: 25 % over a 20 K swing.  If the bars are bonded, use a flexible adhesive or a
  short central bond.
* **Along z:** the bars grow 1.24 um/K less than the body.  The 0.1 mm of room at each end
  covers 161 K.

## 12. The rev-4 holder

![Rev-4 holder: exploded view, sections and the far plate](../results/magnet_holder_rev4_views.png)

*Top left: the body and the two end plates, exploded.  Top right: the section, with the seated
bars (red: magnetisation), the probe stack and the tube.  Bottom left: the screws that push each
bar onto its datum faces.  Bottom right: the far plate's engraving.*

`geometry_rev4.py` holds every dimension.  `build_holder_rev4.py` writes STEP and STL files for
three parts, and `check_fit_rev4.py` runs 149 checks.

### The body

Machined 6061-T6 aluminium, 38.96 x 38.96 x 51.0 mm with 4 mm edge fillets; about 142 g.

* **Construction.**  Every cavity runs the full length, so the profile is one wire-EDM job, which
  holds positions to a few um (the field needs about 10 um).  The holes are drilled and tapped
  afterwards.
* **Mounting.**  The bottom face sits on the base plate at the rev-3 axis height (19.48 mm), held
  by four M3 screws from below.  The rev-3 base plate's holes do not match; `base/` still describes
  rev 3.
* **The rev-3 bore, unchanged.**  The 11.0 mm circle with the coil/board flats; the probe boards
  and the 2929SQ coil fit as before.

### The pockets

There are eight pockets, each 6.65 mm square: 0.15 mm per side over a nominal bar, taking bars of
6.25-6.45 mm.  Each bar seats on the side the field pushes it (section 7), so the magnets hold
themselves on their datum faces at any temperature:

| Bars | Field pushes them | Seat | Held by |
|---|---|---|---|
| +-x (pulled in 3-69 N) | in | 30-degree bevels at the bore side (centre them sideways) | the field; 2 M3 set screws (4 M2.5 either side of the slit) for the transients while the ring fills |
| +-y (pushed out 11-71 N) | out | 30-degree bevels at the outer side | the field alone: no screws |
| diagonal (20.9 N in along x, 21.7 N out along y) | into a corner | the corner of its inner-x and outer-y walls, with a 0.35 mm relief for the bar's edge chamfer | the field, plus 3 M5 compliant clamps against the 263 N mm twist |

Each bar position is checked against the field model: R_AX = 11.688 mm and R_DG = 12.283 mm, equal
to `model_octet_axial.py`'s ring.

### The clamps

The diagonal clamps push along x onto each bar's x datum, 2.6 mm from its inner-y edge.  That
gives them the longest lever about the corner the bar would pivot on.

`check_fit_rev4.py` takes the full-ring force and every stage of filling from the force model,
with a safety factor of 2 on the torque.  The clamps need **104-131 N per bar, 35-44 N per clamp**.
In line with the pivot corner they could not hold at all, which the check confirms it detects.

### Walls and webs (as checked)

| Between | Minimum |
|---|---|
| Neighbouring pockets | 1.84 mm (limit 1.5) |
| Pocket and bore | 2.08 mm |
| Bars and the outer surface | 4.34-4.44 mm (thread length for the screws) |
| Every screw hole and any other cavity | at least 0.80 mm (the M2.5 holes either side of the slit) |

### The slit

A 0.3 mm slit along y = 0 runs from the bore through the +x pocket to the outside.  A section at
z = 6 has seven closed pockets: the bore and the +x pocket are open to the outside, so no
aluminium ring encircles the RF coil.

### End plates

Printed PA12 (JLC3DP, as rev 3), 3 mm thick, each held by four M2 screws.

* **Retention.**  They retain the bars along z with 0.1 mm of room each, and close no conducting
  ring.
* **Markings.**  Each carries an engraved arrow over each pocket showing that bar's magnetisation
  (0.6 mm deep, 0.9 mm strokes).
* **Far plate (-z).**  It has the tube hole, and a long B0 arrow below the -y pocket.
* **Near plate (+z).**  It has the bore opening the probe boards go through.
* **Paddle tips.**  The probe paddle tips (14 mm beyond the coil centre) now sit inside the 51 mm
  body, so no slot holds them.  The bore flats guide the boards along their length.

### Checks (`check_fit_rev4.py`, all 149 pass)

* **Placement:** bar positions against the field model.
* **Bars:** every bar at three widths, seated without overlap.  Each also touches its seat
  0.02 mm further in, so the seat really holds it.
* **Fit:** the boards, coil and tube clear the body and both plates.
* **Webs and the slit:** every web, as tabulated above, and the slit's break.
* **Clamps:** their sense and force.
* **Checks that must fail, and do:** a bar 0.2 mm too wide, a coil 0.6 mm too wide, and clamps in
  line with the pivot.

## 13. A thermostat against gradient heating

![Thermostat: sensor maps, the day's inputs and f0 under each loop](../results/magnet_octet_thermostat.png)

*Top left and centre: how far the bars' f0 moves when a sensor at each point is held fixed, per watt
of gradient and per kelvin of room (black outline: where a sensor hole fits; red: the heaters).  Top
right: the day's gradient power, room and heater power.  Bottom: f0 under each loop, then zoomed,
then the sensors compared.*

`model_octet_thermostat.py` uses section 11's conduction section, with the end faces' loss added so
that it matches the lumped model (9.2 K/W).  The body is held a few kelvin above the room.  Whatever
the gradient adds, the heater gives back, so the magnet sees the same total power every time.

### The hardware, through the AD3

* **Heater.**  Two 30 x 50 mm polyimide film heaters, one on each x face, about 72 ohm each,
  wired in parallel from their own 12 V supply.  That gives 4 W at full power, enough to warm the
  magnet 5 K in minutes rather than an hour.
  * A free DIO line (DIO11) drives a logic-level MOSFET.
  * The heater is time-proportioned over about 10 s, and its state changes only between scans, so
    no switching edge lands in an acquisition.
  * The films' pattern is bifilar (non-inductive), so their current makes no net field at the sample.
  * They are not powered from V+, which feeds the AFE.
* **Sensor.**  A converter on SPI on the free DIO3-6, read by the host between scans: the AD3's
  DIO0-2, 8-10 are already taken (`docs/Software_Interface_Scope.md`).
* **Loop.**  Runs in the host software, every 5 s:
  * a PI loop on the sensor;
  * feedforward: the heater gives up each scan's average gradient power, 0.485 I^2 x duty, which
    the sequence knows before it runs;
  * a slow outer loop (900 s) that trims the sensor's set point from f0, which the WP6 tracker
    measures once a minute.  It pauses while the heater sits at a limit.

### Where the heater goes

At the 0.54 W that holds the body 5 K over the room:

| Heater films on | Spread between bars | Water spread, against uniform warming |
|---|---|---|
| Top face only | 0.113 K | +6.6 ppm |
| Top and bottom faces | 0.011 K | +0.3 ppm |
| **Both x faces** | **0.012 K** | **0.0 ppm** |

One-sided heating tilts the ring.  The x faces were chosen over top and bottom because the bottom
face sits on the base plate, which would take part of the heat.  The x films cover the set-screw
and clamp holes, so they go on after the clamps are set, or are cut around them.

### Where the sensor goes

With the sensor held fixed, the bars still move by the difference between how the heater and the
gradient reach the sensor and how they reach the bars (map above).  The sensor is in a 3 mm blind
hole, 10 mm deep from an end face, clear of the pockets, the slit, the end plates' tapped holes and
the diagonal clamps.  With the x-face heaters:

| Sensor site | f0 per W of gradient | f0 per K of room |
|---|---|---|
| **Hole beside the -y pocket, (5.6, -14.1) mm** (best that fits) | -0.21 kHz | -0.013 kHz |
| On the top face, centre (a surface sensor) | -0.31 kHz | -0.004 kHz |
| Hole in the +x+y corner, (12.8, 16.2) mm | -0.62 kHz | -0.025 kHz |

Unregulated, the same watt moves f0 by 233 kHz.  With symmetric heaters the site matters little.
With the top-face heater alone, the corner hole would leave 3.6 kHz per W.

### Which sensor

The figures per reading are ASSUMED from typical datasheet values:

| Sensor and converter | Noise per 1 s reading | Step | Error per K of room at the converter |
|---|---|---|---|
| Type-T thermocouple + MAX31856 | 0.02 K | 0.008 K | 0.03 K (cold-junction compensation) |
| PT1000 + MAX31865 | 0.005 K | 0.031 K | 0.0026 K (10 ppm/K reference) |
| 10 k NTC thermistor + ADS1220 (24-bit, ratiometric) | 0.0005 K | none | 0.0003 K |

Use type T, not type K: K's alumel leg is ferromagnetic.  The AD3's own scope inputs are not an
option: they are the NMR receiver, and a 0.3 mV step is 7 K of thermocouple.

### Over a day

The plant from heater to sensor is 9.2 K/W with a 29-minute time constant and about 5 s of delay,
and the PI is set for a 2-minute closed loop (kp 1.5 W/K, ti 500 s).

The day: 0.39 W imaging from 1 h to 3 h; the room rising 2 K from 4 h to 4.5 h; 1.6 W of CPMG
readout from 5.5 h for 20 min.  f0 change, sensor in the best hole:

| Loop | Imaging, worst | Imaging, after 2 h | Room, worst | Room, after 1 h | Noise, quiet |
|---|---|---|---|---|---|
| No thermostat | 89 kHz | -89 kHz | 47 kHz | -47 kHz | 0 |
| NTC, PI | 4.6 kHz | -0.08 kHz | 1.0 kHz | -0.01 kHz | 1 Hz rms |
| **NTC, PI + feedforward** | **0.11 kHz** | **-0.08 kHz** | **1.0 kHz** | **-0.01 kHz** | **1 Hz rms** |
| NTC, PI + feedforward + f0 | 0.11 kHz | 0.00 kHz | 0.54 kHz | +0.03 kHz | 4 Hz rms |
| Thermocouple, PI + feedforward | 0.18 kHz | -0.11 kHz | 1.5 kHz | **+1.46 kHz** | 39 Hz rms |
| Thermocouple, PI + feedforward + f0 | 0.18 kHz | +0.03 kHz | 0.78 kHz | 0.00 kHz | 39 Hz rms |
| PT1000, PI + feedforward | 0.25 kHz | -0.25 kHz | 1.1 kHz | -0.14 kHz | 0 |
| PT1000, PI + feedforward + f0 | 0.38 kHz | +0.24 kHz | 0.53 kHz | +0.16 kHz | 37 Hz rms |

* **Feedforward does most of the work.**  Without it, the PI sees the gradient's heat only after it
  has reached the sensor, and f0 dips 4.6 kHz.
* **The room is the harder disturbance.**  It reaches the bars and the sensor along different paths,
  so f0 moves about 1 kHz while the room ramps, and comes back.
* **Thermocouple.**  Its cold junction follows the room, a lasting 1.5 kHz for 2 K, and its noise
  shows as 39 Hz rms.  The f0 loop removes the first but not the second.
* **PT1000.**  The MAX31865's 0.031 K step is 0.8 kHz of f0.  Alone it settles anywhere inside one
  step; with the f0 loop it hunts between steps.
* **NTC.**  It wins on every line.  With the f0 loop its absolute accuracy and ageing stop
  mattering.
* **Headroom.**  The CPMG run, 1.6 W against 0.54 W of headroom, drives the heater to zero and f0
  still drops 147 kHz, whatever the sensor.  The set point must exceed the largest average gradient
  power times 9.2 K/W, plus the room's swing.  For that run it would be about 17 K over the room,
  costing about 1.8 W of heater power standing.  The sequence validator should refuse a sequence
  whose average gradient power exceeds the headroom.  A fan, which raises the 0.11 W/K, is the other
  way to buy headroom.

### Limits of this model

* **Geometry.**  2-D: the gradient heat is spread along the body.  The sensor's 10 mm-deep hole
  reads near the end, where the end loss is larger than the section's average.
* **Gradient heat path.**  It all enters the body at the board flats.  Heat that goes into the tube
  and the water instead is not counted, and the water's own temperature is not modelled.  Water's
  diffusion coefficient moves 2.4 %/K, so diffusion measurements need the sample's temperature
  separately.
* **Linearity.**  Exact for this linear plant.  The heater limits are applied in the loop.
* **Sensor and f0 noise.**  Assumed: f0 at 20 Hz rms once a minute.  Sensor ageing and the heater's
  own stray field are not modelled.
