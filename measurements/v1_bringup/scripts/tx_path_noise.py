"""v1 bring-up: how W1's idle noise gets past the crossed diodes and the open T/R switch.  Nothing is transmitted.
Usage: tx_path_noise.py [repeats=3]          about 15 s.  Writes <date>_noise_source/tx_path.json and .npz next to scripts/
The noise at CH1 (uV/rtHz) with W1 idle at 0 V and the clamp off, for each choice of closed switches in the probe's ADGS5412:
SW1, SW2 join the transmitter's two legs to the match, SW3, SW4 the receiver's.  RX is SW3 + SW4."""
import datetime
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from nmr_ad3 import AD3, calib  # noqa: E402

STATES = {"RX": 0x0C, "all open": 0x00, "RX + SW1": 0x0D, "RX + SW2": 0x0E, "RX + SW1 + SW2": 0x0F, "SW3 only": 0x04, "SW4 only": 0x08,
          "SW1 + SW2 only": 0x03}
FREQS = (17.33e6, 17.46e6, 17.85e6, 20e6)


def reading(ad3, word, clamped=False):
    trs, rx = calib.trs, calib.trs.RX
    trs.RX = word                                       # hold_rx's frame
    try:
        for left in range(7, -1, -1):
            try:
                s = calib.noise_spectrum(ad3, f0_hz=17.46e6, seconds=0.1, compare_clamped=clamped)
                return s.f_rf_hz, s.psd_clamped_v2_hz if clamped else s.psd_v2_hz
            except calib.rec.StreamError:               # the USB stream lost a page
                if not left:
                    raise
    finally:
        trs.RX = rx


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    psd = {k: [] for k in STATES}
    with AD3() as ad3:
        for _ in range(n):
            for k, w in STATES.items():
                f, p = reading(ad3, w)
                psd[k].append(p)
        clamped = reading(ad3, calib.trs.RX, True)[1]
    med = {k: np.median(v, axis=0) for k, v in psd.items()}
    med["clamped"] = clamped
    at = lambda p, c: float(np.sqrt(np.median(p[np.abs(f - c) < 5e4])) * 1e6)
    print(f"{'closed':18s}" + "".join(f"{c / 1e6:9.2f}" for c in FREQS) + "  MHz   (each repeat at 17.46)")
    table = {}
    for k, p in med.items():
        table[k] = [round(at(p, c), 2) for c in FREQS]
        print(f"{k:18s}" + "".join(f"{v:9.2f}" for v in table[k]) + "   " + " ".join(f"{at(q, 17.46e6):.2f}" for q in psd.get(k, [])))
    out = HERE.parent / f"{datetime.date.today().isoformat()}_noise_source"
    out.mkdir(exist_ok=True)
    (out / "tx_path.json").write_text(json.dumps({"mhz": [c / 1e6 for c in FREQS], "uv_rthz": table}, indent=1) + "\n", encoding="utf-8")
    np.savez_compressed(out / "tx_path.npz", f=f, **{k.replace(" ", "_"): v.astype(np.float32) for k, v in med.items()})


if __name__ == "__main__":
    main()
