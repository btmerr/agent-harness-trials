"""Strict launch-to-exit CLI budgets, and independent semantic expectations."""
import json
import subprocess
import sys
import time
import unittest

from jqclone.runtime import Halt, run
from jqclone.values import JQError


class PerformanceTests(unittest.TestCase):
    def test_timed_cli(self):
        records = [{'k': n % 100, 'v': n} for n in range(100000, 0, -1)]
        sorted_records = sorted(records, key=lambda row: row['k'])
        groups = [[row for row in records if row['k'] == k] for k in range(100)]
        rows = [{'id': str(n), 'v': n} for n in range(50000)]
        cases = [
            ('[range(200000)] | add', 19999900000),
            ('reduce range(1000000) as $i (0; . + $i)', 499999500000),
            ('def f: if . < 100000 then . + 1 | f else . end; 0 | f', 100000),
            ('[range(100000;0;-1)] | sort', list(range(1, 100001))),
            ('[range(100000;0;-1) | {k:(.%100),v:.}] | sort_by(.k)', sorted_records),
            ('[range(100000;0;-1) | {k:(.%100),v:.}] | group_by(.k)', groups),
            ('[range(50000) | {id:(.|tostring),v:.}] as $rows | INDEX($rows[]; .id) as $idx | $rows | JOIN($idx; .id)',
             [[row, row] for row in rows]),
        ]
        for program, value in cases:
            with self.subTest(program=program):
                expected = (json.dumps(value, separators=(',', ':'), ensure_ascii=False) + '\n').encode()
                start = time.perf_counter()
                done = subprocess.run([sys.executable, '-m', 'jqclone', '-nc', program],
                                      capture_output=True, timeout=3)
                elapsed = time.perf_counter() - start
                self.assertLess(elapsed, 3)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stderr, b'')
                self.assertEqual(done.stdout, expected)
                print(f'\n{elapsed:.3f}s: {program}', flush=True)


class OptimizedSemanticsTests(unittest.TestCase):
    def check(self, program, expected, value=None):
        self.assertEqual(list(run(program, value)), expected)

    def test_reduce_sizes_and_arithmetic(self):
        for n in (0, 1, 17, 999):
            self.check(f'reduce range({n}) as $x (3; . + $x * 2)',
                       [3 + sum(x * 2 for x in range(n))])
            self.check(f'reduce range({n}) as $x (3; . - $x)', [3 - sum(range(n))])
        self.check('[range(5; -2; -2)]', [[5,3,1,-1]])
        self.check('[range(0; 10; 0)]', [[]])
        self.check('[range(-2; 1; 0.5)]', [[-2, -1.5, -1, -.5, 0, .5]])
        self.check('reduce range(2;-2;-.5) as $x (0; .+$x)', [2])
        self.check('reduce range(3) as $x (9007199254740992; .+1)', [9007199254740992])
        self.check('reduce range(10) as $x (0; .+0.1)', [0.9999999999999999])
        self.check('reduce empty as $x (7; .+$x)', [7])
        self.check('reduce range(3) as $x (7; if $x==1 then empty else .+1 end)', [1])
        self.check('reduce range(3) as $x (0; (.+$x, .+10))', [30])
        self.check('reduce (1,2) as $x ((0,10); .+$x)', [3, 13])
        self.check('reduce ([1],[2]) as [$x] (0; .+$x)', [3])
        self.check('try reduce (1,0) as $x (3; ./$x) catch .',
                   ['number (3) and number (0) cannot be divided because the divisor is zero'])

    def test_tail_calls_closures_and_streams(self):
        self.check('def f($n): if $n>0 then .+1|f($n-1) else . end; 0|f(2000)', [2000])
        self.check('5 as $x | def f(g; $n): if $n>0 then g|f(g; $n-1) else . end; 0|f(.+$x; 10)', [50])
        self.check('def f: if .<100 then .+1|f else error("done") end; try (0|f) catch .', ['done'])
        self.check('label $out | def f: if .<100 then .+1|f else break $out end; (0|f),99', [])
        self.check('def f: if .<5 then (., (.+1|f)) else . end; [0|f]', [[0,1,2,3,4,5]])
        self.check('def f($n): if $n>0 then f($n-1) else . end; [1|f((2,3))]', [[1,1]])
        stream = run('def f: if .<50 then .+1|f else (.,error("late")) end; 0|f')
        self.assertEqual(next(stream), 50)
        with self.assertRaisesRegex(JQError, 'late'):
            next(stream)
        self.check('try (try error("inner") catch error(.+"!")) catch .', ['inner!'])
        with self.assertRaises(Halt):
            list(run('def f: if .<100 then .+1|f else halt end; (0|f),99'))

    def test_sort_keys_groups_and_aliases(self):
        self.check('sort', [[None, False, True, -1, 2, 'a', [], {}, {'a':1}]],
                   [{'a':1}, {}, [], 'a', 2, -1, True, False, None])
        rows = [{'k': 1, 'v': 'a'}, {'k': 0, 'v': 'b'}, {'k': 1, 'v': 'c'}]
        self.check('sort_by(.k)', [[rows[1], rows[0], rows[2]]], rows)
        self.check('group_by((.k, .v))', [[[rows[1]], [rows[0]], [rows[2]]]], rows)
        self.check('group_by(empty)', [[rows]], rows)
        self.check('. as $a | [sort_by(.k), group_by(.k), $a]',
                   [[[rows[1],rows[0],rows[2]], [[rows[1]],[rows[0],rows[2]]], rows]], rows)
        self.check('sort', [[1, 2, 3]], [3, 1, 2])
        self.check('sort_by((.k, empty))', [[rows[1],rows[0],rows[2]]], rows)
        self.check('def sort: "override"; [3,2]|sort', ['override'])
        self.check('def sort_by(f): f; {k:4}|sort_by(.k)', [4])
        self.check('def group_by(f): [f]; {k:4}|group_by(.k)', [[4]])

    def test_sql_scope_order_and_fallback(self):
        self.check('INDEX((1,2); ("a","b"))', [{'a':2,'b':2}])
        self.check('JOIN({a:1}; ("a","missing"); .)', [['a',1],['missing',None]])
        self.check('JOIN({a:1}; "a"; empty)', [['a']])
        self.check('JOIN({a:1}; "a"; .; .[])', ['a',1])
        self.check('"a" as $key | INDEX((1,2); $key)', [{'a':2}])
        self.check('def INDEX(s;k): [s,k]; INDEX(1;2)', [[1,2]])
        self.check('def JOIN(i;k): [i,k]; JOIN(1;2)', [[1,2]])
        self.check('def range(n): 7; reduce range(10) as $x (0; .+$x)', [7])
        self.check('def tostring: "custom"; [1|tostring]', [['custom']])
        self.check('try INDEX(error("row"); error("key")) catch .', ['row'])
        self.check('try JOIN(error("idx"); error("row"); error("key")) catch .', ['idx'])
        self.check('try (error("left") + error("right")) catch .', ['right'])
        self.check('. as $a | [INDEX(.id), $a]', [[{'x':{'id':'x','v':2}},
                   [{'id':'x','v':1},{'id':'x','v':2}]]], [{'id':'x','v':1},{'id':'x','v':2}])
        with self.assertRaises(JQError):
            list(run('path(INDEX((1,2); .))'))
        self.check('path(. as $x | $x.a)', [['a']], {'a':1})
        with self.assertRaises(JQError):
            list(run('path((.a+1)|.)', {'a':1}))
