# Execution and measurement

```text
Ubuntu host                              QNX 8.0, one virtual CPU
qcc → build/inversion ────── TFTP ─────→ three FIFO workers
      build/inversiond ─────────────────→    │
                                             │ join, classify, summarize
                                             ├─ CSV of raw event times
                                             └─ atomic report replacement
                                                     │
                                          inversiond → /dev/inversion
                                                     │
collect.py ←──────── serial console ─────── guest.sh reads both artifacts
    │
render.py → standalone HTML
```

## Why the schedule is reproducible

Two consumers signal that they are ready and block on their own semaphores. Navigation, the lowest priority worker, takes both readiness tokens and locks the bus before releasing brake. Brake preempts navigation and, for a positive control budget, makes control runnable. Control cannot preempt brake. Brake requests the locked bus, giving the scheduler a choice between control and the mutex owner.

- With inheritance disabled, control outranks navigation. Its entire work interval falls inside brake's outstanding request while navigation owns the bus.
- With inheritance enabled, navigation can finish the remaining critical section ahead of control. Brake acquires the mutex, releases it and completes before control runs.

Navigation starts its 350 µs spin when it resumes from posting brake. The same `--control-us` budget applies to both modes (0–20,000 µs, default 10,000). At zero, brake waits until after recording completion to release control. The idle worker records a positive interval without a spin budget, so the classifier can use the same event rules. Before another trial starts, both consumers must announce readiness again. These gates avoid guesses about how long a thread might sleep. A single online CPU is checked at runtime.

## What counts as evidence

Every worker writes its own fields in a preallocated sample. The main thread reads the array after joining all workers. No timing-path printing, sorting, report I/O or device requests occur. The measured intervals are differences of monotonic timestamps.

| Interval | Start | End |
|---|---|---|
| Wake delay | Before the post releasing brake | Brake resumes from its wait |
| Lock wait | Before brake calls mutex lock | That call returns |
| Brake response | Before the post releasing brake | Brake releases the mutex and records completion |
| Control work | Control begins | Its elapsed spin ends |

A valid trial must follow the causal chain from bus ownership through release, wake, request, unlock, acquisition and completion. Control must run entirely between request and unlock, or begin at or after completion. The classifier labels the first order an inversion. An impossible order invalidates the run. The mode flag never enters this decision. A deadline miss requires a response **strictly above** the `--deadline-us` threshold (100–30,000 µs, default 5,000). Changing it affects the miss count without changing the schedule.

The nearest-rank p50 and p99 come from sorting each metric independently. The reports identify the earliest maximum lock wait and maximum response separately. The host independently reconstructs the device report from the raw data. Trial numbers in the view align ordinal positions from two separate runs, with time zero at each brake release.

## Trial diagnosis

The QNX report counts each trial once. The host recomputes each diagnosis from the events and displays it for either mode. Inversion and miss totals remain independent.

| Deadline | Event order | Diagnosis and action |
|---|---|---|
| Met | Control after brake | Healthy. Repeat at peak load. |
| Met | Control during wait | Hidden inversion. Test inheritance before increasing load. |
| Missed, deadline ≤ 350 µs | Either | Insufficient budget. Shorten the owner's fixed work or allow more time. Inversion may also be present. |
| Missed, deadline > 350 µs | Control during wait | Inversion with a missed deadline. Retest with inheritance. |
| Missed, deadline > 350 µs | Control after brake | Inconclusive. Inspect wake delay and lock hold time. |

The [workload sweep](../scripts/sweep.py) verifies each pair and its command lines before publishing a summary. The chart shows p99 **response**, while the [regression gate](REGRESSION.md) checks p99 **lock wait** and counts individual response deadline misses.

## Browser and command line

`make replay` builds `build/replay/index.html` for offline inspection of the captured normal, hidden, critical, PI and insufficient-budget scenarios plus the sweep. The [public replay](https://alimusavi8.github.io/Inversion-QNX/) uses captured data too. For new measurements, `make live` serves [the local dashboard](http://127.0.0.1:8765/). It runs one experiment at a time through the same QNX automation as `make demo` and `make sweep` and returns the verified results after collection.
