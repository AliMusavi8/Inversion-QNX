# Reproduce the QNX guest

The tested host was Ubuntu 24.04 x86-64 with KVM, QEMU 8.2.2, QNX Software Center 2.0.4 and QNX SDP 8.0 (GCC 12.2.0). The guest was the September 2026 non-commercial QEMU Quick Start image, build 20260902.

## From a fresh host

1. Install QEMU and host tools with `sudo apt install qemu-system-x86 qemu-utils build-essential python3-venv`. Check that `/dev/kvm` is accessible to your account. Use an x86-64 host with virtualization enabled.
2. Obtain a [QNX Everywhere license](https://www.qnx.com/getqnx) and install QNX Software Center. Add a QNX SDP 8.0 installation, then select the Quick Start Target Image for QEMU from the available Reference Images. The package ID is `com.qnx.qnx800.quickstart.qemu`.
3. Extract the image using the included instructions in `$HOME/qnx800/images/qemu/README.md`. Point `QNX_VM` at the resulting `qemu` directory. If using that layout, run the following in the project root.

```sh
source "$HOME/qnx800/qnxsdp-env.sh"
export QNX_VM="$HOME/qnx800/images/qemu/qemu"
test -r "$QNX_VM/output/disk-qemu" && test -r "$QNX_VM/output/ifs.bin"
qcc -V
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make test qnx demo
```

If you already have a Python environment with pexpect 4.9, activate it instead of creating another environment. The automated login expects the factory `qnxuser` account, the stock shell prompt and passwordless guest sudo. For a customized image use the [manual workflow](../codelab/README.md). The SDK and disk image stay on your own machine.

## Disk space

The raw guest disk has a logical size of 50,826,834,432 bytes. With limited disk space use sparse extraction **instead of** the vendor unpack script. These GNU tar and dd commands extract only the two files needed by the launcher, into a fresh directory. Use the matching archive version and check that all three parts are present.

```bash
set -o pipefail
export QNX_VM="$HOME/qnx-vms/quickstart-20260902/qemu"
mkdir -p "$(dirname "$QNX_VM")"
mkdir "$QNX_VM" && mkdir "$QNX_VM/output" || exit 1
(
  cd "$QNX_VM" || exit 1
  cat "$HOME"/qnx800/images/qemu/qnx_sdp8.0_qemu_quickstart_20260902.tar.gz.{0,1,2} |
    tar -xzf - --to-command='dd bs=128K iflag=fullblock conv=sparse status=none of="output/$(basename "$TAR_FILENAME")"' qemu/output/ifs.bin qemu/output/disk-qemu
)
du -h "$QNX_VM/output/disk-qemu"
stat -c %s "$QNX_VM/output/disk-qemu"
```

The disk occupied about 4.9 GiB here. The launcher defaults to this sparse layout. On a different system set `QNX_VM` explicitly. Always use a fresh destination and check extraction completed before booting.

## Troubleshooting

- **KVM unavailable** — verify hardware virtualization and group permissions. The launcher explicitly requests KVM.
- **Missing Screen or sensor framework** — the headless guest emits graphics startup warnings on the serial console. The CLI uses neither service. The automated driver waits for the boot banner before running the workload.
- **Login timeout** — check the serial prompt with `scripts/qemu-run.sh`. For the tested image wait until the line about exiting QEMU appears. Press Ctrl+A then X to quit.
- **Guest network** — QEMU exposes only the project build directory via its internal TFTP service at 10.0.2.2. User networking is restricted, with no host port forwards. Keep the directory free of secrets. Every boot uses an ephemeral disk snapshot.
- **Unexpected zeros or values** — inspect the raw reports and CSV before interpreting the result. Never substitute numbers from a different run for a failed capture.
