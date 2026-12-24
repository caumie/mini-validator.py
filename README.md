# MiniValidator for Python

**Standard Python types, runtime validation. No coercion, no runtime dependencies, one source file.**

Python標準の型宣言に実行時の検証能力を付与する、小さなバリデーションライブラリです。
`dataclass` と `TypedDict` をそのまま使用し、`Annotated` で値の制約を宣言します。
独自のデータモデル、型変換、シリアライズは提供しません。

[JavaScript版 MiniValidator](https://github.com/caumie/mini-validator) の非変換・全件検証・単一ファイルという方針を継承し、APIはPythonの流儀に合わせています。

- Python 3.11 以降を対象（動作確認済みバージョンはテスト結果を参照）
- 実行時の外部パッケージ依存なし
- MIT License

## Installation

`mini_validator.py` をプロジェクト内のインポート可能な場所にコピーしてください。追加パッケージは不要です。現在はソースファイルによる配布を前提としており、PyPIへの公開は行っていません。

## Quick start: dataclass

```python
from dataclasses import dataclass
from typing import Annotated
from mini_validator import validated, Length, Range, ValidationError

@validated
@dataclass(frozen=True, slots=True)
class Payload:
    name: Annotated[str, Length(1, 50)]
    age: Annotated[int, Range(0, 120)]

payload = Payload(name="田中", age=30)
assert payload.age == 30

try:
    Payload(name="", age=-1)
except ValidationError as exc:
    assert exc.issues == [
        {"path": "$.name", "code": "length"},
        {"path": "$.age", "code": "range"},
    ]
else:
    raise AssertionError("validation should fail")
```

`@validated` は必ず `@dataclass` の上に置きます。Pythonは下からデコレーターを適用するため、既に生成されたデータクラスに検証を追加できます。親クラスの継承は不要です。`frozen`、`slots`、`kw_only`、デフォルト値、`replace()` などは標準のdataclass機能です。

## Field relationships: use standard Python

複数のフィールドにまたがる条件は独自APIではなく、標準の `__post_init__` に記述します。

```python
from dataclasses import dataclass, field
from datetime import date
from mini_validator import validated, ValidationError

@validated
@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date
    days: int = field(init=False)

    def __post_init__(self):
        if self.start > self.end:
            raise ValueError("start must not be later than end")
        object.__setattr__(self, "days", (self.end - self.start).days)

assert Period(date(2026, 1, 1), date(2026, 1, 3)).days == 2

try:
    Period("not a date", date(2026, 1, 3))
except ValidationError:
    pass
else:
    raise AssertionError("type error should precede the date comparison")

try:
    Period(date(2026, 1, 3), date(2026, 1, 1))
except ValueError as exc:
    assert str(exc) == "start must not be later than end"
else:
    raise AssertionError("invalid period should fail")
```

通常の生成時の検証順序：

1. dataclassがフィールドを初期化する。
2. `__post_init__` がある場合、呼び出し前に `init=True` の全フィールドを検証する。
3. 利用者の `__post_init__` を実行する。`super().__post_init__()` をMiniValidatorのために呼ぶ必要はない。
4. `__init__` の終了後、`init=False` の派生フィールドを含め全フィールドを検証する。

`__post_init__` がない場合は最後の検証だけを実行します。独自の `ValueError` などはそのまま伝播し、MiniValidatorのエラー一覧には変換しません。入力項目を後から正規化することを目的としたライブラリではありません。`Check` は複数回評価されることがあるため、副作用のない関数を使用してください。

## Quick start: TypedDict

`TypedDict` は実行時には通常の辞書です。標準のコンストラクタや辞書リテラルには自動検証を追加しません。検証して型を確定したい時点で `require()` を呼び出します。

```python
from typing import Annotated, TypedDict, NotRequired
from mini_validator import Range, Length, require, is_valid, validate

class Employee(TypedDict):
    id: Annotated[int, Range(1, 999999)]
    name: Annotated[str, Length(1, 50)]
    memo: NotRequired[str | None]

raw: object = {"id": 100, "name": "田中"}
employee = require(Employee, raw)
assert employee is raw  # コピー・変換しない
assert employee["id"] == 100

if is_valid(raw, Employee):
    assert raw["name"] == "田中"

assert validate(Employee, {"id": 0, "name": ""}) == [
    {"path": "$.id", "code": "range"},
    {"path": "$.name", "code": "length"},
]
```

`dataclass` と `TypedDict` に用途の制限はありません。クラスインスタンスとして扱うか、辞書のまま扱うかで選択できます。複数項目の不変条件を生成時に保証したい場合にはdataclassと `__post_init__` を選択してください。

## Public API

| API | 成功時 | 検証失敗時 |
|---|---|---|
| `@validated` | 通常のdataclassインスタンスを生成 | `ValidationError` |
| `validate(schema, value)` | `[]` | `list[Issue]` |
| `require(schema, value)` | 元の値（型 `T`） | `ValidationError` |
| `is_valid(value, schema)` | `True`（`TypeGuard[T]`） | `False` |

`validate()` は任意の対応済み型式を受け取り、データの問題を一覧で返します。`require()` と `is_valid()` は型情報を伝達するため、現在はクラスまたはTypedDictを対象とします。`list[int]` や `int | str`、`Annotated[int, ...]` などの型式を直接検証する場合は `validate()` を使ってください。これらは `type[T]` の範囲を超えるため、静的型推論を無理に装いません。

すべてのAPIは同じ内部検証エンジンを使用します。`ValidationError` は `ValueError` のサブクラスで、`.issues` にエラー一覧を保持します。未対応の型や不正なスキーマは `SchemaError`（`TypeError` のサブクラス）になります。`is_valid()` でもスキーマ定義エラーを `False` に隠しません。

### Supported types

| 型宣言 | 検証内容 |
|---|---|
| `str`, `int`, `float`, `bool`, `bytes` | 厳密な実行時型 |
| `Decimal`, `date`, `datetime` | 厳密な実行時型 |
| `None`, `type(None)` | Noneのみ |
| `Any` | 検証を行わない |
| `Literal[...]` | 型と値の一致（整数、文字列、真偽値、bytes、None、Enumメンバー） |
| `T \| U`, `Optional[T]` | いずれかの型に適合 |
| `list[T]`, `dict[K, V]` | 全要素・全キーと値 |
| `tuple[T, ...]`, `tuple[T, U]`, `tuple[()]` | 全要素、必要に応じて長さ |
| `dataclass` | 宣言されたフィールド |
| `TypedDict` | 宣言されたキー、必須項目、項目の値 |
| `Required[T]`, `NotRequired[T]`, `total=False` | TypedDictの必須／省略可能項目 |
| `ReadOnly[T]` | Python 3.13以降のTypedDict修飾子を解釈（実行時の変更禁止はしない） |
| その他の通常クラス | `isinstance()` による検証 |

裸の `list`、`dict`、`tuple` および対応する `typing.List/Dict/Tuple` は要素の型を指定しないため、要素を検証しません。型パラメータ付きのコレクションは全件を検証します。

### Value constraints

| 制約 | 意味 |
|---|---|
| `Range(minimum, maximum)` | 数値の範囲（両端を含む） |
| `Length(minimum, maximum)` | `len()` の範囲（両端を含む） |
| `Pattern(pattern)` | 正規表現による文字列全体の一致（`re.fullmatch`） |
| `Check(function, code="check")` | 任意の検証条件。Trueなら成功、Falseなら失敗 |
| `Loose` | オブジェクトの未知キーを許容するマーカー |

```python
from typing import Annotated
from mini_validator import Check, Length, Pattern, Range, validate

Code = Annotated[str, Length(6, 6), Pattern(r"[0-9]{6}")]
Even = Annotated[int, Range(0, 100), Check(lambda n: n % 2 == 0)]
assert validate(Code, "123456") == []
assert validate(Even, 8) == []
assert validate(Even, 9) == [{"path": "$", "code": "check"}]
```

型の検証に成功してから制約を実行します。`Check` の関数は通常の同期関数とし、厳密に `True` を返した場合にのみ成功します。独自関数の例外はそのまま伝播します。非同期関数、外部I/Oや副作用を伴う処理は対象外です。未対応のAnnotatedメタデータはスキーマエラーになります。

### Strict and loose objects

デフォルトでは未知キーを拒否します。`Loose` は指定したオブジェクトのみに適用され、入力から項目を削除しません。必須項目と既知キーの値は引き続き検証します。

```python
from typing import Annotated, TypedDict
from mini_validator import Loose, require, validate

class Item(TypedDict):
    id: int

class Response(TypedDict):
    items: list[Annotated[Item, Loose]]

raw = {"items": [{"id": 1, "extra": "keep"}]}
assert validate(Response, raw) == []
assert require(Response, raw) is raw
assert validate(Response, {**raw, "extra": 1})[0]["code"] == "object.unknownKey"
assert require(Item, raw["items"][0], loose=True) is raw["items"][0]
```

ルートのオブジェクトだけを緩く検証するには、各関数の `loose=True` を使用できます。非文字列キーはLooseでも拒否します。通常の `dict[K, V]` には未知キーという概念がないためLooseを使用しません。

### Structural validation versus actual types

`validate()` はdataclassに対し、インスタンスだけでなくコンストラクタの引数に相当する辞書構造も検証できます。辞書の場合は `init=True` のフィールドを対象とし、デフォルトのある項目の欠落を許可します。デフォルトを補完せず、クラスを生成せず、`__post_init__` も実行しません。

`require()` と `is_valid()` は辞書をdataclass型として認めません。入れ子のdataclassでも同様です。型の伝達と実際の値の整合性を優先します。

```python
from dataclasses import dataclass
from mini_validator import validated, validate, is_valid, require

@validated
@dataclass(frozen=True)
class Point:
    x: int

raw = {"x": 1}
assert validate(Point, raw) == []
assert not is_valid(raw, Point)
p = Point(**raw)
assert require(Point, p) is p
```

`validate()` / `require()` / `is_valid()` は、既存のインスタンスに対しても `__post_init__` を再実行しません。したがって、利用者独自のフィールド間条件まで改めて保証するAPIではありません。

### Numeric policy

- `int` に `bool`、`float` に `int` を許可しません（静的型チェッカーの数値型ルールとは異なる場合があります）。
- `float` と `Decimal` では NaN、正負のInfinityを拒否します。`date` に `datetime` を許可しません。
- `Any`、型指定のないコレクションの要素、Looseで無視するキー、通常クラスによる広い型指定には、この有限値規則は伝播しません。
- 数値の丸め、文字列からの数値変換、型変換は行いません。

### Errors and limits

`Issue` は `{"path": str, "code": str}` です。パスは `$` をルートとする診断用表記で、完全なJSONPath仕様ではありません。Unionは一致する分岐がなければ `union` エラーを返します。

| Code | Meaning |
|---|---|
| `type`, `finite`, `literal`, `union` | 型、有限値、固定値、Unionの不一致 |
| `length`, `range`, `pattern`, `check` | 値の制約違反（Checkで任意コードを指定可能） |
| `object.missingKey`, `object.unknownKey` | 必須項目の欠落、未知キー |
| `key.type`, `key.*` | 辞書キーの不正 |
| `cycle` | 検証対象の循環参照 |
| `limit.depth`, `limit.nodes`, `limit.issues` | 検証上限超過 |

```python
from mini_validator import validate

assert validate(list[int], [1, 2, "bad"]) == [{"path": "$[2]", "code": "type"}]
assert validate(list[int], [1, 2, 3], max_nodes=2)[0]["code"] == "limit.nodes"
```

明示的な3つの関数で `max_depth=64`（0〜100）、`max_nodes=100000`、`max_issues=1000` を変更できます。後二者は正の整数です。上限を超える場合、部分的な検証結果ではなく上限エラーを返します。Unionの候補も走査上限に含まれます。スキーマもデータとは別に事前検証し、未対応型は空のコレクションや選ばれなかったUnion分岐でも拒否します。自動検証は標準の上限を用います（前後の検証パスごと）。

## Static typing and invariants

`@validated` は元のクラスを返し、`Annotated` の基本型を静的型チェッカーが理解できるようにします。`require()` はジェネリックな戻り値、`is_valid()` は `TypeGuard` を利用します。ただし、値の範囲や文字数は静的型チェッカーが保証しません。`TypedDict` の必須項目と値の型は静的に扱えますが、検証後に辞書を書き換えることは可能です。

`frozen=True` も浅い不変性です。内部の `list` や `dict` は変更できます。不変条件を維持したい場合は、可能な範囲で不変な値（tuple、不変dataclass等）を組み合わせてください。`object.__new__`、デシリアライズ等でコンストラクタを迂回する経路、任意の属性変更は保証範囲外です。

### Decorator compatibility

- デコレーターはdataclassの `__init__` と既存の `__post_init__` をラップします。クラスの置換や親クラスの追加はしません。
- dataclassの派生クラスごとに `@validated` を明示してください。親のデコレーターだけでは派生クラスの新しいフィールドの検証は保証しません。
- 継承した `__post_init__` は通常のPythonの規則に従います。親の業務条件を実行したければ通常どおり `super()` 等を使います（slots付きdataclassの `super()` にはPython自身の制約があります）。
- 独自の `__init__` も終了後に検証しますが、その内部で `__post_init__` を呼ばない場合、途中の検証は行いません。自身の `__init__` がない `init=False` クラスは非対応です。
- `InitVar` は非対応です。ローカルスコープの遅延評価された型参照は、標準の `get_type_hints()` で解決できる必要があります。
- ジェネリックなユーザー定義クラス、Protocol、`set[T]`、`TypedDict` の `closed` / `extra_items`、`type` 文で作る型エイリアスなどは対象外です。`Alias = Annotated[...]` の通常の別名は利用できます。
- 自動検証はコンストラクタに付加するもので、属性代入時、独自メソッドの引数・戻り値、コンストラクタを経由しない生成の検証は行いません。

## Responsibility boundary

MiniValidatorは、信頼されたPythonコードで定義したスキーマに対してデータを検証するライブラリです。`get_type_hints()` はアノテーション式を評価します。信頼できないコード・スキーマ・任意のPythonオブジェクトに対するサンドボックスではありません。

正規表現の実行時間、独自Checkの動作、入力データ全体のサイズ、JSONデコード、認証・認可、SQLやHTMLへの安全な出力、業務上の外部整合性は利用側の責任です。エラーパスには入力のキーが含まれるため、ログや外部への出力では機密情報に注意してください。ライブラリはデータをコピー・変換・補完・削除しませんが、利用者の関数やクラスによる副作用までは制御しません。

## Migration from the previous prototype

従来の `Validated` 継承、`Fields`、`__checks__`、関数の `checks=` オプションは廃止しました。`@validated` を `@dataclass` の上に置き、フィールド間の条件は `__post_init__` へ移してください。`@invariant` は採用していません。独自の値制約は引き続き `Annotated[T, Check(...)]` で定義できます。

## Development and tests

```sh
python -m unittest discover -v
```

静的型テストとカバレッジ計測は任意の開発用ツールを使用します（ライブラリの実行時依存ではありません）。

```sh
python -m pip install mypy pyright coverage
python typing_tests/check.py
python -m coverage run --branch -m unittest discover
python -m coverage report -m --include=mini_validator.py
```

GitHub ActionsではPythonのバージョン別のランタイムテストと、mypy・Pyrightによる型テストを実行します。README内のPythonコード例も自動テストに含まれます。実測結果と未確認事項は `test-results.txt` を参照してください。

## License

MIT — Copyright (c) 2026 caumie. See [LICENSE](LICENSE).
