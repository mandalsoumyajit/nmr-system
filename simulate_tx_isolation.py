"""Transmitter noise leaking into the probe in receive, and what crossed diodes in series with the
transmitter do about it (Software scope F5, RF doc section 12.7 item 10).

In RX, SW1/SW2 (ADGS5412) are open, but each THS3092 output still couples into the match through
the open switch.  The noise it carries is W1's idle noise (about 95 nV/rtHz at f0, measured on
the bench AD3) times the transmitter's 5.53, plus the THS3092's own (~25 nV/rtHz differential).

One leg is simulated (the two legs are mirror images; the W1 part is anti-phase between them, so
the differential leak is twice one leg's, the THS3092 part is uncorrelated, so sqrt(2) times):

    amplifier (0 ohm) - R_ISO 4.99 - [diodes] - 15 cm 50 ohm coax - [diodes] - S1 (OFF) - match

with the match at f0 a 50 ohm load per leg (the matched tank, the RX path on through SW3/SW4).
The switch is either the vendor model (ADGS5412.sub: 0.40 pF of feedthrough, so about -59 dB),
or the vendor model plus extra S-D capacitance chosen so the datasheet's own test (Figure 31:
50 ohm source and load) gives Figure 18's measured -32.8 dB at 18.29 MHz.  Diodes: none, one
crossed pair, two pairs in series; 1N4148 (Cjo 4 pF) or BAS16HY (Rohm, Cjo 0.64 pF); on the AFE
side of the coax or at the probe's S1.

Large signal: the same chain with the switch ON, the full 10.2 V pk per leg at f0, to see what
the diodes cost in transmit (amplitude, harmonics).

    python simulate_tx_isolation.py
"""

from __future__ import annotations

import json
import pathlib

import numpy as np

import subprocess

from simulate_tx_rx_detuning_ltspice import ADGS5412_SUB, LTSPICE_EXE, run_ltspice_batch

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE / "ltspice_sim" / "tx_isolation"
F0 = 18.292e6
DATASHEET_ISO_DB = -32.8          # ADGS5412 Figure 18 at 18.29 MHz (-38 dB at 10 MHz, 20 dB/decade)
W1_IDLE = 95e-9                   # W1's idle noise at f0, V/rtHz (bench AD3, spikes/w1_characterise.py)
KT4 = 4 * 1.380649e-23 * 300.0


def ths_noise_diff(rf: float, rg: float) -> float:
    """The two THS3092 stages' own output noise, differential, V/rtHz (SLOS428: 2 nV/rtHz, 13 pA/rtHz)."""
    g = 1 + rf / rg
    leg2 = (2e-9 * g) ** 2 + (13e-12 * rf) ** 2 + KT4 * rf + KT4 * rg * (rf / rg) ** 2
    return float(np.sqrt(2 * leg2))


MODEL_NAME = {"1N4148": "1N4148", "BAS16HY": "BAS16HY", "BAS16J max": "BAS16J"}
GAINS = {"as built (825/182, x5.53)": (825.0, 182.0), "new (634/84.5, x8.50)": (634.0, 84.5)}
RX_NOISE = 1.59e-9                # the receiver's input-referred noise at the match (probe + switch + LNA), V/rtHz
PROBE_THERMAL = 1.29e-9           # 100 ohm differential, V/rtHz
DIODES = {"1N4148": ".model 1N4148 D(Is=2.52n Rs=.568 N=1.752 Cjo=4p M=.4 tt=20n Iave=200m Vpk=75)",
          "BAS16J max": ".model BAS16J D(Is=10.825E-15 N=0.9242 Rs=896.25E-3 Ikf=1.7426E-6 Cjo=1.5p M=0.0662 "
                        "Vj=0.6504 Isr=9.7471E-9 Bv=100 Tt=4.5428E-9 Iave=0.25 Vpk=100)",
          "BAS16HY": ".model BAS16HY D(Is=10.825E-15 N=0.9242 Rs=896.25E-3 Ikf=1.7426E-6 Cjo=640.32E-15 M=0.0662 "
                     "Vj=0.6504 Isr=9.7471E-9 Bv=100 Tt=4.5428E-9 Iave=0.215 Vpk=100)"}


def switch_block(extra_pf: float, on: bool) -> str:
    """S1 between node s (transmitter side) and node match (D1, MATCH_P)."""
    ctrl = 5 if on else 0
    extra = f"CX s match {extra_pf}p\n" if extra_pf > 0 else ""
    return (f"VDD vdd 0 12\nVSS vss 0 -12\nVIN ctrl 0 {ctrl}\n"
            f"X1 ctrl match s vss 0 vdd ADGS5412\n{extra}")


def pair(a: str, b: str, model: str, tag: str) -> str:
    return f"D{tag}a {a} {b} {model}\nD{tag}b {b} {a} {model}\n"


def chain(diodes: str | None, n_pairs: int, place: str) -> str:
    """R_ISO, diodes, coax: from node a (after R_ISO) to node s (S1)."""
    coax_in = "a"
    out = ""
    if diodes and place == "afe":
        out += _pairs("a", "c0", MODEL_NAME[diodes], n_pairs)
        coax_in = "c0"
    out += f"T1 {coax_in} 0 c1 0 Z0=50 Td=0.75n\n"
    if diodes and place == "probe":
        out += _pairs("c1", "s", MODEL_NAME[diodes], n_pairs)
    else:
        out += "RJ c1 s 1m\n"
    return out


def _pairs(a: str, b: str, model: str, n: int) -> str:
    nodes = [a] + [f"m{k}" for k in range(1, n)] + [b]
    s = ""
    for k in range(n):
        s += pair(nodes[k], nodes[k + 1], model, f"{k}")
        if 0 < k + 1 < n:
            s += f"CM{k} {nodes[k + 1]} 0 0.3p\nRM{k} {nodes[k + 1]} 0 1Meg\n"
    return s


def leak_db(extra_pf: float, diodes: str | None, n_pairs: int, place: str) -> float:
    net = f"""* TX -> match leak, one leg, RX (S1 open)
.lib "{ADGS5412_SUB}"
{DIODES[diodes] if diodes else ""}
V1 amp 0 AC 1
RISO amp a 4.99
{chain(diodes, n_pairs, place)}RB s 0 1Meg
{switch_block(extra_pf, on=False)}RL match 0 50
.ac list {F0}
.end
"""
    tag = f"leak_{extra_pf:.2f}_{diodes or 'none'}_{n_pairs}_{place}".replace(".", "p").replace(" ", "_")
    _, d = run_ltspice_batch(WORK / f"{tag}.cir", net)
    return float(20 * np.log10(abs(d["v(match)"][0])))


def datasheet_test_db(extra_pf: float) -> float:
    """Figure 31's setup: 50 ohm source into S, 50 ohm load at D, switch open."""
    net = f"""* ADGS5412 off isolation, datasheet setup
.lib "{ADGS5412_SUB}"
V1 src 0 AC 2
RS src s 50
{switch_block(extra_pf, on=False)}RL match 0 50
.ac list {F0}
.end
"""
    _, d = run_ltspice_batch(WORK / (f"ds_{extra_pf:.2f}".replace(".", "p") + ".cir"), net)
    return float(20 * np.log10(abs(d["v(match)"][0])))


def calibrate_extra_pf() -> tuple[float, float]:
    xs = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    ys = [datasheet_test_db(x) for x in xs]
    return float(np.interp(DATASHEET_ISO_DB, ys, xs)), ys[0]


def read_tran(raw: pathlib.Path) -> dict[str, np.ndarray]:
    """An LTspice ASCII transient .raw: {variable: values} (the AC parser needs a frequency axis)."""
    lines = raw.read_text(encoding="utf-8", errors="ignore").splitlines()
    names, n_pts, start = [], 0, 0
    in_vars = False
    for i, line in enumerate(lines):
        if line.startswith("No. Points:"):
            n_pts = int(line.split(":")[1])
        elif line.startswith("Variables:"):
            in_vars = True
        elif line.startswith("Values:"):
            start = i + 1
            break
        elif in_vars and line.strip():
            names.append(line.split()[1].lower())
    vals = np.zeros((n_pts, len(names)))
    k = -1
    j = 0
    for line in lines[start:]:
        parts = line.split()
        if not parts:
            continue
        if len(parts) == 2:
            k = int(parts[0])
            j = 0
            vals[k, j] = abs(float(parts[1])) if j == 0 else float(parts[1])
        else:
            vals[k, j] = float(parts[0])
        j += 1
    return {nm: vals[:, i] for i, nm in enumerate(names)}


def tx_large_signal(diodes: str | None, n_pairs: int, place: str) -> dict:
    net = f"""* TX through the chain, switch ON, full drive
.lib "{ADGS5412_SUB}"
{DIODES[diodes] if diodes else ""}
V1 amp 0 SINE(0 10.2 {F0})
RISO amp a 4.99
{chain(diodes, n_pairs, place)}RB s 0 1Meg
{switch_block(0.0, on=True)}RL match 0 50
.tran 0 3.0u 1.0u 0.5n
.options plotwinsize=0
.end
"""
    tag = f"tx_{diodes or 'none'}_{n_pairs}_{place}".replace(" ", "_")
    cir = WORK / f"{tag}.cir"
    cir.write_text(net, encoding="ascii")
    subprocess.run([str(LTSPICE_EXE), "-b", "-ascii", str(cir)], check=True)
    d = read_tran(cir.with_suffix(".raw"))
    t, v = d["time"], d["v(match)"]
    tu = np.linspace(t[0], t[-1], 8192)
    vu = np.interp(tu, t, v)
    m = np.column_stack([np.cos(2 * np.pi * k * F0 * tu) for k in (1, 2, 3, 5)] +
                        [np.sin(2 * np.pi * k * F0 * tu) for k in (1, 2, 3, 5)] + [np.ones_like(tu)])
    c, *_ = np.linalg.lstsq(m, vu, rcond=None)
    amps = [np.hypot(c[i], c[i + 4]) for i in range(4)]
    return {"fundamental_V": float(amps[0]),
            "h2_dBc": float(20 * np.log10(amps[1] / amps[0])), "h3_dBc": float(20 * np.log10(amps[2] / amps[0])),
            "h5_dBc": float(20 * np.log10(amps[3] / amps[0]))}


def snr_loss_db(leak_db_one_leg: float, rf: float = 825.0, rg: float = 182.0) -> tuple[float, float]:
    h = 10 ** (leak_db_one_leg / 20)
    g = 1 + rf / rg
    leak = h * np.hypot(W1_IDLE * g, ths_noise_diff(rf, rg))
    leak_ths_only = h * ths_noise_diff(rf, rg)
    loss = 10 * np.log10(1 + (leak / RX_NOISE) ** 2)
    loss_muted = 10 * np.log10(1 + (leak_ths_only / RX_NOISE) ** 2)
    return float(loss), float(loss_muted)


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    extra, vendor_ds = calibrate_extra_pf()
    print(f"ADGS5412 open, datasheet test at f0: vendor model {vendor_ds:.1f} dB; Figure 18 says {DATASHEET_ISO_DB} dB "
          f"-> {extra:.2f} pF of extra S-D coupling reproduces it")
    variants = [(None, 0, "-")] + [(dm, n, pl) for dm in ("1N4148", "BAS16HY", "BAS16J max") for n in (1, 2)
                                   for pl in ("afe", "probe")]
    rows = []
    for sw_label, xpf in (("vendor model", 0.0), ("datasheet Figure 18", extra)):
        for dm, n, pl in variants:
            db = leak_db(xpf, dm, n, pl)
            row = {"switch": sw_label, "diodes": dm or "none", "pairs": n, "place": pl, "leak_dB": db}
            cells = []
            for gname, (rf, rg) in GAINS.items():
                loss, loss_m = snr_loss_db(db, rf, rg)
                row[gname] = {"rx_snr_loss_dB": loss, "rx_snr_loss_if_W1_muted_dB": loss_m}
                cells.append(f"{loss:6.2f} dB")
            rows.append(row)
            print(f"  {sw_label:20s} {dm or 'no diodes':10s} x{n} {pl:5s}: leak {db:7.1f} dB -> receive SNR loss "
                  f"as built {cells[0]}, at x8.50 {cells[1]}", flush=True)
    tx = []
    for dm, n, pl in [(None, 0, "-"), ("1N4148", 1, "afe"), ("BAS16HY", 1, "afe"), ("BAS16J max", 1, "afe"),
                      ("BAS16HY", 2, "afe"), ("BAS16HY", 1, "probe")]:
        r = tx_large_signal(dm, n, pl)
        r.update({"diodes": dm or "none", "pairs": n, "place": pl})
        tx.append(r)
        print(f"  TX {dm or 'no diodes':10s} x{n} {pl:5s}: fundamental {r['fundamental_V']:.3f} V pk at the match, "
              f"H2 {r['h2_dBc']:.1f}, H3 {r['h3_dBc']:.1f}, H5 {r['h5_dBc']:.1f} dBc", flush=True)
    out = {"f0_MHz": F0 / 1e6, "datasheet_iso_dB": DATASHEET_ISO_DB, "vendor_model_iso_dB": vendor_ds,
           "extra_coupling_pF": extra, "w1_idle_nV": W1_IDLE * 1e9,
           "gains": {g: {"rf": rf, "rg": rg, "gain": 1 + rf / rg, "ths_noise_diff_nV": ths_noise_diff(rf, rg) * 1e9}
                     for g, (rf, rg) in GAINS.items()},
           "rx_noise_nV": RX_NOISE * 1e9, "leak": rows, "tx": tx}
    (HERE / "results" / "tx_isolation.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("wrote results/tx_isolation.json")


if __name__ == "__main__":
    main()
