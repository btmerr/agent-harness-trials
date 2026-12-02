import math
import unittest

from jqclone.math_special import bessel, fma, gamma, lgamma
from jqclone.runtime import run


class MathTests(unittest.TestCase):
    def test_special_functions(self):
        self.assertEqual(bessel('j0', [2]), .22389077914123567)
        self.assertEqual(bessel('yn', [10,20]), -.04389465351565841)
        self.assertEqual(gamma(.5), 1.772453850905516)
        self.assertEqual(gamma(-2.5), -.9453087204829418)
        self.assertEqual(lgamma(10), (12.80182748008147, 1))

    def test_domains_and_sign(self):
        self.assertTrue(math.isnan(gamma(-1)))
        self.assertEqual(gamma(0), math.inf)
        self.assertEqual(gamma(-0.0), -math.inf)
        self.assertEqual(list(run('[atanh,log]', 1)), [[math.inf,0]])

    def test_fused_rounding(self):
        a, b, c = 1 + 2**-27, 1 - 2**-27, -1.0
        self.assertEqual(fma(a,b,c), -2**-54)
        if hasattr(math, 'fma'):
            native = math.fma
            del math.fma
            try: self.assertEqual(fma(a,b,c), -2**-54)
            finally: math.fma = native


if __name__ == '__main__': unittest.main()
