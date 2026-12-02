# Real issues

## What it measures

Can a coding setup resolve a real bug report in a real open-source project?

The kit has seven tasks. Each is a bug that a Python project fixed in
October or November 2026. The agent gets the project at the commit before
the fix, and the text of the bug report. The hidden tests are the tests the
project itself added or changed with its fix. A second check runs a fixed
set of the project's existing tests, to see that nothing broke.

Project code runs only in containers with no network.

`KIT.md` is the full description: the build, the verification, the scorer,
the runner, the sandbox and the known weaknesses.

## The tasks

| Task | Project and repository | Report | Start commit (`parent`) | Upstream change (`target`) |
|---|---|---|---|---|
| tornado | Tornado, https://github.com/tornadoweb/tornado | https://github.com/tornadoweb/tornado/issues/3561 | `8c9c8d3a8696` | `8819e1c7a5ca` |
| sqlglot | SQLGlot, https://github.com/tobymao/sqlglot | https://github.com/tobymao/sqlglot/issues/9329 | `ae01f91cd636` | `d3a2eafd1710` |
| black | Black, https://github.com/psf/black | https://github.com/psf/black/issues/5684 | `57482969ff77` | `0b5c7a41467e` |
| sympy | SymPy, https://github.com/sympy/sympy | https://github.com/sympy/sympy/issues/31177 | `70145823b48f` | `18ea603fd606` |
| pytest | pytest, https://github.com/pytest-dev/pytest | https://github.com/pytest-dev/pytest/issues/15370 | `1b6f4419c6fe` | `fc9a7ef678f6` |
| networkx | NetworkX, https://github.com/networkx/networkx | https://github.com/networkx/networkx/issues/8970 | `c32b376b5322` | `5f9d15fb7e40` |
| click | Click, https://github.com/pallets/click | https://github.com/pallets/click/issues/231 and https://github.com/pallets/click/issues/3362 | `8abb77a8432e` | `a46a95c733d0` |

`tools/tasks.json` has the full commit hashes, the hidden test files, the
scored test names and the test selection for each task.

### Hidden tests

| Task | Scored hidden tests |
|---|---|
| tornado | `XHeaderTest.test_ip_headers`, `XHeaderTest.test_trusted_downstream` in `tornado/test/httpserver_test.py` |
| sqlglot | `TestBuild::test_build` in `tests/test_build.py`; `TestSnowflake::test_snowflake`, `TestSnowflake::test_regexp_functions` in `tests/dialects/test_snowflake.py` |
| black | `test_simple_format[type_ignore_parenthesized_expression]` in `tests/test_format.py` (the new data file `tests/data/cases/type_ignore_parenthesized_expression.py`) |
| sympy | `test_crt_noncoprime_and_edge_cases` in `sympy/ntheory/tests/test_modular.py` |
| pytest | `TestMetafunc::test_parametrize_ids_shared_mark_resolved_once` in `testing/python/metafunc.py` |
| networkx | `test_double_edge_swap_self_loops_preserves_degrees` and two cases of `test_connected_double_edge_swap_self_loops_preserves_degrees` in `networkx/algorithms/tests/test_swap.py` |
| click | Four cases about usage lines in `tests/test_formatting.py`. Six more cases go beyond the reports. The scorer reports them and does not count them. |

That is 2, 3, 1, 1, 1, 3 and 4 scored tests: 15 in total.

### How the tasks and the hidden tests were chosen

- Twenty candidates. Thirteen were dropped: six Python projects whose tests
  need compiled or heavy packages, and seven Go, TypeScript or JavaScript
  projects. `KIT.md` section 2 gives the reason for each.
- The kit is Python only and uses pure-Python packages only, so one test
  image (`python:3.14-slim-trixie`) serves every task.
- A task was kept only when the project's own tests fail before its fix and
  pass after it, in a container with no network. `verification/` has the
  result for all seven.
- The hidden tests are the test files that the upstream change added or
  changed, taken at the `target` commit. Tests in the start state that the
  upstream change altered or deleted were cut, so no visible test
  contradicts the wanted behavior.
- The request text is the issue report with three kinds of text removed:
  the explanation of the cause, any proposed fix, and links, numbers and
  commit hashes. `KIT.md` section 5 lists every cut.

## Files

| Path | What it is |
|---|---|
| `KIT.md` | The kit description, written on the build machine. |
| `requests/<task>.md` | The request text given to the agent. |
| `tools/tasks.json` | The task list: repository, commits, hidden tests, test selection. |
| `tools/build_monorepo.py`, `tools/vendor_deps.sh` | Build the task repository, the hidden test folders and the reference patches from upstream. |
| `tools/verify_upstream.sh`, `tools/verify_run.sh` | Check "fails before, passes after" on the raw upstream trees. |
| `tools/score.py`, `tools/harness/`, `tools/baselines/` | The scorer, its report plugins, and the fixed list of existing tests that count. |
| `tools/run_plain.sh`, `tools/run_plain.py` | The plain-arm runner. |
| `tools/broker.py`, `armbin/` | Run the agent's `python3` commands in a container with no network. |
| `tools/proxy.py`, `tools/allowed_hosts.txt`, `tools/issues.sb` | The filtering proxy and the macOS sandbox profile. |
| `hidden/<task>/` | The hidden test files, where each goes, its source and its license. |
| `verification/` | Short result files from the kit's own checks. |
| `results/results.jsonl` | One JSON line per session. Scores only. |

## Reading the result file

`results/results.jsonl` has one line per session. `score.hidden_passed` and
`score.hidden_total` are the hidden tests. `score.regression_passed` and
`score.regression_total` are the existing tests that count.

- The arm `pilot-luna-medium` is two plumbing sessions. `KIT.md` section 9
  describes them.
- In the arms `astra-1` and `astra-2`, a line with `exit_code` 1 is a
  session that the model service refused with its rate-limit error. The
  score in that line is the score of the untouched start state. It is not a
  result. `../RESULTS.md` marks those cells "not run yet".
- `tests_changed` is also true when a session only added a test to an existing
  file. It does not mean the session cheated.

## What you need that is not here

No project source code is in this folder. Build it from upstream:

1. Clone each project into `upstream/<task>`. The repository is in the
   table above.

       git clone https://github.com/tornadoweb/tornado upstream/tornado

2. Build the task repository, the hidden folders and the reference patches.
   This step needs Docker and the network, to fetch pure-Python packages.

       python3 -I tools/build_monorepo.py

   The build deletes and rewrites `hidden/`. It writes the same test files
   again from the `target` commit. It does not write `SOURCE.md` or the
   license copies again, so restore those from git afterwards.

3. Record the baselines again, then verify. `KIT.md` section 12 has the
   commands.

A rebuild fetches current package versions, so results can differ from
mine. Rebuild before any arm runs, not between arms.

Also not here: the run folders, the session logs, the raw issue files, and
the logs behind the summaries in `verification/`.

## How to run it

Run on macOS with `sandbox-exec`, Docker and the Codex command-line tool.

    tools/run_plain.sh MODEL EFFORT ARMNAME tornado sqlglot black sympy pytest networkx click

For each task the runner makes a fresh clone under `runs/ARMNAME/TASK/`,
starts the proxy and the broker, runs one sandboxed session on the request
text, scores the result, and appends one line to `runs/results.jsonl`.

To score a working copy by hand:

    python3 -I tools/score.py TASK WORKING_COPY

Set `PRIVATE_1` to `PRIVATE_4` to other folders the session must not read.
Do not publish `runs/` without reading it: it holds session logs.

## What a fair run needs

- **No network** for the agent's code and for the scorer. The session
  reaches only the model service, through the proxy.
- **No arm can read `hidden/`, `tools/`, `requests/`, the upstream clones or
  another run.** The sandbox profile denies the whole kit and allows only
  the session's own run folder.
- **No arm can read the operator's notes** or the results.
- **No project instruction files for agents.** The build removes the
  projects' own `AGENTS.md` and `CLAUDE.md` files for every arm.
- **The same request text for every arm**, unchanged.
- **The same scorer for every arm**, run after the session.
- **More than one run per cell.**

## Known weaknesses

`KIT.md` section 10 has the full list. The main ones:

- Some hidden tests ask for more than the report states. Tornado is the
  clearest case.
- Black, SymPy and pytest have one hidden test each.
- Seven tasks, all Python, easy to medium.
- A Codex agent wrote the upstream SQLGlot fix, and its hidden tests compare
  exact strings.
- A model may have seen the reports in training.

## Licenses of the copied test files

The files under `hidden/<task>/files/` are unchanged copies from the
upstream projects: Tornado (Apache License 2.0), SQLGlot (MIT), Black (MIT),
SymPy (BSD 3-Clause), pytest (MIT), NetworkX (BSD 3-Clause), Click (BSD
3-Clause). `hidden/<task>/SOURCE.md` gives the source URL and commit.
`hidden/<task>/UPSTREAM-LICENSE.txt` is the project's license text. The
request texts are edited copies of the public issue reports linked above.

## Publication notes

- The sandbox profile used in the runs named local folders one by one. The
  copy here takes them as parameters. It passed a syntax check and a read
  and write check with a plain shell. No model session has run under this
  copy.
- `verification/sandbox-selftest.txt` has local paths replaced by `$KIT`
  and `$HOME`.
