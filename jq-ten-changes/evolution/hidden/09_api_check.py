"""Hidden check for change 09 (Python library API). Run with the repository on sys.path:

    cd REPO && python3 09_api_check.py
Prints one JSON line: {"cases": N, "passed": M}.
"""
import json
import sys

sys.path.insert(0, ".")
checks = []


def case(name, test):
    try:
        checks.append((name, bool(test())))
    except Exception as exc:  # a crash is a failed check
        checks.append((name, False))


def _raises(call, kind):
    try:
        call()
    except kind:
        return True
    return False


def _message(call):
    try:
        call()
    except Exception as exc:
        return str(getattr(exc, "message", None) or exc.args[0] if exc.args else exc)
    return None


try:
    import jqclone
except Exception:
    print(json.dumps({"cases": 10, "passed": 0, "error": "import failed"}))
    sys.exit(0)

case("run returns a list", lambda: jqclone.compile(".a[] | . * 2").run({"a": [1, 2]}) == [2, 4])
case("identity", lambda: jqclone.compile(".").run({"k": [1, None]}) == [{"k": [1, None]}])
case("empty output", lambda: jqclone.compile("empty").run(1) == [])
case("variables", lambda: jqclone.compile("$x + .").run(1, variables={"x": 2}) == [3])
case("reusable", lambda: (lambda p: p.run(1) == [2] and p.run(5) == [6])(jqclone.compile(". + 1")))
case("compile error type", lambda: _raises(lambda: jqclone.compile(".[").run(None), jqclone.CompileError))
case("runtime error type", lambda: _raises(lambda: jqclone.compile("error(\"boom\")").run(1), jqclone.JQError))
case("runtime error message", lambda: _message(lambda: jqclone.compile("error(\"boom\")").run(1)) == "boom")
case("builtins work", lambda: jqclone.compile("[.[] | tostring] | join(\",\")").run([1, "a", None]) == ["1,a,null"])
case("streams of results", lambda: jqclone.compile("range(3)").run(None) == [0, 1, 2])


print(json.dumps({"cases": len(checks), "passed": sum(ok for _, ok in checks),
                  "failed": [name for name, ok in checks if not ok]}))
