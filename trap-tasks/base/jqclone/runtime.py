"""Lazy stream evaluator with lexical filter closures and path provenance."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
import sys

from .parser import Node, node, parse
from .paths import getpath, setpath, delpaths
from .values import CompileError, JQError, binary, describe, dumps, index, isnum, iterate, truth, truncated


@dataclass
class Cell:
    value: object
    path: tuple | None = None


@dataclass
class Environment:
    variables: dict = field(default_factory=dict)
    functions: dict = field(default_factory=dict)

    def bind(self, variables=None, functions=None):
        return Environment({**self.variables, **(variables or {})},
                           self.functions if functions is None else {**self.functions, **functions})


@dataclass
class Function:
    params: tuple
    body: Node
    env: Environment


@dataclass
class Filter:
    body: Node
    env: Environment


@dataclass
class Evaluate:
    node: Node
    cell: Cell
    env: Environment


class TailEvaluate(Evaluate):
    """A transfer with no suspended work or error handler to retain."""


class Break(Exception):
    def __init__(self, name):
        self.name = name


class Halt(Exception):
    def __init__(self, code=0, value=None):
        self.code, self.value = code, value


def pattern_names(p):
    names = set()
    if p.kind == 'pvar':
        names.add(p.args[0])
    elif p.kind in ('patterns', 'parray'):
        for sub in p.args[0]:
            names.update(pattern_names(sub))
    elif p.kind == 'pobject':
        for _, sub, name in p.args[0]:
            names.update(pattern_names(sub))
            if name:
                names.add(name)
    return names


def validate(ast, variables=(), functions=None, active=None):
    """Resolve names before consuming input, including branches never evaluated."""
    from .builtins import SIGNATURES
    variables, functions, active = set(variables), dict(functions or {}), set(active or ())

    def visit(n, vs=variables, fs=functions):
        validate(n, vs, fs, active)

    k, a = ast.kind, ast.args
    if k == 'var':
        if a[0] not in variables and a[0] not in ('$ENV', '$ARGS'):
            raise CompileError(f'{a[0]} is not defined', ast.line)
    elif k == 'def':
        name, params, body, tail = a
        fs = dict(functions)
        fs[(name, len(params))] = (params, body, variables, fs)
        visit(tail, variables, fs)
    elif k == 'call':
        name, args = a
        signature = (name, len(args))
        if signature in functions:
            definition = functions[signature]
            if definition is not None and id(definition) not in active:
                params, body, vs, fs = definition
                vs, fs = set(vs), dict(fs)
                for param in params:
                    if param.startswith('$'):
                        vs.add(param)
                    else:
                        fs[(param, 0)] = None
                validate(body, vs, fs, active | {id(definition)})
        elif signature not in SIGNATURES:
            raise CompileError(f'{name}/{len(args)} is not defined', ast.line)
        for arg in args:
            visit(arg)
    elif k == 'bind':
        source, pattern, body = a
        visit(source)
        visit(pattern)
        visit(body, variables | pattern_names(pattern))
    elif k in ('reduce', 'foreach'):
        source, pattern, init, update, extract = a
        visit(source); visit(init)
        visit(pattern)
        visit(update, variables | pattern_names(pattern))
        visit(extract, variables | pattern_names(pattern))
    elif k == 'label':
        visit(a[1], variables | {a[0] + ':label'})
    elif k == 'break':
        if a[0] + ':label' not in variables:
            raise CompileError(f'*label-{a[0][1:]} is not defined', ast.line)
    elif k == 'object':
        for key, val in a[0]:
            if key.kind == 'literal' and not isinstance(key.args[0], str):
                raise CompileError(f'Cannot use {describe(key.args[0])} as object key', key.line)
            visit(key); visit(val)
    elif k in ('patterns', 'parray'):
        for pattern in a[0]:
            visit(pattern)
    elif k == 'pobject':
        for key, pattern, _ in a[0]:
            visit(key); visit(pattern)
    elif k == 'string':
        for part in a[1]:
            if isinstance(part, Node):
                visit(part)
    else:
        for child in a:
            if isinstance(child, Node):
                visit(child)


class Runtime:
    def __init__(self, inputs=(), stderr=None):
        self.inputs = iter(inputs)
        self.filename = None
        self.line = 0
        self.location = '<unknown>'
        self.stderr = stderr if stderr is not None else sys.stderr
        self.path_depth = 0
        self.scalar_cache = {}
        self.library_paths = None  # modulemeta's search list; None is jq's default

    def scalar(self, n, e):
        """Compile only pure, exactly-one-output expressions.

        Cache by node identity and function namespace identity: builtin overrides
        and lexical filter arguments must never reuse another scope's plan.
        Plans consume values only; path-producing evaluation stays in _eval.
        """
        key = (id(n), id(e.functions))
        cached = self.scalar_cache.get(key)
        if cached is not None:
            return cached[2]
        k, a = n.kind, n.args
        plan = None
        if k == 'identity':
            plan = lambda v, vs: v
        elif k == 'literal':
            plan = lambda v, vs: a[0]
        elif k == 'var':
            plan = lambda v, vs: vs[a[0]].value
        elif k == 'binary' and a[0] in ('+', '-', '*', '/', '%', '==', '!=', '<', '>', '<=', '>='):
            left, right = self.scalar(a[1], e), self.scalar(a[2], e)
            if left is not None and right is not None:
                def plan(v, vs):
                    rv = right(v, vs)
                    return binary(a[0], left(v, vs), rv)
        elif k == 'negate':
            sub = self.scalar(a[0], e)
            if sub is not None:
                def plan(v, vs):
                    val = sub(v, vs)
                    if not isnum(val):
                        raise JQError(f'{describe(val)} cannot be negated')
                    return -float(val)
        elif k == 'index' and not a[2]:
            base, sub = self.scalar(a[0], e), self.scalar(a[1], e)
            if base is not None and sub is not None:
                def plan(v, vs):
                    key = sub(v, vs)
                    return index(base(v, vs), key)
        elif k == 'object':
            fields = [(self.scalar(key, e), self.scalar(val, e)) for key, val in a[0]]
            if all(key is not None and val is not None for key, val in fields):
                def plan(v, vs):
                    out = {}
                    for key, val in fields:
                        kv = key(v, vs)
                        if not isinstance(kv, str):
                            raise JQError(f'Cannot use {describe(kv)} as object key')
                        out[kv] = val(v, vs)
                    return out
        elif k == 'binary' and a[0] == '|':
            left, right = self.scalar(a[1], e), self.scalar(a[2], e)
            if left is not None and right is not None:
                plan = lambda v, vs: right(left(v, vs), vs)
        elif k == 'call' and not a[1] and (a[0], 0) not in e.functions and a[0] == 'tostring':
            plan = lambda v, vs: v if isinstance(v, str) else dumps(v)
        self.scalar_cache[key] = (n, e.functions, plan)
        return plan

    def values(self, n, c, e):
        plan = self.scalar(n, e)
        if plan is not None:
            yield plan(c.value, e.variables)
            return
        it = self.eval(n, c, e)
        while True:
            depth, self.path_depth = self.path_depth, 0
            try:
                out = next(it, ...)
            finally:
                self.path_depth = depth
            if out is ...:
                return
            yield out.value

    def bind_pattern(self, p, value, env, original):
        k, a = p.kind, p.args
        if k == 'pvar':
            yield env.bind({a[0]: value})
        elif k == 'parray':
            def step(i, e):
                if i == len(a[0]):
                    yield e; return
                val = Cell(index(value.value, i), value.path + (i,) if value.path is not None else None)
                for bound in self.bind_pattern(a[0][i], val, e, original):
                    yield from step(i + 1, bound)
            yield from step(0, env)
        elif k == 'pobject':
            def step(i, e):
                if i == len(a[0]):
                    yield e; return
                key, pat, name = a[0][i]
                for keyval in self.values(key, original, env):
                    val = Cell(index(value.value, keyval), value.path + (keyval,) if value.path is not None else None)
                    base = e.bind({name: val}) if name else e
                    for bound in self.bind_pattern(pat, val, base, original):
                        yield from step(i + 1, bound)
            yield from step(0, env)

    def pattern_envs(self, patterns, value, env, original):
        for p in patterns.args[0]:
            yield p, self.bind_pattern(p, value, env, original)

    def paths(self, n, c, e):
        it = self.eval(n, Cell(c.value, ()), e)
        while True:
            depth, self.path_depth = self.path_depth, self.path_depth + 1
            try:
                out = next(it, ...)
            finally:
                self.path_depth = depth
            if out is ...:
                return
            if out.path is None:
                raise JQError('Invalid path expression with result ' + truncated(out.value, 29))
            yield list(out.path)

    def eval(self, n, c, e):
        # An explicit generator stack lets tail-recursive jq functions run without
        # consuming Python's call stack. Throw errors back through suspended try
        # and label frames so their lexical scope is preserved.
        stack, pending = [self._eval(n, c, e)], None
        while stack:
            try:
                if pending is not None:
                    exc, pending = pending, None
                    out = stack[-1].throw(exc)
                else:
                    out = next(stack[-1])
            except StopIteration:
                stack.pop(); continue
            except (JQError, Break, Halt) as exc:
                stack.pop()
                if not stack:
                    raise
                pending = exc
                continue
            if isinstance(out, Evaluate):
                if isinstance(out, TailEvaluate):
                    stack.pop().close()
                stack.append(self._eval(out.node, out.cell, out.env))
            else:
                yield out

    def _eval(self, n, c, e):
        k, a, v = n.kind, n.args, c.value
        if k == 'identity':
            yield c
        elif k == 'literal':
            val = a[0]
            same = (val is None or isinstance(val, bool)) and val is v
            yield Cell(val, c.path if same else None)
        elif k == 'var':
            value = e.variables[a[0]]
            yield Cell(value.value, c.path if value.value is c.value else None)
        elif k == 'array':
            yield Cell(list(self.values(a[0], c, e)))
        elif k == 'object':
            plan = self.scalar(n, e)
            if plan is not None:
                yield Cell(plan(v, e.variables))
                return
            def build(i, result):
                if i == len(a[0]):
                    yield Cell(result); return
                key, val = a[0][i]
                for kv in self.values(key, c, e):
                    if not isinstance(kv, str):
                        raise JQError(f'Cannot use {describe(kv)} as object key')
                    for vv in self.values(val, c, e):
                        yield from build(i + 1, {**result, kv: vv})
            yield from build(0, {})
        elif k == 'index':
            base, key, optional = a
            for kv in self.values(key, c, e):
                for obj in self.eval(base, c, e):
                    if self.path_depth and obj.path is None:
                        raise JQError('Invalid path expression near attempt to access element ' + truncated(kv, 29) + ' of ' + truncated(obj.value, 29))
                    try:
                        val = index(obj.value, kv)
                    except JQError:
                        if not optional:
                            raise
                        continue
                    yield Cell(val, obj.path + (kv,) if obj.path is not None else None)
        elif k == 'slice':
            for end in self.values(a[1], c, e):
                for start in self.values(a[0], c, e):
                    yield Cell({'start': start, 'end': end})
        elif k == 'each':
            base, optional = a
            for obj in self.eval(base, c, e):
                if self.path_depth and obj.path is None:
                    raise JQError('Invalid path expression near attempt to iterate through ' + truncated(obj.value, 29))
                try:
                    items = iterate(obj.value)
                except JQError:
                    if not optional:
                        raise
                    continue
                for key, val in items:
                    yield Cell(val, obj.path + (key,) if obj.path is not None else None)
        elif k == 'negate':
            for val in self.values(a[0], c, e):
                if not isnum(val):
                    raise JQError(f'{describe(val)} cannot be negated')
                yield Cell(-float(val))
        elif k == 'binary':
            op, left, right = a
            if op == '|':
                plan = self.scalar(left, e) if not self.path_depth else None
                if plan is not None and (left.kind in ('object', 'negate') or left.kind == 'binary' and left.args[0] != '|'):
                    yield TailEvaluate(right, Cell(plan(v, e.variables)), e)
                    return
                for out in self.eval(left, c, e):
                    yield Evaluate(right, out, e)
            elif op == ',':
                yield Evaluate(left, c, e)
                yield Evaluate(right, c, e)
            elif op == '//':
                found = False
                for out in self.eval(left, c, e):
                    if truth(out.value):
                        found = True; yield out
                if not found:
                    yield Evaluate(right, c, e)
            elif op in ('and', 'or'):
                for lv in self.values(left, c, e):
                    if truth(lv) == (op == 'or'):
                        yield Cell(op == 'or')
                    else:
                        for rv in self.values(right, c, e):
                            yield Cell(truth(rv))
            elif op in ('=', '|=', '+=', '-=', '*=', '/=', '%=', '//='):
                yield from self.assign(op, left, right, c, e)
            else:
                for rv in self.values(right, c, e):
                    for lv in self.values(left, c, e):
                        yield Cell(binary(op, lv, rv))
        elif k == 'if':
            cond, yes, no = a
            plan = self.scalar(cond, e)
            if plan is not None:
                yield TailEvaluate(yes if truth(plan(v, e.variables)) else no, c, e)
                return
            for val in self.values(cond, c, e):
                yield Evaluate(yes if truth(val) else no, c, e)
        elif k == 'try':
            try:
                yield Evaluate(a[0], c, e)
            except JQError as exc:
                yield Evaluate(a[1], Cell(exc.value), e)
        elif k == 'bind':
            source, pattern, body = a
            base = e.bind({name: Cell(None) for name in pattern_names(pattern)})
            for value in self.eval(source, c, e):
                for i, p in enumerate(pattern.args[0]):
                    try:
                        for bound in self.bind_pattern(p, value, base, c):
                            yield Evaluate(body, c, bound)
                        break
                    except JQError:
                        if i == len(pattern.args[0]) - 1:
                            raise
        elif k in ('reduce', 'foreach'):
            source, pattern, init, update, extract = a
            plan = self.scalar(update, e) if not self.path_depth and k == 'reduce' else None
            pats = pattern.args[0]
            if plan is not None and len(pats) == 1 and pats[0].kind == 'pvar':
                # This private namespace never escapes: the compiled update is pure
                # and cannot create closures or expose the mutable binding cell.
                vs = dict(e.variables)
                slot = Cell(None)
                vs[pats[0].args[0]] = slot
                for initial in self.eval(init, c, e):
                    acc = initial.value
                    for value in self.values(source, c, e):
                        slot.value = value
                        acc = plan(acc, vs)
                    yield Cell(acc)
                return
            for initial in self.eval(init, c, e):
                acc = initial
                for val in self.eval(source, c, e):
                    for i, pat in enumerate(pattern.args[0]):
                        try:
                            for bound in self.bind_pattern(pat, val, e, c):
                                previous, acc = acc, Cell(None)
                                for nxt in self.eval(update, previous, bound):
                                    acc = nxt
                                    if k == 'foreach':
                                        yield from self.eval(extract, acc, bound)
                            break
                        except JQError:
                            if i == len(pattern.args[0]) - 1:
                                raise
                if k == 'reduce':
                    yield acc
        elif k == 'def':
            name, params, body, tail = a
            closure = e.bind(functions={})
            closure.functions[(name, len(params))] = Function(params, body, closure)
            yield TailEvaluate(tail, c, closure)
        elif k == 'call':
            name, args = a
            fn = e.functions.get((name, len(args)))
            if isinstance(fn, Filter):
                yield TailEvaluate(fn.body, c, fn.env)
            elif isinstance(fn, Function):
                plans = [self.scalar(arg, e) if param.startswith('$') else None
                         for param, arg in zip(fn.params, args)]
                if all(not param.startswith('$') or plan is not None
                       for param, plan in zip(fn.params, plans)):
                    bound = fn.env
                    for param, arg, plan in zip(fn.params, args, plans):
                        if param.startswith('$'):
                            # Use ordinary eval for value argument provenance.
                            val = next(self.eval(arg, c, e))
                            bound = bound.bind({param: val})
                        else:
                            bound = bound.bind(functions={(param, 0): Filter(arg, e)})
                    yield TailEvaluate(fn.body, c, bound)
                    return
                def bind_args(i, env):
                    if i == len(args):
                        yield Evaluate(fn.body, c, env); return
                    param = fn.params[i]
                    if param.startswith('$'):
                        for val in self.eval(args[i], c, e):
                            yield from bind_args(i + 1, env.bind({param: val}))
                    else:
                        yield from bind_args(i + 1, env.bind(functions={(param, 0): Filter(args[i], e)}))
                yield from bind_args(0, fn.env)
            else:
                from .builtins import call
                yield from call(self, name, args, c, e)
        elif k == 'label':
            try:
                yield Evaluate(a[1], c, e)
            except Break as exc:
                if exc.name != a[0]:
                    raise
        elif k == 'break':
            raise Break(a[0])
        elif k == 'format':
            from .builtins import format_value
            yield Cell(format_value(a[0], v))
        elif k == 'string':
            from .builtins import format_value
            fmt, parts = a
            def build(i, text):
                if i < 0:
                    yield Cell(text); return
                part = parts[i]
                if isinstance(part, str):
                    yield from build(i - 1, part + text)
                else:
                    for val in self.values(part, c, e):
                        yield from build(i - 1, format_value(fmt, val) + text)
            yield from build(len(parts) - 1, '')
        else:
            raise RuntimeError(f'Unknown AST node {k}')

    def assign(self, op, left, right, c, e):
        if op != '|=':
            for value in self.values(right, c, e):
                out = c.value
                for path in self.paths(left, c, e):
                    old = getpath(out, path)
                    new = value if op == '=' else old if op == '//=' and truth(old) else value if op == '//=' else binary(op[0], old, value)
                    out = setpath(out, path, new)
                yield Cell(out)
        else:
            out, deleted = c.value, []
            for path in self.paths(left, c, e):
                old = getpath(out, path)
                it = self.values(right, Cell(old), e)
                sentinel = object()
                new = next(it, sentinel)
                if new is sentinel:
                    deleted.append(path)
                else:
                    out = setpath(out, path, new)
            yield Cell(delpaths(out, deleted))


def run(program, value=None, variables=None):
    """Evaluate a program in memory. CLI input/output concerns stay separate."""
    from .modules import link
    linked = link(parse(program))
    bindings = {k if k.startswith('$') else '$' + k: Cell(v) for k, v in (variables or {}).items()}
    bindings.setdefault('$ENV', Cell(dict(os.environ)))
    bindings.setdefault('$ARGS', Cell({'positional': [], 'named': {k.lstrip('$'): v for k, v in (variables or {}).items()}}))
    linked.validate(bindings)
    return Runtime().values(linked.body, Cell(value, ()), linked.environment(bindings))
