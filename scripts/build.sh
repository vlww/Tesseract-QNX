#!/usr/bin/env bash
# Build Tesseract OCR and the demo apps for QNX 8.0 (or for the Linux host,
# as a baseline to compare against).
#
#   source ~/qnx800/qnxsdp-env.sh
#   scripts/build.sh                     # QNX 8.0, x86_64 (QEMU)
#   scripts/build.sh --arch aarch64le    # QNX 8.0, Raspberry Pi 4/5
#   scripts/build.sh --target host       # Linux host baseline, same sources
#
# Everything lands in build/<target>-<arch>/:
#   src/      upstream sources at the tags in versions.env, patches applied
#   obj/      CMake build trees
#   stage/    installed headers + static libraries
#   bundle/   what gets copied to the target (bin/, share/tessdata, demo/)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../versions.env
source "$ROOT/versions.env"

TARGET=qnx
ARCH=x86_64
JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
CPU_FLAGS=""
STEPS="deps leptonica tesseract apps tessdata bundle"

usage() {
  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
  cat <<EOF
Options:
  --target qnx|host     build for QNX 8.0 (default) or for this Linux host
  --arch x86_64|aarch64le
  --cpu-flags "..."     extra compiler flags for the target CPU (optional)
  --jobs N              parallel jobs (default: $JOBS)
  --only "step ..."     run only some of: $STEPS
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="$2"; shift 2 ;;
    --arch) ARCH="$2"; shift 2 ;;
    --cpu-flags) CPU_FLAGS="$2"; shift 2 ;;
    --jobs) JOBS="$2"; shift 2 ;;
    --only) STEPS="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ "$TARGET" == host ]]; then
  ARCH="$(uname -m)"
fi

OUT="$ROOT/build/$TARGET-$ARCH"
SRC="$ROOT/build/src"            # sources are shared by all targets
OBJ="$OUT/obj"
STAGE="$OUT/stage"
BUNDLE="$OUT/bundle"
LOGS="$OUT/logs"
mkdir -p "$SRC" "$OBJ" "$STAGE" "$BUNDLE" "$LOGS"

log() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

CMAKE_COMMON=(
  -G Ninja
  -DCMAKE_BUILD_TYPE=Release
  -DCMAKE_INSTALL_PREFIX="$STAGE"
  -DCMAKE_PREFIX_PATH="$STAGE"
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON
  -DBUILD_SHARED_LIBS=OFF
)

if [[ "$TARGET" == qnx ]]; then
  [[ -n "${QNX_HOST:-}" && -n "${QNX_TARGET:-}" ]] \
    || die "QNX_HOST/QNX_TARGET not set: run 'source <sdp>/qnxsdp-env.sh' first"
  command -v qcc >/dev/null || die "qcc not on PATH (source qnxsdp-env.sh)"
  export QNX_ARCH="$ARCH"   # also read by the toolchain file, in every CMake sub-project
  CMAKE_COMMON+=(
    -DCMAKE_TOOLCHAIN_FILE="$ROOT/cmake/qnx-toolchain.cmake"
    -DQNX_ARCH="$ARCH"
  )
  [[ -n "$CPU_FLAGS" ]] && CMAKE_COMMON+=(-DQNX_CPU_FLAGS="$CPU_FLAGS")
  # Make the stage visible to find_* even though the toolchain re-roots searches.
  CMAKE_COMMON+=(-DCMAKE_FIND_ROOT_PATH="$STAGE")
elif [[ "$TARGET" == host ]]; then
  [[ -n "$CPU_FLAGS" ]] && CMAKE_COMMON+=(-DCMAKE_C_FLAGS="$CPU_FLAGS" -DCMAKE_CXX_FLAGS="$CPU_FLAGS")
else
  die "unknown target '$TARGET'"
fi
command -v ninja >/dev/null || die "ninja not found (apt install ninja-build)"
command -v cmake >/dev/null || die "cmake not found"

# fetch <name> <url> <tag>: clone once at the pinned tag, then apply any of our
# patches not applied yet (one that reverse-applies cleanly is already in), so
# updating this repo and re-running picks up new patches without a fresh clone.
fetch() {
  local name="$1" url="$2" tag="$3" dir="$SRC/$1" p
  if [[ ! -d "$dir/.git" ]]; then
    log "fetch $name $tag"
    git -c advice.detachedHead=false clone -q --depth 1 --branch "$tag" "$url" "$dir"
  fi
  shopt -s nullglob
  for p in "$ROOT/patches/$name"/*.patch; do
    if ! git -C "$dir" apply --check -R "$p" 2>/dev/null; then
      log "patch $name: $(basename "$p")"
      git -C "$dir" -c user.name=tesseract-qnx -c user.email=build@localhost am -q "$p"
    fi
  done
  shopt -u nullglob
}

# cmake_build <name> <srcdir> [cmake args...]
cmake_build() {
  local name="$1" src="$2"; shift 2
  local bdir="$OBJ/$name"
  log "build $name ($TARGET-$ARCH)"
  cmake -S "$src" -B "$bdir" "${CMAKE_COMMON[@]}" "$@" >"$LOGS/$name.configure.log" 2>&1 \
    || { tail -40 "$LOGS/$name.configure.log"; die "configure $name failed (log: $LOGS/$name.configure.log)"; }
  cmake --build "$bdir" --parallel "$JOBS" >"$LOGS/$name.build.log" 2>&1 \
    || { grep -m 20 -B2 -A8 -E 'error|Error' "$LOGS/$name.build.log" || tail -40 "$LOGS/$name.build.log"; die "build $name failed (log: $LOGS/$name.build.log)"; }
  cmake --install "$bdir" >"$LOGS/$name.install.log" 2>&1 || die "install $name failed"
}

step_deps() {
  fetch zlib "$ZLIB_URL" "$ZLIB_TAG"
  fetch libpng "$LIBPNG_URL" "$LIBPNG_TAG"
  cmake_build zlib "$SRC/zlib" -DZLIB_BUILD_EXAMPLES=OFF
  # zlib always installs a shared library too; keep only the static one so
  # nothing downstream links libz.so by accident.
  rm -f "$STAGE"/lib/libz.so*
  cmake_build libpng "$SRC/libpng" \
    -DPNG_SHARED=OFF -DPNG_STATIC=ON -DPNG_TESTS=OFF -DPNG_TOOLS=OFF \
    -DPNG_FRAMEWORK=OFF -DZLIB_ROOT="$STAGE" -DZLIB_USE_STATIC_LIBS=ON \
    -DZLIB_LIBRARY="$STAGE/lib/libz.a" -DZLIB_INCLUDE_DIR="$STAGE/include"
}

step_leptonica() {
  fetch leptonica "$LEPTONICA_URL" "$LEPTONICA_TAG"
  cmake_build leptonica "$SRC/leptonica" \
    -DENABLE_PNG=ON -DENABLE_ZLIB=ON \
    -DENABLE_JPEG=OFF -DENABLE_TIFF=OFF -DENABLE_GIF=OFF -DENABLE_WEBP=OFF -DENABLE_OPENJPEG=OFF \
    -DCMAKE_DISABLE_FIND_PACKAGE_PkgConfig=ON \
    -DPNG_LIBRARY="$STAGE/lib/libpng.a" -DPNG_PNG_INCLUDE_DIR="$STAGE/include" \
    -DZLIB_LIBRARY="$STAGE/lib/libz.a" -DZLIB_INCLUDE_DIR="$STAGE/include" \
    -DBUILD_PROG=OFF
}

step_tesseract() {
  fetch tesseract "$TESSERACT_URL" "$TESSERACT_TAG"
  cmake_build tesseract "$SRC/tesseract" \
    -DBUILD_TRAINING_TOOLS=OFF -DBUILD_TESTS=OFF \
    -DDISABLE_CURL=ON -DDISABLE_ARCHIVE=ON -DDISABLE_TIFF=ON \
    -DGRAPHICS_DISABLED=ON -DOPENMP_BUILD=OFF -DENABLE_NATIVE=OFF \
    -DENABLE_CCACHE=OFF -DCMAKE_DISABLE_FIND_PACKAGE_PkgConfig=ON \
    -DCMAKE_PROJECT_INCLUDE="$ROOT/cmake/tesseract-extra.cmake" \
    -DPNG_LIBRARY="$STAGE/lib/libpng.a" -DZLIB_LIBRARY="$STAGE/lib/libz.a"
}

step_apps() {
  cmake_build apps "$ROOT/apps" \
    -DPNG_LIBRARY="$STAGE/lib/libpng.a" -DPNG_PNG_INCLUDE_DIR="$STAGE/include" \
    -DZLIB_LIBRARY="$STAGE/lib/libz.a" -DZLIB_INCLUDE_DIR="$STAGE/include"
}

step_tessdata() {
  local td="$ROOT/build/tessdata"
  mkdir -p "$td"
  for lang in $TESSDATA_LANGS; do
    if [[ ! -s "$td/$lang.traineddata" ]]; then
      log "fetch tessdata_fast/$lang.traineddata"
      local tmp; tmp="$(mktemp -d)"
      git clone -q --depth 1 --filter=blob:none --sparse "$TESSDATA_URL" "$tmp/td"
      git -C "$tmp/td" sparse-checkout set --no-cone "/$lang.traineddata"
      cp "$tmp/td/$lang.traineddata" "$td/"
      rm -rf "$tmp"
    fi
  done
}

step_bundle() {
  log "bundle -> $BUNDLE"
  rm -rf "$BUNDLE"
  mkdir -p "$BUNDLE/bin" "$BUNDLE/share/tessdata" "$BUNDLE/demo" "$BUNDLE/tests"
  cp "$STAGE/bin/tesseract" "$BUNDLE/bin/"
  for app in linecheck ocrbench ocrfs; do
    [[ -x "$STAGE/bin/$app" ]] && cp "$STAGE/bin/$app" "$BUNDLE/bin/"
  done
  cp "$ROOT"/build/tessdata/*.traineddata "$BUNDLE/share/tessdata/"
  cp -r "$ROOT/demo/web" "$ROOT/demo/labels" "$BUNDLE/demo/"
  cp -r "$ROOT/tests/images" "$ROOT/tests/expected" "$BUNDLE/tests/" 2>/dev/null || true
  cp "$ROOT/tests/run-tests.sh" "$ROOT/tests/qnx-evidence.sh" "$BUNDLE/tests/"
  if [[ "$TARGET" == qnx ]]; then
    local strip="${QNX_HOST}/usr/bin/nto${ARCH%le}-strip"
    [[ "$ARCH" == x86_64 ]] && strip="${QNX_HOST}/usr/bin/ntox86_64-strip"
    [[ -x "$strip" ]] && "$strip" "$BUNDLE"/bin/* || true
  else
    strip "$BUNDLE"/bin/* 2>/dev/null || true
  fi
  tar -C "$OUT" -czf "$OUT/tesseract-qnx-$TARGET-$ARCH.tar.gz" bundle
  log "done: $OUT/tesseract-qnx-$TARGET-$ARCH.tar.gz"
  ls -la "$BUNDLE/bin"
  if command -v file >/dev/null; then file "$BUNDLE/bin/"* | sed "s|$BUNDLE/||"; fi
}

for s in $STEPS; do "step_$s"; done
