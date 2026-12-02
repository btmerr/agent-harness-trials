"""Fixed expectations for jq 1.7.1's UTC date builtins.

Expected values come from jq-1.7.1/src/builtin.jq (todate, fromdate and the
ISO aliases), the native gmtime/mktime/strftime/strptime code in
jq-1.7.1/src/builtin.c, the jq manual's examples, and glibc's documented C
locale formats. Epoch values were worked out from calendar arithmetic (for
example 2015-03-05T00:00:00Z = 1425513600), never by calling jqclone or jq.
"""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from jqclone import dates
from jqclone.cli import main
from jqclone.runtime import run
from jqclone.values import CompileError, JQError

ROOT = Path(__file__).resolve().parents[2]
ISO = '%Y-%m-%dT%H:%M:%SZ'
NO_MATCH = 'date "{}" does not match format "%Y-%m-%dT%H:%M:%SZ"'
# 1700000000 is Tuesday 2023-11-14T22:13:20Z, day 318 of the year.
TUE_2023 = [2023, 10, 14, 22, 13, 20, 2, 317]
# 1425599507 is the jq manual's Thursday 2015-03-05T23:51:47Z.
THU_2015 = [2015, 2, 5, 23, 51, 47, 4, 63]


class DateCase(unittest.TestCase):
    def check(self, program, expected, value=None):
        self.assertEqual(list(run(program, value)), expected)

    def error(self, program, message, value=None):
        with self.assertRaises(JQError) as caught:
            list(run(program, value))
        self.assertEqual(str(caught.exception), message)


class ISOTests(DateCase):
    def test_requested_timestamp_and_aliases(self):
        for name in ('todate', 'todateiso8601'):
            self.check(name, ['2023-11-14T22:13:20Z'], 1700000000)
        for name in ('fromdate', 'fromdateiso8601'):
            self.check(name, [1700000000], '2023-11-14T22:13:20Z')
        self.check('todate == todateiso8601 and (todate | fromdate) == .', [True], 1700000000)

    def test_aliases_compose_like_builtin_jq(self):
        # todateiso8601 is strftime(ISO); fromdateiso8601 is strptime(ISO)|mktime.
        self.check('[todate, strftime("%Y-%m-%dT%H:%M:%SZ")]',
                   [['2015-03-05T23:51:47Z', '2015-03-05T23:51:47Z']], 1425599507)
        self.check('[fromdate, (strptime("%Y-%m-%dT%H:%M:%SZ") | mktime)]',
                   [[1425599507, 1425599507]], '2015-03-05T23:51:47Z')
        # Arrays are formatted directly, as strftime accepts them.
        self.check('todate', ['2015-03-05T23:51:47Z'], THU_2015)

    def test_epoch_and_pre_epoch(self):
        for seconds, text in [(0, '1970-01-01T00:00:00Z'), (-86400, '1969-12-31T00:00:00Z'),
                              (-2208988800, '1900-01-01T00:00:00Z'),
                              (-62135596800, '1-01-01T00:00:00Z'),
                              (253402300799, '9999-12-31T23:59:59Z')]:
            with self.subTest(seconds=seconds):
                self.check('todate', [text], seconds)
        self.check('fromdate', [0], '1970-01-01T00:00:00Z')
        self.check('fromdate', [-86400], '1969-12-31T00:00:00Z')
        self.check('fromdate', [-2208988800], '1900-01-01T00:00:00Z')
        self.check('fromdate', [-62135596800], '0001-01-01T00:00:00Z')

    def test_leap_year_boundaries(self):
        self.check('fromdate', [951782400], '2000-02-29T00:00:00Z')
        self.check('fromdate', [951868800], '2000-03-01T00:00:00Z')
        self.check('fromdate', [1735689599], '2024-12-31T23:59:59Z')
        self.check('todate', ['2024-12-31T23:59:59Z'], 1735689599)
        self.check('todate', ['2000-02-29T00:00:00Z'], 951782400)
        # strptime only range-checks the day (1-31); mktime normalizes it, so
        # 1900-02-29 and 2023-02-31 become March dates.
        self.check('fromdate', [-2203891200], '1900-02-29T00:00:00Z')
        self.check('fromdate', [1677801600], '2023-02-31T00:00:00Z')
        # A leap second rolls into the next day.
        self.check('fromdate', [1483228800], '2016-12-31T23:59:60Z')

    def test_fractional_timestamps(self):
        # strftime truncates through gmtime: the seconds field is cut to an int.
        self.check('todate', ['2015-03-05T23:51:47Z'], 1425599507.9)
        self.check('todate', ['1970-01-01T00:00:00Z'], 0.999)
        # gmtime truncates toward zero, so -0.5 is still 00:00:00 and -1.5 23:59:59.
        self.check('todate', ['1970-01-01T00:00:00Z'], -0.5)
        self.check('todate', ['1969-12-31T23:59:59Z'], -1.5)

    def test_accepted_spellings(self):
        # glibc numbers take 1-N digits and skip leading whitespace.
        self.check('fromdate', [1425517323], '2015-3-5T1:2:3Z')
        self.check('fromdate', [1425599507], ' 2015-03-05T23:51:47Z')
        # Trailing text that starts with whitespace is kept by strptime and
        # ignored by mktime.
        self.check('fromdate', [1425599507], '2015-03-05T23:51:47Z\n')
        self.check('fromdate', [1425599507], '2015-03-05T23:51:47Z tail')

    def test_unsupported_iso_spellings(self):
        for text in ['2015-03-05T23:51:47.123Z', '2015-03-05T23:51:47+00:00',
                     '2015-03-05T23:51:47', '2015-03-05 23:51:47Z', '2015-03-05t23:51:47Z',
                     '2015-03-05T23:51:47z', '2015-03-05', '20150305T235147Z',
                     '2015-03-05T23:51Z', '+2015-03-05T23:51:47Z', '2015-13-05T00:00:00Z',
                     '2015-00-05T00:00:00Z', '2015-03-32T00:00:00Z', '2015-03-00T00:00:00Z',
                     '2015-03-05T24:00:00Z', '2015-03-05T23:60:00Z', '2015-03-05T23:59:62Z',
                     '10000-01-01T00:00:00Z', '2015-03-05T23:51:47Zx', '']:
            with self.subTest(text=text):
                self.error('fromdate', NO_MATCH.format(text), text)
                self.error('fromdateiso8601', NO_MATCH.format(text), text)

    def test_type_errors(self):
        for value in [None, 0, [], {}]:
            with self.subTest(value=value):
                self.error('fromdate', 'strptime/1 requires string inputs and arguments', value)
        for value in [None, '2015-03-05T23:51:47Z', {}, True]:
            with self.subTest(value=value):
                self.error('todate', 'strftime/1 requires parsed datetime inputs', value)
        self.error('todate', 'error converting number of seconds since epoch to datetime', 1e20)

    def test_timegm_error_value(self):
        # timegm returns -1 for 1969-12-31T23:59:59Z, which jq 1.7.1 reports.
        self.error('fromdate', 'invalid gmtime representation', '1969-12-31T23:59:59Z')
        self.check('fromdate', [-2], '1969-12-31T23:59:58Z')


class BrokenDownTests(DateCase):
    def test_gmtime_fields(self):
        self.check('gmtime', [TUE_2023], 1700000000)
        self.check('gmtime', [THU_2015], 1425599507)
        # [year, month 0-11, day, hour, minute, second, weekday Sunday=0, yearday 0-365]
        self.check('gmtime', [[1970, 0, 1, 0, 0, 0, 4, 0]], 0)
        self.check('gmtime', [[1969, 11, 31, 0, 0, 0, 3, 364]], -86400)
        self.check('gmtime', [[2000, 1, 29, 0, 0, 0, 2, 59]], 951782400)
        self.check('gmtime', [[2024, 11, 31, 23, 59, 59, 2, 365]], 1735689599)
        self.check('gmtime', [[2023, 11, 31, 0, 0, 0, 0, 364]], 1703980800)
        self.check('gmtime', [[1900, 0, 1, 0, 0, 0, 1, 0]], -2208988800)

    def test_each_field_independently(self):
        # 2023-11-14T22:13:20Z: one assertion per array element.
        for index, expected in enumerate(TUE_2023):
            with self.subTest(index=index):
                self.check(f'gmtime | .[{index}]', [expected], 1700000000)
        self.check('gmtime | length', [8], 1700000000)

    def test_gmtime_fractional_seconds(self):
        # Only the seconds field carries the fraction.
        self.check('gmtime', [[2015, 2, 5, 23, 51, 47.90000009536743, 4, 63]], 1425599507.9)
        self.check('gmtime', [[1970, 0, 1, 0, 0, 0.25, 4, 0]], 0.25)
        # Negative inputs truncate toward zero and then add x - floor(x).
        self.check('gmtime', [[1970, 0, 1, 0, 0, 0.5, 4, 0]], -0.5)
        self.check('gmtime', [[1969, 11, 31, 23, 59, 59.5, 3, 364]], -1.5)

    def test_gmtime_errors(self):
        for value in [None, '0', [0], {}]:
            with self.subTest(value=value):
                self.error('gmtime', 'gmtime() requires a number', value)
        for program in ['1e20', 'infinite', '-infinite', 'nan']:
            with self.subTest(program=program):
                self.error(program + ' | gmtime',
                           'error converting number of seconds since epoch to datetime')

    def test_mktime_values_and_extra_fields(self):
        self.check('mktime', [1700000000], TUE_2023)
        self.check('mktime', [1425599507], THU_2015)
        # Weekday and yearday are ignored; elements after the eighth too.
        self.check('mktime', [1425599507], [2015, 2, 5, 23, 51, 47, 0, 0])
        self.check('mktime', [1425599507], [2015, 2, 5, 23, 51, 47, 9, -5, 'rest', None])
        self.check('mktime', [0], [1970, 0, 1, 0, 0, 0, 4, 0])
        self.check('mktime', [-86400], [1969, 11, 31, 0, 0, 0, 3, 364])

    def test_mktime_normalization(self):
        self.check('mktime', [1456790400], [2015, 14, 1, 0, 0, 0, 0, 0])
        self.check('mktime', [1419984000], [2015, 0, 0, 0, 0, 0, 0, 0])
        self.check('mktime', [-2678400], [1970, -1, 1, 0, 0, 0, 0, 0])
        self.check('mktime', [951782400], [2000, 0, 60, 0, 0, 0, 0, 0])
        self.check('mktime', [93721], [1970, 0, 1, 25, 61, 61, 0, 0])
        self.check('mktime', [-2], [1970, 0, 1, 0, 0, -2, 0, 0])
        self.error('mktime', 'invalid gmtime representation', [1970, 0, 1, 0, 0, -1, 0, 0])

    def test_mktime_truncates_fractions(self):
        self.check('mktime', [1], [1970, 0, 1, 0, 0, 1.9, 4, 0])
        self.check('mktime', [-2], [1970, 0, 1, 0, 0, -2.9, 4, 0])
        self.check('mktime', [86400], [1970, 0, 2.99, 0, 0, 0, 4, 0])
        self.check('mktime', [1425599507], [2015.7, 2.2, 5, 23, 51, 47.9, 4, 63])

    def test_mktime_validation(self):
        for value in [None, 0, 'x', {}, [], [2015, 2, 5, 23, 51]]:
            with self.subTest(value=value):
                self.error('mktime', 'mktime requires array of 6 numbers', value)
        # jq 1.7.1 reads all eight fields, so six or seven elements are not enough.
        for value in [[2015, 2, 5, 23, 51, 47], [2015, 2, 5, 23, 51, 47, 4],
                      [2015, 2, 5, 23, 51, '47', 4, 63], [2015, 2, 5, 23, 51, 47, None, 63],
                      [2015, 2, 5, 23, 51, 47, 4, False], ['2015', 2, 5, 23, 51, 47, 4, 63]]:
            with self.subTest(value=value):
                self.error('mktime', 'mktime requires parsed datetime inputs', value)

    def test_round_trips(self):
        for seconds in [0, 1700000000, -86400, 951782400, 1735689599, -2208988800, 4102444800]:
            with self.subTest(seconds=seconds):
                self.check('gmtime | mktime', [seconds], seconds)
                self.check('todate | fromdate', [seconds], seconds)
        self.check('strptime("%Y-%m-%dT%H:%M:%SZ") | todate', ['2023-11-14T22:13:20Z'],
                   '2023-11-14T22:13:20Z')
        self.check('gmtime | todate', ['2015-03-05T23:51:47Z'], 1425599507.9)
        self.check('gmtime | mktime', [1425599507], 1425599507.9)


class FormatTests(DateCase):
    def test_manual_examples(self):
        self.check('strftime("%Y-%m-%dT%H:%M:%SZ")', ['2015-03-05T23:51:47Z'], 1425599507)
        self.check('strftime("%A, %B %d, %Y")', ['Thursday, March 05, 2015'], 1425599507)
        self.check('strftime("%Y-%m-%dT%H:%M:%SZ")', ['2015-03-05T23:51:47Z'], THU_2015)

    def test_directives(self):
        expected = {
            '%a': 'Tue', '%A': 'Tuesday', '%b': 'Nov', '%B': 'November', '%h': 'Nov',
            '%c': 'Tue Nov 14 22:13:20 2023', '%C': '20', '%d': '14', '%D': '11/14/23',
            '%e': '14', '%F': '2023-11-14', '%g': '23', '%G': '2023', '%H': '22', '%I': '10',
            '%j': '318', '%k': '22', '%l': '10', '%m': '11', '%M': '13', '%n': '\n',
            '%p': 'PM', '%P': 'pm', '%r': '10:13:20 PM', '%R': '22:13', '%s': '1700000000',
            '%S': '20', '%t': '\t', '%T': '22:13:20', '%u': '2', '%U': '46', '%V': '46',
            '%w': '2', '%W': '46', '%x': '11/14/23', '%X': '22:13:20', '%y': '23',
            '%Y': '2023', '%z': '+0000', '%Z': 'UTC', '%%': '%',
        }
        for directive, text in expected.items():
            with self.subTest(directive=directive):
                self.assertEqual(list(run('strftime($f)', 1700000000, {'f': directive})), [text])
                self.assertEqual(list(run('strftime($f)', TUE_2023, {'f': directive})), [text])

    def test_padding_weekday_and_week_numbers(self):
        # Thursday 1970-01-01: day 1, before the first Sunday and Monday, ISO week 1.
        self.check('strftime("%a %j %U %W %V %G %u %w|%e|%k|%l|%I %p")',
                   ['Thu 001 00 00 01 1970 4 4| 1| 0|12|12 AM'], 0)
        # Sunday 2023-01-01 is in %U week 1 but ISO week 52 of 2022.
        self.check('strftime("%U %W %V %G %g %u %w")', ['01 00 52 2022 22 7 0'], 1672531200)
        # Friday 2021-01-01 is in ISO week 53 of 2020.
        self.check('strftime("%V %G")', ['53 2020'], 1609459200)
        # Monday 2024-12-30 starts ISO week 1 of 2025.
        self.check('strftime("%V %G %j")', ['01 2025 365'], 1735516800)
        self.check('strftime("%I:%M %p")', ['12:00 PM'], 43200)
        self.check('strftime("%l %p")', ['11 PM'], 82800)

    def test_flags_widths_and_literals(self):
        self.check('strftime("%-d|%_m|%5Y|%-j|%^a|%#b|%#p|%^B")',
                   ['1| 1|01970|1|THU|JAN|am|JANUARY'], 0)
        self.check('strftime("%Q|%|%5%")', ['%Q|%|    %'], 0)
        self.check('strftime("%Ey %Od %EC")', ['70 01 19'], 0)
        self.check('strftime("[%Y]%")', ['[1970]%'], 0)
        self.check('strftime("plain text é")', ['plain text é'], 0)
        self.check('strftime("")', [''], 0)

    def test_array_fields_used_as_given(self):
        # The weekday is not recomputed: 2024-01-01 is a Monday.
        self.check('strftime("%F %A")', ['2024-01-01 Sunday'], [2024, 0, 1, 0, 0, 0, 0, 0])
        self.check('strftime("%a %b")', ['? ?'], [2024, 12, 1, 0, 0, 0, 7, 0])
        self.check('strftime("%S")', ['59'], [1970, 0, 1, 0, 0, 59.9, 4, 0])
        self.check('strftime("%H:%M:%S")', ['25:61:61'], [1970, 0, 1, 25, 61, 61, 4, 0])
        self.check('strftime("%F")', ['2015-03-05'], THU_2015 + ['rest'])
        self.check('strftime("%Y|%C|%y")', ['999|9|99'], [999, 0, 1, 0, 0, 0, 0, 0])
        self.check('strftime("%Y|%C|%y")', ['-1|-1|99'], [-1, 0, 1, 0, 0, 0, 0, 0])

    def test_output_buffer_limit(self):
        # jq gives strftime strlen(format) + 100 bytes.
        self.check('strftime("%c%c%c%c") | length', [96], 0)
        self.error('strftime("%c%c%c%c%c")', 'strftime/1: unknown system failure', 0)
        self.error('strftime("%999Y")', 'strftime/1: unknown system failure', 0)

    def test_errors(self):
        for value in [None, '1700000000', {}, True]:
            with self.subTest(value=value):
                self.error('strftime("%Y")', 'strftime/1 requires parsed datetime inputs', value)
        for value in [[], [2015, 2, 5, 23, 51, 47], [2015, 2, 5, 23, 51, 47, 4, '63'],
                      [None, 2, 5, 23, 51, 47, 4, 63]]:
            with self.subTest(value=value):
                self.error('strftime("%Y")', 'strftime/1 requires parsed datetime inputs', value)
        for fmt in ['1', 'null', '[]']:
            with self.subTest(fmt=fmt):
                self.error(f'strftime({fmt})', 'strftime/1 requires a string format', 0)
                self.error(f'strftime({fmt})', 'strftime/1 requires a string format', THU_2015)
        self.error('strftime(1)', 'strftime/1 requires parsed datetime inputs', 'x')
        self.error('strftime("%Y")', 'error converting number of seconds since epoch to datetime', 1e20)


class ParseTests(DateCase):
    def test_manual_example_and_iso(self):
        self.check('strptime("%Y-%m-%dT%H:%M:%SZ")', [THU_2015], '2015-03-05T23:51:47Z')
        self.check('strptime("%Y-%m-%dT%H:%M:%SZ")', [TUE_2023], '2023-11-14T22:13:20Z')
        self.check('strptime("%Y-%m-%dT%H:%M:%SZ")', [[2000, 1, 29, 0, 0, 0, 2, 59]],
                   '2000-02-29T00:00:00Z')
        # An out-of-month day keeps its fields; weekday and yearday run on.
        self.check('strptime("%Y-%m-%dT%H:%M:%SZ")', [[1900, 1, 29, 0, 0, 0, 4, 59]],
                   '1900-02-29T00:00:00Z')

    def test_calendar_directives(self):
        self.check('strptime("%d")', [[1900, 0, 15, 0, 0, 0, 1, 14]], '15')
        self.check('strptime("%e %b %Y")', [[2024, 1, 29, 0, 0, 0, 4, 59]], ' 29 feb 2024')
        self.check('strptime("%B %d, %Y")', [[2015, 2, 5, 0, 0, 0, 4, 63]], 'MARCH 05, 2015')
        self.check('strptime("%F")', [[2023, 10, 14, 0, 0, 0, 2, 317]], '2023-11-14')
        self.check('strptime("%D")', [[1969, 6, 20, 0, 0, 0, 0, 200]], '07/20/69')
        self.check('strptime("%D")', [[2068, 6, 20, 0, 0, 0, 5, 201]], '07/20/68')
        self.check('strptime("%C%y")', [[2105, 0, 0, 0, 0, 0, 3, -1]], '2105')
        # A yearday sets month and day when they are missing.
        self.check('strptime("%j %Y")', [[2024, 1, 29, 0, 0, 0, 4, 59]], '060 2024')
        self.check('strptime("%c")', [TUE_2023], 'Tue Nov 14 22:13:20 2023')

    def test_weekday_and_week_directives(self):
        # A parsed weekday is kept, even when it disagrees with the date.
        self.check('strptime("%a, %d %b %Y")', [[2015, 2, 5, 0, 0, 0, 1, 63]], 'Mon, 05 Mar 2015')
        self.check('strptime("%A %Y-%m-%d")', [[2015, 2, 5, 0, 0, 0, 4, 63]], 'thursday 2015-03-05')
        self.check('strptime("%u")', [[1900, 0, 0, 0, 0, 0, 0, 367]], '7')
        self.check('strptime("%w")', [[1900, 0, 0, 0, 0, 0, 6, 367]], '6')
        # Week number plus weekday determines the date.
        self.check('strptime("%Y %U %a")', [[2023, 10, 14, 0, 0, 0, 2, 317]], '2023 46 Tue')
        self.check('strptime("%Y %W %a")', [[2023, 10, 14, 0, 0, 0, 2, 317]], '2023 46 Tue')
        # %V, %G and %g are read but do not change the result.
        self.check('strptime("%G-W%V-%u")', [[1900, 0, 0, 0, 0, 0, 2, 367]], '2023-W46-2')

    def test_clock_directives(self):
        # Without a date jq keeps its weekday and yearday sentinels (8 and 367).
        self.check('strptime("%H:%M")', [[1900, 0, 0, 10, 15, 0, 8, 367]], '10:15')
        self.check('strptime("%T")', [[1900, 0, 0, 23, 59, 60, 8, 367]], '23:59:60')
        self.check('strptime("%I:%M %p")', [[1900, 0, 0, 23, 30, 0, 8, 367]], '11:30 PM')
        self.check('strptime("%I:%M %p")', [[1900, 0, 0, 0, 0, 0, 8, 367]], '12:00 am')
        self.check('strptime("%r")', [[1900, 0, 0, 12, 5, 9, 8, 367]], '12:05:09 PM')
        self.check('strptime("%R")', [[1900, 0, 0, 7, 8, 0, 8, 367]], '07:08')
        self.check('strptime("%k|%l")', [[1900, 0, 0, 7, 0, 0, 8, 367]], ' 5| 7')
        self.check('strptime("%s")', [TUE_2023], '1700000000')
        self.check('strptime("%s")', [[1970, 0, 1, 0, 0, 0, 4, 0]], '0')

    def test_timezone_directives(self):
        for text in ['Z', '+05', '-0800', '+05:30', ' +0000']:
            with self.subTest(text=text):
                self.check('strptime("%H %z")', [[1900, 0, 0, 10, 0, 0, 8, 367]], '10 ' + text)
        for text in ['+5', '+05:3', '0000', '+0560', 'UTC']:
            with self.subTest(text=text):
                self.error('strptime("%H %z")', f'date "10 {text}" does not match format "%H %z"',
                           '10 ' + text)
        self.check('strptime("%H %Z")', [[1900, 0, 0, 10, 0, 0, 8, 367]], '10 UTC')
        self.check('strptime("%H %Z %M")', [[1900, 0, 0, 10, 30, 0, 8, 367]], '10 EST 30')
        self.check('strptime("%Y-%m-%dT%H:%M:%S%z") | mktime', [1425599507], '2015-03-05T23:51:47+0100')

    def test_whitespace_and_percent(self):
        self.check('strptime(" %Y")', [[2015, 0, 0, 0, 0, 0, 3, -1]], '2015')
        self.check('strptime("%Y %m")', [[2015, 2, 0, 0, 0, 0, 6, 58]], '2015\t\n 3')
        self.check('strptime("%Y%n%m%t%d")', [[2015, 2, 5, 0, 0, 0, 4, 63]], '2015  3 5')
        self.check('strptime("%Y%n%m")', [[2015, 2, 0, 0, 0, 0, 6, 58]], '20153')
        self.check('strptime("%H%%")', [[1900, 0, 0, 12, 0, 0, 8, 367]], '12%')
        self.error('strptime("%H%%")', 'date "12" does not match format "%H%%"', '12')

    def test_trailing_text_and_partial_input(self):
        # Remaining text is appended as a ninth element when it starts with
        # whitespace; any other remainder is an error.
        self.check('strptime("%H:%M")', [[1900, 0, 0, 10, 15, 0, 8, 367, ' extra']], '10:15 extra')
        self.check('strptime("%H:%M")', [[1900, 0, 0, 10, 15, 0, 8, 367, '\n']], '10:15\n')
        # Without month and day, %Y alone describes 2014-12-31 (a Wednesday).
        self.check('strptime("%Y")', [[2015, 0, 0, 0, 0, 0, 3, -1, ' 9']], '2015 9')
        self.error('strptime("%H:%M")', 'date "10:15x" does not match format "%H:%M"', '10:15x')
        self.error('strptime("%Y")', 'date "20159" does not match format "%Y"', '20159')
        self.error('strptime("%Y-%m-%dT%H:%M:%SZ")',
                   'date "2015-03" does not match format "%Y-%m-%dT%H:%M:%SZ"', '2015-03')
        self.check('strptime("")', [[1900, 0, 0, 0, 0, 0, 8, 367]], '')
        self.check('strptime("")', [[1900, 0, 0, 0, 0, 0, 8, 367, ' x']], ' x')
        self.error('strptime("")', 'date "x" does not match format ""', 'x')

    def test_incomplete_and_unknown_formats(self):
        for fmt in ['%', '%Y-%', '%E', '%O', '%Q', '%Ez', '%Ey', '%5']:
            with self.subTest(fmt=fmt):
                with self.assertRaises(JQError) as caught:
                    list(run('strptime($f)', '2015', {'f': fmt}))
                self.assertEqual(str(caught.exception), f'date "2015" does not match format "{fmt}"')

    def test_type_errors(self):
        for value, fmt in [(None, '"%Y"'), (2015, '"%Y"'), (['2015'], '"%Y"'),
                           ('2015', '1'), ('2015', 'null')]:
            with self.subTest(value=value, fmt=fmt):
                self.error(f'strptime({fmt})', 'strptime/1 requires string inputs and arguments', value)


class ClockTests(DateCase):
    def test_now_reads_clock_each_time(self):
        with mock.patch('jqclone.dates.time.time', side_effect=[1700000000.25, 1700000001.5]) as clock:
            self.check('[now, now]', [[1700000000.25, 1700000001.5]])
            self.assertEqual(clock.call_count, 2)
        with mock.patch('jqclone.dates.time.time', side_effect=[10.5, 11.75, 12.125]) as clock:
            self.check('[range(3) | now]', [[10.5, 11.75, 12.125]])
            self.assertEqual(clock.call_count, 3)

    def test_now_keeps_fraction_and_ignores_input(self):
        with mock.patch('jqclone.dates.time.time', return_value=1700000000.75):
            self.check('now', [1700000000.75], {'ignored': True})
            self.check('now | todate', ['2023-11-14T22:13:20Z'])
            self.check('now | gmtime | .[5]', [20.75])
            self.check('now | . - floor', [0.75])

    def test_now_not_read_without_evaluation(self):
        with mock.patch('jqclone.dates.time.time', return_value=1.0) as clock:
            self.check('if false then now else 0 end', [0])
            self.check('[limit(0; now)]', [[]])
            self.assertEqual(clock.call_count, 0)


class RuntimeTests(DateCase):
    def test_builtin_signatures(self):
        names = list(run('builtins'))[0]
        for signature in ['todate/0', 'fromdate/0', 'todateiso8601/0', 'fromdateiso8601/0',
                          'now/0', 'gmtime/0', 'mktime/0', 'strftime/1', 'strptime/1']:
            self.assertIn(signature, names)
        for signature in ['date/0', 'strftime/0', 'strptime/0', 'todate/1', 'localtime/0',
                          'strflocaltime/1', 'dateadd/2']:
            self.assertNotIn(signature, names)

    def test_undefined_names(self):
        for program, message in [('date', 'date/0 is not defined'),
                                 ('todate(1)', 'todate/1 is not defined'),
                                 ('strftime', 'strftime/0 is not defined'),
                                 ('strptime("%Y"; "x")', 'strptime/2 is not defined'),
                                 ('if false then date else 1 end', 'date/0 is not defined')]:
            with self.subTest(program=program):
                with self.assertRaises(CompileError) as caught:
                    run(program)
                self.assertEqual(caught.exception.message, message)
        # A user definition still takes precedence.
        self.check('def date: todate; date', ['1970-01-01T00:00:00Z'], 0)

    def test_format_argument_cardinality(self):
        self.check('[strftime("%Y", "%m", "%d")]', [['1970', '01', '01']], 0)
        self.check('[strftime(empty)]', [[]], 0)
        self.check('[strptime("%H", "%M") | .[3:5]]', [[[10, 0], [0, 10]]], '10')
        self.check('[strptime(empty)]', [[]], '10')
        # Format arguments are evaluated against the builtin's input.
        self.check('[strftime(if . == 0 then "%Y" else "%m" end)]', [['1970']], 0)
        self.check('[(0, 86400) | todate]', [['1970-01-01T00:00:00Z', '1970-01-02T00:00:00Z']])
        self.check('[.[] | fromdate]', [[0, 86400]], ['1970-01-01T00:00:00Z', '1970-01-02T00:00:00Z'])
        self.check('[empty | todate]', [[]])

    def test_catchable_errors(self):
        self.check('try fromdate catch .', [NO_MATCH.format('bad')], 'bad')
        self.check('[.[] | try fromdate catch "invalid"]', [[0, 'invalid']],
                   ['1970-01-01T00:00:00Z', '1970-01-01'])
        self.check('[.[] | (try mktime catch .)]',
                   [['mktime requires array of 6 numbers', 'mktime requires parsed datetime inputs']],
                   [[1], [1, 2, 3, 4, 5, 6]])
        self.check('try strftime(1) catch .', ['strftime/1 requires a string format'], 0)
        self.check('[strftime("%Y", 1)?]', [['1970']], 0)
        self.check('try gmtime catch .', ['gmtime() requires a number'], 'x')
        self.check('(try ("x" | strptime("%Y")) catch .) | test("does not match")', [True])
        self.check('[.[] | todate?]', [['1970-01-01T00:00:00Z']], [0, 'x'])

    def test_component_functions(self):
        self.assertEqual(dates.FUNCTIONS['todate'](1700000000), '2023-11-14T22:13:20Z')
        self.assertEqual(dates.gmtime(1425599507), THU_2015)
        self.assertEqual(dates.mktime(THU_2015), 1425599507)
        self.assertEqual(dates.strftime(THU_2015, '%c'), 'Thu Mar  5 23:51:47 2015')
        self.assertEqual(dates.strptime('2015-03-05T23:51:47Z', ISO), THU_2015)
        self.assertEqual(dates.breakdown(-1), [1969, 11, 31, 23, 59, 59, 3, 364])
        self.assertEqual(dates.timegm([2000, 1, 29, 0, 0, 0, 0, 0]), 951782400)
        # C strings stop at NUL; %y alone describes 2019-12-31 (a Tuesday).
        self.assertEqual(dates.strptime('20\x00junk', '%y\x00ignored'), [2020, 0, 0, 0, 0, 0, 2, -1])


class CLITests(unittest.TestCase):
    def call(self, argv, data=''):
        out, err = io.StringIO(), io.StringIO()
        code = main(argv, io.StringIO(data), out, err)
        return code, out.getvalue(), err.getvalue()

    def process(self, args, data='', env=None):
        return subprocess.run([sys.executable, '-m', 'jqclone', *args], input=data, cwd=ROOT,
                              capture_output=True, text=True, timeout=60, env=env)

    def test_requested_example(self):
        result = self.process(['-nec', '1700000000 | todate == "2023-11-14T22:13:20Z"'])
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, 'true\n', ''))
        result = self.process(['-r', 'todate'], '1700000000\n')
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, '2023-11-14T22:13:20Z\n', ''))

    def test_outputs_from_stdin(self):
        data = '"2015-03-05T23:51:47Z"\n1425599507.9\n[2015,2,5,23,51,47,4,63]\n'
        self.assertEqual(self.call(['-c', 'if type == "string" then fromdate else todate end'], data),
                         (0, '1425599507\n"2015-03-05T23:51:47Z"\n"2015-03-05T23:51:47Z"\n', ''))
        self.assertEqual(self.call(['-c', 'gmtime'], '-1.5\n'),
                         (0, '[1969,11,31,23,59,59.5,3,364]\n', ''))
        self.assertEqual(self.call(['-r', 'strftime("%A, %B %d, %Y")'], '1425599507'),
                         (0, 'Thursday, March 05, 2015\n', ''))
        self.assertEqual(self.call(['-c', 'strptime("%H:%M")'], '"10:15 rest"'),
                         (0, '[1900,0,0,10,15,0,8,367," rest"]\n', ''))

    def test_error_diagnostics(self):
        code, out, err = self.call(['fromdate'], '"2015-03-05T23:51:47Z"\n"bad"\n')
        self.assertEqual((code, out), (5, '1425599507\n'))
        self.assertEqual(err.splitlines()[0],
                         'jq: error (at <stdin>:2): date "bad" does not match format "%Y-%m-%dT%H:%M:%SZ"')
        result = self.process(['-n', '[1,2] | mktime'])
        self.assertEqual((result.returncode, result.stdout), (5, ''))
        self.assertEqual(result.stderr.splitlines()[0],
                         'jq: error (at <unknown>): mktime requires array of 6 numbers')
        result = self.process(['-n', '0 | strftime(1)'])
        self.assertEqual(result.stderr.splitlines()[0],
                         'jq: error (at <unknown>): strftime/1 requires a string format')

    def test_date_is_undefined(self):
        result = self.process(['-n', 'date'])
        self.assertEqual((result.returncode, result.stdout), (3, ''))
        self.assertEqual(result.stderr.splitlines()[0],
                         'jq: error: date/0 is not defined at <top-level>, line 1:')

    def test_file_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'times.json')
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write('0\n951782400\n')
            result = self.process(['-r', 'todate', path])
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, '1970-01-01T00:00:00Z\n2000-02-29T00:00:00Z\n', ''))

    def test_now_subprocess_is_current(self):
        before = time.time()
        result = self.process(['-n', 'now | [., type]'])
        after = time.time()
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        value, kind = json.loads(result.stdout)
        self.assertEqual(kind, 'number')
        self.assertLessEqual(before - 1, value)
        self.assertLessEqual(value, after + 1)

    def test_timezone_independence(self):
        program = ('[1700000000 | todate, gmtime, strftime("%c %Z %z %s")], '
                   '["2023-11-14T22:13:20Z" | fromdate, strptime("%Y-%m-%dT%H:%M:%SZ")], '
                   '["1700000000" | strptime("%s")], ([2023,10,14,22,13,20,2,317] | mktime)')
        expected = ('["2023-11-14T22:13:20Z",[2023,10,14,22,13,20,2,317],'
                    '"Tue Nov 14 22:13:20 2023 UTC +0000 1700000000"]\n'
                    '[1700000000,[2023,10,14,22,13,20,2,317]]\n'
                    '[[2023,10,14,22,13,20,2,317]]\n'
                    '1700000000\n')
        for zone in ['UTC', 'JST-9', 'EST5EDT,M3.2.0,M11.1.0', 'America/New_York']:
            with self.subTest(zone=zone):
                env = {k: v for k, v in os.environ.items() if k != 'TZ'}
                env['TZ'] = zone
                result = self.process(['-nc', program], env=env)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, ''))


if __name__ == '__main__':
    unittest.main()
