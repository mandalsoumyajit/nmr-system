"""v1 bring-up: label the photo of the 2026-12-20 set-up (IMG_1997) with numbered callouts, and blur the
name tape on the bench supply.  PIL cannot read the phone's HEIC, so convert it first (Windows' HEIF
decoder via PowerShell/WIC, or any converter) and pass the PNG/JPG, full resolution or not: the
callout positions are fractions of the frame.  The unlabelled photo is not filed (the name tape).
Usage: label_setup_photo.py <IMG_1997.png>   Writes 2026-12-20_summary/nmr_setup_labelled.jpg."""
import sys
import pathlib

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = pathlib.Path(__file__).resolve().parent.parent / "2026-12-20_summary"
OUT.mkdir(exist_ok=True)
src = Image.open(sys.argv[1]).convert("RGB")
W = 2400
k_full = W / src.width
img = src.resize((W, round(src.height * k_full)), Image.LANCZOS)
k = W / 1428  # anchors below are in the 1428-wide preview's pixels


def P(x, y):
    return round(x * k), round(y * k)


# blur the name tape on the bench supply (a third party's name)
x0, y0 = P(815, 132)
x1, y1 = P(985, 170)
img.paste(img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(14)), (x0, y0))

F = "C:/Windows/Fonts/"
f_head = ImageFont.truetype(F + "segoeuib.ttf", 40)
f_body = ImageFont.truetype(F + "segoeui.ttf", 31)
f_num = ImageFont.truetype(F + "segoeuib.ttf", 34)
BLUE, INK, INK2 = (37, 125, 224), (25, 25, 25), (85, 85, 85)

# (number, title, detail, anchor in preview px, label top-left in preview px)
LABELS = [
    (1, "Analog Discovery 3", "pulse sequencer, RF source, digitizer", (215, 500), (20, 268)),
    (2, "AFE transceiver board", "custom PCB: TX driver, T/R switch, receiver", (560, 575), (330, 800)),
    (3, "Probe board", "tuned & matched RF coil", (870, 610), (690, 680)),
    (4, "0.41 T permanent magnet", "3D-printed holder; protons at 17.46 MHz", (1010, 600), (980, 455)),
    (5, "Sample: tap water", "in a 5 mm NMR tube", (1330, 650), (1050, 760)),
    (6, "Li-ion packs", "\u00b112 V for the AFE", (880, 70), (1000, 14)),
    (7, "50 \u03a9 feed-through", "on the scope input", (262, 676), (20, 905)),
]

ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
d = ImageDraw.Draw(ov)
boxes = []
for n, head, body, (ax, ay), (lx, ly) in LABELS:
    lx, ly = P(lx, ly)
    pad, r_num = 20, 27
    tw = max(d.textlength(head, font=f_head), d.textlength(body, font=f_body))
    bw, bh = int(tw + 2 * pad + 2 * r_num + 16), 108
    boxes.append((n, head, body, P(ax, ay), (lx, ly, lx + bw, ly + bh), pad, r_num))
# leader lines first, under the boxes
for n, head, body, (ax, ay), (bx0, by0, bx1, by1), pad, r_num in boxes:
    cx = min(max(ax, bx0 + 30), bx1 - 30)
    cy = by1 if ay > by1 else (by0 if ay < by0 else (by0 + by1) // 2)
    if by0 <= ay <= by1:
        cx = bx1 if ax > bx1 else bx0
    d.line([(cx, cy), (ax, ay)], fill=(255, 255, 255, 255), width=7)
    d.line([(cx, cy), (ax, ay)], fill=BLUE + (255,), width=3)
    d.ellipse([ax - 11, ay - 11, ax + 11, ay + 11], fill=(255, 255, 255, 255))
    d.ellipse([ax - 7, ay - 7, ax + 7, ay + 7], fill=BLUE + (255,))
for n, head, body, (ax, ay), (bx0, by0, bx1, by1), pad, r_num in boxes:
    d.rounded_rectangle([bx0 + 4, by0 + 6, bx1 + 4, by1 + 6], 16, fill=(0, 0, 0, 70))
    d.rounded_rectangle([bx0, by0, bx1, by1], 16, fill=(255, 255, 255, 240))
    cx, cy = bx0 + pad + r_num, (by0 + by1) // 2
    d.ellipse([cx - r_num, cy - r_num, cx + r_num, cy + r_num], fill=BLUE + (255,))
    d.text((cx, cy - 2), str(n), font=f_num, fill=(255, 255, 255), anchor="mm")
    tx = cx + r_num + 16
    d.text((tx, by0 + 10), head, font=f_head, fill=INK)
    d.text((tx, by0 + 58), body, font=f_body, fill=INK2)

out = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
out.save(OUT / "nmr_setup_labelled.jpg", quality=90)
print(OUT / "nmr_setup_labelled.jpg", out.size)
