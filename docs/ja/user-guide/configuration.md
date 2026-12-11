# 設定ファイルの説明

> [!NOTE]
> **L1コア必読**——トップページ「読む道」の5つのコアドキュメントの1つ、モジュール開発に必須。

> 本ドキュメントでは、フレームワーク自体の設定ファイル `config/config.toml` について説明します：各設定セクションの役割、どの設定がホットリロードをサポートしているか、環境変数でどのように上書きできるか。サードパーティモジュールの設定項目については、それぞれのモジュールのドキュメントを参照してください。

ErisPulse は、プロジェクトの設定を管理するために TOML 形式の設定ファイル `config/config.toml` を使用します。

## 設定ファイルの位置

設定ファイルはプロジェクトルートの `config/` フォルダに配置されています：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 複数インスタンスの注意点とロックファイル

フレームワークが起動する際、プロジェクトルートの実行ステータスディレクトリ **`.erispulse/`** に `config.lock` ロックファイルを作成し、プロセス終了まで保持します（複数インスタンスが同じ設定ディレクトリを共有しているかを検出するため；2.10以前は `config/` ディレクトリの `.erispulse_config.lock` が、アップグレード後に最初の起動で自動的に削除されます）。ログに「設定ファイルが他の ErisPulse インスタンスによって同時に使用されている可能性がある」という警告が表示される場合、**2つ以上の ErisPulse プロセスが同じ設定ファイルを書き込んでいる**ことを意味します（典型的なシナリオ：複数のコンテナが同じホストマシンの `config/` ディレクトリをマウントしている）——並行書き込みは互いに上書きするため、各インスタンスには独立した設定ディレクトリを使用してください。

### 敏感な設定はバージョン管理に含めない

設定ファイルにはトークン（token / API key）などの機密情報が含まれます：フレームワークの初期化と `epsdk init` は自動的に `config/` ディレクトリに `.gitignore` を生成します（内容は一行だけ `*` —— **ディレクトリ内のすべてのファイルがバージョン管理に含められず、除外ファイル自身も除外対象になります**）；既存の `.gitignore` は上書きされません。`.erispulse/` 実行ステータスディレクトリ（インスタンスロック、CLI 実行ステータスファイル）もローカルマシンのステータスに属し、プロジェクトテンプレートの `.gitignore` は既定で除外されています。

## 設定読み込みエラー処理

フレームワークは `config.toml` を読み込む際に、3種類のエラー状態を区別し、**操作可能な診断情報を**出力します。静かにデフォルト設定に回帰するのではなく、警告を出力します。

| エラー状態 | 発生条件 | フレームワークの動作 |
|---------|---------|---------|
| ファイルが存在しない | `config.toml` が存在しない | 正常な初期起動、空の設定を使用（警告を出さない） |
| TOML構文エラー | ファイルが存在するが形式が無効（例：クォートが欠けている、括弧が閉じられていない） | 出力**行番号/列番号と原因**、**前回の有効な設定を保持して実行を継続**（今回のファイルの変更は有効にならない） |
| 権限/その他のエラー | 読み取り権限がない、IOエラーなど | 出力**明確な原因**、**前回の有効な設定を保持して実行を継続** |

> **注意「前回の有効な設定」≠ デフォルト設定**：ファイルが破損した場合、フレームワークは**今回の起動前の最後に解析された設定**（実行中にホットリロードでファイルを破損させた場合は旧値を使用）を使用し、すべての設定項目を出荷時のデフォルトにリセットするのではなく、設定がリセットされたと仮定しないでください。

たとえば、設定を `port = 8000`（クォートのない文字列）と誤って書いた場合、ログには次のような出力が表示されます：

```
[ERROR] [Config] 設定ファイル config/config.toml の構文エラー（第 3 行 第 1 列）: ...
[WARNING] [Config] 設定ファイルの読み取りに失敗しました。前回の有効な設定を用いて実行を継続し、今回のファイルの変更は有効にならない——修正後、再読み込みまたは再起動してください
```

このように、**デフォルトの INFO レベル**で問題をすぐに特定できます。設定が有効にならない理由に困惑することはありません。

> **実行中に設定ファイルを破損させた場合？** ロボットが実行中に `config.toml` を編集して構文エラーを導入した場合、フレームワークは次回の書き込み（設定のマージ）時に「設定ファイルが破損しました（構文エラー、第 X 行）、マージ書き込みができない——まず設定ファイルを修正して再起動してください」と出力します。代わりに「書き込みに失敗しました」という混乱するメッセージを出力することはありません。書き込まれる設定項目は保持され、失われることはありません。

## コメントの保持と最小限の書き込み

config.toml の**コメントとキーの順序は、フレームワークが書き込んだ後も完全に保持されます**：コード `setConfig()`、CLI 設定ガイドの保存、またはアダプタ/モジュールの最初の設定テンプレート生成において、フレームワークは対象のキーのみを変更し、ユーザーが書いたコメントや整理された順序は削除や再配置されません（tomlclass による無損失 TOML エンジンを使用しており、未触碰の内容はバイト単位で保証され、ファイルの元の CRLF/LF 行末スタイルも変更されません）。

フレームワークは書き込み内容を抑制します：

- **フレームワークのデフォルト設定は自動的に書き込まれません**：`gc`、`scope`、`transcript` などの組み込みデフォルト値はメモリ内にのみ保持され、config.toml にはユーザーが明示的に設定したキーのみが含まれ、最小限になります。完全な設定項目は、プロジェクト内の `config/config.full.example` を参照してください。必要に応じて config.toml にコピーして編集してください（未設定項目は一律組み込みデフォルト値を使用し、動作は変わりません）
- **`config.full.example` の自動維持**：`epsdk init` を実行したかどうかにかかわらず、フレームワークを起動する（`epsdk run` / `main.py`）と、`config/config.full.example` が欠落している場合、自動的に完全な設定参照が生成されます。ファイルの最初の行にはフレームワークが維持するマークが付いており、生成器の内容が更新された場合（新しい設定項目、新しいコンポーネントの追加など）、起動時に一度更新されます。最初の行を削除/変更すると、手動で管理に切り替わり、フレームワークは上書きしません
- **アダプタ/モジュールの設定テンプレート**：最初期に初期化する際、コメント付きのテンプレートが書き込まれます（フィールドの説明がコメントになります）；`example` というマークが付いているフィールドは書き込まれず、`config.full.example` に記録され、参照用に残ります
- **宣言式コメントの再読**：設定ファイル内のコメントはドキュメントそのものです——`ep doctor` と設定検証の失敗通知は、該当フィールドのファイル中のコメント原文を引用します（ユーザーがコメントを手動で変更した場合でも、通知はファイルの現状に従います）。エラー時にドキュメントを再確認してフィールドの意味を確認する必要はありません

## 環境変数による上書き

フレームワークは、環境変数を用いて `ErisPulse.*` 設定項目を**上書き**することをサポートしています（Docker / コンテナ化 / CI 部署に適しています。`config.toml` を変更する必要がありません）。

命名規則：点分パス `ErisPulse.<section>.<key>` をすべて大文字にし、`.` を `_` に置き換え、`ERISPULSE_` を前置します：

| 設定項目 | 環境変数 | 例値 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

動作説明：

- **優先度が最高**：環境変数は「設定ファイル」および「デフォルト値」を上書きし、元の値の型に応じて自動変換します（`bool` / `int` / `float` / カンマ区切りの `list` / 文字列）
- **永続化されない**：上書きは実行中のみ有効で、`config.toml` には書き込まれません
- **ホットリロードがサポート**：実行中に環境変数を変更した後、設定監視の再読み込みと組み合わせて有効になります

```bash
# Docker 部署の例：config.toml を変更せず、ポートを上書き
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` などのフレームワーク設定は `get_server_config()` などの API で読み取られ、環境変数の上書きの影響を受けます。

### モジュール設定の環境変数バインディング（2.9.0+）

モジュール自身の宣言式設定（`ConfigClass`）は、フィールドレベルの環境変数バインディングをサポートしています——`field(metadata=...)` で `env` を宣言します：

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API キー",
        "env": "MYMODULE_API_KEY",   # 環境変数バインディング
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

動作説明：

- **優先度**：環境変数 > `config.toml` > 宣言デフォルト値（設定ファイルのホットリロード後もこの優先度が維持されます）
- **型変換**：環境変数の値はフィールドの注釈に従って自動変換されます——`str` はそのまま、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）は自動変換、`list` / `dict` は JSON 解析されます；変換に失敗した場合は該当の上書きを無視し（設定ファイル / デフォルト値に回帰）、警告を出力します
- **宣言は1か所、どこでも有効**：設定の読み取り、ホットリロード、検証は同じパイプラインを使用します；設定パネルの Schema には `env` 名が表示され、`config.toml` テンプレートのコメントにも利用可能な環境変数が提示されます（テンプレートには環境変数の実際の値は書き込まれず、漏洩を防ぎます）
- **完全な互換性**：`env` を宣言していないフィールドは動作に影響しません；フレームワークの設定パイプラインを経ていない `ConfigClass` のインスタンス化は環境変数の影響を受けません

```bash
# Docker 部署の例：config.toml を変更せず、モジュールのキーを注入
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **設定クラス vs モデルフィールドはどちらを使うか？** 設定クラスは「モジュールがどのように動作するか」（動作パラメータ、ホットリロード）を管理し、ORM の `Field()` は「ユーザーがどのようなデータを生成したか」（データベーステーブル、クエリ）を管理します。両者は同一の制約語表と検証エンジンを使用します；対照表は
> [データモデル層 · どちらの宣言を使うか](../developer-guide/orm.md#どちらの宣言を使うか) を参照してください。

## 設定のホットリロード

2.7.0 以降、フレームワークは設定のホットリロードを**体系的にサポート**しました。外部から `config.toml` を変更した後（バックグラウンドの watcher が 5 秒ごとにチェック）、またはコードで `setConfig()` を呼び出した後、各コンポーネントは自動的に反応します：

| コンポーネント | ホットリロード対応の設定 | 動作 |
|------|----------------|------|
| **ログ Logger** | `logger.level` / `log_files` / `log_dir`（セグメントパラメータ含む）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 自動的に再適用（変更検出付き） |
| **コマンドシステム CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 次のメッセージで即効 |
| **アダプタの並行処理** | `framework.handler_max_concurrency` | キャッシュされたシグナルを無効化し、新しい値で再構築 |
| **アクティブ GC** | `framework.proactive_gc_*` | 設定の変更で即時 GC タスクを再起動し、実行時に調整/無効化/再有効化が可能 |
| **イベントの重複除去/クロスアカウント** | `framework.event_dedupe` / `cross_account_policy` | インチキキャッシュを無効化し、次のイベントで新しい値を再読み込み |
| **セッションアカウントのバインディング** | `framework.session_accounts` | 各イベントでリアルタイムに読み取り、変更で即時有効 |
| **メモリトレース** | `framework.memory_tracing` | 次のアクティブ GC ラウンドで有効（tracemalloc は安全にフレーム数をリセットできない） |
| **マスターシステム Master** | `master.users` | `is_master()` 検査で毎回リアルタイムに読み取り、再起動不要 |
| **モジュール/アダプタの設定** | 各自の設定項目 | `on_config_update(old, new)` コールバックをトリガー |

**再起動が必要な設定**（安全にホット切り替えできないため、変更時に「プロセスを再起動後に有効」という警告が出力されます）：

| 設定 | 理由 |
|------|------|
| `router.cors.*` / `router.security.*` | ミドルウェアが FastAPI の起動時に書き込まれ、実行時に安全にホット切り替えできない |
| `storage.use_global_db` | SQLite ファイルハンドルが実行時に開かれているため、パスの切り替えは安全ではない |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | PRAGMA で接続の確立時に適用されるため：新しい接続は新しい値で、開かれた接続は設定の更新に従わない |

> **途中で編集保存に失敗した場合？** `config.toml` を編集している途中で一時的な構文エラーが発生した場合、フレームワークは**前回の有効な設定を保持**し、診断ログを出力します。各コンポーネントに空の設定をブロードキャストすること（`on_config_update` に空の値が渡され、デフォルトに戻る誤動作を防ぐ）はありません。

### ホットリロードの内部構造

「設定を変更した、各コンポーネントはどのように知るのか？」——背後には検出 → 再読み込み → ブロードキャストのチェーンがあります：

```mermaid
flowchart TD
    A["外部から config.toml を編集"] --> B{"誰が最初に気づくか？"}
    B -->|"バックグラウンドの watcher スレッド<br/>5 秒ごとに mtime をチェック"| C["_check_file_change で変更を判定"]
    B -->|"設定を読み取るとき<br/>キャッシュが 60 秒以上経過している"| C
    C --> D["_load_config で TOML を再解析"]
    D --> E{"解析に成功したか？"}
    E -->|"失敗（構文エラー）"| F["前回の有効な設定を保持<br/>ブロードキャストはせず、診断ログを出力"]
    E -->|"成功"| G["lifecycle.emit config.updated<br/>old_config / new_config を含む"]
    G --> H["各コンポーネントのリスナーが反応<br/>（logger / scope / コマンド / GC ...）"]
```

**2つの検出経路**（どちらか1つで十分、どちらもバックアップ）：

| 経路 | メカニズム | 発生タイミング |
|------|------|---------|
| バックグラウンドの watcher | daemon スレッド `config-watcher` が **5 秒**ごとに `wait` でファイルの `mtime` をチェック | 外部からファイルを変更した後、最大 5 秒以内に |
| イドラ検出 | `getConfig()` を読み取るとき、キャッシュが **60 秒**以上経過している場合はまずファイルをチェック | 次回の設定読み取り時 |

> **フレームワークは自分自身を誤って傷つけない**：`setConfig()` で書き込むときは「自分自身が書き込んだ mtime」を記録し、watcher はそれを除外して、**外部の編集**のみを変更とみなします。

**2種類の設定変更イベント**：

| イベント | トリガー者 | データ | 代表的なシナリオ |
|------|--------|------|---------|
| `config.set` | コード / Dashboard が `setConfig()` を呼び出す | `{key, old_value, new_value}` | 単一キーの書き込み（テンプレート生成、状態記録、実行時設定変更） |
| `config.updated` | 外部編集後、watcher/イドラ検出がキャッチ | `{old_config, new_config, config_file}` | 手動で `config.toml` を編集 |

> `setConfig()` はデフォルトで**遅延 5 秒でファイルに書き込む**（複数の書き込みをマージ）。`immediate=True` で即時書き込み。watcher が外部変更を検出してもファイルに書き戻すことはありません。

**自動応答側のリスト**（2種類のイベントは通常両方をサブスクライブし、応答内容は同じ）：

| コンポーネント | 監視 | 応答 |
|------|------|------|
| Logger | `config.set` + `config.updated` | レベル/ファイル/ディレクトリセグメント/メモリ上限/フォーマット/除外レベルを再適用（変更検出付き、変更がないと動かない） |
| Scope | `config.updated` | スコープバインディングのキャッシュを再構築 |
| コマンドシステム | `config.updated` | プレフィックス/大文字小文字/スペースプレフィックス/メンション所属（`must_at_bot`、`ignore_other_mentions`）の解析パラメータを更新し、次のメッセージで有効 |
| アダプタの並行処理 | `config.set` + `config.updated` | `handler_max_concurrency` がシグナルを無効化して再構築 |
| アクティブ GC | `config.set` + `config.updated` | `proactive_gc_*` で即時 GC バックグラウンドタスクを再起動 |
| アダプタ | `config.updated` にルーティング | 各アダプタの `on_config_update(old, new)` コールバック |
| モジュール | `config.updated` にルーティング | 各モジュールの `on_config_update(old, new)` コールバック |
| ストレージ | `config.updated` | `use_global_db` の変更は**警告のみ**（再起動が必要） |
| ルーター | `config.updated` | `cors.*` / `security.*` の変更は**警告のみ**（再起動が必要） |

## 設定の読み取りと削除 API

### getAllConfig：全量設定スナップショット

外部から直接私有 `_cache` を読み取るのを避ける（外部から私有属性を読み取るのはバージョン互換性の保護を受けない）：

```python
config = sdk.config.getAllConfig()     # 深いコピーのスナップショット、元の場所で変更してもフレームワークの状態に影響しない
config["ErisPulse"]["server"]["port"]
```

ビューの口径と `getConfig` は同じです：`setConfig` / `delete` による遅延書き込みも反映され、遅延書き込み後のファイル内容と厳密に一致します。

### delConfig：設定キーの削除

`setConfig(key, None)` は値を空にするだけで、キーはファイルに残ります。`delConfig` はキーをファイルから**削除**します：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 遅延書き込み
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 即時書き込み
```

- 点分パスをサポート。キーが存在しない場合は `False` を返す
- 書き込みはコメントを保持する経路を使用し、ファイルの他の内容と順序は影響を受けない
- `config.set` イベントのブロードキャストを再利用（`new_value=None`）：アダプタ / モジュールの
  `on_config_update` などの既存のリスナーは変更なしで削除を感知できる

## 完全な設定例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users は2種類の書式が使用可能（1つを選ぶ）：
#   全てのプラットフォームに適用されるグローバルマスター：users = ["123456", "789012"]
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
# コンテナ / ファイルがマウントされていない状況では、内包 PEM コンテンツを使用（ssl_certfile/ssl_keyfile パスより優先）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 監聴アドレス、0.0.0.0 はすべてのインターフェースを意味する |
| port | integer | 8000 | 監聴ポート番号 |
| auto_start | boolean | true | `sdk.init()` 時にルーティングサーバーを自動起動するかどうか。`false` に設定するとルーティングサーバーの起動をスキップする（純粋なイベント/無WebUIの状況） |
| ssl_certfile | string | 空 | SSL証明書ファイルのパス |
| ssl_keyfile | string | 空 | SSL秘密鍵ファイルのパス |
| ssl_cert | string | 空 | **内包 PEM 証明書コンテンツ**（パスではない）。`ssl_key` とペアで使用する場合、`ssl_certfile`/`ssl_keyfile` パスより優先する。フレームワークは一時的にファイルを落として SSL コンテキストを構築した後、即座に一時ファイルを削除する |
| ssl_key | string | 空 | **内包 PEM 秘密鍵コンテンツ**（パスではない）、上記と同じ意味 |

> **ポートの占有は致命的なエラーではない**：起動時に `port` が占有されていることが検出された場合、フレームワークはルーティングサーバーの起動をスキップして警告を出力し、**アダプタとモジュールは通常通り実行される**（HTTP/WS/SSEルーターとWebUIは利用できない）。ロボットは動くがWebUIが開かない場合のトラブルシューティングでは、まずポートを確認してください。

## マスターシステム設定

マスターシステムは「フレームワークマスター」アカウント（例：Bot管理者）を識別するのに使用されます。`master.users` は3つの書式をサポートしています：

```toml
[ErisPulse.master]
# 書式1：全プラットフォームに適用されるグローバルマスター（新しく追加されたプラットフォームも含む）
users = ["123456", "789012"]

# 書式2：プラットフォームごとにマスターを指定（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 書式3：グローバルマスターとプラットフォーム専用マスターを共存させる——dict中の global キーがグローバルマスターバケツ
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| users | array / object | 空 | マスターアカウントリスト。`list` 形式は全プラットフォームに適用されるグローバルマスター；`dict` 形式はプラットフォームごとに指定（キーがプラットフォーム名、`global` キーがグローバルマスターバケツ）、値はそのプラットフォームのマスターアカウントリスト |

> **新プラットフォームについて**：`list` 形式と `dict` 中の `global` バケツは「定義一次、全プラットフォームに適用される」ため、後で新プラットフォームを接続する際に再設定する必要はありません。プラットフォーム専用の条目は、同名（含みワイルドカード寛容マッチ）のプラットフォームにのみ適用されます。`master.add(None, uid)` は永続化時に `global` バケツに書き込まれ、既存のプラットフォームの条目は影響を受けません。

コード中では `master.is_master(event)` または `master.is_master(platform, user_id)` でチェックし、毎回呼び出すたびにリアルタイムに設定を読み込みます（ホットリロードに対応、再起動不要）：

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
master.add("yunhu", "123")                   # 実行時に追加（デフォルトで永続化；persist=False はメモリのみ）
master.remove("yunhu", "123")                # 削除（デフォルトで永続化）
master.list()                                # 総合：{"global": [...], "<platform>": [...]}
```

### 自作アイデンティティソース（provider）

設定に加えて、自作アイデンティティソースを登録することもできます：`fn(platform, user_id) -> bool`、
組み込みアイデンティティソース（設定 + 実行時記録）がヒットしなかった場合に順次試行し、いずれかが許可すればマスターと判定します。
適切なアダプタ管理者インターフェース、データベースロールなど外部アイデンティティ体系に接続するのに適しています。

登録エントリ `master.provider` はデコレータ / 関数式の2種類の書き方をサポートし、
アンロードは登録された関数の `fn.unregister()` を通して統一されます：

```python
from ErisPulse.Core import master

# 書式1：デコレータ（常駐アイデンティティソース、推奨）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自作判定ロジック

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 使用しなくなった場合にアンロード

# 書式2：関数式（モジュールロード時登録 / アンロード時アンロード）
fn = master.provider(admin_provider)
fn.unregister()
```

> provider の例外はキャッチされ、スキップされ、アイデンティティ判定チェーンをブロックしません。
> インスタンスメソッドをバインドして `unregister` を登録できないため、登録/アンロードをペアにする必要がある場合は**モジュールレベルの関数**を使用してください。

### ユーザー優先：マスターの有効範囲はユーザーが最終決定

コマンドの `master=True` は**開発者のデフォルト**です：ユーザーは
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
を上書きして絞り込むか、広げる（[統一イベントオーバーライド設定](#統一イベントオーバーライド設定eventoverrides)）ことができます。ユーザーの明示的な設定が有効になります。

## ログ設定

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 明示的なログファイルリスト（log_dir と互換性あり、優先度が高くなる）
log_dir = "logs"                  # ログ出力ディレクトリ（自動的に作成）。設定すると自動的に erispulse.log に分段され、log_rotation に従って自動的に分段される；log_files と互換性あり、log_files が優先）
log_rotation = "size"         # 分段方式: "size" / "date" / "none"
log_max_size_mb = 10          # size 方式で単ファイルの上限（MB）
log_backup_count = 5          # 保持する履歴ログファイル数
log_rotation_when = "midnight"  # date 方式で分段周期: S/M/H/D/midnight（デフォルトは毎日0時）
memory_limit = 1000             # 単一モジュールのメモリログの条数上限（0 = メモリログのコピーを無効化）
total_memory_limit = 5000       # 全てのモジュールのメモリログの総条数上限（0 = 制限なし）。超えた場合、最も古い記録を淘汰（削除されるのは最も条数が多いモジュールのキューから優先的に削除）、単一モジュールの memory_limit とは独立して有効）
exclude_levels = ["EVENT"]
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| level | string | INFO | ログレベル：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE が最低レベル、フレームワーク内部の詳細なデバッグ情報を出力） |
| format | string | rich | ログ出力フォーマット：`rich`（カラー、デフォルト）、`plain`（カラーなしの純文本、ログ収集/パイプ重定向に適している）、`json`（JSON形式、ELKなどに適している） |
| log_files | array | 空 | ログ出力ファイルのリスト（明示的なパス、セグメントされない） |
| log_dir | string | "logs" | ログ出力ディレクトリ（自動的に作成）。設定すると `erispulse.log` に書き込まれ、`log_rotation` に従って自動的にセグメントされる；`log_files` と互換性があり、`log_files` が優先される） |
| log_rotation | string | size | 分段方式：`size`（サイズで）、`date`（日付で）、`none`（セグメントしない） |
| log_max_size_mb | float | 10 | size 方式で単ファイルのサイズ上限（MB）、超えると `.1`/.2` にバックアップされる |
| log_backup_count | integer | 5 | 保持する履歴ログファイル数、古いファイルは自動的に削除される |
| log_rotation_when | string | midnight | date 方式で分段周期：`S`/`M`/`H`/`D`/`midnight`（デフォルトは毎日0時） |
| memory_limit | integer | 1000 | 単一モジュールのメモリに保存されるログの条数；`0` はメモリログのコピーを無効化（メモリに書き込まれない、既存の記録は保持される） |
| total_memory_limit | integer | 5000 | 全てのモジュールのメモリログの総条数上限；`0` は制限なし。超えた場合、最も古い記録を淘汰（最も条数が多いモジュールのキューから優先的に削除）、単一モジュールの `memory_limit` とは独立して有効） |
| exclude_levels | array | 空 | ログレベルを除外する。除外されたログレベルは**完全に破棄**（メモリに書き込まれず、ダッシュボードなどのサブスクライバーに送信されず、印刷されず、ファイルに書き込まれない）。ホットリロードが可能 |

また、コード内で動的に切り替えることも可能です：

```python
from ErisPulse.Core import logger

# サイズでセグメント：1ファイル 10MB、バックアップ 5 つ
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 日付でセグメント：毎日0時にローテーション、バックアップ 7 つ
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` およびセグメント関連の設定は ErisPulse **2.8.0+** が必要です。

> **プライバシー保護**：メッセージ送受信内容は **EVENT** レベル（数値 21）で記録されます。`exclude_levels = ["EVENT"]` に設定することで、バックエンド（例：ダッシュボードのログパネル）が各グループ/プライベートチャットのメッセージ内容を見ることができなくなり、他のログレベルには影響しません。

設定ファイル（ホットリロード対応）の他にも、実行時に同等の機能をコードで切り替えることもできます——`/privacy on|off` などの管理コマンドを作る際に、設定を書く必要はありません：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 実行時にログレベルを無効化（exclude_levels 設定と同じ意味）
logger.allow_level("EVENT")          # ログレベルを有効化
logger.list_excluded_levels()        # 現在無効化されているログレベルを表示
logger.set_format("json")            # JSON フォーマットで出力（format 設定キーと同じ効果）
```

> [!NOTE]
> `exclude_levels` のこの機能は ErisPulse **2.8.0+** が必要です。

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
| uninit_timeout | integer | 30 | エレガントシャットダウンの総タイムアウト時間（秒）、これを超えると強制終了。0 はタイムアウトを設けない |
| strict_mode | integer | 0 | エンフォースモードのレベル、以下「エンフォースモード」の説明を参照 |
| handler_max_concurrency | integer | 64 | イベントハンドラの最大並行タスク数、大きくすると処理能力は上がるがメモリ使用量も増える |
| handler_queue_max_pending | integer | 4096 | イベントのバースト時のキューのバックプレッシャー：各プラットフォームの待機中のハンドラタスク数の上限、これを超えると新しいイベントのハンドラタスクは直接破棄され、WARNING が出力される（破棄件数はトラブルシューティングで確認可能）；0 は制限しない |
| offline_bot_expiry | integer | 3600 | オフラインボットの記録の自動期限切れ時間（秒）、0 は期限切れしない |
| plugins_dir | string / list | "plugins" | ローカルプラグインのディレクトリ（プロジェクトルートからの相対パス）；プラグインの追加/削除/変更はホットリロードの watcher によって自動的に検出される |
| watch_ignore_dirs | list | 内部のリスト | ホットリロードのファイル監視で無視するディレクトリ名（`.venv`/`.git`/`__pycache__` など）；空のリストは**内部のリストを全体的に上書き**し、`[]` はどのディレクトリも無視しない |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` がプラグインのディレクトリをプラグインのホットリロードの watcher に正確に処理させ、全量監視から除外するかどうか |
| event_dedupe | boolean | true | イベントの冪等性の重複除去：同じイベント ID の重複投递（接続層の再送/ゲートウェイの再発）は一度だけ配信される |
| cross_account_policy | string | "off" | 跨アカウントの重複受付ポリシー：同じ物理メッセージが複数のアカウントによって順次到達した場合の処理——`off` は無関係（イベントは通常通り配信される、デフォルト）；`mark` は副産物に上位の `multi_receipt` フィールドを注入して通常通り配信し、モジュールはそのフィールドを読んで裁決する；`drop` は副産物を配信の入口で直接破棄（フレームワーク層で重複除去、モジュールは無感覚）。メンションのターゲットが受信アカウント自身（`user_id` / `account_id`）の場合は対象外（メンション優先）；ポリシーはホットリロードが可能で、即時有効 |
| session_accounts | table | {} | セッションアカウントのバインディング：`{"プラットフォーム名": {"セッションID": "アカウントbot_id"}}`、バインディングされたセッションは所属アカウントにのみ配信され、他のアカウントの副産物は破棄される（`cross_account_policy` とは別に有効、設定即有効；メンション優先は保持）。セッションIDは推奨のプレフィックス `"group:123"` 形式（同数値のプライベートチャットセッションを分離）、裸のキー `"123"` はすべてのセッションタイプにマッチする互換書き方；リアルタイムに設定を読み取り、ホットリロードで有効 |
| memory_tracing | boolean | false | メモリトレース（tracemalloc）：有効にすると `/metrics` とメモリスナップショットに tracemalloc によるメモリと top 分配ポイントが出力され、RSS の増加閾値が誤用されなくなる；約 2 倍の割り込みパス CPU 運用コスト——トラブルシューティング時に有効にし、通常は無効に；ホットリロードで、次のアクティブ GC ラウンドで有効になる |

セッションアカウントバインディングの例（推奨のプレフィックスキー形式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### アクティブ GC 設定

SDK の初期化後にアクティブ GC バックグラウンドタスクを起動し、定期的に Python の GC と内部リソースの回収（オフライン Bot のクリーンアップなど）を行います。すべてのパラメータはホットリロードに対応し、変更時にタスクを即時再起動します。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回収間隔（秒）、小数もサポート。0 はアクティブ GC を無効化 |
| proactive_gc_generation | integer | 0 | 通常のラウンド回収世代（0/1/2、0..2 に制限）。注意 `gc.collect(2)` は全量回収に相当し、デフォルトは 0 で軽量に保つ；深い回収は `proactive_gc_full_every` で周期的に実行される |
| proactive_gc_full_every | integer | 20 | N 回ごとに全量回収を行う、0 は周期的な全量回収を無効化。全量回収は `proactive_gc_memory_growth_mb` の閾値で制約される |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回収のメモリ増加閾値（MB）：前回の全量回収後のメモリベースライン（優先 tracemalloc、次に RSS）と比較し、この値に達した場合に全量回収を行う。0 は閾値を設けない |
| proactive_gc_idle_only | boolean | false | 開くと、イベントのバースト（未完了の pending handler がある）の時はこのラウンドは GC をスキップし、停止とメッセージ処理の競合を避ける；内部リソース回収は影響を受けない |
| proactive_gc_gen0_min | integer | 500 | 通常のラウンドで回収の gen0 ゴミ量の下限：`gc.get_count()[0]` がこの値より低い場合はスキップ（空回しラウンドはほぼゼロコスト）。0 は常に回収する |

> **2.7.1 変更**：デフォルト `proactive_gc_generation` は `2` から `0` に調整され、`proactive_gc_full_every` は `0` から `20` に調整されました。以前は `generation=2` は毎ラウンド最も重い全量回収を意味しました；新しいデフォルトは回収のカバレッジを維持しながら空回しコストを大幅に低減します。明示的に設定された旧値は文字通りの意味で動作します。

### エンフォースモード

エンフォースモードは、モジュール/アダプタがロード段階で不正または失敗した場合の処理戦略を制御します。現代のモジュール/アダプタは、`BaseModule`/`BaseAdapter` などの基底クラスを継承する必要があります。基底クラスを継承していないコンポーネントは、フレームワークのコンテキストシステムとバックアップクリーンアップに影響し、リソースリークを引き起こす可能性があります。

> **2.5.2 変更**：デフォルトレベルは `1`（スキップ）から `0`（緩和）に調整され、新規ユーザーが初めて使用する際に発生するロード問題を減らしました。基底クラスを継承していないコンポーネントは、警告として表示され、ロードされます。以前の動作を復元するには、`strict_mode = 1` を明示的に設定してください。

| レベル | 名称 | 動作 |
|------|------|------|
| 0 | 緩和（デフォルト） | 不正は警告のみ、基底クラスを継承していないコンポーネントもロードされます（旧コンポーネントの互換性） |
| 1 | エンフォース-スキップ | 基底クラスを継承していないコンポーネントを拒否してスキップし、他の正常に起動します |
| 2 | エンフォース-致命 | すべての不正を収集して統一的に報告し、起動を中止します |

各レベルで、「ロード/登録/初期化段階でエラーが発生した」コンポーネント自身のクラッシュは常にスキップされます。違いは：

- **0 → 1**：唯一の動作変化は「基底クラスを継承していない」が「ロードされる」から「スキップされる」になることです。
- **1 → 2**：すべての不正（基底クラスを継承していない、ロード失敗、登録失敗、初期化失敗など）が致命的になり、起動チェックポイントで一括して不正リストを出力して中止されます。

#### バッファー例外リスト

いくつかのコンポーネントが一時的に移行できない（依存する旧モジュールなど）場合、バッファー例外リストに追加することで、不正なコンポーネントも緩和モードでロードされます：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> コンポーネントがエンフォースモードで拒否された場合、ログには再びロードする方法（バッファー例外リストに追加するか、レベルを下げること）が明確に示されます。

#### CLI との連携

`epsdk run` の起動前の自己検査（設定ファイルの解析性、コンポーネントの必須設定の完全性）はデフォルトで本設定に従います：0 でない場合、検査失敗で起動を拒否します。0 では警告のみで継続します。また、設定を変更せずに一時的に切り替えることもできます：`epsdk run --strict` で今回の自検査とエンフォースレベルを同時に有効にします（レベルは下がらず、`ERISPULSE_FRAMEWORK_STRICT_MODE` 環境変数で実行プロセスに伝達されます）、`--no-strict` で一時的に緩和して警告のみにします。

## ストレージ設定

ストレージエンジンは3つの非同期バックエンドをサポートし、**APIは完全に一致し、設定は1つで切り替え可能**。SQLiteは内蔵されています。MySQL / PostgreSQLは2.13以降、独立した公式のバックエンドパックによって提供され、`ErisPulse[mysql]` / `ErisPulse[postgres]` extrasは互換性のエントリとして残されています：

| バックエンド | ドライバー | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱即用（内蔵） | 零設定、単ファイル、WAL並行 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（または `pip install ErisPulse[mysql]`） | 既存のMySQLインフラストラクチャ、多インスタンス共有 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（または `pip install ErisPulse[postgres]`） | トランザクション力が強く、高並行 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres" / 既にインストールされた外部ストレージバックエンド
use_global_db = false     # SQLiteのみ：パッケージ内グローバルデータベース data/config.dbを使用

[ErisPulse.storage.sqlite]     # backend = "sqlite" のみ有効
journal_mode = "WAL"           # ジャーナルモード：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # 同期レベル：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # 書き込みロックの待機上限（ミリ秒、PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" のみ有効（ErisPulse-Storage-MySQLをインストールする必要あり）
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" のみ有効（ErisPulse-Storage-Postgresをインストールする必要あり）
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

各バックエンドの設定項目はバックエンド自身が宣言し、設定されていない項目はデフォルト値を使用します。接続パラメータの詳細は[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照してください。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| backend | string | sqlite | ストレージバックエンドの登録名：内蔵 `sqlite`；`mysql` / `postgres` は対応する独立パックをインストール後に使用可能；または既にインストールされた外部ストレージバックエンド。切り替えはコード変更なし；未インストールのバックエンドを指定すると明確なエラーが発生し、静的に sqlite に降格しない |
| use_global_db | boolean | false | SQLiteのみ：プロジェクト固有のデータベースではなくパッケージ内グローバルデータベースを使用するか |
| storage.sqlite.journal_mode | string | WAL | SQLiteのみ：ジャーナルモード（大文字小文字を区別しない）、`WAL` は並行読み書きをサポート；その他の値とリスクは[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照 |
| storage.sqlite.synchronous_mode | string | NORMAL | SQLiteのみ：同期レベル（大文字小文字を区別しない）、`NORMAL` は速度と安全のバランスを取る |
| storage.sqlite.busy_timeout | int | 5000 | SQLiteのみ：書き込みロックの待機上限（ミリ秒、PRAGMA busy_timeout）；値を大きくすると書き込みロックの待ち忍耐を長くする、変更は再起動後に有効 |
| storage.mysql.* | table | 上記参照 | MySQL接続パラメータ（host / port / user / password / database / charset / pool_min / pool_max）；ErisPulse-Storage-MySQLのインストールが必要 |
| storage.postgres.* | table | 上記参照 | PostgreSQL接続パラメータ（host / port / user / password / database / pool_min / pool_max）；ErisPulse-Storage-Postgresのインストールが必要 |

接続パラメータは環境変数で上書きすることもできます（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 接続パラメータを変更した後はフレームワークの再起動が必要；接続プールの作成が即時失敗すると指数関数的に再試行する
> - MySQL / PostgreSQLを使用しているユーザーは2.13にアップグレードした後、対応する独立パック（またはextras経由でインストール）を追加する必要があり、設定値は変更なし
> - バックエンドを切り替える前に検証スクリプトで自検査する：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - トランザクション / ディアレクトの違い / 自定義バックエンドなど詳細な説明は[ストレージバックエンド](../advanced/storage-backends.md)を参照

## ファイルリソース設定（file）

OneBot12 ファイルモデル（`upload_file` / `get_file`）のフレームワークデフォルトバックエンド（`sdk.file`、内包 local バックエンド）：

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
inbound_pin = false
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enabled | boolean | true | フレームワークデフォルトファイルバックエンドの総スイッチ（false の場合ファイルアクションはアダプタに透かす） |
| dir | string | config/files | ローカルバックエンドのストレージディレクトリ（内容アドレス sha256 重複排除；プロジェクトルートからの相対パス） |
| quota_mb | int | 512 | ディレクトリの容量上限（MB、0 = 限界なし；超過したものは最も古いアクセスで淘汰） |
| max_file_mb | float | 64.0 | 単ファイルのサイズ上限（MB、0 = 限界なし；超過したファイルは保存を拒否し、大容量/大メディアが一瞬で配額を満たすのを防ぐ） |
| ttl_hours | int | 168 | ファイルの有効期限（時間、最後のアクセスから算出；0 = 永久に期限切れしない、惰性クリーンアップ） |
| inbound_pin | boolean | false | 入力メディアの事前取得（イベント構造時にバックグラウンドでメディアセグメントを解析し、フレームワークファイルバックエンドに保存し、`ep:` file_id を発行する；デフォルトでは無効、無効の場合は `event.get_files()` / `event.get_file()` で消費時に即時解析） |

> - フレームワークが発行する `file_id` は `ep:<sha256>` の形式（同じ内容は同じ id）；`ep:` 前綴の id はフレームワークが解析し、プラットフォームの元の id はそれを生成したアダプタが解析する
> - ファイルアクションはまずアダプタに透かす；アダプタが `10002` を返すとフレームワークがバックアップし、元の実装が成功した場合は照旧透かす（能力宣言マークは不要）
> - 各項の値はファイル操作のたびに読み取られ、ホットリロードで即時有効；`dir` 変更後、既存のファイルは設定の移行に従わない
> - アクション契約と返り値コードは [API アクション標準 §3.5](../standards/api-action-spec.md) を参照

## Web サービスとルーティング設定

Web サーバーとルーティング（`[ErisPulse.server]` / `[ErisPulse.router]`）の完全な設定項目——host / port / auto_start / ssl、CORS とセキュリティヘッダー（`router.cors.*` / `router.security.*`、変更には再起動が必要）、インターフェースのリクエスト制限（`router.rate_limit.*`、`rate_limit_trust_proxy` がリクエスト制限の鍵を代理ヘッダーか対向アドレスにするかを決定し、リバースプロキシのデプロイ時には必ず確認）——は [ルーティングシステム](../advanced/router.md) と [デプロイガイド](deployment.md) を参照してください。

## 交互会話設定

交互待機 / 会話の排他リースのパラメータ（`[ErisPulse.interaction]`、`checkpoint_ttl` は会話チェックポイントの有効期限）は [Conversation 多輪対話](../advanced/conversation.md) と [交互会話システム](../advanced/interaction.md) を参照してください。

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
| must_at_bot | boolean | false | コマンドを実行するには @ でメンションされる必要があるかどうか（プライベートチャットは制限なし） |
| ignore_other_mentions | boolean | true | メッセージが @ で他のアカウントで始まっている場合にコマンドに一致しないようにする、最初のテキストセグメント前のメンションセグメントだけを見る：`@instanceB /help` はこのインスタンスには一致しないが、`/ban @someone` という @ をコマンド引数として扱うメッセージは影響を受けない。判定はこのアカウントの `self.user_id` と `self.account_id` に基づく；メンション集合は `user_id` を持つメンションセグメントだけ（`@全体` などのブロードキャスト式は含まない）、メンションされない、このアカウントにメンションされたメッセージは照常一致する；イベントに `self` フィールドが含まれていない（アダプタが生成していない）場合、判定は行わず、照常許可する；プライベートチャットは制限なし） |

### メッセージ設定

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| ignore_self | boolean | true | ロボット自身のメッセージを無視するかどうか |

> イベント重複除去は3つの層で、各層が異なる重複を処理する：`event_dedupe`（framework、同じイベントIDの重複投递）→ `ignore_self`（このセクション、ロボット自身のメッセージ）→ `cross_account_policy`（framework、複数アカウントの内容重複）。各層の役割は [アダプタコアコンセプト](../developer-guide/adapters/core-concepts.md) を参照してください。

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
| enabled | boolean | true | 自動的に受信/送信メッセージを記録するかどうか（無効にすると書き込みは停止し、履歴は照会可能） |
| max_per_session | int | 50 | 1セッションに保持する条数（0 = このセッションの裁断を無効化） |
| ttl_hours | float | 168.0 | グローバル保持時間（時間、0 = 永久にクリーンアップしない） |
| self_echo | string | bot | 受信 bot エコー（`self.user_id == user_id`、OneBot `report-self-message` に相当）の処理：`bot` = botとして記録し `meta.self_echo` を付与；`skip` = 記録しない；`user` = userとして記録（旧行動） |

> 保持戦略のリスクと監査は [会話受信箱](../advanced/transcript.md) を参照してください。帰属フィールド（`sender` / `meta`）と送信所属（`meta.module`）は同該ドキュメントを参照してください。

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
| enabled | boolean | true | イベント台帳の総スイッチ（無効にすると API / 接続 / 受信イベントはすべてデータベースに記録しない） |
| api | boolean | true | アダプタ API 呼び出しの記録（アクション / 状態 / 処理時間 / パラメータの要約） |
| connection | boolean | true | 接続状態の記録（アダプタと Bot の起動/終了、WebSocket 接続の切断） |
| events | boolean | true | 受信非メッセージイベントの記録（notice / request など；メッセージ本文は受信箱に記録） |
| meta_events | boolean | false | meta ハートビートイベントのアーカイブ（量が大きい、デフォルトでは無効） |
| max_rows | int | 5000 | 全表に保持する行数の上限（最新の行を保持；0 = 行数による裁断をしない） |
| ttl_hours | float | 72.0 | グローバル保持時間（時間、0 = 永久に期限切れしない） |

> テーブル構造、脱敏契約、およびパネルのタイムラインとの対接は [イベント台帳](../advanced/records.md) を参照してください。

## 国際化設定

```toml
[ErisPulse.i18n]
language = "auto"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| language | string | auto | フレームワーク内蔵テキストの表示言語。`auto` に設定するとシステム言語を自動検出、具体的なコードに設定することもできる：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## モジュール設定

各モジュールは設定ファイルに独自の設定を定義できます：

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

モジュール内で設定を読み書きできます：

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

> `setConfig` はデフォルトで遅延保存（約5秒ごとに一括保存）されます。`immediate=True` を設定すると即時永続化されます。設定の変更は `config.set` ライフサイクルイベントをトリガーします。

## スコープ設定（scope）

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

スコープは「**どの範囲で有効か**」を宣言します——特定のプラットフォーム / Bot / セッションでどのモジュールが使えるか（① モジュール次元）、特定のユーザー / グループ / Bot / アダプタのイベントを受け取るか受け取らないか（② アイデンティティ次元）、モジュールがどの出力呼び出しを行うか（③ 出力次元）：

```toml
[ErisPulse.scope]
default_allow = true        # グローバルデフォルト（false = 严格的隐式拒绝；不影响出站维度）
cache_size = 1024           # LRU キャッシュサイズ

# ① モジュール次元（優先度：セッション > Bot > プラットフォーム；条目は精确 / glob / re: 正则）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子级绑定写 merge = true 时与低优先级逐条目并集（默认整体覆盖）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② アイデンティティ次元（優先度：ユーザー > セッション > Bot > アダプタ；各レベルは allow または deny のみを書く）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 該プラットフォームのすべてのイベントを入口で破棄
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # ユーザーキーは glob / re: 正则が使用可能
deny = ["u_bad", "spam_*"]

# ③ 出力次元（デフォルトでは全許可；ルールは内包表、条目は精确 / glob / re: 正则が使用可能）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全て禁止送信
api = { allow = ["get_*"] }               # クエリ系の標準APIのみ許可
request = { deny = true }                 # 要求の処理を禁止
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `scope.default_allow` | boolean | グローバルデフォルト：モジュール/アイデンティティがルールに適合しない場合の許可/拒否（`true`） |
| `scope.cache_size` | integer | LRU キャッシュサイズ（デフォルト 1024） |
| `scope.platforms / bots / sessions` | table | ① モジュール3段階バインディング：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② アイデンティティ4段階バインディング：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ 出力ルール：`{allow=[...], deny=true|[...]}`（action は send / api / request） |

> 詳細と実行時 API（次元化 `sdk.scope.set_module()` / `set_identity()` / `set_action()`、判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`、および辞書式デフォルト `get()` / `set()` / `delete()`）は [スコープ（scope）](../advanced/scope.md) を参照してください。

## 統一イベントオーバーライド設定（event.overrides）

統一オーバーライドシステム：イベントの**タイプ**ごとに任意のモジュールハンドラの動作をオーバーライドし、モジュールのコードを変更せずに実現します。OneBot12 標準タイプ（meta / message / notice / request）と拡張タイプ（command）それぞれに独自のオーバーライド可能なパラメータがあります：

```toml
[ErisPulse.event.overrides]

# message：テキストのトリガ条件（コード内の条件と AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta：detail_type のホワイトリスト（条目は精确 / glob / re: 正则が使用可能）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（拡張タイプ）：実装パラメータのオーバーライド（ユーザーが優先；無効化は acl deny で実現）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # フレームワークマスターに限定（false なら開発者のマスター制限を解除）
hidden = true               # ヘルプリストから非表示
aliases = ["rs"]            # 効果的なエイリアス

# acl（command専用）：コマンドのユーザーホワイトリスト/ブラックリスト（コマンド名は glob / re: 正则が使用可能、精确キーが優先）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]  # ユーザー識別子 "platform:user_id"
deny = ["onebot11:u_bad"]

# ACL デフォルト：acl が設定されていないコマンドは許可（true）/ 严格的拒否（false）
acl_default_allow = true
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | テキスト条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | モジュールレベルのパラメータオーバーライド（`hidden = true` などのスカラー） |
| `event.overrides.command.<module>.<command>` | table | コマンドレベルのオーバーライド（コマンドレベルが優先） |
| `event.overrides.acl.<command名>` | table | ユーザーホワイトリスト/ブラックリスト：`{allow=[...], deny=[...]}` |
| `event.overrides.acl_default_allow` | boolean | ACL デフォルト：acl が設定されていないコマンドは許可（`true`）/ 严格的拒否（`false`） |

> 実行時 API（`from ErisPulse.Core.Event import overrides` の後、タイプのサブネームスペースにアクセスして `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` などを呼び出す、または `sdk.Event.overrides` を介してアクセス）は [イベント処理入門 · イベントオーバーライド](../getting-started/event-handling.md#イベントオーバーライドコードを変更せずに任意のイベントタイプの動作をオーバーライド) を参照してください。

## 次に進む

- **L1 ルートに従って**：次の [例外処理](../advanced/errors.md) に進み、フレームワークをクラッシュさせないエラーハンドリングの書き方を学びます
- **手動で TOML を書きたくない**：`epsdk config` でインタラクティブな設定入力ガイドを使用して宣言的な設定項目を入力します。[CLI コマンドリファレンス · config](cli-reference.md#config) を参照してください
- **設定ファイルを変更したくない**：環境変数で設定項目を上書きし、[デプロイガイド](deployment.md) の Docker 用法と組み合わせて使用します