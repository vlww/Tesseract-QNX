#!/usr/bin/env bash
# Create and run a QNX 8.0 x86_64 virtual machine with mkqnximage (QNX SDP).
#
#   source ~/qnx800/qnxsdp-env.sh
#   scripts/vm.sh create     # build the image in build/vm (once)
#   scripts/vm.sh run        # boot it, serial console in this terminal
#   scripts/vm.sh start      # boot it in the background (log: build/vm/console.log)
#   scripts/vm.sh ip         # the VM's IP address
#   scripts/vm.sh ssh [cmd]  # log in as root
#   scripts/vm.sh stop
#
# QEMU uses KVM when /dev/kvm is available and plain emulation otherwise
# (slower, but QNX runs the same). Networking uses libvirt's virbr0 bridge,
# set up by scripts/setup-ubuntu.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM="$ROOT/build/vm"
KEY="$HOME/.ssh/id_ed25519"
command -v mkqnximage >/dev/null || { echo "mkqnximage not found: source qnxsdp-env.sh first" >&2; exit 1; }
mkdir -p "$VM"
cd "$VM"

vm_ip() { mkqnximage --getip 2>/dev/null | tail -1 | tr -d '[:space:]'; }

# Without KVM, mkqnximage's QEMU runner passes "--cpu max". Under pure
# emulation that model advertises extensions QEMU's TCG mishandles, and the QNX
# guest's sshd dies at boot with "Memory fault". mkqnximage appends
# local/snippets/qemu_options.custom to the QEMU command line, and QEMU uses the
# last -cpu it is given, so pick a model TCG emulates reliably there: Nehalem
# (SSE4.2; Tesseract then uses its SSE4.1 kernel). Override with QNX_QEMU_CPU.
no_kvm_cpu() {
  [ -w /dev/kvm ] && return 1
  mkdir -p local/snippets
  echo "-cpu ${QNX_QEMU_CPU:-Nehalem}" > local/snippets/qemu_options.custom
  echo "note: no KVM, QEMU will emulate the CPU ($(cat local/snippets/qemu_options.custom)); expect it to be slower"
}

case "${1:-}" in
  create)
    [ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N '' -f "$KEY"
    mkqnximage --type=qemu --arch=x86_64 --hostname=qnx-linecheck --ram=2G \
      --ssh-ident="$KEY.pub" --sshd-pregen=yes --noprompt --clean --build
    if no_kvm_cpu; then mkqnximage --noprompt --build >/dev/null; fi
    echo "Image ready in $VM. Boot it with: scripts/vm.sh run (or start)"
    ;;
  run)   exec mkqnximage --run ;;
  start)
    setsid nohup mkqnximage --run </dev/null >"$VM/console.log" 2>&1 &
    echo "booting (console log: $VM/console.log); waiting for an IP..."
    for _ in $(seq 1 90); do
      ip="$(vm_ip)"
      if [ -n "$ip" ] && ssh -o BatchMode=yes -o ConnectTimeout=3 -o StrictHostKeyChecking=accept-new \
           -i "$KEY" "root@$ip" true 2>/dev/null; then
        echo "QNX VM is up at $ip"; exit 0
      fi
      sleep 5
    done
    echo "VM did not answer on ssh yet; see $VM/console.log" >&2; exit 1
    ;;
  ip)    vm_ip; echo ;;
  ssh)   shift; exec ssh -o StrictHostKeyChecking=accept-new -i "$KEY" "root@$(vm_ip)" "$@" ;;
  stop)  mkqnximage --stop ;;
  help|"") sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) echo "unknown command: $1" >&2; exit 2 ;;
esac
