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
