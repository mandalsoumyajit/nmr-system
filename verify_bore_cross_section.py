"""Check that the probe sandwich (main board + 2929SQ coil + aux board) fits the 11.0 mm bore.

The earlier stack-up (analyze_four_wire_z_gradient.py, section 10.1) checked the board
centre line against the bore and used a 7.37 x 7.37 mm coil.  This script checks what
actually touches first -- the outer corners of the two boards and the corners of the
coil -- with the datasheet coil (Coilcraft Doc 720-2: B = 7.49 +-0.254 wide,
C = 7.24 +-0.254 tall), a fabricated 0.80 mm board (+-10 %), the solder under the coil,
and a 3D-printed bore that may come out undersize.  It reports nominal, RSS and
worst-case clearances for several paddle widths, recomputes the gradient strength for
each width with the corrected layer heights (MRSpinDynamics biot_savart), and draws
the cross-section.

    python verify_bore_cross_section.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

MR_SRC = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
if str(MR_SRC) not in sys.path:
    sys.path.insert(0, str(MR_SRC))
from spin_dynamics.fields.magnetostatics import biot_savart  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_four_wire_z_gradient import build_multilayer_four_wire_segments  # noqa: E402

# ----------------------------------------------------------------------------- inputs (mm)
R_BORE = 5.50                 # 11.0 mm bore (Halbach_Magnet_and_Coil_Analysis.md)
BORE_TOL = 0.10               # 3D-printed holder: radius may come out this much small
COIL_B, COIL_B_TOL = 7.49, 0.254       # width across the bore
COIL_C, COIL_C_TOL = 7.24, 0.254       # height (sets the gap between the boards)
T_PCB, T_PCB_TOL = 0.80, 0.08          # 0.80 mm 4-layer, +-10 % fab tolerance
SOLDER, SOLDER_TOL = 0.06, 0.04        # solder fillet under the coil terminals
WIRE_L = 25.4                 # gradient wire length (magnet length)
# 0.80 mm stack: L1 | 0.12 prepreg | L2 | 0.48 core | L3 | 0.20 | L4 (section 10.1)
LAYER_DEPTH = {"L2": 0.12, "L3": 0.60, "L4": 0.80}
EDGE_CLEAR = 0.30             # copper to board edge
TRACE_W = 0.50


def corner_r(half_w: float, half_h: float) -> float:
    return math.hypot(half_w, half_h)


def stack_half_height(c: float, t: float, s: float) -> float:
    # main board + solder + coil + aux board resting on the coil, centred in the bore
    return (c + s + 2 * t) / 2


def fit(half_w: float) -> dict:
    h_nom = stack_half_height(COIL_C, T_PCB, SOLDER)
    r_nom = corner_r(half_w, h_nom)
    # RSS over the independent tolerances (coil height, two boards, solder, bore)
    dh = 0.5 * math.sqrt(COIL_C_TOL ** 2 + 2 * T_PCB_TOL ** 2 + SOLDER_TOL ** 2)
    dr_rss = math.hypot(h_nom / r_nom * dh, BORE_TOL)
    h_wc = stack_half_height(COIL_C + COIL_C_TOL, T_PCB + T_PCB_TOL, SOLDER + SOLDER_TOL)
    r_wc = corner_r(half_w + 0.05, h_wc)            # + routing tolerance on the board width
    return {
        "paddle_width_mm": 2 * half_w,
        "stack_height_nominal_mm": 2 * h_nom,
        "board_corner_radius_nominal_mm": r_nom,
        "clearance_nominal_mm": R_BORE - r_nom,
        "clearance_rss_3sigma_mm": R_BORE - r_nom - dr_rss,
        "clearance_worst_case_mm": (R_BORE - BORE_TOL) - r_wc,
    }


def coil_fit() -> dict:
    r_nom = corner_r(COIL_B / 2, COIL_C / 2)
    r_wc = corner_r((COIL_B + COIL_B_TOL) / 2, (COIL_C + COIL_C_TOL) / 2 + SOLDER / 2)
    return {"coil_corner_radius_nominal_mm": r_nom, "clearance_nominal_mm": R_BORE - r_nom,
            "clearance_worst_case_mm": (R_BORE - BORE_TOL) - r_wc,
            "note": "2929SQ corners are rounded (Doc 720-2 drawing), so the square-corner figure is conservative"}


def gradient(x0: float) -> float:
    """dBx/dy at the centre, mT/m/A, both boards, three layers each (MRSpinDynamics biot_savart)."""
    face = COIL_C / 2                             # coil-facing copper (L1) height
    ys = [(face + SOLDER / 2 + LAYER_DEPTH[k]) * 1e-3 for k in ("L2", "L3", "L4")]
    segs = build_multilayer_four_wire_segments([x0 * 1e-3], [-y for y in ys], ys, WIRE_L * 1e-3)
    d = 0.05e-3
    pts = np.array([[-d, 0.0, 0.0], [d, 0.0, 0.0]])
    b = biot_savart(pts, segs, current=1.0)
    # dBx/dx: the component along B0 (x) that the quadrupole makes vary linearly
    return float((b[1, 0] - b[0, 0]) / (2 * d) * 1e3)


def main() -> None:
    out = Path(__file__).resolve().parent / "results"
    out.mkdir(exist_ok=True)
    rows = []
    for w in (6.0, 5.6, 5.4, 5.2, 5.0):
        half = w / 2
        x0 = half - EDGE_CLEAR - TRACE_W / 2       # widest wire spacing the paddle allows
        x0 = min(x0, 2.40)
        r = fit(half)
        r["gradient_wire_x0_mm"] = x0
        r["G_mT_per_m_per_A"] = gradient(x0)
        rows.append(r)
    res = {"inputs": {"R_bore": R_BORE, "bore_tol": BORE_TOL, "coil_B": COIL_B, "coil_C": COIL_C,
                      "coil_tol": COIL_C_TOL, "pcb": T_PCB, "pcb_tol": T_PCB_TOL, "solder": SOLDER},
           "paddle_options": rows, "coil": coil_fit(),
           "G_reference_x0_2p40_coil_7p37": "89.01 mT/m/A (section 10.2)"}
    (out / "bore_cross_section_fit.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    for r in rows:
        print(f"w={r['paddle_width_mm']:.1f}  x0={r['gradient_wire_x0_mm']:.2f}  G={r['G_mT_per_m_per_A']:.1f}  "
              f"nom={r['clearance_nominal_mm']:+.3f}  rss={r['clearance_rss_3sigma_mm']:+.3f}  wc={r['clearance_worst_case_mm']:+.3f}")
    print("coil:", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in res["coil"].items()})

    # ---------------------------------------------------------------- figure
    chosen = next(r for r in rows if abs(r["paddle_width_mm"] - 5.2) < 1e-6)
    fig, ax = plt.subplots(figsize=(7.5, 7.5))
    th = np.linspace(0, 2 * np.pi, 400)
    ax.plot(R_BORE * np.cos(th), R_BORE * np.sin(th), "k-", lw=1.8, label="bore, 11.0 mm")
    ax.plot((R_BORE - BORE_TOL) * np.cos(th), (R_BORE - BORE_TOL) * np.sin(th), "k:", lw=1.0, label="bore -0.1 mm")
    face = COIL_C / 2
    hw = chosen["paddle_width_mm"] / 2
    for sgn, name in ((-1, "main board (F.Cu up)"), (1, "aux board (flipped, F.Cu down)")):
        y0 = sgn * (face + (SOLDER if sgn < 0 else 0))
        y1 = y0 + sgn * T_PCB
        ax.add_patch(plt.Rectangle((-hw, min(y0, y1)), 2 * hw, T_PCB, color="#2e7d32", alpha=0.6, label=name))
        for k, col in zip(("L2", "L3", "L4"), ("#1565c0", "#6a1b9a", "#ef6c00")):
            yl = y0 + sgn * LAYER_DEPTH[k]
            x0 = chosen["gradient_wire_x0_mm"]
            for xx in (-x0, x0):
                ax.add_patch(plt.Rectangle((xx - TRACE_W / 2, yl - 0.0175), TRACE_W, 0.035, color=col))
    ax.add_patch(plt.Rectangle((-COIL_B / 2, -face), COIL_B, COIL_C, fill=False, ec="#b26a00", lw=2, label="2929SQ coil 7.49 x 7.24"))
    ax.add_patch(plt.Circle((0, 0), 4.95 / 2, fill=False, ec="#0277bd", lw=1.5, label="5 mm NMR tube"))
    ax.set_aspect("equal")
    ax.set_xlim(-6.2, 6.2)
    ax.set_ylim(-6.2, 6.2)
    ax.set_xlabel("x across bore (mm)  [B0 direction]")
    ax.set_ylabel("y (mm)")
    ax.set_title(f"Probe cross-section, {chosen['paddle_width_mm']:.1f} mm paddle: corner clearance "
                 f"{chosen['clearance_nominal_mm']:.2f} nom / {chosen['clearance_rss_3sigma_mm']:.2f} RSS mm", fontsize=10)
    ax.legend(loc="upper right", fontsize=7)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "bore_cross_section_fit.png", dpi=160)


if __name__ == "__main__":
    main()
