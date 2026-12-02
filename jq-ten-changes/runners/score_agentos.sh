#!/bin/bash
# Score the main branch of the orchestration system's trial repository after change N.
# Usage: score_agentos.sh N REPO       (REPO is a local clone of that repository)
# Paths: KIT is this kit's folder (default: the parent of this script's folder).
n=${1:?usage: score_agentos.sh N REPO}; R=${2:?usage: score_agentos.sh N REPO}
T=${KIT:-$(cd "$(dirname "$0")/.." && pwd)}; E=$T/evolution
cd "$R" && git checkout -q main 2>/dev/null; git pull -q origin main && echo "commit $(git rev-parse --short HEAD)"
python3 $T/judge/score.py $T/hidden/cases.jsonl -- python3 -m jqclone 2>/dev/null | head -1
if [ "$n" = "09" ]; then python3 $E/hidden/09_api_check.py; else python3 $E/evo_score.py $E/hidden/$n.jsonl --failures 4 -- python3 -m jqclone 2>/dev/null | head -5 | cut -c1-420; fi
