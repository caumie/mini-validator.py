import inspect
import unittest
from dataclasses import FrozenInstanceError, InitVar, asdict, dataclass, field, replace
from datetime import date
from typing import Annotated, TypedDict

import mini_validator as mv
from mini_validator import (
    Check,
    Length,
    Range,
    SchemaError,
    ValidationError,
    is_valid,
    require,
    validate,
    validated,
)


@validated
@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date

    def __post_init__(self):
        if self.start > self.end:
            raise ValueError("invalid period")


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
@dataclass
class InvalidDefault:
    number: int = "bad"


class TestDecorator(unittest.TestCase):
    def test_post_init_relation_standard(self):
        a, b = date(2026, 1, 1), date(2026, 2, 1)
        period = Period(a, b)
        self.assertEqual(asdict(period), {"start": a, "end": b})
        self.assertIs(require(period, Period), period)
        with self.assertRaisesRegex(ValueError, "invalid period") as ctx:
            Period(b, a)
        self.assertNotIsInstance(ctx.exception, ValidationError)
        with self.assertRaises(ValueError):
            replace(period, start=date(2027, 1, 1))

    def test_python_hook_error_propagates_before_validation(self):
        with self.assertRaises(TypeError):
            Period("bad", date(2026, 1, 1))

    def test_validate_does_not_call_post_init(self):
        a, b = date(2026, 1, 1), date(2026, 2, 1)
        self.assertEqual(validate({"start": b, "end": a}, Period), [{"path": "$", "code": "type"}])
        fake = object.__new__(Period)
        object.__setattr__(fake, "start", b)
        object.__setattr__(fake, "end", a)
        self.assertTrue(is_valid(fake, Period))

    def test_derived_fields_checked_after_hook(self):
        @validated
        @dataclass(frozen=True, slots=True)
        class Item:
            count: Annotated[int, Range(1, 5)]
            doubled: Annotated[int, Range(1, 8)] = field(init=False)

            def __post_init__(self):
                object.__setattr__(self, "doubled", 2 * self.count)

        self.assertEqual(Item(3).doubled, 6)
        with self.assertRaises(ValidationError) as ctx:
            Item(5)
        self.assertEqual(ctx.exception.issues, [{"path": "$.doubled", "code": "range"}])
        with self.assertRaises(ValidationError):
            Item("bad")

    def test_uninitialized_field_fails_final_check(self):
        @validated
        @dataclass
        class Item:
            missing: int = field(init=False)

        with self.assertRaises(ValidationError) as ctx:
            Item()
        self.assertEqual(ctx.exception.issues, [{"path": "$.missing", "code": "object.missingKey"}])

    def test_post_init_mutation_detected(self):
        @validated
        @dataclass
        class Item:
            count: int

            def __post_init__(self):
                self.count = "bad"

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
            Child(1, "bad")
        self.assertEqual(seen, [1, 1])

    def test_overridden_hook_no_super_needed_for_validation(self):
        @validated
        @dataclass
        class Parent:
            x: int

            def __post_init__(self):
                raise AssertionError("overridden hook should not be called")

        @validated
        @dataclass
        class Child(Parent):
            y: int

            def __post_init__(self):
                pass

        self.assertEqual(Child(1, 2).x, 1)
        with self.assertRaises(ValidationError):
            Child("bad", 2)

    def test_explicit_super_calls_original_hook_once(self):
        seen = []

        @validated
        @dataclass
        class Parent:
            x: int

            def __post_init__(self):
                seen.append("parent")

        @validated
        @dataclass
        class Child(Parent):
            y: int

            def __post_init__(self):
                super().__post_init__()
                seen.append("child")

        Child(1, 2)
        self.assertEqual(seen, ["parent", "child"])

    def test_undecorated_child_not_guaranteed(self):
        @validated
        @dataclass
        class Parent:
            x: int

        @dataclass
        class Child(Parent):
            y: int

        obj = Child(1, "bad")
        self.assertFalse(is_valid(obj, Child))

    def test_identity_signature_slots_and_repeated_wrapping(self):
        @dataclass(frozen=True, slots=True, kw_only=True)
        class Item:
            x: int = 1

        before = inspect.signature(Item)
        self.assertIs(validated(Item), Item)
        init = Item.__init__
        self.assertIs(validated(Item), Item)
        self.assertIs(Item.__init__.__wrapped__, init)
        self.assertEqual(inspect.signature(Item), before)
        obj = Item()
        self.assertFalse(hasattr(obj, "__dict__"))
        self.assertEqual(replace(obj, x=2).x, 2)
        with self.assertRaises(FrozenInstanceError):
            obj.x = 3
        with self.assertRaises(ValidationError):
            Item(x="bad")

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
            Item("bad")

    def test_checks_are_not_called_on_bad_types(self):
        calls = []

        @validated
        @dataclass
        class Item:
            x: Annotated[int, Check(lambda x: calls.append(x) or True)]

            def __post_init__(self):
                pass

        with self.assertRaises(ValidationError):
            Item("bad")
        self.assertEqual(calls, [])
        Item(1)
        self.assertEqual(calls, [1])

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

    def test_constructor_keeps_actual_type(self):
        value = User(1, "a")
        self.assertIs(type(value), User)
        self.assertIs(type(value.id), int)
        self.assertIs(type(value.name), str)
        self.assertTrue(is_valid(value, User))

    def test_constructor_error_aggregation(self):
        with self.assertRaises(ValidationError) as ctx:
            User(0, "")
        self.assertEqual(
            ctx.exception.issues,
            [{"path": "$.id", "code": "range"}, {"path": "$.name", "code": "length"}],
        )
        self.assertIsInstance(ctx.exception, ValueError)
        self.assertEqual(str(ctx.exception), "$.id: range; $.name: length")

    def test_nested_runtime_requires_instance(self):
        with self.assertRaises(ValidationError) as ctx:
            Group(({"id": 1, "name": "a"},))
        self.assertEqual(ctx.exception.issues, [{"path": "$.users[0]", "code": "type"}])
        self.assertTrue(is_valid(Group((User(1, "a"),)), Group))

    def test_frozen_and_replace(self):
        value = User(1, "a")
        with self.assertRaises(FrozenInstanceError):
            value.id = 2
        self.assertEqual(replace(value, id=2).id, 2)
        with self.assertRaises(ValidationError):
            replace(value, id=0)

    def test_default_checked_when_instantiated(self):
        self.assertEqual(validate({}, InvalidDefault), [{"path": "$", "code": "type"}])
        with self.assertRaises(ValidationError):
            InvalidDefault()

    def test_post_init_is_not_replaced(self):
        @dataclass
        class Item:
            id: int

            def __post_init__(self):
                self.id = int(self.id)

        hook = Item.__post_init__
        mv.validated(Item)
        self.assertIs(Item.__post_init__, hook)
        self.assertEqual(Item("1").id, 1)

    def test_user_exception_propagates_unchanged(self):
        error = RuntimeError("user code")

        @mv.validated
        @dataclass
        class Item:
            id: int

            def __post_init__(self):
                raise error

        with self.assertRaises(RuntimeError) as caught:
            Item("bad")
        self.assertIs(caught.exception, error)

    def test_custom_child_calls_base_init_checks_both(self):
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

        self.assertEqual(Child(1, "ok").name, "ok")
        self.assertEqual(calls, [1, 1])
        with self.assertRaises(mv.ValidationError):
            Child(2, 3)

    def test_float_dataclass(self):
        @mv.validated
        @dataclass(frozen=True)
        class Numbers:
            normal: float
            exact: mv.StrictFloat

        obj = Numbers(1.0, 2.0)
        self.assertIs(type(obj.normal), float)
        self.assertIs(type(obj.exact), float)
        with self.assertRaises(mv.ValidationError):
            Numbers(1.0, 2)

    def test_invalid_default_factory_and_replace(self):
        @mv.validated
        @dataclass(frozen=True)
        class Bag:
            values: list[int] = field(default_factory=lambda: ["bad"])

        with self.assertRaises(mv.ValidationError):
            Bag()
        with self.assertRaises(mv.ValidationError):
            replace(Bag([1]), values=["bad"])

    def test_initvar_left_to_python(self):
        seen = []

        @mv.validated
        @dataclass(frozen=True, slots=True)
        class Data:
            raw: InitVar[Annotated[int, mv.Range(minimum=1)]] = 2
            derived: int = field(init=False)

            def __post_init__(self, raw):
                seen.append(raw)
                object.__setattr__(self, "derived", raw * 2)

        self.assertEqual(Data().derived, 4)
        self.assertEqual(Data(0).derived, 0)
        with self.assertRaises(mv.ValidationError):
            Data("bad")
        self.assertEqual(seen, [2, 0, "bad"])
        self.assertTrue(mv.is_valid(Data(3), Data))
