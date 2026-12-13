# v1 system bring-up: bench measurements

The first measurements on the assembled v1 system: the AD3, the AFE (transceiver board) and the
probe's main board in the rev-3 magnet (about 407 mT at the centre, 412 mT peak, so f0 = 17.33 to
17.54 MHz).  The gradient is not connected, and the aux probe board is waiting for its 0.8 mm
re-order (RF doc section 12.2).  Nothing was transmitted in any of these runs: W1 and W2 stayed at
0 V.  Files are named `<date>_<test>_<condition>`.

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

Run them with the NMR_System Python (`py -3`) from anywhere; they find `nmr_ad3` by absolute path.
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
* **The probe resonates above f0.**  With the probe connected the noise rises about 2 dB at
  17.33 MHz and about 11 dB over 17.6-18.2 MHz: the tank sits near 17.9 MHz, which the trimmer range
  cannot bring down to 17.33 MHz without the extra 33 pF (RF doc, the 407 mT retune).
* **The probe-connected noise has bursts.**  6-8 dB across the whole band, only with the probe
  connected, on both power sources (the 2026-11-29 direct and the 2026-12-13 band-pass readings were
  bursts).  Sharp spurs near 18.40 and 18.79 MHz also appear only with the probe connected, in both
  runs.  Both point to pickup by the unshielded coil and leads, not to the supplies.
* **A clamped-only spur drifts near f0:** about 17.3 MHz on 2026-11-29, 17.68 MHz on 2026-12-13.

Next: the probe's S11 sweep (`labs/probe_tuning.py`), with a T at the probe's RX SMA driven by W1
and read on CH1.
