"""What the rev-3 AFE expects on each AD3 pin, as one table.

Source: the AFE schematic as generated (``generate_kicad_projects.py``, sheet 6, ``J_AD3_PLUG``) and
``docs/Software_Interface_Scope.md`` section 1.  The header pin is the AD3's 2x15 connector pin
the AFE plugs into.

The safe level of each line is the one that is harmless whatever the rest of the system does:

* ``AD3_SPI_CS`` high: the ADGS5412's chip select is active low, so no frame is clocked in.
  (The switch itself powers up with every switch open, datasheet Table 11; the safe state does
  not write it.  Driving it to a known state is the T/R driver's job, WP2.)
* ``AD3_SPI_SCLK``, ``AD3_SPI_SDI`` low.
* ``AD3_GRAD_EN``, ``AD3_IDLE_CLAMP`` low: all four gradient FETs off (RF doc section 11.6); the
  AFE also pulls both down with 10 k, so the undriven state is the same.
* ``AD3_TR_GATE`` high: the receiver's shunt clamp (TS5A3166) on.  The ISO7740's outputs default
  high, so an undriven AD3 also leaves it clamped.
* W1 (RF drive) and W2 (gradient set-point) idle at 0 V.
* V+ at 5.0 V: it powers the AD3 side of the AFE (logic, comparator, sense amplifier, ISO7740 side
  1, the CH1 line driver).  V- at -5.0 V: the W1 input stage's negative rail (U_TX_DRV, a THS3092
  half on +-5 V; RF doc section 12.7 item 12).  The DIO lines are driven only after both are up,
  so no line back-powers an unpowered input.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DioLine:
    name: str           # the AFE net
    dio: int            # AD3 DIO index
    header_pin: int     # AD3 2x15 connector pin
    safe_level: int     # 0 or 1
    function: str


DIO_LINES: tuple[DioLine, ...] = (
    DioLine("AD3_SPI_CS", 0, 15, 1, "ADGS5412 chip select (active low) via ISO7740 A"),
    DioLine("AD3_SPI_SCLK", 1, 13, 0, "ADGS5412 SPI clock via ISO7740 B"),
    DioLine("AD3_SPI_SDI", 2, 11, 0, "ADGS5412 SPI data in via ISO7740 C"),
    DioLine("AD3_GRAD_EN", 8, 16, 0, "gradient pulse gate (E)"),
    DioLine("AD3_IDLE_CLAMP", 9, 14, 0, "gradient idle clamp / bootstrap precharge (C)"),
    DioLine("AD3_TR_GATE", 10, 12, 1, "RX shunt clamp via ISO7740 D: high = clamped (TX)"),
)

DIO_BY_NAME = {line.name: line for line in DIO_LINES}
DIO_MASK = sum(1 << line.dio for line in DIO_LINES)
DIO_SAFE_VALUE = sum(line.safe_level << line.dio for line in DIO_LINES)

# The BNC adapter that switches W1 off (ad3_adapter_board.py) passes W1 while TR_GATE or this line is
# high.  It is a DIO line neither AFE connects, so it does nothing with any other adapter; idle low,
# which its pull-down also gives.  DigitalIO never drives it: DigitalOut does, during a run.
W1_HOLD_DIO = 12

# AnalogOut channels
W1 = 0                  # RF drive -> T_TX_ISO -> THS3092 bridge
W2 = 1                  # gradient current set-point, 0.90 A per volt (capped at 4.49 A)
ANALOG_OUT_SAFE_V = 0.0

# AnalogIO, as the bench AD3 lists it (WaveForms 3.25.1): channel 0 "Positive Supply" (V+) with
# nodes 0 Enable, 1 Voltage [V], 2 Current [A]; channel 1 "Negative Supply" (V-), the same;
# channel 2 "System Monitor" with nodes 0 Temp, 1 Die, 2 VUSB, 3 IUSB, 4 VAUX, 5 IAUX, 6 VCC1,
# 7 VCC2; channel 3 "Power Supply" (V+-), node 0 Limit [W].
AIO_VPLUS = 0
AIO_VMINUS = 1
AIO_NODE_ENABLE = 0
AIO_NODE_VOLTAGE = 1
AIO_NODE_CURRENT = 2
AIO_SYSMON = 2
AIO_NODE_USB_VOLTAGE = 2
AIO_NODE_USB_CURRENT = 3
V_PLUS = 5.0
V_MINUS = -5.0
V_PLUS_TOLERANCE = 0.25          # readback must be within this of V_PLUS (and of V_MINUS)
# V+ ramps after it is enabled: on the bench AD3 (nothing on the header) it read 0.68 V at 0.1 s
# and 4.995 V at 0.2 s.  The readbacks are polled until both are in tolerance, or V_PLUS_TIMEOUT_S.
V_PLUS_POLL_S = 0.02
V_PLUS_TIMEOUT_S = 1.0

# The gradient driver (RF doc section 11.6, Software scope F2): W2 sets the bang-bang controller's
# current, 0.90 A per volt, capped at 4.49 A by its divider; it conducts one way only.  GRAD_EN
# high ramps the current at the full battery voltage over the 100 uH ballast (L_EXT, Murata
# 1410460C) and holds it within the 18 mA hysteresis band; GRAD_EN low discharges it through the
# FETs' third quadrant at about -15.3 V, and it is back to 0.3 mA 350 us later.  IDLE_CLAMP must
# be high for about 0.5 ms before a pulse (it precharges the bootstrap), low through the pulse and
# its discharge, then high again.  The coil gives 89.42 mT/m/A at the 5.2 mm paddle (RF doc 12.2).
GRAD_A_PER_V = 0.90
GRAD_MAX_A = 4.49
GRAD_T_PER_M_PER_A = 89.42e-3
GRAD_PRECHARGE_S = 0.5e-3
GRAD_DISCHARGE_S = 350e-6
GRAD_SUPPLY_V = 12.0
GRAD_DISCHARGE_V = 15.3
GRAD_INDUCTANCE_H = 100e-6
GAMMA_1H = 2.6752218744e8           # rad / s / T
