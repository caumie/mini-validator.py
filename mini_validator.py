"""Python 3.11 以降の標準型を使い、実行時に値を検証します。"""

import math
import re
import typing
from collections import abc
from contextlib import closing
from dataclasses import dataclass, fields, is_dataclass
from decimal import Decimal
from enum import Enum
from functools import wraps
from types import GenericAlias, UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    NotRequired,
    Required,
    TypedDict,
    TypeGuard,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

if TYPE_CHECKING:
    from typing_extensions import TypeForm
else:
    TypeForm = getattr(typing, "TypeForm", type)

__all__ = [
    "Check",
    "Closed",
    "Issue",
    "Length",
    "Pattern",
    "Range",
    "SchemaError",
    "Strict",
    "StrictBool",
    "StrictBytes",
    "StrictFloat",
    "StrictInt",
    "StrictStr",
    "ValidationError",
    "is_valid",
    "require",
    "validate",
    "validated",
]
T = TypeVar("T")
_MAPPINGS = (dict, abc.Mapping, abc.MutableMapping)
_SETS = (set, frozenset, abc.Set, abc.MutableSet)
_SEQUENCES = (list, abc.Sequence, abc.MutableSequence)
_COLLECTIONS = (*_MAPPINGS, *_SETS, *_SEQUENCES, tuple)
_UNIONS = (Union, UnionType)
_QUALIFIERS = (Required, NotRequired, getattr(typing, "ReadOnly", None))
_ALIAS = getattr(typing, "TypeAliasType", ())


class Issue(TypedDict):
    """エラーの位置を path、種類を code で表します。"""

    path: str
    code: str


class ValidationError(ValueError):
    """require と @validated が検出したエラー一覧を issues に保持します。"""

    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(f"{i['path']}: {i['code']}" for i in issues))


class SchemaError(TypeError):
    """型宣言が不正、未解決、または未対応の場合に送出します。"""


@dataclass(frozen=True, slots=True)
class Check:
    """predicate(value) が True を返すと成功し、失敗時は code を報告します。"""

    predicate: abc.Callable[[Any], bool]
    code: str = "check"

    def __post_init__(self):
        if not callable(self.predicate):
            raise SchemaError("Check needs a callable")
        if not isinstance(self.code, str) or not self.code:
            raise SchemaError("Check needs a nonempty code")


def _is_nan(value):
    # Decimal comparisons can signal InvalidOperation even for a quiet NaN.
    if isinstance(value, Decimal):
        return Decimal.is_nan(value)
    return isinstance(value, float) and math.isnan(value)


def _bounds(minimum, maximum, valid):
    if minimum is None and maximum is None:
        raise ValueError("at least one bound is required")
    for bound in (minimum, maximum):
        if bound is not None and not valid(bound):
            raise ValueError("invalid bound")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError("minimum exceeds maximum")


def _between(value, minimum, maximum):
    return (minimum is None or minimum <= value) and (maximum is None or value <= maximum)


def Range(minimum: float | Decimal | None = None, maximum: float | Decimal | None = None) -> Check:
    """上下限を含む数値範囲を指定します。Range(10) は 10 以上です。"""

    def valid_bound(value):
        return isinstance(value, (int, float, Decimal)) and not _is_nan(value)

    def in_range(value):
        return not _is_nan(value) and _between(value, minimum, maximum)

    _bounds(minimum, maximum, valid_bound)
    return Check(in_range, "range")


def Length(minimum: int | None = None, maximum: int | None = None) -> Check:
    """len(value) の上下限を指定します。Length(10) は長さ 10 以上です。"""
    _bounds(minimum, maximum, lambda v: isinstance(v, int) and v >= 0)
    return Check(lambda v: _between(len(v), minimum, maximum), "length")


def Pattern(pattern: str) -> Check:
    """文字列全体が正規表現に一致することを求めます。"""
    regex = re.compile(pattern)
    return Check(lambda v: regex.fullmatch(v) is not None, "pattern")


def Strict(expected_type: type) -> Check:
    """type(value) が expected_type と同一であることを求めます。"""
    if not isinstance(expected_type, type) or expected_type is Any or is_typeddict(expected_type):
        raise SchemaError("Strict requires a concrete runtime class")
    if getattr(expected_type, "_is_protocol", False):
        raise SchemaError("Strict cannot check a protocol")
    return Check(lambda value: type(value) is expected_type, "strict")


StrictInt = Annotated[int, Strict(int)]
StrictFloat = Annotated[float, Strict(float)]
StrictStr = Annotated[str, Strict(str)]
StrictBool = Annotated[bool, Strict(bool)]
StrictBytes = Annotated[bytes, Strict(bytes)]


class Closed:
    """Annotated で指定した TypedDict に限り、未宣言のキーを拒否します。"""


def _key(path, key):
    if type(key) is str:
        if len(key) <= 100 and key.isidentifier():
            return f"{path}.{key}"
        return f"{path}[{key[:100]!r}{'...' if len(key) > 100 else ''}]"
    if type(key) is int and key.bit_length() <= 256:
        return f"{path}[{key}]"
    return f"{path}[<key>]"  # never invoke user-defined repr/str


_RESOLUTION_ERRORS = (NameError, AttributeError, SyntaxError, TypeError)


def _unwrap(hint, required=None):
    """Only TypedDict fields supply a required flag and permit field qualifiers."""
    layers = []
    aliases = set()
    while True:
        origin = get_origin(hint)
        if origin is Annotated:
            hint, *metadata = get_args(hint)
            layers.append(metadata)
        elif isinstance(hint, _ALIAS):
            if id(hint) in aliases:
                raise SchemaError("cyclic type alias")
            aliases.add(id(hint))
            if hint.__type_params__:
                raise SchemaError("generic type alias is unsupported")
            try:
                hint = hint.__value__
            except _RESOLUTION_ERRORS as exc:
                raise SchemaError("unresolved type alias") from exc
        elif required is not None and origin is not None and origin in _QUALIFIERS:
            if origin is Required:
                required = True
            elif origin is NotRequired:
                required = False
            hint = get_args(hint)[0]
        else:
            break

    # Aliases can hide nested Annotated layers. Inner checks run first.
    metadata = [item for layer in reversed(layers) for item in layer]
    return hint, metadata, required


def _field(hint, required):
    base, metadata, required = _unwrap(hint, required)
    if metadata:
        base = Annotated[base, *metadata]
    return base, required


def _extra_items(schema):
    if getattr(schema, "__closed__", False):
        return typing.Never
    extra = getattr(schema, "__extra_items__", None)
    if extra is None or extra is getattr(typing, "NoExtraItems", None):
        return Any
    return _field(extra, False)[0]


def _members(schema):
    try:
        hints = get_type_hints(schema, include_extras=True)
    except _RESOLUTION_ERRORS as exc:
        raise SchemaError("cannot resolve annotations") from exc

    if is_typeddict(schema):
        required = schema.__required_keys__
        return {name: _field(hint, name in required) for name, hint in hints.items()}
    try:
        return {f.name: (hints[f.name], True) for f in fields(schema)}
    except KeyError as exc:
        raise SchemaError("missing dataclass field annotation") from exc


def _runtime_type(base):
    if base is None:
        return type(None)
    # isinstance accepts a tuple of classes, which would skip field validation.
    if isinstance(base, tuple):
        raise SchemaError("unsupported runtime type declaration")
    if isinstance(base, type) and not getattr(base, "_is_protocol", False):
        return base
    try:
        isinstance(None, base)
    except TypeError as exc:
        raise SchemaError("unsupported runtime type declaration") from exc
    return base


class _Schema:
    """Resolved once per declaration during a single validate() call."""

    def __init__(self, hint, fields_by_class):
        base, metadata, _ = _unwrap(hint)
        self.base = base
        self.origin = get_origin(base)
        self.args = get_args(base)
        self.checks = [m for m in metadata if isinstance(m, Check)]
        self.closed = any(m is Closed for m in metadata)
        if self.closed and not is_typeddict(base):
            raise SchemaError("Closed requires a TypedDict")
        if any(m is Strict or isinstance(m, Closed) for m in metadata):
            raise SchemaError("use Strict(type) or the bare Closed marker")

        self.runtime = None
        self.members = None
        self.extra = Any
        self.children = ()
        self.fixed_tuple = False
        self._resolve(fields_by_class)

    def _resolve(self, fields_by_class):
        base, origin, args = self.base, self.origin, self.args
        if getattr(base, "__parameters__", ()):
            raise SchemaError("unresolved type parameters")
        if base is Any:
            return
        if origin in _UNIONS:
            self.children = args
        elif origin is Literal:
            if not args or not all(_literal_allowed(v) for v in args):
                raise SchemaError("unsupported Literal")
        elif origin in _COLLECTIONS:
            self._resolve_collection()
        elif is_typeddict(base) or isinstance(base, type) and is_dataclass(base):
            # Different Annotated wrappers can refer back to the same record.
            if id(base) not in fields_by_class:
                fields_by_class[id(base)] = _members(base)
            self.members = fields_by_class[id(base)]
            self.children = tuple(hint for hint, _ in self.members.values())
            if is_typeddict(base):
                self.runtime = dict
                self.extra = typing.Never if self.closed else _extra_items(base)
                if self.extra is not Any and self.extra is not typing.Never:
                    self.children += (self.extra,)
            else:
                self.runtime = base
        else:
            self.runtime = _runtime_type(base)

    def _resolve_collection(self):
        self.runtime = self.origin
        # Bare typing.Tuple accepts any length. Both tuple[()] forms mean empty.
        if self.origin is tuple:
            if self.base is typing.Tuple:  # noqa: UP006 - distinguish the bare typing alias
                return
            if len(self.args) == 2 and self.args[1] is Ellipsis:
                self.children = self.args[:1]
            else:
                self.fixed_tuple = True
                self.children = self.args
            return

        if not self.args and not isinstance(self.base, GenericAlias):
            return
        expected = 2 if self.origin in _MAPPINGS else 1
        if len(self.args) != expected:
            raise SchemaError("invalid collection type arguments")
        self.children = self.args


def _literal_allowed(value):
    return type(value) in (int, str, bool, bytes, type(None)) or isinstance(value, Enum)


def _matches_literal(value, options):
    # Equality alone would conflate True and 1.
    for option in options:
        if type(value) is type(option):
            if isinstance(option, Enum):
                if value is option:
                    return True
            elif value == option:
                return True
    return False


class _Run:
    def __init__(self) -> None:
        # Classes and Annotated metadata need not be hashable.
        self.schemas: dict[int, _Schema] = {}
        self.active: set[tuple[int, int | str]] = set()

    def scan(self, root: Any) -> None:
        """Resolve every reachable declaration, including unused union branches."""
        fields_by_class: dict[int, dict[str, tuple[Any, bool]]] = {}
        pending = [root]
        while pending:
            hint = pending.pop()
            key = id(hint)
            if key in self.schemas:
                continue
            schema = _Schema(hint, fields_by_class)
            self.schemas[key] = schema
            pending.extend(schema.children)

        # A union retries the same value. Only cycles consisting entirely of
        # union edges can recurse without descending into a field or item.
        checked: set[int] = set()
        for key in self.schemas:
            self._check_union(key, set(), checked)

    def _check_union(self, key: int, active: set[int], checked: set[int]) -> None:
        schema = self.schemas[key]
        if key in checked or schema.origin not in _UNIONS:
            return
        if key in active:
            raise SchemaError("cyclic type alias")
        active.add(key)
        for branch in schema.children:
            self._check_union(id(branch), active, checked)
        active.remove(key)
        checked.add(key)

    def visit(
        self, hint: Any, value: Any, path: str = "$", prefix: str = ""
    ) -> abc.Generator[Issue, None, None]:
        schema = self.schemas[id(hint)]
        if schema.origin in _UNIONS:
            for branch in schema.children:
                # Release the failed branch's active path before trying another.
                with closing(self.visit(branch, value, path)) as issues:
                    if next(issues, None) is None:
                        break
            else:
                yield Issue(path=path, code=prefix + "union")
                return
        elif schema.origin is Literal:
            if not _matches_literal(value, schema.args):
                yield Issue(path=path, code=prefix + "literal")
                return
        elif schema.runtime is not None and not isinstance(value, schema.runtime):
            yield Issue(path=path, code=prefix + "type")
            return

        # Parent checks may assume that all children have already passed.
        if schema.members is not None or schema.origin in _COLLECTIONS:
            # Iterating a single character can produce a new, equal string.
            # Use identity elsewhere to avoid hashing arbitrary input objects.
            identity = value if type(value) is str and len(value) == 1 else id(value)
            key = (id(schema), identity)
            if key in self.active:
                yield Issue(path=path, code=prefix + "cycle")
                return

            # Shared children are valid once the previous traversal has ended.
            self.active.add(key)
            failed = False
            try:
                for issue in self.contents(schema, value, path, prefix):
                    failed = True
                    yield issue
            finally:
                self.active.remove(key)
            if failed:
                return
        for check in schema.checks:
            if check.predicate(value) is not True:
                yield Issue(path=path, code=prefix + check.code)

    def contents(self, schema, value, path, prefix):
        if is_typeddict(schema.base):
            yield from self.typed_dict(schema, value, path, prefix)
        elif schema.members is not None:
            yield from self.dataclass_fields(schema.members, value, path, prefix)
        elif schema.fixed_tuple:
            yield from self.fixed_tuple(schema.children, value, path, prefix)
        elif not schema.children:
            return
        elif schema.origin in _MAPPINGS:
            key_type, item_type = schema.children
            for key, item in value.items():
                item_path = _key(path, key)
                yield from self.visit(key_type, key, item_path, prefix + "key.")
                yield from self.visit(item_type, item, item_path, prefix)
        else:
            is_set = schema.origin in _SETS
            for index, item in enumerate(value):
                suffix = f"{{{index}}}" if is_set else f"[{index}]"
                yield from self.visit(schema.children[0], item, path + suffix, prefix)

    def fixed_tuple(self, hints, value, path, prefix):
        if len(value) != len(hints):
            yield Issue(path=path, code=prefix + "length")
            return
        # A tuple subclass can yield a different number of items than len reports.
        items = iter(value)
        missing = object()
        for index, hint in enumerate(hints):
            item = next(items, missing)
            if item is missing:
                yield Issue(path=path, code=prefix + "length")
                return
            yield from self.visit(hint, item, f"{path}[{index}]", prefix)
        if next(items, missing) is not missing:
            yield Issue(path=path, code=prefix + "length")

    def dataclass_fields(self, members, value, path, prefix):
        for name, (hint, _) in members.items():
            field_path = _key(path, name)
            try:
                item = getattr(value, name)
            except AttributeError:
                yield Issue(path=field_path, code=prefix + "object.missingKey")
            else:
                yield from self.visit(hint, item, field_path, prefix)

    def typed_dict(self, schema, value, path, prefix):
        # Read present items once so that defaultdict cannot create missing fields.
        known = {}
        for key, item in value.items():
            if not isinstance(key, str):
                yield Issue(path=_key(path, key), code=prefix + "key.type")
            elif key in schema.members:
                known[key] = item
            elif schema.extra is typing.Never:
                yield Issue(path=_key(path, key), code=prefix + "object.unknownKey")
            elif schema.extra is not Any:
                yield from self.visit(schema.extra, item, _key(path, key), prefix)

        for name, (hint, required) in schema.members.items():
            if name in known:
                yield from self.visit(hint, known[name], _key(path, name), prefix)
            elif required:
                yield Issue(path=_key(path, name), code=prefix + "object.missingKey")


def _issues(value: object, schema: Any) -> abc.Generator[Issue, None, None]:
    run = _Run()
    # Even a caller asking for just one issue needs a fully checked schema.
    run.scan(schema)
    return run.visit(schema, value)


def validate(value: object, schema: Any) -> list[Issue]:
    """値の検証エラーを一覧で返します。成功時は空リストです。"""
    return list(_issues(value, schema))


def is_valid(value: object, schema: TypeForm[T]) -> TypeGuard[T]:
    """最初のエラーで False を返し、成功時は value の型を T に絞り込みます。"""
    with closing(_issues(value, schema)) as issues:
        return next(issues, None) is None


def require(value: object, schema: TypeForm[T]) -> T:
    """成功時は元の値を返し、失敗時は全エラーを含む ValidationError を送出します。"""
    issues = validate(value, schema)
    if issues:
        raise ValidationError(issues)
    return cast(T, value)


def validated(cls: type[T]) -> type[T]:
    """@dataclass の上に配置し、初期化が完了したインスタンスを検証します。"""
    if (
        not isinstance(cls, type)
        or not is_dataclass(cls)
        or "__dataclass_fields__" not in vars(cls)
    ):
        raise SchemaError("@validated must be above @dataclass")
    if "__init__" not in vars(cls):
        raise SchemaError("@validated requires its own __init__")

    original = cls.__init__

    @wraps(original)
    def init(self, *args, **kwargs):
        if original(self, *args, **kwargs) is not None:
            raise TypeError("__init__() must return None")
        require(self, cls)

    setattr(cls, "__init__", init)  # noqa: B010 - type checkers disallow method assignment
    return cls
