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


def thumb(out, w=1800, h=1200, phase=0.31):
    g = canvas(w, h)
    g.fill("ground")
    # the line, big, along the bottom
    mv.banners.draw_line(g, phase, -40, w + 40, 1015, 470, 1290, "gggbggbg", 6.0, k=2.6)
    # title
    x, size = 120, 250
    l1, l2 = "Tesseract", "for QNX"
    b1, b2 = 330, 590
    g.text(l1, x, b1, size, "ink", 800, 110)
    g.text(l2, x, b2, size, "ink", 800, 110)
    f = mv.pfont(size, 800, 110)
    top = b1 + f.getbbox("T", anchor="ls")[1]
    right = x + max(f.getlength(l1), f.getlength(l2))
    pad, L = 34, 70
    bx0, by0, bx1, by1 = x - pad, top - pad, right + pad, b2 + pad
    for cx_, cy_, dx, dy in ((bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)):
        g.line([(cx_ + dx * L, cy_), (cx_, cy_), (cx_, cy_ + dy * L)], "caution", 9)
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
        thumb(sys.argv[2], phase=float(sys.argv[3]) if len(sys.argv) > 3 else 0.31)
    else:
        gallery(sys.argv[2], sys.argv[3])
