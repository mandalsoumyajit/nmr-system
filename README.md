![Desktop NMR: open hardware and software for magnetic resonance](docs/logo/logo_banner.svg)

# A desktop NMR system you can build

A small pulsed proton NMR system built around a Digilent Analog Discovery 3 (AD3): the permanent
magnet, the probe, the RF and gradient electronics, the printed mechanics and the Python software.
It was designed for teaching (EECS 397), with extensive use of AI (Claude Code) for the design,
the code, the measurements and the analysis.  Much of the modelling behind it was done with our open
simulation package, [MRSpinDynamics](https://github.com/supertjhok/MRSpinDynamics) ([more below](#simulation-mrspindynamics)).

![The v1 system on the bench](measurements/v1_bringup/2026-12-20_summary/nmr_setup_labelled.jpg)

## Two versions

| | **v1: built and working** | **v2: work in progress, not built** |
|---|---|---|
| For | Relaxation (T1, T2) and diffusion | The same, plus imaging |
| Magnet | Four 1 x 1/4 x 1/4 in N52 bars in a printed Halbach holder, about 0.41 T measured (protons at 17.3-17.5 MHz) | Eight 2 x 1/4 x 1/4 in N45 bars in an aluminium holder with a thermostat, 0.39 T (16.5 MHz) by design |
| Field spread over the water, modelled | 28,460 ppm | 1,657 ppm |
| Gradients | One channel | Three channels (x, y, z) on a laminated board stack |
| Status | RF, receiver and CPMG work on water. The gradient channel is not yet connected or tested | Magnet, holder, probe boards and AFE are designed. So is the base plate.  The boards' fabrication files and the gradient firmware are not finished |

**To build one today, build v1.**  The v2 files are here to read and comment on, not to order.

**In between: [v1.5](docs/Magnet_v1_5_Eight_Bar_Nylon.md), designed but not built.**  It puts v2's eight 2 in bars in a printed
nylon holder and keeps v1's electronics.  You replace the magnet, the two probe boards and one base tile.  The field
should be about four times more uniform, and the new gradient coil gives twice the gradient per ampere.  It also has its own
AFE, `kicad/NMR_v15_AFE`: v1's RF half with a much simpler [gradient driver](docs/Gradient_Driver_v1_5_Options.md) that gives
current of either sign from two more 12 V batteries.  It has only been simulated, and the pulse programs do not support it yet.

## What v1 has measured so far

![First NMR signals](measurements/v1_bringup/2026-12-20_summary/nmr_first_signals.png)

Tap water in a 5 mm tube, 2026-12-20: spin echoes at 17.46 MHz, a 90 degree pulse of about 5 us, and
an echo train that decays in 308 +- 16 ms.  The line is much wider than the pulses excite, so that is
the train's effective decay constant, not a textbook T2.  Every run, its data and its script are in
[measurements/v1_bringup](measurements/v1_bringup/README.md).

## Building v1

**Follow the [step-by-step build guide](docs/Build_v1.md).**  It covers ordering, soldering, the first power-up,
filling the magnet, assembly, tuning, the first echoes, shutting down and troubleshooting.  These are the files it
uses:

| Part | Files |
|---|---|
| Transceiver and gradient board (AFE), 4 layers, 1.6 mm | [kicad/NMR_AFE_Transceiver_Gradient](kicad/NMR_AFE_Transceiver_Gradient) |
| Probe main board, 4 layers, **0.8 mm** | [kicad/NMR_Probe_Main](kicad/NMR_Probe_Main) |
| Probe auxiliary top board (gradient), 4 layers, **0.8 mm** | [kicad/NMR_Probe_Aux_Top](kicad/NMR_Probe_Aux_Top) |
| Magnet holder, printed in nylon (MJF PA12-HP) | `magnet_holder/out/halbach_holder.step`, `.stl` |
| Magnet insertion guide and push rod, same nylon | `magnet_holder/out/v1_guide.*`, `v1_push_rod.*` |
| Base plate, two tiles printed in SLA resin (9600), with brass inserts | `base/out/base_tile_A.*`, `base_tile_B.*`, with drawings of the brass inserts |
| Hand-soldered parts and shopping lists | `kicad/hand_parts.csv`, `kicad/carts/` |

Each board's `fabrication/` and `assembly/` folders hold the Gerbers, BOM and placement files, with a
readme on what is in them.  **Set the thickness on the order form by hand**: it starts at 1.6 mm, and a 1.6 mm
probe board does not fit the magnet.  The guide lists everything else to buy: the AD3 and its BNC adapter,
the magnets, screws, cables and battery packs.

### Handle the magnets with care

**Read this before you open the magnets.**  They are small but strong, and they do not pull gently: the
force climbs steeply over the last centimetre, so they jump.

| Gap between two loose magnets, pole to pole | v1's (1 in long) | v2's (2 in long) |
|---|---|---|
| 20 mm | 1 N | 2 N |
| 5 mm | 16 N | 26 N |
| 1 mm | 55 N (about 5.6 kgf) | 88 N (about 9 kgf) |

*Calculated, not measured (`magnet_holder/model_v1_assembly.py`).*

* **Keep them away from anyone with a pacemaker or other medical implant,** and from children.  Swallowed
  magnets are a medical emergency.
* **Wear safety glasses and gloves.**  The magnets are brittle: when two snap together they can pinch skin
  and throw sharp chips.
* **Have only one loose magnet in reach.**  Keep the rest in their packing, well away.  To part two, slide
  them sideways; do not pull them straight apart.
* **Clear the bench of steel:** tools, screws, blades.  Use brass or nylon screws and a plastic push rod.
  Keep phones, cards and hard disks away too.
* **Do not drill, cut or heat them.**  The dust burns easily, and heat weakens the magnet.

**Use the insertion guide.**  The first magnet goes into the holder easily.  Every one after that is pulled
toward those already there, by up to 17 N sideways in v1.  We filled ours by hand, with nothing to steer the
magnets, and it was unpleasant.  The guide screws to the holder's face and keeps each magnet on its line all
the way in: [how to use it](docs/Halbach_Magnet_and_Coil_Analysis.md#58-the-insertion-guide).

**Do not fill v2's holder by hand.**  It has eight magnets, twice as long, and the calculated forces on them
reach 46 N.  It needs its own [assembly jig](docs/Magnet_Rev4_Eight_Bar_Halbach.md#the-assembly-jig).

![The insertion guide for v1's magnets](results/magnet_holder_v1_guide.png)

### Known issues in v1

* **Our boards were hard to hand-solder; the files here are fixed, but not yet built.**  On the boards
  we built (AFE rev 4.0 or earlier, probe main rev 3), the ground and supply pads join the copper planes
  directly, so the planes carry the heat away and they need a powerful iron.  The files here (AFE rev
  4.4, probe main rev 3.4) add thermal reliefs to the hand-soldered pads, and lengthen the Coilcraft
  transformers' pads, which barely showed past the parts, so that an iron can reach them.  They pass
  every design check, but nobody has made these revisions yet.
* **The gradient driver does not work on our AFE; the files here are corrected, but not yet built.**  Up to rev 4.3 the two
  bridge chips' footprint was a mirror image, which put 12 V on their ground pins.  Do not power the gradient on such a
  board.  The RF side is separate and works.  Rev 4.4 corrects the footprint; v2's AFE had the same mistake and has the
  same correction.
* **Our AFE does not show whether it is powered; the files here add lights.**  AFE rev 4.4 has a green LED
  for each battery supply: +12 V and -12 V on the isolated RF side, and +12 V for the gradient driver.
  They sit after the fuses and the reverse-battery protection, so a dark LED also means a blown fuse or
  a battery connected backwards.  v2's AFE has the same three, and a fourth for its controller.
* **The magnet insertion guide is new and untested.**  It has been designed and checked in CAD only.  The
  holder file here has two added ears and four screw holes for it, which our own printed holder lacks.
* **Our two base tiles were awkward to bolt together; the files here are fixed, but not yet printed.**
  The four M3 screws had to be fed in sideways, with no room to do it, and the nuts kept falling off.  Now
  you put each screw, its washers and its nut together in your fingers and drop them into slots from
  underneath.  Use socket-head M3 x 16 screws and a 2.5 mm hex key: no screwdriver fits in line.  Tiles
  already printed can be opened up the same way: file each hole into a 3.5 mm slot down to the underside
  (wet, with a dust mask), and hold the nut with a 5.5 mm wrench.  [v1.5](docs/Magnet_v1_5_Eight_Bar_Nylon.md)'s tile B has more
  room, and also fits an old tile A without filing.
* **Check the brass inserts when the base arrives.**  On our tile B, which carries the probe and the
  magnet, they had been fitted upside down.  `base/out/base_tile_B_inserts.pdf` shows the right way.
* **RF leaks into the receiver at the echo times.**  Phase cycling cancels most of it, so a single scan
  does not show the decay.  It needs a hardware fix.

## Why the AD3, and what it costs

The AD3 replaces a console: one USB instrument makes the RF pulses, times the T/R switch and digitizes
the signal.  The price is memory and bandwidth.  It has no large sample memory, only buffers inside its
FPGA, and everything else has to cross USB while the scan runs.

* **An echo train does not fit in the buffer.**  A channel holds 16,384 or 32,768 samples depending on
  the configuration: at most 0.26 ms at the full 125 MS/s, against trains of 100 ms and more.
  So the signal is streamed to the PC during the scan.
* **USB sets the streaming rate, so the receiver undersamples.**  Sampling a 17.5 MHz signal directly
  needs more than 35 MS/s, and one channel streams reliably at about 8.3 MS/s.  The software therefore
  uses band-pass sampling: it lets the signal alias to a low frequency on purpose, and picks a rate that
  keeps the whole echo within one Nyquist zone.
* **Undersampling folds noise onto the signal.**  Noise from every other zone lands on the echo too, so
  the AFE has to filter before the AD3 does.  By simulation the penalty at 8.3 MS/s is 4.1 dB with the
  original receiver filter, and 0.4 dB with the narrower filter and extra gain now on the board.
* **The buffers also limit the pulse sequence.**  The pattern memory allows at most 131 us between
  echoes, and the usual configuration at most 1,023 echoes.  Another configuration allows 4,095, but
  halves the input buffer, so the rate has to drop to 1.8 MS/s; the noise per echo then went from
  about 5 to 12 mV.
* **The PC has to keep up.**  A stall of a few milliseconds loses samples.  A small native helper reads
  the stream, and the software detects and repeats any scan with a gap.

A dedicated board with its own ADC and memory would remove these limits, at the cost of another board
and its firmware.  The measurements behind this are in
[docs/Software_Interface_Scope.md](docs/Software_Interface_Scope.md).

### Digilent's own material

* Analog Discovery 3: [overview](https://digilent.com/reference/test-and-measurement/analog-discovery-3/start),
  [reference manual](https://digilent.com/reference/test-and-measurement/analog-discovery-3/reference-manual) and
  [specifications](https://digilent.com/reference/test-and-measurement/analog-discovery-3/specifications)
* BNC adapter: [overview](https://digilent.com/reference/test-and-measurement/bnc-adapter-board/start) and
  [reference manual](https://digilent.com/reference/test-and-measurement/bnc-adapter-board/reference-manual)
* [WaveForms](https://digilent.com/reference/software/waveforms/waveforms-3/start), the free application whose installer
  includes the SDK, and the [SDK reference manual](https://digilent.com/reference/software/waveforms/waveforms-sdk/reference-manual)
* SDK examples on GitHub: [Python](https://github.com/Digilent/WaveForms-SDK-Getting-Started-PY) and
  [C++](https://github.com/Digilent/WaveForms-SDK-Getting-Started-Cpp), from
  [Digilent's repositories](https://github.com/Digilent)

## Software

`nmr_ad3/` is the Python package that runs the AD3.  It needs Python 3.10 or later and Digilent's
WaveForms (with its SDK), and has been used on Windows only.

```
pip install -e .[test]
pip install matplotlib
python -m pytest
```

The streaming helper is C: build it with `nmr_ad3/native/build.bat` (Visual Studio or its Build Tools, with
"Desktop development with C++", and the WaveForms SDK).  Measurements do not run without it.  `measurements/v1_bringup/scripts/` holds the scripts that made the measurements above, which are
the best examples to start from.

`webui/` is a web page for running the instrument and looking at past runs. `py -3 -m webui` starts it with a simulated
instrument, so it can be tried without any hardware: see [docs/Web_UI.md](docs/Web_UI.md).

## Simulation: MRSpinDynamics

[MRSpinDynamics](https://github.com/supertjhok/MRSpinDynamics) is a companion open-source project (GPL-3.0):
tools for simulating NMR, MRI, ESR and NQR, including spin dynamics, magnet and coil fields, probes,
receivers and data inversion.  Here it was used for:

| Part of this project | Where |
|---|---|
| Magnet field maps, v1 and v2 | `model_halbach_bore.py`, `magnet_holder/simulate_b0.py`, `magnet_holder/model_long_rods.py` |
| RF coil and gradient coil fields and impedance | `model_coil_candidates.py`, `analyze_four_wire_z_gradient.py` |
| Matching network and receiver noise | `model_minimal_frontend.py`, `model_adgs5412_frontend.py` |
| CPMG signal-to-noise against pulse length | `simulate_cpmg_snr_vs_t90.py` |
| 2D maps, such as T1-T2 and D-T2 | `nmr_ad3/twod.py` |

For the models, clone it next to this folder or set `MRSPINDYNAMICS` to where it is.  For the 2D maps,
install it: `pip install -e <MRSpinDynamics>/PythonSpinDynamics`.  Building v1 and taking the measurements
above does not need it.

## Finding your way around

| Folder | What is in it |
|---|---|
| `docs/` | The [build guide](docs/Build_v1.md), the logo and the design write-ups: magnet, RF front end, software, sequences, v2's gradients and controller |
| `kicad/`, `pcbgen/` | The boards, and the Python that generates them (`NMR_v2_*` are v2's, `NMR_v15_*` [v1.5](docs/Magnet_v1_5_Eight_Bar_Nylon.md)'s) |
| `magnet_holder/`, `base/`, `base_v2/`, `gradients/` | Mechanics and gradient coils (`rev4` files are v2's magnet, `base_v2/` its [base](docs/Base_v2.md); `v15` files and `base_v15/` are v1.5's) |
| `br_harness/` | A printed [jig](br_harness/README.md) that measures and matches the magnets with a gaussmeter ([user guide](docs/Br_Jig_User_Guide.md)); printed, not yet used |
| `nmr_ad3/`, `labs/`, `tests/` | The software |
| `measurements/` | Bench data, plots and scripts |
| `design/`, `design_store/` | The archive of finished versions, `nmr_v1` and `nmr_v2` ([how it works](design/README.md)) |

The KiCad projects find their libraries by relative path, and the generator looks for KiCad under
Program Files; set `KICAD_DIR` if yours is elsewhere.

## License

[MIT](LICENSE), for the original hardware designs, software and documents here.  The manufacturers'
datasheets, manuals and simulation models are theirs and are not included; [docs/README.md](docs/README.md)
lists them, with the file names the scripts expect.

This is an experimental educational design, supplied without warranty.  It is not a medical device.
