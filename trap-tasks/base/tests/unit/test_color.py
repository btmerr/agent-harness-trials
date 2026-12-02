"""jq 1.7.1 color output byte expectations, without installing jq.

Fixture basis (hand-derived, not produced by jqclone's serializer):
- https://raw.githubusercontent.com/jqlang/jq/jq-1.7.1/src/jv_print.c
  jv_dump_term emits the value's color before the value and ESC[0m after it.
  Arrays and objects re-emit their color after every member and again before
  the closing bracket. Each object key is preceded by ESC[0m, wrapped in the
  key color and ESC[0m, and followed by the object color, ':' and ESC[0m;
  pretty output adds the space after that reset. Empty containers print as
  color + '[]'/'{}' + reset. NaN prints the number color, then a nested null
  dump, then a reset. Palette order: null, false, true, number, string,
  array, object, object key; defaults 0;90 0;39 0;39 0;39 0;32 1;39 1;39 1;34.
  jq_set_colors consumes at most eight ':'-separated fields of at most 12
  digits/semicolons each, and an invalid consumed field rejects the value.
- https://raw.githubusercontent.com/jqlang/jq/jq-1.7.1/src/main.c
  An invalid JQ_COLORS prints 'Failed to set $JQ_COLORS' and keeps the
  defaults without changing the status. Raw string results use the raw
  writer (no color), or the uncolored ASCII printer with -a; other raw/join
  results use the colored JSON printer.
jqclone additionally makes the last -C/-M occurrence win and never colors
without an explicit -C.
"""
import io
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

from jqclone.cli import main
from jqclone.values import dumps

ROOT = Path(__file__).resolve().parents[2]
NUL_ERROR = 'Cannot dump a string containing NUL with --raw-output0 option'
FAILED = 'Failed to set $JQ_COLORS\n'

# '{"a":[1,"x",null,true]}' compact with the default palette (jv_print.c).
EXAMPLE = ('\x1b[1;39m{\x1b[0m\x1b[1;34m"a"\x1b[0m\x1b[1;39m:\x1b[0m'
           '\x1b[1;39m[\x1b[0;39m1\x1b[0m\x1b[1;39m,\x1b[0;32m"x"\x1b[0m\x1b[1;39m,'
           '\x1b[0;90mnull\x1b[0m\x1b[1;39m,\x1b[0;39mtrue\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m'
           '\x1b[1;39m\x1b[1;39m}\x1b[0m\n')
# The same value with JQ_COLORS='0;31:0;32:0;33:0;34:0;35:1;36:1;37:4;38'.
CUSTOM = ('\x1b[1;37m{\x1b[0m\x1b[4;38m"a"\x1b[0m\x1b[1;37m:\x1b[0m'
          '\x1b[1;36m[\x1b[0;34m1\x1b[0m\x1b[1;36m,\x1b[0;35m"x"\x1b[0m\x1b[1;36m,'
          '\x1b[0;31mnull\x1b[0m\x1b[1;36m,\x1b[0;33mtrue\x1b[0m\x1b[1;36m\x1b[1;36m]\x1b[0m'
          '\x1b[1;37m\x1b[1;37m}\x1b[0m\n')
ONE = '\x1b[0;39m1\x1b[0m\n'


class TerminalLike(io.StringIO):
    def isatty(self):
        return True


class ColorTests(unittest.TestCase):
    def call(self, argv, data='', stdout=None, **env):
        out, err = stdout or io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ):
            for name in ('JQ_COLORS', 'NO_COLOR'):
                os.environ.pop(name, None)
            os.environ.update(env)
            code = main(argv, io.StringIO(data), out, err)
        return code, out.getvalue(), err.getvalue()

    def test_requested_compact_example(self):
        self.assertEqual(self.call(['-C', '-c', '-n', '{"a":[1,"x",null,true]}']), (0, EXAMPLE, ''))

    def test_flag_spellings(self):
        for flag in ('-C', '--color-output'):
            self.assertEqual(self.call([flag, '-n', '1']), (0, ONE, ''))
        for flag in ('-M', '--monochrome-output'):
            self.assertEqual(self.call([flag, '-n', '1']), (0, '1\n', ''))

    def test_last_occurrence_wins(self):
        cases = [(['-C', '-M'], '1\n'), (['-M', '-C'], ONE), (['-CM'], '1\n'), (['-MC'], ONE),
                 (['-nCcM'], '1\n'), (['-cMnC'], ONE), (['-C', '-C'], ONE), (['-M', '-M'], '1\n'),
                 (['--color-output', '--monochrome-output'], '1\n'),
                 (['--monochrome-output', '-C'], ONE), (['-C', '-M', '--color-output'], ONE),
                 (['-MCM', '-C', '-CCM'], '1\n')]
        for flags, expected in cases:
            with self.subTest(flags=flags):
                self.assertEqual(self.call(['-n', *flags, '1']), (0, expected, ''))

    def test_flags_after_filter_and_double_dash(self):
        self.assertEqual(self.call(['-n', '1', '-C']), (0, ONE, ''))
        self.assertEqual(self.call(['-n', '-C', '1', '-M']), (0, '1\n', ''))
        self.assertEqual(self.call(['-n', '1', '--color-output']), (0, ONE, ''))
        # After --, -C is a file name; -n never reads it.
        self.assertEqual(self.call(['-n', '--', '1', '-C']), (0, '1\n', ''))
        self.assertEqual(self.call(['-n', '-C', '--', '1', '-M']), (0, ONE, ''))
        self.assertEqual(self.call(['-n', '--args', '-C', '$ARGS.positional', '--', '-M']),
                         (0, '\x1b[1;39m[\n  \x1b[0;32m"-M"\x1b[0m\x1b[1;39m\n\x1b[1;39m]\x1b[0m\n', ''))

    def test_uncolored_without_effective_color(self):
        tty = TerminalLike()
        self.assertEqual(self.call(['-nc', '{"a":[1]}'], stdout=tty, JQ_COLORS='0;31'),
                         (0, '{"a":[1]}\n', ''))
        self.assertEqual(self.call(['-nc', '{"a":[1]}'], JQ_COLORS='1;31:1;31:1;31:1;31:1;31:1;31:1;31:1;31'),
                         (0, '{"a":[1]}\n', ''))
        self.assertEqual(self.call(['-n', '[]']), (0, '[]\n', ''))
        self.assertEqual(self.call(['-nC', '-M', '{}'], stdout=TerminalLike()), (0, '{}\n', ''))

    def test_explicit_color_ignores_no_color(self):
        self.assertEqual(self.call(['-C', '-n', '1'], NO_COLOR='1'), (0, ONE, ''))

    def test_every_type_compact(self):
        expected = ('\x1b[0;90mnull\x1b[0m\n'
                    '\x1b[0;39mfalse\x1b[0m\n'
                    '\x1b[0;39mtrue\x1b[0m\n'
                    '\x1b[0;39m-1.5\x1b[0m\n'
                    '\x1b[0;32m"s"\x1b[0m\n'
                    '\x1b[1;39m[]\x1b[0m\n'
                    '\x1b[1;39m{}\x1b[0m\n'
                    '\x1b[1;39m[\x1b[1;39m[]\x1b[0m\x1b[1;39m,\x1b[1;39m{}\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n')
        self.assertEqual(self.call(['-Cnc', 'null, false, true, -1.5, "s", [], {}, [[], {}]']),
                         (0, expected, ''))

    def test_number_literals_nan_and_infinity(self):
        self.assertEqual(self.call(['-Cc', '.'], '[1.50,-0,100000000000000000000]'),
                         (0, '\x1b[1;39m[\x1b[0;39m1.50\x1b[0m\x1b[1;39m,\x1b[0;39m-0\x1b[0m\x1b[1;39m,'
                             '\x1b[0;39m100000000000000000000\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cnc', 'nan, [nan], infinite']),
                         (0, '\x1b[0;39m\x1b[0;90mnull\x1b[0m\x1b[0m\n'
                             '\x1b[1;39m[\x1b[0;39m\x1b[0;90mnull\x1b[0m\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n'
                             '\x1b[0;39m1.7976931348623157e+308\x1b[0m\n', ''))

    def test_default_pretty_nesting_and_unicode(self):
        expected = ('\x1b[1;39m{\n'
                    '  \x1b[0m\x1b[1;34m"a"\x1b[0m\x1b[1;39m:\x1b[0m \x1b[1;39m[\n'
                    '    \x1b[0;39m1\x1b[0m\x1b[1;39m,\n'
                    '    \x1b[1;39m{}\x1b[0m\x1b[1;39m\n'
                    '  \x1b[1;39m]\x1b[0m\x1b[1;39m,\n'
                    '  \x1b[0m\x1b[1;34m"ké"\x1b[0m\x1b[1;39m:\x1b[0m \x1b[0;32m"日"\x1b[0m\x1b[1;39m\n'
                    '\x1b[1;39m}\x1b[0m\n')
        self.assertEqual(self.call(['-C', '.'], '{"a":[1,{}],"ké":"日"}'), (0, expected, ''))

    def test_tab_and_every_indent(self):
        tab = ('\x1b[1;39m[\n'
               '\t\x1b[0;39m1\x1b[0m\x1b[1;39m,\n'
               '\t\x1b[1;39m{\n'
               '\t\t\x1b[0m\x1b[1;34m"k"\x1b[0m\x1b[1;39m:\x1b[0m \x1b[0;90mnull\x1b[0m\x1b[1;39m\n'
               '\t\x1b[1;39m}\x1b[0m\x1b[1;39m\n'
               '\x1b[1;39m]\x1b[0m\n')
        self.assertEqual(self.call(['-Cn', '--tab', '[1,{k:null}]']), (0, tab, ''))
        self.assertEqual(self.call(['-Cn', '--indent', '-1', '[1,{k:null}]']), (0, tab, ''))
        for n in range(8):
            one, two = ' ' * n, ' ' * (2 * n)
            expected = ('\x1b[1;39m[\n'
                        f'{one}\x1b[0;39m1\x1b[0m\x1b[1;39m,\n'
                        f'{one}\x1b[1;39m{{\n'
                        f'{two}\x1b[0m\x1b[1;34m"k"\x1b[0m\x1b[1;39m:\x1b[0m \x1b[0;90mnull\x1b[0m\x1b[1;39m\n'
                        f'{one}\x1b[1;39m}}\x1b[0m\x1b[1;39m\n'
                        '\x1b[1;39m]\x1b[0m\n')
            with self.subTest(indent=n):
                self.assertEqual(self.call(['-Cn', '--indent', str(n), '[1,{k:null}]']), (0, expected, ''))
        # -c takes precedence over indentation settings.
        self.assertEqual(self.call(['-Cnc', '--indent', '3', '[1]']),
                         (0, '\x1b[1;39m[\x1b[0;39m1\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n', ''))

    def test_sort_keys_and_ascii(self):
        self.assertEqual(self.call(['-CScn', '{b:1,a:{d:2,c:3}}']),
                         (0, '\x1b[1;39m{\x1b[0m\x1b[1;34m"a"\x1b[0m\x1b[1;39m:\x1b[0m'
                             '\x1b[1;39m{\x1b[0m\x1b[1;34m"c"\x1b[0m\x1b[1;39m:\x1b[0m\x1b[0;39m3\x1b[0m\x1b[1;39m,'
                             '\x1b[0m\x1b[1;34m"d"\x1b[0m\x1b[1;39m:\x1b[0m\x1b[0;39m2\x1b[0m\x1b[1;39m\x1b[1;39m}\x1b[0m'
                             '\x1b[1;39m,\x1b[0m\x1b[1;34m"b"\x1b[0m\x1b[1;39m:\x1b[0m\x1b[0;39m1\x1b[0m'
                             '\x1b[1;39m\x1b[1;39m}\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cac', '.'], '{"é":"日😀"}'),
                         (0, '\x1b[1;39m{\x1b[0m\x1b[1;34m"\\u00e9"\x1b[0m\x1b[1;39m:\x1b[0m'
                             '\x1b[0;32m"\\u65e5\\ud83d\\ude00"\x1b[0m\x1b[1;39m\x1b[1;39m}\x1b[0m\n', ''))
        self.assertEqual(self.call(['-CSa', '.'], '{"z":"é","a":[]}'),
                         (0, '\x1b[1;39m{\n'
                             '  \x1b[0m\x1b[1;34m"a"\x1b[0m\x1b[1;39m:\x1b[0m \x1b[1;39m[]\x1b[0m\x1b[1;39m,\n'
                             '  \x1b[0m\x1b[1;34m"z"\x1b[0m\x1b[1;39m:\x1b[0m \x1b[0;32m"\\u00e9"\x1b[0m\x1b[1;39m\n'
                             '\x1b[1;39m}\x1b[0m\n', ''))

    def test_raw_and_join(self):
        self.assertEqual(self.call(['-Crc', '-n', '"é\\tx", 1, [true], ""']),
                         (0, 'é\tx\n\x1b[0;39m1\x1b[0m\n'
                             '\x1b[1;39m[\x1b[0;39mtrue\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n\n', ''))
        self.assertEqual(self.call(['-Cjn', '"a", {}, "b", null']),
                         (0, 'a\x1b[1;39m{}\x1b[0mb\x1b[0;90mnull\x1b[0m', ''))
        self.assertEqual(self.call(['-Cr', '.[]'], '["x",{"k":"y"}]'),
                         (0, 'x\n\x1b[1;39m{\n  \x1b[0m\x1b[1;34m"k"\x1b[0m\x1b[1;39m:\x1b[0m '
                             '\x1b[0;32m"y"\x1b[0m\x1b[1;39m\n\x1b[1;39m}\x1b[0m\n', ''))

    def test_raw_ascii_strings_are_quoted_and_uncolored(self):
        self.assertEqual(self.call(['-Crac', '-n', '"é", ["é"], "plain"']),
                         (0, '"\\u00e9"\n\x1b[1;39m[\x1b[0;32m"\\u00e9"\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n"plain"\n', ''))
        self.assertEqual(self.call(['-n', '-ja', '"é", 2', '-C']),
                         (0, '"\\u00e9"\x1b[0;39m2\x1b[0m', ''))

    def test_multiple_and_no_results_and_exit_status(self):
        self.assertEqual(self.call(['-Cc', '.'], '1 "a"\n[]'),
                         (0, '\x1b[0;39m1\x1b[0m\n\x1b[0;32m"a"\x1b[0m\n\x1b[1;39m[]\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'empty']), (0, '', ''))
        for program, code, output in [('empty', 4, ''), ('null', 1, '\x1b[0;90mnull\x1b[0m\n'),
                                      ('false', 1, '\x1b[0;39mfalse\x1b[0m\n'),
                                      ('true', 0, '\x1b[0;39mtrue\x1b[0m\n'),
                                      ('1, null', 1, ONE + '\x1b[0;90mnull\x1b[0m\n')]:
            with self.subTest(program=program):
                self.assertEqual(self.call(['-Cne', program]), (code, output, ''))

    def test_output_before_errors_and_uncolored_diagnostics(self):
        self.assertEqual(self.call(['-Cnc', '1, error("x"), 2']),
                         (5, ONE, 'jq: error (at <unknown>): x\n'))
        self.assertEqual(self.call(['-Cnc', '[1], error({a:[1]})']),
                         (5, '\x1b[1;39m[\x1b[0;39m1\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n',
                          'jq: error (at <unknown>) (not a string): {"a":[1]}\n'))
        # Input errors keep the existing uncolored status and diagnostic.
        code, out, err = self.call(['-c', '.'], '1 [\n')
        self.assertEqual((code, out), (4, '1\n'))
        self.assertTrue(err.startswith('jq: parse error: '), err)
        self.assertEqual(self.call(['-Cc', '.'], '1 [\n'), (code, ONE, err))
        self.assertEqual(self.call(['-Cn', '{a:1} | debug | empty']),
                         (0, '', '["DEBUG:",{"a":1}]\n'))

    def test_json_inside_results_is_uncolored(self):
        self.assertEqual(self.call(['-Cnc', '[1,"x"] | tojson, tostring, "v=\\([null])"']),
                         (0, '\x1b[0;32m"[1,\\"x\\"]"\x1b[0m\n\x1b[0;32m"[1,\\"x\\"]"\x1b[0m\n'
                             '\x1b[0;32m"v=[null]"\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cnr', '{a:1} | tojson']), (0, '{"a":1}\n', ''))
        self.assertEqual(dumps({'a': [1]}), '{"a":[1]}')

    def test_seq_framing(self):
        self.assertEqual(self.call(['-Cnc', '--seq', '1, [null]']),
                         (0, '\x1e' + ONE + '\x1e\x1b[1;39m[\x1b[0;90mnull\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', '--seq', '{}']), (0, '\x1e\x1b[1;39m{}\x1b[0m\n', ''))

    def test_raw_output0_framing_and_nul_errors(self):
        self.assertEqual(self.call(['-Cnc', '--raw-output0', '"a", 1, {k:"v"}, ""']),
                         (0, 'a\x00\x1b[0;39m1\x1b[0m\x00\x1b[1;39m{\x1b[0m\x1b[1;34m"k"\x1b[0m\x1b[1;39m:\x1b[0m'
                             '\x1b[0;32m"v"\x1b[0m\x1b[1;39m\x1b[1;39m}\x1b[0m\x00\x00', ''))
        self.assertEqual(self.call(['-Cnc', '--seq', '--raw-output0', '"x", true']),
                         (0, 'x\x00\x1e\x1b[0;39mtrue\x1b[0m\x00', ''))
        self.assertEqual(self.call(['-Cnc', '--raw-output0', '"a", ["\\u0000"], "b\\u0000c", 3']),
                         (5, 'a\x00\x1b[1;39m[\x1b[0;32m"\\u0000"\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\x00',
                          f'jq: error (at <unknown>): {NUL_ERROR}\n'))
        self.assertEqual(self.call(['-Cnca', '--raw-output0', '"b\\u0000é", 2']),
                         (0, '"b\\u0000\\u00e9"\x00\x1b[0;39m2\x1b[0m\x00', ''))

    def test_full_partial_and_empty_palettes(self):
        self.assertEqual(self.call(['-Ccn', '{"a":[1,"x",null,true]}'],
                                   JQ_COLORS='0;31:0;32:0;33:0;34:0;35:1;36:1;37:4;38'), (0, CUSTOM, ''))
        # Omitted trailing fields keep their defaults.
        self.assertEqual(self.call(['-Ccn', '[null,false,1]'], JQ_COLORS='4;31:7'),
                         (0, '\x1b[1;39m[\x1b[4;31mnull\x1b[0m\x1b[1;39m,\x1b[7mfalse\x1b[0m\x1b[1;39m,'
                             '\x1b[0;39m1\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n', ''))
        # Empty fields produce ESC[m; a trailing separator adds nothing.
        self.assertEqual(self.call(['-Ccn', '[null,false,true]'], JQ_COLORS='::1:'),
                         (0, '\x1b[1;39m[\x1b[mnull\x1b[0m\x1b[1;39m,\x1b[mfalse\x1b[0m\x1b[1;39m,'
                             '\x1b[1mtrue\x1b[0m\x1b[1;39m\x1b[1;39m]\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS='1:'), (0, '\x1b[1mnull\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS=':'), (0, '\x1b[mnull\x1b[0m\n', ''))
        for spec in ('', '0;90', '0;90:0;39:0;39:0;39:0;32:1;39:1;39:1;34'):
            with self.subTest(spec=spec):
                self.assertEqual(self.call(['-Ccn', '{"a":[1,"x",null,true]}'], JQ_COLORS=spec), (0, EXAMPLE, ''))
        # Seven separators consume seven empty fields; the key color needs an eighth.
        self.assertEqual(self.call(['-Ccn', '{"k":{}}'], JQ_COLORS=':::::::'),
                         (0, '\x1b[m{\x1b[0m\x1b[1;34m"k"\x1b[0m\x1b[m:\x1b[0m\x1b[m{}\x1b[0m\x1b[m\x1b[m}\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Ccn', '{"k":{}}'], JQ_COLORS='::::::::'),
                         (0, '\x1b[m{\x1b[0m\x1b[m"k"\x1b[0m\x1b[m:\x1b[0m\x1b[m{}\x1b[0m\x1b[m\x1b[m}\x1b[0m\n', ''))

    def test_field_length_boundary_and_extra_fields(self):
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS='0;1;2;3;4;56'),
                         (0, '\x1b[0;1;2;3;4;56mnull\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS='0;1;2;3;4;567'),
                         (0, '\x1b[0;90mnull\x1b[0m\n', FAILED))
        self.assertEqual(self.call(['-Cn', 'false'], JQ_COLORS=':123456789012'),
                         (0, '\x1b[123456789012mfalse\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'false'], JQ_COLORS=':1234567890123'),
                         (0, '\x1b[0;39mfalse\x1b[0m\n', FAILED))
        # Fields after the eighth are ignored, even when invalid.
        self.assertEqual(self.call(['-Ccn', '{"k":null}'], JQ_COLORS='1:2:3:4:5:6:7:8:bogus value'),
                         (0, '\x1b[7m{\x1b[0m\x1b[8m"k"\x1b[0m\x1b[7m:\x1b[0m\x1b[1mnull\x1b[0m\x1b[7m\x1b[7m}\x1b[0m\n', ''))

    def test_invalid_palettes(self):
        for spec in ('x', '1;31:red', '0;31:0;32:0;33:0;34:0;35:1;36:1;37:4;3x', '1,2', ' 1', '1:2: ', '\x1b[1'):
            with self.subTest(spec=spec):
                # An invalid field rejects the whole value, including earlier valid fields.
                self.assertEqual(self.call(['-Ccn', '{"a":[1,"x",null,true]}'], JQ_COLORS=spec), (0, EXAMPLE, FAILED))
        self.assertEqual(self.call(['-n', '1'], JQ_COLORS='x'), (0, '1\n', FAILED))
        self.assertEqual(self.call(['-nM', '1'], JQ_COLORS='x'), (0, '1\n', FAILED))
        self.assertEqual(self.call(['-Cne', 'null'], JQ_COLORS='x'), (1, '\x1b[0;90mnull\x1b[0m\n', FAILED))
        self.assertEqual(self.call(['-Cn', 'error("e")'], JQ_COLORS='x'),
                         (5, '', FAILED + 'jq: error (at <unknown>): e\n'))
        # Validation follows argument parsing and precedes compilation.
        self.assertEqual(self.call(['-C', '--indent'], JQ_COLORS='x'), (2, '', 'jq: --indent takes one parameter\n'))
        self.assertEqual(self.call(['-C', '-n', '--bogus', '1'], JQ_COLORS='x'),
                         (2, '', '/usr/bin/jq: Unknown option --bogus\n'))
        code, out, err = self.call(['-Cn', 'nosuch'], JQ_COLORS='x')
        self.assertEqual((code, out), (3, ''))
        self.assertTrue(err.startswith(FAILED + 'jq: error: nosuch/0 is not defined'), err)

    def test_palette_isolation_between_invocations(self):
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS='4'), (0, '\x1b[4mnull\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'null']), (0, '\x1b[0;90mnull\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS='5:x'), (0, '\x1b[0;90mnull\x1b[0m\n', FAILED))
        self.assertEqual(self.call(['-Cn', 'null']), (0, '\x1b[0;90mnull\x1b[0m\n', ''))
        self.assertEqual(self.call(['-Cn', 'null'], JQ_COLORS='6'), (0, '\x1b[6mnull\x1b[0m\n', ''))
        self.assertEqual(self.call(['-n', 'null'], JQ_COLORS='6'), (0, 'null\n', ''))


class ColorSubprocessTests(unittest.TestCase):
    def run_cli(self, args, stdin=b'', **env):
        environ = {k: v for k, v in os.environ.items() if k not in ('JQ_COLORS', 'NO_COLOR')}
        environ.update(env)
        result = subprocess.run([sys.executable, '-m', 'jqclone', *args], input=stdin, cwd=ROOT,
                                env=environ, capture_output=True, timeout=60)
        return result.returncode, result.stdout, result.stderr

    def test_requested_example_and_precedence(self):
        self.assertEqual(self.run_cli(['-C', '-c', '-n', '{"a":[1,"x",null,true]}']), (0, EXAMPLE.encode(), b''))
        self.assertEqual(self.run_cli(['-c', '-n', '{"a":[1,"x",null,true]}']),
                         (0, b'{"a":[1,"x",null,true]}\n', b''))
        self.assertEqual(self.run_cli(['-cnC', '1', '-M']), (0, b'1\n', b''))
        self.assertEqual(self.run_cli(['-cnM', '1', '--color-output'], NO_COLOR='1'), (0, ONE.encode(), b''))

    def test_raw_and_ascii_combinations(self):
        self.assertEqual(self.run_cli(['-Cr', '.[]'], '["é",2]'.encode()),
                         (0, 'é\n\x1b[0;39m2\x1b[0m\n'.encode(), b''))
        self.assertEqual(self.run_cli(['-Craj', '.[]'], '["é",2]'.encode()),
                         (0, b'"\\u00e9"\x1b[0;39m2\x1b[0m', b''))

    def test_custom_and_invalid_palettes(self):
        self.assertEqual(self.run_cli(['-Ccn', '{"a":[1,"x",null,true]}'],
                                      JQ_COLORS='0;31:0;32:0;33:0;34:0;35:1;36:1;37:4;38'),
                         (0, CUSTOM.encode(), b''))
        self.assertEqual(self.run_cli(['-Ccn', '{"a":[1,"x",null,true]}'], JQ_COLORS='0;31:nope'),
                         (0, EXAMPLE.encode(), FAILED.encode()))
        self.assertEqual(self.run_cli(['-n', '1'], JQ_COLORS='nope'), (0, b'1\n', FAILED.encode()))


if __name__ == '__main__':
    unittest.main()
