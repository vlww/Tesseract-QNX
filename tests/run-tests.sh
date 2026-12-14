#!/bin/sh
# Port checks, run ON THE QNX TARGET from the unpacked bundle:
#   cd ~/tesseract-qnx && tests/run-tests.sh
#
# 1. records the system it runs on (uname, CPU count),
# 2. runs the stock tesseract command-line tool,
# 3. OCRs the test documents and the 24 carton labels with ocrbench,
# 4. compares every result, byte for byte, with tests/expected/: the output of
#    the same sources built for Linux x86_64 (scripts/build.sh --target host).
# Written for the QNX shell (POSIX sh); uses only uname, cmp, tr and cat.

cd "$(dirname "$0")/.." || exit 1
# Use Tesseract's portable dot-product kernel for the comparison: the SIMD
# kernels (SSE, AVX2, FMA, NEON) round differently, and the QNX target may not
# have the host's CPU features (for example under QEMU emulation).
DOTPRODUCT=generic
export DOTPRODUCT
OUT=tests/out
TD=share/tessdata
mkdir -p "$OUT"
rm -f "$OUT"/*.txt

echo "== system"
uname -a
echo

echo "== tesseract --version"
bin/tesseract --version 2>&1 | head -2
echo

echo "== tesseract CLI on a document"
bin/tesseract tests/images/doc_notice.png - --tessdata-dir "$TD" -l eng 2>/dev/null | head -4
echo

echo "== documents (automatic page segmentation)"
bin/ocrbench --tessdata "$TD" --psm 3 --out "$OUT" tests/images/*.png || exit 1
echo

echo "== carton labels (OCR region, as linecheck reads them)"
bin/ocrbench --tessdata "$TD" --psm 6 --roi 0.03,0.40,0.68,0.45 --out "$OUT" demo/labels/*.png || exit 1
echo

# byte-for-byte comparison; falls back to cksum on images without cmp
same() {
  [ -f "$2" ] || return 1
  if command -v cmp >/dev/null 2>&1; then
    cmp -s "$1" "$2"
  else
    [ "$(cksum < "$1")" = "$(cksum < "$2")" ]
  fi
}

echo "== same text as the Linux build?"
pass=0
fail=0
for e in tests/expected/*.txt; do
  n=$(basename "$e")
  if same "$e" "$OUT/$n"; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    echo "DIFFERS: $n"
    echo "  linux: $(tr '\n' '|' < "$e")"
    echo "  qnx:   $(tr '\n' '|' < "$OUT/$n" 2>/dev/null)"
  fi
done
echo "RESULT: $pass of $((pass + fail)) results identical to Linux x86_64"
[ "$fail" -eq 0 ]
