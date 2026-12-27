"""Exact 3-D cuboid magnetic field calculator, multi-spacer Br + sensor-offset fitter,
4-orientation transverse magnetization-tilt estimator, and optional MAGSYS HGM09 USB SCPI helper.

Physics & protocol (see ESR_System/docs/Permanent_Magnet_Matching_and_Low_Cost_Metrology.md):
1. A uniformly magnetized rectangular prism of dimensions ``(Tx, Ly, Hz)`` (with its front pole
   face at ``x = 0`` and body spanning ``x in [-Tx, 0]``, ``y in [-Ly/2, +Ly/2]``,
   ``z in [-Hz/2, +Hz/2]``) produces an exact analytical field ``B(x, y, z)`` outside its surface
   via the Coulombian surface-charge integral.
2. Along the symmetry axis ``(x = d, y = 0, z = 0)`` for normal magnetization ``M = Br / mu0``
   along ``+x``, the axial field is:

       Bx(d) = (Br / pi) * [ arctan(Ly * Hz / (4 * d * R(d)))
                           - arctan(Ly * Hz / (4 * (d + Tx) * R(d + Tx))) ]

   where ``R(u) = sqrt(u^2 + (Ly/2)^2 + (Hz/2)^2)``.
3. Using calibrated harness spacers ``S in {0, 6, 10, 16, 25} mm`` (where true stand-off is
   ``d(S) = S + d0``, nominal ``d0 = D0_NOM = 5.00 mm``), nonlinear least-squares jointly fits
   ``(Br, d0, B_bg)`` on a reference magnet, eliminating systematic Hall-element depth tolerance
   (+-0.10 mm) and printed wall tolerance (+-0.15 mm).  Once ``d0`` is calibrated for the fixed
   probe installation, rapid single-spacer measurements (typically ``S = 6 mm``, putting every NMR
   and ESR magnet inside the HGM09's 100 mT / 10 uT range!) sort whole batches to < 0.1% relative
   precision.
4. Turning the 40.10.0010 probe 90 deg about its handle, from the slot's ``BX`` arm to its ``BZ`` arm (so
   the Hall active spot remains at ``(-3.50, 0, 48.00)`` while sensing ``Bz``) measures transverse
   magnetization tilt ``(theta_y, theta_z)`` by recording ``Bz`` at 0 deg and 180 deg piece flips
   (cancelling any small probe residual angle!).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from br_harness import geometry as g  # noqa: E402


def cuboid_field_3d(
    obs_xyz: tuple[float, float, float] | np.ndarray,
    tx: float,
    ly: float,
    hz: float,
    m_vec_t: tuple[float, float, float] = (1.0, 0.0, 0.0),
) -> np.ndarray:
    """Exact magnetic flux density ``B = (Bx, By, Bz)`` in Tesla at ``obs_xyz = (x, y, z)`` (mm)
    outside a uniformly magnetized rectangular prism spanning ``x in [-tx, 0]``,
    ``y in [-ly/2, +ly/2]``, ``z in [-hz/2, +hz/2]`` with remanence vector ``m_vec_t`` (Tesla).

    Uses the exact 3-D Coulombian magnetic surface-charge Green's tensor across all 6 faces
    (valid for arbitrary ``(Mx, My, Mz)`` and off-axis observation points).
    """
    x, y, z = map(float, obs_xyz)
    mx, my, mz = map(float, m_vec_t)
    bounds = ((-tx, 0.0), (-ly / 2.0, ly / 2.0), (-hz / 2.0, hz / 2.0))

    # Build the symmetric 3x3 demagnetizing / stray-field tensor N_ij such that B = mu0 * (-N) * M
    # Outside the magnet: B_i = (1 / 4*pi) * sum_{j} T_{ij} * M_j
    t_mat = np.zeros((3, 3), dtype=float)
    xs = (x - bounds[0][0], x - bounds[0][1])
    ys = (y - bounds[1][0], y - bounds[1][1])
    zs = (z - bounds[2][0], z - bounds[2][1])

    for i, dx in enumerate(xs):
        sx = 1.0 if i == 1 else -1.0     # +1 at the upper bound (dx = x - x_max)
        # Standard Engel-Herbert & Hesjedal (J. Appl. Phys. 97, 074504, 2005) exact stray-field formula:
        for j, dy in enumerate(ys):
            sy = 1.0 if j == 1 else -1.0
            for k, dz in enumerate(zs):
                sz = 1.0 if k == 1 else -1.0
                sgn = sx * sy * sz       # (-1)^(i+j+k) when indexed (min=1, max=2) -> (-1)^3 = -1 at all-min
                r = math.sqrt(dx * dx + dy * dy + dz * dz)
                if r < 1e-12:
                    continue
                # Diagonal terms: +sgn * atan2(u * v, w * r)
                t_mat[0, 0] += sgn * math.atan2(dy * dz, dx * r) if abs(dx * r) > 0 else 0.0
                t_mat[1, 1] += sgn * math.atan2(dz * dx, dy * r) if abs(dy * r) > 0 else 0.0
                t_mat[2, 2] += sgn * math.atan2(dx * dy, dz * r) if abs(dz * r) > 0 else 0.0
                # Off-diagonal terms: -sgn * ln(r + w)
                if r + dz > 1e-15:
                    val_xy = -sgn * math.log(r + dz)
                    t_mat[0, 1] += val_xy
                    t_mat[1, 0] += val_xy
                if r + dy > 1e-15:
                    val_xz = -sgn * math.log(r + dy)
                    t_mat[0, 2] += val_xz
                    t_mat[2, 0] += val_xz
                if r + dx > 1e-15:
                    val_yz = -sgn * math.log(r + dx)
                    t_mat[1, 2] += val_yz
                    t_mat[2, 1] += val_yz

    return (t_mat @ np.array([mx, my, mz], dtype=float)) / (4.0 * math.pi)


def axial_geom_factor(d_mm: float | np.ndarray, tx: float, ly: float, hz: float) -> np.ndarray:
    """Dimensionless on-axis geometric factor ``f(d) = Bx(d, 0, 0) / Br`` for ``d > 0``."""
    d = np.asarray(d_mm, dtype=float)
    hy, hz2 = ly / 2.0, hz / 2.0
    r0 = np.sqrt(d * d + hy * hy + hz2 * hz2)
    d1 = d + tx
    r1 = np.sqrt(d1 * d1 + hy * hy + hz2 * hz2)
    return (np.arctan((hy * hz2) / (d * r0)) - np.arctan((hy * hz2) / (d1 * r1))) / math.pi


@dataclass(frozen=True)
class MultiSpacerFitResult:
    br_t: float
    br_std_t: float
    d0_mm: float
    d0_std_mm: float
    b_bg_mt: float
    rms_residual_ut: float


def fit_multi_spacer_br(
    spacers_mm: list[float] | np.ndarray,
    bx_measured_mt: list[float] | np.ndarray,
    tx: float,
    ly: float,
    hz: float,
    fit_background: bool = False,
    d0_init_mm: float = g.D0_NOM,
) -> MultiSpacerFitResult:
    """Jointly fit ``Br`` (T) and effective zero-spacer sensor stand-off ``d0`` (mm)
    (and optionally ``B_bg`` if NULL zeroing was not run) from HGM09 readings ``bx_measured_mt`` (mT)
    across ``spacers_mm``."""
    s = np.asarray(spacers_mm, dtype=float)
    y_mt = np.asarray(bx_measured_mt, dtype=float)
    sign = 1.0 if y_mt[0] >= 0 else -1.0
    y_abs_t = np.abs(y_mt) * 1e-3

    # Initial guess for Br at d0_init
    f0 = float(axial_geom_factor(s[0] + d0_init_mm, tx, ly, hz))
    br_init = max(0.2, min(2.0, float(y_abs_t[0]) / max(f0, 1e-6)))

    if fit_background:
        p0 = np.array([br_init, d0_init_mm, 0.0])
        lo = np.array([0.05, 1.0, -5e-3])
        hi = np.array([2.50, 15.0, 5e-3])

        def res(p):
            return p[0] * axial_geom_factor(s + p[1], tx, ly, hz) + p[2] - y_abs_t
    else:
        p0 = np.array([br_init, d0_init_mm])
        lo = np.array([0.05, 1.0])
        hi = np.array([2.50, 15.0])

        def res(p):
            return p[0] * axial_geom_factor(s + p[1], tx, ly, hz) - y_abs_t

    sol = least_squares(res, p0, bounds=(lo, hi), xtol=1e-12, ftol=1e-12, gtol=1e-12)
    dof = max(1, len(s) - len(sol.x))
    s2 = float(np.sum(sol.fun ** 2)) / dof
    try:
        cov = s2 * np.linalg.inv(sol.jac.T @ sol.jac)
        stds = np.sqrt(np.maximum(0.0, np.diag(cov)))
    except np.linalg.LinAlgError:
        stds = np.zeros_like(sol.x)

    rms_ut = float(np.sqrt(np.mean(sol.fun ** 2))) * 1e6
    return MultiSpacerFitResult(
        br_t=sign * float(sol.x[0]),
        br_std_t=float(stds[0]),
        d0_mm=float(sol.x[1]),
        d0_std_mm=float(stds[1]),
        b_bg_mt=float(sol.x[2] * 1e3) if fit_background else 0.0,
        rms_residual_ut=rms_ut,
    )


def single_spacer_br(bx_mt: float, spacer_s_mm: float, d0_calibrated_mm: float,
                     tx: float, ly: float, hz: float) -> float:
    """Fast single-spacer batch Br calculation (Tesla) once ``d0_calibrated_mm`` is known."""
    f = float(axial_geom_factor(spacer_s_mm + d0_calibrated_mm, tx, ly, hz))
    return (bx_mt * 1e-3) / f


def estimate_magnetization_tilt_deg(
    bz_0_mt: float,
    bz_180_mt: float,
    br_t: float,
    spacer_s_mm: float,
    d0_mm: float,
    tx: float,
    ly: float,
    hz: float,
) -> float:
    """Estimate vertical magnetization tilt angle ``theta_z`` (degrees) with the probe in the 90-deg ``BZ`` arm
    from two measurements rotated 180 deg around the X-axis (``bz_0_mt`` and ``bz_180_mt``).

    Subtracting the 180-deg flip cancels any small probe roll offset ``alpha * Bx`` while doubling
    the true magnet transverse component ``(bz_0 - bz_180) / 2``!
    """
    bz_true_t = 0.5 * (bz_0_mt - bz_180_mt) * 1e-3
    # Unit transverse sensitivity g_zz(d) = Bz(d, 0, 0) for M = (0, 0, 1 T)
    g_zz = float(cuboid_field_3d((spacer_s_mm + d0_mm, 0.0, 0.0), tx, ly, hz, (0.0, 0.0, 1.0))[2])
    mz_t = bz_true_t / g_zz
    return math.degrees(math.atan2(mz_t, abs(br_t)))


class HGM09SerialClient:
    """Minimal client for the MAGSYS HGM09s's virtual serial port (operating manual, chapter 7).

    In the gaussmeter's setup menu, set the USB mode to serial first.  (On our HGM09s, firmware "151012 2.1",
    COMPUTER is another mode, without a serial port; the 2010 manual knows only that name.)  Tried on that
    instrument on 2026-12-27: a new reading comes every 100 ms, smoothed so that each closes a quarter of the gap to
    the true value; a range change takes about 0.1 s to show; and :MODE DC goes back to the 4500 mT range, about
    0.35 s later.  Automatic range did not work there: :RANG:AUTO changes nothing, and :PAR:RANG AUTO reports AUTO
    but stays on the 4500 mT range.  So choose the range."""

    USB_ID = (0x04D8, 0xFE78)             # vendor and product, from the maker's driver
    RANGES_MT = (10, 100, 1000, 4500)     # ranges 1 to 4; the instrument's own numbers are 0 to 3
    NULL_S = 5.0                          # the null balance takes about 4 s
    SETTLE_S = 3.0                        # the smoothing is then within 0.1 % of a change
    PERIOD_S = 0.1                        # a new reading
    MODE_S = 1.0                          # :MODE resets the range within 0.35 s; a range set before that is lost

    @classmethod
    def find_port(cls) -> str:
        """The gaussmeter's serial port, told from other instruments' by its USB identity."""
        from serial.tools import list_ports
        found = [p.device for p in list_ports.comports() if (p.vid, p.pid) == cls.USB_ID]
        if len(found) != 1:
            raise RuntimeError(f"{len(found)} gaussmeter ports found: is it connected, on, and in serial USB mode?")
        return found[0]

    def __init__(self, port: str | None = None, baudrate: int = 9600, timeout: float = 2.0):
        import serial  # lazy import so offline analysis requires no pyserial
        port = port or self.find_port()
        self._ser = serial.Serial(port=port, baudrate=baudrate, timeout=timeout)

    def query(self, cmd: str) -> str:
        self.send(cmd)
        return self._ser.readline().decode("ascii", errors="replace").strip()

    def send(self, cmd: str) -> None:
        self._ser.write((cmd.strip() + "\r\n").encode("ascii"))

    def configure_dc_tesla(self, full_scale_mt: int) -> str:
        """DC field in tesla, on the range with this full scale (10, 100, 1000 or 4500 mT)."""
        if full_scale_mt not in self.RANGES_MT:
            raise ValueError(f"full_scale_mt must be one of {self.RANGES_MT}")
        idn = self.query("*IDN?")
        self.send(":MODE DC")
        self.send(":UNIT TESL")
        time.sleep(self.MODE_S)
        index = self.RANGES_MT.index(full_scale_mt)
        self.send(f":RANG:SET {index}")
        held = 0
        for _ in range(30):
            got = self.query(":RANG?")
            held = held + 1 if got == str(index) else 0
            if held == 5:                 # and it stays there
                break
            time.sleep(self.PERIOD_S)
        else:
            raise RuntimeError(f"asked for range {index}, the gaussmeter reports {got!r}")
        return idn

    def zero_null(self) -> None:
        """Null balance, with every magnet well away; returns when it should have finished."""
        self.send(":NULL")
        time.sleep(self.NULL_S)

    def read_mt(self, n_avg: int = 10, settle_s: float = SETTLE_S) -> float:
        """The field in mT: waits ``settle_s`` for the reading to settle, then averages ``n_avg`` new readings."""
        time.sleep(settle_s)
        vals = []
        for _ in range(n_avg):
            vals.append(float(self.query(":MEAS?")) * 1e3)
            time.sleep(self.PERIOD_S)
        return float(np.mean(vals))

    def close(self) -> None:
        self._ser.close()


if __name__ == "__main__":
    print("MAGSYS HGM09 Br Harness — Nominal Field & Range Table (d0 = 5.00 mm)")
    print("-" * 86)
    spacers = (0.0,) + g.SPACERS_MM
    hdr = f"{'Magnet piece':30s} {'Br(T)':>5s} | " + "  ".join(f"S={int(s):2d}mm" for s in spacers)
    print(hdr)
    print("-" * 86)
    for m in g.CATALOG_MAGNETS:
        b_mt = [m.br_nom_t * 1e3 * float(axial_geom_factor(s + g.D0_NOM, m.tx, m.ly, m.hz)) for s in spacers]
        row = "  ".join(f"{v:6.2f}" for v in b_mt)
        print(f"{m.name:30s} {m.br_nom_t:5.2f} | {row}  mT")
