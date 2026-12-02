#!/bin/zsh
# Plain arms without the real jq: one `codex exec` session per change, no user config.
# These runs were NOT blind: the sessions could still read the operator's notes. See ../README.md.
# Usage: run_plain.sh MODEL EFFORT REPO OUT CHANGE...
# Paths: KIT is this kit's folder (default: the parent of this script's folder).
#        LOGS is where session logs go (default: $KIT/logs; keep it out of any published copy).
MODEL=$1; EFFORT=$2; R=$3; OUT=$4; shift 4
T=${KIT:-${0:A:h:h}}; E=$T/evolution; W=$T/runners; LOGS=${LOGS:-$T/logs}
mkdir -p $LOGS; cd $R || exit 1
for n in "$@"; do
  start=$(date -u +%s)
  sandbox-exec -D HOME=$HOME -D REPO=$R -D LOGS=$LOGS -f $W/nojq.sb codex exec --sandbox danger-full-access --ignore-user-config --ephemeral \
    -m "$MODEL" -c "model_reasoning_effort=\"$EFFORT\"" -C $R "Implement the change request below in this repository. Work until it is complete. Commit your work with git as you go.

$(cat $E/changes/$n.md)

$(cat $W/context.txt)" < /dev/null > $LOGS/$(basename $R)-$n.log 2>&1
  code=$?; end=$(date -u +%s)
  reg=$(python3 $T/judge/score.py $T/hidden/cases.jsonl -- python3 -m jqclone 2>/dev/null | head -1)
  if [ "$n" = "09" ]; then chg=$(python3 $E/hidden/09_api_check.py 2>/dev/null | head -1); else chg=$(python3 $E/evo_score.py $E/hidden/$n.jsonl -- python3 -m jqclone 2>/dev/null | head -1); fi
  echo "{\"change\":\"$n\",\"model\":\"$MODEL\",\"effort\":\"$EFFORT\",\"exit\":$code,\"seconds\":$((end-start)),\"commit\":\"$(git rev-parse --short HEAD)\",\"dirty\":$(git status --porcelain | wc -l | tr -d ' '),\"regression\":${reg:-null},\"change_check\":${chg:-null}}" >> $OUT
done
