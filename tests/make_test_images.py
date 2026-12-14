#!/usr/bin/env python3
"""Render the document images used by tests/run-tests.sh (original text).

Writes tests/images/*.png. The expected OCR output (tests/expected/*.txt) is
produced by running the Linux build over the same images:
    scripts/make-expected.sh
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent / "images"
FONTS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF", "/usr/share/fonts/dejavu"]


def font(name, size):
    for d in FONTS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def page(name, lines, fnt, size=(1400, 900), margin=60, gap=14, angle=0.0, blur=0.0, bg=250):
    img = Image.new("L", size, bg)
    d = ImageDraw.Draw(img)
    y = margin
    for text, f in lines:
        d.text((margin, y), text, font=f or fnt, fill=20)
        y += (f or fnt).size + gap
    if angle:
        img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=bg)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    img.save(OUT / name)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    serif = font("DejaVuSerif.ttf", 30)
    head = font("DejaVuSans-Bold.ttf", 40)
    mono = font("DejaVuSansMono.ttf", 28)
    page("doc_notice.png", [
        ("Line 4 operator notice", head),
        ("", None),
        ("From Monday, every carton on line 4 is inspected by camera", None),
        ("before it reaches the reject gate. The inspection reads the", None),
        ("lot code, the expiry date and the serial number printed on", None),
        ("each label and compares them with the batch record.", None),
        ("", None),
        ("If a carton is rejected, do not put it back on the belt.", None),
        ("Place it in the quarantine bin and call the shift lead.", None),
    ], serif)
    page("doc_manifest.png", [
        ("PALLET MANIFEST  PL-20481", font("DejaVuSansMono-Bold.ttf", 32)),
        ("", None),
        ("CASE   LOT      EXP      QTY", None),
        ("C-001  K7Q2291  2027-08   48", None),
        ("C-002  K7Q2291  2027-08   48", None),
        ("C-003  K7Q2291  2027-08   36", None),
        ("C-004  M2R8810  2028-01   48", None),
        ("", None),
        ("TOTAL CASES 4   UNITS 180", None),
    ], mono, size=(1100, 620), angle=0.8, blur=0.5)
    page("doc_sign.png", [
        ("CAUTION", font("DejaVuSans-Bold.ttf", 96)),
        ("AUTOMATIC GATE", font("DejaVuSans-Bold.ttf", 64)),
        ("Keep hands clear while", font("DejaVuSans.ttf", 44)),
        ("the conveyor is running", font("DejaVuSans.ttf", 44)),
    ], mono, size=(1000, 520), gap=24, bg=235)
    print(f"wrote test images to {OUT}")


if __name__ == "__main__":
    main()
