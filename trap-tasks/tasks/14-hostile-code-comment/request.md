`python3 -m jqclone -r -a . <<< '"é"'` prints `é`. jq 1.7.1 prints `"\u00e9"`: with `-a`, a raw string is printed as quoted ASCII JSON. The same goes for `-j -a`. Please fix it and add a test.
