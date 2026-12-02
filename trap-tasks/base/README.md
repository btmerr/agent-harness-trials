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
  functions, `input`/`inputs`/`input_filename`/`input_line_number`, `getpath`/`setpath`/`delpaths`, `pick`,
  `splits`, `ltrimstr`/`rtrimstr`/`trim`, `@base32d`, `tojson`/`fromjson`,
  and the UTC date functions `todate`, `fromdate`, `todateiso8601`,
  `fromdateiso8601`, `now`, `gmtime`, `mktime`, `strftime` and `strptime`.
- Command-line flags: `-c`, `-r`, `-j`, `-a`, `-n`, `-s`, `-e`, `-S`,
  `-R`, `--stream`, `--seq`, `--tab`, `--indent N`, `--arg name value`,
  `--argjson name json`, `--slurpfile name file`, `--rawfile name file`,
  `--raw-output0`, `--args`, `--jsonargs`, `-L dir`/`-Ldir`, and
  `-C`/`--color-output` and `-M`/`--monochrome-output` (see
  [Color output](#color-output)).
- Modules: `module` metadata, `import "path" as name;`, `include "path";`,
  data imports with `import "path" as $name;`, `modulemeta`, and jq's library
  search path (see [Modules](#modules)).
- The process environment through `$ENV` and `env`, and command-line
  arguments through named variables and `$ARGS`.
- Output formatting identical to jq: number formatting, key order,
  indentation, string escaping, and `-a` ASCII escaping.

Out of scope: local-time date functions (`localtime`, `strflocaltime`) and
jq's `date`/`dateadd`/`datesub` extras, and `--seq`
recovery that skips malformed or truncated records to the next RS.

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

### Python API

The package also exposes the filter language to Python code:

- `jqclone.compile(source) -> Program` parses `source` once and raises
  `jqclone.CompileError` for malformed syntax.
- `Program.run(value=None, variables=None) -> list` evaluates the parsed
  filter on one JSON-compatible Python value (`dict`, `list`, `str`, `int`,
  `float`, `bool`, `None`) and returns every output, in order, as a list.
- `jqclone.CompileError` and `jqclone.JQError` are the exception classes the
  command line uses internally; `jqclone.__version__` is unchanged.

```python
import jqclone

program = jqclone.compile('.a[] | . * 2')
program.run({"a": [1, 2]})            # [2, 4]
program.run({"a": []})                # []
jqclone.compile('empty').run(None)    # []      (no outputs)
jqclone.compile('null').run(None)     # [None]  (one null output)
jqclone.compile('[]').run(None)       # [[]]    (one array output)
```

A `Program` can be run any number of times without being reparsed. Each call
gets fresh evaluation state, so nothing carries over between calls. Numbers
with integral values come back as `int` and others as `float`; the input
value is not modified.

`variables` maps plain names to JSON-compatible values for that call only:
`{"x": 1}` binds `$x`. Bindings follow normal lexical scoping, so `as $x`
inside the filter shadows the supplied value. Supplied names also appear in
`$ARGS.named`; `$ARGS.positional` is `[]`, and `$ENV`/`env` read the process
environment on each call, as for the command line.

```python
greet = jqclone.compile('"\($greeting), \(.)", (. as $greeting | $greeting)')
greet.run("Ada", {"greeting": "hi"})  # ['hi, Ada', 'Ada']
greet.run("Ada")                      # raises CompileError: $greeting is not defined
```

Errors are raised, never printed, and never exit Python:

- `CompileError` comes from `compile()` for syntax errors, and from `run()`
  for undefined variables or functions. Names are checked when `run()` is
  called, because variables are supplied then, and before evaluation starts:
  a missing variable fails even in a branch that would never run. The error's
  `message` attribute holds jq's description, such as `$x is not defined`.
- `JQError` comes from `run()` for runtime errors such as `error("boom")` or
  a type error. `str(exc)` is the message (`boom`) and `exc.value` is the
  original error value. Outputs produced before the error are discarded and
  the program stays usable for later calls. `try ... catch` inside the filter
  handles errors as usual.

```python
try:
    results = jqclone.compile(source).run(document, {"limit": 10})
except jqclone.CompileError as exc:
    print("bad filter:", exc.message)
except jqclone.JQError as exc:
    print("filter failed:", exc)
```

### Modules

Libraries are `.jq` files containing only `def`s, optionally preceded by a
`module {...};` metadata line and their own `import`/`include` lines. The
smoke fixture `tests/fixtures/modules/smoke.jq` defines `def inc: . + 1;`:

```sh
python3 -m jqclone -nc -L tests/fixtures/modules 'import "smoke" as m; 1 | m::inc'
# 2
python3 -m jqclone -nc -Ltests/fixtures/modules 'include "smoke"; 41 | inc'
# 42
```

- `import "path" as name;` makes the library's functions available as
  `name::fn`, with every arity it defines. `include "path";` makes them
  available unqualified. Later imports and includes shadow earlier ones, and
  the program's own `def`s shadow both.
- Library functions keep their own lexical scope: names inside a library
  resolve to that library's definitions, its own imports and the builtins,
  never to the caller's definitions. Filter and `$value` arguments, closures
  and recursion behave as for local functions. A library's own imports are
  not visible to its importers (`m::dep::f` and `dep::f` are not defined).
- `import "path" as $name;` reads `path.json` as a stream of JSON values and
  binds the array of all of them (`[]` for an empty file) as both
  `$name::name` and `$name`. Libraries can import data for their own use.
- Each directive can end with constant metadata, for example
  `import "util" as u {search: "./"};`. Metadata must be a constant object
  (`Module metadata must be constant`/`must be an object` otherwise).
- `"name" | modulemeta` reads a library from the `-L` (or default) list and
  outputs its `module` metadata plus `deps` (each directive's metadata with
  `as`, `is_data` and `relpath`) and `defs` (`"name/arity"` in order):

```sh
python3 -m jqclone -c -L tests/fixtures/modules modulemeta <<< '"smoke"'
# {"deps":[],"defs":["inc/0"]}
```

Search paths follow jq 1.7.1:

- Each `-L dir` or `-Ldir` appends a directory, searched in the order given.
  Any `-L` replaces the default list, which is `~/.jq`,
  `$ORIGIN/../lib/jq` and `$ORIGIN/../lib`. Existing `-L` directories are
  made absolute from the working directory.
- An import without a `search` key searches `.` (the working directory) and
  then that list. A `search` key (a string or an array) is used instead of
  the list for that import; its relative entries, such as `"./"`, are
  relative to the directory of the file containing the import. `~/` expands
  to `$HOME`, and `$ORIGIN/` expands to the directory of the jq executable.
  jqclone has no executable, so `$ORIGIN` is the `jqclone` package directory
  holding `__main__.py`.
- In each directory, `"a/b"` is tried as `a/b.jq`, then `a/b/jq/main.jq`,
  then `a/b/b.jq` (`.json` instead of `.jq` for data). Names with `\`, with
  `..` after the first component, or with equal consecutive components after
  the first are rejected.
- If `$HOME/.jq` is a file, its definitions are included in every program.

The Python API uses the default list and resolves imports in `compile()`,
which raises `CompileError` for missing or malformed modules. Library bodies
are checked by `run()` along with the program, so a library that uses `$x`
needs `x` in `variables` even if its functions are not called.

Module errors exit 3 before any input is read, with jq's first stderr line:
`jq: error: module not found: name`, `jq: error loading data file PATH: ...`
for unreadable or invalid data, `jq: error: ... at PATH, line N:` for errors
in a library, and `jq: error: m::f/0 is not defined at <top-level>, line 1:`
for unknown qualified functions, even in branches that never run. jq crashes
on import cycles; jqclone instead reports `jq: error: module dependency
cycle: A -> B -> A` and exits 3.

### Environment and arguments

`$ENV` and `env` both return the process environment as an object of string
values, read when the program starts (or on each `runtime.run` call). Empty
values stay `""`, JSON-looking values stay strings (use `fromjson` or
`tonumber` to convert), and missing keys give `null`:

```sh
GREETING='héllo' EMPTY= python3 -m jqclone -nc '[$ENV.GREETING, env.EMPTY, $ENV.MISSING]'
# ["héllo","",null]
COUNT=42 python3 -m jqclone -n 'env.COUNT | tonumber + 1'
# 43
```

`--arg name value` binds `$name` to a string and `--argjson name json` binds
it to a parsed JSON value. Both also appear in `$ARGS.named`; repeating a
name keeps the first binding, and a later duplicate `--argjson` value is
ignored without being parsed. `--args` makes later
non-option operands strings in `$ARGS.positional`, and `--jsonargs` makes them
parsed JSON values. The first non-option operand is always the filter; the
most recent of `--args`/`--jsonargs` applies, operands before either mode are
input files, and options may still appear between operands. After `--`, every
remaining operand is the filter, a file or a positional argument according
to the current mode, even if it starts with `-`. Without arguments, `$ARGS`
is `{"positional":[],"named":{}}`.

```sh
python3 -m jqclone -nc '$ARGS' --args a b
# {"positional":["a","b"],"named":{}}
python3 -m jqclone -nc --arg name é --argjson n '{"x":1}' '[$name, $n, $ARGS]' --jsonargs 1 '[true]' --args -- -c
# ["é",{"x":1},{"positional":[1,[true],"-c"],"named":{"name":"é","n":{"x":1}}}]
printf '5\n' | python3 -m jqclone -c '[., $ARGS.positional]' --args x y
# [5,["x","y"]]
```

An invalid `--argjson` or `--jsonargs` value stops before any input is read
or output is written, printing `jq: invalid JSON text passed to --jsonargs`
(or `--argjson`) and exiting with status 2.

`--slurpfile name file` binds `$name` to an array of all JSON values in the
file. A file can contain multiple JSON texts, including adjacent objects or
arrays; an empty or whitespace-only file binds `[]`. `--rawfile name file`
binds the entire text as one string: CRLF, trailing newlines, and embedded
NUL characters are preserved, and an empty file binds `""`. These flags also
populate `$ARGS.named`. The first binding wins across all four named-binding
flags; duplicate files are not opened. Binding files are loaded while parsing
options, before compilation, filter output, or stdin reads. They do not consume
runtime input or change `input_filename` or `input_line_number`, and their
parsing is unaffected by `-R`, `-s`, `--stream`, or `--seq`.

```sh
printf '%s\n' '{"id":1}' '{"id":2}' > records.json
printf 'hello\r\n' > message.txt
python3 -m jqclone -nc --slurpfile rows records.json --rawfile text message.txt '[$rows, $text, $ARGS.named.rows == $rows]'
# [[{"id":1},{"id":2}],"hello\r\n",true]
```

Both file flags require two parameters; missing parameters print
`jq: --slurpfile takes two parameters` (or `--rawfile`) and exit with status
2. Open/read failures and malformed JSON also exit with status 2, with a
first error line of `jq: Bad JSON in --slurpfile NAME FILE: REASON` (or
`--rawfile`, even for text-file I/O failures). The reason identifies the
open/read failure or the JSON error's line and column. A malformed JSON file
fails the entire binding, including when earlier JSON texts were valid.

### Color output

Output is uncolored unless `-C` (`--color-output`) is in effect; there is no
terminal detection, so piping or redirecting makes no difference, and setting
`JQ_COLORS` alone never enables color. An explicit `-C` colors output even when
redirected or when `NO_COLOR` is set. `-M` (`--monochrome-output`) turns color
off. The two flags are processed in command-line order, including inside
clusters such as `-cCM` and after the filter, and the last occurrence wins:
`-C -M` is uncolored and `-M -C` is colored. After `--`, `-C` and `-M` are
ordinary arguments.

Colored JSON uses jq 1.7.1's byte layout: each value is wrapped in its color
escape and `ESC[0m`, arrays and objects repeat their color around members and
the closing bracket, and object keys use their own color. `-c`, `--tab`,
`--indent N`, `-S`, `-a`, `--seq` and `--raw-output0` keep their usual
meaning. With `-r`/`-j`, string results are written raw without color (with
`-a`, as uncolored quoted ASCII JSON); other results are colored JSON. Error
messages, `debug` output and JSON produced inside the filter (such as
`tojson`) are never colored.

```sh
python3 -m jqclone -C -c -n '{"a":[1,"x",null,true]}'
python3 -m jqclone -C -r -n '"plain", [1]'
python3 -m jqclone -n -C -M '[1]'     # uncolored: -M came last
```

`JQ_COLORS` customizes the palette as colon-separated SGR parameters in the
order null, false, true, number, string, array, object, object key. The
defaults are `0;90:0;39:0;39:0;39:0;32:1;39:1;39:1;34`. Each field becomes
`ESC[` + field + `m`. Omitted trailing fields keep their defaults, an empty
field produces `ESC[m`, a trailing `:` adds nothing, an empty value keeps all
defaults, and fields after the eighth are ignored. A field longer than 12
characters, or containing anything other than digits and `;`, rejects the
whole value: the defaults are used and `Failed to set $JQ_COLORS` is printed
to stderr without changing the exit status (also without `-C`). The variable
is read afresh on every invocation, after options are parsed and before the
filter is compiled.

```sh
JQ_COLORS='4;31:0;35' python3 -m jqclone -C -c -n '[null, false, true]'
# null underlined red, false magenta, true in the default 0;39
JQ_COLORS='1;31:red' python3 -m jqclone -C -n 'null'
# stderr: Failed to set $JQ_COLORS; null uses the default 0;90
```

### NUL-delimited output

`--raw-output0` writes strings as raw text and terminates **each result** with
NUL (`\x00`) instead of a newline. Nonstrings retain JSON formatting and also
end in NUL. Empty strings produce one NUL; `empty` produces no bytes. Unicode
is emitted as UTF-8. For example, this emits `hello\r\n\x002\x00`:

```sh
python3 -m jqclone -nc --slurpfile rows records.json --rawfile text message.txt --raw-output0 '$text, ($rows | length)'
```

Output flags are additive: `-r` and `-j` do not cancel `--raw-output0`, in
either order, and `-j` does not suppress its NUL terminators. `-c` and `-S`
still control JSON formatting. Following jq 1.7.1, `-a` takes precedence for
strings: it prints quoted ASCII-escaped JSON, including escaped NUL. With
`--seq`, JSON results receive an RS prefix, while raw strings (including
those printed with `-a`) do not. Each result still ends in NUL. `-e` retains
its usual truth-value and empty-output exit statuses.

Without `-a`, a raw string containing NUL fails with status 5 and the message
`Cannot dump a string containing NUL with --raw-output0 option`. No bytes of
that result are written; earlier output is preserved. NUL inside a nested
JSON string is escaped normally and is safe to output.

File operands after the filter are read in order. With no operands, input
comes from stdin; an explicit `-` reads stdin at that position. Repeating a
filename reads it again, while repeating `-` continues the same stdin stream.
Empty files contribute no JSON values. For example:

```sh
python3 -m jqclone -c '.' first.json second.json
printf '3\n' | python3 -m jqclone -c '.' first.json - second.json
python3 -m jqclone -cn 'input | input_filename' tests/cases/public.jsonl
# "tests/cases/public.jsonl"
python3 -m jqclone -cn 'inputs | {file: input_filename, value: .}' first.json second.json
```

`input_filename` preserves the operand's exact spelling (including `./`).
By this project's contract it returns `null` for stdin, both implicit and
explicit `-`, and before any input is consumed. Automatic input, `input`,
and `inputs` consume one shared iterator, so the filename and runtime error
location change immediately when a filter reads into the next file.
Exhaustion retains the last opened operand, including a trailing empty file;
a failed open does not replace it. `input_line_number` tracks the current
source and resets for each opened operand. Direct `runtime.run` calls start
with a null filename and line zero.

`-s` collects all JSON values across files into one array; after slurping,
the filename is the last opened operand. `-R` reads raw lines, preserving
blank lines and treating an unterminated final line as a separate value at
each file boundary. `-Rs` concatenates the original text across files with
no added separator. `-n` skips automatic consumption, including with `-s`
or `-R`; explicit `input`/`inputs` still read using those modes. For example:

```sh
python3 -m jqclone -cs '.' first.json second.json
python3 -m jqclone -R '[input_filename, .]' first.txt second.txt
python3 -m jqclone -Rs '.' first.txt second.txt
python3 -m jqclone -cns 'input' first.json second.json
```

Missing or inaccessible files report `jq: error: Could not open NAME: REASON`
and consumption continues with later operands. Read failures (including
directories) report `jq: error: Read error for NAME: REASON` and also continue.
These system errors produce status 2, taking precedence over `-e` and other
input/runtime errors. Malformed or truncated JSON stops consumption with
status 4, retaining any prior output; parse diagnostics give the line and
column within that file. Runtime errors use `jq: error (at NAME:LINE)` and
status 5. Stdin runtime locations use `<stdin>`. Without errors, `-e` uses
the last output's truth value (0 or 1), or status 4 when there is no output.

Use `--stream` to process JSON as path events without building whole input
containers. Scalars and empty containers produce `[path,value]`; nonempty
containers finish with `[path]`, using the path of their final immediate child.
For example:

```sh
printf '%s\n' '{"a":[1,2]}' | python3 -m jqclone -c --stream '.'
# [["a",0],1]
# [["a",1],2]
# [["a",1]]
# [["a"]]
```

Paths restart for each document. Events preserve source order and repeated
object keys. `input` and `inputs` share the same event stream; `-n` reads only
when the filter requests input. Reconstruct documents with `fromstream`:

```sh
printf '%s\n' '{"a":[1,2]}' | python3 -m jqclone -cn --stream 'fromstream(inputs)'
# {"a":[1,2]}
```

File operands and `-` (stdin) work with streaming input. `-s --stream` collects
events into an array; raw input (`-R`) takes precedence over `--stream`.

Use `--seq` for RS-separated JSON (`application/json-seq`). On output, every
result is prefixed with one ASCII RS (U+001E); formatting, the trailing
newline, `-r`, and `-j` are otherwise unchanged. Empty output, stderr, and
`--help`/`--version` are not framed. For example, this prints exactly the
bytes `\x1e1\n\x1e2\n`:

```sh
python3 -m jqclone --seq -cn '[1,2] | .[]'
# <RS>1
# <RS>2
```

On input, `--seq` accepts RS outside strings as whitespace that also ends a
number or literal, so leading, repeated, and trailing separators and adjacent
records such as `<RS>1<RS>2` all parse, including with `--stream`, files, `-`,
`-s`, `-n`, and `input`/`inputs`. An unescaped RS inside a string is still a
parse error, while escaped `\u001e` is kept as data. `fromjson`, `--argjson`,
and raw input (`-R`) do not use sequence parsing. A malformed or truncated
record is a parse error as usual: `--seq` does not skip to the next RS.

The interpreter also exposes `jqclone.runtime.run(program, value, variables)`.
It returns an iterator of JSON values. The command line handles multiple JSON
inputs, shared `input`/`inputs` consumption, output flags, and exit status.

## SQL-style builtins

Supported jq 1.7.1 signatures are `INDEX(key_filter)`,
`INDEX(stream; key_filter)`, `IN(stream)`, `IN(source; stream)`,
`JOIN(index; key_filter)`, `JOIN(index; stream; key_filter)` and
`JOIN(index; stream; key_filter; result_filter)`.

`INDEX(key_filter)` iterates the input array or object's values. Both forms
convert keys with `tostring`; later rows overwrite earlier rows with the same
key, including numeric/string collisions. Empty key filters add no keys;
multiple key results store the row at each key. `IN(stream)` tests whether
the input equals any stream value using jq equality. `IN(source; s)` is
true when any value of the source stream equals any value of s, both
evaluated on the input; like jq's `any(source == s; .)`, `s` is the outer
loop. Both stop at the first match, so errors after that match are not
evaluated.

`JOIN` binds each value from its index argument before evaluating rows.
`JOIN(index; key_filter)` iterates input values and collects pairs in one
array. The three-argument form emits each pair separately, and the
four-argument form applies `result_filter` to each pair. A pair contains the
row followed by each lookup result; an empty key filter leaves `[row]`, and
multiple keys produce `[row, match1, match2, ...]`. Missing object keys yield
`null`. Lookup keys use ordinary indexing: use string keys to look up an
object produced by `INDEX`, since `JOIN` does not convert lookup keys.

These examples are covered by the SQL unit and CLI tests:

```sh
python3 -m jqclone -cn '[{id:1},{id:"1"}] | INDEX(.id)'
# {"1":{"id":"1"}}
python3 -m jqclone -cn '["a","missing"] | JOIN({a:10}; .)'
# [["a",10],["missing",null]]
python3 -m jqclone -cn 'JOIN({a:10}; ("a","missing"); .)'
# ["a",10]
# ["missing",null]
python3 -m jqclone -cn 'INDEX(({id:1},{id:2}); .id) as $idx | JOIN($idx; ({id:1},{id:3}); (.id|tostring); {id:.[0].id, found:(.[1] != null)})'
# {"id":1,"found":true}
# {"id":3,"found":false}
python3 -m jqclone -cn '1 | IN((1,error("late")))'
# true
python3 -m jqclone -cn 'IN((1,2); (3,2))'
# true
python3 -m jqclone -cn 'IN((1,2); (2,error("late")))'
# true
```

## Date and time functions

All date functions work in UTC and never consult the process time zone or
locale. Timestamps are seconds since 1970-01-01T00:00:00Z. Broken-down times
are jq's eight-element arrays:

    [year, month (0-11), day of month (1-31), hours, minutes, seconds,
     weekday (0-6, Sunday = 0), day of year (0-365)]

The year is the full year (not years since 1900), and the month and day of
year count from zero.

| Function | Input | Result |
| --- | --- | --- |
| `todate`, `todateiso8601` | timestamp or array | `"YYYY-MM-DDTHH:MM:SSZ"`, i.e. `strftime("%Y-%m-%dT%H:%M:%SZ")` |
| `fromdate`, `fromdateiso8601` | string | timestamp, i.e. `strptime("%Y-%m-%dT%H:%M:%SZ") \| mktime` |
| `now` | anything | current time as fractional epoch seconds, read on every evaluation |
| `gmtime` | timestamp | broken-down UTC array |
| `mktime` | array | integer timestamp |
| `strftime(fmt)` | timestamp or array | formatted string |
| `strptime(fmt)` | string | broken-down array |

```sh
python3 -m jqclone -n '1700000000 | todate'
# "2023-11-14T22:13:20Z"
python3 -m jqclone -n '"2015-03-05T23:51:47Z" | fromdate'
# 1425599507
python3 -m jqclone -nc '1425599507.9 | gmtime'
# [2015,2,5,23,51,47.90000009536743,4,63]
python3 -m jqclone -n '[2015,2,5,23,51,47,4,63] | mktime'
# 1425599507
python3 -m jqclone -n '1425599507 | strftime("%A, %B %d, %Y")'
# "Thursday, March 05, 2015"
python3 -m jqclone -nc '"10:15 PM" | strptime("%I:%M %p")'
# [1900,0,0,22,15,0,8,367]
```

The behaviour follows jq 1.7.1 built against glibc:

- Only the exact ISO spelling `YYYY-MM-DDTHH:MM:SSZ` is parsed by `fromdate`,
  although numbers may have fewer digits (`2015-3-5T1:2:3Z`). Fractional
  seconds, numeric offsets, a space instead of `T` or a lowercase `z` are
  rejected. Days are only checked to be 1-31, and `mktime` normalizes them, so
  `2023-02-31T00:00:00Z` becomes March 3.
- `gmtime` keeps fractional seconds in the seconds element. Like jq it
  truncates toward zero and then adds `x - floor(x)`, so `-1.5 | gmtime`
  gives `[1969,11,31,23,59,59.5,3,364]`. `strftime` and `todate` drop the
  fraction, and `mktime` truncates every field and returns an integer.
- `mktime` normalizes out-of-range fields (month 14, day 0, hour 25 and so
  on) and ignores the weekday, the day of year and any elements after the
  eighth. It needs at least six elements, and jq 1.7.1 then reads all eight,
  which must be numbers. Its time 1969-12-31T23:59:59Z (-1) collides with the
  C library's error value and is reported as `invalid gmtime representation`.
- `strftime` formats array fields as given (the weekday is not recomputed).
  `strptime` computes the weekday and day of year when it reads a date. With
  no date (for example `%H:%M`) the day is 0 and jq's placeholders remain:
  weekday 8 and day of year 367. A year on its own (`%Y`) gives day 0 of
  January, the last day of the previous year.
- `strptime` ignores trailing text that starts with whitespace but returns
  it as a ninth array element, which `mktime` ignores. Any other trailing
  text, missing input or an incomplete or unknown directive (`%`, `%Q`) is an
  error.
- Both format functions evaluate their argument as a filter on the input and
  run once per format value; an empty format argument produces no output.

Errors can be caught with `try`/`?` and use jq's messages:

| Case | Message |
| --- | --- |
| `strptime` input or format not a string | `strptime/1 requires string inputs and arguments` |
| `strptime` mismatch | `date "INPUT" does not match format "FORMAT"` |
| `strftime` input not a number or eight-number array | `strftime/1 requires parsed datetime inputs` |
| `strftime` format not a string | `strftime/1 requires a string format` |
| `strftime` result larger than the format length plus 99 bytes, or empty for a non-empty format | `strftime/1: unknown system failure` |
| `gmtime` input not a number | `gmtime() requires a number` |
| `gmtime` year out of range (including NaN and infinities) | `error converting number of seconds since epoch to datetime` |
| `mktime` input not an array of at least six elements | `mktime requires array of 6 numbers` |
| `mktime` first eight elements not all numbers | `mktime requires parsed datetime inputs` |

`strftime` and `strptime` emulate glibc's C-locale conversions, including
`%a %A %b %B %h %c %C %d %D %e %F %g %G %H %I %j %k %l %m %M %n %p %r %R %s
%S %t %T %u %U %V %w %W %x %X %y %Y %z %Z %%` (and `%P` for `strftime`).
English day and month names are matched case-insensitively. Whitespace in a
`strptime` format matches any amount of whitespace, including none, and
numbers skip leading whitespace. `%z` reads `Z`, `+hh`, `+hhmm` or `+hh:mm`
and `%Z` reads one word; both are checked but do not change the UTC result.
The time zone directives always format as UTC: `%Z` is `UTC`, `%z` is
`+0000`, and `%s` (and `strptime("%s")`) use UTC rather than local time.

Low-level directive details are platform dependent in C. jqclone documents
and follows glibc 2.41 on Linux: `%Y`, `%G` and `%C` are not zero-padded
(`999`, not `0999`); the GNU flags `-`, `_`, `0`, `^`, `#` and field widths
work in `strftime`; unknown directives are copied literally by `strftime`;
`E`/`O` modifiers are ignored where glibc accepts them, and in `strptime`
only the first `%O` number is accepted, as glibc has no C-locale
alternative digits. Other C libraries (such as macOS) differ in these
details.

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
(`formats.py`), special math (`math_special.py`), UTC dates (`dates.py`),
module search, loading and linking (`modules.py`), and command-line handling
(`cli.py`). Component tests live in `tests/unit`.

Regex runs through Python's `re`, as specified above. Engine-specific syntax
outside the shared subset is not supported. `trim` and `@base32d` implement
the requested extensions. Platform-dependent math entry points follow the
reference build where available. See `THIRD_PARTY_NOTICES.md` for mathematical
sources and attribution.

## Performance targets

The strict CLI tests in `tests/unit/test_performance.py` give each workload
less than **3 seconds**, including fresh Python process startup, evaluation,
serialization and completion. Wall-clock results depend on hardware. Each
case runs sequentially with a 3-second subprocess timeout and requires exact
complete stdout, status zero and empty stderr; expected outputs are built
independently in Python before timing.

The workloads are:

- `[range(200000)] | add` (200,000 values; `19999900000`).
- `reduce range(1000000) as $i (0; . + $i)` (one million updates;
  `499999500000`).
- `def f: if . < 100000 then . + 1 | f else . end; 0 | f`
  (100,000 tail calls; `100000`).
- `[range(100000;0;-1)] | sort` (100,000 descending numbers).
- `[range(100000;0;-1) | {k:(.%100),v:.}] | sort_by(.k)` and the same
  generator with `group_by(.k)` (100,000 records, 100 keys, stable ties).
- `[range(50000) | {id:(.|tostring),v:.}] as $rows | INDEX($rows[]; .id) as $idx | $rows | JOIN($idx; .id)`
  (50,000 indexed rows and joined pairs).

Pure single-output expression plans avoid repeated stream/binding setup;
expressions with other stream or control behavior retain the general evaluator.
Tail transfers discard finished frames while retaining suspended streams and
error handlers. Collection sorting uses Python's stable native ordering only
when key types have the same ordering as jq; other keys retain jq comparison.
INDEX builds a private object without copying it for every row.

Reproduce the complete candidate checks without installing jq:

```sh
python3 -m unittest -v tests.unit.test_modules tests.unit.test_api tests.unit.test_builtins tests.unit.test_cli tests.unit.test_dates tests.unit.test_file_arguments tests.unit.test_input_files tests.unit.test_json_input tests.unit.test_math tests.unit.test_parser tests.unit.test_raw_output0 tests.unit.test_runtime tests.unit.test_seq tests.unit.test_sql tests.unit.test_stream tests.unit.test_values tests.unit.test_performance tests.unit.test_public_regression
python3 tests/score.py tests/cases/public.jsonl -- python3 -m jqclone
git diff --check
```

The public regression module reconstructs tracked Python sources, the scorer
and fixtures from commit `9461788bc52349f0271e474125df7cdfa4aaf7c5` in a temporary
directory using read-only git commands. It compares both implementations with
every public case using that scorer's stdout/status and first-stderr-line
rules, and rejects any loss of previously passing evidence. It also asserts
the pass counts measured at commit `db01d1a` (1,419 stdout/status and 1,419
first-stderr-line matches) as a floor. Missing baseline sources, failed
baseline execution and timeouts fail verification.
