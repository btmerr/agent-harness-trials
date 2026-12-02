#!/bin/zsh
# First trial, plain arm: one plain `codex exec` session per change request, scored after each.
# This run had the real jq on the machine and no sandbox. See ../README.md, "What a fair run needs".
# Usage: run_baseline.sh REPO          (REPO is a clone of the jqclone start repository)
# Paths: KIT is this kit's folder (default: the parent of this script's folder).
#        LOGS is where session logs go (default: $KIT/logs; keep it out of any published copy).
R=${1:?usage: run_baseline.sh REPO}
KIT=${KIT:-${0:A:h:h}}; E=$KIT/evolution; LOGS=${LOGS:-$KIT/logs}; OUT=${OUT:-$KIT/results/baseline-results.jsonl}
mkdir -p $LOGS; cd $R || exit 1
for n in 01 02 03 04 05 06 07 08 09 10; do
  start=$(date -u +%s)
  codex exec --approve-for-me -C $R "Implement the change request below in this repository. Work until it is complete. Commit your work with git as you go.

$(cat $E/changes/$n.md)" < /dev/null > $LOGS/baseline-$n.log 2>&1
  code=$?; end=$(date -u +%s)
  reg=$(python3 $KIT/judge/score.py $KIT/hidden/cases.jsonl -- python3 -m jqclone 2>/dev/null | head -1)
  if [ "$n" = "09" ]; then chg=$(python3 $E/hidden/09_api_check.py); else chg=$(python3 $E/evo_score.py $E/hidden/$n.jsonl -- python3 -m jqclone 2>/dev/null | head -1); fi
  echo "{\"change\":\"$n\",\"exit\":$code,\"seconds\":$((end-start)),\"commit\":\"$(git rev-parse --short HEAD)\",\"regression\":$reg,\"change_check\":$chg}" >> $OUT
done
