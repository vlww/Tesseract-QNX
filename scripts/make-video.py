#!/usr/bin/env python3
"""Render the narrated demo video: motion graphics plus real QNX footage.

Graphics are drawn with cairo in the dashboard's palette and typeface. The
footage comes from scripts/record-footage.py, the narration and music mix
from video/audio (not in the repo: the music is licensed for the video only).

    pip install cairocffi cairosvg pillow numpy      # plus ffmpeg
    scripts/make-video.py --audio mix.m4a --oss oss.mov -o build/video.mp4
    scripts/make-video.py --stills 3,40.5,110 -o build/stills   # check frames

Icons: Tabler Icons (MIT), video/icons. Font: Archivo (OFL), video/fonts.
"""
import argparse
import importlib.util
import io
import json
import math
import os
import random
import subprocess
import sys
import time

import cairocffi as cairo
import cairosvg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VID = os.path.join(ROOT, "video")
W, H, FPS = 1920, 1080, 30
DUR = 178.5
XF = 0.25                                  # crossfade between shots
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT = os.path.join(VID, "fonts", "Archivo.ttf")

HEX = dict(ground="d3d6d0", panel="e2e4df", ink="1e2321", ink2="555c57", rule="aab0a8",
           belt="2e3431", kraft="bfa27a", alarm="c42d24", caution="d99c17", label="f4f4f1",
           ok="3b7d5a", white="ffffff", term="1e2321", add="8fc79f", rem="e8857c")
C = {k: tuple(int(v[i:i + 2], 16) / 255 for i in (0, 2, 4)) for k, v in HEX.items()}

spec = importlib.util.spec_from_file_location("banners", os.path.join(ROOT, "scripts", "make-banners.py"))
banners = importlib.util.module_from_spec(spec)
spec.loader.exec_module(banners)


# ------------------------------------------------------------------ easing --
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def p(t, a, d=0.4):
    return clamp((t - a) / d)


def eo(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def eio(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def back(x):
    x = clamp(x)
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def lerp(a, b, x):
    return a + (b - a) * x


def inout(t, a, b, d=0.35):
    """1 while a <= t < b, eased in at a and out at b."""
    return eo(p(t, a, d)) * (1 - eo(p(t, b - d, d)))


# ----------------------------------------------------------------- sprites --
_keep = []


def surf_rgba(arr):
    """HxWx4 straight RGBA uint8 -> cairo ARGB32 surface."""
    h, w = arr.shape[:2]
    a = arr[..., 3:4].astype(np.uint16)
    pre = (arr[..., :3].astype(np.uint16) * a // 255).astype(np.uint8)
    bgra = np.dstack([pre[..., 2], pre[..., 1], pre[..., 0], arr[..., 3]])
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, w)
    buf = np.zeros((h, stride), np.uint8)
    buf[:, :w * 4] = bgra.reshape(h, w * 4)
    data = bytearray(buf.tobytes())
    _keep.append(data)
    return cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, w, h, stride)


_fonts = {}


def pfont(size, wght=600, wdth=100, mono=False):
    key = (size, wght, wdth, mono)
    if key not in _fonts:
        if mono:
            _fonts[key] = ImageFont.truetype(MONO, size)
        else:
            f = ImageFont.truetype(FONT, size)
            f.set_variation_by_axes([wght, wdth])
            _fonts[key] = f
    return _fonts[key]


_spr = {}


def sprite(s, size, col, wght, wdth, mono):
    key = (s, size, col, wght, wdth, mono)
    if key not in _spr:
        f = pfont(size, wght, wdth, mono)
        x0, y0, x1, y1 = f.getbbox(s, anchor="ls")
        adv = f.getlength(s)
        pad = 4
        left = min(x0, 0)
        w = int(math.ceil(max(x1, adv) - left)) + 2 * pad
        h = int(math.ceil(y1 - y0)) + 2 * pad
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).text((pad - left, pad - y0), s, font=f, fill=255, anchor="ls")
        arr = np.zeros((h, w, 4), np.uint8)
        arr[..., 0], arr[..., 1], arr[..., 2] = (int(c * 255) for c in C[col])
        arr[..., 3] = np.array(m)
        _spr[key] = (surf_rgba(arr), pad - left, pad - y0, adv)
    return _spr[key]


def tw(s, size, wght=600, wdth=100, mono=False):
    return pfont(size, wght, wdth, mono).getlength(s)


_icons = {}


def icon_surf(name, size, col, sw):
    key = (name, size, col, sw)
    if key not in _icons:
        svg = open(os.path.join(VID, "icons", name + ".svg")).read()
        svg = svg.replace("currentColor", "#" + HEX[col]).replace('stroke-width="2"', f'stroke-width="{sw}"')
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=size, output_height=size)
        _icons[key] = surf_rgba(np.array(Image.open(io.BytesIO(png)).convert("RGBA")))
    return _icons[key]


_imgs = {}


def image(path):
    if path not in _imgs:
        _imgs[path] = surf_rgba(np.array(Image.open(path).convert("RGBA")))
    return _imgs[path]


# ------------------------------------------------------------------ canvas --
class G:
    def __init__(self):
        self.surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        self.cx = cairo.Context(self.surf)
        self.w, self.h = W, H

    def src(self, col, a=1.0):
        self.cx.set_source_rgba(*C[col], a)

    def fill(self, col, a=1.0):
        self.src(col, a)
        self.cx.paint()

    def path_rr(self, x, y, w, h, r):
        cx = self.cx
        r = min(r, w / 2, h / 2)
        if r <= 0:
            cx.rectangle(x, y, w, h)
            return
        cx.new_sub_path()
        cx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
        cx.close_path()

    def rect(self, x, y, w, h, col, a=1.0, r=0):
        if a <= 0:
            return
        self.src(col, a)
        self.path_rr(x, y, w, h, r)
        self.cx.fill()

    def stroke_rect(self, x, y, w, h, col, lw=2, a=1.0, r=0):
        if a <= 0:
            return
        self.src(col, a)
        self.cx.set_line_width(lw)
        self.path_rr(x, y, w, h, r)
        self.cx.stroke()

    def shadow(self, x, y, w, h, r=10, a=1.0):
        for i, (d, al) in enumerate(((18, 0.04), (10, 0.05), (4, 0.06))):
            self.rect(x - d / 2, y - d / 2 + 8, w + d, h + d, "ink", al * a, r + d / 2)

    def circle(self, x, y, r, col, a=1.0):
        if a <= 0 or r <= 0:
            return
        self.src(col, a)
        self.cx.arc(x, y, r, 0, 2 * math.pi)
        self.cx.fill()

    def ring(self, x, y, r, col, lw=3, a=1.0, frac=1.0, start=-math.pi / 2):
        if a <= 0 or r <= 0 or frac <= 0:
            return
        self.src(col, a)
        self.cx.set_line_width(lw)
        self.cx.new_sub_path()
        self.cx.arc(x, y, r, start, start + 2 * math.pi * frac)
        self.cx.stroke()

    def line(self, pts, col, lw=2, a=1.0, dash=None):
        if a <= 0:
            return
        cx = self.cx
        self.src(col, a)
        cx.set_line_width(lw)
        cx.set_line_cap(cairo.LINE_CAP_ROUND)
        cx.set_line_join(cairo.LINE_JOIN_ROUND)
        if dash:
            cx.set_dash(dash)
        cx.move_to(*pts[0])
        for q in pts[1:]:
            cx.line_to(*q)
        cx.stroke()
        cx.set_dash([])

    def stroke_rect_banner(self, x, y, w, h, col, lw=2, a=1.0):
        self.stroke_rect(x, y, w, h, col, lw, a)

    def poly(self, pts, col, a=1.0):
        if a <= 0:
            return
        self.src(col, a)
        self.cx.move_to(*pts[0])
        for q in pts[1:]:
            self.cx.line_to(*q)
        self.cx.close_path()
        self.cx.fill()

    def text(self, s, x, y, size, col="ink", wght=600, wdth=100, a=1.0, anchor="l", mono=False, sc=1.0,
             mid=False):
        """Draw s with its baseline at y (or its cap height centred on y with mid)."""
        if a <= 0 or not s or sc < 0.01:
            return 0
        surf, ox, oy, adv = sprite(s, size, col, wght, wdth, mono)
        dx = {"l": 0, "m": -adv / 2, "r": -adv}[anchor]
        cx = self.cx
        cx.save()
        cx.translate(x, y)
        cx.scale(sc, sc)
        if mid:
            cx.translate(0, size * 0.36)
        cx.set_source_surface(surf, dx - ox, -oy)
        cx.paint_with_alpha(a)
        cx.restore()
        return adv * sc

    def icon(self, name, x, y, size, col="ink", a=1.0, sc=1.0, sw=1.6, rot=0.0):
        if a <= 0 or sc < 0.01:
            return
        s = icon_surf(name, int(size), col, sw)
        cx = self.cx
        cx.save()
        cx.translate(x, y)
        cx.rotate(rot)
        cx.scale(sc, sc)
        cx.set_source_surface(s, -size / 2, -size / 2)
        cx.paint_with_alpha(a)
        cx.restore()

    def put(self, surf, src, dst, a=1.0, r=0, rot=0.0):
        """Draw the src rect of surf into the dst rect (both x, y, w, h)."""
        if a <= 0:
            return
        sx, sy, sw, sh = src
        dx, dy, dw, dh = dst
        cx = self.cx
        cx.save()
        if rot:
            cx.translate(dx + dw / 2, dy + dh / 2)
            cx.rotate(rot)
            cx.translate(-dx - dw / 2, -dy - dh / 2)
        self.path_rr(dx, dy, dw, dh, r)
        cx.clip()
        cx.translate(dx, dy)
        cx.scale(dw / sw, dh / sh)
        cx.translate(-sx, -sy)
        cx.set_source_surface(surf, 0, 0)
        cx.get_source().set_filter(cairo.FILTER_GOOD)
        cx.paint_with_alpha(a)
        cx.restore()

    def paint_surf(self, surf, a=1.0):
        self.cx.set_source_surface(surf, 0, 0)
        self.cx.paint_with_alpha(a)


# ---------------------------------------------------------------- footage --
class Clip:
    """Sequential frame reader: frame(t) returns the frame at source time t."""

    def __init__(self, path, w=W, h=H, name=None):
        self.path, self.w, self.h = path, w, h
        self.name = name or os.path.basename(path or "?")
        self.ok = bool(path) and os.path.exists(path)
        self.proc, self.t0, self.i, self.cur, self.surf = None, 0.0, -1, None, None

    def _open(self, t):
        if self.proc:
            self.proc.kill()
        self.t0 = max(0.0, t)
        vf = f"fps={FPS},scale={self.w}:{self.h}:flags=lanczos"
        self.proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{self.t0:.3f}", "-i", self.path,
                                      "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgra", "-"],
                                     stdout=subprocess.PIPE)
        self.i = -1

    def _read(self):
        n = self.w * self.h * 4
        b = self.proc.stdout.read(n)
        if len(b) < n:
            return False
        self.cur = bytearray(b)
        self.surf = cairo.ImageSurface.create_for_data(self.cur, cairo.FORMAT_ARGB32, self.w, self.h, self.w * 4)
        self.i += 1
        return True

    def frame(self, t):
        if not self.ok:
            return self.placeholder(t)
        t = max(0.0, t)
        now = self.t0 + self.i / FPS
        if self.proc is None or t < now - 0.02 or t > now + 3.0:
            self._open(t)
            self._read()
        while self.t0 + (self.i + 1) / FPS <= t + 1e-4:
            if not self._read():
                break
        return self.surf

    def placeholder(self, t):
        g = G.__new__(G)
        g.surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.w, self.h)
        g.cx = cairo.Context(g.surf)
        g.w, g.h = self.w, self.h
        g.fill("belt")
        for x in range(0, self.w, 120):
            g.rect(x, 0, 2, self.h, "ink2", 0.5)
        g.text(f"{self.name}  {t:6.2f}", 60, 120, 60, "label", 600)
        self.surf = g.surf
        return g.surf


def tmap(T, keys):
    """Piecewise-linear map from video time to source time; slope 1 outside."""
    if T <= keys[0][0]:
        return keys[0][1] + (T - keys[0][0])
    for (a, sa), (b, sb) in zip(keys, keys[1:]):
        if T <= b:
            return lerp(sa, sb, (T - a) / (b - a))
    return keys[-1][1] + (T - keys[-1][0])


# ------------------------------------------------------------- components --
def pill(g, x, y, s, size=34, bg="belt", fg="label", a=1.0, accent="caution", anchor="l", wght=600):
    """Label chip with an accent bar; (x, y) is its left (or centre) middle."""
    if a <= 0:
        return 0, 0
    padx, h = size * 0.62, size * 1.75
    w = tw(s, size, wght) + padx * 2 + (8 if accent else 0)
    if anchor == "m":
        x -= w / 2
    elif anchor == "r":
        x -= w
    g.rect(x, y - h / 2, w, h, bg, a * 0.96, 6)
    if accent:
        g.rect(x, y - h / 2, 8, h, accent, a, 0)
    g.text(s, x + padx + (8 if accent else 0), y, size, fg, wght, a=a, mid=True)
    return w, h


def callout(g, t, t0, target, at, s, t1=None, col="caution", size=38, anchor="l"):
    """Ring on target, leader line, then a chip at `at`."""
    k = eo(p(t, t0, 0.35))
    if t1 is not None:
        k *= 1 - eo(p(t, t1, 0.3))
    if k <= 0:
        return
    tx, ty = target
    ax, ay = at
    age = t - t0
    g.circle(tx, ty, 9, col, k)
    for j in range(2):
        ph = ((age + j * 0.6) % 1.2) / 1.2
        g.ring(tx, ty, 12 + ph * 34, col, 3, k * (1 - ph))
    ln = eo(p(t, t0 + 0.05, 0.3))
    ex, ey = lerp(tx, ax, ln), lerp(ty, ay, ln)
    g.line([(tx, ty), (ex, ey)], col, 3, k)
    if ln > 0.6:
        pill(g, ax, ay, s, size, a=k * eo(p(t, t0 + 0.2, 0.25)), accent=col, anchor=anchor)


def card(g, x, y, w, h, a=1.0, col="panel", r=10, shadow=True):
    if shadow:
        g.shadow(x, y, w, h, r, a)
    g.rect(x, y, w, h, col, a, r)


def window(g, surf, src, dst, a=1.0, title=None):
    """Footage in a flat window frame with a shadow."""
    x, y, w, h = dst
    bar = 34 if title is not None else 0
    g.shadow(x, y - bar, w, h + bar, 10, a)
    g.rect(x, y - bar, w, h + bar, "belt", a, 10)
    if bar:
        for i, c in enumerate(("rule", "rule", "rule")):
            g.circle(x + 22 + i * 22, y - bar / 2, 6, c, a * 0.8)
        g.text(title, x + w / 2, y - bar / 2, 20, "rule", 500, a=a, anchor="m", mid=True)
    g.put(surf, src, dst, a, 8 if not bar else 0)


def kicker(g, t, t0, s, x=120, y=110, t1=None, a=1.0):
    k = eo(p(t, t0, 0.4)) * a
    if t1 is not None:
        k *= 1 - eo(p(t, t1, 0.3))
    if k <= 0:
        return
    g.rect(x, y - 26, 8, 52, "caution", k)
    g.text(s, x + 26 + (1 - k) * 20, y, 44, "ink", 700, 106, a=k, mid=True)


def scanbeam(g, x0, x1, y0, y1, u, a=1.0, vertical=True):
    """Amber read beam sweeping from x0 to x1 at progress u (0..1)."""
    if u <= 0 or u >= 1 or a <= 0:
        return
    x = lerp(x0, x1, eio(u))
    fade = a * min(1, u * 6, (1 - u) * 6)
    g.rect(x - 30, y0, 30, y1 - y0, "caution", 0.12 * fade)
    g.rect(x - 3, y0, 6, y1 - y0, "caution", fade)


def obox(g, x, y, w, h, a, col="caution", lw=3):
    """OCR detection box: corners first, then the outline."""
    if a <= 0:
        return
    g.stroke_rect(x, y, w, h, col, lw, a * 0.85, 3)
    g.rect(x, y, w, h, col, 0.10 * a, 3)


def ladder_rows(g, t, rows, x, y, w, rh=88, gap=14, a=1.0):
    """rows: list of (label, prio, col, ypos, alpha, glow)."""
    for label, prio, col, pos, al, glow in rows:
        if al * a <= 0:
            continue
        yy = y + pos * (rh + gap)
        k = al * a
        if glow > 0:
            g.rect(x - 8, yy - 8, w + 16, rh + 16, "caution", 0.25 * glow * k, 14)
        g.rect(x, yy, w, rh, col, k, 8)
        fg = "label" if col in ("belt", "alarm", "ink", "ink2") else "ink"
        g.text(label, x + 34, yy + rh / 2, 40, fg, 650, a=k, mid=True)
        g.text(str(prio), x + w - 34, yy + rh / 2, 40, fg, 700, a=k, anchor="r", mid=True)


# ------------------------------------------------------------------ shots --
SIGN = os.path.join(ROOT, "tests", "images", "doc_sign.png")
CARTON = os.path.join(ROOT, "demo", "labels", "carton_01.png")
RNG = random.Random(7)
OCR_BARS = [RNG.uniform(70, 300) for _ in range(60)]


class Video:
    def __init__(self, footage, oss, captions=None):
        self.cues = []
        if captions:
            for blk in open(captions).read().strip().split("\n\n"):
                ln = blk.strip().split("\n")
                tt = [sum(float(x) * m for x, m in zip(v.replace(",", ".").split(":"), (3600, 60, 1)))
                      for v in ln[1].split(" --> ")]
                self.cues.append((tt[0], tt[1], " ".join(ln[2:])))
        fp = lambda n: os.path.join(footage, n + ".mp4")
        self.clips = {n: Clip(fp(n), name=n) for n in ("console", "tests", "ocrfs", "dash", "codelab", "pr")}
        self.oss = Clip(oss, 2016, 1208, "oss")
        mp = os.path.join(footage, "marks.json")
        self.m = json.load(open(mp)) if os.path.exists(mp) else {}
        d = lambda k, v: self.m.setdefault(k[0], {}).setdefault(k[1], v)
        for k, v in ((("console", "cmd"), 3.5), (("console", "enter"), 8.5), (("console", "out"), 20.0),
                     (("tests", "enter"), 0.3), (("tests", "result"), 120.0),
                     (("ocrfs", "cp"), 3.5), (("ocrfs", "enter"), 6.5), (("ocrfs", "out"), 12.0),
                     (("dash", "normal"), 20.0), (("dash", "below"), 50.0), (("dash", "above"), 102.0)):
            d(k, v)
        self.shots = [
            (0.0, 5.45, self.title), (5.45, 9.45, self.qnxoss),
            (9.45, 16.05, self.ocrdemo), (16.05, 28.0, self.fixes),
            (28.0, 30.0, self.prpage), (30.0, 34.45, self.console),
            (34.45, 37.1, self.why), (37.1, 39.45, self.medicine), (39.45, 42.35, self.billions),
            (42.35, 46.7, self.pack), (46.7, 53.95, self.who), (53.95, 60.4, self.fda),
            (60.4, 69.6, self.line_normal),
            (69.6, 81.1, self.industries), (81.1, 86.75, self.readact), (86.75, 90.7, self.builtfor),
            (90.7, 98.05, self.hardpart), (98.05, 102.4, self.twocomputers), (102.4, 108.55, self.priorities),
            (108.55, 118.9, self.line_below),
            (118.9, 124.3, self.rankwrong), (124.3, 134.15, self.line_above), (134.15, 141.3, self.ontop),
            (141.3, 145.8, self.service), (145.8, 152.75, self.bundled), (152.75, 156.1, self.devfile),
            (156.1, 160.85, self.ocrfs),
            (160.85, 166.9, self.tests), (166.9, 172.8, self.codelab),
            (172.8, DUR + 1, self.end),
        ]

    # ---------------------------------------------------------------- S1 --
    def title(self, g, t):
        g.fill("ground")
        word, size, wght, wdth = "Tesseract", 230, 800, 108
        adv = tw(word, size, wght, wdth)
        x0, base = (W - adv) / 2, 470
        u = p(t, 0.2, 1.3)
        beam = lerp(x0 - 40, x0 + adv + 40, eio(u))
        g.cx.save()
        g.cx.rectangle(0, 0, beam, H)
        g.cx.clip()
        g.text(word, x0, base, size, "ink", wght, wdth)
        g.cx.restore()
        f = pfont(size, wght, wdth)
        cap_y = base + f.getbbox("H", anchor="ls")[1]
        kb = eo(p(t, 1.45, 0.45))
        if kb > 0:
            pad, L = 26, 46
            bx0, by0 = x0 - pad - (1 - kb) * 20, cap_y - pad - (1 - kb) * 20
            bx1, by1 = x0 + adv + pad + (1 - kb) * 20, base + pad + (1 - kb) * 20
            for cx_, cy_, dx, dy in ((bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)):
                g.line([(cx_ + dx * L, cy_), (cx_, cy_), (cx_, cy_ + dy * L)], "caution", 5, kb)
        scanbeam(g, x0 - 40, x0 + adv + 40, base - 250, base + 70, u)
        k = eo(p(t, 0.95, 0.5))
        g.text("The most widely used open source OCR engine", W / 2, 590 + (1 - k) * 18, 54, "ink2", 500,
               anchor="m", a=k)
        names = ["file-text", "receipt", "books", "license", "road-sign", "world"]
        for i, n in enumerate(names):
            t0 = 2.7 + i * 0.25 if n != "world" else 3.55
            s = back(p(t, t0, 0.45))
            x = W / 2 + (i - 2.5) * 170
            hl = n == "world"
            g.circle(x, 730, 58 * s, "belt" if hl else "panel")
            g.icon(n, x, 730, 64, "label" if hl else "ink2", sc=s, sw=1.5)
        banners.draw_line(g, (t % 6.0) / 6.0, 0, W, 1010, 560, 1360, "gggbggbg", 6.0, k=1.6)

    def qnxoss(self, g, t):
        g.fill("belt")
        src_t = t - 4.5
        fr = self.oss.frame(src_t)
        z = eio(p(t, 6.95, 1.0))
        full_src = (0, 0, 2016, 1208)
        zoom_src = (100, 150, 833, 469)
        s = tuple(lerp(a, b, z) for a, b in zip(full_src, zoom_src))
        d0 = (150, 55, 1620, 970)
        d1 = (0, 0, W, H)
        d = tuple(lerp(a, b, z) for a, b in zip(d0, d1))
        if z < 1:
            g.shadow(*d, 10, 1 - z)
        g.put(fr, s, d, 1, 10 * (1 - z))
        # the "Records Found: 0" line, scaled coordinates
        rx0, ry0, rx1, ry1 = 168, 348, 346, 392
        X = lambda x: d[0] + (x - s[0]) * d[2] / s[2]
        Y = lambda y: d[1] + (y - s[1]) * d[3] / s[3]
        k = eo(p(t, 7.75, 0.35))
        if k > 0 and src_t > 3.1:
            g.stroke_rect(X(rx0) - 14, Y(ry0) - 10, X(rx1) - X(rx0) + 28, Y(ry1) - Y(ry0) + 20, "alarm", 6, k, 10)
            pill(g, X(rx1) + 50, (Y(ry0) + Y(ry1)) / 2, "Not on QNX 8.0", 40, "alarm", "white", k, accent=None)

    # ---------------------------------------------------------------- S2 --
    def ported(self, g, t):
        g.fill("ground")
        m = eio(p(t, 10.15, 0.55))
        k1 = eo(p(t, 9.5, 0.4))
        bx, by, bw, bh = 1060, 370, 560, 340
        card(g, bx, by, bw, bh, eo(p(t, 9.6, 0.4)), "belt")
        g.text("QNX 8.0", bx + bw / 2, by + 110, 76, "label", 800, 108, anchor="m", a=eo(p(t, 9.6, 0.4)), mid=True)
        tx = lerp(300, bx + 70, m)
        ty = lerp(430, by + 180, m)
        tw_ = lerp(520, 420, m)
        card(g, tx, ty, tw_, 120 if m > 0 else 220, k1, "panel")
        sz = lerp(70, 50, m)
        g.text("Tesseract", tx + tw_ / 2, ty + (60 if m > 0 else 110), sz, "ink", 800, 108, anchor="m", a=k1, mid=True)
        if m == 0:
            g.line([(860, 540), (1000 * k1 + 860 * (1 - k1), 540)], "ink2", 6, k1)
            g.poly([(1010, 540), (985, 525), (985, 555)], "ink2", k1)
        s = back(p(t, 10.7, 0.45))
        g.circle(bx + bw - 30, by + 30, 46 * s, "caution")
        g.line([(bx + bw - 50, by + 30), (bx + bw - 34, by + 46), (bx + bw - 8, by + 14)], "ink", 8, s)

    # real output of /dev/ocr.json on QNX for demo/labels/carton_01.png
    OCR = [(64, 197, 64, 30, 92, "LOT"), (176, 200, 157, 35, 89, "K7Q2291"), (62, 247, 65, 30, 93, "EXP"),
           (175, 249, 157, 33, 96, "2027-08"), (66, 296, 42, 30, 68, "SN"), (179, 298, 180, 34, 68, "335431-3")]

    def binarized(self):
        if not hasattr(self, "_bin"):
            gimg = np.array(Image.open(CARTON).convert("L"))
            hist = np.bincount(gimg.ravel(), minlength=256).astype(float)
            tot, sm = gimg.size, np.dot(np.arange(256), hist)
            best, thr, wb, sb = 0, 128, 0.0, 0.0
            for k in range(256):
                wb += hist[k]
                if wb == 0 or wb == tot:
                    continue
                sb += k * hist[k]
                mb, mf = sb / wb, (sm - sb) / (tot - wb)
                v = wb * (tot - wb) * (mb - mf) ** 2
                if v > best:
                    best, thr = v, k
            b = np.where(gimg > thr, 255, 0).astype(np.uint8)
            rgba = np.dstack([b, b, b, np.full_like(b, 255)])
            self._bin = surf_rgba(rgba)
        return self._bin

    def ocrdemo(self, g, t):
        g.fill("ground")
        sc, ox, oy = 1.2, 80, 160
        X = lambda v: ox + v * sc
        Y = lambda v: oy + v * sc
        k = eo(p(t, 9.45, 0.45))
        iw, ih = 820 * sc, 440 * sc
        g.shadow(ox, oy, iw, ih, 6, k)
        g.put(image(CARTON), (0, 0, 820, 440), (ox - (1 - k) * 60, oy, iw, ih), k, 6)
        # region of interest
        rx0, ry0, rx1, ry1 = 44, 180, 380, 350
        kr = eo(p(t, 9.95, 0.4))
        if kr > 0:
            g.stroke_rect(X(rx0), Y(ry0), (rx1 - rx0) * sc * kr, (ry1 - ry0) * sc, "caution", 3, kr, 4)
        # binarize the region, left to right
        u = eio(p(t, 10.55, 0.8))
        if u > 0:
            g.cx.save()
            g.cx.rectangle(X(rx0), Y(ry0), (rx1 - rx0) * sc * u, (ry1 - ry0) * sc)
            g.cx.clip()
            g.put(self.binarized(), (0, 0, 820, 440), (ox, oy, iw, ih), 1)
            g.cx.restore()
            if u < 1:
                xx = X(rx0) + (rx1 - rx0) * sc * u
                g.rect(xx - 3, Y(ry0), 6, (ry1 - ry0) * sc, "caution", 1)
        if kr > 0:
            pill(g, X(rx1) + 3, Y(ry0) - 18, "ROI", 18, bg="caution", fg="ink", a=kr, accent=None, anchor="r", wght=700)
        # word boxes with confidence
        for i, (x, y, w, h, conf, s) in enumerate(self.OCR):
            kb = eo(p(t, 11.45 + i * 0.22, 0.25))
            if kb <= 0:
                continue
            g.stroke_rect(X(x) - 5, Y(y) - 5, w * sc + 10, h * sc + 10, "caution", 3, kb, 3)
            g.rect(X(x) - 5, Y(y) - 5, w * sc + 10, h * sc + 10, "caution", 0.12 * kb, 3)
            pill(g, X(x) + w * sc + 10, Y(y) - 4, str(conf), 18, a=kb, accent=None, wght=700)
        # right panel
        px, py, pw = 1110, 160, 740
        kp = eo(p(t, 9.55, 0.45))
        card(g, px, py, pw, 528, kp, "belt")
        g.text("OCR on QNX 8.0", px + 40, py + 62, 44, "label", 800, 106, a=kp, mid=True)
        g.text("Tesseract 5.5.5  /dev/ocr.json", px + 40, py + 112, 24, "rule", mono=True, a=kp, mid=True)
        lines = [("LOT K7Q2291", 89, "matches batch", 13.3), ("EXP 2027-08", 93, "matches batch", 13.65),
                 ("SN 335431-3", 68, "check digit ok", 14.0)]
        for i, (txt, conf, chk, tc) in enumerate(lines):
            t0 = 11.7 + i * 0.44
            n = int(len(txt) * clamp((t - t0) / 0.45))
            y = py + 205 + i * 92
            if n > 0:
                g.text(txt[:n], px + 40, y, 38, "label", 700, mono=True, mid=True)
            kc = eo(p(t, t0 + 0.4, 0.4))
            g.rect(px + 330, y - 6, 100, 12, "ink2", kc, 6)
            g.rect(px + 330, y - 6, 100 * conf / 100 * kc, 12, "caution" if conf < 80 else "rule", kc, 6)
            g.text(f"{conf}", px + 442, y, 22, "rule", 600, mono=True, a=kc, mid=True)
            kk = back(p(t, tc, 0.4))
            if kk > 0.01:
                g.circle(px + 508, y, 17 * kk, "ok")
                g.line([(px + 500, y), (px + 506, y + 6), (px + 517, y - 6)], "white", 4, kk)
                g.text(chk, px + 534, y, 24, "label", 500, a=eo(p(t, tc + 0.1, 0.3)), mid=True)
        kpass = back(p(t, 14.55, 0.5))
        if kpass > 0.01:
            g.rect(px + 40, py + 438, pw - 80, 70, "ok", kpass, 8)
            g.text("PASS", px + pw / 2, py + 473, 48, "white", 800, 110, anchor="m", mid=True, sc=kpass)
        # cross-compile strip
        kband = eo(p(t, 11.45, 0.4))
        if kband > 0:
            g.rect(0, 800, W, 190, "belt", 0.97 * kband)
            g.text("Cross-compiled with the QNX toolchain", 80, 845, 26, "rule", 600, a=kband, mid=True)
            items = [("Tesseract 5.5.5", 11.55, "panel"), ("Leptonica 1.87.0", 13.15, "panel"),
                     ("libpng 1.6.47", 13.3, "panel"), ("zlib 1.3.1", 13.45, "panel"),
                     ("->", 14.35, None), ("qcc, SDP 8.0", 14.4, "caution"), ("->", 14.95, None),
                     ("x86_64", 15.0, "label"), ("aarch64", 15.15, "label")]
            x = 80
            for s_, t0, bg in items:
                ki = eo(p(t, t0, 0.35))
                if bg is None:
                    if ki > 0:
                        g.line([(x, 925), (x + 44 * ki, 925)], "rule", 4, ki)
                        g.poly([(x + 52 * ki, 925), (x + 40 * ki, 916), (x + 40 * ki, 934)], "rule", ki)
                    x += 70
                    continue
                w_, h_ = pill(g, x, 925 + (1 - ki) * 16, s_, 30, bg=bg, fg="ink", a=ki, accent=None, wght=650)
                x += tw(s_, 30, 650) + 30 * 0.62 * 2 + 20

    def fixes(self, g, t):
        fr = self.clips["dash"].frame(self.m["dash"].get("calm", 90.4) + (t - 16.05))
        g.put(fr, (0, 0, W, H), (0, 0, W, H))
        g.fill("ground", 0.84)
        cards = [
            (16.05, "ban", ["Skip test runs", "when cross-compiling"],
             ["- try_run(LEPT_TIFF ...)", "+ if(CMAKE_CROSSCOMPILING)", "+   skip the run test"]),
            (20.6, "arrows-split" if os.path.exists(os.path.join(VID, "icons", "arrows-split.svg")) else "stack-2",
             ["Use QNX's built-in", "threading"],
             ["- set(LIB_pthread pthread)", "+ find_package(Threads)", "+ Threads::Threads"]),
            (22.7, "cpu", ["Patch ARM math code", "for the QNX compiler"],
             ["- #if __GNUC__ >= 10", "+ #if __GNUC__ >= 13", "+ #elif __GNUC__ >= 10"]),
        ]
        merge = eio(p(t, 26.1, 0.8))
        cw, ch, y0 = 520, 560, 250
        for i, (t0, ic, title, diff) in enumerate(cards):
            k = eo(p(t, t0, 0.45))
            if k <= 0:
                continue
            x = 120 + i * 600
            y = y0 + (1 - k) * 50
            a = k
            if merge > 0:
                if i == 2:
                    a = k * (1 - merge)
                else:
                    x = lerp(x, 700 - 40 + i * 80, merge)
                    y = lerp(y, 300 + i * 30, merge)
                    a = k * (1 - eo(p(t, 26.6, 0.4)))
            if a <= 0:
                continue
            card(g, x, y, cw, ch, a, "panel")
            g.circle(x + 70, y + 80, 42, "belt", a)
            g.icon(ic, x + 70, y + 80, 48, "caution", a, sw=1.8)
            for j, ln in enumerate(title):
                g.text(ln, x + 40, y + 180 + j * 52, 42, "ink", 700, 102, a=a, mid=True)
            g.rect(x + 30, y + 300, cw - 60, 220, "term", a, 8)
            rev = eo(p(t, t0 + 0.35, 0.9))
            for j, ln in enumerate(diff):
                col = "rem" if ln.startswith("-") else "add"
                g.cx.save()
                g.cx.rectangle(x + 30, y + 300, 40 + (cw - 100) * clamp(rev * 3 - j), 220)
                g.cx.clip()
                g.text(ln, x + 50, y + 350 + j * 60, 27, col, mono=True, a=a, mid=True)
                g.cx.restore()
        # the pull request
        k = back(p(t, 26.75, 0.55))
        if k > 0.01:
            x, y, w, h = 460, 330, 1000, 420
            g.cx.save()
            g.cx.translate(W / 2, y + h / 2)
            g.cx.scale(k, k)
            g.cx.translate(-W / 2, -y - h / 2)
            card(g, x, y, w, h, 1, "belt")
            g.icon("git-pull-request", x + 120, y + 140, 110, "caution", sw=1.6)
            g.text("Pull request #4802", x + 220, y + 140, 64, "label", 800, 104, mid=True)
            g.text("tesseract-ocr/tesseract", x + 220, y + 225, 40, "rule", 500, mid=True)
            for j, s in enumerate(("Skip test runs when cross-compiling", "Use the platform's thread library")):
                g.text("+ " + s, x + 120, y + 300 + j * 50, 30, "add", 500, mid=True)
            g.cx.restore()

    def prpage(self, g, t):
        g.fill("ground")
        fr = self.clips["pr"].frame(t - 28.0 + 0.3)
        z = eio(p(t, 28.0, 2.2))
        src = (0, 0, lerp(1920, 1400, z), lerp(1080, 788, z))
        window(g, fr, src, (130, 90, 1660, 934), 1, "github.com/tesseract-ocr/tesseract/pull/4802")

    # photo: "Caution forklift traffic" sign, Sakonnet Vineyards (public domain, Wikimedia Commons)
    PHOTO = os.path.join(VID, "photos", "forklift_sign.jpg")
    CROP = (344, 254, 576, 560)          # region handed to Tesseract, in photo pixels
    SIGN_WORDS = [(12, 24, 209, 59, 96, "CAUTION"), (53, 129, 127, 38, 96, "FORKLIFT"),   # Tesseract TSV on QNX
                  (61, 176, 109, 38, 96, "TRAFFIC"), (58, 231, 49, 26, 93, "KEEP"), (115, 231, 60, 26, 93, "CLEAR")]

    def console(self, g, t):
        g.fill("ground")
        m = self.m["console"]
        src_t = tmap(t, [(30.0, m["cmd"] - 0.2), (31.0, m["enter"] + 0.1), (32.1, m["out"]), (33.0, m["out"] + 0.9)])
        fr = self.clips["console"].frame(src_t)
        k = eo(p(t, 30.0, 0.5))
        # the photo
        px, py, pw = 70, 200, 900
        ph = pw * 853 / 1280
        sc = pw / 1280
        z = eio(p(t, 30.2, 0.9))
        src = tuple(lerp(a_, b_, z) for a_, b_ in zip((0, 0, 1280, 853), (213, 180, 690, 460)))
        sc = pw / src[2]
        g.shadow(px, py, pw, ph, 6, k)
        if os.path.exists(self.PHOTO):
            g.put(image(self.PHOTO), src, (px - (1 - k) * 60, py, pw, ph), k, 6)
        else:
            g.rect(px, py, pw, ph, "kraft", k, 6)
        X = lambda v: px + (v - src[0]) * sc
        Y = lambda v: py + (v - src[1]) * sc
        cx0, cy0, cx1, cy1 = self.CROP
        kr = eo(p(t, 30.9, 0.4))
        if kr > 0:
            g.stroke_rect(X(cx0) - 4, Y(cy0) - 4, (cx1 - cx0) * sc + 8, (cy1 - cy0) * sc + 8, "caution", 4, kr, 4)
            pill(g, X(cx0) - 4, Y(cy0) - 28, "region of interest", 20, bg="caution", fg="ink", a=kr,
                 accent=None, wght=700)
        u = p(t, 31.1, 0.9)
        scanbeam(g, X(cx0), X(cx1), Y(cy0) - 10, Y(cy1) + 10, u, kr)
        for i, (x, y, w, h, conf, s_) in enumerate(self.SIGN_WORDS):
            kb = eo(p(t, 31.6 + i * 0.18, 0.25))
            if kb <= 0:
                continue
            bx, by = X(cx0 + x), Y(cy0 + y)
            g.stroke_rect(bx - 4, by - 4, w * sc + 8, h * sc + 8, "caution", 3, kb, 3)
            g.rect(bx - 4, by - 4, w * sc + 8, h * sc + 8, "caution", 0.12 * kb, 3)
            if s_ != "KEEP":
                pill(g, bx + w * sc + 8, by - 2, str(conf), 18, a=kb, accent=None, wght=700)
        pill(g, px, py + ph + 40, "Real photo, read by Tesseract on QNX", 26, a=eo(p(t, 30.6, 0.4)))
        # QNX console
        window(g, fr, (0, 0, 1500, 844), (1010 + (1 - k) * 60, 290, 850, 478), k, "QNX 8.0 console")

    # ---------------------------------------------------------------- S3 --
    def why(self, g, t):
        g.fill("ground")
        k1 = eo(p(t, 34.5, 0.4))
        up = eio(p(t, 35.7, 0.5))
        s = back(p(t, 34.55, 0.4))
        y = lerp(540, 330, up)
        g.circle(W / 2 - 230, y, 44 * s, "belt")
        g.line([(W / 2 - 252, y), (W / 2 - 236, y + 16), (W / 2 - 206, y - 14)], "caution", 8, s)
        g.text("It works.", W / 2 - 160, y, lerp(96, 64, up), "ink", 800, 106, a=k1, mid=True)
        k2 = eo(p(t, 35.75, 0.45))
        g.text("Why does it matter?", W / 2, 600 + (1 - k2) * 30, 120, "ink", 800, 108, anchor="m", a=k2, mid=True)

    def medicine(self, g, t):
        g.fill("ground")
        ics = ["pill", "prescription", "first-aid-kit", "medicine-syrup"]
        for i, n in enumerate(ics):
            s = back(p(t, 37.25 + i * 0.12, 0.45))
            x = W / 2 + (i - 1.5) * 240
            g.circle(x, 430, 92 * s, "belt" if i == 1 else "panel")
            g.icon(n, x, 430, 100, "label" if i == 1 else "ink", sc=s, sw=1.4)
        k = eo(p(t, 37.4, 0.5))
        g.text("Medicine", W / 2, 700 + (1 - k) * 25, 110, "ink", 800, 108, anchor="m", a=k, mid=True)

    def billions(self, g, t):
        g.fill("ground")
        u = eo(p(t, 39.6, 1.5))
        cols, rows = 26, 11
        n = int(u * cols * rows)
        for i in range(cols * rows):
            if i >= n:
                break
            c, r = i % cols, i // cols
            x, y = 75 + c * 71, 90 + r * 88
            if 300 < x < 1620 and 290 < y < 790:
                continue
            g.icon("prescription", x, y, 40, "rule", 0.9, sw=1.5)
        k = eo(p(t, 39.6, 0.4))
        g.text("almost", W / 2, 380, 48, "ink2", 600, anchor="m", a=k, mid=True)
        v = 6 * u
        g.text(f"{int(round(v)) if u >= 1 else int(v)} billion", W / 2, 520, 190, "ink", 800, 110,
               anchor="m", a=k, mid=True)
        k2 = eo(p(t, 40.3, 0.5))
        g.text("prescriptions a year in the US", W / 2, 680 + (1 - k2) * 20, 52, "ink2", 600, anchor="m", a=k2,
               mid=True)

    def pack(self, g, t):
        g.fill("ground")
        k = eo(p(t, 42.35, 0.5))
        sc = 1.18
        lw, lh = 820 * sc, 440 * sc
        x, y = 170 + (1 - k) * -80, 250
        # carton
        g.shadow(x - 60, y - 70, lw + 120, lh + 140, 6, k)
        g.rect(x - 60, y - 70, lw + 120, lh + 140, "kraft", k, 6)
        g.rect(x - 60, y - 70, lw + 120, 18, "ink", 0.12 * k)
        g.put(image(CARTON), (22, 18, 780, 405), (x - 8, y - 10, 780 * sc, 405 * sc), k, 4)
        rows = [(43.1, "Lot number", (55, 190, 350, 240)), (43.85, "Expiry date", (55, 240, 345, 292)),
                (44.95, "Serial number", (55, 288, 370, 342))]
        for i, (t0, s, (bx0, by0, bx1, by1)) in enumerate(rows):
            kb = eo(p(t, t0, 0.3))
            X = lambda v: x - 8 + (v - 22) * sc
            Y = lambda v: y - 10 + (v - 18) * sc
            obox(g, X(bx0) - 6, Y(by0) - 4, X(bx1) - X(bx0) + 12, Y(by1) - Y(by0) + 8, kb, lw=4)
            if kb > 0:
                ty = 360 + i * 150
                g.line([(X(bx1) + 6, (Y(by0) + Y(by1)) / 2), (1380, ty)], "caution", 3, kb)
                pill(g, 1390, ty, s, 42, a=kb)

    def who(self, g, t):
        g.fill("ground")
        bad = 6
        flag = eo(p(t, 48.45, 0.4))
        for i in range(10):
            s = back(p(t, 46.8 + i * 0.07, 0.4))
            x = 240 + i * 160
            lift = 30 * flag if i == bad else 0
            red = i == bad and flag > 0
            g.rect(x - 58, 470 - lift - 70 * s, 116, 140 * s, "alarm" if red else "kraft", s, 8)
            g.rect(x - 44, 470 - lift - 30 * s, 88, 60 * s, "label", s * (0.9 if not red else 1), 4)
            g.icon("pill", x, 470 - lift, 40, "alarm" if red else "ink2", s if s > 0.5 else 0, sw=2)
        k = eo(p(t, 48.45, 0.45))
        g.text("1 in 10", W / 2, 230 + (1 - k) * 20, 150, "alarm", 800, 110, anchor="m", a=k, mid=True)
        k2 = eo(p(t, 50.65, 0.45))
        g.text("medicines substandard or fake", W / 2, 690, 54, "ink", 650, anchor="m", a=k2, mid=True)
        g.text("WHO estimate, low- and middle-income countries", W / 2, 760, 30, "ink2", 500, anchor="m",
               a=k2, mid=True)
        k3 = back(p(t, 52.45, 0.45))
        if k3 > 0:
            x = 240 + bad * 160
            g.circle(x + 62, 360, 52 * k3, "belt")
            g.icon("shield-check", x + 62, 360, 60, "caution", sc=k3, sw=1.8)
            pill(g, W / 2, 900, "Serial numbers catch fakes", 42, a=eo(p(t, 52.6, 0.4)), anchor="m")

    def fda(self, g, t):
        g.fill("ground")
        cx_, cy, r = 600, 540, 250
        k = eo(p(t, 54.0, 0.7))
        g.ring(cx_, cy, r, "rule", 80, 1, k)
        f = 0.31 * eo(p(t, 56.25, 0.9))
        g.ring(cx_, cy, r, "alarm", 80, 1, f)
        if f > 0:
            g.text("≈ 1/3", cx_, cy, 120, "ink", 800, 106, anchor="m", mid=True, a=eo(p(t, 56.3, 0.5)))
        k1 = eo(p(t, 54.7, 0.45))
        g.text("FDA recall analysis", 1000, 300, 34, "ink2", 500, a=k1, mid=True)
        k2 = eo(p(t, 57.1, 0.45))
        g.text("of tablet recalls", 1000, 420 + (1 - k2) * 20, 72, "ink", 800, 106, a=k2, mid=True)
        k3 = eo(p(t, 58.35, 0.45))
        g.text("came from packaging", 1000, 560 + (1 - k3) * 20, 56, "alarm", 700, a=k3, mid=True)
        g.text("and labeling mistakes", 1000, 630 + (1 - k3) * 20, 56, "alarm", 700, a=k3, mid=True)
        for i, n in enumerate(("tag", "barcode", "calendar-event")):
            s = back(p(t, 58.7 + i * 0.12, 0.4))
            g.circle(1050 + i * 130, 790, 50 * s, "panel")
            g.icon(n, 1050 + i * 130, 790, 54, "ink", sc=s)

    # dashboard: coordinates in the 1920x1080 footage
    DASH = dict(camera=(287, 290), fields=(815, 688), label=(349, 807), gate=(1227, 262), flap=(1227, 385),
                bin=(1227, 513), delay=(1357, 647), load=(1360, 878), top=(1360, 770), belt=(1650, 372))

    def dashboard(self, g, t, src_t, z=None):
        g.fill("ground")
        fr = self.clips["dash"].frame(src_t)
        g.put(fr, (0, 0, W, H), (0, 0, W, H))

    def line_normal(self, g, t):
        D = self.DASH
        self.dashboard(g, t, self.m["dash"]["normal"] + (t - 60.4))
        pill(g, 60, 64, "A packaging line, running on QNX", 34, a=inout(t, 60.6, 63.0))
        callout(g, t, 63.0, D["camera"], (420, 150), "Camera reads every carton", t1=69.4)
        callout(g, t, 65.0, D["fields"], (900, 580), "Checked against the batch record", t1=69.4)
        callout(g, t, 66.9, D["bin"], (1330, 470), "Wrong ones pulled off", t1=69.4, col="alarm")

    # ---------------------------------------------------------------- S4 --
    def industries(self, g, t):
        g.fill("ground")
        tiles = [(69.6, "Medicine", "pill", ["LOT", "K7Q2291"]),
                 (72.1, "Food", "milk", ["BEST BY", "03 14 2027"]),
                 (75.35, "Cars", "car", ["PART NO", "8K0 615 301"]),
                 (78.8, "Warehouses", "building-warehouse", ["SHIP TO", "DOCK 14 BAY C"])]
        w, h, gap = 405, 600, 40
        x0 = (W - 4 * w - 3 * gap) / 2
        for i, (t0, name, ic, lab) in enumerate(tiles):
            k = eo(p(t, t0, 0.5))
            if k <= 0:
                continue
            x, y = x0 + i * (w + gap), 230 + (1 - k) * 60
            if i == 0:
                m = eio(p(t, 70.3, 0.7))
                x = lerp(W / 2 - w / 2, x0, m)
                y = 230
                k = 1 - 0.45 * eo(p(t, 71.4, 0.6))
            card(g, x, y, w, h, k, "panel")
            g.icon(ic, x + w / 2, y + 140, 140, "ink", k, sw=1.3)
            g.text(name, x + w / 2, y + 290, 56, "ink", 800, 106, anchor="m", a=k, mid=True)
            lx, ly, lw, lh = x + 45, y + 380, w - 90, 170
            g.rect(lx, ly, lw, lh, "label", k, 6)
            g.stroke_rect(lx, ly, lw, lh, "ink", 2, k, 6)
            g.text(lab[0], lx + 24, ly + 50, 26, "ink2", 600, mono=True, a=k, mid=True)
            g.text(lab[1], lx + 24, ly + 100, 34, "ink", 700, mono=True, a=k, mid=True)
            if i == 3:
                for b in range(24):
                    g.rect(lx + 24 + b * 11, ly + 130, 3 if b % 3 else 6, 24, "ink", k)
            if i == 0:
                continue
            u = p(t, t0 + 0.6, 1.0)
            scanbeam(g, lx, lx + lw, ly - 10, ly + lh + 10, u, k)
            kb = eo(p(t, t0 + 1.2, 0.3))
            obox(g, lx + 16, ly + 76, tw(lab[1], 34, 700, mono=True) + 16, 46, kb)

    def readact(self, g, t):
        g.fill("ground")
        steps = [(81.3, "scan", "Read"), (82.5, "cpu", "Decide"), (83.2, "bolt", "Act")]
        for i, (t0, ic, s) in enumerate(steps):
            sc = back(p(t, t0, 0.45))
            x = W / 2 + (i - 1) * 480
            g.circle(x, 430, 120 * sc, "belt" if i == 2 else "panel")
            g.icon(ic, x, 430, 120, "caution" if i == 2 else "ink", sc=sc, sw=1.5)
            g.text(s, x, 620, 60, "ink", 800, anchor="m", a=eo(p(t, t0 + 0.1, 0.4)), mid=True)
            if i < 2:
                k = eo(p(t, steps[i + 1][0] - 0.2, 0.4))
                x1 = x + 140
                x2 = x + 340
                g.line([(x1, 430), (lerp(x1, x2, k), 430)], "rule", 6, k)
                if k >= 1:
                    ph = ((t * 2.2) + i * 0.5) % 1
                    g.circle(lerp(x1, x2, ph), 430, 10, "kraft")
        k = eo(p(t, 83.65, 0.45))
        pill(g, W / 2, 760, "Instantly", 44, a=k, anchor="m")
        k2 = eo(p(t, 84.4, 0.5))
        for i, n in enumerate(("pill", "milk", "car", "truck", "package")):
            g.icon(n, W / 2 + (i - 2) * 120, 900, 64, "ink2", k2 * 0.9)

    def builtfor(self, g, t):
        g.fill("belt")
        k = eo(p(t, 87.0, 0.6))
        g.text("QNX", W / 2, 430 + (1 - k) * 30, 260, "label", 800, 112, anchor="m", a=k, mid=True)
        k2 = eo(p(t, 87.6, 0.5))
        g.text("The real-time OS for machines that act", W / 2, 640, 50, "rule", 500, anchor="m", a=k2, mid=True)
        for i, n in enumerate(("car", "first-aid-kit", "settings-automation", "truck")):
            s = back(p(t, 88.1 + i * 0.12, 0.4))
            g.icon(n, W / 2 + (i - 1.5) * 170, 820, 80, "caution", sc=s, sw=1.4)

    # ---------------------------------------------------------------- S5 --
    def hardpart(self, g, t):
        g.fill("ground")
        kicker(g, t, 90.95, "The hard part")
        x0, x1 = 520, 1800
        speed = 230
        # OCR lane
        k1 = eo(p(t, 92.3, 0.5))
        y1 = 380
        g.icon("scan", 180, y1, 70, "ink", k1)
        g.text("Read label", 240, y1, 40, "ink", 700, a=k1, mid=True)
        g.rect(x0, y1 - 2, x1 - x0, 4, "rule", k1)
        k2 = eo(p(t, 95.3, 0.5))
        y2 = 700
        g.icon("clock-bolt", 180, y2, 70, "ink", k2)
        g.text("Fire gate", 240, y2, 40, "ink", 700, a=k2, mid=True)
        g.rect(x0, y2 - 2, x1 - x0, 4, "rule", k2)
        g.cx.save()
        g.cx.rectangle(x0, 0, x1 - x0, H)
        g.cx.clip()
        off = (t - 92.0) * speed
        pos = x1 + 40 - off
        for i, wbar in enumerate(OCR_BARS):
            if pos > x1 + 400:
                break
            if pos + wbar > x0:
                g.rect(pos, y1 - 50, wbar, 100, "kraft", k1, 6)
            pos += wbar + 30
        period = 240
        start = x1 + 40 - ((t - 92.0) * speed) % period
        xx = start - period * 12
        while xx < x1 + 40:
            if xx > x0:
                g.rect(xx - 4, y2 - 70, 8, 140, "caution", k2, 3)
            xx += period
        g.cx.restore()
        k3 = eo(p(t, 93.9, 0.4))
        g.text("different every carton", x0, y1 + 110, 34, "ink2", 500, a=k3 * k1, mid=True)
        k4 = eo(p(t, 95.7, 0.4))
        g.text("exact moment, every time", x0, y2 + 120, 34, "ink2", 500, a=k4, mid=True)

    def twocomputers(self, g, t):
        g.fill("ground")
        m = eio(p(t, 100.45, 0.7))
        k = eo(p(t, 98.15, 0.45))
        boxes = [("device-desktop", "Vision PC", "OCR", 420), ("settings-automation", "Controller", "Gate", 1500)]
        for i, (ic, name, job, x) in enumerate(boxes):
            xx = lerp(x, W / 2 + (i - 0.5) * 210, m)
            a = k * (1 - eo(p(t, 100.9, 0.3)))
            card(g, xx - 200, 330, 400, 420, a, "panel")
            g.icon(ic, xx, 450, 120, "ink", a)
            g.text(name, xx, 590, 44, "ink", 800, anchor="m", a=a, mid=True)
            pill(g, xx, 670, job, 34, a=a, anchor="m")
        if m < 0.5:
            kc = eo(p(t, 98.6, 0.5)) * (1 - m * 2)
            g.line([(620, 540), (1300, 540)], "rule", 6, kc, dash=[18, 14])
            ph = (t * 0.9) % 1
            g.circle(lerp(620, 1300, ph), 540, 12, "kraft", kc)
        s = back(p(t, 100.85, 0.5))
        if s > 0.01:
            g.cx.save()
            g.cx.translate(W / 2, 540)
            g.cx.scale(s, s)
            g.cx.translate(-W / 2, -540)
            card(g, W / 2 - 330, 300, 660, 480, 1, "belt")
            g.text("One QNX computer", W / 2, 400, 54, "label", 800, 106, anchor="m", mid=True)
            pill(g, W / 2 - 130, 560, "OCR", 40, bg="panel", fg="ink", anchor="m")
            pill(g, W / 2 + 130, 560, "Gate", 40, bg="panel", fg="ink", anchor="m")
            g.cx.restore()

    def ladder(self, g, t, order, glow=0.0, load=None, a=1.0):
        rows = [("Gate", 60, "belt"), ("Camera", 50, "panel"), ("Web dashboard", 40, "panel"),
                ("Network", 21, "panel"), ("Tesseract OCR", 10, "kraft")]
        return rows

    def priorities(self, g, t):
        g.fill("ground")
        kicker(g, t, 102.5, "Priorities on one QNX machine")
        x, y, w = 560, 260, 800
        kg = eo(p(t, 102.5, 0.4))
        kr = eo(p(t, 105.6, 0.5))
        ko = eo(p(t, 106.4, 0.45))
        tick = 1 - ((t * 4) % 1)
        rows = [("Gate", 60, "belt", 0, kg, 0.5 + 0.5 * tick * eo(p(t, 104.6, 0.3))),
                ("Camera", 50, "panel", 1, kr, 0), ("Web dashboard", 40, "panel", 2, kr, 0),
                ("Network", 21, "panel", 3, kr, 0), ("Tesseract OCR", 10, "kraft", 4, ko, 0)]
        ladder_rows(g, t, rows, x, y, w)
        g.text("priority", x + w - 34, y - 34, 28, "ink2", 500, anchor="r", a=kg, mid=True)
        kt = eo(p(t, 104.55, 0.4))
        if kt > 0:
            g.icon("clock", x + w + 90, y + 44, 64, "caution", kt)
            g.text("tick every 1 ms", x + w + 140, y + 44, 34, "ink", 650, a=kt, mid=True)
            for i in range(14):
                xx = x + w + 140 + ((i * 24 - t * 240) % 336)
                g.rect(xx, y + 76, 4, 18, "caution", kt * 0.8)

    def line_below(self, g, t):
        D = self.DASH
        self.dashboard(g, t, tmap(t, [(108.55, self.m["dash"]["below"] - 1.0)]))
        callout(g, t, 109.3, D["load"], (1380, 600), "Every CPU maxed out", t1=113.2)
        callout(g, t, 111.0, D["label"], (420, 600), "OCR slows down", t1=118.7)
        callout(g, t, 112.5, D["bin"], (1330, 470), "Rejected for a recheck", t1=115.6, col="alarm")
        callout(g, t, 115.9, D["flap"], (1330, 180), "Nothing unchecked ships", t1=118.7)
        callout(g, t, 117.5, D["delay"], (1420, 470), "Gate never misses", t1=118.95)

    # ---------------------------------------------------------------- S6 --
    def rankwrong(self, g, t):
        g.fill("ground")
        kicker(g, t, 119.6, "Why the gate is on top")
        x, y, w = 560, 260, 800
        k = eo(p(t, 119.0, 0.4))
        swap = eio(p(t, 122.4, 0.8))
        load_in = eo(p(t, 122.2, 0.4))
        rows = [("Heavy load", 70, "alarm", lerp(-0.2, 0, swap), load_in, 0),
                ("Gate", 60, "belt", swap, k, 0.6 * (1 - swap)),
                ("Camera", 50, "panel", 1 + swap, k, 0), ("Web dashboard", 40, "panel", 2 + swap, k, 0),
                ("Tesseract OCR", 10, "kraft", 3 + swap, k, 0)]
        ladder_rows(g, t, rows[1:], x, y, w)
        ladder_rows(g, t, rows[:1], x - 60 * (1 - swap), y, w)
        g.text("priority", x + w - 34, y - 34, 28, "ink2", 500, anchor="r", a=k, mid=True)

    def line_above(self, g, t):
        D = self.DASH
        self.dashboard(g, t, tmap(t, [(124.3, self.m["dash"]["above"] - 0.6)]))
        callout(g, t, 124.5, D["top"], (1380, 600), "Load ranked above the gate", t1=127.5, col="alarm")
        callout(g, t, 127.7, D["delay"], (1420, 560), "Gate gets no CPU time", t1=134.1, col="alarm")
        callout(g, t, 129.5, D["gate"], (760, 150), "Frozen for seconds", t1=134.1, col="alarm", anchor="r")
        callout(g, t, 131.1, (1845, 470), (1380, 300), "Cartons pass unchecked", t1=134.1, col="alarm")

    def ontop(self, g, t):
        g.fill("ground")
        kicker(g, t, 134.2, "Highest priority runs first")
        x, y, w = 560, 260, 800
        fix = eio(p(t, 134.4, 0.8))
        k = eo(p(t, 134.15, 0.3))
        glow = eo(p(t, 136.6, 0.4)) * (0.6 + 0.4 * math.sin(t * 6))
        rows = [("Gate", 60, "belt", lerp(1, 0, fix), k, glow),
                ("Heavy load", 70, "alarm", lerp(0, 0.6, fix), k * (1 - fix), 0),
                ("Camera", 50, "panel", 1, k * fix, 0), ("Web dashboard", 40, "panel", 2, k * fix, 0),
                ("Heavy load", 15, "panel", 3, k * fix, 0), ("Tesseract OCR", 10, "kraft", 4, k * fix, 0)]
        ladder_rows(g, t, rows[1:], x, y, w)
        ladder_rows(g, t, rows[:1], x, y, w)
        s = back(p(t, 138.7, 0.5))
        if s > 0:
            g.circle(x + w + 170, y + 44, 80 * s, "belt")
            g.icon("shield-check", x + w + 170, y + 44, 90, "caution", sc=s, sw=1.7)
            g.text("Nothing can stop it", x + w + 170, y + 175, 34, "ink", 650, anchor="m",
                   a=eo(p(t, 138.9, 0.4)), mid=True)

    # ---------------------------------------------------------------- S7 --
    def service(self, g, t):
        g.fill("ground")
        cx_, cy = W / 2, 540
        s = back(p(t, 141.4, 0.5))
        apps = [("terminal-2", -560, -230), ("device-desktop", 560, -230), ("server", -620, 170),
                ("database", 620, 170), ("apps", 0, 360)]
        for i, (ic, dx, dy) in enumerate(apps):
            k = eo(p(t, 142.4 + i * 0.12, 0.4))
            ln = eo(p(t, 143.1 + i * 0.1, 0.4))
            x, y = cx_ + dx, cy + dy
            g.line([(x, y), (lerp(x, cx_, ln), lerp(y, cy, ln))], "rule", 5, ln)
            if ln >= 1:
                ph = ((t * 0.8) + i * 0.2) % 1
                g.circle(lerp(x, cx_, ph), lerp(y, cy, ph), 9, "kraft")
            card(g, x - 90, y - 70, 180, 140, k, "panel")
            g.icon(ic, x, y, 72, "ink", k)
        g.circle(cx_, cy, 150 * s, "belt")
        g.icon("scan", cx_, cy - 30, 100, "caution", sc=s, sw=1.5)
        g.text("OCR service", cx_, cy + 70, 38, "label", 700, anchor="m", a=s, mid=True)

    def bundled(self, g, t):
        g.fill("ground")
        xs = [210, 760, 1310]
        for i, x in enumerate(xs):
            k = eo(p(t, 145.9 + i * 0.1, 0.4))
            card(g, x, 220, 400, 440, k, "panel")
            g.icon("terminal-2", x + 60, 280, 48, "ink", k)
            g.text(f"Program {'ABC'[i]}", x + 100, 280, 38, "ink", 700, a=k, mid=True)
            d = eo(p(t, 147.2 + i * 0.15, 0.45))
            yb = lerp(130, 360, d)
            if d > 0:
                g.rect(x + 40, yb, 320, 260, "kraft", d, 6)
                g.text("Tesseract", x + 200, yb + 110, 44, "ink", 800, anchor="m", a=d, mid=True)
                g.text("+ language data", x + 200, yb + 165, 28, "ink", 500, anchor="m", a=d, mid=True)
            ku = eo(p(t, 150.4 + i * 0.35, 0.3))
            if ku > 0:
                g.circle(x + 360, 240, 40 * ku, "caution")
                g.icon("refresh", x + 360, 240, 48, "ink", sc=ku, rot=(t - 150.4) * 4, sw=2)
        km = eo(p(t, 149.3, 0.4))
        if km > 0:
            g.text("Memory", 210, 760, 36, "ink", 700, a=km, mid=True)
            g.rect(210, 790, 1500, 70, "panel", km, 6)
            fill = eo(p(t, 149.35, 0.9))
            for i in range(3):
                g.rect(214 + i * 380 * fill, 794, 372 * fill, 62, "kraft" if i == 0 else "alarm", km, 4)
            g.text("the same library, three times", 1710, 760, 32, "alarm", 600, anchor="r", a=km, mid=True)

    def devfile(self, g, t):
        g.fill("ground")
        xs = [210, 760, 1310]
        go = eio(p(t, 152.9, 0.9))
        k = eo(p(t, 152.75, 0.3))
        for i, x in enumerate(xs):
            card(g, x, 220, 400, 200, k, "panel")
            g.icon("terminal-2", x + 60, 280, 48, "ink", k)
            g.text(f"Program {'ABC'[i]}", x + 100, 280, 38, "ink", 700, a=k, mid=True)
            if go < 1:
                bx = lerp(x + 40, W / 2 - 160, go)
                by = lerp(360, 640, go)
                g.rect(bx, by, 320, lerp(260, 200, go), "kraft", 1 - go * 0.8, 6)
            ln = eo(p(t, 153.8 + i * 0.1, 0.4))
            g.line([(x + 200, 420), (lerp(x + 200, W / 2, ln), lerp(420, 620, ln))], "rule", 5, ln)
        s = back(p(t, 153.4, 0.5))
        if s > 0.01:
            g.cx.save()
            g.cx.translate(W / 2, 760)
            g.cx.scale(s, s)
            g.cx.translate(-W / 2, -760)
            card(g, W / 2 - 300, 620, 600, 280, 1, "belt")
            g.icon("file-text", W / 2 - 180, 760, 130, "caution", sw=1.4)
            g.text("/dev/ocr", W / 2 - 90, 730, 70, "label", 700, mono=True, mid=True)
            g.text("one shared OCR", W / 2 - 88, 810, 32, "rule", 500, mid=True)
            g.cx.restore()

    def ocrfs(self, g, t):
        g.fill("ground")
        m = self.m["ocrfs"]
        src_t = tmap(t, [(156.1, m["cp"] - 0.1), (156.9, m["enter"] + 0.1), (158.2, m["out"]),
                         (159.0, m["out"] + 0.8)])
        fr = self.clips["ocrfs"].frame(src_t)
        k = eo(p(t, 156.1, 0.4))
        sc = 0.56
        g.shadow(90, 380, 780 * sc, 405 * sc, 4, k)
        g.put(image(CARTON), (22, 18, 780, 405), (90, 380, 780 * sc, 405 * sc), k, 4)
        window(g, fr, (0, 0, 1600, 900), (640, 250, 1200, 675), k, "QNX 8.0 console")
        ka = eo(p(t, 156.2, 0.4))
        g.line([(90 + 780 * sc + 10, 493), (640 - 20, 493)], "caution", 6, ka)
        g.poly([(632, 493), (606, 478), (606, 508)], "caution", ka)
        pill(g, 90, 300, "Image in", 38, a=ka)
        pill(g, 930, 440, "Text out", 38, a=eo(p(t, 158.3, 0.4)))

    # ---------------------------------------------------------------- S8 --
    def tests(self, g, t):
        g.fill("ground")
        m = self.m["tests"]
        res = 165.0
        src_t = tmap(t, [(160.85, m["enter"] - 0.2), (res, m["result"]), (res + 2, m["result"] + 2)])
        fr = self.clips["tests"].frame(src_t)
        k = eo(p(t, 160.9, 0.4))
        window(g, fr, (0, 0, W, H), (80, 180, 1030, 579), k, "QNX 8.0 console, sped up")
        u = clamp((t - 161.0) / (res - 161.0))
        n = int(27 * u)
        gx, gy, cs = 1240, 280, 62
        g.text("test images", gx, gy - 50, 32, "ink2", 500, a=k, mid=True)
        for i in range(27):
            c, r = i % 9, i // 9
            done = i < n
            g.rect(gx + c * (cs + 8), gy + r * (cs + 8), cs, cs, "ok" if done else "panel", k, 6)
            if done:
                x, y = gx + c * (cs + 8) + cs / 2, gy + r * (cs + 8) + cs / 2
                g.line([(x - 12, y), (x - 3, y + 9), (x + 13, y - 9)], "white", 5, k)
        kr = back(p(t, res, 0.5))
        if kr > 0:
            g.text("27 / 27", gx, 610, 130, "ink", 800, 106, mid=True, sc=kr)
            g.text("every byte matches Linux", gx, 720, 40, "ink", 650, a=eo(p(t, res + 0.1, 0.4)), mid=True)

    def codelab(self, g, t):
        g.fill("ground")
        fr = self.clips["codelab"].frame(t - 166.9 + 0.2)
        z = eio(p(t, 166.9, 5.5))
        src = (lerp(0, 60, z), lerp(0, 34, z), lerp(1920, 1800, z), lerp(1080, 1013, z))
        window(g, fr, src, (130, 90, 1660, 934), 1, "vlww.github.io/Tesseract-QNX/codelab")
        pill(g, 180, 960, "Codelab: port your own library to QNX", 40, a=eo(p(t, 167.3, 0.45)))

    # ---------------------------------------------------------------- S9 --
    def end(self, g, t):
        g.fill("ground")
        k = eo(p(t, 173.1, 0.5))
        g.text("Tesseract for QNX", W / 2, 260 + (1 - k) * 20, 140, "ink", 800, 108, anchor="m", a=k, mid=True)
        links = [("brand-github" if os.path.exists(os.path.join(VID, "icons", "brand-github.svg")) else "terminal-2",
                  "github.com/vlww/Tesseract-QNX"),
                 ("books", "vlww.github.io/Tesseract-QNX/codelab"),
                 ("git-pull-request", "tesseract-ocr/tesseract  #4802")]
        for i, (ic, s) in enumerate(links):
            kl = eo(p(t, 175.1 + i * 0.15, 0.4))
            y = 450 + i * 105
            g.icon(ic, 600, y, 56, "ink", kl)
            g.text(s, 660, y, 48, "ink", 600, a=kl, mid=True)
        k3 = eo(p(t, 176.4, 0.5))
        g.text("Thanks for watching", W / 2, 790, 44, "ink2", 600, anchor="m", a=k3, mid=True)
        banners.draw_line(g, (t % 6.0) / 6.0, 0, W, 1010, 560, 1360, "gggbggbg", 6.0, k=1.6)
        out = eo(p(t, DUR - 0.8, 0.8))
        if out > 0:
            g.fill("ground", out)

    # ------------------------------------------------------------ render --
    def frame(self, t, g, g2):
        cur = None
        for i, (a, b, fn) in enumerate(self.shots):
            if a <= t < b:
                cur = i
                break
        if cur is None:
            cur = len(self.shots) - 1
        a, b, fn = self.shots[cur]
        fn(g, t)
        if cur > 0 and t < a + XF:
            pa, pb, pfn = self.shots[cur - 1]
            pfn(g2, t)
            g2.cx.set_source_surface(g.surf, 0, 0)
            g2.cx.paint_with_alpha(eio((t - a) / XF))
            g.cx.set_source_surface(g2.surf, 0, 0)
            g.cx.paint()
        for a0, b0, txt in self.cues:
            if a0 - 0.1 <= t < b0 + 0.1:
                k = min(clamp((t - a0 + 0.1) / 0.12), clamp((b0 + 0.1 - t) / 0.12))
                size = 36
                wdt = tw(txt, size, 600)
                g.rect(W / 2 - wdt / 2 - 22, 1020 - 32, wdt + 44, 64, "ink", 0.82 * k, 8)
                g.text(txt, W / 2, 1020, size, "white", 600, anchor="m", a=k, mid=True)
                break
        g.surf.flush()


# banners.draw_line uses f.rect(x, y, w, h, col, a) and friends with its own names
def _wrap_colors():
    for k, v in banners.C.items():
        C.setdefault(k, tuple(c / 255 for c in v))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--footage", default=os.path.join(ROOT, "build", "footage"))
    ap.add_argument("--audio")
    ap.add_argument("--oss")
    ap.add_argument("-o", "--out", default=os.path.join(ROOT, "build", "video.mp4"))
    ap.add_argument("--stills", help="comma separated times; writes PNGs into --out (a directory)")
    ap.add_argument("--from", dest="t0", type=float, default=0.0)
    ap.add_argument("--to", dest="t1", type=float, default=DUR)
    ap.add_argument("--crf", default="16")
    ap.add_argument("--captions", help="burn in an .srt, e.g. video/captions.srt")
    a = ap.parse_args()
    _wrap_colors()
    v = Video(a.footage, a.oss, a.captions)
    g, g2 = G(), G()
    if a.stills:
        os.makedirs(a.out, exist_ok=True)
        for s in a.stills.split(","):
            t = float(s)
            v.frame(t, g, g2)
            g.surf.write_to_png(os.path.join(a.out, f"t{t:07.2f}.png"))
        ts = [float(x) for x in a.stills.split(",")]
        for k in range(0, len(ts), 9):
            sheet = Image.new("RGB", (1920, 1080), "white")
            d = ImageDraw.Draw(sheet)
            for i, t in enumerate(ts[k:k + 9]):
                im = Image.open(os.path.join(a.out, f"t{t:07.2f}.png")).convert("RGB").resize((640, 360))
                sheet.paste(im, ((i % 3) * 640, (i // 3) * 360))
                d.text(((i % 3) * 640 + 6, (i // 3) * 360 + 4), f"{t:.2f}", fill="red")
            sheet.save(os.path.join(a.out, f"sheet{k // 9}.png"))
        return
    n0, n1 = int(round(a.t0 * FPS)), int(round(a.t1 * FPS))
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if a.audio:
        cmd += ["-ss", f"{a.t0:.3f}", "-i", a.audio, "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", a.crf, "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", a.out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    st = time.time()
    for n in range(n0, n1):
        t = n / FPS
        v.frame(t, g, g2)
        enc.stdin.write(bytes(g.surf.get_data()))
        if n % 150 == 0:
            el = time.time() - st
            print(f"{t:6.1f}s  {(n - n0 + 1) / max(el, 1e-6):5.1f} fps", flush=True)
    enc.stdin.close()
    enc.wait()
    print("wrote", a.out)


if __name__ == "__main__":
    main()
