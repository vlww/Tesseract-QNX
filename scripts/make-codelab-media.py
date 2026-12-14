#!/usr/bin/env python3
"""Render the codelab's animated step banners in docs/media/codelab/.

Same palette and typeface as the dashboard and the write-up banners, on the
dark panel colour, with each step's idea animated on the right. Seamless loops.

    scripts/make-codelab-media.py --font /path/to/Archivo.ttf [--only hero,step-3]
"""
import argparse
import importlib.util
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("banners", os.path.join(HERE, "make-banners.py"))
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
Frame, C, ease, FPS = B.Frame, B.C, B.ease, B.FPS
OUT = os.path.join(B.OUT, "codelab")

W, H = 1200, 200
MX = 640          # motif area starts here


def save(name, frames, colors=96):
    B.OUT = OUT
    B.save_gif(name, frames, frames[0].w, frames[0].h, colors)


def step(num, title, minutes, motif, name, loop_s=4.0):
    frames = []
    n = int(loop_s * FPS)
    for i in range(n):
        t = i / n
        f = Frame(W, H, bg="belt")
        f.rect(0, 0, 8, H, "caution")
        motif(f, t, "shapes")
        f.to_pil()
        f.text(40, 132, f"{num}", 112, "caution", 800, 62)
        f.text(130, 96, title, 34, "ground", 800, 125)
        f.text(132, 128, f"{minutes} min", 17, "rule", 400, 100)
        motif(f, t, "text")
        frames.append(f)
    save(name, frames)


def check(f, x, y, s=1.0, col="caution", lw=3):
    f.line([(x, y + 6 * s), (x + 5 * s, y + 11 * s), (x + 14 * s, y)], col, lw)


def cross(f, x, y, s=1.0, col="alarm", lw=3):
    f.line([(x, y), (x + 12 * s, y + 12 * s)], col, lw)
    f.line([(x + 12 * s, y), (x, y + 12 * s)], col, lw)


# ------------------------------------------------------------------ motifs --
def m_need(f, t, phase):
    items = ["Linux x86_64", "QNX license", "QNX SDP 8.0"]
    for i, s in enumerate(items):
        x, y, w, h = MX + 20 + i * 176, 56, 160, 88
        on = t > 0.12 + i * 0.2
        if phase == "shapes":
            if on:
                f.rect(x, y, w, h, "ground")
                check(f, x + 16, y + 18, 1.3, "ink", 3)
            else:
                f.stroke_rect(x, y, w, h, "ink2", 2)
        else:
            f.text(x + 16, y + h - 18, s, 17, "ink" if on else "rule", 600, 100)


def m_toolchain(f, t, phase):
    arch = "aarch64le" if (t > 0.62 and int(t * 8) % 2 == 0) or t > 0.85 else "x86_64"
    lines = [("set(CMAKE_SYSTEM_NAME ", "QNX", ")"),
             ("set(CMAKE_C_COMPILER ", "qcc", ")"),
             ("set(CMAKE_C_COMPILER_TARGET ", f"gcc_nto{arch}", ")"),
             ("list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES ", "QNX_ARCH", ")")]
    if phase == "shapes":
        return
    total = sum(len(a + b + c) for a, b, c in lines)
    shown = int(ease(t / 0.55) * total)
    y = 52
    for a, b, c in lines:
        full = a + b + c
        k = max(0, min(len(full), shown))
        shown -= len(full)
        x = MX
        for part, col in ((a, "ground"), (b, "caution"), (c, "ground")):
            vis = part[:max(0, k)]
            k -= len(part)
            if vis:
                f.text(x, y, vis, 15, col, mono=True)
            x += f.tw(part, 15, mono=True)
        y += 34


def m_deps(f, t, phase):
    names = [("zlib", 90), ("libpng", 110), ("Leptonica", 150)]
    tx, ty, tw_, th = MX + 40, 140, 440, 34
    if phase == "shapes":
        f.stroke_rect(tx, ty, tw_, th, "ground", 2)
        x = tx + 10
        for i, (nm, w) in enumerate(names):
            p = ease((t - 0.08 - i * 0.2) / 0.16)
            y = 14 + p * (ty - 14 + 4)
            if t > 0.08 + i * 0.2:
                f.rect(x, y, w, th - 8, "caution")
            x += w + 12
        return
    x = tx + 10
    for i, (nm, w) in enumerate(names):
        p = ease((t - 0.08 - i * 0.2) / 0.16)
        if t > 0.08 + i * 0.2:
            f.text(x + w / 2, 14 + p * (ty - 10) + 20, nm, 16, "ink", 700, 100, anchor="ms")
        x += w + 12
    f.text(tx + tw_ + 14, ty + 24, "stage/", 17, "rule", mono=True)


def m_tryrun(f, t, phase):
    fixed = t >= 0.5
    bx = [(MX, 40, "configure"), (MX + 210, 40, "run test binary"), (MX + 210, 120, "find_package(TIFF)")]
    if phase == "shapes":
        f.stroke_rect(MX, 40, 170, 44, "ground", 2)
        f.stroke_rect(MX + 210, 40, 200, 44, "ink2" if fixed else "alarm", 2)
        f.rect(MX + 170, 61, 40, 2, "ink2" if fixed else "ground")
        if fixed:
            f.stroke_rect(MX + 210, 120, 200, 44, "caution", 2)
            f.line([(MX + 85, 84), (MX + 85, 142), (MX + 210, 142)], "caution", 2)
            check(f, MX + 425, 133, 1.2)
            f.line([(MX + 220, 62), (MX + 400, 62)], "ink2", 2)
        elif t > 0.18:
            cross(f, MX + 425, 55, 1.2)
        return
    f.text(MX + 85, 68, "configure", 17, "ground", 600, 100, anchor="ms")
    f.text(MX + 310, 68, "run test binary", 17, "ink2" if fixed else "ground", 600, 100, anchor="ms")
    if fixed:
        f.text(MX + 310, 148, "find_package(TIFF)", 15, "caution", mono=True, anchor="ms")
        f.text(MX + 450, 182, "skip when cross-compiling", 15, "rule", 400, 100, anchor="rs")
    elif t > 0.18:
        f.text(MX, 140, "CMake Error: try_run() invoked in", 15, "alarm", mono=True)
        f.text(MX, 162, "cross-compiling mode", 15, "alarm", mono=True)


def m_detect(f, t, phase):
    rows = [("NEON", "always there", True), ("SDOT", "getauxval(), Linux only", False),
            ("i8mm", "getauxval(), Linux only", False)]
    cx, cy = MX + 20, 50
    if phase == "shapes":
        f.rect(cx, cy, 96, 96, "ink2")
        f.rect(cx + 18, cy + 18, 60, 60, "ink")
        for i in range(6):
            f.rect(cx + 10 + i * 15, cy - 8, 5, 8, "rule")
            f.rect(cx + 10 + i * 15, cy + 96, 5, 8, "rule")
        k = int(t / 0.22)
        for i, (_, _, ok) in enumerate(rows):
            if i < k:
                (check if ok else cross)(f, MX + 150, 50 + i * 36, 1.0)
        if t > 0.72:
            f.rect(MX + 146, 160, 300, 2, "caution")
        return
    f.text(cx + 48, cy + 54, "A76", 16, "ground", 700, 75, anchor="ms")
    for i, (nm, why, ok) in enumerate(rows):
        y = 64 + i * 36
        f.text(MX + 178, y, nm, 18, "ground", 700, 100)
        f.text(MX + 236, y, why, 15, "rule", 400, 100)
    if t > 0.72:
        f.text(MX + 146, 188, "NEON kernel, correct on every ARMv8", 15, "caution", 600, 100)


def m_boot(f, t, phase):
    parts = ["zlib", "libpng", "leptonica", "tesseract", "apps"]
    p = ease(t / 0.42)
    con = ["---> Starting Networking", "---> Starting misc", "Startup complete",
           "QNX qnx-linecheck 8.0.0 x86_64"]
    if phase == "shapes":
        f.stroke_rect(MX, 40, 200, 18, "ground", 1.5)
        f.rect(MX + 2, 42, 196 * p, 14, "caution")
        f.rect(MX + 230, 26, 330, 148, "ink")
        return
    i = min(len(parts) - 1, int(p * len(parts)))
    f.text(MX, 86, "build " + (parts[i] if p < 1 else "done"), 15, "ground", mono=True)
    for k, line in enumerate(con):
        if t > 0.45 + k * 0.1:
            f.text(MX + 246, 56 + k * 30, line, 14, "caution" if k >= 2 else "rule", mono=True)


def m_compare(f, t, phase):
    rows = ["LOT K7Q2291", "EXP 2027-08", "SN 335431-3", "CAUTION", "PALLET MANIFEST"]
    k = int(ease(t / 0.7) * len(rows) + 0.0001)
    if phase == "shapes":
        for i in range(len(rows)):
            if i < k:
                f.rect(MX + 168, 38 + i * 28, 16, 2, "caution")
                f.rect(MX + 168, 44 + i * 28, 16, 2, "caution")
        return
    f.text(MX, 22, "Linux", 14, "rule", 600, 100)
    f.text(MX + 200, 22, "QNX", 14, "rule", 600, 100)
    for i, r in enumerate(rows):
        f.text(MX, 50 + i * 28, r, 15, "ground", mono=True)
        if i < k:
            f.text(MX + 200, 50 + i * 28, r, 15, "ground", mono=True)
    n = int(ease(t / 0.7) * 27)
    f.text(MX + 520, 110, f"{n}/27", 56, "caution", 800, 62, anchor="rs")
    f.text(MX + 520, 136, "identical", 15, "rule", 400, 100, anchor="rs")


def m_resmgr(f, t, phase):
    cx, sx, y = MX, MX + 330, 60
    go = ease(t / 0.3)            # request travels
    back = ease((t - 0.45) / 0.3)  # reply travels
    served = t >= 0.3
    if phase == "shapes":
        f.stroke_rect(cx, y, 170, 70, "ground", 2)
        f.stroke_rect(sx, y, 190, 70, "caution" if served else "ground", 2)
        f.rect(cx + 170, y + 24, 160, 2, "ink2")
        f.rect(cx + 170, y + 46, 160, 2, "ink2")
        if t < 0.3:
            f.rect(cx + 170 + go * 140, y + 17, 20, 16, "caution")
        if 0.45 <= t < 0.78:
            f.rect(sx - back * 140 - 20, y + 39, 20, 16, "ground")
        return
    f.text(cx + 14, y + 30, "on -p 50 cat", 15, "ground", mono=True)
    f.text(cx + 14, y + 56, "client", 14, "rule", 400, 100)
    f.text(sx + 14, y + 30, "/dev/ocr", 15, "ground", mono=True)
    f.text(sx + 14, y + 56, f"ocrfs runs at {50 if served and t < 0.85 else 10}", 14,
           "caution" if served and t < 0.85 else "rule", 600, 100)
    if t >= 0.78:
        f.text(cx, y + 100, "LOT K7Q2291  EXP 2027-08  SN 335431-3", 14, "caution", mono=True)
    else:
        f.text(cx, y + 100, "priority travels with the message", 14, "rule", 400, 100)


def m_realtime(f, t, phase):
    x0, x1 = MX, MX + 520
    bug = 0.55 <= t < 0.8
    if phase == "shapes":
        # gate pulses scroll left: one every 20 px stands in for 1 ms
        off = (t * 400) % 20
        x = x1 - off
        while x > x0:
            late = bug and x > x0 + 200 and x < x0 + 420
            if not late:
                f.rect(x, 52, 3, 30, "caution")
            x -= 20
        # OCR runs in the gaps between pulses
        x = x1 - off
        while x > x0 + 4:
            if not (bug and x > x0 + 200 and x < x0 + 420):
                f.rect(x - 16, 116, 14, 22, "ink2")
            x -= 20
        if bug:
            f.rect(x0 + 200, 44, 220, 100, "alarm", 0.85)
        return
    f.text(x0, 40, "Gate 60, a QNX timer pulse every 1 ms", 14, "rule", 400, 100)
    f.text(x0, 160, "OCR 10, runs in between", 14, "rule", 400, 100)
    if bug:
        f.text(x0 + 310, 100, "load at 70", 18, "label", 700, 100, anchor="ms")


def hero():
    w, h, loop_s = 1200, 440, 6.0
    log = [("==> fetch tesseract 5.5.5", "ground"),
           ("==> patch tesseract: 0001-cmake-do-not-try_run-the-Leptonica-TIFF-test.patch", "ground"),
           ("==> build tesseract (qnx-x86_64)", "ground"),
           ("==> done: build/qnx-x86_64/tesseract-qnx-qnx-x86_64.tar.gz", "caution"),
           ("# sh tests/run-tests.sh                                    on QNX 8.0", "label"),
           ("RESULT: 27 of 27 results identical to Linux x86_64", "caution")]
    frames = []
    n = int(loop_s * FPS)
    for i in range(n):
        t = i / n
        f = Frame(w, h, bg="belt")
        f.rect(0, 0, 8, h, "caution")
        f.rect(40, 200, w - 80, 206, "ink")
        f.to_pil()
        f.text(40, 64, "Codelab", 20, "caution", 700, 100)
        f.text(40, 118, "Port a CMake library to QNX 8.0", 50, "ground", 800, 125)
        f.text(42, 156, "The Tesseract OCR way, in 8 steps and about 100 minutes", 22, "rule", 400, 100)
        shown = int(ease(t / 0.8) * len(log) * 1.0 + 0.5)
        f.text(64, 236, "$ scripts/build.sh", 16, "label", mono=True)
        for k, (line, col) in enumerate(log[:shown]):
            f.text(64, 268 + k * 24, line, 16, col, mono=True)
        if int(t * 12) % 2 == 0 and shown < len(log):
            y = 268 + shown * 24
            f.d.rectangle([64, y - 14, 74, y + 3], fill=C["label"])
        frames.append(f)
    save("hero", frames, 64)


def overview():
    w, h = 1200, 400
    f = Frame(w, h, bg="belt")
    f.rect(0, 0, 8, h, "caution")
    # boxes: host, QNX, browser
    f.stroke_rect(40, 60, 300, 300, "ground", 2)
    f.rect(420, 60, 470, 300, "ink")
    f.stroke_rect(420, 60, 470, 300, "caution", 2)
    f.stroke_rect(970, 150, 190, 120, "ground", 2)
    for y in (120, 180):                                     # host rows
        f.stroke_rect(60, y, 260, 44, "ink2", 1.5)
    f.stroke_rect(60, 270, 260, 70, "ink2", 1.5)
    for k, y in enumerate((110, 170, 230, 290)):             # QNX rows
        f.rect(440, y, 430, 46, "belt")
    # arrows
    def arrow(x0, y0, x1, y1, col="caution", dash=False):
        if dash:
            f.cx.set_dash([6, 5])
        f.line([(x0, y0), (x1, y1)], col, 2)
        f.cx.set_dash([])
        a = math.atan2(y1 - y0, x1 - x0)
        f.poly([(x1, y1), (x1 - 12 * math.cos(a - .4), y1 - 12 * math.sin(a - .4)),
                (x1 - 12 * math.cos(a + .4), y1 - 12 * math.sin(a + .4))], col)
    arrow(190, 164, 190, 178, "ground")
    arrow(320, 202, 418, 202)
    arrow(870, 253, 968, 210)
    arrow(320, 305, 438, 313, "rule", dash=True)
    f.to_pil()
    f.text(56, 46, "Linux host", 17, "rule", 600, 100)
    f.text(436, 46, "QNX 8.0 in QEMU", 17, "caution", 600, 100)
    f.text(986, 136, "Your browser", 17, "rule", 600, 100)
    f.text(76, 148, "scripts/build.sh", 15, "ground", mono=True)
    f.text(76, 208, "static bundle", 15, "ground", mono=True)
    f.text(76, 298, "same source built", 15, "rule", mono=True)
    f.text(76, 320, "for Linux", 15, "rule", mono=True)
    f.text(330, 194, "vm.sh bake", 14, "caution", mono=True)
    f.text(328, 336, "compare", 14, "rule", mono=True)
    rows = [("bin/tesseract", "the stock CLI"), ("bin/ocrfs", "/dev/ocr, a resource manager"),
            ("bin/linecheck", "gate at priority 60, OCR at 10"),
            ("tests/run-tests.sh", "27 results vs Linux")]
    for k, (a, b) in enumerate(rows):
        y = 140 + k * 60
        f.text(456, y, a, 15, "ground", mono=True)
        f.text(650, y, b, 15, "rule", 400, 100)
    f.text(986, 200, "linecheck", 18, "ground", 700, 100)
    f.text(986, 226, "dashboard", 18, "ground", 700, 100)
    f.text(986, 252, ":8080", 15, "rule", mono=True)
    os.makedirs(OUT, exist_ok=True)
    f.img.save(os.path.join(OUT, "overview.png"))
    print(os.path.join(OUT, "overview.png"))


STEPS = {
    "step-0": ("0", "What you need", 10, m_need, 4.0),
    "step-1": ("1", "A toolchain file", 5, m_toolchain, 5.0),
    "step-2": ("2", "Dependencies", 10, m_deps, 4.0),
    "step-3": ("3", "When configure breaks", 15, m_tryrun, 5.0),
    "step-4": ("4", "Feature detection", 10, m_detect, 5.0),
    "step-5": ("5", "Build and boot QNX", 15, m_boot, 5.0),
    "step-6": ("6", "Prove the port", 10, m_compare, 4.0),
    "step-7": ("7", "A resource manager", 15, m_resmgr, 5.0),
    "step-8": ("8", "Real-time", 10, m_realtime, 6.0),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    B.FONT_PATH = a.font
    os.makedirs(OUT, exist_ok=True)
    only = set(filter(None, a.only.split(",")))
    if not only or "hero" in only:
        hero()
    if not only or "overview" in only:
        overview()
    for name, (num, title, mins, motif, loop_s) in STEPS.items():
        if not only or name in only:
            step(num, title, mins, motif, name, loop_s)


if __name__ == "__main__":
    main()
