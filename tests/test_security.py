import copy
import json
import unittest
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict
from mini_validator import validate, Loose, Pattern, Check


@dataclass
class Node:
    next: 'Node | None' = None


class Payload(TypedDict):
    values: list[dict[str, int]]


class TestSecurity(unittest.TestCase):
    def test_no_mutation_success_or_failure(self):
        for value in [{'values': [{'n': 1}]}, {'values': [{'n': 'bad'}]}]:
            before = copy.deepcopy(value)
            nested = value['values'][0]
            validate(Payload, value)
            self.assertEqual(value, before)
            self.assertIs(value['values'][0], nested)

    def test_special_keys_strict_and_loose(self):
        value = json.loads('{"values": [], "__proto__": {}, "constructor": 1, "__class__": 2, "__dict__": 3}')
        before = copy.deepcopy(value)
        self.assertEqual(validate(Payload, value), [{'path': '$.' + k, 'code': 'object.unknownKey'} for k in ('__proto__', 'constructor', '__class__', '__dict__')])
        self.assertEqual(validate(Annotated[Payload, Loose], value), [])
        self.assertEqual(value, before)
        self.assertIs(type(value), dict)

    def test_record_special_keys_are_plain_data(self):
        value = {'__proto__': 1, '__class__': 2, 'constructor': 3}
        self.assertEqual(validate(dict[str, int], value), [])

    def test_ignored_extra_does_not_run_constraints(self):
        class Empty(TypedDict):
            pass
        cyclic = []
        cyclic.append(cyclic)
        self.assertEqual(validate(Annotated[Empty, Loose], {'extra': cyclic}), [])

    def test_recursive_schema_rejected_even_for_acyclic_data(self):
        from mini_validator import SchemaError
        for value in (Node(), Node(Node())):
            with self.assertRaises(SchemaError):
                validate(Node, value)

    def test_cycle_in_finite_schema_fails_as_type_error(self):
        value = []
        value.append(value)
        self.assertEqual(validate(list[int], value), [{'path': '$[0]', 'code': 'type'}])

    def test_shared_reference_is_not_cycle(self):
        value = {'values': [{'x': 1}]}
        self.assertEqual(validate(list[Payload], [value, value]), [])

    def test_any_does_not_traverse_cycles(self):
        value = []
        value.append(value)
        self.assertEqual(validate(Any, value), [])

    def test_errors_do_not_include_input_values(self):
        secret = 'secret-password-123'
        issues = validate(Annotated[str, Pattern('[0-9]+')], secret)
        self.assertNotIn(secret, repr(issues))
        self.assertEqual(set(issues[0]), {'path', 'code'})

    def test_key_paths_may_expose_input_keys(self):
        secret = 'private-key-name'
        issues = validate(dict[str, int], {secret: 'bad'})
        self.assertIn(secret, issues[0]['path'])

    def test_custom_rule_is_trusted_not_sandboxed(self):
        seen = []
        def rule(v):
            seen.append(v)
            return True
        value = [1]
        self.assertEqual(validate(Annotated[list[int], Check(rule)], value), [])
        self.assertIs(seen[0], value)
