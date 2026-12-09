# ストレージバックエンド

> [!TIP]
> **この記事を読む必要があるのはいつか**：sqlite / mysql / postgres またはカスタムストレージバックエンドに切り替える場合。必要なければスキップしても、他の機能の使用に影響はありません。

ErisPulse には、3 種類の非同期ネイティブストレージバックエンドが内蔵されており、設定で簡単に切り替えが可能です。**API は完全に一致しており、コードの変更はゼロです**：

| バックエンド | ドライバ | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | オープン即座に使用可能 | 零設定、単一ファイル、WAL 並行処理 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | 既存の MySQL インフラストラクチャに適し、複数インスタンスで共有可能 |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | トランザクション能力が強く、JSONB エコシステム、高並行処理対応 |

{!--< tips >!--}
1. 非同期はネイティブ主インターフェース（`aget/aset/atransaction/aExecute`）で、同期 API は互換性層です。
2. フレームワーク自身の設定の永続化、セッション受信箱、対話チェックポイントなどはすべて同一のストレージバックエンドを経由します。バックエンドを切り替えると、全体の移行になります。
3. `[mysql]` extra には `cryptography` が含まれています。MySQL 8 のデフォルトの `caching_sha2_password` 認証には必須で、不足すると接続プールの初期化時に失敗します。
{!--< /tips >!--}

## バックエンドの選択

`config/config.toml` で設定します：

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres" / インストール済みの外部ストレージバックエンド
use_global_db = false     # SQLite専用：パッケージ内に含まれるグローバルデータベース data/config.db を使用
```

Docker / 12-factor アプリケーションのため、環境変数による上書きもサポートされています：

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

環境変数の命名規則は、設定パスを大文字にし、ドットをアンダースコアに変換します。
（`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`）。

## 接続パラメータ

各バックエンドの設定項目は、バックエンドの `ConfigClass` で宣言されており、設定に記述されていない項目は宣言されたデフォルト値が使用されます。完全なコメント付きの各バックエンドセクションは、プロジェクト内の `config/config.full.example` を参照してください。

### SQLite（`ErisPulse.storage.sqlite`）

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # ログモード：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # 同期レベル：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # 書き込みロックの待機上限（ミリ秒、PRAGMA busy_timeout）
```

| 設定項目 | デフォルト値 | 説明 |
|--------|--------|------|
| `journal_mode` | `WAL` | ログモード（大文字小文字を区別しません）。`WAL` は並列読み書きをサポートします。`DELETE` / `TRUNCATE` / `PERSIST` はロールバックログで、読み書きは排他的です。`MEMORY` / `OFF` はプロセスクラッシュ時にデータベースが破損する可能性があります |
| `synchronous_mode` | `NORMAL` | 同期レベル（大文字小文字を区別しません）。`NORMAL` は速度と安全性のバランスを取っています。`FULL` / `EXTRA` は各コミット時にディスクに書き込まれ、より安全ですが遅くなります。`OFF` は最速ですが、停電時にデータベースが破損する可能性があります |
| `busy_timeout` | `5000` | 書き込みロックの待機上限（ミリ秒）、値を大きくすると書き込みロックの待機を長くします |

上記3項目は接続時に適用される PRAGMA です。変更は以降に新しく作成される接続にのみ影響し、既に開かれた接続は旧値を保持します。設定のホットアップデート時はリスタートのログが表示されます。

### MySQL（`ErisPulse.storage.mysql`）

```toml
[ErisPulse.storage.mysql]
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10
```

### PostgreSQL（`ErisPulse.storage.postgres`）

```toml
[ErisPulse.storage.postgres]
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

> [!NOTE]
> 接続パラメータを変更した後は、フレームワークの再起動が必要です（設定のホットアップデート時はリスタートのログが表示されます）。接続プールはイベントループに従って惰性で作成され、作成時に一時的な失敗（ネットワークの不安定 / データベースの再起動窓）が発生した場合、指数関数的な退避再試行が自動的に行われます。

## 接続失敗時の動作

フレームワークの起動と実行は**データベースの到達性に依存しません**。MySQL / PostgreSQL の接続失敗は、フレームワークのクラッシュや起動不能にはなりません：

1. 建立プールの瞬間的な失敗は指数関数的に再試行します（デフォルト 3 回）。
2. 再試行が尽きたら、WARNING ログを記録します（原因とクールダウン時間付き）、フレームワークは通常通り起動 / 継続実行し、ストレージ操作は一時的に利用できません。
3. クールダウン期間（デフォルト 30 秒）内に、その後のストレージ操作は**迅速に失敗**します（ブロックされず、他の機能を遅らせません）。
4. クールダウン終了後に自動的に再接続を試みます。データベースが復旧するとストレージも復旧し、再起動は不要です。

ログ例：`mysql 接続プールの作成が最終的に失敗しました（再試行 3 回）30 秒後に自動的に再接続します。この間、ストレージ操作は迅速に失敗しますが、フレームワークの他の機能には影響しません。`

## プロセスの終了

`sdk.uninit()` を呼び出さずに終了したプロセス（独立したスクリプト、中断後の終了）は、インタプリタ終了段階でストレージを自動的に閉じます。依存するストレージの終了フラッシュ（受信箱バッファ）を完了した後、すべてのデータベース接続を停止し、バックグラウンドブリッジループを停止します。SQLite の接続スレッドはプロセス終了時に自動的に終了しません。フレームワークはインタプリタがスレッドを回収する前にこの 3 つのステップを完了します。`atexit` コールバックはスレッド回収より遅く、ストレージにアクセスしないでください。

## 失敗の意味（2.12 以降）

| ステージ | 動作 |
|------|------|
| 操作の実行失敗（書き込みロックのタイムアウト / SQL エラー / 制約違反） | **`StorageOperationError` をスロー**（書き込み経路：aset / adelete / aclear / set_multi および同期ブリッジの同経路）——静かに `False` を返すのではなく、重要な書き込み失敗は可視化されるべきです |
| 接続レベルでの不可達（クールダウン期間中の迅速失敗） | `False` / `None` を返す（接続レベルでの不可達時は迅速失敗、`storage.unreachable` / `storage.recovered` イベント付き） |
| トランザクション開始のタイムアウト（>30s） | `StorageOperationError` をスロー（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`） |

重要な書き込みは try/except で囲み、補償処理を行うべきです。トランザクションブロック内には純粋な DB 操作のみを入れてください。

## 非同期ネイティブ API

```python
# KV 操作
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()

# 表操作
await sdk.storage.aCreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})
rows = await sdk.storage.Table("users").Select("name").ToDict().aExecute()

# 非同期トランザクション
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.Table("users").Insert({"name": "Alice"}).aExecute()
```

## 同期メソッド（慎重に使用）

`a` 前置の非同期メソッドには、同期形式の対応するものがあります（`aget`→`get`、`aset`→`set`、`atransaction`→`transaction`、`aExecute`→`Execute`）。内部ではバックグラウンドイベントループをブリッジして実行します。**これらは呼び出し元のスレッドをブロックします**：

- **非同期ハンドラ内で呼び出すと、ストレージ操作が完了するまでイベントループ全体がブロックされます**。頻繁に呼び出すとハンドラがタイムアウトし、イベント処理が停止し、web が遅滞し、`database is locked`（書き込み待ちのタイムアウト）が連鎖的に発生する可能性があります。フレームワークは各呼び出しポイントに制限頻度の警告を出力します（`ファイル:行番号 (関数名)` 付き）、警告を受け取ったら、対応する呼び出しを `a` 前置の非同期メソッドに移行するべきです。
- 開発期に `ErisPulse.framework.strict.sync_in_async = true` を有効にすると、同期呼び出しは許可されず、`StrictModeError` をスローします（呼び出しポイントと移行ガイド付き）、実行時に遅延を推測するのではなく、直ちに暴露されます。
- 実行時の対処：非同期コンテキスト内のブリッジ待ちのデフォルト上限は 10 秒です（`ErisPulse.framework.sync_in_async_bridge_wait`）。超えた場合、呼び出し元は fail-soft の意味で `None` を返します。待ち行列中の書き込み操作は**破棄されません**（バックグラウンドで完了し、事後に失敗は WARNING 警告で通知されます）、同期トランザクションのコミット / 接続返却も完了します。トランザクション開始のタイムアウトは `StorageOperationError` をスローします——しかし、これはバックアップ措置であり、許可ではありません。

**何をしているかを確認し、不要な場合は同期形式を使用しないでください**。イベントループのない純粋な同期スレッド（無イベントループ）で呼び出すのは制限されません。これは合法なシナリオです（同期エントリスクリプト、ブリッジ待ちトランザクションのコミット）。

`asyncio.to_thread` / スレッドプールで同期ドライバを実行する場合も同様であり、特定のシナリオでは効果的です：**バックエンドが真の並行接続をサポートしている場合**（PostgreSQL / MySQL——各スレッドが独立した接続、サーバ側 MVCC 並行）、同期ドライバをイベントループから外すのは合理的な手段です。しかし SQLite の場合は**しないでください**——スレッド接続はフレームワークの aiosqlite 接続と同一の書き込みロックを競合し、競合面が広がり、書き込み失敗やデータの損失を引き起こす可能性があります。

**MySQL / PostgreSQL バックエンドでは、手動で to_thread を行う必要はありません**：フレームワークは真の並行バックエンド（`_SUPPORTS_THREAD_BRIDGE` 機能）に対して、非同期コンテキスト内の同期呼び出しを有界スレッドプールにルーティングします（各ワーカーが独立したイベントループを持ち、互いに待ちません）、主ループのブロック時間は操作自体の所要時間です。待機上限と fail-soft の意味は上記と同じです。SQLite バックエンドは単一のブリッジループでシリアライズされます（書き込みロックモデルの要請）。カスタムバックエンドは、書き込みロックモデルに応じてその機能を宣言します（単一の書き込みエンジンはデフォルトで False です）。

完全なメソッド対照は [SQL クエリビルダー](sql-builder.md) を参照してください。

## ダイアレクトの動作差異

ダイアレクトの差異はすべてフレームワーク内部に集約されており、呼び出しコードは認識する必要がありません：

| 差異点 | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| パラメータプレースホルダ | `?` | `%s`（自動翻訳） | `$1..$n`（自動翻訳） |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV 値列の型 | `TEXT` | `LONGTEXT` | `TEXT` |
| 自動増分主キー | 原生サポート | `AUTO_INCREMENT`（自動翻訳） | `SERIAL`（自動翻訳） |

テーブル定義の列タイプはすべて SQLite 風に統一して定義します（例：`"INTEGER PRIMARY KEY AUTOINCREMENT"`、`"TEXT NOT NULL"`、`"DOUBLE DEFAULT 0.0"`）、ダイアレクトによって自動的に対応するバックエンドの等価な書き込み形式に翻訳されます。

## SQLite "database is locked" のトラブルシューティング

フレームワークの SQLite バックエンドでは、デフォルトで以下が有効です：

- **WAL ログモード**（読み取りと書き込みが排他にならない）
- **busy_timeout**（書き込みロック競合時に自動で待機、デフォルトは 5000ms、設定項目は以下を参照）
- autocommit 接続
- 複数のイベントループが共有接続を保持
- **トランザクション `BEGIN IMMEDIATE`**（2.12 以降で、トランザクション開始時に書き込みロックを取得し、deferred トランザクションの「先読み後書き込み」時の `SQLITE_BUSY_SNAPSHOT` を排除。この busy はリトライされず、`busy_timeout` で緩和できないため、読み書きの混在が頻繁な環境では間欠的な locked のフレームワーク内根本原因となる）

2.12 以降のフレームワークのみを使用している場合（ストレージ / ORM / 混合両経路の交差書き込み）は、locked は発生しないはず。それでも発生する場合は、以下の順序でトラブルシューティングを行ってください。

| シナリオ | 判定基準 | 対処方法 |
|------|------|------|
| トランザクション内の遅延処理 | `atransaction` ブロック内で遅い処理（外部 HTTP、大規模計算）があり、ロック保持時間が busy_timeout を超える —— フレームワークは、ロック保持時間が 1 秒を超える（`STORAGE_TXN_SLOW_WARN_SECS`）トランザクションに対して警告を出力し、開始位置も記録するため、これにより直接特定できる | トランザクションブロック内ではデータベース操作のみを行い、遅い処理はブロック外へ移動 |
| 同期 API によるイベントループのブロッキング | イベントハンドラの大量タイムアウト + 「ストレージ同期 API が非同期コンテキストで呼び出された」という警告 | 警告で指摘された呼び出し箇所を、a 前置の非同期メソッド（`set` → `aset` など）に変更 |
| 第二の ORM を混用 | 同一プロセス内で sqlmodel / SQLAlchemy / 裸の sqlite3 が独自に接続して同じデータベースファイルに書き込む | **同一データベースファイルには 1 つの ORM だけを使用する**（内部は非同期ネイティブであるため）、混用は避ける |
| 複数プロセスによる同一ファイルの使用 | 複数のインスタンス / Dashboard / データベースツールが同一の sqlite ファイルを開く | 各インスタンスは独立した `config/` ディレクトリを使用；管理ツールは読み取り専用モードで開く；高頻度の書き込みが必要な場合は mysql / postgres に切り替える（設定変更だけでコードは変更不要） |
| 旧バージョンのフレームワーク | `<2.12` の deferred トランザクションのアップグレード問題 | フレームワークをアップグレード |

ロック排他マトリックス（WAL モード）：**読み取りと読み取り、読み取りと書き込みは排他にならない**。排他は**書き込みと書き込み**の間でのみ発生する —— トランザクション専用接続（`BEGIN IMMEDIATE` はコミットまでロックを保持）と各イベントループの共有接続が書き込み操作で同一の書き込みロックを競合し、長時間のトランザクションが書き込み待機のタイムアウトの主な疑いとなる。

> `busy_timeout` は `ErisPulse.storage.sqlite.busy_timeout` で設定（ミリ秒、デフォルトは 5000）；値を大きくすることで書き込みロックの待機時間を延長できるが、変更は再起動で有効となる（PRAGMA は接続確立時に適用される）。ログモードと同期レベルは、同節の `journal_mode` / `synchronous_mode` で設定され、[接続パラメータ](#接続パラメータ)を参照。

## バックエンドの登録（プラグイン可能）

バックエンドは、登録表を通じて発見されます。内蔵の3種類に限定されません：

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # ['mysql', 'postgres', 'sqlite', ...外部から登録されたバックエンド]
```

| 項目 / Item | 説明 / Description |
|---|---|
| 登録 / Register | 外部パッケージは、モジュールのインポート時に `register_storage_backend(name, cls)` を呼び出し、`ErisPulse.storage.backend` に登録名を指定することで有効化します。|
| 発見 / Discovery | 外部パッケージは、`pyproject.toml` で entry-points グループ `erispulse.storage.backends` を宣言し、フレームワークがストレージインスタンスを作成する前にスキャンしてロードします。|
| ドライバ宣言 / Driver | 方言は `driver_module` でドライバのインポート名を宣言します（空 = 依存なしの内蔵ドライバ）。**ドライバの依存関係は、バックエンドパッケージ自身の `pyproject.toml` で宣言され、パッケージのインストール時に自動的にインストールされます**——フレームワークは実行時に依存関係をインストールせず、不足している場合はエラーを発生させ、インストールの手順を提示します。|
| 機能宣言 / Capability | バックエンドはクラス属性で機能を宣言し、フレームワークはこれに基づいてルーティングを行います：`_SUPPORTS_THREAD_BRIDGE`（並列処理可能なバックエンド、sync-in-async は有界スレッドプールを使用）、`_SUPPORTS_CONN_ROUTING`（同期トランザクション接続ルーティング）|
| 設定宣言 / ConfigClass | バックエンドはクラス属性 `ConfigClass`（`BaseConfig` のサブクラス）で設定項目を宣言し、設定セクションは `ErisPulse.storage.<登録名>` です：フレームワークはこれに基づいてデフォルト値を補完し、`config.full.example` にバックエンドセクションを生成します。パネルと CLI は `get_backend_schema(name)` / `get_backend_config_class(name)` を経由して宣言を取得し、フォームをレンダリングします；宣言されていないバックエンドには設定項目がありません。|
| 翻訳宣言 / I18nClass | バックエンドはクラス属性 `I18nClass`（`BaseI18n` のサブクラス）で翻訳キーを宣言し、登録時に自動的に登録されます。`key` を明示的に指定しないキーは、`core.storage.cfg.<登録名>.<属性名>` パスを取得し、i18nドメインは `storage.<登録名>` です。`ConfigClass` のフィールド説明で参照されるキーはここで宣言されます（モジュールの I18nClass の宣言方法と同じです）。|
| 登録されていないバックエンド | エラーを発生させ、現在利用可能なバックエンドの一覧を表示します。|

内蔵バックエンドもこの登録表を経由します（`sqlite` / `mysql` / `postgres` はインポート時に自動的に登録されます）。外部バックエンドと内蔵バックエンドは同等の地位を持ちます。登録名は方言名（`dialect.name`）と一致する必要があります：バックエンドは方言名に基づいて自分の設定セクションを読み取ります。

## 自定义 SQL バックエンド

純粋な SQL バックエンドは、共有基底クラスを継承し、接続管理と方言実行フランジを提供するだけです。

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey
from ErisPulse.Core.Bases.sql_base import SQLDialect, SQLStorageBase

@dataclass
class MyStorageConfig(BaseConfig):
    """ErisPulse.storage.mydb 配置節：フィールドが設定項目、設定に含まれていない項目はフィールドのデフォルト値を使用"""
    host: str = field(
        default="127.0.0.1",
        metadata={"description": {"i18n": "core.storage.cfg.mydb.host", "default": "ホストアドレス"}},
    )
    port: int = 5432

class MyDialect(SQLDialect):
    name = "mydb"
    # オーバーライド：プレースホルダ翻訳 / インジケータ引用 / UPSERT / タイプマッピング ...

class MyStorage(SQLStorageBase):
    dialect = MyDialect()
    ConfigClass = MyStorageConfig    # 登録名は方言名と一致する必要あり、設定節は方言名で読み取り

    class I18nClass(BaseI18n):       # 宣言即登録：属性名 → core.storage.cfg.mydb.<属性名>
        host = I18nKey(default="ホストアドレス", zh_CN="ホストアドレス", zh_TW="ホストアドレス", en="Host", ja="ホスト", ru="Хост")

    # __init__ 内で設定を読み込む: cfg = self._load_backend_config()  →  MyStorageConfig インスタンス

    async def _create_loop_resource(self): ...   # 接続プール
    async def _destroy_loop_resource(self, r): ...
    async def _acquire_resource_conn(self, r): ...
    async def _release_resource_conn(self, r, c): ...
    async def _open_txn_conn(self): ...
    async def _close_txn_conn(self, c): ...
    async def _exec_query_on(self, kind, sql, params, conn): ...  # 実行フランジ
```

SQL バックエンド以外（例：Redis）は、`BaseStorage` を継承して KV 異步インターフェースを実装した後、
`KVQueryBuilder` を直接使用して連鎖式の表クエリ機能（メモリフィルタリング、中小データ量に適している）を得ることができます。

## 関連ドキュメント

- [SQL クエリビルダー](sql-builder.md) - チェーン式クエリ構文と非同期 API の対照
- [コアモジュール API](../api-reference/core-modules.md) - Storage モジュールの完全な API
- [ストレージ基底クラス API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - SQLStorageBase / SQLDialect 抽象インターフェース