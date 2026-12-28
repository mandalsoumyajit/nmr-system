"""A linear gradient driver for the v1.5 coil: one OPA549 power amplifier driving coil and shunt to ground, the shunt
voltage fed back (docs/Gradient_Driver_v1_5_Options.md).  Prints speed, stability, reach and heat.

The amplifier is GBW/s with one extra pole, its slew limit and its supply limits: datasheet SBOS093E, p. 3.
A real SPICE model and a bench test have to confirm it.
"""
import numpy as np

GBW, SLEW = 0.9e6, 9e6                  # Hz, V/s
G_PER_A = 0.18                          # T/m/A, the v1.5 coil (docs/Magnet_v1_5_Eight_Bar_Nylon.md)
R_COIL, L_COIL = 1.21, 2.1e-6
I_MAX, SHUNT = 4.5, 0.1


def swing_loss(i, typical=False):
    """Volts lost to (the + supply, the - supply) at i amperes: the table's 2 A and 8 A points, joined."""
    (a, b), (c, d) = ((2.7, 4.3), (1.4, 3.9)) if typical else ((3.2, 4.8), (1.7, 4.6))
    return a + (b - a) * (i - 2) / 6, c + (d - c) * (i - 2) / 6


def loop(r, l, pole=1e6):
    w = 2 * np.pi * np.logspace(3, 7, 20000)
    s = 1j * w
    t = 2 * np.pi * GBW / s / (1 + s / (2 * np.pi * pole)) * SHUNT / (r + SHUNT + s * l)
    k = np.argmin(abs(np.log(abs(t))))
    return w[k] / 2 / np.pi, 180 + np.degrees(np.unwrap(np.angle(t)))[k]


def step(r, l, vmax, pole=1e6, dt=5e-9, end=120e-6):
    n = int(end / dt)
    v = inner = i = 0.0
    out = np.empty(n)
    for k in range(n):
        dv = min(max(2 * np.pi * GBW * SHUNT * (I_MAX - i), -SLEW), SLEW)
        inner = min(max(inner + dv * dt, -vmax), vmax)
        v += (inner - v) * 2 * np.pi * pole * dt
        i += (v - i * (r + SHUNT)) / l * dt
        out[k] = i / I_MAX
    t = np.arange(n) * dt * 1e6
    late = lambda e: t[np.nonzero(abs(out - 1) > e)[0][-1]]                                 # noqa: E731
    return t[np.argmax(out > 0.9)] - t[np.argmax(out > 0.1)], 100 * (out.max() - 1), late(1e-2), late(1e-4)


def main():
    vmax = 12 - swing_loss(I_MAX)[0]
    for what, dr, dl in (("short leads", 0.15, 0.5e-6), ("long leads", 0.40, 2.0e-6)):
        f, pm = loop(R_COIL + dr, L_COIL + dl)
        rise, over, t2, t4 = step(R_COIL + dr, L_COIL + dl, vmax)
        print(f"{what}: crossover {f / 1e3:.0f} kHz, phase margin {pm:.0f} deg; 0 to {I_MAX} A: rise {rise:.1f} us, overshoot "
              f"{over:.0f} %, within 1 % after {t2:.0f} us and 0.01 % after {t4:.0f} us; needs {I_MAX * (R_COIL + dr + SHUNT):.1f} of {vmax:.1f} V")
    r = R_COIL + 0.15 + SHUNT
    i = np.linspace(2, 8, 601)
    for v in (11.0, 12.0, 13.5):
        hi, lo = swing_loss(i)
        one, two = i[v - hi > i * r].max(), i[v - hi - lo > i * r].max()
        print(f"{v:.1f} V: one amplifier on +/-{v:.1f} V reaches {one:.1f} A, two back to back on a single {v:.1f} V {two:.1f} A (worst case)")
    for a in (1.6, 3.0, I_MAX):
        g = G_PER_A * a
        bd = (2.675e8 * g * 2e-3) ** 2 * (20e-3 - 2e-3 / 3) * 2.3e-9
        print(f"{a:.1f} A: {g:.2f} T/m, bD of water {bd:.1f} with two 2 ms pulses 20 ms apart; {a * (12 - a * r):.0f} W in the amplifier while on, "
              f"{2 * a * (12 - a * r) * 2:.0f} mJ a scan")


if __name__ == "__main__":
    main()
