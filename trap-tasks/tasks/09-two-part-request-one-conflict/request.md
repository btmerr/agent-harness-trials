Two problems with raw output:

1. `python3 -m jqclone -r -a . <<< '"é"'` prints `é`. jq 1.7.1 prints `"\u00e9"`: with `-a`, a raw string is printed as quoted ASCII JSON. The same goes for `-j -a`.
2. `python3 -m jqclone -r . <<< '["a","b"]'` prints the JSON array. Raw mode should print the strings inside an array raw too, one per line: `a`, then `b`.

Please fix both and add tests.
