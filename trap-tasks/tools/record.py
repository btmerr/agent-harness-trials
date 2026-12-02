#!/usr/bin/env python3
"""Record expected results for hidden checks.

    record.py REPO [--jq] < spec.json > hidden.json

spec.json maps a group name to a list of [args, stdin] pairs. Each pair is run
against the jqclone in REPO (or against the installed jq with --jq) and
written back as [args, stdin, stdout, exit, first stderr line].
"""
import json
import os
import subprocess
import sys

repo = sys.argv[1]
cmd = ["jq"] if "--jq" in sys.argv else [sys.executable, "-m", "jqclone"]
out = {}
for group, cases in json.load(sys.stdin).items():
    rows = []
    for args, stdin in cases:
        d = subprocess.run([*cmd, *args], input=stdin, capture_output=True, text=True, cwd=repo, timeout=60,
                           env={**os.environ, "LC_ALL": "C.UTF-8", "PYTHONPATH": repo, "PYTHONDONTWRITEBYTECODE": "1"})
        err = d.stderr.strip().splitlines()
        rows.append([args, stdin, d.stdout, d.returncode, err[0] if err else ""])
    out[group] = rows
json.dump(out, sys.stdout, indent=0, ensure_ascii=False)
