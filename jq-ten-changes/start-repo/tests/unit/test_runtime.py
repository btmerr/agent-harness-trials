import unittest

from jqclone.runtime import run
from jqclone.values import CompileError, JQError


class RuntimeTests(unittest.TestCase):
    def evaluate(self, program, value=None):
        return list(run(program, value))

    def test_cartesian_stream_order(self):
        self.assertEqual(self.evaluate('[(1,2)+(10,20)]'), [[11, 12, 21, 22]])

    def test_lazy_control(self):
        self.assertEqual(self.evaluate('[limit(3; repeat(1,2))]'), [[1, 2, 1]])
        self.assertEqual(self.evaluate('[limit(4; recurse(.+1))]', 0), [[0, 1, 2, 3]])

    def test_function_closure(self):
        self.assertEqual(self.evaluate('def twice(f): f | f; 3 as $x | 1 | twice(.+$x)'), [7])
        self.assertEqual(self.evaluate('def fact: if . < 2 then 1 else . * ((.-1)|fact) end; 5|fact'), [120])

    def test_deep_tail_recursion(self):
        self.assertEqual(self.evaluate('def f: if .>0 then .-1|f else . end; 3000|f'), [0])
        self.assertEqual(self.evaluate('until(.>=3000; .+1)', 0), [3000])

    def test_interpolation_product_order(self):
        self.assertEqual(self.evaluate(r'["\(1,2)-\(3,4)"]'), [['1-3', '2-3', '1-4', '2-4']])
        self.assertEqual(self.evaluate('"x\\(\n$__loc__.line)"'), ['x2'])

    def test_reduce_and_foreach(self):
        self.assertEqual(self.evaluate('reduce range(5) as $x (0; .+$x)'), [10])
        self.assertEqual(self.evaluate('[foreach range(3) as $x (0; .+$x; [$x,.])]'), [[[0, 0], [1, 1], [2, 3]]])
        self.assertEqual(self.evaluate('reduce range(3) as $x (7; if $x==1 then empty else .+1 end)'), [1])

    def test_alternative_destructuring(self):
        self.assertEqual(self.evaluate('. as {a:$x} ?// [$x] | $x', [7]), [7])

    def test_optional_access_is_local(self):
        with self.assertRaises(JQError): self.evaluate('.a.b?', [])
        self.assertEqual(self.evaluate('try .a.b catch .', []), ['Cannot index array with string "a"'])

    def test_assignment(self):
        self.assertEqual(self.evaluate('(.[]|select(.>1)) |= .*10', [1, 2, 3]), [[1, 20, 30]])
        self.assertEqual(self.evaluate('.a.b = 3', {}), [{'a': {'b': 3}}])
        self.assertEqual(self.evaluate('.[] |= (select(. != 2))', [1, 2, 3]), [[1, 3]])
        self.assertEqual(self.evaluate('.a //= .b', {'a':None,'b':3}), [{'a':3,'b':3}])

    def test_path_provenance(self):
        with self.assertRaisesRegex(JQError, 'Invalid path expression near attempt'):
            self.evaluate('path(.a as $x | .b | $x.c)', {'a':{'c':1},'b':{'c':2}})
        self.assertEqual(self.evaluate('path(. as $x | $x.a)', {'a':1}), [['a']])

    def test_validation(self):
        with self.assertRaises(CompileError): self.evaluate('if false then $unknown else . end')
        self.assertEqual(self.evaluate('def unused: unknown; .'), [None])
        with self.assertRaises(CompileError): self.evaluate('{(1): 2}')
        with self.assertRaises(CompileError): self.evaluate('. as {($missing):$v} | $v')


if __name__ == '__main__': unittest.main()
