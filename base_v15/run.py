"""Build, check and draw v1.5's tile B with v1's own scripts (base/), on base_v15/geometry.py.

    python base_v15/run.py build      base_v15/out/base_v15_tile_B.step, .stl
    python base_v15/run.py check      v1's fit checks, on the new tile B with v1's tile A (results/base_v15_fit.json)
    python base_v15/run.py draw       the insert drawing for the print order, and results/base_v15_layout.png

v1's scripts are run in this process with this geometry in place of theirs; their files are not touched.
v1's labels are cut in Verdana Bold; where that font is missing, DejaVu Sans Bold is used and goes through the
same stroke checks.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from base_v15 import geometry as g  # noqa: E402
from magnet_holder import geometry_v15 as mh  # noqa: E402
from tools import engraving  # noqa: E402

OUT = HERE / "out"
import base  # noqa: E402

sys.modules["base.geometry"] = base.geometry = g
if not engraving.FONT.exists():
    alt = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    engraving.text_sketch.__defaults__ = tuple(alt if d == engraving.FONT else d for d in engraving.text_sketch.__defaults__)


def v1_script(name: str, swaps=()):
    """base/<name>.py as a module, with ``swaps`` made in its source."""
    path = ROOT / "base" / f"{name}.py"
    mod = types.ModuleType(f"base.{name}")
    mod.__file__ = str(path)
    sys.modules[f"base.{name}"] = mod
    setattr(base, name, mod)
    exec(compile(g.swapped(path, list(swaps)), str(path), "exec"), mod.__dict__)
    return mod


# the plate's lower part, under the magnet
SEAT = [("body -= Pos(0, 0, -T - 1.0) * extrude(pockets(), T + 1.0 - g.SKIN)",
         "body -= box(g.X_STEP, -500, 500, 500, -g.SEAT_DROP, 50)\n"
         "    for lo, hi, zt in ((-500, g.X_STEP, 0.0), (g.X_STEP, 500, -g.SEAT_DROP)):\n"
         "        body -= Pos(0, 0, -T - 1.0) * extrude(pockets() & rect(lo, -500, hi, 500), T + 1.0 - g.SKIN + zt)"),
        ("body -= Pos(h.x, h.y, 0.01) * Cylinder(d / 2, depth", "body -= Pos(h.x, h.y, g.top(h.x) + 0.01) * Cylinder(d / 2, depth"),
        ("body -= Pos(0, 0, -ENGRAVE) * extrude(sk, ENGRAVE + 0.01)",
         "for lo, hi, zt in ((-500, g.X_STEP, 0.0), (g.X_STEP, 500, -g.SEAT_DROP)):\n"
         "        body -= Pos(0, 0, zt - ENGRAVE) * extrude(sk & rect(lo, -500, hi, 500), ENGRAVE + 0.01)")]
HOLDER = [("from magnet_holder import geometry as mh", "from magnet_holder import geometry_v15 as mh")]


def build() -> int:
    from build123d import export_step, export_stl
    diff = g.tile_a_differences()
    print("tile A against v1's: " + ("the same" if not diff else f"DIFFERS in {diff}"))
    tiles, rep = v1_script("build_base", SEAT).build()
    b = tiles["B"]
    OUT.mkdir(exist_ok=True)
    bb = b.bounding_box()
    print(f"tile B: valid {b.is_valid}, {b.volume / 1000:.1f} cm3, {bb.max.X - bb.min.X:.1f} x {bb.max.Y - bb.min.Y:.1f} x {bb.max.Z - bb.min.Z:.1f} mm; marks {'ok' if rep['ok'] else 'FAIL'}")
    export_step(b, str(OUT / "base_v15_tile_B.step"))
    export_stl(b, str(OUT / "base_v15_tile_B.stl"), tolerance=0.02, angular_tolerance=0.1)
    (OUT / "marks.json").write_text(json.dumps(rep, indent=1, default=float) + "\n", encoding="utf-8")
    return int(bool(diff) or not rep["ok"])


# v1.5's own checks of the joint, run among v1's: a screw put in from tile B, for a tile A with round holes
JOINT_FROM_B = '''    # --- the same screws from tile B's side, through a tile A printed with round holes (its nut held in tile A's bay)
    drilled = ends["A"] + bb.box(g.X_SPLIT - g.JOINT_WALL, g.ZONE1[1] + 1, g.X_SPLIT - g.JOINT_GAP / 2, g.ZONE1[3] - 1, -T, -1.0)
    for y in g.JOINT_BOLT_Y:
        drilled -= axial(g.X_SPLIT - 10, y, z, 1.7, 12)
    old = {"A": drilled, "B": ends["B"]}
    for y in g.JOINT_BOLT_Y:
        def from_b(back, dz=0.0):
            h = xb + w["t"] + back
            return axial(h - 16.0, y, z + dz, 1.5, 16.0) + axial(h, y, z + dz, g.JOINT_BOLT["head_d"] / 2, g.JOINT_BOLT["head_h"])
        check(f"joint from tile B at Y {y:.1f}: the washer in its groove", axial(xb + 0.01, y, z, w["d"] / 2, w["t"]), bodies=old)
        for dz in (-9.0, -6.0, -3.0, 0.0):
            check(f"joint from tile B at Y {y:.1f}: the screw lowered into the slot behind tile A, {-dz:.0f} mm to go", from_b(12.0, dz), bodies=old)
        for back in (8.0, 4.0, 0.0):
            check(f"joint from tile B at Y {y:.1f}: slid in, {back:.0f} mm to go", from_b(back), bodies=old)
        check(f"joint from tile B at Y {y:.1f}: 1 mm low it MUST hit tile A's round hole", from_b(0.0, -1.0), want_overlap=True, where="A", bodies=old)
        r = key["af"] / 2 / math.cos(math.radians(30))
        for turn in (-35.0, 0.0, 35.0):
            x = xb + w["t"] + g.JOINT_BOLT["head_h"] + key["short"] - 1.3
            arm = Pos(x, y, z) * Rot(turn, 0, 0) * Rot(180, 0, 0) * Cylinder(r, key["long"], align=(Align.CENTER, Align.CENTER, Align.MIN))
            check(f"joint from tile B at Y {y:.1f}: the hex key swung to {turn:+.0f} degrees", arm + axial(x - key["short"] + 1.3, y, z, r, key["short"] - 1.3), bodies=old)
'''


def check() -> int:
    """v1's checks, the holder's body as v1.5's rectangle, on the files: tile A is v1's as printed."""
    from build123d import import_step
    bb = v1_script("build_base", SEAT)
    tiles = {"A": import_step(str(ROOT / "base" / "out" / "base_tile_A.step")), "B": import_step(str(OUT / "base_v15_tile_B.step"))}
    bb.build = lambda: (tiles, json.loads((OUT / "marks.json").read_text(encoding="utf-8")))
    return v1_script("check_fit", HOLDER + [
        ("z_body0 = mh.AXIS_HEIGHT - mh.HOLDER_S", "z_body0 = mh.AXIS_HEIGHT - mh.S_Y"),
        ("body = bb.box(h0, g.Y_BORE - mh.HOLDER_S, h1, g.Y_BORE + mh.HOLDER_S, z_body0, mh.AXIS_HEIGHT + mh.HOLDER_S)",
         "body = bb.box(h0 - mh.COVER_T, g.Y_BORE - mh.EAR_X - mh.EAR_R, h1, g.Y_BORE + mh.EAR_X + mh.EAR_R, z_body0, mh.AXIS_HEIGHT + mh.S_Y)"),
        ("feet = bb.box(h0, g.Y_BORE - mh.FOOT_HALF_W, h1, g.Y_BORE + mh.FOOT_HALF_W, 0.01, z_body0 + 1.5)",
         "feet = bb.box(h0, g.Y_BORE - mh.FOOT_HALF_W, h1, g.Y_BORE + mh.FOOT_HALF_W, 0.01 - g.SEAT_DROP, z_body0 + 1.5)"),
        ("core = Pos(h.x, h.y, -0.05)", "zt = g.top(h.x)\n            core = Pos(h.x, h.y, zt - 0.05)"),
        ("ring = Pos(h.x, h.y, 0.0) * Cylinder(d / 2 + g.INSERT_WALL, T - 0.05,", "ring = Pos(h.x, h.y, zt) * Cylinder(d / 2 + g.INSERT_WALL, T + zt - 0.05,"),
        ("flat = Pos(h.x, h.y, 0.0)", "flat = Pos(h.x, h.y, zt)"),
        ("Pos(h.x, h.y, 0.1) * Cylinder(d / 2 + 0.05, 5.0,", "Pos(h.x, h.y, zt + 0.2) * Cylinder(d / 2 + 0.05, 5.0,"),
        ("    for t, body in tiles.items():\n        b = body.bounding_box()", JOINT_FROM_B + "    for t, body in tiles.items():\n        b = body.bounding_box()"),
        ('"base_fit.json"', '"base_v15_fit.json"')]).main()


# the insert drawing's outline is a cut 1.5 mm under the top face, which over the magnet's seat is SEAT_DROP lower
DRAWING = [("    slab = body & (Pos(0, 0, z) * Box(1000, 400, 0.02))\n",
            "    cuts = [body & (Pos(g.X_STEP + s * 500, 0, z + g.top(g.X_STEP + s)) * Box(1000, 400, 0.02)) for s in (-1, 1)]\n"),
           ("    for f in slab.faces():\n", "    for f in [f for c in cuts for f in c.faces()]:\n"),
           ("or f.center().Z < z:", "or f.center().Z < z + g.top(f.center().X):"),
           ("{r['face']:18s}", "{r['face'] if g.top(r['x']) == 0 else 'lower top face':18s}"),
           ('"are plain clearance."]', '"are plain clearance.",\n'
            '              f"The top face right of X = {g.X_STEP - x0:.1f} is {g.SEAT_DROP:.0f} mm lower than the rest (\'lower top face\'): inserts there are flush with it."]'),
           ('    ax.set_aspect("equal")\n', '    ax.annotate(f"step: the top face is {g.SEAT_DROP:.0f} mm lower to the right", xy=(g.X_STEP - x0, bb.max.Y - y0 - 33), '
            'xytext=(g.X_STEP - x0 - 60, bb.max.Y - y0 - 8), fontsize=11, arrowprops=dict(arrowstyle="->", lw=0.8))\n    ax.set_aspect("equal")\n')]


def draw() -> int:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d = v1_script("insert_drawing", DRAWING + [("base_tile_{tile}.step", "base_v15_tile_{tile}.step"), ('f"base_tile_{tile}.stl, top', 'f"base_v15_tile_{tile}.stl, top'),
                                     ('f"base_tile_{tile}_inserts.{ext}"', 'f"base_v15_tile_{tile}_inserts.{ext}"'), ('f"base_tile_{tile}_inserts.pdf"', 'f"base_v15_tile_{tile}_inserts.pdf"')])
    d.OUT = OUT
    d.draw("B")
    src = HOLDER + [("rbox(ax, h0, g.Y_BORE - mh.HOLDER_S, h1, g.Y_BORE + mh.HOLDER_S,", "rbox(ax, h0, g.Y_BORE - mh.S_X, h1, g.Y_BORE + mh.S_X,"),
                    ("rbox(ax, h0, mh.AXIS_HEIGHT - mh.HOLDER_S, h1, mh.AXIS_HEIGHT + mh.HOLDER_S,", "rbox(ax, h0, mh.AXIS_HEIGHT - mh.S_Y, h1, mh.AXIS_HEIGHT + mh.S_Y,"),
                    ("mh.AXIS_HEIGHT + mh.HOLDER_S + 2", "mh.AXIS_HEIGHT + mh.S_Y + 2"), ("g.X_C - 34.6", "g.X_C - 49.6")]
    r = v1_script("render_base", src)
    fig, ax = plt.subplots(2, 1, figsize=(15, 11), dpi=130, height_ratios=[1.9, 1])
    r.plan(ax[0])
    r.elevation(ax[1])
    ax[1].add_patch(plt.Rectangle((g.X_STEP, -g.SEAT_DROP), g.X_END - g.X_STEP + 1, g.SEAT_DROP, fc="white", ec="none", zorder=1.5))
    ax[1].plot([g.X_STEP, g.X_STEP, g.X_END], [0, -g.SEAT_DROP, -g.SEAT_DROP], color="0.4", lw=0.8, zorder=1.6)
    for z in mh.FOOT_Z:
        ax[1].add_patch(plt.Rectangle((g.X_C - z - mh.FOOT_T, -g.SEAT_DROP), mh.FOOT_T, mh.FOOT_TOP + mh.SEAT_HEIGHT, fc="#d08a86", ec="none", zorder=1.7))
    ax[1].annotate("the magnet's seat, 3 mm lower", xy=(g.X_STEP + 3, -g.SEAT_DROP), xytext=(150, -10), fontsize=7, va="center",
                   arrowprops=dict(arrowstyle="-", lw=0.6))
    ax[0].set_title("v1.5 system base: v1's tile A (left of the joint) and the longer tile B")
    fig.tight_layout()
    fig.savefig(ROOT / "results" / "base_v15_layout.png")
    print("wrote", ROOT / "results" / "base_v15_layout.png")
    return 0


if __name__ == "__main__":
    sys.exit({"build": build, "check": check, "draw": draw}[sys.argv[1]]())
