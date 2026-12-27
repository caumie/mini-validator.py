import math
import unittest
from decimal import Decimal
from typing import Annotated, Any, Literal, TypedDict

import mini_validator as mv
from mini_validator import (
    Check,
    Length,
    Pattern,
    Range,
    SchemaError,
    is_valid,
    require,
    validate,
)


class TestConstraints(unittest.TestCase):
    def test_length_inclusive_unicode(self):
        schema = Annotated[str, Length(1, 2)]
        for value, ok in [("", False), ("あ", True), ("😀字", True), ("abc", False)]:
            self.assertEqual(not validate(value, schema), ok)

    def test_range_inclusive(self):
        schema = Annotated[int, Range(-2, 2)]
        for value, ok in [(-3, False), (-2, True), (0, True), (2, True), (3, False)]:
            self.assertEqual(not validate(value, schema), ok)

    def test_float_special_values_with_constraints(self):
        schema = Annotated[float, Range(-1, 1)]
        for value in [math.nan, math.inf, -math.inf]:
            self.assertEqual(validate(value, float), [])
            self.assertEqual(validate(value, schema), [{"path": "$", "code": "range"}])
        finite = Annotated[float, Check(math.isfinite, "finite")]
        self.assertEqual(validate(math.nan, finite), [{"path": "$", "code": "finite"}])

    def test_pattern_fullmatch_and_repeat(self):
        schema = Annotated[str, Pattern(r"[A-Z]{2}[0-9]")]
        for _ in range(2):
            for value, ok in [("AB1", True), ("xAB1", False), ("AB1\n", False), ("AB１", False)]:
                self.assertEqual(not validate(value, schema), ok)

    def test_multiple_constraints_order(self):
        schema = Annotated[str, Length(2, 4), Pattern("[A-Z]+")]
        self.assertEqual(
            validate("x", schema),
            [{"path": "$", "code": "length"}, {"path": "$", "code": "pattern"}],
        )

    def test_invalid_constraints(self):
        import re

        for args in [(-1, 2), (3, 2)]:
            with self.assertRaises(ValueError):
                Length(*args)
        with self.assertRaises(ValueError):
            Range(2, 1)
        with self.assertRaises(re.error):
            Pattern("[")

    def test_nonfinite(self):
        for v in (
            math.nan,
            math.inf,
            -math.inf,
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("Infinity"),
        ):
            self.assertIs(require(v, type(v)), v)
        self.assertTrue(is_valid(math.inf, Annotated[float, Range(0, math.inf)]))

    def test_constraint_definition_errors_are_python_errors(self):
        self.assertEqual(validate([], list[Annotated[str, Range(0, 2)]]), [])
        for schema, value in [
            (Annotated[str, Range(0, 2)], "x"),
            (Annotated[int, Length(1, 3)], 1),
            (Annotated[int, Pattern("x")], 1),
        ]:
            with self.assertRaises(TypeError):
                validate(value, schema)
        self.assertEqual(validate(0, Annotated[Any, Range(0, 1)]), [])

    def test_bad_bounds_and_check(self):
        for pair in [(math.nan, 1), (0, "1"), (Decimal("sNaN"), 1), (3, 2)]:
            with self.assertRaises(ValueError):
                Range(*pair)
        with self.assertRaises(ValueError):
            Length(3, 2)
        with self.assertRaises(SchemaError):
            Check(None)

    def test_literal_and_union_builtin_compatibility(self):
        self.assertEqual(
            validate("a", Annotated[Literal["a", "ab"], Length(2, 3)]),
            [{"path": "$", "code": "length"}],
        )
        self.assertEqual(validate(1.0, Annotated[int | float, Range(0, 10)]), [])
        self.assertEqual(validate(1, Annotated[int | str, Range(0, 10)]), [])
        with self.assertRaises(TypeError):
            validate("x", Annotated[int | str, Range(0, 10)])

        class Data(TypedDict):
            a: int

        self.assertEqual(
            validate({"a": 1}, Annotated[Data, Length(2, 3)]), [{"path": "$", "code": "length"}]
        )

    def test_nan_in_range(self):
        bounds = Range(Decimal(0), Decimal(10))
        for value in (Decimal("NaN"), Decimal("sNaN"), float("nan")):
            with self.subTest(value=value):
                self.assertEqual(
                    validate(value, Annotated[Any, bounds]), [{"path": "$", "code": "range"}]
                )
                self.assertEqual(
                    validate(value, Annotated[type(value), bounds]),
                    [{"path": "$", "code": "range"}],
                )

    def test_nan_subclasses_cannot_override_detection(self):
        class Amount(Decimal):
            def is_nan(self):
                return False

        class Number(float):
            def __eq__(self, other):
                return True

        for value in (Number("nan"), Amount("NaN"), Amount("sNaN")):
            with self.assertRaises(ValueError):
                mv.Range(value, None)
            self.assertFalse(mv.Range(0, None).predicate(value))
        self.assertTrue(mv.Range(Amount("1"), Number(5)).predicate(2))

    def test_strict_float(self):
        self.assertEqual(mv.require(1.25, mv.StrictFloat), 1.25)
        for v in (1, True):
            self.assertFalse(mv.is_valid(v, mv.StrictFloat))
        calls = []
        schema = Annotated[mv.StrictFloat, mv.Check(lambda v: calls.append(v) or v.is_integer())]
        self.assertEqual(mv.validate(1, schema), [{"path": "$", "code": "type"}])
        self.assertEqual(calls, [])
        self.assertTrue(mv.is_valid(2.0, schema))
        self.assertEqual(calls, [2.0])

    def test_range_one_sided(self):
        for v, ok in ((-1, False), (0, True), (10**1000, True)):
            self.assertEqual(mv.is_valid(v, Annotated[int, mv.Range(0, None)]), ok)
        self.assertTrue(mv.is_valid(Decimal("-1"), Annotated[Decimal, mv.Range(None, 0)]))
        self.assertFalse(mv.is_valid(1, Annotated[float, mv.Range(None, 0)]))

    def test_length_one_sided(self):
        self.assertTrue(mv.is_valid("a", Annotated[str, mv.Length(1, None)]))
        self.assertFalse(mv.is_valid("", Annotated[str, mv.Length(1, None)]))
        self.assertTrue(mv.is_valid([], Annotated[list[int], mv.Length(None, 0)]))
        self.assertFalse(mv.is_valid([1], Annotated[list[int], mv.Length(None, 0)]))
    def test_invalid_bound_arguments(self):
        for factory in (mv.Range, mv.Length):
            for bounds in ((), (10,)):
                with self.subTest(factory=factory, bounds=bounds), self.assertRaises(TypeError):
                    factory(*bounds)
            with self.assertRaises(ValueError):
                factory(None, None)
            with self.assertRaises(ValueError):
                factory(None, "invalid")

    def test_unknown_metadata_ignored_even_unhashable(self):
        schema = Annotated[int, {"other": "metadata"}, mv.Range(0, None)]
        self.assertEqual(mv.require(1, schema), 1)
        self.assertEqual(mv.validate(-1, schema)[0]["code"], "range")
        self.assertEqual(mv.validate(1, Annotated[str, "description"])[0]["code"], "type")

    def test_predicate_only_after_base_success(self):
        called = []

        def predicate(v):
            called.append(v)
            return True

        schema = Annotated[int, mv.Check(predicate)]
        self.assertEqual(mv.validate("1", schema), [{"path": "$", "code": "type"}])
        self.assertEqual(called, [])
        self.assertEqual(mv.validate(1, schema), [])
        self.assertEqual(called, [1])

    def test_predicate_must_return_true(self):
        self.assertEqual(
            mv.validate(1, Annotated[int, mv.Check(lambda v: 1)]), [{"path": "$", "code": "check"}]
        )

    def test_predicate_error_propagates(self):
        def bad(v):
            raise RuntimeError("rule failed")

        with self.assertRaisesRegex(RuntimeError, "rule failed"):
            mv.validate(1, Annotated[int, mv.Check(bad)])

    def test_custom_rule_is_trusted_not_sandboxed(self):
        seen = []

        def rule(v):
            seen.append(v)
            return True

        value = [1]
        self.assertEqual(validate(value, Annotated[list[int], Check(rule)]), [])
        self.assertIs(seen[0], value)

    def test_custom_error_code(self):
        even = Annotated[int, Check(lambda value: value % 2 == 0, "even")]
        self.assertEqual(validate(2, even), [])
        self.assertEqual(validate(3, even), [{"path": "$", "code": "even"}])
