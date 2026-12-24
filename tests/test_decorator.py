import inspect
import unittest
from dataclasses import dataclass, field, replace, asdict, FrozenInstanceError
from datetime import date
from typing import Annotated, TypedDict
from mini_validator import Range, Check, SchemaError, ValidationError, validated, validate, require, is_valid


@validated
@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date

    def __post_init__(self):
        if self.start > self.end:
            raise ValueError('invalid period')


class TestDecorator(unittest.TestCase):
    def test_post_init_relation_standard(self):
        a, b = date(2026, 1, 1), date(2026, 2, 1)
        period = Period(a, b)
        self.assertEqual(asdict(period), {'start': a, 'end': b})
        self.assertIs(require(Period, period), period)
        with self.assertRaisesRegex(ValueError, 'invalid period') as ctx:
            Period(b, a)
        self.assertNotIsInstance(ctx.exception, ValidationError)
        with self.assertRaises(ValueError):
            replace(period, start=date(2027, 1, 1))

    def test_precheck_before_user_hook(self):
        with self.assertRaises(ValidationError) as ctx:
            Period('bad', date(2026, 1, 1))
        self.assertEqual(ctx.exception.issues, [{'path': '$.start', 'code': 'type'}])

    def test_validate_does_not_call_post_init(self):
        a, b = date(2026, 1, 1), date(2026, 2, 1)
        self.assertEqual(validate(Period, {'start': b, 'end': a}), [])
        fake = object.__new__(Period)
        object.__setattr__(fake, 'start', b)
        object.__setattr__(fake, 'end', a)
        self.assertTrue(is_valid(fake, Period))

    def test_derived_fields_checked_after_hook(self):
        @validated
        @dataclass(frozen=True, slots=True)
        class Item:
            count: Annotated[int, Range(1, 5)]
            doubled: Annotated[int, Range(1, 8)] = field(init=False)

            def __post_init__(self):
                object.__setattr__(self, 'doubled', 2 * self.count)

        self.assertEqual(Item(3).doubled, 6)
        with self.assertRaises(ValidationError) as ctx:
            Item(5)
        self.assertEqual(ctx.exception.issues, [{'path': '$.doubled', 'code': 'range'}])
        with self.assertRaises(ValidationError):
            Item('bad')

    def test_uninitialized_field_fails_final_check(self):
        @validated
        @dataclass
        class Item:
            missing: int = field(init=False)
        with self.assertRaises(ValidationError) as ctx:
            Item()
        self.assertEqual(ctx.exception.issues, [{'path': '$.missing', 'code': 'object.missingKey'}])

    def test_post_init_mutation_detected(self):
        @validated
        @dataclass
        class Item:
            count: int
            def __post_init__(self):
                self.count = 'bad'
        with self.assertRaises(ValidationError):
            Item(1)

    def test_inherited_hook_and_child_fields(self):
        seen = []
        @validated
        @dataclass
        class Parent:
            x: int
            def __post_init__(self):
                seen.append(self.x)
        @validated
        @dataclass
        class Child(Parent):
            y: int
        self.assertEqual(Child(1, 2).y, 2)
        self.assertEqual(seen, [1])
        with self.assertRaises(ValidationError):
            Child(1, 'bad')
        self.assertEqual(seen, [1])

    def test_overridden_hook_no_super_needed_for_validation(self):
        @validated
        @dataclass
        class Parent:
            x: int
            def __post_init__(self):
                raise AssertionError('overridden hook should not be called')
        @validated
        @dataclass
        class Child(Parent):
            y: int
            def __post_init__(self):
                pass
        self.assertEqual(Child(1, 2).x, 1)
        with self.assertRaises(ValidationError):
            Child('bad', 2)

    def test_explicit_super_calls_original_hook_once(self):
        seen = []
        @validated
        @dataclass
        class Parent:
            x: int
            def __post_init__(self):
                seen.append('parent')
        @validated
        @dataclass
        class Child(Parent):
            y: int
            def __post_init__(self):
                super().__post_init__()
                seen.append('child')
        Child(1, 2)
        self.assertEqual(seen, ['parent', 'child'])

    def test_undecorated_child_not_guaranteed(self):
        @validated
        @dataclass
        class Parent:
            x: int
        @dataclass
        class Child(Parent):
            y: int
        obj = Child(1, 'bad')
        self.assertFalse(is_valid(obj, Child))

    def test_identity_signature_slots_and_idempotency(self):
        @dataclass(frozen=True, slots=True, kw_only=True)
        class Item:
            x: int = 1
        before = inspect.signature(Item)
        self.assertIs(validated(Item), Item)
        init = Item.__init__
        self.assertIs(validated(Item), Item)
        self.assertIs(Item.__init__, init)
        self.assertEqual(inspect.signature(Item), before)
        obj = Item()
        self.assertFalse(hasattr(obj, '__dict__'))
        self.assertEqual(replace(obj, x=2).x, 2)
        with self.assertRaises(FrozenInstanceError):
            obj.x = 3
        with self.assertRaises(ValidationError):
            Item(x='bad')

    def test_wrong_order_non_dataclass_typeddict_and_init_false(self):
        class Payload(TypedDict):
            x: int
        @dataclass(init=False)
        class NoInit:
            x: int
        for cls in (Payload, object, NoInit, object()):
            with self.subTest(cls=cls), self.assertRaises(SchemaError):
                validated(cls)
        with self.assertRaises(SchemaError):
            @dataclass
            @validated
            class WrongOrder:
                x: int

    def test_custom_init_final_validation(self):
        @validated
        @dataclass(init=False)
        class Item:
            x: int
            def __init__(self, x):
                self.x = x
        self.assertEqual(Item(1).x, 1)
        with self.assertRaises(ValidationError):
            Item('bad')

    def test_checks_are_not_called_on_bad_types(self):
        calls = []
        @validated
        @dataclass
        class Item:
            x: Annotated[int, Check(lambda x: calls.append(x) or True)]
            def __post_init__(self):
                pass
        with self.assertRaises(ValidationError):
            Item('bad')
        self.assertEqual(calls, [])
        Item(1)
        self.assertEqual(calls, [1, 1])

    def test_custom_init_non_none_rejected(self):
        @validated
        @dataclass(init=False)
        class Item:
            x: int
            def __init__(self):
                self.x = 1
                return 1
        with self.assertRaises(TypeError):
            Item()
