# 設定ファイルの説明

> [!NOTE]
> **L1 コア必読**——ホーム画面の「読むべき道筋」中の5つのコアドキュメントの1つで、モジュール開発に必須。

> このドキュメントは、フレームワーク自体の設定ファイル `config/config.toml` について説明します：各設定セクションが何を管理しているか、どの設定がホットリロードをサポートするか、環境変数でどのように上書きできるか。サードパーティのモジュールの設定項目については、モジュールごとのドキュメントをご覧ください。

ErisPulse は、TOML形式の設定ファイル `config/config.toml` を使用して、プロジェクトの設定を管理します。

## 設定ファイルの位置

設定ファイルはプロジェクトのルートディレクトリの `config/` フォルダ内にあります：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 複数インスタンスの注意点とロックファイル

フレームワークが起動する際、プロジェクトのルートの実行ステータスディレクトリ **`.erispulse/`** 内に `config.lock` ロックファイルを作成し、プロセス終了まで保持します（複数インスタンスが同じ設定ディレクトリを共有しているかを検出するため；2.10 以前は `config/` ディレクトリの `.erispulse_config.lock` が存在し、アップグレード後に初めて起動した際に自動的に削除されます）。ログに「設定ファイルが他の ErisPulse インスタンスによって同時に使用されている可能性がある」という警告が表示された場合、**2つ以上の ErisPulse プロセスが同じ設定ファイルを書き込んでいる**ことを意味します（典型的な場面：複数のコンテナが同じホストの `config/` ディレクトリをマウントしている）。並行書き込みは互いに上書きするため、各インスタンスに独立した設定ディレクトリを使用してください。

### 敏感な設定はバージョン管理に含めない

設定ファイルにはトークン（token / API key）などの機密情報が含まれます：フレームワークの初期化と `epsdk init` は、`config/` ディレクトリに `.gitignore` を自動的に生成します（内容は一行のみ `*` —— **ディレクトリ内のファイルはすべてバージョン管理に含めず、ファイル自身も除外対象です**）；既存の `.gitignore` は上書きされません。`.erispulse/` 実行ステータスディレクトリ（インスタンスロック、CLI 実行ステータスファイル）もローカルマシンのステータスに属し、プロジェクトテンプレートの `.gitignore` は既にデフォルトで無視されています。

## 設定のロードエラー処理

フレームワークは `config.toml` を読み込む際に、3つのエラー状態を区別し、**操作可能な診断情報を提供**します。デフォルト設定に静かに回帰するのではなく、エラーを発生させます。

| エラー状態 | 発生条件 | フレームワークの動作 |
|---------|---------|---------|
| ファイルが存在しない | `config.toml` が存在しない | 正常な初回起動で、空の設定を静かに使用（警告は出さない） |
| TOMLの構文エラー | ファイルは存在するが形式が不正（例：クォートが足りない、括弧が閉じていない） | **行番号/列番号と原因**を出力し、**前回の有効な設定を保持して実行を継続**（今回のファイルの変更は有効にならない） |
| 権限/その他のエラー | 読み取り権限がない、IOエラーなど | **明確な原因**を出力し、**前回の有効な設定を保持して実行を継続** |

> **「前回の有効な設定」≠ デフォルト設定**：ファイルが破損した場合、フレームワークは**今回の起動前の最後に解析された設定**（実行中にホットリロードでファイルを壊した場合は旧値を使用）を使用し、すべての設定項目を工場出荷時のデフォルトにリセットするのではなく、前回の設定を保持します。障害対処時には「設定がリセットされた」と仮定しないでください。

たとえば、`port = 8000`（クォートのない文字列）と誤って記述した場合、ログには次のような出力がされます：

```
[ERROR] [Config] 設定ファイル config/config.toml の構文エラー（第 3 行 第 1 列）: ...
[WARNING] [Config] 設定ファイルの読み取りに失敗しました。前回の有効な設定を使用して実行を継続します。今回のファイルの変更は有効になりません——修正後、再読み込みまたは再起動してください。
```

これにより、**デフォルトの INFO レベル**で問題をすぐに特定でき、なぜ変更した設定が有効にならないのかを混乱することなく理解できます。

> **実行中に設定ファイルを壊した場合？** ロボットが実行中に `config.toml` を手動編集して構文エラーを導入した場合、フレームワークは次回の書き込み（設定のマージ）時に「設定ファイルが壊れています（構文エラー、第 X 行）、マージ書き込みができない——まず設定ファイルを修正してから再起動してください」と出力します。混乱する「書き込みに失敗しました」ではなく、設定ファイルが壊れたことを明確に伝えます。書き込まれる設定項目は保持され、失われることはありません。

## コメントの保持と最小限のファイル書き込み

config.toml 内の**コメントとキーの順序は、フレームワークが書き込んだ後も完全に保持されます**：コード `setConfig()`、CLI 設定ウィザードの保存、またはアダプター/モジュールの初期設定テンプレートの生成など、フレームワークは変更されたキーのみを処理し、ユーザーが書いたコメントや整理された順序は削除や再配置されません（tomlclass 無損 TOML エンジンを使用し、未触れた内容はバイト単位で保全され、ファイルの元の CRLF/LF 改行スタイルも変更されません）。

フレームワークはファイルへの書き込み内容を抑制します：

- **フレームワークのデフォルト設定は自動的にファイルに書き込まれません**：`gc`、`scope`、`transcript` などの組み込みのデフォルト値はメモリにのみ保持され、config.toml にはユーザーが明示的に設定したキーのみが含まれ、最小限に保たれます。完全な設定項目はプロジェクト内の `config/config.full.example` を参照し、必要に応じて config.toml にコピーして変更してください（設定されていない項目はすべて組み込みのデフォルト値を使用し、動作は変わりません）。
- **`config.full.example` の自動維持**：`epsdk init` を実行したかどうかに関わらず、フレームワークを起動する（`epsdk run` / `main.py`）と、`config/config.full.example` が存在しない場合に自動的に完全な設定例が生成されます。ファイルの先頭行にはフレームワークが維持するマークが付いており、生成器の内容（新しい設定項目、新しいコンポーネントの追加など）が更新されたときに起動時にリフレッシュされます。先頭行を削除/変更すると、手動で管理し、フレームワークは上書きしません。
- **アダプターやモジュールの設定テンプレート**：初期化時にコメント付きのテンプレートをファイルに落とします（フィールドの説明がコメントになります）；`example` というマークが付いたフィールドはファイルに書き込まれず、`config.full.example` に記録され、参考用に残ります。
- **宣言的なコメントの再読み込み**：設定ファイル内のコメントはドキュメントそのものです——`ep doctor` と設定検証の失敗通知は、該当フィールドのファイル内のコメントをそのまま引用します（ユーザーがコメントを手動で変更した場合でも、通知はファイルの現状に従います）。エラー時にドキュメントを再読む必要はありません。

## 環境変数による上書き

フレームワークは、環境変数を使って `ErisPulse.*` 設定項目を**上書き**することをサポートしています（Docker / コンテナ化 / CI 部署に適しています。`config.toml` を変更する必要はありません）。

命名規則：`ErisPulse.<section>.<key>` のドット区切りパスを全大文字にし、`.` を `_` に置き換え、`ERISPULSE_` を先頭に追加します：

| 設定項目 | 環境変数 | 例値 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

動作の説明：

- **優先度が最も高い**：環境変数は「設定ファイル」および「デフォルト値」を上書きし、元の値の型に応じて自動変換されます（`bool` / `int` / `float` / カンマ区切りの `list` / 文字列）
- **永続化されない**：上書きは実行中にのみ有効で、`config.toml` には書き込まれません
- **ホットリロードがサポートされる**：実行中に環境変数を変更した後、設定監視の再読み込みと組み合わせることで有効になります

```bash
# Docker 部署の例：config.toml を変更せずに、ポートを上書きする
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` などのフレームワーク設定は `get_server_config()` などの API で読み取られ、環境変数の影響を受けます。

### モジュール設定の環境変数バインディング（2.9.0+）

モジュール自身の宣言的設定（`ConfigClass`）は、`field(metadata=...)` で `env` を宣言することでフィールドレベルの環境変数バインディングをサポートします：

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

- **優先度**：環境変数 > `config.toml` > 宣言時のデフォルト値（設定ファイルのホットリロード後もこの優先度を維持）
- **型変換**：環境変数の値はフィールドの注釈に応じて自動変換されます——`str` はそのまま、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）は自動変換、`list` / `dict` は JSON 解析に従います；変換に失敗した場合は、その上書きを無視して（設定ファイル / デフォルト値に回帰）警告を出力します
- **宣言1つ、どこでも有効**：設定の読み取り、ホットリロード、検証は同じパイプラインを使用します；設定パネルの Schema は `env` 名を示し、`config.toml` テンプレートのコメントには利用可能な環境変数が提示されます（テンプレートには環境変数の実際の値は書き込まれず、漏洩を防ぎます）
- **完全な互換性**：`env` を宣言していないフィールドの動作は変わりません；フレームワークの設定パイプラインを経ていない `ConfigClass` のインスタンス化は環境変数の影響を受けません

```bash
# Docker 部署の例：config.toml を変更せずに、モジュールの秘密鍵を注入する
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **設定クラス vs モデルフィールドはどちらを使うか？** 設定クラスは「モジュールがどのように動作するか」（動作パラメータ、ホットリロード）を管理し、ORM の `Field()` は「ユーザーがどのようなデータを生成したか」（データベーステーブル、クエリ）を管理します。両者は同一の制約語と検証エンジンを使用します；対照表は
> [データモデル層 · どちらの宣言を使うか](../developer-guide/orm.md#どちらの宣言を使うか)をご覧ください。

## 設定のホットリロード

2.7.0 以降、フレームワークは設定のホットリロードを**体系的にサポート**しています。外部から `config.toml` を変更した後（バックグラウンドの watcher が 5 秒ごとに検出）、またはコードで `setConfig()` を呼び出した後、各コンポーネントは自動的に応答します：

| コンポーネント | ホットリロードがサポートされる設定 | 動作 |
|------|----------------|------|
| **ログ Logger** | `logger.level` / `log_files` / `log_dir`（セグメントパラメータを含む）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 自動的に再適用（変更検出付き） |
| **コマンドシステム CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 次のメッセージで即座に有効 |
| **アダプターの並行実行** | `framework.handler_max_concurrency` | キャッシュされたシグナルを無効化し、新しい値で再構築 |
| **積極的 GC** | `framework.proactive_gc_*` | 設定の変更で即座に GC タスクを再起動し、実行時に調整/無効化/再有効化をサポート |
| **イベントの重複排除/クロスアカウント** | `framework.event_dedupe` / `cross_account_policy` | 慣性キャッシュを無効化し、次のイベントで新しい値を再読み込み |
| **セッションアカウントのバインディング** | `framework.session_accounts` | 各イベントでリアルタイムに読み取り、変更で即座に有効 |
| **メモリトレース** | `framework.memory_tracing` | 次の積極的 GC ラウンドで有効（tracemalloc は安全にフレーム数をリセットできない） |
| **マスターシステム Master** | `master.users` | 各 `is_master()` 検査でリアルタイムに読み取り、再起動不要 |
| **モジュール/アダプターの設定** | 各々の設定項目 | `on_config_update(old, new)` コールバックをトリガー |

**再起動が必要な設定**（安全にホットスイッチできないため、変更時に「プロセスを再起動後に有効になる」という警告が出力されます）：

| 設定 | 理由 |
|------|------|
| `router.cors.*` / `router.security.*` | ミドルウェアがサービス起動時に FastAPI に書き込まれ、実行時に安全にホットスイッチできない |
| `storage.use_global_db` | SQLite ファイルハンドルが実行時に開かれているため、パスの切り替えは安全ではない |
| `storage.sqlite.busy_timeout` | busy_timeout は PRAGMA で接続の確立時に適用されるため、開かれた接続は設定のリフレッシュに従わない |

> **途中で編集保存に失敗した場合？** `config.toml` を編集中に一時的な構文エラーが発生した場合、フレームワークは**前回の有効な設定を保持**して診断ログを出力し、各コンポーネントに空の設定を放送することはありません（`on_config_update` が空値を受け取ってデフォルトに戻るのを防ぐため）。

### ホットリロードの内部プロセスの分解

「設定を変更した後、各コンポーネントはどのように知るのか？」——背後には、検出 → 再読み込み → ブロードキャストのプロセスがあります：

```mermaid
flowchart TD
    A["外部から config.toml を編集"] --> B{"誰が最初に発見する？"}
    B -->|"バックグラウンドの watcher スレッド<br/>5秒ごとに mtime をチェック"| C["_check_file_change で変更を判定"]
    B -->|"コードで設定を読み取るとき<br/>キャッシュが60秒以上経過している"| C
    C --> D["_load_config で TOML を再解析"]
    D --> E{"解析に成功したか？"}
    E -->|"いいえ（構文エラー）"| F["前回の有効な設定を保持<br/>診断ログを出力し、ブロードキャストしない"]
    E -->|"はい"| G["lifecycle.emit config.updated<br/>old_config / new_config を含む"]
    G --> H["各コンポーネントのリスナーが応答<br/>（logger / scope / コマンド / GC ...）"]
```

**2つの検出経路**（どちらかが機能すれば十分で、両方でバックアップ）：

| 経路 | メカニズム | 発動タイミング |
|------|------|---------|
| バックグラウンドの watcher | daemon スレッド `config-watcher` が **5秒**ごとに `wait` でファイルの `mtime` をチェック | 外部でファイルを編集した後、最大5秒以内に |
| 慣性検出 | `getConfig()` で読み取るとき、キャッシュが **60秒**以上経過している場合、まずファイルをチェック | 次回の設定読み取り時 |

> **フレームワークは自分自身を誤って傷つけない**：`setConfig()` でファイルに書き込む際、自身が書き込んだ `mtime` を記録し、watcher がそれを除外して、**外部の編集のみ**を変更とみなします。

**2種類の設定変更イベント**：

| イベント | トリガー | データ | 代表的な場面 |
|------|------|------|---------|
| `config.set` | コード / Dashboard が `setConfig()` を呼び出す | `{key, old_value, new_value}` | 単一キーの書き込み（テンプレート生成、ステータス記録、実行時の設定変更） |
| `config.updated` | 外部編集後に watcher/慣性検出が捕捉 | `{old_config, new_config, config_file}` | 手動で `config.toml` を編集した場合 |

> `setConfig()` はデフォルトで **5秒遅延してファイルに書き込む**（複数の書き込みを1回にまとめるため）、`immediate=True` で即時書き込み。watcher が外部の変更を検出した後、メモリのキャッシュだけを更新し、**外部の変更をファイルに書き戻すことはない**。

**自動応答側のリスト**（2種類のイベントは通常両方をサブスクライブし、応答内容は同じ）：

| コンポーネント | 監視 | 応答 |
|------|------|------|
| Logger | `config.set` + `config.updated` | レベル/ファイル/ディレクトリ/メモリ上限/フォーマット/除外レベルを再適用（変更検出付き、変更がない場合は動かない） |
| Scope | `config.updated` | スコープバインディングのキャッシュを再構築 |
| コマンドシステム | `config.updated` | プレフィックス/大文字小文字/スペースプレフィックス/メンション所属（`must_at_bot`、`ignore_other_mentions`）のパラメータを再読み込みし、次のメッセージで有効 |
| アダプターの並行実行 | `config.set` + `config.updated` | `handler_max_concurrency` でシグナルを無効化して再構築 |
| 主動的 GC | `config.set` + `config.updated` | `proactive_gc_*` で即時 GC バックグラウンドタスクを再起動 |
| アダプター | `config.updated` にルーティング | 各アダプターの `on_config_update(old, new)` コールバック |
| モジュール | `config.updated` にルーティング | 各モジュールの `on_config_update(old, new)` コールバック |
| ストレージ | `config.updated` | `use_global_db` 変更は**警告のみ**（再起動が必要） |
| ルーティング | `config.updated` | `cors.*` / `security.*` 変更は**警告のみ**（再起動が必要） |

## 設定の読み取りと削除 API

### getAllConfig：全量設定スナップショット

外部で `_cache` を直接読み取るのではなく、`getAllConfig()` を使用してください（外部から読み取るプライベート属性はバージョン互換性の保護を受けません）：

```python
config = sdk.config.getAllConfig()     # 深いコピーのスナップショット、元の場所を変更してもフレームワークの状態に影響しない
config["ErisPulse"]["server"]["port"]
```

ビューの口径は `getConfig` と同じです：`setConfig()` / `delete` による遅延書き込みも反映され、ファイルの内容と厳密に一致します。

### delConfig：設定キーの削除

`setConfig(key, None)` は値を空に設定するだけで、キーはファイルに残ります；`delConfig` はファイルからキーを**削除**します：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 遅延書き込み
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 即時ファイルに書き込み
```

- ドット区切りパスをサポート；キーが存在しない場合は `False` を返す
- 書き込みはコメント保持のパスを使用し、ファイルの他の内容や順序は影響を受けない
- `config.set` イベントのブロードキャストを再利用（`new_value=None`）：アダプターやモジュールの既存のリスナーコールバックは変更なしで削除を感知できる

## 完全な設定例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users は2種類の書式（どちらか選択）が可能です：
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
ignore_other_mentions = false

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
# コンテナ / ファイルがマウントされていない環境では、PEM 内容をインラインで記述することができます（ssl_certfile/ssl_keyfile パスよりも優先されます）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 監聴するアドレス、0.0.0.0 はすべてのインターフェースを意味します |
| port | integer | 8000 | 監聴するポート番号 |
| auto_start | boolean | true | `sdk.init()` 時に自動的にルーティングサーバーを起動するかどうか。false に設定するとルーティングサーバーの起動をスキップ（純粋なイベント/WebUI 無しの状況） |
| ssl_certfile | string | 空 | SSL 証明書ファイルのパス |
| ssl_keyfile | string | 空 | SSL 秘密鍵ファイルのパス |
| ssl_cert | string | 空 | **PEM 内容をインラインで記述**（パスではなく）。ssl_key とペアで使用する場合、ssl_certfile/ssl_keyfile パスよりも優先されます；フレームワークは SSL コンテキストを構築するために一時的にファイルに書き込み、すぐに削除します |
| ssl_key | string | 空 | **PEM 秘密鍵をインラインで記述**（パスではなく）、上記と同じ意味 |

> **ポートの占有は致命的エラーではありません**：起動時に `port` が既に占有されていることが検出された場合、フレームワークはルーティングサーバーの起動をスキップして警告を出力し、**アダプターやモジュールは通常通り動作します**（HTTP/WS/SSE ルーティングと WebUI は利用できません）。WebUI が開かないのにロボットは動いている場合、まずポートを確認してください。

## マスターシステムの設定

マスターシステムは、フレームワークマスター（Bot管理者）アカウントを識別するために使用されます。`master.users` は3種類の書式をサポートします：

```toml
[ErisPulse.master]
# 書式1：全プラットフォームに有効なグローバルマスター（追加されたプラットフォームも含む）
users = ["123456", "789012"]

# 書式2：プラットフォームごとにマスターを指定（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 書式3：グローバルマスターとプラットフォーム固有のマスターを共存させる——dict 中の global キーがグローバルマスターバケツ
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| users | array / object | 空 | マスターのアカウントリスト。`list` 形式は全プラットフォームに有効なグローバルマスター；`dict` 形式はプラットフォームごとに指定（キーがプラットフォーム名、`global` キーがグローバルマスターバケツ）、値がそのプラットフォームのマスターのアカウントリスト |

> **新規プラットフォームについて**：`list` 形式と `dict` 中の `global` バケツは「定義1回、全プラットフォームに有効」で、後で新規プラットフォームを接続する際に設定を変更する必要はありません；プラットフォーム固有の条目は、同名（前後一致/ワイルドカード宽容一致）のプラットフォームにのみ有効です。`master.add(None, uid)` は永続化時に `global` バケツに書き込まれ、既存のプラットフォームの条目は影響を受けません。

コード中では `master.is_master(event)` または `master.is_master(platform, user_id)` でチェックし、毎回呼び出すたびに設定をリアルタイムで読み取ります（ホットリロードに対応し、再起動は不要です）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("マスター、こんにちは")
```

### 判定チェーンと実行時の追加・削除

マスター判定チェーンは **設定マスター → 実行時記録 → provider チェーン** です：

```python
from ErisPulse.Core import master

master.is_master(event)                      # イベントから判定
master.is_master("yunhu", "123")             # 明示的に判定
master.add("yunhu", "123")                   # 実行時に追加（デフォルトで永続化；persist=False はメモリのみ）
master.remove("yunhu", "123")                # 削除（デフォルトで永続化）
master.list()                                # 総合：{"global": [...], "<platform>": [...]}
```

### 自定义アイデンティティソース（provider）

設定に加えて、独自のアイデンティティソースを登録できます：`fn(platform, user_id) -> bool`、
組み込みのアイデンティティソース（設定 + 実行時記録）がヒットしなかった場合、順次試行し、いずれかが許可された場合、マスターと判定されます。
アダプターの管理者インターフェース、データベースのロールなど、外部アイデンティティシステムへの接続に適しています。

登録エントリ `master.provider` はデコレータ/関数形式の2種類がサポートされ、
アンロードは登録された関数の `fn.unregister()` で行います：

```python
from ErisPulse.Core import master

# デコレータ形式（常駐アイデンティティソース、推奨）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定義判定ロジック

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 不要になったらアンロード

# 関数形式（モジュールロード時登録 / アンロード時アンロード）
fn = master.provider(admin_provider)
fn.unregister()
```

> provider の例外はキャッチされてスキップされ、アイデンティティ判定チェーンをブロックしません。
> インスタンスメソッドをバインドした場合は `unregister` が登録されないため、登録/アンロードが対応する必要がある場合は**モジュールレベルの関数**を使用してください。

### ユーザー優先：マスターの有効範囲はユーザーが最終的に決定

コマンドの `master=True` は**開発者のデフォルト**です：ユーザーは
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
を上書きして、絞り込むか、開放することができます（[統一イベントオーバーライド設定](#統一イベントオーバーライド設定eventoverrides)、ユーザーの明示的な設定が有効になります）。

## ログ設定

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 明示的なログファイルリスト（log_dir と互換性があり、優先度が高い）
log_dir = "logs"                  # ログ出力ディレクトリ（自動作成）。設定すると erispulse.log に書き込み、log_rotation で自動分割；log_files と互換性があり、log_files が優先）
log_rotation = "size"         # 分割方式: "size" / "date" / "none"
log_max_size_mb = 10          # size モードの単ファイル上限（MB）
log_backup_count = 5          # 保持する履歴ログファイル数
log_rotation_when = "midnight"  # date モードの分割周期: S/M/H/D/midnight
memory_limit = 1000             # 単一モジュールのメモリログの条数上限（0 = メモリログのコピーを無効化）
total_memory_limit = 5000       # 全てのモジュールのメモリログの総条数上限（0 = 限界なし）。超過した場合は、最も古い記録を削除（最も条数の多いモジュールのキューから優先的に削除）、単一モジュールの memory_limit とは独立して有効）
exclude_levels = ["EVENT"]
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| level | string | INFO | ログレベル：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE が最低レベルで、フレームワーク内部の詳細なデバッグ情報を出力します） |
| format | string | rich | ログ出力フォーマット：`rich`（デフォルトのカラフル）、`plain`（カラーレスの純文本、ログ収集/パイプラインリダイレクトに適しています）、`json`（JSON形式、ELKなどに適しています） |
| log_files | array | 空 | ログ出力ファイルリスト（明示的なパス、分割なし） |
| log_dir | string | "logs" | ログ出力ディレクトリ（自動作成）。設定すると、erispulse.log に書き込み、log_rotation で自動分割；log_files と互換性があり、log_files が優先） |
| log_rotation | string | size | 分割方式：`size`（サイズで）、`date`（日付で）、`none`（分割なし） |
| log_max_size_mb | float | 10 | size モードの単ファイルサイズ上限（MB）、超えると .1/.2 などのバックアップにローテーション |
| log_backup_count | integer | 5 | 保持する履歴ログファイル数、超えた古いバックアップは自動的に削除されます |
| log_rotation_when | string | midnight | date モードのローテーション周期：`S`/`M`/`H`/`D`/`midnight`（デフォルトは毎日0時） |
| memory_limit | integer | 1000 | 単一モジュールのメモリに保持するログ条数；`0` はメモリログのコピーを無効化（メモリに書き込まない、既存の記録は保持） |
| total_memory_limit | integer | 5000 | 全てのモジュールのメモリログの総条数上限；`0` は無制限。超えた場合は、ローテーション戦略に従って最も古い記録を削除（最も条数の多いモジュールのキューから優先的に削除）、単一モジュールの `memory_limit` とは独立して有効） |
| exclude_levels | array | 空 | ログのレベルを無視する。無視されたレベルのログは**完全に破棄**（メモリに書き込まない、ダッシュボードなどサブスクライバーに送信しない、出力しない、ファイルに書き込まない）。ホットリロードに対応 |

また、コードで動的に切り替えることもできます：

```python
from ErisPulse.Core import logger

# サイズで分割：単ファイル10MB、5個保持
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 日付で分割：毎日0時ローテーション、7個保持
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` および分割関連の設定は ErisPulse **2.8.0+** が必要です。

> **プライバシー保護**：メッセージの送受信内容は **EVENT** 等級（数値21）として記録されます。`exclude_levels = ["EVENT"]` を設定することで、バックエンド（例：ダッシュボードのログパネル）が各グループ/プライベートチャットのメッセージ内容を見ることができなくなり、他の等級のログには影響しません。

設定ファイル（ホットリロード対応）に加えて、実行時に同等の機能をコードで切り替えることもできます——`/privacy on|off` などの管理コマンドを作る際に、設定を書く必要はありません：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 実行時に等級を無視（exclude_levels 設定と同様の意味）
logger.allow_level("EVENT")          # 等級を再有効化
logger.list_excluded_levels()        # 現在無視されている等級を表示
logger.set_format("json")            # 出力を JSON ラインプロトコルに変更（format 設定キーと同じ効果）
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
| enable_lazy_loading | boolean | true | モジュールのラジロードを有効にするかどうか |
| uninit_timeout | integer | 30 | エレガントシャットダウンの総タイムアウト時間（秒）、これを超えると強制終了。0 はタイムアウトを設けない |
| strict_mode | integer | 0 | ストリクトモードのレベル、下記の「ストリクトモード」を参照 |
| handler_max_concurrency | integer | 64 | イベントハンドラの最大並行タスク数、大きくすると処理量を増やすがメモリ使用量も増える |
| handler_queue_max_pending | integer | 4096 | イベントのバースト時のキューのバックプレッシャー：単一プラットフォームの待機中のハンドラタスク数の上限、超えた場合、新しいイベントのハンドラタスクは直接破棄され、WARNING として記録される（破棄カウントはトラブルシューティングで確認可能）；`0` は上限なし |
| offline_bot_expiry | integer | 3600 | オフラインボットの記録の自動期限切れ時間（秒）、0 は期限切れしない |
| plugins_dir | string / list | "plugins" | ローカルプラグインのファイルフォルダ（プロジェクトルートからの相対パス）；プラグインの追加/削除/変更はホットリロードの watcher によって自動的に検出される |
| watch_ignore_dirs | list | 内部のリスト | ホットリロードのファイル監視で無視するディレクトリ名（`.venv`/`.git`/`__pycache__` など）；空のリストは**内部のリストを全体置換**し、`[]` はどのディレクトリも無視しないことを意味する |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` がプラグインのディレクトリをプラグインのホットリロードの watcher に正確に処理し、全量監視から除外するかどうか |
| event_dedupe | boolean | true | イベントの冪等性の重複排除：同じイベントIDの重複投递（接続層の再送/ゲートウェイの再発）は1回だけ配信される（フレームワーク層の重複排除） |
| cross_account_policy | string | "off" | 複数アカウントによる重複受理のポリシー：同じ物理メッセージが複数アカウントを通って到達した際の処理——`off` は無関係（イベントは通常通り個別に配信、デフォルト）；`mark` はサブコピーに最上位の `multi_receipt` フィールド（最初に受理されたイベントへの参照）を注入した後、通常通り配信し、モジュールはこのフィールドを読み取り、独自の裁量で処理する；`drop` はサブコピーを配信の入口で直接破棄（フレームワーク層の重複排除、モジュールは無感覚）。メンションが対象アカウント自身（`user_id` / `account_id`）を照らす場合は、破棄から除外（メンション優待）；ポリシーはホットリロードに対応し、変更が即時有効 |
| session_accounts | table | {} | セッションアカウントのバインディング：`{"プラットフォーム名": {"セッションID": "アカウントbot_id"}}`、セッションを特定のアカウントにバインドし、他のアカウントからのコピーは破棄される（`cross_account_policy`とは独立して有効化；設定即有効化；メンション優待は保持）。セッションIDは推奨される前接辞 `"group:123"` 形式（異なる数値のプライベートチャットセッションを分離）、裸のキー `"123"` はすべてのセッションタイプに一致する互換的な書き方；リアルタイムに設定を読み取り、ホットリロードで有効 |
| memory_tracing | boolean | false | メモリトレース（tracemalloc）：有効にすると `/metrics` とメモリスナップショットは traced メモリと top 分配ポイントを出力し、増加のしきい値は RSS を誤用しないようにする；約 2 倍の分配パス CPU 使用量——デバッグ時に有効にし、通常は無効；ホットリロードで、次の積極的 GC ラウンドで有効 |

セッションアカウントバインディングの例（推奨される前接辞キー形式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### 主動 GC 設定

SDK の初期化後に、積極的 GC のバックグラウンドタスクが起動し、周期的に Python の GC と内部リソースの回収（オフラインボットのクリーンアップなど）を行います。すべてのパラメータはホットリロードに対応し、変更時にタスクを即時再起動します。

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回収の間隔（秒）、小数値もサポート。0 は積極的 GC を無効化 |
| proactive_gc_generation | integer | 0 | 通常のリリース回収の世代（0/1/2、0..2 に制限）。注意 `gc.collect(2)` は全量回収に相当し、デフォルトは 0 で軽量に保つ；深い回収は `proactive_gc_full_every` で周期的に実行される |
| proactive_gc_full_every | integer | 20 | N 回ごとに全量回収を行う、0 は周期的な全量回収を無効化。全量回収は `proactive_gc_memory_growth_mb` のしきい値によって制約される |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回収のメモリ増加のしきい値（MB）：前回の全量回収後のメモリベースライン（優先 tracemalloc、次に RSS）と比較し、この値に達した場合に全量回収を実行する。0 はしきい値を設けない |
| proactive_gc_idle_only | boolean | false | 有効にすると、イベントバースト（未完了の pending handler がある）の際にはこのラウンドは Python GC をスキップし、メッセージ処理の競合を避ける；内部リソースの回収は影響を受けない |
| proactive_gc_gen0_min | integer | 500 | 通常のリリース回収をトリガーする gen0 のゴミ量の下限：`gc.get_count()[0]` がこの値を下回るとスキップ（空回りラウンドはほぼゼロコスト）。0 は常に回収する |

> **2.7.1 変更**：デフォルト `proactive_gc_generation` は `2` から `0` に調整され、`proactive_gc_full_every` は `0` から `20` に調整されました。以前は `generation=2` は毎ラウンド最重の全量回収を意味していましたが、新しいデフォルトは回収カバーを維持しながら空回りコストを大幅に削減します。明示的に設定された旧値は文字通りの意味で有効です。

### ストリクトモード

ストリクトモードは、モジュール/アダプターがロード段階で不正または失敗した場合の処理戦略を制御します。モダンなモジュール/アダプターはすべて対応する基底クラス（`BaseModule`/`BaseAdapter`）を継承する必要があります。基底クラスを継承していないコンポーネントは、フレームワークのコンテキストシステムやバックアップクリーンアップに影響を与え、リソースリークを引き起こす可能性があります。

> **2.5.2 変更**：デフォルトレベルは `1`（スキップ）から `0`（緩和）に調整され、新規ユーザーが初めて使用する際のロード問題を減らしました。基底クラスを継承していないコンポーネントは警告として表示され、ロードされます。以前の動作を復元するには、`strict_mode = 1` を明示的に設定してください。

| レベル | 名称 | 動作 |
|------|------|------|
| 0 | 緩和（デフォルト） | 不正は警告のみ、基底クラスを継承していないコンポーネントもロードされます（旧コンポーネントの互換性） |
| 1 | ストリクト-スキップ | 基底クラスを継承していないコンポーネントを拒否してスキップし、他のコンポーネントは正常に起動します |
| 2 | ストリクト-致命 | すべての不正を収集して一括で報告し、起動チェックポイントで起動を中止します |

各レベルで、ロード/登録/初期化段階でのエラーはコンポーネント自身のクラッシュとして常にスキップされます。違いは以下の通りです：

- **0 → 1**：唯一の動作変化は「基底クラスを継承していない」が「ロードされる」から「スキップされる」に変わるということです。
- **1 → 2**：すべての不正（基底クラスを継承していない、ロード失敗、登録失敗、初期化失敗など）が致命的に昇格し、起動チェックポイントで一括して不正リストを出力して起動を中止します。

#### 例外リスト

一部のコンポーネントが一時的に移行できない場合（例えば、依存する古いモジュールなど）、例外リストに追加することで、不正なコンポーネントも緩和モードで扱い、ロードを継続させることができます：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> あるコンポーネントがストリクトモードで拒否された場合、ログには再びロードする方法（例外リストに追加するか、レベルを下げること）が明確に提示されます。

#### CLI との連携

`epsdk run` の起動前の自己検査（設定ファイルの解析性、コンポーネントの必須設定の完全性）はデフォルトで本設定に従います：0 でない場合、検査失敗で起動を拒否し、0 では警告のみで継続します。また、設定を変更せずに一時的に切り替えることもできます：`epsdk run --strict` は今回の自検査とストリクトレベルを同時に有効化します（レベルは下がらず、`ERISPULSE_FRAMEWORK_STRICT_MODE` 環境変数で実行プロセスに伝達されます）、`--no-strict` は一時的に緩和に下げて警告のみです。

## ストレージ設定

2.8.0 以降、ストレージエンジンは3つの非同期バックエンドをサポートし、**APIは完全に一致し、設定は1つで切り替え可能**です：

| バックエンド | ドライバー | インストール | 特徴 |
|------|------|------|------|
| SQLite（デフォルト） | aiosqlite | 開梱即用 | 零設定、単一ファイル、WAL 並行処理 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | 既存の MySQL 基礎インフラ、複数インスタンスで共有可能 |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | トランザクション能力が高く、高並行処理 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（デフォルト）/ "mysql" / "postgres"
use_global_db = false     # SQLite 僅かに：パッケージ内のグローバルデータベース data/config.db を使用する

[ErisPulse.storage.sqlite]     # backend = "sqlite" のみ有効
busy_timeout = 5000       # 書き込みロック待機上限（ミリ秒、PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" のみ有効
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
# charset = "utf8mb4"
# pool_min = 1
# pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" のみ有効
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
# pool_min = 1
# pool_max = 10
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| backend | string | sqlite | ストレージバックエンド：`sqlite` / `mysql` / `postgres`、切り替えでコード変更なし |
| use_global_db | boolean | false | SQLite 僅かに：プロジェクト独自のデータベースではなくパッケージ内のグローバルデータベースを使用する |
| storage.sqlite.busy_timeout | int | 5000 | SQLite 僅かに：書き込みロック待機上限（ミリ秒、PRAGMA busy_timeout）；値を大きくすると書き込みロックの待ち時間を長くする、変更後は再起動が必要 |
| storage.mysql.* | table | 上記 | MySQL 接続パラメータ（host / port / user / password / database / charset / pool） |
| storage.postgres.* | table | 上記 | PostgreSQL 接続パラメータ（host / port / user / password / database / pool） |

また、環境変数で上書きすることもできます（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 接続パラメータを変更した後はフレームワークを再起動する必要がある；接続プールの作成時に一時的な失敗は指数関数的に再試行する
> - バックエンドを切り替える前に検証スクリプトで自検査できる：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - トランザクション / ディアレクト / 自定義バックエンドなどの完全な説明は[ストレージバックエンド](../advanced/storage-backends.md)を参照

## Web サーバーとルーティング設定

Web サーバーとルーティング（`[ErisPulse.server]` / `[ErisPulse.router]`）の完全な設定項目——host / port / auto_start / ssl、CORS とセキュリティヘッダー（`router.cors.*` / `router.security.*`、変更には再起動が必要）、インターフェースのリクエスト制限（`router.rate_limit.*`、`rate_limit_trust_proxy` はリクエスト制限の鍵としてプロキシヘッダーか対向アドレスを決定し、リバースプロキシでデプロイする際は必ず確認する）——は[ルーティングシステム](../advanced/router.md)と[デプロイガイド](deployment.md)を参照してください。

## 交互会話設定

交互待機 / 会話の排他リースのパラメータ（`[ErisPulse.interaction]`、`checkpoint_ttl` 会話チェックポイントの有効期限）は[Conversation 多輪対話](../advanced/conversation.md)と[交互会話システム](../advanced/interaction.md)を参照してください。

## イベント設定

### コマンド設定

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = false
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| prefix | string | / | コマンドのプレフィックス |
| case_sensitive | boolean | true | 大文字小文字を区別するかどうか（`/Help` と `/help` は異なるコマンドとして扱う） |
| allow_space_prefix | boolean | false | スペースをプレフィックスとして許可するかどうか |
| must_at_bot | boolean | false | コマンドをトリガーするには@Botが必要かどうか（プライベートチャットは制限されない） |
| ignore_other_mentions | boolean | false | メッセージが他のアカウントをメンションした場合にコマンドに一致しないようにする。判定は self.user_id と self.account_id の2つの口径で行われる；メンションセグメントは user_id を持つもののみ（`@全員`などのブラスト式メンションは含まれない）、メンションされていない、または自分のアカウントをメンションしたメッセージは通常通り一致する；プライベートチャットは制限されない |

### メッセージ設定

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| ignore_self | boolean | true | 自分のメッセージを無視するかどうか |

> イベントの重複排除は3層で、各層は異なる重複を処理します：`event_dedupe`（framework、同じイベントIDの重複投递）→ `ignore_self`（本セクション、自分のメッセージ）→ `cross_account_policy`（framework、複数アカウントによる内容レベルのコピー）。各層の役割は[アダプターのコアコンセプト](../developer-guide/adapters/core-concepts.md)を参照してください。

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
| enabled | boolean | true | 自動で受信/送信メッセージを記録するかどうか（無効にすると書き込みを停止し、履歴は照会可能） |
| max_per_session | int | 50 | 1セッションに保持する条数（0 = このセッションの裁断を無効化） |
| ttl_hours | float | 168.0 | グローバル保持期間（時間、0 = 永久にクリーンアップしない） |
| self_echo | string | bot | 受信 bot 回声（`self.user_id == user_id`、OneBot の `report-self-message` など）の処理：`bot` = bot として記録し `meta.self_echo` を付与；`skip` = 記録しない；`user` = user として記録（旧動作） |

> 保持戦略のリスクと監査は [会話受信箱](../advanced/transcript.md) を参照してください。帰属フィールド（`sender` / `meta`）と送信先（`meta.module`）も同文書を参照してください。

## 国際化設定

```toml
[ErisPulse.i18n]
language = "auto"
```

| 設定項目 | 型 | デフォルト値 | 説明 |
|---------|------|---------|------|
| language | string | auto | フレームワーク内蔵テキストの表示言語。`auto` に設定するとシステム言語を自動検出、具体的なコード（`zh-CN`、`zh-TW`、`en`、`ja`、`ru`）に設定することも可能 |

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

# ファイルに即時保存
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` はデフォルトで遅延保存（約5秒ごとに一括保存）を使用し、`immediate=True` で即時保存されます。設定変更は `config.set` ライフサイクルイベントをトリガーします。

## スコープ設定（scope）

> [!NOTE]
> 本機能は ErisPulse **2.8.0+** が必要です。

スコープは「**どの範囲で有効か**」を宣言します——どのプラットフォーム / Bot / セッションでどのモジュールが有効か（① モジュール次元）、どのユーザー / グループ / Bot / アダプターのイベントを受信するか（② アイデンティティ次元）、モジュールがどの出力呼び出しを行うか（③ 出力次元）：

```toml
[ErisPulse.scope]
default_allow = true        # グローバルデフォルト（false = 明示的な拒否の厳格モード；出力次元には影響しない）
cache_size = 1024           # LRU キャッシュサイズ

# ① モジュール次元（優先度：セッション > Bot > プラットフォーム；項目は正確 / glob / re: 正則）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子級バインディングで merge = true の場合、低優先度の項目と逐次結合（デフォルトは全体の上書き）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② アイデンティティ次元（優先度：ユーザー > セッション > Bot > アダプター；各レベルは allow または deny のみを書く）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 該プラットフォームのすべてのイベントをエントランスで破棄

[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # ユーザーのキーは glob / re: 正則をサポート
deny = ["u_bad", "spam_*"]

# ③ 出力次元（デフォルトで全許可；ルールはインラインテーブル、項目は正確 / glob / re: 正則をサポート）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全ての送信を禁止
api = { allow = ["get_*"] }               # 検索系の標準APIのみを許可
request = { deny = true }                 # 要求の処理を禁止
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `scope.default_allow` | boolean | グローバルデフォルト：モジュール/アイデンティティがルールにヒットしない場合の許可/拒否（`true`） |
| `scope.cache_size` | integer | LRU キャッシュサイズ（デフォルト 1024） |
| `scope.platforms / bots / sessions` | table | ① モジュール3段階バインディング：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② アイデンティティ4段階バインディング：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ 出力ルール：`{allow=[...], deny=true|[...]}`（アクションは send / api / request） |

> 詳細と実行時 API（次元化 `sdk.scope.set_module()` / `set_identity()` / `set_action()`、判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`、および辞書式デフォルト `get()` / `set()` / `delete()`）は[スコープ（scope）](../advanced/scope.md)を参照してください。

## 統一イベントオーバーライド設定（event.overrides）

統一オーバーライドシステム：**イベントタイプごとに**任意のモジュールハンドラの動作をオーバーライドし、モジュールコードを変更せずに。OneBot12 標準タイプ（meta / message / notice / request）と拡張タイプ（command）それぞれに独自のオーバーライド可能なパラメータがあります：

```toml
[ErisPulse.event.overrides]

# message：テキストのトリガー条件（コード内の条件と AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "会話*"

# notice / request / meta：detail_type のホワイトリスト（項目は正確 / glob / re: 正則をサポート）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（拡張タイプ）：実装パラメータのオーバーライド（ユーザーが優先；無効化は acl deny を通る）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 仅框架主人（false 则放开开发者的主人限制）
hidden = true               # ヘルプリストから非表示
aliases = ["rs"]            # 生效别名

# acl（command 专属）：命令用户黑白名单（命令名支持 glob / re: 正则，精确键优先）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]  # 用户标识 "platform:user_id"
deny = ["onebot11:u_bad"]

# ACL デフォルト：未配置 ACL の命令を許可（true）/ 严格拒绝（false）
acl_default_allow = true
```

| 設定項目 | 型 | 説明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | テキスト条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | モジュールレベルのパラメータオーバーライド（`hidden = true` 等のスカラー） |
| `event.overrides.command.<module>.<command>` | table | コマンドレベルのオーバーライド（コマンドレベルが優先） |
| `event.overrides.acl.<command名>` | table | ユーザーのホワイト/ブラックリスト：`{allow=[...], deny=[...]}` |
| `event.overrides.acl_default_allow` | boolean | ACL デフォルト：ACL が設定されていないコマンドを許可（`true`）/ 严格拒绝（`false`） |

> 実行時 API（`from ErisPulse.Core.Event import overrides` 後、タイプごとのサブネームスペースで `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` など、または `sdk.Event.overrides` でアクセス）は [イベント処理入門 · イベントオーバーライド](../getting-started/event-handling.md#イベントオーバーライド不改モジュールコードで任意のイベントタイプの動作をオーバーライド) を参照してください。

## 次に進む

- **L1 パスに従って**：次のドキュメント [エラーのキャッチ](../advanced/errors.md) で、フレームワークをクラッシュさせないエラーハンドリングの書き方を学びます
- **TOML を手動で書きたくない**：`epsdk config` でインタラクティブな設定入力を行い、宣言的な設定項目を生成します。[CLI コマンドリファレンス · config](cli-reference.md#config) を参照してください
- **設定ファイルを変更したくない**：環境変数で設定項目を上書きし、[デプロイガイド](deployment.md) の Docker での使い方を参考にしてください