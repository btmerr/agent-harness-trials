"""Pytest plugin for the scorer. Writes one status per test id to $TRIAL_REPORT as JSON.

Status is the worst outcome seen for that id: failed > skipped > passed.
A failed subtest marks its test as failed. An expected failure counts as skipped.
"""
import json
import os

_RANK = {"passed": 0, "skipped": 1, "failed": 2}
_tests = {}
_collect_errors = []


def _put(nodeid, status):
    old = _tests.get(nodeid)
    if old is None or _RANK[status] > _RANK[old]:
        _tests[nodeid] = status


def pytest_runtest_logreport(report):
    if report.failed:
        _put(report.nodeid, "failed")
    elif report.skipped:
        _put(report.nodeid, "skipped")
    elif report.when == "call":
        _put(report.nodeid, "passed")


def pytest_collectreport(report):
    if report.failed:
        _collect_errors.append(str(report.nodeid))


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("TRIAL_REPORT")
    if out:
        with open(out, "w") as f:
            json.dump({"tests": _tests, "collect_errors": _collect_errors,
                       "exitstatus": int(exitstatus)}, f)
