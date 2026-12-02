"""Fixed expectations derived from jq-1.7.1/src/builtin.jq's SQL definitions.

INDEX uses reduce and plain assignment (all key paths update one object).
IN/2 is any(src == s; .), so s is the outer loop. JOIN binds $idx before running its row filters.
No reference jq or implementation-generated expectations are used here.
"""
import io
import unittest

from jqclone.parser import parse
from jqclone.runtime import Cell, Environment, Runtime, run
from jqclone.values import JQError


class SQLTests(unittest.TestCase):
    def check(self, program, expected, value=None):
        self.assertEqual(list(run(program, value)), expected)

    def test_discovery_and_lowercase(self):
        names = list(run('builtins'))[0]
        for signature in ('INDEX/1', 'INDEX/2', 'IN/1', 'IN/2',
                          'JOIN/2', 'JOIN/3', 'JOIN/4'):
            self.assertIn(signature, names)
        self.check('"x" | in({x:1})', [True])
        self.check('index("b")', [1], 'abc')
        self.check('join("-")', ['1--true'], [1, None, True])

    def test_index_conversion_and_collisions(self):
        self.check('INDEX(.)', [{'1': '1', 'true': True, 'false': False,
                                'null': None, '[1]': [1], '{"a":1}': {'a': 1}}],
                   [1, '1', True, False, None, [1], {'a': 1}])
        self.check('INDEX(.id)', [{'1': {'id': '1', 'v': 'last'}}],
                   [{'id': 1, 'v': 'first'}, {'id': '1', 'v': 'last'}])
        self.check('INDEX((1,2); "same")', [{'same': 2}])

    def test_index_order_and_filter_context(self):
        self.check('INDEX(.id) | keys_unsorted', [['b', 'a']],
                   {'z': {'id': 'b'}, 'a': {'id': 'a'}, 'm': {'id': 'b'}})
        self.assertEqual(list(run('INDEX(.rows[]; .id + $suffix)',
                                  {'rows': [{'id': 'a'}]}, {'suffix': '!'})),
                         [{'a!': {'id': 'a'}}])
        self.check('INDEX((1,2); (., .+10))', [{'1': 1, '11': 1, '2': 2, '12': 2}])
        self.check('INDEX((1,2); if . == 1 then empty else . end)', [{'2': 2}])

    def test_index_empty_and_errors(self):
        for program, value in [('INDEX(.)', []), ('INDEX(.)', {}),
                               ('INDEX(empty; error("unused"))', None),
                               ('INDEX((1,2); empty)', None)]:
            self.check(program, [{}], value)
        self.check('try INDEX(.) catch .', ['Cannot iterate over null (null)'])
        self.check('try INDEX((1,error("row")); .) catch .', ['row'])
        self.check('try INDEX(1; (.,error("key"))) catch .', ['key'])

    def test_in_equality(self):
        for value, source, expected in [
            (True, '1', False), (1, 'true', False), (False, '0', False),
            (None, 'null', True), ([1, True], '[1,1]', False),
            ([1, True], '[1,true]', True),
            ({'a': 1, 'b': [None]}, '{b:[null],a:1}', True),
            ({'a': 1}, '{a:1,b:2}', False), ('1', '1', False)]:
            with self.subTest(value=value, source=source):
                self.check('IN(' + source + ')', [expected], value)
        self.check('IN(empty)', [False])
        # == evaluates its right operand first, so s runs even when src is empty.
        self.check('try IN(empty; error("s first")) catch .', ['s first'])
        self.check('IN((1,2); (3,2))', [True])
        self.check('IN((1,2); empty)', [False])

    def outcome(self, program, value=None, inputs=()):
        """Return (outputs, error message or None, stderr, next unread input)."""
        err, outputs, error = io.StringIO(), [], None
        rt = Runtime(inputs=inputs, stderr=err)
        try:
            for output in rt.values(parse(program), Cell(value), Environment()):
                outputs.append(output)
        except JQError as exc:
            error = str(exc)
        return outputs, error, err.getvalue(), next(rt.inputs, 'exhausted')

    def check_in2(self, src, s, expected, value=None, inputs=()):
        """IN(src; s) must match the literal jq 1.7.1 definition exactly."""
        actual = self.outcome('IN(%s; %s)' % (src, s), value, inputs)
        literal = self.outcome('any(%s == %s; .)' % (src, s), value, inputs)
        self.assertEqual(actual, expected)
        self.assertEqual(literal, expected)

    def test_in_short_circuit_and_context(self):
        self.check('IN((.,error("late")))', [True], 7)
        self.check('IN((1,error("outer")); (1,error("inner")))', [True])
        self.check('try IN((1,error("outer")); 2) catch .', ['outer'])
        # Both filters run on the original input, not on each source value.
        self.check('IN(.items[]; .wanted)', [True],
                   {'items': [1, 2], 'wanted': 2})
        # s = 2 is tried first and matches src = 2 before error is reached.
        self.check('try IN((1,2); (2,error("inner"))) catch .', [True])
        err = io.StringIO()
        program = 'IN((1,2); (debug | .+1))'
        values = Runtime(stderr=err).values(parse(program), Cell(1), Environment())
        self.assertEqual(list(values), [True])
        self.assertEqual(err.getvalue(), '["DEBUG:",1]\n')

    def test_in2_matches_any_definition(self):
        self.check_in2('.items[]', '.wanted', ([True], None, '', 'exhausted'),
                       {'items': [1, 2], 'wanted': 2})
        self.check_in2('.items[]', '.wanted', ([False], None, '', 'exhausted'),
                       {'items': [{'wanted': None}], 'wanted': None})
        self.check_in2('(1,2)', '(debug | .+1)',
                       ([True], None, '["DEBUG:",1]\n', 'exhausted'), 1)
        self.check_in2('(1,2)', '(2,error("inner"))',
                       ([True], None, '', 'exhausted'))
        self.check_in2('(1,2)', '(3,error("inner"))',
                       ([], 'inner', '', 'exhausted'))
        self.check_in2('(1,error("outer"))', '2',
                       ([], 'outer', '', 'exhausted'))
        self.check_in2('empty', 'error("s first")',
                       ([], 's first', '', 'exhausted'))
        self.check_in2('(1,2)', 'empty', ([False], None, '', 'exhausted'))
        self.check_in2('[1,true]', '[1,1]', ([False], None, '', 'exhausted'))

    def test_in2_order_repeats_and_stop(self):
        # s is the outer loop; src restarts for each s value and stops at the
        # first true comparison (s = 2, src = 2).
        tag = lambda name: '(["%s",.] | debug | .[1])' % name
        lines = [('s', 3), ('src', 1), ('src', 2), ('s', 2), ('src', 1), ('src', 2)]
        self.check_in2('((1,2) | %s)' % tag('src'), '((3,2,1) | %s)' % tag('s'),
                       ([True], None, ''.join('["DEBUG:",["%s",%d]]\n' % line
                                              for line in lines), 'exhausted'))
        # s is evaluated once: input is read once, and src compares against it.
        self.check_in2('(1,2)', 'input', ([False], None, '', 2), inputs=[9, 2])
        self.check_in2('(1,2)', 'input', ([True], None, '', 9), inputs=[2, 9])
        # src is evaluated again for every s value, reading one input each time.
        self.check_in2('input', '(1,2)', ([True], None, '', 9), inputs=[5, 2, 9])
        self.check_in2('input', '(1,2)', ([True], None, '', 7), inputs=[1, 7])

    def test_join_shapes_and_missing(self):
        self.check('JOIN({a:10}; .)', [[["a", 10], ["missing", None]]],
                   ['a', 'missing'])
        self.check('JOIN({a:10}; .[]; .)', [['a', 10], ['missing', None]],
                   ['a', 'missing'])
        self.check('JOIN({a:10}; .[]; .; {key:.[0], value:.[1]})',
                   [{'key': 'a', 'value': 10}, {'key': 'missing', 'value': None}],
                   ['a', 'missing'])
        self.check('JOIN({}; .)', [[]], [])
        self.check('JOIN({}; empty; error("unused"))', [])
        self.check('JOIN({a:1}; "a"; empty)', [['a']])
        self.check('JOIN({a:1,b:2}; "row"; ("a","b"))', [['row', 1, 2]])
        self.check('JOIN({a:1}; "a"; .; (.[1],empty,.[0]))', [1, 'a'])
        self.check('JOIN({}; "a"; .; empty)', [])
        self.check('JOIN({a:1}; .)', [[["a", 1]]], {'z': 'a'})

    def test_join_value_bindings(self):
        self.check('JOIN(({a:1},{a:2}); .)', [[["a", 1]], [["a", 2]]], ['a'])
        self.check('JOIN((.idx, .other); .rows[]; .)',
                   [['a', 1], ['a', 2]],
                   {'idx': {'a': 1}, 'other': {'a': 2}, 'rows': ['a']})
        self.check('JOIN(empty; error("rows"); error("key"))', [])
        self.check('try JOIN(error("index"); error("rows"); .) catch .', ['index'])
        rt = Runtime(inputs=[{'a': 1}, {'a': 2}])
        self.assertEqual(list(rt.values(parse('JOIN(input; ("a","a"); .)'),
                                        Cell(None), Environment())),
                         [['a', 1], ['a', 1]])
        self.assertEqual(next(rt.inputs), {'a': 2})

    def test_join_ordinary_indexing_and_lazy_errors(self):
        self.check('JOIN([10,20]; (0,-1,3); .)', [[0, 10], [-1, 20], [3, None]])
        self.check('JOIN(null; "a"; .)', [['a', None]])
        self.check('try JOIN({"1":10}; 1; .) catch .',
                   ['Cannot index object with number'])
        self.check('try JOIN([]; "a"; .) catch .',
                   ['Cannot index array with string "a"'])
        for program in ['JOIN({}; "a"; true)', 'JOIN({}; "a"; [])',
                        'JOIN(1; "a"; .)', 'JOIN({}; .)']:
            with self.subTest(program=program), self.assertRaises(JQError):
                list(run(program))
        results = run('JOIN({a:1}; ("a",error("late")); .)')
        self.assertEqual(next(results), ['a', 1])
        with self.assertRaisesRegex(JQError, 'late'):
            next(results)
        self.check('try JOIN({a:1}; .) catch .', ['Cannot iterate over null (null)'])
        self.check('try (["a"] | JOIN({a:1}; (.,error("key")))) catch .', ['key'])


if __name__ == '__main__':
    unittest.main()
