import math
import typing
import unittest
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Literal, Protocol, TypedDict, runtime_checkable

import mini_validator as mv
from mini_validator import validate


class Color(Enum):
    RED = "red"


class Entry(TypedDict):
    number: int


@runtime_checkable
class Sized(Protocol):
    def __len__(self) -> int: ...


class TestPrimitives(unittest.TestCase):
    def test_primitive_success(self):
        for schema, value in [
            (str, ""),
            (str, "日本語"),
            (int, -1),
            (int, 0),
            (int, 10**100),
            (float, 0.0),
            (bool, False),
            (bool, True),
            (bytes, b""),
            (None, None),
            (type(None), None),
            (Color, Color.RED),
        ]:
            with self.subTest(schema=schema, value=value):
                self.assertEqual(validate(value, schema), [])

    def test_no_coercion(self):
        for schema, value in [
            (int, 1.0),
            (int, "1"),
            (float, "1.0"),
            (bool, 1),
            (bool, "true"),
            (str, b"x"),
            (bytes, "x"),
            (None, ""),
            (Color, "red"),
        ]:
            with self.subTest(schema=schema, value=value):
                self.assertEqual(validate(value, schema), [{"path": "$", "code": "type"}])

    def test_any(self):
        for value in [None, True, 0, [], {}, object()]:
            self.assertEqual(validate(value, Any), [])

    def test_literals_strict_equality(self):
        for schema, value, ok in [
            (Literal[0], False, False),
            (Literal[1], 1.0, False),
            (Literal[True], 1, False),
            (Literal[None], None, True),
            (Literal["a", "b"], "a", True),
            (Literal["a", "b"], "A", False),
            (Literal[Color.RED], Color.RED, True),
        ]:
            with self.subTest(schema=schema, value=value):
                self.assertEqual(
                    validate(value, schema), [] if ok else [{"path": "$", "code": "literal"}]
                )

    def test_exact_types(self):
        for base, strict, value in (
            (int, mv.StrictInt, True),
            (float, mv.StrictFloat, type("Number", (float,), {})(1)),
            (str, mv.StrictStr, type("Name", (str,), {})("a")),
            (bytes, mv.StrictBytes, type("Data", (bytes,), {})()),
        ):
            with self.subTest(base=base):
                self.assertTrue(mv.is_valid(value, base))
                self.assertEqual(mv.validate(value, strict), [{"path": "$", "code": "strict"}])
        self.assertTrue(mv.is_valid(False, mv.StrictBool))
        self.assertFalse(mv.is_valid(0, mv.StrictBool))

    def test_protocol_and_strict(self):
        self.assertTrue(mv.is_valid([], Sized))
        self.assertFalse(mv.is_valid(1, Sized))
        for invalid in (Sized, Protocol, typing.Any, Entry, list[int], (int,)):
            with self.subTest(invalid=invalid), self.assertRaises(mv.SchemaError):
                mv.Strict(invalid)

    def test_float_rejects_int_without_conversion(self):
        for v in (0.0, -0.0, 1.5):
            self.assertIs(mv.require(v, float), v)
        for v in (0, 1, -1, 10**1000, True, False, "1", Decimal("1"), 1j):
            self.assertFalse(mv.is_valid(v, float))
        for v in (math.nan, math.inf, -math.inf):
            self.assertEqual(mv.validate(v, float), [])

    def test_strict_is_an_ordinary_check(self):
        self.assertEqual(
            mv.validate(1, Annotated[int, mv.Strict(float)]), [{"path": "$", "code": "strict"}]
        )

    def test_dataclass_strict_identity(self):
        @dataclass
        class Item:
            id: int

        class Fake:
            id = 1

            @property
            def __class__(self):
                return Item

        fake = Fake()
        self.assertTrue(isinstance(fake, Item))
        self.assertTrue(mv.is_valid(fake, Item))
        self.assertFalse(mv.is_valid(fake, Annotated[Item, mv.Strict(Item)]))

    def test_any_does_not_traverse_cycles(self):
        value = []
        value.append(value)
        self.assertEqual(validate(value, Any), [])
