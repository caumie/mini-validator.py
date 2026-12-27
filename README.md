# MiniValidator for Python

Python 標準の型宣言に、実行時の値の検証を追加する小さなライブラリです。
主に次の用途で利用できます。

- dataclass の生成時に型や値の制約を検証する。
- REST API のリクエストやレスポンスなど、JSON から取得したデータを検証する。
- 設定ファイルやバッチ処理で扱う辞書・リストを検証する。

Python 3.11 以上。外部依存はなく、`mini_validator.py` をアプリケーションと同じディレクトリに置くだけで利用できます。
値の型変換は呼び出し側で行います。

## クイックスタート

注文を作るときに、商品コードは「英大文字2文字と数字3桁」、数量は「1〜99個」に制限してみましょう。
`@dataclass` の上に `@validated` を付けると、`Order(...)` を呼ぶたびに各フィールドを検証できます。

```python
from dataclasses import dataclass
from typing import Annotated, TypedDict

from mini_validator import Pattern, Range, StrictInt, ValidationError, validate, validated

@validated
@dataclass(frozen=True)
class Order:
    product_code: Annotated[str, Pattern(r"[A-Z]{2}[0-9]{3}")]
    quantity: Annotated[StrictInt, Range(1, 99)]


order = Order(product_code="AB123", quantity=2)

try:
    Order(product_code="abc", quantity=0)
except ValidationError as error:
    print(error)  # $.product_code: pattern; $.quantity: range


# API で受け取った辞書にも、同じ書き方で制約を指定できます。
class OrderInput(TypedDict):
    product_code: Annotated[str, Pattern(r"[A-Z]{2}[0-9]{3}")]
    quantity: Annotated[StrictInt, Range(1, 99)]


orders = [
    {"product_code": "AB123", "quantity": 2},
    {"product_code": "CD456", "quantity": 100},
]
assert validate(orders, list[OrderInput]) == [
    {"path": "$[1].quantity", "code": "range"},
]
```

`Annotated[型, 制約, ...]` を使うと、各フィールドの型と検証ルールをその場で指定できます。
注文をまとめて確認するには `validate(値, 型宣言)` を使います。`$[1].quantity` は2件目の注文の数量を指します。

## 外部 API のレスポンスや設定データを検証する

JSON を Python の値に変換した後、型宣言を使って検証できます。
たとえば、外部 API から受け取った商品一覧の構造を確認してから、後続処理に渡せます。

```python
import json
from typing import Annotated, TypedDict

from mini_validator import Length, Range, StrictInt, require


class Product(TypedDict):
    id: StrictInt
    name: Annotated[str, Length(1, 100)]
    stock: Annotated[StrictInt, Range(minimum=0)]


response_body = '[{"id": 1, "name": "Apple", "stock": 10}]'
products = require(json.loads(response_body), list[Product])
assert products[0]["stock"] == 10
```

REST API のリクエストを検証する場合も、JSON を解析してから `validate` を呼び出し、
エラー一覧を HTTP レスポンスに利用できます。Flask や Django 単体の JSON API、
AWS Lambda などでも同じ方法で使えます。

FastAPI の Pydantic モデル、Django Forms、Django REST Framework の Serializer を利用している場合は、
それぞれの入力処理と検証機能を活用できます。MiniValidator は、それらのフレームワークから独立した
業務用 dataclass や外部サービスのデータを検証する場面でも利用できます。

## 目的に合わせて API を選ぶ

| 目的 | 呼び出し | 成功時 | 失敗時 |
| --- | --- | --- | --- |
| フォームなどにエラーを一覧表示する | `validate(value, schema)` | 空リスト | `list[Issue]` |
| 条件分岐する | `is_valid(value, schema)` | `True` | 最初のエラーで `False` |
| 検証した値を後続処理に渡す | `require(value, schema)` | 元のオブジェクト | `ValidationError` |

```python
from mini_validator import ValidationError, is_valid, require, validate

raw: object = [1, 2, 3]
if is_valid(raw, list[int]):
    # 型チェッカーはこのブロック内で raw を list[int] として扱います。
    assert sum(raw) == 6

numbers = require(raw, list[int])
assert numbers is raw

invalid = [1, "2", None]
try:
    require(invalid, list[int])
except ValidationError as error:
    assert error.issues == validate(invalid, list[int])
    assert [issue["path"] for issue in error.issues] == ["$[1]", "$[2]"]
```

3つの関数はすべて、最初に型宣言全体を検査します。空のリストや、最初の候補が一致する
Union でも、不正な宣言があれば `SchemaError` が発生します。
値の検証では `validate` と `require` がエラーを集め、`is_valid` は失敗が確定した時点で後続の検証を省略します。

## 型の選び方

通常のクラスは Python の `isinstance` に従います。値は変換しません。
たとえば `int` は `True` を受け入れ、`float` は整数の `1` を拒否します。

```python
from typing import Annotated

from mini_validator import Strict, StrictInt, is_valid

assert is_valid(True, int)
assert not is_valid(True, StrictInt)
assert not is_valid("42", int)
assert not is_valid(1, float)
assert is_valid(1, int | float)

# 整数と浮動小数点数を許可し、bool を除外する
Number = StrictInt | float
assert is_valid(1, Number)
assert is_valid(1.5, Number)
assert not is_valid(False, Number)

# StrictInt は次の宣言の別名
assert not is_valid(True, Annotated[int, Strict(int)])
```

`Strict(T)` は `type(value) is T` を要求します。実行時のクラスを渡してください。
組み込み型には `StrictInt`、`StrictFloat`、`StrictStr`、`StrictBool`、`StrictBytes` を用意しています。

### コレクションと選択肢

| 型宣言 | 検証内容 |
| --- | --- |
| `list[int]`、`set[int]`、`frozenset[int]` | すべての要素が整数 |
| `dict[str, int]` | キーが文字列、値が整数 |
| `tuple[str, int]` | 2要素で、先頭が文字列、次が整数 |
| `tuple[int, ...]`、`tuple[()]` | 前者は任意個の整数、後者は空タプルのみ |
| `Sequence[T]`、`Mapping[K, V]`、`AbstractSet[T]` | 各抽象型に適合し、要素やキーが指定した型に一致。可変版にも対応 |
| `int \| str`、`Union[int, str]` | いずれかの候補に一致 |
| `str \| None` | 文字列または `None` |
| `Literal["draft", "published"]` | 指定した選択肢と型・値が一致 |
| `Any` | 任意の値を受け入れる |
| `list`、`dict` など型引数のない宣言 | コンテナ自体の型だけを検査 |

`Literal` には整数、真偽値、文字列、バイト列、`None`、列挙型のメンバーを指定できます。
Union は候補ごとに最初の失敗で次へ進み、どれかが成功すると終了します。
すべて失敗した場合は、その位置に `union` を1件返します。

## 値に制約を付ける

| 制約 | 判定方法 | エラーコード |
| --- | --- | --- |
| `Range(minimum=None, maximum=None)` | 数値が指定範囲内 | `range` |
| `Length(minimum=None, maximum=None)` | `len(value)` が指定範囲内 | `length` |
| `Pattern(pattern)` | 正規表現が文字列全体に一致 | `pattern` |
| `Strict(expected_type)` | 実行時の型が指定したクラスと同一 | `strict` |
| `Check(predicate, code="check")` | `predicate(value)` が `True` を返す | 指定した `code` |

### Range と Length の境界

上下限を含みます。**位置引数が1つなら下限**です。上限だけを指定するときは `maximum=` を使います。

| 条件 | 数値 | 文字数・要素数 |
| --- | --- | --- |
| 10以上 | `Range(10)` | `Length(10)` |
| 10以下 | `Range(maximum=10)` | `Length(maximum=10)` |
| 1以上10以下 | `Range(1, 10)` | `Length(1, 10)` |
| ちょうど10 | `Range(10, 10)` | `Length(10, 10)` |

上下限の少なくとも一方を指定してください。上下限が逆の場合や境界値が不正な場合は
`ValueError` が発生します。`Length` の境界は0以上の整数です。
`Range` は `int`、`float`、`Decimal` の境界を受け付け、無限大も指定できます。
NaN を境界に指定すると `ValueError`、検証対象に渡すと `range` になります。
有限値だけを許可するには `Check(math.isfinite)` を使えます。

### 正規表現と独自のチェック

```python
from typing import Annotated

from mini_validator import Check, Length, Pattern, StrictInt, validate

ProductCode = Annotated[str, Pattern(r"[A-Z]{2}[0-9]{3}")]
Even = Annotated[StrictInt, Check(lambda n: n % 2 == 0, code="even")]
Batch = Annotated[list[Even], Length(1, 10)]

assert validate("AB123", ProductCode) == []
assert validate("AB1234", ProductCode) == [{"path": "$", "code": "pattern"}]
assert validate([2, 3], Batch) == [{"path": "$[1]", "code": "even"}]
assert validate([], Batch) == [{"path": "$", "code": "length"}]
```

型と子要素がすべて検証に通ると、その値の制約を記述順に実行します。
`Check` は戻り値が厳密に `True` の場合に成功します。`1` は失敗です。
関数が送出した例外はそのまま呼び出し側に伝わります。
Union では同じ値を複数回検査する場合があるため、副作用のない関数を使ってください。
MiniValidator が認識しない `Annotated` のメタデータは無視します。

## 辞書のフィールドを定義する

`TypedDict` では、キーの省略と `None` の許可を個別に指定します。

```python
from typing import Annotated, NotRequired, TypedDict

from mini_validator import Closed, Strict, validate


class Profile(TypedDict):
    name: str
    nickname: str | None
    memo: NotRequired[str]


profile = {"name": "田中", "nickname": None}
assert validate(profile, Profile) == []
assert validate({"name": "田中"}, Profile) == [
    {"path": "$.nickname", "code": "object.missingKey"}
]
assert validate({**profile, "memo": None}, Profile) == [
    {"path": "$.memo", "code": "type"}
]

extra = {**profile, "age": 30}
assert validate(extra, Profile) == []
assert validate(extra, Annotated[Profile, Closed]) == [
    {"path": "$.age", "code": "object.unknownKey"}
]

ExactProfile = Annotated[Profile, Strict(dict), Closed]
assert validate(profile, ExactProfile) == []
```

- 通常の `TypedDict` は追加の文字列キーを許可します。文字列以外のキーは `key.type` になります。
- `Closed` は未宣言のキーを拒否します。括弧を付けずに指定します。入れ子では、閉じたい辞書ごとに指定してください。
- `Strict(dict)` は辞書の派生クラスを拒否します。`Closed` と併用できます。
- `total=False` で全キーを省略可能にし、必要なキーだけ `Required[T]` にできます。省略と `None` の両方を許可する場合は `NotRequired[T | None]` と書きます。
- 実行環境が提供する `ReadOnly`、`closed`、`extra_items` の型情報にも対応します。

## データクラスの初期化時に検証する

`@validated` を `@dataclass` の上に置きます。辞書を受け取る場合は、先に
`TypedDict` でキーと値を確認してからコンストラクターに渡せます。

```python
from dataclasses import dataclass
from typing import Annotated, TypedDict

from mini_validator import Closed, Range, StrictInt, ValidationError, require, validated

class OrderInput(TypedDict):
    quantity: Annotated[StrictInt, Range(minimum=1)]


@validated
@dataclass(frozen=True, slots=True)
class Order:
    quantity: Annotated[StrictInt, Range(minimum=1)]


data = require({"quantity": 2}, Annotated[OrderInput, Closed])
order = Order(**data)
assert require(order, Order) is order

try:
    Order(0)
except ValidationError as error:
    assert error.issues == [{"path": "$.quantity", "code": "range"}]
```

`@validated` はクラス自身の `__init__` が完了した時点で検証します。
`__post_init__` で計算した値や `init=False` のフィールドも対象です。
`InitVar` や `ClassVar` は対象外です。装飾した親クラスの初期化処理も呼ぶ場合は、
それぞれの初期化完了時に検証します。生成後に値を変更した場合は、必要な時点で再検証してください。

## エラーの読み方

`Issue` は `path` と `code` を持つ辞書です。ルートは `$`、フィールドは `$.name`、
配列の要素は `$[0]`、特殊文字を含むキーは `$['a.b']` のように表します。
集合の `${0}` は走査順で、表示順は固定されません。長いキーは省略される場合があります。

| コード | 原因 |
| --- | --- |
| `type` | 基本の型が一致しない |
| `literal` | 指定した選択肢に一致しない |
| `union` | どの候補にも一致しない |
| `cycle` | 再帰的な検証で同じ型宣言と値に戻った |
| `object.missingKey` | 必須キーやフィールドがない |
| `object.unknownKey` | 追加が禁止されているキーがある |
| `key.type`、`key.pattern` など | 辞書のキー自体の検証に失敗した |
| `length` | 長さの制約、または固定長タプルの要素数に違反した |

`ValidationError` は値の検証失敗を表す `ValueError` の派生クラスです。
`SchemaError` は宣言の問題を表す `TypeError` の派生クラスです。たとえば
`validate([], list[int, str])` はリストの型引数が多いため `SchemaError` を送出します。

再帰型の検証中に循環を検出すると、その経路の検証を終了します。
Union では残りの候補を試し、すべて失敗したときは `union` を返します。
同じオブジェクトを複数の項目で共有している場合は、項目ごとに検証します。

## 外部入力を検証するときの注意点

### 受け付ける項目と値を決める

たとえば、利用者が商品の数量と単価を入力する画面では、次のように指定できます。

```python
import math
from typing import Annotated, TypedDict

from mini_validator import Check, Closed, Range, StrictInt, validate


class LineItem(TypedDict):
    quantity: Annotated[StrictInt, Range(1, 99)]
    unit_price: Annotated[float, Check(math.isfinite, "finite"), Range(minimum=0)]


data = {"quantity": True, "unit_price": float("inf"), "approved": True}
issues = validate(data, Annotated[LineItem, Closed])
assert {issue["code"] for issue in issues} == {"strict", "finite", "object.unknownKey"}
```

`StrictInt` で真偽値を、`Check(math.isfinite)` で無限大と NaN を除外します。
この例の単価は `float` 型なので、10 円は `10.0` として渡します。

通常の `TypedDict` は未宣言のキーも元の辞書に保持します。`Closed` を使うと
例の `approved` のような追加項目を拒否できます。どの項目を誰が更新できるかは、
アプリケーション側で権限を確認してください。検証後に値を変更した場合は、使用前に再検証してください。

### 入力の大きさと処理量を管理する

- JSON などを解析する前に、アプリケーション側でリクエストサイズを制限してください。
  入力の深さや要素数にも用途に応じた上限を設けてください。循環がなくても、深い入れ子は Python の再帰上限に達する場合があります。
- `Length` は子要素を検証した後に実行します。大きなリストの走査を避けるには、検証前に件数を確認してください。
- `validate` と `require` は全エラーをメモリに保持します。合否だけが必要な場合は、失敗が確定した時点で終了する `is_valid` を使えます。
- `Pattern` は Python の `re` を使います。`validate` と `require` は同じ値の `Length` が失敗しても後続の `Pattern` を実行します。
  長い入力で照合時間が急増する正規表現を避け、必要に応じて照合前に文字数を制限してください。

### 型宣言・独自チェック・ログを管理する

型注釈の解決や `Check` の実行時には Python コードが動くため、開発者が管理する型宣言と関数を使ってください。
独自のチェック関数が送出した例外は呼び出し側に伝わります。
エラーの `path` には入力された辞書のキーが含まれます。ログやレスポンスに含める前に、個人情報などを必要に応じて伏せてください。

## 対応範囲と注意点

- クラスの注釈は `typing.get_type_hints` で解決します。参照先を解決できる場所に定義し、信頼できる型宣言を使ってください。
- Python 3.12 以降の `type` 文による非ジェネリックな別名に対応します。`type Tree = int | list[Tree]` のように要素やフィールドへ進む再帰を扱えます。`type Loop = int | Loop` は `SchemaError` になります。
- `@runtime_checkable` を付けた Protocol と、型引数のない `Callable`、`Iterable`、`Iterator` は実行時の型を確認します。イテレーターの要素は消費しません。
- 型引数付きの `Callable`、`Iterable`、`Iterator`、ユーザー定義のジェネリック型、`TypeVar`、`NewType`、クラスを並べたタプルは未対応です。

## 開発とテスト

実行時テストは `tests/test_*.py` に機能別に配置しています。この README の Python コード例も実行します。

```sh
python -m unittest discover -v
python -S -m unittest discover -q
```

静的型検査には `TypeForm` に対応した mypy、Pyright、typing_extensions を使います。
`is_valid` の型の絞り込み、`require` の戻り値の型、誤った使い方の検出を確認できます。

```sh
python tests/typing_contracts/check.py
```

## ライセンス

[MIT ライセンス](LICENSE)。[JavaScript 版 MiniValidator](https://github.com/caumie/mini-validator) を参考にしています。
