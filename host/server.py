"""Serve the local QNX experiment dashboard and run one capture at a time."""
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
LIMITS = {"count": (1, 250), "control_us": (0, 20000), "deadline_us": (100, 30000)}


def version(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns


class Dashboard(ThreadingHTTPServer):
    def __init__(self, root=ROOT, port=8765):
        super().__init__(("127.0.0.1", port), Handler)
        self.root = root
        self.lock = threading.Lock()
        self.status = {"state": "idle", "message": "Ready to run"}

    def start(self, params):
        with self.lock:
            if self.status["state"] == "running":
                return 409, {"state": "running", "message": "Experiment already running"}
            initial = self.status = dict(params, state="running", message="Starting experiment")
            threading.Thread(target=self.capture, args=(params,)).start()
            return 202, initial

    def capture(self, params):
        sweep = "levels" in params
        command = [sys.executable, "-u", "scripts/sweep.py" if sweep else "scripts/demo.py"]
        for key in ("count", "levels" if sweep else "control_us", "deadline_us"):
            value = ",".join(map(str, params[key])) if key == "levels" else str(params[key])
            command.extend(["--" + key.replace("_", "-"), value])
        directory = self.root / ("build/sweep" if sweep else "build/results")
        results = directory / ("sweep.json" if sweep else "results.json")
        log = directory / "run.log"
        artifacts = [results] if sweep else [results, log]
        tail = deque(maxlen=12)
        try:
            previous = [version(path) for path in artifacts]
            with subprocess.Popen(command, cwd=self.root, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, errors="replace") as job:
                for line in job.stdout:
                    if line.startswith("STATUS "):
                        with self.lock:
                            self.status = dict(self.status, message=line[7:].strip())
                    elif line.strip():
                        tail.append(line.rstrip()[-1000:])
            if job.returncode:
                detail = f": {tail[-1]}" if tail else ""
                raise RuntimeError(f"Experiment exited with code {job.returncode}{detail}")
            for path, old in zip(artifacts, previous):
                if version(path) == old:
                    raise RuntimeError(f"Experiment did not produce a fresh {path.name}")
            data = json.loads(results.read_text())
            if not isinstance(data, dict):
                raise ValueError(f"Expected an object in {results.name}")
            final = dict(params, state="done")
            if sweep:
                if (data["count"] != params["count"] or data["deadline_us"] != params["deadline_us"]
                        or [p["control_us"] for p in data["points"]] != params["levels"]):
                    raise ValueError("Sweep results do not match requested settings")
                final.update(message="Sweep complete", sweep=data)
            else:
                final.update(message="Experiment complete", results=data, log=log.read_text())
        except Exception as exc:
            final = dict(params, state="error", message=str(exc), log="\n".join(tail))
        with self.lock:
            self.status = final


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        if self.path != "/api/status" or code != 200:
            super().log_request(code, size)

    def local(self):
        host = f"127.0.0.1:{self.server.server_port}"
        origins = self.headers.get_all("Origin", [])
        same_origin = origins == ["http://" + host] or (self.command == "GET" and not origins)
        if self.headers.get_all("Host") != [host] or not same_origin:
            self.send_error(403)
            return False
        return True

    def reply(self, code, data, mime="application/json"):
        body = json.dumps(data).encode() if mime == "application/json" else data
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local():
            return
        if self.path == "/api/status":
            with self.server.lock:
                status = self.server.status
            self.reply(200, status)
        elif self.path == "/":
            try:
                page = (self.server.root / "build/live/index.html").read_bytes()
            except OSError:
                self.send_error(503, "Build the live dashboard first")
                return
            self.reply(200, page, "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.local():
            return
        if self.path not in ("/api/run", "/api/sweep"):
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415, {"message": "Expected application/json"})
            return
        try:
            length, = self.headers.get_all("Content-Length", [])
            if "Transfer-Encoding" in self.headers or not 0 < int(length) <= 1024:
                raise ValueError
            params = json.loads(self.rfile.read(int(length)).decode())
            if not isinstance(params, dict):
                raise ValueError
            limits = LIMITS
            if self.path == "/api/sweep":
                levels = params.get("levels")
                if (not isinstance(levels, list) or not 2 <= len(levels) <= 21
                        or any(type(v) is not int or not 0 <= v <= 20000 for v in levels)
                        or levels != sorted(set(levels))):
                    raise ValueError
                limits = {"count": (1, 100), "deadline_us": LIMITS["deadline_us"]}
            keys = set(limits) | ({"levels"} if self.path == "/api/sweep" else set())
            if (params.keys() != keys or any(type(params[k]) is not int or not low <= params[k] <= high
                                            for k, (low, high) in limits.items())):
                raise ValueError
        except (ValueError, RecursionError):
            self.reply(400, {"message": "Check trial count, control levels and deadline."})
            return
        self.reply(*self.server.start(params))


if __name__ == "__main__":
    with Dashboard() as server:
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
