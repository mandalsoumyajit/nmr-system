"""B0 of the holder's magnet positions, against the rev-2 design (all four bars at 8.675 mm).

Run with the project's usual Python (numpy + matplotlib + MRSpinDynamics):

    python magnet_holder/simulate_b0.py

It reports, for the geometry in ``geometry.py``:
* B0 at the centre, its direction (must be along +x: horizontal, across the boards) and f0;
* homogeneity on axis (the +-0.1 % and +-1 % lengths) and over the water sample
  (r <= 2.1 mm, |z| <= 2.5 mm);
* the magnetic force and torque on each bar (equivalent surface charge on its two
  magnetised faces in the field of the other three), which is what the walls and set screws hold;
* what a single bar inserted the wrong way round does to B0 (the orientation arrows' reason).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
MR = Path(__import__("os").environ.get("MRSPINDYNAMICS", "../MRSpinDynamics"), "PythonSpinDynamics", "src")
sys.path.insert(0, str(MR))

from magnet_holder import geometry as g  # noqa: E402
from spin_dynamics.fields.magnetostatics import GAMMA_PROTON, MU0, FiniteMagnetRod, finite_magnet_array_b0  # noqa: E402

N_CROSS, N_LEN = 11, 41


def rods(bars, flip: str | None = None):
    out = []
    for b in bars:
        s = -1.0 if b.name == flip else 1.0
        out.append(FiniteMagnetRod(center=(b.cx * 1e-3, b.cy * 1e-3, 0.0), length=g.BAR_L * 1e-3,
                                   br=(s * g.BR_T * b.mx, s * g.BR_T * b.my, 0.0), shape="square", width=b.w * 1e-3))
    return out


def field(pts_mm, rs):
    return finite_magnet_array_b0(np.asarray(pts_mm, float) * 1e-3, rs, n_cross=N_CROSS, n_length=N_LEN)


def profile(bars, flip=None) -> dict:
    rs = rods(bars, flip)
    b0 = field([[0, 0, 0]], rs)[0]
    bmag = float(np.linalg.norm(b0))
    z = np.linspace(-15, 15, 301)
    bz = np.linalg.norm(field(np.column_stack([0 * z, 0 * z, z]), rs), axis=1)

    def zone(tol):
        dev = np.abs(bz - bmag) / bmag
        pos = z >= 0
        idx = np.where(dev[pos] > tol)[0]
        return float(2 * z[pos][idx[0]]) if idx.size else float(2 * z[-1])

    # water sample: r <= 2.1 mm, |z| <= 2.5 mm
    rr, th, zz = np.meshgrid(np.linspace(0, 2.1, 6), np.linspace(0, 2 * np.pi, 13)[:-1], np.linspace(-2.5, 2.5, 11), indexing="ij")
    pts = np.column_stack([(rr * np.cos(th)).ravel(), (rr * np.sin(th)).ravel(), zz.ravel()])
    bs = field(pts, rs)
    mags = np.linalg.norm(bs, axis=1)
    ang = np.degrees(np.arctan2(bs[:, 1], bs[:, 0]))
    return {
        "B0_mT": bmag * 1e3,
        "B0_direction_deg_from_+x": float(np.degrees(np.arctan2(b0[1], b0[0]))),
        "B0_components_mT": [float(v * 1e3) for v in b0],
        "f0_MHz": float(GAMMA_PROTON / (2 * np.pi) * bmag / 1e6),
        "axial_0p1pct_mm": zone(1e-3),
        "axial_1pct_mm": zone(1e-2),
        "sample_pp_ppm": float((mags.max() - mags.min()) / bmag * 1e6),
        "sample_max_angle_deg": float(np.abs(ang).max()),
        "z_mm": z.tolist(),
        "Bz_profile_mT": (bz * 1e3).tolist(),
    }


def forces(bars) -> list[dict]:
    """Force (N) and torque about the bar's own axis (N mm) on each bar: surface charge
    sigma = Br/mu0 (M.n) on its two magnetised faces, in the field of the other three."""
    rs = rods(bars)
    out = []
    h = bars[0].w / 2
    # midpoint rule over the WHOLE face (the first version sampled interior points of a 14 x 42
    # linspace with the point spacing as the cell: 90 % of the face, forces 10 % low)
    ye = np.linspace(-h, h, 13)
    ze = np.linspace(-g.BAR_L / 2, g.BAR_L / 2, 41)
    ys, zs = 0.5 * (ye[1:] + ye[:-1]), 0.5 * (ze[1:] + ze[:-1])
    dA = (ye[1] - ye[0]) * (ze[1] - ze[0]) * 1e-6
    for i, b in enumerate(bars):
        others = [r for j, r in enumerate(rs) if j != i]
        F = np.zeros(3)
        tau = 0.0
        m = np.array([b.mx, b.my, 0.0])
        for sgn in (+1, -1):
            n = sgn * m                                   # outward normal of the charged face
            # face points: centre + n*h + tangent*s, tangent = z-rotation of m by 90 deg
            t = np.array([-m[1], m[0], 0.0])
            P = np.array([[b.cx + n[0] * h + t[0] * s, b.cy + n[1] * h + t[1] * s, zz] for s in ys for zz in zs])
            B = field(P, others)
            sigma = g.BR_T / MU0 * float(m @ n)           # A/m
            dF = sigma * B * dA                           # N per element
            F += dF.sum(axis=0)
            rel = (P[:, :2] - np.array([b.cx, b.cy])) * 1e-3
            tau += float(np.sum(rel[:, 0] * dF[:, 1] - rel[:, 1] * dF[:, 0])) * 1e3
        radial = np.array([b.cx, b.cy]) / np.hypot(b.cx, b.cy)
        out.append({"bar": b.name, "Fx_N": float(F[0]), "Fy_N": float(F[1]), "Fz_N": float(F[2]),
                    "F_radial_out_N": float(F[:2] @ radial), "torque_about_axis_Nmm": tau})
    return out


def main() -> None:
    new = g.bars()
    old = g.bars(r_h=8.675, r_v=8.675)
    res = {"geometry": g.wall_report(), "rev2_all_at_8p675": profile(old), "rev3_holder": profile(new)}
    res["rev3_forces"] = forces(new)
    res["rev3_one_bar_reversed"] = {name: {k: profile(new, flip=name)[k] for k in ("B0_mT", "B0_direction_deg_from_+x")}
                                    for name in ("right", "top")}
    # sensitivity of B0 to each pair's radius
    d = 0.1
    b_h = profile(g.bars(r_h=g.R_H + d))["B0_mT"]
    b_v = profile(g.bars(r_v=g.R_V + d))["B0_mT"]
    res["dB0_per_0p1mm_out_mT"] = {"side_pair": b_h - res["rev3_holder"]["B0_mT"], "top_bottom_pair": b_v - res["rev3_holder"]["B0_mT"]}
    # the layout choice: top/bottom bars at the minimum radius their wall allows, side bars
    # from as near the coil as their wall allows out to the symmetric layout
    rv = g.R_V
    rh_min = g.X_FLAT + g.WALL_IN + g.seat_gap() + g.BAR_W / 2
    res["layout_tradeoff"] = []
    for rh in (rh_min, 8.75, rv):
        p = profile(g.bars(r_h=rh, r_v=rv))
        res["layout_tradeoff"].append({"R_side_mm": rh, "R_top_bottom_mm": rv, "B0_mT": p["B0_mT"], "f0_MHz": p["f0_MHz"],
                                       "sample_pp_ppm": p["sample_pp_ppm"]})

    # magnet size tolerance: the seat moves a bar of another width radially
    res["bar_width_tolerance"] = []
    for w in (g.BAR_W_RANGE[0], g.BAR_W, g.BAR_W_RANGE[1]):
        p = profile(g.bars(w=w))
        res["bar_width_tolerance"].append({"bar_w_mm": w, "R_bar_mm": g.seat_radius(w), "B0_mT": p["B0_mT"],
                                           "f0_MHz": p["f0_MHz"], "sample_pp_ppm": p["sample_pp_ppm"]})
    out = HERE.parent / "results" / "magnet_holder_b0.json"
    slim = json.loads(json.dumps(res))
    for k in ("rev2_all_at_8p675", "rev3_holder"):
        slim[k].pop("z_mm"), slim[k].pop("Bz_profile_mT")
    out.write_text(json.dumps(slim, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(slim, indent=1))
    plot(res, new)
    # the pocket layout must give a horizontal B0 along +x (the probe boards' gradient is dBx/dx)
    r = res["rev3_holder"]
    bx, by, bz = r["B0_components_mT"]
    assert bx > 0 and abs(r["B0_direction_deg_from_+x"]) < 0.01 and abs(bz) < 1e-6 * bx, "B0 is not horizontal along +x"
    print(f"B0 {r['B0_mT']:.1f} mT along +x (angle {r['B0_direction_deg_from_+x']:+.2e} deg), f0 {r['f0_MHz']:.3f} MHz: horizontal")


def plot(res, new) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyArrow, Rectangle

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5.6), dpi=140)
    # cross-section
    a1.add_patch(Circle((0, 0), g.BORE_R, fill=False, ls="--", ec="0.5", lw=1, label="11.0 mm bore circle"))
    yf, xf = g.Y_FLAT, g.X_FLAT
    th = np.linspace(0, 2 * np.pi, 721)
    x, y = g.BORE_R * np.cos(th), g.BORE_R * np.sin(th)
    a1.plot(np.clip(x, -xf, xf), np.clip(y, -yf, yf), "k", lw=1.6, label="printed bore (circle with flats)")
    for sy in (+1, -1):
        y0 = sy * (g.COIL_H / 2 + g.SOLDER)
        a1.add_patch(Rectangle((-g.PADDLE_HALF, min(y0, y0 + sy * g.BOARD_T)), 2 * g.PADDLE_HALF, g.BOARD_T, fc="tab:green", alpha=0.7))
    a1.add_patch(Rectangle((-g.COIL_X, -g.COIL_H / 2), g.COIL_W, g.COIL_H, fc="tab:orange", alpha=0.35, label="2929SQ coil + boards"))
    a1.add_patch(Circle((0, 0), g.TUBE_OD / 2, fill=False, ec="tab:blue", lw=1.2, label="5 mm NMR tube"))
    for b in new:
        x0, y0, x1, y1 = g.pocket_box(b)
        a1.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="none", ec="k", lw=0.8))
        a1.add_patch(Rectangle((b.cx - g.BAR_W / 2, b.cy - g.BAR_W / 2), g.BAR_W, g.BAR_W, fc="0.75", ec="0.3"))
        a1.add_patch(FancyArrow(b.cx - 2.2 * b.mx, b.cy - 2.2 * b.my, 4.4 * b.mx, 4.4 * b.my, width=0.5, head_width=1.6,
                                head_length=1.2, length_includes_head=True, color="tab:red"))
    a1.add_patch(FancyArrow(-1.6, 0, 3.2, 0, width=0.25, head_width=0.9, head_length=0.8, length_includes_head=True, color="tab:purple"))
    a1.text(0, 0.7, "B0", color="tab:purple", ha="center", fontsize=9)
    a1.set_aspect("equal"); a1.set_xlim(-14, 14); a1.set_ylim(-14, 14)
    wr = g.wall_report()
    a1.set_title(f"Holder cross-section: bore-side walls {wr['wall_in_top_bottom_mm']:.2f} / {wr['wall_in_sides_mm']:.2f} mm, web {wr['web_between_pockets_mm']:.2f} mm")
    a1.set_xlabel("x (mm, horizontal)"); a1.set_ylabel("y (mm, vertical)"); a1.legend(fontsize=7, loc="lower left"); a1.grid(alpha=0.2)
    # on-axis
    for k, lab in (("rev2_all_at_8p675", "rev 2: all bars at 8.675 mm"), ("rev3_holder", f"rev 3 holder: all four bars at {g.R_C:.3f} mm")):
        p = res[k]
        a2.plot(p["z_mm"], p["Bz_profile_mT"], lw=1.8, label=f"{lab}: {p['B0_mT']:.1f} mT, {p['f0_MHz']:.2f} MHz")
    a2.axvspan(-2.5, 2.5, color="tab:blue", alpha=0.08, label="5 mm sample")
    a2.set_xlabel("z (mm, along the bore)"); a2.set_ylabel("|B0| on axis (mT)"); a2.grid(alpha=0.3); a2.legend(fontsize=8)
    a2.set_title("On-axis field")
    fig.tight_layout()
    fig.savefig(HERE.parent / "results" / "magnet_holder_b0.png")


if __name__ == "__main__":
    main()
