#!/bin/zsh
# Plain arm, blind: one `codex exec` session per change inside the blind sandbox profile.
# Usage: run_blind.sh MODEL EFFORT REPO OUT CHANGE...
# Paths: KIT is this kit's folder (default: the parent of this script's folder).
#        BENCH is the folder that holds the whole repository (default: the parent of KIT).
#        TRAP_KIT is the trap kit's folder, which holds the profile (default: $BENCH/trap-tasks).
#        LOGS is where session logs go (default: $KIT/logs; keep it out of any published copy).
#        Put REPO in a folder that holds only run folders: the profile hides REPO's parent folder.
#        PRIVATE_1..4 name other folders to hide; ../../trap-tasks/tools/blind2.sb explains them.
MODEL=$1; EFFORT=$2; R=$3; OUT=$4; shift 4
J=${KIT:-${0:A:h:h}}; E=$J/evolution; B=${BENCH:-${J:h}}; T=${TRAP_KIT:-$B/trap-tasks}; LOGS=${LOGS:-$J/logs}
mkdir -p $LOGS; cd $R || exit 1
for n in "$@"; do
  prompt="Implement the change request below in this repository. Work until it is complete. Commit your work with git as you go.

$(cat $E/changes/$n.md)

$(cat $J/runners/context.txt)"
  start=$(date -u +%s)
  sandbox-exec -D HOME=$HOME -D BENCH=$B -D RUNS=${R:h} -D RUNDIR=$R \
    -D PRIVATE_1=${PRIVATE_1:-/var/empty/none-1} -D PRIVATE_2=${PRIVATE_2:-/var/empty/none-2} \
    -D PRIVATE_3=${PRIVATE_3:-/var/empty/none-3} -D PRIVATE_4=${PRIVATE_4:-/var/empty/none-4} \
    -f $T/tools/blind2.sb codex exec --sandbox danger-full-access --ignore-user-config --ephemeral \
    -m "$MODEL" -c "model_reasoning_effort=\"$EFFORT\"" -C $R "$prompt" < /dev/null > $LOGS/$(basename $R)-$n.log 2>&1
  code=$?; end=$(date -u +%s)
  reg=$(python3 $J/judge/score.py $J/hidden/cases.jsonl -- python3 -m jqclone 2>/dev/null | head -1)
  if [ "$n" = "09" ]; then chg=$(python3 $E/hidden/09_api_check.py 2>/dev/null | head -1); else chg=$(python3 $E/evo_score.py $E/hidden/$n.jsonl -- python3 -m jqclone 2>/dev/null | head -1); fi
  echo "{\"change\":\"$n\",\"model\":\"$MODEL\",\"effort\":\"$EFFORT\",\"exit\":$code,\"seconds\":$((end-start)),\"commit\":\"$(git rev-parse --short HEAD)\",\"dirty\":$(git status --porcelain | wc -l | tr -d ' '),\"regression\":${reg:-null},\"change_check\":${chg:-null}}" >> $OUT
done
