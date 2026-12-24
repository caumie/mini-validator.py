from __future__ import annotations
import unittest
from dataclasses import dataclass
from typing import Annotated, Any, NotRequired, Required, TypedDict
import typing
from mini_validator import (Length, Loose, Range, SchemaError, validated,
                            ValidationError, is_valid, require, validate)


class Employee(TypedDict):
    id: Annotated[int, Range(1, 100)]
    name: Annotated[str, Length(1, 20)]
    memo: NotRequired[str | None]


class Base(TypedDict, total=False):
    optional: int
    required: Required[int]


class Child(Base):
    name: str
    note: Annotated[NotRequired[str], Length(1, 10)]


class Tree(TypedDict):
    children: list[Tree]


@validated
@dataclass(frozen=True)
class Point:
    x: int


class Record(TypedDict):
    point: Point


@validated
@dataclass(frozen=True)
class Wrapper:
    employee: Employee


class TestTypedDict(unittest.TestCase):
    def test_required_and_optional(self):
        self.assertEqual(validate(Employee, {'id': 1, 'name': 'a'}), [])
        self.assertEqual(validate(Employee, {'id': 1, 'name': 'a', 'memo': None}), [])
        self.assertEqual(validate(Employee, {'name': 'a'}), [{'path': '$.id', 'code': 'object.missingKey'}])
        self.assertEqual(validate(Employee, {'id': 1, 'name': 'a', 'memo': 1}), [{'path': '$.memo', 'code': 'union'}])

    def test_inherited_and_postponed_qualifiers(self):
        self.assertEqual(validate(Child, {'required': 1, 'name': 'a'}), [])
        self.assertEqual(validate(Child, {'name': 'a'}), [{'path': '$.required', 'code': 'object.missingKey'}])
        self.assertEqual(validate(Child, {'required': 1, 'name': 'a', 'note': ''}), [{'path': '$.note', 'code': 'length'}])
        self.assertEqual(validate(Child, {'required': 1, 'name': 'a', 'optional': 'bad'}), [{'path': '$.optional', 'code': 'type'}])

    def test_strict_loose_and_identity(self):
        v = {'id': 1, 'name': 'a', 'extra': object()}
        self.assertEqual(validate(Employee, v), [{'path': '$.extra', 'code': 'object.unknownKey'}])
        self.assertEqual(validate(Annotated[Employee, Loose], v), [])
        self.assertFalse(is_valid(v, Employee))
        self.assertTrue(is_valid(v, Employee, loose=True))
        self.assertIs(require(Employee, v, loose=True), v)
        self.assertIn('extra', v)
        self.assertEqual(validate(Employee, {**v, 1: 'x'}, loose=True), [{'path': '$[1]', 'code': 'key.type'}])

    def test_require_failure_aggregates(self):
        with self.assertRaises(ValidationError) as ctx:
            require(Employee, {'id': 0, 'name': ''})
        self.assertEqual(ctx.exception.issues, [{'path': '$.id', 'code': 'range'}, {'path': '$.name', 'code': 'length'}])
        self.assertFalse(is_valid([], Employee))

    def test_no_dataclass_impersonation(self):
        raw = {'point': {'x': 1}}
        self.assertEqual(validate(Record, raw), [])
        self.assertFalse(is_valid(raw, Record))
        with self.assertRaises(ValidationError):
            require(Record, raw)
        actual = {'point': Point(1)}
        self.assertIs(require(Record, actual), actual)
        with self.assertRaises(ValidationError):
            require(Point, {'x': 1})

    def test_dataclass_contains_typed_dict(self):
        good = {'id': 1, 'name': 'a'}
        self.assertIs(Wrapper(good).employee, good)
        with self.assertRaises(ValidationError):
            Wrapper({'id': 0, 'name': 'a'})

    def test_recursive_and_local_loose(self):
        self.assertEqual(validate(Tree, {'children': [{'children': []}]}), [])
        bad = {'children': [{'children': [], 'extra': 1}], 'extra': 2}
        self.assertEqual(validate(Tree, bad, loose=True), [{'path': '$.children[0].extra', 'code': 'object.unknownKey'}])
        v = {'children': []}
        v['children'].append(v)
        self.assertEqual(validate(Tree, v), [{'path': '$.children[0]', 'code': 'cycle'}])

    def test_functional_syntax(self):
        schema = TypedDict('Functional', {'a-b': int})
        self.assertEqual(validate(schema, {'a-b': 1}), [])
        self.assertEqual(validate(schema, {'a-b': 'x'}), [{'path': "$['a-b']", 'code': 'type'}])

    @unittest.skipUnless(hasattr(typing, 'ReadOnly'), 'requires Python 3.13')
    def test_readonly_qualifier(self):
        # Functional syntax avoids local forward annotation resolution.
        schema = TypedDict('ReadOnlyRecord', {'name': typing.ReadOnly[NotRequired[str]]})
        self.assertEqual(validate(schema, {}), [])
        self.assertEqual(validate(schema, {'name': 0}), [{'path': '$.name', 'code': 'type'}])
