# Software Interface: Scope of Work (rev-3 hardware)

**Status:** scoping, 2026-10-19; brought up to date the same day with the board fixes (F2 and F3 fixed in the design, the RX clamp on DIO10, the `AD8410A` sense amplifier; the boards are designed, not yet built).  Nothing here is built yet; the existing `nmr_ad3.py` / `test_cpmg_loopback.py` were written for the 4.3 MHz EECS 397 board with a W1 → CH1 loopback, before the rev-3 AFE, probe and magnet existed.

The software interface is everything between a student's Python session and the rev-3 hardware: the Analog Discovery 3 (AD3, WaveForms SDK), the AFE board behind the BNC adapter, the main and aux probe boards, and the 18.29 MHz Halbach magnet.  This document lists what the hardware asks of the software, what already exists, three hardware findings that block or shape it, the technical risks to retire first, and the work packages with rough sizes and an order.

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

## 4. Technical risks to retire first (spikes, on the real AD3)

| | Question | Why it matters | How to answer it |
| :--- | :--- | :--- | :--- |
| **S1** | Can DigitalOut play the T/R frames (and the TR_GATE clamp edges) on time, from a 2,048-bit buffer? | It is the only way to switch T/R inside a sequence (F1). | A scheme that fits: SCLK as a free-running clock channel; SDI cycling a 16-bit pattern [TX byte, RX byte] in daisy-chain mode; CS a custom channel whose bit period is one 8-bit frame, low in the slot that carries the wanted byte.  At SCLK = 2 MHz a frame is 4 µs, a CS slot 4 µs, and 2,048 slots cover **8.2 ms** of sequence at 8 µs granularity (the TX frame then starts 4.6–12.6 µs before each pulse).  Prove it by capturing DIO0–2 with DigitalIn on the same AD3 and by watching the RX leakage switch on the scope. |
| **S2** | How long a sequence can W1 play? | The AM/PM envelopes are single buffers spanning the whole sequence: 16,384 points (config 0) at 0.5 µs resolution cover **8.2 ms**, i.e. ~60 echoes at $t_E$ = 130 µs; 4,096 points (config 1) cover 2 ms.  A water CPMG train in this magnet wants hundreds of echoes. | Options to try: amplitude- rather than length-calibrated pulses (coarser envelope); a periodic one-echo envelope with the 90° pulse and the first T/R state preloaded before the trigger and DigitalOut/AnalogOut started with a `Wait`; WaveForms AnalogOut *play* (streamed) mode.  Measure each for phase continuity and gaps. |
| **S3** | How long a receive window can CH1 record? | Band-pass sampling at **25 MS/s, decimate** puts 15.1–22.3 MHz in one Nyquist zone (12.5–25 MHz) with no noise folding; one buffer is then 16,384 samples = 0.66 ms (config 0) or 32,768 = 1.3 ms (config 1).  Longer trains need record (streamed) mode, whose sustained rate over USB is unknown at 25 MS/s; below 14.4 MS/s the 7.2 MHz-wide receiver band folds onto itself (≈ +7.6 dB noise at 2.5 MS/s). | Measure record-mode throughput and sample loss at 25, 12.5, 6.25 and 2.5 MS/s; quantify the SNR cost of each; try delayed single-buffer windows (`TriggerPosition`) to grab chosen echoes. |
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
| **WP4** | acquisition | CH1 (and CH2) set-up: 25 MS/s decimate band-pass sampling, range, trigger from W1, single-buffer and (per S3) record mode, scan averaging, metadata of what was actually set (`...Get` of every rate) | WP0 (S3), WP1 | 3–5 |
| **WP5** | signal processing | port PAP, re-alignment, IQ demodulation, matched filter (echoes here are ~µs wide: the field spread is hundreds of kHz) and fits; add CYCLOPS/EXORCYCLE phase cycles; T1, T2 and diffusion fits with uncertainties | WP4 | 3–4 |
| **WP6** | calibrations and experiments | $f_0$ search and drift tracking (NdFeB: about −0.12 %/K, i.e. ~22 kHz/K at 18.3 MHz), nutation ($T_{90}$/amplitude), Hahn echo, CPMG T2, inversion/saturation recovery T1, receiver gain and noise check; each as a function returning a result object | WP3–WP5 | 6–10 |
| **WP7** | gradient interface | W2 set-point scaling (0.90 A/V, 4.49 A cap), GRAD_EN/IDLE_CLAMP timing (bootstrap precharge), CH2 current capture and a check against the set-point, duty and thermal limits, PGSE sequence | WP3 (F2/F3 fixed 2026-10-19) | 4–6 |
| **WP8** | user interface | a small Python package (`nmr_ad3/` instead of one file), a command line for the common runs, Jupyter notebooks per lab, a data format (HDF5 or `.npz` + JSON: raw data, sequence, calibrations, versions) | WP6 | 5–8 |
| **WP9** | tests | a mock DWF backend so CI runs with no hardware, synthetic data from MRSpinDynamics through the receiver model, hardware-in-the-loop tests (W1 → attenuator → CH1 loopback, DigitalIn capture of the T/R frames, a water-sample acceptance run) | WP1 onward | 4–6 |
| **WP10** | lab documentation | the HW0–HW7 labs of `AD3_NMR_Feasibility_Analysis.md` §4 rewritten for the rev-3 hardware and the new API | WP8 | 4–6 |

**Total:** about 40–65 person-days.  WP7 no longer waits on a logic fix (made in the design 2026-10-19); bench work on the AFE and probe waits only on the boards being built.  Without them, WP0 (on a bare AD3), WP1, WP3's compiler and validator, WP5 and WP9's mock backend can all proceed.

### Milestones

1. **M0 — de-risked** (WP0, WP1): the four spikes answered, the device opens into a safe state.  This fixes the sequence-length limits for everything after it.
2. **M1 — first echo** (WP2, WP3 for short sequences, WP4 single-buffer, WP5): $f_0$ found, $T_{90}$ calibrated, a Hahn echo from water.
3. **M2 — relaxometry** (WP6, WP8 core, WP9): T1 and T2 with averaging, saved data, notebooks; long CPMG trains if S2/S3 allow.
4. **M3 — gradient** (WP7, on the corrected boards): current pulses verified on CH2, then PGSE diffusion.
5. **M4 — course release** (WP10, WP9 complete): labs, CI, a tagged version.

## 6. Decisions to make

1. **Long CPMG trains in v1, or short sequences first?**  Depends on S2/S3; short sequences first is the low-risk path.
2. **Acquisition rate for long trains**: 25 MS/s (no folding; needs record mode to keep up) against a lower rate with a known SNR cost.
3. **T/R readback (F1)**: F2 and F3 are fixed and the RX clamp is on its own DIO; the switch's SDO still reaches only a pull-up, so its state cannot be read back.  A reverse isolator channel for it (a different isolator: the `ISO7740`'s four forward channels are all in use) is the remaining board change.
4. **Is PGSE worth building?**  Check against MRSpinDynamics first: the magnet's own field spread across the sample implies a large static background gradient, which a pulsed gradient of ~0.1–0.4 T/m has to compete with.
5. **Interface style**: notebooks plus a Python API (smallest), or also a GUI.
6. **Platform and versions**: the lab PCs' OS, the pinned WaveForms runtime (the feasibility tests used 3.25.1), Python version.
