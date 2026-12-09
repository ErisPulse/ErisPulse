# 設定ファイルの説明

> [!NOTE]
> **L1 核心必読**——トップページ「読むべき道筋」の5つのコアドキュメントの1つ、モジュール開発に必須。

> 本ドキュメントでは、フレームワーク自体の設定ファイル `config/config.toml` について説明します：各設定セクションの役割、ホットリロードがサポートされる項目、環境変数による上書き方法。サードパーティモジュールの設定項目は、モジュール固有のドキュメントを参照してください。

ErisPulseは、プロジェクトの設定を管理するためにTOML形式の設定ファイル `config/config.toml` を使用します。

## 設定ファイルの位置

設定ファイルはプロジェクトルートの `config/` フォルダ内に配置されます：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 複数インスタンスの注意点とロックファイル

フレームワークを起動すると、プロジェクトルートの実行ステータスディレクトリ **`.erispulse/`** に `config.lock` ロックファイルを作成し、プロセス終了まで保持します（複数インスタンスが共有する設定ディレクトリを検出するため；2.10以前は `config/` ディレクトリの `.erispulse_config.lock` が存在し、アップグレード後に初めて起動すると自動的に削除されます）。ログに「設定ファイルが他のErisPulseインスタンスによって同時に使用されている可能性がある」という警告が表示された場合、**2つ以上のErisPulseプロセスが同じ設定ファイルを書き込んでいる**ことを意味します（典型的な場面：複数のコンテナが同じホストの `config/` ディレクトリをマウントしている）——並行書き込みは互いに上書きするため、各インスタンスに独立した設定ディレクトリを使用してください。

### 敏感な設定はバージョン管理に含めない

設定ファイルにはトークン（token/API key）などの機密情報が含まれます：フレームワークの初期化と `epsdk init` は、`config/` ディレクトリに `.gitignore` を自動生成します（内容は一行だけ `*` —— **ディレクトリ内のすべてのファイルがバージョン管理に含まれず、無視ファイル自身も除外されます**）；既存の `.gitignore` は上書きされません。`.erispulse/` 実行ステータスディレクトリ（インスタンスロック、CLI実行ステータスファイル）は、マシン固有のステータスに属し、プロジェクトテンプレートの `.gitignore` には既定で無視されています。

## 設定のロードエラー処理

フレームワークは `config.toml` を読み込む際に3種類のエラー状態を区別し、**操作可能な診断情報を出力**します。デフォルト設定に静かに回帰するのではなく、警告を出力します。

| エラー状態 | 発生条件 | フレームワークの動作 |
|---------|---------|---------|
| ファイルが存在しない | `config.toml` が存在しない | 正常な初期起動で、空の設定を静かに使用（警告を出さない） |
| TOML構文エラー | ファイルは存在するが形式が不正（例：クォートが足りない、括弧が閉じられていない） | **行番号/列番号と原因**を出力し、**前回有効な設定を保持して実行を継続**（今回のファイル変更は有効にならない） |
| 権限/その他のエラー | 読み取り権限がない、IOエラーなど | **明確な原因**を出力し、**前回有効な設定を保持して実行を継続** |

> **「前回有効な設定」＝デフォルト設定ではない**：ファイルが破損した場合、フレームワークは**今回の起動前の最後に解析された設定**（実行中にホットリロードでファイルが破損した場合は旧値を保持）を使用します。トラブルシューティングでは「設定がリセットされた」と仮定しないでください。

たとえば、設定を `port = 8000`（クォートのない文字列）として誤って書いた場合、ログには次のような出力がされます：

```
[ERROR] [Config] 設定ファイル config/config.toml 構文エラー（第 3 行 第 1 列）: ...
[WARNING] [Config] 設定ファイルの読み取りに失敗しました。前回有効な設定を保持して実行を継続します。今回のファイル変更は有効になりません——修正後、再読み込みまたは再起動してください。
```

これにより、**デフォルトのINFOレベル**で問題を即座に特定でき、「なぜ設定が有効にならないのか」を混乱させることはありません。

> **実行中に設定ファイルを破損させた場合？** ロボットが実行中に `config.toml` を手動編集して構文エラーを導入した場合、フレームワークは次回の書き込み（設定のマージ）時に「設定ファイルが破損しました（構文エラー、第 X 行）、マージ書き込みができない——設定ファイルを修正してから再起動してください」と出力します。混乱する「書き込みに失敗しました」ではなく、待機中の設定項目は保持され、失われることはありません。

## コメントの保持と最小限の書き込み

config.toml の**コメントとキーの順序は、フレームワークが書き込んだ後も完全に保持されます**：コード `setConfig()`、CLI設定ガイドの保存、またはアダプター/モジュールの初期設定テンプレートの生成において、フレームワークは対象のキーのみを変更します。あなたが書いたコメントや整理された順序は、消去や再配置されることはありません（tomlclass による無損失TOMLエンジンを使用し、未触碰の内容はバイト単位で保真され、ファイルの元のCRLF/LF改行スタイルも変更されません）。

フレームワークは書き込み内容を抑制的に扱います：

- **フレームワークのデフォルト設定は自動的に書き込まれない**：`gc`、`scope`、`transcript` などの組み込みのデフォルト値はメモリ内に保持され、config.toml には明示的に設定されたキーのみが含まれ、最小限に保たれます。完全な設定項目はプロジェクト内の `config/config.full.example` を参照し、必要に応じて config.toml にコピーして変更してください（未設定の項目は一律組み込みのデフォルト値を使用し、動作は変わりません）。
- **`config.full.example` の自動維持**：`epsdk init` を実行したかどうかに関わらず、フレームワークを起動するたび（`epsdk run` / `main.py`）に、`config/config.full.example` が存在しない場合は自動的に完全な設定例が生成されます。ファイルの先頭行にはフレームワークが維持するマークが付いており、生成器の内容が更新された場合（新しい設定項目、新規コンポーネントのインストールなど）は、起動時に再び更新されます。先頭行を削除または変更すると、手動で管理するようになり、フレームワークは上書きしなくなります。
- **アダプター/モジュールの設定テンプレート**：初期化時にコメント付きのテンプレートとしてファイルに書き込まれます（フィールドの説明がコメントとして記述されます）；`example` とマークされたフィールドはファイルに書き込まれず、`config.full.example` に記録され、参照用です。
- **宣言的なコメントの再読**：設定ファイル内のコメントはドキュメントそのものになります——`ep doctor` と設定検証の失敗メッセージは、該当フィールドのファイル内のコメントをそのまま引用します（手動でコメントを変更した場合でも、メッセージはファイルの現状に従います）。エラー時に設定項目の意味をドキュメントを調べる必要がありません。

## 環境変数による上書き

フレームワークは `ErisPulse.*` 設定項目を**環境変数で上書き**することをサポートします（Docker/コンテナ化/CIデプロイに適しています。`config.toml` を変更する必要はありません）。

命名規則：点分パス `ErisPulse.<section>.<key>` をすべて大文字にし、`.` を `_` に置き換え、`ERISPULSE_` をプレフィックスに付けます：

| 設定項目 | 環境変数 | 例値 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

動作の説明：

- **最優先度**：環境変数は「設定ファイル」と「デフォルト値」を上書きし、元の値の型に応じて自動変換します（`bool` / `int` / `float` / カンマ区切りの `list` / 文字列）
- **永続化しない**：上書きは実行中にのみ有効で、`config.toml` には書き込まれません
- **ホットリロード対応**：実行中に環境変数を変更した後、設定監視のリロードを組み合わせれば有効になります

```bash
# Dockerデプロイの例：config.tomlを変更せず、ポートを上書き
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` などのフレームワーク設定は `get_server_config()` などのAPIで読み取る場合、すべて環境変数の影響を受けます。

### モジュール設定の環境変数バインディング（2.9.0+）

モジュールの宣言式設定（`ConfigClass`）は、フィールドレベルで環境変数をバインディングできます——`field(metadata=...)` で `env` を宣言します：

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "APIキー",
        "env": "MYMODULE_API_KEY",   # 環境変数バインディング
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

動作の説明：

- **優先度**：環境変数 > `config.toml` > 宣言デフォルト値（設定ファイルのホットリロード後もこの優先度を維持）
- **型変換**：環境変数の値はフィールドの注釈に従って自動変換されます——`str` はそのまま、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）は自動変換、`list` / `dict` はJSONパースを経て変換；変換に失敗した場合、該当の上書きは無視され（設定ファイル / デフォルト値に回帰）、警告が出力されます
- **宣言1か所でどこでも有効**：設定の読み取り、ホットリロード、検証は同じパイプラインを使用します；設定パネルのSchemaには `env` 名が表示され、`config.toml` テンプレートのコメントにも利用可能な環境変数が提示されます（テンプレートには環境変数の実際の値は記録されません。漏洩を防ぐため）
- **完全互換**：`env` を宣言していないフィールドは動作に変化がありません；フレームワークの設定パイプラインを経ないConfigClassの直接インスタンス化は環境変数の影響を受けません

```bash
# Dockerデプロイの例：config.tomlを変更せず、モジュールのAPIキーを注入
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **設定クラス vs モデルフィールドはどちらを使うか？** 設定クラスは「モジュールがどのように動作するか」（動作パラメータ、ホットリロード）を管理し、ORMの `Field()` は「ユーザーがどのようなデータを生成したか」（データベーステーブル、クエリ）を管理します。両者は同一の約束事表と検証エンジンを使用しています；対照表は [データモデル層 · どちらの宣言を使うか](../developer-guide/orm.md#どちらの宣言を使うか) を参照してください。

## 設定のホットリロード

2.7.0から、フレームワークは設定のホットリロードを**体系的にサポート**しています。外部から `config.toml` を変更した後（バックグラウンドのwatcherが5秒ごとにチェック）、またはコードで `setConfig()` を呼び出した後、各コンポーネントは自動的に応答します：

| コンポーネント | ホットリロードがサポートされる設定 | 動作 |
|------|----------------|------|
| **ログ Logger** | `logger.level` / `log_files` / `log_dir`（セグメントパラメータ含む）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 自動的に再適用（変更検出付き） |
| **コマンドシステム CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 次のメッセージで即座に有効 |
| **アダプターの並行処理** | `framework.handler_max_concurrency` | キャッシュされたセマフォを無効化し、新しい値で再構築 |
| **アクティブGC** | `framework.proactive_gc_*` | 設定の変更でGCタスクを即座に再起動し、実行時に調整/無効化/再有効化をサポート |
| **イベントの重複排除/クロスアカウント** | `framework.event_dedupe` / `cross_account_policy` | インチキキャッシュを無効化し、次のイベントで新しい値で再読み込み |
| **セッションアカウントのバインディング** | `framework.session_accounts` | 各イベントで即座に読み取り、変更で即座に有効 |
| **メモリトレース** | `framework.memory_tracing` | 次のアクティブGCで有効（tracemallocはフレーム数の安全な再設定ができない） |
| **マスターシステム Master** | `master.users` | 毎回 `is_master()` 検査で即時読み取り、再起動不要 |
| **モジュール/アダプターの設定** | 各自の設定項目 | `on_config_update(old, new)` コールバックをトリガー |

**再起動が必要な設定**（安全にホットスイッチできないため、変更時に「プロセスを再起動後に有効」という警告が出力されます）：

| 設定 | 理由 |
|------|------|
| `router.cors.*` / `router.security.*` | ミドルウェアはサービス起動時にFastAPIに書き込まれ、実行時に安全にホットスイッチできない |
| `storage.use_global_db` | SQLiteファイルハンドルは実行時に開かれているため、パスの切り替えは安全ではない |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | PRAGMAで接続の確立時に適用される：その後新しく接続された接続は新しい値で、開かれた接続は設定の更新に従わない |

> **途中で編集保存に失敗した場合？** `config.toml` を編集する際に一時的な構文エラーが発生した場合、フレームワークは**前回有効な設定を保持**し、診断ログを出力します。空の設定を各コンポーネントにブロードキャストしてしまわないようにし、`on_config_update` で空の値がデフォルトに戻るのを防ぎます。

### ホットリロードの内部構造の分解

「設定を変更した後、各コンポーネントはどのように知るのか？」——その背後には、検出 → 再ロード → ブロードキャストのチェーンがあります：

```mermaid
flowchart TD
    A["外部から config.toml を編集"] --> B{"誰が最初に気づく？"}
    B -->|"バックグラウンドの watcher スレッド<br/>5秒ごとに mtime をチェック"| C["_check_file_change で変更を判定"]
    B -->|"コードで設定を読み取るとき<br/>キャッシュが60秒以上経過している"| C
    C --> D["_load_config で TOML を再解析"]
    D --> E{"解析に成功したか？"}
    E -->|"失敗（構文エラー）"| F["前回有効な設定を保持<br/>診断ログを出力し、ブロードキャストしない"]
    E -->|"成功"| G["lifecycle.emit config.updated<br/>old_config / new_config を含む"]
    G --> H["各コンポーネントのリスナーが反応<br/>（logger / scope / コマンド / GC ...）"]
```

**2つの検出経路**（どちらか一つで十分、いずれもバックアップ）：

| 経路 | 機制 | 発動タイミング |
|------|------|---------|
| バックグラウンドの watcher | daemonスレッド `config-watcher` が **5秒**ごとに `wait` でファイルの `mtime` をループチェック | 外部からファイルを変更した後、最大5秒以内に |
| イニシャルチェック | `getConfig()` で読み取るとき、キャッシュが **60秒**以上経過していれば、まずファイルをチェック | 次回の設定読み取り時 |

> **フレームワークは自分自身を誤って傷つけない**：`setConfig()` でファイルに書き込むとき、自身が書き込んだ `mtime` を記録し、watcher はそれを除外して、**外部の編集**のみを変更とみなします。

**2種類の設定変更イベント**：

| イベント | トリガー | データ | 代表的な場面 |
|------|--------|------|---------|
| `config.set` | コード / Dashboard が `setConfig()` を呼び出す | `{key, old_value, new_value}` | 単一キーの書き込み（テンプレート生成、状態記録、実行時設定変更） |
| `config.updated` | 外部編集後に watcher/イニシャルチェックが捕捉 | `{old_config, new_config, config_file}` | 手動で `config.toml` を編集 |

> `setConfig()` はデフォルトで **5秒遅延してファイルに書き込む**（複数の書き込みをマージ）。`immediate=True` で即時書き込み。watcher が外部の変更を検出した後、ファイルに書き込むことはなく、メモリキャッシュだけを更新します。

**自動応答側のリスト**（2種類のイベントは通常両方をサブスクライブし、応答内容は同じ）：

| コンポーネント | 監視 | 応答 |
|------|------|------|
| Logger | `config.set` + `config.updated` | レベル/ファイル/ディレクトリセグメンテーション/メモリ上限/フォーマット/除外レベルを再適用（変更検出付き、変化なしは動かない） |
| Scope | `config.updated` | スコープバインディングのキャッシュを再構築 |
| コマンドシステム | `config.updated` | プレフィックス/大文字小文字/スペースプレフィックス/メンション所属（`must_at_bot`、`ignore_other_mentions`）解析パラメータを再読み込み、次のメッセージで有効 |
| アダプターの並行処理 | `config.set` + `config.updated` | `handler_max_concurrency` で無効化して再構築 |
| アクティブGC | `config.set` + `config.updated` | `proactive_gc_*` でGCバックグラウンドタスクを即時再起動 |
| アダプター | `config.updated` にルーティング | 各アダプターの `on_config_update(old, new)` コールバック |
| モジュール | `config.updated` にルーティング | 各モジュールの `on_config_update(old, new)` コールバック |
| ストレージ | `config.updated` | `use_global_db` の変更は**警告のみ**（再起動が必要） |
| ルーティング | `config.updated` | `cors.*` / `security.*` の変更は**警告のみ**（再起動が必要） |

## 設定の読み取りと削除API

### getAllConfig：全量設定スナップショット

直接 `_cache`（外部から読み取るプライベート属性はバージョン互換性の保護を受けない）を読み取る代わりに使用：

```python
config = sdk.config.getAllConfig()     # 深いコピーのスナップショット、直接変更してもフレームワークの状態に影響しない
config["ErisPulse"]["server"]["port"]
```

ビューの口径は `getConfig` と同じ：`setConfig` / `delete` による遅延書き込みも反映され、ファイルの書き込み後の内容と厳密に一致する。

### delConfig：設定キーの削除

`setConfig(key, None)` は単に空に設定し、キーはファイルに残る。`delConfig` はファイルからキーを**削除**する：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 遅延書き込み
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 即時書き込み
```

- 点分パスをサポート；キーが存在しない場合は `False` を返す
- 書き込みはコメント保持のパスを使用し、ファイルの他の内容や順序は影響を受けない
- `config.set` イベントブロードキャスト（`new_value=None`）を再利用：アダプターやモジュールの `on_config_update` などの既存のリスナーは変更なしで削除を感知できる

## 完全な設定例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users は2種類の書式（選択肢）が使用可能：
#   グローバルマスター（すべてのプラットフォームに有効）：users = ["123456", "789012"]
#   プラットフォームごとにマスターを指定：users = { yunhu = ["123456"], telegram = ["789012"] }
users = {}

[ErisPulse.logger]
level = "INFO"
format = "rich"
log_files = []
log_dir = "logs"
log_rotation = "size"
log_max_size_mb = 10
log_backup_count = 5
log_rotation_when = "midnight"
memory_limit = 1000
exclude_levels = []

[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []

[ErisPulse.storage]
backend = "sqlite"
use_global_db = false

[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true

[ErisPulse.event.message]
ignore_self = true

[ErisPulse.i18n]
language = "auto"
```

## サーバー設定

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = "/path/to/cert.pem"
ssl_keyfile = "/path/to/key.pem"
# コンテナ / ファイルマウントなしの環境では内包PEMコンテンツを使用（ssl_certfile/ssl_keyfileパスより優先）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 監聴アドレス、0.0.0.0はすべてのインターフェースを意味する |
| port | integer | 8000 | 監聴ポート番号 |
| auto_start | boolean | true | `sdk.init()` 時に自動的にルーティングサーバーを起動するかどうか。`false`に設定するとルーティングサーバーの起動をスキップ（純粋なイベント/無WebUIの場面） |
| ssl_certfile | string | 空 | SSL証明書ファイルのパス |
| ssl_keyfile | string | 空 | SSL秘密鍵ファイルのパス |
| ssl_cert | string | 空 | **内包PEM証明書コンテンツ**（パスではなく）。`ssl_key`とペアで使用する場合、`ssl_certfile`/`ssl_keyfile`パスよりも優先される。フレームワークはSSLコンテキストを構築するために一時的にファイルに書き込み、すぐに削除する |
| ssl_key | string | 空 | **内包PEM秘密鍵コンテンツ**（パスではなく）、上記と同じ意味 |

> **ポートの占有は致命的エラーではない**：起動時に`port`が既に占有されていることを検出すると、フレームワークはルーティングサーバーの起動をスキップして警告を出し、**アダプターやモジュールは通常通り実行される**（HTTP/WS/SSEルーティングとWebUIは利用できない）。ロボットは動作するがWebUIが開かない場合のトラブルシューティングでは、ポートを確認することをまず行う。

## マスターシステム設定

マスターシステムは「フレームワークマスター」アカウント（例：Bot管理者）を識別するのに使用されます。`master.users`は3種類の書式をサポートします：

```toml
[ErisPulse.master]
# 書式1：グローバルマスター（すべてのプラットフォームに有効、追加されたプラットフォームも含む）
users = ["123456", "789012"]

# 書式2：プラットフォームごとにマスターを指定（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 書式3：グローバル + プラットフォーム専用の共存—dict中のglobalキーがグローバルマスターバケット
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| users | array / object | 空 | マスターアカウントリスト。`list`形式はすべてのプラットフォームに有効なグローバルマスター；`dict`形式はプラットフォームごとに指定（キーがプラットフォーム名、`global`キーがグローバルマスターバケット）、値はそのプラットフォームのマスターアカウントリスト |

> **新プラットフォームについて**：`list`形式と`dict`中の`global`バケットは「一度定義すれば全プラットフォームに有効」、その後接続する新プラットフォームは再設定する必要がない；プラットフォーム専用の条目は同名（含みワイルドカード対応）のプラットフォームにのみ有効。`master.add(None, uid)`は永続化時に`global`バケットに書き込まれ、既存のプラットフォーム条目は影響を受けない。

コード中では`master.is_master(event)`または`master.is_master(platform, user_id)`でチェックし、毎回呼び出し時に設定をリアルタイムに読み込み（ホットリロードに対応、再起動不要）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("マスター、こんにちは")
```

### 判定チェーンと実行時追加

マスター判定チェーンは**設定マスター → 実行時記録 → providerチェーン**です：

```python
from ErisPulse.Core import master

master.is_master(event)                      # イベントから判定
master.is_master("yunhu", "123")             # 明示的に判定
master.add("yunhu", "123")                   # 実行時に追加（デフォルトで永続化；persist=Falseはメモリのみ）
master.remove("yunhu", "123")                # 削除（デフォルトで永続化）
master.list()                                # マージ：{"global": [...], "<platform>": [...]}
```

### 自定义アイデンティティソース（provider）

設定に加えて、独自のアイデンティティソースを登録することもできます：`fn(platform, user_id) -> bool`。組み込みのアイデンティティソース（設定 + 実行時記録）がヒットしなかった場合、順次試行し、いずれかのproviderが許可すればマスターと判定されます。アダプターの管理者インターフェース、データベースのロールなど、外部アイデンティティ体系への接続に適しています。

登録エントリ `master.provider` はデコレータ / 関数式の2種類の書き方ができ、アンロードは登録された関数の `fn.unregister()` を通じて行います：

```python
from ErisPulse.Core import master

# 書式1：デコレータ（常駐アイデンティティソース、推奨）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定義判定ロジック

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 不要になったらアンロード

# 書式2：関数式（モジュールロード期に登録 / アンロード期にアンロード）
fn = master.provider(admin_provider)
fn.unregister()
```

> providerの例外はキャッチされてスキップされ、アイデンティティ判定チェーンをブロックしません。インスタンスメソッドをバインドした`unregister`は持たないため、登録/アンロードペアが必要な場面は**モジュールレベルの関数**を使用してください。

### ユーザー優先：マスターバリエーションはユーザーが最終決定

コマンドの`master=True`は**開発者のデフォルト**：ユーザーは
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
で覆い、厳しくしたり緩めたりできます（[統一イベント覆写設定](#統一イベント覆写設定eventoverrides)参照、ユーザーの明示的な設定が有効）。

## ログ設定

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 明示的なログファイルリスト（log_dirと互換、優先度が高め）
log_dir = "logs"                  # ログ出力ディレクトリ（設定すると自動的にセグメントローテーション）
log_rotation = "size"         # セグメント方式: "size" / "date" / "none"
log_max_size_mb = 10          # sizeモードで単ファイル上限（MB）
log_backup_count = 5          # 保持する履歴ログファイル数
log_rotation_when = "midnight"  # dateモードでローテーション周期: S/M/H/D/midnight
memory_limit = 1000             # 単モジュールのメモリ内ログ条数上限（0 = メモリログコピーをオフ）
total_memory_limit = 5000       # 全モジュールのメモリ内ログ総条数上限（0 = 限界なし）。超過した場合、ローテーション戦略に従って最も古い条数を削除（最も条数の多いモジュールのキューを優先的に削除）、単モジュールのmemory_limitと独立して有効）
exclude_levels = ["EVENT"]
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| level | string | INFO | ログレベル：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACEが最低レベルで、フレームワーク内部の詳細なデバッグ情報を出力） |
| format | string | rich | ログ出力フォーマット：`rich`（デフォルトのカラフルな出力）、`plain`（カラーレスの純文本、ログ収集/パイプリダイレクトに適している）、`json`（JSON形式、ELKなどに適している） |
| log_files | array | 空 | ログ出力ファイルのリスト（明示的なパス、セグメント化されない） |
| log_dir | string | "logs" | ログ出力ディレクトリ（自動作成）。設定すると、ディレクトリ内に`erispulse.log`を書き込み、`log_rotation`に従って自動的にセグメント化される；`log_files`と互換で、`log_files`が優先される |
| log_rotation | string | size | セグメント方式：`size`（サイズで）、`date`（日付で）、`none`（セグメント化しない） |
| log_max_size_mb | float | 10 | sizeモードで単ファイルのサイズ上限（MB）、超えると`.1`/`.2`のバックアップにローテーションされる |
| log_backup_count | integer | 5 | 保持する履歴ログファイル数、古いバックアップは自動的に削除される |
| log_rotation_when | string | midnight | dateモードでローテーション周期：`S`/`M`/`H`/`D`/`midnight`（デフォルトで毎日0時） |
| memory_limit | integer | 1000 | 単モジュールのメモリ内に保持するログ条数；`0`はメモリログコピーをオフにし、既存の記録は保持される |
| total_memory_limit | integer | 5000 | 全モジュールのメモリ内ログ総条数上限；`0`は無制限。超過した場合、ローテーション戦略に従って最も古い記録を削除（最も条数の多いモジュールのキューを優先的に削除）、単モジュールの`memory_limit`と独立して有効） |
| exclude_levels | array | 空 | ログレベルを除外する。除外されたレベルのログは**完全に破棄**（メモリに書き込まない、ダッシュボードなどのサブスクライバーに送信しない、出力しない、ファイルに書き込まない）。ホットリロードに対応 |

また、コード内で動的に切り替えることも可能です：

```python
from ErisPulse.Core import logger

# サイズでセグメント：単ファイル10MB、5個保持
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 日付でセグメント：毎日0時にローテーション、7個保持
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` およびセグメント関連の設定は ErisPulse **2.8.0+** が必要です。

> **プライバシー保護**：メッセージの送受信内容は **EVENT** レベル（数値21）で記録されます。`exclude_levels = ["EVENT"]` に設定することで、バックエンド（例：ダッシュボードのログパネル）が各グループ/プライベートチャットのメッセージ内容を見ることができなくなり、他のログレベルには影響しません。

設定ファイル（ホットリロード対応）に加えて、実行時にコードで同等の機能を切り替えることも可能です——`/privacy on|off` などの管理コマンドを作る場合、設定を書く必要はありません：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 実行時に該当レベルを遮断（exclude_levels設定と同じ意味）
logger.allow_level("EVENT")          # 該当レベルを再開
logger.list_excluded_levels()        # 現在遮断されているレベルを確認
logger.set_format("json")            # 出力をJSON形式に変更（format設定キーと同じ効果）
```

> [!NOTE]
> `exclude_levels` 本機能は ErisPulse **2.8.0+** が必要です。

## フレームワーク設定

```toml
[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enable_lazy_loading | boolean | true | モジュールのラジーロードを有効にするかどうか |
| uninit_timeout | integer | 30 | エレガントなシャットダウンの総タイムアウト時間（秒）、超過した場合強制終了。0はタイムアウトを設定しない |
| strict_mode | integer | 0 | エンガジメントモードのレベル、以下「エクスプレスモード」の説明を参照 |
| handler_max_concurrency | integer | 64 | イベントハンドラの最大並行タスク数、大きくすると処理能力は上がるがメモリ使用量も増える |
| handler_queue_max_pending | integer | 4096 | イベントのピーク時のキューのバックプレッシャー：単一プラットフォームの待機中のハンドラタスク数の上限、超過した場合、新しいイベントのハンドラタスクは直接破棄され、WARNINGを記録する（破棄件数はトラブルシューティングで確認可能）；0は制限なし |
| offline_bot_expiry | integer | 3600 | オフラインBotの記録の自動有効期限（秒）、0は期限切れしない |
| plugins_dir | string / list | "plugins" | 本地プラグインファイルフォルダ（プロジェクトルートからの相対パス）；プラグインの追加/削除/変更はホットリロードのwatcherが自動的に検出する |
| watch_ignore_dirs | list | 内部リスト | ホットリロードのファイル監視で無視するディレクトリ名（`.venv`/`.git`/`__pycache__`など）；空リストで**内部リストを全体的に置換**、`[]`はディレクトリを無視しない |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` でプラグインディレクトリをプラグインのホットリロードwatcherに正確に処理させ、全量監視から除外するかどうか |
| event_dedupe | boolean | true | イベントの冪等性重複排除：同じイベントIDの重複投递（接続層の再送/ゲートウェイの再発）は1回だけ配信される |
| cross_account_policy | string | "off" | 複数アカウントによる重複受付ポリシー：同じ物理メッセージが複数アカウントによって順次到達した場合の処理——`off`は無関係（イベントは通常通り各々配信、デフォルト）；`mark`はコピーにトップレベルの`multi_receipt`フィールド（最初の受理イベントを指す）を注入して通常通り配信し、モジュールはそのフィールドを読んで裁決する；`drop`はコピーを配信入口で直接破棄（フレームワーク層で重複排除、モジュールは無感覚）。メンションのターゲットが受信アカウント自身（`user_id` / `account_id`）にヒットするコピーは無視しない（メンション優待）；ポリシーはホットリロードに対応し、即時有効 |
| session_accounts | table | {} | セッションアカウントのバインディング：`{"platform名": {"セッションID": "アカウントbot_id"}}`、セッションを特定のアカウントにバインディングし、他のアカウントのコピーは破棄される（`cross_account_policy`とは別に有効、設定即有効；メンション優待は保持）。セッションIDは推奨前缀形式`"group:123"`（同数値のプライベートチャットセッションを分離）、裸のキー`"123"`は全セッションタイプに適合する書き方；リアルタイムで設定を読み取り、ホットリロードで有効 |
| memory_tracing | boolean | false | メモリトレース（tracemalloc）：有効にすると`/metrics`とメモリスナップショットにtracedメモリとtop割り当てポイントが出力され、増加しきい値はRSSを誤用しないようにする；約2倍の分配パスCPUオーバーヘッド——デバッグ時に有効にし、通常はオフ；ホットリロード、次のアクティブGCラウンドで有効 |

セッションアカウントバインディングの例（推奨前缀キー形式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### アクティブGC設定

SDKの初期化後にアクティブGCバックグラウンドタスクを起動し、定期的にPythonのGCと内部リソースの回収（オフラインBotのクリーンアップなど）を実行します。すべてのパラメータはホットリロードに対応し、変更時にタスクを即時再起動します。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回収間隔（秒）、小数もサポート。0はアクティブGCを無効にする |
| proactive_gc_generation | integer | 0 | 通常のラウンドの回収世代（0/1/2、0..2に制限）。注意 `gc.collect(2)` は全量回収に相当し、デフォルトは0で軽量に保たれる；深い回収は `proactive_gc_full_every` で周期的に実行される |
| proactive_gc_full_every | integer | 20 | Nラウンドごとに全量回収を行う。0は周期的な全量回収を無効にする。全量回収は `proactive_gc_memory_growth_mb` のしきい値制約がある |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回収のメモリ増加しきい値（MB）：前回の全量回収後のメモリベースライン（優先 tracemalloc、次に RSS）と比較し、この値に達した場合に全量回収が実行される。0はしきい値を設けない |
| proactive_gc_idle_only | boolean | false | 有効にすると、イベントのピーク（未完了のpending handlerがある）の場合はこのラウンドはPython GCをスキップし、メッセージ処理と競合を避ける；内部リソース回収は影響を受けない |
| proactive_gc_gen0_min | integer | 500 | 通常のラウンドで回収をトリガーするgen0のゴミ量の下限：`gc.get_count()[0]`がこの値より低い場合はスキップ（空回りラウンドはほぼゼロコスト）。0は常に回収する |

> **2.7.1 変更**：デフォルト `proactive_gc_generation` は `2` から `0` に調整され、`proactive_gc_full_every` は `0` から `20` に調整されました。以前は `generation=2` は毎ラウンド最重の全量回収を意味しました；新しいデフォルトはカバレッジを維持しつつ空回りのコストを大幅に削減します。明示的に設定された旧値は文字通りの意味で有効です。

### エクスプレスモード

エクスプレスモードは、モジュール/アダプターがロード段階で不正または失敗した場合の処理戦略を制御します。現代のモジュール/アダプターは、`BaseModule`/`BaseAdapter` などの基底クラスを継承する必要があります。基底クラスを継承していないコンポーネントは、フレームワークのコンテキストシステムとバックアップクリーンアップに影響し、リソースリークを引き起こす可能性があります。

> **2.5.2 変更**：デフォルトレベルは `1`（スキップ）から `0`（緩和）に調整され、新規ユーザーが初めて使用する際に遭遇するロード問題を減少させました。基底クラスを継承していないコンポーネントは、警告として提示され、ロードされます。以前の動作を復元するには、`strict_mode = 1` を明示的に設定してください。

| レベル | 名称 | 動作 |
|------|------|------|
| 0 | 緩和（デフォルト） | 不正は警告のみ、基底クラスを継承していないコンポーネントもロードされます（互換性の古いコンポーネント） |
| 1 | エクスプレス-スキップ | 基底クラスを継承していないコンポーネントを拒否してスキップし、他の正常な起動 |
| 2 | エクスプレス-致命 | すべての不正を収集して一括で報告し、起動チェックポイントで中止 |

各レベルで、ロード/登録/初期化段階でエラーが発生したコンポーネント自身がクラッシュする場合、以下の点で違いがあります：

- **0 → 1**：唯一の動作変化は「基底クラスを継承していない」が「ロードされる」から「スキップされる」に変わる。
- **1 → 2**：すべての不正（基底クラスを継承していない、ロード失敗、登録失敗、初期化失敗など）が致命的になり、起動検査ポイントで一括して不正リストを出力して中止されます。

#### 例外リスト

一部のコンポーネントが一時的に移行できない（依存する古いモジュールなど）場合、そのコンポーネントを例外リストに追加することで、不正でも緩和モードでロードされ、継続されます：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> あるコンポーネントがエクスプレスモードで拒否された場合、ログには再びロードする方法（例外リストに追加するか、レベルを下げること）が明確に提示されます。

#### CLIとの連携

`epsdk run` の起動前の自己検査（設定ファイルの解析性、コンポーネントの必須設定の完全性）はデフォルトで本設定に従います：0以外の場合は検査失敗で起動を拒否し、0の場合は警告を出し続けます。設定を変更せずに一時的に切り替えることもできます：`epsdk run --strict` は今回の検査とエクスプレスモードを同時に有効にします（レベルは上げるだけ、`ERISPULSE_FRAMEWORK_STRICT_MODE` 環境変数で実行プロセスに伝達）、`--no-strict` は一時的に緩和モードにし、警告のみにします。

## ストレージ設定

2.8.0から、ストレージエンジンは3つの非同期バックエンドをサポートし、**APIは完全に一致し、設定は1つで切り替え可能**です：

| バックエンド | ドライバー | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱即用 | 零設定、単ファイル、WAL並行 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | 既存のMySQLインフラ、多インスタンス共有 |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | トランザクション性能強、高並行 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres" / 既にインストールされた外部ストレージバックエンド
use_global_db = false     # SQLiteのみ：パッケージ内グローバルデータベースdata/config.dbを使用

[ErisPulse.storage.sqlite]     # backend = "sqlite" のみ有効
journal_mode = "WAL"           # ログモード：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # 同期レベル：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # 書き込みロック待機上限（ミリ秒、PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" のみ有効
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" のみ有効
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

各バックエンドの設定項目はバックエンド自身が宣言し、設定されていない項目はデフォルト値を使用します；接続パラメータの詳細は[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照してください。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| backend | string | sqlite | ストレージバックエンド登録名：組み込みの `sqlite` / `mysql` / `postgres`、または既にインストールされた外部ストレージバックエンド；切り替えはコード変更なし |
| use_global_db | boolean | false | SQLiteのみ：パッケージ内グローバルデータベースを使用するか、プロジェクト固有のデータベースを使用するか |
| storage.sqlite.journal_mode | string | WAL | SQLiteのみ：ログモード（大文字小文字を区別しない）、`WAL`は並行読み書きをサポート；その他の値とリスクは[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照 |
| storage.sqlite.synchronous_mode | string | NORMAL | SQLiteのみ：同期レベル（大文字小文字を区別しない）、`NORMAL`は速度と安全性を兼ねる |
| storage.sqlite.busy_timeout | int | 5000 | SQLiteのみ：書き込みロック待機上限（ミリ秒、PRAGMA busy_timeout）；値を大きくすると書き込みロックの待機に忍耐力が増し、変更は再起動で有効 |
| storage.mysql.* | table | 見上 | MySQL接続パラメータ（host / port / user / password / database / charset / pool_min / pool_max） |
| storage.postgres.* | table | 見上 | PostgreSQL接続パラメータ（host / port / user / password / database / pool_min / pool_max） |

各バックエンドの接続パラメータは後端自身が宣言し、設定されていない項目はデフォルト値を使用します；接続パラメータの個別説明は[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照してください。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| backend | string | sqlite | ストレージバックエンド登録名：組み込みの `sqlite` / `mysql` / `postgres`、または既にインストールされた外部ストレージバックエンド；切り替えはコード変更なし |
| use_global_db | boolean | false | SQLiteのみ：パッケージ内グローバルデータベースを使用するか、プロジェクト固有のデータベースを使用するか |
| storage.sqlite.journal_mode | string | WAL | SQLiteのみ：ログモード（大文字小文字を区別しない）、`WAL`は並行読み書きをサポート；その他の値とリスクは[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照 |
| storage.sqlite.synchronous_mode | string | NORMAL | SQLiteのみ：同期レベル（大文字小文字を区別しない）、`NORMAL`は速度と安全性を兼ねる |
| storage.sqlite.busy_timeout | int | 5000 | SQLiteのみ：書き込みロック待機上限（ミリ秒、PRAGMA busy_timeout）；値を大きくすると書き込みロックの待機に忍耐力が増し、変更は再起動で有効 |
| storage.mysql.* | table | 見上 | MySQL接続パラメータ（host / port / user / password / database / charset / pool_min / pool_max） |
| storage.postgres.* | table | 見上 | PostgreSQL接続パラメータ（host / port / user / password / database / pool_min / pool_max） |

また、環境変数で上書きすることもできます（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 接続パラメータを変更した後はフレームワークの再起動が必要です；接続プールの作成が即時失敗した場合は指数バックオフで再試行します
> - バックエンドを切り替える前に検証スクリプトでチェックできます：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - トランザクション / ダイアレクトの違い / 自定義バックエンドの詳細な説明は[ストレージバックエンド](../advanced/storage-backends.md)を参照してください

## Webサービスとルーティング設定

Webサーバーとルーティング（`[ErisPulse.server]` / `[ErisPulse.router]`）の完全な設定項目——host / port / auto_start / ssl、CORSとセキュリティヘッダー（`router.cors.*` / `router.security.*`、変更には再起動が必要）、インターフェース制限（`router.rate_limit.*`、`rate_limit_trust_proxy`が代理ヘッダーか対向アドレスを制限キーとするかを決定し、リバースプロキシデプロイ時には必ず確認する）——は[ルーティングシステム](../advanced/router.md)と[デプロイガイド](deployment.md)を参照してください。

## 交互会話設定

交互待機 / 会話排他リースのパラメータ（`[ErisPulse.interaction]`、`checkpoint_ttl`対話チェックポイントの有効期限）は[Conversation多輪対話](../advanced/conversation.md)と[交互会話システム](../advanced/interaction.md)を参照してください。

## イベント設定

### コマンド設定

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| prefix | string | / | コマンドのプレフィックス |
| case_sensitive | boolean | true | 大文字小文字を区別するかどうか（`/Help` と `/help` は異なるコマンドかどうか） |
| allow_space_prefix | boolean | false | スペースをプレフィックスとして許可するかどうか |
| must_at_bot | boolean | false | 他のアカウントを@したメッセージのみでコマンドをトリガーするかどうか（プライベートチャットは制限されない） |
| ignore_other_mentions | boolean | true | メッセージが@で始まっている場合、コマンドに一致しないようにする（最初のテキストセグメント前のメンションセグメント）：`@インスタンスB /help` は本インスタンスをトリガーしないが、`/ban @某人` はメンションをコマンドの引数として扱うメッセージには影響しない。判定は本アカウントを取る `self.user_id` と `self.account_id` の2つのアイデンティティを使用する；メンション集合は `user_id` を持つメンションセグメントのみ（`@全員` などブラスト式の@はカウントしない）、メンションしない、本アカウントをメンションしたメッセージは照合する；イベントが `self` フィールドを含まない（アダプターが生成しない）場合は判定しない、許可する；プライベートチャットは制限されない |

### メッセージ設定

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| ignore_self | boolean | true | 自分のメッセージを無視するかどうか |

> 重複排除は3層で、それぞれ異なる重複を処理します：`event_dedupe`（framework、同じイベントIDの重複投递）→ `ignore_self`（本節、自分のメッセージ）→ `cross_account_policy`（framework、複数アカウントの内容レベルのコピー）。分層の役割は[アダプターのコアコンセプト](../developer-guide/adapters/core-concepts.md)を参照してください。

## 会話受信箱設定（transcript）

```toml
[ErisPulse.transcript]
enabled = true
max_per_session = 50
ttl_hours = 168.0
self_echo = "bot"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enabled | boolean | true | 自動で受信/送信メッセージを記録するかどうか（無効にすると書き込みは停止し、履歴は照会可能） |
| max_per_session | int | 50 | 1セッションに保持する条数（0 = このセッションの裁断をオフ） |
| ttl_hours | float | 168.0 | 全体保持期間（時間、0 = 永久にクリアしない） |
| self_echo | string | bot | 受信botエコー（`self.user_id == user_id`、OneBot `report-self-message`）の処理：`bot` = botとして記録し、`meta.self_echo`をマークする；`skip` = 記録しない；`user` = userとして記録する（旧行動） |

> 保持戦略のリスクと監査は[会話受信箱](../advanced/transcript.md)を参照してください；帰属フィールド（`sender` / `meta`）と送信所属（`meta.module`）は同ドキュメントを参照してください。

## イベント台帳設定（records）

```toml
[ErisPulse.records]
enabled = true
api = true
connection = true
events = true
meta_events = false
max_rows = 5000
ttl_hours = 72.0
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enabled | boolean | true | イベント台帳の総スイッチ（無効にするとAPI / 接続 / 受信イベントはすべてローカスしない） |
| api | boolean | true | アダプターAPI呼び出し記録（アクション / 状態 / 所要時間 / パラメータの要約） |
| connection | boolean | true | 接続状態記録（アダプターとBotの起動・終了、WebSocket接続の切断） |
| events | boolean | true | 受信非メッセージイベント記録（notice / requestなど；メッセージ本文は受信箱） |
| meta_events | boolean | false | metaハートビートイベントのアーカイブ（量が大きい、デフォルトでオフ） |
| max_rows | int | 5000 | 全表に保持する行数上限（最新を保持；0 = 行数で裁断しない） |
| ttl_hours | float | 72.0 | 全体の有効期間（時間、0 = 永久に期限切れしない） |

> テーブル構造、脱敏契約、およびパネルのタイムライン連携は[イベント台帳](../advanced/records.md)を参照してください。

## 国際化設定

```toml
[ErisPulse.i18n]
language = "auto"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| language | string | auto | フレームワーク内臓テキストの表示言語。`auto`に設定するとシステム言語を自動検出する、または具体的なコードに設定する：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## モジュール設定

各モジュールは設定ファイル内で独自の設定を定義できます：

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

モジュール内で設定を読み取り、書き込みます：

```python
from ErisPulse import sdk

# 設定を読み取る
config = sdk.config.getConfig("MyModule", {})
api_url = config.get("api_url", "https://default.api.com")

# 実行時に設定を書き込む（遅延保存）
sdk.config.setConfig("MyModule.timeout", 60)

# ファイルに即時保存
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` はデフォルトで遅延保存（約5秒ごとに一括保存）され、`immediate=True` で即時永続化されます。設定変更は `config.set` ライフサイクルイベントをトリガーします。

## スコープ設定（scope）

> [!NOTE]
> 本機能は ErisPulse **2.8.0+** が必要です。

スコープは「**どの範囲で有効か**」を宣言します——あるプラットフォーム / Bot / セッションでどのモジュールが有効か（① モジュール次元）、あるユーザー / グループ / Bot / アダプターのイベントを受信するか（② アイデンティティ次元）、モジュールがどの出力呼び出しを実行できるか（③ 出力次元）：

```toml
[ErisPulse.scope]
default_allow = true        # グローバルデフォルト（false = 严格模式下隐式拒绝；不影响出站维度）
cache_size = 1024           # LRUキャッシュサイズ

# ① モジュール次元（優先度：セッション > Bot > プラットフォーム；条目は精确 / glob / re: 正则）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子级绑定写 merge = true 时与低优先级逐条目并集（默认整体覆盖）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② アイデンティティ次元（優先度：ユーザー > セッション > Bot > アダプター；各級は allow か deny のどちらかを書く）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 該プラットフォームのすべてのイベントを入口で破棄
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # ユーザー鍵は glob / re: 正则が使用可能
deny = ["u_bad", "spam_*"]

# ③ 出力次元（デフォルトで全許可；ルールはインライン表、条目は精确 / glob / re: 正则が使用可能）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全ての送信を禁止
api = { allow = ["get_*"] }               # クエリ系の標準APIのみ許可
request = { deny = true }                 # 要求の処理を禁止
```

| 設定項目 | 型 | 说明 |
|---------|------|------|
| `scope.default_allow` | boolean | グローバルデフォルト：モジュール/アイデンティティがルールにヒットしない場合の許可/拒否（`true`） |
| `scope.cache_size` | integer | LRUキャッシュサイズ（デフォルト 1024） |
| `scope.platforms / bots / sessions` | table | ① モジュール3段階バインディング：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② アイデンティティ4段階バインディング：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ 出力ルール：`{allow=[...], deny=true|[...]}`（actionは send / api / request） |

> 詳細と実行時API（次元化 `sdk.scope.set_module()` / `set_identity()` / `set_action()`、判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`、および辞書式のデフォルト `get()` / `set()` / `delete()`）は[作用域（scope）](../advanced/scope.md)を参照してください。

## 統一イベント覆写設定（event.overrides）

統一覆写システム：**イベントタイプ**ごとに任意のモジュールハンドラの動作を覆写し、モジュールコードを変更せずに実現します。OneBot12標準タイプ（meta / message / notice / request）と拡張タイプ（command）それぞれに覆写可能なパラメータがあります：

```toml
[ErisPulse.event.overrides]

# message：テキストトリガ条件（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta：detail_typeホワイトリスト（条目は精确 / glob / re: 正则が使用可能）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（拡張タイプ）：実装パラメータの覆写（ユーザーが優先；無効化はacl denyで実現）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 覆写してフレームワークマスターのみに（falseで開発者のマスターリミットを開放）
hidden = true               # ヘルプリストで非表示
aliases = ["rs"]            # 生效别名

# acl（command専用）：コマンドのユーザー白黒リスト（コマンド名はglob / re: 正则が使用可能、精确キーが優先）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]  # ユーザー識別子 "platform:user_id"
deny = ["onebot11:u_bad"]

# ACLデフォルト：aclが設定されていないコマンドは許可（true）/ 严格拒否（false）
acl_default_allow = true
```

| 設定項目 | 型 | 说明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | テキスト条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | モジュールレベルのパラメータ覆写（`hidden = true` 等のスカラー） |
| `event.overrides.command.<module>.<command>` | table | コマンドレベルの覆写（コマンドレベルが優先） |
| `event.overrides.acl.<command名>` | table | ユーザー白黒リスト：`{allow=[...], deny=[...]}` |
| `event.overrides.acl_default_allow` | boolean | ACLデフォルト：aclが設定されていないコマンドは許可（`true`）/ 严格拒否（`false`） |

> 実行時API（`from ErisPulse.Core.Event import overrides`の後、タイプごとのサブネームスペースで`overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()`などを呼び出す、または`sdk.Event.overrides`でアクセス）は[イベント処理入門 · イベント覆写](../getting-started/event-handling.md#イベント覆写不改模块代码覆写任意イベントタイプの動作)を参照してください。

## 次に

- **L1の道筋に従って**：次のドキュメント [例外捕捉](../advanced/errors.md) を読んで、フレームワークをクラッシュさせないエラーハンドリングの書き方を学ぶ
- **TOMLを手で書きたくない**：`epsdk config` で宣言的な設定項目をインタラクティブに記入する、[CLIコマンドリファレンス · config](cli-reference.md#config)を参照
- **設定ファイルを変更したくない**：環境変数で設定項目を上書きし、[デプロイガイド](deployment.md)のDockerの使い方を合わせる