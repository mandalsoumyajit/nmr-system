"""The CPMG software-architecture report (docs/CPMG_Software_Architecture.html): capture its
waveforms on the bench AD3, and build the page from them.

    python spikes/cpmg_report.py --capture     # bench AD3, W1 -> CH1 by a cable, nothing on the header
    python spikes/cpmg_report.py               # rebuild the page from the saved capture

--capture runs one CPMG experiment in buffer configuration 0 (150 echoes, PAP, synthetic echoes at
0.5 of the 90 with T2 = 20 ms) and keeps what the figures draw: the programmed carrier pattern and
gate, raw CH1 over the first three periods of each scan, the scan-averaged IQ, each scan's echo
phasors before and after referencing, the matched filter's template, the echo train and its fit,
the pulse check, and a DigitalIn capture of the four T/R lines during one more scan.  It writes
results/cpmg_report_data.json.

The build pours that JSON into docs/CPMG_Software_Architecture.template.html, whose own script
draws every figure, and wraps it as a standalone page.  --fragment PATH writes the unwrapped page
too (the form a claude.ai artifact is published from).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import pathlib
import sys
import time
from ctypes import byref, c_int, c_ubyte, c_uint

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nmr_ad3 import AD3, cpmg, record as rec, hardware as hw, dwf_api as api  # noqa: E402

DATA = ROOT / "results" / "cpmg_report_data.json"
TEMPLATE = ROOT / "docs" / "CPMG_Software_Architecture.template.html"
PAGE = ROOT / "docs" / "CPMG_Software_Architecture.html"
BASE = dict(tx_amplitude_v=0.4, ramp_s=0.8e-6, synthetic_echo=0.5, synthetic_t2_s=20e-3, repetition_s=0.25)
HEAD = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '<style>:root{color-scheme:light;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}'
        'body{margin:0;font-size:14px}img{max-width:100%}[hidden]{display:none!important}</style>\n')


def r4(x, n=5):
    return [round(float(v), n) for v in x]


def capture() -> dict:
    out = {"date": time.strftime("%Y-%m-%d %H:%M")}
    p = cpmg.CPMGParams(**BASE, n_echoes=150, n_scans=2, phase_cycle="pap")
    with AD3(config=0) as ad3:
        lim = cpmg.read_limits(ad3)
        seq = cpmg.compile_cpmg(p, lim)
        out["summary"] = seq.summary()
        out["limits"] = lim.__dict__
        P = seq.period_s
        # the programmed W1 output: a zoom of the carrier pattern, and the pulses of both steps
        car = seq.carrier(seq.steps[0])
        s90 = seq.p90[0]
        out["carrier_zoom"] = {"t0_s": (s90 - 40) / seq.fs, "dt_s": 1 / seq.fs, "v": r4(car[s90 - 40:s90 + 260] * p.tx_amplitude_v, 4)}
        out["pulses"] = [{"step": i, "kind": q.kind, "period": q.period, "start_s": q.start_s, "end_s": q.end_s,
                          "phase_deg": q.phase_deg, "amplitude": q.amplitude}
                         for i, st in enumerate(seq.steps) for q in seq.pulses(st)[:7]]
        out["gate"] = {str(i): r4(seq.gate_for(st)[:12], 4) for i, st in enumerate(seq.steps)}
        out["tr"] = {"divider": seq.tr.divider, "bits_per_period": seq.tr.bits_per_period, "tx_edge_s": seq.tr.tx_edge_s,
                     "rx_edge_s": seq.tr.rx_edge_s, "clamp_off_s": seq.tr.clamp_off_s, "tx_frame_start_s": seq.tr.tx_frame_start_s,
                     "rx_frame_start_s": seq.tr.rx_frame_start_s, "p90": seq.p90, "p180": seq.p180, "window_s": p.window,
                     "c90_s": seq.c90_s, "c180_s": seq.c180_s, "do_latency_s": cpmg.DO_LATENCY_S}
        # two scans, keeping raw CH1 for the first three periods of each
        r = rec.Recorder(ad3)
        scans, raws = [], []
        for st in seq.steps:
            t_start = time.monotonic()
            s = cpmg.acquire_scan(ad3, seq, st, r)
            fs = r.settings.fs_hz
            raws.append(r4(r.raw(0, 0, int(3.2 * P * fs)), 4))
            scans.append(s)
            time.sleep(max(0.0, p.repetition_s - (time.monotonic() - t_start)))
        out["raw_fs_hz"] = fs
        out["raw"] = raws
        res = cpmg.process(seq, scans)
        dt = scans[0].t[1] - scans[0].t[0]
        k = int(3.2 * P / dt)
        out["iq_avg"] = {"t0_s": float(res.trace_t[0]), "dt_s": float(dt), "re": r4(res.trace.real[:k]), "im": r4(res.trace.imag[:k])}
        # each scan's echo phasors before and after referencing
        idx = cpmg._windows(scans[0].t[:min(len(s.iq) for s in scans)], seq.echo_centres_s, p.window)
        ph = []
        for s in scans:
            raw_echo = s.iq[idx].mean(axis=1)[:12]
            rot = raw_echo * np.exp(-1j * (s.reference_rad + np.radians(s.step.receiver_deg)))
            ph.append({"reference_deg": float(np.degrees(s.reference_rad)), "receiver_deg": s.step.receiver_deg,
                       "raw": [[round(float(z.real), 5), round(float(z.imag), 5)] for z in raw_echo],
                       "rotated": [[round(float(z.real), 5), round(float(z.imag), 5)] for z in rot]})
        out["phasors"] = ph
        out["echoes"] = {"t_s": r4(res.echo_times_s, 7), "re": r4(res.echoes.real), "im": r4(res.echoes.imag),
                         "fit": {"amplitude": res.fit.amplitude, "t2_s": res.fit.t_s, "t2_err_s": res.fit.t_err_s},
                         "noise_v": res.noise_v, "snr": res.snr, "phase_deg": res.phase_deg}
        out["template"] = {"tau_s": r4(res.template[0], 8), "shape": r4(res.template[1], 4)} if res.template else None
        out["pulse_check"] = [row.__dict__ for row in res.pulse_checks[0].rows]
        out["reports"] = [rp.describe() for rp in res.reports]
        out["attempts"] = res.attempts
        out["dio"] = _dio_capture(ad3, seq)
    print(res.describe())
    return out


def _dio_capture(ad3: AD3, seq: cpmg.CPMGSequence) -> dict:
    """DigitalIn on DIO 0-15 at the DigitalOut bit rate from the PC trigger, while one scan plays."""
    raw = ctypes.cdll.dwf
    h = ad3.hdwf
    nb = c_int()
    raw.FDwfDigitalInBufferSizeInfo(h, byref(nb))
    nbuf = nb.value
    sts = c_ubyte()
    try:
        cpmg.program_w1(ad3, seq, seq.steps[0])
        cpmg.program_tr(ad3, seq)
        raw.FDwfDigitalInReset(h)
        raw.FDwfDigitalInAcquisitionModeSet(h, c_int(api.ACQMODE_SINGLE))
        raw.FDwfDigitalInDividerSet(h, c_uint(seq.tr.divider))
        raw.FDwfDigitalInSampleFormatSet(h, c_int(16))
        raw.FDwfDigitalInBufferSizeSet(h, c_int(nbuf))
        raw.FDwfDigitalInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_PC))
        raw.FDwfDigitalInTriggerPositionSet(h, c_uint(nbuf))
        raw.FDwfDigitalInConfigure(h, c_int(1), c_int(1))
        for _ in range(50):
            raw.FDwfDigitalInStatus(h, c_int(0), byref(sts))
            if sts.value == api.DWF_STATE_ARMED:
                break
            time.sleep(0.002)
        raw.FDwfDeviceTriggerPC(h)
        for _ in range(500):
            raw.FDwfDigitalInStatus(h, c_int(1), byref(sts))
            if sts.value == api.DWF_STATE_DONE:
                break
            time.sleep(0.002)
        data = (ctypes.c_uint16 * nbuf)()
        raw.FDwfDigitalInStatusData(h, data, c_int(2 * nbuf))
        time.sleep(seq.run_s + 0.05)
    finally:
        ad3.safe_state()
    x = np.frombuffer(bytes(data), dtype=np.uint16)
    fdo = seq.fs / seq.tr.divider
    nkeep = int(2.2 * seq.period_s * fdo)
    lines = {}
    for name in ("AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE", "AD3_GRAD_EN"):
        b = ((x[:nkeep] >> hw.DIO_BY_NAME[name].dio) & 1).astype(int)
        lines[name] = {"first": int(b[0]), "edges": (np.flatnonzero(np.diff(b)) + 1).tolist()}
    return {"fs_hz": fdo, "n": nkeep, "lines": lines, "state": int(sts.value)}


def build(data_text: str, fragment: pathlib.Path | None = None) -> None:
    if "</" in data_text:
        raise SystemExit("the capture holds '</', which would end the page's data script")
    page = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", data_text)
    if fragment is not None:
        fragment.write_text(page, encoding="utf-8")
        print("wrote", fragment)
    cut = page.index('<div class="page">')
    PAGE.write_text(HEAD + page[:cut] + "</head>\n<body>\n" + page[cut:] + "\n</body>\n</html>\n", encoding="utf-8")
    print("wrote", PAGE, PAGE.stat().st_size, "bytes")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--capture", action="store_true", help="capture new data on the bench AD3 first")
    ap.add_argument("--fragment", type=pathlib.Path, help="also write the page without its document wrapper")
    a = ap.parse_args()
    if a.capture:
        DATA.write_text(json.dumps(capture(), default=float), encoding="utf-8")
        print("wrote", DATA)
    build(DATA.read_text(encoding="utf-8"), a.fragment)


if __name__ == "__main__":
    main()
