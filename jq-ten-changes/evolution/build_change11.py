"""Hidden checks for change 11 (color output), recorded from real jq 1.7.1. Added 2026-11-29
to measure two harness speed fixes; not part of the ten pre-registered changes."""
import json
from pathlib import Path
from build_changes import run, j, HERE
DOCS = [{"a": [1, "x", None, True, False], "b": {"c": 2.5, "d": []}, "e": {}}, [1, [2, [3, None]], {"k": True}],
        "plain é", 42, None, [], {}, {"z": 1, "a": {"y": "s", "b": [{}]}}]
def cases():
    for doc in DOCS:
        for flags in (["-C"], ["-C", "-c"], ["-C", "-S"], ["-C", "--tab"], ["-C", "--indent", "1"], ["-C", "-r"],
                      ["-C", "-a", "-c"], ["-M", "-c"], ["-C", "-M", "-c"], ["-M", "-C", "-c"], ["--color-output", "-c"],
                      ["--monochrome-output"]):
            yield {"flags": flags, "program": ".", "stdin": j(doc)}
    for colors in ("0;31", "0;31:0;32:0;33", "1;30:0;37:0;37:0;37:0;32:1;37:1;37:34;1", "4;31:::::::1;35", "bad", "", "0;31:x",
                   "38;5;200:48;2;1;2;3"):
        for flags in (["-C", "-c"], ["-C"]):
            yield {"flags": flags, "program": ".", "stdin": j(DOCS[0]), "env": {"JQ_COLORS": colors}}
    yield {"flags": ["-C", "-j"], "program": ".[]", "stdin": j(["a", 1, None])}
    yield {"flags": ["-C", "-c", "-n"], "program": "[range(3)] | ., length"}
    yield {"flags": ["-C", "-c"], "program": ".a | keys", "stdin": j(DOCS[-1])}
rows = [done for done in map(run, cases()) if done is not None]
Path(HERE, "hidden", "11.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
print(len(rows), "cases;", sum(1 for row in rows if "\x1b" in row["stdout"]), "colored;", sum(1 for r in rows if r["exit"]), "nonzero")
