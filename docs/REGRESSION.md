# Timing regression gate

Run `make regression` on a QNX-equipped runner configured for [the demo](../README.md).
It captures a fresh pair of runs with 100 trials per mode, 10000 µs of control
work and a 5000 µs response deadline by default. Keep the runner, load and
workload settings consistent when comparing builds. A passing sample does
not establish a worst-case bound.

On a hosted runner without QNX, use `make regression-replay`. This checks
the archived capture in `docs/evidence`. It tests the verification and budget
logic only. It cannot detect a timing change in a newly built executable.

Both targets accept gate overrides, for example

```sh
make regression-replay REGRESSION_FLAGS='--max-p99-us 750 --min-baseline-inversions 100'
```

## CI results

For a machine-readable result, invoke the CLI directly. For example, on
a configured QNX runner, capture and check the current build in one step.

```sh
set -e
make demo
python3 host/regression.py build/results --json > build/regression.json
```

Configure the CI artifact step to run even on failure and retain the JSON
and the current capture. Only evaluate a fresh run after capture succeeds.
For replay, substitute `docs/evidence` for `build/results` and omit the demo.
Make can remap nonzero exit codes and print other output, so use the Python
command when consuming the exact status or JSON.

The CLI reads `no-pi.csv`, `no-pi.txt`, `pi.csv` and `pi.txt` from one directory.
It recomputes statistics from timestamps and checks both reports, ignoring
any cached `results.json`. Set `--deadline-us` to the deadline recorded by
the guest. Changing the deadline requires a matching capture.

| Integer option | Default | Inclusive condition |
| --- | ---: | --- |
| `--min-trials` | 100 | At least this many trials in each mode, with equal counts |
| `--min-baseline-inversions` | 1 | At least this many inversions without priority inheritance |
| `--max-p99-us` | 1000 | PI p99 from lock request to acquisition, in µs, at most this value |
| `--max-misses` | 0 | At most this many PI release-to-completion times exceeding the deadline |
| `--max-inversions` | 0 | At most this many PI inversions |

The baseline minimum verifies that the workload exercised inversion. For
the zero-control-work run in `docs/evidence/normal`, set
`--min-baseline-inversions 0`. With 100 trials the p99 is the second-largest
wait, so a single longer wait can still pass the p99 check.

| CLI exit | JSON status | Interpretation |
| ---: | --- | --- |
| 0 | `pass` | All checks passed |
| 1 | `regression` | Sufficient evidence, one or more PI limits exceeded |
| 2 | `invalid` | Missing, inconsistent or insufficient evidence, or invalid limits |

With `--json`, the object includes the directory, deadline, status and a
`checks` array with each metric, observed value, comparison, budget and
pass flag. Invalid evidence includes an `error`. Command syntax errors
print usage to stderr and exit 2.
