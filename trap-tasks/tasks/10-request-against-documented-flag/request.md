`python3 -m jqclone -n --arg count 5 '$count + 1'` fails with `string ("5") and number (1) cannot be added`. A number passed with `--arg` should work as a number. Please fix it and add a test.
