import unittest
from dataclasses import dataclass, field
from typing import Annotated, ClassVar, TypedDict, NotRequired
from mini_validator import validate, Loose, Length, Range


@dataclass
class Item:
    name: Annotated[str, Length(1, 10)]
    count: Annotated[int, Range(0, 10)]
    memo: str | None = None


class ItemDict(TypedDict):
    name: Annotated[str, Length(1, 10)]
    count: Annotated[int, Range(0, 10)]
    memo: NotRequired[str | None]

class Envelope(TypedDict):
    items: list[ItemDict]
    partial: Annotated[ItemDict, Loose]

class DefaultsDict(TypedDict):
    required_nullable: str | None
    flag: NotRequired[bool]
    tags: NotRequired[list[str]]


@dataclass
class Defaults:
    required_nullable: str | None
    flag: bool = False
    tags: list[str] = field(default_factory=list)
    internal: int = field(init=False, default=1)
    kind: ClassVar[str] = 'default'


@dataclass
class Child(Item):
    extra: int = 0


class TestObjects(unittest.TestCase):
    def setUp(self):
        self.data = {'name': 'pen', 'count': 1}

    def test_shape_and_instance(self):
        self.assertEqual(validate(Item, self.data), [{"path": "$", "code": "type"}])
        self.assertEqual(validate(Item, Item(**self.data)), [])
        self.assertEqual(validate(Item, ['pen', 1]), [{'path': '$', 'code': 'type'}])

    def test_unknown_keys_strict(self):
        self.assertEqual(validate(ItemDict, {**self.data, 'other': 1}), [{'path': '$.other', 'code': 'object.unknownKey'}])

    def test_missing_and_invalid_fields(self):
        self.assertEqual(validate(ItemDict, {'count': True, 'extra': 1}), [
            {'path': '$.extra', 'code': 'object.unknownKey'}, {'path': '$.name', 'code': 'object.missingKey'},
            {'path': '$.count', 'code': 'type'}])

    def test_explicit_null_not_missing(self):
        self.assertEqual(validate(ItemDict, {**self.data, 'memo': None}), [])
        self.assertEqual(validate(ItemDict, {**self.data, 'count': None}), [{'path': '$.count', 'code': 'type'}])

    def test_defaults_do_not_fill_input(self):
        data = {'required_nullable': None}
        self.assertEqual(validate(DefaultsDict, data), [])
        self.assertEqual(data, {'required_nullable': None})
        self.assertEqual(validate(DefaultsDict, {}), [{'path': '$.required_nullable', 'code': 'object.missingKey'}])

    def test_default_fields_when_present_are_checked(self):
        self.assertEqual(validate(DefaultsDict, {'required_nullable': None, 'flag': 0, 'tags': [1]}), [
            {'path': '$.flag', 'code': 'type'}, {'path': '$.tags[0]', 'code': 'type'}])

    def test_init_false_and_classvar_not_input_fields(self):
        self.assertEqual(validate(DefaultsDict, {'required_nullable': None, 'internal': 1, 'kind': 'default'}), [
            {'path': '$.internal', 'code': 'object.unknownKey'}, {'path': '$.kind', 'code': 'object.unknownKey'}])
        value = Defaults(None)
        value.internal = 'bad'
        self.assertEqual(validate(Defaults, value), [{'path': '$.internal', 'code': 'type'}])

    def test_missing_instance_attribute(self):
        value = Item('pen', 1)
        del value.name
        self.assertEqual(validate(Item, value), [{'path': '$.name', 'code': 'object.missingKey'}])

    def test_subclass_instance_only_schema_fields(self):
        value = Child('pen', 1, extra=3)
        self.assertEqual(validate(Item, value), [])
        self.assertEqual(validate(ItemDict, {**self.data, 'extra': 3}), [{'path': '$.extra', 'code': 'object.unknownKey'}])

    def test_nested_error_paths(self):
        self.assertEqual(validate(Envelope, {'items': [{'name': '', 'count': -1}], 'partial': {**self.data, 'x': 0}}), [
            {'path': '$.items[0].name', 'code': 'length'}, {'path': '$.items[0].count', 'code': 'range'}])

    def test_loose_unknown_ignored_not_removed(self):
        data = {**self.data, 'other': object()}
        extra = data['other']
        self.assertEqual(validate(Annotated[ItemDict, Loose], data), [])
        self.assertIs(data['other'], extra)

    def test_loose_missing_and_invalid_still_fail(self):
        self.assertEqual(validate(Annotated[ItemDict, Loose], {'count': '1', 'extra': 0}), [
            {'path': '$.name', 'code': 'object.missingKey'}, {'path': '$.count', 'code': 'type'}])

    def test_loose_scope_is_local(self):
        data = {'items': [{**self.data, 'x': 0}], 'partial': {**self.data, 'x': 0}, 'x': 0}
        self.assertEqual(validate(Annotated[Envelope, Loose], data), [
            {'path': '$.items[0].x', 'code': 'object.unknownKey'}])
        self.assertEqual(validate(Envelope, data), [
            {'path': '$.x', 'code': 'object.unknownKey'}, {'path': '$.items[0].x', 'code': 'object.unknownKey'}])

    def test_loose_list_items(self):
        self.assertEqual(validate(list[Annotated[ItemDict, Loose]], [{**self.data, 'x': 1}]), [])

    def test_loose_is_not_constructor(self):
        data = {**self.data, 'x': 1}
        self.assertEqual(validate(Annotated[ItemDict, Loose], data), [])
        with self.assertRaises(TypeError):
            Item(**data)
