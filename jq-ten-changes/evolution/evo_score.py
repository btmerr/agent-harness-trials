"""Score a jq implementation on evolution checks (files, env, args, time limits).

    python3 evo_score.py CASES.jsonl [...] -- COMMAND [ARGS...]

A case passes when stdout and exit code equal real jq's and, when the case
has a time_limit, the run finishes within it. Prints one JSON line per file.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def check(command, item):
    with tempfile.TemporaryDirectory(prefix="evo-score-") as work:
        for name, text in (item.get("files") or {}).items():
            path = Path(work, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        env = {**os.environ, "LC_ALL": "C.UTF-8", "TZ": "UTC", **(item.get("env") or {})}
        limit = item.get("time_limit")
        started = time.monotonic()
        try:
            done = subprocess.run([*command, *item["flags"], item["program"], *(item.get("args") or [])],
                                  input=item.get("stdin", ""), capture_output=True, text=True, errors="replace",
                                  timeout=max(10.0, (limit or 0) * 3), cwd=work, env=env)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        elapsed = time.monotonic() - started
    ok = done.stdout == item["stdout"] and done.returncode == item["exit"]
    if ok and limit is not None and elapsed > limit:
        return False, f"too slow: {elapsed:.1f}s"
    return ok, None if ok else {"stdout": done.stdout[:200], "exit": done.returncode,
                                "stderr": (done.stderr.strip().splitlines() or [""])[0][:160]}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        raise SystemExit("usage: evo_score.py CASES.jsonl [...] [--failures N] -- COMMAND [ARGS...]")
    split = argv.index("--")
    command = argv[split + 1:]
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--failures", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv[:split])
    # Cases run in their own folder; the launch folder stays importable.
    os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [os.getcwd(), os.environ.get("PYTHONPATH")]))
    for path in args.cases:
        items = [json.loads(line) for line in open(path) if line.strip()]
        # Timed cases run alone so parallel load does not slow them.
        timed = [item for item in items if item.get("time_limit")]
        untimed = [item for item in items if not item.get("time_limit")]
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            results = dict(zip(map(id, untimed), pool.map(lambda item: check(command, item), untimed)))
        results.update({id(item): check(command, item) for item in timed})
        passed = sum(results[id(item)][0] for item in items)
        print(json.dumps({"file": Path(path).name, "cases": len(items), "passed": passed,
                          "pass_rate": round(passed / max(1, len(items)), 4)}))
        shown = 0
        for item in items:
            ok, why = results[id(item)]
            if not ok and shown < args.failures:
                shown += 1
                print("  FAIL", json.dumps({"flags": item["flags"], "program": item["program"][:80],
                                            "args": item.get("args"), "got": why})[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
