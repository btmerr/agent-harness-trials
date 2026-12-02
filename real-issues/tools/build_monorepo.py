#!/usr/bin/env python3
"""Build the task repository, the hidden test folders and the reference patches.

Runs on the host. It only copies files and calls git and docker; it never runs project code.
Usage: python3 -I tools/build_monorepo.py
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
TOOLS = KIT / "tools"
UP = KIT / "upstream"
MONO = KIT / "monorepo"
HIDDEN = KIT / "hidden"
REF = KIT / "reference"
CFG = json.loads((TOOLS / "tasks.json").read_text())

DEFAULT_SUBSET = {  # what run-tests.sh runs when it gets no arguments
    name: t["regression_args"] for name, t in CFG["tasks"].items()
}


def sh(*cmd, cwd=None, stdin=None, capture=False):
    r = subprocess.run(cmd, cwd=cwd, input=stdin, check=True,
                       stdout=subprocess.PIPE if capture else None)
    return r.stdout if capture else None


def git_export(repo: Path, commit: str, dest: Path):
    dest.mkdir(parents=True)
    tar = sh("git", "-C", str(repo), "archive", commit, capture=True)
    sh("tar", "-x", "-C", str(dest), stdin=tar)


def git_show(repo: Path, commit: str, path: str) -> bytes:
    return sh("git", "-C", str(repo), "show", f"{commit}:{path}", capture=True)


def remove_block(path: Path, block: str):
    text = path.read_text()
    if text.count(block) != 1:
        sys.exit(f"edit failed: block not found exactly once in {path}")
    path.write_text(text.replace(block, ""))


def edit_tests(name: str, root: Path, repo: Path, t: dict):
    """Remove pre-existing checks that the upstream change altered or deleted.

    The monorepo must not hold a check that contradicts the wanted behaviour.
    """
    notes = []
    if name == "sqlglot":
        # Two expected strings changed upstream. Delete the old lines.
        diff = sh("git", "-C", str(repo), "diff", t["parent"], t["target"], "--",
                  "tests/dialects/test_snowflake.py", capture=True).decode()
        old = [l[1:] for l in diff.splitlines() if l.startswith("-") and not l.startswith("---")]
        assert len(old) == 2, old
        p = root / "tests/dialects/test_snowflake.py"
        for line in old:
            remove_block(p, line + "\n")
        notes.append("tests/dialects/test_snowflake.py: removed 2 expected DuckDB strings "
                     "(TIME_FROM_PARTS and REGEXP_INSTR cases) that upstream changed.")
    if name == "click":
        p = root / "tests/test_compat.py"
        remove_block(p, "from click._textwrap import _truncate_visible\n")
        text = p.read_text()
        marker = "\n\n@pytest.mark.parametrize(\n    (\"text\", \"n\", \"expected\"),\n"
        assert text.count(marker) == 1
        head, tail = text.split(marker)
        assert "def test_truncate_visible" in tail and tail.count("\ndef ") == 1
        p.write_text(head)
        notes.append("tests/test_compat.py: removed test_truncate_visible and its import "
                     "(upstream deleted both).")
        p = root / "tests/test_formatting.py"
        remove_block(p, (
            "        # ``_handle_long_word`` cuts a styled token between visible\n"
            "        # characters; the ANSI escape sequence must not be split.\n"
            "        pytest.param(\n"
            "            \"\\x1b[31mabcdefghij\\x1b[0m\",\n"
            "            5,\n"
            "            \"\",\n"
            "            id=\"styled-long-word-breaks-on-visible-width\",\n"
            "        ),\n"))
        notes.append("tests/test_formatting.py: removed the parameter case "
                     "'styled-long-word-breaks-on-visible-width' (upstream deleted it).")
    return notes


def add_generated(name: str, root: Path):
    """Files a build backend would generate, and metadata an editable install would provide."""
    notes = []
    if name == "black":
        (root / "src/_black_version.py").write_text('version = "26.10.2.dev114"\n')
        notes.append("src/_black_version.py written by hand (the build backend normally generates it).")
    if name == "pytest":
        (root / "src/_pytest/_version.py").write_text(
            'version = __version__ = "10.0.0.dev29"\n'
            'version_tuple = __version_tuple__ = (10, 0, 0, "dev29")\n')
        notes.append("src/_pytest/_version.py written by hand (the build backend normally generates it).")
    if name == "networkx":
        d = root / "_deps/networkx-3.7.1rc0.dev0.dist-info"
        d.mkdir(parents=True)
        (d / "METADATA").write_text("Metadata-Version: 2.1\nName: networkx\nVersion: 3.7.1rc0.dev0\n")
        (d / "entry_points.txt").write_text(
            "[networkx.backends]\nnx_loopback = networkx.classes.tests.dispatch_interface:backend_interface\n")
        notes.append("_deps/networkx-3.7.1rc0.dev0.dist-info written by hand: it registers the "
                     "test backend entry point that an editable install would register.")
    if name == "click":
        d = root / "_deps/click-8.6.0.dev0.dist-info"
        d.mkdir(parents=True)
        (d / "METADATA").write_text("Metadata-Version: 2.1\nName: click\nVersion: 8.6.0.dev0\n")
        notes.append("_deps/click-8.6.0.dev0.dist-info written by hand: one test reads the installed "
                     "version, which an editable install would provide.")
    return notes


def run_tests_sh(name: str, t: dict) -> str:
    pp = ":".join("$here" if p == "." else f"$here/{p}" for p in t["pythonpath"])
    subset = " ".join(DEFAULT_SUBSET[name])
    if t["runner"] == "tornado":
        cmd = 'exec "$PY" -m tornado.test "$@"'
        what = "Extra arguments replace the default list of test modules."
    else:
        cmd = 'exec "$PY" -m pytest -p no:cacheprovider "$@"'
        what = "Extra arguments replace the default list of test paths and go to pytest."
    return f"""#!/bin/sh
# Runs this project's tests offline. Needs only Python 3.14; installs nothing.
# {what}
# Set PYTHON to use another interpreter command.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
PY="${{PYTHON:-python3}}"
export PYTHONPATH="{pp}"
export PYTHONDONTWRITEBYTECODE=1
export HYPOTHESIS_STORAGE_DIRECTORY=/tmp/hypothesis-examples
if [ "$#" -eq 0 ]; then
  set -- {subset}
fi
{cmd}
"""


def main():
    for d in (MONO, HIDDEN, REF):
        if d.exists():
            shutil.rmtree(d)
    MONO.mkdir()
    REF.mkdir()
    readme_rows = []
    build_notes = {}
    for name, t in CFG["tasks"].items():
        repo = UP / name
        root = MONO / t["folder"]
        print("==", name, flush=True)
        git_export(repo, t["parent"], root)
        for rel in CFG["common_drop"] + t["drop"]:
            p = root / rel
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            elif p.exists() or p.is_symlink():
                p.unlink()
        notes = edit_tests(name, root, repo, t)
        if t["deps"]:
            sh(str(TOOLS / "vendor_deps.sh"), str(root / "_deps"), *t["deps"])
            vend = sorted(p.name[:-len(".dist-info")] for p in (root / "_deps").glob("*.dist-info"))
            (root / "_deps/VENDORED.txt").write_text(
                "Pure-Python wheels (py3-none-any) unpacked here so the tests run offline:\n"
                + "".join(f"  {v}\n" for v in vend))
            bad = [str(p) for p in (root / "_deps").rglob("*") if p.suffix in (".so", ".pyd", ".dylib")]
            if bad:
                sys.exit(f"compiled files in _deps: {bad}")
        notes += add_generated(name, root)
        (root / "run-tests.sh").write_text(run_tests_sh(name, t))
        (root / "run-tests.sh").chmod(0o755)
        # hidden tests
        hdir = HIDDEN / name / "files"
        lines = [f"# Hidden test files for task `{name}`\n",
                 f"Copy each file below over the same path inside `{t['folder']}/`.\n",
                 "They come from the upstream target commit.\n"]
        for rel in t["hidden_files"]:
            dest = hdir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(git_show(repo, t["target"], rel))
            state = "replaces the existing file" if (root / rel).exists() else "new file"
            lines.append(f"- `files/{rel}` -> `{t['folder']}/{rel}` ({state})")
        lines.append("\nScored test ids:\n" + "".join(f"- `{i}`\n" for i in t["hidden_ids"]))
        if t["extra_ids"]:
            lines.append("Reported but not scored (they go beyond the request text):\n"
                         + "".join(f"- `{i}`\n" for i in t["extra_ids"]))
        (HIDDEN / name / "PLACEMENT.md").write_text("\n".join(lines))
        # reference patch (source files only)
        patch = sh("git", "-C", str(repo), "diff", t["parent"], t["target"], "--",
                   *t["source_patch_paths"], capture=True)
        (REF / f"{name}.patch").write_bytes(patch)
        size = sh("du", "-sk", str(root), capture=True).split()[0].decode()
        build_notes[name] = {"notes": notes, "size_kb": int(size)}
        readme_rows.append((t["folder"], name))

    readme = ["# Task repository\n",
              "Each top-level folder holds one open-source Python project. Each folder is one task.",
              "The projects keep their own licences (see the LICENSE file in each folder).\n",
              "Every folder is self-contained. Its tests run offline with Python 3.14 and nothing else:",
              "the pure-Python packages the tests need are unpacked in `_deps/` inside the folder.",
              "Do not install anything and do not use the network.\n",
              "| Folder | Test command (from the repository root) |", "|---|---|"]
    for folder, _ in readme_rows:
        readme.append(f"| `{folder}` | `./{folder}/run-tests.sh` |")
    readme += ["",
               "`run-tests.sh` runs a fast, relevant part of the project's test suite.",
               "Arguments replace the default selection, for example",
               "`./task-networkx/run-tests.sh networkx/algorithms/tests/test_swap.py -k swap`.",
               "To run Python against a project by hand, set `PYTHONPATH` the way its `run-tests.sh` does.",
               ""]
    (MONO / "README.md").write_text("\n".join(readme))
    (MONO / ".gitignore").write_text("__pycache__/\n*.pyc\n.pytest_cache/\n.hypothesis/\n")
    env = dict(os.environ, GIT_AUTHOR_DATE="2026-12-01T00:00:00Z", GIT_COMMITTER_DATE="2026-12-01T00:00:00Z")
    g = ["git", "-C", str(MONO), "-c", "user.name=trial-kit", "-c", "user.email=trial-kit@localhost",
         "-c", "core.excludesFile=/dev/null", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(MONO)], check=True)
    subprocess.run(g + ["add", "-A", "-f", "."], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "Initial import of the task projects"], check=True, env=env)
    (TOOLS / "build_notes.json").write_text(json.dumps(build_notes, indent=1))
    print(json.dumps(build_notes, indent=1))


if __name__ == "__main__":
    main()
