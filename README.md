# Inversion · Why did the brake loop wait?

**QNX Global Hackathon 2026 · Developer Tooling & Host Tools · QNX 8.0 x86-64 · MIT**

[**Open the interactive replay**](https://alimusavi8.github.io/Inversion-QNX/) · [Five-minute guide](docs/JUDGE_GUIDE.md) · [QNX evidence](docs/QNX_EVIDENCE.md) · [Codelab](codelab/README.md)

**Can a brake loop meet every deadline and still suffer priority inversion?** In this [QNX 8.0 capture](docs/evidence/short/run.log), all 100 brake requests met their 5 ms deadline. Every one was delayed by a medium-priority task that never touched the lock.

Inversion helps embedded developers reproduce that scheduling failure, identify the thread holding the mutex, and measure the effect of priority inheritance. Increase the control workload from 2 to 10 ms and the same problem causes 100 missed deadlines. With inheritance enabled, p99 lock wait fell from **10.400 ms to 0.363 ms** in the [10 ms experiment](docs/evidence/run.log).

[![QNX scheduling workbench showing the brake deadline and lock ownership](docs/images/report.png)](https://alimusavi8.github.io/Inversion-QNX/)

## Explore the recorded experiments

The [browser replay](https://alimusavi8.github.io/Inversion-QNX/) runs without installation. Select **Hidden inversion**, then **Missed deadline** and **See the fix**. Scrub the timeline or choose **Worst baseline**. Export both modes as CSV or download the original serial log.

| View | Control work | What to look for |
|---|---:|---|
| [Normal operation](docs/evidence/normal/run.log) | 0 ms | A short lock wait without interfering work |
| [Hidden inversion](docs/evidence/short/run.log) | 2 ms | Control delays brake while every request still meets the deadline |
| [Missed deadline](docs/evidence/no-pi.txt) | 10 ms | Control runs while brake waits on navigation |
| [Priority inheritance](docs/evidence/pi.txt) | 10 ms | Navigation releases the lock before control runs |

For offline replay, run `make replay` with GNU Make and Python 3.9+ on Linux and open `build/replay/index.html`. The host checks each raw timestamp sequence and recomputes the matching guest report. These four views come from three recorded workloads with two mutex protocols each. Trial numbers align separate runs.

## What changed on QNX 8.0?

The simulator puts one shared bus mutex in the hands of a navigation worker at FIFO priority 20. The brake thread at priority 60 wakes, releases a control task at priority 40 and tries to lock the bus. Only one vCPU is online. The blocked brake thread cannot run, and the mutex protocol determines which of the other tasks can proceed first.

| Recorded metric, 100 trials per mode | `--no-pi` | `--pi` |
|---|---:|---:|
| Median wake delay | 0.722 µs | 0.882 µs |
| Median lock wait | 10,356.408 µs | 352.550 µs |
| p99 lock wait | 10,399.821 µs | 362.839 µs |
| Maximum lock wait | 10,959.255 µs | 363.050 µs |
| Inversions observed | 100 | 0 |
| Responses over 5 ms | 100 | 0 |

[Without inheritance](docs/evidence/no-pi.txt) · [With inheritance](docs/evidence/pi.txt)

**Can an inversion meet the deadline?** Yes. Reducing only the control work budget from 10 ms to 2 ms produced [100 inversions and zero misses](docs/evidence/short/run.log) with inheritance disabled. A deadline counter alone would have missed the scheduling problem.

## Run the full experiment

Use an x86-64 Linux host with KVM, QEMU, an activated QNX SDP 8.0 and the extracted QNX 8.0 Quick Start Target Image for QEMU. See [setup and sparse extraction](docs/SETUP_NOTES.md) for paths and prerequisites. The automated run uses the unmodified non-commercial image's serial login.

```bash
source "$HOME/qnx800/qnxsdp-env.sh"
export QNX_VM="$HOME/qnx-vms/quickstart-20260902/qemu"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make test
make qnx
make live
```

If your active Python environment already has pexpect 4.9, skip the virtual environment and pip steps.

Open [the local workbench](http://127.0.0.1:8765/). Set control work (0–20,000 µs), the response deadline (100–30,000 µs) and trial count (1–250), then click **Run experiment**. The page shows boot and collection progress. It switches to **Latest run** only after both modes complete and validation passes. Results are available after capture, with no live trace streaming. Stop the local server with Ctrl+C. The public replay cannot launch a VM.

For command-line automation, use `make demo` or set a custom workload.

```sh
make demo CONTROL_US=2000 DEADLINE_US=1500 COUNT=100
```

Each run boots a headless disposable VM, transfers the executables, checks SHA-256 digests, reads the QNX device and shuts down the VM. Open `build/results/index.html` for your measurements. Save this directory before another run if you need the history. Avoid launching another command-line run during capture.

For an interactive demonstration, follow the [codelab](codelab/README.md) to boot and transfer the binary, then run these commands **inside QNX**.

```sh
/tmp/inversion --no-pi
/tmp/inversion --pi
```

Use `--csv FILE` for raw events and `--report FILE` for the latest summary. See [resource manager instructions](docs/RESOURCE_MANAGER.md) to expose the summary through `/dev/inversion`.

## Verified on QNX 8.0

| Check | Result | Where to look |
|---|---|---|
| Build and execute both programs with `qcc -Vgcc_ntox86_64` | PASS | [Build targets](Makefile) and [guest binary digests](docs/evidence/run.log) |
| Verify FIFO priorities and set mutex protocol explicitly | PASS | [Workload](src/workload.c) checks the scheduler, attributes and CPU count |
| Distinguish inversion from deadline overrun | PASS | [Classifier](src/analysis.c), [10 ms run](docs/evidence/run.log), [2 ms run](docs/evidence/short/run.log) |
| Read `/dev/inversion` across atomic report replacement | PASS | [Native resource manager](src/inversiond.c) and [guest checks](scripts/guest.sh) |
| Recompute all recorded summaries on the host | PASS | [Verifier](host/collect.py), `make test` and `make replay` |

[Architecture](docs/ARCHITECTURE.md) explains synchronization and metric definitions. [QNX evidence](docs/QNX_EVIDENCE.md) maps the code to the target outputs.

## Honest limits

This is an instrumented simulated workload. It identifies one known contention pattern using application timestamps. It cannot inspect arbitrary programs or prove scheduler behavior from a kernel trace. These elapsed times include virtualization and host scheduling effects. They provide no worst-case timing guarantee or vehicle safety certification. See [known limitations](docs/KNOWN_LIMITATIONS.md).

## License

[MIT](LICENSE) covers this project's source and documentation. Obtain the QNX SDK and guest image separately under their own licenses.
