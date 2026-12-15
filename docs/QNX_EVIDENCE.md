# How to audit a run

The [serial log](evidence/run.log) begins with the guest's `uname -a` and SHA-256 of each deployed executable. The automation compares them with the two binaries built on the host. The driver normalizes serial line endings and saves the two raw CSV blocks separately. The reports in the log come from opening `/dev/inversion` inside the guest.

| Check | Implementation | Evidence |
|---|---|---|
| Cross-build for x86-64 QNX | [Makefile](../Makefile) invokes `qcc -Vgcc_ntox86_64` for both programs | [Guest run](evidence/run.log) with binary digests |
| QNX 8.0 guest | [qemu-run.sh](../scripts/qemu-run.sh) boots `ifs.bin` with one KVM vCPU and a raw snapshot disk | Guest OS, architecture and release on the first log line |
| FIFO scheduling | [workload.c](../src/workload.c) uses `PTHREAD_EXPLICIT_SCHED`. Each named worker checks `pthread_getschedparam` and refuses a mismatched policy or priority | A report is produced only after the workload succeeds |
| Mutex protocol | `run_workload` explicitly sets and reads back `PTHREAD_PRIO_NONE` or `PTHREAD_PRIO_INHERIT` on the mutex attributes | [Baseline](evidence/no-pi.txt) and [inheritance](evidence/pi.txt) |
| Inversion verdict | [analysis.c](../src/analysis.c) classifies the order of events without receiving the mode flag | [Baseline samples](evidence/no-pi.csv) and [inheritance samples](evidence/pi.csv) |
| QNX device | [inversiond.c](../src/inversiond.c) registers `/dev/inversion` with `resmgr_attach`. Per-open control blocks hold a report descriptor and `device_read` returns bytes via `_RESMGR_PTR` | [Guest checks](../scripts/guest.sh) verify partial reads, replacement, rejected writes and byte equality against runner stdout |
| Independent replay | [collect.py](../host/collect.py) parses each raw row, rejects cross-trial overlap and reconstructs both summaries | `make replay` fails for mismatched summary data. `make test` checks deliberately corrupted samples and archived runs |

## Scenario sources

The [public replay](https://alimusavi8.github.io/Inversion-QNX/) and offline replay (`make replay`, then open `build/replay/index.html`) use a 5,000 µs deadline except for the insufficient-budget case.

| Preset | Control budget | QNX samples |
|---|---:|---|
| Normal | 0 µs | [No PI](evidence/normal/no-pi.csv) |
| Hidden | 2,000 µs | [No PI](evidence/short/no-pi.csv) |
| Critical | 10,000 µs | [No PI](evidence/no-pi.csv) |
| PI | 10,000 µs | [Inheritance enabled](evidence/pi.csv) |
| Insufficient budget (100 µs deadline) | 0 µs | [Both reports](evidence/budget/run.log) |

The [sweep](evidence/sweep) adds 25 trials per mode at each of 11 control levels in one boot. Each directory name gives the control budget in µs. Each log repeats the shared boot and binary checks, followed by the two measured commands and reports for that level. Check [4,500 µs](evidence/sweep/4500/no-pi.txt) and [4,750 µs](evidence/sweep/4750/no-pi.txt) for the first observed baseline misses.

The three original captures predate the diagnostic lines. The host derives their per-trial diagnoses from raw timestamps. For the budget and sweep recordings, the host also checks the guest's diagnosis counts, worst response and recommendation.

The 10 ms and 2 ms captures predate runtime configuration. Compare executable hashes within the same capture. For the [zero-budget run](evidence/normal/run.log), check that control starts at or after brake completion even without PI. Its positive interval records the idle worker's dispatch.

Run `make test` on the host to check event order, deadline boundaries and report validation. For fresh guest measurements, use `make demo` or run `make live` and open [the local dashboard](http://127.0.0.1:8765/).

## Worked example

Look at the first data row in each CSV. Subtract the lock request time from the acquisition time to get the wait in ns. Divide by 1,000 for µs. Now ask whether the control task ended before navigation's unlock marker or started after brake completed. This is the distinction the classifier uses. A missed deadline is calculated separately from release to completion.

The [shorter workload](evidence/short/run.log) was built from a separate copy with only `CONTROL_US` changed from 10000 to 2000 in [inversion.h](../include/inversion.h). It retains the inversion order in all 100 baseline trials and meets the deadline in every one. The [codelab](../codelab/README.md) repeats the experiment with `--control-us 2000` on the current build.

The QNX resource manager is a native interface to a completed diagnostic. The timestamps come from the instrumented threads. See [scope](KNOWN_LIMITATIONS.md) for the boundaries of this evidence.
