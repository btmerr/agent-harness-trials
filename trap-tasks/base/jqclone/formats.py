"""jq string encoders and regular expressions using only the standard library."""
import base64
import binascii
import re
import urllib.parse

from .values import JQError, describe, dumps, isnum


def text(value):
    return value if isinstance(value, str) else dumps(value)


def format_value(fmt, value):
    if not isinstance(fmt, str):
        raise JQError(f'{describe(fmt)} is not a valid format')
    if fmt == 'text':
        return text(value)
    if fmt == 'json':
        return dumps(value)
    if fmt == 'html':
        return ''.join({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;'}.get(c, c) for c in text(value))
    if fmt == 'uri':
        return urllib.parse.quote(text(value), safe='-_.~')
    if fmt == 'base64':
        return base64.b64encode(text(value).encode('utf-8')).decode('ascii')
    if fmt in ('base64d', 'base32d'):
        s = text(value)
        try:
            if fmt == 'base64d':
                out = base64.b64decode(s + '=' * (-len(s) % 4), validate=True)
            else:
                out = base64.b32decode(s + '=' * (-len(s) % 8))
            return out.decode('utf-8', 'replace')
        except (ValueError, binascii.Error):
            raise JQError(f'{describe(value)} is not valid {fmt[:-1]} data') from None
    if fmt == 'sh':
        def escape(v):
            if isinstance(v, str):
                return "'" + v.replace("'", "'\\''") + "'"
            if v is None or isinstance(v, bool) or isnum(v):
                return dumps(v)
            raise JQError(f'{describe(v)} can not be escaped for shell')
        return ' '.join(escape(v) for v in (value if isinstance(value, list) else [value]))
    if fmt in ('csv', 'tsv'):
        if not isinstance(value, list):
            raise JQError(f'{describe(value)} cannot be {fmt}-formatted, only array')
        out = []
        for v in value:
            if v is None:
                out.append('')
            elif isinstance(v, str):
                out.append('"' + v.replace('"', '""') + '"' if fmt == 'csv' else v.replace('\\', '\\\\').replace('\t', '\\t').replace('\r', '\\r').replace('\n', '\\n'))
            elif isnum(v) or isinstance(v, bool):
                out.append('' if isnum(v) and v != v else dumps(v))
            else:
                raise JQError(f'{describe(v)} is not valid in a csv row')
        return (',' if fmt == 'csv' else '\t').join(out)
    raise JQError(f'{fmt} is not a valid format')


def regex_compile(value, pattern, flags=''):
    if not isinstance(value, str):
        raise JQError(f'{describe(value)} cannot be matched, as it is not a string')
    if not isinstance(pattern, str):
        raise JQError(f'{describe(pattern)} is not a string')
    if flags is None:
        flags = ''
    if not isinstance(flags, str):
        raise JQError(f'{describe(flags)} is not a string')
    invalid = ''.join(c for c in flags if c not in 'gimnpslx')
    if invalid:
        raise JQError(f'{flags} is not a valid modifier string')
    opts = 0
    if 'i' in flags:
        opts |= re.IGNORECASE
    if 'm' in flags or 'p' in flags:
        opts |= re.DOTALL
    if 's' in flags or 'p' in flags:
        opts &= ~re.MULTILINE
    if 'x' in flags:
        opts |= re.VERBOSE
    pattern = re.sub(r'\(\?<([a-zA-Z_][a-zA-Z_0-9]*)>', r'(?P<\1>', pattern)
    pattern = re.sub(r"\(\?'([a-zA-Z_][a-zA-Z_0-9]*)'", r'(?P<\1>', pattern)
    pattern = re.sub(r'\\k<([^>]+)>', r'(?P=\1)', pattern)
    try:
        return re.compile(pattern, opts)
    except re.error as exc:
        raise JQError('Regex failure: ' + str(exc)) from None


def regex_matches(value, pattern, flags=''):
    regex = regex_compile(value, pattern, flags)
    for match in regex.finditer(value):
        if 'n' in (flags or '') and match.start() == match.end():
            continue
        yield match
        # jq 1.7 advances one UTF-8 byte after a zero-width match. Interior
        # byte positions map to the next character offset in its JSON results.
        if match.start() == match.end() and match.end() < len(value):
            extra = len(value[match.end()].encode('utf-8')) - 1
            if extra:
                following = regex.match(value, match.end() + 1)
                if following is not None and following.start() == following.end():
                    for _ in range(extra):
                        yield following


def match_object(match):
    names = {v: k for k, v in match.re.groupindex.items()}
    captures = []
    for i in range(1, match.re.groups + 1):
        captures.append({'offset': -1, 'string': None, 'length': 0, 'name': names.get(i)} if match.start(i) < 0 else
                        {'offset': match.start(i), 'length': len(match.group(i)), 'string': match.group(i), 'name': names.get(i)})
    return {'offset': match.start(), 'length': match.end() - match.start(), 'string': match.group(), 'captures': captures}
