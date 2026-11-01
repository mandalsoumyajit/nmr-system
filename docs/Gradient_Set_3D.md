# A 3D gradient set: a laminated board stack in a plus-shaped slot

![The rev-4 ring with its plus-shaped slot and the laminated gradient stack](../results/gradient_plus_slot.png)

*Left: the section at z = 0.  Black: the plus slot, 0.9 mm from every pocket; blue dashed: rev 3's
11 mm bore.  Cream: the two wide boards each side of the coil, their copper layers coloured by the
gradient that owns them (allocation T1: purple Gz, green Gx, blue Gy); grey: window boards beside the
coil; dotted: the pin rows that allocation T2 adds for Gz.  Right: the long section at x = 0, and a
window board in plan.*

Imaging in 2D with a slice needs three gradients: two across the bore (phase and frequency) and one
along it (slice select).  Today's probe carries one: the four-wire set on the probe boards' inner
layers, dBx/dx at about 89 mT/m per A, capped at 4.49 A.  This asks whether a stack of boards,
laminated with no spacers and designed by a target-field method, can make all three in the rev-4
magnet, and what the aluminium holder's eddy currents then do.

**Result.**
* Not in rev 3's 11 mm bore.  There, a pair of board layers makes dBx/dy at 8 mT/m per A and dBx/dz
  at 0.8.
* It can in a plus-shaped slot that uses the room between the pockets.  The stack is two whole wide
  boards over the coil and two under it, 16.8 mm of copper across, in the slot's arms along x: seven
  gradient layers each side, no pins.  Each layer belongs to one gradient (allocation T1):
  * dBx/dz (slice): 134 mT/m per A on two layers;
  * dBx/dx (readout): 518 on three;
  * dBx/dy (phase): 263 on two.
  At the 4.49 A cap that is a 1 mm slice, 32 readout pixels and 32 phase steps in 0.3 ms at once,
  each with room to spare.
* Unshielded, the aluminium's eddy currents oppose each gradient at switch-on by 7 % (Gz), 29 % (Gx)
  and 19 % (Gy), which pre-emphasis corrects as they decay.  What no linear correction reaches is
  0.8-2.4 % of the gradient across the water.
* A shield winding cuts the long-lived Bn on the aluminium to 3-10 % for 6-22 % of the efficiency,
  but needs a layer of its own on every face toward the aluminium for each gradient.

Scripts: `gradients/targetfield.py` (the solver), `gradients/model_gradient_study.py`
(`results/gradient_study.json`: surfaces one at a time, wires, shields),
`gradients/model_gradient_stack.py` (`results/gradient_stack.json`: the stack, layer by layer, and
its eddy currents), `gradients/draw_plus_slot.py` (the figure).

## 1. Frame and what the gradients must do

The frame is the holder's (`magnet_holder/geometry_rev4.py`): x along B0, y up, z along the bore.
Every gradient is of Bx:
* Gx = dBx/dx: today's four-wire set;
* Gy = dBx/dy;
* Gz = dBx/dz: slice select.

The target is the water: r <= 2.1 mm, |z| <= 2.5 mm.  Bx must stay within 5 % of the ideal gradient
over it.

The magnet's field spread sets how strong each gradient must be.  Over the water the 16.5 MHz ring
spreads 1,657 ppm in all (27.3 kHz), and 524 ppm (8.65 kHz) within a slice
(`model_gradient_stack.py needs()` reads them from the ring's result):

| Use | Needs | At 16.5 MHz | At the 4.49 A cap |
|---|---|---|---|
| Slice select, 1 mm, warped by under 0.5 mm | G > spread / (gamma-bar x 0.5 mm) | 0.41 T/m | 91 mT/m/A |
| Frequency encoding, N pixels over 5 mm, distortion under a pixel | G > N x spread / (gamma-bar x 5 mm) | 0.65 T/m for 16, 1.30 T/m for 32 | 145, 290 |
| Phase encoding, 32 steps over 5 mm | G tau = 32 / (2 x 5 mm x gamma-bar) | 75 uT s/m: 0.25 T/m for 0.3 ms | 56 |

Phase encoding does not see the spread.  Read out along x, where the gradient is strongest, and
phase-encode along y.

## 2. The room: a plus-shaped slot

The ring leaves more room around the axis than the 11 mm circle uses.  Keeping 0.9 mm of aluminium
to every pocket (`geometry_rev4.slot_outline`):
* **x-arms:** |x| <= 8.85 mm for |y| <= 5.11.  They end 0.9 mm from the +-x pockets and stop 0.9 mm
  under the diagonal pockets.  Their height, r_dg / sqrt2 - 4.375 mm, is what sized the ring: 5.11 mm
  holds two wide boards, where the 20 MHz ring's 4.37 mm would hold one.
* **y-arms:** |x| <= 5.41 mm for |y| <= 8.75.  They stop 0.9 mm inside the diagonal pockets and the
  +-y pockets.  The stack below leaves them empty.

Wire EDM cuts the slot as it cut the bore, so the holder stays one through profile.  The slit along
y = 0 still breaks the ring: it runs from the x-arm's end through the +x pocket to the outside.

## 3. Method

`gradients/targetfield.py`.  Each winding surface carries a stream function: current density
J = grad psi x n, in a sine basis that vanishes on the surface's edges.  There are three kinds of
surface:
* a board layer (normal to y), centred anywhere along x;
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
| Rev 3's bore: boards at y = +-3.8, +-3.45 mm wide (the circle) | 23 | 7.8 | 0.8 |
| Boards at y = +-3.8, +-4.4 mm wide | 74 | 28 | 3.6 |
| Boards at y = +-5.2, +-4.4 mm wide | 40 | 5.8 | 1.5 |
| **Wide boards at y = +-3.8, +-7.2 mm wide (x-arms)** | **202** | **175** | 43 |
| Narrow boards at y = +-5.0, +-4.4 mm wide (y-arms) | 45 | 7.7 | 1.6 |
| Walls at x = +-3.95, \|y\| <= 4.0 (x-arms), 0.35 mm pitch | 84 | 7.7 | 26 |
| Tall walls at x = +-4.2, \|y\| <= 7.0, 1 mm pins | 108 | 38 | **59** |

* **Gx** comes from any surface near the water.
* **Gy** needs boards close to the coil and wide.  Between two wide sheets carrying the same current,
  Bx cancels, so the gradient comes from the sheets' edges.  Only the x-arms give the boards that
  width, and a row of pins through a board, which no other copper can cross, takes it away
  (section 7).
* **Gz** comes from current along y (walls of pins) or from wide boards.  At the slot's full width,
  16.8 mm, one pair of layers gives 74 (section 7), without pins.
* Resistances are 0.1-1.1 ohm and inductances 0.02-2.4 uH per pair, which a fast driver can handle.

## 5. The sheet model survives discretisation

Solved patterns cut into wire loops one current step apart and summed by Biot-Savart (`wires`):

| Pattern | Sheet model | Wires | Linearity | Loops |
|---|---|---|---|---|
| Gy, wide boards at y = +-3.8 | 175 mT/m/A | 175 mT/m/A | 4.7 % | 24 |
| Gz, tall walls at x = +-4.2 | 168 mT/m/A | 168.5 mT/m/A | 4.6 % | 32 |
| Gy, narrow boards at y = +-3.8 | 27.5 mT/m/A | 24 mT/m/A | 20 % | 8 |

A winding of eight loops is too coarse to be linear.  The study's own wire figures are in the JSON.
The stack's windings (section 7) are not yet cut into wires.

## 6. Eddy currents, and shielding built into the stack

Unshielded, the windings sit 0.25-0.5 mm from the aluminium.  The aluminium sees up to 0.6-1.7 mT per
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

Every gradient here uses all the study's primaries: wide boards, narrow boards and pin walls
(`shield`), in the 16.5 MHz ring's slot.

| | Unshielded | Shielded | Long-lived Bn on the aluminium |
|---|---|---|---|
| Gx | 223 mT/m/A | 173 mT/m/A (-22 %) | 3 % of unshielded |
| Gy | 137 mT/m/A | 128 mT/m/A (-6 %) | 10 % |
| Gz | 86 mT/m/A | 74 mT/m/A (-15 %) | 7 % |

(In the smaller slot of the 20.3 MHz ring a shield cost 12-39 %.)

* **A wrong first version.**  It nulled Bn only at sample points 1 x 2 mm apart and reported a
  4-23 % cost.  Between the points, Bn was almost unchanged.  The projection onto patterns is what
  the physics asks for.
* **Patterns finer than 4 mm** stay at about 0.01 mT/A.  Their eddy currents die in about 10 us.
* **Weak shielding is worse than none.**  At a low weight the solver uses the shield surface as more
  primary, and the aluminium sees 1.5-2.1 times more field.
* **Shield pitch.**  The study winds the whole shield at 0.35 mm pitch.  Its vertical faces (the
  x-arms' ends, the y-arms' sides) need pins at about 1 mm, so the cost there is understated.
* **One shield per gradient.**  Each gradient needs its own shield winding, in series with its
  primary.  That is three shield layers on every face toward the aluminium, and three rows of pins on
  the vertical faces.  The stack below goes without: its own eddy figures are what pre-emphasis
  has to correct.

## 7. The stack

`model_gradient_stack.py`.  Each copper layer belongs to one gradient, and the copper keeps the
clearances a board house and the slot need: boards 0.15 mm inside the slot, copper 0.3 mm inside a
board's edge, and no copper within 0.25 mm of the aluminium.  From the axis outward, the same above
and below:

| Board | Where | Copper |
|---|---|---|
| Window boards | \|y\| < 3.66 mm, beside the coil; a coil window and a tube slot from the far end | none (T1), or Gz pin rows (T2) |
| Wide board 1, 0.6 mm 4-layer | y 3.66-4.26, +-8.70 mm wide | the coil and its match (3.68); 3.88, 4.08, 4.26 |
| Wide board 2, 0.57 mm 4-layer | y 4.28-4.85 | 4.29, 4.48, 4.66, 4.85 (0.256 mm under the x-arms' roof) |

Each layer, alone, in mT/m per A (`survey`):

| Layer y (mm) | 3.88 | 4.08 | 4.26 | 4.29 | 4.48 | 4.66 | 4.85 |
|---|---|---|---|---|---|---|---|
| Gx | 206 | 195 | 185 | 183 | 171 | 162 | 152 |
| Gy | 196 | 186 | 175 | 173 | 160 | 147 | 134 |
| Gz | 74 | 65 | 58 | 57 | 51 | 45 | 40 |

Resistances are about 1.0-1.3 ohm per layer pair.

**Allocations** (`allocations`), each gradient's needed field from section 1, and its eddy currents
at switch-on:

| | Layers | mT/m/A | R | L | At need | Eddy, own axis | Uncorrectable |
|---|---|---|---|---|---|---|---|
| **T1 Gz** | 3.88, 4.08 | **134** | 2.07 ohm | 4.9 uH | 3.0 A, 18.9 W | -7 % | 2.4 % |
| **T1 Gx** | 4.26, 4.29, 4.48 | **518** | 3.26 ohm | 22.6 uH | 1.25 A, 5.1 W | -29 % | 0.8 % |
| **T1 Gy** | 4.66, 4.85 | **263** | 1.93 ohm | 5.9 uH | 0.95 A, 1.8 W | -19 % | 1.5 % |
| T2 Gz | pin rows + 3.88, 4.08, 4.26 | 121 | 0.45 ohm | 0.7 uH | 3.35 A, 5.1 W | -9 % | 0.4 % |
| T2 Gx | 4.29, 4.48 | 338 | 2.16 ohm | 9.2 uH | 1.92 A, 7.9 W | -29 % | 0.8 % |
| T3 Gx | 4.26, 4.29, 4.48, 4.66 | 650 | 4.07 ohm | 36 uH | 1.00 A, 4.1 W | -30 % | 0.8 % |
| T3 Gy | 4.85 | 134 | 1.10 ohm | 1.7 uH | 1.87 A, 3.9 W | -21 % | 1.6 % |

"Eddy, own axis" opposes the gradient and decays: pre-emphasis.  "Uncorrectable" is what no linear
field takes up, as a fraction of the gradient across the water.  The eddy currents put no shift on B0
(under 0.2 Hz/A) and almost nothing on the other axes (under 1.4 %).  The check leaves 12-21 % of the
windings' long-lived Bn on the offset mesh.

* **Recommended: T1.**  At the cap it gives 1.5 times the slice gradient needed, 3.6 times 16
  pixels' readout (1.8 times 32 pixels') and 4.7 times the phase gradient, with two wide-board
  designs and no pins.
* **Power.**  The readout runs longest.  At 16 pixels it takes 5.1 W while on; a 5 ms readout every
  100 ms averages 0.26 W.  The slice gradient takes 18.9 W while on, but for a few ms per scan:
  3 ms in 100 averages 0.57 W.  Both sit inside the thermostat's 1.6 W of headroom
  ([Magnet_Rev4_Eight_Bar_Halbach.md](Magnet_Rev4_Eight_Bar_Halbach.md) section 13).
* **Pins (T2) trade current for power.**  Rows of pins at x = 4.5, 5.5, 6.5 and 7.5 mm in the window
  boards (|y| <= 3.6, 1 mm pitch) cut Gz's resistance five-fold and its uncorrectable eddy field to
  0.4 %.  The rows then limit the current, so Gz falls to 121 with a third layer.  Worth it if slice
  gradients run long.
* **Turned over.**  A 180-degree turn about the bore maps the top boards onto the bottom ones.  Gx and
  Gy are unchanged by it and Gz reverses, so one design per wide board serves both sides, with Gz's
  terminals swapped below.
* **What did not work.**  A first version ran a full-height row of Gz pins at x = 4.5 mm through
  every board, with narrow boards in the y-arms (`first_version`).  No other copper can cross a row of
  pads, so the wide boards were cut to |x| <= 3.875: a layer pair gave Gy 24-30 instead of 134-196,
  and the best of its allocations reached Gz 102, Gx 155 and Gy 23.  With the wide boards whole, a
  prototype found the narrow boards adding 4 % to Gz and 7 % to Gy, and pins above the wide boards
  nothing, so the y-arms carry no gradient.
* **Lorentz load.**  At 3 A in 0.39 T, about 1.2 N per metre of trace, which the slot takes.

## 8. Open

* **Windings.**  Cut each layer's stream function into traces at 0.35 mm pitch and check the stack by
  Biot-Savart, as section 5 did for single pairs; route the series connections between layers and
  the leads out through the near end.
* **The y-arms.**  The stack leaves them empty.  Closing them adds aluminium round the diagonal
  pockets; it would change the thermal section and the eddy surface, so it waits for the windings.
* **Drivers.**  Three gradients need three waveforms.  The AD3 has one AWG free (W2).
* **Pre-emphasis.**  A time-domain model of the eddy currents' decay, per gradient.
* **RF.**  The nearest gradient layer is 0.26 mm above the coil: loading and coupling, to be checked
  by an EM model or on the bench.
