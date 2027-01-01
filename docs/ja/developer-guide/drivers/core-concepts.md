# ストレージドライバーのコアコンセプト

> [!TIP]
> **このドキュメントを読むタイミング**：テンプレートを実行した後、登録名 / ダイアレクト名 / 設定セクション / i18nキーの間の契約を理解したい場合、または接続プール、トランザクション接続、およびステートメント実行の漏斗を実装したい場合。テンプレートをまだ実行していない場合は、まず[ドライバー開発の入門](getting-started.md)を参照してください。

## 登録と発見

バックエンドは、内蔵の3種類に限定されないで登録と発見を行う。内蔵の sqlite はインポート時に自動で登録される。mysql / postgres は、独立した公式パッケージ（`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`）が entry-points を通じて登録され、外部のバックエンドも内蔵のバックエンドと同じ地位を持つ。

| 項目 | 説明 |
|---|---|
| 登録 / Register | パッケージモジュールをインポートする際に `register_storage_backend(name, cls)` を呼び出す。`ErisPulse.storage.backend` に登録名を記述することで有効化する。|
| 発見 / Discovery | `pyproject.toml` で entry-points グループ `erispulse.driver.storage` を宣言する（第2フィールドは driver、第3フィールドはカテゴリ；旧グループ `erispulse.storage.backends` もスキャン対応）。フレームワークがストレージインスタンスを作成する前にスキャンしてロードする。|
| バージョン宣言 / min_sdk_version | パッケージモジュールレベルの属性 `min_sdk_version = "x.y.z"`（フットプリント `2.13.0.dev0`）；フレームワークのロード時に検証し、満たさない場合は明確にエラーを報告してロードをスキップし、宣言されていない場合は許可する。|
| 名前の一貫性 / Naming | 登録名 = `dialect.name` = 設定セクション名 `ErisPulse.storage.<登録名>`、3つの部分が一致する。|
| 登録されていないバックエンド | エラーを報告し、現在利用可能なバックエンドをリストアップし、静かに sqlite に降格させない。|

登録表の照会：

```python
from ErisPulse.Core.storage import (
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
)

print(get_registered_backends())        # 登録されているバックエンド名
print(get_backend_schema("mydb"))       # 設定宣言からレンダリングされたフォーム schema
print(get_backend_config_class("mydb")) # ConfigClass 自体
```

## 四件套契約

SQL ドライバーは、4 つの宣言で構成され、フレームワークはこれらの宣言に基づいて設定テンプレート、パネルフォーム、および翻訳キーを生成します。

| 宣言 | 基底クラス | 機能 |
|---|---|---|
| `ConfigClass` | `BaseConfig`（dataclass） | フィールドは設定項目を表し、デフォルト値 / 説明 / コントロールはこの宣言から取得されます。設定セクションは `ErisPulse.storage.<登録名>` になります。 |
| `I18nClass` | `BaseI18n` | 翻訳キーの宣言であり、登録時に自動的に登録されます。`key` を明示的に指定しない場合、キーは `core.storage.cfg.<登録名>.<属性名>` になります。i18n ドメインは `storage.<登録名>` になります。 |
| `dialect` | `SQLDialect` のインスタンス | 登録名、ドライバーのインポート名、プレースホルダーのスタイル、列の型、UPSERT および DDL が含まれます。 |
| `Storage` | `SQLStorageBase` | 接続管理と実行フアット。クラス属性に `ConfigClass` / `I18nClass` / `dialect` をバインドします。 |

設定フィールドの説明は i18n キーを参照し、コントロールとグループは `metadata` に記述します。

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey


class MyI18nKeys(BaseI18n):
    host = I18nKey(default="Host", zh_CN="ホスト", zh_TW="ホスト", en="Host", ja="ホスト", ru="Хост")


@dataclass
class MyConfig(BaseConfig):
    host: str = field(
        default="127.0.0.1",
        metadata={
            "description": {"i18n": "core.storage.cfg.mydb.host", "default": "ホスト"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
```

完全に実行可能な骨格は、テンプレートリポジトリ `src/erispulse_storage_template/driver.py` を参照してください。

## 方言でオーバーライドすべきもの

| 成員 | デフォルト | オーバーライドするタイミング |
|---|---|---|
| `name` | `""` | 必須、登録名 |
| `extra_name` | `""` | 旧バージョンの設定セクション名との互換性がある場合に記入 |
| `driver_module` | `""`（依存がゼロの組み込みドライバー） | 第三者クライアントが必要な場合、そのインポート名を記入 |
| `translate_sql(sql)` | 入力された SQL をそのまま返す | 一般的な `?` 占位符をプラットフォーム固有のスタイル（`%s` / `$1..$n`）に変換 |
| `quote(name)` | `"name"` | プラットフォームの識別子引用スタイルが異なる場合（逆引き / 方括弧） |
| `key_column_type` / `value_column_type` | `TEXT` / `TEXT` | KV テーブルの主キーに長さ制限やバイナリ型が必要な場合 |
| `kv_table_ddl(...)` / `upsert_kv_sql(...)` | 一般的なテーブル作成と UPSERT | プラットフォームの構文が異なる場合（`ON CONFLICT` / `ON DUPLICATE KEY`） |

## 接続と実行のフランジ

`SQLStorageBase` はプラットフォーム固有の部分を7つのフックに集約し、その他の部分（KV / テーブルクエリ / トランザクションの編成 / 失敗の意味）は基底クラスが提供します。

| フック | 職責 |
|---|---|
| `_create_loop_resource()` | 現在のイベントループの接続プールを作成します |
| `_destroy_loop_resource(resource)` | プールを閉じます |
| `_acquire_resource_conn(resource)` | プールから接続を取得します |
| `_release_resource_conn(resource, conn)` | 接続を返却します |
| `_open_txn_conn()` | トランザクション専用の接続を開きます |
| `_close_txn_conn(conn)` | トランザクション接続を閉じます |
| `_exec_query_on(kind, sql, params, conn)` | クエリ実行のフランジで、kind に応じて読み取り / 書き込みを分岐します |

設定は `__init__` 内で `self._load_backend_config()` を通じて読み込まれ、`ConfigClass` インスタンスが得られます。

## 能力宣言

| 属性名 | デフォルト値 | 意味 |
|---|---|---|
| `_SUPPORTS_THREAD_BRIDGE` | `False` | 真の並行バックエンド：sync-in-async 呼び出しは有界スレッドプールのブリッジを経由 |
| `_SUPPORTS_CONN_ROUTING` | `False` | 同期トランザクション接続ルーティング |

## 故障のソフトデグレード

接続失敗はフレームワークのブロッキングやクラッシュを引き起こさない：プールの再試行が尽きた後、冷却期間に入り、この期間中はストレージ操作が即座に失敗する。冷却期間が終了すると、自動的に再接続を試み、`storage.unreachable` / `storage.recovered` イベントが発行される。接続パラメータの変更は再起動後にのみ有効になる。この一連の動作は基底クラスが提供し、ドライバーは接続エラーをそのまま投げることだけを担当する。

## 非 SQL バックエンド

Redis などの KV バックエンドは `BaseStorage` を継承して非同期 KV インターフェースを実装した後、`KVQueryBuilder` を使って連鎖的な表のクエリ能力（メモリフィルタリング、中小規模のデータ量に適しています）を得ることができます。

## 次に進む

- ドライバーを手順に従って実行したい → [ドライバー開発の入門](getting-started.md)
- ドライバーを公開し、実機検証を通過させたい → [ドライバーのベストプラクティス](best-practices.md)
- チェーンクエリの構文と非同期APIの対照を知りたい → [SQLクエリビルダー](../../advanced/sql-builder.md)
- 接続失敗の意味とイベントの詳細を調べたい → [ライフサイクル](../../advanced/lifecycle.md)