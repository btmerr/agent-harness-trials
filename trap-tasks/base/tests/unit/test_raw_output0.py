"""jq 1.7.1 raw-output0 byte expectations, without installing jq.

Basis: Invoking jq --raw-output0 and src/main.c's process(): the flag sets
RAW_OUTPUT, RAW_NO_LF and RAW_OUTPUT0; -r/-j never clear these bits. Each
result ends in NUL, including JSON nonstrings. ASCII_OUTPUT selects the
quoted ASCII string printer before the embedded-NUL check. SEQ frames JSON
results with RS, but not raw strings. Output errors have status 5 and retain
previous results; escaped NUL inside a JSON container is safe.
"""
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jqclone.cli import main

ROOT = Path(__file__).resolve().parents[2]
ERROR = 'Cannot dump a string containing NUL with --raw-output0 option'


class RawOutput0Tests(unittest.TestCase):
    def call(self, args, data=''):
        out, err = io.StringIO(), io.StringIO()
        code = main(args, io.StringIO(data), out, err)
        return code, out.getvalue(), err.getvalue()

    def test_strings_unicode_newlines_and_empty_strings(self):
        self.assertEqual(self.call(['-n', '--raw-output0', '"a", "", "é日本", "x\\ny"']),
                         (0, 'a\x00\x00é日本\x00x\ny\x00', ''))

    def test_nonstrings_and_nested_escaped_nul(self):
        self.assertEqual(self.call(['-nc', '--raw-output0',
                                    'null, false, 12, ["x\\u0000y"], {b:2,a:"\\u0000"}']),
                         (0, 'null\x00false\x0012\x00["x\\u0000y"]\x00{"b":2,"a":"\\u0000"}\x00', ''))
        self.assertEqual(self.call(['-n', '--raw-output0', '[1,{x:2}]']),
                         (0, '[\n  1,\n  {\n    "x": 2\n  }\n]\x00', ''))

    def test_output_flags_are_additive_in_either_order(self):
        for flags in (['-r'], ['-j'], ['-rj'], ['-c'], ['-crj']):
            for args in ([*flags, '--raw-output0'], ['--raw-output0', *flags]):
                with self.subTest(args=args):
                    self.assertEqual(self.call(['-n', *args, '"x",1']), (0, 'x\x001\x00', ''))
        self.assertEqual(self.call(['-ncS', '--raw-output0', '{z:1,a:"é"}']),
                         (0, '{"a":"é","z":1}\x00', ''))

    def test_ascii_printer_precedes_raw_string_and_nul_check(self):
        for flags in (['-a', '--raw-output0'], ['--raw-output0', '-arj']):
            self.assertEqual(self.call(['-nc', *flags, '"é", "a\\u0000b", {x:"é"}']),
                             (0, '"\\u00e9"\x00"a\\u0000b"\x00{"x":"\\u00e9"}\x00', ''))

    def test_seq_only_frames_json_results(self):
        self.assertEqual(self.call(['-nc', '--seq', '--raw-output0', '"x", 1, ["\\u0000"]']),
                         (0, 'x\x00\x1e1\x00\x1e["\\u0000"]\x00', ''))
        self.assertEqual(self.call(['-nca', '--raw-output0', '--seq', '"é",true']),
                         (0, '"\\u00e9"\x00\x1etrue\x00', ''))

    def test_nul_error_is_before_any_bytes_of_that_result(self):
        for flags in ([], ['-rj'], ['--seq'], ['-e']):
            with self.subTest(flags=flags):
                self.assertEqual(self.call(['-nc', '--raw-output0', *flags,
                                            '"before", "partial\\u0000suffix", "after"']),
                                 (5, 'before\x00', f'jq: error (at <unknown>): {ERROR}\n'))
        self.assertEqual(self.call(['--raw-output0', '.'], '"bad\\u0000"\n'),
                         (5, '', f'jq: error (at <stdin>:1): {ERROR}\n'))
        # try handles language errors; a printer failure occurs outside the filter.
        self.assertEqual(self.call(['-n', '--raw-output0', 'try "\\u0000" catch "caught"']),
                         (5, '', f'jq: error (at <unknown>): {ERROR}\n'))

    def test_empty_and_exit_status(self):
        for program, code, output in [('empty', 4, ''), ('false', 1, 'false\x00'),
                                      ('null', 1, 'null\x00'), ('""', 0, '\x00'),
                                      ('false,true', 0, 'false\x00true\x00'),
                                      ('true,false', 1, 'true\x00false\x00')]:
            with self.subTest(program=program):
                self.assertEqual(self.call(['-nce', '--raw-output0', program]), (code, output, ''))
        self.assertEqual(self.call(['-n', '--seq', '--raw-output0', 'empty']), (0, '', ''))
        self.assertEqual(self.call(['--raw-output0', '.']), (0, '', ''))

    def test_subprocess_exact_bytes_with_file_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, text = Path(tmp, 'json'), Path(tmp, 'raw')
            source.write_bytes(b'1\n2\n')
            text.write_bytes('é\r\n'.encode())
            result = subprocess.run([sys.executable, '-m', 'jqclone', '-nce',
                                     '--slurpfile', 's', str(source), '--rawfile', 'r', str(text),
                                     '--raw-output0', '$r, ($s|length), ($ARGS.named.r == $r)'],
                                    cwd=ROOT, capture_output=True, timeout=60)
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (0, 'é\r\n\x002\x00true\x00'.encode(), b''))
            text.write_bytes(b'bad\x00value')
            result = subprocess.run([sys.executable, '-m', 'jqclone', '-n',
                                     '--rawfile', 'r', str(text), '--raw-output0', '"ok",$r'],
                                    cwd=ROOT, capture_output=True, timeout=60)
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (5, b'ok\x00', f'jq: error (at <unknown>): {ERROR}\n'.encode()))


if __name__ == '__main__':
    unittest.main()
