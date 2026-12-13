"""v1 bring-up, AD3 and AFE supplies: open the AD3 into its safe state and read supplies and DIO lines."""
import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from nmr_ad3 import AD3  # noqa: E402

with AD3() as ad3:
    i = ad3.info
    print(f"device: {i.name} SN {i.serial}, WaveForms {i.dwf_version}, config {i.config}")
    print(f"V+ rise: {ad3.vplus_rise_s:.2f} s")
    for k in range(3):
        st = ad3.status()
        print(f"V+ {st.vplus_v:.3f} V {st.vplus_a * 1e3:.1f} mA | V- {st.vminus_v:.3f} V {st.vminus_a * 1e3:.1f} mA | "
              f"USB {st.usb_v:.2f} V {st.usb_a * 1e3:.0f} mA")
        time.sleep(0.3)
    print("DIO:", st.dio_levels)
print("closed:", getattr(ad3, "close_errors", []) or "no errors")
