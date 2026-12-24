"""A simulated instrument to develop and learn on: the package's mock AD3 with a tube of water in it.

``nmr_ad3.mock`` already plays the sequence's waveforms and times every trigger; ``SimDWF`` only replaces what arrives
at CH1.  It is given nothing but what a real sample is given, the waveforms on W1: it reads the pulses out of the
carrier pattern and the AM gate, turns them into flip angles, and answers with echoes.  So the measuring code runs
unchanged, with no synthetic-echo options, and a wrong pulse length or frequency really does cost signal.

The numbers are v1's, as measured (measurements/v1_bringup/README.md): 40 mV of water at 17.46 MHz with a 5 us 90 at
3.8 V, T1 2.4 s, 2 mV of transmitter leak at the echo times that does not follow the 90's sign (130 mV before
2026-12-24, when W1's gate did not close fully: ``Sample(leak_v=0.130)``), a static gradient of 2.32 T/m with a spread of 0.71 in ln G.  It is a teaching model, not a spin simulation:
echoes have a fixed shape, and imperfect pulses only scale them."""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np

from nmr_ad3 import calib, cpmg
from nmr_ad3 import dwf_api as api
from nmr_ad3.hardware import DIO_BY_NAME, GAMMA_1H
from nmr_ad3.mock import MockDeviceSpec, MockDWF, _index

CARRIER, AM = api.ANALOG_OUT_NODE_CARRIER, api.ANALOG_OUT_NODE_AM


@dataclass
class Sample:
    signal_v: float = 0.042             # first echo at the working point, fully recovered
    t1_s: float = 2.4
    t2_s: float = 2.0                   # the water's own; the gradient makes the train decay much faster
    d_m2_s: float = 2.02e-9             # self-diffusion, 20 C
    gradient_t_m: float = 2.32          # median of the magnet's own gradient
    gradient_spread: float = 0.71       # rms of ln G
    probe_hz: float = 17.455e6          # centre of the probe's match
    probe_half_hz: float = 0.09e6
    t90_s: float = 5.0e-6               # at full drive
    full_drive_v: float = 3.8
    diode_drop_v: float = 0.4           # the crossed diodes in the transmit path
    inversion: float = 0.72             # what a 180 inverts of what the train detects (the line is wider than the pulse)
    leak_v: float = 0.002
    leak_deg: float = 17.0              # between the leak and the water
    leak_wobble: float = 0.004          # scan to scan, rms
    leak_wobble_deg: float = 1.0
    noise_v: float = 0.012              # rms per raw sample
    echo_fwhm_s: float = 6e-6
    lost_stream: float = 0.02           # chance that a scan's stream is not whole, so the software repeats it


@dataclass
class _Pulse:
    t_s: float                          # centre, from W1's start
    slot: int                           # 0: the 90's half of the period, 1: the 180's
    length_s: float
    volts: float
    phase_rad: float


class SimDWF(MockDWF):
    def __init__(self, sample: Sample | None = None, seed: int | None = None):
        super().__init__([MockDeviceSpec(name="Simulated AD3", serial="SN:SIMULATED")])
        self.sample = sample or Sample()
        self.rng = np.random.default_rng(seed)
        self.ai_start_jitter_ticks = 7
        self.ai_loop_gain = 0.16                    # the pulses' breakthrough on CH1
        self.ai_noise_v = self.sample.noise_v
        self.gain = float(self.rng.uniform(0.9, 1.1))   # drifts between runs, for the leak and the water alike
        self.mz = 1.0                               # magnetisation along the field, 1 in equilibrium
        self._mz_at = 0.0
        self._scan: dict | None = None
        self._burst = 1.0
        self._arming = threading.Lock()             # the record's thread must not run the clock on while W1 is loaded
        self._armed_at: float | None = None
        self.attached = "probe"                     # on the tuning T: "short", "open", "50" or "probe"
        self.trimmer = 0.52                         # C1's trimmer, 0 to 1: more is more capacitance, a lower dip
        self.ai_ch1_transfer = self._tee
        self.USB_VPLUS_LOAD_A = 0.092               # what the AFE's AD3 side takes
        u = np.linspace(-3, 3, 41)
        self._w = np.exp(-u * u / 2) / np.exp(-u * u / 2).sum()
        self._g = self.sample.gradient_t_m * np.exp(self.sample.gradient_spread * u)

    # ---- the tuning T (0.62: W1 and CH1 both roll off up here, as measured): W1 behind 52 ohm and 3 nH, half a metre of cable, CH1's 22 pF, and the load
    def _tee(self, f: float) -> complex:
        w, tau, z0 = 2 * math.pi * f, 2.5e-9, 50.0
        c1 = (223.0 + 10.5 * self.trimmer) * 1e-12
        g = complex(calib.probe_s11(np.array([f]), q=58.0, c1_f=c1, c2_f=52e-12)[0])
        z = {"short": 0.05 + 0j, "open": 1e7 + 0j, "50": 50.0 + 0j}.get(self.attached, z0 * (1 + g) / (1 - g))
        zc = 1 / (1e-6 + 1j * w * 22e-12)
        zt = z * zc / (z + zc)
        c, s = math.cos(w * tau), 1j * math.sin(w * tau)
        return 0.62 / (c + s * z0 / zt + (52.0 + 1j * w * 3e-9) * (s / z0 + c / zt))

    def _coloured(self, n: int, fs: float) -> np.ndarray:
        """The receiver's noise: a band-pass near 17.75 MHz, more of it when the probe is let in, now and then a burst."""
        gate = DIO_BY_NAME["AD3_TR_GATE"].dio
        run = self.do_runs[-1]["channels"].get(gate, {}).get("data") if self.do_runs else None
        clamped = run is None or bool(np.any(run))
        k = int(17.46e6 // (fs / 2))
        fb = np.fft.rfftfreq(n, 1 / fs)
        f = (k * fs / 2 + fb if k % 2 == 0 else (k + 1) * fs / 2 - fb) / 1e6
        d = 0.15 + (1.85 if fs > 1e8 else 2.0) * np.exp(-((f - 17.75) / 0.85) ** 2)
        if not clamped:
            d = d * (1.15 + 0.5 / (1 + ((f - 17.7) / 0.2) ** 2)) * self._burst
        z = self._ai_rng.normal(size=len(fb)) + 1j * self._ai_rng.normal(size=len(fb))
        return np.fft.irfft(z * d * 1e-6 * math.sqrt(fs * n / 4), n)

    # ---- the spins
    def _recover(self, now: float) -> None:
        self.mz = 1 - (1 - self.mz) * math.exp(-max(0.0, now - self._mz_at) / self.sample.t1_s)
        self._mz_at = now

    def _flip(self, p: _Pulse) -> tuple[float, float]:
        """(sin, sin^2 of half) of the flip angle, averaged over 12 % of B1 inhomogeneity."""
        s = self.sample
        b1 = max(0.0, p.volts - s.diode_drop_v) / (s.full_drive_v - s.diode_drop_v)
        x = math.pi / 2 * b1 * p.length_s / s.t90_s * (1 + 0.12 * np.linspace(-2, 2, 21))
        w = np.exp(-np.linspace(-2, 2, 21) ** 2 / 2)
        w = w / w.sum()
        return float(np.sin(x) @ w), float(np.sin(x / 2) ** 2 @ w)

    def _programme(self, a: dict) -> tuple[float, list[_Pulse], dict] | None:
        """(carrier frequency, pulses, layout) of W1's pattern and gate, or None if it plays no pulse train."""
        data, gate = a.get(f"node{CARRIER}_data"), a.get(f"node{AM}_data")
        if a.get(f"node{CARRIER}_func") != api.FUNC_CUSTOM_PATTERN or data is None or gate is None:
            return None
        data, gate = np.asarray(data, float), np.asarray(gate, float)
        gate = np.where(np.isclose(gate, cpmg.GATE_CLOSED, atol=1e-9), 0.0, gate)       # closed
        m, fs, amp = len(data), float(a[f"node{CARRIER}_frequency"]), float(a[f"node{CARRIER}_amplitude"])
        slots, cycles = {}, 0
        for k, half in enumerate((slice(0, m // 2), slice(m // 2, m))):
            on = np.flatnonzero(np.abs(data[half]) > 1e-9)
            if len(on):
                first, last = half.start + int(on[0]), half.start + int(on[-1]) + 1
                slots[k] = (first, last)
        for first, last in sorted(slots.values(), key=lambda s: s[1] - s[0]):   # the longest pulse fixes the frequency
            z = np.zeros(m)
            z[first:last] = data[first:last]
            cycles = int(np.argmax(np.abs(np.fft.rfft(z))))
        shape = {}
        for k, (first, last) in slots.items():
            n = np.arange(first, last)
            c = 2 * np.mean(data[first:last] * np.exp(-2j * np.pi * cycles * n / m))
            shape[k] = (0.5 * (first + last) / fs, (last - first) / fs, abs(c), float(np.angle(c)))
        period, pulses = m / fs, []
        for cell in np.flatnonzero(gate):
            if cell % 2 in shape:
                t, length, size, phase = shape[cell % 2]
                pulses.append(_Pulse(cell // 2 * period + t, int(cell % 2), length, abs(gate[cell]) * size * amp,
                                     phase + (math.pi if gate[cell] < 0 else 0.0)))
        return cycles / period, pulses, dict(period=period, shape=shape, n=len(gate) // 2, amp=amp)

    def _prepare(self, a: dict, start: float) -> None:
        """W1 played a preparation: a 180, or a comb of 90s."""
        got = self._programme(a)
        for p in got[1] if got else []:
            self._recover(start + p.t_s)
            half = self._flip(p)[1]                 # sin^2 of half the flip: 1 inverts, 1/2 saturates
            self.mz *= 1 - 2 * half * (self.sample.inversion if half > 0.75 else 0.97)

    def _acquire(self, a: dict, start: float) -> None:
        """W1 starts an excitation and a train: work out every echo of it."""
        got = self._programme(a)
        self._scan = None
        if got is None or not got[1] or got[1][0].slot != 0:
            return
        s, (f, pulses, lay) = self.sample, got
        exc, ref = pulses[0], pulses[1:]
        self._recover(start + exc.t_s)
        x = s.signal_v * self.gain * self._flip(exc)[0] * self.mz / (1 + abs((f - s.probe_hz) / s.probe_half_hz) ** 4)
        amp = np.zeros(lay["n"], complex)           # per period: its echo sits where the 90 would
        psi, t_echo, first, lost = exc.phase_rad - math.pi / 2, exc.t_s, None, 1.0
        att = np.ones_like(self._g)
        for p in ref:
            tau = p.t_s - t_echo
            if tau <= 0:
                continue
            t_echo, psi = p.t_s + tau, 2 * p.phase_rad - psi
            att = att * np.exp(-(GAMMA_1H * self._g) ** 2 * s.d_m2_s * (2 * tau) ** 3 / 12)
            if first is None:
                first = self._flip(p)[1]
                lost = 1.0 if 2 * tau < 1.5 * lay["period"] else 0.78        # the other echo pathways only add at TE1 = tE
            k = int(round((t_echo - exc.t_s) / lay["period"]))
            if k < len(amp):
                amp[k] = x * first * lost * float(att @ self._w) * math.exp(-(t_echo - exc.t_s) / s.t2_s) * np.exp(1j * psi)
        self.mz, self._mz_at = 0.0, start + pulses[-1].t_s
        # the muted 90 slot leaks into every later period with the PATTERN's phase, whatever the 90's sign was
        t90, length, size, phase = lay["shape"][0]
        leak = s.leak_v * self.gain * lay["amp"] / s.full_drive_v * (1 + self.rng.normal(0, s.leak_wobble))
        lk = leak * np.exp(1j * (phase - math.pi / 2 + math.radians(s.leak_deg + self.rng.normal(0, s.leak_wobble_deg))))
        self._scan = dict(f=f, amp=amp, period=lay["period"], centre=t90, leak=lk, leak_half=max(length, 4e-6) / 2)

    # ---- the instrument
    def _FDwfDeviceTriggerPC(self, hdwf: Any) -> bool:
        del self.calls[:], self.timeline[:], self.do_runs[:-2]      # logs the tests of the package read; not wanted here
        h = self._h(hdwf)
        self.ai_lost, self._armed_at = {}, None
        if h is not None and h.ai_run.get("expected") and self.rng.random() < self.sample.lost_stream:
            self.ai_lost = {int(h.ai_run["expected"] * self.rng.uniform(0.2, 0.8)): 4096}
        with self._arming:
            ok = super()._FDwfDeviceTriggerPC(hdwf)
            if ok and 0 in self._ao_started_at:
                timed = h.analog_in.applied.get("trigger") != api.TRIGSRC_PC
                (self._prepare if timed else self._acquire)(h.analog_out[0].applied, self._ao_started_at[0])
        return ok

    def _FDwfAnalogOutConfigure(self, hdwf: Any, ch: Any, start: Any) -> bool:
        with self._arming:
            now = self.clock_s
            del self.calls[:], self.timeline[:], self.do_runs[:-2]
            ok = super()._FDwfAnalogOutConfigure(hdwf, ch, start)
            h = self._h(hdwf)
            if ok and ch.value == 0 and start.value:
                self._armed_at = now
                if 0 in self._ao_started_at and h.analog_out[0].applied.get("trigger") == api.TRIGSRC_ANALOG_OUT_2:
                    self._acquire(h.analog_out[0].applied, self._ao_started_at[0])       # the train after a preparation's delay
        return ok

    def _FDwfDigitalOutConfigure(self, hdwf: Any, start: Any) -> bool:
        self._burst = 2.2 if self.rng.random() < 0.03 else 1.0
        return super()._FDwfDigitalOutConfigure(hdwf, start)

    def _FDwfAnalogIOStatus(self, hdwf: Any) -> bool:
        ok = super()._FDwfAnalogIOStatus(hdwf)
        if ok:
            self._h(hdwf).io_status[(2, 0)] = 41.0          # the AD3's temperature
        return ok

    def _FDwfAnalogInStatus(self, hdwf: Any, read: Any, psts: Any) -> bool:
        with self._arming:
            return super()._FDwfAnalogInStatus(hdwf, read, psts)

    def host_time(self) -> float:
        """The clock jumps on as soon as W1 is armed; the host asks a moment later when that was."""
        return self.clock_s if self._armed_at is None else self._armed_at

    def _ai_volts(self, h: Any, ch: int, n: np.ndarray, fs: float) -> np.ndarray:
        w1 = h.analog_out[0].applied
        sine, idle = w1.get(f"node{CARRIER}_func") == api.FUNC_SINE, not w1.get("running")
        self.ai_noise_v = 0.0 if idle else 3e-4 if sine else self.sample.noise_v
        v = super()._ai_volts(h, ch, n, fs)
        if idle and len(n) > 1:
            return v + (self._coloured(len(n), fs) if ch == 0 else 0.0)
        q = self._scan
        if ch != 0 or q is None or 0 not in self._ao_started_at or not h.analog_out[0].applied.get("running"):
            return v
        clock = self._sysclk()                      # on W1's own ticks, rounded as the mock rounds them: one tick is 50 degrees
        t = _index((n / fs - (self._ao_started_at[0] - h.ai_run["t_trig"])) * clock) / clock
        k = np.floor(t / q["period"]).astype(np.int64)
        off = t - k * q["period"] - q["centre"]
        near = np.flatnonzero((k >= 1) & (k < len(q["amp"])) & (np.abs(off) < 12e-6))
        off, k = off[near], k[near]
        z = q["amp"][k] * np.exp(-4 * math.log(2) * (off / self.sample.echo_fwhm_s) ** 2) + q["leak"] * (np.abs(off) < q["leak_half"])
        v[near] += (z * np.exp(2j * np.pi * q["f"] * t[near])).real
        return v


class SimThermometer:
    """Stands in for the Govee sensor in simulated mode: a room at 20 C that wanders by a few tenths."""
    error = None

    def __init__(self) -> None:
        self.heard = {"simulated": None}

    def start(self, wait_s: float = 0.0) -> Any:
        return self.latest()

    def stop(self) -> None:
        pass

    def latest(self) -> Any:
        import time
        from nmr_ad3.thermometer import Reading
        now = time.time()
        return Reading(round(20.0 + 0.3 * math.sin(now / 600), 1), 40.0, 100, "simulated", 0, now)
