"""v1 bring-up: the gate value at which W1 is silent (nmr_ad3.cpmg.GATE_CLOSED), and what it does to a single scan on water.
Usage: gate_zero.py [f_MHz=17.46]      about 40 s; writes <date>_gate/gate_zero.png/.json next to scripts/
W1 plays one period of carrier for the whole train, the 90 in it, times a gate.  At every echo the gate is closed on the 90's slot.
If the closed value is not W1's true zero, a burst as long as the 90 lands on each echo.  First the closed value is stepped in units of
1/8192 with the 90 left out (no spins, so 0.3 s between scans); then a PAP pair on water at 0 and at GATE_CLOSED, 5 s apart.
Run it once on a new AD3: the least burst should be at GATE_CLOSED * 8192 = -8."""
import datetime
import json
import pathlib
import sys
import time
from dataclasses import replace

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import cpmg, record as rec  # noqa: E402

GRID = np.arange(-20e-6, 20.01e-6, 0.5e-6)


def params(f_mhz=17.46, **kw):
    base = dict(f0_hz=f_mhz * 1e6, t90_s=5e-6, tx_amplitude_v=3.8, echo_spacing_s=130e-6, n_echoes=120, n_scans=2, phase_cycle="pap",
                repetition_s=0.3, max_retries=8, reference="pulse180", bandwidth_hz=0.4e6)
    return cpmg.CPMGParams(**{**base, **kw})


def echo(ad3, p, closed, step=0, excite=True, recorder=None, skip=20):
    """One scan's mean echo on GRID (V), the closed 90 cells at ``closed``."""
    seq = cpmg.compile_cpmg(p, cpmg.read_limits(ad3))
    st, gate = seq.steps[step], seq.gate.copy()
    gate[2::2] = (closed or 1e-12) * (-1 if st.invert_90 else 1)       # gate_for turns the sign back; 1e-12: a zero that stays zero
    if not excite:
        gate[0] = gate[2]
    s = cpmg.acquire_scan(ad3, replace(seq, gate=gate), st, recorder)
    z = s.iq * np.exp(-1j * (s.reference_rad + np.radians(st.receiver_deg)))
    return np.mean([np.interp(c + GRID, s.t, z) for c in seq.echo_centres_s[skip:]], axis=0)


def height(e):
    return float(np.abs(e[np.abs(GRID) < 1.1e-6].mean()))


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from nmr_ad3 import AD3
    f0 = float(sys.argv[1]) if len(sys.argv) > 1 else 17.46
    out = pathlib.Path(__file__).resolve().parent.parent / f"{datetime.date.today().isoformat()}_gate"
    out.mkdir(exist_ok=True)
    codes = np.arange(-16, 5)
    with AD3(config=0) as ad3:
        ad3.safe_state()
        r = rec.Recorder(ad3)
        time.sleep(0.5)
        left = [height(echo(ad3, params(f0), c / 8192, excite=False, recorder=r)) * 1e3 for c in codes]
        time.sleep(5)
        p = params(f0, repetition_s=5.0, n_echoes=1000)
        scans = {n: [echo(ad3, p, g, k, recorder=r, skip=2) * 1e3 for k in (0, 1)] for n, g in (("0", 0.0), ("GATE_CLOSED", cpmg.GATE_CLOSED))}
    best = int(codes[np.argmin(left)])
    print("closed gate (1/8192):", " ".join(f"{c}:{v:.1f}" for c, v in zip(codes, left)), "mV")
    print(f"least at {best}/8192 (GATE_CLOSED is {cpmg.GATE_CLOSED * 8192:g}/8192); single scans on water, at the echo's centre: "
          + ", ".join(f"{n}: {height(a):.1f} and {height(b):.1f} mV" for n, (a, b) in scans.items()))
    (out / "gate_zero.json").write_text(json.dumps(dict(
        f_mhz=f0, codes=codes.tolist(), left_mv=left, best_code=best,
        water_mv={n: [np.abs(e).tolist() for e in v] for n, v in scans.items()}, grid_us=(GRID * 1e6).tolist()), indent=1) + "\n", encoding="utf-8")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.8))
    a1.plot(codes, left, "o-", color="C0")
    a1.set(xlabel="value of the closed gate (1/8192)", ylabel="burst at the echo's centre (mV at CH1)", title="No excitation: what W1 leaks")
    for n, col, lab in (("0", "C3", "gate closed at 0"), ("GATE_CLOSED", "C0", f"gate closed at {cpmg.GATE_CLOSED * 8192:g}/8192")):
        for e, ls in zip(scans[n], ("-", "--")):
            a2.plot(GRID * 1e6, np.abs(e), ls, color=col, label=f"{lab}, scan {1 if ls == '-' else 2}")
    a2.set(xlabel="time from the echo's centre (us)", ylabel="|echo| (mV at CH1)", title="Water, single scans, mean of 998 echoes")
    a2.legend()
    for a in (a1, a2):
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "gate_zero.png", dpi=110)
    print("plot", out / "gate_zero.png")


if __name__ == "__main__":
    main()
