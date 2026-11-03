"""Render a board to PNG for review: 2D plot per layer set, and the 3D view.

    python -m pcbgen.render <board.kicad_pcb> <out_prefix> [dpi]

Uses kicad-cli (PDF plot cropped to the board area, rasterised with pdftoppm)
and ``kicad-cli pcb render`` for the 3D views.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

KICAD_CLI = __import__("os").environ.get("ProgramFiles", "/") + "/KiCad/10.0/bin/kicad-cli.exe"

VIEWS = {
    "top": "F.Cu,F.SilkS,F.Fab,Edge.Cuts",
    "bottom": "B.Cu,B.SilkS,B.Fab,Edge.Cuts",
    "inner": "In1.Cu,In2.Cu,Edge.Cuts",          # a six-layer board passes its own views (VIEWS6)
    "all": "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,Edge.Cuts",
    "silk": "F.SilkS,F.Mask,Edge.Cuts",
}
VIEWS6 = {**VIEWS, "inner": "In1.Cu,In4.Cu,Edge.Cuts", "signal": "In2.Cu,In3.Cu,Edge.Cuts",
          "all": "F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu,F.SilkS,Edge.Cuts"}


def plot(pcb: pathlib.Path, prefix: pathlib.Path, dpi: int = 300, views=VIEWS) -> list[pathlib.Path]:
    out = []
    for name, layers in views.items():
        pdf = prefix.with_name(f"{prefix.name}_{name}.pdf")
        subprocess.run([KICAD_CLI, "pcb", "export", "pdf", "-l", layers, "--mode-single", "--bg-color", "#ffffff",
                        "-o", str(pdf), str(pcb)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        png = prefix.with_name(f"{prefix.name}_{name}")
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", str(pdf), str(png)], check=True)
        pdf.unlink()
        # crop the A4 page to the drawing
        from PIL import Image, ImageOps
        im = Image.open(png.with_suffix(".png")).convert("RGB")
        bbox = ImageOps.invert(im).getbbox()
        if bbox:
            pad = 20
            im = im.crop((max(0, bbox[0] - pad), max(0, bbox[1] - pad), bbox[2] + pad, bbox[3] + pad))
        im.save(png.with_suffix(".png"))
        out.append(png.with_suffix(".png"))
    return out


def render3d(pcb: pathlib.Path, prefix: pathlib.Path, w: int = 1600, h: int = 1100) -> list[pathlib.Path]:
    out = []
    for side, extra in [("top", []), ("bottom", []), ("iso", ["--rotate", "-45,0,-30"])]:
        png = prefix.with_name(f"{prefix.name}_3d_{side}.png")
        args = [KICAD_CLI, "pcb", "render", "--side", "top" if side == "iso" else side, "-w", str(w), "-h", str(h),
                "--quality", "high", "--floor", "--perspective", "-o", str(png)] + extra + [str(pcb)]
        subprocess.run(args, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out.append(png)
    return out


if __name__ == "__main__":
    pcb = pathlib.Path(sys.argv[1])
    prefix = pathlib.Path(sys.argv[2])
    dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    for p in plot(pcb, prefix, dpi):
        print(p)


def zoom(pcb: pathlib.Path, out: pathlib.Path, layers: str, x0: float, y0: float, x1: float, y1: float, dpi: int = 1000) -> pathlib.Path:
    """Render a window of the board (absolute board mm; the PDF plots the board 1:1 on the page)."""
    pdf = out.with_suffix(".pdf")
    subprocess.run([KICAD_CLI, "pcb", "export", "pdf", "-l", layers, "--mode-single", "--bg-color", "#ffffff",
                    "-o", str(pdf), str(pcb)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    k = dpi / 25.4
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", "-x", str(int(x0 * k)), "-y", str(int(y0 * k)),
                    "-W", str(int((x1 - x0) * k)), "-H", str(int((y1 - y0) * k)), str(pdf), str(out.with_suffix(""))], check=True)
    pdf.unlink()
    return out


def without_zones(pcb: pathlib.Path, out: pathlib.Path) -> pathlib.Path:
    """A copy of the board with the zones removed and fab text hidden, to see the routing."""
    import pcbnew
    b = pcbnew.LoadBoard(str(pcb))
    for z in list(b.Zones()):
        b.Remove(z)
    pcbnew.SaveBoard(str(out), b)
    return out
