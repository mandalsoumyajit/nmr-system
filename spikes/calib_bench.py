"""The calibration and utility sequences (nmr_ad3.calib, WP6) on the bench AD3: W1 -> CH1 by a cable,
NOTHING on the header (the T/R lines toggle into nothing), buffer configuration 0.

1. frequency sweep: 31 points from 18.15 to 18.45 MHz, each on its target by moving tE, with the
   synthetic echoes scaled by a Lorentzian line at 18.300 MHz, 60 kHz wide: the peak found, and how
   close each f_TX came to its target.
2. noise spectrum: W1 idle, the T/R lines held in RX and then clamped (no AFE: the two should be the
   same), direct (125 MS/s single buffers) and as the acquisitions record (8.33 MS/s, band-pass
   sampled).  Without the AFE's band-pass the second folds every zone in.  Cross-check: W1 idle into
   CH1 read 159 nV/rtHz at f0 in spikes/w1_characterise.py.
3. nutation: W1's drive from 0.05 to 0.95 V with the synthetic echoes following sin(pi V / 0.8 V),
   and the 90's gate value alone, a 90 at 0.45.
4. lock-in: CH1 against W1's on-device loopback from 15 to 21 MHz, twice: the cable's transfer, its
   delay from the phase slope, and how well the measurement repeats (what an S11 through a fixture
   would rest on).

    python spikes/calib_bench.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import calib, cpmg  # noqa: E402

RES = pathlib.Path(__file__).resolve().parent.parent / "results"
P = cpmg.CPMGParams(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=50e-3, n_echoes=100,
                    n_scans=2, phase_cycle="pap", repetition_s=0.2, max_retries=4)


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M")}
    with AD3(config=0) as ad3:
        t0 = time.time()
        line = calib.SyntheticLine(18.300e6, 60e3)
        fs_ = calib.frequency_sweep(ad3, P, list(np.linspace(18.15e6, 18.45e6, 31)), synthetic_line=line)
        out["frequency_sweep"] = {"f_tx_hz": fs_.f_tx_hz.tolist(), "target_hz": fs_.target_hz.tolist(),
                                  "amplitude_v": fs_.amplitude_v.tolist(), "f0_hz": fs_.f0_hz, "f0_err_hz": fs_.f0_err_hz,
                                  "fwhm_hz": fs_.fwhm_hz, "worst_f_error_hz": float(np.max(np.abs(fs_.f_tx_hz - fs_.target_hz))),
                                  "pulse_checks_ok": all(c.ok for pt in fs_.points for c in pt.pulse_checks),
                                  "seconds": time.time() - t0, "describe": fs_.describe()}
        calib.plot(fs_, str(RES / "calib_frequency_sweep.png"), "frequency sweep, bench AD3 (synthetic line at 18.300 MHz)")
        print(fs_.describe())

        out["noise"] = {}
        for name, kw in (("direct", {"direct": True, "n_buffers": 64}), ("bandpass", {"seconds": 0.2})):
            t0 = time.time()
            ns = calib.noise_spectrum(ad3, **kw)
            spurs = ns.spurs[:10]
            out["noise"][name] = {"fs_hz": ns.fs_hz, "density_nv": ns.density_v_rthz * 1e9,
                                  "density_clamped_nv": ns.density_clamped_v_rthz * 1e9,
                                  "rms_in_band_uv": ns.rms_in_band_v * 1e6, "probe_excess_db": ns.probe_excess_db,
                                  "spurs": spurs, "seconds": time.time() - t0, "describe": ns.describe()}
            calib.plot(ns, str(RES / f"calib_noise_{name}.png"), f"noise, W1 idle into CH1, {name} (bench AD3, no AFE)")
            print(ns.describe())

        out["nutation"] = {}
        for mode, vals, x90 in (("amplitude", np.linspace(0.05, 0.95, 19), 0.4), ("excite", np.linspace(0.05, 1.0, 20), 0.45)):
            t0 = time.time()
            nu = calib.nutation(ad3, P, list(vals), mode=mode, synthetic_x90=x90)
            out["nutation"][mode] = {"values": nu.values.tolist(), "amplitude_v": nu.amplitude_v.tolist(),
                                     "x90": nu.x90, "x90_err": nu.x90_err, "programmed_x90": x90, "a_v": nu.a_v,
                                     "pulse_checks_ok": all(c.ok for pt in nu.points for c in pt.pulse_checks),
                                     "seconds": time.time() - t0, "describe": nu.describe()}
            calib.plot(nu, str(RES / f"calib_nutation_{mode}.png"), f"nutation ({mode}), bench AD3 (synthetic 90 at {x90})")
            print(nu.describe(), f"(programmed {x90})")

        f = list(np.linspace(15e6, 21e6, 61))
        runs = []
        for _ in range(2):
            t0 = time.time()
            runs.append(calib.lockin_sweep(ad3, f, amplitude_v=0.2))
            took = time.time() - t0
        m1, m2 = runs[0].ratio, runs[1].ratio
        ph = np.unwrap(np.angle(m1))
        slope = np.polyfit(2 * np.pi * np.asarray(f), ph, 1)[0]
        out["lockin"] = {"freqs_hz": f, "ratio_re": m1.real.tolist(), "ratio_im": m1.imag.tolist(),
                         "abs_min": float(np.abs(m1).min()), "abs_max": float(np.abs(m1).max()),
                         "delay_ns": -slope * 1e9, "repeat_max_abs_diff": float(np.max(np.abs(m1 - m2))),
                         "repeat_max_phase_diff_deg": float(np.max(np.abs(np.degrees(np.angle(m1 / m2))))),
                         "ref_mv": float(runs[0].ref_v.mean() * 1e3), "seconds_per_sweep": took}
        L = out["lockin"]
        print(f"lock-in: |CH1 / W1 loopback| {L['abs_min']:.4f}-{L['abs_max']:.4f}, delay {L['delay_ns']:.2f} ns, "
              f"repeats to {L['repeat_max_abs_diff']:.2e} ({L['repeat_max_phase_diff_deg']:.3f} deg), {took:.1f} s a sweep")
    (RES / "calib_bench.json").write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", RES / "calib_bench.json")


if __name__ == "__main__":
    main()
