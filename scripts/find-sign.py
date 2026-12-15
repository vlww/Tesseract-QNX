#!/usr/bin/env python3
"""Look up freely licensed photos of signs on Wikimedia Commons and make a
contact sheet, to pick a real-world image for the video.

    scripts/find-sign.py OUTDIR "query one" "query two" ...
"""
import io
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
UA = {"User-Agent": "tesseract-qnx-video/1.0 (github.com/vlww/Tesseract-QNX)"}
found = []
for q in sys.argv[2:]:
    p = dict(action="query", generator="search", gsrsearch=f"filetype:bitmap {q}", gsrnamespace=6, gsrlimit=12,
             prop="imageinfo", iiprop="url|extmetadata|size", iiurlwidth=1200, format="json")
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(p)
    data = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30))
    for pg in (data.get("query", {}).get("pages", {}) or {}).values():
        ii = pg["imageinfo"][0]
        md = ii.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "?")
        found.append(dict(title=pg["title"], thumb=ii["thumburl"], url=ii["descriptionurl"], lic=lic,
                          artist=md.get("Artist", {}).get("value", "")[:120]))
tiles = []
with open(os.path.join(out, "list.txt"), "w") as f:
    for i, c in enumerate(found):
        try:
            b = urllib.request.urlopen(urllib.request.Request(c["thumb"], headers=UA), timeout=30).read()
        except Exception as e:
            continue
        path = os.path.join(out, f"c{i:02d}.jpg")
        Image.open(io.BytesIO(b)).convert("RGB").save(path, quality=92)
        ocr = subprocess.run(["tesseract", path, "-", "--psm", "11"], capture_output=True, text=True).stdout
        ocr = " ".join(ocr.split())[:140]
        f.write(f"c{i:02d} | {c['lic']} | {c['title']} | {c['url']} | OCR: {ocr}\n")
        tiles.append((i, path))
for k in range(0, len(tiles), 12):
    sheet = Image.new("RGB", (1920, 1080), "white")
    d = ImageDraw.Draw(sheet)
    for j, (i, path) in enumerate(tiles[k:k + 12]):
        im = Image.open(path)
        im.thumbnail((470, 350))
        x, y = (j % 4) * 480, (j // 4) * 360
        sheet.paste(im, (x, y))
        d.rectangle((x, y, x + 50, y + 22), fill="red")
        d.text((x + 6, y + 4), f"c{i:02d}", fill="white")
    sheet.save(os.path.join(out, f"sheet{k // 12}.png"))
print(len(tiles), "candidates")
