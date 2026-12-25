# Modernized EECS 397 NMR Magnet & RF Coil Analysis

## 1. Executive Summary & Selected Design Point

To modernize the EECS 397 pulsed NMR spectrometer alongside the Digilent Analog Discovery 3 (AD3), we evaluated low-cost permanent-magnet Halbach dipoles ($<\$14$ magnet cost) and zero-hand-winding RF probe coils using the 3-D magnetostatic and PEEC solvers in `MRSpinDynamics` ([`magnetostatics.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/magnetostatics.py), [`coil_peec.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_peec.py), and [`coil_properties.py`](https://github.com/supertjhok/MRSpinDynamics/blob/main/PythonSpinDynamics/src/spin_dynamics/fields/coil_properties.py)).

> [!IMPORTANT]
> **Revision 3 (2026-10-19):** the printed holder (section 5) puts a wall in front of every bar, so the bars sit at $R_c = 9.099$ mm instead of 8.675 mm: **$B_0 = 429.6$ mT, $f_0 = 18.29$ MHz** (horizontal, same homogeneity).  The figures below are the rev-2 design point; the RF chain must be retuned for the new $f_0$ (section 5.3).

> [!NOTE]
> **Revision 4 candidate (2026-10-31, modelled only):** an eight-bar Halbach dipole of ten 1/4" x 1/4" x 2" N45 bars in hand, about 1,250 ppm over the water sample at 20.3 MHz (rev 3: 28,460 ppm), in the same bore: [Magnet_Rev4_Eight_Bar_Halbach.md](Magnet_Rev4_Eight_Bar_Halbach.md).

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

---

## 5. Revision 3: The 3D-Printed Magnet Holder (`magnet_holder/`)

The holder is a parametric model.  [geometry.py](../magnet_holder/geometry.py) holds every dimension; the B0 simulation ([simulate_b0.py](../magnet_holder/simulate_b0.py), `MRSpinDynamics`) and the CAD model ([build_holder.py](../magnet_holder/build_holder.py), build123d / OpenCascade) both import it, so the magnets the field is computed for are the pockets that get printed.  [check_fit.py](../magnet_holder/check_fit.py) checks the built solid by boolean overlap.

| File | What it is |
| :--- | :--- |
| [halbach_holder.step](../magnet_holder/out/halbach_holder.step), [halbach_holder.stl](../magnet_holder/out/halbach_holder.stl) | the holder, ready to print |
| [magnet_holder_views.png](../results/magnet_holder_views.png) | 3D views, the z = 0 section and the engraved far face |
| [magnet_holder_b0.png](../results/magnet_holder_b0.png), [magnet_holder_b0.json](../results/magnet_holder_b0.json) | B0 re-simulation, forces, tolerances, layout trade-off |

```
python magnet_holder/simulate_b0.py                                       # B0, forces (asserts B0 horizontal)
python magnet_holder/build_holder.py    # STEP + STL
python magnet_holder/check_fit.py       # fits (exits non-zero on any overlap)
```

Frame: x horizontal (across the probe boards), y up, z along the bore with +z toward the probe board's base.

### 5.1 Material at the bore and between the pockets

In the rev-2 geometry ($R_c = 8.675$ mm, $D_\text{bore} = 11.0$ mm) each bar's inner face was tangent to the bore circle: **zero wall** in front of every magnet.  The probe stack does not need the full circle: the boards reach only $|y| \le 4.48$ mm and the coil body $|x| \le 3.745$ mm, and the circle is tight only at the stack's corners (about $60^\circ$ off horizontal).  The printed bore is therefore the 11.0 mm circle **with flats** above and below the boards ($|y| = 4.88$) and beside the coil ($|x| = 4.245$), and the wall in front of each bar stands on a flat:

| Where | Rev 3 | Load it carries |
| :--- | :---: | :--- |
| Bore-side wall, top/bottom bars | **0.90 mm** | set-screw preload only: these bars are pushed **outward** by 16.6 N |
| Bore-side wall, side bars | **1.54 mm** | the side bars are pulled **inward** by 13.9 N each (bending stress about 1 MPa) |
| Web between adjacent pockets | **3.19 mm** | |
| Outer wall (set screws) | 3.5 mm | |
| Closed far end of the pockets | 3.2 mm | |
| Board face to flat / coil side to flat | 0.40 / 0.50 mm | board corner to bore 0.32 mm, coil corner 0.29 mm (as in the bore-fit check) |

The holder is printed in MJF nylon (JLC3DP PA12-HP, section 5.7), which holds about $\pm 0.3$ mm and prints holes small.  The flats were first 0.30 / 0.40 mm from the boards and the coil, with 1.00 / 1.64 mm walls; each flat has since moved 0.1 mm away from the stack and each wall is 0.1 mm thinner, so the pocket floors, and every bar, are exactly where they were and the field results below stand.  0.90 mm is still above JLC3DP's 0.8 mm minimum wall for nylon.

Magnetic forces (equivalent surface charge on each bar's two magnetised faces, in the field of the other three; no torque on any bar, no axial force).  Corrected 2026-10-31: the first version sampled 90 % of each face and gave 12.9 / 14.8 N; the whole-face figures agree with an exact face-to-face calculation (`magnet_holder/model_octet_forces.py`).

### 5.2 Oversized pockets and the self-centring seat

Sintered NdFeB bars are often further off nominal size than the catalogue $\pm 0.1$ mm, so the pockets are **7.05 mm square (0.35 mm per side over nominal)**.  A bar loose in an oversized pocket is not where the field was computed:

* left free, the side bars (pulled in) and the top/bottom bars (pushed out) would sit a pocket clearance apart and break the four-fold symmetry;
* sideways, one bar 0.35 mm off-centre nearly doubles the field spread over the sample (25.7 k to 47 k ppm), and all four slipping the same way tilts B0 by 4.3 deg off horizontal.

So each bar is **seated**: two set screws push it inward onto the two bore-side corners of its pocket, which are **30-degree bevels**.  The bar's two inner edges land on the bevels, which centres it sideways whatever its width; the bevels are also the slot-corner stress relief, and the outer pocket corners are rounded ($r = 0.7$ mm).  A 30-degree bevel moves a bar only 0.58x as far radially as its width error (a 45-degree one would move it 1:1).  The seat centres bars from **6.10 to 6.60 mm** wide; the fit check covers both ends of that range.

### 5.3 B0 re-simulated (all four bars at one radius)

The user chose the four-fold symmetric layout, so the field over the sample stays as uniform as rev 2's.  Seated nominal bars sit at $R_c = 9.099$ mm:

| | Rev 2 (zero wall) | **Rev 3 holder** |
| :--- | :---: | :---: |
| Bar centre radius | 8.675 mm | **9.099 mm** (all four) |
| $B_0$ at the centre | 473.7 mT | **429.6 mT** |
| Direction | +x | **+x, horizontal** (angle $< 10^{-14}$ deg; `simulate_b0.py` asserts it) |
| $^1$H $f_0$ | 20.17 MHz | **18.29 MHz** |
| Axial $\pm 0.1$ % / $\pm 1$ % length | 2.0 / 5.8 mm | 1.8 / 5.4 mm |
| Spread over the water sample ($r \le 2.1$, $\lvert z \rvert \le 2.5$ mm) | 25.5 k ppm | 25.7 k ppm |

**As built:** a gaussmeter read **407 mT at the centre and 412 mT at the peak** (17.3–17.5 MHz), and the water echoes are strongest near 17.46 MHz.  That is about 5 % below the calculated 429.6 mT, most likely because the model takes the top of the N52 grade's Br.

**Magnet size tolerance** (bars of another width seat at another radius and carry more or less flux): 6.10 mm bars give 415.9 mT (17.71 MHz), 6.60 mm bars 442.8 mT (18.85 MHz).

**The layout trade-off** (top/bottom bars at the minimum radius their bore-side wall allows): moving the side bars in toward the coil raises B0 but breaks the symmetry.

| Side-bar radius | $B_0$ | $f_0$ | Spread over the sample |
| :---: | :---: | :---: | :---: |
| 8.46 mm (closest the side walls allow) | 465.9 mT | 19.84 MHz | 53.4 k ppm |
| 8.75 mm | 448.7 mT | 19.11 MHz | 40.6 k ppm |
| **9.10 mm (symmetric: chosen)** | **429.6 mT** | **18.29 MHz** | **25.7 k ppm** |

> [!IMPORTANT]
> **The RF chain was tuned for 20.17 MHz and the magnet now gives 18.29 MHz** (17.7–18.9 MHz with the bar tolerance).  The receiver band-pass is retuned for that whole band (43 pF; RF doc section 7.3).  The probe's tank and match are retuned too ($C_1$ = 180 pF + 5–30 pF trimmer, $C_{2a} = C_{2b}$ = 47 pF; RF doc section 7.4): the trimmer reaches 18.29 MHz and 18.85 MHz, while a 17.71 MHz magnet (6.60 mm bars) needs about 22 pF more in parallel with $C_1$.

### 5.4 Verifying the pocket positions give a horizontal B0

The probe boards' gradient is $\partial B_x / \partial x$ with the wires across the board width (`analyze_four_wire_z_gradient.py`), so B0 must lie along x: horizontal, in the plane of the boards.  The Halbach $k = 2$ rule (MRSpinDynamics `halbach_dipole_magnets`) magnetises a bar at azimuth $\phi$ at $2\phi$: for B0 along +x the pockets sit **on the axes** (top, bottom, sides; not at 45 deg), the side bars point **+x** and the top/bottom bars **-x**, all four horizontal.  The holder's feet are on the -y side, so its "horizontal" is the bench's.  Reversing one bar drops B0 to 183 mT (a side bar) or 246 mT (top or bottom), which is why the orientation is engraved.

### 5.5 Features

* **Blind pockets**, open at +z (the insertion face), closed at -z: the end wall is every bar's axial stop, so the four bars line up by pushing them home.  Lead-in chamfers at the openings, on every side but the bore-side floor: there a 0.6 mm lead-in would thin the 0.9 mm wall to the bore to a 0.3 mm lip at the face (the wall scan below found it).
* **Set screws**: two M3 tap holes (2.5 mm) per bar on the outer surface, 13 mm apart along the bar, pushing it onto its seat.  The top/bottom bars' two screws carry 8.3 N each against the magnetic push.  **Use non-magnetic screws** (nylon or brass; not steel, which is pulled toward the N52 bars and shifts the field).  Tap after printing.  A screw meets its bar 3.7–4.4 mm below the surface: the 3.5 mm wall plus 0.23–0.88 mm to a seated bar 6.60–6.10 mm wide (`geometry.py` `seat_gap`), the first 0.5 mm being the tap's entry chamfer.  So every length long enough to reach engages the same 3.0 mm of thread, and the length only sets how far the screw stands out: an **M3 x 4 grub screw** sits within 0.3 mm of the surface (0.27 mm proud with a 6.60 mm bar, 0.38 mm below with a 6.10 mm one); an M3 x 6 stands 1.6–2.3 mm proud, which the bottom face, 3.2 mm above the base plate, still clears by 0.9 mm.  A pan head does not clear there: head and thread stand about 4 mm out.  (Until 2026-11-08 this said an M3 x 6 sits below the surface.)
* **Paddle slots**: the end wall takes the tips of both probe paddles (the main board below the coil, the aux board above), 5.5 x 1.1 mm slots 1.6 mm deep, so the tips are held in the bore at the far end; the probe's base is held by its standoffs.
* **Tube path**: a 5.3 mm hole with an entry chamfer on the axis of the end wall, between the two slots: the 5 mm NMR tube slides in from the far end, between the boards and through the coil.
* **Orientation markings**, engraved 1.0 mm deep in Verdana Bold with every inside corner rounded by 0.45 mm (as the base's labels, RF doc section 13.2), each bar's on its own outer face and **all as pole letters** (no arrows, whose N → S or S → N reading is a convention): each letter sits over the side of its bar where that pole is.  On the side faces (bars magnetised through the face) the pole that faces out, **N** on the right ($+x$) face and **S** on the left; on the top and bottom faces (bars magnetised along x) an **N** at the $-x$ end and an **S** at the $+x$ end, either side of the set screws.  The only arrow is on the far face, above the tube hole: **B0**, along $+x$.  JLC3DP flagged the first markings (0.5 mm deep, 0.16 mm strokes in the 1.6 mm "arrows: S->N" legend, and arrowheads 0.05 mm from the pocket lead-ins on the insertion face, whose 2.1 mm strips leave no room for a printable mark): every stroke and every wall of material between or inside strokes is now at least 0.8 mm, and every mark has at least 0.88 mm of material to the nearest pocket, hole, slot, chamfer or edge (`check_fit.py`, section 5.6).
* **Feet**: two flanges under the ends put the bore axis **19.48 mm above the base plate**, the coil centre of a main probe board on **15 mm M2 standoffs** (15 + 0.8 board + 0.06 solder + 3.62 half coil).  M3 clearance holes outside the body screw it down.  `STANDOFF_H` in `geometry.py` changes it for other standoffs (the build refuses one too short for the body).

### 5.6 Fit checks on the built solid

`check_fit.py` intersects the holder with each part that goes into it and requires zero overlap: every bar seated at 6.10, 6.35 and 6.60 mm width, and 0.3 mm long; both probe boards with their tips in the slots; the coil; the NMR tube along the whole holder; and every set-screw hole open into its pocket.  It also requires that a bar 0.02 mm past its seat **does** touch the bevels (the seat holds it), and, so that the checks can fail, that a too-wide bar and a paddle pushed past its slot bottom do overlap.  Each engraved mark must have 0.8 mm of material between it and any cavity, chamfer or edge below its face (measured solid to solid against the unengraved body; a letter moved onto the body's rounded corner must fail, and does at 0.32 mm), and its strokes and every wall of material between or inside them must be 0.8 mm or more ([tools/engraving.py](../tools/engraving.py)).  All pass.  Separately, [tools/wall_check.py](../tools/wall_check.py) scans the exported STL for any wall under 0.8 mm, as a print service's review does: none (the committed rev-3.1 holder had the pocket lead-ins' 0.3 mm lips and the tips inside its Arial Black letters).

### 5.7 Printing and assembly

* **Material**: MJF nylon, JLC3DP **PA12-HP** (tough enough for the set screws' preload without cracking, and it does not creep under a constant 14–17 N the way PLA does).  Fully dense, so no infill settings.  Natural grey is fine; dyeing adds cost and nothing else.  An FDM print still works (PETG or ASA, 4 perimeters, 40 % infill or more, far end down on the bed).
* **Tolerance**: MJF holds about $\pm 0.3$ mm and prints holes small, which is why the bore's flats stand 0.4 / 0.5 mm off the stack (section 5.1).  If the probe still binds, ease the flats with a file; the pockets have 0.35 mm a side and the bevel seat takes up the rest.
* **Insert the bars one at a time, through the insertion guide (section 5.8)**, with a non-magnetic push rod, each with its poles where the letters on its outer face say: the top and bottom bars N face toward $-x$ (under the engraved N), the right bar N face out, the left bar S face out (find the N face with a compass or a marked magnet); tighten its two set screws before the next.  Do it all before the holder is screwed to the base: the bottom bar's screws are then 3.2 mm above the plate, with no room for a screwdriver.  The side bars are drawn in and the top/bottom bars pushed out as the array fills.

### 5.8 The insertion guide

![The insertion guide: in use, in section, its loading face, and the pull on each magnet](../results/magnet_holder_v1_guide.png)

**Why.**  The v1 holder was first filled by hand.  The first bar went in easily; each later one was pulled toward the bars already there.  `model_v1_assembly.py` slides each bar in with the ones before it seated (the surface-charge model of [the eight-bar magnet](Magnet_Rev4_Eight_Bar_Halbach.md), section 7):

| Bar, in filling order | Sideways pull, largest | Along the bore, largest | Push needed (friction 0.2-0.5) |
|---|---|---|---|
| 1 right | none | none | none |
| 2 left | 3.7 N | 1.3 N, pulled in | 1-2 N |
| 3 top | 14.0 N | 1.4 N, pushed out | 4-9 N |
| 4 bottom | 16.6 N | 1.9 N, pushed out | 5-10 N |

These are for a bar on its own line, where it feels under 0.5 N until its leading end is within 5 mm of the holder's face.  Off that line, toward a seated bar, the pull is larger and grows as the bar moves, so a bar held in the fingers swings over and snaps on.  The guide holds the line from where the bar still feels nothing.

**The parts** (`jig_v1.py`; built by `build_jig_v1.py`; 41 checks in `check_jig_v1.py`), in the same PA12-HP nylon as the holder:

* **Guide**: a block on the insertion face with four channels, 6.85 mm square and 32 mm long, so the whole 25.4 mm bar is inside before it reaches the holder.  A plug in the bore's mouth locates it to 0.2 mm.  Its foot flares out past the holder's body, where four short **brass M3 x 10** screws hold it to the holder; they are open to a 2.5 mm key from above.  Each channel's floor is 0.45 mm further out than its pocket's, so a bar pulled toward the bore drops into the pocket and does not catch on its edge.  Four tabs at the loading end keep fingers back, and carry N and S where the holder does.
* **Push rod**: 5.5 mm, 3 mm longer than it needs to be to push a bar home.
* **Holder**: two ears on its upper corners ($x = \pm 17$, $y = 17$ mm) and two holes in small bosses on its front foot ($x = \pm 13.6$, $y = -16.4$ mm), all 2.5 mm right through, tapped M3 like the set screws' holes.  The screws are outside the body because the guide comes off when the holder is full: a steel key then works 11-14 mm from the nearest bar in 7-11 mT, where screws between the pockets would put it in 29 mT.  Nothing else in the holder changed.

**How to use it.**  Read [the handling warnings](../README.md#handle-the-magnets-with-care) first.

1. Tap the holder's four new holes and the set screws' holes.  Stand the holder on its far face (the B0 face) on a wooden or plastic bench, with no steel nearby.
2. Screw the guide on: M3 x 10 down through its flared plate into the ears and the front foot, finger-tight and a little more, as the threads are nylon.  Slide a 1/4 in square brass or wooden bar, not a magnet, down every channel into its pocket and out again.  If it catches, ease the edge with a file now, while the holder is empty.
3. Mark the N face of every magnet, one magnet at a time, with a compass or a marked magnet.  Put the others away.
4. For each bar, in the order **right, left, top, bottom**:
   1. Check its N face against the letters, then lower it into its channel.
   2. Push it down with the rod until it stops on the end wall.
   3. **Keep the rod on it** and tighten its two set screws.  A steel key is pulled hard here (about 130 mT at the holder's side), so use a non-magnetic one, or hold it firmly.  Only then take the rod out: a bar that is not yet screwed down can be pushed back out, the first one by up to 1.3 N when the second goes in.
5. With all four in, take the guide off and screw the holder to the base.

To take a bar out, fit the guide first, loosen that bar's screws and draw it up the channel; the end wall is closed, so it cannot be pushed out from behind.  There is no puller for this yet.

**An older holder** has no ears, so the guide does not fit it: print the new one.  Never drill a holder with magnets in it.

**Not yet proven:** neither the guide nor the holder with its ears has been printed.  MJF nylon holds about $\pm 0.3$ mm, more than the 0.12 mm a side that the widest bar (6.60 mm) has in a channel, so step 2 matters; a nominal 6.35 mm bar has 0.25 mm a side.

### 5.9 The measured static gradient: magnet errors or the design?

![The modelled gradient over the sample, perfect magnet and one bar out by 0.3 mm](../results/magnet_v1_gradient.png)

Water's diffusion measures a median gradient of 2.3 T/m over the sample, with an rms of ln G of about 0.7 ([v1_bringup](../measurements/v1_bringup/README.md)).  **That is what a perfect v1 magnet should read, so it is not evidence of misplaced or mismatched bars.**  [model_v1_gradient.py](../magnet_holder/model_v1_gradient.py) computes the field of the four bars exactly, simulates the scan (hard pulses, the coil's $B_1$, the same fit) and compares it with the three recorded scans ([magnet_v1_gradient.json](../results/magnet_v1_gradient.json)).

* **The design's own gradient.**  By symmetry the field is flat only at the centre; away from it, it curves.  Over the sample ($r \le 2.1$, $\lvert z \rvert \le 2.5$ mm) the median $\lvert\nabla B\rvert$ is 3.1 T/m.  With the transmitter within 30 kHz of the centre frequency the 5 us scan would read 2.3 to 2.8 T/m, and 25 kHz below it the model fits all three scans ($\chi^2$ 26 for 24 degrees of freedom, with 2 % allowed for the model).
* **Its direction** is mostly across the bore: rms 2.4 T/m along $B_0$, 2.2 vertical and 1.3 to 1.5 along the bore in the slice the pulses select.
* **Errors add to it.**  One bar 0.3 mm out makes 2.1 T/m at the centre, and the scan would then read 3.2 to 3.5 T/m.

| Error | Alone makes 2.2 T/m at the centre | Still fits the scans |
| :--- | :---: | :---: |
| One bar out of place | 0.3 mm | up to 0.10-0.15 mm |
| One bar's $B_r$ | 9 % | up to about 4 % |
| All four, position (rms, x and y) | 0.13 mm | 0.05 mm in 51 of 100 simulated magnets, 0.075 mm in 31, 0.1 mm in 8 |
| All four, $B_r$ (rms) | 6 % | 2 % in 61 of 100, 3 % in 36, 5 % in 12 |
| All four, angle (rms) | 2.3 deg | 1 deg in 63 of 100, 1.5 deg in 26, 2 deg in 11 |

Together the errors make at most about 1 T/m at the centre: of the simulated magnets with less than 0.5 T/m 98 % fit, from 0.5 to 1 T/m 72 %, from 1 to 1.5 T/m 10 %.

**What this cannot see:** errors that cancel, or that all four bars share, such as the field being 5 % low.  The magnet's centre frequency is not measured; it is fitted, within the gaussmeter's reading.  0.05 mm rms is better than the holder's $\pm 0.3$ mm print tolerance promises, so it deserves an independent check.

### 5.10 Would more selective pulses see a smaller gradient?

![Median gradient, its distribution and the signal against pulse length, and where the signal comes from](../results/magnet_v1_pulse_length.png)

Only partly ([model_v1_pulse_length.py](../magnet_holder/model_v1_pulse_length.py), [magnet_v1_pulse_length.json](../results/magnet_v1_pulse_length.json); the 180 is always twice the 90).  Median gradient over the signal, T/m:

| 90 deg pulse | 5 us | 10 us | 20 us | 40 us | 160 us |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Perfect magnet, at the centre frequency | 2.3 | 1.9 | 1.5 | 1.2 | 0.9 |
| (signal, of all the water on resonance) | 26 % | 16 % | 10 % | 6 % | 2 % |
| (RF power, against the 5 us pulse) | 1 | 1/4 | 1/16 | 1/64 | 1/1024 |
| Perfect magnet, 25 kHz below it | 2.4 | 2.2 | 2.2 | 2.2 | 2.2 |
| One bar 0.1 mm out | 2.4 | 2.1 | 2.1 | 2.1 | 2.0 |
| One bar 0.3 mm out | 3.2 | 3.2 | 3.1 | 3.1 | 3.1 |
| Perfect magnet, water only within 1 mm of the centre | 0.8 | 0.8 | 0.7 | 0.5 | 0.4 |

* **The centre is a saddle, not a peak.**  $B_0$ rises across the bore and falls along it, so the centre's own field continues along a cone out to the glass.  A narrow band keeps that cone, with its strong gradients: a tenth of the signal stays above 4.6 T/m even at 160 us, and the spread (rms ln G) grows from 0.8 to 1.1.
* **The recorded 5 and 10 us scans** (2.32 and 2.17 T/m) fell by 7 %.  A perfect magnet at its centre frequency would give 18 % by the scans' own fit, 25 kHz off 5 %, with one bar 0.1 mm out 10 %.  The pulses do not reach nearly all of the coil: the model gives 26 and 16 %, and the measured signal fell to 0.64, where the model has 0.62 at the centre frequency and 0.56 at 25 kHz below it.
* **A small sample at the centre** does far more than a long pulse.

### 5.11 Why larger Halbach dipoles are so much more uniform

![Gradient against the size of the magnet, and against its length and number of bars](../results/magnet_v1_size_scaling.png)

v1's field is uneven mostly because the magnet is small for its sample.  [model_v1_size_scaling.py](../magnet_holder/model_v1_size_scaling.py) ([magnet_v1_size_scaling.json](../results/magnet_v1_size_scaling.json)) multiplies all its dimensions, round the same water ($r \le 2.1$, $\lvert z \rvert \le 2.5$ mm), with perfect bars.  Its spreads for v1 and v2 agree with the filed ones (28,460 and 1,657 ppm).

| Magnet | $B_0$ | Spread over the water | Median $\lvert\nabla B\rvert$ | Added by one bar 0.1 mm out | Magnet volume |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **v1** | 430 mT | 28,450 ppm | 3.2 T/m | 0.73 T/m | 4.1 cm3 |
| v1 x 1.5 | 430 mT | 8,390 ppm | 1.0 T/m | 0.33 T/m | 13.8 cm3 |
| v1 x 2 | 430 mT | 4,100 ppm | 0.51 T/m | 0.19 T/m | 33 cm3 |
| v1 x 3 | 430 mT | 1,680 ppm | 0.22 T/m | 0.08 T/m | 111 cm3 |
| v1, bars twice as long | 448 mT | 17,630 ppm | 2.6 T/m | 0.71 T/m | 8.2 cm3 |
| Eight v1 bars, 11 mm ring | 580 mT | 17,360 ppm | 3.4 T/m | 0.38 T/m | 8.2 cm3 |
| Eight, 11 mm ring, twice as long | 622 mT | 3,920 ppm | 0.69 T/m | 0.36 T/m | 16.4 cm3 |
| **v2** | 388 mT | 1,657 ppm | 0.22 T/m | 0.17 T/m | 16.4 cm3 |

* **Size.**  Scaling keeps $B_0$, but the water then reaches 18 % of the way to the magnets at twice the size, against 35 % in v1.  The median gradient falls 6.4 times from v1 to twice its size, and 4.2 times on the next doubling.
* **Errors matter less too.**  At twice the size, one bar 0.1 mm out adds a quarter of the gradient, and one bar 1 % strong adds half.
* **Length and number of bars work only together.**  Short bars make the field droop along the bore, and four bars make it climb towards them; mending one leaves the other.  v2 mends both, on a larger ring, and matches v1 scaled up three times with about a seventh of the magnet material.
