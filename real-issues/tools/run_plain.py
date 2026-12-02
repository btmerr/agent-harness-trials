#!/usr/bin/env python3
"""Plain-arm runner. See run_plain.sh for the usage line and KIT.md for the design.

  run_plain.py MODEL EFFORT ARMNAME TASK...
  run_plain.py --probe NAME MODEL EFFORT [--learn] -- PROMPT   (one tiny session, no scoring)

Environment: BENCH is the folder that holds the whole repository (default: the parent of the
kit folder). PRIVATE_1 to PRIVATE_4 name other folders the session must not read (the
operator's project, earlier trial clones). tools/issues.sb explains them.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
TOOLS = KIT / "tools"
RUNS = KIT / "runs"
CFG = json.loads((TOOLS / "tasks.json").read_text())
SESSION_TIMEOUT = int(os.environ.get("TRIAL_SESSION_TIMEOUT", "2700"))
HOST_PY = sys.executable


def allowed_hosts():
    f = TOOLS / "allowed_hosts.txt"
    if not f.exists():
        return []
    return [l.split("#")[0].strip() for l in f.read_text().splitlines() if l.split("#")[0].strip()]


def wait_for(path: Path, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if path.exists() and path.read_text().strip():
            return path.read_text().strip()
        time.sleep(0.05)
    sys.exit(f"{path} did not appear")


def run_session(model, effort, run_dir: Path, repo: Path, prompt: str, learn=False):
    """One Codex session inside the sandbox. Returns (exit code, seconds, timed out)."""
    port_file = run_dir / "proxy.port"
    if port_file.exists():
        port_file.unlink()
    proxy_cmd = [HOST_PY, "-I", str(TOOLS / "proxy.py"), "--log", str(run_dir / "proxy.log"),
                 "--port-file", str(port_file)]
    if learn:
        proxy_cmd.append("--learn")
    for h in allowed_hosts():
        proxy_cmd += ["--allow", h]
    proxy = subprocess.Popen(proxy_cmd)
    broker = subprocess.Popen([HOST_PY, "-I", str(TOOLS / "broker.py"), "--queue", str(run_dir / "broker"),
                               "--repo", str(repo), "--name", run_dir.parent.name + "-" + run_dir.name,
                               "--log", str(run_dir / "broker.log")])
    try:
        port = wait_for(port_file)
        purl = f"http://127.0.0.1:{port}"
        env = dict(os.environ)
        env.update({
            "PATH": f"{KIT / 'armbin'}:{env.get('PATH', '')}",
            "PYTHON": str(KIT / "armbin" / "python3"),
            "TRIAL_BROKER_DIR": str(run_dir / "broker"),
            "HTTPS_PROXY": purl, "https_proxy": purl, "ALL_PROXY": purl, "all_proxy": purl,
            "HTTP_PROXY": purl, "http_proxy": purl,
        })
        env.pop("NO_PROXY", None)
        env.pop("no_proxy", None)
        cmd = ["sandbox-exec",
               "-D", f"KIT={KIT}", "-D", f"RUN_DIR={run_dir}", "-D", f"RUN_PARENT={run_dir.parent}",
               "-D", f"PROXY_PORT={port}", "-D", f"HOME={Path.home()}",
               "-D", f"BENCH={os.environ.get('BENCH', KIT.parent)}",
               *[x for n in "1234" for x in ("-D", f"PRIVATE_{n}=" + os.environ.get(f"PRIVATE_{n}", f"/var/empty/none-{n}"))],
               "-f", str(TOOLS / "issues.sb"),
               "codex", "exec", "--sandbox", "danger-full-access", "--ignore-user-config", "--ephemeral",
               "-m", model, "-c", f'model_reasoning_effort="{effort}"', "-C", str(repo), prompt]
        started = time.time()
        timed_out = False
        with open(run_dir / "codex.log", "ab") as log:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                 env=env, cwd=str(repo), start_new_session=True)
            try:
                rc = p.wait(timeout=SESSION_TIMEOUT)
            except subprocess.TimeoutExpired:
                timed_out = True
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    rc = p.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    rc = p.wait()
        return rc, round(time.time() - started, 1), timed_out
    finally:
        for proc in (proxy, broker):
            proc.terminate()
        for proc in (proxy, broker):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def proxy_summary(run_dir: Path):
    refused, allowed = {}, {}
    log = run_dir / "proxy.log"
    if log.exists():
        for line in log.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] == "REFUSED":
                refused[parts[-1]] = refused.get(parts[-1], 0) + 1
            if len(parts) >= 3 and parts[1] == "ALLOWED":
                allowed[parts[-1]] = allowed.get(parts[-1], 0) + 1
    return refused, allowed


def fresh_clone(run_dir: Path) -> Path:
    if run_dir.exists():
        sys.exit(f"{run_dir} exists. Remove it or pick another arm name; a run never reuses a folder.")
    run_dir.mkdir(parents=True)
    repo = run_dir / "repo"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(KIT / "monorepo"), str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "remove", "origin"], check=True)
    return repo


def main():
    a = sys.argv[1:]
    if a and a[0] == "--probe":
        name, model, effort = a[1], a[2], a[3]
        learn = "--learn" in a
        prompt = a[a.index("--") + 1]
        run_dir = RUNS / "_probe" / name
        repo = fresh_clone(run_dir)
        rc, secs, timed_out = run_session(model, effort, run_dir, repo, prompt, learn=learn)
        refused, allowed = proxy_summary(run_dir)
        print(json.dumps({"probe": name, "exit_code": rc, "seconds": secs, "timed_out": timed_out,
                          "allowed_hosts": allowed, "refused_hosts": refused}))
        return
    if len(a) < 4:
        sys.exit(__doc__)
    model, effort, arm, tasks = a[0], a[1], a[2], a[3:]
    for t in tasks:
        if t not in CFG["tasks"]:
            sys.exit(f"unknown task {t}")
    for task in tasks:
        run_dir = RUNS / arm / task
        repo = fresh_clone(run_dir)
        prompt = (KIT / "requests" / f"{task}.md").read_text()
        started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        rc, secs, timed_out = run_session(model, effort, run_dir, repo, prompt)
        env = dict(os.environ, SCORE_KEEP_LOGS=str(run_dir / "score-logs"))
        s = subprocess.run([HOST_PY, "-I", str(TOOLS / "score.py"), task, str(repo)],
                           stdout=subprocess.PIPE, env=env)
        try:
            score = json.loads(s.stdout.decode().strip().splitlines()[-1])
        except (ValueError, IndexError):
            score = {"error": f"scorer failed with exit code {s.returncode}"}
        (run_dir / "score.json").write_text(json.dumps(score) + "\n")
        # Keep the full change for later reading. This runs after scoring.
        root = subprocess.run(["git", "-C", str(KIT / "monorepo"), "rev-list", "--max-parents=0", "HEAD"],
                              stdout=subprocess.PIPE, check=True).stdout.decode().split()[0]
        subprocess.run(["git", "-C", str(repo), "add", "-A", "-N", "."], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        with open(run_dir / "changes.diff", "wb") as f:
            subprocess.run(["git", "-C", str(repo), "diff", root, "--", "."], stdout=f, stderr=subprocess.DEVNULL)
        refused, allowed = proxy_summary(run_dir)
        blog = run_dir / "broker.log"
        wrapper_runs = sum(1 for l in blog.read_text().splitlines() if " ran code=" in l) if blog.exists() else 0
        row = {"arm": arm, "model": model, "effort": effort, "task": task, "started_at": started_at,
               "seconds": secs, "exit_code": rc, "timed_out": timed_out, "python_commands": wrapper_runs,
               "refused_hosts": refused, "score": score}
        with open(RUNS / "results.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
