# Codelab: port a CMake C/C++ library to QNX 8.0, the Tesseract OCR way

![Port a CMake library to QNX 8.0](media/codelab/hero.gif)

**Read it step by step at [vlww.github.io/Tesseract-QNX/codelab](https://vlww.github.io/Tesseract-QNX/codelab/)**

**What you'll build:** Tesseract OCR running on QNX OS 8.0 in QEMU, cross-compiled from a Linux host,
with its output checked byte for byte against a Linux build, and then used from a QNX resource manager.
**Time:** about 100 minutes, mostly compile time. **Level:** comfortable with a Linux shell and CMake;
no QNX experience needed.

You'll learn the general recipe for bringing a CMake project to QNX: a toolchain file, dependencies
in a staging prefix, configure checks that break under cross-compilation, run-time feature detection,
and proving the port is right.

![What you'll build: build on a Linux host, bake the bundle into a QNX 8.0 image in QEMU, compare against the Linux build, and watch the dashboard in your browser](media/codelab/overview.png)

---

![Step 0: What you need](media/codelab/step-0.gif)

## 0. What you need (10 min)

* An **x86_64 Linux** machine, Ubuntu 22.04 or 24.04. QNX SDP does not run on macOS or ARM hosts; a
  cloud VM works. For full-speed QEMU, make sure `/dev/kvm` exists (on Azure, pick a size with
  nested virtualization such as `D4s_v5`). Without KVM everything still works, only slower: this
  project was built and tested on an Azure VM with no KVM, using the steps in section 5.
* A free **QNX Everywhere** license: request it at <https://www.qnx.com/getqnx>, then accept and deploy
  it to yourself in the myQNX License Manager.
* **QNX Software Center** → install **QNX SDP 8.0**.

```sh
git clone https://github.com/vlww/Tesseract-QNX && cd Tesseract-QNX
scripts/setup-ubuntu.sh            # cmake, ninja, QEMU/KVM, libvirt bridge
source ~/qnx800/qnxsdp-env.sh      # puts qcc, mkqnximage on PATH; sets QNX_HOST/QNX_TARGET
qcc -V                             # lists gcc_ntox86_64, gcc_ntoaarch64le, ...
```

![Step 1: A toolchain file](media/codelab/step-1.gif)

## 1. A CMake toolchain file for QNX (5 min)

Open [`cmake/qnx-toolchain.cmake`](../cmake/qnx-toolchain.cmake). The essentials:

```cmake
set(CMAKE_SYSTEM_NAME QNX)
set(CMAKE_SYSTEM_PROCESSOR x86_64)                  # or aarch64le
set(CMAKE_C_COMPILER   $ENV{QNX_HOST}/usr/bin/qcc)
set(CMAKE_CXX_COMPILER $ENV{QNX_HOST}/usr/bin/q++)
set(CMAKE_C_COMPILER_TARGET   gcc_ntox86_64)        # CMake turns this into -Vgcc_ntox86_64
set(CMAKE_CXX_COMPILER_TARGET gcc_ntox86_64)
set(CMAKE_C_FLAGS_INIT   "-Vgcc_ntox86_64 -D_QNX_SOURCE")   # -D: full QNX/POSIX API
set(CMAKE_CXX_FLAGS_INIT "-Vgcc_ntox86_64 -D_QNX_SOURCE")
list(APPEND CMAKE_FIND_ROOT_PATH $ENV{QNX_TARGET} $ENV{QNX_TARGET}/x86_64)
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES QNX_ARCH)
```

> **Why `CMAKE_<LANG>_COMPILER_TARGET`?** `qcc` is a driver for several GCC variants. CMake knows
> that and passes `-V<target>` when it compiles, including when it identifies the compiler.
>
> **Why `-V` in the flags too, and `CMAKE_TRY_COMPILE_PLATFORM_VARIABLES`?** Two traps we fell into
> when we first built for aarch64le: libpng runs the compiler itself with only the flags (to generate
> `pnglibconf.h`), and CMake's compiler checks re-read the toolchain file in a fresh project that
> doesn't see `-DQNX_ARCH`. Either way qcc fell back to its default variant, **x86_64**, and the
> aarch64 build failed with x86 errors. A build for the default architecture never shows this.

Keep `CMAKE_SYSTEM_PROCESSOR` at the QNX names. Many projects (Tesseract included) match `x86_64` or
`aarch64*` to choose SIMD code.

![Step 2: Dependencies](media/codelab/step-2.gif)

## 2. Dependencies into a staging prefix (10 min)

Tesseract needs Leptonica, and Leptonica needs an image codec. Rather than depending on optional SDP
packages, build them from release tags into one prefix, statically:

```sh
scripts/build.sh --only deps        # zlib + libpng  -> build/qnx-x86_64/stage
scripts/build.sh --only leptonica   # PNG only: -DENABLE_PNG=ON, JPEG/TIFF/GIF/WebP/OpenJPEG OFF
```

`build.sh` passes `-DCMAKE_PREFIX_PATH=<stage>` and adds the stage to `CMAKE_FIND_ROOT_PATH`, so
each project finds the previous one's CMake config.

> **Checkpoint:** `file build/qnx-x86_64/stage/lib/libleptonica.a` lists x86-64 objects, and
> `logs/leptonica.configure.log` shows the checks CMake ran *for QNX*. Look for `HAVE_FMEMOPEN`.

![Step 3: When configure breaks](media/codelab/step-3.gif)

## 3. When configure breaks: `try_run()` (15 min)

```sh
scripts/build.sh --only tesseract
```

Without our patch, this fails:

```
CMake Error: try_run() invoked in cross-compiling mode, please set the following cache variables appropriately:
   LEPT_TIFF_RESULT (advanced)
```

`try_run()` compiles a test program **and runs it**. A QNX binary can't run on your Linux host. You
have three options:

1. pre-set the result (`-DLEPT_TIFF_RESULT=1`): quick, but every user must know about it;
2. give CMake an emulator (`CMAKE_CROSSCOMPILING_EMULATOR`); there's none for QNX binaries on Linux;
3. **fix the project**: skip run-time tests when cross-compiling. This is what we did, and it's open upstream as [tesseract-ocr/tesseract#4802](https://github.com/tesseract-ocr/tesseract/pull/4802).

Read the fix in [`patches/tesseract/`](../patches/tesseract/). `build.sh` applies every patch in that
folder with `git am` right after cloning.

> **Tip:** reproduce a cross-only bug without your target. A toolchain file that only sets
> `CMAKE_SYSTEM_NAME` to the host's own name makes `CMAKE_CROSSCOMPILING` true with the host compiler.

![Step 4: Feature detection](media/codelab/step-4.gif)

## 4. Run-time feature detection (10 min)

Search the source for Linux-only APIs before you hit them at run time:

```sh
grep -rn "getauxval\|/proc/\|__linux__\|epoll\|prctl" build/src/tesseract/src
```

Tesseract uses `getauxval(AT_HWCAP)` on Linux to find ARM's dot-product instructions. QNX doesn't
have it, and its system page (`cpuinfo` flags) reports NEON and SVE but not dot-product. The code
still compiles, because those paths are under `#if defined(__linux__)`, so on ARM the run-time choice
falls back to the plain NEON kernel, which is correct on every 64-bit Arm CPU.

You'd normally fix that by telling the compiler the CPU (`-mcpu=cortex-a76`), but the SDP's
`gcc_ntoaarch64le` variant passes `-march=armv8-a` itself, and that wins. The aarch64 build also hit
a GCC 10–12 bug: it won't inline `vdotq_s32` into a function marked `target("+dotprod")`. Upstream
had fixed that a week earlier, after the 5.5.5 release, so patch 0003 backports their fix:

```sh
scripts/build.sh --arch aarch64le        # Raspberry Pi 4/5
```

![Step 5: Build and boot QNX](media/codelab/step-5.gif)

## 5. Build everything and boot QNX (15 min)

```sh
scripts/build.sh                    # deps, leptonica, tesseract, apps, model, bundle
scripts/vm.sh create                # mkqnximage --type=qemu --arch=x86_64
scripts/vm.sh bake                  # put the bundle in the image's /data partition
scripts/vm.sh start                 # boot; tests/qnx-evidence.sh runs at boot (build/vm/console.log)
scripts/vm.sh console               # a root shell on the QNX serial console (detach: Ctrl-b d)
```

`bake` needs no network: it adds the bundle to the image with mkqnximage's `data_files.custom`
snippet (one buildfile line per file) and starts the checks from `post_start.custom`. If the image's
`sshd` works on your host, `scripts/deploy.sh` copies the bundle over ssh instead.

On QNX:

```sh
cd /data/tesseract-qnx
uname -a                                        # QNX ... 8.0.0 ... x86_64
bin/tesseract tests/images/doc_notice.png - --tessdata-dir share/tessdata
```

![Step 6: Prove the port](media/codelab/step-6.gif)

## 6. Prove the port is right (10 min)

A port that compiles isn't necessarily correct. Compare against a build you trust: the **same
sources built for Linux**.

```sh
# on the host
scripts/build.sh --target host && scripts/make-expected.sh
# on QNX
sh tests/run-tests.sh   # ... RESULT: 27 of 27 results identical to Linux x86_64
```

Identical bytes across 27 images cover model loading, image decoding, layout analysis and the LSTM's
SIMD math.

![Step 7: A resource manager](media/codelab/step-7.gif)

## 7. Make it QNX-native: OCR as a resource manager (15 min)

On QNX, a driver or service is usually a **resource manager**: a process that adopts a path and
answers `open/read/write/close` messages. Open [`apps/ocrfs/ocrfs.c`](../apps/ocrfs/ocrfs.c):

* `resmgr_attach(dpp, &rattr, "/dev/ocr", _FTYPE_ANY, 0, &connect_funcs, &io_funcs, &attr)` claims the path;
* `io_write` collects the image (`resmgr_msgget` pulls the bytes out of the client's message);
* `io_read` runs Tesseract and replies with `SETIOV(ctp->iov, text, n)`;
* an **extended OCB** (`#define IOFUNC_OCB_T struct ocr_ocb`) keeps each `open()`'s image and result apart.

```sh
bin/ocrfs -d share/tessdata -r 0.03,0.40,0.68,0.45 -v &
cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr
exec 3<>/dev/ocr.json; cat demo/labels/carton_02.png >&3; cat <&3; exec 3<&-
```

Every request is a message: QNX runs the server thread at the **client's** priority and hands the
server waiting messages highest priority first. Check it with `pidin -p ocrfs` while a client started
with `on -p 30 ...` is being served: the thread's priority follows the client's.

![Step 8: Real-time](media/codelab/step-8.gif)

## 8. Real-time: keep a deadline next to heavy OCR (10 min)

```sh
bin/linecheck          # open http://<vm-ip>:8080/ (the baked image already started it at boot)
```

![The linecheck dashboard](media/dashboard.gif)

_Recorded from the Linux build of the same code. On QNX the page is the same, served by the target._

`linecheck` runs a 1 kHz reject-gate loop (QNX timer → pulse → `MsgReceivePulse`, priority 60) next to
Tesseract (priority 10). Click **Load below gate**: a busy thread at priority 15 on every CPU.
OCR starves and cartons fail safe, while the gate never misses an actuation. Then click **Load above
gate**: the same load at priority 70 stalls the gate for 3 seconds. The rule is to give priorities by
deadline, not by importance.

> **The trap we fell into:** our load first ran at 30, and the dashboard froze. io-sock, QNX's
> network stack, is an ordinary process at priority 21 (`pidin -p io-sock`), so the load starved it.
> On QNX, check the priority of every service your real-time path depends on, not just your own threads.

---

**You did it:** a cross-compiled C++ library on QNX, an upstream-quality fix, an equivalence test
against Linux, a resource manager and a real-time demo. The same recipe works for most CMake projects.
