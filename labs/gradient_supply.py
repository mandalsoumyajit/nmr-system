"""First power-up of the AFE's gradient bridge from a current-limited lab supply (GW Instek GPP-3323, CH1).

    python labs/gradient_supply.py            read the supply's state; changes nothing
    python labs/gradient_supply.py --ramp     raise CH1 to 12 V in steps at a 60 mA limit, then switch it off

Before --ramp: CH1 on the AFE's J_BAT_GRAD (+ to +12V, - to GND_AD3) and on nothing else, J_GRAD_OUT open, no gradient
running.  The bridge is then off, and all the supply sees is the two EPC2152s' own current, 14 mA each and 21 mA at most
(datasheet p. 4), 1 mA of LED, and about 22 uF to charge.  So 60 mA is enough for a good board at every step, and a short
shows at the first volts, with less than 0.1 W in it.

The output is switched off at the first step that reaches the limit, and whenever the script ends.
"""
from __future__ import annotations

import argparse
import time

USB_ID = (0x2184, 0x0057)
CH = 1
LIMIT_A = 0.060
IDLE_MAX_A = 0.045              # 2 x 21 mA + LED + gate divider, rounded up
OVP_V = 13.0                    # the EPC2152's gate supply is this rail: 13 V recommended, 14 V absolute maximum
STEPS_V = (1.0, 2.0, 4.0, 6.0, 8.0, 10.0, 11.0, 12.0)


def find_port() -> str:
    from serial.tools import list_ports
    found = [p.device for p in list_ports.comports() if (p.vid, p.pid) == USB_ID]
    if len(found) != 1:
        raise RuntimeError(f"{len(found)} GW Instek supplies found on USB")
    return found[0]


class GPP3323:
    """CH1 only: nothing here can address another channel."""

    def __init__(self, ser=None):
        if ser is None:
            import serial
            ser = serial.Serial(find_port(), 9600, timeout=1.0, write_timeout=1.0)
            time.sleep(0.1)
            ser.reset_input_buffer()
        self._ser = ser
        self.touched = False
        idn = self.ask("*IDN?")
        if "GPP-3323" not in idn.upper():
            raise RuntimeError(f"not a GPP-3323: {idn!r}")

    def send(self, cmd: str) -> None:
        self._ser.write((cmd + "\r\n").encode("ascii"))
        time.sleep(0.05)

    def ask(self, cmd: str) -> str:
        """A question, repeated if unanswered: the supply drops the first message after it was last put in local."""
        for _ in range(3):
            self._ser.write((cmd + "\r\n").encode("ascii"))
            line = self._ser.readline()
            if line.endswith(b"\n"):
                return line.decode("ascii").strip()
            self._ser.reset_input_buffer()
        raise RuntimeError(f"no answer to {cmd}")

    def is_on(self) -> bool:
        return self.ask(f":OUTPut{CH}:STATe?").upper() in ("ON", "1")

    def setpoint(self) -> tuple[float, float]:
        return float(self.ask(f"VSET{CH}?")), float(self.ask(f"ISET{CH}?"))

    def measure(self) -> tuple[float, float]:
        return tuple(float(x) for x in self.ask(f":MEASure{CH}:ALL?").split(",")[:2])

    def set(self, volts: float, amps: float) -> None:
        """Set, and check that the supply took it."""
        if not (0 <= volts <= 12.6 and 0 < amps <= 0.5):
            raise ValueError("outside what this test allows")
        self.touched = True
        self.send(f"ISET{CH}:{amps:.4f}")
        self.send(f"VSET{CH}:{volts:.3f}")
        got = self.setpoint()
        if abs(got[0] - volts) > 0.002 or abs(got[1] - amps) > 0.0002:
            raise RuntimeError(f"asked for {volts} V, {amps} A; the supply is set to {got}")

    def protect(self, volts: float) -> None:
        self.touched = True
        self.send(f":OUTPut{CH}:OVP {volts:.1f}")
        self.send(f":OUTPut{CH}:OVP:STATe ON")
        if abs(float(self.ask(f":OUTPut{CH}:OVP?")) - volts) > 0.05 or self.ask(f":OUTPut{CH}:OVP:STATe?").upper() != "ON":
            raise RuntimeError("the over-voltage protection was not set")

    def on(self) -> None:
        self.touched = True
        self.send(f":OUTPut{CH}:STATe ON")

    def off(self) -> bool:
        for _ in range(3):
            self.send(f":OUTPut{CH}:STATe OFF")
            try:
                if not self.is_on():
                    return True
            except RuntimeError:
                pass
        return False

    def close(self) -> None:
        try:
            if self.touched and not self.off():
                print("*** CH1 DID NOT CONFIRM THAT IT IS OFF: switch it off at the supply ***")
        finally:
            self._ser.write(b":SYSTem:LOCal\r\n")
            self._ser.close()


def ramp(psu: GPP3323, settle_s: float = 0.6) -> list[tuple[float, float, float]]:
    """Steps CH1 up to 12 V with the output open; stops at the first step the current limit holds down."""
    if psu.is_on():
        raise RuntimeError("CH1 is already on: switch it off first")
    psu.set(STEPS_V[0], LIMIT_A)
    psu.protect(OVP_V)
    rows = []
    for i, v in enumerate(STEPS_V):
        psu.set(v, LIMIT_A)
        if i == 0:
            psu.on()
        time.sleep(settle_s)
        got = [psu.measure() for _ in range(3)][-1]
        rows.append((v, *got))
        limited = got[1] > 0.95 * LIMIT_A or got[0] < v - 0.15
        print(f"  set {v:5.2f} V: {got[0]:6.3f} V  {got[1] * 1e3:6.1f} mA{'   <-- at the current limit: stopped' if limited else ''}", flush=True)
        if limited:
            break
    return rows


def verdict(rows) -> str:
    v, volts, amps = rows[-1]
    if v < STEPS_V[-1] or amps > 0.95 * LIMIT_A:
        return f"SHORT or damage on the gradient supply: {amps * 1e3:.0f} mA at only {volts:.2f} V, with everything off"
    if amps > IDLE_MAX_A:
        return f"reaches 12 V but draws {amps * 1e3:.1f} mA, more than the two EPC2152s' maximum: do not go on"
    if amps < 0.010:
        return f"reaches 12 V but draws only {amps * 1e3:.1f} mA: is the bridge powered (wires, fuse, Q_REV_G)?"
    return f"idle current {amps * 1e3:.1f} mA at 12 V is what two good EPC2152s draw"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ramp", action="store_true")
    a = ap.parse_args()
    psu = GPP3323()
    try:
        print("CH1 is", "ON" if psu.is_on() else "off", "set to %.3f V, %.4f A" % psu.setpoint())
        if a.ramp:
            print(verdict(ramp(psu)))
    finally:
        psu.close()


if __name__ == "__main__":
    main()
