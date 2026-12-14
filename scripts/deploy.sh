#!/usr/bin/env bash
# Copy the built bundle to a QNX target and unpack it in the user's home
# directory there (~/tesseract-qnx).
#
#   scripts/deploy.sh                      # target = IP from scripts/vm.sh ip
#   scripts/deploy.sh root@192.168.122.42  # any QNX 8.0 target
#   ARCH=aarch64le scripts/deploy.sh root@raspberrypi
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCH="${ARCH:-x86_64}"
TARBALL="$ROOT/build/qnx-$ARCH/tesseract-qnx-qnx-$ARCH.tar.gz"
[ -f "$TARBALL" ] || { echo "no bundle at $TARBALL: run scripts/build.sh first" >&2; exit 1; }

TARGET="${1:-}"
if [ -z "$TARGET" ]; then
  IP="$("$ROOT/scripts/vm.sh" ip | head -1 | tr -d '[:space:]')"
  [ -n "$IP" ] || { echo "could not get the VM's IP; pass user@host" >&2; exit 1; }
  TARGET="root@$IP"
fi
SSH_OPTS=(-o StrictHostKeyChecking=accept-new -o ConnectTimeout=10)
[ -f "$HOME/.ssh/id_ed25519" ] && SSH_OPTS+=(-i "$HOME/.ssh/id_ed25519")

echo "==> copying $(basename "$TARBALL") ($(du -h "$TARBALL" | cut -f1)) to $TARGET"
scp "${SSH_OPTS[@]}" "$TARBALL" "$TARGET:tesseract-qnx.tar.gz"
ssh "${SSH_OPTS[@]}" "$TARGET" 'rm -rf tesseract-qnx && mkdir tesseract-qnx && cd tesseract-qnx \
  && gzip -dc ../tesseract-qnx.tar.gz | tar -xf - && mv bundle/* . && rmdir bundle \
  && rm ../tesseract-qnx.tar.gz && echo "unpacked in $(pwd)" && ls bin'
cat <<EOF

On the target:
  ssh $TARGET
  cd tesseract-qnx
  tests/run-tests.sh              # port checks: identical output to the Linux build
  bin/linecheck                   # demo; open http://${TARGET#*@}:8080/ on your machine
  bin/ocrfs -v &                  # OCR as a resource manager: /dev/ocr
EOF
