#!/bin/sh
# Plain-arm runner.
# Usage: tools/run_plain.sh MODEL EFFORT ARMNAME TASK...
# For each task: fresh clone under runs/ARMNAME/TASK/repo, one sandboxed Codex session on the
# request text, then the scorer. Appends one JSON line per task to runs/results.jsonl.
# Limit for one session: TRIAL_SESSION_TIMEOUT seconds (default 2700).
here=$(cd "$(dirname "$0")" && pwd)
exec python3 -I "$here/run_plain.py" "$@"
