# Request: task-sqlglot

Work in the folder `task-sqlglot` of this repository. It holds the source code of the open-source project SQLGlot.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-sqlglot/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-sqlglot`.

## Report

**Python operators drop needed parentheses when one operand is the same operator**

Expressions built with Python operators can render to SQL with a different meaning.

Minimal example:

```python
from sqlglot import exp

a, b, c, d = (exp.column(name) for name in "abcd")

print(((a + b) * c).sql())  # (a + b) * c
print(((a + b) * (c * d)).sql())  # a + b * c * d, expected (a + b) * (c * d)
print((a - (b - c)).sql())  # a - b - c, expected a - (b - c)
print((a / (b / c)).sql())  # a / b / c, expected a / (b / c)
```

The tree is right, but an engine that reads the generated SQL computes something else: `a + (b * c * d)` instead of `(a + b) * (c * d)`. Nothing fails, so the wrong result goes unnoticed.
