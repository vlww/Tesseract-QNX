#!/usr/bin/env bash
# Find QEMU CPU models under which the QNX 8.0 image boots with a working sshd
# when KVM is not available (pure emulation). Used to pick vm.sh's default.
#   source ~/qnx800/qnxsdp-env.sh
#   scripts/probe-cpu.sh Haswell Skylake-Client EPYC ...   # results in build/vm/probe.txt
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/build/vm" || exit 1
KEY="$HOME/.ssh/id_ed25519"
: > probe.txt
for m in "$@"; do
  pkill -x qemu-system-x86 2>/dev/null; sleep 2
  mkdir -p local/snippets
  echo "-cpu $m" > local/snippets/qemu_options.custom
  mkqnximage --noprompt --build >/dev/null 2>&1
  log="console-${m//[^A-Za-z0-9-]/_}.log"
  setsid nohup mkqnximage --run </dev/null >"$log" 2>&1 &
  for _ in $(seq 1 36); do sleep 5; grep -q "Startup complete" "$log" && break; done
  sleep 8
  ip="$(mkqnximage --getip 2>/dev/null | tail -1 | tr -d '[:space:]')"
  ssh_ok=no
  if [ -n "$ip" ] && ssh -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=no \
       -o UserKnownHostsFile=/dev/null -i "$KEY" "root@$ip" true 2>/dev/null; then ssh_ok=yes; fi
  echo "$m: booted=$(grep -c 'Startup complete' "$log") memfault=$(grep -c 'Memory fault' "$log") ssh=$ssh_ok ip=$ip" | tee -a probe.txt
done
echo done >> probe.txt
