"""How well do the two gradient pulses of a pair match, for two switching drivers of the v1.5 coil?

Both work into the 100 uH ballast.  Between the pulses the battery sags a little and the coil warms, so the switching
pattern ends the second pulse at a different point of its ripple.  That difference is the mismatch.

  A. DRV8412 bridge with v1's scheme: an outside comparator holds the current in a 0.1 A band
  B. DRV8262 bridge regulating by itself: on until the peak is reached, then off for a fixed time
     (its shortest, 7 us)

Simple piecewise-linear model, no noise.  Values from the TI datasheets, SLES242H and SLVSFV5.
"""
import math
import random

L, R_COIL, R_REST = 102.1e-6, 1.21, 0.05          # ballast + coil, ohm, ballast + shunt + copper
GAMMA, G_PER_A, HALF = 2.675e8, 0.18, 2.5e-3      # rad/s/T, T/m/A, half of a 5 mm long sample
WIDTH = 2e-3                                      # s, one pulse


def step(i, v, r, dt):
    """Current after dt with v across L and r."""
    end = v / r
    return end + (i - end) * math.exp(-dt * r / L)


def charge(i_set, vb, r_coil, kind, rng=None, dt=20e-9):
    """Coulombs in one pulse, its number of switching cycles and its ripple."""
    r = r_coil + R_REST + (0.22 if kind == "A" else 0.05)
    i = q = t = 0.0
    on, pending, t_edge, cycles, lo, hi = True, None, 0.0, 0, 1e9, 0.0
    toff = 0.0
    while t < WIDTH:
        i = step(i, vb if on else 0.0, r, dt)
        q += i * dt
        t += dt
        if t > WIDTH / 2:
            lo, hi = min(lo, i), max(hi, i)
        if kind == "A":                           # 0.1 A band, 80 ns through sense amplifier, comparator and bridge
            want = False if i > i_set + 0.05 else True if i < i_set - 0.05 else None
            if pending is None and want is not None and want != on:
                pending = t + 80e-9
            if pending is not None and t >= pending:
                on, pending = not on, None
                cycles += on
        elif on:                                  # 2 us at least before it can turn off, then 0.5 us more to act
            if pending is None and i >= i_set and t - t_edge > 2e-6:
                pending = t + 0.5e-6
            if pending is not None and t >= pending:
                on, pending, t_edge = False, None, t
                toff = 7e-6 * (1 + (rng.uniform(-0.05, 0.05) if rng else 0.0))
        elif t - t_edge >= toff:
            on, t_edge = True, t
            cycles += 1
    while i > 0:                                  # both sides off: the current falls against the battery
        i = step(i, -(vb + 1.5), r, dt)
        q += max(i, 0.0) * dt
    return q, cycles, hi - lo


if __name__ == "__main__":
    rng = random.Random(1)
    for kind, name in (("A", "DRV8412 + comparator"), ("B", "DRV8262 on its own")):
        for i_set in (1.0, 3.0):
            errs, f, rip = [], 0.0, 0.0
            for _ in range(12):
                vb = rng.uniform(11.5, 12.5)
                q1, n, rip = charge(i_set, vb, R_COIL, kind, rng)
                q2, _n, _r = charge(i_set, vb - rng.uniform(0.02, 0.1), R_COIL * 1.01, kind, rng)
                errs.append((q2 - q1) / q1)
                f = n / WIDTH
            rms = math.sqrt(sum(e * e for e in errs) / len(errs))
            phase = GAMMA * G_PER_A * i_set * WIDTH * HALF * rms
            loss = 1 - abs(math.sin(phase) / phase)
            print(f"{name:21s} {i_set:.0f} A: {f/1e3:4.0f} kHz, ripple {rip*1e3:4.0f} mA, mismatch {rms*100:.3f} % rms, "
                  f"{max(map(abs, errs))*100:.3f} % worst; end-of-sample phase {phase:.2f} rad, echo loss {loss*100:.1f} %")
