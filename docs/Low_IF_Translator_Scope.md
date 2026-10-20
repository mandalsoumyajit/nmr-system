# Low-IF Translator: Scope of the Options (rev-3 AFE + AD3)

*2026-10-20.  Model: [simulate_low_if.py](../simulate_low_if.py) ([results](../results/low_if.json)).  Bench, on the AD3 with the W1 → CH1 loopback: [spikes/ad3_clock_options.py](../spikes/ad3_clock_options.py) ([results](../results/ad3_clock_options.json)), [spikes/w1_sysclk.py](../spikes/w1_sysclk.py) ([results](../results/w1_sysclk.json)).*

The question: put up- and down-converters between the AFE and the AD3, as in the Texas A&M spectrometer (Software scope §3a), so the AD3 generates and receives only a low IF (0 to about 2× the echo bandwidth) instead of f0 itself, with the LO derived from the AD3 so everything stays coherent.  What it buys, where it goes, the options for each piece, and what was measured today.

## 1. Summary

* **Receive: an I/Q pair at a ~0.8 MHz IF is close to free.**  The noise penalty is **0.06 dB** (as built, 3.5–5 MS/s per channel, ~12 dB of IF gain) against **4 dB** for band-pass sampling at 8.33 MS/s and 0.35 dB for A2.  It also needs **2 × 2.5–3.5 MS/s** instead of one 8.33 MS/s stream, holds 9–13 ms per 32 k buffer, and makes A2's extra filter stages unnecessary.  A single real mixer at a low IF is **not** an option on this receiver: the image sideband folds in whole (**3.0 dB**), because the receiver's band is ~7 MHz wide and the image is only 2 × IF away.
* **The AD3 can make the LO itself, with no PLL.**  The system clock is tunable (50–125 MHz in Digilent's spec).  On the bench it lands on a grid of 53 values between 64 and 80 MHz, with LO steps (f_sys / 4) **no larger than 98 kHz**, and it retunes live in 140 ms.  Two DigitalOut channels toggling every two ticks, one tick apart, make an exact-by-construction quadrature LO at f_sys / 4 for any magnet; the IF absorbs the grid's step.  This is the Texas A&M "LO from a DIO line" generalised to any f0.
* **Measured today, and it shapes the transmit side: W1 stops dead above f_sys / 4.**  At f_sys = 70.14 MHz, W1 gives 537 mV at 17.5 MHz and 1.4 mV at 18.0 MHz.  So a low-side DIO LO (f_sys / 4 = f0 − IF) and a W1 that makes f0 directly cannot coexist.  A **high-side** LO (f_sys / 4 = f0 + IF, f_sys ≈ 76–79 MHz) can: W1 then makes f0 at **−0.6 dB** against 125 MHz.  That is the DAC's zero-order hold at the lower clock, a little more than the rev-3 gain fix's 0.4 dB margin.
* **Transmit through the translator works without W2** if the TX IF is a few MHz.  A double-sideband up-conversion sends the image into the voltage-limited THS3092 stages.  Unfiltered, that costs 6 dB of drive (T90 × 2).  At a 0.75 MHz IF even A2-style filters leave −3.4 dB.  At a **3–6 MHz TX IF** with two fixed 3 MHz band-pass sections it costs **0.3–0.04 dB**, using a second DIO LO at f_sys / 5 or f_sys / 6.  Single-sideband (I/Q) up-conversion needs W1 and W2, and W2 carries the gradient set-point.
* **On a PLL locked to a DIO square (the proposal):** it works, but a DigitalOut clock runs only while DigitalOut runs.  The PLL would re-lock at the start of every scan, with a phase ambiguity of 360°/N.  That is harmless only when TX and RX share that one LO.  If a PLL is wanted (it keeps f_sys at 125 MHz, gives a clean, continuous LO, and any frequency), lock it to the AD3's **reference clock out on Trigger 1** (`DwfParamClockMode` = 1; the parameters are accepted at 10, 12.5 and 25 MHz on the bench, but the pin has not been measured).
* **Recommendation:**
  1. Stage 1: an RX-only translator. A DIO high-side quadrature LO drives a commutating I/Q detector after `T_RX_ISO`, with I/Q on CH1/CH2. TX stays at f0 from W1, with the THS3092 gain nudged ~0.2 dB.
  2. Stage 2: add a TX up-converter at a 3–6 MHz IF with its own DIO LO and a fixed band-pass. This frees the design from W1's bandwidth.
  3. A PLL on Trigger 1 is the upgrade path if the DIO LO fails its spikes (§9).

## 2. What the translator buys, and what it does not

| Limit today | With the translator |
| :--- | :--- |
| Acquisition memory (F4): band-pass sampling at 8.33 MS/s, ~4 dB folding as built (0.35 dB with A2), one stream near record mode's limit, native reader required | complex samples at 2.5–3.5 MS/s per channel; 0.06–0.3 dB; 9–13 ms per buffer (32 k), streams at 5–7 MS/s total (native reader; the Python reader was clean only to ~2 MS/s) |
| W1's bandwidth at f0 (F5): −6 dB at 18.3 MHz, and a hard stop at f_sys / 4 | TX via the up-converter: W1 makes a few MHz, at full swing; f0 is set by the LO, so a different magnet or nucleus changes the LO, not the AWG |
| Band-pass sampling ties f_sys to 125/N and N to the magnet | f_sys is chosen per magnet for the LO |
| Transmit envelope length (S2: 2,048 AM/PM points) | **unchanged** by a low-IF TX (still AM/PM on W1's carrier); only the phase-switched carrier (T4) or play mode changes it |
| CH2 as the gradient monitor | **lost** to Q; the monitor moves to calibration scans (as option B said) |

## 3. Where it goes: on the AD3's side of the isolation moat

The rev-3 AFE crosses its 2 mm isolation moat with three parts: `T_TX_ISO` (W1 in, `PWB2010-1L`), `U_ISO` (SPI, `ISO7740`) and `T_RX_ISO` (CH1 out, `PWB1040L`, 0.15–400 MHz).  The RF transformers cannot carry a 0.25–1.25 MHz IF, and a LO on the AFE side would need another isolator channel.  So the translator belongs **in the AD3 domain (GND_AD3)**:
* RX: `T_RX_ISO` (f0) → I/Q detector → IF amplifiers and low-pass → CH1 (I), CH2 (Q).
* TX: W1 (IF) → up-converter → band-pass → driver (2.40 V pk at f0, what the gain-8.50 stages need) → `T_TX_ISO`.
* LO: straight from DIO, no isolation.

The AFE inside the moat is unchanged.  The natural home is the AFE's AD3 column in a rev-4 board, which already holds the 2×15 socket and the W1/W2/CH1/CH2 SMAs.  The translator needs two or three of the ten DIO lines the AFE does not use, which `J_AD3_PLUG` would have to route.  A plug-in board in the coax runs between the BNC adapter and the AFE also works electrically, but it has no access to the DIO header while the AFE occupies it.

## 4. The LO

### 4.1 Coherence: what has to be locked to what

| TX path | RX LO | What must hold |
| :--- | :--- | :--- |
| TX and RX through **the same LO** | any | The LO's phase cancels: the echo's phase is W1's IF phase at the pulse, minus the LO's phase drift over the echo time.  Even a free-running crystal synthesiser works (~10 mrad over 100 ms at 1 ppb/0.1 s).  Locking buys exact frequency bookkeeping only. |
| TX **direct** from W1 (T0), or a TX LO **different** from the RX LO | must be phase-locked to the AD3 | A DIO LO is locked by construction (it is f_sys / 4) and starts at a known tick each run.  A PLL on Trigger 1's reference stays locked through the session, with one fixed phase to calibrate per session.  A PLL on a DigitalOut square re-locks every run and lands on one of N phases, which **breaks averaging**. |

### 4.2 Sources

| | LO source | Range / resolution | Coherence | Costs | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **L1** | **DigitalOut, direct**: two channels at f_sys / 4 (divider 1, 2 ticks high, 2 low), Q started 1 tick later; f_sys tuned per magnet | the f_sys grid measured today: 53 values in 64–80 MHz, LO steps ≤ 98 kHz (median 87); covers 16–20 MHz, low or high side, for every unit (§4.3); the IF takes up the step | locked, and deterministic each run | 2 DIO channels running for the whole scan; f_sys leaves 125 MHz; **W1 cannot exceed f_sys / 4** (§1); DIO channel-to-channel skew 2 ns typ. (12.6° at 17.5 MHz, IRR 19 dB, cost 0.06 dB, correctable in software); LVCMOS jitter and edge rate to measure; no parts | grid measured; waveform not yet measured (S-L1) |
| **L2** | **PLL on the Trigger 1 reference output** (10/12.5/25 MHz) | anything the part makes | locked for the session, one phase to calibrate | a synthesiser and its programming (I2C or SPI from spare DIO, which the AD3's protocol generator drives) | parameters accepted; pin not measured (S-L2) |
| **L3** | PLL on a DigitalOut square at 125/N (the proposal) | as L2 | re-locks each run, N-fold phase ambiguity | as L2, plus a DIO channel | only when TX shares the LO |
| **L4** | Free-running synthesiser (own crystal) | as L2 | none | as L2 | only when TX shares the LO |
| **L5** | W2 → comparator | any, fine | locked | W2 is the gradient set-point | ruled out |

### 4.3 Frequency plans with the DIO LO (measured grid, IF ≈ 0.75–0.85 MHz)

| Magnet | f0 | low side: f_sys → LO, IF | high side: f_sys → LO, IF |
| :--- | :---: | :--- | :--- |
| low end of tolerance | 17.708 MHz | 67.708 → 16.927 MHz, +0.781 MHz | 74.219 → 18.555 MHz, −0.847 MHz |
| nominal (bench) | 18.292 MHz | 70.139 → 17.535 MHz, +0.757 MHz | 76.172 → 19.043 MHz, −0.751 MHz |
| high end | 18.853 MHz | 72.222 → 18.056 MHz, +0.797 MHz | 78.516 → 19.629 MHz, −0.776 MHz |

The magnet's 22 kHz/K drift moves the IF, not the LO: ±10 K is ±0.22 MHz, inside the ±0.5 MHz band the low-pass is sized for.  So f_sys changes only when a magnet is first characterised.

PLL parts worth a look (datasheet values to confirm before choosing):
* **Si5351C**: CLKIN version, I2C, three to eight outputs to 200 MHz from one fractional PLL.  A per-output phase offset gives I/Q directly.  The phase offset step is about 333 ps in an early revision (≈ 2° at 17.5 MHz), so quadrature is set to a few degrees.  It can also give the TX LO.  About $2.  Jitter is modest.
* **CDCE913**: TSSOP, I2C, LVCMOS reference in.  It has no phase offset, so it would make 4 × LO for a ÷4 Johnson counter (exact quadrature).
* **ADF4351 / MAX2871**: the Texas A&M translator used a MAX2870.  The output floor is 35 / 23.5 MHz, so these make 4 × LO and ÷4.  Best phase noise, SPI, QFN-32, ~100 mA.
* **LMX2572**: output down to 12.5 MHz, with a SYNC pin that makes the output phase deterministic against the reference.
* **74HC4046 + VCO + divider**: the teaching version.

## 5. Receive: the down-converter

Model as described in [simulate_low_if.py](../simulate_low_if.py): the built receiver's response and noise (602.56 nV/√Hz in band), a square-LO commutating mixer with gain 2/π per sideband (odd harmonics counted), a 4-pole low-pass, the AD3's averaging decimation at f_sys / M, and the AD3's own 128 nV/√Hz floor (CH1, measured).  The penalty is noise in the echo band against the receiver's own, as for band-pass sampling.  Nominal magnet, f0 = 18.292 MHz.

| Option | IF | fs (per channel) | as built | with A2's filters | Channels |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **R1** real mixer, low IF | 0.75 MHz | 3.2 MS/s | **3.02 / 2.72 dB** | 1.47 / 1.01 dB | CH1 |
| R1' real mixer, IF clear of the receiver band | 2.0 MHz | 6.5 MS/s | 1.90 / 1.43 dB | 0.74 / **0.07 dB** | CH1 |
| R1' | 3.0 MHz | 10.2 MS/s | 1.18 / 0.60 dB | 0.75 / 0.05 dB | CH1 (at record mode's limit) |
| **R2** I/Q pair, low side | 0.757 MHz | 2.50 MS/s | 0.63 / 0.34 dB | 0.40 / 0.06 dB | CH1 + CH2 |
| **R2** | 0.757 MHz | 3.51 MS/s | 0.33 / **0.07 dB** | 0.32 / 0.03 dB | CH1 + CH2 |
| **R2** | 0.757 MHz | 5.01 MS/s | 0.30 / 0.06 dB | 0.29 / 0.03 dB | CH1 + CH2 |
| *(band-pass sampling, for reference)* | — | 8.33 MS/s | *4.1 dB* | *0.4 dB* | CH1 |

Each cell is without IF gain / with ~12 dB of IF gain (mixer + amplifier gain 0.64 / 2.55).  The I/Q rows assume 20 dB image rejection; 15 / 20 / 30 dB give 0.14 / 0.06 / 0.03 dB.  The high-side LO (negative IF, −0.75 MHz) gives the same figures to within 0.02 dB (0.61 / 0.32, 0.33 / 0.07, 0.30 / 0.06 dB as built).

What the table says:
* A real mixer at a low IF is out.  The image band lies right next to the signal, inside the receiver's band, and folds in at full strength.
* An I/Q pair needs almost no image rejection.  The *signal's* image lands at negative frequencies, which are discarded, so it makes no ghost.  The rejection only keeps the image band's *noise* out.  20 dB, about 12° of quadrature error, costs 0.06 dB, so the DIO skew needs no trimming.
* About 12 dB of IF gain buries the AD3's own floor, Texas A&M's lesson 6.  The echo then reaches about 0.4 V pk, inside the ±2.5 V range.
* The low-pass and the boxcar set the minimum fs.  At 2.5 MS/s the alias of the band's lower edge is barely filtered, so 3.5 MS/s is the practical choice: 7 MS/s in total, which the native reader streamed cleanly at 5 + 5 MS/s.
* The real mixer at 2 MHz with A2's filters (0.07 dB) is the one-channel alternative.  It keeps CH2 free, but it needs A2's filter change and 6.5 MS/s.

Parts:

| | Down-converter | LO drive | Notes |
| :--- | :--- | :--- | :--- |
| **R2a** | **Commutating (Tayloe-type) I/Q detector**: one 4:1 analog mux (`FST3253` / `SN74CBT3253`) whose two select lines are the I and Q squares, with four sampling capacitors and a differential op-amp pair per output (or a double-balanced pair of muxes from a centre-tapped secondary) | the two DIO squares directly (3.3 V LVCMOS) | ~$3; very linear; low loss; its RC sets the IF low-pass; the SDR "SoftRock" topology, proven to 30 MHz; teaches well |
| R2b | Two diode-ring mixers (`ADE-1`, as Texas A&M) with a quadrature LO | +7 dBm each: LVC buffers into a pad | ~5–6 dB conversion loss (harmless after 60 dB of receiver gain); needs I and Q LO buffers |
| R2c | `AD8333` dual I/Q demodulator (RF dc–50 MHz, 4 × LO input 100 kHz–200 MHz, ±5 V, ~190 mW per channel, LFCSP-32) | **4 × LO, which DigitalOut cannot make** (its fastest square is f_sys / 2), so it needs a PLL | integrated, with a 22.5° phase shifter; the most expensive and least visible to students |

## 6. Transmit: the up-converter

| | Option | Drive at f0 (THS3092 stages voltage-limited) | AD3 resources | Pulse capability | Notes |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **T0** | **Direct from W1 at f0 (as built)**, with a high-side DIO LO for RX | **−0.6 dB** against f_sys = 125 MHz (measured at f_sys 76.2–78.5 MHz); the gain-8.50 fix had 0.4 dB of margin, so ~0.2 dB short at full drive (T90 +2.5 %), recovered by `R_TX_G` 84.5 → 80.6 Ω (×8.87) | W1, as now | as now (AM/PM) | f0 ≤ f_sys / 4 and under W1's 12 MHz roll-off: tied to this magnet's band; with a low-side DIO LO it is **impossible** (W1 −64 dB at f0) |
| **T1** | Real (DSB) up-conversion at the RX IF (~0.75 MHz), same LO | **−6.0 dB** unfiltered; **−3.4 dB** with two 3 MHz 2-pole sections; −1.3 dB with three 2 MHz | W1 | AM/PM at IF | the image is 1.5 MHz from f0, inside any filter that covers the 17.7–18.9 MHz magnet tolerance: **rejected** |
| **T1'** | **Real up-conversion at a 3–6 MHz TX IF**, a second DIO LO (f_sys / 5 or f_sys / 6) and a fixed band-pass (two 3 MHz 2-pole sections, A2's design) | **−0.33 dB** at 3 MHz, −0.12 dB at 4.3 MHz, −0.04 dB at 6 MHz | W1 at the TX IF (full swing: W1 is −1 dB at 8 MHz), 1 more DIO channel | AM/PM at IF, as now | coherent (all from f_sys); TX LO leakage at f_sys / 5–6 lands 3–6 MHz from the RX LO, out of band; for the nominal magnet with the high-side RX LO (f_sys 76.17 MHz): TX LO 15.23 MHz (÷5, 60/40 duty) → IF 3.06 MHz, or 12.70 MHz (÷6) → IF 5.60 MHz |
| T2 | SSB (I/Q) up-conversion at the RX IF: W1 = I, W2 = Q, the same commutating mux as a modulator | ~0 dB (the unwanted sideband at −IRR, ~20 dB, −0.9 dB of swing; trimmable) | **W1 and W2**: the gradient set-point must move (DIO PWM + RC, an SPI DAC on the existing bus, or a second AD3 as Texas A&M) | arbitrary shapes, phases and offsets | the cleanest RF; the costliest re-plan |
| T3 | SSB from W1 alone through a passive RC polyphase network at the IF (0.25–1.25 MHz) | ~0 dB after its 3–6 dB insertion loss (W1 has the swing at 1 MHz) | W1 | AM/PM at IF | 3–4 polyphase stages give ~30–40 dB of sideband rejection over the band with 1 % parts (to verify); keeps W2 |
| T4 | Classic phase-switched carrier: LO at f0 exactly, 0/90/180/270° picked by two DIO lines from the 4-phase divider, gated by a third | 0 dB (a square into the PA; its harmonics are 3f0 away) | **no AWG at all**: W1 and W2 both free (two gradient axes) | rectangular pulses, four phases; shaped pulses need W1 as an envelope into a multiplier (`AD835`) | pulse trains become DigitalOut patterns or counters, so **S2's envelope limit goes**; needs a fine LO at f0, so a PLL: the DIO grid's 98 kHz steps exceed B1 (~68 kHz at T90 = 3.7 µs) |

The translator's TX output must deliver 2.40 V pk at f0 into `T_TX_ISO`.  A diode-ring mixer gives a few hundred mV and so needs a ~17 dB driver.  A commutating mux modulator gives roughly the IF level, so a few dB.

## 7. AD3 resources by architecture

| | W1 | W2 | CH1 | CH2 | DIO (of 16) | f_sys | PLL |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| As built, band-pass sampling (A) | TX at f0 | gradient | RX | gradient monitor | 6 | 125 MHz | no |
| **Stage 1**: R2a + T0, high-side DIO LO | TX at f0 | gradient | I | Q | 8 | 76–79 MHz | no |
| **Stage 2**: R2a + T1', DIO LOs | TX at 3–6 MHz | gradient | I | Q | 9 | 68–79 MHz | no |
| R2 + T2 | TX I | TX Q | I | Q | 8 (+ gradient DAC/PWM) | any | optional |
| R2 + T4, PLL on T1 | free | gradient (or 2nd axis) | I | Q | 6 + 3 + I2C | 125 MHz | yes |

## 8. Software consequences

* F4 is resolved by R2.  The band-pass sampling path stays for a rev-3 AFE without the translator.  WP4's native record helper is still needed: 7 MS/s in total exceeds what the Python reader streamed cleanly.
* f_sys becomes a per-magnet setting chosen from the measured grid.  The device layer already takes `system_clock_hz` and sets it on every open.  It should validate the value against the grid and refuse a W1 frequency above f_sys / 4: the SDK accepts it and outputs nothing.
* DigitalOut runs the LO channels (divider 1, counters 2/2, Q with a one-tick initial offset) for the whole scan, alongside the SPI and gate patterns.  WP1's safe state stops them.  Each run starts them at a known tick, so the reference phase is computable; fixed analog delays are calibrated once on a loopback.
* WP5 demodulates z = I + jQ at the IF (high side: a negative IF), with a one-time I/Q gain and phase correction.  The echo-band filter, matched filter and phase cycling are as before.  Phase cycling now also removes the translator's DC offsets and LO feedthrough, as CYCLOPS does in a conventional console.

## 9. Spikes before committing

| | Spike | Needs | Answers |
| :--- | :--- | :--- | :--- |
| S-L1 | DIO3/DIO4 at f_sys / 4 with a one-tick offset, wired to CH1/CH2 with flywires | 2 flywires | the squares' real quadrature (skew), jitter, edge rate at "fast" slew and 8–16 mA, and whether the 2 ns skew is stable |
| S-L2 | Trigger 1 with `DwfParamClockMode` = 1, wired to CH2 | 1 flywire | that the reference comes out, its level and jitter (for L2) |
| S-T0 | **done today**: W1 at f0 against f_sys | loopback | W1 stops above f_sys / 4; −0.6 dB at f_sys 76–79 MHz |
| S-R2 | a breadboard commutating I/Q detector driven by S-L1's squares, fed by W1 at f0 through an attenuator, read on CH1/CH2 | `FST3253`, 2 dual op-amps | conversion gain, image rejection, LO feedthrough, and the IF noise at CH1/CH2 against this model |
| S-T1' | W1 at 3–6 MHz through a second mux as a modulator with an f_sys / 5–6 LO, into a 3 MHz two-section band-pass | the same breadboard | the image and LO leakage at f0, and the drive into a `T_TX_ISO` load |

## 10. Decision

**Decided 2026-10-20: the translator is for the next AFE revision; the rev-3 board takes A2** (a two-resonator LC band-pass and the MFB pair re-valued, 0.48 dB at 8.33 MS/s in LTspice; Software scope F4, RF doc §12.7 item 11) and streams one continuous 8.33 MS/s record per scan.  For that revision: S-L1 and S-R2 first (an afternoon with a breadboard), then whether stage 2's transmit up-converter goes in at the same time.
