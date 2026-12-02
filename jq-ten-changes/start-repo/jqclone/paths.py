"""Persistent JSON path access and updates (never mutate an input value)."""
from __future__ import annotations

import math

from .values import JQError, index, isnum, kind


DELETED = object()


def getpath(value, path):
    if not isinstance(path, list):
        raise JQError("Path must be specified as an array")
    for key in path:
        value = index(value, key)
    return value


def setpath(value, path, replacement):
    if not isinstance(path, list):
        raise JQError("Path must be specified as an array")
    if not path:
        return replacement
    key, *tail = path
    if isinstance(key, str):
        if value is None:
            value = {}
        if not isinstance(value, dict):
            index(value, key)
        out = dict(value)
        out[key] = setpath(value.get(key), tail, replacement)
        return out
    if isnum(key):
        if value is None:
            value = []
        if not isinstance(value, list):
            index(value, key)
        if not math.isfinite(key):
            raise JQError("Cannot set array element at NaN index")
        i = math.floor(key)
        if i < 0:
            i += len(value)
        if i < 0:
            raise JQError("Out of bounds negative array index")
        if i > 10_000_000:
            raise JQError("Array index too large")
        out = value.copy()
        out.extend([None] * (i + 1 - len(out)))
        out[i] = setpath(out[i], tail, replacement)
        return out
    if isinstance(key, dict) and set(key) == {"start", "end"}:
        if value is None:
            value = []
        if isinstance(value, str):
            raise JQError('Cannot update string slices')
        if not isinstance(value, list):
            raise JQError(f"Cannot update field at object index of {kind(value)}")
        old = index(value, key)
        new = setpath(old, tail, replacement)
        if new is DELETED:
            new = [DELETED] * len(old)
        if not isinstance(new, list):
            raise JQError("A slice of an array can only be assigned another array")
        a, b = key['start'], key['end']
        start, end, _ = slice(math.floor(a) if a is not None else None,
                              math.ceil(b) if b is not None else None).indices(len(value))
        return value[:start] + new + value[max(start, end):]
    raise JQError(f"Cannot update field at {kind(key)} index of {kind(value)}")


def clean_deleted(value):
    if value is DELETED:
        return None
    if isinstance(value, list):
        return [clean_deleted(v) for v in value if v is not DELETED]
    if isinstance(value, dict):
        return {k: clean_deleted(v) for k, v in value.items() if v is not DELETED}
    return value


def delpaths(value, paths):
    if not isinstance(paths, list):
        raise JQError("Paths must be specified as an array")
    for path in paths:
        if not isinstance(path, list):
            raise JQError(f'Path must be specified as array, not {kind(path)}')
    # Ancestor deletion makes descendants irrelevant, including invalid ones.
    unique = []
    for path in sorted(paths, key=len):
        if not any(path[:len(parent)] == parent for parent in unique):
            unique.append(path)
    # Mark first, then compact. All paths refer to the original array indices.
    for path in sorted(unique, key=len, reverse=True):
        if not path:
            return None
        parent = getpath(value, path[:-1])
        key = path[-1]
        if parent is None:
            continue
        if not isinstance(parent, (dict, list)):
            raise JQError(f'Cannot delete fields from {kind(parent)}')
        if isinstance(parent, list) and not isnum(key) and not isinstance(key, dict):
            raise JQError(f'Cannot delete {kind(key)} element of array')
        if isinstance(parent, dict) and not isinstance(key, str):
            raise JQError(f'Cannot delete {kind(key)} field of object')
        if isinstance(parent, dict) and isinstance(key, str) and key not in parent:
            continue
        if isinstance(parent, list) and isnum(key) and not -len(parent) <= key < len(parent):
            continue
        value = setpath(value, path, DELETED)
    return clean_deleted(value)
