"""Renders the assembled 4-piece 3-D STL views, monolithic cruciform 0°/90° slot + pentagonal
V-tunnel cross-sections, longitudinal datum section, and multi-stop HGM09 calibration curves
into ``results/br_harness_views.png``.

    python br_harness\\render_harness.py

Run ``br_harness/build_harness.py`` first so all 4 ``br_harness/out/*.stl`` meshes exist.
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Polygon as MPoly, Rectangle  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
RES = HERE.parent / "results"
sys.path.insert(0, str(HERE.parent))
from br_harness import fit_br as fb  # noqa: E402
from br_harness import geometry as g  # noqa: E402

# Stock hardware as ordered (docs/orders), drawn for the 12.7 mm cube; lengths in mm.
# Screw head and knob sizes are schematic: they were not read from a drawing.
PIN_L = g.PIN_STOP_L                  # 316 stainless stop pin, 3 x 20
B1_L, C1_L, C34_L, C5_L, Z_L = 20.0, 35.0, 16.0, 42.0, 20.0    # nylon M3 screws
WASHER_T = 0.5                        # nylon washer
Z_SPACER = 8.0                        # nylon spacer under the shelf (12.7 mm magnets, no washers)
STANDOFF_BODY, STANDOFF_STUD, STANDOFF_AF = 25.0, 6.0, 5.0     # brass M3 male/female standoff on C5
STANDOFF_GRIP = 10.0                  # screw thread inside the standoff, screwed fully home
HEAD_H, HEAD_R = 2.0, 2.75
NYLON, STEEL, PLATED, BRASS = "#fffdf0", "#7f8c99", "#b9c2ca", "#b8860b"
NYLON3, STEEL3, PLATED3 = (0.97, 0.96, 0.88), (0.50, 0.55, 0.60), (0.70, 0.74, 0.78)


def read_stl(path: Path) -> np.ndarray:
    data = path.read_bytes()
    if data[:5] == b"solid" and b"facet" in data[:400]:
        v = [list(map(float, ln.split()[1:4])) for ln in data.decode().splitlines() if ln.strip().startswith("vertex")]
        return np.array(v, dtype=float).reshape(-1, 3, 3)
    n = struct.unpack("<I", data[80:84])[0]
    arr = np.frombuffer(data[84:84 + n * 50], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
    return arr["v"].reshape(-1, 3, 3).astype(float)


def box_tris(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> np.ndarray:
    c = np.array(
        [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
         [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], dtype=float
    )
    quads = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (0, 3, 7, 4), (1, 2, 6, 5)]
    tris = []
    for a, b, d, e in quads:
        tris.append([c[a], c[b], c[d]])
        tris.append([c[a], c[d], c[e]])
    return np.array(tris, dtype=float)


def cyl_axis_tris(axis: str, u0: float, v0: float, s0: float, s1: float, r: float, n: int = 26) -> np.ndarray:
    ang = np.linspace(0.0, 2.0 * math.pi, n + 1)
    tris = []
    for i in range(n):
        a0, a1 = ang[i], ang[i + 1]
        c0, s_a0 = r * math.cos(a0), r * math.sin(a0)
        c1, s_a1 = r * math.cos(a1), r * math.sin(a1)
        if axis == "Y":
            p00, p01 = [u0 + c0, s0, v0 + s_a0], [u0 + c1, s0, v0 + s_a1]
            p10, p11 = [u0 + c0, s1, v0 + s_a0], [u0 + c1, s1, v0 + s_a1]
        elif axis == "Z":
            p00, p01 = [u0 + c0, v0 + s_a0, s0], [u0 + c1, v0 + s_a1, s0]
            p10, p11 = [u0 + c0, v0 + s_a0, s1], [u0 + c1, v0 + s_a1, s1]
        else:   # X
            p00, p01 = [s0, u0 + c0, v0 + s_a0], [s0, u0 + c1, v0 + s_a1]
            p10, p11 = [s1, u0 + c0, v0 + s_a0], [s1, u0 + c1, v0 + s_a1]
        tris.append([p00, p01, p11])
        tris.append([p00, p11, p10])
    return np.array(tris, dtype=float)


def render_sorted_scene_3d(ax, meshes: list[tuple[np.ndarray, tuple[float, float, float], float]],
                           elev: float = 28.0, azim: float = -44.0):
    """Combine all meshes and painter-sort every triangle by camera depth for artifact-free 3D rendering."""
    el, az = math.radians(elev), math.radians(azim)
    cam = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    light = np.array([-0.35, -0.55, 0.76])
    light /= np.linalg.norm(light)

    all_tris = []
    all_rgba = []
    for tris, rgb, alpha in meshes:
        nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
        shade = 0.36 + 0.64 * np.abs(nrm @ light)
        cols = np.clip(np.outer(shade, rgb) + 0.05, 0.0, 1.0)
        rgba = np.c_[cols, np.full(len(cols), alpha)]
        all_tris.append(tris)
        all_rgba.append(rgba)

    T = np.concatenate(all_tris, axis=0)
    C = np.concatenate(all_rgba, axis=0)
    cent = T.mean(axis=1)
    order = np.argsort(cent @ cam)
    ax.add_collection3d(Poly3DCollection(T[order], facecolors=C[order], edgecolors="none"))
    ax.view_init(elev=elev, azim=azim)


def draw_views() -> Path:
    RES.mkdir(parents=True, exist_ok=True)
    fig = plt.figure(figsize=(17.5, 13.0), dpi=135)

    # ------------------------------------------------------------------
    # Panel A: 3-D Assembled 4-Piece STL Render (S = 6 mm, 12.7 mm Cube)
    # ------------------------------------------------------------------
    ax1 = fig.add_subplot(2, 2, 1, projection="3d")
    s_s = 6.0
    mag = g.CATALOG_MAGNETS[3]   # 12.7 x 12.7 x 12.7 mm SmCo30 cube
    z_sh = g.CARR_FLOOR_Z1 + Z_SPACER            # the shelf rests on the spacers
    z_mag = z_sh + g.ZSHELF_T + mag.hz / 2.0     # 0.15 mm below the axis with this stack

    stl_items = [
        ("br_base", (0.0, 0.0, 0.0), (0.36, 0.39, 0.43), 1.0),
        ("br_z_shelf", (s_s, 0.0, z_sh), (0.55, 0.60, 0.66), 1.0),
        ("br_y_fence", (s_s, mag.ly / 2.0, 0.0), (0.18, 0.56, 0.40), 0.96),
        ("br_carriage", (s_s, 0.0, 0.0), (0.76, 0.73, 0.67), 0.34),   # translucent to show interior!
    ]
    scene_meshes = []
    for name, off, rgb, al in stl_items:
        tri = read_stl(OUT / f"{name}.stl") + np.array(off, dtype=float)
        scene_meshes.append((tri, rgb, al))

    # 40.10.0010 Probe (FR-4 blade + Ø11 mm aluminum handle), 12.7 mm cube magnet,
    # Ø3.0 x 20 mm stainless stop pin at S = 6 mm, and the nylon screws, spacers and C5 standoff
    blade_tri = box_tris(
        g.BX_DATUM_X - g.PROBE_BLADE_T, g.BX_DATUM_X,
        g.Y_BLADE_TIP, g.Y_HANDLE_START,
        g.Z_AXIS - g.PROBE_BLADE_W / 2.0, g.Z_AXIS + g.PROBE_BLADE_W / 2.0,
    )
    handle_tri = cyl_axis_tris("Y", g.X_PROBE, g.Z_AXIS, g.Y_HANDLE_START, g.Y_HANDLE_END - 15.0, g.PROBE_HANDLE_D / 2.0)
    mag_tri = box_tris(
        s_s + g.CARR_FRONT_WALL_T, s_s + g.CARR_FRONT_WALL_T + mag.tx,
        -mag.ly / 2.0, mag.ly / 2.0,
        z_mag - mag.hz / 2.0, z_mag + mag.hz / 2.0,
    )
    pin_z0 = g.RAIL_HEAD_Z1 - 10.0                # bottom of the 10 mm deep stop-pin hole
    pin_tri = cyl_axis_tris("Z", 4.50, -7.00, pin_z0, pin_z0 + PIN_L, 1.50)

    # C5: stud tip on the magnet, standoff body, then the nylon screw through the rear wall
    x_tip = s_s + g.CARR_FRONT_WALL_T + mag.tx
    x_body0 = x_tip + STANDOFF_STUD
    x_body1 = x_body0 + STANDOFF_BODY
    x_scr0 = x_body1 - STANDOFF_GRIP
    x_scr1 = x_scr0 + C5_L
    hardware = [
        (cyl_axis_tris("X", 0.0, g.Z_AXIS, x_tip, x_body0, 1.50), PLATED3),
        (cyl_axis_tris("X", 0.0, g.Z_AXIS, x_body0, x_body1, STANDOFF_AF / 2.0, 6), PLATED3),
        (cyl_axis_tris("X", 0.0, g.Z_AXIS, x_body1, x_scr1, 1.50), NYLON3),
        (cyl_axis_tris("X", 0.0, g.Z_AXIS, x_scr1, x_scr1 + HEAD_H, HEAD_R, 6), NYLON3),
    ]
    # B1: nylon thumbscrew resting on the probe handle
    b1_z0 = g.Z_AXIS + g.PROBE_HANDLE_D / 2.0
    hardware += [
        (cyl_axis_tris("Z", *g.B1_XY, b1_z0, b1_z0 + B1_L, 1.50), NYLON3),
        (cyl_axis_tris("Z", *g.B1_XY, b1_z0 + B1_L, b1_z0 + B1_L + 4.0, 5.0), NYLON3),
    ]
    # C1: rail lock, tip on the side of the T-head
    y_c1 = -g.RAIL_HEAD_HALF_Y - C1_L
    hardware += [
        (cyl_axis_tris("Y", s_s + g.C1_XZ[0], g.C1_XZ[1], y_c1, -g.RAIL_HEAD_HALF_Y, 1.50), NYLON3),
        (cyl_axis_tris("Y", s_s + g.C1_XZ[0], g.C1_XZ[1], y_c1 - HEAD_H, y_c1, HEAD_R, 6), NYLON3),
    ]
    # C3, C4: washer and head on top of the fence
    for cx, cy in (g.C3_XY, g.C4_XY):
        z_w = g.FENCE_ARM_Z1 + WASHER_T
        hardware += [
            (cyl_axis_tris("Z", s_s + cx, cy, z_w - C34_L, z_w, 1.50), NYLON3),
            (cyl_axis_tris("Z", s_s + cx, cy, g.FENCE_ARM_Z1, z_w, 3.0), NYLON3),
            (cyl_axis_tris("Z", s_s + cx, cy, z_w, z_w + HEAD_H, HEAD_R, 6), NYLON3),
        ]
    # Z1, Z2: washer and head under the carriage floor, 8 mm spacer between floor and shelf
    z_zh = g.CARR_FLOOR_Z0 - WASHER_T
    for sy in (-1.0, 1.0):
        zx, zy = s_s + g.ZSHELF_SCREW_X, sy * g.ZSHELF_SCREW_Y
        hardware += [
            (cyl_axis_tris("Z", zx, zy, z_zh, z_zh + Z_L, 1.50), NYLON3),
            (cyl_axis_tris("Z", zx, zy, g.CARR_FLOOR_Z1, z_sh, 3.0), NYLON3),
            (cyl_axis_tris("Z", zx, zy, z_zh - HEAD_H, z_zh, HEAD_R, 6), NYLON3),
        ]

    scene_meshes.append((blade_tri, (0.15, 0.58, 0.25), 1.0))
    scene_meshes.append((handle_tri, (0.76, 0.79, 0.84), 0.96))
    scene_meshes.append((mag_tri, (0.86, 0.18, 0.16), 1.0))
    scene_meshes.append((pin_tri, STEEL3, 1.0))
    scene_meshes.extend((tri, rgb, 1.0) for tri, rgb in hardware)
    render_sorted_scene_3d(ax1, scene_meshes, elev=27.0, azim=-44.0)

    ax1.set_xlim(-24, 114)
    ax1.set_ylim(-52, 136)
    ax1.set_zlim(0, 80)
    ax1.set_box_aspect((138, 188, 80))
    ax1.set_axis_off()
    ax1.set_title(
        "A. Streamlined 4-Piece PA12-HP Harness (STLs at Pinned Stop S = 6 mm with 40.10.0010 Probe\n"
        "& 12.7 mm SmCo Cube; carriage translucent to reveal Z-shelf, +Y fence & C5 pusher;\nC2 not fitted: it does not reach this cube)",
        fontsize=9.8, weight="bold", pad=6,
    )

    # ------------------------------------------------------------------
    # Panel B: Longitudinal X-Z Section at Y = 0 (4-Piece Metrology Chain)
    # ------------------------------------------------------------------
    ax2 = fig.add_subplot(2, 2, 2)
    # Base floor & T-rail
    ax2.add_patch(Rectangle((g.TOWER_X0, 0.0), g.RAIL_X1 - g.TOWER_X0, g.BASE_T, fc="#cfd4d9", ec="#2b3036", lw=0.9))
    ax2.add_patch(Rectangle((0.0, g.BASE_T), g.RAIL_X1, g.RAIL_HEAD_Z1 - g.BASE_T, fc="#dde1e5", ec="#2b3036", lw=0.8))
    # Integral cruciform tower [-20, 0] x [8, 58]
    ax2.add_patch(Rectangle((g.TOWER_X0, g.BASE_T), -g.TOWER_X0, g.CRUC_V_Z[0] - g.BASE_T, fc="#cfd4d9", ec="#2b3036", lw=0.9))
    ax2.add_patch(Rectangle((g.TOWER_X0, g.CRUC_V_Z[1]), -g.TOWER_X0, g.TOWER_TOP_Z - g.CRUC_V_Z[1], fc="#cfd4d9", ec="#2b3036", lw=0.9))
    # Continuous 1.45 mm front shield wall [-1.45, 0] across slot height
    ax2.add_patch(Rectangle((-g.SHIELD_WALL_T, g.CRUC_V_Z[0]), g.SHIELD_WALL_T, g.CRUC_V_Z[1] - g.CRUC_V_Z[0], fc="#b0b8c0", ec="#2b3036", lw=0.9))

    # FR-4 blade in BX vertical slot + Hall active spot
    ax2.add_patch(Rectangle((g.BX_DATUM_X - g.PROBE_BLADE_T, g.Z_AXIS - 1.9), g.PROBE_BLADE_T, 3.8, fc="#2e8b57", ec="k", lw=0.8, zorder=4))
    ax2.plot(g.X_HALL_NOM, g.Z_AXIS, "o", color="#ffeb3b", mec="k", ms=5.5, zorder=6)

    # Pinned stop at S = 6 mm (Ø3.0 x 20 mm stainless pin at X = 4.50, projected from Y = -7.0)
    ax2.add_patch(Rectangle((3.00, pin_z0), 3.00, PIN_L, fc=STEEL, ec="#2b3036", lw=1.0, ls="-", zorder=5))
    ax2.annotate("Stop pin\n3 x 20 mm\n(S = 6)", xy=(3.0, 24.0), xytext=(-10.5, 24.0), ha="center", va="center",
                 fontsize=7.6, weight="bold", color="#2b3036", arrowprops=dict(arrowstyle="->", lw=0.9), zorder=8)

    # Monolithic Carriage at X = S = 6 mm (X in [6, 76])
    ax2.add_patch(Rectangle((s_s, g.CARR_FLOOR_Z0), g.CARR_LEN_X, g.CARR_FLOOR_Z1 - g.CARR_FLOOR_Z0, fc="#e6e2d8", ec="#444", lw=0.9))
    ax2.add_patch(Rectangle((s_s, 25.0), g.CARR_FRONT_WALL_T, 21.0, fc="#e6e2d8", ec="#444", lw=0.9))
    ax2.add_patch(Rectangle((s_s, 50.0), g.CARR_FRONT_WALL_T, g.CARR_BRIDGE_Z0 - 50.0, fc="#e6e2d8", ec="#444", lw=0.9))
    ax2.add_patch(Rectangle((s_s, g.CARR_BRIDGE_Z0), g.CARR_BRIDGE_X1, g.CARR_TOP_Z - g.CARR_BRIDGE_Z0, fc="#d6d0c2", ec="#444", lw=0.9))
    # Integral 11.0 mm rear pusher wall [S+59, S+70] x [25, 66]
    rw_x0 = s_s + g.CARR_REAR_X0
    ax2.add_patch(Rectangle((rw_x0, 25.0), g.CARR_REAR_WALL_T, g.CARR_TOP_Z - 25.0, fc="#dcd6c8", ec="#444", lw=0.9))

    # Z-shelf on its nylon spacer, screw and washer at X = S + 35.0 (projected from Y = +-24.8)
    ax2.add_patch(Rectangle((s_s + g.ZSHELF_X0, z_sh), g.ZSHELF_X1 - g.ZSHELF_X0, g.ZSHELF_T, fc="#c2c9d1", ec="#333", lw=0.9, zorder=3))
    sc_x = s_s + g.ZSHELF_SCREW_X
    ax2.add_patch(Rectangle((sc_x - 2.0, z_sh), 4.0, 5.0, fc=BRASS, ec="k", lw=0.7, zorder=4))             # Z insert
    ax2.add_patch(Rectangle((sc_x - 3.0, g.CARR_FLOOR_Z1), 6.0, Z_SPACER, fc=NYLON, ec="#444", lw=0.9, zorder=4))
    ax2.add_patch(Rectangle((sc_x - 1.5, z_zh), 3.0, Z_L, fc=NYLON, ec="#444", lw=0.7, ls="--", zorder=5))
    ax2.add_patch(Rectangle((sc_x - 3.0, z_zh), 6.0, WASHER_T, fc=NYLON, ec="#444", lw=0.7, zorder=5))
    ax2.add_patch(Rectangle((sc_x - HEAD_R, z_zh - HEAD_H), 2 * HEAD_R, HEAD_H, fc=NYLON, ec="#444", lw=0.9, zorder=5))
    ax2.annotate("8 mm spacer on Z1, Z2\n(M3 x 20 nylon)", xy=(sc_x - 3.0, 29.0), xytext=(sc_x - 16.5, 29.0),
                 ha="center", va="center", fontsize=7.4, arrowprops=dict(arrowstyle="->", lw=0.9), zorder=8)

    # Magnet (12.7 mm cube)
    mx0 = s_s + g.CARR_FRONT_WALL_T
    ax2.add_patch(Rectangle((mx0, z_mag - mag.hz / 2.0), mag.tx, mag.hz, fc="#e0433e", ec="#7a120f", lw=1.1, zorder=4))
    ax2.annotate("", xy=(mx0 + 2.0, g.Z_AXIS), xytext=(mx0 + mag.tx - 2.0, g.Z_AXIS),
                 arrowprops=dict(arrowstyle="->", color="white", lw=1.8), zorder=5)

    # Rear M3*4*5 factory insert C5 + 42 mm nylon screw + 25 mm brass standoff
    for x0, x1, r, col, zo in (
        (x_tip, x_body0, 1.5, PLATED, 5),
        (x_scr0, x_scr1, 1.5, NYLON, 6),
        (x_body0, x_body1, STANDOFF_AF / 2.0, PLATED, 5),
        (x_scr1, x_scr1 + HEAD_H, HEAD_R, NYLON, 6),
    ):
        ax2.add_patch(Rectangle((x0, g.Z_AXIS - r), x1 - x0, 2 * r, fc=col, ec="#333", lw=0.8, zorder=zo))
    ax2.add_patch(Rectangle((rw_x0 + g.CARR_REAR_WALL_T - 5.0, g.Z_AXIS - 2.0), 5.0, 4.0, fc=BRASS, ec="k", lw=0.7, zorder=5))
    ax2.annotate("25 mm standoff", xy=(x_body0 + 14.0, g.Z_AXIS + 2.5), xytext=(x_body0 + 14.0, 55.5), ha="center",
                 fontsize=7.9, arrowprops=dict(arrowstyle="->", lw=0.9), zorder=8)
    ax2.legend(handles=[Rectangle((0, 0), 1, 1, fc=c, ec="#333", lw=0.8, label=lab) for c, lab in (
        (NYLON, "Nylon"), (PLATED, "Brass, nickel plated"), (BRASS, "Brass insert"), (STEEL, "316 stainless"))],
        fontsize=7.3, loc="upper right", framealpha=0.95)

    ax2.axhline(g.Z_AXIS, color="#c62828", ls="-.", lw=0.9, zorder=2)
    ax2.annotate("", xy=(mx0, 68.5), xytext=(g.X_HALL_NOM, 68.5),
                 arrowprops=dict(arrowstyle="<->", color="#b71c1c", lw=1.4), zorder=8)
    ax2.plot([g.X_HALL_NOM, g.X_HALL_NOM], [g.Z_AXIS, 69.8], ls=":", color="#b71c1c", lw=0.9)
    ax2.plot([mx0, mx0], [g.Z_AXIS + mag.hz / 2.0, 69.8], ls=":", color="#b71c1c", lw=0.9)
    ax2.text(3.5, 70.3, "d(S) = S + 5.00 mm (11.0 mm at S=6)", ha="left", va="bottom",
             fontsize=8.3, color="#b71c1c", weight="bold")

    ax2.annotate("Integral cruciform slot\nHall (-3.45, 0, 48.0)", xy=(g.X_HALL_NOM, g.Z_AXIS),
                 xytext=(-24.5, 62.5), fontsize=7.9, arrowprops=dict(arrowstyle="->", lw=0.9))
    ax2.annotate("1.55 mm datum wall\n(Ø4.0 bore at Z=48)", xy=(mx0, 52.0),
                 xytext=(mx0 + 8.5, 60.5), fontsize=7.9, arrowprops=dict(arrowstyle="->", lw=0.9))
    ax2.annotate("Integral rear wall + C5\n(M3*4*5 + M3 x 42 nylon screw)", xy=(rw_x0 + 8.0, g.Z_AXIS),
                 xytext=(rw_x0 - 15.0, 11.5), fontsize=7.9, arrowprops=dict(arrowstyle="->", lw=0.9))

    ax2.set_aspect("equal")
    ax2.set_xlim(-26, 98)
    ax2.set_ylim(-2, 78)
    ax2.grid(alpha=0.22)
    ax2.set_xlabel("X along measurement axis (mm)")
    ax2.set_ylabel("Z height above benchtop (mm)")
    ax2.set_title("B. Midplane Section (Y = 0): Pinned Rail Stop, Front Datum Wall & Integral Rear Pusher",
                  fontsize=9.8, weight="bold")

    # ------------------------------------------------------------------
    # Panel C: Monolithic Cruciform (+-Slot) 0°/90° & Pentagonal V-Tunnel
    # ------------------------------------------------------------------
    ax3 = fig.add_subplot(2, 2, 3)

    def draw_cruciform_tower(x_sh: float, is_bz: bool, title_m: str, col_m: str):
        # Tower block around cruciform slot: X in [-9.5, 0.0], Z in [41.0, 55.0]
        ax3.add_patch(Rectangle((x_sh - 9.5, 41.0), 9.5, 14.0, fc="#cfd4d9", ec="#2b3036", lw=1.0))
        # Cruciform (+) void in white
        ax3.add_patch(Rectangle((x_sh + g.CRUC_V_X[0], g.CRUC_V_Z[0]),
                                g.CRUC_V_X[1] - g.CRUC_V_X[0], g.CRUC_V_Z[1] - g.CRUC_V_Z[0],
                                fc="white", ec="#455a64", lw=0.8, zorder=2))
        ax3.add_patch(Rectangle((x_sh + g.CRUC_H_X[0], g.CRUC_H_Z[0]),
                                g.CRUC_H_X[1] - g.CRUC_H_X[0], g.CRUC_H_Z[1] - g.CRUC_H_Z[0],
                                fc="white", ec="#455a64", lw=0.8, zorder=2))
        # Re-fill interior intersection white without seam lines
        ax3.add_patch(Rectangle((x_sh + g.CRUC_V_X[0] + 0.04, g.CRUC_H_Z[0] - 0.04),
                                (g.CRUC_V_X[1] - g.CRUC_V_X[0]) - 0.08, (g.CRUC_H_Z[1] - g.CRUC_H_Z[0]) + 0.08,
                                fc="white", ec="none", zorder=3))
        ax3.add_patch(Circle((x_sh + g.X_PROBE, g.Z_AXIS), 5.50, fc="none", ec="0.50", ls="--", lw=0.8, zorder=4))

        if not is_bz:
            ax3.add_patch(Rectangle((x_sh + g.BX_DATUM_X - g.PROBE_BLADE_T, g.Z_AXIS - 1.9),
                                    g.PROBE_BLADE_T, 3.8, fc="#2e8b57", ec="k", lw=0.9, zorder=4))
            ax3.plot([x_sh + g.BX_DATUM_X] * 2, [g.Z_AXIS - 1.9, g.Z_AXIS + 1.9], color="#d32f2f", lw=2.3, zorder=5)
            ax3.plot(x_sh + g.X_HALL_NOM, g.Z_AXIS, "o", color="#ffeb3b", mec="k", ms=6.0, zorder=6)
        else:
            ax3.add_patch(Rectangle((x_sh + g.X_PROBE - 1.9, g.BZ_DATUM_Z - g.PROBE_BLADE_T),
                                    3.8, g.PROBE_BLADE_T, fc="#2e8b57", ec="k", lw=0.9, zorder=4))
            ax3.plot([x_sh + g.X_PROBE - 1.9, x_sh + g.X_PROBE + 1.9], [g.BZ_DATUM_Z] * 2, color="#d32f2f", lw=2.3, zorder=5)
            ax3.plot(x_sh + g.X_PROBE, g.Z_HALL_BZ, "o", color="#ffeb3b", mec="k", ms=6.0, zorder=6)
        ax3.text(x_sh - 4.7, 55.7, title_m, ha="center", va="bottom", fontsize=8.8, weight="bold", color=col_m)

    draw_cruciform_tower(0.0, False, "0° BX Arm\n(Normal Br)", "#0d47a1")
    draw_cruciform_tower(13.0, True, "90° BZ Arm\n(Tilt Check)", "#b25900")

    # Third mini-diagram on right: Pentagonal V-Tunnel with B1 clamp screw!
    x_vt = 31.5
    ax3.add_patch(Rectangle((x_vt - 11.0, 39.5), 15.0, 18.5, fc="#cfd4d9", ec="#2b3036", lw=1.0))
    z_apex = g.Z_AXIS - 5.5 * math.sqrt(2.0)
    pent = [
        (x_vt + g.X_PROBE - 5.75, g.TUNNEL_CEIL_Z),
        (x_vt + g.X_PROBE - 5.75, z_apex + 5.75),
        (x_vt + g.X_PROBE - 1.50, z_apex + 1.50),
        (x_vt + g.X_PROBE + 1.50, z_apex + 1.50),
        (x_vt + g.X_PROBE + 5.75, z_apex + 5.75),
        (x_vt + g.X_PROBE + 5.75, g.TUNNEL_CEIL_Z),
    ]
    ax3.add_patch(MPoly(pent, closed=True, fc="white", ec="#2b3036", lw=0.9, zorder=2))
    ax3.add_patch(Circle((x_vt + g.X_PROBE, g.Z_AXIS), 5.50, fc="#cfd8dc", ec="#37474f", lw=1.0, zorder=3))
    # B1 clamp screw from top
    ax3.add_patch(Rectangle((x_vt + g.X_PROBE - 1.5, 53.5), 3.0, 5.2, fc=NYLON, ec="k", lw=0.7, zorder=4))
    ax3.text(x_vt - 3.5, 58.6, "Pentagonal V-Tunnel\n(Ø11 Handle + nylon B1)", ha="center", va="bottom", fontsize=8.6, weight="bold", color="#263238")

    ax3.text(14.5, 38.6,
             "Zero nose cartridges or strap clamps: a single monolithic cruciform (+-slot) + pentagonal V-tunnel\n"
             "indexes both 0° BX and 90° BZ coaxially at (-3.50, 48.00) with >= 1.25 mm obtuse/90° walls.",
             ha="center", va="top", fontsize=8.0, bbox=dict(boxstyle="round,pad=0.3", fc="#fafafa", ec="0.75"))
    ax3.set_aspect("equal")
    ax3.set_xlim(-11.5, 37.5)
    ax3.set_ylim(34.5, 62.2)
    ax3.grid(alpha=0.22)
    ax3.set_xlabel("Shifted X-Z sections in br_base (mm)")
    ax3.set_ylabel("Z height (mm)")
    ax3.set_title("C. Monolithic Cruciform 0° / 90° Blade Guide & Pentagonal V-Tunnel in br_base",
                  fontsize=9.8, weight="bold")

    # ------------------------------------------------------------------
    # Panel D: Exact Cuboid Bx(S) Curves at Pinned Stops vs HGM09 Ranges
    # ------------------------------------------------------------------
    ax4 = fig.add_subplot(2, 2, 4)
    s_grid = np.linspace(0.0, 27.0, 220)
    ax4.axhspan(100.0, 320.0, color="#fce4ec", alpha=0.35, label="HGM09 Range 3: 1000 mT (100 µT res.)")
    ax4.axhspan(10.0, 100.0, color="#e8f5e9", alpha=0.55, label="HGM09 Range 2: 100 mT (10 µT res.)")
    ax4.axhspan(1.5, 10.0, color="#e3f2fd", alpha=0.45, label="HGM09 Range 1: 10 mT (1 µT res.)")

    palette = ["#d32f2f", "#1976d2", "#388e3c", "#7b1fa2", "#ef6c00", "#455a64"]
    stops = np.array((0.0,) + g.SPACERS_MM)
    for col, m in zip(palette, g.CATALOG_MAGNETS[:6]):
        b_curve = m.br_nom_t * 1e3 * fb.axial_geom_factor(s_grid + g.D0_NOM, m.tx, m.ly, m.hz)
        b_pts = m.br_nom_t * 1e3 * fb.axial_geom_factor(stops + g.D0_NOM, m.tx, m.ly, m.hz)
        short_lbl = f"{m.name.replace('_', ' ')} ({m.br_nom_t:.2f} T)"
        ax4.semilogy(s_grid, b_curve, color=col, lw=1.8, label=short_lbl)
        ax4.semilogy(stops, b_pts, "o", color=col, ms=5.0)

    for s_v in stops:
        ax4.axvline(s_v, color="0.5", ls=":", lw=0.8)
    ax4.annotate("Pinned stop S = 6 mm:\nALL NMR & ESR pieces\nin 100 mT / 10 µT range!",
                 xy=(6.0, 88.0), xytext=(9.2, 145.0), fontsize=8.3, weight="bold", color="#1b5e20",
                 arrowprops=dict(arrowstyle="->", color="#1b5e20", lw=1.2))

    ax4.set_xlim(-1.0, 27.0)
    ax4.set_ylim(2.0, 290.0)
    ax4.set_xticks(stops, [f"S={int(s)}\n(d={int(s+5)})" for s in stops], fontsize=8.5)
    ax4.set_xlabel("Pinned T-Rail Stop S and Nominal Stand-off d (mm)")
    ax4.set_ylabel("|Bx| at Hall Active Spot (mT, log scale)")
    ax4.grid(True, which="both", alpha=0.22)
    ax4.legend(fontsize=7.3, loc="upper right", framealpha=0.92)
    ax4.set_title("D. Exact Cuboid Field vs. Pinned Rail Stops & HGM09 DC Ranges",
                  fontsize=9.8, weight="bold")

    fig.tight_layout()
    out_path = RES / "br_harness_views.png"
    fig.savefig(out_path)
    plt.close(fig)
    print(f"wrote {out_path}")
    return out_path


if __name__ == "__main__":
    draw_views()
