import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

from scripts import sweep
from scripts.demo import read_points


class SerialFixture:
    def __init__(self, text):
        self.text = text

    def expect(self, patterns, timeout):
        matches = [(m.start(), i, m) for i, pattern in enumerate(patterns)
                   if (m := re.search(pattern, self.text))]
        start, index, self.match = min(matches)
        self.before, self.text = self.text[:start], self.text[self.match.end():]
        return index


class SweepTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.build = Path(temp.name)
        self.out = self.build / "sweep"
        self.levels = [0, 2000]

    def fixture(self, count, levels, deadline, destinations):
        archive = Path(__file__).resolve().parents[1] / "docs/evidence"
        for name, level, dest in zip(("normal", "short"), levels, destinations):
            dest.mkdir(parents=True)
            for mode in ("no-pi", "pi"):
                for suffix in ("csv", "txt"):
                    shutil.copy(archive / name / f"{mode}.{suffix}", dest)
            log = (archive / name / "run.log").read_text()
            # The older short capture predates explicit workload flags.
            if name == "short":
                log = log.replace("-n 100 --csv", f"-n {count} --control-us {level} --deadline-us {deadline} --csv")
            (dest / "run.log").write_text(log)

    def test_serial_progress_and_shared_metadata(self):
        serial = SerialFixture("digest\r\nBEGIN POINT 0\r\na\r\nBEGIN POINT 2000\r\nb\r\nEND-RUN-0")
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(read_points(serial, self.levels, 100), ["digest\na\n", "digest\nb\n"])
            self.assertEqual(output.getvalue().count("STATUS Workload"), 2)
        for bad in ("END-RUN-0", "END-RUN-1", "BEGIN POINT 2000\n"):
            with self.assertRaises(RuntimeError):
                read_points(SerialFixture(bad), self.levels, 100)

    def test_bounds(self):
        sweep.validate(sweep.DEFAULT_LEVELS, 25, 5000)
        sweep.validate([0, 20000], 100, 30000)
        for levels in ([0], list(range(22)), [1, 0], [0, 0], [-1, 1], [0, 20001]):
            with self.assertRaises(ValueError):
                sweep.validate(levels, 25, 5000)
        for count, deadline in [(0, 5000), (101, 5000), (1, 99), (1, 30001)]:
            with self.assertRaises(ValueError):
                sweep.validate(self.levels, count, deadline)

    def test_publish_and_replay(self):
        (self.out / "9000").mkdir(parents=True)
        with patch.object(sweep, "BUILD", self.build), patch.object(sweep, "capture_levels", self.fixture):
            sweep.run(self.levels, 100, 5000)
            saved = json.loads((self.out / "sweep.json").read_text())
            self.assertFalse((self.out / "9000").exists())
            self.assertEqual(saved, sweep.summarize_sweep(self.out, self.levels, 100, 5000))
            self.assertEqual([p["control_us"] for p in saved["points"]], self.levels)
            self.assertEqual([p["results"]["no-pi"]["inversions"] for p in saved["points"]], [0, 100])
            for point in saved["points"]:
                for stats in point["results"].values():
                    self.assertNotIn("trials", stats)
                    self.assertNotIn("diagnoses", stats)
            with self.assertRaisesRegex(ValueError, "trial count"):
                sweep.run(self.levels, 99, 5000)
            self.assertEqual(saved, json.loads((self.out / "sweep.json").read_text()))

    def test_incomplete_or_mislabeled(self):
        self.fixture(100, self.levels, 5000, [self.out / str(x) for x in self.levels])
        path = self.out / "2000"
        (path / "run.log").write_text((self.out / "0/run.log").read_text())
        with self.assertRaisesRegex(ValueError, "command"):
            sweep.summarize_sweep(self.out, self.levels, 100, 5000)
        (path / "pi.txt").write_text("truncated")
        with self.assertRaisesRegex(ValueError, "pi.txt"):
            sweep.summarize_sweep(self.out, self.levels, 100, 5000)
        shutil.rmtree(path)
        with self.assertRaisesRegex(ValueError, "levels"):
            sweep.summarize_sweep(self.out, self.levels, 100, 5000)
