"""A thermostat for the eight-bar magnet: cooling, where the sensor goes, which sensor, and the loop.

    python magnet_holder/model_octet_thermostat.py

The magnet is held a few kelvin above the room by a film heater on the aluminium body, cooled by a
small fan, read by a sensor in the body and closed by the host software through the AD3: the
sensor's converter on SPI on free DIO lines, read between scans; the heater switched by a DIO line
through a MOSFET from its own supply, its state changed only between scans.  Everything thermal is
model_octet_thermal.py's z = 0 conduction section (0.1 mm grid), with the end faces' loss added
so that the section's total conductance is the lumped model's, at the film coefficient COOLING
gives (still air, or a fan).

1. STEADY STATE.  The rise everywhere per watt of gradient (in round the slot) and per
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
3. HEADROOM.  The heater can only add heat, so it must hold the magnet with at least the largest
   average gradient power plus the room's swing to spare: P_hold = P_CPMG + ROOM_SWING / K +
   P_MARGIN, and the set point is P_hold K above the room (K: heater to sensor, K/W).  A fan
   lowers K, so the same headroom costs a smaller set point.  Each cooling option is run.
4. A DAY: an imaging run (0.39 W of gradient, 4 A for 5 ms every 100 ms, for 2 h); the room
   rising 2 K over 30 min; a CPMG run reading out in every echo (1.6 W for 20 min).  Cases: no
   thermostat (heater fixed); PI on the sensor; PI plus feedforward (the heater gives up the
   gradient's average power, which the sequence knows in advance); and that plus a slow outer
   loop that trims the set point from f0, measured once a minute.  Each for four sensors (their
   numbers are ASSUMED from datasheet-typical values: see SENSORS).
5. THE COIL'S HEAT SHARE IS NOT KNOWN.  The feedforward needs how much of the coil's power reaches
   the holder; some leaves by the leads and the air.  The plant here takes COIL_SHARE of it, which
   the physics model (100 %) does not know.  A commissioning run (heater stepped, gradient pulsed,
   the room left to drift) is logged as the system would log it -- f0 once a minute, the sensor --
   and ARX models fitted to it give heater and gradient to bars and to sensor.  Two controllers,
   each on the physics model and on the identified one:
     A. PI + feedforward + f0 trim, the feedforward gain from the model;
     B. model-predictive control (DMC): the model's step responses predict the BARS an hour
        ahead with the gradient schedule known in advance, the sensor (and f0) correct the
        prediction, and bounded heater powers are chosen by least squares every 30 s.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from scipy.optimize import lsq_linear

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
# W/m^2 K over the outer faces, radiation included.  The fans are ASSUMED: a 40-60 mm fan at about
# 2 m/s over a 50 mm face is about 24 W/m^2 K forced (laminar flat plate) plus about 6 radiated
COOLING = {"still air": 10.0, "fan": 30.0, "strong fan": 60.0}
COOLING_DESIGN = "fan"
P_CPMG = 1.6                              # W, the largest average gradient power a sequence may use
ROOM_SWING = 2.0                          # K, the room change the headroom must also cover
P_MARGIN = 0.4                            # W
P_MAX = 4.0                               # W: 12 V into two 72 ohm films in parallel
HEATER_HALF = g.HEATER_FILM[0] / 2       # mm: a 30 x 50 mm film on each face it covers
HEATERS = {"top face": ((1, 0),), "top and bottom faces": ((1, 0), (-1, 0)), "both x faces": ((0, 1), (0, -1))}
# the layout the loop is simulated with: symmetric (a top-face film alone spreads the bars ten times
# more), and the x faces touch nothing (the bottom face sits on the base plate)
HEATER = "both x faces"
HOLE_R, HOLE_WEB = g.SENSOR_D / 2, 0.7    # mm: sensor hole radius, least metal round it
GRAD_SOURCE = "uniform"                   # gradient heat: in round the slot, which the stack touches on every face
DT = 5.0                                  # s, the loop's step
T_END = 7 * 3600.0
F0_EVERY = 60.0                           # s, an f0 reading for the outer loop
F0_SIGMA_HZ = 20.0                        # ASSUMED: one short FID's line centre
TAU_OUTER = 900.0                         # s, the f0 trim's integration time (both controllers)
TAU_C = 120.0                             # s, SIMC closed-loop time constant for the PI
RNG_SEED = 1
# model-predictive control
TS_MPC = 30.0                             # s, a new heater plan every 30 s
H_PRED = 3600.0                           # s, prediction horizon
BLOCKS = [6, 6, 6, 12, 24, 48, 96, 10**6]  # DT steps per heater block; the last runs to the horizon
LAM = 1e-4                                # K^2 per W^2 of heater move
TAU_BIAS = 60.0                           # s, the sensor's correction of the prediction
# identification
COIL_SHARE = 0.75                         # ASSUMED, for the test: the share of coil power the holder takes
COMM_H = 8.0                              # h, the commissioning run
TS_ID = 60.0                              # s, one f0 a minute
NA = NB = 3                               # ARX orders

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


def hold_power(K: float) -> float:
    """Heater power at hold that leaves room for the CPMG and the room's swing (K: K/W)."""
    return P_CPMG + ROOM_SWING / K + P_MARGIN


# ------------------------------------------------------------------ the section
def section(h_conv: float) -> dict:
    th.H_CONV = h_conv
    return th.assemble(th.K_AL, 0.1, ends=True)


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


def site_probe(s: dict, x: float, y: float, rad: float = HOLE_R) -> np.ndarray:
    return s["idx"][s["solid"] & (np.hypot(s["X"] - x, s["Y"] - y) <= rad)]


def plant_inputs(s: dict) -> dict:
    return {"heater": heater_source(s, HEATERS[HEATER]) / L, "gradient": th.bore_source(s, GRAD_SOURCE) / L,
            "room": s["g_amb"]}


def fopdt(t: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Gain, time constant and dead time from a step response (tangent-free two-point fit)."""
    K = y[-1]
    t28, t63 = np.interp(0.283 * K, y, t), np.interp(0.632 * K, y, t)
    tau = 1.5 * (t63 - t28)
    return K, tau, max(t63 - tau, DT)


def pi_tuning(t: np.ndarray, y: np.ndarray) -> tuple[float, float, float, float, float]:
    """SIMC PI from the heater-to-sensor step: K, tau, dead time, kp, ti."""
    K, tau, theta = fopdt(t, y)
    return K, tau, theta, tau / (K * (TAU_C + theta)), min(tau, 4 * (TAU_C + theta))


# ------------------------------------------------------------------ the loops
def day(t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Gradient power (W) and room (K over the start) through the day."""
    pg = np.where((t >= 3600) & (t < 3 * 3600), 0.39, 0.0) + np.where((t >= 5.5 * 3600) & (t < 5.5 * 3600 + 1200), P_CPMG, 0.0)
    room = np.clip((t - 4 * 3600) / 1800, 0, 1) * ROOM_SWING
    return pg, room


def _plant(R: dict, site: str, n: int, pg: np.ndarray, room: np.ndarray):
    imp = {k: {p: np.diff(v[p], prepend=0.0)[:n] for p in (site, "bars")} for k, v in R.items()}

    def conv(u, key, probe):                     # y[k] = sum_{m<k} h[k-m] u[m]
        return np.concatenate([[0.0], np.convolve(u, imp[key][probe][1:])[:n - 1]])
    base_s = conv(pg, "gradient", site) + conv(room, "room", site)
    base_b = conv(pg, "gradient", "bars") + conv(room, "room", "bars")
    return base_s, base_b, imp["heater"][site], imp["heater"]["bars"]


def _read(rng, sensor, filt, y, room_k, a_lag):
    filt += a_lag * (y - filt)
    r = filt + rng.normal(0, sensor["sigma_K"] / math.sqrt(DT)) + sensor["room_K_per_K"] * room_k
    if sensor["lsb_K"] > 0:
        r = sensor["lsb_K"] * round(r / sensor["lsb_K"])
    return filt, r


def simulate(R: dict, site: str, sensor: dict | None, mode: str, p0: float, kp: float, ti: float,
             ff_gain: float = 1.0, seed: int = RNG_SEED):
    """One day.  mode: 'open' (heater fixed at p0), 'pi', 'pi+ff', 'pi+ff+f0'.  The feedforward gives
    up ff_gain times the gradient's power.  Returns traces."""
    rng = np.random.default_rng(seed)
    t = np.arange(0.0, T_END + DT / 2, DT)
    n = len(t)
    pg, room = day(t)
    base_s, base_b, hs, hb = _plant(R, site, n, pg, room)
    du = np.zeros(n)                              # heater power minus p0
    ys, yb, meas = np.zeros(n), np.zeros(n), np.zeros(n)
    setp, integ, filt, f0_trim = 0.0, 0.0, 0.0, 0.0
    a_lag = 1 - math.exp(-DT / sensor["lag_s"]) if sensor else 1.0
    for k in range(n):
        ys[k] = base_s[k] + (hs[1:k + 1][::-1] @ du[:k] if k else 0.0)
        yb[k] = base_b[k] + (hb[1:k + 1][::-1] @ du[:k] if k else 0.0)
        if mode == "open":
            continue
        filt, r = _read(rng, sensor, filt, ys[k], room[k], a_lag)
        meas[k] = r
        held = k == 0 or 0.0 < p0 + du[k - 1] < P_MAX           # the outer loop waits while the heater is at a limit
        if mode == "pi+ff+f0" and k % int(F0_EVERY / DT) == 0 and k > 0 and held:
            f0 = K_F * yb[k] + rng.normal(0, F0_SIGMA_HZ * 1e-3)
            f0_trim -= F0_EVERY / TAU_OUTER * (f0 / K_F)
        e = setp + f0_trim - r
        ff = -ff_gain * pg[k] if mode in ("pi+ff", "pi+ff+f0") else 0.0
        inc = kp * DT / ti * e
        p = p0 + kp * e + integ + inc + ff
        if 0.0 <= p <= P_MAX:                    # conditional integration: no wind-up at the limits
            integ += inc
        du[k] = min(max(p0 + kp * e + integ + ff, 0.0), P_MAX) - p0
    if mode == "open":
        du[:] = 0.0
    return {"t_h": t / 3600, "df0_kHz": K_F * yb, "sensor_K": ys, "bars_K": yb, "heater_W": p0 + du,
            "grad_W": pg, "room_K": room, "reading_K": meas}


def simulate_mpc(R: dict, site: str, sensor: dict, p0: float, model: dict | None = None, f0_trim: bool = True,
                 seed: int = RNG_SEED):
    """One day under model-predictive control (DMC).  The heater is the MPC's level minus the
    gradient's power (feedforward built in).  The controller's model (step responses, heater and
    gradient to bars and sensor; the plant's own if none) predicts the bars over H_PRED with the
    gradient schedule known in advance; the sensor's disagreement with the model's sensor is added
    to the prediction as a bias, and f0 (once a minute) trims it.  Every TS_MPC the heater levels
    over BLOCKS are chosen by bounded least squares; the first is applied."""
    rng = np.random.default_rng(seed)
    model = model or R
    t = np.arange(0.0, T_END + DT / 2, DT)
    n = len(t)
    pg, room = day(t)
    base_s, base_b, hs, hb = _plant(R, site, n, pg, room)
    H = int(H_PRED / DT)
    ext = n + H + 1

    def pad(y):
        return np.concatenate([y[:ext], np.full(max(ext - len(y), 0), y[-1])])
    Mg = {p: pad(model["gradient"][p]) for p in (site, "bars")}
    Mh = {p: pad(model["heater"][p]) for p in (site, "bars")}
    mb, ms = np.zeros(ext), np.zeros(ext)        # the model's bars and sensor: gradient, and the heater as applied
    dpg = np.diff(pg, prepend=0.0)
    chg = np.nonzero(dpg)[0]
    for i in chg:
        mb[i:] += dpg[i] * Mg["bars"][:ext - i]
        ms[i:] += dpg[i] * Mg[site][:ext - i]
    # column b: the bars' response to the heater 1 W above its held level over block b only
    starts = np.cumsum([0] + BLOCKS[:-1])
    ends = np.minimum(np.cumsum(BLOCKS), H + 1)
    rows = np.arange(int(TS_MPC / DT), H + 1, int(TS_MPC / DT))
    S = Mh["bars"]

    def shifted(j):                              # S at rows - j, zero before j
        return np.where(rows > j, S[np.clip(rows - j, 0, None)], 0.0)
    G = np.column_stack([shifted(a) - shifted(e) for a, e in zip(starts, ends)])
    A = np.vstack([G, (np.eye(len(BLOCKS)) - np.eye(len(BLOCKS), k=-1)) * math.sqrt(LAM)])

    du = np.zeros(n)
    ys, yb = np.zeros(n), np.zeros(n)
    filt, d, trim, level = 0.0, 0.0, 0.0, 0.0
    a_lag = 1 - math.exp(-DT / sensor["lag_s"])
    every = int(TS_MPC / DT)
    for k in range(n):
        ys[k] = base_s[k] + (hs[1:k + 1][::-1] @ du[:k] if k else 0.0)
        yb[k] = base_b[k] + (hb[1:k + 1][::-1] @ du[:k] if k else 0.0)
        filt, r = _read(rng, sensor, filt, ys[k], room[k], a_lag)
        d += DT / TAU_BIAS * ((r - ms[k]) - d)
        held = k == 0 or 0.0 < p0 + du[k - 1] < P_MAX
        if f0_trim and k % int(F0_EVERY / DT) == 0 and k > 0 and held:
            f0 = K_F * yb[k] + rng.normal(0, F0_SIGMA_HZ * 1e-3)
            trim += F0_EVERY / TAU_OUTER * (f0 / K_F - (mb[k] + d + trim))
        if k % every == 0:
            fut = np.zeros(len(rows))            # the feedforward still to come (this step's included)
            for i in chg[(chg >= k) & (chg <= k + H)]:
                fut -= dpg[i] * shifted(i - k)
            free = mb[k + rows] + fut + d + trim
            lo, hi = -p0 - level + pg[k], P_MAX - p0 - level + pg[k]
            sol = lsq_linear(A, np.concatenate([-free, np.zeros(len(BLOCKS))]), bounds=(min(lo, 0.0), max(hi, 0.0)))
            level += float(sol.x[0])
        want = min(max(level - pg[k], -p0), P_MAX - p0)
        step = want - (du[k - 1] if k else 0.0)
        if step != 0.0:                          # the model follows the heater as actually applied
            mb[k:] += step * Mh["bars"][:ext - k]
            ms[k:] += step * Mh[site][:ext - k]
        du[k] = want
    return {"t_h": t / 3600, "df0_kHz": K_F * yb, "sensor_K": ys, "bars_K": yb, "heater_W": p0 + du,
            "grad_W": pg, "room_K": room}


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


# ------------------------------------------------------------------ identification
def commissioning(R: dict, site: str, sensor: dict, seed: int = 7) -> dict:
    """A logged commissioning run: the heater stepped +-0.4 W (held 2-20 min), gradient pulses of
    0.2-1.6 W (5-20 min, every 20-60 min), the room an unmeasured random walk.  Logged once a
    minute: heater, gradient, f0 (as bars kelvin) and the sensor."""
    rng = np.random.default_rng(seed)
    n = int(COMM_H * 3600 / DT) + 1
    per = int(TS_ID / DT)
    du = np.zeros(n)
    k = 0
    while k < n:
        span = per * int(rng.integers(2, 21))
        du[k:k + span] = rng.choice([-0.4, 0.0, 0.4])
        k += span
    pg = np.zeros(n)
    k = per * 10
    while k < n:
        span = per * int(rng.integers(5, 21))
        pg[k:k + span] = rng.uniform(0.2, P_CPMG)
        k += span + per * int(rng.integers(20, 61))
    room = np.cumsum(rng.normal(0, 0.004, n))
    imp = {k_: {p: np.diff(v[p], prepend=0.0)[:n] for p in (site, "bars")} for k_, v in R.items()}

    def conv(u, key, probe):
        return np.concatenate([[0.0], np.convolve(u, imp[key][probe][1:])[:n - 1]])
    yb = conv(du, "heater", "bars") + conv(pg, "gradient", "bars") + conv(room, "room", "bars")
    ys = conv(du, "heater", site) + conv(pg, "gradient", site) + conv(room, "room", site)
    idx = np.arange(0, n, per)
    f0 = K_F * yb[idx] + rng.normal(0, F0_SIGMA_HZ * 1e-3, len(idx))
    return {"u": du[idx], "g": pg[idx], "bars": f0 / K_F, "site": ys[idx] + rng.normal(0, sensor["sigma_K"], len(idx))}


def arx(y: np.ndarray, u: np.ndarray, gr: np.ndarray):
    """Least-squares ARX on first differences (the room's drift drops out):
    dy[k] = sum a_i dy[k-i] + sum b_i du[k-i] + sum c_i dg[k-i]."""
    dy, du, dg = np.diff(y), np.diff(u), np.diff(gr)
    p = max(NA, NB)
    X = np.array([np.concatenate([dy[k - NA:k][::-1], du[k - NB:k][::-1], dg[k - NB:k][::-1]]) for k in range(p, len(dy))])
    c, *_ = np.linalg.lstsq(X, dy[p:], rcond=None)
    return c[:NA], c[NA:NA + NB], c[NA + NB:]


def arx_step(a: np.ndarray, b: np.ndarray, n: int) -> np.ndarray:
    y = np.zeros(n)
    for k in range(1, n):
        y[k] = sum(a[i] * y[k - 1 - i] for i in range(len(a)) if k - 1 - i >= 0) + b[:min(k, len(b))].sum()
    return y


def identify(log: dict, site: str) -> dict:
    """Step responses (DT grid) of heater and gradient to bars and sensor, from the log."""
    n60 = int(T_END / TS_ID) + 1
    t60 = np.arange(n60) * TS_ID
    t5 = np.arange(0.0, T_END + DT / 2, DT)
    out = {"heater": {}, "gradient": {}}
    for probe, key in (("bars", "bars"), (site, "site")):
        a, b, c = arx(log[key], log["u"], log["g"])
        out["heater"][probe] = np.interp(t5, t60, arx_step(a, b, n60))
        out["gradient"][probe] = np.interp(t5, t60, arx_step(a, c, n60))
    return out


# ------------------------------------------------------------------ main
def main() -> None:
    res: dict = {"assumptions": {"K_F_kHz_per_K": K_F, "cooling_W_per_m2K": COOLING, "cooling_design": COOLING_DESIGN,
                                 "P_cpmg_W": P_CPMG, "room_swing_K": ROOM_SWING, "P_margin_W": P_MARGIN, "P_max_W": P_MAX,
                                 "heater_film_mm": [2 * HEATER_HALF, g.BODY_L], "sensors": SENSORS,
                                 "f0_sigma_Hz": F0_SIGMA_HZ, "f0_every_s": F0_EVERY, "tau_outer_s": TAU_OUTER,
                                 "tau_c_s": TAU_C, "dt_s": DT, "mpc": {"ts_s": TS_MPC, "horizon_s": H_PRED,
                                 "blocks_dt": BLOCKS[:-1], "lambda_K2_per_W2": LAM, "tau_bias_s": TAU_BIAS},
                                 "identification": {"coil_share_true": COIL_SHARE, "run_h": COMM_H, "ts_s": TS_ID,
                                                    "na": NA, "nb": NB}}}
    s = section(COOLING[COOLING_DESIGN])
    bars = s["mat"][s["solid"]] >= 2
    b_g = th.bore_source(s, GRAD_SOURCE) / L
    lu = spla.splu(s["A"].tocsc())
    Rg = lu.solve(b_g)
    bar_cells = [s["mat"][s["solid"]] == 2 + k for k in range(8)]
    ok = sites(s)["ok"]
    print(f"K_F {K_F:+.2f} kHz/K; {COOLING_DESIGN} ({COOLING[COOLING_DESIGN]:g} W/m2K); gradient: bars "
          f"+{Rg[bars].mean():.3f} K/W", flush=True)

    # 1. steady state, with the design's cooling: each heater layout, the sensor maps, the best sites
    m = mlr.Model(9, 81)
    base = th.field_case(m, th.rods())
    res["steady"] = {"gradient_bars_K_per_W": float(Rg[bars].mean()), "heaters": {}}
    maps = {}
    for hname, faces in HEATERS.items():
        Rh = lu.solve(heater_source(s, faces) / L)
        p0 = hold_power(Rh[bars].mean())
        tb = np.array([Rh[c].mean() for c in bar_cells]) * p0
        rs = th.rods(dT_bars=tb, holder_alpha=th.A_AL, dT_holder=np.full(8, tb.mean()), br_tc=True)
        rs_mean = th.rods(dT_bars=np.full(8, tb.mean()), holder_alpha=th.A_AL, dT_holder=np.full(8, tb.mean()), br_tc=True)
        c, c_mean = th.field_case(m, rs), th.field_case(m, rs_mean)
        Fg, Fh = field(s, Rg), field(s, Rh)
        eg = Rg[bars].mean() - Rh[bars].mean() * Fg / Fh            # K per W of gradient, sensor at each cell
        ea = 1 - Rh[bars].mean() / Fh                               # K per K of room
        score = np.abs(K_F) * (np.abs(eg) * 0.39 + np.abs(ea) * 2.0)   # kHz for the day's imaging run + room
        score_ok = np.where(ok, score, np.nan)
        i, j = np.unravel_index(np.nanargmin(score_ok), score_ok.shape)
        named = {"best hole": (float(s["X"][i, j]), float(s["Y"][i, j]))}
        named["top surface, centre"] = (0.0, g.S - 0.6)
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
    best = hs["sites"]["best hole"]
    probes = {"bars": np.nonzero(bars)[0]}
    for sn, v in hs["sites"].items():
        probes[sn] = site_probe(s, v["x_mm"], v["y_mm"], 0.5 if "surface" in sn else HOLE_R)
    print("transient:", flush=True)
    R = step_responses(s, plant_inputs(s), probes)
    t = np.arange(0.0, T_END + DT / 2, DT)
    site = "best hole"
    sens = SENSORS[SENSOR_BEST]

    # 3. headroom: each cooling option, the NTC at the best hole, PI + feedforward + f0
    res["cooling"] = {}
    for cname, hc in COOLING.items():
        if cname == COOLING_DESIGN:
            Rc = {k: {site: v[site], "bars": v["bars"]} for k, v in R.items()}
        else:
            sc = section(hc)
            print(f"cooling {cname}:", flush=True)
            Rc = step_responses(sc, plant_inputs(sc), {site: site_probe(sc, best["x_mm"], best["y_mm"]),
                                                       "bars": np.nonzero(sc["mat"][sc["solid"]] >= 2)[0]})
        K, tau, theta, kp, ti = pi_tuning(t, Rc["heater"][site])
        p0 = hold_power(K)
        mt = metrics(simulate(Rc, site, sens, "pi+ff+f0", p0, kp, ti))
        res["cooling"][cname] = {"h_W_per_m2K": hc, "K_K_per_W": K, "tau_s": tau, "p_hold_W": p0,
                                 "set_above_room_K": p0 * K, "ntc_pi_ff_f0": mt}
        print(f"  {cname:10s} h {hc:4.0f}: {K:.2f} K/W, tau {tau:5.0f} s, hold {p0:.2f} W, set point {p0 * K:5.1f} K | "
              f"imaging {mt['imaging_max_kHz']:.2f} room {mt['room_max_kHz']:.2f} cpmg {mt['cpmg_max_kHz']:.2f} kHz",
              flush=True)
    th.H_CONV = COOLING[COOLING_DESIGN]

    # 4. the loop with the design's cooling, each sensor at the best hole (and the surface with the NTC)
    K, tau, theta, kp, ti = pi_tuning(t, R["heater"][site])
    p0 = hold_power(K)
    res["loop"] = {"plant": {"K_K_per_W": K, "tau_s": tau, "dead_s": theta}, "kp_W_per_K": kp, "ti_s": ti,
                   "p_hold_W": p0, "set_above_room_K": p0 * K, "cases": {}}
    print(f"plant heater->sensor: {K:.2f} K/W, tau {tau:.0f} s, dead {theta:.0f} s; PI kp {kp:.2f} W/K, ti {ti:.0f} s; "
          f"hold {p0:.3f} W, set point {p0 * K:.1f} K over the room", flush=True)

    def report(name, tr, into):
        mt = metrics(tr)
        into[name] = mt
        print(f"  {name:52s} imaging max {mt['imaging_max_kHz']:6.2f} end {mt['imaging_end_kHz']:+6.2f} | room max "
              f"{mt['room_max_kHz']:6.2f} end {mt['room_end_kHz']:+6.2f} | cpmg max {mt['cpmg_max_kHz']:6.2f} kHz | "
              f"quiet {mt['quiet_rms_Hz']:5.0f} Hz rms | heater {mt['heater_min_W']:.2f}..{mt['heater_max_W']:.2f} W",
              flush=True)
        return tr

    traces = {}
    runs = [("no thermostat", site, None, "open")]
    for sname, sen in SENSORS.items():
        for mode in ("pi", "pi+ff", "pi+ff+f0"):
            runs.append((f"{sname} | {mode}", site, sen, mode))
    runs.append((f"{SENSOR_BEST} | pi+ff, top surface", "top surface, centre", sens, "pi+ff"))
    for name, st_, sen, mode in runs:
        sub = {k: {st_: v[st_], "bars": v["bars"]} for k, v in R.items()}
        _, _, _, kp2, ti2 = pi_tuning(t, R["heater"][st_])
        traces[name] = report(name, simulate(sub, st_, sen, mode, p0, kp2, ti2), res["loop"]["cases"])

    # 5. the coil's heat share unknown: commission, identify, and run options A and B
    R_phys = {k: {site: v[site], "bars": v["bars"]} for k, v in R.items()}
    R_true = {k: ({p: v[p] * COIL_SHARE for p in v} if k == "gradient" else v) for k, v in R_phys.items()}
    R_id = identify(commissioning(R_true, site, sens), site)
    i10 = int(600 / DT)
    ident = {}
    for key in ("heater", "gradient"):
        for probe in ("bars", site):
            tr_, idn = R_true[key][probe], R_id[key][probe]
            ident[f"{key} -> {probe}"] = {"true_10min_K_per_W": float(tr_[i10]), "true_final_K_per_W": float(tr_[-1]),
                                          "id_10min_K_per_W": float(idn[i10]), "id_final_K_per_W": float(idn[-1])}
            print(f"  identified {key:8s} -> {probe:9s}: {idn[i10]:.3f} @10 min, {idn[-1]:.3f} final "
                  f"(true {tr_[i10]:.3f}, {tr_[-1]:.3f})", flush=True)
    ff_id = float(R_id["gradient"]["bars"][-1] / R_id["heater"]["bars"][-1])
    ff_true = float(R_true["gradient"]["bars"][-1] / R_true["heater"]["bars"][-1])
    ff_phys = float(R_phys["gradient"]["bars"][-1] / R_phys["heater"]["bars"][-1])
    print(f"  feedforward gain: physics {ff_phys:.3f}, identified {ff_id:.3f}, true {ff_true:.3f}", flush=True)
    res["options"] = {"identified": ident, "ff_gain": {"physics": ff_phys, "identified": ff_id, "true": ff_true},
                      "cases": {}}
    oc = res["options"]["cases"]
    for name, fn in (
            ("A: PI+FF+f0, physics model", lambda: simulate(R_true, site, sens, "pi+ff+f0", p0, kp, ti, ff_phys)),
            ("A: PI+FF+f0, identified model", lambda: simulate(R_true, site, sens, "pi+ff+f0", p0, kp, ti, ff_id)),
            ("A: PI+FF+f0, exact model", lambda: simulate(R_true, site, sens, "pi+ff+f0", p0, kp, ti, ff_true)),
            ("B: MPC+f0, physics model", lambda: simulate_mpc(R_true, site, sens, p0, model=R_phys)),
            ("B: MPC+f0, identified model", lambda: simulate_mpc(R_true, site, sens, p0, model=R_id)),
            ("B: MPC+f0, exact model", lambda: simulate_mpc(R_true, site, sens, p0))):
        traces[name] = report(name, fn(), oc)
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
        ax.set_title(f"bars' f0 shift with the sensor held, sensor at each point ({COOLING_DESIGN})\n({lab}; black: "
                     f"where a hole fits; red: heater)", fontsize=9)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")
    ax = fig.add_subplot(2, 3, 3)
    tr0 = traces["no thermostat"]
    ax.plot(tr0["t_h"], tr0["grad_W"], label="gradient average power (W)")
    ax.plot(tr0["t_h"], tr0["room_K"], label="room (K over start)")
    for name in ("A: PI+FF+f0, identified model", "B: MPC+f0, identified model"):
        ax.plot(traces[name]["t_h"], traces[name]["heater_W"], lw=0.9, label=f"heater: {name}")
    ax.set_xlabel("time (h)")
    ax.legend(fontsize=7)
    ax.set_title("the day: inputs and heater power (coil's heat share unknown)", fontsize=9)
    ax.grid(alpha=0.3)
    ax = fig.add_subplot(2, 3, 4)
    for name in ("A: PI+FF+f0, physics model", "B: MPC+f0, physics model", "A: PI+FF+f0, identified model",
                 "B: MPC+f0, identified model"):
        ax.plot(traces[name]["t_h"], traces[name]["df0_kHz"], lw=0.9, label=name)
    ax.set_ylim(-6, 6)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("f0 change (kHz)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    ax.set_title(f"options A and B, the coil's heat share unknown ({COIL_SHARE:.0%} true, 100 % in physics)", fontsize=9)
    ax = fig.add_subplot(2, 3, 5)
    for name in ("A: PI+FF+f0, identified model", "B: MPC+f0, identified model", "A: PI+FF+f0, exact model",
                 "B: MPC+f0, exact model"):
        ax.plot(traces[name]["t_h"], traces[name]["df0_kHz"], lw=0.9, label=name)
    ax.set_ylim(-0.6, 0.6)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("f0 change (kHz)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    ax.set_title("identified against exact models, zoomed", fontsize=9)
    ax = fig.add_subplot(2, 3, 6)
    for sname in SENSORS:
        tr = traces[f"{sname} | pi+ff"]
        ax.plot(tr["t_h"], tr["df0_kHz"], lw=0.8, label=f"{sname}, PI+FF")
    tr = traces[f"{list(SENSORS)[0]} | pi+ff+f0"]
    ax.plot(tr["t_h"], tr["df0_kHz"], lw=0.8, label=f"{list(SENSORS)[0]}, PI+FF+f0")
    ax.set_ylim(-4, 4)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("f0 change (kHz)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    ax.set_title("sensors compared (best hole, physics model exact)", fontsize=9)
    fig.tight_layout()
    fig.savefig(PNG)
    print("wrote", PNG)


if __name__ == "__main__":
    main()
