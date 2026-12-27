import unittest
from typing import Annotated, TypedDict

import mini_validator as mv
from mini_validator import Closed, Length, Pattern, Range, validate


class Record(TypedDict):
    id: int


class TestDiagnostics(unittest.TestCase):
    def test_record_paths_escaped(self):
        self.assertEqual(
            validate({"a.b": "", "": "", "a[0]": ""}, dict[str, int]),
            [
                {"path": "$['a.b']", "code": "type"},
                {"path": "$['']", "code": "type"},
                {"path": "$['a[0]']", "code": "type"},
            ],
        )

    def test_hostile_key_repr_never_used(self):
        class Key:
            def __repr__(self):
                raise AssertionError("repr must not run")

        key = Key()
        self.assertEqual(
            mv.validate({key: 1}, dict[str, int]), [{"path": "$[<key>]", "code": "key.type"}]
        )
        self.assertEqual(
            mv.validate({key: 1, "id": 1}, Record), [{"path": "$[<key>]", "code": "key.type"}]
        )

    def test_large_keys_have_bounded_paths(self):
        for key in ("a" * 10000, 10**5000):
            issues = mv.validate({key: "bad"}, dict[object, int])
            self.assertEqual(len(issues), 1)
            self.assertLess(len(issues[0]["path"]), 120)

    def test_errors_do_not_include_input_values(self):
        secret = "secret-password-123"
        issues = validate(secret, Annotated[str, Pattern("[0-9]+")])
        self.assertNotIn(secret, repr(issues))
        self.assertEqual(set(issues[0]), {"path", "code"})

    def test_key_paths_may_expose_input_keys(self):
        secret = "private-key-name"
        issues = validate({secret: "bad"}, dict[str, int])
        self.assertIn(secret, issues[0]["path"])

    def test_multiple_field_errors(self):
        class User(TypedDict):
            code: Annotated[str, Pattern(r"[0-9]{6}")]
            name: Annotated[str, Length(1, 20)]
            age: Annotated[int, Range(18, 65)]

        self.assertEqual(
            validate({"code": "x", "name": "", "age": 70, "extra": 1}, Annotated[User, Closed]),
            [
                {"path": "$.extra", "code": "object.unknownKey"},
                {"path": "$.code", "code": "pattern"},
                {"path": "$.name", "code": "length"},
                {"path": "$.age", "code": "range"},
            ],
        )
