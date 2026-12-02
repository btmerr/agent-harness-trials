import contextlib
import io
import os
import unittest
from unittest import mock

import jqclone
from jqclone import api, values


@contextlib.contextmanager
def quiet():
    # Any CLI-style diagnostic would land in these buffers.
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield out, err


class CompileRunTest(unittest.TestCase):
    def test_public_names(self):
        self.assertEqual(jqclone.__version__, '0.1.0')
        self.assertTrue(callable(jqclone.compile))
        self.assertIs(jqclone.CompileError, values.CompileError)
        self.assertIs(jqclone.JQError, values.JQError)

    def test_readme_example(self):
        program = jqclone.compile('.a[] | . * 2')
        self.assertEqual(program.run({'a': [1, 2]}), [2, 4])
        self.assertEqual([type(v) for v in program.run({'a': [1, 2]})], [int, int])

    def test_output_cardinality(self):
        self.assertEqual(jqclone.compile('empty').run(1), [])
        self.assertEqual(jqclone.compile('null').run(1), [None])
        self.assertEqual(jqclone.compile('[]').run(1), [[]])
        self.assertEqual(jqclone.compile('[1, 2]').run(None), [[1, 2]])
        self.assertEqual(jqclone.compile('.[]').run([1, 2]), [1, 2])
        self.assertEqual(jqclone.compile('3, 1, 2').run(None), [3, 1, 2])
        self.assertEqual(jqclone.compile('.').run(), [None])

    def test_json_value_types(self):
        doc = {'s': 'é', 'i': 3, 'f': 1.5, 't': True, 'n': None, 'l': [1, 'x'], 'o': {'k': False}}
        self.assertEqual(jqclone.compile('.').run(doc), [doc])
        self.assertEqual(jqclone.compile('.[] | type').run([None, True, 1, 1.5, 'a', [], {}]),
                         ['null', 'boolean', 'number', 'number', 'string', 'array', 'object'])
        result = jqclone.compile('.f, .t, .i / 2').run(doc)
        self.assertEqual(result, [1.5, True, 1.5])
        self.assertIs(type(result[1]), bool)
        self.assertEqual(jqclone.compile('{a: (.l | length), b: .o}').run(doc), [{'a': 2, 'b': {'k': False}}])

    def test_reuse_without_reparsing(self):
        with mock.patch.object(api, 'parse', wraps=api.parse) as parse:
            program = jqclone.compile('.[] | . + 1')
            self.assertEqual(program.run([1, 2]), [2, 3])
            self.assertEqual(program.run([10]), [11])
            self.assertEqual(program.run([]), [])
        self.assertEqual(parse.call_count, 1)

    def test_input_is_not_mutated(self):
        doc = {'a': [1, 2]}
        self.assertEqual(jqclone.compile('.a += [3] | del(.a[0])').run(doc), [{'a': [2, 3]}])
        self.assertEqual(doc, {'a': [1, 2]})


class VariableTest(unittest.TestCase):
    def test_plain_names(self):
        program = jqclone.compile('{name: $name, n: $n}')
        self.assertEqual(program.run(None, {'name': 'é', 'n': {'x': 1}}), [{'name': 'é', 'n': {'x': 1}}])
        self.assertEqual(jqclone.compile('$ARGS').run(None, {'x': [1]}), [{'positional': [], 'named': {'x': [1]}}])

    def test_defaults(self):
        self.assertEqual(jqclone.compile('$ARGS').run(), [{'positional': [], 'named': {}}])
        with mock.patch.dict(os.environ, {'JQCLONE_API_TEST': 'v'}):
            self.assertEqual(jqclone.compile('$ENV.JQCLONE_API_TEST, env.JQCLONE_API_TEST').run(), ['v', 'v'])

    def test_variables_do_not_leak(self):
        program = jqclone.compile('$x + 1')
        self.assertEqual(program.run(None, {'x': 1}), [2])
        with self.assertRaises(jqclone.CompileError):
            program.run(None)
        with self.assertRaises(jqclone.CompileError):
            jqclone.compile('$x').run(None, {})
        self.assertEqual(program.run(None, {'x': 10}), [11])

    def test_lexical_shadowing(self):
        program = jqclone.compile('[$x, (2 as $x | $x), $x, (def f: $x; 3 as $x | f)]')
        self.assertEqual(program.run(None, {'x': 1}), [[1, 2, 1, 1]])
        self.assertEqual(jqclone.compile('.[] as $x | $x * $y').run([1, 2], {'x': 100, 'y': 3}), [3, 6])
        greet = jqclone.compile(r'"\($greeting), \(.)", (. as $greeting | $greeting)')
        self.assertEqual(greet.run('Ada', {'greeting': 'hi'}), ['hi, Ada', 'Ada'])
        with self.assertRaises(jqclone.CompileError):
            greet.run('Ada')

    def test_variables_argument_not_mutated(self):
        supplied = {'x': [1]}
        self.assertEqual(jqclone.compile('$x | . += [2]').run(None, supplied), [[1, 2]])
        self.assertEqual(supplied, {'x': [1]})

    def test_missing_variable_before_evaluation(self):
        program = jqclone.compile('if false then $missing else error("evaluated") end')
        with quiet() as (out, err), self.assertRaises(jqclone.CompileError) as caught:
            program.run(None)
        self.assertEqual(caught.exception.message, '$missing is not defined')
        self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))
        with self.assertRaises(jqclone.JQError):
            program.run(None, {'missing': 1})

    def test_unknown_function_is_compile_error(self):
        program = jqclone.compile('if false then nosuch else 1 end')
        with self.assertRaises(jqclone.CompileError):
            program.run(None)


class ErrorTest(unittest.TestCase):
    def test_syntax_error_at_compile(self):
        for source in ('.a[', '1 +', '{a:', 'if . then 1'):
            with self.subTest(source=source), quiet() as (out, err):
                with self.assertRaises(jqclone.CompileError) as caught:
                    jqclone.compile(source)
                self.assertIn('syntax error', str(caught.exception))
                self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))

    def test_runtime_error(self):
        with quiet() as (out, err), self.assertRaises(jqclone.JQError) as caught:
            jqclone.compile('error("boom")').run(None)
        self.assertEqual(str(caught.exception), 'boom')
        self.assertEqual(caught.exception.value, 'boom')
        self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))

    def test_error_after_partial_output(self):
        program = jqclone.compile('1, error("boom"), 2')
        with quiet() as (out, err), self.assertRaises(jqclone.JQError) as caught:
            program.run(None)
        self.assertEqual(str(caught.exception), 'boom')
        self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))

    def test_type_error_and_catch(self):
        with self.assertRaises(jqclone.JQError) as caught:
            jqclone.compile('.a').run(1)
        self.assertTrue(str(caught.exception).startswith('Cannot index number with'))
        self.assertEqual(jqclone.compile('try error("boom") catch .').run(None), ['boom'])
        self.assertEqual(jqclone.compile('.[] | try (if . > 1 then error("x") else . end) catch "c"').run([1, 2]), [1, 'c'])

    def test_catch_both(self):
        caught = []
        for source in ('.[', 'error("boom")'):
            try:
                jqclone.compile(source).run(None)
            except (jqclone.CompileError, jqclone.JQError) as exc:
                caught.append(type(exc))
        self.assertEqual(caught, [jqclone.CompileError, jqclone.JQError])

    def test_program_still_usable_after_error(self):
        program = jqclone.compile('if . then error("boom") else 5 end')
        with self.assertRaises(jqclone.JQError):
            program.run(True)
        self.assertEqual(program.run(False), [5])


if __name__ == '__main__':
    unittest.main()
