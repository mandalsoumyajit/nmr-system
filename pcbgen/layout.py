"""A board under construction: placement from the schematic's own footprint fields,
supply/ground fan-out to planes, routing, pours, via fences and labels.

The footprint of every part comes from the schematic instance (``inst["fp"]``),
so the board and the schematic cannot disagree about it (DRC runs with
--schematic-parity to prove it).
"""

from __future__ import annotations

import math
import pathlib

import pcbnew

from . import board as B
from .planes import partition
from .router import NetClass, Router, Shape, copper_stack



def layer_index(n: int) -> dict[str, int]:
    """Copper layer name -> index into an ``n``-layer stack (the router's layer numbering)."""
    return {"F.Cu": 0, **{f"In{k}.Cu": k for k in range(1, n - 1)}, "B.Cu": n - 1}


LAYER_IDX = layer_index(4)


class Layout:
    def __init__(self, name: str, insts: list[dict], outline: list[tuple[float, float]], *,
                 origin: tuple[float, float] = (100.0, 100.0), thickness: float = 1.6, fillet: float = 1.0,
                 short_map: dict[str, str] | None = None, copper: int = 4) -> None:
        self.name = name
        self.copper = copper
        self.layer_idx = layer_index(copper)
        self.cu_ids = copper_stack(copper)
        self.short_map = short_map or {}
        self.ox, self.oy = origin
        self.board = pcbnew.CreateEmptyBoard()
        self.board.SetCopperLayerCount(copper)
        ds = self.board.GetDesignSettings()
        ds.SetBoardThickness(pcbnew.FromMM(thickness))
        self.insts = {i["ref"]: i for i in insts}
        self.outline_local = outline
        self.outline = [(x + self.ox, y + self.oy) for x, y in outline]
        B.outline(self.board, self.outline, fillet=fillet)
        names = sorted({v for i in insts for v in i["pin_nets"].values() if not v.startswith("NC_")})
        self.nets: dict[str, pcbnew.NETINFO_ITEM] = {}
        for k, n in enumerate(names, start=1):
            ni = pcbnew.NETINFO_ITEM(self.board, n, k)
            self.board.Add(ni)
            self.nets[n] = ni
        self.fps: dict[str, pcbnew.FOOTPRINT] = {}
        self.router: Router | None = None
        self.report: list[str] = []
        self._texts: list = []
        self._no_extra: set[str] = set()
        self._fanned: set[str] = set()
        self._fanout_fail: list[tuple[str, str]] = []
        # {part: (layer, x, y)}: where drawn power copper ends, for Router.route_net's ``exits``
        self.exits: dict[str, tuple[int, float, float]] = {}

    def n(self, net: str) -> str:
        """Schematic (full, sheet-path) name of a net the layout code calls by its short name."""
        return self.short_map.get(net, net)

    # ------------------------------------------------------------------ coordinates
    def g(self, x: float, y: float) -> tuple[float, float]:
        """Local (board-design) coordinates -> absolute board coordinates."""
        return x + self.ox, y + self.oy

    def poly(self, pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [self.g(x, y) for x, y in pts]

    # ------------------------------------------------------------------ placement
    def place(self, ref: str, x: float, y: float, rot: float = 0.0, bottom: bool = False,
              ref_at: tuple[float, float] | None = None, ref_angle: float = 0.0, center: bool = False) -> pcbnew.FOOTPRINT:
        inst = self.insts[ref]
        pad_nets = {k: self.nets[v] for k, v in inst["pin_nets"].items() if v in self.nets}
        X, Y = self.g(x, y)
        fp = B.place(self.board, inst["fp"], ref, inst["val"], X, Y, rot, pad_nets, bottom)
        if center:
            # put the courtyard centre (the body), not the footprint origin, at (x, y)
            layer = pcbnew.B_CrtYd if bottom else pcbnew.F_CrtYd
            bb = fp.GetCourtyard(layer).BBox()
            if bb.GetWidth() > 0:
                c = bb.Centre()
                fp.Move(pcbnew.VECTOR2I(pcbnew.FromMM(X) - c.x, pcbnew.FromMM(Y) - c.y))
        # pads the symbol does not list (exposed pads repeated as sub-pads, NC pins) keep no net;
        # pads that share a number with a listed pin get its net automatically above
        if ref_at is not None:
            B.set_ref(fp, ref_at[0], ref_at[1], ref_angle)
        self.fps[ref] = fp
        return fp

    def place_at_pin(self, ref: str, ic: str, pin: str, dist: float, rot: float | None = None,
                     along: float = 0.0) -> pcbnew.FOOTPRINT:
        """Place ``ref`` (a decoupling cap, a pull-up) ``dist`` mm out from pin ``pin`` of ``ic``,
        on the line from the IC centre through the pin, shifted ``along`` that edge.  Rotation
        defaults to the cap's axis pointing away from the IC."""
        cx, cy = self._centre(ic)
        px, py = self.pad_xy(ic, pin)
        dx, dy = px - cx, py - cy
        if abs(dx) > abs(dy):
            nx, ny = (1.0 if dx > 0 else -1.0), 0.0
        else:
            nx, ny = 0.0, (1.0 if dy > 0 else -1.0)
        tx, ty = -ny, nx
        x = px + nx * dist + tx * along
        y = py + ny * dist + ty * along
        if rot is None:
            rot = 0.0 if nx else 90.0
        return self.place(ref, x, y, rot, center=True)

    def _centre(self, ref: str) -> tuple[float, float]:
        bb = self.fps[ref].GetCourtyard(pcbnew.F_CrtYd).BBox()
        c = bb.Centre()
        return pcbnew.ToMM(c.x) - self.ox, pcbnew.ToMM(c.y) - self.oy

    def courtyard(self, ref: str) -> tuple[float, float, float, float]:
        """Courtyard box (x0, y0, x1, y1) of a placed part, local coordinates."""
        fp = self.fps[ref]
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd).BBox()
        return (pcbnew.ToMM(bb.GetLeft()) - self.ox, pcbnew.ToMM(bb.GetTop()) - self.oy,
                pcbnew.ToMM(bb.GetRight()) - self.ox, pcbnew.ToMM(bb.GetBottom()) - self.oy)

    def pad_xy(self, ref: str, num: str) -> tuple[float, float]:
        x, y = B.pad_pos(self.fps[ref], num)
        return x - self.ox, y - self.oy

    def check_all_placed(self) -> None:
        missing = sorted(set(self.insts) - set(self.fps))
        if missing:
            raise RuntimeError(f"{self.name}: not placed: {missing}")

    # ------------------------------------------------------------------ router
    def start_router(self, classes: dict[str, NetClass], grid: float = 0.1, edge_clearance: float = 0.30,
                     net_clearance: dict[str, float] | None = None) -> Router:
        """``net_clearance``: {fnmatch pattern on the short net name: clearance} from the project's
        net classes, so every net keeps its own class clearance against everything routed later."""
        import fnmatch
        self._router_args = (classes, grid, edge_clearance, net_clearance)
        self._ko_calls: list = []
        self.router = Router(self.board, self.outline, classes, grid=grid, edge_clearance=edge_clearance,
                             n_layers=self.copper, no_extra=self._no_extra)
        for full, code in self.router.net_codes.items():
            short = full.rsplit("/", 1)[-1]
            for pat, c in (net_clearance or {}).items():
                if fnmatch.fnmatchcase(short, pat):
                    self.router.net_clearance[code] = c
                    break
        self.router.stamp_board()
        return self.router

    def keepout(self, layer: str, pts: list[tuple[float, float]], vias_ok: bool = False) -> None:
        self._ko_calls.append(("poly", layer, pts, vias_ok))
        self.router.keepout_poly(self.layer_idx[layer], self.poly(pts), vias_ok=vias_ok)

    def keepout_class(self, cls: str, layer: str, pts: list[tuple[float, float]]) -> None:
        self._ko_calls.append(("class", cls, layer, pts))
        self.router.keepout_class(cls, self.layer_idx[layer], self.poly(pts))

    def keepout_classes(self, classes, layer: str, pts: list[tuple[float, float]]) -> None:
        for cls in classes:
            self.keepout_class(cls, layer, pts)

    def keepout_path(self, classes, layer: str, pts: list[tuple[float, float]], width: float) -> None:
        """Keep ``classes`` off a band ``width`` wide along a polyline (local coordinates)."""
        h = width / 2
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            L_ = math.hypot(xb - xa, yb - ya) or 1e-9
            ux, uy = (xb - xa) / L_, (yb - ya) / L_
            nx, ny = -uy * h, ux * h
            xa, ya, xb, yb = xa - ux * h, ya - uy * h, xb + ux * h, yb + uy * h
            self.keepout_classes(classes, layer, [(xa + nx, ya + ny), (xb + nx, yb + ny), (xb - nx, yb - ny), (xa - nx, ya - ny)])

    def route_all(self, jobs: list[tuple[str, str]], passes: int = 5,
                  window: tuple[float, float, float, float] | None = None, margin: float | None = None,
                  max_expand: int | None = None) -> list[str]:
        """Route ``jobs`` [(net, class)], ripping everything up and putting the failures first
        when a pass leaves nets unrouted.  Copper that existed before (escapes, drawn links)
        is kept.  Returns the nets still unrouted after the last pass.

        ``window`` (local x0, y0, x1, y1 mm) holds every search inside one module's box, and
        ``margin`` each net's inside its own pads' box grown by that much; ``max_expand`` caps
        each search.  None of them outlives the call."""
        try:
            self._route_limits = (window, margin, max_expand)
            self._apply_limits()
            return self._route_all(jobs, passes)
        finally:
            self._route_limits = (None, None, None)
            self._apply_limits()

    def _apply_limits(self) -> None:
        window, margin, max_expand = getattr(self, "_route_limits", (None, None, None))
        R = self.router
        if window is None:
            R.window = None
        else:
            x0, y0 = R.to_idx(*self.g(window[0], window[1]))
            x1, y1 = R.to_idx(*self.g(window[2], window[3]))
            R.window = (x0, y0, x1 + 1, y1 + 1)
        R.margin, R.route_expand = margin, max_expand

    def _route_all(self, jobs: list[tuple[str, str]], passes: int) -> list[str]:
        import os
        from .timing import stage
        keep = {t.m_Uuid.AsString() for t in self.board.GetTracks()}
        order = list(jobs)
        failed: list[str] = []
        prev_failed: list[str] = []
        reasons: dict[str, str] = {}
        classes = dict(jobs)
        for k in range(passes):
            failed = []
            for net, cls in order:
                with stage(f"route: {net}", quiet_below=2.0):
                    res = self.router.route_net(self.n(net), cls)
                if not res.ok:
                    failed.append(net)
                    reasons[net] = res.reason
            if not failed or k == passes - 1:
                break
            if k > 0 and set(failed) == set(prev_failed):
                # the same failures as the last pass: the next order (failures first, the rest as
                # before) would be this pass's order again, and the router is deterministic, so
                # another pass can only repeat this one.  (A pass that fails as many nets but
                # different ones changes the order, and has routed everything before: keep going.)
                break
            prev_failed = list(failed)
            for t in list(self.board.GetTracks()):
                if t.m_Uuid.AsString() not in keep:
                    self.board.Remove(t)
            self._rebuild_router()
            self._apply_limits()
            order = [j for j in order if j[0] in failed] + [j for j in order if j[0] not in failed]
        for net in failed:
            self.report.append(f"   {net}: {reasons[net]} (after {k + 1} pass{'es' if k else ''})")
            if os.environ.get("PCBGEN_DEBUG"):
                self._debug_pads(net, classes[net])
        for net in failed:
            self.report.append(f"ROUTE FAIL {net}")
        if os.environ.get("PCBGEN_DEBUG"):
            self.dump_raster(pathlib.Path(os.environ["PCBGEN_DEBUG"]) / f"{self.name}_raster.png")
            self.dump_raster(pathlib.Path(os.environ["PCBGEN_DEBUG"]) / f"{self.name}_raster_neck.png", "neck")
        return failed

    def dump_raster(self, path: pathlib.Path, cls: str = "rf") -> None:
        """Debug picture of what the router sees on F.Cu for a class: black = blocked."""
        import numpy as np
        from PIL import Image
        nc = self.router.classes[cls]
        r = round(nc.width / 2 + nc.clearance, 4)
        a = self.router.dil[(0, r)]
        img = np.full(a.shape + (3,), 255, np.uint8)
        img[a == -1] = (0, 0, 0)
        img[a > 0] = (120, 160, 220)
        img[self.router.track_ko[0]] = (200, 80, 80)
        Image.fromarray(img).resize((a.shape[1] * 2, a.shape[0] * 2), Image.NEAREST).save(path)

    def _debug_pads(self, net: str, cls: str) -> None:
        full = self.n(net)
        # flood fill from each pad with the router's own free-cell rule (neck inside the zone)
        from collections import deque
        R = self.router
        nc = R.classes[cls]
        code0 = R.net_codes[full]
        pads0 = R._pads_of(full)
        necks = R._neck_cells(pads0, nc)
        r = round(nc.width / 2 + nc.clearance, 4)
        nk = R.classes["neck"]
        rn = round(nk.width / 2 + nk.clearance, 4)
        for pad in pads0:
            cells = R._pad_cells(pad)
            seen = set(cells)
            q = deque(cells)
            while q and len(seen) < 200000:
                l, ix, iy = q.popleft()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    jx, jy = ix + dx, iy + dy
                    if (l, jx, jy) in seen or not (0 <= jx < R.nx and 0 <= jy < R.ny) or l not in nc.layers:
                        continue
                    rr = rn if (jx, jy) in necks else r
                    v = R.dil[(l, rr)][jy, jx]
                    if (v == 0 or v == code0) and not R.track_ko[l][jy, jx]:
                        seen.add((l, jx, jy))
                        q.append((l, jx, jy))
            xs = [c[1] for c in seen]
            ys = [c[2] for c in seen]
            if len(seen) < 500:
                cx_, cy_ = max(xs), max(ys)
                for jy in range(cy_ - 3, cy_ + 6):
                    self.report.append("   row %.2f: " % (R.y0 + jy * R.grid - self.oy) + " ".join(
                        "%3d" % R.dil[(0, rn)][jy, jx] for jx in range(cx_ - 8, cx_ + 8)))
                self.report.append("   cols: " + " ".join("%.1f" % (R.x0 + jx * R.grid - self.ox) for jx in range(cx_ - 8, cx_ + 8)))
            self.report.append(f"FLOOD {net} from {pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}: {len(seen)} cells, "
                               f"x {R.x0 + min(xs) * R.grid - self.ox:.1f}..{R.x0 + max(xs) * R.grid - self.ox:.1f}, "
                               f"y {R.y0 + min(ys) * R.grid - self.oy:.1f}..{R.y0 + max(ys) * R.grid - self.oy:.1f}")
        code = self.router.net_codes[full]
        codes = {v: k.rsplit("/", 1)[-1] for k, v in self.router.net_codes.items()}
        nk = self.router.classes["neck"]
        rn = round(nk.width / 2 + nk.clearance, 4)
        for pad in self.router._pads_of(full):
            c = pad.GetPosition()
            ix, iy = self.router.to_idx(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y))
            arr = self.router.dil[(0, rn)]
            lines = [f"DEBUG {net} pad {pad.GetParentFootprint().GetReference()}.{pad.GetNumber()} code {code}"]
            for dy in range(-9, 46, 2):
                lines.append("".join("%3d" % arr[iy + dy, ix + dx] for dx in range(-30, 31, 2)))
            seen = sorted({int(v) for v in arr[iy - 9:iy + 46, ix - 30:ix + 31].ravel() if v > 0})
            lines.append(str({v: codes.get(v) for v in seen}))
            self.report.extend(lines)

    def _rebuild_router(self) -> None:
        classes, grid, edge, nclear = self._router_args
        calls = self._ko_calls
        self.start_router(classes, grid, edge, nclear)
        for c in calls:
            if c[0] == "poly":
                self.keepout(c[1], c[2], c[3])
            else:
                self.keepout_class(c[1], c[2], c[3])

    def via(self, net: str, x: float, y: float, dia: float = 0.6, drill: float = 0.3) -> None:
        """Explicit via (local coordinates)."""
        X, Y = self.g(x, y)
        self.router.add_via(self.router.net_codes[self.n(net)], X, Y, dia, drill)

    def draw(self, net: str, layer: str, pts: list[tuple[float, float]], width: float) -> None:
        """Explicit track (local coordinates) for copper that should not be left to the router."""
        code = self.router.net_codes[self.n(net)]
        li = self.layer_idx[layer]
        for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
            X1, Y1 = self.g(x1, y1)
            X2, Y2 = self.g(x2, y2)
            self.router.add_track(code, li, X1, Y1, X2, Y2, width)

    def escape(self, ref: str, plane_nets: set[str], stub_w: float = 0.2, via_d: float = 0.45, via_drill: float = 0.2,
               near: float = 0.55, far: float = 1.35, sig_len: float = 1.3, fan_d1: float = 1.35) -> None:
        """Dog-bone escape for a fine-pitch part: every pin gets a stub straight out of the
        package.  Pins on a plane net end in a via, alternately ``near`` and ``far`` beyond the
        pad end so neighbouring vias clear each other; signal pins get a ``sig_len`` stub the
        router continues from.  Exposed pads get vias inside the pad."""
        fp = self.fps[ref]
        cx, cy = self._centre(ref)
        planes = {self.n(n) for n in plane_nets}
        self.fine_pitch_area(ref)
        sides: dict[tuple[int, int], list] = {}
        self._escape_pins(ref, fp, cx, cy, planes, sides, stub_w, via_d, via_drill, near, far, sig_len, fan_d1)

    def fine_pitch_area(self, ref: str, m: float = 3.0) -> None:
        """Named rule area round a fine-pitch part: the project's custom DRC rules relax
        clearance to the fab minimum inside it (the router necks down over the same reach)."""
        fp = self.fps[ref]
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd).BBox()
        x1, y1 = pcbnew.ToMM(bb.GetLeft()) - m, pcbnew.ToMM(bb.GetTop()) - m
        x2, y2 = pcbnew.ToMM(bb.GetRight()) + m, pcbnew.ToMM(bb.GetBottom()) + m
        za = pcbnew.ZONE(self.board)
        za.SetIsRuleArea(True)
        za.SetDoNotAllowTracks(False)
        za.SetDoNotAllowVias(False)
        za.SetDoNotAllowZoneFills(False)
        za.SetDoNotAllowPads(False)
        za.SetDoNotAllowFootprints(False)
        za.SetZoneName(f"ESC_{ref}")
        za.SetLayerSet(pcbnew.LSET.AllCuMask())
        ol = za.Outline()
        ol.NewOutline()
        for X, Y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
            ol.Append(pcbnew.FromMM(X), pcbnew.FromMM(Y))
        self.board.Add(za)

    def _escape_pins(self, ref, fp, cx, cy, planes, sides, stub_w, via_d, via_drill, near, far, sig_len, fan_d1) -> None:
        for pad in fp.Pads():
            netname = pad.GetNetname()
            px, py = self.pad_xy(ref, pad.GetNumber())
            sz = pad.GetSize()
            w, h = pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)
            if min(w, h) >= 1.2:          # exposed pad (a DFN's is 1.65 wide): thermal vias in the pad
                if netname and netname in planes:
                    code = self.router.net_codes[netname]
                    ex, ey = min(0.6, w / 2 - via_d / 2 - 0.12), min(0.6, h / 2 - via_d / 2 - 0.12)
                    for ddx in (-ex, ex):
                        for ddy in (-ey, ey):
                            X, Y = self.g(px + ddx, py + ddy)
                            self.router.add_via(code, X, Y, via_d, via_drill, extra_ok=False)
                continue
            dx, dy = px - cx, py - cy
            nrm = (1 if dx > 0 else -1, 0) if abs(dx) > abs(dy) else (0, 1 if dy > 0 else -1)
            sides.setdefault(nrm, []).append((pad, px, py, max(w, h) / 2))
        ep_nets = {}
        for pad in fp.Pads():
            sz = pad.GetSize()
            if min(pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)) >= 1.2 and pad.GetNetname():
                ep_nets[pad.GetNetname()] = self.pad_xy(ref, pad.GetNumber())

        def kind(pad) -> str:
            n = pad.GetNetname()
            if not n or n.startswith("unconnected-"):
                return "nc"
            if n in ep_nets:
                return "ep"            # joins the exposed pad of the same net, inward
            return "plane" if n in planes else "sig"

        for nrm, pads in sides.items():
            pads.sort(key=lambda t: (t[1], t[2]))
            kinds = [kind(t[0]) for t in pads]
            tx, ty = -nrm[1], nrm[0]                   # along the side
            pitch = 0.5
            if len(pads) > 1:
                pitch = abs((pads[1][1] - pads[0][1]) * tx + (pads[1][2] - pads[0][2]) * ty)
            used_slots: set[int] = set()
            for i, (pad, px, py, half) in enumerate(pads):
                code = self.router.net_codes.get(pad.GetNetname())
                X0, Y0 = self.g(px, py)
                k_ = kinds[i]
                if k_ == "nc":
                    continue
                if k_ == "ep":
                    ex, ey = self.g(*ep_nets[pad.GetNetname()])
                    # straight in until the stub is over the exposed pad
                    d_in = abs((ex - X0) * nrm[0] + (ey - Y0) * nrm[1]) - 1.0
                    self.router.add_track(code, 0, X0, Y0, X0 - nrm[0] * max(d_in, half), Y0 - nrm[1] * max(d_in, half), stub_w, extra_ok=False)
                    continue
                if k_ == "sig":
                    continue               # fanned out below, all of this side's signals together
                # plane pin: put the via over a neighbouring slot no signal needs, else straight out far
                slot = 0
                for cand in (-1, 1):
                    j = i + cand
                    if 0 <= j < len(pads) and kinds[j] in ("nc", "ep") and j not in used_slots:
                        slot = cand
                        break
                if slot == 0:
                    for cand in (-1, 1):
                        j = i + cand
                        if (j < 0 or j >= len(pads)) and (i + cand) not in used_slots:
                            slot = cand          # off the end of the row: the package corner
                            break
                used_slots.add(i + slot)
                d = half + via_d / 2 + near
                if slot == 0:
                    d = half + via_d / 2 + far
                Xm, Ym = X0 + nrm[0] * (half + 0.15), Y0 + nrm[1] * (half + 0.15)
                # lateral step to the chosen neighbour's slot (or one pitch past the row end)
                if slot:
                    j = i + slot
                    if 0 <= j < len(pads):
                        sx, sy = pads[j][1] - px, pads[j][2] - py
                    else:
                        o = pads[i - slot]
                        sx, sy = px - o[1], py - o[2]
                else:
                    sx = sy = 0.0
                X1 = X0 + nrm[0] * d + sx
                Y1 = Y0 + nrm[1] * d + sy
                self.router.add_track(code, 0, X0, Y0, Xm, Ym, stub_w, extra_ok=False)
                self.router.add_track(code, 0, Xm, Ym, X1, Y1, stub_w, extra_ok=False)
                self.router.add_via(code, X1, Y1, via_d, via_drill, extra_ok=False)
            # signal fan-out: straight out past the via row, 45 deg to a 1.0 mm pitch, straight out
            sig = [(t, pad, px, py, half) for t, (pad, px, py, half) in
                   ((px_ * tx + py_ * ty, e) for e in pads for (px_, py_) in [(e[1], e[2])]) if kind(pad) == "sig"]
            sig.sort(key=lambda e: e[0])
            if sig:
                fan_pitch = 1.0
                ts = [e[0] for e in sig]
                # spread clusters apart to fan_pitch, keeping each cluster centred where it was
                tgt = list(ts)
                for _ in range(len(tgt)):
                    moved = False
                    for i_ in range(1, len(tgt)):
                        if tgt[i_] - tgt[i_ - 1] < fan_pitch - 1e-6:
                            push = (fan_pitch - (tgt[i_] - tgt[i_ - 1])) / 2
                            tgt[i_ - 1] -= push
                            tgt[i_] += push
                            moved = True
                    if not moved:
                        break
                d1 = sig[0][4] + fan_d1
                spread = max(abs(a_ - b_) for a_, b_ in zip(tgt, ts))
                d2 = d1 + spread + 0.6
                for (t0, pad, px, py, half), t1 in zip(sig, tgt):
                    code = self.router.net_codes[pad.GetNetname()]
                    X0, Y0 = self.g(px, py)
                    dt = t1 - t0
                    pA = (X0 + nrm[0] * d1, Y0 + nrm[1] * d1)
                    pB = (pA[0] + nrm[0] * abs(dt) + tx * dt, pA[1] + nrm[1] * abs(dt) + ty * dt)
                    pC = (X0 + nrm[0] * d2 + tx * dt, Y0 + nrm[1] * d2 + ty * dt)
                    pts = [(X0, Y0), pA, pB, pC]
                    for (xa, ya), (xb, yb) in zip(pts[:-1], pts[1:]):
                        self.router.add_track(code, 0, xa, ya, xb, yb, stub_w, extra_ok=False)

    def route(self, net: str, cls: str) -> bool:
        res = self.router.route_net(self.n(net), cls)
        if not res.ok:
            self.report.append(f"ROUTE FAIL {net}: {res.reason}")
        return res.ok

    def fanout(self, net: str, cls: str = "stub", max_dist: float = 2.5, skip: set[str] | None = None,
               tht: bool = False, region: list[tuple[float, float]] | None = None,
               only: set[str] | None = None) -> list[tuple[float, float]]:
        """Drop every SMD pad of ``net`` to its plane through an adjacent via; returns via positions.

        ``only`` restricts it to those parts: a pad fanned out that way (before the routing, to
        claim its via spot first) is skipped by every later fan-out of the net."""
        net = self.n(net)
        pads_before = {f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}"
                       for p in self.router._pads_of(net)} if only else set()
        failed = self.router.fanout_to_plane(net, cls, max_dist=max_dist, skip_refs=skip or set(), skip_tht=not tht,
                                             region=self.poly(region) if region else None,
                                             only_refs=only, skip_pads=self._fanned)
        if only:
            self._fanned |= {k for k in pads_before if k.split(".", 1)[0] in only} - set(failed)
        for f in failed:
            self.report.append(f"FANOUT FAIL {net}: {f}")
            self._fanout_fail.append(tuple(f.split(".", 1)))
        out = []
        for t in self.board.GetTracks():
            if t.GetClass() == "PCB_VIA" and t.GetNetname() == net:
                p = (t.GetPosition().x, t.GetPosition().y)
                out.append((pcbnew.ToMM(p[0]) - self.ox, pcbnew.ToMM(p[1]) - self.oy))
        # through-hole pads of the net also reach every plane (unless they were given their own via)
        if not tht:
            for fp in self.board.GetFootprints():
                for p in fp.Pads():
                    if p.GetNetname() == net and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                        c = p.GetPosition()
                        out.append((pcbnew.ToMM(c.x) - self.ox, pcbnew.ToMM(c.y) - self.oy))
        return out

    # ------------------------------------------------------------------ copper
    def secure_pours(self, stage, rounds: int = 5, classes: tuple[str, ...] = ("sig", "rf", "rf_hv"),
                     margin: float = 0.5, pad_margin: float = 0.6) -> None:
        """Run ``stage`` (the signal routing, then the supply fan-outs; it returns the nets it
        could not route) until every net is routed, every supply pad has its via and no pour
        is cut into pieces.

        Each round fills the board's pours in place and looks for an orphan island: a piece of
        a pour that holds a pad or via of its net, is not the pour's main piece, and has no via
        or through-hole pad landing in the main piece of another pour of the same net.  The
        routed classes are then kept out of each orphan's box (plus ``margin``) on its layer,
        and off every layer round each pad whose fan-out found no via spot (plus
        ``pad_margin``); the routing is ripped up back to the fixed copper and the stage runs
        again.  A round scores 3 per unrouted net and 1 per orphan or missing via; if the last
        round is not the best one, the best one is rebuilt."""
        from .timing import stage as timed
        keep = {t.m_Uuid.AsString() for t in self.board.GetTracks()}
        base = list(self._ko_calls)
        extra: list = []
        best = (1 << 30, 0, -1)          # (score, len(extra) it ran with, round)
        last = -1
        for rnd in range(rounds):
            self._fanout_fail = []
            unrouted = stage() or []
            with timed("pour check"):
                orphans = self._orphan_islands()
            fails = list(self._fanout_fail)
            last = rnd
            score = 3 * len(unrouted) + len(orphans) + len(fails)
            tag = f"POUR round {rnd + 1} (score {score})"
            for net in unrouted:
                self.report.append(f"{tag}: {net} unrouted")
            for ref, num in fails:
                self.report.append(f"{tag}: no via spot beside {ref}.{num}")
            for layer, net, (x0, y0, x1, y1) in orphans:
                self.report.append(f"{tag}: {net} island on {layer} at "
                                   f"({x0 - self.ox:.1f},{y0 - self.oy:.1f})..({x1 - self.ox:.1f},{y1 - self.oy:.1f})")
            if score < best[0]:
                best = (score, len(extra), rnd)
            elif rnd > 0 and score > best[0]:
                # the keepouts added since the best round made it worse: stop rather than pile
                # more on (the best round is rebuilt below).  An equal round goes on: on the
                # main probe board a 4, 4 was followed by a 2.
                break
            if score == 0 or rnd == rounds - 1 or not (orphans or fails):
                break
            boxes = [(layer, bx, margin) for layer, net, bx in orphans]
            for ref, num in fails:
                bb = next(q for q in self.fps[ref].Pads() if q.GetNumber() == num).GetBoundingBox()
                bx = (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
                boxes += [(layer, bx, pad_margin) for layer in self.layer_idx]
            for layer, (x0, y0, x1, y1), m in boxes:
                box = [(x0 - m - self.ox, y0 - m - self.oy), (x1 + m - self.ox, y0 - m - self.oy),
                       (x1 + m - self.ox, y1 + m - self.oy), (x0 - m - self.ox, y1 + m - self.oy)]
                extra += [("class", cls, layer, box) for cls in classes]
            self._restart(keep, base + extra)
        if best[2] != last:
            self.report.append(f"POUR keeping round {best[2] + 1} (score {best[0]})")
            self._restart(keep, base + extra[:best[1]])
            self._fanout_fail = []
            stage()

    def _restart(self, keep: set[str], ko_calls: list) -> None:
        from .timing import stage as timed
        with timed("router rebuild"):
            self._restart_now(keep, ko_calls)

    def _restart_now(self, keep: set[str], ko_calls: list) -> None:
        """Back to the fixed copper (``keep``), with exactly ``ko_calls`` as the router's keepouts."""
        for z in self.board.Zones():
            z.UnFill()
        for t in list(self.board.GetTracks()):
            if t.m_Uuid.AsString() not in keep:
                self.board.Remove(t)
        self._ko_calls = list(ko_calls)
        self._rebuild_router()

    def _orphan_islands(self) -> list[tuple[str, str, tuple[float, float, float, float]]]:
        self.board.BuildConnectivity()
        zones = [z for z in self.board.Zones() if not z.GetIsRuleArea()]
        pcbnew.ZONE_FILLER(self.board).Fill(zones)
        self.board.BuildConnectivity()
        conn = self.board.GetConnectivity()
        conn.RecalculateRatsnest()
        if conn.GetUnconnectedCount(False) == 0:
            return []                    # KiCad finds every net joined: no island is cut off
        out = []
        items: dict[tuple[int, int], list] = {}
        for t in self.board.GetTracks():
            if t.GetClass() == "PCB_VIA":
                for l in range(pcbnew.F_Cu, pcbnew.B_Cu + 1):
                    items.setdefault((t.GetNetCode(), l), []).append(t.GetPosition())
        for fp in self.board.GetFootprints():
            for pd in fp.Pads():
                for l in self.cu_ids:
                    if pd.IsOnLayer(l):
                        items.setdefault((pd.GetNetCode(), l), []).append(pd.GetPosition())
        # multi-layer items (vias, through-hole pads) of each net: they join pieces across layers
        multi: dict[int, list] = {}
        for t in self.board.GetTracks():
            if t.GetClass() == "PCB_VIA":
                multi.setdefault(t.GetNetCode(), []).append(t.GetPosition())
        for fp in self.board.GetFootprints():
            for pd in fp.Pads():
                if pd.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                    multi.setdefault(pd.GetNetCode(), []).append(pd.GetPosition())
        mains = {}
        for z in zones:
            fp_ = z.GetFilledPolysList(z.GetFirstLayer())
            if fp_.OutlineCount():
                mains[z.m_Uuid.AsString()] = max(range(fp_.OutlineCount()), key=lambda i: abs(fp_.Outline(i).Area()))

        def in_other_main(z, pt) -> bool:
            for z2 in zones:
                if z2 is z or z2.GetNetCode() != z.GetNetCode() or z2.GetFirstLayer() == z.GetFirstLayer():
                    continue
                k = mains.get(z2.m_Uuid.AsString())
                if k is not None and z2.GetFilledPolysList(z2.GetFirstLayer()).Contains(pt, k):
                    return True
            return False

        for z in zones:
            l = z.GetFirstLayer()
            fp_ = z.GetFilledPolysList(l)
            n = fp_.OutlineCount()
            if n < 2:
                continue
            main = mains[z.m_Uuid.AsString()]
            pts = items.get((z.GetNetCode(), l), [])
            for i in range(n):
                if i == main:
                    continue
                if any(fp_.Contains(pt, i) for pt in multi.get(z.GetNetCode(), []) if in_other_main(z, pt)):
                    continue
                if any(fp_.Contains(pt, i) for pt in pts):
                    bb = fp_.Outline(i).BBox()
                    out.append((self.board.GetLayerName(l), z.GetNetname(),
                                (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                                 pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))))
        return out

    def zone(self, layer: str, net: str | None, pts: list[tuple[float, float]], **kw) -> pcbnew.ZONE:
        lid = self.cu_ids[self.layer_idx[layer]]
        return B.zone(self.board, lid, self.nets[self.n(net)] if net else None, self.poly(pts), **kw)

    def solid_pads(self, refs: set[str]) -> None:
        """Join these parts' pads solidly to their pours, past the pours' thermal reliefs."""
        for ref in sorted(refs):
            for pad in self.fps[ref].Pads():
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

    def straight_spokes(self, ref: str) -> None:
        """Turn a part's thermal spokes square to its rows: a round pad's are diagonal by default, and in
        a 2.54 mm header those end in the gaps between its pads instead of in the pour."""
        for pad in self.fps[ref].Pads():
            pad.SetThermalSpokeAngleDegrees(0)

    def rule_area(self, layer: str, pts: list[tuple[float, float]], name: str = "") -> pcbnew.ZONE:
        lid = self.cu_ids[self.layer_idx[layer]]
        return B.zone(self.board, lid, None, self.poly(pts), keepout=True, name=name)

    def power_islands(self, layer: str, region: list[tuple[float, float]], rails: dict[str, list[tuple[float, float]]],
                      gap: float = 0.8, keepouts: list[list[tuple[float, float]]] | None = None) -> None:
        parts = partition(region, {self.n(k): v for k, v in rails.items()}, gap=gap, keepouts=keepouts)
        polys = [(r, p) for r, ps in parts.items() for p in ps]
        # smaller islands fill first so an island enclosed by another still gets copper
        polys.sort(key=lambda rp: _area(rp[1]))
        for k, (rail, p) in enumerate(polys):
            self.zone(layer, rail, p, priority=len(polys) - k + 10, clearance=0.4, min_width=0.3, name=f"{rail}_{layer}")
        for rail, ps in parts.items():
            if not ps:
                self.report.append(f"ISLAND MISSING {rail} on {layer}")

    def fence(self, net: str, path: list[tuple[float, float]], pitch: float = 1.5, dia: float = 0.6, drill: float = 0.3,
              clearance: float = 0.25) -> int:
        """Ground vias every ``pitch`` mm along a polyline (local coordinates), where they fit."""
        n = 0
        netc = self.router.net_codes[self.n(net)]
        # the "stitch" class's via radius: other nets' copper is inflated by their own class
        # clearance in that raster, so a fence via keeps the RF lines' 0.3 mm too
        st = self.router.classes.get("stitch")
        rv = round(st.via_dia / 2 + st.clearance, 4) if st else min(
            (r for r in self.router.radii if r >= dia / 2 + clearance - 1e-6), default=max(self.router.radii))
        for (x1, y1), (x2, y2) in zip(path[:-1], path[1:]):
            L = math.hypot(x2 - x1, y2 - y1)
            k = max(1, int(L / pitch))
            for i in range(k + 1):
                x, y = self.g(x1 + (x2 - x1) * i / k, y1 + (y2 - y1) * i / k)
                ix, iy = self.router.to_idx(x, y)
                if self.router._via_free(ix, iy, rv, netc) and self.router.hole_ok(x, y, drill):
                    self.router.add_via(netc, x, y, dia, drill)
                    n += 1
        return n

    def stitch(self, net: str, region: list[tuple[float, float]], pitch: float = 4.0) -> int:
        st = self.router.classes.get("stitch")
        return B.stitch(self.board, self.router, self.n(net), self.poly(region), pitch,
                        dia=st.via_dia if st else 0.6, drill=st.via_drill if st else 0.3,
                        clearance=st.clearance if st else 0.25)

    # ------------------------------------------------------------------ labels
    # Texts are created where they are asked for and placed for real by tidy_silk(), which
    # walks each one along its own candidate list until DRC has nothing to say about it.
    def text(self, s: str, x: float, y: float, size: float = 1.0, layer: str = "F.SilkS", angle: float = 0.0,
             justify: str = "center", bold: bool = False, reach: float = 4.0) -> None:
        from .silk import spiral
        lid = {"F.SilkS": pcbnew.F_SilkS, "B.SilkS": pcbnew.B_SilkS, "F.Fab": pcbnew.F_Fab}[layer]
        X, Y = self.g(x, y)
        t = B.text(self.board, s, X, Y, size, lid, angle, justify, bold)
        if lid in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            sizes = tuple(v for v in (size, 0.8, 0.7, 0.6) if v <= size + 1e-9) or (0.6,)
            self._texts.append((t, "B" if lid == pcbnew.B_SilkS else "F", spiral(X, Y, reach), sizes))

    def label_pins(self, ref: str, labels: dict[str, str], size: float = 0.7,
                   hint: tuple[float, float] = (0.0, -1.0), reach: float = 5.0) -> None:
        """A function label beside each listed pin of a connector, outside its body.

        Each label reads away from its pin along the outward direction: across the rows
        for a two-row header (odd row one way, even row the other), along ``hint`` for a
        single row or a square array."""
        from .silk import ray, spiral
        fp = self.fps[ref]
        pads = {p.GetNumber(): p for p in fp.Pads() if p.GetNumber()}
        xs = [pcbnew.ToMM(p.GetPosition().x) for p in pads.values()]
        ys = [pcbnew.ToMM(p.GetPosition().y) for p in pads.values()]
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        nx, ny = len({round(v, 2) for v in xs}), len({round(v, 2) for v in ys})
        side = "B" if fp.IsFlipped() else "F"
        lid = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        for num, s in labels.items():
            p = pads[num]
            px, py = pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)
            if ny == 2 and nx > 2:
                ux, uy = 0.0, (1.0 if py > cy else -1.0)
            elif nx == 2 and ny > 2:
                ux, uy = (1.0 if px > cx else -1.0), 0.0
            elif abs(hint[0]) >= abs(hint[1]):
                ux, uy = (math.copysign(1.0, px - cx) if abs(px - cx) > 0.01 else math.copysign(1.0, hint[0])), 0.0
            else:
                ux, uy = 0.0, (math.copysign(1.0, py - cy) if abs(py - cy) > 0.01 else math.copysign(1.0, hint[1]))
            # reading away from the pin: rotated text across the rows, level text along them;
            # a label narrower than the pin pitch stays level, centred over its pin
            others = [math.hypot(pcbnew.ToMM(q.GetPosition().x) - px, pcbnew.ToMM(q.GetPosition().y) - py)
                      for q in pads.values() if q is not p]
            pitch = min([d for d in others if d > 0.01], default=10.0)
            fit = (pitch - 0.4) / (len(s) * 0.8)       # largest level text that fits the pitch
            sizes = tuple(v for v in (size, 0.7, 0.6) if v <= size + 1e-9)
            if uy and fit >= 0.6:
                angle, just = 0.0, "center"
                sizes = tuple(v for v in sizes if v <= fit) or (0.6,)
            elif uy:
                angle, just = 90.0, ("left" if uy < 0 else "right")
            else:
                angle, just = 0.0, ("right" if ux < 0 else "left")
            if side == "B":
                just = {"left": "right", "right": "left", "center": "center"}[just]
            half = pcbnew.ToMM(p.GetBoundingBox().GetWidth() if ux else p.GetBoundingBox().GetHeight()) / 2
            t = B.text(self.board, s, px, py, size, lid, angle, just)
            # walk out past the part's own body (a terminal block's reaches well behind its pins)
            cb = fp.GetCourtyard(pcbnew.B_CrtYd if side == "B" else pcbnew.F_CrtYd).BBox()
            if cb.GetWidth() > 0:
                edge = {(1.0, 0.0): pcbnew.ToMM(cb.GetRight()) - px, (-1.0, 0.0): px - pcbnew.ToMM(cb.GetLeft()),
                        (0.0, 1.0): pcbnew.ToMM(cb.GetBottom()) - py, (0.0, -1.0): py - pcbnew.ToMM(cb.GetTop())}[(ux, uy)]
            else:
                edge = half
            d1 = max(half, edge) + reach
            far = max(half, edge) + 1.2
            cands = ray(px, py, ux, uy, half + 0.3, d1) + spiral(px + ux * far, py + uy * far, 2.0)
            self._texts.append((t, side, cands, sizes))

    def label_part(self, ref: str, s: str, size: float = 0.8) -> None:
        """A function label beside a part (a connector's signal name), tried around its body."""
        from .silk import _ref_cands
        fp = self.fps[ref]
        side = "B" if fp.IsFlipped() else "F"
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if side == "B" else pcbnew.F_CrtYd).BBox()
        x0, y0, x1, y1 = (pcbnew.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()))
        t = B.text(self.board, s, (x0 + x1) / 2, (y0 + y1) / 2, size, pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS)
        self._texts.append((t, side, _ref_cands(x0, y0, x1, y1), tuple(v for v in (size, 0.7, 0.6) if v <= size + 1e-9)))

    def line(self, pts: list[tuple[float, float]], width: float = 0.15, layer: int = pcbnew.F_SilkS) -> None:
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            sh = pcbnew.PCB_SHAPE(self.board)
            sh.SetShape(pcbnew.SHAPE_T_SEGMENT)
            sh.SetLayer(layer)
            sh.SetStart(pcbnew.VECTOR2I(*(pcbnew.FromMM(v) for v in self.g(x1, y1))))
            sh.SetEnd(pcbnew.VECTOR2I(*(pcbnew.FromMM(v) for v in self.g(x2, y2))))
            sh.SetWidth(pcbnew.FromMM(width))
            self.board.Add(sh)

    def tidy_silk(self, fab_refs: set[str] = frozenset()) -> None:
        from .silk import SilkPlacer
        sp = SilkPlacer(self.board, self.outline)
        if sp.drop_offboard_silk():
            sp = SilkPlacer(self.board, self.outline)
        for t, side, cands, sizes in self._texts:
            sp.place_text(t, side, cands, sizes)
        sp.place_refs(fab_refs)
        self.report += sp.report

    def prune_dangling(self) -> int:
        """Remove track segments with a free end (fan-out tails past where a route joined),
        repeating until none is left.  Uses KiCad's own connectivity, the test DRC runs, with the
        pours filled as DRC fills them: a stub that ends in a pour (an escape stub stopping short of
        an exposed pad) is joined, not dangling.  After secure_pours rebuilds a round the pours are
        unfilled, and without this the AFE's LT3042 ground stubs were pruned off their pads."""
        removed = 0
        zones = [z for z in self.board.Zones() if not z.GetIsRuleArea()]
        pcbnew.ZONE_FILLER(self.board).Fill(zones)
        for _ in range(50):
            self.board.BuildConnectivity()
            conn = self.board.GetConnectivity()
            gone = [t for t in self.board.GetTracks()
                    if t.GetClass() == "PCB_TRACK" and conn.TestTrackEndpointDangling(t, False)]
            if not gone:
                break
            for t in gone:
                self.board.Remove(t)
            removed += len(gone)
        return removed

    # ------------------------------------------------------------------ finish
    def fill_and_save(self, path: pathlib.Path) -> None:
        """Save, reload with the project (so the net classes apply), then fill the zones."""
        from .timing import stage
        with stage("fill and save"):
            self._fill_and_save(path)

    def _fill_and_save(self, path: pathlib.Path) -> None:
        # mounting holes are holes and net ties are copper: neither has a body to model
        custom_3d = B.CUSTOM_FP_DIR.parent / "NMR_Custom.3dshapes" if B.CUSTOM_FP_DIR else None
        self.report += B.model_report(self.board, custom_3d, no_model=("H", "L_GBOT_", "L_GTOP_"))
        pcbnew.SaveBoard(str(path), self.board)
        b = pcbnew.LoadBoard(str(path))
        pcbnew.ZONE_FILLER(b).Fill(b.Zones())
        pcbnew.SaveBoard(str(path), b)


def _area(p: list[tuple[float, float]]) -> float:
    return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p)))) / 2
