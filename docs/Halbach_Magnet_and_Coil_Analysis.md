# Modernized EECS 397 NMR Magnet & RF Coil Analysis

## 1. Executive Summary & Selected Design Point

To modernize the EECS 397 pulsed NMR spectrometer alongside the Digilent Analog Discovery 3 (AD3), we evaluated low-cost permanent-magnet Halbach dipoles ($<\$14$ magnet cost) and zero-hand-winding RF probe coils using the 3-D magnetostatic and PEEC solvers in `MRSpinDynamics` ([`magnetostatics.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py), [`coil_peec.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_peec.py), and [`coil_properties.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_properties.py)).

### Selected Baseline Configuration
- **Magnet**: 4-bar Halbach dipole using four **K&J Magnetics `BX044-N52`** square neodymium bars ($1^{\prime\prime} \times 1/4^{\prime\prime} \times 1/4^{\prime\prime} = 25.4\text{ mm} \times 6.35\text{ mm} \times 6.35\text{ mm}$, Grade N52, $B_r = 1.48\text{ T}$, magnetized through thickness, $\$3.30\text{ each} = \mathbf{\$13.20\text{ total}}$).
  - Square pockets in the 3D-printed holder mechanically lock all 4 bars against Halbach magnetic torque (eliminating the rotational slip of cylindrical rods) and increase the bore field by **$\sim 24\text{--}26\%$** ($\frac{4}{\pi} = 1.273\times$ cross-sectional area).
- **Bore Inner Diameter**: **$D_{\text{bore}} = 11.0\text{ mm}$** (bar center radius $R_c = 8.675\text{ mm}$, minimum 3D-printed corner post thickness $g_{\text{corner}} = 3.29\text{ mm}$).
  - **Center Field $B_0(0)$**: **`473.7 mT`**
  - **$^1\text{H}$ Larmor Frequency $f_0(0)$**: **`20.17 MHz`**
  - **Axial Homogeneity**: $\pm 0.1\%$ ($1000\text{ ppm}$) over $\Delta z = 1.82\text{ mm}$; $\pm 1.0\%$ over $\Delta z = 5.60\text{ mm}$ ($0.79\%$ droop over a $5\text{ mm}$ sample length).
- **RF Probe Coil**: **Coilcraft `2929SQ` Series Square Air-Core SMD Inductor** (`2929SQ-331` [$330\text{ nH}$] to `2929SQ-501` [$500\text{ nH}$], datasheet 1515sq.pdf).
  - **Zero Hand-Winding & Direct $5\text{ mm}$ NMR Tube Fit**: The `2929SQ` has an outer envelope of $7.49\text{ mm} \times 7.24\text{ mm}$ ($10.42\text{ mm}$ diagonal, fitting cleanly inside the $11.0\text{ mm}$ bore) and a clear hollow interior of **$\sim 6.05\text{ mm} \times 5.80\text{ mm}$**, allowing a **standard $5\text{ mm}$ glass NMR tube ($\text{OD} = 4.95\text{ mm}$)** to slide straight through the surface-mounted inductor along the bore axis.
  - **RF Performance at $20.17\text{ MHz}$**: Unloaded $Q \approx \mathbf{114}$, $B_1$ homogeneity **$1.2\%\text{--}2.9\%$ RMS** across a $5\text{ mm}$ sample plug, requiring only **$0.37\text{--}0.44\text{ W}$** of peak RF transmit power for a $t_{90} = 7.0\,\mu\text{s}$ $90^\circ$ pulse.

---

## 2. 4-Element Halbach Dipole Analysis (`D4X0DIA-N52` Cylinders vs. `BX044-N52` Square Bars)

### 2.1 Scripts & Generated Artifacts
- **Simulation Script**: [model_halbach_bore.py](../model_halbach_bore.py)
- **Cylindrical-Rod (`D4X0DIA-N52`) Plot & Report**:
  - [halbach_d4x0dia_n52_bore_analysis.png](../results/halbach_d4x0dia_n52_bore_analysis.png)
  - [halbach_d4x0dia_n52_bore_report.json](../results/halbach_d4x0dia_n52_bore_report.json)
- **Square-Bar (`BX044-N52`) Plot & Report**:
  - [halbach_bx044_n52_bore_analysis.png](../results/halbach_bx044_n52_bore_analysis.png)
  - [halbach_bx044_n52_bore_report.json](../results/halbach_bx044_n52_bore_report.json)

### 2.2 Geometric Relationships
For four magnets of width/diameter $w = 6.35\text{ mm}$ ($1/4^{\prime\prime}$) and length $L = 25.4\text{ mm}$ ($1^{\prime\prime}$) placed at $\phi_k \in \{0^\circ, 90^\circ, 180^\circ, 270^\circ\}$ around an inscribed circular bore of diameter $D_{\text{bore}}$, the magnet center radius is:
$$R_c = \frac{D_{\text{bore}} + w}{2} = \frac{D_{\text{bore}}}{2} + 3.175\text{ mm}$$
- For **cylindrical rods (`D4X0DIA-N52`)**, adjacent rods touch at $D_{\text{bore},\min} = (\sqrt{2}-1)w = 2.63\text{ mm}$, and the gap between adjacent cylinders is $\sqrt{2}R_c - w$.
- For **axis-aligned square bars (`BX044-N52`)**, the inner corners of adjacent bars sit at $(D_{\text{bore}}/2, w/2)$ and $(w/2, D_{\text{bore}}/2)$. They meet corner-to-corner at **$D_{\text{bore},\min} = w = 6.35\text{ mm}$** (forming a closed $6.35\text{ mm} \times 6.35\text{ mm}$ square box), and for $D_{\text{bore}} > 6.35\text{ mm}$ the corner-to-corner clearance for the 3D-printed holder web is:
  $$g_{\text{corner}} = \frac{D_{\text{bore}} - 6.35\text{ mm}}{\sqrt{2}}$$

### 2.3 On-Axis Field Distribution vs. Bore Inner Diameter (`BX044-N52` vs. `D4X0DIA-N52`)

| Bore ID $D_{\text{bore}}$ ($\text{mm}$) | Bar Center $R_c$ ($\text{mm}$) | Corner Gap $g_{\text{corner}}$ ($\text{mm}$) | Square Bar $B_0(0)$ ($\text{mT}$) | Cylinder $B_0(0)$ ($\text{mT}$) | Field Boost ($B_{\text{sq}}/B_{\text{cyl}}$) | Square Bar $^1\text{H}$ $f_0(0)$ ($\text{MHz}$) | $\pm 0.1\%$ ($1000\text{ ppm}$) Zone $\Delta z$ ($\text{mm}$) | $\pm 1.0\%$ Zone $\Delta z$ ($\text{mm}$) | Droop over $5\text{ mm}$ Sample ($\text{mT}$ / $\%$) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`6.35`** ($1/4^{\prime\prime}$) | `6.350` | `0.00` (touch) | **`860.4`** | `723.4` | `1.189×` | **`36.64`** | `2.63` | `7.72` | `3.27 mT` (`0.38%`) |
| **`7.50`** | `6.925` | `0.81` | **`735.0`** | `607.0` | `1.211×` | **`31.30`** | `2.35` | `7.04` | `3.48 mT` (`0.47%`) |
| **`8.50`** | `7.425` | `1.52` | **`644.3`** | `526.1` | `1.225×` | **`27.43`** | `2.16` | `6.54` | `3.61 mT` (`0.56%`) |
| **`10.00`** | `8.175` | `2.58` | **`533.8`** | `430.7` | `1.239×` | **`22.73`** | `1.94` | `5.93` | `3.72 mT` (`0.70%`) |
| **`11.00`** | **`8.675`** | **`3.29`** | **`473.7`** | **`380.2`** | **`1.246×`** | **`20.17`** | **`1.82`** | **`5.60`** | **`3.73 mT` (`0.79%`)** |
| **`11.50`** | `8.925` | `3.64` | **`447.0`** | `357.9` | `1.249×` | **`19.03`** | `1.77` | `5.45` | `3.73 mT` (`0.83%`) |
| **`13.00`** | `9.675` | `4.70` | **`378.1`** | `301.1` | `1.256×` | **`16.10`** | `1.63` | `5.08` | `3.66 mT` (`0.97%`) |
| **`15.00`** | `10.675` | `6.12` | **`306.6`** | `243.0` | `1.262×` | **`13.05`** | `1.50` | `4.71` | `3.47 mT` (`1.13%`) |
| **`20.00`** | `13.175` | `9.65` | **`191.8`** | `151.1` | `1.269×` | **`8.17`** | `1.33` | `4.18` | `2.76 mT` (`1.44%`) |
| **`25.00`** | `15.675` | `13.19` | **`127.5`** | `100.2` | `1.272×` | **`5.43`** | `1.26` | `3.98` | `2.02 mT` (`1.58%`) |

---

## 3. Critical Verification of Thin PCB Washer Coils ($1.6\text{ mm}$) vs. Solenoids

### 3.1 Why a Single $1.6\text{ mm}$-Thick PCB Washer Has Poor $B_1$ Confinement
- **Verification Script**: [verify_washer_b1_confinement.py](../verify_washer_b1_confinement.py)
- **Diagnostic Figure**: [washer_coil_b1_confinement.png](../results/washer_coil_b1_confinement.png)
- **Data Report**: [washer_coil_b1_confinement.json](../results/washer_coil_b1_confinement.json)

In our initial multi-architecture screening ([model_coil_candidates.py](../model_coil_candidates.py)), the PCB washer entry stacked 8 layers across $z \in [-2.1\text{ mm}, +2.1\text{ mm}]$ ($4.2\text{ mm}$ height, nearly three $1.6\text{ mm}$ boards). When we instead model an actual **single $1.6\text{ mm}$-thick 4-layer PCB washer** ($z \in [-0.75\text{ mm}, +0.75\text{ mm}]$, $r_{\text{in}} = 2.75\text{ mm}$, $r_{\text{out}} = 3.85\text{ mm}$) around a standard $5\text{ mm}$ NMR tube ($\text{ID} = 4.20\text{ mm}$), two severe field-confinement problems appear:
1. **Mid-Plane Radial Crowding ($+39.1\%$ Wall Spike)**: Because the coil height ($1.6\text{ mm}$) is much smaller than its diameter ($\sim 6.6\text{ mm}$), it acts like a single current ring. At $z = 0$, the axial RF field $B_{1z}(r, 0)$ at the inner wall of the $5\text{ mm}$ NMR tube ($r = 2.1\text{ mm}$) is **$1.391\times$ higher** than at the tube axis ($r = 0$), while at $z = \pm 2.5\text{ mm}$ it drops to $0.41\times$, yielding a **$3.40 : 1$ max/min $B_1$ variation** (`28.9%` RMS spread) within just a $5\text{ mm}$ sample plug.
2. **Unconfined Axial Dipole Tails & Nutation Washout**: Along the continuous liquid column of a $5\text{ mm}$ NMR tube, $B_{1z}(0, z) \propto (\bar{a}^2 + z^2)^{-3/2}$ has a $5.16\text{ mm}$ FWHM and $12.79\text{ mm}$ $10\%$-width. Combining radial crowding at $z=0$ with the axial tails washes out the $270^\circ / 90^\circ$ nutation inversion ratio to **`-0.100`** (compared to **`-0.496`** for a $6\text{ mm}$ solenoid) and reduces $5\text{ mm}$-plug CPMG refocusing efficiency to **`80.8%`** (vs. **`98.4%`** for a solenoid).

| Washer / Solenoid Configuration ($5\text{ mm}$ Tube, $\text{ID} = 4.2\text{ mm}$) | Total Height ($\text{mm}$) | Mid-Plane Wall/Center Ratio $B_1(2.1\text{ mm},0)/B_1(0,0)$ | $B_1$ RMS Spread ($5\text{ mm}$ Plug) | Max/Min $B_1$ ($5\text{ mm}$ Plug) | Nutation Inversion ($270^\circ/90^\circ$, Continuous Tube) | Nutation Inversion ($270^\circ/90^\circ$, $5\text{ mm}$ Plug) | CPMG Refocusing Efficiency ($5\text{ mm}$ Plug) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Single $1.6\text{ mm}$ 4L PCB Washer** | `1.6` | **`1.391`** (spike) | **`28.9%`** | **`3.40×`** | **`-0.100`** (washed out) | `-0.503` | `80.8%` |
| **2. Two Flush $1.6\text{ mm}$ PCB Washers** | `3.3` | `1.222` | `19.3%` | `2.32×` | `-0.261` | `-0.739` | `90.0%` |
| **3. Helmholtz Pair of $1.6\text{ mm}$ Washers** ($\Delta z = 3.3\text{ mm}$) | `4.8` | **`0.915`** | **`6.7%`** | **`1.45×`** | **`-0.450`** | **`-0.958`** | **`98.4%`** |
| **4. Four Stacked $1.6\text{ mm}$ PCB Washers** | `6.9` | **`1.069`** | **`5.7%`** | **`1.32×`** | **`-0.475`** | **`-0.970`** | **`98.8%`** |
| **5. Reference $6.0\text{ mm}$ Solenoid** | `6.0` | **`1.066`** | **`6.8%`** | **`1.37×`** | **`-0.496`** | **`-0.958`** | **`98.4%`** |

*(To make a PCB washer coil perform like a solenoid, one must either space two $1.6\text{ mm}$ boards by the Helmholtz distance $\Delta z \approx 3.3\text{ mm}$ or stack four boards to $6.9\text{ mm}$ height.)*

---

## 4. Recommended Solution: Coilcraft `2929SQ` Air-Core Inductor Inside the $11\text{ mm}$ Bore

### 4.1 Scripts & Generated Artifacts
- **Datasheet**: 1515sq.pdf (`1515SQ`, `2222SQ`, `2929SQ` Square Air Core Inductors)
- **Simulation Script**: [model_coilcraft_2929sq.py](../model_coilcraft_2929sq.py)
- **Figure**: [coilcraft_2929sq_11mm_bore.png](../results/coilcraft_2929sq_11mm_bore.png)
- **Data Report**: [coilcraft_2929sq_11mm_bore.json](../results/coilcraft_2929sq_11mm_bore.json)

### 4.2 Why `2929SQ` Is Ideal for the $11.0\text{ mm}$ Bore and Standard $5\text{ mm}$ NMR Tubes
From Page 2 of 1515sq.pdf, the `2929SQ` series (`330 nH` to `500 nH`) is a machine-wound, self-supporting square air-core solenoid with:
- **Outer Cross-Section ($B \times C$)**: $7.49\text{ mm} \times 7.24\text{ mm}$ (corner diagonal $= 10.42\text{ mm} < 11.0\text{ mm}$ bore diameter).
- **Clear Inner Square Opening**: Subtracting $2 \times d_{\text{wire}}$ ($\sim 1.4\text{ mm}$) leaves an unobstructed **$\sim 6.05\text{ mm} \times 5.80\text{ mm}$** square tunnel all the way through the inductor.
- **Direct $5\text{ mm}$ NMR Tube Fit**: A standard $5\text{ mm}$ glass NMR tube ($\text{OD} = 4.95\text{ mm}$, $\text{ID} = 4.20\text{ mm}$) slides directly through the center of the `2929SQ` inductor with $\sim 0.4\text{--}0.5\text{ mm}$ radial clearance on all four sides!
- **Standard SMD Mounting on a Slide-In PCB Paddle**: Because the `2929SQ`'s stripped/tinned solder feet sit on the bottom face ($y = -3.62\text{ mm}$) parallel to the coil axis ($z$), soldering the `2929SQ` onto its standard 2-pad SMD footprint on a vertical PCB paddle automatically aligns the coil's bore axis with the magnet's $z$-axis.

### 4.3 Performance of `2929SQ` & `2222SQ` Inductors at $D_{\text{bore}} = 11.0\text{ mm}$ ($B_0 = 473.7\text{ mT}$, $f_0 = 20.17\text{ MHz}$)

| Coilcraft Part | $L$ ($\text{nH}$) | Length $A$ ($\text{mm}$) | Outer $B \times C$ ($\text{mm}$) | Clear Inner ID ($\text{mm}$) | Max Tube OD ($\text{mm}$) | $Q$ at $20.2\text{ MHz}$ | $R_{\text{ac}}$ ($\Omega$) | $C_{\text{tune}}$ ($\text{pF}$) | $B_{1z}/I$ ($\text{mT/A}$) | Wall/Center Ratio | $B_1$ RMS Spread ($5\text{ mm}$ Plug) | Peak $I_{\text{pk}}$ / $P_{\text{pk}}$ / $V_{\text{pk}}$ ($t_{90}=7\,\mu\text{s}$) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`2222SQ-161`** | `160` | `7.37` | `5.59 × 5.69` | `4.39 × 4.49` | `4.0` | `88.9` | `0.228` | `389.1` | `1.359` | `1.031` | `6.5%` | `1.23 A` / **`0.17 W`** / `25.0 V` |
| **`2222SQ-221`** | `220` | `9.91` | `5.59 × 5.69` | `4.39 × 4.49` | `4.0` | `88.9` | `0.314` | `283.0` | **`1.550`** | **`1.013`** | **`2.8%`** | `1.08 A` / **`0.18 W`** / `30.2 V` |
| **`2929SQ-331`** | **`330`** | **`10.29`** | **`7.49 × 7.24`** | **`6.05 × 5.80`** | **`5.0`** | **`114.3`** | **`0.366`** | **`188.7`** | **`1.180`** | **`1.025`** | **`2.9%`** | `1.42 A` / **`0.37 W`** / `59.5 V` |
| **`2929SQ-391`** | **`390`** | **`12.32`** | **`7.49 × 7.24`** | **`6.05 × 5.80`** | **`5.0`** | **`114.3`** | **`0.432`** | **`159.6`** | **`1.213`** | **`1.015`** | **`1.7%`** | `1.38 A` / **`0.41 W`** / `68.4 V` |
| **`2929SQ-431`** | **`430`** | **`13.21`** | **`7.49 × 7.24`** | **`6.05 × 5.80`** | **`5.0`** | **`114.3`** | **`0.477`** | **`144.8`** | **`1.234`** | **`1.013`** | **`1.4%`** | `1.36 A` / **`0.44 W`** / `74.1 V` |
| **`2929SQ-501`** | **`500`** | **`14.00`** | **`7.49 × 7.24`** | **`6.13 × 5.88`** | **`5.0`** | **`114.3`** | **`0.554`** | **`124.5`** | **`1.342`** | **`1.011`** | **`1.2%`** | `1.25 A` / **`0.43 W`** / `79.2 V` |
