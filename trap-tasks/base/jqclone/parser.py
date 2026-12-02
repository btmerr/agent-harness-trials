"""Tokenizer and precedence parser. Parsing never executes a filter."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from .values import CompileError, Number


@dataclass(frozen=True)
class Node:
    kind: str
    args: tuple = ()
    line: int = 1


def node(kind, *args, line=1):
    return Node(kind, args, line)


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    line: int


KEYWORDS = set("as def if then else elif end reduce foreach try catch label break and or module import include".split())
OPS = ("?//", "//=", "..", "//", "|=", "+=", "-=", "*=", "/=", "%=", "==", "!=", "<=", ">=")


def read_string(source, start):
    """Read nested interpolation without mistaking its strings for the outer quote."""
    i, part, parts = start + 1, start + 1, []
    while i < len(source):
        if source[i] == '"':
            parts.append((False, json.loads('"' + source[part:i] + '"')))
            return parts, i + 1
        if source[i:i + 2] == "\\(":
            parts.append((False, json.loads('"' + source[part:i] + '"')))
            begin, depth = i + 2, 1
            i += 2
            while i < len(source) and depth:
                if source[i] == '"':
                    _, i = read_string(source, i)
                    continue
                if source[i] == "#":
                    i = source.find("\n", i)
                    if i < 0:
                        break
                    continue
                depth += (source[i] == "(") - (source[i] == ")")
                i += 1
            if depth:
                raise CompileError("syntax error, unexpected end of file")
            parts.append((True, (source[begin:i - 1], source[start:begin].count('\n'))))
            part = i
            continue
        i += 2 if source[i] == "\\" else 1
    raise CompileError("syntax error, unexpected end of file")


def tokenize(source, first_line=1):
    out, i, line = [], 0, first_line
    while i < len(source):
        c = source[i]
        if c.isspace():
            line += c == "\n"
            i += 1
            continue
        if c == "#":
            end = source.find("\n", i)
            i = len(source) if end < 0 else end
            continue
        if c == '"':
            try:
                value, end = read_string(source, i)
            except (ValueError, CompileError) as exc:
                raise CompileError("Invalid string literal", line) from exc
            out.append(Token("STRING", value, line))
            line += source[i:end].count("\n")
            i = end
            continue
        op = next((op for op in OPS if source.startswith(op, i)), None)
        if op:
            out.append(Token(op, op, line)); i += len(op); continue
        m = re.match(r"\.[a-zA-Z_][a-zA-Z_0-9]*", source[i:])
        if m:
            out.append(Token("FIELD", m[0][1:], line)); i += len(m[0]); continue
        m = re.match(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", source[i:])
        if m:
            out.append(Token("NUMBER", Number(m[0]), line)); i += len(m[0]); continue
        m = re.match(r"[$@]?[a-zA-Z_][a-zA-Z_0-9]*(?:::[a-zA-Z_][a-zA-Z_0-9]*)*", source[i:])
        if m:
            s = m[0]
            k = "VAR" if s[0] == "$" else "FORMAT" if s[0] == "@" else s if s in KEYWORDS else "IDENT"
            out.append(Token(k, s, line)); i += len(s); continue
        if c in ".,;:()[]{}+-*/%|?=<>!":
            out.append(Token(c, c, line)); i += 1; continue
        raise CompileError("syntax error, unexpected INVALID_CHARACTER (Unix shell quoting issues?)", line)
    out.append(Token("EOF", None, line))
    return out


PREC = {"|": 1, ",": 2, "//": 3, "=": 4, "|=": 4, "+=": 4, "-=": 4,
        "*=": 4, "/=": 4, "%=": 4, "//=": 4, "or": 5, "and": 6,
        "==": 7, "!=": 7, "<": 7, ">": 7, "<=": 7, ">=": 7,
        "+": 8, "-": 8, "*": 9, "/": 9, "%": 9}


class NotConstant(Exception):
    pass


def constant(n):
    """Return the value of jq's constant-folded literal forms used by metadata."""
    k, a = n.kind, n.args
    if k == "literal":
        return a[0]
    if k == "array":
        if a[0].kind == "call" and a[0].args == ("empty", ()):
            return []
        items, item = [], a[0]
        while item.kind == "binary" and item.args[0] == ",":
            items.append(item.args[2]); item = item.args[1]
        items.append(item)
        return [constant(x) for x in reversed(items)]
    if k == "object":
        out = {}
        for key, val in a[0]:
            key = constant(key)
            if not isinstance(key, str):
                raise NotConstant
            out[key] = constant(val)
        return out
    raise NotConstant


class Parser:
    def __init__(self, source, first_line=1, file="<top-level>"):
        self.tokens, self.pos, self.file = tokenize(source, first_line), 0, file

    @property
    def tok(self):
        return self.tokens[self.pos]

    def take(self, k=None):
        t = self.tok
        if k and t.kind != k:
            self.error(k)
        self.pos += 1
        return t

    def accept(self, k):
        if self.tok.kind == k:
            return self.take()
        return None

    def error(self, expected=None):
        k = self.tok.kind
        name = "end of file" if k == "EOF" else repr(k) if len(k) == 1 else k
        if k in ("VAR", "IDENT", "NUMBER", "STRING"):
            name = {"VAR": "BINDING", "IDENT": "IDENT", "NUMBER": "LITERAL", "STRING": "QQSTRING_START"}[k]
        want = ""
        if k in ('as', ';') and expected in (')', ']'):
            expected = None
        if expected:
            want = ", expecting " + ("end of file" if expected == "EOF" else expected if expected == "';' or ')'" else repr(expected))
        raise CompileError(f"syntax error, unexpected {name}{want} (Unix shell quoting issues?)", self.tok.line)

    def parse(self):
        result = self.expr() if self.tok.kind != "EOF" else node("identity")
        self.take("EOF")
        return result

    def program(self, library=False):
        """Parse jq's ``Module Imports (Exp | FuncDefs)`` top level.

        A main program without a header stays a plain expression. Otherwise
        the result is ``module(meta, imports, body)``; libraries return
        ``library(meta, imports, defs, has_main)`` so the loader can report
        a main expression with the library's own diagnostics.
        """
        meta, imports = None, []
        if self.tok.kind == "module":
            t = self.take()
            meta = self.metadata(self.expr(), t.line)
            self.take(";")
        while self.tok.kind in ("import", "include"):
            t = self.take()
            path = self.string(self.take().value[1:]) if self.tok.kind == "FORMAT" else self.string()
            if path.kind != "literal":
                raise CompileError("Import path must be constant", t.line)
            alias, is_data = None, False
            if t.kind == "import":
                self.take("as")
                if self.tok.kind == "VAR":
                    alias, is_data = self.take().value[1:], True
                else:
                    alias = self.take("IDENT").value
            extra = None
            if self.tok.kind != ";":
                extra = self.metadata(self.expr(), t.line)
            self.take(";")
            imports.append(node("import", path.args[0], alias, is_data, extra, line=t.line))
        imports = tuple(imports)
        if library:
            defs = []
            while self.tok.kind == "def":
                defs.append(self.definition())
            has_main = self.tok.kind != "EOF"
            if has_main:
                self.expr()
            self.take("EOF")
            return node("library", meta, imports, tuple(defs), has_main)
        body = self.parse()
        if meta is None and not imports:
            return body
        return node("module", meta, imports, body, line=body.line)

    def metadata(self, value, line):
        try:
            value = constant(value)
        except NotConstant:
            raise CompileError("Module metadata must be constant", line) from None
        if not isinstance(value, dict):
            raise CompileError("Module metadata must be an object", line)
        return value

    def definition(self):
        t = self.take("def")
        name = self.take("IDENT").value
        params = []
        if self.accept("("):
            while True:
                if self.tok.kind not in ("VAR", "IDENT"):
                    self.error()
                params.append(self.take().value)
                if not self.accept(";"):
                    break
            self.take(")")
        self.take(":")
        body = self.expr()
        self.take(";")
        return name, tuple(params), body, t.line

    def expr(self, minimum=0, dict_value=False):
        t = self.tok
        if dict_value:
            if self.accept("-"):
                left = node("negate", self.expr(8, True), line=t.line)
            else:
                left = self.term()
        elif self.tok.kind == "def":
            name, params, body, _ = self.definition()
            tail = node("identity") if self.tok.kind == "EOF" else self.expr()
            return node("def", name, params, body, tail, line=t.line)
        elif self.accept("if"):
            return self.if_expr(t.line, minimum)
        elif self.tok.kind in ("reduce", "foreach"):
            mode = self.take().kind
            source = self.term()
            self.take("as")
            pattern = self.patterns()
            self.take("(")
            init = self.expr(); self.take(";")
            update = self.expr()
            extract = self.expr() if self.accept(";") else node("identity")
            self.take(")")
            left = node(mode, source, pattern, init, update, extract, line=t.line)
        elif self.accept("try"):
            body = self.expr(10)
            handler = self.expr(10) if self.accept("catch") else node("call", "empty", ())
            left = node("try", body, handler, line=t.line)
        elif self.accept("label"):
            name = self.take("VAR").value
            self.take("|")
            return node("label", name, self.expr(), line=t.line)
        elif self.accept("-"):
            left = node("negate", self.expr(9), line=t.line)
        else:
            left = self.term()
            if self.accept("as"):
                pattern = self.patterns()
                self.take("|")
                return node("bind", left, pattern, self.expr(), line=t.line)
        return self.rest(left, minimum, dict_value)

    def if_expr(self, line, minimum):
        cond = self.expr(); self.take("then")
        yes = self.expr()
        if self.accept("elif"):
            no = self.if_expr(line, 100)
        elif self.accept("else"):
            no = self.expr(); self.take("end")
        else:
            self.take("end"); no = node("identity")
        return self.rest(node("if", cond, yes, no, line=line), minimum, False)

    def rest(self, left, minimum, dict_value):
        while True:
            if not dict_value and self.tok.kind == "?" and 10 >= minimum:
                self.take(); left = node("try", left, node("call", "empty", ())); continue
            op = self.tok.kind
            p = PREC.get(op, -1)
            if p < minimum or dict_value and op != "|":
                break
            self.take()
            right = self.expr(p if op in ("|", "//") else p + 1, dict_value)
            left = node("binary", op, left, right, line=left.line)
            if p in (4, 7) and PREC.get(self.tok.kind) == p:
                self.error()
        return left

    def term(self):
        t = self.take()
        k = t.kind
        if k == ".":
            left = node("identity", line=t.line)
            if self.tok.kind == "STRING":
                key = self.string()
                left = node("index", left, key, bool(self.accept("?")), line=t.line)
        elif k == "FIELD":
            left = node("index", node("identity"), node("literal", t.value), bool(self.accept("?")), line=t.line)
        elif k == "..":
            left = node("call", "recurse", (), line=t.line)
        elif k == "NUMBER":
            left = node("literal", t.value, line=t.line)
        elif k == "STRING":
            self.pos -= 1; left = self.string()
        elif k == "FORMAT":
            left = self.string(t.value[1:]) if self.tok.kind == "STRING" else node("format", t.value[1:], line=t.line)
        elif k == "VAR":
            left = node("literal", {"file": self.file, "line": t.line}, line=t.line) if t.value == "$__loc__" else node("var", t.value, line=t.line)
        elif k == "IDENT":
            if t.value in ("true", "false", "null"):
                left = node("literal", {"true": True, "false": False, "null": None}[t.value], line=t.line)
            else:
                args = []
                if self.accept("("):
                    args.append(self.expr())
                    while self.accept(";"):
                        args.append(self.expr())
                    if self.tok.kind != ')':
                        self.error("';' or ')'")
                    self.take(")")
                left = node("call", t.value, tuple(args), line=t.line)
        elif k == "(":
            left = self.expr(); self.take(")")
        elif k == "[":
            left = node("array", node("call", "empty", ()) if self.tok.kind == "]" else self.expr(), line=t.line)
            self.take("]")
        elif k == "{":
            pairs = []
            while self.tok.kind != "}":
                kt = self.tok
                if self.accept("("):
                    key = self.expr(); self.take(")"); self.take(":")
                    value = self.expr(dict_value=True)
                else:
                    if kt.kind == "STRING":
                        key = self.string()
                    elif kt.kind in ("IDENT", "VAR") or kt.kind in KEYWORDS:
                        self.take(); key = node("literal", kt.value.lstrip("$"))
                    else:
                        self.error()
                    if self.accept(":"):
                        if kt.kind == "VAR":
                            key = node("var", kt.value, line=kt.line)
                        value = self.expr(dict_value=True)
                    else:
                        value = node("var", kt.value, line=kt.line) if kt.kind == "VAR" else node("index", node("identity"), key, False)
                pairs.append((key, value))
                if not self.accept(","):
                    break
            self.take("}")
            left = node("object", tuple(pairs), line=t.line)
        elif k == "break":
            left = node("break", self.take("VAR").value, line=t.line)
        else:
            self.pos -= 1; self.error()
        while True:
            if self.tok.kind == "FIELD":
                key = node("literal", self.take().value)
                left = node("index", left, key, bool(self.accept("?")), line=t.line)
                continue
            if self.accept("."):
                if self.tok.kind == "[":
                    pass
                else:
                    if self.tok.kind == "STRING":
                        key = self.string()
                    elif self.tok.kind == "IDENT" or self.tok.kind in KEYWORDS:
                        key = node("literal", self.take().value)
                    else:
                        self.error()
                    left = node("index", left, key, bool(self.accept("?")), line=t.line)
                    continue
            if self.accept("["):
                if self.accept("]"):
                    left = node("each", left, bool(self.accept("?")), line=t.line)
                    continue
                start = node("literal", None) if self.tok.kind == ":" else self.expr()
                if self.accept(":"):
                    end = node("literal", None) if self.tok.kind == "]" else self.expr()
                    key = node("slice", start, end)
                else:
                    key = start
                self.take("]")
                left = node("index", left, key, bool(self.accept("?")), line=t.line)
                continue
            break
        return left

    def string(self, fmt="text"):
        t = self.take("STRING")
        parts = tuple((Parser(v[0], t.line + v[1], self.file).parse() if interp else v) for interp, v in t.value)
        if all(isinstance(p, str) for p in parts):
            return node("literal", "".join(parts), line=t.line)
        return node("string", fmt, parts, line=t.line)

    def patterns(self):
        pats = [self.pattern()]
        while self.accept("?//"):
            pats.append(self.pattern())
        return node("patterns", tuple(pats))

    def pattern(self):
        t = self.take()
        if t.kind == "VAR":
            return node("pvar", t.value)
        if t.kind == "[":
            pats = [self.pattern()]
            while self.accept(","):
                pats.append(self.pattern())
            self.take("]")
            return node("parray", tuple(pats))
        if t.kind == "{":
            pairs = []
            while True:
                kt = self.take()
                if kt.kind == "(":
                    key = self.expr(); self.take(")")
                elif kt.kind == "STRING":
                    self.pos -= 1; key = self.string()
                elif kt.kind in ("VAR", "IDENT") or kt.kind in KEYWORDS:
                    key = node("literal", kt.value.lstrip("$"))
                else:
                    self.pos -= 1; self.error()
                pat = self.pattern() if self.accept(":") else node("pvar", kt.value)
                pairs.append((key, pat, kt.value if kt.kind == "VAR" else None))
                if not self.accept(","):
                    break
            self.take("}")
            return node("pobject", tuple(pairs))
        self.pos -= 1; self.error()


def parse(source):
    return Parser(source).program()


def parse_library(source, file):
    return Parser(source, 1, file).program(library=True)
