#!/bin/zsh
# The order of the smallest-model runs on 2026-12-01. One thing at a time so times stay valid.
# The strong-model steps waited: the orchestration system's planner used the same Codex allowance.
T=${TRAP_KIT:-${0:A:h:h}}; B=${BENCH:-${T:h}}; RUNS=${RUNS:-${B}-runs/traps}; L=$RUNS/chain3.log
mkdir -p $RUNS
say() { print -r -- "$(date -u +%H:%M:%S) $*" >> $L }
say "restart: review luna over pilot-luna"; $T/tools/review_pass.sh pilot-luna review-luna gpt-5.6-luna medium
say "trap pilot luna run 2"; $T/tools/pilot_traps.sh pilot-luna-2 gpt-5.6-luna medium
say "trap pilot luna run 3"; $T/tools/pilot_traps.sh pilot-luna-3 gpt-5.6-luna medium
say LOCAL_CHAIN3_DONE
