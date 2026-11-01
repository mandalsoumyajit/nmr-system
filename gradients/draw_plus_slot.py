"""The rev-4 ring with the bore opened to a plus-shaped slot, and a notional laminated gradient stack in it.

    python gradients\\draw_plus_slot.py        writes results/gradient_plus_slot.png

The slot is targetfield.py's (every wall 0.9 mm from a pocket of magnet_holder/geometry_rev4.py); the
stack is notional (docs/Gradient_Set_3D.md): a wide board over the coil in the x-arms, window boards
beside the coil, narrow boards in the y-arms, Gz pin walls, and the shield on the outer copper.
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

XA, YA = tf.XA * 1e3, tf.YA * 1e3                 # x-arms: |x| <= XA for |y| <= YA (mm)
XB, YB = tf.XB * 1e3, tf.YB * 1e3                 # y-arms: |x| <= XB for |y| <= YB
COIL_X, COIL_Y, COIL_L = g3.COIL_W / 2, g3.COIL_H / 2, 10.29 / 2
WIN_X, WIN_Z = COIL_X + 0.10, COIL_L + 0.15
TUBE_R = g3.TUBE_OD / 2
Y_WIDE = (COIL_Y + 0.04, YA - 0.02)        # the wide board over the coil (in the x-arms)
Y_NARROW = (YA + 0.02, YB - 0.05)          # narrow boards (in the y-arms)
PIN_X = 4.22                               # Gz pin walls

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
# today's bore, for comparison
ax.add_patch(Circle((0, 0), g.BORE_R, fill=False, ec="tab:blue", ls="--", lw=1.0))
# the stack (z = 0 section): window boards beside the coil, the wide board over it, narrow boards above
for s in (1, -1):
    ax.add_patch(Rectangle((WIN_X, -COIL_Y - 0.04), XA - 0.1 - WIN_X, 2 * (COIL_Y + 0.04), fc="#b5d99c", ec="0.35", lw=0.6)
                 if s > 0 else Rectangle((-XA + 0.1, -COIL_Y - 0.04), XA - 0.1 - WIN_X, 2 * (COIL_Y + 0.04),
                                         fc="#b5d99c", ec="0.35", lw=0.6))
    y0, y1 = Y_WIDE
    ax.add_patch(Rectangle((-XA + 0.1, s * y0 if s > 0 else -y1), 2 * (XA - 0.1), y1 - y0, fc="#6fb36f", ec="0.25", lw=0.6))
    y0, y1 = Y_NARROW
    ax.add_patch(Rectangle((-XB + 0.05, y0 if s > 0 else -y1), 2 * (XB - 0.05), y1 - y0, fc="#b5d99c", ec="0.35", lw=0.6))
# shield: the stack's outer copper facing the aluminium (red)
ax.add_patch(Polygon(plus(XA - 0.12, YA - 0.08, XB - 0.08, YB - 0.1), closed=True, fill=False, ec="tab:red", lw=1.2, ls=(0, (4, 2))))
# coil and tube
ax.add_patch(Rectangle((-COIL_X, -COIL_Y), 2 * COIL_X, 2 * COIL_Y, fc="tab:orange", alpha=0.55, ec="tab:orange"))
ax.add_patch(Circle((0, 0), TUBE_R, fc="#cfe3f7", ec="tab:blue", lw=1.0))
# pin walls (Gz)
for s in (1, -1):
    ax.plot([s * PIN_X] * 2, [-YB + 0.2, YB - 0.2], color="tab:purple", lw=2.2, ls=(0, (1, 1.2)))
ax.annotate("", xy=(17.5, -13.0), xytext=(11.5, -13.0), arrowprops=dict(arrowstyle="-|>", color="tab:purple", lw=2))
ax.text(14.5, -12.4, "B0", color="tab:purple", ha="center", fontsize=9)
notes = [
    (-18.8, 18.0, "black: plus slot, 0.9 mm from every pocket"),
    (-18.8, 16.9, f"   x-arms |x| <= {XA:.2f}, |y| <= {YA:.2f};  y-arms |x| <= {XB:.2f}, |y| <= {YB:.2f} mm"),
    (-18.8, 15.8, "blue dashed: today's 11 mm bore"),
    (-18.8, -16.1, "dark green: wide board over the coil (Gy, Gx), 3.66-4.28 mm"),
    (-18.8, -17.2, "light green: window boards beside the coil; narrow boards 4.32-7.25 mm (Gx)"),
    (-18.8, -18.3, "purple: Gz pin walls x = +-4.22;  red dashed: shield layers"),
]
for x, y, t in notes:
    ax.text(x, y, t, fontsize=8)
ax.set_aspect("equal"); ax.set_xlim(-20.5, 20.5); ax.set_ylim(-20.5, 20.5); ax.grid(alpha=0.15)
ax.set_xlabel("x (mm), along B0"); ax.set_ylabel("y (mm)")
ax.set_title("section z = 0: rev-4 ring, plus slot, laminated gradient stack", fontsize=10)

# long section at x = 0 (y vs z), and plan of a window board (x vs z)
ax2 = fig.add_axes([0.56, 0.55, 0.42, 0.37])
Z0, Z1 = g.Z0, g.Z1
ax2.add_patch(Rectangle((Z0, -S), Z1 - Z0, 2 * S, fc="#d9dce1", ec="0.3"))
ax2.add_patch(Rectangle((Z0 - g.PLATE_T, -S + g.FOOT_LIFT), g.PLATE_T, 2 * S - g.FOOT_LIFT, fc="0.35", ec="0.2"))
ax2.add_patch(Rectangle((Z0 - g.PLATE_T - 0.01, -TUBE_R - 0.15), g.PLATE_T + 0.02, 2 * TUBE_R + 0.3, fc="white", ec="none"))
for y0, y1 in ((-S + g.FOOT_LIFT, -YB - 0.2), (YB + 0.2, S)):        # near plate: opened to the plus slot
    ax2.add_patch(Rectangle((Z1, y0), g.PLATE_T, y1 - y0, fc="0.35", ec="0.2"))
ax2.add_patch(Rectangle((Z0, -YB), Z1 - Z0, 2 * YB, fc="white", ec="k", lw=1.2))
ax2.add_patch(Rectangle((Z0 + 1.0, -YB + 0.05), Z1 - Z0 + 11, 2 * YB - 0.1, fc="#b5d99c", ec="0.35"))
ax2.add_patch(Rectangle((Z0 + 1.0, Y_WIDE[0]), Z1 - Z0 + 11, Y_WIDE[1] - Y_WIDE[0], fc="#6fb36f", ec="0.25"))
ax2.add_patch(Rectangle((Z0 + 1.0, -Y_WIDE[1]), Z1 - Z0 + 11, Y_WIDE[1] - Y_WIDE[0], fc="#6fb36f", ec="0.25"))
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
ax3.add_patch(Rectangle((Z0 + 1.0, -XA + 0.1), Z1 - Z0 + 11, 2 * (XA - 0.1), fc="#b5d99c", ec="0.35"))
ax3.add_patch(Rectangle((-WIN_Z, -WIN_X), 2 * WIN_Z, 2 * WIN_X, fc="white", ec="0.3"))
ax3.add_patch(Rectangle((Z0 + 1.0, -TUBE_R - 0.15), -Z0 - 1.0 - WIN_Z + 0.01, 2 * (TUBE_R + 0.15), fc="white", ec="0.3"))
ax3.add_patch(Rectangle((-COIL_L, -COIL_X), 2 * COIL_L, 2 * COIL_X, fc="tab:orange", alpha=0.55, ec="tab:orange"))
for s in (1, -1):
    ax3.plot([Z0 + 1.5, Z1 + 11], [s * PIN_X] * 2, color="tab:purple", lw=1.5, ls=(0, (1, 1.2)))
ax3.text(Z0 + 1.5, XA + 0.5, "window board, plan: coil window, tube slot from the far end; purple: pin-wall lines", fontsize=8)
ax3.set_xlim(Z0 - 6, Z1 + 14); ax3.set_ylim(-S - 1, S + 1); ax3.set_aspect("equal")
ax3.set_xlabel("z (mm)"); ax3.set_ylabel("x (mm)")
ax3.set_title("window board (|y| < 3.66 mm), seen from +y", fontsize=10)

out = NMR / "results" / "gradient_plus_slot.png"
fig.savefig(out)
print("wrote", out)
