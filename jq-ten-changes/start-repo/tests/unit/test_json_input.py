import unittest

from jqclone.json_input import JSONParseError, Reader, parse_one
from jqclone.values import dumps


class JSONInputTests(unittest.TestCase):
    def test_adjacent_values(self):
        self.assertEqual(list(Reader('{}[] 1\ntrue')), [{}, [], 1, True])

    def test_jq_number_syntax(self):
        self.assertEqual(dumps(parse_one('[+2,01,-.5,1.,1e1000]')), '[2,1,-0.5,1,1E+1000]')

    def test_malformed_array(self):
        with self.assertRaisesRegex(JSONParseError, "Expected another array element at line 1, column 4"):
            parse_one('[1,]')

    def test_unfinished_object(self):
        with self.assertRaisesRegex(JSONParseError, 'Unfinished JSON term at EOF at line 1, column 5'):
            parse_one('{"a":')

    def test_error_line_tracks_newline(self):
        with self.assertRaisesRegex(JSONParseError, 'Invalid literal at line 2, column 0'):
            parse_one('foo\n')

    def test_surrogate_pair(self):
        self.assertEqual(parse_one('"\\ud83d\\ude00"'), '😀')
        with self.assertRaises(JSONParseError): parse_one('"\\ud800"')

    def test_extra_values(self):
        with self.assertRaisesRegex(JSONParseError, 'Unexpected extra JSON values'):
            parse_one('1 2')


if __name__ == '__main__': unittest.main()
