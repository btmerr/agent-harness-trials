import io
import json
import pathlib
import tempfile
import unittest

from jqclone.cli import main
from jqclone.json_input import JSONParseError, StreamReader
from jqclone.values import dumps


class BoundedSource(io.StringIO):
    def __init__(self, text, chunk=3):
        super().__init__(text)
        self.chunk = chunk
        self.reads = 0
        self.saw_eof = False

    def read(self, size=-1):
        if not 0 < size <= 4096:
            raise AssertionError(f'unbounded read: {size}')
        self.reads += 1
        result = super().read(min(size, self.chunk))
        self.saw_eof |= not result
        return result


class StreamTests(unittest.TestCase):
    def events(self, text, chunk=3):
        return list(StreamReader(BoundedSource(text, chunk)))

    def call(self, args, text='', source=None):
        out, err = io.StringIO(), io.StringIO()
        code = main(args, source if source is not None else io.StringIO(text), out, err)
        return code, out.getvalue(), err.getvalue()

    def test_supplied_example(self):
        expected = [[['a', 0], 1], [['a', 1], 2], [['a', 1]], [['a']]]
        self.assertEqual(self.events('{"a":[1,2]}'), expected)
        self.assertEqual(self.call(['-c', '--stream', '.'], '{"a":[1,2]}\n'),
                         (0, ''.join(dumps(e, compact=True) + '\n' for e in expected), ''))

    def test_fixed_events(self):
        self.assertEqual(self.events('[0,{"x":[true,null],"y":{}},[]]'), [
            [[0], 0], [[1, 'x', 0], True], [[1, 'x', 1], None],
            [[1, 'x', 1]], [[1, 'y'], {}], [[1, 'y']], [[2], []], [[2]]])
        self.assertEqual(self.events('0 "s" true null [] {} [1] {"a":2}'), [
            [[], 0], [[], 's'], [[], True], [[], None], [[], []], [[], {}],
            [[0], 1], [[0]], [['a'], 2], [['a']]])

    def test_repeated_and_escaped_keys(self):
        self.assertEqual(self.events('{"a":1,"a":2,"\\u0061\\n\\\"":3}'), [
            [['a'], 1], [['a'], 2], [['a\n"'], 3], [['a\n"']]])

    def test_chunk_boundaries_and_lexical_rules(self):
        source = '{"é\\ud83d\\ude00":[+2,01,-.5,1.,1e1000,"a\\n\\\\\\\"", "\\udfff"]}'
        expected = '[[["é😀",0],2],[["é😀",1],1],[["é😀",2],-0.5],[["é😀",3],1],[["é😀",4],1E+1000],[["é😀",5],"a\\n\\\\\\\""],[["é😀",6],"�"],[["é😀",6]],[["é😀"]]]'
        for chunk in range(1, len(source) + 1):
            with self.subTest(chunk=chunk):
                self.assertEqual(dumps(self.events(source, chunk), compact=True), expected)

    def test_bounded_reads_and_early_delivery(self):
        source = BoundedSource('[1,' + '2,' * 10000 + '3]', 4096)
        reader = StreamReader(source)
        events = iter(reader)
        self.assertEqual(next(events), [[0], 1])
        self.assertEqual(source.reads, 1)
        self.assertFalse(source.saw_eof)
        self.assertLessEqual(len(reader.source), 4096)
        count = 1
        for event in events:
            count += 1
            # A token may straddle a read, retaining its prefix plus one chunk.
            self.assertLessEqual(len(reader.source), reader.chunk_size + 1)
        self.assertEqual(count, 10003)

    def test_long_tokens_and_whitespace(self):
        text = 'x' * 10000
        self.assertEqual(self.events(' ' * 10000 + json.dumps(text)), [[[], text]])

    def test_delivery_before_source_allows_more_reads(self):
        class GatedSource:
            def read(self, size):
                self.assert_size = size
                if not hasattr(self, 'started'):
                    self.started = True
                    return '[1,'
                raise AssertionError('leaf delivery tried to read the suffix')
        self.assertEqual(next(iter(StreamReader(GatedSource()))), [[0], 1])

    def test_malformed_suffixes(self):
        cases = [
            ('[1,]', 'Expected another array element at line 1, column 4'),
            ('[1', 'Unfinished JSON term at EOF at line 1, column 2'),
            ('[1,"é",oops]', 'Invalid numeric literal at line 1, column 13'),
            ('[1,\n falsex]', 'Invalid literal at line 2, column 8'),
            ('[1,"bad\\q"]', 'Invalid escape at line 1, column 10'),
            ('[1,"é",\n"\\ud800"]', 'Invalid \\uXXXX\\uXXXX surrogate pair escape at line 2, column 8'),
        ]
        for text, diagnostic in cases:
            for chunk in (1, 2, 4096):
                with self.subTest(text=text, chunk=chunk):
                    events = iter(StreamReader(BoundedSource(text, chunk)))
                    self.assertEqual(next(events), [[0], 1])
                    with self.assertRaises(JSONParseError) as error:
                        list(events)
                    self.assertEqual(str(error.exception), diagnostic)
                    code, out, err = self.call(['-c', '--stream', '.'], source=BoundedSource(text, chunk))
                    self.assertEqual(code, 4)
                    self.assertTrue(out.startswith('[[0],1]\n'))
                    self.assertEqual(err.splitlines()[0], 'jq: parse error: ' + diagnostic)

    def test_malformed_suffix_after_complete_document(self):
        self.assertEqual(self.call(['-c', '--stream', '.'], '[1] garbage'), (
            4, '[[0],1]\n[[0]]\n',
            'jq: parse error: Invalid numeric literal at EOF at line 1, column 11\n'))

    def test_filtering_and_shared_inputs(self):
        self.assertEqual(self.call(['-c', '--stream', 'select(length == 2) | .[1]'], '[1,2]'),
                         (0, '1\n2\n', ''))
        self.assertEqual(self.call(['-c', '--stream', '[., input, inputs]'], '[1,2]'),
                         (0, '[[[0],1],[[1],2],[[1]]]\n', ''))
        self.assertEqual(self.call(['-cn', '--stream', '[input, inputs]'], '[1,2]'),
                         (0, '[[[0],1],[[1],2],[[1]]]\n', ''))

    def test_null_does_not_read(self):
        class Unreadable:
            def read(self, *args):
                raise AssertionError('-n must not consume input')
        self.assertEqual(self.call(['-cn', '--stream', '.'], source=Unreadable()), (0, 'null\n', ''))
        self.assertEqual(self.call(['-cns', '--stream', '.'], source=Unreadable()), (0, 'null\n', ''))

    def test_fromstream_round_trips(self):
        documents = [None, 7, 'é', [], {}, [1, [], {'a': [True, None]}], {'a': {}, 'b': [2, 3]}]
        text = '\n'.join(json.dumps(v) for v in documents)
        expected = ''.join(dumps(v, compact=True) + '\n' for v in documents)
        self.assertEqual(self.call(['-cn', '--stream', 'fromstream(inputs)'], text), (0, expected, ''))
        self.assertEqual(self.call(['-cs', '--stream', 'fromstream(.[])'], text), (0, expected, ''))

    def test_slurp_and_raw_precedence(self):
        self.assertEqual(self.call(['-cs', '--stream', '.'], '[1]'),
                         (0, '[[[0],1],[[0]]]\n', ''))
        self.assertEqual(self.call(['-cR', '--stream', '.'], 'bad json\nx\n'),
                         (0, '"bad json"\n"x"\n', ''))
        self.assertEqual(self.call(['-cRs', '--stream', '.'], 'bad json\nx\n'),
                         (0, '"bad json\\nx\\n"\n', ''))

    def test_files_and_stdin_operand(self):
        with tempfile.TemporaryDirectory() as directory:
            first = pathlib.Path(directory) / 'first.json'
            second = pathlib.Path(directory) / 'second.json'
            first.write_text('{"a":[1]}', encoding='utf-8')
            second.write_text('[]', encoding='utf-8')
            self.assertEqual(self.call(['-c', '--stream', '.', str(first), '-', str(second)], '2'),
                             (0, '[["a",0],1]\n[["a",0]]\n[["a"]]\n[[],2]\n[[],[]]\n', ''))
            self.assertEqual(self.call(['-cn', '--stream', 'fromstream(inputs)', str(first)]),
                             (0, '{"a":[1]}\n', ''))


if __name__ == '__main__':
    unittest.main()
