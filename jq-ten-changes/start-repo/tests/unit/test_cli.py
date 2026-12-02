import io
import unittest

from jqclone.cli import main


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


if __name__ == '__main__': unittest.main()
