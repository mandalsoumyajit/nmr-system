"""v1 bring-up: the receive noise to expect with the ADG619 adapter (ad3_adapter_board.py) in place.  No hardware.
Usage: adapter_noise_model.py          writes 2026-12-24_noise_source/adapter_model.png and .json next to scripts/
W1's noise reaches CH1 through a linear path, so its measured part (W1 connected, less W1 unplugged) shrinks by what the switch takes off
W1 at the AFE's input; the rest (W1 unplugged) stays.  The switch is a capacitor from the datasheet's off isolation (Rev. D: -67 dB at
1 MHz, about -46 dB at 17.5 MHz in Figure 12, 50 ohm), its own 4 ohm and 49.9 ohm closing the cable's end to ground.  'pessimistic' takes
the 1 MHz figure at 20 dB a decade and doubles the capacitance for the board round it."""
import json
import pathlib

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent.parent / "2026-12-24_noise_source"
FREQS = (17.33e6, 17.46e6, 17.85e6, 20e6)
FIG12_DB, TABLE_DB = -46.0, -67.0                       # at 17.5 MHz; at 1 MHz
R_SER, R_OFF, R_ON, R_AFE, C_S = 47.0, 49.9, 4.0, 49.9, 25e-12
KT4 = 4 * 1.38e-23 * 300


def coupling_f(db, f):
    """The capacitor that gives this isolation into 50 ohm: |Vout / Vs| = w C 50."""
    return 10 ** (db / 20) / (2 * np.pi * f * 50)


def w1_ratio(f, c_off):
    """W1 at the AFE's input with the switch off, over W1 there today (its 50 ohm into 49.9)."""
    w = 2 * np.pi * f
    load = 1 / (1 / R_AFE + 1 / (R_OFF + R_ON))
    source = 1 / (1 / R_SER + 1j * w * C_S)             # behind 47 ohm, with the open contact's capacitance
    v = 1 / (1 + 1j * w * C_S * R_SER) * load / (load + source + 1 / (1j * w * c_off))
    return abs(v) / (R_AFE / (R_AFE + 50.0))


def transmitter_own(rf1=909.0, rg1=604.0, g2=8.50, rf2=634.0, rg2=84.5, w1=110e-9):
    """The transmit amplifiers' own noise over W1's, at the amplifiers' outputs (THS3092: 2 nV and 13 pA per rtHz)."""
    out = lambda g, rf, rg: (2e-9 * g) ** 2 + (13e-12 * rf) ** 2 + KT4 * rf + KT4 * rg * (rf / rg) ** 2
    g1 = 1 + rf1 / rg1
    return np.sqrt(out(g1, rf1, rg1) * g2 ** 2 + 2 * out(g2, rf2, rg2)) / (0.5 * g1 * g2 * w1)


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.ndimage import median_filter
    con, off = np.load(HERE / "w1_connected.npz"), np.load(HERE / "w1_off_at_ad3.npz")
    f, a, b, cl = con["f"], *(median_filter(x, 61) for x in (con["rx"], off["rx"], off["cl"]))
    w1 = np.clip(a - b, 0, None)
    cases = {"expected": coupling_f(FIG12_DB, 17.5e6), "pessimistic": 2 * coupling_f(TABLE_DB, 1e6)}
    psd = {k: b + w1 * w1_ratio(f, c) ** 2 for k, c in cases.items()}
    at = lambda p, c: float(np.sqrt(np.median(p[np.abs(f - c) < 5e4])) * 1e6)
    rows = []
    for c in FREQS:
        r = {"mhz": c / 1e6, "today": at(a, c), "w1_unplugged": at(b, c), "receiver_clamped": at(cl, c)}
        for k, cap in cases.items():
            r[k] = at(psd[k], c)
            r[f"{k}_w1_part"] = at(w1, c) * w1_ratio(c, cap)
            r[f"{k}_w1_at_afe_db"] = 20 * np.log10(w1_ratio(c, cap))
            r[f"{k}_gain_db"] = 20 * np.log10(r["today"] / r[k])
        r["transmitter_own"] = at(w1, c) * transmitter_own()
        rows.append({k: round(float(v), 3) for k, v in r.items()})
        print(rows[-1])
    print("switch, pF:", {k: round(c * 1e12, 2) for k, c in cases.items()}, " transmit amplifiers' own noise over W1's: %.3f" % transmitter_own())
    print("isolation that would cost 0.1 dB at 17.46 MHz: %.0f dB" % (20 * np.log10(np.sqrt(10 ** 0.01 - 1) * at(b, 17.46e6) / at(w1, 17.46e6))))
    (HERE / "adapter_model.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    for p, col, lab in ((a, "#d1495b", "today, W1 connected (measured)"), (psd["expected"], "#1f77b4", "with the ADG619 adapter (model)"), (cl, "0.6", "receiver alone, input clamped (measured)")):
        ax.semilogy(f / 1e6, np.sqrt(p) * 1e6, color=col, lw=2, label=lab)
    ax.axvline(17.46, color="k", ls=":", lw=1)
    r = rows[1]
    for y, col in ((r["today"], "#d1495b"), (r["expected"], "#1f77b4")):
        ax.plot(17.46, y, "o", ms=8, color=col, mec="w", mew=1.5)
        ax.annotate(f"{y:.1f}", (17.46, y), xytext=(-9, 5), textcoords="offset points", ha="right", fontsize=11)
    ax.set(xlim=(16.8, 20.8), ylim=(0.8, 60), xlabel="frequency (MHz)", ylabel="noise at CH1 (uV/rtHz)", title="Receive noise: today, and expected with W1 switched off (dotted: 17.46 MHz)")
    ax.set_yticks([1, 3, 10, 30], ["1", "3", "10", "30"])
    ax.minorticks_off()
    ax.grid(alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=10, frameon=False)
    fig.tight_layout()
    fig.savefig(HERE / "adapter_model.png", dpi=120)


if __name__ == "__main__":
    main()
