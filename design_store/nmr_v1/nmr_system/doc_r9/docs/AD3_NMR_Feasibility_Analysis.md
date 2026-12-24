# Feasibility Evaluation: Modernizing the EECS 397 Pulsed NMR Spectrometer with Digilent Analog Discovery 3 (AD3)

## Executive Summary

Replacing the bare Altera DE1-SoC (Cyclone V) FPGA development board in **EECS 397 / 326 / 600** with a **Digilent Analog Discovery 3 (AD3)** (`SN: 210415C1188A`, WaveForms SDK `3.25.1`) is **highly feasible and pedagogically superior**, provided the system transitions from bit-banged SPI ADC readout to a **native mixed-signal architecture**:

1. **Drop-in Digital Replacement (Bit-banging on-board `LTC2314-14` SPI ADC over AD3 `DIO`):** **Not recommended.** A 19.2 ms CPMG scan at 3.0–4.5 MSPS requires ~960,000 SPI clock states, which exceeds the AD3's 32,768-sample `DigitalOut` pattern buffer by ~30×, while software-polled SPI (`FDwfDigitalSpiRead16`) incurs ~0.5–1 ms USB latency per call (too slow for $150\text{ }\mu\text{s}$ echo spacing).
2. **Native Mixed-Signal Architecture (AD3 14-bit 125 MSPS `AnalogIn` for RX + AD3 14-bit 125 MSPS `AnalogOut` / `DigitalOut` for TX):** **100% feasible with zero PCB layout changes** on the Fall 2018 transceiver board. It provides the same 14-bit vertical resolution as the on-board `LTC2314-14` at **27× higher maximum sample rate** (125 MSPS vs. 4.5 MSPS), hardware cross-triggering (`trigsrcAnalogOut1`), phase-coherent carrier + AM/PM modulation nodes for CPMG pulse sequences, and an additional coherent AWG (`W2`) and scope channel (`CH2`) for advanced NMR experiments.

---

## 1. Baseline Requirements of the EECS 397 Pulsed NMR System

| Subsystem | Original EECS 397 Implementation (`NMR_Transceiver.sch`) | Key Technical Parameters |
| :--- | :--- | :--- |
| **Magnet & $f_0$** | Permanent magnet ($B_0 \approx 0.10\text{--}0.14\text{ T}$) | Proton Larmor frequency **$f_0 \approx 4.3\text{--}5.8\text{ MHz}$** ($\gamma = 42.5781\text{ MHz/T}$) |
| **FPGA-to-PCB Interface** | 40-pin header `P2` (`DE1-SOC_GPIO`, `GPIO_1`) | 5 active 3.3 V CMOS signals: `TX_PULSE_P` (`GPIO_1[23]`), `TX_PULSE_N` (`GPIO_1[29]`), `ADC_CSN` (`GPIO_1[17]`), `ADC_CLK` (`GPIO_1[15]`), `ADC_SDO` (`GPIO_1[13]`) |
| **TX Chain** | `U1` (`74LVC2G125` buffer) $\rightarrow$ `Q1`/`Q2` (`BC846`) $\rightarrow$ `U2` (`THS4141` 2nd-order MFB LPF, $f_c \approx 6\text{ MHz}$) $\rightarrow$ `U3`/`U4` (dual `LM7372` PA on $\pm 15\text{ V}$) $\rightarrow$ `T1` (Coilcraft PWB transformer) | Converts differential excitation into ~1 W ($\sim 60\text{ V}_{\text{pp}}$ across matched coil) RF pulses |
| **Duplexer & Probe** | McLachlan passive lumped-element duplexer (`BAS16` diodes + LC) + binary DIP-switch matching network (`SW1`/`SW2`, `C150`–`C165`) | Ringdown time $\sim 10\text{--}16\text{ }\mu\text{s}$ |
| **RX Chain** | Tuned cascode JFET LNA (`Q3`–`Q5` `BF862`, ~59 dB gain, NF < 0.2 dB) $\rightarrow$ 4-stage `LT6231` (`U5`, `U6`) amplifier/filter biased at $2.048\text{ V}$ (`U7` `LT6654`) | Total gain ~90–100 dB; final analog output accessible at test point **`TP23` (`RX4`) / jumper `JP17` (`ST2`)** before the ADC |
| **Digitizer** | On-board `U8` (`LTC2314-14`, 14-bit serial SAR ADC) driven by `ADC_LTC2314_SPI.v` | Max **4.5 MSPS** (at 175 MHz FPGA PLL clock); typically run at **3.0 MSPS** via bandpass undersampling (`bandpass_sampling.m`) |
| **CPMG Pulse Program** | `NMR_Controller.v` + `NMR_PULSE_PROGRAM.v` | $t_{p,\pi/2} \approx 7\text{ }\mu\text{s}$ ($0^\circ / 180^\circ$ PAP phase cycling), $t_{p,\pi} \approx 11.2\text{ }\mu\text{s}$ ($90^\circ$ phase), $t_E = 150\text{ }\mu\text{s}$, $N_{\text{echo}} = 5\text{--}128$ (scan duration $0.75\text{--}19.2\text{ ms}$), 256 samples/echo, $T_R = 4\text{ s}$ |

---

## 2. Connected AD3 Hardware Specifications & Memory Configurations

Enumerating the connected Digilent Analog Discovery 3 (`SN: 210415C1188A`, WaveForms SDK `3.25.1`) reveals six hardware FPGA buffer configurations:

| Config Index | `AnalogIn` Buffer (CH1/CH2, 14-bit @ 125 MSPS) | `AnalogOut` Buffer (W1/W2, 14-bit @ 125 MSPS) | `DigitalIn` Buffer (DIO 0–15 @ 125 MSPS) | `DigitalOut` Buffer (DIO 0–15 @ 125 MSPS) | Optimal NMR Use Case |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **0** | 16,384 | 16,384 | 16,384 | 2,048 | Balanced AM/PM envelope TX + single-buffer RX |
| **1** | **32,768** | 4,096 | 4,096 | 2,048 | Deep single-buffer RX capture + 4kS AM/PM TX envelope |
| **2** | 8,192 | **32,768** | 2,048 | 2,048 | High-resolution 32kS AM/PM TX envelope + 8kS RX |
| **3** | 16,384 | 4,096 | **32,768** | 2,048 | Mixed analog + high-speed digital logic diagnostics |
| **4** | 4,096 | 4,096 | **32,768** | **32,768** | `DigitalOut` ROM-mux TX pattern (32kS) + analog RX |
| **5** | 8,192 | 16,384 | 2,048 | 2,048 | Dual-channel custom waveform synthesis |

---

## 3. Subsystem Feasibility & Architecture Design

### 3.1 Coherent CPMG Transmitter Synthesis (`W1` / `W2` & `DIO`)

In a Carr-Purcell-Meiboom-Gill (CPMG) sequence ($90^\circ_{\pm x} - [\tau - 180^\circ_y - \tau]_n$), the RF carrier phase must remain continuous across the entire pulse train so that the $180^\circ_y$ refocusing pulses maintain a deterministic $+90^\circ$ phase relationship relative to the initial $90^\circ_x$ excitation pulse, and the receiver demodulator maintains a deterministic phase reference relative to the echoes.

The AD3 supports **two hardware-coherent TX synthesis methods**:

1. **Hardware Carrier DDS + AM/PM Modulation Nodes (`AnalogOut` W1/W2):**
   - Each AD3 `AnalogOut` channel contains three hardware DDS nodes running at up to 125 MSPS:
     - **`AnalogOutNodeCarrier` (Node 0):** Generates a continuous, phase-coherent sine wave at the Larmor frequency $f_0$ ($4.3\text{--}5.8\text{ MHz}$).
     - **`AnalogOutNodeAM` (Node 2, `fMode = 1` Amplitude Modulation, `funcCustomPattern`):** Modulates the carrier envelope between `-100%` (`0 V` output during inter-pulse delays and echo acquisition windows, when Carrier amplitude is scaled with `Offset = 100%` or using `funcCustomPattern` with `Amplitude = 100%, Offset = -100%` or `SUM` mode) and `+0%`/`+100%` (full amplitude during $t_{p,\pi/2}$ and $t_{p,\pi}$ pulses).
     - **`AnalogOutNodeFM` (Node 1, `fMode = 2` Phase Modulation or `fMode = 3` PMD in degrees, `funcCustomPattern`):** Instantaneously shifts the carrier phase between $0^\circ$ (or $180^\circ$ on even scans for PAP phase cycling) during the $90^\circ_{\pm x}$ pulse and $+90^\circ$ during all $180^\circ_y$ refocusing pulses.
   - Because the carrier DDS runs at 125 MSPS independently of the modulation pattern rate, a 4,096- to 32,768-point envelope buffer can span a multi-millisecond CPMG sequence while preserving sub-nanosecond RF carrier phase coherence.
   - **Direct PCB Interface:** `W1` (or `W1`/`W2` differential) can drive jumpers `JP1`/`JP2` (`TX1`/`~TX1`) directly into the `LM7372` power amplifier stage (`U3`/`U4`), or drive `TX_PULSE_P`/`N` through `U1`/`U2`.

2. **Hardware Digital ROM Multiplexer (`DigitalOut` `DwfDigitalOutTypeROM`):**
   - Mirrors the original Verilog `NMR_Controller.v` architecture inside the AD3's Spartan-7 FPGA:
     - `DIO 0` and `DIO 1` (`DwfDigitalOutTypePulse`) generate continuous $0^\circ$ and $90^\circ$ square-wave clocks at $f_0$.
     - `DIO 2` (`TX_EN`) and `DIO 3` (`TX_PHASE`) (`DwfDigitalOutTypeCustom`) output the slow CPMG gate and phase-select envelopes (up to 32,768 bits in Config 4).
     - `DIO 4` (`TX_PULSE_P`) and `DIO 5` (`TX_PULSE_N`) (`DwfDigitalOutTypeROM`) act as a 60 ns combinational lookup table that routes `(DIO 0, ~DIO 0)` during $90^\circ_x$, `(DIO 1, ~DIO 1)` during $180^\circ_y$, and `(0, 0)` during receive windows.

### 3.2 Triggered Receiver Acquisition & Digital Quadrature Demodulation (`AnalogIn` CH1/CH2)

- **Zero-Modification PCB Hookup:** Pulling jumper `JP17` (`ST2`) on `NMR_Transceiver.sch` exposes `TP23` (`RX4`), the output of the final `LT6231` RX amplifier stage (`U6B`). Connecting AD3 `1+` to `TP23` and `1-` to either `GND` or the `2.048 V` mid-supply reference (`U7` `LT6654`) digitizes the NMR signal with 14-bit resolution at up to 125 MSPS.
- **Deterministic Hardware Cross-Triggering:** Arming `AnalogIn` with `FDwfAnalogInTriggerSourceSet(hdwf, trigsrcAnalogOut1)` locks $t = 0$ of the scope acquisition to the exact start of the `AnalogOut` CPMG sequence with sub-sample determinism, enabling coherent multi-scan averaging and Phase-Alternating Pair (PAP) subtraction.
- **Nyquist Oversampling vs. Bandpass Undersampling:**
  - In **Config 1** (32,768 samples), the AD3 can capture a complete multi-echo CPMG train in a single hardware buffer (`acqmodeSingle`) at rates from **1.6 MSPS to 32+ MSPS** (using `filterAverage` to decimate from 125 MSPS, suppressing out-of-band noise folding and boosting ENOB), or stream longer scans via `acqmodeRecord`.
  - In Python, each echo window is digitally demodulated by multiplying by $\exp(-j 2\pi f_0 t)$ and low-pass / matched filtering to extract complex $I + jQ$ echo amplitudes.

### 3.3 Leveraging the Second Coherent AWG (`W2`) and Scope Channel (`CH2`) for Advanced NMR

Having a second phase-coherent 14-bit AWG (`W2`) and a second 14-bit 125 MSPS differential scope channel (`CH2`) opens up several capabilities beyond the original 2018 course:
1. **Simultaneous TX Pulse Monitoring (`CH2`) + RX Echo Acquisition (`CH1`):**
   - `CH2` can monitor the attenuated TX coil waveform (`CONN5` `RX_ATT`) during every scan to measure actual flip-angle stability, coil ringdown, and phase coherence in real time while `CH1` records the high-gain receiver output (`TP23`).
2. **True Differential / Arbitrary-Phase Quadrature TX Drive (`W1` + `W2`):**
   - `W1` and `W2` can either form a $180^\circ$ differential pair ($10\text{ V}_{\text{pp}}$ differential drive) or independently synthesize $I$ ($0^\circ/180^\circ$ on `W1`) and $Q$ ($90^\circ/270^\circ$ on `W2`) channels, or shaped pulses (sinc, Gaussian, composite $90^\circ_x 180^\circ_y 90^\circ_x$ pulses).
3. **Pulsed Field Gradient ($G_z$) Control for Diffusion / 1D MRI Projection (`W2`):**
   - When `W1` drives the RF transmitter, `W2` can generate synchronized trapezoidal current-driver waveforms for a $B_0$ gradient coil between the $90^\circ$ and $180^\circ$ pulses (Stejskal-Tanner PGSE diffusion or 1D frequency/phase encoding).
4. **Double Resonance / Spin Decoupling (`W2`):**
   - `W2` can synthesize a second independent RF frequency (e.g., $^{19}\text{F}$ or $^{13}\text{C}$ decoupling/saturation) phase-locked to the same master clock.

---

## 4. Course Curriculum Mapping (HW0–HW7)

| Homework | Original DE1-SoC +HP 8752C Lab | Modernized AD3 + Python Lab |
| :--- | :--- | :--- |
| **HW0** | Quartus Prime, SystemBuilder, Qsys, JTAG Tcl (`switches_to_leds`) | Python `AD3Device` API, W1$\rightarrow$CH1 loopback, FFT & ENOB characterization |
| **HW1** | Coil winding & matching network tuning on shared HP 8752C VNA | Coil $L, R_s, Q$ & $S_{11}$ reflection tuning at each bench using AD3 Impedance/Network Analyzer |
| **HW2** | Populate LDOs; build 4-phase FPGA PLL in Qsys | Populate LDOs; measure LDO loop gain/PSRR & noise PSD with AD3 |
| **HW3 & HW4** | Populate JFET LNA & `LT6231` RX chain; measure $S_{21}$ on VNA | Automated Python Bode sweeps (`configure_sweep`) & NF/SNR analysis via AD3 |
| **HW5** | Populate `LM7372` TX PA; test $20\text{ }\mu\text{s}$ pulse on scope | Drive gated RF burst from AD3; measure coil voltage/current & power transfer |
| **HW6** | Populate duplexer & `LTC2314-14`; `AN661` PLL reconfiguration in Tcl | Measure duplexer ringdown; digitize `TP23` with AD3 14-bit ADC; compare Nyquist oversampling (`filterAverage`) vs. bandpass undersampling |
| **HW7** | 20-min Quartus compile, SD-card Linux boot, SSH `./nmr`, WinSCP to MATLAB | End-to-end Python CPMG pulse programmer, PAP phase cycling, digital IQ demodulation, and $T_2$ relaxation fitting |
