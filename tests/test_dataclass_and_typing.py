import unittest
from dataclasses import dataclass, field, FrozenInstanceError, replace
from typing import Annotated
from mini_validator import validate, is_valid, validated, ValidationError, Range, Length, Loose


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


@validated
@dataclass
class InvalidDefault:
    number: int = 'bad'


@validated
@dataclass
class Hook:
    number: int
    def __post_init__(self):
        pass


@validated
@dataclass
class HookWithoutValidation:
    number: int
    def __post_init__(self):
        pass


class TestDataclassAndTyping(unittest.TestCase):
    def test_constructor_keeps_actual_type(self):
        value = User(1, 'a')
        self.assertIs(type(value), User)
        self.assertIs(type(value.id), int)
        self.assertIs(type(value.name), str)
        self.assertTrue(is_valid(value, User))

    def test_shape_is_not_type_guard(self):
        raw = {'id': 1, 'name': 'a'}
        self.assertEqual(validate(User, raw), [{"path": "$", "code": "type"}])
        self.assertFalse(is_valid(raw, User))
        self.assertTrue(is_valid(User(**raw), User))

    def test_type_guard_validates_constraints(self):
        value = object.__new__(User)
        object.__setattr__(value, 'id', 0)
        object.__setattr__(value, 'name', 'a')
        self.assertIsInstance(value, User)
        self.assertFalse(is_valid(value, User))

    def test_constructor_error_aggregation(self):
        with self.assertRaises(ValidationError) as ctx:
            User(0, '')
        self.assertEqual(ctx.exception.issues, [{'path': '$.id', 'code': 'range'}, {'path': '$.name', 'code': 'length'}])
        self.assertIsInstance(ctx.exception, ValueError)
        self.assertEqual(str(ctx.exception), '$.id: range; $.name: length')

    def test_nested_runtime_requires_instance(self):
        with self.assertRaises(ValidationError) as ctx:
            Group(({'id': 1, 'name': 'a'},))
        self.assertEqual(ctx.exception.issues, [{'path': '$.users[0]', 'code': 'type'}])
        self.assertTrue(is_valid(Group((User(1, 'a'),)), Group))

    def test_instance_validation_does_not_accept_dict_fields(self):
        value = object.__new__(Group)
        object.__setattr__(value, 'users', ({'id': 1, 'name': 'a'},))
        self.assertFalse(is_valid(value, Group))
        self.assertEqual(validate(Group, value), [{'path': '$.users[0]', 'code': 'type'}])

    def test_frozen_and_replace(self):
        value = User(1, 'a')
        with self.assertRaises(FrozenInstanceError):
            value.id = 2
        self.assertEqual(replace(value, id=2).id, 2)
        with self.assertRaises(ValidationError):
            replace(value, id=0)

    def test_frozen_is_shallow(self):
        value = MutableContents([1])
        value.values.append('bad')
        self.assertFalse(is_valid(value, MutableContents))

    def test_default_checked_when_instantiated(self):
        self.assertEqual(validate(InvalidDefault, {}), [{"path": "$", "code": "type"}])
        with self.assertRaises(ValidationError):
            InvalidDefault()

    def test_custom_post_init_needs_no_super(self):
        with self.assertRaises(ValidationError):
            Hook('bad')
        with self.assertRaises(ValidationError):
            HookWithoutValidation('bad')
