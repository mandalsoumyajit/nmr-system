"""NMR_v2_AFE: the AFE v2's schematic: controller, gradient drivers and RF (docs/AFE_v2_Controller.md).

    called by generate_kicad_v2.py:  "%ProgramFiles%\\KiCad\\10.0\\bin\\python.exe" generate_kicad_v2.py afe

The controller: the RP2354A and its support, its supplies, the gradient set-points and gates, the
thermostat, the AD3 header's controller lines and the bring-up test points.  The gradients: their
12 V supply, W2's carrier with GRAD_ZERO and SAFE, and per channel a power stage and a voltage loop,
the voltage-mode driver of section 5 as simulate_driver_components.py simulated it.  The RF: v1's
transmitter, receiver, AFE battery and isolator, and AD3 analog interface, the receiver's
band-pass retuned for the v2 probe's 16.50 MHz (section 12).

Pin numbers are READ from KiCad's own library symbols (KI_SYM, each citing its datasheet), not
typed in, where KiCad has the part (the LT1715 it has not: typed from ADI's 1715fa); a part here
lists its pins by number, and the names come from the library.  The RP2354A
is the RP2350A with 2 MB of flash in the package on the same QFN-60 pinout (KiCad carries the
RP2350A).  Values that come from a vendor's reference circuit and are not yet checked against it
are marked CONFIRM in the value and listed in docs/AFE_v2_Controller.md section 11.

The controller's own supply rails (+12V_CTL, +5V_CTL, +3V3_CTL, +3V3_A, +1V1_CORE) are rail
symbols in the NMR namespace, which v1's sheet builder draws.  They are not added to v1's
NMR_Custom.kicad_sym (a filed, fabricated library): this project's "NMR" library is
kicad/libraries/NMR_v2_AFE.kicad_sym, v1's symbols plus these rails, written by v1's own writer.
"""

from __future__ import annotations

import copy
import math
import pathlib
import re
import tempfile

import generate_kicad_projects as gk

G = gk.G
KI_SYM = gk.KICAD_CLI.parents[1] / "share" / "kicad" / "symbols"
AFE_LIB = gk.LIB_DIR / "NMR_v2_AFE.kicad_sym"
RAILS = ("+12V_CTL", "+5V_CTL", "+5V3_DAC", "+3V3_CTL", "+3V3_A", "+1V1_CORE")
GND = "GND_AD3"                    # the controller sits in the AD3's ground domain (doc section 8)


# ------------------------------------------------------------------ symbols from KiCad's libraries
def kicad_pins(lib: str, name: str) -> dict[str, str]:
    """{pin number: pin name} of a KiCad library symbol, following ``extends``."""
    text = (KI_SYM / f"{lib}.kicad_sym").read_text(encoding="utf-8")
    i = text.find(f'(symbol "{name}"')
    if i < 0:
        raise KeyError(f"{lib}:{name} not in KiCad's library")
    depth, j = 0, i
    while True:
        depth += (text[j] == "(") - (text[j] == ")")
        j += 1
        if depth == 0:
            break
    blk = text[i:j]
    ext = re.search(r'\(extends "([^"]+)"\)', blk)
    if ext:
        return kicad_pins(lib, ext.group(1))
    return {num: nm for nm, num in re.findall(r'\(pin \w+ \w+.*?\(name "([^"]*)".*?\(number "([^"]*)"', blk, re.S)}


def ic(sid: str, prefix: str, val: str, fp: str, descr: str, left: list[str], right: list[str],
       names: dict[str, str], bw: float = 20.32, pitch: float = 5.08, rpitch: float | None = None,
       top: list[str] = (), bottom: list[str] = (), tpitch: float = 7.62) -> None:
    """A box symbol: pins by number down the left and right edges and across the top and bottom, on
    the 2.54 grid.  Pins sit 5.08 apart, as v1's: a rail symbol on a pin then never lands on its
    neighbour's (at 2.54 one shorted FAULT to ground).  ``rpitch`` 2.54 suits a side of labels only;
    across the top and bottom, rail names need ``tpitch`` 7.62."""
    rp = rpitch or pitch
    span = max(len(left) * pitch, len(right) * rp)
    bh = math.ceil((span + 2.54) / 5.08) * 5.08                    # half of it a multiple of 2.54
    xp, yp = bw / 2 + 2.54, bh / 2 + 2.54

    def side(pins, p):                                              # top to bottom, centred, on the grid
        k0 = math.ceil((len(pins) - 1) / 2)
        return [(n, (k0 - k) * p) for k, n in enumerate(pins)]

    def across(pins):                                               # left to right, centred
        k0 = math.ceil((len(pins) - 1) / 2)
        return [(n, (k - k0) * tpitch) for k, n in enumerate(pins)]
    pins = [(n, names[n] or n, -xp, y, 0, "passive") for n, y in side(left, pitch)]
    pins += [(n, names[n] or n, xp, y, 180, "passive") for n, y in side(right, rp)]
    pins += [(n, names[n] or n, x, yp, 270, "passive") for n, x in across(top)]
    pins += [(n, names[n] or n, x, -yp, 90, "passive") for n, x in across(bottom)]
    assert sorted(p[0] for p in pins) == sorted(names), (sid, sorted(set(names) - {p[0] for p in pins}))
    assert all(abs(c / 2.54 - round(c / 2.54)) < 1e-6 for p in pins for c in p[2:4]), (sid, "pin off the 2.54 grid")
    gk.MASTER_SYMBOLS[sid] = {"sym_id": sid, "ref_prefix": prefix, "default_val": val, "default_fp": fp,
                              "pins": pins, "box_w": bw, "box_h": bh, "descr": descr,
                              "hide_pins": False, "pin_len": 2.54, "gfx": None, "orient": "H"}


def like(src: str, sid: str, prefix: str, val: str, fp: str, descr: str, in_bom: bool = True) -> None:
    """A two-pin symbol drawn as v1's ``src`` (resistor, horizontal or vertical) with another part in it."""
    d = copy.deepcopy(gk.MASTER_SYMBOLS[src])
    d.update({"sym_id": sid, "ref_prefix": prefix, "default_val": val, "default_fp": fp, "descr": descr})
    if not in_bom:
        d["in_bom"] = False
    gk.MASTER_SYMBOLS[sid] = d


def add_symbols() -> None:
    """The controller's parts and rails (called from generate_kicad_v2.add_v2_symbols)."""
    mcu = kicad_pins("MCU_RaspberryPi", "RP2350A")
    # the 3.3 V supplies across the top, the 1.1 V core and the grounds across the bottom, the system
    # pins on the left, GPIO0-29 down the right (labels only, so 2.54 apart)
    top = ["1", "11", "20", "30", "38", "45", "49", "44", "53", "54"]
    bottom = ["6", "23", "39", "50", "47", "61"]
    left = ["46", "48", "21", "22", "26", "24", "25", "52", "51", "60", "56", "57", "59", "58", "55"]
    gpio = sorted((p for p in mcu if mcu[p].startswith("GPIO")), key=lambda p: int(re.match(r"GPIO(\d+)", mcu[p]).group(1)))
    ic("NMR_v2:RP2354A", "U", "RP2354A", "Package_DFN_QFN:QFN-60-1EP_7x7mm_P0.4mm_EP3.4x3.4mm",
       "Raspberry Pi RP2354A: RP2350A (dual Cortex-M33, 150 MHz, 520 KB SRAM, 12 PIO SMs) with 2 MB flash in the package",
       left, gpio, mcu, bw=86.36, rpitch=2.54, top=top, bottom=bottom)
    dac = kicad_pins("Analog_DAC", "DAC80504")
    ic("NMR_v2:DAC80504", "U", "DAC80504RTE", "Package_DFN_QFN:Texas_RTE0016D_WQFN-16-1EP_3x3mm_P0.5mm_EP0.8x0.8mm",
       "TI DAC80504 16-bit quad voltage-output DAC, 2.5 V internal reference, SPI",
       ["14", "13", "12", "11", "9", "8", "10", "16", "15"], ["2", "3", "4", "5", "1", "7", "6", "17"], dac, bw=25.40)
    adc = kicad_pins("Analog_ADC", "ADS1220xPW")
    ic("NMR_v2:ADS1220", "U", "ADS1220IPWR", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
       "TI ADS1220 24-bit 4-input delta-sigma ADC, SPI",
       ["16", "15", "14", "1", "2", "3", "13", "4"], ["11", "10", "7", "6", "9", "8", "12", "5"], adc, bw=25.40)
    usb = kicad_pins("Connector", "USB_C_Receptacle_USB2.0_16P")
    ic("NMR_v2:USB_C", "J", "USB_C_Receptacle", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
       "USB 2.0 Type-C receptacle, 16 pins (HRO TYPE-C-31-M-12)",
       ["A6", "B6", "A7", "B7", "A5", "B5", "A8", "B8"], ["A4", "A9", "B4", "B9", "A1", "A12", "B1", "B12", "SH"], usb)
    ic("NMR_v2:74LVC1G123", "U", "74LVC1G123DCU", "Package_SO:VSSOP-8_2.3x2mm_P0.5mm",
       "Single retriggerable monostable (the gradient enable's watchdog)",
       ["1", "2", "3", "4"], ["5", "6", "7", "8"], kicad_pins("74xGxx", "74LVC1G123"))
    buf = kicad_pins("74xGxx", "74LVC1G125")
    buf.update({"1": "~{OE}", "2": "A", "4": "Y"})
    ic("NMR_v2:74LVC1G125", "U", "74LVC1G125DBV", "Package_TO_SOT_SMD:SOT-23-5",
       "Single tri-state buffer with Ioff (the FAULT line into an AD3 that may be off)", ["1", "2", "3"], ["4", "5"], buf)
    cmp_ = kicad_pins("Comparator", "LM393")
    cmp_.update({"1": "OUTA", "2": "-A", "3": "+A", "5": "+B", "6": "-B", "7": "OUTB"})
    ic("NMR_v2:LM393", "U", "LM393DR", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
       "Dual comparator, open-collector outputs (the heater's window cut-off)", ["3", "2", "5", "6", "4"], ["1", "7", "8"], cmp_)
    ic("NMR_v2:L7805", "U", "L78M05CDT", "Package_TO_SOT_SMD:TO-252-2",
       "5 V 500 mA linear regulator, DPAK (linear: no switching near the receiver)", ["1", "2"], ["3"],
       kicad_pins("Regulator_Linear", "L7805"))
    ic("NMR_v2:MIC5205YM5", "U", "MIC5205YM5", "Package_TO_SOT_SMD:SOT-23-5",
       "150 mA LDO, adjustable (1.242 V reference), 16 V input", ["1", "3", "2"], ["5", "4"],
       kicad_pins("Regulator_Linear", "MIC5205YM5"))
    ic("NMR_v2:CP_Tant", "C", "4.7uF_16V_Tant", "Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A",
       "Tantalum capacitor, polarized, pad 1 positive", ["1"], ["2"], {"1": "+", "2": "-"}, bw=10.16)
    ic("NMR_v2:AP2112K-3.3", "U", "AP2112K-3.3TRG1", "Package_TO_SOT_SMD:SOT-23-5",
       "3.3 V 600 mA LDO", ["1", "3", "2"], ["5", "4"], kicad_pins("Regulator_Linear", "AP2112K-3.3"))
    xt = kicad_pins("Device", "Crystal_GND24")
    xt.update({"1": "X1", "3": "X2"})
    ic("NMR_v2:Crystal_4P", "Y", "12MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
       "Crystal, 3.2 x 2.5 mm, four pads (2 and 4 to ground)", ["1", "2"], ["3", "4"], xt, bw=10.16)
    ic("NMR_v2:Conn_Fan4", "J", "Fan_4pin", "Connector:FanPinHeader_1x04_P2.54mm_Vertical",
       "4-wire fan header: GND, +12 V, tachometer, PWM", [], ["1", "2", "3", "4"],
       {"1": "GND", "2": "+12V", "3": "SENSE", "4": "CTRL"}, bw=10.16)
    ic("NMR_v2:Conn_SWD", "J", "SWD", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
       "Serial wire debug header", [], ["1", "2", "3"], {"1": "SWCLK", "2": "GND", "3": "SWDIO"}, bw=10.16)
    # the gradient drivers' parts (section 5).  ADA4807-4ARUZ: KiCad's pins agree with ADI Rev B
    # (TSSOP-14: 1 OUT1, 2 -IN1, 3 +IN1, 4 +VS, 11 -VS, 14 OUT4); drawn inputs left, outputs right
    oa = kicad_pins("Amplifier_Operational", "ADA4807-4ARUZ")
    oa.update({"1": "OUTA", "2": "-INA", "3": "+INA", "5": "+INB", "6": "-INB", "7": "OUTB", "8": "OUTC",
               "9": "-INC", "10": "+INC", "12": "+IND", "13": "-IND", "14": "OUTD"})
    ic("NMR_v2:ADA4807-4", "U", "ADA4807-4ARUZ", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm",
       "ADI ADA4807-4 quad 180 MHz rail-to-rail I/O amplifier, 1 mA per amplifier",
       ["3", "2", "5", "6", "10", "9", "12", "13"], ["1", "7", "8", "14"], oa, rpitch=10.16, top=["4"], bottom=["11"])
    # LT1715 (ADI 1715fa, MSOP-10; KiCad has no symbol): 1 +INA, 2 -INA, 3 -INB, 4 +INB, 5 VEE, 6 GND,
    # 7 OUTB, 8 OUTA, 9 +VS (output supply), 10 VCC
    ic("NMR_v2:LT1715", "U", "LT1715CMS", "Package_SO:MSOP-10_3x3mm_P0.5mm",
       "ADI LT1715 dual 4 ns comparator, separate input and output supplies",
       ["1", "2", "4", "3"], ["8", "7"],
       {"1": "+INA", "2": "-INA", "3": "-INB", "4": "+INB", "5": "VEE", "6": "GND", "7": "OUTB", "8": "OUTA",
        "9": "+VS", "10": "VCC"}, top=["10", "9"], bottom=["5", "6"])
    # SN74LVC1G32 (SCES219W, DBV SOT-23-5): 1 A, 2 B, 3 GND, 4 Y, 5 VCC -- KiCad's symbol has the same numbers
    org = kicad_pins("74xGxx", "74LVC1G32")
    org.update({"1": "A", "2": "B", "4": "Y"})
    ic("NMR_v2:74LVC1G32", "U", "SN74LVC1G32DBVR", "Package_TO_SOT_SMD:SOT-23-5", "Single 2-input OR gate",
       ["1", "2", "3"], ["4", "5"], org)
    like("NMR:R", "NMR_v2:L_XAL6060", "L", "XAL6060-472MEB", "Inductor_SMD:L_Coilcraft_XAL6060-XXX",
         "Coilcraft XAL6060-472ME, 4.7 uH +-20 %, 14.4 mOhm max, 10.5 A Isat (Doc 887-1)")
    ic("NMR_v2:CP_Elec", "C", "470uF_25V", "Capacitor_SMD:CP_Elec_10x10.5",
       "Aluminium electrolytic capacitor, polarized, pad 1 positive", ["1"], ["2"], {"1": "+", "2": "-"}, bw=10.16)
    like("NMR:R", "NMR_v2:L", "L", "3.3uH", "Inductor_SMD:L_Changjiang_FTC201610S", "Inductor, 2016 metric")
    like("NMR:R_V", "NMR_v2:NTC_V", "RT", "NTC_10k", "Resistor_SMD:R_0805_2012Metric", "NTC thermistor, 10 k at 25 C")
    like("NMR:R", "NMR_v2:SW_Push", "SW", "BOOTSEL", "Button_Switch_SMD:SW_SPST_B3U-1000P", "Push button, normally open")
    gk.MASTER_SYMBOLS["NMR_v2:TP"] = {
        "sym_id": "NMR_v2:TP", "ref_prefix": "TP", "default_val": "TP", "default_fp": "TestPoint:TestPoint_Pad_D1.5mm",
        "pins": [("1", "1", -5.08, 0.0, 0, "passive")], "box_w": 5.08, "box_h": 2.032, "descr": "Test point (bring-up probe)",
        "hide_pins": True, "pin_len": 2.54, "gfx": None, "orient": "H", "in_bom": False}
    for r in RAILS:                     # rail symbols as v1 draws them (get_master_symbol_defs)
        gk.POWER_RAIL_NETS.add(r)
        d = copy.deepcopy(gk.MASTER_SYMBOLS["NMR:+5V_AD3"])
        d.update({"sym_id": f"NMR:{r}", "default_val": r, "descr": f"Global Power/Ground Symbol for {r}"})
        d["pins"] = [("1", r) + tuple(d["pins"][0][2:])]
        gk.MASTER_SYMBOLS[f"NMR:{r}"] = d


def write_library() -> pathlib.Path:
    """This project's "NMR" library: v1's symbols and the controller's rails, written by v1's writer."""
    saved_syms, saved_dir = gk.MASTER_SYMBOLS, gk.LIB_DIR
    with tempfile.TemporaryDirectory() as tmp:
        gk.MASTER_SYMBOLS = {k: v for k, v in saved_syms.items() if k.startswith("NMR:")}
        gk.LIB_DIR = pathlib.Path(tmp)
        try:
            gk.write_custom_symbol_library()
        finally:
            gk.MASTER_SYMBOLS, gk.LIB_DIR = saved_syms, saved_dir
        AFE_LIB.write_text((pathlib.Path(tmp) / "NMR_Custom.kicad_sym").read_text(encoding="utf-8"), encoding="utf-8")
    return AFE_LIB


# ------------------------------------------------------------------ sheets
def caps(s, items: list[tuple[str, str, str]], x0: int, y0: int, dx: int = 7, per_row: int = 6, dy: int = 10) -> None:
    """Decoupling capacitors in a grid: (ref, value, rail), each from its rail to ground."""
    for k, (ref, val, rail) in enumerate(items):
        r, c = divmod(k, per_row)
        s.place("NMR:C_V", ref, val, G(x0 + dx * c), G(y0 + dy * r), {"1": rail, "2": GND})


def mcu_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_mcu.kicad_sch", "1_Controller_RP2354A", "Sheet 2: Controller - RP2354A", 2,
              "RP2354A (RP2350A + 2 MB flash): core regulator, crystal, USB-C, BOOTSEL, SWD",
              "Core 1 + PIO play the gradients; core 0 runs USB and the thermostat")
    s.add_box(12.0, 14.0, 283.0, 192.0, "RP2354A: supplies and core regulator | crystal | USB-C | BOOTSEL | SWD | GPIO map")
    io = {"2": "DAC_SDI", "3": "DAC_SCLK", "4": "DAC_CS", "5": "VBUS_DET",
          "7": "GZ_EN_MCU", "8": "GZ_CLAMP_MCU", "9": "GRAD_TRIP_OK", "10": "GX_EN_MCU", "12": "GX_CLAMP_MCU",
          "13": "CARRIER_OK", "14": "GY_EN_MCU", "15": "GY_CLAMP_MCU", "16": "GRAD_SAFE",
          "17": "GRAD_TRIG", "18": "SCAN_ACTIVE", "19": "WDOG_KICK",
          "27": "ADS_MISO", "28": "ADS_CS", "29": "ADS_SCLK", "31": "ADS_MOSI", "32": "ADS_DRDY",
          "33": "HTR_PWM", "34": "FAN_PWM", "35": "FAN_TACH", "36": "FAULT", "37": "HTR_OK",
          "40": "GZ_IMON_ADC", "41": "GX_IMON_ADC", "42": "GY_IMON_ADC", "43": "V12_MON"}
    pw = {p: "+3V3_CTL" for p in ("1", "11", "20", "30", "38", "45", "49", "44", "53", "54")}
    pw.update({p: "+1V1_CORE" for p in ("6", "23", "39", "50")})
    pw.update({"46": "VREG_AVDD", "48": "VREG_LX", "47": GND, "61": GND, "21": "XIN", "22": "XOUT",
               "26": "RUN", "24": "SWCLK", "25": "SWDIO", "52": "USB_DP", "51": "USB_DM", "60": "QSPI_SS"})
    # (QSPI_SCLK, SD0-SD3 reach the in-package flash too; left unconnected, RP2350 datasheet 14.3)
    s.place("NMR_v2:RP2354A", "U_MCU", "RP2354A", G(50), G(34), {**pw, **io})
    caps(s, [(f"C_IO{k}", "100nF", "+3V3_CTL") for k in range(1, 7)]
         + [(f"C_DV{k}", "100nF", "+1V1_CORE") for k in range(1, 4)]
         + [("C_DVB", "4.7uF", "+1V1_CORE"), ("C_VIN", "4.7uF", "+3V3_CTL"),
            ("C_ADC", "100nF", "+3V3_CTL"), ("C_OTP", "100nF", "+3V3_CTL"),
            ("C_QSPI", "100nF", "+3V3_CTL"), ("C_3V3B", "10uF", "+3V3_CTL")], 8, 60, per_row=9)
    s.place("NMR:C_V", "C_VAV", "4.7uF", G(74), G(12), {"1": "VREG_AVDD", "2": GND})
    # 12 MHz crystal: 1 k in series with XOUT, 15 pF loads; this crystal only (Hardware design with RP2350, 4.1)
    s.place("NMR_v2:Crystal_4P", "Y1", "12MHz_ABM8-272-T3", G(14), G(26), {"1": "XIN", "2": GND, "3": "XOUT_R", "4": GND})
    s.place("NMR:R", "R_XO", "1k", G(14), G(34), {"1": "XOUT", "2": "XOUT_R"})
    s.place("NMR:C_V", "C_XI", "15pF_C0G", G(8), G(42), {"1": "XIN", "2": GND})
    s.place("NMR:C_V", "C_XO", "15pF_C0G", G(20), G(42), {"1": "XOUT_R", "2": GND})
    s.place("NMR_v2:Conn_SWD", "J_SWD", "SWD", G(14), G(52), {"1": "SWCLK", "2": GND, "3": "SWDIO"})
    s.place("NMR:R", "R_VAV", "33R", G(84), G(10), {"1": "+3V3_CTL", "2": "VREG_AVDD"})
    # the polarity-dotted Abracon part, dot oriented as the Pico 2's layout: a reversed winding upsets the regulator
    s.place("NMR_v2:L", "L_CORE", "3.3uH_AOTA-B201610S3R3", G(84), G(16), {"1": "VREG_LX", "2": "+1V1_CORE"})
    s.place("NMR:R_V", "R_RUN", "10k", G(84), G(26), {"1": "+3V3_CTL", "2": "RUN"})
    # BOOTSEL: QSPI_SS pulled low through 1 k at reset (the Pico 2's circuit)
    s.place("NMR:R", "R_BOOT", "1k", G(84), G(36), {"1": "QSPI_SS", "2": "BOOT_N"})
    s.place("NMR_v2:SW_Push", "SW_BOOT", "BOOTSEL", G(84), G(42), {"1": "BOOT_N", "2": GND})
    s.place("NMR:R", "R_DP", "27R", G(84), G(52), {"1": "USB_DP", "2": "USB_CONN_DP"})
    s.place("NMR:R", "R_DM", "27R", G(84), G(57), {"1": "USB_DM", "2": "USB_CONN_DM"})
    # USB-C as a device: 27 R in each data line, 5.1 k on each CC, VBUS sensed only (the board is powered by +12V_CTL)
    s.place("NMR_v2:USB_C", "J_USB", "USB_C", G(102), G(24),
            {"A6": "USB_CONN_DP", "B6": "USB_CONN_DP", "A7": "USB_CONN_DM", "B7": "USB_CONN_DM", "A5": "USB_CC1",
             "B5": "USB_CC2", "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
             "A1": GND, "A12": GND, "B1": GND, "B12": GND, "SH": GND})
    s.place("NMR:R_V", "R_CC1", "5.1k", G(98), G(44), {"1": "USB_CC1", "2": GND})
    s.place("NMR:R_V", "R_CC2", "5.1k", G(105), G(44), {"1": "USB_CC2", "2": GND})
    s.place("NMR:R_V", "R_VB1", "10k", G(98), G(55), {"1": "VBUS", "2": "VBUS_DET"})
    s.place("NMR:R_V", "R_VB2", "20k", G(105), G(55), {"1": "VBUS_DET", "2": GND})
    s.labels(*sorted({n for n in list(io.values()) + list(pw.values()) if n not in gk.POWER_RAIL_NETS}
                     | {"XOUT_R", "BOOT_N", "USB_CONN_DP", "USB_CONN_DM", "USB_CC1", "USB_CC2", "VBUS"}))
    return s


def power_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_power.kicad_sch", "2_Controller_Supplies", "Sheet 3: Controller - supplies", 3,
              "+12V_CTL from the heater's supply (always on): fuse, reverse-polarity P-FET",
              "+5V_CTL L78M05; +5V3_DAC MIC5205; +3V3_CTL AP2112K; +3V3_A MCP1700 (all linear)")
    s.add_box(12.0, 14.0, 283.0, 192.0, "12 V in -> fuse -> reverse protection -> +12V_CTL -> +5V_CTL, +5V3_DAC -> +3V3")
    s.place("NMR:ScrewTerm_2Pin", "J_PWR_CTL", "12V_Heater_Supply", G(14), G(20), {"1": "V12_RAW", "2": GND})
    s.place("NMR:Fuse", "F_CTL", "PTC_1.5A", G(28), G(20), {"1": "V12_RAW", "2": "V12_FUSED"})
    s.place("NMR:AO3407A", "Q_REV", "AO3407A", G(46), G(20), {"3": "V12_FUSED", "2": "+12V_CTL", "1": "QREV_G"})
    s.place("NMR:R_V", "R_QREV", "10k", G(49), G(32), {"1": "QREV_G", "2": GND})
    caps(s, [("C_12A", "22uF_25V", "+12V_CTL"), ("C_12B", "100nF", "+12V_CTL")], 58, 22)
    s.place("NMR_v2:L7805", "U_5V", "L78M05CDT", G(80), G(20), {"1": "+12V_CTL", "2": GND, "3": "+5V_CTL"})
    caps(s, [("C_5I", "1uF_25V", "+12V_CTL"), ("C_5O", "10uF", "+5V_CTL")], 92, 22)
    s.place("NMR_v2:AP2112K-3.3", "U_3V3", "AP2112K-3.3", G(30), G(46), {"1": "+5V_CTL", "3": "+5V_CTL", "2": GND, "5": "+3V3_CTL"})
    caps(s, [("C_3I", "1uF", "+5V_CTL"), ("C_3O", "10uF", "+3V3_CTL")], 44, 48)
    s.place("NMR:MCP1700_3V3", "U_3V3A", "MCP1700-3302E", G(66), G(46), {"3": "+5V_CTL", "1": GND, "2": "+3V3_A"})
    caps(s, [("C_AI", "1uF", "+5V_CTL"), ("C_AO", "1uF", "+3V3_A")], 80, 48)
    # the DAC's own supply: its 5.0 V full scale needs headroom over a 4.8 V L78M05 (SBAS871C: VDD - 4 mV
    # unloaded, 5.5 V max).  The MIC5205's 1.242 V sits between OUT and ADJ (DS20005785A, 4.8): R1 OUT-ADJ,
    # R2 ADJ-GND, 1.242 V x (1 + 33.2 k / 10.2 k) = 5.29 V.  470 pF on ADJ (its figure 4-3), so 2.2 uF
    # minimum out, with about 5 R or less of ESR and not ultra-low: a tantalum, placed at the DAC
    s.place("NMR_v2:MIC5205YM5", "U_5V3", "MIC5205YM5", G(24), G(66),
            {"1": "+12V_CTL", "3": "+12V_CTL", "2": GND, "5": "+5V3_DAC", "4": "DAC5_ADJ"})
    s.place("NMR:R_V", "R_5V3A", "10.2k_1%", G(36), G(60), {"1": "+5V3_DAC", "2": "DAC5_ADJ"})
    s.place("NMR:R_V", "R_5V3B", "33.2k_1%", G(42), G(70), {"1": "DAC5_ADJ", "2": GND})
    s.place("NMR:C_V", "C_5V3N", "470pF", G(48), G(70), {"1": "DAC5_ADJ", "2": GND})
    caps(s, [("C_53I", "1uF_25V", "+12V_CTL")], 56, 66)
    s.place("NMR_v2:CP_Tant", "C_53O", "4.7uF_16V_Tant", G(64), G(58), {"1": "+5V3_DAC", "2": GND})
    # +12V_CTL to the RP2354A's ADC3: 100 k / 22 k, 2.2 V at 12 V
    s.place("NMR:R_V", "R_V12A", "100k", G(96), G(40), {"1": "+12V_CTL", "2": "V12_MON"})
    s.place("NMR:R_V", "R_V12B", "22k", G(96), G(60), {"1": "V12_MON", "2": GND})
    s.place("NMR:C_V", "C_V12", "100nF", G(84), G(60), {"1": "V12_MON", "2": GND})
    s.place("NMR:R_V", "R_LED_C", "10k", G(105), G(40), {"1": "+12V_CTL", "2": "LED_C_A"})    # supply LED, as v1's
    s.place("NMR:LED_V", "D_LED_C", "LED_Green_0805", G(105), G(45), {"2": "LED_C_A", "1": GND})
    s.labels("V12_RAW", "V12_MON", "DAC5_ADJ")  # (V12_FUSED and QREV_G are short wires)
    return s


CH = ("Z", "X", "Y")


def setpoint_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_setpoints.kicad_sch", "3_Gradient_Setpoints_And_Gates", "Sheet 4: Controller - gradient set-points and gates", 4,
              "DAC80504 OUT0-2: Gz, Gx, Gy voltage commands, 0-5 V for -11..+11 V; OUT3 GRAD_ZERO (2.5 V)",
              "EN, CLAMP pass only when GRAD_SAFE: SCAN_ACTIVE, WDOG_OK, CARRIER_OK and no trip (sheet 9)")
    s.add_box(12.0, 14.0, 283.0, 192.0, "Set-point DAC | hardware enable gating | watchdog | current monitor inputs")
    # GAIN to VIO = x2, RSTSEL low = power-on at zero scale, REFDIV low = 2.5 V undivided, LDAC low with the
    # SYNC register's reset (asynchronous) = each channel updates on its own CS rising edge (SBAS871C);
    # VDD from +5V3_DAC so the 5.0 V full scale has headroom (sheet 3)
    s.place("NMR_v2:DAC80504", "U_DAC", "DAC80504RTE", G(26), G(24),
            {"14": "DAC_SDI", "13": "DAC_SCLK", "12": "DAC_CS", "11": GND, "9": GND, "8": "+3V3_CTL", "10": GND,
             "16": "+3V3_CTL", "2": "GZ_SET_DAC", "3": "GX_SET_DAC", "4": "GY_SET_DAC", "5": "GRAD_ZERO_DAC",
             "1": "DAC_REF", "7": "+5V3_DAC", "6": GND, "17": GND})
    caps(s, [("C_DREF", "150nF", "DAC_REF"), ("C_DVDD", "100nF", "+5V3_DAC"),
             ("C_DVIO", "100nF", "+3V3_CTL")], 8, 46)
    for k, c in enumerate(CH):
        s.place("NMR:R", f"R_S{c}", "100R", G(46), G(14 + 5 * k), {"1": f"G{c}_SET_DAC", "2": f"G{c}_SET"})
    # gating: SAFE_SW = SCAN_ACTIVE . WDOG_OK, and GRAD_SAFE adds CARRIER_OK and the latched trip (sheet 9);
    # each EN and CLAMP AND GRAD_SAFE; the heater's PWM AND its window cut-off
    s.place("NMR:74LVC08AD", "U_AND1", "74LVC08AD", G(66), G(22),
            {"1": "SCAN_ACTIVE", "2": "WDOG_OK", "3": "SAFE_SW", "4": "GZ_EN_MCU", "5": "GRAD_SAFE", "6": "GZ_EN",
             "9": "GX_EN_MCU", "10": "GRAD_SAFE", "8": "GX_EN", "12": "GY_EN_MCU", "13": "GRAD_SAFE", "11": "GY_EN",
             "7": GND, "14": "+3V3_CTL"})
    s.place("NMR:74LVC08AD", "U_AND2", "74LVC08AD", G(66), G(48),
            {"1": "GZ_CLAMP_MCU", "2": "GRAD_SAFE", "3": "GZ_CLAMP", "4": "GX_CLAMP_MCU", "5": "GRAD_SAFE", "6": "GX_CLAMP",
             "9": "GY_CLAMP_MCU", "10": "GRAD_SAFE", "8": "GY_CLAMP", "12": "HTR_PWM", "13": "HTR_OK", "11": "HTR_GATE",
             "7": GND, "14": "+3V3_CTL"})
    caps(s, [("C_AND1", "100nF", "+3V3_CTL"), ("C_AND2", "100nF", "+3V3_CTL"), ("C_WDTV", "100nF", "+3V3_CTL")], 40, 66)
    # watchdog: retriggered by every rising WDOG_KICK; Q falls 10-11 ms after the last (Rext 100 k, Cext 100 nF;
    # SCES586E gives 1.0-1.1 ms for 10 k and 0.1 uF)
    s.place("NMR_v2:74LVC1G123", "U_WDT", "74LVC1G123DCU", G(20), G(62),
            {"1": GND, "2": "WDOG_KICK", "3": "+3V3_CTL", "4": GND, "5": "WDOG_OK", "6": "WDT_C", "7": "WDT_RC", "8": "+3V3_CTL"})
    s.place("NMR:C", "C_WDT", "100nF_C0G", G(40), G(56), {"1": "WDT_C", "2": "WDT_RC"})
    s.place("NMR:R_V", "R_WDT", "100k", G(52), G(58), {"1": "+3V3_CTL", "2": "WDT_RC"})
    # current monitors: each driver's sense output (scale per its sheet) through 10 k / 20 k to the ADC
    for k, c in enumerate(CH):
        s.place("NMR:R", f"R_IM{c}", "10k", G(86), G(14 + 5 * k), {"1": f"G{c}_IMON", "2": f"G{c}_IMON_ADC"})
        s.place("NMR:R_V", f"R_IMG{c}", "20k", G(82 + 10 * k), G(36), {"1": f"G{c}_IMON_ADC", "2": GND})
        s.place("NMR:C_V", f"C_IM{c}", "1nF", G(82 + 10 * k), G(50), {"1": f"G{c}_IMON_ADC", "2": GND})
    s.labels(*sorted({"DAC_SDI", "DAC_SCLK", "DAC_CS", "DAC_REF", "GRAD_ZERO_DAC", "SCAN_ACTIVE", "WDOG_OK", "WDOG_KICK",
                      "SAFE_SW", "GRAD_SAFE", "HTR_PWM", "HTR_OK", "HTR_GATE", "WDT_C", "WDT_RC"}
                     | {f"G{c}_{f}" for c in CH for f in ("SET_DAC", "SET", "EN_MCU", "EN", "CLAMP_MCU", "CLAMP",
                                                          "IMON", "IMON_ADC")}))
    return s


TEST_POINTS = ([f"G{c}_{f}" for f in ("SET", "EN", "CLAMP", "IMON", "VS", "U") for c in CH]
               + ["GRAD_ZERO", "TRI", "CARRIER_OK", "GRAD_TRIP_OK", "GRAD_SAFE"])


def testpoint_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_testpoints.kicad_sch", "6_Controller_Test_Points", "Sheet 7: Controller - bring-up test points", 7,
              "Each controller-to-driver line on a pad: set-points, EN, CLAMP, monitors; each loop's VS and U",
              "GRAD_ZERO, TRI, CARRIER_OK, the latched trip and GRAD_SAFE: the bring-up probes")
    s.add_box(12.0, 14.0, 283.0, 192.0, "Test points: one pad per controller-to-driver line")
    for k, net in enumerate(TEST_POINTS):
        r, c = divmod(k, 3)
        s.place("NMR_v2:TP", f"TP_{net}", "TP", G(30 + 24 * c), G(14 + 7 * r), {"1": net})
    s.labels(*TEST_POINTS)
    return s


def thermostat_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_thermostat.kicad_sch", "4_Thermostat", "Sheet 5: Controller - thermostat", 5,
              "ADS1220 on +3V3_A: AIN0 the holder NTC (J_GRAD_OUT 5/10), AIN1 a room NTC",
              "Heater gated by HTR_OK: an LM393 window cuts it above 45 C or with the NTC open")
    s.add_box(12.0, 14.0, 283.0, 192.0, "ADS1220 + two NTCs | window cut-off | heater switch | fan | J_GRAD_OUT (to the probe)")
    s.place("NMR_v2:ADS1220", "U_ADC", "ADS1220IPWR", G(22), G(24),
            {"16": "ADS_MOSI", "15": "ADS_MISO", "14": "ADS_DRDY", "1": "ADS_SCLK", "2": "ADS_CS", "3": GND,
             "13": "+3V3_CTL", "4": GND, "11": "NTC_HOLDER", "10": "NTC_ROOM", "9": "+3V3_A", "8": GND,
             "12": "+3V3_A", "5": GND})
    caps(s, [("C_AAV", "100nF", "+3V3_A"), ("C_AAVB", "1uF", "+3V3_A"), ("C_ADV", "100nF", "+3V3_CTL")], 8, 46)
    # the two dividers from +3V3_A, the reference too: ratiometric (0.1 %, 25 ppm resistors)
    s.place("NMR:R_V", "R_NH", "10k_0.1%", G(46), G(16), {"1": "+3V3_A", "2": "NTC_HOLDER"})
    s.place("NMR:C_V", "C_NH", "100nF", G(50), G(34), {"1": "NTC_HOLDER", "2": GND})
    s.place("NMR:R_V", "R_NR", "10k_0.1%", G(58), G(16), {"1": "+3V3_A", "2": "NTC_ROOM"})
    s.place("NMR_v2:NTC_V", "RT_ROOM", "NTC_10k_B3435", G(58), G(30), {"1": "NTC_ROOM", "2": GND})
    s.place("NMR:C_V", "C_NR", "100nF", G(62), G(42), {"1": "NTC_ROOM", "2": GND})
    # window: A releases HTR_OK while NTC_HOLDER > VT_HOT (cooler than 45 C, B3435 -- CONFIRM the holder NTC's B),
    # B while NTC_HOLDER < VT_OPEN (a sensor is there); 1 M from HTR_OK to VT_HOT gives about 0.4 K of hysteresis.
    # VT_OPEN 2.41 V (an NTC above 27 k, below about -2 C, reads as open): inside the LM393's common-mode range
    # (VCC - 2 V = 2.8 V at a 4.8 V rail), so an open NTC's 3.3 V on IN- alone still pulls B low (SLCS005AH 7.2.2)
    s.place("NMR_v2:LM393", "U_CMP", "LM393DR", G(26), G(62),
            {"3": "NTC_HOLDER", "2": "VT_HOT", "5": "VT_OPEN", "6": "NTC_HOLDER", "4": GND,
             "1": "HTR_OK", "7": "HTR_OK", "8": "+5V_CTL"})
    s.place("NMR:R_V", "R_TH1", "20k", G(44), G(46), {"1": "+3V3_A", "2": "VT_HOT"})
    s.place("NMR:R_V", "R_TH2", "9.76k", G(44), G(60), {"1": "VT_HOT", "2": GND})
    s.place("NMR:R_V", "R_TO1", "10k", G(54), G(46), {"1": "+3V3_A", "2": "VT_OPEN"})
    s.place("NMR:R_V", "R_TO2", "27k", G(54), G(60), {"1": "VT_OPEN", "2": GND})
    s.place("NMR:C_V", "C_TO", "100nF", G(64), G(60), {"1": "VT_OPEN", "2": GND})
    s.place("NMR:R", "R_HYS", "1M", G(44), G(70), {"1": "HTR_OK", "2": "VT_HOT"})
    s.place("NMR:R_V", "R_HOK", "10k", G(64), G(46), {"1": "+3V3_CTL", "2": "HTR_OK"})
    s.place("NMR:C_V", "C_CMP", "100nF", G(8), G(66), {"1": "+5V_CTL", "2": GND})
    # heater: low-side AO3400A on the films' return; +12V_CTL through its own fuse
    s.place("NMR:Fuse", "F_HTR", "PTC_0.75A", G(80), G(12), {"1": "+12V_CTL", "2": "HTR_P_IN"})
    s.place("NMR:AO3400A", "Q_HTR", "AO3400A", G(80), G(22), {"3": "HTR_N_IN", "2": GND, "1": "HTR_G"})
    s.place("NMR:R", "R_HG", "100R", G(76), G(30), {"1": "HTR_GATE", "2": "HTR_G"})
    s.place("NMR:R_V", "R_HGP", "100k", G(88), G(32), {"1": "HTR_G", "2": GND})
    # fan: 4-wire, PWM open-drain (an undriven gate leaves it at full speed), tachometer pulled up to +3V3_CTL
    s.place("NMR:AO3400A", "Q_FAN", "AO3400A", G(80), G(44), {"3": "FAN_CTRL", "2": GND, "1": "FAN_G"})
    s.place("NMR:R", "R_FG", "100R", G(76), G(52), {"1": "FAN_PWM", "2": "FAN_G"})
    s.place("NMR:R_V", "R_FGP", "100k", G(88), G(54), {"1": "FAN_G", "2": GND})
    s.place("NMR:R", "R_TPU", "10k", G(92), G(42), {"1": "+3V3_CTL", "2": "FAN_SENSE"})
    s.place("NMR:R", "R_TS", "1k", G(84), G(60), {"1": "FAN_SENSE", "2": "FAN_TACH"})
    s.place("NMR_v2:Conn_Fan4", "J_FAN", "Fan_4pin", G(100), G(52), {"1": GND, "2": "+12V_CTL", "3": "FAN_SENSE", "4": "FAN_CTRL"})
    # J_GRAD_OUT mates the probe's J_GRAD (straight-through cable): 1/6 Gz, 2/7 Gx, 3/8 Gy (DRV_P the
    # shunt's coil side, DRV_N leg B's filter node), 4/9 heater, 5/10 the holder's NTC
    s.place("NMR_v2:Conn_10Pin_R", "J_GRAD_OUT", "MicroFit_2x5_Grad_Heater_NTC", G(96), G(24),
            {"1": "GZ_DRV_P", "6": "GZ_DRV_N", "2": "GX_DRV_P", "7": "GX_DRV_N", "3": "GY_DRV_P", "8": "GY_DRV_N",
             "4": "HTR_P_IN", "9": "HTR_N_IN", "5": "NTC_HOLDER", "10": GND})
    s.labels("ADS_MOSI", "ADS_MISO", "ADS_DRDY", "ADS_SCLK", "ADS_CS", "NTC_HOLDER", "NTC_ROOM", "VT_HOT", "VT_OPEN",
             "HTR_OK", "HTR_P_IN", "HTR_N_IN", "HTR_G", "HTR_GATE", "FAN_SENSE", "FAN_CTRL", "FAN_G", "FAN_PWM", "FAN_TACH",
             *[f"G{c}_DRV_{e}" for c in CH for e in "PN"])
    return s


def ad3_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_ad3.kicad_sch", "5_AD3_Controller_Lines", "Sheet 6: AD3 header - controller lines", 6,
              "DIO8 -> GRAD_TRIG, DIO9 -> SCAN_ACTIVE, FAULT -> DIO11 (Ioff buffer)",
              "DIO0-2 the T/R SPI and DIO10 TR_GATE to the ISO7740 (sheet 18); +-5 V to sheet 19")
    s.add_box(12.0, 14.0, 283.0, 192.0, "AD3 2x15 header: the controller's lines | pull-downs: a closed AD3 reads as no scan")
    # DIO8 = header 16, DIO9 = 14, DIO11 = 10 (v1's map, discovery_bnc_sch.pdf); V+ 23, V- 24,
    # GND 19 20 25 26; the T/R lines as v1's: DIO0-2 = 15, 13, 11 (CS, SCLK, SDI), DIO10 = 12 (TR_GATE)
    s.place("NMR:Conn_AD3_2x15", "J_AD3_PLUG", "AD3_2x15_Direct_Plug", G(28), G(36),
            {"19": GND, "20": GND, "25": GND, "26": GND, "23": "+5V_AD3", "24": "-5V_AD3", "16": "AD3_DIO8",
             "14": "AD3_DIO9", "10": "AD3_DIO11", "15": "AD3_SPI_CS", "13": "AD3_SPI_SCLK", "11": "AD3_SPI_SDI",
             "12": "AD3_TR_GATE"})
    s.place("NMR:R", "R_TRIG", "100R", G(62), G(22), {"1": "AD3_DIO8", "2": "GRAD_TRIG"})
    s.place("NMR:R_V", "R_TRIGP", "10k", G(72), G(30), {"1": "GRAD_TRIG", "2": GND})
    s.place("NMR:R", "R_SCAN", "100R", G(62), G(40), {"1": "AD3_DIO9", "2": "SCAN_ACTIVE"})
    s.place("NMR:R_V", "R_SCANP", "10k", G(72), G(48), {"1": "SCAN_ACTIVE", "2": GND})
    s.place("NMR_v2:74LVC1G125", "U_FLT", "74LVC1G125DBV", G(64), G(60),
            {"1": GND, "2": "FAULT", "3": GND, "4": "AD3_DIO11", "5": "+3V3_AD3"})
    s.place("NMR:MCP1700_3V3", "U_3V3AD", "MCP1700-3302E", G(90), G(22), {"3": "+5V_AD3", "1": GND, "2": "+3V3_AD3"})
    caps(s, [("C_ADI", "1uF", "+5V_AD3"), ("C_ADO", "1uF", "+3V3_AD3"), ("C_FLT", "100nF", "+3V3_AD3")], 86, 36)
    # v1's four M3 standoffs, one in the RF domain
    for h, y, nm, gnd in (("H1", 44, "TL", GND), ("H2", 48, "TR", "GND_AFE"), ("H3", 52, "BL", GND), ("H4", 56, "BR", GND)):
        s.place("NMR:MountingHole_M3", h, f"M3_Standoff_{nm}", G(104), G(y), {"1": gnd})
    s.labels("AD3_DIO8", "AD3_DIO9", "AD3_DIO11", "GRAD_TRIG", "SCAN_ACTIVE", "FAULT",
             "AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE")
    return s


def labelled(s, wired=()) -> None:
    """Every signal net of a sheet as labels at its pins (the driver sheets are too dense for wires),
    except ``wired``: a local net between neighbours, whose labels at two close vertical pins collide."""
    s.labels(*sorted({net for i in s.instances for net in i["pin_nets"].values()
                      if net not in gk.POWER_RAIL_NETS and net != GND and net not in wired}))


def grad_supply_sheet(P, root, sheet):
    s = sheet(P, root, "grad_supply.kicad_sch", "7_Gradient_Supply", "Sheet 8: Gradient supply (+12V_GRAD)", 8,
              "One 12 V supply for three bridges: fuse, v1's reverse P-FET (conducts both ways)",
              "11-13 V: the EPC2152 VDD (14 V max) is tied to +12V_GRAD, as on v1")
    s.add_box(12.0, 14.0, 283.0, 192.0, "12 V in -> 10 A slow-blow fuse -> AO4407A reverse protection -> +12V_GRAD -> bulk")
    s.place("NMR:ScrewTerm_2Pin", "J_GRAD_PWR", "ScrewTerm_Grad_12V", G(14), G(20), {"1": "V12G_RAW", "2": GND})
    s.place("NMR:Fuse", "F_GRAD", "10A_SlowBlow_0454010.MR_CONFIRM", G(30), G(20), {"1": "V12G_RAW", "2": "V12G_FUSED"},
            fp_override="Fuse:Fuse_Littelfuse-NANO2-451_453")
    # v1's arrangement (sheet 5 of NMR_AFE_Transceiver_Gradient): the channel conducts both ways once on,
    # so energy a bridge returns at the end of a pulse reaches the bulk and the supply
    s.place("NMR:AO4407A", "Q_REV_G", "AO4407A", G(50), G(20),
            {"5": "V12G_FUSED", "6": "V12G_FUSED", "7": "V12G_FUSED", "8": "V12G_FUSED",
             "1": "+12V_GRAD", "2": "+12V_GRAD", "3": "+12V_GRAD", "4": "QG_GATE"})
    s.place("NMR:R_V", "R_QG1", "470k", G(66), G(24), {"1": "+12V_GRAD", "2": "QG_GATE"})
    s.place("NMR:R_V", "R_QG2", "470k", G(66), G(36), {"1": "QG_GATE", "2": GND})
    # bulk at the input; each bridge has its own 4 x 22 uF on its sheet
    s.place("NMR_v2:CP_Elec", "C_GBULK", "470uF_25V_LowESR_CONFIRM", G(84), G(26), {"1": "+12V_GRAD", "2": GND})
    for k in range(2):
        s.place("NMR:C_V", f"C_GIN{k + 1}", "22uF_25V", G(96 + 8 * k), G(26), {"1": "+12V_GRAD", "2": GND},
                fp_override="Capacitor_SMD:C_1210_3225Metric")
    s.place("NMR:R_V", "R_LED_G", "10k", G(84), G(44), {"1": "+12V_GRAD", "2": "LED_G_A"})      # supply LED, as v1's
    s.place("NMR:LED_V", "D_LED_G", "LED_Green_0805", G(84), G(49), {"2": "LED_G_A", "1": GND})
    s.labels("V12G_RAW")
    return s


def carrier_sheet(P, root, sheet):
    s = sheet(P, root, "grad_carrier.kicad_sch", "8_Gradient_Carrier_And_Safety", "Sheet 9: W2 carrier, GRAD_ZERO and SAFE", 9,
              "W2 on SMA, 49.9 R, AC-coupled onto GRAD_ZERO, buffered to TRI; GRAD_ZERO buffered",
              "SAFE = SCAN_ACTIVE.WDOG_OK.CARRIER_OK.TRIP_OK; a trip holds until the scan ends")
    s.add_box(12.0, 14.0, 283.0, 192.0, "W2 carrier -> TRI | GRAD_ZERO | carrier guard | trip thresholds and latch | SAFE")
    # W2 (the AD3's Wavegen, 50 ohm out) terminated here, so the cable is matched both ends; AC coupling
    # re-centres the +-1 V triangle on GRAD_ZERO whatever W2's offset (16 Hz corner)
    s.place("NMR:Conn_SMA_R", "J_W2", "SMA_AD3_W2_Carrier", G(12), G(20), {"1": "W2_IN", "2": GND})
    s.place("NMR:R_V", "R_W2T", "49.9R_1%", G(22), G(26), {"1": "W2_IN", "2": GND})
    s.place("NMR:C", "C_W2", "1uF_X7R_25V", G(30), G(18), {"1": "W2_IN", "2": "W2_AC"})
    s.place("NMR:R_V", "R_W2B", "10k", G(38), G(26), {"1": "W2_AC", "2": "GRAD_ZERO"})
    # A: TRI's buffer (24.9 R out, so the six comparator inputs and their traces are not its load);
    # B: GRAD_ZERO's buffer, 10 R into 10 uF (the integrators' 1 nF caps and the AD8410A REF pins hang
    # on GRAD_ZERO); C, D: spare followers at ground
    s.place("NMR_v2:ADA4807-4", "U_CAR", "ADA4807-4ARUZ", G(76), G(28),
            {"3": "W2_AC", "2": "TRI_SRC", "1": "TRI_SRC", "5": "GRAD_ZERO_DAC", "6": "GZ_BUF", "7": "GZ_BUF",
             "10": GND, "9": "CAR_SPC", "8": "CAR_SPC", "12": GND, "13": "CAR_SPD", "14": "CAR_SPD",
             "4": "+5V_CTL", "11": GND})
    s.place("NMR:R", "R_TRI", "24.9R", G(92), G(20), {"1": "TRI_SRC", "2": "TRI"})
    s.place("NMR:R", "R_GZ", "10R", G(92), G(28), {"1": "GZ_BUF", "2": "GRAD_ZERO"})
    # carrier guard: TRI above 3.0 V (GRAD_ZERO + 0.5 V: the carrier is there AND at least half its
    # amplitude) squared by an LT1715, its rising edges retriggering a 74LVC1G123.  CARRIER_OK falls
    # about 3 us after the last edge (4.99 k, 680 pF; tw = R C as the watchdog's 10 k / 0.1 uF row of
    # SCES586E -- CONFIRM at this small C); the period is 0.64 us
    s.place("NMR_v2:LT1715", "U_CG", "LT1715CMS", G(14), G(48),
            {"1": "TRI", "2": "VT_CAR", "4": GND, "3": "VT_CAR", "8": "CAR_SQ",
             "10": "+5V_CTL", "9": "+3V3_CTL", "5": GND, "6": GND})
    s.place("NMR:R_V", "R_VC1", "10k", G(26), G(42), {"1": "+3V3_A", "2": "VT_CAR"})
    s.place("NMR:R_V", "R_VC2", "100k", G(26), G(54), {"1": "VT_CAR", "2": GND})
    s.place("NMR_v2:74LVC1G123", "U_CGT", "74LVC1G123DCU", G(42), G(48),
            {"1": GND, "2": "CAR_SQ", "3": "+3V3_CTL", "4": GND, "5": "CARRIER_OK", "6": "CG_C", "7": "CG_RC", "8": "+3V3_CTL"})
    s.place("NMR:C_V", "C_CG", "680pF_C0G", G(48), G(56), {"1": "CG_C", "2": "CG_RC"})
    s.place("NMR:R_V", "R_CG", "4.99k_CONFIRM", G(54), G(56), {"1": "+3V3_CTL", "2": "CG_RC"})
    # trip thresholds for the drivers' LM393 windows, on IMON / 2 (1.25 V + 0.25 V/A): VT_HI 2.375 V
    # (+4.50 A), VT_LO 0.126 V (-4.49 A); from +3V3_A, 0.1 %
    s.place("NMR:R", "R_VT1", "7.32k_0.1%", G(50), G(14), {"1": "+3V3_A", "2": "VT_HI"})
    s.place("NMR:R", "R_VT2", "17.8k_0.1%", G(50), G(20), {"1": "VT_HI", "2": "VT_LO"})
    s.place("NMR:R", "R_VT3", "1.00k_0.1%", G(50), G(26), {"1": "VT_LO", "2": GND})
    # the trip: six LM393 outputs (two per driver) wired onto GRAD_TRIP_RAW.  Latched:
    # TRIP_OK = RAW . (TRIP_OK + ~SCAN_ACTIVE), so a trip holds every bridge off until the scan ends,
    # and outside a scan TRIP_OK follows RAW (a DAC that has not yet set GRAD_ZERO reads as a trip)
    s.place("NMR:R_V", "R_TRP", "10k", G(104), G(16), {"1": "+3V3_CTL", "2": "GRAD_TRIP_RAW"})
    s.place("NMR:74LVC2G04", "U_INVT", "SN74LVC2G04DBVR", G(72), G(46),
            {"1": "SCAN_ACTIVE", "6": "SCAN_IDLE", "3": GND, "2": GND, "5": "+3V3_CTL"})
    s.place("NMR_v2:74LVC1G32", "U_ORT", "SN74LVC1G32DBVR", G(72), G(58),
            {"1": "GRAD_TRIP_OK", "2": "SCAN_IDLE", "4": "TRIP_HOLD", "3": GND, "5": "+3V3_CTL"})
    # SAFE: the setpoint sheet's SAFE_SW (SCAN_ACTIVE . WDOG_OK), then CARRIER_OK, then TRIP_OK
    s.place("NMR:74LVC08AD", "U_AND3", "74LVC08AD", G(96), G(54),
            {"1": "SAFE_SW", "2": "CARRIER_OK", "3": "SAFE_SWC", "4": "SAFE_SWC", "5": "GRAD_TRIP_OK", "6": "GRAD_SAFE",
             "9": "GRAD_TRIP_RAW", "10": "TRIP_HOLD", "8": "GRAD_TRIP_OK", "12": GND, "13": GND, "7": GND, "14": "+3V3_CTL"})
    caps(s, [("C_GZ1", "10uF_10V", "GRAD_ZERO"), ("C_GZ2", "100nF", "GRAD_ZERO"), ("C_CAR", "100nF", "+5V_CTL"),
             ("C_CG1", "100nF", "+5V_CTL"), ("C_CG2", "100nF", "+3V3_CTL"), ("C_CGT", "100nF", "+3V3_CTL"),
             ("C_AND3", "100nF", "+3V3_CTL"), ("C_ORT", "100nF", "+3V3_CTL"), ("C_INVT", "100nF", "+3V3_CTL")],
         8, 68, dx=6, per_row=9)
    s.place("NMR:C_V", "C_VTH", "100nF", G(58), G(18), {"1": "VT_HI", "2": GND})
    s.place("NMR:C_V", "C_VTL", "100nF", G(58), G(30), {"1": "VT_LO", "2": GND})
    s.place("NMR:C_V", "C_VC", "100nF", G(32), G(54), {"1": "VT_CAR", "2": GND})
    labelled(s, wired=("VT_CAR", "CG_C", "CG_RC", "TRI_SRC", "GZ_BUF"))
    return s


def stage_sheet(P, root, sheet, c: str, page: int):
    """A driver's power stage (section 5): two EPC2152 legs switching at f0 / 10.5, an LC filter and
    damper per leg, the 25 mOhm shunt after the filter with its AD8410A, and the overcurrent window."""
    g = f"G{c}"
    s = sheet(P, root, f"drv_g{c.lower()}_stage.kicad_sch", f"{page - 1}_G{c}_Power_Stage", f"Sheet {page}: G{c} power stage", page,
              "Two EPC2152 legs; per leg XAL6060-472, 100 nF C0G, damper 6.8 R + 470 nF",
              "25 mOhm after the filter: AD8410A 0.5 V/A on GRAD_ZERO; LM393 trip at +-4.49 A")
    s.add_box(12.0, 14.0, 283.0, 192.0, f"G{c}: two EPC2152 legs -> LC filter + damper -> shunt -> J_GRAD_OUT | monitor | trip")
    for k, leg in enumerate("AB"):
        y = 18 + 24 * k
        sw, f = f"{g}_SW_{leg}", (f"{g}_FA" if leg == "A" else f"{g}_DRV_N")   # leg B's filter node is the coil's return
        s.place("NMR:EPC2152", f"U_HB{c}{leg}", "EPC2152", G(18), G(y),
                {"1": f"{g}_VBOOT_{leg}", "2": "+12V_GRAD", "3": f"{g}_HSIN_{leg}", "4": f"{g}_LSIN_{leg}",
                 "5": "+12V_GRAD", "9": "+12V_GRAD", "6": sw, "7": sw, "10": sw, "11": sw, "8": GND, "12": GND})
        s.place("NMR:C_V", f"C_BT{c}{leg}", "4.7uF_X7R_25V", G(32), G(y - 2), {"1": f"{g}_VBOOT_{leg}", "2": sw})
        s.place("NMR_v2:L_XAL6060", f"L_F{c}{leg}", "XAL6060-472MEB", G(44), G(y + 4), {"1": sw, "2": f})
        s.place("NMR:C_V", f"C_F{c}{leg}", "100nF_C0G_50V_1206", G(54), G(y + 10), {"1": f, "2": GND},
                fp_override="Capacitor_SMD:C_1206_3216Metric")
        s.place("NMR:R_V", f"R_D{c}{leg}", "6.8R", G(62), G(y + 4), {"1": f, "2": f"{g}_D{leg}"})
        s.place("NMR:C_V", f"C_D{c}{leg}", "470nF_X7R_25V", G(62), G(y + 12), {"1": f"{g}_D{leg}", "2": GND})
    s.place("NMR:R_Shunt", f"R_SH{c}", "25mR_1%_1W_2512", G(78), G(18), {"1": f"{g}_FA", "2": f"{g}_DRV_P"})
    # AD8410A (Rev D): +IN on the filter side, so a current FA -> coil reads above GRAD_ZERO; VREF1 and
    # VREF2 together on GRAD_ZERO set the zero (1 V/V); 20 V/V x 25 mOhm = 0.5 V/A
    s.place("NMR:AD8410A", f"U_MON{c}", "AD8410AWBRZ", G(98), G(22),
            {"8": f"{g}_FA", "1": f"{g}_DRV_P", "7": "GRAD_ZERO", "3": "GRAD_ZERO", "5": f"{g}_IMON", "6": "+5V_CTL", "2": GND})
    # the trip window on IMON / 2 (inside the LM393's input range on a 4.8 V rail): A pulls
    # GRAD_TRIP_RAW low above VT_HI, B below VT_LO (sheet 9)
    s.place("NMR:R_V", f"R_IH{c}1", "10k_1%", G(78), G(42), {"1": f"{g}_IMON", "2": f"{g}_IMON_H"})
    s.place("NMR:R_V", f"R_IH{c}2", "10k_1%", G(78), G(52), {"1": f"{g}_IMON_H", "2": GND})
    s.place("NMR_v2:LM393", f"U_TR{c}", "LM393DR", G(94), G(48),
            {"3": "VT_HI", "2": f"{g}_IMON_H", "5": f"{g}_IMON_H", "6": "VT_LO", "4": GND,
             "1": "GRAD_TRIP_RAW", "7": "GRAD_TRIP_RAW", "8": "+5V_CTL"})
    caps(s, [(f"C_VD{c}A", "1uF_25V", "+12V_GRAD"), (f"C_VD{c}B", "1uF_25V", "+12V_GRAD"),
             (f"C_VI{c}A", "100nF_50V", "+12V_GRAD"), (f"C_VI{c}B", "100nF_50V", "+12V_GRAD"),
             (f"C_MN{c}", "100nF", "+5V_CTL"), (f"C_TR{c}", "100nF", "+5V_CTL")], 8, 66, dx=6)
    for k in range(4):                                  # 1210, X7R: each leg's two at its VIN pins
        s.place("NMR:C_V", f"C_BK{c}{k + 1}", "22uF_25V", G(44 + 6 * k), G(66), {"1": "+12V_GRAD", "2": GND},
                fp_override="Capacitor_SMD:C_1210_3225Metric")
    labelled(s, wired=(f"{g}_DA", f"{g}_DB", f"{g}_IMON_H"))
    return s


def loop_sheet(P, root, sheet, c: str, page: int):
    """A driver's voltage loop and modulator, as simulate_driver_components.py: the coil-voltage
    difference amplifier (FA on its non-inverting side), the differential integrator reset while EN
    is low, the u-inverter, the LT1715 pair against TRI, and the gate network of section 5."""
    g = f"G{c}"
    s = sheet(P, root, f"drv_g{c.lower()}_loop.kicad_sch", f"{page - 1}_G{c}_Loop_And_Gates", f"Sheet {page}: G{c} voltage loop and gates", page,
              "VS = GRAD_ZERO + (FA - DRV_N)/4.42; U = GRAD_ZERO + int(SET - VS) / 5.49 us",
              "A: U > TRI, B: 2 GRAD_ZERO - U > TRI; HSIN = EN.PWM, LSIN = (EN+CLAMP).~HSIN")
    s.add_box(12.0, 14.0, 283.0, 192.0, f"G{c}: sense amplifier | integrator + reset | u-inverter | LT1715 vs TRI | gate network")
    s.place("NMR_v2:ADA4807-4", f"U_OA{c}", "ADA4807-4ARUZ", G(62), G(28),
            {"3": f"{g}_DP", "2": f"{g}_DN", "1": f"{g}_VS",                  # A: the coil-voltage difference amplifier
             "5": f"{g}_INT_P", "6": f"{g}_INT_N", "7": f"{g}_U",            # B: the differential integrator
             "10": "GRAD_ZERO", "9": f"{g}_NN", "8": f"{g}_UN",              # C: the u-inverter
             "12": GND, "13": f"{g}_SPARE", "14": f"{g}_SPARE",              # D: spare, a follower at ground
             "4": "+5V_CTL", "11": GND})
    # 0.1 %: the sense ratio sets the coil-voltage scale, and its match sets the rejection of the
    # terminals' 6 V common mode (0.1 % leaves under 3 mV at U, which calibration learns)
    parts = [("R_SA", "44.2k_0.1%", f"{g}_DRV_N", f"{g}_DN"), ("R_SF", "10k_0.1%", f"{g}_DN", f"{g}_VS"),
             ("C_SF", "4.7pF_C0G", f"{g}_DN", f"{g}_VS"), ("R_SB", "44.2k_0.1%", f"{g}_FA", f"{g}_DP"),
             ("R_SG", "10k_0.1%", f"{g}_DP", "GRAD_ZERO"), ("R_IP", "5.49k_0.1%", f"{g}_SET", f"{g}_INT_P"),
             ("C_IP", "1nF_C0G_1%", f"{g}_INT_P", "GRAD_ZERO"), ("R_IN", "5.49k_0.1%", f"{g}_VS", f"{g}_INT_N"),
             ("C_IN", "1nF_C0G_1%", f"{g}_INT_N", f"{g}_U"), ("R_NI", "10k_0.1%", f"{g}_U", f"{g}_NN"),
             ("R_NF", "10k_0.1%", f"{g}_NN", f"{g}_UN")]
    for k, (ref, val, a, b) in enumerate(parts):
        s.place("NMR:C" if ref.startswith("C") else "NMR:R", f"{ref}{c}", val, G(36), G(10 + 5 * k), {"1": a, "2": b})
    # the integrator's reset: both capacitors shorted while EN is low (TS5A3166 on with IN high)
    for k, (com, no) in enumerate(((f"{g}_INT_N", f"{g}_U"), (f"{g}_INT_P", "GRAD_ZERO"))):
        s.place("NMR:TS5A3166", f"U_RS{c}{'NP'[k]}", "TS5A3166DBVR", G(16), G(20 + 20 * k),
                {"2": com, "1": no, "4": f"{g}_EN_N", "3": GND, "5": "+5V_CTL"})
    # LT1715: inputs on 5 V (to VCC - 1.2 V: TRI's 3.5 V top is 0.1 V inside at the L78M05's 4.8 V
    # minimum), outputs on 3.3 V for the gates
    s.place("NMR_v2:LT1715", f"U_CMP{c}", "LT1715CMS", G(94), G(22),
            {"1": f"{g}_U", "2": "TRI", "4": f"{g}_UN", "3": "TRI", "8": f"{g}_PWM_A", "7": f"{g}_PWM_B",
             "10": "+5V_CTL", "9": "+3V3_CTL", "5": GND, "6": GND})
    # the gate network (simulate_voltage_gradient_driver.GATES), at 3.3 V (EPC2152 VIH 2.4 V)
    s.place("NMR:74LVC08AD", f"U_GL{c}", "74LVC08AD", G(92), G(48),
            {"1": f"{g}_EN", "2": f"{g}_PWM_A", "3": f"{g}_HSIN_A", "4": f"{g}_EN", "5": f"{g}_PWM_B", "6": f"{g}_HSIN_B",
             "9": f"{g}_ACTIVE", "10": f"{g}_HSA_N", "8": f"{g}_LSIN_A",
             "12": f"{g}_ACTIVE", "13": f"{g}_HSB_N", "11": f"{g}_LSIN_B", "7": GND, "14": "+3V3_CTL"})
    s.place("NMR:74LVC2G04", f"U_IV{c}", "SN74LVC2G04DBVR", G(62), G(50),
            {"1": f"{g}_HSIN_A", "6": f"{g}_HSA_N", "3": f"{g}_HSIN_B", "4": f"{g}_HSB_N", "2": GND, "5": "+3V3_CTL"})
    s.place("NMR:74LVC2G04", f"U_EI{c}", "SN74LVC2G04DBVR", G(62), G(60),
            {"1": f"{g}_EN", "6": f"{g}_EN_N", "3": GND, "2": GND, "5": "+3V3_CTL"})
    s.place("NMR_v2:74LVC1G32", f"U_OR{c}", "SN74LVC1G32DBVR", G(24), G(58),
            {"1": f"{g}_EN", "2": f"{g}_CLAMP", "4": f"{g}_ACTIVE", "3": GND, "5": "+3V3_CTL"})
    caps(s, [(f"C_ZL{c}", "100nF", "GRAD_ZERO"), (f"C_OA{c}", "100nF", "+5V_CTL"), (f"C_CM{c}1", "100nF", "+5V_CTL"), (f"C_CM{c}2", "100nF", "+3V3_CTL"),
             (f"C_GL{c}", "100nF", "+3V3_CTL"), (f"C_IV{c}", "100nF", "+3V3_CTL"), (f"C_EI{c}", "100nF", "+3V3_CTL"),
             (f"C_OR{c}", "100nF", "+3V3_CTL"), (f"C_RS{c}", "100nF", "+5V_CTL")],
         8, 69, dx=6, per_row=9)
    labelled(s)
    return s


# ------------------------------------------------------------------ the RF: v1's four sheets
# v1's NMR_AFE_Transceiver_Gradient sheets 2, 3, 4 and 7 (generate_kicad_projects.py), carried over
# part for part with their placement.  Changed: the receiver's band-pass, retuned for the v2 probe's
# 16.50 MHz (simulate_rx_v2_retune.py), and the nets between sheets, which join by label here where
# v1 drew hierarchical ports.

def rf_tx_sheet(P, root, sheet):
    s = sheet(P, root, "rf_transmitter.kicad_sch", "15_Isolated_THS3092_BTL_RF_Transmitter",
              "Sheet 16: Galvanically isolated RF transmitter (THS3092 BTL)", 16,
              "As v1: 20.4 V pk differential (2.08 W pk) on +-12 V_AFE; t_90 = 3.32 us",
              "Local 100 nF + 10 uF on V+ and V-")
    s.add_box(15.0, 16.0, 280.0, 170.0, "Galvanically Isolated BTL RF Transmitter (Symmetric THS3092DDA Feedback) & Vertical Decoupling")
    s.place("NMR:PWB_Balun", "T_TX_ISO", "PWB2010-1L_1:1_CT", G(30), G(28),
            {"1": "TX_PRI", "2": "GND_AD3", "3": "GND_AD3", "6": "TX_IN_P", "5": "GND_AFE", "4": "TX_IN_N"})
    s.place("NMR:THS3092", "U_TX", "THS3092DDA_BTL", G(58), G(28),
            {"1": "TX_PA_P", "2": "TX_FB_P", "3": "TX_IN_P", "4": "-12V_AFE",
             "5": "TX_IN_N", "6": "TX_FB_N", "7": "TX_PA_N", "8": "+12V_AFE", "9": "-12V_AFE"})
    # gain 1 + 634 / 84.5 = 8.50 per stage, TI's feedback resistor for this current-feedback part (v1)
    s.place("NMR:R", "R_TX_G1", "84.5R_1%", G(42), G(18), {"1": "GND_AFE", "2": "TX_FB_P"})
    s.place("NMR:R_RL", "R_TX_F1", "634R_1%", G(58), G(18), {"1": "TX_PA_P", "2": "TX_FB_P"})
    s.place("NMR:R", "R_TX_G2", "84.5R_1%", G(42), G(38), {"1": "GND_AFE", "2": "TX_FB_N"})
    s.place("NMR:R_RL", "R_TX_F2", "634R_1%", G(58), G(38), {"1": "TX_PA_N", "2": "TX_FB_N"})
    # R_ISO after the feedback take-off; crossed BAS16J pairs in series (v1: RF doc section 12.7 item 10)
    s.place("NMR:R", "R_ISO_P", "4.99R_1%", G(72), G(22), {"1": "TX_PA_P", "2": "TX_OUT_P"})
    s.place("NMR:R", "R_ISO_N", "4.99R_1%", G(72), G(34), {"1": "TX_PA_N", "2": "TX_OUT_N"})
    s.place("NMR:D", "D_TX_P1", "BAS16J", G(81), G(20), {"2": "TX_OUT_P", "1": "TX_COAX_P"})
    s.place("NMR:D_RL", "D_TX_P2", "BAS16J", G(81), G(24), {"1": "TX_OUT_P", "2": "TX_COAX_P"})
    s.place("NMR:D", "D_TX_N1", "BAS16J", G(81), G(32), {"2": "TX_OUT_N", "1": "TX_COAX_N"})
    s.place("NMR:D_RL", "D_TX_N2", "BAS16J", G(81), G(36), {"1": "TX_OUT_N", "2": "TX_COAX_N"})
    s.place("NMR:Conn_SMA", "J_TX_P", "SMA_To_Probe_TX_P_Coax", G(96), G(23), {"1": "TX_COAX_P", "2": "GND_AFE"})
    s.place("NMR:Conn_SMA", "J_TX_N", "SMA_To_Probe_TX_N_Coax", G(96), G(35), {"1": "TX_COAX_N", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_TX_DP", "100nF_V+_Dec", G(26), G(55), {"1": "+12V_AFE", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_TX_BP", "10uF_25V_X7R_V+_Bulk", G(38), G(55), {"1": "+12V_AFE", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_TX_DN", "100nF_V-_Dec", G(66), G(55), {"1": "-12V_AFE", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_TX_BN", "10uF_25V_X7R_V-_Bulk", G(78), G(55), {"1": "-12V_AFE", "2": "GND_AFE"})
    s.labels("TX_PRI")
    return s


def rf_rx_sheet(P, root, sheet):
    s = sheet(P, root, "rf_receiver.kicad_sch", "16_RF_Receiver_16p50MHz",
              "Sheet 17: RF receiver, GALI-74+ and A2 band-pass, at 16.50 MHz", 17,
              "v1's Case 5 + A2 retuned to 16.50 MHz: LC 1.8 nF / 220 pF / 1.5 nF, MFB 36 pF; +62 dB",
              "Dedicated local 100 nF + 1 uF on U_LNA, U_BPF1, U_BPF2")
    s.add_box(12.0, 14.0, 283.0, 170.0, "RF Receiver Chain (LNA -> 2-Resonator LC BPF -> Stage 1 & 2 MFB BPF -> Balun -> Coax; Top-to-Bottom DC Bias)")
    s.place("NMR:Conn_SMA_R", "J_RX_IN", "SMA_From_Probe_RX", G(12), G(18), {"1": "RX_SMA_50", "2": "GND_AFE"})
    s.place("NMR:C", "C_RX_IN", "10nF_C0G", G(26), G(17), {"1": "RX_SMA_50", "2": "LNA_IN"})
    s.place("NMR:GALI-74+", "U_LNA", "GALI-74+_MMIC", G(40), G(18), {"1": "LNA_IN", "2": "GND_AFE", "3": "LNA_OUT"})
    # GALI-74+ bias from +10 V, 66.5 ohm for 80 mA, 0.41 W: a 1 W 2512 (v1)
    s.place("NMR:R_V", "R_BIAS", "66.5R_1%_1W", G(60), G(13), {"1": "+10V_LT3042", "2": "LNA_BIAS_MID"},
            fp_override="Resistor_SMD:R_2512_6332Metric")
    s.place("NMR:L_Choke_V", "L_BIAS", "4.7uH_RF_Choke", G(72), G(13), {"1": "LNA_BIAS_MID", "2": "LNA_OUT"})
    s.place("NMR:C_V", "C_LNA_DEC", "100nF_LNA_Dec", G(86), G(13), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s.place("NMR:C", "C_LNA_OUT", "10nF_C0G", G(52), G(17), {"1": "LNA_OUT", "2": "RXF_IN"})
    # A2, retuned for 16.50 MHz (simulate_rx_v2_retune.py): the same 1515SQ-47N, 1.8 nF / 220 pF /
    # 1.5 nF (v1 1.5 nF / 200 pF / 1.2 nF), 0.42 dB across 15.97-17.01 MHz
    s.place("NMR:C_V", "C_RXF1", "1.8nF_C0G_2%", G(16), G(62), {"1": "RXF_IN", "2": "GND_AFE"})
    s.place("NMR:L_Choke_V", "L_RXF1", "47nH_1515SQ-47NGE", G(25), G(62), {"1": "RXF_IN", "2": "GND_AFE"},
            fp_override="NMR_Custom:Coilcraft_1515SQ")
    s.place("NMR:C", "C_RXF12", "220pF_C0G_2%", G(32), G(60), {"1": "RXF_IN", "2": "RXF_OUT"})
    s.place("NMR:L_Choke_V", "L_RXF2", "47nH_1515SQ-47NGE", G(39), G(62), {"1": "RXF_OUT", "2": "GND_AFE"},
            fp_override="NMR_Custom:Coilcraft_1515SQ")
    s.place("NMR:C_V", "C_RXF2", "1.5nF_C0G_2%", G(48), G(62), {"1": "RXF_OUT", "2": "GND_AFE"})
    s.place("NMR:C", "C_RXF_DC", "10nF_C0G", G(56), G(60), {"1": "RXF_OUT", "2": "BPF1_S1"})
    # the two MFB stages, v1's R1 56, R2 240 to the 5 V mid-rail, R3 1.00 k, with C 36 pF (v1 33 pF)
    for k, (a, b) in enumerate(((12, "BPF1_S1"), (52, "BPF1_OUT"))):
        n = k + 1
        s.place("NMR:R", f"R_MFB{n}_1", "56R", G(a), G(36), {"1": b, "2": f"BPF{n}_MID"})
        s.place("NMR:R_V", f"R_MFB{n}_2", "240R", G(a + 6), G(44), {"1": f"BPF{n}_MID", "2": "BPF_VREF"})
        s.place("NMR:C", f"C_MFB{n}_A", "36pF_C0G_2%", G(a + 12), G(36), {"1": f"BPF{n}_MID", "2": f"BPF{n}_INN"})
        s.place("NMR:C", f"C_MFB{n}_B", "36pF_C0G_2%", G(a + 24), G(25), {"1": f"BPF{n}_MID", "2": f"BPF{n}_OUT"})
        s.place("NMR:R", f"R_MFB{n}_3", "1.00k_1%", G(a + 24), G(31), {"1": f"BPF{n}_INN", "2": f"BPF{n}_OUT"})
        s.place("NMR:AD8045", f"U_BPF{n}", f"AD8045ARDZ_MFB{n}", G(a + 24), G(39),
                {"1": f"NC_B{n}", "2": f"BPF{n}_INN", "3": "BPF_VREF", "4": "GND_AFE", "5": f"NC_B{n}B",
                 "6": f"BPF{n}_OUT", "7": "+10V_LT3042", "8": f"NC_B{n}C", "9": "GND_AFE"})
    s.place("NMR:C", "C_RX_T2", "470pF_C0G", G(86), G(32), {"1": "BPF2_OUT", "2": "RX_T2_PRI"})
    s.place("NMR:PWB_Balun", "T_RX_ISO", "PWB1040L_1:2_StepUp", G(94), G(38),
            {"1": "RX_T2_PRI", "2": "GND_AFE", "3": "GND_AFE", "6": "CH1_RF_OUT", "5": "GND_AD3", "4": "GND_AD3"})
    s.place("NMR:R_V", "R_CH1_TERM", "402R_1%", G(106), G(39), {"1": "CH1_RF_OUT", "2": "GND_AD3"})
    s.place("NMR:R_V", "R_VREF1", "10k", G(88), G(58), {"1": "+10V_LT3042", "2": "BPF_VREF"})
    s.place("NMR:R_V", "R_VREF2", "10k", G(94), G(58), {"1": "BPF_VREF", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_VREF", "100nF", G(100), G(58), {"1": "BPF_VREF", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_BPF1_DEC", "100nF_BPF1_Dec", G(30), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_BPF1_BLK", "1.0uF_BPF1_Bulk", G(42), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_BPF2_DEC", "100nF_BPF2_Dec", G(68), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_BPF2_BLK", "1.0uF_BPF2_Bulk", G(80), G(56), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s.labels("CH1_RF_OUT")
    return s


def afe_power_sheet(P, root, sheet):
    s = sheet(P, root, "rf_power_isolation.kicad_sch", "17_AFE_Battery_LT3042_And_ISO7740",
              "Sheet 18: AFE battery, LT3042 LDOs and ISO7740 T/R isolator", 18,
              "As v1: +-12 V battery, fuses, reverse FETs; LT3042 +10 V (receiver) and +5V_AFE",
              "ISO7740: the AD3's T/R SPI and TR_GATE to the probe's control IDC (J_PROBE_CTRL)")
    s.add_box(12.0, 14.0, 283.0, 170.0, "5.08mm Screw-Terminal AFE Battery, Dual LT3042 LDOs (+10V & +5V_AFE), & ISO7740DW Quad Isolator")
    s.place("NMR:ScrewTerm_3Pin_R", "J_BAT_AFE", "ScrewTerm_+-12V_AFE", G(14), G(16), {"1": "BAT_P12", "2": "GND_AFE", "3": "BAT_N12"})
    s.place("NMR:Fuse", "F_AFE_P", "2A_Fast_Littelfuse_0466002.NR", G(16), G(32), {"1": "BAT_P12", "2": "BAT_P12_F"})
    s.place("NMR:AO3407A", "Q_REV_P", "AO3407A_RevPol", G(32), G(32), {"3": "BAT_P12_F", "2": "+12V_AFE", "1": "QP_GATE"})
    s.place("NMR:R", "R_QP1", "470k", G(39), G(36), {"1": "QP_GATE", "2": "+12V_AFE"})
    s.place("NMR:R_V", "R_QP2", "470k", G(35), G(39), {"1": "QP_GATE", "2": "GND_AFE"})
    s.place("NMR:Fuse", "F_AFE_N", "2A_Fast_Littelfuse_0466002.NR", G(16), G(48), {"1": "BAT_N12", "2": "BAT_N12_F"})
    s.place("NMR:AO3400A", "Q_REV_N", "AO3400A_RevPol", G(32), G(48), {"3": "BAT_N12_F", "2": "-12V_AFE", "1": "QN_GATE"})
    s.place("NMR:R", "R_QN1", "470k", G(39), G(52), {"1": "QN_GATE", "2": "-12V_AFE"})
    s.place("NMR:R_V", "R_QN2", "470k", G(35), G(55), {"1": "QN_GATE", "2": "GND_AFE"})
    # v1's supply LEDs (its rev 4.2): one on each rail, after the fuse and the MOSFET
    s.place("NMR:R_V", "R_LED_P", "10k", G(16), G(56), {"1": "+12V_AFE", "2": "LED_P_A"})
    s.place("NMR:LED_V", "D_LED_P", "LED_Green_0805", G(16), G(61), {"2": "LED_P_A", "1": "GND_AFE"})
    s.place("NMR:R_V", "R_LED_N", "10k", G(25), G(56), {"1": "-12V_AFE", "2": "LED_N_K"})
    s.place("NMR:LED_V_KT", "D_LED_N", "LED_Green_0805", G(25), G(61), {"1": "LED_N_K", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_LDO_IN", "4.7uF_25V_LDO_In", G(28), G(16), {"1": "+12V_AFE", "2": "GND_AFE"})
    s.place("NMR:LT3042", "U_LDO", "LT3042EDD_+10V_RX", G(52), G(16),
            {"1": "+12V_AFE", "2": "+12V_AFE", "3": "+12V_AFE", "4": "NC_LDO_PG", "5": "GND_AFE",
             "6": "+12V_AFE", "7": "LT3042_SET", "8": "GND_AFE", "9": "+10V_LT3042", "10": "+10V_LT3042", "11": "GND_AFE"})
    s.place("NMR:R_V", "R_SET", "100k_0.1%", G(70), G(18), {"1": "LT3042_SET", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_SET", "4.7uF_X7R", G(82), G(18), {"1": "LT3042_SET", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_LDO_OUT", "10uF_X7R", G(96), G(16), {"1": "+10V_LT3042", "2": "GND_AFE"})
    s.place("NMR:LT3042", "U_LDO_5V", "LT3042EDD_+5V_AFE", G(52), G(33),
            {"1": "+12V_AFE", "2": "+12V_AFE", "3": "+12V_AFE", "4": "NC_LDO5_PG", "5": "GND_AFE",
             "6": "+12V_AFE", "7": "LT3042_SET5", "8": "GND_AFE", "9": "+5V_AFE", "10": "+5V_AFE", "11": "GND_AFE"})
    s.place("NMR:R_V", "R_SET_5V", "49.9k_0.1%", G(70), G(35), {"1": "LT3042_SET5", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_SET_5V", "1.0uF_X7R", G(82), G(35), {"1": "LT3042_SET5", "2": "GND_AFE"})
    s.place("NMR:C_V", "C_5V_OUT", "10uF_16V_X7R", G(96), G(33), {"1": "+5V_AFE", "2": "GND_AFE"})
    # side 1 on the AD3's 3.3 V (sheet 6's MCP1700, as v1's)
    s.place("NMR:C_V", "C_ISO_D1", "100nF_VCC1_Dec", G(44), G(58), {"1": "+3V3_AD3", "2": "GND_AD3"})
    s.place("NMR:ISO7740DW", "U_ISO", "ISO7740DW", G(62), G(54),
            {"1": "+3V3_AD3", "2": "GND_AD3", "3": "AD3_SPI_CS", "4": "AD3_SPI_SCLK",
             "5": "AD3_SPI_SDI", "6": "AD3_TR_GATE", "7": "+3V3_AD3", "8": "GND_AD3",
             "9": "GND_AFE", "10": "+5V_AFE", "11": "TR_GATE_ISO", "12": "SPI_SDI_ISO",
             "13": "SPI_SCLK_ISO", "14": "SPI_CS_ISO", "15": "GND_AFE", "16": "+5V_AFE"})
    s.place("NMR:C_V", "C_ISO_D2", "100nF_VCC2_Dec", G(104), G(52), {"1": "+5V_AFE", "2": "GND_AFE"})
    # the probe's control IDC, unchanged on the v2 probe (its J_AFE_CTRL)
    s.place("NMR:Conn_8Pin", "J_PROBE_CTRL", "Header_To_Probe_IsoSPI", G(96), G(52),
            {"1": "+12V_AFE", "2": "-12V_AFE", "3": "+5V_AFE", "4": "GND_AFE",
             "5": "SPI_CS_ISO", "6": "SPI_SCLK_ISO", "7": "SPI_SDI_ISO", "8": "TR_GATE_ISO"})
    s.labels("BAT_P12", "BAT_N12", "AD3_SPI_CS", "AD3_SPI_SCLK", "AD3_SPI_SDI", "AD3_TR_GATE")
    return s


def ad3_analog_sheet(P, root, sheet):
    s = sheet(P, root, "rf_ad3_analog.kicad_sch", "18_AD3_Analog_Interface_Matched_50R",
              "Sheet 19: AD3 analog interface, matched 50 ohm (W1 in, CH1 out)", 19,
              "As v1: W1 -> 49.9R -> THS3092 x2.5 (+-5 V) -> T_TX_ISO; T_RX_ISO -> AD8045 x2 -> CH1",
              "BNC adapter W1 jumper at 50R; 50R feed-through at the AD3's CH1 BNC")
    s.add_box(12.0, 14.0, 283.0, 170.0, "AD3 Analog Interface (GND_AD3): Terminated W1 Input + x2.5 Drive Stage, Back-Terminated CH1 Line Driver")
    s.place("NMR:Conn_SMA_R", "J_W1_IN", "SMA_AD3_W1_Coax", G(10), G(24), {"1": "W1_RF_P", "2": "GND_AD3"})
    s.place("NMR:R_V", "R_W1_TERM", "49.9R_1%", G(18), G(28), {"1": "W1_RF_P", "2": "GND_AD3"})
    s.place("NMR:R", "R_TXD_G", "604R_1%", G(26), G(14), {"1": "GND_AD3", "2": "TXD_INN"})
    s.place("NMR:R_RL", "R_TXD_F", "909R_1%", G(42), G(14), {"1": "TXD_OUT", "2": "TXD_INN"})
    s.place("NMR:THS3092", "U_TX_DRV", "THS3092DDA_+-5V", G(36), G(26),
            {"1": "TXD_OUT", "2": "TXD_INN", "3": "W1_RF_P", "4": "-5V_AD3",
             "5": "GND_AD3", "6": "TXD_U_INN", "7": "TXD_U_OUT", "8": "+5V_AD3", "9": "GND_AD3"})
    s.place("NMR:R_RL", "R_TXD_U", "909R_1%", G(42), G(38), {"1": "TXD_U_OUT", "2": "TXD_U_INN"})
    s.place("NMR:R", "R_TXD_S", "4.99R_1%", G(50), G(22), {"1": "TXD_OUT", "2": "TX_PRI"})
    s.place("NMR:C", "C_CHD_IN", "10nF_C0G", G(64), G(30), {"1": "CH1_RF_OUT", "2": "CHD_INP"})
    s.place("NMR:R_V", "R_CHD_B", "10k", G(70), G(38), {"1": "CHD_INP", "2": "CHD_VREF"})
    s.place("NMR:R", "R_CHD_G", "499R_1%", G(70), G(18), {"1": "CHD_GND", "2": "CHD_INN"})
    s.place("NMR:C_V", "C_CHD_G", "10nF_C0G", G(62), G(20), {"1": "CHD_GND", "2": "GND_AD3"})
    s.place("NMR:R", "R_CHD_F", "499R_1%", G(84), G(22), {"1": "CHD_INN", "2": "CHD_OUT"})
    s.place("NMR:AD8045", "U_CH1_DRV", "AD8045ARDZ_CH1_Driver", G(84), G(32),
            {"1": "NC_D1", "2": "CHD_INN", "3": "CHD_INP", "4": "GND_AD3", "5": "NC_D2", "6": "CHD_OUT", "7": "+5V_AD3",
             "8": "NC_D3", "9": "GND_AD3"})
    s.place("NMR:C", "C_CHD_OUT", "10nF_C0G", G(96), G(30), {"1": "CHD_OUT", "2": "CHD_OUT_AC"})
    s.place("NMR:R", "R_CH1_BT", "49.9R_1%", G(102), G(30), {"1": "CHD_OUT_AC", "2": "CH1_SMA"})
    s.place("NMR:Conn_SMA", "J_CH1_OUT", "SMA_AD3_CH1_Coax", G(108), G(36), {"1": "CH1_SMA", "2": "GND_AD3"})
    s.place("NMR:R_V", "R_CHD_V1", "10k", G(76), G(50), {"1": "+5V_AD3", "2": "CHD_VREF"})
    s.place("NMR:R_V", "R_CHD_V2", "10k", G(82), G(50), {"1": "CHD_VREF", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_CHD_V", "100nF", G(88), G(50), {"1": "CHD_VREF", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_TXD_DP", "100nF_TXD_V+", G(14), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_TXD_BP", "4.7uF_TXD_V+", G(22), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_TXD_DN", "100nF_TXD_V-", G(30), G(52), {"1": "-5V_AD3", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_TXD_BN", "4.7uF_TXD_V-", G(38), G(52), {"1": "-5V_AD3", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_CHD_DEC", "100nF_CHD_Dec", G(56), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s.place("NMR:C_V", "C_CHD_BLK", "1.0uF_CHD_Bulk", G(64), G(52), {"1": "+5V_AD3", "2": "GND_AD3"})
    s.labels("TX_PRI", "CH1_RF_OUT")
    return s


def build(new_project, sheet, finish) -> dict:
    P = "NMR_v2_AFE"
    d, root = new_project(P, nmr_lib=AFE_LIB)
    subs = [mcu_sheet(P, root, sheet), power_sheet(P, root, sheet), setpoint_sheet(P, root, sheet),
            thermostat_sheet(P, root, sheet), ad3_sheet(P, root, sheet), testpoint_sheet(P, root, sheet),
            grad_supply_sheet(P, root, sheet), carrier_sheet(P, root, sheet)]
    for k, c in enumerate(CH):
        subs += [stage_sheet(P, root, sheet, c, 10 + 2 * k), loop_sheet(P, root, sheet, c, 11 + 2 * k)]
    subs += [rf_tx_sheet(P, root, sheet), rf_rx_sheet(P, root, sheet), afe_power_sheet(P, root, sheet),
             ad3_analog_sheet(P, root, sheet)]
    for s in subs:                      # the layout places by sheet (afe_v2_layout.py)
        for i in s.instances:
            i["sheet"] = s.sheet_name
    pos = [(15.24 + 68.58 * (k % 4), 22.86 + 25.4 * (k // 4), 60.96, 15.24) for k in range(len(subs))]
    return finish(P, d, root, subs, "NMR v2 AFE - Controller, Gradient Drivers and RF",
                  "RP2354A controller, thermostat, AD3 lines; three voltage-mode gradient drivers on W2's carrier",
                  "RF as v1's, the receiver retuned to 16.50 MHz (docs/AFE_v2_Controller.md)", pos,
                  [(25.4, 150.0, "NMR_v2_AFE (nmr_v2): the AFE v2: controller, gradient drivers and RF (docs/AFE_v2_Controller.md)."),
                   (25.4, 156.0, "Values marked CONFIRM come from vendor reference circuits not yet checked against them.")],
                  left={1})
