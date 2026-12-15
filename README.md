# Tesseract OCR for QNX 8.0

![Tesseract for QNX](docs/media/hero.gif)

**[Tesseract](https://github.com/tesseract-ocr/tesseract)**, the most widely used open-source OCR engine,
ported to **QNX 8.0**, with a real-time machine-vision demo that shows why you would want OCR on an RTOS.

| | |
|---|---|
| Upstream projects | [tesseract-ocr/tesseract](https://github.com/tesseract-ocr/tesseract) 5.5.5 (Apache-2.0), [DanBloomberg/leptonica](https://github.com/DanBloomberg/leptonica) 1.87.0 (BSD-2) |
| Upstream contributions | [`patches/tesseract/`](patches/tesseract/): **0001** Tesseract could not be configured for any cross target (`try_run`); **0002** it hard-coded `-lpthread`, which QNX does not have. Both are open upstream as [tesseract-ocr/tesseract#4802](https://github.com/tesseract-ocr/tesseract/pull/4802); **0003** backport of an upstream fix (#4741, after 5.5.5) so GCC 12 builds the aarch64 dot-product kernel. |
| QNX version | QNX SDP 8.0 (QNX OS 8.0.0) |
| Targets | x86_64 (QEMU; tests, demo and video) and aarch64le (Raspberry Pi 4/5, build-tested) |
| Toolchain | QNX `qcc`/`q++` (GCC 12) through CMake, [`cmake/qnx-toolchain.cmake`](cmake/qnx-toolchain.cmake) |
| Try it | [linecheck-qnx.vercel.app](https://linecheck-qnx.vercel.app/), the linecheck dashboard in your browser. The line is simulated, and the label text is what Tesseract read on QNX ([`site/`](site/)) |
| Codelab | [vlww.github.io/Tesseract-QNX/codelab](https://vlww.github.io/Tesseract-QNX/codelab/), step by step: port a CMake library to QNX 8.0 |
| Hackathon category | Open-Source Contribution & Ports |

Before this port, Tesseract and Leptonica did not exist for QNX: they are not on the
[QNX open-source dashboard](https://oss.qnx.com/), not in [qnx-ports](https://github.com/qnx-ports), and
not in the QNX Software Center.

## What's in the box

**1. The port.** One script builds Tesseract, Leptonica, libpng and zlib for QNX from their release
tags, applies our patches, and produces a self-contained bundle: static binaries plus the English model.
Upstream history is not copied here; [`versions.env`](versions.env) pins each project by URL and tag.

**2. `linecheck`: OCR print inspection on a packaging line.** Pharmaceutical cartons pass a camera.
Tesseract reads the **lot code, expiry date and serial number** on every label, and a 1 kHz control
loop drives a **reject gate** that must act on each carton at the exact moment it arrives, whether or
not OCR has finished. A carton with no verdict in time is rejected (fail safe). The dashboard is served
by the QNX target itself:

* the camera view with Tesseract's word boxes and confidences, and the verdict for each field
* the conveyor, with cartons that pass or are kicked into the reject bin
* the gate loop's wake-up lateness, live, with a histogram
* buttons that load every CPU **below** the gate (the gate is unaffected, OCR slows and cartons fail
  safe) or inject a **priority bug** that puts the load **above** the gate for 3 s (the gate stalls and
  cartons are mishandled)

This is real print-verification work: regulations such as the EU Falsified Medicines Directive and
the US DSCSA require every pack to carry a lot, expiry and serial number that must be verified.

**3. `ocrfs`: OCR as a QNX resource manager.** `ocrfs` adopts `/dev/ocr` and `/dev/ocr.json` in the
QNX pathname space. Any process, in any language, even a shell script, gets OCR through plain
`open`/`write`/`read`, with no library linked in:

```sh
# bin/ocrfs -r 0.03,0.40,0.68,0.45 -v &
# cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr
LOT K7Q2291
EXP 2027-08
SN 335431-3
```

Each `open()` gets its own OCB, so concurrent clients never see each other's results. Because every
request is a QNX message, `ocrfs` runs each request **at the priority of the client that sent it**
(message-passing priority inheritance), and waiting requests are received highest priority first: a
background job's OCR runs at background priority, and an urgent client goes to the front of the line.
(`ocrfs` is single-threaded, so it finishes the request in progress first.)

**4. Evidence that the port is right.** [`tests/run-tests.sh`](tests/run-tests.sh) runs on the target
and compares, byte for byte, what QNX recognizes against the Linux x86_64 build of the same sources
on 27 images.

## Results on QNX 8.0

Captured on QNX 8.0.0 x86_64 in QEMU, logs in [`evidence/`](evidence/). The host was a cloud VM
without KVM, so QEMU **emulated** the CPU: the timings below are slower and noisier than QNX on real
hardware. What they show is behavior, not speed.

| Check | Result on QNX |
|---|---|
| Same text as the Linux x86_64 build, byte for byte (3 documents + 24 labels) | **27 of 27 identical** |
| Stock `tesseract` CLI, `ocrbench`, `ocrfs`, `linecheck` | all run; `/dev/ocr` returns `LOT K7Q2291 / EXP 2027-08 / SN 335431-3` for carton 1 |
| OCR per label (emulated CPU, generic kernel) | p50 705 ms (native Linux build of the same code: ~20 ms) |
| linecheck, 151 cartons through normal, load and priority-bug phases | **0 escapes** (no bad carton shipped), 140 correct decisions; the 11 wrong ones are fail-safe rejects of good cartons |
| Load on every CPU *below* the gate (prio 15) | OCR starves, cartons with no verdict are rejected (fail safe); gate: **0 late actuations** |
| Priority bug: load *above* the gate (prio 70) for 3 s | gate stalled for **2.86 s**, 2 late actuations, then recovered by itself |

Two things the QNX run taught us that Linux did not:

* **The network stack has a priority.** io-sock is a user-space process whose threads run at
  priority 21 ([log](evidence/qnx-x86_64-console.log)). Our first load level, 30, starved it and the
  dashboard froze, while the gate at 60 kept running. The load now runs at 15. See
  [`docs/PORTING.md`](docs/PORTING.md#9-qnx-native-pieces-of-the-apps).
* **Emulated timer wake-ups.** 72% of the gate's 231,417 wake-ups were less than 5 µs late. Almost
  all the others were 2–10 ms late, in stretches that came and went with no change in the load inside
  QNX ([stats](evidence/linecheck-stats.json)). We put that down to QEMU emulating the CPU on a shared
  cloud VM. We have not measured with KVM or on hardware, so we make no latency claim for those.

## QNX-specific code, for reviewers

| What | Where |
|---|---|
| CMake toolchain for QNX 8.0 (qcc variants, SDP sysroot, x86_64/aarch64le) | [`cmake/qnx-toolchain.cmake`](cmake/qnx-toolchain.cmake) |
| Tesseract fixes: cross-compiling configure, `Threads::Threads` instead of `-lpthread` | [`patches/tesseract/`](patches/tesseract/) |
| Resource manager: `resmgr_attach`, extended OCB/attr, `io_read`/`io_write`/`close_ocb` | [`apps/ocrfs/ocrfs.c`](apps/ocrfs/ocrfs.c) |
| Periodic timer delivering a **pulse** (`timer_create` + `SIGEV_PULSE_INIT` + `MsgReceivePulse`) | [`apps/common/rt.cpp`](apps/common/rt.cpp) |
| Priority design: gate 60 > camera 50 > web 40 > network stack (io-sock) > load 15 > OCR 10, `SCHED_FIFO`/`SCHED_RR` | [`apps/linecheck/linecheck.cpp`](apps/linecheck/linecheck.cpp) |
| `libsocket` for the io-sock network stack | [`apps/CMakeLists.txt`](apps/CMakeLists.txt) |
| What had to change and why | [`docs/PORTING.md`](docs/PORTING.md) |

## Build and run

You need an **x86_64 Linux host** (Ubuntu 22.04/24.04) with QNX SDP 8.0 installed through the QNX
Software Center (free [QNX Everywhere](https://www.qnx.com/getqnx) license). macOS and ARM hosts are
not supported by the SDP. For full-speed QEMU, use a host with KVM (on a cloud VM, pick a size with
nested virtualization).

```sh
git clone https://github.com/vlww/Tesseract-QNX && cd Tesseract-QNX
scripts/setup-ubuntu.sh                # build tools, QEMU/KVM, libvirt bridge (once)
source ~/qnx800/qnxsdp-env.sh

scripts/build.sh                       # QNX 8.0 x86_64 -> build/qnx-x86_64/tesseract-qnx-qnx-x86_64.tar.gz
scripts/build.sh --arch aarch64le        # QNX 8.0 aarch64le (Raspberry Pi 4/5)

scripts/vm.sh create                   # QNX 8.0 VM image (mkqnximage)
scripts/vm.sh bake                     # put the bundle on the image's /data partition
scripts/vm.sh start                    # boot: runs the checks, then starts linecheck
                                       # (output in build/vm/console.log)
scripts/vm.sh console                  # root shell on QNX; the bundle is in /data/tesseract-qnx
# dashboard: http://$(scripts/vm.sh ip):8080/  (scripts/expose.sh forwards it to other machines)
```

At boot, [`tests/qnx-evidence.sh`](tests/qnx-evidence.sh) runs `tests/run-tests.sh`, `ocrbench` and
`ocrfs`, then starts `linecheck`, all on the serial console. If the image's sshd works on your host,
`scripts/deploy.sh` copies the bundle over ssh instead.

`scripts/build.sh --target host` builds the same sources for Linux. That build is the baseline the
tests compare against (`scripts/make-expected.sh`).

Bundle layout on the target: `bin/` (tesseract, linecheck, ocrfs, ocrbench), `share/tessdata/`
(English LSTM model from `tessdata_fast`), `demo/`, `tests/`.

## Repository layout

```
versions.env            upstream URLs and pinned tags
cmake/                  QNX toolchain file; build-time switches injected into Tesseract
patches/tesseract/      our changes to Tesseract (git format-patch, applied with git am)
scripts/                build.sh, vm.sh, expose.sh, deploy.sh, setup-ubuntu.sh, make-expected.sh
apps/common/            OCR engine wrapper, real-time helpers, tiny HTTP/SSE server
apps/linecheck/         the inspection-line demo
apps/ocrfs/             the /dev/ocr resource manager
apps/ocrbench/          batch OCR + timing, used by the tests
demo/                   dashboard (web/), carton labels + ground truth (labels/), label generator
tests/                  test images, expected Linux output, run-tests.sh, qnx-evidence.sh
docs/                   PORTING.md, CODELAB.md, DEMO.md, media/ (banners: scripts/make-banners.py)
evidence/               logs captured on QNX
site/                   browser version of the linecheck dashboard (linecheck-qnx.vercel.app)
video/                  fonts, icons and captions for the demo video (scripts/make-video.py)
```

## License

The code in this repository is under the Apache License 2.0 ([LICENSE](LICENSE)). Tesseract
(Apache-2.0), Leptonica (BSD-2-Clause), libpng (libpng license) and zlib (zlib license) are fetched
from upstream at build time under their own licenses. The `eng.traineddata` model comes from
[tesseract-ocr/tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) (Apache-2.0). The carton
labels and test images are generated by scripts in this repository and contain no third-party content.
