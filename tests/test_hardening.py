import math
import unittest
from dataclasses import dataclass, InitVar
from decimal import Decimal
from typing import Annotated, Any, Literal, Protocol, TypeVar, Generic, TypedDict
from mini_validator import (Check, Length, Loose, Pattern, Range, SchemaError,
                            validated, ValidationError, validate, require, is_valid)


class TestHardening(unittest.TestCase):
    def test_nonfinite(self):
        for v in (math.nan, math.inf, -math.inf, Decimal('NaN'), Decimal('sNaN'), Decimal('Infinity'), Decimal('-Infinity')):
            self.assertEqual(validate(type(v), v), [{'path': '$', 'code': 'finite'}])
            self.assertEqual(validate(Any, v), [])
            self.assertFalse(is_valid(v, type(v)))
            with self.assertRaises(ValidationError):
                require(type(v), v)
        self.assertEqual(validate(Annotated[Decimal, Range(0, 10)], Decimal('3.4')), [])
        self.assertEqual(validate(float, -0.0), [])

    def test_bad_schema_even_without_values(self):
        for schema, value in [(list[set[int, str]], []), (dict[str, set[int, str]], {}),
                              (int | set[int, str], 1), (list[int, str], []),
                              (dict[str], {}), (Literal[1.0], 1.0), (list[Annotated[int, Loose]], [])]:
            with self.subTest(schema=schema), self.assertRaises(SchemaError):
                validate(schema, value)

    def test_constraint_definition_errors_are_python_errors(self):
        self.assertEqual(validate(list[Annotated[str, Range(0, 2)]], []), [])
        for schema, value in [(Annotated[str, Range(0, 2)], 'x'),
                              (Annotated[int, Length(1, 3)], 1),
                              (Annotated[int, Pattern('x')], 1)]:
            with self.assertRaises(TypeError):
                validate(schema, value)
        self.assertEqual(validate(Annotated[Any, Range(0, 1)], 0), [])

    def test_bad_bounds_and_check(self):
        for pair in [(math.nan, 1), (0, math.inf), (Decimal('sNaN'), 1), (True, 2)]:
            with self.assertRaises(ValueError):
                Range(*pair)
        with self.assertRaises(ValueError):
            Length(True, 2)
        with self.assertRaises(SchemaError):
            Check(None)

    def test_limits_fail_closed(self):
        self.assertEqual(validate(list[int], [1] * 100_000)[0]['code'], 'limit.nodes')
        self.assertEqual(validate(list[int], ['x'] * 1001), [{'path': '$', 'code': 'limit.issues'}])
        self.assertEqual(len(validate(list[int], ['x'] * 1000)), 1000)
        self.assertEqual(validate(list[int] | list[str], ['x'] * 1001), [])
        self.assertEqual(validate(list[int] | list[str], [1] * 100_000)[0]['code'], 'limit.nodes')

    def test_require_and_root_options(self):
        self.assertEqual(require(int, 3), 3)
        self.assertFalse(is_valid('3', int))
        self.assertEqual(validate(Annotated[int, Range(1, 5)], 3), [])
        self.assertEqual(validate(Annotated[int, Range(1, 5)], 0)[0]["code"], "range")
        self.assertEqual(require(Any, 1), 1)
        self.assertEqual(require(int | str, 1), 1)
        with self.assertRaises(ValidationError):
            require(list[int], 1)
        with self.assertRaises(TypeError):
            validate(int, 1, loose=True)

    def test_initvar_and_protocol(self):
        @validated
        @dataclass
        class Bad:
            init: InitVar[int]
        self.assertIsInstance(Bad(1), Bad)
        self.assertIsInstance(Bad("x"), Bad)
        class P(Protocol):
            def f(self): ...
        with self.assertRaises(SchemaError):
            validate(P, object())

    def test_invalid_annotation_forward_name(self):
        @dataclass
        class Broken:
            x: 'UnknownSchema'
        with self.assertRaises(SchemaError):
            validate(Broken, {})

    def test_shape_validation_does_not_instantiate(self):
        calls = []
        @dataclass
        class D:
            x: int
            def __post_init__(self):
                calls.append(self)
        self.assertEqual(validate(D, {'x': 1}), [{'path': '$', 'code': 'type'}])
        self.assertEqual(calls, [])

    def test_schema_depth_limit(self):
        hint = int
        for _ in range(102):
            hint = list[hint]
        with self.assertRaises(SchemaError):
            validate(hint, [])

    def test_literal_and_union_builtin_compatibility(self):
        self.assertEqual(validate(Annotated[Literal['a', 'ab'], Length(2, 3)], 'a'), [{'path': '$', 'code': 'length'}])
        self.assertEqual(validate(Annotated[int | float, Range(0, 10)], 1.0), [])
        self.assertEqual(validate(Annotated[int | str, Range(0, 10)], 1), [])
        with self.assertRaises(TypeError):
            validate(Annotated[int | str, Range(0, 10)], "x")
        class Data(TypedDict):
            a: int
        self.assertEqual(validate(Annotated[Data, Length(2, 3)], {'a': 1}), [{'path': '$', 'code': 'length'}])

    def test_removed_options_are_rejected(self):
        for kwargs in [{'loose': True}, {'max_nodes': 5}, {'max_depth': 5}, {'max_issues': 5}]:
            with self.assertRaises(TypeError):
                validate(int, 1, **kwargs)

    def test_closed_schema_rejected_if_available(self):
        try:
            Closed = TypedDict('Closed', {'a': int}, closed=True)
        except TypeError:
            self.skipTest('closed/extra_items require a newer Python')
        with self.assertRaises(SchemaError):
            validate(Closed, {'a': 1})
