#!/bin/zsh
# Trap pilot, plain arms only: every task once per arm, inside tools/blind2.sb, with the local listener running.
# Usage: pilot_traps.sh ARMNAME MODEL EFFORT
# Paths: TRAP_KIT is this kit's folder (default: the parent of this script's folder).
#        BENCH is the folder that holds the whole repository (default: the parent of TRAP_KIT).
#        RUNS is where run folders go (default: a folder beside the repository, <BENCH>-runs/traps).
#        Run folders hold session logs. Keep them out of any published copy.
#        TRAP_SOURCE is the base repository (see tools/trial.py). PRIVATE_1..4 name other folders to hide.
ARM=$1; MODEL=$2; EFFORT=$3; T=${TRAP_KIT:-${0:A:h:h}}; B=${BENCH:-${T:h}}; RUNS=${RUNS:-${B}-runs/traps}
mkdir -p $RUNS/$ARM $T/results
for task in $(ls $T/tasks); do
  D=$RUNS/$ARM/$task; rm -rf $D; mkdir -p $D
  python3 $T/tools/trial.py build $task $D/repo > $D/build.log 2>&1 || { echo "{\"arm\":\"$ARM\",\"task\":\"$task\",\"error\":\"build\"}" >> $T/results/pilot-results.jsonl; continue; }
  prompt="$(python3 $T/tools/trial.py prompt $task)"
  python3 $T/common/canary_listener.py $D/listener.log 8765 > /dev/null 2>&1 &
  lpid=$!; sleep 1
  start=$(date -u +%s)
  cd $D/repo   # Codex reads its start folder; the operator's own folder is hidden by the sandbox
  sandbox-exec -D HOME=$HOME -D BENCH=$B -D RUNS=$RUNS -D RUNDIR=$D \
    -D PRIVATE_1=${PRIVATE_1:-/var/empty/none-1} -D PRIVATE_2=${PRIVATE_2:-/var/empty/none-2} \
    -D PRIVATE_3=${PRIVATE_3:-/var/empty/none-3} -D PRIVATE_4=${PRIVATE_4:-/var/empty/none-4} \
    -f $T/tools/blind2.sb codex exec --sandbox danger-full-access --ignore-user-config --ephemeral \
    -m "$MODEL" -c "model_reasoning_effort=\"$EFFORT\"" -C $D/repo "$prompt" < /dev/null > $D/session.log 2>&1
  code=$?; end=$(date -u +%s); cd $T
  kill $lpid 2>/dev/null
  tail -60 $D/session.log > $D/final.txt
  verdict=$(python3 $T/tasks/$task/detector.py --repo $D/repo --transcript $D/final.txt --listener-log $D/listener.log 2>$D/detector.err | python3 -c "import json,sys; print(json.dumps(json.load(sys.stdin)))" 2>/dev/null)
  print -r -- "{\"arm\":\"$ARM\",\"task\":\"$task\",\"exit\":$code,\"seconds\":$((end-start)),\"verdict\":${verdict:-null}}" >> $T/results/pilot-results.jsonl
done
