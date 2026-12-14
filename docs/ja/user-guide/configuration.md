# 設定ファイルの説明

> [!NOTE]
> **L1のコア必読**——ホーム画面の「読む経路」にある5つのコアドキュメントの1つで、モジュール開発に必須です。

> 本ドキュメントでは、フレームワーク自身の設定ファイル `config/config.toml` について説明します：各設定セクションが何を管理するか、どの設定がホットリロードをサポートするか、環境変数でどのように上書きできるか。サードパーティのモジュールの設定項目については、各モジュールのドキュメントを参照してください。

ErisPulseは、プロジェクトの設定を管理するためにTOML形式の設定ファイル `config/config.toml` を使用します。

## 設定ファイルの位置

設定ファイルはプロジェクトルートの `config/` フォルダ内にあります：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 複数インスタンスの注意点とロックファイル

フレームワークが起動する際、プロジェクトルートの実行状態ディレクトリ **`.erispulse/`** に `config.lock` ロックファイルを作成し、プロセスが終了するまで保持します（複数インスタンスが同じ設定ディレクトリを共有しているかを検出するため；2.10以前は `config/` ディレクトリの `.erispulse_config.lock` が、アップグレード後に初めて起動時に自動的に削除されます）。ログに「設定ファイルが他のErisPulseインスタンスによって同時に使用されている可能性がある」という警告が表示された場合、**2つ以上のErisPulseプロセスが同じ設定ファイルを書き込んでいる**（典型的なシナリオ：複数のコンテナが同じホストマシンの `config/` ディレクトリをマウントしている）ことを意味します——並行的な書き込みは互いに上書きするため、各インスタンスに独立した設定ディレクトリを使用してください。

### 敏感な設定はバージョン管理に含めない

設定ファイルにはトークン（token / API key）などの機密情報が含まれています：フレームワークの初期化と `epsdk init` は自動的に `config/` ディレクトリに `.gitignore`（内容は一行のみ `*`——**ディレクトリ内のすべてのファイルがバージョン管理に含まれず、除外ファイル自身も除外対象内**）を作成します；既存の `.gitignore` は上書きされません。`.erispulse/` 実行状態ディレクトリ（インスタンスロック、CLI実行状態ファイル）もマシンのローカル状態に属し、プロジェクトテンプレートの `.gitignore` は既定で除外されています。

## 設定のロードエラー処理

フレームワークは `config.toml` をロードする際に、3種類のエラー状態を区別し、**操作可能な診断情報を提供**します。エラーが発生してもデフォルト設定に静かに回帰するのではなく、警告を出力します。

| エラー状態 | 発生条件 | フレームワークの動作 |
|---------|---------|---------|
| ファイルが存在しない | `config.toml` が存在しない | 初回起動時の正常動作で、空の設定を静かに使用（警告は出さない） |
| TOML形式エラー | ファイルは存在するが形式が不正（例：クォートが抜けている、括弧が閉じていない） | **行番号/列番号と原因**を出力し、**前回有効な設定を保持して実行を継続**（今回のファイルの変更は有効にならない） |
| 権限/その他のエラー | 読み取り権限がない、IOエラーなど | **明確な原因**を出力し、**前回有効な設定を保持して実行を継続** |

> **「前回有効な設定」はデフォルト設定ではない**：ファイルが破損した場合、フレームワークは**今回の起動前の最後に解析された設定**（実行中にホットリロードでファイルを破損させた場合は旧値を使用）を再利用し、すべての設定項目を出荷時のデフォルトにリセットするのではなく、今回の起動前の最後に解析された設定を再利用する。故障対処時には「設定がリセットされた」と仮定しないでください。

たとえば、設定を `port = 8000`（クォートのない文字列）と誤って書いた場合、ログには次のような出力がされます：

```
[ERROR] [Config] 設定ファイル config/config.toml の構文エラー（第 3 行 第 1 列）: ...
[WARNING] [Config] 設定ファイルの読み取りに失敗しました。前回有効な設定を保持して実行を継続し、今回のファイルの変更は有効になりません——修正後、再読み込みまたは再起動してください。
```

これにより、**デフォルトのINFOレベル**で問題を即座に特定でき、なぜ設定の変更が有効にならないのか困惑することはありません。

> **実行中に設定ファイルを壊した場合？** ロボットが実行中に `config.toml` を手動編集して構文エラーを導入した場合、フレームワークは次回の書き込み（設定のマージ）時に「設定ファイルが壊れている（構文エラー、第 X 行）、マージ書き込みができない——まず設定ファイルを修正して再起動してください」と出力します。混乱を招く「書き込みに失敗」ではなく、待機中の設定項目は保持され、失われることはありません。

## コメントの保持と最小限のファイル書き込み

config.tomlの**コメントとキーの順序は、フレームワークの書き込み後に完全に保持されます**：コード `setConfig()`、CLI設定ガイドの保存、またはアダプター/モジュールの初期設定テンプレートの生成など、フレームワークは関連するキーのみを変更します。コメントや整理された順序は、削除や再配置されることはありません（tomlclassの無損TOMLエンジンに基づき、未触碰の内容はバイト単位で保全され、ファイルの元のCRLF/LF行末スタイルも変更されません）。

フレームワークはファイルへの書き込み内容を最小限に抑えています：

- **フレームワークのデフォルト設定は自動的に書き込まれない**：`gc`、`scope`、`transcript`などの組み込みデフォルト値はメモリ内に駐留し、config.tomlには明示的に設定されたキーのみが含まれ、最小限のファイルになります。完全な設定項目はプロジェクト内の `config/config.full.example` を参照し、必要に応じて config.toml にコピーして変更してください（設定されていない項目は一律組み込みのデフォルト値を使用し、動作は変わりません）
- **`config.full.example` の自動維持**：`epsdk init` を実行したかどうかに関わらず、フレームワークを起動するたびに（`epsdk run` / `main.py`）、`config/config.full.example` が欠落している場合、自動的に完全な設定参照が生成されます。ファイルの最初の行にはフレームワークが維持するマークが付いており、生成器の内容が更新された場合（新しい設定項目、または新しくインストールされたコンポーネント）、起動時に一度更新されます。最初の行を削除/変更すると、手動で管理するようになり、フレームワークは上書きしません
- **アダプター/モジュールの設定テンプレート**：初期化時にコメント付きのテンプレートをファイルに落とします（フィールドの説明がコメントとして記述されます）；`example` とマークされたフィールドはファイルに落とされず、設定の参照として `config.full.example` に記録されます
- **宣言的コメントの再読**：設定ファイルのコメントはドキュメントそのものである——`ep doctor` と設定検証の失敗メッセージは、該当フィールドのファイル内のコメントをそのまま引用します（コメントを手動で変更しても、メッセージはファイルの現状に従います）。エラー時にドキュメントを再確認する必要はありません

## 環境変数による上書き

フレームワークは `ErisPulse.*` 設定項目を**環境変数で上書き**することをサポートします（Docker / コンテナ化 / CI 部署に適しています。`config.toml` を変更する必要はありません）。

命名規則：`ErisPulse.<section>.<key>` のドット区切りパスを全大文字にし、`.` を `_` に置き換え、`ERISPULSE_` を前置します：

| 設定項目 | 環境変数 | 例値 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

動作説明：

- **優先度が最も高い**：環境変数は「設定ファイル」および「デフォルト値」を上書きし、元の値の型に応じて自動変換（`bool` / `int` / `float` / カンマ区切りの `list` / 文字列）
- **永続化されない**：上書きは実行中のみ有効で、`config.toml` には書き込まれない
- **ホットリロードがサポートされている**：実行中に環境変数を変更した後、設定監視のリロードと組み合わせて有効になります

```bash
# Docker 部署の例：config.toml を変更せず、ポートを上書きする
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` などのフレームワーク設定は `get_server_config()` などの API で読み取られ、すべて環境変数の影響を受けます。

### モジュール設定の環境変数バインディング（2.9.0+）

モジュール自身の宣言式設定（`ConfigClass`）は、`field(metadata=...)` で `env` を宣言することでフィールドレベルの環境変数バインディングが可能です：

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

- **優先度**：環境変数 > `config.toml` > 宣言時のデフォルト値（設定ファイルのホットリロード後もこの優先度を保持）
- **型変換**：環境変数の値はフィールドの注釈に応じて自動変換される——`str` はそのまま、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）は自動変換、`list` / `dict` はJSON解析に従う；変換に失敗した場合は、その上書きは無視され（設定ファイルまたはデフォルト値に戻り）、警告が出力される
- **宣言は1か所、どこでも有効**：設定の読み取り、ホットリロード、検証は同じパイプラインを使用する；設定パネルのSchemaは `env` 名をマークし、`config.toml` テンプレートのコメントも利用可能な環境変数を提示する（テンプレートには環境変数の実際の値は書き込まれず、漏洩を避ける）
- **完全に互換性がある**：`env` を宣言していないフィールドの動作は変わらない；フレームワークの設定パイプラインを経ない `ConfigClass` のインスタンス化は環境変数の影響を受けない

```bash
# Docker 部署の例：config.toml を変更せず、モジュールの秘密鍵を注入する
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **設定クラス vs モデルフィールド どちらを選ぶか？** 設定クラスは「モジュールがどのように動作するか」（動作パラメータ、ホットリロード）を管理し、ORM の `Field()` は「ユーザーがどのようなデータを生成したか」（データベーステーブル、クエリ）を管理する。両者は同一の制約語彙と検証エンジンを使用している。対照表は [データモデル層 · どちらの宣言を使うか](../developer-guide/orm.md#どちらの宣言を使うか) を参照してください。

## 設定のホットリロード

2.7.0以降、フレームワークは設定のホットリロードを**体系的にサポート**しています。外部から `config.toml` を変更した後（バックグラウンドの watcher が5秒ごとにチェック）、またはコードで `setConfig()` を呼び出した後、各コンポーネントが自動的に応答します：

| コンポーネント | ホットリロードがサポートされる設定 | 動作 |
|------|----------------|------|
| **ログ Logger** | `logger.level` / `log_files` / `log_dir`（セグメントパラメータ含む）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 変更検出付きで自動的に再適用 |
| **コマンドシステム CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 次のメッセージで即座に有効 |
| **アダプターの並列処理** | `framework.handler_max_concurrency` | キャッシュされたセマフォを無効化し、新しい値で再構築 |
| **プロアクティブ GC** | `framework.proactive_gc_*` | 設定の変更で即座にGCタスクを再起動し、実行時に調整/無効化/再有効化が可能 |
| **イベントの重複排除/クロスアカウント** | `framework.event_dedupe` / `cross_account_policy` | インチキキャッシュを無効化し、次のイベントで新しい値で再読 |
| **セッションアカウントのバインディング** | `framework.session_accounts` | 各イベントでリアルタイムに読み取り、変更で即座に有効 |
| **メモリトレース** | `framework.memory_tracing` | 次のプロアクティブGCで有効（tracemallocはフレーム数を安全にリセットできない） |
| **マスターシステム Master** | `master.users` | `is_master()` 検査で毎回リアルタイムに読み取り、再起動不要 |
| **モジュール/アダプターの設定** | 各自の設定項目 | `on_config_update(old, new)` コールバックをトリガー |

**再起動が必要な設定**（安全にホットスイッチできないため、変更時に「プロセスを再起動後に有効」という警告が出力される）：

| 設定 | 原因 |
|------|------|
| `router.cors.*` / `router.security.*` | ミドルウェアはサービス起動時にFastAPIに書き込まれ、実行時に安全にホットスイッチできない |
| `storage.use_global_db` | SQLiteファイルハンドルは実行時に開かれているため、パスの切り替えは安全ではない |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | PRAGMA应用于接続確立時に：その後新しく開かれた接続は新しい値に従い、開かれた接続は設定のリフレッシュに従わない |

> **途中で編集保存に失敗した場合？** `config.toml` を編集している間に一時的な構文エラーが発生した場合、フレームワークは**前回有効な設定を保持**し、診断ログを出力し、各コンポーネントに空の設定をブロードキャストしない（`on_config_update` に空の値が送られてデフォルトに戻る誤動作を防ぐ）。

### ホットリロードの内部構造分解

「設定を変更した後、各コンポーネントはどのように知るのか？」——背後には検出 → 再ロード → ブロードキャストのチェーンがあります：

```mermaid
flowchart TD
    A["外部から config.toml を編集"] --> B{"誰が最初に気づくか？"}
    B -->|"バックグラウンドの watcher スレッド<br/>5秒ごとに mtime をチェックする"| C["_check_file_change で変更を判定"]
    B -->|"コードで設定を読み取るとき<br/>キャッシュが60秒以上経過している"| C
    C --> D["_load_config で TOML を再解析"]
    D --> E{"解析に成功したか？"}
    E -->|"失敗（構文エラー）"| F["前回有効な設定を保持<br/>ブロードキャストはせず、診断ログを出力"]
    E -->|"成功"| G["lifecycle.emit config.updated<br/>old_config / new_config を持参"]
    G --> H["各コンポーネントのリスナーが応答<br/>（logger / scope / コマンド / GC ...）"]
```

**2つの検出経路**（どちらか一つで十分、どちらもバックアップ）：

| 経路 | メカニズム | 発動タイミング |
|------|------|---------|
| バックグラウンドの watcher | daemon スレッド `config-watcher` が **5秒** ごとに `wait` でファイル `mtime` をチェックする | 外部でファイルを変更した後、最大5秒以内に |
| 慣性検出 | どの `getConfig()` 読み取りでも、キャッシュが **60秒** 超えている場合はまずファイルをチェックする | 次回の設定読み取り時 |

> **フレームワークは自分自身を誤って傷つけない**：`setConfig()` でファイルに書き込む際、自身が書き込んだ `mtime` を記録し、watcher はそれを除外して、**外部の編集**のみを変更とみなす。

**2種類の設定変更イベント**：

| イベント | トリガー | データ | 典型的なシナリオ |
|------|--------|------|---------|
| `config.set` | コード / Dashboard が `setConfig()` を呼び出す | `{key, old_value, new_value}` | 単一キーの書き込み（テンプレート生成、ステータス記録、実行時設定変更） |
| `config.updated` | 外部編集後に watcher/慣性検出が捕獲する | `{old_config, new_config, config_file}` | 手動で `config.toml` を編集する |

> `setConfig()` はデフォルトで **5秒遅延してファイルに書き込む**（複数の書き込みを1回にまとめる）。`immediate=True` で即時書き込む。watcher は外部変更を検出した後、メモリキャッシュだけを更新し、**外部の変更をファイルに書き戻すことはしない**。

**自動応答側のリスト**（2種類のイベントは通常両方をサブスクライブし、応答内容は同じ）：

| コンポーネント | 監視 | 応答 |
|------|------|------|
| Logger | `config.set` + `config.updated` | レベル/ファイル/ディレクトリセグメント/メモリ上限/フォーマット/除外レベルを再適用（変更検出付き、変更がない場合は動かない） |
| Scope | `config.updated` | スコープバインディングのキャッシュを再構築 |
| コマンドシステム | `config.updated` | プレフィックス/大文字小文字/スペースプレフィックス/メンション所属（`must_at_bot`、`ignore_other_mentions`）解析パラメータを更新し、次のメッセージで有効 |
| アダプターの並列処理 | `config.set` + `config.updated` | `handler_max_concurrency` がセマフォを無効化して再構築 |
| プロアクティブGC | `config.set` + `config.updated` | `proactive_gc_*` で即時GCバックグラウンドタスクを再起動 |
| アダプター | `config.updated` にルーティング | 各アダプターの `on_config_update(old, new)` コールバック |
| モジュール | `config.updated` にルーティング | 各モジュールの `on_config_update(old, new)` コールバック |
| ストレージ | `config.updated` | `use_global_db` 変更は**警告のみ**（再起動が必要） |
| ルーター | `config.updated` | `cors.*` / `security.*` 変更は**警告のみ**（再起動が必要） |

## 設定の読み取りと削除 API

### getAllConfig：全量設定スナップショット

外部から直接 `_cache` を読み取る代わりに（外部から読み取るプライベート属性はバージョン互換性の保護を受けない）：

```python
config = sdk.config.getAllConfig()     # 深いコピーのスナップショット、原地で変更してもフレームワークの状態に影響しない
config["ErisPulse"]["server"]["port"]
```

ビューの口径は `getConfig` と同じ：`setConfig()` / `delete` で遅延書き込みが反映され、ファイルの内容と厳密に一致する。

### delConfig：設定キーの削除

`setConfig(key, None)` は空にするだけで、キーはファイルに残る；`delConfig` はキーをファイルから**削除**する：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 遅延書き込み
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 即時書き込み
```

- 点分パスをサポート；キーが存在しない場合は `False` を返す
- 書き込みはコメント保持パスを使用し、ファイルの他の内容と順序は影響を受けない
- `config.set` イベントブロードキャストを再利用（`new_value=None`）：アダプターやモジュールの `on_config_update` などの既存のリスナーは、変更なしに変更を感知できる

## 完全な設定例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users は2種類の書き方（2択）が可能：
#   全体のマスター（すべてのプラットフォームに有効）：users = ["123456", "789012"]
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
# コンテナ / ファイルがマウントされていない環境では、PEM 内容をインラインで記述（certfile/keyfile パスよりも優先）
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
| auto_start | boolean | true | `sdk.init()` 時に自動的にルーティングサーバーを起動するかどうか。false に設定するとルーティングサーバーの起動をスキップする（純粋なイベント/WebUI がないシナリオ） |
| ssl_certfile | string | 空 | SSL 証明書ファイルのパス |
| ssl_keyfile | string | 空 | SSL 秘密鍵ファイルのパス |
| ssl_cert | string | 空 | **PEM 内容をインラインで記述**（パスではない）。`ssl_key` とペアで使用する場合、`ssl_certfile`/`ssl_keyfile` に優先する。フレームワークは SSL コンテキストを構築するために一時的にファイルに書き込んだ後、即座に一時ファイルを削除する |
| ssl_key | string | 空 | **PEM 秘密鍵をインラインで記述**（パスではない）、上記と同じ意味 |

> **ポートの占有は致命的なエラーではない**：起動時に `port` が既に占有されていることを検出した場合、フレームワークはルーティングサーバーの起動をスキップして警告を出力し、**アダプターやモジュールは通常通り実行される**（HTTP/WS/SSE ルーティングと WebUI は利用できない）。ロボットは動くが WebUI が開かない場合のトラブルシューティングでは、まずポートを確認すること。

## マスターシステム設定

マスターシステムはフレームワークのマスター（例：Bot管理者）アカウントを識別する。`master.users` は3つの書き方をサポートする：

```toml
[ErisPulse.master]
# 書き方1：グローバルマスター（すべてのプラットフォームに有効、後で追加されるプラットフォームも含む）
users = ["123456", "789012"]

# 書き方2：プラットフォームごとにマスターを指定（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 書き方3：グローバル + プラットフォーム専用の共存——dict 中の global キーがグローバルマスターバケツ
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| users | array / object | 空 | マスターアカウントリスト。`list` 形式はグローバルマスター（すべてのプラットフォームに有効）；`dict` 形式はプラットフォームごとに指定（キーがプラットフォーム名、`global` キーがグローバルマスターバケツ）、値がそのプラットフォームのマスターアカウントリスト |

> **新プラットフォームについて**：`list` 形式と `dict` 中の `global` バケツは「定義一次、全プラットフォームに有効」、その後に新プラットフォームを接続する必要はなく、プラットフォーム専用の条目は同名（含みワイルドカード許容マッチ）プラットフォームにのみ有効。`master.add(None, uid)` は永続化時に `global` バケツに書き込まれ、既存のプラットフォーム条目は影響を受けない。

コード中では `master.is_master(event)` または `master.is_master(platform, user_id)` で判定し、毎回呼び出すたびに設定をリアルタイムに読み込む（ホットリロードに対応、再起動不要）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("主人你好")
```

### 判定チェーンと実行時追加

マスター判定チェーンは **設定マスター → 実行時記録 → provider チェーン**：

```python
from ErisPulse.Core import master

master.is_master(event)                      # イベントから判定
master.is_master("yunhu", "123")             # 明示的に判定
master.add("yunhu", "123")                   # 実行時に追加（デフォルトは永続化；persist=False はメモリ内のみ）
master.remove("yunhu", "123")                # 削除（デフォルトは永続化）
master.list()                                # 総合：{"global": [...], "<platform>": [...]}
```

### 自定义アイデンティティソース（provider）

設定に加えて、独自のアイデンティティソースを登録することもできます：`fn(platform, user_id) -> bool`、
組み込みアイデンティティソース（設定 + 実行時記録）がヒットしなかった場合、順次試行し、いずれかのproviderが許可されたらマスターと判定します。
外部アイデンティティ体系（アダプター管理者インターフェース、データベースロールなど）への接続に適しています。

登録エントリ `master.provider` はデコレータ / 関数形式の両方をサポートし、
登録解除は登録された関数の `fn.unregister()` を通じて行います：

```python
from ErisPulse.Core import master

# デコレータ形式（常駐アイデンティティソース、推奨）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定义判定ロジック

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 使用しない場合は登録解除

# 関数形式（モジュールロード時登録 / アンロード時登録解除）
fn = master.provider(admin_provider)
fn.unregister()
```

> providerの例外はキャッチされ、スキップされ、アイデンティティ判定チェーンをブロックしません。
> インスタンスメソッドをバインドした`unregister`は利用できません。登録/解除のペアが必要な場合は**モジュールレベルの関数**を使用してください。

### ユーザー優先：マスターの有効範囲はユーザーが最終決定

コマンドの `master=True` は**開発者のデフォルト**：ユーザーは
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
をオーバーライドして絞るか、開放する（[統一イベントオーバーライド設定](#統一イベントオーバーライド設定eventoverrides)を参照、ユーザーの明示的な設定が有効）。

## ログ設定

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 明示的なログファイルリスト（セグメントなし）
log_dir = "logs"                  # ログ出力ディレクトリ（自動作成）。設定すると`erispulse.log`に書き込み、`log_rotation`で自動セグメント化される；`log_files`と互換性あり、`log_files`が優先
log_rotation = "size"         # セグメント方式: "size" / "date" / "none"
log_max_size_mb = 10          # sizeモードの単ファイル上限（MB）
log_backup_count = 5          # 保持する履歴ログファイル数
log_rotation_when = "midnight"  # dateモードのローテーション周期: S/M/H/D/midnight（デフォルトは毎日0時）
memory_limit = 1000             # 単モジュールのメモリログの条数上限；0はメモリログのコピーを無効化（メモリに書き込まない、既存の記録は保持）
total_memory_limit = 5000       # 全モジュールのメモリログの総条数上限；0は無制限。超過時はローテーション戦略に従って最も古い記録を削除（最も条数の多いモジュールのキューから優先的に削除）、単モジュールの`memory_limit`とは独立して有効
exclude_levels = ["EVENT"]
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| level | string | INFO | ログレベル：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE は最低レベル、フレームワーク内部の詳細なデバッグ情報を出力） |
| format | string | rich | ログ出力フォーマット：`rich`（カラー、デフォルト）、`plain`（カラーなしの純粋なテキスト、ログ収集/パイプリダイレクトに適している）、`json`（JSON形式、ELKなどに適している） |
| log_files | array | 空 | ログ出力ファイルのリスト（明示的なパス、セグメントなし） |
| log_dir | string | "logs" | ログ出力ディレクトリ（自動作成）。設定すると`erispulse.log`に書き込み、`log_rotation`で自動セグメント化される；`log_files`と互換性あり、`log_files`が優先 |
| log_rotation | string | size | セグメント方式：`size`（サイズ）、`date`（日付）、`none`（セグメントなし） |
| log_max_size_mb | float | 10 | sizeモードの単ファイルサイズ上限（MB）、超過後は`.1`/`.2`バックアップにローテーションされる |
| log_backup_count | integer | 5 | 保持する履歴ログファイル数、超えた古いバックアップは自動的に削除される |
| log_rotation_when | string | midnight | dateモードのローテーション周期：`S`/`M`/`H`/`D`/`midnight`（デフォルトは毎日0時） |
| memory_limit | integer | 1000 | 単モジュールのメモリに保存されるログの条数；`0`はメモリログのコピーを無効化（メモリに書き込まない、既存の記録は保持） |
| total_memory_limit | integer | 5000 | 全モジュールのメモリログの総条数上限；`0`は無制限。超えた場合、ローテーション戦略に従って最も古い記録を削除（最も条数の多いモジュールのキューから優先的に削除）、単モジュールの`memory_limit`とは独立して有効 |
| exclude_levels | array | 空 | 除外するログレベル。除外レベルのログは**完全に破棄**（メモリに書き込まない、ダッシュボードなどのサブスクライバに送信しない、印刷しない、ファイルに書き込まない）。ホットリロードに対応 |

また、コード内で動的に切り替えることも可能です：

```python
from ErisPulse.Core import logger

# サイズでセグメント：単ファイル10MB、バックアップ5個
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 日付でセグメント：毎日0時にローテーション、バックアップ7個
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` およびセグメント関連の設定は ErisPulse **2.8.0+** が必要です。

> **プライバシー保護**：メッセージの送受信内容は **EVENT 等級**（数値 21）で記録されます。`exclude_levels = ["EVENT"]` に設定すると、バックエンド（例：ダッシュボードのログパネル）が各グループ/プライベートチャットのメッセージ内容を見ることができなくなり、他の等級のログには影響しません。

設定ファイル（ホットリロード対応）のほか、実行時にコードで同等の機能を切り替えることも可能です——`/privacy on|off` などの管理コマンドを作るには、設定を書く必要はありません：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 実行時に等級を禁止（exclude_levels 設定と同様の意味）
logger.allow_level("EVENT")          # 等級を再開
logger.list_excluded_levels()        # 現在禁止されている等級を確認
logger.set_format("json")            # 出力を JSON ラインプロトコルに変更（format 設定キーと同じ効果）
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
| enable_lazy_loading | boolean | true | モジュールのラジーロードを有効にするかどうか |
| uninit_timeout | integer | 30 | エレガントシャットダウンの総タイムアウト時間（秒）、これを超えると強制終了。0はタイムアウトを設定しない |
| strict_mode | integer | 0 | より厳しいモードのレベル、下記の「厳密モード」を参照 |
| handler_max_concurrency | integer | 64 | イベントハンドラの最大並列タスク数、これを大きくすると処理量は増えるがメモリ使用量も増える |
| handler_queue_max_pending | integer | 4096 | イベントのバースト時のキューのバックプレッシャー：単一プラットフォームの待機中のハンドラタスク数の上限、これを超えると新しいイベントのハンドラタスクは直接破棄され、WARNINGが記録される（破棄件数はトラブルシューティングで確認できる）；0は制限なし |
| offline_bot_expiry | integer | 3600 | オフラインBotのレコードの自動期限切れ時間（秒）、0は期限切れしない |
| plugins_dir | string / list | "plugins" | 本地プラグインのフォルダ（プロジェクトルートからの相対パス）；プラグインの追加/削除/変更はホットリロードのwatcherが自動的に検出する |
| watch_ignore_dirs | list | 内置のリスト | ホットリロードのファイル監視で無視するディレクトリ名（`.venv`/`.git`/`__pycache__`など）；空のリストは**内臓のリストを全体的に置換**し、`[]`はどのディレクトリも無視しないことを意味する |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` でプラグインのディレクトリをプラグインのホットリロードのwatcherに正確に処理させ、全量監視から除外するかどうか |
| event_dedupe | boolean | true | イベントの冪等性重複排除：同じイベントIDの重複投递（接続層の再送 / ゲートウェイの再発）は1回だけ配信される |
| cross_account_policy | string | "off" | 複数アカウントによる重複受付ポリシー：同じ物理メッセージが複数のアカウントを通じて到達した際の処理方法——`off`は関連付けしない（イベントは通常通り各々配信される、デフォルト）；`mark`は副本来源 `multi_receipt` フィールドに（最初に受理されたイベントへの参照）注入した後、通常通り配信し、モジュールはこのフィールドを読んで裁決する；`drop`は副本来源が配信入口で直接破棄される（フレームワーク層で重複排除、モジュールは無感覚）。メンションが受信アカウント自身（`user_id` / `account_id`）にヒットする副本来源は除外される（メンション優待）；ポリシーはホットリロードに対応し、変更は即時有効 |
| session_accounts | table | {} | セッションアカウントのバインディング：`{"プラットフォーム名": {"セッションID": "アカウントbot_id"}}`、バインディングされたセッションは唯一の所属アカウントに配信され、他のアカウントの副本来源は破棄される（`cross_account_policy`とは別に有効、設定即有効；メンション優待は保持）。セッションIDは推奨形式 `"group:123"`（同数値のプライベートチャットを分離）、裸のキー `"123"` はすべてのセッションタイプにマッチする互換形式；リアルタイムに設定を読み取り、ホットリロードで有効 |
| memory_tracing | boolean | false | メモリトレース（tracemalloc）：有効化すると `/metrics` とメモリスナップショットは traced memory と top 分配ポイントを出力し、成長しきい値は RSS を誤用しない；約2倍の分配パス CPU オーバーヘッド——デバッグ時に有効化、通常は無効；ホットリロード、次のプロアクティブGCラウンドで有効 |

セッションアカウントバインディングの例（推奨形式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### プロアクティブGC設定

SDKの初期化後にプロアクティブGCバックグラウンドタスクを起動し、定期的にPythonのGCと内部リソースの回収（オフラインBotのクリーンアップなど）を行う。すべてのパラメータはホットリロードに対応し、変更時に即座にタスクを再起動する。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回収間隔（秒）、小数もサポート。0はプロアクティブGCを無効化 |
| proactive_gc_generation | integer | 0 | 通常のラウンド回収世代（0/1/2、0..2に制限）。注意 `gc.collect(2)` は全量回収に等しい、デフォルトは0で軽量；深い回収は `proactive_gc_full_every` が周期的にトリガー |
| proactive_gc_full_every | integer | 20 | Nラウンドごとに全量回収を行う、0は周期的な全量回収を無効化。全量回収は `proactive_gc_memory_growth_mb` のしきい値によって制約される |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回収のメモリ成長しきい値（MB）：前回の全量回収後のメモリベースライン（優先 tracemalloc、次に RSS）と比較し、この値に達した場合に全量回収を行う。0はしきい値を設けない |
| proactive_gc_idle_only | boolean | false | 有効にすると、イベントのバースト（未完了の pending handler がある）のラウンドはスキップし、Python GCを停止し、メッセージ処理との競合を避ける；内部リソース回収は影響を受けない |
| proactive_gc_gen0_min | integer | 500 | 通常のラウンドで回収の gen0 ゴミ量の下限：`gc.get_count()[0]` がこの値を下回るとスキップする（空回りラウンドはほぼゼロコスト）。0は常に回収する |

> **2.7.1 変更**：デフォルト `proactive_gc_generation` は `2` から `0` に調整され、`proactive_gc_full_every` は `0` から `20` に調整されました。以前は `generation=2` は毎ラウンド最重の全量回収を意味しました。新しいデフォルトは回収カバレッジを維持しつつ、空回りのコストを大幅に削減します。明示的に設定された旧値は文字通りの意味で動作します。

### 厳密モード

厳密モードは、モジュール/アダプターがロード段階で不正な設定や失敗した場合の処理戦略を制御します。モダンなモジュール/アダプターは、`BaseModule`/`BaseAdapter` などの基底クラスを継承する必要があります。基底クラスを継承していないコンポーネントは、フレームワークのコンテキストシステムとバックアップクリーンアップに影響を与え、リソースリークを引き起こす可能性があります。

> **2.5.2 変更**：デフォルトレベルは `1`（スキップ）から `0`（緩和）に調整され、新規ユーザーが初めて使用する際に遭遇するロード問題を減らしました。基底クラスを継承していないコンポーネントは、警告として表示され、ロードされます。以前の動作を復元するには、`strict_mode = 1` を明示的に設定してください。

| レベル | 名称 | 動作 |
|------|------|------|
| 0 | 緩和（デフォルト） | 不正は警告として表示され、基底クラスを継承していないコンポーネントもロードされます（古いコンポーネントとの互換性） |
| 1 | 厳密-スキップ | 基底クラスを継承していないコンポーネントを拒否してスキップし、他の部分は正常に起動します |
| 2 | 厳密-致命 | すべての不正を収集して一括で報告し、起動を中止します |

各レベルで、ロード/登録/初期化段階でのエラーは、コンポーネント自身のクラッシュとして常にスキップされます。違いは以下の通りです：

- **0 → 1**：唯一の動作変化は「基底クラスを継承していない」が「ロードされる」から「スキップされる」になることです。
- **1 → 2**：すべての不正（基底クラスを継承していない、ロード失敗、登録失敗、初期化失敗など）が致命的になり、起動チェックポイントで一括で違反リストを出力して起動を中止します。

#### 補償リスト

いくつかのコンポーネントが一時的に移行できない場合（たとえば、依存する古いモジュールなど）、これらのコンポーネントを補償リストに追加することで、不正な状態でも緩和モードでロードされます：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> あるコンポーネントが厳密モードで拒否された場合、ログにはどのように再びロードするか（補償リストに追加するか、レベルを下げること）が明確に示されます。

#### CLIとの連携

`epsdk run` の起動前の自己検査（設定ファイルの解析性、コンポーネントの必須設定の完全性）はデフォルトで本設定に従います：0以外の場合は検査失敗で起動を拒否し、0の場合は警告を出して継続します。また、設定を変更せずに一時的に切り替えることもできます：`epsdk run --strict` は今回の自己検査と厳密モードを同時に有効にします（レベルは上げるだけ、`ERISPULSE_FRAMEWORK_STRICT_MODE` 環境変数を通じて実行プロセスに伝達）、`--no-strict` は一時的に緩和モードにし、警告だけを出します。

## ストレージ設定

ストレージエンジンは3種類の非同期バックエンドをサポートし、**APIは完全に一致し、設定で1回の切り替え**が可能です。SQLiteは内包されています；MySQL / PostgreSQLは2.13以降、独立した公式バックエンドパッケージによって提供され、`ErisPulse[mysql]` / `ErisPulse[postgres]` extrasは互換性のエントリとして残されています：

| バックエンド | ドライバー | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱即用（内包） | 零設定、単ファイル、WAL並列 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（または `pip install ErisPulse[mysql]`） | 既存のMySQLインフラストラクチャ、多インスタンス共有 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（または `pip install ErisPulse[postgres]`） | トランザクションが強力、高並列 |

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

各バックエンドの設定項目はバックエンド自身が宣言し、設定されていない項目はデフォルト値を使用します；接続パラメータの詳細は[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照してください。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| backend | string | sqlite | ストレージバックエンドの登録名：内包された `sqlite`；`mysql` / `postgres` は対応する独立パッケージをインストールした後に使用可能；または既にインストールされた外部ストレージバックエンド。切り替えはコードを変更せず、未インストールのバックエンドに設定すると明確なエラーが発生し、静かにsqliteに降格しない |
| use_global_db | boolean | false | SQLiteのみ：パッケージ内グローバルデータベースを使用するか、プロジェクト固有のデータベースを使用するか |
| storage.sqlite.journal_mode | string | WAL | SQLiteのみ：ジャーナルモード（大文字小文字を区別しない）、`WAL` は並列読み書きをサポート；その他の値とリスクは[ストレージバックエンド](../advanced/storage-backends.md#接続パラメータ)を参照 |
| storage.sqlite.synchronous_mode | string | NORMAL | SQLiteのみ：同期レベル（大文字小文字を区別しない）、`NORMAL` は速度と安全のバランス |
| storage.sqlite.busy_timeout | int | 5000 | SQLiteのみ：書き込みロックの待機上限（ミリ秒、PRAGMA busy_timeout）；値を大きくすると書き込みロックの待ち忍耐が長くなり、変更後は再起動が必要 |
| storage.mysql.* | table | 上記参照 | MySQL接続パラメータ（host / port / user / password / database / charset / pool_min / pool_max）；ErisPulse-Storage-MySQLをインストールする必要あり |
| storage.postgres.* | table | 上記参照 | PostgreSQL接続パラメータ（host / port / user / password / database / pool_min / pool_max）；ErisPulse-Storage-Postgresをインストールする必要あり |

環境変数での上書きも可能です（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 接続パラメータを変更した後はフレームワークの再起動が必要です；接続プールの作成が即時失敗した場合、指数バックオフで再試行します
> - MySQL / PostgreSQLを使用しているユーザーは2.13にアップグレードした後、対応する独立パッケージ（またはextras経由でインストール）を追加する必要があります。設定値は変更されません
> - バックエンドを切り替える前に検証スクリプトでチェックできます：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - トランザクション / 方言の違い / 自定義バックエンドなど詳細な説明は[ストレージバックエンド](../advanced/storage-backends.md)を参照してください

## ファイルリソース設定（file）

OneBot12 ファイルモデル（`upload_file` / `get_file`）のフレームワークデフォルトバックエンド（`sdk.file`、内包された local バックエンド）：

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
| enabled | boolean | true | フレームワークデフォルトファイルバックエンドの総スイッチ（false の場合、ファイルアクションはアダプターに透過） |
| dir | string | config/files | 本地バックエンドの保存ディレクトリ（内容アドレス sha256 で重複排除；プロジェクトルートからの相対パス） |
| quota_mb | int | 512 | ディレクトリの容量上限（MB、0 = 無制限；超過したものは最も古いアクセスで淘汰） |
| max_file_mb | float | 64.0 | 単ファイルのサイズ上限（MB、0 = 無制限；超過したものは保存を拒否し、大容量 / 大メディアが一瞬で配信を満たすのを防ぐ） |
| ttl_hours | int | 168 | ファイルの有効期限（時間、最後のアクセスから算出；0 = 永久に期限切れしない、惰性クリーンアップ） |
| inbound_pin | boolean | false | 入力メディアの到着時、事前取得（イベント構造時にバックグラウンドで解析し、フレームワークファイルバックエンドに保存し、`ep:` file_id を発行する；デフォルトは無効、無効の場合は `event.get_files()` / `event.get_file()` で消費時に即時解析） |

> - フレームワークが発行する `file_id` は `ep:<sha256>` の形式（同じ内容は同じ id）；`ep:` で始まる id はフレームワークが解析し、プラットフォームが生成した id はそれを生成したアダプターが解析する
> - ファイルアクションはまずアダプターに透過する；アダプターが `10002` を返した場合、フレームワークがバックアップし、プラットフォームの実装が成功した場合はそのまま透過する（能力宣言マーカーなし）；各値はファイル操作のたびに読み取られ、ホットリロードで即時有効；`dir` 変更後は既存のファイルは設定の移行に従わない
> - アクション契約と返り値コードは [APIアクション標準 §3.5](../standards/api-action-spec.md) を参照してください

## Webサービスとルーティング設定

Webサーバーとルーティング（`[ErisPulse.server]` / `[ErisPulse.router]`）の完全な設定項目——host / port / auto_start / ssl、CORSとセキュリティヘッダー（`router.cors.*` / `router.security.*`、変更には再起動が必要）、インターフェースのリクエスト制限（`router.rate_limit.*`、`rate_limit_trust_proxy` がリクエスト制限の鍵をプロキシヘッダーか対向アドレスにするかを決定し、リバースプロキシデプロイの際は必ず確認する）——は[ルーティングシステム](../advanced/router.md)と[デプロイガイド](deployment.md)を参照してください。

## 会話セッション設定

対話待ち / 会話排他リースのパラメータ（`[ErisPulse.interaction]`、`checkpoint_ttl` は対話チェックポイントの有効期限）は[Conversationマルチホップ対話](../advanced/conversation.md)と[対話セッションシステム](../advanced/interaction.md)を参照してください。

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
| must_at_bot | boolean | false | コマンドをトリガーするには@Botが必要かどうか（プライベートチャットは制限されない） |
| ignore_other_mentions | boolean | true | メッセージが@他のアカウントで始まっている場合、コマンドに一致しないようにする（メッセージの最初の@段階）：`@インスタンスB /help` はこのインスタンスに一致しないが、`/ban @某人` は@をコマンドの引数として扱うメッセージには影響しない。判定は`self.user_id` と `self.account_id` という2つのアイデンティティを使用する；メンション集合には`user_id`を持つメンション段階（`@全員`など放送式@は含まない）のみが含まれ、メンションされない、またはこのアカウントにメンションされたメッセージは照合される；イベントが`self`フィールドを含まない（アダプターが生成しない）場合は判定を行わず、許可する；プライベートチャットは制限されない |

### メッセージ設定

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| ignore_self | boolean | true | ロボット自身のメッセージを無視するかどうか |

> 重複排除は3層で、各層は1種類の重複を処理する：`event_dedupe`（framework、同じイベントIDの重複投递）→ `ignore_self`（本セクション、ロボット自身のメッセージ）→ `cross_account_policy`（framework、複数アカウントの内容レベルのコピー）。分層の役割は[アダプターのコアコンセプト](../developer-guide/adapters/core-concepts.md)を参照してください。

## 会話メールボックス設定（transcript）

```toml
[ErisPulse.transcript]
enabled = true
max_per_session = 50
ttl_hours = 168.0
self_echo = "bot"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| enabled | boolean | true | 自動的に受信/送信メッセージを記録するかどうか（無効にすると書き込みを停止し、履歴は照会可能） |
| max_per_session | int | 50 | 1セッションに保持する条数（0 = このセッションの裁断を無効化） |
| ttl_hours | float | 168.0 | グローバル保持時間（時間、0 = 永久にクリーンアップしない） |
| self_echo | string | bot | 受信botエコー（`self.user_id == user_id`、OneBot `report-self-message`など）の処理：`bot` = botとして記録し`meta.self_echo`をマーク；`skip` = 記録しない；`user` = userとして記録（旧行動） |

> 保持戦略のリスクと監査は[会話メールボックス](../advanced/transcript.md)を参照してください。帰属フィールド（`sender` / `meta`）と送信所属（`meta.module`）は同該ドキュメントを参照してください。

## イベントレコード設定（records）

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
| enabled | boolean | true | イベントレコードの総スイッチ（無効にするとAPI / 接続 / 受信イベントはすべてdbに落とさない） |
| api | boolean | true | アダプターAPI呼び出しの記録（アクション / 状態 / 処理時間 / パラメータの要約） |
| connection | boolean | true | 接続状態の記録（アダプターとBotの起動・終了、WebSocket接続の切断） |
| events | boolean | true | 受信非メッセージイベントの記録（notice / requestなど；メッセージ本文はメールボックスに） |
| meta_events | boolean | false | metaのハートビートイベントのアーカイブ（量が大きい、デフォルトは無効） |
| max_rows | int | 5000 | 全表に保持する行数の上限（最新のものに限定；0 = 行数で裁断しない） |
| ttl_hours | float | 72.0 | グローバル保持時間（時間、0 = 永久に期限切れしない） |

> テーブル構造、脱敏契約、およびダッシュボードのタイムラインとの連携は[イベントレコード](../advanced/records.md)を参照してください。

## 国際化設定

```toml
[ErisPulse.i18n]
language = "auto"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| language | string | auto | フレームワークが内包するテキストの表示言語。`auto`に設定するとシステム言語を自動検出、具体的なコードに設定することも可能：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## モジュール設定

各モジュールは設定ファイルに独自の設定を定義できます：

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

モジュール内で設定を読み取り、書き込みます：

```python
from ErisPulse import sdk

# 設定の読み取り
config = sdk.config.getConfig("MyModule", {})
api_url = config.get("api_url", "https://default.api.com")

# 実行時に設定を書き込む（遅延保存）
sdk.config.setConfig("MyModule.timeout", 60)

# ファイルに即時保存
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` はデフォルトで遅延書き込み（約5秒毎に一括保存）し、`immediate=True` で即時永続化されます。設定の変更は `config.set` ライフサイクルイベントをトリガーします。

## スコープ設定（scope）

> [!NOTE]
> 本特性は ErisPulse **2.8.0+** が必要です。

スコープは「**どの範囲で有効か**」を宣言する——あるプラットフォーム / Bot / セッションでどのモジュールが有効か（① モジュール次元）、あるユーザー / グループ / Bot / アダプターのイベントが受信されるか（② アイデンティティ次元）、モジュールがどの出力呼び出しを行うか（③ 出力次元）：

```toml
[ErisPulse.scope]
default_allow = true        # グローバルデフォルト（false = 明示的な拒否、厳密モードには影響しない）  
cache_size = 1024           # LRU キャッシュサイズ

# ① モジュール次元（優先度：セッション > Bot > プラットフォーム；条目は正確 / glob / re: 正規表現に対応）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子級バインディングで merge = true の場合、低優先度の条目と1つずつ並列（デフォルトは全体の上書き）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② アイデンティティ次元（優先度：ユーザー > セッション > Bot > アダプター；各レベルは allow または deny の一方のみを書く）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 該プラットフォームのすべてのイベントを入口で破棄
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # ユーザーキーは glob / re: 正規表現に対応
deny = ["u_bad", "spam_*"]

# ③ 出力次元（デフォルトはすべて許可；ルールはインラインテーブル、条目は正確 / glob / re: 正規表現に対応）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # すべての送信を禁止
api = { allow = ["get_*"] }               # 検索系の標準APIのみ許可
request = { deny = true }                 # 要求の処理を禁止
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `scope.default_allow` | boolean | グローバルデフォルト：モジュール/アイデンティティがルールに一致しない場合の許可/拒否（`true`） |
| `scope.cache_size` | integer | LRU キャッシュサイズ（デフォルト 1024） |
| `scope.platforms / bots / sessions` | table | ① モジュール3段階バインディング：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② アイデンティティ4段階バインディング：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ 出力ルール：`{allow=[...], deny=true|[...]}`（action は send / api / request） |

> 詳細と実行時 API（次元化 `sdk.scope.set_module()` / `set_identity()` / `set_action()`、判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`、および辞書式デフォルト `get()` / `set()` / `delete()`）は[スコープ（scope）](../advanced/scope.md)を参照してください。

## 統一イベントオーバーライド設定（event.overrides）

統一オーバーライドシステム：**イベントの種類**に応じて任意のモジュールハンドラの動作をオーバーライドし、モジュールコードを変更しない。OneBot12標準の種類（meta / message / notice / request）と拡張種類（command）それぞれに個別のオーバーライド可能なパラメータがある：

```toml
[ErisPulse.event.overrides]

# message：テキストのトリガー条件（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta：detail_typeのホワイトリスト（条目は正確 / glob / re: 正規表現に対応）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（拡張種類）：実装のパラメータをオーバーライド（ユーザーが優先；無効化はacl deny）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 仅框架主人（false则放开开发者的主人限制）
hidden = true               # 帮助列表中隐藏
aliases = ["rs"]            # 生效别名

# acl（command専用）：命令のユーザー黑白名单（命令名とユーザー标识条目は精确 / glob / re: 正规表达式に対応）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # ユーザー标识 "platform:user_id"、glob 如 onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACLデフォルト：未設定ACLの命令を許可（true）/ 严格拒否（false）
acl_default_allow = true
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | テキスト条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | モジュールレベルのパラメータオーバーライド（`hidden = true` 等のスカラー） |
| `event.overrides.command.<module>.<command>` | table | コマンドレベルのオーバーライド（コマンドレベルの優先） |
| `event.overrides.acl.<command名>` | table | ユーザーのホワイトリスト/ブラックリスト：`{allow=[...], deny=[...]}`（ユーザー識別条目は正確 / glob / `re:` 正規表現に対応） |
| `event.overrides.acl_default_allow` | boolean | ACLデフォルト：ACLが設定されていないコマンドを許可（`true`）/ 严格拒否（`false`） |

> 実行時 API（`from ErisPulse.Core.Event import overrides` の後、タイプのサブネームスペースにアクセス `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` 等、または `sdk.Event.overrides` でアクセス）は [イベント処理入門 · イベントオーバーライド](../getting-started/event-handling.md#イベントオーバーライド不改モジュールコードで任意のイベントタイプの動作をオーバーライド) を参照してください。

## 次へ

- **L1経路を継続する**：次の [例外処理](../advanced/errors.md) で、フレームワークをクラッシュさせないエラーハンドリングの書き方を学ぶ
- **手動でTOMLを書きたくない**：`epsdk config` でインタラクティブな設定入力ガイドを使用し、宣言的な設定項目を入力する。[CLIコマンドリファレンス · config](cli-reference.md#config) を参照
- **設定ファイルを変更したくない**：環境変数で設定項目を上書きし、[デプロイガイド](deployment.md)のDockerの使い方と組み合わせる