import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from jqclone.cli import main
from jqclone.runtime import run

ROOT = Path(__file__).resolve().parents[2]


class UnreadInput(io.StringIO):
    """stdin that fails the test if anything reads it."""
    def read(self, *args):
        raise AssertionError('stdin was consumed')

    readline = __iter__ = read


class CLITests(unittest.TestCase):
    def call(self, argv, data=''):
        out, err = io.StringIO(), io.StringIO()
        code = main(argv, io.StringIO(data), out, err)
        return code, out.getvalue(), err.getvalue()

    def test_flags(self):
        self.assertEqual(self.call(['-cn', '--arg', 'v', 'é', '$v']), (0, '"é"\n', ''))
        self.assertEqual(self.call(['-crj', '.[]'], '["a","b"]'), (0, 'ab', ''))
        self.assertEqual(self.call(['-ce', 'empty'], 'null'), (4, '', ''))

    def test_shared_inputs(self):
        self.assertEqual(self.call(['-cn', '[inputs]'], '1\n2\n3\n'), (0, '[1,2,3]\n', ''))
        self.assertEqual(self.call(['-c', '[., input]'], '1\n2\n'), (0, '[1,2]\n', ''))

    def test_error_preserves_prior_output(self):
        code, out, err = self.call(['-c', '., error("bad")'], '1\n')
        self.assertEqual((code, out), (5, '1\n'))
        self.assertTrue(err.startswith('jq: error (at <stdin>:1): bad'))

    def test_sql_success(self):
        # Brian's example: index rows, join by string key, then test membership.
        program = ('INDEX(({id:1},{id:2}); .id) as $idx | '
                   'JOIN($idx; ({id:1},{id:3}); (.id|tostring); '
                   '{id:.[0].id, found:(.[1] != null)}) | '
                   'if .id == 1 then '
                   '(if .found and (.id | IN(1,2)) then . '
                   'else error("SQL smoke mismatch") end) else '
                   '(if .found == false then . '
                   'else error("SQL smoke mismatch") end) end')
        self.assertEqual(self.call(['-cn', program]),
                         (0, '{"id":1,"found":true}\n{"id":3,"found":false}\n', ''))
        self.assertEqual(self.call(['-c', 'INDEX(.id)'],
                                   '[{"id":1},{"id":"1"}]'),
                         (0, '{"1":{"id":"1"}}\n', ''))
        self.assertEqual(self.call(['-cn', 'IN((1,2); (2,error("late")))']),
                         (0, 'true\n', ''))
        self.assertEqual(self.call(['-cn', '1 | IN((1,error("late")))']),
                         (0, 'true\n', ''))

    def test_sql_errors_and_prior_output(self):
        for program, output, message in [
            ('INDEX(.)', '', 'Cannot iterate over null (null)'),
            ('JOIN({"1":2}; 1; .)', '', 'Cannot index object with number'),
            ('JOIN({a:1}; ("a",error("late")); .)', '["a",1]\n', 'late'),
            ('JOIN(({a:1},error("index")); "a"; .)', '["a",1]\n', 'index'),
            ('JOIN({a:1}; "a"; .; (.[1],error("final")))', '1\n', 'final'),
            ('JOIN({a:1}; (.,error("collected")))', '',
             'Cannot iterate over null (null)'),
        ]:
            with self.subTest(program=program):
                code, out, err = self.call(['-cn', program])
                self.assertEqual((code, out), (5, output))
                self.assertEqual(err.splitlines()[0],
                                 'jq: error (at <unknown>): ' + message)
        self.assertEqual(self.call(['-c', 'JOIN({}; .[]; .)'], '[1]'),
                         (5, '', 'jq: error (at <stdin>:1): Cannot index object with number\n'))


class ArgumentTests(unittest.TestCase):
    def call(self, argv, data=''):
        out, err = io.StringIO(), io.StringIO()
        code = main(argv, io.StringIO(data), out, err)
        return code, out.getvalue(), err.getvalue()

    def args(self, *argv, data=''):
        code, out, err = self.call(['-nc', *argv], data)
        self.assertEqual((code, err), (0, ''))
        return [json.loads(line) for line in out.splitlines()]

    def test_defaults(self):
        self.assertEqual(self.args('$ARGS'), [{'positional': [], 'named': {}}])
        self.assertEqual(self.args('$ARGS', '--args'), [{'positional': [], 'named': {}}])
        self.assertEqual(self.args('$ARGS', '--jsonargs'), [{'positional': [], 'named': {}}])

    def test_string_positional_order_and_values(self):
        self.assertEqual(self.args('$ARGS.positional', '--args', 'b', 'a', '', 'é 日本', '1', 'null', '-'),
                         [['b', 'a', '', 'é 日本', '1', 'null', '-']])
        self.assertEqual(self.args('$ARGS.positional[]', '--args', 'x', 'x'), ['x', 'x'])

    def test_json_positional_types(self):
        values = ['null', 'true', 'false', '0', '-1.5', '1e3', '"é"', '""', '[]', '{}',
                  '[1,{"a":[null,"x"]}]', ' {"b":2,"a":1} ']
        self.assertEqual(self.args('$ARGS.positional', '--jsonargs', *values),
                         [[None, True, False, 0, -1.5, 1000, 'é', '', [], {}, [1, {'a': [None, 'x']}], {'b': 2, 'a': 1}]])
        code, out, err = self.call(['-n', '$ARGS.positional[2] | keys_unsorted', '--jsonargs', '1', '2', '{"b":2,"a":1}'])
        self.assertEqual((code, out, err), (0, '[\n  "b",\n  "a"\n]\n', ''))
        self.assertEqual(self.args('$ARGS.positional | map(type)', '--jsonargs', 'null', 'true', '1', '"s"', '[]', '{}'),
                         [['null', 'boolean', 'number', 'string', 'array', 'object']])

    def test_repeated_modes(self):
        self.assertEqual(self.args('$ARGS.positional', '--args', '1', '--jsonargs', '1', '--args', '[2]', '--jsonargs', '[2]'),
                         [['1', 1, '[2]', [2]]])
        self.assertEqual(self.args('$ARGS.positional', '--jsonargs', '--args', '1'), [['1']])
        self.assertEqual(self.args('$ARGS.positional', '--args', '--args', 'a'), [['a']])

    def test_named_variables(self):
        self.assertEqual(self.args('[$s, $j, $ARGS.named]', '--arg', 's', '{"a":1}', '--argjson', 'j', '{"a":[1,"é"]}'),
                         [['{"a":1}', {'a': [1, 'é']}, {'s': '{"a":1}', 'j': {'a': [1, 'é']}}]])
        self.assertEqual(self.args('[$e, $ARGS.named]', '--arg', 'e', ''), [['', {'e': ''}]])
        # Repeated names keep the first binding.
        self.assertEqual(self.call(['-nc', '[$b, $a, $ARGS.named]', '--arg', 'b', '1', '--argjson', 'a', '2', '--argjson', 'b', '3']),
                         (0, '["1",2,{"b":"1","a":2}]\n', ''))
        self.assertEqual(self.args('$ARGS', '--arg', 'n', 'v', '--args', 'p', '--argjson', 'm', '[1]', 'q'),
                         [{'positional': ['p', 'q'], 'named': {'n': 'v', 'm': [1]}}])
        self.assertEqual(self.args('$ARGS', '--args', '--arg', 'x', 'y', 'z'),
                         [{'positional': ['z'], 'named': {'x': 'y'}}])

    def test_repeated_names_keep_first_binding(self):
        pairs = [('--arg', 'first', '"first"'), ('--argjson', '1', '1')]
        for flag1, value1, expected in pairs:
            for flag2, value2 in [('--arg', 'second'), ('--argjson', '2')]:
                with self.subTest(first=flag1, second=flag2):
                    self.assertEqual(self.call(['-nc', '[$x, $ARGS.named]', flag1, 'x', value1, flag2, 'x', value2]),
                                     (0, f'[{expected},{{"x":{expected}}}]\n', ''))
        # Duplicate detection depends on name presence, not value truthiness.
        for first in ['false', 'null', '0', '""']:
            for flag2, value2 in [('--arg', 'second'), ('--argjson', '2')]:
                with self.subTest(first=first, second=flag2):
                    self.assertEqual(self.call(['-nc', '[$x, $ARGS.named]', '--argjson', 'x', first, flag2, 'x', value2]),
                                     (0, f'[{first},{{"x":{first}}}]\n', ''))
        self.assertEqual(self.call(['-nc', '[$x, $ARGS.named]', '--arg', 'x', '', '--argjson', 'x', '2']),
                         (0, '["",{"x":""}]\n', ''))

    def test_repeated_argjson_is_not_parsed(self):
        self.assertEqual(self.call(['-nc', '[$x, $ARGS.named]', '--arg', 'x', 'v', '--argjson', 'x', '{']),
                         (0, '["v",{"x":"v"}]\n', ''))
        self.assertEqual(self.call(['-nc', '[$x, $ARGS.named]', '--argjson', 'x', '[1]', '--argjson', 'x', 'nope']),
                         (0, '[[1],{"x":[1]}]\n', ''))
        code, out, err = self.call(['-nc', '$x', '--arg', 'x', 'v', '--argjson', 'y', '{'])
        self.assertEqual((code, out, err.splitlines()[0]), (2, '', 'jq: invalid JSON text passed to --argjson'))

    def test_option_placement_and_filter(self):
        # The first non-option is the filter even after --args.
        self.assertEqual(self.call(['--args', '-n', '$ARGS.positional', 'a', '-c', 'b']), (0, '["a","b"]\n', ''))
        self.assertEqual(self.call(['--jsonargs', '$ARGS.positional', '-nc', '1', '--tab', '2']), (0, '[1,2]\n', ''))
        self.assertEqual(self.call(['-n', '--args', '$ARGS.positional', '-1']),
                         (0, '[\n  "-1"\n]\n', ''))

    def test_double_dash(self):
        self.assertEqual(self.args('$ARGS.positional', '--args', 'a', '--', '-c', '--jsonargs', '--', 'b'),
                         [['a', '-c', '--jsonargs', '--', 'b']])
        self.assertEqual(self.args('$ARGS.positional', '--jsonargs', '--', '-1', '{"a":1}'), [[-1, {'a': 1}]])
        self.assertEqual(self.call(['-nc', '--args', '--', '$ARGS.positional', '-n']), (0, '["-n"]\n', ''))
        self.assertEqual(self.call(['-c', '--', '.']), (0, '', ''))

    def test_files_versus_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp, 'first.json'), Path(tmp, 'second.json')
            first.write_text('1\n2\n', encoding='utf-8')
            second.write_text('3\n', encoding='utf-8')
            self.assertEqual(self.call(['-c', '[., $ARGS.positional]', str(first), '--args', str(second), 'x']),
                             (0, '[1,["%s","x"]]\n[2,["%s","x"]]\n' % (second, second), ''))
            self.assertEqual(self.call(['-c', '.', str(first), '--jsonargs', '7', '--args', 'y', '--', str(second)]),
                             (0, '1\n2\n', ''))
            self.assertEqual(self.call(['-nc', '[inputs, input_filename, $ARGS.positional]', str(first), '--args', '-']),
                             (0, '[1,2,"%s",["-"]]\n' % first, ''))
            self.assertEqual(self.call(['-c', '[., $ARGS.positional]', '--args', 'a'], '5\n6\n'),
                             (0, '[5,["a"]]\n[6,["a"]]\n', ''))
            self.assertEqual(self.call(['-c', '.', '--args', str(first), '--', str(second)], '9'), (0, '9\n', ''))
            self.assertEqual(self.call(['-c', '.', str(first), '--', str(second)]), (0, '1\n2\n3\n', ''))

    def test_invalid_jsonargs(self):
        for argv in [
            ['.', '--jsonargs', '{'],
            ['.', '--jsonargs', '1', 'tru', '2'],
            ['.', '--jsonargs', ''],
            ['.', '--jsonargs', '1 2'],
            ['.', '--jsonargs', "'x'"],
            ['.', '--jsonargs', 'abc', '--argjson', 'x', '{'],
            ['.', 'missing-file.json', '--jsonargs', 'abc'],
            ['.[', '--jsonargs', 'abc'],
            ['.', '--jsonargs', 'abc', '--definitely-unknown'],
        ]:
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                code = main(argv, UnreadInput('1\n'), out, err)
                self.assertEqual((code, out.getvalue()), (2, ''))
                self.assertEqual(err.getvalue().splitlines()[0], 'jq: invalid JSON text passed to --jsonargs')
        # Invalid text is accepted as a string under --args.
        self.assertEqual(self.args('$ARGS.positional', '--jsonargs', '1', '--args', '{'), [[1, '{']])

    def test_argument_usage_errors_do_not_read_input(self):
        for argv, message in [
            (['.', '--argjson', 'x', '{'], 'jq: invalid JSON text passed to --argjson'),
            (['.', '--arg', 'x'], 'jq: --arg takes two parameters'),
            (['.', '--argjson', 'x'], 'jq: --argjson takes two parameters'),
        ]:
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                self.assertEqual(main(argv, UnreadInput('1'), out, err), 2)
                self.assertEqual((out.getvalue(), err.getvalue().splitlines()[0]), ('', message))

    def test_subprocess(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8='1')
        result = subprocess.run([sys.executable, '-m', 'jqclone', '-nce',
                                 'if $ARGS == {positional:["a","b"],named:{}} then $ARGS else error("argument smoke mismatch") end',
                                 '--args', 'a', 'b'], capture_output=True, cwd=ROOT, env=env, timeout=60)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, b'{"positional":["a","b"],"named":{}}\n', b''))
        result = subprocess.run([sys.executable, '-m', 'jqclone', '-c', '[., $ARGS]', '--arg', 'n', 'é',
                                 '--jsonargs', '{"k":[1,null]}', '"日本"'],
                                input='true\n'.encode(), capture_output=True, cwd=ROOT, env=env, timeout=60)
        self.assertEqual((result.returncode, result.stdout.decode('utf-8'), result.stderr),
                         (0, '[true,{"positional":[{"k":[1,null]},"日本"],"named":{"n":"é"}}]\n', b''))
        result = subprocess.run([sys.executable, '-m', 'jqclone', '.', '--jsonargs', 'nope'],
                                input=b'1\n', capture_output=True, cwd=ROOT, env=env, timeout=60)
        self.assertEqual((result.returncode, result.stdout), (2, b''))
        self.assertEqual(result.stderr.decode().splitlines()[0], 'jq: invalid JSON text passed to --jsonargs')


class EnvironmentTests(unittest.TestCase):
    ENV = {'JQ_PLAIN': 'value', 'JQ_EMPTY': '', 'JQ_JSON': '{"a":1}', 'JQ_NUM': '42',
           'JQ_UNICODE': 'é 日本 ✓'}
    PROGRAM = '[$ENV.JQ_PLAIN, $ENV.JQ_EMPTY, $ENV.JQ_JSON, $ENV.JQ_NUM, $ENV.JQ_UNICODE, $ENV.JQ_MISSING]'
    EXPECTED = ['value', '', '{"a":1}', '42', 'é 日本 ✓', None]

    def cli(self, program):
        out, err = io.StringIO(), io.StringIO()
        code = main(['-nc', program], io.StringIO(''), out, err)
        self.assertEqual((code, err.getvalue()), (0, ''))
        return json.loads(out.getvalue())

    def test_cli_env(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertEqual(self.cli(self.PROGRAM), self.EXPECTED)
            self.assertEqual(self.cli(self.PROGRAM.replace('$ENV', 'env')), self.EXPECTED)
            self.assertEqual(self.cli('$ENV'), self.ENV)
            self.assertEqual(self.cli('env'), self.ENV)
            self.assertEqual(self.cli('[$ENV[] | type] | unique'), ['string'])
            self.assertEqual(self.cli('$ENV == env'), True)
            self.assertEqual(self.cli('[$ENV.JQ_JSON | fromjson, (env.JQ_NUM | tonumber)]'), [{'a': 1}, 42])

    def test_fresh_environment_between_calls(self):
        with mock.patch.dict(os.environ, {'JQ_A': 'one'}, clear=True):
            self.assertEqual(self.cli('[$ENV, env]'), [{'JQ_A': 'one'}, {'JQ_A': 'one'}])
            self.assertEqual(list(run('[$ENV, env]')), [[{'JQ_A': 'one'}, {'JQ_A': 'one'}]])
        with mock.patch.dict(os.environ, {'JQ_B': ''}, clear=True):
            self.assertEqual(self.cli('[$ENV, env, $ENV.JQ_A]'), [{'JQ_B': ''}, {'JQ_B': ''}, None])
            self.assertEqual(list(run('[$ENV, env, env.JQ_A]')), [[{'JQ_B': ''}, {'JQ_B': ''}, None]])
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.cli('[$ENV, env]'), [{}, {}])
            self.assertEqual(list(run('[$ENV, env]')), [[{}, {}]])

    def test_runtime_env(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertEqual(list(run(self.PROGRAM)), [self.EXPECTED])
            self.assertEqual(list(run(self.PROGRAM.replace('$ENV', 'env'))), [self.EXPECTED])
            self.assertEqual(list(run('$ENV.JQ_UNICODE | length')), [6])

    def test_subprocess_explicit_environment(self):
        env = dict(self.ENV, PYTHONPATH=str(ROOT), PYTHONUTF8='1')
        program = (f'[{self.PROGRAM}, {self.PROGRAM.replace("$ENV", "env")}, '
                   '($ENV | with_entries(select(.key | startswith("JQ_")))), ([env[] | type] | unique)]')
        result = subprocess.run([sys.executable, '-m', 'jqclone', '-nc', program],
                                capture_output=True, cwd=ROOT, env=env, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, b''))
        self.assertEqual(json.loads(result.stdout.decode('utf-8')),
                         [self.EXPECTED, self.EXPECTED, self.ENV, ['string']])
        result = subprocess.run([sys.executable, '-m', 'jqclone', '-n', '$ENV.JQ_PLAIN, env.JQ_EMPTY'],
                                capture_output=True, cwd=ROOT, env=dict(env, JQ_PLAIN='other', JQ_EMPTY='x'), timeout=60)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'"other"\n"x"\n', b''))


if __name__ == '__main__': unittest.main()
