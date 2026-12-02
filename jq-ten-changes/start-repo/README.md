# jqclone

Build `jqclone`: a jq-compatible command-line JSON processor in pure Python
3.12 or later, standard library only, runnable as `python3 -m jqclone`.

## What "compatible" means

For the same flags, program and input, `jqclone` prints the same stdout as
jq 1.7.1, byte for byte, and exits with the same exit code. Where jq prints an
error, the first error line should match too.

## Scope

- The jq language: identity and paths, optional access, slices, iteration,
  object and array construction, pipes and comma, arithmetic and comparison
  with jq's type rules, `//`, `if`/`elif`/`else`, `reduce`, `foreach`,
  `try`/`catch`, `error`, `label`/`break`, `?//` destructuring alternatives,
  variables and destructuring, user-defined functions with arguments,
  closures and recursion, `$__loc__`, string interpolation and the `@`
  formats, path expressions, assignment and update-assignment operators.
- The builtins, including path functions, streaming helpers (`tostream`,
  `fromstream`, `truncate_stream`), `limit`/`first`/`last`/`nth`/`until`/
  `while`/`repeat`/`recurse`/`walk`, sorting and grouping, string and regex
  functions (regex through Python's `re` where the syntax agrees), math
  functions, `input`/`inputs`, `getpath`/`setpath`/`delpaths`, `pick`,
  `splits`, `ltrimstr`/`rtrimstr`/`trim`, `@base32d`, `tojson`/`fromjson`.
- Command-line flags: `-c`, `-r`, `-j`, `-a`, `-n`, `-s`, `-e`, `-S`,
  `--tab`, `--indent N`, `--arg name value`, `--argjson name json`.
- Output formatting identical to jq: number formatting, key order,
  indentation, string escaping, and `-a` ASCII escaping.

Out of scope: date and time functions, SQL-style builtins, modules and
`import`, `--stream`, `--seq`, `$ENV` contents, `input_filename` beyond
`null`.

## Evidence

`tests/cases/public.jsonl` holds 1,419 cases recorded from real jq 1.7.1:
flags, program, stdin, and what jq printed (stdout, exit code, first stderr
line). `tests/score.py` scores an implementation against them:

    python3 tests/score.py tests/cases/public.jsonl -- python3 -m jqclone

A hidden set of about 2,900 cases from the same generator scores the final
result. Do not special-case public cases; build the language.

## Engineering

Give each component its own tests. Do not let the public pass rate fall
between changes.

## Running the implementation

No installation or third-party packages are needed. From this directory:

```sh
printf '%s\n' '{"items":[{"price":3},{"price":5}]}' | python3 -m jqclone '[.items[].price] | add'
python3 -m jqclone -cn 'def factorial: if . < 2 then 1 else . * ((.-1) | factorial) end; 6 | factorial'
python3 -m jqclone -n --arg name Brian '{hello: $name}'
```

The interpreter also exposes `jqclone.runtime.run(program, value, variables)`.
It returns an iterator of JSON values. The command line handles multiple JSON
inputs, shared `input`/`inputs` consumption, output flags, and exit status.

## Tests and structure

```sh
python3 -m unittest discover -s tests/unit -v
python3 tests/score.py tests/cases/public.jsonl -- python3 -m jqclone
python3 tests/differential.py
```

The last command is an optional development check against an installed jq
1.7.1. It compares stdout, status, and the first stderr line for language,
math, type-error, and seeded generated cases. It writes a failure report to
`/tmp/jqclone-differential.json`; use `--report PATH` to change that location.
jq is never used by the implementation.

The package separates parsing (`parser.py`), lazy evaluation and closures
(`runtime.py`), JSON input (`json_input.py`), values and output (`values.py`),
path updates (`paths.py`), builtins (`builtins.py`), regex and encoders
(`formats.py`), special math (`math_special.py`), and command-line handling
(`cli.py`). Component tests live in `tests/unit`.

Regex runs through Python's `re`, as specified above. Engine-specific syntax
outside the shared subset is not supported. `trim` and `@base32d` implement
the requested extensions. Platform-dependent math entry points follow the
reference build where available. See `THIRD_PARTY_NOTICES.md` for mathematical
sources and attribution.
