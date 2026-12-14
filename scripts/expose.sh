#!/usr/bin/env bash
# Forward a port on this host to the QNX VM so the linecheck dashboard can be
# opened from another machine (the VM sits on the private libvirt bridge).
#   scripts/expose.sh [port]          # default 8080; stop with: pkill -f "socat TCP-LISTEN:<port>"
# On a cloud VM, also allow the port for your own IP only, e.g. on Azure:
#   az vm open-port -g <rg> -n <vm> --port 8080 --priority 900   (then restrict the source in the NSG rule)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${1:-8080}"
IP="${QNX_IP:-$("$ROOT/scripts/vm.sh" ip)}"
command -v socat >/dev/null || sudo apt-get install -y socat >/dev/null
pkill -f "socat TCP-LISTEN:$PORT" 2>/dev/null || true
setsid nohup socat "TCP-LISTEN:$PORT,fork,reuseaddr" "TCP:$IP:$PORT" </dev/null >/dev/null 2>&1 &
echo "forwarding :$PORT -> $IP:$PORT"
