# Software Interface: Scope of Work (rev-3 hardware)

**Status:** scoping, 2026-10-19; brought up to date the same day with the board fixes (F2 and F3 fixed in the design, the RX clamp on DIO10, the `AD8410A` sense amplifier; the boards are designed, not yet built).  Built so far: the `nmr_ad3/` package with the device layer and its safe state (WP1) and a simulated WaveForms runtime with tests that run without hardware (WP9, `python -m pytest`), and the device layer has opened the bench AD3 into its safe state (2026-10-19, nothing on the header: buffer configuration 1 with 32,768 AnalogIn samples, V+ 4.999 V 0.26 s after enable, all six AFE lines read back at their safe levels, closed clean); the rest is not built yet; the existing `nmr_ad3.py` / `test_cpmg_loopback.py` were written for the 4.3 MHz EECS 397 board with a W1 → CH1 loopback, before the rev-3 AFE, probe and magnet existed.

The software interface is everything between a student's Python session and the rev-3 hardware: the Analog Discovery 3 (AD3, WaveForms SDK), the AFE board behind the BNC adapter, the main and aux probe boards, and the 18.29 MHz Halbach magnet.  This document lists what the hardware asks of the software, what already exists, four hardware findings that block or shape it (F4, acquisition memory, first), the technical risks to retire first, and the work packages with rough sizes and an order.

---

## 1. What the hardware asks of the AD3

| AD3 resource | AFE net / connector | Function | Timing the software must hit |
| :--- | :--- | :--- | :--- |
| **W1** (AnalogOut 1) | `J_W1_IN` → `T_TX_ISO` → `THS3092` BTL → probe TX± | RF pulses at $f_0$ = 18.29 MHz (17.71–18.85 MHz with the bar tolerance) | $T_{90}$ = 3.5–5.5 µs, $T_{180}$ = 7–11 µs (RF doc §9.3); carrier phase coherent across the train; 0/90/180/270° phase steps |
| **W2** (AnalogOut 2) | `J_W2_IN` → `W2_VREF` → `TLV3501` comparator | gradient current set-point for the bang-bang controller: **0.90 A per volt**, capped at 4.49 A by the divider (5 V); hysteresis band 18 mA | trapezoid set-points, µs-scale edges, synchronous with W1 |
| **CH1** (AnalogIn 1) | `J_CH1_OUT` ← `T_RX_ISO` ← two `AD8045` MFB stages ← `GALI-74+` | the receiver: echoes after 51.6 dB of gain, band 15.1–22.3 MHz (§7.3) | triggered by W1's start, phase-locked to it |
| **CH2** (AnalogIn 2) | `J_CH2_MON` ← `VSENSE_OUT` (`AD8410A`, 20 V/V across the 50 mΩ shunt) | gradient current monitor: **1.0 V/A**, 0–4.98 V, 2.2 MHz bandwidth | captured alongside CH1 when a gradient runs |
| **DIO0 / DIO1 / DIO2** (header 15 / 13 / 11) | `AD3_SPI_CS/SCLK/SDI` → `ISO7740` → IDC → `ADGS5412` T/R switch | TX/RX state of the four switches (since 2026-10-19: SW1/SW2 TX±, SW3/SW4 series RX in MATCH_P/N; TX = SW1 + SW2, RX = SW3 + SW4) | **one SPI frame per T/R change, scheduled inside the pulse sequence** (§3, F1) |
| **DIO8 / DIO9** (header 16 / 14) | `AD3_GRAD_EN`, `AD3_IDLE_CLAMP` → `74LVC08` → `EPC2152` bridge | gradient pulse gate and idle clamp (`74LVC08` / `74LVC2G04` / `74LVC2G32`, 10 kΩ pull-downs) | µs-scale, synchronous with W1/W2; IDLE_CLAMP high about 0.5 ms before the first pulse to precharge the high-side bootstrap (F2) |
| **DIO10** (header 12) | `AD3_TR_GATE` → `ISO7740` → probe IDC pin 8 → `TS5A3166` | the RX shunt clamp (since 2026-10-19): high = clamp on (TX), low = receive; the isolator defaults high, so an undriven AD3 leaves the receiver clamped | µs-scale, on the same DigitalOut pattern as the SPI frames, high before a pulse and low after the ringdown |
| **V+** (header 23) | `+5V_AD3` → `MCP1700` 3.3 V and the AD3-side parts | powers the AD3 side of the AFE (`AD8410A`, `TLV3501`, the three logic gates, `ISO7740` side 1) | must be on (5.0 V) before any DIO is driven, and the ADGS5412 needs **120 µs** after its own `VL` comes up before the first SPI command |

The AFE's ±12 V and the gradient's +12 V come from batteries through screw terminals, each behind a fuse and a reverse-polarity MOSFET; nothing reports their state to the AD3.  The probe's RX balun is now a 1:2 `PWB-2-BLC` (RF doc §12.7 item 2): it inverts the RX phase against the old part, which the receiver's phase reference absorbs, and changes nothing else the software sees.

## 2. What already exists

`nmr_ad3.py` (725 lines) and `test_cpmg_loopback.py` (345 lines, with a hardware report in `results/cpmg_loopback_report.json`):

| Piece | Keep / change / replace |
| :--- | :--- |
| `ctypes` DWF loader, `_check_dwf`, device open with buffer-size discovery, `on_close` | **keep**, wrap in a device layer with a safe state (WP1) |
| Carrier + AM + PM node synthesis on W1 (signed AM for 0/180°, PMD for ±90°) | **keep** the method; the envelope builder becomes the output of a sequence compiler (WP3) |
| Scope triggered by `trigsrcAnalogOut1`, sub-sample re-alignment from the 180° pulse phase, PAP phase cycling, digital IQ demodulation, matched-filter echo integration, T2 fit | **keep** (WP5); the digital mixer at $f_0$ already handles band-pass-sampled data correctly |
| Defaults: $f_0$ = 4.30 MHz, $T_{90}$ = 7.0 µs, $T_{180}$ = 11.2 µs, `filterAverage` at 25 MS/s, W2 as the TX− leg (`differential_tx`) | **change**: 18.29 MHz; rev-3 pulse lengths; **`filterDecimate`** (averaging 5 samples at 25 MS/s attenuates 18.29 MHz by **≈ 9.5 dB**); W2 belongs to the gradient (the THS3092 BTL makes the differential TX itself) |
| Synthetic echo injected on W1 for loopback | **replace** with a simulated signal path (MRSpinDynamics) behind a mock device for CI, plus a real loopback test through an attenuator (WP9) |
| Echo timing hard-wired to one CPMG shape (masks at fixed offsets) | **replace** with timing from the sequence description |

Nothing exists for the T/R switch, the gradient controller, V+ control, DigitalOut, record-mode acquisition, calibration, data files or a user-facing interface.

## 3. Hardware findings that block or shape the software

**F1 — The T/R switch is SPI-only and open-loop.**  The `ADGS5412` changes state only on an SPI write: 16-bit frames in its power-up *address mode*, or 8-bit frames that write the switch register directly after a one-time `0x2500` command enters *daisy-chain mode* (left only by a hardware or power-on reset).  $t_{ON}$ = 460 ns typ / 580 ns max, $t_{OFF}$ = 185 / 270 ns, SCLK ≤ 50 MHz.  Its SDO goes to a pull-up on the probe board and nowhere else, so **the software cannot read the switch state or its error flags**.  Consequences: T/R changes must be SPI frames *scheduled* on DIO0–2 by the AD3's DigitalOut, synchronised with W1 (§4, S1); and the only verification is (a) capturing the AD3's own DIO with DigitalIn and (b) the receiver's behaviour (ringdown, leakage).  A readback path (SDO back through a reverse isolator channel: the `ISO7740`'s four forward channels now carry CS, SCLK, SDI and TR_GATE, so it means a different isolator) would make this robust; it is a board change, not a software one, and is still open.  *(2026-10-19: the receiver's protection no longer waits on SPI: a `TS5A3166` clamps the 50 Ω RX line on `TR_GATE` (DIO10), a plain DIO edge, in microseconds.  The series switches still change only by SPI, and one frame per T/R change is still needed: in TX, SW3/SW4 closed would put the balun and the clamped RX line across the match; in RX, SW1/SW2 closed would load the tank with the `THS3092`'s output.  So S1 stands, with TR_GATE as a fourth DigitalOut channel on the same pattern.)*

**F2 — The gradient gate logic cannot make a pulse as wired.**  *(Fixed 2026-10-19, RF doc §11.6: corrected gates, `AD8410A` sense amplifier, 4.49 A set-point cap; checked by `tools/check_gradient_logic.py` and `simulate_gradient_logic_fix.py`.  For WP7: $I = 0.90$ A per volt of W2; assert IDLE_CLAMP ≈ 0.5 ms before the first pulse to precharge the bootstrap, release it for the pulse and the 350 µs discharge.)*  The schematic's `74LVC08` gives `HSIN_A = GRAD_EN·CMP_OUT`, `LSIN_A = LSIN_B = GRAD_EN·IDLE_CLAMP`, `HSIN_B = 0`.  A +G pulse needs `LSIN_B = 1` (the doc's "SW_B held at 0 V"), which forces `LSIN_A = 1` too; then whenever the comparator asks for current (`CMP_OUT = 1`) half-bridge A has both inputs high, and the `EPC2152`'s cross-conduction lockout turns **both** FETs off, so the current never ramps.  The idle clamp described in RF doc §11.6 (both low sides on with `GRAD_EN` low) cannot happen either, because every low-side input is ANDed with `GRAD_EN`.  `LSIN_A` should follow the comparator's complement during a pulse and the clamp should be an OR term.  **WP7 cannot be specified until the logic is fixed and re-simulated.**  (A smaller mismatch: the doc's sense scale is 0.50 V/A with a 10 V/V amplifier, but the `INA240A1` is 20 V/V, so 1.0 V/A and a ±10 mA hysteresis band.)

**F3 — Nothing holds the gradient inputs low while the AD3 is not driving them.**  *(Fixed 2026-10-19: 10 kΩ pull-downs; the undriven state is all four FETs off.)*  `AD3_GRAD_EN` and `AD3_IDLE_CLAMP` go straight from the header to the `74LVC08` with no pull resistors.  At power-up, between USB enumeration and the first configuration, after a Python crash with `on_close = stop`, or with the AD3 unplugged, they float into CMOS inputs that gate a 12 V battery into the gradient coil.  Software can only shorten that window (WP1 drives a safe state first thing); **pull-downs on the board are the fix**, and should go in with F2's.

**F4 — Acquisition memory limits every multi-echo sequence (high priority).**  The AD3 holds **16,384 samples per channel** in buffer configuration 0 and **32,768** in configuration 1 (enumerated on the bench AD3, [AD3 feasibility](AD3_NMR_Feasibility_Analysis.md) §2).  At the 25 MS/s that band-pass sampling of the 15.1–22.3 MHz receiver band needs, that is 0.66 or 1.3 ms: **5–10 echoes** at $t_E$ = 130 µs, where a water CPMG train wants hundreds to thousands (100 ms of train is 770 echoes).  Record mode streams to the host, but Digilent specifies it at **about 10 MS/s in total** into host RAM (about 5 MS/s to disk), shared by both channels and dependent on the host ([AD3 specifications](https://assets.testequity.com/te1/Documents/pdf/digilent/Digilent_Analog-Discovery-3-Specifications_1123.pdf); the WaveForms getting-started guide says 10–12 MS/s).  That is below the 14.4 MS/s the full receiver band needs.  The transmit side has the twin limit (S2: the W1 envelope buffer spans 8.2 ms), so both have to be solved for long trains.

The signal itself is narrow.  The field spread over the sample is σ = 135 kHz (RF doc §9), and a $T_{90}$ of 3.5–5.5 µs excites about 1/$T_{90}$ = 180–290 kHz, so **±0.5 MHz around $f_0$ holds the echo, and 1 MS/s complex (2 MS/s of real samples) carries it**.  The receiver's 7.2 MHz analog band is about seven times wider than needed, and that ratio is what each option below buys back.  $f_0$ is unit-dependent (17.71–18.85 MHz with the bar tolerance) and drifts by about 22 kHz/K, so whatever demodulates must take its frequency from software.

| | Option | Board change | What it gives | What it costs |
| :--- | :--- | :--- | :--- | :--- |
| **A** | **Band-pass sampling at a lower rate, as built + digital demodulation on the host** (the original system's approach): CH1 in record mode at $f_s$ = 125/N MS/s (`filterDecimate`), N chosen per magnet so that $f_0$ ± 0.5 MHz sits inside one Nyquist zone; the host mixes to baseband and decimates to ~1 MS/s complex as the stream arrives, keeping only the echo windows | none | trains limited only by host RAM; available in v1 | noise folding, computed below: **4.1 dB at 8.3 MS/s (N = 15)**, rising to 5–6 dB at 5–6.6 MS/s, because the receiver's 7.2 MHz band and its skirts fold several times onto the echo, and decimation with no filter folds the AD3's own 0–62.5 MHz floor in as well; CH2 cannot run alongside at those rates; the stream runs near the device's limit, so every read must check the lost/corrupted counts (`FDwfAnalogInStatusRecord`) and fail the scan on any loss.  (`filterAverage` is no use here: its boxcar has nulls at multiples of $f_s$.) |
| **A2** | **Band-pass sampling with a narrower anti-alias band**: A, with two more 2-pole band-pass sections about 3 MHz wide (fixed, covering the whole 17.71–18.85 MHz magnet tolerance) and ~8 dB more gain ahead of the AD3 (toward the 60 dB the RF doc's §4 recommends) | AFE components | the folding penalty falls to **0.4 dB at 8.3 MS/s**, 0.6–0.7 dB at 5.7–7.8 MS/s; one channel, so CH2 stays free at ≤ 5 MS/s each | an AFE filter change; still record mode near its limit at 8.3 MS/s (at 5 MS/s, 1.3 dB, both channels fit the 10 MS/s) |
| **B** | **Analog quadrature demodulation on the AFE**: an I/Q mixer after the band-pass with an LO phase-locked to W1, I and Q on CH1/CH2 at ~1 MS/s each with the FPGA's averaging (a boxcar from 125 MS/s; an analog low-pass ahead of the ADC still sets the band) | AFE | no noise folding; 32,768 samples per channel then hold **32.8 ms per buffer** without record mode, and record mode at 2 MS/s total runs at a fifth of its limit, so trains of seconds stream | the coherent LO is the design question.  W2 is phase-locked to W1 (same FPGA clock) but carries the gradient set-point.  A DigitalOut clock channel is phase-locked too but only at 125/N MHz: 125/7 = 17.857 MHz leaves a low IF of 0.15–1.0 MHz across the magnet tolerance, which the host removes, and quadrature needs a second channel a quarter-period later or a 4×LO divider.  The cleanest LO: the AD3 can drive its **reference clock out on Trigger IO 1** (`DwfParamClockMode` = 1, at `DwfParamExtFreq`, 10 MHz by default; WaveForms SDK manual p. 10), so a PLL synthesiser on the AFE locked to it makes a quadrature LO at any frequency in a fixed phase to W1: calibrated once per session, with no per-scan phase reference and no AD3 output channel spent.  CH2 is then not free for the gradient monitor (record it in separate calibration scans). |
| **C** | **Separate acquisition board: ADC + DMA into board RAM**: an ADC on the band-pass (or demodulated) signal into an FPGA or MCU with a digital down-converter and RAM, triggered by the AD3 and read out after each scan | new board | removes the limit (1 s of 1 MS/s complex 16-bit is 4 MB) | a board, its firmware and a second USB device, duplicating the AD3's receiver |
| **D** | **No change: delayed single buffers**: capture chosen echoes in one buffer per scan (trigger position) and assemble the train over scans | none | works today | one scan per window, and a water scan repeats every ~5 $T_1$ ≈ 10 s; a fallback only |

**The folding penalty** ([simulate_bandpass_sampling.py](../simulate_bandpass_sampling.py), [results](../results/bandpass_sampling.json)): noise at the echo after decimation against the receiver's own noise there, averaged over $f_0$ ± 0.5 MHz at $f_0$ = 18.29 MHz.  The receiver noise is its in-band 602.56 nV/√Hz (RF doc §11) shaped by the LTspice response of the built band-pass; the AD3's is the bench AD3's measured 788 µV rms over its Nyquist band (RF doc §4), all of which decimation keeps.  The model integrates to 1.79 mV rms of receiver noise against LTspice's 1.55 mV rms, so it errs pessimistic.

| $f_s$ (N) | streams? | as built (A) | + two 3 MHz 2-pole sections | and + 8 dB gain (A2) |
| :--- | :--- | :---: | :---: | :---: |
| 25 MS/s (5) | no | 0.8 dB | 0.6 dB | 0.1 dB |
| 8.33 MS/s (15) | one channel | **4.1 dB** | 1.7 dB | **0.4 dB** |
| 7.81 MS/s (16) | one channel | 4.5 dB | 1.9 dB | 0.6 dB |
| 6.58 MS/s (19) | one channel | 5.1 dB | 2.1 dB | 0.6 dB |
| 5.68 MS/s (22) | one channel | 5.7 dB | 2.4 dB | 0.7 dB |
| 5.00 MS/s (25) | both channels | 6.3 dB | 3.0 dB | 1.3 dB |

N = 15, 16, 19 and 22 keep the echo inside one zone at both ends of the magnet tolerance and in the middle; N = 25 does so only from 18.0 MHz up, so the software picks N for the magnet's measured $f_0$.  The extra gain matters because what is left once the band is narrow is the AD3's own folded floor (386 nV/√Hz at 8.3 MS/s against the receiver's 603).

**Measured on the bench AD3** ([spikes/s3_bandpass_snr.py](../spikes/s3_bandpass_snr.py), [results](../results/s3_bandpass_snr.json), 2026-10-19).  The receiver is not built, so W1 played what it would deliver to CH1 through the loopback cable: a Gaussian echo at $f_0$ (σ = 1.18 µs, 50 mV peak) plus noise synthesised with the receiver's computed spectrum.  The loopback's own transfer was measured bin by bin and equalised (W1 rolls off: −5.65 dB at $f_0$), and its floor was recorded: **1.40 mV rms**, against the AD3's own 0.79 mV, because W1 adds its noise.  Each $f_s$ = 125/N ran the same demodulation and matched filter over an echo-only capture and 40 noise realisations (about 520 independent windows, ±0.19 dB per SNR).  Penalty against 125 MS/s, measured / predicted by sample-picking the same waveforms and recorded floor in software / the model above given the loopback's floor:

| $f_s$ (N) | as built | A2 (two more 3 MHz stages, +8 dB) |
| :--- | :---: | :---: |
| 25 MS/s (5) | 0.86 / 0.84 / 1.40 dB | 0.16 / 0.15 / 0.25 dB |
| 8.33 MS/s (15) | **4.43** / 4.86 / 5.05 dB | **0.78** / 0.82 / 0.87 dB |
| 7.81 MS/s (16) | 4.47 / 4.62 / 5.36 dB | 0.73 / 0.88 / 1.12 dB |
| 6.58 MS/s (19) | 5.11 / 5.63 / 6.02 dB | 0.95 / 1.02 / 1.19 dB |
| 5.68 MS/s (22) | 6.73 / 7.36 / 6.66 dB | 1.59 / 1.81 / 1.41 dB |
| 5.00 MS/s (25) | 6.62 / 7.10 / 7.22 dB | 1.62 / 1.88 / 1.99 dB |

What this shows: the AD3's decimation is plain sample picking (the hardware matches the software picking within 0.6 dB, and is at most 0.02 dB worse), and the model holds: it is at most 0.2 dB optimistic (N = 22) and up to 0.9 dB pessimistic.  With the real receiver the floor is the AD3's own, so the model's figures above stand to within those margins: **about 4 dB as built and about 0.35 dB with A2 at 8.33 MS/s**.  The loopback numbers are higher only because of W1's extra floor.

Found on the way, for WP1/WP4: the AD3's system clock (`DwfParamFrequency`) **defaults to 100 MHz**, so AnalogIn tops out at 100 MS/s and decimated rates are 100/N, and the setting **persists from one program to the next**; the software must set it (125 MHz for the 125/N ladder) every time.  The first AnalogIn buffer after configuring it is invalid (stale data), so one is discarded after every change.

**Streaming measured on the bench AD3** ([spikes/s3_record_stream.py](../spikes/s3_record_stream.py), [results](../results/s3_record_stream.json), 2026-10-19, this laptop, WaveForms 3.25.1, buffer configuration 1).  Record mode with W1 playing a continuous $f_0$ sine into CH1; every 4,096-sample block is demodulated against the absolute sample index as it arrives, so a dropped sample shows as a phase step (70–123° for one sample at these rates; the clean runs' largest step is 0.1°).  Three readers: in the loop with the demodulation, in its own thread, and in its own thread at high priority (`tp`).

| Stream | Reader | Runs | Result |
| :--- | :--- | :--- | :--- |
| 8.33 MS/s, one channel | in the loop / own thread | 20, 60, 60, 120 s | **loss** in all four |
| 8.33 MS/s | `tp` | 60 s, 180 s | clean, then **loss** (197 k lost, 435 k corrupted, 60 phase steps) |
| 7.81 MS/s | in the loop, `tp` | 20, 60, 180 s | clean, clean, then **loss** |
| 6.58 MS/s | in the loop, `tp` | 20, 60, 120 s | **loss** all three times |
| 5.00 MS/s | in the loop, `tp` | 20 s, 180 s | clean, then **loss** (20 phase steps) |
| 5 + 5 MS/s, two channels | in the loop, `tp` | 20 s, 30 s | **loss** |
| 13–17 MS/s, two channels | in the loop | 20 s | heavy loss (as specified) |
| **1.98 MS/s, one channel** | `tp` | 180 s | **clean**, peak backlog 8.3 k samples |
| **1 + 1 MS/s, two channels** | `tp` | 180 s | **clean**, peak backlog 13 k samples |

What a loss is: the stream slips (the tone resumes with a fixed phase offset; [raw samples](../results/) round two of them are in `results/s3_glitch_*.npz`).  They come every 10–60 s, in clusters, when the backlog reaches about 64 Ki samples, so the device's record FIFO is about 64 Ki samples and the host stalls longer than it covers: about 8 ms at 8.33 MS/s, 13 ms at 5 MS/s.  **Not every loss is reported**: the SDK flagged most as "corrupted" (some as "lost"), but four slips in the 120 s run at 8.33 MS/s and the slips at 6.58 MS/s and 5 + 5 MS/s came with zero lost and zero corrupted.  So the software must check the stream itself, not only `FDwfAnalogInStatusRecord`.  At ~2 MS/s the same FIFO covers 32 ms of stall, and the backlog never passed 13 k samples.

So on this host band-pass sampling cannot stream a long train reliably at any rate it needs (4.4 MS/s or more for the echo's zone), while ~2 MS/s in total can.  The lab PCs may differ (this laptop runs OneDrive and other background work), and a reader in C instead of Python might hold up better; S3 should be repeated on a lab PC before the decision is final.

**Proposed (after S3):**
* **v1, board as built: band-pass sampling in single buffers** (option A without streaming): one 32,768-sample buffer at 8.33 MS/s holds 3.9 ms, about 30 echoes at $t_E$ = 130 µs, at a measured ~4 dB folding cost; longer trains by delayed buffers (D) where needed.
* **Next AFE revision: both the two extra band-pass stages and the quadrature demodulator (B).**  The extra stages are worth having on either path: they bring 8 dB of gain and cut the band-pass sampling penalty to ~0.35 dB (measured 0.78 dB through the noisier loopback), and ahead of a mixer they limit the noise and image bandwidth.  B is what makes long trains stream: I and Q at 1 MS/s each (2 MS/s in total) streamed cleanly for 180 s, where every band-pass rate failed within minutes.  Its LO locks to the AD3's reference clock (Trigger IO 1).
* Every streamed acquisition checks itself (block phase of a known component, or at minimum the SDK's counts plus its own sample count) and repeats a scan that slipped.
* C (a separate ADC + RAM board) only if B cannot be made to work.  (Which of DigitalIO and DigitalOut wins on a shared pin is not in the SDK manual; S1 answers it, since the safe state holds the DIO pins with DigitalIO between sequences.)  This is the first decision in §6, and it shapes WP4 and the sequence validator (WP3), which must refuse a sequence whose acquisition does not fit the chosen path.

## 4. Technical risks to retire first (spikes, on the real AD3)

| | Question | Why it matters | How to answer it |
| :--- | :--- | :--- | :--- |
| **S1** | Can DigitalOut play the T/R frames (and the TR_GATE clamp edges) on time, from a 2,048-bit buffer? | It is the only way to switch T/R inside a sequence (F1). | A scheme that fits: SCLK as a free-running clock channel; SDI cycling a 16-bit pattern [TX byte, RX byte] in daisy-chain mode; CS a custom channel whose bit period is one 8-bit frame, low in the slot that carries the wanted byte.  At SCLK = 2 MHz a frame is 4 µs, a CS slot 4 µs, and 2,048 slots cover **8.2 ms** of sequence at 8 µs granularity (the TX frame then starts 4.6–12.6 µs before each pulse).  Prove it by capturing DIO0–2 with DigitalIn on the same AD3 and by watching the RX leakage switch on the scope. |
| **S2** | How long a sequence can W1 play? | The AM/PM envelopes are single buffers spanning the whole sequence: 16,384 points (config 0) at 0.5 µs resolution cover **8.2 ms**, i.e. ~60 echoes at $t_E$ = 130 µs; 4,096 points (config 1) cover 2 ms.  A water CPMG train in this magnet wants hundreds of echoes. | Options to try: amplitude- rather than length-calibrated pulses (coarser envelope); a periodic one-echo envelope with the 90° pulse and the first T/R state preloaded before the trigger and DigitalOut/AnalogOut started with a `Wait`; WaveForms AnalogOut *play* (streamed) mode.  Measure each for phase continuity and gaps. |
| **S3** *(first: F4; answered 2026-10-19 on the bench AD3, see F4)* | How long a receive window can CH1 record, and at what SNR cost? | One buffer at 25 MS/s is 0.66 ms (config 0) or 1.3 ms (config 1); record mode is specified at about 10 MS/s in total, below the 14.4 MS/s the 7.2 MHz receiver band needs without folding (computed cost of folding: F4's table).  This decides option A of F4. | Record CH1 at 125/N MS/s for N = 12–20 (10.4–6.25 MS/s), alone and with CH2: lost/corrupted counts over 10 s runs on the lab PC; for each rate the Nyquist zone that holds 17.71–18.85 MHz and the folded noise at $f_0$, computed from the receiver's response and measured with the receiver input terminated. |
| **S4** | How deterministic is the W1 → DigitalOut → CH1 trigger chain? | T/R frames and gradient gates must land at the same place every scan; PAP cancellation needs sub-ns repeatability (the existing code already corrects the residual). | Repeat a short sequence 1,000 times; histogram the DIO edge positions (DigitalIn) and the 180° pulse phase (CH1). |

S1–S3 decide the size of the first release: if they come out badly, v1 is limited to **short sequences** (Hahn echo, inversion recovery, nutation, CPMG of a few tens of echoes), which already cover most of the course's labs.

## 5. Work packages

Sizes are rough person-days for one engineer who knows Python and has the hardware on the bench.

| WP | Deliverable | Contents | Depends on | Size |
| :--- | :--- | :--- | :--- | :---: |
| **WP0** | spike results (§4) | S1–S4 scripts and a short report | an AD3 for S1 (DigitalIn capture), S2, S3, S4 (W1 → CH1 through an attenuator); the built boards only for S1's RX-leakage check | 3–5 |
| **WP1** | device layer + safe state | open/close, buffer-configuration choice, V+ = 5.0 V on (current monitored), DIO map as one table, safe state driven first (GRAD_EN = 0, IDLE_CLAMP = 0, W1/W2 idle at 0 V, T/R in RX-safe), the same on close and on exceptions, single-owner lock (the WaveForms GUI and Python cannot both hold the device) | — | 2–3 |
| **WP2** | T/R switch driver | `ADGS5412` command encoding (address and daisy-chain modes), power-up wait and mode entry, a scheduled-frame compiler (S1's scheme), a DigitalIn self-test of the frames | WP0 (S1), WP1 | 3–5 |
| **WP3** | sequence model + compiler + validator | one description of a sequence (pulses with phase/amplitude/length, delays, acquisition windows, gradient lobes, phase cycle) compiled into W1 envelopes, T/R frames, W2 set-points and DIO gates; a validator that refuses what the hardware cannot do: T/R frame lead < $t_{ON}$ + margin, receiver open during TX, TX duty cycle and peak power (THS3092 limits, §9.3), gradient duty, buffer budgets | WP2 | 5–8 |
| **WP4** *(high priority: F4)* | acquisition | CH1 (and CH2) set-up, range, trigger from W1; single-buffer mode for short sequences; **record mode with streaming demodulation** (option A of F4: per-magnet choice of 125/N, digital mixing and decimation to ~1 MS/s complex as samples arrive, echo windows kept, lost/corrupted samples fail the scan); the two-channel I/Q path of option B when that board exists; scan averaging; metadata of what was actually set (`...Get` of every rate) | WP0 (S3), WP1 | 5–7 |
| **WP5** | signal processing | port PAP, re-alignment, IQ demodulation, matched filter (echoes here are ~µs wide: the field spread is hundreds of kHz) and fits; add CYCLOPS/EXORCYCLE phase cycles; T1, T2 and diffusion fits with uncertainties | WP4 | 3–4 |
| **WP6** | calibrations and experiments | $f_0$ search and drift tracking (NdFeB: about −0.12 %/K, i.e. ~22 kHz/K at 18.3 MHz), nutation ($T_{90}$/amplitude), Hahn echo, CPMG T2, inversion/saturation recovery T1, receiver gain and noise check; each as a function returning a result object | WP3–WP5 | 6–10 |
| **WP7** | gradient interface | W2 set-point scaling (0.90 A/V, 4.49 A cap), GRAD_EN/IDLE_CLAMP timing (bootstrap precharge), CH2 current capture and a check against the set-point, duty and thermal limits, PGSE sequence | WP3 (F2/F3 fixed 2026-10-19) | 4–6 |
| **WP8** | user interface | a small Python package (`nmr_ad3/` instead of one file), a command line for the common runs, Jupyter notebooks per lab, a data format (HDF5 or `.npz` + JSON: raw data, sequence, calibrations, versions) | WP6 | 5–8 |
| **WP9** | tests | a mock DWF backend so CI runs with no hardware, synthetic data from MRSpinDynamics through the receiver model, hardware-in-the-loop tests (W1 → attenuator → CH1 loopback, DigitalIn capture of the T/R frames, a water-sample acceptance run) | WP1 onward | 4–6 |
| **WP10** | lab documentation | the HW0–HW7 labs of `AD3_NMR_Feasibility_Analysis.md` §4 rewritten for the rev-3 hardware and the new API | WP8 | 4–6 |

**Total:** about 42–67 person-days.  WP7 no longer waits on a logic fix (made in the design 2026-10-19); bench work on the AFE and probe waits only on the boards being built.  Without them, WP0 (on a bare AD3), WP1, WP3's compiler and validator, WP5 and WP9's mock backend can all proceed.

### Milestones

1. **M0 — de-risked** (WP0, WP1): the four spikes answered, the device opens into a safe state, **and the acquisition path of F4 chosen**.  This fixes the sequence-length limits for everything after it.
2. **M1 — first echo** (WP2, WP3 for short sequences, WP4 single-buffer, WP5): $f_0$ found, $T_{90}$ calibrated, a Hahn echo from water.
3. **M2 — relaxometry** (WP6, WP8 core, WP9): T1 and T2 with averaging, saved data, notebooks; long CPMG trains if S2/S3 allow.
4. **M3 — gradient** (WP7, on the corrected boards): current pulses verified on CH2, then PGSE diffusion.
5. **M4 — course release** (WP10, WP9 complete): labs, CI, a tagged version.

## 6. Decisions to make

1. **Acquisition path (F4), high priority:** after S3, band-pass sampling in single buffers for v1 (about 30 echoes per scan, ~4 dB), and in the next AFE revision the two extra band-pass stages (~0.35 dB) *and* the quadrature demodulator, because only ~2 MS/s streamed reliably on the bench laptop?  To confirm on a lab PC before committing.  S3 measures A.  With A or B, long CPMG trains are in v1 provided the transmit side (S2) also extends.
2. **Transmit envelope for long trains (S2)**: a periodic one-echo envelope or AnalogOut play mode, whichever keeps carrier phase across the train.
3. **T/R readback (F1)**: F2 and F3 are fixed and the RX clamp is on its own DIO; the switch's SDO still reaches only a pull-up, so its state cannot be read back.  A reverse isolator channel for it (a different isolator: the `ISO7740`'s four forward channels are all in use) is the remaining board change.
4. **Is PGSE worth building?**  Check against MRSpinDynamics first: the magnet's own field spread across the sample implies a large static background gradient, which a pulsed gradient of ~0.1–0.4 T/m has to compete with.
5. **Interface style**: notebooks plus a Python API (smallest), or also a GUI.
6. **Platform and versions**: the lab PCs' OS, the pinned WaveForms runtime (the feasibility tests used 3.25.1), Python version.
