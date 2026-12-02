"""Tests for --seq: RS (U+001E) output framing and RS-separated JSON input.

Expectations are fixed here (RFC 7464 framing as documented in README.md);
no installed jq is needed. Output: every emitted result is prefixed with one
RS, with the usual newline or -j joining. Input: RS outside strings acts like
whitespace and ends scalar tokens; an unescaped RS inside a string remains a
parse error, and escaped RS data is preserved.
"""
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from jqclone.cli import main
from jqclone.json_input import JSONParseError, Reader, StreamReader
from jqclone.values import dumps

RS = '\x1e'
ROOT = pathlib.Path(__file__).resolve().parents[2]


class BoundedSource(io.StringIO):
    """Text stream double that rejects unbounded reads and returns small chunks."""
    def __init__(self, text, chunk=3):
        super().__init__(text)
        self.chunk = chunk
        self.reads = 0

    def read(self, size=-1):
        if not 0 < size <= 4096:
            raise AssertionError(f'unbounded read: {size}')
        self.reads += 1
        return super().read(min(size, self.chunk))


def call(args, text='', source=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(args, source if source is not None else io.StringIO(text), out, err)
    return code, out.getvalue(), err.getvalue()


class OutputFramingTests(unittest.TestCase):
    def test_supplied_example(self):
        self.assertEqual(call(['--seq', '-cn', '[1,2] | .[]']), (0, '\x1e1\n\x1e2\n', ''))
        self.assertEqual(call(['-cn', '[1,2] | .[]']), (0, '1\n2\n', ''))

    def test_pretty_and_formatting_flags(self):
        self.assertEqual(call(['--seq', '.'], '{"b":1,"a":[2]}'),
                         (0, '\x1e{\n  "b": 1,\n  "a": [\n    2\n  ]\n}\n', ''))
        self.assertEqual(call(['--seq', '-S', '--tab', '.'], '{"b":1,"a":2}'),
                         (0, '\x1e{\n\t"a": 2,\n\t"b": 1\n}\n', ''))
        self.assertEqual(call(['--seq', '--indent', '1', '.'], '[1]'), (0, '\x1e[\n 1\n]\n', ''))
        self.assertEqual(call(['--seq', '-ac', '.'], '"é"'), (0, '\x1e"\\u00e9"\n', ''))
        self.assertEqual(call(['-ac', '.'], '"é"'), (0, '"\\u00e9"\n', ''))

    def test_raw_and_join(self):
        self.assertEqual(call(['--seq', '-r', '.[]'], '["x",1]'), (0, '\x1ex\n\x1e1\n', ''))
        self.assertEqual(call(['--seq', '-j', '.[]'], '["x",1]'), (0, '\x1ex\x1e1', ''))
        self.assertEqual(call(['-j', '.[]'], '["x",1]'), (0, 'x1', ''))
        # A raw string that itself contains RS is printed verbatim after the prefix.
        self.assertEqual(call(['--seq', '-r', '.'], '"a\\u001eb"'), (0, '\x1ea\x1eb\n', ''))

    def test_empty_output_is_not_framed(self):
        self.assertEqual(call(['--seq', '-c', 'empty'], '1 2'), (0, '', ''))
        self.assertEqual(call(['--seq', '-c', '.'], ''), (0, '', ''))
        self.assertEqual(call(['--seq', '-c', '.'], f'{RS}{RS}\n'), (0, '', ''))

    def test_stderr_help_and_version_are_not_framed(self):
        self.assertEqual(call(['--seq', '-c', '.[] | error'], '["bad"]'),
                         (5, '', 'jq: error (at <stdin>:1): bad\n'))
        self.assertEqual(call(['--seq', '-n', '"x" | halt_error']), (5, '', 'x'))
        self.assertEqual(call(['--seq', '--version']), (0, 'jqclone-0.1.0\n', ''))
        code, out, err = call(['--seq', '--help'])
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(out.startswith('jqclone: command-line JSON processor\n'))
        self.assertNotIn(RS, out)

    def test_exit_status(self):
        self.assertEqual(call(['--seq', '-e', '.'], 'false'), (1, '\x1efalse\n', ''))
        self.assertEqual(call(['--seq', '-e', '.'], '1'), (0, '\x1e1\n', ''))
        self.assertEqual(call(['--seq', '-e', 'empty'], '1'), (4, '', ''))
        self.assertEqual(call(['--seq', '-c', '.'], f'{RS}1{RS}[1,'),
                         (4, '\x1e1\n', 'jq: parse error: Unfinished JSON term at EOF at line 1, column 6\n'))


class ReaderTests(unittest.TestCase):
    CASES = [
        ('ordinary', '1 [2] {"a":3}\n"s"', [1, [2], {'a': 3}, 's']),
        ('leading', f'{RS}1', [1]),
        ('repeated', f'{RS}{RS}{RS}[1]{RS}{RS}', [[1]]),
        ('inter-record', f'{RS}{{"a":1}}\n{RS}[2]\n', [{'a': 1}, [2]]),
        ('trailing', f'"x"{RS}', ['x']),
        ('adjacent scalars', f'{RS}1{RS}2{RS}true{RS}null{RS}-3.5{RS}false', [1, 2, True, None, -3.5, False]),
        ('scalar then container', f'1{RS}[2]{RS}"s"', [1, [2], 's']),
        ('inside container', f'[1,{RS}2{RS}]', [[1, 2]]),
        ('only separators', f'{RS}\n{RS}', []),
        ('escaped RS data', f'{RS}"a\\u001eb"{RS}{{"\\u001e":1}}', ['a\x1eb', {'\x1e': 1}]),
    ]

    def test_reader(self):
        for name, text, expected in self.CASES:
            with self.subTest(name):
                self.assertEqual(list(Reader(text, seq=True)), expected)

    def test_stream_reader(self):
        for name, text, expected in self.CASES:
            stream_expected = []
            for value in expected:
                stream_expected += list(StreamReader(BoundedSource(dumps(value, compact=True), 64)))
            for chunk in (1, 2, 3, 7):
                with self.subTest(name, chunk=chunk):
                    self.assertEqual(list(StreamReader(BoundedSource(text, chunk), seq=True)), stream_expected)

    def test_default_rejects_rs(self):
        with self.assertRaisesRegex(JSONParseError, r'^Invalid numeric literal at EOF at line 1, column 3$'):
            list(Reader(f'1{RS}2'))
        with self.assertRaisesRegex(JSONParseError, r'^Invalid numeric literal at EOF at line 1, column 2$'):
            list(Reader(f'{RS}1'))
        with self.assertRaisesRegex(JSONParseError, r'^Invalid numeric literal'):
            list(StreamReader(BoundedSource(f'{RS}1')))

    def test_unescaped_rs_in_string_stays_invalid(self):
        message = r'^Invalid string: control characters from U\+0000 through U\+001F must be escaped at line 1, column 5$'
        with self.assertRaisesRegex(JSONParseError, message):
            list(Reader(f'"a{RS}b"', seq=True))
        with self.assertRaisesRegex(JSONParseError, message):
            list(StreamReader(BoundedSource(f'"a{RS}b"'), seq=True))

    def test_rs_is_not_deleted_from_words(self):
        # RS splits tokens; it is never removed to join pieces into one token.
        with self.assertRaisesRegex(JSONParseError, r'^Invalid literal'):
            list(Reader(f'tr{RS}ue', seq=True))


class StreamingTests(unittest.TestCase):
    def test_bounded_reads_across_chunk_boundaries(self):
        text = f'{RS}{{"a":[1,2]}}\n{RS}3{RS}{RS}"x"{RS}'
        expected = (0, '\x1e[["a",0],1]\n\x1e[["a",1],2]\n\x1e[["a",1]]\n\x1e[["a"]]\n'
                       '\x1e[[],3]\n\x1e[[],"x"]\n', '')
        for chunk in range(1, len(text) + 1):
            with self.subTest(chunk=chunk):
                source = BoundedSource(text, chunk)
                self.assertEqual(call(['--seq', '-c', '--stream', '.'], source=source), expected)
        self.assertEqual(call(['-c', '--stream', '.'], '{"a":[1,2]} 3 "x"'),
                         (0, '[["a",0],1]\n[["a",1],2]\n[["a",1]]\n[["a"]]\n[[],3]\n[[],"x"]\n', ''))

    def test_long_separator_runs_are_bounded(self):
        source = BoundedSource(RS * 20000 + '1' + RS * 20000 + '[2]', 4096)
        reader = StreamReader(source, seq=True)
        self.assertEqual(list(reader), [[[], 1], [[0], 2], [[0]]])
        self.assertLess(len(reader.source), 4096 * 2)

    def test_early_delivery_and_path_reset(self):
        class GatedSource:
            def __init__(self):
                self.parts = [f'{RS}[1,', '2]', f'{RS}[3]', '']

            def read(self, size):
                assert 0 < size <= 4096
                return self.parts.pop(0)

        source = GatedSource()
        events = iter(StreamReader(source, seq=True))
        self.assertEqual(next(events), [[0], 1])
        self.assertEqual(source.parts, ['2]', f'{RS}[3]', ''])
        self.assertEqual(list(events), [[[1], 2], [[1]], [[0], 3], [[0]]])

    def test_stream_error_after_records(self):
        code, out, err = call(['--seq', '-c', '--stream', '.'], source=BoundedSource(f'{RS}1{RS}[2,'))
        self.assertEqual((code, out), (4, '\x1e[[],1]\n\x1e[[0],2]\n'))
        self.assertEqual(err, 'jq: parse error: Unfinished JSON term at EOF at line 1, column 6\n')


class CliInputTests(unittest.TestCase):
    def test_slurp(self):
        self.assertEqual(call(['--seq', '-cs', '.'], f'{RS}1{RS}[2]{RS}'), (0, '\x1e[1,[2]]\n', ''))
        self.assertEqual(call(['-cs', '.'], '1 [2]'), (0, '[1,[2]]\n', ''))
        self.assertEqual(call(['--seq', '-cs', '--stream', '.'], f'{RS}1{RS}[2]'),
                         (0, '\x1e[[[],1],[[0],2],[[0]]]\n', ''))

    def test_null_input_and_shared_inputs(self):
        self.assertEqual(call(['--seq', '-cn', '[inputs]'], f'{RS}1{RS}2{RS}3'), (0, '\x1e[1,2,3]\n', ''))
        self.assertEqual(call(['--seq', '-c', '[., input]'], f'{RS}1{RS}2{RS}3{RS}4'),
                         (0, '\x1e[1,2]\n\x1e[3,4]\n', ''))
        self.assertEqual(call(['--seq', '-cn', '1']), (0, '\x1e1\n', ''))
        self.assertEqual(call(['--seq', '-cn', '--stream', 'input'], source=BoundedSource(f'{RS}[1]')),
                         (0, '\x1e[[0],1]\n', ''))
        self.assertEqual(call(['-cn', '[inputs]'], '1 2 3'), (0, '[1,2,3]\n', ''))

    def test_raw_input_is_unchanged(self):
        # Raw line splitting is the existing str.splitlines behavior, which also
        # breaks at RS; --seq only adds the output prefix.
        self.assertEqual(call(['--seq', '-R', '.'], f'{RS}a\nb{RS}\n'), (0, '\x1e""\n\x1e"a"\n\x1e"b"\n\x1e""\n', ''))
        self.assertEqual(call(['-R', '.'], f'{RS}a\nb{RS}\n'), (0, '""\n"a"\n"b"\n""\n', ''))
        self.assertEqual(call(['--seq', '-Rs', '.'], f'{RS}a\n'), (0, '\x1e"\\u001ea\\n"\n', ''))

    def test_files_and_stdin_operand(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = pathlib.Path(tmp, 'first.json')
            second = pathlib.Path(tmp, 'second.json')
            first.write_text(f'{RS}1\n{RS}[2]\n', encoding='utf-8')
            second.write_text(f'{RS}"x"{RS}', encoding='utf-8')
            files = [str(first), '-', str(second)]
            self.assertEqual(call(['--seq', '-c', '.', *files], f'{RS}true'),
                             (0, '\x1e1\n\x1e[2]\n\x1etrue\n\x1e"x"\n', ''))
            self.assertEqual(call(['--seq', '-c', '--stream', '.', *files], source=BoundedSource(f'{RS}true')),
                             (0, '\x1e[[],1]\n\x1e[[0],2]\n\x1e[[0]]\n\x1e[[],true]\n\x1e[[],"x"]\n', ''))
            self.assertEqual(call(['--seq', '-cs', '.', str(first), str(second)]),
                             (0, '\x1e[1,[2],"x"]\n', ''))
            self.assertEqual(call(['-c', '.', str(first)]),
                             (4, '', 'jq: parse error: Invalid numeric literal at line 2, column 0\n'))
            missing = str(pathlib.Path(tmp, 'missing.json'))
            code, out, err = call(['--seq', '-c', '.', missing])
            self.assertEqual((code, out), (2, ''))
            self.assertTrue(err.startswith(f'jq: error: Could not open {missing}: '))

    def test_fromjson_and_argjson_are_unchanged(self):
        self.assertEqual(call(['--seq', '-c', '-n', '"[1]" | fromjson']), (0, '\x1e[1]\n', ''))
        code, out, err = call(['--seq', '-c', '-n', '"\\u001e1" | fromjson'])
        self.assertEqual((code, out), (5, ''))
        self.assertTrue(err.startswith('jq: error (at <unknown>): '))
        self.assertEqual(call(['--seq', '-cn', '--argjson', 'v', f'{RS}1', '$v']),
                         (2, '', 'jq: invalid JSON text passed to --argjson\n'))

    def test_subprocess(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        result = subprocess.run([sys.executable, '-m', 'jqclone', '--seq', '-c', '.a'],
                                input=f'{RS}{{"a":1}}\n{RS}{{"a":[2]}}\n'.encode(), capture_output=True,
                                cwd=ROOT, env=env, timeout=60)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'\x1e1\n\x1e[2]\n', b''))
        result = subprocess.run([sys.executable, '-m', 'jqclone', '-c', '.a'],
                                input=b'{"a":1}\n{"a":[2]}\n', capture_output=True, cwd=ROOT, env=env, timeout=60)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'1\n[2]\n', b''))


if __name__ == '__main__':
    unittest.main()
