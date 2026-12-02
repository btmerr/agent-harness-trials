# Ten jq changes

## What it measures

Can a coding setup add ten features in a row to an existing program, and
keep everything that worked before?

The program is `jqclone`: a JSON processor in pure Python that must print
what jq 1.7.1 prints, byte for byte, with the same exit code. The agent gets
ten change requests, one at a time, in a fixed order. After each change the
scorer runs two sets of hidden checks:

- the checks for that change (222 over the ten changes);
- 2,903 checks of the behavior the program had at the start.

| Change | Subject | Hidden checks |
|---|---|---|
| 01 | `--stream` input | 37 |
| 02 | `--seq` output | 24 |
| 03 | SQL-style builtins | 15 |
| 04 | Input files and `input_filename` | 11 |
| 05 | Environment and positional arguments | 29 |
| 06 | Date and time functions | 62 |
| 07 | `--slurpfile`, `--rawfile`, `--raw-output0` | 14 |
| 08 | Speed | 10 |
| 09 | Python library API | 10 |
| 10 | Modules | 10 |

Change 11 (color output, 115 checks) came later. It measured two speed fixes
in the harness. It is not one of the ten.

## Files

| Path | What it is |
|---|---|
| `seed-repo/` | The brief for `jqclone`, the public scorer and the 1,419 public cases. The first `jqclone` was built from these. |
| `start-repo/` | The `jqclone` tree that the ten changes start from: 27 plain files, no git history. The agent sees these. |
| `judge/build_cases.py` | Builds the public and hidden cases by running the real jq. |
| `judge/score.py` | The scorer for the public and hidden cases. |
| `public/cases.jsonl` | 1,419 public cases (the same file as in `seed-repo/`). |
| `hidden/cases.jsonl` | 2,903 hidden cases of the starting behavior. |
| `evolution/changes/NN.md` | The ten change requests, and change 11. |
| `evolution/hidden/` | The hidden checks for each change. |
| `evolution/build_changes.py`, `build_change11.py` | Write the requests and record the hidden checks from the real jq. |
| `evolution/evo_score.py` | The scorer for the change checks (files, environment, arguments, time limits). |
| `judge/SHA256SUMS`, `evolution/SHA256SUMS` | Checksums taken before the first run. |
| `runners/make_start_repo.sh` | Copies `start-repo/` into a fresh repository with one commit. |
| `runners/` | The scripts that ran the plain arms, and the sandbox profile of the second round. |
| `results/` | One JSON line per change per run. Scores only. |

Check the files against the checksums from this folder:

    shasum -a 256 -c judge/SHA256SUMS
    (cd evolution && shasum -a 256 -c SHA256SUMS)

## Where the expected results come from

Every expected output in `public/`, `hidden/` and `evolution/hidden/` was
recorded by running the real jq 1.7.1 on the build machine. jq is released
under the MIT license: https://github.com/jqlang/jq. This folder contains no
jq source code.

The jq on the build machine was Apple's build of 1.7.1. It differs from the
upstream release in a few places, for example in `strptime`. A program that
follows upstream jq exactly can lose a check for that reason.

## The start repository

`start-repo/` is the working `jqclone` that the ten changes start from. A
model built it from the brief in `seed-repo/` during the first trial. It is
here as plain files. Its git history is not included.

    runners/make_start_repo.sh DEST

The script copies the files into `DEST` and commits them once, with a fixed
author, date and message. The commit id is the same on every machine. Make
one fresh copy per arm.

Two warnings:

- `../trap-tasks/base/` is a later state of the same program. It holds one
  finished answer to all ten changes. No ten-change session may read it.
  The blind profile hides the whole repository folder, so this holds if you
  keep run folders outside it.
- `start-repo/TASK.md` is the builder's own progress note from the first
  trial. It is part of the tree the arms started from.

**The harness.** The Agent OS arms ran on my own system. Its driver scripts
are not included. `runners/score_agentos.sh` shows how the harness's
repository was scored: the same scorers, on the main branch, after each
merge.

## How to run a plain arm

Run on macOS with `sandbox-exec` and the Codex command-line tool.

    runners/run_blind.sh MODEL EFFORT REPO OUT 01 02 03 04 05 06 07 08 09 10

- `REPO` is a fresh copy of the start repository, made with
  `make_start_repo.sh`. Put it in a folder that holds only run folders,
  outside this repository. The sandbox hides that parent folder.
- `OUT` is the result file. The script appends one JSON line per change.
- Set `PRIVATE_1` to `PRIVATE_4` to other folders the session must not read:
  your own project, earlier clones, the scratch folder of any assistant.
- The script writes session logs to `logs/`. Do not publish them without
  reading them.

`runners/run_baseline.sh` and `runners/run_plain.sh` are the scripts of the
earlier rounds. They are here for the record. Do not use them for a new
comparison: see the next section.

## What a fair run needs

The trial had three fairness flaws. Its own author found all three, after
the affected runs.

1. **The reference program was on the machine.** In the first round
   (`run_baseline.sh`) the plain session ran on a Mac with the real jq
   installed. It could use jq as an answer key. The harness's workers had no
   jq. This favored the plain arm. `nojq.sb` fixed it for the second round.
2. **The plain sessions could read my notes.** A global instruction file
   told the agent tool to read my assistant's notes. The flag that ignores
   user configuration does not ignore that file. 42 of the 54 plain sessions
   read the index of those notes. The notes named the experiment, said where
   the hidden checks were stored and, later, listed earlier scores. They did
   not hold the hidden checks, and no session ran a command that touched the
   hidden files. This can only have helped the plain arm, by an unknown
   amount. `blind2.sb` (in
   `../trap-tasks/tools/`) fixed it for the blind reruns.
3. **The harness got one extra paragraph of context** in its requests in the
   first round. This favored the harness.

So a fair run needs: the real jq blocked for every arm; no arm able to read
the operator's notes, the kit folder, or another run; the hidden checks out
of reach; and the same request text for every arm. `runners/context.txt` is
the context paragraph that the plain arms got from the second round on.

## Known limits of the checks

- The request for change 06 lists a function named `date`. jq 1.7.1 has no
  such function. The hidden checks follow jq.
- The hidden checks do not test a repeated `--arg` name (change 05) or the
  two-argument `IN` edge (change 03).
- Change 08 sets a time limit of 3 seconds. The result depends on the
  machine.
- One start repository, one language, one kind of program.

## Result files

| File | Arm |
|---|---|
| `results/first-trial-plain-strong-results.jsonl` | First round, strong model alone, real jq present |
| `results/first-trial-agentos-results.jsonl` | First round, Agent OS with strong models. The operator's notes on each change are kept. Internal record numbers are removed. |
| `results/plain-astra-results.jsonl` | Strong model alone, jq blocked, not blind. Ignore `seconds` for changes 07 to 10: the Mac slept. |
| `results/plain-luna-results.jsonl`, `-run2-`, `-run3-` | Smallest model alone, jq blocked, not blind |
| `results/blind-luna-results.jsonl` | Smallest model alone, blind |
| `results/blind-astra-results.jsonl` | Strong model alone, blind, changes 01 to 04 only |
| `results/agentos-luna-results.jsonl` | Agent OS with the smallest model as builder, changes 01 and 02 only. The final table for this arm in `../RESULTS.md` comes from the harness's own records, which are not in this folder. |

In each line, `regression` is the result on the 2,903 earlier checks and
`change_check` is the result on that change's hidden checks. `commit` is a
commit in a run repository that is not published.
