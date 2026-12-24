"""What the page offers beside the NMR experiments: receiver noise, the board check, and the probe's live tuning sweep.

They share the experiments' form, progress, stop and saving.  None plays an RF pulse: the noise and the board check leave W1 at 0 V,
and the tuning sweep plays a 0.1 V sine into the probe's RX side."""

from __future__ import annotations

import importlib.util
import math
import platform
import time
from ctypes import c_double, c_int, c_uint
from dataclasses import replace
from typing import Any

import numpy as np

from nmr_ad3 import calib
from nmr_ad3 import dwf_api as api
from nmr_ad3 import hardware as hw
from nmr_ad3 import record as rec

from . import views as v
from .experiments import F0, Context, Experiment, Field, Outcome, Plan
from .instrument import RunStopped

UV = f"{v.US[0]}V/\u221aHz"
NOISE_BAND_HZ = 100e3
PICKUP_DB = 6.0            # with the probe: 1 dB over the receiver alone without W1, 7 to 12 dB with W1's own noise (2026-12-24, noise_source.py)


class Tool(Experiment):
    group = "Set-up"
    transmits = False
    unit = "steps"

    def cost(self, x: dict) -> tuple[int, float]:
        raise NotImplementedError

    def plan(self, raw: dict) -> tuple[dict, Plan]:
        x, bad = self.read(raw)
        if bad:
            return x, Plan(0, [], bad)
        n, seconds = self.cost(x)
        return x, Plan(0, [], count=n, time_s=seconds)


def noise(ad3: Any, f0_hz: float, direct: bool, tries: int = 4) -> calib.NoiseSpectrum:
    """``calib.noise_spectrum``, taken again when a stream came back with a gap."""
    for k in range(tries):
        try:
            return calib.noise_spectrum(ad3, f0_hz=f0_hz, compare_clamped=True, direct=direct, band_hz=NOISE_BAND_HZ)
        except rec.StreamError:
            if k == tries - 1:
                raise
    raise AssertionError


def noise_plot(f: Any, rx: Any, cl: Any, f0_hz: float | None, note: str = "", span_hz: float = 2.2e6) -> dict:
    f = np.asarray(f, float)
    sel = np.abs(f - (f0_hz or f.mean())) < span_hz
    s = []
    for name, p, c in (("receiver input clamped", cl, "2"), ("probe connected", rx, "1")):
        a, b, _ = v.blocks(f[sel], np.sqrt(np.asarray(p, float)[sel]) * 1e6, 600)
        s.append(v.series(name, a / 1e6, b, "line", c))
    return v.plot("noise", "Receiver noise", "frequency (MHz)", f"noise at CH1 ({UV})", s,
                  vlines=[dict(x=f0_hz / 1e6, label=f"{f0_hz / 1e6:.2f} MHz")] if f0_hz else [], note=note)


class Noise(Tool):
    key, title, folder = "noise", "Receiver noise", "rx_noise"
    summary = "The receiver's noise with the probe connected, and with its input clamped. Nothing is transmitted."
    fields = (F0, Field("repeats", "Repeats", 4, "", 1, 50, True, help="The noise sometimes comes in bursts; repeats show them."),
              Field("mode", "Sampling", "band", options=(("band", "as in the experiments"), ("direct", "direct, 125 MS/s")),
                    help="Direct sampling folds no noise in from other frequencies, so it reads a little lower."))

    def cost(self, x: dict) -> tuple[int, float]:
        return x["repeats"], 1.0 + 1.5 * x["repeats"]

    @staticmethod
    def report(got: list, f0: float) -> Outcome:
        rx, cl = (np.array([getattr(s, k) for s in got]) * 1e6 for k in ("density_v_rthz", "density_clamped_v_rthz"))
        mid = got[int(np.argsort(rx)[(len(rx) - 1) // 2])]          # a burst does not count
        a, b = float(np.median(rx)), float(np.median(cl))
        excess = 20 * math.log10(a / b)
        plots = [noise_plot(mid.f_rf_hz, mid.psd_v2_hz, mid.psd_clamped_v2_hz, f0, "the middle one of the repeats" if len(got) > 1 else "")]
        if len(got) > 1:
            k = np.arange(1, len(got) + 1)
            plots.append(v.plot("repeats", f"Noise at {f0 / 1e6:.2f} MHz", "repeat", f"noise at CH1 ({UV})",
                                [v.series("receiver input clamped", k, cl, color="2"), v.series("probe connected", k, rx)], note="median within 50 kHz"))
        numbers = [v.number("Probe connected", a, unit=UV, main=True), v.number("Input clamped", b, unit=UV),
                   v.number("The probe adds", f"{excess:.1f}", unit="dB")]
        notes = []
        if excess < 0.8:
            notes.append("Both readings are the same, so the receiver is not working: check the AFE's \u00b112 V and the ribbon to the probe.")
        bursts = int(np.sum(rx > 1.6 * a))
        if bursts:
            notes.append(f"{bursts} of {len(got)} repeats read much higher: a burst.")
        near = [(f, d) for f, d in mid.spurs if abs(f - f0) < 1.5e6][:5]
        if near:
            notes.append("Sharp lines at " + ", ".join(f"{f / 1e6:.3f} MHz ({d:.0f} dB)" for f, d in near) + ".")
        if excess > PICKUP_DB:
            notes.append(f"{'Every repeat' if len(got) > 1 and rx.min() > b * 10 ** (PICKUP_DB / 20) else 'The probe'} is noisier than it can be: when all is quiet the probe "
                         "adds 1 to 3 dB. Most of the rest is the noise of the AD3's own W1 output, which gets past the idle transmitter. To check, unplug W1 and measure again.")
        notes.append(f"Quietest on the bench, 13 December 2026: about 2.6 {UV} with the probe and 2.0 clamped, at 17.33 MHz.")
        rec_ = dict(f0_hz=f0, rx_uv_rthz=rx.tolist(), clamped_uv_rthz=cl.tolist(), probe_adds_db=excess, spurs=mid.spurs[:20], fs_hz=mid.fs_hz)
        return Outcome(plots, numbers, rec_, dict(f=mid.f_rf_hz, rx=mid.psd_v2_hz, cl=mid.psd_clamped_v2_hz, fs=mid.fs_hz, f0=f0,
                                                  rx_all=np.array([s.psd_v2_hz for s in got]), cl_all=np.array([s.psd_clamped_v2_hz for s in got])), notes)

    def run(self, c: Context) -> Outcome:
        f0, got = c.values["f_mhz"] * 1e6, []
        c.partial = lambda: self.report(got, f0) if got else None
        for _ in range(c.values["repeats"]):
            got.append(noise(c.ad3, f0, c.values["mode"] == "direct"))
            o = self.report(got, f0)
            c.step()
            c.update(o.plots, o.numbers)
        return self.report(got, f0)


# ------------------------------------------------------------------ the board check
class Checks:
    """Rows of a check: what, how it is, what was read, what is expected, and what to do about it."""

    def __init__(self, tell: Any):
        self.rows: list[dict] = []
        self.tell = tell

    def add(self, group: str, name: str, ok: bool | None, value: str, expected: str = "", advice: str = "", bad: str = "bad") -> None:
        """``ok`` None: for information; ``bad``: how bad a failure is ("bad" or "warn")."""
        state = "info" if ok is None else "good" if ok else bad
        self.rows.append(dict(group=group, name=name, state=state, value=value, expected=expected, advice="" if ok else advice))
        self.tell(self.rows)

    def count(self, state: str) -> int:
        return sum(r["state"] == state for r in self.rows)


class BoardCheck(Tool):
    """Computer, AD3, then the AFE.  It opens the AD3 itself, because an AD3 that will not open is one of its answers."""
    key, title, folder = "check", "Hardware check", "check"
    summary = "Checks the computer, the AD3 and the AFE board. Nothing is transmitted."
    place = "check"
    opens_itself = True

    def cost(self, x: dict) -> tuple[int, float]:
        return 0, 8.0

    def run(self, c: Context) -> Outcome:
        t = Checks(lambda rows: c.update([], [], checks=list(rows)))
        arrays: dict = {}
        plots: list = []
        ready = self.computer(t, c.instrument)
        if ready:
            opened = False
            try:
                with c.instrument.session(0) as ad3:
                    opened = True
                    self.ad3(t, ad3)
                    self.lines(t, ad3)
                    if c.cables == "tune":
                        t.add("AFE board", "Receiver", None, "not checked", "", "The cables are set for tuning.")
                    else:
                        self.draw(t, ad3)
                        plots, arrays = self.receiver(t, ad3)
            except RunStopped:
                raise
            except Exception as exc:  # noqa: BLE001     the reason is the result
                text = str(exc)
                t.add("AD3", "Opens and powers the board" if not opened else "Finished the checks", False, text, "", self.advice(text))
            st = c.instrument.status
            if opened:
                t.add("AD3", "Safe state at the end", st.get("safe") is True and st.get("state") != "error", "read back" if st.get("safe") else "not confirmed",
                      "every line at its safe level", "Switch the AFE's \u00b112 V off, unplug the AD3's USB cable, and check again.")
        bad, warn = t.count("bad"), t.count("warn")
        text = f"{bad} problem{'s' * (bad != 1)}" if bad else f"{warn} to look at" if warn else f"all {t.count('good')} checks passed"
        if ready and c.cables == "tune":
            text += ", receiver not checked"
        return Outcome(plots, [v.number("Result", text, main=True)], dict(checks=t.rows), arrays, [])

    @staticmethod
    def advice(text: str) -> str:
        low = text.lower()
        if "v+" in low or "v-" in low or "supply" in low:
            return "Plug the AD3 straight into the computer, not a hub. If that fails, unplug the AFE and check again: then the board may have a short."
        if "stream" in low or "lost" in low or "corrupt" in low:
            return "The computer could not keep up: close other programs and use a USB port on the computer itself."
        return "Is the AD3 plugged in? Close WaveForms and any script that uses the AD3: only one program can have it."

    @staticmethod
    def computer(t: Checks, inst: Any) -> bool:
        g = "Computer"
        t.add(g, "Python", None, platform.python_version())
        for mod, what in (("matplotlib", "saved pictures"), ("h5py", "HDF5 files"), ("bleak", "the room thermometer")):
            t.add(g, mod, importlib.util.find_spec(mod) is not None, "installed" if importlib.util.find_spec(mod) else "missing", "", f"Only needed for {what}: py -3 -m pip install {mod}", "warn")
        if not inst.hardware:
            t.add(g, "WaveForms and streaming helper", None, "not needed: simulated")
            return True
        ok = True
        try:
            api.load_dwf()
            t.add(g, "WaveForms", True, "installed")
        except Exception as exc:  # noqa: BLE001
            ok = False
            t.add(g, "WaveForms", False, str(exc), "installed", "Install Digilent's WaveForms, with its SDK.")
        built = rec.DLL_PATH.exists()
        t.add(g, "Streaming helper", built, "built" if built else "not built", "", "Run nmr_ad3/native/build.bat.")
        return ok and built

    @staticmethod
    def ad3(t: Checks, ad3: Any) -> None:
        g, i, st = "AD3", ad3.info, ad3.status()
        t.add(g, "Found", True, f"{i.name}, WaveForms {i.dwf_version}")
        t.add(g, "USB voltage", 4.6 <= st.usb_v <= 5.5, f"{st.usb_v:.2f} V", "4.6 to 5.5 V", "Plug the AD3 straight into the computer, with a short cable.", "warn")
        tol = hw.V_PLUS_TOLERANCE
        for name, volts, want in (("Supply V+", st.vplus_v, hw.V_PLUS), ("Supply V\u2212", st.vminus_v, hw.V_MINUS)):
            t.add(g, name, abs(volts - want) <= tol, f"{volts:+.3f} V".replace("-", "\u2212"), f"{want:+.0f} V \u00b1 {tol} V".replace("-", "\u2212"), BoardCheck.advice("supply"))
        t.add(g, "Supplies come up in", ad3.vplus_rise_s <= 0.6, f"{ad3.vplus_rise_s:.2f} s", "about 0.3 s", "Slow: too little USB power, or a heavy load on the board.", "warn")
        t.add(g, "Temperature", None, f"{ad3._read_aio(hw.AIO_SYSMON, 0):.0f} \u00b0C")

    @staticmethod
    def lines(t: Checks, ad3: Any) -> None:
        levels = ad3.status().dio_levels
        names = {"AD3_SPI_CS": "T/R switch select", "AD3_SPI_SCLK": "T/R switch clock", "AD3_SPI_SDI": "T/R switch data", "AD3_GRAD_EN": "Gradient enable",
                 "AD3_IDLE_CLAMP": "Gradient idle clamp", "AD3_TR_GATE": "Receiver clamp"}
        for n in hw.DIO_LINES:
            word = ("low", "high")
            t.add("Control lines", names.get(n.name, n.name), levels[n.name] == n.safe_level, f"{word[levels[n.name]]} (DIO {n.dio})", word[n.safe_level],
                  "Something holds this line: check the header is not one column off, then the AFE for a short.")

    @staticmethod
    def usb_ma(ad3: Any) -> float:
        got = []
        for _ in range(8):
            got.append(ad3._read_aio(hw.AIO_SYSMON, hw.AIO_NODE_USB_CURRENT) * 1e3)
            ad3._sleep(0.05)
        return float(np.median(got))

    @classmethod
    def draw(cls, t: Checks, ad3: Any) -> None:
        """The AFE's AD3 side by the USB current with V+ and V- on and off, as the bring-up's rx_noise.py reads it: lines let go first."""
        dwf, h = ad3.dwf, ad3.hdwf
        on = cls.usb_ma(ad3)
        try:
            api.check(dwf, dwf.FDwfDigitalIOOutputEnableSet(h, c_uint(0)), "lines released")
            api.check(dwf, dwf.FDwfDigitalIOConfigure(h), "lines released")
            api.check(dwf, dwf.FDwfDigitalOutReset(h), "lines released")
            api.check(dwf, dwf.FDwfDigitalOutConfigure(h, c_int(0)), "lines released")
            for ch in (hw.AIO_VPLUS, hw.AIO_VMINUS):
                api.check(dwf, dwf.FDwfAnalogIOChannelNodeSet(h, c_int(ch), c_int(hw.AIO_NODE_ENABLE), c_double(0.0)), "supplies off")
            api.check(dwf, dwf.FDwfAnalogIOConfigure(h), "supplies off")
            ad3._sleep(0.5)
            off = cls.usb_ma(ad3)
        finally:
            ad3.safe_state()
        ma = on - off
        t.add("AFE board", "Current from the AD3", 50 <= ma <= 160, f"{ma:.0f} mA", "about 92 mA",
              "Too little: the AFE is not plugged in, or its header is one column off." if ma < 50 else "Too much: look for a short on the AFE's AD3 side.", "warn")

    @staticmethod
    def receiver(t: Checks, ad3: Any) -> tuple[list, dict]:
        f0, g = F0.default * 1e6, "AFE board"
        s = min((noise(ad3, f0, True) for _ in range(3)), key=lambda q: q.density_v_rthz)         # a passing burst does not count
        a, b = s.density_v_rthz * 1e6, s.density_clamped_v_rthz * 1e6
        t.add(g, "Receiver amplifies", b > 0.6, f"{b:.2f} {UV} with the input clamped", f"about 1.9 {UV}",
              "Only the AD3's own noise is seen (about 0.15): check the AFE's \u00b112 V and its LEDs, and the CH1 cable.")
        t.add(g, "Receiver not too noisy", b < 6, f"{b:.2f} {UV}", f"under 6 {UV}", "Without the 50 ohm feed-through on CH1 everything reads twice as large. Also look for a noisy supply nearby.", "warn")
        db = 20 * math.log10(a / b)
        t.add(g, "Receiver switch opens", db > 0.8, f"{db:.1f} dB more noise with the probe", "over 0.8 dB",
              "The probe is not heard: check the RX cable and the ribbon to the probe (red stripe at pin 1 on both ends).")
        t.add(g, "Little noise besides the receiver's", db < PICKUP_DB, f"{a:.1f} {UV}, {db:.1f} dB above the receiver", f"under {PICKUP_DB:.0f} dB",
              "Measuring still works, with more noise. It is mostly the AD3's own W1 output, through the idle transmitter: unplug W1 and run Receiver noise again to check.", "warn")
        lost = 0
        for _ in range(3):
            r = rec.Recorder(ad3)
            st = r.configure(seconds=0.2, divider=15, channels=(0,), range_v=2.0)
            r.start(st)
            try:
                r.wait()
            except rec.StreamError:
                lost += 1
        t.add("AD3", "Data stream to the computer", lost == 0, f"{3 - lost} of 3 records whole", "3 of 3", BoardCheck.advice("stream"), "warn")
        return [noise_plot(s.f_rf_hz, s.psd_v2_hz, s.psd_clamped_v2_hz, f0)], dict(f=s.f_rf_hz, rx=s.psd_v2_hz, cl=s.psd_clamped_v2_hz, fs=s.fs_hz, f0=f0)


# ------------------------------------------------------------------ the probe's tuning
def dip(f: np.ndarray, s11: np.ndarray) -> tuple[float, float]:
    """(frequency, dB) of the best match, between the measured points."""
    from scipy.interpolate import CubicSpline
    x = np.linspace(f[0], f[-1], 20 * (len(f) - 1) + 1)
    y = np.abs(CubicSpline(f, s11)(x))
    k = int(np.argmin(y))
    return float(x[k]), 20 * math.log10(max(float(y[k]), 1e-6))


def ohms(z: complex) -> str:
    return f"{z.real:.0f} {'+' if z.imag >= 0 else chr(0x2212)} j{abs(z.imag):.0f}"


class Tune(Tool):
    key, title, folder = "s11", "Probe tuning (S11)", "s11"
    summary = "The probe's reflection, swept again and again while you turn the trimmer."
    place = "tune"
    transmits = True
    unit = "sweeps"
    fields = (replace(F0, label="Target frequency", help="The magnet's water frequency."),)
    AMPLITUDE_V = 0.1                       # the receiver clamp's range is 0 to 5 V, so W1 stays small
    MOST_S = 1800.0

    def cost(self, x: dict) -> tuple[int, float]:
        return 0, 0.0

    @staticmethod
    def report(sweeps: list, f0: float, history: list, first: Any = None) -> Outcome:
        s = sweeps[-1]
        f, g = s.freqs_hz, s.s11
        fd, db = dip(f, g)
        g0 = s.at(f0)
        z = 50 * (1 + g0) / (1 - g0) if abs(1 - g0) > 1e-9 else complex(1e9)
        db0, off = 20 * math.log10(max(abs(g0), 1e-6)), (fd - f0) / 1e3
        series = [v.series("now", f / 1e6, s.s11_db, "line")]
        if first is not None and first is not s:
            series.insert(0, v.series("first sweep", f / 1e6, first.s11_db, "line", "muted"))
        plots = [v.plot("s11", "Reflection (lower is better matched)", "frequency (MHz)", "|S11| (dB)", series,
                        vlines=[dict(x=f0 / 1e6, label=f"target {f0 / 1e6:.2f} MHz")], ylim=(min(-20.0, float(s.s11_db.min()) - 2), 0.0)),
                 v.smith("smith", "Smith chart", f, g, f0, g0)]
        if len(history) > 2:
            plots.append(v.plot("history", "Reflection at the target", "time (s)", "|S11| (dB)", [v.series("at the target", *np.array(history[-600:]).T, "line")]))
        numbers = [v.number("Dip at", f"{fd / 1e6:.3f}", unit="MHz", main=True), v.number("From the target", f"{off:+.0f}".replace("-", "\u2212"), unit="kHz"),
                   v.number("Depth of the dip", f"{db:.1f}".replace("-", "\u2212"), unit="dB"), v.number("At the target", f"{db0:.1f}".replace("-", "\u2212"), unit="dB"),
                   v.number("Impedance there", ohms(z), unit="\u03a9", help="50 + j0 is a perfect match")]
        if abs(off) <= 25 and db < -10:
            note = "Tuned. Take the tool away and check that the dip stays: the tool itself moves it by about 100 kHz."
        elif db > -4:
            note = "No clear dip. Is the probe on the T, the ribbon on, the AFE's \u00b112 V on, and the feed-through off CH1?"
        elif abs(off) <= 25:
            note = "The dip is at the target but shallow. Below about \u221210 dB is good enough."
        else:
            note = f"The dip is {abs(off):.0f} kHz too {'high: turn the trimmer to more capacitance' if off > 0 else 'low: turn the trimmer to less capacitance'}."
        return Outcome(plots, numbers, dict(dip_hz=fd, dip_db=db, target_hz=f0, target_db=db0, z_target_ohm=[z.real, z.imag], sweeps=len(history)),
                       dict(freqs_hz=f, s11=g, z0_ohm=50.0, target_hz=f0), [note])

    def run(self, c: Context) -> Outcome:
        cal, f0 = c.tuning.cal, c.values["f_mhz"] * 1e6
        c.tuning.attach("probe")
        kept: list = []
        first, history, t0 = None, [], time.monotonic()
        try:
            while time.monotonic() - t0 < self.MOST_S:
                s = calib.tuning_sweep(c.ad3, list(cal.freqs_hz), cal, f0_hz=f0, amplitude_v=self.AMPLITUDE_V, n_avg=2)
                kept[:] = [s]
                first = first or s
                history.append((time.monotonic() - t0, 20 * math.log10(max(abs(s.at(f0)), 1e-6))))
                o = self.report(kept, f0, history, first)
                c.step()
                c.update(o.plots, o.numbers, notes=o.notes)
        except RunStopped:                      # Stop is how a tuning ends
            if not kept:
                raise
        o = self.report(kept, f0, history, first)
        o.arrays.update(e00=cal.e00, e11=cal.e11, e10e01=cal.e10e01, first_s11=first.s11, history=np.array(history))
        return o
