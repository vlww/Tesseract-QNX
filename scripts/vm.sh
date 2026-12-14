#!/usr/bin/env bash
# Create and run a QNX 8.0 x86_64 virtual machine with mkqnximage (QNX SDP).
#
#   source ~/qnx800/qnxsdp-env.sh
#   scripts/vm.sh create     # build the image in build/vm (once)
#   scripts/vm.sh run        # boot it, serial console in this terminal
#   scripts/vm.sh bake       # put the QNX bundle on the image's /data partition;
#                            # at boot it runs tests/qnx-evidence.sh and starts linecheck
#   scripts/vm.sh start      # boot it in the background (log: build/vm/console.log)
#   scripts/vm.sh console    # attach to its serial console, a root shell (detach: Ctrl-b d)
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

# Without KVM, mkqnximage's QEMU runner passes "--cpu max", which under pure
# emulation (TCG) exposes every extension QEMU can emulate. Pin a plain model so
# runs are reproducible: mkqnximage appends local/snippets/qemu_options.custom to
# the QEMU command line and QEMU uses the last -cpu it is given. Haswell (AVX2,
# FMA) boots QNX 8.0 under TCG; older models such as Nehalem hang the kernel
# at "Booting from ROM". Override with QNX_QEMU_CPU.
# Note: on the cloud VM we used (no nested KVM) the image's sshd faults at boot
# whatever the CPU model, which is why `bake` exists: it needs no ssh at all.
no_kvm_cpu() {
  [ -w /dev/kvm ] && return 1
  mkdir -p local/snippets
  echo "-cpu ${QNX_QEMU_CPU:-Haswell}" > local/snippets/qemu_options.custom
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
  bake)
    # Bundle from scripts/build.sh --target qnx; file list in mkqnx6fs buildfile syntax.
    B="${BUNDLE:-$ROOT/build/qnx-x86_64/bundle}"
    [ -x "$B/bin/linecheck" ] || { echo "no QNX bundle in $B: run scripts/build.sh --target qnx" >&2; exit 1; }
    mkdir -p local/snippets
    (cd "$B" && find . -type f | sed 's#^\./##' | sort) | while read -r f; do
      case "$f" in bin/*|*.sh) p=755 ;; *) p=644 ;; esac
      echo "[uid=0 gid=0 perms=$p] tesseract-qnx/$f=$B/$f"
    done > local/snippets/data_files.custom
    # Under emulation OCR takes ~0.7 s a label (vs ~20 ms native), so space the
    # cartons out, use both CPUs for OCR, and use the generic dot product kernel
    # (emulated AVX2 is about 2x slower than plain scalar code under TCG).
    env=""
    if [ ! -w /dev/kvm ]; then
      env='LINECHECK_ARGS="--period-ms 1500 --transit-ms 3500 --workers 2" LINECHECK_DOTPRODUCT=generic '
    fi
    echo "${env}sh /data/tesseract-qnx/tests/qnx-evidence.sh &" > local/snippets/post_start.custom
    size=$(( $(du -sm "$B" | cut -f1) * 3 + 100 ))
    mkqnximage --noprompt --data-size="$size" --build >/dev/null
    echo "baked $(wc -l < local/snippets/data_files.custom) files into /data/tesseract-qnx (data partition ${size} MB)"
    ;;
  run)   exec mkqnximage --run ;;
  start)
    : > "$VM/console.log"
    if command -v tmux >/dev/null; then   # keeps the serial console usable: vm.sh console
      tmux kill-session -t qnx 2>/dev/null || true
      tmux new-session -d -s qnx -x 200 -y 50 "mkqnximage --run"
      tmux pipe-pane -t qnx "cat >> '$VM/console.log'"
    else
      setsid nohup mkqnximage --run </dev/null >"$VM/console.log" 2>&1 &
    fi
    echo "booting (console log: $VM/console.log)..."
    for _ in $(seq 1 120); do
      grep -q "Startup complete" "$VM/console.log" 2>/dev/null && break
      sleep 5
    done
    grep -q "Startup complete" "$VM/console.log" || { echo "no 'Startup complete' yet; see $VM/console.log" >&2; exit 1; }
    sleep 5
    echo "QNX is up at $(vm_ip)"
    ;;
  console) exec tmux attach -t qnx ;;
  ip)    vm_ip; echo ;;
  ssh)   shift; exec ssh -o StrictHostKeyChecking=accept-new -i "$KEY" "root@$(vm_ip)" "$@" ;;
  stop)  mkqnximage --stop; tmux kill-session -t qnx 2>/dev/null || true ;;
  help|"") sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) echo "unknown command: $1" >&2; exit 2 ;;
esac
