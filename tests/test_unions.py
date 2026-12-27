import typing
import unittest
from typing import Annotated, Literal, Optional, TypedDict, Union

import mini_validator as mv


class A(TypedDict):
    kind: Literal["a"]
    value: int


class B(TypedDict):
    kind: Literal["b"]
    value: str


class TestUnions(unittest.TestCase):
    @unittest.skipUnless(hasattr(typing, "TypeAliasType"), "requires Python 3.12")
    def test_recursive_sequence_stops_on_single_characters(self):
        namespace = {"Sequence": typing.Sequence}
        exec("type Tree = int | Sequence[Tree]", namespace)
        schema = namespace["Tree"]
        self.assertTrue(mv.is_valid([1, [2]], schema))
        for value in ("x", "あ", "日本語"):
            with self.subTest(value=value):
                self.assertEqual(mv.validate(value, schema), [{"path": "$", "code": "union"}])

    @unittest.skipUnless(hasattr(typing, "TypeAliasType"), "requires Python 3.12")
    def test_cycle_only_rejects_the_recursive_branch(self):
        namespace = {}
        exec("type Tree = list[Tree] | list", namespace)
        value = []
        value.append(value)
        self.assertTrue(mv.is_valid(value, namespace["Tree"]))

    def test_failed_branch_releases_shared_child(self):
        child = list[int]
        shared = ["bad"]
        schema = tuple[child | list[str], child]
        self.assertEqual(
            mv.validate((shared, shared), schema), [{"path": "$[1][0]", "code": "type"}]
        )

    def test_union_branches(self):
        for schema in [int | str, Union[int, str]]:
            self.assertEqual(mv.validate(1, schema), [])
            self.assertEqual(mv.validate("1", schema), [])
            self.assertEqual(mv.validate(None, schema)[0]["code"], "union")

    def test_union_shapes(self):
        self.assertEqual(mv.validate({"kind": "b", "value": "x"}, A | B), [])
        self.assertEqual(mv.validate({"kind": "a", "value": "x"}, A | B)[0]["code"], "union")
        self.assertEqual(mv.validate([{"kind": "x"}], list[A | B])[0]["path"], "$[0]")

    def test_optional(self):
        for schema in [Optional[str], str | None]:
            self.assertEqual(mv.validate(None, schema), [])
            self.assertEqual(mv.validate("", schema), [])
            self.assertEqual(mv.validate(1, schema)[0]["code"], "union")

    def test_union_short_circuit(self):
        called = []

        def predicate(v):
            called.append(v)
            return True

        schema = int | Annotated[int, mv.Check(predicate)]
        self.assertEqual(mv.validate(1, schema), [])
        self.assertEqual(called, [])

    def test_union_of_collections(self):
        schema = list[int] | list[str]
        self.assertEqual(mv.validate(["x", "y"], schema), [])
        self.assertEqual(mv.validate([1, "x"], schema), [{"path": "$", "code": "union"}])
