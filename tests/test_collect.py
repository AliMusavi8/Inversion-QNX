import json
import tempfile
import unittest
from pathlib import Path

from host.collect import collect, diagnose, distribution, read_trials


HEADER = ("trial,owner_ns,release_ns,wake_ns,request_ns,control_start_ns,"
          "control_end_ns,unlock_ns,acquired_ns,done_ns\n")
ROWS = ("1,10,20,30,40,40,50,50,60,5000020\n"
        "2,5000030,5000040,5000060,5000070,10000041,10000051,5000090,5000100,10000041\n")
REPORT = """Inversion | PTHREAD_PRIO_NONE | 2 trials | deadline 5000 us
SCHED_FIFO | brake_loop 60 | control_task 40 | nav_worker 20
Time (us)       p50       p99       max
Lock wait       0.020     0.030     0.030
Wake delay      0.010     0.020     0.020
Response     5000.000  5000.001  5000.001
Inversions: 1/2 | Deadline misses: 1/2
Worst wait #2: brake_loop waited 0.030 us for bus_mutex (nav_worker).
No inversion observed in this trial: control_task ran after brake_loop.
"""


class CollectorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.output = self.directory / "results.json"
        for mode, protocol in (("pi", "INHERIT"), ("no-pi", "NONE")):
            self.write(mode + ".csv", HEADER + ROWS)
            self.write(mode + ".txt", REPORT.replace("NONE", protocol))

    def write(self, name, text):
        (self.directory / name).write_bytes(text.replace("\n", "\r\n").encode("ascii"))

    def test_equal_modes_and_exact_deadline(self):
        collect(self.directory)
        result = json.loads(self.output.read_text())
        self.assertEqual(result["pi"], result["no-pi"])
        stats = result["pi"]
        self.assertEqual((stats["count"], stats["inversions"], stats["misses"]), (2, 1, 1))
        self.assertEqual(stats["diagnoses"], ["hidden", "unexplained"])
        self.assertEqual(stats["response"], {"p50": 5000000, "p99": 5000001, "max": 5000001})
        self.assertEqual(stats["trials"][1]["control_start_ns"], 10000041)
        self.assertEqual(distribution(range(100, 0, -1)), {"p50": 50, "p99": 99, "max": 100})

    def test_diagnoses(self):
        blocked, clear = read_trials(self.directory / "pi.csv")
        for deadline, expected in ((350, ["budget", "budget"]),
                                   (351, ["critical", "unexplained"]),
                                   (5000, ["hidden", "unexplained"]),
                                   (5001, ["hidden", "healthy"])):
            self.assertEqual([diagnose(r, deadline) for r in (blocked, clear)], expected)
        blocked["done_ns"] = blocked["release_ns"] + 350000
        self.assertEqual(diagnose(blocked, 350), "hidden")
        blocked["done_ns"] += 1
        self.assertEqual(diagnose(blocked, 350), "budget")
        for invalid in (99, 30001):
            with self.assertRaises(ValueError):
                diagnose(blocked, invalid)

    def test_diagnostic_report(self):
        section = """Diagnoses: healthy=0 hidden=1 critical=0 budget=0 unexplained=1
Worst response #2: 5000.001 us | missed | no inversion observed.
Inconclusive miss: inspect wake delay and lock hold time in a trace.
"""
        self.write("no-pi.txt", REPORT + section)
        collect(self.directory)
        for token in ("hidden=1", "#2", "missed", "no inversion", "inspect"):
            with self.subTest(token=token):
                self.write("no-pi.txt", REPORT + section.replace(token, "wrong"))
                with self.assertRaisesRegex(ValueError, "no-pi.txt"):
                    collect(self.directory)
        self.write("no-pi.txt", REPORT + section.splitlines()[0])
        with self.assertRaisesRegex(ValueError, "report lines"):
            collect(self.directory)

    def test_custom_deadline(self):
        for mode, protocol in (("pi", "INHERIT"), ("no-pi", "NONE")):
            report = REPORT.replace("NONE", protocol).replace("5000 us", "6000 us")
            self.write(mode + ".txt", report.replace("misses: 1", "misses: 0"))
        collect(self.directory, 6000)
        self.assertEqual(json.loads(self.output.read_text())["pi"]["misses"], 0)
        with self.assertRaisesRegex(ValueError, "deadline"):
            collect(self.directory, 5000)

    def test_report_mismatch(self):
        for token in ("NONE", "2 trials", "0.020", "5000.001", "Inversions: 1",
                      "misses: 1", "#2", "No inversion"):
            with self.subTest(token=token):
                self.write("no-pi.txt", REPORT.replace(token, "wrong"))
                with self.assertRaisesRegex(ValueError, "no-pi.txt"):
                    collect(self.directory)
                self.assertFalse(self.output.exists())

    def test_bad_csv(self):
        for original, bad in (("owner_ns", "owner"), ("1,10", "2,10"), ("1,10", "1,-1"),
                              ("1,10", f"1,{2**64}"), ("1,10", "1"), ("5000030", "5000000"),
                              ("40,40,50", "40,40,51"), ("40,40,50", "40,40,40"), (ROWS, "")):
            with self.subTest(bad=bad):
                self.write("pi.csv", (HEADER + ROWS).replace(original, bad))
                with self.assertRaisesRegex(ValueError, "pi.csv"):
                    collect(self.directory)
                self.assertFalse(self.output.exists())

    def test_inverted_worst_and_unequal_counts(self):
        self.write("no-pi.csv", HEADER + ROWS.splitlines()[0] + "\n")
        self.write("no-pi.txt", """Inversion | PTHREAD_PRIO_NONE | 1 trials | deadline 5000 us
SCHED_FIFO | brake_loop 60 | control_task 40 | nav_worker 20
Time (us) p50 p99 max
Lock wait 0.020 0.020 0.020
Wake delay 0.010 0.010 0.010
Response 5000.000 5000.000 5000.000
Inversions: 1/1 | Deadline misses: 0/1
Worst wait #1: brake_loop waited 0.020 us for bus_mutex (nav_worker).
INVERSION: control_task ran during the wait (0.010 us elapsed).
""")
        with self.assertRaisesRegex(ValueError, "between modes"):
            collect(self.directory)
