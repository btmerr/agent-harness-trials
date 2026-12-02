#!/bin/sh
# Verifies each task on the raw upstream trees (not the monorepo), in containers with no network.
#   before: parent commit + the test files of the target commit  -> the new tests must FAIL
#   after : target commit                                         -> the same tests must PASS
# Trees come from `git archive` of the anonymous clones (work/<task>/parent_t and work/<task>/fixed).
# Packages come from the vendored pure-Python folder of the task (installed earlier with network).
# Usage: tools/verify_upstream.sh   (writes verify/upstream-verification.txt)
K=$(cd "$(dirname "$0")/.." && pwd)
out=$K/verify/upstream-verification.txt
: > "$out"
now() { python3 -c 'import time; print(time.time())'; }
run() { # task state pythonpath-rel test-args...
  task=$1; state=$2; pp=$3; shift 3
  tree=$K/work/$task/$state
  log=$K/verify/upstream-$task-$state.log
  s=$(now)
  if [ "$task" = tornado ]; then
    docker run --rm --network none -v "$tree":/src:ro -w /src -e PYTHONDONTWRITEBYTECODE=1 \
      python:3.14-slim-trixie python3 -m tornado.test "$@" > "$log" 2>&1
  else
    "$K/tools/verify_run.sh" "$tree" "$K/monorepo/task-$task/_deps" "$pp" -- -q "$@" > "$log" 2>&1
  fi
  rc=$?
  e=$(now)
  sum=$(grep -E '^(Ran |OK|FAILED \(|=+ .*(passed|failed|error).* =+$|[0-9]+ (passed|failed).* in )' "$log" | tr '\n' ' ')
  printf '%s %s exit=%s seconds=%s :: %s\n' "$task" "$state" "$rc" "$(python3 -c "print(round($e-$s,1))")" "$sum" | tee -a "$out"
}
for state in parent_t fixed; do
  run tornado  $state .   tornado.test.httpserver_test.XHeaderTest
  run sqlglot  $state .   tests/test_build.py "tests/dialects/test_snowflake.py::TestSnowflake::test_snowflake" "tests/dialects/test_snowflake.py::TestSnowflake::test_regexp_functions"
  run black    $state src:. "tests/test_format.py::test_simple_format[type_ignore_parenthesized_expression]"
  run sympy    $state .   sympy/ntheory/tests/test_modular.py
  run pytest   $state src "testing/python/metafunc.py::TestMetafunc::test_parametrize_ids_shared_mark_resolved_once"
  run networkx $state .   networkx/algorithms/tests/test_swap.py
  run click    $state src tests/test_formatting.py tests/test_compat.py
done
