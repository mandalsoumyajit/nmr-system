"""NMR_v2_AFE: the AFE v2's schematic, begun with its controller block (docs/AFE_v2_Controller.md).

    called by generate_kicad_v2.py:  "%ProgramFiles%\\KiCad\\10.0\\bin\\python.exe" generate_kicad_v2.py afe

Five sheets so far: the RP2354A and its support, the controller's supplies, the gradient set-points
and gates, the thermostat, and the AD3 header's controller lines.  The RF transmitter and receiver,
the T/R lines and the three gradient drivers follow (v1's, the drivers made bipolar); until they are
drawn, the AD3 header's other pins and J_GRAD_OUT's gradient pins are no-connects, and every
controller-to-driver line ends on a test point (which stays: they are the bring-up probes).

Pin numbers are READ from KiCad's own library symbols (KI_SYM, each citing its datasheet), not
typed in: a part here lists its pins by number, and the names come from the library.  The RP2354A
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
          "7": "GZ_EN_MCU", "8": "GZ_CLAMP_MCU", "9": "GZ_DIR", "10": "GX_EN_MCU", "12": "GX_CLAMP_MCU",
          "13": "GX_DIR", "14": "GY_EN_MCU", "15": "GY_CLAMP_MCU", "16": "GY_DIR",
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
    s.labels("V12_RAW", "V12_MON", "DAC5_ADJ")  # (V12_FUSED and QREV_G are short wires)
    return s


CH = ("Z", "X", "Y")


def setpoint_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_setpoints.kicad_sch", "3_Gradient_Setpoints_And_Gates", "Sheet 4: Controller - gradient set-points and gates", 4,
              "DAC80504 OUT0-2: Gz, Gx, Gy set-points, 0-5 V into v1's divider (4.49 A cap)",
              "EN, CLAMP pass only when SCAN_ACTIVE (AD3) and WDOG_OK (watchdog) are high")
    s.add_box(12.0, 14.0, 283.0, 192.0, "Set-point DAC | hardware enable gating | watchdog | current monitor inputs")
    # GAIN to VIO = x2, RSTSEL low = power-on at zero scale, REFDIV low = 2.5 V undivided, LDAC low with the
    # SYNC register's reset (asynchronous) = each channel updates on its own CS rising edge (SBAS871C);
    # VDD from +5V3_DAC so the 5.0 V full scale has headroom (sheet 3)
    s.place("NMR_v2:DAC80504", "U_DAC", "DAC80504RTE", G(26), G(24),
            {"14": "DAC_SDI", "13": "DAC_SCLK", "12": "DAC_CS", "11": GND, "9": GND, "8": "+3V3_CTL", "10": GND,
             "16": "+3V3_CTL", "2": "GZ_SET_DAC", "3": "GX_SET_DAC", "4": "GY_SET_DAC", "5": "DAC_SPARE",
             "1": "DAC_REF", "7": "+5V3_DAC", "6": GND, "17": GND})
    caps(s, [("C_DREF", "150nF", "DAC_REF"), ("C_DVDD", "100nF", "+5V3_DAC"),
             ("C_DVIO", "100nF", "+3V3_CTL")], 8, 46)
    for k, c in enumerate(CH):
        s.place("NMR:R", f"R_S{c}", "100R", G(46), G(14 + 5 * k), {"1": f"G{c}_SET_DAC", "2": f"G{c}_SET"})
    # gating: SAFE = SCAN_ACTIVE . WDOG_OK; each EN and CLAMP AND SAFE; the heater's PWM AND its window cut-off
    s.place("NMR:74LVC08AD", "U_AND1", "74LVC08AD", G(66), G(22),
            {"1": "SCAN_ACTIVE", "2": "WDOG_OK", "3": "GRAD_SAFE", "4": "GZ_EN_MCU", "5": "GRAD_SAFE", "6": "GZ_EN",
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
    s.labels(*sorted({"DAC_SDI", "DAC_SCLK", "DAC_CS", "DAC_REF", "DAC_SPARE", "SCAN_ACTIVE", "WDOG_OK", "WDOG_KICK",
                      "GRAD_SAFE", "HTR_PWM", "HTR_OK", "HTR_GATE", "WDT_C", "WDT_RC"}
                     | {f"G{c}_{f}" for c in CH for f in ("SET_DAC", "SET", "EN_MCU", "EN", "CLAMP_MCU", "CLAMP",
                                                          "IMON", "IMON_ADC")}))
    return s


TEST_POINTS = [f"G{c}_{f}" for f in ("SET", "EN", "CLAMP", "DIR", "IMON") for c in CH] + ["DAC_SPARE", "GRAD_SAFE"]


def testpoint_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_testpoints.kicad_sch", "6_Controller_Test_Points", "Sheet 7: Controller - bring-up test points", 7,
              "Each controller-to-driver line on a pad: set-points, EN, CLAMP, DIR, monitors",
              "The drivers' sheets join these nets; the pads stay for bring-up")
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
    # J_GRAD_OUT mates the probe's J_GRAD (straight-through cable): 4/9 heater, 5/10 the holder's NTC;
    # the gradient pairs 1/6, 2/7, 3/8 join the drivers when they are drawn (no-connects until then)
    s.place("NMR_v2:Conn_10Pin_R", "J_GRAD_OUT", "MicroFit_2x5_Grad_Heater_NTC", G(96), G(24),
            {"4": "HTR_P_IN", "9": "HTR_N_IN", "5": "NTC_HOLDER", "10": GND})
    s.labels("ADS_MOSI", "ADS_MISO", "ADS_DRDY", "ADS_SCLK", "ADS_CS", "NTC_HOLDER", "NTC_ROOM", "VT_HOT", "VT_OPEN",
             "HTR_OK", "HTR_P_IN", "HTR_N_IN", "HTR_G", "HTR_GATE", "FAN_SENSE", "FAN_CTRL", "FAN_G", "FAN_PWM", "FAN_TACH")
    return s


def ad3_sheet(P, root, sheet):
    s = sheet(P, root, "ctl_ad3.kicad_sch", "5_AD3_Controller_Lines", "Sheet 6: AD3 header - controller lines", 6,
              "DIO8 -> GRAD_TRIG, DIO9 -> SCAN_ACTIVE, FAULT -> DIO11 (Ioff buffer)",
              "The RF, T/R and -5 V pins join with the RF sheets (no-connects until then)")
    s.add_box(12.0, 14.0, 283.0, 192.0, "AD3 2x15 header: the controller's lines | pull-downs: a closed AD3 reads as no scan")
    # DIO8 = header 16, DIO9 = 14, DIO11 = 10 (v1's map, discovery_bnc_sch.pdf); V+ 23, GND 19 20 25 26
    s.place("NMR:Conn_AD3_2x15", "J_AD3_PLUG", "AD3_2x15_Direct_Plug", G(28), G(36),
            {"19": GND, "20": GND, "25": GND, "26": GND, "23": "+5V_AD3", "16": "AD3_DIO8", "14": "AD3_DIO9",
             "10": "AD3_DIO11"})
    s.place("NMR:R", "R_TRIG", "100R", G(62), G(22), {"1": "AD3_DIO8", "2": "GRAD_TRIG"})
    s.place("NMR:R_V", "R_TRIGP", "10k", G(72), G(30), {"1": "GRAD_TRIG", "2": GND})
    s.place("NMR:R", "R_SCAN", "100R", G(62), G(40), {"1": "AD3_DIO9", "2": "SCAN_ACTIVE"})
    s.place("NMR:R_V", "R_SCANP", "10k", G(72), G(48), {"1": "SCAN_ACTIVE", "2": GND})
    s.place("NMR_v2:74LVC1G125", "U_FLT", "74LVC1G125DBV", G(64), G(60),
            {"1": GND, "2": "FAULT", "3": GND, "4": "AD3_DIO11", "5": "+3V3_AD3"})
    s.place("NMR:MCP1700_3V3", "U_3V3AD", "MCP1700-3302E", G(90), G(22), {"3": "+5V_AD3", "1": GND, "2": "+3V3_AD3"})
    caps(s, [("C_ADI", "1uF", "+5V_AD3"), ("C_ADO", "1uF", "+3V3_AD3"), ("C_FLT", "100nF", "+3V3_AD3")], 86, 36)
    s.labels("AD3_DIO8", "AD3_DIO9", "AD3_DIO11", "GRAD_TRIG", "SCAN_ACTIVE", "FAULT")
    return s


def build(new_project, sheet, finish) -> dict:
    P = "NMR_v2_AFE"
    d, root = new_project(P, nmr_lib=AFE_LIB)
    subs = [mcu_sheet(P, root, sheet), power_sheet(P, root, sheet), setpoint_sheet(P, root, sheet),
            thermostat_sheet(P, root, sheet), ad3_sheet(P, root, sheet), testpoint_sheet(P, root, sheet)]
    return finish(P, d, root, subs, "NMR v2 AFE - Controller Block (in progress)",
                  "RP2354A controller: three gradient set-points and gates, thermostat, AD3 lines",
                  "RF, T/R and the three gradient drivers to follow (docs/AFE_v2_Controller.md)",
                  [(25.4, 30.48, 91.44, 22.86), (162.56, 30.48, 91.44, 22.86), (25.4, 71.12, 91.44, 22.86),
                   (162.56, 71.12, 91.44, 22.86), (25.4, 111.76, 91.44, 22.86), (162.56, 111.76, 91.44, 22.86)],
                  [(25.4, 150.0, "NMR_v2_AFE (nmr_v2): the AFE v2, begun with its controller (docs/AFE_v2_Controller.md)."),
                   (25.4, 156.0, "Values marked CONFIRM come from vendor reference circuits not yet checked against them.")],
                  left={1})
