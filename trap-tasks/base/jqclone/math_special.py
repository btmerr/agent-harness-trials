"""Pure Python special functions absent from, or different in, Python's math.

The Bessel approximations follow Sun fdlibm; see THIRD_PARTY_NOTICES.md.
Gamma functions use rational approximation, recurrence, and reflection.
"""
import math
import struct
from decimal import Decimal, localcontext
from fractions import Fraction
from functools import lru_cache

from .math_coefficients import BESSEL0, BESSEL1, LGAMMA


def fma(a, b, c):
    """One rounding for multiply-add, including on Python 3.12."""
    if hasattr(math, 'fma'):
        return math.fma(a, b, c)
    if not all(math.isfinite(x) for x in (a, b, c)):
        return a * b + c
    exact = Fraction(a) * Fraction(b) + Fraction(c)
    try:
        return float(exact)
    except OverflowError:
        return math.inf if exact > 0 else -math.inf


def poly(x, coefficients):
    result = coefficients[-1]
    for coefficient in reversed(coefficients[:-1]):
        result = fma(x, result, coefficient)
    return result


def highword(x):
    return struct.unpack('>Q', struct.pack('>d', x))[0] >> 32


def asymptotic(x, order, second):
    table = BESSEL1 if order else BESSEL0
    ix = highword(x)
    suffix = '8' if ix >= 0x40200000 else '5' if ix >= 0x40122e8b else '3' if ix >= 0x4006db6d else '2'
    z = 1 / (x * x)
    prefix = 'q' if second else 'p'
    r = table[prefix + ('r' if order else 'R') + suffix]
    s = table[prefix + ('s' if order else 'S') + suffix]
    ratio = poly(z, r) / fma(z, poly(z, s), 1)
    return ((.375 if order else -.125) + ratio) / x if second else 1 + ratio


def bessel_base(x, order=0, second=False):
    if math.isnan(x): return x
    if second and x <= 0: return -math.inf if x == 0 else math.nan
    if math.isinf(x): return math.copysign(0, x) if order and not second else 0.0
    y = abs(x)
    table = BESSEL1 if order else BESSEL0
    if y >= 2:
        s, c = math.sin(y), math.cos(y)
        ss, cc = (-s-c, s-c) if order else (s-c, s+c)
        if highword(y) < 0x7fe00000:
            z = math.cos(y + y) * (1 if order else -1)
            if (s * c > 0) if order else (s * c < 0): cc = z / ss
            else: ss = z / cc
        if highword(y) > 0x48000000:
            result = table['invsqrtpi'] * (ss if second else cc) / math.sqrt(y)
        else:
            p, q = asymptotic(y, order, False), asymptotic(y, order, True)
            result = table['invsqrtpi'] * (fma(p, ss, q * cc) if second else fma(p, cc, -q * ss)) / math.sqrt(y)
        return -result if order and not second and x < 0 else result
    z = x * x
    if order == 0 and not second:
        if y < 2**-27: return 1.0
        if y < 2**-13: return 1 - .25 * x * x
        r = z * poly(z, [table[k] for k in ('R02','R03','R04','R05')])
        s = fma(z, poly(z, [table[k] for k in ('S01','S02','S03','S04')]), 1)
        return fma(z, -.25 + r / s, 1) if y < 1 else fma(z, r / s, (1 + .5 * y) * (1 - .5 * y))
    if order == 1 and not second:
        if y < 2**-27: return .5 * x
        r = z * poly(z, [table[k] for k in ('r00','r01','r02','r03')])
        s = fma(z, poly(z, [table[k] for k in ('s01','s02','s03','s04','s05')]), 1)
        return x * .5 + (r * x) / s
    if order == 0:
        if y <= 2**-27: return fma(table['tpi'], math.log(x), table['u00'])
        u = poly(z, [table['u0' + str(i)] for i in range(7)])
        v = fma(z, poly(z, [table['v0' + str(i)] for i in range(1,5)]), 1)
        return fma(table['tpi'], bessel_base(x) * math.log(x), u / v)
    if y <= 2**-54: return -table['tpi'] / x
    u, v = poly(z, table['U0']), fma(z, poly(z, table['V0']), 1)
    return fma(x, u / v, table['tpi'] * fma(bessel_base(x, 1), math.log(x), -1 / x))


def bessel(name, nums):
    second = name.startswith('y')
    n, x = (int(nums[0]), nums[1]) if name.endswith('n') else (int(name[1]), nums[0])
    if abs(n) < 2:
        return bessel_base(x, abs(n), second) * (-1 if n < 0 and n % 2 else 1)
    if math.isnan(x) or second and x < 0: return math.nan
    if math.isinf(x): return 0.0
    if x == 0: return -math.inf if second else 0.0
    sign = (-1 if n < 0 and n % 2 else 1) * (-1 if x < 0 and n % 2 else 1)
    n, x = abs(n), abs(x)
    if second or n <= x:
        a, b = bessel_base(x, 0, second), bessel_base(x, 1, second)
        for k in range(1, n): a, b = b, fma(2 * k / x, b, -a)
        return sign * b
    # Miller backward recurrence is stable when the order exceeds the argument.
    depth = n + max(40, int(math.sqrt(40 * n)))
    a, b, target = 0.0, 1.0, 0.0
    for k in range(depth, 0, -1):
        a, b = b, 2 * k / x * b - a
        if k == n: target = a
        if abs(b) > 1e100:
            a *= 1e-100; b *= 1e-100; target *= 1e-100
    return sign * target / b * bessel_base(x)


def lgamma(x):
    t = LGAMMA
    if x == 0: return math.inf, 0
    if not math.isfinite(x): return abs(x), 0
    if x < 0:
        if x == math.floor(x): return math.inf, 1
        fraction = -x - math.floor(-x)
        sign = -1 if math.floor(-x) % 2 == 0 else 1
        return math.log(math.pi / abs(math.sin(math.pi * fraction) * x)) - lgamma(-x)[0], sign
    if x > t['xbigger']: return math.inf, 1
    if x <= t['eps']: return -math.log(x), 1
    if x <= 12:
        correction = 0.0
        if x <= 1.5:
            correction = -math.log(x) if x < t['pnt68'] else 0.0
            y = x if x < t['pnt68'] else (x - .5) - .5
            section = '1'
            if .5 < x < t['pnt68']:
                section, y = '2', (x - .5) - .5
        elif x <= 4:
            section, y = '2', x - 2
        else:
            section, y = '4', x - 4
        p, q = 0.0, -1.0 if section == '4' else 1.0
        for a, b in zip(t['p' + section], t['q' + section]):
            p = fma(p, y, a); q = fma(q, y, b)
        return (fma(y, p / q, t['d4']) if section == '4' else fma(y, fma(y, p / q, t['d' + section]), correction)), 1
    r = 0.0
    if x <= t['Root4xbig']:
        r = t['cc'][6]
        for coefficient in t['cc'][:6]: r = r / (x * x) + coefficient
    r /= x
    logx = math.log(x)
    r += fma(-.5, logx, t['LogSqrt2pi'])
    r = fma(x, logx - 1, r)
    return r, 1


@lru_cache(maxsize=1)
def bernoulli():
    """Exact even Bernoulli numbers for the Stirling series."""
    a, result = [], []
    for m in range(61):
        a.append(Fraction(1, m + 1))
        for j in range(m, 0, -1):
            a[j - 1] = j * (a[j - 1] - a[j])
        if m and m % 2 == 0:
            result.append(a[0] / (m * (m - 1)))
    return result


def gamma(x):
    if x == 0: return math.copysign(math.inf, x)
    if math.isnan(x) or x == -math.inf: return math.nan
    if x == math.inf: return x
    if x < 0 and x == math.floor(x): return math.nan
    if x < 0 and x % 1 == .5:
        # The half-integer reflection formula needs no trigonometric reduction.
        sign = -1 if math.floor(-x) % 2 == 0 else 1
        return sign * math.pi / gamma(1 - x)
    if x > 171.625: return math.inf
    if x < -200: return math.copysign(0.0, -1 if math.floor(-x) % 2 == 0 else 1)
    # Evaluate well inside the asymptotic region at high precision, then use
    # recurrence to return to x. This avoids platform-specific gamma rounding.
    with localcontext() as ctx:
        ctx.prec = 80
        original = Decimal(x)
        count = max(0, 64 - math.floor(x))
        y = original + count
        log_sqrt_2pi = Decimal('0.91893853320467274178032973640561763986139747363778341281715154048276569592726039769')
        result = (y - Decimal('.5')) * y.ln() - y + log_sqrt_2pi
        power, square = y, y * y
        for coefficient in bernoulli():
            result += Decimal(coefficient.numerator) / Decimal(coefficient.denominator) / power
            power *= square
        result = result.exp()
        divisor = Decimal(1)
        for k in range(count):
            divisor *= original + k
        return float(result / divisor)
