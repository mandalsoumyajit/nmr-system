"""v1 bring-up: CPMG with W1's hold line (DIO12, nmr_ad3.cpmg.w1_hold) playing and not, and the pin read back during the scans.
Usage: cpmg_hold.py [f_MHz=17.46] [sample=oil] [wait_s=1]      about 20 s; writes <date>_dio12/cpmg_hold.png/.json/.npz next to scripts/
       cpmg_hold.py plot <folder>                   redraws a run
With an adapter that has nothing on DIO12 the echoes must be the same either way.  PAP pairs, on / off / on / off,
wait_s from the end of one scan to the next (water needs 5)."""
import ctypes
import datetime
import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from nmr_ad3 import cpmg, dwf_api as api, hardware as hw, record as rec  # noqa: E402

GRID = np.arange(-20e-6, 20.01e-6, 0.5e-6)
DIV = 4                                                 # DigitalIn at 32 ns: 0.5 ms, the 90 and the first 180s


class Pins:
    """DigitalIn on the scan's own trigger: armed when the record starts, read when it ends."""

    def __init__(self, ad3, recorder):
        self.h, self.dwf, self.words = ad3.hdwf, ctypes.cdll.dwf, None
        start, wait = recorder.start, recorder.wait
        recorder.start = lambda *a, **k: (self.arm(), start(*a, **k))[1]
        recorder.wait = lambda *a, **k: (wait(*a, **k), self.read())[0]

    def arm(self):
        d, h, n = self.dwf, self.h, ctypes.c_int()
        d.FDwfDigitalInReset(h)
        d.FDwfDigitalInBufferSizeInfo(h, ctypes.byref(n))
        self.n = min(n.value, 16384)
        d.FDwfDigitalInAcquisitionModeSet(h, ctypes.c_int(api.ACQMODE_SINGLE))
        d.FDwfDigitalInDividerSet(h, ctypes.c_uint(DIV))
        d.FDwfDigitalInSampleFormatSet(h, ctypes.c_int(16))
        d.FDwfDigitalInBufferSizeSet(h, ctypes.c_int(self.n))
        d.FDwfDigitalInTriggerSourceSet(h, ctypes.c_ubyte(api.TRIGSRC_PC))
        d.FDwfDigitalInTriggerPositionSet(h, ctypes.c_uint(self.n))
        d.FDwfDigitalInConfigure(h, ctypes.c_int(1), ctypes.c_int(1))

    def read(self):
        sts, buf = ctypes.c_ubyte(), (ctypes.c_uint16 * self.n)()
        self.dwf.FDwfDigitalInStatus(self.h, ctypes.c_int(1), ctypes.byref(sts))
        self.words = None
        if sts.value == api.DWF_STATE_DONE:
            self.dwf.FDwfDigitalInStatusData(self.h, buf, ctypes.c_int(2 * self.n))
            self.words = np.frombuffer(buf, np.uint16).copy()
        self.dwf.FDwfDigitalInReset(self.h)


def plot(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d, meta = np.load(out / "cpmg_hold.npz"), json.loads((out / "cpmg_hold.json").read_text(encoding="utf-8"))
    ec, t = d["echo_s"], np.arange(len(d["pins"])) * DIV / 125e6
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12.5, 4.6), width_ratios=(1, 1.3))
    w = d["pins"]
    m = t < 130e-6
    gate, hold = (w >> 10) & 1, (w >> hw.W1_HOLD_DIO) & 1
    pulses = np.zeros(len(t))
    for a, b in d["pulses_us"]:
        pulses[(t * 1e6 >= a) & (t * 1e6 <= b)] = 1
    for i, (y, lab, col) in enumerate(((gate | hold, "W1 let through\n(either line high)", "#444"), (hold, "DIO12 (new)", "#1f77b4"), (gate, "DIO10, TR_GATE", "#888"), (pulses, "RF pulses\n(programmed)", "#d1495b"))):
        a1.fill_between(t[m] * 1e6, i * 1.4, i * 1.4 + y[m], step="post", color=col)
        a1.text(-3, i * 1.4 + 0.5, lab, ha="right", va="center", fontsize=9)
    a1.set(yticks=[], xlabel="time (us)", title="Lines read back during the scan", xlim=(0, 130))
    for on, a, first in zip(d["on"], d["amps_mv"], (1, 1, 0, 0)):
        n = len(a) // 10
        a2.plot(ec[:n * 10].reshape(n, 10).mean(1) * 1e3, a.real[:n * 10].reshape(n, 10).mean(1), "-" if on else "--", lw=1.3, color="#1f77b4" if on else "#d1495b",
                label=("DIO12 on" if on else "DIO12 off") if first else None)
    a2.set(xlabel="time (ms)", ylabel="echo at CH1 (mV)", title=f"{meta['sample'].capitalize()}, 2 scans each, mean of 10 echoes", ylim=(0, None))
    a2.legend(frameon=False)
    a2.grid(alpha=0.25)
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "cpmg_hold.png", dpi=120)


def main():
    from nmr_ad3 import AD3
    if sys.argv[1:2] == ["plot"]:
        return plot(pathlib.Path(sys.argv[2]))
    f0 = float(sys.argv[1]) if len(sys.argv) > 1 else 17.46
    sample = sys.argv[2] if len(sys.argv) > 2 else "oil"
    wait_s = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    out = pathlib.Path(__file__).resolve().parent.parent / f"{datetime.date.today().isoformat()}_dio12"
    out.mkdir(exist_ok=True)
    p = cpmg.CPMGParams(f0_hz=f0 * 1e6, t90_s=5e-6, t180_s=10e-6, tx_amplitude_v=3.8, echo_spacing_s=130e-6, n_echoes=1000, n_scans=2,
                        phase_cycle="pap", repetition_s=wait_s + 0.14, max_retries=8, reference="pulse180", bandwidth_hz=0.4e6)
    real, runs = cpmg.w1_hold, []
    with AD3(config=0) as ad3:
        st = ad3.safe_state()
        print(f"V+ {st.vplus_v:.2f} V, V- {st.vminus_v:.2f} V")
        time.sleep(0.5)
        seq = cpmg.compile_cpmg(p, cpmg.read_limits(ad3))
        r = rec.Recorder(ad3)
        pins = Pins(ad3, r)
        for on in (True, False, True, False):
            cpmg.w1_hold = real if on else (lambda s: np.zeros_like(real(s)))
            z, words, tries = 0, None, []
            for step in seq.steps:
                s = cpmg.acquire_scan(ad3, seq, step, r)
                iq = s.iq * np.exp(-1j * (s.reference_rad + np.radians(step.receiver_deg)))
                z = z + np.array([np.interp(c + GRID, s.t, iq) for c in seq.echo_centres_s]) / len(seq.steps)
                words = pins.words if words is None else words
                tries.append(s.attempts if hasattr(s, "attempts") else None)
            runs.append((on, z, words, tries))
    cpmg.w1_hold = real
    t = np.arange(len(runs[0][2])) * DIV / 125e6
    ec, win, rows = np.array(seq.echo_centres_s), np.abs(GRID) <= 5e-6, []
    amps = [z[:, win].mean(1) for _, z, _, _ in runs]
    rot = np.exp(-1j * np.angle(sum(a[1:200].mean() for a in amps)))
    amps = [a * rot * 1e3 for a in amps]
    for (on, z, w, tries), a in zip(runs, amps):
        b = (w >> hw.W1_HOLD_DIO) & 1
        e = t[np.flatnonzero(np.diff(b.astype(int))) + 1] * 1e6
        T2s = np.geomspace(0.02, 5, 300)
        A = np.exp(-ec / T2s[:, None])
        fit = (A @ a.real) / (A * A).sum(1)
        k = int(np.argmin(((a.real - fit[:, None] * A) ** 2).sum(1)))
        rows.append(dict(dio12=on, edges_us=[round(float(x), 2) for x in e], first_echoes_mv=float(a.real[1:51].mean()), t2_s=float(T2s[k]),
                         fit_mv=float(fit[k]), noise_per_echo_mv=float(np.std(np.diff(a.imag)) / np.sqrt(2)), attempts=tries))
        print(rows[-1])
    q = seq.pulses(seq.steps[0])[0]
    print(f"the 90: {q.start_s * 1e6:.2f} to {q.end_s * 1e6:.2f} us")
    np.savez_compressed(out / "cpmg_hold.npz", echo_s=ec, grid_s=GRID, on=[o for o, *_ in runs], amps_mv=np.array(amps),
                        pulses_us=[(x.start_s * 1e6, x.end_s * 1e6) for x in seq.pulses(seq.steps[0])[:4]], mean_echo_mv=np.array([(z[1:200].mean(0) * rot * 1e3) for _, z, _, _ in runs]), pins=runs[0][2][:4096])
    (out / "cpmg_hold.json").write_text(json.dumps(dict(f_mhz=f0, sample=sample, wait_s=wait_s, pulse90_us=[q.start_s * 1e6, q.end_s * 1e6], runs=rows), indent=1) + "\n", encoding="utf-8")
    plot(out)


if __name__ == "__main__":
    main()
