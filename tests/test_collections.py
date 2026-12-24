import unittest
from typing import Annotated, Dict, List, Tuple
from mini_validator import validate, Length, Range, Pattern


class TestCollections(unittest.TestCase):
    def test_list_and_tuple_distinct(self):
        for schema, value in [(list[int], (1,)), (tuple[int, ...], [1]), (dict[str, int], [('x', 1)])]:
            self.assertEqual(validate(schema, value), [{'path': '$', 'code': 'type'}])

    def test_nested_lists(self):
        self.assertEqual(validate(list[list[int]], [[1, '2'], [False]]), [
            {'path': '$[0][1]', 'code': 'type'}, {'path': '$[1][0]', 'code': 'type'}])

    def test_empty_collections(self):
        for schema, value in [(list[int], []), (dict[str, int], {}), (tuple[int, ...], ()), (tuple[()], ())]:
            self.assertEqual(validate(schema, value), [])

    def test_list_length(self):
        schema = Annotated[list[int], Length(1, 2)]
        for value, ok in [([], False), ([1], True), ([1, 2], True), ([1, 2, 3], False)]:
            self.assertEqual(not validate(schema, value), ok)

    def test_elements_before_container_constraints(self):
        self.assertEqual(validate(Annotated[list[int], Length(0, 0)], ['x']), [{'path': '$[0]', 'code': 'type'}])

    def test_fixed_tuple(self):
        schema = tuple[int, str]
        self.assertEqual(validate(schema, (1, 'x')), [])
        self.assertEqual(validate(schema, (1,)), [{'path': '$', 'code': 'length'}])
        self.assertEqual(validate(schema, (1, 'x', 0)), [{'path': '$', 'code': 'length'}])
        self.assertEqual(validate(schema, ('1', 2)), [{'path': '$[0]', 'code': 'type'}, {'path': '$[1]', 'code': 'type'}])

    def test_variadic_tuple(self):
        self.assertEqual(validate(tuple[int, ...], (1, True)), [{'path': '$[1]', 'code': 'type'}])
        self.assertEqual(validate(tuple[()], (1,)), [{'path': '$', 'code': 'length'}])

    def test_unparameterized_collections(self):
        for schema, value in [(list, [object()]), (List, [object()]), (dict, {1: object()}),
                              (Dict, {1: object()}), (tuple, (object(),)), (Tuple, (object(),))]:
            self.assertEqual(validate(schema, value), [])

    def test_record_keys_and_values(self):
        key = Annotated[str, Pattern('[a-z]+')]
        val = Annotated[int, Range(0, 10)]
        self.assertEqual(validate(dict[key, val], {'a': 0, 'b': 10}), [])
        self.assertEqual(validate(dict[key, val], {'A': -1, 1: '2'}), [
            {'path': '$.A', 'code': 'key.pattern'}, {'path': '$.A', 'code': 'range'},
            {'path': '$[1]', 'code': 'key.type'}, {'path': '$[1]', 'code': 'type'}])

    def test_record_paths_escaped(self):
        self.assertEqual(validate(dict[str, int], {'a.b': '', '': '', 'a[0]': ''}), [
            {'path': "$['a.b']", 'code': 'type'}, {'path': "$['']", 'code': 'type'},
            {'path': "$['a[0]']", 'code': 'type'}])

    def test_record_nested(self):
        self.assertEqual(validate(dict[str, list[int]], {'items': [1, '2']}), [
            {'path': '$.items[1]', 'code': 'type'}])
