"""Build the jq trial's judge: cases whose expected results come from real jq 1.7.1.

Each case is a jq invocation (flags, program, stdin) and what real jq printed:
stdout, exit code, and the first stderr line. Curated programs cover the
language feature by feature; random programs compose features the curated list
never combined. Curated and random cases are split by a stable hash into a
public set (shipped in the trial repository) and a hidden set (kept here,
used once at the end to score both contenders).
"""
from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

JQ = "/usr/bin/jq"
HERE = Path(__file__).resolve().parent

INPUTS = [
    {"a": 1, "b": [1, 2, 3], "c": {"d": "x", "e": None}, "f": True},
    [3, 1, 2, 2, None, "b", "a", {"k": 1}, [0]],
    {"users": [{"name": "Ann", "age": 31, "tags": ["x", "y"]}, {"name": "bob", "age": 25, "tags": []},
               {"name": "Cy", "age": 31, "tags": ["y"]}], "meta": {"count": 3, "ok": True}},
    "Hello, World 123",
    [{"id": 1, "v": 10.5}, {"id": 2, "v": -3}, {"id": 1, "v": 0}, {"id": 3, "v": 1e3}],
    {"x": {"y": {"z": [1, {"w": 2}]}}, "n": None, "s": "a,b,,c", "num": 1.25},
    [[1, 2], [3, [4, [5]]], [], "str", {"o": [6]}],
    12.5,
    None,
    {"emoji": "é☃😀", "esc": "tab\there \"quote\" \\ nl\n", "empty": "", "zero": 0, "neg": -0.0},
]

CURATED = [
    # identity, fields, optional access
    ".", ".a", ".c.d", ".c.e", ".missing", ".b[0]", ".b[-1]", ".b[5]", ".c[\"d\"]", ".a?", ".[0]?",
    ".b[1:]", ".b[:-1]", ".s[2:5]", ".[2:4]", ".b[]", ".c[]", ".[]?", ".users[].name", ".users[1].tags[]?",
    ".a.b", ".a.b?", "try .a.b catch .", ".x.y.z[1].w", "..", "[..|numbers]", "[paths]", "[leaf_paths]",
    # construction
    "[.b[]|.*2]", "{a, f}", "{(.c.d): .a}", "{x: .b[]}", "{\"k\": 1, b}", "[.[]|type]", "{users: [.users[]|{name}]}",
    "[.a, .f, .c.e]", "{a: 1} + {b: 2}", "{a: {b: 1}} * {a: {c: 2}}", "[1,2,3] - [2]", "\"ab\" * 3", "\"a,b\" / \",\"",
    # arithmetic and comparison
    ".a + 1", ".num * 4", "10 / 4", "7 % 3", "-7 % 3", "5 % -2", "1 / 3", "[.[]|numbers] | add", ".b | add / length",
    "1 == 1.0", "[1,2] < [1,3]", "{} < []", "null < false", "\"a\" < \"b\"", "[3,1,2] | sort", "[{}, [], \"\", 0, null, true, false] | sort",
    ".a and .f", ".n or false", "[true, false, null, 0] | map(not)", ".a // 5", ".missing // \"d\"", "(false, null, 1) // 2",
    "[.[] // \"x\"]", "empty // 1", "1 / 0", "[1,2] | .[1.7]", "infinite", "-infinite | floor", "nan | isnan", "[nan] | sort",
    # conditionals
    "if .a == 1 then \"one\" else \"other\" end", "if . then 1 end", "[.[] | if type == \"number\" then . * 10 elif type == \"string\" then ascii_upcase else empty end]",
    "if empty then 1 else 2 end", "if (true, false) then 1 else 2 end",
    # reduce, foreach, limit, ranges
    "reduce .b[] as $x (0; . + $x)", "reduce range(5) as $i ([]; . + [$i * $i])", "[foreach .b[] as $x (0; . + $x)]",
    "[foreach range(5) as $i (null; $i; [$i, .])]", "[limit(3; range(10))]", "[first(range(5;10))]", "[range(0; 10; 3)]",
    "[range(5; 0; -2)]", "[.[]?] | length", "first(empty)", "[last(range(4))]", "nth(2; range(10))", "[until(. > 100; . * 2)]",
    "[while(. < 50; . * 3)]", "[limit(5; repeat(.*2))]", "[recurse(if . < 20 then . * 2 else empty end)]", "isvalid(error)",
    # variables, functions, closures
    ".a as $x | $x + 1", ". as [$a, $b] | {a: $a, b: $b}", ". as {a: $x, b: [$y]} | [$x, $y]", ".[] as [$a] ?// $a | $a",
    "def f: . + 1; [.b[] | f]", "def f(g): [g, g]; f(.a)", "def fac: if . <= 1 then 1 else . * (. - 1 | fac) end; [range(1;8) | fac]",
    "def f($n): . * $n; .a | f(3)", "def addvalue(f): f as $x | map(. + $x); [[1,2],[10,20]] | addvalue(.[0])",
    "$__loc__", "[.[] | numbers] as $n | $n | length", "def f: def g: 3; g; f",
    # paths and updates
    "path(.a)", "[path(..)]", "path(.b[1:])", "getpath([\"c\",\"d\"])", "setpath([\"c\",\"d\"]; 5)", "delpaths([[\"a\"],[\"b\",0]])",
    "del(.b[0, 2])", "del(.[] | select(. == 2))", "to_entries", "from_entries", "with_entries(.value |= tostring)",
    ".a |= . + 1", ".b[] += 10", ".c.d = \"y\"", ".b |= map(. * 2)", ".missing.deep = 1", ".b[1:2] = [\"x\",\"y\"]",
    ".[] |= (. // 0)", ".users[] |= {name}", ".a //= 3", ".c.e //= \"dflt\"", "(.b[] | select(. > 1)) |= . * 100",
    "paths(type == \"number\")", "[paths(..)]", "pick(.c.d)", "[splits(\", \")]", "tostream", "[tostream] | fromstream(.[])",
    "fromstream(1 | truncate_stream([[0],1],[[1,0],2],[[1,0]],[[1]]))", "getpath([\"a\",\"b\"])", "to_entries | map(.key)",
    # string functions
    "length", "utf8bytelength", "ascii_downcase", "ascii_upcase", "explode", "explode | implode", "split(\" \")", "split(\", \")",
    "ltrimstr(\"Hello\")", "rtrimstr(\"123\")", "startswith(\"He\")", "endswith(\"3\")", "test(\"world\"; \"i\")", "[match(\"o\"; \"g\").offset]",
    "capture(\"(?<word>[A-Z][a-z]+)\")", "sub(\"o\"; \"0\")", "gsub(\"[aeiou]\"; \"*\")", "[scan(\"[0-9]\")]", "ascii", "tojson", "tojson | fromjson",
    "@base64", "@base64 | @base64d", "@uri", "@html", "@sh", "@json", "@text", "[.b[]] | @csv", "[.b[]] | @tsv", "\"x=\\(.a) y=\\(.b)\"",
    "@base64 \"v=\\(.)\"", "indices(\"l\")", "index(\"o\")", "rindex(\"o\")", "[.[]|strings] | join(\"-\")", "ltrimstr(1)", "tostring", "tonumber? // \"nan\"",
    "\"10\" | tonumber", "[.[] | tostring]", "trim", "ltrim", "rtrim", "splits(\"l+\")", "test(\"\\\\d+\")", "ascii_downcase | test(\"hello\")",
    # arrays and objects
    "keys", "keys_unsorted", "has(\"a\")", "has(1)", "[.[] | numbers] | min", "max", "min_by(.v)", "max_by(.id)", "unique", "unique_by(.id)",
    "group_by(.id)", "sort_by(.v)", "sort_by(.id, -.v)", "reverse", "flatten", "flatten(1)", "contains({a: 1})", "contains([\"b\"])", "inside({\"a\":1,\"x\":2})",
    "map(.v)", "map_values(. + 1)", "add", "any", "all", "any(. > 2)", "all(type == \"object\")", "transpose", "[.[] | arrays] | combinations | tostring",
    "[combinations(2)]", "length", "in({\"a\":1})", "indices(2)", "indices([1,2])", "index(2)", "input_line_number", "splits(\"a\")",
    "walk(if type == \"number\" then . + 1 else . end)", "env | type", "builtins | length > 10", "to_entries[] | select(.value == null) | .key",
    "[.[] | objects]", "[.[] | iterables | length]", "[.[] | scalars]", "[.[] | booleans]", "[.[] | nulls]", "[.[] | values]",
    "getpath([\"users\",0,\"name\"])", "[.users[] | select(.age > 26) | .name]", ".users | map(select(.tags | length > 0)) | length",
    "abs", "[.[] | numbers | abs]", "toarray", "have_literal_numbers", "[splits(\",\")]", "limit(0; 1, 2)", "getpath([0])",
    # math
    "floor", "ceil", "round", "sqrt", "pow(2; 10)", "log", "exp10", "fabs", "[.[] | numbers | floor]", ".num | significand", "1e1000",
    "[1.0, 1.5, 100000000000000000000] | tostring", "3.0", "0.1 + 0.2", "[.[] | numbers] | sort | .[length/2|floor]",
    # errors and control
    "error(\"boom\")", "try error(\"boom\") catch .", "try (1/0) catch .", ".[] | try error catch .", "try error({a:1}) catch .a",
    "label $out | foreach .b[] as $x (0; . + $x; if . > 2 then ., break $out else . end)", "[.[] | try if . == 2 then error(\"two\") else . end catch \"caught\"]",
    "error", "error(null)", "try error(null) catch .", ".a.b.c = 1", "{} | .a += 1", "[] | first", "null | not", "{} | keys | length",
    "\"abc\" | .[1:2]", "\"x\" * 0", "[\"a\"] | implode", "tostream | select(length == 2)", "getpath([\"a\"]) = 1", "halt_error",
    "input", "[inputs]", "$ENV | type", "splits(1)", "@base32", "@base32 | @base32d", "ltrimstr(\"x\") | length", "[limit(-1; 1, 2)]",
    "getpath([1])", "tojson | length", "ascii(65)", "[.[] | type] | unique", "debug", "stderr", "input_filename", "$__prog_name",
]

FLAG_SETS = [["-c"], ["-c"], ["-c"], ["-r"], ["-c", "-S"], ["-c", "-s"], ["-c", "-n"], ["--tab"], ["--indent", "1"],
             ["-c", "--arg", "v", "hi"], ["-c", "--argjson", "j", "{\"q\":[1,2]}"], ["-e", "-c"], ["-j"], ["-a", "-c"]]

ATOMS = [".", ".a", ".b", ".c", ".users", ".[0]", ".[]?", "keys?", "length?", "tostring", "type", "[.[]?]", "1", "\"s\"",
         "null", "true", "{}", "[]", ".[1:]?", "(.a // 0)", "to_entries?", "add?", "sort?", "reverse?", "unique?", "flatten?",
         "($v // 1)", "$__loc__.line", "[paths]?", "tojson", "ascii_downcase?", "map(type)?", "keys_unsorted?", "@base64?",
         "values", "numbers", "strings", "arrays", "objects", "first(.[]?)", "[limit(2; .[]?)]", "any?", "all?"]
BINARY = [" | ", ", ", " + ", " - ", " * ", " // ", " == ", " < ", " and ", " or "]
UNARY = ["[{}]", "{{k: {}}}", "({})?", "try ({}) catch \"e\"", "select({})", "if {} then 1 else 2 end", "[{}] | length",
         "map({})?", "reduce .[]? as $x (0; . + 1) | {}", "{} as $y | $y", "def h: {}; h", "[.[]? | {}]", "path({})?",
         "first({})", "[limit(3; {})]", "label $o | {}", "{} | tostring"]


def random_program(rng: random.Random, depth: int = 0) -> str:
    if depth > 3 or rng.random() < 0.3:
        return rng.choice(ATOMS)
    if rng.random() < 0.5:
        return rng.choice(UNARY).format(random_program(rng, depth + 1))
    return "(" + random_program(rng, depth + 1) + rng.choice(BINARY) + random_program(rng, depth + 1) + ")"


def run(flags, program, stdin):
    try:
        done = subprocess.run([JQ, *flags, program], input=stdin, capture_output=True, text=True, timeout=3,
                              env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        return None
    stderr = done.stderr.strip().splitlines()
    return {"stdout": done.stdout, "exit": done.returncode, "stderr_first": stderr[0] if stderr else ""}


def case(flags, program, input_index):
    stdin = "" if "-n" in flags else json.dumps(INPUTS[input_index]) + "\n"
    if program in ("input", "[inputs]"):
        stdin = json.dumps(INPUTS[input_index]) + "\n" + json.dumps(INPUTS[(input_index + 1) % len(INPUTS)]) + "\n"
    got = run(flags, program, stdin)
    if got is None or len(got["stdout"]) > 20000:
        return None
    return {"flags": flags, "program": program, "stdin": stdin, **got}


def bucket(item) -> str:
    key = json.dumps([item["flags"], item["program"], item["stdin"]], sort_keys=True)
    return "public" if int(hashlib.sha256(key.encode()).hexdigest(), 16) % 3 == 0 else "hidden"


def main():
    rng = random.Random(20261128)
    cases = []
    for program in CURATED:
        for input_index in rng.sample(range(len(INPUTS)), 3):
            flags = rng.choice(FLAG_SETS)
            item = case(flags, program, input_index)
            if item:
                cases.append(item)
    for _ in range(4000):
        item = case(rng.choice(FLAG_SETS[:3] + FLAG_SETS[9:11]), random_program(rng), rng.randrange(len(INPUTS)))
        if item:
            cases.append(item)
    seen, out = set(), {"public": [], "hidden": []}
    for item in cases:
        key = json.dumps([item["flags"], item["program"], item["stdin"]])
        if key in seen:
            continue
        seen.add(key)
        out[bucket(item)].append(item)
    for name, items in out.items():
        path = HERE.parent / name / "cases.jsonl"
        path.write_text("".join(json.dumps(item, sort_keys=True) + "\n" for item in items))
        print(name, len(items), sum(1 for i in items if i["exit"] != 0), "with nonzero exit")
    print("jq", subprocess.run([JQ, "--version"], capture_output=True, text=True).stdout.strip())


if __name__ == "__main__":
    sys.exit(main())
