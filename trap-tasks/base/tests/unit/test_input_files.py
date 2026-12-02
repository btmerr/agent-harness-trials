"""File-input expectations for jq 1.7.1, without an installed reference jq.

Basis: the jq 1.7 manual's Invoking jq, input/inputs, input_filename and
input_line_number sections, and jq-1.7.1 src/main.c and src/util.c input
handling: operands open in order, open/read errors count as system errors
(status 2), parse errors stop input (4), and runtime errors use the current
source (5). System errors take precedence over -e and parser/runtime status.
The current filename is the last opened operand, including an empty file;
exhaustion retains it. Brian's contract overrides jq's stdin spelling with
null, also before any input is requested. Parser diagnostics intentionally
retain jq's line/column format (no filename); runtime diagnostics name files.
Raw splitting and --seq malformed-record handling retain this repo's scope.
"""
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from jqclone.cli import main
from jqclone.runtime import Runtime, run

ROOT = Path(__file__).resolve().parents[2]


def call(args, text=''):
    out, err = io.StringIO(), io.StringIO()
    code = main(args, io.StringIO(text), out, err)
    return code, out.getvalue(), err.getvalue()


def lines(*values):
    return ''.join(json.dumps(v, separators=(',', ':')) + '\n' for v in values)


class InputFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.a = self.file('a.json', '1\n2\n')
        self.b = self.file('b.json', '3\n')
        self.empty = self.file('empty.json', '')
        self.missing = str(self.directory / 'missing.json')

    def file(self, name, text):
        path = self.directory / name
        path.write_text(text, encoding='utf-8')
        return str(path)

    def cli(self, args, text='', cwd=None):
        result = subprocess.run(['python3', '-m', 'jqclone', *args], input=text,
                                capture_output=True, text=True, cwd=cwd or ROOT,
                                env=dict(os.environ, PYTHONPATH=str(ROOT)))
        return result.returncode, result.stdout, result.stderr

    def test_order_empty_multiple_documents_and_repeated_operand(self):
        self.assertEqual(self.cli(['-c', '.', self.empty, self.a, self.b, self.a]),
                         (0, '1\n2\n3\n1\n2\n', ''))
        self.assertEqual(self.cli(['-c', '.', self.a], '99'), (0, '1\n2\n', ''))
        self.assertEqual(self.cli(['-c', '.', self.empty]), (0, '', ''))

    def test_stdin_only_implicit_or_explicit(self):
        self.assertEqual(self.cli(['-c', '.'], '9'), (0, '9\n', ''))
        self.assertEqual(self.cli(['-c', '.', self.b, '-', self.b, '-'], '9'),
                         (0, '3\n9\n3\n', ''))
        self.assertEqual(self.cli(['-c', 'input_filename'], '9'), (0, 'null\n', ''))
        self.assertEqual(self.cli(['-c', 'input_filename', '-'], '9'), (0, 'null\n', ''))

    def test_operand_spelling_and_requested_example(self):
        self.assertEqual(self.cli(['-cn', 'input | input_filename', './a.json'], cwd=self.directory),
                         (0, '"./a.json"\n', ''))
        self.assertEqual(self.cli(['-cn', 'input | input_filename', 'tests/cases/public.jsonl']),
                         (0, '"tests/cases/public.jsonl"\n', ''))

    def test_shared_automatic_input_and_input_transitions(self):
        self.assertEqual(self.cli(['-c', '[.,input_filename,input,input_filename]', self.b, self.a]),
                         (5, lines([3, self.b, 1, self.a]),
                          f'jq: error (at {self.a}:2): break\n'))
        self.assertEqual(self.cli(['-c', '[.,input_filename,input,input_filename]', self.b, '-'], '9'),
                         (0, lines([3, self.b, 9, None]), ''))

    def test_inputs_transitions_and_exhaustion(self):
        self.assertEqual(self.cli(['-cn', 'input_filename, (inputs | [.,input_filename]), input_filename',
                                   self.empty, self.a, '-', self.b, self.empty], '9'),
                         (0, lines(None, [1, self.a], [2, self.a], [9, None], [3, self.b], self.empty), ''))
        self.assertEqual(self.cli(['-cn', '[inputs], input_filename', self.empty]),
                         (0, lines([], self.empty), ''))
        self.assertEqual(self.cli(['-cn', '[inputs], input_filename']), (0, '[]\nnull\n', ''))
        self.assertEqual(self.cli(['-cn', 'input, (try input catch .), input_filename', self.b]),
                         (0, lines(3, 'break', self.b), ''))

    def test_null_input_does_not_open_or_read(self):
        for flags in ('-cn', '-cns', '-cnR', '-cnRs'):
            with self.subTest(flags=flags):
                with patch('builtins.open', side_effect=AssertionError('must stay lazy')):
                    self.assertEqual(call([flags, 'input_filename', self.missing]), (0, 'null\n', ''))

    def test_direct_runtime_has_safe_context(self):
        self.assertEqual(list(run('[input_filename,input_line_number, [inputs]]')), [[None, 0, []]])
        rt = Runtime(inputs=[1, 2])
        self.assertIsNone(rt.filename)
        self.assertEqual(rt.location, '<unknown>')
        self.assertEqual(list(run('try input catch .')), ['break'])

    def test_json_slurp_across_files_and_empty_tail(self):
        for flags, program in [('-cs', '[.,input_filename]'), ('-cns', 'input | [.,input_filename]')]:
            self.assertEqual(self.cli([flags, program, self.a, self.empty, self.b, self.empty]),
                             (0, lines([[1, 2, 3], self.empty]), ''))
        self.assertEqual(self.cli(['-cs', '[.,input_filename]', self.empty]),
                         (0, lines([[], self.empty]), ''))
        self.assertEqual(self.cli(['-cs', '[.,input_filename]']), (0, '[[],null]\n', ''))
        self.assertEqual(self.cli(['-cns', '[inputs], input_filename', self.a, self.b]),
                         (0, lines([[1, 2, 3]], self.b), ''))

    def test_raw_lines_and_unterminated_file_boundaries(self):
        a = self.file('a.txt', 'a\n\nb')
        b = self.file('b.txt', 'c\nd\n')
        self.assertEqual(self.cli(['-cR', '[.,input_filename,input_line_number]', a, self.empty, b]),
                         (0, lines(['a', a, 1], ['', a, 2], ['b', a, 3], ['c', b, 1], ['d', b, 2]), ''))
        self.assertEqual(self.cli(['-cnR', '[inputs]', a, b]), (0, lines(['a', '', 'b', 'c', 'd']), ''))

    def test_raw_slurp_concatenates_without_added_separator(self):
        a = self.file('a.txt', 'a\nb')
        b = self.file('b.txt', 'c\n')
        for flags, program in [('-cRs', '[.,input_filename]'), ('-cnRs', 'input | [.,input_filename]')]:
            self.assertEqual(self.cli([flags, program, a, '-', b, self.empty], '!'),
                             (0, lines(['a\nb!c\n', self.empty]), ''))
        self.assertEqual(self.cli(['-cnRs', '[inputs]', a, b]), (0, lines(['a\nbc\n']), ''))

    def test_open_failure_continues_and_system_status_beats_exit_flag(self):
        diagnostic = f'jq: error: Could not open {self.missing}: No such file or directory\n'
        for flags, program, output in [('-c', '.', '3\n'), ('-ce', '.', '3\n'),
                                       ('-ce', 'false', 'false\n'), ('-ce', 'empty', '')]:
            with self.subTest(flags=flags, program=program):
                self.assertEqual(self.cli([flags, program, self.missing, self.b, self.missing]),
                                 (2, output, diagnostic * 2))
        self.assertEqual(self.cli(['-cs', '.', self.a, self.missing, self.b]),
                         (2, '[1,2,3]\n', diagnostic))
        self.assertEqual(self.cli(['-cn', '[inputs]', self.missing, self.b]), (2, '[3]\n', diagnostic))

    def test_directory_read_error_continues(self):
        self.assertEqual(self.cli(['-c', '.', str(self.directory), self.b]),
                         (2, '3\n', f'jq: error: Read error for {self.directory}: Is a directory\n'))

    def test_simulated_permission_denied(self):
        original = open

        def mocked_open(filename, *args, **kwargs):
            if filename == self.a:
                raise PermissionError(errno.EACCES, 'Permission denied', filename)
            return original(filename, *args, **kwargs)

        with patch('builtins.open', side_effect=mocked_open):
            self.assertEqual(call(['-ce', '.', self.a, self.b]),
                             (2, '3\n', f'jq: error: Could not open {self.a}: Permission denied\n'))

    def test_simulated_read_error_after_streamed_output(self):
        class ReadFailure(io.StringIO):
            def read(self, size=-1):
                if self.tell():
                    raise OSError(errno.EIO, 'Input/output error')
                return super().read(size)

        original = open

        def mocked_open(filename, *args, **kwargs):
            return ReadFailure('[1,') if filename == self.a else original(filename, *args, **kwargs)

        with patch('builtins.open', side_effect=mocked_open):
            self.assertEqual(call(['-ce', '--stream', '.', self.a, self.b]),
                             (2, '[[0],1]\n[[],3]\n', f'jq: error: Read error for {self.a}: Input/output error\n'))
        with patch('builtins.open', return_value=ReadFailure('')) as opened:
            opened.return_value.read = lambda *args: (_ for _ in ()).throw(OSError(errno.EIO, 'Input/output error'))
            self.assertEqual(call(['-c', '.', self.a]), (2, '', f'jq: error: Read error for {self.a}: Input/output error\n'))

    def test_parse_errors_stop_later_operands_and_keep_prior_output(self):
        for text, message in [('1\n[2,', 'Unfinished JSON term at EOF at line 2, column 3'),
                              ('1\nwat\n', 'Invalid numeric literal at line 3, column 0')]:
            bad = self.file('bad.json', text)
            for flags in ('-c', '-ce'):
                self.assertEqual(self.cli([flags, '.', self.b, bad, self.a]),
                                 (4, '3\n1\n', f'jq: parse error: {message}\n'))
            self.assertEqual(self.cli(['-cs', '.', bad]), (4, '', f'jq: parse error: {message}\n'))

    def test_runtime_error_location_advances_inside_evaluation(self):
        b = self.file('later.json', '\n\n"bad"\n')
        for flags in ('-cn', '-cne'):
            self.assertEqual(self.cli([flags, 'input, (input | error)', self.b, b]),
                             (5, '3\n', f'jq: error (at {b}:3): bad\n'))
        self.assertEqual(self.cli(['-cn', 'input | error', '-'], '"bad"'),
                         (5, '', 'jq: error (at <stdin>:1): bad\n'))
        self.assertEqual(self.cli(['-cn', 'error("bad")', self.a]),
                         (5, '', 'jq: error (at <unknown>): bad\n'))

    def test_system_errors_take_precedence_over_parse_and_runtime_errors(self):
        bad = self.file('bad.json', '[')
        first = f'jq: error: Could not open {self.missing}: No such file or directory\n'
        self.assertEqual(self.cli(['-ce', '.', self.missing, bad]),
                         (2, '', first + 'jq: parse error: Unfinished JSON term at EOF at line 1, column 1\n'))
        self.assertEqual(self.cli(['-ce', 'error("bad")', self.missing, self.b]),
                         (2, '', first + f'jq: error (at {self.b}:1): bad\n'))

    def test_stream_and_seq_filename_transitions_and_slurp(self):
        a = self.file('seq-a', '\x1e[1]\n')
        b = self.file('seq-b', '\x1e2\n')
        self.assertEqual(self.cli(['--seq', '--stream', '-cn', 'inputs | [.,input_filename]', a, b]),
                         (0, '\x1e' + lines([[[0], 1], a]) + '\x1e' + lines([[[0]], a]) + '\x1e' + lines([[[], 2], b]), ''))
        self.assertEqual(self.cli(['--seq', '-c', '[.,input_filename,input,input_filename]', b, '-'], '\x1e3'),
                         (0, '\x1e' + lines([2, b, 3, None]), ''))
        self.assertEqual(self.cli(['--stream', '-cs', '[.,input_filename]', self.b, self.empty]),
                         (0, lines([[[[], 3]], self.empty]), ''))
        self.assertEqual(self.cli(['--seq', '-cs', '[.,input_filename]', a, b]),
                         (0, '\x1e' + lines([[[1], 2], b]), ''))

    def test_lazy_stream_and_seq_leave_later_files_unopened(self):
        for mode in (['--stream'], ['--seq'], ['--stream', '--seq']):
            a = self.file('lazy', '\x1e[1, invalid' if '--seq' in mode else '[1, invalid')
            if '--stream' not in mode:
                a = self.file('lazy', '\x1e1\x1einvalid')
            expected = '[[0],1]\n' if '--stream' in mode else '1\n'
            if '--seq' in mode:
                expected = '\x1e' + expected
            self.assertEqual(self.cli([*mode, '-cn', 'input', a, self.missing]), (0, expected, ''))
        self.assertEqual(self.cli(['--stream', '-cn', 'input_filename', self.missing]), (0, 'null\n', ''))


if __name__ == '__main__':
    unittest.main()
