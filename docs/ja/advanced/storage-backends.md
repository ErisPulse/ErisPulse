# ストレージバックエンド

> [!TIP]
> **このドキュメントを読むタイミング**：sqlite / mysql / postgres またはカスタムストレージバックエンドに切り替える必要がある場合。必要ない場合はこのセクションを飛ばしても、他の機能への影響はありません。

ErisPulse には、aiosqlite 驅動の非同期対応 SQLite ストレージバックエンドが内蔵されています。MySQL / PostgreSQL は独立した公式バックエンドパッケージによって提供されます（2.13 以降）。インストール後、entry-points によって自動的に発見されます。各バックエンドは**API が完全に一致しており、コードの変更なしで切り替えが可能です**：

| バックエンド | 駆動 | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱即使用（内蔵） | 零設定、単一ファイル、WAL による並行処理 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（互換エントリーポイント `pip install ErisPulse[mysql]`） | 既存の MySQL インフラストラクチャがある場合に適し、複数インスタンスで共有可能 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（互換エントリーポイント `pip install ErisPulse[postgres]`） | トランザクション処理能力が高く、JSONB エコシステム、高並行性 |

{!--< tips >!--}
1. 非同期は主インターフェース（`aget/aset/atransaction/aExecute`）として実装されています。同期 API は互換性層です。
2. フレームワーク自体の設定の永続化、セッション受信箱、対話チェックポイントなどはすべて同一のストレージバックエンドを経由します。バックエンドを切り替えると、全体の移行が可能です。
3. MySQL バックエンドパッケージには `cryptography` が依存しています。MySQL 8 のデフォルトの `caching_sha2_password` 認証に必要であり、不足していると接続プールの初期化時に失敗します。
{!--< /tips >!--}

> [!IMPORTANT]
> `backend = "mysql"` / `"postgres"` の場合、対応する独立パッケージをインストールする必要があります。未インストールの場合、フレームワークは**明確なエラーを発生させ、インストールの手順を提示します。静かに sqlite に降格することはありません。** 設定の値は内蔵時と完全に一致しており、既に mysql / postgres を使用しているユーザーは、アップグレード後にパッケージを追加インストールするだけで、設定は変更する必要がありません。旧のインポートパス `ErisPulse.Core.storage.mysql` / `ErisPulse.Core.storage.postgres` は互換性のためのシールド（re-export 独立パッケージのシンボル、未インストール時はインストール手順を含む ImportError を送出）として保持されています。

## バックエンドの選択

`config/config.toml` で設定します：

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres" / インストール済みの外部ストレージバックエンド
use_global_db = false     # 仅 SQLite: パッケージ内に含まれるグローバルデータベース data/config.db を使用
```

Docker / 12-factor アプリケーションのため、環境変数による上書きもサポートしています：

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

環境変数の命名規則：設定パスを大文字にし、ドットをアンダースコアに変換します。
（`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`）。

## 接続パラメータ

各バックエンドの設定項目は、バックエンドの `ConfigClass` で宣言されており、設定ファイルに記述されていない項目は宣言されたデフォルト値が使用されます。完全なコメント付きの各バックエンドセクションは、プロジェクト内の `config/config.full.example` に記載されています（インストール済みのバックエンドのみセクションが生成されます）。MySQL / PostgreSQL セクションは、対応する独立パッケージをインストールした後にのみ表示されます。

### SQLite（`ErisPulse.storage.sqlite`）

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # ログモード：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # 同期レベル：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # 書き込みロックの待機上限（ミリ秒、PRAGMA busy_timeout）
```

| 設定項目 | デフォルト値 | 説明 |
|----------|--------------|------|
| `journal_mode` | `WAL` | ログモード（大文字小文字を区別しません）。`WAL` は並行読み書きをサポートします。`DELETE` / `TRUNCATE` / `PERSIST` はロールバックログで、読み書きは排他になります。`MEMORY` / `OFF` はプロセスクラッシュ時にデータベースが破損する可能性があります |
| `synchronous_mode` | `NORMAL` | 同期レベル（大文字小文字を区別しません）。`NORMAL` は速度と安全性を両立します。`FULL` / `EXTRA` は各コミット時にディスクに書き込まれ、より安全ですが遅くなります。`OFF` は最速ですが、電源が切れるとデータベースが破損する可能性があります |
| `busy_timeout` | `5000` | 書き込みロックの待機上限（ミリ秒）、値を大きくすると書き込みロックの待機を長くできます |

これら3つの項目は、接続確立時に PRAGMA として適用されます。変更は、以降に新しく作成される接続にのみ影響し、既に開かれた接続は旧い値を保持します。設定のホットアップデート時には、再起動を促すログが出力されます。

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
> 接続パラメータを変更した後は、フレームワークを再起動する必要があります（設定のホットアップデート時には、再起動を促すログが出力されます）。接続プールは、イベントループに従って遅延作成され、作成時に一時的に失敗した場合（ネットワークの不安定性 / データベースの再起動期間）は、指数関数的なバックオフで自動的に再試行されます。

## 接続失敗時の動作

フレームワークの起動と実行は**データベースの利用可能性に依存しない**——MySQL / PostgreSQL への接続失敗は、フレームワークのクラッシュや起動不能を引き起こさない：

1. プール作成時の瞬間的な失敗は、指数関数的な退避による自動リトライ（デフォルト 3 回）
2. リトライ回数が尽きた場合 → WARNING ログを記録（原因とクールダウン時間含む）、フレームワークは通常起動 / 継続実行、ただし一時的にストレージ操作が利用不可
3. クールダウン期間中（デフォルト 30 秒）のその後のストレージ操作は**即座に失敗**（ブロックされず、他の機能の遅延も発生しない）
4. クールダウン終了後は自動的に再接続を試行 → データベースが回復するとストレージも自動的に復旧、再起動は不要

ログ例: `mysql 接続プールの作成が最終的に失敗しました（リトライを3回試行しました）。30秒後に自動的に再接続を試行します。この間、ストレージ操作は即座に失敗しますが、フレームワークの他の機能には影響しません。`

## プロセスの終了

`sdk.uninit()` を呼び出さずに終了するプロセス（独立したスクリプト、中断後の終了処理）は、解释器の終了段階で自動的にストレージを閉じます。この際、依存するストレージの終了時のフラッシュ（受信箱のバッファ）を完了した後、すべてのデータベース接続を停止し、最後にバックグラウンドブリッジのループを停止します。SQLite の接続スレッドはプロセスの終了とともに自動的に終了しません。このため、フレームワークはスレッドの回収前にこの3つのステップを完了します。`atexit` コールバックはスレッドの回収よりも後に実行されるため、この中でストレージにアクセスしないでください。

## 失敗の意味（2.12 以降）

| 場合 | 行動 |
|------|------|
| 操作の実行に失敗（書き込みロックのタイムアウト / SQL エラー / 制約違反） | **`StorageOperationError` をスロー**（書き込みパス：aset / adelete / aclear / set_multi および同期ブリッジの同パス）——静かに `False` を返すことはなく、重要な書き込み失敗は明示的に見えるようにします |
| 接続レベルで到達不能（クールダウン期間中の迅速な失敗） | `False` / `None` を返す（接続レベルで到達不能の場合は迅速に失敗し、`storage.unreachable` / `storage.recovered` イベントが発生します） |
| トランザクションの開始にタイムアウト（>30秒） | `StorageOperationError` をスロー（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`） |

重要な書き込み操作は `try/except` で囲み、補償処理を行う必要があります。トランザクションブロック内には、純粋な DB 操作のみを含めるようにしてください。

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

`a` で始まる各非同期メソッドには、対応する同期形式（`aget`→`get`、`aset`→`set`、`atransaction`→`transaction`、`aExecute`→`Execute`）が存在し、内部ではバックグラウンドのイベントループを介して実行されます。**これらは呼び出し元のスレッドをブロックします**：

- **非同期ハンドラ内で同期メソッドを呼び出すと、ストア操作が完了するまでイベントループ全体がブロックされます**。頻繁に呼び出すとハンドラのタイムアウト、イベント処理の停止、ウェブの遅滞が発生し、`database is locked`（書き込み待ちのタイムアウト）を連鎖的に引き起こす可能性があります。フレームワークは各呼び出しポイントで制限頻度の警告（`ファイル:行番号 (関数名)`）を出力します。警告を受け取ったら、対応する呼び出しを `a` で始まる非同期メソッドに移行する必要があります。
- 開発中に `ErisPulse.framework.strict.sync_in_async = true` を有効化すると、同期呼び出しは許可されず、`StrictModeError`（呼び出しポイントと移行ガイド付き）が直接スローされます。これにより、実行時に遅滞を経て逆算するのではなく、開発中に問題を即座に暴露できます。
- 実行時の対策：非同期コンテキスト内のブリッジ待ちのデフォルト上限は 10 秒です（`ErisPulse.framework.sync_in_async_bridge_wait`）。超えた場合、呼び出し元は fail-soft の意味で `None` を返します。キューに並んでいる書き込み操作は**破棄されません**（バックグラウンドで完了し、事後的に失敗は WARNING 警告で通知されます）。同期トランザクションのコミットや接続の返却も同様に完了します。トランザクションの開始がタイムアウトした場合は `StorageOperationError` がスローされます。これはバックアップ手段であり、許可された動作ではありません。

**何をしているかを明確に確認し、確実でない場合は同期形式の使用を避けてください。** イベントループのない純粋な同期スレッド（イベントループなし）では制限はなく、同期エントリスクリプトやトランザクションのコミット待ちなど、合法的なシナリオがあります。

`asyncio.to_thread` / スレッドプールによる同期ドライバの実行も同様であり、特定のシナリオでは非常に効果的です：**バックエンドが真の並行接続をサポートしている場合**（PostgreSQL / MySQL—各スレッドが独立した接続を持ち、サーバー側の MVCC が並行処理を可能に）、同期ドライバをイベントループから外すのは合理的な手段です。ただし SQLite の場合、**行わないでください**—スレッド接続はフレームワークの `aiosqlite` 接続と同一の書き込みロックを競合し、競合の範囲が広がり、書き込み失敗やデータの損失を引き起こす可能性があります。

**MySQL / PostgreSQL バックエンドでは、手動で `to_thread` を実行する必要はありません**：フレームワークは真の並行バックエンド（`_SUPPORTS_THREAD_BRIDGE` 機能）に対して、非同期コンテキスト内の同期呼び出しを有界スレッドプールに自動的にルーティングします（各ワーカーは独立したイベントループを持ち、互いにキューに並ばず、主ループのブロック時間は操作自体の所要時間になります）。待機上限と fail-soft の意味は上記と同じです。SQLite バックエンドは単一のブリッジループによるシリアライズ（書き込みロックモデルに従う）を維持します。カスタムバックエンドは、この機能を書き込みロックモデルに従って宣言してください（単一書き込みエンジンはデフォルトで False です）。

完全なメソッドの対照は [SQL クエリビルダー](sql-builder.md) を参照してください。

## 方言の動作の違い

方言の違いはすべてフレームワーク内部で吸収され、呼び出し元のコードはその違いを意識する必要はありません。

| 差異点 | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| プレースホルダ | `?` | `%s`（自動翻訳） | `$1..$n`（自動翻訳） |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV 値列の型 | `TEXT` | `LONGTEXT` | `TEXT` |
| 自動増分主キー | 原生サポート | `AUTO_INCREMENT`（自動翻訳） | `SERIAL`（自動翻訳） |

列の型定義はすべて SQLite風（例：`"INTEGER PRIMARY KEY AUTOINCREMENT"`、`"TEXT NOT NULL"`、`"DOUBLE DEFAULT 0.0"`）を使用し、後端のデータベースに等価な書き方に自動翻訳されます。

## SQLite "database is locked" 排除方法

フレームワークの SQLite バックエンドでは、デフォルトで以下が有効になっています：**WAL ログモード**（読み書きが排他にならない）+ **busy_timeout**（書き込みロックの競合時に自動で待機する、デフォルト 5000ms、設定項目は以下参照）+ autocommit 接続 + 複数のイベントループが共有接続を保持 + **トランザクション `BEGIN IMMEDIATE`**（2.12 以降——トランザクション開始時に書き込みロックを取得し、deferred トランザクションの「先に読み込み、後に書き込み」の昇格時に発生する `SQLITE_BUSY_SNAPSHOT` を排除。この busy は再試行されず、`busy_timeout` で緩和できないため、高頻度の読み書き混合下での間欠的な locked 状態はフレームワーク内での根本原因）。

2.12+ の純粋なフレームワーク使用（ストレージ / ORM / 混合双経路の交差書き込み）では、locked 状態は発生しないはず。それでも発生する場合は、以下の順序で排除してください：

| ステータス | 判定基準 | 対処方法 |
|----------|----------|----------|
| トランザクション内の遅い処理 | `atransaction` ブロック内に遅い処理（外部 HTTP、大規模計算）があり、ロック保持時間が busy_timeout を超える ——フレームワークは、ロック保持時間が 1 秒を超える（`STORAGE_TXN_SLOW_WARN_SECS`）トランザクションに対して、開始位置を含む警告を出力し、これにより直接的に位置を特定できる | トランザクションブロック内ではデータベース操作のみを行い、遅い処理はブロック外へ移動する |
| 同期 API がイベントループをブロック | イベントハンドラの大量タイムアウト + 「ストレージ同期 API が非同期コンテキストで呼び出されている」警告が呼び出し箇所に表示される | 警告で指摘された呼び出し箇所を、a 前置の非同期メソッド（`set` → `aset` など）に変更する |
| 第二の ORM を混用 | 同一プロセス内で sqlmodel / SQLAlchemy / 裸の sqlite3 が別の接続で同じデータベースファイルを書き込む | **同一のデータベースファイルには 1 つの ORM を使用する**（内部的には非同期ネイティブな ORM が使われているため）、混用は避ける |
| 複数プロセスが同一ファイルを共有 | 複数のインスタンス / Dashboard / データベースツールが同一の sqlite ファイルを開く | 各インスタンスは独立した `config/` ディレクトリを使用する。管理ツールは読み取り専用モードで開く。高頻度の書き込みが発生する場合は mysql / postgres に切り替える（設定を変更するだけでコードは変更不要） |
| 古いフレームワークバージョン | `<2.12` の deferred トランザクションの昇格問題 | フレームワークをアップグレードする |

ロック排他行列（WAL モード）：**読み込みと読み込み、読み込みと書き込みは排他にならない**。排他は**書き込みと書き込み**の間でのみ発生する——トランザクション専用接続（`BEGIN IMMEDIATE` はコミットまでロックを保持）と各イベントループの共有接続が書き込み操作で同一の書き込みロックを競合し、長時間のトランザクションが書き込み待機のタイムアウトの主な原因となる。

> `busy_timeout` は `ErisPulse.storage.sqlite.busy_timeout` で設定（ミリ秒、デフォルト 5000）。値を大きくすると書き込みロックの待ち時間を長くできる。変更は再起動で有効になる（PRAGMA は接続確立時に適用される）。ログモードと同期レベルは、それぞれ同節の `journal_mode` / `synchronous_mode` で設定される。詳細は[接続パラメータ](#接続パラメータ)を参照。

## 自作のバックエンド

バックエンドは、登録表と entry-points 組 `erispulse.driver.storage`、4 つの宣言契約（`ConfigClass` / `I18nClass` / `Dialect` / `Storage`）、接続と実行の漏斗、非 SQL バックエンドの接続方法に制限されません。詳しくは、[ストレージドライバー開発の入門](../developer-guide/drivers/getting-started.md)と[ドライバーのコアコンセプト](../developer-guide/drivers/core-concepts.md)をご覧ください。

## 関連ドキュメント

- [SQL クエリビルダ](sql-builder.md) - チェーン式クエリ構文と非同期 API の比較
- [ストレージドライバ開発](../developer-guide/drivers/getting-started.md) - 自分のストレージバックエンドの作成
- [コアモジュール API](../api-reference/core-modules.md) - Storage モジュールの完全な API
- [ストレージ基底クラス API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - SQLStorageBase / SQLDialect 抽象インターフェース