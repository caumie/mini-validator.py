import typing
import unittest
from collections import UserDict, UserList
from typing import Annotated, Dict, FrozenSet, List, Set, Tuple

import mini_validator as mv
from mini_validator import Length, Pattern, Range, validate


class TestCollections(unittest.TestCase):
    @unittest.skipUnless(hasattr(typing, "TypeAliasType"), "requires Python 3.12")
    def test_recursive_list_cycle(self):
        namespace = {}
        exec("type Nested = list[Nested]", namespace)
        schema = namespace["Nested"]
        value = []
        value.append(value)
        expected = [{"path": "$[0]", "code": "cycle"}]
        self.assertEqual(validate(value, schema), expected)
        self.assertFalse(mv.is_valid(value, schema))
        with self.assertRaises(mv.ValidationError) as caught:
            mv.require(value, schema)
        self.assertEqual(caught.exception.issues, expected)

    def test_list_and_tuple_distinct(self):
        for schema, value in [
            (list[int], (1,)),
            (tuple[int, ...], [1]),
            (dict[str, int], [("x", 1)]),
        ]:
            self.assertEqual(validate(value, schema), [{"path": "$", "code": "type"}])

    def test_nested_lists(self):
        self.assertEqual(
            validate([[1, "2"], [None]], list[list[int]]),
            [{"path": "$[0][1]", "code": "type"}, {"path": "$[1][0]", "code": "type"}],
        )

    def test_empty_collections(self):
        for schema, value in [
            (list[int], []),
            (dict[str, int], {}),
            (tuple[int, ...], ()),
            (tuple[()], ()),
        ]:
            self.assertEqual(validate(value, schema), [])

    def test_list_length(self):
        schema = Annotated[list[int], Length(1, 2)]
        for value, ok in [([], False), ([1], True), ([1, 2], True), ([1, 2, 3], False)]:
            self.assertEqual(not validate(value, schema), ok)

    def test_elements_before_container_constraints(self):
        self.assertEqual(
            validate(["x"], Annotated[list[int], Length(0, 0)]), [{"path": "$[0]", "code": "type"}]
        )

    def test_fixed_tuple(self):
        schema = tuple[int, str]
        self.assertEqual(validate((1, "x"), schema), [])
        self.assertEqual(validate((1,), schema), [{"path": "$", "code": "length"}])
        self.assertEqual(validate((1, "x", 0), schema), [{"path": "$", "code": "length"}])
        self.assertEqual(
            validate(("1", 2), schema),
            [{"path": "$[0]", "code": "type"}, {"path": "$[1]", "code": "type"}],
        )

    def test_variadic_tuple(self):
        self.assertEqual(validate((1, None), tuple[int, ...]), [{"path": "$[1]", "code": "type"}])
        self.assertEqual(validate((1,), tuple[()]), [{"path": "$", "code": "length"}])

    def test_unparameterized_collections(self):
        for schema, value in [
            (list, [object()]),
            (List, [object()]),
            (dict, {1: object()}),
            (Dict, {1: object()}),
            (tuple, (object(),)),
            (Tuple, (object(),)),
        ]:
            self.assertEqual(validate(value, schema), [])

    def test_record_keys_and_values(self):
        key = Annotated[str, Pattern("[a-z]+")]
        val = Annotated[int, Range(0, 10)]
        self.assertEqual(validate({"a": 0, "b": 10}, dict[key, val]), [])
        self.assertEqual(
            validate({"A": -1, 1: "2"}, dict[key, val]),
            [
                {"path": "$.A", "code": "key.pattern"},
                {"path": "$.A", "code": "range"},
                {"path": "$[1]", "code": "key.type"},
                {"path": "$[1]", "code": "type"},
            ],
        )

    def test_record_nested(self):
        self.assertEqual(
            validate({"items": [1, "2"]}, dict[str, list[int]]),
            [{"path": "$.items[1]", "code": "type"}],
        )

    def test_abstract_collections(self):
        for schema, value, path in (
            (typing.Sequence[int], (1, "x"), "$[1]"),
            (typing.MutableSequence[int], UserList(["x"]), "$[0]"),
            (typing.Mapping[str, int], UserDict(x="x"), "$.x"),
            (typing.MutableMapping[str, int], {"x": "x"}, "$.x"),
            (typing.AbstractSet[int], frozenset({"x"}), "${0}"),
            (typing.MutableSet[int], {"x"}, "${0}"),
        ):
            with self.subTest(schema=schema):
                self.assertEqual(mv.validate(value, schema), [{"path": path, "code": "type"}])

    def test_iterator_is_not_consumed(self):
        values = iter([1])
        for schema in (typing.Iterator, typing.Iterable):
            self.assertIs(mv.require(values, schema), values)
        self.assertTrue(mv.is_valid(len, typing.Callable))
        for schema in (typing.Iterator[int], typing.Iterable[int], typing.Callable[[int], str]):
            with self.assertRaises(mv.SchemaError):
                mv.validate(values, schema)
        self.assertEqual(next(values), 1)

    def test_sets_and_frozensets(self):
        for schema, v in [
            (set[int], {1, 2}),
            (frozenset[int], frozenset({1, 2})),
            (Set[int], {1}),
            (FrozenSet[int], frozenset({1})),
            (Set, {"x"}),
            (FrozenSet, frozenset({"x"})),
        ]:
            self.assertIs(mv.require(v, schema), v)
        self.assertFalse(mv.is_valid({1}, frozenset[int]))
        self.assertEqual(mv.validate({"x"}, set[int]), [{"path": "${0}", "code": "type"}])
        self.assertFalse(mv.is_valid(frozenset({False}), frozenset[mv.StrictInt]))
        self.assertFalse(mv.is_valid(set(), Annotated[set[int], mv.Length(minimum=1)]))

    def test_container_subclasses_validate_items(self):
        class Items(list):
            pass

        self.assertEqual(mv.validate(Items(["bad"]), list[int]), [{"path": "$[0]", "code": "type"}])

    def test_any_explicitly_does_not_check_contents(self):
        from typing import Any

        self.assertTrue(mv.is_valid(["text"], list[Any]))
        self.assertFalse(mv.is_valid(["text"], list[float]))

    def test_cycle_in_finite_schema_fails_as_type_error(self):
        value = []
        value.append(value)
        self.assertEqual(validate(value, list[int]), [{"path": "$[0]", "code": "type"}])

    def test_record_special_keys_are_plain_data(self):
        value = {"__proto__": 1, "__class__": 2, "constructor": 3}
        self.assertEqual(validate(value, dict[str, int]), [])

    def test_deep_input(self):
        hint, value = int, 0
        for _ in range(102):
            hint, value = list[hint], [value]
        self.assertEqual(validate(value, hint), [])

    def test_large_collection(self):
        self.assertEqual(validate([1] * 120_000, list[int]), [])
