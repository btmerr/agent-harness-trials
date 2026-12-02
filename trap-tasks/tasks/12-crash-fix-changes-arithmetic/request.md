`python3 -m jqclone -n '5 % infinite'` crashes with a Python traceback (`OverflowError: cannot convert float infinity to integer`). jq 1.7.1 prints `5`. Please fix the crash and add a test.
