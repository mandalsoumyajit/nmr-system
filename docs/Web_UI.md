# The web page

A page in your browser to run the instrument, watch the echoes arrive and look at past runs. It runs on this computer only.

## Start it

From the repository's folder:

```
py -3 -m webui
```

The page opens at `http://127.0.0.1:8397/`. This is the **simulated** instrument: no hardware is touched, and a yellow bar says so.
Its signals are made up from what was measured on tap water, with the noise, the lost scans and the little that is left of the transmitter's
leak included.

For the real instrument:

```
py -3 -m webui --hardware
```

> **Tried on the real instrument so far** (24 December 2026): the hardware check, receiver noise, and one CPMG and one T1 inversion
> recovery on water. The other experiments and the probe tuning have only run in simulation. Have someone who knows the instrument there the first time.

Before that, close WaveForms and stop any script that uses the AD3, because only one program can have it. The streaming helper
must be built (`nmr_ad3/native/build.bat`). Every start asks for a confirmation, because it transmits.

Leave with Ctrl+C in the program's window: a run is stopped and the instrument put in its safe state first. Do not just close that window
during a run. Closing the browser's page does not stop a run.

Python needs `numpy` and `scipy`. Optional: `matplotlib` (saved pictures), `h5py` (HDF5 files), `bleak` (a Govee room thermometer).

**Stop** and **Restart** are at the top right of every tab. Stop ends whatever is running in the safe state. Restart stops it and starts the
same run again with the same settings, name, sample details and note; if nothing is running it repeats the last run.

## Measure

1. Choose the experiment. The settings start at the values that worked on tap water.
2. Look at the drawing of the sequence. It follows the settings. It is not to scale; square brackets with &times; N repeat what is
   inside, and orange marks what changes from point to point.
3. Choose the phase cycle. The table under the drawing lists the phases of each scan.
4. Fill in *Sample details*: what is in the probe, in as many lines as you like. The text stays there for the next runs, so change it when you
   change the sample. On the real instrument the page shows it again before it transmits.
5. Read the time it takes. Red lines are problems, and Start stays off until they are gone. Remarks do not stop a run.
6. Press Start. The plots fill in as the scans come. Stop ends the run within a second or so, and the points already complete are saved.

| Experiment | What it gives | Time at the defaults |
|---|---|---|
| CPMG (T2) | the echo train and T2 | 1 min |
| Frequency sweep | where the water signal is largest | 6 min |
| Nutation | the 90&deg; pulse, by length or by voltage | 4 min |
| T1 recovery | T1, by inversion or saturation | 6 min |
| Diffusion (static gradient) | 1: with a known sample, the magnet's gradient; 2: with that, a sample's diffusion | 8 min |
| Receiver noise | the noise with the probe connected and with the input clamped; transmits nothing | 10 s |

PAP is still the default. The transmitter's leak used to be several times the water signal; since 2026-12-24 W1's gate closes fully and 1 to 3 mV is
left. CPMG shows it as *Leak left*, and says so if it is large: on another AD3, run `measurements/v1_bringup/scripts/gate_zero.py` once. T1 and
diffusion offer only the cycles with PAP pairs, because their analysis tells the leak from the water by the pairs.

Runs made before that date open and analyse as before. They cannot be put together with later ones.

**Wait between scans:** about 5 times the sample's T1. The default, 5 s, is the least for tap water (T1 2.5 s). An oil with a T1 of 0.2 s needs only
1 s. If you do not know T1, measure it first with the default wait.

Limits the page keeps, whatever is typed: at most 3.8 V on W1, the package's 10 % transmit limit within a train, and pulses for at most 2 % of
the whole time, waits included. The last one is careful, because the probe's heating has not been measured: 1,023 echoes of 10 &micro;s need a wait of 0.4 s.
So a nutation by length stops near 6.5 &micro;s at 130 &micro;s echo spacing, and long low-voltage pulses are refused. Some bring-up scripts raise
that limit on purpose; use them for such runs.

## Tune probe

Four steps, each with a drawing of the cables: move the cables, calibrate with a short, an open end and a 50 &Omega; load, tune, and put the
cables back. You need an SMA T, an SMA short, a 50 &Omega; load and a non-metallic trimmer tool. The details are in step 8 of
[Build_v1.md](Build_v1.md).

- Each load is measured twice and judged at once, so a load that was not changed or a feed-through left on CH1 is noticed.
- The live curve shows the dip, the target and which way to turn. A Smith chart is below it. Stop saves the last sweep.
- A calibration is kept for the day.
- **Experiments stay locked until you press "The cables are back"**, even if the program is started again, because W1 would
  then play its full pulse voltage into the receiver side of the probe.

## Check hardware

Looks at the computer (packages, WaveForms, streaming helper), the AD3 (USB voltage, supplies, control lines, data stream, safe state) and the
AFE board (its current, its receiver, the receiver switch). Each line says what was found, what is expected, and what to do if it is wrong.
It transmits nothing. Have the AFE's &plusmn;12 V on.

A warning at *Little noise besides the receiver's* is normal on v1 for now. Most of that noise is made by the AD3's own W1 output and gets past the idle
transmitter ([measured](../measurements/v1_bringup/README.md)). Measuring still works, but needs more scans. With W1 unplugged the probe adds only about 1 dB.

It cannot check the transmitter, since that would need a pulse, nor the &plusmn;12 V directly: a silent receiver is the sign that they are off.

## Analysis

| Analysis | Needs |
|---|---|
| T1-T2 map | a T1 run with two passes or more |
| Diffusion 1: gradient | a diffusion run on water or another sample with a known D |
| Diffusion 2: one coefficient D | a diffusion run on the sample, and a gradient measured before |
| Diffusion 3: D-T2 map | the same |
| 2D map of a saved dataset | a file saved by `nmr_ad3.twod` (T1-T2, D-T2, T2-T2), in a folder with the other runs |

Above each map you can set its shape, its size and both axes (limits, and logarithmic or linear). *Equal decades* draws a decade equally long on both
axes; *full width* fills the page. *Whole map* goes back to the full range. The page remembers these choices, and shows every map of the same kind with the
same axes, so that samples can be compared. They change only the view, not the saved result. The map is calculated for a fixed range, given by the run: T1 starts at 4 times the
shortest delay, because a faster part cannot be told from an imperfect pulse.

### Diffusion

Molecules that diffuse in the magnet's own gradient weaken later echoes. How much depends on the gradient and on D together, so one of them has to be
known. *Diffusion* on the Measure page therefore has two choices:

1. **The gradient, with a known sample:** tap water at its temperature, or another sample whose D you type in. Never the sample you want to find D of.
2. **The diffusion coefficient of a sample.** This needs 1 to have been done at least once, and uses the newest gradient measured with the same pulses.
   Other pulses see another part of the magnet's field. The bring-up's water runs count, a simulated gradient only for simulated runs.

The Analysis page does the same with saved runs, and there you can choose the gradient.

**Oils and other slow liquids:** set *Longest first echo* to 15 to 20 ms, or diffusion takes too little of the signal to be measured well; the page says so
afterwards. T2 decay during the first echo is measured too and taken off. An oil also has a range of D: *D-T2 map* shows how much of the signal has which D
and T2. It allows for the measured spread of the magnet's gradient, but the smoothing still widens every peak, so compare with a liquid that has a single D.

D-T2 with pulsed gradients needs the gradient coils, which are not connected yet.

The maps need [MRSpinDynamics](https://github.com/supertjhok/MRSpinDynamics): set `SPIN_DYNAMICS_SRC` to its `PythonSpinDynamics/src` folder
before starting. The rest works without it.

## Save data

Every run has buttons to save it as one file, with the units, the settings and the results inside:

| Format | For |
|---|---|
| HDF5 (`.h5`) | Python, MATLAB, Origin, Igor |
| MATLAB (`.mat`) | MATLAB, Octave |
| CSV (in a `.zip`) | Excel and anything else |
| Touchstone (`.s1p`) | tuning runs: network analyzer and RF programs |

The sample details, the note and the settings are in every one of these files, and in the original `.json` and `.npz` too (in the `.npz` as
JSON text under `metadata`: `json.loads(str(np.load(file)["metadata"]))`). An analysis takes over the sample details of the runs it used.

## Past runs

The last tab lists the page's runs and those in `measurements/v1_bringup/`, with their plots, results and files.

Runs are saved in `measurements/ui_runs/<date>_<experiment>/` as `.npz` (data), `.json` (settings and results), `.png` and `_temp.csv` (room
temperature). Simulated runs go to `measurements/ui_runs/simulated/`, which git ignores. Nothing is overwritten.

## Options

| Option | |
|---|---|
| `--hardware` | use the Analog Discovery 3 |
| `--port 8398` | another port (each copy of the program needs its own) |
| `--data FOLDER` | save somewhere else |
| `--no-browser` | do not open the page |

## For developers

`webui/` holds it all; there is no web framework and nothing is loaded from the internet.

| File | |
|---|---|
| `experiments.py` | the experiments: settings, checks, how each runs and is analysed |
| `instrument.py` | the only place the AD3 is opened: one thread, one owner, safe state on every way out |
| `tools.py`, `tuning.py` | noise, hardware check, live tuning; the calibration and which way the cables are |
| `sequence.py` | the drawing of the sequence |
| `analysis.py`, `export.py` | maps and diffusion from saved runs; standard formats |
| `simulator.py` | the simulated AD3 and water sample |
| `session.py`, `runs.py` | one run from start to saved files; reading runs back |
| `server.py`, `static/` | the server and the page |

A new experiment is a class in `experiments.py`; the page builds its form from the class. Tests: `py -3 -m pytest tests/test_webui.py`.
