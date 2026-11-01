"""Two-dimensional relaxation and diffusion experiments: a preparation swept over its indirect
variable, each point a CPMG train in the direct dimension (docs/Preparation_Acquisition_Sequences.md
section 14).

    T1-T2   inversion or saturation recovery, tau swept       S(tau, t) = sum F (1 - 2 e^-tau/T1) e^-t/T2
    D-T2    PGSE or PGSTE, the lobes' length (or current)      S(b, t)   = sum F e^-bD e^-t/T2
    T2-T2   ``prep.run_t2t2``, n1 swept                         S(t1, t)  = sum F e^-t1/T2a e^-t/T2b

Every sweep integrates each point with its strongest point's matched-filter template and puts every
point on that point's phase, so a point keeps its sign (an inverted one stays negative); the rows,
stacked, are the dataset (``Dataset2D``).  ``Dataset2D.invert`` is the 2D inverse Laplace transform
of MRSpinDynamics (``spin_dynamics.analysis``: its kernels, its nonnegative Tikhonov solve and its
discrepancy-principle choice of the strength), on the data projected on the kernels' leading
singular vectors first (Venkataramanan, Song and Huerlimann, IEEE Trans. Signal Process. 50, 1017,
2002), so the solves are small.

On the W1 -> CH1 bench there are no spins: ``SyntheticSample`` writes each point's echoes as a
sample of several components would give them (``CPMGParams.synthetic_profile``), so a sweep and its
inversion are checked end to end against a known answer.

    res = run_t1t2(ad3, params, taus, sample=SyntheticSample.two_pools())
    m = res.invert()
    print(m.describe())
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from . import cpmg
from . import prep as pr


# ------------------------------------------------------------------ the synthetic sample
@dataclass(frozen=True)
class Component:
    fraction: float
    t1_s: float
    t2_s: float
    d_m2_s: float = 0.0


@dataclass(frozen=True)
class SyntheticSample:
    """Components whose signals add (no exchange); ``amplitude`` is the whole sample's first-echo
    gate value at full recovery (a fraction of the 90: W1's AM is not linear near 0, so >= 0.3)."""
    components: tuple[Component, ...]
    amplitude: float = 0.5

    @staticmethod
    def two_pools() -> "SyntheticSample":
        """A fast, freely diffusing pool and a slow, restricted one, resolvable in every 2D map."""
        return SyntheticSample((Component(0.6, 60e-3, 15e-3, 2.3e-9), Component(0.4, 300e-3, 60e-3, 0.3e-9)))

    def profile(self, echo_times_s: np.ndarray, weight: Callable[[Component], float]) -> tuple[float, ...]:
        """Echo k's gate value: sum over components of amplitude f w(c) exp(-t_k / T2)."""
        t = np.asarray(echo_times_s, dtype=np.float64)
        v = sum(self.amplitude * c.fraction * weight(c) * np.exp(-t / c.t2_s) for c in self.components)
        return tuple(float(x) for x in np.asarray(v))


# ------------------------------------------------------------------ the inversion (MRSpinDynamics)
def spin_dynamics_ilt() -> tuple[Any, Any]:
    """MRSpinDynamics' ``spin_dynamics.analysis`` (ilt, regularization): installed, or its source
    tree named by the SPIN_DYNAMICS_SRC environment variable (.../PythonSpinDynamics/src).  Its
    nonnegative solves need SciPy."""
    try:
        from spin_dynamics.analysis import ilt, regularization
    except ImportError:
        import os
        import sys
        src = os.environ.get("SPIN_DYNAMICS_SRC")
        if not src:
            raise ImportError("the 2D inversion uses MRSpinDynamics (spin_dynamics.analysis): pip install -e "
                              "<MRSpinDynamics>/PythonSpinDynamics, or set SPIN_DYNAMICS_SRC to its src folder") from None
        sys.path.insert(0, src)
        from spin_dynamics.analysis import ilt, regularization
    return ilt, regularization


def kernel(kind: str, x: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """K[i, a] for the sample x_i and the grid value a, from MRSpinDynamics' kernels."""
    ilt, _ = spin_dynamics_ilt()
    if kind in ("inversion", "saturation"):
        return ilt.t1_kernel(x, grid, mode=kind)
    if kind == "diffusion":
        return ilt.diffusion_kernel(x, grid)
    if kind == "t2":
        return ilt.t2_kernel(x, grid)
    raise ValueError(f"kernel {kind!r} is not inversion, saturation, diffusion or t2")


def _compress(k: np.ndarray, rtol: float, cap: int) -> tuple[np.ndarray, np.ndarray]:
    """(U_s, U_s^T K): the kernel's leading left singular vectors and the kernel projected on them."""
    u, sv, _ = np.linalg.svd(k, full_matrices=False)
    keep = max(1, min(cap, int(np.sum(sv > rtol * sv[0]))))
    return u[:, :keep], u[:, :keep].T @ k


def ilt2d(k1: np.ndarray, k2: np.ndarray, data: np.ndarray, sigma: float, grid1: np.ndarray, grid2: np.ndarray,
          strengths: Any = None, rtol: float = 1e-4, cap: int = 20) -> tuple[np.ndarray, float, float]:
    """(F, the selected strength, the full data's mean squared residual in units of the noise) for
    data ~= K1 F K2^T, F >= 0, by MRSpinDynamics' ``select_regularization_2d`` (Tikhonov, curvature
    penalty, the largest strength whose residual is within the noise).  Both dimensions are first
    projected on their kernels' leading singular vectors (Venkataramanan, Song and Huerlimann 2002),
    which keeps the noise white at ``sigma`` and shrinks a 10 x 800 dataset to at most 20 x 20, so
    each nonnegative solve takes well under a second."""
    _, reg = spin_dynamics_ilt()
    u1, k1c = _compress(k1, rtol, cap)
    u2, k2c = _compress(k2, rtol, cap)
    dc = u1.T @ data @ u2
    rms = float(np.sqrt(np.mean(dc ** 2)))
    snr = math.sqrt(max(rms ** 2 / sigma ** 2 - 1.0, 1e-6))        # so that its noise estimate is sigma
    sel = reg.select_regularization_2d(dc, np.arange(dc.shape[0], dtype=float), np.arange(dc.shape[1], dtype=float),
                                       grid1, grid2, snr=snr, kernel1=k1c, kernel2=k2c,
                                       strengths=np.logspace(-9, 1, 21) if strengths is None else strengths)
    f = sel.result.distribution
    resid = data - k1 @ f @ k2.T
    return f, float(sel.selected_strength), float(np.mean((resid / sigma) ** 2))


@dataclass(frozen=True)
class Peak:
    fraction: float                 # of the map's total
    amplitude_v: float
    x1: float                       # log-mean over the peak, indirect axis (T1 s, D m^2/s or T2a s)
    x2: float                       # log-mean, T2 (s)


def _peaks(f: np.ndarray, g1: np.ndarray, g2: np.ndarray, threshold: float) -> list[Peak]:
    """Connected regions (8-neighbour) above ``threshold`` of the maximum, largest first."""
    mask = f > threshold * f.max() if f.max() > 0 else np.zeros_like(f, bool)
    seen = np.zeros_like(mask)
    total = f.sum()
    out = []
    for i0, j0 in zip(*np.nonzero(mask)):
        if seen[i0, j0]:
            continue
        stack, cells = [(i0, j0)], []
        seen[i0, j0] = True
        while stack:
            i, j = stack.pop()
            cells.append((i, j))
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    a, b = i + di, j + dj
                    if 0 <= a < f.shape[0] and 0 <= b < f.shape[1] and mask[a, b] and not seen[a, b]:
                        seen[a, b] = True
                        stack.append((a, b))
        ii, jj = np.array(cells).T
        w = f[ii, jj]
        out.append(Peak(float(w.sum() / total), float(w.sum()), float(np.exp((w * np.log(g1[ii])).sum() / w.sum())),
                        float(np.exp((w * np.log(g2[jj])).sum() / w.sum()))))
    return sorted(out, key=lambda p: -p.fraction)


AXES = {"inversion": ("T1", "s"), "saturation": ("T1", "s"), "diffusion": ("D", "m^2/s"), "t2": ("T2 (first)", "s")}


@dataclass
class Map2D:
    kind: str                       # the indirect kernel
    grid1: np.ndarray               # T1, D or T2a
    grid2: np.ndarray               # T2
    f_v: np.ndarray                 # (len(grid1), len(grid2)), volts per grid cell
    strength: float                 # the Tikhonov strength the discrepancy principle selected
    chi2: float                     # mean squared residual per point, in units of the noise (1 = at the noise)
    peaks: list[Peak]

    def describe(self) -> str:
        name, unit = AXES[self.kind]
        lines = [f"2D map {name}-T2: {len(self.grid1)} x {len(self.grid2)}, strength {self.strength:.3g}, "
                 f"residual {self.chi2:.3f} x the noise power"]
        for k, p in enumerate(self.peaks):
            x1 = f"{p.x1 * 1e3:.4g} ms" if unit == "s" else f"{p.x1:.3g} {unit}"
            lines.append(f"  peak {k + 1}: {p.fraction * 100:5.1f} %  {name} {x1}, T2 {p.x2 * 1e3:.4g} ms")
        return "\n".join(lines)


# ------------------------------------------------------------------ the dataset
@dataclass
class Dataset2D:
    experiment: str                 # e.g. "T1-T2 (inversion)"
    kind: str                       # the indirect kernel: inversion | saturation | diffusion | t2
    indirect: np.ndarray            # tau (s), b (s/m^2) or t1 (s)
    indirect_name: str
    setting: np.ndarray             # what was swept to get there (tau, delta_s, current_a, n1)
    setting_name: str
    echo_times_s: np.ndarray        # the direct dimension
    signal_v: np.ndarray            # (len(indirect), len(echo_times_s)), real, on one phase
    noise_v: np.ndarray             # per row, rms per echo
    meta: dict = field(default_factory=dict)
    points: list[cpmg.CPMGResult] = field(default_factory=list, repr=False)

    @property
    def sigma_v(self) -> float:
        return float(np.median(self.noise_v))

    def default_grids(self, n1: int = 40, n2: int = 40) -> tuple[np.ndarray, np.ndarray]:
        t = self.echo_times_s
        g2 = np.logspace(math.log10(max(t[0] / 3, 1e-4)), math.log10(3 * t[-1]), n2)
        x = self.indirect
        if self.kind == "diffusion":
            pos = x[x > 0]
            g1 = np.logspace(math.log10(0.1 / x.max()), math.log10(5.0 / pos.min()), n1)
        else:
            pos = x[x > 0]
            g1 = np.logspace(math.log10(pos.min() / 2), math.log10(2 * x.max()), n1)
        return g1, g2

    def invert(self, n1: int = 40, n2: int = 40, strengths: Any = None, threshold: float = 0.05,
               grids: tuple[np.ndarray, np.ndarray] | None = None) -> Map2D:
        """The 2D distribution by MRSpinDynamics' regularised inversion (``ilt2d``), and its peaks."""
        g1, g2 = grids if grids is not None else self.default_grids(n1, n2)
        k1 = kernel(self.kind, self.indirect, g1)
        k2 = kernel("t2", self.echo_times_s, g2)
        f, a, chi2 = ilt2d(k1, k2, self.signal_v, self.sigma_v, g1, g2, strengths)
        return Map2D(self.kind, g1, g2, f, a, chi2, _peaks(f, g1, g2, threshold))

    def describe(self) -> str:
        return (f"{self.experiment}: {len(self.indirect)} x {len(self.echo_times_s)} "
                f"({self.indirect_name} {self.indirect.min():.3g} to {self.indirect.max():.3g}; echoes "
                f"{self.echo_times_s[0] * 1e3:.3f} to {self.echo_times_s[-1] * 1e3:.1f} ms), noise "
                f"{self.sigma_v * 1e6:.1f} uV rms per echo")

    def save(self, path: str) -> None:
        """The arrays and a JSON header in one .npz."""
        import json
        np.savez_compressed(path, indirect=self.indirect, setting=self.setting, echo_times_s=self.echo_times_s,
                            signal_v=self.signal_v, noise_v=self.noise_v,
                            header=json.dumps({"experiment": self.experiment, "kind": self.kind,
                                               "indirect_name": self.indirect_name, "setting_name": self.setting_name,
                                               "meta": self.meta}, default=float))

    @staticmethod
    def load(path: str) -> "Dataset2D":
        import json
        z = np.load(path)
        h = json.loads(str(z["header"]))
        return Dataset2D(h["experiment"], h["kind"], z["indirect"], h["indirect_name"], z["setting"], h["setting_name"],
                         z["echo_times_s"], z["signal_v"], z["noise_v"], h["meta"])


def _stack(results: list[cpmg.CPMGResult], ref: int) -> tuple[np.ndarray, np.ndarray]:
    phi = math.radians(results[ref].phase_deg)
    rows = np.array([(r.echoes * np.exp(1j * (math.radians(r.phase_deg) - phi))).real for r in results])
    return rows, np.array([r.noise_v for r in results])


def _sweep(ad3: Any, runs: list[tuple[cpmg.CPMGParams, Any]], first: int,
           progress: Callable[[int, cpmg.CPMGResult], Any] | None) -> list[cpmg.CPMGResult]:
    """Run every point, ``first`` (the strongest) first; its template for the rest."""
    order = [first] + [k for k in range(len(runs)) if k != first]
    out: dict[int, cpmg.CPMGResult] = {}
    template = None
    for k in order:
        p, prep = runs[k]
        out[k] = cpmg.run_cpmg(ad3, p, prep=prep, template=template)
        if template is None:
            template = out[k].template
        if progress is not None:
            progress(k, out[k])
    return [out[k] for k in range(len(runs))]


# ------------------------------------------------------------------ the experiments
def run_t1t2(ad3: Any, params: cpmg.CPMGParams, taus_s: list[float], kind: str = "inversion",
             sample: SyntheticSample | None = None, comb_periods: tuple[int, ...] = pr.COMB_PERIODS,
             progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> Dataset2D:
    """T1-T2: inversion (or saturation) recovery with tau swept, a CPMG train at each."""
    seq = cpmg.compile_cpmg(params, cpmg.read_limits(ad3))
    t = seq.echo_times_s
    runs = []
    for tau in taus_s:
        p = params
        if sample is not None:
            p = replace(params, synthetic_profile=sample.profile(t, lambda c, tau=tau: pr.recovery_factor(kind, tau, c.t1_s)))
        runs.append((p, pr.Preparation(kind, tau, comb_periods)))
    first = int(np.argmax(taus_s))
    pts = _sweep(ad3, runs, first, progress)
    rows, noise = _stack(pts, first)
    x = np.asarray(taus_s, float)
    meta = {"echo_spacing_s": seq.period_s, "n_scans": params.n_scans, "sample": _sample_meta(sample)}
    return Dataset2D(f"T1-T2 ({kind})", kind, x, "tau_s", x, "tau_s", t, rows, noise, meta, pts)


def run_dt2(ad3: Any, params: cpmg.CPMGParams, lobes: cpmg.GradientLobes, values: list[float], method: str = "pgse",
            vary: str = "delta", tau_s: float = 0.05, sample: SyntheticSample | None = None,
            progress: Callable[[int, cpmg.CPMGResult], Any] | None = None) -> Dataset2D:
    """D-T2: PGSE (lobes in the acquisition's Hahn delay, ``params.hahn_periods``) or PGSTE (lobes
    across a ``tau_s`` storage, ``params.ste_periods``), with the lobes' length (``vary="delta"``,
    the default: a timing sweep at a fixed current) or their current (``vary="current"``) swept;
    0 means no lobes.  b comes from each point's compiled lobes, so the echo times never change."""
    if method not in ("pgse", "pgste") or vary not in ("delta", "current"):
        raise cpmg.SequenceError([f"method {method!r} / vary {vary!r}: pgse|pgste and delta|current"])
    limits = cpmg.read_limits(ad3)
    runs, bs = [], []
    t = None
    extra: dict = {}
    for v in values:
        g = replace(lobes, delta_s=v) if vary == "delta" else replace(lobes, current_a=v)
        off = v <= 0
        if method == "pgse":
            p = replace(params, gradient=None if off else g)
            seq = cpmg.compile_cpmg(p, limits)
            b = 0.0 if off else seq.grad.b_s_per_m2
            prep = None
            weight = lambda c, b=b: math.exp(-b * c.d_m2_s)
            if not off:
                extra["big_delta_s"] = seq.grad.big_delta_s
        else:
            seq = cpmg.compile_cpmg(params, limits)
            gg = replace(g, current_a=0.0, delta_s=lobes.delta_s) if off else g
            seg = pr.compile_pgste(pr.Preparation("pgste", tau_s, gradient=gg), seq)
            b = seg.lobes.b_s_per_m2
            p = params
            prep = pr.Preparation("pgste", tau_s, gradient=gg,
                                  synthetic_factors=tuple(s1 * s2 for s1, s2 in pr.PGSTE_SIGNS) if sample else None)
            weight = lambda c, b=b, tm=seg.tau_mix_s: 0.5 * math.exp(-tm / c.t1_s) * math.exp(-b * c.d_m2_s)
            extra.update(big_delta_s=seg.big_delta_s, tau1_s=seg.tau1_s, tau_mix_s=seg.tau_mix_s)
        if t is None:
            t = seq.echo_times_s
        if sample is not None:
            p = replace(p, synthetic_profile=sample.profile(t, weight))
        runs.append((p, prep))
        bs.append(b)
    first = int(np.argmin(bs))
    pts = _sweep(ad3, runs, first, progress)
    rows, noise = _stack(pts, first)
    meta = {"method": method, "vary": vary, "lobes": lobes.__dict__, "n_scans": params.n_scans,
            "sample": _sample_meta(sample), **extra}
    return Dataset2D(f"D-T2 ({method.upper()}, {vary} swept)", "diffusion", np.asarray(bs), "b_s_per_m2",
                     np.asarray(values, float), "delta_s" if vary == "delta" else "current_a", t, rows, noise, meta, pts)


def from_t2t2(res: Any) -> Dataset2D:
    """``prep.run_t2t2``'s matrix as a T2-T2 dataset (indirect: the first train's n1 tE)."""
    return Dataset2D(f"T2-T2 (t_mix {res.t_mix_s * 1e3:.1f} ms)", "t2", np.asarray(res.first_echo_times_s, float),
                     "t1_s", np.asarray(res.n1, float), "n1", np.asarray(res.echo_times_s), np.asarray(res.signal_v),
                     np.array([pt.noise_v for pt in res.points]), {"t_mix_s": res.t_mix_s}, list(res.points))


def _sample_meta(sample: SyntheticSample | None) -> list | None:
    return None if sample is None else [c.__dict__ for c in sample.components]


# ------------------------------------------------------------------ a picture
def plot_map(m: Map2D, path: str, title: str = "", truth: SyntheticSample | None = None) -> None:
    """The map as filled log contours, with the synthetic sample's components marked (needs matplotlib)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    name, unit = AXES[m.kind]
    fig, ax = plt.subplots(figsize=(5.6, 4.6), dpi=130)
    y = m.grid1 * (1e3 if unit == "s" else 1.0)
    x = m.grid2 * 1e3
    z = m.f_v / m.f_v.max() if m.f_v.max() > 0 else m.f_v
    cs = ax.contourf(x, y, z, levels=np.linspace(0.02, 1, 25), cmap="viridis")
    ax.contour(x, y, z, levels=[0.05, 0.25, 0.5, 0.75], colors="w", linewidths=0.5)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("T2 (ms)")
    ax.set_ylabel(f"{name} ({'ms' if unit == 's' else unit})")
    if truth is not None:
        for c in truth.components:
            yy = {"inversion": c.t1_s * 1e3, "saturation": c.t1_s * 1e3, "diffusion": c.d_m2_s, "t2": c.t2_s * 1e3}[m.kind]
            ax.plot(c.t2_s * 1e3, yy, "r+", ms=12, mew=1.5)
    if m.kind == "t2":
        lo, hi = max(x.min(), y.min()), min(x.max(), y.max())
        ax.plot([lo, hi], [lo, hi], "w:", lw=0.8)
    for k, p in enumerate(m.peaks[:4]):
        ax.annotate(f"{p.fraction * 100:.0f} %", (p.x2 * 1e3, p.x1 * (1e3 if unit == "s" else 1.0)), color="w",
                    fontsize=8, xytext=(6, 6), textcoords="offset points")
    ax.set_title(title or f"{name}-T2", fontsize=10)
    fig.colorbar(cs, ax=ax, label="F (normalised)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
