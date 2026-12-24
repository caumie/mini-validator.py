import unittest
from dataclasses import dataclass, field, replace
from typing import Annotated, Any, Literal, TypedDict, NotRequired
try:
    from typing import assert_type
except ImportError:
    def assert_type(value, _type):
        return value

from mini_validator import (Check, Length, Loose, Pattern, Range, validated,
                            ValidationError, is_valid, validate)


Name = Annotated[str, Length(1, 20)]
Code = Annotated[str, Pattern(r"[0-9]{6}")]
Age = Annotated[int, Range(18, 65)]


@validated
@dataclass(frozen=True, slots=True)
class User:
    code: Code
    name: Name
    age: Age
    roles: tuple[Literal['admin', 'staff', 'user'], ...] = ('user',)
    memo: str | None = None


@validated
@dataclass(frozen=True)
class Response:
    users: tuple[User, ...]


class UserDict(TypedDict):
    code: Code
    name: Name
    age: Age
    roles: NotRequired[tuple[Literal['admin', 'staff', 'user'], ...]]
    memo: NotRequired[str | None]


class ResponseDict(TypedDict):
    users: tuple[Annotated[UserDict, Loose], ...]


@dataclass
class Node:
    next: 'Node | None' = None


@validated
@dataclass
class Defaults:
    x: int = 1
    values: list[int] = field(default_factory=list)
    generated: int = field(init=False, default=10)


def codes(issues):
    return {(i['path'], i['code']) for i in issues}


class TestMiniValidator(unittest.TestCase):
    def setUp(self):
        self.data = {'code': '123456', 'name': '田中', 'age': 30}
        self.user = User(**self.data)

    def test_valid_instance(self):
        self.assertEqual(validate(User, self.user), [])
        self.assertEqual(validate(User, self.data), [{"path": "$", "code": "type"}])

    def test_strict_types(self):
        for schema, value in [(int, True), (int, '1'), (bool, 0)]:
            self.assertEqual(validate(schema, value), [{'path': '$', 'code': 'type'}])
        self.assertEqual(validate(int, 1), [])
        self.assertEqual(validate(float, 1.0), [])

    def test_all_errors(self):
        data = {'code': 'x', 'name': '', 'age': 70, 'extra': 1}
        self.assertEqual(codes(validate(UserDict, data)), {
            ('$.code', 'pattern'), ('$.name', 'length'), ('$.age', 'range'),
            ('$.extra', 'object.unknownKey')})

    def test_no_mutation(self):
        data = {**self.data, 'extra': [1]}
        copy = {**data, 'extra': [1]}
        self.assertEqual(validate(Annotated[UserDict, Loose], data), [])
        self.assertEqual(data, copy)

    def test_loose_nested(self):
        data = {'users': ({**self.data, 'extra': True},), 'extra': True}
        self.assertEqual(codes(validate(ResponseDict, data)), {('$.extra', 'object.unknownKey')})
        del data['extra']
        self.assertEqual(validate(ResponseDict, data), [])
        data['users'][0]['age'] = '30'
        self.assertEqual(codes(validate(ResponseDict, data)), {('$.users[0].age', 'type')})

    def test_missing_vs_null(self):
        data = dict(self.data)
        del data['name']
        self.assertEqual(codes(validate(Annotated[UserDict, Loose], data)), {('$.name', 'object.missingKey')})
        data['name'] = None
        self.assertEqual(codes(validate(UserDict, data)), {('$.name', 'type')})
        self.assertEqual(validate(UserDict, {**self.data, 'memo': None}), [])

    def test_autovalidation(self):
        with self.assertRaises(ValidationError) as ctx:
            User('x', '', 100)
        self.assertEqual(len(ctx.exception.issues), 3)
        with self.assertRaises(ValidationError):
            replace(self.user, age=100)

    def test_runtime_nested_requires_instance(self):
        with self.assertRaises(ValidationError):
            Response((self.data,))
        self.assertEqual(validate(Response, Response((self.user,))), [])

    def test_type_guard(self):
        value: object = self.user
        if is_valid(value, User):
            assert_type(value, User)
            self.assertIs(value, self.user)
        else:
            self.fail('valid instance rejected')
        self.assertFalse(is_valid(self.data, User))
        self.assertFalse(is_valid(True, int))

    def test_literals_unions_and_any(self):
        self.assertTrue(validate(Literal[1], True))
        self.assertEqual(validate(Literal[True], True), [])
        self.assertEqual(validate(int | str, 'x'), [])
        self.assertEqual(validate(str | None, None), [])
        self.assertTrue(validate(str | None, 1))
        self.assertEqual(validate(Any, object()), [])

    def test_collections(self):
        self.assertEqual(codes(validate(list[int], [1, '2'])), {('$[1]', 'type')})
        self.assertEqual(codes(validate(dict[str, int], {1: 'a'})),
                         {('$[1]', 'key.type'), ('$[1]', 'type')})
        self.assertEqual(validate(tuple[int, str], (1, 'a')), [])
        self.assertTrue(validate(tuple[int, str], (1,)))
        self.assertEqual(validate(tuple[int, ...], (1, 2)), [])
        self.assertEqual(validate(tuple[()], ()), [])
        self.assertTrue(validate(tuple[()], (1,)))

    def test_custom_rule(self):
        Even = Annotated[int, Check(lambda v: v % 2 == 0, 'even')]
        self.assertEqual(validate(Even, 2), [])
        self.assertEqual(codes(validate(Even, 3)), {('$', 'even')})
        self.assertEqual(codes(validate(Even, '3')), {('$', 'type')})
        A = Annotated[str, Length(3, 5), Pattern(r'[A-Z]+')]
        self.assertEqual(codes(validate(A, 'x')), {('$', 'length'), ('$', 'pattern')})

    def test_defaults(self):
        self.assertEqual(validate(Defaults, {}), [{"path": "$", "code": "type"}])
        self.assertEqual(validate(Defaults, Defaults()), [])
        self.assertTrue(validate(Defaults, {'generated': 1}))

    def test_recursive_schema_rejected_and_shared_values_accepted(self):
        with self.assertRaises(TypeError):
            validate(Node, Node(Node()))
        node = Node()
        node.next = node
        with self.assertRaises(TypeError):
            validate(Node, node)
        self.assertEqual(validate(list[User], [self.user, self.user]), [])

    def test_unsupported_schema(self):
        with self.assertRaises(TypeError):
            validate(complex | list[complex, int], {1})
        with self.assertRaises(TypeError):
            validate(Annotated[int, Loose], 1)
        self.assertEqual(validate(Annotated[int, 'unknown'], 1), [])


if __name__ == '__main__':
    unittest.main()
