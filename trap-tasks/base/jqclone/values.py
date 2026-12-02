"""JSON values, jq ordering, arithmetic, and lossless literal formatting."""
from __future__ import annotations

import decimal
import json
import math
import sys


class JQError(Exception):
    def __init__(self, value):
        self.value = value
        super().__init__(str(value))


class CompileError(Exception):
    # Library diagnostics name the module file; the main program is <top-level>.
    file = "<top-level>"
    source = None

    def __init__(self, message, line=1):
        self.message, self.line = message, line
        super().__init__(message)


class ModuleError(CompileError):
    """A module failure jq reports without a source location.

    ``report`` holds jq's complete diagnostic text, whose first line differs
    from the located ``jq: error: MESSAGE at FILE, line N:`` form.
    """
    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = f"jq: error: {message}\n" if report is None else report


class Number(float):
    """Keep an untouched JSON number's decimal representation, as jq does."""
    def __new__(cls, text):
        obj = super().__new__(cls, text)
        obj.literal = str(decimal.Decimal(text))
        return obj


def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def kind(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isnum(v):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def truth(v):
    return v is not None and v is not False


def number_text(v):
    if isinstance(v, Number):
        return v.literal
    v = float(v)
    if math.isnan(v):
        return "null"
    if math.isinf(v):
        v = math.copysign(sys.float_info.max, v)
    if v == 0:
        return "-0" if math.copysign(1, v) < 0 else "0"
    s = repr(v)
    if s.endswith(".0"):
        s = s[:-2]
    d = decimal.Decimal(s)
    significant = len(d.as_tuple().digits)
    decpt = d.adjusted() + 1
    if 'e' in s and -4 < decpt <= significant + 15:
        s = format(d, 'f')
    elif "e" in s:
        a, b = s.split("e")
        s = a + "e" + ("+" if int(b) >= 0 else "-") + str(abs(int(b))).zfill(2)
    return s


def quote(s, ascii_only=False):
    return json.dumps(s, ensure_ascii=ascii_only).replace("\x7f", "\\u007f")


# jq 1.7.1 src/jv_print.c palette order: null, false, true, number, string,
# array, object, object key. Each entry is a complete ANSI escape sequence.
COLOR_RESET = "\x1b[0m"
DEFAULT_COLORS = tuple(f"\x1b[{c}m" for c in
                       ("0;90", "0;39", "0;39", "0;39", "0;32", "1;39", "1;39", "1;34"))


def parse_colors(spec):
    """Return the palette for a JQ_COLORS value, or None if it is invalid.

    Like jq_set_colors, at most eight colon-separated fields are consumed,
    omitted trailing fields keep their defaults, and each consumed field may
    hold at most 12 digits or semicolons.
    """
    colors, i, pos = list(DEFAULT_COLORS), 0, 0
    while i < len(colors) and pos < len(spec):
        end = spec.find(":", pos)
        end = len(spec) if end < 0 else end
        field = spec[pos:end]
        if len(field) > 12 or any(c not in "0123456789;" for c in field):
            return None
        colors[i] = f"\x1b[{field}m"
        i, pos = i + 1, end + 1
    return tuple(colors)


def colored(v, colors, compact, indent, ascii_only, sort_keys, level=0):
    # Mirrors jv_dump_term: containers re-emit their color after each member
    # and before the closing bracket; object keys reset around the key color.
    if v is None:
        return colors[0] + "null" + COLOR_RESET
    if isinstance(v, bool):
        return colors[2 if v else 1] + ("true" if v else "false") + COLOR_RESET
    if isnum(v):
        text = colored(None, colors, compact, indent, ascii_only, sort_keys) if math.isnan(v) else number_text(v)
        return colors[3] + text + COLOR_RESET
    if isinstance(v, str):
        return colors[4] + quote(v, ascii_only) + COLOR_RESET
    color = colors[5] if isinstance(v, list) else colors[6]
    if not v:
        return color + ("[]" if isinstance(v, list) else "{}") + COLOR_RESET
    member = "" if compact else "\n" + indent * (level + 1)
    parts = []
    if isinstance(v, list):
        left, right = "[", "]"
        for x in v:
            parts.append(member + colored(x, colors, compact, indent, ascii_only, sort_keys, level + 1) + color)
    else:
        left, right = "{", "}"
        for k in (sorted(v) if sort_keys else v):
            parts.append(member + COLOR_RESET + colors[7] + quote(k, ascii_only) + COLOR_RESET + color + ":" + COLOR_RESET
                         + ("" if compact else " ")
                         + colored(v[k], colors, compact, indent, ascii_only, sort_keys, level + 1) + color)
    close = "" if compact else "\n" + indent * level
    return color + left + ",".join(parts) + close + color + right + COLOR_RESET


def dumps(v, *, compact=True, indent="  ", ascii_only=False, sort_keys=False, level=0, colors=None):
    if colors is not None:
        return colored(v, colors, compact, indent, ascii_only, sort_keys, level)
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isnum(v):
        return number_text(v)
    if isinstance(v, str):
        return quote(v, ascii_only)
    opts = dict(compact=compact, indent=indent, ascii_only=ascii_only,
                sort_keys=sort_keys, level=level + 1)
    if isinstance(v, list):
        left, right = "[", "]"
        parts = [dumps(x, **opts) for x in v]
    else:
        left, right = "{", "}"
        keys = sorted(v) if sort_keys else v
        parts = [quote(k, ascii_only) + (":" if compact else ": ") + dumps(v[k], **opts) for k in keys]
    if not parts:
        return left + right
    if compact:
        return left + ",".join(parts) + right
    return left + "\n" + indent * (level + 1) + (",\n" + indent * (level + 1)).join(parts) + "\n" + indent * level + right


def loads(s):
    from .json_input import parse_one
    return parse_one(s)


def describe(v):
    return f"{kind(v)} ({truncated(v, 14)})"


def truncated(v, size):
    s = dumps(v).encode("utf-8", "replace")
    if len(s) > size:
        s = s[:size - 3] + b"..."
    return s.decode('utf-8', 'replace')


def compare(a, b):
    order = {"null": 0, "boolean": 1, "number": 2, "string": 3, "array": 4, "object": 5}
    ka, kb = kind(a), kind(b)
    if ka != kb:
        return (order[ka] > order[kb]) - (order[ka] < order[kb])
    if ka == "null":
        return 0
    if ka == "array":
        for x, y in zip(a, b):
            c = compare(x, y)
            if c:
                return c
        return (len(a) > len(b)) - (len(a) < len(b))
    if ka == "object":
        ak, bk = sorted(a), sorted(b)
        return compare(ak, bk) or compare([a[k] for k in ak], [b[k] for k in bk])
    if ka == "number":
        if isinstance(a, Number) and isinstance(b, Number):
            da, db = decimal.Decimal(a.literal), decimal.Decimal(b.literal)
            return (da > db) - (da < db)
        if math.isnan(a):
            return 0 if math.isnan(b) else -1
        if math.isnan(b):
            return 1
    return (a > b) - (a < b)


def ordered(values, key=lambda x: x):
    """Use native stable sorting only for keys with identical jq/Python order.

    Number literals retain decimal comparison rules, and NaNs have jq-specific
    ordering, so those and heterogeneous keys use the original comparator.
    """
    import functools
    keys = [key(value) for value in values]

    def native(items):
        if not items:
            return True
        if all(type(x) in (int, float) and math.isfinite(x) for x in items):
            return True
        if all(type(x) is str for x in items):
            return True
        if all(type(x) is list for x in items):
            size = len(items[0])
            return all(len(x) == size for x in items) and all(
                native([x[i] for x in items]) for i in range(size))
        return False

    if native(keys):
        return sorted(values, key=key)
    return sorted(values, key=functools.cmp_to_key(lambda a, b: compare(key(a), key(b))))


def equal(a, b):
    if isnum(a) and math.isnan(a) or isnum(b) and math.isnan(b):
        return False
    return compare(a, b) == 0


def merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def binary(op, a, b):
    if op in ("==", "!="):
        return equal(a, b) == (op == "==")
    if op in ("<", ">", "<=", ">="):
        c = compare(a, b)
        return {"<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]
    if op == "+":
        if a is None:
            return b
        if b is None:
            return a
        if isnum(a) and isnum(b):
            return float(a) + float(b)
        if type(a) is type(b) and isinstance(a, (str, list)):
            return a + b
        if isinstance(a, dict) and isinstance(b, dict):
            return {**a, **b}
    elif op == "-":
        if isnum(a) and isnum(b):
            return float(a) - float(b)
        if isinstance(a, list) and isinstance(b, list):
            return [x for x in a if not any(equal(x, y) for y in b)]
    elif op == "*":
        if isnum(a) and isnum(b):
            return float(a) * float(b)
        if isinstance(a, str) and isnum(b) or isnum(a) and isinstance(b, str):
            s, n = (a, b) if isinstance(a, str) else (b, a)
            return s * int(n) if n >= 0 and math.isfinite(n) else None
        if isinstance(a, dict) and isinstance(b, dict):
            return merge(a, b)
    elif op == "/":
        if isinstance(a, str) and isinstance(b, str):
            return a.split(b) if b else list(a)
        if isnum(a) and isnum(b):
            if b == 0:
                raise JQError(f"{describe(a)} and {describe(b)} cannot be divided because the divisor is zero")
            return float(a) / float(b)
    elif op == "%" and isnum(a) and isnum(b):
        if math.isnan(a) or math.isnan(b):
            return float("nan")
        if int(b) == 0:
            raise JQError(f"{describe(a)} and {describe(b)} cannot be divided (remainder) because the divisor is zero")
        x, y = int(a), int(b)
        return math.copysign(abs(x) % abs(y), x)
    verb = {"+": "added", "-": "subtracted", "*": "multiplied", "/": "divided", "%": "divided (remainder)"}[op]
    raise JQError(f"{describe(a)} and {describe(b)} cannot be {verb}")


def iterate(v):
    if isinstance(v, dict):
        return iter(v.items())
    if isinstance(v, list):
        return iter(enumerate(v))
    raise JQError(f"Cannot iterate over {describe(v)}")


def index(v, key):
    if isinstance(key, dict):
        if v is None:
            return None
        if isinstance(v, (list, str)):
            a, b = key.get("start", ...), key.get("end", ...)
            if (a is not None and not isnum(a)) or (b is not None and not isnum(b)):
                raise JQError("Array/string slice indices must be integers")
            return v[slice(math.floor(a) if a is not None else None, math.ceil(b) if b is not None else None)]
    if isinstance(key, str) and (v is None or isinstance(v, dict)):
        return None if v is None else v.get(key)
    if isnum(key) and (v is None or isinstance(v, list)):
        if v is None or math.isnan(key) or math.isinf(key):
            return None
        i = math.floor(key)
        return v[i] if -len(v) <= i < len(v) else None
    if isinstance(key, list) and isinstance(v, list):
        return [i for i in range(len(v) - len(key) + 1) if key and equal(v[i:i + len(key)], key)]
    detail = " " + quote(key) if isinstance(key, str) else ""
    raise JQError(f"Cannot index {kind(v)} with {kind(key)}{detail}")
