"""Contract for static type checkers (not a unittest module)."""

from dataclasses import dataclass
from datetime import date
from typing import Annotated, NotRequired, TypedDict, assert_type

from mini_validator import Range, is_valid, require, validated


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
    employee = require(raw, Employee)
    assert_type(employee, Employee)
    assert_type(employee["id"], int)
    if is_valid(raw, Employee):
        assert_type(raw, Employee)
        assert_type(raw["name"], str)
    period = require(instance, Period)
    assert_type(period, Period)
    assert_type(period.start, date)
    if is_valid(instance, Period):
        assert_type(instance, Period)
    assert_type(require(1, int), int)


# PEP 747: type expressions, not only classes.
from typing import NewType

from mini_validator import StrictFloat

EmployeeId = NewType("EmployeeId", int)
Positive = Annotated[int, Range(minimum=1)]


def composite_checks(raw: object, other: object) -> None:
    assert_type(require(raw, list[Employee]), list[Employee])
    assert_type(require(other, int | str), int | str)
    assert_type(require(other, Positive), int)
    assert_type(require(other, StrictFloat), float)
    assert_type(EmployeeId(require(other, int)), EmployeeId)
    assert_type(require(other, frozenset[int]), frozenset[int])
    if is_valid(raw, list[Employee]):
        assert_type(raw, list[Employee])
        assert_type(raw[0]["id"], int)
    if is_valid(other, int | str):
        assert_type(other, int | str)
