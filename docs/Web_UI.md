# The web page

A page in your browser to run the instrument, watch the echoes arrive and look at past runs. It runs on this computer only.

## Start it

From the repository's folder:

```
py -3 -m webui
```

The page opens at `http://127.0.0.1:8397/`. This is the **simulated** instrument: no hardware is touched, and a yellow bar says so.
Its signals are made up from what was measured on tap water, with the transmitter's leak, noise and lost scans included.

For the real instrument:

```
py -3 -m webui --hardware
```

> **Not tried on the real instrument yet** (December 2026). Have someone who knows the instrument there the first time.

Before that, close WaveForms and stop any script that uses the AD3, because only one program can have it. The streaming helper
must be built (`nmr_ad3/native/build.bat`). Every start asks for a confirmation, because it transmits.

Leave with Ctrl+C in the program's window: a run is stopped and the instrument put in its safe state first. Do not just close that window
during a run. Closing the browser's page does not stop a run.

Python needs `numpy`, `scipy`, `matplotlib` (for the saved pictures) and, for a Govee room thermometer, `bleak`.

## Run an experiment

1. Choose the experiment. The settings start at the values that worked on tap water.
2. Read the time it takes. Red lines are problems, and Start stays off until they are gone. Remarks do not stop a run.
3. Press Start. The plots fill in as the scans come.
4. Stop ends the run within a second or so, always in the safe state. The points already complete are saved.

| Experiment | What it gives | Time at the defaults |
|---|---|---|
| CPMG (T2) | the echo train and T2 | 1 min |
| Frequency sweep | where the water signal is largest | 6 min |
| Nutation | the 90&deg; pulse, by length or by voltage | 4 min |
| T1 recovery | T1, by inversion or saturation | 6 min |
| Static gradient | the magnet's own gradient, from water's diffusion | 8 min |

Limits the page keeps, whatever is typed: at least 5 s between scans, at most 3.8 V on W1, and the package's 10 % transmit limit.
So a nutation by length stops near 6.5 &micro;s at 130 &micro;s echo spacing, and long low-voltage pulses are refused. Some bring-up scripts raise
that limit on purpose; use them for such runs.

**Check**, at the top right, opens the AD3, reads its supplies and safe state, and closes it. It transmits nothing.

## Past runs

The second tab lists the page's runs and those in `measurements/v1_bringup/`, with their plots, results and files.

Runs are saved in `measurements/ui_runs/<date>_<experiment>/` as `.npz` (data), `.json` (settings and results), `.png` and `_temp.csv` (room
temperature). Simulated runs go to `measurements/ui_runs/simulated/`, which git ignores. Nothing is overwritten.

T1 runs with two passes or more can also make a T1-T2 map, in about 20 s. That needs
[MRSpinDynamics](https://github.com/supertjhok/MRSpinDynamics); set `SPIN_DYNAMICS_SRC` to its `PythonSpinDynamics/src` folder before starting.

## Options

| Option | |
|---|---|
| `--hardware` | use the Analog Discovery 3 |
| `--port 8398` | another port |
| `--data FOLDER` | save somewhere else |
| `--no-browser` | do not open the page |

## For developers

`webui/` holds it all; there is no web framework and nothing is loaded from the internet.

| File | |
|---|---|
| `experiments.py` | the experiments: settings, checks, how each runs and is analysed |
| `instrument.py` | the only place the AD3 is opened: one thread, one owner, safe state on every way out |
| `simulator.py` | the simulated AD3 and water sample |
| `session.py`, `runs.py` | one run from start to saved files; reading runs back |
| `server.py`, `static/` | the server and the page |

A new experiment is a class in `experiments.py`; the page builds its form from the class. Tests: `py -3 -m pytest tests/test_webui.py`.
