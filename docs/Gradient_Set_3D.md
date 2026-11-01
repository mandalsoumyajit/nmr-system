# A 3D gradient set: a laminated board stack in a plus-shaped slot

![The rev-4 ring with the bore opened to a plus-shaped slot, and a notional laminated stack](../results/gradient_plus_slot.png)

*Left: the section at z = 0.  Black: the plus slot, 0.9 mm from every pocket; blue dashed: today's
11 mm bore.  Dark green: the wide board over the coil; light green: window boards beside the coil and
narrow boards above it; purple: the Gz pin walls; red dashed: the shield on the stack's outer copper.
Right: the long section at x = 0, and a window board in plan.*

Imaging in 2D with a slice needs three gradients: two across the bore (phase and frequency) and one
along it (slice select).  Today's probe carries one: the four-wire set on the probe boards' inner
layers, dBx/dx at about 89 mT/m per A, capped at 4.49 A.  This study asks whether a stack of boards,
laminated with no spacers and designed by a target-field method, can make all three in the rev-4
magnet, and whether the stack can shield the aluminium holder from its own fields.

**Result.**
* Not in today's 11 mm bore.  There, a pair of board layers makes dBx/dy at 8 mT/m per A and dBx/dz
  at 0.8.
* It can if the bore opens to a plus-shaped slot that uses the room between the pockets.  With boards
  over the coil 14.4 mm wide, and pin walls through the stack carrying current along y:
  * dBx/dx: about 220 mT/m per A;
  * dBx/dy: about 135;
  * dBx/dz: about 85.
* A shield winding on the stack's outer copper cuts the field that drives the long-lived eddy currents
  in the aluminium to 3-12 %.  It costs 12-39 % of the efficiency.

These are joint designs, in which every gradient may use every surface.  Sharing the layers out among
the three will lower each one; that allocation is the next step.

Scripts: `gradients/targetfield.py` (the solver), `gradients/model_gradient_study.py`
(`results/gradient_study.json`), `gradients/draw_plus_slot.py` (the figure).

## 1. Frame and what the gradients must do

The frame is the holder's (`magnet_holder/geometry_rev4.py`): x along B0, y up, z along the bore.
Every gradient is of Bx:
* Gx = dBx/dx: today's four-wire set;
* Gy = dBx/dy;
* Gz = dBx/dz: slice select.

The target is the water: r <= 2.1 mm, |z| <= 2.5 mm.  Bx must stay within 5 % of the ideal gradient
over it.

The magnet's field spread sets how strong each gradient must be.  Over the water it is 1,251 ppm in
all (25 kHz), and 389 ppm (7.9 kHz) within a slice:

| Use | Needs | At 20.3 MHz |
|---|---|---|
| Slice select, 1 mm, warped by under 0.5 mm | G > spread / (gamma-bar x 0.5 mm) | 0.37 T/m |
| Frequency encoding, N pixels over 5 mm, distortion under a pixel | G > N x spread / (gamma-bar x 5 mm) | 0.6 T/m for 16, 1.2 T/m for 32 |
| Phase encoding, 32 steps over 5 mm | G tau = 32 / (2 x 5 mm x gamma-bar) | 75 uT s/m, e.g. 0.25 T/m for 0.3 ms |

Phase encoding does not see the spread.  Read out along x, where the gradient is strongest, and
phase-encode along y.

## 2. The room: a plus-shaped slot

The ring leaves more room around the bore than the 11 mm circle uses.  Keeping 0.9 mm of aluminium to
every pocket:
* **x-arms:** |x| <= 7.40 mm for |y| <= 4.30.  They end 0.9 mm from the +-x pockets' bore-side floors
  (8.34 mm), and stop 0.9 mm under the diagonal pockets' inner corners (5.51, 5.21).
* **y-arms:** |x| <= 4.60 mm for |y| <= 7.30.  They stop 0.9 mm inside the diagonal pockets' inner-x
  walls (5.51) and the +-y pockets' inner faces (8.24).

Wire EDM cuts the slot as it cuts the bore today, so the holder stays one through profile.  The slit
along y = 0 still breaks the ring: it now runs from the x-arm's end to the +x pocket and on to the
outside.

Above the y-arms, a 0.9 mm wall carries the lower 2.1 mm of each diagonal bar's x datum face.  Under
the clamps' full 131 N it deflects by about 5 nm.

## 3. Method

`gradients/targetfield.py`.  Each winding surface carries a stream function: current density
J = grad psi x n, in a sine basis that vanishes on the surface's edges.  There are three kinds of
surface:
* a board layer (normal to y);
* a wall (normal to x): traces on every layer, with pins between the boards carrying the current
  along y;
* the shield: one closed surface around the slot's outline, its stream function periodic around it.

A stream-function sheet is a dipole sheet, so the field anywhere is linear in the coefficients.  The
solver minimises the misfit to the ideal gradient plus a multiple of the winding's Joule power.  It
keeps the smoothest solution within 5 %.

Efficiency is limited by the winding pitch: a winding of pitch p needs a current of
p x max|grad psi| per unit gradient.  The pitches assumed:
* boards: 0.35 mm (0.20 mm traces, 1 oz copper);
* walls: 1 mm (pins through the stack).

The winding length along z is 48 mm.

Checks:
* a dipole sheet against Biot-Savart for a rectangular loop: 1 part in 1e5;
* the shield surface against Biot-Savart for current rings: 1 part in 1e4;
* solved patterns cut into wire loops at their pitch, by Biot-Savart (section 5).

## 4. What each surface does

One pair of surfaces at a time (`results/gradient_study.json`, `pairs` and `bore`), in mT/m per A:

| Surfaces | Gx | Gy | Gz |
|---|---|---|---|
| Today's bore: boards at y = +-3.8, +-3.45 mm wide (the circle) | 23 | 7.8 | 0.8 |
| Boards at y = +-3.8, +-4.4 mm wide | 74 | 28 | 3.6 |
| Boards at y = +-5.2, +-4.4 mm wide | 40 | 5.8 | 1.5 |
| **Plus slot: wide boards at y = +-3.8, +-7.2 mm wide (x-arms)** | **202** | **175** | 43 |
| Plus slot: narrow boards at y = +-5.0, +-4.4 mm wide (y-arms) | 45 | 7.7 | 1.6 |
| Walls at x = +-3.95, \|y\| <= 4.0 (x-arms), 0.35 mm pitch | 84 | 7.7 | 26 |
| **Plus slot: tall walls at x = +-4.2, \|y\| <= 7.0, 1 mm pins** | 108 | 38 | **59** |

* **Gx** comes from any surface near the water.
* **Gy** needs boards close to the coil and wide.  Between two wide sheets carrying the same current,
  Bx cancels, so the gradient comes from the sheets' edges.  Only the x-arms give the boards that
  width.
* **Gz** needs current loops whose axis is B0, that is current along y.  In a laminated stack that
  current runs in pins, which makes the stack's edges into walls.
* Resistances are 0.1-1.1 ohm and inductances 0.02-2.4 uH per pair, which a fast driver can handle.

## 5. The sheet model survives discretisation

Solved patterns cut into wire loops one current step apart and summed by Biot-Savart (`wires`):

| Pattern | Sheet model | Wires | Linearity | Loops |
|---|---|---|---|---|
| Gy, wide boards at y = +-3.8 | 175 mT/m/A | 175 mT/m/A | 4.7 % | 24 |
| Gz, tall walls at x = +-4.2 | 168 mT/m/A | 168.5 mT/m/A | 4.6 % | 32 |
| Gy, narrow boards at y = +-3.8 | 27.5 mT/m/A | 24 mT/m/A | 20 % | 8 |

A winding of eight loops is too coarse to be linear.  The study's own wire figures are in the JSON.

## 6. Eddy currents, and shielding built into the stack

Unshielded, the windings sit 0.2-0.5 mm from the aluminium.  The aluminium sees up to 0.6-1.7 mT per
A there, 3-20 times the gradient's field at the water's edge (`bore`).

On a thick good conductor, eddy currents enforce Bn = 0.  A pattern of wavelength lambda decays in
about mu0 sigma (lambda / 2 pi)^2:
* about 30 us at 5 mm;
* 0.5 ms at 20 mm;
* about 3 ms for the whole body.

So the long-lived eddy currents come from the large-scale patterns.  The shield is one closed winding
0.25 mm inside the aluminium.  It nulls the projections of Bn onto every pattern of wavelength
>= 4 mm, integrated over a dense mesh.  The figures below are checked on an offset mesh the solver
never saw.

Every gradient here uses all the primaries: wide boards, narrow boards and pin walls (`shield`).

| | Unshielded | Shielded | Long-lived Bn on the aluminium |
|---|---|---|---|
| Gx | 223 mT/m/A | 137 mT/m/A (-39 %) | 3 % of unshielded |
| Gy | 137 mT/m/A | 121 mT/m/A (-12 %) | 12 % |
| Gz | 86 mT/m/A | 63 mT/m/A (-26 %) | 9 % |

* **A wrong first version.**  It nulled Bn only at sample points 1 x 2 mm apart and reported a
  4-23 % cost.  Between the points, Bn was almost unchanged.  The projection onto patterns is what
  the physics asks for.
* **Patterns finer than 4 mm** stay at about 0.01 mT/A.  Their eddy currents die in about 10 us.
* **Weak shielding is worse than none.**  At a low weight the solver uses the shield surface as more
  primary, and the aluminium sees 1.3-1.9 times more field.
* **Shield pitch.**  The study winds the whole shield at 0.35 mm pitch.  Its vertical faces (the
  x-arms' ends, the y-arms' sides) need pins at about 1 mm, so the cost there is understated.
* **One shield per gradient.**  Each gradient needs its own shield winding, in series with its
  primary.  That is three shield layers on every face toward the aluminium, and three rows of pins on
  the vertical faces.

## 7. The stack

A notional build (figure), from the axis outward, the same above and below:

| Board | Where | Copies | Carries |
|---|---|---|---|
| Window board | \|y\| < 3.66 mm, beside the coil; a coil window and a tube slot from the far end | about 5, summing to the coil's 7.24 mm | pin pads and return traces |
| Wide coil board (main, aux) | 3.66-4.28 mm, +-7.3 mm wide | 2 | the coil and its match; Gy (and Gx); the shield beyond \|x\| = 4.6 |
| Narrow gradient board | 4.32-7.25 mm, +-4.55 mm wide | about 4 | Gx; the Gz pin walls; the shields |

* **About 4-5 designs, 11-13 boards.**  Every gradient pattern here is unchanged by a 180-degree turn
  about the bore, so one design flipped over serves top and bottom, and the connectors stay at the
  near end.
* **Pins.**  Current along y crosses board interfaces, so pins are soldered through the stack, which
  also makes it one rigid block in the slot.  That replaces the paddle-tip support proposed for the
  cantilevered probe boards.
* **Lorentz load.**  At 3 A in 0.48 T, about 1.4 N per metre of trace, which the slot takes.

## 8. Open

* **Layer allocation.**  Share the stack's layers among Gx, Gy, Gz and their shields, and design each
  winding on its own layers.
* **The holder.**  The slot, and the thermal model's section (`model_octet_thermal.py` and the
  thermostat use `geometry_rev4.classify`, which still has the 11 mm bore).
* **Drivers.**  Three gradients need three waveforms.  The AD3 has one AWG free (W2).
* **RF.**  Copper planes 0.1-0.2 mm from the coil: loading and coupling, to be checked by an EM model
  or on the bench.
* **Eddy currents.**  A time-domain model, with or without shields, to set the pre-emphasis.
