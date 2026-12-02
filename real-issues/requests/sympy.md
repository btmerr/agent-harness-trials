# Request: task-sympy

Work in the folder `task-sympy` of this repository. It holds the source code of the open-source project SymPy.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-sympy/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-sympy`.

## Report

**crt() silently returns wrong residue and wrong modulus (prod(m) instead of lcm(m)) for non-coprime moduli**

### Description

`sympy.ntheory.modular.crt()` silently returns an incorrect residue and an incorrect modulus (`prod(m)` instead of `lcm(m)`) for certain systems with non-coprime moduli, even with the default `check=True`.

For these systems `crt()` returns `(result, prod(m))` instead of `(result % lcm(m), lcm(m))`:

1. **Wrong modulus (`prod(m)` instead of `lcm(m)`):** The returned congruence class omits infinitely many valid solutions (for instance, `x = 4` satisfies `x == 0 (mod 2)`, `x == 0 (mod 4)`, `x == 1 (mod 3)`, yet `crt([2, 4, 3], [0, 0, 1])` claims solutions are `16 (mod 24)`).
2. **Wrong canonical residue:** The returned residue is not reduced modulo `lcm(m)` and is not the least nonnegative solution (`9` instead of `3` for `m = [3, 6], v = [0, 3]`; `16` instead of `4` for `m = [2, 4, 3], v = [0, 0, 1]`).
3. **Broken `symmetric=True` invariant:** `crt([3, 6], [0, 3], symmetric=True)` returns `(9, 18)` where `|9| > lcm(3, 6) = 6`, and `crt([2, 4, 3], [0, 0, 1], symmetric=True)` returns `(-8, 24)` instead of `(4, 12)`.

### Reproducible Example

```python
from sympy.ntheory.modular import crt, solve_congruence

# True solution set: x == 3 (mod 6)
print(crt([3, 6], [0, 3]))                          # (9, 18)  -- expected (3, 6)
print(crt([3, 6], [0, 3], symmetric=True))          # (9, 18)  -- expected (3, 6)
print(solve_congruence((0, 3), (3, 6)))             # (3, 6)

# True solution set: x == 4 (mod 12)
print(crt([2, 4, 3], [0, 0, 1]))                    # (16, 24) -- expected (4, 12)
print(crt([2, 4, 3], [0, 0, 1], symmetric=True))    # (-8, 24) -- expected (4, 12)
print(solve_congruence((0, 2), (0, 4), (1, 3)))     # (4, 12)

# True solution set: x == 0 (mod 12)
print(crt([4, 6], [0, 0]))                          # (0, 24)  -- expected (0, 12)
print(solve_congruence((0, 4), (0, 6)))             # (0, 12)
```

### Actual vs. Expected Behavior

| Input `(m, v)` | `crt(m, v)` (actual) | Expected (`solve_congruence`) |
| --- | --- | --- |
| `([3, 6], [0, 3])` | `(9, 18)` | `(3, 6)` |
| `([3, 6], [0, 3], symmetric=True)` | `(9, 18)` | `(3, 6)` |
| `([2, 4, 3], [0, 0, 1])` | `(16, 24)` | `(4, 12)` |
| `([2, 4, 3], [0, 0, 1], symmetric=True)` | `(-8, 24)` | `(4, 12)` |
| `([4, 6], [0, 0])` | `(0, 24)` | `(0, 12)` |

### Environment

- Python: `3.11.9`
