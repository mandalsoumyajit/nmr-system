# Preparation + CPMG acquisition sequences: the plan

**Status:** plan, 2026-10-20.  Items 1 and 2 of the order of work (§9), and item 3's T1 experiments, are built and bench-tested, the same day (§10–§12); PGSTE and T2–T2 are still to do (§12).  It extends the bench-tested CPMG experiment ([nmr_ad3/cpmg.py](../nmr_ad3/cpmg.py), [architecture report](CPMG_Software_Architecture.html), Software scope §3 F4) from one fixed sequence to a preparation segment (T1, diffusion, exchange) followed by CPMG acquisition.  Part of WP3 (the sequence model), WP6 (the experiments) and WP7 (gradients) of the [Software scope](Software_Interface_Scope.md).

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
* **S6, measured:** a custom DigitalOut channel can have its own divider and a repetition count (`FDwfDigitalOutRepetitionSet`) beside the looping T/R channels in the same run; it plays its pattern that many times and then **holds its last bit until the run ends** (then the idle level).  A pulse-type channel set to two repetitions gave one pulse, so the gradient lines are custom channels.  The mock follows this.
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
* **The split sequence** ([nmr_ad3/prep.py](../nmr_ad3/prep.py); `cpmg.acquire_scan(..., prep=)`): before the PC trigger, the TX pre-frame, then the acquisition's T/R frames and its record armed on W2's start; the preparation's W1 run and W2's wait armed on the PC trigger.  The switch therefore stays in TX through the preparation, and only W1 is reloaded inside the gap, by the host, as soon as the preparation has played.  A reload that ends less than `margin_s` (1 ms) before the gap does is refused (`SegmentError`) and the scan repeated; the mock measures that on its own clock, since its reload takes real time the device would not.  τ runs from the centre of the preparation's last pulse to the centre of the acquisition's 90°; the gap must be at least the preparation plus `min_gap_s` (10 ms).  W2 is the timer, so a split acquisition carries no gradient lobes.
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

### Still to do in item 3

* **PGSTE-CPMG**: its gradient lobes fall on both sides of the gap, so W2 cannot be both their set-point and the timer, and DigitalOut must run across the gap.  Two ways to try: a DigitalIn pattern trigger (`trigsrcDetectorDigitalIn`) on a DigitalOut edge on a spare DIO line as the timer, freeing W2; or one DigitalOut run across both segments with the acquisition's T/R channels delayed by `FDwfDigitalOutDividerInitSet`.
* **T2–T2 exchange**: an RF-only preparation (90°, n₁ CPMG echoes, a storing 90°) fits the machinery as it is, but needs the storing pulse's phase cycled against the receiver (so that the magnetization that recovers by T1 during t_mix cancels), i.e. a phase cycle that reaches into the preparation.

## 13. Open items across items 1–3

* A single experiment at low SNR estimates its own matched-filter template and reads its amplitude high (§12); T2 is unaffected.  A template smoothed or fitted before it is normalised, or one kept from a calibration scan, would remove it.
* The gradient's b uses the nominal coil efficiency and ramp model; WP6 calibrates it on water.
* No eddy-current settling measurement yet (`GradientLobes.settle_s` is a guess); no thermal limits for the TX bridge or the gradient driver.

