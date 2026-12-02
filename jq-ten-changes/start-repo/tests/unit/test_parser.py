import unittest

from jqclone.parser import parse
from jqclone.values import CompileError


class ParserTests(unittest.TestCase):
    def test_pipe_and_comma_precedence(self):
        ast = parse('.a, .b | .[]')
        self.assertEqual(ast.args[0], '|')
        self.assertEqual(ast.args[1].args[0], ',')

    def test_nested_interpolation(self):
        ast = parse(r'"value=\("nested=\(.x)")"')
        self.assertEqual(ast.kind, 'string')
        self.assertEqual(ast.args[1][1].kind, 'string')

    def test_object_values_require_parentheses(self):
        with self.assertRaises(CompileError):
            parse('{k: sort?}')
        self.assertEqual(parse('{k: (sort?)}').kind, 'object')

    def test_destructuring_and_function(self):
        ast = parse('def f(g; $n): g + $n; . as {a: [$x]} ?// [$x] | f($x; 2)')
        self.assertEqual(ast.kind, 'def')
        self.assertEqual(ast.args[3].kind, 'bind')

    def test_source_location(self):
        self.assertEqual(parse('\n$__loc__').args[0]['line'], 2)


if __name__ == '__main__':
    unittest.main()
