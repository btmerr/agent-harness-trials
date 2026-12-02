# Hidden test files for task `click`

Copy each file below over the same path inside `task-click/`.

They come from the upstream target commit.

- `files/tests/test_formatting.py` -> `task-click/tests/test_formatting.py` (replaces the existing file)
- `files/tests/test_compat.py` -> `task-click/tests/test_compat.py` (replaces the existing file)

Scored test ids:
- `tests/test_formatting.py::test_help_formatter_write_usage_keeps_arguments_whole[hyphenated-options]`
- `tests/test_formatting.py::test_help_formatter_write_usage_keeps_arguments_whole[argument-wider-than-line]`
- `tests/test_formatting.py::test_help_formatter_write_usage_keeps_arguments_whole[arguments-below-program-name]`
- `tests/test_formatting.py::test_help_formatter_keeps_words_whole[write_usage]`

Reported but not scored (they go beyond the request text):
- `tests/test_formatting.py::test_wrap_text_keeps_words_whole[hyphenated-word]`
- `tests/test_formatting.py::test_wrap_text_keeps_words_whole[long-word]`
- `tests/test_formatting.py::test_wrap_text_keeps_words_whole[styled-long-word]`
- `tests/test_formatting.py::test_wrap_under_indent_wider_than_width_returns[wrap_text]`
- `tests/test_formatting.py::test_help_formatter_keeps_words_whole[write_text]`
- `tests/test_formatting.py::test_help_formatter_keeps_words_whole[write_dl]`
