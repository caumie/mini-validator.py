import typing
import unittest
from dataclasses import dataclass
from typing import Annotated, Literal, NewType, Protocol, TypedDict
from unittest.mock import patch

import mini_validator as mv
from mini_validator import Closed, SchemaError, validate


class Employee(TypedDict):
    id: int


class TestSchemaResolution(unittest.TestCase):
    def test_invalid_annotations(self):
        for hint in ("UnknownSchema", "typing.NoSuchAttr", "list["):

            @dataclass
            class Record:
                value: hint

            with self.subTest(hint=hint), self.assertRaises(SchemaError):
                validate([], list[Record])

    def test_unhashable_dataclass_type(self):
        class Meta(type):
            __hash__ = None

        @dataclass
        class Record(metaclass=Meta):
            value: int

        self.assertEqual(validate(Record("bad"), Record), [{"path": "$.value", "code": "type"}])

    def test_invalid_schemas(self):
        class Interface(Protocol):
            pass

        for schema in ((int,), 123, Interface, Annotated[int, Closed]):
            with self.assertRaises(SchemaError):
                validate(1, schema)

    @unittest.skipUnless(hasattr(typing, "TypeAliasType"), "requires Python 3.12")
    def test_invalid_aliases(self):
        ns = {"typing": typing}
        exec(
            """
type MissingName = NameThatDoesNotExist
type Missing = typing.NoSuchAttr
type Loop = int | Loop
type A = int | B
type B = str | A
type Mixed = list[Branch] | Branch
type Branch = int | Mixed
type Cycle = typing.NotRequired[Cycle]
""",
            ns,
        )
        for name in ("MissingName", "Missing", "Loop", "A", "Mixed"):
            with self.subTest(name=name), self.assertRaises(SchemaError):
                validate(1, ns[name])
        cycle = ns["Cycle"]
        with self.assertRaises(SchemaError):
            validate({}, TypedDict("Record", {"x": cycle}))

    def test_bad_schema_even_without_values(self):
        for schema, value in [
            (list[set[int, str]], []),
            (dict[str, set[int, str]], {}),
            (int | set[int, str], 1),
            (list[int, str], []),
            (dict[str], {}),
            (Literal[1.0], 1.0),
            (list[Annotated[int, Closed]], []),
        ]:
            with self.subTest(schema=schema), self.assertRaises(SchemaError):
                validate(value, schema)

    def test_invalid_markers(self):
        for marker in (mv.Strict, mv.Closed()):
            with self.assertRaises(mv.SchemaError):
                mv.validate([], list[Annotated[Employee, marker]])

    def test_newtype_requires_explicit_branding(self):
        EmployeeId = NewType("EmployeeId", int)
        with self.assertRaises(mv.SchemaError):
            mv.require(2, EmployeeId)
        with self.assertRaises(mv.SchemaError):
            mv.validate([], list[EmployeeId])
        self.assertEqual(EmployeeId(mv.require(2, int)), 2)

    @unittest.skipUnless(hasattr(typing, "TypeAliasType"), "requires Python 3.12")
    def test_type_statement_aliases(self):
        # Keep type statements out of the parser on Python 3.11.
        aliases = {"mv": mv, "Employee": Employee, "Annotated": Annotated}
        exec(
            """
type Positive = Annotated[int, mv.Range(minimum=1)]
type Tree = int | list[Tree]
type Exact = mv.StrictFloat
type AliasDict = Employee
type GenericAlias[T] = list[T]
type BadAlias = BadAlias
""",
            aliases,
        )
        self.assertEqual(mv.require(1, aliases["Positive"]), 1)
        self.assertFalse(mv.is_valid(0, aliases["Positive"]))
        self.assertEqual(mv.validate([1, [2]], aliases["Tree"]), [])
        self.assertFalse(mv.is_valid([1, ["x"]], aliases["Tree"]))
        self.assertFalse(mv.is_valid(1, aliases["Exact"]))
        self.assertTrue(mv.is_valid({"id": 1, "extra": 2}, aliases["AliasDict"]))
        generic = aliases["GenericAlias"]
        for schema in (generic, generic[int], aliases["BadAlias"]):
            with self.assertRaises(mv.SchemaError):
                mv.validate([], schema)

    def test_changed_annotation_is_seen_immediately(self):
        @dataclass
        class Changing:
            value: int

        self.assertTrue(mv.is_valid(Changing(1), Changing))
        Changing.__annotations__["value"] = str
        self.assertFalse(mv.is_valid(Changing(1), Changing))
        self.assertTrue(mv.is_valid(Changing("x"), Changing))

    def test_missing_field_annotation_is_schema_error(self):
        @dataclass
        class Item:
            id: int

        del Item.__annotations__["id"]
        with self.assertRaises(mv.SchemaError):
            mv.validate(Item(1), Item)

    def test_field_hints_reused_only_within_one_call(self):
        with patch.object(mv, "get_type_hints", wraps=typing.get_type_hints) as hints:
            self.assertTrue(mv.is_valid([{"id": 1}] * 4, list[Employee]))
            self.assertEqual(hints.call_count, 1)
            self.assertTrue(mv.is_valid({"id": 1}, Employee))
            self.assertEqual(hints.call_count, 2)
