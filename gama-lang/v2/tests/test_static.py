import unittest
from decimal import Decimal

from gama_static import Range, analyze, prove_contract


class TestAnalyze(unittest.TestCase):
    def test_positive_parameter_proven(self):
        self.assertIs(analyze("x > 0", {"x": Range(1, 10)})[0], True)

    def test_nonpositive_parameter_refuted(self):
        self.assertIs(analyze("x > 0", {"x": Range(-5, 0)})[0], False)

    def test_scaled_comparison_proven(self):
        self.assertIs(analyze("x * 2 > 4", {"x": Range(3, 5)})[0], True)

    def test_division_by_possible_zero_is_unknown(self):
        verdict, reason = analyze("x / y > 1", {"x": Range(1, 5),
                                                "y": Range(0, 0)})
        self.assertIsNone(verdict)
        self.assertIn("zero", reason)

    def test_division_by_nonzero_divisor(self):
        self.assertIs(analyze("x / y > 1",
                              {"x": Range(6, 8),
                               "y": Range(2, 3)})[0], True)

    def test_unknown_variable_is_unknown(self):
        verdict, reason = analyze("x > 0", {})
        self.assertIsNone(verdict)
        self.assertIn("x", reason)

    def test_non_numeric_expression_is_unknown(self):
        self.assertIsNone(analyze('x == "hello"', {"x": Range(1, 2)})[0])

    def test_call_expression_is_unknown(self):
        self.assertIsNone(analyze("f(x) > 1", {"x": Range(1, 2)})[0])

    def test_decimal_literals(self):
        self.assertIs(analyze("x / 2 > 1.5", {"x": Range(4, 9)})[0], True)

    def test_unbounded_ranges_do_not_fabricate_answers(self):
        self.assertIsNone(analyze("x > 0", {"x": Range(0, None)})[0])

    def test_requires_prefix_is_accepted(self):
        self.assertIs(analyze("requires x >= 1", {"x": Range(1, 3)})[0], True)

    def test_parse_error_is_unknown(self):
        self.assertIsNone(analyze("x >", {"x": Range(1, 3)})[0])

    def test_literal_boolean(self):
        self.assertIs(analyze("true", {})[0], True)
        self.assertIs(analyze("false", {})[0], False)

    def test_unary_minus(self):
        self.assertIs(analyze("-x < 0", {"x": Range(1, 5)})[0], True)

    def test_reason_is_always_a_string(self):
        for clause, params in [
            ("x > 0", {"x": Range(1, 10)}),
            ("x > 0", {"x": Range(-5, 0)}),
            ("z > 0", {}),
        ]:
            verdict, reason = analyze(clause, params)
            self.assertIsInstance(reason, str)
            self.assertTrue(reason)
            self.assertIn(verdict, (True, False, None))


class TestRange(unittest.TestCase):
    def test_repr(self):
        self.assertEqual(repr(Range(1, 10)), "Range(1, 10)")
        self.assertEqual(repr(Range(None, 3)), "Range(None, 3)")

    def test_add_sub_mul(self):
        self.assertEqual(Range(1, 2).add(Range(3, 4)), Range(4, 6))
        self.assertEqual(Range(5, 7).sub(Range(2, 3)), Range(2, 5))
        self.assertEqual(Range(2, 3).mul(Range(4, 5)), Range(8, 15))
        self.assertEqual(Range(-2, -1).mul(Range(2, 3)), Range(-6, -2))

    def test_comparison_helpers(self):
        self.assertIs(Range(1, 2).lt(Range(3, 4)), True)
        self.assertIs(Range(1, 5).lt(Range(3, 4)), None)
        self.assertIs(Range(1, 2).le(Range(2, 4)), True)
        self.assertIs(Range(5, 6).gt(Range(1, 4)), True)
        self.assertIs(Range(1, 2).ge(Range(3, 4)), False)
        self.assertIs(Range(2, 2).eq(Range(2, 2)), True)
        self.assertIs(Range(1, 2).eq(Range(5, 6)), False)

    def test_decimal_bounds(self):
        self.assertEqual(repr(Range(Decimal("1.5"), Decimal("2.5"))),
                         "Range(Decimal('1.5'), Decimal('2.5'))")

    def test_division_by_zero_range_is_rejected(self):
        with self.assertRaises(ZeroDivisionError):
            Range(1, 2).div(Range(0, 1))


class TestProveContract(unittest.TestCase):
    def test_buckets(self):
        result = prove_contract(
            ["x > 0", "x < 0", "x == 5"],
            {"x": Range(1, 10)},
        )
        self.assertEqual(result["proven"], ["x > 0"])
        self.assertEqual(result["refuted"], ["x < 0"])
        self.assertEqual(result["unknown"], ["x == 5"])

    def test_unknown_clause(self):
        result = prove_contract(["x > 0", "z > 0"], {"x": Range(1, 2)})
        self.assertEqual(result["proven"], ["x > 0"])
        self.assertEqual(result["unknown"], ["z > 0"])

    def test_shape(self):
        result = prove_contract([], {})
        self.assertEqual(set(result), {"proven", "refuted", "unknown"})


if __name__ == "__main__":
    unittest.main()
