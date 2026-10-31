"""The parts JLCPCB will not populate, across the three boards, with where to buy them:
kicad/hand_parts.csv.

    python tools/hand_parts.py

What JLCPCB populates is set in kicad/sourcing.json ("order"): the sides ordered for SMT assembly
(the top only: much the cheaper) and the parts consigned to JLCPCB (the EPC2152, bought separately
and shipped to them).  Every other listed part is on this list:

* through-hole parts (connectors, terminal blocks, the gradient's power inductor);
* SMD parts on a side not ordered (the bottom);
* SMD parts on an ordered side with no JLCPCB/LCSC part (kicad/lcsc_choices.json): the non-magnetic
  tank capacitors and trimmer, the probe coil, Coilcraft's transformers, the RF choke.

Where to buy each comes from kicad/sourcing.json ("parts", keyed like lcsc_choices.json by
footprint and schematic values): the part to order, its Digi-Key and Mouser numbers, links and
prices, and whether each fact was read on the distributor's page or only in a search snippet.  A
part with no entry there is listed with its LCSC part only.  Prices and stock change; check them
when ordering.
"""

from __future__ import annotations

import csv
import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbgen import fab  # noqa: E402

SOURCING = ROOT / "kicad" / "sourcing.json"
OUT = ROOT / "kicad" / "hand_parts.csv"
BOARD_NAMES = {"main": "probe main", "aux": "probe aux", "afe": "AFE"}
HEADER = ["Item", "Qty", "Order qty", "Board: refs", "Mount / side", "Why JLCPCB does not place it", "Part",
          "Manufacturer", "MPN to order", "Digi-Key PN", "Digi-Key price (USD)", "Digi-Key URL", "Mouser PN",
          "Mouser price (USD)", "Mouser URL", "LCSC", "LCSC URL", "Evidence", "Notes"]


def order_qty(p: fab.Part, qty: int) -> int:
    """Spares for the small passives, which get lost (at least 10, or qty + 5); the rest as many as fitted."""
    small = p.footprint.startswith(("R_0805", "C_0805", "L_1210", "L_1812"))
    return max(10, qty + 5) if small else qty


def collect() -> list[dict]:
    src = json.loads(SOURCING.read_text(encoding="utf-8"))
    order = src["order"]
    sides, consigned = set(order["jlcpcb_sides"]), set(order["consigned"])
    parts = fab.load_catalog()
    groups: dict[tuple, dict] = {}
    for key, name in fab.PROJECTS.items():
        for f in fab.board_footprints(ROOT / "kicad" / name / f"{name}.kicad_pcb"):
            if not f.listed:
                continue
            m = fab.match(parts, f)
            if len(m) != 1:
                raise SystemExit(f"{name} {f.ref}: {len(m)} catalog parts match; run the build first")
            p = m[0]
            if p.mpn in consigned or p.comment in consigned:
                continue
            if not f.smd:
                why, mount = "through-hole: hand solder", "THT"
            elif f.side not in sides:
                why, mount = f"{f.side.lower()} side: not ordered for assembly", f"SMD {f.side.lower()}"
            elif not p.lcsc:
                why, mount = "no JLCPCB/LCSC part: buy and hand solder, or consign", f"SMD {f.side.lower()}"
            else:
                continue
            g = groups.setdefault((fab.choice_key(p), why), {"part": p, "why": why, "mount": set(), "refs": {}})
            g["mount"].add(mount)
            g["refs"].setdefault(BOARD_NAMES[key], []).append(f.ref)
    rows = []
    for (k, why), g in groups.items():
        p, s = g["part"], src["parts"].get(k, {})
        qty = sum(len(v) for v in g["refs"].values())
        lcsc = s.get("lcsc") or p.lcsc
        rows.append({
            "_key": k, "Qty": qty, "Order qty": s.get("order_qty", order_qty(p, qty)),
            "Board: refs": "; ".join(f"{b}: {','.join(sorted(r, key=fab.natural))}" for b, r in g["refs"].items()),
            "Mount / side": "/".join(sorted(g["mount"])), "Why JLCPCB does not place it": why,
            "Part": s.get("description") or p.comment,
            "Manufacturer": s.get("manufacturer") or p.manufacturer or p.choice.get("brand", ""),
            "MPN to order": s.get("mpn") or p.mpn or p.choice.get("mpn", ""),
            "Digi-Key PN": s.get("digikey_pn", ""), "Digi-Key price (USD)": s.get("digikey_price_usd", ""),
            "Digi-Key URL": s.get("digikey_url", ""), "Mouser PN": s.get("mouser_pn", ""),
            "Mouser price (USD)": s.get("mouser_price_usd", ""), "Mouser URL": s.get("mouser_url", ""),
            "LCSC": lcsc, "LCSC URL": f"https://www.lcsc.com/product-detail/{lcsc}.html" if lcsc else "",
            "Evidence": s.get("evidence", "no sourcing entry: LCSC only" if lcsc else "no sourcing entry yet"),
            "Notes": "; ".join(x for x in (s.get("notes", ""), p.unresolved, p.note) if x),
        })
    order_ = {"through-hole: hand solder": 2, "no JLCPCB/LCSC part: buy and hand solder, or consign": 0}
    rows.sort(key=lambda r: (order_.get(r["Why JLCPCB does not place it"], 1), r["Board: refs"]))
    for i, r in enumerate(rows, 1):
        r["Item"] = i
    return rows


def _ref(r: dict, limit: int) -> str:
    """The customer reference a distributor prints on each bag: the board and its designators."""
    s = "NMR " + r["Board: refs"].replace("probe main", "main").replace("probe aux", "aux").replace(" ", "")
    s = s.replace(",", " ").replace(";", " / ")         # Digi-Key's bulk add splits its lines on commas
    return s if len(s) <= limit else s[:limit - 3] + "..."


def cart_lines(rows: list[dict]) -> dict[str, list[dict]]:
    """Each part in exactly one cart: its sourcing entry's "buy_from" (digikey, mouser or a direct
    source such as coilcraft or lcsc), else Digi-Key when it has a Digi-Key number, else Mouser.  An
    entry's "cart" list, if any, gives its lines instead (a header and its mating socket)."""
    src = json.loads(SOURCING.read_text(encoding="utf-8"))["parts"]
    carts: dict[str, list[dict]] = {"digikey": [], "mouser": [], "direct": []}
    for r in rows:
        e = src.get(r["_key"], {})
        lines = e.get("cart") or [{"digikey_pn": r["Digi-Key PN"], "mouser_pn": r["Mouser PN"], "qty": r["Order qty"],
                                   "mpn": r["MPN to order"]}]
        for ln in lines:
            where = e.get("buy_from") or ("digikey" if ln.get("digikey_pn") else "mouser" if ln.get("mouser_pn") else "direct")
            if where in ("digikey", "mouser"):
                pn = ln[f"{where}_pn"]
                carts[where].append({"pn": pn, "qty": ln["qty"], "mpn": ln.get("mpn", r["MPN to order"]),
                                     "ref": _ref(r, 48 if where == "digikey" else 30), "item": r["Item"]})
            else:
                carts["direct"].append({"source": where, "mpn": ln.get("mpn", r["MPN to order"]), "qty": ln["qty"],
                                        "ref": _ref(r, 60), "item": r["Item"], "notes": r["Notes"]})
    return carts


def _write_csv(path: pathlib.Path, header: list[str], rows: list[list]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


def write_carts(rows: list[dict]) -> dict[str, list[dict]]:
    """kicad/carts/: digikey_cart.csv and digikey_quickadd.txt (Digi-Key's cart upload and its
    paste-in "quick add" lines), mouser_cart.csv (Mouser's BOM tool upload), and direct_orders.csv
    (what neither sells: buy it from the maker or LCSC)."""
    carts = cart_lines(rows)
    d = OUT.parent / "carts"
    d.mkdir(exist_ok=True)
    _write_csv(d / "digikey_cart.csv", ["Digi-Key Part Number", "Quantity", "Customer Reference", "Manufacturer Part Number"],
               [[c["pn"], c["qty"], c["ref"], c["mpn"]] for c in carts["digikey"]])
    (d / "digikey_quickadd.txt").write_text("".join(f"{c['qty']}, {c['pn']}, {c['ref']}\r\n" for c in carts["digikey"]),
                                            encoding="utf-8")
    if carts["mouser"]:
        _write_csv(d / "mouser_cart.csv", ["Mouser Part Number", "Quantity", "Customer Part Number", "Manufacturer Part Number"],
                   [[c["pn"], c["qty"], c["ref"], c["mpn"]] for c in carts["mouser"]])
    else:                                               # everything is at Digi-Key or bought direct: no Mouser order
        (d / "mouser_cart.csv").unlink(missing_ok=True)
    _write_csv(d / "direct_orders.csv", ["Source", "Manufacturer Part Number", "Quantity", "Reference", "Notes"],
               [[c["source"], c["mpn"], c["qty"], c["ref"], c["notes"]] for c in carts["direct"]])
    return carts


def main() -> int:
    rows = collect()
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=HEADER, quoting=csv.QUOTE_ALL, lineterminator="\r\n", extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    OUT.write_text(buf.getvalue(), encoding="utf-8-sig")       # Excel reads UTF-8 with the BOM
    n = sum(r["Qty"] for r in rows)
    print(f"{len(rows)} lines, {n} parts not placed by JLCPCB -> {OUT.relative_to(ROOT)}")
    carts = write_carts(rows)
    print(f"carts: Digi-Key {len(carts['digikey'])} lines, Mouser {len(carts['mouser'])}, direct {len(carts['direct'])} "
          f"-> {(OUT.parent / 'carts').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
