"""Regressions for the small, strict responsibility boundary."""
import unittest
from dataclasses import dataclass
from typing import Annotated, TypedDict
import mini_validator as mv


class Record(TypedDict):
    id: int


class TestSmall(unittest.TestCase):
    def test_container_subclasses_cannot_hide_items(self):
        class HiddenList(list):
            def __iter__(self):
                raise AssertionError('iteration must not run')
        class HiddenDict(dict):
            def items(self):
                raise AssertionError('items must not run')
        class HiddenTuple(tuple):
            def __iter__(self):
                raise AssertionError('iteration must not run')
        class HiddenSet(set):
            def __iter__(self):
                raise AssertionError('iteration must not run')
        for schema, value in [(list[int], HiddenList(['bad'])),
                              (dict[str, int], HiddenDict(id='bad')),
                              (Record, HiddenDict(id='bad')),
                              (tuple[int, ...], HiddenTuple(('bad',))),
                              (set[int], HiddenSet({'bad'}))]:
            self.assertEqual(mv.validate(schema, value), [{'path': '$', 'code': 'type'}])

    def test_dataclass_class_spoof_rejected(self):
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
        self.assertFalse(mv.is_valid(fake, Item))

    def test_hostile_key_repr_never_used(self):
        class Key:
            def __repr__(self):
                raise AssertionError('repr must not run')
        key = Key()
        self.assertEqual(mv.validate(dict[str, int], {key: 1}),
                         [{'path': '$[<key>]', 'code': 'key.type'}])
        self.assertEqual(mv.validate(Annotated[Record, mv.Loose], {key: 1, 'id': 1}),
                         [{'path': '$[<key>]', 'code': 'key.type'}])

    def test_large_keys_have_bounded_paths(self):
        for key in ('a' * 10000, 10**5000):
            issues = mv.validate(dict[object, int], {key: 'bad'})
            self.assertEqual(len(issues), 1)
            self.assertLess(len(issues[0]['path']), 120)

    def test_post_init_is_not_replaced(self):
        @dataclass
        class Item:
            id: int
            def __post_init__(self):
                self.id = int(self.id)
        hook = Item.__post_init__
        mv.validated(Item)
        self.assertIs(Item.__post_init__, hook)
        self.assertEqual(Item('1').id, 1)

    def test_user_exception_propagates_unchanged(self):
        error = RuntimeError('user code')
        @mv.validated
        @dataclass
        class Item:
            id: int
            def __post_init__(self):
                raise error
        with self.assertRaises(RuntimeError) as caught:
            Item('bad')
        self.assertIs(caught.exception, error)

    def test_custom_child_calls_base_init_only_checks_finished_child(self):
        calls = []
        @mv.validated
        @dataclass
        class Parent:
            id: Annotated[int, mv.Check(lambda v: calls.append(v) or True)]
        @mv.validated
        @dataclass(init=False)
        class Child(Parent):
            name: str
            def __init__(self, id, name):
                super().__init__(id)
                self.name = name
        self.assertEqual(Child(1, 'ok').name, 'ok')
        self.assertEqual(calls, [1])
        with self.assertRaises(mv.ValidationError):
            Child(2, 3)

    def test_limits_consistent_across_apis(self):
        value = ['bad'] * 1001
        issues = mv.validate(list[int], value)
        self.assertEqual(issues, [{'path': '$', 'code': 'limit.issues'}])
        self.assertFalse(mv.is_valid(value, list[int]))
        with self.assertRaises(mv.ValidationError) as caught:
            mv.require(list[int], value)
        self.assertEqual(caught.exception.issues, issues)

    def test_any_explicitly_does_not_check_contents(self):
        from typing import Any
        self.assertTrue(mv.is_valid([float('nan')], list[Any]))
        self.assertFalse(mv.is_valid([float('nan')], list[float]))

    def test_missing_field_annotation_is_schema_error(self):
        @dataclass
        class Item:
            id: int
        del Item.__annotations__['id']
        with self.assertRaises(mv.SchemaError):
            mv.validate(Item, Item(1))

    def test_strict_float_metadata_misuse(self):
        from typing import get_args
        _, marker = get_args(mv.StrictFloat)
        with self.assertRaises(mv.SchemaError):
            mv.validate(Annotated[int, marker], 1)

    def test_unresolved_type_alias(self):
        import typing
        if not hasattr(typing, 'TypeAliasType'):
            self.skipTest('requires Python 3.12')
        ns = {}
        exec('type MissingAlias = NameThatDoesNotExist', ns)
        with self.assertRaises(mv.SchemaError):
            mv.validate(ns['MissingAlias'], 1)
