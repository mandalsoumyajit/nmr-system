"""Schematic layout check: reads every generated child sheet (.kicad_sch) and reports what makes a
sheet hard to read -- the things ERC does not look at.

  frame    a symbol body, a visible field, a label or a wire outside the sheet's dashed box, or in
           the title block
  overlap  two symbol bodies overlapping; a visible text (reference, value, label, power-symbol
           name) over another symbol's body or over another text
  wiring   per-sheet totals: wire length, crossings of two different nets' wires, bends

Text extents are estimates (KiCad's stroke font is about 0.85 x its size per character), so an
overlap within 0.15 mm is ignored.  Exit status 1 if any frame or overlap problem is found.

    python tools/check_schematic_layout.py [project_dir ...]     (default: the three boards)
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROJECTS = ["NMR_Probe_Main", "NMR_Probe_Aux_Top", "NMR_AFE_Transceiver_Gradient"]
# A4 drawing sheet: 10 mm border; the title block (bottom right) is about 110 x 34 mm
TITLE_BLOCK = (176.5, 164.0, 287.0, 200.0)
CHAR_W = 0.85
TOL = 0.15


# ------------------------------------------------------------------ s-expressions
def parse(text: str):
    toks: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "()":
            toks.append(c)
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while text[j] != '"':
                if text[j] == "\\":
                    j += 1
                buf.append(text[j])
                j += 1
            toks.append('"' + "".join(buf))
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in "()":
                j += 1
            toks.append(text[i:j])
            i = j
    pos = 0

    def node():
        nonlocal pos
        assert toks[pos] == "("
        pos += 1
        out = []
        while toks[pos] != ")":
            if toks[pos] == "(":
                out.append(node())
            else:
                t = toks[pos]
                out.append(t[1:] if t.startswith('"') else t)
                pos += 1
        pos += 1
        return out

    return node()


def kids(n, tag):
    return [k for k in n if isinstance(k, list) and k and k[0] == tag]


def kid(n, tag):
    k = kids(n, tag)
    return k[0] if k else None


def hidden(n) -> bool:
    eff = kid(n, "effects")
    if eff is None:
        return False
    if "hide" in eff:
        return True
    h = kid(eff, "hide")
    return h is not None and (len(h) == 1 or h[1] == "yes")


# ------------------------------------------------------------------ geometry
class Box:
    def __init__(self, x0, y0, x1, y1, what):
        self.x0, self.y0, self.x1, self.y1 = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
        self.what = what

    def overlaps(self, o, tol=TOL) -> bool:
        return (min(self.x1, o.x1) - max(self.x0, o.x0) > tol) and (min(self.y1, o.y1) - max(self.y0, o.y0) > tol)

    def inside(self, o) -> bool:
        return self.x0 >= o.x0 - TOL and self.x1 <= o.x1 + TOL and self.y0 >= o.y0 - TOL and self.y1 <= o.y1 + TOL


def text_box(s: str, x: float, y: float, ang: float, size: float, justify: list[str], what: str,
             vcenter: bool, extra: float = 0.0) -> Box:
    w = len(s) * size * CHAR_W + extra
    h = size * 1.1
    # KiCad keeps text readable (0 or 90 deg on screen) and its justify is in screen terms: "left"
    # puts the anchor at the start of the text (its left end, or its bottom end when vertical)
    horiz = int(ang) % 180 == 0
    left = "left" in justify
    right = "right" in justify
    if horiz:
        a0 = x if left else (x - w if right else x - w / 2)
        if vcenter and "bottom" not in justify:
            b0 = y - h / 2
        else:
            b0 = y - h
        return Box(a0, b0, a0 + w, b0 + h, what)
    if left:
        b0, b1 = y - w, y
    elif right:
        b0, b1 = y, y + w
    else:
        b0, b1 = y - w / 2, y + w / 2
    a0 = x - h / 2 if vcenter and "bottom" not in justify else x - h
    return Box(a0, b0, a0 + h, b1, what)


def lib_bodies(lib) -> dict[str, tuple[float, float, float, float] | None]:
    """Each library symbol's drawn extent (graphics and pins, lib coordinates, y up)."""
    out = {}
    for sym in kids(lib, "symbol"):
        xs, ys = [], []

        def walk(n):
            if not isinstance(n, list) or not n:
                return
            if n[0] in ("rectangle",):
                s, e = kid(n, "start"), kid(n, "end")
                xs.extend([float(s[1]), float(e[1])])
                ys.extend([float(s[2]), float(e[2])])
            elif n[0] == "polyline":
                for xy in kids(kid(n, "pts"), "xy"):
                    xs.append(float(xy[1]))
                    ys.append(float(xy[2]))
            elif n[0] == "circle":
                c, r = kid(n, "center"), float(kid(n, "radius")[1])
                xs.extend([float(c[1]) - r, float(c[1]) + r])
                ys.extend([float(c[2]) - r, float(c[2]) + r])
            elif n[0] == "arc":
                for t in ("start", "mid", "end"):
                    p = kid(n, t)
                    xs.append(float(p[1]))
                    ys.append(float(p[2]))
            elif n[0] == "pin":
                return
            for k in n[1:]:
                walk(k)

        walk(sym)
        out[sym[1]] = (min(xs), min(ys), max(xs), max(ys)) if xs else None
    return out


# ------------------------------------------------------------------ one sheet
def check_sheet(path: pathlib.Path) -> tuple[list[str], dict]:
    tree = parse(path.read_text(encoding="utf-8"))
    bodies = lib_bodies(kid(tree, "lib_symbols"))
    frame = Box(10.0, 10.0, 287.0, 200.0, "sheet")
    rect = kid(tree, "rectangle")
    if rect is not None:
        s, e = kid(rect, "start"), kid(rect, "end")
        frame = Box(float(s[1]), float(s[2]), float(e[1]), float(e[2]), "dashed box")
    tb = Box(*TITLE_BLOCK, "title block")
    problems: list[str] = []
    sym_boxes: list[Box] = []
    texts: list[tuple[Box, str]] = []      # (box, owner ref)

    for t in kids(tree, "text"):
        at = kid(t, "at")
        eff = kid(t, "effects")
        size = float(kid(kid(eff, "font"), "size")[1])
        j = kid(eff, "justify") or []
        texts.append((text_box(t[1], float(at[1]), float(at[2]), float(at[3]), size, j, f"box title", True), "<box>"))

    for sym in kids(tree, "symbol"):
        lib_id = kid(sym, "lib_id")[1]
        at = kid(sym, "at")
        sx, sy, rot = float(at[1]), float(at[2]), float(at[3])
        props = {p[1]: p for p in kids(sym, "property")}
        ref = props["Reference"][2]
        is_power = ref.startswith("#")
        b = bodies.get(lib_id)
        if b is not None:
            lx0, ly0, lx1, ly1 = b
            if int(rot) % 360 == 180:
                lx0, lx1, ly0, ly1 = -lx1, -lx0, -ly1, -ly0
            body = Box(sx + lx0, sy - ly1, sx + lx1, sy - ly0, ref if not is_power else f"{props['Value'][2]} ({ref})")
            if not is_power:
                sym_boxes.append(body)
            for where in (body,):
                if not where.inside(frame):
                    problems.append(f"frame: {where.what} body outside the {frame.what}")
                elif where.overlaps(tb):
                    problems.append(f"frame: {where.what} body in the title block")
        for pname in ("Reference", "Value"):
            p = props.get(pname)
            if p is None or hidden(p) or p[2] == "PWR_FLAG":
                continue
            pat = kid(p, "at")
            eff = kid(p, "effects")
            size = float(kid(kid(eff, "font"), "size")[1])
            j = kid(eff, "justify") or []
            bx = text_box(p[2], float(pat[1]), float(pat[2]), float(pat[3]), size, j, f"{ref} {pname.lower()} '{p[2]}'", True)
            texts.append((bx, ref))

    for tag, extra in (("label", 0.0), ("global_label", 2.5), ("hierarchical_label", 1.5)):
        for lb in kids(tree, tag):
            at = kid(lb, "at")
            eff = kid(lb, "effects")
            size = float(kid(kid(eff, "font"), "size")[1])
            j = kid(eff, "justify") or []
            if tag == "label":
                bx = text_box(lb[1], float(at[1]), float(at[2]), float(at[3]), size, j + ["bottom"], f"label '{lb[1]}'", False)
            else:
                bx = text_box(lb[1], float(at[1]), float(at[2]), float(at[3]), size, j, f"{tag.split('_')[0]} label '{lb[1]}'", True, extra)
            texts.append((bx, f"@{lb[1]}"))

    for bx, _ in texts:
        if not bx.inside(frame):
            problems.append(f"frame: {bx.what} outside the {frame.what}")
        elif bx.overlaps(tb):
            problems.append(f"frame: {bx.what} in the title block")

    # symbols vs symbols
    for i, a in enumerate(sym_boxes):
        for b in sym_boxes[i + 1:]:
            if a.overlaps(b):
                problems.append(f"overlap: {a.what} and {b.what} bodies")
    # texts vs symbol bodies (not its own) and vs other texts
    for bx, owner in texts:
        for sb in sym_boxes:
            if sb.what != owner and bx.overlaps(sb):
                problems.append(f"overlap: {bx.what} over {sb.what}")
    for i, (a, oa) in enumerate(texts):
        for b, ob in texts[i + 1:]:
            if a.overlaps(b):
                problems.append(f"overlap: {a.what} and {b.what}")

    # wires
    segs = []
    for w in kids(tree, "wire"):
        pts = kids(kid(w, "pts"), "xy")
        (x0, y0), (x1, y1) = [(float(p[1]), float(p[2])) for p in pts]
        segs.append((x0, y0, x1, y1))
        wb = Box(x0, y0, x1, y1, "wire")
        if not wb.inside(frame):
            problems.append(f"frame: wire ({x0:.1f},{y0:.1f})-({x1:.1f},{y1:.1f}) outside the {frame.what}")
        elif Box(x0 - 0.01, y0 - 0.01, x1 + 0.01, y1 + 0.01, "w").overlaps(tb, tol=0.0):
            problems.append(f"frame: wire ({x0:.1f},{y0:.1f})-({x1:.1f},{y1:.1f}) in the title block")
    junctions = {(round(float(kid(j, "at")[1]), 2), round(float(kid(j, "at")[2]), 2)) for j in kids(tree, "junction")}
    hs = [s for s in segs if abs(s[1] - s[3]) < 1e-6]
    vs = [s for s in segs if abs(s[0] - s[2]) < 1e-6]
    crossings = 0
    for h in hs:
        hx0, hx1 = sorted((h[0], h[2]))
        for v in vs:
            vy0, vy1 = sorted((v[1], v[3]))
            if hx0 + 1e-6 < v[0] < hx1 - 1e-6 and vy0 + 1e-6 < h[1] < vy1 - 1e-6:
                if (round(v[0], 2), round(h[1], 2)) not in junctions:
                    crossings += 1
    length = sum(abs(s[2] - s[0]) + abs(s[3] - s[1]) for s in segs)
    stats = {"wires": len(segs), "wire_mm": round(length, 1), "crossings": crossings}
    return problems, stats


def main(argv: list[str]) -> int:
    dirs = [pathlib.Path(a) for a in argv] or [ROOT / "kicad" / p for p in PROJECTS]
    bad = 0
    for d in dirs:
        root_sch = d / f"{d.name}.kicad_sch"
        for sch in sorted(d.glob("*.kicad_sch")):
            if sch == root_sch:
                continue
            problems, st = check_sheet(sch)
            bad += len(problems)
            flag = "ok " if not problems else "BAD"
            print(f"{flag} {d.name}/{sch.name}: {st['wires']} wires, {st['wire_mm']} mm, {st['crossings']} crossings"
                  + (f", {len(problems)} problems" if problems else ""))
            for p in problems:
                print("      ", p)
    print("schematic layout: clean" if not bad else f"schematic layout: {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
