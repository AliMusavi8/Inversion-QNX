"""Package the workbench, verified observations and guest logs into one HTML file."""
import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from host.collect import verify
from scripts.sweep import DEFAULT_LEVELS, summarize_sweep

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "docs/evidence"


def experiment(folder, control, deadline=5000):
    log = folder / "run.log"
    return dict(control_us=control, deadline_us=deadline, results=verify(folder, deadline),
                log=log.read_text() if log.is_file() else "")


def render(directory, control_us=10000, deadline_us=5000, *, live=False, replay=False, sweep=False):
    runs = {"critical": experiment(EVIDENCE, 10000),
            "hidden": experiment(EVIDENCE / "short", 2000),
            "normal": experiment(EVIDENCE / "normal", 0),
            "budget": experiment(EVIDENCE / "budget", 0, 100)}
    if sweep:
        manifest = json.loads((directory / "sweep.json").read_text())
        levels = [p["control_us"] for p in manifest["points"]]
        series = summarize_sweep(directory, levels, manifest["count"], manifest["deadline_us"])
        if series != manifest:
            raise ValueError("Sweep summary does not match raw measurements")
    else:
        series = summarize_sweep(EVIDENCE / "sweep", DEFAULT_LEVELS, 25, 5000)
    if not replay and not live and not sweep:
        runs["custom"] = experiment(directory, control_us, deadline_us)
    payload = json.dumps({"runs": runs, "live": live, "sweep": series, "freshSweep": sweep}, separators=(",", ":"), allow_nan=False)
    template = (HERE / "report.html").read_text()
    html = (template.replace("__STYLE__", (HERE / "style.css").read_text())
            .replace("__SCRIPT__", (HERE / "workbench.js").read_text())
            .replace("__SWEEP__", (HERE / "sweep.js").read_text())
            .replace("__BUNDLE__", payload.replace("<", r"\u003c")))
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "index.html").write_text(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--control-us", type=int, default=10000)
    parser.add_argument("--deadline-us", type=int, default=5000)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--replay", action="store_true")
    mode.add_argument("--sweep", action="store_true")
    render(**vars(parser.parse_args()))
