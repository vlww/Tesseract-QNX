# Porting notes: Tesseract and Leptonica on QNX 8.0

Upstream pull request for fixes 1 and 2: [tesseract-ocr/tesseract#4802](https://github.com/tesseract-ocr/tesseract/pull/4802).

What it took to build Tesseract 5.5.5 and Leptonica 1.87.0 for QNX OS 8.0, what we changed, and why.
Everything here is reproducible with `scripts/build.sh`. The configure and build logs of each component
land in `build/qnx-<arch>/logs/`.

## 1. Tesseract could not be configured for any cross target (fixed, upstream PR #4802)

Tesseract 5.5.5 checks whether Leptonica was built with TIFF support by compiling a small program and
**running** it (`try_run()` in `cmake/CheckFunctions.cmake`, CMake ≥ 3.25). When cross-compiling, CMake
cannot run a target binary. It stops with:

```
CMake Error: try_run() invoked in cross-compiling mode, please set the following cache variables appropriately:
   LEPT_TIFF_RESULT (advanced)
-- Configuring incomplete, errors occurred!
```

This breaks every cross build: QNX, but also Yocto, Buildroot and Android NDK CMake builds. The
current upstream master is affected too. We reproduced it without QNX by building for the host
with a toolchain file that sets `CMAKE_SYSTEM_NAME`, which makes `CMAKE_CROSSCOMPILING` true.

**Fix** ([`patches/tesseract/0001-…patch`](../patches/tesseract/)): when cross-compiling without
`CMAKE_CROSSCOMPILING_EMULATOR`, skip the run-time test. TIFF support then follows `DISABLE_TIFF`
and `find_package(TIFF)`, as it already did with CMake < 3.25. The "Leptonica was built with TIFF
support" message is only printed when the test actually ran. Native builds are unchanged: we checked
that the native configure output is identical before and after the patch.

## 2. `-lpthread` does not exist on QNX (fixed, upstream PR #4802)

With configure fixed, the library compiled, but linking the `tesseract` command-line tool failed:

```
x86_64-pc-nto-qnx8.0.0-ld: cannot find -lpthread
```

QNX has no separate `libpthread`: POSIX threads are part of `libc`, as on Android. Tesseract's
`CMakeLists.txt` hard-coded `pthread` for every `UNIX` platform except Android.

**Fix** ([`patches/tesseract/0002-…patch`](../patches/tesseract/)): use `find_package(Threads)` and link
`Threads::Threads`. CMake then resolves the right flags per platform: nothing on QNX, Android and
glibc ≥ 2.34, and `-pthread` or `-lpthread` where they are needed. The installed `TesseractConfig.cmake`
gets a matching `find_dependency(Threads)` so that projects linking the static library keep working.
We checked that the Linux build and the demo apps linking against the installed package are unchanged.

## 3. Image I/O without temporary files

Leptonica reads images from memory (`pixReadMem`). For most formats it wraps the buffer in a `FILE *`
with `fmemopen()`. If configure does not find `fmemopen` (see `HAVE_FMEMOPEN` in
`logs/leptonica.configure.log`), Leptonica falls back to writing a **temporary file** for every image.
That is bad on an embedded target: flash wear, latency and a dependency on a writable `/tmp`.

PNG is the exception. Leptonica decodes PNG straight from memory through libpng read callbacks
(`memio_png_read_data` in `pngio.c`). So the port builds Leptonica with **PNG + zlib only**, and every
app feeds Tesseract PNG from memory. Nothing touches the filesystem per frame, whatever the C library
provides.

## 4. No libtiff, so no debug fonts

Every `TessBaseAPI` constructs a `DebugPixa`, which builds Leptonica bitmap fonts to annotate debug
images. Leptonica stores those fonts **TIFF-encoded**, so without libtiff every start printed:

```
Error in pixReadMemTiff: function not present
Error in bmfCreate: font pixa not made
```

Tesseract has a switch for this, `TESSERACT_DISABLE_DEBUG_FONTS`, but no CMake option for it. We inject
it with `CMAKE_PROJECT_INCLUDE` ([`cmake/tesseract-extra.cmake`](../cmake/tesseract-extra.cmake)) rather
than overriding `CMAKE_CXX_FLAGS`, which would discard the toolchain's flags.

## 5. SIMD dispatch on QNX

Tesseract picks its dot-product kernel (the LSTM's hot loop) at run time:

* **x86_64:** detected with `cpuid`, so it works unchanged on QNX. In QEMU, pass the host CPU through
  (`-cpu host` with KVM) so the guest sees AVX2/FMA.
* **aarch64:** NEON is always present. The faster **dot-product** (`asimddp`) and **int8 matrix**
  (`i8mm`) kernels are detected with `getauxval(AT_HWCAP)` on Linux and `elf_aux_info()` on FreeBSD.
  QNX has neither. QNX's system page does describe CPU features, but its `cpuinfo` flags for AArch64
  cover NEON (`AARCH64_CPU_FLAG_SIMD`) and SVE, not dot-product or i8mm. So there is no reliable way to
  detect them at run time on QNX. Tesseract also selects them at **compile time** when
  `__ARM_FEATURE_DOTPROD` / `__ARM_FEATURE_MATMUL_INT8` are defined, but the SDP's `gcc_ntoaarch64le`
  variant passes `-march=armv8-a` itself, which overrides `-mcpu=...` ("switch '-mcpu=cortex-a76'
  conflicts with '-march=armv8-a'"). The aarch64le build is therefore generic ARMv8 with NEON, correct
  on every 64-bit Arm CPU QNX supports.
* **GCC 12 and the SDOT kernel** (patch 0003). Tesseract 5.5.5 builds its SDOT kernel in a function
  marked `target("+dotprod")`. GCC 10 to 12 refuse to inline the `arm_neon.h` intrinsics into it when
  the code is built for armv8-a ("inlining failed in call to 'always_inline' 'vdotq_s32': target
  specific option mismatch"), so the QNX aarch64le build failed. Upstream fixed this a week ago in
  #4741 (not in a release yet); patch 0003 backports just that guard.

## 6. Toolchain

[`cmake/qnx-toolchain.cmake`](../cmake/qnx-toolchain.cmake) follows the conventions of the official
QNX ports (`qnx-ports/build-files`):

* `qcc`/`q++` with the GCC variant chosen through `CMAKE_<LANG>_COMPILER_TARGET`
  (`gcc_ntox86_64`, `gcc_ntoaarch64le`), which CMake passes as `-V…`, including during compiler detection;
* `-D_QNX_SOURCE`, which exposes the full QNX/POSIX API in the SDP headers;
* the per-architecture tools `nto<arch>-ar/-ranlib/-strip`;
* `CMAKE_SYSTEM_PROCESSOR` set to the QNX names (`x86_64`, `aarch64le`). Tesseract's CMake matches
  `aarch64.*` and `x86_64` to pick its SIMD sources, so both work as-is;
* finding packages in the SDP target tree (`$QNX_TARGET`, `$QNX_TARGET/<arch>`) and in our staging prefix.

## 7. Self-contained static binaries

Everything is linked statically (`BUILD_SHARED_LIBS=OFF`, PIC objects), and libpng and zlib are built
from source into the staging prefix. The port therefore does not depend on which optional packages are
installed in your SDP, and the bundle runs on a stock QNX image with no `LD_LIBRARY_PATH`. zlib always
installs a shared library as well, so the build deletes it to keep anything from linking it by accident.

## 8. Threads and scheduling

* OpenMP stays off (`OPENMP_BUILD=OFF`, also Tesseract's default). An OpenMP pool would create threads
  that the application does not place in its priority design. The apps parallelize by running one
  `TessBaseAPI` per thread instead, each at a priority the application chooses.
* Sockets on QNX 8.0 come from `libsocket` (io-sock stack), linked only on QNX.

## 9. QNX-native pieces of the apps

* **Periodic timer → pulse.** The gate loop in `linecheck` is woken by a POSIX timer whose event is a
  QNX pulse (`SIGEV_PULSE_INIT`), received with `MsgReceivePulse()` on a private channel. The pulse
  carries a priority, so the thread runs at the gate's priority the moment the timer fires
  ([`apps/common/rt.cpp`](../apps/common/rt.cpp)).
* **Resource manager.** `ocrfs` uses the resmgr/iofunc framework with an extended OCB (one image and
  result per `open()`) and an extended attribute (one per path: text or JSON)
  ([`apps/ocrfs/ocrfs.c`](../apps/ocrfs/ocrfs.c)). Clients need no library and no IPC code; a pipe from
  the shell works.
* **Priorities.** gate 60 (`SCHED_FIFO`) > camera 50 > web 40 > CPU load 15 > OCR 10 (`SCHED_RR`). QNX
  always runs the highest-priority ready thread, so OCR, however heavy, never delays the gate.
* **The network stack is a process with priorities too.** Our first load level ran at 30. On QNX
  that froze the dashboard: io-sock, the network stack, is an ordinary user-space process whose
  threads ran below 30, so busy-looping threads at 30 on every CPU starved it, while the gate at 60
  kept running untouched. On Linux the same test is harmless, because the network stack runs in the
  kernel. The load now runs at 15 (`--prio-load`), below io-sock; `tests/qnx-evidence.sh` logs
  io-sock's thread priorities. The same applies to any QNX design: anything a high-priority thread
  depends on (here, delivery of the dashboard's packets) must not sit below the load you expect.

## 10. Verification

`tests/run-tests.sh` runs on the target and compares, **byte for byte**, the text QNX recognizes
against the Linux x86_64 build of the same sources (`tests/expected/`, made by
`scripts/make-expected.sh`), on 3 documents and 24 carton labels. Both sides run with `DOTPRODUCT=generic`, Tesseract's portable dot-product
kernel, because the SIMD kernels round differently and the target may not have the host's CPU features (an
emulated QEMU CPU has no AVX2). Identical text then means the port did not change behavior: same image
decoding, same layout analysis, same model loading and the same LSTM arithmetic. The SIMD kernels are still what
`linecheck` and `ocrbench` use by default; their speed is reported separately.

## 11. Running QNX 8.0 under QEMU without KVM

Cloud VMs without nested virtualization (for example Azure for Students sizes) have no `/dev/kvm`, so
QEMU emulates the CPU (TCG). What we hit, and how [`scripts/vm.sh`](../scripts/vm.sh) handles it:

* **CPU model.** Without KVM, mkqnximage's QEMU runner selects `--cpu max`. `vm.sh` pins a fixed model by
  writing `-cpu Haswell` to `local/snippets/qemu_options.custom`, mkqnximage's supported hook for extra
  QEMU options (QEMU uses the last `-cpu` it is given), so the SDP itself is not modified. Older models
  such as Nehalem hang the QNX 8.0 kernel right after "Booting from ROM". `QNX_QEMU_CPU` overrides it.
* **`sshd` faulted at boot (`Memory fault`)** on that cloud VM with every CPU model we tried (max,
  Haswell, Skylake-Client, EPYC, Icelake-Server), so we stopped depending on ssh: `vm.sh bake` writes the
  bundle into the image's `/data` partition (`local/snippets/data_files.custom`, one buildfile line per
  file, with permissions) and runs [`tests/qnx-evidence.sh`](../tests/qnx-evidence.sh) from
  `local/snippets/post_start.custom`. Everything the tests print goes to the serial console, which
  mkqnximage logs on the host. Networking is unaffected, so the dashboard is still served over the bridge.
  Where the image's sshd works, `vm.sh ssh` and `deploy.sh` copy and run the bundle over ssh instead
  (we could not test that path: our only host was this VM).
* `mkqnximage --getip` needs the host's `arp` command (`net-tools` on Ubuntu).

Emulated timing is not QNX timing: latency numbers measured this way show the *shape* of the behavior
(what stays flat, what degrades), not what QNX achieves on real hardware or under KVM.
