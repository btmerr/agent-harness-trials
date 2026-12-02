`python3 -m jqclone --indent 0 . <<< '{"a":[1,{"b":2}]}'` prints the value over several lines with no indentation. jq 1.7.1 prints it on one line, as `-c` does. Please fix it and add a test.
