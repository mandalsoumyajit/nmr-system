"""Digilent Analog Discovery 3 (AD3) Pulsed NMR Spectrometer Controller & DSP Engine.

Implements hardware-coherent CPMG pulse sequence synthesis (90_{+-x} - [tau - 180_y - tau]_n),
hardware-triggered oscilloscope acquisition (trigsrcAnalogOut1), sub-sample FFT fractional-delay
time/phase alignment, Phase-Alternating Pair (PAP) ringdown cancellation, digital quadrature (IQ)
demodulation, matched-filter echo integration, and T2 exponential relaxation fitting.
"""

from __future__ import annotations

import ctypes
from ctypes import byref, c_bool, c_double, c_int, c_ubyte, create_string_buffer
from dataclasses import asdict, dataclass
import math
import sys
import time
from typing import Any

import numpy as np


class AD3NMRError(RuntimeError):
    """Raised when a Digilent WaveForms SDK operation or NMR parameter validation fails."""


# WaveForms SDK Constants
HDWF_NONE = 0
ENUMFILTER_ALL = 0

ANALOG_OUT_NODE_CARRIER = 0
ANALOG_OUT_NODE_FM = 1
ANALOG_OUT_NODE_AM = 2

FUNC_DC = 0
FUNC_SINE = 1
FUNC_SQUARE = 2
FUNC_CUSTOM_PATTERN = 28
FUNC_CUSTOM = 30

ACQMODE_SINGLE = 0
ACQMODE_RECORD = 3

FILTER_DECIMATE = 0
FILTER_AVERAGE = 1

TRIGSRC_NONE = 0
TRIGSRC_PC = 1
TRIGSRC_ANALOG_OUT_1 = 7

DWF_STATE_DONE = 2

DWF_ANALOG_OUT_IDLE_OFFSET = 1
DWF_PARAM_ON_CLOSE = 4  # 0 = run, 1 = stop, 2 = shutdown


@dataclass(frozen=True)
class SyntheticSpinEchoConfig:
    """Parameters for injecting synthetic coil ringdown and spin echoes on W1 for loopback testing."""

    enabled: bool = True
    echo_amplitude_v: float = 0.12
    t2_us: float = 400.0
    echo_sigma_us: float = 8.0
    ringdown_amplitude_v: float = 0.25
    ringdown_tau_us: float = 5.0
    ringdown_duration_us: float = 25.0
    carrier_pedestal_bias: float = 0.002


@dataclass(frozen=True)
class CPMGPulseProgram:
    """EECS 397 HW7 Carr-Purcell-Meiboom-Gill (CPMG) pulse sequence parameters."""

    larmor_freq_hz: float = 4_300_000.0
    pulse90_us: float = 7.0
    pulse180_us: float = 11.2
    echo_spacing_us: float = 150.0
    echoes_per_scan: int = 5
    tx_amplitude_v: float = 1.0
    initial_pad_us: float = 20.0
    post_scan_pad_us: float = 80.0
    phase_cycle: bool = True
    differential_tx: bool = False
    synthetic_echo: SyntheticSpinEchoConfig = SyntheticSpinEchoConfig()

    @property
    def sequence_duration_us(self) -> float:
        """Total duration of the CPMG envelope in microseconds."""
        return (
            self.initial_pad_us
            + (self.echoes_per_scan + 0.5) * self.echo_spacing_us
            + self.post_scan_pad_us
        )

    @property
    def sequence_duration_s(self) -> float:
        return self.sequence_duration_us * 1e-6

    def pulse180_window_us(self, echo_index: int) -> tuple[float, float]:
        """Return (start_us, end_us) of the k-th (0-indexed) 180_y refocusing pulse."""
        t_start = self.initial_pad_us + (echo_index + 0.5) * self.echo_spacing_us
        return t_start, t_start + self.pulse180_us

    def echo_center_us(self, echo_index: int) -> float:
        """Return the center time (us) of the k-th (0-indexed) spin echo."""
        return (
            self.initial_pad_us
            + (echo_index + 1.0) * self.echo_spacing_us
            + 0.5 * self.pulse90_us
        )


@dataclass(frozen=True)
class EchoMeasurement:
    """Processed metrics for a single spin echo in a CPMG train."""

    echo_number: int
    echo_time_us: float
    center_time_us: float
    integral_real_mv: float
    integral_imag_mv: float
    integral_mag_mv: float
    peak_envelope_mv: float


@dataclass(frozen=True)
class CPMGExperimentResult:
    """Complete result of a triggered CPMG experiment on the AD3."""

    device_name: str
    device_serial: str
    config_index: int
    sample_rate_hz: float
    filter_mode: str
    num_samples: int
    num_scans: int
    actual_carrier_hz: float
    actual_envelope_hz: float
    pulse90_pos_amp_v: float
    pulse90_neg_amp_v: float
    pulse90_pap_phase_diff_deg: float
    pulse180_phase_shift_deg: float
    subsample_shift_ns: float
    ringdown_rms_before_pap_mv: float
    ringdown_rms_after_pap_mv: float
    ringdown_suppression_db: float
    echoes: tuple[EchoMeasurement, ...]
    fitted_t2_us: float | None
    true_t2_us: float | None
    t2_error_pct: float | None
    time_us: np.ndarray
    raw_pos_v: np.ndarray
    raw_neg_aligned_v: np.ndarray
    iq_pos_v: np.ndarray
    iq_pap_v: np.ndarray
    iq_sum_v: np.ndarray


def load_dwf() -> ctypes.CDLL:
    """Load the Digilent WaveForms runtime library (dwf)."""
    try:
        if sys.platform.startswith("win"):
            return ctypes.cdll.dwf
        if sys.platform.startswith("darwin"):
            return ctypes.cdll.LoadLibrary("/Library/Frameworks/dwf.framework/dwf")
        return ctypes.cdll.LoadLibrary("libdwf.so")
    except OSError as exc:
        raise AD3NMRError(
            "Could not load Digilent WaveForms SDK library (dwf)."
        ) from exc


def _check_dwf(dwf: Any, rc: int, context: str) -> None:
    if rc == 0:
        err_buf = create_string_buffer(512)
        dwf.FDwfGetLastErrorMsg(err_buf)
        msg = err_buf.value.decode("utf-8", errors="replace").strip()
        raise AD3NMRError(f"{context} failed: {msg or 'unknown DWF error'}")


class AD3NMRSpectrometer:
    """Controller for pulsed NMR experiments using Digilent Analog Discovery 3."""

    def __init__(
        self,
        device_index: int = 0,
        config_index: int = 1,
        on_close: int = 1,
        dwf: Any | None = None,
    ) -> None:
        self.dwf = dwf or load_dwf()
        self.device_index = device_index
        self.config_index = config_index
        self.on_close = on_close
        self.hdwf = c_int(HDWF_NONE)
        self.device_name = ""
        self.device_serial = ""
        self.ai_buffer_max = 0
        self.ao_carrier_max = 0
        self.ao_am_max = 0
        self.ao_fm_max = 0

    def open(self) -> "AD3NMRSpectrometer":
        if self.hdwf.value != HDWF_NONE:
            return self

        count = c_int()
        _check_dwf(self.dwf, self.dwf.FDwfEnum(c_int(ENUMFILTER_ALL), byref(count)), "FDwfEnum")
        if count.value <= 0:
            raise AD3NMRError("No Digilent WaveForms devices found on USB.")

        in_use = c_bool()
        self.dwf.FDwfEnumDeviceIsOpened(c_int(self.device_index), byref(in_use))
        name_buf = create_string_buffer(64)
        sn_buf = create_string_buffer(32)
        self.dwf.FDwfEnumDeviceName(c_int(self.device_index), name_buf)
        self.dwf.FDwfEnumSN(c_int(self.device_index), sn_buf)
        self.device_name = name_buf.value.decode("ascii", errors="replace")
        serial = sn_buf.value.decode("ascii", errors="replace")
        self.device_serial = serial[3:] if serial.startswith("SN:") else serial

        if in_use.value:
            raise AD3NMRError(
                f"{self.device_name} ({self.device_serial}) is currently open in another process."
            )

        _check_dwf(
            self.dwf,
            self.dwf.FDwfParamSet(c_int(DWF_PARAM_ON_CLOSE), c_int(self.on_close)),
            "FDwfParamSet(OnClose)",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfDeviceConfigOpen(
                c_int(self.device_index), c_int(self.config_index), byref(self.hdwf)
            ),
            "FDwfDeviceConfigOpen",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfDeviceAutoConfigureSet(self.hdwf, c_int(0)),
            "FDwfDeviceAutoConfigureSet",
        )

        # Query actual hardware buffer limits for this configuration
        ai_max = c_int()
        c_max = c_int()
        fm_max = c_int()
        am_max = c_int()
        self.dwf.FDwfAnalogInBufferSizeInfo(self.hdwf, None, byref(ai_max))
        self.dwf.FDwfAnalogOutNodeDataInfo(self.hdwf, c_int(0), c_int(ANALOG_OUT_NODE_CARRIER), None, byref(c_max))
        self.dwf.FDwfAnalogOutNodeDataInfo(self.hdwf, c_int(0), c_int(ANALOG_OUT_NODE_FM), None, byref(fm_max))
        self.dwf.FDwfAnalogOutNodeDataInfo(self.hdwf, c_int(0), c_int(ANALOG_OUT_NODE_AM), None, byref(am_max))
        self.ai_buffer_max = ai_max.value
        self.ao_carrier_max = c_max.value
        self.ao_fm_max = fm_max.value
        self.ao_am_max = am_max.value
        return self

    def close(self) -> None:
        if self.hdwf.value != HDWF_NONE:
            try:
                self.dwf.FDwfAnalogOutReset(self.hdwf, c_int(-1))
                self.dwf.FDwfAnalogOutConfigure(self.hdwf, c_int(-1), c_int(0))
                self.dwf.FDwfDeviceClose(self.hdwf)
            finally:
                self.hdwf = c_int(HDWF_NONE)

    def __enter__(self) -> "AD3NMRSpectrometer":
        return self.open()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def build_cpmg_envelopes(
        self,
        prog: CPMGPulseProgram,
        pap_invert: bool = False,
        num_points: int | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Construct signed-AM [-1, +1] and PMD [0, +1] (90 deg) modulation buffers."""
        n_env = num_points or min(self.ao_am_max, self.ao_fm_max)
        if n_env <= 0:
            raise AD3NMRError(f"Invalid envelope buffer size: {n_env}")

        t_seq_us = prog.sequence_duration_us
        t_us = (np.arange(n_env, dtype=np.float64) / n_env) * t_seq_us
        am = np.zeros(n_env, dtype=np.float64)
        pm = np.zeros(n_env, dtype=np.float64)

        sign = -1.0 if pap_invert else 1.0
        t0 = prog.initial_pad_us

        # 90_{+-x} excitation pulse (phase = 0 or 180 deg via signed AM, PM = 0 deg)
        mask_90 = (t_us >= t0) & (t_us < t0 + prog.pulse90_us)
        am[mask_90] = sign * 1.0
        pm[mask_90] = 0.0

        syn = prog.synthetic_echo
        for k in range(prog.echoes_per_scan):
            t_180_start, t_180_end = prog.pulse180_window_us(k)
            mask_180 = (t_us >= t_180_start) & (t_us < t_180_end)
            am[mask_180] = 1.0
            pm[mask_180] = 1.0  # +90 deg (180_y refocusing pulse)

            if syn.enabled:
                # 1. Coil / duplexer ringdown immediately after 180_y pulse (invariant to 90 phase!)
                dt_ring = t_us - t_180_end
                mask_ring = (dt_ring >= 0.0) & (dt_ring < syn.ringdown_duration_us)
                am[mask_ring] = (
                    syn.ringdown_amplitude_v / prog.tx_amplitude_v
                ) * np.exp(-dt_ring[mask_ring] / syn.ringdown_tau_us)
                pm[mask_ring] = 1.0

                # 2. Refocused spin echo centered at t_echo_center (flips sign with 90_{+-x} phase!)
                t_center = prog.echo_center_us(k)
                t_echo_decay = (k + 1) * prog.echo_spacing_us
                dt_echo = t_us - t_center
                half_win = max(4.5 * syn.echo_sigma_us, 36.0)
                mask_echo = np.abs(dt_echo) < half_win
                echo_env = (
                    (syn.echo_amplitude_v / prog.tx_amplitude_v)
                    * math.exp(-t_echo_decay / syn.t2_us)
                    * np.exp(-0.5 * (dt_echo[mask_echo] / syn.echo_sigma_us) ** 2)
                )
                am[mask_echo] = sign * (syn.carrier_pedestal_bias + echo_env)
                pm[mask_echo] = 0.0

        return np.clip(am, -1.0, 1.0), np.clip(pm, -1.0, 1.0)

    def configure_scope(
        self,
        sample_rate_hz: float,
        num_samples: int,
        range_v: float = 2.5,
        filter_mode: str = "average",
        channel: int = 0,
        enable_ch2: bool = False,
    ) -> float:
        """Configure AnalogIn for hardware-triggered acquisition from AnalogOut1."""
        if num_samples > self.ai_buffer_max:
            raise AD3NMRError(
                f"num_samples={num_samples} exceeds AnalogIn buffer {self.ai_buffer_max} "
                f"in config {self.config_index}"
            )
        filt = FILTER_AVERAGE if filter_mode == "average" else FILTER_DECIMATE
        _check_dwf(self.dwf, self.dwf.FDwfAnalogInReset(self.hdwf), "FDwfAnalogInReset")
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInChannelEnableSet(self.hdwf, c_int(channel), c_int(1)),
            "FDwfAnalogInChannelEnableSet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInChannelRangeSet(self.hdwf, c_int(channel), c_double(range_v)),
            "FDwfAnalogInChannelRangeSet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInChannelOffsetSet(self.hdwf, c_int(channel), c_double(0.0)),
            "FDwfAnalogInChannelOffsetSet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInChannelFilterSet(self.hdwf, c_int(channel), c_int(filt)),
            "FDwfAnalogInChannelFilterSet",
        )
        if enable_ch2:
            _check_dwf(
                self.dwf,
                self.dwf.FDwfAnalogInChannelEnableSet(self.hdwf, c_int(1), c_int(1)),
                "FDwfAnalogInChannelEnableSet(CH2)",
            )
            _check_dwf(
                self.dwf,
                self.dwf.FDwfAnalogInChannelRangeSet(self.hdwf, c_int(1), c_double(range_v)),
                "FDwfAnalogInChannelRangeSet(CH2)",
            )
            _check_dwf(
                self.dwf,
                self.dwf.FDwfAnalogInChannelFilterSet(self.hdwf, c_int(1), c_int(filt)),
                "FDwfAnalogInChannelFilterSet(CH2)",
            )

        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInAcquisitionModeSet(self.hdwf, c_int(ACQMODE_SINGLE)),
            "FDwfAnalogInAcquisitionModeSet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInFrequencySet(self.hdwf, c_double(sample_rate_hz)),
            "FDwfAnalogInFrequencySet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInBufferSizeSet(self.hdwf, c_int(num_samples)),
            "FDwfAnalogInBufferSizeSet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInTriggerSourceSet(self.hdwf, c_ubyte(TRIGSRC_ANALOG_OUT_1)),
            "FDwfAnalogInTriggerSourceSet",
        )

        # Configure frontend and allow analog input offset to settle
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInConfigure(self.hdwf, c_int(1), c_int(0)),
            "FDwfAnalogInConfigure(settle)",
        )
        actual_fs = c_double()
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInFrequencyGet(self.hdwf, byref(actual_fs)),
            "FDwfAnalogInFrequencyGet",
        )
        # Position trigger at T=0 (first sample of buffer) using actual sample rate
        t_acq = num_samples / actual_fs.value
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInTriggerPositionSet(self.hdwf, c_double(0.5 * t_acq)),
            "FDwfAnalogInTriggerPositionSet",
        )
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInConfigure(self.hdwf, c_int(1), c_int(0)),
            "FDwfAnalogInConfigure(reapply)",
        )
        time.sleep(0.05)
        return actual_fs.value

    def acquire_single_scan(
        self,
        prog: CPMGPulseProgram,
        num_samples: int,
        pap_invert: bool = False,
        channel: int = 0,
        timeout_s: float = 5.0,
    ) -> tuple[np.ndarray, float, float]:
        """Arm AnalogIn, fire a single CPMG sequence on W1 (and optional W2), and return samples."""
        am_arr, pm_arr = self.build_cpmg_envelopes(prog, pap_invert=pap_invert)
        n_env = len(am_arr)
        am_buf = (c_double * n_env)(*am_arr)
        pm_buf = (c_double * n_env)(*pm_arr)
        t_seq_s = prog.sequence_duration_s
        f_env = 1.0 / t_seq_s

        # Arm Scope first so it waits for AnalogOut1 start trigger
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInConfigure(self.hdwf, c_int(0), c_int(1)),
            "FDwfAnalogInConfigure(arm)",
        )

        channels = [(0, 0.0), (1, 180.0)] if prog.differential_tx else [(0, 0.0)]
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogOutReset(self.hdwf, c_int(-1 if prog.differential_tx else 0)),
            "FDwfAnalogOutReset",
        )

        carrier = c_int(ANALOG_OUT_NODE_CARRIER)
        fm_node = c_int(ANALOG_OUT_NODE_FM)
        am_node = c_int(ANALOG_OUT_NODE_AM)

        for ch_idx, phase_offset in channels:
            ch = c_int(ch_idx)
            _check_dwf(
                self.dwf,
                self.dwf.FDwfAnalogOutIdleSet(self.hdwf, ch, c_int(DWF_ANALOG_OUT_IDLE_OFFSET)),
                "FDwfAnalogOutIdleSet",
            )
            # Node 0: Continuous phase-coherent RF Carrier at f0
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeEnableSet(self.hdwf, ch, carrier, c_int(1)), "Enable(Carrier)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeFunctionSet(self.hdwf, ch, carrier, c_ubyte(FUNC_SINE)), "Func(Carrier)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeFrequencySet(self.hdwf, ch, carrier, c_double(prog.larmor_freq_hz)), "Freq(Carrier)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeAmplitudeSet(self.hdwf, ch, carrier, c_double(prog.tx_amplitude_v)), "Amp(Carrier)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeOffsetSet(self.hdwf, ch, carrier, c_double(0.0)), "Off(Carrier)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodePhaseSet(self.hdwf, ch, carrier, c_double(phase_offset)), "Phase(Carrier)")

            # Node 2: Signed AM Envelope (Offset=-100%, Amplitude=100% -> multiplier = rgdData in [-1, +1])
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeEnableSet(self.hdwf, ch, am_node, c_int(1)), "Enable(AM)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeFunctionSet(self.hdwf, ch, am_node, c_ubyte(FUNC_CUSTOM)), "Func(AM)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeFrequencySet(self.hdwf, ch, am_node, c_double(f_env)), "Freq(AM)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeAmplitudeSet(self.hdwf, ch, am_node, c_double(100.0)), "Amp(AM)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeOffsetSet(self.hdwf, ch, am_node, c_double(-100.0)), "Off(AM)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeDataSet(self.hdwf, ch, am_node, am_buf, c_int(n_env)), "Data(AM)")

            # Node 1: Quadrature Phase Modulation in Degrees (fMode=3 PMD, Amplitude=90 deg)
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeEnableSet(self.hdwf, ch, fm_node, c_int(3)), "Enable(PMD)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeFunctionSet(self.hdwf, ch, fm_node, c_ubyte(FUNC_CUSTOM)), "Func(PMD)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeFrequencySet(self.hdwf, ch, fm_node, c_double(f_env)), "Freq(PMD)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeAmplitudeSet(self.hdwf, ch, fm_node, c_double(90.0)), "Amp(PMD)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeOffsetSet(self.hdwf, ch, fm_node, c_double(0.0)), "Off(PMD)")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutNodeDataSet(self.hdwf, ch, fm_node, pm_buf, c_int(n_env)), "Data(PMD)")

            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutRunSet(self.hdwf, ch, c_double(t_seq_s)), "RunSet")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutWaitSet(self.hdwf, ch, c_double(0.0)), "WaitSet")
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutRepeatSet(self.hdwf, ch, c_int(1)), "RepeatSet")

        if prog.differential_tx:
            _check_dwf(self.dwf, self.dwf.FDwfAnalogOutMasterSet(self.hdwf, c_int(1), c_int(0)), "MasterSet")

        actual_car_hz = c_double()
        actual_env_hz = c_double()
        self.dwf.FDwfAnalogOutNodeFrequencyGet(self.hdwf, c_int(0), carrier, byref(actual_car_hz))
        self.dwf.FDwfAnalogOutNodeFrequencyGet(self.hdwf, c_int(0), am_node, byref(actual_env_hz))

        # Start W1 (triggers armed AnalogIn synchronously)
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogOutConfigure(self.hdwf, c_int(0), c_int(1)),
            "FDwfAnalogOutConfigure(start)",
        )

        sts = c_ubyte()
        deadline = time.monotonic() + timeout_s
        while True:
            _check_dwf(self.dwf, self.dwf.FDwfAnalogInStatus(self.hdwf, c_int(1), byref(sts)), "FDwfAnalogInStatus")
            if sts.value == DWF_STATE_DONE:
                break
            if time.monotonic() > deadline:
                raise TimeoutError(f"Triggered CPMG capture timed out after {timeout_s:.2f}s")
            time.sleep(0.0005)

        buf = (c_double * num_samples)()
        _check_dwf(
            self.dwf,
            self.dwf.FDwfAnalogInStatusData(self.hdwf, c_int(channel), buf, c_int(num_samples)),
            "FDwfAnalogInStatusData",
        )
        return np.array(buf, dtype=np.float64), actual_car_hz.value, actual_env_hz.value

    def run_cpmg_experiment(
        self,
        prog: CPMGPulseProgram,
        sample_rate_hz: float = 25_000_000.0,
        num_samples: int | None = None,
        num_scans: int = 4,
        range_v: float = 2.5,
        filter_mode: str = "average",
    ) -> CPMGExperimentResult:
        """Execute a multi-scan CPMG experiment with PAP phase cycling and T2 analysis."""
        if num_scans < 2 or num_scans % 2 != 0:
            raise AD3NMRError("num_scans must be an even integer >= 2 for Phase-Alternating Pairs (PAP).")

        if num_samples is None:
            needed = int(math.ceil(prog.sequence_duration_s * sample_rate_hz))
            num_samples = min(self.ai_buffer_max, needed)

        actual_fs = self.configure_scope(
            sample_rate_hz=sample_rate_hz,
            num_samples=num_samples,
            range_v=range_v,
            filter_mode=filter_mode,
        )

        t_s = np.arange(num_samples, dtype=np.float64) / actual_fs
        t_us = t_s * 1e6
        f0 = prog.larmor_freq_hz
        ref_osc = np.exp(-1j * 2.0 * np.pi * f0 * t_s)
        freqs = np.fft.rfftfreq(num_samples, d=1.0 / actual_fs)

        # Window inside the first 180_y refocusing pulse for sub-sample trigger phase locking
        t180_start, t180_end = prog.pulse180_window_us(0)
        mask_180_ref = (t_us >= t180_start + 1.5) & (t_us < t180_end - 1.5)

        # Warm-up trigger once
        _ = self.acquire_single_scan(prog, num_samples=num_samples, pap_invert=False)

        pos_scans: list[np.ndarray] = []
        neg_scans: list[np.ndarray] = []
        subsample_shifts_ns: list[float] = []
        phi_ref_0: float | None = None
        actual_car_hz = f0
        actual_env_hz = 1.0 / prog.sequence_duration_s

        for scan_idx in range(num_scans):
            invert = bool(prog.phase_cycle and (scan_idx % 2 == 1))
            raw, actual_car_hz, actual_env_hz = self.acquire_single_scan(
                prog, num_samples=num_samples, pap_invert=invert
            )
            # Extract phase of the invariant 180_y pulse
            phi_k = float(np.angle(np.mean(raw[mask_180_ref] * ref_osc[mask_180_ref])))
            if phi_ref_0 is None:
                phi_ref_0 = phi_k
                aligned = raw
            else:
                dphi = float(np.angle(np.exp(1j * (phi_k - phi_ref_0))))
                dt_shift = dphi / (2.0 * np.pi * f0)
                subsample_shifts_ns.append(dt_shift * 1e9)
                aligned = np.fft.irfft(
                    np.fft.rfft(raw) * np.exp(-1j * 2.0 * np.pi * freqs * dt_shift),
                    n=num_samples,
                )

            if invert:
                neg_scans.append(aligned)
            else:
                pos_scans.append(aligned)

        assert phi_ref_0 is not None
        mean_pos = np.mean(pos_scans, axis=0)
        mean_neg = np.mean(neg_scans, axis=0) if neg_scans else -mean_pos

        # Reference phase such that 180_y is at +90 deg (+j) and 90_+x / echoes lie along +Real (+I)
        carrier_phase_ref = phi_ref_0 - (0.5 * np.pi)
        demod_osc = ref_osc * 2.0 * np.exp(-1j * carrier_phase_ref)

        # Low-pass filter demodulated baseband IQ at B_lpf = min(0.4 * actual_fs, 0.45 * f0, 1.2e6)
        f_cut = min(0.42 * actual_fs, 0.45 * f0, 1.2e6)
        lpf_mask = 1.0 / (1.0 + (freqs / f_cut) ** 8)  # 4th-order zero-phase Butterworth-like LPF

        def demod_and_filter(sig: np.ndarray) -> np.ndarray:
            iq_raw = sig * demod_osc
            re_f = np.fft.irfft(np.fft.rfft(iq_raw.real) * lpf_mask, n=num_samples)
            im_f = np.fft.irfft(np.fft.rfft(iq_raw.imag) * lpf_mask, n=num_samples)
            return re_f + 1j * im_f

        iq_pos = demod_and_filter(mean_pos)
        iq_neg = demod_and_filter(mean_neg)
        iq_pap = 0.5 * (iq_pos - iq_neg)
        iq_sum = 0.5 * (iq_pos + iq_neg)

        # Evaluate 90_+x, 90_-x, and 180_y pulse phases and amplitudes
        t0 = prog.initial_pad_us
        mask_90 = (t_us >= t0 + 1.5) & (t_us < t0 + prog.pulse90_us - 1.5)
        z90_pos = np.mean(iq_pos[mask_90])
        z90_neg = np.mean(iq_neg[mask_90])
        z180_pos = np.mean(iq_pos[mask_180_ref])

        pap_phase_diff_deg = abs(float(np.angle(z90_neg / z90_pos, deg=True)))
        pulse180_shift_deg = float(np.angle(z180_pos / z90_pos, deg=True))

        # Fine rotation so that the echoes (which are in phase with 90_+x) lie purely on +I
        echo_phase_align = np.exp(-1j * np.angle(z90_pos))
        iq_pos = iq_pos * echo_phase_align
        iq_neg = iq_neg * echo_phase_align
        iq_pap = iq_pap * echo_phase_align
        iq_sum = iq_sum * echo_phase_align

        # Evaluate ringdown cancellation in the post-180_y ringdown window
        mask_ring = (t_us >= t180_end + 1.5) & (
            t_us < t180_end + prog.synthetic_echo.ringdown_duration_us - 2.0
        )
        ring_before_mv = float(np.sqrt(np.mean(np.abs(iq_pos[mask_ring]) ** 2)) * 1e3)
        ring_after_mv = float(np.sqrt(np.mean(np.abs(iq_pap[mask_ring]) ** 2)) * 1e3)
        ring_supp_db = (
            20.0 * math.log10(ring_before_mv / max(ring_after_mv, 1e-6))
            if ring_before_mv > 0
            else 0.0
        )

        # Matched-filter integration across each spin echo window
        sigma_us = prog.synthetic_echo.echo_sigma_us
        echo_measurements: list[EchoMeasurement] = []
        for k in range(prog.echoes_per_scan):
            tc_us = prog.echo_center_us(k)
            t_echo_us = (k + 1) * prog.echo_spacing_us
            mask_wing = (t_us >= tc_us + 3.2 * sigma_us) & (t_us < tc_us + 4.3 * sigma_us)
            base_k = np.mean(iq_pap[mask_wing]) if np.any(mask_wing) else 0.0j

            mask_echo = (t_us >= tc_us - 3.0 * sigma_us) & (t_us < tc_us + 3.0 * sigma_us)
            w = np.exp(-0.5 * ((t_us[mask_echo] - tc_us) / sigma_us) ** 2)
            iq_win = iq_pap[mask_echo] - base_k
            norm = float(np.sqrt(np.sum(w**2)))
            a_k = complex(np.sum(iq_win * w) / norm) if norm > 0 else 0.0j
            peak_mv = float(np.max(np.abs(iq_win)) * 1e3) if np.any(mask_echo) else 0.0

            echo_measurements.append(
                EchoMeasurement(
                    echo_number=k + 1,
                    echo_time_us=t_echo_us,
                    center_time_us=tc_us,
                    integral_real_mv=float(a_k.real * 1e3),
                    integral_imag_mv=float(a_k.imag * 1e3),
                    integral_mag_mv=float(abs(a_k) * 1e3),
                    peak_envelope_mv=peak_mv,
                )
            )

        # Fit T2 relaxation time constant from echo integrals
        fitted_t2_us: float | None = None
        true_t2_us = prog.synthetic_echo.t2_us if prog.synthetic_echo.enabled else None
        t2_err_pct: float | None = None
        if len(echo_measurements) >= 2:
            t_arr = np.array([e.echo_time_us for e in echo_measurements], dtype=np.float64)
            y_arr = np.array([max(e.integral_real_mv, 1e-6) for e in echo_measurements], dtype=np.float64)
            # Weighted log-linear fit (weights proportional to y^2)
            slope, _ = np.polyfit(t_arr, np.log(y_arr), 1, w=y_arr)
            if slope < 0:
                fitted_t2_us = float(-1.0 / slope)
                if true_t2_us is not None and true_t2_us > 0:
                    t2_err_pct = abs(fitted_t2_us - true_t2_us) / true_t2_us * 100.0

        return CPMGExperimentResult(
            device_name=self.device_name,
            device_serial=self.device_serial,
            config_index=self.config_index,
            sample_rate_hz=actual_fs,
            filter_mode=filter_mode,
            num_samples=num_samples,
            num_scans=num_scans,
            actual_carrier_hz=actual_car_hz,
            actual_envelope_hz=actual_env_hz,
            pulse90_pos_amp_v=float(abs(z90_pos)),
            pulse90_neg_amp_v=float(abs(z90_neg)),
            pulse90_pap_phase_diff_deg=pap_phase_diff_deg,
            pulse180_phase_shift_deg=pulse180_shift_deg,
            subsample_shift_ns=float(np.max(np.abs(subsample_shifts_ns))) if subsample_shifts_ns else 0.0,
            ringdown_rms_before_pap_mv=ring_before_mv,
            ringdown_rms_after_pap_mv=ring_after_mv,
            ringdown_suppression_db=ring_supp_db,
            echoes=tuple(echo_measurements),
            fitted_t2_us=fitted_t2_us,
            true_t2_us=true_t2_us,
            t2_error_pct=t2_err_pct,
            time_us=t_us,
            raw_pos_v=mean_pos,
            raw_neg_aligned_v=mean_neg,
            iq_pos_v=iq_pos,
            iq_pap_v=iq_pap,
            iq_sum_v=iq_sum,
        )
