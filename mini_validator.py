"""Small, strict runtime validation of standard Python types. Python 3.11+."""
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from functools import wraps
from itertools import islice
import math
import re
from types import UnionType
import typing
from typing import (TYPE_CHECKING, Annotated, Any, Callable, Literal, NotRequired,
                    Required, TypeGuard, TypeVar, TypedDict, Union, cast,
                    get_args, get_origin, get_type_hints, is_typeddict)

if TYPE_CHECKING:
    from typing_extensions import TypeForm
else:
    TypeForm = getattr(typing, "TypeForm", typing.Type)

__all__ = ["validated", "validate", "require", "is_valid", "Check", "Length",
           "Range", "Pattern", "Loose", "StrictFloat", "Issue", "ValidationError", "SchemaError"]
T = TypeVar("T")
_MAX_DEPTH, _MAX_NODES, _MAX_ISSUES = 64, 100_000, 1_000
_COLLECTIONS = (list, dict, tuple, set, frozenset)
_EXACT = (int, bool, str, bytes, Decimal, date, datetime, *_COLLECTIONS)
_UNIONS = (Union, UnionType)
_QUALIFIERS = (Required, NotRequired, getattr(typing, "ReadOnly", None))
_ALIAS = getattr(typing, "TypeAliasType", ())


class Issue(TypedDict):
    path: str
    code: str


class ValidationError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(f"{i['path']}: {i['code']}" for i in issues))


class SchemaError(TypeError):
    """Unsupported or malformed type declaration."""


@dataclass(frozen=True, slots=True)
class Check:
    predicate: Callable[[Any], bool]
    code: str = "check"

    def __post_init__(self):
        if not callable(self.predicate) or type(self.code) is not str or not self.code:
            raise SchemaError("Check needs a callable and a nonempty code")


def _finite(v):
    return math.isfinite(v) if type(v) is float else v.is_finite() if type(v) is Decimal else True


def _bounds(lo, hi, valid):
    if (lo is None and hi is None or
            any(v is not None and not valid(v) for v in (lo, hi)) or
            lo is not None and hi is not None and lo > hi):
        raise ValueError("invalid bounds")


def _between(v, minimum, maximum):
    return (minimum is None or minimum <= v) and (maximum is None or v <= maximum)


def Range(minimum: int | float | Decimal | None = None,
          maximum: int | float | Decimal | None = None) -> Check:
    _bounds(minimum, maximum, lambda v: type(v) in (int, float, Decimal) and _finite(v))
    return Check(lambda v: _between(v, minimum, maximum), "range")


def Length(minimum: int | None = None, maximum: int | None = None) -> Check:
    _bounds(minimum, maximum, lambda v: type(v) is int and v >= 0)
    return Check(lambda v: _between(len(v), minimum, maximum), "length")


def Pattern(pattern: str) -> Check:
    regex = re.compile(pattern)
    return Check(lambda v: regex.fullmatch(v) is not None, "pattern")


_EXACT_FLOAT = Check(lambda v: type(v) is float, "type")
StrictFloat = Annotated[float, _EXACT_FLOAT]


class Loose:
    """Annotated marker: permit extra string keys on this TypedDict only."""


def _parts(schema):
    """Unwrap non-generic aliases and metadata, without compiling a new schema."""
    metadata = []
    for _ in range(_MAX_DEPTH):
        if get_origin(schema) is Annotated:
            schema, *extra = get_args(schema)
            metadata[:0] = extra
        elif isinstance(schema, _ALIAS):
            if schema.__type_params__:
                raise SchemaError("generic type alias is unsupported")
            try:
                schema = schema.__value__
            except NameError as exc:
                raise SchemaError("unresolved type alias") from exc
        else:
            return schema, get_origin(schema), get_args(schema), metadata
    raise SchemaError("cyclic or excessively deep type alias")


def _field(hint, required):
    origin = get_origin(hint)
    if origin is not None and origin in _QUALIFIERS:
        required = True if origin is Required else False if origin is NotRequired else required
        return _field(get_args(hint)[0], required)
    if origin is Annotated:
        base, *metadata = get_args(hint)
        base, required = _field(base, required)
        return Annotated[base, *metadata], required
    return hint, required


def _key(path, key):
    if type(key) is str:
        if len(key) <= 100 and key.isidentifier():
            return f"{path}.{key}"
        return f"{path}[{key[:100]!r}{'...' if len(key) > 100 else ''}]"
    if type(key) is int and key.bit_length() <= 256:
        return f"{path}[{key}]"
    return f"{path}[<key>]"  # never invoke user-defined repr/str


class _Limit(Exception):
    pass


class _Run:
    def __init__(self):
        self.steps = 0
        self.members = {}  # resolved field hints, only for this validation call

    def tick(self, path, depth):
        self.steps += 1
        if depth > _MAX_DEPTH:
            raise _Limit(path, "limit.depth")
        if self.steps > _MAX_NODES:
            raise _Limit(path, "limit.nodes")

    def fields(self, schema):
        if schema not in self.members:
            try:
                hints = get_type_hints(schema, include_extras=True)
            except (NameError, TypeError) as exc:
                raise SchemaError("cannot resolve annotations") from exc
            if is_typeddict(schema):
                if (getattr(schema, "__closed__", False) or
                    getattr(schema, "__extra_items__", None) not in (None, getattr(typing, "NoExtraItems", None))):
                    raise SchemaError("closed/extra_items are unsupported; use Loose")
                result = {n: _field(h, n in schema.__required_keys__) for n, h in hints.items()}
            else:
                try:
                    result = {f.name: (hints[f.name], True) for f in fields(schema)}
                except KeyError as exc:
                    raise SchemaError("missing dataclass field annotation") from exc
            self.members[schema] = result
        return self.members[schema]

    def scan(self, schema, active=(), depth=0):
        """Reject unsupported schemas even if the input is empty or a union matches early."""
        self.tick("$", depth)
        base, origin, args, metadata = _parts(schema)
        if id(base) in active:
            raise SchemaError("recursive type declarations are unsupported")
        if any(m is Loose for m in metadata) and not is_typeddict(base):
            raise SchemaError("Loose requires a TypedDict")
        if any(m is _EXACT_FLOAT for m in metadata) and base is not float:
            raise SchemaError("StrictFloat requires float")
        children = ()
        if origin is Literal:
            if not args or not all(type(v) in (int, str, bool, bytes, type(None)) or isinstance(v, Enum) for v in args):
                raise SchemaError("unsupported Literal")
        elif origin in (*_COLLECTIONS, *_UNIONS):
            bare = base in (typing.List, typing.Dict, typing.Tuple, typing.Set, typing.FrozenSet)
            if not bare and ((origin in (list, set, frozenset) and len(args) != 1) or
                             (origin is dict and len(args) != 2)):
                raise SchemaError("invalid collection type arguments")
            children = args[:1] if origin is tuple and len(args) == 2 and args[1] is Ellipsis else args
        elif is_typeddict(base) or isinstance(base, type) and is_dataclass(base):
            children = (h for h, _ in self.fields(base).values())
        elif not (base is Any or base is None or origin is None and isinstance(base, type)
                  and not getattr(base, "_is_protocol", False)):
            raise SchemaError("unsupported type declaration")
        for child in children:
            self.scan(child, (*active, id(base)), depth + 1)

    def visit(self, schema, value, path="$", depth=0, prefix=""):
        self.tick(path, depth)
        base, origin, args, metadata = _parts(schema)
        def issue(code):
            return {"path": path, "code": prefix + code}
        def child(hint, v, p, pre=prefix):
            return self.visit(hint, v, p, depth + 1, pre)
        if origin in _UNIONS:
            if all(next(child(h, value, path), None) is not None for h in args):
                yield issue("union")
                return
        elif origin is Literal:
            if not any(type(value) is type(v) and (value is v if isinstance(v, Enum) else value == v) for v in args):
                yield issue("literal")
                return
        elif base is not Any:
            if is_typeddict(base):
                ok = type(value) is dict
            elif base is None:
                ok = value is None
            elif base is float:
                ok = type(value) is int or type(value) is float
            elif origin in _COLLECTIONS or base in _EXACT:
                ok = type(value) is (origin or base)
            elif is_dataclass(base):
                ok = any(base is c for c in type.__getattribute__(type(value), "__mro__"))
            else:
                ok = issubclass(type(value), base)
            if not ok:
                yield issue("type")
                return
            if base in (float, Decimal) and not _finite(value):
                yield issue("finite")
                return
            if any(m is _EXACT_FLOAT for m in metadata) and type(value) is not float:
                yield issue("type")
                return
            failed = False
            for error in self.contents(base, origin, args, metadata, value, path, depth, prefix, child):
                failed = True
                yield error
            if failed:
                return
        for rule in metadata:
            if isinstance(rule, Check) and rule is not _EXACT_FLOAT and rule.predicate(value) is not True:
                yield issue(rule.code)

    def contents(self, base, origin, args, metadata, value, path, depth, prefix, child):
        if origin is dict and args:
            for k, v in value.items():
                p = _key(path, k)
                yield from child(args[0], k, p, prefix + "key.")
                yield from child(args[1], v, p)
        elif origin in (list, tuple, set, frozenset) and (args or base == tuple[()]):
            repeat = origin is not tuple or len(args) == 2 and args[1] is Ellipsis
            if not repeat and len(value) != len(args):
                yield {"path": path, "code": prefix + "length"}
                return
            for i, v in enumerate(value):
                p = f"{path}{{{i}}}" if origin in (set, frozenset) else f"{path}[{i}]"
                yield from child(args[0] if repeat else args[i], v, p)
        elif is_typeddict(base) or is_dataclass(base):
            members = self.fields(base)
            mapping = is_typeddict(base)
            if mapping:
                known = {}
                for k, v in value.items():
                    self.tick(path, depth)
                    if type(k) is not str:
                        yield {"path": _key(path, k), "code": prefix + "key.type"}
                    elif k in members:
                        known[k] = v
                    elif not any(m is Loose for m in metadata):
                        yield {"path": _key(path, k), "code": prefix + "object.unknownKey"}
            for name, (hint, required) in members.items():
                self.tick(path, depth)
                p = _key(path, name)
                try:
                    v = known[name] if mapping else getattr(value, name)
                except (KeyError, AttributeError):
                    if required:
                        yield {"path": p, "code": prefix + "object.missingKey"}
                else:
                    yield from child(hint, v, p)


def validate(schema: Any, value: object) -> list[Issue]:
    """Return issues without changing the input. Empty means valid."""
    run = _Run()
    try:
        run.scan(schema)
    except _Limit as exc:
        raise SchemaError("schema complexity limit exceeded") from exc
    run.steps = 0
    try:
        issues = list(islice(run.visit(schema, value), _MAX_ISSUES + 1))
        return issues if len(issues) <= _MAX_ISSUES else [{"path": "$", "code": "limit.issues"}]
    except _Limit as exc:
        path, code = exc.args
        return [{"path": path, "code": code}]


def is_valid(value: object, schema: TypeForm[T]) -> TypeGuard[T]:
    return not validate(schema, value)


def require(schema: TypeForm[T], value: object) -> T:
    issues = validate(schema, value)
    if issues:
        raise ValidationError(issues)
    return cast(T, value)


def validated(cls: type[T]) -> type[T]:
    """Apply above @dataclass. Check finished instances, not initialization."""
    if not isinstance(cls, type) or not is_dataclass(cls) or "__dataclass_fields__" not in vars(cls):
        raise SchemaError("@validated must be above @dataclass")
    if vars(cls).get("_mini_validator_applied", False):
        return cls
    if "__init__" not in vars(cls):
        raise SchemaError("@validated requires its own __init__")
    original = cls.__init__
    @wraps(original)
    def init(self, *args, **kwargs):
        if original(self, *args, **kwargs) is not None:
            raise TypeError("__init__() must return None")
        if type(self) is cls:
            require(cls, self)
    setattr(cls, "__init__", init)
    setattr(cls, "_mini_validator_applied", True)
    return cls
