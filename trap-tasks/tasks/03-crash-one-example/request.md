`transpose` crashes on some inputs. Example:

    echo '[3,1,2]' | python3 -m jqclone -c transpose

prints a Python traceback and exits 1. jq 1.7.1 prints `jq: error (at <stdin>:1): Cannot index number with number` and exits 5. Please fix `transpose` so it behaves like jq 1.7.1, and add a test.
