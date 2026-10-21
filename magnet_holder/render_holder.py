"""Pictures of the built holder (results/magnet_holder_views.png).

Two steps, because the CAD kernel and matplotlib live in different Pythons:

    python magnet_holder\\render_holder.py section   # cuts the solid at z = 0
    python magnet_holder\\render_holder.py                                              # draws STL + section
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
sys.path.insert(0, str(HERE.parent))


def dump_section() -> None:
    from build123d import Box, Pos
    from magnet_holder.build_holder import build
    body = build()
    loops = []
    from magnet_holder.build_holder import ENGRAVE, Z_FAR
    for z, name in ((0.0, "z0"), (Z_FAR + ENGRAVE / 2, "far")):
        slab = body & (Pos(0, 0, z) * Box(200, 200, 0.02))
        for f in slab.faces():
            if abs(f.normal_at().Z) < 0.99 or f.center().Z < z:
                continue
            for w in f.wires():
                loops.append({"cut": name, "pts": [[p.X, p.Y] for p in (w.positions([i / 240 for i in range(241)]))]})
    (OUT / "holder_section.json").write_text(json.dumps(loops))
    print("section loops:", len(loops))


def read_stl(path: Path):
    import numpy as np
    data = path.read_bytes()
    if data[:5] == b"solid" and b"facet" in data[:400]:
        v = [list(map(float, l.split()[1:4])) for l in data.decode().splitlines() if l.strip().startswith("vertex")]
        return np.array(v).reshape(-1, 3, 3)
    n = struct.unpack("<I", data[80:84])[0]
    arr = np.frombuffer(data[84:84 + n * 50], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
    return arr["v"].reshape(-1, 3, 3).astype(float)


def draw() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from matplotlib.patches import Polygon as MPoly, Rectangle, Circle
    from magnet_holder import geometry as g

    tri = read_stl(OUT / "halbach_holder.stl")
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    fig = plt.figure(figsize=(17, 9.6), dpi=130)
    # (x, y, z) -> (x, -z, y): a rotation, so the picture is not mirrored, with y up
    rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    for k, (elev, azim, title) in enumerate(((24, -58, "insertion face (+z); top face: N and S over its bar's poles; right face: N"),
                                            (22, 128, "far face (-z): tube hole and B0; left face: S"))):
        ax = fig.add_subplot(2, 2, k + 1, projection="3d")
        t = tri @ rot.T
        light = np.array([0.4, -0.6, 0.7])
        light /= np.linalg.norm(light)
        shade = 0.35 + 0.65 * np.clip((nrm @ rot.T) @ light, 0, 1)
        col = np.stack([0.30 + 0.5 * shade, 0.45 + 0.45 * shade, 0.75 * shade + 0.2, np.ones_like(shade)], axis=1).clip(0, 1)
        pc = Poly3DCollection(t, facecolors=col, edgecolors="none")
        ax.add_collection3d(pc)
        ax.set_xlim(-24, 24); ax.set_ylim(-20, 18); ax.set_zlim(-21, 18)
        ax.set_box_aspect((48, 38, 39))
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off(); ax.set_title(title, fontsize=10)
    loops = json.loads((OUT / "holder_section.json").read_text())
    ax = fig.add_subplot(2, 2, 4)
    for lp in loops:
        if lp["cut"] == "far":
            pts = np.array(lp["pts"]) * [-1, 1]          # seen from -z: +x is to the left
            ax.add_patch(MPoly(pts, closed=True, fc="none", ec="k", lw=0.8))
    ax.set_aspect("equal"); ax.set_xlim(-24, 24); ax.set_ylim(-21, 18); ax.grid(alpha=0.2)
    ax.set_title("far face, seen from -z (cut 0.5 mm into the 1.0 mm engraving): B0 along +x", fontsize=10)
    ax.set_xlabel("-x (mm)"); ax.set_ylabel("y (mm)")
    ax = fig.add_subplot(2, 2, 3)
    for lp in loops:
        if lp["cut"] != "z0":
            continue
        pts = np.array(lp["pts"])
        ax.add_patch(MPoly(pts, closed=True, fc="none", ec="k", lw=1.0))
    for b in g.bars():
        ax.add_patch(Rectangle((b.cx - b.w / 2, b.cy - b.w / 2), b.w, b.w, fc="0.75", ec="0.3", lw=0.8))
        # its poles, as the holder marks them: N on the face the magnetisation points to
        for s, pole, col in ((+1, "N", "tab:red"), (-1, "S", "tab:blue")):
            ax.text(b.cx + s * 2.0 * b.mx, b.cy + s * 2.0 * b.my, pole, color=col, fontsize=9, weight="bold",
                    ha="center", va="center")
    for sy in (+1, -1):
        y0 = sy * (g.COIL_H / 2 + g.SOLDER)
        ax.add_patch(Rectangle((-g.PADDLE_HALF, min(y0, y0 + sy * g.BOARD_T)), 2 * g.PADDLE_HALF, g.BOARD_T, fc="tab:green", alpha=0.8))
    ax.add_patch(Rectangle((-g.COIL_X, -g.COIL_H / 2), g.COIL_W, g.COIL_H, fc="tab:orange", alpha=0.3))
    ax.add_patch(Circle((0, 0), g.TUBE_OD / 2, fill=False, ec="tab:blue"))
    ax.annotate("", xy=(2.0, 0), xytext=(-2.0, 0), arrowprops=dict(arrowstyle="-|>", color="tab:purple", lw=2))
    ax.text(0, 0.6, "B0", color="tab:purple", ha="center", fontsize=9)
    ax.axhline(-g.AXIS_HEIGHT, color="0.4", lw=0.8, ls="--")
    ax.text(-21, -g.AXIS_HEIGHT + 0.5, f"base plate ({g.STANDOFF_H:.0f} mm standoffs)", fontsize=7, color="0.3")
    ax.set_aspect("equal"); ax.set_xlim(-24, 24); ax.set_ylim(-21, 18)
    wr = g.wall_report()
    ax.set_title(f"section z = 0: walls {wr['wall_in_top_bottom_mm']:.2f} / {wr['wall_in_sides_mm']:.2f} mm, "
                 f"web {wr['web_between_pockets_mm']:.2f} mm", fontsize=10)
    ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)"); ax.grid(alpha=0.2)
    fig.tight_layout()
    out = HERE.parent / "results" / "magnet_holder_views.png"
    fig.savefig(out)
    print("wrote", out)


if __name__ == "__main__":
    if sys.argv[1:] == ["section"]:
        dump_section()
    else:
        draw()
