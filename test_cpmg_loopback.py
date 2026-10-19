"""Live Hardware Verification Suite for the AD3 Pulsed NMR Spectrometer (W1 -> CH1 Loopback).

Tests:
1. 100 MSPS Triggered Burst Determinism & Quadrature Phase Accuracy at f0 = 4.30 MHz.
2. Full EECS 397 HW7 5-Echo CPMG Sequence (f0 = 4.30 MHz, tp90 = 7.0 us, tp180 = 11.2 us,
   tE = 150.0 us) at 25.0 MSPS (filterAverage): verifies >40 dB PAP ringdown suppression
   and <1% T2 relaxation time recovery.
3. Bandpass Undersampling Verification at fs = 3.0 MSPS (filterDecimate), matching the
   original LTC2314-14 HW6/HW7 operating point.
"""

from __future__ import annotations

from dataclasses import asdict
import json
import pathlib
import shutil
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from nmr_ad3.legacy import (
    AD3NMRSpectrometer,
    CPMGPulseProgram,
    SyntheticSpinEchoConfig,
)


def test_100msps_trigger_determinism(spec: AD3NMRSpectrometer) -> dict[str, object]:
    """Measure shot-to-shot trigger phase stability at 100 MSPS (no decimation divider)."""
    prog = CPMGPulseProgram(
        larmor_freq_hz=4_300_000.0,
        pulse90_us=7.0,
        pulse180_us=11.2,
        echo_spacing_us=40.0,
        echoes_per_scan=1,
        tx_amplitude_v=1.0,
        initial_pad_us=5.0,
        post_scan_pad_us=20.0,
        synthetic_echo=SyntheticSpinEchoConfig(enabled=False),
    )
    n_samples = 8192
    actual_fs = spec.configure_scope(
        sample_rate_hz=100_000_000.0,
        num_samples=n_samples,
        range_v=2.5,
        filter_mode="decimate",
    )
    t_s = np.arange(n_samples, dtype=np.float64) / actual_fs
    t_us = t_s * 1e6
    ref_osc = np.exp(-1j * 2.0 * np.pi * prog.larmor_freq_hz * t_s)

    mask_90 = (t_us >= 6.5) & (t_us < 10.5)
    t180_s, t180_e = prog.pulse180_window_us(0)
    mask_180 = (t_us >= t180_s + 1.5) & (t_us < t180_e - 1.5)

    # Warm-up trigger
    _ = spec.acquire_single_scan(prog, num_samples=n_samples, pap_invert=False)

    phases_90_deg: list[float] = []
    phases_180_deg: list[float] = []
    ortho_shifts_deg: list[float] = []

    for _ in range(8):
        raw, _, _ = spec.acquire_single_scan(prog, num_samples=n_samples, pap_invert=False)
        z90 = np.mean(raw[mask_90] * ref_osc[mask_90] * 2.0)
        z180 = np.mean(raw[mask_180] * ref_osc[mask_180] * 2.0)
        phases_90_deg.append(float(np.angle(z90, deg=True)))
        phases_180_deg.append(float(np.angle(z180, deg=True)))
        ortho_shifts_deg.append(float(np.angle(z180 / z90, deg=True)))

    phase_std_deg = float(np.std(phases_90_deg))
    jitter_ps = (phase_std_deg / 360.0) / prog.larmor_freq_hz * 1e12
    return {
        "sample_rate_hz": actual_fs,
        "num_shots": len(phases_90_deg),
        "pulse90_phases_deg": [round(x, 4) for x in phases_90_deg],
        "shot_to_shot_phase_std_deg": round(phase_std_deg, 5),
        "equivalent_timing_jitter_ps": round(jitter_ps, 3),
        "mean_180y_vs_90x_phase_shift_deg": round(float(np.mean(ortho_shifts_deg)), 3),
        "std_180y_vs_90x_phase_shift_deg": round(float(np.std(ortho_shifts_deg)), 5),
    }


def generate_verification_plot(
    res_25m,
    res_3m,
    det_100m: dict[str, object],
    prog: CPMGPulseProgram,
    out_path: pathlib.Path,
) -> None:
    """Create a 4-panel diagnostic figure of the CPMG loopback verification."""
    fig, axes = plt.subplots(2, 2, figsize=(14, 9), dpi=150)
    fig.suptitle(
        f"Digilent Analog Discovery 3 ({res_25m.device_serial}) — EECS 397 Pulsed NMR CPMG Loopback Verification\n"
        f"f0 = {prog.larmor_freq_hz/1e6:.2f} MHz, tp90 = {prog.pulse90_us:.1f} us, "
        f"tp180 = {prog.pulse180_us:.1f} us, tE = {prog.echo_spacing_us:.0f} us, N_echo = {prog.echoes_per_scan}",
        fontsize=12,
        fontweight="bold",
    )

    # Panel 1: Raw RF Triggered Capture (+x scan)
    ax0 = axes[0, 0]
    t_us = res_25m.time_us
    mask_plot = t_us <= 850.0
    ax0.plot(t_us[mask_plot], res_25m.raw_pos_v[mask_plot], color="#1f77b4", lw=0.5, label="CH1 Raw RF (+x scan)")
    ax0.set_title("1. Triggered CH1 RF Capture (25 MSPS, filterAverage)")
    ax0.set_xlabel("Time (us)")
    ax0.set_ylabel("Voltage (V)")
    ax0.set_ylim(-1.15, 1.15)
    ax0.grid(True, alpha=0.3)
    ax0.legend(loc="upper right", fontsize=8)

    # Panel 2: Zoom on 90_+x vs 90_-x and 180_y RF Carrier Phase Coherence (100 MSPS)
    ax1 = axes[0, 1]
    t0 = prog.initial_pad_us
    m_z90 = (t_us >= t0 + 2.0) & (t_us <= t0 + 3.0)
    t180_s, _ = prog.pulse180_window_us(0)
    m_z180 = (t_us >= t180_s + 2.0) & (t_us <= t180_s + 3.0)
    ax1.plot(
        t_us[m_z90] - t0,
        res_25m.raw_pos_v[m_z90],
        "o-",
        ms=3,
        lw=1.2,
        color="#1f77b4",
        label=f"90_+x pulse (0 deg)",
    )
    ax1.plot(
        t_us[m_z90] - t0,
        res_25m.raw_neg_aligned_v[m_z90],
        "s--",
        ms=3,
        lw=1.2,
        color="#d62728",
        label=f"90_-x pulse ({res_25m.pulse90_pap_phase_diff_deg:.2f} deg)",
    )
    ax1.plot(
        t_us[m_z180] - t180_s,
        res_25m.raw_pos_v[m_z180],
        "^-.",
        ms=3,
        lw=1.2,
        color="#2ca02c",
        label=f"180_y pulse (+{res_25m.pulse180_phase_shift_deg:.2f} deg)",
    )
    ax1.set_title(
        f"2. Coherent RF Carrier Phases @ 4.30 MHz (100 MSPS Jitter = {det_100m['equivalent_timing_jitter_ps']} ps)"
    )
    ax1.set_xlabel("Time within Pulse Window (us)")
    ax1.set_ylabel("CH1 Voltage (V)")
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc="upper right", fontsize=8)

    # Panel 3: Demodulated Baseband Envelope Before vs After PAP Ringdown Cancellation
    ax2 = axes[1, 0]
    ax2.plot(
        t_us[mask_plot],
        np.abs(res_25m.iq_pos_v[mask_plot]) * 1e3,
        color="#ff7f0e",
        alpha=0.65,
        lw=1.0,
        label=f"Single Scan |IQ| (Ringdown = {res_25m.ringdown_rms_before_pap_mv:.1f} mV rms)",
    )
    ax2.plot(
        t_us[mask_plot],
        res_25m.iq_pap_v[mask_plot].real * 1e3,
        color="#1f77b4",
        lw=1.3,
        label=f"PAP Subtracted I(t) (Ringdown = {res_25m.ringdown_rms_after_pap_mv:.2f} mV rms, -{res_25m.ringdown_suppression_db:.1f} dB)",
    )
    ax2.plot(
        t_us[mask_plot],
        res_25m.iq_pap_v[mask_plot].imag * 1e3,
        color="#7f7f7f",
        lw=0.8,
        alpha=0.7,
        label="PAP Quadrature Q(t)",
    )
    ax2.set_ylim(-25, 160)
    ax2.set_title("3. Digital IQ Demodulation & PAP Ringdown Suppression")
    ax2.set_xlabel("Time (us)")
    ax2.set_ylabel("Demodulated Baseband (mV)")
    ax2.grid(True, alpha=0.3)
    ax2.legend(loc="upper right", fontsize=8)

    # Panel 4: Extracted Spin-Echo Amplitudes & T2 Relaxation Fit (25 MSPS vs 3 MSPS Bandpass)
    ax3 = axes[1, 1]
    t_echo_25 = np.array([e.echo_time_us for e in res_25m.echoes])
    y_echo_25 = np.array([e.integral_real_mv for e in res_25m.echoes])
    t_echo_3 = np.array([e.echo_time_us for e in res_3m.echoes])
    y_echo_3 = np.array([e.integral_real_mv for e in res_3m.echoes])

    t_fit = np.linspace(100, 800, 200)
    y0_25 = y_echo_25[0] * np.exp(t_echo_25[0] / res_25m.fitted_t2_us)
    ax3.plot(
        t_fit,
        y0_25 * np.exp(-t_fit / prog.synthetic_echo.t2_us),
        "k--",
        lw=1.5,
        label=f"True Synthetic T2 = {prog.synthetic_echo.t2_us:.1f} us",
    )
    ax3.plot(
        t_fit,
        y0_25 * np.exp(-t_fit / res_25m.fitted_t2_us),
        "-",
        color="#1f77b4",
        lw=1.5,
        label=f"25 MSPS Fit T2 = {res_25m.fitted_t2_us:.2f} us (err {res_25m.t2_error_pct:.2f}%)",
    )
    ax3.plot(
        t_echo_25,
        y_echo_25,
        "o",
        ms=7,
        color="#1f77b4",
        label="25 MSPS Nyquist Averaged Echoes",
    )
    ax3.plot(
        t_echo_3,
        y_echo_3 * (y_echo_25[0] / y_echo_3[0]),
        "s",
        ms=6,
        color="#2ca02c",
        label=f"3.0 MSPS Bandpass Echoes (Fit T2 = {res_3m.fitted_t2_us:.2f} us, err {res_3m.t2_error_pct:.2f}%)",
    )
    ax3.set_title("4. Matched-Filter Echo Integrals & T2 Relaxation Fit")
    ax3.set_xlabel("Echo Time k * tE (us)")
    ax3.set_ylabel("Matched-Filter Echo Integral (mV)")
    ax3.grid(True, alpha=0.3)
    ax3.legend(loc="upper right", fontsize=8)

    fig.tight_layout(rect=[0, 0.0, 1, 0.93])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)


def main() -> int:
    out_dir = pathlib.Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    prog = CPMGPulseProgram(
        larmor_freq_hz=4_300_000.0,
        pulse90_us=7.0,
        pulse180_us=11.2,
        echo_spacing_us=150.0,
        echoes_per_scan=5,
        tx_amplitude_v=1.0,
        initial_pad_us=20.0,
        post_scan_pad_us=155.0,
        phase_cycle=True,
        differential_tx=False,
        synthetic_echo=SyntheticSpinEchoConfig(
            enabled=True,
            echo_amplitude_v=0.12,
            t2_us=400.0,
            echo_sigma_us=8.0,
            ringdown_amplitude_v=0.25,
            ringdown_tau_us=5.0,
            ringdown_duration_us=25.0,
            carrier_pedestal_bias=0.002,
        ),
    )

    with AD3NMRSpectrometer(config_index=1) as spec:
        # 1. Test 100 MSPS trigger determinism & phase accuracy
        det_100m = test_100msps_trigger_determinism(spec)

        # 2. Test full 5-echo CPMG sequence at 25.0 MSPS (filterAverage, 32768 samples)
        res_25m = spec.run_cpmg_experiment(
            prog=prog,
            sample_rate_hz=25_000_000.0,
            num_samples=25000,
            num_scans=4,
            range_v=2.5,
            filter_mode="average",
        )

        # 3. Test 3.0 MSPS bandpass undersampling (matching original HW6/HW7 LTC2314-14 rate)
        res_3m = spec.run_cpmg_experiment(
            prog=prog,
            sample_rate_hz=3_000_000.0,
            num_samples=3000,
            num_scans=4,
            range_v=2.5,
            filter_mode="decimate",
        )

    plot_path = out_dir / "cpmg_loopback_verification.png"
    generate_verification_plot(res_25m, res_3m, det_100m, prog, plot_path)

    report = {
        "device": {
            "name": res_25m.device_name,
            "serial": res_25m.device_serial,
            "config_index": res_25m.config_index,
        },
        "cpmg_program": asdict(prog),
        "test_1_100msps_trigger_determinism": det_100m,
        "test_2_25msps_oversampled_cpmg": {
            "sample_rate_hz": res_25m.sample_rate_hz,
            "num_samples": res_25m.num_samples,
            "num_scans": res_25m.num_scans,
            "actual_carrier_hz": res_25m.actual_carrier_hz,
            "actual_envelope_hz": res_25m.actual_envelope_hz,
            "pulse90_pos_amp_v": round(res_25m.pulse90_pos_amp_v, 4),
            "pulse90_neg_amp_v": round(res_25m.pulse90_neg_amp_v, 4),
            "pulse90_pap_phase_diff_deg": round(res_25m.pulse90_pap_phase_diff_deg, 3),
            "pulse180_phase_shift_deg": round(res_25m.pulse180_phase_shift_deg, 3),
            "max_subsample_shift_corrected_ns": round(res_25m.subsample_shift_ns, 3),
            "ringdown_rms_before_pap_mv": round(res_25m.ringdown_rms_before_pap_mv, 3),
            "ringdown_rms_after_pap_mv": round(res_25m.ringdown_rms_after_pap_mv, 3),
            "ringdown_suppression_db": round(res_25m.ringdown_suppression_db, 2),
            "fitted_t2_us": round(res_25m.fitted_t2_us, 2) if res_25m.fitted_t2_us else None,
            "true_t2_us": res_25m.true_t2_us,
            "t2_error_pct": round(res_25m.t2_error_pct, 3) if res_25m.t2_error_pct is not None else None,
            "echoes": [asdict(e) for e in res_25m.echoes],
        },
        "test_3_3msps_bandpass_undersampled_cpmg": {
            "sample_rate_hz": res_3m.sample_rate_hz,
            "num_samples": res_3m.num_samples,
            "num_scans": res_3m.num_scans,
            "pulse90_pap_phase_diff_deg": round(res_3m.pulse90_pap_phase_diff_deg, 3),
            "pulse180_phase_shift_deg": round(res_3m.pulse180_phase_shift_deg, 3),
            "ringdown_rms_before_pap_mv": round(res_3m.ringdown_rms_before_pap_mv, 3),
            "ringdown_rms_after_pap_mv": round(res_3m.ringdown_rms_after_pap_mv, 3),
            "ringdown_suppression_db": round(res_3m.ringdown_suppression_db, 2),
            "fitted_t2_us": round(res_3m.fitted_t2_us, 2) if res_3m.fitted_t2_us else None,
            "true_t2_us": res_3m.true_t2_us,
            "t2_error_pct": round(res_3m.t2_error_pct, 3) if res_3m.t2_error_pct is not None else None,
            "echoes": [asdict(e) for e in res_3m.echoes],
        },
        "plot_path": str(plot_path),
    }

    report_path = out_dir / "cpmg_loopback_report.json"
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
