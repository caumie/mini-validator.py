"""Regression tests for the unified validation policy."""
import math
import unittest
import typing
from dataclasses import dataclass, field, InitVar, replace
from decimal import Decimal
from unittest.mock import patch
from typing import Annotated, NewType, TypedDict, Set, FrozenSet
import mini_validator as mv


class Employee(TypedDict):
    id: int


@dataclass(frozen=True)
class Item:
    id: int


if hasattr(typing, 'TypeAliasType'):
    exec('type Positive = Annotated[int, mv.Range(minimum=1)]\n'
         'type Tree = int | list[Tree]\n'
         'type Exact = mv.StrictFloat\n'
         'type AliasDict = Employee\n'
         'type GenericAlias[T] = list[T]\n'
         'type BadAlias = BadAlias\n')


class TestUnifiedPolicy(unittest.TestCase):
    def test_float_accepts_int_without_conversion(self):
        for v in (0, 1, -1, 10**1000, 0.0, -0.0, 1.5):
            self.assertIs(mv.require(float, v), v)
        for v in (True, False, '1', Decimal('1'), 1j):
            self.assertFalse(mv.is_valid(v, float))
        for v in (math.nan, math.inf, -math.inf):
            self.assertEqual(mv.validate(float, v)[0]['code'], 'finite')

    def test_strict_float(self):
        self.assertEqual(mv.require(mv.StrictFloat, 1.25), 1.25)
        for v in (1, True, math.nan, math.inf, -math.inf):
            self.assertFalse(mv.is_valid(v, mv.StrictFloat))
        calls = []
        schema = Annotated[mv.StrictFloat, mv.Check(lambda v: calls.append(v) or v.is_integer())]
        self.assertEqual(mv.validate(schema, 1), [{'path': '$', 'code': 'type'}])
        self.assertEqual(calls, [])
        self.assertTrue(mv.is_valid(2.0, schema))
        self.assertEqual(calls, [2.0])

    def test_float_dataclass(self):
        @mv.validated
        @dataclass(frozen=True)
        class Numbers:
            normal: float
            exact: mv.StrictFloat
        obj = Numbers(1, 2.0)
        self.assertIs(type(obj.normal), int)
        self.assertIs(type(obj.exact), float)
        with self.assertRaises(mv.ValidationError):
            Numbers(1, 2)

    def test_all_api_type_expressions(self):
        for schema, v in [(list[Employee], [{'id': 1}]), (int | str, 'x'),
                          (Annotated[int, mv.Range(minimum=1)], 1),
                          (tuple[int, ...], (1, 2)), (dict[str, int], {'x': 1}),
                          (None, None), (typing.Any, object()), (list[Item], [Item(1)])]:
            self.assertEqual(mv.validate(schema, v), [])
            self.assertTrue(mv.is_valid(v, schema))
            self.assertIs(mv.require(schema, v), v)

    def test_api_error_equivalence(self):
        for schema, v in [(list[Item], [{'id': 1}]), (Employee, {'id': 'x'}),
                          (int | str, []), (mv.StrictFloat, 1), (list[int], [False])]:
            issues = mv.validate(schema, v)
            self.assertTrue(issues)
            self.assertFalse(mv.is_valid(v, schema))
            with self.assertRaises(mv.ValidationError) as ctx:
                mv.require(schema, v)
            self.assertEqual(ctx.exception.issues, issues)

    def test_no_dataclass_shape_or_check_on_dict(self):
        calls = []
        schema = Annotated[Item, mv.Check(lambda v: calls.append(v.id) or v.id > 0)]
        self.assertFalse(mv.is_valid({'id': 1}, schema))
        self.assertEqual(calls, [])
        self.assertTrue(mv.is_valid(Item(1), schema))
        self.assertEqual(calls, [1])
        for schema in (Annotated[Item, mv.Loose], Annotated[list[int], mv.Loose]):
            with self.assertRaises(mv.SchemaError):
                mv.validate(schema, {})

    def test_range_one_sided(self):
        for v, ok in ((-1, False), (0, True), (10**1000, True)):
            self.assertEqual(mv.is_valid(v, Annotated[int, mv.Range(minimum=0)]), ok)
        self.assertTrue(mv.is_valid(Decimal('-1'), Annotated[Decimal, mv.Range(maximum=0)]))
        self.assertFalse(mv.is_valid(1, Annotated[float, mv.Range(maximum=0)]))

    def test_length_one_sided(self):
        self.assertTrue(mv.is_valid('a', Annotated[str, mv.Length(minimum=1)]))
        self.assertFalse(mv.is_valid('', Annotated[str, mv.Length(minimum=1)]))
        self.assertTrue(mv.is_valid([], Annotated[list[int], mv.Length(maximum=0)]))
        self.assertFalse(mv.is_valid([1], Annotated[list[int], mv.Length(maximum=0)]))
        for factory in (mv.Range, mv.Length):
            with self.assertRaises(ValueError):
                factory()
            with self.assertRaises(ValueError):
                factory(maximum=True)

    def test_unknown_metadata_ignored_even_unhashable(self):
        schema = Annotated[int, {'other': 'metadata'}, mv.Range(minimum=0)]
        self.assertEqual(mv.require(schema, 1), 1)
        self.assertEqual(mv.validate(schema, -1)[0]['code'], 'range')
        self.assertEqual(mv.validate(Annotated[str, 'description'], 1)[0]['code'], 'type')

    def test_sets_and_frozensets(self):
        for schema, v in [(set[int], {1, 2}), (frozenset[int], frozenset({1, 2})),
                          (Set[int], {1}), (FrozenSet[int], frozenset({1})),
                          (Set, {'x'}), (FrozenSet, frozenset({'x'}))]:
            self.assertIs(mv.require(schema, v), v)
        self.assertFalse(mv.is_valid({1}, frozenset[int]))
        self.assertEqual(mv.validate(set[int], {'x'}), [{'path': '${0}', 'code': 'type'}])
        self.assertFalse(mv.is_valid(frozenset({False}), frozenset[int]))
        self.assertFalse(mv.is_valid(set(), Annotated[set[int], mv.Length(minimum=1)]))

    def test_newtype_requires_explicit_branding(self):
        EmployeeId = NewType('EmployeeId', int)
        with self.assertRaises(mv.SchemaError):
            mv.require(EmployeeId, 2)
        with self.assertRaises(mv.SchemaError):
            mv.validate(list[EmployeeId], [])
        self.assertEqual(EmployeeId(mv.require(int, 2)), 2)

    @unittest.skipUnless(hasattr(typing, 'TypeAliasType'), 'requires Python 3.12')
    def test_type_statement_aliases(self):
        self.assertEqual(mv.require(Positive, 1), 1)
        self.assertFalse(mv.is_valid(0, Positive))
        with self.assertRaises(mv.SchemaError):
            mv.validate(Tree, [])
        self.assertFalse(mv.is_valid(1, Exact))
        self.assertTrue(mv.is_valid({'id': 1, 'extra': 2}, Annotated[AliasDict, mv.Loose]))
        for schema in (GenericAlias, GenericAlias[int], BadAlias):
            with self.assertRaises(mv.SchemaError):
                mv.validate(schema, [])

    def test_union_diagnostics_and_budget(self):
        self.assertEqual(mv.validate(int | str, []), [{'path': '$', 'code': 'union'}])
        self.assertEqual(mv.validate(list[int] | list[str], ['x']*1001), [])
        self.assertEqual(mv.validate(list[int] | list[str], [None]*1001), [{'path': '$', 'code': 'union'}])
        self.assertEqual(mv.validate(list[int] | list[str], ['x']*100_000)[0]['code'], 'limit.nodes')

    def test_field_hints_reused_only_within_one_call(self):
        with patch.object(mv, 'get_type_hints', wraps=typing.get_type_hints) as hints:
            self.assertTrue(mv.is_valid([{'id': 1}]*4, list[Employee]))
            self.assertEqual(hints.call_count, 1)
            self.assertTrue(mv.is_valid({'id': 1}, Employee))
            self.assertEqual(hints.call_count, 2)
        self.assertFalse(hasattr(mv, 'clear_schema_cache'))

    def test_changed_annotation_is_seen_immediately(self):
        @dataclass
        class Changing:
            value: int
        self.assertTrue(mv.is_valid(Changing(1), Changing))
        Changing.__annotations__['value'] = str
        self.assertFalse(mv.is_valid(Changing(1), Changing))
        self.assertTrue(mv.is_valid(Changing('x'), Changing))

    def test_invalid_default_factory_and_replace(self):
        @mv.validated
        @dataclass(frozen=True)
        class Bag:
            values: list[int] = field(default_factory=lambda: ['bad'])
        with self.assertRaises(mv.ValidationError):
            Bag()
        with self.assertRaises(mv.ValidationError):
            replace(Bag([1]), values=['bad'])

    def test_initvar_left_to_python(self):
        seen = []
        @mv.validated
        @dataclass(frozen=True, slots=True)
        class Data:
            raw: InitVar[Annotated[int, mv.Range(minimum=1)]] = 2
            derived: int = field(init=False)
            def __post_init__(self, raw):
                seen.append(raw)
                object.__setattr__(self, 'derived', raw * 2)
        self.assertEqual(Data().derived, 4)
        self.assertEqual(Data(0).derived, 0)
        with self.assertRaises(mv.ValidationError):
            Data('bad')
        self.assertEqual(seen, [2, 0, 'bad'])
        self.assertTrue(mv.is_valid(Data(3), Data))

