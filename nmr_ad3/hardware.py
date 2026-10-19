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
  1).  The DIO lines are driven only after it is up, so no line back-powers an unpowered input.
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

# AnalogOut channels
W1 = 0                  # RF drive -> T_TX_ISO -> THS3092 bridge
W2 = 1                  # gradient current set-point, 0.90 A per volt (capped at 4.49 A)
ANALOG_OUT_SAFE_V = 0.0

# AnalogIO: the AD3's positive user supply (Digilent's AD3 power example: channel 0, node 0
# enable, node 1 voltage), and its system monitor (channel 2: node 2 USB voltage, node 3 USB
# current).  The AD3 reports no current for V+ itself; the USB current is the closest proxy.
AIO_VPLUS = 0
AIO_NODE_ENABLE = 0
AIO_NODE_VOLTAGE = 1
AIO_SYSMON = 2
AIO_NODE_USB_VOLTAGE = 2
AIO_NODE_USB_CURRENT = 3
V_PLUS = 5.0
V_PLUS_TOLERANCE = 0.25          # readback must be within this of V_PLUS
V_PLUS_SETTLE_S = 0.10           # wait after enabling V+ before driving any DIO
