"""Regression checks for the archived captures, independent of future runs."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from host.collect import collect
from host.render import EVIDENCE, render
from scripts.sweep import DEFAULT_LEVELS, summarize_sweep


class ArchivedEvidence(unittest.TestCase):
    def test_captures(self):
        evidence = Path(__file__).resolve().parents[1] / "docs/evidence"
        for folder, budget, deadline, inversions, expected_misses, pi_misses in [
            (evidence, 10000, 5000, 100, 100, 0),
            (evidence / "short", 2000, 5000, 100, 0, 0),
            (evidence / "normal", 0, 5000, 0, 0, 0),
            (evidence / "budget", 0, 100, 0, 100, 100),
        ]:
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                log = (folder / "run.log").read_text()
                for mode in ("no-pi", "pi"):
                    for ext in ("csv", "txt"):
                        shutil.copy(folder / f"{mode}.{ext}", out)
                    self.assertIn((out / f"{mode}.txt").read_text(), log)
                collect(out, deadline)
                data = json.loads((out / "results.json").read_text())
                self.assertEqual(data["no-pi"]["inversions"], inversions)
                self.assertEqual(data["no-pi"]["misses"], expected_misses)
                self.assertEqual(data["pi"]["inversions"], 0)
                self.assertEqual(data["pi"]["misses"], pi_misses)
                render(out, control_us=budget, deadline_us=deadline)
                html = (out / "index.html").read_text()
                self.assertNotIn("__BUNDLE__", html)
                self.assertNotIn("__SCRIPT__", html)
                self.assertIn('"live":false', html)
                self.assertIn(f'"custom":{{"control_us":{budget}', html)

    def test_sweep_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "series"
            shutil.copytree(EVIDENCE / "sweep", path)
            series = summarize_sweep(path, DEFAULT_LEVELS, 25, 5000)
            self.assertEqual([p["control_us"] for p in series["points"]
                              if p["results"]["no-pi"]["misses"]], [4750, 5000, 6000, 8000, 10000])
            self.assertTrue(all(p["results"]["pi"]["misses"] == 0 for p in series["points"]))
            manifest = path / "sweep.json"
            manifest.write_text(json.dumps(series))
            render(path, sweep=True)
            self.assertIn('"freshSweep":true', (path / "index.html").read_text())
            series["points"][0]["results"]["pi"]["misses"] += 1
            manifest.write_text(json.dumps(series))
            with self.assertRaisesRegex(ValueError, "raw measurements"):
                render(path, sweep=True)

    def test_local_runner_only_in_live_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for live in [False, True]:
                render(dest, live=live, replay=not live)
                html = (dest / "index.html").read_text()
                self.assertIn('"live":' + json.dumps(live), html)
                self.assertNotIn('"custom":{"control_us":', html)
                for name in ["normal", "hidden", "critical", "budget"]:
                    self.assertIn(f'"{name}":{{"control_us":', html)
