import unittest
from dataclasses import dataclass, field
from typing import Annotated, ClassVar

from mini_validator import Length, Range, is_valid, validate, validated


@validated
@dataclass(frozen=True, slots=True)
class User:
    id: Annotated[int, Range(1, 100)]
    name: Annotated[str, Length(1, 10)]


@validated
@dataclass(frozen=True)
class Group:
    users: tuple[User, ...]


@validated
@dataclass(frozen=True)
class MutableContents:
    values: list[int] = field(default_factory=list)


@dataclass
class Item:
    name: Annotated[str, Length(1, 10)]
    count: Annotated[int, Range(0, 10)]
    memo: str | None = None


@dataclass
class Defaults:
    required_nullable: str | None
    flag: bool = False
    tags: list[str] = field(default_factory=list)
    internal: int = field(init=False, default=1)
    kind: ClassVar[str] = "default"


@dataclass
class Child(Item):
    extra: int = 0


@dataclass
class Node:
    next: "Node | None" = None


class TestDataclasses(unittest.TestCase):
    def test_missing_instance_attribute(self):
        value = Item("pen", 1)
        del value.name
        self.assertEqual(validate(value, Item), [{"path": "$.name", "code": "object.missingKey"}])

    def test_shape_is_not_type_guard(self):
        raw = {"id": 1, "name": "a"}
        self.assertEqual(validate(raw, User), [{"path": "$", "code": "type"}])
        self.assertFalse(is_valid(raw, User))
        self.assertTrue(is_valid(User(**raw), User))

    def test_type_guard_validates_constraints(self):
        value = object.__new__(User)
        object.__setattr__(value, "id", 0)
        object.__setattr__(value, "name", "a")
        self.assertIsInstance(value, User)
        self.assertFalse(is_valid(value, User))

    def test_instance_validation_does_not_accept_dict_fields(self):
        value = object.__new__(Group)
        object.__setattr__(value, "users", ({"id": 1, "name": "a"},))
        self.assertFalse(is_valid(value, Group))
        self.assertEqual(validate(value, Group), [{"path": "$.users[0]", "code": "type"}])

    def test_frozen_is_shallow(self):
        value = MutableContents([1])
        value.values.append("bad")
        self.assertFalse(is_valid(value, MutableContents))

    def test_recursive_dataclass(self):
        self.assertEqual(validate(Node(Node()), Node), [])
        self.assertEqual(validate(Node(1), Node), [{"path": "$.next", "code": "union"}])

    def test_self_reference_fails_both_optional_branches(self):
        node = Node()
        node.next = node
        self.assertEqual(validate(node, Node), [{"path": "$.next", "code": "union"}])

    def test_shape_validation_does_not_instantiate(self):
        calls = []

        @dataclass
        class D:
            x: int

            def __post_init__(self):
                calls.append(self)

        self.assertEqual(validate({"x": 1}, D), [{"path": "$", "code": "type"}])
        self.assertEqual(calls, [])

    def test_subclass_checks_only_declared_fields(self):
        value = Child("pen", 1, extra="bad")
        self.assertEqual(validate(value, Item), [])
        self.assertEqual(validate(value, Child), [{"path": "$.extra", "code": "type"}])

    def test_stored_fields_and_class_variables(self):
        value = Defaults(None)
        value.kind = 123
        self.assertEqual(validate(value, Defaults), [])
        value.internal = "bad"
        self.assertEqual(validate(value, Defaults), [{"path": "$.internal", "code": "type"}])
