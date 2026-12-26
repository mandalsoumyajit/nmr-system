"""The v1.5 main probe board's assembly files, without the SMD parts that are soldered by hand.

    py -3 assembly_v15.py          (needs kicad-cli; the board is read, not changed)

pcbgen/fab.py puts every SMD part in JLCPCB's BOM and CPL.  Six of this board's have no JLCPCB part number: JLCPCB
would match them by their description, and could fit magnetic parts beside the coil.  So they are taken out of both
files here, after fab.py has written them, and named in the README and in BOM-full with the part to buy, from
kicad/hand_parts.csv (v1's list: the RF circuit is the same).  generate_kicad_v15.py does the same on a full build.
"""

from __future__ import annotations

import csv
import io
import json
import pathlib

from pcbgen import fab

ROOT = pathlib.Path(__file__).resolve().parent
NAME = "NMR_v15_Probe_Main"
TITLE = "NMR probe v1.5, main board"
HAND = ("C1", "C2A", "C2B", "C_TRIM", "L1", "T_RX")


def to_buy() -> dict[str, dict]:
    """Each hand-fitted part's row of hand_parts.csv."""
    found = {}
    with (ROOT / "kicad" / "hand_parts.csv").open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            for board in row["Board: refs"].split(";"):
                name, _, refs = board.partition(":")
                if name.strip() == "probe main":
                    found.update({r.strip(): row for r in refs.split(",") if r.strip() in HAND})
    if set(found) != set(HAND):
        raise SystemExit(f"hand_parts.csv has no row for {sorted(set(HAND) - set(found))}")
    return found


def _rows(path: pathlib.Path) -> list[list[str]]:
    return list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8"))))


def _swap(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"the README holds {old!r} {text.count(old)} times, not once")
    return text.replace(old, new)


def leave_out(out: pathlib.Path, rec: dict) -> dict:
    """Take HAND out of the files fab.export_assembly has just written to ``out``; returns the new record."""
    if set(rec["smt_without_lcsc_part"]) != set(HAND):
        raise SystemExit(f"parts without a JLCPCB number are {rec['smt_without_lcsc_part']}, not {list(HAND)}")
    buy = to_buy()

    for s in rec["jlc_sets"].values():
        bom, cpl = _rows(out / s["bom"]), _rows(out / s["cpl"])
        kept = []
        for comment, refs, *rest in bom[1:]:
            left = [r for r in refs.split(",") if r not in HAND]
            if left:
                kept.append([comment, ",".join(left), *rest])
        placed = [r for r in cpl[1:] if r[0] not in HAND]
        if sorted(r for k in kept for r in k[1].split(",")) != sorted(r[0] for r in placed) or not all(k[3] for k in kept):
            raise SystemExit(f"{s['bom']} and {s['cpl']} do not hold the same parts, each with a number")
        fab._write(out / s["bom"], fab._csv([bom[0], *kept]))
        fab._write(out / s["cpl"], fab._csv([cpl[0], *placed]))
        s.update(bom_rows=len(kept), parts=len(placed), without_lcsc=[])

    full = _rows(out / f"{NAME}_BOM-full.csv")
    col = {h: i for i, h in enumerate(full[0])}
    for row in full[1:]:
        refs = row[col["Designators"]].split(",")
        if set(refs) & set(HAND):
            part = buy[refs[0]]
            row[col["Manufacturer"]], row[col["MPN"]] = part["Manufacturer"], part["MPN to order"]
            row[col["Assembly"]], row[col["Note"]] = "hand solder", "see kicad/hand_parts.csv"
            row[col["Assumed"]] = row[col["Open item"]] = ""
    fab._write(out / f"{NAME}_BOM-full.csv", fab._csv(full))

    audit = json.loads((out / "placement-audit.json").read_text(encoding="utf-8"))
    at = {f["ref"]: f for f in audit}
    smt = [fab.Footprint(**{k: at[r[0]][k] for k in fab.Footprint.__dataclass_fields__})
           for s in ("top", "bottom") for r in _rows(out / rec["jlc_sets"][s]["cpl"])[1:]]
    top = sum(f.side == "Top" for f in smt)
    rec["counts"].update(smt_top=top, smt_bottom=len(smt) - top, smt_total=len(smt),
                         bom_groups=rec["jlc_sets"]["both"]["bom_rows"], hand_solder_smd=len(HAND))
    rec["smt_without_lcsc_part"] = []
    for key in ("open_items", "assumed_ratings", "notes"):          # settled by the parts chosen in hand_parts.csv
        rec[key] = [o for o in rec[key] if not set(o["refs"].split(",")) & set(HAND)]
    rec["hand_solder_smd"] = [{"ref": r, "value": at[r]["value"], "footprint": at[r]["name"], "side": at[r]["side"],
                               "manufacturer": buy[r]["Manufacturer"], "mpn": buy[r]["MPN to order"]} for r in HAND]
    fab._write(out / "assembly-validation.json", json.dumps(rec, indent=1, ensure_ascii=False) + "\n")

    text = fab.readme(rec, smt)
    text = _swap(text, "Hand solder (", "\r\n".join(
        [f"Hand solder, SMD ({len(HAND)} parts, all on the top; left out of the BOM and CPL on purpose):"]
        + [f"  {h['ref']}: {h['manufacturer']} {h['mpn']}" for h in rec["hand_solder_smd"]]
        + ["  kicad/hand_parts.csv says where to buy them, and what to watch.", "", "Hand solder ("]))
    text = _swap(text, "Generated by pcbgen/fab.py", "Generated by assembly_v15.py and pcbgen/fab.py")
    fab._write(out / "ASSEMBLY-README.txt", text)
    for s in rec["jlc_sets"].values():
        fab._zip(out / s["zip"], [out / s["bom"], out / s["cpl"], out / "ASSEMBLY-README.txt"])
    return rec


def main() -> int:
    d = ROOT / "kicad" / NAME
    fab.TITLES[NAME] = TITLE
    checks = json.loads((d / f"{NAME}.checks.json").read_text(encoding="utf-8"))
    rec = fab.export_assembly(d, NAME, checks)
    if rec["problems"]:
        print("\n".join(rec["problems"]))
        return 1
    c = leave_out(d / "assembly", rec)["counts"]
    print(f"{NAME}: {c['smt_total']} parts for JLCPCB ({c['smt_top']} top, {c['smt_bottom']} bottom), "
          f"{c['hand_solder_smd']} SMD and {c['hand_solder']} through-hole by hand")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
