"""The laminated stack, layer by layer: which copper carries which gradient, what its eddy currents do.

    python gradients\\model_gradient_stack.py survey     each gradient on each layer and allocation (1 min)
    python gradients\\model_gradient_stack.py            the allocations, with their eddy currents
                                                         (about 40 min the first time; matrices are cached)

writes ``results/gradient_stack.json``.  The study (model_gradient_study.py) let every gradient use every
surface as a continuous sheet; here each copper layer and each row of pins belongs to ONE gradient, and
the copper keeps the clearances a board house and the slot need: every board 0.15 mm inside the slot
(magnet_holder/geometry_rev4.py), its copper 0.3 mm inside the board's edge, and no copper within
0.25 mm of the aluminium.

The stack lives in the slot's x-arms, mirrored about y = 0:
* window boards beside the coil (|y| < 3.66), with a coil window and a tube slot, may carry Gz pins
  (allocation T2): 0.3 mm wire in 0.75 mm pads at 1 mm pitch, rows at x = +-4.5 (0.275 mm outside the
  coil window's pads), 5.5, 6.5 and 7.5 mm, |y| <= 3.60 (their z-traces on the window boards' outer
  layers).  Without pins they are spacers;
* wide board 1, 0.6 mm 4-layer, y 3.66-4.26: the coil and its match on 3.68 (no gradient), 3.88, 4.08,
  4.26;
* wide board 2, 0.57 mm 4-layer, y 4.28-4.85: 4.29, 4.48, 4.66, 4.85 (0.256 mm under the x-arms' roof).
The wide boards are whole, |x| <= 8.40 mm of copper: no pin crosses them, so no row of pads cuts them.
A first version ran the x = 4.5 rows the whole height, through the wide boards and narrow boards in the
y-arms; cut at |x| <= 3.875, a wide layer pair gave Gy 24-30 mT/m/A instead of 134-186, because Gy
comes from the sheets' edges (results/gradient_stack.json, "first_version").  With the wide boards
whole, a prototype found the narrow boards adding 4 % to Gz and 7 % to Gy (44 % to Gx, which has 2-3
times what it needs) and pins above the wide boards nothing, so the y-arms carry no gradient
(docs/Gradient_Set_3D.md section 7).

What matters is not the field a winding puts on the aluminium but what the aluminium's eddy currents
then do at the water.  A thick good conductor answers a field step with surface currents that cancel
Bn on it, so the eddy currents are modelled as a sheet 0.25 mm inside the aluminium (a ``Perimeter``
behind the slot's surface) whose currents cancel the windings' Bn on the aluminium, projected onto
every pattern of wavelength >= 4 mm (the patterns that live longer than about 30 us).  Its field at the
water at switch-on is then fitted as a shift + a linear field:
* the part along the gradient's own axis opposes it and decays: pre-emphasis corrects it;
* the shift and the other axes' terms need their own channels (B0 and the other gradients);
* what no linear fit takes up, nothing corrects.
CHECKED: the windings' and the eddy sheet's Bn together, on an offset mesh the solver never saw.

Each surface's field matrices are computed once and cached (a temp file, keyed by the geometry); an
allocation is a choice of columns.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from gradients import targetfield as tf  # noqa: E402
from gradients.model_gradient_study import LAM_MIN, PIN, galerkin_rows  # noqa: E402

L = 48e-3
OUT = HERE.parent / "results" / "gradient_stack.json"
EDDY_INSET = -0.25e-3                         # the eddy sheet: 0.25 mm behind the aluminium's surface
EDGE, BOARD_IN = 0.30e-3, 0.15e-3             # copper inside a board's edge; board inside the slot
X_WIDE = tf.XA - BOARD_IN - EDGE              # 8.40: the wide boards' copper half-width
ROWS_X = (4.50e-3, 5.50e-3, 6.50e-3, 7.50e-3)  # Gz pin rows; the last pad 0.825 mm inside the board's end
Y_WIN = 3.60e-3                               # the window boards' copper: the rows' half-height
LAYERS = (3.88, 4.08, 4.26, 4.29, 4.48, 4.66, 4.85)   # wide boards' gradient copper, y (mm)
I_CAP = 4.49                                  # A: the probe's gradient driver


def needs() -> dict[str, float]:
    """T/m each gradient must reach, from the recommended ring's spread over the water: a 1 mm slice
    warped by under 0.5 mm (Gz), 16 readout pixels over 5 mm, each under a pixel of distortion, from the
    in-slice (transverse) spread (Gx), and 32 phase steps over 5 mm in 0.3 ms (Gy, 75 uT s/m)."""
    sys.path.insert(0, str(HERE.parent / "magnet_holder"))
    from magnet_holder import model_octet_axial as ax
    st = json.loads(ax.OUT.read_text(encoding="utf-8"))["by_f0"][ax.RECOMMENDED]["stats"]
    slice_hz = st["water_transverse_pp_ppm"] * 1e-6 * st["f0_MHz"] * 1e6
    return {"z": slice_hz / (tf.GAMMA_BAR * 0.5e-3), "x": 16 * slice_hz / (tf.GAMMA_BAR * 5e-3),
            "y": 32 / (2 * 5e-3 * tf.GAMMA_BAR) / 0.3e-3}

# Each gradient's copper.  Unshielded: the study found built-in shields cost 12-39 % of the efficiency
# and still leave 3-12 % of the long-lived Bn, while pre-emphasis corrects the eddy field's own-axis part.
# At the 4.49 A cap and the 16.5 MHz ring's in-slice spread (524 ppm), a 1 mm slice warped by under
# 0.5 mm needs Gz >= 91 mT/m/A, 16 (32) readout pixels Gx >= 145 (290), and 32 phase steps 75 uT s/m
# (Gy 56 mT/m/A for 0.3 ms).  The full-width layers make Gz without pins; the pin rows, at 1 mm pitch,
# then limit the current per unit gradient but cut the resistance about five-fold (survey).  The
# readout runs longest, so its power R / eta^2 is what heats the magnet (section 11 of the rev-4 doc).
ROWS = ["R4.5", "R5.5", "R6.5", "R7.5"]
ALLOCATIONS = {
    "T1": {"z": ["3.88", "4.08"], "x": ["4.26", "4.29", "4.48"], "y": ["4.66", "4.85"]},              # no pins
    "T2": {"z": ROWS + ["3.88", "4.08", "4.26"], "x": ["4.29", "4.48"], "y": ["4.66", "4.85"]},      # Gz pinned
    "T3": {"z": ["3.88", "4.08"], "x": ["4.26", "4.29", "4.48", "4.66"], "y": ["4.85"]},              # readout-heavy
    # each gradient on two adjacent layers of one board, so a via at each lobe's centre joins them and
    # no crossover is needed; 4.26 is left free for leads.  The one cut into traces (cut_stack_traces.py)
    "T4": {"z": ["3.88", "4.08"], "x": ["4.29", "4.48"], "y": ["4.66", "4.85"]},
}


def surfaces() -> dict[str, list]:
    out = {f"{y:.2f}": [tf.Plane(s * y * 1e-3, X_WIDE, L, N=80, name=f"L{y:.2f}") for s in (1, -1)] for y in LAYERS}
    for x in ROWS_X:
        out[f"R{x * 1e3:.1f}"] = [tf.Plane(s * x, Y_WIN, L, N=80, normal=0, pitch=PIN, name=f"R{x * 1e3:.1f}")
                                  for s in (1, -1)]
    return out


def cached(tag, key, build):
    path = Path(tempfile.gettempdir()) / f"nmr_gradient_{tag}_{hashlib.sha1(key.encode()).hexdigest()[:12]}.npz"
    if path.exists():
        with np.load(path) as f:
            return {k: f[k].astype(np.float64) for k in f.files}
    out = build()
    np.savez(path, **{k: v.astype(np.float32) for k, v in out.items()})
    return out


class Eddy:
    """The eddy sheet's response to a winding: cancel its Bn projections on the aluminium."""

    def __init__(self, At_e, Ag_e, Ac_e, pw_e, mu=1e-6):
        self.At, self.Ag, self.Ac = At_e, Ag_e, Ac_e
        self.d = 1.0 / np.sqrt(pw_e)
        self.U, self.s, self.Vt = np.linalg.svd(Ag_e * self.d[None, :], full_matrices=False)
        self.mu = mu * np.mean(self.s ** 2)

    def respond(self, r):
        return -self.d * (self.Vt.T @ (self.s / (self.s ** 2 + self.mu) * (self.U.T @ r)))


def linear_fit(P, B):
    X = np.column_stack([np.ones(len(P)), P])
    coef, *_ = np.linalg.lstsq(X, B, rcond=None)
    return coef, B - X @ coef


def judge(P, g, span, eta, Bx_win, Bx_eddy, bn_before, bn_after):
    """Per unit gradient: the eddy field at the water, as fractions of the gradient or in Hz per A."""
    i = "xyz".index(g)
    coef, res = linear_fit(P, Bx_eddy)
    other = [k for k in range(3) if k != i]
    _, res_win = linear_fit(P, Bx_win)
    return {"eta_mT_per_m_per_A": eta * 1e3,
            "eddy_same_axis": float(coef[1 + i]),                               # fraction of G, opposing if < 0
            "eddy_cross_axes": float(np.hypot(coef[1 + other[0]], coef[1 + other[1]])),
            "eddy_shift_Hz_per_A": float(coef[0] * eta * tf.GAMMA_BAR),
            "eddy_nonlinear": float(np.max(np.abs(res)) / span),                # fraction of G * span
            "winding_nonlinear": float(np.max(np.abs(res_win)) / span),
            "Bn_left_after_eddy": float(bn_after / bn_before)}                  # the check: should be small


def setup(with_eddy: bool):
    t0 = time.time()
    S = surfaces()
    names = list(S)
    flat = [p for n in names for p in S[n]]
    cols, k = {}, 0
    for n in names:
        nb = sum(p.nb for p in S[n]); cols[n] = np.arange(k, k + nb); k += nb
    P = tf.targets()
    key = json.dumps([LAYERS, X_WIDE, ROWS_X, Y_WIN, L, tf.XA, tf.YA, tf.XB, tf.YB])
    M = cached("stack3_t", key, lambda: {"At": np.hstack([p.field_matrix(P) for p in flat])})
    if with_eddy:
        M.update(cached("stack3_g", key + str(LAM_MIN),
                        lambda: {"Ag": galerkin_rows(flat, 0.35e-3, 0.7e-3, 0.0, LAM_MIN),
                                 "Ac": galerkin_rows(flat, 0.35e-3, 0.7e-3, 0.5, LAM_MIN)}))
    print(f"winding matrices ({time.time() - t0:.0f} s)", flush=True)
    pw = np.concatenate([p.pw.ravel() for p in flat])
    return S, cols, P, M, pw


def design(S, cols, P, M, pw, g, use):
    """The unshielded winding for gradient g on these surfaces: (c, idx, surfs, eta, R, limiting surface)."""
    idx = np.concatenate([cols[n] for n in use])
    surfs = [p for n in use for p in S[n]]
    b, span = tf.target_rhs(g, P)
    c = tf.solve(M["At"][:, idx], b, pw[idx], span)
    if c is None:
        return None
    eta, R, need = tf.winding(surfs, c)
    return c, idx, surfs, eta, R, surfs[int(np.argmax(need))].name


def survey() -> dict:
    S, cols, P, M, pw = setup(False)
    out = {}
    for g in "xyz":
        out[f"G{g}"] = {}
        groups = {n: [n] for n in S}
        groups["rows"] = ROWS
        groups.update({"+".join(a[g]): a[g] for a in ALLOCATIONS.values()})
        groups["all"] = list(S)
        for gn, use in groups.items():
            d = design(S, cols, P, M, pw, g, use)
            out[f"G{g}"][gn] = None if d is None else {"eta_mT_per_m_per_A": d[3] * 1e3, "R_ohm": d[4], "limited_by": d[5]}
            print(f"  G{g} on {gn:34s}: " + ("no solution within 5 %" if d is None else
                  f"{d[3] * 1e3:6.1f} mT/m/A, R {d[4]:.2f} ohm, limited by {d[5]}"), flush=True)
    return out


def main() -> None:
    t0 = time.time()
    res = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    res["stack"] = {"layers_y_mm": LAYERS, "copper_half_width_mm": X_WIDE * 1e3, "pin_rows_x_mm": [x * 1e3 for x in ROWS_X],
                    "pin_rows_half_height_mm": Y_WIN * 1e3, "eddy_sheet_inset_mm": EDDY_INSET * 1e3,
                    "slot_mm": {"x_arms": [tf.XA * 1e3, tf.YA * 1e3], "y_arms": [tf.XB * 1e3, tf.YB * 1e3]}}
    if sys.argv[1:] == ["survey"]:
        res["survey"] = survey()
        OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
        print("wrote", OUT, f"({time.time() - t0:.0f} s)")
        return
    S, cols, P, M, pw = setup(True)
    sheet = tf.Perimeter(inset=EDDY_INSET, K=48, N=80, name="eddy")
    E = cached("eddy2", json.dumps([EDDY_INSET, L, LAM_MIN, tf.XA, tf.YA, tf.XB, tf.YB]),
               lambda: {"At": sheet.field_matrix(P), "Ag": galerkin_rows([sheet], 0.35e-3, 0.7e-3, 0.0, LAM_MIN),
                        "Ac": galerkin_rows([sheet], 0.35e-3, 0.7e-3, 0.5, LAM_MIN)})
    print(f"eddy-sheet matrices ({time.time() - t0:.0f} s)", flush=True)
    eddy = Eddy(E["At"], E["Ag"], E["Ac"], sheet.pw.ravel())
    need = needs()
    res["needs_T_per_m"] = need
    res["allocations"] = {}
    for an, alloc in ALLOCATIONS.items():
        res["allocations"][an] = {}
        for g, use in alloc.items():
            d = design(S, cols, P, M, pw, g, use)
            if d is None:
                print(f"  {an} G{g}: no solution within 5 %", flush=True)
                res["allocations"][an][f"G{g}"] = None
                continue
            c, idx, surfs, eta, R, lim = d
            b, span = tf.target_rhs(g, P)
            e = eddy.respond(M["Ag"][:, idx] @ c)
            j = judge(P, g, span, eta, M["At"][:, idx] @ c, E["At"] @ e,
                      np.linalg.norm(M["Ac"][:, idx] @ c), np.linalg.norm(M["Ac"][:, idx] @ c + E["Ac"] @ e))
            G = need[g]
            j.update({"surfaces": use, "R_ohm": R, "limited_by": lim,
                      "L_uH": tf.inductance(surfs, c, eta, h=0.5e-3) * 1e6,
                      "need_T_per_m": G, "A_at_need": G / eta, "W_at_need": (G / eta) ** 2 * R,
                      "T_per_m_at_cap": eta * I_CAP})
            res["allocations"][an][f"G{g}"] = j
            print(f"  {an} G{g} on {'+'.join(use):34s}: {j['eta_mT_per_m_per_A']:6.1f} mT/m/A  R {R:.2f} ohm | eddy at "
                  f"the water: own axis {j['eddy_same_axis']:+.3f} G, cross {j['eddy_cross_axes']:.3f} G, shift "
                  f"{j['eddy_shift_Hz_per_A']:+7.1f} Hz/A, nonlinear {j['eddy_nonlinear']:.3f} | check: Bn left "
                  f"{j['Bn_left_after_eddy']:.3f} | L {j['L_uH']:.1f} uH; {G:.2f} T/m takes {j['A_at_need']:.2f} A, "
                  f"{j['W_at_need']:.1f} W", flush=True)
        OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("wrote", OUT, f"({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
