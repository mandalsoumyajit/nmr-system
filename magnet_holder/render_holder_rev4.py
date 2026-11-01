"""Pictures of the rev-4 holder (results/magnet_holder_rev4_views.png).

Two steps, because the CAD kernel and matplotlib live in different Pythons:

    python magnet_holder\\render_holder_rev4.py section   # cuts the solids
    python magnet_holder\\render_holder_rev4.py                                              # draws STL + sections

Panels: the body and the two plates, exploded along z; the section at z = 0 with the seated bars,
their magnetisation, the probe stack and the tube; the section through the screw rows (z = -12
for the axial bars' set screws, z = -15 for the diagonal clamps, and through the near plate's feet); and the far
plate's outer face.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
sys.path.insert(0, str(HERE.parent))
SECTIONS = OUT / "rev4_sections.json"


def dump_section() -> None:
    from build123d import Box, Pos
    from magnet_holder import geometry_rev4 as g
    from magnet_holder.build_holder_rev4 import ENGRAVE, build_body, build_plate
    body, far, near = build_body(), build_plate(True), build_plate(False)
    loops = []
    for solid, z, name in ((body, 6.0, "z6"), (body, -12.0, "z-12"), (body, -15.0, "z-15"), (near, g.Z1 - g.FOOT_IN / 2, "foot"),
                           (far, g.Z0 - g.PLATE_T + ENGRAVE / 2, "far")):
        slab = solid & (Pos(0, 0, z) * Box(200, 200, 0.02))
        for f in slab.faces():
            if abs(f.normal_at().Z) < 0.99 or f.center().Z < z:
                continue
            for w in f.wires():
                loops.append({"cut": name, "pts": [[p.X, p.Y] for p in w.positions([i / 400 for i in range(401)])]})
    SECTIONS.write_text(json.dumps(loops))
    print("section loops:", len(loops))


def read_stl(path: Path):
    import struct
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
    from matplotlib.patches import Circle, Polygon as MPoly, Rectangle
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from magnet_holder import geometry as g3
    from magnet_holder import geometry_rev4 as g

    fig = plt.figure(figsize=(17, 13), dpi=120)
    ax = fig.add_subplot(2, 2, 1, projection="3d")
    rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)          # (x, y, z) -> (x, -z, y): y up
    light = np.array([0.4, -0.6, 0.7]) / np.linalg.norm([0.4, -0.6, 0.7])
    for name, dz, base in (("rev4_body", 0.0, (0.62, 0.64, 0.68)), ("rev4_plate_far", -14.0, (0.35, 0.35, 0.38)),
                           ("rev4_plate_near", 14.0, (0.35, 0.35, 0.38))):
        tri = read_stl(OUT / f"{name}.stl") + np.array([0, 0, dz])
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
        shade = 0.35 + 0.65 * np.clip((nrm @ rot.T) @ light, 0, 1)
        col = np.clip(np.outer(shade, base) + 0.15, 0, 1)
        ax.add_collection3d(Poly3DCollection(tri @ rot.T, facecolors=np.c_[col, np.ones(len(col))], edgecolors="none"))
    ax.set_xlim(-30, 30); ax.set_ylim(-45, 45); ax.set_zlim(-24, 24)
    ax.set_box_aspect((60, 90, 48)); ax.view_init(elev=22, azim=-50); ax.set_axis_off()
    ax.set_title("aluminium body (wire EDM) and printed PA12 end plates, exploded along z", fontsize=10)

    loops = json.loads(SECTIONS.read_text())

    def outline(ax_, cut, mirror=False, ec="k", lw=0.9):
        for lp in loops:
            if lp["cut"] == cut:
                pts = np.array(lp["pts"]) * ([-1, 1] if mirror else [1, 1])
                ax_.add_patch(MPoly(pts, closed=True, fc="none", ec=ec, lw=lw))

    ax = fig.add_subplot(2, 2, 2)
    outline(ax, "z6")
    for b in g.bars():
        ax.add_patch(Rectangle((b.cx - b.w / 2, b.cy - b.w / 2), b.w, b.w, fc="0.78", ec="0.3", lw=0.8))
        ax.annotate("", xy=(b.cx + 2.2 * b.mx, b.cy + 2.2 * b.my), xytext=(b.cx - 2.2 * b.mx, b.cy - 2.2 * b.my),
                    arrowprops=dict(arrowstyle="-|>", color="tab:red", lw=1.6))
    for sy in (+1, -1):
        y0 = sy * (g3.COIL_H / 2 + g3.SOLDER)
        ax.add_patch(Rectangle((-g3.PADDLE_HALF, min(y0, y0 + sy * g3.BOARD_T)), 2 * g3.PADDLE_HALF, g3.BOARD_T,
                               fc="tab:green", alpha=0.8))
    ax.add_patch(Rectangle((-g3.COIL_X, -g3.COIL_H / 2), g3.COIL_W, g3.COIL_H, fc="tab:orange", alpha=0.3))
    ax.add_patch(Circle((0, 0), g3.TUBE_OD / 2, fill=False, ec="tab:blue"))
    ax.annotate("", xy=(3.0, 0), xytext=(-3.0, 0), arrowprops=dict(arrowstyle="-|>", color="tab:purple", lw=2.2))
    ax.text(0, 0.7, "B0", color="tab:purple", ha="center", fontsize=9)
    ax.add_patch(Circle((0, 0), g.R_AX, fill=False, ec="tab:blue", ls=":", lw=0.8))
    ax.add_patch(Circle((0, 0), g.R_DG, fill=False, ec="tab:red", ls=":", lw=0.8))
    ax.text(-19, 17.6, f"axial bars at R = {g.R_AX:.3f} mm (blue dotted), diagonal at {g.R_DG:.3f} mm (red dotted)",
            fontsize=8)
    ax.text(5.2, -1.4, "slit", fontsize=7, color="0.3")
    ax.add_patch(Circle(g.SENSOR_XY, g.SENSOR_D / 2, fill=False, ec="tab:red", ls="--", lw=1.0))
    ax.text(g.SENSOR_XY[0] + 2.0, g.SENSOR_XY[1] - 0.4, f"NTC hole, {g.SENSOR_D:.0f} mm, {g.SENSOR_DEPTH:.0f} mm from +z",
            fontsize=7, color="tab:red")
    for sx in (1, -1):
        ax.plot([sx * (g.S + 0.4)] * 2, [-g.HEATER_FILM[0] / 2, g.HEATER_FILM[0] / 2], color="tab:red", lw=3)
    ax.text(g.S - 0.6, g.HEATER_FILM[0] / 2 + 0.6, "heater film", fontsize=7, color="tab:red", ha="right")
    ax.set_aspect("equal"); ax.set_xlim(-21, 21); ax.set_ylim(-21, 19); ax.grid(alpha=0.2)
    ax.set_title("section z = 6 mm: seats, bars (red: magnetisation), probe stack, tube; red: the thermostat's "
                 "heaters and NTC", fontsize=10)
    ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")

    ax = fig.add_subplot(2, 2, 3)
    outline(ax, "z-12")
    for lp in loops:
        if lp["cut"] == "z-15":
            pts = np.array(lp["pts"])
            ax.add_patch(MPoly(pts, closed=True, fc="none", ec="tab:red", lw=0.7, ls="--"))
    for b in g.bars():
        ax.add_patch(Rectangle((b.cx - b.w / 2, b.cy - b.w / 2), b.w, b.w, fc="0.85", ec="0.5", lw=0.6))
    for s in g.screws():
        if abs(s.z - (-12.0)) < 1e-6 or abs(s.z - (-15.0)) < 1e-6:
            x0, y0 = s.x - s.dx * (g.S - (abs(s.x) if abs(s.dx) > 0.5 else abs(s.y))), s.y - s.dy * (
                g.S - (abs(s.x) if abs(s.dx) > 0.5 else abs(s.y)))
            ax.annotate("", xy=(s.x, s.y), xytext=(x0 - s.dx * 1.5, y0 - s.dy * 1.5),
                        arrowprops=dict(arrowstyle="-|>", color="tab:blue" if "set" in s.name else "tab:red", lw=1.3))
    ax.text(-20.5, 17.6, "black: section z = -12 (+-x set screws, M3; M2.5 beside the slit);  red dashed: z = -15 "
            "(diagonal clamps, M5)", fontsize=8)
    outline(ax, "foot", ec="0.55", lw=0.8)
    for x, z in g.foot_holes():
        if z > 0:
            ax.plot([x, x], [-g.S - 1.5, -g.S + g.FOOT_LIFT + g.FOOT_H + g.M3_HEAD[1]], color="0.4", lw=2.5)
    ax.text(-26.5, -21.3, f"grey: the near plate's feet (cut at z = {g.Z1 - g.FOOT_IN / 2:.1f}) and their M3 screws "
            "into the base plate's inserts", fontsize=8)
    ax.set_aspect("equal"); ax.set_xlim(-27, 27); ax.set_ylim(-22, 19); ax.grid(alpha=0.2)
    ax.set_title("screws: what pushes each bar onto its datum faces", fontsize=10)
    ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")

    ax = fig.add_subplot(2, 2, 4)
    outline(ax, "far", mirror=True)
    ax.set_aspect("equal"); ax.set_xlim(-21, 21); ax.set_ylim(-21, 19); ax.grid(alpha=0.2)
    ax.set_title("far plate, seen from -z (cut 0.3 mm into the engraving): arrows = each bar's magnetisation, long "
                 "arrow = B0", fontsize=10)
    ax.set_xlabel("-x (mm)"); ax.set_ylabel("y (mm)")
    fig.tight_layout()
    out = HERE.parent / "results" / "magnet_holder_rev4_views.png"
    fig.savefig(out)
    print("wrote", out)


if __name__ == "__main__":
    if sys.argv[1:] == ["section"]:
        dump_section()
    else:
        draw()
