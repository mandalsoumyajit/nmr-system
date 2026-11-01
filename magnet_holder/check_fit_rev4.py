"""Checks on the rev-4 holder (geometry_rev4.py, build_holder_rev4.py).  Exits non-zero on any failure.

    python magnet_holder\\check_fit_rev4.py

* the bars are where the field was computed: R_AX and R_DG equal model_octet_axial.py's
  RECOMMENDED ring, and a seated nominal bar sits there;
* every bar, seated, at nominal width and at both ends of BAR_W_RANGE, overlaps neither the body
  nor the end plates; 0.02 mm further into its seat it does (the seat really holds it);
* the gradient stack's envelope (the slot less 0.15 mm, from 1 mm inside the far end to past the
  near plate), the rev-3 probe boards, the 2929SQ coil and the 5 mm tube clear the body and both
  plates;
* every screw hole (at thread major diameter) keeps MIN_WEB of aluminium from every other cavity;
  every pocket keeps WALL_POCKET from its neighbours and WALL_BORE from the bore;
* the feet (lugs on the end plates): the body's bottom at the axis height and nothing else as low
  (plates and lugs FOOT_LIFT above it); the lugs clear of the body and below the heater films;
  plastic round each screw hole, each socket head clear of every part (1 mm closer it is not);
* the thermostat: the NTC's hole is the thermal model's best site, keeps SENSOR_WEB from every
  cavity and face (0.1 mm toward the -y pocket it does not), and an NTC passes from its bottom out
  through the near plate's slot; each plate still retains every bar along z; the heater films fit
  the x faces' flats;
* the slit breaks the ring: a section through the body has seven closed pockets, not nine cavities;
* each diagonal bar's clamps resist its twist (the force model's full ring and the worst stage of
  filling, with a safety factor of 2 on the torque): the force they need, and that they push the
  right way (a clamp at the wrong end of the face must FAIL the same test);
* and, so that the checks can fail: a bar 0.2 mm too wide, and a stack 0.05 mm bigger than the
  slot, overlap.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from build123d import Box, Cylinder, Pos, Rot, extrude

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from magnet_holder import geometry as g3  # noqa: E402
from magnet_holder import geometry_rev4 as g  # noqa: E402
from magnet_holder.build_holder_rev4 import _through, bore_profile, build_body, build_plate, hole, sensor_hole  # noqa: E402
from build123d import Circle, Polygon, Rectangle  # noqa: E402

TOL = 1e-3          # mm^3
MIN_WEB = 0.8       # mm of aluminium between a screw hole and any other cavity
WALL_POCKET = 1.5   # between neighbouring pockets (the field model's holder limit)
WALL_BORE = 0.9
SF = 2.0            # on the diagonal bars' torque
RESULTS = HERE.parent / "results"


def overlap(a, b) -> float:
    try:
        return (a & b).volume
    except Exception:
        return 0.0


def bar_solid(b: g.Bar, shrink: float = 0.002, dx: float = 0.0, dy: float = 0.0):
    w = b.w - 2 * shrink
    return Pos(b.cx + dx, b.cy + dy, 0.0) * Box(w, w, g.BAR_L - 2 * shrink)


def clamp_force(k: int, F: tuple[float, float], tau: float, contacts: list[tuple[float, float]]) -> tuple[float, bool]:
    """Total clamp force (N) diagonal bar k needs so that SF x its torque cannot rotate it off its
    datum corner, with the clamps at `contacts` pushing it onto its inner-x datum; and whether
    clamps there can hold it at all (False: they push the wrong way).  Friction is ignored."""
    b = g.bar(k)
    sx, sy = math.copysign(1, b.cx), math.copysign(1, b.cy)
    h = b.w / 2
    s = math.copysign(1, tau)
    face_x = [(b.cx - sx * h, b.cy + t * h) for t in (-1, 1)]            # inner-x face (on its datum wall)
    face_y = [(b.cx + t * h, b.cy + sy * h) for t in (-1, 1)]            # outer-y face (on its datum wall)
    corners = [(b.cx + i * h, b.cy + j * h) for i in (-1, 1) for j in (-1, 1)]
    for px, py in corners:                                               # the corner it can pivot on, turning with tau
        ok = all(sx * (-s * (qy - py)) >= -1e-12 for qx, qy in face_x) and \
             all(sy * (s * (qx - px)) <= 1e-12 for qx, qy in face_y)
        if ok:
            break
    else:
        raise RuntimeError("no pivot")
    cross = lambda ax, ay, bx, by: ax * by - ay * bx
    m_drive = s * (SF * tau + cross(b.cx - px, b.cy - py, F[0], F[1]))   # > 0: it would turn
    lever = sum(s * cross(qx - px, qy - py, -sx, 0.0) for qx, qy in contacts) / len(contacts)   # per newton of clamp
    if m_drive <= 0:
        return 0.0, True
    if lever >= 0:
        return math.inf, False
    return m_drive / -lever, True


def main() -> int:
    rows, bad = [], []

    def record(name: str, ok: bool, detail: str = ""):
        rows.append((name, ok, detail))
        if not ok:
            bad.append(name)

    # 1. the field model's ring
    ax = json.loads((RESULTS / "magnet_octet_axial.json").read_text(encoding="utf-8"))
    rec = None
    for line in (HERE / "model_octet_axial.py").read_text(encoding="ascii").splitlines():
        if line.startswith("RECOMMENDED = "):
            rec = line.split("=")[1].split("#")[0].strip().strip('"')
    ring = ax["by_f0"][rec]
    record("R_AX = the field model's r_ax", abs(ring["r_ax_mm"] - g.R_AX) < 1e-9, f"{ring['r_ax_mm']} vs {g.R_AX}")
    record("R_DG = the field model's r_dg", abs(ring["r_dg_mm"] - g.R_DG) < 1e-9, f"{ring['r_dg_mm']} vs {g.R_DG}")
    for b in g.bars():
        r = math.hypot(b.cx, b.cy)
        want = g.R_AX if b.axial else g.R_DG
        record(f"seated nominal bar {b.name} at the field model's radius", abs(r - want) < 1e-9, f"{r:.6f} mm")

    body = build_body()
    far, near = build_plate(True), build_plate(False)
    parts = {"body": body, "far plate": far, "near plate": near}

    def clear(name: str, solid, expect_zero: bool = True):
        v = sum(overlap(p, solid) for p in parts.values())
        record(name, (v <= TOL) == expect_zero, f"overlap {v:.4f} mm3")

    # 2. bars
    for w in (g.BAR_W_RANGE[0], g.BAR_W, g.BAR_W_RANGE[1]):
        for b in g.bars(w):
            clear(f"bar {b.name} w={w:.2f} seated", bar_solid(b))
            if b.axial:
                r = math.hypot(b.cx, b.cy)
                into = 0.02 if b.k in g.OUTER_SEAT else -0.02          # toward its floor
                clear(f"bar {b.name} w={w:.2f} 0.02 mm past its seat MUST touch",
                      bar_solid(b, 0.0, into * b.cx / r, into * b.cy / r), expect_zero=False)
            else:
                sx, sy = math.copysign(1, b.cx), math.copysign(1, b.cy)
                clear(f"bar {b.name} w={w:.2f} 0.02 mm past its x datum MUST touch",
                      bar_solid(b, 0.0, -sx * 0.02, 0.0), expect_zero=False)
                clear(f"bar {b.name} w={w:.2f} 0.02 mm past its y datum MUST touch",
                      bar_solid(b, 0.0, 0.0, sy * 0.02), expect_zero=False)
    wide = g.Bar("+x", 0, g.R_AX, 0.0, 1.0, 0.0, 2 * g.POCKET_H + 0.2)
    clear("TOO-WIDE bar MUST overlap", bar_solid(wide), expect_zero=False)

    # 3. probe stack, coil, tube
    tip = -g3.X_TIP_FROM_CENTRE
    z_end = g.Z1 + g.PLATE_T + 5.0
    for sy in (1, -1):
        yc = sy * (g3.STACK_Y - g3.BOARD_T / 2)
        clear(f"{'aux' if sy > 0 else 'main'} board, tip to past the near plate",
              Pos(0, yc, (tip + z_end) / 2) * Box(2 * g3.PADDLE_HALF - 0.004, g3.BOARD_T - 0.004, z_end - tip))
    clear("2929SQ coil", Box(g3.COIL_W - 0.004, g3.COIL_H - 0.004, 10.29))
    z_stack = g.Z0 + 1.0
    clear("gradient stack envelope (the slot less 0.15 mm), far end to past the near plate",
          Pos(0, 0, z_stack) * extrude(bore_profile(-0.15), z_end - z_stack))
    clear("stack 0.05 mm bigger than the slot MUST overlap", Pos(0, 0, z_stack) * extrude(bore_profile(0.05), z_end - z_stack),
          expect_zero=False)
    z_a = g.Z0 - g.PLATE_T - 5.0
    clear("5 mm NMR tube through the far plate and the bore",
          Pos(0, 0, (z_a + z_end) / 2) * Cylinder(g3.TUBE_OD / 2, z_end - z_a))

    # 4. webs
    cav = {f"pocket {g.NAMES[k]}": _through(Polygon(*g.pocket(k), align=None)) for k in range(8)}
    for k in (1, 3, 5, 7):
        x, y, r = g.relief(k)
        cav[f"pocket {g.NAMES[k]}"] = cav[f"pocket {g.NAMES[k]}"] + _through(Pos(x, y) * Circle(r))
    cav["bore"] = _through(bore_profile())
    for i, (x0, y0, x1, y1) in enumerate(g.slit_rects()):
        cav[f"slit {i}"] = _through(Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0))
    for k in range(8):
        a = cav[f"pocket {g.NAMES[k]}"]
        for kk in ((k + 1) % 8,):
            d = a.distance_to(cav[f"pocket {g.NAMES[kk]}"])
            record(f"wall {g.NAMES[k]} | {g.NAMES[kk]} >= {WALL_POCKET}", d >= WALL_POCKET - 1e-6, f"{d:.3f} mm")
        d = a.distance_to(cav["bore"])
        record(f"wall {g.NAMES[k]} | bore >= {WALL_BORE}", d >= WALL_BORE - 1e-6, f"{d:.3f} mm")
        if k % 2 == 0:
            if k in g.OUTER_SEAT:
                d = g.S - g.FLOOR_OUT_R
                record(f"outer wall behind {g.NAMES[k]} (its seat) >= 4.0", d >= 4.0, f"{d:.3f} mm")
            else:
                d = g.S - (g.FLOOR_R + 2 * g.POCKET_H + g.DEPTH_EXTRA)
                record(f"outer wall behind {g.NAMES[k]} >= 4.0 (thread length)", d >= 4.0, f"{d:.3f} mm")
    holes = []
    for s in g.screws():
        reach = abs(s.x) if abs(s.dx) > 0.5 else abs(s.y)
        own = s.name.split()[0]
        hl = hole(s.x, s.y, s.z, s.dx, s.dy, 0.0, g.MAJOR_D[s.tap_d], g.S - reach, start_out=g.S - reach)
        holes.append((s, hl))
        for name, c in cav.items():
            if name == f"pocket {own}":
                continue
            d = hl.distance_to(c)
            if d < 3.0:
                record(f"{s.name} z={s.z:+.0f} | {name} >= {MIN_WEB}", d >= MIN_WEB - 1e-6, f"{d:.3f} mm")
    for (s1, h1), (s2, h2) in [(a, b) for i, a in enumerate(holes) for b in holes[i + 1:]]:
        d = h1.distance_to(h2)
        if d < 3.0:
            record(f"{s1.name} z={s1.z:+.0f} | {s2.name} z={s2.z:+.0f} >= {MIN_WEB}", d >= MIN_WEB - 1e-6, f"{d:.3f} mm")

    # 4a. the feet, lugs on the end plates: only the aluminium touches the base plate, at the axis
    # height; the lugs clear the body and the heater films; each screw's hole has plastic round it and
    # its head clears every part
    bb = body.bounding_box()
    record("body: bottom face at the axis height below the axis, no wider than its profile",
           abs(bb.min.Y + g.AXIS_HEIGHT) < 1e-6 and abs(bb.max.X - g.S) < 1e-6, f"y {bb.min.Y:.3f}, x {bb.max.X:.3f} mm")
    lug_top = -g.S + g.FOOT_LIFT + g.FOOT_H
    record("lugs below the heater films", lug_top <= -g.HEATER_FILM[0] / 2, f"top {lug_top:.2f} mm")
    for plate, pn in ((near, "near"), (far, "far")):
        pb = plate.bounding_box()
        lift = pb.min.Y - bb.min.Y
        record(f"{pn} plate and its lugs {g.FOOT_LIFT} mm above the body's bottom (only the aluminium sits on the base)",
               abs(lift - g.FOOT_LIFT) < 1e-6, f"{lift:.3f} mm")
        v = overlap(body, plate)
        record(f"body clear of the {pn} plate and its lugs", v <= TOL, f"overlap {v:.4f} mm3")

    def head(x: float, z: float):
        d, hh = g.M3_HEAD
        return Pos(x, lug_top + hh / 2 + 0.001, z) * Rot(90, 0, 0) * Cylinder(d / 2, hh)

    za, zb = g.foot_span()
    for x, z in g.foot_holes():
        edge = min(g.FOOT_W - (abs(x) - g.S), abs(x) - g.S - g.FOOT_GAP, abs(z) - za, zb - abs(z)) - g.FOOT_HOLE_D / 2
        record(f"foot hole x={x:+.1f} z={z:+.1f}: >= 1.5 mm of lug round it", edge >= 1.5, f"{edge:.2f} mm")
        v = sum(overlap(p, head(x, z)) for p in parts.values())
        record(f"foot screw x={x:+.1f} z={z:+.1f}: socket head clears every part", v <= TOL, f"overlap {v:.4f} mm3")
    x, z = g.foot_holes()[0]
    v = overlap(body, head(x - 1.0, z))
    record("a foot screw 1 mm closer to the body: its head MUST hit the x face", v > TOL, f"overlap {v:.4f} mm3")

    # 4b. the thermostat: the NTC's hole where the thermal model put it, its webs, its way out through
    # the near plate, the plates still retaining the bars, and the heater films on the x faces' flats
    th = json.loads((RESULTS / "magnet_octet_thermostat.json").read_text(encoding="utf-8"))
    best = th["steady"]["heaters"]["both x faces"]["sites"]["best hole"]
    sx_, sy_ = g.SENSOR_XY
    record("sensor hole = the thermostat model's best hole", abs(best["x_mm"] - sx_) < 0.005 and abs(best["y_mm"] - sy_) < 0.005,
           f"({best['x_mm']:.2f}, {best['y_mm']:.2f}) vs ({sx_}, {sy_})")
    others = dict(cav)
    others.update({f"{s.name} z={s.z:+.0f}": hl for s, hl in holes})
    a_ = g.PLATE_SCREW[0]
    others.update({f"end-plate M2 ({sx * a_:+.1f}, {sy * a_:+.1f})": hole(sx * a_, sy * a_, g.Z1, 0.0, 0.0, -1.0, 2.0, g.PLATE_TAP_DEPTH)
                   for sx in (1, -1) for sy in (1, -1)})

    def sensor_web(dx: float = 0.0, dy: float = 0.0) -> tuple[float, str]:
        hs = sensor_hole(dx, dy)
        d, near_ = min((hs.distance_to(c), n) for n, c in others.items())
        outer = min(g.S - abs(sx_ + dx), g.S - abs(sy_ + dy)) - g.SENSOR_D / 2
        return (d, near_) if d < outer else (outer, "outer face")

    d, near_ = sensor_web()
    record(f"sensor hole >= {g.SENSOR_WEB} from every cavity and face", d >= g.SENSOR_WEB - 1e-6, f"{d:.3f} mm ({near_})")
    # control: the same hole moved toward its nearest cavity until the web is 0.05 mm under the limit
    p_h, p_c = sensor_hole().closest_points(others[near_]) if near_ in others else (None, None)
    if p_h is not None:
        u = (p_c - p_h).normalized()
        step = d - g.SENSOR_WEB + 0.05
        d2, near2 = sensor_web(step * u.X, step * u.Y)
        record(f"sensor hole {step:.2f} mm toward the {near_} MUST be too thin", d2 < g.SENSOR_WEB, f"{d2:.3f} mm ({near2})")
    z_bot = g.Z1 - g.SENSOR_DEPTH
    ntc = Pos(sx_, sy_, (z_bot + z_end) / 2 + 0.001) * Cylinder(g.SENSOR_D / 2 - 0.002, z_end - z_bot - 0.002)
    clear("NTC (3 mm) from the hole's bottom out through the near plate's slot", ntc)
    clear("NTC 0.5 mm past the hole's bottom MUST overlap", Pos(0, 0, -0.5) * ntc, expect_zero=False)
    for b in g.bars():
        for plate, dz, pn in ((near, 1.0, "near"), (far, -1.0, "far")):
            v = overlap(plate, Pos(0, 0, dz * (g.AXIAL_GAP + 0.02)) * bar_solid(b))
            record(f"bar {b.name} {g.AXIAL_GAP + 0.02:.2f} mm toward the {pn} plate MUST touch it", v > TOL, f"overlap {v:.4f} mm3")
    flat = 2 * (g.S - g.BODY_FILLET)
    record(f"heater film {g.HEATER_FILM[0]:.0f} x {g.HEATER_FILM[1]:.0f} mm on the x faces' flat ({flat:.2f} x {g.BODY_L:.1f})",
           g.HEATER_FILM[0] <= flat and g.HEATER_FILM[1] <= g.BODY_L)

    # 5. the slit breaks the ring: count the closed cavities in a section between the screw rows
    slab = body & (Pos(0, 0, 6.0) * Box(60, 60, 0.02))
    top = slab.faces().sort_by(lambda f: f.center().Z)[-1]
    n_in = len(top.inner_wires())
    record("section at z = 6: seven closed pockets (bore and +x pocket open to the outside)", n_in == 7, f"{n_in} inner wires")

    # 6. the diagonal bars' clamps
    forces = json.loads((RESULTS / "magnet_octet_forces.json").read_text(encoding="utf-8"))
    need = {}
    for k in (1, 3, 5, 7):
        nm = g.NAMES[k]
        cases = [forces["full_ring"][nm]] + [st["forces"][nm] for st in forces["stages"] if nm in st["forces"]]
        contacts = [s.contact for s in g.screws() if s.name.startswith(nm + " clamp")]
        worst = 0.0
        for c in cases:
            f, ok = clamp_force(k, (c["Fx_N"], c["Fy_N"]), c["torque_about_axis_Nmm"], contacts)
            record(f"{nm} clamps push the right way", ok)
            worst = max(worst, f)
        need[nm] = worst
        n = len(contacts)
        record(f"{nm}: clamps need {worst:.0f} N in all ({worst / n:.0f} N each of {n}) for SF {SF}", worst < 3 * 60.0,
               "<= 60 N per clamp")
        # for information: the same clamps at the other end of the face (shorter lever)
        b = g.bar(k)
        sy = math.copysign(1, b.cy)
        c0 = (cases[0]["Fx_N"], cases[0]["Fy_N"]), cases[0]["torque_about_axis_Nmm"]
        other = [(cx, b.cy + sy * (b.w / 2 - g.DG_CLAMP_INSET)) for cx, _ in contacts]
        f_o, _ = clamp_force(k, *c0, other)
        record(f"{nm}: (clamps at the outer-y end instead would need {f_o:.0f} N, full ring)", True)
        # the check must be able to fail: clamps in line with the pivot corner have no lever
        line = [(cx, b.cy + sy * b.w / 2) for cx, _ in contacts]
        f_l, ok_l = clamp_force(k, *c0, line)
        record(f"{nm}: clamps in line with the pivot corner MUST fail", not ok_l, f"{f_l} N")

    for name, ok, detail in rows:
        print(f"{'ok  ' if ok else 'FAIL'}  {name:78s} {detail}")
    print("diagonal clamp force needed (total, SF 2):", {k: round(v, 1) for k, v in need.items()})
    if bad:
        print("FAILED:", bad)
        return 1
    print("all checks pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
