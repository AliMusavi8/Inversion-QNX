#!/usr/bin/env python3
"""Boot the stock QNX guest, run both scenarios, and recover serial evidence."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def capture(count, dest, control_us=10000, deadline_us=5000):
    capture_levels(count, [control_us], deadline_us, [dest])


def capture_levels(count, levels, deadline_us, destinations):
    import pexpect

    arguments = " ".join(map(str, [count, levels[0], deadline_us, *levels[1:]]))
    shutil.copyfile(ROOT / "scripts/guest.sh", BUILD / "guest.sh")
    print("STATUS Booting QNX 8.0 on one KVM vCPU (serial console, disposable disk)…", flush=True)
    vm = pexpect.spawn(str(ROOT / "scripts/qemu-run.sh"), encoding="utf-8",
                       codec_errors="replace", timeout=90, maxread=65536)
    try:
        # Factory account of the non-commercial Quick Start image.
        vm.expect_exact("login: ")
        # This image continues booting after the login prompt. Wait for the
        # headless startup messages to finish before capturing any CSV.
        vm.expect_exact("To exit QEMU, type")
        print("STATUS QNX booted, connecting to the guest console", flush=True)
        vm.sendline("qnxuser")
        vm.expect_exact("Password:")
        vm.sendline("qnxuser")
        vm.expect(r'\[qnxuser@[^\]]+\]\$ ')
        # Keep shell echo, prompts and boot diagnostics out of the measurements.
        vm.sendline("stty -echo; PS1=''; unset PROMPT_COMMAND; echo READY-$$")
        vm.expect(r"READY-\d+")
        print("STATUS Deploying both executables and running the experiments", flush=True)
        vm.sendline("echo BEGIN-RUN; cd \"$(mktemp -d /tmp/inversion.XXXXXX)\" && "
                    "curl -fsS --max-time 15 tftp://10.0.2.2/guest.sh -o guest.sh && "
                    f"sh guest.sh {arguments}; echo END-RUN-$?")
        vm.expect_exact("BEGIN-RUN")
        transcripts = read_points(vm, levels, count)
    except (pexpect.EOF, pexpect.TIMEOUT) as exc:
        raise RuntimeError("Serial login or test failed:\n" + vm.before[-1200:]) from exc
    finally:
        if vm.isalive():
            vm.send("\x01x")
        vm.close(force=True)

    print("STATUS Checking guest binary digests and recorded events", flush=True)
    if len(destinations) != len(transcripts):
        raise RuntimeError("Missing capture destination")
    for dest, transcript in zip(destinations, transcripts):
        save_point(dest, transcript)


def read_points(vm, levels, count):
    points = []
    while True:
        finished = vm.expect([r"BEGIN POINT (\d+)[\r\n]", r"END-RUN-(\d+)"], timeout=90 + count / 20)
        segment = vm.before.replace("\r", "").strip() + "\n"
        if points:
            points[-1] += segment
        else:
            header = segment
        value = int(vm.match.group(1))
        if finished:
            if value:
                raise RuntimeError("Guest test failed:\n" + segment[-2000:])
            if len(points) != len(levels):
                raise RuntimeError("Missing guest workload point")
            return points
        if len(points) >= len(levels) or levels[len(points)] != value:
            raise RuntimeError(f"Unexpected guest workload {value}")
        points.append(header)
        print(f"STATUS Workload {len(points)}/{len(levels)}: {value} µs", flush=True)


def save_point(dest, transcript):
    dest.mkdir(exist_ok=True)
    for name in ("inversion", "inversiond"):
        digest = hashlib.sha256((BUILD / name).read_bytes()).hexdigest()
        if f"({name})= {digest}" not in transcript:
            raise RuntimeError(f"Guest binary digest mismatch for {name}")
    for name in ("no-pi.txt", "pi.txt", "no-pi.csv", "pi.csv"):
        pattern = rf"^BEGIN {re.escape(name)}\n(.*?)^END {re.escape(name)}\n"
        match = re.search(pattern, transcript, re.M | re.S)
        if not match:
            raise RuntimeError(f"Missing guest output for {name}")
        if name.endswith(".txt") and "\nDiagnoses: " not in match[1]:
            raise RuntimeError(f"Missing guest diagnostics for {name}")
        (dest / name).write_text(match[1])
        if name.endswith(".csv"):
            transcript = transcript.replace(match[0], f"[raw samples in {name}]\n")
    print(transcript, end="")
    (dest / "run.log").write_text(transcript)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--control-us", type=int, default=10000)
    parser.add_argument("--deadline-us", type=int, default=5000)
    args = parser.parse_args()
    if not 0 <= args.control_us <= 20000 or not 100 <= args.deadline_us <= 30000:
        parser.error("control must be 0..20000 µs and deadline 100..30000 µs")
    if not 1 <= args.count <= 10000:
        parser.error("--count must be between 1 and 10000")
    with tempfile.TemporaryDirectory(dir=BUILD) as scratch:
        dest = Path(scratch)
        capture(args.count, dest, args.control_us, args.deadline_us)
        subprocess.run([sys.executable, ROOT / "host/collect.py", dest, "--deadline-us", str(args.deadline_us)], check=True)
        subprocess.run([sys.executable, ROOT / "host/render.py", dest, "--control-us", str(args.control_us),
                        "--deadline-us", str(args.deadline_us)], check=True)
        out = BUILD / "results"
        out.mkdir(exist_ok=True)
        for path in dest.iterdir():
            path.replace(out / path.name)
        print(f"Comparison saved to {out / 'index.html'}")


if __name__ == "__main__":
    main()
