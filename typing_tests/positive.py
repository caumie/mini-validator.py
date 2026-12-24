"""Contract for static type checkers (not a unittest module)."""
from dataclasses import dataclass
from datetime import date
from typing import Annotated, NotRequired, TypedDict, assert_type
from mini_validator import Range, validated, is_valid, require

@validated
@dataclass(frozen=True)
class Period:
    start: date
    end: date
    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ValueError("invalid period")

class Employee(TypedDict):
    id: Annotated[int, Range(1, 100)]
    name: str
    memo: NotRequired[str]


def checks(raw: object, instance: object) -> None:
    employee = require(Employee, raw)
    assert_type(employee, Employee)
    assert_type(employee['id'], int)
    if is_valid(raw, Employee):
        assert_type(raw, Employee)
        assert_type(raw['name'], str)
    period = require(Period, instance)
    assert_type(period, Period)
    assert_type(period.start, date)
    if is_valid(instance, Period):
        assert_type(instance, Period)
    assert_type(require(int, 1), int)
