# Building v1, step by step

This guide takes you from the files here to a CPMG echo train on tap water.  It covers what we have run:
RF, receiver and CPMG.  **The gradient channel is untested**, so the guide leaves it out and says which
parts you can skip.

You should be comfortable soldering 0805 parts and through-hole connectors, using a multimeter, and running
Python on Windows.  The fine-pitch chips are best left to the board house.

> **What nobody has built yet.**  We built AFE rev 4.0 or earlier and probe main rev 3.  The files here are
> AFE rev 4.4 and probe main rev 3.4, with easier soldering and supply LEDs.  The magnet insertion guide, the
> holder with ears that it needs, and the base's drop-in screw joint are also new.  All of them pass their
> design checks, but you would be the first to make them.

**Contents:** [1 Order](#1-order) | [2 Solder](#2-solder-the-boards) | [3 Software](#3-install-the-software) |
[4 First power-up](#4-first-power-up) | [5 Magnet](#5-fill-the-magnet) | [6 Assemble](#6-put-it-together) |
[7 Test the receiver](#7-test-the-receiver) | [8 Tune](#8-tune-the-probe) | [9 First echoes](#9-find-the-echoes) |
[10 Shut down](#10-shut-down) | [11 Troubleshooting](#11-troubleshooting)

## 1. Order

We did not keep a total cost.  The hand-soldered parts from Digi-Key come to about $110 at the quantities in
`kicad/hand_parts.csv` (late 2026 prices).  The AD3, the assembled boards and the prints are extra.

### Boards

Upload `<board>_Gerber_Drill.zip` from each board's `fabrication/` folder.  We used JLCPCB.

| Board | Layers | Thickness | Assembly | Needed for RF? |
|---|---|---|---|---|
| [AFE](../kicad/NMR_AFE_Transceiver_Gradient) | 4 | 1.6 mm | top side | yes |
| [Probe main](../kicad/NMR_Probe_Main) | 4 | **0.8 mm** | top side | yes |
| [Probe aux top](../kicad/NMR_Probe_Aux_Top) | 4 | **0.8 mm** | none (bare board) | no: gradient only |

* **Set the thickness by hand on the order form.**  The files do not set it, and the form starts at 1.6 mm.
  Our first aux boards came at 1.6 mm, which does not fit the magnet.
* **For assembly**, upload the `..._BOM-JLCPCB-top.csv` and `..._CPL-JLCPCB-top.csv` files from `assembly/`.  We
  ordered the top side only and soldered the few bottom parts by hand; the parts list below assumes that.
* **Leave these out of the assembly order** when the site matches parts, and solder them yourself.  They have no
  stocked match there, and a wrong match in the probe could be magnetic:
  AFE `L_BIAS`, `T_TX_ISO`; probe `C1`, `C2A`, `C2B`, `C_TRIM`, `L1`, `T_RX`.
* **`U_HBA` and `U_HBB` (EPC2152) are the gradient driver.**  The board house had none, so we bought them ourselves
  and consigned them.  The schematic shows nothing in the RF path that needs them, so an RF-only board should work
  without them, but we have not tried that.  They are too fine to add by hand later.
* **On AFE rev 4.3 or earlier, do not power the gradient (`J_BAT_GRAD`): it cannot work.**  The EPC2152's footprint is mirrored top to
  bottom, so 12 V goes to the chips' ground pins and ground to their 12 V input, and they conduct heavily at once.  We took
  the pin numbers from page 9 of the datasheet (Rev. 2) as a top view.  That page is headed "pad view", from underneath;
  the top view is Figure 2 on page 2.  Found on our board on 2026-12-27: 3 A at power-up, and 7.5 kilohm between the
  `VBOOT_A` and `+12V_GRAD` nets, which is the chip's input pull-down.  The RF side does not use this supply and works.
  Rev 4.4, the files here, corrects it, but nobody has built or powered that revision yet.
* **Check stock before you pay.**  Several parts were scarce when we chose them (October 2026): `THS3092DDA`,
  `PWB1040L`, `ADGS5412BCPZ` and the 66.5 ohm 2512 resistor.  See [the list](../kicad/lcsc_choices.md).
* **Check pin 1 and the LEDs' polarity** in the placement preview.

### Parts to solder by hand

[kicad/hand_parts.csv](../kicad/hand_parts.csv) lists every one, with sources and notes.  To buy them, use
`kicad/carts/digikey_cart.csv` for Digi-Key and `kicad/carts/direct_orders.csv` for the three Coilcraft parts.

### Printed parts

We used JLC3DP.

| Part | Files | Material |
|---|---|---|
| Base, two tiles | `base/out/base_tile_A.stl`, `base_tile_B.stl` | SLA resin (9600) |
| Magnet holder | `magnet_holder/out/halbach_holder.stl` | MJF nylon, PA12-HP |
| Magnet insertion guide and push rod | `magnet_holder/out/v1_guide.stl`, `v1_push_rod.stl` | MJF nylon, PA12-HP |

For the tiles, also order the **threaded insert service**, type M3\*4\*5: 3 in tile A and 6 in tile B.  Upload
`base/out/base_tile_A_inserts.pdf` and `base_tile_B_inserts.pdf` as the drawings.  Check the inserts when the
tiles arrive: ours came upside down in tile B.

### Everything else

**Nothing within 50 mm of the magnet may be steel.**  Use brass or nylon there.

| For | Qty | Item |
|---|---|---|
| Instrument | 1 | Digilent Analog Discovery 3, with its BNC adapter |
| Magnet | 4 | K&J BX044-N52, 1 x 1/4 x 1/4 in |
| | 8 | M3 x 4 or M3 x 6 slotted **nylon** grub screws; these hold the magnets |
| | 4 | **brass** M3 x 10 socket-head screws, for the insertion guide |
| | 1 | M3 x 0.5 tap |
| Base joint | 4 | M3 x 16 socket-head screws, each with 2 washers and 1 nut (steel is fine here) |
| Holder to base | 4 | **nylon** M3 x 12 screws |
| AFE to base | 4 + 4 | brass M3 standoffs, 10 mm with a 6 mm male end, and M3 x 6 screws |
| BNC adapter | 2 + 2 | M3 x 10 mm female-female standoffs, which replace its 8 mm feet, and M3 x 6 screws |
| Probe to base | 4 + 4 + 4 | **brass** M2 x 15 mm female-female standoffs, M2 x 5 screws (top), M2 x 12 pan-head screws (underneath) |
| AD3 | 1 | nylon M3 x 20 screw, which pushes it home |
| Shims and feet | 11 | self-adhesive rubber discs, 2 mm thick, 8-13 mm across: 4 under the AD3, 7 under the base |
| Probe cables | 3 | SMA male to SMA male, RG316, 150 mm, all the same |
| AD3 cables | 2 (4 with the gradient) | BNC male to SMA male, RG316, about 200 mm |
| CH1 load | 1 | 50 ohm BNC **feed-through**, 1 W (such as Pico TA051) |
| Control cable | 1 | 8-way 2.54 mm IDC ribbon, 10 cm, both sockets facing the same way |
| Power | 2 | 12 V lithium-ion packs with built-in protection (we use TalentCell YB1203000-USB), and their charger |
| | 2 + 1 | 5.5 x 2.1 mm male barrel plugs with screw terminals, and a 3-way lever connector (Wago 221-413) |
| | 30 cm each | 18-20 AWG stranded wire in three colours |
| Tuning | 1 each | SMA T (three female), SMA short and 50 ohm load (**both female**, or male with a female-female adapter, because the cables are male), and a **non-metallic** trimmer tool |
| Sample | 1 | 5 mm NMR tube and cap |

A bench supply with two isolated 12 V outputs also works, and is better for the first power-up.  A gaussmeter is
useful but not essential.

Tools: temperature-controlled iron, magnifier or microscope, multimeter, PH0 and PH1 screwdrivers, 2-2.5 mm and
3.5 mm flat blades (the small one non-magnetic, for the magnets' screws), 2.5 mm hex key, tap handle, wire stripper,
safety glasses, gloves, a 1/4 in square brass or wooden bar, and a compass or marked magnet.

## 2. Solder the boards

Open the board's `_schematic.pdf` and `_pcb.pdf` next to `hand_parts.csv`.

1. **Measure the board thickness first.**  Both probe boards must be 0.8 mm.
2. **Probe, top side.**  `C1`, `C2A` and `C2B` are 0505 parts on 0805 pads, so each bridges the gap between its pads.
   Then fit `C_TRIM`, `L1` (the RF coil, at the tip) and `T_RX`.  Keep solder low around the coil, as it has only
   about 0.3 mm to spare in the bore.
3. **Probe, bottom side.**  `C3` to `C8`, `R_BLEED_P`, `R_BLEED_N`.  `FB1` to `FB4` are for the gradient.
4. **AFE, top side.**  `L_BIAS` and `T_TX_ISO`.  Check pin 1 of the transformer.
5. **AFE, bottom side.**  `C_INV_DEC`, `C_OR_DEC`, `C_VIN_A`, `C_VIN_B`, `R_QG1`, `R_QG2`.  All six serve the gradient.
6. **Connectors last**: SMAs, headers, screw terminals, and the AD3 socket on the AFE.  Check that the header's key and
   pin 1 match the silkscreen.  `L_EXT`, `J_BAT_GRAD`, `J_GRAD_OUT`, `J_W2_IN`, `J_CH2_MON` and the probe's `J_GRAD_IN`
   and `J_AUX_BOT` are for the gradient.  **Do not solder `J_AUX_BOT` now**: its height has to be adjusted first.
7. Clean off the flux and look for bridges.

**Leave the aux board off for now.**  All our measurements were made without it.  Fitting it joins the two boards
for good, and its header `J_AUX_BOT` has to be adjusted first
([how](Minimal_RF_Frontend_Analysis.md#122-bore-cross-section-and-the-two-probe-boards)).

## 3. Install the software

On Windows, with Python 3.10 or later:

1. Install [Git for Windows](https://git-scm.com/download/win), and Digilent's [WaveForms](https://digilent.com/reference/software/waveforms/waveforms-3/start), **with its SDK**.
2. Install Visual Studio or its Build Tools, with **Desktop development with C++**.
3. In the project folder:

```
git clone --depth 1 https://github.com/mandalsoumyajit/nmr-system.git
cd nmr-system
pip install -e .[test]
pip install matplotlib
nmr_ad3\native\build.bat
python -m pytest
```

`build.bat` makes the helper that streams data from the AD3.  **Noise tests, sweeps and echoes do not run without
it.**  The download is large, about 1 GB on disk, because it holds the design archive.

Close the WaveForms application before running any script: only one program can use the AD3 at a time.

## 4. First power-up

Do this with the AFE alone on the bench: no AD3, no probe, no magnet.

**With the power off**, measure resistance:

| Between | Should be |
|---|---|
| `J_PROBE_CTRL` +12V, -12V and +5V, each to GND | not a short |
| `J_BAT_AFE` +12V and -12V, each to 0 | not a short |
| Shell of `J_CH1_OUT` to shell of `J_RX_IN` | open: the two halves of the board are isolated |

**Wire the supply** to `J_BAT_AFE`.  The board needs +12 V **and** -12 V, so the second pack is connected
"upside down", with its **+** on ground:

```
 pack A  +  ----------------------------  +12V  (pin 1)
 pack A  -  ----+
                +-- lever connector ----  0     (pin 2)
 pack B  +  ----+
 pack B  -  ----------------------------  -12V  (pin 3)
```

Strip 6 mm for the screw terminals and **11 mm for the lever connector**, and do not tin the wire.  Plug in one pack at
a time and check the polarity of its wires with a meter.  **Then unplug it, and only screw wires in with both packs
unplugged.**  Never let live ends touch.  Tug each wire to test it, and label the two plugs.  Keep the lever connector away from the magnet, because its springs are steel.  A bench
supply is wired the same way, using two isolated outputs.

**Power up** with the bench supply at 12 V and its current limit at 0.5 A on each output:

| Check | Expect |
|---|---|
| +12 V current | about 0.15-0.2 A (calculated) |
| -12 V current | under 0.1 A (calculated) |
| LEDs marked +12V ON and -12V ON | both lit (AFE rev 4.2 and later) |
| `J_PROBE_CTRL` +12V and -12V, to GND | close to the supply |
| `J_PROBE_CTRL` +5V, to GND | 5.0 V |
| `C_LDO_OUT`, across the capacitor | 10.0 V |

If a supply reaches its current limit, or anything gets hot, switch off and find out why before going on.  A dark LED means
a blown fuse, a reversed supply, or no supply.

Switch off.  Then plug the AFE, the BNC adapter and the AD3 together, all face up, with the AFE raised on its standoffs
and nothing metal under it.  **A header that is one column off puts the AD3's supplies on the wrong pins**, so check:

* the adapter's W1 and W2 sockets are on the same side as the AFE's `W1` and `W2`, and CH1 and CH2 likewise;
* all 2 x 15 pins go in, with none left over at either end.

Connect the AD3 straight to the PC, not through a hub.  Switch the +-12 V back on and run:

```
python measurements\v1_bringup\scripts\status.py
```

V+ should read about +5 V and V- about -5 V, and the script should end with `closed: no errors`.

## 5. Fill the magnet

**Read [Handle the magnets with care](../README.md#handle-the-magnets-with-care) first.**  Then follow
[the insertion guide's steps](Halbach_Magnet_and_Coil_Analysis.md#58-the-insertion-guide).  In short:

1. Tap the holder's M3 holes while it is empty.  Screw the guide on with the four brass M3 x 10 screws, and try each
   channel with the brass or wooden bar.
2. Mark the N face of each magnet, one at a time.
3. Insert them in the order **right, left, top, bottom**, matching the letters engraved on the holder.
4. Tighten each magnet's two nylon grub screws **before** you let go of the push rod.
   Use a non-magnetic screwdriver: a steel one is pulled hard.
5. Take the guide off, and finish all of this before the holder goes on the base.  The bottom screws cannot be reached afterwards.

![Which way each magnet points: the section at lower left](../results/magnet_holder_views.png)

**Check the field** with a gaussmeter in the centre of the bore, if you have one:

| Reading | Meaning |
|---|---|
| about 0.41 T | like ours: 407 mT at the centre, 412 mT at the peak |
| about 0.43 T | the calculated value for perfect magnets |
| about 0.18 or 0.25 T | one magnet is reversed (calculated) |

The proton frequency is **42.58 MHz per tesla**, so 0.41 T gives about 17.5 MHz.  The AFE's silkscreen and parts of
the design notes say 18.29 MHz.  That is the calculated value, not what we measured.

## 6. Put it together

![Plan view, side view and underside of the base](../results/base_layout.png)

The drawing shows 8 mm standoffs under the AFE and the adapter.  Use the 10 mm ones from the parts list, with the
2 mm discs under the AD3, as we did.

1. **Join the tiles.**  Turn them upside down.  Assemble each screw in your fingers (screw, washer, washer, nut),
   drop it into its slot and tighten with the hex key.  Stick on the seven feet, on the solid spots.
2. **Fit the standoffs**: four for the AFE, and four for the probe from underneath.  Replace the adapter's
   two feet with the 10 mm standoffs.  Stick one 2 mm disc near each corner under the AD3, clear of the base's window.
3. **Mount the AFE**, then plug in the adapter and the AD3.  Turn the push screw until the headers are fully home.
   Do not force it.
4. **Mount the probe** with the coil pointing away from the AFE.
5. **Slide the magnet over the coil** from the far end of the base, slowly and straight, with its open face toward
   the AFE and its B0 arrow at the far end.  The board's tip fits a slot in the end wall.  If it binds, stop and look:
   the coil is soft.  Screw the holder down with the four nylon screws, holding a
   steel screwdriver firmly, because the magnet pulls it.  (We suggest this order from the
   geometry; we did not record our own.)
6. **Connect the cables**, with everything switched off:

| From | To | Note |
|---|---|---|
| AD3 adapter **W1** | AFE `W1` | set the adapter's W1 jumper to **50 ohm** |
| AD3 adapter **CH1** | AFE `CH1` | put the 50 ohm feed-through **on the adapter's CH1 socket**; without it, signals read twice too large |
| AFE `TX+` | probe `TX+` | |
| AFE `TX-` | probe `TX-` | same length as TX+ |
| AFE `RX` | probe `RX` | |
| AFE `J_PROBE_CTRL` | probe `J_AFE_CTRL` | ribbon, red stripe at pin 1 on both ends.  All eight wires are needed.  Probe boards before rev 3.3 mark pin 8 `nc` by mistake; it carries `TRG` |
| Packs | AFE `J_BAT_AFE` | as in step 4 |
| AD3 USB-C | the PC, directly | |

Leave W2, CH2, `J_GRAD_OUT` and the AFE's gradient battery terminal empty.  We did not record how the adapter's CH1
AC/DC jumper was set.  The AFE's output already goes through a capacitor, so either position should work.

![The finished system](../measurements/v1_bringup/2026-12-20_summary/nmr_setup_labelled.jpg)

## 7. Test the receiver

This transmits nothing.  From here on, all the scripts are in `measurements\v1_bringup\scripts`, and their results go
into the folder above it:

```
cd measurements\v1_bringup\scripts
python rx_noise.py first
```

Ours, at 17.33 MHz with the probe connected, for comparison:

| | Band-pass sampled | Direct |
|---|---|---|
| Receiving | about 2.6 uV/rtHz | 2.3-2.4 |
| Input clamped | about 2.0 | 1.7-1.9 |

With the AFE's +-12 V off, both states read the same.  If yours do too with it on, the receiver is not working.
Now and then a reading comes out 6-8 dB high.  Repeat it.

## 8. Tune the probe

The coil has to resonate at the magnet's frequency.  Aim for **17.46 MHz**, which worked for us, or for your own
gaussmeter reading times 42.58.

**Change the cables**, with the +-12 V off:

1. Take the RX cable off the AFE, leaving it on the probe, and put that end on one arm of the SMA T.
2. Move the W1 cable from the AFE to the second arm.  Keep the 50 ohm jumper.
3. Move the CH1 cable from the AFE to the third arm, and **take the feed-through off**.
4. Leave the ribbon connected, and switch the +-12 V back on.

**Calibrate.**  Take the RX cable off the *probe*.  That free end is where each load goes:

```
python s11_load.py open       # nothing on the end
python s11_load.py short      # the SMA short
python s11_load.py 50         # the 50 ohm load
python s11_cal.py
```

**Tune.**  Put the RX cable back on the probe, then:

```
python s11_live_plot.py
```

Turn the trimmer marked TUNE until the dip is at your frequency.

* Read the dip's frequency from the title.  The dashed line and the "from f0" figures are fixed at 17.33 MHz.
* More capacitance moves the dip to a lower frequency.
* **The tool itself shifts the dip**, by 80-120 kHz when we used ours, and it springs back when you let go.  Judge the
  tuning with the tool away.
* Our dip was -14 dB at 17.57 MHz as built, and -15 dB at 17.45 MHz after tuning.  Anything below about -10 dB is
  good enough to look for a signal.
* If the trimmer runs out before the dip is low enough, 6.8 or 8.2 pF (C0G, non-magnetic) across `C1` should bring it into range.  This is
  calculated; we did not need it.

Calibrate and tune **on the same day**: the scripts keep each day's files in their own folder.

**Then put every cable back** as in step 6, including the feed-through on CH1.

## 9. Find the echoes

> These scripts transmit.  Never run them with the probe's TX cables or ribbon disconnected.
> **Do not touch the coil, `C1` or the trimmer while one runs:** there is about 100 V on them during the pulses.

Put about 3 cm of tap water in the tube.  Slide it in through the hole in the magnet's far face until the water fills
the coil, and do not force it.

**1. A low-power trial**, to see that everything runs.  Do not expect a signal yet:

```
python cpmg_first.py 17.46 0.5 5 low
```

**2. Look for the frequency**, at full power (3.8 V).  This takes about 8 minutes:

```
python freq_sweep.py 16.9 17.8 50 3.8 5 sweep1
```

Water appeared for us from 17.30 to 17.55 MHz.  A real signal **decays** along the echo train and disappears when you
take the tube out.  A leak from the transmitter does neither.  The probe only passes a narrow band, so if you see
nothing, retune it 100-200 kHz away and sweep again.

**3. Measure at the best frequency**, with 8 scans:

```
python cpmg_first.py 17.46 3.8 5 water pulse180 8 pap_cyclops
```

We got a first echo of about 39 mV, against 1-2 mV of noise.

**4. Find the pulse length.**  The signal should peak at the 90 degree pulse, which was 4.5-5 us for us:

```
python nutation_len.py 17.46 3.8 2 10 1 nut1
```

**5. Measure the decay.**  Run it with water, then with the tube out, and subtract:

```
python t2_scan.py water 2 pap 17.46 5 4095 5 70
python t2_scan.py empty 2 pap 17.46 5 4095 5 70
python t2_subtract.py ..\<date>_t2\water.npz ..\<date>_t2\empty.npz water_minus_empty
```

We got 308 +- 16 ms.  That is shorter than the real T2 of tap water, because the field varies so much across the sample.

**Always use at least two phase-cycled scans.**  They cancel what is left of the transmitter's leak: 1-3 mV on our AD3.  If yours
shows a large spike in the middle of every echo, run `measurements/v1_bringup/scripts/gate_zero.py`.  Wait at least 5 seconds between scans so that the water recovers; the scripts do this already.

![Our results: tuning, echo, pulse length and decay](../measurements/v1_bringup/2026-12-20_summary/nmr_first_signals.png)

**Next, T1.**  `python t1_ir.py water` measures T1 by inversion recovery in about 12 minutes.  We got 2.4 to 2.5 s.
Write down the room temperature with it, because both T1 and the magnet's frequency change with temperature.

What each script does, and every run we made, is in [the bench notes](../measurements/v1_bringup/README.md).

## 10. Shut down

1. Let the script finish, or press Ctrl-C.  It turns the AD3's outputs off as it closes.
2. Switch off both +-12 V packs together.
3. Unplug the AD3's USB cable.
4. Unplug the packs from the board before charging them.  Recharge them at about 11 V; the receiver's 10 V supply fails
   below about 10.4 V.  Do not leave them charging unattended.
5. Take the tube out.
6. Store the magnet away from cards, disks, tools and steel shelves, with a label that says it is a strong magnet.
   Keep it from anyone with a pacemaker or other implant.

## 11. Troubleshooting

| What you see | Likely cause, and what to do |
|---|---|
| `could not load the WaveForms runtime` | WaveForms is not installed |
| `is open in another program` | close the WaveForms application or the other script |
| `nmr_record.dll is not built` | run `nmr_ad3\native\build.bat` |
| V+ stays near 0.2 V, or the supplies will not start | too little USB power: plug the AD3 straight into the PC.  If that fails, unplug the AFE and run `status.py` again |
| A supply LED is dark | flat or reversed pack, or a blown fuse (`F_AFE_P`, `F_AFE_N`) |
| Receiving and clamped noise are the same | the AFE has no +-12 V, or the ribbon is off or reversed |
| Everything reads twice as large as expected | the 50 ohm feed-through is missing from CH1 |
| No dip while tuning | the ribbon is off, the AFE has no +-12 V, the feed-through is still on CH1, or the coil or a capacitor has a bad joint |
| The tuning scripts cannot find a file | the calibration is from another day: repeat it |
| A steady signal that does not decay | the transmitter's leak: use `pap` or `pap_cyclops`, compare with the tube out, and run `gate_zero.py` |
| No water signal at all | wrong frequency (step 9.2), the probe is tuned elsewhere, the water is not in the coil, or a magnet is reversed |
| Scans are repeated, or fail with lost samples | the PC stalled: close other programs, and use a USB port on the PC itself |
| Bursts of noise and sharp lines near 18.4 and 18.8 MHz | probably pickup by the unshielded coil: move the set-up away from power supplies and screens |

If you build one, please open an issue and tell us what this guide got wrong.
