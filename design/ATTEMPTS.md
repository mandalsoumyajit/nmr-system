# Attempts that were not filed

Everything here stays where it was made: in the work directories, in `results/`, in the docs, or in
the git history at the commit named.  Nothing below is in `design_store/`; the filed designs are in
[README.md](README.md).

## Magnet

| Attempt | Where | Why it was not filed |
|---|---|---|
| D4X0DIA-N52 cylinders against BX044-N52 square bars, four-element Halbach, swept over bore diameter | `model_halbach_bore.py`, `results/halbach_*_bore_*`; `docs/Halbach_Magnet_and_Coil_Analysis.md` section 2 | cylinders slip under the Halbach torque; square bars were chosen |
| Four BX044-N52 bars at Rc 8.675 mm in an 11 mm bore: 473.7 mT, 20.17 MHz | `docs/Halbach_Magnet_and_Coil_Analysis.md` sections 1 and 4 (the coil analysis was done at this point) | the printed holder puts a wall in front of every bar, moving them to 9.099 mm and f0 to 18.29 MHz (commit `50213ed`, filed as `nmr_v1`) |
| Four 1/4 x 1/4 x 2 in N45 bars in the rev-3 holder | `magnet_holder/model_long_rods.py`, `results/magnet_long_rods.json`; magnet doc section 1 | longer bars fix the axis but not the cross-section: 17,630 ppm |
| Eight bars on one radius; on two radii | `model_rod_octet.py`, `model_octet_radii.py`; their JSON | the two-radius ring is the basis of v2; one radius leaves the transverse term |
| Opposite pairs slid along z | `model_octet_axial.py` (`scan` in its JSON); magnet doc section 4 | the best slide for every pattern is zero |
| Rings at 18.3, 20.0 and 22.0 MHz | `results/magnet_octet_axial.json` `by_f0` | only the 16.5 MHz ring's x-arms hold two wide gradient boards (magnet doc section 3) |
| The 20.3 MHz ring (r_ax 11.688, r_dg 12.283 mm, 476.8 mT, 1,251 ppm), the earlier recommendation | commits `d260437` to `2917b2f` | an unconverged tuning loop placed it; and it leaves no room for the gradient stack |
| Split halves with a shim gap (427 ppm at 0.15 mm) | `model_octet_split.py`, `results/magnet_octet_split.json`; magnet doc section 4 | an option, not the design: it needs 16 one-inch bars |

## Magnet holder

| Attempt | Where | Why it was not filed |
|---|---|---|
| Rev-4 holder for the 20.3 MHz ring: rev 3's 11 mm bore, 38.96 mm body, axis at 19.48 mm (15 mm standoffs) | commits `7c7af5e`, `8efb345` | the bore cannot hold a 3-D gradient set; replaced by the plus slot (`b830e2b`) |
| Feet milled into the aluminium body | commit `ce4e75c` | wider block, more setups, radii under the heater films; the feet moved to the printed end plates (`2917b2f`) |
| A PA12 rev-4 holder | `model_octet_thermal.py` (the PA12 cases in its JSON); magnet doc sections 7 and 11 | about 8 um of wall deflection under the bars, and up to 32 K between bars per watt of one-sided heat; aluminium was chosen |

## Gradients

| Attempt | Where | Why it was not filed |
|---|---|---|
| Board layers in rev 3's 11 mm bore | `gradients/model_gradient_study.py` (`bore`); `docs/Gradient_Set_3D.md` sections 2 and 4 | dBx/dy 8 and dBx/dz 0.8 mT/m per A |
| Shield windings built into the stack | `model_gradient_study.py` (`shield`); gradient doc section 6 | 6-22 % of the efficiency and a layer per gradient on every face; pre-emphasis instead |
| Stack v1: full-height Gz pins at x = +-4.5 through every board, narrow boards in the y-arms (allocations S1-S3) | `results/gradient_stack.json` `first_version` | the pins cut the wide boards to +-3.875 mm and Gy to 24-30 mT/m/A per layer pair |
| Allocations T1-T3 on the whole wide boards; T2 with pin rows in the window boards | `results/gradient_stack.json` `allocations`; gradient doc section 7 | T1 gives Gx a layer on the other board, which no via can reach; T4 was cut into traces |
| The four-wire z gradient on the probe boards (v1's gradient) | `analyze_four_wire_z_gradient.py`; `simulate_*gradient*` | filed as part of v1 (`nmr_v1/afe_board`, `nmr_v1/probe_main`); v2 replaces it |

## Boards

| Attempt | Where | Why it was not filed |
|---|---|---|
| Earlier states of the AFE and probe boards | git history of `kicad/` and `pcbgen/`, from the baseline `41f68f4` to AFE rev 3 (`abaac99`) and the probe retune (`ac47822`) | superseded by the fabricated state, filed as `nmr_v1` |
| Front-end alternatives: minimal, ADGS5412, balanced-isolated | `model_minimal_frontend.py`, `model_adgs5412_frontend.py`, `model_balanced_isolated_frontend.py`; `docs/Minimal_RF_Frontend_Analysis.md` | analyses that chose v1's front end |
| Coil candidates, Murata inductors, washer coils | `model_coil_candidates.py`, `analyze_murata_1400_inductors.py`, `verify_washer_b1_confinement.py`; their results | analyses that chose the 2929SQ and the gradient inductor |
| A low-IF translator | `docs/Low_IF_Translator_Scope.md`, `simulate_low_if.py` | scoped, not built |
| v2 probe boards with Gz's links routed element to element, and Gy's terminals at its lobes' far end | git `a779c8d` | the links made a current loop round the imaging region (Gz 10.88 %) and Gy's lead pair crossed it (7.84 %); fixed in `45a9659` and `1276776` |
| v2 main probe board with the AFE connectors on both long edges (five screw terminals, the SMAs on the RF edge) | git `1276776`; `results/probe_v2_interface.png` panel (a) | nine cables of 32-81 mm span, each turning along the probe; the rear-edge window (`c2f01d3`) is filed |
| LTspice studies of the transmitter, receiver and gradient driver | `ltspice_sim/`, `simulate_*.py` | analyses behind v1's boards |

## Firmware

| Attempt | Where | Why it was not filed |
|---|---|---|
| Bench spikes | `spikes/` (and its `results/*_bench.json`, `s3_*`, `s5_*`, `s9_*`, `w1_*`) | experiments that shaped `nmr_ad3`; the package's own bench results are filed with it |
| The first record reader | `spikes/ad3_record/ad3_record.c` | replaced by `nmr_ad3/native/nmr_record.c` |
