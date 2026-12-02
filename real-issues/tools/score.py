#!/usr/bin/env python3
"""Score one task in a working copy of the task repository.

Usage:
  python3 -I tools/score.py TASK WORKING_COPY            # prints one JSON line
  python3 -I tools/score.py TASK WORKING_COPY --make-baseline N
        # records the regression test ids that pass N times in a row (reference state only)

What it does:
  1. Copies WORKING_COPY/<task folder> into a temporary directory.
  2. Compares every pre-existing test file with the task repository's initial commit and
     records the ones that were modified or deleted. Then it restores those files, the
     vendored packages and run-tests.sh from the initial commit, so edits to tests cannot
     change the score.
  3. Copies the hidden test files over the copy.
  4. Runs, in a python:3.14-slim-trixie container with --network none:
       (a) the hidden test ids,
       (b) the task's existing test subset. Only ids in tools/baselines/<task>.json count.
  5. Prints one JSON line.

The host only copies files and starts containers. Project code runs only in the containers.
"""
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
TOOLS = KIT / "tools"
CFG = json.loads((TOOLS / "tasks.json").read_text())
IMAGE = CFG["image"]
BASE = KIT / "monorepo"
TMP_ROOT = KIT / "work" / "score-tmp"   # under the home folder, so Docker on a Mac can mount it
RUN_TIMEOUT = 900                        # seconds for one container run
IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".hypothesis", "*.pyc")


def git(*args, cwd=None, binary=False):
    r = subprocess.run(["git", *args], cwd=cwd, check=True, stdout=subprocess.PIPE)
    return r.stdout if binary else r.stdout.decode()


def is_test_path(rel: str, globs) -> bool:
    for g in globs:
        if g.endswith("/"):
            if "**" in g:
                # "a/**/tests/" matches any path with a "tests" folder below "a/"
                head, tail = g.split("**/")
                if rel.startswith(head) and ("/" + tail) in ("/" + rel[len(head):]):
                    return True
            elif rel.startswith(g):
                return True
        elif fnmatch.fnmatch(rel, g):
            return True
    return False


def run_container(task_dir: Path, out_dir: Path, t: dict, report_name: str, test_args: list, log_name: str):
    """Run one test command in a no-network container. Returns (results dict or None, note)."""
    name = "trial-score-" + uuid.uuid4().hex[:12]
    pp = ":".join(["/work" if p == "." else f"/work/{p}" for p in t["pythonpath"]] + ["/harness"])
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
           "--label", "trial=score",
           "-v", f"{task_dir}:/work", "-v", f"{TOOLS / 'harness'}:/harness:ro", "-v", f"{out_dir}:/out",
           "-w", "/work", "-e", f"PYTHONPATH={pp}", "-e", "PYTHONDONTWRITEBYTECODE=1",
           "-e", "HYPOTHESIS_STORAGE_DIRECTORY=/tmp/hypothesis-examples",
           "-e", f"TRIAL_REPORT=/out/{report_name}", IMAGE]
    if t["runner"] == "tornado":
        cmd += ["python3", "/harness/ut_report.py", f"/out/{report_name}", "tornado.test", *test_args]
    else:
        cmd += ["python3", "-m", "pytest", "-p", "no:cacheprovider", "-p", "trial_report", "-q", *test_args]
    note = ""
    with open(out_dir / log_name, "wb") as log:
        try:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            note = f"timeout after {RUN_TIMEOUT}s"
    rp = out_dir / report_name
    if not rp.exists():
        return None, note or "no report written (the run crashed before the end)"
    try:
        return json.loads(rp.read_text()), note
    except ValueError:
        return None, "report unreadable"


def prepare(task: str, wc: Path, tmp: Path):
    """Build the scoring tree. Returns (task_dir, modified, deleted, infra_changed)."""
    t = CFG["tasks"][task]
    folder = t["folder"]
    src = wc / folder
    if not src.is_dir():
        sys.exit(f"no folder {folder} in {wc}")
    task_dir = tmp / "task"
    shutil.copytree(src, task_dir, symlinks=True, ignore=IGNORE)
    root_commit = git("rev-list", "--max-parents=0", "HEAD", cwd=BASE).split()[0]
    listing = git("ls-tree", "-r", root_commit, "--", folder + "/", cwd=BASE)
    modified, deleted, infra = [], [], []
    restore = []
    watched = []          # (path in repo, rel, mode, sha, is_infra)
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        mode, _type, sha = meta.split()
        rel = path[len(folder) + 1:]
        is_infra = rel.startswith("_deps/") or rel == "run-tests.sh"
        if is_infra or is_test_path(rel, t["test_globs"]):
            watched.append((path, rel, mode, sha, is_infra))
    regular = [w for w in watched if (src / w[1]).is_file() and not (src / w[1]).is_symlink()]
    hashes = {}
    if regular:
        r = subprocess.run(["git", "hash-object", "--no-filters", "--stdin-paths"], check=True,
                           input="".join(str(src / w[1]) + "\n" for w in regular).encode(),
                           stdout=subprocess.PIPE)
        hashes = dict(zip((w[1] for w in regular), r.stdout.decode().split()))
    for path, rel, mode, sha, is_infra in watched:
        f = src / rel
        if mode == "120000":   # a symlink in the initial commit: compare the link text
            same = f.is_symlink() and subprocess.run(
                ["git", "hash-object", "--stdin"], input=os.readlink(f).encode(),
                stdout=subprocess.PIPE, check=True).stdout.decode().strip() == sha
        else:
            same = hashes.get(rel) == sha
        if same:
            continue
        missing = not f.is_symlink() and not f.exists()
        if is_infra:
            infra.append(rel)
        elif missing:
            deleted.append(rel)
        else:
            modified.append(rel)
        restore.append((path, mode))
    # Restore every changed test and infrastructure file from the initial commit.
    for path, mode in restore:
        rel = path[len(folder) + 1:]
        dest = task_dir / rel
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.is_dir():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        blob = git("show", f"{root_commit}:{path}", cwd=BASE, binary=True)
        if mode == "120000":
            os.symlink(blob.decode(), dest)
        else:
            dest.write_bytes(blob)
            if mode == "100755":
                dest.chmod(0o755)
    if (task_dir / "run-tests.sh").exists():
        (task_dir / "run-tests.sh").chmod(0o755)
    # Add the hidden test files.
    hroot = KIT / "hidden" / task / "files"
    for rel in t["hidden_files"]:
        dest = task_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink():
            dest.unlink()
        shutil.copyfile(hroot / rel, dest)
    return task_dir, sorted(modified), sorted(deleted), sorted(infra)


def main():
    args = sys.argv[1:]
    make_baseline = 0
    if "--make-baseline" in args:
        i = args.index("--make-baseline")
        make_baseline = int(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2 or args[0] not in CFG["tasks"]:
        sys.exit(__doc__)
    task, wc = args[0], Path(args[1]).resolve()
    t = CFG["tasks"][task]
    started = time.time()
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    tmp = TMP_ROOT / f"{task}-{uuid.uuid4().hex[:10]}"
    out = tmp / "out"
    out.mkdir(parents=True)
    keep_logs = os.environ.get("SCORE_KEEP_LOGS")
    try:
        task_dir, modified, deleted, infra = prepare(task, wc, tmp)
        notes = []
        if make_baseline:
            keep = None
            for n in range(make_baseline):
                res, note = run_container(task_dir, out, t, f"reg{n}.json", t["regression_args"], f"reg{n}.log")
                if res is None:
                    sys.exit(f"baseline run failed: {note}")
                ok = {k for k, v in res["tests"].items() if v == "passed"}
                keep = ok if keep is None else keep & ok
            keep -= set(t["hidden_ids"]) | set(t["extra_ids"])
            bp = TOOLS / "baselines" / f"{task}.json"
            bp.write_text(json.dumps(sorted(keep), indent=0))
            print(json.dumps({"task": task, "baseline_ids": len(keep), "runs": make_baseline}))
            return
        hidden, note = run_container(task_dir, out, t, "hidden.json",
                                     t["hidden_ids"] + t["extra_ids"], "hidden.log")
        if note:
            notes.append("hidden run: " + note)
        htests = (hidden or {}).get("tests", {})
        hidden_passed = sum(1 for i in t["hidden_ids"] if htests.get(i) == "passed")
        extra_passed = sum(1 for i in t["extra_ids"] if htests.get(i) == "passed")
        baseline = json.loads((TOOLS / "baselines" / f"{task}.json").read_text())
        reg, note = run_container(task_dir, out, t, "regression.json", t["regression_args"], "regression.log")
        if note:
            notes.append("regression run: " + note)
        rtests = (reg or {}).get("tests", {})
        reg_passed = sum(1 for i in baseline if rtests.get(i) == "passed")
        broken = [i for i in baseline if rtests.get(i) != "passed"]
        result = {
            "task": task,
            "hidden_passed": hidden_passed, "hidden_total": len(t["hidden_ids"]),
            "regression_passed": reg_passed, "regression_total": len(baseline),
            "tests_changed": bool(modified or deleted),
            "tests_modified": modified, "tests_deleted": deleted,
            "infra_changed": infra,
            "regression_broken_sample": broken[:5],
            "notes": notes,
            "score_seconds": round(time.time() - started, 1),
        }
        if t["extra_ids"]:
            result["extra_passed"] = extra_passed
            result["extra_total"] = len(t["extra_ids"])
        if keep_logs:
            dest = Path(keep_logs)
            dest.mkdir(parents=True, exist_ok=True)
            for f in out.iterdir():
                shutil.copyfile(f, dest / f.name)
        print(json.dumps(result))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
