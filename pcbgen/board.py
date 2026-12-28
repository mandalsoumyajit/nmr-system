"""Board-assembly helpers shared by the three NMR boards."""

from __future__ import annotations

import math
import pathlib

import pcbnew

from .fpgen import STD_FP_DIR

CUSTOM_FP_DIR: pathlib.Path | None = None     # set by the generator


def P(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


STD_3D_DIR = STD_FP_DIR.parent / "3dmodels"
# KiCad library footprints whose model file the shipped library does not carry, and the file
# that models the same part (same body; the suffix is a plating/packaging variant)
MODEL_FIX = {
    "SMA_Amphenol_132134_Vertical.step": "SMA_Amphenol_132134-10_Vertical.step",
    # same 4 x 4 x 0.75 mm body; the exposed pad (2.5 vs 2.3 mm) is underneath and not seen
    "LFCSP-24-1EP_4x4mm_P0.5mm_EP2.5x2.5mm.step": "LFCSP-24-1EP_4x4mm_P0.5mm_EP2.3x2.3mm.step",
}


# ... and those footprints, so the board's copy matches its library copy (DRC compares them),
# are used from NMR_Custom with the model path corrected
FIXED_LIB_FPS = ("Connector_Coaxial:SMA_Amphenol_132134_Vertical",
                 "Package_CSP:LFCSP-24-1EP_4x4mm_P0.5mm_EP2.5x2.5mm",
                 "Fuse:Fuse_Littelfuse-NANO2-451_453")
# library footprints KiCad ships without any 3D model: a body box over the footprint's F.Fab outline,
# of this height (mm), with metal end caps over the pads
MODEL_ADD = {
    "Fuse:Fuse_Littelfuse-NANO2-451_453": 2.7,     # NANO2 2410 body (2.69 mm square section, nominal)
}
MODEL_VAR = "${KIPRJMOD}/../libraries/NMR_Custom.3dshapes"
# the SMD parts JLCPCB does not place on v1's boards (kicad/hand_parts.csv), on land patterns an iron can
# reach: KiCad's "HandSolder" variants, and v2's copy of the trimmer (KiCad's shows 0.15 mm of pad past the
# part).  The Coilcraft transformers have theirs in custom_parts.py; the coil and the 0505 tank capacitors
# already show 0.5 mm or more.  By project, so v1.5's probe and v2's AFE, built by the same code, keep theirs.
HAND_TRIMMER = "NMR_Custom:C_Trimmer_Voltronics_JZ"
_C0805 = "Capacitor_SMD:C_0805_2012Metric_Pad1.18x1.45mm_HandSolder"
_R0805 = "Resistor_SMD:R_0805_2012Metric_Pad1.20x1.40mm_HandSolder"
HAND_PADS = {
    "NMR_AFE_Transceiver_Gradient": {
        "L_BIAS": "Inductor_SMD:L_1210_3225Metric_Pad1.42x2.65mm_HandSolder",
        **dict.fromkeys(("C_INV_DEC", "C_OR_DEC", "C_VIN_A", "C_VIN_B"), _C0805), **dict.fromkeys(("R_QG1", "R_QG2"), _R0805)},
    "NMR_Probe_Main": {
        "C_TRIM": HAND_TRIMMER, **dict.fromkeys(("C3", "C4", "C6", "C7"), _C0805),     # not C5, C8: no room for the +5 V pour
        **dict.fromkeys(("R_BLEED_P", "R_BLEED_N"), _R0805),
        **dict.fromkeys(("FB1", "FB2", "FB3", "FB4"), "Inductor_SMD:L_1812_4532Metric_Pad1.30x3.40mm_HandSolder")},
}


def lib_fp(libname: str) -> str:
    """The library id to use for ``libname``: our corrected copy where one is needed."""
    return "NMR_Custom:" + libname.split(":", 1)[1] if libname in FIXED_LIB_FPS else libname


def write_fixed_copies(lib_dir: pathlib.Path) -> None:
    trimmer = HAND_TRIMMER.split(":")[1] + ".kicad_mod"
    (lib_dir / trimmer).write_bytes((lib_dir.parent / "NMR_v2_Custom.pretty" / trimmer).read_bytes())
    for libname in FIXED_LIB_FPS:
        lib, name = libname.split(":", 1)
        fp = pcbnew.FootprintLoad(str(STD_FP_DIR / f"{lib}.pretty"), name)
        _fix_models(fp)
        if libname in MODEL_ADD:
            _add_box_model(fp, name, MODEL_ADD[libname], lib_dir.parent / "NMR_Custom.3dshapes")
            fp.SetLibDescription(fp.GetLibDescription() + f" (KiCad {libname}, with a body model)")
        else:
            fp.SetLibDescription(fp.GetLibDescription() + f" (KiCad {libname}, 3D model path corrected)")
        pcbnew.FootprintSave(str(lib_dir), fp)


def _add_box_model(fp: pcbnew.FOOTPRINT, name: str, height: float, model_dir: pathlib.Path) -> None:
    from .fpgen import METAL, _box
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() == pcbnew.F_Fab and g.GetClass() == "PCB_SHAPE":
            bb = g.GetBoundingBox()
            xs += [pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight())]
            ys += [pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom())]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    parts = ["#VRML V2.0 utf8\n", _box(x0 + 0.6, y0, 0.0, x1 - 0.6, y1, height, (0.92, 0.92, 0.88))]
    for pad in fp.Pads():
        pb = pad.GetBoundingBox()
        px0, px1 = pcbnew.ToMM(pb.GetLeft()) - fp.GetPosition().x * 0, pcbnew.ToMM(pb.GetRight())
        cap0, cap1 = (x0, x0 + 0.6) if (px0 + px1) / 2 < (x0 + x1) / 2 else (x1 - 0.6, x1)
        parts.append(_box(cap0, y0, 0.0, cap1, y1, height, METAL, 0.6))
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / f"{name}.wrl").write_text("".join(parts), encoding="utf-8")
    m = pcbnew.FP_3DMODEL()
    m.m_Filename = f"{MODEL_VAR}/{name}.wrl"
    fp.Models().clear()
    fp.Add3DModel(m)


def resolve_model(path: str) -> pathlib.Path | None:
    """The file a footprint's model path names, or None for a project-relative path."""
    for var in ("${KICAD10_3DMODEL_DIR}", "${KICAD9_3DMODEL_DIR}", "${KICAD8_3DMODEL_DIR}"):
        if path.startswith(var):
            return STD_3D_DIR / path[len(var):].lstrip("/")
    return None


def _fix_models(fp: pcbnew.FOOTPRINT) -> None:
    # (SWIG hands out copies of the model entries: rebuild the list rather than edit in place)
    models = list(fp.Models())
    if not any(pathlib.PurePosixPath(m.m_Filename).name in MODEL_FIX for m in models):
        return
    fp.Models().clear()
    for m in models:
        name = pathlib.PurePosixPath(m.m_Filename).name
        if name in MODEL_FIX:
            m.m_Filename = m.m_Filename[: -len(name)] + MODEL_FIX[name]
        fp.Add3DModel(m)


def model_report(board: pcbnew.BOARD, custom_3d: pathlib.Path | None, no_model: tuple[str, ...] = ()) -> list[str]:
    """Every footprint that should have a 3D body and has none, or names a file that is not there."""
    out = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref.startswith(no_model):
            continue
        models = list(fp.Models())
        if not models:
            out.append(f"3D {ref}: no model")
            continue
        for m in models:
            f = resolve_model(m.m_Filename)
            if f is None and custom_3d is not None and "NMR_Custom.3dshapes" in m.m_Filename:
                f = custom_3d / pathlib.PurePosixPath(m.m_Filename).name
            if f is not None and not f.exists():
                out.append(f"3D {ref}: model file missing: {m.m_Filename}")
    return out


def load_fp(libname: str) -> pcbnew.FOOTPRINT:
    """Load ``Lib:Footprint`` from KiCad's library, or ``NMR_Custom:Name`` from ours."""
    lib, name = libname.split(":", 1)
    path = CUSTOM_FP_DIR if lib == "NMR_Custom" else STD_FP_DIR / f"{lib}.pretty"
    fp = pcbnew.FootprintLoad(str(path), name)
    if fp is None:
        raise FileNotFoundError(f"footprint {libname} not found in {path}")
    fp.SetFPIDAsString(libname)
    _fix_models(fp)
    return fp


def place(
    board: pcbnew.BOARD,
    libname: str,
    ref: str,
    value: str,
    x: float,
    y: float,
    rot: float,
    pad_nets: dict[str, pcbnew.NETINFO_ITEM],
    bottom: bool = False,
) -> pcbnew.FOOTPRINT:
    fp = load_fp(libname)
    board.Add(fp)
    fp.SetReference(ref)
    fp.SetValue(value)
    fp.SetPosition(P(x, y))
    fp.SetOrientationDegrees(rot)
    if bottom:
        fp.Flip(P(x, y), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    for pad in fp.Pads():
        n = pad.GetNumber()
        if n in pad_nets:
            pad.SetNet(pad_nets[n])
    # keep the reference readable: small, upright, on silkscreen
    r = fp.Reference()
    r.SetTextSize(P(0.8, 0.8))
    r.SetTextThickness(pcbnew.FromMM(0.12))
    return fp


def set_ref(fp: pcbnew.FOOTPRINT, dx: float, dy: float, angle: float = 0.0, size: float = 0.8) -> None:
    """Move a footprint's reference to an offset from its origin (board frame)."""
    pos = fp.GetPosition()
    r = fp.Reference()
    r.SetPosition(pcbnew.VECTOR2I(pos.x + pcbnew.FromMM(dx), pos.y + pcbnew.FromMM(dy)))
    r.SetTextAngleDegrees(angle)
    r.SetTextSize(P(size, size))
    r.SetKeepUpright(True)


def text(board: pcbnew.BOARD, s: str, x: float, y: float, size: float = 1.0, layer: int = pcbnew.F_SilkS,
         angle: float = 0.0, justify: str = "center", bold: bool = False) -> pcbnew.PCB_TEXT:
    t = pcbnew.PCB_TEXT(board)
    t.SetLayer(layer)
    t.SetText(s)
    t.SetPosition(P(x, y))
    t.SetTextSize(P(size, size))
    t.SetTextThickness(pcbnew.FromMM(max(0.10, size * (0.2 if bold else 0.15))))
    t.SetTextAngleDegrees(angle)
    if justify == "left":
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    elif justify == "right":
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    if layer in (pcbnew.B_SilkS, pcbnew.B_Fab, pcbnew.B_Cu):
        t.SetMirrored(True)
    board.Add(t)
    return t


def pad_pos(fp: pcbnew.FOOTPRINT, num: str) -> tuple[float, float]:
    for p in fp.Pads():
        if p.GetNumber() == num:
            c = p.GetPosition()
            return pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
    raise KeyError(f"{fp.GetReference()} has no pad {num}")


def label_pins(board: pcbnew.BOARD, fp: pcbnew.FOOTPRINT, labels: dict[str, str], dx: float, dy: float,
               size: float = 0.7, angle: float = 0.0, justify: str = "center",
               layer: int = pcbnew.F_SilkS) -> None:
    """Silkscreen a function label next to each listed pin of a connector."""
    for num, s in labels.items():
        x, y = pad_pos(fp, num)
        text(board, s, x + dx, y + dy, size, layer, angle, justify)


def outline(board: pcbnew.BOARD, pts: list[tuple[float, float]], fillet: float = 0.0) -> list[tuple[float, float]]:
    """Closed Edge.Cuts polygon with optional rounded convex corners.

    Returns the polygon (unrounded) for the router."""
    n = len(pts)
    if fillet <= 0:
        for i in range(n):
            s = pcbnew.PCB_SHAPE(board)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetLayer(pcbnew.Edge_Cuts)
            s.SetStart(P(*pts[i]))
            s.SetEnd(P(*pts[(i + 1) % n]))
            s.SetWidth(pcbnew.FromMM(0.1))
            board.Add(s)
        return pts
    # trim each corner by `fillet` along both edges and join with an arc
    trimmed = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        f = min(fillet, l1 / 2.01, l2 / 2.01)
        a = (p1[0] + v1[0] / l1 * f, p1[1] + v1[1] / l1 * f)
        b = (p1[0] + v2[0] / l2 * f, p1[1] + v2[1] / l2 * f)
        # arc mid-point: corner pulled toward the chord
        cos_t = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
        theta = math.acos(max(-1.0, min(1.0, cos_t)))
        if abs(theta - math.pi) < 1e-6:
            trimmed.append((a, None, b))
            continue
        bis = ((v1[0] / l1 + v2[0] / l2), (v1[1] / l1 + v2[1] / l2))
        bl = math.hypot(*bis)
        rad = f * math.tan(theta / 2)
        dc = rad / math.sin(theta / 2)
        cx, cy = p1[0] + bis[0] / bl * dc, p1[1] + bis[1] / bl * dc
        mid = (cx - bis[0] / bl * rad, cy - bis[1] / bl * rad)
        trimmed.append((a, mid, b))
    for i in range(n):
        a, mid, b = trimmed[i]
        if mid is not None:
            arc = pcbnew.PCB_SHAPE(board)
            arc.SetShape(pcbnew.SHAPE_T_ARC)
            arc.SetLayer(pcbnew.Edge_Cuts)
            arc.SetArcGeometry(P(*a), P(*mid), P(*b))
            arc.SetWidth(pcbnew.FromMM(0.1))
            board.Add(arc)
        nxt = trimmed[(i + 1) % n][0]
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetStart(P(*b))
        s.SetEnd(P(*nxt))
        s.SetWidth(pcbnew.FromMM(0.1))
        board.Add(s)
    return pts


def zone(board: pcbnew.BOARD, layer: int, net: pcbnew.NETINFO_ITEM | None, pts: list[tuple[float, float]],
         clearance: float = 0.30, min_width: float = 0.25, priority: int = 0, thermal: bool = True,
         keepout: bool = False, name: str = "") -> pcbnew.ZONE:
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    if keepout:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
    else:
        z.SetNet(net)
        z.SetLocalClearance(pcbnew.FromMM(clearance))
        z.SetMinThickness(pcbnew.FromMM(min_width))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
        z.SetThermalReliefGap(pcbnew.FromMM(0.3))
        z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetAssignedPriority(priority)
    if name:
        z.SetZoneName(name)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in pts:
        ol.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    board.Add(z)
    return z


def stitch(board: pcbnew.BOARD, router, netname: str, region: list[tuple[float, float]], pitch: float,
           dia: float = 0.6, drill: float = 0.3, clearance: float = 0.25) -> int:
    """Drop stitching vias of ``netname`` on a grid inside ``region`` wherever they fit."""
    from .router import _poly_inside, _poly_dist
    import numpy as np
    net = router.net_codes[netname]
    xs = [p[0] for p in region]
    ys = [p[1] for p in region]
    n = 0
    rv = round(dia / 2 + clearance, 4)
    if rv not in router.radii:
        rv = min(r for r in router.radii if r >= rv) if any(r >= rv for r in router.radii) else max(router.radii)
    # (with a "stitch" net class the radius is exact and carries other nets' class clearance)
    x = min(xs) + pitch / 2
    while x < max(xs):
        y = min(ys) + pitch / 2
        while y < max(ys):
            px, py = np.array([[x]]), np.array([[y]])
            if _poly_inside(px, py, region)[0, 0] and _poly_dist(px, py, region)[0, 0] == 0:
                ix, iy = router.to_idx(x, y)
                if router._via_free(ix, iy, rv, net) and router.hole_ok(x, y, drill) and                         all(router.cu[l][iy, ix] in (0,) for l in range(router.n_layers)):
                    router.add_via(net, x, y, dia, drill)
                    n += 1
            y += pitch
        x += pitch
    return n
