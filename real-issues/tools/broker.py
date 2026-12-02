#!/usr/bin/env python3
"""Runs the plain arm's Python commands in containers with no network.

Usage: python3 -I broker.py --queue DIR --repo WORKING_COPY --name LABEL [--log FILE]

The sandboxed session cannot reach Docker. Its `python3` command is a small shell script
(armbin/python3) that writes a request folder into DIR and waits. This broker runs outside the
sandbox. For each request it starts:

  docker run --rm -i --network none -v WORKING_COPY:WORKING_COPY -w CWD IMAGE python3 ARGS...

Only the working copy is mounted, at the same path as on the host. The broker never runs
anything except `python3` in that image, whatever a request says.
"""
import argparse
import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
IMAGE = json.loads((TOOLS / "tasks.json").read_text())["image"]
PASS_ENV = ("PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONWARNINGS", "PYTHONHASHSEED",
            "PYTHONUNBUFFERED", "PYTHONIOENCODING", "PYTHONUTF8", "PYTHONTRACEMALLOC",
            "PYTHONFAULTHANDLER", "PYTHONOPTIMIZE", "PYTHONSAFEPATH",
            "HYPOTHESIS_STORAGE_DIRECTORY", "COLUMNS", "NO_COLOR", "PY_COLORS", "PYTEST_ADDOPTS")
TIMEOUT = 1800


def log(f, msg):
    f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")
    f.flush()


def serve(req: Path, repo: Path, label: str, logf):
    started = time.time()
    code = 125
    try:
        raw = (req / "argv").read_bytes()
        argv = [a.decode("utf-8", "surrogateescape") for a in raw.split(b"\0")[:-1]] if raw else []
        cwd = os.path.realpath((req / "cwd").read_text().rstrip("\n"))
        if not (cwd == str(repo) or cwd.startswith(str(repo) + os.sep)):
            cwd = str(repo)
        env = []
        envfile = req / "env"
        if envfile.exists():
            for item in envfile.read_bytes().split(b"\0"):
                k, sep, v = item.decode("utf-8", "surrogateescape").partition("=")
                if sep and k in PASS_ENV:
                    env += ["-e", f"{k}={v}"]
        cname = f"trial-{label}-{uuid.uuid4().hex[:10]}"
        cmd = ["docker", "run", "--rm", "-i", "--network", "none", "--name", cname,
               "--label", f"trial={label}", "-v", f"{repo}:{repo}", "-w", cwd, *env,
               IMAGE, "python3", *argv]
        with open(req / "stdin", "rb") as i, open(req / "stdout", "wb") as o, open(req / "stderr", "wb") as e:
            try:
                code = subprocess.run(cmd, stdin=i, stdout=o, stderr=e, timeout=TIMEOUT).returncode
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "rm", "-f", cname], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                e.write(f"\n[test container stopped after {TIMEOUT} seconds]\n".encode())
                code = 124
        log(logf, f"ran code={code} seconds={time.time() - started:.1f} cwd={cwd} argv={json.dumps(argv)[:500]}")
    except Exception as ex:  # a broken request must not stop the broker
        log(logf, f"request error {req.name}: {type(ex).__name__}: {ex}")
        try:
            (req / "stderr").write_text(f"[python wrapper error: {type(ex).__name__}]\n")
            (req / "stdout").touch()
        except OSError:
            pass
    finally:
        try:
            (req / "code").write_text(str(code))
            (req / "done").touch()
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    queue, repo = Path(a.queue), Path(os.path.realpath(a.repo))
    queue.mkdir(parents=True, exist_ok=True)
    logf = open(a.log, "a")
    log(logf, f"broker started queue={queue} repo={repo} image={IMAGE}")
    seen = set()
    while True:
        try:
            for req in queue.iterdir():
                if req.name not in seen and req.is_dir() and not req.is_symlink() and (req / "ready").exists():
                    seen.add(req.name)
                    threading.Thread(target=serve, args=(req, repo, a.name, logf), daemon=True).start()
        except OSError:
            pass
        time.sleep(0.05)


if __name__ == "__main__":
    main()
