import math
import unittest
from enum import Enum
from typing import Annotated, Any, Literal
from mini_validator import validate, Length, Range, Pattern, Check


class Color(Enum):
    RED = 'red'


class IntChild(int):
    pass


class TestPrimitives(unittest.TestCase):
    def test_primitive_success(self):
        for schema, value in [(str, ''), (str, '日本語'), (int, -1), (int, 0),
                              (int, 10**100), (float, 0.0), (bool, False),
                              (bool, True), (bytes, b''), (None, None),
                              (type(None), None), (Color, Color.RED)]:
            with self.subTest(schema=schema, value=value):
                self.assertEqual(validate(schema, value), [])

    def test_no_coercion(self):
        for schema, value in [(int, True), (int, 1.0), (int, '1'),
                              (int, IntChild(1)), (float, 1), (float, '1.0'),
                              (bool, 1), (bool, 'true'), (str, b'x'),
                              (bytes, 'x'), (None, ''), (Color, 'red')]:
            with self.subTest(schema=schema, value=value):
                self.assertEqual(validate(schema, value), [{'path': '$', 'code': 'type'}])

    def test_any(self):
        for value in [None, True, 0, [], {}, object()]:
            self.assertEqual(validate(Any, value), [])

    def test_literals_strict_equality(self):
        for schema, value, ok in [(Literal[0], False, False), (Literal[1], 1.0, False),
                                  (Literal[True], 1, False), (Literal[None], None, True),
                                  (Literal['a', 'b'], 'a', True), (Literal['a', 'b'], 'A', False),
                                  (Literal[Color.RED], Color.RED, True)]:
            with self.subTest(schema=schema, value=value):
                self.assertEqual(validate(schema, value), [] if ok else [{'path': '$', 'code': 'literal'}])

    def test_length_inclusive_unicode(self):
        schema = Annotated[str, Length(1, 2)]
        for value, ok in [('', False), ('あ', True), ('😀字', True), ('abc', False)]:
            self.assertEqual(not validate(schema, value), ok)

    def test_range_inclusive(self):
        schema = Annotated[int, Range(-2, 2)]
        for value, ok in [(-3, False), (-2, True), (0, True), (2, True), (3, False)]:
            self.assertEqual(not validate(schema, value), ok)

    def test_float_special_values_rejected(self):
        schema = Annotated[float, Range(-1, 1)]
        for value in [math.nan, math.inf, -math.inf]:
            self.assertEqual(validate(float, value), [{'path': '$', 'code': 'finite'}])
            self.assertEqual(validate(schema, value), [{'path': '$', 'code': 'finite'}])
        finite = Annotated[float, Check(math.isfinite, 'finite')]
        self.assertEqual(validate(finite, math.nan), [{'path': '$', 'code': 'finite'}])

    def test_pattern_fullmatch_and_repeat(self):
        schema = Annotated[str, Pattern(r'[A-Z]{2}[0-9]')]
        for _ in range(2):
            for value, ok in [('AB1', True), ('xAB1', False), ('AB1\n', False), ('AB１', False)]:
                self.assertEqual(not validate(schema, value), ok)

    def test_multiple_constraints_order(self):
        schema = Annotated[str, Length(2, 4), Pattern('[A-Z]+')]
        self.assertEqual(validate(schema, 'x'), [{'path': '$', 'code': 'length'}, {'path': '$', 'code': 'pattern'}])

    def test_invalid_constraints(self):
        import re
        for args in [(-1, 2), (3, 2)]:
            with self.assertRaises(ValueError):
                Length(*args)
        with self.assertRaises(ValueError):
            Range(2, 1)
        with self.assertRaises(re.error):
            Pattern('[')
