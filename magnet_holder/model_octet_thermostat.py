"""A thermostat for the eight-bar magnet: where the sensor goes, which sensor, and the loop.

    python magnet_holder/model_octet_thermostat.py

The magnet is held a few kelvin above the room by a film heater on the aluminium body, read by a
sensor in the body and closed by the host software through the AD3: the sensor's converter on
SPI on free DIO lines, read between scans; the heater switched by a DIO line through a MOSFET
from its own supply, its state changed only between scans.  Everything thermal is
model_octet_thermal.py's z = 0 conduction section (0.1 mm grid), with the end faces' loss added
so that the section's total conductance is the lumped model's.

1. STEADY STATE.  The rise everywhere per watt of gradient (in at the bore's board flats) and per
   watt of heater (in at an outer face).  A thermostat holds its sensor s fixed, so the bars'
   mean temperature then moves by
       dT_bars / dP_grad = R_g(bars) - R_h(bars) R_g(s) / R_h(s)        (K per W of gradient)
       dT_bars / dT_room = 1 - R_h(bars) / R_h(s)                       (K per K of room)
   both zero for a sensor that sees the two sources in the bars' proportion.  Mapped over the
   aluminium, and evaluated where a sensor can go: a 3 mm blind hole 10 mm deep from an end face,
   clear of every pocket, the slit, the end plates' tapped holes and the diagonal clamps (the
   only cross holes that deep).  Also each heater layout's bar-to-bar spread at its operating
   power and what that does to the water spread.
2. TRANSIENT.  The same section stepped in time (implicit Euler; 5 s steps for the first 15 min,
   then 60 s, interpolated onto 5 s) once per input -- heater, gradient, room -- recording the
   sensor sites and the bars.  The loops are then simulated by convolution with those step
   responses, exact for this linear plant, so every sensor and controller costs nothing more.
3. A DAY: an imaging run (0.39 W of gradient, 4 A for 5 ms every 100 ms, for 2 h); the room
   rising 2 K over 30 min; a CPMG run reading out in every echo (1.6 W for 20 min), more than the
   heater's headroom.  Cases: no thermostat (heater fixed); PI on the sensor; PI plus feedforward
   (the heater gives up the gradient's average power, which the sequence knows in advance); and
   that plus a slow outer loop that trims the sensor's set point from f0, measured once a minute.
   Each for four sensors (their numbers are ASSUMED from datasheet-typical values: see SENSORS).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import model_long_rods as mlr  # noqa: E402
import model_octet_thermal as th  # noqa: E402
from magnet_holder import geometry_rev4 as g  # noqa: E402

RESULTS = HERE.parent / "results"
OUT = RESULTS / "magnet_octet_thermostat.json"
PNG = RESULTS / "magnet_octet_thermostat.png"
# f0 per kelvin of the whole magnet, from model_octet_thermal.py (aluminium: Br, bars and body)
K_F = json.loads((RESULTS / "magnet_octet_thermal.json").read_text())["uniform"]["cases"]["aluminium, all"]["df0_kHz_per_K"]

L = g.BODY_L * 1e-3
RHO_C_AIR = 1.2e3                         # J/m^3 K
SET_ABOVE_ROOM = 5.0                      # K, sensor set point over the room
P_MAX = 4.0                               # W: 12 V into a 36 ohm film; warms the magnet 5 K in minutes, not an hour
HEATER_HALF = 15.0                        # mm: a 30 x 50 mm film on each face it covers
HEATERS = {"top face": ((1, 0),), "top and bottom faces": ((1, 0), (-1, 0)), "both x faces": ((0, 1), (0, -1))}
# the layout the loop is simulated with: symmetric (a top-face film alone spreads the bars ten times
# more), and the x faces touch nothing (the bottom face sits on the base plate)
HEATER = "both x faces"
HOLE_R, HOLE_WEB = 1.5, 0.7               # mm: sensor hole radius, least metal round it
DT = 5.0                                  # s, the loop's step
T_END = 7 * 3600.0
F0_EVERY = 60.0                           # s, an f0 reading for the outer loop
F0_SIGMA_HZ = 20.0                        # ASSUMED: one short FID's line centre
TAU_OUTER = 900.0                         # s, the outer loop's integration time
TAU_C = 120.0                             # s, SIMC closed-loop time constant for the PI
RNG_SEED = 1

# Per reading, one a second (the loop averages five).  room_K_per_K: the reading's error per kelvin
# of room change at the converter (cold junction, reference resistor).  ALL ASSUMED, datasheet-typical.
SENSORS = {
    "type-T thermocouple + MAX31856": {"sigma_K": 0.02, "lsb_K": 1 / 128, "room_K_per_K": 0.03, "lag_s": 3.0,
                                       "note": "copper/constantan (type K's alumel is ferromagnetic); the cold "
                                               "junction is the converter's own die sensor"},
    "PT1000 + MAX31865": {"sigma_K": 0.005, "lsb_K": 1 / 32, "room_K_per_K": 0.0026, "lag_s": 3.0,
                          "note": "15-bit ratio to a 4 k reference: 0.031 K steps; 10 ppm/K reference"},
    "10 k NTC + 24-bit ADC (ADS1220)": {"sigma_K": 0.0005, "lsb_K": 0.0, "room_K_per_K": 0.0003, "lag_s": 3.0,
                                        "note": "glass bead, -4.4 %/K, ratiometric half-bridge with a "
                                                "5 ppm/K resistor"},
}
SENSOR_BEST = "10 k NTC + 24-bit ADC (ADS1220)"


# ------------------------------------------------------------------ the section
def heater_source(s: dict, faces) -> np.ndarray:
    """Per-cell share (sums to 1) of the heater's power, a film HEATER_HALF either side of the
    face's centre line on each face listed as its outward (di, dj)."""
    o = s["outer"]
    w = np.zeros(len(o))
    for di, dj in faces:
        on = (o[:, 3] == di) & (o[:, 4] == dj)
        along = o[:, 1] if di != 0 else o[:, 2]
        w += (on & (np.abs(along) <= HEATER_HALF)).astype(float)
    b = np.zeros(s["A"].shape[0])
    np.add.at(b, o[:, 0].astype(int), w / w.sum())
    return b


def sites(s: dict) -> dict:
    """Sensor sites a 3 mm hole from an end face can take, and a few named ones."""
    X, Y, mat = s["X"], s["Y"], s["mat"]
    h = s["h"]
    al = mat == 1
    r = int(math.ceil((HOLE_R + HOLE_WEB) / h))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    disk = (xx * xx + yy * yy) * h * h <= (HOLE_R + HOLE_WEB) ** 2
    # a cell can host the hole if every cell of the disk round it is aluminium
    pad = np.pad(al, r, constant_values=False)
    ok = np.ones_like(al)
    for di, dj in zip(*np.nonzero(disk)):
        ok &= pad[di:di + al.shape[0], dj:dj + al.shape[1]]
    for sx in (1, -1):                                   # the end plates' tapped M2 holes, 6 mm deep
        for sy in (1, -1):
            ok &= np.hypot(X - sx * g.PLATE_SCREW[0], Y - sy * g.PLATE_SCREW[0]) > 1.0 + HOLE_R + HOLE_WEB
    for c in g.screws():                                 # the diagonal clamps reach z = 15 +- 2.5
        if "clamp" not in c.name:
            continue
        rad = g.MAJOR_D[c.tap_d] / 2 + HOLE_R + HOLE_WEB
        span = (np.sign(X) == -c.dx) & (np.abs(X) >= abs(c.x) - rad)
        ok &= ~(span & (np.abs(Y - c.y) < rad))
    return {"ok": ok}


def mean_at(s: dict, T: np.ndarray, x: float, y: float, rad: float = HOLE_R) -> float:
    m = s["solid"] & (np.hypot(s["X"] - x, s["Y"] - y) <= rad)
    return float(T[s["idx"][m]].mean())


def field(s: dict, T: np.ndarray) -> np.ndarray:
    f = np.full(s["mat"].shape, np.nan)
    f[s["solid"]] = T
    return f


# ------------------------------------------------------------------ step responses
def step_responses(s: dict, inputs: dict, probes: dict) -> dict:
    """Response of each probe (cell-index array -> mean) to a unit step of each input (a right-hand
    side, W/m per W or W/m K per K), on the DT grid to T_END."""
    mat = s["mat"][s["solid"]]
    hm = s["h"] * 1e-3
    C = np.where(mat == 1, th.RHO_C["Al"], np.where(mat >= 2, th.RHO_C["NdFeB"], RHO_C_AIR)) * hm * hm
    A = s["A"].tocsc()
    sched = [(5.0, 900.0), (60.0, T_END)]
    t_grid = np.arange(0.0, T_END + DT / 2, DT)
    out = {}
    for name, b in inputs.items():
        x = np.zeros(A.shape[0])
        ts, ys = [0.0], [np.zeros(len(probes))]
        t = 0.0
        for dt, t_to in sched:
            lu = spla.splu((sp.diags(C / dt) + A).tocsc())
            while t < t_to - 1e-9:
                x = lu.solve(C / dt * x + b)
                t += dt
                ts.append(t)
                ys.append(np.array([x[p].mean() for p in probes.values()]))
        ys = np.array(ys)
        out[name] = {pn: np.interp(t_grid, ts, ys[:, i]) for i, pn in enumerate(probes)}
        print(f"  step response to {name}: done", flush=True)
    return out


def fopdt(t: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Gain, time constant and dead time from a step response (tangent-free two-point fit)."""
    K = y[-1]
    t28, t63 = np.interp(0.283 * K, y, t), np.interp(0.632 * K, y, t)
    tau = 1.5 * (t63 - t28)
    return K, tau, max(t63 - tau, DT)


# ------------------------------------------------------------------ the loop
def simulate(R: dict, site: str, sensor: dict | None, mode: str, p0: float, kp: float, ti: float, seed: int = RNG_SEED):
    """One day.  mode: 'open' (heater fixed at p0), 'pi', 'pi+ff', 'pi+ff+f0'.  Returns traces."""
    rng = np.random.default_rng(seed)
    t = np.arange(0.0, T_END + DT / 2, DT)
    n = len(t)
    pg = np.where((t >= 3600) & (t < 3 * 3600), 0.39, 0.0) + np.where((t >= 5.5 * 3600) & (t < 5.5 * 3600 + 1200), 1.6, 0.0)
    room = np.clip((t - 4 * 3600) / 1800, 0, 1) * 2.0
    imp = {k: {p: np.diff(v[p], prepend=0.0) for p in (site, "bars")} for k, v in R.items()}

    def conv(u, key, probe):                     # y[k] = sum_{m<k} h[k-m] u[m]
        return np.concatenate([[0.0], np.convolve(u, imp[key][probe][1:])[:n - 1]])

    base_s = conv(pg, "gradient", site) + conv(room, "room", site)
    base_b = conv(pg, "gradient", "bars") + conv(room, "room", "bars")
    hs, hb = imp["heater"][site], imp["heater"]["bars"]
    du = np.zeros(n)                              # heater power minus p0
    ys, yb, meas = np.zeros(n), np.zeros(n), np.zeros(n)
    setp, integ, filt, f0_trim = 0.0, 0.0, 0.0, 0.0
    a_lag = 1 - math.exp(-DT / sensor["lag_s"]) if sensor else 1.0
    for k in range(n):
        ys[k] = base_s[k] + (hs[1:k + 1][::-1] @ du[:k] if k else 0.0)
        yb[k] = base_b[k] + (hb[1:k + 1][::-1] @ du[:k] if k else 0.0)
        if mode == "open":
            continue
        filt += a_lag * (ys[k] - filt)
        r = filt + rng.normal(0, sensor["sigma_K"] / math.sqrt(DT)) + sensor["room_K_per_K"] * room[k]
        if sensor["lsb_K"] > 0:
            r = sensor["lsb_K"] * round(r / sensor["lsb_K"])
        meas[k] = r
        held = k == 0 or 0.0 < p0 + du[k - 1] < P_MAX           # the outer loop waits while the heater is at a limit
        if mode == "pi+ff+f0" and k % int(F0_EVERY / DT) == 0 and k > 0 and held:
            f0 = K_F * yb[k] + rng.normal(0, F0_SIGMA_HZ * 1e-3)
            f0_trim -= F0_EVERY / TAU_OUTER * (f0 / K_F)
        e = setp + f0_trim - r
        ff = -pg[k] if mode in ("pi+ff", "pi+ff+f0") else 0.0
        inc = kp * DT / ti * e
        p = p0 + kp * e + integ + inc + ff
        if 0.0 <= p <= P_MAX:                    # conditional integration: no wind-up at the limits
            integ += inc
        du[k] = min(max(p0 + kp * e + integ + ff, 0.0), P_MAX) - p0
    if mode == "open":
        du[:] = 0.0
    return {"t_h": t / 3600, "df0_kHz": K_F * yb, "sensor_K": ys, "bars_K": yb, "heater_W": p0 + du,
            "grad_W": pg, "room_K": room, "reading_K": meas}


def metrics(tr: dict) -> dict:
    t, f = tr["t_h"], tr["df0_kHz"]

    def win(a, b):
        return (t >= a) & (t < b)
    quiet = f[win(0.25, 1.0)]
    return {"imaging_max_kHz": float(np.abs(f[win(1, 3.5)]).max()),
            "imaging_end_kHz": float(f[np.searchsorted(t, 3.0) - 1]),
            "room_max_kHz": float(np.abs(f[win(4, 5.5)]).max()),
            "room_end_kHz": float(f[np.searchsorted(t, 5.5) - 1]),
            "cpmg_max_kHz": float(np.abs(f[win(5.5, 7)]).max()),
            "quiet_rms_Hz": float(np.std(quiet) * 1e3),
            "heater_min_W": float(tr["heater_W"].min()), "heater_max_W": float(tr["heater_W"].max())}


# ------------------------------------------------------------------ main
def main() -> None:
    res: dict = {"assumptions": {"K_F_kHz_per_K": K_F, "set_above_room_K": SET_ABOVE_ROOM, "P_max_W": P_MAX,
                                 "heater_film_mm": [2 * HEATER_HALF, g.BODY_L], "sensors": SENSORS,
                                 "f0_sigma_Hz": F0_SIGMA_HZ, "f0_every_s": F0_EVERY, "tau_outer_s": TAU_OUTER,
                                 "tau_c_s": TAU_C, "dt_s": DT}}
    s = th.assemble(th.K_AL, 0.1, ends=True)
    bars = s["mat"][s["solid"]] >= 2
    b_g = th.bore_source(s, "flats") / L
    A = s["A"].tocsc()
    lu = spla.splu(A)
    Rg = lu.solve(b_g)
    bar_cells = [s["mat"][s["solid"]] == 2 + k for k in range(8)]
    st = sites(s)
    ok = st["ok"]
    print(f"K_F {K_F:+.2f} kHz/K; gradient: bars +{Rg[bars].mean():.3f} K/W", flush=True)

    # 1. steady state: each heater layout, the sensor maps, the best sites
    m = mlr.Model(9, 81)
    base = th.field_case(m, th.rods())
    res["steady"] = {"gradient_bars_K_per_W": float(Rg[bars].mean()), "heaters": {}}
    maps = {}
    for hname, faces in HEATERS.items():
        Rh = lu.solve(heater_source(s, faces) / L)
        p0 = SET_ABOVE_ROOM / Rh[bars].mean()                       # roughly: the bars at the set point
        tb = np.array([Rh[c].mean() for c in bar_cells]) * p0
        rs = th.rods(dT_bars=tb, holder_alpha=th.A_AL, dT_holder=np.full(8, tb.mean()), br_tc=True)
        rs_mean = th.rods(dT_bars=np.full(8, tb.mean()), holder_alpha=th.A_AL, dT_holder=np.full(8, tb.mean()), br_tc=True)
        c, c_mean = th.field_case(m, rs), th.field_case(m, rs_mean)
        Fg, Fh = field(s, Rg), field(s, Rh)
        eg =Rg[bars].mean() - Rh[bars].mean() * Fg / Fh            # K per W of gradient, sensor at each cell
        ea = 1 - Rh[bars].mean() / Fh                               # K per K of room
        score = np.abs(K_F) * (np.abs(eg) * 0.39 + np.abs(ea) * 2.0)   # kHz for the day's imaging run + room
        score_ok = np.where(ok, score, np.nan)
        i, j = np.unravel_index(np.nanargmin(score_ok), score_ok.shape)
        named = {"best hole": (float(s["X"][i, j]), float(s["Y"][i, j]))}
        top = (0.0, g.S - 0.6)
        named["top surface, centre"] = top
        named["corner hole (+x+y)"] = (16.2 - 3.4, 16.2)
        named["-y wall hole"] = (0.0, -(g.FLOOR_OUT_R + g.S) / 2)
        sit = {}
        for sn, (x, y) in named.items():
            rad = 0.5 if "surface" in sn else HOLE_R
            Rgs, Rhs = mean_at(s, Rg, x, y, rad), mean_at(s, Rh, x, y, rad)
            e_g = Rg[bars].mean() - Rh[bars].mean() * Rgs / Rhs
            e_a = 1 - Rh[bars].mean() / Rhs
            sit[sn] = {"x_mm": x, "y_mm": y, "fits_a_hole": bool(ok[np.argmin(np.abs(s["Y"][:, 0] - y)),
                                                                     np.argmin(np.abs(s["X"][0] - x))]),
                       "bars_K_per_W_gradient": e_g, "bars_K_per_K_room": e_a,
                       "df0_kHz_per_W_gradient": K_F * e_g, "df0_kHz_per_K_room": K_F * e_a}
        res["steady"]["heaters"][hname] = {
            "bars_K_per_W": float(Rh[bars].mean()), "p_hold_W": p0, "bars_at_hold_K": tb.tolist(),
            "bar_spread_K": float(tb.max() - tb.min()),
            "dwater_pp_ppm_vs_uniform": c["water_pp_ppm"] - c_mean["water_pp_ppm"],
            "df0_kHz_at_hold": (c["f0_MHz"] - base["f0_MHz"]) * 1e3, "sites": sit}
        maps[hname] = (eg, ea, ok)
        print(f"{hname:22s}: bars {Rh[bars].mean():.3f} K/W, hold {p0:.3f} W, bar spread {tb.max() - tb.min():.4f} K "
              f"-> water {c['water_pp_ppm'] - c_mean['water_pp_ppm']:+.1f} ppm vs uniform", flush=True)
        for sn, v in sit.items():
            print(f"    sensor {sn:22s} ({v['x_mm']:+6.2f},{v['y_mm']:+6.2f}) hole {'yes' if v['fits_a_hole'] else 'no '}: "
                  f"{v['df0_kHz_per_W_gradient']:+7.3f} kHz per W gradient, {v['df0_kHz_per_K_room']:+7.3f} kHz per K room",
                  flush=True)

    # 2. step responses with the chosen heater
    hs = res["steady"]["heaters"][HEATER]
    probe_sites = {sn: v for sn, v in hs["sites"].items()}
    probes = {"bars": np.nonzero(bars)[0]}
    for sn, v in probe_sites.items():
        rad = 0.5 if "surface" in sn else HOLE_R
        probes[sn] = s["idx"][s["solid"] & (np.hypot(s["X"] - v["x_mm"], s["Y"] - v["y_mm"]) <= rad)]
    print("transient:", flush=True)
    R = step_responses(s, {"heater": heater_source(s, HEATERS[HEATER]) / L, "gradient": b_g, "room": s["g_amb"]}, probes)
    t = np.arange(0.0, T_END + DT / 2, DT)

    # 3. the loop, for each sensor at the best hole (and the surface site with the best sensor)
    site = "best hole"
    K, tau, theta = fopdt(t, R["heater"][site])
    kp = tau / (K * (TAU_C + theta))
    ti = min(tau, 4 * (TAU_C + theta))
    p0 = SET_ABOVE_ROOM / K
    res["loop"] = {"plant": {"K_K_per_W": K, "tau_s": tau, "dead_s": theta}, "kp_W_per_K": kp, "ti_s": ti,
                   "p_hold_W": p0, "headroom_W": p0, "cases": {}}
    print(f"plant heater->sensor: {K:.2f} K/W, tau {tau:.0f} s, dead {theta:.0f} s; PI kp {kp:.2f} W/K, ti {ti:.0f} s; "
          f"hold {p0:.3f} W", flush=True)
    traces = {}
    runs = [("no thermostat", site, None, "open")]
    for sname, sens in SENSORS.items():
        for mode in ("pi", "pi+ff", "pi+ff+f0"):
            runs.append((f"{sname} | {mode}", site, sens, mode))
    runs.append((f"{SENSOR_BEST} | pi+ff, top surface", "top surface, centre", SENSORS[SENSOR_BEST], "pi+ff"))
    for name, st_, sens, mode in runs:
        if st_ != site:
            K2, tau2, th2 = fopdt(t, R["heater"][st_])
            kp2, ti2, p02 = tau2 / (K2 * (TAU_C + th2)), min(tau2, 4 * (TAU_C + th2)), SET_ABOVE_ROOM / K2
        else:
            kp2, ti2, p02 = kp, ti, p0
        sub = {k: {st_: v[st_], "bars": v["bars"]} for k, v in R.items()}
        tr = simulate(sub, st_, sens, mode, p02, kp2, ti2)
        traces[name] = tr
        mt = metrics(tr)
        res["loop"]["cases"][name] = mt
        print(f"  {name:52s} imaging max {mt['imaging_max_kHz']:6.2f} end {mt['imaging_end_kHz']:+6.2f} | room max "
              f"{mt['room_max_kHz']:6.2f} end {mt['room_end_kHz']:+6.2f} | cpmg max {mt['cpmg_max_kHz']:6.1f} kHz | "
              f"quiet {mt['quiet_rms_Hz']:5.0f} Hz rms | heater {mt['heater_min_W']:.2f}..{mt['heater_max_W']:.2f} W",
              flush=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)
    plot(s, maps[HEATER], hs["sites"], traces)


def plot(s, maps, sit, traces) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    eg, ea, ok = maps
    fig = plt.figure(figsize=(16, 11), dpi=110)
    ext = (-g.S, g.S, -g.S, g.S)
    for n_, (arr, lab) in enumerate(((K_F * eg, "kHz of f0 per W of gradient"), (K_F * ea, "kHz of f0 per K of room"))):
        ax = fig.add_subplot(2, 3, 1 + n_)
        al = s["mat"] == 1
        v = np.where(al, arr, np.nan)
        lim = np.nanpercentile(np.abs(v), 98)
        im = ax.imshow(v, origin="lower", extent=ext, cmap="RdBu_r", vmin=-lim, vmax=lim)
        ax.contour(s["X"], s["Y"], ok.astype(float), levels=[0.5], colors="k", linewidths=0.6)
        ax.contour(s["X"], s["Y"], (s["mat"] >= 2).astype(float), levels=[0.5], colors="0.3", linewidths=0.8)
        for sn, v_ in sit.items():
            ax.plot(v_["x_mm"], v_["y_mm"], "o", mfc="none", mec="k" if sn == "best hole" else "0.4", ms=8)
            ax.text(v_["x_mm"] + 0.8, v_["y_mm"] + 0.8, sn, fontsize=7)
        for di, dj in HEATERS[HEATER]:
            span, edge = [-HEATER_HALF, HEATER_HALF], [(g.S + 0.4) * (di or dj)] * 2
            ax.plot(*((edge, span) if dj else (span, edge)), color="tab:red", lw=4)
        fig.colorbar(im, ax=ax, shrink=0.8, label=lab)
        ax.set_title(f"bars' f0 shift with the sensor held, sensor at each point\n({lab}; black: where a hole fits; "
                     f"red: heater)", fontsize=9)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")
    ax = fig.add_subplot(2, 3, 3)
    tr0 = next(iter(traces.values()))
    ax.plot(tr0["t_h"], tr0["grad_W"], label="gradient average power (W)")
    ax.plot(tr0["t_h"], tr0["room_K"], label="room (K over start)")
    for name in ("no thermostat", f"{SENSOR_BEST} | pi", f"{SENSOR_BEST} | pi+ff"):
        ax.plot(traces[name]["t_h"], traces[name]["heater_W"], lw=0.9, label=f"heater: {name.split(' | ')[-1]}")
    ax.set_xlabel("time (h)")
    ax.legend(fontsize=7)
    ax.set_title("the day: inputs and heater power", fontsize=9)
    ax.grid(alpha=0.3)
    ax = fig.add_subplot(2, 3, 4)
    for name in ("no thermostat", f"{SENSOR_BEST} | pi", f"{SENSOR_BEST} | pi+ff", f"{SENSOR_BEST} | pi+ff+f0"):
        ax.plot(traces[name]["t_h"], traces[name]["df0_kHz"], lw=0.9, label=name.replace(f"{SENSOR_BEST} | ", "NTC: "))
    ax.set_ylim(-60, 20)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("f0 change (kHz)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    ax.set_title("f0 over the day (NTC at the best hole); CPMG at 5.5 h exceeds the headroom", fontsize=9)
    ax = fig.add_subplot(2, 3, 5)
    for name in ("no thermostat", f"{SENSOR_BEST} | pi", f"{SENSOR_BEST} | pi+ff", f"{SENSOR_BEST} | pi+ff+f0",
                 f"{SENSOR_BEST} | pi+ff, top surface"):
        ax.plot(traces[name]["t_h"], traces[name]["df0_kHz"], lw=0.9, label=name.replace(f"{SENSOR_BEST} | ", "NTC: "))
    ax.set_ylim(-3, 3)
    ax.set_xlim(0, 5.5)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("f0 change (kHz)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    ax.set_title("the same, zoomed (to 5.5 h)", fontsize=9)
    ax = fig.add_subplot(2, 3, 6)
    for sname in SENSORS:
        tr = traces[f"{sname} | pi+ff"]
        ax.plot(tr["t_h"], tr["df0_kHz"], lw=0.8, label=f"{sname}, PI+FF")
    tr = traces[f"{list(SENSORS)[0]} | pi+ff+f0"]
    ax.plot(tr["t_h"], tr["df0_kHz"], lw=0.8, label=f"{list(SENSORS)[0]}, PI+FF+f0")
    ax.set_ylim(-3, 3)
    ax.set_xlim(0, 5.5)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("f0 change (kHz)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    ax.set_title("sensors compared (best hole)", fontsize=9)
    fig.tight_layout()
    fig.savefig(PNG)
    print("wrote", PNG)


if __name__ == "__main__":
    main()
