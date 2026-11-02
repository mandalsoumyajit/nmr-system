"""Can a stack of boards make Gx, Gy and Gz in the rev-4 magnet, and can it shield the aluminium?

    python gradients\\model_gradient_study.py            (about 30 min: the shield section is most of it)

writes ``results/gradient_study.json``.  Frame and targets: gradients/targetfield.py.  Sections:
1. PAIRS.  One pair of board layers at y = +-a (boards +-4.4 mm wide) and one pair of walls at x = +-b
   (|y| <= 4.0, the slot's x-arms): Gx, Gy, Gz efficiency, resistance and inductance against a and b.
2. BORE.  Today's 11 mm bore (boards at y = +-3.8, as wide as the circle allows) against the plus slot:
   wide boards over the coil, narrow boards above it, and tall pin walls; and the largest |B| each
   puts on the aluminium around it, against G r at the water's edge.
3. WIRES.  Solved patterns cut into wire loops at their pitch, field by Biot-Savart: the sheet model's
   efficiency and linearity must survive discretisation.
4. SHIELD.  Every gradient on all the primaries, unshielded and with a shield winding (one closed
   surface 0.25 mm inside the slot's aluminium).  Eddy currents on a thick good conductor enforce
   Bn = 0, and a pattern of wavelength lam decays in about mu0 sigma (lam / 2 pi)^2 (30 us at 5 mm,
   0.5 ms at 20 mm), so the shield nulls the projections of Bn onto every pattern of wavelength
   >= 4 mm, integrated over a dense mesh.  CHECKED on an offset mesh the solver never saw (a first
   version that nulled Bn at sample points only left Bn between them almost unchanged).
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from gradients import targetfield as tf  # noqa: E402

L = 48e-3                       # winding length along z: the body's 51 mm less a margin at each end
OUT = HERE.parent / "results" / "gradient_study.json"
PIN = 1.0e-3                    # pitch of a wall's current along y: pins through the stack
LAM_MIN = 4e-3                  # shield: the shortest Bn wavelength nulled on the aluminium
ZMAX = 24e-3                    # aluminium constrained over |z| <= ZMAX


def pair(a, W, normal=1, pitch=0.35e-3, **kw):
    return [tf.Plane(a, W, L, normal=normal, pitch=pitch, **kw), tf.Plane(-a, W, L, normal=normal, pitch=pitch, **kw)]


def design(surfs, g, extra=None, w=0.0, P=None):
    P = tf.targets() if P is None else P
    At = np.hstack([s.field_matrix(P) for s in surfs])
    b, span = tf.target_rhs(g, P)
    pw = np.concatenate([s.pw.ravel() for s in surfs])
    return tf.solve(At, b, pw, span, extra, w), At


def slot_walls(bx, by):
    z = np.linspace(-20e-3, 20e-3, 41)
    pts = [(s * bx, y, zz) for y in np.linspace(-by, by, 29) for s in (1, -1) for zz in z]
    pts += [(x, s * by, zz) for x in np.linspace(-bx, bx, 17) for s in (1, -1) for zz in z]
    return np.array(pts)


def max_B(surfs, c, P):
    B = np.zeros((len(P), 3))
    for comp in range(3):
        B[:, comp] = np.hstack([s.field_matrix(P, comp) for s in surfs]) @ c
    return float(np.max(np.linalg.norm(B, axis=1)))


def summary(surfs, c, inductance=True):
    eta, R, _ = tf.winding(surfs, c)
    out = {"eta_mT_per_m_per_A": eta * 1e3, "R_ohm": R}
    if inductance:
        out["L_uH"] = tf.inductance(surfs, c, eta) * 1e6
    return out, eta


# --------------------------------------------------------------------------- 1. pairs
def section_pairs():
    res = {"boards": {}, "walls": {}}
    for a in (3.8e-3, 4.5e-3, 5.2e-3, 5.9e-3, 6.6e-3):
        for g in "xyz":
            surfs = pair(a, 4.4e-3)
            c, _ = design(surfs, g)
            s, _ = summary(surfs, c)
            res["boards"][f"y=+-{a * 1e3:.1f} G{g}"] = s
            print(f"  boards y = +-{a * 1e3:.1f} mm  G{g}: {s['eta_mT_per_m_per_A']:6.1f} mT/m/A  R {s['R_ohm']:.2f} ohm  "
                  f"L {s['L_uH']:.2f} uH", flush=True)
    for b in (3.95e-3, 4.6e-3, 5.3e-3, 6.0e-3, 6.7e-3):
        for g in "xyz":
            surfs = pair(b, 4.0e-3, normal=0)
            c, _ = design(surfs, g)
            s, _ = summary(surfs, c)
            res["walls"][f"x=+-{b * 1e3:.2f} G{g}"] = s
            print(f"  walls  x = +-{b * 1e3:.2f} mm G{g}: {s['eta_mT_per_m_per_A']:6.1f} mT/m/A  R {s['R_ohm']:.2f} ohm  "
                  f"L {s['L_uH']:.2f} uH  (0.35 mm pitch)", flush=True)
    return res


# --------------------------------------------------------------------------- 2. bore
BORE_CASES = {
    "round bore: boards y=+-3.8, |x|<=3.45": (lambda: pair(3.8e-3, 3.45e-3), (3.9e-3, 5.0e-3)),
    "plus slot: wide boards y=+-3.8, |x|<=7.2": (lambda: pair(3.8e-3, 7.2e-3), (7.4e-3, 4.3e-3)),
    "plus slot: wide boards y=+-4.2, |x|<=7.2": (lambda: pair(4.2e-3, 7.2e-3), (7.4e-3, 4.5e-3)),
    "plus slot: narrow boards y=+-5.0, |x|<=4.4": (lambda: pair(5.0e-3, 4.4e-3), (4.6e-3, 7.3e-3)),
    "plus slot: tall walls x=+-4.2, |y|<=7.0, 1 mm pins": (lambda: pair(4.2e-3, 7.0e-3, normal=0, pitch=PIN), (4.6e-3, 7.3e-3)),
}


def section_bore():
    res = {}
    for name, (mk, (bx, by)) in BORE_CASES.items():
        walls = slot_walls(bx, by)
        for g in "xyz":
            surfs = mk()
            c, _ = design(surfs, g)
            s, eta = summary(surfs, c)
            s["max_B_on_Al_mT_per_A"] = max_B(surfs, c, walls) * eta * 1e3
            s["G_r_at_water_edge_mT_per_A"] = eta * tf.R_S * 1e3
            res[f"{name} G{g}"] = s
            print(f"  {name:52s} G{g}: {s['eta_mT_per_m_per_A']:6.1f} mT/m/A  R {s['R_ohm']:.2f}  L {s['L_uH']:.2f} uH  "
                  f"|B| on Al {s['max_B_on_Al_mT_per_A']:.2f} mT/A (G r at the water's edge "
                  f"{s['G_r_at_water_edge_mT_per_A']:.3f})", flush=True)
    return res


# --------------------------------------------------------------------------- 3. wires
def section_wires():
    res = {}
    cases = (("narrow boards y=+-3.8, |x|<=4.4", lambda: pair(3.8e-3, 4.4e-3), "y"),
             ("wide boards y=+-3.8, |x|<=7.2", lambda: pair(3.8e-3, 7.2e-3), "y"),
             ("tall walls x=+-4.2, |y|<=7.0", lambda: pair(4.2e-3, 7.0e-3, normal=0), "z"))
    P = tf.targets()
    for name, mk, g in cases:
        surfs = mk()
        c, _ = design(surfs, g)
        eta, _, need = tf.winding(surfs, c)
        I = max(need)                                           # A per unit gradient
        loops = [lp for s, ci in zip(surfs, tf.split(surfs, c)) for lp in tf.contour_loops(s, ci, I)]
        B = tf.biot_savart(P, loops, 1.0)
        i = "xyz".index(g)
        G = np.polyfit(P[:, i], B[:, 0], 1)[0]
        dev = B[:, 0] - G * P[:, i]
        span = tf.R_S if g != "z" else tf.Z_S
        lin = float(np.max(np.abs(dev - dev.mean())) / (abs(G) * span))
        res[f"{name} G{g}"] = {"sheet_mT_per_m_per_A": eta * 1e3, "wires_mT_per_m_per_A": abs(G) * 1e3,
                               "wires_linearity": lin, "loops": len(loops)}
        print(f"  {name:34s} G{g}: sheet {eta * 1e3:6.1f}, wires {abs(G) * 1e3:6.1f} mT/m/A, linearity {lin:.3f}, "
              f"{len(loops)} loops", flush=True)
    return res


# --------------------------------------------------------------------------- 4. shield
def primaries():
    return (pair(3.8e-3, 7.0e-3, N=80, name="wide boards") + pair(5.0e-3, 4.1e-3, N=80, name="narrow boards")
            + pair(3.95e-3, 6.8e-3, normal=0, pitch=PIN, N=80, name="pin walls"))


def al_quadrature(ds, dz, offset=0.0):
    pts, ax, ss, ww, acc = [], [], [], [], 0.0
    zs = np.arange(-ZMAX + dz * (0.5 + offset), ZMAX, dz)
    for (x0, y0), (x1, y1), (a, _) in tf.edges(tf.plus()):
        ln = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(round(ln / ds)))
        for t in (np.arange(n) + 0.5 + offset) / n:
            if t < 1:
                for z in zs:
                    pts.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z)); ax.append(a)
                    ss.append(acc + ln * t); ww.append(ln / n * dz)
        acc += ln
    return np.array(pts), np.array(ax), np.array(ss), np.array(ww), acc


def galerkin_rows(surfs, ds, dz, offset, lam_min):
    """Projections of Bn on the aluminium onto Fourier patterns (around the outline x along z) of
    wavelength >= lam_min, area-weighted mean, per unit coefficient."""
    Pa, axa, s, w, perim = al_quadrature(ds, dz, offset)
    ks = 2 * math.pi * np.arange(0, int(perim / lam_min) + 1) / perim
    kz = 2 * math.pi * np.arange(0, int(2 * ZMAX / lam_min) + 1) / (2 * ZMAX)
    fs = np.hstack([np.cos(np.outer(s, ks)), np.sin(np.outer(s, ks[1:]))])
    fz = np.hstack([np.cos(np.outer(Pa[:, 2], kz)), np.sin(np.outer(Pa[:, 2], kz[1:]))])
    rows = np.zeros((fs.shape[1] * fz.shape[1], sum(x.nb for x in surfs)))
    for i0 in range(0, len(Pa), 400):
        sl = slice(i0, i0 + 400)
        phi = (fs[sl][:, :, None] * fz[sl][:, None, :]).reshape(len(Pa[sl]), -1) * w[sl][:, None]
        rows += phi.T @ np.hstack([x.field_matrix(Pa[sl], axa[sl]) for x in surfs])
    return rows / w.sum()


def section_shield():
    t0 = time.time()
    surfs = primaries() + [tf.Perimeter(K=48, N=80)]
    n_prim = sum(s.nb for s in surfs[:-1])
    P = tf.targets()
    At = np.hstack([s.field_matrix(P) for s in surfs])
    pw = np.concatenate([s.pw.ravel() for s in surfs])
    Ag = galerkin_rows(surfs, 0.35e-3, 0.7e-3, 0.0, LAM_MIN)                 # what the solver nulls
    Ac = galerkin_rows(surfs, 0.30e-3, 0.6e-3, 0.37, LAM_MIN)                # check: an offset mesh
    Ah = galerkin_rows(surfs, 0.30e-3, 0.6e-3, 0.37, LAM_MIN / 2)            # check: down to 2 mm
    print(f"  shield matrices ({time.time() - t0:.0f} s)", flush=True)
    res = {}
    for g in "xyz":
        b, span = tf.target_rhs(g, P)
        base = None
        for name, w in (("unshielded", 0.0), ("shield w=1", 1.0), ("shield w=3", 3.0), ("shield w=10", 10.0),
                        ("shield w=30", 30.0)):
            n = n_prim if w == 0 else At.shape[1]
            sub = surfs[:-1] if w == 0 else surfs
            c = tf.solve(At[:, :n], b, pw[:n], span, Ag[:, :n], w)
            eta, R, _ = tf.winding(sub, c)
            lo = float(np.linalg.norm(Ac[:, :n] @ c)) * eta * 1e3
            hi = float(np.linalg.norm(Ah[:, :n] @ c)) * eta * 1e3
            base = base if base is not None else lo
            res[f"G{g} {name}"] = {"eta_mT_per_m_per_A": eta * 1e3, "R_ohm": R, "Bn_ge_4mm_mT_per_A": lo,
                                   "Bn_ge_2mm_mT_per_A": hi, "Bn_ge_4mm_vs_unshielded": lo / base}
            print(f"  G{g} {name:12s}: {eta * 1e3:6.1f} mT/m/A  R {R:.2f} ohm | Bn on Al (unseen mesh): lambda >= 4 mm "
                  f"{lo:.4f} mT/A ({lo / base:.0%} of unshielded), >= 2 mm {hi:.4f}", flush=True)
    return res


def main() -> None:
    res = {"frame": "B0 along x, bore along z; Gx = dBx/dx, Gy = dBx/dy, Gz = dBx/dz",
           "targets": {"r_mm": tf.R_S * 1e3, "z_mm": tf.Z_S * 1e3, "linearity": tf.LIN},
           "slot_mm": {"x_arms": [tf.XA * 1e3, tf.YA * 1e3], "y_arms": [tf.XB * 1e3, tf.YB * 1e3]},
           "winding": {"board_pitch_mm": 0.35, "pin_pitch_mm": PIN * 1e3, "trace_mm": 0.20, "copper_um": 35,
                       "length_mm": L * 1e3}}
    for name, fn in (("pairs", section_pairs), ("bore", section_bore), ("wires", section_wires), ("shield", section_shield)):
        print(name, flush=True)
        res[name] = fn()
        OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
