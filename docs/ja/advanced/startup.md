# スタートアップフローと手動制御

> [!TIP]
> **この記事を読むべきタイミング**：手動でスタートアップのフローを駆動し、カスタムの起動順序を設定する必要がある場合、または起動失敗をデバッグする場合です。それ以外の場合は飛ばしても、他の機能の使用に影響はありません。

ErisPulse の `await sdk.run()` / `await sdk.init()` は、一連のスタートアップフローを「一行のコード」に封じ込めています。しかし、部分的なロード、動的な登録、ホットプラグ、カスタムロード戦略の注入など、完全にカスタムのスタートアップフローが必要な場合は、このフローの内部で何が起こっているのか、および各ステップを手動で駆動する方法を理解する必要があります。

本文では、スタートアップフローを独立したステップに分解し、各ステップの役割と呼び出し順序を説明し、手動で完全なスタートアップを行うための例を示します。

> 本文では、[最初のロボット](../getting-started/first-bot.md)を実行し、`sdk.run(keep_running=True/False)` の2つのモードを理解していることを前提としています。本文は、`init()` **内部**のフローの分解、および `init()` / `init_task()` / `init_sync()` などのより低レベルなエントリポイントに焦点を当てています。

## SDKのトップレベルエントリ

`run()` の2つの `keep_running` モードに加えて、SDKはいくつかのより低レベルな初期化エントリを提供しています。これらは**非同期性、返り値、および例外のラップ**の点で異なります：

| エントリ | 非同期性 | 返り値 | 例外処理 | 適用場面 |
|------|--------|--------|----------|----------|
| `await sdk.run(True)` | 非同期、イベントループをブロック | `None`（終了時に自動 `uninit`） | モジュール/アダプタエラーは捕捉され、プロセスをクラッシュさせない | ロボットアプリケーション |
| `await sdk.run(False)` | 非同期、イベントループをブロックしない | `None`（自動アンインストールしない） | 同上 | 初期化後にカスタムロジックを実行する |
| `await sdk.init()` | 非同期、`await`が必要 | `bool` | コンポーネントの例外を内部で捕捉し、失敗時は `False` を返す | ライフサイクルを手動で制御する（`uninit()` と併用） |
| `sdk.init_task()` | 非同期、`Task`を返す、イベントループをブロックしない | `asyncio.Task` | `init()` と同じ | 別の初期化を並行実行する、またはイベントループが実行されていない場合 |
| `sdk.init_sync()` | **同期**、イベントループをブロック | `bool` | `init()` と同じ | コマンドラインスクリプト、イベントループのない同期エントリ |

> **よくある誤解**：`await sdk.init()` は `await sdk.run(keep_running=False)` と**等価ではない**。2つの違いは、① `init()` は `bool` を返す（失敗時は `False`）、`run()` は `None` を返す、② `init()` は初期化のみを行い、**自動アンインストールしない**、`run()` はイベントループ終了時に自動 `uninit()` を行う。したがって、手動でアンインストールやカスタムライフサイクルを制御する必要がある場合は、`init()` + `uninit()` を使用する。

## スタートアップフローチャート

`sdk.init()`（正確にはその内部の `Initializer.init()`）は、以下の順序でフレームワークを起動します：

```mermaid
flowchart TD
    A[0. 環境準備<br/>設定の読み込み / 例外処理] --> B
    B[1. 並列で発見とロード<br/>AdapterLoader.load / ModuleLoader.load<br/>内部で Finder.find_all を呼び出す] --> C
    C[2. アダプタの登録<br/>AdapterLoader.register_to_manager] --> D
    D[3. アダプタの起動<br/>adapter.startup] --> E
    E[4. モジュールの登録<br/>ModuleLoader.register_to_manager] --> F
    F[5. モジュールの初期化<br/>ModuleLoader.initialize_modules<br/>インスタンス化して sdk に登録] --> G
    G[6. ルーティングサーバーの起動<br/>router.start]
```

対応するコアコンポーネント：

| 層 | コンポーネント | 役割 |
|----|------|------|
| 発見 | `AdapterFinder` / `ModuleFinder` | `entry-points` からアダプタ/モジュールを**発見**する |
| ロード | `AdapterLoader` / `ModuleLoader` | 発見 + インポート + メタデータの読み取り + 有効/無効の判断、オブジェクトのリストを返す |
| 登録 | `*Loader.register_to_manager` | オブジェクトを対応するマネージャーに登録する |
| 管理 | `sdk.adapter` / `sdk.module` | アダプタ/モジュールのインスタンスを管理し、起動/停止のインターフェースを提供する |
| 初期化 | `ModuleLoader.initialize_modules` | モジュールのインスタンスを作成し、`sdk` に登録する（依存関係のトポロジカルソートを処理） |
| ルーティング | `sdk.router` | HTTP / WebSocket サーバー |

> **重要**：`Finder` と `Loader` は2つの層です。`Loader` は内部で `Finder` を保持しています（`AdapterLoader` は `AdapterFinder` を、`ModuleLoader` は `ModuleFinder` を持っています）。ほとんどの場合、`Loader` を使用するだけで十分です。`Finder` を個別に使用するのは、インポートせずに「リストだけを取得する」必要がある場合です。

## 各ステップの詳細

### 1. 発見層：Finder

Finder は「どのパッケージがアダプタ/モジュールを提供しているか」を発見するだけです。インポートやインスタンス化は行いません。

```python
from ErisPulse.finders import AdapterFinder, ModuleFinder

adapter_finder = AdapterFinder()
module_finder = ModuleFinder()

# すべてのインストール済みのアダプタ/モジュールの entry-points を検索
adapter_entries = adapter_finder.find_all()    # list[EntryPoint]
module_entries = module_finder.find_all()      # list[EntryPoint]

# 名前で個別に検索
entry = module_finder.find_by_name("MyModule")  # EntryPoint | None
```

各 `EntryPoint` は `.load()` で対応するクラスを取得できますが、通常は手動で呼び出す必要はありません。`Loader` が処理します。

#### 拡張ポイント：entry-points

Finder の発見プロトコルは Python の entry-points です。どのインストール済みのパッケージでも `pyproject.toml` で対応するグループを宣言すれば、インストール時に発見され、アンインストール時に消えます。フレームワークは以下のグループを公開しています：

| グループ | 発見元 | 登録内容 |
|------|--------|----------|
| `erispulse.adapter` | `AdapterFinder`（ロード時に読み取り） | アダプタクラス |
| `erispulse.module` | `ModuleFinder`（ロード時に読み取り） | モジュールクラス |
| `erispulse.driver.storage` | `create_storage()`（ストレージインスタンス作成前にスキャン、古いグループ `erispulse.storage.backends` と互換性あり） | ストレージバックエンドクラス |

カスタムストレージバックエンドの例では、パッケージはグループとインポートパスを宣言するだけです：

```toml
[project.entry-points."erispulse.driver.storage"]
mydb = "my_erispulse_backend:MyStorage"
```

```toml
# ユーザー側：1行の設定変更で有効化
[ErisPulse.storage]
backend = "mydb"
```

アダプタ / モジュールも同様にグループを宣言するだけで、詳細は [公開ガイド](../developer-guide/publishing.md) を参照してください。entry-points を通らない場合（実行時に動的に登録する場合）は、インポート後に直接登録関数を呼び出すことができます：

```python
from ErisPulse.Core.storage import register_storage_backend

from my_erispulse_backend import MyStorage

register_storage_backend("mydb", MyStorage)
```

ストレージバックエンドの完全な契約（基底クラス、方言、機能宣言、設定宣言）は [ストレージバックエンド](storage-backends.md) を参照してください。

### 2. ロード層：Loader

Loader は Finder の上に「インポート + メタデータの読み取り + 有効/無効の判断」を行います。

```python
from ErisPulse.loaders import AdapterLoader, ModuleLoader
from ErisPulse import sdk

adapter_loader = AdapterLoader()
module_loader = ModuleLoader()

# load() 内部：finder.find_all() を呼び出す → entry-point を順次処理 → 3タプルを返す
adapter_objs, enabled_adapters, disabled_adapters = await adapter_loader.load(sdk.adapter)
module_objs, enabled_modules, disabled_modules = await module_loader.load(sdk.module)
```

`load()` が返す3タプル：

| 返り値 | 意味 |
|--------|------|
| `objs` (`dict`) | 名称 → オブジェクト（アダプタクラス / モジュールラッパー） |
| `enabled` (`list[str]`) | 有効化された名称（設定で無効化されていない） |
| `disabled` (`list[str]`) | 無効化された名称 |

#### ロード失敗時の診断情報

モジュール/アダプタがロードまたは初期化段階で例外を投げた場合、フレームワークはそのコンポーネントをスキップして他のコンポーネントのロードを継続します。同時に**ユーザーのコードフレームの要約**が出力され、INFOレベルでエラー位置を特定できます。DEBUGレベルを上げる必要はありません。

```
[ERROR] [ModuleLoader] entry-point からモジュール MyModule のロードに失敗しました。スキップしました: 'NoneType' object has no attribute 'platform'
  → MyModule/Core.py:42 in on_load
      adapter = sdk.platform
  → AttributeError: 'NoneType' object has no attribute 'platform'
  → ヒント: ログレベルを DEBUG に上げて詳細なスタックを確認してください。モジュール MyModule の実装コードを確認してください。
```

診断情報は `ErisPulse.runtime.diagnostics` モジュールで生成され、フレームワークの内部フレームを自動的にフィルタリングして、ユーザーのコードフレームのみを出力します。カスタムロードロジックで再利用するには：

```python
from ErisPulse.runtime import log_diagnostic

try:
    risky_init()
except Exception as e:
    log_diagnostic(e)  # 自動的にユーザーのコードフレームを抽出して ERROR ログに書き込む
```

このモジュールには `extract_user_frame()`（構造化されたフレーム情報を返す）と `format_diagnostic_block()`（複数行のテキストを返す）という2つの低レベル関数もあります。

### 3. 登録層：register_to_manager

Loader が出力したオブジェクトをマネージャーに登録し、`sdk.adapter` / `sdk.module` がそれらを認識できるようにします。

```python
# アダプタの登録（全成功なら True を返す）
await adapter_loader.register_to_manager(enabled_adapters, adapter_objs, sdk.adapter)

# モジュールの登録
await module_loader.register_to_manager(enabled_modules, module_objs, sdk.module)
```

登録後、アダプタはアダプタマネージャーに登録され、モジュールはモジュールマネージャーに登録されますが、**まだ起動/インスタンス化されていません**。

### 4. アダプタの起動

```python
# 登録されたすべてのアダプタを起動
await sdk.adapter.startup()
# または特定のプラットフォームを指定
await sdk.adapter.startup("yunhu")
await sdk.adapter.startup(["yunhu", "telegram"])
```

> 登録 ≠ 起動。`register_to_manager` は登録のみ、`startup` はアダプタの `start()` を呼び出し、プラットフォームとの接続を確立します。

### 5. モジュールの初期化

モジュールはアダプタよりも1ステップ多く、**インスタンス化**して `sdk` に登録する必要があります（これにより `sdk.MyModule.xxx` で呼び出せるようになります）。このステップではモジュール間の依存関係の宣言とトポロジカルソートも処理されます。

```python
success = await module_loader.initialize_modules(
    enabled_modules, module_objs, sdk.module, sdk
)
```

インスタンス化に成功すると、モジュールは `sdk.<ModuleName>` に表示されます。

### 6. ルーティングサーバーの起動

```python
await sdk.router.start(
    host="0.0.0.0",
    port=8000,
    ssl_certfile=None,
    ssl_keyfile=None,
)
```

ルーティングサーバーはアダプタの Webhook / WebSocket コールバックを受信します。起動しないと、サーバーモードのアダプタはメッセージを受け取れません。

## 完全な手動起動の例

以下のコードは `await sdk.init()` のコアフローと**等価**ですが、各ステップを明示的に制御できるため、任意の段階でカスタムロジックを挿入できます：

```python
import asyncio
from ErisPulse import sdk
from ErisPulse.loaders import AdapterLoader, ModuleLoader

async def manual_startup():
    # 0. 環境準備（設定の読み込み、グローバル例外処理の登録）
    #    _prepare_environment は init() 内部の前置処理。手動フローでも先に呼び出す必要がある。
    #    そうでなければ Loader は設定を読めず、すべてのアダプタ/モジュールを無効化と誤認する。
    if not await sdk._prepare_environment():
        print("環境準備に失敗しました")
        return False

    # 1. ローダーの作成（内部でそれぞれ Finder を保持）
    adapter_loader = AdapterLoader()
    module_loader = ModuleLoader()

    # 2. 並列で発見とロード（init() 内部と同じ gather を使用）
    (adapter_objs, enabled_adapters, disabled_adapters), \
    (module_objs, enabled_modules, disabled_modules) = await asyncio.gather(
        adapter_loader.load(sdk.adapter),
        module_loader.load(sdk.module),
    )

    # 3. アダプタの登録
    await adapter_loader.register_to_manager(
        enabled_adapters, adapter_objs, sdk.adapter
    )

    # 4. アダプタの起動
    if enabled_adapters:
        await sdk.adapter.startup()

    # 5. モジュールの登録
    await module_loader.register_to_manager(
        enabled_modules, module_objs, sdk.module
    )

    # 6. モジュールの初期化（インスタンス化 + sdk への登録）
    if enabled_modules:
        await module_loader.initialize_modules(
            enabled_modules, module_objs, sdk.module, sdk
        )

    # 7. ルーティングサーバーの起動
    await sdk.router.start(host="0.0.0.0", port=8000)

    print("手動起動完了")
    return True

async def main():
    ok = await manual_startup()
    if ok:
        # ブロックして実行を維持（手動フローでは自動でブロックしない）
        await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
```

### いつ手動起動が必要か？

ほとんどの場合、**手動起動は不要**です。`await sdk.run()` が上記すべてを処理しています。手動起動は以下の場面で価値があります：

- **部分的なロード**：指定されたアダプタ/モジュールのみをロードし、他のものをスキップ
- **動的な登録**：条件に応じて実行時に新しいアダプタ/モジュールを登録
- **カスタム順序**：デフォルトのロード順序を変更したい（例：アダプタ起動前に特定のモジュールを起動）
- **戦略の注入**：Loader にカスタムの厳密モードマネージャー、ロード戦略などを注入
- **デバッグ/診断**：特定の段階で失敗した場合、手動で駆動して問題を特定

## 実行時の細かい制御

### ローカルプラグインのホットリロード

`sdk.enable_plugin_hot_reload()` はローカルプラグインディレクトリ（`plugins/`）のソースコード変更を監視し、自動でリロードします：
`epsdk run` で既に有効化されています。**`sdk.run()` で起動する場合**、プラグインのホットリロードが必要な場合は、`run()` の前に一度呼び出す必要があります（pipでインストールされたモジュール/アダプタには影響しません）：

```python
sdk.enable_plugin_hot_reload()
sdk.run()
```

`sdk.run()` で起動した後でも、実行時に各サブシステムを個別に制御できます。SDK全体を再起動する必要はありません。

### アダプタのホット起動/停止

```python
# 既存のアダプタを再起動（接続を修復し、他のプラットフォームに影響しない）
await sdk.adapter.shutdown("yunhu")
await sdk.adapter.startup("yunhu")

# 実行中に新しいプラットフォームを起動
await sdk.adapter.startup("telegram")

# 一時的に特定のプラットフォームをオフラインにする
await sdk.adapter.shutdown("telegram")
```

> `adapter.startup()` はアダプタが**マネージャーに登録されている**ことを要求します。登録は `init()`/`run()` 内部で行われるため、これは起動**後の**細かい制御です。

### ルーティングサーバー

```python
# 一時的に webhook サーバーをオフラインにする
await sdk.router.stop()

# 再起動（例：ポートを変更した場合）
await sdk.router.start(host="0.0.0.0", port=9000)
```

### モジュールのオンデマンドロード

```python
# モジュールを手動でロードする（おそらく遅延ロードのモジュール）
await sdk.load_module("MyModule")
```

## エレガントな終了

2.7.0から、`sdk.shutdown()` は**プログラムによるエレガントな終了**を提供します。終了イベントを設定し、`await sdk.run(keep_running=True)` で待機しているメインループが返り、`uninit()` によるリソースのクリーンアップがトリガーされます。

```python
# 任意のコルーチンで呼び出すことで、エレガントな終了をトリガー（run() が返り、自動で uninit() が実行される）
sdk.shutdown()
```

典型的な用途：

```python
async def shutdown_after_idle():
    await asyncio.sleep(3600)
    sdk.shutdown()  # 1時間空きの後にエレガントに終了
```

**シグナル処理**：`run()` 内部で `SIGTERM` / `SIGHUP` ハンドラが登録され、システムシグナルをエレガントな終了に変換します。コンテナ編成（Docker `docker stop`）や `systemd` でサービスを停止する場合、プロセスは `uninit()` のクリーンアップを完了した後に強制終了されます。また、`SIGUSR1` ハンドラが登録され、プロセス内でのソフトリスタート（`sdk.restart()`）に変換されます。`epsdk restart` は、PID 1 のコンテナインスタンス（終了するとコンテナも終了するため、外部から再起動できない）に対してこのシグナルを送り、コンポーネントのホットリロードをトリガーします。`SIGUSR1` ホットリスタートチャンネルは ErisPulse **2.12+** が必要です。

- Windows では `loop.add_signal_handler` がサポートされていないため、シグナルハンドラは自動的に無視されます（`sdk.shutdown()` または Ctrl+C で終了をトリガーできます）
- `sdk.shutdown()` を繰り返し呼び出しても安全です（イベントが設定された後は無操作になります）

## アンインストールフロー

起動の逆操作は `await sdk.uninit()` です。これは逆順でクリーンアップを行います：

1. すべてのアダプタをシャットダウン（`adapter.shutdown()`）
2. すべてのモジュールをアンロード
3. すべてのイベントハンドラをクリーンアップ
4. マネージャーと SDK 上のモジュール属性をクリーンアップ

手動起動の場合は、終了前に `uninit()` を呼び出してエレガントな終了を保証してください：

```python
try:
    await asyncio.Event().wait()   # 実行を維持
finally:
    await sdk.uninit()
```

## リスタート

SDK には2つのリスタート方法があり、自分でアンインストールする必要はありません。フレームワークが自動で処理します：

| 方法 | 呼び出し | 行動 | 適用場面 |
|------|------|------|----------|
| ホットリスタート | `await sdk.restart()` | 同一プロセス内で**コンポーネント層のコードリロード**：全モジュールは統一されたリロードパイプラインを経る（全体の構文検証 / スナップショットロールバック / アイデンティティ確認）、アダプタはまず entry-point を再発見（実行中に新しくインストール/アンインストールされたアダプタも即座に有効化）してから順番にコードリロード | pip でコンポーネントをアップデート/インストールした後にコードを有効化する、モジュールのホットアップデート |
| ハードリスタート | `await sdk.hard_restart()` | `uninit()` の後に**終了コード 42**でプロセスを終了し、外部監督者が新しいプロセスを起動する | フレームワーク自体のアップデート（アップデート後のフレームワークコードは新しいプロセスでのみ有効）、C 拡張の副作用、リソースリークの疑いがある場合 |

```python
# ホットリスタート：コンポーネント層のコードリロード（最も一般的；pip で新しくインストールされたアダプタも起動される）
await sdk.restart()

# ハードリスタート：プロセスを終了し、外部監督者が再起動する（下記「監督者ガイド」を参照）
await sdk.hard_restart("sdk self-update")  # 任意の理由を監督者に表示
```

> **2点注意**：
> 1. これらのメソッドはバックグラウンドタスクで実行され、**リスタートタスクがスケジュールされたことを示す `True` を即座に返す**。リスタートが完了したことを示すものではない。実際のリスタートはバックグラウンドで行われ、現在のイベントチェーンを中断しない。
> 2. `hard_restart()` の仕組みは：アンインストールして設定を書き込み、**終了コード 42**（`HARD_RESTART_EXIT_CODE`）でプロセスを終了する。**自身では新しいプロセスを起動しない**。終了コード 42 が監督者によって検出された後、監督者が新しいプロセスを起動する必要がある。`python main.py` で直接実行し、監督者がいない場合、終了コード 42 でプロセスが終了し、**自動で再起動しない**（フレームワークは「監督者が検出されない」と警告を出す）。

> **ホットリスタートの排他とマージ**（2.11.1 以降）：すべてのホットリロード操作（単一モジュールリロード / 全体リロード / アダプタリロード / スリープ / 新しいプラグインのホットロード）は完全に排他的である。保存の嵐で連続してトリガーされても、並列に実行されることはない。進行中のリスタートに新しいリクエストが届いた場合、自動でマージされる（通常のリロード中でも同じようにマージ・キューイング）。完了後、最大1回の補完実行が行われる。保存時に構文エラーのあるファイルを保存した場合、全リロードはアンインストール前に**一括の構文検証**で拒否される（一度にエラーのあるファイルと行番号を一覧表示）。アダプタ層はそのリロードをスキップし、`restart` は失敗と判定される。すべての古いインスタンスはサービスを継続する。修正後、再度 `restart` すればよい。

### ハードリスタートが必要な場面

ホットリスタートは、pip でコンポーネントをアップデート/インストール、モジュールコードのホットアップデート、**実行中に新しくインストールされたアダプタ**を含む、ほとんどの場面をカバーしている。以下の場面ではハードリスタートが必要です：

- **フレームワーク自体のアップデート**：ErisPulse 本体をアップデートした後、新しいフレームワークコードは新しいプロセスでのみ有効になる（Python は既にロードされたフレームワークコードを再インポートしない）。
- **バイナリライブラリ（C拡張）の副作用**：ホットリスタートは同一プロセス内で行われるため、C 拡張、開いたファイルディスクリプタ、スレッドなどのプロセスレベルのリソースを解放できない。ハードリスタートは新しいプロセスを起動し、これらの副作用を完全にクリアする。
- **リソースリークの調査**：メモリやハンドルのリークが疑われる場合、ハードリスタートはクリーンな環境を取得できる。

> ダッシュボード管理パネルの「フレームワークリスタート」機能は、内部で `hard_restart()` を呼び出しています。

### 終了コード 42 の契約

ハードリスタートはプロセス間の協力：**SDK が終了（コード 42）、監督者が起動する**。

| 役割 | 行動 |
|------|------|
| SDK（ハードリスタートされるとき） | `uninit()` → 設定を書き込む → 硬リスタートのマーク（理由 / PID、監督者に表示）を書き込む → `os._exit(42)` |
| 監督者 | 子プロセスの終了コードが 42 かを検出 → 硬リスタートの理由を表示 → 同じコマンドで再起動する |

> `sdk.is_supervised()` は、現在のプロセスが監督者によって起動されたかどうかをクエリできる。CLI `run` コマンドで起動された子プロセスには、自動的に `ERISPULSE_SUPERVISED` 環境変数が注入される。systemd / Docker などの外部監督者は注入しないため、`is_supervised()` は `False` を返し、この場合ハードリスタート後に「監督者が検出されない」と警告が出る。

### 監督者ガイド

監督者を選択して、ハードリスタートを実際に有効化する：

#### 1. CLI run コマンド（開発/簡単なデプロイ、推奨）

`epsdk run main.py` は内部的に監督ループを備えている：子プロセスの終了コードが 42 かを検出 → すぐに再起動（理由を表示）；他の異常終了コードは指数バックオフで自動リトライ；`Ctrl+C` はまずエレガントに子プロセスを終了（コード 0 は正常終了と見なされ、再起動されない）。

```bash
epsdk run main.py
```

`epsdk run --reload`（開発用ホットリロードモード、2.11.1 以降）も「監督プロセス + 重載ワーカープロセス」の構造を採用している：ワーカー内で `.py` ファイルが保存されると**コンポーネントレベルのリロード**（フレームワーク全体のリスタートではない）がトリガーされる；ハードリスタートは監督プロセスが新しいワーカーを起動して行われ、フレームワークをアップデートした後、新しいコードが即座に有効化される。

#### 細かい重載判定（2.12+）

`.py` ファイルの変更を実行時のソースコードの所有者に基づいて最小単位の重載に選択し、パス文字列の推測に頼らない：

| 変更ファイル | 処理 |
|----------|------|
| プラグインディレクトリ（`ErisPulse.framework.plugins_dir`）内 | プラグインのホットリロード watcher が処理、dev watcher は重複実行しない |
| 既にロードされたモジュールのソースコード（`pip install -e` と site-packages 含む） | `sdk.reload_module(モジュール名)` |
| 既に登録されたアダプタのソースコード | `sdk.reload_adapter(プラットフォーム名)` |
| 入口スクリプト | プロセスレベルのリスタート（終了コード 42、監督者が再起動） |
| フレームワーク自身のソースコード（`ErisPulse` パッケージ内） | プロセスレベルのリスタート |
| 複数の所有者に一致する / 所有者が不明な場合 | 保守的にプロセスレベルのリスタート |

`epsdk upgrade` などの一括アップデートの場面では、`sdk.reload_all_modules()` を使用して、依存関係のトポロジカル順序で一度にすべての登録済みモジュールをリロードできる（単一モジュールの失敗はスキップし、ロールバックしない）。スクリプトモード（`epsdk run main.py --reload`）では、スクリプトワーカー化しない：スクリプト子プロセス内に dev watcher を掛けて、`component_reload_pid` を `.erispulse/runtime.json` に書き込む。親プロセスはこのマークを見て、モジュール/アダプタ/プラグインの変更は子プロセスに委譲し、スクリプトやフレームワークのソースコードの変更のみがスクリプトプロセスのリスタートを引き起こす。

#### 2. systemd（Linux サーバー）

`RestartForceExitStatus=42` を設定して、終了コード 42 もリスタートをトリガーする（デフォルトの `on-failure` は非ゼロコードのみ有効）：

```ini
[Service]
ExecStart=/usr/bin/python3 /opt/mybot/main.py
Restart=on-failure
RestartForceExitStatus=42
RestartSec=2
User=mybot
```

#### 3. Docker / docker-compose

コンテナ内の PID 1 はアプリケーションプロセスであり、終了コード 42 でコンテナが終了する。`restart` ポリシーを使って自動的に再起動する：

```yaml
services:
  bot:
    build: .
    restart: unless-stopped   # 42 を含むすべての終了コードで再起動
```

> コンテナ内で `epsdk restart` は PID 1 インスタンスに対して SIGUSR1 を送り、プロセス内でのホットリスタートを行う。プロセス全体のリスタートは `restart` ポリシーが担う。[デプロイ → コンテナ内リスタート](../user-guide/deployment.md#コンテナ内リスタートpid-1-インスタンス)を参照。

#### 4. PM2（Node 生態系の運用）

```bash
pm2 start main.py --name mybot --interpreter python3
# 42 は終了コードとして扱われ、PM2 はデフォルトで再起動する。再起動の遅延を設定
pm2 set mybot.restart_delay 2000
```

#### 5. supervisord

```ini
[program:mybot]
command=python3 /opt/mybot/main.py
autorestart=true
exitcodes=0,2,42    # 42 も「正常終了」扱いで再起動
```

#### 6. 純 Python のカスタム監督者

```python
import subprocess, sys, time

while True:
    p = subprocess.Popen([sys.executable, "main.py"])
    code = p.wait()
    if code == 42:          # ハードリスタート要求
        time.sleep(0.5)
        continue
    if code == 0:           # 正常終了
        break
    time.sleep(3)           # 異常終了、退避して再試行
```

> **監督者がいない場合の動作**：`python main.py` で直接実行した場合、`hard_restart()` を呼び出すとプロセスはコード 42 で終了し、再起動しない。この場合は上記のいずれかの監督者を接続する必要がある。

## 関連ドキュメント

- [最初のロボットを作成する](../getting-started/first-bot.md) - `keep_running` 2つの基本モードの入門
- [ライフサイクル管理](lifecycle.md) - `core.init.start` / `core.init.complete` などの起動イベントを監聴
- [遅延ロードシステム](lazy-loading.md) - モジュールの遅延ロードメカニズムと `load_module`