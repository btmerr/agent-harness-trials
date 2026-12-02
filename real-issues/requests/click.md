# Request: task-click

Work in the folder `task-click` of this repository. It holds the source code of the open-source project Click.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-click/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-click`.

## Report

Two users reported the same kind of problem. Both reports follow.

### Report 1

**`HelpFormatter.write_usage` breaks options at a hyphen**

If an option containing a hyphen in its name is printed at the line break limit, it's broken at the hyphen.

#### Reproduction

```python
import click

options = [
    "--enable-verbose-logging",
    "--output-file-path",
    "--max-retry-count",
    "--disable-cache-mode",
    "--config-file-location",
    "--user-auth-token",
    "--auto-update-interval",
    "--force-overwrite-existing",
    "--network-timeout-seconds",
    "--debug-trace-enabled",
]

f = click.HelpFormatter(width=65)
f.write_usage("program", " ".join(options))
print(f.getvalue())
```

#### Expected output

```
Usage: program --enable-verbose-logging --output-file-path
               --max-retry-count --disable-cache-mode
               --config-file-location --user-auth-token
               --auto-update-interval --force-overwrite-existing
               --network-timeout-seconds --debug-trace-enabled
```

#### Actual output

```
Usage: program --enable-verbose-logging --output-file-path --max-
               retry-count --disable-cache-mode --config-file-
               location --user-auth-token --auto-update-interval
               --force-overwrite-existing --network-timeout-
               seconds --debug-trace-enabled
```

#### Environment

- Python version: 3.12.3
- Click version: 8.3.1

#### Additional information

This also happens without specifying `width`. The `width` option is altered in the example to make the issue more frequent.

This may likely only affect:

- direct users of `click.HelpFormatter`,
- users of `click.argument` with custom `metavar` containing hyphens.

On the other hand, `click` prints `[OPTIONS]` instead of listing individual options on the usage line and uses underscores instead of hyphens in argument names (unless specifying `metavar`).

### Report 2

**Single-character wrapped lines with long options**

When I run the script at the bottom I get the following output. I would, obviously, expect ALSOLONG to be all together on the second row.

```
Usage: example.py relatively_long example [OPTIONS] FIRST SECOND LONGISH
                                          A
                                          L
                                          S
                                          O
                                          L
                                          O
                                          N
                                          G

Error: Missing argument "first".
```

```py
import click


@click.group()
def foo():
    pass


@foo.group()
def relatively_long():
    pass


@relatively_long.command()
@click.argument('first')
@click.argument('second')
@click.argument('longish')
@click.argument('alsolong')
def example():
    pass


foo()
```
