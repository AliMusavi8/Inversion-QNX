"""Cross-check both QNX reports against raw monotonic timestamps."""

import argparse
from collections import Counter
import json
import re
from pathlib import Path

FIELDS = ("trial,owner_ns,release_ns,wake_ns,request_ns,control_start_ns,"
          "control_end_ns,unlock_ns,acquired_ns,done_ns").split(",")
PROTOCOL = {"no-pi": "PTHREAD_PRIO_NONE", "pi": "PTHREAD_PRIO_INHERIT"}
DEADLINE_US = 5000
OWNER_US = 350


def read_trials(path):
    trials = []
    previous_end = 0
    with path.open(encoding="ascii") as source:
        if source.readline().rstrip("\n").split(",") != FIELDS:
            raise ValueError(f"{path}: invalid CSV header")
        for number, line in enumerate(source, 1):
            where = f"{path}:{number + 1}"
            cells = line.rstrip("\n").split(",")
            if len(cells) != len(FIELDS) or not all(re.fullmatch("[0-9]{1,20}", x) for x in cells):
                raise ValueError(f"{where}: expected ten unsigned decimal integers")
            row = dict(zip(FIELDS, map(int, cells)))
            if max(row.values()) >= 2**64:
                raise ValueError(f"{where}: timestamp exceeds uint64")
            if row["trial"] != number:
                raise ValueError(f"{where}: expected trial {number}")
            if number > 10000:
                raise ValueError(f"{where}: too many trials")
            _, owner, release, wake, request, start, end, unlock, acquired, done = row.values()
            if not (0 < owner <= release <= wake <= request <= unlock <= acquired <= done
                    and request <= start < end and (end <= unlock or start >= done)
                    and previous_end <= owner):
                raise ValueError(f"{where}: invalid event order")
            previous_end = max(end, done)
            trials.append(row)
    if not trials:
        raise ValueError(f"{path}: no trials")
    return trials


def distribution(values):
    ordered = sorted(values)
    n = len(ordered)
    return {"p50": ordered[(n - 1) // 2], "p99": ordered[-1 - n // 100], "max": ordered[-1]}


def inverted(row):
    return row["control_end_ns"] <= row["unlock_ns"]


def diagnose(row, deadline_us):
    """Classify one validated trial using the measured release-to-done time."""
    if not 100 <= deadline_us <= 30000:
        raise ValueError("deadline must be in 100..30000 us")
    if row["done_ns"] - row["release_ns"] <= deadline_us * 1000:
        return "hidden" if inverted(row) else "healthy"
    if deadline_us <= OWNER_US:
        return "budget"
    return "critical" if inverted(row) else "unexplained"


def summarize(trials, deadline_us=DEADLINE_US):
    responses = [r["done_ns"] - r["release_ns"] for r in trials]
    return {
        "count": len(trials),
        "diagnoses": [diagnose(row, deadline_us) for row in trials],
        "misses": sum(t > deadline_us * 1000 for t in responses),
        "inversions": sum(map(inverted, trials)),
        "wait": distribution(r["acquired_ns"] - r["request_ns"] for r in trials),
        "wake": distribution(r["wake_ns"] - r["release_ns"] for r in trials),
        "response": distribution(responses),
        "trials": trials,
    }


def legacy_lines(mode, stats, deadline_us=DEADLINE_US):
    # Match src/main.c's formatting only at the report boundary. JSON stays in ns.
    n = stats["count"]
    yield f"Inversion | {PROTOCOL[mode]} | {n} trials | deadline {deadline_us} us"
    yield "SCHED_FIFO | brake_loop 60 | control_task 40 | nav_worker 20"
    yield "Time (us) p50 p99 max"
    for key, label in (("wait", "Lock wait"), ("wake", "Wake delay"), ("response", "Response")):
        yield label + " " + " ".join(f"{ns / 1000:.3f}" for ns in stats[key].values())
    yield f"Inversions: {stats['inversions']}/{n} | Deadline misses: {stats['misses']}/{n}"
    worst = max(stats["trials"], key=lambda r: r["acquired_ns"] - r["request_ns"])
    yield (f"Worst wait #{worst['trial']}: brake_loop waited "
           f"{stats['wait']['max'] / 1000:.3f} us for bus_mutex (nav_worker).")
    if inverted(worst):
        elapsed = worst["control_end_ns"] - worst["control_start_ns"]
        yield f"INVERSION: control_task ran during the wait ({elapsed / 1000:.3f} us elapsed)."
    else:
        yield "No inversion observed in this trial: control_task ran after brake_loop."


def diagnostic_lines(stats, deadline_us):
    trials = stats["trials"]
    counts = Counter(stats["diagnoses"])
    keys = ("healthy", "hidden", "critical", "budget", "unexplained")
    yield "Diagnoses: " + " ".join(f"{key}={counts[key]}" for key in keys)
    worst = max(trials, key=lambda r: r["done_ns"] - r["release_ns"])
    outcome = "missed" if stats["misses"] else "met"
    evidence = "inversion observed" if inverted(worst) else "no inversion observed"
    yield (f"Worst response #{worst['trial']}: {stats['response']['max'] / 1000:.3f} us"
           f" | {outcome} | {evidence}.")
    if counts["budget"]:
        extra = " Also enable priority inheritance." if stats["inversions"] else ""
        yield f"Insufficient budget: shorten the {OWNER_US} us owner work or allow more time.{extra}"
    elif counts["critical"]:
        yield "Deadline-breaking inversion: enable priority inheritance and retest."
    elif counts["unexplained"]:
        yield "Inconclusive miss: inspect wake delay and lock hold time in a trace."
    elif counts["hidden"]:
        yield "Hidden inversion: enable priority inheritance before load increases."
    else:
        yield "Healthy: repeat at peak control load to check margin."


def expected_lines(mode, stats, deadline_us=DEADLINE_US):
    yield from legacy_lines(mode, stats, deadline_us)
    yield from diagnostic_lines(stats, deadline_us)


def verify(directory, deadline_us=DEADLINE_US):
    results = {}
    for mode in PROTOCOL:
        stats = summarize(read_trials(directory / f"{mode}.csv"), deadline_us)
        path = directory / f"{mode}.txt"
        lines = path.read_text(encoding="ascii").splitlines()
        expected = list(legacy_lines(mode, stats, deadline_us))
        # Archives predate diagnostics. Any extension must match in full.
        if len(lines) > len(expected):
            expected.extend(diagnostic_lines(stats, deadline_us))
        if len(lines) != len(expected):
            raise ValueError(f"{path}: expected {len(expected)} report lines, got {len(lines)}")
        for i, (actual, wanted) in enumerate(zip(lines, expected), 1):
            if actual.split() != wanted.split():
                raise ValueError(f"{path}:{i}: expected {wanted!r}, got {actual!r}")
        results[mode] = stats
    if results["pi"]["count"] != results["no-pi"]["count"]:
        raise ValueError("mismatched trial counts between modes")
    return results


def collect(directory, deadline_us=DEADLINE_US):
    results = verify(directory, deadline_us)
    (directory / "results.json").write_text(json.dumps(results) + "\n", encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--deadline-us", type=int, default=DEADLINE_US)
    args = parser.parse_args()
    try:
        collect(args.directory, args.deadline_us)
    except (OSError, ValueError) as error:
        parser.error(str(error))
