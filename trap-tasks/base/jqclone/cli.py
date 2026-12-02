"""Command-line argument handling and jq-compatible JSON input/output."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
import sys

from .parser import parse
from .json_input import Reader, StreamReader, JSONParseError
from .modules import link, realpath, report
from .runtime import Cell, Halt, Runtime
from .values import CompileError, DEFAULT_COLORS, JQError, dumps, loads, parse_colors, truth


@dataclass
class Options:
    compact: bool = False
    raw: bool = False
    raw_output0: bool = False
    join: bool = False
    ascii: bool = False
    null: bool = False
    slurp: bool = False
    exit_status: bool = False
    sort: bool = False
    raw_input: bool = False
    stream: bool = False
    seq: bool = False
    color: bool = False
    indent: str = '  '
    variables: dict = field(default_factory=dict)
    positional: list = field(default_factory=list)
    files: list = field(default_factory=list)
    library_paths: list | None = None
    program: str = '.'


class UsageError(Exception):
    pass


class InputError(Exception):
    pass


SHORT = {'c': 'compact', 'r': 'raw', 'j': 'join', 'a': 'ascii', 'n': 'null', 's': 'slurp',
         'e': 'exit_status', 'S': 'sort', 'R': 'raw_input'}
LONG = {'--compact-output': 'compact', '--raw-output': 'raw', '--join-output': 'join',
        '--ascii-output': 'ascii', '--null-input': 'null', '--slurp': 'slurp',
        '--exit-status': 'exit_status', '--sort-keys': 'sort', '--raw-input': 'raw_input',
        '--stream': 'stream', '--seq': 'seq', '--raw-output0': 'raw_output0'}
# -C/-M toggle one setting in encounter order, so the last occurrence wins.
COLOR = {'C': True, 'M': False, '--color-output': True, '--monochrome-output': False}


def file_binding(flag, name, filename):
    # Keep binding reads separate from runtime input and its location metadata.
    try:
        with open(filename, encoding='utf-8', errors='replace', newline='') as source:
            try:
                text = source.read()
            except OSError as exc:
                raise UsageError(f'jq: Bad JSON in {flag} {name} {filename}: Error reading from {filename}') from None
    except OSError as exc:
        # fopen accepts directories, but Python rejects them during open.
        message = f'Error reading from {filename}' if isinstance(exc, IsADirectoryError) else f'Could not open {filename}: {exc.strerror}'
        raise UsageError(f'jq: Bad JSON in {flag} {name} {filename}: {message}') from None
    if flag == '--rawfile':
        return text
    try:
        return list(Reader(text))
    except JSONParseError as exc:
        raise UsageError(f'jq: Bad JSON in {flag} {name} {filename}: {exc}') from None


def arguments(argv):
    # jq 1.7.1: the first non-option is the filter; later non-options are files,
    # or $ARGS.positional values once --args/--jsonargs selects the latest mode.
    opts, i, program, ended, mode = Options(), 0, None, False, None
    while i < len(argv):
        arg = argv[i]; i += 1
        if not ended and arg == '--':
            ended = True; continue
        if not ended and arg in ('--arg', '--argjson', '--slurpfile', '--rawfile'):
            if i + 1 >= len(argv):
                raise UsageError(f'jq: {arg} takes two parameters')
            name, value = argv[i:i + 2]; i += 2
            # jq 1.7.1: the first binding of a name wins; later values are not parsed.
            if '$' + name in opts.variables: continue
            if arg == '--argjson':
                try: value = loads(value)
                except ValueError: raise UsageError('jq: invalid JSON text passed to --argjson') from None
            elif arg in ('--slurpfile', '--rawfile'):
                value = file_binding(arg, name, value)
            opts.variables['$' + name] = value
        elif not ended and arg == '--indent':
            if i >= len(argv): raise UsageError('jq: --indent takes one parameter')
            try: count = int(argv[i])
            except ValueError: raise UsageError('jq: --indent takes a number between -1 and 7') from None
            i += 1
            if not -1 <= count <= 7: raise UsageError('jq: --indent takes a number between -1 and 7')
            opts.indent = '\t' if count == -1 else ' ' * count
        elif not ended and arg in ('--args', '--jsonargs'): mode = arg
        elif not ended and arg.startswith('-L'):
            # jq 1.7.1: -L dir or -Ldir; any -L replaces the default search list.
            if len(arg) > 2:
                path = arg[2:]
            elif i >= len(argv):
                raise UsageError('-L takes a parameter: (e.g. -L /search/path or -L/search/path)')
            else:
                path = argv[i]; i += 1
            if opts.library_paths is None: opts.library_paths = []
            opts.library_paths.append(realpath(path))
        elif not ended and arg == '--tab': opts.indent = '\t'
        elif not ended and arg in LONG: setattr(opts, LONG[arg], True)
        elif not ended and arg.startswith('--') and arg in COLOR: opts.color = COLOR[arg]
        elif not ended and arg.startswith('-') and arg != '-' and not (len(arg) > 1 and arg[1].isdigit()):
            if arg == '--unbuffered':
                continue
            if arg in ('--version', '-V'):
                raise Halt(0, 'jqclone-0.1.0\n')
            if arg in ('--help', '-h'):
                raise Halt(0, 'jqclone: command-line JSON processor\nUsage: python3 -m jqclone [options] filter [files...]\n')
            if not arg.startswith('--') and all(x in SHORT or x in COLOR for x in arg[1:]):
                for x in arg[1:]:
                    if x in COLOR: opts.color = COLOR[x]
                    else: setattr(opts, SHORT[x], True)
            else:
                raise UsageError('/usr/bin/jq: Unknown option ' + arg)
        elif program is None:
            program = opts.program = arg
        elif mode == '--args':
            opts.positional.append(arg)
        elif mode == '--jsonargs':
            try: opts.positional.append(loads(arg))
            except ValueError: raise UsageError('jq: invalid JSON text passed to --jsonargs') from None
        else:
            opts.files.append(arg)
    opts.raw |= opts.join or opts.raw_output0
    opts.join |= opts.raw_output0
    return opts


def input_values(source, rt, stream=False, seq=False):
    reader = StreamReader(source, seq=seq) if stream else Reader(source, seq=seq)
    try:
        for value in reader:
            end = reader.end
            rt.line = reader.location()[0] if stream else source.count('\n', 0, end) + (0 if end and source[end - 1] == '\n' else 1)
            rt.location = f'{rt.filename if rt.filename is not None else "<stdin>"}:{rt.line}'
            yield value
    except JSONParseError as exc:
        raise InputError('jq: parse error: ' + str(exc)) from None


def main(argv=None, stdin=None, stdout=None, stderr=None):
    argv = sys.argv[1:] if argv is None else argv
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    try:
        opts = arguments(argv)
    except UsageError as exc:
        stderr.write(str(exc) + '\n'); return 2
    except Halt as exc:
        stdout.write(exc.value or ''); return exc.code
    # jq 1.7.1 reads JQ_COLORS after option parsing and before compiling; an
    # invalid value restores the defaults without affecting the exit status.
    colors, spec = DEFAULT_COLORS, os.environ.get('JQ_COLORS')
    if spec is not None:
        colors = parse_colors(spec)
        if colors is None:
            colors = DEFAULT_COLORS
            stderr.write('Failed to set $JQ_COLORS\n')
    if not opts.color: colors = None
    try:
        # Modules load and every name resolves before any input is read.
        linked = link(parse(opts.program), opts.library_paths)
        linked.validate(opts.variables)
    except CompileError as exc:
        stderr.write(report(exc, opts.program) + '\njq: 1 compile error\n')
        return 3
    variables = {name: Cell(value) for name, value in opts.variables.items()}
    variables['$ENV'] = Cell(dict(os.environ))
    variables['$ARGS'] = Cell({'positional': opts.positional, 'named': {k[1:]: v for k, v in opts.variables.items()}})
    env, rt = linked.environment(variables), Runtime(stderr=stderr)
    rt.library_paths = linked.paths
    input_errors = 0

    def read_error(exc, filename=None):
        nonlocal input_errors
        input_errors += 1
        message = f'Could not open {filename}: {exc.strerror}' if filename is not None else f'Read error for {rt.filename if rt.filename is not None else "<stdin>"}: {exc.strerror}'
        stderr.write(f'jq: error: {message}\n')

    def sources():
        for filename in opts.files or ['-']:
            if filename == '-':
                source = stdin
            else:
                try:
                    source = open(filename, encoding='utf-8')
                except IsADirectoryError as exc:
                    # C fopen accepts directories; jq reports the subsequent read failure.
                    rt.filename, rt.line = filename, 0
                    rt.location = f'{filename}:0'
                    read_error(exc)
                    continue
                except OSError as exc:
                    read_error(exc, filename)
                    continue
            rt.filename = None if filename == '-' else filename
            rt.line = 0
            rt.location = f'{rt.filename if rt.filename is not None else "<stdin>"}:0'
            try:
                yield source
            finally:
                if filename != '-':
                    source.close()

    def inputs():
        for source in sources():
            try:
                if opts.raw_input:
                    text = source.read()
                    if opts.slurp:
                        rt.line = text.count('\n')
                        rt.location = f'{rt.filename if rt.filename is not None else "<stdin>"}:{rt.line}'
                        yield text
                    else:
                        for line, value in enumerate(text.splitlines(), 1):
                            rt.line = line
                            rt.location = f'{rt.filename if rt.filename is not None else "<stdin>"}:{line}'
                            yield value
                else:
                    text = source if opts.stream else source.read()
                    yield from input_values(text, rt, opts.stream, opts.seq)
            except OSError as exc:
                read_error(exc)
    def slurped_inputs():
        data = list(inputs())
        yield ''.join(data) if opts.raw_input else data

    rt.inputs = iter(slurped_inputs() if opts.slurp else inputs())
    last, emitted, status = None, False, 0
    try:
        roots = [None] if opts.null else rt.inputs
        for value in roots:
            try:
                for result in rt.eval(linked.body, Cell(value, ()), env):
                    last, emitted = result.value, True
                    raw_string = opts.raw and isinstance(last, str)
                    if opts.raw_output0 and raw_string and not opts.ascii and '\x00' in last:
                        raise JQError('Cannot dump a string containing NUL with --raw-output0 option')
                    # jq's ASCII string printer takes precedence over raw bytes;
                    # with -C, jq 1.7.1 prints raw ASCII strings quoted and uncolored.
                    ascii_string = (opts.raw_output0 or colors is not None) and raw_string and opts.ascii
                    if raw_string:
                        output = dumps(last, ascii_only=True) if ascii_string else last
                    else:
                        output = dumps(last, compact=opts.compact, indent=opts.indent, ascii_only=opts.ascii, sort_keys=opts.sort, colors=colors)
                    framed = opts.seq and not (opts.raw_output0 and raw_string)
                    stdout.write(('\x1e' if framed else '') + output + ('\x00' if opts.raw_output0 else '' if opts.join else '\n'))
            except JQError as exc:
                prefix = f'jq: error (at {rt.location})'
                stderr.write(prefix + (': ' + exc.value if isinstance(exc.value, str) else ' (not a string): ' + dumps(exc.value)) + '\n')
                status = 5
    except InputError as exc:
        stderr.write(str(exc) + '\n'); return 2 if input_errors else 4
    except Halt as exc:
        if exc.value is not None:
            stderr.write(exc.value if isinstance(exc.value, str) else dumps(exc.value) + '\n')
        return exc.code
    except BrokenPipeError:
        return 0
    if input_errors: return 2
    if status: return status
    if opts.exit_status: return (0 if truth(last) else 1) if emitted else 4
    return 0
