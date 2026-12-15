"""Regression checks for the three archived captures, independent of future runs."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from host.collect import collect
from host.render import render


class ArchivedEvidence(unittest.TestCase):
    def test_captures(self):
        evidence = Path(__file__).resolve().parents[1] / "docs/evidence"
        for folder, budget, inversions, expected_misses in [
            (evidence, 10000, 100, 100),
            (evidence / "short", 2000, 100, 0),
            (evidence / "normal", 0, 0, 0),
        ]:
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                log = (folder / "run.log").read_text()
                for mode in ("no-pi", "pi"):
                    for ext in ("csv", "txt"):
                        shutil.copy(folder / f"{mode}.{ext}", out)
                    self.assertIn((out / f"{mode}.txt").read_text(), log)
                collect(out)
                data = json.loads((out / "results.json").read_text())
                self.assertEqual(data["no-pi"]["inversions"], inversions)
                self.assertEqual(data["no-pi"]["misses"], expected_misses)
                self.assertEqual(data["pi"]["inversions"], 0)
                self.assertEqual(data["pi"]["misses"], 0)
                render(out, control_us=budget)
                html = (out / "index.html").read_text()
                self.assertNotIn("__BUNDLE__", html)
                self.assertNotIn("__SCRIPT__", html)
                self.assertIn('"live":false', html)
                self.assertIn(f'"custom":{{"control_us":{budget}', html)

    def test_local_runner_only_in_live_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for live in [False, True]:
                render(dest, live=live, replay=not live)
                html = (dest / "index.html").read_text()
                self.assertIn('"live":' + json.dumps(live), html)
                self.assertNotIn('"custom":{"control_us":', html)
                for name in ["normal", "hidden", "critical"]:
                    self.assertIn(f'"{name}":{{"control_us":', html)
