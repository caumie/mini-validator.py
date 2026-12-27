from __future__ import annotations

import typing
import unittest
from dataclasses import dataclass
from typing import Annotated, NotRequired, Required, TypedDict

import mini_validator as mv
from mini_validator import (
    Closed,
    Length,
    Range,
    ValidationError,
    is_valid,
    require,
    validate,
    validated,
)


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


class ItemDict(TypedDict):
    name: Annotated[str, Length(1, 10)]
    count: Annotated[int, Range(0, 10)]
    memo: NotRequired[str | None]


class Envelope(TypedDict):
    items: list[Annotated[ItemDict, Closed]]
    partial: ItemDict


class DefaultsDict(TypedDict):
    required_nullable: str | None
    flag: NotRequired[bool]
    tags: NotRequired[list[str]]


class Entry(TypedDict):
    number: int


class TestTypedDict(unittest.TestCase):
    def test_required_and_optional(self):
        self.assertEqual(validate({"id": 1, "name": "a"}, Employee), [])
        self.assertEqual(validate({"id": 1, "name": "a", "memo": None}, Employee), [])
        self.assertEqual(
            validate({"name": "a"}, Employee), [{"path": "$.id", "code": "object.missingKey"}]
        )
        self.assertEqual(validate({"id": 1, "name": "a", "memo": 1}, Employee)[0]["code"], "union")

    def test_inherited_and_postponed_qualifiers(self):
        self.assertEqual(validate({"required": 1, "name": "a"}, Child), [])
        self.assertEqual(
            validate({"name": "a"}, Child), [{"path": "$.required", "code": "object.missingKey"}]
        )
        self.assertEqual(
            validate({"required": 1, "name": "a", "note": ""}, Child),
            [{"path": "$.note", "code": "length"}],
        )
        self.assertEqual(
            validate({"required": 1, "name": "a", "optional": "bad"}, Child),
            [{"path": "$.optional", "code": "type"}],
        )

    def test_closed_open_and_identity(self):
        v = {"id": 1, "name": "a", "extra": object()}
        self.assertEqual(
            validate(v, Annotated[Employee, Closed]),
            [{"path": "$.extra", "code": "object.unknownKey"}],
        )
        self.assertEqual(validate(v, Employee), [])
        self.assertFalse(is_valid(v, Annotated[Employee, Closed]))
        self.assertTrue(is_valid(v, Employee))
        self.assertIs(require(v, Employee), v)
        self.assertIn("extra", v)
        self.assertEqual(validate({**v, 1: "x"}, Employee), [{"path": "$[1]", "code": "key.type"}])

    def test_require_failure_aggregates(self):
        with self.assertRaises(ValidationError) as ctx:
            require({"id": 0, "name": ""}, Employee)
        self.assertEqual(
            ctx.exception.issues,
            [{"path": "$.id", "code": "range"}, {"path": "$.name", "code": "length"}],
        )
        self.assertFalse(is_valid([], Employee))

    def test_no_dataclass_impersonation(self):
        raw = {"point": {"x": 1}}
        self.assertEqual(validate(raw, Record), [{"path": "$.point", "code": "type"}])
        self.assertFalse(is_valid(raw, Record))
        with self.assertRaises(ValidationError):
            require(raw, Record)
        actual = {"point": Point(1)}
        self.assertIs(require(actual, Record), actual)
        with self.assertRaises(ValidationError):
            require({"x": 1}, Point)

    def test_dataclass_contains_typed_dict(self):
        good = {"id": 1, "name": "a"}
        self.assertIs(Wrapper(good).employee, good)
        with self.assertRaises(ValidationError):
            Wrapper({"id": 0, "name": "a"})

    def test_recursive_schema(self):
        self.assertEqual(validate({"children": [{"children": []}]}, Tree), [])
        self.assertEqual(validate({"children": [{}]}, Tree)[0]["path"], "$.children[0].children")

    def test_recursive_record_distinguishes_shared_children_from_cycles(self):
        leaf = {"children": []}
        tree = {"children": [leaf, leaf]}
        self.assertEqual(validate(tree, Tree), [])
        tree["children"].append(tree)
        self.assertEqual(validate(tree, Tree), [{"path": "$.children[2]", "code": "cycle"}])

    def test_functional_syntax(self):
        schema = TypedDict("Functional", {"a-b": int})
        self.assertEqual(validate({"a-b": 1}, schema), [])
        self.assertEqual(validate({"a-b": "x"}, schema), [{"path": "$['a-b']", "code": "type"}])

    @unittest.skipUnless(hasattr(typing, "ReadOnly"), "requires Python 3.13")
    def test_readonly_qualifier(self):
        # Functional syntax avoids local forward annotation resolution.
        schema = TypedDict("ReadOnlyRecord", {"name": typing.ReadOnly[NotRequired[str]]})
        self.assertEqual(validate({}, schema), [])
        self.assertEqual(validate({"name": 0}, schema), [{"path": "$.name", "code": "type"}])

    def test_closed_and_strict_are_independent(self):
        class Record(dict):
            pass

        closed = Annotated[Entry, mv.Closed]
        exact = Annotated[Entry, mv.Strict(dict)]
        both = Annotated[Entry, mv.Closed, mv.Strict(dict)]
        for value, expected in (
            ({"number": 1}, [True, True, True, True]),
            ({"number": 1, "x": 2}, [True, False, True, False]),
            (Record(number=1), [True, True, False, False]),
            (Record(number=1, x=2), [True, False, False, False]),
        ):
            results = [mv.is_valid(value, schema) for schema in (Entry, closed, exact, both)]
            self.assertEqual(results, expected)

    def test_extra_item_schema(self):
        class Open(TypedDict):
            number: int

        # Exercise the runtime metadata on interpreters predating extra_items.
        Open.__extra_items__ = str
        self.assertTrue(mv.is_valid({"number": 1, "name": "a"}, Open))
        self.assertEqual(
            mv.validate({"number": 1, "name": 2}, Open), [{"path": "$.name", "code": "type"}]
        )
        Open.__closed__ = True
        self.assertFalse(mv.is_valid({"number": 1, "name": "a"}, Open))

    def test_closed_schema_if_available(self):
        try:
            Closed = TypedDict("Closed", {"a": int}, closed=True)
        except TypeError:
            self.skipTest("closed/extra_items require a newer Python")
        self.assertEqual(validate({"a": 1}, Closed), [])
        self.assertEqual(validate({"a": 1, "b": 2}, Closed)[0]["code"], "object.unknownKey")

    @unittest.skipUnless(hasattr(typing, "TypeAliasType"), "requires Python 3.12")
    def test_aliased_field_qualifiers(self):
        ns = {"typing": typing, "Range": Range}
        exec(
            """
type Opt = typing.NotRequired[typing.Annotated[int, Range(1, None)]]
type Req = typing.Required[str]
""",
            ns,
        )
        optional = ns["Opt"]
        fields = {"x": Annotated[optional, Range(None, 3)], "y": ns["Req"]}
        if hasattr(typing, "ReadOnly"):
            fields["x"] = typing.TypeAliasType("Frozen", typing.ReadOnly[fields["x"]])
        DefaultRequired = TypedDict("DefaultRequired", fields)
        self.assertEqual(validate({"y": "ok"}, DefaultRequired), [])
        Record = TypedDict("Record", fields, total=False)
        self.assertEqual(validate({}, Record), [{"path": "$.y", "code": "object.missingKey"}])
        self.assertEqual(validate({"y": "ok"}, Record), [])
        for x in (0, 4):
            self.assertEqual(
                validate({"x": x, "y": "ok"}, Record), [{"path": "$.x", "code": "range"}]
            )

    def test_ignored_extra_does_not_run_constraints(self):
        class Empty(TypedDict):
            pass

        cyclic = []
        cyclic.append(cyclic)
        self.assertEqual(validate({"extra": cyclic}, Empty), [])


class TestNestedRecords(unittest.TestCase):
    def setUp(self):
        self.data = {"name": "pen", "count": 1}

    def test_missing_and_invalid_fields(self):
        self.assertEqual(
            validate({"count": "bad", "extra": 1}, Annotated[ItemDict, Closed]),
            [
                {"path": "$.extra", "code": "object.unknownKey"},
                {"path": "$.name", "code": "object.missingKey"},
                {"path": "$.count", "code": "type"},
            ],
        )

    def test_explicit_null_not_missing(self):
        self.assertEqual(validate({**self.data, "memo": None}, ItemDict), [])
        self.assertEqual(
            validate({**self.data, "count": None}, ItemDict), [{"path": "$.count", "code": "type"}]
        )

    def test_defaults_do_not_fill_input(self):
        data = {"required_nullable": None}
        self.assertEqual(validate(data, DefaultsDict), [])
        self.assertEqual(data, {"required_nullable": None})
        self.assertEqual(
            validate({}, DefaultsDict),
            [{"path": "$.required_nullable", "code": "object.missingKey"}],
        )

    def test_default_fields_when_present_are_checked(self):
        self.assertEqual(
            validate({"required_nullable": None, "flag": 0, "tags": [1]}, DefaultsDict),
            [{"path": "$.flag", "code": "type"}, {"path": "$.tags[0]", "code": "type"}],
        )

    def test_nested_error_paths(self):
        self.assertEqual(
            validate(
                {"items": [{"name": "", "count": -1}], "partial": {**self.data, "x": 0}}, Envelope
            ),
            [
                {"path": "$.items[0].name", "code": "length"},
                {"path": "$.items[0].count", "code": "range"},
            ],
        )

    def test_open_scope_is_local(self):
        data = {"items": [{**self.data, "x": 0}], "partial": {**self.data, "x": 0}, "x": 0}
        self.assertEqual(
            validate(data, Envelope), [{"path": "$.items[0].x", "code": "object.unknownKey"}]
        )
        self.assertEqual(
            validate(data, Annotated[Envelope, Closed]),
            [
                {"path": "$.x", "code": "object.unknownKey"},
                {"path": "$.items[0].x", "code": "object.unknownKey"},
            ],
        )
