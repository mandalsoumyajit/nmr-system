# AFE v2: a controller for the three gradients and the thermostat

**Status:** proposal, 2026-11-02.  Nothing here is drawn yet.  It settles the AFE v2's split between
the Analog Discovery 3 and a small dual-core microcontroller on the board, before its schematic.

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
  writes the frames to the DAC and drives each channel's EN, IDLE_CLAMP and DIR lines in the same
  instruction stream.  So the frames and the gates are cycle-exact against each other.  The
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
* **On the board or as a module.**  Two ways:
  * The chip on the AFE v2 with the Pico 2's reference circuit (QSPI flash, 12 MHz crystal, BOOTSEL
    button, SWD pads, USB): JLCPCB assembles it with the rest.  The RP2354A, with its flash in the
    package, would save a part.
  * A Pico 2 module soldered down by its castellations: a proven board, but hand-soldered.

  JLCPCB stock of each is still to check.

## 4. The set-point DAC

One 8-channel 16-bit SPI DAC with an internal reference and a simultaneous-update (LDAC) input:
TI `DAC80508` or ADI `AD5676R` (datasheet figures to confirm before the schematic).  Three channels
are the gradient set-points; five are spare.

* **Scale.**  2.5 V reference with gain 2 on a 5 V supply: 0-5 V out.  v1's set-point input takes
  0-5 V at 0.90 A/V and is capped at 4.49 A by its divider.  So the DAC drives each channel's divider
  unchanged, and the hardware cap stays.  One step is 69 uA at full scale (16 bits), against the
  loop's 18 mA hysteresis band.
* **Rate.**  A 24-bit frame at 50 MHz takes 0.48 us.  Three frames and an LDAC update all three
  channels together about every 1.6 us.  The DAC settles in about 5 us (to confirm).  Both are well
  inside the coil current's own slew: 12 V across 100 uH is 0.12 A/us, about 37 us from zero to
  4.49 A.  The set-point therefore leads the current; it never limits it.
* **Pre-emphasis.**  The host computes each gradient's correction (a sum of exponentials identified
  at commissioning, `Gradient_Set_3D.md` section 6).  It bakes the correction into the stored shapes.
  The controller only scales and plays them.

## 5. Gradient segments and timing against the AD3

* **Tables.**  The host uploads, before the run:
  * a few stored shapes (ramp, plateau, ramp, pre-emphasis tail; normalised);
  * a segment list: for each segment a shape, three channel amplitudes, a direction per channel, and
    the gate timing.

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
* **Bipolar.**  v1's bridge logic is one-directional (`HSIN_B` tied low).  Phase encoding and readout
  need both signs.  The DIR line per channel makes that a logic change in each driver (the second
  half-bridge's high side, and a sense amplifier read in both directions): it is a driver item, not
  a controller one.
* **What the AD3 then gives up and gets back.**  DIO8/9 change from GRAD_EN/IDLE_CLAMP to
  GRAD_TRIG/SCAN_ACTIVE.  W2 is free again (the split sequences' timer).  DIO3-6 and DIO11 are no
  longer needed for the thermostat.

## 6. Current monitor

Each channel's `AD8410A` output also goes to the RP2350's ADC.  It has four inputs, 12 bits and
500 kS/s shared, so about 166 kS/s per channel.  This is for the controller's own use:
* the I^2 R power for the thermostat's feedforward, with each winding's resistance measured;
* a log of what each segment actually played, sent to the host with the scan;
* faults: an open or shorted coil, a current that does not follow its set-point.

The precise gradient calibration still uses the AD3's CH2, in a separate calibration scan.

## 7. Thermostat

* **Sensor.**  The 10 k NTC in the holder's sensor hole, read ratiometrically by an `ADS1220`
  (24 bits, about 0.5 mK per 1 s reading) on the controller's second SPI.  Its second input pair can
  read a room NTC on the AFE.  That is optional, but the room is the larger disturbance (1.1-2.3 kHz,
  magnet doc section 13), and a room reading would allow it to be fed forward too.
* **Heater.**  The two films in parallel, 12 V, 4 W, switched by a logic-level MOSFET.  The heater is
  time-proportioned over about 10 s.  Its edges move only while SCAN_ACTIVE is low, so no switching
  edge lands in an acquisition.  If SCAN_ACTIVE stays high past a limit (provisionally 30 s), the
  loop switches anyway and logs it.
* **Loop.**  PI with the gradient-power feedforward, on core 0, at about 1 Hz.  The host sends the
  set point and the slow f0 trim (the WP6 tracker, once a minute).  The MPC option (option B) can
  run in the host and send a heater power instead.
* **Fan.**  PWM at a fixed speed, with its tachometer read: a stopped fan is an alarm.
* **Hardware heater cut-off, independent of the firmware.**  A second NTC on the holder feeds a
  comparator that removes the MOSFET's gate drive above a fixed temperature.  No bimetal cut-off:
  their discs are nickel-iron, and this one would sit on the magnet.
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
| SET, x3 | DAC -> each driver's divider | the current set-point, 0-5 V for 0-4.49 A |

* **Power.**  The controller domain takes 5 V from a buck on the heater's 12 V supply, which is always
  on.  The heater and the fan run from the same supply.  The RP2350 makes its 3.3 V on its own
  regulator.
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

* the DAC part (`DAC80508` or `AD5676R`) and its settling, from the datasheets;
* the RP2350A or RP2354A on the board, or a Pico 2 module, and JLCPCB stock;
* the bipolar driver logic (the second half-bridge's high side) and its re-simulation;
* the room NTC and the FAULT line (optional);
* the USB isolator's footprint (fitted only if the receiver needs it).
