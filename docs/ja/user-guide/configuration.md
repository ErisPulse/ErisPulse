# 設定ファイルの説明

> [!NOTE]
> **L1コア必読**——ホーム画面の「読む道筋」にある5つのコアドキュメントの1つ、モジュール開発に必須。

> このドキュメントでは、フレームワーク自身の設定ファイル `config/config.toml` について説明します：各設定セクションが何を管理するか、どの設定がホットリロードをサポートするか、環境変数でどのように上書きするか。サードパーティのモジュールの設定項目については、モジュール独自のドキュメントを参照してください。

ErisPulse は、プロジェクトの設定を管理するために TOML 形式の設定ファイル `config/config.toml` を使用します。

## 設定ファイルの位置

設定ファイルはプロジェクトのルートディレクトリの `config/` フォルダ内にあります：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 複数インスタンスの注意点とロックファイル

フレームワークが起動する際、プロジェクトのルートディレクトリの実行状態ディレクトリ **`.erispulse/`** 内に `config.lock` ロックファイルを作成し、プロセス終了まで保持します（複数のインスタンスが同じ設定ディレクトリを共有しているかを検出するため；2.10 以前は `config/` ディレクトリの `.erispulse_config.lock` がアップグレード後に最初の起動時に自動的に削除されます）。ログに「設定ファイルが他の ErisPulse インスタンスによって同時に使用されている可能性がある」という警告が表示された場合、**2 つ以上の ErisPulse プロセスが同じ設定ファイルを書き込んでいる**（典型的なシナリオ：複数のコンテナが同じホストマシンの `config/` ディレクトリをマウントしている）ことを意味します——並行書き込みは互いに上書きするため、各インスタンスに独立した設定ディレクトリを使用してください。

### 敏感な設定はデータベースに格納しない

設定ファイルにはトークン（token / API key）などの機密情報が含まれます：フレームワークの初期化と `epsdk init` は自動的に `config/` ディレクトリに `.gitignore` を生成します（内容は一行だけ `*` —— **ディレクトリ内のすべてのファイルをバージョン管理から除外し、除外対象のファイル自身も除外されます**）；既存の `.gitignore` は上書きされません。`.erispulse/` 実行状態ディレクトリ（インスタンスロック、CLI 実行状態ファイル）は同様にマシンのローカル状態に属し、プロジェクトテンプレートの `.gitignore` は既定で無視されています。

## 設定の読み込みエラー処理

フレームワークは `config.toml` を読み込む際に、3つのエラー状態を区別し、**操作可能な診断情報を出力**します。静かにデフォルト設定に回帰するのではなく、エラーを出力します。

| エラー状態 | トリガ条件 | フレームワークの動作 |
|---------|---------|---------|
| ファイルが存在しない | `config.toml` が存在しない | 正常な初期起動で、空の設定を使用する（警告は出さない） |
| TOML構文エラー | ファイルが存在するが形式が無効（例：引用符が欠けている、括弧が閉じられていない） | **行番号/列番号と原因**を出力し、**前回の有効な設定を保持して実行を継続する**（今回のファイルの変更は有効にならない） |
| 権限/その他のエラー | 読み込み権限がない、IOエラーなど | **明確な原因**を出力し、**前回の有効な設定を保持して実行を継続する** |

> **「前回の有効な設定」= デフォルト設定ではない**：ファイルが破損した場合、フレームワークは**今回の起動前の最後に解析成功した設定**（実行中にホットリロードでファイルを破損させた場合は旧値を保持）を使用し、すべての設定項目を出荷時のデフォルトにリセットするのではなく、故障処置時に「設定がリセットされた」と仮定しないでください。

たとえば、設定を `port = 8000`（引用符のない文字列）として誤って書いた場合、ログには次のような出力がされます：

```
[ERROR] [Config] 設定ファイル config/config.toml の構文エラー（第 3 行 第 1 列）: ...
[WARNING] [Config] 設定ファイルの読み込みに失敗しました。前回の有効な設定を使用して実行を継続します。今回のファイルの変更は有効になりません——修正後、再読み込みまたは再起動してください
```

これにより、**デフォルトの INFO レベル**で問題をすぐに特定でき、なぜ設定が有効にならないのかを混乱することなく理解できます。

> **実行中に設定ファイルを破損させた場合？** ロボットが実行中に `config.toml` を手動編集して構文エラーを導入した場合、フレームワークは次回の書き込み（設定のマージ）時に「設定ファイルが破損しました（構文エラー、第 X 行）、マージ書き込みができない——設定ファイルを修正して再起動してください」と出力します。混乱する「書き込みに失敗しました」ではなく、待機中の設定項目は保持され、失われることはありません。

## コメントの保持と最小限の書き込み

config.toml 内の**コメントとキーの順序は、フレームワークが書き込んだ後も完全に保持されます**：コード `setConfig()`、CLI 設定ガイドの保存、またはアダプター/モジュールの初期設定テンプレートの生成において、フレームワークは対象のキーのみを変更し、あなたが書いたコメントや整理された順序は消去や再配置されません（tomlclass の無損失 TOML エンジンに基づき、未変更の内容はバイト単位で保証され、ファイルの元の CRLF/LF 改行スタイルも変更されません）。

フレームワークは書き込み内容に制限を加えています：

- **フレームワークのデフォルト設定は自動的に書き込まれない**：`gc`、`scope`、`transcript` などの組み込みのデフォルト値はメモリ内に格納され、config.toml には明示的に設定されたキーのみが含まれ、最小限に保たれます。完全な設定項目はプロジェクト内の `config/config.full.example` を参照してください。必要に応じて config.toml にコピーして修正してください（未設定項目は一律組み込みのデフォルト値を使用し、動作は変わりません）
- **`config.full.example` は自動的に維持される**：`epsdk init` を実行したかどうかにかかわらず、フレームワークを起動するたびに（`epsdk run` / `main.py`）、`config/config.full.example` が存在しない場合、自動的に完全な設定参考を生成します。ファイルの先頭行はフレームワークが維持するマークです。生成器の内容が更新されたいずれの設定項目が追加されたり、新しいコンポーネントがインストールされたりした場合、起動時に再び更新されます。先頭行を削除または変更すると、手動で管理し、フレームワークは上書きしません
- **アダプタ/モジュールの設定テンプレート**：初期化時にコメント付きのテンプレートとしてファイルに書き込まれます（フィールドの説明がコメントとして記述されます）；`example` とマークされたフィールドはファイルに書き込まれず、`config.full.example` に記録され、参考としてのみ使用されます
- **宣言的なコメントの再読み込み**：設定ファイル内のコメントはドキュメントそのものです——`ep doctor` と設定検証のエラーメッセージは、ファイル中の該当フィールドのコメント原文を参照します（コメントを手動で変更しても、メッセージはファイルの現状に従います）、エラーメッセージが出た際に、ドキュメントを再度参照してフィールドの意味を確認する必要はありません

## 環境変数による上書き

フレームワークは `ErisPulse.*` 設定項目を**環境変数で上書き**することをサポートしています（Docker / コンテナ化 / CI 部署に適しています。`config.toml` を変更する必要はありません）。

命名規則：`ErisPulse.<セクション>.<キー>` のドット区切りパスをすべて大文字にし、`.` を `_` に置き換え、`ERISPULSE_` をプレフィックスに追加します：

| 設定項目 | 環境変数 | 例値 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

動作の説明：

- **優先度が最も高い**：環境変数は「設定ファイル」と「デフォルト値」を上書きし、元の値の型に応じて自動的に変換します（`bool` / `int` / `float` / カンマ区切りの `list` / 文字列）
- **永続化しない**：上書きは実行中にのみ有効で、`config.toml` には書き込まれません
- **ホットリロードをサポート**：実行中に環境変数を変更した後、設定監視のリロードと組み合わせて有効になります

```bash
# Docker 部署の例：config.toml を変更せず、ポートを直接上書き
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` などのフレームワーク設定は `get_server_config()` などの API で読み取られ、すべて環境変数の影響を受けます。

### モジュール設定の環境変数バインディング（2.9.0+）

モジュールの宣言式設定（`ConfigClass`）は、`field(metadata=...)` で `env` を宣言することでフィールドレベルの環境変数バインディングをサポートします：

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API キー",
        "env": "MYMODULE_API_KEY",   # 環境変数バインディング
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

動作の説明：

- **優先度**：環境変数 > `config.toml` > 宣言デフォルト値（設定ファイルのホットリロード後もこの優先度を維持）
- **型変換**：環境変数の値はフィールドの注釈に従って自動的に変換されます——`str` はそのまま、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）は自動的に変換され、`list` / `dict` は JSON パースされます；変換に失敗した場合はその上書きを無視して（設定ファイル / デフォルト値に戻り）警告を出力します
- **宣言1か所、どこでも有効**：設定の読み取り、ホットリロード、検証は同じパイプラインを使用します；設定パネルのスキーマには `env` 名が表示され、`config.toml` テンプレートのコメントにも利用可能な環境変数が表示されます（テンプレートには環境変数の実際の値は書き込まれず、漏洩を防ぎます）
- **完全に互換性がある**：`env` を宣言していないフィールドの動作は変化しません；フレームワークの設定パイプラインを経由せずに `ConfigClass` を直接インスタンス化した場合は環境変数の影響を受けません

```bash
# Docker 部署の例：config.toml を変更せず、モジュールのキーを直接注入
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **設定クラス vs モデルフィールドはどちらを使うか？** 設定クラスは「モジュールがどのように動作するか」（動作パラメータ、ホットリロード）を管理し、ORM の `Field()` は「ユーザーがどのようなデータを生成したか」（データベーステーブル、クエリ）を管理します。両者は同じ制約語彙と検証エンジンを使用します；対照表は [データモデル層 · どちらの宣言を使うか](../developer-guide/orm.md#どちらの宣言を使うか) を参照してください。

## 設定のホットリロード

2.7.0 以降、フレームワークは設定のホットリロードを**体系的にサポート**しています。外部から `config.toml` を変更した後（バックグラウンドの watcher が 5 秒ごとにチェック）、または `setConfig()` をコードで呼び出した後、各コンポーネントが自動的に応答します：

| コンポーネント | ホットリロードをサポートする設定 | 動作 |
|------|----------------|------|
| **ログ Logger** | `logger.level` / `log_files` / `log_dir`（セグメントパラメータを含む）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 変更検出付きで自動的に再適用されます |
| **コマンドシステム CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 次のメッセージで即座に有効になります |
| **アダプタの並行性** | `framework.handler_max_concurrency` | 失効したキャッシュシグナルを再作成します |
| **アクティブGC** | `framework.proactive_gc_*` | 設定変更で即座にGCタスクを再起動し、実行中の調整/無効化/再有効化がサポートされます |
| **イベントの重複排除/クロスアカウント** | `framework.event_dedupe` / `cross_account_policy` | 慣性キャッシュを無効化し、次のイベントで新値を再読み込みします |
| **セッションアカウントのバインド** | `framework.session_accounts` | 各イベントで即座に読み込み、変更は即座に有効になります |
| **メモリトレース** | `framework.memory_tracing` | 次のアクティブGCラウンドで有効になります（tracemallocは安全にフレーム数をリセットできません） |
| **スローログ/ストレージチューニング** | `framework.handler_slow_threshold` / `txn_begin_timeout` / `txn_commit_timeout` / `txn_slow_warn` / `sync_warn_cooldown` / `sync_in_async_bridge_wait` / `cross_receipt_window` | 各使用時に即座に読み込み、変更は即座に有効になります |
| **マスターシステム Master** | `master.users` | `is_master()` 検査で毎回即座に読み込み、再起動は不要です |
| **モジュール/アダプタの設定** | 各々の設定項目 | `on_config_update(old, new)` コールバックをトリガーします |

**再起動が必要な設定**（安全にホットスイッチできないため、変更時に「プロセスを再起動後に有効になります」という警告が出力されます）：

| 設定 | 原因 |
|------|------|
| `router.cors.*` / `router.security.*` | ミドルウェアはサービス起動時にFastAPIに書き込まれ、実行時に安全にホットスイッチできません |
| `storage.use_global_db` | SQLiteファイルハンドルは実行時に開かれているため、パスの切り替えは安全ではありません |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | PRAGMAを接続の確立時に適用：その後に新しい接続は新しい値を使用し、開かれた接続は設定の更新に従いません |

> **途中で編集保存に失敗した場合？** `config.toml` を編集する際に一時的な構文エラーが発生した場合、フレームワークは**前回の有効な設定を保持**し、診断ログを出力します。空の設定を各コンポーネントにブロードキャストして、`on_config_update` が空値を受け取ってデフォルトに戻らないようにします。

### ホットリロードの内部構造分解

「設定を変更した、各コンポーネントはどのように知るのか？」——背後には検出 → 再ロード → ブロードキャストのチェーンがあります：

```mermaid
flowchart TD
    A["外部から config.toml を編集"] --> B{"誰が最初に発見するか？"}
    B -->|"バックグラウンドの watcher スレッド<br/>5秒ごとにmtimeをチェック"| C["_check_file_change が変更を判定する"]
    B -->|"コードが設定を読み取るとき<br/>キャッシュが60秒以上経過している"| C
    C --> D["_load_config がTOMLを再解析する"]
    D --> E{"解析に成功するか？"}
    E -->|"いいえ（構文エラー）"| F["前回の有効な設定を保持する<br/>ブロードキャストはせず、診断ログを出力する"]
    E -->|"はい"| G["lifecycle.emit config.updated<br/>old_config / new_configを含む"]
    G --> H["各コンポーネントのリスナーが応答する<br/>（logger / scope / コマンド / GC ...）"]
```

**2つの検出経路**（どちらか1つで十分、両方で兜底）：

| 経路 | メカニズム | トリガタイミング |
|------|------|---------|
| バックグラウンド watcher | daemon スレッド `config-watcher` が **5秒** `wait` ループでファイル `mtime` をチェック | 外部がファイルを変更した後、最大5秒以内に |
| 慣性検出 | 任意の `getConfig()` 読取時、キャッシュが **60秒**以上経過している場合、ファイルをチェック | 次回の設定読取時 |

> **フレームワークは自分自身を誤って傷つけない**：`setConfig()` がファイルに書き込む際、自身が書き込んだ `mtime` を記録し、watcher がそれを除外して、**外部の編集**のみを変更とみなします。

**2つの設定変更イベント**：

| イベント | トリガ者 | データ | 典型的なシナリオ |
|------|--------|------|---------|
| `config.set` | コード / Dashboard が `setConfig()` を呼び出す | `{key, old_value, new_value}` | 単一キーの書き込み（テンプレート生成、状態記録、実行時設定変更） |
| `config.updated` | 外部編集後に watcher/慣性検出が捕捉 | `{old_config, new_config, config_file}` | 手動で `config.toml` を編集した場合 |

> `setConfig()` はデフォルトで **5秒遅延してファイルに書き込む**（複数の書き込みをバッチ処理）、`immediate=True` で即時書き込む。watcher が外部の変更を検出した後、メモリのキャッシュを更新するだけで、**外部の変更をファイルに書き戻すことはない**。

**自動応答側のリスト**（2つのイベントは通常両方をサブスクライブし、応答内容は一致する）：

| コンポーネント | 監視 | 応答 |
|------|------|------|
| Logger | `config.set` + `config.updated` | レベル/ファイル/ディレクトリセグメント/メモリ上限/フォーマット/除外レベルを再適用（変更検出付き、変更なしは動かない） |
| Scope | `config.updated` | スコープバインディングのキャッシュを再構築 |
| コマンドシステム | `config.updated` | プレフィックス/大文字/スペースプレフィックス/メンション所属（`must_at_bot`、`ignore_other_mentions`）解析パラメータを更新し、次のメッセージで有効 |
| アダプタの並行性 | `config.set` + `config.updated` | `handler_max_concurrency` の有効化でシグナルを再構築 |
| アクティブGC | `config.set` + `config.updated` | `proactive_gc_*` でGCバックグラウンドタスクを即時再起動 |
| アダプタ | `config.updated` にルーティング | 各アダプタの `on_config_update(old, new)` コールバック |
| モジュール | `config.updated` にルーティング | 各モジュールの `on_config_update(old, new)` コールバック |
| ストレージ | `config.updated` | `use_global_db` 変更は**警告のみ**（再起動が必要） |
| ルーティング | `config.updated` | `cors.*` / `security.*` 変更は**警告のみ**（再起動が必要） |

## 設定の読み取りと削除 API

### getAllConfig：全量設定スナップショット

外部から `_cache` を直接読み取るのを避ける（外部から読み取るプライベート属性はバージョン互換性の保護を受けない）：

```python
config = sdk.config.getAllConfig()     # 深いコピーのスナップショット、原地で変更してもフレームワークの状態は影響を受けない
config["ErisPulse"]["server"]["port"]
```

ビューの口径は `getConfig` と同じです：`setConfig` / `delete` による遅延書き込みも反映され、ファイルの内容と厳密に一致します。

### delConfig：設定キーの削除

`setConfig(key, None)` は空に設定するだけで、キーはファイルに残ります。`delConfig` はキーをファイルから**削除**します：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 遅延書き込み
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 即時書き込み
```

- 点区切りパスをサポート；キーが存在しない場合は `False` を返す
- 書き込みはコメント保持パスを使用し、ファイルの他の内容と順序は影響を受けない
- `config.set` イベントのブロードキャスト（`new_value=None`）を再利用する：アダプタ / モジュールの `on_config_update` などの既存のリスナーは変更なしで削除を感知できる

## 完全な設定例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users は2種類の書き方をサポートしています（どちらか1つを選択）：
#   全局マスター（すべてのプラットフォームに有効）：users = ["123456", "789012"]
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
# コンテナ / ファイルマウントがない場合は内包 PEM コンテンツ（ssl_certfile/keyfile パスより優先）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 監聴アドレス、0.0.0.0 はすべてのインターフェースを意味します |
| port | integer | 8000 | 監聴ポート番号 |
| auto_start | boolean | true | `sdk.init()` 時に自動的にルーティングサーバーを起動するかどうか。false に設定するとルーティングサーバーの起動をスキップ（純粋なイベント/無WebUIの状況） |
| ssl_certfile | string | 空 | SSL証明書ファイルのパス |
| ssl_keyfile | string | 空 | SSL秘密鍵ファイルのパス |
| ssl_cert | string | 空 | **内包 PEM 証明書コンテンツ**（パスではない）。ssl_key とペアで使用する場合、ssl_certfile/ssl_keyfile パスより優先し、フレームワークが SSL コンテキストを構築して即座に一時ファイルを削除します |
| ssl_key | string | 空 | **内包 PEM 秘密鍵コンテンツ**（パスではない）、上記と同じ意味 |

> **ポートの占有は致命的なエラーではない**：起動時に `port` が占有されていることを検出すると、ルーティングサーバーの起動をスキップして警告を出力しますが、**アダプタとモジュールは通常通り実行されます**（HTTP/WS/SSEルートとWebUIは利用できません）。ロボットは実行できるがWebUIが開かない場合のトラブルシューティングでは、ポートが占有されているか確認してください。

## マスターシステム設定

マスターシステムはフレームワークマスター（例：Bot管理者）アカウントを識別するために使用されます。`master.users` は3つの書き方をサポートしています：

```toml
[ErisPulse.master]
# 書き方1：グローバルマスター（すべてのプラットフォームに有効、以降に追加されるプラットフォームも含む）
users = ["123456", "789012"]

# 書き方2：プラットフォームごとにマスターを指定（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 書き方3：グローバル + プラットフォーム固有の共存——dict中の global キーがグローバルマスターバケツ
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| users | array / object | 空 | マスターIDリスト。list形式はすべてのプラットフォームに有効なグローバルマスター；dict形式はプラットフォームごとに指定（キーがプラットフォーム名、globalキーがグローバルマスターバケツ）、値は該当プラットフォームのマスターIDリスト |

> **新しいプラットフォームについて**：list形式とdict中のglobalバケツは「一度定義すればすべてのプラットフォームに有効」であり、以降に接続される新しいプラットフォームは再設定する必要がない；プラットフォーム固有の項目は、同名（含む前綴/通配宽容）のプラットフォームにのみ有効。`master.add(None, uid)` 永続化時はglobalバケツに書き込まれ、既存のプラットフォーム項目は影響を受けない。

コード中では `master.is_master(event)` または `master.is_master(platform, user_id)` でチェックし、毎回実行時に設定をリアルタイムで読み込む（ホットリロード対応、再起動不要）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("マスター、こんにちは")
```

### 判定チェーンと実行時追加

マスター判定チェーンは **設定マスター → 実行時記録 → providerチェーン** です：

```python
from ErisPulse.Core import master

master.is_master(event)                      # イベントから判定
master.is_master("yunhu", "123")             # 明示的に判定
master.add("yunhu", "123")                   # 実行時に追加（デフォルトは永続化；persist=False はメモリのみ）
master.remove("yunhu", "123")                # 削除（デフォルトは永続化）
master.list()                                # リスト化：{"global": [...], "<platform>": [...]}
```

### 自定义アイデンティティソース（provider）

設定に加えて、カスタムアイデンティティソースを登録できます：`fn(platform, user_id) -> bool`、
ビルトインアイデンティティソース（設定 + 実行時記録）が一致しない場合、順次試行し、任意のproviderが許可された場合、マスターと判定されます。
OneBot `report-self-message` などの外部アイデンティティ体系に適しています。

登録エントリ `master.provider` はデコレータ / 関数式の2種類の書き方ができ、
登録解除は登録された関数の `fn.unregister()` を通じて行います：

```python
from ErisPulse.Core import master

# 書き方1：デコレータ（常駐アイデンティティソース、推奨）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定義判定ロジック

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 不要になったら登録解除

# 書き方2：関数式（モジュールロード期に登録 / 卸載期に登録解除）
fn = master.provider(admin_provider)
fn.unregister()
```

> providerの例外はキャッチされ、スキップされ、アイデンティティ判定チェーンをブロックしません。
> インスタンスメソッドをバインドした場合は `unregister` が付与されず、登録/解除が対になる必要がある場合は**モジュールレベルの関数**を使用してください。

### ユーザー優先：マスターの有効範囲はユーザーが最終的に決定

コマンドの `master=True` は**開発者のデフォルト**です：ユーザーは
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
で絞り込むか、広げる（[イベントオーバーライド設定](#イベントオーバーライド設定eventoverrides)を参照、ユーザーの明示的な設定が有効）ことができます。

## ログ設定

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 明示的なログファイルリスト（log_dirと互換、優先度が高い）
log_dir = "logs"                  # ログ出力ディレクトリ（自動的にセグメントローテーション）
log_rotation = "size"         # セグメント方式: "size" / "date" / "none"
log_max_size_mb = 10          # sizeモードの単ファイル上限（MB）
log_backup_count = 5          # 保持する履歴ログファイル数
log_rotation_when = "midnight"  # dateモードのローテーション周期: S/M/H/D/midnight
memory_limit = 1000             # 単一モジュールのメモリログの条数上限（0 = メモリログのコピーを無効化）
total_memory_limit = 5000       # 全モジュールのメモリログの総条数上限（0 = 無制限）。超過した場合はローテーション戦略に従って最も古い記録を削除（最も条数の多いモジュールのキューから優先的に削除）、単一モジュールのmemory_limitと独立して有効）
exclude_levels = ["EVENT"]
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| level | string | INFO | ログレベル：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE は最低レベル、フレームワーク内部の詳細なデバッグ情報を出力） |
| format | string | rich | ログ出力フォーマット：`rich`（カラー、デフォルト）、`plain`（カラーなしの純文本、ログ収集/パイプライン重定向に適）、`json`（JSON形式、ELK等に適） |
| log_files | array | 空 | ログ出力ファイルリスト（明示的なパス、セグメントしない） |
| log_dir | string | "logs" | ログ出力ディレクトリ（自動的に作成）。設定すると `erispulse.log` に書き込み、`log_rotation` に従って自動的にセグメントされる。`log_files` と互換、`log_files` が優先 |
| log_rotation | string | size | セグメント方式：`size`（サイズで）、`date`（日付で）、`none`（セグメントしない） |
| log_max_size_mb | float | 10 | sizeモードの単ファイルサイズ上限（MB）、超過すると `.1`/`.2` などのバックアップにローテーションされる |
| log_backup_count | integer | 5 | 保持する履歴ログファイル数、超えた古いバックアップは自動的に削除される |
| log_rotation_when | string | midnight | dateモードのローテーション周期：`S`/`M`/`H`/`D`/`midnight`（デフォルトは毎日0時） |
| memory_limit | integer | 1000 | 単一モジュールのメモリに保存されるログの条数；`0` はメモリログのコピーを無効化（メモリに書き込まない、既存の記録は保持） |
| total_memory_limit | integer | 5000 | 全モジュールのメモリログの総条数上限；`0` は無制限。超過した場合はローテーション戦略に従って最も古い記録を削除（最も条数の多いモジュールのキューから優先的に削除）、単一モジュールの `memory_limit` と独立して有効） |
| exclude_levels | array | 空 | ログレベルを除外する。除外されたログレベルは**完全に破棄**される（メモリに書き込まない、ダッシュボードなどのサブスクライバーに送らない、出力しない、ファイルに書き込まない）。ホットリロードが可能 |

また、コードで動的に切り替えることもできます：

```python
from ErisPulse.Core import logger

# サイズでセグメント：1ファイル10MB、バックアップ5個
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 日付でセグメント：毎日0時にローテーション、バックアップ7個
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` およびセグメント関連の設定は ErisPulse **2.8.0+** が必要です。

> **プライバシー保護**：メッセージの送受信内容は **EVENT** レベル（数値 21）として記録されます。`exclude_levels = ["EVENT"]` に設定することで、バックエンド（例：ダッシュボードのログパネル）が各グループ/プライベートチャットのメッセージ内容を見ることができなくなり、他のログレベルには影響しません。

設定ファイル（ホットリロードが可能）だけでなく、実行時にコードで同等の機能を切り替えることもできます——`/privacy on|off` などの管理コマンドを作る際に設定を書く必要はありません：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 実行時にログレベルを除外（exclude_levels 設定と同じ意味）
logger.allow_level("EVENT")          # ログレベルを再開
logger.list_excluded_levels()        # 現在除外されているログレベルを確認
logger.set_format("json")            # JSON形式の出力に切り替える（format 設定キーと同じ効果）
```

> [!NOTE]
> `exclude_levels` この機能は ErisPulse **2.8.0+** が必要です。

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
| enable_lazy_loading | boolean | true | モジュールの遅延ロードを有効にするかどうか |
| uninit_timeout | integer | 30 | エレガントなシャットダウンの総タイムアウト時間（秒）、超過後強制終了。0 はタイムアウトを設定しない |
| strict_mode | integer | 0 | エンフォースメントモードのレベル、下記の「厳格モード」を参照 |
| handler_max_concurrency | integer | 64 | イベントハンドラの最大並行タスク数、大きくすると処理能力が向上するがメモリ使用量も増える |
| handler_queue_max_pending | integer | 4096 | イベントのピーク時のキューのバックプレッシャー：1プラットフォームの待機中のハンドラタスク数の上限、超過した場合、新しいイベントのハンドラタスクは直接破棄され、WARNING として記録される（破棄カウントはトラブルシューティングで確認可能）；`0` は制限しない |
| offline_bot_expiry | integer | 3600 | オフライン Bot 記録の自動期限切れ時間（秒）、0 は期限切れしない |
| plugins_dir | string / list | "plugins" | ローカルプラグインのディレクトリ（プロジェクトルートからの相対パス）；プラグインの追加/削除/変更はホットリロードの watcher が自動的に検出する |
| watch_ignore_dirs | list | 内部リスト | ホットリロードのファイル監視で無視するディレクトリ名（`.venv`/`.git`/`__pycache__` 等）；空のリストで**内部リスト全体を置換**し、`[]` はどのディレクトリも無視しない |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` がプラグインディレクトリをプラグインホットリロードの watcher に正確に処理させ、全量監視から除外するか |
| event_dedupe | boolean | true | イベントの冪等性の重複排除：同じイベントIDの重複投递（接続層の再送/ゲートウェイの再発）は1回のみ配信される |
| cross_account_policy | string | "off" | 跨アカウントの重複受理ポリシー：同じ物理メッセージが複数アカウントを通って到達した場合の処理——`off` は関連しない（イベントは通常通り配信される default）；`mark` はコピーに最上位の `multi_receipt` フィールドを注入して通常通り配信し、モジュールはそのフィールドを読み取って裁決する；`drop` はコピーを配信の入口で直接破棄（フレームワーク層の重複排除、モジュールは無感覚）。メンションのターゲットが受信アカウント自身（`user_id` / `account_id`）に一致するコピーは除外される（メンション優待）；ポリシーはホットリロードが可能で、即時有効になる |
| session_accounts | table | {} | セッションアカウントのバインド：`{"プラットフォーム名": {"セッションID": "アカウントbot_id"}}`、バインドされたセッションは唯一の所属アカウントに配信され、他のアカウントのコピーは破棄される（`cross_account_policy` とは独立して有効、設定即有効；メンション優待は保持）。セッションIDは前接の `group:123` 形式を推奨（同数値のプライベートチャットセッションを隔離）、裸のキー `123` は全セッションタイプにマッチする互換書き方；リアルタイムで設定を読み込み、ホットリロードが有効になる |
| memory_tracing | boolean | false | メモリトレース（tracemalloc）：有効にすると `/metrics` とメモリスナップショットに traced メモリと top 分配点が出力され、増加のしきい値は RSS を誤用しない；約 2 倍の分配パス CPU オーバーヘッド——デバッグ時は有効、通常は無効；ホットリロードで、次のアクティブ GC ラウンドで有効になる |
| handler_slow_threshold | number | 10 | スローログのしきい値（秒）：個々のイベントハンドラ / ライフサイクルフックの実行がこの時間以上かかれば WARNING として記録される（`wait_reply` 等の待機時間はカウントしない）、中断はしない；ホットリロードで有効になる |
| cross_receipt_window | number | 3 | 跨アカウントの重複受理判定のウィンドウ（秒）：同プラットフォーム + 同セッション + 同送信者 + 同内容がこの時間内に再び到達した場合（どの `self_id` を通っても）は、同一物理メッセージの重複受理と見なし、`cross_account_policy` が関連 / 破棄する；ホットリロードで有効になる |
| txn_begin_timeout | number | 30 | ストレージトランザクションの開始の兜底タイムアウト（秒）：この時間以上経過してもトランザクション接続や書き込みロックが取得できない場合は、取得した接続を解放して `StorageOperationError` を投げる（内層は SQLite の `busy_timeout`）；ホットリロードで有効になる |
| txn_commit_timeout | number | 30 | ストレージトランザクションのコミット / ロールバックの兜底タイムアウト（秒）：接続が半死（TCP が切断されていないが読み取りタイムアウトがない）の状態で commit が掛かっている場合の上限、超えたら `StorageOperationError` を投げて接続を解放する；ホットリロードで有効になる |
| txn_slow_warn | number | 3 | 長時間のトランザクション保持の警告しきい値（秒）：トランザクション保持時間がこの時間以上を超えると、警告を出力して開始位置を添付する、観測のみで中断しない；ホットリロードで有効になる |
| sync_warn_cooldown | number | 60 | 「ストレージ同期 API が非同期コンテキストで呼び出された」警告の集計ウィンドウ（秒）：呼び出し地点ごとに回数をカウントし、各ウィンドウで1件の集計を出力する（総回数と Top 呼び出し地点）；`framework.strict.sync_in_async = true` の場合は集計せず、`StrictModeError` を投げる；ホットリロードで有効になる |
| sync_in_async_bridge_wait | number | 10 | 非同期コンテキスで同期ストレージ API を呼び出した際のブリッジ待機の上限（秒）：超過したらブリッジタスクをキャンセルして `None` / `False` を返す（純同期スレッドは制限されない）；`0` は制限しない；ホットリロードで有効になる |

セッションアカウントバインドの例（推奨の前接キー形式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### インストール済みビルドのホットリロード設定（auto_reload）

ロード済みのモジュール/アダプターのソースビルドファイルを監視し、pip でアップグレードまたはファイルを変更した後に該当コンポーネントを自動的にリロードします。初期化後に `await sdk.enable_hot_reload()` を呼び出すこともできます（明示的にパラメータを渡して上書き；すでに実行中なら `False` を返す、`await sdk.disable_hot_reload()` を先に呼び出してから有効化することでパラメータを変更できます）。

```toml
[ErisPulse.framework.auto_reload]
enabled = false
interval = 2.0
allow = []
deny = []
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enabled | boolean | false | 初期化時に自動的にホットリロード監視を有効にする：`true` の場合、`init` は `interval` / `allow` / `deny` に従って有効になります |
| interval | number | 2.0 | チェック間隔（秒）、ローカルプラグイン面とビルド版面の両方に適用されます：mtime / size の高速スキャン、命中したときに sha256 を計算して確認します |
| allow | list | [] | 監視ホワイトリスト：コンポーネント名またはビルド版名、glob をサポートします；空の場合は `deny` を除くすべてのロード済みコンポーネント |
| deny | list | [] | 監視ブラックリスト：`allow` より優先、該当コンポーネント / ビルド版は監視されません |

- `entry-points` でインストールされたコンポーネント（ビルド版情報付き）のみを監視します；実行時に登録されたコンポーネントは監視対象外、ローカルプラグインディレクトリの変化は `plugins_dir` ファイル監視が担当します
- リロード失敗は署名スナップショットをロールバックしません——ファイルが再変更されたときに再試行されます、失敗は WARNING として記録されます
- チェックはローカルファイルのスキャンであり、ネットワークリクエストは発生しません；本節は初期化時に読み取られ、変更後は再起動が必要です

### アクティブGC設定

SDKの初期化後にアクティブGCバックグラウンドタスクを起動し、周期的にPython GCと内部リソースの回収（オフラインBotのクリーンアップなど）を行います。すべてのパラメータはホットリロードに対応し、変更時に即座にタスクを再起動します。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回収間隔（秒）、小数もサポートします。0 はアクティブGCを無効にします |
| proactive_gc_generation | integer | 0 | 常規ラウンドの回収世代（0/1/2、0..2 に制限されます）。注意 `gc.collect(2)` は全量回収に相当し、デフォルトは 0 で軽量に保ちます；深層回収は `proactive_gc_full_every` で周期的に実行されます |
| proactive_gc_full_every | integer | 20 | Nラウンドごとに全量回収を行う、0 は周期的全量回収を無効にします。全量回収は `proactive_gc_memory_growth_mb` のしきい値制約を受けます |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回収のメモリ増加しきい値（MB）：前回の全量回収後のメモリベースライン（優先 tracemalloc、次に RSS）と比較し、この値に達した場合に全量回収を実行します。0 はしきい値を設定しません |
| proactive_gc_idle_only | boolean | false | 有効にすると、イベントのピーク（未完了の pending handler がある）のラウンドでは Python GC をスキップし、GC とメッセージ処理の競合を回避します；内部リソース回収は影響を受けません |
| proactive_gc_gen0_min | integer | 500 | 常規ラウンドの回収をトリガーする gen0 ゴミの量の下限：`gc.get_count()[0]` がこの値より低い場合はスキップします（空のラウンドはほぼゼロオーバーヘッド）。0 は常に回収します |

> **2.7.1 変更**：デフォルト `proactive_gc_generation` は `2` から `0` に調整され、`proactive_gc_full_every` は `0` から `20` に調整されました。以前は `generation=2` は毎ラウンド最も重い全量回収を意味しました；新しいデフォルトは回収カバーを維持しつつ、空のラウンドのオーバーヘッドを大幅に削減しました。明示的に設定された旧値は文字通りの意味で動作します。

### 厳格モード

厳格モードは、モジュール/アダプターがロード段階で不正規または失敗した場合の処理戦略を制御します。現代のモジュール/アダプターはすべて対応する基底クラス（`BaseModule`/`BaseAdapter`）を継承する必要があります。基底クラスを継承していないコンポーネントはフレームワークのコンテキストシステムと兜底クリーンアップに影響し、リソースリークを引き起こす可能性があります。

> **2.5.2 変更**：デフォルトレベルは `1`（スキップ）から `0`（緩和）に調整され、新規ユーザーが初回使用時に遭遇するロードの問題を減らしました。基底クラスを継承していないコンポーネントは警告のみで、ロードされます。以前の動作を復元するには、`strict_mode = 1` を明示的に設定してください。

| レベル | 名称 | 行動 |
|------|------|------|
| 0 | 緩和（デフォルト） | 不正は警告のみ、基底クラスを継承していないコンポーネントもロードされます（旧コンポーネントの互換性） |
| 1 | 厳格-スキップ | 基底クラスを継承していないコンポーネントを拒否してスキップし、他の正常な起動 |
| 2 | 厳格-致命 | すべての不正を収集して統一的に報告し、起動チェックポイントで一括して停止します |

各レベルで、ロード/登録/初期化段階でエラーが発生したコンポーネントの自身のクラッシュは、すべてスキップされます。違いは以下の通りです：

- **0 → 1**：唯一の変化は「基底クラスを継承していない」が「ロードされる」から「スキップされる」になることです。
- **1 → 2**：すべての不正（基底クラスを継承していない、ロード失敗、登録失敗、初期化失敗など）が致命的になり、起動チェックポイントで一括して違反リストを出力して停止します。

#### 豁免リスト

一部のコンポーネントが一時的に移行できない場合（依存する旧モジュールなど）、これらのコンポーネントを豁免リストに追加し、リストに名前が含まれているコンポーネントは緩和モードで動作し、ロードを継続します：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> コンポーネントが厳格モードで拒否された場合、ログには再びロードする方法（豁免リストに追加するか、レベルを下げること）が明確に示されます。

#### CLIとの連動

`epsdk run` の起動前の自己検証（設定ファイルの解析性、コンポーネントの必須設定の完全性）はデフォルトで本設定に従います：0 でない場合、検証失敗は起動を拒否し、0 では警告を出して継続します。設定を変更せずに一時的に切り替えることもできます：`epsdk run --strict` は今回の自検証と厳格モードを同時に有効にします（レベルは下がらず、`ERISPULSE_FRAMEWORK_STRICT_MODE` 環境変数で実行プロセスに伝達）、`--no-strict` は今回の起動を一時的に緩和モードにし、警告のみにします。

## ストレージ設定

ストレージエンジンは3つの非同期バックエンドをサポートし、**APIは完全に一致し、設定は1つで切り替え可能**。SQLiteは内蔵されています；MySQL / PostgreSQLは2.13以降、独立した公式バックエンドパッケージで提供され、`ErisPulse[mysql]` / `ErisPulse[postgres]` extrasは互換性のためのエントリとして残されています：

| バックエンド | ドライバー | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱済み（内蔵） | 零設定、単一ファイル、WAL並行 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（または `pip install ErisPulse[mysql]`） | 既存のMySQLインフラストラクチャ、複数インスタンスで共有 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（または `pip install ErisPulse[postgres]`） | トランザクション能力が強く、高並行 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres" / 既にインストールされた外部ストレージバックエンド
use_global_db = false     # SQLiteに限る：パッケージ内グローバルデータベース data/config.dbを使用

[ErisPulse.storage.sqlite]     # backend = "sqlite" のみ有効
journal_mode = "WAL"           # ログモード：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # 同期レベル：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # 書き込みロックの上限（ミリ秒、PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" のみ有効（ErisPulse-Storage-MySQLのインストールが必要）
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" のみ有効（ErisPulse-Storage-Postgresのインストールが必要）
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

各バックエンドの設定項目はバックエンド自身が宣言し、未記述の項目はデフォルト値を使用します；接続パラメータの詳細は[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照してください。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| backend | string | sqlite | ストレージバックエンドの登録名：内蔵の `sqlite`；`mysql` / `postgres` は対応する独立パッケージをインストールすると使用可能；または既にインストールされた外部ストレージバックエンド。切り替えはコード変更なし；インストールされていないバックエンドを指定した場合は明確なエラーを出力し、静的に `sqlite` に回帰しない |
| use_global_db | boolean | false | SQLiteに限る：パッケージ内グローバルデータベースを使用するか、プロジェクト固有のデータベースを使用するか |
| storage.sqlite.journal_mode | string | WAL | SQLiteに限る：ログモード（大文字小文字は区別しない）、`WAL` は並行読み書きをサポート；その他の値とリスクは[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照 |
| storage.sqlite.synchronous_mode | string | NORMAL | SQLiteに限る：同期レベル（大文字小文字は区別しない）、`NORMAL` は速度と安全性のバランス |
| storage.sqlite.busy_timeout | int | 5000 | SQLiteに限る：書き込みロックの上限（ミリ秒、PRAGMA busy_timeout）；値を大きくすると書き込みロックの待機に忍耐力が増す、変更は再起動が必要 |
| storage.mysql.* | table | 上記参照 | MySQL接続パラメータ（host / port / user / password / database / charset / pool_min / pool_max）；ErisPulse-Storage-MySQLのインストールが必要 |
| storage.postgres.* | table | 上記参照 | PostgreSQL接続パラメータ（host / port / user / password / database / pool_min / pool_max）；ErisPulse-Storage-Postgresのインストールが必要 |

接続パラメータは環境変数で上書き可能（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 接続パラメータを変更した後はフレームワークの再起動が必要；接続プールの作成が即時失敗した場合は指数関数的に再試行する
> - MySQL / PostgreSQLを使用しているユーザーは2.13にアップグレードした後、対応する独立パッケージ（またはextras経由）をインストールする必要がある；設定値は変更しない
> - バックエンドを切り替える前に検証スクリプトで自検査を行う：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - トランザクション / ディアレクトの違い / 自定義バックエンドの完全な説明は[ストレージバックエンド](../advanced/storage-backends.md)を参照

## ファイルリソース設定（file）

OneBot12 ファイルモデル（`upload_file` / `get_file`）のフレームワークデフォルトバックエンド（`sdk.file`、内蔵の local バックエンド）：

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
cleanup_interval = 3600
inbound_pin = false
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enabled | boolean | true | フレームワークデフォルトファイルバックエンドの総スイッチ（false でファイルアクションはアダプタに透かす） |
| dir | string | config/files | 本地バックエンドのストレージディレクトリ（内容は sha256 で重複除去、プロジェクトルートからの相対パス） |
| quota_mb | int | 512 | ディレクトリの容量上限（MB、0 = 無制限；超過したものは最も使われていないファイルで淘汰） |
| max_file_mb | float | 64.0 | 単ファイルのサイズ上限（MB、0 = 無制限；超過したファイルは拒否、大容量/大メディアの一時的な配信で容量上限を満たすのを防ぐ） |
| ttl_hours | int | 168 | ファイルの有効期限（時間、最後のアクセスから算出；0 = 永久に期限切れしない、惰性クリーンアップ） |
| cleanup_interval | float | 3600.0 | バックグラウンドの定期クリーンアップ間隔（秒、0 = 定期クリーンアップを無効にする；惰性クリーンアップはファイル操作でトリガーされる） |
| inbound_pin | boolean | false | 入力メディアの到着をプリフェッチ（イベント構造時にバックグラウンドで解析してフレームワークファイルバックエンドに保存し、`ep:` file_id を発行する；デフォルトは無効、無効の場合は `event.get_files()` / `event.get_file()` で消費時に即時解析する） |

> - フレームワークが発行する `file_id` は `ep:<sha256>` 形式（同一内容は同一 id）；`ep:` 前綴の id はフレームワークが解析し、プラットフォームの原生 id はそれを生成したアダプタが解析する
> - ファイルアクションはまずアダプタに透かす；アダプタが `10002` を返すとフレームワークが兜底し、原生実装が成功すると透かす（能力宣言マークは不要）
> - 各項目の値はファイル操作のたびに読み取られ、ホットリロードで即時有効；`dir` 変更後は既存のファイルは設定の移行に従わない
> - アクション契約と返り値コードは [APIアクション標準 §3.5](../standards/api-action-spec.md) を参照

## Webサービスとルーティング設定

Webサーバーとルーティング（`[ErisPulse.server]` / `[ErisPulse.router]`）の完全な設定項目——host / port / auto_start / ssl、CORS とセキュリティヘッダー（`router.cors.*` / `router.security.*`、変更には再起動が必要）、インターフェース制限（`router.rate_limit.*`、`rate_limit_trust_proxy` で制限の鍵がプロキシヘッダーか対端アドレスかを決定し、リバースプロキシデプロイ時には確認が必要）——は[ルーティングシステム](../advanced/router.md)と[デプロイガイド](deployment.md)を参照してください。

## 会話設定

インタラクション待ち / 会話排他リースのパラメータ（`[ErisPulse.interaction]`、`checkpoint_ttl` で会話チェックポイントの有効期限）は[Conversation多段会話](../advanced/conversation.md)と[インタラクション会話システム](../advanced/interaction.md)を参照してください。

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
| case_sensitive | boolean | true | 大文字小文字を区別するかどうか（`/Help` と `/help` は異なるコマンドとして扱うか） |
| allow_space_prefix | boolean | false | スペースをプレフィックスとして許可するかどうか |
| must_at_bot | boolean | false | メッセージに@机器人が含まれている場合にのみコマンドをトリガーするかどうか（プライベートチャットは制限されない） |
| ignore_other_mentions | boolean | true | メッセージが@他のアカウントで始まっている場合、コマンドにマッチしない（最初のテキストセグメントの前のmentionセグメント）：`@实例B /help` は本实例にマッチしないが、`/ban @某人` はメンションをコマンドの引数として扱うメッセージには影響しない。判定に本アカウントは `self.user_id` と `self.account_id` の2つのアイデンティティを使用する；点名のセットは `user_id` を含むmentionセグメント（`@全体成员` などのブロードキャスト式のmentionは含まれない）のみを含み、点名されない、点名されたメッセージは通常通りマッチする；イベントに `self` フィールドが含まれていない（アダプタが生成していない）場合は判定を行わず、許可する；プライベートチャットは制限されない |

### メッセージ設定

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| ignore_self | boolean | true | 自分のメッセージを無視するかどうか |

> イベント重複排除は3層で、各層は異なる重複を処理します：`event_dedupe`（framework、同じイベントIDの重複投递）→ `ignore_self`（本節、自分のメッセージ）→ `cross_account_policy`（framework、複数アカウントの同群の内容のコピー）。各層の役割は[アダプタコアコンセプト](../developer-guide/adapters/core-concepts.md)を参照してください。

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
| enabled | boolean | true | 自動で入力/出力メッセージを記録するかどうか（無効にすると書き込みは停止し、履歴は照会可能） |
| max_per_session | int | 50 | 1セッションに保持する条数（0 = セッションの裁断を無効化） |
| ttl_hours | float | 168.0 | 全体の保持期間（時間、0 = 永久に削除しない） |
| self_echo | string | bot | 入力されたbotのエコー（`self.user_id == user_id`、OneBot `report-self-message`）の処理：`bot` = botとして記録し `meta.self_echo` をマークする；`skip` = 記録しない；`user` = userとして記録する（旧動作） |

> 保持戦略のリスクと監査は [会話受信箱](../advanced/transcript.md)を参照してください。帰属フィールド（`sender` / `meta`）と出力所属（`meta.module`）は同該ドキュメントを参照してください。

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
| enabled | boolean | true | イベント台帳の総スイッチ（無効にするとAPI / 接続 / 入力イベントはすべて書き込みしない） |
| api | boolean | true | アダプタAPIの呼び出し記録（アクション / 状態 / 処理時間 / パラメータの要約） |
| connection | boolean | true | 接続状態の記録（アダプタとBotの起動 / WebSocket接続の切断） |
| events | boolean | true | 入力された非メッセージイベントの記録（notice / requestなど；メッセージ本文は受信箱に） |
| meta_events | boolean | false | metaのハートビートイベントのアーカイブ（量が大きい、デフォルトは無効） |
| max_rows | int | 5000 | 全表に保持する行数の上限（最新のものに限る；0 = 行数で裁断しない） |
| ttl_hours | float | 72.0 | 全体の有効期限（時間、0 = 永久に期限切れしない） |

> テーブル構造、脱敏契約、およびパネルのタイムラインとの対接は [イベント台帳](../advanced/records.md)を参照してください。

## 国際化設定

```toml
[ErisPulse.i18n]
language = "auto"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| language | string | auto | フレームワークの内部テキストの表示言語。`auto` に設定するとシステム言語を自動検出する。具体的なコードも設定できる：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## モジュール設定

各モジュールは設定ファイルで独自の設定を定義できます：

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

# 即時ファイルに保存
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` はデフォルトで遅延書き込み（約5秒ごとに一括保存）し、`immediate=True` で即時永続化されます。設定変更は `config.set` ライフサイクルイベントをトリガーします。

## スコープ設定（scope）

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

スコープは「**どの範囲で有効か**」を宣言します——どのプラットフォーム / Bot / セッションでどのモジュールが有効か（① モジュール次元）、
どのユーザー / グループ / Bot / アダプターのイベントが受信されるか（② アイデンティティ次元）、
モジュールがどの出力呼び出しを行うか（③ 出力次元）：

```toml
[ErisPulse.scope]
default_allow = true        # グローバルデフォルト（false = 明示的な拒否、厳格モードには影響しない）
cache_size = 1024           # LRUキャッシュサイズ

# ① モジュール次元（優先度：セッション > Bot > プラットフォーム；エントリは正確 / glob / re: 正則）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子級バインディングは merge = true の場合、低優先度のエントリと逐条目マージ（デフォルトは全体上書き）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② アイデンティティ次元（優先度：ユーザー > セッション > Bot > アダプター；各レベルは allow または deny のどちらかを書く）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 該プラットフォームのすべてのイベントはエントリで破棄
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # ユーザーキーは glob / re: 正則をサポート
deny = ["u_bad", "spam_*"]

# ③ 出力次元（デフォルトは全許可；ルールはインラインテーブル、エントリは正確 / glob / re: 正則をサポート）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全ての送信を禁止
api = { allow = ["get_*"] }               # 検索系の標準APIのみ許可
request = { deny = true }                 # リクエストの処理を禁止
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `scope.default_allow` | boolean | グローバルデフォルト：モジュール/アイデンティティがルールに一致しない場合の許可/拒否（`true`） |
| `scope.cache_size` | integer | LRUキャッシュサイズ（デフォルト 1024） |
| `scope.platforms / bots / sessions` | table | ① モジュール3段階バインディング：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② アイデンティティ4段階バインディング：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ 出力ルール：`{allow=[...], deny=true|[...]}`（actionはsend / api / request） |

> 詳細と実行時API（次元化 `sdk.scope.set_module()` / `set_identity()` /
> `set_action()`、判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`、
> および辞書式のデフォルト `get()` / `set()` / `delete()`）は[スコープ（scope）](../advanced/scope.md)を参照してください。

## 統一イベントオーバーライド設定（event.overrides）

イベントタイプごとに任意のモジュールハンドラの動作を上書きする統一オーバーライドシステム、モジュールコードを変更せずに。OneBot12標準タイプ（meta / message / notice / request）と拡張タイプ（command）それぞれに独自の上書き可能なパラメータがあります：

```toml
[ErisPulse.event.overrides]

# message：テキストのトリガ条件（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta：detail_typeホワイトリスト（エントリは正確 / glob / re: 正則）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（拡張タイプ）：実装パラメータの上書き（ユーザーの優先）；無効化はacl denyを使う
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 仅框架主人（false则放开开发者的主人限制）
hidden = true               # 帮助列表中隐藏
aliases = ["rs"]            # 生效别名

# acl（command专属）：命令用户黑白名单（命令名与用户标识条目均支持精确 / glob / re: 正则）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # 用户标识 "platform:user_id"，glob 如 onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACL兜底：未配置ACL的命令放行（true）/ 严格拒绝（false）
acl_default_allow = true
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | テキスト条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | モジュールレベルパラメータの上書き（`hidden = true` 等のスカラ値） |
| `event.overrides.command.<module>.<command>` | table | コマンドレベルの上書き（コマンド名とユーザー識別条目はいずれも正確 / glob / re: 正則） |
| `event.overrides.acl.<command名>` | table | ユーザーのホワイト/ブラックリスト：`{allow=[...], deny=[...]}`（ユーザー識別条目は正確 / glob / `re:` 正則） |
| `event.overrides.acl_default_allow` | boolean | ACLのデフォルト：ACLが設定されていないコマンドを許可する（`true`）/ 严格に拒否する（`false`） |

> 実行時API（`from ErisPulse.Core.Event import overrides` 後、タイプごとのサブネームスペースで `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` などを呼び出す、または `sdk.Event.overrides` でアクセス）は [イベント処理入門 · イベントオーバーライド](../getting-started/event-handling.md#イベントオーバーライドモジュールコードを変更せずに任意のイベントタイプの動作を上書きする) を参照してください。

## 次に進む

- **L1の道を続ける**：次の [エラー処理](../advanced/errors.md)、フレームワークをクラッシュさせないエラー処理の書き方を学ぶ
- **TOMLを手書きしたくない**：`epsdk config` でインタラクティブな設定入力を行い、宣言的な設定項目を入力する、[CLIコマンドリファレンス · config](cli-reference.md#config) を参照
- **設定ファイルを変更したくない**：環境変数で設定項目を上書きし、[デプロイガイド](deployment.md)のDockerの使い方と組み合わせる