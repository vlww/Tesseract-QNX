# Demo video script (under 3:00)

Record at 1920×1080. Main shot: the dashboard in a browser, served by linecheck on the QNX VM.
Cut-aways: a terminal on the QNX serial console (`scripts/vm.sh console`, a root shell; the bundle is
in `/data/tesseract-qnx`). No music needed; if you use any, it must be your own or licensed.

The numbers in the narration are the ones we measured (see [`evidence/`](../evidence/)). Our VM had
no KVM, so QEMU emulated the CPU and OCR took about 0.7 s a label instead of ~20 ms natively; say so
once, it is honest and nobody minds.

| Time | Show | Say (roughly) |
|---|---|---|
| 0:00–0:15 | Dashboard running, cartons moving | "Every carton of medicine carries a lot, an expiry and a serial number, and a camera has to check them before the carton reaches a reject gate. This is Tesseract OCR, which didn't exist for QNX until now, running on QNX 8.0 and doing that job." |
| 0:15–0:35 | Console: `uname -a` (QNX 8.0.0), `cd /data/tesseract-qnx; ls bin`, `bin/tesseract --tessdata-dir share/tessdata tests/images/doc_sign.png -` | "It's the real upstream Tesseract 5.5.5 and Leptonica, cross-compiled with the QNX SDP by one script. Two small fixes were needed, and they fix cross-compiling Tesseract for everyone, so we've proposed them upstream." |
| 0:35–0:55 | Console: `sh tests/run-tests.sh`, ending on `RESULT: 27 of 27 results identical to Linux x86_64` (or show the line in `evidence/qnx-x86_64-console.log`) | "To prove the port is right, QNX reads 27 images and we compare every byte with the Linux build of the same sources. All identical." |
| 0:55–1:30 | Dashboard: camera view with word boxes, fields turning green/red, a wrong-lot carton rejected, a smudged label rejected | "Tesseract reads only the printed region. Each field is checked against the batch record, and the serial number's check digit too. A wrong lot or expiry is rejected; a smudged label can't be read, so it's rejected as well. Escapes, bad cartons that got through, stay at zero." |
| 1:30–2:05 | Priority list; click **Load below gate** | "The gate runs a 1 kHz loop, woken by a QNX timer pulse, at priority 60. OCR runs at 10. Now I load every CPU at priority 15. OCR starves, so cartons fail safe into the reject bin, and the gate never misses an actuation. On QNX the highest-priority ready thread runs, full stop." |
| 2:05–2:30 | **Normal**, then **Load above gate**: the CPU load row jumps above the gate, the delay spikes to seconds, a late actuation turns red | "Now the same load, but above the gate: a design bug. The gate stalls for almost three seconds and cartons go through unchecked. On QNX, priorities are a contract you can see and test." |
| 2:30–2:50 | Console: `bin/ocrfs -d share/tessdata -r 0.03,0.40,0.68,0.45 &`, then `cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr` | "And because this is QNX, OCR is also a resource manager. Any process, even a shell script, writes an image to /dev/ocr and reads back the text, served at the caller's priority." |
| 2:50–3:00 | Repo page | "Tesseract for QNX: the port, two fixes proposed upstream, tests, a codelab, and two QNX-native ways to use it. Link below." |

Before recording: press **Reset** (or `POST /api/reset`), let it run about 30 s so the charts fill,
and close other browser tabs. If the evidence run's `ocrfs` is already serving `/dev/ocr`, skip
starting it again and just run the `cp`/`cat` line.
