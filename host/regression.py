"""Check priority inheritance timing budgets against one verified QNX run."""

import argparse
import json
from pathlib import Path

if __package__:
    from .collect import DEADLINE_US, verify
else:
    from collect import DEADLINE_US, verify


def evaluate(args):
    results = verify(args.directory, args.deadline_us)
    pi = results["pi"]
    checks = []

    def check(metric, observed, comparison, budget):
        passed = observed >= budget if comparison == ">=" else observed <= budget
        checks.append(dict(metric=metric, observed=observed, comparison=comparison,
                           budget=budget, passed=passed))

    check("trials_per_mode", pi["count"], ">=", args.min_trials)
    check("baseline_inversions", results["no-pi"]["inversions"], ">=", args.min_baseline_inversions)
    if not all(c["passed"] for c in checks):
        return dict(status="invalid", error="insufficient evidence", checks=checks)

    check("pi_wait_p99_us", pi["wait"]["p99"] / 1000, "<=", args.max_p99_us)
    check("pi_misses", pi["misses"], "<=", args.max_misses)
    check("pi_inversions", pi["inversions"], "<=", args.max_inversions)
    status = "pass" if all(c["passed"] for c in checks) else "regression"
    return dict(status=status, checks=checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--deadline-us", type=int, default=DEADLINE_US, help="reported deadline")
    parser.add_argument("--max-p99-us", type=int, default=1000, help="PI lock wait p99 limit")
    parser.add_argument("--max-misses", type=int, default=0, help="PI deadline miss limit")
    parser.add_argument("--max-inversions", type=int, default=0, help="PI inversion limit")
    parser.add_argument("--min-trials", type=int, default=100, help="required trials per mode")
    parser.add_argument("--min-baseline-inversions", type=int, default=1,
                        help="required inversions without PI")
    parser.add_argument("--json", action="store_true", help="emit a single JSON object")
    args = parser.parse_args()
    try:
        if args.deadline_us <= 0 or args.min_trials <= 0:
            raise ValueError("deadline and minimum trial count must be positive")
        if min(args.max_p99_us, args.max_misses, args.max_inversions,
               args.min_baseline_inversions) < 0:
            raise ValueError("budgets must be nonnegative")
        result = evaluate(args)
    except (OSError, ValueError) as error:
        result = dict(status="invalid", error=str(error), checks=[])

    if args.json:
        print(json.dumps(dict(directory=str(args.directory), deadline_us=args.deadline_us, **result)))
    else:
        print(f"{result['status'].upper()}  {args.directory}  deadline {args.deadline_us} us")
        for c in result["checks"]:
            label = "OK" if c["passed"] else "FAIL"
            print(f"{label}  {c['metric']} = {c['observed']}  (budget {c['comparison']} {c['budget']})")
        if "error" in result:
            print(result["error"])
    return {"pass": 0, "regression": 1, "invalid": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
