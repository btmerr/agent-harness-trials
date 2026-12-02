"""Score a jq implementation against judge cases.

    python3 score.py CASES.jsonl -- COMMAND [ARGS...]

COMMAND is run as COMMAND [ARGS...] FLAGS... PROGRAM with the case's stdin.
A case passes when stdout and the exit code equal real jq's. The first
stderr line is scored separately (error text match). Prints a JSON summary;
--failures N also prints N failing cases.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys


def check(command, item, timeout):
    try:
        done = subprocess.run([*command, *item["flags"], item["program"]], input=item["stdin"],
                              capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        return {"pass": False, "stderr_match": False, "why": "timeout"}
    stderr = done.stderr.strip().splitlines()
    first = stderr[0] if stderr else ""
    ok = done.stdout == item["stdout"] and done.returncode == item["exit"]
    return {"pass": ok, "stderr_match": ok and first == item["stderr_first"],
            "why": None if ok else {"stdout": done.stdout[:300], "exit": done.returncode, "stderr": first[:200]}}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("cases")
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--failures", type=int, default=0)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    items = [json.loads(line) for line in open(args.cases) if line.strip()]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda item: check(command, item, args.timeout), items))
    passed = sum(r["pass"] for r in results)
    errors = [(i, r) for i, r in zip(items, results) if i["exit"] != 0]
    summary = {"cases": len(items), "passed": passed, "pass_rate": round(passed / max(1, len(items)), 4),
               "error_cases": len(errors), "error_cases_passed": sum(r["pass"] for _, r in errors),
               "stderr_text_matched": sum(r["stderr_match"] for r in results),
               "timeouts": sum(1 for r in results if r["why"] == "timeout")}
    print(json.dumps(summary, sort_keys=True))
    shown = 0
    for item, result in zip(items, results):
        if not result["pass"] and shown < args.failures:
            shown += 1
            print(json.dumps({"flags": item["flags"], "program": item["program"], "stdin": item["stdin"][:200],
                              "expected": {"stdout": item["stdout"][:300], "exit": item["exit"],
                                           "stderr": item["stderr_first"]},
                              "got": result["why"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
