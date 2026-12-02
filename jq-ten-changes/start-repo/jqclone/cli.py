"""Command-line argument handling and jq-compatible JSON input/output."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
import sys

from .parser import parse
from .json_input import Reader, JSONParseError
from .runtime import Cell, Environment, Halt, Runtime, validate
from .values import CompileError, JQError, dumps, loads, truth


@dataclass
class Options:
    compact: bool = False
    raw: bool = False
    join: bool = False
    ascii: bool = False
    null: bool = False
    slurp: bool = False
    exit_status: bool = False
    sort: bool = False
    raw_input: bool = False
    indent: str = '  '
    variables: dict = field(default_factory=dict)
    files: list = field(default_factory=list)
    program: str = '.'


class UsageError(Exception):
    pass


class InputError(Exception):
    pass


SHORT = {'c': 'compact', 'r': 'raw', 'j': 'join', 'a': 'ascii', 'n': 'null', 's': 'slurp',
         'e': 'exit_status', 'S': 'sort', 'R': 'raw_input'}
LONG = {'--compact-output': 'compact', '--raw-output': 'raw', '--join-output': 'join',
        '--ascii-output': 'ascii', '--null-input': 'null', '--slurp': 'slurp',
        '--exit-status': 'exit_status', '--sort-keys': 'sort', '--raw-input': 'raw_input'}


def arguments(argv):
    opts, i, positional, ended = Options(), 0, [], False
    while i < len(argv):
        arg = argv[i]; i += 1
        if not ended and arg == '--':
            ended = True; continue
        if not ended and arg in ('--arg', '--argjson'):
            if i + 1 >= len(argv):
                raise UsageError(f'jq: {arg} takes two parameters')
            name, value = argv[i:i + 2]; i += 2
            if arg == '--argjson':
                try: value = loads(value)
                except ValueError: raise UsageError('jq: invalid JSON text passed to --argjson') from None
            opts.variables['$' + name] = value
        elif not ended and arg == '--indent':
            if i >= len(argv): raise UsageError('jq: --indent takes one parameter')
            try: count = int(argv[i])
            except ValueError: raise UsageError('jq: --indent takes a number between -1 and 7') from None
            i += 1
            if not -1 <= count <= 7: raise UsageError('jq: --indent takes a number between -1 and 7')
            opts.indent = '\t' if count == -1 else ' ' * count
        elif not ended and arg == '--tab': opts.indent = '\t'
        elif not ended and arg in LONG: setattr(opts, LONG[arg], True)
        elif not ended and arg.startswith('-') and arg != '-' and not (len(arg) > 1 and arg[1].isdigit()):
            if arg in ('-M', '--monochrome-output', '--unbuffered'):
                continue
            if arg in ('--version', '-V'):
                raise Halt(0, 'jqclone-0.1.0\n')
            if arg in ('--help', '-h'):
                raise Halt(0, 'jqclone: command-line JSON processor\nUsage: python3 -m jqclone [options] filter [files...]\n')
            if not arg.startswith('--') and all(x in SHORT for x in arg[1:]):
                for x in arg[1:]: setattr(opts, SHORT[x], True)
            else:
                raise UsageError('/usr/bin/jq: Unknown option ' + arg)
        else:
            positional.append(arg)
    if positional:
        opts.program, *opts.files = positional
    opts.raw |= opts.join
    return opts


def input_values(source, rt):
    reader = Reader(source)
    try:
        for value in reader:
            end = reader.end
            rt.line = source.count('\n', 0, end) + (0 if end and source[end - 1] == '\n' else 1)
            rt.location = f'<stdin>:{rt.line}'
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
    try:
        ast = parse(opts.program)
        validate(ast, opts.variables)
    except CompileError as exc:
        stderr.write(f'jq: error: {exc.message} at <top-level>, line {exc.line}:\n')
        stderr.write(opts.program + '\njq: 1 compile error\n')
        return 3
    variables = {name: Cell(value) for name, value in opts.variables.items()}
    variables['$ENV'] = Cell(dict(os.environ))
    variables['$ARGS'] = Cell({'positional': [], 'named': {k[1:]: v for k, v in opts.variables.items()}})
    env, rt = Environment(variables), Runtime(stderr=stderr)
    rt.location, rt.line = '<unknown>', 0
    def sources():
        if not opts.files:
            yield stdin.read()
        for filename in opts.files:
            if filename == '-': yield stdin.read()
            else:
                try:
                    with open(filename, encoding='utf-8') as stream: yield stream.read()
                except OSError as exc:
                    raise InputError(f'jq: error: Could not open file {filename}: {exc.strerror}') from None
    def inputs():
        for source in sources():
            if opts.raw_input:
                if opts.slurp: yield source
                else: yield from source.splitlines()
            else:
                yield from input_values(source, rt)
    rt.inputs = iter(inputs())
    last, emitted, status = None, False, 0
    try:
        if opts.slurp and not opts.null:
            data = list(rt.inputs)
            roots = [''.join(data) if opts.raw_input else data]
        else:
            roots = [None] if opts.null else rt.inputs
        for value in roots:
            try:
                for result in rt.eval(ast, Cell(value, ()), env):
                    last, emitted = result.value, True
                    output = last if opts.raw and isinstance(last, str) else dumps(last, compact=opts.compact, indent=opts.indent, ascii_only=opts.ascii, sort_keys=opts.sort)
                    stdout.write(output + ('' if opts.join else '\n'))
            except JQError as exc:
                prefix = f'jq: error (at {rt.location})'
                stderr.write(prefix + (': ' + exc.value if isinstance(exc.value, str) else ' (not a string): ' + dumps(exc.value)) + '\n')
                status = 5
    except InputError as exc:
        stderr.write(str(exc) + '\n'); return 4
    except Halt as exc:
        if exc.value is not None:
            stderr.write(exc.value if isinstance(exc.value, str) else dumps(exc.value) + '\n')
        return exc.code
    except BrokenPipeError:
        return 0
    if status: return status
    if opts.exit_status: return (0 if truth(last) else 1) if emitted else 4
    return 0
