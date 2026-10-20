"""Spike S3, part 2: can the AD3 stream CH1 to the host at the band-pass sampling rates without loss?

W1 plays a continuous sine at f0 into CH1 (loopback).  AnalogIn runs in record mode at fs = 125/N
MS/s (``filterDecimate``, system clock 125 MHz, buffer configuration 1) for a fixed time, reading
int16 samples as they arrive, and checks two things:

* the SDK's own counts: samples lost and samples corrupted (``FDwfAnalogInStatusRecord``);
* the data itself: each 4096-sample block is demodulated at the tone's aliased frequency against
  the absolute sample index, so the block phases are continuous unless samples went missing; a
  lost sample steps the phase by 360 x f_alias / fs degrees.  The largest block-to-block step
  (after removing the steady drift) and the number of steps over 5 degrees are reported.

The demodulation runs inside the read loop, as the WP4 streaming demodulator would; its share of
the wall time is reported.

    python spikes/s3_record_stream.py            # the standard set of runs
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from ctypes import byref, c_double, c_int, c_short, c_ubyte

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nmr_ad3 import AD3                        # noqa: E402
from nmr_ad3 import dwf_api as api             # noqa: E402

DWF_PARAM_FREQUENCY = 8
FS = 125e6
F0 = 18.292e6
TONE_V = 0.2
RANGE_V = 5.0
BLOCK = 4096
STEP_LIMIT_DEG = 5.0
DWF_STATE_CONFIG, DWF_STATE_PREFILL = 4, 5
RUNS = [  # (N, channels, seconds)
    (12, 1, 20), (13, 1, 20), (15, 1, 20), (16, 1, 20), (19, 1, 20), (25, 1, 20),
    (25, 2, 20), (19, 2, 20), (15, 2, 20),
    (15, 1, 120),
]


def setup_tone(d, h) -> float:
    ch, node = c_int(0), c_int(api.ANALOG_OUT_NODE_CARRIER)
    for rc, what in (
        (d.FDwfAnalogOutReset(h, ch), "AO reset"),
        (d.FDwfAnalogOutNodeEnableSet(h, ch, node, c_int(1)), "AO enable"),
        (d.FDwfAnalogOutNodeFunctionSet(h, ch, node, c_ubyte(api.FUNC_SINE)), "AO sine"),
        (d.FDwfAnalogOutNodeFrequencySet(h, ch, node, c_double(F0)), "AO frequency"),
        (d.FDwfAnalogOutNodeAmplitudeSet(h, ch, node, c_double(TONE_V)), "AO amplitude"),
        (d.FDwfAnalogOutNodeOffsetSet(h, ch, node, c_double(0.0)), "AO offset"),
        (d.FDwfAnalogOutRunSet(h, ch, c_double(0.0)), "AO continuous"),
        (d.FDwfAnalogOutRepeatSet(h, ch, c_int(0)), "AO repeat"),
        (d.FDwfAnalogOutConfigure(h, ch, c_int(1)), "AO start"),
    ):
        api.check(d, rc, what)
    got = c_double()
    d.FDwfAnalogOutNodeFrequencyGet(h, ch, node, byref(got))
    return got.value


def record(d, h, n: int, channels: int, seconds: float, f_tone: float) -> dict:
    fs = FS / n
    for rc, what in (
        (d.FDwfAnalogInReset(h), "AI reset"),
        *[(d.FDwfAnalogInChannelEnableSet(h, c_int(c), c_int(1 if c < channels else 0)), f"AI ch{c + 1}") for c in range(2)],
        *[(d.FDwfAnalogInChannelRangeSet(h, c_int(c), c_double(RANGE_V)), "AI range") for c in range(channels)],
        *[(d.FDwfAnalogInChannelFilterSet(h, c_int(c), c_int(api.FILTER_DECIMATE)), "AI decimate") for c in range(channels)],
        (d.FDwfAnalogInFrequencySet(h, c_double(fs)), "AI rate"),
        (d.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_RECORD)), "AI record"),
        (d.FDwfAnalogInRecordLengthSet(h, c_double(seconds)), "AI record length"),
        (d.FDwfAnalogInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_NONE)), "AI no trigger"),
        (d.FDwfAnalogInConfigure(h, c_int(1), c_int(0)), "AI configure"),
    ):
        api.check(d, rc, what)
    got = c_double()
    d.FDwfAnalogInFrequencyGet(h, byref(got))
    if abs(got.value - fs) > 1e-6 * fs:
        raise RuntimeError(f"AnalogIn gave {got.value / 1e6:.4f} MS/s for {fs / 1e6:.4f}")
    time.sleep(2.0)            # Digilent's record example waits 2 s for the input offset to settle
    total = int(round(seconds * fs))
    f_alias = (f_tone / fs) % 1.0                    # cycles per sample, folded into [0, 1)
    chunk = (c_short * (1 << 22))()
    pending = np.empty(0, dtype=np.int16)
    phases: list[float] = []
    amps: list[float] = []
    n_done = n_lost = n_corrupt = 0
    next_abs = pending_start = 0          # absolute sample index of the next sample / of pending[0]
    t_dsp = 0.0
    events: list[tuple] = []              # (sample index, s, lost, corrupted, available) per flagged read
    max_avail = capped = 0
    avail, lost, corrupt = c_int(), c_int(), c_int()
    sts = c_ubyte()
    api.check(d, d.FDwfAnalogInConfigure(h, c_int(0), c_int(1)), "AI start")
    t0 = time.perf_counter()
    started = False
    while n_done + n_lost < total:
        api.check(d, d.FDwfAnalogInStatus(h, c_int(1), byref(sts)), "AI status")
        if not started and sts.value in (DWF_STATE_CONFIG, DWF_STATE_PREFILL, api.DWF_STATE_ARMED):
            continue
        started = True
        api.check(d, d.FDwfAnalogInStatusRecord(h, byref(avail), byref(lost), byref(corrupt)), "AI status record")
        n_lost += lost.value
        n_corrupt += corrupt.value
        if lost.value or corrupt.value:
            events.append((next_abs, time.perf_counter() - t0, lost.value, corrupt.value, avail.value))
        a = avail.value
        if a == 0:
            if sts.value == api.DWF_STATE_DONE:
                break
            continue
        max_avail = max(max_avail, a)
        if a > len(chunk):                     # never leave samples behind: read in pieces
            capped += 1
        parts = []
        for off in range(0, a, len(chunk)):
            m = min(len(chunk), a - off)
            api.check(d, d.FDwfAnalogInStatusData16(h, c_int(0), chunk, c_int(off), c_int(m)), "AI data16")
            parts.append(np.frombuffer(chunk, dtype=np.int16, count=m).copy())
        data = np.concatenate(parts) if len(parts) > 1 else parts[0]
        for c in range(1, channels):           # read the other channel too: it is part of the load
            other = (c_short * a)()
            api.check(d, d.FDwfAnalogInStatusData16(h, c_int(c), other, c_int(0), c_int(a)), "AI data16")
        ts = time.perf_counter()
        if lost.value:                         # samples went missing ahead of this chunk: the
            pending = np.empty(0, dtype=np.int16)   # partial block is dropped and the index jumps
            next_abs += lost.value
        if pending.size == 0:
            pending_start = next_abs
        pending = np.concatenate([pending, data])
        next_abs += a
        nb = pending.size // BLOCK
        if nb:
            blk = pending[: nb * BLOCK].reshape(nb, BLOCK).astype(np.float64)
            idx = pending_start + np.arange(nb * BLOCK).reshape(nb, BLOCK)
            z = np.sum(blk * np.exp(-2j * np.pi * ((f_alias * idx) % 1.0)), axis=1)
            phases.extend(np.angle(z).tolist())
            amps.extend((np.abs(z) * 2 / BLOCK).tolist())
            pending = pending[nb * BLOCK:]
            pending_start += nb * BLOCK
        n_done += a
        t_dsp += time.perf_counter() - ts
    wall = time.perf_counter() - t0
    ph = np.unwrap(np.array(phases))
    steps = np.diff(ph)
    steps -= np.median(steps)                  # the steady drift (tone vs clock rounding)
    steps_deg = np.degrees(np.abs(steps))
    step_at_s = (np.where(steps_deg > STEP_LIMIT_DEG)[0] + 1) * BLOCK / fs
    amp = np.array(amps)
    return {"N": n, "channels": channels, "fs_MHz": got.value / 1e6, "total_MSps": channels * got.value / 1e6,
            "seconds": seconds, "samples_read": n_done, "lost": n_lost, "corrupted": n_corrupt,
            "blocks": len(phases), "max_phase_step_deg": float(steps_deg.max()) if steps_deg.size else None,
            "steps_over_limit": int(np.sum(steps_deg > STEP_LIMIT_DEG)),
            "lost_sample_step_deg": float(360 * min(f_alias, 1 - f_alias)),
            "amp_rel_spread": float(amp.std() / amp.mean()) if amp.size else None,
            "wall_s": wall, "dsp_share": t_dsp / wall,
            "flagged_reads": len(events), "first_flag_s": events[0][1] if events else None,
            "last_flag_s": events[-1][1] if events else None, "events": events[:200],
            "max_available": max_avail, "capped_reads": capped,
            "step_at_s": step_at_s.tolist()[:50], "step_deg": steps_deg[steps_deg > STEP_LIMIT_DEG].tolist()[:50]}


RING = 1 << 25                  # 32 Mi samples (4 s at 8.33 MS/s) between the reader and the DSP


def record_threaded(d, h, n: int, channels: int, seconds: float, f_tone: float, dsp: bool = True,
                    priority: bool = False) -> dict:
    """The same measurement with reading in its own thread: the reader only moves samples from the
    SDK into a ring (ctypes releases the GIL during each call), the main thread demodulates."""
    import threading
    fs = FS / n
    for rc, what in (
        (d.FDwfAnalogInReset(h), "AI reset"),
        *[(d.FDwfAnalogInChannelEnableSet(h, c_int(c), c_int(1 if c < channels else 0)), f"AI ch{c + 1}") for c in range(2)],
        *[(d.FDwfAnalogInChannelRangeSet(h, c_int(c), c_double(RANGE_V)), "AI range") for c in range(channels)],
        *[(d.FDwfAnalogInChannelFilterSet(h, c_int(c), c_int(api.FILTER_DECIMATE)), "AI decimate") for c in range(channels)],
        (d.FDwfAnalogInFrequencySet(h, c_double(fs)), "AI rate"),
        (d.FDwfAnalogInAcquisitionModeSet(h, c_int(api.ACQMODE_RECORD)), "AI record"),
        (d.FDwfAnalogInRecordLengthSet(h, c_double(seconds)), "AI record length"),
        (d.FDwfAnalogInTriggerSourceSet(h, c_ubyte(api.TRIGSRC_NONE)), "AI no trigger"),
        (d.FDwfAnalogInConfigure(h, c_int(1), c_int(0)), "AI configure"),
    ):
        api.check(d, rc, what)
    got = c_double()
    d.FDwfAnalogInFrequencyGet(h, byref(got))
    time.sleep(2.0)
    total = int(round(seconds * fs))
    f_alias = (f_tone / fs) % 1.0
    ring = np.empty(RING, dtype=np.int16)
    scratch = (c_short * (1 << 22))()
    state = {"write": 0, "lost": 0, "corrupt": 0, "events": [], "gaps": [], "done": False, "error": None, "max_avail": 0}
    t0 = time.perf_counter()

    def reader() -> None:
        try:
            if priority and sys.platform.startswith("win"):
                import ctypes
                ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), 15)   # time critical
            avail, lost, corrupt, sts = c_int(), c_int(), c_int(), c_ubyte()
            started = False
            while state["write"] + state["lost"] < total:
                api.check(d, d.FDwfAnalogInStatus(h, c_int(1), byref(sts)), "AI status")
                if not started and sts.value in (DWF_STATE_CONFIG, DWF_STATE_PREFILL, api.DWF_STATE_ARMED):
                    continue
                started = True
                api.check(d, d.FDwfAnalogInStatusRecord(h, byref(avail), byref(lost), byref(corrupt)), "AI status record")
                if lost.value or corrupt.value:
                    state["events"].append((state["write"] + state["lost"], time.perf_counter() - t0, lost.value, corrupt.value, avail.value))
                if lost.value:
                    state["gaps"].append((state["write"], lost.value))
                    state["lost"] += lost.value
                state["corrupt"] += corrupt.value
                a = avail.value
                if a == 0:
                    if sts.value == api.DWF_STATE_DONE:
                        break
                    continue
                state["max_avail"] = max(state["max_avail"], a)
                w = state["write"]
                p = w % RING
                first = min(a, RING - p)
                dst = (c_short * first).from_address(ring.ctypes.data + 2 * p)
                api.check(d, d.FDwfAnalogInStatusData16(h, c_int(0), dst, c_int(0), c_int(first)), "AI data16")
                if first < a:
                    dst2 = (c_short * (a - first)).from_address(ring.ctypes.data)
                    api.check(d, d.FDwfAnalogInStatusData16(h, c_int(0), dst2, c_int(first), c_int(a - first)), "AI data16")
                for c in range(1, channels):
                    api.check(d, d.FDwfAnalogInStatusData16(h, c_int(c), scratch, c_int(0), c_int(min(a, len(scratch)))), "AI data16")
                state["write"] = w + a
        except Exception as exc:          # surfaced by the main thread
            state["error"] = exc
        finally:
            state["done"] = True

    if priority and sys.platform.startswith("win"):
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x80)   # high
    api.check(d, d.FDwfAnalogInConfigure(h, c_int(0), c_int(1)), "AI start")
    t0 = time.perf_counter()
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    read = 0
    lost_before = 0
    gap_i = 0
    phases: list[float] = []
    dumps: list[dict] = []
    t_dsp = 0.0
    max_lag = 0
    while True:
        w = state["write"]
        max_lag = max(max_lag, w - read)
        if w - read > RING:
            state["error"] = state["error"] or RuntimeError("DSP fell a whole ring behind the reader")
            break
        if w - read < BLOCK:
            if state["done"]:
                break
            time.sleep(0.001)
            continue
        ts = time.perf_counter()
        nb = (w - read) // BLOCK
        if dsp:
            s0 = read
            gaps = state["gaps"]
            while gap_i < len(gaps) and gaps[gap_i][0] <= s0:      # a loss before this stretch
                lost_before += gaps[gap_i][1]
                gap_i += 1
            pos = np.arange(nb * BLOCK) + s0
            blk = ring[pos % RING].reshape(nb, BLOCK).astype(np.float64)
            idx = (pos + lost_before).reshape(nb, BLOCK)
            z = np.sum(blk * np.exp(-2j * np.pi * ((f_alias * idx) % 1.0)), axis=1)
            ph_new = np.angle(z)
            # keep the raw samples round any block whose phase steps, to see what a glitch is
            if len(phases) >= 64 and len(dumps) < 8:
                drift = np.median(np.diff(np.unwrap(np.array(phases[:64]))))
                prev = np.concatenate([[phases[-1]], ph_new[:-1]])
                stp = np.degrees(np.abs(np.angle(np.exp(1j * (ph_new - prev - drift)))))
                for k in np.where(stp > STEP_LIMIT_DEG)[0]:
                    a0 = s0 + (int(k) - 2) * BLOCK
                    sel = (np.arange(5 * BLOCK) + a0) % RING
                    dumps.append({"block_start": int(s0 + int(k) * BLOCK), "t_s": float((s0 + int(k) * BLOCK) / fs),
                                  "step_deg": float(stp[k]), "raw": ring[sel].copy()})
            phases.extend(ph_new.tolist())
        read += nb * BLOCK
        t_dsp += time.perf_counter() - ts
    th.join()
    wall = time.perf_counter() - t0
    if priority and sys.platform.startswith("win"):
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x20)   # normal
    if state["error"]:
        raise state["error"]
    steps_deg = np.array([])
    if len(phases) > 1:
        steps = np.diff(np.unwrap(np.array(phases)))
        steps -= np.median(steps)
        steps_deg = np.degrees(np.abs(steps))
    step_at_s = (np.where(steps_deg > STEP_LIMIT_DEG)[0] + 1) * BLOCK / fs
    ev = state["events"]
    return {"N": n, "channels": channels, "fs_MHz": got.value / 1e6, "total_MSps": channels * got.value / 1e6,
            "seconds": seconds, "threaded": True, "dsp": dsp, "priority": priority,
            "samples_read": state["write"], "lost": state["lost"], "corrupted": state["corrupt"],
            "blocks": len(phases), "max_phase_step_deg": float(steps_deg.max()) if steps_deg.size else 0.0,
            "steps_over_limit": int(np.sum(steps_deg > STEP_LIMIT_DEG)),
            "lost_sample_step_deg": float(360 * min(f_alias, 1 - f_alias)),
            "wall_s": wall, "dsp_share": t_dsp / wall, "max_dsp_lag_samples": int(max_lag),
            "flagged_reads": len(ev), "first_flag_s": ev[0][1] if ev else None, "last_flag_s": ev[-1][1] if ev else None,
            "events": ev[:200], "max_available": state["max_avail"], "dumps": dumps,
            "step_at_s": step_at_s.tolist()[:50], "step_deg": steps_deg[steps_deg > STEP_LIMIT_DEG].tolist()[:50]}


def main() -> None:
    runs = RUNS
    if len(sys.argv) > 1:                       # e.g. 15:1:60 15:2:20 15:1:20:t (threaded) 15:1:20:tp (+ priority) 15:1:20:tn (no DSP)
        runs = []
        for a in sys.argv[1:]:
            parts = a.split(":")
            runs.append((int(parts[0]), int(parts[1]), int(parts[2]), parts[3] if len(parts) > 3 else ""))
    runs = [r if len(r) == 4 else (*r, "") for r in runs]
    dwf = api.load_dwf()
    api.check(dwf, dwf.FDwfParamSet(c_int(DWF_PARAM_FREQUENCY), c_int(int(FS))), "system clock 125 MHz")
    out = {"setup": {"f0_MHz": F0 / 1e6, "tone_V": TONE_V, "range_V": RANGE_V, "block": BLOCK,
                     "step_limit_deg": STEP_LIMIT_DEG}, "runs": []}
    with AD3(config=1, dwf=dwf) as ad3:
        d, h = ad3.dwf, ad3.hdwf
        out["device"] = {"serial": ad3.info.serial, "config": ad3.info.config.index, "dwf": ad3.info.dwf_version}
        f_tone = setup_tone(d, h)
        for n, ch, sec, flags in runs:
            if "t" in flags:
                r = record_threaded(d, h, n, ch, float(sec), f_tone, dsp="n" not in flags, priority="p" in flags)
            else:
                r = record(d, h, n, ch, float(sec), f_tone)
            r["mode"] = flags or "in-loop"
            dumps = r.pop("dumps", [])
            if dumps:
                np.savez(ROOT / "results" / f"s3_glitch_N{n}_{ch}ch_{flags or 'loop'}_{len(out['runs'])}.npz",
                         **{f"raw{i}": dd["raw"] for i, dd in enumerate(dumps)},
                         t_s=np.array([dd["t_s"] for dd in dumps]), step_deg=np.array([dd["step_deg"] for dd in dumps]))
                r["glitches"] = [{k: v for k, v in dd.items() if k != "raw"} for dd in dumps]
            out["runs"].append(r)
            ok = r["lost"] == 0 and r["corrupted"] == 0 and r["steps_over_limit"] == 0
            print(f"[{r['mode']:7s}] N={n:2d} {ch}ch {r['total_MSps']:6.2f} MS/s total, {sec:4.0f} s: lost {r['lost']}, corrupted "
                  f"{r['corrupted']}, phase steps > {STEP_LIMIT_DEG:.0f} deg: {r['steps_over_limit']} "
                  f"(max {r['max_phase_step_deg']:.3f} deg; one lost sample = {r['lost_sample_step_deg']:.0f} deg), "
                  f"DSP {100 * r['dsp_share']:.0f} % of wall, max available {r['max_available']}"
                  + (f", steps at {[round(t, 2) for t in r['step_at_s'][:6]]} s" if r['step_at_s'] else "")
                  + f"  -> {'CLEAN' if ok else 'LOSS'}", flush=True)
        api.check(d, d.FDwfAnalogOutConfigure(h, c_int(0), c_int(0)), "W1 stop")
    path = ROOT / "results" / "s3_record_stream.json"
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
