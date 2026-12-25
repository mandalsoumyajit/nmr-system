"""v1.5: the filed results hold what docs/Magnet_v1_5_Eight_Bar_Nylon.md says, and the boards are what the models used."""
import json
import math
import pathlib

import pytest

from magnet_holder import geometry_v15 as g
from magnet_holder import model_v15_probe as probe

ROOT = pathlib.Path(__file__).resolve().parents[1]


def filed(name):
    return json.loads((ROOT / "results" / name).read_text(encoding="utf-8"))


def test_boards_pass_kicads_checks():
    for name in ("NMR_v15_Probe_Main", "NMR_v15_Probe_Aux"):
        c = json.loads((ROOT / "kicad" / name / f"{name}.checks.json").read_text(encoding="utf-8"))
        assert not any(c.values()), (name, c)


def test_gradient_read_back_from_the_boards():
    """Through the nets: FB1, main winding, spacer, aux winding.  A winding the wrong way round gives about zero."""
    p = probe.paths("v1.5")
    assert probe.gradient(p) == pytest.approx(180.4, abs=1.0)
    turned = [q[::-1] if k < 3 else q for k, q in enumerate(p[0])], p[1]        # the main board's three layers reversed
    assert probe.gradient(turned) < 5.0
    assert filed("probe_v15.json")["v1.5"]["mt_per_m_per_a"] == pytest.approx(probe.gradient(p), rel=1e-6)


def test_nylon_is_stiff_enough():
    s = filed("magnet_v15_stiffness.json")
    move = [math.hypot(*v[:2]) / (s["E_short_MPa"] / 1000) for v in s["sections"]["v1.5"]["move_um_per_GPa"].values()]
    assert max(move) < 10.0
    assert s["sections"]["v1.5"]["peak_stress_MPa"] < 5.0
    assert s["field"]["after years"]["median_g"] < 0.4


def test_fits():
    assert filed("magnet_v15_fit.json")["ok"]
    assert all(c["ok"] for c in filed("base_v15_fit.json")["checks"])


def test_the_probe_stands_on_v1s_standoffs():
    assert g.STANDOFF_H == 15.0 and g.SEAT_HEIGHT - g.AXIS_HEIGHT == g.SEAT_DROP
    assert g.SEAT_HEIGHT - g.S_Y > 1.5


def test_tile_a_is_v1s():
    from base_v15 import geometry as b
    assert b.tile_a_differences() == []
    first = min(x for x in b.RIBS_X if x > b.X_SPLIT) - b.RIB / 2
    assert min(first, b.WINDOWS[1][1][0] - b.RIB) - (b.X_SPLIT + b.JOINT_WALL) >= b.JOINT_ROOM - 1e-9
