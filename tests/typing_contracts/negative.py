"""Deliberate errors. CI expects rejection at all marked lines."""

from dataclasses import dataclass
from typing import TypedDict

from mini_validator import require, validated


class Employee(TypedDict):
    id: int


@validated
@dataclass(frozen=True)
class Item:
    count: int


def checks(raw: object) -> None:
    employee = require(raw, Employee)
    invalid: str = employee["id"]  # EXPECT_ERROR
    Item("not an integer")  # EXPECT_ERROR


def composite_checks(raw: object) -> None:
    employees = require(raw, list[Employee])
    wrong: str = employees[0]["id"]  # EXPECT_ERROR
    employees.append({"id": "bad"})  # EXPECT_ERROR
    mixed = require(raw, int | str)
    number: int = mixed  # EXPECT_ERROR
