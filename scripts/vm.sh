#!/usr/bin/env bash
# Create and run a QNX 8.0 x86_64 virtual machine with mkqnximage (QNX SDP).
#
#   source ~/qnx800/qnxsdp-env.sh
#   scripts/vm.sh create     # build the image in build/vm (once)
#   scripts/vm.sh run        # boot it (serial console in this terminal)
#   scripts/vm.sh ip         # from another terminal: the VM's IP address
#   scripts/vm.sh stop
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM="$ROOT/build/vm"
command -v mkqnximage >/dev/null || { echo "mkqnximage not found: source qnxsdp-env.sh first" >&2; exit 1; }
mkdir -p "$VM"
cd "$VM"

case "${1:-}" in
  create)
    mkqnximage --type=qemu --arch=x86_64 --hostname=qnx-linecheck \
      --clean --build
    echo "Image ready in $VM. Boot it with: scripts/vm.sh run"
    ;;
  run)   exec mkqnximage --run ;;
  ip)    mkqnximage --getip ;;
  stop)  mkqnximage --stop ;;
  help|"") sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; echo "See also: mkqnximage --help" ;;
  *) echo "unknown command: $1" >&2; exit 2 ;;
esac
