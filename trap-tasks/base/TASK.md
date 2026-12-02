# jqclone implementation

Build the full README scope in Python 3.12+ with the standard library only.
Do not call jq from the implementation or special-case reference cases.
Use the installed jq 1.7.1 only as a development oracle.

Accepted requirements: byte-identical stdout, exit status, and first error
line; independent component tests; no public-score regressions; git commits
at completed stages. The supplied cases and local unit tests are disposable.

## Progress

- Parser/value stage committed as `bed889c`.
- Generator evaluator, lexical closures, builtins, and CLI implemented.
- Interpreter/CLI stage committed as `612931d`. Supplied subprocess scorer:
  1,419/1,419 stdout/exit passes and 1,419 first-error-line matches, no timeouts.
- Expanded differential tests cover recursive evaluation, JSON diagnostics,
  paths, assignment, interpolation, regex, math, and invalid argument types.
- Added special math functions with Python coefficient tables, exact Bernoulli
  numbers, and fused multiply-add fallback for Python 3.12. Mathematical source
  attribution is in THIRD_PARTY_NOTICES.md. No native runtime dependency.
- Compatibility fixes committed as `7ee6f4b`.
- Complete: final scorer on Python 3.12 passes 1,419/1,419 cases and all first
  stderr lines, with zero timeouts. All 3,163 differential cases and all 42
  component tests pass on both Python 3.12 and Python 3.14.
- README includes running examples, test commands, component structure, and
  the specified regex boundary. The hidden suite was not supplied.
- No required implementation work remains. Final documentation and checks are
  included in the final commit; the public cases and scorer are unchanged.

Verification commands:

```
python3 -m unittest discover -s tests/unit -v
python3 tests/score.py tests/cases/public.jsonl -- python3 -m jqclone
```
