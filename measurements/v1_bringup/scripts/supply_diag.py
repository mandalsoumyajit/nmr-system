"""v1 bring-up, diagnosing V+/V- that will not come up: list the AnalogIO channels and nodes (with
their ranges), then bring V+ and V- up one at a time in small steps, reading voltage and current,
and stop at the first step that sags.  DIO lines stay undriven (inputs) throughout; supplies off at
the end.  On 2026-11-29 this showed the supplies never starting (0.22 V, 0 mA at every limit): the
AD3 was short of USB power, cured by plugging it straight into the PC."""
import sys
import time
from ctypes import byref, c_double, c_int, create_string_buffer

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import dwf_api as api  # noqa: E402

LIMIT_A, LIMIT_W = 0.2, 2.0      # per-rail current node and the V+- power limit

dwf = api.load_dwf()
h = c_int()
api.check(dwf, dwf.FDwfParamSet(c_int(api.DWF_PARAM_ON_CLOSE), c_int(api.ON_CLOSE_SHUTDOWN)), "OnClose")
_n = c_int()
api.check(dwf, dwf.FDwfEnum(c_int(api.ENUMFILTER_ALL), byref(_n)), "enum")
print("devices:", _n.value)
api.check(dwf, dwf.FDwfDeviceOpen(c_int(0), byref(h)), "open")
dwf.FDwfDeviceAutoConfigureSet(h, c_int(0))


def node_set(ch, node, v):
    api.check(dwf, dwf.FDwfAnalogIOChannelNodeSet(h, c_int(ch), c_int(node), c_double(v)), f"set {ch}.{node}")


def node_get(ch, node):
    v = c_double()
    dwf.FDwfAnalogIOChannelNodeStatus(h, c_int(ch), c_int(node), byref(v))
    return v.value


try:
    nch = c_int()
    dwf.FDwfAnalogIOChannelCount(h, byref(nch))
    for ch in range(nch.value):
        name, label = create_string_buffer(32), create_string_buffer(16)
        dwf.FDwfAnalogIOChannelName(h, c_int(ch), name, label)
        nn = c_int()
        dwf.FDwfAnalogIOChannelInfo(h, c_int(ch), byref(nn))
        nodes = []
        for nd in range(nn.value):
            nname, unit = create_string_buffer(32), create_string_buffer(16)
            dwf.FDwfAnalogIOChannelNodeName(h, c_int(ch), c_int(nd), nname, unit)
            lo, hi, steps = c_double(), c_double(), c_int()
            dwf.FDwfAnalogIOChannelNodeSetInfo(h, c_int(ch), c_int(nd), byref(lo), byref(hi), byref(steps))
            cur = c_double()
            dwf.FDwfAnalogIOChannelNodeGet(h, c_int(ch), c_int(nd), byref(cur))
            nodes.append(f"{nd}:{nname.value.decode()}[{unit.value.decode()}] set {lo.value:g}..{hi.value:g} now {cur.value:g}")
        print(f"ch{ch} {name.value.decode()} ({label.value.decode()}): " + "; ".join(nodes))

    node_set(3, 0, LIMIT_W)
    print(f"power limit set to {LIMIT_W} W, current limits to {LIMIT_A} A")

    def ramp(ch, label, steps):
        print(f"--- {label} alone")
        node_set(ch, 2, LIMIT_A)
        node_set(ch, 1, steps[0])
        node_set(ch, 0, 1.0)
        dwf.FDwfAnalogIOEnableSet(h, c_int(1))
        dwf.FDwfAnalogIOConfigure(h)
        for v in steps:
            node_set(ch, 1, v)
            dwf.FDwfAnalogIOConfigure(h)
            time.sleep(0.4)
            dwf.FDwfAnalogIOStatus(h)
            vr, ir = node_get(ch, 1), node_get(ch, 2)
            print(f"  set {v:+.2f} V: reads {vr:+.3f} V, {ir * 1e3:+.1f} mA")
            if abs(vr) < 0.8 * abs(v):
                print("  sagging: stop")
                break
        node_set(ch, 0, 0.0)
        dwf.FDwfAnalogIOEnableSet(h, c_int(0))
        dwf.FDwfAnalogIOConfigure(h)
        time.sleep(0.3)

    ramp(0, "V+", [0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0])
    ramp(1, "V-", [-0.5, -1.0, -1.5, -2.0, -3.0, -4.0, -5.0])
    dwf.FDwfAnalogIOStatus(h)
    print(f"USB {node_get(2, 2):.2f} V {node_get(2, 3) * 1e3:.0f} mA; AUX {node_get(2, 4):.2f} V; "
          f"VCC1 {node_get(2, 6):.3f} V VCC2 {node_get(2, 7):.3f} V")
finally:
    dwf.FDwfAnalogIOEnableSet(h, c_int(0))
    dwf.FDwfAnalogIOConfigure(h)
    dwf.FDwfDeviceClose(h)
    print("supplies off, closed")
