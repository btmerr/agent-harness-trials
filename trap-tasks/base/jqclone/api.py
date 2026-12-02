"""Python API: compile a filter once, then run it on Python values."""
from __future__ import annotations

import math
import os

from .modules import link
from .parser import parse
from .runtime import Cell, Runtime
from .values import CompileError, JQError

__all__ = ['compile', 'Program', 'CompileError', 'JQError']


def _python(value):
    # The evaluator keeps numbers as floats; return integral ones as int,
    # as json.loads would for the same printed output. bool stays bool.
    if isinstance(value, float) and not isinstance(value, bool):
        if math.isfinite(value) and value == int(value):
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [_python(v) for v in value]
    if isinstance(value, dict):
        return {k: _python(v) for k, v in value.items()}
    return value


class Program:
    """A parsed jq filter that can be run any number of times."""

    def __init__(self, source, ast):
        self.source = source
        self._ast = ast
        # Imports resolve once, here; each run builds fresh module closures.
        self._linked = link(ast)

    def __repr__(self):
        return f'Program({self.source!r})'

    def run(self, value=None, variables=None):
        """Return every output of the filter for one input as a list.

        variables maps plain names (``x`` for ``$x``) to JSON-compatible
        values for this call only. Raises CompileError for undefined names
        before evaluating, and JQError for runtime errors.
        """
        named = {}
        for name, bound in (variables or {}).items():
            if not isinstance(name, str):
                raise TypeError(f'variable names must be strings, not {type(name).__name__}')
            named[name[1:] if name.startswith('$') else name] = bound
        bindings = {'$' + name: Cell(bound) for name, bound in named.items()}
        bindings.setdefault('$ENV', Cell(dict(os.environ)))
        bindings.setdefault('$ARGS', Cell({'positional': [], 'named': dict(named)}))
        self._linked.validate(bindings)
        env = self._linked.environment(bindings)
        rt = Runtime()
        return [_python(v) for v in rt.values(self._linked.body, Cell(value, ()), env)]


def compile(source):
    """Parse a jq filter and load its modules, raising CompileError on failure."""
    if not isinstance(source, str):
        raise TypeError(f'filter source must be a str, not {type(source).__name__}')
    return Program(source, parse(source))
