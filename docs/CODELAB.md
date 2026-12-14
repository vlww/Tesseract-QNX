# Codelab: port a CMake C/C++ library to QNX 8.0, the Tesseract OCR way

**What you'll build:** Tesseract OCR running on QNX OS 8.0 in QEMU, cross-compiled from a Linux host,
with its output checked byte for byte against a Linux build, and then used from a QNX resource manager.
**Time:** about 90 minutes, mostly compile time. **Level:** comfortable with a Linux shell and CMake;
no QNX experience needed.

You'll learn the general recipe for bringing a CMake project to QNX: a toolchain file, dependencies
in a staging prefix, configure checks that break under cross-compilation, run-time feature detection,
and proving the port is right.

---

## 0. What you need (10 min)

* An **x86_64 Linux** machine, Ubuntu 22.04 or 24.04. QNX SDP does not run on macOS or ARM hosts; a
  cloud VM works. For full-speed QEMU, make sure `/dev/kvm` exists (on Azure, pick a size with
  nested virtualization such as `D4s_v5`).
* A free **QNX Everywhere** license: request it at <https://www.qnx.com/getqnx>, then accept and deploy
  it to yourself in the myQNX License Manager.
* **QNX Software Center** → install **QNX SDP 8.0**.

```sh
git clone https://github.com/vlww/Tesseract-QNX && cd Tesseract-QNX
scripts/setup-ubuntu.sh            # cmake, ninja, QEMU/KVM, libvirt bridge
source ~/qnx800/qnxsdp-env.sh      # puts qcc, mkqnximage on PATH; sets QNX_HOST/QNX_TARGET
qcc -V                             # lists gcc_ntox86_64, gcc_ntoaarch64le, ...
```

## 1. A CMake toolchain file for QNX (5 min)

Open [`cmake/qnx-toolchain.cmake`](../cmake/qnx-toolchain.cmake). The essentials:

```cmake
set(CMAKE_SYSTEM_NAME QNX)
set(CMAKE_SYSTEM_PROCESSOR x86_64)                  # or aarch64le
set(CMAKE_C_COMPILER   $ENV{QNX_HOST}/usr/bin/qcc)
set(CMAKE_CXX_COMPILER $ENV{QNX_HOST}/usr/bin/q++)
set(CMAKE_C_COMPILER_TARGET   gcc_ntox86_64)        # CMake turns this into -Vgcc_ntox86_64
set(CMAKE_CXX_COMPILER_TARGET gcc_ntox86_64)
set(CMAKE_C_FLAGS_INIT   "-D_QNX_SOURCE")           # full QNX/POSIX API in the SDP headers
set(CMAKE_CXX_FLAGS_INIT "-D_QNX_SOURCE")
list(APPEND CMAKE_FIND_ROOT_PATH $ENV{QNX_TARGET} $ENV{QNX_TARGET}/x86_64)
```

> **Why `CMAKE_<LANG>_COMPILER_TARGET`?** `qcc` is a driver for several GCC variants. CMake knows
> that and passes `-V<target>` everywhere, including when it identifies the compiler.

Keep `CMAKE_SYSTEM_PROCESSOR` at the QNX names. Many projects (Tesseract included) match `x86_64` or
`aarch64*` to choose SIMD code.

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
3. **fix the project**: skip run-time tests when cross-compiling. This is what we did, and what we proposed upstream.

Read the fix in [`patches/tesseract/`](../patches/tesseract/). `build.sh` applies every patch in that
folder with `git am` right after cloning.

> **Tip:** reproduce a cross-only bug without your target. A toolchain file that only sets
> `CMAKE_SYSTEM_NAME` to the host's own name makes `CMAKE_CROSSCOMPILING` true with the host compiler.

## 4. Run-time feature detection (10 min)

Search the source for Linux-only APIs before you hit them at run time:

```sh
grep -rn "getauxval\|/proc/\|__linux__\|epoll\|prctl" build/src/tesseract/src
```

Tesseract uses `getauxval(AT_HWCAP)` on Linux to find ARM's dot-product instructions. QNX doesn't
have it, and its system page (`cpuinfo` flags) reports NEON and SVE but not dot-product. The code
still compiles, because those paths are under `#if defined(__linux__)`, but on ARM you'd silently get
the slower kernel. The fix is to tell the compiler the CPU:

```sh
scripts/build.sh --arch aarch64le --cpu-flags "-mcpu=cortex-a76"   # Raspberry Pi 5
```

which defines `__ARM_FEATURE_DOTPROD`, and Tesseract then selects the fast kernel at compile time.

## 5. Build everything and boot QNX (15 min)

```sh
scripts/build.sh                    # deps, leptonica, tesseract, apps, model, bundle
scripts/vm.sh create                # mkqnximage --type=qemu --arch=x86_64
scripts/vm.sh run                   # terminal 1: QNX console
scripts/deploy.sh                   # terminal 2: scp the bundle, unpack in ~/tesseract-qnx
ssh root@$(scripts/vm.sh ip)
```

On QNX:

```sh
cd tesseract-qnx
uname -a                                        # QNX ... 8.0.0 ... x86_64
bin/tesseract tests/images/doc_notice.png - --tessdata-dir share/tessdata
```

## 6. Prove the port is right (10 min)

A port that compiles isn't necessarily correct. Compare against a build you trust: the **same
sources built for Linux**.

```sh
# on the host
scripts/build.sh --target host && scripts/make-expected.sh
# on QNX
tests/run-tests.sh      # ... RESULT: 27 of 27 results identical to Linux x86_64
```

Identical bytes across 27 images cover model loading, image decoding, layout analysis and the LSTM's
SIMD math.

## 7. Make it QNX-native: OCR as a resource manager (15 min)

On QNX, a driver or service is usually a **resource manager**: a process that adopts a path and
answers `open/read/write/close` messages. Open [`apps/ocrfs/ocrfs.c`](../apps/ocrfs/ocrfs.c):

* `resmgr_attach(dpp, &rattr, "/dev/ocr", _FTYPE_ANY, 0, &connect_funcs, &io_funcs, &attr)` claims the path;
* `io_write` collects the image (`resmgr_msgget` pulls the bytes out of the client's message);
* `io_read` runs Tesseract and replies with `SETIOV(ctp->iov, text, n)`;
* an **extended OCB** (`#define IOFUNC_OCB_T struct ocr_ocb`) keeps each `open()`'s image and result apart.

```sh
bin/ocrfs -r 0.03,0.40,0.68,0.45 -v &
cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr
exec 3<>/dev/ocr.json; cat demo/labels/carton_02.png >&3; cat <&3; exec 3<&-
```

Every request is a message, and QNX runs the server thread at the **client's** priority. Try
`on -p 50 cat /dev/ocr` while a low-priority client floods `/dev/ocr`.

## 8. Real-time: keep a deadline next to heavy OCR (10 min)

```sh
bin/linecheck          # open http://<vm-ip>:8080/
```

`linecheck` runs a 1 kHz reject-gate loop (QNX timer → pulse → `MsgReceivePulse`, priority 60) next to
Tesseract (priority 10). Click **Hog all CPUs below gate**: OCR starves and cartons fail safe, while
the gate's wake-up lateness doesn't move. Then click **Priority bug**: the same load at priority 70
stalls the gate for 3 seconds. The rule is to give priorities by deadline, not by importance.

---

**You did it:** a cross-compiled C++ library on QNX, an upstream-quality fix, an equivalence test
against Linux, a resource manager and a real-time demo. The same recipe works for most CMake projects.
