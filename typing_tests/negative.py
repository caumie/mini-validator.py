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
