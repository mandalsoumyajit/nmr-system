# A gradient driver for v1.5: v1 and v2 compared, and the options

**Status: a proposal, 2026-12-27.  Nothing here is laid out or built.**  Options F and H have been simulated as whole
circuits (`simulate_v15_gradient_stage.py`, `simulate_v15_two_battery_loop.py`).  The numbers for the others come from data sheets
and two simple models, `simulate_linear_gradient_driver.py` and `simulate_switching_gradient_driver.py`.

**Recommendation: option H, a linear current loop, on two 12 V batteries.**  It has two power MOSFETs and three small chips,
gives both signs of gradient, and does not switch.  The price is a second gradient battery.

## Option H: a two-way linear current loop

```
              +12 V battery - fuse - N-MOSFET --+
                                                |
W2 - divider - op-amp with capacitor - gates    +-- 50 mohm shunt -- coil -- ground
                    ^     (switch across        |        |
                    |      the capacitor)       |        |
              -12 V battery - fuse - P-MOSFET --+        |
                    |                                    |
                    +------- sense amplifier ------------+
```

* **W2 sets the current's sign and size**, 0.84 A/V.  It can be a scaled replica of the whole pulse, or simply hold the level
  while DIO8 makes the pulse.
* The N-MOSFET (IRLR2905) drives plus pulses and the P-MOSFET (AOD409) minus pulses.  26 W for 10 ms is inside the safe
  operating area of both.
* The shunt is on the driven side of the coil, so the loop also sees a driven lead shorted to ground.
* The op-amp is an OPA182 (zero drift, rated for 36 V in total).  The sense amplifier is an INA241A1, 10 V/V, which accepts
  20 V in total: it runs between the -12 V battery and +5 V, because a minus pulse takes the shunt to about -6 V.
* **One switch (TMUX7219) shorts the loop's capacitor whenever DIO8 is low.**  The op-amp then holds both gates at 0 V, so no
  current can flow between pulses whatever W2's offset or the sense amplifier says, and every pulse starts from the same
  place.  Its enable pin goes to the +12 V battery, so that it is closed without the AD3.
* 1 uF, 10k and a diode in DIO8's line end a stuck pulse after about 9 ms (at most 14 ms).
* About 20 parts do the work.  There are no snubbers, no pulsed supply switch and no logic chips.

Simulated with `simulate_v15_two_battery_loop.py`, 220 pF in the loop, 1 ms pulses 0.4 ms apart, plus-minus-plus:

![simulated pulses](../results/v15_two_battery_loop.png)

| Current | Half way up, plus / minus | With a start kick on W2 | Off to 1 % | Plus against minus area, with the kick |
|---|---|---|---|---|
| 0.1 A | 89 / 107 us | 32 / 37 us | 3 us | 0.67 % |
| 0.35 A | 31 / 36 us | 15 / 18 us | 1 us | 0.24 % |
| 1 A | 15 / 17 us | 10 / 12 us | 2 us | 0.13 % |
| 4.2 A | 8 / 9 us | 8 / 9 us | 4 us | 0.07 % |

* The first pulse is like all the others: the first and the second pair match equally well, to 0.002 %.  No dummy pulse.
* The start delay is the time the gate takes to reach its threshold.  The kick, W2 at full scale for the first 1.4 us (plus)
  or 1.7 us (minus), shortens it.  The rest repeats from pulse to pulse, so the software can measure it on CH2 once for each
  sign and lengthen the pulses to match.  The thresholds of the two MOSFETs differ, so plus and minus need their own values.
  With both thresholds at opposite limits the pair differs by 8 % at 0.1 A without a kick and 1.2 % with one.

Failures:

| Case | Result |
|---|---|
| Sense amplifier dead, or stuck at either rail | about 7 A until W2's pulse ends and DIO8 goes low, then zero |
| DIO8 and W2 stuck on | off after 9 ms |
| Driven lead shorted to ground at 4.2 A | 44 A peak, then back under control |
| Either battery lost in a pulse | no surge, zero afterwards |
| 36 orders of connecting and removing both batteries and the AD3 | at most 0.6 mA outside the pulse |

What the pulse programs need:

* **PGSE and PGSTE run as they do now.**  Both lobes have the same sign, so W2 holds one level for the scan and DIO8 plays the
  lobes.  Simulated this way, three lobes in a row agree to 0.001 %, and less than 1 uA flows between them with W2 at 5 V.
  Both lobes use the same MOSFET, so the difference between plus and minus does not matter, and neither does the start delay
  beyond a small correction to b.
* W2 only has to change during a scan for lobes of opposite sign (bipolar pairs), shaped lobes or the start kick.  For opposite
  signs it may change anywhere in the gap, as DIO8 still sets the edges.  W2 has its own 16,384 points: 1.4 us steps over a
  Delta of 23 ms, 61 us over 1 s.
* Checked on the AD3 itself on 2026-12-27, without the board (`spikes/w2_level_bench.py`): W2 keeps its 16,384 points while W1
  uses all of its own, starts 0.2 us after DIO's first edge and within 8 ns of the same time in 30 runs, and plays on while W1
  is reloaded.  Its level steps came at the programmed times to 0.5 us, seen only as faint pickup on CH2.
* Trim the size of bipolar pairs with W2's level, not with DIO8's timing: DIO8's 2,048 points give 11 us steps over 23 ms.
* W2 is also the timer of the T1 and T2-T2 preparations on v1.  Those carry no gradient.  To combine them with one, use the
  DigitalOut timer that PGSTE uses already.
* One lobe can last up to about 8 ms, because of the capacitor in DIO8's line.
* `hardware.py` needs v1.5's constants (0.84 A/V, 4.2 A, 0.18 T/m/A, no precharge, some 10 us of discharge), the checks have to
  allow a negative current, and DIO9 is no longer used.

The board, `kicad/NMR_v15_AFE` (rev 1.2, 2026-12-27; built by `generate_kicad_v15_afe.py`, laid out in `afe_v15_board.py`):

* v1's RF half, isolators and AD3 interface, outline, holes and RF connector places are kept, so the same base and RF cables
  fit.  Every SMD part is on the top.
* CH2 and W2 have their SMA jacks on the bottom edge under the loop, not at the AD3 end beside the adapter's BNCs as on v1.
  Their traces are 25 and 19 mm; from the old places they were 90 and 154 mm.  Their cables must be longer: about 300 mm by the plan-view
  distances, to be measured before they are ordered.  Use shielded coaxial cable (RG316).  The CH2 cable can run along the
  board's bottom edge; W2's has to cross the board or go round it, so keep it off the receiver's end.
* `tools/emi_audit.py` runs in every build of this board.  No signal of the loop and none of the probe's four control lines
  crosses from one supply plane to another; v1's control lines run under the receiver and cross up to five times.
* In the RF half two things differ from v1.  W1's drive stage `U_TX_DRV` is a THS3091, the single version of the THS3092, of
  which v1 uses only one half there.  Its feedback is 1.1k and 732 ohm, as TI's table asks for this part; the gain is still 2.5.
  `R_TXD_S` is 49.9 ohm instead of 4.99, as on TI's evaluation board, because the transformer's load is almost open: in a
  small-signal model fitted to TI's bandwidths the worst phase margin goes from 35 to 44 degrees and the gain stays within 1 %.
  And at the transmit amplifier `U_TX`, v1's 44 mm loop of -12 V trace round its
  inputs is gone (its exposed pad has four vias to the plane instead), and its 100 nF capacitors are 3.1 and 3.3 mm from the
  supply pins instead of 6.9 and 5.9 mm (TI asks for less than 6.35 mm).
* The gradient battery terminal has three poles, +12 V, ground and -12 V.  Each side has a 2 A slow-blow fuse, a diode that opens
  the fuse if the battery is backwards, 470 uF and a green LED.  **This is a second pair of batteries**: the RF half's own +-12 V
  terminal is isolated from it.
* The pulse current has its own copper up to the shunt.  Two thin traces go from the shunt's pads to the sense amplifier.
* Stock values: 909 ohm, 2.74k and 499 ohm for the 917, 2.75k and 470 ohm calculated.  The table above is for those.
* Disconnect the -12 V battery before charging it: above 15 V the sense amplifier's 20 V limit is reached.
* JLCPCB had only 3 THS3092 on 2026-12-27, and each board takes one (rev 1.0 took two), so they are
  enough for three boards.  The THS3091 had 380.  T_TX_ISO (Coilcraft PWB2010-1L) and L_BIAS
  (Murata LQH32CN4R7M53L), the same parts as on v1, are soldered by hand.

Still open:

* The fuses' and diodes' data sheets could not be fetched.  Their ratings here are from JLCPCB's listings, and the reverse-battery
  protection has not been simulated.
* The switch itself is now what turns the coil off.  If it fails open together with the sense amplifier, only the fuse is left.
* The software should stop a scan when CH2 does not show the current it asked for.
* The start kick overshoots into a shorted output (67 % at 1 A with no coil resistance), not into the coil.
* The MOSFET models are approximate, and nothing has been measured.

With only one battery the coil has to sit between two halves, which takes four power MOSFETs: `simulate_v15_linear_stage.py`.

## What the coil needs

The v1.5 coil is almost a resistor: 1.21 ohm and 2.1 uH, so its own time constant is under 2 us.  It gives 0.18 T/m per
ampere.

| Current | Gradient | bD for water, two 2 ms pulses 20 ms apart |
|---|---|---|
| 1.6 A | 0.29 T/m | 1.1 |
| 3.0 A | 0.54 T/m | 3.7 |
| 4.5 A | 0.81 T/m | 8.4 |

* A diffusion measurement needs bD of about 1 to 4, so 3 A is enough and 4.5 A leaves room.
* Pulses last a few milliseconds.  At 4.5 A the coil warms by about 3 K per millisecond, so they cannot be much longer.
* The two pulses of a pair must match closely, or the echo loses phase.  Repeatable matters more than fast.
* The magnet has a strong gradient of its own.  Repeating a scan with the pulses reversed and averaging removes the mixed
  term between the two gradients, so a driver that can reverse is worth having.

## v1 and v2

| | v1 | v2, for one channel |
|---|---|---|
| Method | switches the bridge on and off around the set current | fixed-frequency PWM bridge with output filters |
| Direction | one | both |
| Parts | 39, seven of them chips besides the regulator | 55, plus 42 shared (carrier, safety and supply) |
| Set-point | AD3's W2, directly | a DAC run by the board's controller, because W2 carries the PWM's triangle wave |
| Switching noise | while current flows | while current flows |
| Status | **never worked**: the bridge chips' footprint was mirrored (fixed in AFE rev 4.4) | not built; same mistake, fixed |

* **v1 is complicated because it switches.**  A switching driver needs an inductor to smooth the current, and this coil has
  almost none.  Hence the 100 uH ballast, which stores fifty times the coil's energy, and then the comparator, the logic
  and the fast current sensor that manage it.
* **Switching saves little here.**  It pays when current flows all the time.  Here a 4.5 A scan leaves about 0.1 J in a
  linear amplifier.
* **v2's driver suits v2**, which has three channels, a controller and long shaped pulses.  One channel of it would bring
  most of that with it.

## The options

| | Parts (chips) | Direction | Reach at 12 V, worst case | Main drawback |
|---|---|---|---|---|
| **A. One OPA549 on +/-12 V** | about 15 (1) | both | 5.4 A | a second 12 V battery for the gradient |
| B. Two OPA549 back to back on one 12 V | about 26 (3) | both | 3.9 A | the shunt floats, so it needs a current-sense amplifier |
| C. One MOSFET as a current sink | about 13 (2) | one | about 7 A | no reversal |
| D. v1's bridge, footprint corrected | 25 (7) | one | 4.5 A | untested, switches, bulky ballast, fine-pitch chips |
| E. One channel of v2 | about 97 | both | 4.5 A | needs the controller board too |
| **F. v1's method with one DRV8412** | about 30 (4) | one, or both with one more logic chip | 4.5 A | switches; bulky ballast |
| G. One DRV8262, regulating by itself | about 15 (1) | both | 4.5 A | the two pulses of a pair do not match well enough |
| **H. Linear loop, an N and a P MOSFET, driven-side shunt** | about 20 (3) | both | 4.2 A | a second 12 V battery |

The counts are of the parts that do the work.  Each option also needs its connectors, fuses, reverse-battery protection and
a power light; v1 has 14 such parts, and A needs a second set for -12 V.  The counts for A, B, C, F, G and H are estimates.

## Option F: an easier bridge that JLCPCB stocks

JLCPCB's catalogue on 2026-12-27, for chips with both transistors inside:

| Chip | In stock, price for one | Package | Verdict |
|---|---|---|---|
| **TI DRV8412DDWR** (C79852) | 1,079, $6.91 | HTSSOP-44, leads at 0.635 mm, pad underneath | **best fit** |
| TI DRV8262DDWR (C22427252) | 488, $6.71 | the same | option G: too coarse |
| TI DRV8952DDWR (C21860344) | 1,010, $12.86 | the same | works, but 0.6 us delay against 38 ns, and 200 kHz at most |
| TI LMG2100R044 (C22453052) | 6,580, $5.65 | leadless, 4.5 x 5.5 mm | as fast as EPC's, but needs the dead-time logic and hides its joints |
| Infineon BTN8982TA (C74175) | 9,603, $4.82 | TO-263-7, very easy | made for slow motor drives |

What the DRV8412 changes:

* **One chip replaces both EPC2152s.**  It holds four half bridges, and we would use two.
* **The inverters and OR gates go**, because it has one input per side and makes its own dead time (5.5 ns).
* **It protects itself** against over-current (one resistor sets the level), overheating and low gate voltage.
* **Its leads can be seen and touched up with an iron.**  KiCad has the footprint, so we would not draw one.  The pad
  underneath still needs reflow, which JLCPCB does.
* **It is rated for more than we need**: 3 A continuous and 6 A peak for each bridge, up to 52 V.
* **The rest of v1's circuit stays**: 100 uH ballast, shunt, current-sense amplifier, comparator, W2 and DIO8.

The two pulses of a pair must match.  With the battery sagging by up to 0.1 V and the coil 1 % warmer in the second pulse:

| | Switches at | Mismatch, 1 A / 3 A | Echo lost, 5 mm sample |
|---|---|---|---|
| F: DRV8412, 0.1 A band | 110 to 250 kHz | 0.04 % / 0.01 % | 0.1 % |
| G: DRV8262 by itself | about 100 kHz | 1.3 % / 0.07 % | nearly all at 1 A, 4 % at 3 A |

To settle in the design:

* **The comparator's band goes up to about 0.1 A.**  At v1's 0.04 A it would switch near the chip's 500 kHz limit.
* **Its logic inputs take 3.6 V at most**, so the comparator needs a 3.3 V output, not 5 V.
* **It wants 10.8 to 13.2 V.**  A full 12.6 V lithium pack is fine, but recharge it at about 10.8 V.
* **Use its latching over-current mode.**  The other mode does not work with one side held still, as here.

## Option A: the linear circuit

```
W2 --[divider, 0.09]--(+)
                        OPA549 --- ferrite --- coil --- ferrite ---+--- 0.1 ohm --- GND_AD3
                   +--(-)                                          |
                   +-----------------------------------------------+---[1k]--- CH2
```

* **The set-point stays 0.90 A/V on W2**, and negative volts now reverse the current.
* **DIO8 stays the enable.**  It drives the amplifier's own enable pin, which works from 3.3 V logic.  A pull-down keeps the
  output off at power-up.  Off, the amplifier leaks 0.2 mA typically and 2 mA at most, or 0.4 mT/m.
* **The idle clamp (DIO9) goes away.**
* **CH2 reads the shunt directly**: 0.45 V at 4.5 A.
* **One resistor sets the amplifier's own current limit**, at about 5 A.
* **Speed:** the current rises in 4 to 5 us and is within 0.01 % after about 40 us.
* **Heat:** 24 W while a pulse is on, about 0.1 J a scan.  A small heatsink is enough, plus a limit on duty in software.
* **It is hand-solderable**: an 11-pin through-hole package, and nothing else smaller than 0805.  Its metal tab is at
  -12 V, so the heatsink must not touch ground.
* **A lab supply can run it** for the first tests.  Two supplies in series make +/-12 V, and the coil returns almost
  no energy to them.

TI's smaller OPA548 is simpler to mount but is rated for 3 A.

Others drive small gradient coils with this amplifier, for example the
[tabletop MRI amplifier](https://tabletop.martinos.org/index.php/Hardware:GPA) from the Martinos Center, which uses two
back to back on +/-15 V, and [this current source](https://arxiv.org/pdf/2406.19944), which uses one.

## Still to check before a layout

* Option A's stock.  JLCPCB has no OPA549.  Its one easy alternative there, the OPA548FKTWT (113 in stock), costs $57 and is
  rated for 3 A.  TI lists the OPA549 as active, and listings put the OPA549T at about $30 to $35 for one, but they disagree on
  how many DigiKey and Mouser have.  Look there before settling on it.
* Option A's loop with TI's own SPICE model and the real lead inductance.  The simple model gives a phase margin of 54 to 56
  degrees and up to 12 % overshoot, which a small capacitor could reduce.
* Option A's safe operating area with a shorted output.
* Option A's offset, up to 5 mV, is up to 50 mA of current.  It has to be measured and subtracted in software.
