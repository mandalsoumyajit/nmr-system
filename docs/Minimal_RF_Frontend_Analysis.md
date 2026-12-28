# Balanced $100\,\Omega$ Differential Probe & Galvanically Isolated $\pm 12\text{ V}$ ADGS5412 Front-End Design

**Date:** October 17, 2026 (revision 3: October 19, 2026)  
**System Operating Point:** $B_0 = 473.73\text{ mT}$ ($^1\text{H}$ $f_0 = 20.170\text{ MHz}$), $11.0\text{ mm}$ Bore `BX044-N52` Halbach Dipole + Coilcraft `2929SQ-331` ($330\text{ nH}$, $Q = 114.3$) Probe + Digilent Analog Discovery 3 (AD3) with **Digilent BNC Adapter Board**  
**Datasheets & Reference Files:**
- Active T/R Switch Datasheet: ADGS5412.pdf
- Probe Inductor Datasheet: 1515sq.pdf
- Wideband RF Transformer Datasheet: Coilcraft PWB Designer_s Kit.pdf
- Simulation Model & Results (built on `MRSpinDynamics`):
  - [model_balanced_isolated_frontend.py](../model_balanced_isolated_frontend.py)
  - [balanced_isolated_frontend_analysis.png](../results/balanced_isolated_frontend_analysis.png)
  - [balanced_isolated_frontend_analysis.json](../results/balanced_isolated_frontend_analysis.json)

---

> **To build the system, follow [Build_v1.md](Build_v1.md).**  This document records why it is designed the way it is.  The magnet as built gives about 17.46 MHz, not the 18.29 MHz calculated and used below.

## Revision 3 status (2026-10-19): what is built, and what in this document it supersedes

Sections 1–11 record the design study in the order it was done, so their early parts name
parts and values that were later replaced.  **The as-built design is §11.7 plus §12**; where
an earlier section disagrees, the table below says which value is in the boards.

| Topic | Earlier sections say | As built (rev 3) | Where it is decided |
| :--- | :--- | :--- | :--- |
| RX amplifier | `OPA2855` / `ADA4897-2` dual op-amp (§1, §4, §5) | `GALI-74+` LNA + two `AD8045ARDZ` MFB band-pass stages (Case 5) | §7, §11.7 |
| Digital isolator | `ISO7730DW` / `Si8640` (§1, §5, §11.7 diagram) | `ISO7740DW` (4 forward channels; pin 7 NC, pin 10 EN2 tied high) | §12.4 |
| AFE rails | `ADP7118` / `ADP7182` ±5 V LDOs (§5) | `LT3042EDD` +10 V (receiver) and +5 V (isolator side 2, probe logic) from the ±12 V battery | §11.1, §12 |
| Series match caps | 2 × 22 pF (§5); 2 × 39 pF for 20.17 MHz (§2) | **2 × 47 pF** and $C_1$ = **180 pF** + 5–30 pF trimmer, for the rev-3 magnet's 18.29 MHz | §2, §7.4 |
| T/R switch package | `ADGS5412BRUZ` (TSSOP) in places | `ADGS5412BCPZ`, 24-lead 4 × 4 mm LFCSP (the only package made), exposed pad to VSS | §12.1 |
| Probe paddle | 6.0 mm (§10.1), gradient wires at ±2.40 mm | **5.2 mm**, wires at ±2.05 mm: the 6.0 mm paddle does not clear the bore at worst-case tolerance | §12.2 |
| Gradient efficiency | 89.01 mT/m/A | **89.42 mT/m/A** at the 5.2 mm paddle (Biot-Savart, `verify_bore_cross_section.py`) | §12.2 |
| Ballast inductor | Murata `1410475C` (100 µH, 7.5 A, 28 mΩ) | Murata **`1410460C`** (100 µH, 6.0 A, 33 mΩ, Ø24.4 × 18.5 mm): no `1410475C` exists in the 1400-series datasheet (`docs/kmp_1400.pdf`); the 1410460C is the 100 µH part closest to the figures used in §11.5 | §12.4 |
| EPC2152 gate supply | `VDD` = +5 V_AD3 (§12 of rev 2) | `VDD` = +12 V_GRAD (datasheet range 11–13 V, UVLO 6.5 V; 5 V would never switch the bridge) — as §11.5 already stated | §12.4 |
| Magnet / f0 | $B_0 = 473.7$ mT, $f_0 = 20.17$ MHz (bars at 8.675 mm, zero wall at the bore) | **$B_0 = 429.6$ mT, $f_0 = 18.29$ MHz** (the printed holder's 0.9 mm walls, 0.4 mm off the boards, put the bars at 9.099 mm; 17.7-18.9 MHz with the bar tolerance).  The band-pass is retuned (43 pF, section 7.3) and so are the probe tank and match ($C_1$ 180 pF + 5–30 pF trimmer, $C_{2a} = C_{2b}$ 47 pF, section 7.4) | Halbach doc section 5, sections 7.3–7.4 |
| System base | none: the AD3 would hang on the AFE's socket through the adapter | **3D-printed base** (SLA resin) in two ribbed, butt-jointed tiles: AD3 cradle with a push screw, the adapter on its own 8 mm feet, the AFE on 8 mm standoffs level with it (both 10 mm stock parts as built, the AD3 raised 2 mm), the probe on 15 mm standoffs and the holder on its feet, all on the plate's top face; holes read from the board files; JLC3DP brass inserts; 119/119 fit checks | section 13 |
| Number of boards | two (probe + transceiver) | three: main probe board, aux (top) probe board, AFE board | §12 |

---

## 1. Architecture Overview: Balanced $100\,\Omega$ Probe (Dual $50\,\Omega$ Coax) + Galvanically Isolated $\pm 12\text{ V}$ Front-End

Connecting a balanced **$100\,\Omega$ differential probe** to the front-end via **two $50\,\Omega$ coaxial cables** (`Coax +` and `Coax -`) creates a completely symmetric architecture from the AD3's isolation transformers through the dual TX power amplifier (`THS3092`), the quad SPST switch (`ADGS5412`), and the probe coil (`2929SQ-331`):

```mermaid
flowchart LR
    subgraph AD3_SIDE["AD3 + Digilent BNC Adapter (USB / FPGA Ground: GND_AD3)"]
        W1["W1 BNC (50 Ω Jumper)\n20.17 MHz RF Excitation"]
        CH1["CH1 BNC (1 MΩ AC-Coupled)\n100 MSPS 14-Bit ADC"]
        DIO["Pass-Through Header\nDIO0: CS | DIO1: SCLK | DIO2: SDI\n+3.3V Digital Supply & GND_AD3"]
    end

    subgraph ISO["Galvanic Isolation Barrier (300 V - 5000 Vrms)"]
        T1["T1: Coilcraft PWB2010-1L\n1:1 Center-Tapped Balun\n(0.03-250 MHz, 300 V Iso)"]
        T2["T2: Coilcraft PWB1040L (1:2 V)\nor PWB1010-1L (1:1 V)\nWideband RF Transformer"]
        U_ISO["U_ISO: TI ISO7730 / Si8640\nCapacitive Digital Isolator\n(Side 1: GND_AD3 | Side 2: GND_BAT)"]
    end

    subgraph FE_SIDE["Isolated Front-End Board (±12 V Li-Ion Battery Ground: GND_BAT)"]
        TX_AMP["U1: Dual THS3092D (±12 V)\nDifferential BTL TX Driver\nU1-A (+V) & U1-B (-V)\nUp to 20.4 V_pk,diff (2.08 W)"]
        SW["U2: ADGS5412 Quad SPST (±12 V)\nSW1: TX+ Series | SW2: TX- Series\nT_balun -> SW3: RX Series\nSW4: Shunt LNA Clamp"]
        LNA["U3: Dual Low-Noise Op-Amp\nADA4897-2 / OPA2855 / ADA4898-2\nCascaded Gain = 60 dB (1000 V/V)"]
    end

    subgraph PROBE["Balanced 100 Ω Probe (via Dual 50 Ω Coax Cables)"]
        COAX["2× 50 Ω Coax Cables\n(Coax+ and Coax- = 100 Ω Diff)"]
        MATCH["Symmetric Match & Coil\nC2a = C2b = 40.6 pF (or 23.1 pF)\nC1 = 170.0 pF (150 pF + Trimmer)\nL1: Coilcraft 2929SQ-331 (330 nH)"]
    end

    W1 --> T1 --> TX_AMP --> SW
    DIO --> U_ISO --> SW
    SW <--> COAX <--> MATCH
    SW --> LNA --> T2 --> CH1
```

### Key Advantages of the Balanced $100\,\Omega$ Differential Topology:
1. **$4\times$ Higher TX Power Headroom on $\pm 12\text{ V}$ via Bridge-Tied Load (BTL) Differential Drive:**
   - The center-tapped secondary of `T1` (**Coilcraft `PWB2010-1L`**, Page 2 of Coilcraft PWB Designer_s Kit.pdf) splits the single-ended `W1` signal into a balanced differential pair ($+V_{\text{in}}/2$ and $-V_{\text{in}}/2$) driving the two amplifiers (`U1-A` and `U1-B`) of a single 8-pin **TI `THS3092D`** on $\pm 12\text{ V}$.
   - `U1-A` drives `Coax +` (up to $+10.2\text{ V}_{\text{pk}}$) through `SW1`, while `U1-B` drives `Coax -` (down to $-10.2\text{ V}_{\text{pk}}$) through `SW2`, producing up to **$20.4\text{ V}_{\text{pk,diff}}$ ($40.8\text{ V}_{\text{pp,diff}}$)** across the $100\,\Omega$ balanced load!
2. **Symmetric Electric Field & Virtual Ground at the Sample Center:**
   - Splitting the series matching capacitance equally across both coil legs ($C_{2a} = C_{2b}$) places a virtual ground at the center turn of the `2929SQ` inductor. This halves the peak voltage-to-ground across the coil ($\pm 49\text{ V}_{\text{pk}}$ per leg instead of $98\text{ V}_{\text{pk}}$ single-ended), minimizes dielectric/capacitive coupling to the sample, and rejects common-mode interference along the two $50\,\Omega$ coaxial cables.
3. **Lower Switch Loss & Lower Noise Figure at $100\,\Omega$ Differential Impedance:**
   - Because the balanced line impedance is $100\,\Omega$ ($2 \times 50\,\Omega$), the `ADGS5412`'s $10.5\,\Omega$ switch resistance is a smaller fraction of the line impedance than in a $50\,\Omega$ single-ended system, reducing switch thermal noise and yielding a **$3.58\text{ dB}$ front-end Noise Figure**.

---

## 2. Balanced $100\,\Omega$ Probe Matching Network Design (`MRSpinDynamics`)

Using [`matching_network_design2`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/probes/matched.py#L44-L133) and [`PassiveTwoPort`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/receiver_frontend.py#L40-L148) in [model_balanced_isolated_frontend.py](../model_balanced_isolated_frontend.py) for the **Coilcraft `2929SQ-331`** ($L = 330\text{ nH}$, $Q = 114.3$, $R_{\text{coil}} = 0.3659\,\Omega$, $X_L = 41.82\,\Omega$ at $f_0 = 20.170\text{ MHz}$):

- **Shunt Differential Tuning Capacitor ($C_1$, directly across `2929SQ-331` terminals):**
  - Intrinsic $100\,\Omega$ match: $C_1 = 177.37\text{ pF}$
  - `ADGS5412` switch-capacitance-compensated match: **$C_1 = 170.02\text{ pF}$** (implemented as **$150\text{ pF}$ fixed C0G/NP0 + $5\text{--}30\text{ pF}$ non-magnetic SMD trimmer**).
- **Balanced Series Matching Capacitors ($C_{2a} = C_{2b} = 2 C_{2,\text{diff}}$, one in series with each $50\,\Omega$ coax center conductor):**
  - Intrinsic $100\,\Omega$ match (at coax port): $C_{2,\text{diff}} = 11.53\text{ pF} \implies \mathbf{C_{2a} = C_{2b} = 23.07\text{ pF}}$ ($22\text{ pF}$ standard C0G).
  - `ADGS5412` switch-capacitance-compensated match: $C_{2,\text{diff}} = 20.32\text{ pF} \implies \mathbf{C_{2a} = C_{2b} = 40.65\text{ pF}}$ ($39\text{ pF}$ standard C0G).

---

## 3. Maximum TX Output Power Estimation ($\pm 12\text{ V}$ Li-Ion + Dual `THS3092` BTL + `ADGS5412`)

In the balanced Bridge-Tied Load (BTL) configuration, `U1-A` and `U1-B` (`THS3092` on $\pm 12\text{ V}$) drive `SW1` and `SW2` (`ADGS5412` on $\pm 12\text{ V}$, $R_{\text{ON}} = 10.5\,\Omega$ each) in series with the $100\,\Omega$ balanced probe loop. The maximum output power is bounded by:
1. **Voltage-Swing Limit on $\pm 12\text{ V}$ Rails:** Each channel of the `THS3092` swings up to **$\pm 10.2\text{ V}_{\text{pk}}$** before clipping, giving a differential swing of **$V_{\text{diff,max}} = 20.4\text{ V}_{\text{pk}}$ ($40.8\text{ V}_{\text{pp}}$)**. Into $R_{\text{diff}} = 100\,\Omega$, the peak loop current is **$204.0\text{ mA}_{\text{pk}}$** ($144.2\text{ mA}_{\text{rms}}$)—comfortably below both the `THS3092`'s $250\text{ mA}_{\text{pk}}$ rating and the `ADGS5412`'s **$261\text{ mA}_{\text{pk}}$ pulsed limit** (Table 8, Page 13 of ADGS5412.pdf).
2. **Switch/Amplifier Current Limit ($250\text{--}261\text{ mA}_{\text{pk}}$):** If matched to $R_{\text{diff}} = 81.6\,\Omega$ so $20.4\text{ V}_{\text{pk}}$ drives the full $250\text{ mA}_{\text{pk}}$ linear current limit, the amplifier outputs **$2.55\text{ W}_{\text{pk}}$** ($+34.1\text{ dBm}$).

| TX Operating Regime (`2929SQ-331` at $20.17\text{ MHz}$) | **Nominal Conservative BTL**<br>($\pm 8.0\text{ V}$/leg into $100\,\Omega$) | **Max Unclipped $\pm 12\text{ V}$ Rail**<br>($\pm 10.2\text{ V}$/leg into $100\,\Omega$) | **Max Current Limit**<br>($250\text{ mA}_{\text{pk}}$ at $20.4\text{ V}_{\text{pk,diff}}$) |
| :--- | :---: | :---: | :---: |
| **Differential TX Peak Voltage ($V_{\text{diff,pk}}$ / $V_{\text{diff,pp}}$)** | $16.0\text{ V}_{\text{pk}}$ ($32.0\text{ V}_{\text{pp}}$) | **$20.4\text{ V}_{\text{pk}}$ ($40.8\text{ V}_{\text{pp}}$)** | $20.4\text{ V}_{\text{pk}}$ ($40.8\text{ V}_{\text{pp}}$) |
| **Peak Loop Current ($I_{\text{loop,pk}}$ vs. $261\text{ mA}$ `ADGS5412` limit)** | $160.0\text{ mA}_{\text{pk}}$ ($61\%$ of max) | **$204.0\text{ mA}_{\text{pk}}$ ($78\%$ of max)** | $250.0\text{ mA}_{\text{pk}}$ ($96\%$ of max) |
| **Total TX Amplifier Peak Output Power ($P_{\text{TX,out}}$)** | $1.28\text{ W}_{\text{pk}}$ ($+31.1\text{ dBm}$) | **$2.08\text{ W}_{\text{pk}}$ ($+33.2\text{ dBm}$)** | **$2.55\text{ W}_{\text{pk}}$ ($+34.1\text{ dBm}$)** |
| **`ADGS5412` Switch Dissipation ($P_{\text{SW1+SW2}}$)** | $0.27\text{ W}_{\text{pk}}$ ($<3\text{ mW}$ avg) | **$0.44\text{ W}_{\text{pk}}$ ($<5\text{ mW}$ avg)** | $0.66\text{ W}_{\text{pk}}$ ($<7\text{ mW}$ avg) |
| **Net Peak RF Power Delivered to Coil ($P_{\text{coil}}$)** | **$1.01\text{ W}_{\text{pk}}$** | **$1.64\text{ W}_{\text{pk}}$** | **$1.89\text{ W}_{\text{pk}}$** |
| **Peak Coil Current ($I_{\text{coil,pk}}$) & Leg Voltage to GND** | $2.35\text{ A}_{\text{pk}}$ ($\pm 49.2\text{ V}_{\text{pk}}$/leg) | **$3.00\text{ A}_{\text{pk}}$ ($\pm 62.7\text{ V}_{\text{pk}}$/leg)** | $3.22\text{ A}_{\text{pk}}$ ($\pm 67.3\text{ V}_{\text{pk}}$/leg) |
| **Achieved $90^\circ$ / $180^\circ$ Pulse Width ($t_{90}$ / $t_{180}$)** | **$4.23\,\mu\text{s}$ / $8.46\,\mu\text{s}$** | **$3.32\,\mu\text{s}$ / $6.64\,\mu\text{s}$** | **$3.09\,\mu\text{s}$ / $6.18\,\mu\text{s}$** |

> **Rev 3 as built (2026-10-20):** W1 rolls off to 2.52 V pk at f0, so the THS3092 stages now have a gain of 8.50 (§12.7 item 9) to reach the rails; the crossed diodes in series with each leg (§12.7 item 10) cost about 1 dB at the match, so at full drive $t_{90}$ ≈ 3.7 µs and $t_{180}$ ≈ 7.5 µs rather than the 3.32 / 6.64 µs above.

---

## 4. AD3 ADC Quantization & Input Noise Floor Check (Live Hardware Measurement)

To check whether ADC quantization and input-stage noise from the AD3 are significant, [model_balanced_isolated_frontend.py](../model_balanced_isolated_frontend.py) directly queried the **live USB-connected AD3 (`SN: 210415C1188A`)** at $f_s = 100\text{ MSPS}$ on `CH1` and compared it against the ideal 14-bit quantization floor:

1. **Ideal 14-Bit Quantization Noise vs. Measured Live AD3 Noise Floor:**
   - **Full-Scale Range (High-Sensitivity Scope Range):** $5.0\text{ V}_{\text{pp}}$ ($\pm 2.5\text{ V}$), where **$1\text{ LSB} = 305.18\,\mu\text{V}$**.
   - **Ideal 14-Bit Quantization Noise ($\text{LSB}/\sqrt{12}$ over $50\text{ MHz}$ Nyquist):** $88.10\,\mu\text{V}_{\text{rms}}$, or **$12.46\text{ nV}/\sqrt{\text{Hz}}$**.
   - **Measured Live AD3 `CH1` Noise Floor ($\pm 2.5\text{ V}$ range at $100\text{ MSPS}$):**
     - Broadband RMS noise: **$788.2\,\mu\text{V}_{\text{rms}}$** (corresponding to an effective **$\text{ENOB} = 10.84\text{ bits}$** across $50\text{ MHz}$ due to the AD3's internal $1\text{ M}\Omega$ buffer/attenuator + ADC thermal noise).
     - Measured noise spectral density around **$20.17\text{ MHz}$**: **$95.7\text{ nV}/\sqrt{\text{Hz}}$** on the $\pm 2.5\text{ V}$ range (and **$957.2\text{ nV}/\sqrt{\text{Hz}}$** if switched to the $\pm 25\text{ V}$ attenuator range!).
2. **Why Increasing RX Gain from $40\text{--}52\text{ dB}$ up to $60\text{ dB}$ ($1000\times$) Is Essential:**
   - The analog front-end's input-referred noise density (coil + `ADGS5412` + LNA) is $1.59\text{ nV}/\sqrt{\text{Hz}}$ ($\text{NF}_{\text{analog}} = 3.58\text{ dB}$).
   - Because the real AD3 `CH1` noise floor at $20.17\text{ MHz}$ is **$95.7\text{ nV}/\sqrt{\text{Hz}}$** ($7.7\times$ higher than ideal 14-bit quantization noise):

| Total RX Voltage Gain ($G_{\text{RX}}$) | Water Echo Peak at AD3 `CH1` | Water Echo in 14-Bit LSBs ($\text{LSBs}_{\text{pp}}$) | Broadband Thermal Noise Dither ($\text{LSBs}_{\text{rms}}$) | System $\text{NF}$ on $\pm 2.5\text{ V}$ Range ($\Delta\text{NF}_{\text{ADC}}$) | System $\text{NF}$ on $\pm 25\text{ V}$ Range ($\Delta\text{NF}_{\text{ADC}}$) | Single-Echo SNR ($50\text{ kHz}$ BW) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **$40\text{ dB}$ ($100\times$)** | $13.3\text{ mV}_{\text{pk}}$ | $87\text{ LSBs}_{\text{pp}}$ | $2.8\text{ LSBs}_{\text{rms}}$ | $4.99\text{ dB}$ (**$+1.42\text{ dB}$ penalty**) | $19.56\text{ dB}$ ($+15.98\text{ dB}$) | $231.4$ |
| **$52\text{ dB}$ ($400\times$)** | $52.8\text{ mV}_{\text{pk}}$ | $346\text{ LSBs}_{\text{pp}}$ | $11.0\text{ LSBs}_{\text{rms}}$ | $3.68\text{ dB}$ (**$+0.11\text{ dB}$ penalty**) | $8.94\text{ dB}$ ($+5.36\text{ dB}$) | $269.3$ |
| **$60\text{ dB}$ ($1000\times$, Recommended)** | **$132.7\text{ mV}_{\text{pk}}$** | **$870\text{ LSBs}_{\text{pp}}$** | **$27.6\text{ LSBs}_{\text{rms}}$** | **$3.59\text{ dB}$ ($+0.017\text{ dB}$)** | **$4.99\text{ dB}$ ($+1.42\text{ dB}$)** | **$272.0$** |
| **$64\text{ dB}$ ($1585\times$)** | $210.3\text{ mV}_{\text{pk}}$ | $1,378\text{ LSBs}_{\text{pp}}$ | $43.8\text{ LSBs}_{\text{rms}}$ | $3.58\text{ dB}$ ($+0.007\text{ dB}$) | $4.20\text{ dB}$ ($+0.62\text{ dB}$) | $272.3$ |

> [!IMPORTANT]
> **How to Achieve $60\text{--}62\text{ dB}$ ($1000\text{--}1250\times$) RX Gain with Zero Extra Components:**
> 1. Set each stage of the dual ultralow-noise op-amp `U3` (**TI `OPA2855`** [$8\text{ GHz}$ GBW, $0.98\text{ nV}/\sqrt{\text{Hz}}$] or **ADI `ADA4897-2` / `ADA4898-2`**) to **$G_1 = 25\text{ V/V}$ ($28\text{ dB}$) and $G_2 = 25\text{ V/V}$ ($28\text{ dB}$)** by changing the feedback resistors from $475\,\Omega / 24.9\,\Omega$ to **$604\,\Omega / 24.9\,\Omega$** ($G_{\text{LNA}} = 25.25 \times 25.25 = 638\text{ V/V} = 56.1\text{ dB}$).
> 2. Use a **Coilcraft `PWB1040L`** ($1:4$ impedance ratio = **$1:2$ voltage step-up $= +6.0\text{ dB}$ passive gain**, $0.15\text{--}400\text{ MHz}$, Page 2 of Coilcraft PWB Designer_s Kit.pdf) for the RX output isolation transformer `T2` driving the AD3's high-impedance ($1\text{ M}\Omega$) `CH1` BNC input!
> 3. Together, $638\text{ V/V} \times 1.95\text{ V/V} = \mathbf{1244\text{ V/V}}$ (**$61.9\text{ dB}$ total RX gain**) with the **exact same component count**, placing the water echo at **$165\text{ mV}_{\text{pk}}$ ($1,080\text{ LSBs}_{\text{pp}}$)** on `CH1` with $< 0.01\text{ dB}$ ADC noise figure penalty!

---

## 5. Complete Bill of Materials (Balanced $100\,\Omega$ + Isolated $\pm 12\text{ V}$ Front-End)

| Ref | Component / Part Number | Package | Function |
| :--- | :--- | :--- | :--- |
| **`T1`** | **Coilcraft `PWB2010-1L`** | SMD 6-pin | $1:1$ center-tapped wideband RF balun/isolator ($0.03\text{--}250\text{ MHz}$, $300\text{ V}$ iso) splitting `W1` BNC into differential $\pm\text{TX}$ |
| **`T_bal`** (`T_RX`) | **Coilcraft `PWB-2-BLC`** | SMD 6-pin | $1:2$ wideband balun ($0.20\text{--}400\text{ MHz}$, $0.35\text{ dB}$) after the series RX switches `SW3`/`SW4`: the $100\,\Omega$ balanced match on its centre-tapped secondary, the $50\,\Omega$ RX coax on its primary |
| **`T2`** | **Coilcraft `PWB1040L`** ($1:4$ Z / $1:2$ V) | SMD 6-pin | $1:2$ voltage step-up ($+6\text{ dB}$) wideband RF isolation transformer ($0.15\text{--}400\text{ MHz}$, $300\text{ V}$ iso) driving AD3 `CH1` BNC |
| **`U_ISO`** | **TI `ISO7730DW`** (or `ISO7741` / `Si8640`) | SOIC-8 / 16 | Capacitive digital SPI isolator (`CS`, `SCLK`, `SDI` across `GND_AD3` $\leftrightarrow$ `GND_BAT`) |
| **`U1`** | **TI `THS3092D`** | SOIC-8 | $\pm 12\text{ V}$ Dual high-current ($250\text{ mA}$/ch) RF op-amp in Bridge-Tied Load (BTL) differential mode (up to $2.08\text{--}2.55\text{ W}_{\text{pk}}$) |
| **`U2`** | **ADI `ADGS5412BCPZ`** | 24-LFCSP | $\pm 12\text{ V}$ SPI Quad-SPST T/R Switch (`SW1` = `TX+`, `SW2` = `TX-`, `SW3` = Series `RX`, `SW4` = Shunt LNA Clamp) |
| **`U3`** | **TI `OPA2855`** (or ADI **`ADA4897-2`** / **`ADA4898-2`**) | SOIC-8 | Dual ultralow-noise ($0.98\text{ nV}/\sqrt{\text{Hz}}$) RX LNA ($G = 25.25 \times 25.25 = 638\text{ V/V}$, or $1244\text{ V/V}$ [$61.9\text{ dB}$] with `T2`) |
| **`U4, U5`** | **ADI `ADP7118AUJZ-5.0` & `ADP7182AUJZ-5.0`** | TSOT-23-5 | Ultralow-noise $\pm 5.0\text{ V}$ LDOs from $\pm 12\text{ V}$ Li-ion battery (powers `U3`, `ADGS5412` `VL`, and `U_ISO` `VCC2`) |
| **`L1`** | **Coilcraft `2929SQ-331JEB`** ($330\text{ nH}$, $Q=114$) | 2929 Square | Slide-through RF probe coil inside $11\text{ mm}$ Halbach bore (accepts $5\text{ mm}$ NMR tube) |
| **`C1a, C1b`** | **$150\text{ pF}$ NP0** + **$5\text{--}30\text{ pF}$ SMD Trimmer** | 0805 / SMD | Differential shunt tuning capacitor across `L1` ($177.2\text{ pF}$ total) |
| **`C2a, C2b`** | **2x $22\text{ pF}$** (intrinsic $23.1\text{ pF}$) C0G/NP0, $250\text{ V}$ | 0805 | Symmetric balanced series matching capacitors on `Coax +` and `Coax -` ($100\,\Omega$ differential match) |
| **`R_gain`** | **2x ($604\,\Omega, 24.9\,\Omega$)** + **$10\text{ nF}, 1\text{ k}\Omega$** | 0805 | `U3` Stage 1 & Stage 2 feedback networks ($G_1 = G_2 = 25.25\text{ V/V}$) and inter-stage DC block |

---

## 6. LTspice Simulation of TX/RX Mode Detuning (`ADGS5412.sub` + Balanced $100\,\Omega$ Probe)

Using Analog Devices' official LTspice subcircuit model (`ADGS5412.sub`, which models $R_{\text{ON}} = 9.20\,\Omega$, $C_{D(\text{OFF})} = 16.78\text{ pF}$, $C_{\text{feedthrough}} = 0.40\text{ pF}$, and $C_{D(\text{ON})} = 32.75\text{ pF}$ at $\pm 12\text{ V}$ and $20.170\text{ MHz}$), we simulated both **Transmit (TX) mode** (`SW1, SW2 = ON`, `SW3 = OFF`, `SW4 = ON`) and **Receive (RX) mode** (`SW1, SW2 = OFF`, `SW3 = ON`, `SW4 = OFF`) in [simulate_tx_rx_detuning_ltspice.py](../simulate_tx_rx_detuning_ltspice.py) (with LTspice netlists in `ltspice_sim/`, numerical output in [ltspice_tx_rx_detuning.json](../results/ltspice_tx_rx_detuning.json), and plots in [ltspice_tx_rx_detuning.png](../results/ltspice_tx_rx_detuning.png)).

### 6.1 Why an Unmatched High-$Z$ Op-Amp Causes Severe TX/RX Detuning ($+232\text{ kHz}$)

For a parallel-tuned ($C_1$), series-matched ($C_2$) probe connected via two $50\,\Omega$ coaxial cables ($100\,\Omega$ differential) to the `ADGS5412` switch, the effective parallel capacitance placed across the coil by the series branch is a strong function of the port termination resistance $R_{\text{port}}$:
$$C_{\text{total across coil}}(R_{\text{port}}) \approx C_1 + \frac{C_{2,\text{diff}}}{1 + (\omega_0 R_{\text{port}} C_{2,\text{diff}})^2}$$

* **In TX Mode (`SW1, SW2 = ON`):** The two `THS3092` BTL outputs ($R_{\text{out}} \approx 0.5\,\Omega$/leg) and `ADGS5412` switches ($R_{\text{ON}} = 9.20\,\Omega$/leg) present a low differential resistance $R_{\text{port,TX}} \approx 19.4\,\Omega$ to the coaxial pair, placing nearly the entire $C_{2,\text{diff}}$ in parallel with $C_1$ and pulling the TX resonance **down** to $f_{\text{peak,TX}} = \mathbf{20.044\text{ MHz}}$ (for $C_1 = 170.0\text{ pF}$, $C_{2,\text{leg}} = 40.65\text{ pF}$).
* **In RX Mode with an Unmatched High-$Z$ Op-Amp (`R_in = 1 MOhm`):** `SW1` and `SW2` turn OFF and `SW3` connects the probe to a capacitive open circuit ($R_{\text{port,RX}} \to \infty$, shunted only by the switch and op-amp capacitances), reducing the effective capacitance in parallel with $C_1$ and pushing the RX resonance **up** to $f_{\text{peak,RX}} = \mathbf{20.276\text{ MHz}}$.
* **Resulting Detuning:** $\Delta f_{\text{RX}-\text{TX}} = \mathbf{+232.0\text{ kHz}}$—larger than the entire $192\text{ kHz}$ loaded RX bandwidth! At $f_0 = 20.170\text{ MHz}$, TX power drops to $58.8\%$ of peak and RX sensitivity drops by $-3.42\text{ dB}$ (or by **$-8.28\text{ dB}$** at $f_{\text{peak,TX}}$, degrading the LTspice Noise Figure to **$7.52\text{ dB}$**).

### 6.2 Eliminating Detuning via a Matched $50\,\Omega$ RF LNA or Shunt-Feedback Op-Amp

When the RX amplifier presents a matched resistive termination ($50\,\Omega$ single-ended behind a **Coilcraft `PWB-2-BLC` $1:2$ balun** [$100\,\Omega$ balanced secondary : $50\,\Omega$ single-ended primary], or $100\,\Omega$ behind a `PWB1010L` $1:1$ balun), two beneficial effects occur simultaneously:
1. The RX port resistance locks the RX resonance to **$20.178\text{--}20.195\text{ MHz}$**, slashing $\Delta f_{\text{RX}-\text{TX}}$ by $6\times\text{--}10\times$ down to **$+24\text{ to }+41\text{ kHz}$**.
2. The resistive termination damps the loaded RX quality factor from $Q_{L,\text{RX}} = 105.6$ ($\text{BW} = 192\text{ kHz}$) to **$Q_{L,\text{RX}} = 48.5\text{--}58.7$ ($\text{BW} = 344\text{--}416\text{ kHz}$)**, so a $24\text{--}41\text{ kHz}$ shift represents $< 10\%$ of the $-3\text{ dB}$ bandwidth (**$< 0.09\text{ dB}$ RX gain variation** at $f_0 = 20.170\text{ MHz}$ and **$< 0.23\text{ dB}$** at $f_{\text{peak,TX}}$)!

```
  OPTION A: Matched 50-Ohm RF Amplifier (via Coilcraft PWB-2-BLC 1:2 Impedance Balun)
  ==================================================================================
  Coax+ (50 Ohm) ---+---> PWB-2-BLC (100:50 Ohm) ---> SW3 (9.2 Ohm) ---+---> [50-Ohm RF LNA] (e.g. PGA-103+ / ADL5535)
  Coax- (50 Ohm) ---+        (Np:Ns = sqrt(2):1)                      +---> SW4 (Shunt Clamp to GND during TX)

  OPTION B: Inverting Shunt-Feedback Op-Amp (50-Ohm Input via PWB-2-BLC 1:2 Balun)
  ==================================================================================
                                              R_F = 1,250 Ohm (G1 = -25 V/V)
                                         +----------------/\/\/----------------+
                                         |                                     |
  PWB-2-BLC (50 Ohm Pri) -> SW3 (9.2) --+--[ R_s = 40.8 Ohm ]--+---> (-) U3-A +---> V_out1
                                                                |     (+) GND
                                                                +---> (Virtual GND: R_in = 9.2 + 40.8 = 50.0 Ohm)

  OPTION C: Active Miller Shunt-Feedback Op-Amp ("Cold Termination" via 2.36 kOhm Miller Resistor)
  ================================================================================================
                                       R_Miller = (1 + |Av|) * 90.8 = 2,360 Ohm
                                 +----------------------/\/\/----------------------+
                                 |                                                 |
  PWB1010L (100 Ohm Sec) -> SW3 -+-> (+) U3-A (G1 = +25) ---> Inverting Tap/Stage -+---> V_out (Av = -25 V/V)
```

### 6.3 LTspice `.ac` and `.noise` Comparison Table ($20.170\text{ MHz}$, `ADGS5412.sub` at $\pm 12\text{ V}$)

| RX Amplifier Topology (`C2a = C2b` / `C1`) | TX Peak $f_{\text{TX}}$ ($\text{BW}_{\text{TX}}$) | RX Peak $f_{\text{RX}}$ ($\text{BW}_{\text{RX}}$) | TX-to-RX Detuning $\Delta f_{\text{RX}-\text{TX}}$ | TX Power @ $f_0$ (% of Peak) | RX Gain Loss @ $f_0$ / @ $f_{\text{TX}}$ | LTspice `.noise` $\text{NF}$ @ $f_0$ / @ $f_{\text{TX}}$ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Unmatched High-$Z$ Op-Amp** (`C2=40.7 pF`, `C1=170.0 pF`) | $20.044\text{ MHz}$ ($299\text{ kHz}$) | $20.276\text{ MHz}$ ($192\text{ kHz}$) | **$+232.0\text{ kHz}$ (Severe)** | $58.8\%$ | $-3.42\text{ dB}$ / **$-8.28\text{ dB}$** | $4.83\text{ dB}$ / **$7.52\text{ dB}$** |
| **2. Unmatched High-$Z$ Op-Amp** (`C2=23.1 pF`, `C1=176.7 pF`) | $20.184\text{ MHz}$ ($222\text{ kHz}$) | $20.264\text{ MHz}$ ($188\text{ kHz}$) | **$+80.0\text{ kHz}$ (Moderate)** | $98.5\%$ | $-3.01\text{ dB}$ / $-2.37\text{ dB}$ | $5.87\text{ dB}$ / $5.44\text{ dB}$ |
| **3. Matched $50\,\Omega$ RF LNA** (`PWB-2-BLC` $1:2$ Balun, `C2=23.1 pF`, `C1=177.2 pF`) | $20.154\text{ MHz}$ ($221\text{ kHz}$) | $20.195\text{ MHz}$ ($351\text{ kHz}$) | **$+41.0\text{ kHz}$ (Negligible)** | **$98.0\%$** | **$-0.09\text{ dB}$ / $-0.23\text{ dB}$** | **$5.03\text{ dB}$ / $5.37\text{ dB}$** |
| **4. Inverting Shunt-Feedback Op-Amp** ($50\,\Omega$ via $R_s=40.6\,\Omega$, $R_F=1.25\,\text{k}\Omega$) | $20.154\text{ MHz}$ ($221\text{ kHz}$) | $20.178\text{ MHz}$ ($416\text{ kHz}$) | **$+24.0\text{ kHz}$ (Minimal)** | **$98.0\%$** | **$-0.01\text{ dB}$ / $-0.06\text{ dB}$** | $7.42\text{ dB}$ / $7.93\text{ dB}$ |
| **5. Active Miller Shunt-Feedback Op-Amp** ("Cold Match", $R_M = 2.36\,\text{k}\Omega$) | $20.154\text{ MHz}$ ($221\text{ kHz}$) | $20.191\text{ MHz}$ ($344\text{ kHz}$) | **$+37.0\text{ kHz}$ (Negligible)** | **$98.1\%$** | **$-0.07\text{ dB}$ / $-0.20\text{ dB}$** | **$5.18\text{ dB}$ / $5.62\text{ dB}$** |

> [!TIP]
> **Design Recommendation for Eliminating TX/RX Detuning:**
> * **Option A (Matched $50\,\Omega$ RF Amplifier via `PWB-2-BLC` $1:2$ Balun):** Using a **Coilcraft `PWB-2-BLC`** ($1:2$ impedance balun: $100\,\Omega$ balanced secondary to $50\,\Omega$ single-ended primary) into a matched $50\,\Omega$ RF LNA (e.g. `GALI-74+`) reduces TX/RX detuning from $+232\text{ kHz}$ to **$+41\text{--}44\text{ kHz}$** ($< 0.12\text{ dB}$ loss at $f_0$), achieves **$\text{NF} = 5.56\text{--}5.76\text{ dB}$** at peak, and eliminates high-speed op-amp shunt-feedback stability issues.
> * **Option C (Active Miller Shunt-Feedback around the Dual Op-Amp `U3`):** Connecting a single **$R_{\text{Miller}} = 2.36\,\text{k}\Omega$** shunt-feedback resistor from an inverted gain node ($A_v = -25\text{ V/V}$) back to `U3-A`'s non-inverting input synthesizes $R_{\text{in}} = \frac{2360\,\Omega}{1+25} = 90.8\,\Omega$ (plus `SW3` $R_{\text{ON}} = 9.2\,\Omega \implies \mathbf{100.0\,\Omega}$ exact match), though with a $500\text{ MHz}$ GBW op-amp (`LTC6269.sub`) the open-loop phase lag across two cascaded stages limits the usable loop gain at $20.17\text{ MHz}$.

---

## 7. Hybrid `GALI-74+` (Stage 1) + Active Band-Pass Op-Amp (`LTC6269` vs. `AD8045`, Stage 2) Receiver

To combine the unconditional $50\,\Omega$ input match and low noise figure of an InGaP HBT MMIC with the low static power and active filtering flexibility of high-speed voltage-feedback op-amps, we evaluated a **hybrid RX chain** in [simulate_gali74_ltc6269_ltspice.py](../simulate_gali74_ltc6269_ltspice.py) using official Analog Devices SPICE macromodels (`ADGS5412.sub`, `LTC6269.sub`, and `AD8045.sub` / ltspice_sim/AD8045.cir):
1. **Stage 1 (`U3`, Mini-Circuits `GALI-74+`, docs/GALI-74+.pdf):**
   * Internally matched to $50\,\Omega$ from $\text{DC}\text{--}1\text{ GHz}$ ($\text{RL}_{\text{in}} = 21\text{ dB}$, $\text{RL}_{\text{out}} = 12.5\text{ dB}$, Gain $= 25.1\text{ dB}$, $\text{NF} = 2.7\text{ dB}$).
   * Preceded by a **Coilcraft `PWB-2-BLC` $1:2$ balun** ($100\,\Omega$ balanced secondary to $50\,\Omega$ single-ended primary, $N_s:N_p = \sqrt{2}:1$), the `ADGS5412` series RX switches (`SW3`, `SW4`, one per leg ahead of the balun) and the `TS5A3166` shunt clamp on the $50\,\Omega$ side (§12.7 item 1).
   * Biased directly from the $+12\text{ V}$ rail via a single standard $1\%$ resistor **$R_{\text{bias}} = 90.9\,\Omega$** (docs/GALI-74+.pdf, Page 3 table for $+12\text{ V}$ supply at $I_d = 80\text{ mA}$, $V_d = 4.8\text{ V}$) and an RF choke $L_{\text{RFC}} = 4.7\,\mu\text{H}$.
2. **Stage 2 Op-Amp Candidates (`LTC6269` vs. `AD8045`):**
   * **Candidate A — `LTC6269` Dual $500\text{ MHz}$ FET-Input Op-Amp (docs/62689f.pdf, `LTC6269.sub`):** $500\text{ MHz}$ GBW, $e_n = 4.17\text{ nV}/\sqrt{\text{Hz}}$, $i_n = 5.5\text{ fA}/\sqrt{\text{Hz}}$, $16.5\text{ mA}$/ch. **Downside:** Maximum supply span is **$5.5\text{ V}$** ($\pm 2.5\text{ V}$ or $+5\text{ V}$ nominal), requiring a separate $5\text{ V}$ (or $\pm 2.5\text{ V}$) LDO regulator distinct from the $+12\text{ V}$ rail used by the `GALI-74+` LNA, `THS3092` TX driver, and `ADGS5412` switch.
   * **Candidate B — `AD8045` $1\text{ GHz}$ Ultralow-Distortion Voltage-Feedback Op-Amp (ltspice_sim/AD8045.cir, `AD8045.sub`):**
     * **Supply Range:** Supports a **$3.3\text{ V}$ to $12.0\text{ V}$ total supply span** ($12.6\text{ V}$ abs. max; $16\text{ mA}$ quiescent current per amplifier).
     * **Speed & Phase Margin:** $1\text{ GHz}$ ($-3\text{ dB}$) unity-gain bandwidth, $447\text{ MHz}$ GBW with higher-order poles pushed out to **$2.5\text{ GHz}$**, and $1350\text{ V}/\mu\text{s}$ slew rate—giving negligible excess phase lag at $20.17\text{ MHz}$.
     * **Lower Noise:** $e_n = \mathbf{3.0\text{ nV}/\sqrt{\text{Hz}}}$ ($2.98\text{ nV}/\sqrt{\text{Hz}}$ in `AD8045.sub` at $20\text{ MHz}$), $i_n = 3.0\text{ pA}/\sqrt{\text{Hz}}$, and $C_{\text{in,CM}} = 0.7\text{ pF}$.
     * **Eliminating Separate Op-Amp LDOs via Single-Supply $+12\text{ V}$ Operation:** Because the **Active Multiple-Feedback (MFB) Band-Pass Biquad** blocks DC into the op-amp's inverting input via `C1` and `C2` while providing $100\%$ DC unity feedback via `R3`, both `AD8045` stages (`U4A`, `U4B`) can be powered **directly between the existing $+12\text{ V}$ LDO rail (`+VS = +12 V`) and `GND` (`-VS = 0 V`)**! A single passive resistive divider (`R_DIV1 = R_DIV2 = 10 kOhm`, bypassed by `C_VREF = 100 nF` to `GND`) biases the non-inverting inputs (`+IN`) and shunt resistors (`R2_A`, `R2_B`) at mid-supply ($V_{\text{ref}} = +6.0\text{ V}$), so the **`GALI-74+` LNA and both `AD8045` op-amp stages share the exact same $+12\text{ V}$ rail with zero extra LDOs**. *(Note: Because the `AD8045`'s maximum supply span across `+VS` and `-VS` is $12\text{ V}$, `-VS` connects to `GND` [$0\text{ V}$] rather than $-12\text{ V}$, which would place $24\text{ V}$ across the part.)*

### 7.1 Active Band-Pass Topologies Using `LTC6269` ($\pm 2.5\text{ V}$) and `AD8045` ($+12\text{ V}$ Single Supply)

We simulated three active op-amp band-pass implementations centered at $f_0 = 20.170\text{ MHz}$ using standard E12/E24 component values:

```
  TOPOLOGY 1 (Case 3): LTC6269 Active High-Pass (U4-A) + Active MFB Low-Pass (U4-B) Cascade (+/-2.5 V)
  ====================================================================================================
  GALI-74+ Out ---> C1_HP (150 pF) --+---> (+) U4-A (Non-Inv Active HPF, G_A = +6.7 V/V)
                                     |     (-) ---+--- RF_A (470 Ohm || 1.0 pF) ---+---> out_a
                         R1_HP (150) |            |                                |
                                    GND         RG_A (82 Ohm) + CG_A (180 pF) -> GND
                                                                                   |
                    +--------------------------------------------------------------+
                    |                               CF_B (15 pF) || RF_B (390 Ohm)
                    |                               +------------/\/\/------------+
                    v                               |                             |
                  R1_LP (62 Ohm) --+-- R2_LP (62) --+---> (-) U4-B (Active MFB LPF, G_B = -6.3 V/V) ---> out_b ---> PWB1040L (1:2)
                                   |                      (+) GND
                        C1_LP (120 pF)
                                  GND

  TOPOLOGY 2 (Case 4): LTC6269 2-Stage Active MFB Biquad Band-Pass (U4-A + U4-B on +/-2.5 V)
  ==========================================================================================
                                      C2_A (39 pF)                  R3_A (560 Ohm)
                               +----------||----------+      +----------/\/\/----------+
                               |                      |      |                         |
  GALI-74+ Out -> R1_A (62) ---+--- C1_A (39 pF) -----+------|--> (-) U4-A (MFB Biquad 1) ---> out_a ---> [Identical U4-B MFB Biquad 2] ---> PWB1040L (1:2)
                               |                             |    (+) GND
                          R2_A (220 Ohm)                     +-------------------------+
                              GND

  TOPOLOGY 3 (Case 5, RECOMMENDED): AD8045 2-Stage Active MFB Biquad on Shared +12 V Single Supply
  ================================================================================================
  +12V LDO Rail (Shared w/ GALI-74+) ---> [ R_DIV1 (10k) ] --+-- V_REF (+6.0 V) --+-- [ R_DIV2 (10k) || C_VREF (100 nF) ] ---> GND
                                                             |
                                       C2_A (39 pF)          |        R3_A (620 Ohm)
                                +----------||----------+     | +----------/\/\/----------+
                                |                      |     | |                         |
  GALI-74+ Out -> 1nF -> R1_A --+--- C1_A (39 pF) -----+-----|-|--> (-) U4A (AD8045 #1) -+-> out_a -> [Identical U4B (AD8045 #2)] -> 470pF -> PWB1040L (1:2)
                 (56)           |                            +----> (+) [+VS=+12V, -VS=GND]
                           R2_A (240 Ohm)
                                |
                          V_REF (+6.0 V)
```

1. **Topology 1 (`case3_gali74_ltc6269_hpf_lpf` — Cascade of Active High-Pass on `U4-A` + Active MFB Low-Pass on `U4-B`):**
   * **`U4-A` (2-Pole Active High-Pass Stage, $f_{c,\text{HP}} \approx 11\text{ MHz}$, $G_A = +6.7\text{ V/V}$):** Combines an input high-pass pole ($C_{1,\text{HP}} = 150\text{ pF}$, $R_{1,\text{HP}} = 150\,\Omega$) with an active feedback high-pass pole ($C_{G,A} = 180\text{ pF}$ in series with $R_{G,A} = 82\,\Omega$ and $R_{F,A} = 470\,\Omega \parallel 1.0\text{ pF}$).
   * **`U4-B` (2nd-Order Multiple-Feedback [MFB] Active Low-Pass Stage, $f_{c,\text{LP}} \approx 24\text{ MHz}$, $G_B = -6.3\text{ V/V}$):** Uses $R_{1,\text{LP}} = R_{2,\text{LP}} = 62\,\Omega$, $R_{F,B} = 390\,\Omega$, grounded $C_{1,\text{LP}} = 120\text{ pF}$, and feedback $C_{F,B} = 15\text{ pF}$ with `+IN` grounded (eliminating Sallen-Key stopband feedthrough).
2. **Topology 2 (`case4_gali74_ltc6269_biquad` — 2-Stage `LTC6269` Active MFB Band-Pass Biquad on $\pm 2.5\text{ V}$):**
   * Uses $R_1 = 62\,\Omega$, $R_2 = 220\,\Omega$, $C_1 = C_2 = 39\text{ pF}$, and $R_3 = 560\,\Omega$ on each channel of `LTC6269`. Due to `LTC6269`'s $500\text{ MHz}$ GBW and high-frequency phase lag, the closed-loop pole frequency shifts from $26.8\text{ MHz}$ to **$20.89\text{ MHz}$** with slight $Q$-enhancement ($-3\text{ dB}$ passband: $17.99\text{--}23.99\text{ MHz}$, $\text{BW} = 6.0\text{ MHz}$).
3. **Topology 3 (`case5_gali74_ad8045_biquad` — 2-Stage `AD8045` Active MFB Band-Pass Biquad on Shared $+12\text{ V}$ Single Supply):**
   * Uses $R_1 = 56\,\Omega$, $R_2 = 240\,\Omega$, $C_1 = C_2 = 39\text{ pF}$, and $R_3 = 620\,\Omega$ on each `AD8045`:
     $$f_{\text{ideal}} = \frac{1}{2\pi C}\sqrt{\frac{R_1 + R_2}{R_1 R_2 R_3}} = 26.2\text{ MHz}, \qquad Q_{\text{stage}} = \frac{1}{2}\sqrt{\frac{R_3}{R_1 \parallel R_2}} = 1.85, \qquad |A_0| = \frac{R_3}{2 R_1} = 5.54\text{ V/V}$$
   * Because the `AD8045` has its secondary poles at $2.5\text{ GHz}$ ($1\text{ GHz}$ $-3\text{ dB}$ bandwidth), it exhibits negligible excess phase lag at $20.17\text{ MHz}$. In LTspice, the 2-stage `AD8045.sub` MFB biquad peaks at **$20.18\text{ MHz}$** (within $10\text{ kHz}$ of $f_0 = 20.170\text{ MHz}$!) with a symmetric $-3\text{ dB}$ passband of **$16.60\text{--}24.27\text{ MHz}$** ($\text{BW} = 7.67\text{ MHz}$).

### 7.2 LTspice Comparison Table (`ADGS5412.sub` + `GALI-74+` + `LTC6269.sub` vs. `AD8045.sub`)

The complete LTspice simulation results ([ltspice_gali74_ltc6269_bandpass.json](../results/ltspice_gali74_ltc6269_bandpass.json) and [ltspice_gali74_ltc6269_bandpass.png](../results/ltspice_gali74_ltc6269_bandpass.png)) are summarized below:

| Receiver Architecture (`ADGS5412.sub` + Manufacturer Op-Amp Model) | Op-Amp Supply Rail | TX-to-RX Detuning $\Delta f_{\text{RX}-\text{TX}}$ | Active RX Gain @ $f_0$ | Amplifier Peak & $-3\text{ dB}$ Passband ($f_{\text{low}}\text{--}f_{\text{high}}$) | Out-of-Band Rejection (@ $1\text{ MHz}$ / @ $100\text{ MHz}$) | LTspice `.noise` $\text{NF}$ (@ $f_{\text{RX,pk}}$ / @ $f_0$) | Total Integrated ADC Noise ($0.1\text{--}200\text{ MHz}$) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. `LTC6269.sub` Only (Unmatched High-$Z$)** | $\pm 2.5\text{ V}$ (Extra LDO) | **$+234.0\text{ kHz}$** | $49.9\text{ dB}$ ($313\text{ V/V}$) | $0.29\text{ MHz}$ ($0.21\text{--}1.14\text{ MHz}$) | $+5.7\text{ dB}$ / $-27.0\text{ dB}$ | $7.93\text{ dB}$ / **$10.95\text{ dB}$** | $11.77\text{ mV}_{\text{rms}}$ |
| **2. `GALI-74+` + Wideband `LTC6269.sub`** | $\pm 2.5\text{ V}$ (Extra LDO) | **$+41.0\text{ kHz}$** | $60.4\text{ dB}$ ($1052\text{ V/V}$) | $35.08\text{ MHz}$ ($1.22\text{--}67.61\text{ MHz}$) | $-3.9\text{ dB}$ / $-11.2\text{ dB}$ | $5.60\text{ dB}$ / $6.01\text{ dB}$ | $7.23\text{ mV}_{\text{rms}}$ |
| **3. `GALI-74+` + `LTC6269.sub` Active HPF + LPF Cascade** | $\pm 2.5\text{ V}$ (Extra LDO) | **$+43.0\text{ kHz}$** | $55.8\text{ dB}$ ($618\text{ V/V}$) | $17.78\text{ MHz}$ ($8.91\text{--}33.11\text{ MHz}$) | $-51.6\text{ dB}$ / $-33.2\text{ dB}$ | $5.56\text{ dB}$ / $6.01\text{ dB}$ | $2.24\text{ mV}_{\text{rms}}$ ($3.2\times$ lower) |
| **4. `GALI-74+` + `LTC6269.sub` 2-Stage Active MFB Biquad** | $\pm 2.5\text{ V}$ (Extra LDO) | **$+44.0\text{ kHz}$** | $58.8\text{ dB}$ ($872\text{ V/V}$) | $20.89\text{ MHz}$ ($17.99\text{--}23.99\text{ MHz}$) | $-88.2\text{ dB}$ / $-39.6\text{ dB}$ | $5.76\text{ dB}$ / $6.21\text{ dB}$ | $1.70\text{ mV}_{\text{rms}}$ ($4.3\times$ lower) |
| **5. `GALI-74+` + `AD8045.sub` 2-Stage Active MFB Biquad** | **$+12\text{ V}$ Single (Shared!)** | **$+43.0\text{ kHz}$** | **$57.7\text{ dB}$ ($765\text{ V/V}$)** | **$20.18\text{ MHz}$ ($16.60\text{--}24.27\text{ MHz}$)** | **$-85.0\text{ dB}$ / $-35.8\text{ dB}$** | **$5.52\text{ dB}$ / $5.97\text{ dB}$** | **$1.55\text{ mV}_{\text{rms}}$ ($4.7\times$ lower)** |

> [!IMPORTANT]
> **Why `Case 5` (`GALI-74+` + `AD8045.sub` 2-Stage MFB Biquad on Shared $+12\text{ V}$ Supply) is the Optimal Design:**
> 1. **Zero Extra LDOs Required:** Because the `AD8045` tolerates a full $12\text{ V}$ supply span (`+VS = +12 V`, `-VS = GND`) and the MFB biquad is AC-coupled at both input (`C1`, `C2`) and output (`C_T2`), both `AD8045` stages operate directly off the **same $+12\text{ V}$ LDO rail** that powers the `GALI-74+` LNA, `THS3092` TX amplifier, and `ADGS5412` switch—eliminating the $5\text{ V}$ / $\pm 2.5\text{ V}$ LDOs required by the `LTC6269`.
> 2. **Exact Centering at $20.18\text{ MHz}$ Without $Q$-Peaking:** Thanks to the `AD8045`'s $1\text{ GHz}$ bandwidth and $2.5\text{ GHz}$ secondary poles, the 2-stage MFB biquad peaks at **$20.18\text{ MHz}$** with a clean, flat $-3\text{ dB}$ passband of **$16.60\text{--}24.27\text{ MHz}$** ($\text{BW} = 7.67\text{ MHz}$), providing **$57.7\text{ dB}$ ($765\text{ V/V}$)** active RX gain ($3,932\text{ V/V}$ total from coil EMF to AD3 ADC).
> 3. **Lowest Noise Figure ($5.52\text{ dB}$) and Lowest Integrated Broadband Noise ($1.55\text{ mV}_{\text{rms}}$):** Because `AD8045.sub` has lower input voltage noise ($3.0\text{ nV}/\sqrt{\text{Hz}}$ vs. $4.17\text{ nV}/\sqrt{\text{Hz}}$ for `LTC6269.sub`), the system Noise Figure improves by $0.24\text{ dB}$ to **$5.52\text{ dB}$** at peak (**$5.97\text{ dB}$** at $f_0$), and total integrated broadband noise ($0.1\text{--}200\text{ MHz}$) drops to **$1.55\text{ mV}_{\text{rms}}$** ($4.7\times$ lower than the wideband unfiltered chain).


### 7.3 Retune for the Revision-3 Magnet ($f_0 = 18.29$ MHz)

The rev-3 magnet holder ([Halbach doc section 5](Halbach_Magnet_and_Coil_Analysis.md)) puts $B_0$ at 429.6 mT: $f_0 = 18.29$ MHz, and **17.71–18.85 MHz** across the bar-size tolerance.  [simulate_bandpass_retune.py](../simulate_bandpass_retune.py) runs the Case 5 receiver from a 50 $\Omega$ source at the `GALI-74+` input to the AD3 input in LTspice (`AD8045.sub`), on the AFE board's **+10 V `LT3042` rail** with a 5 V mid-rail reference ([bandpass_retune.png](../results/bandpass_retune.png), [bandpass_retune.json](../results/bandpass_retune.json)).  Its 39 pF run reproduces section 7.2 (peak 20.18 MHz, $-3$ dB band 16.60–24.27 MHz), so the netlist is the one simulated before.

Scaling both capacitors of each stage by $20.18 / 18.29$ gives 43 pF, an E24 value; the resistors (and so the gain and $Q$) are unchanged:

| Per stage: $R_1 = 56$, $R_2 = 240$, $R_3 = 620\,\Omega$ | Peak | Gain (50 $\Omega$ source to AD3) | $-3$ dB band | Gain at 18.29 MHz | Variation over 17.71–18.85 MHz | Rejection at 1 / 100 MHz |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| $C_1 = C_2 = 39$ pF (rev 2, for 20.17 MHz) | 20.18 MHz | 51.7 dB | 16.60–24.27 MHz | 50.90 dB | 1.01 dB | -80 / -36 dB |
| **$C_1 = C_2 = 43$ pF (rev 3)** | 18.51 MHz | 51.6 dB | 15.14–22.26 MHz | 51.58 dB | 0.16 dB | -78 / -37 dB |
| $C_1 = C_2 = 47$ pF | 17.08 MHz | 51.5 dB | 13.96–20.54 MHz | 51.00 dB | 0.80 dB | -77 / -38 dB |

**43 pF C0G in both stages**: the whole magnet tolerance band sits within 0.16 dB of the peak, the 18.29 MHz gain is 0.01 dB below it, and the out-of-band rejection is unchanged.  *(Superseded for band-pass sampling, 2026-10-20: 33 pF and R3 = 1.00 k behind a two-resonator LC band-pass, §12.7 item 11.)*

**The schematic now is Case 5.**  The rev-2 schematic carried other values (25.5 $\Omega$, 1.69 $\Omega$, 47 pF, 336 $\Omega$ per stage, which no design script produced: by the MFB formula they put the pole near 147 MHz), and it tied both AD8045 `+IN` pins and the $R_2$ shunts to ground on a single +10 V supply, where the outputs would sit at the negative rail.  Rev 3 adds what Case 5 has: `R_VREF1`/`R_VREF2` (10 k / 10 k from +10 V) and `C_VREF` (100 nF) make the 5 V reference `BPF_VREF` for `+IN` and both $R_2$; and `C_RX_T2` (470 pF) AC-couples the second stage into `T_RX_ISO`, so the 5 V bias drives no DC into the transformer winding.


### 7.4 Probe Tank and Match Retuned for $f_0 = 18.29$ MHz

`design_balanced_100ohm_match` (section 2, `model_balanced_isolated_frontend.py`, switch-compensated, coil $Q$ scaled as $\sqrt{f}$) at the rev-3 magnet's frequencies:

| $f_0$ | $C_1$ needed | $C_{2a} = C_{2b}$ needed |
| :---: | :---: | :---: |
| 20.17 MHz (rev 2) | 170.0 pF | 40.6 pF |
| 17.71 MHz (6.60 mm bars) | 223.0 pF | 48.0 pF |
| **18.29 MHz (nominal bars)** | **208.4 pF** | **46.1 pF** |
| 18.85 MHz (6.10 mm bars) | 195.7 pF | 44.3 pF |

The rev-2 tank (150 pF fixed + 5–30 pF trimmer, 155–180 pF) cannot reach any of them.  **Rev 3: $C_1$ = 180 pF fixed + the 5–30 pF trimmer (185–210 pF), $C_{2a} = C_{2b}$ = 47 pF** (all C0G, non-magnetic).  With $C_2$ fixed at 47 pF, the $C_1$ that matches at each frequency and the match it gives:

| $f_0$ | $C_1$ for the best match | Trimmer setting | $\lvert S_{11} \rvert$ at 100 $\Omega$ |
| :---: | :---: | :---: | :---: |
| 18.85 MHz | 194.6 pF | 14.6 pF | $-26.6$ dB |
| **18.29 MHz** | **208.0 pF** | **28.0 pF** | **$-35.8$ dB** |
| 17.71 MHz | 223.4 pF | 43.4 pF (beyond the trimmer) | $-35.1$ dB if reached |

> [!NOTE]
> At the nominal 18.29 MHz the trimmer sits at 28 of its 30 pF: 2 pF of margin, less than the $\pm 9$ pF a $\pm 5$ % 180 pF part can be off (board stray capacitance across the coil adds to $C_1$ and helps).  A magnet from 6.60 mm bars (17.71 MHz) needs 223 pF and is out of reach.  If the assembled magnet's $f_0$ (measure it first) needs more, add a C0G capacitor in parallel with $C_1$ (a 22 pF part moves the range to 207–232 pF); a centred alternative is a 190 pF $C_1$ (e.g. 150 + 39 pF), which puts the nominal setting at 18 pF.

---

## 8. Physical Partitioning & VNA Verification: Two-Board Split vs. Single-Board with `ADC-10-1R+`

To allow students to verify and tune the probe impedance match at $f_0 = 20.170\text{ MHz}$ using a Vector Network Analyzer (VNA) before running pulsed NMR experiments, we compare two physical partitioning architectures:

* **Option A (Two-Board Split — Recommended):**
  1. **Board 1: Probe & Duplexer Paddle Board** — A single T-shaped PCB whose narrow **$9.0\text{ mm}$-wide paddle tip** slides directly inside the $11.0\text{ mm}$ Halbach magnet bore (carrying the `2929SQ-331` coil and balanced tuning/matching network $C_1, C_{2a}, C_{2b}$), while the wider base immediately outside the bore houses the **`ADGS5412` quad SPST duplexer** (docs/ADGS5412.pdf) and **`PWB-2-BLC` $1:2$ impedance-ratio ($50\,\Omega : 100\,\Omega$) RX balun** (docs/pwb.pdf). It exposes a standard **$50\,\Omega$ single-ended `RX_OUT` SMA connector**, differential `TX+`/`TX-` SMA connectors, and a header for $\pm 12\text{ V}$ power and RX/TX switch control.
  2. **Board 2: Galvanically Isolated Transceiver Board** — Houses the `THS3092` BTL TX power amplifier (docs/ths3091.pdf), the `GALI-74+` $50\,\Omega$ MMIC LNA (docs/GALI-74+.pdf), the 2-stage `AD8045` active MFB biquad band-pass filter (docs/AD8045.pdf), the RF/digital galvanic isolators (`PWB1010L`, `PWB1040L`, `ADuM121N0`), and the $\pm 12\text{ V}$ low-noise LDOs (`LT3045`/`LT3094`).
* **Option B (Single Integrated Transceiver + Duplexer Board with `ADC-10-1R+` Directional Coupler):**
  Places a **Mini-Circuits `ADC-10-1R+`** ($5\text{--}900\text{ MHz}$, $50\,\Omega$, $10.5\text{ dB}$ directional coupler, docs/ADC-10-1R+.pdf) inline between the `PWB-2-BLC` balun output and the `GALI-74+` LNA input to provide an external test port (`COUPLED`, Pin 3).

```
OPTION A: Two-Board Split (Board 1: Probe + Duplexer Paddle  |  Board 2: Transceiver)
======================================================================================

  [ BOARD 1: PROBE + DUPLEXER PADDLE PCB ]                 [ BOARD 2: TRANSCEIVER PCB ]
  |<-- 9mm Bore Tip -->|<--- Base Outside Magnet --->|     |                          |
  |                    |                             |     |                          |
  |                C2a |---- SW1 (TX) <======================= TX+ (50 Ohm Coax) ---- | <-- THS3092 (U1-A)
  |  +-------+         |      |                      |     |                          |
  |  |2929SQ |     C1  |  PWB-2-BLC (100:50)         |     |   GALI-74+     2x AD8045 |
  |  |  331  |     ||  |    (1:2 Z) -- SW3 (RX) --[RX_OUT]=*=> [RX_IN] ---> MFB Biquad| --> PWB1040L --> AD3
  |  +-------+         |      |           |          |     |   (50 Ohm)     (+12V)    |
  |                C2b |---- SW2 (TX)    SW4 (Shunt) |     |                          |
  |                    |      ^                      |     |                          |
  |                    |      +============================== TX- (50 Ohm Coax) ---- | <-- THS3092 (U1-B)
                              * For VNA testing: Disconnect 50 Ohm jumper at [RX_OUT]
                                and connect VNA Port 1 directly to [RX_OUT] (SW3=ON)!
```

### 8.1 Quantitative & Architectural Comparison (`Option A` vs. `Option B`)

From the Mini-Circuits `ADC-10-1R+` datasheet (docs/ADC-10-1R+.pdf, Page 1 Electrical Specifications at $5\text{--}25\text{ MHz}$), the coupler has a nominal coupling of **$10.47\text{ dB} \pm 0.5\text{ dB}$**, a mainline insertion loss (`In–Out`, Pin 1 to Pin 6) of **$0.73\text{ dB}$ typical ($1.2\text{ dB}$ max)**, directivity of **$22\text{ dB}$ typical ($16\text{ dB}$ min)**, and an **internally terminated $50\,\Omega$ isolation port (`Pin 4: ISOLATE (DO NOT USE)`)**:

| Engineering Metric | **Option A: Two-Board Split (Board 1: Probe + Duplexer; Board 2: Transceiver)** | **Option B: Single Board with `ADC-10-1R+` Before `GALI-74+` LNA** |
| :--- | :--- | :--- |
| **Mainline RX Insertion Loss Before LNA** | **$0.00\text{ dB}$** (short $50\,\Omega$ SMA jumper between `RX_OUT` and `RX_IN` has $< 0.02\text{ dB}$ loss at $20\text{ MHz}$) | **$0.73\text{ dB}$ typical ($1.20\text{ dB}$ max)** ($10.47\text{ dB}$ coupled tap steals $9.0\%$ of NMR signal power + $0.32\text{ dB}$ core loss) |
| **System Noise Figure ($\text{NF}$) at $20.18\text{ MHz}$** | **$5.52\text{ dB}$** (uncompromised `Case 5` performance) | **$6.25\text{ dB}$ typical ($6.72\text{ dB}$ max)** (every $0.1\text{ dB}$ of passive loss before the LNA adds $+0.1\text{ dB}$ directly to $\text{NF}$) |
| **VNA Probe Matching Measurement ($S_{11}$ & Smith Chart)** | **Direct $1:1$ measurement at `RX_OUT` ($0\text{ dB}$ coupling loss):** VNA measures the exact $50\,\Omega$ impedance seen by the LNA, **including** the `PWB-2-BLC` balun and `ADGS5412` switch $R_{\text{ON}} / C_{\text{ON}}$ | **Cannot measure direct $S_{11}$ cleanly from `COUPLED` port:** Pin 4 (`ISOLATE`) is internally terminated inside the package, so injecting into Pin 3 (`COUPLED`) experiences **$-20.94\text{ dB}$ round-trip attenuation** and measures reflection off the LNA or requires reversing the coupler |
| **Coaxial Cable Parasitic Detuning** | **Eliminated:** The `ADGS5412` duplexer sits on the base of Board 1 just millimeters outside the magnet bore ($< 25\text{ mm}$ PCB trace from $C_{2a}/C_{2b}$). The inter-board cable carries an **already-matched $50\,\Omega$ signal** (`RX_OUT` $\to$ `RX_IN`), so cable length does not detune the tank! | If the probe paddle is connected to a single transceiver/duplexer board via two $50\,\Omega$ coaxial cables, the cable capacitance sits between $C_{2a}/C_{2b}$ and the duplexer switch `SW1`/`SW2` |
| **Differential TX Mode Verification** | Verified in two ways: (1) RX-mode $50\,\Omega$ match at `RX_OUT` guarantees TX-mode $100\,\Omega$ match within $+43\text{ kHz}$ ($98.0\%$ TX power delivery at $f_0$), or (2) a $2\text{-port}$ VNA (or external $180^\circ$ balun) can connect directly to `TX+`/`TX-` with `SW1/SW2 = ON` | As noted, a single-ended `ADC-10-1R+` cannot be placed in the $100\,\Omega$ differential BTL transmit path (`TX+`/`TX-`) without adding a high-power TX balun or two separate couplers |
| **DC Short & EMI Exposure Risks** | Standard AC-coupled $50\,\Omega$ `RX_IN` into `GALI-74+`; no open test ports during NMR acquisition | All ports of `ADC-10-1R+` are **DC-shorted to ground** (docs/ADC-10-1R+.pdf, Note p. 1), and the `COUPLED` port must be capped with a $50\,\Omega$ termination during NMR runs to prevent EMI ingress |
| **Educational & Lab Workflow Value** | **Ideal modular pedagogy:** Lab 1: Students tune Board 1 inside the magnet on a VNA (`RX_OUT` $\to$ VNA Port 1) to hit $|S_{11}| < -25\text{ dB}$ at $20.170\text{ MHz}$. Lab 2: Students test Board 2 (`TX_IN` $\to$ `TX+`/`TX-` and `RX_IN` $\to$ `RX_OUT`) as a standalone $50\,\Omega$ RF transceiver. Lab 3: Connect Boards 1 & 2 to acquire $^1\text{H}$ FIDs and spin echoes! | Monolithic board hides the $50\,\Omega$ interface between the duplexer/balun and LNA; students cannot isolate probe-tuning errors from amplifier issues |

### 8.2 Summary of the Recommended Two-Board Interface (`Board 1` $\leftrightarrow$ `Board 2`)

By placing the **`ADGS5412` duplexer and `PWB-2-BLC` RX balun on the wider base of Board 1 (Probe + Duplexer Paddle)** right outside the $11.0\text{ mm}$ magnet bore, the physical boundary between Board 1 and Board 2 becomes a clean, impedance-matched **$50\,\Omega$ interface**:

1. **`RX_OUT` (Board 1) $\to$ `RX_IN` (Board 2):** Single $50\,\Omega$ SMA coaxial jumper cable.
   * **During VNA Probe Tuning:** Students set Board 1 to RX mode (`SW3 = ON`, `SW1/SW2/SW4 = OFF`, which the software must write first: the `ADGS5412` powers up with every switch open, `SW_DATA` = 0x00, datasheet Table 11) and connect a VNA directly to `RX_OUT`. Because the `PWB-2-BLC` balun and `ADGS5412` switch are included inside the measurement loop on Board 1, students tune $C_1$ and $C_{2a}/C_{2b}$ until `RX_OUT` reads exactly **$50.0 + j0\,\Omega$ at $20.170\text{ MHz}$**—automatically compensating for the `ADGS5412` switch parasitic capacitances ($C_{\text{OFF}}, C_{\text{ON}}$) and $R_{\text{ON}} = 9.2\,\Omega$!
   * **During NMR Acquisition:** Connecting `RX_OUT` (Board 1) to `RX_IN` (Board 2, `GALI-74+` $50\,\Omega$ input with $21\text{ dB}$ return loss) via any short $50\,\Omega$ SMA cable causes **zero resonance shift** and **$0.00\text{ dB}$ noise figure penalty**.
2. **`TX_OUT+` / `TX_OUT-` (Board 2) $\to$ `TX_IN+` / `TX_IN-` (Board 1):** Two equal-length $50\,\Omega$ SMA coaxial jumper cables ($100\,\Omega$ balanced differential line) carrying the $5.78\text{ W}$ ($34.0\text{ V}_{\text{pp}}$ differential) RF burst from the `THS3092` BTL driver directly into `SW1` and `SW2` on Board 1.
3. **Power & Control Header (`4-pin` cable from Board 2 to Board 1):** Carries filtered `$+12\text{ V}$`, `$-12\text{ V}$`, `GND`, and the isolated CMOS `TX_EN` / `RX_EN` control signals from the `ADuM121N0` isolator on Board 2 to the `ADGS5412` on Board 1.

### 8.3 Stray $B_0$ Field Profile & Minimum Stand-Off Distance for the `PWB-2-BLC` Ferrite RX Balun on Board 1

Because the Coilcraft `PWB-2-BLC` $1:2$ impedance-ratio RX balun (docs/pwb.pdf) uses a high-permeability ferrite core ($3.9\text{ mm} \times 4.45\text{ mm} \times 3.0\text{ mm}$), placing it too close to the Halbach magnet poses two risks:
1. **Ferrite Core Saturation:** High-permeability RF ferrite cores begin losing reversible permeability ($\mu_i$) and primary inductance ($L_p = 75\,\mu\text{H}$) when exposed to static magnetic fields above **$B_{\text{ext}} \approx 3\text{--}5\text{ mT}$ ($30\text{--}50\text{ G}$)** (due to internal flux concentration of $3\text{--}5\times$ inside the core cross-section), and saturate completely around $150\text{--}250\text{ mT}$.
2. **Sample $B_0$ Inhomogeneity (Magnetic Back-Action):** A magnetized ferrite core of volume $V_{\text{core}} \approx 18\text{ mm}^3$ placed at axial distance $z$ from the sample center $(0,0,0)$ acquires an induced magnetic dipole moment $m_{\text{ind}} \approx 3 V_{\text{core}} B_{\text{ext}}(z) / \mu_0$ that perturbs the sample $B_0$ field by $\Delta B_0 / B_0 \approx \frac{3 V_{\text{core}}}{2\pi z^3} \frac{B_{\text{ext}}(z)}{B_0(0)}$.

Fortunately, because our 4-element `BX044-N52` Halbach dipole array ($D_{\text{bore}} = 11.0\text{ mm}$, bar height $L = 25.4\text{ mm}$, exit face at $z_{\text{exit}} = \pm 12.7\text{ mm}$) has **zero net dipole moment** ($\sum_{k=1}^4 \mathbf{m}_k = \mathbf{0}$), its exterior stray magnetic field cancels at dipole order and falls off rapidly ($\propto z^{-5}$) outside the bore exit. Using the exact 3D surface-current model in [model_halbach_bore.py](../model_halbach_bore.py), we compute the maximum stray field $|\mathbf{B}_0(x,y,z)|$ across a $30\text{ mm} \times 30\text{ mm}$ PCB plane (`|x|, |y| <= 15 mm`) and the resulting ferrite dipole back-action at the sample center:

| Axial Coordinate $z$ from Sample Center | Distance Outside Magnet Exit Face ($\Delta z_{\text{exit}} = z - 12.7\text{ mm}$) | On-Axis Stray Field $|\mathbf{B}_0(0,0,z)|$ | Max Field Across $30\text{ mm}$ PCB Plane ($\max_{|x|,|y|\le 15\text{ mm}} |\mathbf{B}_0|$) | Induced Ferrite Back-Action at Sample ($\Delta B_0 / B_0$) | Engineering Assessment for `PWB-2-BLC` Placement |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **$0.0\text{ mm}$** | $-12.7\text{ mm}$ (Sample Center) | $473.73\text{ mT}$ ($4,737\text{ G}$) | $473.73\text{ mT}$ | — | NMR sample & `2929SQ-331` air-core coil location |
| **$12.7\text{ mm}$** | **$0.0\text{ mm}$ (Magnet Exit Face)** | $245.60\text{ mT}$ ($2,456\text{ G}$) | $1,364.9\text{ mT}$ ($13,649\text{ G}$) | $2,175\text{ ppm}$ | **Severe saturation** — only non-magnetic C0G capacitors ($C_1, C_{2a}, C_{2b}$) allowed here |
| **$20.0\text{ mm}$** | **$7.3\text{ mm}$** | $36.55\text{ mT}$ ($365.5\text{ G}$) | $36.56\text{ mT}$ ($365.6\text{ G}$) | $82.9\text{ ppm}$ | **Unsafe** — partial ferrite saturation & $83\text{ ppm}$ field shift |
| **$25.0\text{ mm}$** | **$12.3\text{ mm}$** | $10.44\text{ mT}$ ($104.4\text{ G}$) | $10.44\text{ mT}$ ($104.4\text{ G}$) | $12.1\text{ ppm}$ | **Marginal** — safe for CMOS `ADGS5412` switch, too close for ferrite |
| **$30.0\text{ mm}$** | **$17.3\text{ mm}$** | $3.67\text{ mT}$ ($36.7\text{ G}$) | $3.67\text{ mT}$ ($36.7\text{ G}$) | $2.47\text{ ppm}$ | Transition zone ($< 40\text{ G}$) |
| **$40.0\text{ mm}$** | **$27.3\text{ mm}$** | **$0.73\text{ mT}$ ($7.26\text{ G}$)** | **$0.73\text{ mT}$ ($7.26\text{ G}$)** | **$0.21\text{ ppm}$** | **Safe threshold** ($< 1\text{ mT}$, $< 0.25\text{ ppm}$ perturbation) |
| **$45.0\text{ mm}$** | **$32.3\text{ mm}$** | **$0.38\text{ mT}$ ($3.80\text{ G}$)** | **$0.38\text{ mT}$ ($3.80\text{ G}$)** | **$0.08\text{ ppm}$** | **Recommended minimum for `PWB-2-BLC`** ($< 4\text{ G}$) |
| **$50.0\text{ mm}$** | **$37.3\text{ mm}$** | **$0.22\text{ mT}$ ($2.15\text{ G}$)** | **$0.22\text{ mT}$ ($2.15\text{ G}$)** | **$0.03\text{ ppm}$** | **Ideal `PWB-2-BLC` & SMA connector zone** ($\sim 4\times$ Earth's field) |
| **$60.0\text{ mm}$** | **$47.3\text{ mm}$** | **$0.08\text{ mT}$ ($0.81\text{ G}$)** | **$0.08\text{ mT}$ ($0.81\text{ G}$)** | **$0.007\text{ ppm}$** | **Ambient geomagnetic background** ($\approx 0.5\text{ G}$) |

> [!TIP]
> **Board 1 Layout Rule (`Probe + Duplexer Paddle PCB`):**
> * **Total Narrow Paddle Neck Length $= 45\text{--}50\text{ mm}$ from the Coil Center ($32\text{--}37\text{ mm}$ outside the magnet face):**
>   * **$z = 0\text{ mm}$ (Inside Bore):** Coilcraft `2929SQ-331` air-core inductor.
>   * **$z = 8\text{--}18\text{ mm}$ (Near Bore Exit):** Non-magnetic NP0/C0G tuning and matching capacitors ($C_1, C_{2a}, C_{2b}$).
>   * **$z = 25\text{--}35\text{ mm}$ ($12\text{--}22\text{ mm}$ outside bore):** `ADGS5412` silicon CMOS duplexer switch IC (completely non-magnetic, connected to $C_{2a}/C_{2b}$ by only $15\text{ mm}$ of $100\,\Omega$ differential trace).
>   * **$z = 45\text{--}55\text{ mm}$ ($32\text{--}42\text{ mm}$ outside bore):** `PWB-2-BLC` ferrite balun and SMA connectors (`RX_OUT`, `TX+`, `TX-`), where the Halbach stray field has already decayed to **$0.22\text{--}0.38\text{ mT}$ ($2.2\text{--}3.8\text{ G}$)**—more than **$100\times$ below ferrite saturation** and producing **$< 0.08\text{ ppm}$** field perturbation at the sample!
> * **Optional $100\%$ Non-Magnetic Alternative (Air-Core LC Lattice Balun):** If an completely ferrite-free Board 1 is desired at a shorter stand-off distance, the `PWB-2-BLC` at $f_0 = 20.170\text{ MHz}$ can be replaced by a 4-element narrowband **LC Bridge/Lattice Balun** ($Z_{\text{char}} = \sqrt{100\,\Omega \times 50\,\Omega} = 70.71\,\Omega$, using two non-magnetic air-core inductors $L_{\text{bal}} = \frac{70.71\,\Omega}{2\pi f_0} = 558\text{ nH}$ [e.g., Coilcraft `2929SQ-501` or `1515SQ-82N` series] and two C0G capacitors $C_{\text{bal}} = \frac{1}{2\pi f_0 \cdot 70.71\,\Omega} = 111.6\text{ pF}$). However, with a $35\text{ mm}$ neck stand-off ($z \approx 48\text{ mm}$), the broadband `PWB-2-BLC` sees only $\sim 2.5\text{ G}$ and works without any magnetic effect.

---

## 9. Water-Sample Single-Scan CPMG SNR After Matched Filtering vs. $T_{90}$ Pulse Length: Enclosed (Halbach) vs. Single-Sided (NMR-MOUSE) Geometries

To evaluate how the choice of $90^\circ$ pulse duration $T_{90}$ (and refocusing duration $T_{180} = 2 T_{90}$) affects single-scan spin-echo sensitivity on a **water sample** ($^1\text{H}$, $T = 293.15\text{ K}$, $T_1 = T_2 = 2.0\text{ s}$) and to compare our enclosed Halbach bore against a single-sided open geometry, we adapted the complete enclosed and single-sided water-sample workflows from `MRSpinDynamics` in [simulate_cpmg_snr_vs_t90.py](../simulate_cpmg_snr_vs_t90.py):
- **Water Sample & Spin-Noise Coupling:** [`water_sample`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/sample.py#L140-L157), [`cylinder_geometry`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/sample.py#L46-L56), [`cuboid_geometry`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/sample.py#L31-L43), and [`sample_coupling_from_sample`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/spin_noise.py#L138-L169) (Hoult & Ginsberg sample impedance $Z_n(\Delta\omega)$ coupled into [`matched_probe_output_noise_density`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/noise.py#L291-L338)).
- **Enclosed Halbach Geometry (Ideal & $1.5\%$ N52 Block Mismatch):** [`portable_halbach.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/portable_halbach.py) ([`PortableHalbachMRIConfig`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/portable_halbach.py#L44-L82), [`_solenoid_segments`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/portable_halbach.py#L145-L156), [`halbach_dipole_magnets`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L288-L353), [`finite_magnet_array_b0`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L218-L285), [`biot_savart`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L475-L535), [`circular_b1_component_magnitude`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/motion.py#L147-L176)) and [`plot_portable_halbach_adaptive_mri.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/examples/plot_portable_halbach_adaptive_mri.py).
- **Single-Sided (NMR-MOUSE) Geometry:** [`single_sided.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/single_sided.py), [`nmr_mouse_magnets`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L636-L662), [`sample_magnet_field`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L582-L633), [`plot_nmr_mouse_fields.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/examples/plot_nmr_mouse_fields.py), [`plot_nmr_mouse_depth_profile_solved.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/examples/plot_nmr_mouse_depth_profile_solved.py), and [`set_params_matched_SS.m`](https://github.com/supertjhok/MRSpinDynamics/blob/main/MATLABSpinDynamics/Version_3/code/Z_Magnetization_Single_Sided/set_params_matched_SS.m).
- **Matched-Probe CPMG Engine & Colored-Noise Matched Filtering:** [`matching_network_design2`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/probes/matched.py#L44-L134), [`find_coil_current`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/probes/matched.py#L167-L306), [`calc_macq_matched_probe_relax4`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/acquisition.py#L203-L230), [`add_received_noise`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/noise.py#L361-L396), and [`estimate_matched_filter_snr`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/noise.py#L441-L483).

### 9.1 Water-Sample Models & Why the Receiver Baseline Noise is Colored (Non-White)

1. **Three Water-Sample Geometries Evaluated at $f_0 = 20.170\text{ MHz}$ ($B_0 = 473.73\text{ mT}$, $M_0 = 1.557\text{ mA/m}$):**
   - **Geometry A — Enclosed 4-Rod Halbach Bore (Ideal Matched N52 Blocks):**
     - Four `BX044-N52` ($25.4 \times 6.35 \times 6.35\text{ mm}$, $B_r = 1.48\text{ T}$) square rods around the $11.0\text{ mm}$ bore with the `2929SQ-331` solenoid coil ($L = 330\text{ nH}$, $B_{1,\text{lin}}/I = 1.1803\text{ mT/A}$) surrounding a cylindrical water sample inside a standard $5\text{ mm}$ NMR tube ($4.2\text{ mm}$ ID $\times 8.0\text{ mm}$ height, $V_{\text{sample}} = 110.84\,\mu\text{L}$, $N_s = 7.41 \times 10^{21}$ proton spins, $B_1^+$-weighted effective volume $V_{\text{eff}} = 105.52\,\mu\text{L}$).
     - Total in-phase nuclear induction open-circuit EMF: **$V_{\text{emf,tot}} = 24.57\,\mu\text{V}_{\text{pk}}$ ($17.37\,\mu\text{V}_{\text{rms}}$)**; 3D Larmor offset standard deviation $\sigma_{\Delta f} = 135.2\text{ kHz}$ ($\text{IQR} = 341.4\text{ kHz}$), peak lineshape density $p(\Delta f_{\text{peak}}) = 3.96\text{ MHz}^{-1}$ ($p(0) = 3.81\text{ MHz}^{-1}$), and on-resonance inhomogeneous spin-noise resistance $R_{n0}^* = 23.2\,\mu\Omega$.
   - **Geometry B — Enclosed 4-Rod Halbach Bore ($1.5\%$ RMS N52 Remanence Mismatch, as in [`portable_halbach.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/portable_halbach.py#L48-L62)):**
     - Same $110.84\,\mu\text{L}$ cylindrical water sample, but with realistic $1.5\%$ RMS block-to-block remanence variation (`seed = 19`) across the four N52 bars.
     - Block mismatch adds a first-order dipolar gradient inside the bore, broadening the Larmor offset distribution to $\sigma_{\Delta f} = 141.0\text{ kHz}$ ($\text{IQR} = 363.3\text{ kHz}$) and lowering the on-resonance spectral density by $21.8\%$ to $p(0) = 2.98\text{ MHz}^{-1}$ (peak $3.24\text{ MHz}^{-1}$).
   - **Geometry C — Single-Sided Open NMR-MOUSE Geometry (as in [`single_sided.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/single_sided.py) & [`plot_nmr_mouse_fields.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/examples/plot_nmr_mouse_fields.py)):**
     - Two antiparallel N52 bar magnets ($14\text{ mm}$ width $\times 20\text{ mm}$ height, $8\text{ mm}$ gap on an iron yoke) with an 8-turn, $8.0\text{ mm}$ diameter surface coil at the pole face inspecting a $7.0 \times 7.0 \times 2.5\text{ mm}$ ($122.5\,\mu\text{L}$) external water slab.
     - The $B_0 = 473.73\text{ mT}$ ($20.170\text{ MHz}$) resonant iso-$B_0$ sweet slice sits at depth $y_0 = 4.40\text{ mm}$ above the magnet surface, where the intrinsic single-sided static gradient is **$G_0 = 51.20\text{ T/m}$ ($2,180\text{ kHz/mm}$)** and the surface-coil sensitivity is $B_{1,\text{lin}}/I = 0.3821\text{ mT/A}$ ($3.09\times$ lower than the enclosed solenoid). Because the $2,180\text{ kHz/mm}$ gradient spreads the water slab across $> 5\text{ MHz}$, the fraction of spins per unit bandwidth at $f_0$ is $p(0) = 0.304\text{ MHz}^{-1}$ ($12.5\times$ lower than the enclosed Halbach) and the total in-band open-circuit EMF is $7.14\,\mu\text{V}_{\text{pk}}$ ($3.44\times$ lower), resulting in a **$\sim 43\times$ lower single-scan echo voltage at the same $T_{90}$** (and requiring $9.5\times$ higher TX power to achieve the same $T_{90}$).

2. **Non-White (Colored) Output Noise Power Spectral Density $S_{v,n}(f)$:**
   - As modeled by [`matched_probe_output_noise_density`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/noise.py#L291-L338) with [`SampleCoupling`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/spin_noise.py#L62-L103), the noise at the AD3 ADC input is **colored (non-white)** because it is the sum of the Lorentzian-filtered coil + sample Nyquist noise and the band-pass-filtered receiver excess noise:
     $$S_{v,n}(f) = \Big[ \underbrace{4 k_B T \big(R_{c,\text{eff}} + R_n(f)\big) \, |\text{tf}_1(f)|^2}_{\substack{\text{Lorentzian probe tank + spin noise} \\ (\text{BW}_{-3\text{dB}} \approx 353\text{ kHz})}} + \underbrace{k_B T R_{\text{in}} (F_n - 1)}_{\substack{\text{Broadband LNA + biquad} \\ \text{excess noise floor}}} \Big] G_{\text{RX}}^2 \, |H_{\text{BPF}}(f)|^2$$
   - **At resonance ($f = f_0 = 20.170\text{ MHz}$):** The matched tank transforms the coil's thermal noise into a $50\,\Omega$ source ($\sqrt{4 k_B T R_{c,\text{eff}} |\text{tf}_1(f_0)|^2} G_{\text{RX}} = 344.3\text{ nV}/\sqrt{\text{Hz}}$ at the ADC input), combining in quadrature with the receiver excess noise floor ($\sqrt{k_B T R_{\text{in}}(F_n - 1)} G_{\text{RX}} = 551.8\text{ nV}/\sqrt{\text{Hz}}$) to reach a **Lorentzian peak of $650.4\text{ nV}/\sqrt{\text{Hz}}$** right where the spin-echo spectrum is concentrated.
   - **Impact on Baseline Noise After Matched Filtering:** Because the matched filter $H_{\text{MF}}(f) = \frac{S_{\text{echo}}^*(f)}{\max |S_{\text{echo}}(f)|}$ ($\text{ENBW}_{\text{MF}} = \int |H_{\text{MF}}(f)|^2 df \in [11.8\text{ kHz}, 80.2\text{ kHz}]$) sits directly on top of the Lorentzian coil thermal noise peak, the true colored baseline noise RMS at the matched-filter output,
     $$\sigma_{\text{baseline,MF}} = \sqrt{\int_{-\infty}^{+\infty} S_{v,n}(f) \, |H_{\text{MF}}(f)|^2 \, df},$$
     is **$1.173\times$ to $1.179\times$ ($+1.39\text{ to }+1.43\text{ dB}$) higher** than if one mistakenly assumed a white noise floor equal to the off-resonance baseline.

---

### 9.2 Correlation of $T_{90}$ Pulse Length to Peak RF Power, TX Voltage Swing, Active Water Volume, and Single-Scan CPMG SNR

For a given $T_{90}$, the rotating-frame nutation frequency $\frac{\omega_1}{2\pi} = \frac{1}{4 T_{90}}$ requires a linear RF field amplitude $B_{1,\text{lin}} = \frac{\pi}{\gamma T_{90}}$ and peak coil current $I_{\text{coil,pk}} = \frac{B_{1,\text{lin}}}{1.1803\text{ mT/A}}$ in the `2929SQ-331` inductor ($R_c = 0.366\,\Omega$). Through the balanced $100\,\Omega$ probe matching network driven via the two `ADGS5412` TX switches ($R_{\text{loop}} = 100\,\Omega + 2 R_{\text{ON}} = 118.4\,\Omega$), the required peak power and `THS3092` BTL voltage swing scale as $P_{\text{tx,pk}} \propto T_{90}^{-2}$ and $V_{\text{tx,diff,pp}} \propto T_{90}^{-1}$:

| $T_{90}$ ($\mu\text{s}$) | $T_{180}$ ($\mu\text{s}$) | Nutation $\frac{\omega_1}{2\pi}$ ($\text{kHz}$) | Coil Current $I_{\text{coil,pk}}$ ($\text{A}_{\text{pk}}$) | Total TX Power $P_{\text{tx,pk}}$ ($\text{W}$ / $\text{dBm}$) | TX Diff Swing $V_{\text{tx,diff,pp}}$ ($\text{V}_{\text{pp}}$) | Per-Leg Swing $V_{\text{leg,pk}}$ ($\text{V}_{\text{pk}}$) | Active Water Vol $V_{\text{act}}$ ($\mu\text{L}$) | MF $\text{ENBW}$ ($\text{kHz}$) | Enclosed Ideal Echo RMS ($\text{mV}_{\text{rms}}$) | Colored Noise RMS ($\text{mV}_{\text{rms}}$) | **Enclosed Ideal $\text{SNR}_{\text{echo,rms/base}}$** ($\text{SNR}_{\text{MF,peak}}$) | **Enclosed $1.5\%$ Mismatch $\text{SNR}_{\text{echo,rms/base}}$** | **Single-Sided MOUSE $\text{SNR}_{\text{echo,rms/base}}$** | Hardware Status ($\pm 12\text{ V}$ `THS3092` BTL) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **$1.50$** | $3.00$ | $166.7$ | $6.63\text{ A}$ | $9.53\text{ W}$ ($39.8\text{ dBm}$) | $95.01\text{ V}_{\text{pp}}$ | $\pm 23.75\text{ V}$ | $99.9\,\mu\text{L}$ | $80.2\text{ kHz}$ | $17.07\text{ mV}$ | $0.1832\text{ mV}$ | **$93.2$** ($114.7$) | **$84.3$** | $2.80$ | Exceeds $\pm 12\text{ V}$ rails & switch $I_{\text{max}}$ |
| **$2.00$** | $4.00$ | $125.0$ | $4.97\text{ A}$ | $5.36\text{ W}$ ($37.3\text{ dBm}$) | $71.26\text{ V}_{\text{pp}}$ | $\pm 17.81\text{ V}$ | $93.0\,\mu\text{L}$ | $73.4\text{ kHz}$ | $15.67\text{ mV}$ | $0.1754\text{ mV}$ | **$89.3$** ($109.4$) | **$79.9$** | $2.43$ | Exceeds $\pm 12\text{ V}$ rails |
| **$2.50$** | $5.00$ | $100.0$ | $3.98\text{ A}$ | $3.43\text{ W}$ ($35.4\text{ dBm}$) | $57.01\text{ V}_{\text{pp}}$ | $\pm 14.25\text{ V}$ | $86.3\,\mu\text{L}$ | $67.3\text{ kHz}$ | $14.35\text{ mV}$ | $0.1681\text{ mV}$ | **$85.3$** ($104.4$) | **$75.4$** | $2.17$ | Exceeds $\pm 12\text{ V}$ rails |
| **$3.00$** | $6.00$ | $83.3$ | $3.32\text{ A}$ | $2.38\text{ W}$ ($33.8\text{ dBm}$) | $47.50\text{ V}_{\text{pp}}$ | $\pm 11.88\text{ V}$ | $80.1\,\mu\text{L}$ | $62.0\text{ kHz}$ | $13.19\text{ mV}$ | $0.1614\text{ mV}$ | **$81.7$** ($99.9$) | **$71.1$** | $1.96$ | Requires $\pm 15\text{ V}$ rails (clips on $\pm 12\text{ V}$) |
| **$3.50$** | **$7.00$** | **$71.4$** | **$2.84\text{ A}$** | **$1.75\text{ W}$ ($32.4\text{ dBm}$)** | **$40.72\text{ V}_{\text{pp}}$** | **$\pm 10.18\text{ V}$** | **$74.9\,\mu\text{L}$** | **$57.3\text{ kHz}$** | **$12.19\text{ mV}$** | **$0.1553\text{ mV}$** | **$78.5$ ($95.8$)** | **$67.7$** | **$1.80$** | **Max unclipped power on $\pm 12\text{ V}$ BTL ($40.8\text{ V}_{\text{pp}}$ limit)** |
| **$4.00$** | $8.00$ | $62.5$ | $2.49\text{ A}$ | $1.34\text{ W}$ ($31.3\text{ dBm}$) | $35.63\text{ V}_{\text{pp}}$ | $\pm 8.91\text{ V}$ | $70.0\,\mu\text{L}$ | $53.2\text{ kHz}$ | $11.31\text{ mV}$ | $0.1497\text{ mV}$ | **$75.5$** ($92.1$) | **$64.4$** | $1.67$ | Unclipped ($1.3\text{ V}$/leg margin) |
| **$4.50$** | $9.00$ | $55.6$ | $2.21\text{ A}$ | $1.06\text{ W}$ ($30.2\text{ dBm}$) | $31.67\text{ V}_{\text{pp}}$ | $\pm 7.92\text{ V}$ | $65.8\,\mu\text{L}$ | $49.6\text{ kHz}$ | $10.53\text{ mV}$ | $0.1445\text{ mV}$ | **$72.9$** ($88.7$) | **$61.5$** | $1.56$ | Unclipped ($2.3\text{ V}$/leg margin) |
| **$4.94$** | $9.88$ | $50.6$ | $2.01\text{ A}$ | $0.88\text{ W}$ ($29.4\text{ dBm}$) | $28.85\text{ V}_{\text{pp}}$ | $\pm 7.21\text{ V}$ | $62.5\,\mu\text{L}$ | $46.8\text{ kHz}$ | $9.93\text{ mV}$ | $0.1404\text{ mV}$ | **$70.7$** ($86.0$) | **$59.3$** | $1.49$ | Unclipped ($3.0\text{ V}$/leg margin) |
| **$5.50$** | **$11.00$** | **$45.5$** | **$1.81\text{ A}$** | **$0.71\text{ W}$ ($28.5\text{ dBm}$)** | **$25.91\text{ V}_{\text{pp}}$** | **$\pm 6.48\text{ V}$** | **$58.7\,\mu\text{L}$** | **$43.5\text{ kHz}$** | **$9.23\text{ mV}$** | **$0.1354\text{ mV}$** | **$68.2$ ($82.8$)** | **$56.5$** | **$1.43$** | **Recommended nominal operating point ($3.7\text{ V}$/leg margin)** |
| **$6.00$** | $12.00$ | $41.7$ | $1.66\text{ A}$ | $0.60\text{ W}$ ($27.7\text{ dBm}$) | $23.75\text{ V}_{\text{pp}}$ | $\pm 5.94\text{ V}$ | $55.7\,\mu\text{L}$ | $41.0\text{ kHz}$ | $8.69\text{ mV}$ | $0.1314\text{ mV}$ | **$66.1$** ($80.2$) | **$54.5$** | $1.39$ | Unclipped, low thermal stress |
| **$7.00$** | $14.00$ | $35.7$ | $1.42\text{ A}$ | $0.44\text{ W}$ ($26.4\text{ dBm}$) | $20.36\text{ V}_{\text{pp}}$ | $\pm 5.09\text{ V}$ | $50.8\,\mu\text{L}$ | $36.6\text{ kHz}$ | $7.74\text{ mV}$ | $0.1242\text{ mV}$ | **$62.3$** ($75.6$) | **$50.9$** | $1.32$ | Unclipped |
| **$8.00$** | $16.00$ | $31.3$ | $1.24\text{ A}$ | $0.34\text{ W}$ ($25.3\text{ dBm}$) | $17.81\text{ V}_{\text{pp}}$ | $\pm 4.45\text{ V}$ | $46.4\,\mu\text{L}$ | $33.0\text{ kHz}$ | $6.96\text{ mV}$ | $0.1180\text{ mV}$ | **$59.0$** ($71.7$) | **$47.8$** | $1.27$ | Unclipped |
| **$10.00$** | $20.00$ | $25.0$ | $0.99\text{ A}$ | $0.21\text{ W}$ ($23.3\text{ dBm}$) | $14.25\text{ V}_{\text{pp}}$ | $\pm 3.56\text{ V}$ | $39.9\,\mu\text{L}$ | $27.4\text{ kHz}$ | $5.78\text{ mV}$ | $0.1077\text{ mV}$ | **$53.7$** ($65.2$) | **$43.1$** | $1.18$ | Unclipped (conservative low-power mode) |
| **$12.00$** | $24.00$ | $20.8$ | $0.83\text{ A}$ | $0.15\text{ W}$ ($21.7\text{ dBm}$) | $11.88\text{ V}_{\text{pp}}$ | $\pm 2.97\text{ V}$ | $35.0\,\mu\text{L}$ | $23.4\text{ kHz}$ | $4.92\text{ mV}$ | $0.0995\text{ mV}$ | **$49.5$** ($60.1$) | **$39.4$** | $1.10$ | Unclipped |
| **$15.00$** | $30.00$ | $16.7$ | $0.66\text{ A}$ | $0.095\text{ W}$ ($19.8\text{ dBm}$) | $9.50\text{ V}_{\text{pp}}$ | $\pm 2.38\text{ V}$ | $29.9\,\mu\text{L}$ | $19.1\text{ kHz}$ | $4.02\text{ mV}$ | $0.0899\text{ mV}$ | **$44.7$** ($54.3$) | **$35.4$** | $1.01$ | Unclipped |
| **$18.00$** | $36.00$ | $13.9$ | $0.55\text{ A}$ | $0.066\text{ W}$ ($18.2\text{ dBm}$) | $7.92\text{ V}_{\text{pp}}$ | $\pm 1.98\text{ V}$ | $26.3\,\mu\text{L}$ | $16.2\text{ kHz}$ | $3.39\text{ mV}$ | $0.0826\text{ mV}$ | **$41.0$** ($49.8$) | **$32.3$** | $0.93$ | Unclipped |
| **$20.00$** | $40.00$ | $12.5$ | $0.50\text{ A}$ | $0.054\text{ W}$ ($17.3\text{ dBm}$) | $7.13\text{ V}_{\text{pp}}$ | $\pm 1.78\text{ V}$ | $24.5\,\mu\text{L}$ | $14.7\text{ kHz}$ | $3.07\text{ mV}$ | $0.0787\text{ mV}$ | **$39.0$** ($47.4$) | **$30.7$** | $0.89$ | Unclipped |
| **$25.00$** | $50.00$ | $10.0$ | $0.40\text{ A}$ | $0.034\text{ W}$ ($15.4\text{ dBm}$) | $5.70\text{ V}_{\text{pp}}$ | $\pm 1.43\text{ V}$ | $20.8\,\mu\text{L}$ | $11.8\text{ kHz}$ | $2.47\text{ mV}$ | $0.0707\text{ mV}$ | **$35.0$** ($42.5$) | **$27.5$** | $0.80$ | Unclipped |

![Water-Sample Single-Scan CPMG Matched-Filter SNR vs. T90 Pulse Length: Enclosed Halbach vs. Single-Sided NMR-MOUSE](../results/cpmg_snr_vs_t90_analysis.png)

---

### 9.3 Key Engineering Conclusions from the Water-Sample `MRSpinDynamics` Analysis

1. **Scaling of SNR vs. $T_{90}$ ($\text{SNR} \propto T_{90}^{-1/2}$ for Long Pulses, Softening Below $3.5\,\mu\text{s}$):**
   - For $T_{90} \in [3.5\,\mu\text{s}, 25.0\,\mu\text{s}]$, the active water volume excited inside the $110.8\,\mu\text{L}$ Halbach sample tube grows from $20.8\,\mu\text{L}$ ($T_{90} = 25\,\mu\text{s}$, $\text{ENBW}_{\text{MF}} = 11.8\text{ kHz}$) to $74.9\,\mu\text{L}$ ($T_{90} = 3.5\,\mu\text{s}$, $\text{ENBW}_{\text{MF}} = 57.3\text{ kHz}$). Because the refocused echo voltage scales roughly as $\text{ENBW}_{\text{MF}} \propto T_{90}^{-1}$ while the colored baseline noise after matched filtering scales as $\sqrt{\text{ENBW}_{\text{MF}}} \propto T_{90}^{-1/2}$, the single-scan CPMG SNR closely follows the classical inhomogeneous-field scaling $\text{SNR}_{\text{echo,rms/base}} \propto T_{90}^{-0.43}$, increasing by **$2.24\times$ ($+7.0\text{ dB}$)** from $35.0$ at $T_{90} = 25\,\mu\text{s}$ to $78.5$ at $T_{90} = 3.5\,\mu\text{s}$.
   - Below $T_{90} = 3.5\,\mu\text{s}$, finite probe tank ring-up ($\tau_{\text{probe}} \approx 0.80\,\mu\text{s}$, so at $T_{90} = 1.5\,\mu\text{s}$ the coil current reaches only $83.9\%$ of its steady-state envelope) and the $353\text{ kHz}$ probe receive bandwidth soften the slope: shortening $T_{90}$ from $3.5\,\mu\text{s}$ to $1.5\,\mu\text{s}$ requires **$5.45\times$ higher peak RF power** ($9.53\text{ W}$ vs. $1.75\text{ W}$) and **$2.33\times$ higher TX voltage swing** ($95.0\text{ V}_{\text{pp}}$ vs. $40.7\text{ V}_{\text{pp}}$), for only a **$+18.7\%$** gain in $\text{SNR}_{\text{echo,rms/base}}$ ($93.2$ vs. $78.5$).

2. **Enclosed Halbach vs. Single-Sided (NMR-MOUSE) Water-Sample Sensitivity ($43.6\times$ Single-Scan SNR Advantage):**
   - At the maximum unclipped $\pm 12\text{ V}$ BTL drive ($T_{90} = 3.5\,\mu\text{s}$), the enclosed 4-element Halbach bore achieves a single-scan water-sample **$\text{SNR}_{\text{echo,rms/base}} = 78.5$** ($67.7$ with $1.5\%$ N52 block remanence mismatch), whereas the single-sided NMR-MOUSE water slab at the same $20.170\text{ MHz}$ Larmor frequency achieves **$\text{SNR}_{\text{echo,rms/base}} = 1.80$** ($43.6\times$ lower, requiring $43.6^2 \approx 1,900$ scans of signal averaging to match a single scan of the enclosed Halbach!).
   - This dramatic difference directly reflects the two fundamental physical trade-offs captured by `MRSpinDynamics`: (i) the enclosed Halbach dipole has a saddle-point sweet spot ($p(0) = 3.81\text{ MHz}^{-1}$ vs. $0.304\text{ MHz}^{-1}$ in the single-sided $2,180\text{ kHz/mm}$ gradient, a $12.5\times$ active-spin-slice advantage), and (ii) the enclosed `2929SQ-331` solenoid has $3.09\times$ higher $B_1/I$ reciprocity sensitivity ($1.180\text{ mT/A}$ vs. $0.382\text{ mT/A}$ at $4.4\text{ mm}$ depth) and $9.5\times$ lower required TX power for the same $T_{90}$.

3. **Optimal Hardware Operating Window for the Course ($T_{90} = 3.5\,\mu\text{s}$ to $5.5\,\mu\text{s}$):**
   - **Maximum Unclipped Performance on $\pm 12\text{ V}$ Supplies ($T_{90} = 3.50\,\mu\text{s}$, $T_{180} = 7.00\,\mu\text{s}$):**
     - Requires **$V_{\text{tx,diff,pp}} = 40.72\text{ V}_{\text{pp}}$** ($\pm 10.18\text{ V}_{\text{pk}}$ per `THS3092` leg, right at the $\pm 10.2\text{ V}_{\text{pk}}$ clipping limit on $\pm 12\text{ V}$ rails) and **$P_{\text{tx,pk}} = 1.75\text{ W}$** ($1.48\text{ W}$ delivered to the coil), exciting $74.9\,\mu\text{L}$ of the $110.8\,\mu\text{L}$ water sample and yielding **$\text{SNR}_{\text{echo,rms/base}} = 78.5$** (**$\text{SNR}_{\text{MF,peak}} = 95.8$**, or **$67.7$** with $1.5\%$ N52 block mismatch).
   - **Recommended Nominal Classroom Setting ($T_{90} = 4.5\,\mu\text{s}\text{ to }5.5\,\mu\text{s}$, $T_{180} = 9.0\,\mu\text{s}\text{ to }11.0\,\mu\text{s}$):**
     - At **$T_{90} = 5.50\,\mu\text{s}$**, the required TX differential swing drops comfortably to **$25.91\text{ V}_{\text{pp}}$** ($\pm 6.48\text{ V}_{\text{pk}}$ per leg, $3.7\text{ V}$ of headroom below clipping) and peak RF power drops by $2.5\times$ to **$P_{\text{tx,pk}} = 0.71\text{ W}$** ($P_{\text{coil,pk}} = 0.60\text{ W}$, $I_{\text{tx,pk}} = 109.4\text{ mA}_{\text{pk}}$), while exciting $58.7\,\mu\text{L}$ of water and achieving a clean single-scan echo at the AD3 ADC input:
       $$\text{SNR}_{\text{echo,rms/base}}(T_{90}=5.5\,\mu\text{s}) = \frac{9.23\text{ mV}_{\text{rms}}}{0.1354\text{ mV}_{\text{rms}}} = \mathbf{68.2\text{ per CPMG scan}} \quad (\text{SNR}_{\text{MF,peak}} = \mathbf{82.8}, \text{ or }\mathbf{56.5}\text{ with }1.5\%\text{ N52 mismatch}).$$
     - Co-adding a single 64-echo CPMG train ($N_{\text{echo}} = 64$, $t_E = 200\,\mu\text{s}$) yields a single-shot echo-train SNR of **$68.2 \times \sqrt{64} = 545.2$** ($452.2$ with $1.5\%$ N52 mismatch).


---

## 10. Single-Axis Pulsed $z$-Gradient Coil Analysis (`MRSpinDynamics` Biot-Savart & PEEC) for Water Diffusion Measurements

To enable pulsed-gradient spin-echo (PGSE / Stejskal-Tanner) self-diffusion measurements of water ($D \approx 2.30 \times 10^{-9}\text{ m}^2/\text{s}$ at $25^\circ\text{C}$), we analyze a **four-corner parallel-wire $z$-gradient coil** integrated onto two thin **$0.80\text{ mm}$ 4-layer FR-4 PCBs** inside the $11.0\text{ mm}$ Halbach bore—one being the existing probe paddle board (**Board 1**, below the `2929SQ-331` RF coil) and the other a new small daughterboard inserted into the bore immediately above the `2929SQ-331` coil.

While a single outer-layer trace per corner position (`L4` only) yields a relatively weak gradient ($25.58\text{ mT/m/A}$, or $0.090\text{ mT/A}$ across the $4.2\text{ mm}$ water sample), using **4-layer $0.80\text{ mm}$ PCBs with three vertically stacked wires per corner position** (**Inner Layer 1 `L2` + Inner Layer 2 `L3` + Bottom/Outer Layer `L4`**, leaving the coil-facing layer `L1` free for the `2929SQ-331` RF pads and matching traces) boosts the gradient strength by **$3.48\times$ to $89.01\text{ mT/m/A}$** (**$0.314\text{ mT/A}$** across the $4.2\text{ mm}$ sample) and increases the diffusion $b$-value per amp ($b \propto G^2$) by **$12.1\times$**!

All field sensitivity maps, per-layer gradient efficiencies, 3D linearity metrics, and partial-element equivalent circuit (PEEC) impedances were computed using the [`MRSpinDynamics`](https://github.com/supertjhok/MRSpinDynamics/tree/main/PythonSpinDynamics/src/spin_dynamics) library ([`biot_savart`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L439-L469), [`segment_field_sensitivity`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py#L472-L535), [`_four_wire_gradient_segments`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/workflows/portable_halbach.py#L352-L367), [`Conductor`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_peec.py#L268-L351), and [`extract_impedance`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_peec.py#L969-L1060)) via [analyze_four_wire_z_gradient.py](../analyze_four_wire_z_gradient.py), with results archived in [four_wire_z_gradient_analysis.json](../results/four_wire_z_gradient_analysis.json) and [four_wire_z_gradient_analysis.png](../results/four_wire_z_gradient_analysis.png).

---

### 10.1 Mechanical & 4-Layer Copper Stack-Up in the $11.0\text{ mm}$ Bore ($0.80\text{ mm}$ PCBs)

Inside the $11.0\text{ mm}$ inner bore ($R_{\text{bore}} = 5.50\text{ mm}$), the `2929SQ-331` square air-core inductor occupies $7.37\text{ mm} \times 7.37\text{ mm}$ in cross-section ($x, y \in [-3.685\text{ mm}, +3.685\text{ mm}]$) and $10.29\text{ mm}$ along the bore axis. Using a standard **$0.80\text{ mm}$ 4-layer FR-4 stack-up** (prepreg $0.120\text{ mm}$, inner core $0.480\text{ mm}$, prepreg $0.200\text{ mm}$ to outer copper surface) for both boards:

1. **Vertical Copper Layer Elevations ($|y|$ from Bore Center):**
   - **`L1` (Coil-facing layer):** $|y_1| = \mathbf{3.685\text{ mm}}$ — reserved on Board 1 for the `2929SQ-331` RF solder pads and balanced tuning/matching network.
   - **`L2` (Inner Layer 1 — Gradient Wire #1):** $|y_2| = 3.685 + 0.120 = \mathbf{3.805\text{ mm}}$ (sits just $120\,\mu\text{m}$ behind the RF coil face, maximizing proximity to the sample!).
   - **`L3` (Inner Layer 2 — Gradient Wire #2):** $|y_3| = 3.805 + 0.480 = \mathbf{4.285\text{ mm}}$.
   - **`L4` (Bottom/Outer Layer — Gradient Wire #3):** $|y_4| = 3.685 + 0.800 = \mathbf{4.485\text{ mm}}$, leaving **$1.015\text{ mm}$ of vertical clearance** to the top and bottom walls of the $R_{\text{bore}} = 5.50\text{ mm}$ bore.
2. **Available Horizontal Chord Width ($2 x_{\max}$) Inside the $11.0\text{ mm}$ Bore:**
   - At outer layer `L4` ($|y_4| = 4.485\text{ mm}$): $W_{\max} = 2\sqrt{5.50^2 - 4.485^2} = \mathbf{6.37\text{ mm}}$ ($x_{\max} = \pm 3.18\text{ mm}$).
   - At inner layer `L2` ($|y_2| = 3.805\text{ mm}$): $W_{\max} = 2\sqrt{5.50^2 - 3.805^2} = \mathbf{7.93\text{ mm}}$ ($x_{\max} = \pm 3.96\text{ mm}$).
   - Sizing both $0.80\text{ mm}$ 4-layer boards to **$6.00\text{ mm}$ width** inside the bore guarantees clean mechanical slide-in fit.

> [!WARNING]
> **Corrected in revision 3 (§12.2).**  The chord argument above checks one board layer against the bore, not the stack: two $0.80\text{ mm}$ boards on either side of the $7.24\text{ mm}$ coil (datasheet height, not $7.37$) put the boards' outer corners at a radius of $5.37\text{ mm}$ for a $6.0\text{ mm}$ paddle, and with the datasheet tolerances the $6.0\text{ mm}$ paddle fails to clear the $11.0\text{ mm}$ bore ($-0.02\text{ mm}$ RSS, $-0.18\text{ mm}$ worst case).  The boards are built at **$5.2\text{ mm}$** ($+0.19\text{ mm}$ RSS, $+0.02\text{ mm}$ worst case) with the gradient wires at $\pm 2.05\text{ mm}$, giving $89.4\text{ mT/m/A}$.

---

### 10.2 Per-Layer and Combined 3-Wire/Position Gradient Strength (`MRSpinDynamics` Biot-Savart)

For a 3-layer stack (`L2 + L3 + L4`), the individual layer optima $x_{0,\text{opt}} = |y_k| / \sqrt{3}$ are $2.20\text{ mm}$ (`L2`), $2.47\text{ mm}$ (`L3`), and $2.59\text{ mm}$ (`L4`). Sweeping $x_0$ across $[1.2\text{ mm}, 3.1\text{ mm}]$ in [analyze_four_wire_z_gradient.py](../analyze_four_wire_z_gradient.py) shows a broad combined maximum at **$x_{0,\text{opt}} = \mathbf{2.40\text{ mm}}$** ($4.80\text{ mm}$ trace center-to-center spacing on the $6.00\text{ mm}$-wide board; placing traces at $x_0 = 2.50\text{ mm}$ changes $G/I$ by less than $0.2\%$).

Because the inner layers `L2` ($3.805\text{ mm}$) and `L3` ($4.285\text{ mm}$) sit closer to the water sample than `L4` ($4.485\text{ mm}$), they contribute disproportionately more gradient per amp:

| Layer / Multi-Wire Configuration ($L_{\text{wire}} = 25.4\text{ mm}$) | Vertical Layer Elevations $|y_k|$ ($\text{mm}$) | Trace Half-Spacing $x_0$ ($\text{mm}$) | **Center Gradient $G / I$ ($\text{mT/m/A}$)** | **Gradient in $\text{G/cm/A}$** | **Field Span $\Delta B / I$ Across $4.2\text{ mm}$ Sample ($\text{mT/A}$)** | **Frequency Spread Across Sample ($\text{kHz/A}$)** | Gain vs. 1-Wire (`L4`) ($G$ / $b$-value) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Single Layer `L2` Alone** *(Inner Layer 1 contribution)* | $\pm 3.805\text{ mm}$ | $2.40\text{ mm}$ | $35.45\text{ mT/m/A}$ | $3.55\text{ G/cm/A}$ | $0.1259\text{ mT/A}$ | $5.36\text{ kHz/A}$ | $1.39\times$ / $1.92\times$ |
| **Single Layer `L3` Alone** *(Inner Layer 2 contribution)* | $\pm 4.285\text{ mm}$ | $2.40\text{ mm}$ | $28.05\text{ mT/m/A}$ | $2.81\text{ G/cm/A}$ | $0.0987\text{ mT/A}$ | $4.20\text{ kHz/A}$ | $1.10\times$ / $1.20\times$ |
| **Single Layer `L4` Alone** *(Bottom/Outer Layer contribution)* | $\pm 4.485\text{ mm}$ | $2.40\text{ mm}$ *(or $2.50$)* | $25.50\text{ mT/m/A}$ *($25.58$)* | $2.55\text{ G/cm/A}$ | $0.0895\text{ mT/A}$ *($0.0900$)* | $3.81\text{ kHz/A}$ | $1.00\times$ / $1.00\times$ |
| **3 Wires/Position: Symmetric `L2 + L3 + L4`** *(Inner layers + bottom on both boards)* | $\pm\{3.805, 4.285, 4.485\}\text{ mm}$ | **$2.40\text{ mm}$** *(or $2.50$)* | **$89.01\text{ mT/m/A}$** *($88.85$)* | **$8.90\text{ G/cm/A}$** | **$0.3140\text{ mT/A}$** ($\pm 0.157\text{ mT/A}$) | **$13.37\text{ kHz/A}$** | **$3.48\times$ / $12.11\times$** |
| **3 Wires/Position: Asymmetric Top-Flipped** *(Board 1: `L2-L4`; Top Board: `L1-L3`)* | Bot: $\{3.805, 4.285, 4.485\}$; Top: $\{3.685, 3.805, 4.285\}$ | **$2.40\text{ mm}$** | **$95.07\text{ mT/m/A}$** | **$9.51\text{ G/cm/A}$** | **$0.3484\text{ mT/A}$** ($\pm 0.174\text{ mT/A}$) | **$14.84\text{ kHz/A}$** | **$3.72\times$ / $13.82\times$** |
| **6 Wires/Position: `L2 + L3 + L4` $\times$ 2 Side-by-Side Turns/Layer** | $\pm\{3.805, 4.285, 4.485\}\text{ mm}$ | $2.15\text{ & }2.65\text{ mm}$ | **$176.57\text{ mT/m/A}$** | **$17.66\text{ G/cm/A}$** | **$0.6220\text{ mT/A}$** ($\pm 0.311\text{ mT/A}$) | **$26.48\text{ kHz/A}$** | **$6.90\times$ / $47.66\times$** |

![4-Layer 0.8 mm Boards (3 Wires/Position: L2+L3+L4) Mechanical Stack-Up, Biot-Savart Field Map, Spacing Sweep, and Water Diffusion Attenuation](../results/four_wire_z_gradient_analysis.png)

---

### 10.3 PEEC Electrical Parameters ($L_{\text{grad}}$, $R_{\text{grad}}$) for the 4-Layer (`L2 + L3 + L4`) Stack

Using [`Conductor`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_peec.py#L268-L351) (`cross_section="rect"`, trace width $w = 0.50\text{ mm}$, path length $35\text{ mm}$ per layer on both boards connected in series) and [`extract_impedance`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_peec.py#L969-L1060):

| Gradient Winding Stack-Up | Total PEEC Inductance $L_{\text{grad}}$ | Series DC Resistance $R_{\text{grad,DC}}$ | Intrinsic Time Constant $\tau_{LR} = L/R$ | Steady Voltage Drop at $I = 2.0\text{ A}$ ($3.0\text{ A}$) | Inductive Kick $L \frac{\Delta I}{\Delta t}$ ($3\text{ A}$ in $1.0\,\mu\text{s}$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1 Wire/Position (`L4` only, $1\text{ oz}$ Cu)** | $118.2\text{ nH}$ ($0.118\,\mu\text{H}$) | $159.7\text{ m}\Omega$ | $0.74\,\mu\text{s}$ | $0.319\text{ V}$ ($0.479\text{ V}$) | $0.355\text{ V}$ |
| **3 Wires/Position (`L2+L3+L4`, all $1\text{ oz} = 35\,\mu\text{m}$ Cu)** | **$743.2\text{ nH}$ ($0.743\,\mu\text{H}$)** | **$484.6\text{ m}\Omega$** ($484.9\text{ m}\Omega$ at $100\text{ kHz}$) | **$1.53\,\mu\text{s}$** | **$0.969\text{ V}$ ($1.454\text{ V}$)** | **$2.230\text{ V}$** |
| **3 Wires/Position (`L2+L3+L4`, std $0.5\text{ oz}$ inner / $1\text{ oz}$ outer)** | **$743.2\text{ nH}$ ($0.743\,\mu\text{H}$)** | **$807.6\text{ m}\Omega$** | **$0.92\,\mu\text{s}$** | **$1.615\text{ V}$ ($2.423\text{ V}$)** | **$2.230\text{ V}$** |

Even with 3 series turns per board ($6$ U-loops total, $L_{\text{grad}} = 0.743\,\mu\text{H}$, $R_{\text{grad}} = 0.48\text{--}0.81\,\Omega$), switching **$3.0\text{ A}$ in $1.0\,\mu\text{s}$** requires a total compliance voltage of only **$V_{\text{total}} = I R_{\text{grad}} + L_{\text{grad}} \frac{\Delta I}{\Delta t} = 3.68\text{--}4.65\text{ V}$**, which is effortlessly within the $\pm 12\text{ V}$ battery rails!

---

### 10.4 PGSE Water Diffusion Attenuation ($D = 2.30 \times 10^{-9}\text{ m}^2/\text{s}$ at $25^\circ\text{C}$): 3-Layer Stack vs. 1-Layer

Because the Stejskal-Tanner diffusion attenuation $E/E_0 = \exp(-b D)$ scales with $b = (\gamma G \delta)^2 (\Delta - \delta/3) \propto (G/I)^2 I^2$, the **$3.48\times$ increase in gradient efficiency** (`L2 + L3 + L4`) reduces the required current for any target diffusion attenuation by $3.48\times$ (and reduces peak resistive power $I^2 R$ by **$4.0\times$** for $1\text{ oz}$ copper or **$2.4\times$** for $0.5\text{ oz}$ inner copper!):

| Gradient Configuration | Timing Protocol ($\delta$, $\Delta$) | **Current for $20\%$ Attenuation ($E/E_0 = 0.80$)** | **Current for $50\%$ Attenuation ($E/E_0 = 0.50$)** | **Current for $90\%$ Attenuation ($E/E_0 = 0.10$)** | $E/E_0$ at $I = 1.0\text{ A}$ | $E/E_0$ at $I = 2.0\text{ A}$ | $E/E_0$ at $I = 3.0\text{ A}$ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1 Wire/Position (`L4` only, $25.58\text{ mT/m/A}$)** | Short ($\delta=2.5\text{ ms}, \Delta=12\text{ ms}$) | $5.45\text{ A}$ | $9.60\text{ A}$ | $17.50\text{ A}$ | $0.993$ | $0.970$ | $0.935$ |
| **1 Wire/Position (`L4` only, $25.58\text{ mT/m/A}$)** | Standard ($\delta=4.0\text{ ms}, \Delta=20\text{ ms}$) | $2.63\text{ A}$ | $4.64\text{ A}$ | $8.46\text{ A}$ | $0.968$ | $0.879$ | $0.749$ |
| **3 Wires/Pos (`L2+L3+L4`, $89.01\text{ mT/m/A}$)** | **Short ($\delta=2.5\text{ ms}, \Delta=12\text{ ms}$)** | **$1.57\text{ A}$** | **$2.76\text{ A}$** | **$5.03\text{ A}$** | **$0.913$** | **$0.695$** | **$0.441$** |
| **3 Wires/Pos (`L2+L3+L4`, $89.01\text{ mT/m/A}$)** | **Standard ($\delta=4.0\text{ ms}, \Delta=20\text{ ms}$)** | **$0.76\text{ A}$** | **$1.33\text{ A}$** | **$2.43\text{ A}$** | **$0.677$** | **$0.211$** | **$0.030$** |
| **3 Wires/Pos Asym (Top `L1-L3`, $95.07\text{ mT/m/A}$)** | **Standard ($\delta=4.0\text{ ms}, \Delta=20\text{ ms}$)** | **$0.71\text{ A}$** | **$1.25\text{ A}$** | **$2.28\text{ A}$** | **$0.641$** | **$0.169$** | **$0.018$** |
| **6 Wires/Pos (`L2-L4` $\times 2\text{ turns}$, $176.6\text{ mT/m/A}$)** | **Standard ($\delta=4.0\text{ ms}, \Delta=20\text{ ms}$)** | **$0.38\text{ A}$** | **$0.67\text{ A}$** | **$1.23\text{ A}$** | **$0.216$** | **$0.002$** | $<10^{-5}$ |

> [!TIP]
> **Key Takeaway:** Switching to **4-layer $0.80\text{ mm}$ boards with 3 vertically stacked wires per corner (`L2 + L3 + L4`)** at $x_0 = 2.40\text{ mm}$ increases the gradient strength to **$89.0\text{ mT/m/A}$** (**$0.314\text{ mT/A}$** across the $4.2\text{ mm}$ sample; or **$95.1\text{ mT/m/A}$ / $0.348\text{ mT/A}$** if the top board uses `L1+L2+L3`). Students can now map a complete decade of Stejskal-Tanner water diffusion echo decay ($E/E_0$ from $1.00$ down to $0.10$) using a modest **$0\text{ to }2.5\text{ A}$** current driver ($< 2.5\text{ V}$ compliance voltage)!

---

## 11. `LT3042` Ultra-Low-Noise Receiver LDO & Pre-Charged Capacitor-Discharge Pulsed Gradient Driver (`simulate_lt3042_and_cap_gradient.py`)

To complete the transceiver and gradient subsystem design, [simulate_lt3042_and_cap_gradient.py](../simulate_lt3042_and_cap_gradient.py) simulates:
1. **The Analog Devices `LT3042` ($200\text{ mA}$, $0.8\,\mu\text{V}_{\text{rms}}$ ultra-low-noise, ultra-high-PSRR RF LDO)** using the native `LT3042.sub` behavioral SPICE model powering the complete Case 5 receiver (`GALI-74+` MMIC LNA + 2-stage `AD8045` MFB band-pass biquads), and
2. **A Pre-Charged Capacitor-Discharge Pulsed Gradient Driver** (`C_bank` pre-charged to a target voltage $V_0$ and switched into the 4-layer `L2+L3+L4` gradient coil via a low-$R_{\text{DS(on)}}$ MOSFET during each PGSE gradient pulse), with full results saved in [lt3042_and_cap_gradient_analysis.json](../results/lt3042_and_cap_gradient_analysis.json) and plotted in [lt3042_and_cap_gradient_analysis.png](../results/lt3042_and_cap_gradient_analysis.png).

---

### 11.1 `LT3042` Receiver LDO Design & LTspice Noise / PSRR Simulation

#### 1. Receiver Current Budget, Voltage Headroom, and Thermal Dissipation
- **Single `LT3042` ($200\text{ mA}$ rating) covers the entire receiver chain:**
  - `GALI-74+` MMIC LNA ($V_{\text{dev}} = 4.80\text{ V}$, biased from $V_{\text{CC,RX}} = +10.0\text{ V}$ via $R_{\text{bias}} = 68.1\,\Omega$): **$76.4\text{ mA}$**
  - Two `AD8045` MFB band-pass biquad op-amps ($2 \times 15.5\text{ mA}$): **$31.0\text{ mA}$**
  - Mid-rail $+5.0\text{ V}$ reference divider ($10\text{ k}\Omega / 10\text{ k}\Omega$): **$0.5\text{ mA}$**
  - **Total Receiver Supply Current ($I_{\text{RX,total}}$):** **$107.9\text{ mA}$** ($54\%$ of the `LT3042`'s $200\text{ mA}$ rating; well below the $220\text{ mA}$ internal current limit).
- **Optimal Output Voltage ($V_{\text{CC,RX}} = +10.0\text{ V}$ from $+12.0\text{ V}$ Raw Rail):**
  - Setting $R_{\text{SET}} = 100\text{ k}\Omega$ ($100\,\mu\text{A} \times 100\text{ k}\Omega = 10.0\text{ V}$) with $C_{\text{SET}} = 4.7\,\mu\text{F}$ and a single low-ESL $10\,\mu\text{F}$ X7R output capacitor ($0805/1206$, $R_{\text{ESR}} \approx 3\text{ m}\Omega$) provides **$V_{\text{IN}} - V_{\text{OUT}} = 2.0\text{ V}$ dropout headroom** (where `LT3042` high-frequency PSRR is maximized), keeps `LT3042` power dissipation to just **$P_{\text{diss}} = 2.0\text{ V} \times 108\text{ mA} = 0.216\text{ W}$** ($\Delta T \approx +9^\circ\text{C}$ on a 4-layer board), and gives the `AD8045` op-amps ($12.6\text{ V}$ absolute maximum) a comfortable $2.6\text{ V}$ safety margin.
  - **Important RF Decoupling Note:** On the `LT3042` output, use a single low-ESL $10\,\mu\text{F}$ ceramic capacitor rather than pairing a high-ESL $10\,\mu\text{F}$ bulk cap in parallel with an undamped $100\text{ nF}$ MLCC, which otherwise creates a parallel LC anti-resonance tank near $19\text{ MHz}$.

#### 2. Standalone `LT3042.sub` & Full Case 5 Receiver Noise Comparison
Using LTspice `.noise` and `.ac` analyses with `LT3042.sub` + $1\,\mu\text{H}$ input ferrite bead + $10\,\mu\text{F}$ input cap:
- **Standalone `LT3042.sub` Performance ($V_{\text{OUT}} = 10.0\text{ V}$, $I_{\text{LOAD}} = 108\text{ mA}$):**
  - Integrated RMS output noise ($10\text{ Hz}\text{--}100\text{ kHz}$): **$0.757\,\mu\text{V}_{\text{rms}}$** (matching the $0.8\,\mu\text{V}_{\text{rms}}$ datasheet specification; $2.065\,\mu\text{V}_{\text{rms}}$ across $10\text{ Hz}\text{--}100\text{ MHz}$).
  - Spot output noise density: **$2.14\text{ nV}/\sqrt{\text{Hz}}$ at $10\text{ kHz}$**, rolling off to **$0.080\text{ nV}/\sqrt{\text{Hz}}$ at $f_0 = 20.170\text{ MHz}$**.
  - Supply rejection (LDO + input ferrite bead): **$91.4\text{ dB}$ at $100\text{ kHz}$**, **$133.1\text{ dB}$ at $1\text{ MHz}$**, and **$> 180\text{ dB}$ at $20.170\text{ MHz}$**.

| Supply Scenario Feeding Case 5 Receiver (`GALI-74+` + $2\times$ `AD8045` Biquads) | Spot Input Noise at $f_0$ ($e_{n,\text{in}}$) | Spot ADC Output Noise at $f_0$ ($v_{n,\text{out}}$) | **System Spot NF at $20.17\text{ MHz}$** | **Total Integrated RMS Noise at ADC ($100\text{ kHz}\text{--}100\text{ MHz}$)** | NF Degradation vs. Ideal Supply |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1. Ideal Noiseless $+10.0\text{ V}$ Supply** *(theoretical baseline)* | $153.03\text{ pV}/\sqrt{\text{Hz}}$ | $602.56\text{ nV}/\sqrt{\text{Hz}}$ | **$5.970\text{ dB}$** | **$1.553\text{ mV}_{\text{rms}}$** | $0.0000\text{ dB}$ |
| **2. `LT3042.sub` ($+12\text{ V} \to +10.0\text{ V}$, Clean Input)** | $153.03\text{ pV}/\sqrt{\text{Hz}}$ | $602.56\text{ nV}/\sqrt{\text{Hz}}$ | **$5.970\text{ dB}$** | **$1.553\text{ mV}_{\text{rms}}$** | **$< 0.0001\text{ dB}$** |
| **3. `LT3042.sub` ($+12\text{ V} \to +10.0\text{ V}$) + Noisy Switcher Rail ($500\text{ nV}/\sqrt{\text{Hz}}$)** | $153.03\text{ pV}/\sqrt{\text{Hz}}$ | $602.56\text{ nV}/\sqrt{\text{Hz}}$ | **$5.970\text{ dB}$** | **$1.553\text{ mV}_{\text{rms}}$** | **$< 0.0001\text{ dB}$** |
| **4. No `LT3042` (Direct $500\text{ nV}/\sqrt{\text{Hz}}$ Rail + $10\text{ nF}$ Local Bypass)** | $174.86\text{ pV}/\sqrt{\text{Hz}}$ | $688.51\text{ nV}/\sqrt{\text{Hz}}$ | **$7.128\text{ dB}$** | **$2.217\text{ mV}_{\text{rms}}$** | **$+1.158\text{ dB}$ ($+42.8\%$ RMS)** |

> [!IMPORTANT]
> **Why the `LT3042` Completely Eliminates Power-Supply Noise Coupling:**
> Without the `LT3042`, wideband supply noise ($500\text{ nV}/\sqrt{\text{Hz}}$) couples directly into the `GALI-74+` output via its $68.1\,\Omega$ bias resistor and into the non-inverting inputs of both `AD8045` stages via the `vref` divider, degrading the receiver spot NF by **$+1.16\text{ dB}$** and inflating broadband ADC noise by **$+42.8\%$** ($2.22\text{ mV}_{\text{rms}}$ vs. $1.55\text{ mV}_{\text{rms}}$). Inserting the `LT3042` restores the receiver noise floor to within **$< 0.0001\text{ dB}$ of an ideal mathematical voltage source**, even when powered from a noisy upstream switching regulator or battery boost converter.

![LT3042.sub LDO Noise & PSRR, Case 5 Receiver Output Noise Spectrum, and Pre-Charged Capacitor-Discharge Pulsed Gradient Driver Simulation](../results/lt3042_and_cap_gradient_analysis.png)

---

### 11.2 Pre-Charged Capacitor-Discharge Pulsed Gradient Driver Analysis

#### 1. Electrical Loop Parameters & Switching Speed (4-Layer `L2 + L3 + L4` Gradient Coil)
In the capacitor-discharge driver topology, a large low-ESR capacitor bank $C_{\text{bank}}$ is pre-charged to a target voltage $V_0$ ($1.5\text{--}3.5\text{ V}$) between scans via a current-limited charging resistor/regulator, isolating the main power supply from multi-amp current spikes. During a gradient pulse of width $\delta$, a logic-level low-$R_{\text{DS(on)}}$ NMOS switch (e.g., `IRLML6244` or `AO3400A`, $R_{\text{DS(on)}} \le 20\text{ m}\Omega$) connects $C_{\text{bank}}$ across the gradient coil and a $0.10\,\Omega$ current-sense resistor:
- **Gradient Coil (3 wires/position, `L2+L3+L4`, $1\text{ oz}$ Cu):** $G/I = 89.01\text{ mT/m/A}$, $L_{\text{grad}} = 743.2\text{ nH}$, $R_{\text{grad}} = 484.6\text{ m}\Omega$.
- **External Loop Resistance:** $R_{\text{sense}} = 100.0\text{ m}\Omega$ + $R_{\text{ESR}} + R_{\text{DS(on)}} + R_{\text{leads}} = 115.4\text{ m}\Omega \implies$ **Total Loop Resistance $R_{\text{tot}} = 0.700\,\Omega$**.
- **Inductive Rise Time ($L/R$):** $\tau_{LR} = L_{\text{grad}} / R_{\text{tot}} = \mathbf{1.06\,\mu\text{s}}$ ($10\%\text{--}90\%$ current rise time $= \mathbf{2.33\,\mu\text{s}}$ — more than $1000\times$ faster than a $3.0\text{ ms}$ gradient pulse!).
- **Flyback Turn-Off Time:** With a $15\text{ V}$ TVS/Zener + Schottky clamp diode across the coil, $3.0\text{ A}$ extinguishes in $\Delta t_{\text{off}} \approx L_{\text{grad}} I_0 / V_{\text{clamp}} \approx \mathbf{0.15\,\mu\text{s}}$ ($E_{\text{mag}} = \frac{1}{2} L_{\text{grad}} I_0^2 = 3.3\,\mu\text{J}$).

#### 2. Capacitor Sizing ($C_{\text{bank}}$), Voltage Droop, and $b$-Value Efficiency ($\delta = 3.0\text{ ms}$, $\Delta = 15.0\text{ ms}$)
During a pulse of duration $\delta$, the capacitor voltage and coil current decay exponentially with time constant $\tau_{RC} = R_{\text{tot}} C_{\text{bank}}$:
$$I(t) = I_0 e^{-t / \tau_{RC}}, \qquad I_0 = \frac{V_0}{R_{\text{tot}}}$$
Integrating the exact Stejskal-Tanner phase history $k(t) = \gamma \int_0^t G(t')\,dt'$ across the spin-echo sequence yields the diffusion $b$-value and required pre-charge voltage $V_0$ for $50\%$ and $90\%$ water diffusion echo attenuation ($D = 2.30 \times 10^{-9}\text{ m}^2/\text{s}$):

| Capacitor Bank $C_{\text{bank}}$ | Discharge Time Constant $\tau_{RC} = R_{\text{tot}} C$ | **Voltage Droop in $\delta = 3.0\text{ ms}$** | Charge Efficiency $Q / (I_0 \delta)$ | **$b$-Value Efficiency vs. Rectangular Pulse** | **Pre-Charge $V_0$ ($I_0$) for $50\%$ Water Attenuation** | **Pre-Charge $V_0$ ($I_0$) for $90\%$ Water Attenuation** | Single-Cap Stretched $\delta_2$ for $Q_2 = Q_1$ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **$2.2\text{ mF}$** | $1.54\text{ ms}$ | $85.7\%$ | $44.0\%$ | $19.6\%$ | $3.25\text{ V}$ ($4.64\text{ A}$) | $5.92\text{ V}$ ($8.46\text{ A}$) | *Cannot match ($>50\%$ droop)* |
| **$4.7\text{ mF}$** | $3.29\text{ ms}$ | $59.8\%$ | $65.6\%$ | $43.2\%$ | $2.19\text{ V}$ ($3.12\text{ A}$) | $3.99\text{ V}$ ($5.70\text{ A}$) | *Cannot match ($>50\%$ droop)* |
| **$10.0\text{ mF}$** *(e.g. $2 \times 4.7\text{ mF}$)* | **$7.00\text{ ms}$** | **$34.9\%$** | **$81.3\%$** | **$66.3\%$** | **$1.77\text{ V}$ ($2.52\text{ A}$)** | **$3.22\text{ V}$ ($4.60\text{ A}$)** | **$5.361\text{ ms}$** ($+2.361\text{ ms}$) |
| **$22.0\text{ mF}$** *(e.g. $2 \times 10\text{ mF}$)* | **$15.40\text{ ms}$** | **$17.7\%$** | **$90.9\%$** | **$82.7\%$** | **$1.58\text{ V}$ ($2.26\text{ A}$)** | **$2.88\text{ V}$ ($4.12\text{ A}$)** | **$3.729\text{ ms}$** ($+0.729\text{ ms}$) |
| **$47.0\text{ mF}$** *(low-V polymer/EDLC)* | **$32.90\text{ ms}$** | **$8.7\%$** | **$95.6\%$** | **$91.4\%$** | **$1.50\text{ V}$ ($2.15\text{ A}$)** | **$2.74\text{ V}$ ($3.91\text{ A}$)** | **$3.301\text{ ms}$** ($+0.301\text{ ms}$) |
| **Ideal Constant Current ($C \to \infty$)** | $\infty$ | $0.0\%$ | $100.0\%$ | $100.0\%$ | $1.44\text{ V}$ ($2.05\text{ A}$) | $2.62\text{ V}$ ($3.74\text{ A}$) | $3.000\text{ ms}$ ($+0.000\text{ ms}$) |

#### 3. Critical PGSE Spin-Echo Refocusing Requirement: Matching Pulse 1 and Pulse 2 Areas ($Q_1 = Q_2$)
In a Pulsed Gradient Spin Echo (PGSE) sequence ($90^\circ - \text{Grad}_1(\delta_1) - 180^\circ - \text{Grad}_2(\delta_2) - \text{Echo}$), stationary spins only refocus at the echo peak if the **time-integrated gradient area (total charge $Q = \int I(t)\,dt$) of Pulse 1 and Pulse 2 are identical**:
$$\Delta k_{\text{res}} = \gamma \frac{G}{I} (Q_1 - Q_2) = 0 \implies |Q_1 - Q_2| \ll \frac{\pi}{\gamma (G/I) R_{\text{sample}}} \approx \mathbf{0.063\text{ mA}\cdot\text{s}}$$
As demonstrated in the LTspice `.tran` simulation ([lt3042_and_cap_gradient_analysis.png](../results/lt3042_and_cap_gradient_analysis.png) panel c, for $C_{\text{bank}} = 10\text{ mF}$ pre-charged to $V_0 = 2.10\text{ V}$, $I_0 = 3.0\text{ A}$):
- **Uncompensated Single Capacitor ($\delta_1 = \delta_2 = 3.000\text{ ms}$):** Pulse 1 discharges $C_{\text{bank}}$ from $2.10\text{ V}$ to $1.369\text{ V}$ ($Q_1 = 7.31\text{ mA}\cdot\text{s}$). Because $C_{\text{bank}}$ cannot fully recharge during the $15\text{ ms}$ $\Delta$ interval, Pulse 2 starts at $1.369\text{ V}$ and delivers only $Q_2 = 4.76\text{ mA}\cdot\text{s}$—leaving a massive **$2.55\text{ mA}\cdot\text{s}$ ($34.9\%$) residual area mismatch** that completely dephases the spin echo across the $4.2\text{ mm}$ sample (**macroscopic echo coherence collapses to $0.08\%$**!).
- **Three Simple Ways to Guarantee $Q_1 = Q_2$ ($\ge 99\%$ Echo Coherence):**
  1. **Single Capacitor Bank ($10\text{--}22\text{ mF}$) + Software Pulse-Width Pre-Compensation ($\delta_2 > \delta_1$) with AD3 Scope Ch 2 Current-Sense Feedback *(Simplest Hardware — 1 Capacitor + 1 NMOS + $0.10\,\Omega$ Sense Resistor)*:**
     - Since $Q_1 = C V_0 (1 - e^{-\delta_1/\tau_{RC}})$ and $Q_2 = C V_0 e^{-\delta_1/\tau_{RC}}(1 - e^{-\delta_2/\tau_{RC}})$, stretching Pulse 2 to:
       $$\delta_2 = -\tau_{RC} \ln\!\left(2 - e^{+\delta_1 / \tau_{RC}}\right)$$
       (e.g., $\delta_1 = 3.000\text{ ms}, \delta_2 = \mathbf{5.361\text{ ms}}$ for $C = 10\text{ mF}$, or $\delta_1 = 3.000\text{ ms}, \delta_2 = \mathbf{3.729\text{ ms}}$ for $C = 22\text{ mF}$) matches $Q_2 = Q_1$ in LTspice `.tran`, restoring **$\mathbf{98.7\%\text{--}100\%}$ macroscopic echo coherence**!
     - Because the AD3 has **two $125\text{ MS/s}$ oscilloscope inputs** (`Scope Ch 1` for the NMR receiver output, leaving **`Scope Ch 2` free to digitize $V_{\text{sense}}(t) = I_{\text{grad}}(t) \times 0.10\,\Omega$**), students can directly measure $Q_1 = \int_{\text{P1}} I(t)\,dt$ and $Q_2 = \int_{\text{P2}} I(t)\,dt$ in Python and iteratively trim $\delta_2$ with $10\text{ ns}$ resolution on the AD3 digital pattern generator until $|Q_1 - Q_2| / Q_1 < 0.05\%$.
  2. **Dual Pre-Charged Capacitor Banks ($C_1$ for Pulse 1, $C_2$ for Pulse 2):**
     - Pre-charging two matched $10\text{ mF}$ capacitor banks to the same $V_0$ and triggering `NMOS_1` for Pulse 1 ($\delta_1 = 3.0\text{ ms}$) and `NMOS_2` for Pulse 2 ($\delta_2 = 3.0\text{ ms}$) ensures both pulses start from $V_0$ with identical exponential decay profiles.
  3. **Pre-Charged Capacitor Reservoir ($10\text{--}22\text{ mF}$ at $V_0 = 4.5\text{ V}$) + Op-Amp/NMOS Closed-Loop Current Sink:**
     - Using $C_{\text{bank}}$ as the energy reservoir (drooping from $4.5\text{ V}$ to $\sim 2.8\text{ V}$ across both pulses) while driving the NMOS gate with an op-amp regulating $V_{\text{sense}} = I_{\text{grad}} R_{\text{sense}}$ against an AD3 `AWG 2` rectangular envelope produces flat-top rectangular current pulses ($Q_1 = Q_2$ with $\delta_1 = \delta_2 = 3.0\text{ ms}$) while still completely isolating the main $+12\text{ V}$ supply from multi-amp pulse currents.

---

### 11.3 Alternate Architecture: Pre-Charged Inductor Trapezoidal Pulsed Gradient Driver (`simulate_inductor_trapezoid_gradient.py`)

As an alternative to discharging a pre-charged capacitor, we can place a **large series ballast inductor $L_{\text{ext}} \gg L_{\text{grad}}$** ($1.0\text{--}4.7\text{ mH}$, vs. $L_{\text{grad}} = 0.743\,\mu\text{H}$) in series with the gradient coil inside a **3-state Asymmetric Half-Bridge** (2 MOSFETs + 2 Schottky diodes, or 3 MOSFETs + 1 diode for synchronous zero-voltage freewheeling), simulated in [simulate_inductor_trapezoid_gradient.py](../simulate_inductor_trapezoid_gradient.py), [inductor_trapezoid_gradient_analysis.json](../results/inductor_trapezoid_gradient_analysis.json), and [inductor_trapezoid_gradient_analysis.png](../results/inductor_trapezoid_gradient_analysis.png).

#### 1. 3-State Asymmetric Half-Bridge Operation (Single $+V_{\text{sup}}$ Supply, Automatic Zero-Current Clamping)
```
        +V_sup (+12 V or +5 V, decoupled by local C_bulk)
           |                                    ^
      [ S_TOP (PMOS/NMOS) ]                     | [ D_TOP (Schottky Regeneration Diode) ]
           |                                    |
         node_A -----[ L_ext + L_grad + R_tot ]----- node_B
           |                                           |
      [ S_FW / D_BOT ]                           [ S_BOT (NMOS) ]
           |                                           |
          GND                                    [ R_sense (50 mOhm) ] ---> AD3 Scope Ch 2
                                                       |
                                                      GND
```
Every gradient pulse executes three deterministic states controlled **purely by two digital gate signals** from the AD3 pattern generator ($100\text{ MHz}$ / $10\text{ ns}$ timing resolution):
1. **State 1 — Pre-Charge / Ramp-Up ($0 \le t < t_{\text{ramp}}$, $S_{\text{TOP}} = \text{ON}, S_{\text{BOT}} = \text{ON}, S_{\text{FW}} = \text{OFF}$):**
   - Applies $V_{AB} = +V_{\text{sup}}$ across $L_{\text{tot}} = L_{\text{ext}} + L_{\text{grad}}$.
   - Current ramps up at $\frac{dI}{dt} = \frac{V_{\text{sup}} - I R_{\text{tot}}}{L_{\text{tot}}}$ to a peak current $I_{\text{peak}}$ set **purely by the programmable ramp-up duration $t_{\text{ramp}}$**:
     $$I_{\text{peak}}(t_{\text{ramp}}) = \frac{V_{\text{sup}}}{R_{\text{tot}}}\left(1 - e^{-t_{\text{ramp}} / \tau_{LR}}\right) \approx \frac{V_{\text{sup}}}{L_{\text{tot}}}\, t_{\text{ramp}}, \qquad \tau_{LR} = \frac{L_{\text{tot}}}{R_{\text{tot}}}$$
2. **State 2 — Zero-Voltage Plateau ($t_{\text{ramp}} \le t < t_{\text{ramp}} + t_{\text{flat}}$, $S_{\text{TOP}} = \text{OFF}, S_{\text{BOT}} = \text{ON}, S_{\text{FW}} = \text{ON}$):**
   - Applies $V_{AB} = 0\text{ V}$ (synchronous active freewheeling through $S_{\text{FW}}$ and $S_{\text{BOT}}$).
   - Current glides across the plateau with time constant $\tau_{LR} = L_{\text{tot}} / R_{\text{tot}}$: $I(t) = I_{\text{peak}} e^{-(t - t_{\text{ramp}}) / \tau_{LR}}$.
   - *(Optional Flat-Top Mode:* Applying $V_{\text{hold}} = I_{\text{peak}} R_{\text{tot}}$ or a fixed PWM duty cycle $D_{\text{hold}} = I_{\text{peak}} R_{\text{tot}} / V_{\text{sup}}$ on $S_{\text{TOP}}$ during $t_{\text{flat}}$ cancels the $I R_{\text{tot}}$ resistive drop and produces a **zero-droop flat-top trapezoid**!)
3. **State 3 — Reverse-Voltage Regenerative Discharge ($t \ge t_{\text{ramp}} + t_{\text{flat}}$, all switches $\text{OFF}$):**
   - Turning OFF $S_{\text{BOT}}$ and $S_{\text{FW}}$ forces the inductor current to flow from `GND` $\to D_{\text{BOT}} \to L_{\text{tot}} \to D_{\text{TOP}} \to +V_{\text{sup}}$, automatically applying **$V_{AB} = -(V_{\text{sup}} + 2 V_D) \approx -12.7\text{ V}$** and regenerating the stored magnetic energy $\frac{1}{2} L_{\text{tot}} I^2$ back into the $+V_{\text{sup}}$ bulk capacitor!
   - The current ramps down rapidly at $\frac{dI}{dt} = -\frac{V_{\text{sup}} + 2 V_D + I R_{\text{tot}}}{L_{\text{tot}}}$ in time $t_{\text{down}} < t_{\text{ramp}}$, and **the instant $I(t)$ reaches $0\text{ A}$, diodes $D_{\text{BOT}}$ and $D_{\text{TOP}}$ automatically reverse-bias and commute OFF**, clamping $I(t) = 0\text{ A}$ with zero negative overshoot and no critical turn-off timing required!

> [!IMPORTANT]
> **Why the Pre-Charged Inductor Trapezoidal Driver Inherently Guarantees $Q_1 = Q_2$ ($100.0\%$ Spin-Echo Refocusing):**
> Unlike a single pre-charged capacitor—which starts Pulse 2 at a depleted voltage $V_1 < V_0$ unless recharged or pulse-width stretched—the series inductor **completely discharges to $I = 0\text{ A}$ at the end of Pulse 1** (returning its magnetic energy to the supply capacitor). Consequently, **Pulse 1 and Pulse 2 start from identical initial conditions ($I(0) = 0\text{ A}$) and identical supply voltage $+V_{\text{sup}}$**. Driving Pulse 1 and Pulse 2 with the exact same digital timing $(t_{\text{ramp}}, t_{\text{flat}})$ automatically produces **identical trapezoidal pulses ($|Q_1 - Q_2| < 10^{-6}\text{ mA}\cdot\text{s}$, $100.000\%$ macroscopic spin-echo coherence in LTspice `.tran`)**!

![Switched-Inductor Trapezoidal Gradient Driver LTspice Waveforms, Bridge Voltage & Phase Refocusing, and Water Diffusion Attenuation vs. Digital Ramp Time t_ramp](../results/inductor_trapezoid_gradient_analysis.png)

---

#### 2. Idealized Low-DCR Inductor Sweep ($L_{\text{ext}}$): Trade-Off Between Plateau Droop ($\tau_{LR} = L/R$) and Ramp Speed ($dI/dt = V/L$)
> **Note on Real Bobbin Inductor DCR & Saturation Limits:** The initial parametric sweep below assumes idealized low-DCR toroidal inductors ($R_{L,\text{ext}} = 60\text{--}350\text{ m}\Omega$, $I_{\text{sat}} \ge 4.5\text{ A}$). In **Section 11.5** below, we evaluate the actual commercial **Murata 1400 Series Bobbin Inductors** (kmp_1400.pdf) with their exact datasheet DC resistances ($R_{\text{DC,max}}$) and maximum saturation current limits ($I_{\text{DC,max}}$), showing why high-inductance bobbin parts ($L \ge 2.2\text{ mH}$, such as `1422514C` with $I_{\text{DC,max}} = 1.4\text{ A}, R_{\text{DC}} = 0.622\,\Omega$) saturate far too early, and why the optimal Murata 1400 Series choice is a medium-inductance, large-core part (**`1447440C` $470\,\mu\text{H}, 4.0\text{ A}, 0.125\,\Omega$** or **`1430450C` $300\,\mu\text{H}, 5.0\text{ A}, 0.080\,\Omega$**) operated with active plateau hold.

With $R_{\text{base}} = R_{\text{grad}}\,(484.6\text{ m}\Omega) + R_{\text{sense}}\,(50\text{ m}\Omega) + R_{\text{sw+leads}}\,(65.4\text{ m}\Omega) = 0.600\,\Omega$ plus an idealized inductor resistance $R_{L,\text{ext}}$, sweeping $L_{\text{ext}}$ for a plateau duration $t_{\text{flat}} = 2.0\text{ ms}$ ($\Delta = 15.0\text{ ms}$) yields:

| Ballast Inductor $L_{\text{ext}}$ (Idealized Low-DCR Toroid, $I_{\text{sat}} \ge 4.5\text{ A}$) | $R_{L,\text{ext}}$ ($\text{m}\Omega$) | Total Loop $R_{\text{tot}}$ ($\Omega$) | **Time Constant $\tau_{LR} = L_{\text{tot}}/R_{\text{tot}}$** | **$0\text{ V}$ Plateau Droop in $t_{\text{flat}}=2\text{ ms}$** | **$t_{\text{ramp}}$ for $50\%$ Water Atten. ($V_{\text{sup}}=12\text{ V}$)** | **$I_{\text{peak}}$ ($t_{\text{down}}$) for $50\%$ Water Atten.** | **$t_{\text{ramp}}$ for $90\%$ Water Atten. ($V_{\text{sup}}=12\text{ V}$)** | **$I_{\text{peak}}$ ($t_{\text{down}}$) for $90\%$ Water Atten.** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **$0.47\text{ mH}$** (Idealized Low-DCR) | $60\text{ m}\Omega$ | $0.660\,\Omega$ | $0.71\text{ ms}$ | $93.9\%$ *(too fast)* | $0.35\text{ ms}$ | $7.06\text{ A}$ ($0.02\text{ ms}$) | — | — |
| **$1.00\text{ mH}$** (Idealized Low-DCR) | $90\text{ m}\Omega$ | $0.690\,\Omega$ | $1.45\text{ ms}$ | $74.8\%$ | $0.44\text{ ms}$ | $4.59\text{ A}$ ($0.09\text{ ms}$) | $0.80\text{ ms}$ | $7.39\text{ A}$ ($0.14\text{ ms}$) |
| **$2.20\text{ mH}$** (Idealized Low-DCR Powder Toroid) | **$140\text{ m}\Omega$** | **$0.740\,\Omega$** | **$2.97\text{ ms}$** | **$49.0\%$** *($0\%$ w/ hold)* | **$0.67\text{ ms}$** *($1.45\text{ ms}$ at $5\text{ V}$)* | **$3.27\text{ A}$ ($0.28\text{ ms}$)** | **$1.14\text{ ms}$** *($2.44\text{ ms}$ at $5\text{ V}$)* | **$5.17\text{ A}$ ($0.43\text{ ms}$)** |
| **$4.70\text{ mH}$** (Idealized High-Flux Toroid) | **$220\text{ m}\Omega$** | **$0.820\,\Omega$** | **$5.73\text{ ms}$** | **$29.5\%$** *($0\%$ w/ hold)* | **$1.08\text{ ms}$** *($2.20\text{ ms}$ at $5\text{ V}$)* | **$2.51\text{ A}$ ($0.62\text{ ms}$)** | **$1.76\text{ ms}$** | **$3.86\text{ A}$ ($0.93\text{ ms}$)** |
| **$10.00\text{ mH}$** (Idealized Large Toroid) | $350\text{ m}\Omega$ | $0.950\,\Omega$ | $10.53\text{ ms}$ | $17.3\%$ | $1.75\text{ ms}$ | $1.94\text{ A}$ ($1.19\text{ ms}$) | $2.75\text{ ms}$ | $2.90\text{ A}$ ($1.74\text{ ms}$) |

- **Magnetic Placement Note:** Because any $\text{mH}$-range power inductor uses a ferromagnetic core (ferrite / powdered iron), it **must be located on Board 2 (the Transceiver PCB, outside the Halbach magnet bore)** so the Halbach stray field does not saturate its core and its core does not perturb $B_0$.

---

#### 3. Head-to-Head Comparison: Pre-Charged Capacitor vs. Pre-Charged Inductor Trapezoidal Driver

| Design Attribute | **Option 1: Pre-Charged Capacitor Driver ($C_{\text{bank}} = 10\text{--}22\text{ mF}$)** | **Option 2: Pre-Charged Inductor Trapezoidal Driver ($L_{\text{ext}} = 0.3\text{--}2.2\text{ mH}$)** |
| :--- | :--- | :--- |
| **Pulse Shape $I(t)$** | Fast step rise ($2.3\,\mu\text{s}$), exponential decay $I_0 e^{-t/\tau_{RC}}$, fast turn-off ($0.15\,\mu\text{s}$) | Trapezoidal: linear/exponential ramp-up ($t_{\text{ramp}}$), plateau ($t_{\text{flat}}$), linear ramp-down ($t_{\text{down}}$) |
| **How Gradient Amplitude ($b$-value) is Swept** | **Analog voltage $V_0$:** Requires a programmable DAC/regulator to pre-charge $C_{\text{bank}}$ to different $V_0 \in [0, 3.5\text{ V}]$ before each scan | **Digital Timing ($t_{\text{ramp}}, t_{\text{flat}}$ or PWM Duty Cycle $D$):** Fixed $+12\text{ V}$ rail; AD3 digital pattern generator controls pulse timing and/or PWM hold! |
| **Pulse 1 vs. Pulse 2 Symmetry ($Q_1 = Q_2$)** | **Asymmetric on a single cap** ($V_{\text{cap}}$ droops after Pulse 1 $\implies 35\%$ area error unless $\delta_2$ is stretched to $5.36\text{ ms}$ or a dual-cap bank is used) | **Inherently $100.0\%$ Symmetric ($Q_1 \equiv Q_2$):** Inductor discharges completely to $0\text{ A}$ after Pulse 1; Pulse 2 has identical $t_{\text{ramp}}, t_{\text{flat}}, t_{\text{down}}$! |
| **Turn-Off / Zero-Current Clamping** | Simple NMOS turn-off + flyback clamp diode ($E_{\text{mag}} = 3.3\,\mu\text{J}$ is tiny) | **Automatic via Asymmetric Half-Bridge / Q3 Mode:** Turning off all switches routes $I(t)$ back into $+V_{\text{sup}}$ and stops dead at $I = 0\text{ A}$ |
| **Energy Recovery & Supply Isolation** | Energy $\frac{1}{2} C (V_0^2 - V_{\text{end}}^2)$ is dissipated as $I^2 R$ heat in the loop ($R_{\text{tot}} = 0.70\,\Omega$) | Magnetic energy $\frac{1}{2} L_{\text{tot}} I_{\text{end}}^2$ is **regenerated back into the $+V_{\text{sup}}$ bulk capacitor** during $t_{\text{down}}$ |
| **Flat-Top Capability** | Requires adding an op-amp linear current regulator loop in series with $C_{\text{bank}}$ | Pulse `HSin_A` with fixed PWM duty cycle $D_{\text{hold}} = I_{\text{peak}} R_{\text{tot}} / V_{\text{sup}}$ ($\sim 20\%$) or use a low $V_{\text{IN}} = 2.5\text{--}3.0\text{ V}$ power rail during $t_{\text{flat}}$ |

---

### 11.4 Dual-`EPC2152` Monolithic eGaN Full-Bridge Implementation & LTspice Verification (`simulate_epc2152_gradient_ltspice.py`)

To realize the switched-inductor trapezoidal driver with minimal board area and component count, two **Efficient Power Conversion `EPC2152` ($80\text{ V}$, $15\text{ A}$ ePower™ Stage monolithic eGaN half-bridge ICs)** (EPC2152_datasheet.pdf) can be arranged as a **Full H-Bridge** (`XU1` driving `SW_A`, `XU2` driving `SW_B` across the series $L_{\text{ext}} + L_{\text{grad}} + R_{\text{sense}}$ load). We downloaded the official EPC LTspice behavioral model (EPC2152_model.net) and simulated the complete dual-`EPC2152` bridge in [simulate_epc2152_gradient_ltspice.py](../simulate_epc2152_gradient_ltspice.py), saving results to [epc2152_gradient_ltspice_analysis.json](../results/epc2152_gradient_ltspice_analysis.json) and [epc2152_gradient_ltspice_analysis.png](../results/epc2152_gradient_ltspice_analysis.png).

#### 1. Why the Dual-`EPC2152` Full-Bridge is Ideal for the Pulsed Gradient Driver
- **Complete Monolithic Integration ($2.59\text{ mm} \times 3.85\text{ mm}$ per IC):** Each `EPC2152` integrates a $10\text{ m}\Omega$ high-side eGaN FET, a $10\text{ m}\Omega$ low-side eGaN FET, $3.3\text{ V}/5\text{ V}$ CMOS input logic buffers (`HSin`, `LSin`) with cross-conduction anti-shoot-through lockout (`ATLock`), high-side level shifter, UVLO protection (`POR_1`, `POR_2`), and an **internal synchronous bootstrap FET (`CBoot`)** that automatically recharges $C_{\text{BOOT}}$ from $V_{\text{DD}} = +12\text{ V}$ whenever the low-side FET is ON.
- **Direct $+12\text{ V}$ Rail Compatibility & Ultra-Low Conduction Loss:** Both `VDD` ($12\text{ V}$ nominal gate-drive bias) and `VIN` ($0\text{--}60\text{ V}$ power bus) run directly off our $+12\text{ V}$ battery rail (or `VIN` can be powered from a dedicated low-voltage $2.5\text{--}3.5\text{ V}$ supply while `VDD = +12 V`), and the two conducting FETs (`U1_HS + U2_LS` during ramp-up, or `U1_LS + U2_LS` during $0\text{ V}$ freewheeling) add only **$10\text{ m}\Omega + 10\text{ m}\Omega = 20\text{ m}\Omega$** to the loop!
- **Zero External Diodes Required (Intrinsic eGaN 3rd-Quadrant Reverse Conduction):**
  - Unlike silicon MOSFETs (which have slow body diodes with reverse-recovery charge $Q_{rr}$), eGaN FETs conduct in the **3rd quadrant** (`SW (Q3 Mode)` in EPC2152_datasheet.pdf p. 3–4, `VHS_DS_Clamp = -2.0 V` typ) with **zero reverse recovery ($Q_{rr} = 0$)** whenever both `HSin = 0` and `LSin = 0`!
  - Consequently, at the end of the plateau ($t = t_{\text{ramp}} + t_{\text{flat}}$), simply commanding **all logic inputs LOW (`HSin_A = LSin_A = HSin_B = LSin_B = 0`)** causes the inductor current to automatically commute through `U1_LS` ($V_{\text{SW\_A}} \approx -1.6\text{ V}$) and `U2_HS` ($V_{\text{SW\_B}} \approx +13.7\text{ V}$) in 3rd-quadrant mode back into $+V_{\text{IN}}$, applying **$V_{AB} = -15.3\text{ V}$** and **automatically extinguishing at $I(t) = 0.00\text{ A}$**!
- **Bipolar Gradient Capability (`+G` and `-G`):** Because both legs (`XU1` and `XU2`) are identical active half-bridges, swapping the logic signals between `XU1` and `XU2` immediately reverses the gradient polarity ($-G$) for bipolar diffusion or eddy-current-compensated pulse sequences.

#### 2. Four-State Digital Control Sequence & Critical Hardware Design Insights from `EPC2152_model.net`

| Driver State | Interval Duration | `XU1` Left (`HSin_A`, `LSin_A`) | `XU2` Right (`HSin_B`, `LSin_B`) | Bridge Voltage $V_{AB} = V_{\text{SW\_A}} - V_{\text{SW\_B}}$ | Physical Action & Bootstrap Status |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **State 0: Idle / Pre-Charge Clamp** | Between pulses | `0`, `1` | `0`, `1` | **$0.00\text{ V}$** ($\text{SW\_A}=\text{SW\_B}=0\text{ V}$) | Clamps coil to GND ($I = 0\text{ A}$); **charges both $C_{\text{BOOT\_A}}, C_{\text{BOOT\_B}}$ to $+12.0\text{ V}$** |
| **State 1: Inductor Ramp-Up (`+G`)** | $t_{\text{ramp}}$ ($0\text{--}1.8\text{ ms}$) | `1`, `0` | `0`, `1` | **$+11.94\text{ V}$** | Ramps $I(t)$ to $I_{\text{peak}}$; $C_{\text{BOOT\_A}}$ supplies `U1_HS` ($8\text{ mA}$ $I_{\text{BOOT\_Q}}$) |
| **State 2A: $0\text{ V}$ Synchronous Plateau** | $t_{\text{flat}}$ ($2.0\text{ ms}$) | `0`, `1` | `0`, `1` | **$-0.04\text{ V}$** ($20\text{ m}\Omega$ sync) | Zero-voltage freewheel ($I$ glides with $\tau_{LR}$); **recharges $C_{\text{BOOT\_A}}$ to $+12.0\text{ V}$!** |
| **State 2B: Flat-Top PWM Plateau** *(opt.)* | $t_{\text{flat}}$ ($2.0\text{ ms}$) | $100\text{--}250\text{ kHz}$ PWM | `0`, `1` | **$+I_{\text{peak}} R_{\text{tot}}$ avg** | Cancels $I R_{\text{tot}}$ drop ($0.0\%$ droop, flat $I_{\text{peak}}$); recharges $C_{\text{BOOT\_A}}$ each PWM cycle |
| **State 3: Q3 Regenerative Discharge** | $t_{\text{q3\_win}}$ ($0.15\text{--}0.45\text{ ms}$) | `0`, `0` | `0`, `0` | **$-15.28\text{ V} \to 0\text{ V}$** | `U1_LS` & `U2_HS` conduct in Q3 into $+12\text{ V}$; **auto-stops at $I = 0.00\text{ A}$**! |

Running the genuine `EPC2152_model.net` subcircuit in LTspice revealed **two essential hardware design rules** (shown in [epc2152_gradient_ltspice_analysis.png](../results/epc2152_gradient_ltspice_analysis.png)):
1. **Bootstrap Capacitor Sizing ($C_{\text{BOOT}} = 4.7\,\mu\text{F}\text{--}10\,\mu\text{F}$, NOT $100\text{ nF}$!):**
   - The `EPC2152` datasheet evaluation board (designed for $1\text{ MHz}$ PWM where the high-side FET is ON for $< 1\,\mu\text{s}$) uses $C_{\text{BOOT}} = 100\text{ nF}$.
   - However, the internal high-side floating driver draws a quiescent current $I_{\text{BOOT\_Q}} \approx 8\text{--}9\text{ mA}$ (`RR1 Vboot SW R=1.5k` in `HS_SCur` of `EPC2152_model.net`, datasheet p. 4 `IBOOT_Q = 9 mA` typ), and `POR_2` enforces a high-side UVLO trip at $V_{\text{BOOT}} - V_{\text{SW}} = 6.7\text{ V}$ ($6.25\text{ V}$ in datasheet).
   - As shown by the red/gray dashed curves in Panels (a) and (c), if $C_{\text{BOOT}} = 100\text{ nF}$ is used during a continuous $0.61\text{ ms}$ ramp-up, $V_{\text{BOOT\_A}} - V_{\text{SW\_A}}$ collapses from $12.0\text{ V}$ to **$6.7\text{ V}$ in just $67\,\mu\text{s}$**, tripping UVLO and aborting the ramp at $0.47\text{ A}$!
   - Sizing **$C_{\text{BOOT\_A}} = C_{\text{BOOT\_B}} = \mathbf{4.7\,\mu\text{F}}$** ($0805$ X7R ceramic) limits the voltage droop over the entire $0.61\text{ ms}$ ramp to just **$1.02\text{ V}$** ($V_{\text{BOOT\_A}} - V_{\text{SW\_A}} \ge \mathbf{10.98\text{ V}}$), and during State 2 ($0\text{ V}$ plateau with `LS_A = 1` or each cycle of PWM hold), the internal synchronous bootstrap FET immediately recharges $C_{\text{BOOT\_A}}$ back to $12.00\text{ V}$!
2. **Return to Ground-Clamped Idle (`LSin_A = 1, LSin_B = 1`) + $RC$ Snubber After State 3:**
   - Once $I(t)$ reaches $0\text{ A}$ during State 3, the output capacitance $C_{\text{OSS}} \approx 400\text{ pF}$ of the floating `SW_B` node is left charged at $+13.7\text{ V}$ in series with $L_{\text{ext}}$.
   - Adding a small **$100\,\Omega + 2.2\text{ nF}$ $RC$ snubber** from `SW_B` to `GND` and **re-asserting `LSin_A = 1, LSin_B = 1`** after the Q3 discharge window clamps both `SW_A` and `SW_B` solidly to $0.00\text{ V}$ and keeps both bootstrap capacitors continuously charged at $+12.0\text{ V}$ between pulses.

| `EPC2152_model.net` Simulation Case ($L_{\text{ext}} = 2.2\text{ mH}$, $t_{\text{ramp}} = 0.607\text{ ms}$, $t_{\text{flat}} = 2.0\text{ ms}$) | $C_{\text{BOOT}}$ | Pulse 1 Peak $I_{\text{peak,1}}$ | Pulse 2 Peak $I_{\text{peak,2}}$ | Min $V_{\text{BOOT\_A}} - V_{\text{SW\_A}}$ | Pulse 1 Charge $Q_1$ ($\text{mA}\cdot\text{s}$) | Residual $\Delta Q = Q_1 - Q_2$ | **Macroscopic Spin-Echo Coherence** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Dual `EPC2152`: $0\text{ V}$ Freewheel + Auto Q3 Discharge** | **$4.7\,\mu\text{F}$** | **$3.000\text{ A}$** | **$3.000\text{ A}$** | **$10.98\text{ V}$** *(no UVLO)* | **$5.4927\text{ mA}\cdot\text{s}$** | **$0.15\,\mu\text{A}\cdot\text{s}$** ($0.003\%$) | **$99.999\%$** |
| **2. Dual `EPC2152`: $100\text{ kHz}$ PWM Flat-Top Hold ($D = 18.3\%$)** | **$4.7\,\mu\text{F}$** | **$3.008\text{ A}$** | **$3.009\text{ A}$** | **$10.98\text{ V}$** *(no UVLO)* | **$7.5381\text{ mA}\cdot\text{s}$** | **$-2.09\,\mu\text{A}\cdot\text{s}$** ($0.028\%$) | **$99.863\%$** |
| **3. Undersized Bootstrap Cap ($C_{\text{BOOT}} = 100\text{ nF}$)** | $100\text{ nF}$ | $0.467\text{ A}$ *(aborts!)* | $0.467\text{ A}$ *(aborts!)* | $0.21\text{ V}$ *(trips $6.7\text{ V}$ UVLO at $67\,\mu\text{s}$!)* | $0.3073\text{ mA}\cdot\text{s}$ | $0.002\,\mu\text{A}\cdot\text{s}$ | *(Pulse aborted by UVLO)* |

![LTspice Simulation of Dual-EPC2152 Full-Bridge Trapezoidal Gradient Driver using EPC2152_model.net](../results/epc2152_gradient_ltspice_analysis.png)

---

### 11.5 Real-World Ballast Inductor Selection — Murata 1400 Series DCR, Core Saturation Energy Limits, and Operating Mode Trade-Offs (`analyze_murata_1400_inductors.py`)

In Section 11.3, our initial parametric sweep assumed optimistic DC resistances ($R_L = 140\text{ m}\Omega$ at $2.2\text{ mH}$) and ignored core saturation current limits ($I_{\text{DC,max}}$). To make a rigorous engineering choice using off-the-shelf inductors, we extracted the **complete 31-part catalog of Murata 1400 Series Bobbin Inductors** from kmp_1400.pdf ($L = 27\,\mu\text{H}$ to $10\text{ mH}$) and simulated every candidate in [analyze_murata_1400_inductors.py](../analyze_murata_1400_inductors.py) (including full `EPC2152_model.net` LTspice verification), saving results to [murata_1400_inductor_analysis.json](../results/murata_1400_inductor_analysis.json) and [murata_1400_inductor_analysis.png](../results/murata_1400_inductor_analysis.png).

#### 1. Fundamental Bobbin-Core Scaling Laws in the Murata 1400 Series (`kmp_1400.pdf`)
Footnote 1 of kmp_1400.pdf specifies: *"Maximum DC current occurs when either the inductance falls to 60% of its nominal value or when its temperature rise reaches 50°C, whichever is sooner."* The Murata 1400 Series spans two physical ferrite bobbin sizes:
- **Standard Core ($\varnothing 25.0\text{--}27.0\text{ mm} \times 14.0\text{--}18.5\text{ mm}$ height):** Maximum stored magnetic energy before core saturation is **$E_{\text{mag,max}} = \frac{1}{2} L I_{\text{DC,max}}^2 = 1.20\text{--}1.67\text{ mJ}$**, with an intrinsic inductor time constant $\tau_{L,\text{int}} = L / R_{\text{DC,max}} = 1.88\text{--}3.01\text{ ms}$.
- **Large Core ($\varnothing 31.0\text{--}32.4\text{ mm} \times 21.8\text{ mm}$ height, e.g., `1422455C`, `1430450C`, `1447440C`, `1468431C`, `1410524C`, `1422514C`, `1433512C`):** Maximum stored magnetic energy before saturation is **$E_{\text{mag,max}} = \frac{1}{2} L I_{\text{DC,max}}^2 = 2.16\text{--}3.76\text{ mJ}$** (peaking at **$3.76\text{ mJ}$** for `1447440C` and `1430450C`), with an intrinsic inductor time constant **$\tau_{L,\text{int}} = L / R_{\text{DC,max}} = 3.54\text{--}3.76\text{ ms}$**.

Because winding $N$ turns into a fixed bobbin window of magnetic reluctance $\mathcal{R}_{\text{core}}$ and copper cross-section $A_{\text{window}}$ scales as $L = N^2 / \mathcal{R}_{\text{core}}$, $I_{\text{DC,max}} = \Phi_{\text{sat}} \mathcal{R}_{\text{core}} / N \propto L^{-1/2}$, and $R_{\text{DC}} \propto N^2 / A_{\text{window}} \propto L$:
1. **Hard Ceiling on Loop Time Constant ($\tau_{LR} \le 2.39\text{ ms}$):**
   $$\tau_{LR} = \frac{L + L_{\text{grad}}}{R_{\text{base}}\,(0.59\,\Omega) + R_{\text{DC}}(L)} \xrightarrow{L \to \infty} \frac{L}{R_{\text{DC}}(L)} = \tau_{L,\text{int}} \approx 2.8\text{--}3.7\text{ ms}$$
   Increasing $L$ beyond $1\text{--}2.2\text{ mH}$ yields diminishing returns in $\tau_{LR}$ (`1422514C` $2.2\text{ mH}$: $\tau_{LR} = 1.82\text{ ms}$; `1433512C` $3.3\text{ mH}$: $\tau_{LR} = 2.17\text{ ms}$; `1468507C` $6.8\text{ mH}$: $\tau_{LR} = 2.35\text{ ms}$; `1410605C` $10\text{ mH}$: $\tau_{LR} = 2.39\text{ ms}$) because $R_{\text{DC,max}}$ climbs to $0.622\,\Omega$, $0.930\,\Omega$, $2.30\,\Omega$, and $3.60\,\Omega$!
2. **Severe Saturation Current Penalty at High $L$ ($I_{\text{DC,max}} \propto L^{-1/2}$):**
   At $L = 2.2\text{ mH}$ (`1422514C`), $I_{\text{DC,max}}$ is only **$1.4\text{ A}$** (not $3.0\text{ A}$!), and at $3.3\text{ mH}$ (`1433512C`) it drops to **$1.2\text{ A}$**!
3. **Why Pure $0\text{ V}$ Freewheeling Mode Hits an Energy Ceiling with Any Single Murata 1400 Inductor:**
   - During a pure $0\text{ V}$ freewheeling plateau ($V_{AB} = 0\text{ V}$), the power supply is disconnected (`U1_LS + U2_LS` ON), so **all $I^2 R_{\text{tot}}$ Joule heat dissipated in the gradient coil and inductor during the plateau must come out of the inductor's initial stored magnetic energy** $E_{\text{mag,0}} = \frac{1}{2} L I_{\text{peak}}^2 \le \mathbf{3.76\text{ mJ}}$.
   - By contrast, achieving $50\%$ water echo attenuation in $\delta = 3\text{ ms}$ ($\Delta = 15\text{ ms}$) requires $Q \approx 6.15\text{ mA}\cdot\text{s}$ ($I_{\text{avg}} \approx 2.05\text{ A}$), which dissipates $E_{\text{Joule}} = I_{\text{avg}}^2 R_{\text{tot}} \delta \approx \mathbf{9\text{--}12\text{ mJ}}$ of resistive heat—**$3\times$ more energy than any single Murata 1400 core can store before saturating!**
   - Consequently, in pure $0\text{ V}$ freewheeling mode (Mode A, $I_{\text{peak}} = I_{\text{DC,max}}$, $\delta_{\text{tot}} \le 3.0\text{ ms}$), the global maximum pulse area across the entire 31-part Murata 1400 catalog is achieved by **`1447440C` ($470\,\mu\text{H}, 4.0\text{ A}, 0.125\,\Omega$, $E_{\text{mag,max}} = 3.76\text{ mJ}$)** at **$Q_{\max} = 2.81\text{ mA}\cdot\text{s}$** ($2.88\text{ mA}\cdot\text{s}$ in `EPC2152_model.net` LTspice), giving **$13.8\%$ water echo attenuation at $\Delta = 15\text{ ms}$** ($22.2\%$ at $\Delta = 25\text{ ms}$). Meanwhile, the $2.2\text{ mH}$ `1422514C` ($I_{\text{DC,max}} = 1.4\text{ A}$) delivers only **$Q_{\max} = 1.88\text{ mA}\cdot\text{s}$** ($6.4\%$ attenuation at $\Delta = 15\text{ ms}$)!

---

#### 2. Complete Murata 1400 Series Candidate Comparison: Pure $0\text{ V}$ Freewheel (Mode A) vs. Active Plateau Hold (Mode B)

How do we overcome the $3.76\text{ mJ}$ static core energy ceiling while strictly respecting $I_{\text{peak}} \le I_{\text{DC,max}}$ of a single Murata 1400 inductor? Instead of disconnecting the power source during the plateau (Mode A), we **replenish the $I^2 R_{\text{tot}}$ resistive drop during the plateau (Mode B)** using either:
- **Mode B1 ($250\text{ kHz}$ `EPC2152` PWM Flat-Top Hold from $+12\text{ V}$):** After ramping to $I_{\text{target}} \le I_{\text{DC,max}}$ in $t_{\text{ramp}} = 0.12\text{--}0.38\text{ ms}$ at $+12\text{ V}$, pulse `HSin_A` at $f_{\text{PWM}} = 250\text{ kHz}$ with duty cycle $D_{\text{hold}} = I_{\text{target}} R_{\text{tot}} / 12\text{ V} \approx 20\%$. With `1447440C` ($470\,\mu\text{H}$), the $250\text{ kHz}$ triangular ripple is only **$\Delta I_{\text{pp}} = 18.5\text{ mA}_{\text{pp}}$ ($0.46\%$ of $4.0\text{ A}$)**! *(Note: in PGSE, the NMR receiver is completely blanked during the gradient pulses; the spin echo occurs milliseconds after Pulse 2 has returned to $0.00\text{ A}$ and the `EPC2152` bridge is static at GND, so PWM switching during the gradient plateau never overlaps with NMR signal acquisition.)*
- **Mode B2 (Low-Voltage DC Power Rail $V_{\text{IN}} = I_{\text{target}} R_{\text{tot}} \approx 2.5\text{--}2.9\text{ V}$, Zero PWM Switching):** Because `EPC2152` separates its gate-drive supply (`VDD = +12 V`) from its half-bridge power rail (`VIN = 0–60 V`), powering `VIN` from a programmable low-voltage buck/LDO rail ($V_{\text{IN}} \in [0, 3.0\text{ V}]$ buffered by a local capacitor) allows `U1_HS + U2_LS` to stay **statically ON ($100\%$ duty cycle, zero PWM switching!)** throughout the pulse. The current rises smoothly with time constant $\tau_{LR} = 0.66\text{ ms}$ (`1447440C`) and asymptotically approaches $I_{\text{flat}} = V_{\text{IN}} / R_{\text{tot}} \le I_{\text{DC,max}}$ without ever being able to exceed saturation, and then discharges rapidly at the end of the pulse via Q3 mode!

| Murata 1400 Part Number (`kmp_1400.pdf`) | $L_{\text{nom}}$ ($\mu\text{H}$) | **$I_{\text{DC,max}}$ ($\text{A}$)** | **$R_{\text{DC,max}}$ ($\Omega$)** | Core Size ($\varnothing \times H\text{ mm}$) | Max Core Energy $E_{\text{mag,max}}$ | Loop $R_{\text{tot}}$ ($\Omega$) | **Loop $\tau_{LR} = L_{\text{tot}}/R_{\text{tot}}$** | **Mode A ($0\text{ V}$ Freewheel at $I_{\max}$): Max $Q_1$ & Water Atten. ($\Delta=15\text{ ms}$)** | **Mode B (Active Hold at $I_{\max}$, $t_{\text{flat}}=2.5\text{ ms}$): $Q_1$, Ripple $\Delta I_{\text{pp}}$ ($250\text{ kHz}$), & Water Atten. ($\Delta=15\text{ ms}$)** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `1410475C` | $100\,\mu\text{H}$ | $7.5\text{ A}$ | $0.028\,\Omega$ | $25\times 15$ (Std) | $2.81\text{ mJ}$ | $0.618\,\Omega$ | $0.163\text{ ms}$ | $1.55\text{ mA}\cdot\text{s}$ ($4.4\%$) | $19.27\text{ mA}\cdot\text{s}$, $142\text{ mA}_{\text{pp}}$ (**$99.8\%$** atten) |
| `1415465C` | $150\,\mu\text{H}$ | $6.5\text{ A}$ | $0.039\,\Omega$ | $31\times 22$ (Lrg) | $3.17\text{ mJ}$ | $0.629\,\Omega$ | $0.240\text{ ms}$ | $1.91\text{ mA}\cdot\text{s}$ ($6.6\%$) | $16.82\text{ mA}\cdot\text{s}$, $98.9\text{ mA}_{\text{pp}}$ (**$99.2\%$** atten) |
| **`1422455C`** *(actual $220\,\mu\text{H}$)* | **$220\,\mu\text{H}$** | **$5.5\text{ A}$** | **$0.066\,\Omega$** | **$31\times 22$ (Lrg)** | **$3.33\text{ mJ}$** | **$0.656\,\Omega$** | **$0.337\text{ ms}$** | $2.19\text{ mA}\cdot\text{s}$ ($8.6\%$) | **$14.34\text{ mA}\cdot\text{s}$**, $69.3\text{ mA}_{\text{pp}}$ (**$97.7\%$** atten; $50\%$ at $2.33\text{ A}$) |
| **`1430450C`** *(Top High-$I$ Pick)* | **$300\,\mu\text{H}$** | **$5.0\text{ A}$** | **$0.080\,\Omega$** | **$31\times 22$ (Lrg)** | **$3.75\text{ mJ}$** | **$0.670\,\Omega$** | **$0.449\text{ ms}$** | $2.51\text{ mA}\cdot\text{s}$ ($11.2\%$) | **$13.15\text{ mA}\cdot\text{s}$**, $48.7\text{ mA}_{\text{pp}}$ (**$95.8\%$** atten; $50\%$ at $2.32\text{ A}$) |
| **`1433445C`** | **$330\,\mu\text{H}$** | **$4.5\text{ A}$** | **$0.091\,\Omega$** | **$31\times 22$ (Lrg)** | **$3.34\text{ mJ}$** | **$0.681\,\Omega$** | **$0.486\text{ ms}$** | $2.40\text{ mA}\cdot\text{s}$ ($10.2\%$) | **$11.86\text{ mA}\cdot\text{s}$**, $41.4\text{ mA}_{\text{pp}}$ (**$92.5\%$** atten; $50\%$ at $2.31\text{ A}$) |
| **`1447440C` (Optimal Overall)** | **$470\,\mu\text{H}$** | **$4.0\text{ A}$** | **$0.125\,\Omega$** | **$31\times 22$ (Lrg)** | **$3.76\text{ mJ}$** | **$0.715\,\Omega$** | **$0.658\text{ ms}$** | **$2.81\text{ mA}\cdot\text{s}$ ($13.8\%$)** *(Best Mode A)* | **$10.67\text{ mA}\cdot\text{s}$**, **$18.5\text{ mA}_{\text{pp}}$** (**$87.3\%$** atten; $50\%$ at $2.29\text{ A}$) |
| **`1468431C`** | **$680\,\mu\text{H}$** | **$3.1\text{ A}$** | **$0.173\,\Omega$** | **$31\times 22$ (Lrg)** | **$3.27\text{ mJ}$** | **$0.763\,\Omega$** | **$0.892\text{ ms}$** | $2.73\text{ mA}\cdot\text{s}$ ($13.1\%$) | **$8.34\text{ mA}\cdot\text{s}$**, $19.9\text{ mA}_{\text{pp}}$ (**$71.1\%$** atten; $50\%$ at $2.28\text{ A}$) |
| **`1410524C`** | **$1000\,\mu\text{H}$** | **$2.4\text{ A}$** | **$0.277\,\Omega$** | **$31\times 22$ (Lrg)** | **$2.88\text{ mJ}$** | **$0.867\,\Omega$** | **$1.155\text{ ms}$** | $2.51\text{ mA}\cdot\text{s}$ ($11.2\%$) | **$6.51\text{ mA}\cdot\text{s}$**, $12.2\text{ mA}_{\text{pp}}$ (**$53.5\%$** atten; $50\%$ at $2.28\text{ A}$) |
| `1415516C` | $1500\,\mu\text{H}$ | $1.6\text{ A}$ | $0.491\,\Omega$ | $26\times 15$ (Std) | $1.92\text{ mJ}$ | $1.081\,\Omega$ | $1.388\text{ ms}$ | $1.87\text{ mA}\cdot\text{s}$ ($6.4\%$) | $4.33\text{ mA}\cdot\text{s}$, $6.3\text{ mA}_{\text{pp}}$ ($28.4\%$ atten — *saturates above $1.6\text{ A}$!*) |
| **`1422514C`** *(actual $2.2\text{ mH}$)* | **$2200\,\mu\text{H}$** | **$1.4\text{ A}$** | **$0.622\,\Omega$** | **$31\times 22$ (Lrg)** | **$2.16\text{ mJ}$** | **$1.212\,\Omega$** | **$1.815\text{ ms}$** | $1.88\text{ mA}\cdot\text{s}$ ($6.4\%$) | $3.88\text{ mA}\cdot\text{s}$, $4.1\text{ mA}_{\text{pp}}$ ($23.4\%$ atten — *saturates above $1.4\text{ A}$!*) |
| `1433512C` | $3300\,\mu\text{H}$ | $1.2\text{ A}$ | $0.930\,\Omega$ | $32\times 22$ (Lrg) | $2.38\text{ mJ}$ | $1.520\,\Omega$ | $2.172\text{ ms}$ | $1.74\text{ mA}\cdot\text{s}$ ($5.5\%$) | $3.39\text{ mA}\cdot\text{s}$, $2.7\text{ mA}_{\text{pp}}$ ($18.5\%$ atten — *saturates above $1.2\text{ A}$!*) |
| `1447509C` | $4700\,\mu\text{H}$ | $0.9\text{ A}$ | $1.620\,\Omega$ | $26\times 19$ (Std) | $1.90\text{ mJ}$ | $2.210\,\Omega$ | $2.127\text{ ms}$ | $1.30\text{ mA}\cdot\text{s}$ ($3.1\%$) | $2.58\text{ mA}\cdot\text{s}$, $1.7\text{ mA}_{\text{pp}}$ ($11.2\%$ atten — *saturates above $0.9\text{ A}$!*) |
| `1468507C` | $6800\,\mu\text{H}$ | $0.7\text{ A}$ | $2.300\,\Omega$ | $27\times 19$ (Std) | $1.67\text{ mJ}$ | $2.890\,\Omega$ | $2.353\text{ ms}$ | $1.05\text{ mA}\cdot\text{s}$ ($2.0\%$) | $2.05\text{ mA}\cdot\text{s}$, $1.1\text{ mA}_{\text{pp}}$ ($7.2\%$ atten — *saturates above $0.7\text{ A}$!*) |
| `1410605C` | $10000\,\mu\text{H}$ | $0.5\text{ A}$ | $3.600\,\Omega$ | $26\times 19$ (Std) | $1.25\text{ mJ}$ | $4.190\,\Omega$ | $2.387\text{ ms}$ | $0.75\text{ mA}\cdot\text{s}$ ($1.0\%$) | $1.49\text{ mA}\cdot\text{s}$, $0.6\text{ mA}_{\text{pp}}$ ($3.9\%$ atten — *saturates above $0.5\text{ A}$!*) |

---

#### 3. Exact LTspice Verification (`EPC2152_model.net`) of the Top Murata 1400 Series Inductors

We simulated four representative Murata 1400 configurations in LTspice using the official `EPC2152_model.net` full-bridge ([murata_1400_inductor_analysis.png](../results/murata_1400_inductor_analysis.png), Panels (e) and (f)):

| LTspice `EPC2152_model.net` Case | Murata 1400 Part | $L_{\text{nom}}$, $I_{\text{DC,max}}$, $R_{\text{DC,max}}$ | Operating Mode | $t_{\text{ramp}}$ / $t_{\text{flat}}$ | Simulated $I_{\text{peak}}$ ($\le I_{\text{DC,max}}$) | Pulse Charge $Q_1$ ($\text{mA}\cdot\text{s}$) | **Water Echo $E/E_0$ ($\Delta=15\text{ ms}$)** | **Water Echo $E/E_0$ ($\Delta=25\text{ ms}$)** |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| **Case 1 (High-$L$ $0\text{ V}$ Freewheel)** | **`1422514C`** | $2.2\text{ mH}$, $1.4\text{ A}$, $0.622\,\Omega$ | Mode A ($0\text{ V}$ freewheel) | $0.278\text{ ms}$ / $2.50\text{ ms}$ | $1.391\text{ A}$ ($\le 1.4\text{ A}$) | $1.926\text{ mA}\cdot\text{s}$ | $0.9345$ (**$6.5\%$** atten) | $0.8919$ (**$10.8\%$** atten) |
| **Case 2 (Best $0\text{ V}$ Freewheel)** | **`1447440C`** | $470\,\mu\text{H}$, $4.0\text{ A}$, $0.125\,\Omega$ | Mode A ($0\text{ V}$ freewheel) | $0.179\text{ ms}$ / $2.75\text{ ms}$ | $3.957\text{ A}$ ($\le 4.0\text{ A}$) | $2.878\text{ mA}\cdot\text{s}$ | $0.8595$ (**$14.0\%$** atten) | $0.7746$ (**$22.5\%$** atten) |
| **Case 3 (Optimal Single-Part PWM Hold)** | **`1447440C`** | **$470\,\mu\text{H}$, $4.0\text{ A}$, $0.125\,\Omega$** | **Mode B1 ($250\text{ kHz}$ PWM, $D=20.9\%$)** | **$0.154\text{ ms}$ / $2.50\text{ ms}$** | **$3.510\text{ A}$ ($\le 4.0\text{ A}$)** | **$9.188\text{ mA}\cdot\text{s}$** | **$0.2145$ ($78.5\%$ atten)** *(and **$87.3\%$** at $4.0\text{ A}$)* | **$0.0725$ ($92.7\%$ atten)** |
| **Case 4 ($1\text{ mH}$ PWM Hold)** | **`1410524C`** | $1.0\text{ mH}$, $2.4\text{ A}$, $0.277\,\Omega$ | Mode B1 ($250\text{ kHz}$ PWM, $D=17.3\%$) | $0.221\text{ ms}$ / $2.50\text{ ms}$ | $2.388\text{ A}$ ($\le 2.4\text{ A}$) | $6.430\text{ mA}\cdot\text{s}$ | $0.4701$ (**$53.0\%$** atten) | $0.2768$ (**$72.3\%$** atten) |

#### 4. Final Inductor Recommendation for the Dual-`EPC2152` Gradient Driver
1. **Primary Recommendation — Murata `1447440C` ($470\,\mu\text{H}$, $I_{\text{DC,max}} = 4.0\text{ A}$, $R_{\text{DC,max}} = 0.125\,\Omega$, $E_{\text{mag,max}} = 3.76\text{ mJ}$):**
   - Stores the **highest magnetic energy ($3.76\text{ mJ}$)** in the entire Murata 1400 Series while keeping $R_{\text{DC,max}} = 125\text{ m}\Omega$ ($26\%$ of $R_{\text{grad}}$).
   - **Dual-Mode Flexibility:**
     - In **pure $0\text{ V}$ freewheeling mode (Mode A)**, it delivers the highest single-pulse area of any Murata 1400 part ($Q_1 = 2.88\text{ mA}\cdot\text{s}$, giving $14\%\text{--}28\%$ water echo attenuation for $\Delta = 15\text{--}30\text{ ms}$ with zero plateau switching).
     - In **active plateau hold mode (Mode B1: $250\text{ kHz}$ `EPC2152` PWM at $D \le 23.8\%$, or Mode B2: low-voltage $V_{\text{IN}} \le 2.86\text{ V}$ power rail)**, it ramps from $0\text{ A}$ to $3.5\text{--}4.0\text{ A}$ in just **$154\text{--}179\,\mu\text{s}$**, holds a rock-steady flat top with only **$18.5\text{ mA}_{\text{pp}}$ ($0.46\%$) ripple**, discharges back into $+V_{\text{IN}}$ in **$115\,\mu\text{s}$** via Q3 mode, and achieves up to **$87.3\%$ water echo attenuation at $\Delta = 15\text{ ms}$ ($96.9\%$ at $\Delta = 25\text{ ms}$)** while staying strictly below its $4.0\text{ A}$ saturation rating!
2. **Alternative Higher-Current Option — Murata `1430450C` ($300\,\mu\text{H}$, $I_{\text{DC,max}} = 5.0\text{ A}$, $R_{\text{DC,max}} = 0.080\,\Omega$, $E_{\text{mag,max}} = 3.75\text{ mJ}$):**
   - If even stronger gradients ($G_{\max} = 445\text{ mT/m}$ at $5.0\text{ A}$, **$95.8\%$ water attenuation at $\Delta = 15\text{ ms}$**) and faster trapezoidal edges ($t_{\text{ramp}} = 142\,\mu\text{s}$, $t_{\text{down}} = 92\,\mu\text{s}$) are desired in active-hold mode, `1430450C` provides $5.0\text{ A}$ saturation headroom and only $80\text{ m}\Omega$ DCR in the same $31\text{ mm} \times 21.8\text{ mm}$ footprint.

![Murata 1400 Series Bobbin Inductor Scaling Laws, Mode A vs Mode B Comparison, and EPC2152 LTspice Waveforms](../results/murata_1400_inductor_analysis.png)

---

### 11.6 Closed-Loop Bang-Bang (Hysteretic) Current-Feedback PWM Controller & Galvanic Isolation Trade-Offs (`simulate_bangbang_gradient_controller.py`)

> [!IMPORTANT]
> **Rev-3 correction (2026-10-19): what was built, and what is built now.**  The simulations below drive the bridge with ideal logic equations and an idealised 10 V/V, 25 ns current sensor.  The AFE as drawn did something else, and could not make a pulse:
>
> - **Gate logic.**  The `74LVC08` gave `HSIN_A = E·K`, `LSIN_A = LSIN_B = E·C`, `HSIN_B = 0` ($E$ = `GRAD_EN`, $C$ = `IDLE_CLAMP`, $K$ = `CMP_OUT`).  A +G pulse needs `LSIN_B = 1`, which also set `LSIN_A`, and $K = 1$ then put both inputs of half-bridge A high: the `EPC2152`'s cross-conduction lockout (datasheet Table 1) turns both FETs off, so the current never ramped, and the bootstrap capacitor never charged because its precharge path is A's low side.  The idle clamp could not happen either (every low side was ANDed with `GRAD_EN`).  **Now:** `HSIN_A = E·K`, `LSIN_A = E·K̄ + Ē·C`, `LSIN_B = E + C`, `HSIN_B = 0`, from the `74LVC08` plus a `74LVC2G04` (K̄, Ē) and a `74LVC2G32`.  [tools/check_gradient_logic.py](../tools/check_gradient_logic.py) reads the built board's nets and evaluates all eight input states: the old board fails eight checks, the new one none, and no state commands both FETs of a half-bridge on.
> - **Pull-downs.**  `AD3_GRAD_EN` and `AD3_IDLE_CLAMP` had none; they float into the logic whenever the AD3 is not driving them.  **Now** 10 kΩ to `GND_AD3` on each: the undriven state is all four FETs off.
> - **Current sensor.**  The `INA240A1` is 20 V/V (1.0 V/A on the 50 mΩ shunt, not 0.50), and its bandwidth is 400 kHz with 2 V/µs, not 25 MHz.  **Now** an `AD8410A` (ADI Rev. D, ad8410a.pdf; same pinout, 20 V/V, 2.2 MHz, 10 V/µs).  Its inputs sit at 0 V during a pulse (B's low side is on, so the shunt's common mode does not switch) and at about $V_{IN} + 2.5$ V while the current discharges into the battery, inside its −2 V to +70 V range; the EPC2152's < 2 ns switch-node spikes (−10 V to $V_{IN}$ + 10 V) are inside its −20 V to +85 V survival range.  It draws 7.8 mA (10.8 mA max) from the AD3's V+.
> - **Set-point ceiling.**  The sense output saturates near 4.98 V; a set-point above that leaves the comparator blind and `HSIN_A` on, so the current would run towards $12\ \text{V} / 0.6\ \Omega \approx 20$ A.  **Now** a 9.09 kΩ leg from the comparator's +IN to ground: $I = 0.90\ \text{A/V} \times V_{W2}$, capped at **4.49 A** for $V_{W2} = 5$ V (below the 6 A ballast, beads and terminal); the hysteresis band is 18 mV = 18 mA.
>
> [simulate_gradient_logic_fix.py](../simulate_gradient_logic_fix.py) runs the loop with the gates the board carries (each with its delay), the sensor at its datasheet bandwidth, the real comparator network and the `EPC2152` model ([gradient_logic_fix.png](../results/gradient_logic_fix.png)):
>
> | Case | Flat top | Ripple | Switching | Min. $V_{BOOT} - V_{SW}$ |
> | :--- | :---: | :---: | :---: | :---: |
> | as built (INA240) | **0 A: never ramps** | — | — | 0 V |
> | fixed, INA240A1 | 3.16 A | 58 mA p-p | 281 kHz | 11.88 V |
> | **fixed, AD8410A** | **3.15 A** | **31 mA p-p** | **527 kHz** | 11.88 V |
> | fixed, AD8410A, battery at 11 V | 3.15 A | 30 mA | 534 kHz | 10.89 V |
> | fixed, AD8410A, $V_{W2}$ = 5 V | 4.50 A (the cap) | 31 mA | 687 kHz | 11.86 V |
>
> (all at $V_{W2}$ = 3.5 V unless noted; the current is back to 0.3 mA 350 µs after `GRAD_EN` falls.)  Rules the software must keep: assert `IDLE_CLAMP` for ≈ 0.5 ms before the first pulse (it precharges `C_BOOT_A` through A's low side), release it for the pulse and the 350 µs discharge, then re-assert it.  The `EPC2152`'s gate supply is the raw gradient battery (recommended 11–13 V): a 3-cell Li-ion pack below about 11 V runs the drivers under their recommended minimum (the bootstrap falls to 10.9 V at 11 V in), which still works (UVLO 6.5 V) but should be the discharge limit.

In practice, operating the `EPC2152` PWM plateau in open-loop ($D = I_{\text{target}} R_{\text{tot}} / V_{\text{IN}}$) is vulnerable to battery voltage sag ($V_{\text{IN}}$ dropping between Pulse 1 and Pulse 2) and copper self-heating ($R_{\text{tot}}(T)$ increasing by $+0.393\%/^\circ\text{C}$), either of which shifts $I_{\text{flat}}$ and violates the PGSE spin-echo refocusing condition $|\Delta Q| = |Q_1 - Q_2| \ll 78\,\mu\text{A}\cdot\text{s}$.

To close the current feedback loop with minimal hardware complexity, we analyzed and simulated a **Closed-Loop Bang-Bang (Hysteretic) Current Controller** around the Dual-`EPC2152` Full-Bridge in [simulate_bangbang_gradient_controller.py](../simulate_bangbang_gradient_controller.py), saving full `EPC2152_model.net` LTspice waveforms and comparison tables to [bangbang_gradient_controller_analysis.json](../results/bangbang_gradient_controller_analysis.json) and [bangbang_gradient_controller_analysis.png](../results/bangbang_gradient_controller_analysis.png).

#### 1. How the Bang-Bang (Hysteretic) Controller Automates All 4 Gradient States
A $50\text{ m}\Omega$ current-sense resistor $R_{\text{sense}}$ in series with the right half-bridge return (`n_coil` to `SW_B`, where `SW_B` is held at $0\text{ V}$ via `LSin_B = 1` throughout any $+G$ pulse) feeds a $G = 10\,\text{V/V}$ differential current-sense amplifier ($0.50\text{ V/A}$) and a high-speed Schmitt comparator with $\pm 10\text{ mV}$ ($\pm 20\text{ mA}$, or $\Delta I_{\text{hyst}} = 40\text{ mA}_{\text{pp}}$) hysteresis comparing $V_{\text{sense}}(t)$ against the DC setpoint voltage $V_{\text{ref}} = (0.50\text{ V/A}) \, I_{\text{ref}}$ driven by **AD3 Wavegen Channel 2 (`W2`)**:
1. **Automatic Full-Speed Ramp-Up ($100\%$ Duty Cycle):** When `GRAD_EN` goes HIGH, $V_{\text{sense}} < V_{\text{ref}} - V_h$, so the comparator holds `HSin_A = 1, LSin_A = 0` continuously ($V_{AB} = +12\text{ V}$), ramping $I(t)$ at maximum $dI/dt = 12\text{ V}/L_{\text{tot}}$ until $I(t)$ reaches $I_{\text{ref}} + 20\text{ mA}$.
2. **Automatic Flat-Top PWM Regulation & Bootstrap Recharge:** Once $I(t)$ reaches $I_{\text{ref}} + 20\text{ mA}$, the comparator toggles `XU1` to synchronous freewheel (`HSin_A = 0, LSin_A = 1`, $V_{AB} \approx 0\text{ V}$) until $I(t)$ decays to $I_{\text{ref}} - 20\text{ mA}$, then switches `HSin_A = 1` again.
   - **Self-adjusting duty cycle:** The limit-cycle duty cycle automatically adjusts to $D(t) = I_{\text{ref}} R_{\text{tot}}(T) / V_{\text{IN}}(t)$, rejecting both battery droop and copper thermal drift!
   - **Continuous bootstrap recharge:** Because `LSin_A = 1` during every single bang-bang freewheel interval ($t_{\text{OFF}} \approx 1.5\text{--}8\,\mu\text{s}$), the `EPC2152`'s internal synchronous bootstrap FET (`CBoot`) **recharges $C_{\text{BOOT\_A}}$ back to $+12.0\text{ V}$ on every switching cycle** ($\min(V_{\text{BOOT\_A}} - V_{\text{SW\_A}}) = \mathbf{11.41\text{ V}}$ in LTspice, Panel (c))!
3. **Automatic Q3 Regenerative Fast Discharge:** When `GRAD_EN` goes LOW at the end of the pulse, simple AND gating forces `HSin_A = LSin_A = HSin_B = LSin_B = 0` for $350\,\mu\text{s}$, causing the inductor current to commute through `U1_LS` and `U2_HS` in 3rd-quadrant mode ($V_{AB} = -15.3\text{ V}$) back into $+V_{\text{IN}}$ and extinguish automatically at $I = 0.00\text{ A}$, before `IDLE_CLAMP` re-asserts `LSin_A = LSin_B = 1`.

---

#### 2. Grounding & Galvanic Isolation Architectures: Separate $12\text{ V}$ Gradient Battery (`GND_AD3`) vs. Shared AFE Battery (`GND_AFE`) with Hall Sensor

Because the 12-wire gradient coil (`L2 + L3 + L4`) on the 4-layer Probe PCB is **pure copper traces with zero electrical connection to the RF probe coil (`L1`, referenced to `GND_AFE`)**, the FR-4 dielectric ($>2\text{ kV}$ breakdown) naturally isolates the gradient coil from the RF receiver. This enables two distinct grounding architectures:

| Design Metric | **Architecture 1: Gradient on `GND_AD3` with Separate $+12\text{ V}$ Battery + $50\text{ m}\Omega$ Shunt (Recommended)** | **Architecture 2A: Shared $+12\text{ V}$ AFE Battery (`GND_AFE`) + Fast $1\text{ MHz}$ Hall Sensor (`TMCS1123` / `ACS730`)** | **Architecture 2B: Shared $+12\text{ V}$ AFE Battery (`GND_AFE`) + Standard $120\text{ kHz}$ Hall Sensor (`ACS724` / `TMCS1100`)** | **Architecture 3: Shared $+12\text{ V}$ AFE Battery (`GND_AFE`) + $50\text{ m}\Omega$ Shunt on `GND_AFE` + Isolated PWM $V_{\text{ref}}$** |
| :--- | :--- | :--- | :--- | :--- |
| **Power Supply Configuration** | Dedicated $+12\text{ V}$ battery for Gradient (`GND_AD3`); $\pm 12\text{ V}$ batteries for RF AFE (`GND_AFE`) | Shared $+12\text{ V}$ battery (`GND_AFE`) for both RF AFE and Gradient H-bridge | Shared $+12\text{ V}$ battery (`GND_AFE`) for both RF AFE and Gradient H-bridge | Shared $+12\text{ V}$ battery (`GND_AFE`) for both RF AFE and Gradient H-bridge |
| **How AD3 `W2` Setpoint & `EPC2152` Gates Connect** | **Direct connection on `GND_AD3`!** Zero isolators needed for `W2` or `EPC2152` gates; AD3 Scope `Ch2` directly monitors $I_{\text{grad}}(t)$ | Comparator & `W2` on `GND_AD3`; **requires a 4-ch digital isolator (`ISO7740`)** to pass `HSin/LSin` from `GND_AD3` to `EPC2152` (`GND_AFE`) | Comparator & `W2` on `GND_AD3`; **requires a 4-ch digital isolator (`ISO7740`)** to pass `HSin/LSin` from `GND_AD3` to `EPC2152` (`GND_AFE`) | Comparator on `GND_AFE`; AD3 sends digital PWM duty cycle across `ISO7740` + $RC$ low-pass filter on `GND_AFE` to generate $V_{\text{ref}}$ |
| **Sensor Bandwidth & Loop Propagation Delay $t_d$** | **$25\text{ MHz}$ / $t_d \approx \mathbf{25\text{ ns}}$** (`AD8045` / `INA240` + fast comparator) | $1\text{ MHz}$ / $t_d \approx \mathbf{700\text{ ns}}$ (Hall propagation delay + isolator) | $120\text{ kHz}$ / $t_d \approx \mathbf{3.0\,\mu\text{s}}$ (Hall filter delay + isolator) | **$25\text{ MHz}$ / $t_d \approx \mathbf{25\text{ ns}}$** |
| **Plateau Current Ripple $\Delta I_{\text{pp}}$ (`1447440C` $470\,\mu\text{H}$)** | **$41.4\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 102\text{ kHz}$) | **$57.9\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 82\text{ kHz}$) | **$114.6\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 37\text{ kHz}$ — **$2.8\times$ larger overshoot!**) | **$41.4\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 102\text{ kHz}$) |
| **Plateau Current Ripple $\Delta I_{\text{pp}}$ (`1410475C` $100\,\mu\text{H}$)** | **$46.3\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 381\text{ kHz}$) | **$123.4\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 180\text{ kHz}$) | **$397.3\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 56\text{ kHz}$ — unusable ripple) | **$46.3\text{ mA}_{\text{pp}}$** ($f_{\text{sw}} = 381\text{ kHz}$) |
| **Sensor Input-Referred Current Noise $\sigma_I$** | **$0.08\text{ mA}_{\text{rms}}$** (thermal/op-amp noise) | **$18.0\text{ mA}_{\text{rms}}$** (Hall-effect magnetic noise) | **$30.0\text{ mA}_{\text{rms}}$** (Hall-effect magnetic noise) | **$0.25\text{ mA}_{\text{rms}}$** (shunt + PWM ripple) |
| **Pulse-Pair Area Jitter $\sigma_{\Delta Q}$ ($\text{limit} < 15\,\mu\text{A}\cdot\text{s}$)** | **$0.01\,\mu\text{A}\cdot\text{s}$** (**$100.00\%$** echo coherence) | **$3.43\,\mu\text{A}\cdot\text{s}$** ($99.51\%$ echo coherence) | **$8.10\,\mu\text{A}\cdot\text{s}$** ($97.29\%$ echo coherence) | **$0.04\,\mu\text{A}\cdot\text{s}$** (**$100.00\%$** echo coherence) |
| **RF Receiver Supply / Ground Isolation** | **Complete:** $4\text{ A}$ PWM switching currents never touch the RF AFE $+12\text{ V}$ battery or `GND_AFE` plane! | **Shared battery:** $4\text{ A}$ hard-switched edges circulate on the $+12\text{ V}$ AFE battery & `GND_AFE` | **Shared battery:** $4\text{ A}$ hard-switched edges circulate on the $+12\text{ V}$ AFE battery & `GND_AFE` | **Shared battery:** $4\text{ A}$ hard-switched edges circulate on the $+12\text{ V}$ AFE battery & `GND_AFE` |

> **Key Takeaway on Architecture 1 vs. Architecture 2:**
> - **Architecture 1 (Gradient on `GND_AD3` with a separate $+12\text{ V}$ battery + $50\text{ m}\Omega$ shunt)** is both the simplest and highest-performance solution: `W2` and the digital control pins connect directly without any optocouplers or digital isolators, AD3 Scope Channel 2 can directly digitize $V_{\text{sense}}(t)$ for student lab diagnostics, loop delay is $<25\text{ ns}$ (allowing smaller inductors down to $33\text{--}100\,\mu\text{H}$), sensor noise is $200\times$ lower than a Hall sensor, and the $4\text{ A}$ switching transients are $100\%$ isolated from the RF receiver's $+12\text{ V}$ battery and `GND_AFE`.
> - **If sharing the $+12\text{ V}$ AFE battery is preferred (Architecture 2A):** Because the `EPC2152`'s logic inputs (`HSin`, `LSin`) are referenced to the `EPC2152`'s `GND` pin (`GND_AFE`), placing the bang-bang comparator on `GND_AD3` requires passing `HSin_A, LSin_A, HSin_B, LSin_B` across a 4-channel digital isolator (e.g., `ISO7740`, $t_{\text{pd}} = 11\text{ ns}$) to the `EPC2152`, and using a **high-speed $1\text{ MHz}$ Hall-effect current sensor** (such as TI **`TMCS1123`** or Allegro **`ACS730`**, $t_d \approx 0.7\,\mu\text{s}$) paired with the $470\,\mu\text{H}$ Murata **`1447440C`** inductor so that the $0.7\,\mu\text{s}$ Hall delay adds only $17\text{ mA}$ of overshoot ($\Delta I_{\text{pp}} = 58\text{ mA}_{\text{pp}}$ vs. $115\text{ mA}_{\text{pp}}$ for a slower $120\text{ kHz}$ Hall sensor).

---

#### 3. Inductor Selection Under Closed-Loop Bang-Bang Control: Murata 1400 Series (`kmp_1400.pdf`) vs. Bourns SRR1210 SMD Series (`srr1210.pdf`)

Once closed-loop Bang-Bang current feedback regulates the plateau, the ballast inductor only needs to filter the switching ripple $\Delta I_{\text{pp}} = \Delta I_{\text{hyst}} + \frac{V_{\text{IN}}}{L_{\text{tot}}} t_d$ and set the switching frequency $f_{\text{sw}} = \frac{I_{\text{ref}} R_{\text{tot}} (V_{\text{IN}} - I_{\text{ref}} R_{\text{tot}})}{V_{\text{IN}} L_{\text{tot}} \Delta I_{\text{pp}}}$. We compared the through-hole **Murata 1400 Series** (kmp_1400.pdf) against the shielded $12\text{ mm} \times 12\text{ mm} \times 10\text{ mm}$ surface-mount **Bourns SRR1210 Series** (srr1210.pdf):

| Series & Part Number | Package & Footprint | $L_{\text{nom}}$ ($\mu\text{H}$) | **$I_{\text{sat}}$ / $I_{\text{DC,max}}$** | **$R_{\text{DC,max}}$ ($\text{m}\Omega$)** | Max Target $I_{\text{ref,max}}$ ($\text{A}$) | Ramp Time $t_{\text{ramp}}$ ($12\text{ V}$) | Bang-Bang $f_{\text{sw}}$ at $3.5\text{ A}$ ($\Delta I_{\text{hyst}}=40\text{ mA}$) | Ripple $\Delta I_{\text{pp}}$ ($t_d=25\text{ ns}$) | **Max Water Atten. ($\delta=2.65\text{ ms}, \Delta=15\text{ ms}$)** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Murata `1447440C`** *(Best low-$f_{\text{sw}}$, Hall-compatible)* | TH ($\varnothing 31\times 22\text{ mm}$) | **$470\,\mu\text{H}$** | **$4.0\text{ A}$** | $125\text{ m}\Omega$ | $3.98\text{ A}$ | $176\,\mu\text{s}$ | **$102.2\text{ kHz}$** *(LTspice)* | **$41.4\text{ mA}_{\text{pp}}$** | **$86.4\%$** (at $3.98\text{ A}$) |
| **Murata `1430450C`** | TH ($\varnothing 31\times 22\text{ mm}$) | **$300\,\mu\text{H}$** | **$5.0\text{ A}$** | $80\text{ m}\Omega$ | $4.98\text{ A}$ | $141\,\mu\text{s}$ | **$154.5\text{ kHz}$** | **$41.0\text{ mA}_{\text{pp}}$** | **$95.4\%$** (at $4.98\text{ A}$) |
| **Murata `1410475C`** *(Best compact TH, Ultra-High-$I$)* | TH ($\varnothing 25\times 15\text{ mm}$) | **$100\,\mu\text{H}$** | **$7.5\text{ A}$** | **$28\text{ m}\Omega$** | $7.48\text{ A}$ | $31\,\mu\text{s}$ (at $3.5\text{ A}$) | **$380.9\text{ kHz}$** *(LTspice)* | **$46.3\text{ mA}_{\text{pp}}$** | **$99.9\%$** (up to $7.48\text{ A}$!) |
| **Bourns `SRR1210-330M`** *(Best SMD at $3.5\text{ A}$)* | **SMD ($12\times 12\times 10\text{ mm}$)** | **$33\,\mu\text{H}$** | **$3.7\text{ A}$** ($4.4\text{ A}_{\text{rms}}$) | **$52\text{ m}\Omega$** | $3.68\text{ A}$ | **$10.8\,\mu\text{s}$** | **$923.5\text{ kHz}$** *(LTspice)* | **$59.0\text{ mA}_{\text{pp}}$** | **$82.8\%$** (at $3.68\text{ A}$) |
| **Bourns `SRR1210-220M`** *(Best High-$I$ SMD)* | **SMD ($12\times 12\times 10\text{ mm}$)** | **$22\,\mu\text{H}$** | **$4.5\text{ A}$** ($5.2\text{ A}_{\text{rms}}$) | **$38\text{ m}\Omega$** | $4.47\text{ A}$ | **$9.0\,\mu\text{s}$** | $1.31\text{ MHz}$ *(or $520\text{ kHz}$ w/ $100\text{ mA}$ hyst)* | $53.3\text{ mA}_{\text{pp}}$ | **$92.3\%$** (at $4.47\text{ A}$) |
| `Bourns SRR1210-101M` | SMD ($12\times 12\times 10\text{ mm}$) | $100\,\mu\text{H}$ | $2.2\text{ A}$ ($2.5\text{ A}_{\text{rms}}$) | $135\text{ m}\Omega$ | $2.18\text{ A}$ | $20.0\,\mu\text{s}$ | $317\text{ kHz}$ | $43.0\text{ mA}_{\text{pp}}$ | $45.6\%$ *(saturates above $2.2\text{ A}$)* |
| `Bourns SRR1210-471M` | SMD ($12\times 12\times 10\text{ mm}$) | $470\,\mu\text{H}$ | $1.0\text{ A}$ ($1.2\text{ A}_{\text{rms}}$) | $820\text{ m}\Omega$ | $0.98\text{ A}$ | $41.7\,\mu\text{s}$ | $64\text{ kHz}$ | $40.6\text{ mA}_{\text{pp}}$ | $11.5\%$ *(saturates above $1.0\text{ A}$)* |

---

#### 4. LTspice Verification of Closed-Loop Bang-Bang Control & Battery-Sag Rejection (`EPC2152_model.net`)

| LTspice `EPC2152_model.net` Simulation Case ($I_{\text{ref}} = 3.50\text{ A}$, $t_{\text{pulse}} = 2.65\text{ ms}$) | Ballast Inductor & Sensor | Supply $V_{\text{IN,1}} \to V_{\text{IN,2}}$ | Plateau Mean $I_{\text{flat,1}}$ / $I_{\text{flat,2}}$ | Plateau Ripple $\Delta I_{\text{pp}}$ | Measured $f_{\text{sw}}$ | Min $V_{\text{BOOT}} - V_{\text{SW}}$ | Residual $\Delta Q = Q_1 - Q_2$ | **Spin-Echo Coherence** |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Murata `1447440C` + $50\text{ m}\Omega$ Shunt** | $470\,\mu\text{H}$ TH, $t_d = 25\text{ ns}$ | $12.0\text{ V} \to 12.0\text{ V}$ | **$3.5011\text{ A}$ / $3.5007\text{ A}$** | **$41.4\text{ mA}_{\text{pp}}$** | **$102.2\text{ kHz}$** | **$11.41\text{ V}$** | **$-0.29\,\mu\text{A}\cdot\text{s}$** | **$99.996\%$** |
| **2. Murata `1410475C` + $50\text{ m}\Omega$ Shunt** | $100\,\mu\text{H}$ TH, $t_d = 25\text{ ns}$ | $12.0\text{ V} \to 12.0\text{ V}$ | **$3.5001\text{ A}$ / $3.4998\text{ A}$** | **$46.3\text{ mA}_{\text{pp}}$** | **$380.9\text{ kHz}$** | **$11.41\text{ V}$** | **$-0.13\,\mu\text{A}\cdot\text{s}$** | **$99.999\%$** |
| **3. Bourns `SRR1210-330M` + $50\text{ m}\Omega$ Shunt** | $33\,\mu\text{H}$ SMD, $t_d = 25\text{ ns}$ | $12.0\text{ V} \to 12.0\text{ V}$ | **$3.5032\text{ A}$ / $3.5033\text{ A}$** | **$59.0\text{ mA}_{\text{pp}}$** | **$923.5\text{ kHz}$** | **$11.40\text{ V}$** | **$-0.35\,\mu\text{A}\cdot\text{s}$** | **$99.995\%$** |
| **4. Murata `1447440C` + $120\text{ kHz}$ Hall Sensor** | $470\,\mu\text{H}$ TH, $t_d = 3.0\,\mu\text{s}$ | $12.0\text{ V} \to 12.0\text{ V}$ | $3.5233\text{ A}$ / $3.5233\text{ A}$ | **$114.6\text{ mA}_{\text{pp}}$** | $37.0\text{ kHz}$ | $11.41\text{ V}$ | $0.00\,\mu\text{A}\cdot\text{s}$ *(noiseless)* / $\pm 8.1\,\mu\text{A}\cdot\text{s}$ *(w/ Hall noise)* | $97.29\%$ *(w/ Hall noise)* |
| **5. Battery-Sag Rejection Test (`1447440C`)** | $470\,\mu\text{H}$ TH, $t_d = 25\text{ ns}$ | **$12.0\text{ V} \to 11.5\text{ V}$ ($-0.5\text{ V}$ sag!)** | **$3.5011\text{ A}$ / $3.5005\text{ A}$** *(shift $<0.6\text{ mA}$!)* | **$41.4\text{ mA}_{\text{pp}}$** | **$102.2\text{ kHz}$** | **$11.41\text{ V}$** | **$+9.25\,\mu\text{A}\cdot\text{s}$** *(vs. $385\,\mu\text{A}\cdot\text{s}$ open-loop)* | **$96.47\%$** *(vs. $0\%$ open-loop!)* |

![Closed-Loop Bang-Bang Current-Feedback Gradient Driver Analysis, Shunt vs Hall Sensor Comparison, and Supply-Sag Rejection](../results/bangbang_gradient_controller_analysis.png)

---

### 11.7 Final Selected System Baseline: 2-Board RF Front-End (`GND_AFE`) + Architecture 1 Bang-Bang Gradient Driver (`GND_AD3`)

We have settled on **Architecture 1** for the pulsed field gradient driver alongside **Case 5 (`GALI-74+` + 2-Stage `AD8045` MFB + `LT3042` LDO)** for the galvanically isolated 2-board RF front-end:

```mermaid
flowchart TB
    subgraph AD3_DOM["Ground Domain 1: AD3 + Gradient Driver (GND_AD3, Dedicated +12 V Gradient Battery)"]
        W2["AD3 Wavegen W2 (DC Setpoint)\nV_ref = 0.50 V/A × I_target"]
        DIO_G["AD3 Digital I/O\nGRAD_EN, IDLE_CLAMP, GRAD_POL"]
        CH2["AD3 Scope CH2\nReal-Time I_grad(t) Monitor"]
        CMP["Bang-Bang Schmitt Comparator\n(±10 mV = ±20 mA Hysteresis)\n+ CMOS Gate Logic"]
        BRIDGE["Dual EPC2152 eGaN Full-Bridge\n(C_BOOT = 4.7 µF, +12 V Grad Battery)\n+ Ballast Inductor L_ext (1447440C 470 µH or 1410475C 100 µH)"]
        SHUNT["R_sense = 50 mΩ Shunt + G=10 Amp\n(0.50 V/A, BW = 25 MHz, t_d = 25 ns)"]
        GCOIL["12-Wire 4-Layer z-Gradient Coil\n(L2+L3+L4 on Probe & Top Paddle)\n89.01 mT/m/A, L_grad = 743 nH, R_grad = 485 mΩ"]

        W2 --> CMP
        SHUNT --> CMP
        SHUNT --> CH2
        DIO_G --> CMP --> BRIDGE --> GCOIL --> SHUNT
    end

    subgraph ISO_BARRIER["Galvanic Isolation Barrier (>2 kV FR-4 Dielectric + RF Transformers + Digital Isolator)"]
        FR4["0.80 mm 4-Layer FR-4 Substrate\nIsolates L2-L4 Gradient Traces (GND_AD3)\nfrom L1 RF Probe Coil (GND_AFE)"]
        T_RF["PWB2010-1L (TX Balun) + PWB1040L (RX 1:2 Balun)\n+ ISO7730 Digital Isolator (SPI / T-R Control)"]
    end

    subgraph AFE_DOM["Ground Domain 2: Isolated RF Transceiver & Probe (GND_AFE, ±12 V AFE Batteries + LT3042 +10 V LDO)"]
        PROBE_PCB["Board 1: Probe + Duplexer PCB (0.80 mm 4-Layer)\n• L1 Tip (z=0): 2929SQ-331 (330 nH, Q=114.3) + 100 Ω Balanced Match\n• Mid-Board (z=30 mm): ADGS5412 Quad SPST T/R Switch\n• Rear (z≥48 mm): PWB-2-BLC 1:2 Balun (50 Ω : 100 Ω) + SMA Jacks"]
        TRX_PCB["Board 2: RF Transceiver Section\n• TX: THS3092D BTL Driver (±12 V, up to 2.08 W_pk, t_90 = 3.32 µs)\n• RX Stage 1: GALI-74+ 50 Ω MMIC LNA (+24.2 dB, NF = 2.7 dB)\n• RX Stage 2-3: Dual AD8045 4th-Order MFB Band-Pass (BW_n = 2.52 MHz)\n• Receiver LDO: LT3042 (+12 V -> +10.0 V, 0.8 µV_rms, >79 dB PSRR)"]
        PROBE_PCB <-->|"50 Ω SMA Coax\n(VNA-Testable!)"| TRX_PCB
    end

    GCOIL -.- FR4 -.- PROBE_PCB
```

#### Summary of Final Locked-In Subsystem Specifications

| Subsystem | Selected Hardware & Topology | Key Operating Parameters & Verified Performance |
| :--- | :--- | :--- |
| **1. Permanent Magnet** | 4-Element `BX044-N52` Halbach Dipole ($11.0\text{ mm}$ bore) | $B_0(0) = \mathbf{473.73\text{ mT}}$ along $+x$, $^1\text{H}$ $f_0 = \mathbf{20.170\text{ MHz}}$ |
| **2. Board 1: RF Probe + Duplexer + Bottom Gradient PCB** | $0.80\text{ mm}$ 4-layer FR-4 ($6.0\text{ mm}$ bore tip widening to $22\text{ mm}$ outside bore) + $6.0\text{ mm}$ Top Gradient Daughterboard | • **Layer `L1` (RF Probe, `GND_AFE`):** `2929SQ-331` ($330\text{ nH}$, $Q=114.3$, $B_1/I = 1.18\text{ mT/A}$) + balanced $100\,\Omega$ match ($C_1 = 170\text{ pF}$, $C_{2a}=C_{2b}=40.6\text{ pF}$), `ADGS5412` T/R switch at $z \approx 30\text{ mm}$, `PWB-2-BLC` $1:2$ ($50\,\Omega:100\,\Omega$) balun at $z \ge 48\text{ mm}$ ($B_{\text{stray}} < 0.77\text{ mT}$).<br>• **Layers `L2 + L3 + L4` (12-Wire $z$-Gradient, `GND_AD3`):** 3 stacked traces per corner ($1\text{ oz}$ Cu), **$G/I = 89.01\text{ mT/m/A}$** ($8.90\text{ G/cm/A}$), $L_{\text{grad}} = 743.2\text{ nH}$, $R_{\text{grad}} = 484.6\text{ m}\Omega$. |
| **3. Board 2 (Section A): RF Transceiver (`GND_AFE`)** | $\pm 12\text{ V}$ AFE Batteries + `LT3042` $+10.0\text{ V}$ Ultra-Low-Noise Receiver LDO | • **TX:** `PWB2010-1L` + `THS3092D` BTL ($2.08\text{ W}_{\text{pk}}$, $t_{90} = \mathbf{3.32\,\mu\text{s}}$, $t_{180} = 6.64\,\mu\text{s}$).<br>• **RX (Case 5):** `GALI-74+` LNA ($+24.2\text{ dB}$) + 2-stage `AD8045` MFB BPF ($+32.7\text{ dB}$, $Q_{\text{stage}}=10$, $\text{BW}_n = 2.52\text{ MHz}$) + `PWB1040L` $1:2$ output transformer.<br>• **Matched-Filter CPMG SNR ($4.2\text{ mm}$ Water Sample):** **$\text{SNR}_{\text{MF}} = \mathbf{269.6}$** ($48.6\text{ dB}$ per single scan at $t_{90} = 3.32\,\mu\text{s}$), receiver $\text{NF} = \mathbf{2.43\text{ dB}}$ ($0.000\text{ dB}$ degradation from `LT3042`). |
| **4. Board 2 (Section B): Architecture 1 Pulsed Gradient Driver (`GND_AD3`)** | Dedicated $+12\text{ V}$ Gradient Battery (`GND_AD3`) + Dual `EPC2152` eGaN Full-Bridge + Murata `1410475C` ($100\,\mu\text{H}$) + $50\text{ m}\Omega$ Shunt + Bang-Bang Hysteretic Comparator | • **Ballast Inductor $L_{\text{ext}}$:** **Murata `1410475C`** ($100\,\mu\text{H}, 7.5\text{ A}, 28\text{ m}\Omega$, $f_{\text{sw}} = 380.9\text{ kHz}$, $\Delta I_{\text{pp}} = 46.3\text{ mA}_{\text{pp}}$, $t_{\text{ramp}} = 31\,\mu\text{s}$ at $3.5\text{ A}$) + series high-current RF ferrite beads (`Würth 74279226101` $1812$, $6\text{ A}$, $100\,\Omega$ @ $100\text{ MHz}$, $R_{\text{DC}} = 10\text{ m}\Omega$) on all gradient leads outside the bore ($z \ge 45\text{ mm}$).<br>• **Direct AD3 Interface (`GND_AD3`):** `W2` sets $I_{\text{ref}}$ ($0.50\text{ V/A}$), `DIO` sets `GRAD_EN` / `IDLE_CLAMP`, `CH2` monitors $I_{\text{grad}}(t)$ directly.<br>• **Verified Performance:** $t_{\text{ramp}} = 31\,\mu\text{s}$, automatic $C_{\text{BOOT}}$ recharge ($V_{\text{BOOT}}-V_{\text{SW}} \ge 11.41\text{ V}$), automatic Q3 zero-current turn-off ($26\,\mu\text{s}$), **$99.999\%$ spin-echo phase coherence**, and up to **$99.9\%$ single-pair water diffusion attenuation** at $\Delta = 15\text{ ms}$. |

---

## 12. Three-Board KiCad 10 Implementation, Revision 3 (`generate_kicad_projects.py` + `pcbgen/`)

All three boards are generated, schematic and layout, by [generate_kicad_projects.py](../generate_kicad_projects.py) and the layout package [`pcbgen/`](../pcbgen):

```
python generate_kicad_projects.py [main] [aux] [afe]      # run with KiCad 10's own python.exe
```

Each build writes the schematic, exports its netlist with `kicad-cli`, builds the board **from that netlist** (so the board's nets are the schematic's by construction), and then runs the checks below.  The project is under git (`git log`); results are reproducible from the sources.

### 12.0 How the boards are built and checked

| Step | What it does |
| :--- | :--- |
| Schematics | `SubSheetBuilder` places every symbol on the 2.54 mm grid, puts a power symbol at each supply pin and joins each signal net with an orthogonal grid router that stays inside the sheet's dashed box, below its title and out of the title block.  A net whose pins span more than 60 grid steps, one named in `labels(...)` (a net that fans out across the sheet, such as `GRAD_EN`, or the TX coax), or one the router cannot join inside the box is drawn as a short stub and a label at each pin instead: local labels for a net only that sheet uses, global for one another sheet shares, hierarchical for a port.  A wired net's own name label goes on the first stretch of its wire where the text covers no symbol, text or other label.  Symbols are drawn for the flow of their sheet (the `ADGS5412` with each switch's match side on the left and its TX and RX side on the right, the `74LVC08` gate by gate, the RX balun with its balanced winding facing the switch).  `NMR_SCH_ONLY=1` writes the schematics alone, in about 2 s, for layout work. |
| Footprints | KiCad 10 library footprints wherever a correct one exists; datasheet land patterns in [`pcbgen/custom_parts.py`](../pcbgen/custom_parts.py) for the rest (Coilcraft 2929SQ trimmed to the paddle, Coilcraft PWB, EPC2152, Murata 1410460C, the gradient-turn net ties).  Every custom footprint has a silkscreen outline clipped around its pads, a filled pin-1 dot where the part is polarised, a fab outline with a chamfered pin-1 corner, a courtyard and a 3D model.  The build reports any part whose 3D model is missing (two KiCad library footprints name model files the library does not ship; they are pointed at the shipped ones). |
| Routing | [`pcbgen/router.py`](../pcbgen/router.py): an octilinear (0/45/90°) grid router that keeps each net's own class clearance, necks down only within 3 mm of a fine-pitch pad, and rips up and re-orders on failure. |
| Supplies | **Never routed.**  Every supply or ground pad drops through a via beside it to its plane or pour; fine-pitch parts get a dog-bone escape.  `secure_pours` fills the pours in place after routing, finds any island of a pour that holds pads but is cut off, and re-routes with the cut kept clear until there is none. |
| Shielding | GND via fences along the RF/gradient boundary, the board edges of the RF areas and both sides of the AFE isolation moat. |
| Silkscreen | [`pcbgen/silk.py`](../pcbgen/silk.py) places every reference and label clear of pads, part bodies, other silk and the board edge.  Every connector carries per-pin function labels. |
| Speed | A full build of all three boards takes about 1 minute (routing ~30 s, checks and plots ~15 s); every stage prints its time.  A net with no path is given up after 500 k search expansions (the largest successful search on these boards takes 303 k), rip-up passes stop when a pass fails the same nets as the last, and the pour repair stops at the first round worse than the best, so a board with an unroutable net reports it in about 2 minutes instead of the 18 it used to take. |
| Gate | Only a full build of all three boards writes `kicad/<project>/<project>.gate.json` (hashes of the generator sources and of the board and schematic files, and the check counts).  The git pre-commit hook `tools/check_gate.py` (install with `python tools/check_gate.py --install`) refuses a commit if any board was edited after its full build, the sources changed since, or a check count is not zero.  The board and schematic files are hashed as text; the `.kicad_pro` is compared by its **settings**: the record keeps the path of every setting the build left in it and a hash of their values, so KiCad re-saving the project with its defaults written out and its format versions bumped (which opening a project in KiCad, or `pcbnew.LoadBoard`, does) passes, while a changed or missing setting (e.g. a net class's clearance) refuses. |
| Checks | ERC with `--severity-all`; DRC with `--schematic-parity --severity-all --refill-zones`.  **No check is waived or set to ignore** in any project (`pcbgen/project.py`, `DRC_SEVERITIES` / `ERC_SEVERITIES`); fine-pitch parts get a named rule area whose clearance is the fab minimum (0.15 mm).  Before the board is built, `netlist.verify_intent` compares the schematic's exported connectivity with the pin map the generator placed and stops the build on a split or a short: DRC's parity compares the board with the schematic, so a label that failed to join would otherwise reach the board with every count at zero.  After the board, [`tools/check_schematic_layout.py`](../tools/check_schematic_layout.py) reads every sheet and counts what ERC does not look at: a symbol, field, label or wire outside the dashed box or in the title block, two symbol bodies overlapping, a text over another symbol's body or over another text (it also prints each sheet's wire length and crossings); its count is a gate key like the others.  On 2026-10-19 it found 70 such problems on the probe's sheet 3 and the AFE's sheets 3–6, now 0; the probe's sheet 3 went from 2040 mm of wire and 21 crossings to 597 mm and none, the AFE's sheet 6 from 1346 mm and 13 to 617 mm and none. |
| Assembly files | After its checks, every build writes `kicad/<project>/assembly/` ([`pcbgen/fab.py`](../pcbgen/fab.py), also `python -m pcbgen.fab [main] [aux] [afe]` on the boards as built): JLCPCB's SMT pairs, `<project>_BOM-JLCPCB-<side>.csv` and `<project>_CPL-JLCPCB-<side>.csv` for the top side alone (the cheaper order), the bottom alone and both together, each with JLCPCB's exact headers and the same references once each, zipped with its `ASSEMBLY-README.txt` for upload (`_JLCPCB_Assembly-<side>.zip`), and each part's LCSC number from [`kicad/lcsc_choices.json`](../kicad/lcsc_choices.json) (chosen by [`tools/jlc_parts.py`](../tools/jlc_parts.py) from JLCPCB's library, reviewed in [`lcsc_choices.md`](../kicad/lcsc_choices.md)); `<project>_BOM-full.csv`, the procurement list of every part including the through-hole ones left for hand soldering; KiCad's own position file, which every CPL coordinate and rotation comes from and is checked against; and `assembly-validation.json`.  Coordinates are KiCad's absolute origin in mm, +Y up, bottom side not mirrored; rotations are KiCad's, with no vendor-library offsets, so orientation is checked in JLCPCB's preview.  What each part is comes from [`kicad/parts_catalog.json`](../kicad/parts_catalog.json): every footprint must match exactly one part there by footprint and schematic value, or the files are marked not ready; the catalog also holds the ratings the schematic leaves unstated (marked as assumptions), the parts not yet chosen, and the LCSC part numbers once they are.  As built: main probe 22 SMT parts (10 top, 12 bottom) in 13 BOM rows and 6 through-hole; aux probe none for SMT, 1 through-hole; AFE 134 (128 top, 6 bottom) in 54 rows and 13 through-hole. |
| Fabrication files | After the assembly files, every build writes `kicad/<project>/fabrication/` ([`pcbgen/fabrication.py`](../pcbgen/fabrication.py), also `python -m pcbgen.fabrication [main] [aux] [afe]` on the boards as built), the bare-board order: Gerber X2 (metric, 4.6, absolute) for the four copper layers, both masks, both silkscreens (clipped against the mask openings), both paste layers (JLCPCB's SMT stencil; a bare-board order ignores them) and Edge.Cuts, with the Gerber job file; Excellon drill files, metric, decimal, absolute, plated and unplated holes separate (`<project>-PTH.drl`, `<project>-NPTH.drl`), with KiCad's hole report; `FABRICATION-README.txt` (the stack top to bottom with each file, the board size, the holes by diameter, the build's DRC result); `export-manifest.json` (the board's sha256, the drill counts, each file's sha256); and `<project>_Gerber_Drill.zip` holding all of it, to upload.  Every file is in KiCad's absolute origin, +Y up, **not** the drill/place origin, so the Gerbers, the drill files and the assembly CPL share one frame; the export checks that every via and pad hole of the board is in the drill files at (x, -y), that the counts by diameter are the board's, and that every outline vertex is in the Edge.Cuts Gerber, and the tests also find every CPL part's SMD pads flashed in the copper Gerber of its side.  `kicad-cli` runs on a temporary copy of the board, without refilling zones (the build's DRC refilled and saved them).  KiCad's export-time stamps in the Gerber, drill, job and report headers are set to the revision date (`pcbgen.project.DATE`) and the ZIP has fixed timestamps, so one board file always gives the same bytes; a rebuild, which reorders the board's items, renumbers the Gerber apertures and reorders their objects without changing the geometry.  `.gitattributes` keeps `fabrication/` out of line-ending conversion so the manifest's hashes hold on any checkout.  As built: main probe 96 x 36 mm, 0.8 mm, 166 plated holes; aux probe 55 x 29.8 mm, 0.8 mm, 11; AFE 134 x 92 mm, 1.6 mm, 563; no unplated holes on any board (the mounting holes are plated).  **The thickness is set on JLCPCB's order form, by hand:** the job file's `BoardThickness` is not read, and the form defaults to 1.6 mm, which is how the first aux probe boards came (§12.2).  Both probe boards are 0.8 mm. |

### 12.1 Main probe board (`NMR_Probe_Main`, 0.80 mm 4-layer)

- **In the bore** (5.2 mm paddle): the 2929SQ coil (pads trimmed to the paddle), C1, and the three bottom gradient turns on In1/In2/B.Cu.  The magnet face is marked in silk.  The coil pair (`COIL_P`, `COIL_N`) is drawn, not routed: both legs run side by side on F.Cu at $C_1$'s 1.9 mm pitch down the paddle centre line, midway between the gradient wires, to the trimmer and the match pair; $C_1$, the trimmer and $C_{2a}$/$C_{2b}$ all put `COIL_N` on the same side, so the pair never crosses.  Only the coil's tip lead (pad 1, at the far end of the coil) changes layer: it passes under pad 2 on In1, on the centre line, and comes up just short of $C_1$.
- **RF half** (outside the magnet, F.Cu RF over the In1 GND plane): trimmer (with the 180 pF $C_1$) and the 47 pF match pair just past the aux board so they can be reached with both boards mounted; the PWB-2-BLC balun beyond 45 mm (stray B0 < 0.4 mT, §8.3); `ADGS5412BCPZ` next to the control header.  Planes: GND_AFE on F.Cu + In1, +12 V and −12 V islands on In2 (U1's exposed-pad vias, C4/C7 and the header's −12 V pin all land in the −12 V island, where nothing routed can cut them off), +5 V on the B.Cu pour.
- **Gradient half**: ferrite beads in series order on the back, the 2-pin terminal with its wire entry at the board edge, the 2×2 header whose posts pass through the aux board and are soldered there (§12.2).
- **Connectors**: TX+, TX− and RX vertical SMAs along the RF edge (+y), the 2×4 IDC (`+12V, −12V, +5V, GND, CS, SCK, SDI, nc`) at the rear, the gradient terminal on the gradient edge (−y) — every one pin-labelled.
- **Which half is where** (since 2026-10-19): the RF half is at +y and the gradient half at −y, the mirror image of the first rev-3 layout, so that with the probe turned to face the AFE on the system base (§13) its RF SMAs face the AFE's RF connectors and its gradient terminal the AFE's gradient terminal, and no run crosses another.  A rotation cannot mirror a package: the gradient turns are generated mirrored (`fpgen.gradient_loop_footprint(mirror=True)`), the `ADGS5412` with its decoupling and SDO pull-up is one cluster turned 180° (each supply pin still faces its own In2 island), the IDC is turned 180° with the +12 V tongue and the −12 V notch drawn from its pin 1, and the gradient terminal is turned 180° so its wire entry still faces the edge.  The aux board is mirrored with it; the stack header's pin-for-pin match between the boards, the aux outline inside the main one and the coil pair's geometry are unchanged (checked on the built boards).  Mirroring the turns reverses the gradient's sign for a given drive polarity, which a bipolar drive and $G^2$-weighted diffusion measurements do not see.
- **Checks**: ERC 0/0, DRC 0 errors / 0 warnings, 0 unconnected, schematic parity 0.

### 12.2 Bore cross-section and the two probe boards

The two probe boards sandwich the coil: the main board below with F.Cu facing up, the aux board above, turned over so its F.Cu faces down.  Each board's in-bore section is the same paddle in its own top view, so the sections line up by construction, and the 2×2 stack header sits at (36, +10.5) mm on the main board and (36, −10.5) mm on the aux board — the same point once the aux board is turned over.  The build checks this pin by pin: aux pins 1, 2 (`AUX_OUT_N`) land on main pins 3, 4 (`FROM_AUX_TOP_N`) and aux pins 3, 4 (`AUX_IN_P`) on main pins 1, 2 (`TO_AUX_TOP_P`); the mirrored aux outline lies wholly inside the main board's (its tab corner is cut where the main board's flare is narrower).

**The stack link is one header with its posts soldered through the aux board, not a header and a socket (2026-11-26).**  The aux board rests on the coil, so the boards' facing surfaces are 7.24 + 0.06 = **7.30 mm** apart (±0.29 mm worst case, from the coil's and the solder's tolerances), and whatever joins them at the stack position must fit that gap.  The pair first ordered does not: Samtec's TSW-102-07-G-D header has a 2.54 mm insulator and a 5.84 mm post, and the SSW-102-01-G-D socket's body alone is 8.51 mm, so mated they stand **11.05 mm** board to board, and the probe would be about 12.7 mm thick in the 11.0 mm bore.  So the socket is left out: the header goes on the main board (`J_AUX_BOT`, plastic on F.Cu), and its posts pass through the aux board's 1.0 mm plated holes (`J_AUX_TOP`, no part; a 0.64 mm square post is 0.90 mm across its corners) and are soldered on the aux board's outward face, with the aux paddle held down on the coil.  The post tips reach 2.54 + 5.84 = 8.38 mm above the main board and the aux board's outer face is at 7.30 + 0.80 = 8.10 mm, only 0.28 mm of post (none with a coil at the top of its tolerance), so the header's plastic is pressed about 1 mm towards its tails before it is soldered: about 1.3 mm of post then stands proud of the aux board, and the tails still stand 0.7 mm below the main board.  The two boards are then one assembly (four joints to desolder).  A separable stack needs a socket lower than the gap: Samtec's SLW-1xx-01 (4.57 mm body, posts entering 2.16–2.92 mm) mated with an MTLW header is listed at 6.10–7.87 mm in 0.127 mm steps, and one just under the measured coil gap would let the posts float over the coil's tolerance (`kicad/sourcing.json`).

**The first aux boards came 1.6 mm thick, and are re-ordered at 0.8 mm (2026-11-29).**  Every design file says 0.8 mm (the generator, the board file, the Gerber job file, `FABRICATION-README.txt`); JLCPCB takes the thickness from its order form, whose default is 1.6 mm (§12.0, fabrication files).  A 1.6 mm aux board does not go into the magnet.  The holder's bore has flats 4.88 mm above and below the axis (`magnet_holder/geometry.py`, `Y_FLAT`), and the aux board's outer face, 4.48 mm out at 0.8 mm (0.40 mm clear), is at 5.28 mm, 0.40 mm into the flat before MJF prints the bore small.  Lowering the probe 0.4 mm on its standoffs to centre the stack does not save it: 9.70 mm of stack between flats 9.76 mm apart is 0.03 mm a side, and the paddle's corners, at hypot(2.6, 4.85) = 5.50 mm, meet the 11.0 mm circle; widening the flats means moving the bars out, and B0 with them.  The stack header could not be soldered through it either: the post tips, 8.38 mm above the main board, stop 0.52 mm inside the holes of an outer face at 7.30 + 1.6 = 8.90 mm.  So the 1.6 mm boards are not used (nothing is soldered to them), and the same `NMR_Probe_Aux_Top_Gerber_Drill.zip` is re-ordered with the thickness set to 0.8 mm by hand; it is a bare board, its only part the header.  Measure the main probe board too: at 1.6 mm it would also put the coil 0.8 mm above the bore axis on the 15 mm standoffs.

[verify_bore_cross_section.py](../verify_bore_cross_section.py) checks the stack (two 0.80 mm boards + the 7.24 mm coil, 0.06 mm solder each side) against the 11.0 mm bore with the datasheet tolerances (bore ±0.1, board ±0.08, coil ±0.254 mm) and recomputes the gradient with `MRSpinDynamics` Biot-Savart for the wire spacing each width allows ([results/bore_cross_section_fit.json](../results/bore_cross_section_fit.json)):

| Paddle width | Board-corner radius (nominal) | Clearance nominal | Clearance RSS 3σ | Clearance worst case | Gradient wires at | G/I |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 6.0 mm (rev 2) | 5.367 mm | +0.13 mm | **−0.02 mm** | **−0.18 mm** | ±2.40 mm | 90.6 mT/m/A |
| 5.6 mm | 5.258 mm | +0.24 mm | +0.09 mm | −0.08 mm | ±2.25 mm | 90.5 mT/m/A |
| **5.2 mm (rev 3)** | 5.154 mm | **+0.35 mm** | **+0.19 mm** | **+0.02 mm** | ±2.05 mm | **89.4 mT/m/A** |

The 5.2 mm paddle is the widest that clears at worst case; it costs 1.3 % of gradient against the 6.0 mm board that does not fit.  (The coil itself, 7.49 × 7.24 mm with rounded corners, clears by +0.29 mm nominal.)

### 12.3 Aux (top) probe board (`NMR_Probe_Aux_Top`, 0.80 mm 4-layer)

The same paddle and gradient turns as the main board, the 2×2 stack link on a tab that lies over the main board's gradient half (the main board's header posts, soldered through it: §12.2), and the two ferrite beads one each side of the header's rows; its notes are silk-screened on its outward (B) side.  **Checks**: ERC 0/0, DRC 0/0, 0 unconnected, parity 0.

### 12.4 AFE board (`NMR_AFE_Transceiver_Gradient`, 1.60 mm 4-layer)

134 mm x 92 mm (widened from 124 mm on 2026-10-20: the extra 10 mm is in the AD3 column, for the matched W1 and CH1 interfaces of §12.7 item 12), laid out between the two cables it serves:

- **AD3 end (left edge):** the 2x15 right-angle socket for the BNC adapter's pass-through header (pin 1 at the top); W1 and W2 vertical SMAs on the top edge and CH1 and CH2 on the bottom edge, both at this end, each beside the adapter BNC it is cabled to.
- **Probe end (right edge):** TX+, TX- and RX SMAs and the 2x4 control IDC of the isolated transceiver; below them, in the gradient band, the 2-pin gradient output terminal (wire entry at the edge).
- **SMAs:** every coaxial jack is the through-hole vertical Amphenol 132134 (the same part as on the probe board), whose four ground legs take a cable's pull; none is edge-launch.
- **Isolation:** a 2 mm moat with no copper on any layer splits the board into the AD3 domain (GND_AD3: the left column and the bottom gradient band) and the AFE domain (GND_AFE: the top-right block).  Only the three isolators span it, one pin row each side: `T_TX_ISO` (W1 in), `U_ISO` (SPI) and `T_RX_ISO` (CH1 out).  GND via fences run along both sides of the moat and the AFE block's edges.  Each mounting hole is on its own domain's ground (H2 on GND_AFE).
- **Planes:** AFE: GND on F.Cu + In1, -12 V on the B.Cu pour, In2 split into +12 V, a +10 V island under the receiver and a +5 V island for the isolator's side 2, the 5 V LDO and a strip to the probe header.  AD3: GND on F.Cu, B.Cu and In1, In2 = +5 V_AD3 with a +3V3 island (isolator side 1, and since rev 4 a strip down to an island under the bridge logic, §12.8), a −5 V_AD3 strip from the header's V− (pin 24, inside the socket's pin field) down the socket's outer side to the W1 drive stage, and the +12 V gradient battery under the bridge.  No supply is routed.
- **Transmitter** along the top (W1 -> 49.9 Ω -> THS3092 ×2.5 drive stage in the AD3 column -> T_TX_ISO -> THS3092 BTL -> TX+/TX-); **receiver** right to left across the middle (RX -> GALI-74+ -> two-resonator LC band-pass -> two AD8045 MFB stages -> T_RX_ISO -> AD8045 line driver, 49.9 Ω back-terminated -> CH1); **gradient band** along the bottom: the bang-bang controller column (74LVC08, INA240, TLV3501) beside the two EPC2152s, whose VIN/GND/SW copper is drawn (VIN down, GND up, SW out to the right) so it is not necked down to the 0.32 mm bumps, then the Murata 1410460C and the output beads.
- **Artwork:** an NMR badge (M precessing about B0 on its cone, over a free-induction decay) and a boxed label - *NMR AFE BOARD / RF transceiver + gradient driver / EECS 397 low-field NMR / proton 18.29 MHz, B0 430 mT / Rev 3.0* (Rev 4.0 since 2026-11-07, §12.8) - on the top silkscreen below the AD3 socket (`pcbgen/logo.py`; the revision and date come from `pcbgen/project.py`, shared with the schematic title blocks: `AFE_REV`/`AFE_DATE` for this board, `REV`/`DATE` for the probe boards).
- **Checks**: ERC 0/0, DRC 0 errors / 0 warnings, 0 unconnected, parity 0.

### 12.5 Connector orientation (AD3, BNC adapter, probe cabling)

- **AD3 header** (Analog Discovery 3 Reference Manual p. 5, now in `docs/`): 2×15 at 2.54 mm, odd pins on one row (1+, 2+, GND, V+, W1, GND, T1, DIO0..7), even pins on the other (1−, 2−, GND, V−, W2, GND, T2, DIO8..15).  The Digilent BNC adapter passes this header through on a right-angle **male** header; the AFE board takes it on a right-angle **female** 2×15 socket at 2.54 mm (KiCad `PinSocket_2x15_P2.54mm_Horizontal`, pin 1 at the top of the AFE's left edge).  The rev-2 custom socket footprint had a 2.50 mm pitch and would not have mated; it is gone.  Used pins: DIO0/1/2 = 15/13/11 (CS, SCK, SDI), DIO8/9/10 = 16/14/12 (GRAD_EN, IDLE_CLAMP, TR_GATE), V+ = 23, GND = 19, 20, 25, 26.
- **BNC adapter cabling**: the adapter's W1/W2 BNCs are on one long side and CH1/CH2 on the other, so the AFE carries W1/W2 on its top edge and CH1/CH2 on its bottom edge, both at the AD3 end — each SMA beside the BNC it is cabled to.
- **Probe cabling**: everything that goes to the probe leaves the AFE's opposite (right) edge; the main probe board's TX+/TX−/RX SMAs, control IDC and gradient terminal are pin-labelled on both boards, and the two IDCs use the same pin map.
- **Screw terminals** (Phoenix MKDS, 5.08 mm): the wire entry faces the board edge on every terminal (checked on the 3D model).

### 12.6 Datasheet checks of the parts and their pin maps

Every IC's symbol now lists every pin of its package, numbered from its datasheet, and its footprint is the package's.  The check found these errors in rev 2, all fixed:

| Part | Rev-2 error | Consequence | Fixed to (source) |
| :--- | :--- | :--- | :--- |
| `TLV3501AID` | SHDN (pin 8) tied to +5 V; −IN/+IN (pins 2/3) swapped | comparator permanently shut down; the hysteresis resistor fed the inverting input (negative feedback) | SHDN to GND (enabled > 1.7 V below V+); W2 reference + hysteresis on +IN (pin 3), current sense on −IN (pin 2) (TI SBOS321E) |
| `EPC2152` | 7-pin symbol with invented pin numbers; VDD from +5 V_AD3 | wrong footprint pins; VDD below the 6.5 V UVLO | 12-bump pinout and land pattern (datasheet Rev. 2 p. 9); VDD = +12 V_GRAD (11–13 V) |
| `LT3042EDD` | 8-pin symbol on a 10-pin DFN | wrong pins | DD-10 + exposed pad: IN 1, 2; EN/UV 3 and PGFB 6 to IN; PG 4 open; ILIM 5 to GND; SET 7; GND 8, 11; OUTS 9 to OUT 10 (ADI LT3042 Rev. C) |
| `AD8045ARDZ` | pin 8 called "DIS" and tied to +10 V; no exposed pad | — (pin 8 is NC) | NC on 1, 5, 8; exposed paddle (9) to −VS = GND (ADI RD-8-1) |
| `THS3092DDA` | plain SOIC-8, no PowerPAD | thermal pad unconnected | `TI_SO-PowerPAD-8`, pad to VS− (−12 V) |
| `INA240A1D` | NC pin 4 tied to GND | ERC error | pin 4 open (TI SBOS662C: 1 IN−, 8 IN+) |
| `ISO7740DW` | pin 7 called EN1 | — | pin 7 NC; EN2 (10) high = outputs enabled (TI SLLSEP4J) |
| Murata `1410475C` | not a real part number | — | `1410460C` (see the status table) |
| Receiver band-pass (`U_BPF1/2` network) | values not from any design (25.5 / 1.69 Ω, 47 pF, 336 Ω); `+IN` and $R_2$ to ground on a single +10 V supply; no output coupling | outputs at the negative rail; DC into `T_RX_ISO` | Case 5 of section 7 retuned to 43 pF, 5 V mid-rail reference, 470 pF output coupling (section 7.3) |
| GALI-74+ bias `R_BIAS` | 82.5 Ω in an 0805 from +10 V | 63 mA instead of 80 mA; 0.33 W in a 0.125 W part | **66.5 Ω, 1 W 2512** (GALI-74+ datasheet p. 3, Vcc = 10 V: 80 mA, 0.41 W) |
| `C_5V_OUT` (LT3042 +5 V) | 4.7 µF X7R 0805 | about 3 µF left at 5 V of bias, under the LT3042's 4.7 µF minimum | 10 µF |
| CH1 output (`T_RX_ISO` secondary) | unterminated into the AD3's 1 MΩ through the cable | not the response every receiver simulation computed (they all load it with 400 Ω) | `R_CH1_TERM` 402 Ω to `GND_AD3` at the transformer |
| Probe tank and match capacitors | no voltage rating | ~100 V pk across $C_1$/trimmer and ~32 V pk across each $C_2$ at full TX: a 50 V part fails | 250 V C0G for $C_1$, 100 V C0G for $C_{2a}$/$C_{2b}$; 25 V on the ±12 V bulk and decoupling capacitors |
| Gradient bridge logic (`U_LOGIC`) | `LSIN_A = LSIN_B = GRAD_EN·IDLE_CLAMP` | no gradient pulse can be made (EPC2152 lockout); no idle clamp; bootstrap never charged | `LSIN_A = E·K̄ + Ē·C`, `LSIN_B = E + C` with a `74LVC2G04` and a `74LVC2G32`; 10 k pull-downs on both AD3 lines (§11.6) |
| Current sense `U_CS` (`INA240A1D`) | treated as 10 V/V, 25 ns | wrong set-point scale; loop ripple set by its 400 kHz bandwidth; set-point above 4.98 V runs away | `AD8410A` (ADI Rev. D, same pinout, 2.2 MHz); 9.09 k divider caps the set-point at 4.49 A (§11.6) |
| AFE mounting hole H2 | GND_AD3 in the AFE domain | standoff would bridge the isolation | GND_AFE |

Not verified against a datasheet in `docs/` (no copy there): the THS3092 PowerPAD variant (DDA0008B assumed) and its connection to VS−, and LT3042 PGFB-to-IN for the unused power-good function.


### 12.7 Schematic review, 2026-10-19

A review of every sheet of the three boards against the datasheets in `docs/` (and Coilcraft Document 591-2 for the PWB transformers) found the gradient-loop faults (§11.6) and the four rows added to §12.6, fixed first.  The design-level findings and what was done:

1. **The probe's RX switch was driven past its supply rails during TX (fixed).**  `T_RX` sat across `MATCH_P`/`MATCH_N` permanently and its secondary went to `SW3`'s `S3`, single-ended to ground.  In TX the match carries about 17 V pk differential (§8.2), and the `PWB2010L` is **1:1** (Doc 591-2, type B), so `S3` saw about 17 V pk against the `ADGS5412`'s ±12 V rails (input range $V_{SS}$ − 0.3 V to $V_{DD}$ + 0.3 V, Table 8).  **Now** `SW3` and `SW4` are series switches in `MATCH_P` and `MATCH_N` ahead of the balun: each OFF switch sees only its own leg, about ±8.5 V pk, and the balun is disconnected in TX.  The shunt clamp on the 50 Ω RX line, which this would otherwise lose, is a separate `TS5A3166` (0.9 Ω, 19 pF off; ts5a3166.pdf) from `RX_50_OUT` to ground, driven by `TR_GATE_ISO` (AD3 DIO10 → `ISO7740` channel D → IDC pin 8, high = clamp on): it switches in microseconds with no SPI frame, and the `ISO7740`'s outputs default high, so an undriven AD3 leaves the receiver clamped.  Switch states: **TX** = SW1 + SW2 on, SW3 + SW4 off, `TR_GATE` high; **RX** = SW1 + SW2 off, SW3 + SW4 on, `TR_GATE` low.
2. **The RX balun ratio (fixed).**  The docs (§6–§8) call `T_RX` a 100 Ω : 50 Ω balun; the `PWB2010L` it was is 1:1, so in RX the match saw the GALI-74+'s 50 Ω instead of 100 Ω (0.5 dB of mismatch loss, a lower loaded Q in RX than §6 computed, a 100 Ω source for the LNA).  **Now** it is a Coilcraft `PWB-2-BLC` (Doc 591-2, type B, 1:2, 0.20–400 MHz, 0.35 dB; the same 6.77 × 6.48 mm package and land pattern), primary (pins 1–3) on the 50 Ω RX line, secondary (6–4) on `RX_BAL_P`/`RX_BAL_N` with its centre tap (5) to `GND_AFE`.  The part turns 180° on the board and the winding ends are assigned so every RF net keeps the pad it had; the swap inverts the RX phase, which the receiver's phase reference absorbs.  (The grounded centre tap is a second DC path for the match while `SW3`/`SW4` are on.)
3. **No DC path for the tank in RX (fixed).**  `R_BLEED_P`/`R_BLEED_N`, 100 kΩ from `MATCH_P`/`MATCH_N` to ground on the back under the match capacitors.
4. **`THS3092` outputs drove the TX coax directly (fixed).**  `R_ISO_P`/`R_ISO_N` after the feedback take-off (ths3092.pdf, SLOS428B Figures 58–60).  In RX each output sees only the coax and the switch's OFF capacitance, about 30 pF, where Figure 58 recommends about 27 Ω; that would cost 3.3 dB of TX drive, so the pads carry TI's Figure 59 value, 4.99 Ω (0.7 dB), and take a 20–50 Ω-at-100 MHz ferrite (Figure 60, almost nothing at 18 MHz) or a larger resistor if a bench test of the open-coax case shows ringing.
5. **`AD8045` decoupling (closed: no change).**  The reviewer's "≈ 16 MHz" was $1/(2\pi\sqrt{1\ \text{nH} \times 100\ \text{nF}})$, the 100 nF capacitor's own series resonance.  The pair's anti-resonance is $\frac{1}{2\pi}\sqrt{(1/C_1 + 1/C_2)/(L_1 + L_2)}$, between the two series resonances: 11.1–13.8 MHz for 0.7–1.1 nH of ESL each (with DC-bias derating at 10 V, 12.0 MHz), below the 15.1–22.3 MHz passband, and with ordinary X7R ESR (8–20 mΩ) its peak is only 0.10–0.15 Ω.  In the passband the pair is 0.02–0.05 Ω, lower than the 1 µF alone (0.07–0.12 Ω).  (§11.1's 19 MHz warning is about a high-ESL 10 µF bulk capacitor with 100 nF on the LDO output, a different pair.)
6. **Ferrite beads closer to the magnet than §8.3 allows (fixed).**  The main board's four beads are now one row on the back, 47.8–67.5 mm from the coil; the aux board's two (35 mm, and its tab ends at 41 mm) are gone: the main board's FB3 (to the aux) and FB4 (from it) bound the aux turn group at RF, so every turn group still has a bead at each end.
7. **Battery protection (fixed) and limits.**  Each rail now has a fuse and a reverse-polarity MOSFET whose body diode conducts only for the right polarity and whose channel then turns on: `+12V_AFE` 2 A fast fuse + `AO3407A` (P), `−12V_AFE` 2 A fast + `AO3400A` (N), `+12V_GRAD` 7 A slow-blow + `AO4407A` (P, 13 mΩ) (ao3407a.pdf, ao3400a.pdf, ao4407a.pdf).  Each gate sits at half the battery voltage on a 470k/470k divider (about 6 V on a full 12.6 V pack, inside the AO3400A's ±12 V; all three are specified on at 4.5 V, a 9 V pack).  The gradient's protection is a MOSFET, not a diode, because its channel conducts both ways: the current the bridge returns to the battery at the end of a pulse (§11.6) still flows.  Fuse ratings are from the distributors' listings (Littelfuse 0466002.NR, 2 A 63 V 1206; 0454007.MR, 7 A slow-blow 2410); Littelfuse's datasheets could not be fetched (403) and are not in `docs/`.  The supply limits stand: below about 10.4 V the +10 V `LT3042` drops out, below 11 V the `EPC2152`s run under their recommended gate supply.
8. **Spare signals.**  `TR_GATE` now drives the RX clamp (item 1).  `ADGS_SDO` still reaches only `R_SDO`, so the switch cannot be read back except by probing that resistor's pad.
9. **W1 could not drive the transmitter to full power at f0 (fixed 2026-10-20).**  Measured on the bench AD3 through a W1 → CH1 loopback ([spikes/w1_characterise.py](../spikes/w1_characterise.py)): −5.8 to −6.0 dB at 18.29 MHz against 1 MHz at every amplitude to 5 V, which is W1's own roll-off (the AWG is specified at 12 MHz −3 dB and 400 V/µs with the BNC adapter, the Digilent AD3 specifications page (docs/Analog Discovery 3 Specifications - Digilent Reference.html, saved 2026-10-20); the scope input is 30+ MHz), so W1 gives at most 2.52 V pk at f0 where the old gain (1 + 825/182 = 5.53) needed 3.7 V pk for §3's 20.4 V pk differential.  **Now** `R_TX_F1`/`R_TX_F2` = 634 Ω and `R_TX_G1`/`R_TX_G2` = 84.5 Ω: 1 + 634/84.5 = **8.50 per stage**, so 2.40 V pk from W1 reaches the rails, 5 % inside what W1 can give; the feedback resistor follows TI's recommendation for this current-feedback part (715 Ω at G = 5, 604 Ω at G = 10, SLOS428 p. 4; about 140 MHz small-signal bandwidth), and full swing at f0 needs 1,170 V/µs, well inside its slew rate.  *(Since item 12: set the BNC adapter's W1 output jumper to 50 Ω, into the AFE's 49.9 Ω termination and its ×2.5 input stage.)*
10. **Transmitter noise reaching the probe during receive (fixed 2026-10-20).**  In RX the open `SW1`/`SW2` leak the THS3092 outputs into the match at the `ADGS5412`'s off isolation, about −33 dB at 18.3 MHz (datasheet Figure 18), and W1's own idle noise, about 95 nV/√Hz at f0 (bench AD3, CH1 with and without the loopback cable), rides on them after the transmitter's gain: as built that cost the receiver 12.3 dB of SNR with the datasheet's isolation (2.0 dB with the vendor model; [simulate_tx_isolation.py](../simulate_tx_isolation.py)).  **Now** each leg has **crossed diodes in series, right after `R_ISO` and just inside its TX SMA** (`D_TX_P1`/`D_TX_P2`, `D_TX_N1`/`D_TX_N2`, Nexperia BAS16J, SOD-323F, 1.5 pF, 100 V, 250 mA; the standard remedy): the drive turns them on in TX, and in RX the noise, millivolts in total, never reaches their turn-on, so each pair is ~3 pF in series.  W1's idle noise is the same in both of its output ranges and whether it runs or is stopped: 112–120 nV/√Hz at f0, measured again 2026-10-20 with W1 configured as a sequence leaves it between pulses (carrier at f0, AM at −100 %; [spikes/w1_characterise.py](../spikes/w1_characterise.py) `range`).  With 120 nV/√Hz at the new gain of 8.50: receive SNR lost **0.3 dB with typical diode capacitance, 1.45 dB at the BAS16J's 1.5 pF**, both with the datasheet's (pessimistic) switch isolation (0.01–0.07 dB with the vendor model), against 17.8 dB without the diodes; in TX they cost 1.0 dB at the match (7.90 to 7.02 V pk at full drive, the crossover harmonics far off the tank's resonance), so $T_{90}$ at full drive is about 3.7 µs rather than 3.32 µs.  AM at −100 % does not null the carrier completely: −69 dB of the carrier setting stays at f0 (0.86 mV rms at 2.4 V; 20 µV with W1 stopped), which after the gain and the diodes reaches the match at 1.5–7 µV rms, about 26–33 dB below the echo there; it is phase-locked to W1, so the receiver sees a constant offset that phase cycling removes as long as it flips the RF pulses (signed AM) and not the carrier (Software scope F5).  The Texas A&M AD3 spectrometer saw the same effect at 3.3 MHz and cured it with a 45 dB absorptive switch (Software scope §3a).
11. **The receiver's band was too wide for band-pass sampling (fixed 2026-10-20, A2 of the Software scope's F4).**  The software streams one continuous record per scan at 125/15 = 8.33 MS/s, so everything the receiver passes from 0 to 62.5 MHz folds onto the echo band: with Case 5's 15–22 MHz band that costs 4.41 dB of SNR (LTspice, the receiver's own .noise; 4.43 dB measured through the W1 → CH1 loopback, Software scope F4).  **Now** a two-resonator LC band-pass sits between `C_LNA_OUT` and stage 1: `L_RXF1`/`L_RXF2` (Coilcraft 1515SQ-47N, 47 nH ±2 %, air core, 1515sq.pdf) resonate with `C_RXF1` 1.5 nF and `C_RXF2` 1.2 nF (C0G ±2 %) straight into the LNA's and stage 1's ~50 Ω, coupled by `C_RXF12` 200 pF, with `C_RXF_DC` 10 nF keeping stage 1's 5 V mid-rail off the shunt inductors; and both MFB stages are re-valued for +4.5 dB each (`C_MFB*` 43 → 33 pF, `R_MFB*_3` 620 Ω → 1.00 kΩ).  The receiver is then +61.1 dB (+9.1 dB; the water echo ~0.15 V pk at CH1, 2.6 mV rms of noise), 17.0–19.3 MHz at −3 dB, flat to 0.42 dB across the magnet's 17.7–18.9 MHz, and the folding cost at 8.33 MS/s is **0.48 dB** for the nominal magnet (0.57 / 0.54 dB at the ends), 0.67 dB worst of 40 tolerance runs (with item 12's matched CH1 driver, as built: 0.43 dB nominal, 0.48 dB mean and 0.60 dB worst of 40 runs, +10.1 dB); inductor Q from 50 to 200 (the datasheet gives Q only at 400 MHz) moves it by ±0.08 dB ([simulate_rx_a2.py](../simulate_rx_a2.py), [results](../results/rx_a2.json)).  Two more AD8045 MFB stages would score the same on paper, but only by designing each for ~26.6 MHz and relying on the op-amp's phase lag to land at f0, so the band would move with the AD8045's unit-to-unit bandwidth; L and C set this one.  On the board the filter sits in the open block above the LNA's bias network, the two inductors at right angles and 10 mm apart.
12. **The coax runs to the AD3 were part of both responses (fixed 2026-10-20).**  CH1 left `T_RX_ISO`'s secondary (402 Ω at the transformer) on a coax that ended unterminated in the AD3's 1 MΩ ‖ 24 pF (Analog Discovery 3 datasheet), so the cable's length set the load: from 0.15 to 1 m of RG-316 the receiver's gain at f0 moved by 1.1 dB and its folding cost by 0.1 dB, and every model so far had stood in for it with a fixed 33 pF.  W1 likewise drove `T_TX_ISO`'s primary through an unterminated cable from a 0 Ω source.  **Now both interfaces are matched 50 Ω**, on a seventh sheet (`afe_ad3_analog_interface`, the AD3 domain):
    * *CH1 out:* `U_CH1_DRV`, an AD8045 on +5V_AD3 biased at mid-rail like the receiver's stages, takes the secondary's voltage across `R_CH1_TERM` (so the transformer sees the load every simulation used) and drives it at ×2 through `R_CH1_BT` 49.9 Ω into the coax and a **50 Ω BNC feed-through at the AD3's CH1** (a part to add to the kit): the AD3 sees the secondary's voltage at any cable length, 62.09–62.10 dB at f0 from 0 to 2 m in LTspice, with the folding cost at 8.33 MS/s 0.43 dB nominal ([simulate_rx_a2.py](../simulate_rx_a2.py) `matched`).
    * *W1 in:* **the BNC adapter's W1 output jumper set to 50 Ω**, `R_W1_TERM` 49.9 Ω at `J_W1_IN`, and `U_TX_DRV` (one half of a THS3092DDA on the AD3's ±5 V; TI's 909 Ω feedback, SLOS428 p. 6; `R_TXD_G` 604 Ω, ×2.5) driving the primary through `R_TXD_S` 4.99 Ω.  Matching halves what W1 delivers (≤ 1.26 V pk at f0, 19 mA at full drive, inside W1's 30 mA), and the stage gives it back with room: full drive needs W1 at ~3.8 V of its 5 V, **2.4 dB of margin** where the gain-8.50 fix alone had 0.4 dB.  The other THS3092 half is a grounded follower.  The receive leak (item 10) scales with W1's noise at the primary, 60 nV/√Hz behind the matched source × 2.5 = 150 against 120 nV/√Hz before: 0.11 dB with the vendor switch model, 2.1 dB with the pessimistic Figure 18 isolation (was 0.07 / 1.45 dB); `R_TXD_G` = 909 Ω makes it ×2.0 and puts both back, at 0.4 dB of margin, if the bench measurement of the leak lands near the pessimistic end.
    * *V−:* the AD3's V− (header pin 24, −5 V) now feeds `U_TX_DRV`; the device layer enables it with V+ and checks both before any DIO line is driven (`nmr_ad3/hardware.py`, `device.py`).  The AFE's own TX outputs were already load-matched (the probe presents 100 Ω differential in TX), and its RX input is the GALI-74+'s 50 Ω.

### 12.8 AFE rev 4, 2026-11-07: the bridge logic's supply and the +5 V LDO's input

A pre-reorder review of the AFE board (rev 3, as fabricated) against the datasheets found three faults in the gradient bridge logic's supply and one in the +5 V LDO's input; the probe boards are unchanged (their copper compared track by track).  The AFE alone is now **Rev 4.0** (`pcbgen/project.py` `AFE_REV`, `AFE_DATE`):

1. **`U_LOGIC` (74LVC08A) ran on +5 V_AD3, outside its supply range (fixed).**  TI's datasheet recommends V<sub>CC</sub> 1.65–3.6 V (6.5 V absolute maximum), so at 5 V it sat below the absolute rating but outside the recommended range, with no specified timing or levels.
2. **The EPC2152s' logic inputs were driven from 5 V gates (fixed).**  The bridge logic's outputs (`LSIN_A`/`LSIN_B` and the high-side inputs) swung to 5 V; the EPC2152's logic inputs are rated to 5.5 V absolute and 2.4 V / 0.8 V V<sub>IH</sub>/V<sub>IL</sub>, so a 5 V high with ringing had little margin to the absolute rating.  And at V<sub>CC</sub> = 5 V the two LVC2G parts need V<sub>IH</sub> = 0.7 V<sub>CC</sub> = 3.5 V, above the AD3's 3.3 V DIO high: `GRAD_EN` and `GRAD_CMD` were not guaranteed to read high.
3. **Now** `U_LOGIC` (pin 14), `U_INV` (pin 5), `U_OR` (pin 8) and their decoupling capacitors `C_LOG_DEC`, `C_INV_DEC`, `C_OR_DEC` are on **+3V3_AD3**, the MCP1700's rail that already fed the isolator's side 1, carried on In2 by a strip from that island down beside the moat to a new island under the gates.  At 3.3 V the LVC2G parts need V<sub>IH</sub> 2.0 V (the AD3's 3.3 V DIO is in spec), and the EPC2152s see about 3.2 V against their 2.4 V threshold.  What it costs: the high-level noise margin into the EPC2152 falls from about 2.6 V to about 0.8 V, the gates are a little slower (negligible against the bridge's 5 ns lockout), and the MCP1700 carries the gates' small supply current.  If that margin proves too small on the bench, 74HCT/AHCT parts at 5 V (V<sub>IH</sub> 2.0 V at 5 V) are the alternative.  The comparator `U_CMP` and current sense `U_CS` stay on +5 V_AD3.
4. **`U_LDO_5V` (LT3042, +5 V for the isolator's side 2 and the probe) had no input capacitor (fixed).**  ADI's LT3042 datasheet requires a low-ESR bypass of at least 4.7 µF at IN; its input shared `C_LDO_IN` with the +10 V LDO some 30 mm away.  **Now** `C_LDO5_IN`, 10 µF X7R 0805 on +12 V_AFE, sits beside it, and `C_LDO_IN` is 10 µF (was 4.7 µF), since an 0805 X7R loses much of its capacitance at 12 V of bias.

Placement is otherwise unchanged (`U_HBA`/`U_HBB` included, so the assembler's location sheet for them still applies); the AFE now places 128 SMD parts.  Checks: ERC 0/0, DRC 0 errors / 0 warnings, 0 unconnected, parity 0, schematic layout 0.  Open before ordering, as for rev 3: JLCPCB parts for `L_BIAS` and `T_TX_ISO`, and the EPC2152s (no JLCPCB stock: consigned); `T_TX_ISO`'s primary is DC-coupled to W1, so keep W1's offset at 0 V.

### 12.9 AFE rev 4.1 and probe main rev 3.1, 2026-12-23: thermal reliefs

The boards as built were hard to solder by hand: every pour but the In1 ground joined its pads solidly, so a ground or supply pin of an SMA, a header or a battery connector was heat-sunk by one or two whole planes.  The circuit, the placement and the parts are unchanged:

1. **Every pour now joins its pads through thermal spokes** (0.4 mm wide across a 0.3 mm gap, KiCad's DRC requiring at least two per pour), on the AFE and on the probe's main board.  The aux board has no pours.
2. **Reflowed power parts stay solid** (`Layout.solid_pads`): `U_HBA`, `U_HBB`, `U_LDO` and `U_LDO_5V` on the AFE and `U1` on the probe, whose pads carry the pulse current or the heat, and every exposed pad and mounting hole, as before.
3. **The control headers' pins get one spoke per pour** (`J_PROBE_CTRL`, `J_AFE_CTRL`; a rule in each `.kicad_dru`).  The 2x4 header's pads stand 0.84 mm apart, too close for a spoke between them, so an inner pin can only reach its pour outward.  These pins carry the probe's bias supplies, not its RF or gradient current.

The build also picked up a newer KiCad library: `U1`'s pin-1 mark is now printed at the package's corner, no longer beside pin 1; its pads are the same.

Neither revision has been fabricated: the boards measured in `measurements/v1_bringup` have solid pads.

### 12.10 AFE rev 4.2, 2026-12-23: a power LED on each battery rail

The AFE had nothing to show which of its two supply domains was powered.  Rev 4.2 adds three green 0805 LEDs, each through 10 kΩ beside its own battery terminal; nothing else in the circuit or the placement changes, though the router redrew the board round them.

| LED | Rail | Domain | Silkscreen |
| :--- | :--- | :--- | :--- |
| `D_LED_P` | +12V_AFE | isolated RF (`GND_AFE`) | +12V ON |
| `D_LED_N` | -12V_AFE | isolated RF (`GND_AFE`) | -12V ON |
| `D_LED_G` | +12V_GRAD | gradient driver (`GND_AD3`) | GRAD ON |

1. **One per rail, not one per domain.**  The RF side runs on two batteries, and either can be flat, missing or fused on its own.
2. **Each is fed after its fuse and reverse-polarity MOSFET**, so it shows the rail the circuit runs on: a blown fuse or a reversed battery leaves it dark.
3. **About 0.9 mA each** ((12 V − 2.8 V) / 10 kΩ), 11 mW per rail.  The LED is lit but not a gauge: a partly flat battery still lights it.
4. **The LED is Hubei KENTO's KT-0805G** (LCSC C2297, JLCPCB basic library; 30 mA and 5 V reverse at most).  Its drawing numbers the anode 1 and the cathode 2, the reverse of KiCad's footprint, whose pad 1 is the cathode; the green corner mark is the cathode.  Check its polarity in the assembler's preview.

The AFE now places 134 SMD parts, 128 on top.  Checks: ERC 0/0, DRC 0 errors / 0 warnings, 0 unconnected, parity 0, schematic layout 0.  Not fabricated.

### 12.11 AFE rev 4.3 and probe main rev 3.2, 2026-12-23: longer transformer pads

Coilcraft's land pattern for the PWB transformers (Document 591-1) spans 7.37 mm, and the body is 6.77 mm, so only 0.3 mm of each pad shows past it: enough for reflow, too little for a soldering iron.

1. **The pads now run 1.6 mm past the body** (10.0 mm overall span; `coilcraft_pwb` in `pcbgen/custom_parts.py`).  Their inner ends, width and pitch are Coilcraft's, so the primary-to-secondary gap, which the isolation depends on, is unchanged.  The parts are `T_TX_ISO` and `T_RX_ISO` on the AFE and `T_RX` on the probe's main board, and the same three on v2's boards.
2. **`C_TXD_DP` moved 1.0 mm** west on the AFE, to stay clear of `T_TX_ISO`.  No other part moved.
3. **The +3V3_AD3 strip on In2 beside the moat is 5 mm wide, not 3 mm**: the longer pads of `T_RX_ISO` put two of its ground vias in the strip, and they had cut it in two.

The circuit is unchanged.  Checks, on both boards: ERC 0/0, DRC 0 errors / 0 warnings, 0 unconnected, parity 0.  Not fabricated.

### 12.12 Probe main rev 3.3, 2026-12-23: pin 8's label

The silkscreen beside `J_AFE_CTRL` marked pin 8 `nc`.  It has carried `TR_GATE_ISO`, the receive clamp's control, since the clamp was added (§12.7 item 1), and the AFE's own label says `TRG`.  The probe now says `TRG` too.  **The boards as built (rev 3) have the wrong label**: leave the wire out and the receiver stays clamped.  Only the printed label and the revision changed.

### 12.13 AFE rev 4.4 and probe main rev 3.4, 2026-12-27: the gradient bridge's footprint

* **The EPC2152's footprint was a mirror image, top to bottom.**  It used the pin numbers on page 9 of the datasheet (Rev. 2) as a top view.  That page is headed "pad view", from underneath; the top view is Figure 2 on page 2.  +12 V_GRAD went to the chips' ground pins.  Found on the first board: 3 A at power-up, and 7.5 kΩ between `VBOOT_A` and `+12V_GRAD`.  A footprint with a pin 1 must now name the drawing its top view comes from, or `pcbgen/fpgen.py` refuses to write it.
* **Its pads are now solder-mask defined, as EPC asks** (How2AppNote 008, AN009, datasheet p. 10): copper 0.0375 mm larger than the 0.32 mm mask openings all round, and an open silkscreen outline so flux can leave.  The order notes are in the fabrication README.
* **The bridge's output copper was necked to 0.2 mm** at `SW_B`, and at all six outputs of v2.  It now keeps at least 0.96 mm, the width between the chip's own pads.
* **Longer pads on the other SMD parts soldered by hand**, as the transformers got in §12.11: the probe's trimmer (0.15 mm showed, now 1.55 mm), and 0.6 mm instead of 0.45 mm for the AFE's `L_BIAS` and bottom-side parts and the probe's ferrites, bleed resistors and `C3`, `C4`, `C6`, `C7`.  `C5` and `C8` keep the standard pads: longer ones cut the +5 V pour.

`tests/test_epc2152.py` reads all of this back from the built boards.  The v2 AFE has the first three changes.  None of these boards has been made or powered.

---

## 13. System Base (`base/`): One Printed Plate for the AD3, the AFE, the Probe and the Magnet

The AD3 plugs into the AFE through the Digilent BNC adapter with no cable, so without a base the two 2×15 headers are the only mounts between a 100 mm aluminium case and the AFE board.  The base is a 3D-printed plate that everything stands on, in one line: AD3 → BNC adapter → AFE → short coax loops → main probe board → magnet holder.

![System base: plan view and side elevation](../results/base_layout.png)

### 13.1 One datum: the plate's top face

The adapter's BOM (`docs/discovery_bnc_sch.pdf`) fits two **8 mm feet** (F3/F4, for #6 screws) at its pass-through end and none at the end that plugs into the AD3: Digilent stands the AD3 and the adapter on one flat surface, the AD3's header carrying the adapter's near end.  The AFE takes the adapter's pass-through header on its right-angle socket; both headers are right-angle parts on their boards' top faces, so the AFE is level with the adapter when it stands on **M3 × 8 mm standoffs** (8 mm + 1.6 mm adapter − 1.6 mm AFE).  As built, the adapter's feet and the AFE's standoffs are both stock 10 mm parts and the AD3 is raised 2 mm to match (§13.5).  The probe board stands on its **M2 × 15 mm standoffs** and the magnet holder on its feet, which put the bore axis 19.48 mm up, at the probe coil's centre (section 5 of the Halbach doc).  So every part stands on the plate's top face and no height is set by a printed dimension except the AD3 cradle's floor.

### 13.2 Layout

| Part | Position (base frame: X along the line, origin at the AFE's AD3 edge; Y = 0 at the AFE's top edge) | How it is held |
| :--- | :--- | :--- |
| AD3 (100 × 100 × 20 mm, Digilent) | header face at X = −61 nominal (−65 … −56 over its travel), centre Y = −35.8 | cradle: two side walls on its flat sides (1.0 mm each side) and a push post at its back |
| BNC adapter (60 × 60 mm) | X −61 … −1, on the header line Y = −37.8 | its own feet on the plate (10 mm standoffs as built, §13.5); the two headers |
| AFE (134 × 92 mm) | X 0 … 134, Y −92 … 0 | 4 × M3 standoffs into M3 inserts (10 mm as built, §13.5) |
| Main probe board | rear edge at X = 149 (15 mm gap), coil (bore axis) at X = 231, Y = −39.1 | 4 × M2 × 15 mm female–female standoffs on M2 screws from the underside |
| Magnet holder | X 215.5 … 246.9 | 4 × M3 screws through its feet into M3 inserts |

Every hole is **read from the committed board files** (`base/geometry.py` parses the `H1..H4` footprints of the AFE and the main probe board and the AD3 socket's pads) and from `magnet_holder/geometry.py` (whose holder feet `build_holder.py` now also takes from there), so a board change moves the holes with it.

**The AD3 cradle.**  The walls touch only the flat 76 mm of each side and stand 10 mm high; the front is open for the adapter and the back is open for the USB-C socket and the 5 V jack, except for a 14 mm-wide post between them.  The post carries an M3 insert and a **nylon M3 × 20 screw** that pushes the AD3, and with it the adapter, home into the AFE's socket: the distance from the AD3's front face to the AFE's edge depends on how far the adapter's two right-angle headers stand off its edges, which no drawing gives, so the AD3 slides over 9 mm and the screw takes up the difference.  The header, not the cradle, sets the AD3's Y.

**The probe across from the AFE.**  The probe faces the AFE with its rear edge.  Its three RF SMAs are one row along its edge and the AFE's are one column along its right edge, so the base puts the probe's row at the AFE column's middle height (Y_bore = −39.1): the short coax loops run straight across the gap.

| Run | AFE end | Probe end | Plan-view span | Coax loop (2 × 12 mm up + arch) |
| :--- | :---: | :---: | :---: | :---: |
| RX | `J_RX_IN` (129.4, −37.0) | `J_RX` (161.5, −25.2) | 34 mm | ~84 mm |
| TX− | `J_TX_N` (129.4, −25.0) | `J_TX_N` (181.0, −25.2) | 52 mm | ~111 mm |
| TX+ | `J_TX_P` (129.4, −13.5) | `J_TX_P` (189.5, −25.2) | 61 mm | ~126 mm |
| control (IDC) | `J_PROBE_CTRL` (123.0, −49.5) | `J_AFE_CTRL` (159.0, −36.9) | 38 mm | ribbon |
| gradient | `J_GRAD_OUT` (128.5, −74.5) | `J_GRAD_IN` (175.5, −51.3) | 52 mm | twisted pair |

150 mm SMA–SMA jumpers (RG-316 or 0.086" hand-formable) cover all three RF loops; the RX loop is the shortest.  **No run crosses another**: the AFE carries its RF connectors at the top of its probe edge and its gradient terminal at the bottom, and the probe boards are laid out so that, turned to face the AFE, the probe's RF SMAs are on the same side of the bore axis and its gradient terminal on the other (§12.1); the coax loops, the IDC ribbon and the gradient pair lie side by side across the gap, in that order.  (The first rev-3 probe layout had its halves the other way round, and its gradient pair crossed all three coax loops over an 89 mm run.)

**Two tiles, printed in resin.**  The plate is 434 mm long, so it is two tiles, 220 × 117 mm and 217 × 117 mm (they would still fit a 250 × 210 mm FDM bed), joined **under the AFE**, between its two pairs of holes, so the AFE board bridges the joint too.  Tile A carries the cradle and the adapter; tile B the AFE's probe end, the probe and the magnet.

The tiles are printed in **SLA resin (JLC3DP 9600)**, and JLC3DP's review of the first version (7 mm solid plates, a 20 mm half-lap, 0.4 mm engraving) flagged warping and thin engraving.  Rev 3.1 answers both:

* **Ribbed, not solid.**  A 3 mm top skin on 3 mm ribs, 12 mm deep and open underneath (ribs about every 28 mm both ways, a 3 mm rim round the edge and round each window, a boss at every hole), so every wall is about 3 mm thick and cures and shrinks alike.  One 27.5 mm bay has $I = 976$ mm⁴ against 786 mm⁴ for the same width of the old 7 mm plate, at 8 % less resin (226 cm³ against 245 cm³).  Every corner of the outline is rounded ($r = 5$ mm, the inside corner where the plate narrows too), the windows' corners $r = 8$ mm, and the cradle walls and the post are rounded into the plate ($r = 2$ mm outside; 0.8 mm on the post's front, square on the walls' inner faces, which the AD3 clears by only 1.0 mm).  The top face stays the one datum: no height above it changes.
* **A butt joint instead of the half-lap**, whose two 3.5 mm tongues were the thinnest, most warp-prone parts: each tile ends in a 5 mm wall, the walls are bolted together by **four M3 × 16 screws and nuts** (M3 × 15 nylon as built), one per bay, dropped into slots from the open underside (below), and **two printed keys** on tile A (8 × 3 × 3 mm, backed by ribs) sit in sockets in tile B with 0.15 mm a side and set the top faces flush.
* **Drop-in screws (2026-12-23; not yet printed).**  The tiles as built have 3.4 mm holes in the end walls, and were hard to join: a 16 mm screw had to be fed in sideways inside a 28 mm bay and a nut held on its end, and no screwdriver fits in line with a pan head there.  The holes are now slots open to the underside.  With the base upside down, put each screw together in the fingers (washer, screw, washer, nut a few turns on) and drop it in; the washers sit in 0.8 mm grooves in the walls, two cheeks in tile B (5.8 mm apart) keep the nut from turning, and the short arm of a 2.5 mm hex key turns the socket head in tile A.  Steel is safe here: the joint is 180 mm from the magnet.
* **Engraving 1.0 mm wide and deep**: the outlines of the AD3, the adapter, the AFE, the probe board's edge and the holder's feet, and the labels AD3, PUSH, ADAPTER, AFE and PROBE in **Verdana Bold** at 7 mm with 0.6 mm added letter spacing (letters at least 1.08 mm apart).  Every mark's inside corners are rounded by 0.45 mm, so no wedge of resin between two strokes or two grooves (the triangle inside an A, the notches of N, R and 3, grooves crossing at a sharp angle) ends in a point: each ends in a 0.9 mm round.  A 0.8 mm closing of the finished marks then fills nothing (at most 0.003 mm², pixel noise), and a 0.8 mm opening removes nothing but corner slivers: every stroke and every wall of resin between or inside strokes is at least 0.8 mm.  Every mark is at least 0.87 mm from the plate's edge, a window or a hole, and 0.90 mm from every other mark ([tools/engraving.py](../tools/engraving.py) checks all of it in the build).  The adapter's outline is its top and bottom edges only: its sides would lie on the AD3's front and 1 mm from the AFE's edge.

  *Second review.*  The first rev-3.1 tiles used Arial Black, checked for strokes, gaps between letters and enclosed counters but not for the openings inside a letter or the tips of its counters.  JLC3DP's second review still found walls under 0.8 mm in tile A: the resin tips inside the A's and the 3 (down to 3 µm) and the openings of S and E (0.31 mm).  Verdana's openings are wide, the closing rounds the tips, and [tools/wall_check.py](../tools/wall_check.py) now scans each exported STL the way a print service does (a ray straight in from 400 000 points on the surface, to where it leaves the solid): it finds all of those spots in the old tile A, and none under 0.8 mm in either new tile or the holder.
* **Inserts JLC3DP fits**: the nine M3 holes (four for the AFE, four for the holder, one in the push post) are sized for JLC3DP's threaded-insert service, type **M3\*4\*5** (a 3.6 mm hole 7.0 mm deep, clearance on through), each in a boss with JLC's 3 mm wall and a 14 × 14 mm flat with nothing engraved on it; the plate is 1 mm wider and 5 mm longer than before so that AFE H4's and the holder's far feet's flats clear the edge and the rounded corners.  JLC has no M2 insert, so the probe board's four holes are 2.4 mm clearance holes with a 4.6 × 3.0 mm counterbore underneath.  [insert_drawing.py](../base/insert_drawing.py) writes the 2-D drawing JLC asks for with the order: `base/out/base_tile_A_inserts.pdf` (3 inserts, one of them sideways into the post) and `base_tile_B_inserts.pdf` (6).

### 13.3 Fit checks on the built solids

`base/check_fit.py` places each part as a solid and intersects it with the two tiles (`results/base_fit.json`): **119 of 119 pass.**  Clear: the AD3 at both ends of its travel and at the nominal position; the adapter and its BNCs at both ends; the AFE board with 12 mm of parts above it; the probe board with its underside parts and the aux board; the holder's body and feet.  Must overlap (so the clear checks can fail): the AD3 1.5 mm past its travel hits the post, the AD3 1.2 mm off in Y hits a wall, the holder's feet 0.05 mm low touch the plate (they stand on it), and each joint key 0.25 mm wider or taller hits its socket.  Every M3 insert hole (the push post's included) is open to its 7.0 mm depth with JLC3DP's full 3 mm wall round it and clear through the plate, with its 14 × 14 mm flat unengraved; every M2 hole and counterbore is open, in a solid boss; each of the joint's screws, with its washers and nut already on, drops in from the underside and is clear when tightened, its nut hits the cheeks if turned (as it must), and a 2.5 mm hex key reaches its head and swings 70° (a hexagon needs 60°); the tiles do not overlap; the windows keep 6 mm from every hole and off the joint; and every engraved label and mark passes the 0.8 mm checks above.  The drawing at the top of this section shows the underside, cut 1 mm above it, in its third panel.

### 13.4 What no file records (ASSUMED in `base/geometry.py`)

| Assumption | Value | Why it is safe, and the measurement that settles it |
| :--- | :--- | :--- |
| AD3 header offset from the case centre | 2.0 mm toward −Y (photo) | the walls leave 1.0 mm each side; measure the header slot's centre from one side of the case |
| AD3 front face to the AFE's edge | 61 mm (56–65) | the push screw covers 9 mm; it is whatever the parts give |
| The adapter's feet touch with the AD3 on the plate | the 8 mm feet were set for the AD2's case; as built, 10 mm feet and a 2 mm shim under the AD3 | stand the AD3 and the adapter, on its stock 8 mm feet, on a table: if a foot hangs, add the gap to the AD3's shim (tile A is printed) |
| The AFE level with the adapter | 10 mm standoffs under both (§13.5) | mated, the adapter's feet should rest on the plate; shim the AFE's standoffs with washers if not |
| AD3 back-face USB-C and 5 V jack | 22 mm either side of the centre (photo) | the post is 14 mm wide at the centre |

### 13.5 Printing and hardware

**Order (JLC3DP):** both tiles in **SLA, 9600 resin** (no surface finish needed: the underside is hidden and sanding would blunt the engraving), with the **threaded-insert service**: type M3\*4\*5, 3 in tile A and 6 in tile B, uploading `base/out/base_tile_A_inserts.pdf` and `base_tile_B_inserts.pdf` as the 2-D drawings.  The magnet holder in **MJF, PA12-HP nylon** (Halbach doc section 5.7).  About 154 g and 106 g of resin.  To print the tiles on an FDM printer instead: flat, top face up, PLA or PETG, 4 perimeters, 25–30 % infill, and press in brass M3 heat-set inserts of the same size.

**Hardware:** from two stock kits, one of brass M2/M2.5/M3 standoffs, screws and nuts and one of nylon M3 pan-head screws (6, 8, 10, 12, 15, 20 and 25 mm), nuts and washers, plus four M2 × 12 brass screws, the holder's set screws and the bumpers.  The tiles are printed, so every height is the plate's but in the AD3 chain, where only Digilent's 8 mm adapter feet set the AFE's 8 mm standoffs: both are replaced by the brass kit's 10 mm parts, and the AD3 is raised 2 mm on a shim so that its header stays in line with the adapter's (the 10 mm cradle walls still locate it; the push screw meets its back face 7 mm up instead of 9).  That only adds clearance to the fit checks of §13.3; `base/geometry.py` still describes the 8 mm build the tiles were checked for.  Nothing within 50 mm of the magnet may be steel: the N52 bars pull on it and it distorts B0.  Every screw, nut and standoff here is brass or nylon, so any of them may go anywhere.

| Where | Qty | Part | From |
| :--- | :---: | :--- | :--- |
| Plate | 9 | M3\*4\*5 brass inserts | fitted by JLC3DP |
| BNC adapter | 2 + 2 | M3 × 10 female–female standoffs in place of its 8 mm feet (their holes are for #6 screws), M3 × 6 screws | brass kit |
| AFE | 4 + 4 | M3 × 10+6 male–female standoffs into the inserts, M3 × 6 screws | brass kit |
| AD3 | 4 | the 2 mm shim: self-adhesive rubber discs 2 mm thick and 8–13 mm across (½ in, 12.7 mm, suits both jobs) on the AD3's underside, one near each corner, each inside the 15 mm band along the case's edges (under its own feet, if it has any).  Not a loose sheet: the window under the AD3 is a hole, which the discs stay clear of over the whole 9 mm travel, since it is at least 15 mm inside the case's edges.  §13.4 says how to check the 2 mm | bought |
| Probe | 4 + 4 | M2 × 15 female–female standoffs, M2 × 5 screws on top | brass kit |
| | 4 | M2 × 12 brass pan-head screws up through the counterbores: 9 mm of plate above the counterbore and 3 mm into the standoff (M2 × 10 would leave 1 mm of thread) | bought |
| Holder feet | 4 | M3 × 12: through the 5 mm foot, the full 5 mm insert and 2 mm into the clearance hole below it, 5 mm short of the plate's underside (foot and plate are 17 mm) | nylon kit |
| Joint | 4 + 8 + 4 | M3 × 16 socket head (steel or brass), M3 washers under head and nut, M3 nuts: the walls between the washer grooves, two washers and a nut are 12 mm, so 4 mm of thread stands past the nut (as built: M3 × 15 pan head from the nylon kit, one washer) | bought |
| AD3 push | 1 | M3 × 20, turned with a screwdriver from behind the post: it reaches 12 mm past the 8 mm post, so it covers the AD3's whole travel (an AD3-to-AFE span of 56–65 mm, §13.4) | nylon kit |
| Holder bars | 8 | M3 × 4 (flush) or M3 × 6 (1.6–2.3 mm proud) slotted nylon grub screws, two per bar, in holes printed at the 2.5 mm tap drill and tapped after printing, all tightened before the holder is screwed down (Halbach doc sections 5.5 and 5.7): NACX C1006-9 on Amazon (white nylon, 250 pcs, both lengths), or McMaster-Carr (Set Screws, metric, M3 × 0.5) | bought |
| Tiles | 7 | the same discs as feet, centred on the underside's only solid spots at least 10 mm across (the rim and ribs are 3 mm; a disc wider than its spot also sticks to the rib it meets and bridges the open pocket, and every spot is at least 7 mm from the plate's edge): tile A, under the push post (10 × 16 mm, X −170, Y −36) and on the bosses of AFE H1 and H3 (10 mm, X 4, Y −4 and −88); tile B, on the bosses of AFE H2 and H4 (X 130, Y −4; X 122, Y −88.5) and of the two far holder feet (X 244.4, Y −19.7 and −58.4).  Each disc covers its insert's 3.4 mm through-hole; no screw reaches the underside | bought |
| AFE | a few | M3 washers to shim its standoffs, if the adapter's feet do not rest on the plate once mated | nylon kit |

Without grub screws, the nylon kit's M3 × 6 pan heads will do for the top and side bars, whose faces have nothing near them, but not for the bottom bar's two: stopped against the bar a screw keeps 1.6–2.3 mm of thread outside the 3.5 mm wall, so with its 2.1 mm head it stands about 4 mm proud, and the holder's bottom face is only 3.2 mm above the plate.  For those two, saw the heads off two nylon M3 × 6 screws and cut a slot in each end.

So the order beyond the two kits is 4 × M2 × 12 brass pan-head screws, 8 × M3 × 4 or × 6 nylon grub screws (or none, as above) and 11 self-adhesive rubber discs, 2 mm thick and 8–13 mm across, ½ in for preference (7 feet, 4 under the AD3).  The aux probe board has no screws: the main board's 2×2 header, its posts soldered through the aux board (§12.2), and the holder's paddle slot hold it.

Build and check: `python base\build_base.py`, then `base\check_fit.py`, `base\insert_drawing.py` and, before uploading, `tools\wall_check.py base\out\base_tile_A.stl base\out\base_tile_B.stl magnet_holder\out\halbach_holder.stl` (no wall under 0.8 mm); the drawing above is `base\render_base.py section` (CAD Python) then `base/render_base.py`.

**Cables:**

| Run | Qty | Cable |
| :--- | :---: | :--- |
| AFE ↔ probe: TX+, TX−, RX | 3 | SMA male–male jumpers, RG316, 150 mm (6 in), all three from one listing so that TX+ and TX−, one balanced pair, are the same length (the loops of §13.2 need 84–126 mm) |
| AFE ↔ probe: control | 1 | 8-way 2.54 mm IDC ribbon, a female socket at each end crimped on the same side of the ribbon ("FC-FC"), 10 cm: MECCANIXITY 8-pin 10 cm flat ribbon cable (Amazon, 2 pcs).  The two box headers face the same way on the base (pin 1 at their AD3 end, X 119.2 and 155.2; odd pins on the −Y row), so such a cable runs pin 1 to pin 1: plug both ends with the red stripe at pin 1, keys into the shrouds' slots.  It leaves each socket across the run, and the probe's header is 36 mm further along and 12.6 mm across, so fold the ribbon twice at 45°, once each way, which keeps pin 1 at pin 1 |
| AFE ↔ probe: gradient | 1 | 18 AWG stranded wire, red and black, about 100 mm each, twisted by hand, for the 3–4 A pulses (the MKDS terminals take 0.2–1.5 mm²); ferrules optional |
| BNC adapter ↔ AFE: W1, W2, CH1, CH2 | 4 | BNC male to SMA male, RG316, about 200 mm (8 in); each AFE SMA sits beside the adapter BNC it is cabled to (§12.5) |
| CH1 | 1 | 50 Ω BNC feed-through, male–female, 1 W, at the AD3's CH1 BNC: Pico TA051 or Pasternack PE6008-50.  `U_CH1_DRV` is back-terminated, so without it CH1 reads 6 dB high; W1 set to 50 Ω on the adapter's jumper (§12.7 item 12) |

The pair's and the BNC cables' lengths are not set by any file; they are what the spans above need with some slack.

**Power:** three 3-cell lithium packs (12.6 V full), run from 12.6 V down to about 11 V and not below: the `LT3042` drops out under about 10.4 V and the `EPC2152`s are under their recommended gate supply below 11 V (§12.7 item 7).  Their leads end bare or in ferrules in the 5.08 mm screw terminals.

* **AFE (`J_BAT_AFE`, +12 V / `GND_AFE` / −12 V; 2 A fuses): 2 × TalentCell YB1203000-USB**, 12 V 3000 mAh Li-ion, each with its own protection board and charger; its 12 V output is the raw pack voltage (12.6–9 V) on a 5.5 × 2.1 mm barrel, so each plugs into a 5.5 × 2.1 mm male barrel plug on a harness that is screwed once into the terminal and left there.  The +12 V rail draws about 0.15–0.2 A at rest (the receiver's 108 mA, §11.1, and the `THS3092`'s quiescent current) and the −12 V rail well under 0.1 A, so 12.6 → 11 V lasts several hours.  **The harness (2026-11-29).**  Two packs on one 3-way terminal put two wires, one pack's − and the other's +, under pin 2's single clamp, which never holds both well; so the join is made off the board, in a lever connector, and every clamp holds one wire.  Parts: two male 5.5 × 2.1 mm barrel plugs with screw terminals on the back (the common DC "plug to terminal block" adapters), one **Wago 221-413** three-way lever connector (12–24 AWG, 20 A; the 3-port size in Wago's 221 pocket pack, Amazon), about 30 cm of 18–20 AWG stranded wire in three colours.  Wiring, plug A for +12 V and plug B for −12 V, by the silkscreen: `J_BAT_AFE` pin 1 (+12 V, `BAT_P12`) to A's +; pin 3 (−12 V, `BAT_N12`) to B's −; pin 2 (`GND_AFE`) to one slot of the Wago, A's − to the second and B's + to the third.  Strip 11 mm for the Wago (strands twisted, not tinned; lift the lever, push the copper to the back of the clamp, close it, tug once).  The Wago's clamp springs are steel, so it hangs beside `J_BAT_AFE`, on the AFE and at least about 97 mm from the holder, never towards the probe (the 50 mm rule of the hardware note above).  Label the plugs "+12" and "−12": either pack fits either plug, and the label says which rail a missing pack leaves dead.  Two supplies sharing a ground, not a 24 V string: a pack that cuts out drops only its own rail.  Switch both together, and unplug both packs to charge.
* **Gradient (`J_BAT_GRAD`, `GND_AD3` domain; 7 A slow-blow): a 3S LiPo**, 2200 mAh, 20C or more (44 A), XT60, since a TalentCell's output current could not be confirmed for the 3–4 A pulses; the current the bridge returns at the end of a pulse it simply takes.  Chosen: Zeee 3S 2200 mAh 50C "shorty" with XT60 (Amazon, a pair: one charges while the other runs; JST-XH balance lead).  It plugs into a short 16 AWG XT60 lead of the gender that mates with the pack's, screwed once into `J_BAT_GRAD` and left there: red to pin 1 (+12 V, `BAT_GRAD`), black to pin 2 (`GND_AD3`), checked against the + on the XT60's housing.  BLLNDX XT60 16 AWG leads (Amazon, 4 male and 4 female) do.  16 AWG (1.3 mm²) is the most the terminal takes (1.5 mm²): 14 AWG does not fit.  A LiPo has no protection board, so it gets a plug-in low-voltage alarm on its balance lead, set to 3.6 V a cell (10.8 V, the board's own limit, well before the cells' own): a 1–8S "BX100" checker (AOICRIE 1655, Amazon, a pair, one per pack; 2.7–3.8 V a cell in 0.1 V steps).  It ships set to 3.3 V: press its button to 3.6 V, which it keeps.  The balance plug's black wire goes on its − pin, at the end of the row, the others on 1S–3S; reversed or one pin along, it can be damaged.  It alarms on the lowest cell, so a lagging cell trips it a little before 10.8 V, and it draws a small current, so it comes off the pack between runs; a **SkyRC e3** charger (SK-100081: 100–240 V AC, 2S/3S through the balance plug alone, 1.2 A, so about two hours; the e3S does 2.2 A); and a LiPo charging bag.  Charge on a non-flammable surface, never while the pack is on the board, and never unattended.  The alternative without LiPo is a 3S 18650 pack with a 10 A or larger protection board, 3S2P for preference.

Every lead into a screw terminal (the three battery leads and the gradient pair) ends in about 6 mm of freshly stripped, twisted strands, or in a ferrule crimped over them (1.5 mm² for 16 AWG).  A solder-dipped tip, stiff and silver as many ready-made leads come, is cut off first: solder creeps under the clamp's pressure and the joint works loose.  Check each battery lead's polarity with a meter once, when it is made.  A reversed one does no harm, since every rail has a reverse-polarity MOSFET (§12.7 item 7), but its rail stays off.

The AD3 runs from its own USB-C cable; its ground is the gradient battery's negative, by design.

**Tools:**

| Tool | For |
| :--- | :--- |
| Phillips #1 (PH1) | every M3 pan head: the brass kit's M3 × 6 (AFE, adapter) and the nylon kit's M3 × 12, × 20 (holder feet, push screw) |
| Phillips #0 (PH0) | the M2 × 5 and M2 × 12 (probe); a small flat blade if the M2 kit's heads are slotted |
| Flat blade, 0.6 × 3.5 mm | the Phoenix MKDS screw terminals (batteries, gradient) |
| Flat blade, 2–2.5 mm | the slotted nylon grub screws: narrower than the 3 mm screw, to follow it into its hole |
| 2.5 mm hex key | the joint's socket-head screws, with its short arm |
| 5.5 mm wrench or nut driver | the joint's M3 nuts, on tiles without the cheeks that hold them; the kit's hex standoffs need only fingers and a small turn |
| M3 × 0.5 tap and handle | the holder's eight set-screw holes, once, before the bars go in |
| Flush cutters, wire stripper, multimeter | the leads: solder-dipped tips off, 6 mm stripped, polarity checked |
| Optional: ferrule crimper; 8 mm (5/16 in) wrench | ferrules on the leads; the SMAs, which finger-tight serves at these frequencies |

A precision screwdriver set covers PH0, PH1 and the 2–2.5 mm blade; the 3.5 mm terminal blade is apart.

**Assembly aids:** a non-magnetic push rod and a compass or marked magnet for the bars (Halbach doc section 5.7), and the 5 mm NMR tube.
