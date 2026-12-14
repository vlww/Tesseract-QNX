#!/usr/bin/env bash
# One-time setup of an Ubuntu 22.04/24.04 x86_64 host for this project:
# build tools, QEMU/KVM and libvirt (mkqnximage runs QEMU on the virbr0 bridge).
# QNX SDP itself is installed separately with the QNX Software Center.
set -euo pipefail

sudo apt-get update
sudo apt-get install -y build-essential cmake ninja-build git pkg-config file \
  python3 python3-pil curl unzip openssh-client net-tools socat tmux \
  qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients bridge-utils

# libvirt's default network provides the virbr0 bridge the QNX VM attaches to.
sudo systemctl enable --now libvirtd || true
sudo virsh net-autostart default || true
sudo virsh net-start default 2>/dev/null || true

# Let QEMU use KVM and the bridge without running everything as root.
sudo usermod -aG kvm,libvirt "$USER" || true
if [ -f /etc/qemu/bridge.conf ] || sudo test -d /etc/qemu; then
  echo "allow virbr0" | sudo tee /etc/qemu/bridge.conf >/dev/null
else
  sudo mkdir -p /etc/qemu && echo "allow virbr0" | sudo tee /etc/qemu/bridge.conf >/dev/null
fi
QBH=$(ls /usr/lib/qemu/qemu-bridge-helper 2>/dev/null || true)
[ -n "$QBH" ] && sudo chmod u+s "$QBH"

echo
if [ -e /dev/kvm ]; then
  echo "KVM: available (/dev/kvm). The QNX VM will run at native speed."
else
  echo "KVM: NOT available. QEMU will emulate the CPU (much slower)."
  echo "     On Azure, use a VM size with nested virtualization (e.g. D4s_v5)."
fi
echo "Log out and back in (or run 'newgrp kvm') so the group changes apply."
