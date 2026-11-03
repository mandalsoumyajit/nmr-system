"""The rev-4 ring with its plus-shaped slot, and the laminated gradient stack in it.

    python gradients\\draw_plus_slot.py        writes results/gradient_plus_slot.png

The slot is the holder's (magnet_holder/geometry_rev4.py, every wall 0.9 mm from a pocket); the stack is
model_gradient_stack.py's (docs/Gradient_Set_3D.md): window boards beside the coil, and two whole wide
boards over it in the x-arms (board 1, 4 layers, with the coil; boards 2x and 2y, 2 layers each), each
copper layer coloured by the gradient that owns it in allocation T4 (the one cut into traces); dotted,
the pin rows allocation T2 would add for Gz.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon, Rectangle, FancyBboxPatch

NMR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(NMR))
from magnet_holder import geometry as g3          # noqa: E402
from magnet_holder import geometry_rev4 as g      # noqa: E402
from gradients import targetfield as tf           # noqa: E402
from gradients import model_gradient_stack as st  # noqa: E402

XA, YA = tf.XA * 1e3, tf.YA * 1e3                 # x-arms: |x| <= XA for |y| <= YA (mm)
XB, YB = tf.XB * 1e3, tf.YB * 1e3                 # y-arms: |x| <= XB for |y| <= YB
COIL_X, COIL_Y, COIL_L = g3.COIL_W / 2, g3.COIL_H / 2, 10.29 / 2
WIN_X, WIN_Z = COIL_X + 0.10, COIL_L + 0.15
TUBE_R = g3.TUBE_OD / 2
BX_WIDE = XA - st.BOARD_IN * 1e3                  # the wide boards' half-width
BOARDS = [("board 1", COIL_Y + 0.04, 4.26), ("board 2x", 4.28, 4.49), ("board 2y", 4.65, 4.85)]
COLOUR = {"z": "tab:purple", "x": "tab:green", "y": "tab:blue"}
OWNER = {n: g for g, ns in st.ALLOCATIONS["T4"].items() for n in ns}
LAYERS = [(y, COLOUR[OWNER[f"{y:.2f}"]] if f"{y:.2f}" in OWNER else "0.6") for y in st.LAYERS]
ROWS_X, Y_WIN, X_CU = [x * 1e3 for x in st.ROWS_X], st.Y_WIN * 1e3, st.X_WIDE * 1e3

def plus(xa=XA, ya=YA, xb=XB, yb=YB):
    return [(xa, -ya), (xa, ya), (xb, ya), (xb, yb), (-xb, yb), (-xb, ya), (-xa, ya), (-xa, -ya), (-xb, -ya),
            (-xb, -yb), (xb, -yb), (xb, -ya)]

fig = plt.figure(figsize=(16, 8.6), dpi=130)
ax = fig.add_axes([0.04, 0.08, 0.47, 0.84])
S = g.S
ax.add_patch(FancyBboxPatch((-S + g.BODY_FILLET, -S + g.BODY_FILLET), 2 * (S - g.BODY_FILLET), 2 * (S - g.BODY_FILLET),
                            boxstyle=f"round,pad={g.BODY_FILLET}", fc="#d9dce1", ec="0.3", lw=1.0))
for k in range(8):
    ax.add_patch(Polygon(g.pocket(k), closed=True, fc="white", ec="0.3", lw=0.8))
    if k % 2:
        x, y, r = g.relief(k)
        ax.add_patch(Circle((x, y), r, fc="white", ec="0.3", lw=0.8))
for b in g.bars():
    ax.add_patch(Rectangle((b.cx - b.w / 2, b.cy - b.w / 2), b.w, b.w, fc="0.55", ec="0.25", lw=0.6))
    ax.annotate("", xy=(b.cx + 2.0 * b.mx, b.cy + 2.0 * b.my), xytext=(b.cx - 2.0 * b.mx, b.cy - 2.0 * b.my),
                arrowprops=dict(arrowstyle="-|>", color="tab:red", lw=1.3))
ax.add_patch(Polygon(plus(), closed=True, fc="white", ec="k", lw=1.4))
# slit: from the slot's +x arm end to the +x pocket, and on to the outside
ax.add_patch(Rectangle((XA, -g.SLIT_W / 2), g.FLOOR_R - XA, g.SLIT_W, fc="white", ec="none"))
ax.add_patch(Rectangle((g.FLOOR_R + 2 * g.POCKET_H + g.DEPTH_EXTRA, -g.SLIT_W / 2), 6, g.SLIT_W, fc="white", ec="none"))
# rev 3's bore, for comparison
ax.add_patch(Circle((0, 0), g3.BORE_R, fill=False, ec="tab:blue", ls="--", lw=1.0, zorder=5))
# the stack (z = 0 section): window boards beside the coil, the wide boards over it, and each wide
# board's copper layers coloured by the gradient that owns them (allocation T1)
for s in (1, -1):
    ax.add_patch(Rectangle((s * WIN_X if s > 0 else -BX_WIDE, -COIL_Y - 0.04), BX_WIDE - WIN_X, 2 * (COIL_Y + 0.04),
                           fc="#e3e3e3", ec="0.35", lw=0.6))
    for name, y0, y1 in BOARDS:
        ax.add_patch(Rectangle((-BX_WIDE, y0 if s > 0 else -y1), 2 * BX_WIDE, y1 - y0, fc="#f2ead0", ec="0.25", lw=0.6))
    for y, col in LAYERS:
        ax.plot([-X_CU, X_CU], [s * y] * 2, color=col, lw=1.4)
# coil and tube
ax.add_patch(Rectangle((-COIL_X, -COIL_Y), 2 * COIL_X, 2 * COIL_Y, fc="tab:orange", alpha=0.55, ec="tab:orange"))
ax.add_patch(Circle((0, 0), TUBE_R, fc="#cfe3f7", ec="tab:blue", lw=1.0))
# pin rows for Gz (allocation T2 only), in the window boards
for s in (1, -1):
    for x in ROWS_X:
        ax.plot([s * x] * 2, [-Y_WIN, Y_WIN], color="tab:purple", lw=1.4, ls=(0, (1, 1.2)))
ax.annotate("", xy=(17.5, -13.0), xytext=(11.5, -13.0), arrowprops=dict(arrowstyle="-|>", color="tab:purple", lw=2))
ax.text(14.5, -12.4, "B0", color="tab:purple", ha="center", fontsize=9)
notes = [
    (-21.8, 21.6, "black: plus slot, 0.9 mm from every pocket"),
    (-21.8, 20.5, f"   x-arms |x| <= {XA:.2f}, |y| <= {YA:.2f};  y-arms |x| <= {XB:.2f}, |y| <= {YB:.2f} mm"),
    (-21.8, 19.4, "blue dashed: rev 3's 11 mm bore"),
    (-21.8, -18.6, "boards 1, 2x, 2y (cream), copper by owner (T4): purple Gz 3.88, 4.08;"),
    (-21.8, -19.7, "   grey 4.26 (leads); green Gx 4.29, 4.48; blue Gy 4.66, 4.85 mm"),
    (-21.8, -20.8, "purple dotted: pin rows for Gz in T2 only, x = +-" + ", ".join(f"{x:.1f}" for x in ROWS_X)),
    (-21.8, -21.9, "   (|y| <= 3.6); the y-arms carry no gradient"),
]
for x, y, t in notes:
    ax.text(x, y, t, fontsize=8)
ax.set_aspect("equal"); ax.set_xlim(-23.5, 23.5); ax.set_ylim(-23.5, 23.5); ax.grid(alpha=0.15)
ax.set_xlabel("x (mm), along B0"); ax.set_ylabel("y (mm)")
ax.set_title("section z = 0: rev-4 ring (16.5 MHz), plus slot, laminated gradient stack", fontsize=10)

# long section at x = 0 (y vs z), and plan of a window board (x vs z)
ax2 = fig.add_axes([0.56, 0.55, 0.42, 0.37])
Z0, Z1 = g.Z0, g.Z1
ax2.add_patch(Rectangle((Z0, -S), Z1 - Z0, 2 * S, fc="#d9dce1", ec="0.3"))
ax2.add_patch(Rectangle((Z0 - g.PLATE_T, -S + g.FOOT_LIFT), g.PLATE_T, 2 * S - g.FOOT_LIFT, fc="0.35", ec="0.2"))
ax2.add_patch(Rectangle((Z0 - g.PLATE_T - 0.01, -TUBE_R - 0.15), g.PLATE_T + 0.02, 2 * TUBE_R + 0.3, fc="white", ec="none"))
for y0, y1 in ((-S + g.FOOT_LIFT, -YB - 0.2), (YB + 0.2, S)):        # near plate: opened to the plus slot
    ax2.add_patch(Rectangle((Z1, y0), g.PLATE_T, y1 - y0, fc="0.35", ec="0.2"))
ax2.add_patch(Rectangle((Z0, -YB), Z1 - Z0, 2 * YB, fc="white", ec="k", lw=1.2))
ax2.add_patch(Rectangle((Z0 + 1.0, -COIL_Y - 0.04), Z1 - Z0 + 11, 2 * (COIL_Y + 0.04), fc="#e3e3e3", ec="0.35"))
for name, y0, y1 in BOARDS:
    for s in (1, -1):
        ax2.add_patch(Rectangle((Z0 + 1.0, y0 if s > 0 else -y1), Z1 - Z0 + 11, y1 - y0, fc="#f2ead0", ec="0.25"))
for y, col in LAYERS:
    for s in (1, -1):
        ax2.plot([Z0 + 1.0, Z1 + 12.0], [s * y] * 2, color=col, lw=0.9)
ax2.add_patch(Rectangle((-WIN_Z, -COIL_Y - 0.04), 2 * WIN_Z, 2 * (COIL_Y + 0.04), fc="white", ec="0.35"))
ax2.add_patch(Rectangle((-COIL_L, -COIL_Y), 2 * COIL_L, 2 * COIL_Y, fc="tab:orange", alpha=0.55, ec="tab:orange"))
ax2.add_patch(Rectangle((Z0 - g.PLATE_T - 3, -TUBE_R), 3 + g.PLATE_T + (0 - (Z0 - 0)) + 3.0, 2 * TUBE_R, fc="#cfe3f7",
                        ec="tab:blue", alpha=0.9))
ax2.add_patch(Rectangle((-2.5, -2.1), 5.0, 4.2, fill=False, ec="tab:blue", ls=":"))
ax2.text(Z0 + 1.5, S + 2.0, "stack runs the slot's length and out through the near plate (+z); far plate: tube hole", fontsize=8)
ax2.text(-5, -COIL_Y - 1.2, "coil window", fontsize=8, ha="center")
ax2.text(-19, -TUBE_R - 1.0, "tube slot", fontsize=8)
ax2.set_xlim(Z0 - 6, Z1 + 14); ax2.set_ylim(-S - 1, S + 4); ax2.set_aspect("equal")
ax2.set_xlabel("z (mm), +z toward the probe base"); ax2.set_ylabel("y (mm)")
ax2.set_title("long section x = 0", fontsize=10)

ax3 = fig.add_axes([0.56, 0.08, 0.42, 0.37])
ax3.add_patch(Rectangle((Z0 + 1.0, -BX_WIDE), Z1 - Z0 + 11, 2 * BX_WIDE, fc="#e3e3e3", ec="0.35"))
ax3.add_patch(Rectangle((-WIN_Z, -WIN_X), 2 * WIN_Z, 2 * WIN_X, fc="white", ec="0.3"))
ax3.add_patch(Rectangle((Z0 + 1.0, -TUBE_R - 0.15), -Z0 - 1.0 - WIN_Z + 0.01, 2 * (TUBE_R + 0.15), fc="white", ec="0.3"))
ax3.add_patch(Rectangle((-COIL_L, -COIL_X), 2 * COIL_L, 2 * COIL_X, fc="tab:orange", alpha=0.55, ec="tab:orange"))
for s in (1, -1):
    for x in ROWS_X:
        ax3.plot([Z0 + 1.5, Z1 + 11], [s * x] * 2, color="tab:purple", lw=1.5, ls=(0, (1, 1.2)))
ax3.text(Z0 + 1.5, XA + 0.5, "window board, plan: coil window, tube slot from the far end; purple: pin rows (T2)", fontsize=8)
ax3.set_xlim(Z0 - 6, Z1 + 14); ax3.set_ylim(-S - 1, S + 1); ax3.set_aspect("equal")
ax3.set_xlabel("z (mm)"); ax3.set_ylabel("x (mm)")
ax3.set_title("window board (|y| < 3.66 mm), seen from +y", fontsize=10)

out = NMR / "results" / "gradient_plus_slot.png"
fig.savefig(out)
print("wrote", out)
