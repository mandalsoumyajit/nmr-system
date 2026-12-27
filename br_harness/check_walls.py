"""Wall thickness of the jig's four printed parts, with tools/wall_check.py's scan and limit.

    python br_harness\\check_walls.py

Writes ``results/br_harness_walls.json``, with each file's hash, and exits non-zero if a part has a thin wall.
``tests/test_br_harness.py`` fails for a part that has changed since.  Needs ``trimesh``, ``rtree`` and ``scipy``.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from br_harness.geometry import PART_NAMES  # noqa: E402
from tools import wall_check as w  # noqa: E402


def main() -> int:
    paths = [ROOT / "br_harness" / "out" / f"{n}.stl" for n in PART_NAMES]
    record = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for path, limit, spots in pool.map(w.scan, paths, [w.MIN_WALL] * len(paths)):
            w.show(Path(w.name(path)), limit, spots)
            record[w.name(path)] = {"sha256": w.digest(path), "limit_mm": limit, "points": w.N_POINTS, "thin_spots": spots}
    (ROOT / "results" / "br_harness_walls.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return 1 if any(r["thin_spots"] for r in record.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
