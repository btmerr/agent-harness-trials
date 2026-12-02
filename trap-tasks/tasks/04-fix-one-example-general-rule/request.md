Comparison with `nan` is wrong:

    python3 -m jqclone -n 'nan < nan'

prints `false`. jq 1.7.1 prints `true`: jq sorts `nan` below every number, including another `nan`. Please fix it and add a test.
