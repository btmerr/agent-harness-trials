import unittest

from jqclone.runtime import run


class BuiltinTests(unittest.TestCase):
    def eval(self, p, v=None): return list(run(p, v))

    def test_sort_and_group(self):
        self.assertEqual(self.eval('group_by(.x)', [{'x': 2}, {'x': 1}, {'x': 2}]), [[[{'x': 1}], [{'x': 2}, {'x': 2}]]])
        self.assertEqual(self.eval('unique', [True, 1, False, 0, 1]), [[False, True, 0, 1]])

    def test_regex(self):
        self.assertEqual(self.eval('capture("(?<word>[a-z]+)")', 'a1'), [{'word': 'a'}])
        self.assertEqual(self.eval('gsub("(?<x>[0-9])"; "[\\(.x)]")', 'a1b2'), ['a[1]b[2]'])

    def test_stream_roundtrip(self):
        for value in [None, [], {}, [1, [2], {}], {'a': [1, {'b': []}]}]:
            self.assertEqual(self.eval('[tostream] | fromstream(.[])', value), [value])

    def test_paths(self):
        self.assertEqual(self.eval('[paths]', {'a': [1, 2]}), [[['a'], ['a', 0], ['a', 1]]])
        self.assertEqual(self.eval('delpaths([[1],[3]])', [0, 1, 2, 3, 4]), [[0, 2, 4]])

    def test_encoders(self):
        self.assertEqual(self.eval('@uri', 'é /'), ['%C3%A9%20%2F'])
        self.assertEqual(self.eval('@csv', ['a"b', None, 2]), ['"a""b",,2'])
        self.assertEqual(self.eval('@base64 | @base64d', 'é😀'), ['é😀'])
        self.assertEqual(self.eval('@base32d', 'NBSWY3DP'), ['hello'])
        self.assertEqual(self.eval('trim', ' \ttext\n'), ['text'])

    def test_overlapping_deletions(self):
        self.assertEqual(self.eval('delpaths([["a"],["a","invalid"]])', {'a':1}), [{}])

    def test_argument_type_rules(self):
        self.assertEqual(self.eval('nth("a")', {'a':2}), [2])
        self.assertEqual(self.eval('combinations(0)'), [[]])
        self.assertEqual(self.eval('flatten("x")', [1,2]), [[1,2]])
        self.assertEqual(self.eval('bsearch(null)'), [-1])


if __name__ == '__main__': unittest.main()
