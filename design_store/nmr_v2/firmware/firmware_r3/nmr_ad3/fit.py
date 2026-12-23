"""Least-squares fits of relaxation curves, with uncertainties (WP5).  numpy only.

``fit_exponential`` fits y = A exp(-t / T) (+ C) by Levenberg-Marquardt on (A, 1/T, C), starting
from a log-linear fit, and returns the parameters with their standard errors from the covariance
(J^T J)^-1 s^2, where s is the given per-point sigma or, if none is given, the residual rms (then
the errors assume the model is right and the noise white).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


class FitError(RuntimeError):
    """The data cannot be fitted (too few points, no decay, no convergence)."""


@dataclass(frozen=True)
class ExpFit:
    amplitude: float
    t_s: float                      # the time constant (T2 for a CPMG train)
    offset: float
    amplitude_err: float
    t_err_s: float
    offset_err: float               # 0 when the offset was not fitted
    chi2_reduced: float             # with the sigma used (1.0 by construction when it was estimated)
    residual_rms: float
    n: int
    iterations: int

    def model(self, t: np.ndarray) -> np.ndarray:
        return self.amplitude * np.exp(-np.asarray(t, dtype=np.float64) / self.t_s) + self.offset

    def describe(self, unit: str = "ms", scale: float = 1e3) -> str:
        return (f"A = {self.amplitude:.4g} +- {self.amplitude_err:.2g}, T = {self.t_s * scale:.4g} +- "
                f"{self.t_err_s * scale:.2g} {unit}" + (f", C = {self.offset:.3g} +- {self.offset_err:.2g}"
                                                        if self.offset_err else "")
                + f" ({self.n} points, residual rms {self.residual_rms:.3g})")


def fit_exponential(t: np.ndarray, y: np.ndarray, sigma: float | np.ndarray | None = None, offset: bool = False,
                    max_iter: int = 200, p0: tuple[float, ...] | None = None) -> ExpFit:
    """``p0`` = (A, T[, C]) replaces the log-linear start (a recovery curve, which crosses zero,
    has no log-linear start)."""
    t = np.asarray(t, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    npar = 3 if offset else 2
    if len(t) != len(y) or len(t) < npar + 1:
        raise FitError(f"{len(y)} points cannot fit {npar} parameters")
    w = np.ones_like(y) if sigma is None else 1.0 / np.broadcast_to(np.asarray(sigma, dtype=np.float64), y.shape)

    # start: log-linear on the points above a tenth of the first one's magnitude
    sgn = 1.0 if y[: max(3, len(y) // 10)].mean() >= 0 else -1.0
    keep = sgn * y > 0.1 * abs(y[0]) if abs(y[0]) > 0 else sgn * y > 0
    if keep.sum() >= 2:
        slope, icpt = np.polyfit(t[keep], np.log(sgn * y[keep]), 1)
        rate = -slope if slope < 0 else 1.0 / max(t.max() - t.min(), 1e-12)
        amp = sgn * math.exp(icpt)
    else:
        rate, amp = 1.0 / max(t.max() - t.min(), 1e-12), y[0]
    p = np.array([amp, rate, 0.0][:npar])
    if p0 is not None:
        p = np.array([p0[0], 1.0 / p0[1]] + ([p0[2] if len(p0) > 2 else 0.0] if offset else []), dtype=np.float64)

    def resid(p: np.ndarray) -> np.ndarray:
        m = p[0] * np.exp(-p[1] * t) + (p[2] if offset else 0.0)
        return (y - m) * w

    def jac(p: np.ndarray) -> np.ndarray:
        e = np.exp(-p[1] * t)
        cols = [e, -p[0] * t * e] + ([np.ones_like(t)] if offset else [])
        return np.stack(cols, axis=1) * w[:, None]

    lam = 1e-3
    r = resid(p)
    cost = float(r @ r)
    it = 0
    for it in range(1, max_iter + 1):
        j = jac(p)
        a = j.T @ j
        g = j.T @ r
        step = np.linalg.solve(a + lam * np.diag(np.diag(a) + 1e-300), g)
        p_new = p + step
        if p_new[1] <= 0:
            lam *= 10
            continue
        r_new = resid(p_new)
        c_new = float(r_new @ r_new)
        if c_new < cost:
            converged = abs(cost - c_new) <= 1e-12 * max(cost, 1e-300) or np.all(np.abs(step) <= 1e-10 * (np.abs(p) + 1e-300))
            p, r, cost = p_new, r_new, c_new
            lam = max(lam / 10, 1e-12)
            if converged:
                break
        else:
            lam *= 10
            if lam > 1e12:
                break
    else:
        raise FitError(f"no convergence in {max_iter} iterations")
    if p[1] <= 0:
        raise FitError("the fitted decay rate is not positive")
    dof = len(y) - npar
    chi2_red = cost / dof
    s2 = 1.0 if sigma is not None else chi2_red
    cov = np.linalg.inv(jac(p).T @ jac(p)) * s2
    err = np.sqrt(np.clip(np.diag(cov), 0, None))
    raw_rms = float(np.sqrt(np.mean(((y - (p[0] * np.exp(-p[1] * t) + (p[2] if offset else 0.0)))) ** 2)))
    return ExpFit(float(p[0]), float(1.0 / p[1]), float(p[2]) if offset else 0.0, float(err[0]),
                  float(err[1] / p[1] ** 2), float(err[2]) if offset else 0.0,
                  float(chi2_red) if sigma is not None else 1.0, raw_rms, len(y), it)
