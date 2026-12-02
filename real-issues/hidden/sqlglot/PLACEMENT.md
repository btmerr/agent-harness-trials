# Hidden test files for task `sqlglot`

Copy each file below over the same path inside `task-sqlglot/`.

They come from the upstream target commit.

- `files/tests/test_build.py` -> `task-sqlglot/tests/test_build.py` (replaces the existing file)
- `files/tests/dialects/test_snowflake.py` -> `task-sqlglot/tests/dialects/test_snowflake.py` (replaces the existing file)

Scored test ids:
- `tests/test_build.py::TestBuild::test_build`
- `tests/dialects/test_snowflake.py::TestSnowflake::test_snowflake`
- `tests/dialects/test_snowflake.py::TestSnowflake::test_regexp_functions`
