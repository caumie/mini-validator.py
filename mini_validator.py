"""MiniValidator: non-coercing runtime validation (Python 3.11+, stdlib only)."""
from dataclasses import MISSING, InitVar, dataclass, fields, is_dataclass
from decimal import Decimal
from datetime import date, datetime
from collections.abc import Sized
from enum import Enum
from functools import wraps
import math
import re
from types import UnionType
import typing
from typing import (Annotated, Any, Callable, Literal, NotRequired,
                    Required, Tuple, TypeGuard, TypeVar, TypedDict, Union,
                    cast, get_args, get_origin, get_type_hints, is_typeddict)

__all__ = ["validate", "is_valid", "require", "validated", "ValidationError",
           "SchemaError", "Issue", "Loose", "Check", "Length", "Range", "Pattern"]
T = TypeVar("T")


class Issue(TypedDict):
    path: str
    code: str


class ValidationError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(f"{i['path']}: {i['code']}" for i in issues))


class SchemaError(TypeError):
    """Invalid or unsupported schema, not an invalid input value."""


@dataclass(frozen=True)
class Check:
    predicate: Callable[[Any], bool]
    code: str = "check"
    _kind: str = ""  # internal marker for built-in rule compatibility

    def __post_init__(self) -> None:
        if not callable(self.predicate) or not isinstance(self.code, str) or not self.code:
            raise SchemaError("Check needs a callable and nonempty code")


def Length(minimum: int, maximum: int) -> Check:
    if type(minimum) is not int or type(maximum) is not int or not 0 <= minimum <= maximum:
        raise ValueError("invalid length bounds")
    return Check(lambda v: minimum <= len(v) <= maximum, "length", "length")


def Range(minimum: int | float | Decimal, maximum: int | float | Decimal) -> Check:
    if not all(_finite(v) and type(v) in (int, float, Decimal) for v in (minimum, maximum)) or not minimum <= maximum:
        raise ValueError("invalid range bounds")
    return Check(lambda v: minimum <= v <= maximum, "range", "range")


def Pattern(pattern: str) -> Check:
    regex = re.compile(pattern)
    return Check(lambda v: regex.fullmatch(v) is not None, "pattern", "pattern")


class Loose:
    """Annotated marker: ignore unknown dictionary keys locally."""


def _finite(v: Any) -> bool:
    if isinstance(v, float):
        return math.isfinite(v)
    if isinstance(v, Decimal):
        return v.is_finite()
    return True


def _issue(path: str, code: str) -> Issue:
    return {"path": path, "code": code}


def _key(path: str, key: Any) -> str:
    return f"{path}.{key}" if isinstance(key, str) and key.isidentifier() else f"{path}[{key!r}]"


# Each validation uses a private schema cache; no persistent state or stale schemas.
_QUALIFIERS = (Required, NotRequired) + ((getattr(typing, "ReadOnly"),) if hasattr(typing, "ReadOnly") else ())


def _unwrap_field(hint: Any, required: bool) -> tuple[Any, bool]:
    origin = get_origin(hint)
    if origin in _QUALIFIERS:
        if origin is Required:
            required = True
        elif origin is NotRequired:
            required = False
        return _unwrap_field(get_args(hint)[0], required)
    if origin is Annotated:
        base, *metadata = get_args(hint)
        base, required = _unwrap_field(base, required)
        return Annotated[base, *metadata], required
    return hint, required


@dataclass
class _Node:
    schema: Any
    origin: Any = None
    args: tuple[Any, ...] = ()
    children: tuple["_Node", ...] = ()
    rules: tuple[Check, ...] = ()
    loose: bool = False
    bare_tuple: bool = False
    kind: str = ""
    members: tuple[tuple[str, "_Node", bool, bool], ...] = ()  # name, node, required, init


class _Compiler:
    def __init__(self, max_depth: int, max_nodes: int):
        self.cache: dict[int, _Node] = {}
        self.max_depth, self.max_nodes = max_depth, max_nodes

    def compile(self, schema: Any, depth: int = 0) -> _Node:
        if id(schema) in self.cache:
            return self.cache[id(schema)]
        if depth > self.max_depth or len(self.cache) >= self.max_nodes:
            raise SchemaError("schema complexity limit exceeded")
        node = _Node(schema)
        self.cache[id(schema)] = node  # permits recursive schemas
        base = schema
        metadata: list[Any] = []
        if get_origin(base) is Annotated:
            base, *metadata = get_args(base)
        origin, args = get_origin(base), get_args(base)
        node.origin, node.args = origin, args
        node.bare_tuple = base is Tuple
        for item in metadata:
            if item is Loose:
                node.loose = True
            elif isinstance(item, Check):
                node.rules += (item,)
            else:
                raise SchemaError(f"unsupported Annotated metadata: {item!r}")
        child = lambda s: self.compile(s, depth + 1)
        if base is Any:
            node.kind = "any"
        elif base is None or base is type(None):
            node.kind = "none"
        elif origin in (Union, UnionType, list, dict, tuple):
            node.kind = "collection"
            if origin is list and not (base is typing.List or len(args) == 1):
                raise SchemaError("list needs one type argument")
            if origin is dict and not (base is typing.Dict or len(args) == 2):
                raise SchemaError("dict needs two type arguments")
            if origin in (Union, UnionType):
                if not args:
                    raise SchemaError("empty union")
                node.children = tuple(child(s) for s in args)
            elif origin is tuple and len(args) == 2 and args[1] is Ellipsis:
                node.children = (child(args[0]),)
            else:
                node.children = tuple(child(s) for s in args)
        elif origin is Literal:
            if not args or not all(type(v) in (int, str, bool, bytes, type(None)) or isinstance(v, Enum) for v in args):
                raise SchemaError("unsupported Literal values")
            node.kind = "literal"
        elif is_typeddict(base) or (isinstance(base, type) and is_dataclass(base)):
            node.kind = "typed_dict" if is_typeddict(base) else "dataclass"
            node.args = (base,)
            try:
                hints = get_type_hints(base, include_extras=True)
            except Exception as exc:
                raise SchemaError(f"cannot resolve annotations for {base!r}") from exc
            if node.kind == "typed_dict":
                if getattr(base, "__closed__", False) or getattr(base, "__extra_items__", None) not in (None, getattr(typing, "NoExtraItems", None)):
                    raise SchemaError("TypedDict closed/extra_items not supported; use Loose for extra keys")
                required_keys = base.__required_keys__
                members = []
                for name, hint in hints.items():
                    hint, required = _unwrap_field(hint, name in required_keys)
                    members.append((name, child(hint), required, True))
                node.members = tuple(members)
            else:
                if any(h is InitVar or isinstance(h, InitVar) for h in hints.values()):
                    raise SchemaError("dataclass InitVar is not supported")
                node.members = tuple((f.name, child(hints[f.name]),
                                      f.default is MISSING and f.default_factory is MISSING, f.init)
                                     for f in fields(base))
        elif origin is None and isinstance(base, type):
            node.kind = "class"
            node.args = (base,)
            if getattr(base, "_is_protocol", False):
                raise SchemaError("Protocol is not supported")
        else:
            raise SchemaError(f"unsupported schema: {schema!r}")
        if node.loose and node.kind not in ("dataclass", "typed_dict"):
            raise SchemaError("Loose requires a dataclass or TypedDict")
        for rule in node.rules:
            if isinstance(rule, Check) and rule._kind and not _compatible(node, rule._kind):
                raise SchemaError(f"{rule.code} is incompatible with this schema")
        return node


def _compatible(node: _Node, kind: str) -> bool:
    if node.kind == "collection" and node.origin in (Union, UnionType):
        return all(_compatible(c, kind) for c in node.children)
    if node.kind == "literal":
        types = tuple(type(v) for v in node.args)
    elif node.kind == "class":
        types = (node.args[0],)
    elif node.kind == "collection":
        types = (node.origin,)
    elif node.kind == "typed_dict":
        types = (dict,)
    else:
        return False
    if kind == "range":
        return all(t in (int, float, Decimal) for t in types)
    if kind == "pattern":
        return all(issubclass(t, str) for t in types)
    return all(issubclass(t, Sized) for t in types)


class _Limit(Exception):
    def __init__(self, path: str, code: str):
        self.issue = _issue(path, code)


class _Runner:
    def __init__(self, max_depth: int, max_nodes: int, max_issues: int, *, initial: bool = False):
        self.max_depth, self.remaining, self.max_issues = max_depth, max_nodes, max_issues
        self.active: set[tuple[int, int]] = set()
        self.initial = initial

    def tick(self, path: str) -> None:
        self.remaining -= 1
        if self.remaining < 0:
            raise _Limit(path, "limit.nodes")

    def add(self, issues: list[Issue], new: list[Issue], path: str) -> None:
        if len(issues) + len(new) > self.max_issues:
            raise _Limit(path, "limit.issues")
        issues.extend(new)

    def visit(self, n: _Node, v: Any, p: str, shape: bool, depth: int = 0) -> list[Issue]:
        self.tick(p)
        if depth > self.max_depth:
            raise _Limit(p, "limit.depth")
        pair = (id(n), id(v))
        if pair in self.active:
            return [_issue(p, "cycle")]
        self.active.add(pair)
        try:
            issues = self.base(n, v, p, shape, depth)
            if not issues:
                for rule in n.rules:
                    self.tick(p)
                    if rule.predicate(v) is not True:
                        self.add(issues, [_issue(p, rule.code)], p)
            return issues
        finally:
            self.active.remove(pair)

    def base(self, n: _Node, v: Any, p: str, shape: bool, depth: int) -> list[Issue]:
        issues: list[Issue] = []
        error = lambda code: [_issue(p, code)]
        def visit(node: _Node, value: Any, path: str, allow_shape: bool = shape) -> list[Issue]:
            return self.visit(node, value, path, allow_shape, depth + 1)
        def add(new: list[Issue]) -> None:
            self.add(issues, new, p)
        if n.kind == "any":
            return []
        if n.kind == "none":
            return [] if v is None else error("type")
        if n.kind == "literal":
            return [] if any(type(v) is type(x) and v == x for x in n.args) else error("literal")
        if n.kind == "class":
            base = n.args[0]
            matches = type(v) is base if base in (str, int, float, bool, bytes, Decimal, date, datetime) else isinstance(v, base)
            if not matches:
                return error("type")
            return [] if base not in (float, Decimal) or _finite(v) else error("finite")
        if n.kind == "collection":
            origin, args, children = n.origin, n.args, n.children
            if origin in (Union, UnionType):
                return [] if any(not visit(c, v, p) for c in children) else error("union")
            if not isinstance(v, origin):
                return error("type")
            if origin is list and children:
                for i, item in enumerate(v):
                    add(visit(children[0], item, f"{p}[{i}]"))
            elif origin is dict and children:
                for key, item in v.items():
                    path = _key(p, key)
                    add([_issue(i["path"], "key." + i["code"]) for i in visit(children[0], key, path)])
                    add(visit(children[1], item, path))
            elif origin is tuple:
                if not args:
                    return [] if n.bare_tuple or not v else error("length")
                repeat = len(args) == 2 and args[1] is Ellipsis
                if not repeat and len(children) != len(v):
                    return error("length")
                for i, item in enumerate(v):
                    add(visit(children[0] if repeat else children[i], item, f"{p}[{i}]"))
            return issues
        base = n.args[0]
        instance = n.kind == "dataclass" and isinstance(v, base)
        if not instance and not (isinstance(v, dict) and (shape or n.kind == "typed_dict")):
            return error("type")
        members = tuple(m for m in n.members if m[3] or (instance and not (self.initial and depth == 0)))
        names = {m[0] for m in members}
        if not instance:
            for key in v:
                self.tick(p)
                if not isinstance(key, str):
                    add([_issue(_key(p, key), "key.type")])
                elif not n.loose and key not in names:
                    add([_issue(_key(p, key), "object.unknownKey")])
        for name, child, required, _ in members:
            self.tick(p)
            path = _key(p, name)
            if instance:
                if not hasattr(v, name):
                    add([_issue(path, "object.missingKey")])
                    continue
                item = getattr(v, name)
            elif name in v:
                item = v[name]
            else:
                if required:
                    add([_issue(path, "object.missingKey")])
                continue
            add(visit(child, item, path, shape and not instance))
        return issues


def _run(schema: Any, value: object, shape: bool, max_depth: int, max_nodes: int, max_issues: int,
         loose: bool = False, *, initial: bool = False) -> list[Issue]:
    if type(loose) is not bool:
        raise SchemaError("loose must be bool")
    if loose:
        schema = Annotated[schema, Loose]
    if (type(max_depth) is not int or not 0 <= max_depth <= 100
            or type(max_nodes) is not int or max_nodes < 1
            or type(max_issues) is not int or max_issues < 1):
        raise ValueError("invalid validation limits (max_depth: 0..100; others: positive integers)")
    node = _Compiler(100, 10000).compile(schema)
    try:
        return _Runner(max_depth, max_nodes, max_issues, initial=initial).visit(node, value, "$", shape)
    except _Limit as exc:
        return [exc.issue]


def validate(schema: Any, value: object, *, max_depth: int = 64,
             max_nodes: int = 100000, max_issues: int = 1000,
             loose: bool = False) -> list[Issue]:
    """Check as-is; dataclass schemas also accept constructor-shaped dictionaries."""
    return _run(schema, value, True, max_depth, max_nodes, max_issues, loose)


def is_valid(value: object, schema: type[T], *, max_depth: int = 64,
             max_nodes: int = 100000, max_issues: int = 1000,
             loose: bool = False) -> TypeGuard[T]:
    """Narrow actual classes/TypedDicts; do not mistake dicts for dataclasses."""
    if not isinstance(schema, type) or schema is Any:
        raise SchemaError("is_valid requires a class or TypedDict; use validate for type expressions")
    return not _run(schema, value, False, max_depth, max_nodes, max_issues, loose)


def require(schema: type[T], value: object, *, max_depth: int = 64,
            max_nodes: int = 100000, max_issues: int = 1000,
            loose: bool = False) -> T:
    """Return the original checked value with its static type, or raise."""
    if not isinstance(schema, type) or schema is Any:
        raise SchemaError("require requires a class or TypedDict; use validate for type expressions")
    issues = _run(schema, value, False, max_depth, max_nodes, max_issues, loose)
    if issues:
        raise ValidationError(issues)
    return cast(T, value)


def validated(cls: type[T]) -> type[T]:
    """Add constructor validation to a standard dataclass. Apply above @dataclass."""
    if not isinstance(cls, type) or not is_dataclass(cls) or "__dataclass_fields__" not in vars(cls):
        raise SchemaError("@validated must be above @dataclass")
    if vars(cls).get("_mini_validator_applied", False):
        return cls
    if "__init__" not in vars(cls):
        raise SchemaError("@validated requires a dataclass with its own __init__")
    original_init = cls.__init__
    post_init = getattr(cls, "__post_init__", None)
    if post_init is not None:
        # Check constructor fields before user comparisons; derived fields may
        # not exist yet. The final pass checks the entire finished instance.
        @wraps(post_init)
        def checked_post_init(self: T, *args: Any, **kwargs: Any) -> None:
            issues = _run(cls, self, False, 64, 100000, 1000, initial=True)
            if issues:
                raise ValidationError(issues)
            post_init(self, *args, **kwargs)
        setattr(cls, "__post_init__", checked_post_init)

    @wraps(original_init)
    def checked_init(self: T, *args: Any, **kwargs: Any) -> None:
        result = original_init(self, *args, **kwargs)
        if result is not None:
            raise TypeError("__init__() must return None")
        require(cls, self)

    setattr(cls, "__init__", checked_init)
    setattr(cls, "_mini_validator_applied", True)
    return cls
