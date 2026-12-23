"""Wall-clock timing of the build's stages, printed as each one finishes and kept for a summary."""

from __future__ import annotations

import contextlib
import time

LOG: list[tuple[str, float]] = []


@contextlib.contextmanager
def stage(name: str, quiet_below: float = 0.0):
    t0 = time.perf_counter()
    try:
        yield
    finally:
        dt = time.perf_counter() - t0
        LOG.append((name, dt))
        if dt >= quiet_below:
            print(f"   [time] {name}: {dt:.1f} s", flush=True)


def summary(prefix: str = "") -> str:
    """Total per top-level stage name (the text before the first ':'), largest first."""
    tot: dict[str, float] = {}
    for name, dt in LOG:
        if name.startswith(prefix):
            key = name.split(":", 1)[0]
            tot[key] = tot.get(key, 0.0) + dt
    return ", ".join(f"{k} {v:.0f} s" for k, v in sorted(tot.items(), key=lambda kv: -kv[1]))
