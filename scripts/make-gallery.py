#!/usr/bin/env python3
"""Devpost thumbnail and 3:2 gallery images.

    scripts/make-gallery.py thumb OUT.png
    scripts/make-gallery.py gallery FRAMES_DIR OUT_DIR     # frames grabbed from the video
"""
import importlib.util
import os
import sys

import cairocffi as cairo
import numpy as np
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


# ------------------------------------------------------------------ gallery --
# Ten 3:2 images for the Devpost gallery, built from the project's own data:
# patches, evidence logs, test images, QNX OCR output and screenshots.
GW, GH = 1800, 1200
ROOT = os.path.dirname(HERE)
OCR_C1 = [(64, 197, 64, 30, 92, "LOT"), (176, 200, 157, 35, 89, "K7Q2291"), (62, 247, 65, 30, 93, "EXP"),
          (175, 249, 157, 33, 96, "2027-08"), (66, 296, 42, 30, 68, "SN"), (179, 298, 180, 34, 68, "335431-3")]
SIGN_WORDS = [(12, 24, 209, 59, 96, "CAUTION"), (53, 129, 127, 38, 96, "FORKLIFT"),
              (61, 176, 109, 38, 96, "TRAFFIC"), (58, 231, 49, 26, 93, "KEEP"), (115, 231, 60, 26, 93, "CLEAR")]
SIGN_CROP = (344, 254, 576, 560)


def head(g, title, sub):
    g.fill("ground")
    g.rect(90, 84, 10, 74, "caution")
    g.text(title, 126, 121, 60, "ink", 800, 106, mid=True)
    g.text(sub, 126, 186, 28, "ink2", 500, mid=True)


def term(g, x, y, w, h, lines, size=24, title=None):
    g.shadow(x, y, w, h, 12)
    g.rect(x, y, w, h, "term", 1, 12)
    for i in range(3):
        g.circle(x + 26 + i * 22, y + 24, 6, "ink2")
    if title:
        g.text(title, x + w / 2, y + 24, 18, "rule", 500, anchor="m", mid=True)
    lh = size * 1.5
    for i, ln in enumerate(lines):
        if isinstance(ln, str):
            ln = (ln, "label" if ln.startswith(("#", "$")) else "rule")
        g.text(ln[0], x + 28, y + 70 + i * lh, size, ln[1], mono=True, mid=True)


def chip(g, x, y, s, size=30, bg="panel", fg="ink", anchor="l", wght=650):
    return mv.pill(g, x, y, s, size, bg=bg, fg=fg, accent=None, anchor=anchor, wght=wght)


def check(g, x, y, r=16, col="ok"):
    g.circle(x, y, r, col)
    g.line([(x - r * 0.45, y), (x - r * 0.1, y + r * 0.38), (x + r * 0.5, y - r * 0.38)], "white", r * 0.26)


def arrow_down(g, x, y0, y1, col="rule"):
    g.line([(x, y0), (x, y1 - 10)], col, 4)
    g.poly([(x, y1), (x - 10, y1 - 16), (x + 10, y1 - 16)], col)


def arrow_right(g, x0, x1, y, col="rule", lw=4):
    g.line([(x0, y), (x1 - 12, y)], col, lw)
    g.poly([(x1, y), (x1 - 18, y - 11), (x1 - 18, y + 11)], col)


def img_surf(path, box=None):
    im = Image.open(path).convert("RGBA")
    if box:
        im = im.crop(box)
    return mv.surf_rgba(np.array(im)), im.size


def save(g, path):
    g.surf.flush()
    Image.frombuffer("RGBA", (GW, GH), bytes(g.surf.get_data()), "raw", "BGRA", 0, 1).convert("RGB").save(path)


def g_port(g, A):
    head(g, "Tesseract, ported to QNX 8.0", "Cross-compiled from a Linux host with the QNX toolchain, dependencies included")
    term(g, 90, 270, 960, 782, [
        "# uname -a", "QNX qnx-linecheck 8.0.0 x86pc x86_64", "",
        "# bin/tesseract --version", "tesseract 5.5.5-2-ge56a", "leptonica-1.87.0", "",
        "# bin/tesseract doc_sign.png -", "CAUTION", "AUTOMATIC GATE", "Keep hands clear while", "the conveyor is running",
        "", ("$ file bin/tesseract    # aarch64 build", "label"), "ELF 64-bit LSB pie executable, ARM aarch64,",
        "interpreter /usr/lib/ldqnx-64.so.2"], 24, "QNX 8.0 serial console")
    x, w = 1130, 580
    items = [("zlib", "1.3.1"), ("libpng", "1.6.47"), ("Leptonica", "1.87.0"), ("Tesseract", "5.5.5")]
    for i, (n, v) in enumerate(items):
        y = 280 + i * 128
        mv.card(g, x, y, w, 88, 1, "belt" if n == "Tesseract" else "panel", 8)
        fg = "label" if n == "Tesseract" else "ink"
        g.text(n, x + 30, y + 44, 36, fg, 750, 104, mid=True)
        g.text(v, x + w - 30, y + 44, 28, "rule" if n == "Tesseract" else "ink2", 500, anchor="r", mid=True)
        if i:
            arrow_down(g, x + w / 2, y - 40, y - 4)
    y = 280 + 4 * 128
    arrow_down(g, x + w / 2, y - 40, y - 4)
    g.rect(x, y, w, 88, "caution", 1, 8)
    g.text("qcc, QNX SDP 8.0", x + w / 2, y + 44, 36, "ink", 800, 104, anchor="m", mid=True)
    for k, (n, s) in enumerate((("x86_64", "runs on QNX"), ("aarch64", "build-tested"))):
        xx = x + k * (w / 2 + 10)
        ww = w / 2 - 10
        g.line([(x + w / 2, y + 88), (xx + ww / 2, y + 140)], "rule", 4)
        mv.card(g, xx, y + 140, ww, 120, 1, "panel", 8)
        g.text(n, xx + ww / 2, y + 185, 36, "ink", 800, 104, anchor="m", mid=True)
        g.text(s, xx + ww / 2, y + 232, 24, "ink2", 500, anchor="m", mid=True)


def g_fixes(g, A):
    head(g, "Three build fixes, two sent upstream", "What it took to cross-compile Tesseract for QNX, straight from patches/tesseract")
    cards = [("0001", "Skip a test that can't run", "when cross-compiling",
              ["+ elseif(CMAKE_CROSSCOMPILING", "+   AND NOT", "+   CMAKE_CROSSCOMPILING_EMULATOR)",
               "+   # try_run() cannot execute", "+   # a binary built for the", "+   # target"]),
             ("0002", "Link threads the", "portable way",
              ["-   set(LIB_pthread pthread)", "+ # libpthread is part of libc", "+ # on Android, QNX and others",
               "+ find_package(Threads REQUIRED)", "+ set(LIB_pthread", "+     Threads::Threads)"]),
             ("0003", "Build the ARM dot-product", "kernel with GCC 12",
              ["- #    if __GNUC__ >= 10", "+ #    if __GNUC__ >= 13", "+ #    elif __GNUC__ >= 10",
               "+ // g++ 10 to 12 do not inline", "+ // the intrinsics of", "+ // arm_neon.h"])]
    for i, (num, t1, t2, diff) in enumerate(cards):
        x, y, w, h = 90 + i * 550, 270, 520, 640
        mv.card(g, x, y, w, h, 1, "panel", 10)
        g.text(num, x + 34, y + 54, 26, "ink2", 600, mono=True, mid=True)
        if i < 2:
            chip(g, x + w - 30, y + 54, "upstream PR", 22, bg="ok", fg="white", anchor="r")
        else:
            chip(g, x + w - 30, y + 54, "backport of #4741", 22, bg="belt", fg="label", anchor="r")
        g.text(t1, x + 34, y + 120, 36, "ink", 750, 102, mid=True)
        g.text(t2, x + 34, y + 166, 36, "ink", 750, 102, mid=True)
        g.rect(x + 24, y + 220, w - 48, 390, "term", 1, 8)
        for j, ln in enumerate(diff):
            g.text(ln, x + 44, y + 262 + j * 56, 21, "rem" if ln.startswith("-") else "add", mono=True, mid=True)
    y = 1000
    g.rect(90, y - 50, 1620, 100, "belt", 1, 10)
    g.icon("git-pull-request", 150, y, 52, "caution", sw=1.8)
    g.text("tesseract-ocr/tesseract  #4802", 200, y, 38, "label", 750, 104, mid=True)
    g.text("cmake: fix configuring and linking when cross-compiling (QNX 8.0)", 820, y, 24, "rule", 500, mid=True)


def g_sign(g, A):
    head(g, "Reads real-world text", "A photo of a forklift sign, read by Tesseract on QNX 8.0 with a confidence per word")
    s, (iw, ih) = img_surf(os.path.join(A, "sign_photo.jpg"))
    src = (230, 190, 640, 427)
    px, py, pw = 90, 270, 1100
    ph = pw * src[3] / src[2]
    sc = pw / src[2]
    g.shadow(px, py, pw, ph, 10)
    g.put(s, src, (px, py, pw, ph), 1, 10)
    X = lambda v: px + (v - src[0]) * sc
    Y = lambda v: py + (v - src[1]) * sc
    cx0, cy0, cx1, cy1 = SIGN_CROP
    g.stroke_rect(X(cx0) - 6, Y(cy0) - 6, (cx1 - cx0) * sc + 12, (cy1 - cy0) * sc + 12, "caution", 5, 1, 6)
    chip(g, X(cx0) - 6, Y(cy0) - 34, "region of interest", 22, bg="caution", wght=700)
    for x, y, w, h, conf, t in SIGN_WORDS:
        bx, by = X(cx0 + x), Y(cy0 + y)
        g.stroke_rect(bx - 5, by - 5, w * sc + 10, h * sc + 10, "caution", 4, 1, 4)
        g.rect(bx - 5, by - 5, w * sc + 10, h * sc + 10, "caution", 0.14, 4)
        if t != "KEEP":
            chip(g, bx + w * sc + 10, by - 4, str(conf), 22, bg="belt", fg="label", wght=700)
    x, y, w = 1240, 270, 470
    mv.card(g, x, y, w, ph, 1, "belt", 10)
    g.text("Tesseract on QNX", x + 34, y + 60, 34, "label", 800, 104, mid=True)
    g.text("--psm 6, word confidence", x + 34, y + 104, 22, "rule", mono=True, mid=True)
    for i, (t, c) in enumerate((("CAUTION", 96), ("FORKLIFT", 96), ("TRAFFIC", 96), ("KEEP CLEAR", 93))):
        yy = y + 190 + i * 92
        g.text(t, x + 34, yy, 40, "label", 700, mono=True, mid=True)
        g.rect(x + 34, yy + 34, 300, 10, "ink2", 1, 5)
        g.rect(x + 34, yy + 34, 300 * c / 100, 10, "rule", 1, 5)
        g.text(str(c), x + 350, yy + 39, 22, "rule", 600, mono=True, mid=True)
    g.text("# bin/tesseract sign.png -", x + 34, y + ph - 90, 22, "rule", mono=True, mid=True)
    g.text("#   --psm 6", x + 34, y + ph - 56, 22, "rule", mono=True, mid=True)
    g.text("Photo: Sakonnet Vineyards, public domain (Wikimedia Commons)", 90, py + ph + 44, 20, "ink2", 500, mid=True)


def g_pipeline(g, A):
    head(g, "From a label to a verdict", "What linecheck does with every carton, using real output from /dev/ocr.json on QNX")
    lab = os.path.join(ROOT, "demo", "labels", "carton_01.png")
    s, _ = img_surf(lab)
    roi = (int(0.03 * 820), int(0.40 * 440), int(0.68 * 820), int(0.45 * 440))
    # 1 camera image
    x, y = 90, 300
    g.text("1  Camera image", x, y - 26, 28, "ink", 750, mid=True)
    g.shadow(x, y, 500, 268, 8)
    g.put(s, (0, 0, 820, 440), (x, y, 500, 268), 1, 8)
    sc = 500 / 820
    g.stroke_rect(x + roi[0] * sc, y + roi[1] * sc, roi[2] * sc, roi[3] * sc, "caution", 4, 1, 4)
    arrow_right(g, 610, 690, y + 134)
    # 2 region, words, confidence
    x2, w2 = 710, 1000
    g.text("2  OCR on the region of interest", x2, y - 26, 28, "ink", 750, mid=True)
    sc2 = w2 / roi[2]
    h2 = roi[3] * sc2
    g.shadow(x2, y, w2, h2, 8)
    g.put(s, roi, (x2, y, w2, h2), 1, 8)
    for bx, by, bw, bh, conf, t in OCR_C1:
        X, Y = x2 + (bx - roi[0]) * sc2, y + (by - roi[1]) * sc2
        g.stroke_rect(X - 5, Y - 5, bw * sc2 + 10, bh * sc2 + 10, "caution", 4, 1, 4)
        chip(g, X + bw * sc2 + 10, Y - 2, str(conf), 22, bg="belt", fg="label", wght=700)
    # 3 fields and checks
    y3 = 300 + h2 + 90
    g.text("3  Fields, checked against the batch record", 90, y3 - 26, 28, "ink", 750, mid=True)
    rows = [("LOT", "K7Q2291", "matches batch K7Q2291"), ("EXP", "2027-08", "matches batch 2027-08"),
            ("SN", "335431-3", "Luhn check digit 3 is valid")]
    mv.card(g, 90, y3, 1180, 300, 1, "belt", 10)
    for i, (k, v, c) in enumerate(rows):
        yy = y3 + 62 + i * 88
        g.text(k, 130, yy, 36, "rule", 700, mono=True, mid=True)
        g.text(v, 240, yy, 40, "label", 700, mono=True, mid=True)
        check(g, 560, yy, 20)
        g.text(c, 600, yy, 30, "label", 500, mid=True)
    g.rect(1310, y3, 400, 300, "ok", 1, 10)
    g.text("PASS", 1510, y3 + 130, 96, "white", 800, 110, anchor="m", mid=True)
    g.text("705 ms p50 on emulated QNX", 1510, y3 + 230, 22, "white", 500, anchor="m", mid=True)


def g_dash(g, A):
    head(g, "linecheck, a packaging line on QNX", "Camera, OCR and a reject gate in one QNX program, with a dashboard served from QNX")
    s, _ = img_surf(os.path.join(A, "d_32.png"))
    x, y, w = 90, 250, 1620
    h = w * 1080 / 1920
    g.shadow(x, y, w, h, 10)
    g.rect(x - 2, y - 2, w + 4, h + 4, "rule", 1, 10)
    g.put(s, (0, 0, 1920, 1080), (x, y, w, h), 1, 8)
    k = w / 1920
    for (tx, ty), (lx, ly), t in (((287, 300), (420, 140), "Camera"), ((1227, 262), (1330, 140), "Reject gate"),
                                  ((349, 830), (420, 445), "Tesseract reads the label"),
                                  ((900, 781), (760, 905), "Verdict vs batch record"),
                                  ((1650, 893), (1480, 560), "Thread priorities")):
        TX, TY, LX, LY = x + tx * k, y + ty * k, x + lx * k, y + ly * k
        g.circle(TX, TY, 9, "caution")
        g.ring(TX, TY, 20, "caution", 3)
        g.line([(TX, TY), (LX, LY)], "caution", 3)
        mv.pill(g, LX, LY, t, 28, accent="caution")


def g_prio(g, A):
    head(g, "Priorities keep the gate on time", "One QNX machine runs the gate, the camera and OCR. The scheduler always runs the highest priority first.")
    rows = [("Gate", "60", "1 kHz QNX timer, pulse, MsgReceivePulse", "belt"), ("Camera", "50", "a carton every 1.5 s", "panel"),
            ("Web dashboard", "40", "server-sent events", "panel"), ("io-sock", "21", "QNX network stack", "panel"),
            ("CPU load (test)", "15", "spins on every CPU", "panel"), ("Tesseract OCR", "10", "two worker threads", "kraft")]
    x, y, w = 90, 280, 980
    for i, (n, p, d, col) in enumerate(rows):
        yy = y + i * 124
        g.rect(x, yy, w, 88, col, 1, 8)
        fg = "label" if col == "belt" else "ink"
        g.text(p, x + 30, yy + 44, 40, fg, 800, mono=True, mid=True)
        g.text(n, x + 120, yy + 44, 36, fg, 750, mid=True)
        g.text(d, x + w - 30, yy + 44, 24, "rule" if col == "belt" else "ink2", 500, anchor="r", mid=True)
    x2, w2 = 1130, 580
    stats = [("151", "cartons inspected"), ("0", "bad cartons shipped"), ("2", "late gate firings, in a run that\nincluded a 3 s priority bug")]
    for i, (n, t) in enumerate(stats):
        yy = 280 + i * 245
        mv.card(g, x2, yy, w2, 218, 1, "panel", 10)
        g.text(n, x2 + 40, yy + 80, 96, "ok" if n == "0" else "ink", 800, 106, mid=True)
        for j, ln in enumerate(t.split("\n")):
            g.text(ln, x2 + 40, yy + 145 + j * 34, 28, "ink2", 600, mid=True)
    g.text("Measured over a 4 minute run of linecheck on QNX 8.0 under QEMU (evidence/linecheck-stats.json)",
           90, 1060, 22, "ink2", 500, mid=True)


def g_bug(g, A):
    head(g, "What a priority bug looks like", "The same CPU load, ranked below the gate and then above it")
    lanes = [("Load at priority 15, below the gate", False), ("Load at priority 70, above the gate", True)]
    for k, (title, bug) in enumerate(lanes):
        y = 300 + k * 430
        g.text(title, 90, y, 36, "alarm" if bug else "ink", 800, 104, mid=True)
        x0, x1 = 300, 1710
        rows = [("Gate", 80), ("Load", 160), ("OCR", 240)]
        for n, dy in rows:
            g.text(n, 90, y + dy, 28, "ink", 700, mid=True)
            g.rect(x0, y + dy - 1, x1 - x0, 2, "rule")
        t0, t1 = 0.25, 0.65                      # load on, off (fraction of the lane)
        bs, be = (0.4, 0.6) if bug else (None, None)
        n = 70
        for i in range(n):
            f = i / n
            xx = x0 + f * (x1 - x0)
            frozen = bug and bs <= f < be
            if not frozen:
                g.rect(xx, y + 80 - 22, 6, 44, "caution", 1, 2)
        if bug:
            g.rect(x0 + bs * (x1 - x0), y + 80 - 30, (be - bs) * (x1 - x0), 60, "alarm", 0.15, 6)
            chip(g, x0 + bs * (x1 - x0) + 14, y + 80, "frozen 3.02 s", 26, bg="alarm", fg="white", wght=700)
            g.rect(x0 + bs * (x1 - x0), y + 160 - 22, (be - bs) * (x1 - x0), 44, "alarm", 1, 6)
        else:
            g.rect(x0 + t0 * (x1 - x0), y + 160 - 22, (t1 - t0) * (x1 - x0), 44, "caution", 1, 6)
        # OCR runs when the CPUs are free
        segs = [(0.0, 0.25), (0.65, 1.0)] if not bug else [(0.0, 0.4), (0.6, 1.0)]
        for a, b in segs:
            g.rect(x0 + a * (x1 - x0), y + 240 - 18, (b - a) * (x1 - x0), 36, "kraft", 1, 6)
        res = ("Gate fires on time. Labels OCR could not finish are rejected for a recheck." if not bug
               else "Gate starves for 3 s. Cartons slide past unchecked, so a bad one can ship.")
        if bug:
            g.icon("alert-triangle", 110, y + 318, 40, "alarm", sw=2)
        else:
            check(g, 110, y + 318, 18)
        g.text(res, 150, y + 318, 30, "alarm" if bug else "ink", 600, mid=True)


def g_ocrfs(g, A):
    head(g, "OCR as a file", "ocrfs is a QNX resource manager: every program shares one Tesseract through /dev/ocr")
    xs = [(140, "terminal-2", "inspection app"), (140, "server", "web service"), (140, "database", "logger")]
    for i, (x, ic, n) in enumerate(xs):
        y = 300 + i * 190
        mv.card(g, 90, y, 360, 130, 1, "panel", 10)
        g.icon(ic, 150, y + 65, 56, "ink")
        g.text(n, 200, y + 65, 30, "ink", 700, mid=True)
        g.line([(450, y + 65), (520, 490)], "rule", 4)
    mv.card(g, 520, 400, 320, 180, 1, "belt", 10)
    g.icon("file-text", 575, 490, 68, "caution", sw=1.5)
    g.text("/dev/ocr", 620, 470, 32, "label", 700, mono=True, mid=True)
    g.text("ocrfs, prio 10", 620, 520, 22, "rule", 500, mid=True)
    term(g, 880, 270, 830, 830, [
        "# ls -l /dev/ocr*", "crw-rw-rw- 1 root root 0, 1 16:14 /dev/ocr", "crw-rw-rw- 1 root root 0, 1 16:14 /dev/ocr.json", "",
        "# cp carton_01.png /dev/ocr && cat /dev/ocr", "LOT K7Q2291", "EXP 2027-08", "SN 335431-3", "",
        "# cp carton_01.png /dev/ocr.json", "# cat /dev/ocr.json", '{"ok":true,"ms":1351.5,"mean_conf":84,',
        ' "words":[{"x":64,"y":197,"w":64,"h":30,', '   "conf":92,"t":"LOT"}, ...]}', "",
        "# pidin", "pid      tid  name       prio  STATE", "1077250  1    bin/ocrfs  10r   RECEIVE"], 22, "QNX 8.0 serial console")
    g.text("No library to link: copy an image in, read text out.", 90, 1000, 30, "ink", 650, mid=True)
    g.text("Updating Tesseract updates every program at once.", 90, 1050, 30, "ink2", 500, mid=True)


def g_tests(g, A):
    head(g, "27 of 27 identical to Linux", "Every test image gives the same text on QNX, byte for byte, as the Linux build of the same source")
    imgs = [f"carton_{i:02d}.png" for i in range(1, 25)]
    files = [os.path.join(ROOT, "demo", "labels", f) for f in imgs] + \
            [os.path.join(ROOT, "tests", "images", f) for f in ("doc_manifest.png", "doc_notice.png", "doc_sign.png")]
    cw, ch, gap = 168, 112, 14
    x0, y0 = 90 + (1620 - (9 * cw + 8 * gap)) / 2, 270
    for i, f in enumerate(files):
        c, r = i % 9, i // 9
        x, y = x0 + c * (cw + gap), y0 + r * (ch + gap + 12)
        s, (w, h) = img_surf(f)
        k = min(cw / w, ch / h)
        g.rect(x, y, cw, ch, "belt", 1, 6)
        g.put(s, (0, 0, w, h), (x + (cw - w * k) / 2, y + (ch - h * k) / 2, w * k, h * k), 1, 4)
        check(g, x + cw - 4, y + 4, 15)
    term(g, 90, 730, 1620, 330, [
        "# sh tests/run-tests.sh", "carton_01.png   821.0 ms  conf 84  LOT K7Q2291|EXP 2027-08|SN 335431-3",
        "carton_02.png   702.2 ms  conf 88  LOT K7Q2291|EXP 2027-08|SN 546459-9",
        "...", "# 24 runs: mean 775.1 ms, p50 705.4 ms, p95 1584.0 ms",
        ("RESULT: 27 of 27 results identical to Linux x86_64", "add")], 24, "QNX 8.0 serial console")


def g_codelab(g, A):
    head(g, "A codelab to port your own library", "8 steps, about 100 minutes: the Tesseract recipe for any CMake project, at vlww.github.io/Tesseract-QNX/codelab")
    s, (w, h) = img_surf(os.path.join(A, "codelab.png"))
    x, y, ww = 90, 250, 1620
    hh = min(880, ww * h / w)
    src_h = hh * w / ww
    g.shadow(x, y, ww, hh, 10)
    g.rect(x - 2, y - 2, ww + 4, hh + 4, "rule", 1, 10)
    g.put(s, (0, 0, w, src_h), (x, y, ww, hh), 1, 8)


GALLERY = [(g_port, "Ported to QNX 8.0"), (g_fixes, "Three build fixes"), (g_sign, "Reads real signs"),
           (g_pipeline, "Label to verdict"), (g_dash, "Packaging line demo"), (g_prio, "Real-time priorities"),
           (g_bug, "Priority bug, explained"), (g_ocrfs, "OCR as a file"), (g_tests, "27/27 match Linux"),
           (g_codelab, "Step-by-step codelab")]


def gallery(assets, out):
    os.makedirs(out, exist_ok=True)
    lines = []
    for i, (fn, cap) in enumerate(GALLERY, 1):
        g = canvas(GW, GH)
        fn(g, assets)
        name = f"{i:02d} {cap.replace('/', ' of ').replace(',', '')}.png"
        save(g, os.path.join(out, name))
        lines.append(f"{name}\t{cap}")
    open(os.path.join(out, "captions.txt"), "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "thumb":
        thumb(sys.argv[2])
    else:
        gallery(sys.argv[2], sys.argv[3])
