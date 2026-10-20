"""Measure the receiver with the AD3 alone: its S21, band, gain check and noise figure
(nmr_ad3.calib, "the receiver").

The set-up: W1 (50 ohm output) through a 40 dB SMA attenuator into the AFE's RX input (J_RX_IN, the
cable from the probe board taken off); the AFE's output to CH1 through its 50 ohm feed-through, as
for an acquisition.  The through is the same attenuator and cables with the AFE replaced by a barrel,
straight into CH1's feed-through.  The attenuator is linear, so the through is taken at full drive
and the receiver at a low one.

    1. python labs/receiver_check.py through               the barrel in place of the AFE
    2. python labs/receiver_check.py measure               the AFE: S21, its band and a plot
       python labs/receiver_check.py measure --save-reference    this one is the receiver as it should be
       (later runs are checked against it: +6 dB means CH1's feed-through is missing)
    3. python labs/receiver_check.py nf                    a 50 ohm terminator on J_RX_IN, W1 off it:
                                                           the noise at CH1 referred to the input
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3, calib  # noqa: E402


def freqs(args) -> list[float]:
    return list(np.linspace(args.f_lo, args.f_hi, args.points))


def cmd_through(args) -> None:
    f = freqs(args)
    with AD3(config=0) as ad3:
        input("The barrel in place of the AFE (attenuator straight into CH1's feed-through), then Enter ")
        m = calib.measure_load(ad3, f, amplitude_v=args.through_v, n_avg=args.n_avg)
    np.savez(args.through, freqs_hz=np.array(f), ratio=m)
    print(f"through saved to {args.through}: |m| {np.abs(m).min():.2e}-{np.abs(m).max():.2e} (the attenuator and cables)")


def _tf(ad3, args) -> calib.ReceiverTF:
    z = np.load(args.through)
    return calib.receiver_tf(ad3, list(z["freqs_hz"]), z["ratio"], f0_hz=args.f0, amplitude_v=args.drive_v,
                             n_avg=args.n_avg)


def cmd_measure(args) -> None:
    with AD3(config=0) as ad3:
        input("The AFE in place (W1 through the attenuator into J_RX_IN, its output to CH1), then Enter ")
        tf = _tf(ad3, args)
    print(tf.describe())
    ref = pathlib.Path(args.reference)
    if args.save_reference:
        ref.write_text(json.dumps({"s21_at_f0_db": tf.gain_at_db(args.f0), "f0_hz": args.f0}) + "\n")
        print(f"saved as the reference ({ref})")
    elif ref.exists():
        print(tf.check(json.loads(ref.read_text())["s21_at_f0_db"]))
    if args.plot:
        calib.plot(tf, args.plot, "receiver S21")
    np.savez(args.out, freqs_hz=tf.freqs_hz, s21=tf.s21)


def cmd_nf(args) -> None:
    z = np.load(args.out)
    tf = calib.ReceiverTF(z["freqs_hz"], z["s21"], args.f0, True)
    with AD3(config=0) as ad3:
        input("A 50 ohm terminator on J_RX_IN (W1 off it), then Enter ")
        ns = calib.noise_spectrum(ad3, f0_hz=args.f0, compare_clamped=False)
    r = calib.noise_figure(ns, tf)
    print(ns.describe())
    print(f"S21 {r['s21_db']:.2f} dB: {r['input_referred_v_rthz'] * 1e9:.3f} nV/rtHz at the input against a matched "
          f"50 ohm source's {r['matched_source_v_rthz'] * 1e9:.3f}: NF {r['nf_db']:.2f} dB")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("through", "measure", "nf"))
    ap.add_argument("--f0", type=float, default=18.292e6)
    ap.add_argument("--f-lo", type=float, default=5e6)
    ap.add_argument("--f-hi", type=float, default=30e6, help="below W1's f_sys / 4 = 31.25 MHz")
    ap.add_argument("--points", type=int, default=101)
    ap.add_argument("--through-v", type=float, default=2.0, help="W1 for the through, V")
    ap.add_argument("--drive-v", type=float, default=0.3, help="W1 for the receiver, V (1.5 mV at the input behind 40 dB)")
    ap.add_argument("--n-avg", type=int, default=4, help="records averaged per frequency")
    ap.add_argument("--through", default="receiver_through.npz")
    ap.add_argument("--out", default="receiver_s21.npz")
    ap.add_argument("--reference", default="receiver_reference.json")
    ap.add_argument("--save-reference", action="store_true")
    ap.add_argument("--plot", default="receiver_s21.png")
    args = ap.parse_args()
    {"through": cmd_through, "measure": cmd_measure, "nf": cmd_nf}[args.command](args)


if __name__ == "__main__":
    main()
