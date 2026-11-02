# AFE v2: a controller for the three gradients and the thermostat

**Status:** proposal, 2026-11-02.  It settles the AFE v2's split between the Analog Discovery 3 and a
small dual-core microcontroller on the board.  The controller block is drawn (section 11): six sheets
of `kicad/NMR_v2_AFE` (`afe_v2_schematic.py`), ERC clean, with the values still to check against the
vendors' documents listed there.

The v2 system needs three gradient channels (`docs/Gradient_Set_3D.md`) and a thermostat
(`docs/Magnet_Rev4_Eight_Bar_Halbach.md` section 13).  v1 drove its one gradient from the AD3: W2
set the current, and DIO8/9 gated the bridge (`docs/Software_Interface_Scope.md`).  The v2
thermostat was planned the same way: a converter on DIO3-6, the heater on DIO11, and the loop in the
host software.  This note moves both onto a controller on the AFE v2.  The AD3 keeps the RF, the
receiver, the T/R switch and the timing of the sequence.

## 1. Why not the AD3 alone

* **No analog output is left.**  W1 is the RF.  W2 is v1's one gradient set-point, and in the split
  sequences it is also the timer (`docs/Preparation_Acquisition_Sequences.md`, `nmr_ad3/prep.py`).
  Three gradients need three set-points that move: ramps, the eddy currents' pre-emphasis tails, and
  a new amplitude every phase-encode step.
* **DigitalOut cannot stand in for them.**  The AD3 could feed an SPI DAC with frames from
  DigitalOut, as it feeds the T/R switch.  But every point of a ramp is a frame per channel.  A
  custom DigitalOut channel holds about 2,048 bits (S6), so the pattern runs out within a lobe or
  two, and a pre-emphasis tail is out of reach.
* **The thermostat would run only while the software does.**  The loop is slow: a 10-minute plant,
  a 2-minute closed loop.  But it must run continuously.  From the AD3 it runs only while the host
  software has the device open, and the magnet, 7 K above the room, drifts every time the software
  closes.  Its largest gain is the gradient-power feedforward: imaging drift falls from 2.9 to
  0.10 kHz, and a CPMG run from 11.9 to 0.41 kHz.  That needs the gradient power, which only the
  thing playing the gradients knows.

The AD3's DIO count is not the problem; its analog outputs, its pattern depth and its session are.

## 2. The split

| Who | What |
|---|---|
| **AD3** (unchanged role) | W1 RF, CH1 receiver, the T/R SPI frames (DIO0-2), TR_GATE (DIO10), and the sequence's timing: a trigger edge per gradient segment and a SCAN_ACTIVE level |
| **Controller** (new) | three gradient set-points and their gates; the three gradient currents monitored; the thermostat (sensor, heater, fan, loop with feedforward); the host link for tables and telemetry |
| **Analog current loops** (v1's, x3) | each channel's hysteretic loop: `TLV3501` comparator, `AD8410A` sense, `EPC2152` bridge, 100 uH ballast inductor.  The controller sets the loop's reference; the loop makes the current |

The fast loop stays analog.  Its comparator acts in nanoseconds on the measured current.  It is
designed and simulated (`simulate_bangbang_gradient_controller.py`, `tools/check_gradient_logic.py`).
The controller supplies its reference and its enable, as W2 and DIO8/9 did.

## 3. The controller: RP2350, dual core

Dual-core as suggested (2026-11-02): one core plays the gradients, the other runs the thermostat and
the USB link.  A table upload, a USB transfer or a thermostat calculation then never delays a
gradient segment, by construction rather than by careful interrupt priorities.

* **Core 1: the gradient engine.**  It expands each segment into DAC frames, scaling stored shapes by
  the segment's amplitudes, into a double buffer that DMA feeds to a PIO state machine.  The PIO
  writes the frames to the DAC and drives each channel's EN and IDLE_CLAMP lines in the same
  instruction stream (DIR now comes from each driver's own loop, section 5).  So the frames and the gates are cycle-exact against each other.  The
  segment's start waits on the AD3's trigger edge inside the PIO.
* **Core 0: everything slow.**  It runs the USB link, the thermostat loop, the fan, the current
  monitor's logging, and the watchdogs.
* **Why the RP2350 (Pico 2's chip) and not the RP2040.**  The RP2350 has Cortex-M33 cores with a
  floating-point unit, for the loop and the feedforward.  It has 520 KB of SRAM for tables, and three
  PIO blocks (twelve state machines).  Its USB bootloader (BOOTSEL, drag-and-drop UF2) updates the
  firmware with no programmer.
* **Against the alternative weighed, the STM32G474.**  The G474 has three 12-bit DACs on chip and a
  better ADC.  With DMA its CPU is not in the timing path either, so one core would do.  The RP2350
  costs one external DAC.  For that it buys:
  * the core isolation;
  * PIO for the gate lines;
  * the USB bootloader;
  * 16 bits instead of 12, and a 0-5 V output that fits v1's set-point divider unchanged (section 4).
* **On the board: the RP2354A** (decided 2026-11-02).  It is the RP2350A with 2 MB of flash in the
  package, so no external flash.  It sits on the AFE v2 with the Pico 2's support circuit (12 MHz
  crystal, BOOTSEL button, SWD header, USB-C), and JLCPCB assembles it with the rest.  The other
  option was a Pico 2 module soldered by its castellations; it was not chosen.  JLCPCB stock is still
  to check.

## 4. The set-point DAC

TI's `DAC80504`: four 16-bit channels, a 2.5 V internal reference and SPI.  It is the 4-channel part
of the `DAC80508` family, and KiCad carries it.  Three channels are the gradient set-points; the
fourth is GRAD_ZERO, the drivers' zero-current level at mid-scale (section 5, "Bipolar"; on a test
point until the driver sheets are drawn).  Its LDAC is tied low, so each channel updates at the end of its
own frame.  The three channels then change 0.48 us apart.  That skew is far below the 37 us ramp, so
the simultaneous update the first draft wanted is not needed.

* **Scale.**  2.5 V reference with gain 2: 0-5 V out.  v1's set-point input takes
  0-5 V at 0.90 A/V and is capped at 4.49 A by its divider.  The bipolar driver keeps the divider,
  returned to GRAD_ZERO, with a 25 mOhm shunt: 0-5 V then sets -4.49 to +4.49 A, 1.8 A/V about
  mid-scale (section 5).  One step is 137 uA (16 bits), against the loop's 18 mA hysteresis band.
* **Headroom: the DAC has its own 5.3 V supply (found and decided 2026-11-02, SBAS871C).**  The
  output reaches at most VDD less 4 mV unloaded (0.15 V at 5 mA).  Full scale is 2 x 2.5 V = 5.0 V.
  On +5V_CTL (an L78M05, 5 V +-4 %) a 4.8 V rail would clip the codes above about 4.79 V, so the
  highest set-point would be about 4.31 A, not 4.49 A.  The DAC's VDD is therefore +5V3_DAC: a
  MIC5205 adjustable LDO from +12V_CTL.  Its 1.242 V reference sits between OUT and ADJ, so
  10.2 k goes from OUT to ADJ and 33.2 k from ADJ to ground: 1.242 V x (1 + 33.2 k / 10.2 k) =
  5.29 V (DS20005785A, 4.8).  With the reference's 2 % over temperature and 1 % resistors it stays
  between about 5.10 V and 5.47 V.  That is above full scale plus the few mV of headroom the
  dividers' sub-mA load needs, and below the DAC's 5.5 V.  470 pF on ADJ quiets the reference,
  which sets a 2.2 uF minimum on the output.  The datasheet asks for about 5 R of ESR or less, but
  warns that ultra-low ESR can oscillate.  So the output capacitor is a 4.7 uF tantalum placed at
  the DAC, and the DAC keeps only its 100 nF ceramic.  The full scale is the reference's, so the
  4.49 A cap does not move.  (The alternative, a firmware ceiling at 95 %, would have cost 4 % of
  the gradient on every board.)
* **Power-up.**  The outputs hold zero scale (RSTSEL low) and the interface accepts frames 250 us
  after VDD is valid.
* **Rate.**  A 24-bit frame at 50 MHz takes 0.48 us.  The three frames update all three channels
  about every 1.5 us.  The DAC settles in 5 us typical, quarter to three-quarter scale, and slews
  at 1.8 V/us (SBAS871C, at 5.5 V, gain 2).  Both are well
  inside the coil current's own slew: 12 V across 100 uH is 0.12 A/us, about 37 us from zero to
  4.49 A.  The set-point therefore leads the current; it never limits it.
* **Pre-emphasis.**  The host computes each gradient's correction (a sum of exponentials identified
  at commissioning, `Gradient_Set_3D.md` section 6).  It bakes the correction into the stored shapes.
  The controller only scales and plays them.

## 5. Gradient segments and timing against the AD3

* **Tables.**  The host uploads, before the run:
  * a few stored shapes (ramp, plateau, ramp, pre-emphasis tail; normalised);
  * a segment list: for each segment a shape, three channel amplitudes, and the gate timing.

  A phase-encode table costs one amplitude per step, not one waveform per step.
* **One trigger per segment.**  The AD3's DigitalOut, on the same pattern as the T/R lines, gives one
  edge on GRAD_TRIG (DIO8) per segment.  DigitalOut's latency is a fixed 112 ns, measured.  The PIO
  waits on the edge, so the controller adds about 20 ns, with one clock of jitter (6.7 ns at
  150 MHz).  The DAC's frame and settling add a fixed few microseconds.  The total is constant: it
  is calibrated once against the measured current, and the compiler advances each trigger by it.
* **No clock lock needed.**  Each segment is short: a lobe of 0.3 ms to a few ms (PGSE's are 2 ms;
  its 20 ms is the spacing between two segments, each started by its own edge).  Between the
  controller's crystal and the AD3's clock, 50 ppm over a 5 ms segment is 0.25 us, and every segment
  starts on the AD3's own edge.  So drift cannot build up over a train, and the AD3's Trigger IO 1 stays free
  for the receiver's phase-locked LO (option B, `Software_Interface_Scope.md` F4).
* **Accounting.**  The controller counts the segments it has played.  The host checks the count
  after each scan and repeats a scan that missed one, as the record helper does with its samples.
* **Bipolar (designed and simulated 2026-11-02, `simulate_bipolar_gradient_driver.py`,
  `results/bipolar_gradient_driver.png`, `.json`).**  v1's bridge logic is one-directional
  (`HSIN_B` tied low).  Phase encoding and readout need both signs.  Each driver keeps v1's bridge,
  and DIR picks which leg switches:
  * DIR = 0: leg B holds its low side and leg A switches: +VIN while K is high, otherwise a coast
    through both low sides.
  * DIR = 1: leg A holds its low side and leg B switches: -VIN while K is low, otherwise the same
    coast.

  K and DIR come from the continuous-time loop below (adopted 2026-11-02), which replaced v1's
  hysteretic comparator; the logic, the shunts and the scale here are the same for both.
  * **Logic.**  HSIN_A = EN.~DIR.K, HSIN_B = EN.DIR.~K, and each low side is (EN + CLAMP) AND NOT its
    own high side.  So no input state can command both FETs of one leg on, and the EPC2152's own
    lockout is a second guard.  EN low is v1's two safe states: all off, or with CLAMP both low sides
    on, which also charges both bootstraps.  It is 74LVC08 + 74LVC00 + 74LVC2G04 + 74LVC1G32 per
    channel; the script checks all 16 input states, and the LTspice runs are generated from the
    same gate list.
  * **Two shunts, the quiet one read.**  Each leg has a 25 mOhm shunt beside its switch node, each
    with an AD8410A.  DIR selects, through an analog switch, the one on the leg that is not
    switching.  The reason is in the AD8410A's datasheet (Rev D, Theory of Operation): after a large
    input common-mode step it holds its output for about 1 us.  A shunt on the switching leg is
    therefore read 1 us late after every edge.  Simulated with one shunt on leg B, it was held 40 %
    of the time on the -3 A plateau: the ripple doubled (32 to 67 mA) and the error through zero
    rose from 26 to 116 mA.  The held leg is always a low side, so neither bootstrap drains.  The
    EPC2152 draws 9 mA typical from VBOOT with its high side idle, so 4.7 uF held high would reach
    its UVLO (6.25 V rising, 0.5 V hysteresis) in about 3 ms.
  * **Scale.**  At 25 mOhm the AD8410A gives 0.5 V/A.  Its two reference pins, tied together, take
    GRAD_ZERO: the DAC's fourth channel at mid-scale, 2.5 V.  The output is GRAD_ZERO + 0.5 V/A,
    within the datasheet's 5 mV and 16 mV of the rails.  v1's divider is unchanged, except that its
    9.09 k leg returns to GRAD_ZERO instead of ground.  So a DAC output of 0-5 V sets -4.49 to
    +4.49 A, zero is the mid-scale code, and the cap holds in both signs.  At 50 mOhm the 2.5 V each
    side would have reached only 2.5 A, and Gz needs 3.1 A.  Both the set-point and the sense then
    centre on the DAC's own reference, so the AD8410A's supply tolerance does not matter.  The load on
    GRAD_ZERO is under 1.5 mA: six AD8410As at 30 k each and three divider legs.
  * **Why not v1's hysteretic loop.**  A hysteretic loop's frequency is set by the coil:
    f = (VIN - I R) I R / (VIN L dI).  The v2 coils' 2.0-2.3 ohm make it about 890 kHz on Gz, against
    411 kHz for v1's 0.5 ohm coil, and it wanders with the current and the supply.  v1 never
    switched while it listened (its PGSE lobes blank the receiver); v2's readout gradient switches
    through the acquisition.  The hysteretic design is kept for the record
    (`simulate_bipolar_gradient_driver.py`).  Its result that matters here: DIR must follow the
    drive the loop wants, not the set-point's sign; scheduled by sign, a ramp through zero missed by
    750 mA.
  * **The loop (`simulate_pwm_gradient_driver.py`, `results/pwm_gradient_driver.png`, `.json`).**
    An error amplifier compares the set-point with the selected AD8410A.  It is a PI with its zero at
    the plant's R / L and a pole at 3 f_c to keep the sensed ripple off the modulator, clamped at
    +-1.05 V and reset while EN is low.  Its output u drives sign-magnitude PWM on a 0-1 V triangle:
    * DIR is a comparator on u with 10 mV of hysteresis, so the direction follows the loop.  The
      host no longer schedules it, and the PIO no longer drives the three DIR lines;
    * K = (u > tri) OR (DIR AND u > -tri), into the unchanged gate network.  Leg A switches with
      duty u, or leg B with duty -u, and the gain is linear through zero.

    The compensation is one network for all three channels: gm Rz = 4.57, Rz = 10 k, Cz = 4.76 nF,
    Cp = 133 pF.  The ballast dominates L, and R is 2.0-2.3 ohm on all three, so Gx's zero fits the
    others within 10 %.
  * **The switching frequency is chosen, not found.**  f_sw = f0 / 41.5 = 397.6 kHz puts the
    Larmor frequency midway between harmonics 41 and 42: the nearest switching line is 199 kHz from
    f0, outside the readout's +-58 kHz.  f0 moves 22 kHz/K, so the triangle's clock comes from the
    controller and the firmware sets f_sw from each magnet's f0.  The ripple's own sidebands, at
    +-f_sw, fall outside the field of view as long as f_sw exceeds twice the readout half-band.
  * **Simulated (Gx T4: 2.16 ohm, 9.2 uH; Gz T4: 2.07 ohm, 4.9 uH; 100 uH ballast, 12 V):**
    * switching 398.6 kHz measured, fixed, the same on both legs and every plateau;
    * Gx readout at 1.92 A: mean 1.9203 A; ripple 65 mA peak-to-peak (Gz at +-3 A: 71 mA);
    * a 4.0 us lag, 1 / (2 pi f_c), the same through every ramp.  The compiler advances the
      set-points by it, as it does the trigger latency;
    * settled to 5 mA 8 us after the readout's ramp.  A 0.1 A step rose 10-90 % in 5.5 us with
      2.7 % overshoot;
    * Gz +3 A -> -3 A tracked to the lagged set-point; DIR toggled only through zero.  Both
      bootstraps stayed at 11.9 V.
  * **The loop's speed does not depend on the current (`--sweep`,
    `results/pwm_gradient_driver_sweep.json`).**  A linear current source whose output device sets
    its transconductance (a BJT's Ic / VT, a MOSFET's square root of I) loses loop gain as the current
    falls.  This loop's gain is VIN / V_tri x H / (R + s L): no factor in it moves with the current.
    The bridge is synchronous, so it never enters the discontinuous mode where a PWM loop's gain does
    fall at low current.  On Gz, a 50 mA step up and back at -3, -1, -0.05, 0, 0.02, 0.05, 0.2, 1 and
    3 A rose 10-90 % in 4.8-6.7 us at every level, through zero included.  Overshoot was under 1.7 %,
    except 3.9 % and 7.3 % at 0.02 A, the edge of DIR's 10 mV dead band.  What does move it:
    * VIN: f_c is proportional to it (8 % for a 1 V sag), unless the triangle's amplitude is made to
      track VIN;
    * the ballast: Murata gives no inductance-current curve for the 1410475C, only that its 7.5 A
      rating is where L has fallen to 60 %.  So f_c rises at high current, by at most 1 / 0.6.  The
      simulation's inductor is linear and does not show this;
    * near zero, the real comparators' and gates' delays and the EPC2152's 15 ns minimum pulse
      (0.6 % of duty at 397.6 kHz) make a dead zone the ideal comparators here do not have.
  * **The readout's image (the set-point's ripple and drift, 32 pixels, +-58 kHz, 276 us).**  The
    image error is -66 dB, and it is not the ripple.  Over the window the averaged current drifts
    1.5 mA (0.08 %): the tail of the plant's 48 us time constant, which the PI's zero cancels only
    approximately (the EPC2152's on-resistance is in R).  That drift alone gives -66 dB; the 65 mA of
    ripple alone gives -89 dB filtered and -80 dB if the receiver picks samples at the readout's own
    rate.  Moving the zero above the plant's pole would shorten that tail, if it ever matters.
  * **Open: R/L is not known ahead of time, and R moves with temperature (`--robust`,
    `results/pwm_gradient_driver_robust.json`).**  Gx readout, compensation designed on the nominal
    coil:

    | zero | plant | drift in the readout | settled to 5 mA | image error |
    |---|---|---|---|---|
    | at R/L (as above) | nominal | 1.5 mA | 8 us | -66 dB |
    | at R/L | coil R +20 % (about 50 K) | 14.3 mA | 91 us | -47 dB |
    | fixed, f_c / 5 | nominal | 18.7 mA | 62 us | -48 dB |
    | fixed, f_c / 5 | coil R +20 % / -20 % | 16.7 / 20.4 mA | 60 / 63 us | -49 / -48 dB |
    | fixed, f_c / 5 | ballast L -30 % | 10.0 mA | 53 us | -53 dB |

    Cancelling the plant's pole is exact only on the nominal coil: 20 % of R costs ten times the
    drift.  A fixed zero makes the response insensitive to R, but its own tail is as large.  To
    first order, what follows a ramp is a residual of about (w_z - R / L) / w_c of the step, decaying
    at w_z.  However the zero is placed, an error in R moves that residual by dR / (w_c L), with
    w_c L = 27 ohm here.  So R's uncertainty is reduced only by raising w_c L (a higher f_sw, or a
    larger ballast), by measuring R in operation, or by making the tail R-independent and taking it
    out in the pre-emphasis the host already computes.  On a plateau the integrator's output is
    u = V_tri I R / VIN, so each coil's R is observable without extra parts if u reaches an ADC.
  * **Safe state.**  EN dropped at -2 A: the current discharged into the supply in 12 us.  SW_A rose
    to 13.7 V and SW_B fell to -1.7 V, inside the AD8410A's -2 V to 70 V input range.
  * **A firmware limit.**  A set-point the supply cannot reach (|I_set| R near VIN) saturates u and
    leaves one high side on.  That is the bootstrap drain above, so the compiler refuses one; Gz's
    3.1 A needs 6.8 V of 12.
* **What the AD3 then gives up and gets back.**  DIO8/9 change from GRAD_EN/IDLE_CLAMP to
  GRAD_TRIG/SCAN_ACTIVE.  W2 is free again (the split sequences' timer).  DIO3-6 and DIO11 are no
  longer needed for the thermostat.

## 6. Current monitor

Each channel's selected `AD8410A` output (the one its comparator reads) also goes to the RP2350's
ADC.  It is GRAD_ZERO + 0.5 V/A, 0.26-4.75 V over +-4.49 A, and the 10 k / 20 k divider makes that
0.17-3.16 V, inside the ADC's 3.3 V.  The ADC has four inputs, 12 bits and 500 kS/s shared, so about
166 kS/s per channel.  This is for the controller's own use:
* the I^2 R power for the thermostat's feedforward, with each winding's resistance measured;
* a log of what each segment actually played, sent to the host with the scan;
* faults: an open or shorted coil, a current that does not follow its set-point.

The precise gradient calibration still uses the AD3's CH2, in a separate calibration scan.

## 7. Thermostat

* **Sensors.**  The 10 k NTC in the holder's sensor hole, read ratiometrically by an `ADS1220`
  (24 bits, about 0.5 mK per 1 s reading) on the controller's second SPI.  The ADS1220's second input
  reads a room NTC on the AFE (adopted 2026-11-02).  The room is the larger disturbance (1.1-2.3 kHz,
  magnet doc section 13), and a room reading allows it to be fed forward too.  Both NTCs sit in 10 k,
  0.1 % dividers from +3V3_A, which is also the converter's reference.
* **Heater.**  The two films in parallel, 12 V, 4 W, switched by a logic-level MOSFET.  The heater is
  time-proportioned over about 10 s.  Its edges move only while SCAN_ACTIVE is low, so no switching
  edge lands in an acquisition.  If SCAN_ACTIVE stays high past a limit (provisionally 30 s), the
  loop switches anyway and logs it.
* **Loop.**  PI with the gradient-power feedforward, on core 0, at about 1 Hz.  The host sends the
  set point and the slow f0 trim (the WP6 tracker, once a minute).  The MPC option (option B) can
  run in the host and send a heater power instead.
* **Fan.**  PWM at a fixed speed, with its tachometer read: a stopped fan is an alarm.
* **Hardware heater cut-off, independent of the firmware.**  An `LM393` window comparator on the
  holder NTC's own divider releases HTR_OK only while the holder is below 45 C and the NTC is present.
  HTR_OK is ANDed with the controller's heater PWM, and the firmware reads it back.  One window covers
  the failures:
  * an NTC that has come loose or been unplugged reads as cold, and the open threshold catches it;
  * a short reads as hot, and the hot threshold catches it.

  So J_GRAD needs no second pair.  1 M from HTR_OK to the hot threshold gives about 0.4 K of
  hysteresis.  The open threshold is 2.41 V (10 k / 27 k), so an NTC above 27 k (below about -2 C)
  reads as open.  It was 3.0 V until the LM393 datasheet showed the input range ends at VCC - 2 V,
  2.8 V on a 4.8 V rail.  At 3.0 V both inputs of an open NTC would be out of range and the result
  undefined.  At 2.41 V the threshold input stays in range, and the datasheet then guarantees a
  low output (SLCS005AH, 7.2.2).  The comparator's input current shifts the converter's reading by under 0.1 K, and the
  f0 trim takes that out.  No bimetal cut-off: their discs are nickel-iron, and this one would sit on
  the magnet.
* **It runs without the host.**  The controller and the heater are powered from the heater's 12 V
  supply, not from the AD3's V+, which the software switches off at close.  So the magnet stays at
  its set point between sessions.

## 8. Interfaces, power and safety

| Line | From - to | What |
|---|---|---|
| GRAD_TRIG | AD3 DIO8 -> controller | one rising edge per gradient segment |
| SCAN_ACTIVE | AD3 DIO9 -> controller | high for a scan: gradients may be enabled; heater edges wait |
| FAULT (optional) | controller -> AD3 DIO (a spare) | a gradient or thermostat fault, captured by DigitalIn, for the sequence to abort on |
| USB | controller -> host PC | tables, arm, segment count, current logs, thermostat telemetry, firmware updates |
| EN, IDLE_CLAMP, DIR, x3 | controller -> each driver | the bridge gates, as DIO8/9 were, plus the direction |
| SET, x3 | DAC -> each driver's divider | the current set-point, 0-5 V for -4.49 to +4.49 A |
| GRAD_ZERO | DAC -> every driver | mid-scale, 2.5 V: the AD8410As' reference and the dividers' return |

* **Power.**  The controller domain runs from the heater's 12 V supply, which is always on, through a
  fuse and a reverse-polarity P-FET (+12V_CTL).  The heater and the fan run from the same supply.  The
  regulators are linear, so nothing switches near the receiver; the load is about 60 mA, so 0.4 W:
  * an `L78M05` for +5V_CTL (the DAC's VDD, the comparator);
  * an `AP2112K` for +3V3_CTL (the RP2354A, the logic);
  * an `MCP1700` for +3V3_A (the ADS1220 and the NTC dividers).

  The RP2354A makes its 1.1 V core on its own switching regulator, through an external inductor.
  USB is sensed only (VBUS_DET), never a supply, so firmware updates need the 12 V supply on.
* **The AD3 lines.**  Pull-downs hold them low on the controller's side, so an unpowered or closed
  AD3 reads as "no scan".  A line driven back to the AD3 goes through an Ioff buffer powered from the
  AD3's V+, so a powered controller never back-feeds an unpowered AD3.
* **Ground.**  The AD3's ground is the PC's USB ground.  The controller sits in the same domain
  (GND_AD3, where v1's gradient logic already is), so its own USB to the same PC adds only a parallel
  return through the PC.  The gradient's battery current stays in its local loop.  If the receiver
  shows that loop, a USB isolator goes in; leave room for one.
* **Gradient enable.**  The gradients are enabled only when, in hardware, the controller's EN AND
  SCAN_ACTIVE AND a watchdog the controller must keep toggling are all true.  A hung controller, or a
  closed AD3, leaves the bridges in their safe state.  The 4.49 A cap stays in each divider.

## 9. What changes in the software

* **WP7 (`nmr_ad3`).**  The gradient program compiles to the controller's shapes and segment list.
  DigitalOut carries GRAD_TRIG edges, advanced by the calibrated latency, and SCAN_ACTIVE.  The
  validator keeps its checks: current, duty, eddy settling, and b reported.  The scan fails when the
  controller's segment count is wrong.
* **The thermostat moves out of the host.**  The host only sets, trims and logs it, over the
  controller's USB.
* **A new firmware** for the RP2350, in this repository (C, Pico SDK): the segment player (core 1 and
  PIO), the thermostat and USB (core 0), and a host-side mock as for the AD3 (WP9).

## 10. Open

* the values still to confirm (section 11);
* JLCPCB stock of every new part;
* for the driver sheets (the bipolar logic itself is settled, section 5):
  * the continuous-time loop's parts against their datasheets: the error amplifier, the PWM and
    DIR comparators, and the triangle generator clocked from the controller (section 5);
  * the parts the bipolar driver adds, against their datasheets: 74LVC00, 74LVC1G32, the analog
    switch (SN74LVC1G3157 proposed), and the TLV3501's own hysteresis at 0.5 V/A (v1's 249 k was
    sized for 1.0 V/A);
  * the gradient supply: one battery for three channels, or one each;
* the USB isolator's footprint (fitted only if the receiver needs it).

## 11. The schematic so far (`kicad/NMR_v2_AFE`)

`afe_v2_schematic.py`, built by `generate_kicad_v2.py afe`: 138 symbols, ERC 0 errors 0 warnings,
the netlist as placed, and no sheet-layout findings.  Every pin number is read from KiCad's own
library symbol for the part (`KI_SYM`), not typed in.

| Sheet | Contents |
|---|---|
| 2 RP2354A | supplies with decoupling; core regulator (L_CORE); 12 MHz crystal; USB-C device (27 R, 5.1 k CC, VBUS sensed); BOOTSEL; SWD |
| 3 Supplies | 12 V in, fuse, reverse P-FET, +12V_CTL; L78M05, AP2112K, MCP1700; MIC5205 at 5.29 V for the DAC alone (+5V3_DAC); the 12 V monitor |
| 4 Set-points and gates | DAC80504; the 74LVC08 gating (SAFE = SCAN_ACTIVE and WDOG_OK; each EN and CLAMP AND SAFE; HTR_GATE = HTR_PWM and HTR_OK); 74LVC1G123 watchdog; current-monitor dividers to the ADC |
| 5 Thermostat | ADS1220; holder and room NTC dividers; LM393 window; heater FET; 4-wire fan; J_GRAD_OUT (the probe's J_GRAD, straight through) |
| 6 AD3 header | DIO8 to GRAD_TRIG, DIO9 to SCAN_ACTIVE (100 R, 10 k pull-downs); FAULT to DIO11 through a 74LVC1G125 on the AD3's 3.3 V |
| 7 Test points | each controller-to-driver line on a pad |

Until the RF sheets and the drivers are drawn:
* the AD3 header's RF, T/R and -5 V pins, and J_GRAD_OUT's gradient pairs, are no-connects;
* the controller-to-driver lines end on their test points, which stay for bring-up.

The controller's rails are rail symbols in v1's NMR namespace.  This project's "NMR" library is
`kicad/libraries/NMR_v2_AFE.kicad_sym`: v1's symbols plus these rails, written by v1's own writer.
v1's own library is not changed.

**GPIO map.**
* GP0-2: the DAC (SDI, SCLK, CS).
* GP3: VBUS_DET.
* GP4-12: EN, CLAMP and DIR for Gz, Gx, Gy.  With the continuous-time loop (section 5) the three DIR
  pins are free; one of them clocks the drivers' triangle at f0 / 41.5.  The schematic is not yet
  changed.
* GP13: GRAD_TRIG.  GP14: SCAN_ACTIVE.  GP15: WDOG_KICK.
* GP16-19: SPI0 to the ADS1220 (RX, CS, SCK, TX).  GP20: its DRDY.
* GP21: HTR_PWM.  GP22: FAN_PWM.  GP23: FAN_TACH.  GP24: FAULT.  GP25: HTR_OK read back.
* GP26-28 (ADC0-2): the three current monitors.  GP29 (ADC3): the 12 V monitor.

**Checked against the vendors' documents (2026-11-02).**  Sources: the RP2350 datasheet, Hardware
design with RP2350, the Pico 2 datasheet, and TI SBAS871C (DAC80504).
* RP2354A:
  * identical to the RP2350A in pinout and package.  The six QSPI pads reach the in-package flash
    and the package pins both, so the pins stay unconnected.  BOOTSEL still works by pulling
    QSPI_SS low.  QSPI_IOVDD must be 3.3 V, as drawn (RP2350 datasheet 14.3, 14.9).
  * every supply and system pin number on sheet 2 agrees with the QFN-60 pinout.
  * the core regulator is 4.7 uF on VREG_VIN and on its output, 33 R / 4.7 uF on VREG_AVDD, and
    3.3 uH (Hardware design with RP2350, 2.1).  The inductor is now the named part,
    Abracon AOTA-B201610S3R3-101-T.  It is polarity-dotted, and the guide finds a reversed winding
    upsets the regulator, so the layout must copy the Pico 2's orientation.
  * the crystal circuit is the ABM8-272-T3 with 15 pF loads and 1 k in series.  The guide
    recommends that crystal only; any other needs testing over temperature (section 4.1).
* DAC80504 (SBAS871C):
  * pin numbers 1-16 agree.
  * GAIN to VIO is gain 2; RSTSEL low resets to zero scale; REFDIV low leaves 2.5 V undivided.
  * LDAC may be tied low.  With the SYNC register at reset every channel is asynchronous and updates
    on its own CS rising edge.
  * the REF capacitor is 150 nF, the stated minimum.
  * settling is 5 us; the headroom finding is in section 4.
  * the thermal pad goes to ground.

**Every IC's pins against its datasheet (2026-11-02).**  Each pin of each IC was compared with the
netlist.  The netlist lists each pin's number, its name in the symbol and its net.  Agree:
* ADS1220 (SBAS501D, TSSOP-16): all 16.  AIN2 and AIN3 are left floating, as its unused-input
  section asks; CLK goes to ground for the internal oscillator.
* 74LVC08 (SCAS283W, SOIC-14), 74LVC1G125 (SCES223U, SOT-23-5), 74LVC1G123 (SCES586E, VSSOP-8),
  LM393 (SLCS005AH, SOIC-8).
* AP2112K (SOT-23-5: IN, GND, EN, NC, OUT), MCP1700 (SOT-23: GND, OUT, IN), MIC5205YM5 (IN, GND,
  EN, ADJ, OUT; EN may be tied to IN).
* AO3400A and AO3407A (SOT-23: gate, source, drain).
* ABM8-272-T3 (crystal on 1 and 3, ground on 2 and 4).

Corrected by the check:
* **MIC5205 divider, swapped.**  The two resistors were drawn the way round of a regulator whose
  reference is to ground.  That would have made 1.62 V, not 5.29 V.  It is now 10.2 k from OUT
  to ADJ and 33.2 k from ADJ to ground (section 4), with the output capacitor and the ADJ capacitor
  its datasheet asks for.
* **LM393 open-NTC threshold.**  3.0 V was above the input range; it is now 2.41 V (section 7).
* **74LVC1G123 timing confirmed.**  TI's table gives 1.0-1.1 ms for 10 k and 0.1 uF, so 100 k and
  100 nF time out in 10-11 ms.  The datasheet's curves run to 200 k.

**Still to confirm:**
* L78M05 (DPAK: 1 in, 2 and the tab ground, 3 out).  KiCad's symbol and footprint agree with that,
  but ST's server timed out, so it is not checked against ST's own drawing.
* The holder NTC's B value (CONFIRM in the schematic): the 45 C threshold assumes B 3435.  This
  is a part to choose, since the probe's NTC is not yet a named part.
* Each driver's current-sense scale: settled by the bipolar design, 0.5 V/A about GRAD_ZERO
  (section 6), so the 10 k / 20 k dividers stay.  DAC channel D becomes GRAD_ZERO on the driver
  sheets.
* The connectors (USB-C, Micro-Fit, headers) were not part of this check.
