# v1 system bring-up: bench measurements

This is the record of what we measured.  To run these tests on your own build, follow the
[build guide](../../docs/Build_v1.md).

The first measurements on the assembled v1 system: the AD3, the AFE (transceiver board) and the
probe's main board in the rev-3 magnet (about 407 mT at the centre, 412 mT peak, so f0 = 17.33 to
17.54 MHz).  The gradient is not connected, and the aux probe board is waiting for its 0.8 mm
re-order (RF doc section 12.2).  Nothing was transmitted in the 2026-11-29 and 2026-12-13 runs: W1
and W2 stayed at 0 V.  The 2026-12-20 runs (S11, then the first water echoes) are in their own
section below.  Files are named `<date>_<test>_<condition>`; the 2026-12-20 runs each have a folder
`<date>_<test>/`.

## Set-up

AD3 SN 210415C1188A, WaveForms 3.25.1, on USB straight into the PC.  The AFE's AD3 side runs from
the AD3's V+ and V- (+-5 V).  CH1 is read through the 50 ohm feed-through on the BNC adapter.  The
probe's RX, TX+ and TX- SMAs are on the AFE as for an acquisition.

## The tests

| Script | What it does |
| :--- | :--- |
| `scripts/status.py` | Opens the AD3 into the safe state (`nmr_ad3.AD3`) and reads V+, V-, USB and the six DIO lines |
| `scripts/rx_noise.py <tag>` | The AFE's load (USB current, supplies on minus off), then CH1's noise spectrum with the T/R switch in RX and with the RX input clamped (`nmr_ad3.calib.noise_spectrum`), band-pass sampled at 8.333 MS/s and direct at 125 MS/s.  Writes `<date>_rx_noise_<tag>.png` and `.npz` here |
| `scripts/rx_noise_repeat.py N` | The same noise measurement N times in each mode, as medians at f0, over 17.6-18.2 MHz and over 19.5-20.5 MHz |
| `scripts/supply_diag.py` | When `status.py` reports V+ or V- out of tolerance: the AnalogIO nodes and their ranges, then each rail alone in small steps with its voltage and current (DIO lines undriven) |

Run them with the NMR_System Python (`py -3`) from anywhere; they find `nmr_ad3` from their own place in the repository.
The `.npz` holds `f`, `rx`, `cl` (band-pass: RF Hz, PSDs in V^2/Hz) and `fd`, `rxd`, `cld` (direct).

## Results

**2026-11-29.**  The AD3's supplies would not switch on at first (V+ 0.22 V, 0 mA, USB 117 mA,
analog in dead): the AD3 was not getting enough USB power.  Plugged straight into the PC, they came
up in 0.30 s, every DIO line read back at its safe level, and the AFE's AD3 side draws about 92 mA
from USB.

* `2026-11-29_rx_noise_afe_unpowered.png`: the AFE's +-12 V off.  CH1 shows only the AD3's own floor
  (130-180 nV/rtHz direct; 588 nV/rtHz band-pass sampled, the same floor folded from 15 zones), and
  RX and clamped are the same.
* `2026-11-29_rx_noise_bench_supply.png`: the AFE's +-12 V from a bench DC supply.  The receiver
  works end to end: a band-pass peaking near 17.8 MHz, the clamp and the switch's SPI frame both act.
  At f0: RX 2.63 / clamped 2.21 uV/rtHz band-pass, RX 4.53 / clamped 1.64 direct.  The direct RX
  reading was a burst (below).

**2026-12-13.**  The AFE on its two Li-ion packs (TalentCell, Wago harness).

* `2026-12-13_rx_noise_li_ion.png` and `.npz`: the same test.  At f0: RX 4.87 / clamped 1.86
  band-pass (RX a burst), RX 2.39 / clamped 1.86 direct.
* `2026-12-13_rx_noise_li_ion_repeats.csv`: 20 repeats in each mode.  Steady at f0: RX 2.57-2.61
  band-pass and 2.27-2.40 direct, clamped 1.97-2.01 and 1.73-1.87.  One run in 40 was a burst.

## What they show

* **The power source makes no difference.**  On the packs the receiver alone (clamped) and the
  probe-connected noise match the bench-supply run within about 1 dB; the clamped differences change
  sign between the two sampling modes.
* **The probe resonates above f0.**  *(Wrong: the peak is not the probe's resonance.  See "The receive noise" below.)*  With the probe connected the noise rises about 2 dB at
  17.33 MHz and about 11 dB over 17.6-18.2 MHz: the tank sits near 17.9 MHz, which the trimmer range
  was not expected to bring down to 17.33 MHz without about 33 pF more across C1.  *(No capacitor was added: the
  S11 of 2026-12-20, below, found the tank at 17.57 MHz, and the trimmer alone brought it to 17.45 MHz.)*
* **The probe-connected noise has bursts.**  6-8 dB across the whole band, only with the probe
  connected, on both power sources (the 2026-11-29 direct and the 2026-12-13 band-pass readings were
  bursts).  Sharp spurs near 18.40 and 18.79 MHz also appear only with the probe connected, in both
  runs.  Both seemed to point to pickup by the unshielded coil and leads.  *(Wrong for the broad noise: it comes from W1, below.)*
* **A clamped-only spur drifts near f0:** about 17.3 MHz on 2026-11-29, 17.68 MHz on 2026-12-13.

## 2026-12-20: probe S11, then the first water echoes

The AFE on its Li-ion packs, the probe's control ribbon connected throughout.

### Scripts

All write into a folder `<date>_<test>/` next to `scripts/` (the date is the day the script runs, so
an S11 calibration and the sweeps that use it must be run on the same day).

| Script | What it does |
| :--- | :--- |
| `scripts/s11_load.py <name>` | One calibration load on the T (`open`, `short`, `50`): two 101-point sweeps 15.33-19.33 MHz, W1 0.1 V, 4 averages (`calib.measure_load`), saved as `<name>.npz` with the repeat |
| `scripts/s11_cal.py` | The open/short/50 calibration from those (`calib.OSLCal.from_loads`) into `probe_cal.npz`, each load's repeat read back through it |
| `scripts/s11_probe.py [tag]` | The probe through the calibrated T, switch held in RX and clamp off (`calib.tuning_sweep`): two sweeps, the plot, Z every 0.4 MHz |
| `scripts/s11_live.py`, `scripts/s11_live_plot.py` | Live sweeps for turning the trimmer, about one a second: a text line each, or (`_plot`) a window with the sweep against the first one, f0 marked, and \|S11\| at f0 against time.  Both log to `live_log.txt` and keep the last sweep in `live_last.npz` |
| `scripts/cpmg_first.py <f MHz> <W1 V> <t90 us> <tag> [reference] [n_scans] [cycle]` | One CPMG (`cpmg.run_cpmg`, 200 echoes at tE 130 us, 5 s repetition): the trace and echo train plotted, the per-scan echo means and the reference phases printed |
| `scripts/freq_sweep.py <from MHz> <to MHz> <step kHz> <W1 V> <t90 us> <tag> [n_scans] [cycle]` | A CPMG at each f_TX (demodulated +-200 kHz), 5 s between scans and before each point: the phase-cycled echoes summed and fitted (initial amplitude A, T2) |
| `scripts/nutation_len.py <f MHz> <W1 V> <t90 from> <to> <step us> <tag>` | Nutation by pulse length (`calib.nutation`, mode `length`, t180 = 2 t90), 50 echoes at 130 us, 8 scans PAP+CYCLOPS; every point's trace kept as `ptNN.npz` |
| `scripts/echo_shape.py <run.npz> [<control.npz>\|-] <tag> [from] [to] [window us] [odd\|even\|all]` | The averaged echo: the phase-cycled trace folded on the echo period (0.25 us bins, the control subtracted), its spectrum, and the offset of the signal from f_TX by the spectrum's centroid, its peak and the phase slope across the echo |

### S11 (`2026-12-20_s11/`)

A SMA T between the AFE's RX jumper and the AFE, W1 (adapter jumper on 50 ohm) and CH1 (feed-through
off) on its other arms; the loads on the jumper's probe end, so the jumper is calibrated out.

* **Calibration** (`open/short/50.npz`, `probe_cal.npz`): each load's repeat reads back within 0.008
  (open), 0.012 (short) and 0.006 (50 ohm) of its reflection.  Error terms at 17.33 MHz: directivity
  0.26, source match 0.22, tracking 0.31.
* **The probe as found** (`probe.npz`, `.png`): best match **-14.3 dB at 17.570 MHz** (Z = 47 + j19
  ohm), **-5.8 dB at 17.33 MHz** (Z = 17 - j10), resistance peaking at about 120 ohm near 17.75 MHz,
  -10 dB from 17.47 to 17.63 MHz.  So the tank sat lower than the 17.9 MHz the noise spectra
  suggested above.  Off resonance the port reads -2.5 to -3 dB, not ~0 dB: about 13 ohm in series
  with the tank (the RX switch's on-resistance is a candidate, not checked).
* **After the trimmer** (`live_log.txt`, `live_last.npz`): the dip at **17.45 MHz, -15.1 dB**; at
  17.33 MHz -8.7 dB with Z = 23 - j0.8 ohm (purely resistive, about 0.6 dB of mismatch loss).  The
  trimmer felt over-sensitive because the tuning tool loads the tank: in contact the dip jumped 80-120
  kHz lower and down to -24 to -30 dB (one sweep read -24.3 dB exactly at 17.33 MHz), and sprang back
  on release.  To trim, set the dip about 120 kHz below the target with the tool on, or use a
  non-metallic tool.

### First water echoes (`2026-12-20_cpmg/`)

The cables back as for acquisition (RX jumper on the AFE, W1 on `J_W1_IN` with its 50 ohm jumper, CH1
on the AFE with its 50 ohm feed-through), a 5 mm tube of tap water in the bore.  W1 3.8 V is full
drive.  All runs referenced by the first four 180s' breakthrough (`pulse180`).

* `low_0p5V`: 0.5 V, t90 4 us, 2 scans PAP: the chain runs end to end; flip angles too small for spins.
* `full_3p8V`: 3.8 V, t90 4 us, 2 scans PAP: 146-172 mV per scan at the echo times, 46 mV after PAP.
* `water_8` / `empty_8`: the same with 8 scans PAP+CYCLOPS, water in and out.  Per scan 89-103 mV
  with water, **174-184 mV without**: a leak at the echo times that does not follow the 90's sign
  (the AM gate's residue of the 90's carrier, about -69 dBc: confirmed on 2026-12-24, see "The length of the 180"), which the phase cycle
  cancels.  After the cycle: 13 mV decaying with T2 = 134 +- 33 ms (water), 5-9 mV flat (empty).  The
  water/empty difference per scan, as vectors, is about 265 mV, most of it not following the 90's sign
  either: echoes made by the 180s themselves, the pulses being off their nominal angles at t90 = 4 us.
* `bb_1736`, `bb_1738`: 8 scans at 17.363 and 17.378 MHz, t90 5 us: first echo 16.6 / 16.9 mV, noise
  1.3 mV per echo, T2 130 / 120 ms.
* The per-scan pulse check fails at full drive (the 90 read 80-125 deg and about 1.9 us off): the
  reference pulses clip on CH1.  The two-channel `loopback` reference is refused at 125/15 MS/s.

### Frequency sweeps (`2026-12-20_freq_sweep/`)

* `fsweep1`: 16.9-17.8 MHz in 50 kHz steps, 4 scans PAP.  Water signal (decaying, T2 120-300 ms,
  and the PAP pair of scans differing) over 17.30-17.55 MHz, largest at 17.40 MHz (36 mV).  Two
  spikes at 17.10 and 17.65 MHz do not decay and their scan pairs are identical: leak left over.  The
  leak per scan grows from about 200 to 560 mV above 17.55 MHz, toward the tank's resonance.
* `fsweep2`: 17.30-17.56 MHz in 20 kHz steps, 8 scans PAP+CYCLOPS.  **A plateau, 28-33 mV from 17.38
  to 17.52 MHz**, 9 mV at 17.30 and 20 mV at 17.54: the probe's match band, not a resolved line.
  One point, 17.378 MHz, reads 33 mV between 15 and 22; the leak jumps there too.

### Echo shape and signal frequency (`2026-12-20_echo_shape/`)

* The echo (`echo_1733_minus_empty.png`, 200 echoes, water minus empty, f_TX 17.332 MHz) is about
  6 us long at the base, 12.7 mV.  Its signal sits **43-50 kHz above f_TX** (spectrum centroid, peak
  and phase slope agree), so at 17.38 MHz; 20-36 kHz without the control subtracted.
* Odd and even echoes (`echo_1733_odd/even.png`) both centre about +2.5 us late (half-max centroid):
  the odd ones 0.4 us later than the even, the direction of the finite-90 correction (the pulse acts at
  2 t90 / pi before its end, 0.137 t90 before its centre, so odd echoes late and even early by that,
  1.1 us apart at t90 = 4 us); the rest of the delay is most likely the AFE's analog group delay.
  Their spectra agree: 17.387-17.388 MHz.
* At f_TX 17.363, 17.378 and 17.463 MHz (`bb_1736`, `bb_1738`, `nut1_pt03`) the echo sits +5 to
  +25 kHz from f_TX each time: **it follows f_TX**.  The line is wider than the 5 us pulses excite
  (about +-50 kHz), so the echo is near baseband wherever f_TX is in it, and these numbers cannot place
  the line's centre.  That needs longer, selective pulses, or the probe retuned and swept again.

### Nutation (`2026-12-20_nutation_17p46/`, `_17p38/`)

W1 3.8 V, t180 = 2 t90, the first 10 echoes signed on the strongest point's phase.

| t90 (us) | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 17.46 MHz (mV) | 16.6 | 24.7 | 35.9 | **39.4** | 35.9 | 33.0 | 19.4 | 10.2 | 5.7 |
| 17.38 MHz (mV) | 3.4 | 13.4 | **17.8** | 16.8 | 16.0 | 11.3 | 6.7 | 4.3 | 1.6 |

* **t90 is about 4.5-5 us at full drive** (design 3.7 us), the signal near zero by 10 us.  The library's
  A sin(pi t / 2 t90) fit gives 5.62 +- 0.02 us at 17.46 MHz and 4.97 +- 0.03 us at 17.38 MHz, but
  the data fall faster than a sine past the peak and do not go negative: lengthening both pulses
  worsens the refocusing too, and a longer pulse excites less of a broad line.
* 17.46 MHz gives twice the signal of 17.38 MHz: the probe is matched near 17.45 MHz.

### T2 at the working point (`2026-12-20_t2/`)

`scripts/t2_scan.py <tag> [n_scans] [cycle] [f MHz] [t90 us] [n_echoes] [config] [divider]`: a long
CPMG train at 17.46 MHz, t90 5.0 us, W1 3.8 V, tE 130 us, demodulated +-200 kHz, fitted with and
without an offset.  `scripts/t2_subtract.py <water.npz> <empty.npz> <tag>`: the water train minus a
no-sample train at the same settings, echo by echo as vectors in their common reference frame, then
fitted.

* `one_scan`: 1,023 echoes (133 ms), one scan, no cycle.  The echoes sit at 200-250 mV with no visible
  decay: the leak (about 220 mV) swamps the water (about 40 mV), and the fit is meaningless.  **A
  single scan cannot show the decay until the leak is fixed**; PAP's two scans are the minimum.
* `pap_2` / `pap_2_empty`: 1,023 echoes, 2 scans PAP, water and no sample.  The water decays from about
  37 to 25 mV; the no-sample run leaves a flat 8.4 mV, in phase with the water within about 10 deg.
  Water minus empty (`pap_2_minus_empty`): T2 = 260 +- 16 ms without an offset, 98 +- 35 ms with one
  (C = 13.5 +- 2.9 mV), the residuals equal: a train 0.4-0.5 T2 long cannot separate the two.
* `c5_empty` / `c5_water`: **4,095 echoes (532 ms)** in buffer configuration 5, whose AM gate holds
  them.  At 125/15 MS/s every attempt lost a FIFO page (its 8 Ki AnalogIn buffer lasts 1 ms against
  host poll gaps of up to 3 ms); at **125/70 = 1.79 MS/s** (4.6 ms of buffer, the band 394 kHz from a
  zone edge) both scans of each run came back whole the first time.  The cost is noise folded in from
  more of the receiver's band: 12-16 mV per echo against 3-5 mV at 125/15.  The no-sample run leaves a
  flat 11.2 mV.
* **Water minus empty, 532 ms (`c5_water_minus_empty`): T2 = 308 +- 16 ms** without an offset;
  250 +- 46 ms with one, whose C = 2.8 +- 2.2 mV is zero within its error, so the two fits now agree.
  That is well below tap water's bulk T2 (of order 1-2 s), and diffusion is not the reason: a
  200 kHz line across the 5 mm sample is about 1 T/m, which at tE 130 us limits T2 only to about 5 s.
  With the line this much wider than the pulses, most of the signal comes from spins the pulses hit
  off resonance, so this is the train's effective decay constant, not yet a clean T2.

### The Li-ion packs over the session

Pack voltages read by hand, at the start of the 2026-12-20 measurements (the first S11 load is
stamped 17:38) and after the last T2 run (about 19:10):

| Pack | Start | End | Drop |
|---|---|---|---|
| +12 V | 11.92 V | 11.65 V | 0.27 V |
| -12 V | 11.98 V | 11.92 V | 0.06 V |

The + pack's voltage fell about 4.5 times as far, as expected if most of the AFE's load is on the
positive rail.  The per-rail currents have not been measured; with the packs' discharge curve, they
would say how long a session the packs can carry.

### Summary figures (`2026-12-20_summary/`)

* `nmr_setup_labelled.jpg`: the set-up as it ran (photo IMG_1997), with numbered callouts and the name
  tape on the bench supply blurred.  `scripts/label_setup_photo.py <photo.png>` draws it from the
  photo converted out of HEIC; the unlabelled photo is not filed.
* `nmr_first_signals.png`: probe S11 before and after tuning (`2026-12-20_s11/probe`, `live_last`),
  the averaged echo at 17.38 MHz (`2026-12-20_cpmg/bb_1738`), the nutation at 17.46 MHz and the
  532 ms T2 train minus its no-sample run (`2026-12-20_t2/c5_water_minus_empty`).
  `scripts/summary_figure.py` redraws it from those files.

## 2026-12-24: T1, and T1-T2 maps

The same tap water sample, at the working point of 2026-12-20 (17.46 MHz, t90 5.0 us, W1 3.8 V, tE 130 us).  The
room was a couple of degrees colder than on 2026-12-20; no temperature was logged.

| Script | What it does |
| :--- | :--- |
| `scripts/t1_ir.py <tag> [passes] [inversion\|saturation] [recovery s] [f MHz] [n_echoes] [t90 us] [config] [divider]` | T1 with a CPMG train at each delay: a 180 (or six 90s), a delay of 12 ms to 12 s, then the train, 2 scans PAP.  5 s of recovery before every scan.  Passes run long to short, then short to long, so a steady drift cancels.  About 3 minutes a pass |
| `scripts/t1_compare.py <out.png> <run.npz>...` | The T1 fits of several saved runs side by side, with residuals, each pass alone, and the decaying part of the train alone.  `a.npz+b.npz` joins runs of one measurement |
| `scripts/inversion_compare.py <out.png> <run.npz>...` | The inversion efficiency of inversion runs with different pulses |
| `scripts/t1t2_map.py <out.png> <run.npz>...` | A T1-T2 map from the same files, by the regularised inverse Laplace transform of [MR Spin Dynamics](https://github.com/supertjhok/MRSpinDynamics) (set `SPIN_DYNAMICS_SRC` to its `PythonSpinDynamics/src`) |
| `scripts/static_gradient.py <tag> [passes]` | The magnet's own gradient over the sample, from water's diffusion: a first echo at 0.13-8.2 ms, then a CPMG train that only reads it.  Pulse length and W1 voltage can be given.  `--fit <out.png> <run.npz>` fits a saved run without hardware |
| `scripts/nutation_volt.py <t90_us> <from_V> <to_V> <step_V> [f_MHz] [t180_us]` | The W1 voltage that makes a 90 of a given length; with `t180_us`, the 90's alone |
| `scripts/ratio_sweep.py <tag> [passes] [t90_us] [ratios]` | The echo against the length of the 180, the 90 fixed; the leak's burst removed from the echo |
| `scripts/gate_zero.py` | The gate value at which W1 is silent, and single scans on water with the gate closed at 0 and there |
| `scripts/gradient_compare.py <out.png> <run.npz> <run.npz>...` | Gradient scans at different pulse lengths, side by side |
| `scripts/gradient_vs_train.py <out.png> <gradient run.npz>[+...] <T1 run.npz>...` | Whether that gradient explains the CPMG decay of the T1 runs |

**Room temperature.**  `cpmg_first.py`, `freq_sweep.py`, `nutation_len.py`, `t2_scan.py` and `t1_ir.py` save the
temperature at every scan in `<tag>_temp.csv` (`nutation_len.py`: `room_temp.csv`) if they hear a Govee H5103
Bluetooth thermometer (`nmr_ad3/thermometer.py`, package `bleak`).  Without one they run as before and say so.  Keep it
50 mm or more from the magnet.  `py -3 -m nmr_ad3.thermometer` shows what it reads.  *Tested on a recorded H5103
message, not yet on the thermometer itself.*

### T1 (`2026-12-24_t1/t1_compare.png`)

| Run | Preparation | Echoes | Passes | T1 |
| :--- | :--- | ---: | ---: | :--- |
| `ir_4pass` | inversion | 1,023 | 4 | **2.40 +- 0.02 s** |
| `sr_4pass` | saturation | 1,023 | 4 | **2.52 +- 0.04 s** |
| `irL_a`, `irL_b` | inversion | 4,095 | 2 + 2 | 2.43 +- 0.05 s |
| `srL_a`, `srL_b` | saturation | 4,095 | 2 + 2 | 2.50 +- 0.05 s |

* **T1 = 2.4 to 2.5 s.**  The errors are from the scatter of the passes.  Saturation reads 3-5 % longer than inversion in both
  pairs, 1 to 3 standard deviations; the reason is not known.
* The inversion reaches -45 % of the full signal, not -100 %.  The 180 is the 90 at twice the length, so it has half the
  90's bandwidth, and the line is wider than both: rectangular pulses of 5 and 10 us invert 0.49 of what the train
  detects on a 100 kHz line and 0.28 on a 200 kHz one (simulated); we measure 0.52.  Only 87 % of the magnetisation is
  back after 5 s as well.  The fits have a free amplitude and offset, and the map fits the efficiency, so T1 is not affected.
* **The leak, not the receiver's noise, sets the error** (in these runs; it has since been removed, see "The leak, found and removed").  It is 100-200 mV a scan against 30-40 mV of water, and changes by up to
  1 % and 3 degrees from scan to scan.  Averaged over a train, the random noise is only 0.08 mV; read plainly, the
  passes scatter by several mV.  Two things take the leak out:
  * the signal is read along the leak's direction, where a phase error does not show;
  * along a train the leak is **flat** (to 0.4 %) and the water decays, so the flat part counts only as far as it is
    certain.  In the 4,095-echo runs this cuts the scatter of a pass by 2 to 3 times.
* The gain also changes, by up to 30 % between runs, for the leak and the water alike, so each pass is scaled to the same leak.
* The `.json` and `.png` that `t1_ir.py` writes beside each run hold its own quick fit, without the flat-part step.
* `ir_try` is the first single pass, kept for the record.

### A better inversion (`ir_eq10`, `inversion_compare.png`)

The flip angle set by voltage instead of length: 90 and 180 both 10 us, the 90 at W1 2.16 V (`10us_t180_10us`, swept with the
180s at full drive) and every 180 at 3.8 V.  Delays, echoes and passes as in `ir_4pass`.

| Run | 90 | 180 | Inversion efficiency | T1 |
| :--- | :--- | :--- | :--- | :--- |
| `ir_4pass` | 5 us, 3.8 V | 10 us, 3.8 V | 0.513 +- 0.003 | 2.40 +- 0.02 s |
| `ir_eq10` | 10 us, 2.16 V | 10 us, 3.8 V | **0.683 +- 0.003** | 2.43 +- 0.01 s |

* **The efficiency rises by a third.**  The inversion pulse is the same in both runs; the slower 90 detects only spins nearer
  the middle of its band.  The curve now starts at -60 % of the full signal; a perfect 180 would give -87 % after the 5 s wait.
* T1 agrees, and no signal is lost: 31.2 mV in both.  The leak, which measures the gain, is 123 mV in both as well.
* Hard-pulse simulations agree on the direction, not the size: +0.02 to +0.4, depending on the line and on how the echo filter weights it.

For inversion recovery on this magnet, use `t1_ir.py <tag> 4 inversion 5 17.46 1023 10 0 15 12 10 2.16`.

### T1-T2 maps (`2026-12-24_t1/t1t2_map.png`, `.json`)

**The maps give one T1, 2.4 to 2.7 s, and a broad smear in T2.  The smear is mostly the magnet's gradient, not the
inversion's blur and not the water** (next section).

* The decays are not one exponential: chi2 3987 for 523 numbers over the four long runs.  Two T2s (87 and 712 ms) and one
  continuous spread fit equally well (573 each), so the two peaks in the long runs' maps are **not** evidence of two kinds of water.
* The short runs (133 ms) say even less: the train ends before most of the signal has gone.
* T1 is best taken from the fits.  One exact component with the same noise reads within 0.06 s of its true T1 in these maps.
* The faint spots at the edges (T1 near 20 s with T2 near 10 ms) hold up to 8 % in the short runs.  They sit where the
  data say least; do not read them as water.

### The static gradient (`2026-12-24_gradient/`)

Two scans of 4 passes, 7 minutes each: first echoes from 0.13 to 8.2 ms, each read by the same 900-echo train.  `grad2` adds
0.39, 0.65 and 0.91 ms.  Room temperature not measured; D = 2.02e-9 m^2/s for 20 C (1 C more lowers G by 1.2 %).

* **The gradient is about 2.3 T/m, and it is not uniform.**  The scans agree: median 2.26 +- 0.08 and 2.33 +- 0.04 T/m, rms of ln G
  0.68 +- 0.04 and 0.72 +- 0.03; together **2.32 +- 0.04 T/m and 0.71 +- 0.02** (chi2 3.0 for 18 points).  About two thirds of
  the signal lies between 1.1 and 4.7 T/m.  One gradient does not fit (chi2 625), nor, in `grad1`, does |G| growing evenly
  from a flat centre in two or three dimensions (chi2/dof 4 and 12, first reading).  The log-normal form is a description, not a field model.
* **Corrected the same day.**  The first reading gave 2.20 +- 0.03 T/m (and 2.00 for `low1`).  It took one decay for every train, but water
  in strong gradients dies first along a train too, so trains after short and long delays differ.  Delay and train are now fitted
  together.  On simulated runs this returns 2.2 T/m within 0.07 with a leak much less steady than ours, and within 3 % without one.
* That is 6 times the probe's largest pulsed gradient (0.40 T/m), and spreads a 5 mm sample over about 490 kHz.  The pulses reach
  about 100 kHz of it: a slice about 1 mm thick.
* **It explains most of the T2 smear** (`gradient_vs_train.png`).  The same kind of spread fits the scans and the four long trains
  together: median 2.33 T/m, chi2 3 for 18 points and 560 for 524.  What is left for the water is one long T2, 3.6 +- 0.6 s.
  That is a lower limit more than a value: with other assumptions about k (below) it moves from about 2 s upward, and
  it cannot really exceed T1.
* **Not explained:** the joint fit needs the trains to lose k = 1.59 +- 0.09 times what ideal pulses would.  A random-walk simulation of our
  pulses gives 0.9 to 1.4.  Strong gradients missed by `grad1` were a possible reason; `grad2`'s short delays rule that out.
* The point at TE1 = tE is not fitted: there the other echo pathways add to the direct one.  A simulation without diffusion puts
  the longer TE1 at 0.73-0.93 of it (200 to 50 kHz lines); the scans give 0.78 and 0.79.
* Changing the train's echo spacing instead is not practical here.  W1's memory holds one period, at most
  131 us, and the 10 % transmit limit stops it at 100 us, so tE^2 would change by only 1.7 times.

To see a T2 in this magnet the sample's own T2 must be short against the diffusion loss (about 0.5 s for water at 130 us):
water doped to a T2 of 50 ms or so, or an oil, which diffuses far more slowly.

### Longer pulses at less power (`low1`, `gradient_compare.png`)

Does a thinner slice see one linear gradient?  t90 10 us and t180 20 us at W1 2.11 V, against 5 and 10 us at 3.8 V; the same ten
first echoes, 6 passes, 11 minutes.

* **No: the spread of gradients stayed.**  The rms of ln G is 0.69 +- 0.02 with the long pulses and 0.71 +- 0.02 with the
  short ones (change -0.02 +- 0.03).  One gradient still does not fit.  So the gradient varies **across** the slice, over the
  sample's width or height, and not through its thickness.  Lower power will not make it linear.
* The median fell a little, 2.17 +- 0.02 T/m against 2.32 +- 0.04, so the two pulse lengths may not pick quite the same spins.
  Without a model the difference is weak: one factor takes one scan to the other (chi2 12.8 for 8).
* The signal is 0.64 of the short pulses' (S0 14.3 against 22.2 mV), where the simulation gave 0.42 (470 kHz line) to 0.52 (200 kHz).
* `2026-12-24_nutation_volt/10us.png`: the largest echo for a 10 us 90 is at W1 = 2.11 V, more than half of 3.8 V, as expected from the
  diodes' fixed drop.

What could make the field more linear instead: a shorter or narrower water sample, or another frequency, which moves the slice.

**A perfect magnet would read about the same** (`magnet_holder/model_v1_gradient.py`): the four-bar design is flat only at its centre, and the
model fits these three scans without any error in the bars.  The scans leave room for about 1 T/m of errors at the centre
([the analysis](../../docs/Halbach_Magnet_and_Coil_Analysis.md#59-the-measured-static-gradient-magnet-errors-or-the-design)).

### The length of the 180 (`2026-12-24_ratio/ratio1`)

t90 5 us, t180 5 to 11 us, both at 3.8 V; 4,092 echoes, 2 scans PAP, 6 passes, 7 minutes.  Relative to t180 = 2 t90:

| t180/t90 | 1 | 1.2 | 1.4 | 1.6 | 1.8 | 2 | 2.2 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Peak of the echo (+-0.02-0.05) | 0.76 | 0.83 | 0.97 | 0.98 | 0.98 | 1 | 0.95 |
| Signal-to-noise, matched filter (+-0.01-0.02) | 0.67 | 0.76 | 0.87 | 0.93 | 0.97 | 1 | 0.98 |

* **No gain from a shorter 180 here: keep t180 = 2 t90.**  The peak is flat from 1.4 to 2; the signal-to-noise is best near 2, because
  the shorter 180s give a narrower echo.
* Hard-pulse simulations expect a peak 5-11 % higher near 1.4-1.6.  A probe that slows the pulses to a 160 kHz band takes away part of that, not
  all.  The rest is unexplained.
* The scatter is 1-3 %, but the way the leak is removed matters more at short 180s: a fit that tells it from the water by its decay
  gives a signal-to-noise of 0.98-1.01 at 1.6 and 1.00-1.02 at 1.8.  It leaves a remnant of the burst on the echo, so it is not used.

With the leak removed at its source (below), two passes give the same: signal-to-noise 0.92 at 1.6, 1.00 at 1.8 (`ratio_trim`).

### The leak, found and removed (`2026-12-24_gate/`)

Until now every scan carried 100-560 mV of leak on 20-40 mV of water.  It is gone: **1-3 mV is left, and a single scan shows the water.**

**The cause.**  W1 has memory for one echo period of carrier, so it repeats the 90 in every period and an AM gate closes on it.  That slot
falls on the centre of every echo.  The gate was closed with the value 0, which is not W1's zero:

| Test, 90 left out | Burst on the echo |
| :--- | :--- |
| gate closed at 0 | 203 mV, 5 us long, the 90's length |
| the 90 at 50 % / 1 % in the pattern | 101 / 63 mV |
| gate closed at -7, **-8**, -9 of its 1/8192 steps | 65, **0.9**, 65 mV |
| -8/8192 at W1 0.95 and 1.9 V, at a 10 us 90, at 17.30 and 17.60 MHz | 0.3-2.6 mV (75-423 at 0) |

The zero is one step wide and the same in buffer configurations 0 and 5.  One step to either side the burst stays near 63 mV whatever
the 90's size, as if W1 rounded a tiny carrier up to its last bit: so only the exact step helps.  All of it came through
the gate; nothing measurable goes round it.

**The remedy** is one constant, `cpmg.GATE_CLOSED` = -8/8192, written wherever a gate cell is closed.  One inversion-recovery pass (`ir_trim`)
then gives T1 = 2.47 +- 0.02 s, which took four passes before, and the receiver phase stays within 14 deg instead of wandering.
It has been measured on one AD3; run `gate_zero.py` once on another.

**Other ways, not needed now:**

| Option | What it does | Why not |
| :--- | :--- | :--- |
| Phase cycling (PAP) | cancels it between two scans | still used, but alone it leaves 1-3 % of the leak |
| Removing the burst from the data | tells it by its sharpness | works (`ratio_sweep.py`), on saved runs |
| A pattern of two or more periods at a lower W1 rate | leaves every second echo free of the slot | half the echoes, more W1 images |
| The 90 off the echoes' centre | the burst misses the odd echoes | breaks the CPMG timing |
| Better T/R isolation, or a driver that switches off (v2) | weakens whatever W1 sends in receive | hardware; it would also lower the 1-3 mV and the driver's noise |

### The receive noise comes from W1 (`2026-12-24_noise_source/`)

**About 98 % of the noise power above the receiver's own is made by the AD3's W1 output, with W1 idle, and leaks through the
transmitter.**  Noise at CH1 in uV/rtHz, nothing transmitted (`scripts/noise_source.py`):

| | 17.46 MHz | 17.85 MHz |
| :--- | ---: | ---: |
| all connected (all day: 8.3 to 10 at 17.46 MHz) | 10.0 | 33.9 |
| W1's cable off at the AFE | **2.7** | 5.0 |
| W1's cable on the AFE, off at the AD3 | **2.7** | 5.0 |
| receiver alone, input clamped | 2.4 | 3.3 |

* So it is not the coil, nor the cable acting as an antenna.  It needs the AD3 at the other end.
* **The size is as expected.**  The leak of the old gate (205 mV for 1.9 mV of carrier on W1) and W1's idle noise (95-120 nV/rtHz, October)
  predict 10-13 uV/rtHz.
* **The peak near 17.85 MHz is not the probe's resonance,** which is at 17.45 MHz.  It is the receiver's filter times the probe's
  impedance, which is low at the match and high just above it.  Noise put in where transmitter, probe and receiver meet has that shape
  (correlation 0.95); noise from the coil would have the opposite one (-0.6).
* **It is worth about 3.5 in signal-to-noise** at 17.46 MHz (9.5 to 2.7), or 12 times fewer scans, if W1 can be blocked in receive.
* **Not explained:** on 2026-12-13 this noise was about 2.7 times lower in 39 of 40 runs, with the same shape.  On 2026-12-24 it was high in all.
* **No setting of the idle W1 is quieter** (`scripts/w1_idle_states.py`, `w1_idle_states.txt`): idle or running, 0 to +-10 mV of offset,
  buffer configurations 0-3 and 5 (4 lost samples), a 100 MHz clock.  All read 9.8 to 10.5 at 17.46 MHz.  Nor can W1 be turned off: the AD3
  ignores the SDK's channel enable and 'disabled' idle mode, and its output-disable parameter (documented for the ADP3X50 only) changes
  nothing.  A command over USB takes about as long as an echo period anyway.  So it needs hardware: an RF switch in W1's cable, open in
  receive (20 dB is enough for a gain of 3.4), or in v2 a driver that turns off.
* Even clamped, the receiver reads 2.4 uV/rtHz at 17.46 MHz, where the design expects about 0.6 in its band.  Not looked into yet.
* The web page's hardware check wants the probe to add 0.8 dB.  Without W1 it adds 0.9, so that limit must come down once W1 is blocked.

### To try later

The first three have been run; the last has not.

1. **A shorter 180.**  In a gradient the largest echo is expected at t180/t90 below 2, usually near 1.6.  Done: not here, see above.
2. **Less RF power, longer pulses.**  Done: see above.  The spread of gradients stayed.
3. **A better inversion: set the flip angle by RF voltage, not by length.**  Done: see above.
4. **A slower train with a fast inversion.**  90s of 10 us and 180s of 20 us at 2.1 V, after a 10 us inversion at 3.8 V: the train then
   detects a band half as wide as the inversion's.  The simulation expects more efficiency again.  `nmr_ad3/prep.py` must first give the
   preparation its own voltage and length.

### Did the magnet move? (`2026-12-24_freq_sweep/temp_shift`)

The magnet should go up by about 20 kHz per degree of cooling.  Against the sweep of 2026-12-20, the signal is weaker below
17.42 MHz and the same at 17.46 MHz, so the change is in the expected direction.  The best match is a shift of about 14 kHz,
but the probe's tuning shapes both curves and the older one is uneven, so this is not a measurement of the shift.
17.46 MHz is still the best setting.

## Where this leaves the system

Water CPMG works at **17.46 MHz, t90 5.0 us, t180 10 us, W1 3.8 V**: about 39 mV per first echo after
an 8-step cycle against about 2 mV of noise per echo, **T2 = 308 +- 16 ms** (532 ms train, no-sample
run subtracted), and **T1 = 2.4 to 2.5 s** (2026-12-24).  The magnet's own gradient is about 2.3 T/m and uneven, and sets the decay of a train on water.  The leak at the echo times is
gone (2026-12-24, `cpmg.GATE_CLOSED`).  Open: the 13 ohm off-resonance loss in the probe's RX
path, the pulse check's reference clipping at full drive, and the magnet's line centre.

### Why the crossed diodes do not stop W1's noise (`2026-12-24_noise_source/tx_path`)

`scripts/tx_path_noise.py` reads the idle noise at CH1 with the T/R switch in each state, nothing transmitted; `scripts/tx_path_model.py`
fits a circuit to it.  At 17.46 MHz, uV/rtHz (W1 unplugged, that morning: 2.7):

| Closed | Noise |
| :--- | ---: |
| receive (SW3 + SW4) | 7.8 |
| receive + SW1 / + SW2 / + both | 88 / 60 / 132 |
| SW1 + SW2 only | 10.3 |
| none | 3.0 |

* **The T/R switch opens.**  Closing the transmitter's switches as well raises the noise 17 times, so the noise comes along the
  transmitter's path, through the diodes, and not round them.
* **Each diode pair passes like about 11 pF (8 to 17 pF for a noise figure of 0 to 6 dB), or like 0.5 to 1.1 kohm beside its 3 pF.**
  The design counted on 3 pF at most (BAS16J, 1.5 pF each).  The open switch passes like 3 pF, against 2.1 pF from its datasheet.
  Together they turn a predicted loss under 2 dB into the 9 to 11 dB measured.  The fit misses the readings by 2 dB rms.
* **Not known: why.**  Partly conducting diodes would do it, for instance if the THS3092 oscillates into the open cable (its datasheet asks
  for more than the 4.99 ohm fitted; never checked with a scope); so would diodes with more capacitance than theirs.  The two legs differ (88 against
  60), which equal, fully off diodes would not.  The pulses do show an ordinary silicon drop.
* Blocking W1 at its source does not depend on this: with W1 unplugged the noise is 2.7 with the diodes as they are.

### What to expect with W1 switched off (`2026-12-24_noise_source/adapter_model.png`)

`scripts/adapter_noise_model.py`: a model, the adapter (`ad3_adapter_board.py`) is not built.  At 17.46 MHz, uV/rtHz:

| | Noise |
| :--- | ---: |
| W1 connected (measured) | 10.0 |
| with the adapter, W1's part 46 dB down (model) | 2.67, of which W1 0.05 |
| the same, 36 dB down (pessimistic) | 2.68, of which W1 0.16 |
| W1 unplugged (measured) | 2.67 |
| receiver alone, input clamped (measured) | 2.41 |

* 11.5 dB less noise, 3.8 times the signal-to-noise ratio.  27 dB of blocking would already come within 0.1 dB of that.
* What is left is mostly the receiver's own noise.  The transmit amplifiers' own noise, through the same diodes, is about 1.0 of the 2.67
  (from their datasheet figures): the adapter does not touch it.
* The later readings of that day were lower (7.8 with W1 connected) and W1 was not unplugged again, so 10 to 11.5 dB is the honest range.
* Not in the model: noise on the switch's own supplies, and coupling round the switch beyond the pessimistic case's.

### CPMG with W1's hold line playing (`2026-12-24_dio12/`)

`scripts/cpmg_hold.py`: oil, 17.46 MHz, 5 and 10 us pulses, 1000 echoes, 1 s between scans, DIO12 (`nmr_ad3.cpmg.w1_hold`) on / off / on / off,
with today's adapter (nothing on DIO12; the ADG619 adapter is not built).

* Read back during the scans: DIO12 is high once, 29.1 to 36.1 us, round the 90 at 30.0 to 35.0 us.
* The echoes do not change: 24.1 mV either way, on - off = 0.00 +- 0.12 mV; T2 0.12 s.
* `bubble/`: the same test with an air bubble in the coil, 1.8 mV (5 s between scans).  T2 was still 0.12 s: a weak signal with the right T2
  can be a sample that is not in the coil.
