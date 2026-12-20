import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cerune_conversions import conversions, decode
from differential import stop_span


LIMITS = """8
-128
127
255
16
-32768
32767
65535
32
-2147483648
2147483647
4294967295
64
-9223372036854775808
9223372036854775807
18446744073709551615
"""


class ConversionTests(unittest.TestCase):
    def test_generator_must_supply_each_exact_limit(self):
        for text in (LIMITS[:-3], LIMITS + "1\n", LIMITS.replace("127\n", "126\n"),
                     LIMITS.replace("32\n", "16\n"), "missing"):
            with self.assertRaises(ValueError):
                decode(text)

    def test_each_pair_checks_both_ends_and_only_representable_failures(self):
        limits = decode(LIMITS)
        cases = list(conversions(limits))
        valid = [case for case in cases if case.outside is None]
        self.assertEqual(len(valid), 64)
        self.assertEqual(len({(c.source_type, c.target_type) for c in valid}), 64)
        self.assertEqual(len(cases) - len(valid), 100)
        for c in cases:
            left, right = limits[c.source_type]
            lo, hi = limits[c.target_type]
            if c.outside is None:
                self.assertEqual(c.oracle(), {"kind": "success",
                                              "stdout": f"{max(left, lo)}\n{min(right, hi)}\n"})
            else:
                self.assertTrue(left <= c.outside <= right)
                self.assertIn(c.outside, (lo - 1, hi + 1))
                spec = c.oracle()
                self.assertEqual(spec["stdout"], f"{c.outside}\n")
                self.assertEqual(spec["code"], "integer-conversion-out-of-range")
                start, end = stop_span(c.source().encode(), spec)
                self.assertEqual(c.source()[start:end], spec["expression"])

    def test_largest_unsigned_and_smallest_signed_values(self):
        cases = list(conversions(decode(LIMITS)))
        self.assertTrue(any("18446744073709551615u64" in c.source() for c in cases))
        self.assertTrue(any("-9223372036854775808i64" in c.source() for c in cases))
        unsigned = [c for c in cases if c.source_type == "i64" and c.target_type == "u8"]
        failures = {c.outside: set() for c in unsigned if c.outside is not None}
        for case in unsigned:
            if case.outside is not None:
                failures[case.outside].add(case.oracle()["expression"])
        self.assertEqual(failures, {n: {"convert<u8>(value)", "u8(value)"} for n in (-1, 256)})
