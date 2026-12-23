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
| **AD3** | W1 RF, CH1 receiver, the T/R SPI frames (DIO0-2), TR_GATE (DIO10), and the sequence's timing: a trigger edge per gradient segment and a SCAN_ACTIVE level; W2 the drivers' PWM carrier, phase-locked to W1 (section 5) |
| **Controller** (new) | three gradient set-points and their gates; the three gradient currents monitored; the thermostat (sensor, heater, fan, loop with feedforward); the host link for tables and telemetry |
| **Voltage-mode drivers** (x3) | each channel's v1 `EPC2152` bridge as a filtered, voltage-regulated source (section 5); the coil's resistance makes the current, and an `AD8410A` on a shunt monitors it.  The controller sets the voltage; calibration learns the rest |

The fast loop stays analog: each driver's voltage loop, at 80 kHz (section 5).  The controller
supplies its command and its enable, as W2 and DIO8/9 did in v1.

## 3. The controller: RP2350, dual core

Dual-core as suggested (2026-11-02): one core plays the gradients, the other runs the thermostat and
the USB link.  A table upload, a USB transfer or a thermostat calculation then never delays a
gradient segment, by construction rather than by careful interrupt priorities.

* **Core 1: the gradient engine.**  It expands each segment into DAC frames, scaling stored shapes by
  the segment's amplitudes, into a double buffer that DMA feeds to a PIO state machine.  The PIO
  writes the frames to the DAC and drives each channel's EN and IDLE_CLAMP lines in the same
  instruction stream (the voltage-mode driver has no DIR line, section 5).  So the frames and the gates are cycle-exact against each other.  The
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
  * 16 bits instead of 12, and a 0-5 V output about mid-scale for a bipolar command (section 4).
* **On the board: the RP2354A** (decided 2026-11-02).  It is the RP2350A with 2 MB of flash in the
  package, so no external flash.  It sits on the AFE v2 with the Pico 2's support circuit (12 MHz
  crystal, BOOTSEL button, SWD header, USB-C), and JLCPCB assembles it with the rest.  The other
  option was a Pico 2 module soldered by its castellations; it was not chosen.  JLCPCB stock is still
  to check.

## 4. The set-point DAC

TI's `DAC80504`: four 16-bit channels, a 2.5 V internal reference and SPI.  It is the 4-channel part
of the `DAC80508` family, and KiCad carries it.  Three channels are the gradient set-points; the
fourth is GRAD_ZERO, the drivers' zero at mid-scale (section 5, "The driver"; on a test point
until the driver sheets are drawn).  Its LDAC is tied low, so each channel updates at the end of its
own frame.  The three channels then change 0.48 us apart.  That skew is far below the 37 us ramp, so
the simultaneous update the first draft wanted is not needed.

* **Scale.**  2.5 V reference with gain 2: 0-5 V out.  Each channel's output is the driver's
  voltage command about GRAD_ZERO: 0-5 V sets -11 to +11 V across the coil (section 5).  One step
  is 336 uV, 151 uA in Gx's 2.2 ohm.
* **Headroom: the DAC has its own 5.3 V supply (found and decided 2026-11-02, SBAS871C).**  The
  output reaches at most VDD less 4 mV unloaded (0.15 V at 5 mA).  Full scale is 2 x 2.5 V = 5.0 V.
  On +5V_CTL (an L78M05, 5 V +-4 %) a 4.8 V rail would clip the codes above about 4.79 V, so the
  highest command would have been 4 % short of full scale.  The DAC's VDD is therefore +5V3_DAC: a
  MIC5205 adjustable LDO from +12V_CTL.  Its 1.242 V reference sits between OUT and ADJ, so
  10.2 k goes from OUT to ADJ and 33.2 k from ADJ to ground: 1.242 V x (1 + 33.2 k / 10.2 k) =
  5.29 V (DS20005785A, 4.8).  With the reference's 2 % over temperature and 1 % resistors it stays
  between about 5.10 V and 5.47 V.  That is above full scale plus the few mV of headroom its
  sub-mA loads need, and below the DAC's 5.5 V.  470 pF on ADJ quiets the reference,
  which sets a 2.2 uF minimum on the output.  The datasheet asks for about 5 R of ESR or less, but
  warns that ultra-low ESR can oscillate.  So the output capacitor is a 4.7 uF tantalum placed at
  the DAC, and the DAC keeps only its 100 nF ceramic.  (The alternative, a firmware ceiling at
  95 %, would have cost 4 % of the full scale on every board.)
* **Power-up.**  The outputs hold zero scale (RSTSEL low) and the interface accepts frames 250 us
  after VDD is valid.
* **Rate.**  A 24-bit frame at 50 MHz takes 0.48 us.  The three frames update all three channels
  about every 1.5 us.  The DAC settles in 5 us typical, quarter to three-quarter scale, and slews
  at 1.8 V/us (SBAS871C, at 5.5 V, gain 2): inside the voltage loop's 80 kHz and the coils'
  2-4 us L/R, so the command leads the coil.
* **Pre-emphasis.**  The host computes each gradient's correction: the eddy currents
  (`Gradient_Set_3D.md` section 6) and the self-heating within a pulse, both learnt at
  calibration (section 5).  It bakes the correction into the stored voltage shapes.  The
  controller only scales and plays them.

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
* **The driver: a voltage source (adopted 2026-11-02, `simulate_voltage_gradient_driver.py`,
  `results/voltage_gradient_driver.json`).**  The v2 coils' L/R is 2.2-4.1 us (2.0-2.3 ohm,
  4.9-9.2 uH), so beyond a few microseconds each coil is a resistor and I = V / R.  v1's bang-bang
  loop existed for the opposite case, a low-loss coil whose long L/R the loop had to force through
  its rise times.  So each channel's bridge is now a filtered, voltage-regulated source:
  * **Bridge:** v1's two EPC2152s, unipolar PWM, both legs switching about 50 % duty, so the
    EPC2152's 15 ns minimum pulse makes no dead zone near zero output.  Both legs switch every
    cycle, so each recharges its own bootstrap; none is held high.
  * **Carrier: the AD3's W2 (adopted 2026-11-02).**  A +-1 V triangle at f_sw = f0 / 10.5 =
    1.571 MHz, buffered once on GND_AD3 to the three drivers' six PWM comparators.
    * **Locked to the RF.**  W1, W2 and the receiver's sampling share the AD3's clock, so f_sw
      is exactly f0 / 10.5.  Every switching line sits at f0 +- (k + 1/2) f_sw, 786 kHz from f0 at
      the nearest, outside the whole +-0.5 MHz echo band, and stays there as f0 moves (22 kHz/K):
      the host sets W2 from the same f0 it gives W1.
    * **Coherent.**  The spurs repeat identically every scan, so the receiver's phase cycling can
      cancel them, as it cancels W1's AM leak and the offset.  A local crystal would drift
      against the AD3 by up to 50 ppm and repeat nothing.
    * **Clear of f0 itself.**  f0 is a half-integer multiple of f_sw, so none of the triangle's
      own odd harmonics lands on it either (9 and 11 f_sw are 14.1 and 17.3 MHz).
    * **An exact gain.**  W2's amplitude is set to +-10 mV +- 0.5 %, so the modulator's gain
      VIN / V_tri is known.  Scaled with the measured 12 V, it stops tracking the supply.
    * **Within the AD3's reach** (Digilent's AD3 specifications, saved in docs/): +-5 V,
      14 bits, 125 MS/s (80 samples per period), 9 MHz at -3 dB through the flywire cable,
      30 mA, 400 V/us.  The 9 MHz bandwidth rounds the triangle's tips: estimated at about
      0.1-0.2 V of the +-1 V, so only commands above about 10.5 V see it, and the voltage loop
      corrects them.  Not simulated.
    * **Its cost:** see the carrier guard (safe state, below) and W2's timer role (section 9).
      It also rules out option T2 of `Low_IF_Translator_Scope.md`, which wanted W1 and W2 as an
      I/Q pair and was already the costliest.
  * **Filter:** per leg 4.7 uH in series and 86 nF to ground at each coil terminal (250 kHz), with
    an R-C damper on each terminal (7.4 ohm + 345 nF).  It damps the common mode, which the coil
    cannot, and keeps an open coil safe.  The 100 uH ballast is gone.  As drawn, and as simulated
    with its parts: Coilcraft XAL6060-472ME, 100 nF C0G (232 kHz), and 6.8 ohm + 470 nF.
  * **Voltage loop:** an integrator (184 uS into 1 nF) on the filtered differential voltage,
    +-11 V full scale onto +-2.5 V about GRAD_ZERO, crossing over at 80 kHz; clamped, and reset
    while EN is low.  It makes the source independent of VIN, the filter's DCR and the FETs.
  * **One shunt after the filter,** 25 mOhm with its AD8410A: the monitor (section 6) and the
    overcurrent trip.  Its common mode is the filtered terminal voltage (0.3 V of smooth ripple), so
    the AD8410A's 1 us deglitch never fires and one shunt serves both polarities.
  * **Gate network:** per leg HSIN = EN.PWM and LSIN = (EN + CLAMP).~HSIN: 74LVC08, 74LVC2G04,
    74LVC1G32, v1's own part set.  The script checks all 16 input states; no state commands both
    FETs of a leg on.  EN low is v1's two safe states.  DIR is gone.
  * **What the host does:** each segment's command is V(t) = R^ I(t) + L^ dI/dt, from the
    calibrated R and L.  Calibration also learns what repeats: the eddy currents and the
    self-heating within a pulse.  It measures the current (the shunt and ADC) on a calibration
    scan and corrects the command, V <- V + Q[R^ e + L^ de/dt], with e against the target's corners
    rounded by Q, a zero-phase low-pass (3 us).  Slow temperature drift is corrected per scan from the
    same monitor.  Without Q each pass sharpened what the loop cannot follow and the overshoot grew.

  **Simulated** (LTspice, EPC's EPC2152 model; Gx T4 2.16 ohm, 9.2 uH; a -1.92 A prephaser, 40 us
  through zero, a +1.92 A readout of 276 us starting 60 us after the ramp):

  | case | readout mean | slope | ramp end: overshoot, to 5 mA | image error |
  |---|---|---|---|---|
  | nominal, calibrated command | -0.045 % | 0.18 mA/ms | 65 mA, 19 us | -88 dB |
  | coil R +20 % and heating 0.4 %/ms, uncorrected | -16.7 % | -6.6 mA/ms | (low by 320 mA) | -84 dB |
  | the same, one learning pass | -0.10 % | -0.97 mA/ms | 43 mA, 22 us | -85 dB |
  | the same, two passes | -0.0013 % | 0.06 mA/ms | 30 mA, 28 us | -84 dB |

  * The coil's ripple is 0.53 mA peak-to-peak; the terminals' common mode carries 0.3 V of smooth
    ripple, against 12 V edges before the filter.
  * Switching is 1.572 MHz measured; both bootstraps stay at 11.8 V.
  * A 0.1 A step rises 10-90 % in 4.5 us with 7 % overshoot.
  * The heating rate is Gz's 1 K/ms (the gradient doc), on Gx's readout as a worst case.  Gx at
    1.92 A heats at about 0.4 K/ms if its traces are the same width.
  * Not monotonic from a good start: one pass on the already calibrated nominal coil left a
    -0.82 mA/ms slope (-77 dB).  The rule is to learn from the uncorrected command and to stop
    when the plateau error stops falling.
  * Not modelled here: the eddy currents (learnt the same way, but not in this plant), the real
    comparators' and amplifiers' delays, and the filter parts' own losses.  The next bullet
    adds all of these except the eddy currents.
* **Simulated with its actual parts (2026-11-02, `simulate_driver_components.py`,
  `results/driver_components.json`).**
  * The models: EPC's EPC2152; LT1715 comparators (VCC 5 V, VEE 0, outputs at 3.3 V); ADA4807-4
    amplifiers for the integrator, the coil-voltage difference amplifier, the u-inverter and the W2
    buffer; the AD8410A; Coilcraft XAL6060-472ME (datasheet 02/25/26: 4.7 uH +-20 %, 14.4 mOhm max,
    21 MHz SRF, 10.5 A Isat); W2 through the AD3's 9 MHz.
  * The pieces as drawn: a differential integrator (5.49 k, 1 nF on each input; u = GRAD_ZERO +
    integral(command - sense) / RC), so the command does not feed through to u.  A difference
    amplifier at 10 k / 44.2 k, with FA on its non-inverting side.  An inverter making
    2 GRAD_ZERO - u.  Inverting u, not the carrier, keeps the two comparators on one carrier with
    no phase error between them.
  * Gx readout, calibrated: mean -0.042 %, settled to 5 mA 18 us after the ramp, 0.73 mA of ripple,
    image error -75 dB (the ideal blocks gave -0.045 %, 19 us, 0.53 mA, -88 dB).  With R 20 % high
    and heating at 0.4 %/ms: -16.7 % uncorrected, +0.0009 % after two learning passes, -73 dB.
  * The analog chain: u stays 2.0-3.0 V, inside the LT1715's input range (to 3.8 V).  The coil
    voltage is within 0.15-0.34 mV of its command.  The monitor reads 0.496 V/A, and the readout
    current agrees with the coil's to within 1 mA.
  * Found by the first run: the difference amplifier's inputs were swapped.  That is positive
    feedback; the loop went to the rail and the coil to -5.3 A.  FA must go to the non-inverting
    side.
  * Still behavioural: the 74LVC gates (3 ns each), the integrator's reset switch, the DAC.
* **Earlier drivers, kept for the record.**
  * A bipolar hysteretic loop (`simulate_bipolar_gradient_driver.py`).  Its frequency is set by
    the coil, f = (VIN - I R) I R / (VIN L dI): about 890 kHz on Gz, wandering with current and
    supply, and its 32 mA ripple runs through v2's readouts.
  * An average-current loop with fixed PWM (`simulate_pwm_gradient_driver.py`).  Its speed did not
    depend on the current (4.8-6.7 us at every level from -3 to +3 A).  But cancelling the plant's
    R / L pole with the PI's zero is exact only on the nominal coil: 20 % of R raised the readout
    drift from 1.5 to 14.3 mA (`--robust`).  However the zero is placed, an error in R moves the
    residual by dR / (w_c L).
  * What carried over: the AD8410A's 1 us deglitch, so the shunt sits where its common mode is
    smooth (now after the filter); the bootstrap's 9 mA drain, so no high side is held on; and
    GRAD_ZERO as the drivers' zero.
* **Carrier guard.**  If W2 stalls or is misconfigured while SCAN_ACTIVE is high, the PWM
  comparators freeze with one leg on.  The full supply is then across the coil, heading for
  VIN / R (5.3 A on Gx), and only the 4.49 A trip would stop it.  So a retriggerable one-shot on
  the squared carrier, like the 74LVC1G123 watchdog, gives CARRIER_OK, and SAFE becomes
  SCAN_ACTIVE AND WDOG_OK AND CARRIER_OK.  A closed AD3 already pulls SCAN_ACTIVE low.  As drawn
  (sheet 9): an LT1715 squares TRI against 3.0 V, GRAD_ZERO + 0.5 V, so the edges come only from a
  carrier with at least half its amplitude.  They retrigger the one-shot; CARRIER_OK falls about
  3 us (5 periods) after the last one.
* **Safe state and limits.**  EN low, from SAFE or the overcurrent trip, turns every FET off.  The
  current then discharges through the FETs' reverse conduction into the supply (12 us from 2 A in
  the earlier runs) and through the filter's dampers.  The 4.49 A cap that v1's divider gave moves
  to the trip: a window comparator on the AD8410A at +-4.49 A.  The compiler refuses a command above
  the 11 V full scale; Gz's 3.1 A needs 6.8 V.  As drawn: each driver's LM393 compares IMON / 2
  (1.25 V + 0.25 V/A, inside its input range on a 4.8 V rail) with VT_HI 2.375 V and VT_LO
  0.126 V (+4.50 A and -4.49 A; one 0.1 % divider from +3V3_A).  The six open-collector outputs
  share GRAD_TRIP_RAW.  The trip is latched, TRIP_OK = RAW AND (TRIP_OK OR NOT SCAN_ACTIVE): a trip
  holds every bridge off until the scan ends.  Outside a scan TRIP_OK follows RAW, so a DAC that
  has not yet set GRAD_ZERO (0 V at power-on) reads as a trip and nothing can be enabled.
* **What the AD3 then gives up and gets back.**  DIO8/9 change from GRAD_EN/IDLE_CLAMP to
  GRAD_TRIG/SCAN_ACTIVE.  W2 stops being a set-point and becomes the drivers' carrier, so the
  split sequences' timer moves to DigitalOut (section 9).  DIO3-6 and DIO11 are no longer needed
  for the thermostat.

## 6. Current monitor

Each channel's `AD8410A`, on the shunt after the filter, goes to the RP2350's ADC and to the
overcurrent trip.  It is GRAD_ZERO + 0.5 V/A, 0.26-4.75 V over +-4.49 A, and the 10 k / 20 k divider makes that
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
| EN, CLAMP, x3 | controller -> each driver | the bridge gates, as DIO8/9 were |
| SET, x3 | DAC -> each driver's voltage loop | the voltage command, 0-5 V for -11 to +11 V across the coil |
| GRAD_ZERO | DAC -> buffer -> every driver | mid-scale, 2.5 V: the zero of the voltage sense and of the AD8410A |
| TRI (W2) | AD3 W2 -> buffer -> every driver | the +-1 V PWM triangle at f0 / 10.5, phase-locked to W1; its presence gates SAFE |
| GRAD_TRIP_OK, CARRIER_OK, GRAD_SAFE | each driver -> controller | read back on the three former DIR pins |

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
  SCAN_ACTIVE AND a watchdog the controller must keep toggling AND the carrier's presence are all
  true.  A hung controller, a closed AD3 or a stopped W2 leaves the bridges in their safe state.  The 4.49 A cap is each driver's
  overcurrent trip (section 5), latched until the scan ends.
* **Gradient power.**  One 12 V supply for the three bridges (sheet 8), through a fuse and v1's
  reverse-polarity P-FET, which conducts both ways once on.  It must stay within 11-13 V: the
  EPC2152's VDD (14 V absolute maximum) is tied to +12V_GRAD, as on v1.  VIN alone could take 60 V,
  so a later revision could give VDD its own regulator.
* **Power LEDs (2026-12-23).**  A green LED through 10 k (about 0.9 mA) on each supply that comes in:
  +12V_AFE beside the RF battery's terminal and -12V_AFE below its -12 V end, +12V_GRAD and +12V_CTL
  beside their terminals.  Each is
  fed after its fuse and reverse-polarity FET, so a blown fuse or a reversed supply leaves it dark.  The
  part and its polarity are v1's (docs/Minimal_RF_Frontend_Analysis.md section 12.10).

## 9. What changes in the software

* **WP7 (`nmr_ad3`).**  The gradient program compiles to the controller's shapes and segment list.
  DigitalOut carries GRAD_TRIG edges, advanced by the calibrated latency, and SCAN_ACTIVE.  The
  validator keeps its checks: current, duty, eddy settling, and b reported.  The scan fails when the
  controller's segment count is wrong.
* **W2 is the drivers' carrier** (to do).  The session configures it once at open, a triangle at
  f0 / 10.5 from the same f0 as W1, and leaves it running; nothing reconfigures W2 per segment.
  Each scan checks it is running before it raises SCAN_ACTIVE.  This is a v2 device-layer change:
  today every scan ends in `AD3.safe_state()`, which puts W1 and W2 to 0 V as v1's must, and would
  stop the carrier.
* **The split sequences' timer moved to DigitalOut, in v2 only (done 2026-11-02).**  IR, SR and
  T2-store (`nmr_ad3/prep.py`) timed their gap with W2's wait.  `Preparation(timer="digital")`
  (`prep.V2_TIMER`; `run_t1` and `run_t2t2` take `timer=`) uses PGSTE's timer instead, which the S9
  bench proved: a DigitalOut run holding the T/R lines in TX through the preparation, and DigitalIn's
  detector firing W1 and the record 0.13 us after its marker (`Preparation_Acquisition_Sequences.md`
  section 12).  The preparation never touches W2.  The default stays `timer="w2"`, v1's path as
  bench-tested.
  * Checks: `tests/test_prep_v2.py` covers the same pulses and cycle as v1's, tau to a tick, the
    T/R lines held in TX, W2 untouched (checked to fail on v1's timer), and T1 end to end on the
    mock.  v1's filed checks, run unmodified from `design_store`, pass against the new package
    (94 passed, 2 skipped).
  * The record: `nmr_v1/firmware` stays bound to its bench-tested views and is no longer re-filed.
    `nmr_v2/firmware` is the re-spin `firmware_r2` / `checks_r2`, and `tests/test_designdb.py`
    asserts it differs from v1's only in `prep.py` and the new test.
  * Not done: a v2 acquisition's gradient lobes.  They come from the controller, which the host does
    not drive yet, so `compile_prep` refuses them with that reason.
* **The thermostat moves out of the host.**  The host only sets, trims and logs it, over the
  controller's USB.
* **A new firmware** for the RP2350, in this repository (C, Pico SDK): the segment player (core 1 and
  PIO), the thermostat and USB (core 0), and a host-side mock as for the AD3 (WP9).

## 10. Open

* the values still to confirm (section 11);
* JLCPCB stock of every new part;
* for the driver sheets (section 5; drawn, section 11):
  * the EPC2152 at 1.571 MHz: its switching and bootstrap losses against the datasheet;
  * W2's triangle on the bench: its tips' rounding at 1.571 MHz through the cable, and its
    harmonics at the receiver;
  * the gradient supply: one supply is drawn for the three channels; its fuse and bulk capacitor
    are CONFIRM values;
  * J_GRAD_OUT's Micro-Fit pins carry up to 4.49 A each: check the rating for ten loaded circuits;
* the USB isolator's footprint (fitted only if the receiver needs it).
* the AFE's routing (section 13).

## 11. The schematic so far (`kicad/NMR_v2_AFE`)

`afe_v2_schematic.py`, built by `generate_kicad_v2.py afe`: 461 symbols on 18 sheets, ERC 0 errors
0 warnings, the netlist as placed, and no sheet-layout findings.  Every pin number is read from
KiCad's own library symbol for the part (`KI_SYM`), not typed in, except the LT1715's: KiCad has no
LT1715, so its ten pins are typed from ADI's 1715fa.

| Sheet | Contents |
|---|---|
| 2 RP2354A | supplies with decoupling; core regulator (L_CORE); 12 MHz crystal; USB-C device (27 R, 5.1 k CC, VBUS sensed); BOOTSEL; SWD |
| 3 Supplies | 12 V in, fuse, reverse P-FET, +12V_CTL; L78M05, AP2112K, MCP1700; MIC5205 at 5.29 V for the DAC alone (+5V3_DAC); the 12 V monitor; power LED |
| 4 Set-points and gates | DAC80504 (OUT0-2 the commands, OUT3 GRAD_ZERO_DAC); the 74LVC08 gating (SAFE_SW = SCAN_ACTIVE and WDOG_OK; each EN and CLAMP AND GRAD_SAFE; HTR_GATE = HTR_PWM and HTR_OK); 74LVC1G123 watchdog; current-monitor dividers to the ADC |
| 5 Thermostat | ADS1220; holder and room NTC dividers; LM393 window; heater FET; 4-wire fan; J_GRAD_OUT (the probe's J_GRAD, straight through: 1/6 Gz, 2/7 Gx, 3/8 Gy, 4/9 heater, 5/10 NTC) |
| 6 AD3 header | DIO8 to GRAD_TRIG, DIO9 to SCAN_ACTIVE (100 R, 10 k pull-downs); FAULT to DIO11 through a 74LVC1G125 on the AD3's 3.3 V; DIO0-2 and DIO10 (header 15, 13, 11, 12) to the ISO7740, V- (24) to sheet 19, as v1; v1's four M3 standoffs |
| 7 Test points | per channel SET, EN, CLAMP, IMON, VS, U; GRAD_ZERO, TRI, CARRIER_OK, GRAD_TRIP_OK, GRAD_SAFE |
| 8 Gradient supply | J_GRAD_PWR; 10 A slow-blow fuse; AO4407A reverse protection (v1's, 470 k / 470 k gate); 470 uF bulk and 2 x 22 uF; power LED |
| 9 Carrier and safety | W2 on SMA, 49.9 R, 1 uF onto GRAD_ZERO through 10 k; ADA4807-4: TRI's buffer (24.9 R out) and GRAD_ZERO's (10 R into 10 uF); the carrier guard (LT1715 at 3.0 V, 74LVC1G123); the trip thresholds; the trip latch and GRAD_SAFE (74LVC2G04, 74LVC1G32, 74LVC08) |
| 10, 12, 14 G{z,x,y} power stage | two EPC2152 (4.7 uF bootstrap, 1 uF VDD, 100 nF + 2 x 22 uF VIN each); per leg XAL6060-472ME, 100 nF C0G 1206, 6.8 R + 470 nF; 25 mOhm 2512 shunt after leg A's filter; AD8410A (REF1, REF2 on GRAD_ZERO); LM393 trip window on IMON / 2 |
| 11, 13, 15 G{z,x,y} loop and gates | ADA4807-4: difference amplifier (44.2 k / 10 k 0.1 %, 4.7 pF), differential integrator (5.49 k, 1 nF C0G each side), u-inverter (10 k / 10 k); two TS5A3166 resetting both integrator capacitors while EN is low; LT1715 (U and 2 GRAD_ZERO - U against TRI); 74LVC08, 74LVC2G04 x 2, 74LVC1G32 (the gate network); fourth amplifier a follower at ground |

| 16 RF transmitter | v1's sheet 2: PWB2010-1L, THS3092 BTL at 8.50 per side, 4.99 R, crossed BAS16J, SMAs to the probe |
| 17 RF receiver | v1's sheet 3, retuned to 16.50 MHz (section 12): GALI-74+, the A2 LC band-pass (1515SQ-47N, 1.8 nF / 220 pF / 1.5 nF), two AD8045 MFB stages (36 pF), PWB1040L, 402 R |
| 18 AFE battery and isolator | v1's sheet 4: +-12 V battery, fuses, reverse FETs, a power LED on each rail; LT3042 +10 V and +5V_AFE; ISO7740; J_PROBE_CTRL (the v2 probe's J_AFE_CTRL, the same eight pins) |
| 19 AD3 analog interface | v1's sheet 7: W1 terminated into a THS3092 x2.5 on the AD3's +-5 V; the CH1 line driver (AD8045, 49.9 R back-termination) |

The test points stay for bring-up.

The controller's rails are rail symbols in v1's NMR namespace.  This project's "NMR" library is
`kicad/libraries/NMR_v2_AFE.kicad_sym`: v1's symbols plus these rails, written by v1's own writer.
v1's own library is not changed.

**GPIO map.**
* GP0-2: the DAC (SDI, SCLK, CS).
* GP3: VBUS_DET.
* GP4-12: EN and CLAMP for Gz (GP4, 5), Gx (GP7, 8) and Gy (GP10, 11).  The former DIR pins read
  back the hardware's safety state: GP6 GRAD_TRIP_OK (the latched trip), GP9 CARRIER_OK, GP12
  GRAD_SAFE.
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

The gradient sheets, against the same netlist (2026-11-02).  All agree:
* ADA4807-4 (ADI Rev B, TSSOP-14).  KiCad's ADA4807-4ARUZ has the same numbers.  Amplifier A is the
  difference amplifier, with FA on +IN1 (section 5's finding); B is the integrator; C is the
  inverter; D is a follower at ground.  On sheet 9: TRI's buffer, GRAD_ZERO's buffer and two spares.
* LT1715 (1715fa, MSOP-10): +INA U and +INB 2 GRAD_ZERO - U, both -IN on TRI; VEE and GND at
  ground; VCC +5V_CTL and +VS +3V3_CTL.  The guard's second channel is tied off with its output open.
* EPC2152 (Rev 2; v1's symbol): VDD, VIN on +12V_GRAD; HSIN and LSIN take 3.3 V or 5 V CMOS (VIH
  2.4 V), so the gates run at 3.3 V.
* AD8410A (Rev D; v1's symbol): +IN on FA, -IN on the coil side, VREF1 and VREF2 on GRAD_ZERO.
* SN74LVC2G04 (SCES195N, SOT-23-6: 1 1A, 2 GND, 3 2A, 4 2Y, 5 VCC, 6 1Y; v1's symbol),
  SN74LVC1G32 (SCES219W, SOT-23-5: 1 A, 2 B, 3 GND, 4 Y, 5 VCC; KiCad's numbers),
  TS5A3166 (SCDS186E, SOT-23-5: 1 NO, 2 COM, 3 GND, 4 IN, 5 V+; v1's symbol).  The TS5A3166 on 5 V
  wants VIH 2.4 V, which the 3.3 V inverter gives; its 1 pC typical charge injection is 1 mV on the
  1 nF capacitors, inside the loop.
* The gate network is `GATES` of `simulate_voltage_gradient_driver.py`, gate for gate.
* LM393: 1IN+ VT_HI and 1IN- IMON_H, so output 1 pulls low above VT_HI; 2IN+ IMON_H and 2IN-
  VT_LO, so output 2 pulls low below VT_LO.
* 74LVC1G123: ~A to ground and B on CAR_SQ, so each rising edge retriggers it; ~CLR high.
* AO4407A: source to +12V_GRAD, drain to the fuse, as v1's.
* Coilcraft XAL6060-472ME (Doc 887-1): the footprint is KiCad's L_Coilcraft_XAL6060-XXX.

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
* The carrier guard's one-shot, 4.99 k and 680 pF for about 3 us (CONFIRM).  It is sized by
  tw = R C, which SCES586E's 10 k / 0.1 uF row confirms; at this small capacitance the datasheet's
  curve should be read.  Anything from about 1 us (above the 0.64 us period) to 10 us works.
* The gradient supply's 10 A slow-blow fuse (Littelfuse 0454010.MR) and 470 uF 25 V low-ESR bulk
  capacitor (both CONFIRM): ratings to choose with the supply.
* The XAL6060's footprint against Coilcraft's land pattern (only the drawing was read).
* TRI's 3.5 V top is 0.1 V inside the LT1715's input range (VCC - 1.2 V) at the L78M05's 4.8 V
  minimum.  This is enough, but tight if W2's amplitude is raised.
* The connectors (USB-C, Micro-Fit, headers) were not part of this check.

## 12. The RF: v1's, the receiver retuned to 16.50 MHz

The transmitter, the receiver, the AFE's battery and isolator, and the AD3 analog interface are v1's
sheets 2, 3, 4 and 7, part for part (sheets 16-19).  The v2 probe keeps v1's interface: two TX SMAs,
the RX SMA and the eight-pin control IDC.  The AD3 keeps W1, CH1, the T/R SPI (DIO0-2) and TR_GATE
(DIO10) on v1's header pins.

One thing could not be carried over: the receiver's band-pass.  v1's A2 (`simulate_rx_a2.py`) was
designed for the rev-3 magnet's 18.29 MHz, and the v2 probe is tuned to the eight-bar ring's
16.50 MHz.  `simulate_rx_v2_retune.py` runs A2's own LTspice netlist and scoring at 16.50 MHz
(`results/rx_v2_retune.json`).  The magnet band is v1's relative bar tolerance, 15.97-17.01 MHz, an
assumption until the ring's own tolerance is modelled.

| receiver | gain at f0 | -3 dB band | ripple across the band | folding penalty |
|---|---|---|---|---|
| v1 at 18.29 MHz, as built (`results/rx_a2.json`) | 62.1 dB | 16.98-19.28 MHz | 0.44 dB | |
| v1's values at 16.50 MHz | 52.8 dB | 16.98-19.28 MHz | 14.3 dB | 3.5 dB |
| **retuned: 1.8 nF / 220 pF / 1.5 nF, MFB 36 pF** | **62.0 dB** | **15.67-17.58 MHz** | **0.42 dB** | **0.36 dB** |

* The retune keeps the 1515SQ-47N inductors and R1, R2, R3.  It scales the LC capacitors by
  (18.29 / 16.5)^2 and the MFB capacitors by 18.29 / 16.5, then takes the flattest E24
  neighbours from a grid of 54 (in the json).
* Monte Carlo, 40 runs (L, C +-2 %, R +-1 %): gain 61.2-62.4 dB, ripple median 0.79 and worst
  1.99 dB (v1's: 61.6-62.4 dB, worst 1.28 dB).  The inductor's Q bracket, 50 to 200, gives 61.2 to
  62.4 dB.
* Band-pass sampling: at 16.50 MHz the best decimation is N = 13 (9.62 MS/s, penalty 0.36 dB), not
  v1's N = 15.  At 8.33 MS/s, f0 would fold to 167 kHz from DC.  The software's choice of N moves
  with f0 (WP7).
* The transmitter is unchanged.  Its gain-8.50 stages were sized for W1's roll-off at 18.29 MHz,
  and W1 is a little stronger at 16.50 MHz, so the drive margin grows.


## 13. The layout (`afe_v2_layout.py`)

`generate_kicad_v2.py afe --afe-pcb` places all 461 parts on `kicad/NMR_v2_AFE/NMR_v2_AFE.kicad_pcb`
and routes them: every net routed, DRC 0 errors with every check on, 0 unconnected, schematic parity
0.  A build takes about 13 minutes.

* **Outline: 134 x 186 mm, six layers.**  The width is v1's, so the AD3 -> AFE -> probe line keeps
  its length and v1's socket position.  The height comes from the parts: their courtyards cover
  7,760 mm2, 31 % of the board.  On four layers (signals on F.Cu and B.Cu, the planes inside, as
  v1) the routing left 26 nets unrouted, nearly all of them the controller's.
* **The stack:** F.Cu; In1 ground; In2 and In3 signal; In4 the rails as islands (+3V3_CTL, +5V_CTL,
  +5V_AD3, +12V_GRAD; +12V_AFE, +10V_LT3042, +5V_AFE in the RF block); B.Cu.  The thin nets may take
  F.Cu, In2, In3 and B.Cu.  The gradient current and RF stay on the outer layers.  In the RF block,
  In2 and In3 are ground, not signal, so its signals keep v1's four-layer arrangement, and B.Cu is
  -12V_AFE, as on v1.
* **Domains:** as v1, GND_AFE (the RF block, top right) and GND_AD3 (the rest) split by a 2 mm
  moat that no copper crosses on any layer.  The three isolators span it: T_RX_ISO, T_TX_ISO and
  U_ISO, top to bottom.
* **The probe end mirrors the probe's rear window, read from its board file:** the RX, TX+ and TX-
  SMAs at y = 25.6, 34.1 and 42.6, the control IDC at 56.5 and the Micro-Fit at 72.5, each straight
  across the 15 mm gap.  The two headers are turned so that every pin lies where a straight cable
  puts it: the probe's header translated across the gap, which the probe's 180 degree turn makes a
  180 degree turn here.  Both mate with 0.000 mm of miss.  The first placement had the IDC at 0
  degrees, which would have reversed the ribbon.
* **RF block:** the probe puts RX above TX, the reverse of v1's AFE, so the receiver runs right to
  left along the top (LNA, the A2 LC pair, the two MFB stages, T_RX_ISO) and the transmitter
  below it (T_TX_ISO, THS3092, R_ISO, the diodes at the SMAs), each in v1's relative placement.
  The battery terminal is on the top edge; the +10 V LT3042 is by the receiver and the +5 V one by
  the IDC.
* **AD3 end:** v1's socket; W1 and CH1 on the top edge above it, W2 on the left edge below it; the
  W1 drive and the CH1 driver beside the isolators.  Below them is the controller column: the
  RP2354A with USB-C on the left edge, then the set-points, the thermostat and its supplies, with
  the 12 V terminal on the bottom edge.
* **Gradients:** the carrier guard and SAFE under the RF block, the heater switch under
  J_GRAD_OUT, then one row per channel (Gz, Gx, Gy).  Each row has its loop on the left and its
  power stage on the right, the EPC2152 legs flowing through the XAL6060s and the shunt toward the
  right edge.  The gradient supply and the test points are along the bottom.
* **How the parts are placed:** each block's ICs and connectors by hand (`anchors()`); every other
  part by `place_rest()`.  It takes next the unplaced part with the most signal pins on parts
  already down, and puts it at the nearest free spot to those pins inside its block.  A decoupler
  goes beside the least-served supply pin of its block's ICs.

**How it is routed** (`route_board`, on v1's router, `pcbgen.router`).  Each step takes its room
before the next one runs:

1. **Fan-outs:** every pin of the fine-pitch ICs (the RP2354A, the DAC, the ADC, the watchdog, the
   clock and carrier parts, the comparators and op-amps) goes to its own via before anything is
   routed (`fan_escape`).  Each net then starts outside the package on every layer.  Routed one net
   at a time without this, the RP2354A's nets ran round the package and boxed in the pins routed
   after them.
2. **The gradient current paths** at 1.2 mm (`route_power`).  The two pins of J_GRAD_OUT that a
   1.2 mm track cannot reach neck down to 0.6 mm at the header (GX_DRV_N, GY_DRV_N).
3. **Every rail pad to its plane:** the grounds on In1, the rails on their In4 islands, -12V_AFE on
   the RF block's B.Cu.  Then an **escape via** goes at each pad, inside a module, of a net that
   leaves that module (`escape_vias`), so the module's own routing cannot wall it in.  Then **the
   supply pads that stand off their rail's island** (the gradient rows' 3.3 V logic stands in the
   +5V_CTL island) are routed to the nearest pad of their rail.
4. **Module by module:** each block's own nets are routed inside its own box (`split_modules`,
   `Layout.route_all(window=...)`).  A search there is small and cannot wander into another
   block's room.  Every module routes completely.
5. **Between modules:** the nets that join blocks are routed first in a corridor 10 mm round each
   net's pads, then across the board for any that did not fit.
6. **The pours** are filled and checked for pieces cut off from their pour (`Layout.secure_pours`).
   A first round finds -12V_AFE cut along the RF block's bottom edge; the second round keeps B.Cu
   routing out of that strip and the pour joins up.  The vias that the routing did not use are
   then taken out.

Routed in one shot on four layers, the board took 112 minutes and left 26 nets.  Six layers and the
order above take about 6 minutes per round.  On the way there, these looked like a full board but
were not:
* **Half the RP2354A's pins got no fan-out via.**  Each stub was checked against the router's
  0.1 mm raster, with its neighbours' stubs already drawn.  Two 45 degree stubs 0.19 mm apart
  (rule 0.15) read about 0.07 mm closer, so every second pin of each side was skipped.  A part's
  fan is now checked against the board first, and against itself exactly.
* **A 0.5 mm-pitch pin read as blocked from end to end** (the watchdog's eight).  The raster's
  0.04 mm margin and the pads' half-cell offset take 0.09 mm off a 0.225 mm gap.  A stub's run
  over its own pad is not checked, since it adds no copper edge.
* **Pins walled in by their own modules:** a between-module net's pad inside a module, or a supply
  pad's route to its rail wrapped round a signal pin.  Hence the escape vias, placed before the
  supplies are joined.
* **Router fixes found on the way, in `pcbgen`** (v1's copper unchanged, compared track by track):
  the layer count is a parameter (`Layout(copper=6)`); `route_all` takes a window, a corridor
  margin and an expansion cap; and a path that changes layer at a via now checks that the wider
  track fits on the new layer (`Router.check_via_landing`, on for this board only).  Without that
  check, a 1.2 mm track came off a 1.0 mm via 0.33 mm from a pad that needed 0.35.

**Thermal reliefs (2026-12-23).**  Every pad now joins its copper pours through spokes (0.4 mm wide, 0.3 mm
gap), so the board can be soldered by hand, as on v1 (docs/Minimal_RF_Frontend_Analysis.md section 12.9).
Joined solidly, because they are reflowed and carry pulse current or heat: the six EPC2152 bridges, both
LT3042, the L78M05 and every IC's exposed pad.  DRC asks for two spokes per pour, but for a few parts one
is enough: J_PROBE_CTRL, as on v1, and the ground pads of J_SWD and the current monitors U_MONX, Y
and Z, which also reach the In1 plane, and of R_HGP, the heater gate's 100 k pull-down (0.1 mA).  The two parts of the -12 V LED moved in the same rebuild, because their neighbours'
printed names stood beside them.  The probe's main board has the same reliefs, all but its switch U1
joined solidly; no part of it moved, and it checks 0 errors / 0 warnings, 0 unconnected, parity 0.

**Longer transformer pads (2026-12-23).**  T_TX_ISO, T_RX_ISO and the probe board's T_RX take v1's lengthened
pads (docs/Minimal_RF_Frontend_Analysis.md section 12.11).  Nine small parts beside
them on the AFE shifted by up to 1.0 mm to make room; none did on the probe.  The new routing once
cut the probe header's -12V_AFE off from its pour on B.Cu, so a strip under its pin 2 is now kept clear.

Still to do or to settle:
* DRC's six warnings: four tracks end inside a via of their own net, off its centre (v1's escape stubs at the
  LDOs), and the IDC
  and the USB-C differ from their library copies, as before routing (placed alone, at every rotation, they
  do not);
* the fabrication and assembly packages (the export now reads the board's layer count);
* the base plate, which v2 does not have yet: the board's height against it, and, if it is printed in two
  tiles, v1's drop-in joint between them (docs/Minimal_RF_Frontend_Analysis.md section 13), and the six-layer cost at the board house;
* the Micro-Fit's current rating against Gz's 3.1 A, and the 0.6 mm necks into its GX and GY pins.
