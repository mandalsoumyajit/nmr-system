"""Spike S3, part 2b: the record-mode streaming test with the reader in C (spikes/ad3_record).

Same measurement as spikes/s3_record_stream.py (W1 -> CH1 loopback, a continuous f0 tone, every
4096-sample block's phase against the absolute sample index), with Python taken out of the read
path: ad3_record.exe moves samples from dwf.dll into a preallocated ring on its own thread and a
second C thread writes the block phases, which this script checks for steps.  ad3_record also
reports the longest gap between its own polls of the device, i.e. how long the reader thread
itself was not running.

    spikes\\ad3_record\\build.bat
    python spikes/s3_record_stream_c.py 15:1:180:p 15:1:180:pm ...     (N:channels:seconds[:flags])
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXE = ROOT / "spikes" / "ad3_record" / "ad3_record.exe"
BLOCK = 4096
STEP_LIMIT_DEG = 5.0


def run(n: int, ch: int, sec: float, flags: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        ph_path = pathlib.Path(tmp) / "phases.bin"
        args = [str(EXE), str(n), str(ch), str(sec), str(ph_path)] + [f for f in flags]
        p = subprocess.run(args, capture_output=True, text=True, timeout=sec + 60)
        lines = p.stdout.strip().splitlines()
        if p.returncode != 0 or not lines or lines[0].startswith("error="):
            raise RuntimeError(f"ad3_record failed ({p.returncode}): {p.stdout} {p.stderr}")
        r: dict = {}
        for kv in lines[0].split():
            k, v = kv.split("=", 1)
            r[k] = float(v) if any(c in v for c in ".e") else int(v)
        r["events"] = [dict(kv.split("=", 1) for kv in l.split()[1:]) for l in lines[1:] if l.startswith("event")]
        rec = np.fromfile(ph_path, dtype=np.float32).reshape(-1, 2)
    ph, amp = rec[:, 0].astype(np.float64), rec[:, 1].astype(np.float64)
    steps = np.diff(np.unwrap(ph))
    steps -= np.median(steps)
    steps_deg = np.degrees(np.abs(steps))
    over = np.where(steps_deg > STEP_LIMIT_DEG)[0]
    f_alias = r["f_alias"]
    r.update({"mode": "C" + (":" + flags if flags else ""), "total_MSps": ch * r["fs"],
              "steps_over_limit": int(over.size), "max_phase_step_deg": float(steps_deg.max()) if steps_deg.size else 0.0,
              "step_at_s": ((over + 1) * BLOCK / (r["fs"] * 1e6)).tolist()[:50],
              "step_deg": steps_deg[over].tolist()[:50],
              "lost_sample_step_deg": float(360 * min(f_alias, 1 - f_alias)),
              "amp_rel_spread": float(amp.std() / amp.mean()) if amp.size else None})
    return r


def main() -> None:
    if not EXE.exists():
        raise SystemExit(f"{EXE} not built: run spikes\\ad3_record\\build.bat")
    runs = []
    for a in sys.argv[1:]:
        parts = a.split(":")
        runs.append((int(parts[0]), int(parts[1]), float(parts[2]), parts[3] if len(parts) > 3 else ""))
    out_path = ROOT / "results" / "s3_record_stream_c.json"
    out = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {"runs": []}
    for n, ch, sec, flags in runs:
        r = run(n, ch, sec, flags)
        out["runs"].append(r)
        ok = r["lost"] == 0 and r["corrupted"] == 0 and r["steps_over_limit"] == 0
        print(f"[{r['mode']:5s}] N={n:3d} {ch}ch {r['total_MSps']:6.2f} MS/s {sec:4.0f} s: lost {r['lost']}, corrupted "
              f"{r['corrupted']}, phase steps {r['steps_over_limit']} (max {r['max_phase_step_deg']:.3f} deg), max available "
              f"{r['max_avail']}, reader gaps: max {r['max_gap_ms']:.2f} ms, >2 ms {r['gaps_over_2ms']}, >5 ms "
              f"{r['gaps_over_5ms']}, >10 ms {r['gaps_over_10ms']}"
              + (f", steps at {[round(t, 2) for t in r['step_at_s'][:6]]} s" if r["step_at_s"] else "")
              + f"  -> {'CLEAN' if ok else 'LOSS'}", flush=True)
        out_path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
