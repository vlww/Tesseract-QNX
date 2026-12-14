#!/usr/bin/env python3
"""Build the hosted codelab (docs/codelab/index.html) from docs/CODELAB.md.

CODELAB.md stays the source; this turns it into a step-by-step site: one step
per page, a step list with time left, copy buttons on code, keyboard and
next/back navigation. GitHub Pages serves docs/, so the site is at
https://vlww.github.io/Tesseract-QNX/codelab/

    pip install markdown
    scripts/make-codelab-site.py
"""
import html
import json
import os
import re

import markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "docs", "CODELAB.md")
OUT = os.path.join(ROOT, "docs", "codelab", "index.html")
REPO = "https://github.com/vlww/Tesseract-QNX"


def md_to_html(text):
    h = markdown.markdown(text, extensions=["fenced_code", "tables"])
    # links relative to docs/ -> GitHub; media -> the site's copy of docs/media
    def link(m):
        attr, url = m.group(1), m.group(2)
        if url.startswith(("http", "#", "mailto:")):
            return m.group(0)
        if url.startswith("media/"):
            return f'{attr}="../{url}"'
        path = os.path.normpath(os.path.join("docs", url)).replace(os.sep, "/")
        kind = "tree" if url.endswith("/") else "blob"
        return f'{attr}="{REPO}/{kind}/main/{path}"'
    h = re.sub(r'(href|src)="([^"]+)"', link, h)
    h = h.replace('<a href="http', '<a target="_blank" rel="noopener" href="http')
    return h


def parse():
    md = open(SRC, encoding="utf-8").read()
    title = re.search(r"^# (.+)$", md, re.M).group(1)
    first = re.search(r"^!\[Step 0", md, re.M).start()
    intro = md[md.index("\n", md.index("# ")):first]
    intro = re.sub(r"^!\[[^\]]*\]\(media/codelab/hero\.gif\)\s*$", "", intro, flags=re.M)
    intro = re.sub(r"\n---\s*$", "", intro.strip())
    steps = [{"id": "overview", "num": "", "title": "Overview", "min": 0,
              "banner": "../media/codelab/hero.gif", "html": md_to_html(intro)}]
    parts = re.split(r"^(?=!\[Step \d+)", md[first:], flags=re.M)
    outro = ""
    for p in parts:
        if not p.strip():
            continue
        m = re.match(r"!\[Step (\d+): ([^\]]*)\]\(([^)]+)\)\s+## \d+\. (.+?) \((\d+) min\)[ \t]*\n", p)
        body = p[m.end():]
        if "\n---" in body:
            body, outro = body.split("\n---", 1)
        steps.append({"id": f"step-{m.group(1)}", "num": m.group(1), "title": m.group(2),
                      "min": int(m.group(5)), "banner": "../" + m.group(3), "html": md_to_html(body)})
    outro = outro.strip()
    done = md_to_html(outro) + md_to_html(
        f"Where to go next:\n\n"
        f"* [The Tesseract-QNX repository]({REPO}), with the build scripts, apps and tests\n"
        f"* [Porting notes]({REPO}/blob/main/docs/PORTING.md): every change and why it was needed\n"
        f"* [The upstream pull request](https://github.com/tesseract-ocr/tesseract/pull/4802) with the two CMake fixes\n"
        f"* [The QNX test log]({REPO}/blob/main/evidence/qnx-x86_64-console.log) from a run on QNX 8.0\n")
    steps.append({"id": "done", "num": "", "title": "You did it", "min": 0,
                  "banner": "../media/hero.gif", "html": done})
    return title, steps


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Codelab: port a CMake library to QNX 8.0</title>
<meta name="description" content="Port Tesseract OCR to QNX 8.0 step by step: a CMake toolchain file, cross-compile fixes, proving the port against Linux, a resource manager and a real-time demo.">
<meta property="og:title" content="Codelab: port a CMake library to QNX 8.0">
<meta property="og:description" content="Tesseract OCR on QNX 8.0, in 8 steps and about 90 minutes.">
<meta property="og:image" content="https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/hero.png">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Crect width='16' height='16' fill='%232e3431'/%3E%3Crect width='4' height='16' fill='%23d99c17'/%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,300..800&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>
  :root {
    --ground: #d3d6d0; --panel: #e2e4df; --paper: #eceee9; --ink: #1e2321; --ink2: #555c57;
    --rule: #aab0a8; --belt: #2e3431; --deep: #232826; --caution: #d99c17; --alarm: #c42d24;
    --font: "Archivo", "Helvetica Neue", Arial, sans-serif;
    --mono: "JetBrains Mono", ui-monospace, Menlo, Consolas, monospace;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; background: var(--ground); color: var(--ink); }
  body { font: 400 16px/1.6 var(--font); }
  a { color: var(--ink); text-decoration-color: var(--caution); text-decoration-thickness: 2px; text-underline-offset: 3px; }

  .top { position: sticky; top: 0; z-index: 5; display: flex; align-items: center; gap: 24px; height: 60px; padding: 0 24px 0 28px; background: var(--belt); color: var(--ground); border-left: 8px solid var(--caution); }
  .top .name { font-weight: 800; font-stretch: 125%; font-size: 18px; white-space: nowrap; }
  .top .sub { color: var(--rule); font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .top .left { margin-left: auto; font-size: 14px; color: var(--rule); white-space: nowrap; }
  .top .left b { color: var(--caution); font-weight: 700; }
  .top a { color: var(--ground); font-size: 14px; }
  .bar { position: sticky; top: 60px; z-index: 5; height: 4px; background: var(--deep); }
  .bar div { height: 100%; width: 0; background: var(--caution); transition: width .3s; }

  .wrap { display: grid; grid-template-columns: 280px minmax(0, 1fr); min-height: calc(100vh - 64px); }
  nav { position: sticky; top: 64px; align-self: start; height: calc(100vh - 64px); overflow: auto; padding: 20px 0; background: var(--panel); border-right: 1px solid var(--rule); }
  nav ol { list-style: none; margin: 0; padding: 0; }
  nav li a { display: grid; grid-template-columns: 30px 1fr auto; gap: 8px; align-items: baseline; padding: 9px 20px 9px 16px; text-decoration: none; color: var(--ink2); border-left: 4px solid transparent; }
  nav li a .n { font-weight: 800; font-stretch: 62%; font-size: 20px; text-align: right; color: var(--rule); }
  nav li a .m { font-size: 13px; color: var(--rule); }
  nav li a:hover { background: var(--ground); }
  nav li.seen a .n { color: var(--ink2); }
  nav li.on a { color: var(--ink); background: var(--paper); border-left-color: var(--caution); font-weight: 600; }
  nav li.on a .n { color: var(--caution); }

  main { padding: 32px 48px 80px; }
  article { max-width: 860px; margin: 0 auto; }
  .banner { display: block; width: 100%; height: auto; margin: 0 0 28px; }
  article h2.t { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  article h2, article h3 { font-weight: 700; line-height: 1.25; }
  article h2 { font-size: 24px; margin: 36px 0 12px; }
  article h3 { font-size: 19px; margin: 28px 0 8px; }
  article p, article li { max-width: 72ch; }
  article img { max-width: 100%; height: auto; }
  article code { font: 500 .88em var(--mono); background: var(--panel); padding: 1px 5px; }
  article pre { position: relative; margin: 18px 0; padding: 18px 84px 18px 20px; background: var(--belt); color: var(--ground); overflow-x: auto; border-left: 4px solid var(--caution); }
  article pre code { background: none; padding: 0; color: inherit; font: 400 14px/1.6 var(--mono); }
  article pre .copy { position: absolute; top: 8px; right: 8px; font: 600 12px var(--font); color: var(--ground); background: var(--deep); border: 1px solid var(--ink2); padding: 4px 10px; cursor: pointer; }
  article pre .copy:hover { border-color: var(--caution); }
  article blockquote { margin: 20px 0; padding: 12px 18px; background: var(--paper); border-left: 4px solid var(--caution); }
  article blockquote p { margin: 6px 0; }
  article table { border-collapse: collapse; margin: 16px 0; font-size: 15px; }
  article th, article td { text-align: left; padding: 8px 14px 8px 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
  article hr { border: 0; border-top: 1px solid var(--rule); margin: 32px 0; }

  .steps { display: flex; justify-content: space-between; gap: 12px; max-width: 860px; margin: 44px auto 0; padding-top: 20px; border-top: 2px solid var(--ink); }
  .steps button { font: 600 15px var(--font); padding: 12px 22px; cursor: pointer; border: 2px solid var(--ink); background: transparent; color: var(--ink); }
  .steps button.next { background: var(--ink); color: var(--paper); margin-left: auto; }
  .steps button:hover { border-color: var(--caution); }
  .steps button[hidden] { display: none; }
  button:focus-visible, a:focus-visible { outline: 3px solid var(--caution); outline-offset: 2px; }
  .keys { max-width: 860px; margin: 14px auto 0; font-size: 13px; color: var(--ink2); text-align: right; }

  .menu { display: none; }
  @media (max-width: 900px) {
    .wrap { grid-template-columns: 1fr; }
    nav { position: static; height: auto; display: none; border-right: 0; border-bottom: 1px solid var(--rule); }
    nav.open { display: block; }
    .menu { display: inline-block; background: none; border: 1px solid var(--rule); color: var(--ground); font: 600 13px var(--font); padding: 6px 10px; }
    .top .sub, .keys { display: none; }
    main { padding: 20px 18px 60px; }
  }
  @media (prefers-reduced-motion: reduce) { .bar div { transition: none; } }
</style>
</head>
<body>
<header class="top">
  <button class="menu" id="menu" aria-expanded="false" aria-controls="nav">Steps</button>
  <span class="name">Tesseract-QNX</span>
  <span class="sub">Port a CMake library to QNX 8.0</span>
  <span class="left" id="left"></span>
  <a href="https://github.com/vlww/Tesseract-QNX" target="_blank" rel="noopener">Source</a>
</header>
<div class="bar" aria-hidden="true"><div id="bar"></div></div>
<div class="wrap">
  <nav id="nav" aria-label="Codelab steps"><ol id="list"></ol></nav>
  <main>
    <article id="page" aria-live="polite"></article>
    <div class="steps">
      <button id="back">Back</button>
      <button id="next" class="next">Next</button>
    </div>
    <div class="keys">Arrow keys move between steps</div>
  </main>
</div>
<script>
"use strict";
const STEPS = __STEPS__;
const $ = (id) => document.getElementById(id);
const seen = new Set(JSON.parse((() => { try { return localStorage.getItem("cl-seen") || "[]"; } catch (e) { return "[]"; } })()));

function build() {
  $("list").innerHTML = STEPS.map((s, i) =>
    `<li id="li-${i}"><a href="#${s.id}"><span class="n">${s.num}</span><span>${s.title}</span><span class="m">${s.min ? s.min + " min" : ""}</span></a></li>`).join("");
}

function show(i) {
  i = Math.max(0, Math.min(STEPS.length - 1, i));
  const s = STEPS[i];
  seen.add(s.id);
  try { localStorage.setItem("cl-seen", JSON.stringify([...seen])); } catch (e) {}
  const heading = s.num ? `Step ${s.num}. ${s.title}` : s.title;
  $("page").innerHTML = `<img class="banner" src="${s.banner}" alt="${heading}"><h2 class="t">${heading}</h2>${s.html}`;
  $("page").querySelectorAll("pre").forEach((pre) => {
    const b = document.createElement("button");
    b.className = "copy"; b.textContent = "Copy";
    b.onclick = () => navigator.clipboard.writeText(pre.querySelector("code").innerText.trim())
      .then(() => { b.textContent = "Copied"; setTimeout(() => (b.textContent = "Copy"), 1200); });
    pre.appendChild(b);
  });
  STEPS.forEach((t, k) => {
    const li = $("li-" + k);
    li.classList.toggle("on", k === i); li.classList.toggle("seen", seen.has(t.id));
    if (k === i) li.firstChild.setAttribute("aria-current", "step"); else li.firstChild.removeAttribute("aria-current");
  });
  const left = STEPS.slice(i).reduce((a, t) => a + t.min, 0);
  $("left").innerHTML = left ? `About <b>${left} min</b> left` : "Finished";
  $("bar").style.width = `${100 * i / (STEPS.length - 1)}%`;
  $("back").hidden = i === 0;
  $("next").textContent = i === STEPS.length - 2 ? "Finish" : i === STEPS.length - 1 ? "Open the repository" : "Next";
  document.title = `${heading} | Tesseract-QNX codelab`;
  window.scrollTo(0, 0);
  $("nav").classList.remove("open"); $("menu").setAttribute("aria-expanded", "false");
  cur = i;
}

let cur = 0;
const idx = () => Math.max(0, STEPS.findIndex((s) => "#" + s.id === location.hash));
const go = (i) => { if (i >= 0 && i < STEPS.length) location.hash = STEPS[i].id; };
$("back").onclick = () => go(cur - 1);
$("next").onclick = () => cur === STEPS.length - 1 ? window.open("https://github.com/vlww/Tesseract-QNX", "_blank") : go(cur + 1);
$("menu").onclick = () => { const o = $("nav").classList.toggle("open"); $("menu").setAttribute("aria-expanded", String(o)); };
window.addEventListener("hashchange", () => show(idx()));
document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea") || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "ArrowRight") go(cur + 1);
  if (e.key === "ArrowLeft") go(cur - 1);
});
build();
show(idx());
</script>
</body>
</html>
"""


def main():
    title, steps = parse()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    data = json.dumps(steps, ensure_ascii=False).replace("</", "<\\/")
    open(OUT, "w", encoding="utf-8").write(PAGE.replace("__STEPS__", data))
    # the site root sends visitors to the codelab; .nojekyll serves docs/ as is
    open(os.path.join(ROOT, "docs", "index.html"), "w").write(
        '<!DOCTYPE html><meta charset="utf-8"><title>Tesseract-QNX</title>'
        '<meta http-equiv="refresh" content="0; url=codelab/"><a href="codelab/">Codelab</a>\n')
    open(os.path.join(ROOT, "docs", ".nojekyll"), "w").close()
    print(OUT, len(steps), "pages:", ", ".join(s["title"] for s in steps))


if __name__ == "__main__":
    main()
