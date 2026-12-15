#!/usr/bin/env python3
"""Devpost thumbnail and 3:2 gallery images.

    scripts/make-gallery.py thumb OUT.png
    scripts/make-gallery.py gallery FRAMES_DIR OUT_DIR     # frames grabbed from the video
"""
import importlib.util
import os
import sys

import cairocffi as cairo
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mv", os.path.join(HERE, "make-video.py"))
mv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mv)
mv._wrap_colors()


def canvas(w, h):
    g = mv.G.__new__(mv.G)
    g.surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    g.cx = cairo.Context(g.surf)
    g.w, g.h = w, h
    return g


def carton(g, x, base, w=170, h=128, mark="ok", tilt=0.0, label=True):
    """A carton standing on y=base, centred on x."""
    cx = g.cx
    cx.save()
    cx.translate(x, base)
    cx.rotate(tilt)
    g.rect(-w / 2, -h, w, h, "kraft", 1, 4)
    g.rect(-w / 2, -h, w, 12, "ink", 0.13, 0)
    g.rect(-3, -h, 6, 34, "ink", 0.10)                       # tape
    if label:
        lw, lh = w * 0.62, h * 0.42
        g.rect(-lw / 2, -h * 0.62, lw, lh, "label", 1, 3)
        yy = -h * 0.62 + lh / 2
        if mark == "ok":
            g.line([(-14, yy), (-4, yy + 10), (16, yy - 10)], "ink", 6)
        elif mark == "bad":
            g.line([(-12, yy - 12), (12, yy + 12)], "alarm", 6)
            g.line([(12, yy - 12), (-12, yy + 12)], "alarm", 6)
        else:
            for k in range(3):
                g.rect(-lw / 2 + 14, -h * 0.62 + 12 + k * 14, lw * (0.7 - k * 0.15), 6, "ink2", 0.8)
    cx.restore()


def thumb(out, w=1800, h=1200, **_):
    g = canvas(w, h)
    g.fill("ground")
    floor, belt = 1150, 900
    # ---- camera gantry, standing on the floor
    camx = 560
    g.rect(camx - 190, 630, 18, floor - 630, "ink")
    g.rect(camx - 226, floor - 12, 90, 12, "ink")
    g.rect(camx - 190, 630, 230, 18, "ink")
    g.rect(camx - 42, 620, 84, 62, "ink", 1, 6)
    g.rect(camx - 20, 682, 40, 14, "ink")
    # light onto the carton below
    g.poly([(camx - 18, 696), (camx + 18, 696), (camx + 112, belt - 4), (camx - 112, belt - 4)], "label", 0.55)
    # ---- the line
    g.rect(0, floor, w, h - floor, "rule", 0.55)
    for x in range(110, w, 330):                                   # legs and feet
        g.rect(x - 9, belt + 70, 18, floor - belt - 70, "ink2")
        g.rect(x - 26, floor - 10, 52, 10, "ink2")
    g.rect(0, belt + 52, w, 22, "ink2")                            # side rail
    for x in range(10, w + 40, 44):                                 # rollers
        g.circle(x, belt + 30, 15, "belt")
        g.circle(x, belt + 30, 5, "rule")
    g.rect(0, belt, w, 16, "belt")                                  # belt
    # ---- cartons
    xs = [camx - 360, camx, camx + 360, camx + 720, camx + 1080, camx + 1440]
    marks = ["plain", "plain", "ok", "bad", "ok", "ok"]
    for x, m in zip(xs, marks):
        carton(g, x, belt, mark=m)
    # OCR brackets on the label under the camera
    lw, lh = 170 * 0.62, 128 * 0.42
    bx0, by0 = camx - lw / 2 - 10, belt - 128 * 0.62 - 10
    bx1, by1 = camx + lw / 2 + 10, belt - 128 * 0.62 + lh + 10
    for cx_, cy_, dx, dy in ((bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)):
        g.line([(cx_ + dx * 18, cy_), (cx_, cy_), (cx_, cy_ + dy * 18)], "caution", 5)
    g.rect(bx0 - 6, (by0 + by1) / 2 - 2, bx1 - bx0 + 12, 4, "caution")    # scan line
    # ---- title, centred
    size = 220
    l1, l2 = "Tesseract", "for QNX"
    f = mv.pfont(size, 800, 110)
    b1, b2 = 290, 520
    g.text(l1, w / 2, b1, size, "ink", 800, 110, anchor="m")
    g.text(l2, w / 2, b2, size, "ink", 800, 110, anchor="m")
    top = b1 + f.getbbox("T", anchor="ls")[1]
    half = max(f.getlength(l1), f.getlength(l2)) / 2
    pad, L = 44, 80
    bx0, by0, bx1, by1 = w / 2 - half - pad, top - pad, w / 2 + half + pad, b2 + pad
    for cx_, cy_, dx, dy in ((bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)):
        g.line([(cx_ + dx * L, cy_), (cx_, cy_), (cx_, cy_ + dy * L)], "caution", 10)
    g.surf.write_to_png(out)


GALLERY = [
    ("v_15.6", "Live OCR on QNX"), ("v_33.4", "Reads real signs"), ("d_32", "Packaging line dashboard"),
    ("v_45.6", "Lot, expiry, serial"), ("v_8.3", "Missing from QNX"), ("v_25.5", "Three build fixes"),
    ("v_27.8", "Upstream pull request"), ("v_107.8", "Priority by design"), ("d_65", "Load below gate"),
    ("d_109", "Wrong priority demo"), ("v_101.6", "One QNX computer"), ("v_155.5", "OCR as a file"),
    ("v_159.2", "Image in, text out"), ("v_166.2", "27/27 byte-identical"), ("v_170.5", "Step-by-step codelab"),
    ("v_80.8", "Beyond medicine"),
]


def gallery(src, out):
    os.makedirs(out, exist_ok=True)
    ground = tuple(int(c * 255) for c in mv.C["ground"])
    lines = []
    for i, (name, cap) in enumerate(GALLERY, 1):
        im = Image.open(os.path.join(src, name + ".png")).convert("RGB")
        if name.startswith("v_") and name != "v_8.3":
            # graphics already sit on the ground colour: extend it to 3:2
            c = Image.new("RGB", (1920, 1280), ground)
            c.paste(im, (0, 100))
        else:
            # screen captures: a framed card on the ground colour
            g = canvas(1920, 1280)
            g.fill("ground")
            x, y, w, h = 110, 145, 1700, 956
            g.shadow(x, y, w, h, 12)
            g.rect(x - 2, y - 2, w + 4, h + 4, "rule", 1, 12)
            s = mv.surf_rgba(__import__("numpy").array(im.convert("RGBA")))
            g.put(s, (0, 0, 1920, 1080), (x, y, w, h), 1, 10)
            g.surf.flush()
            c = Image.frombuffer("RGBA", (1920, 1280), bytes(g.surf.get_data()), "raw", "BGRA", 0, 1).convert("RGB")
        fn = f"{i:02d} {cap.replace('/', ' of ').replace(',', '')}.png"
        c.save(os.path.join(out, fn))
        lines.append(f"{fn}\t{cap}")
    open(os.path.join(out, "captions.txt"), "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "thumb":
        thumb(sys.argv[2])
    else:
        gallery(sys.argv[2], sys.argv[3])
