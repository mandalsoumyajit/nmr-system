# Design write-ups, and the documents to fetch yourself

**To build v1, start with [Build_v1.md](Build_v1.md).**  The other write-ups explain why the system is the way it is.

The `.md` files here are this project's own.  The write-ups and scripts also refer to manufacturers'
documents and models, which are copyrighted and not included.  Download them from the manufacturer and
save them under these names; git ignores them.

| Save as | What | From |
|---|---|---|
| `docs/Analog Discovery 3 Reference Manual - Digilent Reference.pdf` | Analog Discovery 3 reference manual | [Digilent](https://digilent.com/reference/test-and-measurement/analog-discovery-3/reference-manual) |
| `docs/discovery_bnc_sch.pdf` | BNC adapter schematic | [Digilent](https://digilent.com/reference/test-and-measurement/bnc-adapter-board/start) |
| `docs/EPC2152_datasheet.pdf` | EPC2152 half-bridge | EPC |
| `docs/EPC2152_LTSPICE/EPC2152_Behavioral_Model_LTSPICE/` | EPC2152 LTspice behavioral model, unzipped (**needed by the gradient-driver simulations**) | EPC |
| `ltspice_sim/ad8045.cir` | AD8045 SPICE model | Analog Devices |
| `docs/ADGS5412.pdf`, `docs/ad8410a.pdf`, `docs/62689f.pdf` | ADGS5412 switch, AD8410A current sense amplifier, LTC6268/LTC6269 amplifiers | Analog Devices |
| `docs/ths3092.pdf`, `docs/ts5a3166.pdf` | THS3092 driver, TS5A3166 switch | Texas Instruments |
| `docs/GALI-74+.pdf`, `docs/ADC-10-1R+.pdf` | GALI-74+ amplifier, ADC-10-1R+ coupler | Mini-Circuits |
| `docs/1515sq.pdf` | 1515SQ / 2222SQ / 2929SQ air-core inductors | Coilcraft |
| `docs/kmp_1400.pdf` | 1400 series inductors | Murata |
| `docs/srr1210.pdf` | SRR1210 series inductors | Bourns |
| `docs/ao3400a.pdf`, `docs/ao3407a.pdf`, `docs/ao4407a.pdf` | MOSFETs | Alpha & Omega Semiconductor |
| `docs/MAGSYS/` | HGM09s gaussmeter: manual, probe drawings and USB driver (for the [magnet jig](Br_Jig_User_Guide.md)) | MAGSYS |

The LTspice simulations use the ADGS5412, AD8045, LTC6269 and LT3042 models from LTspice's own library.
