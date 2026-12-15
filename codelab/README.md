# Diagnose priority inversion on QNX 8.0 in 30 minutes

Why can the highest-priority thread wake promptly and still miss its deadline? You'll inspect one brake request, change the mutex protocol, then compare 100 requests per mode.

Explore the normal, hidden, critical and PI captures in the [public replay](https://alimusavi8.github.io/Inversion-QNX/) or run `make replay` and open `build/replay/index.html` offline. Run `make test` for host-side checks.

For fresh measurements, start with a Linux host with KVM, QEMU, an active QNX 8.0 SDP environment and an extracted x86-64 Quick Start image. Set `QNX_VM` to the absolute path of its `qemu` directory containing `output/ifs.bin` and `output/disk-qemu`. Run host commands from the repository root.

To automate the exercise, run `make live` and open [the local dashboard](http://127.0.0.1:8765/) or use `make demo` from the command line. The steps below walk through the guest manually.

## 0–5 min · Build and boot

On the **host**, run

```sh
make qnx
bash scripts/qemu-run.sh
```

The [launcher](../scripts/qemu-run.sh) serves `build/` over TFTP and connects this terminal to the serial console. Keep the single virtual CPU. The workload rejects multiple online CPUs because control and navigation could otherwise run simultaneously.

Log in as `qnxuser` on the **QNX serial console** using your image's credentials. Fetch the executable into guest storage.

```sh
curl -fsS tftp://10.0.2.2/inversion -o /tmp/inversion
chmod +x /tmp/inversion
```

## 5–12 min · Follow one request

On **QNX**, run one trial with priority inheritance disabled.

```sh
/tmp/inversion --no-pi -n 1 --csv /tmp/plain.csv
cat /tmp/plain.csv
```

Read the header and the single row together. The timestamps come from `CLOCK_MONOTONIC` in nanoseconds. Follow [the workers](../src/workload.c) in order of execution.

1. `nav_worker` (FIFO 20) locks the bus and records `owner_ns`. It records `release_ns` just before posting the brake semaphore. **Release means releasing the brake job to run.** Navigation still holds the mutex.
2. `brake_loop` (FIFO 60) records `wake_ns`, makes control runnable and records `request_ns` just before trying to lock the bus. Brake blocks.
3. With `PTHREAD_PRIO_NONE`, `control_task` (FIFO 40) outranks navigation. Check whether both control timestamps fall between `request_ns` and `unlock_ns`. This shows how control delays brake without ever touching the bus.
4. Navigation records `unlock_ns` just before unlocking. Brake records `acquired_ns` after its lock call returns and `done_ns` after it releases the bus.

Subtract timestamps first, then divide by 1,000. Check your results against the report's microseconds.

| Report row | Difference in ns | Question |
|---|---|---|
| Wake delay | `wake_ns - release_ns` | How quickly did brake begin running? |
| Lock wait | `acquired_ns - request_ns` | How long did the lock call take? |
| Response | `done_ns - release_ns` | Did the whole job exceed 5,000 µs? |

## 12–18 min · Change one flag

On **QNX**, repeat the trial with `--pi`. Use a separate file to preserve the first observation.

```sh
/tmp/inversion --pi -n 1 --csv /tmp/pi.csv
cat /tmp/pi.csv
```

The CSV columns stay fixed. Compare their **values**. Does `control_start_ns` now come at or after `done_ns`?

With `PTHREAD_PRIO_INHERIT`, the blocked brake thread lends its priority to the mutex owner. Navigation can finish its critical section ahead of control. Brake still waits for navigation's remaining work. Look for the change in lock wait and check whether wake delay moved by a comparable amount.

## 18–25 min · Compare distributions

Run both commands on **QNX** and record p50 and p99 lock wait, inversion count and deadline misses for each.

```sh
/tmp/inversion --no-pi -n 100
/tmp/inversion --pi -n 100
```

For 100 trials, p99 is the 99th smallest value. Each row is sorted independently, so the longest lock wait and longest response may belong to different trials.

[The analyzer](../src/analysis.c) counts inversions by event order and misses by response time. A slow response alone cannot identify the cause. These are application timestamps from a controlled workload under QEMU/KVM. Host scheduling can affect elapsed times, and the observed maximum gives no worst-case guarantee.

## 25–30 min · Can an inversion meet the deadline?

On **QNX**, lower the control budget to 2 ms in both modes. Then tighten the deadline to 1 ms and finally remove control interference.

```sh
/tmp/inversion --no-pi -n 100 --control-us 2000
/tmp/inversion --pi -n 100 --control-us 2000
/tmp/inversion --no-pi -n 100 --control-us 2000 --deadline-us 1000
/tmp/inversion --no-pi -n 100 --control-us 0 --csv /tmp/normal.csv
```

Does the 2 ms baseline still show inversions when responses meet the default 5 ms deadline? Changing the deadline changes the miss threshold. Check whether event order stays the same. In the zero-budget CSV, look for `control_start_ns >= done_ns`. Brake releases the idle worker after completion, so it cannot interrupt navigation.

The runner accepts integer microseconds for `--control-us` (0–20,000, default 10,000) and `--deadline-us` (100–30,000, default 5,000). A response equal to the deadline meets it.

Now try a 100 µs deadline with zero control work. Read the diagnosis in each report.

```sh
/tmp/inversion --no-pi -n 100 --control-us 0 --deadline-us 100
/tmp/inversion --pi -n 100 --control-us 0 --deadline-us 100
```

The lock owner has 350 µs of work left after releasing brake. Can changing the mutex protocol alone recover that time? Compare your results with the [recorded reports](../docs/evidence/budget/run.log).

On **QNX**, clean up with

```sh
rm -f /tmp/inversion /tmp/plain.csv /tmp/pi.csv /tmp/normal.csv
exit
```

Press **Ctrl+A**, then **X** in the serial terminal to exit QEMU. The launcher uses a disposable disk snapshot, so save any guest results you want to keep before exiting.
