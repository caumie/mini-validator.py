import unittest
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Optional, Union
import mini_validator as mv


@dataclass
class A:
    kind: Literal['a']
    value: int


@dataclass
class B:
    kind: Literal['b']
    value: str


class TestUnionAndAPI(unittest.TestCase):
    def test_public_api(self):
        self.assertEqual(set(mv.__all__), {'validate', 'is_valid', 'validated', 'ValidationError', 'Issue', 'Loose', 'Check', 'Length', 'Range', 'Pattern', 'SchemaError', 'require'})
        for name in mv.__all__:
            self.assertTrue(hasattr(mv, name))

    def test_union_branches(self):
        for schema in [int | str, Union[int, str]]:
            self.assertEqual(mv.validate(schema, 1), [])
            self.assertEqual(mv.validate(schema, '1'), [])
            self.assertEqual(mv.validate(schema, True), [{'path': '$', 'code': 'union'}])

    def test_union_shapes(self):
        self.assertEqual(mv.validate(A | B, {'kind': 'b', 'value': 'x'}), [])
        self.assertEqual(mv.validate(A | B, {'kind': 'a', 'value': 'x'}), [{'path': '$', 'code': 'union'}])
        self.assertEqual(mv.validate(list[A | B], [{'kind': 'x'}]), [{'path': '$[0]', 'code': 'union'}])

    def test_optional(self):
        for schema in [Optional[str], str | None]:
            self.assertEqual(mv.validate(schema, None), [])
            self.assertEqual(mv.validate(schema, ''), [])
            self.assertEqual(mv.validate(schema, 1), [{'path': '$', 'code': 'union'}])

    def test_union_short_circuit(self):
        called = []
        def predicate(v):
            called.append(v)
            return True
        schema = int | Annotated[int, mv.Check(predicate)]
        self.assertEqual(mv.validate(schema, 1), [])
        self.assertEqual(called, [])

    def test_predicate_only_after_base_success(self):
        called = []
        def predicate(v):
            called.append(v)
            return True
        schema = Annotated[int, mv.Check(predicate)]
        self.assertEqual(mv.validate(schema, '1'), [{'path': '$', 'code': 'type'}])
        self.assertEqual(called, [])
        self.assertEqual(mv.validate(schema, 1), [])
        self.assertEqual(called, [1])

    def test_predicate_must_return_true(self):
        self.assertEqual(mv.validate(Annotated[int, mv.Check(lambda v: 1)], 1), [{'path': '$', 'code': 'check'}])

    def test_predicate_error_propagates(self):
        def bad(v):
            raise RuntimeError('rule failed')
        with self.assertRaisesRegex(RuntimeError, 'rule failed'):
            mv.validate(Annotated[int, mv.Check(bad)], 1)

    def test_invalid_schemas(self):
        for schema in [set[int], Annotated[int, mv.Loose], Annotated[int, 'unknown'], 123]:
            with self.subTest(schema=schema), self.assertRaises(TypeError):
                mv.validate(schema, 1)
        for schema in [Any, list[int], int | str, Annotated[int, mv.Range(0, 1)]]:
            with self.subTest(schema=schema), self.assertRaises(TypeError):
                mv.is_valid(1, schema)

    def test_fresh_issue_list(self):
        a = mv.validate(int, '1')
        a[0]['code'] = 'changed'
        self.assertEqual(mv.validate(int, '1'), [{'path': '$', 'code': 'type'}])
