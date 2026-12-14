#!/bin/sh
# Runs every check on the QNX target and leaves the line-check demo running.
# Used by `scripts/vm.sh bake`, which puts the bundle on the image's /data
# partition and calls this from post_start, so the whole run lands in the
# serial console log (build/vm/console.log on the host). Also fine to run by hand:
#   cd /data/tesseract-qnx && sh tests/qnx-evidence.sh
cd "$(dirname "$0")/.." || exit 1
TD=share/tessdata
echo "### EVIDENCE BEGIN $(date)"

echo "### TESTS"
sh tests/run-tests.sh
echo "### TESTS EXIT $?"

echo "### OCRBENCH (SIMD kernels, 3 passes per label)"
unset DOTPRODUCT
bin/ocrbench --tessdata "$TD" --psm 6 --roi 0.03,0.40,0.68,0.45 --repeat 3 demo/labels/carton_0[1-4].png 2>&1 | tail -8

echo "### OCRFS"
bin/ocrfs -d "$TD" -r 0.03,0.40,0.68,0.45 &
i=0; while [ ! -e /dev/ocr ] && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
ls -l /dev/ocr /dev/ocr.json
cp demo/labels/carton_01.png /dev/ocr && cat /dev/ocr
echo "--- json"
cp demo/labels/carton_01.png /dev/ocr.json && cat /dev/ocr.json | cut -c1-300
echo
pidin -p ocrfs 2>/dev/null | head -6

echo "### NETWORK STACK THREAD PRIORITIES"
pidin -p io-sock 2>/dev/null | head -12

echo "### LINECHECK"
# LINECHECK_ARGS / LINECHECK_DOTPRODUCT: set by `vm.sh bake` for emulated CPUs
if [ -n "${LINECHECK_DOTPRODUCT:-}" ]; then DOTPRODUCT=$LINECHECK_DOTPRODUCT; export DOTPRODUCT; fi
bin/linecheck ${LINECHECK_ARGS:-} > /data/linecheck.log 2>&1 &
sleep 5
head -20 /data/linecheck.log
ifconfig 2>/dev/null | grep "inet " | grep -v 127.0.0.1
echo "### EVIDENCE END $(date)"
