"""Incremental JSON-value parser with jq's input diagnostics and number syntax."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from .values import Number


class JSONParseError(ValueError):
    pass


@dataclass
class Token:
    kind: str
    value: object
    end: int


class Reader:
    """Parse a sequence of JSON texts.

    With ``seq``, an ASCII RS (U+001E) outside strings separates texts like
    whitespace (RFC 7464 framing); unescaped RS inside strings stays invalid.
    """
    def __init__(self, source, seq=False):
        self.source, self.pos, self.end = source, 0, 0
        self.space = ' \r\n\t\x1e' if seq else ' \r\n\t'
        self.delimiters = self.space + '[]{}:,"'

    def error(self, message, pos=None, eof=False):
        pos = self.pos if pos is None else pos
        prefix = self.source[:pos]
        line = prefix.count('\n') + 1
        column = len(prefix.rsplit('\n', 1)[-1].encode('utf-8', 'replace'))
        raise JSONParseError(f'{message} at {"EOF at " if eof else ""}line {line}, column {column}')

    def peek(self):
        return self.source[self.pos] if self.pos < len(self.source) else ''

    def token(self):
        while self.peek() and self.peek() in self.space:
            self.pos += 1
        if not self.peek():
            return Token('eof', None, self.pos)
        start = self.pos
        c = self.peek()
        if c in '[]{}:,':
            self.pos += 1
            return Token(c, c, self.pos)
        if c == '"':
            self.pos += 1
            while self.peek():
                c = self.peek(); self.pos += 1
                if c == '\\':
                    if self.peek(): self.pos += 1
                elif c == '"':
                    raw = self.source[start:self.pos]
                    if any(ord(ch) < 32 for ch in raw):
                        self.error('Invalid string: control characters from U+0000 through U+001F must be escaped')
                    try:
                        value = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        self.error('Invalid characters in \\uXXXX escape' if '\\u' in exc.msg else 'Invalid escape')
                    if any(0xd800 <= ord(ch) <= 0xdbff for ch in value):
                        self.error('Invalid \\uXXXX\\uXXXX surrogate pair escape')
                    value = ''.join('\ufffd' if 0xdc00 <= ord(ch) <= 0xdfff else ch for ch in value)
                    return Token('value', value, self.pos)
            self.pos = len(self.source)
            self.error('Unfinished string', eof=True)
        while self.peek() and self.peek() not in self.delimiters:
            self.pos += 1
        word = self.source[start:self.pos]
        if not word:
            self.pos += 1
            self.error('Invalid numeric literal')
        end = self.pos + bool(self.peek())
        if word in ('true', 'false', 'null'):
            value = {'true': True, 'false': False, 'null': None}[word]
        elif word.lower() in ('nan', '+nan', '-nan', 'inf', '+inf', '-inf', 'infinity', '+infinity', '-infinity'):
            value = float(word)
        elif re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', word):
            value = Number(word)
        else:
            self.error('Invalid literal' if word[0] in 'tfn' else 'Invalid numeric literal', end, not self.peek())
        return Token('value', value, end)

    def value(self, token=None, depth=0):
        t = token or self.token()
        self.end = t.end
        if depth > 256:
            self.error('Exceeds depth limit for parsing', t.end)
        if t.kind == 'value':
            return t.value
        if t.kind == 'eof':
            self.error('Unfinished JSON term', eof=True)
        if t.kind == '[':
            out = []
            t = self.token()
            if t.kind == ']':
                self.end = t.end; return out
            while True:
                if t.kind == ',':
                    self.error("Expected value before ','", t.end)
                out.append(self.value(t, depth + 1))
                t = self.token()
                if t.kind == ']':
                    self.end = t.end; return out
                if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
                if t.kind != ',': self.error('Expected separator between values', t.end)
                t = self.token()
                if t.kind == ']': self.error('Expected another array element', t.end)
        if t.kind == '{':
            out = {}
            t = self.token()
            if t.kind == '}':
                self.end = t.end; return out
            while True:
                if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
                key = self.value(t, depth + 1)
                t = self.token()
                if not isinstance(key, str): self.error('Object keys must be strings', t.end)
                if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
                if t.kind != ':': self.error('Expected separator between values', t.end)
                out[key] = self.value(depth=depth + 1)
                t = self.token()
                if t.kind == '}':
                    self.end = t.end; return out
                if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
                if t.kind != ',': self.error('Expected separator between values', t.end)
                t = self.token()
                if t.kind == '}': self.error('Expected another key-value pair', t.end)
        if t.kind in (']', '}'):
            self.error(f"Unmatched '{t.kind}'", t.end)
        if t.kind == ',': self.error("Expected value before ','", t.end)
        self.error("Expected string key before ':'", t.end)

    def __iter__(self):
        while True:
            t = self.token()
            if t.kind == 'eof': return
            yield self.value(t)


class StreamReader(Reader):
    """Read leaf events, retaining only the current token and container paths.

    Input is a text stream; each read is bounded. Container contents are never
    assembled, so a leaf can be consumed before its document is complete.
    """
    chunk_size = 4096

    def __init__(self, stream, seq=False):
        super().__init__('', seq)
        self.stream = stream
        self.eof = False
        self.base_line, self.base_column = 1, 0

    def peek(self):
        if self.pos == len(self.source) and not self.eof:
            chunk = self.stream.read(self.chunk_size)
            self.eof = not chunk
            self.source += chunk
        return super().peek()

    def location(self, pos=None):
        prefix = self.source[:self.pos if pos is None else pos]
        lines = prefix.count('\n')
        column = len(prefix.rsplit('\n', 1)[-1].encode('utf-8', 'replace'))
        return self.base_line + lines, column + (0 if lines else self.base_column)

    def discard(self):
        self.base_line, self.base_column = self.location()
        self.source = self.source[self.pos:]
        self.pos = 0

    def token(self):
        self.discard()
        while self.peek() and self.peek() in self.space:
            self.pos += 1
            if self.pos >= self.chunk_size:
                self.discard()
        return super().token()

    def error(self, message, pos=None, eof=False):
        line, column = self.location(pos)
        raise JSONParseError(f'{message} at {"EOF at " if eof else ""}line {line}, column {column}')

    def events(self, token, path, depth=0):
        t = token
        if depth > 256:
            self.error('Exceeds depth limit for parsing', t.end)
        if t.kind == 'value':
            yield [path, t.value]
            return
        if t.kind not in ('[', '{'):
            # Reuse the ordinary parser's diagnostics for unexpected tokens.
            self.value(t, depth)
            return
        array = t.kind == '['
        close = ']' if array else '}'
        t = self.token()
        if t.kind == close:
            yield [path, [] if array else {}]
            return
        index = 0
        while True:
            if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
            if array:
                if t.kind == ',': self.error("Expected value before ','", t.end)
                child = path + [index]
            else:
                # Keys are scalar strings; do not assemble invalid containers.
                key = t.value if t.kind == 'value' else None
                if t.kind in ('[', '{'):
                    self.error('Object keys must be strings', t.end)
                if t.kind != 'value':
                    self.value(t, depth + 1)
                t = self.token()
                if not isinstance(key, str): self.error('Object keys must be strings', t.end)
                if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
                if t.kind != ':': self.error('Expected separator between values', t.end)
                child = path + [key]
                t = self.token()
            yield from self.events(t, child, depth + 1)
            t = self.token()
            if t.kind == close:
                yield [child]
                return
            if t.kind == 'eof': self.error('Unfinished JSON term', eof=True)
            if t.kind != ',': self.error('Expected separator between values', t.end)
            t = self.token()
            if t.kind == close:
                self.error('Expected another array element' if array else 'Expected another key-value pair', t.end)
            index += 1

    def __iter__(self):
        while True:
            t = self.token()
            if t.kind == 'eof': return
            yield from self.events(t, [])


def parse_one(source):
    reader = Reader(source)
    stream = iter(reader)
    try:
        value = next(stream, ...)
        if value is ...:
            raise JSONParseError('Expected JSON value')
        if next(stream, ...) is not ...:
            raise JSONParseError('Unexpected extra JSON values')
        return value
    except JSONParseError as exc:
        raise JSONParseError(f"{exc} (while parsing '{source}')") from None
