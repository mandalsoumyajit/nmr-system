"""Choose a JLCPCB/LCSC part for every SMD part in kicad/parts_catalog.json, by searching JLCPCB's
parts library, and write the choices to kicad/lcsc_choices.json with a review list,
kicad/lcsc_choices.md.  pcbgen/fab.py then puts each chosen LCSC number in the JLCPCB BOM's
"JLCPCB Part #" column, which is what JLCPCB matches on: without it, it matches the Comment and
Footprint text, and its search finds nothing for a comment with an ohm sign in it.

    python tools/jlc_parts.py            # look up every SMD part without a choice yet
    python tools/jlc_parts.py --refresh  # look them all up again (stock and prices change)

How a part is chosen:

* resistors and capacitors from the catalog's comment: the exact value in JLCPCB's description,
  the same package, a tolerance at least as tight, a voltage (capacitors) and power (resistors) at
  least as high, the same dielectric (C0G = NP0);
* everything else by its manufacturer part number: the core of the number in the result's part
  number (packaging suffixes may differ: MCP1700T-3302E/TT for MCP1700-3302E/TT), from the
  catalog's manufacturer when it names one, never JLCPCB's own placeholder entries, and in a
  package of the footprint's family (``PACKAGES``);
* then JLCPCB's basic library first (no extended-part fee), then a "preferred" part, then stock,
  then an established brand, then price.

Not chosen automatically, only listed with candidates: anything the catalog marks non-magnetic
(the probe's tank sits in the magnet: nickel-barrier terminations are magnetic) and anything it
marks unresolved for a reason a search cannot settle (the RF choke's ratings).  A choice someone has
made by hand ("status": "confirmed") is never replaced.  Every choice is the tool's, from the
library as it was that day: read kicad/lcsc_choices.md before ordering.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbgen import fab  # noqa: E402

API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
OUT = ROOT / "kicad" / "lcsc_choices.json"
REVIEW = ROOT / "kicad" / "lcsc_choices.md"
OHM = "\u03a9"
MULT = {"m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6}
BRAND_ALIASES = {"Analog Devices": ("analog devices", "adi", "linear tech"), "Texas Instruments": ("texas instruments",),
                 "Wurth Elektronik": ("wurth", "w\u00fcrth"), "Mini-Circuits": ("mini-circuits", "mini circuits"),
                 "Alpha & Omega Semiconductor": ("alpha", "aos"), "Microchip": ("microchip",), "Nexperia": ("nexperia",),
                 "Littelfuse": ("littelfuse",), "Coilcraft": ("coilcraft",), "EPC": ("epc", "efficient power")}
KNOWN_BRANDS = ("yageo", "samsung", "murata", "tdk", "kemet", "uni-royal", "walsin", "fojan", "vishay", "panasonic",
                "rohm", "kyocera", "avx", "taiyo", "resi", "viking", "ta-i")
MIN_STOCK = 100
# a KiCad footprint against the package names JLCPCB lists for it (upper case, no spaces); a part
# whose package is not in its footprint's family is refused (TLV3501AID is SOIC-8: the search also
# offers TLV3501AIDBVR, SOT-23-6)
PACKAGES = (
    ("SOIC-8-1EP", ("SOIC-8-EP", "SOP-8-EP", "ESOIC-8", "HSOP-8", "SO-8-EP")),
    ("TI_SO-POWERPAD-8", ("SOP-8-EP", "SOIC-8-EP", "HSOP-8", "SO-8-EP", "SOPOWERPAD-8")),
    ("SOIC-8_", ("SOIC-8", "SOP-8", "SOIC-8-150MIL", "SOP-8-150MIL")),
    ("SOIC-14", ("SOIC-14", "SOP-14", "SOIC-14-150MIL")),
    ("SOIC-16W", ("SOIC-16-300MIL", "SOIC-16W", "SOP-16-300MIL", "SOIC-16-WB", "SOIC-16-7.5MM")),
    ("SOT-23-6", ("SOT-23-6", "SOT-26", "SC-74", "SOT-457")),
    ("SOT-23-5", ("SOT-23-5", "SOT-25", "SC-74A", "SOT-753")),
    ("SOT-23", ("SOT-23", "SOT-23-3", "TO-236")),
    ("SOT-89-3", ("SOT-89", "SOT-89-3")),
    ("SSOP-8_2.95X2.8MM", ("MSOP-8", "SSOP-8", "SM8")),        # TI's DCT, which JLCPCB lists as MSOP-8
    ("LFCSP-24-1EP_4X4MM", ("LFCSP-24(4X4)", "LFCSP-24-EP(4X4)", "QFN-24(4X4)", "QFN-24-EP(4X4)")),
    ("DFN-10-1EP_3X3MM", ("TDFN-10-EP(3X3)", "DFN-10-EP(3X3)", "DFN-10(3X3)", "TDFN-10(3X3)")),
    ("D_SOD-323", ("SOD-323", "SOD-323F")),
    ("LED_0805", ("0805", "LED0805")),
)


def search(keyword: str, pages: int = 2, size: int = 50) -> list[dict]:
    out = []
    for page in range(1, pages + 1):
        body = json.dumps({"keyword": keyword, "currentPage": page, "pageSize": size}).encode()
        req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode("utf-8"))
        lst = ((d.get("data") or {}).get("componentPageInfo") or {}).get("list") or []
        out += lst
        if len(lst) < size:
            break
        time.sleep(0.3)
    return out


def _tol(desc: str) -> float | None:
    m = re.search(r"\u00b1\s*([\d.]+)\s*%", desc)
    return float(m.group(1)) if m else None


def _power_w(desc: str) -> float | None:
    m = re.search(r"(?<![\w.])([\d.]+)\s*(m?)W(?![a-zA-Z])", desc)
    return float(m.group(1)) * (1e-3 if m.group(2) else 1.0) if m else None


def _volts(desc: str) -> float | None:
    m = re.search(r"(?<![\w.])([\d.]+)\s*V(?![a-zA-Z])", desc)
    return float(m.group(1)) if m else None


def _value_re(text: str) -> re.Pattern:
    return re.compile(r"(?<![\d.])" + re.escape(text) + r"(?![\w])")


def uniroyal_code(ohms: float, pkg: str) -> str | None:
    """UNI-ROYAL's part number for a 1 % 0805 chip resistor (0805W8F4020T5E is 402 ohm): three
    significant digits and a multiplier digit, J for x0.1, K for x0.01.  JLCPCB's search finds some
    values only by it."""
    if pkg != "0805" or ohms <= 0:
        return None
    n = int(math.floor(math.log10(ohms) + 1e-9)) - 2
    sig = int(round(ohms / 10 ** n))
    if sig >= 1000:
        sig, n = sig // 10, n + 1
    mult = {-1: "J", -2: "K"}.get(n, str(n) if n >= 0 else None)
    return f"0805W8F{sig:03d}{mult}T5E" if mult is not None else None


def resistor(comment: str) -> dict | None:
    m = re.match(r"([\d.]+)\s*(m|k|M)?" + OHM + r"\s+([\d.]+)%(?:\s+([\d.]+)W)?\s+(\d{4})", comment)
    if not m:
        return None
    num, mult, tol, watts, pkg = m.group(1), m.group(2) or "", float(m.group(3)), m.group(4), m.group(5)
    kw = f"{num}{mult or 'R'}" if mult != "m" else f"{num}mR"
    keywords = [f"{kw} {m.group(3)}% {pkg}"]
    code = uniroyal_code(float(num) * MULT[mult], pkg) if tol >= 1 else None
    if code:
        keywords.append(code)
    return {"kind": "R", "value": f"{num}{mult}{OHM}", "tol": tol, "watts": float(watts) if watts else None, "pkg": pkg,
            "keywords": keywords}


def capacitor(comment: str) -> dict | None:
    m = re.match(r"([\d.]+)(p|n|u)F\s+(\d+)V\s+(X7R|X5R|C0G|NP0)(?:\s+([\d.]+)%)?.*?\b(\d{4})$", comment)
    if not m:
        return None
    return {"kind": "C", "value": f"{m.group(1)}{m.group(2)}F", "volts": float(m.group(3)),
            "dielectric": "C0G" if m.group(4) in ("C0G", "NP0") else m.group(4),
            "tol": float(m.group(5)) if m.group(5) else 5.0, "pkg": m.group(6),
            "keywords": [f"{m.group(1)}{m.group(2)}F {m.group(3)}V {m.group(4)} {m.group(6)}"]}


def _ok_passive(spec: dict, it: dict) -> bool:
    desc = it.get("describe") or ""
    if (it.get("componentSpecificationEn") or "") != spec["pkg"] or (it.get("componentBrandEn") or "") == "JLCPCB Assembly":
        return False
    if not _value_re(spec["value"]).search(desc):
        return False
    t = _tol(desc)
    if t is None or t > spec["tol"] + 1e-9:
        return False
    if spec["kind"] == "R":
        if "Resistor" not in desc:
            return False
        if spec["watts"] is not None:
            w = _power_w(desc)
            if w is None or w < spec["watts"] - 1e-9:
                return False
        return True
    v = _volts(desc)
    if v is None or v < spec["volts"]:
        return False
    die = "C0G" if ("C0G" in desc or "NP0" in desc) else ("X7R" if "X7R" in desc else ("X5R" if "X5R" in desc else ""))
    return die == spec["dielectric"]


def _core_re(mpn: str) -> re.Pattern:
    """The part number's alphanumeric runs, in order, with up to three other characters between
    them (packaging and temperature suffixes): ADGS5412BCPZ finds ADGS5412BCPZ-RL7."""
    core = re.sub(r"[#,].*$", "", mpn)
    toks = re.findall(r"[A-Za-z0-9+]+", core)
    return re.compile(".{0,3}".join(re.escape(t) for t in toks), re.IGNORECASE)


def _ok_brand(manufacturer: str, brand: str) -> bool:
    if brand == "JLCPCB Assembly":
        return False
    if not manufacturer:
        return True
    keys = BRAND_ALIASES.get(manufacturer, (manufacturer.split()[0].lower(),))
    return any(k in brand.lower() for k in keys)


def package_ok(footprint: str, spec: str) -> bool | None:
    """The part's listed package against the footprint's family; None if the footprint has no entry."""
    fp = footprint.upper()
    sp = (spec or "").upper().replace(" ", "")
    for prefix, names in PACKAGES:
        if fp.startswith(prefix):
            return sp in names
    return None


def _rank(it: dict) -> tuple:
    stock = it.get("stockCount") or 0
    known = any(b in (it.get("componentBrandEn") or "").lower() for b in KNOWN_BRANDS)
    return (it.get("componentLibraryType") != "base", not it.get("preferredComponentFlag"), stock < MIN_STOCK,
            not known, -stock, it.get("initialPrice") or 9e9)


def _summary(it: dict) -> dict:
    return {"lcsc": it["componentCode"], "mpn": it.get("componentModelEn"), "brand": it.get("componentBrandEn"),
            "package": it.get("componentSpecificationEn"), "library": it.get("componentLibraryType"),
            "stock": it.get("stockCount"), "price_usd": it.get("initialPrice"), "describe": it.get("describe")}


def choose(p: fab.Part) -> dict:
    text = f"{p.comment} {p.note} {p.unresolved}".lower()
    manual = None
    if "non-magnetic" in text:
        manual = "non-magnetic required (the probe's tank sits in the magnet): choose terminations without a nickel barrier"
    elif p.unresolved and not p.mpn:
        manual = f"unresolved in the catalog: {p.unresolved}"
    elif re.search(r"\bto choose\b", f"{p.note} {p.unresolved}"):
        manual = f"the catalog leaves a choice open: {(p.unresolved or p.note)}"
    spec = resistor(p.comment) if p.footprint.startswith("R_") else capacitor(p.comment) if p.footprint.startswith("C_0") else None
    if spec is not None:
        items, seen = [], set()
        for kw in spec["keywords"]:
            for it in search(kw, pages=3):
                if it["componentCode"] not in seen and _ok_passive(spec, it):
                    seen.add(it["componentCode"])
                    items.append(it)
        how = f"search {' / '.join(spec['keywords'])}: value {spec['value']}, tolerance <= {spec['tol']}%, package {spec['pkg']}"
    else:
        mpn = p.mpn or p.comment.split()[0]
        pat = _core_re(mpn)
        core = re.sub(r"[#,].*$", "", mpn)
        keywords = [core]
        if "microchip" in p.manufacturer.lower():       # Microchip's tape and reel: MCP1700T-3302E/TT
            keywords.append(re.sub(r"^([A-Z]+\d+)-", r"\1T-", core))
        items, seen, wrong_pkg = [], set(), []
        for kw in keywords:
            for it in search(kw):
                model = it.get("componentModelEn") or ""
                if it["componentCode"] in seen or not _ok_brand(p.manufacturer, it.get("componentBrandEn") or ""):
                    continue
                if not (pat.search(model) or pat.search(re.sub(r"^([A-Z]+\d+)T-", r"\1-", model))):
                    continue
                seen.add(it["componentCode"])
                if package_ok(p.footprint, it.get("componentSpecificationEn") or "") is False:
                    wrong_pkg.append(f"{model} ({it.get('componentSpecificationEn')})")
                    continue
                items.append(it)
        checked = package_ok(p.footprint, "") is not None
        how = (f"search {' / '.join(keywords)}: the part number's core, manufacturer {p.manufacturer or 'any'}, package "
               + ("checked" if checked else f"not checked (no family for {p.footprint})"))
        if wrong_pkg:
            how += "; refused for their package: " + ", ".join(wrong_pkg[:4])
    items.sort(key=_rank)
    rec = {"comment": p.comment, "footprint": p.footprint, "how": how,
           "candidates": [_summary(it) for it in items[:4]], "checked": time.strftime("%Y-%m-%d")}
    if manual:
        rec.update(status="manual", reason=manual)
    elif not items:
        rec.update(status="none", reason="nothing in JLCPCB's library matches: consign it, or hand-solder")
    else:
        best = items[0]
        rec.update(status="auto", choice=_summary(best))
        if (best.get("stockCount") or 0) < MIN_STOCK:
            rec["warning"] = f"only {best.get('stockCount')} in stock"
    return rec


def smd_parts() -> list[fab.Part]:
    """The catalog parts at least one SMD footprint on a built board uses."""
    parts = fab.load_catalog()
    for name in fab.PROJECTS.values():
        pcb = ROOT / "kicad" / name / f"{name}.kicad_pcb"
        for f in fab.board_footprints(pcb):
            if f.listed and f.smd:
                m = fab.match(parts, f)
                if len(m) == 1:
                    m[0].refs.append(f)
    return [p for p in parts if p.refs]


def main(argv: list[str]) -> int:
    refresh = "--refresh" in argv
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    new = {}
    for p in smd_parts():
        k = fab.choice_key(p)
        prev = old.get(k)
        if prev and (prev.get("status") == "confirmed" or (not refresh and prev.get("status") in ("auto", "manual", "none"))):
            new[k] = prev
            continue
        print(f"  {p.comment} ...", flush=True)
        new[k] = choose(p)
        new[k]["refs"] = len(p.refs)
        time.sleep(0.3)
    OUT.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    REVIEW.write_text(review(new), encoding="utf-8")
    n = {s: sum(1 for r in new.values() if r["status"] == s) for s in ("auto", "confirmed", "manual", "none")}
    print(f"{len(new)} SMD parts: {n['auto']} chosen, {n['confirmed']} confirmed by hand, {n['manual']} to choose by hand, "
          f"{n['none']} not in JLCPCB's library; review {REVIEW.relative_to(ROOT)}")
    return 0


def review(new: dict) -> str:
    L = ["# LCSC parts for the JLCPCB BOMs", "",
         "Written by `tools/jlc_parts.py` from JLCPCB's parts library; `pcbgen/fab.py` puts the chosen LCSC number in "
         "each JLCPCB BOM.  Check every line before ordering.  To fix a choice, edit `lcsc_choices.json`: set "
         "`choice` and `\"status\": \"confirmed\"`, which the tool then leaves alone.", "",
         "| Part | Refs | Status | LCSC | Part number | Maker | Package | Library | Stock | Note |",
         "| :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- |"]
    for k, r in sorted(new.items(), key=lambda kv: (kv[1]["status"] not in ("auto", "confirmed"), kv[1]["comment"])):
        c = r.get("choice") or {}
        note = r.get("warning") or r.get("reason") or ""
        if r["status"] not in ("auto", "confirmed") and r.get("candidates"):
            note += "; candidates: " + ", ".join(f"{x['lcsc']} {x['mpn']} ({x['brand']}, {x['stock']})" for x in r["candidates"][:3])
        L.append(f"| {r['comment']} | {r.get('refs', '')} | {r['status']} | {c.get('lcsc', '')} | {c.get('mpn', '')} | "
                 f"{c.get('brand', '')} | {c.get('package', '')} | {c.get('library', '')} | {c.get('stock', '')} | {note} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
