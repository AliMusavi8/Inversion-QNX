#!/usr/bin/env python3
"""Capture and verify a workload sweep in one fresh QNX boot."""

import argparse
import json
from pathlib import Path
import sys
import tempfile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from host.collect import verify
from scripts.demo import BUILD, capture_levels

DEFAULT_LEVELS = (0, 1000, 2000, 3000, 4000, 4500, 4750, 5000, 6000, 8000, 10000)


def validate(levels, count, deadline_us):
    if not 1 <= count <= 100:
        raise ValueError("count must be 1..100")
    if not 100 <= deadline_us <= 30000:
        raise ValueError("deadline must be 100..30000 µs")
    if not (2 <= len(levels) <= 21 and 0 <= levels[0] and levels[-1] <= 20000
            and all(a < b for a, b in zip(levels, levels[1:]))):
        raise ValueError("expected 2..21 strictly increasing levels in 0..20000 µs")


def summarize_sweep(folder, levels, count, deadline_us):
    validate(levels, count, deadline_us)
    folder = Path(folder)
    if {p.name for p in folder.iterdir() if p.is_dir() and p.name.isdigit()} != set(map(str, levels)):
        raise ValueError("missing or unexpected sweep levels")
    points = []
    for level in levels:
        path = folder / str(level)
        results = verify(path, deadline_us)
        log = (path / "run.log").read_text().splitlines()
        for mode, stats in results.items():
            if stats["count"] != count:
                raise ValueError(f"{path}: unexpected trial count")
            command = (f"$ ./inversion --{mode} -n {count} --control-us {level} "
                       f"--deadline-us {deadline_us} --csv {mode}.csv --report latest")
            if command not in log:
                raise ValueError(f"{path}: missing or incorrect {mode} command")
            del stats["trials"]
            stats.pop("diagnoses", None)
        points.append({"control_us": level, "results": results})
    return {"count": count, "deadline_us": deadline_us, "points": points}


def run(levels, count, deadline_us):
    validate(levels, count, deadline_us)
    out = BUILD / "sweep"
    with tempfile.TemporaryDirectory(dir=BUILD) as scratch:
        dest = Path(scratch) / "capture"
        dest.mkdir()
        capture_levels(count, levels, deadline_us, [dest / str(level) for level in levels])
        summary = summarize_sweep(dest, levels, count, deadline_us)
        (dest / "sweep.json").write_text(json.dumps(summary) + "\n")
        previous = Path(scratch) / "previous"
        if out.exists():
            out.rename(previous)
        try:
            dest.rename(out)
        except OSError:
            if previous.exists():
                previous.rename(out)
            raise
    print(f"Sweep saved to {out / 'sweep.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=25)
    parser.add_argument("--deadline-us", type=int, default=5000)
    parser.add_argument("--levels", default=",".join(map(str, DEFAULT_LEVELS)))
    args = parser.parse_args()
    try:
        run([int(x) for x in args.levels.split(",")], args.count, args.deadline_us)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
