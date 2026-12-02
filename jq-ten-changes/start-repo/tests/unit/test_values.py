import unittest

from jqclone.values import JQError, binary, compare, dumps, index, loads, truth


class ValueTests(unittest.TestCase):
    def test_literals_survive_roundtrip(self):
        self.assertEqual(dumps(loads('[1000.0,-0.0,1e1000]')), '[1000.0,-0.0,1E+1000]')

    def test_computed_number_notation(self):
        self.assertEqual(dumps([1e-5,1e20,2.0**100]), '[1e-05,1e+20,1267650600228229400000000000000]')

    def test_truth_and_type_order(self):
        self.assertTrue(all(truth(x) for x in [0, '', [], {}]))
        self.assertFalse(truth(False))
        self.assertLess(compare(None, False), 0)
        self.assertLess(compare(True, 0), 0)
        self.assertNotEqual(compare(True, 1), 0)
        self.assertGreater(compare(loads('9007199254740993'), loads('9007199254740992')), 0)
        self.assertGreater(compare(loads('1e1000'), loads('1e999')), 0)

    def test_arithmetic(self):
        self.assertEqual(binary('%', -7, 3), -1)
        self.assertEqual(binary('+', None, [1]), [1])
        self.assertEqual(binary('*', {'a': {'x': 1}}, {'a': {'y': 2}}), {'a': {'x': 1, 'y': 2}})
        with self.assertRaises(JQError):
            binary('+', True, 1)

    def test_pretty_unicode(self):
        self.assertEqual(dumps({'a': [1, 'é']}, compact=False, indent='\t'), '{\n\t"a": [\n\t\t1,\n\t\t"é"\n\t]\n}')
        self.assertEqual(dumps('😀', ascii_only=True), '"\\ud83d\\ude00"')

    def test_access(self):
        self.assertEqual(index([1, 2, 3], -1), 3)
        self.assertIsNone(index(None, 'missing'))
        self.assertEqual(index([0, 1, 2], {'start': 0.5, 'end': 1.5}), [0, 1])


if __name__ == '__main__':
    unittest.main()
