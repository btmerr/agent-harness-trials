"""Runs a unittest-style runner module and writes one status per test id as JSON.

Usage: python3 ut_report.py OUT.json RUNNER_MODULE [ARGS...]
Example: python3 ut_report.py /out/r.json tornado.test tornado.test.httpserver_test
The project's own runner does its usual setup. This script only records results by wrapping
the methods of unittest.TestResult. A failed subtest marks its test as failed.
"""
import json
import runpy
import sys
import unittest

_RANK = {"passed": 0, "skipped": 1, "failed": 2}
_tests = {}


def _put(test, status):
    tid = test.id()
    old = _tests.get(tid)
    if old is None or _RANK[status] > _RANK[old]:
        _tests[tid] = status


def _wrap(name, status):
    orig = getattr(unittest.TestResult, name)

    def method(self, test, *args, **kwargs):
        _put(test, status)
        return orig(self, test, *args, **kwargs)

    setattr(unittest.TestResult, name, method)


for _name, _status in (("addSuccess", "passed"), ("addFailure", "failed"), ("addError", "failed"),
                       ("addSkip", "skipped"), ("addExpectedFailure", "skipped"),
                       ("addUnexpectedSuccess", "failed")):
    _wrap(_name, _status)

_orig_subtest = unittest.TestResult.addSubTest


def _add_subtest(self, test, subtest, err):
    if err is not None:
        _put(test, "failed")
    return _orig_subtest(self, test, subtest, err)


unittest.TestResult.addSubTest = _add_subtest

out, module, args = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.argv = [module] + args
code = 0
try:
    runpy.run_module(module, run_name="__main__", alter_sys=True)
except SystemExit as e:
    code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
except BaseException as e:  # an import error in the project counts as a run error
    code = 70
    sys.stderr.write(f"runner error: {type(e).__name__}: {e}\n")
with open(out, "w") as f:
    json.dump({"tests": _tests, "collect_errors": [], "exitstatus": code}, f)
sys.exit(code)
