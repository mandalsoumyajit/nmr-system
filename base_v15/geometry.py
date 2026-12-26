"""The printed base for v1.5: v1's, with a longer tile B.

v1's base/geometry.py runs again here with a few lines changed (each must be found exactly once): the probe
board and the magnet holder it reads are v1.5's, and the joint between the two tiles stays where v1's is, so that
the tile A already printed (AD3 cradle, adapter, the AFE's near end) is used as it is.  Everything else follows:
the probe's rear edge stays 15 mm from the AFE, so the cables stay v1's, and the magnet stands 15 mm further out.

Two things are new in tile B:
* THE MAGNET'S SEAT is SEAT_DROP lower than the rest of the plate, from a cross rib to the tile's end, so the
  taller holder stands under v1's 15 mm probe standoffs.  The skin steps down with it and stays 3 mm.
* ROOM AT THE JOINT.  v1's drop-in slots stay, but the window under the AFE starts a whole bay further from the
  joint, so all four bays are JOINT_ROOM long (the middle two had 10 mm).  A screw can then also go in from tile B's
  side, which is what a tile A printed before the slots, with round holes, needs: see run.py's joint checks.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
v1 = importlib.import_module("base.geometry")


def swapped(path: Path, swaps: list[tuple[str, str]]) -> str:
    src = path.read_text(encoding="utf-8")
    for old, new in swaps:
        if src.count(old) != 1:
            raise SystemExit(f"{path.name}: {old!r} is there {src.count(old)} times, not once")
        src = src.replace(old, new)
    return src


_path = ROOT / "base" / "geometry.py"
_src = swapped(_path, [
    ("from magnet_holder import geometry as mh", "from magnet_holder import geometry_v15 as mh"),
    ('PROBE_PCB = KICAD / "NMR_Probe_Main" / "NMR_Probe_Main.kicad_pcb"', 'PROBE_PCB = KICAD / "NMR_v15_Probe_Main" / "NMR_v15_Probe_Main.kicad_pcb"'),
    # the tile was drawn for a holder whose far wall was 0.4 mm thinner; its feet's screws have not moved, so the tile stays as it was
    ("X_C - mh.Z_FAR)", "X_C - mh.Z_FAR - 0.4)"),
    ("X_SPLIT = (X_START + X_END) / 2", f"X_SPLIT = {v1.X_SPLIT!r}"),
    ("(X_SPLIT + JOINT_WALL + 10.0 + RIB, -AFE_H + 14.0,", "(X_SPLIT + JOINT_WALL + RIB_PITCH + RIB, -AFE_H + 14.0,"),
    ('if __name__ == "__main__":', "if False:"),
])
exec(compile(_src.replace("from __future__ import annotations\n", ""), str(_path), "exec"), globals())

JOINT_ROOM = RIB_PITCH                                          # free length of every bay of tile B behind the joint
SEAT_DROP = mh.SEAT_DROP
# the step down to the magnet's seat: the far side of the last cross rib before the holder's cover
X_STEP = max(x + RIB / 2 for x in RIBS_X if x + RIB / 2 < HOLDER_X[0] - mh.COVER_T - 1.0)


def top(x: float) -> float:
    """The plate's top face at x."""
    return -SEAT_DROP if x > X_STEP else 0.0


def tile_a_differences() -> list[str]:
    """What tile A is made of, where it is not v1's."""
    own = globals()
    names = ["ZONE1", "X_START", "X_SPLIT", "RIBS_Y", "BOSS_D", "INSERT", "PLATE_T", "SKIN", "RIB", "CORNER_R", "WALLS_X", "POST_FRONT_X", "AD3_Y",
             "AFE_STANDOFF_H", "Y_LINE"] + [n for n in vars(v1) if n.startswith("JOINT")]
    out = [n for n in names if n != "RIBS_Y" and own[n] != getattr(v1, n)]
    if own["WINDOWS"][0] != v1.WINDOWS[0]:
        out.append("the window under the AD3")
    if own["RIBS_Y"]["zone1"] != v1.RIBS_Y["zone1"]:
        out.append("RIBS_Y zone 1")

    def left(m):
        return [x for x in m["RIBS_X"] if x < m["X_SPLIT"]], [(h.name, h.x, h.y, h.kind) for h in m["holes"]() if h.x < m["X_SPLIT"]]
    if left(own) != left(vars(v1)):
        out.append("ribs or holes")
    return out
