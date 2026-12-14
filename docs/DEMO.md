# Demo video script (under 3:00)

Record at 1920×1080. Left: the dashboard in a browser on the host. Right (or cut-aways): a terminal
with an SSH session on the QNX VM. No music needed; if you use any, it must be your own or licensed.

| Time | Show | Say (roughly) |
|---|---|---|
| 0:00–0:15 | Dashboard running, cartons moving | "Every carton of medicine has to carry a lot, an expiry and a serial number, and a camera has to check them before the carton reaches a reject gate. This is Tesseract OCR, which until this week didn't exist for QNX, running on QNX 8.0 and doing that job." |
| 0:15–0:35 | Terminal: `uname -a` (QNX 8.0.0), `ls bin`, `file bin/tesseract`, `bin/tesseract tests/images/doc_notice.png -` | "It's the real upstream Tesseract 5.5.5 and Leptonica, cross-compiled with the QNX SDP. One script, one patch, and that patch fixes cross-compiling for everyone, so it went upstream." |
| 0:35–0:55 | `tests/run-tests.sh`: scroll to `RESULT: 27 of 27 identical to Linux x86_64` | "To prove the port is right, the target OCRs 27 images and compares every byte with the Linux build of the same sources. All identical." |
| 0:55–1:30 | Dashboard: camera view with word boxes, fields turning green/red, a wrong-lot carton rejected, the smudged label failing safe | "Tesseract reads only the printed region, in about N milliseconds. Each field is checked against the batch: here a lot number mix-up, O instead of Q, gets rejected. A smudged label can't be read, so it's rejected too. No bad carton gets through: escapes stay at zero." |
| 1:30–2:05 | Right panel: gate lateness ≈ flat line; click **Hog all CPUs below gate** | "The gate runs a 1 kHz loop, woken by a QNX timer pulse, at priority 60. OCR runs at 10. Now I load every CPU at priority 30. OCR starves, so cartons start failing safe, but look at the gate: its wake-up lateness doesn't move. That's the RTOS guarantee." |
| 2:05–2:30 | Click **Priority bug · 3 s**: gate rung turns red, latency spikes to seconds, late gate actuations | "Same load, but above the gate. That's a design bug, and you can see exactly what it costs: the gate stalls and cartons go through unchecked. On QNX, priorities are a contract you can see and test." |
| 2:30–2:50 | Terminal: `bin/ocrfs -r 0.03,0.40,0.68,0.45 -v &`, `cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr` | "And because this is QNX, OCR is also a resource manager. Any process, even a shell script, writes an image to /dev/ocr and reads back text, served at the caller's priority." |
| 2:50–3:00 | Repo page | "Tesseract for QNX: the port, the fix upstream, the tests, a codelab, and two QNX-native ways to use it. Link below." |

Before recording: `curl -X POST http://<vm>:8080/api/reset` (or the "reset counters" button), let it
run 30 s so the charts fill, and close other browser tabs.
