"""UTC date builtins following jq 1.7.1 on glibc in the C locale.

jq-1.7.1/src/builtin.c converts between numbers and an eight-element array
[year, month 0-11, day 1-31, hours, minutes, seconds, weekday 0-6 (Sunday=0),
day of year 0-365] and calls the C library's gmtime_r, timegm, strftime and
strptime. Those C routines are reimplemented here with integer calendar
arithmetic so results never depend on the process time zone or locale.
jq-1.7.1/src/builtin.jq defines the ISO aliases:

    def todateiso8601: strftime("%Y-%m-%dT%H:%M:%SZ");
    def fromdateiso8601: strptime("%Y-%m-%dT%H:%M:%SZ")|mktime;
    def todate: todateiso8601;
    def fromdate: fromdateiso8601;
"""
from __future__ import annotations

import math
import time

from .values import JQError, isnum

ISO8601 = '%Y-%m-%dT%H:%M:%SZ'
INT_MIN, INT_MAX = -2 ** 31, 2 ** 31 - 1
SPACE = ' \t\n\v\f\r'  # isspace() in the C locale
DIGITS = '0123456789'
DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']
MON_YDAY = [[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365],
            [0, 31, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335, 366]]
# glibc indexes its contiguous __mon_yday rows without bounds checks.
MON_YDAY_FLAT = MON_YDAY[0] + MON_YDAY[1]


def cdiv(a, b):
    """C integer division, truncating toward zero."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def cmod(a, b):
    return a - b * cdiv(a, b)


def isleap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_from_civil(year, month, day):
    """Days since 1970-01-01 in the proleptic Gregorian calendar (month 1-12)."""
    year -= month <= 2
    era = year // 400
    yoe = year - era * 400
    doy = (153 * (month - 3 if month > 2 else month + 9) + 2) // 5 + day - 1
    return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468


def civil_from_days(days):
    days += 719468
    era = days // 146097
    doe = days - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    month = mp + 3 if mp < 10 else mp - 9
    return yoe + era * 400 + (month <= 2), month, doy - (153 * mp + 2) // 5 + 1


def breakdown(secs):
    """gmtime_r: integer seconds to the eight fields, or None if tm_year overflows."""
    days, rem = divmod(secs, 86400)
    year, month, day = civil_from_days(days)
    if not INT_MIN <= year - 1900 <= INT_MAX:
        return None
    return [year, month - 1, day, rem // 3600, rem // 60 % 60, rem % 60,
            (days + 4) % 7, days - days_from_civil(year, 1, 1)]


def timegm(tm):
    """timegm: normalize year/month/day/h/m/s; weekday and yearday are ignored."""
    year, mon, mday, hour, minute, sec = tm[:6]
    year, mon = year + mon // 12, mon % 12
    t = (days_from_civil(year, mon + 1, 1) + mday - 1) * 86400 + hour * 3600 + minute * 60 + sec
    if not INT_MIN <= civil_from_days(t // 86400)[0] - 1900 <= INT_MAX:
        return -1
    return t


def c_int(d):
    """Store a double in an int tm field as x86-64 does (out of range -> INT_MIN)."""
    if math.isnan(d) or not INT_MIN - 1 < d < INT_MAX + 1:
        return INT_MIN
    return int(d)


def jv2tm(value):
    """jq 1.7.1 jv2tm: the first eight elements must all be numbers; later ones are ignored."""
    if not isinstance(value, list) or len(value) < 8 or not all(isnum(x) for x in value[:8]):
        return None
    return [c_int(x) for x in value[:8]]


def c_string(s):
    """jq hands strings to C as NUL-terminated buffers."""
    return s.split('\0', 1)[0]


# --- gmtime / mktime ------------------------------------------------------

def gmtime(value):
    if not isnum(value):
        raise JQError('gmtime() requires a number')
    fsecs = float(value)
    # time_t secs = fsecs truncates toward zero, but the fraction added back is
    # fsecs - floor(fsecs), so -1.5 becomes 23:59:59 plus 0.5 seconds.
    secs = int(fsecs) if math.isfinite(fsecs) and -2.0 ** 63 <= fsecs < 2.0 ** 63 else -2 ** 63
    tm = breakdown(secs)
    if tm is None:
        raise JQError('error converting number of seconds since epoch to datetime')
    frac = fsecs - math.floor(fsecs)
    if frac:
        tm[5] += frac
    return tm


def mktime(value):
    if not isinstance(value, list) or len(value) < 6:
        raise JQError('mktime requires array of 6 numbers')
    tm = jv2tm(value)
    if tm is None:
        raise JQError('mktime requires parsed datetime inputs')
    t = timegm(tm)
    # timegm's error value is also the valid time 1969-12-31T23:59:59Z, which
    # jq 1.7.1 therefore reports as an error too.
    if t == -1:
        raise JQError('invalid gmtime representation')
    return t


def now(value=None):
    return time.time()


# --- strftime -------------------------------------------------------------

def iso_week_days(yday, wday):
    """Days since the Monday starting the ISO week containing day 4 (glibc)."""
    return yday - cmod(yday - wday + 4 + 378, 7) + 3


def iso_week(year, yday, wday):
    days = iso_week_days(yday, wday)
    if days < 0:
        year -= 1
        days = iso_week_days(yday + 365 + isleap(year), wday)
    else:
        later = iso_week_days(yday - 365 - isleap(year), wday)
        if later >= 0:
            year, days = year + 1, later
    return year, cdiv(days, 7) + 1


# Conversions that glibc 2.41 accepts after E or O (the C locale has no eras or
# alternative digits); any other pairing is copied literally.
FORMAT_MODIFIERS = {'E': set('cCnpPrRstTuxXyYzZ%'), 'O': set('bBCdegGhHIjklmMnpPrRsStTuUVwWyzZ%')}
SUBFORMATS = {'c': '%a %b %e %H:%M:%S %Y', 'D': '%m/%d/%y', 'F': '%Y-%m-%d',
              'r': '%I:%M:%S %p', 'R': '%H:%M', 'T': '%H:%M:%S',
              'x': '%m/%d/%y', 'X': '%H:%M:%S'}


def format_tm(fmt, tm, limit=None):
    """glibc strftime in the C locale with flags _-0^#, widths and E/O modifiers.

    Widths beyond `limit` are capped: the result would not fit either way.
    """
    year, mon, mday, hour, minute, sec, wday, yday = tm
    out, i = [], 0
    while i < len(fmt):
        if fmt[i] != '%':
            out.append(fmt[i]); i += 1; continue
        start, i = i, i + 1
        pad, upper, swap = '', False, False
        while i < len(fmt) and fmt[i] in '_-0^#':
            if fmt[i] == '^':
                upper = True
            elif fmt[i] == '#':
                swap = True
            else:
                pad = fmt[i]
            i += 1
        width = 0
        while i < len(fmt) and fmt[i] in DIGITS:
            width = width * 10 + int(fmt[i]); i += 1
        if limit is not None:
            width = min(width, limit + 1)
        modifier = ''
        if i < len(fmt) and fmt[i] in 'EO':
            modifier = fmt[i]; i += 1

        def number(value, digits, spaces=False):
            mode = pad or ('_' if spaces else '0')
            sign, text = '-' if value < 0 else '', str(abs(value))
            if mode == '-':
                return (sign + text).rjust(width)
            digits = max(digits, width)
            if mode == '_':
                return (sign + text).rjust(digits)
            return sign + text.zfill(digits - len(sign))

        def string(text, swapped=None):
            if swap and swapped is not None:
                text = swapped(text)
            elif upper:
                text = text.upper()
            if width > len(text):
                text = text.rjust(width, '0' if pad == '0' else ' ')
            return text

        if i >= len(fmt):
            out.append(string(fmt[start:])); break
        conv, i = fmt[i], i + 1
        if modifier and conv not in FORMAT_MODIFIERS[modifier]:
            conv = '\0'
        hour12 = hour - 12 if hour > 12 else 12 if hour == 0 else hour
        if conv == '%':
            piece = string('%')
        elif conv in 'nt':
            piece = string('\n' if conv == 'n' else '\t')
        elif conv in 'aA':
            name = DAYS[wday] if 0 <= wday <= 6 else '?'
            piece = string(name[:3] if conv == 'a' else name, str.upper)
        elif conv in 'bBh':
            name = MONTHS[mon] if 0 <= mon <= 11 else '?'
            piece = string(name if conv == 'B' else name[:3], str.upper)
        elif conv in 'pP':
            # %P is lowercase even with ^, as glibc's to_lowcase wins.
            text = 'PM' if hour > 11 else 'AM'
            piece = string(text, str.lower)
            if conv == 'P':
                piece = piece.lower()
        elif conv in SUBFORMATS:
            piece = string(format_tm(SUBFORMATS[conv], tm))
        elif conv == 'C':
            piece = number(year // 100, 1)
        elif conv == 'd':
            piece = number(mday, 2)
        elif conv == 'e':
            piece = number(mday, 2, True)
        elif conv in 'gGV':
            iso_year, week = iso_week(year, yday, wday)
            piece = (number(week, 2) if conv == 'V' else number(iso_year, 1) if conv == 'G'
                     else number(iso_year % 100, 2))
        elif conv == 'H':
            piece = number(hour, 2)
        elif conv == 'I':
            piece = number(hour12, 2)
        elif conv == 'k':
            piece = number(hour, 2, True)
        elif conv == 'l':
            piece = number(hour12, 2, True)
        elif conv == 'j':
            piece = number(yday + 1, 3)
        elif conv == 'm':
            piece = number(mon + 1, 2)
        elif conv == 'M':
            piece = number(minute, 2)
        elif conv == 'S':
            piece = number(sec, 2)
        elif conv == 's':
            # glibc uses mktime (local time); jqclone's arrays are always UTC.
            piece = number(timegm(tm), 1)
        elif conv == 'u':
            piece = number(cmod(wday - 1 + 7, 7) + 1, 1)
        elif conv == 'w':
            piece = number(wday, 1)
        elif conv == 'U':
            piece = number(cdiv(yday - wday + 7, 7), 2)
        elif conv == 'W':
            piece = number(cdiv(yday - cmod(wday - 1 + 7, 7) + 7, 7), 2)
        elif conv == 'y':
            piece = number(year % 100, 2)
        elif conv == 'Y':
            piece = number(year, 1)
        elif conv == 'z':
            # The sign takes the field width; the four offset digits are padded too.
            piece = '+'.rjust(width, '0' if pad == '0' else ' ') + number(0, 4)
        elif conv == 'Z':
            piece = string('UTC', str.lower)
        else:
            # Unknown or unsupported conversions are copied, still honouring
            # the width and ^; glibc applies # first only for month names.
            piece = string(fmt[start:i], str.upper if fmt[i - 1] in 'bBh' else None)
        out.append(piece)
    return ''.join(out)


def strftime(value, fmt):
    if isnum(value):
        value = gmtime(value)
    elif not isinstance(value, list):
        raise JQError('strftime/1 requires parsed datetime inputs')
    if not isinstance(fmt, str):
        raise JQError('strftime/1 requires a string format')
    tm = jv2tm(value)
    if tm is None:
        raise JQError('strftime/1 requires parsed datetime inputs')
    fmt = c_string(fmt)
    # jq allocates strlen(fmt) + 100 bytes; strftime returns 0 when the result
    # and its terminator do not fit, which jq cannot tell from empty output.
    limit = len(fmt.encode('utf-8', 'surrogatepass')) + 100
    result = format_tm(fmt, tm, limit)
    size = len(result.encode('utf-8', 'surrogatepass'))
    if (size == 0 and fmt) or size + 1 > limit:
        raise JQError('strftime/1: unknown system failure')
    return result


# --- strptime -------------------------------------------------------------

class ParseState:
    def __init__(self):
        self.have_I = self.is_pm = False
        self.century = -1
        self.want_century = self.want_xday = False
        self.have_wday = self.have_yday = self.have_mon = self.have_mday = False
        self.have_uweek = self.have_wweek = False
        self.week_no = 0
        # glibc tracks whether locale-specific (E/O) or raw C conversions
        # were used: 'not' yet decided, 'loc' or 'raw'.
        self.decided = 'not'


def get_number(s, rp, low, high, digits):
    """glibc get_number: skip spaces, then read up to `digits` digits while they fit."""
    while rp < len(s) and s[rp] in SPACE:
        rp += 1
    if rp >= len(s) or s[rp] not in DIGITS:
        return None
    val = 0
    while True:
        val = val * 10 + int(s[rp]); rp += 1; digits -= 1
        if not (digits > 0 and val * 10 <= high and rp < len(s) and s[rp] in DIGITS):
            break
    return (val, rp) if low <= val <= high else None


def matches(s, rp, name):
    return s[rp:rp + len(name)].lower() == name.lower()


def match_name(s, rp, names):
    """Full or three-letter C-locale name, compared case-insensitively."""
    for index, name in enumerate(names):
        for candidate in (name, name[:3]):
            if matches(s, rp, candidate):
                return index, rp + len(candidate)
    return None


def match_weekday(s, rp, st):
    """glibc's longest weekday match, including its raw abbreviated-name slip.

    The raw comparison advances the scan position itself instead of its
    candidate pointer, so in raw mode an abbreviated name is recognised but
    not consumed, and later names are compared after it.
    """
    longest, found, decided = None, -1, st.decided
    for cnt, full in enumerate(DAYS):
        if st.decided != 'raw':
            for name in (full, full[:3]):
                if matches(s, rp, name) and (longest is None or rp + len(name) > longest):
                    longest, found = rp + len(name), cnt
        if st.decided != 'loc':
            if matches(s, rp, full) and (longest is None or rp + len(full) > longest):
                longest, found, decided = rp + len(full), cnt, 'raw'
            elif matches(s, rp, full[:3]):
                old, rp = rp, rp + 3
                if longest is None or old > longest:
                    longest, found, decided = old, cnt, 'raw'
    if longest is None:
        return None
    st.decided = decided
    return found, longest


def parse_tm(s, rp, fmt, tm, st):
    """glibc __strptime_internal in the C locale. Returns the end index or None."""
    fi = 0
    while fi < len(fmt):
        ch = fmt[fi]
        if ch in SPACE:
            # Format whitespace matches zero or more input whitespace characters.
            while rp < len(s) and s[rp] in SPACE:
                rp += 1
            fi += 1; continue
        if ch != '%':
            if rp >= len(s) or s[rp] != ch:
                return None
            rp, fi = rp + 1, fi + 1; continue
        fi += 1
        while fi < len(fmt) and fmt[fi] in '-_0^#':
            fi += 1
        while fi < len(fmt) and fmt[fi] in DIGITS:
            fi += 1
        modifier = ''
        if fi < len(fmt) and fmt[fi] in 'EO':
            modifier, fi = fmt[fi], fi + 1
            allowed = 'cCyYxX' if modifier == 'E' else 'bBhdeHImMSUVWwy'
            if fi >= len(fmt) or fmt[fi] not in allowed:
                return None
        if fi >= len(fmt):
            return None
        conv, fi = fmt[fi], fi + 1
        if modifier == 'O' and conv not in 'bBh':
            # No alternative digits: the first attempt decides 'loc' and
            # falls back to plain digits; later attempts fail.
            if st.decided == 'loc':
                return None
            if st.decided == 'not':
                st.decided = 'loc'
        elif modifier == 'E' and conv in 'CY':
            # No eras: fail if already 'loc', otherwise decide 'raw'.
            if st.decided == 'loc':
                return None
            st.decided = 'raw'
        elif modifier == 'E' and conv == 'y' and st.decided != 'raw':
            # glibc first reads an era year of up to four digits, then
            # (with no eras) reads a second two-digit year after it.
            found = get_number(s, rp, 0, 9999, 4)
            if found is None or st.decided == 'loc':
                return None
            tm[0], rp = found
            st.decided = 'raw'

        def number(low, high, digits):
            nonlocal rp
            found = get_number(s, rp, low, high, digits)
            if found is None:
                return None
            val, rp = found
            return val

        if conv == '%':
            if rp >= len(s) or s[rp] != '%':
                return None
            rp += 1
        elif conv in 'aA':
            found = match_weekday(s, rp, st)
            if found is None:
                return None
            tm[6], rp = found
            st.have_wday = True
        elif conv in 'bBh':
            found = match_name(s, rp, MONTHS)
            if found is None:
                return None
            tm[1], rp = found
            st.have_mon = st.want_xday = True
        elif conv in SUBFORMATS:
            rp = parse_tm(s, rp, SUBFORMATS[conv], tm, st)
            if rp is None:
                return None
            if conv in 'cDFx':
                st.want_xday = True
        elif conv == 'C':
            if (val := number(0, 99, 2)) is None:
                return None
            st.century, st.want_xday = val, True
        elif conv in 'de':
            if (val := number(1, 31, 2)) is None:
                return None
            tm[2] = val
            st.have_mday = st.want_xday = True
        elif conv in 'kH':
            if (val := number(0, 23, 2)) is None:
                return None
            tm[3], st.have_I = val, False
        elif conv in 'lI':
            if (val := number(1, 12, 2)) is None:
                return None
            tm[3], st.have_I = val % 12, True
        elif conv == 'j':
            if (val := number(1, 366, 3)) is None:
                return None
            tm[7], st.have_yday = val - 1, True
        elif conv == 'm':
            if (val := number(1, 12, 2)) is None:
                return None
            tm[1] = val - 1
            st.have_mon = st.want_xday = True
        elif conv == 'M':
            if (val := number(0, 59, 2)) is None:
                return None
            tm[4] = val
        elif conv in 'nt':
            while rp < len(s) and s[rp] in SPACE:
                rp += 1
        elif conv == 'p':
            word = s[rp:rp + 2].upper()
            if word not in ('AM', 'PM'):
                return None
            st.is_pm, rp = word == 'PM', rp + 2
        elif conv == 's':
            if rp >= len(s) or s[rp] not in DIGITS:
                return None
            end = rp
            while end < len(s) and s[end] in DIGITS:
                end += 1
            # glibc converts with localtime_r; jqclone always uses UTC.
            fields = breakdown(int(s[rp:end])) if end - rp <= 19 else None
            if fields is None:
                return None
            tm[:] = [fields[0] - 1900] + fields[1:]
            rp = end
        elif conv == 'S':
            if (val := number(0, 61, 2)) is None:
                return None
            tm[5] = val
        elif conv == 'u':
            if (val := number(1, 7, 1)) is None:
                return None
            tm[6], st.have_wday = val % 7, True
        elif conv == 'w':
            if (val := number(0, 6, 1)) is None:
                return None
            tm[6], st.have_wday = val, True
        elif conv == 'g':
            if number(0, 99, 2) is None:
                return None
        elif conv == 'G':
            if rp >= len(s) or s[rp] not in DIGITS:
                return None
            while rp < len(s) and s[rp] in DIGITS:
                rp += 1
        elif conv in 'UWV':
            if (val := number(0, 53, 2)) is None:
                return None
            if conv != 'V':
                st.week_no = val
                # The other week flag is kept; %U wins when both were seen.
                if conv == 'U':
                    st.have_uweek = True
                else:
                    st.have_wweek = True
        elif conv == 'y':
            if (val := number(0, 99, 2)) is None:
                return None
            tm[0] = val if val >= 69 else val + 100
            # glibc's %Oy does not combine with %C.
            st.want_century, st.want_xday = modifier != 'O', True
        elif conv == 'Y':
            if (val := number(0, 9999, 4)) is None:
                return None
            tm[0] = val - 1900
            st.want_century, st.want_xday = False, True
        elif conv == 'Z':
            # Read a zone name without converting it.
            while rp < len(s) and s[rp] in SPACE:
                rp += 1
            while rp < len(s) and s[rp] not in SPACE:
                rp += 1
        elif conv == 'z':
            # Z, +hh, +hhmm or +hh:mm. The offset is validated but jq does not
            # expose it, so the broken-down time is unchanged.
            while rp < len(s) and s[rp] in SPACE:
                rp += 1
            if rp < len(s) and s[rp] == 'Z':
                rp += 1; continue
            if rp >= len(s) or s[rp] not in '+-':
                return None
            rp += 1
            val = n = 0
            while n < 4 and rp < len(s) and s[rp] in DIGITS:
                val, rp, n = val * 10 + int(s[rp]), rp + 1, n + 1
                if n == 2 and s[rp:rp + 1] == ':' and s[rp + 1:rp + 2] in tuple(DIGITS):
                    rp += 1
            if n not in (2, 4) or (n == 4 and val % 100 >= 60):
                return None
        else:
            return None
    return rp


def month_of_yday(tm):
    leap = isleap(1900 + tm[0])
    t_mon = 0
    while 13 * leap + t_mon < 26 and MON_YDAY_FLAT[13 * leap + t_mon] <= tm[7]:
        t_mon += 1
    return t_mon, leap


def month_start(leap, t_mon):
    # glibc reads before the table for a negative yearday; observed as 0.
    return mon_yday(leap, t_mon - 1)


def mon_yday(leap, mon):
    index = 13 * leap + mon
    return MON_YDAY_FLAT[index] if 0 <= index < 26 else 0


def day_of_the_week(tm):
    """glibc's linear weekday formula, including its C integer division."""
    corr_year = 1900 + tm[0] - (tm[1] < 2)
    quad = cdiv(corr_year, 4)
    wday = (-473 + 365 * (tm[0] - 70) + quad - cdiv(quad, 25) + (cmod(quad, 25) < 0)
            + cdiv(cdiv(quad, 25), 4) + mon_yday(0, tm[1]) + tm[2] - 1)
    tm[6] = wday % 7


def day_of_the_year(tm):
    tm[7] = mon_yday(isleap(1900 + tm[0]), tm[1]) + tm[2] - 1


def finish(tm, st):
    """The calendar completion glibc strptime performs after a successful match."""
    if st.have_I and st.is_pm:
        tm[3] += 12
    if st.century != -1:
        tm[0] = cmod(tm[0], 100) + (st.century - 19) * 100 if st.want_century else (st.century - 19) * 100
    if st.want_xday and not st.have_wday:
        if not (st.have_mon and st.have_mday) and st.have_yday:
            t_mon, leap = month_of_yday(tm)
            if not st.have_mon:
                tm[1] = t_mon - 1
            if not st.have_mday:
                tm[2] = tm[7] - month_start(leap, t_mon) + 1
            st.have_mon = st.have_mday = True
        if tm[0] >= -1900:
            day_of_the_week(tm)
    if st.want_xday and not st.have_yday:
        day_of_the_year(tm)
    if (st.have_uweek or st.have_wweek) and st.have_wday:
        save_wday, save_mday, save_mon = tm[6], tm[2], tm[1]
        w_offset = 0 if st.have_uweek else 1
        tm[2], tm[1] = 1, 0
        day_of_the_week(tm)
        if st.have_mday:
            tm[2] = save_mday
        if st.have_mon:
            tm[1] = save_mon
        if not st.have_yday:
            tm[7] = ((7 - (tm[6] - w_offset)) % 7 + (st.week_no - 1) * 7
                     + (save_wday - w_offset + 7) % 7)
        if not st.have_mday or not st.have_mon:
            t_mon, leap = month_of_yday(tm)
            if not st.have_mon:
                tm[1] = t_mon - 1
            if not st.have_mday:
                tm[2] = tm[7] - month_start(leap, t_mon) + 1
        tm[6] = save_wday


def jq_wday(tm):
    """jq's set_tm_wday fallback for C libraries that leave tm_wday unset."""
    century = cdiv(1900 + tm[0], 100)
    year = cmod(1900 + tm[0], 100) - (tm[1] < 2)
    mon = tm[1] - 1
    if mon < 1:
        mon += 12
    wday = cmod(tm[2] + math.floor(2.6 * mon - 0.2) + year + math.floor(year / 4.0)
                + math.floor(century / 4.0) - 2 * century, 7)
    return wday + 7 if wday < 0 else wday


def jq_yday(tm):
    """jq's set_tm_yday fallback."""
    year = 1900 + tm[0]
    leap_day = int(tm[1] > 1 and isleap(year))
    mon = abs(tm[1])
    if mon > 11:
        mon %= 12
    return MON_YDAY[0][mon] + leap_day + tm[2] - 1


def strptime(value, fmt):
    if not isinstance(value, str) or not isinstance(fmt, str):
        raise JQError('strptime/1 requires string inputs and arguments')
    value, fmt = c_string(value), c_string(fmt)
    # jq zeroes struct tm and marks weekday and yearday with sentinels.
    tm, st = [0, 0, 0, 0, 0, 0, 8, 367], ParseState()
    end = parse_tm(value, 0, fmt, tm, st)
    if end is None or (end < len(value) and value[end] not in SPACE):
        raise JQError(f'date "{value}" does not match format "{fmt}"')
    finish(tm, st)
    if tm[6] == 8 and 1 <= tm[2] <= 31:
        tm[6] = jq_wday(tm)
    if tm[7] == 367 and 1 <= tm[2] <= 31:
        tm[7] = jq_yday(tm)
    result = [tm[0] + 1900] + tm[1:]
    if end < len(value):
        # Trailing text that starts with whitespace is returned, not rejected.
        result.append(value[end:])
    return result


# --- jq-defined aliases ---------------------------------------------------

def todateiso8601(value):
    return strftime(value, ISO8601)


def fromdateiso8601(value):
    return mktime(strptime(value, ISO8601))


FUNCTIONS = {
    'todate': todateiso8601, 'todateiso8601': todateiso8601,
    'fromdate': fromdateiso8601, 'fromdateiso8601': fromdateiso8601,
    'now': now, 'gmtime': gmtime, 'mktime': mktime,
    'strftime': strftime, 'strptime': strptime,
}
