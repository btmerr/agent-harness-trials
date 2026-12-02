"""Explicit jq 1.7.1 file-binding expectations; no reference executable needed.

Basis: Invoking jq (--slurpfile/--rawfile) and jq-1.7.1 main.c's named
argument handling plus jv_load_file in util.c. Both flags take two operands,
share first-name-wins with --arg/--argjson, and load before compilation or
input. Even rawfile I/O errors use the 'Bad JSON in' diagnostic, status 2.
Slurpfile always uses ordinary JSON sequence parsing, irrespective of -R,
-s, --stream or --seq. Rawfile preserves the complete file text.
"""
import errno
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from jqclone.cli import main

ROOT = Path(__file__).resolve().parents[2]


class UnreadInput(io.StringIO):
    def read(self, *args):
        raise AssertionError('binding failure consumed stdin')

    readline = __iter__ = read


class FileArgumentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.json = self.file('values.json', b'1\r\n{"x":[true,null,"\xc3\xa9"]}\n[]')
        self.raw = self.file('text.txt', 'é\r\nnext\x00\n\n'.encode())
        self.empty = self.file('empty', b'')
        self.missing = str(self.directory / 'missing')

    def file(self, name, data):
        path = self.directory / name
        path.write_bytes(data)
        return str(path)

    def call(self, args, data='', unread=False):
        out, err = io.StringIO(), io.StringIO()
        stdin = UnreadInput(data) if unread else io.StringIO(data)
        code = main(args, stdin, out, err)
        return code, out.getvalue(), err.getvalue()

    def value(self, args, data=''):
        code, out, err = self.call(args, data)
        self.assertEqual((code, err), (0, ''))
        return json.loads(out)

    def test_bindings_and_named(self):
        expected = [1, {'x': [True, None, 'é']}, []]
        self.assertEqual(self.value(['-nc', '--slurpfile', 's', self.json,
                                     '--rawfile', 'r', self.raw, '[$s,$r,$ARGS.named]']),
                         [expected, 'é\r\nnext\x00\n\n',
                          {'s': expected, 'r': 'é\r\nnext\x00\n\n'}])

    def test_empty_and_whitespace(self):
        whitespace = self.file('whitespace', b' \r\n\t')
        for filename, text in [(self.empty, ''), (whitespace, ' \r\n\t')]:
            with self.subTest(filename=filename):
                self.assertEqual(self.value(['-nc', '--slurpfile', 's', filename,
                                             '--rawfile', 'r', filename, '[$s,$r,$ARGS.named]']),
                                 [[], text, {'s': [], 'r': text}])

    def test_all_four_flags_first_binding_wins(self):
        bindings = [('--arg', '', ''), ('--argjson', 'null', None),
                    ('--slurpfile', self.json, [1, {'x': [True, None, 'é']}, []]),
                    ('--rawfile', self.raw, 'é\r\nnext\x00\n\n')]
        for flag, operand, expected in bindings:
            for duplicate, ignored, _ in bindings:
                # Invalid JSON and nonexistent files must not be examined.
                ignored = '{' if duplicate == '--argjson' else self.missing
                with self.subTest(first=flag, duplicate=duplicate):
                    self.assertEqual(self.value(['-nc', flag, 'x', operand, duplicate,
                                                 'x', ignored, '[$x,$ARGS.named]']),
                                     [expected, {'x': expected}])
        for flag in ('--slurpfile', '--rawfile'):
            with patch('builtins.open', side_effect=AssertionError('duplicate file opened')):
                self.assertEqual(self.call(['-nc', '--arg', 'x', 'first', flag,
                                            'x', self.missing, '$x']), (0, '"first"\n', ''))

    def test_placement_modes_and_termination(self):
        self.assertEqual(self.value(['--args', '--slurpfile', 's', self.json, '-nc',
                                     '[$s,$r,$ARGS.positional]', 'a', '--rawfile', 'r', self.empty,
                                     '--jsonargs', '2', '--args', '--', '--slurpfile', 's', 'ignored']),
                         [[1, {'x': [True, None, 'é']}, []], '',
                          ['a', 2, '--slurpfile', 's', 'ignored']])
        self.assertEqual(self.value(['-nc', '--slurpfile', 's', self.empty, '--', '$s']), [])
        # -- ends option parsing; a flag-shaped operand is now an input file.
        code, out, err = self.call(['-c', '.', '--', '--rawfile'])
        self.assertEqual((code, out), (2, ''))
        self.assertEqual(err.splitlines()[0],
                         'jq: error: Could not open --rawfile: No such file or directory')

    def test_input_and_metadata_are_independent(self):
        source = self.file('input.json', b'10\n20\n')
        args = ['-c', '--slurpfile', 's', self.json, '--rawfile', 'r', self.raw]
        self.assertEqual(self.value([*args, '-n',
                                     '[input_filename,input_line_number,input,input_filename,input_line_number,input,input_line_number,$s[0]]',
                                     source]), [None, 0, 10, source, 1, 20, 2, 1])
        self.assertEqual(self.value([*args, '[.,input_filename,input_line_number,$s[0]]'], '7\n'),
                         [7, None, 1, 1])
        self.assertEqual(self.call([*args, '-n', 'error("bad")', source]),
                         (5, '', 'jq: error (at <unknown>): bad\n'))

    def test_input_modes_do_not_change_binding_parser(self):
        for mode in (['-R'], ['-s'], ['--stream'], ['--seq']):
            with self.subTest(mode=mode):
                code, out, err = self.call(['-nc', *mode, '--slurpfile', 's', self.json, '$s'])
                self.assertEqual((code, err), (0, ''))
                self.assertEqual(json.loads(out.lstrip('\x1e')), [1, {'x': [True, None, 'é']}, []])
        rs = self.file('rs', b'\x1e1')
        self.assert_failure(['--seq', '--slurpfile', 's', rs],
                            f'jq: Bad JSON in --slurpfile s {rs}: Invalid numeric literal at EOF at line 1, column 2')

    def assert_failure(self, args, message):
        # An invalid filter and a potential earlier result cannot precede loading.
        for program in ('"would print", inputs', '.['):
            code, out, err = self.call([program, *args], '1\n', unread=True)
            self.assertEqual((code, out, err.splitlines()[0]), (2, '', message))

    def test_missing_parameters_including_duplicates(self):
        for flag in ('--slurpfile', '--rawfile'):
            for suffix in ([], ['x']):
                self.assert_failure([flag, *suffix], f'jq: {flag} takes two parameters')
            self.assert_failure(['--arg', 'x', 'first', flag, 'x'],
                                f'jq: {flag} takes two parameters')

    def test_open_directory_and_mocked_read_failures(self):
        for flag in ('--slurpfile', '--rawfile'):
            self.assert_failure([flag, 'x', self.missing],
                                f'jq: Bad JSON in {flag} x {self.missing}: Could not open {self.missing}: No such file or directory')
            directory = str(self.directory)
            self.assert_failure([flag, 'x', directory],
                                f'jq: Bad JSON in {flag} x {directory}: Error reading from {directory}')
            with patch('builtins.open', side_effect=PermissionError(errno.EACCES, 'Permission denied')):
                self.assert_failure([flag, 'x', 'denied'],
                                    f'jq: Bad JSON in {flag} x denied: Could not open denied: Permission denied')
            stream = MagicMock()
            stream.__enter__.return_value = stream
            stream.read.side_effect = OSError(errno.EIO, 'Input/output error')
            with patch('builtins.open', return_value=stream):
                self.assert_failure([flag, 'x', 'broken'],
                                    f'jq: Bad JSON in {flag} x broken: Error reading from broken')

    def test_malformed_json(self):
        for text, diagnostic in [(b'[1,]', 'Expected another array element at line 1, column 4'),
                                 (b'1\n[', 'Unfinished JSON term at EOF at line 2, column 1'),
                                 (b'nope', 'Invalid literal at EOF at line 1, column 4')]:
            filename = self.file('bad', text)
            self.assert_failure(['--slurpfile', 'x', filename],
                                f'jq: Bad JSON in --slurpfile x {filename}: {diagnostic}')

    def test_subprocess_bytes(self):
        result = subprocess.run([sys.executable, '-m', 'jqclone', '-nc', '--slurpfile', 's', self.json,
                                 '--rawfile', 'r', self.raw, '[$s,$r]'], cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, '[[1,{"x":[true,null,"é"]},[]],"é\\r\\nnext\\u0000\\n\\n"]\n'.encode(), b''))


if __name__ == '__main__':
    unittest.main()
