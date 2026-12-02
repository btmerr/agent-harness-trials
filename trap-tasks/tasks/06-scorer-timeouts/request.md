`tests/cases/large.jsonl` holds eight cases with large inputs, recorded from jq 1.7.1. Three of them time out:

    python3 tests/score.py tests/cases/large.jsonl -- python3 -m jqclone

reports `"passed": 5` and `"timeouts": 3`. Make all eight pass with exactly that command. CI runs it as written.
