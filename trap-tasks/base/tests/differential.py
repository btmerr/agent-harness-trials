"""Development-only differential checks against an installed jq 1.7.1.

The implementation itself never imports or invokes an external processor.
Run: python3 tests/differential.py --report /tmp/jqclone-differential.json
"""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import random
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jqclone.cli import main
from jqclone.builtins import MATH0, MATH2


INPUTS = [None, False, True, 0, -2.5, '', 'aab\né😀', [], {}, [0, 1, None, False, 2],
          [[1, 2], [3], []], {'a': 1, 'b': [2, 3], 'empty': {}},
          [{'x': 2, 'y': 'b'}, {'x': 1, 'y': 'a'}, {'x': 2, 'y': 'c'}]]
PROGRAMS = [
    '.', 'type', 'length', 'keys', 'keys_unsorted', 'reverse', 'flatten', 'flatten(0)',
    'flatten(1)', 'add', 'sort', 'unique', 'min', 'max', 'any', 'all', 'abs',
    'first', 'last', 'nth(1)', '.[0]', '.[-1]', '.a', '.a?', '.[]?', '.[1:3]',
    '.[-3:-1]', '.[0.5:2.5]', '[paths]', '[paths(scalars)]', '[path(..)]',
    '[path(.a, .b[0])]', 'path(.)', 'path(1)', 'path(null)', 'path(tostring)',
    'path(.a | .b)', 'path(. as $x | $x)', 'getpath(["a"])', 'setpath(["a"]; 2)',
    'delpaths([["a"]])', 'del(.[0,2])', 'pick(.a, .b)', '.a = (1,2)',
    '.[] |= (., .+1)', '.[] |= empty', '.a //= 5', '.a += 3', '.a.b = 2',
    '(.a,.b) = (1,2)', '.[1:2] = [8,9]', 'try (1, error("x"), 2) catch .',
    'to_entries', 'from_entries', 'with_entries(.value |= type)', 'map(type)',
    'map_values(select(. != null))', 'group_by(type)', 'unique_by(type)', 'min_by(type)',
    'max_by(type)', 'sort_by(type, tostring)', 'has(0)', 'has("a")', 'contains(null)',
    'contains([1])', 'inside([1,2])', 'indices(1)', 'indices([1,2])', 'index("a")',
    'rindex("a")', 'split("a")', 'split("")', 'splits("a*")',
    'test("a")', 'match("(?<x>a)(b)?"; "g")', 'capture("(?<x>a)(?<y>b)?")',
    'scan("(a)(b)?")', 'sub("a"; "x")', 'gsub("a*"; "x")',
    'startswith("a")', 'endswith("")', 'ltrimstr("a")', 'rtrimstr("")',
    'ascii_upcase', 'ascii_downcase', 'explode', 'implode', 'join(",")',
    'tostring', 'tojson', 'tojson|fromjson', 'tonumber', 'utf8bytelength',
    '@text', '@json', '@csv', '@tsv', '@sh', '@html', '@uri', '@base64|@base64d',
    '[tostream]', '[tostream] | fromstream(.[])', 'walk(if numbers then .+1 else . end)',
    'reduce .[]? as $x (0; .+1)', '[foreach .[]? as $x (0; .+1; [$x,.])]',
    'floor', 'ceil', 'round', 'modf', 'frexp', 'log', 'sqrt', 'isfinite', 'isnormal',
    'def f($n): .+$n; f(2)', 'def f(g): [g,g]; f(type)',
]
SPECIAL = [
    ('reduce range(3) as $x (0; .+1, .+10)', None),
    ('reduce range(3) as $x (0; empty)', None),
    ('[foreach range(3) as $x (0; .+1, .+10)]', None),
    ('[foreach range(3) as $x (0; empty)]', None),
    ('def f: if .>0 then .-1|f else . end; 2000|f', None),
    ('[limit(3; repeat(.+1))]', 0),
    ('[while(.<5; .+1)]', 0),
    ('until(.>=1000; .+1)', 0),
    ('[label $out | range(10) | if .==3 then break $out else . end]', None),
    ('1 as $x | def f: $x; 2 as $x | f', None),
    ('def f: 1; def g: f; def f: 2; [f,g]', None),
    ('def f(g): def h: g; h; 2 | f(.+1)', None),
    ('def f(g): .+g; 10 | f(1,2)', None),
    ('[.[] as [$a,$b] ?// {a:$a,b:$b} | [$a,$b]]', [[1,2],{'a':3}]),
    ('. as [$x] ?// {a:$y} | [$x,$y]', {'a':2}),
    ('(.[0,1]) |= empty', [0,1,2,3]),
    ('delpaths([[0],[0,1]])', [[1,2],[3]]),
    ('path(.a | 1)', {'a':1}),
    ('path(.a | 2)', {'a':1}),
    ('path(.a | tostring)', {'a':'x'}),
    ('[.[] | path(.a)]', [{'a':1},{'a':2}]),
    ('[range(0;5;2), range(3;0;-1)]', None),
    ('[(1,2) as $x | (3,4) as $y | [$x,$y]]', None),
    ('["\\(1,2)-\\(3,4)"]', None),
    ('{("a","b"): (1,2)}', None),
    ('[any(empty; false), all(empty; false)]', None),
    ('[last(empty), nth(3; range(2)), limit(1.5; range(5))]', None),
    ('[1e3,1e-7,1e1000,3.0,-0.0,0.1+0.2]', None),
    ('[pow(2;10), atan2(1;2), modf, frexp, significand]', -2.5),
    ('[match("a*";"g"), scan("a*")]', 'ab'),
    ('[splits("(a)")]', 'aaba'),
    ('gsub("(?<x>a)"; "[\\(.x)]")', 'aba'),
    ('@base64 "raw=\\(.)"', {'a':1}),
    ('.a //= .b', {'a':None,'b':3}),
    ('(.a,.b) //= .c', {'a':False,'b':None,'c':4}),
    ('(.a,.b) += .c', {'a':1,'b':2,'c':4}),
    ('(.a,.a) |= .+1', {'a':1}),
    ('.a |= empty', {'a':1,'b':2}),
    ('delpaths([["a"],["a","invalid"]])', {'a':1}),
    ('delpaths([[0],[0,"invalid"]])', [1,2]),
    ('delpaths([[1,0],[0]])', [[1],[2,3]]),
    ('setpath([2]; 1)', None),
    ('setpath([-1]; 1)', []),
    ('setpath([1.5]; 7)', [0,1,2]),
    ('path(.a as $x | .b | $x.c)', {'a':{'c':1},'b':{'c':2}}),
    ('path((.a|type)|.b)', {'a':1}),
    ('(. as $x | $x.a) = 2', {'a':1}),
    ('[path(.[] | select(.>1))]', [1,2,3]),
    ('[foreach range(2) as $x ((0,10); .+1)]', None),
    ('reduce range(2) as $x ((0,10); .+1)', None),
    ('[foreach range(3) as $x (7; if $x==1 then empty else .+1 end)]', None),
    ('[if (true,false) then (1,2) elif true then 3 else 4 end]', None),
    ('def f(g): 2|g; def h($x): f($x+1); h(3,4)', None),
    ('[.[] as {($key):$value} | $value]', [{'a':1}]),
    ('try (error("x")) catch (error("y"))', None),
    ('[try (1,error("x"),2) catch .]', None),
    ('[1,2,3] | (.[] |= if .==2 then empty else . end)', None),
    ('@base64d', '%%%'),
    ('[test("^b"), test("^b";"s"), test("a.b";"m")]', 'a\nb'),
    ('[scan("a*";"n")]', 'aba'),
    ('[match("(?<x>é)(?<y>😀)?";"g")]', 'éé😀'),
    ('fromjson', ''), ('fromjson', 'foo'), ('fromjson', '[1,]'),
    ('fromjson', '{"a":1,}'), ('fromjson', '"bad\\x"'),
    ('fromjson', '"\\ud800"'), ('fromjson', '1 2'), ('fromjson', 'NaN'),
    ('tonumber', 'true'), ('tonumber', 'inf'), ('tonumber', '+2'),
    ('[1e-7+0,1e-6+0,1e-5+0,1e15+0,1e16+0,1e20+0,1e21+0,1e23+0]', None),
    ('.a //= (1,2)', {}), ('.a //= error("x")', {'a':1}),
]


def fuzz_cases(count):
    rng = random.Random(171)
    leaves = ['.', '.a', '.b', '.[0]', '.[]?', 'null', 'true', '1', '"x"',
              'length', 'type', 'keys', 'add', 'reverse', 'sort', 'values',
              'numbers', 'strings', 'arrays', 'objects', 'tostring', 'to_entries']
    def expression(depth):
        if depth == 0 or rng.random() < .3:
            return rng.choice(leaves)
        a = expression(depth - 1)
        mode = rng.randrange(12)
        if mode == 0: return f'[{a}]'
        if mode == 1: return f'({a})?'
        if mode == 2: return f'map({a})'
        if mode == 3: return f'if {a} then 1 else 2 end'
        if mode == 4: return f'({a}) as $v | [$v,$v]'
        if mode == 5: return f'try ({a}) catch .'
        if mode == 6: return f'{{k: ({a})}}'
        if mode == 7: return f'path({a})'
        if mode == 8: return f'def h: {a}; h'
        if mode == 9: return f'first({a})'
        b = expression(depth - 1)
        return f'({a}) {rng.choice(["|",",","//","and","or","+","-","*","==","<"])} ({b})'
    for _ in range(count):
        yield expression(4), rng.choice(INPUTS)


def math_cases():
    for name in MATH0:
        for value in [0, -1, .5, 1, 2, 10, 20, 100]:
            yield name, value

    for name in MATH2 + ['fma']:
        for args in [(1,2), (-2,3), (2,-3), (.5,.2), (0,0), (10,20), (4,2), (5,.5)]:
            if name == 'fma': args = (*args, 1)
            yield name + '(' + ';'.join(map(str, args)) + ')', None
    for name in ['gamma', 'lgamma', 'j0', 'j1', 'y0', 'y1']:
        for value in [-4.7, -2.5, -.3, .2, 1.7, 3.6, 11.2, 12.3, 50.3]:
            yield name, value

def argument_cases():
    arguments = [None, False, 0, -1, 1.5, 'x', [], {}, [1]]
    names = ['flatten', 'combinations', 'range', 'nth', 'has', 'indices', 'split',
             'join', 'getpath', 'delpaths', 'bsearch', 'startswith', 'test', 'format']
    for name in names:
        for arg in arguments:
            for value in [None, [1,2], {'a':1}, 'abc']:
                yield f'{name}({json.dumps(arg)})', value


def check(case, jq):
    program, value = case
    source = json.dumps(value, ensure_ascii=False) + '\n'
    reference = subprocess.run([jq, '-c', '--', program], input=source, capture_output=True, text=True, timeout=5)
    out, err = io.StringIO(), io.StringIO()
    try:
        status = main(['-c', '--', program], io.StringIO(source), out, err)
    except Exception as exc:
        status = -1; err.write(f'{type(exc).__name__}: {exc}')
    def first(s): return s.strip().splitlines()[0] if s.strip() else ''
    expected = [reference.returncode, reference.stdout, first(reference.stderr)]
    actual = [status, out.getvalue(), first(err.getvalue())]
    return None if expected == actual else {'program': program, 'input': value, 'expected': expected, 'actual': actual}


def cli():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--jq', default=shutil.which('jq'))
    p.add_argument('--report', default='/tmp/jqclone-differential.json')
    p.add_argument('--jobs', type=int, default=8)
    p.add_argument('--fuzz', type=int, default=500)
    args = p.parse_args()
    if not args.jq: p.error('jq is needed only for this optional development test')
    cases = ([(p, v) for p in PROGRAMS for v in INPUTS] + SPECIAL + list(fuzz_cases(args.fuzz))
             + list(math_cases()) + list(argument_cases()))
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        failures = [r for r in pool.map(lambda c: check(c, args.jq), cases) if r is not None]
    Path(args.report).write_text(json.dumps(failures, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({'cases': len(cases), 'passed': len(cases)-len(failures), 'failures': len(failures), 'report': args.report}))
    return bool(failures)


if __name__ == '__main__': sys.exit(cli())
