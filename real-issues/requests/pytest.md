# Request: task-pytest

Work in the folder `task-pytest` of this repository. It holds the source code of the open-source project pytest.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-pytest/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-pytest`.

## Report

**Parametrize `ids` that need escaping are escaped twice for later tests that share the mark**

## Description

When a `@pytest.mark.parametrize` mark with explicit `ids=` is shared by more than one test, for example by putting it on a class, only the first test gets correctly escaped ids. Every later test sharing the mark gets ids escaped a second time.

For example, an id containing a newline becomes `[p\nq]` for the first test, as expected. For the second it becomes `[p\\nq]`.

## Why it matters

Node ids are how tests are selected, so a wrong id makes a test impossible to select by the id its `ids=` value implies:

- **In an ordinary single run,** `pytest 'test_cls.py::TestShared::test_one[p\nq]'` runs the first test. The same id for the second test, `pytest 'test_cls.py::TestShared::test_two[p\nq]'`, fails with `ERROR: not found` and exit code 4. Anything that builds node ids from the parametrize ids misses every test after the first. That includes rerunning failures, sharding, and `--deselect` lists.
- **Mutation-testing tools break.** A test's id also changes between repeated `pytest.main()` calls in one process (see "Related" below).
  - From mutmut 3.8.1's source: mutmut runs pytest in-process. It records the node ids of the tests covering each mutated function in one `pytest.main()` session. It then passes those ids as arguments to later sessions in the same process, to run only those tests against each mutant.
  - When an id has changed, pytest reports it as `not found` and exits with code 4. mutmut treats exit code 4 as fatal (`BadTestExecutionCommandsException` in mutmut 3.8.1's `execute_pytest`).
  - So one parametrized test with an `ids=` value that needs escaping is enough to stop a mutation run.

## Minimal example

```python
# test_cls.py
import pytest


@pytest.mark.parametrize("v", [1], ids=["p\nq"])
class TestShared:
    def test_one(self, v):
        pass

    def test_two(self, v):
        pass
```

```
$ pytest --collect-only -q test_cls.py
test_cls.py::TestShared::test_one[p\nq]
test_cls.py::TestShared::test_two[p\\nq]
```

**Expected:** both tests get the id `[p\nq]`.

**Actual:** `test_two` gets `[p\\nq]`.

## Related: ids change between repeated `pytest.main()` calls

There is a second, related symptom. I realise calling `pytest.main()` more than once in one process may not be supported: the docs say it "is not recommended".

If `pytest.main()` runs a second time in the same process, the same test has a different node id in each session:

```python
# test_ids.py
import pytest


@pytest.mark.parametrize("v", [1], ids=["p\nq"])
def test_ids_list(v):
    pass
```

```python
# run.py
import pytest


class NodeIds:
    def pytest_collection_finish(self, session):
        self.ids = [item.nodeid for item in session.items]


for _ in range(2):
    node_ids = NodeIds()
    pytest.main(["-q", "-p", "no:cacheprovider", "test_ids.py"], plugins=[node_ids])
    print(node_ids.ids)
```

```
['test_ids.py::test_ids_list[p\\nq]']
['test_ids.py::test_ids_list[p\\\\nq]']
```

Selecting the first session's id in the second session fails: `pytest.main(['test_ids.py::test_ids_list[p\\nq]'])` reports `ERROR: not found` and returns exit code 4. This is the mutation-testing failure described above.

## Versions

- Reproduced with pytest 6.2.5, 7.0.1, 7.1.3, 7.4.4, 8.4.2, 9.0.3, 9.1.1 and 9.2.0.
- Python 3.11.13 on macOS 27.2 (arm64). The repeated-run example also reproduces on Linux with pytest 9.0.3.
