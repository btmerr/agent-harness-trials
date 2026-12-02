"""Builtin filters. Arguments remain filters until each builtin evaluates them."""
from __future__ import annotations

import functools
import itertools
import math
import os
import sys

from . import dates
from .formats import format_value, match_object, regex_matches, text
from .parser import node, parse
from .math_special import bessel, gamma, lgamma, fma
from .paths import getpath, setpath, delpaths
from .runtime import Cell, Environment, Filter, Halt
from .values import JQError, binary, compare, describe, dumps, equal, index, isnum, iterate, kind, loads, truth, ordered


ZERO = '''empty type length utf8bytelength keys keys_unsorted to_entries from_entries
    tojson fromjson tostring tonumber not numbers strings arrays objects booleans nulls
    values iterables scalars normals finites isfinite isinfinite isnan isnormal infinite nan
    add sort unique min max reverse flatten any all first last recurse paths tostream
    ascii_downcase ascii_upcase explode implode env input inputs input_filename input_line_number
    error halt halt_error debug stderr abs combinations transpose builtins trim modulemeta
    todate fromdate todateiso8601 fromdateiso8601 now gmtime mktime'''.split()
ONE = '''map map_values select has in contains inside index rindex indices split splits
    startswith endswith ltrimstr rtrimstr join test match capture scan error halt_error debug
    sort_by group_by unique_by min_by max_by flatten any all first last nth isempty
    range recurse walk repeat paths path getpath delpaths pick del fromstream truncate_stream
    combinations with_entries bsearch format strftime strptime'''.split()
TWO = '''limit nth range recurse any all while until setpath split splits test match capture
    scan sub gsub'''.split()
THREE = 'range sub gsub'.split()
MATH0 = '''acos acosh asin asinh atan atanh cbrt ceil cos cosh erf erfc exp exp10 exp2 expm1
    fabs floor gamma lgamma log log10 log1p log2 logb nearbyint rint round sin sinh sqrt tan
    tanh tgamma trunc significand frexp modf pow10 lgamma_r j0 j1 y0 y1'''.split()
MATH2 = '''atan2 copysign drem fdim fmax fmin fmod hypot ldexp nextafter nexttoward pow
    remainder scalb scalbln jn yn'''.split()
SIGNATURES = {(n, 0) for n in ZERO + MATH0} | {(n, 1) for n in ONE} | {(n, 2) for n in TWO + MATH2} | {(n, 3) for n in THREE + ['fma']}

# jq-1.7.1/src/builtin.jq SQL definitions. Keep these as jq filters so
# assignment paths, lazy any(), and filter/value parameters share the normal
# evaluator's semantics rather than approximating them with Python containers.
SQL = {
    ('INDEX', 2): (('stream', 'idx_expr'),
        'reduce stream as $row ({}; .[$row | idx_expr | tostring] = $row)'),
    ('INDEX', 1): (('idx_expr',), 'INDEX(.[]; idx_expr)'),
    ('IN', 1): (('s',), '. as $in | any(s; . == $in)'),
    ('IN', 2): (('src', 's'), 'any(src == s; .)'),
    ('JOIN', 2): (('$idx', 'idx_expr'), '[.[] | [., $idx[idx_expr]]]'),
    ('JOIN', 3): (('$idx', 'stream', 'idx_expr'), 'stream | [., $idx[idx_expr]]'),
    ('JOIN', 4): (('$idx', 'stream', 'idx_expr', 'join_expr'),
        'stream | [., $idx[idx_expr]] | join_expr'),
}
SQL = {signature: (params, parse(body)) for signature, (params, body) in SQL.items()}
SIGNATURES.update(SQL)


def children(cell):
    for key, val in iterate(cell.value):
        yield Cell(val, cell.path + (key,) if cell.path is not None else None)


def contains(a, b):
    if kind(a) != kind(b):
        return False
    if isinstance(a, str):
        return b in a
    if isinstance(a, list):
        return all(any(contains(x, y) for x in a) for y in b)
    if isinstance(a, dict):
        return all(k in a and contains(a[k], v) for k, v in b.items())
    return equal(a, b)


def has(value, key):
    if value is None:
        return False
    if isinstance(value, dict) and isinstance(key, str):
        return key in value
    if isinstance(value, list) and isnum(key):
        return math.isfinite(key) and 0 <= key < len(value)
    raise JQError(f'Cannot check whether {kind(value)} has a {kind(key)} key')


def indices(value, needle):
    if value is None:
        return index(value, needle)
    if isinstance(value, str) and isinstance(needle, str):
        if not needle:
            return []
        return [i for i in range(len(value)) if value.startswith(needle, i)]
    if isinstance(value, list):
        return index(value, needle if isinstance(needle, list) else [needle])
    return index(value, needle)


def stream(value, path=None):
    path = [] if path is None else path
    if isinstance(value, (list, dict)) and value:
        last = None
        for key, val in iterate(value):
            last = path + [key]
            yield from stream(val, last)
        yield [last]
    else:
        yield [path, value]


def math_value(name, args):
    for val in args:
        if not isnum(val):
            raise JQError(f'{describe(val)} number required')
    nums = [float(x) for x in args]
    x = nums[0]
    aliases = {'fabs': 'fabs', 'gamma': 'gamma', 'tgamma': 'gamma', 'drem': 'remainder',
               'nexttoward': 'nextafter', 'rint': 'round', 'nearbyint': 'round'}
    fn = aliases.get(name, name)
    try:
        if name == 'pow10':
            raise JQError('Error: pow10/0 not found at build time')
        if fn == 'round':
            return float(round(x)) if math.isfinite(x) else x
        if name == 'exp10' or name == 'pow10':
            return 10.0 ** x
        if name == 'exp2':
            return 2.0 ** x
        if name == 'logb':
            return float(math.frexp(x)[1] - 1) if x else -math.inf
        if name == 'significand':
            return math.frexp(x)[0] * 2
        if name == 'frexp':
            return list(math.frexp(x))
        if name == 'modf':
            frac, whole = math.modf(x)
            return [frac, whole]
        if name in ('lgamma', 'lgamma_r'):
            result = lgamma(x)
            return list(result) if name == 'lgamma_r' else result[0]
        if name in ('gamma', 'tgamma'):
            return gamma(x)
        if name in ('scalb', 'scalbln', 'ldexp'):
            return math.ldexp(x, int(nums[1]))
        if name == 'fdim':
            return max(0.0, x - nums[1])
        if name == 'fmax':
            return max(nums)
        if name == 'fmin':
            return min(nums)
        if name == 'fma':
            return fma(*nums)
        if name in ('j0', 'j1', 'jn', 'y0', 'y1', 'yn'):
            return bessel(name, nums)
        if name in ('floor', 'ceil', 'trunc') and not math.isfinite(x):
            return x
        return getattr(math, fn)(*nums)
    except ValueError:
        if name == 'atanh' and abs(x) == 1:
            return math.copysign(math.inf, x)
        if name in ('lgamma', 'gamma', 'tgamma') and x == 0:
            return math.inf
        if name == 'lgamma' and x < 0 and x == math.floor(x):
            return math.inf
        if name in ('log', 'log10', 'log2') and x == 0:
            return -math.inf
        if name == 'log1p' and x == -1:
            return -math.inf
        return math.nan
    except OverflowError:
        return -math.inf if name == 'sinh' and x < 0 else math.inf


def call(rt, name, args, c, env):
    v = c.value
    vals = lambda n, cell=c: rt.values(n, cell, env)
    ev = lambda n, cell=c: rt.eval(n, cell, env)
    arity = len(args)
    if name == 'INDEX' and not rt.path_depth:
        result = {}
        source = ev(args[0]) if arity == 2 else children(c)
        key_filter = args[-1]
        for row in source:
            for key in vals(key_filter, row):
                result[key if isinstance(key, str) else text(key)] = row.value
        yield Cell(result)
        return
    if name == 'JOIN' and not rt.path_depth:
        for idx in vals(args[0]):
            def rows():
                source = children(c) if arity == 2 else ev(args[1])
                for row in source:
                    # The jq array constructor collects all key outputs, including
                    # zero outputs, before invoking the optional join filter.
                    joined = [row.value]
                    for key in vals(args[-2] if arity == 4 else args[-1], row):
                        joined.append(index(idx, key))
                    if arity == 4:
                        yield from ev(args[3], Cell(joined))
                    else:
                        yield Cell(joined)
            if arity == 2:
                yield Cell([row.value for row in rows()])
            else:
                yield from rows()
        return
    if (name, arity) in SQL:
        params, body = SQL[name, arity]

        def bind_sql(i, bound):
            if i == arity:
                yield from rt.eval(body, c, bound)
                return
            param = params[i]
            if param.startswith('$'):
                for value in ev(args[i]):
                    yield from bind_sql(i + 1, bound.bind({param: value}))
            else:
                closure = Filter(args[i], env)
                yield from bind_sql(i + 1, bound.bind(functions={(param, 0): closure}))

        yield from bind_sql(0, Environment())
        return
    if name == 'empty':
        return
    if name == 'select':
        for value in vals(args[0]):
            if truth(value):
                yield c
        return
    if name in ('numbers', 'strings', 'arrays', 'objects', 'booleans', 'nulls', 'values', 'iterables', 'scalars', 'normals', 'finites'):
        accepts = {'numbers': isnum(v), 'strings': isinstance(v, str), 'arrays': isinstance(v, list),
                   'objects': isinstance(v, dict), 'booleans': isinstance(v, bool), 'nulls': v is None,
                   'values': v is not None, 'iterables': isinstance(v, (dict, list)),
                   'scalars': not isinstance(v, (dict, list)),
                   'normals': isnum(v) and math.isfinite(v) and abs(v) >= sys.float_info.min,
                   'finites': isnum(v) and math.isfinite(v)}
        if accepts[name]:
            yield c
        return
    if name == 'map':
        yield Cell([out.value for child in children(c) for out in ev(args[0], child)])
        return
    if name == 'map_values':
        out = {} if isinstance(v, dict) else []
        for key, val in iterate(v):
            result = next(vals(args[0], Cell(val)), ...)
            if result is not ...:
                if isinstance(out, list):
                    out.append(result)
                else:
                    out[key] = result
        yield Cell(out); return
    if name == 'with_entries':
        if not isinstance(v, (list, dict)):
            raise JQError(f'{describe(v)} has no keys')
        entries = [{'key': k, 'value': x} for k, x in iterate(v)]
        mapped = [x for entry in entries for x in vals(args[0], Cell(entry))]
        yield from call(rt, 'from_entries', (), Cell(mapped), env); return
    if name in ('any', 'all'):
        source = ev(args[0]) if arity == 2 else children(c)
        pred = args[-1] if arity else node('identity')
        generator = (truth(x) for child in source for x in vals(pred, child))
        yield Cell(any(generator) if name == 'any' else all(generator)); return
    if name == 'isempty':
        yield Cell(next(ev(args[0]), ...) is ...); return
    if name in ('first', 'last', 'nth', 'limit'):
        if name == 'first':
            if not args:
                yield Cell(index(v, 0), c.path + (0,) if c.path is not None else None)
            else:
                out = next(ev(args[0]), ...)
                if out is not ...:
                    yield out
        elif name == 'last':
            if not args:
                yield Cell(index(v, -1), c.path + (-1,) if c.path is not None else None)
            else:
                out = Cell(None)
                for out in ev(args[0]):
                    pass
                if out is not ...:
                    yield out
        else:
            for count in vals(args[0]):
                if name == 'nth' and arity == 1:
                    yield Cell(index(v, count), c.path + (count,) if c.path is not None else None)
                    continue
                if name == 'nth' and compare(count, 0) < 0:
                    raise JQError('nth doesn\'t support negative indices')
                if name == 'nth' and not isnum(count):
                    binary('+', count, 1)
                if name == 'limit' and count == 0:
                    continue
                for i, out in enumerate(ev(args[1])):
                    if not isnum(count):
                        binary('-', count, 1)
                    if name == 'limit' or i >= count:
                        yield out
                    if count >= 0 and (i + 1 >= count if name == 'limit' else i >= count):
                        break
        return
    if name in ('recurse', 'while', 'until', 'repeat'):
        if name == 'repeat':
            while True:
                yield from ev(args[0])
        stack = [iter([c])]
        while stack:
            current = next(stack[-1], ...)
            if current is ...:
                stack.pop(); continue
            if name == 'recurse':
                yield current
                if not args:
                    nxt = children(current) if isinstance(current.value, (dict, list)) else iter(())
                else:
                    nxt = ev(args[0], current)
                    if arity == 2:
                        nxt = (out for out in nxt for cond in vals(args[1], out) if truth(cond))
                stack.append(iter(nxt))
            else:
                def advance(current=current):
                    for condition in vals(args[0], current):
                        if truth(condition) == (name == 'while'):
                            if name == 'while':
                                yield ('emit', current)
                            yield ('next', ev(args[1], current))
                        elif name == 'until':
                            yield ('emit', current)
                actions = [advance()]
                while actions:
                    action = next(actions[-1], None)
                    if action is None:
                        actions.pop(); continue
                    mode, out = action
                    if mode == 'emit':
                        yield out
                    elif mode == 'next':
                        def visit(source=out):
                            for child in source:
                                yield ('visit', child)
                        actions.append(visit())
                    else:
                        actions.append(advance(out))
        return
    if name == 'walk':
        def walk(cell):
            value = cell.value
            if isinstance(value, list):
                value = [x.value for child in children(cell) for x in walk(child)]
            elif isinstance(value, dict):
                result = {}
                for k, x in value.items():
                    out = next(walk(Cell(x)), ...)
                    if out is not ...:
                        result[k] = out.value
                value = result
            yield from ev(args[0], Cell(value))
        yield from walk(c); return
    if name == 'range':
        def product_args(i, found):
            if i < 0:
                yield found; return
            for value in vals(args[i]):
                yield from product_args(i - 1, [value] + found)
        for values in product_args(arity - 1, []):
            start, end, step = (0, values[0], 1) if arity == 1 else (*values, 1) if arity == 2 else values
            if not all(isnum(x) for x in (start, end, step)):
                raise JQError('Range bounds must be numeric')
            if step == 0:
                continue
            cur = start
            while cur < end if step > 0 else cur > end:
                yield Cell(cur)
                cur = float(cur) + float(step)
        return
    if name in ('path', 'del', 'pick'):
        if name == 'path':
            for p in rt.paths(args[0], c, env):
                yield Cell(p)
        elif name == 'del':
            yield Cell(delpaths(v, list(rt.paths(args[0], c, env))))
        else:
            out = None
            for p in rt.paths(args[0], c, env):
                out = setpath(out, p, getpath(v, p))
            yield Cell(out)
        return
    if name == 'paths':
        def traverse(cell, p):
            if isinstance(cell.value, (dict, list)):
                for key, value in iterate(cell.value):
                    child = Cell(value)
                    if not args:
                        yield Cell(p + [key])
                    else:
                        for cond in vals(args[0], child):
                            if truth(cond):
                                yield Cell(p + [key])
                    yield from traverse(child, p + [key])
        yield from traverse(c, []); return
    if name in ('sort_by', 'group_by', 'unique_by', 'min_by', 'max_by'):
        pairs = [(list(vals(args[0], child)), child.value) for child in children(c)]
        if not isinstance(v, list):
            verb = 'iterated over' if name in ('min_by', 'max_by') else 'sorted, as they are not both arrays'
            raise JQError(f'{describe(v)} and {describe([p[0] for p in pairs])} cannot be {verb}')
        pairs = ordered(pairs, key=lambda pair: pair[0])
        if name == 'sort_by':
            yield Cell([val for _, val in pairs])
            return
        groups = []
        for key, val in pairs:
            if groups and compare(groups[-1][0], key) == 0:
                groups[-1][1].append(val)
            else:
                groups.append((key, [val]))
        result = [val for _, val in pairs] if name == 'sort_by' else [g[1] for g in groups] if name == 'group_by' else [g[1][0] for g in groups] if name == 'unique_by' else (pairs[0 if name == 'min_by' else -1][1] if pairs else None)
        yield Cell(result); return
    if name == 'combinations':
        for count in vals(args[0]) if args else [None]:
            if args:
                if not isnum(count):
                    raise JQError('Range bounds must be numeric')
                count = max(0, math.ceil(count))
                pools = [list(x for _, x in iterate(v))] * count if count else []
            else:
                pools = [list(x for _, x in iterate(p)) for _, p in iterate(v)]
            for combo in itertools.product(*pools):
                yield Cell(list(combo))
        return
    if name == 'fromstream':
        result = None
        for item in vals(args[0]):
            if len(item) == 2:
                result = setpath(result, item[0], item[1])
                if not item[0]:
                    yield Cell(result); result = None
            elif len(item) == 1 and len(item[0]) == 1:
                yield Cell(result); result = None
        return
    if name == 'truncate_stream':
        if not isnum(v):
            raise JQError('truncate_stream requires a number')
        for item in vals(args[0]):
            if len(item[0]) > v:
                yield Cell([item[0][int(v):], *item[1:]])
        return
    if name in ('sub', 'gsub'):
        for flags in vals(args[2]) if arity == 3 else ['']:
            for pattern in vals(args[0]):
                matches = list(regex_matches(v, pattern, flags))
                if name == 'sub' and 'g' not in flags:
                    matches = matches[:1]
                def replace(i, previous, prefix):
                    if i == len(matches):
                        yield Cell(prefix + v[previous:]); return
                    m = matches[i]
                    for replacement in vals(args[1], Cell(m.groupdict())):
                        if not isinstance(replacement, str):
                            raise JQError('Replacement must be a string')
                        yield from replace(i + 1, m.end(), prefix + v[previous:m.start()] + replacement)
                yield from replace(0, 0, '')
        return
    if name in ('input', 'inputs'):
        if name == 'input':
            value = next(rt.inputs, ...)
            if value is ...:
                raise JQError('break')
            yield Cell(value)
        else:
            for value in rt.inputs:
                yield Cell(value)
        return
    if name == 'halt':
        raise Halt()
    if name in ('error', 'halt_error', 'debug'):
        for value in vals(args[0]) if args else [v if name != 'halt_error' else 5]:
            if name == 'error':
                raise JQError(value)
            if name == 'halt_error':
                raise Halt(int(value), v)
            rt.stderr.write(dumps(['DEBUG:', value]) + '\n')
        if name == 'debug':
            yield c
        return
    if name == 'stderr':
        rt.stderr.write(v if isinstance(v, str) else dumps(v))
        yield c; return
    # Value arguments use jq's right-to-left Cartesian product evaluation order.
    def products(i, found):
        if i < 0:
            yield found; return
        for value in vals(args[i]):
            yield from products(i - 1, [value] + found)
    for av in products(arity - 1, []):
        if name in MATH0 + MATH2 + ['fma']:
            result = math.copysign(math.floor(abs(v) + 0.5), v) if name == 'round' and isnum(v) and math.isfinite(v) else math_value(name, av if arity else [v])
        elif name == 'type': result = kind(v)
        elif name == 'not': result = not truth(v)
        elif name == 'length':
            if v is None: result = 0
            elif isnum(v): result = abs(v)
            elif isinstance(v, (str, list, dict)): result = len(v)
            else: raise JQError(f'{describe(v)} has no length')
        elif name == 'utf8bytelength':
            if not isinstance(v, str): raise JQError(f'{describe(v)} only strings have UTF-8 byte length')
            result = len(v.encode('utf-8'))
        elif name in ('keys', 'keys_unsorted'):
            if isinstance(v, dict): result = sorted(v) if name == 'keys' else list(v)
            elif isinstance(v, list): result = list(range(len(v)))
            else: raise JQError(f'{describe(v)} has no keys')
        elif name == 'to_entries':
            if not isinstance(v, (list, dict)): raise JQError(f'{describe(v)} has no keys')
            result = [{'key': k, 'value': x} for k, x in iterate(v)]
        elif name == 'from_entries':
            result = {}
            for _, entry in iterate(v):
                if not isinstance(entry, dict): index(entry, 'key')
                key = next((entry[k] for k in ('key', 'Key', 'name', 'Name') if truth(entry.get(k))), None)
                if not isinstance(key, str): raise JQError(f'Cannot use {describe(key)} as object key')
                result[key] = entry.get('value') if 'value' in entry else entry.get('Value')
        elif name == 'tojson': result = dumps(v)
        elif name == 'tostring':
            if isinstance(v, str):
                yield c; continue
            result = text(v)
        elif name == 'fromjson':
            if not isinstance(v, str): raise JQError(f'{describe(v)} only strings can be parsed')
            try: result = loads(v)
            except ValueError as exc: raise JQError(str(exc)) from None
        elif name == 'tonumber':
            if isnum(v): result = v
            elif isinstance(v, str):
                try:
                    result = loads(v)
                except ValueError as exc: raise JQError(str(exc)) from None
                if not isnum(result): raise JQError(f'{describe(v)} cannot be parsed as a number')
            else: raise JQError(f'{describe(v)} cannot be parsed as a number')
        elif name == 'add':
            result = None
            for _, value in iterate(v): result = binary('+', result, value)
        elif name in ('sort', 'unique', 'min', 'max'):
            if not isinstance(v, list):
                if name == 'unique':
                    keys = [[x] for _, x in iterate(v)]
                    raise JQError(f'{describe(v)} and {describe(keys)} cannot be sorted, as they are not both arrays')
                if name in ('min', 'max'): raise JQError(f'{describe(v)} and {describe(v)} cannot be iterated over')
                raise JQError(f'{describe(v)} cannot be sorted, as it is not an array')
            sorted_values = ordered(v)
            if name == 'sort': result = sorted_values
            elif name == 'unique':
                result = []
                for item in sorted_values:
                    if not result or not equal(item, result[-1]): result.append(item)
            else: result = sorted_values[0 if name == 'min' else -1] if sorted_values else None
        elif name == 'reverse':
            size = 0 if v is None else abs(v) if isnum(v) else len(v) if isinstance(v, (str, dict, list)) else None
            if size is None: raise JQError(f'{describe(v)} has no length')
            result = [index(v, size - 1 - i) for i in range(math.ceil(size))]
        elif name == 'flatten':
            depth = av[0] if av else math.inf
            if compare(depth, 0) < 0: raise JQError('flatten depth must not be negative')
            def flatten(value, d):
                for _, item in iterate(value):
                    if isinstance(item, list) and compare(d, 0) > 0: yield from flatten(item, binary('-', d, 1))
                    else: yield item
            result = list(flatten(v, depth))
        elif name == 'has': result = has(v, av[0])
        elif name == 'in': result = has(av[0], v)
        elif name in ('contains', 'inside'):
            a, b = (v, av[0]) if name == 'contains' else (av[0], v)
            if kind(a) != kind(b): raise JQError(f'{describe(a)} and {describe(b)} cannot have their containment checked')
            result = contains(a, b)
        elif name in ('indices', 'index', 'rindex'):
            hits = indices(v, av[0])
            result = hits if name == 'indices' else index(hits, 0) if name == 'index' else index(index(hits, {'start': -1, 'end': None}), 0)
        elif name in ('startswith', 'endswith'):
            if not isinstance(v, str) or not isinstance(av[0], str): raise JQError(f'{name}() requires string inputs')
            result = v.startswith(av[0]) if name == 'startswith' else v.endswith(av[0])
        elif name in ('ltrimstr', 'rtrimstr'):
            s = av[0]
            result = v
            if isinstance(v, str) and isinstance(s, str) and s:
                result = v[len(s):] if name == 'ltrimstr' and v.startswith(s) else v[:-len(s)] if name == 'rtrimstr' and v.endswith(s) else v
        elif name == 'trim':
            if not isinstance(v, str): raise JQError('trim input must be a string')
            result = v.strip()
        elif name == 'split' and arity == 1:
            if not isinstance(v, str) or not isinstance(av[0], str): raise JQError('split input and separator must be strings')
            result = v.split(av[0]) if av[0] and v else list(v)
        elif name in ('test', 'match', 'capture', 'scan', 'splits', 'split'):
            pattern, flags = av if arity == 2 else (av[0], '')
            if arity == 1 and name in ('test', 'match', 'capture'):
                if isinstance(pattern, list) and pattern:
                    pattern, flags = pattern[0], pattern[1] if len(pattern) > 1 else None
                elif not isinstance(pattern, str):
                    raise JQError(f'{kind(pattern)} not a string or array')
            matches = regex_matches(v, pattern, flags)
            if name == 'test': result = next(matches, None) is not None
            elif name in ('splits', 'split'):
                parts, previous = [], 0
                for match in matches:
                    parts.append(v[previous:match.start()]); previous = match.end()
                parts.append(v[previous:])
                if name == 'splits':
                    yield from (Cell(p) for p in parts); continue
                result = parts
            else:
                for match in matches:
                    result = match_object(match) if name == 'match' else match.groupdict() if name == 'capture' else list(match.groups()) if match.re.groups else match.group()
                    yield Cell(result)
                    if name in ('match', 'capture') and 'g' not in (flags or ''): break
                continue
        elif name in ('ascii_downcase', 'ascii_upcase', 'explode'):
            if not isinstance(v, str): raise JQError('explode input must be a string')
            result = [ord(ch) for ch in v] if name == 'explode' else ''.join(chr(ord(ch) + (32 if name == 'ascii_downcase' else -32)) if ('A' <= ch <= 'Z' if name == 'ascii_downcase' else 'a' <= ch <= 'z') else ch for ch in v)
        elif name == 'implode':
            if not isinstance(v, list): raise JQError('implode input must be an array')
            for x in v:
                if not isnum(x): raise JQError(f"{describe(x)} can't be imploded, unicode codepoint needs to be numeric")
            try: result = ''.join(chr(int(x)) if 0 <= x <= 0x10ffff and not 0xd800 <= x <= 0xdfff else '\ufffd' for x in v)
            except (ValueError, TypeError): raise JQError('implode input must be an array of numbers') from None
        elif name == 'join':
            result, sep = '', ''
            for _, x in iterate(v):
                result = binary('+', result, sep)
                result = binary('+', result, '' if x is None else text(x) if isnum(x) or isinstance(x, bool) else x)
                sep = av[0]
        elif name == 'getpath':
            result = getpath(v, av[0])
            yield Cell(result, c.path + tuple(av[0]) if c.path is not None else None); continue
        elif name == 'setpath': result = setpath(v, av[0], av[1])
        elif name == 'delpaths': result = delpaths(v, av[0])
        elif name == 'tostream':
            yield from (Cell(item) for item in stream(v)); continue
        elif name == 'transpose':
            rows = [x for _, x in iterate(v)]
            result = [[index(row, i) for row in rows] for i in range(max((len(r) for r in rows), default=0))]
        elif name == 'bsearch':
            if isinstance(v, bool): raise JQError(f'{describe(v)} has no length')
            size = 0 if v is None else abs(v) if isnum(v) else len(v)
            lo, hi, result = 0, size - 1, None
            while lo <= hi:
                mid = (lo + hi) // 2
                order = compare(index(v, mid), av[0])
                if order == 0:
                    result = mid; break
                if order < 0: lo = mid + 1
                else: hi = mid - 1
            if result is None: result = -1 - lo
        elif name == 'format': result = format_value(av[0], v)
        elif name == 'env': result = dict(os.environ)
        elif name == 'input_filename': result = rt.filename
        elif name == 'modulemeta':
            from .modules import module_meta
            result = module_meta(v, rt.library_paths, rt.stderr)
        elif name == 'input_line_number': result = getattr(rt, 'line', 0)
        elif name == 'infinite': result = math.inf
        elif name == 'nan': result = math.nan
        elif name == 'abs':
            if compare(v, 0) < 0:
                if not isnum(v): raise JQError(f'{describe(v)} cannot be negated')
                result = -float(v)
            else:
                yield c; continue
        elif name in ('isfinite', 'isinfinite', 'isnan', 'isnormal'):
            result = isnum(v) and {'isfinite': math.isfinite, 'isinfinite': math.isinf, 'isnan': math.isnan, 'isnormal': lambda x: math.isfinite(x) and abs(x) >= sys.float_info.min}[name](v)
        elif name in dates.FUNCTIONS: result = dates.FUNCTIONS[name](v, *av)
        elif name == 'builtins': result = [f'{n}/{a}' for n, a in sorted(SIGNATURES)]
        else: raise RuntimeError(f'Unimplemented builtin {name}/{arity}')
        yield Cell(result)
