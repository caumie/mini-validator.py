import copy
import typing
import unittest
from dataclasses import dataclass
from typing import Annotated, TypedDict

import mini_validator as mv
from mini_validator import validate


class Employee(TypedDict):
    id: int


@dataclass(frozen=True)
class Item:
    id: int


class Payload(TypedDict):
    values: list[dict[str, int]]


class TestAPI(unittest.TestCase):
    def test_is_valid_stops_at_first_issue(self):
        seen = []

        def positive(value):
            seen.append(value)
            return value > 0

        schema = list[Annotated[int, mv.Check(positive)]]
        values = [1, 0, -1]
        self.assertFalse(mv.is_valid(values, schema))
        self.assertEqual(seen, [1, 0])
        self.assertEqual(len(mv.validate(values, schema)), 2)

    def test_is_valid_checks_unused_branches_before_values(self):
        with self.assertRaises(mv.SchemaError):
            mv.is_valid(1, int | list[int, str])

    def test_all_api_type_expressions(self):
        for schema, v in [
            (list[Employee], [{"id": 1}]),
            (int | str, "x"),
            (Annotated[int, mv.Range(minimum=1)], 1),
            (tuple[int, ...], (1, 2)),
            (dict[str, int], {"x": 1}),
            (None, None),
            (typing.Any, object()),
            (list[Item], [Item(1)]),
        ]:
            self.assertEqual(mv.validate(v, schema), [])
            self.assertTrue(mv.is_valid(v, schema))
            self.assertIs(mv.require(v, schema), v)

    def test_api_error_equivalence(self):
        for schema, v in [
            (list[Item], [{"id": 1}]),
            (Employee, {"id": "x"}),
            (int | str, []),
            (mv.StrictFloat, 1),
            (list[mv.StrictInt], [False]),
        ]:
            issues = mv.validate(v, schema)
            self.assertTrue(issues)
            self.assertFalse(mv.is_valid(v, schema))
            with self.assertRaises(mv.ValidationError) as ctx:
                mv.require(v, schema)
            self.assertEqual(ctx.exception.issues, issues)

    def test_no_dataclass_shape_or_check_on_dict(self):
        calls = []
        schema = Annotated[Item, mv.Check(lambda v: calls.append(v.id) or v.id > 0)]
        self.assertFalse(mv.is_valid({"id": 1}, schema))
        self.assertEqual(calls, [])
        self.assertTrue(mv.is_valid(Item(1), schema))
        self.assertEqual(calls, [1])
        for schema in (Annotated[Item, mv.Closed], Annotated[list[int], mv.Closed]):
            with self.assertRaises(mv.SchemaError):
                mv.validate({}, schema)

    def test_fresh_issue_list(self):
        a = mv.validate("1", int)
        a[0]["code"] = "changed"
        self.assertEqual(mv.validate("1", int), [{"path": "$", "code": "type"}])

    def test_no_mutation_success_or_failure(self):
        for value in [{"values": [{"n": 1}]}, {"values": [{"n": "bad"}]}]:
            before = copy.deepcopy(value)
            nested = value["values"][0]
            validate(value, Payload)
            self.assertEqual(value, before)
            self.assertIs(value["values"][0], nested)

    def test_shared_reference_is_not_cycle(self):
        value = {"values": [{"x": 1}]}
        self.assertEqual(validate([value, value], list[Payload]), [])

    def test_all_issues_consistent_across_apis(self):
        value = ["bad"] * 1500
        issues = mv.validate(value, list[int])
        self.assertEqual(len(issues), 1500)
        self.assertEqual(issues[-1]["path"], "$[1499]")
        self.assertFalse(mv.is_valid(value, list[int]))
        with self.assertRaises(mv.ValidationError) as caught:
            mv.require(value, list[int])
        self.assertEqual(caught.exception.issues, issues)
