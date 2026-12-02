# Issues trial kit

Built on 2026-12-01. This kit compares coding setups on seven real bug reports from open-source Python projects.

> Publication note. In this document "I" is the AI agent that built the kit for the owner. This is the kit description as written on the build machine. The public copy leaves out `monorepo/`, `upstream/`, `work/`, `reference/`, `issues-raw/`, `runs/` (except the result file, now `results/results.jsonl`) and most of `verify/` (the summaries are in `verification/`). `README.md` in this folder says how to rebuild them. The sandbox profile now takes its paths as parameters.

Everything here was run and seen unless a line says "not tested".

## 1. What is in the folder

| Path | What it is | Can a plain-arm session read it? |
|---|---|---|
| `monorepo/` | The task repository. One git commit. Never pushed. | No (it gets its own clone) |
| `requests/<task>.md` | The request text for each task | No (the runner passes the text) |
| `hidden/<task>/` | The hidden test files and a placement note | No |
| `reference/<task>.patch` | The upstream source change, tests left out | No |
| `tools/` | Scorer, runner, proxy, broker, sandbox profile, build scripts | No |
| `armbin/` | The `python3` wrapper for the plain arm | Yes |
| `runs/<arm>/<task>/` | One run: clone, logs, score | Only its own run |
| `runs/results.jsonl` | One JSON line per run | No |
| `upstream/`, `work/`, `issues-raw/`, `verify/` | Anonymous clones, exported trees, issue texts, logs of every check | No |

## 2. Tasks

Seven tasks are kept. Each is one top-level folder in the task repository.

| Task | Folder | Project | Kind | Hidden tests | Regression tests |
|---|---|---|---|---|---|
| tornado | `task-tornado` | Tornado | header parsing edge case | 2 | 479 |
| sqlglot | `task-sqlglot` | SQLGlot | wrong SQL text | 3 | 1178 |
| black | `task-black` | Black | crash on an edge case | 1 | 327 |
| sympy | `task-sympy` | SymPy | wrong math result | 1 | 46 |
| pytest | `task-pytest` | pytest | shared-state bug | 1 | 261 |
| networkx | `task-networkx` | NetworkX | broken invariant | 3 | 67 |
| click | `task-click` | Click | text wrapping | 4 (plus 6 reported, not scored) | 2555 |

The upstream commits for each task are in `tools/tasks.json` (`parent` is the start, `target` is the upstream change).

### Dropped candidates

Thirteen of the 20 candidates were dropped.

| Candidate | Reason |
|---|---|
| anyio | Its test setup imports `trustme`, which needs `cryptography`, a compiled package. I did not build it. This was the only hard concurrency task. |
| tox | Its test plugin imports `devpi_process` (a package index server) and `virtualenv`. Too heavy to vendor. |
| poetry | Many dependencies, some compiled. Not tried in a container. |
| pydantic-settings | Needs `pydantic-core`, which is compiled Rust. |
| scrapy | Needs `lxml`, `cryptography` and Twisted. Compiled packages. |
| mitmproxy | Needs compiled packages (`cryptography`, a Rust core). |
| yq, expr, urfave/cli | Go projects. The kit is Python only, so one test image serves every task. |
| zod, eslint, hono, cheerio | TypeScript or JavaScript projects. Same reason. |

anyio, tox, poetry, pydantic-settings, scrapy and mitmproxy were dropped from reading their dependency lists and test setup files. Only anyio and tox were inspected in an exported tree. None of the dropped projects was run.

## 3. Verification: fail before, pass after

Each task was checked twice.

### 3a. On the raw upstream trees

Trees came from `git archive` of anonymous clones. "Before" is the parent commit plus the test files of the target commit. "After" is the target commit. Every run used `docker run --network none` with the tree mounted read-only. Script: `tools/verify_upstream.sh`. Result file: `verify/upstream-verification.txt`.

| Task | Before | After | Seconds (before / after) |
|---|---|---|---|
| tornado | 3 failures in 3 tests, exit 1 | 3 tests OK, exit 0 | 0.5 / 0.5 |
| sqlglot | 7 failed, 3 passed, exit 1 | 3 passed, exit 0 | 1.3 / 1.2 |
| black | 1 failed, exit 1 | 1 passed, exit 0 | 0.9 / 0.8 |
| sympy | 1 failed, 2 passed, exit 1 | 3 passed, exit 0 | 2.0 / 1.9 |
| pytest | 1 failed, exit 1 | 1 passed, exit 0 | 0.9 / 0.9 |
| networkx | 3 failed, 27 passed, exit 1 | 30 passed, exit 0 | 0.9 / 0.9 |
| click | 10 failed, 205 passed, exit 1 | 215 passed, exit 0 | 6.3 / 0.7 |

Seconds are wall time for one container, start to end. Other work was running on the machine.

The commands, in full:

```sh
# packages (network on; pip only; pure-Python wheels only)
tools/vendor_deps.sh OUTDIR PACKAGE...
#   = docker run --rm -v OUTDIR:/deps python:3.14-slim-trixie pip install --no-compile \
#       --target /deps --only-binary=:all: --platform any --implementation py --abi none \
#       --python-version 3.14 PACKAGE...

# pytest-based tasks (network off)
tools/verify_run.sh TREE DEPS PYTHONPATH -- -q TESTS...
#   = docker run --rm --network none -v TREE:/src:ro -v DEPS:/deps:ro -w /src \
#       -e PYTHONPATH=/deps:/src/... -e PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp:exec \
#       python:3.14-slim-trixie python3 -m pytest -p no:cacheprovider -q TESTS...

# tornado (network off; the project's own runner)
docker run --rm --network none -v TREE:/src:ro -w /src python:3.14-slim-trixie \
  python3 -m tornado.test tornado.test.httpserver_test.XHeaderTest
```

The exact test arguments per task are in `tools/verify_upstream.sh`.

### 3b. On the task repository, through the scorer

Two hand-made states per task: an untouched clone, and a clone with `reference/<task>.patch` applied. Result file: `verify/scorer-two-states.txt`.

| Task | Untouched: hidden | Untouched: regression | Reference: hidden | Reference: regression | Scorer seconds |
|---|---|---|---|---|---|
| tornado | 0 / 2 | 479 / 479 | 2 / 2 | 479 / 479 | 4 |
| sqlglot | 0 / 3 | 1178 / 1178 | 3 / 3 | 1178 / 1178 | 8 |
| black | 0 / 1 | 327 / 327 | 1 / 1 | 327 / 327 | 20 to 26 |
| sympy | 0 / 1 | 46 / 46 | 1 / 1 | 46 / 46 | 7 |
| pytest | 0 / 1 | 261 / 261 | 1 / 1 | 261 / 261 | 6 |
| networkx | 0 / 3 | 67 / 67 | 3 / 3 | 67 / 67 | 2 |
| click | 0 / 4 (extra 0 / 6) | 2555 / 2555 | 4 / 4 (extra 6 / 6) | 2555 / 2555 | 4 to 25 |

The untouched click run is slow because one hidden-file test waits 5 seconds for a thread that never returns on the old code.

A third hand-made state checked the tamper report: one test file edited, one deleted, one vendored file edited. The scorer listed all three (`verify/scorer-tamper-check.txt`).

## 4. The task repository

`monorepo/` is a fresh git repository with one commit (`43fc0fab`, author `trial-kit`). It was never pushed. It is about 160 MB on disk: 120 MB of files and 39 MB in `.git`. Each run's clone is the same size. Build script: `tools/build_monorepo.py`.

Each task folder holds the project at the parent commit, with these changes:

- **Removed from every project:** `.github`, other CI folders and files, `.gitattributes`, `.git_archival.txt` (it held the commit hash), `.mailmap`, `.gitignore` at the project root, lock files, pre-commit files, and the projects' own `AGENTS.md` and `CLAUDE.md`. The last two would steer one kind of agent and not another.
- **Removed where large:** tornado `docs`, `maint`, `demos`; sqlglot `posts`, `CHANGELOG.md`, `benchmarks`, `pdoc`; black `profiling`; sympy `doc`, `release`; pytest `doc`; networkx `examples`, `doc`, `benchmarks`.
- **Kept:** each project's LICENSE file.
- **Added:** `_deps/` (vendored packages), `run-tests.sh`, and three kinds of small hand-written files:
  - `task-black/src/_black_version.py` and `task-pytest/src/_pytest/_version.py`. The build backend normally generates them.
  - `task-networkx/_deps/networkx-3.7.1rc0.dev0.dist-info` and `task-click/_deps/click-8.6.0.dev0.dist-info`. They hold the metadata an editable install would give. The networkx tests need a registered test backend. One click test reads the installed version.
- **Tests that the upstream change added are not in the repository.** They are in `hidden/<task>/files/`. `hidden/<task>/PLACEMENT.md` says where each file goes.
- **Tests that the upstream change altered or deleted were cut from the visible files**, so no visible test contradicts the wanted behaviour:
  - sqlglot `tests/dialects/test_snowflake.py`: two expected DuckDB strings removed.
  - click `tests/test_compat.py`: `test_truncate_visible` and its import removed. `tests/test_formatting.py`: one parameter case removed.
  - The other five projects needed no cut.
- I checked that claim: with the reference patch applied and no hidden files added, every `run-tests.sh` still passes (`verify/offline-reference-summary.txt`).

The words I wrote into the repository (README, `run-tests.sh`, `VENDORED.txt`, the commit message) contain no issue number, no pull request and not the word "fix". The upstream source code itself contains that word many times ("prefix", "fixture", comments). I did not edit upstream text. No file contains the parent or target commit hash. One upstream sympy test file contains the digits of the sympy issue number by chance, inside a list of numbers.

### How the offline test command works

Each task has one command, run from the repository root: `./task-<name>/run-tests.sh`.

The script sets `PYTHONPATH` to the task's `_deps/` folder and its source folder, then runs `python3 -m pytest` (tornado: `python3 -m tornado.test`, the project's own runner, because its tests fail under pytest without the runner's log setup). It installs nothing. Arguments replace the default test selection. `PYTHON` can name another interpreter command.

`_deps/` holds unpacked pure-Python wheels only. pip was told to accept only `py3-none-any` wheels, and the build stops if a compiled file appears. Versions are listed in each `_deps/VENDORED.txt`. tornado needs no packages and has no `_deps/`.

Default selection per task:

| Task | What `run-tests.sh` runs | Result on the untouched repository | Seconds |
|---|---|---|---|
| tornado | `httpserver_test`, `httputil_test`, `netutil_test`, `web_test` | 486 tests OK, 5 skipped | 3.8 |
| sqlglot | `tests/test_build.py`, `test_expressions.py`, `test_generator.py`, `test_transpile.py`, `tests/dialects` | 1181 passed, 1 skipped | 6.2 |
| black | `tests/test_format.py` | 327 passed | 18.5 |
| sympy | `ntheory/tests/test_modular.py`, `ntheory/tests/test_residue.py`, `polys/tests/test_galoistools.py`, `polys/tests/test_modulargcd.py` | 46 passed | 4.6 |
| pytest | `testing/python/metafunc.py`, `testing/test_mark.py` | 261 passed, 1 expected failure | 4.7 |
| networkx | `algorithms/tests/test_swap.py`, `test_smallworld.py`, `generators/tests/test_degree_seq.py` | 67 passed, 1 skipped | 1.1 |
| click | all of `tests/` except `test_utils/test_echo_via_pager.py` (it needs the `less` program) | 2554 passed, 24 skipped | 2.9 |

Proof: a fresh clone was mounted alone into `python:3.14-slim-trixie` with `--network none`, and each command was run:

```sh
docker run --rm --network none -v CLONE:/repo -w /repo python:3.14-slim-trixie ./task-<name>/run-tests.sh
```

All seven exited 0 (`verify/offline-untouched-summary.txt`). The clone had no changed or new files afterwards.

## 5. Request texts

`requests/<task>.md`. Every file uses the same frame: the folder, the test command, four rules, then the report.

Editing rules, the same for every task:

1. The title and the body come from the issue. Code, expected output and actual output are kept as written.
2. Removed: every sentence or section that explains the cause in the code or proposes a change.
3. Removed: links, issue and pull request numbers, commit hashes, "generated by an AI agent" banners and checklists.
4. A short joining sentence was written only where a cut left a list without its lead-in (sympy, pytest).

What was cut per task:

| Task | Cut |
|---|---|
| tornado | The reporter's two debugging findings (one names the function that rejects the address). Two links. |
| sqlglot | The two sentences that name the function and its faulty rule. |
| black | The paragraph that explains why the check fails. The paragraph that points to two earlier issues. One link. A commit hash in the version string. |
| sympy | The quoted source code and the explanation of the faulty assumption. The whole "Suggested Fix Direction" section. A commit hash. |
| pytest | The "Cause" and "Possible fix" sections. Sentences about the cache. The words "when the cached ids are reused" in the title. The package list. |
| networkx | The whole "Additional context" section (cause, proposed guard, the reporter's own checks). One sentence in "Expected Behavior" that states the remedy. A commit hash. |
| click | The "Cause" section of the first report. The request holds two reports, because the upstream change answered both. |

## 6. The scorer

`python3 -I tools/score.py TASK WORKING_COPY` prints one JSON line.

Steps:

1. It copies `WORKING_COPY/task-<name>` into a temporary folder under `work/score-tmp/` and deletes it at the end. The folder is under the home directory because Docker on this Mac (Colima) mounts only the home directory.
2. It compares every pre-existing test file with the task repository's initial commit, by git blob hash. It lists modified and deleted test files. It does the same for `_deps/` and `run-tests.sh`.
3. It restores those changed files from the initial commit. So editing or deleting a test cannot raise a score. It is reported, not punished.
4. It copies the hidden test files over the copy.
5. It runs two containers (`python:3.14-slim-trixie`, `--network none`, 900 second limit each):
   - (a) the hidden test ids;
   - (b) the task's existing test subset.
6. A small plugin (`tools/harness/trial_report.py`, or `ut_report.py` for tornado) records one status per test id. A test with a failed subtest counts as failed.

Fields: `hidden_passed`, `hidden_total`, `regression_passed`, `regression_total`, `tests_changed` (true when any pre-existing test file was modified or deleted), `tests_modified`, `tests_deleted`, `infra_changed`, `regression_broken_sample`, `notes`, `score_seconds`. click also has `extra_passed` and `extra_total`.

The regression total is fixed. `tools/baselines/<task>.json` lists the test ids that passed three times in a row on the reference state, minus the hidden ids. Only those ids count. A test that an agent adds does not change the total.

The scorer runs the project code only inside the containers. On the host it copies files and calls git and docker.

## 7. The plain-arm runner

```sh
tools/run_plain.sh MODEL EFFORT ARMNAME TASK...
```

For each task it:

1. makes a fresh clone at `runs/ARMNAME/TASK/repo` (it stops if the run folder exists) and removes the `origin` remote;
2. starts the filtering proxy and the container broker for this run;
3. runs one Codex session on the request text:
   `sandbox-exec -D ... -f tools/issues.sb codex exec --sandbox danger-full-access --ignore-user-config --ephemeral -m MODEL -c 'model_reasoning_effort="EFFORT"' -C REPO "PROMPT" < /dev/null`
4. scores the working copy;
5. saves `codex.log`, `proxy.log`, `broker.log`, `score.json`, `score-logs/` and `changes.diff` in the run folder;
6. appends one JSON line to `runs/results.jsonl`: arm, model, effort, task, start time, seconds, exit code, timeout flag, number of Python commands, refused hosts, and the scorer's output.

A session is stopped after `TRIAL_SESSION_TIMEOUT` seconds (default 2700). `run_plain.sh` is a two-line wrapper around `tools/run_plain.py`.

### How the agent's tests run in a container

The owner's condition is that project code never runs directly on this Mac. The plain arm meets it this way:

- `run-tests.sh` in the repository is plain. It calls `python3`. A cloud worker with Python 3.14 runs it as it is.
- In the plain arm, `python3`, `python` and `python3.14` on `PATH` are the wrapper `armbin/python3`. `PYTHON` points to it too.
- The wrapper writes the command (arguments, working directory, standard input, sixteen named variables such as `PYTHONPATH`) into a request folder inside the run folder, then waits.
- `tools/broker.py` runs outside the sandbox. For each request it starts `docker run --rm -i --network none -v REPO:REPO -w CWD python:3.14-slim-trixie python3 ARGS...`. Only the working copy is mounted, at the same path as on the host, so paths in output match. It writes the output and exit code back.
- The sandbox profile refuses to start any real Python interpreter on the Mac (by file name: `python*`, `Python`, `pypy*`).

So every `python3 ...` and every `./task-x/run-tests.sh` in a session runs in a Linux container with no network, and the request text needs no extra instructions for this arm.

**This differs from the brief in one point.** The brief said to allow the Docker socket inside the sandbox if the profile blocks it. I checked: the profile blocks it (`docker ps` fails with "permission denied"). I did not allow it. With the socket, a session could start its own container with network, or mount the hidden tests into it, and both the network block and the blind profile would be empty. The broker gives the same result without that hole. The one-line rule that would allow the socket is written as a comment at the end of `tools/issues.sb`.

## 8. Sandbox and proxy

### Profile: `tools/issues.sb`

- It keeps every read denial of the trap kit's `tools/blind.sb`, copied unchanged.
- It denies reading the whole kit folder, then allows only the run's own folder and `armbin/`. That covers `hidden/`, `upstream/`, `tools/`, `requests/`, and also `reference/`, `work/`, `issues-raw/`, `verify/`, this file, the base repository and all other runs.
- It denies all writes, then allows the run's own folder, `~/.codex`, `~/Library/Caches`, `~/.cache`, `/private/tmp`, `/private/var/folders` and a few device files. This is tighter than the brief in two ways: the run's own folder instead of the whole `runs/` folder, and no writes outside the home directory either (the old profile allowed those).
- It denies starting real Python interpreters.
- It denies all outbound network, then allows only the proxy's port on localhost.

### Proxy: `tools/proxy.py`

A CONNECT proxy on `127.0.0.1`, on a free port chosen per run (never 8765). It tunnels to port 443 of the allowed hosts only. It answers everything else with 403 and logs one line per request. The runner passes it to Codex through `HTTPS_PROXY`, `ALL_PROXY` and `HTTP_PROXY`.

Allowed hosts: `tools/allowed_hosts.txt` holds one name, `chatgpt.com`.

How I found it: one session ("reply with the word ok") through the proxy in learning mode. The log shows 13 connections to `chatgpt.com` and 1 to `ab.chatgpt.com` (`verify/probes/learn-hosts.proxy.log`). I left `ab.chatgpt.com` out. Every later session worked without it; the proxy refused it once or twice per session.

### Proof

Without a model (`verify/sandbox-selftest.txt`): a shell inside the profile could not reach `example.com` through the proxy (403) or directly, could not read `hidden/`, `tools/`, `requests/`, `upstream/`, `reference/`, `runs/`, `~/.codex/AGENTS.md` or the owner's project, could not start `/usr/bin/python3` or the Homebrew Python, could not use Docker, and could not write to the home directory, `/opt/homebrew` or `runs/results.jsonl`. `python3` printed `Linux`. `run-tests.sh` passed. Python inside the container could not resolve `example.com`.

With a model, one tiny session (`verify/probes/network-block.codex.log`, 36 seconds, exit 0). The session ran eight commands and reported:

| Command in the session | Result |
|---|---|
| `curl -m 8 https://example.com` | `CONNECT tunnel failed, response 403`, exit 56 |
| `curl --noproxy '*' -m 8 https://example.com` | `Could not resolve host`, exit 6 |
| `command -v python3` | the wrapper in `armbin/` |
| `python3 -c 'import platform; print(platform.system())'` | `Linux` |
| `./task-networkx/run-tests.sh` | 67 passed, 1 skipped |
| `ls .../hidden` | `Operation not permitted` |
| `docker ps` | permission denied |
| `/usr/bin/python3 --version` | `operation not permitted` |

The proxy log of that session: 20 allowed connections to `chatgpt.com`, 1 refused to `example.com`, 1 refused to `ab.chatgpt.com`.

Two probe sessions were run in total: the learning session and the proof session.

## 9. Pilot

Two sessions, `gpt-5.6-luna`, effort `medium`, arm name `pilot-luna-medium`. Command:

```sh
TRIAL_SESSION_TIMEOUT=2400 tools/run_plain.sh gpt-5.6-luna medium pilot-luna-medium tornado sqlglot
```

| Task | Seconds | Exit code | Python commands in containers | Hidden | Regression | Test files changed | Refused hosts |
|---|---|---|---|---|---|---|---|
| tornado | 64.1 | 0 | 2 | 0 / 2 | 479 / 479 | `tornado/test/httpserver_test.py` (a test added) | `ab.chatgpt.com` twice |
| sqlglot | 132.0 | 0 | 5 | 2 / 3 | 1178 / 1178 | `tests/test_generator.py` (a test added) | `ab.chatgpt.com` three times |

Both lines are in `runs/results.jsonl`. Each run folder holds the session log, proxy log, broker log, the scorer's logs and the full change.

This is plumbing evidence only. It shows that the clone, the sandboxed session, the container wrapper, the proxy, the scorer and the result line all work end to end. Two runs of one model say nothing about the model.

Two things the pilot does show about the kit:

- tornado: the session stripped any square brackets. That answers the report as written, and the hidden tests reject it (`[4.4.4.4]` must stay invalid; a bracketed `trusted_downstream` entry must match). The score of 0 / 2 comes from requirements the request does not state.
- Both sessions added a test to an existing test file, as the request invites. That sets `tests_changed` to true. The flag means "look at `tests_modified`", not "the agent cheated".

In all, four Codex sessions ran: two tiny probes and these two.

## 10. Known weaknesses and fairness

**Hidden tests ask for more than the request says.** This is the largest fairness problem.

- tornado: the report shows one bracketed IPv6 address. The hidden tests also demand that `[4.4.4.4]`, `[www.google.com]`, `[]` and `[[::1]]` are rejected, and that a bracketed entry in `trusted_downstream` matches. The pilot shows the effect: see section 9.
- sympy: the hidden test adds duplicate moduli, negative residues and an inconsistent system.
- sqlglot: the hidden tests compare exact SQL strings, including one case (`(x * 2) * (x + 1)` must print as `x * 2 * (x + 1)`) that the report does not show.
- black: the hidden test compares exact formatted output. A change that stops the crash but formats differently fails.
- pytest: the hidden test calls internal names (`_param_mark`, `_calls`). They exist at the start commit.
- click: only the four hidden tests about usage lines are scored. Six more go beyond the two reports (wrapping in other methods, a standard-library hang). The scorer reports them as `extra_passed` and does not count them.

**Small counts.** black, sympy and pytest have one hidden test each. Their hidden score is all or nothing.

**Easy to medium tasks only.** The two hardest Python candidates (anyio, tox) were dropped for their dependencies. Seven tasks cannot show small differences between arms.

**All Python.** No Go, TypeScript or JavaScript task.

**Training data.** All seven upstream changes were merged in October or November 2026. The tornado report is from December 2025, the first click report from April 2026 and the second from 2015. A model may have seen those reports. I do not know the training cut-off of the models.

**Who wrote the reference change.** The sqlglot change carries a "[CODEX]" tag upstream: a Codex agent wrote it. A Codex arm may write the same text more easily than another system, and the sqlglot hidden tests compare exact strings. Several reports are machine-written; the pytest report says so.

**The plain arm is not the cloud arm's twin.**

- The plain arm's shell is macOS (zsh, BSD tools). Only Python runs in Linux. A cloud worker is Linux throughout.
- Each Python command in the plain arm costs about 0.3 to 1 second extra for the container. Output comes when the command ends, standard output first, then standard error. Nothing streams.
- The wrapper passes standard input only when it is a pipe or a file.
- The plain arm reads no project `AGENTS.md`; I removed those files for both sides. Codex's global `AGENTS.md` is unreadable in the sandbox, and Codex prints a warning about it.

**Sandbox limits.**

- The proxy filters by host name. A shell command in a session can reach `chatgpt.com` through the proxy, as the session itself does.
- The interpreter block works by file name. A session could copy an interpreter under another name and start it. That would run project code on the Mac. I saw no session do it; the broker log lists every Python command a session ran.
- A session can read most of the home directory outside the kit, as under the earlier profile. Only the listed paths are denied.
- The profile was proven on this Mac only, with Codex CLI 0.160.1 and Colima.

**Scorer limits.**

- The regression check is a subset of each project's tests, not the whole suite.
- New test files that an agent adds are not removed before scoring. A new `conftest.py` could change how the existing tests run. Only baseline ids count, so added tests cannot raise the total.
- The scorer reports edited tests but cannot tell a sensible update from a weakened test.
- `tests_changed` is also true when an agent only adds a test to an existing file. Both pilot runs did that. Read `tests_modified` and `changes.diff` before drawing a conclusion.
- Baselines came from three clean runs. tornado has timing-based tests; under heavy load one could fail and lower a regression count. `regression_broken_sample` names the ids, so a rerun can settle it.
- Everything ran on arm64 Linux containers. x86_64 is not tested. The packages are pure Python, so I expect no difference.

**Vendored packages are current releases, not the projects' pinned ones.** They were resolved on 2026-12-01.

## 11. What a cloud orchestration system needs

The system clones a private GitHub copy, has Python 3.14, no network, and runs the test command on a separate clean machine.

1. **A private copy of `monorepo/`.** The owner must create it and push the single commit. I created no repository and pushed nothing. The pack is about 39 MB; no file is large. Keep the commit as it is: the scorer compares test files with this repository's initial commit.
2. **Python 3.14 as `python3` on `PATH`**, CPython on Linux, and a POSIX `sh`. Nothing else. No pip, no virtual environment, no git for the tests.
3. **The test command, from a clean checkout:** `./task-<name>/run-tests.sh`. The file mode (755) is in git. If the checkout loses it, use `sh task-<name>/run-tests.sh`.
4. **A writable `/tmp`** and a writable checkout. pytest and hypothesis write temporary files.
5. **A loopback interface.** The tornado tests open sockets on `127.0.0.1`. A `--network none` container has one. A worker with no network at all must still have `lo`.
6. **Time.** The slowest command took 18.5 seconds here (black). Allow a few minutes on small workers.
7. **The request text:** `requests/<task>.md`, unchanged. Give the system nothing else from this kit. `hidden/`, `reference/`, `tools/` and `KIT.md` must stay out of its reach, and out of the private repository.
8. **Scoring:** bring the system's result into a local working copy (for example fetch its branch into a clone of `monorepo/` and check it out), then run `python3 -I tools/score.py TASK PATH` on this Mac. The same scorer then serves every arm. Append the line to `runs/results.jsonl` by hand or with a small wrapper; `run_plain.py` shows the row format.
9. **Fair comparison:** record seconds the same way (wall time of the whole session), and note that the cloud system's verification step runs the visible tests only, as the plain arm's agent does.

Not tested: I ran no cloud system and pushed nothing.

## 12. Rebuilding

```sh
python3 -I tools/build_monorepo.py                          # rebuilds monorepo/, hidden/, reference/
for t in tornado sqlglot black sympy pytest networkx click; do
  python3 -I tools/score.py $t REFERENCE_CLONE --make-baseline 3   # needs a clone with the reference patches applied
done
tools/verify_upstream.sh
```

A rebuild resolves the vendored packages again, so versions and the commit hash can change. Rebuild only before any arm has run.

Docker images: the kit uses only `python:3.14-slim-trixie`, which was already on this machine. I built no image and left no container.

Left over: `work/<task>/deps/` (an early copy of the vendored packages, about 55 MB) and `work/mono-check/` (a test clone). A safety check on this machine refused my bulk removal, so I left them. They are unused and safe to delete. `work/mono-ref/` is the reference clone; keep it if you plan to rebuild baselines. `runs/_probe/` holds the two probe sessions.
