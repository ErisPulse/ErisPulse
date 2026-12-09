# ストレージバックエンド

> [!TIP]
> **この記事を読むタイミング**: sqlite / mysql / postgres またはカスタムストレージバックエンドに切り替える場合。不要な場合は飛ばしても構いません。他の機能の使用に影響はありません。

ErisPulse には、3 種類の非同期ネイティブストレージバックエンドが内蔵されており、設定を変更するだけで簡単に切り替えが可能で、**API は完全に同一で、コードの変更は一切不要です**。

| バックエンド | ドライバー | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱即使用 | 零設定、単一ファイル、WAL 並行処理 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | 既存の MySQL インフラストラクチャに適し、複数インスタンスで共有可能 |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | トランザクション能力が高く、JSONB エコシステム、高並行処理対応 |

{!--< tips >!--}
1. 非同期はネイティブのメインインターフェース（`aget/aset/atransaction/aExecute`）であり、同期 API は互換性層です。
2. フレームワークの設定の永続化、セッション受信箱、対話チェックポイントなどはすべて同じストレージバックエンドを経由します。バックエンドを切り替えると、全体の移行になります。
3. `[mysql]` extra には `cryptography` が含まれています。MySQL 8 のデフォルトの `caching_sha2_password` 認証には必要で、不足していると接続プールの初期化時に失敗します。
{!--< /tips >!--}

## バックエンドの選択

`config/config.toml` で設定します：

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres" / 既にインストール済みの外部ストレージバックエンド
use_global_db = false     # 仅 SQLite: パッケージ内のグローバルデータベース data/config.db を使用
```

また、環境変数による上書きも可能です（Docker / 12-factor）：

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

環境変数の命名規則は、設定のパスを大文字にし、ドットをアンダースコアに変換します。
（`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`）。

## 接続パラメータ

各バックエンドの設定項目は、バックエンドの `ConfigClass` で宣言されます。設定に記載のない項目は宣言されたデフォルト値が使用されます。完全なコメント付きの各バックエンドセクションは、プロジェクト内の `config/config.full.example` を参照してください。

### SQLite（`ErisPulse.storage.sqlite`）

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # ログモード：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # 同期レベル：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # 書き込みロックの待機上限（ミリ秒、PRAGMA busy_timeout）
```

| 設定項目 | デフォルト値 | 説明 |
|--------|--------|------|
| `journal_mode` | `WAL` | ログモード（大文字小文字は区別しない）。`WAL` は並行読み書きをサポートする。`DELETE` / `TRUNCATE` / `PERSIST` はロールバックログで、読み書きは互いに排他。`MEMORY` / `OFF` はプロセスのクラッシュ時にデータベースが破損する可能性がある |
| `synchronous_mode` | `NORMAL` | 同期レベル（大文字小文字は区別しない）。`NORMAL` は速度と安全性のバランスが取れている。`FULL` / `EXTRA` は各コミット時にディスクに書き込むため、より安全だが遅い。`OFF` は最速だが、停電時にデータベースが破損する可能性がある |
| `busy_timeout` | `5000` | 書き込みロックの待機上限（ミリ秒）。値を大きくすると、書き込みロックの待機に耐える時間が長くなる |

これらの設定は接続時に PRAGMA として適用されます。変更はその後に新しく作成される接続に有効で、既に開かれた接続は旧値を保持します。設定のホットアップデート時には、再起動のログが出力されます。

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
> 接続パラメータを変更した後は、フレームワークを再起動する必要があります（設定のホットアップデート時に再起動のログが出力されます）。接続プールはイベントループごとに惰性で作成され、作成時に一時的な失敗（ネットワークの不安定 / データベースの再起動窓）は指数退避で自動的に再試行されます。

## 接続失敗時の動作

フレームワークの起動と実行は**データベースの到達性に依存しない**ため、MySQL / PostgreSQL の接続失敗はフレームワークのクラッシュや起動不能にはなりません：

1. 接続プールの作成に瞬間的な失敗が発生した場合は、指数退避で再試行（デフォルト 3 回）
2. 再試行が失敗した場合 → WARNING ログを記録（原因とクールダウン時間付き）、フレームワークは通常通り起動 / 継続実行、ストレージ操作は一時的に利用不可
3. クールダウン期間（デフォルト 30 秒）内にその後のストレージ操作は**迅速に失敗**（ブロッキングせず、他の機能を遅らせない）
4. クールダウン終了後は自動的に再接続を試みる — データベースが回復するとストレージも回復し、再起動は不要

ログ例: `mysql 接続プールの作成が最終的に失敗しました（再試行を 3 回行いました）、30 秒後に自動再接続します。その間、ストレージ操作は迅速に失敗し、フレームワークの他の機能には影響しません。`

## プロセスの終了

`sdk.uninit()` を呼び出さずに終了したプロセス（独立したスクリプト、中断後の終了）は、インタプリタの終了段階でストレージを自動的に閉じます：依存するストレージの終了時のフラッシュ（受信箱バッファ）を完了した後、すべてのデータベース接続を停止し、バックグラウンドブリッジループを停止します。SQLite の接続スレッドはプロセスの終了とともに自動的に終了せず、フレームワークはインタプリタがスレッドを回収する前にこの 3 つのステップを完了します。`atexit` コールバックはスレッド回収よりも後に実行されるため、その中でストレージにアクセスしないでください。

## 失敗の意味（2.12 以降）

| シナリオ | 行動 |
|------|------|
| 操作の実行失敗（書き込みロックのタイムアウト / SQL エラー / 制約違反） | **`StorageOperationError` をスロー**（書き込みパス：aset / adelete / aclear / set_multi および同期ブリッジの同パス）— もはや静かに `False` ではなく、重要な書き込み失敗は可視化される必要があります |
| 接続レベルの不可達（クールダウン中の迅速な失敗） | `False` / `None` を返す（接続レベルの不可達時は迅速に失敗し、`storage.unreachable` / `storage.recovered` イベントが発生） |
| トランザクションの開始タイムアウト（>30s） | `StorageOperationError` をスロー（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`） |

重要な書き込みは `try/except` でラップして補償処理を行う必要があります。トランザクションブロック内では純粋な DB 操作のみを行うこと。

## 非同期ネイティブ API

```python
# KV 操作
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()

# テーブル操作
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

`a` が付いている非同期メソッドには、同期形式（`aget`→`get`、`aset`→`set`、`atransaction`→`transaction`、`aExecute`→`Execute`）が存在し、内部ではバックグラウンドイベントループを通じて実行されます。**これらは呼び出し元のスレッドをブロッキングします**：

- **非同期ハンドラ内で呼び出すと、ストレージ操作が完了するまでイベントループ全体がブロッキングされます**：頻繁に呼び出すとハンドラのタイムアウト、イベント処理の停止、web の遅延を引き起こし、`database is locked`（書き込み待機のタイムアウト）を連鎖的に引き起こす可能性があります。フレームワークは各呼び出しポイントに制限頻度の警告（`ファイル:行番号 (関数名)`）を出力し、警告が発生した場合は対応する呼び出しを `a` が付いた非同期メソッドに移行する必要があります。
- 開発期には `ErisPulse.framework.strict.sync_in_async = true` を有効にできます：同期呼び出しは許可されず、`StrictModeError` をスローします（呼び出しポイントと移行ガイド付き）、即時暴露されます。
- 実行時の対策：非同期コンテキスト内のブリッジ待機のデフォルト上限は 10 秒です（`ErisPulse.framework.sync_in_async_bridge_wait`）、上限を超えると呼び出し元は fail-soft で `None` を返します。待機中の書き込み操作は**破棄されません**（バックグラウンドで完了し、後に WARNING 警告として失敗します）、同期トランザクションのコミット/接続返却も完了します。トランザクションの開始タイムアウトは `StorageOperationError` をスローします——しかし、これはバックアップの手段であり、許可ではありません。

**何をしているかを確認してください、そうでなければ同期形式は使用しないでください。** 純粋な同期スレッド（イベントループなし）での呼び出しは制限されません、これは合法なシナリオです（同期エントリスクリプト、ブリッジ待機トランザクションのコミットなど）。

`asyncio.to_thread` / スレッドプールで同期ドライバーを実行する場合も同様で、特定のシナリオでは効果的です：**バックエンドが真の並行接続をサポートしている場合**（PostgreSQL / MySQL — 毎スレッド独立の接続、サーバー側 MVCC 並行）、同期ドライバーをイベントループから外すのは合理的です。しかし、SQLite の場合は**しないでください** — スレッド接続はフレームワークの aiosqlite 接続と互いに同じ書き込みロックを争い、競合面が広がり、書き込み失敗やデータ損失を引き起こす可能性があります。

**MySQL / PostgreSQL バックエンドでは、手動で to_thread を実行する必要はありません**：フレームワークは真の並行バックエンド（`_SUPPORTS_THREAD_BRIDGE` 機能）に対して、非同期コンテキスト内の同期呼び出しを有界スレッドプールにルーティングします（各ワーカーは独立したイベントループを持ち、互いに待機しません）、メインループのブロッキング時間は操作自体の所要時間です；待機上限と fail-soft の意味は上記と同じです。SQLite バックエンドは単一のブリッジループでシリアライズされます（書き込みロックモデルの要請）。カスタムバックエンドは書き込みロックモデルに応じてこの機能を宣言します（単一の書き込みエンジンはデフォルトで False です）。

完全なメソッド対照は [SQL クエリビルダー](sql-builder.md) を参照してください。

## ダイアレクトの動作差異

ダイアレクトの差異はすべてフレームワーク内部で収束しており、呼び出しコードは感知する必要がありません：

| 差異点 | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| 占位符 | `?` | `%s`（自動翻訳） | `$1..$n`（自動翻訳） |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV 値列の型 | `TEXT` | `LONGTEXT` | `TEXT` |
| 自増主キー | 原生サポート | `AUTO_INCREMENT`（自動翻訳） | `SERIAL`（自動翻訳） |

テーブル定義の列タイプはすべて SQLite 風に定義します（例: `"INTEGER PRIMARY KEY AUTOINCREMENT"`、`"TEXT NOT NULL"`、`"DOUBLE DEFAULT 0.0"`）、ダイアレクトごとに自動翻訳して対応するバックエンドの同等の書き込み形式に変換します。

## SQLite "database is locked" のトラブルシューティング

フレームワークの SQLite バックエンドはデフォルトで以下を有効にしています：**WAL ログモード**（読み書きは互いに排他しない）+ **busy_timeout**（書き込みロック競合の自動待機、デフォルト 5000ms、設定項目参照）+ 自動コミット接続 + 複数イベントループが共有接続を保持 + **トランザクション `BEGIN IMMEDIATE`**（2.12 以降 — トランザクション開始時に書き込みロックを取得し、deferred トランザクションの「先読み後書き」の昇格時の `SQLITE_BUSY_SNAPSHOT` を排除し、この busy は再試行せず、`busy_timeout` で緩和できない、高頻度の読み書き混合下での間欠的な locked のフレームワーク内根本原因）。

2.12+ の純粋なフレームワーク使用（ストレージ / ORM / 混合双パスの交差書き込み）では locked は発生しないはず；それでも発生した場合は以下の順序でトラブルシューティングを行います：

| シナリオ | 判定 | 対処 |
|------|------|------|
| トランザクション内の遅い操作 | `atransaction` ブロック内に遅い処理（外部 HTTP、大規模計算）があり、ロックを保持して busy_timeout を超える — フレームワークはロック保持が 1 秒を超えるトランザクション（`STORAGE_TXN_SLOW_WARN_SECS`）に警告を出力し、開始位置を付けて直接特定できる | トランザクションブロック内ではデータベース操作のみを行い、遅い処理はブロック外に移動する |
| 同期 API がイベントループをブロッキング | イベントハンドラの大量タイムアウト + `atransaction` ブロック内の「ストレージ同期 API が非同期コンテキストで呼び出された」警告 | 警告で指摘された呼び出しポイントを `a` が付いた非同期メソッド（`set` → `aset` など）に移行する |
| 第二の ORM を混用 | 同一プロセス内で sqlmodel / SQLAlchemy / 裸の sqlite3 が独自の接続で同じデータベースファイルを書き込む | **同一データベースファイルには 1 つの ORM を使用する**（内部は非同期ネイティブ）、混用しない |
| 複数プロセスが同一ファイルを共有 | 複数のインスタンス / Dashboard / データベースツールが同一の sqlite ファイルを開く | 各インスタンスは独立した `config/` ディレクトリを使用する；管理ツールは読み取り専用モードで開く；頻繁な書き込みの場合は mysql / postgres に切り替える（設定を変更するだけでコードは変更不要） |
| 旧バージョンのフレームワーク | `<2.12` の deferred トランザクションの昇格問題 | フレームワークをアップグレードする |

ロックの相互排他行列（WAL モード）：**読み込みと読み込み、読み込みと書き込みは互いに排他しない**；排他は**書き込みと書き込み**の間だけに発生する — トランザクション専用接続（`BEGIN IMMEDIATE` でコミットまでロックを保持）と各イベントループの共有接続の書き込み操作は同じ書き込みロックを競合し、長時間のトランザクションが書き込み待機のタイムアウトの主な疑いです。

> `busy_timeout` は `ErisPulse.storage.sqlite.busy_timeout` で設定（ミリ秒、デフォルト 5000）；値を大きくすると書き込みロックの待機に耐える時間が長くなる。変更は再起動で有効になる（PRAGMA は接続確立時に適用される）。日誌モードと同期レベルはそれぞれ同節の `journal_mode` / `synchronous_mode` で設定し、[接続パラメータ](#接続パラメータ)を参照してください。

## バックエンド登録（プラグイン可能）

バックエンドは登録表で発見され、内蔵の 3 種類に限られません：

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # ['mysql', 'postgres', 'sqlite', ...外部登録のバックエンド]
```

| Item / 項 | Description / 説明 |
|---|---|
| 登録 / Register | 外部パッケージはモジュールのインポート時に `register_storage_backend(name, cls)` を呼び出す；`ErisPulse.storage.backend` に登録名を設定することで有効化 |
| 発見 / Discovery | 外部パッケージは `pyproject.toml` で entry-points グループ `erispulse.driver.storage`（ドライバー層の命名規則：第二フィールド driver、第三フィールドカテゴリ；旧グループ `erispulse.storage.backends` は互換性のためスキャン）を宣言し、ストレージインスタンスの作成前にスキャンしてロードする |
| ドライバー宣言 / Driver | ダイアレクトは `driver_module` でドライバーのインポート名を宣言（空 = 零依存の内蔵ドライバー）。**ドライバーの依存はバックエンドパッケージ自身の `pyproject.toml` で宣言され、パッケージのインストール時にインストールされる** — フレームワークは実行時に依存をインストールせず、不足している場合はエラーをスローし、インストールガイドを付ける |
| 機能宣言 / Capability | バックエンドはクラス属性で機能を宣言し、フレームワークはこれに基づいてルーティングする：`_SUPPORTS_THREAD_BRIDGE`（真の並行バックエンド、sync-in-async は有界スレッドプールを経由）、`_SUPPORTS_CONN_ROUTING`（同期トランザクションの接続ルーティング） |
| 設定宣言 / ConfigClass | バックエンドはクラス属性 `ConfigClass`（`BaseConfig` のサブクラス）で設定項目を宣言し、設定セクションは `ErisPulse.storage.<登録名>`：フレームワークはこれに基づいてデフォルト値を補完し、`config.full.example` にバックエンドセクションを生成し、パネルと CLI は `get_backend_schema(name)` / `get_backend_config_class(name)` を経由して宣言されたフォームをレンダリングする；宣言されていないバックエンドには設定項目がない |
| 翻訳宣言 / I18nClass | バックエンドはクラス属性 `I18nClass`（`BaseI18n` のサブクラス）で翻訳キーを宣言し、登録時に自動的に登録される — 明示的に `key` を指定していないキーは `core.storage.cfg.<登録名>.<属性名>` パスを取得し、i18n ドメインは `storage.<登録名>`；`ConfigClass` のフィールド説明で参照されるキーはここで宣言する（モジュールの I18nClass の宣言方法と同じ） |
| 登録されていないバックエンド | エラーをスローし、現在利用可能なバックエンドをリストアップする |

内蔵バックエンドもこの登録表を経由します（`sqlite` / `mysql` / `postgres` はインポート時に自動登録）、外部バックエンドと内蔵バックエンドは同等の地位です。登録名はダイアレクト名（`dialect.name`）と一致する必要があります：バックエンドはダイアレクト名で自分の設定セクションを読み取ります。

## 自作 SQL バックエンド

純粋な SQL バックエンドは共有ベースクラスを継承し、接続管理とダイアレクトの実行フランジを提供するだけで実現できます：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey
from ErisPulse.Core.Bases.sql_base import SQLDialect, SQLStorageBase

@dataclass
class MyStorageConfig(BaseConfig):
    """ErisPulse.storage.mydb 設定セクション：フィールドが設定項目、設定に記載のない項目はフィールドのデフォルト値が使用される"""
    host: str = field(
        default="127.0.0.1",
        metadata={"description": {"i18n": "core.storage.cfg.mydb.host", "default": "ホストアドレス"}},
    )
    port: int = 5432

class MyDialect(SQLDialect):
    name = "mydb"
    # 占位符翻訳 / イデンティファイア引用 / UPSERT / タイプマッピングをオーバーライド ...

class MyStorage(SQLStorageBase):
    dialect = MyDialect()
    ConfigClass = MyStorageConfig    # 登録名はダイアレクト名と一致する必要がある、設定セクションはダイアレクト名で読み取られる

    class I18nClass(BaseI18n):       # 宣言即登録：属性名 → core.storage.cfg.mydb.<属性名>
        host = I18nKey(default="ホストアドレス", zh_CN="ホストアドレス", zh_TW="ホストアドレス", en="Host", ja="ホスト", ru="ホスト")

    # __init__ 内で設定を読み取る：cfg = self._load_backend_config()  →  MyStorageConfig インスタンス

    async def _create_loop_resource(self): ...   # 接続プール
    async def _destroy_loop_resource(self, r): ...
    async def _acquire_resource_conn(self, r): ...
    async def _release_resource_conn(self, r, c): ...
    async def _open_txn_conn(self): ...
    async def _close_txn_conn(self, c): ...
    async def _exec_query_on(self, kind, sql, params, conn): ...  # 実行フランジ
```

非 SQL バックエンド（例：Redis）は `BaseStorage` を継承して KV 非同期インターフェースを実装した後、`KVQueryBuilder` を直接使用してチェーン式のテーブルクエリ機能（メモリフィルタリング、中小データ量に適している）を得ることができます。

## 関連ドキュメント

- [SQL クエリビルダー](sql-builder.md) - チェーン式クエリ構文と非同期 API の対照
- [コアモジュール API](../api-reference/core-modules.md) - Storage モジュールの完全な API
- [ストレージ基底クラス API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - SQLStorageBase / SQLDialect 抽象インターフェース