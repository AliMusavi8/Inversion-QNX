import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from host.collect import FIELDS, expected_lines, read_trials, summarize

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/evidence"


class RegressionTests(unittest.TestCase):
    def invoke(self, directory, *flags, code=0):
        run = subprocess.run([sys.executable, ROOT / "host/regression.py", directory, *flags],
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        self.assertFalse(run.stderr)
        return json.loads(run.stdout) if "--json" in flags else run.stdout

    def test_archive(self):
        output = self.invoke(ARCHIVE)
        self.assertIn("PASS", output)
        self.assertIn("pi_wait_p99_us = 362.839  (budget <= 1000)", output)
        self.invoke(ARCHIVE / "short")
        self.invoke(ARCHIVE / "normal", "--min-baseline-inversions", "0")

    def test_insufficient(self):
        for directory, flags in [(ARCHIVE / "normal", []), (ARCHIVE, ["--min-trials", "101"])]:
            result = self.invoke(directory, "--json", *flags, "--max-p99-us", "0", code=2)
            self.assertEqual(result["status"], "invalid")
            self.assertIn("insufficient", result["error"])
            self.assertTrue(any(not c["passed"] for c in result["checks"]))

    def test_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            self.assertIn("no-pi.csv", self.invoke(path, "--json", code=2)["error"])
            (path / "no-pi.csv").write_text("bad header")
            self.assertIn("header", self.invoke(path, code=2))
        for flag, value in [("--deadline-us", "4000"), ("--min-trials", "0"),
                            ("--max-inversions", "-1"), ("--max-p99-us", "-1")]:
            result = self.invoke(ARCHIVE, flag, value, "--json", code=2)
            self.assertEqual(result["status"], "invalid")
            self.assertIn("error", result)

    def test_verified_regression_and_inclusive_budgets(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for mode in ("no-pi", "pi"):
                csv = path / f"{mode}.csv"
                csv.write_text(",".join(FIELDS) + "\n1,1,2,3,4,5,6,7,1000004,6000003\n")
                stats = summarize(read_trials(csv), 6000)
                (path / f"{mode}.txt").write_text("\n".join(expected_lines(mode, stats, 6000)))
            flags = ["--json", "--min-trials", "1", "--deadline-us", "6000"]
            result = self.invoke(path, *flags, "--max-p99-us", "999", code=1)
            self.assertEqual(result["status"], "regression")
            self.assertEqual({c["metric"]: c["observed"] for c in result["checks"] if not c["passed"]},
                             {"pi_wait_p99_us": 1000, "pi_misses": 1, "pi_inversions": 1})
            flags.extend(["--max-misses", "1", "--max-inversions", "1"])
            self.assertEqual(self.invoke(path, *flags)["status"], "pass")
            (path / "pi.txt").write_text("stale report")
            self.assertIn("pi.txt", self.invoke(path, *flags, code=2)["error"])
