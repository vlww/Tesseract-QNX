---

![Tesseract for QNX](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/hero.gif)

**Tesseract is the most widely used open source OCR engine, and until now, it hasn't been ported to QNX.**

| | |
|---|---|
| **Category** | Open-Source Contribution & Ports |
| **Upstream** | [tesseract-ocr/tesseract](https://github.com/tesseract-ocr/tesseract) 5.5.5 and [DanBloomberg/leptonica](https://github.com/DanBloomberg/leptonica) 1.87.0 |
| **Upstream PR** | [tesseract-ocr/tesseract#4802](https://github.com/tesseract-ocr/tesseract/pull/4802) |
| **QNX** | SDP 8.0. x86_64 tested in QEMU, aarch64le builds |
| **Code** | [github.com/vlww/Tesseract-QNX](https://github.com/vlww/Tesseract-QNX) |
| **Demo** | [linecheck-qnx.vercel.app](https://linecheck-qnx.vercel.app/) |
| **Codelab** | [vlww.github.io/Tesseract-QNX/codelab](https://vlww.github.io/Tesseract-QNX/codelab/) |

---

![Inspiration](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/inspiration.gif)

## Inspiration

Americans filled about 7.1 billion retail and long-term care prescriptions in 2024. Every one of those packs carries a lot number, an expiry date and a unique serial number, printed for people and encoded in a 2D barcode. The DSCSA requires it in the US and the Falsified Medicines Directive requires it in Europe, and packaging lines check that print with cameras.

The print matters because things go wrong on both ends. The World Health Organization estimates that at least 1 in 10 medicines in low and middle income countries is substandard or falsified ([WHO](https://www.who.int/news-room/fact-sheets/detail/substandard-and-falsified-medical-products)), and serial numbers are how the supply chain catches fakes. And according to FDA figures, around 30% of tablet recalls between 2008 and 2012 involved packaging and labeling ([GMP Compliance](https://www.gmp-compliance.org/gmp-news/deviations-in-packaging-are-increasing)).

The camera is only half of it though. Further down the belt a reject gate has to knock a bad carton off at the exact moment it arrives, whether or not the vision software has finished.

That split is why I picked this project. Reading text is a machine learning problem, but firing the gate on time is a real-time problem, and that's what QNX was built for. Tesseract is the obvious open source answer to the first problem, but it wasn't on the QNX open source dashboard, in qnx-ports or in the Software Center. So I ported it and built the line around it.

---

![What it does](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/what-it-does.gif)

## What It Does

| Piece | What it is |
|---|---|
| **The port** | One script cross-compiles Tesseract, Leptonica, libpng and zlib for QNX 8.0 and packs static binaries with the English model |
| **The proof** | 27 images read on QNX come out byte for byte identical to the Linux build of the same source |
| **Real-world text** | A photo of a forklift warning sign reads as CAUTION, FORKLIFT, TRAFFIC, KEEP CLEAR on QNX, every word at 93 to 96% confidence |
| **linecheck** | A pharma packaging line. Tesseract reads the lot, expiry and serial on each carton and checks them against the batch record and the serial's check digit. A 1 kHz gate loop rejects anything wrong, and anything still unread when it gets there |
| **ocrfs** | OCR as a QNX resource manager. Any process in any language writes an image to `/dev/ocr` and reads back the text, or reads `/dev/ocr.json` for every word with its box and confidence |

The dashboard is served by linecheck from the QNX target, and it has two buttons for breaking things on purpose.

**Load below gate** spins a busy thread on every CPU at priority 15. OCR starves, cartons with no verdict get rejected to be safe, and the gate never misses.

**Load above gate** runs the same load at priority 70 for three seconds. The gate stalls and cartons ride through unchecked. It's a priority bug you can watch happen.

You can press both buttons yourself in the [browser version of linecheck](https://linecheck-qnx.vercel.app/). It's the same dashboard code. The line is simulated in your browser, but every label's text is what Tesseract read on QNX, and the timing follows the run recorded on QNX.

---

![How I built it](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/how-i-built-it.gif)

## How I Built It

I started from the toolchain. A CMake toolchain file drives `qcc` and `q++` with the right `-V` variant for x86_64 or aarch64le, and `build.sh` clones each project at a pinned release tag, applies my patches, and builds everything static into one bundle.

```sh
source ~/qnx800/qnxsdp-env.sh
scripts/build.sh                    # QNX 8.0 x86_64
scripts/build.sh --arch aarch64le   # Raspberry Pi 4 and 5
scripts/vm.sh create && scripts/vm.sh bake && scripts/vm.sh start
```

The apps are C++ and C on top of Tesseract's API. linecheck has a camera thread, OCR workers, the gate loop and a small HTTP server that streams events to the dashboard. ocrfs is a classic QNX resource manager.

I had no QNX hardware, so everything ran on an Azure for Students VM. That VM had no KVM, so QEMU had to emulate the CPU. The QNX image's sshd crashed under emulation, so I stopped depending on ssh. `vm.sh bake` writes the bundle straight into the image's `/data` partition and runs the whole test suite at boot, with every result on the serial console. The same trick put a real photo onto the target for the sign test.

To prove the port is correct I built the exact same source for Linux and compared outputs. Both sides use Tesseract's portable dot product kernel for the comparison so SIMD rounding can't hide a real difference.

---

![Technological implementation](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/technology.gif)

## Technological Implementation

### Changes to Tesseract

| Patch | Problem | Fix | Status |
|---|---|---|---|
| **0001** | Configure runs a test program with `try_run()`, which is impossible when cross-compiling. This breaks every cross build, Yocto and Android included | Skip the run-time test when there's no emulator | [Open as #4802](https://github.com/tesseract-ocr/tesseract/pull/4802) |
| **0002** | `-lpthread` was hard-coded and QNX has threads in libc | Link `Threads::Threads` | [Open as #4802](https://github.com/tesseract-ocr/tesseract/pull/4802) |
| **0003** | GCC 12 refuses to inline the ARM dot product intrinsics, so aarch64 builds fail | Backport of upstream's own fix from #4741, which landed after 5.5.5 | Backport |

### QNX-native code

| What | How |
|---|---|
| 1 kHz gate loop | `timer_create` with `SIGEV_PULSE_INIT` delivers a pulse every millisecond to a `SCHED_FIFO` thread at priority 60 that waits in `MsgReceivePulse` |
| Priority design | Gate 60, camera 50, web 40, io-sock 21, load 15, OCR 10 under `SCHED_RR` |
| `/dev/ocr` | `resmgr_attach` with an extended OCB per `open()`, so concurrent clients never see each other's results. `/dev/ocr.json` returns every word with its box and confidence |
| Priority inheritance | Every OCR request is a message, so ocrfs runs it at the priority of the client that sent it |
| Networking | io-sock through `libsocket` for the dashboard's event stream |

### Results on QNX 8.0

| Check | Result |
|---|---|
| Same text as the Linux build, 3 documents and 24 labels | **27 of 27 identical** |
| Real photo of a forklift sign | **All 5 words read**, confidence 93 to 96 |
| linecheck across normal, load and priority bug phases | **0 bad cartons shipped** out of 151 |
| Load on every CPU below the gate | **0 late gate actuations** |
| Priority bug, load above the gate | Gate stalled **2.86 s**, then recovered on its own |
| `/dev/ocr` on carton 1 | `LOT K7Q2291` `EXP 2027-08` `SN 335431-3`, word confidence 68 to 96 |
| aarch64le | All four binaries build for ARM |

Every number above comes from the QNX serial console, and the full log is in the repo's [`evidence/`](https://github.com/vlww/Tesseract-QNX/tree/main/evidence) folder along with the line's statistics. Because QEMU was emulating the CPU, OCR took ~0.7 s per label on QNX versus ~20 ms for the native Linux build, so I spaced the cartons out to match. The timings are slower than real hardware but the behavior is the same.

---

![Design](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/design.gif)

## Design

I wanted linecheck to look like something you'd find bolted to a packaging line, so the dashboard follows the idea behind ISA-101 operator screens. The normal state is quiet gray, and color only shows up when something needs attention. Red means a reject or a stalled gate. Yellow means the CPUs are loaded.

![linecheck dashboard](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/dashboard.gif)

_The dashboard, recorded from the Linux build of the same code. In the demo video it's served by QNX._

The conveyor is the center of the screen. Each carton gets a check or an X on its label once it's been read, rejected cartons drop through a flap into the bin, and the rejected and shipped counts sit on the bin and at the end of the line. Below that you see the label Tesseract just read with its word boxes, the three fields, the verdict, and the gate's priority list. When you press **Load above gate** the load row slides above the gate in red, so the bug is visible before you even look at the numbers.

It's a complete product, not just a proof of concept, finished with a demo anyone can try and a step-by-step codelab.

| You get | |
|---|---|
| **One-command build** | `scripts/build.sh` for x86_64 or aarch64le |
| **One-command VM** | `scripts/vm.sh` creates, bakes and boots a QNX 8.0 image and gives you a root console |
| **Tests** | `run-tests.sh` runs on the target and compares against Linux |
| **Demo** | [linecheck in the browser](https://linecheck-qnx.vercel.app/), for judges and readers without a QNX target |
| **Docs** | README, porting notes, and a [hosted codelab](https://vlww.github.io/Tesseract-QNX/codelab/) that walks through the port step by step |
| **Demo video** | Narrated and captioned, with footage recorded from the real QNX target |

---

![Potential impact](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/impact.gif)

## Potential Impact

QNX already targets industrial automation, medical devices and robotics, and pharmaceutical packaging sits right where those meet. Every serialized pack has to be printed correctly and checked, and a bad carton that ships turns into a recall. A false reject just costs a carton. linecheck is built around that asymmetry, so when it isn't sure it rejects.

Lines like this often split the work between a vision PC and a separate controller, because it's hard to trust OCR on the same machine as the thing that fires the gate. QNX makes that trust something you can design and test.

| What the line needs | What QNX gives it | Where linecheck shows it |
|---|---|---|
| A gate that fires on time no matter what | Strict priority scheduling with a 1 kHz timer pulse | Full CPU load below the gate, 0 late actuations |
| Heavy AI work on the same computer | OCR runs at priority 10, below everything that matters | OCR starves under load, and the gate doesn't notice |
| A way to catch design mistakes | The scheduler does exactly what the priorities say | One wrong priority stalls the gate for 2.86 s, on screen |
| Many programs sharing one model | Resource managers and message passing | `/dev/ocr` with priority inheritance |
| A path to certification | QNX OS for Safety 8.0, certified to IEC 61508 SIL 3 and IEC 62304 Class C, is binary compatible with SDP 8.0 | Built and tested on SDP 8.0 |

That last row is what makes this more than a demo. QNX says its [OS for Safety 8.0](https://blackberry.qnx.com/en/products/safety-certified/qnx-os-for-safety) is certified to ISO 26262 ASIL D, IEC 61508 SIL 3 and IEC 62304 Class C, and that [projects built for SDP 8.0 run on it unchanged](https://qnx.software/en/software/products-and-solutions/qnx-os-and-os-for-safety). A safety-relevant gate and an uncertified neural network can share one machine, as long as the network can't hurt the gate. On QNX that's a priority number you can test.

Tesseract on QNX is useful well beyond pharma.

| Industry | Text to read |
|---|---|
| Food and beverage | Lot codes and best-before dates |
| Automotive | Part numbers and VIN plates |
| Logistics | Shipping labels |
| Medical devices | UDI labels |
| Industrial safety | Warning signs and equipment plates, like the forklift sign I read on QNX |

The resource manager, ocrfs, makes all of those reachable from any process on the system without linking a library.

---

![Innovation](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/innovation.gif)

## Innovation & AI Creativity

Tesseract reads text with an LSTM neural network. Most demos treat inference as something you wait for. linecheck assumes inference **will** sometimes be late and makes late mean reject, so the AI can never cause an unsafe outcome, only a cautious one.

Exposing the model as `/dev/ocr` is the most QNX thing in the project. A neural network becomes a file that any program can use with `cp` and `cat`, and because QNX message passing carries the caller's priority, OCR work gets done at the priority of whoever asked for it. On most systems that means writing a daemon and a protocol. On QNX it's a few hundred lines of resource manager. It also keeps the model in its own process, separate from every program that uses it.

I tried to get the domain details right too.

- Serial numbers carry a Luhn check digit, so a misread digit is caught even when the text looks fine
- The test labels include a lot printed with an O where a Q should be, the kind of mix-up that really happens
- Smudged labels fail safe instead of being guessed at
- `/dev/ocr.json` gives a confidence for every word, and the dashboard draws low confidence words in yellow so an operator can see what the model wasn't sure about
- The dashboard counts escapes and false rejects separately, because on a real line they cost very different amounts

---

![Challenges](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/challenges.gif)

## Challenges

- **Tesseract couldn't be configured for any cross target.** I reproduced the `try_run()` failure without QNX by building for my own host with a toolchain file, then fixed it at the source.
- **The aarch64 build kept quietly becoming x86_64.** CMake's compiler checks and libpng's header generator both called `qcc` without the target variant, and `qcc` fell back to its default. An x86_64 build can never show this bug.
- **GCC 12 and ARM dot product intrinsics.** I found that upstream had fixed this a week earlier and backported their change instead of inventing my own.
- **No KVM.** The image hung on one QEMU CPU model and sshd crashed on all of them, so I rebuilt the workflow around baking the bundle into the image and running at boot.
- **The dashboard froze under load.** My first load level ran at priority 30. The gate kept running fine, but the dashboard went dead. It turned out io-sock, QNX's network stack, is a normal process at priority 21, and my load was starving it.
- **Real photos are harder than clean labels.** On a wide crop of the sign photo, Tesseract picked up wood grain and the pictogram as text. Cropping to the sign's text panel in grayscale, the same region-of-interest idea linecheck uses, got every word right.

---

![Accomplishments](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/accomplishments.gif)

## Accomplishments

- The first Tesseract and Leptonica port for QNX that I could find anywhere
- 27 out of 27 outputs byte-identical to Linux, so the port reads text exactly the same way
- Two CMake fixes that help anyone who cross-compiles Tesseract, not just QNX users
- 0 bad cartons shipped on QNX, through normal running, full CPU load and an injected priority bug
- A real-world photo read correctly on QNX, word for word
- A fresh clone of the repo builds from scratch and passes on QNX with no manual steps
- A version of linecheck anyone can try in a browser, plus a codelab so others can port their own libraries

---

![What I learned](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/what-i-learned.gif)

## What I Learned

On QNX almost everything is a process with a priority, including the network stack and drivers. When I designed the priority ladder I was only thinking about my own threads, and the io-sock freeze taught me to think about everything the real-time path depends on.

I also learned that a port isn't done when it compiles. Comparing outputs against a trusted build is what turned "it runs" into "it's right". And the bugs that only show up on a second architecture are worth hunting down early, because the default one hides them.

---

![What's next](https://raw.githubusercontent.com/vlww/Tesseract-QNX/main/docs/media/whats-next.gif)

## What's Next For Tesseract-QNX

- Get [#4802](https://github.com/tesseract-ocr/tesseract/pull/4802) merged upstream
- Run linecheck on a Raspberry Pi 5 with a real camera and measure latency on hardware
- Move the gate onto QNX OS for Safety 8.0, with OCR in its own lower priority process through ocrfs
- Decode the 2D barcode too and cross-check it against the printed text, since the barcode is what wholesalers and pharmacies scan
- Add more languages and submit the port to qnx-ports so it shows up on the QNX open source dashboard

---
