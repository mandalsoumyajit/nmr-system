# Revision 4 candidate: an eight-bar Halbach dipole of 2" N45 bars

**Status: modelled, holder drafted (2026-11-01).**  The aluminium holder exists as CAD and passes its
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
| **Eight 2" bars on two radii, 16.5 MHz, room for a 3D gradient set** | **1,657 ppm** | **27 kHz** | **1.6 mm** | About 3 pixels across 5 mm |
| Eight positions of two 1" halves, 0.15 mm gap | 427 ppm | 7 kHz | 0.4 mm | About 12 pixels (needs shorter bars) |

In the eight-bar ring, the axial bars sit at 13.10 mm and the diagonal bars at 13.41 mm.  The ring is
sized for room, not field: its diagonal pockets leave room for the plus-shaped slot a 3D gradient
stack needs (section 3).

Sliding whole 2" bars along z makes things worse.  The holder must place bars to about 10 um across
the axis, lock their rotation, and hold them at a uniform temperature.  The bars should be matched
in Br.

The forces are about three times rev 3's: 45-46 N on the axial bars, and 30 N plus a 206 N mm twist
on the diagonal bars.  Each bar should seat on the side the field pushes it, the diagonal bars must be
clamped or bonded against the twist, and the thin slot-side walls favour aluminium (section 7).

In aluminium the bars stay within 0.34 K of each other per watt of heat from the slot, against 32 K
in PA12.  The magnet as a whole drifts 20.5 kHz/K, and each average watt in the slot warms it 7.6 K.
Rigid set screws lose about 10 N of preload per kelvin, so the clamps must be compliant
(section 11): a brass set screw on a polyurethane pad, with nothing magnetic near the bars.
The drafted holder is a wire-EDM aluminium body with printed end plates; it
passes 167 fit, web and clamp checks (section 12).

A thermostat makes gradient heating a fixed budget instead of a drift (section 13).  Film heaters
on the two x faces hold the body 7 K above the room, a small fan across it sets what that costs
(2.77 W, enough to give back a 1.6 W CPMG run and a 2 K room rise), a sensor in a hole below the
-y pocket reads it, and the AD3 closes the loop.  The heater gives back each scan's average gradient
power in advance, scaled by how much of the coil's heat reaches the holder, which an 8-hour
commissioning run identifies from f0.  With that, a PI loop (option A) holds f0 within 0.07 kHz
through imaging and 0.25 kHz through the CPMG run; model-predictive control on the same identified
model (option B) within 0.05 and 0.20 kHz.  A 2 K room change moves f0 1.0-1.2 kHz while it ramps,
and a slow loop on f0 itself removes what is left.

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
| `magnet_holder/model_octet_axial.py` | `results/magnet_octet_axial.json` | Holder limits, axial bar shifts, the ring at 16.5, 18.3, 20.0 and 22.0 MHz |
| `magnet_holder/model_octet_split.py` | `results/magnet_octet_split.json` | Why shifting whole bars fails, and what split bars would do |
| `magnet_holder/model_octet_tolerance.py` | `results/magnet_octet_tolerance.json` | One bar off, against the recommended ring |
| `magnet_holder/plot_long_rods.py` | `results/magnet_long_rods_maps.png` | Field maps, four bars against eight |
| `magnet_holder/model_octet_forces.py` | `results/magnet_octet_forces.json` | Forces and torques on each bar: full ring, while filling, sliding in, split halves |
| `magnet_holder/model_octet_thermal.py` | `results/magnet_octet_thermal.json` | Thermal expansion, heat from the slot (aluminium against PA12), clamp and bond mismatch |
| `gradients/model_gradient_study.py` | `results/gradient_study.json` | A 3D gradient set: board stacks in the bore or a plus-shaped slot, wires checked, built-in shield (docs/Gradient_Set_3D.md) |
| `gradients/model_gradient_stack.py` | `results/gradient_stack.json` | The gradient stack layer by layer: which copper carries which gradient, its eddy currents, power at need |
| `gradients/cut_stack_traces.py` | `results/gradient_traces.json`, `.png` | The stack's windings cut into PCB traces, design-rule checked, Biot-Savart |
| `magnet_holder/model_octet_thermostat.py` | `results/magnet_octet_thermostat.json`, `.png` | Thermostat: cooling and headroom, heater layout, sensor site, four sensors, PI and MPC on an identified model over a day |
| `magnet_holder/geometry_rev4.py`, `build_holder_rev4.py` | `magnet_holder/out/rev4_*.step`, `.stl` | The rev-4 holder: aluminium body, two PA12 end plates |
| `magnet_holder/check_fit_rev4.py` | (exit status) | 167 checks on the rev-4 holder |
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

The first limits came from keeping the rev-3 bore: the 11.0 mm circle with flats for the coil and
boards (`magnet_holder/geometry.py`).  They are:

* **Axial bars** sit behind the 0.90 mm bore wall, at rev 3's radius or further out.  All four share
  one radius to keep the ring's symmetry, so the top/bottom flat sets the limit: **r_ax >= 9.10 mm**.
* **Diagonal bars** point a corner at the bore.
  * The pocket corner keeps 0.90 mm from the 5.5 mm bore circle.
  * The pocket keeps **1.5 mm of holder between it and each neighbouring pocket**.  I chose 1.5 mm
    for strength along a 2" pocket, and it is the limit that binds: **r_dg >= 11.60 mm**.

These limits assume the diagonal pocket's inner corner meets the bar's.  Where each bar should
actually seat is set by the forces (section 7).

**The 3D gradient set wants more.**  The rev-3 bore cannot hold dBx/dy or dBx/dz coils, so the
holder replaces it with a plus-shaped slot between the pockets, every wall 0.9 mm from a pocket.  A
laminated board stack fills the slot's arms along x ([Gradient_Set_3D.md](Gradient_Set_3D.md)).
Their height is set by the diagonal pockets: r_dg / sqrt2 - 4.375 mm.  Each wide board over the coil
is about 0.6 mm and carries three or four gradient layers, and the copper keeps 0.25 mm from the
aluminium.

The frequency is free above rev 3's 18.29 MHz, up to the receiver band's 22.3 MHz edge (15.1-22.3
MHz: the passband and band-pass sampling at 25 MS/s).  Each ring is re-tuned within those limits:

| f0 | r_ax | r_dg | B0 | Water p-p (axial / transverse) | Water kHz | Coil p-p | Distortion |
|---|---|---|---|---|---|---|---|
| **16.50 MHz** | **13.099 mm** | **13.408 mm** | **387.5 mT** | **1,657 ppm (1,133 / 524)** | **27.3** | **6,919 ppm** | **1.60 mm** |
| 18.30 MHz | 12.377 mm | 12.833 mm | 429.8 mT | 1,444 ppm (991 / 453) | 26.4 | 6,448 ppm | 1.55 mm |
| 20.00 MHz | 11.775 mm | 12.371 mm | 469.7 mT | 1,277 ppm (879 / 398) | 25.5 | 5,883 ppm | 1.49 mm |
| 22.00 MHz | 11.169 mm | 11.883 mm | 516.7 mT | 1,114 ppm (770 / 344) | 24.5 | 6,110 ppm | 1.43 mm |

Each row alternates "r_ax for B0" and "re-tune r_dg" until r_ax settles.  The 16.5 and 20.0 rows
instead end with r_dg stepping between two values 0.05 mm apart; r_ax is recomputed for the final
r_dg, so B0 is exact, and moving r_dg 0.05 mm either way spreads more.

**The spread in kHz hardly depends on f0**: 27 to 24.5 kHz across the band, while the ppm figure
falls by a third.  The ppm figure falls only as fast as B0 rises.  So the imaging distortion, 1.4 to
1.6 mm across 5 mm, is nearly the same for every choice.  The frequency is chosen for SNR, receiver
margin and room, not uniformity.

**Recommended: the 16.5 MHz ring.**  Its x-arms are 5.11 mm tall, which holds two wide boards and
seven gradient layers: enough for a 1 mm slice, 16 readout pixels and 32 phase steps at once.  The
18.3 MHz ring's (4.70 mm) holds one board, the 20 MHz ring's (4.37 mm) a thinner one.  It costs
field: 387.5 mT against 470 at 20 MHz, and so signal.  It is inside the receiver band (15.1-22.3
MHz), 1.4 MHz above its lower edge, and the RF coil needs retuning to it (section 10).

![|B| over the coil interior: four bars in the rev-3 holder against the recommended eight-bar ring](../results/magnet_long_rods_maps.png)

*|B| in ppm from the centre over the 2929SQ coil interior.  Left: four 2" bars at 9.10 mm.  Right:
the recommended (16.5 MHz) eight-bar ring.  Top: the z = 0 plane.  Bottom: the y = 0 plane.  The black contours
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
cut in half.  At the recommended 16.5 MHz ring, with two 1" halves per position:

| Gap between halves | B0 | f0 | Water p-p (axial / transverse) | Coil p-p | Distortion |
|---|---|---|---|---|---|
| 0 (one 2" bar) | 387.5 mT | 16.50 MHz | 1,658 ppm (1,134 / 524) | 6,920 ppm | 1.61 mm |
| 0.05 mm | 386.4 mT | 16.45 MHz | 1,245 ppm (839 / 406) | 5,782 ppm | 1.20 mm |
| 0.08 mm | 385.7 mT | 16.42 MHz | 996 ppm (661 / 353) | 5,127 ppm | 0.96 mm |
| 0.10 mm | 385.2 mT | 16.40 MHz | 829 ppm (542 / 328) | 4,827 ppm | 0.80 mm |
| 0.12 mm | 384.8 mT | 16.38 MHz | 663 ppm (423 / 302) | 4,647 ppm | 0.64 mm |
| **0.15 mm** | **384.1 mT** | **16.35 MHz** | **427 ppm (243 / 264)** | **4,545 ppm** | **0.41 mm** |
| 0.20 mm | 382.9 mT | 16.30 MHz | 609 ppm (62 / 314) | 5,105 ppm | 0.58 mm |
| 0.30 mm | 380.6 mT | 16.21 MHz | 1,439 ppm (663 / 631) | 6,861 ppm | 1.37 mm |

A gap of about 0.15 mm, roughly 0.006" shim stock, cuts the water spread almost fourfold to 427 ppm
(0.4 mm distortion, about 12 pixels across 5 mm).  It also halves the transverse term.  The larger
ring wants a wider gap than a smaller one would (0.08 mm at 20.3 MHz).  It is a sharp knob: 0.03 mm
less adds 236 ppm, 0.05 mm more 182 ppm.  At that scale the bars' end-face
flatness, chamfers and end-region magnetisation matter as much as the model, so the gap would be
set by shimming on the NMR signal, not taken from this table.

Opposite pairs slid far apart get no better at the 16.5 MHz ring.  From dz = 18 to 30 mm the water
spread is 16,900-223,000 ppm: 21,735-74,442 ppm for the axial pairs alone, and 39,093-223,336 ppm
with every pair slid in the same sense.

## 5. How exactly the holder must place the bars

One bar moved or changed at a time, on the recommended 16.5 MHz ring (ideal: 1,657 ppm over the
water, f0 16.500 MHz):

| One bar | Water p-p | Added | Delta f0 |
|---|---|---|---|
| Axial bar radial +0.05 mm | 2,127 ppm | +470 | -16.76 kHz |
| Axial bar sideways +0.05 mm | 2,490 ppm | +833 | -0.08 kHz |
| Axial bar radial +0.01 mm | 1,724 ppm | +67 | -3.37 kHz |
| Axial bar sideways +0.01 mm | 1,766 ppm | +109 | -0.00 kHz |
| Diagonal bar radial +0.05 mm | 2,244 ppm | +587 | -15.59 kHz |
| Axial bar along z +0.5 mm | 1,664 ppm | +7 | -0.00 kHz |
| Magnetisation 1 degree off | 2,928 ppm | +1,271 | -0.32 kHz |
| Br 1 % low | 2,080 ppm | +423 | -23.02 kHz |
| 1 K warmer (Br -0.12 %) | 1,695 ppm | +38 | -2.76 kHz |

The bars must be placed to about 10 um across the axis.  Along the axis they are forgiving
(0.5 mm costs 7 ppm).  A 1-degree magnetisation error, which comes from the magnet itself as well
as from rotation in the pocket, costs more than any position error here.

For the four-bar rev-3-style layout the same cases are 5-10 times larger: +4,416 ppm for 0.1 mm
radial and +3,637 ppm for 1 degree (`results/magnet_long_rods.json`).

## 6. What this means for the holder and the rest of the system

* **Positioning at the 10 um level, or adjustable.**  One bar 0.05 mm off adds 470-830 ppm
  to the 1,657.  Pockets that seat each bar against datum faces on the side the field pushes it
  (section 7) are the minimum.  Radial adjustment per bar,
  or per diagonal group, makes r_dg a shim knob.
* **Matched bars.**  One bar with 1 % less Br costs about 420 ppm.  Measure all ten bars with
  a Hall probe in a fixed jig, use the eight closest, and put equal pairs opposite each other
  (phi and phi + 180, magnetised the same way).
* **Rotation.**  A 1-degree error costs about 1,300 ppm.  The diagonal bars' torque needs clamping or
  bonding (section 7).  The ten bars' magnetisation-angle spread is worth measuring too.
* **Temperature.**  Br falls 0.12 %/K, so the whole magnet drifts 20 kHz/K at 16.5 MHz.  The WP6
  f0 tracker follows slow drift.  A temperature difference between bars adds about 38 ppm per bar
  per K, so an aluminium holder's thermal uniformity helps.
* **An aluminium holder** brings two problems:
  * **Eddy currents.** A closed metal ring round the bore is a shorted turn for the RF solenoid,
    whose axis is the bore's.  Slit the holder lengthwise so it is not a closed loop (section 12).
    The probe's four-wire gradient (dBx/dx, its wires along the bore) puts no net flux through that
    ring, so the slit does not stop the gradient's own eddy currents.  Those flow in local loops in
    the bore wall, and are to be measured once the holder exists.
  * **Coil loading.** At 16.5 MHz aluminium's skin depth is about 20 um, so a metal bore wall near the
    coil acts as a shield and lowers the coil's inductance and Q.  Keep the metal several mm from
    the coil, or line the bore with plastic.
* **Room for gradients.**  3D imaging needs dBx/dy and dBx/dz coils as well as the probe's dBx/dx.
  They do not fit the rev-3 bore (8 and 0.8 mT/m per A), so the holder opens a plus-shaped slot
  between the pockets for a laminated board stack ([Gradient_Set_3D.md](Gradient_Set_3D.md)).
  The slot's x-arms are what set this ring's size (section 3).  The stack's copper sits closer to the
  aluminium than the probe's wires did, so its eddy currents need pre-emphasis.

## 7. Forces: three times rev 3, and the diagonal bars twist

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

### On each bar, recommended 16.5 MHz ring

| Bar | Full ring | Direction | While the ring fills | Torque about its own axis |
|---|---|---|---|---|
| +-x (axial, on B0) | **45.3 N** | pulled **in** at every stage (2 to 45 N) | up to 29 N sideways | 0 in the full ring; up to 145 N mm while filling |
| +-y (axial, across B0) | **46.3 N** | pushed **out** at every stage (8 to 46 N) | up to 29 N sideways | 0 in the full ring; up to 114 N mm while filling |
| Diagonal | **30.1 N** | sideways toward the +-y neighbour (see below) | 21 to 30 N | **206 N mm** (up to 226 while filling) |

A diagonal bar's force has two parts:

* 20.9 N into the wall shared with the neighbouring axial pocket;
* 21.6 N away from the wall on its other side.

Order used: +x, -x, +y, -y, then the diagonal pairs.

### Inserting the last bar along z

A bar inserted last, sliding in along z, feels at most 3.2 N along z.  An axial bar is drawn in;
a diagonal bar is pushed back out by 0.35 N.

The sideways forces build as the bar enters: for a +-y bar, 27 N at half depth.  So the bar drags
on its seat with friction, and needs a non-magnetic push rod and a jig.  Bars at 46 N pinch
fingers and chip.

Filled in the order above, no axial bar goes in last.  `model_octet_assembly.py` slides every
bar in with the ones before it seated:

* **The push** peaks at 6-15 N on the last diagonal bar (friction coefficient 0.2-0.5).
* **The draw-in** is at most 0.6 N, so a bar never runs ahead of the rod.
* **The seated bars** are pushed back toward the open end, by up to 2.3 N.  The +x bar is the
  exception friction cannot hold: while the -x bar goes in, its seat force is 0.1 N.

The assembly jig (section 12) is sized for these.

### Split halves

Two 1" halves 0.08 mm apart **attract** with 13.5 N (the force model's gap; the field now wants
about 0.15 mm, section 4).  This bar shape, four times longer than it is
wide, attracts end to end, even though far apart the same pair repels as two dipoles.  So a shim
spacer between the halves stays in compression and needs no end stop.

### What this means for the holder

* **Seat each bar on the side the field pushes it.**  Every force keeps its direction while the
  ring fills, so the magnets seat themselves and the set screws only take the transients:
  * the +-x bars on slot-side datum faces;
  * the +-y bars on outer-side datum faces;
  * each diagonal bar in the corner between its shared wall and its outer wall.

  Rev 3's scheme (every bar seated on the bore side, screws pushing in) would make the +-y bars'
  screws hold 46 N.  In aluminium the threads would carry it, but a rigid screw loses about 10 N of
  preload per kelvin (section 11), so the bar would leave its seat as the holder warms.
* **The diagonal bars need clamping against torque, not just force.**  Pushed into their corner
  they resist only (20.9 + 21.6) N x 3.18 mm = 135 N mm of the 206.  Unclamped they rock until a
  corner meets the pocket wall: up to 6.7 degrees in rev 3's 0.35 mm-oversize pockets, where
  1 degree already costs 1,270 ppm.  Options:
  * 74-95 N of clamping per bar at a safety factor of 2 (three M5 clamps, 25-32 N each, in the
    rev-4 design: section 12).  The clamps must be compliant (section 11 shows why): a brass set
    screw on a polyurethane pad.  This is the one chosen;
  * a close-fitting machined pocket plus adhesive (low-viscosity epoxy, wicked in after shimming),
    as Halbach arrays are usually built.  Rejected: a seated bar touches its datum faces and leaves
    0.3 mm on the others over 51 mm, which epoxy will not reliably fill, and a rigid full-length
    bond shears 1.2 % per kelvin (section 11).
  * Spring plungers were rejected too.  Their springs (cold-drawn stainless) and hardened ball tips
    are magnetic: twelve matched springs only lower f0, but one odd one adds 20-450 ppm, depending
    on how magnetic it is.
* **The slot-side wall under the +-x bars.**  It carries 45 N over a 7.05 mm span: 3.9 MPa in a
  0.90 mm wall, clamped at both ends.
  * In PA12 (E about 1.7 GPa) the wall deflects about 8 um before it creeps, which is the same
    size as the position tolerance.
  * In aluminium (E 69 GPa) it deflects 0.2 um.

  This and the torque are the strongest arguments for a machined aluminium holder, slit as in
  section 6.  The 1.5 mm walls between pockets see 20.9 N: 0.6 MPa.
* **Set screws** in aluminium are brass.  316 stainless is non-magnetic only when annealed;
  cold-headed screws can be weakly magnetic, and nothing magnetic goes near the bars.  In PA12 a tapped M3
  would carry the 46 N loads poorly; with self-seating it only needs to hold the transients.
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
* **Split halves.**  The halves are perfect cuboids.  At a 0.15 mm gap, real chamfers and end-face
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
python magnet_holder/model_octet_assembly.py     # reads magnet_octet_axial.json -> magnet_octet_assembly.json
python magnet_holder/model_octet_thermal.py      # reads geometry_rev4.py
python magnet_holder/model_octet_thermostat.py   # reads magnet_octet_thermal.json (f0 per kelvin)
python magnet_holder/build_holder_rev4.py
python magnet_holder/check_fit_rev4.py      # reads the axial and forces JSON
python magnet_holder/render_holder_rev4.py section
python magnet_holder/render_holder_rev4.py
python magnet_holder/build_jig_rev4.py
python magnet_holder/check_jig_rev4.py       # reads magnet_octet_assembly.json
python magnet_holder/render_jig_rev4.py
```

`RECOMMENDED` in `model_octet_axial.py` names the ring the scripts after it use ("16.5": the
16.5 MHz ring).  The two optimisation scripts take tens of minutes each; the others take minutes.

## 10. Open items

1. **Confirm the magnetisation direction** of the bars in hand: through a face, not along the 2"
   length.  Everything above depends on it.
2. **Measure the ten bars**: field at a fixed distance in a jig (Br), and the direction of that field
   (magnetisation angle).  Use the best-matched eight, with equal bars opposite each other.
3. **Holder (rev 4): drafted, section 12.**  Still open:
   * a quote for the wire-EDM body;
   * the clamps' pads: buy the 95A polyurethane sheet, and measure one pad's force against
     compression before setting the twelve (section 12, The clamps);
   * shims for the diagonal pair radius;
   * the assembly jig: drafted (section 12, The assembly jig).  Still open: print it, ask the
     shop to break the near-end pocket mouths, and pass a brass dummy bar through every channel;
   * the base plate: designed ([Base_v2.md](Base_v2.md)), its inserts from `foot_holes()`; not printed;
   * the slit ring's deflection under the 70 N loads (not computed; the loads sit next to the
     pocket walls that carry them).
4. **RF retune to 16.5 MHz.**  Rev 2's coil and match were designed for 20.17 MHz and rev 3
   retuned them to 18.29 MHz.
5. **dBx/dy and dBx/dz gradients** for imaging with a slice: they do not fit the 11 mm bore (8 and
   0.8 mT/m per A).  A laminated board stack in a plus-shaped slot between the pockets makes all three,
   (docs/Gradient_Set_3D.md).  The slot is in the holder (section 12) and set this ring's size; the
   stack's layers are allocated (two wide boards each side, no pins needed).  Open: the windings cut
   into traces and checked by Biot-Savart, three gradient drivers, pre-emphasis, and the RF
   coupling.
6. **Split halves (optional)**: 16 one-inch N45 bars would allow the 0.15 mm-gap axial shim
   (427 ppm).  Buy them rather than cutting 2" bars; NdFeB machining dust is flammable and the
   cut face is unplated.
7. **Thermal (sections 11 and 13)**:
   * The whole magnet drifts 20.5 kHz/K.
   * Each average watt dissipated in the slot warms it about 7.6 K, with a 29-minute time constant.
   * Aluminium keeps the bars within 0.34 K of each other per watt.
   * The thermostat (section 13) is modelled, not built.  The NTC's hole and the near plate's
     slot are in the CAD (section 12).  Still open:
     * the NTC itself: a glass or epoxy bead under 2.8 mm, potted in the hole with thermal paste;
     * the heater films (bifilar, about 72 ohm each, 30 x 50 mm): off the shelf they cover the
       screw holes, so they go on after the clamps are set, or are ordered with cut-outs;
     * the fan (40-60 mm, about 2 m/s): its film coefficient and its motor's stray field, measured;
     * the converter board and the MOSFET;
     * the commissioning run and the ARX fit in the host software; option A first, B after;
     * the heater's stray field, measured as f0 with the heater on and off;
     * the sequence validator's check of average gradient power against the headroom (1.6 W);
     * the water sample's own temperature, which the magnet's thermostat does not hold.

## 11. Thermal effects with an aluminium holder

`model_octet_thermal.py` covers three effects on the rev-4 holder's geometry (section 12).

### Uniform temperature change

The holder's datum faces move with its expansion: aluminium 23.6 ppm/K, PA12 about 100 for
comparison.  The bars grow with NdFeB's own expansion: +5.2 ppm/K along the magnetisation and
-0.8 across it.  Br falls 0.12 %/K.  Each effect alone, for +10 K:

| Effect | Delta f0 | In ppm/K | Water spread |
|---|---|---|---|
| Aluminium expansion | -0.73 kHz/K | -44 | +0.4 ppm per 10 K |
| PA12 expansion (comparison) | -3.30 kHz/K | -200 | +5.4 ppm per 10 K |
| Br | -19.80 kHz/K | -1,200 | 0 |
| **Aluminium, all together** | **-20.52 kHz/K** | **-1,243** | **+0.4 ppm per 10 K** |

The aluminium's expansion adds 3.7 % to the Br drift.  It does not change the uniformity, because
it scales the whole ring.

### Heat from inside the slot

The gradient windings are the heat source: the probe's four-wire dBx/dx (485 mOhm, 9.8 W at its
4.49 A cap while on) and, once built, the stack's.  Average power is R I^2 x duty: for example
0.39 W for a 4 A readout of 5 ms every 100 ms on the four-wire gradient.

The model is a steady 2-D conduction solve on the z = 0 section at a 0.1 mm grid:

* aluminium 167 W/m K or PA12 0.2, NdFeB 9, air in the pocket clearances and reliefs;
* heat in at the slot's wall;
* heat out by 10 W/m^2 K convection from the four outer faces.

Per watt:

| Holder, where the heat enters | Bars' mean rise | Spread between bars | Delta f0 | Water spread |
|---|---|---|---|---|
| Aluminium, uniformly round the slot | 10.9 K | 0.02 K | -224 kHz | +0.6 ppm |
| Aluminium, through the ends of the upper and lower arms | 10.9 K | 0.02 K | -224 kHz | +0.6 ppm |
| Aluminium, through the upper arm's end only | 10.9 K | 0.34 K | -224 kHz | +27 ppm |
| PA12, uniformly | 19.1 K | 0.80 K | -443 kHz | +28 ppm |
| PA12, through the arms' ends | 19.2 K | 9.0 K | -444 kHz | +492 ppm |
| PA12, through the upper arm's end only | 19.2 K | 31.7 K | -442 kHz | **+6,943 ppm** |

Two conclusions:

* **The magnet's mean temperature is set by convection, whatever the holder.**  The 2-D model
  leaves out the end faces.  Counting them, the lumped model gives **7.6 K per watt (about
  -156 kHz) with a 29-minute time constant** (226 J/K, 0.132 W/K).  Average gradient power is
  therefore an f0 budget.  The WP6 tracker follows the drift, and a fan or a heat path to the base
  plate would lower the 7.6 K/W.
* **Aluminium keeps the bars together.**  Per watt they differ by at most 0.34 K and 27 ppm.
  A nylon holder would let one-sided heating spread them by 32 K and 6,900 ppm.

### Where aluminium holds NdFeB

* **Rigid set screws let go as the aluminium warms.**  Over a bar's width plus the screw's thread,
  the aluminium grows 0.21 um/K more than the NdFeB and the stainless screw.  A rigid set screw
  on NdFeB is stiff, about 50 N/um (an ESTIMATE), so it loses about **10 N of preload per kelvin**.
  A 32 N clamp is gone after about 3 K.
  * A spring plunger giving 40 N over 1 mm of stroke changes by 0.008 N/K.
  * The chosen polyurethane pad, about 0.25 N/um (an ESTIMATE), changes by about 0.05 N/K: 1.0 N
    over 20 K.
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
bars (red: magnetisation), the plus slot with the gradient stack's envelope (green), the coil and
the tube.  Bottom left: the screws that push each
bar onto its datum faces.  Bottom right: the far plate's engraving.*

`geometry_rev4.py` holds every dimension.  `build_holder_rev4.py` writes STEP and STL files for
three parts, and `check_fit_rev4.py` runs 167 checks.

### The body

Machined 6061-T6 aluminium, 44.96 x 44.96 x 51.0 mm with 4 mm edge fillets; about 186 g.

* **Construction.**  Every cavity runs the full length, so the profile is one wire-EDM job, which
  holds positions to a few um (the field needs about 10 um).  The outside is a plain rounded
  square, and the holes are drilled and tapped afterwards.  The feet are on the printed end plates
  so that the aluminium stays this simple: feet milled into the body would have needed a wider
  block, extra setups, inside-corner radii that run under the heater films, and bottom fillets
  stopping against them.
* **Mounting: feet on the printed end plates, as rev 3's printed feet.**  The aluminium's bottom
  face sits on the base plate and is the only thing that touches it.  The feet are on the end
  plates (below).  The body has no holes in its bottom face.
* **Axis height 22.48 mm.**  The body's half-side is the axis height, so the larger ring raises
  the axis: the probe's main board goes on 18 mm standoffs instead of rev 3's 15 mm.  (That was for a
  0.8 mm board; the 0.6 mm one as laid out belongs 18.2 mm up: [Base_v2.md](Base_v2.md).)
* **The plus slot.**  In place of the rev-3 bore, a slot between the pockets: arms |x| <= 8.85 mm
  for |y| <= 5.11 mm and |x| <= 5.41 mm for |y| <= 8.75 mm, every wall 0.90 mm from a pocket.  The
  gradient stack fills it ([Gradient_Set_3D.md](Gradient_Set_3D.md)); the 2929SQ coil and the
  tube sit at its centre.

### The pockets

There are eight pockets, each 6.65 mm square: 0.15 mm per side over a nominal bar, taking bars of
6.25-6.45 mm.  Each bar seats on the side the field pushes it (section 7), so the magnets hold
themselves on their datum faces at any temperature:

| Bars | Field pushes them | Seat | Held by |
|---|---|---|---|
| +-x (pulled in 2-45 N) | in | 30-degree bevels at the slot side (centre them sideways) | the field; 2 M3 set screws (4 M2.5 either side of the slit) for the transients while the ring fills |
| +-y (pushed out 8-46 N) | out | 30-degree bevels at the outer side | the field alone: no screws |
| diagonal (20.9 N in along x, 21.6 N out along y) | into a corner | the corner of its inner-x and outer-y walls, with a 0.35 mm relief for the bar's edge chamfer | the field, plus 3 M5 compliant clamps against the 206 N mm twist |

Each bar position is checked against the field model: R_AX = 13.099 mm and R_DG = 13.408 mm, equal
to `model_octet_axial.py`'s ring.

### The clamps

The diagonal clamps push along x onto each bar's x datum, 2.6 mm from its inner-y edge.  That
gives them the longest lever about the corner the bar would pivot on.

`check_fit_rev4.py` takes the full-ring force and every stage of filling from the force model,
with a safety factor of 2 on the torque.  The clamps need **74-95 N per bar, 25-32 N per clamp**.
In line with the pivot corner they could not hold at all, which the check confirms it detects.

**The hardware: an M5 x 6 brass set screw, flat point, on a polyurethane pad.**  Nothing in the
clamp is magnetic.

* **The pad:** a 1/8" (3.2 mm) disc punched from 1/16" (1.6 mm) 95A polyurethane sheet (McMaster-Carr
  stocks it), between the screw and the bar.
  * Its stiffness is about 0.25 N/um (an ESTIMATE, from a modulus of about 50 MPa).  It loses
    about 0.05 N of preload per kelvin, where a bare screw loses 10.
  * 30 N squeezes it about 0.12 mm, or about 55 degrees of turn on the 0.8 mm pitch after first
    contact.  The modulus is known only to about +-50 %, so measure one pad's force against
    compression and set the twelve by angle.  The 25-32 N already has a safety factor of 2.
  * It creeps a little, so re-snug the clamps after a day.
* **The fit:** the hole is 9.82 mm from the bar face to the x face.  The sheet's thickness is
  +-0.4 mm (+-0.015"), so the screw is 6 mm long: it stops at least 2 mm below the surface, and
  the heater film lies flat over it.
* **Why not epoxy or spring plungers:** section 7.

### Walls and webs (as checked)

| Between | Minimum |
|---|---|
| Neighbouring pockets | 2.63 mm (limit 1.5) |
| Pocket and slot | 0.90 mm (the slot is cut to that) |
| Bars and the outer surface | 5.93-6.03 mm (thread length for the screws) |
| Every screw hole and any other cavity | at least 0.80 mm (the M2.5 holes either side of the slit) |

### The thermostat's features

* **NTC hole.**  3 mm, 10 mm deep (flat-bottomed depth) from the near (+z) end face, at
  (4.37, -18.23) mm: below the -y pocket, the site `model_octet_thermostat.py` found reads the bars
  best with the fan (section 13).  `check_fit_rev4.py` asserts it is that site.
  * Its web is the thinnest on the body: 0.79 mm to the -y pocket (limit 0.65; moved toward the
    pocket until 0.05 mm under the limit, the check fails, as it must).  Ask the shop for a stub
    drill, or drill 2.5 mm and ream.
  * The thermal model's section includes the diagonal pockets' corner reliefs.  Without them it
    put the hole 0.35 mm from one, which the CAD check caught.
  * It sits at the near end because the far plate's B0 arrow is over that spot.
* **Near plate slot.**  3.2 mm wide, from the hole to the plate's bottom edge.  The NTC goes in
  and out with the plate on, and its leads leave along +z, toward the probe base and the
  electronics.
  The plate still covers every bar's end: each bar moved 0.12 mm toward either plate touches it.
* **Heater films.**  Each 30 x 50 mm film fits the x face's flat (36.96 x 51.0 mm between the
  fillets) and needs no feature.  It covers the set-screw and clamp holes on that face.

### The slit

A 0.3 mm slit along y = 0 runs from the slot through the +x pocket to the outside.  A section at
z = 6 has seven closed pockets: the slot and the +x pocket are open to the outside, so no
aluminium ring encircles the RF coil.

### End plates

Printed PA12 (JLC3DP, as rev 3), 3 mm thick, each held by four M2 screws.

* **Retention.**  They retain the bars along z with 0.1 mm of room each, and close no conducting
  ring.
* **Markings.**  Each carries an engraved arrow over each pocket showing that bar's magnetisation
  (0.6 mm deep, 0.9 mm strokes).
* **Far plate (-z).**  It has the tube hole, and a long B0 arrow below the -y pocket.
* **Near plate (+z).**  It is opened to the plus slot, which the gradient stack and the probe pass
  through, and has the slot to the NTC hole.
* **Feet.**  Each plate grows a lug past each x face, 4 mm high and 6.8 mm wide, through the
  plate's thickness and 5 mm back along the body's side (0.2 mm clear of it).  An M3 screw from
  above through each lug, at x = +-25.98 mm and z = +-24.5 mm, goes into a brass insert in the base
  plate, as rev 3's did.  The holder comes off without lifting the base plate, and nothing needs
  reaching from underneath.
  * The plates and their lugs stop 0.2 mm above the body's bottom face, more than the print
    tolerance, so the aluminium alone sets the axis height and cannot be lifted by a plate.
    Tightening each screw closes that gap by bending its lug, which preloads the body onto the
    base plate through the plate's M2 screws.  Snug, not tight: PA12 creeps under a high preload,
    so use a washer.
  * The lugs stay below the heater films (top at y = -18.28 mm, the films' lower edge at -15) and
    within the plates' outer faces, so the holder is no longer than before.  The nearest probe
    standoff is about 6 mm beyond the near plate.
  * An M3 socket head clears the x face by 0.75 mm.
  * Plastic feet add almost no outer area to the aluminium and conduct little heat to the base
    plate, so the thermal model (which has none) still holds.
  * The rev-3 base plate's inserts do not match (rev 3's were at x = +-19.33 mm, inside this
    body); v2 has its own base ([Base_v2.md](Base_v2.md)).
* **Paddle tips.**  The probe paddle tips (14 mm beyond the coil centre) sit inside the 51 mm
  body.  How the probe and the gradient stack locate each other in the slot is part of the stack's
  design.

### The assembly jig

![Assembly jig: on the holder, the guide's loading face, the push and the walk-out per stage](../results/magnet_holder_rev4_jig.png)

*Top left: the jig on the holder, with a bar in the +x+y channel and the push rod behind it (the
guide is drawn transparent).  Top right: the guide's loading face.  Bottom: the loads per stage of
filling (`model_octet_assembly.py`, section 7): the push on the rod, and the largest push toward
the open end on a bar already seated.*

**Do not fill this magnet by hand.**  Two of these bars 1 mm apart pull with about 88 N, against 55 N
for v1's, and v1 was already hard to fill without a guide.  Read
[the handling warnings](../README.md#handle-the-magnets-with-care) first.  The jig has been designed and
checked in CAD, but not printed or tried: try it with a brass bar before any magnet.

The bars go in one at a time from the near (+z) end, with the far plate on, in the order of
section 7: +x, -x, +y, -y, then the diagonal pairs.  `jig_rev4.py` holds the jig's dimensions,
`build_jig_rev4.py` writes the parts, and `check_jig_rev4.py` runs 64 checks.  Every part is
non-magnetic: PA12, brass pins, brass inserts and brass screws.

* **Guide (PA12, 79 cm3).**  A block on the near end face with eight channels, 55 mm long, so a
  whole bar sits in its channel before its leading end reaches the body.
  * **Channels.**  Each is its pocket's outline, 0.1 mm larger all round.  It has a 0.6 mm
    lead-in at the loading end.
  * **Location.**  A 6 mm skirt goes round the body's end with 0.1 mm clearance on the EDM
    outline.
  * **Fixing.**  The near plate's four M2 holes hold the guide (M2 x 10, brass).  The
    tower's corners are cut away over the screw heads, so a long 1.5 mm hex key reaches them.
  * **Arrows.**  The loading face carries each bar's magnetisation arrow beside its channel, as
    the end plates do.  Mark each bar's north face when it is measured (section 10), and load it
    with the mark along its arrow.
* **Keeper pins (eight lengths of 1/8" brass rod, 25 mm).**  Each goes through a cross hole in
  the guide's face plate, across its channel, 0.4 mm above the end face.  The hole is open
  to the end face below, because 0.4 mm of nylon there would be too thin to print.  A seated bar then
  walks out by at most 0.8 mm before the pin stops it.  A pin goes in as soon as its bar is home
  and stays until the guide comes off.
  * Take the pins out before the guide: with it off, nothing holds them.
  * The full ring pushes no bar along z, so the bars stay put when the guide comes off and the
    near plate goes on.
* **Push rod (PA12, two printed in case one breaks).**  A 5 mm rod with a collar.  The collar
  stops on the loading face when the tip is flush with the body's end face, so the rod never
  pushes a bar into the far plate.  A bar pushed flush is at most 0.2 mm from the far plate, and
  the end plates leave 0.1 mm at each end anyway.
* **Cradle (PA12, 50 cm3).**  The body's bottom face sits on its floor, and the far plate's
  outer face bears on its wall, which takes the push.
  * The far plate's feet screw into two M3 heat-set brass inserts in the floor (M3 brass screws,
    with washers), as they will into the base plate.  This stops the push, 13 mm off the axis,
    from tipping the body.
  * The x faces stay free, so the set screws and the diagonal clamps go in as each bar does.
  * Clamp the floor's rear lip to the bench.
* **The pockets' mouths.**  The channels print to about +-0.15 mm and sit 0.1 mm outside their
  pockets, so a sharp pocket mouth could catch a bar's edge.  Ask the shop to break the eight
  pocket edges at the near end (about 0.3 mm, as a deburr).  It removes only aluminium, so the
  field is unchanged.

**Procedure:**

1. Fit the far plate.  Set the body in the cradle and screw the plate's feet to the inserts.
   Fit the guide.
2. Pass a 1/4" square brass bar, 2" long, through every channel into its pocket and out again.
   It must slide in with no catch at the mouth.
3. For each bar in the order +x, -x, +y, -y, +x+y, -x-y, -x+y, +x-y:
   1. Lay the bar in its channel, its mark along the arrow.  At the loading face the field on
      it is under 0.6 N.
   2. Push it with the rod until the collar meets the face.  This takes up to 15 N, rising as
      the bar goes in.
   3. Withdraw the rod and insert the bar's keeper pin.  The +x bar's pin matters most:
      friction alone cannot hold that bar while the -x bar goes in.
   4. Snug the set screws of a +-x bar.  For a diagonal bar, put a pad in each of its three
      clamp holes and set the clamps (section 12, The clamps).
4. With all eight in, take out the pins and the guide, then fit the near plate.  Then re-snug
   the clamps after a day.

To remove a bar: take the near plate off, refit the guide, then take off the far plate and the
cradle.  Push the bar out toward +z with the rod from the far end.

### Checks (`check_fit_rev4.py`, all 167 pass)

* **Placement:** bar positions against the field model.
* **Bars:** every bar at three widths, seated without overlap.  Each also touches its seat
  0.02 mm further in, so the seat really holds it.
* **Fit:** the gradient stack's envelope (the slot less 0.15 mm, from the far end to past the near
  plate) clears the body and both plates.
* **Webs and the slit:** every web, as tabulated above, and the slit's break.
* **Clamps:** their sense and force.
* **Feet:** the body's bottom at the axis height and nothing else as low (plates and lugs 0.2 mm
  above it); the lugs clear of the body and below the heater films; plastic round each screw hole
  (at least 1.6 mm), and each socket head clear of every part.
* **Thermostat:** the NTC hole at the thermal model's site, its webs, an NTC through the slot,
  the plates still retaining every bar, the films on the flats.
* **Checks that must fail, and do:** a foot screw 1 mm closer to the body, the NTC hole moved
  toward its nearest pocket to 0.05 mm under the web limit, an NTC 0.5 mm deeper than its hole, a
  bar 0.2 mm too wide, a stack 0.05 mm bigger than the slot, and clamps in line with the pivot.

## 13. A thermostat against gradient heating

![Thermostat: sensor maps, the day's inputs, options A and B, sensors compared](../results/magnet_octet_thermostat.png)

*Top left and centre: how far the bars' f0 moves when a sensor at each point is held fixed, per watt
of gradient and per kelvin of room, with the fan (black outline: where a sensor hole fits; red: the
heaters).  Top right: the day's gradient power, room and heater power.  Bottom left: options A and B
when the coil's heat share is unknown, on the physics model and on the identified one.  Bottom
centre: the identified models against exact ones, zoomed.  Bottom right: the sensors compared.*

`model_octet_thermostat.py` uses section 11's conduction section, with the end faces' loss added so
that it matches the lumped model.  The body is held a few kelvin above the room.  Whatever the
gradient adds, the heater gives back, so the magnet sees the same total power every time.

### The hardware, through the AD3

*Superseded in part (2026-11-02): the loop, the converter, the heater switch and the fan move to a
controller on the AFE v2, powered on its own, so the thermostat runs between sessions too
([AFE_v2_Controller.md](AFE_v2_Controller.md) section 7).  The heater, the fan and the sensor below
are unchanged.*

* **Heater.**  Two 30 x 50 mm polyimide film heaters, one on each x face, about 72 ohm each,
  wired in parallel from their own 12 V supply: 4 W at full power.
  * A free DIO line (DIO11) drives a logic-level MOSFET.
  * The heater is time-proportioned over about 10 s, and its state changes only between scans, so
    no switching edge lands in an acquisition.
  * The films' pattern is bifilar (non-inductive), so their current makes no net field at the sample.
  * They are not powered from V+, which feeds the AFE.
* **Fan.**  A 40-60 mm DC fan blowing across the body at about 2 m/s, at a fixed speed.  The model
  ASSUMES 30 W/m^2 K over the outer faces (about 24 forced, laminar flat plate, plus 6 radiated)
  against 10 in still air.  Its brushless motor carries magnets: mount it off the magnet's frame
  and far enough away that f0 does not move when it is switched on.
* **Sensor.**  A converter on SPI on the free DIO3-6, read by the host between scans: the AD3's
  DIO0-2, 8-10 are already taken (`docs/Software_Interface_Scope.md`).
* **Loop.**  Runs in the host software (option A every 5 s, option B every 30 s), with a slow f0
  trim (900 s) from the f0 the WP6 tracker measures once a minute.  The trim pauses while the
  heater sits at a limit.

### Headroom, and why a fan

The heater can only add heat.  It must hold the magnet with enough power to spare to give back the
largest average gradient power (1.6 W, CPMG reading out in every echo), the room's swing (2 K) and
a 0.4 W margin.  The set point is that power times the heater-to-sensor resistance.  With the NTC,
PI + feedforward + f0 trim, and the physics model exact:

| Cooling | Film coefficient | Heater to sensor | Time constant | Heater at hold | Set point over the room | Imaging / room / CPMG, worst |
|---|---|---|---|---|---|---|
| Still air | 10 W/m^2 K | 7.9 K/W | 30 min | 2.25 W | 17.7 K | 0.10 / 0.42 / 0.39 kHz |
| **Fan** | **30 W/m^2 K** | **2.6 K/W** | **10 min** | **2.77 W** | **7.2 K** | **0.10 / 1.2 / 0.37 kHz** |
| Strong fan | 60 W/m^2 K | 1.3 K/W | 5 min | 3.54 W | 4.6 K | 0.10 / 1.7 / 0.39 kHz |

* A first version (on the smaller rev-4 body) held it 5 K over still air.  That left 0.54 W to give
  back, so the 1.6 W CPMG run drove the heater to zero and f0 moved 147 kHz.  Headroom, not the
  controller, was the limit.
* All three hold the CPMG run.  The fan buys the same headroom with the magnet, and the sample, 7 K
  over the room instead of 18 K, and settles three times faster.
* Its cost is that the room reaches the magnet harder: 1.2 kHz while a 2 K change ramps, against
  0.4 kHz in still air.  The strong fan costs more heater power and more room coupling for little
  more.

### Where the heater goes

At the 2.77 W that holds the body with the fan:

| Heater films on | Spread between bars | Water spread, against uniform warming |
|---|---|---|
| Top face only | 0.82 K | +70 ppm |
| Top and bottom faces | 0.055 K | +0.1 ppm |
| **Both x faces** | **0.044 K** | **+0.3 ppm** |

One-sided heating tilts the ring.  The x faces were chosen over top and bottom because the bottom
face sits on the base plate, which would take part of the heat.  The x films cover the set-screw
and clamp holes, so they go on after the clamps are set, or are cut around them.

### Where the sensor goes

With the sensor held fixed, the bars still move by the difference between how the heater and the
gradient reach the sensor and how they reach the bars (map above).  The sensor is in a 3 mm blind
hole, 10 mm deep from an end face, clear of the pockets, the slit, the end plates' tapped holes and
the diagonal clamps.  With the x-face heaters and the fan:

| Sensor site | f0 per W of gradient | f0 per K of room |
|---|---|---|
| **Hole below the -y pocket, (4.4, -18.2) mm** (best that fits) | -0.18 kHz | -0.000 kHz |
| On the top face, centre (a surface sensor) | -0.21 kHz | +0.013 kHz |
| Hole in the +x+y corner, (12.8, 16.2) mm | -0.37 kHz | -0.046 kHz |

Unregulated, the same watt moves f0 by 54 kHz.  With symmetric heaters the site matters little.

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

With the fan, the plant from heater to sensor is 2.6 K/W with a 10-minute time constant and about
5 s of delay, and the PI is set for a 2-minute closed loop (kp 1.85 W/K, ti 500 s).

The day: 0.39 W imaging from 1 h to 3 h; the room rising 2 K from 4 h to 4.5 h; 1.6 W of CPMG
readout from 5.5 h for 20 min.  f0 change, sensor in the best hole, the physics model exact:

| Loop | Imaging, worst | Imaging, after 2 h | Room, worst | Room, after 1 h | CPMG, worst | Noise, quiet |
|---|---|---|---|---|---|---|
| No thermostat | 21 kHz | -21 kHz | 41 kHz | -41 kHz | 115 kHz | 0 |
| NTC, PI | 2.9 kHz | -0.07 kHz | 2.3 kHz | +0.01 kHz | 11.9 kHz | 1 Hz rms |
| NTC, PI + feedforward | 0.10 kHz | -0.07 kHz | 2.3 kHz | +0.01 kHz | 0.41 kHz | 1 Hz rms |
| **NTC, PI + feedforward + f0** | **0.10 kHz** | **0.00 kHz** | **1.2 kHz** | **+0.07 kHz** | **0.37 kHz** | **4 Hz rms** |
| Thermocouple, PI + feedforward | 0.16 kHz | -0.09 kHz | 1.4 kHz | **+1.21 kHz** | 1.4 kHz | 28 Hz rms |
| Thermocouple, PI + feedforward + f0 | 0.16 kHz | +0.02 kHz | 1.2 kHz | +0.04 kHz | 0.40 kHz | 30 Hz rms |
| PT1000, PI + feedforward | 0.18 kHz | -0.18 kHz | 2.2 kHz | -0.11 kHz | 0.48 kHz | 0 |
| PT1000, PI + feedforward + f0 | 0.28 kHz | +0.17 kHz | 1.1 kHz | -0.18 kHz | 0.55 kHz | 22 Hz rms |

* **Feedforward does most of the work.**  Without it, the PI sees the gradient's heat only after it
  has reached the sensor, and f0 dips 2.9 kHz in imaging and 11.9 kHz in the CPMG run.
* **The room is the harder disturbance.**  It reaches the bars and the sensor along different paths,
  so f0 moves 1.1-2.3 kHz while the room ramps, and comes back.
* **Thermocouple.**  Its cold junction follows the room, a lasting 1.21 kHz for 2 K, and its noise
  shows as 28 Hz rms.  The f0 trim removes the first but not the second.
* **PT1000.**  The MAX31865's 0.031 K step is 0.6 kHz of f0.  Alone it settles anywhere inside one
  step; with the f0 trim it hunts between steps.
* **NTC.**  It wins on every line.  With the f0 trim its absolute accuracy and ageing stop
  mattering.

### The coil's heat share is not known: identify it, then control

Every table above assumes the controller knows how much of the coil's power reaches the holder.
The physics model says all of it.  In the hardware some leaves through the leads and the air, and
how much is not known.  The script tests that: its plant takes 75 % (an ASSUMED figure, for the
test), which the physics model does not know.

**Commissioning.**  An 8-hour run, logged as the system logs anyway:
* the heater stepped +-0.4 W, each level held 2-20 min;
* gradient pulses of 0.2-1.6 W lasting 5-20 min, every 20-60 min;
* the room left to drift, unmeasured;
* f0 (as the bars' temperature) and the sensor read once a minute.

ARX models (third order) fitted by least squares to the first differences, so the room's drift
drops out, give heater and gradient to bars and to sensor.  Every response comes out within 0.3 %
of the plant's, at 10 minutes and at the end.  The feedforward gain (gradient over heater, at the
bars) comes out 0.756, the plant's own; the physics model says 1.009.

**Two controllers**, each run on the physics model and on the identified one (NTC, fan, f0 trim):
* **A.  PI + feedforward + f0 trim.**  The feedforward gives up the gradient's power times the
  model's gain.  The model enters as one number.
* **B.  Model-predictive control** (dynamic matrix control).  Every 30 s:
  * the model's step responses predict the bars an hour ahead, with the gradient schedule known
    in advance and the feedforward built in;
  * the sensor's disagreement with the model's sensor (filtered over 60 s) and the f0 trim correct
    the prediction;
  * heater levels over eight blocks (30 s up to 8 min, then the rest of the hour), bounded to
    0-4 W, are chosen by least squares with a small penalty on moves, and the first is applied.

| Option | Model | Imaging, worst | Room, worst | CPMG, worst | Noise, quiet |
|---|---|---|---|---|---|
| A: PI + FF + f0 | physics | 0.62 kHz | 1.22 kHz | 3.27 kHz | 4 Hz rms |
| **A: PI + FF + f0** | **identified** | **0.07 kHz** | **1.23 kHz** | **0.25 kHz** | **4 Hz rms** |
| A: PI + FF + f0 | exact | 0.07 kHz | 1.23 kHz | 0.25 kHz | 4 Hz rms |
| B: MPC + f0 | physics | 0.54 kHz | 1.02 kHz | 2.26 kHz | 4 Hz rms |
| **B: MPC + f0** | **identified** | **0.05 kHz** | **1.04 kHz** | **0.20 kHz** | **4 Hz rms** |
| B: MPC + f0 | exact | 0.04 kHz | 1.03 kHz | 0.18 kHz | 8 Hz rms |

* **The identification does the work.**  On the physics model either controller is 2-3 kHz off
  through the CPMG run, because it gives back a third more power than the coil put in.  On the
  identified model both match the exact model's result to within 0.02 kHz.
* **B is somewhat better than A**: 0.20 against 0.25 kHz through the CPMG run, and 1.0 against
  1.2 kHz while the room ramps.  It plans the heater against the whole schedule, where A reacts.
* **B leans on more of the model.**  A needs one gain from it.  B uses the model's timing as well,
  so a model that has the gains right and the dynamics wrong hurts B more than A.  Identified from
  the system's own log, the model has both.
* **Both are options.**  A is a few lines of host code and one number from commissioning; it is the
  one to build first.  B needs the identified step responses and a bounded least-squares solve
  every 30 s (trivial on the host), and is the upgrade once commissioning logs exist.  The model can
  be refitted from ordinary operating logs, since f0 is measured on every scan.

### Limits of this model

* **Geometry.**  2-D: the gradient heat is spread along the body.  The sensor's 10 mm-deep hole
  reads near the end, where the end loss is larger than the section's average.
* **The fan.**  Its 30 W/m^2 K is an estimate, not a measurement, and is taken as steady.  Turbulent
  flow makes the heat loss fluctuate, which the loop sees as noise; that is not modelled.
* **Gradient heat path.**  It enters the body round the slot, which the stack touches on every
  face.  How much of it does is the
  unknown the identification finds; the 75 % used to test it is ASSUMED.  The water's own
  temperature is not modelled.  Water's diffusion coefficient moves 2.4 %/K, so diffusion
  measurements need the sample's temperature separately.
* **Identification.**  The test is optimistic: the plant is linear and of the form being fitted,
  and does not change.  The real one will (fan, radiation, the coil's heat share with the sequence),
  so the model should be refitted from operating logs; that is not simulated.  Whether a run
  shorter than 8 hours suffices was not tested.
* **Linearity.**  Exact for this linear plant.  The heater limits are applied in the loop.
* **Sensor and f0 noise.**  Assumed: f0 at 20 Hz rms once a minute.  Sensor ageing and the heater's
  own stray field are not modelled.
