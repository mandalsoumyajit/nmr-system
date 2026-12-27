# MAGSYS HGM09 Transverse-Probe $B_r$ Measurement Harness (Streamlined 4-Piece Design)

*These are the design notes.  To build and use the jig, see its [README](../br_harness/README.md) and [user guide](Br_Jig_User_Guide.md).*

## 1. Purpose & Streamlined 4-Piece Architecture

Both the **NMR** (`NMR_System`) and **ESR** (`ESR_System`) permanent-magnet assemblies rely on piece-by-piece remanence ($B_r$) sorting and off-axis magnetization tilt screening prior to bonding/loading (see `ESR_System/docs/Permanent_Magnet_Matching_and_Low_Cost_Metrology.md` and `NMR_System/docs/Magnet_Rev4_Eight_Bar_Halbach.md`).

This package (`br_harness/`) implements a **100% non-magnetic, JLC3DP-manufacturable 3D-printed metrology harness** around the **MAGSYS HGM09s Gaussmeter** with the **HGM Transversal Standard probe (`40.10.0010`)**, consolidated into **only 4 printed `PA12-HP` parts** with **zero loose gauge blocks or nose cartridges**:

1. **`br_base`** — Monolithic stepped-$90^\circ$ T-rail base (`S = 0 mm` zero-stop anvil + 4 staggered `Ø3.15 mm` pin-stop holes at **`S = 6, 10, 16, 25 mm`**), **integral cruciform (`+`-shaped) $0^\circ$ `BX` / $90^\circ$ `BZ` blade-guide tower** (`1.45 mm` front shield wall + `Y = -2.40 mm` molded tip stop), and **pentagonal V-bottomed $\varnothing 11.0\text{ mm}$ probe handle tunnel** (`1` factory `M3*4*5` brass insert: `B1`).
2. **`br_carriage`** — Monolithic sliding magnet carriage with a **$1.55\text{ mm}$ front pole-face datum wall** ($\varnothing 4.00\text{ mm}$ optical sighting bore at $(Y=0, Z=48.0\text{ mm})$), **$53.5\text{ mm}$ open top bay**, **integral $11.0\text{ mm}$ rear pusher wall**, `-Y` lateral snug screw, and T-rail axial gib lock (`5` factory `M3*4*5` brass inserts: `C1..C5`). Handles any rectangular magnet from **$4 \times 5 \times 6\text{ mm}$ up to $55 \times 60 \times 26\text{ mm}$** (the ordered screws and spacers cover the six pieces in Section 3.1; see the limits in Section 4.3).
3. **`br_z_shelf`** — Height-adjustable vertical magnet platform (`2` blind factory `M3*4*5` brass inserts on the underside: `Z1, Z2`, leaving an unbroken smooth top deck). Set to $Z_{\text{shelf}} = 48.00 - H_z / 2$ by a fixed stack of nylon spacers and washers for each magnet height (Section 4.3).
4. **`br_y_fence`** — Top-sliding `+Y` batch reference fence (`0` inserts; locked from above into `C3, C4` across $L_y \in [5.0, 60.0]\text{ mm}$).

---

## 2. Concept Architecture & Metrology Chain

![Initial Concept Sketch](../results/br_harness_concept_sketch.png)

### 2.1 MAGSYS Transversal Standard Probe (`40.10.0010`) Interface
From MAGSYS's probe drawings (`Probes_Gaussmeter_HGM09_2026_10.pdf`) and manual (`HGM09_Manual_EN_1_00.pdf`), which are the maker's and not in this repository:
- **Handle (`Griff`)**: $\varnothing 11.00 \times 100.0\text{ mm}$ uninsulated aluminum cylinder (electrically tied to USB shield; isolated automatically by the non-conductive `PA12-HP` V-tunnel and the all-nylon `B1` thumbscrew).
- **Sensor carrier (`Sondenträger`)**: isolated FR-4 blade, $50.0\text{ mm}$ free length, $3.80 \pm 0.10\text{ mm}$ width, $1.30 \pm 0.10\text{ mm}$ thickness, concentric with the $\varnothing 11.00\text{ mm}$ handle.
- **Active Hall element (`Messpunkt`)**: $\varnothing 0.30\text{ mm}$, centered across the $3.80\text{ mm}$ blade width ($1.90 \pm 0.20\text{ mm}$), located **$2.40 \pm 0.20\text{ mm}$** back from the blade tip and **$0.60 \pm 0.10\text{ mm}$** inside the unmarked `Messseite` (`+` reading when North faces `Messseite`).
- **DC Measurement Ranges**:
  - Range 1: `10 mT` ($1\ \mu\text{T}$ resolution)
  - Range 2: `100 mT` ($10\ \mu\text{T}$ resolution — **primary batch-sorting sweet spot at pinned stop `S = 6 mm`**)
  - Range 3: `1000 mT` ($100\ \mu\text{T}$ resolution — used at `S = 0 mm`)
  - Range 4: `4500 mT` ($1\text{ mT}$ resolution)

### 2.2 Front-Pole-Face Datum Registration & Pinned T-Rail Stops
At the pole-face symmetry axis $(Y = 0, Z = Z_{\text{axis}} = 48.00\text{ mm})$, transverse first derivatives vanish identically ($\partial B_x/\partial y = \partial B_x/\partial z = 0$):
- A $\pm 0.20\text{ mm}$ lateral/vertical centering tolerance perturbs $B_x$ by **$< 0.08\%$** even on the narrowest $6.35\text{ mm}$ bar (well below the HGM09's $\pm 0.5\%$ instrument accuracy).
- Conversely, $\partial B_x/\partial x$ is steep ($\sim 15\text{--}25\%/\text{mm}$ near $d = 5\text{--}11\text{ mm}$). Pressing the magnet's **front pole face** forward against `br_carriage`'s $1.55\text{ mm}$ registration wall (via the rear `C5` pusher screw) decouples sensor stand-off $d$ from piece thickness tolerance $\Delta T_x$, achieving $< 0.02\text{ mm}$ reseating repeatability.
- Dropping a single $\varnothing 3.0 \times 20\text{ mm}$ `316` stainless stop pin into one of the four staggered $\varnothing 3.15\text{ mm}$ T-rail holes (`X = S - 1.50 mm` at `Y = ±7.0 mm`) indexes `br_carriage` repeatably at **`S = 6, 10, 16, or 25 mm`** (or pull the pin out to butt directly against the `X = 0.00 mm` tower anvil for **`S = 0 mm`**). Nominal zero-stop Hall stand-off is **$d_0 = 5.00\text{ mm}$** ($d(S) = S + d_0$); residual fixed sensor-depth offset is calibrated once per probe seating via `fit_multi_spacer_br()` in `br_harness/fit_br.py`.

### 2.3 Monolithic Cruciform (`+`) $0^\circ$ `BX` / $90^\circ$ `BZ` Blade Guide & Pentagonal V-Tunnel
Because the Hall element ($0.60\text{ mm}$ inside `Messseite`) sits within $0.05\text{ mm}$ of the concentric $1.30\text{ mm}$ blade's midplane, clamping the $\varnothing 11.00\text{ mm}$ handle on the $45^\circ$ flats of `br_base`'s pentagonal V-tunnel at $(X_p = -3.50\text{ mm}, Z_{\text{axis}} = 48.00\text{ mm})$ indexes both orientations in a single monolithic tower with zero removable nose pieces:
- **$0^\circ$ `BX` arm (vertical slot)**: Unmarked `Messseite` faces $+X$ toward the magnet behind the $1.45\text{ mm}$ shield wall, measuring normal $B_x$ for $B_r$ determination.
- **$90^\circ$ `BZ` arm (horizontal slot)**: Loosen `B1` by two turns, pull the probe back about $42\text{ mm}$ until the blade is clear of the tower (it cannot turn inside the slot), rotate it $90^\circ$ about its handle axis so `Messseite` faces upward ($+Z$), slide it back to the tip stop, and re-snug `B1` to measure transverse $B_z$ at the exact same stand-off. Recording $B_z(0^\circ)$ and $B_z(180^\circ)$ (magnet flipped $180^\circ$ about $X$) cancels any small probe roll angle and isolates true magnetization tilt $\theta_z$ (and $\theta_y$ upon a $90^\circ$ magnet rotation, for pieces with $L_y = H_z$).

---

## 3. Final Parametric Design & Performance Across NMR / ESR Magnets

![Assembled 4-Piece CAD Views, Sections, and Field Curves](../results/br_harness_views.png)

> The views show the hardware of Section 4.3, set up for the 12.7 mm cube. Lengths are to scale; the screw heads and the thumbscrew knob are schematic.

### 3.1 Supported Magnet Pieces & Nominal HGM09 Readings ($d_0 = 5.00\text{ mm}$)

| Magnet Piece | System / Role | $T_x \times L_y \times H_z$ (mm) | Z-Shelf Top $Z$ (mm) | $S=0$ ($d=5$) | **$S=6$ ($d=11$)** | $S=10$ ($d=15$) | $S=16$ ($d=21$) | $S=25$ ($d=30$) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `BX044-N52` ($1.48\text{ T}$) | NMR Rev 3 bar (side) | $6.35 \times 25.4 \times 6.35$ | $44.825$ | $150.7\text{ mT}$ | **$49.31\text{ mT}$** | $27.77\text{ mT}$ | $13.59\text{ mT}$ | $5.81\text{ mT}$ |
| `NB051-2` N45 ($1.35\text{ T}$) | NMR Rev 4 / ESR 4-bar (side) | $6.35 \times 50.8 \times 6.35$ | $44.825$ | $131.2\text{ mT}$ | **$46.46\text{ mT}$** | $28.54\text{ mT}$ | $15.86\text{ mT}$ | $7.82\text{ mT}$ |
| `NB051-2` N45 ($1.35\text{ T}$) | NMR Rev 4 end-on check | $50.8 \times 6.35 \times 6.35$ | $44.825$ | $123.9\text{ mT}$ | **$31.95\text{ mT}$** | $17.43\text{ mT}$ | $8.77\text{ mT}$ | $4.10\text{ mT}$ |
| `M12CUSmCo` ($1.10\text{ T}$) | ESR Hybrid SmCo30 cube | $12.7 \times 12.7 \times 12.7$ | $41.650$ | $192.9\text{ mT}$ | **$64.99\text{ mT}$** | $35.93\text{ mT}$ | $17.36\text{ mT}$ | $7.44\text{ mT}$ |
| `SmCo26` ($1.05\text{ T}$) | ESR SmCo block (side) | $12.0 \times 50.0 \times 12.0$ | $42.000$ | $191.9\text{ mT}$ | **$89.19\text{ mT}$** | $58.89\text{ mT}$ | $34.66\text{ mT}$ | $17.88\text{ mT}$ |
| `M11414BRSmCo` ($1.10\text{ T}$) | ESR SmCo30 axial bar | $25.4 \times 6.35 \times 6.35$ | $44.825$ | $98.3\text{ mT}$ | **$24.31\text{ mT}$** | $12.87\text{ mT}$ | $6.19\text{ mT}$ | $2.73\text{ mT}$ |

> **Key result**: At pinned stop **`S = 6 mm`** ($d_{\text{nom}} = 11.00\text{ mm}$), **every single NMR and ESR magnet piece** produces $24\text{--}89\text{ mT}$, landing squarely in **HGM09 Range 2 (`100 mT` full scale, $10\ \mu\text{T}$ resolution — ~4.5 to 5 digits of resolution)**.

---

## 4. JLC3DP Manufacturing Package & Bill of Materials

### 4.1 3D-Printed Parts (`4` Pieces Total — All JLC3DP MJF `PA12-HP`)
- **Process, Material & Surface Finish**: **JLC3DP MJF `PA12-HP`**, surface finish **`Sandblasting`** (or **`Dyeing`** if uniform black + dirt resistance is desired; both add `0 µm` surface film). **Do not select** `Spray Painting` or `Oil Spraying` (film build-up closes the `0.15 mm` T-rail clearance, `Ø3.15 mm` stop-pin holes, and `1.60 mm` cruciform probe slot, and pigments can carry trace iron oxide), nor `Sanding` / `Polishing` (uneven hand/media material removal degrades datum flatness on the `1.55 mm` pole-face wall and `X = 0` anvil).
- **Design-Rule Verification**:
  - All **4** parts fit compactly inside a single JLC3DP MJF build (`370 × 276 × 360 mm`).
  - All surface-engraved markings (`HGM09`, `CAR`, `Z`, `Y`) undergo dual Shapely morphological closing (`Ø1.04 mm`) and opening (`Ø1.00 mm`) so every stroke, counter island, and corner radius is $\ge 1.00\text{ mm}$ ($25\%$ above JLC3DP's $0.80\text{ mm}$ minimum, with zero pinched cusps).
  - All **4** exported `.stl` meshes pass `tools/wall_check.py --min 1.0` and opposing solid+groove ray checks (`>= 0.90 mm`) with **0 thin spots**.
  - All boolean fit, positive datum-contact, pinned-stop, and factory-insert press-clearance checks in `br_harness/check_harness.py` pass (`results/br_harness_fit.json`).

| # | STL File (`br_harness/out/`) | Qty | Material | Envelope (mm) | Factory `M3*4*5` Inserts | Insert Drawing |
|---:|---|---:|---|---|---:|---|
| 1 | `br_base.stl` | 1 | `PA12-HP` | $128.0 \times 152.0 \times 62.5$ | **1** (`B1`) | `br_base_inserts.pdf` |
| 2 | `br_carriage.stl` | 1 | `PA12-HP` | $70.0 \times 94.0 \times 57.8$ | **5** (`C1, C2, C3, C4, C5`) | `br_carriage_inserts.pdf` |
| 3 | `br_z_shelf.stl` | 1 | `PA12-HP` | $56.8 \times 63.6 \times 8.5$ | **2** (`Z1, Z2`) | `br_z_shelf_inserts.pdf` |
| 4 | `br_y_fence.stl` | 1 | `PA12-HP` | $46.2 \times 42.5 \times 26.3$ | **0** | — |
| | **Total Printed Pieces** | **4** | **`PA12-HP`** | | **8 × `M3*4*5`** | |

### 4.2 JLC3DP Factory Brass Threaded Inserts (`8 × M3*4*5`)
Attach `br_base_inserts.pdf`, `br_carriage_inserts.pdf`, and `br_z_shelf_inserts.pdf` from `br_harness/out/` when selecting **Threaded Insert Installation (`M3*4*5`)** on those 3 parts (`br_y_fence.stl` has 0 inserts). Every insert uses JLC3DP's standard $\varnothing 3.6 \times 7.0\text{ mm}$ hole, $\ge 3.0\text{ mm}$ solid boss wall, and an unobstructed $14 \times 14\text{ mm}$ coplanar press flat:

![JLC3DP Factory Brass Insert Summary](../br_harness/out/br_harness_inserts_summary.png)

### 4.3 Commercial Hardware (Stock Parts, Revised 2026-12-27)
Everything here is a stock part used as it comes: nothing to cut, file or glue. The parts are on the shared order lists `docs/orders/Mouser_order.xlsx` and `docs/orders/McMaster_order.xlsx` (lines marked "Magnet jig"). Quantities below are what the jig needs; the lists include spares.

| Position | Original design | Now | Part number | Qty |
|---|---|---|---|---:|
| Stop pin | Brass pin, 3 × 22 mm | `316` stainless dowel pin, 3 × 20 mm | McMaster `93600A376` | 1 |
| `B1` | Brass thumbscrew, M3 × 16, nylon tip | Nylon thumbscrew, M3 × 20 | Essentra `50M030050T020` | 1 |
| `C1` | Brass thumbscrew, M3 × 45 | Nylon screw, M3 × 35 | Essentra `50M030050K035` | 1 |
| `C2` | Brass thumbscrew, M3 × 50, tip cap | Nylon screw, M3 × 42 | Essentra `50M030050K042` | 1 |
| | | + 10 mm brass M3 male/female standoff on its end | Harwin `R30-3001002` | 1 |
| `C3`, `C4` | Brass screws, M3 × 14, brass washers | Nylon screws, M3 × 16 | Essentra `50M030050K016` | 2 |
| | | + one 0.5 mm nylon washer each | Essentra `MFW030A` | 2 |
| `C5` | Brass thumbscrew, M3 × 65, tip cap | Nylon screw, M3 × 42 | Essentra `50M030050K042` | 1 |
| | | + 25 mm brass M3 male/female standoff on its end | Harwin `R30-3002502` | 1 |
| `C5`, 50.8 mm bar end-on | (same screw) | Nylon screw, M3 × 20, no standoff | Essentra `50M030050K020` | 1 |
| `Z1`, `Z2` | Brass screws, M3 × 30, 4 brass jam nuts | Nylon screws and spacers, by magnet height (table below) | see below | |

**Shelf height.** Each `Z` screw goes up through a washer and the carriage floor, then through the stack, into the insert under the shelf. Use the same stack on both screws. The jack nuts are gone, so the height is set by the parts and needs no measuring:

| Magnet height $H_z$ | Screw (2) | Spacer on each screw | 0.5 mm washers in each stack | Shelf height error | Change in reading |
|---|---|---|---:|---:|---:|
| 6.35 mm | M3 × 25, `50M030050K025` | 10 mm, Bivar `911-10MM` | 3 | +0.17 mm | 0.04 % |
| 12.0 mm | M3 × 20, `50M030050K020` | 8 mm, Bivar `911-8MM` | 1 | 0 | 0 |
| 12.7 mm | M3 × 20, `50M030050K020` | 8 mm, Bivar `911-8MM` | 0 | −0.15 mm | 0.02 % |

One more washer goes under each screw head in every case.

**Why the magnetic parts are acceptable** (calculated, not measured):
- **Stop pin.** This is the one exception to the no-stainless rule. `316` is close to non-magnetic, and the pin sits 20 mm or more below the measuring axis. At the `S = 6 mm` stop, with a relative permeability of 1.02 it changes the reading by about 0.0001 % at most; even at 2.0, far worse than expected, by under 0.006 %. Try the pin against a spare magnet: a faint pull is fine, but do not use one that jumps to the magnet.
- **Brass standoffs.** They are nickel plated, and nickel is magnetic. Worst case, the plating on the `C5` standoff changes the reading by 0.025 %.
- All other fasteners stay brass or nylon. No other steel, including A2/A4 stainless.

**Limits of the stock parts:**
- **Bare brass tip.** The original nylon/PU tip caps are not used, so the standoff's brass stud touches the magnet at `C5` and `C2`. Turn these screws gently, above all on brittle SmCo.
- **`C5` reach.** The 20 mm screw reaches magnets at least 48.5 mm thick ($T_x$); the 42 mm screw with standoff covers about 5.5 to 26.4 mm. Sizes between need another standoff length.
- **`C2` reach.** `C2` sits 25 mm behind the carriage's front face, so it only meets magnets thicker than about 23.5 mm: the 50.8 mm bar end-on and the 25.4 mm SmCo bar. Hold the other four pieces against the fence by hand while tightening `C5`.
- **Other magnet heights** need their own spacer stack: the stack height is $14.5 - H_z / 2$ mm.
- **Not test-fitted yet.** The lengths were checked by calculation against `br_harness/geometry.py`, not on the printed parts. The heads of the nylon screws were not checked against a drawing.

**Calipers.** Only the sideways centring in Section 5, Step 2 needs them. Reading to ±0.2 mm over 0–30 mm is enough (0.05 % of the reading at most; ±0.5 mm costs under 0.3 %). Plastic calipers are the best choice, provided they have no steel parts. Do not use them to size the magnets for the $B_r$ calculation: a 0.1 mm error in height moves $B_r$ by up to 1.4 %, so use the maker's nominal sizes.

---

## 5. Operating Procedure

### Step 1: Probe Installation & Background Zero (`NULL`)
1. Slide the `40.10.0010` probe forward (`-Y`) through `br_base`'s pentagonal V-tunnel into the vertical (`0° BX`) arm of the cruciform tower slot with its **unmarked `Messseite` facing $+X$** (toward the carriage). Sight through the `-X` side window to confirm the FR-4 tip touches the molded $Y = -2.40\text{ mm}$ stop, and finger-snug the `B1` nylon thumbscrew.
2. With all magnets $> 1\text{ m}$ away, set the HGM09s to `DC` / `Tesla` and hold **`NULL`** for about 3 seconds (or call `HGM09SerialClient.zero_null()` in `br_harness/fit_br.py`) to cancel Earth's $\sim 50\ \mu\text{T}$ field and amplifier offset.

### Step 2: Carriage Sizing & One-Time $d_0$ Calibration
1. With the carriage off the rail (the `Z` screw heads are underneath it), fit `br_z_shelf` with the spacer stack for this magnet height (Section 4.3). Slide the carriage back on and check by eye that a sample magnet is centered on the $\varnothing 4.00\text{ mm}$ front sighting bore ($Z = 48.00\text{ mm}$).
2. Center the sample magnet horizontally across the $\varnothing 4.00\text{ mm}$ bore (using plastic calipers, ±0.2 mm is enough, from the $\pm Y = \pm 32.0\text{ mm}$ bay walls: gap $= 32.0 - L_y/2$), slide `br_y_fence` lightly against its `+Y` face, and tighten `C3, C4`. The `(Z, +Y)` batch stop is now locked for the entire magnet lot.
3. Advance the rear pusher thumbscrew (`C5`) to seat the magnet's front pole face flat against the $X = S + 1.55\text{ mm}$ wall, and, for magnets thicker than about 23.5 mm, lightly snug `-Y` screw `C2`. For thinner ones, hold the magnet against the fence while tightening `C5`.
4. Record $B_x$ at **`S = 0`** (no pin, carriage against tower anvil) and **`S = 6, 10, 16, 25 mm`** (dropping the $\varnothing 3.0\text{ mm}$ stop pin into each rail hole and snugging `C1`), then run `fit_multi_spacer_br()` in `br_harness/fit_br.py` to solve jointly for $(B_r, d_0)$.

### Step 3: High-Throughput Batch $B_r$ Sorting (`S = 6 mm`) & $90^\circ$ Tilt Screening (`BZ`)
1. Leave the $\varnothing 3.0\text{ mm}$ stop pin in the **`S = 6 mm`** hole (`(4.50, -7.00)`), lock `br_carriage` against it with `C1`, and lock the HGM09s in **Range 2 (`100 mT`, $10\ \mu\text{T}$ resolution)**.
2. For each piece in the batch: drop straight into the open $53.5\text{ mm}$ top bay against `br_y_fence`, snug `C5` forward, snug `C2` laterally where it reaches (Section 4.3), press **`DATA`** on the HGM09s (with its USB mode on KEYBOARD, it types into a spreadsheet) or log via `fit_br.py`, flip poles to measure the opposite face, and compute $B_r$ via `single_spacer_br()`.
3. To screen off-axis magnetization tilt ($\theta_z, \theta_y$) without swapping any parts: take the magnet out, loosen `B1` two turns, withdraw the probe about $42\text{ mm}$ until the blade is clear of the tower, rotate $90^\circ$ into the horizontal **`BZ`** arm of the cruciform slot (`Messseite` facing $+Z$), re-snug `B1`, re-zero `NULL`, record $B_z(0^\circ)$ and $B_z(180^\circ)$ (magnet flipped $180^\circ$ about $X$), and pass both readings to `estimate_magnetization_tilt_deg()`.

---

## 6. Rebuilding & Running All Checks

Run these from the repository's top folder. The CAD steps need a Python with `build123d`; the drawings and tests need `matplotlib` and `pytest`.

```powershell
# 1. Export all 4 STEP + STL parts and assembled STEP
python br_harness\build_harness.py

# 2. Run boolean fit, positive contact, pinned-stop, JLC3DP M3*4*5 insert & engraving checks
python br_harness\check_harness.py

# 3. Verify >= 0.9 mm wall thickness across all 4 exported STLs, and record it
python br_harness\check_walls.py

# 4. Generate JLC3DP factory threaded-insert PDFs/PNGs and 3D CAD views
python br_harness\insert_drawing.py
python br_harness\render_harness.py

# 5. Run unit & integration test suite
python -m pytest tests\test_br_harness.py
```
