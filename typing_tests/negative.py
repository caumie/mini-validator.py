"""Deliberate errors. CI expects rejection at both marked lines."""
from dataclasses import dataclass
from typing import TypedDict
from mini_validator import validated, require

class Employee(TypedDict):
    id: int

@validated
@dataclass(frozen=True)
class Item:
    count: int


def checks(raw: object) -> None:
    employee = require(Employee, raw)
    invalid: str = employee['id']  # EXPECT_ERROR
    Item('not an integer')  # EXPECT_ERROR


def composite_checks(raw: object) -> None:
    employees = require(list[Employee], raw)
    wrong: str = employees[0]['id']  # EXPECT_ERROR
    employees.append({'id': 'bad'})  # EXPECT_ERROR
    mixed = require(int | str, raw)
    number: int = mixed  # EXPECT_ERROR
