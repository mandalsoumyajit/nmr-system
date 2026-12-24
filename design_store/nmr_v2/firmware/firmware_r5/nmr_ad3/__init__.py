"""Python interface to the rev-3 educational NMR system on a Digilent Analog Discovery 3.

Plan of work: docs/Software_Interface_Scope.md.  Built so far: the device layer with its safe
state (WP1), a simulated WaveForms runtime for running everything without hardware (WP9), the
streamed record of a scan (WP4, ``record``), and a complete CPMG experiment (``cpmg``: the T/R
frames of ``tr_switch``, the sequence compiler and validator, the processing and ``fit``).
The 4.3 MHz loopback code that predates the rev-3 hardware is ``nmr_ad3.legacy``.
"""

from .device import AD3, BufferConfig, DeviceError, DeviceInfo, SafeStateError, Status, choose_config, list_configs
from .dwf_api import DwfError
from .hardware import DIO_LINES

__all__ = [
    "AD3", "BufferConfig", "DIO_LINES", "DeviceError", "DeviceInfo", "DwfError", "SafeStateError", "Status",
    "choose_config", "list_configs",
]
__version__ = "0.1.0"
