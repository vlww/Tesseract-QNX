#!/usr/bin/env python3
"""Record the demo video from a running QNX VM (run on the VM's Linux host).

Every scene is real: the dashboard is served by linecheck on QNX, and the
terminal scenes type into the QNX serial console (the tmux session that
`scripts/vm.sh start` creates) through ttyd. Frames come from Chrome's
screencast; ffmpeg trims and joins the scenes into build/demo/demo.mp4.

    sudo apt-get install -y ttyd ffmpeg python3-pip
    pip install --break-system-packages playwright && python3 -m playwright install --with-deps chromium
    scripts/record-demo.py            # about 6 minutes
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "demo")
MEDIA = os.path.join(ROOT, "docs", "media")
W, H, FPS = 1920, 1080, 30
TTYD = "http://127.0.0.1:7681/"

FONTS = ('<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,300..800'
         '&display=swap" rel="stylesheet">')
CAPTION_JS = r"""
(args) => {
  const [text, where] = args;
  let c = document.getElementById('__cap');
  if (!c) {
    const l = document.createElement('link'); l.rel = 'stylesheet';
    l.href = 'https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,300..800&display=swap';
    document.head.appendChild(l);
    c = document.createElement('div'); c.id = '__cap';
    c.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);z-index:99999;max-width:80%;' +
      'padding:14px 26px 15px 22px;background:#2e3431;color:#e2e4df;border-left:8px solid #d99c17;' +
      'font:600 34px/1.3 Archivo,Helvetica,Arial,sans-serif;transition:opacity .35s;opacity:0;pointer-events:none';
    document.body.appendChild(c);
  }
  c.style.top = where === 'top' ? '72px' : 'auto';
  c.style.bottom = where === 'top' ? 'auto' : '56px';
  if (!text) { c.style.opacity = 0; return; }
  c.textContent = text; c.style.opacity = 1;
}
"""


def sh(cmd, check=True):
    return subprocess.run(cmd, shell=True, check=check, capture_output=True, text=True).stdout


def qnx_ip():
    return sh(f"cd {ROOT} && scripts/vm.sh ip").strip()


def pane():
    return sh("tmux capture-pane -p -J -t qnx -S -200", check=False)


def wait_pane(scene, text, timeout=180):
    """Wait for text on the QNX console. Waits through the page so that
    screencast frames keep being acknowledged (a plain sleep stalls them)."""
    end = time.time() + timeout
    while time.time() < end:
        if text in pane():
            return True
        scene.page.wait_for_timeout(400)
    print(f"  timed out waiting for {text!r}", file=sys.stderr)
    return False


class Scene:
    """Collect screencast frames of one page into OUT/<name>/ with timestamps."""

    def __init__(self, browser, name, viewport=(W, H)):
        self.name, self.dir = name, os.path.join(OUT, name)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        self.ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
        self.page = self.ctx.new_page()
        self.frames = []
        self.cdp = self.ctx.new_cdp_session(self.page)
        self.cdp.on("Page.screencastFrame", self._frame)
        self.marks = {}

    def _frame(self, ev):
        i = len(self.frames)
        path = os.path.join(self.dir, f"{i:05d}.jpg")
        with open(path, "wb") as f:
            f.write(base64.b64decode(ev["data"]))
        self.frames.append((ev["metadata"]["timestamp"], path))
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:
            pass

    def start(self):
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92,
                                               "maxWidth": W, "maxHeight": H, "everyNthFrame": 1})
        self.t0 = time.time()

    def mark(self, key):
        self.marks[key] = time.time()

    def cap(self, text, where="bottom"):
        self.page.evaluate(CAPTION_JS, [text, where])

    def hold(self, s):
        end = time.time() + s
        while time.time() < end:
            self.page.wait_for_timeout(100)

    def stop(self):
        t_end = time.time()
        self.cdp.send("Page.stopScreencast")
        self.page.wait_for_timeout(300)
        self.ctx.close()
        # concat list with each frame shown until the next one arrives; a page
        # that stops changing sends no frames, so the last one lasts to the end
        last = max(self.frames[-1][0] + 0.1, self.frames[-1][0] + (t_end - self.frames[-1][0]))
        lst = os.path.join(self.dir, "frames.txt")
        with open(lst, "w") as f:
            self.total = last - self.frames[0][0]
            for (t, p), nxt in zip(self.frames, self.frames[1:] + [(last, None)]):
                f.write(f"file '{p}'\nduration {max(0.001, nxt[0] - t):.4f}\n")
            f.write(f"file '{self.frames[-1][1]}'\n")
        return self


def render(scene, out, start=0.0, end=None, speed=1.0):
    """Frames -> constant-rate 1080p segment, trimmed to [start, end) seconds of the scene."""
    t0 = scene.frames[0][0]
    vf = [f"trim=start={start}" + (f":end={end}" if end else ""), "setpts=PTS-STARTPTS"]
    if speed != 1.0:
        vf.append(f"setpts=PTS/{speed}")
    vf += [f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos",
           f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x2e3431", f"fps={FPS}", "format=yuv420p"]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", os.path.join(scene.dir, "frames.txt"), "-vf", ",".join(vf),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", out], check=True)
    return out


def card(browser, name, html, seconds):
    s = Scene(browser, name)
    path = os.path.join(OUT, name + ".html")
    with open(path, "w") as f:
        f.write(html)
    s.page.goto("file://" + path, wait_until="networkidle")
    s.page.wait_for_timeout(800)
    s.start()
    s.hold(seconds)
    return s.stop()


def card_html(top, body):
    return f"""<!DOCTYPE html><html><head>{FONTS}<style>
    html,body{{margin:0;height:100%;background:#d3d6d0;color:#1e2321;font-family:Archivo,Arial,sans-serif}}
    .w{{height:100%;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:40px}}
    img{{width:1500px;display:block}} .b{{font-size:38px;line-height:1.7;text-align:left}}
    .b span{{display:inline-block;width:250px;color:#555c57;font-size:30px}}
    </style></head><body><div class="w"><img src="file://{MEDIA}/{top}">{body}</div></body></html>"""


def term_type(s, cmd, delay=55):
    s.page.keyboard.type(cmd, delay=delay)
    s.page.wait_for_timeout(250)
    s.page.keyboard.press("Enter")


def main():
    os.makedirs(OUT, exist_ok=True)
    ip = os.environ.get("QNX_IP") or qnx_ip()
    dash = f"http://{ip}:8080/"
    print("QNX at", ip, flush=True)
    # QNX console: known directory, clean screen
    sh("tmux send-keys -t qnx '' Enter 'cd /data/tesseract-qnx' Enter 'clear' Enter")
    sh("tmux set -t qnx status off")
    ttyd = subprocess.Popen(["ttyd", "-W", "-p", "7681", "-i", "lo",
                             "-t", "fontSize=44", "-t", "fontFamily=DejaVu Sans Mono",
                             "-t", 'theme={"background":"#2e3431","foreground":"#e2e4df","cursor":"#d99c17"}',
                             "tmux", "attach", "-t", "qnx"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(20):
        try:
            urllib.request.urlopen(TTYD, timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        sys.exit("ttyd did not start on " + TTYD)
    segs = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(args=["--disable-gpu-vsync"])

            # 1. title
            s = card(b, "01-title", card_html("hero.gif", ""), 6)
            segs.append(render(s, f"{OUT}/01.mp4"))

            # 2. QNX console: it's QNX, it's Tesseract
            s = Scene(b, "02-console")
            s.page.goto(TTYD); s.page.wait_for_timeout(2500)
            s.page.mouse.click(W / 2, H / 2)
            sh("tmux clear-history -t qnx"); term_type(s, "clear", 20); s.page.wait_for_timeout(600)
            s.start()
            s.cap("Tesseract OCR on QNX 8.0, a real-time OS")
            term_type(s, "uname -a"); s.hold(1.5)
            term_type(s, "ls bin"); s.hold(1.5)
            s.cap("The real Tesseract 5.5.5, cross-compiled with the QNX SDP")
            term_type(s, "bin/tesseract --tessdata-dir share/tessdata tests/images/doc_sign.png - 2>/dev/null")
            wait_pane(s, "conveyor is running"); s.hold(3)
            s.mark("end"); s.stop()
            segs.append(render(s, f"{OUT}/02.mp4"))

            # 3. upstream pull request
            s = Scene(b, "03-pr")
            s.page.goto("https://github.com/tesseract-ocr/tesseract/pull/4802", wait_until="domcontentloaded")
            s.page.wait_for_timeout(2500)
            s.start()
            s.cap("Two fixes for cross-compiling, now an upstream pull request")
            s.hold(5)
            s.stop()
            segs.append(render(s, f"{OUT}/03.mp4"))

            # 4. prove the port (sped up)
            s = Scene(b, "04-tests")
            s.page.goto(TTYD); s.page.wait_for_timeout(2500)
            s.page.mouse.click(W / 2, H / 2)
            sh("tmux clear-history -t qnx"); term_type(s, "clear", 20); s.page.wait_for_timeout(600)
            s.start()
            s.cap("27 images read on QNX, compared byte for byte with Linux (sped up)", "top")
            term_type(s, "sh tests/run-tests.sh 2>/dev/null")
            wait_pane(s, "RESULT:", 300); s.hold(5)
            s.stop()
            run = s.total - 5                 # the run, sped up to about 11 s; the result at normal speed
            segs.append(render(s, f"{OUT}/04a.mp4", end=run, speed=max(1.0, run / 11)))
            segs.append(render(s, f"{OUT}/04b.mp4", start=run))

            # 5. the line, served by QNX
            s = Scene(b, "05-dashboard", viewport=(round(W / 0.9), round(H / 0.9)))
            urllib.request.urlopen(urllib.request.Request(dash + "api/stress?level=0", method="POST"))
            urllib.request.urlopen(urllib.request.Request(dash + "api/reset", method="POST"))
            s.page.goto(dash); s.page.wait_for_timeout(1000)
            s.start()
            s.hold(20)                         # charts fill; trimmed off below
            s.mark("go")
            s.cap("A camera reads every carton. Tesseract checks lot, expiry and serial", "top"); s.hold(9)
            s.cap("Wrong lot, wrong expiry or a bad check digit: rejected", "top"); s.hold(9)
            s.cap("A label it can't read is rejected too. Nothing bad ships", "top"); s.hold(8)
            s.page.click("#m1")
            s.cap("Now every CPU spins at priority 15, below the gate", "top"); s.hold(9)
            s.cap("OCR starves, so cartons are rejected to be safe", "top"); s.hold(9)
            s.cap("The gate runs at priority 60. It never misses", "top"); s.hold(9)
            s.page.click("#m0")
            s.cap("", "top"); s.hold(5)
            s.page.click("#m2")
            s.cap("Same load at priority 70, above the gate: a priority bug", "top"); s.hold(7)
            s.cap("The gate stalls for seconds and cartons pass unchecked", "top"); s.hold(8)
            s.cap("On QNX, the priority design is the safety design", "top"); s.hold(7)
            s.stop()
            go = s.marks["go"] - s.t0
            segs.append(render(s, f"{OUT}/05.mp4", start=go))

            # 6. /dev/ocr
            s = Scene(b, "06-ocrfs")
            s.page.goto(TTYD); s.page.wait_for_timeout(2500)
            s.page.mouse.click(W / 2, H / 2)
            sh("tmux clear-history -t qnx"); term_type(s, "clear", 20); s.page.wait_for_timeout(600)
            s.start()
            s.cap("OCR as a QNX resource manager. Any process can use it")
            term_type(s, "ls -l /dev/ocr*"); s.hold(1.5)
            term_type(s, "cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr")
            wait_pane(s, "SN 335431-3", 60); s.hold(4)
            s.stop()
            segs.append(render(s, f"{OUT}/06.mp4"))

            # 7. the codelab
            s = Scene(b, "07-codelab")
            s.page.goto("https://vlww.github.io/Tesseract-QNX/codelab/", wait_until="networkidle")
            s.page.wait_for_timeout(1500)
            s.start()
            s.cap("A step-by-step codelab for porting CMake libraries to QNX")
            s.hold(2.5)
            for _ in range(3):
                s.page.keyboard.press("ArrowRight"); s.hold(1.6)
            s.page.goto("https://vlww.github.io/Tesseract-QNX/codelab/#step-7"); s.hold(2.5)
            s.stop()
            segs.append(render(s, f"{OUT}/07.mp4"))

            # 8. end card
            links = ('<div class="b"><div><span>Code</span>github.com/vlww/Tesseract-QNX</div>'
                     '<div><span>Codelab</span>vlww.github.io/Tesseract-QNX/codelab</div>'
                     '<div><span>Upstream PR</span>tesseract-ocr/tesseract #4802</div></div>')
            s = card(b, "08-end", card_html("hero.gif", links), 7)
            segs.append(render(s, f"{OUT}/08.mp4"))
            b.close()
    finally:
        ttyd.terminate()
        sh("tmux set -t qnx status on", check=False)

    lst = os.path.join(OUT, "segments.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{x}'\n" for x in segs)
    final = os.path.join(OUT, "demo.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", final], check=True)
    dur = float(sh(f"ffprobe -v error -show_entries format=duration -of csv=p=0 {final}"))
    print(f"{final}  {dur:.1f} s  {os.path.getsize(final) // 1024 // 1024} MB")


if __name__ == "__main__":
    main()
