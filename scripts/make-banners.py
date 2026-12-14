#!/usr/bin/env python3
"""Render the animated banners in docs/media/ (README and Devpost write-up).

They use the dashboard's palette and typeface, so the write-up, the repo and
the demo look like one product. Every banner is a seamless loop.

    pip install cairocffi pillow       # plus ffmpeg on PATH
    # Archivo (OFL) from github.com/google/fonts, ofl/archivo/Archivo[wdth,wght].ttf
    scripts/make-banners.py --font /path/to/Archivo.ttf [--only hero,design]
"""
import argparse
import math
import os
import random
import shutil
import subprocess
import tempfile

import cairocffi as cairo
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "media")
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FPS = 15

HEX = dict(ground="d3d6d0", panel="e2e4df", ink="1e2321", ink2="555c57", rule="aab0a8",
           belt="2e3431", kraft="bfa27a", alarm="c42d24", caution="d99c17", label="f4f4f1")
C = {k: tuple(int(v[i:i + 2], 16) for i in (0, 2, 4)) for k, v in HEX.items()}
FONT_PATH = None
_fonts = {}


def font(size, wght=600, wdth=100, mono=False):
    key = (size, wght, wdth, mono)
    if key not in _fonts:
        if mono:
            _fonts[key] = ImageFont.truetype(MONO, size)
        else:
            f = ImageFont.truetype(FONT_PATH, size)
            f.set_variation_by_axes([wght, wdth])
            _fonts[key] = f
    return _fonts[key]


def rgb(name, a=1.0):
    r, g, b = C[name]
    return (r / 255, g / 255, b / 255, a)


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class Frame:
    """A cairo surface for antialiased shapes, then Pillow for text."""

    def __init__(self, w, h, bg="ground"):
        self.w, self.h = w, h
        self.surf = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
        self.cx = cairo.Context(self.surf)
        self.cx.set_source_rgba(*rgb(bg))
        self.cx.paint()
        self.img = None

    def rect(self, x, y, w, h, col, a=1.0):
        self.cx.set_source_rgba(*rgb(col, a))
        self.cx.rectangle(x, y, w, h)
        self.cx.fill()

    def stroke_rect(self, x, y, w, h, col, lw=2, a=1.0):
        self.cx.set_source_rgba(*rgb(col, a))
        self.cx.set_line_width(lw)
        self.cx.rectangle(x, y, w, h)
        self.cx.stroke()

    def circle(self, x, y, r, col, a=1.0):
        self.cx.set_source_rgba(*rgb(col, a))
        self.cx.arc(x, y, r, 0, 2 * math.pi)
        self.cx.fill()

    def line(self, pts, col, lw=2, a=1.0):
        self.cx.set_source_rgba(*rgb(col, a))
        self.cx.set_line_width(lw)
        self.cx.set_line_cap(cairo.LINE_CAP_ROUND)
        self.cx.set_line_join(cairo.LINE_JOIN_ROUND)
        self.cx.move_to(*pts[0])
        for p in pts[1:]:
            self.cx.line_to(*p)
        self.cx.stroke()

    def poly(self, pts, col, a=1.0):
        self.cx.set_source_rgba(*rgb(col, a))
        self.cx.move_to(*pts[0])
        for p in pts[1:]:
            self.cx.line_to(*p)
        self.cx.close_path()
        self.cx.fill()

    def to_pil(self):
        self.surf.flush()
        self.img = Image.frombuffer("RGBA", (self.w, self.h), bytes(self.surf.get_data()),
                                    "raw", "BGRA", 0, 1).convert("RGB")
        self.d = ImageDraw.Draw(self.img)
        return self

    def text(self, x, y, s, size, col="ink", wght=600, wdth=100, anchor="ls", mono=False):
        self.d.text((x, y), s, font=font(size, wght, wdth, mono), fill=C[col], anchor=anchor)

    def tw(self, s, size, wght=600, wdth=100, mono=False):
        return self.d.textlength(s, font=font(size, wght, wdth, mono))


def save_gif(name, frames, w, h, colors=96):
    tmp = tempfile.mkdtemp()
    try:
        for i, f in enumerate(frames):
            f.img.save(os.path.join(tmp, f"{i:04d}.png"))
        out = os.path.join(OUT, name + ".gif")
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", os.path.join(tmp, "%04d.png"),
             "-vf", f"split[a][b];[a]palettegen=max_colors={colors}:stats_mode=full:reserve_transparent=0[p];"
                    "[b][p]paletteuse=dither=none:diff_mode=rectangle",
             "-loop", "0", out], check=True)
        print(f"{out}  {os.path.getsize(out) // 1024} KB, {len(frames)} frames")
    finally:
        shutil.rmtree(tmp)


# ---------------------------------------------------------------- the line --
def draw_line(f, t, x0, x1, belt_y, cam_x, gate_x, pattern, loop_s, k=1.0, show_bin=True):
    """Conveyor between x0 and x1. pattern: 'g'/'b' per carton, one loop long."""
    f.cx.save()
    f.cx.rectangle(x0, 0, x1 - x0, f.h)
    f.cx.clip()
    n = len(pattern)
    period = loop_s / n
    speed = (gate_x - cam_x) / (period * 2.6)          # px per second
    now = t * loop_s
    # legs and bin
    for x in range(int(x0) + 40, int(x1) - 20, int(240 * k)):
        if abs(x - gate_x) > 80 * k:
            f.rect(x, belt_y + 26 * k, 8 * k, f.h - belt_y, "rule")
    if show_bin:
        f.rect(gate_x - 50 * k, belt_y + 40 * k, 100 * k, f.h, "panel")
        f.stroke_rect(gate_x - 50 * k, belt_y + 40 * k, 100 * k, f.h, "ink", 2)
    # rollers
    rr = 7.5 * k
    ang = now * speed / rr
    x = x0 + 14 * k
    while x < x1 - 10:
        if abs(x - gate_x) > 38 * k:
            f.circle(x, belt_y + 15 * k, rr, "ink2")
            f.line([(x + math.cos(ang) * (rr - 2), belt_y + 15 * k + math.sin(ang) * (rr - 2)),
                    (x - math.cos(ang) * (rr - 2), belt_y + 15 * k - math.sin(ang) * (rr - 2))], "ground", 1.4)
        x += 28 * k
    f.rect(x0, belt_y, gate_x - 34 * k - x0, 7 * k, "belt")
    f.rect(gate_x + 34 * k, belt_y, x1 - gate_x - 34 * k, 7 * k, "belt")
    top = belt_y - 120 * k
    cw, ch = 50 * k, 38 * k
    flap = 0.0
    flash = 0.0
    entry = x0 - cw
    cartons = []
    for j in range(-n * 3, n * 3):
        born = j * period
        age = now - born
        if age < 0:
            continue
        x = entry + age * speed
        kind = pattern[j % n]
        cartons.append((x, kind, age))
    for x, kind, age in cartons:
        if abs(x - cam_x) < 12 * k:
            flash = max(flash, 1 - abs(x - cam_x) / (12 * k))
    # camera gantry with its light, behind the cartons
    f.rect(cam_x - 60 * k, top - 6 * k, 5 * k, belt_y - top + 6 * k, "ink")
    f.rect(cam_x - 60 * k, top - 6 * k, 76 * k, 5 * k, "ink")
    f.rect(cam_x - 13 * k, top - 1 * k, 26 * k, 21 * k, "ink")
    f.poly([(cam_x - 8 * k, top + 20 * k), (cam_x + 8 * k, top + 20 * k),
            (cam_x + 28 * k, belt_y - 2), (cam_x - 28 * k, belt_y - 2)], "label", 0.25 + flash * 0.6)

    for x, kind, age in cartons:
        read = x > cam_x + (gate_x - cam_x) * 0.35
        y, rot, alpha = belt_y - ch, 0.0, 1.0
        if kind == "b" and x >= gate_x:
            over = (x - gate_x) / speed            # seconds past the gate
            flap = max(flap, max(0, 1 - abs(over - 0.25) / 0.25))
            x = gate_x + min(over / 0.5, 1) * 5 * k
            y = belt_y - ch + (min(over, 0.75) / 0.5) ** 2 * 95 * k
            rot = min(over / 0.5, 1) * 0.5
            alpha = 1 if over < 0.55 else max(0, 1 - (over - 0.55) * 5)
        if x > x1 - 30 * k:
            alpha = min(alpha, max(0, (x1 + 20 * k - x) / (50 * k)))
        if alpha <= 0 or x < x0 - cw:
            continue
        cx = f.cx
        cx.save()
        cx.push_group()
        cx.translate(x, y + ch / 2)
        cx.rotate(rot)
        f.rect(-cw / 2, -ch / 2, cw, ch, "kraft")
        f.rect(-cw / 2, -ch / 2, cw, 4 * k, "ink", 0.12)
        f.rect(-cw / 2 + 7 * k, -ch / 2 + 10 * k, cw - 14 * k, ch - 17 * k, "label")
        if read and kind == "g":
            f.line([(-6 * k, 2 * k), (-2 * k, 6 * k), (7 * k, -3 * k)], "ink", 2.2 * k)
        elif read:
            f.line([(-5 * k, -3 * k), (5 * k, 7 * k)], "alarm", 2.2 * k)
            f.line([(5 * k, -3 * k), (-5 * k, 7 * k)], "alarm", 2.2 * k)
        cx.pop_group_to_source()
        cx.paint_with_alpha(alpha)
        cx.restore()
    # gate flap and actuator
    cx = f.cx
    cx.save()
    cx.translate(gate_x - 34 * k, belt_y + 3.5 * k)
    cx.rotate(flap * 0.7)
    f.rect(0, -3.5 * k, 68 * k, 7 * k, "ink")
    cx.restore()
    f.rect(gate_x - 18 * k, top, 36 * k, 24 * k, "ink")
    f.rect(gate_x - 2.5 * k, top + 24 * k, 5 * k, 120 * k - 24 * k - 48 * k, "ink")
    f.cx.restore()


# ---------------------------------------------------------------- banners --
def section(title, motif, name, w=1200, h=180, loop_s=4.0):
    frames = []
    n = int(loop_s * FPS)
    for i in range(n):
        t = i / n
        f = Frame(w, h)
        motif(f, t, "shapes")
        f.to_pil()
        f.text(44, h / 2 + 15, title, 44, "ink", 800, 125)
        motif(f, t, "text")
        f.d.rectangle([0, h - 3, w, h], fill=C["ink"])
        frames.append(f)
    save_gif(name, frames, w, h)


def hero():
    w, h, loop_s = 1200, 440, 5.0
    frames = []
    n = int(loop_s * FPS)
    for i in range(n):
        t = i / n
        f = Frame(w, h)
        draw_line(f, t, 0, w, 322, 220, 760, "ggbgg", loop_s, k=1.15)
        f.to_pil()
        f.text(44, 86, "Tesseract for QNX", 66, "ink", 800, 125)
        f.text(46, 124, "Real-time OCR print inspection on QNX 8.0", 24, "ink2", 400, 100)
        f.text(w - 44, 86, "QNX 8.0", 22, "ink2", 500, 100, anchor="rs")
        f.text(w - 44, 116, "Tesseract 5.5.5", 22, "ink2", 500, 100, anchor="rs")
        frames.append(f)
    save_gif("hero", frames, w, h, colors=128)
    frames[0].img.save(os.path.join(OUT, "hero.png"))


def m_conveyor(pattern, loop_s):
    def motif(f, t, phase):
        if phase == "shapes":
            draw_line(f, t, 560, 1200, 128, 640, 980, pattern, loop_s, k=0.72, show_bin=True)
    return motif


def m_scan(f, t, phase):
    # a label being read: the scan line passes, boxes appear on each field
    lx, ly, lw, lh = 700, 22, 420, 132
    rows = [("LOT", "K7Q2291"), ("EXP", "2027-08"), ("SN", "335431-3")]
    if phase == "shapes":
        f.rect(lx + 6, ly + 6, lw, lh, "ink", 0.18)
        f.rect(lx, ly, lw, lh, "label")
        f.stroke_rect(lx + 8, ly + 8, lw - 16, lh - 16, "ink", 1.5)
        for j in range(26):                      # barcode
            bw = 2 + (j * 7 % 5)
            f.rect(lx + 300 + j * 4.2, ly + 26, bw * 0.7, 80, "ink")
        return
    sweep = ease(t / 0.45)
    fade = 1 - ease((t - 0.85) / 0.15)
    scan_y = ly + 10 + sweep * (lh - 20)
    for r, (k, v) in enumerate(rows):
        y = ly + 44 + r * 34
        f.text(lx + 30, y, k, 22, "ink", 700, 75)
        f.text(lx + 90, y, v, 26, "ink", 700, 75)
        if scan_y > y - 10 and fade > 0.5:
            for x, s in ((lx + 30, k), (lx + 90, v)):
                tw = f.tw(s, 26 if s == v else 22, 700, 75)
                f.d.rectangle([x - 4, y - 25, x + tw + 4, y + 5], outline=C["ink"], width=2)
    if t < 0.47:
        f.d.rectangle([lx + 2, scan_y - 1, lx + lw - 2, scan_y + 1], fill=C["alarm"])


def m_pipeline(f, t, phase):
    names = ["zlib", "libpng", "Leptonica", "Tesseract", "QNX 8.0"]
    x, y, h = 600, 66, 48
    widths = [70, 86, 118, 118, 100]
    gap = 22
    xs = []
    for wd in widths:
        xs.append(x)
        x += wd + gap
    p = (t / 0.8) * len(names)             # build progress, then hold
    if phase == "shapes":
        for i, (bx, wd) in enumerate(zip(xs, widths)):
            done = p >= i + 1
            if done:
                f.rect(bx, y, wd, h, "alarm" if False else "ink")
            f.stroke_rect(bx, y, wd, h, "ink", 2)
            if i < len(names) - 1:
                f.rect(bx + wd, y + h / 2 - 1, gap, 2, "ink")
        if p < len(names):
            i = int(p)
            frac = p - i
            f.rect(xs[i], y + h - 6, widths[i] * frac, 6, "ink")
        return
    for i, (bx, wd) in enumerate(zip(xs, widths)):
        done = p >= i + 1
        f.text(bx + wd / 2, y + h / 2 + 7, names[i], 20, "panel" if done else "ink", 600, 100, anchor="ms")
    f.text(600, y + h + 34, "qcc and CMake, static, one script", 17, "ink2", 400, 100)


def ladder(f, t, phase, rows, orders, x=700, y=14, w=440, rh=24, gapy=2.5, states=None):
    """rows: key -> (prio text fn, name, style fn). orders: list of (t0, t1, order) blends."""
    pos = {}
    keys = list(rows)
    base = orders[0][2]
    for k in keys:
        pos[k] = base.index(k)
    for t0, t1, order in orders[1:]:
        s = ease((t - t0) / (t1 - t0)) if t1 > t0 else (1 if t >= t0 else 0)
        for k in keys:
            pos[k] = pos[k] + (order.index(k) - pos[k]) * s
    for k in keys:
        prio, name, style, note = rows[k](t)
        yy = y + pos[k] * (rh + gapy)
        bg = {"gate": "ink", "load": "caution", "bug": "alarm"}.get(style)
        if phase == "shapes":
            if bg:
                f.rect(x, yy, w, rh, bg)
        else:
            fg = {"gate": "panel", "bug": "label", "dim": "ink2", "off": "rule"}.get(style, "ink")
            f.text(x + 34, yy + rh - 6, str(prio), 18, fg, 700, 75, anchor="rs")
            f.text(x + 46, yy + rh - 6, name, 16, fg, 500, 100)
            if note:
                f.text(x + w - 8, yy + rh - 6, note, 14, fg, 500, 100, anchor="rs")


def m_priorities(f, t, phase):
    bug = 0.32 <= t < 0.72
    rows = {
        "gate": lambda t: (60, "Gate", "gate", "starved" if bug else ""),
        "cam": lambda t: (50, "Camera", None, ""),
        "web": lambda t: (40, "Web", None, ""),
        "io": lambda t: (21, "io-sock", "dim", ""),
        "load": lambda t: (70 if t >= 0.3 and t < 0.74 else 15, "Load", "bug" if bug else "dim", "spinning" if bug else ""),
        "ocr": lambda t: (10, "OCR", None, ""),
    }
    normal = ["gate", "cam", "web", "io", "load", "ocr"]
    above = ["load", "gate", "cam", "web", "io", "ocr"]
    ladder(f, t, phase, rows, [(0, 0, normal), (0.26, 0.34, above), (0.7, 0.78, normal)])


def m_lesson(f, t, phase):
    fixed = t >= 0.5
    rows = {
        "gate": lambda t: (60, "Gate", "gate", ""),
        "web": lambda t: (40, "Web", "off" if not fixed else None, "frozen" if not fixed else ""),
        "load": lambda t: (30 if not fixed else 15, "Load", "load", "spinning"),
        "io": lambda t: (21, "io-sock", "off" if not fixed else "dim", "starved" if not fixed else ""),
        "ocr": lambda t: (10, "OCR", "off" if not fixed else None, ""),
    }
    before = ["gate", "web", "load", "io", "ocr"]
    after = ["gate", "web", "io", "load", "ocr"]
    ladder(f, t, phase, rows, [(0, 0, before), (0.46, 0.56, after), (0.96, 1.0, before)], y=24, rh=25)


def m_verdicts(f, t, phase):
    reads = [("K7Q2291", "2027-08", "335431-3", True, ""),
             ("K7Q2219", "2027-08", "747400-0", False, "Wrong lot"),
             ("K7Q2291", "2027-08", "546459-9", True, ""),
             ("K7Q2291", "2026-08", "579507-5", False, "Wrong expiry")]
    i = int(t * len(reads))
    lot, exp, sn, ok, why = reads[i]
    if phase == "shapes":
        return
    x, y = 640, 52
    for r, (k, v, good) in enumerate((("Lot", lot, lot == "K7Q2291"), ("Exp", exp, exp == "2027-08"), ("SN", sn, True))):
        f.text(x, y + r * 40, k, 15, "ink2", 400, 100)
        f.text(x + 46, y + r * 40, v, 30, "ink" if good else "alarm", 600, 75)
    f.text(x + 250, y + 70, "Pass" if ok else "Reject", 84, "ink" if ok else "alarm", 800, 62)
    if why:
        f.text(x + 254, y + 100, why, 16, "alarm", 500, 100)


def m_packs(f, t, phase):
    cols, rws = 16, 3
    x, y, s, g = 640, 30, 26, 8
    random.seed(7)
    bad = {random.randrange(cols * rws) for _ in range(4)}
    n = cols * rws
    upto = int(ease(t / 0.85) * n)
    for i in range(n):
        cx, cy = x + (i % cols) * (s + g), y + (i // cols) * (s + g + 10)
        if phase != "shapes":
            continue
        f.rect(cx, cy, s, s * 0.8, "kraft")
        f.rect(cx + 4, cy + 6, s - 8, s * 0.8 - 10, "label")
        if i < upto:
            if i in bad:
                f.line([(cx + 9, cy + 8), (cx + s - 9, cy + s * 0.8 - 5)], "alarm", 2)
                f.line([(cx + s - 9, cy + 8), (cx + 9, cy + s * 0.8 - 5)], "alarm", 2)
            else:
                f.line([(cx + 8, cy + 12), (cx + 12, cy + 15), (cx + 18, cy + 8)], "ink", 2)


def m_terminal(f, t, phase):
    x, y, w, h = 620, 18, 540, 140
    cmd = "# cp carton_01.png /dev/ocr && cat /dev/ocr"
    out = ["LOT K7Q2291", "EXP 2027-08", "SN 335431-3"]
    if phase == "shapes":
        f.rect(x, y, w, h, "belt")
        return
    typed = int(min(1, t / 0.45) * len(cmd))
    f.text(x + 18, y + 32, cmd[:typed], 17, "label", mono=True)
    if typed < len(cmd) and int(t * 30) % 2 == 0:
        cw = f.tw(cmd[:typed], 17, mono=True)
        f.d.rectangle([x + 18 + cw + 2, y + 18, x + 18 + cw + 11, y + 35], fill=C["label"])
    for i, line in enumerate(out):
        if t > 0.5 + i * 0.06:
            f.text(x + 18, y + 62 + i * 24, line, 17, "label", mono=True)


def m_chart(f, t, phase):
    x, y, w, h = 690, 22, 470, 130
    def lat(u):  # one minute of gate delay, periodic in u
        u %= 1.0
        if 0.42 < u < 0.47:
            return 2.86e6
        return 3 + 2 * math.sin(u * 90) ** 2
    Y = lambda us: y + h - 8 - math.log10(max(1, us)) / 7 * (h - 16)
    if phase == "shapes":
        for us in (10, 1000, 1e6):
            f.rect(x + 50, Y(us), w - 50, 1, "rule")
        pts = []
        n = 160
        for i in range(n):
            u = t + i / n
            pts.append((x + 50 + i / (n - 1) * (w - 50), Y(lat(u)), lat(u) > 1000))
        for a, b in zip(pts, pts[1:]):
            f.line([a[:2], b[:2]], "alarm" if (a[2] or b[2]) else "ink", 2.2)
        return
    for us, s in ((10, "10 µs"), (1000, "1 ms"), (1e6, "1 s")):
        f.text(x + 42, Y(us) + 5, s, 14, "ink2", 400, 100, anchor="rs")


def m_grid27(f, t, phase):
    x, y, s, g = 650, 32, 26, 7
    upto = int(ease(t / 0.75) * 27)
    for i in range(27):
        cx, cy = x + (i % 9) * (s + g), y + (i // 9) * (s + g)
        if phase == "shapes":
            if i < upto:
                f.rect(cx, cy, s, s, "ink")
                f.line([(cx + 7, cy + 13), (cx + 11, cy + 18), (cx + 19, cy + 8)], "panel", 2.2)
            else:
                f.stroke_rect(cx, cy, s, s, "rule", 1.5)
    if phase == "text":
        f.text(x + 9 * (s + g) + 24, y + 58, f"{upto} / 27", 54, "ink", 800, 75)
        f.text(x + 9 * (s + g) + 26, y + 84, "identical to Linux", 17, "ink2", 400, 100)


def m_board(f, t, phase):
    x, y, w, h = 820, 30, 250, 120
    if phase == "shapes":
        f.rect(x, y, w, h, "ink2")
        f.rect(x + 90, y + 38, 54, 54, "ink")                 # SoC
        f.rect(x + 160, y + 46, 34, 24, "belt")
        for i in range(20):                                    # header pins
            f.circle(x + 18 + i * 11.5, y + 12, 2.6, "caution")
        f.rect(x + w - 6, y + 30, 22, 30, "rule")              # ports
        f.rect(x + w - 6, y + 70, 22, 30, "rule")
        f.circle(x + 20, y + h - 18, 4.5, "alarm" if int(t * 4) % 2 == 0 else "belt")
        # camera on a ribbon
        f.rect(x - 70, y + 52, 70, 8, "rule")
        f.rect(x - 120, y + 36, 50, 40, "ink")
        f.circle(x - 95, y + 56, 12, "belt")
        f.circle(x - 95, y + 56, 6, "ink2")
    else:
        f.text(x + 4, y + h + 26, "aarch64le", 16, "ink2", 500, 100)


SECTIONS = {
    "inspiration": ("Inspiration", m_scan, 4.0),
    "what-it-does": ("What it does", m_conveyor("ggbgbg", 6.0), 6.0),
    "how-i-built-it": ("How I built it", m_pipeline, 4.0),
    "technology": ("Technology", m_priorities, 5.0),
    "design": ("Design", m_verdicts, 4.0),
    "impact": ("Potential impact", m_packs, 4.0),
    "innovation": ("Innovation", m_terminal, 4.0),
    "challenges": ("Challenges", m_chart, 6.0),
    "accomplishments": ("Accomplishments", m_grid27, 4.0),
    "what-i-learned": ("What I learned", m_lesson, 5.0),
    "whats-next": ("What's next", m_board, 4.0),
}


def main():
    global FONT_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", required=True, help="Archivo[wdth,wght].ttf")
    ap.add_argument("--only", default="", help="comma-separated names")
    a = ap.parse_args()
    FONT_PATH = a.font
    os.makedirs(OUT, exist_ok=True)
    only = set(filter(None, a.only.split(",")))
    if not only or "hero" in only:
        hero()
    for name, (title, motif, loop_s) in SECTIONS.items():
        if not only or name in only:
            section(title, motif, name, loop_s=loop_s)


if __name__ == "__main__":
    main()
