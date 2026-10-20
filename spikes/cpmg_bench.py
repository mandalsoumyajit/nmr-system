"""The CPMG experiment (nmr_ad3.cpmg) on the bench AD3, nothing on the header, W1 -> CH1 by a cable.

1. train: a CPMG train of synthetic echoes (W1 replays the 90's window at A exp(-k tE / T2) where
   the echoes fall), PAP x CYCLOPS, CH1 referenced by the first 180s: the pulse check (each pulse's
   phase, amplitude and centre against what was programmed), the muted 90's leakage, and the
   fitted T2 against the one programmed.
2. loopback: the same with W1's on-device loopback recorded beside CH1 at 125/22 as the reference.
3. long: the longest trains at tE = 130 us: configuration 0's 1,023 echoes (0.13 s), and
   configuration 5's 4,095 (0.53 s), whose 8 Ki AnalogIn buffer holds only 1 ms of the stream: does
   the carrier pattern stay coherent and the gate in step to the end (the last 180's phase and
   centre), and how often must a scan be repeated?
4. tr: DigitalIn captures DIO 0-15 at the DigitalOut bit rate from the PC trigger while a scan
   plays: are the T/R frames on the pins (DigitalIO let them go), where are the edges against the
   pulses, and is everything back at its safe level after (Software scope S1).
5. am: synthetic echoes at 0.5 and at 0.05 of the 90: the T2 each gives, with and without an offset
   in the fit, and the offset in units of the AM multiplier (is W1's AM linear at small depth?).

    python spikes/cpmg_bench.py
"""

from __future__ import annotations

import ctypes
import json
import pathlib
import sys
import time
from ctypes import byref, c_int, c_ubyte, c_uint

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nmr_ad3 import AD3  # noqa: E402
from nmr_ad3 import cpmg  # noqa: E402
from nmr_ad3 import dwf_api as api  # noqa: E402
from nmr_ad3 import hardware as hw  # noqa: E402
from nmr_ad3 import record as rec  # noqa: E402
from nmr_ad3 import tr_switch as trs  # noqa: E402
from nmr_ad3.fit import fit_exponential  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "results" / "cpmg_bench.json"
BASE = dict(tx_amplitude_v=0.4, a90=1.0, a180=1.0, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=20e-3,
            repetition_s=0.25)


def summarise(res: cpmg.CPMGResult) -> dict:
    checks = res.pulse_checks
    rows = [r.__dict__ for r in checks[0].rows] if checks else []
    return {
        "sequence": res.sequence,
        "describe": res.describe(),
        "t2_fit_s": res.fit.t_s if res.fit else None, "t2_err_s": res.fit.t_err_s if res.fit else None,
        "t2_programmed_s": res.params.synthetic_t2_s,
        "amplitude_fit_v": res.fit.amplitude if res.fit else None,
        "noise_v": res.noise_v, "snr": res.snr, "phase_deg": res.phase_deg,
        "reference_deg": [float(x) for x in res.reference_deg],
        "attempts": res.attempts, "streams_ok": all(r.ok for r in res.reports),
        "pulse_check_ok": [c.ok for c in checks], "pulse_check_problems": [list(c.problems) for c in checks],
        "muted_90_db": [c.muted_90_db for c in checks],
        "pulse_rows_scan0": rows,
        "max_phase_err_deg": max((abs(r.phase_err_deg) for c in checks for r in c.rows), default=None),
        "max_centre_err_ns": max((abs(r.centre_err_s) * 1e9 for c in checks for r in c.rows), default=None),
        "echoes_first10_v": [float(x) for x in res.echoes.real[:10]],
        "residual_rms_over_noise": (res.fit.residual_rms / res.noise_v) if res.fit and res.noise_v else None,
        "fit_with_offset": _offset_fit(res),
    }


def _offset_fit(res: cpmg.CPMGResult) -> dict | None:
    try:
        f = fit_exponential(res.echo_times_s, res.echoes.real, sigma=res.noise_v, offset=True)
    except Exception as exc:              # noqa: BLE001 - recorded, not fatal
        return {"error": str(exc)}
    return {"t2_s": f.t_s, "t2_err_s": f.t_err_s, "offset_v": f.offset, "offset_err_v": f.offset_err,
            "amplitude_v": f.amplitude, "chi2_reduced": f.chi2_reduced}


def tr_capture(ad3: AD3, params: cpmg.CPMGParams) -> dict:
    """One scan's T/R lines captured by DigitalIn from the PC trigger, at the DigitalOut bit rate."""
    raw = ctypes.cdll.dwf
    dwf, h = ad3.dwf, ad3.hdwf
    seq = cpmg.compile_cpmg(params, cpmg.read_limits(ad3))
    step = seq.steps[0]
    before = ad3.status().dio_levels
    n = c_int()
    raw.FDwfDigitalInBufferSizeInfo(h, byref(n))
    nbuf = n.value
    try:
        cpmg.program_w1(ad3, seq, step)
        cpmg.program_tr(ad3, seq)
        during_idle = ad3.status().dio_levels                    # DigitalOut idle, DigitalIO released
        api.check(dwf, raw.FDwfDigitalInReset(h), "FDwfDigitalInReset")
        api.check(dwf, raw.FDwfDigitalInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE)), "DI mode")
        api.check(dwf, raw.FDwfDigitalInDividerSet(h, c_uint(seq.tr.divider)), "DI divider")
        api.check(dwf, raw.FDwfDigitalInSampleFormatSet(h, c_int(16)), "DI format")
        api.check(dwf, raw.FDwfDigitalInBufferSizeSet(h, c_int(nbuf)), "DI buffer")
        api.check(dwf, raw.FDwfDigitalInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC)), "DI trigger")
        api.check(dwf, raw.FDwfDigitalInTriggerPositionSet(h, c_uint(nbuf)), "DI trigger position")
        api.check(dwf, raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1)), "DI arm")
        sts = c_ubyte()
        for _ in range(50):
            raw.FDwfDigitalInStatus(h, c_int(0), byref(sts))
            if sts.value == api.DWF_STATE_ARMED:
                break
            time.sleep(0.002)
        api.check(dwf, raw.FDwfDeviceTriggerPC(h), "trigger")
        for _ in range(500):
            raw.FDwfDigitalInStatus(h, c_int(1), byref(sts))
            if sts.value == api.DWF_STATE_DONE:
                break
            time.sleep(0.002)
        data = (ctypes.c_uint16 * nbuf)()
        api.check(dwf, raw.FDwfDigitalInStatusData(h, data, c_int(2 * nbuf)), "DI data")
        time.sleep(seq.run_s + 0.05)
    finally:
        ad3.safe_state()
    after = ad3.status().dio_levels
    x = np.frombuffer(bytes(data), dtype=np.uint16)
    bit = {name: ((x >> hw.DIO_BY_NAME[name].dio) & 1).astype(np.uint8) for name in cpmg.TR_LINES}
    frames = trs.decode(bit["AD3_SPI_CS"], bit["AD3_SPI_SCLK"], bit["AD3_SPI_SDI"])
    fdo = seq.fs / seq.tr.divider
    want = [(seq.tr.tx_edge_s, trs.frame(trs.TX)), (seq.tr.rx_edge_s, trs.frame(trs.RX))]
    seen = [(i / fdo, w) for i, w in frames]
    gate = bit["AD3_TR_GATE"]
    g_edges = np.flatnonzero(np.diff(gate.astype(np.int8))) + 1
    out = {
        "divider": seq.tr.divider, "bit_rate_hz": fdo, "samples": nbuf, "span_s": nbuf / fdo, "state": int(sts.value),
        "dio_before": before, "dio_armed": during_idle, "dio_after": after,
        "frames_seen": [{"cs_rise_s": t, "word": w} for t, w in seen],
        "frames_programmed": [{"cs_rise_s": t, "word": w} for t, w in want],
        "tr_gate_edges_s": [float(i / fdo) for i in g_edges], "tr_gate_first": int(gate[0]),
        "tr_gate_programmed_s": [seq.tr.tx_edge_s, seq.tr.clamp_off_s],
        "pulse_180_s": [seq.p180[0] / seq.fs, (seq.p180[0] + seq.p180[1]) / seq.fs],
        "grad_lines_low_throughout": bool(np.all(((x >> hw.DIO_BY_NAME["AD3_GRAD_EN"].dio) & 1) == 0)
                                          and np.all(((x >> hw.DIO_BY_NAME["AD3_IDLE_CLAMP"].dio) & 1) == 0)),
    }
    if len(seen) >= 2:
        out["frame_offset_s"] = [seen[i][0] - want[i][0] for i in range(2)]
        out["frames_match"] = [seen[i][1] == want[i][1] for i in range(2)]
    return out


def main() -> None:
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "base": BASE}
    with AD3(config=0) as ad3:
        out["limits_config0"] = cpmg.read_limits(ad3).__dict__
        print("1. train: 500 echoes, PAP x CYCLOPS, CH1 referenced by its 180s (configuration 0)")
        res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(**BASE, n_echoes=500, n_scans=8, phase_cycle="pap_cyclops"))
        out["train"] = summarise(res)
        print(res.describe())
        print("   with an offset:", out["train"]["fit_with_offset"], " muted 90:", out["train"]["muted_90_db"][:2], "dB")

        print("2. loopback: CH1 + W1's loopback at 125/22")
        res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(**BASE, n_echoes=500, n_scans=4, phase_cycle="pap",
                                                reference="loopback", divider=22))
        out["loopback"] = summarise(res)
        print(res.describe())

        print("3a. long: 1,023 echoes at tE 130 us (configuration 0)")
        res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(**{**BASE, "synthetic_t2_s": 0.1}, n_echoes=1023, n_scans=4,
                                                phase_cycle="pap", max_retries=6))
        out["long_config0"] = summarise(res)
        print(res.describe())

        print("5. am: synthetic echoes at 0.5 and 0.05 of the 90 (is W1's AM linear at small depth?)")
        out["am"] = {}
        for depth in (0.5, 0.05):
            res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(**{**BASE, "synthetic_echo": depth}, n_echoes=500, n_scans=4,
                                                    phase_cycle="pap", max_retries=4))
            sm = summarise(res)
            off = sm["fit_with_offset"]
            # the offset in units of the AM multiplier: echo volts per unit gate value = A / depth
            sm["offset_in_gate_units"] = off["offset_v"] / (off["amplitude_v"] / depth) if "offset_v" in off else None
            out["am"][str(depth)] = sm
            print(f"   depth {depth}: T2 {sm['t2_fit_s'] * 1e3:.2f} ms without an offset, "
                  f"{off.get('t2_s', float('nan')) * 1e3:.2f} +- {off.get('t2_err_s', float('nan')) * 1e3:.2f} ms with one "
                  f"(offset {sm['offset_in_gate_units']:.2e} of full scale)")

        print("4. tr: the T/R lines on DigitalIn")
        out["tr"] = tr_capture(ad3, cpmg.CPMGParams(**BASE, echo_spacing_s=100e-6, n_echoes=20, n_scans=1, phase_cycle="none"))
        t = out["tr"]
        print(f"   frames seen {[(round(f['cs_rise_s'] * 1e6, 3), hex(f['word'])) for f in t['frames_seen']]}; "
              f"programmed {[(round(f['cs_rise_s'] * 1e6, 3), hex(f['word'])) for f in t['frames_programmed']]}")
        print(f"   TR_GATE edges {[round(e * 1e6, 3) for e in t['tr_gate_edges_s']]} us (programmed "
              f"{[round(e * 1e6, 3) for e in t['tr_gate_programmed_s']]}); levels before {t['dio_before']}, "
              f"armed {t['dio_armed']}, after {t['dio_after']}")
    with AD3(config=5) as ad3:
        print("3b. long: 4,095 echoes at tE 130 us (configuration 5)")
        try:
            res = cpmg.run_cpmg(ad3, cpmg.CPMGParams(**{**BASE, "repetition_s": 1.0, "synthetic_t2_s": 0.2},
                                                    n_echoes=4095, n_scans=2, phase_cycle="pap", keep_trace=False,
                                                    max_retries=8))
            out["long_config5"] = summarise(res)
            print(res.describe())
        except rec.RecordError as exc:
            out["long_config5"] = {"error": str(exc)}
            print("   ", exc)
    OUT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
