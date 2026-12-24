# MiniValidator for Python

**Small, strict.（小さく、堅く。）**

Minimal runtime validation for standard Python dataclasses, TypedDicts and type expressions. One source file, no runtime dependencies, no coercion. Python 3.11+ · MIT.

## Quick start

Copy `mini_validator.py` into your project. No installation is required.

```python
from dataclasses import dataclass
from typing import Annotated
from mini_validator import validated, Range, Length

@validated
@dataclass(frozen=True, slots=True)
class Employee:
    id: Annotated[int, Range(minimum=1)]
    name: Annotated[str, Length(1, 50)]

employee = Employee(100, "田中")
assert employee.id == 100
```

Place `@validated` **above** `@dataclass`. Python initializes the object normally; MiniValidator checks its finished fields. Invalid fields raise `ValidationError`.

## TypedDict and other types

```python
from typing import TypedDict, Annotated, NotRequired
from mini_validator import Length, require, is_valid, validate

class Payload(TypedDict):
    name: Annotated[str, Length(1, 50)]
    note: NotRequired[str | None]

raw = {"name": "Alice"}
payload = require(Payload, raw)
assert payload is raw
assert is_valid(raw, Payload)
assert validate(Payload, {"name": ""}) == [{"path": "$.name", "code": "length"}]
assert require(list[Payload], [raw]) == [raw]
```

TypedDict constructors and dictionary literals do not validate automatically. Use an explicit validation API. A dataclass schema requires an actual instance, not a dictionary. MiniValidator never constructs or converts objects.

## Public API

| API | Success | Invalid input |
| --- | --- | --- |
| `@validated` | finished dataclass instance | raises `ValidationError` |
| `validate(schema, value)` | `[]` | list of issues |
| `require(schema, value)` | original value, typed as the schema | raises `ValidationError` |
| `is_valid(value, schema)` | `True`, narrows the value's static type | `False` |

All four use the same field-validation engine. Note the value-first order of `is_valid`, required for `TypeGuard` narrowing. Unsupported type declarations raise `SchemaError` (a `TypeError`) through all APIs, rather than returning an ordinary validation failure.

### Constraints

| Annotation metadata | Meaning |
| --- | --- |
| `Range(minimum=None, maximum=None)` | inclusive numeric bounds |
| `Length(minimum=None, maximum=None)` | inclusive bounds on `len(value)` |
| `Pattern(pattern)` | Python regex `fullmatch` |
| `Check(function, code="check")` | arbitrary boolean condition |
| `Loose` | allow extra string keys on this TypedDict only |

At least one bound is required for `Range` and `Length`. Numeric bounds must be finite; length bounds must be nonnegative integers. Unknown `Annotated` metadata is ignored. Constraints run only after the underlying type and its declared children are valid. Each `Check` must return exactly `True` to succeed. A function that raises an exception propagates it unchanged. Use pure, synchronous checks; checks are not sandboxed and may run more than once when validation is repeated or union branches overlap.

```python
from typing import Annotated
from mini_validator import Check, Pattern, Range, Length, validate

Even = Annotated[int, Range(minimum=0), Check(lambda n: n % 2 == 0, "even")]
Code = Annotated[str, Pattern(r"[0-9]{6}")]
assert validate(Even, 4) == []
assert validate(Even, 3) == [{"path": "$", "code": "even"}]
assert validate(Code, "123456") == []
assert validate(Annotated[str, Length(maximum=3), "description"], "abcd")
```

Constraints are ordinary Python functions. MiniValidator validates the type declaration and constraint arguments, but does not statically analyze whether an arbitrary function or constraint is compatible with a type. For example, using `Length` on an integer can raise Python's `TypeError` when evaluated. An empty collection has no elements to check.

### Numeric policy

`float` accepts exact `float` and `int` values, without conversion. `StrictFloat` is an Annotated alias that accepts only actual floats. `bool` is never accepted by either numeric type. Explicit `float` and `Decimal` schemas reject NaN and infinities. `int` rejects floats. `date` rejects `datetime`. Basic scalar and collection types require exact built-in types (not subclasses).

```python
from mini_validator import StrictFloat, require, is_valid
assert type(require(float, 1)) is int
assert is_valid(1.0, StrictFloat)
assert not is_valid(1, StrictFloat)
assert not is_valid(float("nan"), float)
assert not is_valid(True, int)
```

### Strict and loose dictionaries

TypedDict is strict by default. `Loose` permits unknown string keys, without removing them or validating their values. Required keys and known fields are still checked; non-string keys are rejected in both modes. The marker applies only at its declared location, never automatically to children.

```python
from typing import Annotated, TypedDict
from mini_validator import Loose, require, validate

class Item(TypedDict):
    id: int

raw = {"id": 1, "extra": True}
assert validate(Item, raw) == [{"path": "$.extra", "code": "object.unknownKey"}]
assert require(Annotated[Item, Loose], raw) is raw
```

## Let Python handle initialization and invariants

```python
from dataclasses import dataclass
from datetime import date
from mini_validator import validated

@validated
@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def __post_init__(self):
        if self.start > self.end:
            raise ValueError("Invalid period")

assert Period(date(2026, 1, 1), date(2026, 2, 1)).start.month == 1
```

`@validated` wraps only `__init__`. It does not change `__post_init__`, inspect constructor arguments, or run before initialization. Python exceptions propagate. Fields created in `__post_init__` are checked at the end; `InitVar` and `ClassVar` are not stored dataclass fields and are not checked. Explicit validation does not rerun `__post_init__`. Decorate each dataclass subclass separately; automatic validation is guaranteed only for the exact decorated class. Use an explicit call for custom construction paths that bypass `__init__`.

`frozen=True`, `tuple`, `frozenset` and `dataclasses.replace` remain ordinary Python features. Frozen dataclasses are only shallowly immutable. Do not publish or persist `self` during initialization if you depend on successful final validation.

## Supported type declarations

| Supported | Scope |
| --- | --- |
| `int`, `float`, `bool`, `str`, `bytes`, `Decimal`, `date`, `datetime` | numeric and exact-type policies above |
| `None`, `Any` | null; explicit unchecked value |
| `Literal`, `Union`, `A \| B` | strict literal equality; first successful union branch |
| `list[T]`, `dict[K, V]`, `tuple[...]`, `set[T]`, `frozenset[T]` | every declared element, key and value |
| bare collection types | outer type only |
| dataclasses | actual class or nominal subclass; declared fields |
| TypedDict | exact dict; required/optional keys, inheritance, `Required`, `NotRequired`, `ReadOnly` where available |
| ordinary classes and enums | class membership via `issubclass(type(value), schema)`; no arbitrary attribute introspection |
| `Annotated`, regular aliases, non-generic `type` aliases | nonrecursive, resolvable declarations |

Unsupported: recursive type declarations, generic user-defined types, Protocol, NewType, generic `type` aliases, TypedDict `closed` / `extra_items`, direct string schemas and unresolved forward references. Class annotations must be resolvable by `get_type_hints`; even unused annotations may need to resolve. `NewType` branding belongs to Python: use `EmployeeId(require(int, raw))` explicitly. Unparameterized collections and `Any` intentionally do not inspect contents.

## Errors and limits

```python
from mini_validator import ValidationError, require
try:
    require(list[int], [1, "2"])
except ValidationError as exc:
    assert exc.issues == [{"path": "$[1]", "code": "type"}]
else:
    raise AssertionError("invalid input accepted")
```

Each issue has only `path` and `code`. Codes include `type`, `finite`, `literal`, `union`, `range`, `length`, `pattern`, `check`, `object.missingKey`, `object.unknownKey`, `key.*` (dictionary key errors), `limit.depth`, `limit.nodes`, and `limit.issues`. Custom checks may define their own code. Union branches stop after the first failure; a successful branch must pass all its checks. Set element indices are traversal positions, not stable identifiers. Unknown object keys use a generic placeholder, and long strings/integers in paths are shortened or omitted; string keys may contain sensitive data. Paths are diagnostic labels, not unique identifiers or JSONPath expressions.

Fixed bounds: schema depth 64, up to 100,000 schema visits and separately 100,000 runtime steps, up to 1,000 returned issues. Schema complexity violations raise `SchemaError`; runtime limits return a single `limit.*` issue (never success). A step is a visit or explicit member/key inspection, not a byte count. These limits are not a CPU/memory sandbox. Regex cost, input size, arbitrary class behavior, callbacks, concurrency and external I/O remain the caller's responsibility.

## Static typing

`Annotated` preserves the underlying static type; value constraints are checked only at runtime. `require` and `is_valid` declare PEP 747 `TypeForm[T]` signatures, so supporting type checkers can preserve compound types. `StrictFloat` is still statically `float`. No runtime package is needed: `typing_extensions` is imported only under `TYPE_CHECKING` for static tooling; a runtime annotation fallback is used on older Python. The fallback is not a runtime type system.

## Design and responsibility

- **Small:** one source file; no persistent cache, schema compiler, or model hierarchy.
- **Strict:** no coercion; check every declared element in a successful validation.
- **Native:** standard initialization, type declarations, exceptions and immutability.
- **Predictable:** same validation engine for each API; unsupported declarations fail explicitly.

MiniValidator checks the current data against trusted declarations. It is not a parser, serializer, ORM, schema generator, security sandbox, or substitute for business rules. It does not enforce subsequent mutations or guarantee the validity of external state. Do not allow checks to mutate the data or schema during validation. The only per-call cache is resolved field annotations; no state is shared across validation calls.

## Tests and development

```sh
python -m unittest discover -v
python -S -m unittest discover -q
python benchmark.py
```

Runtime tests use only the standard library. Optional static contract tests require mypy 2.2+, Pyright with TypeForm support, and typing_extensions; run `python typing_tests/check.py`. CI is included for Python 3.11–3.15 and both type checkers. See `test-results.txt` for what was actually run locally; CI results are not claimed before execution.

## Migration from the earlier prototype

Removed: persistent schema cache / `clear_schema_cache`, configurable validation limits, `loose=True`, detailed Union branches, recursive declarations, implicit NewType branding, constructor/InitVar prevalidation and automatic post-init wrapping. Use `Annotated[T, Loose]`, fixed limits, explicit `NewType` conversion and ordinary Python initialization. `ValidationError` continues to expose `.issues`.

## License

MIT. See [LICENSE](LICENSE). Inspired by [MiniValidator for JavaScript](https://github.com/caumie/mini-validator), adapted to Python's native type system.
