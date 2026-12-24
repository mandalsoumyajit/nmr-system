# Preparation + CPMG acquisition sequences: the plan

**Status:** plan, 2026-10-20.  Items 1–3 of the order of work (§9) are built and bench-tested, the same day (§10–§12): the gate as a program, PGSE-CPMG, and the split segments with T1 by inversion and saturation recovery, T2–T2 exchange and PGSTE-CPMG.  It extends the bench-tested CPMG experiment ([nmr_ad3/cpmg.py](../nmr_ad3/cpmg.py), [architecture report](CPMG_Software_Architecture.html), Software scope §3 F4) from one fixed sequence to a preparation segment (T1, diffusion, exchange) followed by CPMG acquisition.  Part of WP3 (the sequence model), WP6 (the experiments) and WP7 (gradients) of the [Software scope](Software_Interface_Scope.md).

## 1. What the CPMG of today assumes

* **One periodic carrier pattern.**  W1's carrier node plays ONE period P = tE at 125 MS/s, with a 90° slot centred at P/4 and a 180° slot at 3P/4; f_TX is rounded to whole cycles per period.
* **A uniform AM gate**, two cells per period over the whole run.  Configuration 0 holds 2,048 AM points, so a run is at most 1,023 periods (configuration 5's 4,095 cannot stream: its 8 Ki AnalogIn buffer).
* **Periodic T/R frames.**  DigitalOut plays one period of ADGS5412 frames, looping: a TX frame before each 180° slot, an RX frame after it.  A one-shot TX pre-frame before the run puts the switch in TX for the first period's 90°.
* **A per-scan phase reference** from the first 180°s, with the record started by the PC trigger that starts W1 and DigitalOut.

A preparation breaks the first three: delays that are not multiples of tE, or seconds long; gradient lobes; pulses outside the CPMG's phase scheme.

## 2. Coherence domains

A boundary where the magnetization is stored along z (an inversion, a saturation, the storage pulse of a stimulated echo) needs **no RF phase relation across it**: only what happens between such boundaries must be phase-locked.  So a sequence is a list of **coherent segments** separated by **z-storage gaps**, and the last segment is the CPMG acquisition.

| Experiment | Segments | Gap |
| :--- | :--- | :--- |
| IR-CPMG (T1) | [180°] · τ · [90°-CPMG] | τ, 1 ms – 10 s |
| SR-CPMG (T1) | [90° comb, or 90° + spoiler lobe] · τ · [90°-CPMG] | τ |
| PGSE-CPMG (D, Hahn) | ONE segment: 90°, lobe, 180°, lobe, echo, CPMG | none |
| PGSTE-CPMG (D, long Δ) | [90°, lobe, 90°] · Δ · [90°, lobe, echo, CPMG] | Δ (T1-limited) |
| T2–T2 exchange | [90°, CPMG n₁, 90° store] · t_mix · [90°-CPMG] | t_mix |
| T1–T2, D–T2 maps | the above, swept over τ or b | |

## 3. Two ways to host a preparation

### 3.1 On the CPMG grid, inside the acquisition run

The gate becomes a per-cell program (any cell 0, ±1 or an amplitude) instead of a fixed pattern.  Pulses sit in the pattern's slots, so delays are quantised to tE/2.

**Only the 180° slot can carry an extra pulse.**  The T/R pattern is periodic: in every period the switch goes to TX before the 180° slot and back to RX after it, and the 90° slot falls in RX in every period but the first, where the pre-frame put the switch in TX.  A pulse there would not reach the coil (SW1/SW2 open).  Closing all four switches through the whole run would put the transmitter's idle noise on the match during the echoes.  So **an excitation can only open a segment**, and an on-grid preparation can only add refocusing (180°-slot) pulses and closed periods.

* **PGSE-CPMG fits.**  The 90° at P/4 of period 0, the PGSE 180° in the 180° slot of period m, so τ₁ = (m + ½)·tE; the PGSE echo then lands at P/4 of period 2m + 1, exactly where a CPMG echo cell is, and the train continues.  At the gradient's limit (4.49 A × 90.5 mT/m/A ≈ 0.41 T/m), δ = 2 ms and Δ = 20 ms give bD ≈ 2 for water; that uses ~160 periods and leaves ~860 echoes in configuration 0.
* **IR and SR do not fit** (their excitation comes after the preparation): they are split segments (§3.2), whatever their τ.

### 3.2 Split segments with a device-timed gap

The preparation is its own W1 run (its own pattern and gate, run once, opened by its own pre-frame), and W1 is reloaded with the acquisition while a **timer** counts the gap; the timer's start triggers W1, DigitalOut and AnalogIn together.

* The timer: W2 with `FDwfAnalogOutWaitSet(τ)`, armed on the first PC trigger, with the others on `trigsrcAnalogOut2`.  W2 is free in IR/SR; when the gradients need it (PGSTE), a DigitalIn detector triggered by a DigitalOut edge on a spare DIO line.
* The record starts with the acquisition, and keeps its per-scan reference from the 180°s, which already absorbs the random start phase.
* The cost: a minimum gap equal to W1's reload time (16 Ki carrier points + gate + DigitalOut), estimated 5–20 ms; to be measured (§7, S5).  Shorter IR delays are not available unless that reload time can be hidden.

## 4. Gradients (WP7)

* **W2** (current set-point, 0.90 A/V, 4.49 A cap): one custom waveform over the preparation (16 Ki points over 20 ms = 1.2 µs resolution), run once, idle 0 V.
* **GRAD_EN / IDLE_CLAMP** (DIO8/9): DigitalOut pulse-type channels (initial delay + repetition count) beside the four custom T/R channels in the same run.  PGSE's two lobes are spaced exactly τ₁, so "repeat 2 at period τ₁" encodes them; likewise the clamp's precharge (0.5 ms before each lobe) and release (lobe + 350 µs).
* **Validator:** current ≤ 4.49 A; gradient duty and thermal limits; an eddy-settling time from the last lobe to the first echo window; b = γ²G²δ²(Δ − δ/3) computed and reported.
* **Current check:** a calibration scan records CH2 (the AD8410A sense output) with CH1 at 125/22 over the preparation only; normal scans stay one channel at 125/15.

## 5. Phase cycling from coherence pathways

Each sequence declares its wanted coherence pathway (orders p after each pulse, starting at 0 and detected at −1), and each echo has its own: for CPMG echo k, the excitation creates p = −(−1)^k and every refocusing pulse flips it.  A pulse of phase φ that changes the order by Δp adds −Δp·φ, so the receiver phase of a cycle step follows as φ_rx = −Σ Δpᵢ φᵢ (up to a constant the autophase removes).  The validator enumerates every pathway through the pulses before an echo and checks that the cycle keeps the wanted one and cancels every other that refocuses there, plus two pseudo-pathways: an instrumental offset (no phase dependence) and W1's AM leak of the muted 90° slot (it follows the 90°'s *pattern* phase but not its gate sign).  The AM-leak rule stays: a 180° inversion of a pulse goes in its gate sign, never in the pattern.

## 6. Processing and results

An experiment is a sweep: preparation values (τ or b) × scans × echoes → a 2D array; the CPMG processing per point is unchanged.  On top: T1 (IR: S₀(1 − 2e^(−τ/T1)) on the first echoes or the train's sum), D, and later 2D inversions (T1–T2, D–T2, T2–T2).  Synthetic mode extends: the gate writes A(1 − 2e^(−τ/T1)) or A·e^(−bD) into the echo cells, so each fit is tested end to end through the real AD3 before there are spins.

## 7. Unknowns, to settle on the bench first

| | Question | Decides |
| :--- | :--- | :--- |
| **S5** *(answered, §12)* | W2's wait as the trigger for W1, DigitalOut and AnalogIn (`trigsrcAnalogOut2`); W1's reload time while W2 waits; the gap's jitter (DigitalIn capture) | split segments: IR, SR, PGSTE, T2–T2 |
| **S6** *(answered, §11)* | DigitalOut pulse-type channels (delay, repetition) beside the custom T/R channels; their timing against W1 | GRAD_EN / IDLE_CLAMP |
| **S7** *(not needed, §11: W2 holds a DC set-point)* | W2's start latency against W1 (DigitalOut's is 112 ns); a lobe on W2's loopback (AnalogIn channel 5) | gradient timing |
| **S9** *(answered, §12)* | DigitalOut as the gap's timer, freeing W2: a channel's start delay (`FDwfDigitalOutDividerInitSet`), and DigitalIn's detector (`trigsrcDetectorDigitalIn`) on a DigitalOut edge as the trigger for W1 and AnalogIn | PGSTE |
| **S8** *(optional)* | Streaming the AM gate (play mode, ~15 kS/s at two cells per period) alongside the 8.33 MS/s record | removes the 2(N+1) ≤ 2,048 budget: long on-grid preparations and > 1,023 echoes |

## 8. Code shape

* `pathways.py`: echo times and receiver phases from a declared pathway; the cycle check.
* `sequence.py`: events (pulse, delay, gradient lobe, z-store boundary, CPMG acquisition) grouped into segments.
* `compile.py`: segment → W1 pattern + gate program, W2 waveform, DigitalOut (T/R + gradient channels); the chaining plan (triggers, waits, reload); the validator.  Today's `cpmg.py` compiler becomes the acquisition-segment compiler.
* `experiments.py`: `cpmg`, `ir_cpmg(taus)`, `sr_cpmg`, `pgse_cpmg(b or G)`, `pgste_cpmg`, `t2t2`, each returning a result with its fit.
* The mock grows W2's wait and trigger, DigitalOut pulse channels and W2 custom waveforms.

## 9. Order of work

1. **The gate as a per-cell program, and the pathway-based cycle check** (no new hardware question): the CPMG compiled from a list of slot pulses, echo times and receiver phases derived from the pathway, the validator's cycle check; the first on-grid preparation, a Hahn-echo delay before the train (τ₁ = (m + ½)·tE, PGSE without its lobes), tested with synthetic echoes on the mock and the bench loopback.
2. PGSE-CPMG: the gradient lobes on W2 and DIO8/9 (S6, S7), testable with synthetic echoes and W2's loopback.
3. S5, then split segments: IR, SR, PGSTE, T2–T2, and the sweeps and fits of §6.
4. S8 if it looks promising.

## 10. Item 1, as built (2026-10-20)

* **The gate is a program** ([nmr_ad3/cpmg.py](../nmr_ad3/cpmg.py)): `gate_program` lists the run's slot pulses (`SlotPulse`: period, slot, role, gate value), and the gate, the pulse list, the echo positions and the fit's echo times all come from it.  `program_problems` refuses what the periodic T/R frames cannot give: a pulse in a 90° slot after period 0 (the switch is in RX there), two pulses in one cell.
* **The receiver phase comes from the pathway** ([nmr_ad3/pathways.py](../nmr_ad3/pathways.py)): each cycle step's is the first echo's −Σ Δp φ, which reproduces the rule written by hand before for every cycle.  `CPMGSequence.cycle_check` runs the pathway check on the first three echoes: every pathway from the excitation that refocuses inside the echo window (the stimulated ones through p = 0 included: 1, 4 and 12 of them at echoes 2–4) must survive whole, and an instrumental offset and W1's AM leak of the muted 90° slot should cancel.  `compile_cpmg` refuses a cycle that loses signal and warns of one that keeps the offset or the leak; the hand-written no-PAP warning is now derived.
* **The first on-grid preparation, a Hahn delay** (`hahn_periods = m`): the first 180° in period m, so τ₁ = (m + ½)·tE, its echo at P/4 of period 2m + 1, and the CPMG train from there; it costs 2m cells of the gate budget.  This is PGSE-CPMG's timing without its lobes (item 2 adds them).
* **Bench** ([spikes/hahn_cpmg_bench.py](../spikes/hahn_cpmg_bench.py), [results](../results/hahn_cpmg_bench.json); W1 → CH1, synthetic echoes at 0.5 of the 90° with T2 = 20 ms, 300 echoes, PAP × CYCLOPS, 8 scans):

  | m | First echo | First echo | A·e^(−t/T2) | T2 fitted |
  | :---: | :---: | :---: | :---: | :---: |
  | 0 | 0.130 ms | 109.5 mV | 109.6 mV | 19.89 ± 0.01 ms |
  | 10 | 2.731 ms | 96.3 mV | 96.3 mV | 19.88 ± 0.02 ms |
  | 40 | 10.534 ms | 65.2 mV | 65.2 mV | 19.85 ± 0.02 ms |

  The fitted amplitude at t = 0 is the same for all three (110.3–110.8 mV), so the delayed echo times are right; the pulse check passed in every scan, the delayed 180° included; T2 is 0.5 % short, W1's small-depth AM as before (Software scope F4).

## 11. Item 2, as built (2026-10-20): PGSE-CPMG

* **W2 holds a DC set-point** for the whole scan, I / 0.90 V (`program_w2`): GRAD_EN alone gates the current, so the set-point needs no timing and S7 is not needed.  Read back on W2's on-device loopback (AnalogIn channel 5): 4.444 V for 4.444 V programmed, 4.00 A.
* **S6, measured:** a custom DigitalOut channel can have its own divider and a repetition count (`FDwfDigitalOutRepetitionSet`) beside the looping T/R channels in the same run; it plays its pattern that many times and then **holds its first bit until the run ends** (then the idle level; first recorded here as "its last bit", which IDLE_CLAMP's pattern, 1 at both ends, could not tell apart; corrected by S9, §12).  A pulse-type channel set to two repetitions gave one pulse, so the gradient lines are custom channels.  The mock follows this.
* **The lobes** (`GradientLobes`: current, δ, start, settle; `GradientProgram`): GRAD_EN and IDLE_CLAMP are each ONE τ₁-long pattern played twice, on a divider that divides τ₁ exactly (≤ 2,048 bits, ~10 µs per bit at τ₁ = 21 ms), so lobe 2 starts exactly τ₁ after lobe 1, at the same offset from the 180° as lobe 1 from the 90°, and the two lobes are identical by construction.  IDLE_CLAMP is high from the run's start to lobe 1 (the precharge), low for each lobe and its 350 µs discharge, high between and after; DigitalIO releases DIO8/9 to DigitalOut with the T/R lines.
* **Validator:** I ≤ 4.49 A; ≥ 0.5 ms of precharge before each lobe; each lobe's current discharged and `settle_s` clear before the 180° and before the PGSE echo's window; the lobe inside τ₁; a warning when a lobe is barely longer than its ramp; gradient duty ≤ `max_gradient_duty` (provisional 1 % of the repetition time).  It refused the bench script's own first try (two 2 ms lobes every 0.3 s, 1.3 %).
* **b:** the current is a trapezoid (up at 12 V over 100 µH, down at −15.3 V), δ_eff = its area / I, Δ = τ₁, G = I × 89.42 mT/m/A, b = γ²G²δ_eff²(Δ − δ_eff/3).  At 4 A, δ = 2 ms, Δ = 20.87 ms: b = 7.4 × 10⁸ s/m², bD = 1.7 for water.  The coil efficiency and the ramp model are nominal: WP6 calibrates b against water's D.
* **The experiment:** `run_pgse(ad3, params, currents)` runs one CPMG per current (0 for none, same timing) and fits S(b) = S₀ e^(−bD), S being the mean of each train's first 10 phased echoes.  Every point shares the echo times, so the T2 decay is common and S₀ absorbs it.
* **Bench** ([spikes/pgse_bench.py](../spikes/pgse_bench.py), [results](../results/pgse_bench.json); W1 → CH1, nothing on the header, synthetic echoes falling by e^(−t/T2) with T2 = 50 ms and by e^(−bD) with D = 2.3 × 10⁻⁹ m²/s, hahn_periods = 160, 300 echoes):
    - GRAD_EN on the real pins (DigitalIn, 5 µs samples): 0.595–2.600 and 21.470–23.475 ms for 0.596–2.599 and 21.468–23.472 programmed; IDLE_CLAMP high from the start, low over each lobe and its 0.36 ms discharge, then held high to the run's end (S6); all lines back at their safe levels after the scan.
    - Five currents, 0–4.4 A (b up to 8.95 × 10⁸ s/m²): **D = 2.308 ± 0.007 × 10⁻⁹ m²/s** for 2.300 programmed; every point within 0.2 mV of S₀ e^(−bD); every pulse check passed.
    - Found on the way: estimating S as each point's T2-fit amplitude at t = 0 gave 2.358 × 10⁻⁹.  The high-b synthetic echoes run down to gate values of 0.03–0.01, where W1's AM is not linear (Software scope F4), which biased those points' T2 fits long (51–57 ms for 50) and their extrapolation back from t = 42 ms low.  Real echoes have no such floor, but the first-echoes estimator is the better one anyway: it extrapolates nothing.

## 12. Item 3, as built (2026-10-20): split segments and T1

* **S5, measured** ([spikes/s5_chain_bench.py](../spikes/s5_chain_bench.py), [results](../results/s5_chain_bench.json)): W2 armed on the PC trigger with `FDwfAnalogOutWaitSet(τ)` starts its run τ later, and that start (`trigsrcAnalogOut2`) starts a W1 and a DigitalOut armed on it **0.15 µs after τ, the same every time** (spread 0.24 µs, two samples of the record that measured it), for τ from 5 to 50 ms.  The host re-armed W1 3–7 ms after the trigger; at τ = 3 ms one second segment in 10 was missed, at 2 ms five.
* **The split sequence** ([nmr_ad3/prep.py](../nmr_ad3/prep.py); `cpmg.acquire_scan(..., prep=)`): before the PC trigger, the TX pre-frame, then the acquisition's T/R frames and its record armed on W2's start; the preparation's W1 run and W2's wait armed on the PC trigger.  The switch therefore stays in TX through the preparation, and only W1 is reloaded inside the gap, by the host, as soon as the preparation has played.  A reload that ends less than `margin_s` (1 ms) before the gap does is refused (`SegmentError`) and the scan repeated; the mock measures that on its own clock, since its reload takes real time the device would not.  τ runs from the centre of the preparation's last pulse to the centre of the acquisition's 90°; the gap must be at least the preparation plus `min_gap_s` (6 ms, from the reload's timing below).  W2 is the timer, so a split acquisition carries no gradient lobes (PGSTE, below, moves the timer to DigitalOut).
* **The preparations** are slot pulses of the acquisition's own carrier pattern, gated to just themselves: inversion, the 180° slot of one period; saturation, the 90° slot of six periods spaced 13, 10, 7, 5 and 3 tE apart (spacings that all differ, so that no pair refocuses into an echo).  No receiving happens in a preparation, so the 90° slot is usable in any of its periods.
* **T1** (`run_t1`): one CPMG per τ, the longest first; every point is integrated with that point's matched-filter template and phased on its phase, so inverted points keep their sign; S(τ) = S∞ + A e^(−τ/T1), and −A/S∞ reports the preparation's efficiency (2 for an inversion, 1 for a saturation).  Synthetic mode scales the echoes by the programmed recovery.
* **Found: a template estimated from weak echoes biases the amplitude high.**  The matched filter divides by the template's peak, and the peak of a noisy template is high: at 5 mV echoes in 2 mV of noise per sample the amplitude read +9 % (+19 % at 5 mV of noise), while the T2 fit, which only sees the shape, is unaffected.  The sweeps (`run_t1`, `run_pgse`) now integrate every point with their strongest point's template, which is unbiased (`tests/test_prep.py`); a single experiment at low SNR still estimates its own (open: §13).  The first version of the fixed template was silently replaced by the point's own; the test that caught it is kept.
* **Found: a record started by W2 starts about 140 ns earlier against W1** than one started by the PC trigger (pulse centres 129–235 ns late against −13–99 ns, eight scans each; the scatter is the start jitter); the pulse check expects it (`SPLIT_RECORD_LEAD_S`) and the mock models it.
* **Bench** ([spikes/t1_bench.py](../spikes/t1_bench.py), [results](../results/t1_bench.json); W1 → CH1, synthetic echoes at 0.5 of the 90° with T2 = 50 ms, scaled for T1 = 250 ms; τ from 12 ms to 1.2 s; PAP, 4 scans per point):

  | Preparation | T1 fitted | −A/S∞ | W1 re-armed after the trigger | Streams / pulse checks |
  | :--- | :---: | :---: | :---: | :---: |
  | Inversion | 250.5 ± 0.3 ms | 1.999 | 4.0–6.4 ms | all whole first time / all pass |
  | Saturation | 251.6 ± 0.6 ms | 1.000 | 9.9–17.0 ms (after the 5 ms comb) | all whole first time / all pass |

  On the mock, six noise seeds each give 249.9 ± 0.5 ms (saturation) and 250.0 ± 0.3 ms (inversion), with the reported errors matching the scatter.  The saturation sweep's 0.6 % is in the synthetic echoes' smallest gate values, where W1's AM is not linear (Software scope F4).

* **On water (2026-12-24)**: T1 = 2.40 ± 0.02 s by inversion and 2.52 ± 0.04 s by saturation ([bring-up record](../measurements/v1_bringup/README.md)).  Real spins needed four things that the bench, which has none, could not show:
  * *Recovery before every scan.*  A sweep waited between the scans of a delay but not before its first, nor before a scan that was repeated.  `cpmg.wait_ready` now holds the time on the open device.  With the same wait before every preparation (`recovery_s`), S(τ) stays one exponential however short that wait is.
  * *A gap longer than 10 s*: the record's time-out now includes the gap.
  * *The whole train* (`train_weighted`), summed with the weights e^(−t/T2), and several `passes` in alternating order, so that a steady drift cancels.
  * *The transmitter's leak* (`project_leak`): the signal is read along the leak's direction, where the scans' phase errors do not show (`along_leak`).

### The reload: what limits the shortest gap

The host's part of a split scan, from the PC trigger to W1 re-armed with the acquisition, measured on the bench AD3 with a whole-run inversion preparation and a 100-echo acquisition (16,256 carrier points + 202 gate points; median of 10):

| Step | Time |
| :--- | :---: |
| `FDwfDeviceTriggerPC` returns | 0.11 ms |
| Polling W1 until the preparation is done (each status call ~0.12 ms over USB, so one poll for a short preparation) | 0.23 ms |
| Reloading W1: the carrier pattern, the gate, the run, armed on the gap's end | 2.83 ms (2.65–3.22) |
| **Trigger to W1 re-armed** | **3.20 ms (3.01–3.55)** |

The reload is 1.6 ms when the USB bus is quiet; here it shares the bus with the armed record's reader thread.  Two changes took the total down from 4.0–6.4 ms: the payload is converted to ctypes arrays once, before the trigger (element by element it cost ~1 ms), and the wait for the preparation polls without sleeping (`cpmg._poll_until`).  [spikes/split_gap_bench.py](../spikes/split_gap_bench.py) ([results](../results/split_gap_bench.json)) then swept the gap with the minimum-gap rule off: a 6.06 ms gap was re-armed in time 10 of 10 scans, 4.06 ms 7 of 10, 3.06 ms and shorter none.  `min_gap_s` is therefore 6 ms after the preparation ends; a preparation shorter than that (the 180 at τ < ~6 ms) belongs on the CPMG grid instead (§3.1), where it costs gate points but no reload.  The T2–T2 and PGSTE sweeps below re-armed W1 3.3–7.1 ms after the trigger, plus their preparations' own length.

### T2–T2 exchange

* **The preparation** (`Preparation("t2_store", t_mix, n1=...)`): the 90° and n₁ 180° slots of the acquisition's own grid, then the storing 90° in the 90° slot of period n₁ (the n₁-th echo), as one W1 run with the switch held in TX; t_mix runs from the storing pulse to the acquisition's 90°.
* **The first phase cycle that reaches into a preparation**: the storing pulse's sign alternates with the receiver (two preparation steps, each under the acquisition's whole cycle; `PrepSegment.n_steps`, `receiver_deg`), so the magnetization that recovers by T1 during t_mix, which the storing pulse does not set, cancels.  `run_cpmg` needs n_scans to be a whole number of both cycles.
* **`run_t2t2`**: one acquisition per n₁, the shortest first, all integrated with its template and on its phase; the matrix (n₁ × acquisition echo), T2 from the first train's decay over n₁ tE and from the acquisition's own fit, and `separable`, the leading singular value's share of the matrix's energy (1 for no exchange; a 2D inverse Laplace transform is the next step on real samples).
* **Bench** ([spikes/t2t2_bench.py](../spikes/t2t2_bench.py), [results](../results/t2t2_bench.json); synthetic echoes scaled per step as a sample with no exchange would scale them, T2 = 50 ms, T1 = 250 ms, t_mix = 50 ms, so 18 % of the signal recovers in t_mix and must cancel; n₁ = 1 to 150, 200 acquisition echoes, PAP × 2): T2 = 49.87 ± 0.18 ms from the first train and 49.76 ± 0.08 ms from the acquisition, separable 0.99999, the stored amplitude within 0.16 mV of exp(−n₁ tE/T2) at every n₁, every stream whole first time, every pulse check passing.  The mock test fails, as it should, when the storing sign and the receiver are held.

### S9: DigitalOut as the timer (PGSTE's question)

[spikes/s9_do_timer_bench.py](../spikes/s9_do_timer_bench.py) ([results](../results/s9_do_timer_bench.json)), on spare lines DIO3–7 only:

* **A start delay is the first bit, stretched.**  `FDwfDigitalOutDividerInitSet(n)` makes a custom channel's first bit last n clock ticks (125 MHz, up to 2³¹: 17 s), then the pattern runs at its divider; channels without one are unaffected.  The channel drives its first bit through the delay, not its idle level.
* **After its repetitions a channel holds its first bit**, not its last, until the run ends (then the idle level): [0, 1, 1] played once reads 0 after, [1, 0, 0] reads 1, under either idle level.  §11 recorded "its last bit": IDLE_CLAMP's pattern is 1 at both ends, so it could not tell them apart.  Nothing played changes (GRAD_EN's first bit is 0, IDLE_CLAMP's 1), and the mock now holds the first bit.
* **DigitalIn's detector fires W1 0.13 µs after a DigitalOut edge** (`FDwfDigitalInTriggerSet` on DIO3 rising, W1 armed on `trigsrcDetectorDigitalIn`): 39 of 40 second bursts came at τ = 3–50 ms, with a scatter of one 120 ns record sample; the one miss was a 3 ms gap the host re-armed W1 for 3.23 ms after the trigger.  The detector works with DigitalIn configured but not started.  **A detector that was only reset fires the moment something is armed on it** (7–8 ms early here), so the detector is set before anything is armed on it.

### PGSTE-CPMG

* **The sequence** (`Preparation("pgste", tau_s, gradient=GradientLobes(...))` with an acquisition of `ste_periods` = j): 90₁ and the storing 90₂ in the 90° slots of periods 0 and j (τ1 = j tE) as W1's first run; the acquisition's 90₃ reads the stimulated echo, which comes τ1 later, at P/4 of period j, and the train refocuses it from there (180°s from period j; `gate_program`).  `tau_s` is 90₂ to 90₃, quantised so that Δ (90₁ to 90₃) is a whole number of the lobe pattern's bits.
* **DigitalOut is the timeline, from the PC trigger, in one run**:
  * GRAD_EN and IDLE_CLAMP are one Δ-long pattern each, played twice, so lobe 2 is exactly Δ after lobe 1, after 90₃ as lobe 1 is after 90₁.
  * The T/R lines are the acquisition's own frames, rotated to start at the TX edge, the one bit where every line is in its TX hold (CS high, SCLK and SDI low, TR_GATE clamped), with a start delay of Δ plus that bit, so they hold TX through the preparation and the storage and then run on time.
  * The marker on DIO3 rises at Δ − 0.13 µs, and DigitalIn's detector starts the reloaded W1 and the record on it.
  * W2 holds the lobes' set-point throughout.
* **b** = γ²G²δ_eff²(Δ − δ_eff/3), with δ_eff from the current trapezoid as in PGSE.  The lobes keep the driver's rules: precharge, discharge and settling before 90₂ and before the stimulated echo's window, the duty limit.
* **The cycle: four preparation steps** (90₁ and 90₂ each inverted, the receiver following their product) under the acquisition's PAP.  `PGSTESegment.cycle_check` checks the whole 4 × 2 cycle against every coherence pathway through 90₁, 90₂, 90₃ and the train that refocuses at the first three echoes.  It requires the stimulated echo's pathways to survive whole, and the offset, W1's AM leak and what 90₃ reads of the magnetization recovered in the storage to cancel.  Made to fail by inverting 90₁ and 90₂ only together, it reports the recovered magnetization.
* **Bench** ([spikes/pgste_bench.py](../spikes/pgste_bench.py), [results](../results/pgste_bench.json); W1 → CH1, nothing on the header; τ1 = 2.60 ms, storage 50.0 ms, Δ = 52.61 ms, δ = 1 ms lobes at 0–4 A; synthetic echoes at half the stored magnetization × e^(−bD), D = 2.3 × 10⁻⁹ m²/s, plus the 18 % that recovers by T1 = 250 ms, which the cycle must cancel):
  * One scan recorded on DigitalIn and on CH1, both from the PC trigger: the GRAD_EN edges at 0.591/1.591 and 53.201/54.201 ms, lobe 2 Δ after lobe 1 to the capture's 3.5 µs; TR_GATE and CS held high through the whole 52.6 ms; the marker rising at Δ; and 90₁, 90₂ and 90₃ on CH1 at 0.031, 2.632 and 52.640 ms, so **90₁ to 90₃ is Δ to −64 ns** (one record sample is 120 ns).
  * The sweep: **D = 2.303 ± 0.006 × 10⁻⁹ m²/s** (b up to 4.8 × 10⁸ s/m²); 39 of 40 scans whole first time, one repeated; every pulse check passing, with pulse centres −12 to +59 ns from where they are expected over two sweeps (the detector-started record is taken to lead W1 by 140 ns, as W2's does: `DETECTOR_RECORD_LEAD_S`).

## 13. Open items across items 1–3

* A single experiment at low SNR estimates its own matched-filter template and reads its amplitude high (§12); T2 is unaffected.  A template smoothed or fitted before it is normalised, or one kept from a calibration scan, would remove it.
* The gradient's b uses the nominal coil efficiency and ramp model; WP6 calibrates it on water.
* No eddy-current settling measurement yet (`GradientLobes.settle_s` is a guess); no thermal limits for the TX bridge or the gradient driver.
* `DETECTOR_RECORD_LEAD_S` (140 ns) is provisional: the two PGSTE sweeps put the pulses −12 to +59 ns from it, inside the check's 200 ns.  It wants the same 8-scan measurement W2's lead had.
* T2–T2's two-step cycle has not been run through the pathway check (only PGSTE's has); its storing pulse removes the recovered magnetization, but pathways through the first train's 180°s that survive the storage are argued, not enumerated.
* Synthetic mode puts the magnetization that recovers in a storage at the stimulated echo's own times, which is pessimistic; on spins, 90₃'s FID of it refocuses at other times in the train (echo j + 1 first), which the four-step cycle also cancels.

## 14. 2D experiments (2026-10-20)

A preparation swept over its timing, with a whole CPMG train at each point, is a 2D dataset: the indirect dimension is the preparation's variable and the direct one the echo times ([nmr_ad3/twod.py](../nmr_ad3/twod.py)).

| Experiment | Indirect variable | Kernel | Driver |
| :--- | :--- | :--- | :--- |
| T1–T2 | τ of an inversion (or saturation) recovery | (1 − 2e^(−τ/T1)) e^(−t/T2) | `run_t1t2` |
| D–T2, PGSE | the lobes' length δ (or current), b from the compiled lobes | e^(−bD) e^(−t/T2) | `run_dt2(method="pgse")` |
| D–T2, PGSTE | the same, across a z-storage (Δ ≈ 54 ms) | e^(−bD) e^(−t/T2), each pool weighted by e^(−t_mix/T1) | `run_dt2(method="pgste")` |
| T2–T2 | the first train's n₁ tE (§12) | e^(−t₁/T2a) e^(−t/T2b) | `prep.run_t2t2`, then `from_t2t2` |

* **The sweep keeps the direct dimension fixed.** Every point has the same echo times. The diffusion sweeps vary δ at a fixed current, so the T2 weighting never changes with b, and b comes from each point's own compiled lobes (δ_eff from the current trapezoid). A δ of 0 means no lobes. Each point is integrated with the strongest point's matched-filter template and phased on its phase, so inverted rows stay negative, as the signed IR kernel needs. `Dataset2D.save` / `load` keep the arrays with a JSON header in one `.npz`.
* **The inversion is MRSpinDynamics'** (`spin_dynamics.analysis`, in `MRSpinDynamics\PythonSpinDynamics`): its kernels, its nonnegative Tikhonov solve with a curvature penalty, and `select_regularization_2d`, which keeps the largest strength whose residual is within the noise. `twod.ilt2d` only projects both dimensions on the kernels' leading singular vectors first (Venkataramanan, Song and Hürlimann 2002). The noise stays white, and a 12 × 800 dataset becomes at most 20 × 20, so a 30 × 30 map takes about 2 s instead of a dense 9,600-row solve per trial strength. It needs SciPy and either an installed `python-spin-dynamics` or `SPIN_DYNAMICS_SRC` pointing at its `src`. Its tests skip, and say why, when it is not importable.
* **A known answer on the bench.** `CPMGParams.synthetic_profile` lets W1 play any echo amplitudes, signed. `SyntheticSample.two_pools()` writes the echoes a two-pool sample would give at each point: 60 % with T1 60 ms, T2 15 ms and D 2.3 × 10⁻⁹ m²/s, and 40 % with T1 300 ms, T2 60 ms and D 0.3 × 10⁻⁹ m²/s. Each map is therefore checked against the sample that made it, from the pulses through the record to the inversion.
* **Bench** ([spikes/twod_bench.py](../spikes/twod_bench.py), [results](../results/twod_bench.json), maps [T1–T2](../results/twod_t1t2.png), [PGSE](../results/twod_pgse.png), [PGSTE](../results/twod_pgste.png); W1 → CH1, nothing on the header; 800 echoes at tE 130 µs):

  | Map | Points × echoes, time | Pool 1 found (expected) | Pool 2 found (expected) | Residual / noise |
  | :--- | :---: | :--- | :--- | :---: |
  | T1–T2, IR, τ 8 ms–1.5 s | 12 × 800, 71 s | 57.7 %, T1 59.4 ms, T2 14.8 ms (60 %, 60, 15) | 39.5 %, T1 298 ms, T2 57.3 ms (40 %, 300, 60) | 0.95 |
  | D–T2, PGSE, δ 0–6 ms at 4.49 A | 10 × 800, 41 s | 60.4 %, D 2.46e-9, T2 14.2 ms (60 %, 2.3e-9, 15) | 39.1 %, D 3.2e-10, T2 56.8 ms (40 %, 3.0e-10, 60) | 0.95 |
  | D–T2, PGSTE, δ 0–2 ms at 4.0 A | 9 × 800, 34 s | 42.8 %, D 2.21e-9, T2 15.5 ms (43.5 %, 2.3e-9, 15) | 52.2 %, D 3.0e-10, T2 57.9 ms (56.5 %, 3.0e-10, 60) | 0.86 |

  Every pulse check passed, and 3 of 160 scans were repeated for a stream that was not whole. In PGSTE the T1 weighting of the storage moves the shares as it should: the fast pool loses e^(−50/60) and the slow one e^(−50/300). Two small edge peaks, 1.9 % and 1.4 %, come with its lower SNR (half the magnetization is stored).
* **What the bench adds over the mock:** the mock, whose AM is linear, run through the same three sweeps and inversion, recovers the T2s within 1.5 % (14.8–15.0 and 59.1–59.5 ms), the Ds within 1 % and the shares within 2.5 points. On the AD3 the T2s read 2–5 % short and PGSE's fast D 7 % high. Both errors point the way W1's AM compresses small gate values (Software scope F4), and the late echoes and high-b points are the small ones. That is a hypothesis: a sweep at a larger `amplitude` would test it.
* **On water (2026-12-24)**: [t1t2_map.py](../measurements/v1_bringup/scripts/t1t2_map.py) makes T1–T2 maps from measured inversion or saturation runs through `ilt2d`: one T1 near 2.5 s, and a broad smear in T2 that is mostly diffusion in the magnet's own gradient, about 2.3 T/m and uneven ([bring-up record](../measurements/v1_bringup/README.md)). A measured run also needs the preparation's efficiency in the kernel, fitted with the map; the leak's part, which is flat along a train while the water decays, discounted as far as it is uncertain; and a tight rule for the smoothing (no more than 4 in total chi-squared over the best fit), because a loose one widens every peak.
* **The selected strength.** In T1–T2 and PGSE the discrepancy rule kept the weakest strength tried (10⁻⁹), so those peaks are a cell or two wide. They are not smoothed out at this SNR, but their widths mean nothing. A fixed larger strength, or a criterion that is less permissive at high SNR, would give smoother maps.

