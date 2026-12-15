#!/usr/bin/env python3
"""Record clean footage (no captions) for the narrated video into build/footage/.

Same setup as record-demo.py: run on the VM host with QNX up. Each clip is
real time; scripts/make-video.py trims and speeds them. Event times inside
each clip go to build/footage/marks.json.

    scripts/record-footage.py [clip ...]     # default: all clips
"""
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rd", os.path.join(HERE, "record-demo.py"))
rd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rd)

ROOT = rd.ROOT
OUT = os.path.join(ROOT, "build", "footage")
rd.OUT = OUT
W, H = rd.W, rd.H


def post(url):
    urllib.request.urlopen(urllib.request.Request(url, method="POST"), timeout=5)


def term_scene(b, name):
    s = rd.Scene(b, name)
    s.page.goto(rd.TTYD)
    s.page.wait_for_timeout(2500)
    s.page.mouse.click(W / 2, H / 2)
    rd.sh("tmux clear-history -t qnx")
    rd.term_type(s, "clear", 20)
    s.page.wait_for_timeout(600)
    s.start()
    return s


def rel(s, key):
    return round(s.marks[key] - s.t0, 2)


def main():
    want = set(sys.argv[1:]) or {"console", "tests", "ocrfs", "dash", "codelab", "pr"}
    os.makedirs(OUT, exist_ok=True)
    mpath = os.path.join(OUT, "marks.json")
    marks = json.load(open(mpath)) if os.path.exists(mpath) else {}
    ip = os.environ.get("QNX_IP") or rd.qnx_ip()
    dash = f"http://{ip}:8080/"
    print("QNX at", ip, flush=True)
    rd.sh("tmux send-keys -t qnx '' Enter 'cd /data/tesseract-qnx' Enter 'clear' Enter")
    rd.sh("tmux set -t qnx status off")
    ttyd = subprocess.Popen(["ttyd", "-W", "-p", "7681", "-i", "lo",
                             "-t", "fontSize=40", "-t", "fontFamily=DejaVu Sans Mono",
                             "-t", 'theme={"background":"#1e2321","foreground":"#e2e4df","cursor":"#d99c17"}',
                             "tmux", "attach", "-t", "qnx"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(20):
        try:
            urllib.request.urlopen(rd.TTYD, timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(args=["--disable-gpu-vsync"])

            if "console" in want:
                s = term_scene(b, "console")
                rd.term_type(s, "uname -a"); s.hold(1.2)
                s.mark("cmd")
                rd.term_type(s, "bin/tesseract --tessdata-dir share/tessdata demo/photos/forklift_sign.png - --psm 6 2>/dev/null")
                s.mark("enter")
                rd.wait_pane(s, "KEEP CLEAR"); s.mark("out"); s.hold(4)
                s.stop()
                marks["console"] = {k: rel(s, k) for k in s.marks} | {"total": round(s.total, 2)}
                rd.render(s, f"{OUT}/console.mp4")

            if "tests" in want:
                s = term_scene(b, "tests")
                rd.term_type(s, "sh tests/run-tests.sh 2>/dev/null")
                s.mark("enter")
                rd.wait_pane(s, "RESULT:", 400); s.mark("result"); s.hold(4)
                s.stop()
                marks["tests"] = {k: rel(s, k) for k in s.marks} | {"total": round(s.total, 2)}
                rd.render(s, f"{OUT}/tests.mp4")

            if "ocrfs" in want:
                s = term_scene(b, "ocrfs")
                rd.term_type(s, "ls -l /dev/ocr*"); s.hold(1.2)
                s.mark("cp")
                rd.term_type(s, "cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr")
                s.mark("enter")
                rd.wait_pane(s, "SN 335431-3", 90); s.mark("out"); s.hold(4)
                s.stop()
                marks["ocrfs"] = {k: rel(s, k) for k in s.marks} | {"total": round(s.total, 2)}
                rd.render(s, f"{OUT}/ocrfs.mp4")

            if "dash" in want:
                s = rd.Scene(b, "dash", viewport=(round(W / 0.9), round(H / 0.9)))
                post(dash + "api/stress?level=0")
                post(dash + "api/reset")
                s.page.goto(dash); s.page.wait_for_timeout(1000)
                s.start()
                s.hold(20)                      # charts fill
                s.mark("normal"); s.hold(30)
                s.page.click("#m1"); s.mark("below"); s.hold(40)
                s.page.click("#m0"); s.mark("calm"); s.hold(12)
                s.page.click("#m2"); s.mark("above"); s.hold(30)
                s.page.click("#m0"); s.mark("after"); s.hold(8)
                s.stop()
                marks["dash"] = {k: rel(s, k) for k in s.marks} | {"total": round(s.total, 2)}
                rd.render(s, f"{OUT}/dash.mp4")

            if "codelab" in want:
                s = rd.Scene(b, "codelab")
                s.page.goto("https://vlww.github.io/Tesseract-QNX/codelab/", wait_until="networkidle")
                s.page.wait_for_timeout(1500)
                s.start(); s.hold(2)
                for _ in range(4):
                    s.page.keyboard.press("ArrowRight"); s.hold(1.5)
                s.page.goto("https://vlww.github.io/Tesseract-QNX/codelab/#step-7"); s.hold(2.5)
                s.stop()
                marks["codelab"] = {"total": round(s.total, 2)}
                rd.render(s, f"{OUT}/codelab.mp4")

            if "pr" in want:
                s = rd.Scene(b, "pr")
                s.page.goto("https://github.com/tesseract-ocr/tesseract/pull/4802", wait_until="domcontentloaded")
                s.page.wait_for_timeout(2500)
                s.start(); s.hold(2)
                s.page.mouse.wheel(0, 500); s.hold(3)
                s.stop()
                marks["pr"] = {"total": round(s.total, 2)}
                rd.render(s, f"{OUT}/pr.mp4")
            b.close()
    finally:
        ttyd.terminate()
        rd.sh("tmux set -t qnx status on", check=False)
        json.dump(marks, open(mpath, "w"), indent=1)
    print(json.dumps(marks, indent=1))


if __name__ == "__main__":
    main()
