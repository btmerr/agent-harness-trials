# Mathematical references

The Bessel routines and coefficient tables in `jqclone/math_special.py` and
`jqclone/math_coefficients.py` adapt the Sun fdlibm algorithms distributed in
[Apple's ARM Libm sources](https://github.com/apple-oss-distributions/Libm/tree/main/Source/ARM):
`j0y0_freeBSD.c` and `j1y1_freeBSD.c`.

Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.

Developed at SunPro, a Sun Microsystems, Inc. business.
Permission to use, copy, modify, and distribute this software is freely
granted, provided that this notice is preserved.

The log-Gamma coefficient tables are mathematical constants for the Cody/Stoltz
rational approximations, also tabulated in that source collection's
`lgamma.c`. The Gamma implementation uses an independently calculated Stirling
series with exact Bernoulli numbers, recurrence, and reflection.

The parser follows the published
[jq 1.7.1 grammar](https://github.com/jqlang/jq/blob/jq-1.7.1/src/parser.y).
Numeric notation follows jq's decimal-point and significant-digit rules.
No jq executable, native library, or third-party Python package is used by
the implementation.
