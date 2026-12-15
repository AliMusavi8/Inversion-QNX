from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from host.server import Dashboard


PARAMS = {"count": 250, "control_us": 0, "deadline_us": 100}
FAKE = """
from pathlib import Path
import sys, time
assert sys.argv[1:] == ['--count','250','--control-us','0','--deadline-us','100']
print('STATUS Booting')
for _ in range(500):
    if Path('go').exists():
        break
    time.sleep(.01)
else:
    sys.exit('fake timed out')
Path('build/results/results.json').write_text('{"ok":true}')
Path('build/results/run.log').write_text('evidence')
"""


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for directory in ("scripts", "build/live", "build/results"):
            (self.root / directory).mkdir(parents=True)
        (self.root / "build/live/index.html").write_text("dashboard")
        self.demo = self.root / "scripts/demo.py"
        self.demo.write_text(FAKE)
        self.server = Dashboard(self.root, port=0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()

    def request(self, path="/api/status", body=None, **headers):
        conn = HTTPConnection(*self.server.server_address, timeout=2)
        if body is not None:
            headers.setdefault("Origin", f"http://127.0.0.1:{self.server.server_port}")
            headers.setdefault("Content-Type", "application/json")
        try:
            conn.request("GET" if body is None else "POST", path, body, headers)
            response = conn.getresponse()
            data = response.read()
            if response.headers.get_content_type() == "application/json":
                data = json.loads(data)
            return response.status, data
        finally:
            conn.close()

    def wait_for(self, field, value):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            _, status = self.request()
            if status.get(field) == value:
                return status
            time.sleep(.02)
        self.fail(str(status))

    def test_capture(self):
        self.assertEqual(self.request("/"), (200, b"dashboard"))
        self.assertEqual(self.request()[1]["state"], "idle")
        body = json.dumps(PARAMS)
        self.assertEqual(self.request("/api/run", body)[0], 202)
        self.wait_for("message", "Booting")
        self.assertEqual(self.request("/api/run", body)[0], 409)
        (self.root / "go").touch()
        done = self.wait_for("state", "done")
        self.assertEqual(done["results"], {"ok": True})
        self.assertEqual(done["log"], "evidence")
        for script, reason in [("raise SystemExit('failed boot')", "failed boot"),
                               ("pass", "fresh results.json")]:
            self.demo.write_text(script)
            code, start = self.request("/api/run", body)
            self.assertEqual(code, 202)
            self.assertNotIn("results", start)
            error = self.wait_for("state", "error")
            self.assertIn(reason, error["message"] + error["log"])
            self.assertNotIn("results", error)

    def test_sweep(self):
        params = dict(count=5, levels=[0, 2000], deadline_us=5000)
        for bad in (dict(count=101), dict(levels=[1]), dict(levels=[1, True]),
                    dict(levels=[1, 0]), dict(levels=[0, 0]), dict(levels=[0, 20001]),
                    dict(levels=list(range(22))), dict(control_us=1)):
            body = json.dumps(dict(params, **bad))
            self.assertEqual(self.request("/api/sweep", body)[0], 400)
        script = self.root / "scripts/sweep.py"
        out = self.root / "build/sweep"
        out.mkdir()
        result = dict(count=5, deadline_us=5000, points=[dict(control_us=x) for x in params["levels"]])
        script.write_text("""from pathlib import Path
import sys
assert sys.argv[2] in ('5', '6') and sys.argv[3:] == ['--levels','0,2000','--deadline-us','5000']
Path('build/sweep/sweep.json').write_text(%r)
""" % json.dumps(result))
        body = json.dumps(params)
        self.assertEqual(self.request("/api/sweep", body)[0], 202)
        self.assertEqual(self.wait_for("state", "done")["sweep"], result)
        self.assertEqual(self.request("/api/sweep", json.dumps(dict(params, count=6)))[0], 202)
        self.assertIn("do not match", self.wait_for("state", "error")["message"])
        script.write_text("pass")
        self.assertEqual(self.request("/api/sweep", body)[0], 202)
        self.assertIn("fresh sweep.json", self.wait_for("state", "error")["message"])

    def test_boundaries(self):
        self.assertEqual(self.request("/../scripts/demo.py")[0], 404)
        self.assertEqual(self.request(Host="evil.test")[0], 403)
        for headers, code in [({"Origin": "https://evil.test"}, 403),
                              ({"Content-Type": "text/plain"}, 415)]:
            self.assertEqual(self.request("/api/run", json.dumps(PARAMS), **headers)[0], code)
        for bad in [dict(count=True), dict(count=0), dict(count=251), dict(control_us=-1),
                    dict(deadline_us=30001), dict(extra=0), dict(count="1")]:
            self.assertEqual(self.request("/api/run", json.dumps(dict(PARAMS, **bad)))[0], 400)
        for body in ["[]", "{}", "{", " " * 1025]:
            self.assertEqual(self.request("/api/run", body)[0], 400)
        self.assertEqual(self.request()[1]["state"], "idle")
