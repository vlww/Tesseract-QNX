#!/usr/bin/env python3
"""Generate the carton labels used by the linecheck demo.

Each label is what a camera above a pharmaceutical packaging line would see:
a printed carton label with the product, the batch's lot code, its expiry
date and a serial number with a check digit. Most cartons are good; some carry
the print defects that line inspection exists to catch.

Writes demo/labels/*.png and demo/labels/manifest.json (ground truth).
Requires Pillow:  pip install pillow
"""

import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent / "labels"

# The batch being packed. linecheck checks every carton against these values.
BATCH = {
    "product": "AMOXICILLIN 500 mg",
    "lot": "K7Q2291",
    "exp": "2027-08",
}

FONT_DIRS = [
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/TTF",
    "/usr/share/fonts/dejavu",
    "/Library/Fonts",
]


def font(name, size):
    for d in FONT_DIRS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def luhn_digit(digits: str) -> int:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


# (defect, how many, expected verdict, reason shown in the dashboard)
PLAN = [
    ("ok", 16, "PASS", ""),
    ("wrong_lot", 2, "REJECT", "lot does not match batch"),
    ("wrong_exp", 2, "REJECT", "expiry does not match batch"),
    ("bad_serial", 2, "REJECT", "serial check digit invalid"),
    ("smudged", 2, "REJECT", "print unreadable"),
]


def render(idx, defect, rng):
    W, H = 760, 380
    label = Image.new("L", (W, H), 246)
    d = ImageDraw.Draw(label)
    d.rectangle([6, 6, W - 7, H - 7], outline=40, width=3)

    # Fixed artwork (pre-printed on the carton).
    d.text((28, 22), "NORTHWIND PHARMA", font=font("DejaVuSans-Bold.ttf", 30), fill=30)
    d.text((28, 62), BATCH["product"], font=font("DejaVuSans-Bold.ttf", 40), fill=20)
    d.text((28, 112), "21 capsules  |  Rx only", font=font("DejaVuSans.ttf", 22), fill=70)
    d.line([24, 148, W - 24, 148], fill=120, width=2)

    # Decorative 1D barcode on the right (artwork, not decoded by the demo).
    x = 560
    while x < W - 30:
        bw = rng.choice([2, 2, 3, 4, 6])
        d.rectangle([x, 168, x + bw - 1, 300], fill=15)
        x += bw + rng.choice([2, 3, 4])

    # Variable data, printed on the line by a thermal inkjet coder.
    lot = BATCH["lot"]
    exp = BATCH["exp"]
    serial = f"{rng.randrange(10**5, 10**6):06d}"
    check = luhn_digit(serial)
    if defect == "wrong_lot":
        lot = rng.choice(["K7Q2219", "K7O2291", "K7Q2297"])
    elif defect == "wrong_exp":
        exp = rng.choice(["2026-08", "2027-02"])
    elif defect == "bad_serial":
        check = (check + rng.randrange(1, 10)) % 10
    sn = f"{serial}-{check}"

    mono = font("DejaVuSansMono-Bold.ttf", 38)
    ink = rng.randrange(0, 40)
    lines = [f"LOT  {lot}", f"EXP  {exp}", f"SN   {sn}"]
    y = 166
    for line in lines:
        d.text((34 + rng.randrange(-4, 5), y + rng.randrange(-2, 3)), line, font=mono, fill=ink)
        y += 50

    if defect == "smudged":
        # Ink smear across the variable data.
        sm = Image.new("L", (W, H), 0)
        sd = ImageDraw.Draw(sm)
        for _ in range(9):
            cx, cy = rng.randrange(60, 480), rng.randrange(175, 315)
            r = rng.randrange(30, 60)
            sd.ellipse([cx - r, cy - r * 0.6, cx + r, cy + r * 0.6], fill=255)
        sm = sm.filter(ImageFilter.GaussianBlur(14))
        dark = Image.new("L", (W, H), 25)
        label = Image.composite(dark, label, sm)

    # Camera view: label on the conveyor, slightly rotated, a bit of blur and noise.
    bg = Image.new("L", (W + 60, H + 60), 92)
    angle = rng.uniform(-2.0, 2.0)
    rot = label.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=92)
    bg.paste(rot, ((bg.width - rot.width) // 2, (bg.height - rot.height) // 2))
    img = bg.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.9)))
    noise = Image.effect_noise(img.size, rng.uniform(6, 12))
    img = Image.blend(img, noise, 0.06)

    truth = {"lot": lot, "exp": exp, "sn": sn}
    return img, truth


def main():
    rng = random.Random(2026)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    jobs = []
    for defect, count, verdict, reason in PLAN:
        jobs += [(defect, verdict, reason)] * count
    rng.shuffle(jobs)
    manifest = {"batch": BATCH, "labels": []}
    for i, (defect, verdict, reason) in enumerate(jobs, 1):
        img, truth = render(i, defect, rng)
        name = f"carton_{i:02d}.png"
        img.save(OUT / name)
        manifest["labels"].append(
            {"file": name, "defect": defect, "expected": verdict, "reason": reason, "printed": truth}
        )
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(jobs)} labels to {OUT}")


if __name__ == "__main__":
    main()
