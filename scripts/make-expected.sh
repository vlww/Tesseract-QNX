#!/usr/bin/env bash
# Produce tests/expected/*.txt with the Linux host build of the same sources,
# using exactly the commands tests/run-tests.sh runs on the QNX target.
#   scripts/build.sh --target host && scripts/make-expected.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/build/host-$(uname -m)/stage/bin"
TD="$ROOT/build/tessdata"
EXP="$ROOT/tests/expected"
mkdir -p "$EXP"
export DOTPRODUCT=generic   # same portable kernel as tests/run-tests.sh
rm -f "$EXP"/*.txt
"$BIN/ocrbench" --tessdata "$TD" --psm 3 --out "$EXP" "$ROOT"/tests/images/*.png
"$BIN/ocrbench" --tessdata "$TD" --psm 6 --roi 0.03,0.40,0.68,0.45 --out "$EXP" "$ROOT"/demo/labels/*.png
echo "wrote $(ls "$EXP" | wc -l) expected results to $EXP"
