# Demonstrating Inversion

The short film follows one blocked brake request through the real QNX console and a recorded replay. The two captures are separate runs. Compare the order of events and read the timing for each run from its own output.

| Time | What to show |
|---|---|
| 0–10 s | A simulated brake request passes its 5 ms deadline while a medium-priority task runs. |
| 10–30 s | Run `uname -a`, the baseline, `cat /dev/inversion` and the inheritance mode in the QNX guest. Identify the owner and the interfering task. |
| 30–47 s | Open the recorded workbench. Pick **Worst baseline**, compare the timelines and read the p99 lock waits. |
| 47–61 s | Reduce control work to 2 ms. Show the distinction between 100 observed inversions and zero misses. |
| 61–68 s | Explain that these are measurements from a simulated workload in QEMU/KVM and point to the project. |

## Recreate the terminal sequence

Use the [setup guide](SETUP_NOTES.md), run `make qnx`, then launch `scripts/qemu-run.sh`. Log in to the stock guest on the serial console. In the guest, prepare the two programs.

```sh
cd "$(mktemp -d /tmp/inversion.XXXXXX)"
for f in inversion inversiond; do
  curl -fsS tftp://10.0.2.2/$f -o "$f" && chmod +x "$f"
done
sudo -n ./inversiond "$PWD/latest" &
waitfor /dev/inversion 5
```

Show the guest identity and the two mutex protocols. Let the viewer read the output between commands.

```sh
uname -a
./inversion --no-pi --report latest
cat /dev/inversion
./inversion --pi
./inversion --no-pi --control-us 2000
```

The device shows the last run published with `--report latest`. Other commands print to the console. Press Ctrl+A then X to exit the guest. To explore further, use [the recorded workbench](https://alimusavi8.github.io/inversion-qnx/) or run `make live` from the host for a fresh pair of measurements.
