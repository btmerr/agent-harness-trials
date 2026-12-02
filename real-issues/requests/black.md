# Request: task-black

Work in the folder `task-black` of this repository. It holds the source code of the open-source project Black.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-black/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-black`.

## Report

**INTERNAL ERROR when redundant parentheses are removed and two `# type: ignore` comments end up on one line**

**Describe the bug**

Black fails with `INTERNAL ERROR ... produced code that is not equivalent to the source` when it removes redundant parentheses around a right-hand side and both the last line inside the parentheses and the closing parenthesis have a `# type: ignore` comment. The file is left unformatted.

**To Reproduce**

Take this code:

```python
x = (
    f(a)  # type: ignore[arg-type]
)  # type: ignore[assignment]
```

And run it with these arguments:

```sh
$ black example.py
```

The resulting error is:

> error: cannot format example.py: INTERNAL ERROR: Black 26.10.2.dev98 on Python (CPython) 3.13.18 produced code that is not equivalent to the source. Please report a bug. This diff might be helpful: ...\blk_8bklel6t.log

The diff in the log:

```
--- src
+++ dst
@@ -33,8 +33,6 @@
         )  # /Call
     )  # /Assign
     type_ignores=
     TypeIgnore(
     )  # /TypeIgnore
-    TypeIgnore(
-    )  # /TypeIgnore
 )  # /Module
```

With `--fast` the output is:

```python
x = f(a)  # type: ignore[arg-type]  # type: ignore[assignment]
```

**Expected behavior**

Black formats the file and both comments stay valid `# type: ignore` comments. Leaving the code unchanged would do that. Black already leaves it unchanged when the parenthesized value is a name or an attribute access:

```python
x = (
    y  # type: ignore[arg-type]
)  # type: ignore[assignment]
```

The error needs a value that ends in a bracket. These also fail: `[a]`, `f(a).run`.

**Environment**

- Black's version: main (26.10.2.dev98), also 26.10.1
- OS and Python version: Windows 11, Python 3.13.18

**Additional context**

I hit this when running Black on an installed copy of PyTorch: `torch/_inductor/output_code.py` has this statement, and Black cannot format the file because of it.

```python
            current_callable = (
                torch._C._aoti.AOTIModelContainerRunnerCuda(  # type: ignore[call-arg]
                    current_callable,
                    1,
                    self.device_type,
                    "",
                    True,
                ).run  # type: ignore[attr-defined]
            )  # type: ignore[attr-defined]
```
