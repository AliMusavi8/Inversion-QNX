#!/usr/bin/env bash
# Boot a disposable, isolated copy of the QNX x86-64 Quick Start image.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
vm=${QNX_VM:-"$HOME/qnx-vms/quickstart-20260902/qemu"}
cd "$root"
for path in "$vm/output/ifs.bin" "$vm/output/disk-qemu"; do
    [[ -r "$path" ]] || { echo "Missing $path. Set QNX_VM to the extracted qemu directory." >&2; exit 1; }
done
mkdir -p build
exec qemu-system-x86_64 -enable-kvm -cpu host -m 4G -smp 1 \
    -kernel "$vm/output/ifs.bin" \
    -drive "file=$vm/output/disk-qemu,format=raw,if=ide,snapshot=on" \
    -netdev user,id=n,restrict=on,tftp=build -device virtio-net-pci,netdev=n \
    -device virtio-rng-pci -vga virtio -display none -serial mon:stdio
