"""Target-field design of gradient windings in a stack of boards (B0 along x, bore along z).

Frame as magnet_holder/geometry_rev4.py: x along B0, y up, z along the bore.  Every gradient is of Bx:
Gx = dBx/dx, Gy = dBx/dy, Gz = dBx/dz.

Each winding surface carries a stream function psi (current density J = grad psi x n):
* ``Plane``: a rectangle normal to y (a board layer at height y, ``normal=1``) or normal to x (a wall at
  x, ``normal=0``: traces on every layer plus pins between them), psi in a sine basis that vanishes on
  its edges.  Its half-width W runs across the other transverse axis, centred on 0.
* ``Perimeter``: one closed surface following the slot's outline (the shield), psi periodic around the
  outline (Fourier) and zero at the ends in z (sine), so its currents wrap the corners.

A stream-function sheet is a dipole sheet (moment psi dA along the surface normal), so any field
component at any point is a linear map of the coefficients.  ``solve`` minimises
|A c - b|^2 (+ w^2 |rows that must vanish|^2) + lam * P(c), P the Joule power of a full copper sheet
(diagonal in these bases), sweeps lam and keeps the smoothest solution whose Bx stays within LIN of
the ideal gradient over the water.  A winding of pitch p needs I >= p max|grad psi| per unit gradient,
so efficiency (T/m per A) is pitch-limited, per surface.

Checked: a dipole sheet against Biot-Savart for a loop (1e-5), the perimeter surface against rings
(1e-4), and solved patterns cut into wire loops against Biot-Savart (model_gradient_study.py).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from magnet_holder import geometry_rev4 as _g  # noqa: E402

MU0 = 4e-7 * math.pi
RHO_CU = 1.72e-8
GAMMA_BAR = 42.577e6

R_S, Z_S = 2.1e-3, 2.5e-3          # the water: r <= 2.1 mm, |z| <= 2.5 mm (docs/Magnet_Rev4_Eight_Bar_Halbach.md)
LIN = 0.05                          # Bx within 5 % of G * the span over the water

# the plus slot (docs/Gradient_Set_3D.md), as the holder cuts it: every wall WALL_SLOT from a pocket
XA, YA = _g.SLOT_XA * 1e-3, _g.SLOT_YA * 1e-3      # x-arms: |x| <= XA for |y| <= YA
XB, YB = _g.SLOT_XB * 1e-3, _g.SLOT_YB * 1e-3      # y-arms: |x| <= XB for |y| <= YB


def targets(n_r=5, n_phi=12, n_z=7):
    pts = [(0.0, 0.0, z) for z in np.linspace(-Z_S, Z_S, n_z)]
    for r in np.linspace(R_S / n_r, R_S, n_r):
        for ph in np.linspace(0, 2 * math.pi, n_phi, endpoint=False):
            for z in np.linspace(-Z_S, Z_S, n_z):
                pts.append((r * math.cos(ph), r * math.sin(ph), z))
    return np.array(pts)


def dipole_B(P, src, n=1):
    """(len(P), len(src), 3): B at P from a unit dipole at each src pointing along axis n."""
    R = P[:, None, :] - src[None, :, :]
    r2 = np.einsum("nki,nki->nk", R, R)
    r5 = r2 * r2 * np.sqrt(r2)
    k = MU0 / (4 * math.pi)
    out = k * 3 * R[..., n][..., None] * R / r5[..., None]
    out[..., n] -= k * r2 / r5
    return out


class Plane:
    def __init__(self, y, W, L, M=24, N=96, dx=0.1e-3, dz=0.2e-3, normal=1, pitch=0.35e-3, name="", xc=0.0):
        self.y, self.W, self.L, self.M, self.N, self.normal = y, W, L, M, N, normal
        self.pitch, self.name, self.xc = pitch, name, xc          # xc: the centre along u (x on a board, y on a wall)
        self.xg = np.arange(-W + dx / 2, W, dx)
        self.zg = np.arange(-L / 2 + dz / 2, L / 2, dz)
        self.dA = dx * dz
        self.kx = np.arange(1, M + 1) * math.pi / (2 * W)
        self.kz = np.arange(1, N + 1) * math.pi / L
        self.sx = np.sin(np.outer(self.xg + W, self.kx))
        self.sz = np.sin(np.outer(self.zg + L / 2, self.kz))
        self.pw = (W * L / 2) * (self.kx[:, None] ** 2 + self.kz[None, :] ** 2)    # int |grad phi|^2 dA, diagonal
        self.nb = M * N

    def points(self, u, z):
        c = np.full(np.size(u), self.y)
        return np.column_stack([c, self.xc + u, z]) if self.normal == 0 else np.column_stack([self.xc + u, c, z])

    def field_matrix(self, P, comp=0):
        """(len(P), nb): the B component ``comp`` (an int, or one per point) at P per unit coefficient."""
        out = np.zeros((len(P), self.M, self.N))
        for i0 in range(0, len(self.xg), 8):
            xs = self.xg[i0:i0 + 8]
            X, Z = np.meshgrid(xs, self.zg, indexing="ij")
            Bf = dipole_B(P, self.points(X.ravel(), Z.ravel()), self.normal)
            Kb = Bf[np.arange(len(P)), :, comp] if np.ndim(comp) else Bf[..., comp]
            Kb = Kb.reshape(len(P), len(xs), len(self.zg)) * self.dA
            out += np.einsum("nxj,xi->nij", np.einsum("nxz,zj->nxj", Kb, self.sz), self.sx[i0:i0 + 8])
        return out.reshape(len(P), -1)

    def psi_grad(self, c, nx=89, nz=481):
        C = c.reshape(self.M, self.N)
        x = np.linspace(-self.W, self.W, nx)
        z = np.linspace(-self.L / 2, self.L / 2, nz)
        sx = np.sin(np.outer(x + self.W, self.kx)); cx = np.cos(np.outer(x + self.W, self.kx)) * self.kx
        sz = np.sin(np.outer(z + self.L / 2, self.kz)); cz = np.cos(np.outer(z + self.L / 2, self.kz)) * self.kz
        return x, z, sx @ C @ sz.T, cx @ C @ sz.T, sx @ C @ cz.T

    def grad_max(self, c):
        return float(np.max(np.hypot(*self.psi_grad(c)[3:])))

    def current_density(self, c, h):
        """Points and J (A/m per unit coefficient scale) on an h grid, for the inductance."""
        nx, nz = int(round(2 * self.W / h)), int(round(self.L / h))
        x = np.linspace(-self.W + h / 2, self.W - h / 2, nx)
        z = np.linspace(-self.L / 2 + h / 2, self.L / 2 - h / 2, nz)
        C = c.reshape(self.M, self.N)
        sx = np.sin(np.outer(x + self.W, self.kx)); cx = np.cos(np.outer(x + self.W, self.kx)) * self.kx
        sz = np.sin(np.outer(z + self.L / 2, self.kz)); cz = np.cos(np.outer(z + self.L / 2, self.kz)) * self.kz
        gu, gz = (cx @ C @ sz.T).ravel(), (sx @ C @ cz.T).ravel()
        X, Z = np.meshgrid(x, z, indexing="ij")
        s = 1.0 if self.normal == 1 else -1.0          # J = grad psi x n: (-gz, gu) on a board, (gz, -gu) on a wall
        Ju, Jz = -s * gz, s * gu
        zero = np.zeros_like(Ju)
        J = np.column_stack([zero, Ju, Jz]) if self.normal == 0 else np.column_stack([Ju, zero, Jz])
        return self.points(X.ravel(), Z.ravel()), J


def plus(xa=XA, ya=YA, xb=XB, yb=YB):
    """The slot's outline, counter-clockwise."""
    return [(xa, -ya), (xa, ya), (xb, ya), (xb, yb), (-xb, yb), (-xb, ya), (-xa, ya), (-xa, -ya), (-xb, -ya),
            (-xb, -yb), (xb, -yb), (xb, -ya)]


def edges(v):
    """(start, end, (normal axis, outward sign)) of each edge of a counter-clockwise outline."""
    out = []
    for i in range(len(v)):
        (x0, y0), (x1, y1) = v[i], v[(i + 1) % len(v)]
        nx, ny = np.sign(y1 - y0), -np.sign(x1 - x0)
        out.append(((x0, y0), (x1, y1), (0, nx) if nx != 0 else (1, ny)))
    return out


class Perimeter:
    def __init__(self, inset=0.25e-3, L=48e-3, K=48, N=80, ds=0.1e-3, dz=0.15e-3, pitch=0.35e-3, name="shield"):
        self.L, self.K, self.N, self.pitch, self.name = L, K, N, pitch, name
        v = plus(XA - inset, YA - inset, XB - inset, YB - inset)
        pts, axis, sgn, s, acc = [], [], [], [], 0.0
        for (x0, y0), (x1, y1), (ax, sg) in edges(v):
            ln = math.hypot(x1 - x0, y1 - y0)
            n = max(1, int(round(ln / ds)))
            t = (np.arange(n) + 0.5) / n
            pts.append(np.column_stack([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t]))
            axis += [ax] * n; sgn += [sg] * n
            s.append(acc + ln * t); acc += ln
        self.xy, self.axis, self.sgn = np.vstack(pts), np.array(axis), np.array(sgn, float)
        self.s, self.P = np.concatenate(s), acc
        self.ds, self.dz = self.P / len(self.s), dz
        self.zg = np.arange(-L / 2 + dz / 2, L / 2, dz)
        self.ks = 2 * math.pi * np.arange(0, K + 1) / self.P
        self.Bs = np.hstack([np.cos(np.outer(self.s, self.ks)), np.sin(np.outer(self.s, self.ks[1:]))])
        self.kss = np.concatenate([self.ks, self.ks[1:]])
        self.kz = np.arange(1, N + 1) * math.pi / L
        self.sz = np.sin(np.outer(self.zg + L / 2, self.kz))
        norm_s = np.where(self.kss == 0, self.P, self.P / 2)
        self.pw = (norm_s[:, None] * (L / 2)) * (self.kss[:, None] ** 2 + self.kz[None, :] ** 2)
        self.nb = self.Bs.shape[1] * N

    def field_matrix(self, P, comp=0):
        out = np.zeros((len(P), self.Bs.shape[1], self.N))
        for ax in (0, 1):
            idx = np.nonzero(self.axis == ax)[0]
            for i0 in range(0, len(idx), 16):
                ii = idx[i0:i0 + 16]
                S, Z = np.meshgrid(ii, self.zg, indexing="ij")
                src = np.column_stack([self.xy[S.ravel(), 0], self.xy[S.ravel(), 1], Z.ravel()])
                Bf = dipole_B(P, src, ax)
                Kb = Bf[np.arange(len(P)), :, comp] if np.ndim(comp) else Bf[..., comp]
                Kb = Kb.reshape(len(P), len(ii), len(self.zg)) * (self.ds * self.dz) * self.sgn[ii][None, :, None]
                out += np.einsum("nsj,si->nij", np.einsum("nsz,zj->nsj", Kb, self.sz), self.Bs[ii])
        return out.reshape(len(P), -1)

    def grad_max(self, c):
        C = c.reshape(self.Bs.shape[1], self.N)
        dBs = np.hstack([-np.sin(np.outer(self.s, self.ks)) * self.ks, np.cos(np.outer(self.s, self.ks[1:])) * self.ks[1:]])
        z = np.linspace(-self.L / 2, self.L / 2, 481)
        sz = np.sin(np.outer(z + self.L / 2, self.kz)); cz = np.cos(np.outer(z + self.L / 2, self.kz)) * self.kz
        return float(np.max(np.hypot(dBs @ C @ sz.T, self.Bs @ C @ cz.T)))


def solve(At, b, pw, span, extra=None, w=0.0, lin=LIN):
    """Smoothest coefficients (largest lam) whose fit to b over the targets is within lin * span;
    ``extra`` rows are pushed toward zero with weight w.  None if no lam reaches lin."""
    d = 1.0 / np.sqrt(pw)
    A, rhs = At, b
    if extra is not None and w > 0:
        A = np.vstack([At, w * extra]); rhs = np.concatenate([b, np.zeros(len(extra))])
    U, sig, Vt = np.linalg.svd(A * d[None, :], full_matrices=False)
    ub = U.T @ rhs
    scale = np.mean(sig ** 2)
    best = None
    for lam in np.logspace(-12, 0, 49):
        c = d * (Vt.T @ (sig / (sig ** 2 + lam * scale) * ub))
        if np.max(np.abs(At @ c - b)) / span <= lin:
            best = c
    return best


def target_rhs(g, P=None):
    P = targets() if P is None else P
    i = {"x": 0, "y": 1, "z": 2}[g]
    return P[:, i], (R_S if g != "z" else Z_S)


def split(surfs, c):
    out, k = [], 0
    for s in surfs:
        out.append(c[k:k + s.nb]); k += s.nb
    return out


def winding(surfs, c, t=35e-6, w=0.20e-3):
    """Efficiency (T/m per A), the current per unit gradient each surface would need, and R (ohm, 1 oz,
    0.20 mm traces at each surface's pitch), for a solution at unit gradient."""
    cs = split(surfs, c)
    need = [s.pitch * s.grad_max(ci) for s, ci in zip(surfs, cs)]
    eta = 1.0 / max(need)
    R = sum(RHO_CU * s.pitch / (t * w) * float(s.pw.ravel() @ ci ** 2) for s, ci in zip(surfs, cs)) * eta ** 2
    return eta, R, need


def inductance(surfs, c, eta, h=0.25e-3):
    """Continuous-sheet estimate over Planes: (mu0/4pi) sum J.J'/r dA dA' at unit gradient, times eta^2."""
    pts, Js = [], []
    for s, ci in zip(surfs, split(surfs, c)):
        if isinstance(s, Plane):
            p, J = s.current_density(ci, h)
            pts.append(p); Js.append(J)
    p, J = np.vstack(pts), np.vstack(Js)
    tot = 0.0
    for i0 in range(0, len(p), 2000):
        d = p[i0:i0 + 2000, None, :] - p[None, :, :]
        r = np.sqrt(np.einsum("ijk,ijk->ij", d, d))
        with np.errstate(divide="ignore"):
            inv = np.where(r > 0, 1.0 / r, 0.0)
        tot += np.sum((J[i0:i0 + 2000] @ J.T) * inv) * h ** 4
    tot += np.sum(J * J) * 2.9732 * h ** 3                # self cells: int int 1/r over a square = 2.9732 h^3
    return MU0 / (4 * math.pi) * tot * eta ** 2


def biot_savart(P, loops, I=1.0):
    B = np.zeros((len(P), 3))
    for pts in loops:
        a, b = pts[:-1], pts[1:]
        R = P[:, None, :] - ((a + b) / 2)[None]
        r3 = np.linalg.norm(R, axis=2) ** 3
        B += MU0 * I / (4 * math.pi) * np.sum(np.cross((b - a)[None], R) / r3[..., None], axis=1)
    return B


def contour_loops(pl, c, I, nx=401, nz=1201, phase=0.5):
    """A Plane's stream function cut into wire loops one current step I apart, each oriented along J;
    the first loop on each side of zero at phase * I."""
    import contourpy
    x, z, psi, gu, gz = pl.psi_grad(c, nx=nx, nz=nz)
    lo, hi = psi.min(), psi.max()
    levels = list(np.arange(phase * I, hi, I)) + list(-np.arange(phase * I, -lo, I))
    gen = contourpy.contour_generator(z, x, psi)
    s = 1.0 if pl.normal == 1 else -1.0
    out = []
    for lv in levels:
        for line in gen.lines(lv):
            zz, uu = line[:, 0], line[:, 1]
            i = np.clip(np.searchsorted(x, uu[0]), 0, len(x) - 1); k = np.clip(np.searchsorted(z, zz[0]), 0, len(z) - 1)
            if -s * gz[i, k] * (uu[1] - uu[0]) + s * gu[i, k] * (zz[1] - zz[0]) < 0:
                uu, zz = uu[::-1], zz[::-1]
            out.append(pl.points(uu, zz))
    return out
