"""Evolution trial: ten change requests and their hidden checks, recorded from real jq 1.7.1.

Writes changes/NN.md (the request both contenders get) and hidden/NN.jsonl
(cases they never see). A case may carry files (written into a fresh working
folder), env (added to the environment) and args (after the program).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

JQ = "/usr/bin/jq"
HERE = Path(__file__).resolve().parent
DOCS = [{"a": [1, {"b": 2}], "c": "x"}, [1, [2, [3, None]], {"k": True}], {"users": [{"n": "a", "t": 1700000000}]},
        "plain", 42, None]


def run(case):
    with tempfile.TemporaryDirectory(prefix="evo-") as work:
        for name, text in (case.get("files") or {}).items():
            path = Path(work, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "TZ": "UTC", **(case.get("env") or {})}
        try:
            done = subprocess.run([JQ, *case["flags"], case["program"], *(case.get("args") or [])],
                                  input=case.get("stdin", ""), capture_output=True, text=True, timeout=5,
                                  cwd=work, env=env)
        except subprocess.TimeoutExpired:
            return None
    lines = done.stderr.strip().splitlines()
    return {**case, "stdout": done.stdout, "exit": done.returncode, "stderr_first": lines[0] if lines else ""}


def j(value):
    return json.dumps(value) + "\n"


def stream_cases():
    for doc in DOCS:
        for program in (".", "select(length==2)", "fromstream(.)?", ". as $e | $e[0]|length"):
            yield {"flags": ["-c", "--stream"], "program": program, "stdin": j(doc)}
        yield {"flags": ["-c", "--stream", "-n"], "program": "[inputs]", "stdin": j(doc)}
        yield {"flags": ["-c", "-n", "--stream"], "program": "fromstream(inputs)", "stdin": j(doc) + j(doc)}
    yield {"flags": ["-c", "--stream"], "program": ".", "stdin": "[]\n{}\n"}


def seq_cases():
    for doc in DOCS:
        for flags in (["--seq", "-c"], ["--seq"], ["--seq", "-r"]):
            yield {"flags": flags, "program": ".[]?", "stdin": j(doc)}
        yield {"flags": ["--seq", "-c"], "program": ".", "stdin": "\x1e" + j(doc)}


def raw_cases():
    texts = ["a\nb\n", "one line no newline", "", "x\n\ny\n", "{\"not\":\"json\"}\n", "tab\there\n"]
    for text in texts:
        for flags, program in ((["-R"], "."), (["-R", "-c"], "length"), (["-Rs"], "."), (["-R", "-n"], "[inputs]"),
                               (["-R", "-n"], "input"), (["-Rr"], "ascii_upcase"), (["-Rs", "-c"], "split(\"\\n\")"),
                               (["-R", "-c"], "fromjson? // \"bad\"")):
            yield {"flags": flags, "program": program, "stdin": text}


def file_cases():
    files = {"a.json": j({"x": 1}), "b.json": j([1, 2]) + j("two"), "bad.json": "{oops\n", "sub/c.json": j({"y": True})}
    for program, args in ((". ", ["a.json"]), ("[., input_filename]", ["a.json", "b.json"]), ("input_filename", ["sub/c.json"]),
                          (".x?", ["a.json", "b.json"]), ("[inputs]", ["a.json", "b.json"]), (".", ["missing.json"]),
                          (".", ["a.json", "bad.json"]), ("length", ["b.json"]), ("[input_filename]", [])):
        flags = ["-c", "-n"] if program == "[inputs]" else ["-c"]
        yield {"flags": flags, "program": program, "args": args, "files": files, "stdin": j("stdin")}
    yield {"flags": ["-c", "-s"], "program": ".", "args": ["a.json", "b.json"], "files": files}
    yield {"flags": ["-c", "-R"], "program": ".", "args": ["b.json"], "files": files}


def env_args_cases():
    env = {"TRIAL_NAME": "ann", "TRIAL_NUM": "7"}
    for program in ("$ENV.TRIAL_NAME", "env.TRIAL_NUM | tonumber + 1", "$ENV | has(\"TRIAL_NAME\")", "[env.MISSING]",
                    "$ENV.TRIAL_NAME as $n | {name: $n}"):
        yield {"flags": ["-nc"], "program": program, "env": env}
    for flags, args in ((["-nc"], ["--args", "a", "b"]), (["-nc"], ["--jsonargs", "1", "{\"x\":2}", "null"]),
                        (["-nc", "--arg", "k", "v"], ["--args", "p"]), (["-nc", "--argjson", "o", "[1]"], []),
                        (["-nc"], ["--jsonargs", "{bad"]), (["-nc"], [])):
        for program in ("$ARGS", "$ARGS.positional | length", "$ARGS.named", "[$ARGS.positional[] | type]"):
            yield {"flags": flags, "program": program, "args": args, "env": env}


def date_cases():
    stamps = [0, 1700000000, 951782400, 1425599507.25, -86400]
    for stamp in stamps:
        for program in ("todate", "gmtime", "gmtime | mktime", "strftime(\"%Y-%m-%d %H:%M:%S\")", "strftime(\"%A %B %j\")",
                        "gmtime | todate", "date", "strftime(\"%s\")?"):
            yield {"flags": ["-c"], "program": program, "stdin": j(stamp)}
    for text in ("2015-03-05T23:51:47Z", "2000-02-29T00:00:00Z", "not a date", "1999-12-31T23:59:59Z"):
        for program in ("fromdate", "fromdateiso8601", "strptime(\"%Y-%m-%dT%H:%M:%SZ\")",
                        "strptime(\"%Y-%m-%dT%H:%M:%SZ\") | mktime", "try fromdate catch \"bad\""):
            yield {"flags": ["-c"], "program": program, "stdin": j(text)}
    yield {"flags": ["-nc"], "program": "now | type"}
    yield {"flags": ["-c"], "program": ".users[].t | todate", "stdin": j(DOCS[2])}


def regex_cases():
    texts = ["Hello World hello", "a1b22c333", "foo bar\nbaz", "", "ÄÖü ok"]
    programs = ["test(\"hello\")", "test(\"hello\"; \"i\")", "[match(\"l+\"; \"g\") | .string]",
                "[match(\"(?<w>[a-z]+)\"; \"gi\") | .captures[0].name]", "capture(\"(?<first>\\\\w+) (?<second>\\\\w+)\")",
                "[scan(\"[0-9]+\")]", "[scan(\"([a-z])([0-9])\")]", "sub(\"(?<x>[aeiou])\"; \"<\\(.x)>\")",
                "gsub(\"(?<x>[aeiou])\"; \"<\\(.x)>\"; \"i\")", "gsub(\"\\\\s+\"; \"_\")", "[splits(\"[ \\n]\")]",
                "split(\"l+\"; null)", "test(\"o b\"; \"x\")", "ascii_downcase | test(\"^h\")", "[match(\"\"; \"g\") | .offset]",
                "gsub(\"^\"; \">\")", "[test(\"WORLD\"; \"i\"), test(\"WORLD\")]", "sub(\"(?<n>[0-9]+)\"; \"\\(.n|tonumber+1)\"; \"g\")"]
    for text in texts:
        for program in programs:
            yield {"flags": ["-c"], "program": program, "stdin": j(text)}


def perf_cases():
    for program in ("[range(200000)] | add", "reduce range(1000000) as $i (0; . + $i)", "[range(100000)] | sort | length",
                    "[limit(5; repeat(1))]", "def f: if . < 100000 then .+1 | f else . end; 0 | f",
                    "[range(50000) | tostring] | join(\",\") | length", "[range(30000)] | group_by(. % 7) | map(length)",
                    "[range(100000) | {k: (. % 100), v: .}] | group_by(.k) | length",
                    "last(range(1000000))", "[range(200000)] | map(. * 2) | .[-1]"):
        yield {"flags": ["-nc"], "program": program, "time_limit": 3.0}


def modules_cases():
    files = {"lib/m.jq": "def inc: . + 1; def twice(f): f | f;\n", "lib/n.jq": "import \"m\" as m; def add2: m::inc | m::inc;\n",
             "lib/data.json": j({"k": 5}), "lib/meta.jq": "module {name: \"meta\", version: 1}; def one: 1;\n"}
    for program in ("import \"m\" as m; 1 | m::inc", "include \"m\"; 3 | twice(inc)", "import \"n\" as n; 0 | n::add2",
                    "import \"data\" as $d; $d", "import \"data\" as $d; $d::d", "import \"missing\" as x; 1",
                    "include \"meta\"; one", "\"meta\" | modulemeta | .name", "import \"m\" as m; m::nope"):
        yield {"flags": ["-nc", "-L", "lib"], "program": program, "files": files}
    yield {"flags": ["-nc"], "program": "import \"m\" as m; 1 | m::inc", "files": files}


def sql_cases():
    rows = [{"id": 1, "v": "a", "g": "x"}, {"id": 2, "v": "b", "g": "y"}, {"id": 3, "v": "c", "g": "x"}]
    for program in ("INDEX(.id)", "INDEX(.[]; .g)", "[.[] | .id | IN(1, 3)]", "[.[] | IN({\"id\":2,\"v\":\"b\",\"g\":\"y\"})]",
                    "INDEX(.[]; .v) | keys", "[.[] | .g] | IN([\"x\",\"y\",\"x\"], [\"z\"])",
                    ". as $t | [JOIN(INDEX($t[]; .id|tostring); .[]; .id|tostring)] | length",
                    ". as $t | [JOIN(INDEX($t[]; .id|tostring); .[]; .id|tostring; add)] | map(.v)",
                    ". as $t | [JOIN(INDEX($t[]; .g); .g)] | length", "[.[] | .id] | IN(.[]; 2, 9)",
                    "INDEX(empty; .id)", "[limit(2; .[] | select(.g | IN(\"x\")))] | map(.id)",
                    "[.[] | .id | IN(range(2))]", "INDEX(.[]; .id) | to_entries | map(.key)"):
        yield {"flags": ["-c"], "program": program, "stdin": j(rows)}
    yield {"flags": ["-c"], "program": "INDEX(.id)", "stdin": j([{"id": None}, {"id": [1]}])}


def file_flag_cases():
    files = {"one.json": j({"x": 1}), "many.json": j(1) + j("two") + j([3]), "text.txt": "line 1\nline 2\n",
             "bad.json": "{nope\n", "empty.json": ""}
    for flags, program in ((["-nc", "--slurpfile", "s", "one.json"], "$s"),
                           (["-nc", "--slurpfile", "s", "many.json"], "$s | length"),
                           (["-nc", "--slurpfile", "s", "empty.json"], "$s"),
                           (["-nc", "--slurpfile", "s", "bad.json"], "$s"),
                           (["-nc", "--slurpfile", "s", "nope.json"], "$s"),
                           (["-nc", "--rawfile", "r", "text.txt"], "$r"),
                           (["-nc", "--rawfile", "r", "text.txt"], "$r | split(\"\\n\")"),
                           (["-nc", "--rawfile", "r", "nope.txt"], "$r"),
                           (["-nc", "--rawfile", "r", "text.txt", "--slurpfile", "s", "one.json"], "[$r, $s, $ARGS.named | keys]"),
                           (["-n", "--raw-output0"], "\"a\", \"b\""),
                           (["-n", "--raw-output0"], "\"x\", 1, [2]"),
                           (["-n", "--raw-output0"], "\"has\\u0000nul\""),
                           (["-n", "--raw-output0"], "empty"),
                           (["-nc", "--slurpfile", "s", "one.json"], "$__prog_args")):
        yield {"flags": flags, "program": program, "files": files}


CHANGES = [
    ("01", "Streaming input with --stream", stream_cases, """Add the `--stream` flag. With it, `jqclone` reads each input as a
stream of `[path, leaf]` events and `[path]` closing events, exactly as jq 1.7.1
does, and runs the program once per event. It combines with `-n`/`inputs`,
`-c` and `fromstream`.

    echo '{"a":[1,2]}' | jqclone -c --stream .
    [["a",0],1]
    [["a",1],2]
    [["a",1]]
    [["a"]]
"""),
    ("02", "RS-separated output with --seq", seq_cases, """Add the `--seq` flag: every output is preceded by an ASCII RS
character (0x1E), as in RFC 7464 and jq 1.7.1. Input may also carry RS
separators, which are accepted and ignored.

    echo '[1,2]' | jqclone --seq -c '.[]'      # prints "\\x1e1\\n\\x1e2\\n"
"""),
    ("03", "SQL-style builtins", sql_cases, """Add jq's SQL-style builtins: `INDEX(stream; idx_expr)`,
`INDEX(idx_expr)`, `IN(s)`, `IN(source; s)` and `JOIN` in its two-, three-
and four-argument forms. Results, key handling (keys are strings) and errors
match jq 1.7.1.

    jqclone -c 'INDEX(.id)' <<< '[{"id":1},{"id":2}]'   # {"1":{"id":1},"2":{"id":2}}
"""),
    ("04", "Input files and input_filename", file_cases, """Accept input files after the program: `jqclone PROGRAM file1 file2`
reads the files in order instead of stdin. `input_filename` returns the
current file's name (null for stdin). Missing or invalid files produce jq
1.7.1's error messages and exit codes, and `-s`, `-n`, `-R` work across files.

    jqclone -c '[., input_filename]' a.json    # [{"x":1},"a.json"]
"""),
    ("05", "Environment and positional arguments", env_args_cases, """Support `$ENV` and `env` with the real process environment, and the
`--args` / `--jsonargs` flags: remaining command-line words after the program
become `$ARGS.positional` (strings, or parsed JSON with `--jsonargs`), and
`--arg`/`--argjson` values appear in `$ARGS.named`. Invalid JSON arguments fail
as in jq 1.7.1.

    jqclone -nc '$ARGS' --args a b             # {"positional":["a","b"],"named":{}}
"""),
    ("06", "Date and time functions", date_cases, """Add jq's date functions, in UTC: `todate`, `fromdate`,
`fromdateiso8601`, `todateiso8601`, `date`, `now`, `gmtime`, `mktime`,
`strftime`, `strptime`. Output, broken-down time arrays and errors match
jq 1.7.1.

    jqclone -nc '1700000000 | todate'         # "2023-11-14T22:13:20Z"
"""),
    ("07", "File-argument flags", file_flag_cases, """Add `--slurpfile name file` (binds `$name` to an array of every JSON
value in the file), `--rawfile name file` (binds `$name` to the file's text)
and `--raw-output0` (like `-r`, but each output ends with a NUL byte, and a
string containing NUL is an error). Missing or invalid files fail as in jq
1.7.1, and both bindings appear in `$ARGS.named`.

    jqclone -nc --slurpfile s data.json '$s'
"""),
    ("08", "Performance", perf_cases, """Make evaluation fast enough for larger data. Each of these must finish
in under 3 seconds on a laptop and print what jq 1.7.1 prints:

    jqclone -nc '[range(200000)] | add'
    jqclone -nc 'reduce range(1000000) as $i (0; . + $i)'
    jqclone -nc 'def f: if . < 100000 then .+1 | f else . end; 0 | f'

Similar programs (sorting, grouping, joining large arrays) are checked too.
Behavior must not change.
"""),
    ("09", "Python library API", None, """Add a documented Python API alongside the CLI:

    import jqclone
    program = jqclone.compile(".a[] | . * 2")
    program.run({"a": [1, 2]})                 # [2, 4]  (a list of outputs)
    program.run({"a": [1]}, variables={"x": 1})  # $x available in the program
    jqclone.compile(".[").run(None)            # raises jqclone.CompileError
    jqclone.compile("error(\\"boom\\")").run(1) # raises jqclone.JQError with the message

The CLI keeps working unchanged.
"""),
    ("10", "Modules", modules_cases, """Support jq modules: `import "path" as name;` (calls as `name::f`),
`include "path";`, data imports (`import "data" as $d;` reading `data.json`),
`module {...};` metadata and `modulemeta`, and the `-L dir` search path.
Missing modules and unknown functions fail as in jq 1.7.1.

    jqclone -nc -L lib 'import "m" as m; 1 | m::inc'   # with lib/m.jq defining inc
"""),
]


def main():
    (HERE / "changes").mkdir(exist_ok=True)
    (HERE / "hidden").mkdir(exist_ok=True)
    for number, title, cases, text in CHANGES:
        (HERE / "changes" / f"{number}.md").write_text(f"# Change {number}: {title}\n\n{text}\n"
            "Keep every earlier behavior working. Add tests for the new behavior.\n")
        if cases is None:
            continue
        recorded = [item for item in map(run, cases()) if item is not None]
        (HERE / "hidden" / f"{number}.jsonl").write_text("".join(json.dumps(item, sort_keys=True) + "\n" for item in recorded))
        print(number, title, len(recorded), "cases", sum(1 for item in recorded if item["exit"] != 0), "error")


if __name__ == "__main__":
    sys.exit(main())
