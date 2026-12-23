"""Sketch, kept for reference: the nmr_v2 probe main board against the AFE, as first laid out and as
then proposed (and adopted: probe_v2_boards.py puts the interface on the rear edge).

Plan views in the base frame of base/geometry.py (X along the line AD3 -> AFE -> probe -> magnet,
Y = -AFE y, so the AFE spans Y = 0 .. -H), plus a detail of the proposed probe rear in the probe's
own frame and a side elevation of the gap.  Board files are read, not copied: the v1 AFE as
committed, and the v2 probe main board as it was at FIRST_LAYOUT (connectors on both long edges).
The proposed connector sites, and the AFE v2 floor plan (a placeholder that sizes the board from
three of v1's gradient strips), are this sketch's numbers.

    python probe_v2_interface_sketch.py      -> results/probe_v2_interface.png
"""

from __future__ import annotations

import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "probe_v2_interface.png"
sys.path.insert(0, str(ROOT))
from base import geometry as bg  # noqa: E402
from magnet_holder import geometry_rev4 as h4  # noqa: E402

FIRST_LAYOUT = "1276776"                               # the main board before its interface moved to the rear
PROBE_PCB = Path(tempfile.mkdtemp()) / "NMR_v2_Probe_Main.kicad_pcb"
PROBE_PCB.write_bytes(subprocess.run(["git", "show", f"{FIRST_LAYOUT}:kicad/NMR_v2_Probe_Main/NMR_v2_Probe_Main.kicad_pcb"],
                                     cwd=ROOT, check=True, capture_output=True).stdout)
AFE = bg.AFE
PROBE = bg.read_parts(PROBE_PCB)
AFE_W, AFE_H = bg.AFE_W, bg.AFE_H                      # v1: 134 x 92
GAP = bg.GAP                                           # 15 mm, as v1
X_END = 122.0                                          # probe main board rear (probe_v2_boards.X_END)
Y_BORE = bg.Y_BORE                                     # as v1 (-39.1)
X_C = AFE_W + GAP + X_END                              # coil centre in the base frame

# --- colours by group
C_RF, C_CTRL, C_GRAD, C_TH = "#1f6fb4", "#6a3d9a", "#c0392b", "#d68910"


def outline(pcb: Path) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    text = pcb.read_text(encoding="utf-8")
    segs = []
    for b in bg._blocks(text, "gr_"):
        if '"Edge.Cuts"' not in b:
            continue
        pts = [(float(m.group(1)) - 100, float(m.group(2)) - 100)
               for m in re.finditer(r"\((?:start|end)\s+(-?[\d.]+)\s+(-?[\d.]+)\)", b)]
        if len(pts) >= 2:
            segs.append((pts[0], pts[-1]))
    return segs


def to_base(x: float, y: float) -> tuple[float, float]:
    """Probe frame (coil at 0, +X toward its rear) -> base, the probe's rear facing the AFE."""
    return X_C - x, Y_BORE + y


def afe_base(x: float, y: float) -> tuple[float, float]:
    return x, -y


def rect(ax, cx, cy, w, h, color, label=None, fs=6.5, alpha=0.35, lw=1.0, ls="-", tx=None):
    ax.add_patch(Rectangle((cx - w / 2, cy - h / 2), w, h, fc=color, ec=color, alpha=alpha, lw=lw, ls=ls))
    ax.add_patch(Rectangle((cx - w / 2, cy - h / 2), w, h, fc="none", ec=color, lw=lw, ls=ls))
    if label:
        ax.text(*(tx or (cx, cy)), label, ha="center", va="center", fontsize=fs, color="k")


def holder_plan(ax, xc, yc):
    """The rev 4 holder in plan: body, end plates, base lugs (holder z = probe X)."""
    S, zb, zp = h4.S, h4.BODY_L / 2, h4.BODY_L / 2 + h4.PLATE_T
    ax.add_patch(Rectangle((xc - zb, yc - S), 2 * zb, 2 * S, fc="#bdc3c7", ec="#555", lw=1.0, alpha=0.6))
    for s in (-1, 1):
        ax.add_patch(Rectangle((xc + s * zb - (h4.PLATE_T if s < 0 else 0), yc - S), h4.PLATE_T, 2 * S,
                               fc="#95a5a6", ec="#555", lw=0.8))
    z0, z1 = h4.foot_span()
    for sz in (-1, 1):
        for sx in (-1, 1):
            x0 = xc + sz * (z0 + z1) / 2 - (z1 - z0) / 2
            y0 = yc + sx * (S + h4.FOOT_GAP + h4.FOOT_W / 2) - h4.FOOT_W / 2
            ax.add_patch(Rectangle((x0, y0), z1 - z0, h4.FOOT_W, fc="#95a5a6", ec="#555", lw=0.6))
    # heater films on the holder's x faces (board Y = -x): 50 mm along the bore
    for s in (-1, 1):
        ax.add_patch(Rectangle((xc - 25, yc + s * (S + 0.4) - 0.6), 50, 1.2, fc=C_TH, ec=C_TH))
    ax.text(xc, yc, "rev 4 magnet\n(Al holder)", ha="center", va="center", fontsize=7)


def probe_now(ax):
    for (a, b) in outline(PROBE_PCB):
        pa, pb = to_base(*a), to_base(*b)
        ax.plot([pa[0], pb[0]], [pa[1], pb[1]], color="k", lw=1.0)


def cable(ax, p, q, color, lw=1.6, ls="-", label=None, off=(0, 0)):
    ax.plot([p[0], q[0]], [p[1], q[1]], color=color, lw=lw, ls=ls, solid_capstyle="round")
    if label:
        ax.text((p[0] + q[0]) / 2 + off[0], (p[1] + q[1]) / 2 + off[1], label, fontsize=6, color=color,
                ha="center", va="bottom")


def span(p, q):
    return math.hypot(q[0] - p[0], q[1] - p[1])


def coax_loop(sp):
    """v1's estimate (base/geometry.cable_report): up 12 mm out of each plug, an arch, the height step."""
    return 2 * 12.0 + math.pi * sp / 2 + 9.0


# ============================================================================ (a) now
def panel_now(ax):
    ax.set_title("nmr_v2 probe <-> AFE, to scale (mm).   (a) Before: v1 AFE and the v2 probe main board as first laid out",
                 fontsize=9, loc="left")
    ax.add_patch(Rectangle((0, -AFE_H), AFE_W, AFE_H, fc="#eafaf1", ec="k", lw=1.2))
    ax.text(60, -80, "AFE v1  134 x 92\n(one gradient channel)", fontsize=8, ha="center")
    probe_now(ax)
    holder_plan(ax, X_C, Y_BORE)
    pairs = [("J_TX_P", "J_TX_P", C_RF, "TX+"), ("J_TX_N", "J_TX_N", C_RF, "TX-"), ("J_RX_IN", "J_RX", C_RF, "RX"),
             ("J_PROBE_CTRL", "J_AFE_CTRL", C_CTRL, "ctrl"), ("J_GRAD_OUT", "J_GZ_IN", C_GRAD, "Gz")]
    rows = []
    for a, p, c, lab in pairs:
        pa = afe_base(*bg.pad_centre(AFE, a))
        pp = to_base(*bg.pad_centre(PROBE, p))
        cable(ax, pa, pp, c)
        rect(ax, *pa, 6, 6, c)
        rect(ax, *pp, 6, 6, c, lab, fs=6)
        rows.append((lab, span(pa, pp)))
    # the channels v1's AFE has no source for: to its right edge, below the gradient terminal
    for k, (p, c, lab) in enumerate((("J_GX_IN", C_GRAD, "Gx"), ("J_GY_IN", C_GRAD, "Gy"),
                                     ("J_HTR_IN", C_TH, "htr"), ("J_NTC_OUT", C_TH, "ntc"))):
        pp = to_base(*bg.pad_centre(PROBE, p))
        pa = (AFE_W, -82.0 + 3 * k)
        cable(ax, pa, pp, c, ls=(0, (3, 2)), lw=1.2)
        rect(ax, *pp, 6, 6, c, lab, fs=6)
        rows.append((lab, span(pa, pp)))
    for r in ("J_HTR_A", "J_HTR_B", "J_NTC"):
        rect(ax, *to_base(*bg.pad_centre(PROBE, r)), 3, 3, C_TH)
    txt = "plan span AFE -> probe (mm)\n" + "\n".join(f"  {l:5s} {s:5.0f}" for l, s in rows)
    txt += "\n\ncoax loops (v1's estimate):\n" + "\n".join(
        f"  {l:5s} {coax_loop(s):5.0f}" for l, s in rows[:3])
    ax.text(2, 18, txt, fontsize=6.5, family="monospace", va="top")
    ax.annotate("connectors 13-59 mm in from the rear,\non BOTH long edges, terminals facing\nsideways: the cables "
                "turn and run\nalong the probe", xy=to_base(80, -19), xytext=(170, -95), fontsize=7,
                arrowprops=dict(arrowstyle="->", lw=0.7))
    return rows


# ============================================================================ proposed geometry
# probe frame: connector centres and courtyard sizes (along X, along Y), connectors vertical
SMA_X = X_END - 4.6
PROP = {
    # RX outermost, as laid out: its F.Cu-only line then crosses neither TX line (probe_v2_boards.Y_SMA)
    "J_RX": (SMA_X, 13.5, 8.34, 8.34, C_RF, "RX"),
    "J_TX_P": (SMA_X, 5.0, 8.34, 8.34, C_RF, "TX+"),
    "J_TX_N": (SMA_X, -3.5, 8.34, 8.34, C_RF, "TX-"),
    "J_AFE_CTRL": (X_END - 6.0, -17.4, 10.9, 18.8, C_CTRL, "ctrl\nIDC 2x4"),           # long axis across the bore
    "J_GRAD": (X_END - 0.7 - 10.1, -33.4, 20.2, 9.8, C_GRAD, "Micro-Fit 2x5\nGz Gx Gy htr ntc"),  # along it
}
Y_REAR_MIN = -38.9           # the -Y edge, widened at the rear for J_GRAD (now -25.0)
X_WIDEN = 80.0               # where the -Y edge starts its 45 deg flare out to Y_REAR_MIN
RF_GRAD_SPLIT = -27.6        # the RF / gradient boundary at the rear (was -3.4 .. -4.6 along the RF block)
STANDOFFS = {"H1": (61.0, 14.8), "H2": (106.0, 14.8), "H3": (53.0, -21.5), "H4": (97.0, -35.2), "H5": (105.5, -23.5)}
BEADS = (57.0, 105.0, -16.0, -3.5)   # x0, x1, y0, y1: 16 RF chokes on the back, all past 45 mm from the coil


def prop_outline() -> list[tuple[float, float]]:
    """main_outline() of probe_v2_boards.py with the -Y edge widened at the rear."""
    X_TIP, HALF, X_FLARE, Y_RF, Y_GR = -24.5, 8.70, 29.0, 18.0, -25.0
    return [(X_TIP, -HALF), (X_FLARE, -HALF), (X_FLARE + (-Y_GR - HALF), Y_GR), (X_WIDEN, Y_GR),
            (X_WIDEN + (Y_GR - Y_REAR_MIN), Y_REAR_MIN), (X_END, Y_REAR_MIN), (X_END, Y_RF),
            (X_FLARE + (Y_RF - HALF), Y_RF), (X_FLARE, HALF), (X_TIP, HALF)]


# AFE v2: v1's floor plan with two more gradient strips below v1's (each ~94 x 32 mm in v1:
# EPC2152 bridges, Murata ballast inductor, sense resistor, bang-bang logic) and a thermostat block
AFE2_H = 156.0
AFE2_ZONES = [  # x0, y0 (AFE y, down), w, h, label, colour
    (0, 0, 40, 100, "AD3 socket\n+ analog i/f\n(as v1)", "#d5dbdb"),
    (40, 0, 94, 20, "RF TX (THS3092 BTL)", C_RF),
    (40, 20, 94, 40, "RF RX, LDOs, iso SPI (as v1)", C_RF),
    (40, 60, 94, 32, "Gz driver (v1's strip)", C_GRAD),
    (40, 92, 94, 32, "Gx driver (new)", C_GRAD),
    (40, 124, 94, 32, "Gy driver (new)", C_GRAD),
    (0, 100, 40, 56, "thermostat:\nheater FET,\nNTC ADC (SPI),\nfan header", C_TH),
]


def afe_site(ref: str) -> tuple[float, float]:
    """The AFE v2 connector facing a probe connector: same base Y, 4.6 mm in from its right edge
    (the IDC and the Micro-Fit by their courtyards, as on the probe)."""
    x, y, wx, wy, *_ = PROP[ref]
    yb = to_base(x, y)[1]
    return AFE_W - (X_END - x), yb


# ============================================================================ (b) proposed plan
def panel_prop(ax):
    ax.set_title("(b) Proposed: one interface window on the probe's REAR edge, mirrored on the AFE's right edge",
                 fontsize=9, loc="left")
    ax.add_patch(Rectangle((0, -AFE2_H), AFE_W, AFE2_H, fc="#eafaf1", ec="k", lw=1.2))
    for x0, y0, w, hh, lab, c in AFE2_ZONES:
        ax.add_patch(Rectangle((x0 + 1, -(y0 + hh) + 1), w - 2, hh - 2, fc=c, ec=c, alpha=0.10, lw=0.8))
        ax.text(x0 + w / 2 - (12 if c != "#d5dbdb" and x0 == 40 else 0), -(y0 + hh / 2), lab, fontsize=6.5,
                ha="center", va="center")
    ax.text(67, -AFE2_H + 3, "AFE v2  134 x ~156 (ASSUMED: three v1 gradient strips)", fontsize=7, ha="center")
    pts = [to_base(*p) for p in prop_outline()]
    ax.add_patch(Polygon(pts, closed=True, fc="#fdfefe", ec="k", lw=1.2))
    holder_plan(ax, X_C, Y_BORE)
    rows = []
    for ref, (x, y, wx, wy, c, lab) in PROP.items():
        pp = to_base(x, y)
        pa = afe_site(ref)
        cable(ax, pa, pp, c, lw=2.0)
        rect(ax, *pp, wx, wy, c, None)
        rect(ax, *pa, wx, wy, c, None)
        rows.append((lab.split("\n")[0], span(pa, pp)))
    # bus on the AFE from each driver strip to the window
    for y0 in (76, 108, 140):
        ax.annotate("", xy=afe_site("J_GRAD"), xytext=(120, -y0), arrowprops=dict(arrowstyle="->", color=C_GRAD,
                                                                                  lw=0.8, ls="--"))
    ax.annotate("", xy=afe_site("J_GRAD"), xytext=(30, -128), arrowprops=dict(arrowstyle="->", color=C_TH, lw=0.8,
                                                                               ls="--"))
    # heater films and NTC: short wires from the flare to the holder (unchanged)
    for r in ("J_HTR_A", "J_HTR_B", "J_NTC"):
        rect(ax, *to_base(*bg.pad_centre(PROBE, r)), 3, 3, C_TH)
    S = h4.S
    ax.plot(*zip(to_base(*bg.pad_centre(PROBE, "J_HTR_A")), (X_C - 10, Y_BORE - S - 0.5)), color=C_TH, lw=0.8)
    ax.plot(*zip(to_base(*bg.pad_centre(PROBE, "J_HTR_B")), (X_C - 10, Y_BORE + S + 0.5)), color=C_TH, lw=0.8,
            ls=(0, (2, 1)))
    # fan, off the magnet frame, on the thermostat's side
    fy = Y_BORE - S - 40
    rect(ax, X_C, fy - 7.5, 50, 15, "#7f8c8d", "fan 50 mm, off the frame\n(distance from the f0 on/off test)",
         fs=6, alpha=0.2)
    ax.annotate("", xy=(X_C, Y_BORE - S - 2), xytext=(X_C, fy), arrowprops=dict(arrowstyle="->", lw=1.0))
    ax.plot([X_C - 25, 150, AFE_W], [fy - 7.5, fy - 7.5, -AFE2_H + 8], color="#7f8c8d", lw=0.8, ls=(0, (2, 2)))
    ax.text(185, fy - 6, "fan lead to the AFE", fontsize=6, color="#555")
    txt = "plan span AFE -> probe (mm)\n" + "\n".join(f"  {l:13s} {s:4.0f}" for l, s in rows)
    txt += "\ncoax loops: " + ", ".join(f"{coax_loop(s):.0f}" for _, s in rows[:3]) + " mm"
    txt += "\n(one 100 mm SMA-SMA jumper\n for all three)"
    ax.text(152, -119, txt, fontsize=6.5, family="monospace", va="top")
    return rows


# ============================================================================ (c) detail: probe rear
def panel_detail(ax):
    ax.set_title("(c) Proposed probe rear (probe frame, top view; +X toward the AFE)", fontsize=9, loc="left")
    ax.add_patch(Polygon(prop_outline(), closed=True, fc="#fdfefe", ec="k", lw=1.2))
    # current outline, for comparison
    cur = [(29.0 + 16.3, -25.0), (X_END, -25.0)]
    ax.plot(*zip(*cur), color="#999", lw=0.8, ls="--")
    ax.text(46, -27.0, "edge now (-25.0)", fontsize=6, color="#777")
    # the stack's footprint and the RF block (unchanged)
    rect(ax, 43.8, 0, 29.6, 12.0, "#95a5a6", "aux board + stack\nheaders (to X 58.6)", fs=6, alpha=0.15)
    rect(ax, 85.3, 7.4, 48.2, 20.0, C_RF, "v1 RF block, moved back by DX\n(match, T/R switch, balun, U1)",
         fs=6, alpha=0.08)
    ax.plot([X_WIDEN - 20, X_END], [RF_GRAD_SPLIT, RF_GRAD_SPLIT], color="#555", lw=0.6, ls=":")
    ax.plot([58.6, 61.2, 61.2], [-3.4, -3.4, -3.4], color="#555", lw=0.6, ls=":")
    ax.text(X_END + 1.0, RF_GRAD_SPLIT, "RF | grad\nsplit", fontsize=6, color="#555", va="center")
    for ref, (x, y, wx, wy, c, lab) in PROP.items():
        rect(ax, x, y, wx, wy, c, None if wx < 9 else lab, fs=6)
    x0, x1, y0, y1 = BEADS
    rect(ax, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, C_GRAD, "16 RF chokes (FB)\n12 gradient + 4 thermostat",
         fs=6, alpha=0.12, ls="--")
    for r in ("J_HTR_A", "J_HTR_B", "J_NTC"):
        x, y = bg.pad_centre(PROBE, r)
        rect(ax, x, y, 3.6, 3.6, C_TH)
    ax.text(43.7, -18.5, "films, NTC\n(unchanged)", fontsize=6, ha="center", color=C_TH)
    for h, (x, y) in STANDOFFS.items():
        ax.add_patch(Circle((x, y), 2.2, fc="none", ec="k", lw=0.8))
        ax.text(x, y, h, fontsize=5.5, ha="center", va="center")
    ax.annotate("", xy=(X_END + 14, -11), xytext=(X_END + 2, -11), arrowprops=dict(arrowstyle="->", lw=1.2))
    ax.text(X_END + 3, -9.5, "to the AFE", fontsize=6.5)
    for ref in ("J_TX_P", "J_TX_N", "J_RX"):
        ax.text(X_END + 1.0, PROP[ref][1], PROP[ref][5], fontsize=6, va="center")
    ax.text(30, 23, "window: Y +18 .. -38.9 (56.9 mm); the -Y edge widens only aft of X 80;\n"
                    "standoffs H2, H5 flank the IDC and SMAs (mating forces on a 0.6 mm board)",
            fontsize=6.5, va="bottom")
    ax.set_xlim(25, 140)
    ax.set_ylim(-45, 30)


# ============================================================================ (d) side elevation
def panel_side(ax):
    ax.set_title("(d) Side view of the proposed gap (base frame, Z up; all interface connectors vertical)",
                 fontsize=9, loc="left")
    ax.axhline(0, color="k", lw=1.0)
    ax.text(102, -3.5, "base plate top", fontsize=6)
    z_afe = bg.AFE_STANDOFF_H
    ax.add_patch(Rectangle((90, z_afe), AFE_W - 90, bg.AFE_T, fc="#27ae60", ec="k", lw=0.6))
    ax.plot([AFE_W - 4, AFE_W - 4], [0, z_afe], color="#777", lw=2)
    ax.text(96, z_afe + 3, "AFE, 1.6 mm on 8 mm (set by the BNC adapter)", fontsize=6)
    z_pr = h4.STANDOFF_H
    x_rear = AFE_W + GAP
    ax.add_patch(Rectangle((x_rear, z_pr), X_END + 24.5, 0.6, fc="#27ae60", ec="k", lw=0.6))
    for x in (x_rear + 4, x_rear + 16):
        ax.plot([x, x], [0, z_pr], color="#777", lw=2)
    ax.text(x_rear + 20, z_pr - 4, "probe main, 0.6 mm on 18 mm (sets the bore axis, 22.48)", fontsize=6)
    S = h4.S
    ax.add_patch(Rectangle((X_C - 28.5, 0), 57, 2 * S, fc="#bdc3c7", ec="#555", lw=0.8, alpha=0.6))
    ax.add_patch(Rectangle((X_C - 58.6, z_pr + 7.6), 58.6 + 24.5, 0.6, fc="#27ae60", ec="k", lw=0.6))
    ax.text(X_C - 56, z_pr + 10, "aux (to X 58.6)", fontsize=6)
    ax.axhline(h4.AXIS_HEIGHT, xmin=0.62, color="#999", lw=0.6, ls="-.")
    # connector bodies and cable arches (heights approximate)
    for x_a, x_p, hh, c, lab in ((AFE_W - 4.6, x_rear + 4.6, 11.0, C_RF, "SMA + RG316"),
                                 (AFE_W - 6.1, x_rear + 6.1, 9.0, C_CTRL, "IDC ribbon"),
                                 (AFE_W - 10.8, x_rear + 10.8, 9.9, C_GRAD, "Micro-Fit, 5 twisted pairs")):
        za, zp = z_afe + bg.AFE_T, z_pr + 0.6
        ax.add_patch(Rectangle((x_a - 2.5, za), 5, hh, fc=c, alpha=0.4, ec=c))
        ax.add_patch(Rectangle((x_p - 2.5, zp), 5, hh, fc=c, alpha=0.4, ec=c))
        t = [i / 40 for i in range(41)]
        top = max(za, zp) + hh + 10 + (5 if c == C_RF else 0) + (10 if c == C_GRAD else 0)
        xs = [x_a + (x_p - x_a) * s for s in t]
        zs = [(1 - s) ** 2 * (za + hh) + 2 * s * (1 - s) * top * 1.15 + s ** 2 * (zp + hh) for s in t]
        ax.plot(xs, zs, color=c, lw=1.6)
    for k, (c, lab) in enumerate(((C_RF, "TX+, TX-, RX: vertical SMA, RG316 loop"), (C_CTRL, "ctrl: IDC 2x4 ribbon"),
                                  (C_GRAD, "Micro-Fit 2x5: Gz, Gx, Gy, heater, NTC as 5 twisted pairs"))):
        ax.text(175, 55 - 5 * k, lab, fontsize=6.5, color=c)
    ax.annotate("", xy=(AFE_W, -6), xytext=(x_rear, -6), arrowprops=dict(arrowstyle="<->", lw=0.7))
    ax.text(AFE_W + GAP / 2, -9.5, f"{GAP:.0f} mm", fontsize=6, ha="center")
    ax.set_xlim(90, X_C + 35)
    ax.set_ylim(-12, 62)
    ax.set_aspect("equal")


def main() -> None:
    fig = plt.figure(figsize=(16.5, 14.5))
    g = fig.add_gridspec(3, 2, height_ratios=[1.0, 1.25, 0.8], hspace=0.22, wspace=0.08)
    a = fig.add_subplot(g[0, :])
    b = fig.add_subplot(g[1, :])
    c = fig.add_subplot(g[2, 0])
    d = fig.add_subplot(g[2, 1])
    now = panel_now(a)
    prop = panel_prop(b)
    panel_detail(c)
    panel_side(d)
    for ax, y0 in ((a, -100), (b, -AFE2_H - 12)):
        ax.set_xlim(-4, X_C + 34)
        ax.set_ylim(y0, 26)
        ax.set_aspect("equal")
        ax.grid(alpha=0.15)
    c.set_aspect("equal")
    c.grid(alpha=0.15)
    for ax in (a, b, c, d):
        ax.tick_params(labelsize=6)
    fig.savefig(OUT, dpi=130, bbox_inches="tight")
    for name, rows in (("now", now), ("proposed", prop)):
        print(name, ", ".join(f"{l} {s:.0f}" for l, s in rows))


if __name__ == "__main__":
    main()
