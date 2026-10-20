"""The rest of WP6 (nmr_ad3.calib) on the bench AD3: W1 -> CH1 by a cable, NOTHING on the header,
buffer configuration 0.  No AFE yet, so the receiver pieces measure the cable and CH1 itself.

1. receiver_tf with the cable as its own through: S21 must be 0 dB, and its scatter is the
   measurement's floor; at W1 = 0.3 V and at 3 mV (what CH1 gets through a 40 dB pad), the latter
   also averaged over 10 records a point.
2. receiver_compression at f0, W1 from 0.05 to 5 V: the "receiver" here is the cable, so the
   1 dB point found is CH1's own clipping.
3. track_f0 against a synthetic line drifting 1 kHz/s from 18.290 MHz, 15 updates.
4. hahn_decay with synthetic echoes, T2 = 20 ms.

    python spikes/calib2_bench.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from dataclasses import replace

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import calib, cpmg  # noqa: E402

RES = pathlib.Path(__file__).resolve().parent.parent / "results"
P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=50e-3, n_echoes=60,
                    n_scans=2, phase_cycle="pap", repetition_s=0.2, max_retries=4)


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M")}
    f = list(np.linspace(5e6, 30e6, 51))            # W1 stops at f_sys / 4 = 31.25 MHz
    with AD3(config=0) as ad3:
        out["receiver_tf"] = {}
        for amp, n_avg in ((0.3, 1), (0.003, 1), (0.003, 10)):
            t0 = time.time()
            dwell = 0.5e-3
            through = calib.measure_load(ad3, f, amplitude_v=amp, n_avg=n_avg)
            tf = calib.receiver_tf(ad3, f, through, amplitude_v=amp, n_avg=n_avg)
            g = tf.gain_db
            ph = np.degrees(np.angle(tf.s21))
            out["receiver_tf"][f"{amp}V x{n_avg}"] = {"dwell_s": dwell, "n_avg": n_avg, "gain_db_rms": float(np.sqrt(np.mean(g ** 2))),
                                            "gain_db_max": float(np.max(np.abs(g))), "phase_deg_max": float(np.max(np.abs(ph))),
                                            "through_abs_mean": float(np.abs(through).mean()), "seconds": time.time() - t0}
            r = out["receiver_tf"][f"{amp}V x{n_avg}"]
            print(f"S21 of the cable against itself, W1 {amp} V, {n_avg} x {dwell * 1e3:.1f} ms a point: {r['gain_db_rms']:.4f} dB rms, "
                  f"{r['gain_db_max']:.4f} dB worst, {r['phase_deg_max']:.3f} deg worst ({r['seconds']:.1f} s for both sweeps)")
        th = calib.measure_load(ad3, [18.292e6], amplitude_v=0.05)[0]
        comp = calib.receiver_compression(ad3, 18.292e6, list(np.geomspace(0.05, 5.0, 16)), th)
        out["compression"] = {"input_v": comp.input_v.tolist(), "output_v": comp.output_v.tolist(),
                              "gain_db": comp.gain_db.tolist(), "p1db_input_v": comp.p1db_input_v, "describe": comp.describe()}
        print(comp.describe())

        line = calib.SyntheticLine(18.290e6, 60e3, drift_hz_per_s=1000.0)
        t0 = time.time()
        tr = calib.track_f0(ad3, P, 18.290e6, 30e3, n_updates=15, synthetic_line=line)
        err = tr.f0_hz - np.array([line.centre(t) for t in tr.t_s])
        out["track_f0"] = {"t_s": tr.t_s.tolist(), "f0_hz": tr.f0_hz.tolist(), "line_hz": [line.centre(t) for t in tr.t_s],
                           "drift_hz_per_s": tr.drift_hz_per_s, "programmed_drift_hz_per_s": 1000.0,
                           "error_hz_last5_rms": float(np.sqrt(np.mean(err[-5:] ** 2))), "seconds": time.time() - t0}
        calib.plot(tr, str(RES / "calib_track_f0.png"), "f0 tracking, bench AD3 (synthetic line drifting 1 kHz/s)")
        print(tr.describe(), f"; tracking error (last 5) {out['track_f0']['error_hz_last5_rms']:.0f} Hz rms, "
                             f"{tr.t_s[-1] / len(tr.t_s):.2f} s an update")

        hd = calib.hahn_decay(ad3, replace(P, synthetic_t2_s=20e-3), [2, 10, 25, 45, 70, 100, 140, 190])
        out["hahn"] = {"echo_time_s": hd.echo_time_s.tolist(), "amplitude_v": hd.amplitude_v.tolist(), "t2_s": hd.t2_s,
                       "t2_err_s": hd.t2_err_s, "programmed_t2_s": 20e-3,
                       "pulse_checks_ok": all(c.ok for pt in hd.points for c in pt.pulse_checks)}
        calib.plot(hd, str(RES / "calib_hahn_decay.png"), "Hahn echo decay, bench AD3 (synthetic T2 = 20 ms)")
        print(hd.describe(), "(programmed 20 ms)")
    (RES / "calib2_bench.json").write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", RES / "calib2_bench.json")


if __name__ == "__main__":
    main()
