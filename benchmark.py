"""Optional standard-library microbenchmark; best of five runs."""
from dataclasses import dataclass
from timeit import repeat
from typing import TypedDict
from mini_validator import validated, validate

@dataclass(frozen=True)
class Plain:
    x: int

@validated
@dataclass(frozen=True)
class Checked:
    x: int

class Item(TypedDict):
    id: int

items = [{'id': i} for i in range(1000)]
schema = list[Item]

if __name__ == '__main__':
    for label, fn, n in [('plain dataclass', lambda: Plain(1), 100000),
                         ('validated dataclass', lambda: Checked(1), 5000),
                         ('1,000 TypedDict records', lambda: validate(schema, items), 50)]:
        best = min(repeat(fn, number=n, repeat=5)) / n
        print(f'{label}: {best * 1e6:.3f} us/call')
