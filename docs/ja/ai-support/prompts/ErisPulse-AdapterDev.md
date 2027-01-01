以下是 ErisPulse SDK 适配器开发文档（知识库）。请基于文档内容回答；
文档未覆盖的 API 以 SDK 源码 docstring 为准，不要编造不存在的接口或行为。


---



=================
ErisPulse 适配器开发指南
=================




====
框架理解
====


### 架构概览

# アーキテクチャ概要

> [!TIP]
> **この記事を読むタイミング**：フレームワークが背後で何をしているのか、1 つのメッセージがどのように流れるのか、モジュールがどのような順序で初期化されるのか、ホットリロード時に何が起こるのか、または「フレームワークがなぜそのように振る舞うのか」を理解したいときに読んでください。ハンドラを書くだけなら [イベント処理の入門](getting-started/event-handling.md) で十分です。必要なければ飛ばしてください。

ユーザーが送信したメッセージがロボットに返信されるまで、メッセージはアダプタ変換、ミドルウェア、スコープフィルタリング、優先度スケジューリングといった数段階を経ます。モジュールも起動時にすべて読み込まれるわけではありません。この記事では、このチェーンを図で明確に描き、各段階で何ができるかを説明します。

## SDK のコアアーキテクチャ

下図は、SDK のコアモジュールの構成とその関係を示しています：

```mermaid
graph TB
    SDK["sdk<br/>統一エントリーポイント"]

    SDK --> Event["Event<br/>イベントシステム"]
    SDK --> Lifecycle["Lifecycle<br/>ライフサイクル管理"]
    SDK --> Logger["Logger<br/>ログ管理"]
    SDK --> Storage["Storage / env<br/>ストレージ管理"]
    SDK --> Config["Config<br/>設定管理"]
    SDK --> AdapterMgr["Adapter<br/>アダプタ管理"]
    SDK --> ModuleMgr["Module<br/>モジュール管理"]
    SDK --> Router["Router<br/>ルーティング管理"]
    SDK --> Client["Client<br/>HTTP クライアント"]
    Event --> Command["command"]
    Event --> Message["message"]
    Event --> Notice["notice"]
    Event --> Request["request"]
    Event --> Meta["meta"]
    Event --> Conversation["Conversation<br/>分岐 + 永続化"]

    AdapterMgr --> BaseAdapter["BaseAdapter"]
    BaseAdapter --> P1["云湖"]
    BaseAdapter --> P2["Telegram"]
    BaseAdapter --> P3["OneBot11/12"]
    BaseAdapter --> PN["..."]

    ModuleMgr --> BaseModule["BaseModule"]
    BaseModule --> CM["カスタムモジュール"]

    BaseAdapter -.-> SendDSL["SendDSL<br/>メッセージ送信"]
```

### コアモジュールの説明

| モジュール | 説明 |
|------|------|
| **Event** | イベントシステム。command / message / notice / request / meta の 5 種類のイベント処理と、Conversation 多輪対話機能を提供します。|
| **Adapter** | アダプタマネージャー。複数のプラットフォーム用アダプタの登録、起動、停止を管理します。|
| **Module** | モジュールマネージャー。プラグインの登録、ロード、アンロードを管理し、依存関係の宣言とトポロジカルソートをサポートします。|
| **Lifecycle** | ライフサイクルマネージャー。イベント駆動のライフサイクルフックを提供します。|
| **Storage** | SQLite を基にしたキー値ストレージシステム。一般的な SQL チェーン式クエリをサポートします。|
| **Config** | TOML 形式の設定ファイルを管理します。|
| **Logger** | モジュール化されたログシステム。サブロガーをサポートします。|
| **Router** | HTTP/WebSocket ルーティング管理。抽象層を介して下層バックエンド（現在は FastAPI + Uvicorn）をカプセル化し、デコレータールーティング、ミドルウェア、グループ、リクエスト制限、CORS をサポートします。|
| **Client** | 統一 HTTP/WS クライアント（2.8.0 以前は `HttpClient` で、互換性のエイリアスを保持）。抽象層を介して下層リクエストライブラリ（現在は aiohttp）をカプセル化し、リクエスト統計、リトライ、ログ、WebSocket クライアント、ErisPulse の例外体系等功能を提供します。クライアントとサーバーの WebSocket は `WebSocketConnectionBase` 基底クラスを共有します。|

## 初期化の流れ

下図は `sdk.init()` の完全な初期化プロセスを示しています：

```mermaid
flowchart TD
    A["sdk.init()"] --> B["実行環境の準備"]
    B --> B1["設定ファイルのロード"]
    B1 --> B2["グローバル例外処理の設定"]
    B2 --> C["アダプタ & モジュールの発見"]
    C --> D{"並列でロード"}
    D --> D1["PyPI からアダプタをロード"]
    D --> D2["PyPI からモジュールをロード"]
    D1 & D2 --> E["アダプタの登録"]
    E --> E1["アダプタの起動"]
    E1 --> F["モジュールの登録"]
    F --> F1{"依存関係の検証"}
    F1 -->|"依存が不足"| F2["モジュールをスキップして警告を記録"]
    F1 -->|"依存が満たされる"| F3["トポロジカルソート<br/>（Kahn アルゴリズム + 優先度）"]
    F3 --> G["順序にモジュールを初期化<br/>（インスタンス化 + on_load）"]
    F2 --> G
    G --> H["ルーティングサーバーの起動"]
    H --> K["実行準備完了"]
```

### 初期化段階の詳細

> 完全な初期化の流れを分解した（Finder / Loader / Manager / Router）、下層のエントリーポイント（`init()` / `init_task()` / `init_sync()`）と手動での完全起動については [起動プロセスと手動制御](advanced/startup.md) を参照してください。

## イベント処理のフロー

下の図は、プラットフォームからハンドラへのメッセージの完全な流れを示しています。

```mermaid
flowchart LR
    A["プラットフォームの元のメッセージ"] --> B["アダプタが受信"]
    B --> C["OneBot12 標準に変換"]
    C --> D["adapter.emit()"]
    D --> E["ミドルウェアチェーンを実行"]
    E --> F{"イベントの配信"}
    F --> G1["command<br/>コマンドハンドラ"]
    F --> G2["message<br/>メッセージハンドラ"]
    F --> G3["notice<br/>通知ハンドラ"]
    F --> G4["request<br/>リクエストハンドラ"]
    F --> G5["meta<br/>メタイベントハンドラ"]
    G1 & G2 & G3 & G4 & G5 --> H["ハンドラのコールバックを実行"]
    H --> I["event.reply()<br/>SendDSL経由で返信"]
    I --> J["アダプタがプラットフォームに送信"]
```

### イベント処理の詳細なフロー

上記の図は「結果」です。下に `adapter.emit()` を分解して、フレームワークが**背後で何をしたか**を説明します。これは3層の配信フローです。

```mermaid
sequenceDiagram
    participant P as プラットフォーム
    participant A as アダプタバス層<br/>AdapterManager.emit
    participant T as ハンドラ Task 層<br/>_dispatch_handler_task
    participant E as Event モジュール層<br/>_process_event

    P->>A: ネイティブイベント
    A->>A: platform/type/detail_type + 原始フィールドの抽出
    A->>A: [Recv] 受信ログ
    A->>A: lifecycle.adapter.event.receive（最も初期のフック）
    A->>A: self フィールドの処理（meta 分岐 / Bot 自動登録）
    A->>A: ミドルウェアチェーン（直列、イベントデータを変更可能）
    A->>A: handler の収集（具体的なタイプ + ワイルドカード *）
    A->>A: 身元認証 + スコープフィルタリング（Task の作成前に、無視/スキップ）
    A->>T: asyncio.create_task（fire-and-forget）
    A->>A: lifecycle.adapter.event.dispatched（最後のフック）
    T->>T: 並行信号量の取得（デフォルト上限 64）
    T->>E: Event モジュールに登録されたハンドラを呼び出す
    E->>E: lifecycle.event.pre_process
    E->>E: ignore_self（メッセージイベントではデフォルトで自身を無視）
    E->>E: 優先度順にグループ化：高→低、グループ間は直列、グループ内は並列
    E->>E: グループ内のコピーを実行 + フィールドのマージ（競合警告）
    E->>E: グループ後、stop() でチェックして、より低い優先度をブロック
    T->>T: スローログ（framework.handler_slow_threshold を超えると警告、デフォルト 10s；wait_reply 時間はホワイトリスト）
```

**フレームワークが何をしたか、そしてあなたが介入できるポイント：**

| 階段 | フレームワークが何をしたか | 介入できるポイント |
|------|-------------|-----------|
| 受信 | 標準フィールドを抽出し、`{platform}_raw` の原始データを保持；`[Recv]` ログを記録 | `adapter.event.receive` を監視して初期イベントを取得 |
| self フィールド | meta イベントは connect/disconnect/heartbeat 分岐を経る；通常イベントでは Bot を自動登録し、`adapter.bot.online` をトリガー | `adapter.bot.online` / `bot.offline` を監視 |
| ミドルウェア | **直列**に実行し、戻り値が None でなければイベントデータを置き換え | ミドルウェアを登録してイベントを変更/ブロック |
| 分発と収集 | 先に具体的なタイプのハンドラを取得し、次に `*` ワイルドカードハンドラを取得 | — |
| 身元次元 | 分発の入口はユーザー > 会話 > Bot > アダプタの順に判定し、`scope.is_identity_allowed` でイベントの受信を決定し、**拒否された場合はイベント全体を無視** | `ErisPulse.scope.identity` をバインド |
| スコープフィルタリング | モジュールの所有者に基づき `scope.is_allowed` を判定（会話レベル > Bot レベル > プラットフォームレベル）、**不通過の場合は静かにスキップ** | スコープのホワイトリスト/ブラックリストを設定 |
| スケジューリング | 各マッチするハンドラごとに独立した `asyncio.Task` を作成し、`emit()` はハンドラの完了を待たずに即座に返却 | — |
| 優先度 | 高優先度のグループから先に実行；**グループ間は直列、グループ内は並列**（グループ内のハンドラはイベントのコピーを持ち、フィールドをマージし、競合時は WARNING が表示） | `@command(..., priority=N)` / 登録時に priority を指定 |
| ブロック | 各グループの処理後に `event.is_stopped()` をチェックし、一致すれば**より低い優先度のハンドラは実行されない** | `event.mark_processed(stop=True)` / `event.done()` |

> **よくある誤解**：
> 1. **スコープフィルタリングは静かに無視される** — フィルタリングされたハンドラはエラーもレスポンスもせず、TRACE レベルのログ（`core.scope.denied`）にのみ表示される。「私のモジュールがメッセージを受け取っていない」場合は、まずスコープのバインディングを確認してください。
> 2. **ハンドラは天然に並列実行される** — フレームワークは各ハンドラに独立した Task を作成しているため、**自分で `asyncio.create_task` をラップする必要はない**。
> 3. **同じ優先度のグループ内はブロックされない** — `mark_processed(stop=True)` はより低い優先度のグループをブロックするだけで、同じグループ内の既に並列実行されているハンドラは途中で中断されない。
> 4. **スローログの閾値は設定可能** — ハンドラの処理時間が `ErisPulse.framework.handler_slow_threshold`（デフォルト 10 秒、ホットアップデートで有効）を超えると、ログに WARNING が表示される（`wait_reply` の待機時間は処理時間から除外される）が、処理は中断されない。イベントハンドラとライフサイクルフックはこの閾値を共有する。

> スコープ（scope）のモジュール次元の3段階バインディング、身元認証と出力制限の詳細は [スコープ（scope）](advanced/scope.md) を参照してください。イベントスコープのテキストフィルタリングとコマンドユーザー ACL は [イベント処理の入門](getting-started/event-handling.md) を参照してください。並列上限の設定は [設定ガイド](user-guide/configuration.md#フレームワーク設定) を参照してください。

## ライフサイクルイベント

下図はフレームワーク各コンポーネントのライフサイクルイベントの発生順序を示しています：

```mermaid
flowchart LR
    subgraph Core["コア"]
        direction LR
        C1["core.init.start"] --> C2["core.init.complete"]
    end

    subgraph AdapterLife["アダプタ"]
        direction LR
        A1["adapter.start"] --> A2["adapter.status.change"] --> A3["adapter.stop"] --> A4["adapter.stopped"]
    end

    subgraph ModuleLife["モジュール"]
        direction LR
        M1["module.load"] --> M2["module.init"] --> M3["module.unload"]
    end

    subgraph BotLife["Bot"]
        direction LR
        B1["adapter.bot.online"] --> B2["adapter.bot.offline"]
    end

    Core --> AdapterLife
    AdapterLife --> ModuleLife
    AdapterLife -.-> BotLife
```

### ライフサイクルイベントの監視

> 完全なイベント監視方法（`lifecycle.on()` / `once()` / `has_handlers()`）、すべてのライフサイクルイベントリストとデータ形式は [ライフサイクル管理](advanced/lifecycle.md) を参照してください。

## モジュールのロード戦略

ErisPulse は 3 つのモジュールロード戦略をサポートし、`get_load_strategy()` が返す `ModuleLoadStrategy` によって宣言されます：

```mermaid
flowchart TD
    A["モジュールを ModuleManager に登録"] --> B{"ロード戦略"}
    B -->|"lazy_load = true<br/>+ activate_on が宣言されている"| C["ModuleActivator 代理を作成"]
    B -->|"lazy_load = true<br/>activate_on がない"| D["LazyModule 代理を作成"]
    B -->|"lazy_load = false"| E["即時インスタンスを作成"]
    C --> F["イベント/コマンド stub をディスパッチャに登録"]
    F --> G["sdk 属性にマウント"]
    G --> H["イベント到着時にアクティベーションをトリガー"]
    H --> I["インスタンス化 + on_load() + stub の登録解除"]
    D --> J["sdk 属性にマウント"]
    J --> K["最初の属性アクセス時に初期化"]
    E --> L["on_load() を呼び出す"]
    L --> M["sdk 属性にマウント"]
```

> 詳細は [遅延ロードシステム](advanced/lazy-loading.md)、[ライフサイクル管理](advanced/lifecycle.md) およびモジュールのドキュメントを参照してください。

### イベント駆動遅延アクティベーション（`activate_on`）のトリガーアーキテクチャ

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

`activate_on` を使用すると、モジュールは**最初のマッチするイベント/コマンドが到着した時点で**初めてロードされ、常駐メモリを避けることができ、同時にイベントのロスも防げます：

```mermaid
flowchart LR
    subgraph Declare["モジュールの宣言"]
        S1["get_load_strategy() が<br/>ModuleLoadStrategy(activate_on=...) を返す"] --> S2["activate_on の構文：<br/>str / dict / list を自由に混ぜられる"]
        S2 --> S2a["'message' → イベントタイプレベル"]
        S2 --> S2b["{'notice': 'group_member_increase'}<br/>→ タイプ + detail_type"]
        S2 --> S2c["{'command': 'roll'}<br/>→ コマンドトリガー（簡略/リスト）"]
        S2 --> S2d["{'command': {'name': 'dice', 'help': ...,<br/>'aliases': [...], 'hidden': ...}}<br/>→ コマンドトリガー（dict 声明）"]
    end

    subgraph Runtime["実行時"]
        R1["ModuleActivator が stub を登録"] --> R1a["イベント stub → message/notice/request/meta マネージャー<br/>優先度 ACTIVATION_STUB_PRIORITY（極低）"]
        R1 --> R1b["コマンド stub → コマンドマネージャー<br/>占位コマンド（help/usage/group/aliases/hidden のミラーリング）"]
        R1a --> R2{"イベント到着がトリガー"}
        R1b --> R2
        R2 --> R3["owner によるスコープフィルタリング"]
        R3 --> R4["asyncio.Lock による重複アクティベーション防止"]
        R4 --> R5["モジュールのインスタンス化 + on_load() の呼び出し"]
        R5 --> R6["すべての stub の登録解除"]
        R6 --> R7["イベントを真のハンドラに転送"]
    end

    Declare --> Runtime
```

**トリガの意味の要点：**

> 完全な `activate_on` 構文（str / dict / list）、コマンド dict 声明、占位コマンド help のフォールバックチェーン、スコープフィルタリング、失敗の意味については [遅延ロードシステム](advanced/lazy-loading.md#イベント駆動遅延アクティベーションactivate_on) を参照してください。

## ローカルプラグインフォルダの構造

> [!NOTE]  
> この機能は ErisPulse **2.8.0+** が必要です。

ローカルプラグイン（`plugins/` ディレクトリ）は、パッケージ化して公開する必要がなく、フレームワークの起動時に自動的に発見・読み込みが行われます。

```mermaid
flowchart TD
    A["プロジェクトの plugins/ ディレクトリ<br/>（ErisPulse.framework.plugins_dir、複数ディレクトリ対応）"] --> B{"PluginFolderLoader.discover()"}
    B --> C["単一ファイル：dice.py → プラグイン名 = ファイル名"]
    B --> D["パッケージ形式：weather/（__init__.py を含む）→ プラグイン名 = ディレクトリ名"]
    B --> E["無視対象：__pycache__ / _ で始まる / .py でない / __init__.py がないディレクトリ"]
    C --> F["モジュールのインポート（spec_from_file_location）"]
    D --> G["モジュールのインポート（sys.path + import_module）"]
    F --> H["モジュールクラスの識別：Main（BaseModule のサブクラス）を優先し、なければ最初のサブクラス"]
    G --> H
    H --> I["entry-point と一致する moduleInfo の構築"]
    I --> J["ModuleLoader.load() によるマージ<br/>ローカルのもので PyPI に同名のインストールパッケージを上書き"]
    J --> K["インストールパッケージモジュールと共用：<br/>有効状態 / スコープ / meta / i18n / コンテキスト"]
```

**規約と特性：**

- プラグイン名の取得方法：単一ファイルはファイル名、パッケージ形式はディレクトリ名
- ローカルプラグインは `moduleInfo.meta.source == "plugin_folder"` であり、PyPI にインストールされたパッケージモジュールとシームレスに共存可能
- 同名の場合はローカルのもの優先（ローカルの上書きによるデバッグが可能）、無効化された場合、同名の entry-point 条目も同時に削除
- プラグイン名はトップレベルのモジュール名となる：標準ライブラリのモジュールや、他のソースから既にインポートされたモジュールと同名の場合は、読み込みを拒否し警告を出力（前者はグローバルに標準ライブラリを覆い隠すことになるため、後者は別のモジュールが戻ってくる）
- プラグインと同じディレクトリ内にある補助モジュール（`_` で始まる `.py` ファイル、プラグインが import しているもの）は、プラグインの purge（アンロード）やホットリロード時に `sys.modules` から削除され、リロード時には再びディスク上の新しいコードをインポートする

## モジュールのホットリロードアーキテクチャ

ホットリロードは**すべてのモジュールソース**に対して一貫した動作をします：ローカルプラグイン（`plugins/` ディレクトリ）、ランタイム登録（`sdk.module.register()`）、PyPI でインストールされたモジュールなど、すべて `sdk.reload_module()` / `sdk.module.reload()` でホットリロードが可能です。**デフォルトでは全量リロード**（トップレベルのパッケージ名で `import` キャッシュをクリアし、依存者コードを再インポート。`full=False` は軽量な回避手段）が行われます。`sdk.reload_all_modules()` / `sdk.module.reload_all()` を使用すれば、登録済みのすべてのモジュールを一度に全量リロードできます（pip で一括アップデート後に呼び出すことで、すべての変更が反映されます）。

```mermaid
flowchart TD
    A["sdk.enable_plugin_hot_reload()<br/>（自動モニタリング、ローカルプラグインディレクトリのみ）"] --> B["PluginReloadWatcher の起動"]
    B --> C["PollingObserver（バックグラウンドの守護スレッド）<br/>定期的に .py ファイルの mtime を比較"]
    C --> D{"プラグインファイルが変更されたか？"}
    D --> E["変更のデューディレイ（デフォルト1秒）"]
    E --> F["_handle_change でプラグイン名を解析<br/>（単一ファイル / パッケージ形式）"]
    F --> G["asyncio.run_coroutine_threadsafe<br/>イベントループにスケジュール"]
    G --> H["sdk.reload_module(name, full=True がデフォルト)<br/>（任意のモジュールに対して手動で呼び出してもOK）"]
    H --> I["構文検証（各ファイルの解析）<br/>失敗するとリロードを拒否し、古いインスタンスが引き続きサービスを提供"]
    I --> J["古いインスタンルをアンロード（on_before_unload → on_unload）<br/>依存者を収集して連鎖リロードの準備"]
    J --> K{"モジュールのソースは？"}
    K -->|"plugin_folder"| L["登録とプラグイン sys.modules をクリア<br/>plugins/ ディレクトリを再スキャン"]
    K -->|"runtime ランタイム登録"| M["定義されたモジュールでキャッシュをクリアし再インポート<br/>クラス名で再取得（__main__ 守護）"]
    K -->|"PyPI インストールパッケージ"| N["登録のクリア + top_level でパッケージのクリア<br/>sys.modules のサブツリーと __pycache__ のバイトコード<br/>（メタデータが欠落している場合、古いモジュールオブジェクトのトップレベルセグメントでバックアップ）<br/>インポートキャッシュをリフレッシュして entry-point を再チェック"]
    L --> O["再登録 + 再ロード"]
    M --> O
    N --> O
    O --> P["sdk 属性に新しいインスタンスをマウント<br/>新旧のクラスの同一性を確認（偽のリロード警告）"]
    P --> Q["依存者への連鎖リロード<br/>（プラグイン/ランタイムは完全リロード；<br/>PyPI 依存者はデフォルトでコードを再インポート）"]
    L -.->|"ファイルが削除された"| R["ロード結果から削除"]
    M -.->|"定義が安全に再インポートできない"| R
    N -.->|"entry-point が消滅した（アンインストール済み）"| R
```

**3つのソースの違いは発見段階のみ**、検証、アンロード、連鎖リロードはすべて同一です：

- **ローカルプラグイン**（`moduleInfo.meta.source == "plugin_folder"`）：プラグイン名に対応する `sys.modules`（同ディレクトリの補助モジュールも含む）をクリアした後、`plugins/` ディレクトリを再スキャンします。ファイルが削除された場合は、ロード結果から削除されます。
- **ランタイム登録**（`source == "runtime"`）：定義されたモジュールでキャッシュをクリアし、クラス名で再取得して再登録します。`__main__` / 源ファイルがないクラスは再インポートを拒否します（守護アラート、エントリースクリプトの再実行を防ぐ）。
- **PyPI インストールパッケージ**：`meta.top_level` に基づいてパッケージの `sys.modules` サブツリーをクリアし、インポートキャッシュをリフレッシュして entry-point を再チェックして再インポートします。entry-point が消滅した（pip でアンインストールされた）場合は、ロード結果から削除されます。

**デフォルトの意味と信頼性の保証（2.11）：**

- **reload は全量リロード**：デフォルトでは、トップレベルのパッケージ名で `sys.modules` をクリアして依存者コードを再インポートします。`full=False` は、メタデータのクリアのみを行い、PyPI 依存者は直接再インスタンス化されます（大規模な依存ツリーのパフォーマンスのための回避手段）。
- **構文検証のゲート**：アンロードプロセスに入る前に、各ファイルの構文解析を行い、失敗した場合はリロードを拒否します。古いインスタンスはアンロードされず、引き続きサービスを提供します。構文エラーは、モジュールを「半死状態」にすることはありません（大規模なパッケージでファイル数上限を超えた場合は、検証をスキップします）。
- **キャッシュのバックアップ**：`top_level` メタデータが欠落している場合は、「古いモジュールオブジェクトの `__name__` 前缀 → モジュールクラスの `__module__` 前缀」の2段階でクリア範囲を推定します。リロードの際には、ソースファイルのバイトコードキャッシュ（`__pycache__`）もクリアされ、秒単位で同じ長さの小さな変更でも有効になります。
- **同一性の確認**：リロード成功後、新旧のクラスの同一性をアサーションし、変化がない場合（C拡張などキャッシュがクリアされない）は、明示的なアラートを表示し、`module.reload` イベントに `identity_changed: false` を含めます。`module.get_info()` は `running_identity` / `stale` フィールドで「登録バージョン ≠ 実行バージョン」を公開します。
- **失敗の確認**：ロード失敗の現場（例外 + traceback）は、`module.last_error(名前)` / `get_info()["last_error"]` で直接確認できます。失敗したパスは、そのモジュールの `import` キャッシュもクリーンアップされます。コードを変更した後にリロードをもう一度実行すれば、必ず新しいコードを読み込むことができます。
- リロードは、もともと遅延ロードされていたモジュールを強制的にアクティブ化します（明示的なログ）。`reload_all_modules()` は、遅延ロードの戦略を維持し、リロード前に既にロード済みのモジュールのみを再アクティブ化し、休眠中のモジュールは休眠状態のままです。
- `reload_all_modules()` は、依存関係のトポロジ順序で再ロードします。単一のモジュールが失敗しても、診断情報を記録してスキップされます（全体のロールバックは行われません。on_unload の副作用は元に戻せないため、単一モジュールのホットリロードの尽力する意味と一致します）。リロード失敗後にロールバックされた状況も同様で、ログには古いインスタンルが正常に終了した状態が明確に表示されます。

## アダプタのホットリロードアーキテクチャ

アダプタのコードレベルのホットリロード（2.11）は、モジュールのパイプラインと同構造です：`sdk.adapter.reload(プラットフォーム名)` / `sdk.reload_adapter(プラットフォーム名)` は、**ローカルプラグイン**と **PyPI インストールパッケージ**の 2 つのソースに対して実行されます：

```mermaid
flowchart TD
    A["sdk.adapter.reload(プラットフォーム名)"] --> B["構文検証（ファイルごとに解析）<br/>失敗したらリロードを拒否し、旧アダプタがサービスを継続"]
    B --> C["スナップショット：adapterInfo / インスタンス / 起動状態 /<br/>起動タスク / bots / sys.modules 条目"]
    C --> D["unload（shutdown でクリーンアップ：<br/>ルーティング/イベント/コマンド/タスク/接続/bot offline + デリグistration）"]
    D --> E["キャッシュのクリア：__pycache__ バイトコード →<br/>sys.modules サブツリー → invalidate_caches<br/>→ finder キャッシュ → プラグインパスの記録"]
    E --> F{"ソースは？"}
    F -->|"プラグインディレクトリ"| G["plugins/ を再スキャン（discover_adapters）"]
    F -->|"PyPI インストールパッケージ"| H["entry-point を再調査して再インポート<br/>（top_level クリア + クラス __module__ バックアップ）"]
    G --> I["再登録 + startup（元の起動状態）<br/>クラスのアイデンティティを確認（偽のリロード警告）"]
    H --> I
    I --> J["adapter.reload イベント<br/>identity_changed / version_old→new / was_started"]
    G -.->|"プラグインが削除された"| K["ロード結果から削除"]
    H -.->|"entry-point が消えた"| K
    I -.->|"失敗"| L["ロールバック：sys.modules /<br/>登録のスタブ / インスタンス / 起動状態を復元"]
```

**モジュールのパイプラインとの違い：**

- アダプタには遅延ロードや依存の連鎖リロードがない：リロードは**依存する他のアダプタには連鎖しない**（警告のみ—依存先は登録表を間接的に消費しており、インスタンスの連鎖的な意味はない）。
- 起動は非同期のチェーン（`startup` は `_run_adapter` で発行され、依存のスキップと指数的バックオフリトライを含む）：起動の一時的な失敗は**リロードの失敗とは見なされない**（コードはすでに新しいものに変わっているため）、結果は `adapter.status.change` で通知される。
- `register()` のインスタンスの再利用の落とし穴（同じオブジェクトは旧インスタンスが再利用される）は、「pyc クリア + sys.modules クリア + アイデンティティの確認」の 3 つの手段でバックアップされる。
- ライフサイクルイベント：`adapter.reload`（payload に `adapter_name` / `success` / `full` / `duration_ms` / `identity_changed` / `version_old→new` / `was_started` / `source` を含む）

## 次に進むべきこと

- **起動/終了を手動で制御したい**：[起動プロセスと手動制御](advanced/startup.md) を参照してください。初期化の各段階を分解し、個別にアダプタやルーティングを起動・停止できます。
- **遅延ロードとスリープを理解したい**：[遅延ロードシステム](advanced/lazy-loading.md) を参照してください。`activate_on` イベント駆動遅延アクティベーションの完全な構文が含まれています。
- **モジュールを書くときにライフサイクルを上手く使う**：[ライフサイクル管理](advanced/lifecycle.md) を参照してください。すべてのライフサイクルイベントと監視方法が含まれています。



====
快速上手
====


### 快速开始

# 速習

> **これが最初の一歩です。** 5 分でゼロから ErisPulse ロボットを起動しましょう。まずは効果を見て、その後各ステップを詳しく説明します。

## 60秒で効果：まず、ボットが1文返信できるようにする

**1. インストール**（Python >= 3.11）：

```bash
pip install ErisPulse
```

**2. プロジェクトの初期化**。ウィザードがプロジェクト名の設定、接続するプラットフォームアダプターの選択、および設定を完了するよう求め、`main.py` と `config/config.toml` を生成します：

```bash
epsdk init
```

**3. `main.py` を開き、以下の9行のコードに置き換えます**：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("ping", help="ボットがオンラインかどうかをテストする")
async def ping_handler(event):
    await event.reply("Pong！ボットは正常に動作しています。")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

**4. 実行**：

```bash
epsdk run main.py
```

ターミナルには、フレームワークの起動ログとアダプターの接続情報が出力されます。この時点で、接続したプラットフォームでボットに `/ping` を送信すると、返信として以下のように表示されます：

> Pong！ボットは正常に動作しています。

この返信が表示されたら、フレームワーク、アダプター、イベント処理の連携が確立されていることを意味します。連携が確立できなかった場合、下記の[問題が発生した場合](#問題が発生した場合)を参照してください。連携が確立された場合は、次に各ステップでどのような選択肢があるかを確認してください。

## ErisPulseのインストール：3つの方法

上記では最も直接的なpipを使用しました。環境に応じて選択してください。

### pipを使用したインストール

Pythonのバージョンが3.11以上であることを確認した上で、pipを使用してインストールします：

```bash
pip install ErisPulse
```

既に[uv](https://github.com/astral-sh/uv)をインストールしている場合は、`uv pip install ErisPulse`を使用することで、より高速にインストールできます。

プロジェクト環境を汚染せずに`epsdk`コマンドラインツールをグローバルにインストールしたい場合は、`uv tool install`が推奨されます：

```bash
uv tool install ErisPulse
```

インストール後、`epsdk`はグローバルに利用可能になります。プロジェクトディレクトリ内で実行すると、プロジェクトの`.venv`を自動的に認識します（`epsdk install`でプロジェクト環境にインストールし、`epsdk run`でプロジェクト環境で実行）。フレームワーク本体はツール環境から提供されます。詳細は[インストールの参考](user-guide/installation.md)を参照してください。

### 1クリックインストールスクリプト（新規環境に推奨）

インストールスクリプトは、環境（Docker、Python、uv）を自動的に検出し、最適なインストール方法を選択するよう誘導します。多言語（中国語/English/日本語/Русский/繁體中文）に対応しています。

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> [!NOTE]
> macOSに付属のbashは3.2であるため、`brew install bash`を実行する必要があります。

スクリプトは以下の手順を誘導します：

- **Dockerインストール**（Dockerが検出された場合に推奨）：Docker Hub / GHCRからイメージソースを選択、バージョンチャネル（安定版 / プレビュー版）、Dashboard管理パネルの設定、ポート設定
- **グローバルCLIインストール（uv tool、推奨）**：`epsdk`をグローバルコマンドとしてインストールし、仮想環境を必要とせず、uvがPythonを自動管理します（システムのバージョンが低くても可能です）。プロジェクトディレクトリ内で実行すると、プロジェクトの`.venv`を自動的に認識します
- **従来のインストール**：自動的に仮想環境を作成し、ErisPulseのバージョンを選択し、オプションでDashboard管理パネルモジュールをインストールできます

### Dockerを使用する

Dockerイメージには、ErisPulseフレームワークとDashboard管理パネルが事前にインストールされており、`linux/amd64`と`linux/arm64`アーキテクチャをサポートしています。

```bash
# docker-compose.ymlをダウンロード
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# Dashboardのトークンを設定して起動
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

<details>
<summary>Docker Hubが利用できない場合？</summary>

GitHub Container Registryのイメージを使用する場合は、`docker-compose.yml`のimageを変更します：

```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

起動後、`http://<host>:8000/Dashboard`にアクセスし、設定したトークンでログインします。

## プロジェクトの初期化

### インタラクティブな初期化（推奨）

```bash
epsdk init
```

これにより、インタラクティブなガイドが起動し、以下の手順をガイドします：
- プロジェクト名の設定
- ログレベルの設定
- サーバー設定（ホストとポート）
- アダプターの選択と設定
- プロジェクト構造の作成

### ファスト初期化

```bash
# プロジェクト名を指定する高速モード
epsdk init -q -n my_bot

# または、プロジェクト名のみを指定
epsdk init -n my_bot
```

### 手動でのプロジェクト作成

手動でプロジェクトを作成したい場合は：

```bash
mkdir my_bot && cd my_bot
epsdk init
```

## モジュールのインストール

### CLI によるインストール

```bash
epsdk install Yunhu AIChat
```

### 利用可能なモジュールの確認

```bash
epsdk list-remote
```

### インタラクティブなインストール

パッケージ名を指定しない場合、インタラクティブなインストール画面に移行します。

```bash
epsdk install
```

## プロジェクトの実行

```bash
# 通常実行
epsdk run main.py

# ホットリロードモード（開発時に推奨）
epsdk run main.py --reload
```

## IDE補完の有効化（オプション）

ErisPulse はモジュール/アダプターを動的に発見するため、IDE はデフォルトではプラットフォーム固有のメソッドを補完できません。  
以下のコマンドを実行して型のスタブを生成してください：

```bash
epsdk types
```

生成後、インポートした型を変数の型ヒントとして使用することで、正確な補完が得られます（詳細は [IDE補完ガイド](./getting-started/ide-completion.md) を参照してください）：

```python
from _ep_types import Yunhu
from ErisPulse import sdk

adapter: Yunhu = sdk.adapter.get("yunhu")
await adapter.Send.To("group", "123").Board(...)  # プラットフォーム固有のメソッドの補完
```

## プロジェクト構造

初期化後のプロジェクト構造：

```
my_bot/
├── config/
│   └── config.toml          # 設定ファイル
└── main.py                  # エントリーファイル

```

## 設定ファイル

基本的な `config.toml` 設定：

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000

[ErisPulse.logger]
level = "INFO"

[Yunhu_Adapter]
# アダプターの設定
```

## 次のステップ

ロボットが起動したら、目的に応じて選択してください：

### グループ用ロボットを作りたい（メッセージ処理、グループ管理、通知）

- [イベント処理の入門](getting-started/event-handling.md) — メッセージ、通知、リクエストイベントの書き方
- [一般的なタスクの例](getting-started/common-tasks.md) — ストレージ、定期タスク、権限制御

### 自分のモジュール / アダプターを書きたい

- [基本概念](getting-started/basic-concepts.md) — アダプター / モジュール / イベントの設計を理解する
- [モジュール開発の入門](developer-guide/modules/getting-started.md)
- [アダプター開発の入門](developer-guide/adapters/getting-started.md)
- [アーキテクチャ概要](architecture.md) — 可視化されたアーキテクチャ図

### ロボットを長期的に動かしたい

- [デプロイガイド](user-guide/deployment.md)
- [設定ファイルの説明](user-guide/configuration.md)

### 問題に遭遇した場合

- [最初のロボットを作成する](getting-started/first-bot.md) — 最初のロボットの詳細な手順
- [起動プロセスと手動制御](advanced/startup.md) — モジュール / アダプターのロード失敗の診断
- [CLIコマンドリファレンス](user-guide/cli-reference.md) — `epsdk` のすべてのサブコマンド



### 创建第一个机器人

# 最初のロボットを作成する

> [!TIP]
> **この記事を読むタイミング**：ロボットが動作している状態で、最初の `/hello` コマンドハンドラを実装し、`sdk.run` とコマンドデコレータがそれぞれ何をしているのかを理解したい場合。まだ ErisPulse をインストールしておらず、プロジェクトを初期化していない場合は、まず [5 分間クイックスタート](../quick-start.md) の「インストール」「プロジェクトの初期化」「プロジェクトの実行」の 3 ステップを完了してください。必要ない場合はスキップしてください。

クイックスタートを実行したのは第一歩です。この記事では、最初のコマンドハンドラを実装し、フレームワーク内で各行のコードが何を行っているのかを解説します。

## 最初のステップ：最初のコマンドを記述する

`main.py` を開き、シンプルなコマンドハンドラを記述します。

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="挨拶メッセージを送信します")
async def hello_handler(event):
    """hello コマンドを処理します"""
    user_name = event.get_user_nickname() or "友達"
    await event.reply(f"こんにちは、{user_name}！私は ErisPulse ロボットです。")

@command("ping", help="ロボットがオンラインかどうかをテストします")
async def ping_handler(event):
    """ping コマンドを処理します"""
    await event.reply("Pong！ロボットは正常に動作しています。")

async def main():
    """メインエントリーポイント関数"""
    print("ErisPulse を起動しています...")
    
    # keep_running=True（デフォルト）：フレームワークはブロックして実行を維持し、終了信号（例：Ctrl+C）が受信されるまで待ちます
    await sdk.run(keep_running=True)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
```

### `keep_running` パラメータ

`sdk.run(keep_running)` は、フレームワークがブロックして実行を維持するかどうかを制御します。

- **`keep_running=True`（デフォルト）**：`run()` はブロックし続け、終了信号（例：Ctrl+C）が受信されるまで待ちます。これは純粋な bot アプリケーションに適しています。
- **`keep_running=False`**：`run()` は初期化後に即座に返ります。**フレームワークはアンロードされません**——起動されたアダプタ/モジュールはバックグラウンドタスクとしてメッセージイベントの処理を続けます。その後、独自のロジックを実行し、イベントループが終了するまでフレームワークは閉じられません。例：

```python
async def main():
    await sdk.run(keep_running=False)   # 初期化後に即座に返ります
    # フレームワークはバックグラウンドで実行中です。ここでは他の処理を続行できます
    while True:
        await asyncio.sleep(3600)
        print("1時間ごとにチェックします")
```

> `run()` の2つのモードに加えて、`init()`/`uninit()` を使用したライフサイクルの手動制御、個別のアダプタ/ルーティングの起動/停止など、より細かい制御方法もあります。詳細は [起動プロセスと手動制御](../advanced/startup.md) を参照してください。

## 第二ステップ：ロボットの実行

```bash
# 通常実行
epsdk run main.py

# 開発モード（ホットリロードをサポート）
epsdk run main.py --reload
```

## 第三段階：ロボットのテスト

チャットプラットフォームで次のコマンドを送信します：

```
/hello
```

これで、ロボットからの返信が届くはずです。

## コード説明

### コマンドデコレータ

```python
@command("hello", help="挨拶メッセージを送信")
```

- `hello`：コマンド名。ユーザーは `/hello` で呼び出します。
- `help`：コマンドのヘルプ説明。`/help` コマンドで表示されます。

### イベントパラメータ

```python
async def hello_handler(event):
```

`event` パラメータは Event オブジェクトであり、以下を含みます：
- メッセージ内容：`event.get_text()`
- 送信者情報：`event.get_user_id()`、`event.get_user_nickname()`
- プラットフォーム情報：`event.get_platform()`
- グループ情報：`event.get_group_id()`
- 元のデータ：`event.get_raw()`

> 完全な Event オブジェクトのメソッドについては、[Event 包装クラスの詳細](../developer-guide/modules/event-wrapper.md) を参照してください。

### レスポンスの送信

```python
await event.reply("レスポンスの内容")
```

`event.reply()` は、送信者にメッセージを送信するための便利なメソッドです。

## 拡張機能：追加の機能を追加

ErisPulse は、豊富なイベント処理とデータ処理機能を提供します：

- **メッセージの監視**：`@message.on_message()` を使用して、さまざまなメッセージを監視します → [イベント処理の入門](event-handling.md)
- **通知の監視**：`@notice.on_friend_add()` などの通知を監視します → [イベント処理の入門](event-handling.md)
- **データの保存**：`sdk.storage.get/set` を使用してデータを永続化します → [一般的なタスクの例](common-tasks.md)

## よくある質問

### コマンドが反応しない？

1. アダプタが正しく設定されているか確認し、`config/config.toml` 内のアダプタの `status` が `true` であることを確認します。
2. ターミナルのログ出力を確認し、エラー情報（特に `ERROR` レベルのログ）がないか確認します。
3. コマンドのプレフィックスが正しいか確認します（デフォルトは `/` です）。設定ファイルの `[ErisPulse.event.command]` 部分で確認できます。
4. コマンド名のスペルが正しいか、大文字小文字の区別が正しく設定されているか確認します。

### コマンドのプレフィックスを変更するには？

`config.toml` に以下を追加します：

```toml
[ErisPulse.event.command]
prefix = "!"
case_sensitive = false
```

### 複数のプラットフォームをサポートするには？

ErisPulse は OneBot12 標準を用いて、異なるプラットフォームのイベント形式を統一しています。`@command` および `@message` で登録されたハンドラは、すべてのプラットフォームからのイベントを自動的に受け取ります。イベントの元プラットフォームを区別するには、`event.get_platform()` を使用します：

```python
@command("hello")
async def hello_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        await event.reply("你好！来自云湖")
    elif platform == "telegram":
        await event.reply("Hello! From Telegram")
    else:
        await event.reply("你好！")
```

> 詳細な多プラットフォーム対応のテクニックについては、[よくあるタスクの例](common-tasks.md#多プラットフォーム適応) を参照してください。

## 次のステップ

- **学習の流れに従って進む**：[基本概念](basic-concepts.md)を読んで、コマンドプロセッサの背後でフレームワークが何をしているかを理解する
- **より多くのメッセージタイプに対応したい**：[イベント処理の入門](event-handling.md)、メッセージ / 通知 / 要求 / メタイベントのハンドラの書き方
- **実用的な機能を追加したい**：[一般的なタスクの例](common-tasks.md)、永続化、定時タスク、権限制御の既製コード



### 基础概念

# 基礎概念

> [!NOTE]
> **L1 コア必読**——ドキュメントのトップページにある「L1 コア5編」のうち第2編（モジュール開発入門 → **基礎概念** → Event ラッパークラス → 設定ファイルの説明 → 例外キャッチ）。

ユーザーがメッセージを送信してからボットが返信するまでの間に、どのコンポーネントを経由するのでしょうか？アダプターとモジュールはそれぞれ何を担当しているのでしょうか？このドキュメントを読み終えれば、ハンドラーを書く際に直面する設計上の問いに、サンプルをただ写経するのではなく自分で答えられるようになります。

## イベント駆動アーキテクチャ

ErisPulse はイベント駆動アーキテクチャを採用しており、すべてのやり取りはイベントを通じて伝達・処理されます。

### イベントフロー

```
ユーザーがメッセージを送信
      │
      ▼
プラットフォームが受信
      │
      ▼
アダプターがプラットフォームのネイティブイベントを受信
      │
      ▼
OneBot12 標準イベントに変換
      │
      ▼
イベントシステムに投入
      │
      ▼
登録済みのハンドラーに配信
      │
      ▼
モジュールがイベントを処理
      │
      ▼
アダプターを通じてレスポンスを送信
      │
      ▼
プラットフォームがユーザーに表示
```

### OneBot12 標準

ErisPulse は OneBot12 をコアイベント標準として使用しています。OneBot12 は汎用のチャットボットアプリケーションインターフェース標準であり、統一されたイベント形式を定義しています。

すべてのアダプターはプラットフォーム固有のイベントを OneBot12 形式に変換し、コードの一貫性を保証します。

## コアコンポーネント

### 1. SDK オブジェクト

SDK はすべての機能の統一エントリーポイントであり、コアコンポーネントへのアクセスを提供します。

```python
from ErisPulse import sdk

# コアモジュールへのアクセス
sdk.storage    # ストレージシステム
sdk.config     # 設定システム
sdk.logger     # ログシステム
sdk.adapter    # アダプターシステム
sdk.module     # モジュールシステム
sdk.router     # ルーティングシステム
sdk.client     # HTTP クライアント
sdk.lifecycle  # ライフサイクルシステム
```

> [!WARNING]
> **ルートから統一インポート**：`from ErisPulse.Core import adapter` / `import ErisPulse.Core.adapter`
> このような書き方でバインドされるのはサブモジュールではなく**マネージャーインスタンス**（`AdapterManager` シングルトン）です。`ErisPulse.Core`
> パッケージの re-export は同名のサブモジュールをシャドウイングします。テストの作成、patch、またはモジュールオブジェクト自体が必要な場合は、必ず
> `from ErisPulse import sdk` のルートインポートを使用してください（`sdk.adapter` がマネージャーインスタンスです）。

### 2. Event オブジェクト

Event オブジェクトはイベントデータをカプセル化し、便利なアクセスメソッドを提供します。

```python
@command("info")
async def info_handler(event):
    # イベント情報の取得
    event_id = event.get_id()
    user_id = event.get_user_id()
    platform = event.get_platform()
    text = event.get_text()
    
    # 返信の送信
    await event.reply(f"ユーザー: {user_id}, プラットフォーム: {platform}")
```

### 3. アダプター

アダプターは ErisPulse と外部プラットフォームの間の橋渡し役です。

**役割：**
- プラットフォームのネイティブイベントを受信
- OneBot12 標準形式に変換
- 標準形式のイベントをプラットフォームに送信

**アダプターの例：**
- Yunhu アダプター：Yunhu プラットフォームと通信
- Telegram アダプター：Telegram Bot API と通信
- OneBot11 アダプター：OneBot11 互換のアプリケーションと通信
- Email アダプター：メールの送受信を処理

### 4. モジュール

モジュールは機能拡張の基本単位であり、以下のことができます：

- イベントハンドラーの登録
- ビジネスロジックの実装
- アダプターを呼び出してメッセージを送信
- コアモジュールが提供するサービスの利用

#### モジュール検出メカニズム

ErisPulse は Python の `importlib.metadata.entry_points` を通じてインストール済みのモジュールを検出します。モジュールは `pyproject.toml` でエントリーポイントを宣言します：

```toml
[project.entry-points."erispulse.module"]
MyModule = "my_package:Main"
```

SDK の初期化時に、すべての `erispulse.module` グループのエントリーポイントをスキャンし、モジュールクラスを `ModuleManager` に登録します。その後、依存関係に従ってトポロジカルソートし、順次初期化します。

#### 最小構成のモジュール

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("モジュールがロードされました")

    async def on_unload(self, event):
        self.logger.info("モジュールがアンロードされました")
```

#### モジュールのライフサイクル

- **登録**：SDK がモジュールクラスを検出し、マネージャーに登録
- **ロード**：モジュールインスタンスを作成し、`on_load(event)` を呼び出す（`event = {"module_name": "MyModule"}`）
- **アンロード**：`on_unload(event)` を呼び出し、リソースをクリーンアップ

#### ロード戦略

`get_load_strategy()` を通じてモジュールのロード動作を宣言します：

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # 遅延読み込みするかどうか（デフォルト True）
            priority=0        # ロード優先度、数値が大きいほど先に初期化
        )
```

- **`lazy_load=True`（デフォルト）**：モジュールは初めて `sdk.MyModule` でアクセスされた時に初期化され、起動時間を短縮します
- **`lazy_load=False`**：SDK 起動時に即座に初期化されます。ライフサイクルイベントのリスニングや定期タスクの実行が必要なモジュールに適しています
- **`priority`**：同じ優先度のモジュールは登録順にロードされます。数値が大きいほど先に初期化されます

> 遅延読み込みのメカニズムの詳細については、[遅延読み込みシステム](../advanced/lazy-loading.md) を参照してください。

## イベントタイプ

ErisPulse は 5 種類のイベントをサポートしています：

| イベントタイプ | デコレーター | 説明 |
|---------|--------|------|
| メッセージイベント | `@message.on_message()` | ユーザーが送信したすべてのメッセージ（個人チャット、グループチャット） |
| コマンドイベント | `@command("name")` | コマンドプレフィックスで始まるメッセージ（例：`/hello`） |
| 通知イベント | `@notice.on_friend_add()` など | システム通知（友達追加、グループメンバーの変更など） |
| リクエストイベント | `@request.on_friend_request()` など | ユーザーリクエスト（友達リクエスト、グループ招待） |
| メタイベント | `@meta.on_connect()` など | システムレベルのイベント（接続、切断、ハートビート） |

> 各イベントタイプの詳細な使い方とコード例については、[イベント処理入門](event-handling.md) を参照してください。

## 核心モジュールの説明

### Storage（ストレージ）

SQLite に基づくキー/値ストレージシステムで、永続化されたデータを管理します。

```python
# 値の設定
await sdk.storage.aset("key", "value")

# 値の取得
value = await sdk.storage.aget("key", "default_value")

# バッチ操作
await sdk.storage.aset_multi({
    "key1": "value1",
    "key2": "value2"
})

# トランザクション
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### Config（構成）

TOML 形式の構成ファイルを管理します。

```python
# 構成の取得
config = sdk.config.getConfig("MyModule", {})

# 構成の設定
sdk.config.setConfig("MyModule", {"key": "value"})

# 嵌套された構成の読み取り
value = sdk.config.getConfig("MyModule.subkey", "default")
```

### Logger（ロガー）

モジュール化されたログシステムです。

```python
# ログの記録
sdk.logger.info("これは情報です")
sdk.logger.warning("これは警告です")
sdk.logger.error("これはエラーです")

# 子ロガーの取得
child_logger = sdk.logger.get_child("submodule")
child_logger.info("サブモジュールのログ")
```

**属性アクセスの糖衣構文**

`get_child()` メソッドの代わりに、**属性アクセス**によって子ロガーを作成することもできます。これは、より簡潔な**糖衣構文**です。

```python
# 属性アクセスで子ロガーを作成
sdk.logger.mymodule.info("モジュールメッセージ")

# 嵌套されたアクセスもサポート
sdk.logger.mymodule.database.info("データベースメッセージ")
```

### Router（ルーター）

HTTP および WebSocket のルート管理を提供します。FastAPI + Uvicorn に基づいており、デコレータルート、ミドルウェア、グループ化、リクエスト制限、CORS をサポートします。

```python
from ErisPulse.Core import HttpRequest

@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    data = await request.json()
    return {"status": "ok"}
```

> 完全なルート API（WebSocket、ミドルウェア、レート制限、CORS など）については、[ルートマネージャー](../advanced/router.md)を参照してください。

### Client（ネットワーククライアント）

HTTP リクエスト、WebSocket 接続、接続プール管理、自動リトライ、タイムアウト制御、リクエスト統計、ライフサイクルイベントの統合を提供する統一されたネットワーククライアントです。

```python
from ErisPulse.Core import client

# HTTP リクエスト
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# リトライとタイムアウト付き
resp = await client.get(url, timeout=30, max_retries=3)

# WebSocket 接続
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

> 完全なネットワーククライアント API については、[ネットワーククライアント](../advanced/client.md)を参照してください。

## SendDSL メッセージ送信

アダプターはメソッドチェーンによるメッセージ送信インターフェースを提供します。

### 基本的な送信

```python
# アダプターインスタンスの取得
yunhu = sdk.adapter.get("yunhu")

# メッセージの送信
await yunhu.Send.To("user", "U1001").Text("Hello")

# 送信アカウントの指定
await yunhu.Send.Using("bot1").To("group", "G1001").Text("グループメッセージ")
```

### チェーン修飾

```python
# ユーザーをメンション
await yunhu.Send.To("group", "G1001").At("U2001").Text("@メッセージ")

# メッセージに返信
await yunhu.Send.To("group", "G1001").Reply("msg123").Text("返信")

# 全員にメンション
await yunhu.Send.To("group", "G1001").AtAll().Text("お知らせ")
```

### Event の返信メソッド

Event オブジェクトは便利な返信メソッドを提供します：

```python
@command("test")
async def test_handler(event):
    # シンプルなテキスト返信
    await event.reply("返信内容")
    
    # 画像の送信
    await event.reply("http://example.com/image.jpg", method="Image")
    
    # 音声の送信
    await event.reply("http://example.com/voice.mp3", method="Voice")
```

## 遅延読み込みシステム

ErisPulse はデフォルトでモジュールの遅延読み込みを有効にしており、モジュールは初めてアクセスされた時（例：`sdk.MyModule`）にのみ初期化されるため、起動速度が大幅に向上します。

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # 遅延読み込みを有効化（デフォルト）
            priority=0        # ロード優先度、数値が大きいほど先に初期化
        )
```

**遅延読み込みを無効化すべきシナリオ（`lazy_load=False`）：**
- ライフサイクルイベントをリスニングするモジュール（例：`core.init.complete`）
- 定期タスクやバックグラウンドサービスを起動するモジュール
- 他のモジュールがロードされる前に初期化を完了させる必要があるモジュール

> 遅延読み込みのメカニズムと注意事項の詳細については、[遅延読み込みシステム](../advanced/lazy-loading.md) を参照してください。

## 次のステップ

- **L1 パスに沿って続ける**：次は [Event ラッパークラス](../developer-guide/modules/event-wrapper.md) で、イベントオブジェクトのすべての読み書きメソッドを習得しましょう
- **書きながら学びたい**：[イベント処理入門](event-handling.md) ではイベントタイプ別にコピーしてすぐ使えるハンドラーの書き方を紹介しています。[よくあるタスクの例](common-tasks.md) では、永続化、定期タスク、権限制御などのよく使う機能をカバーしています



### 事件处理入门

# イベント処理入門

> [!TIP]
> **この記事を読むべきタイミング**：ロボットにメッセージ、コマンド、通知、リクエストへの反応をさせたい場合、または応答待ち / マルチステップ対話の実装や「なぜコマンドが実行されないのか」のトラブルシューティングが必要な場合に読む。フレームワークの設計概念だけ知りたい場合は [基本概念](basic-concepts.md) を読むだけで十分です。必要ない場合は飛ばしてください。

イベントハンドラは、ロボットがユーザーのメッセージを「理解」して反応する場所です。この記事では、5つのイベントタイプに応じて、直接コピーできる書き方を紹介し、パラメータ解析、権限、リクエスト制限、マルチステップ対話などの実践的なシナリオをカバーします。

## イベントタイプ概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用シーン |
|---------|------|---------|
| メッセージイベント | ユーザーが送信した任意のメッセージ | チャットロボット、コンテンツフィルタ |
| コマンドイベント | コマンドプレフィックスで始まるメッセージ | コマンド処理、機能の入口 |
| 通知イベント | システム通知（友達追加、グループメンバー変更など） | メッセージの歓迎、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| メタイベント | システムイベント（接続、ハートビート） | 接続監視、ステータスチェック |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` という汎用のレジスタがあります（このタイプの全イベントを受け取ります）。細分化されたデコレータ（例：`on_group_increase`）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレータを優先して使用してください。

## メッセージイベント処理

> **強く推奨**：イベントハンドラの `event` パラメータに `Event` クラスの型注釈を追加してください。実行時には書かなくても動作します（フレームワークがイベントインスタンスを渡しますが、IDEの補完と静的チェックのために注釈が役立ちます。プロジェクトのルートディレクトリで `epsdk types` を実行して、型のスタブを生成することで、**モジュール/アダプタのカスタムメソッド**の補完を得られます（[IDE補完](../getting-started/ide-completion.md)を参照）。

### すべてのメッセージを監視

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"受信した {user_id} からのメッセージ: {text}")
```

### プライベートメッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"こんにちは、{user_id}！これはプライベートメッセージです。")
```

### グループメッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"グループ {group_id} で {user_id} がメッセージを送信しました")
```

### @メッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # @されたユーザーのリストを取得
    mentions = event.get_mentions()
    await event.reply(f"あなたは以下のユーザーを@しました: {mentions}")
```

### ワイルドカードと正規表現による監視

`pattern`（globワイルドカード）と `regex`（正規表現）をサポートする4つのメッセージデコレータ（`on_message` / `on_private_message` / `on_group_message` / `on_at_message`）は、一致しないメッセージは**ハンドラをトリガーしません**：

```python
from ErisPulse.Core.Event import Event
# globワイルドカード：* 任意の文字列、? 1文字、[seq] 文字集合
@message.on_message(pattern="签到*")
async def signin_handler(event: Event):
    await event.reply("签到成功")

# 正規表現：金額をマッチ
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"受信した金額：{event.get_text()}")

# pattern と regex 両方指定 → 両方マッチする必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` はこの2つのパラメータもサポートします（[応答待ち機能](../developer-guide/modules/event-wrapper.md#応答待ち機能)を参照）。

## コマンドイベント処理

### 基本コマンド

```python
from ErisPulse.Core.Event import command

@command("help", help="ヘルプ情報を表示")
async def help_handler(event):
    help_text = """
利用可能なコマンド：
/help - ヘルプを表示
/ping - 接続をテスト
/info - 情報を表示
    """
    await event.reply(help_text)
```

### コマンドのエイリアス

```python
@command(["help", "h"], aliases=["帮助"], help="ヘルプ情報を表示")
async def help_handler(event):
    await event.reply("ヘルプ情報...")
```

ユーザーは以下のいずれかの方法で呼び出すことができます：
- `/help`
- `/h`
- `/帮助`

### コマンドのパラメータ

```python
@command("echo", help="メッセージを返す")
async def echo_handler(event):
    # コマンドのパラメータを取得
    args = event.get_command_args()
    
    if not args:
        await event.reply("返すメッセージを入力してください")
    else:
        await event.reply(f"あなたが言った: {' '.join(args)}")
```

パラメータは、大文字小文字を区別しないように設定しても、コマンド名のマッチングは正規化されますが、パラメータの内容には影響しません。

### 宣言的なパラメータとオプション（args= / options=）

手動でパラメータを解析するには、自分で型変換とエラーメッセージの表示を処理する必要があります。`args=` / `options=` を宣言した後、フレームワークは権限チェックが通った後にコマンドのパラメータを自動的に解析し、**名前ごとにハンドラに注入**します。ユーザーの入力が間違っている場合、自動的にローカライズされたエラーメッセージと使用方法を表示し、エラーでクラッシュすることはありません。`/help <コマンド>` は自動的に使用方法を表示します：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"サイコロを {count} 回、{sides} 面で振った、合計点数：{total}")
```

`args=` の位置パラメータの構文：`<count:int>` は必須、`[sides:int=6]` はオプション（デフォルト値付き）。サポートする型は：

| 型 | 入力例 | 説明 |
|------|---------|------|
| `str` | `hello` | テキスト（デフォルト型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `はい` / `yes` / `はい` / `да` / `true` / `no` / `取消` | ブール値、対話確認（`Event.confirm()`）の確認語を再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを受け入れる；オプション形式ではデフォルト値が最初のものになる |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に換算されたfloat |
| `rest` | `<text:rest>` | 残りの全部のテキスト（最後に来ることを前提） |

`options=` は辞書形式で宣言します。キーはハンドラのパラメータ名、値はフラグ形式（複数の別名は `/` で区切る）。`bool` のパラメータはブールフラグ（存在すれば `True`）です。それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` と `--label=hello` の両方の形式で値を取れます。型はハンドラの注釈に従います。オプションは最初に認識されて除外され、残りのトークンは `args=` に従って解析されます（`rest` はオプションを除外した後の残りのテキストをカバーします）。

**動作要点**：

- 権限チェックはパラメータ解析よりも先に行われます。権限のないユーザーはトリガーされません。
- 解析失敗（型が合わない / パラメータが足りない / パラメータが多すぎる / 無効なオプション）は自動的にローカライズされたエラーメッセージと使用方法を表示し、コマンドは認識されます。
- ハンドラの署名に宣言されたパラメータ名は存在する必要があります。そうでなければ登録時に `ValueError` が発生します。
- `args=` / `options=` を宣言しないコマンドは動作に変化がありません（後方互換性）。

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウン、リクエスト制限、使用制限、廃止メッセージを宣言で置き換えることができます。これらは任意の組み合わせが可能です。

**クールダウン**——時間形式は `args=` の `duration` 型と同じです（例：`"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日のチェックインは済みです")
async def daily_handler(event):
    await event.reply("チェックイン成功！")
```

**リクエスト制限**——スライディングウィンドウを宣言 `"回数/時間"`（例：`"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用制限**——期間内の総回数の上限（例：`"100/day"`、`"10/hour"`、`"500/30d"`）、上限を超えると実行を拒否します：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数は上限に達しました")
async def translate_handler(event):
    ...
```

クールダウンやリクエスト制限とは異なり、使用制限のカウントは**永続化されたストレージ**に保存されます（KVキー `erispulse.usage.<key>`、再起動しても失われません）：ストレージにアクセスできない場合は、メモリ内カウントに自動的に戻り、警告を出します（この場合、使用制限は再起動でリセットされます）。カウントは使用制限の期間が切り替わるたびにリセットされ、モジュールがアンロードされたときにクリアされます。

**廃止**——呼び出されたときに自動的に廃止文を返し、`deprecated_reject=True` の場合、実行を拒否します：

```python
@command("oldcmd", deprecated="新しいコマンドは /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キーの粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同一ユーザーが共有）、`"session"`（同一セッションが共有、グループ内と同じ）、`"global"`（すべてのユーザー、すべてのセッションが共有）。

**動作要点**：

- クールダウン / リクエスト制限 / 使用制限がヒットした場合、**静かに破棄**されます（作用域に応じて静かに）；`cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` を宣言した場合、ヒットするとその文を返します。
- コマンドがヒットした時点で認領されます——管理がヒットしたコマンドは、優先度の低いメッセージハンドラに漏れることはありません。
- 管理判定は、すべての権限チェックとパラメータ解析が完了した後、実行前に実行されます：権限のないユーザーはトリガーされず、パラメータが間違っている場合も消費されません。
- クールダウンとリクエスト制限を同時に宣言した場合、クールダウンが先に判定されます（クールダウンがヒットした場合、リクエスト制限のウィンドウは占有されません）；使用制限はクールダウン/リクエスト制限の判定後に実行されます。
- `deprecated=` はデフォルトで返信文を返した後、**実行を継続**します；`deprecated_reject=True` の場合、実行を拒否します（`command.executed` フックは `success=False, error="deprecated"` と記録されます）。
- `/help` リストと単一のコマンドのヘルプは、廃止マークと文を自動的に表示します。
- クールダウンとリクエスト制限の状態はプロセス内メモリに保存され、モジュールがアンロードされたときに自動的にクリアされます。プロセス間共有 / 再起動時の永続化は対象外です（**使用制限のカウントを除く**——ストレージに永続化されます、上記参照）。
- 登録時に宣言を検証します（fail-fast）：構文が不正、キー粒度がホワイトリストの値ではない、reply が主宣言と組み合わされていない場合、`ValueError` が発生します。

### ハンドラのリクエスト制限（throttle=）と防じゅう（debounce=）

メッセージハンドラのスパム防止宣言——同じキーのイベントは、間隔内に1件のみ処理され、それ以外は静かに破棄されます：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

防じゅうとリクエスト制限は補完関係です：**ウィンドウ内で最後の1件のみ実行**され、前の待機中のタスクは自動的にキャンセルされます（検索連想など「入力を停止してから処理する」ような場面に適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message` はすべてサポートしています。`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度（user / session / global）で、時間形式は `duration` と同じです。リクエスト制限と `pattern=` / `regex=` などの既存の条件は重複して有効になります（すべて満たす場合にトリガー）；間隔内に破棄されたものは TRACE ログに記録されます。宣言は登録時に検証されます；`throttle=` と `debounce=` の意味は排他的です（両方宣言すると `ValueError` が発生します）。

> **防じゅうは途中で中断されません**：まだ待機ウィンドウを越えていない待機中のタスクはキャンセルされます；すでに越えていて実行中のハンドラは、新しいイベントによってキャンセルされません（awaitポイントで部分的な副作用が発生するのを避けるため）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み取りなど）を依存関数として抽出し、ハンドラは `Depends(依存関数)` をデフォルト値として宣言し、フレームワークはコンテキストオブジェクトを使って依存関数を自動的に呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエストレベルのキャッシュ**が有効です：1回のイベント配信内では、同じ依存関数は1回しか解析されず、すべての注入ポイントで結果を共有します（`get_db` が1回のイベントで1回だけデータベースセッションを確立するのと同じ）。リクエスト間で自動的に再利用されません。`Depends(get_db, use_cache=False)` を使って、1つの依存のキャッシュを無効にすることもできます。

フレームワークのすべての注入ポイントをカバーします——コマンドハンドラ、イベントハンドラ（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラ。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合は `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です。同期と非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（構文糖）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定パラメータ)` は、依存関数内で `sdk.module.call(...)` を呼ぶのと同じです。モジュールのインスタンス化（`__init__`）は対象外です——インスタンス化の際にはコンテキストオブジェクトがありません。FastAPIを搭載したHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください。

**動作要点**：

- 登録時に宣言を検証します（fail-fast）：依存が呼び出せない、または `args=` / `options=` パラメータと重複する場合は `ValueError` が発生します。
- 依存関数が発生する例外とハンドラ自身の例外は、同口径で処理されます（コマンドは自動的にエラーを返します）。
- `Depends` を宣言しないハンドラはゼロオーバーヘッドです（配分時にリフレクションがありません）。
- ライフサイクルフックは `lifecycle.emit_sync` によってトリガーされ、`Depends.module` が含まれる非同期依存（含む）が宣言されている場合、フック全体がイベントループでスケジュールされ、`emit_sync` が返るまで実行が完了していることを保証しません。同期エントリ `sdk.module.disable()` が呼び出された `on_unload` は同期依存を使用する必要があります。
- FastAPIを搭載したHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください。

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールを再読み込みしました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットを停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます。上記の例では `admin.reload` は**1つの全体的なコマンド名**です（ドットは命名スタイルの一部で、ユーザーは `/admin.reload` を入力する必要があります）。

### サブコマンド

コマンド名は**空白で区切られた複数のトークン**形式をサポートし、`/admin add`、`/admin user ban` などのサブコマンドを実現します：

```python
@command("admin", help="管理コマンド")
async def admin_handler(event):
    await event.reply("使用法：/admin add | /admin remove")

@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"管理者 {target} を追加しました")

@command("admin remove", aliases=["a remove"], help="管理者を削除")
async def admin_remove_handler(event):
    await event.reply("管理者を削除しました")
```

マッチングルール（**最長前接辞マッチ**）：

- `/admin add x` は `admin add` に優先的にマッチし、`event.get_command_args()` は `["x"]`（サブコマンド名の後の引数）を返します
- `admin` だけが登録されている場合、`/admin add x` は `admin` にマッチし、`get_command_args()` は `["add", "x"]`（歴史的な動作）を返します
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 親子コマンドが同時に登録されている場合、登録されていないサブコマンドの入力（例：`/admin list x`）は親コマンドに降格します

**権限継承**：サブコマンドに `permission` を宣言していない場合、直近に権限を宣言した祖先コマンドの権限を自動的に継承します——`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます。サブコマンド自身が宣言した権限が優先されます：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理コマンド")
async def admin_handler(event):
    ...

# permissionを再宣言する必要はありません、adminを継承します
@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    ...
```

注意：`master=True` と `hidden` **は継承されません**、必要に応じてサブコマンドで個別に宣言してください；ユーザーACL（ホワイトリスト/ブラックリスト）はコマンドの完全な名前でマッチし、glob規則はサブコマンド全体をカバーできます。

`/help` のコマンド概要では、サブコマンドは可視の親コマンドの下にインデントされて表示されます（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層に分かれ、上から下へ順に判定されます（**上層が拒否した場合、下層は見ません**）：

```python
# ① コマンドの権限ACL（ユーザー側の設定）：コマンドのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
# ② master=True —— フレームワークのオーナーのみ実行可能（フレームワークが自動的にチェックし、拒否時は「権限不足」を返す）
@command("restart", master=True, help="モジュールを再起動")
async def restart_handler(event):
    await event.reply("モジュールを再起動しました")

# ③ permission=呼び出し関数 —— コマンド自身の制御ロジック（Trueを返す場合に実行）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理パネル")
async def panel_handler(event):
    await event.reply("管理パネルへようこそ")
```

**コマンドのユーザーACL**（`ErisPulse.event.overrides.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定できます。コマンド名とユーザー識別子のエントリは、正確なマッチ、glob、`re:` 正規表現（例：コマンド名 `"roll*"`、ユーザー識別子 `"onebot11:u_vip*"`）をサポートし、拒否時は「権限不足」を返します：

```toml
# config.toml —— 123456 だけが restart を実行可能；666 は一律拒否
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

`event.command.acl` / `event.command.default_allow` に記述しても効果はありません：コマンドの読み込み時にこれらのキーが検出されると警告が表示され、`event.overrides.*` に移行するよう指示されます。

判定順序：`deny` がヒット → 拒否；`allow` が空でヒットしない → 拒否；ACLが設定されていない場合は `event.overrides.acl_default_allow` に従います（`false` = より厳格なモード、ACLがなければ拒否；`true` の場合は、開発者がデフォルト `master=True` / `permission` を使用します）。

実行時API（コマンド名はglobでサポート）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 允許リスト
command.deny_user("restart", "onebot11", "666")       # 拒否リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラはイベントパッケージからインポートされます：`from ErisPulse.Core.Event import command`；SDKイベントパッケージからもアクセスできます：`sdk.Event.command`（これらは同一のシングルトンです）。モジュール内では通常、コマンドデコレータと一緒にインポートされます（`from ErisPulse.Core.Event import command`）。

コマンド間やユーザー間の**イベントレベル**のアクセス制御（特定の人の、特定のグループの、特定のBotのメッセージを受け取るかどうか）は、**アイデンティティ次元**（`scope.identity`）で行います；**モジュールレベル**の可用性（どのモジュールが使えるか）は、**モジュール次元**（`scope.platforms / bots / sessions`）で行います。
詳細は[スコープ（scope）](../advanced/scope.md)を参照してください。

> おすすめ：コマンド内部でビジネスロジックを連動させるには `master=True` / `permission` を使用してください；純粋にユーザー/グループによるアクセス制御には、スコープアイデンティティ次元を使用してください；モジュールの可用性を制御するには、スコープモジュール次元を使用してください。

### コマンドの優先度

```python
# 優先度の数値が大きいほど、実行が早くなります
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高優先度のハンドラ")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低優先度のハンドラ")
```

### 並行イベント処理

ErisPulseのイベントシステムは、**同じ優先度では並行、異なる優先度では直列**のスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラC || ハンドラD] 並行 → 結果を結合
    ↓ (中断されなければ)
priority=0 組: [ハンドラA || ハンドラB] 並行 → 結果を結合
    ↓
...
```

- **同じ優先度では並行**：同じ優先度の複数のハンドラは同時に実行され、スループットが向上します
- **異なる優先度では直列**：異なる優先度のグループは順番に実行されます（数値が大きいほど先に実行）、高優先度のハンドラが先に実行されます
- **Copy-On-Write**：ハンドラが変更しない場合はコピーを作成せず、オーバーヘッドをゼロにします
- **競合処理**：同じ優先度で複数のハンドラが同じフィールドを変更した場合、最後に変更された値を使用し、警告ログを記録します
- **中断機構**：任意のハンドラが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出すと、以降の低優先度のグループをスキップします。認領とブロックの違いは、以下の[「リンク制御：認領とブロック」](#リンク制御認領とブロック)を参照してください。

```python
# 例：同じ優先度のハンドラが並行実行
@message.on_message(priority=0)
async def handler_a(event):
    # 作業Aを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_aと並行して実行
    event['result_b'] = process_b()

# 異なる優先度で直列実行
@message.on_message(priority=10)
async def handler_c(event):
    # 一番優先度が高い、最初に実行
    pass
```

> **並行上限**：すべてのマッチするハンドラのタスクは**即座に作成**されますが、シグナルマニュアルで**同時実行数の上限**が制限されます。デフォルトの上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート可能）です。上限を超えたタスクはシグナルマニュアルで待機し、前のタスクが完了した後に進みます。イベントの急増時にはこれが「減圧弁」になります。
>
> **遅いログ**：個々のハンドラが1秒以上かかる場合、フレームワークはログにWARNINGを出力します（`handler_slow`）。`wait_reply`の待機時間は処理時間から差し引かれ、ユーザーの返信を待つことで誤った遅延とみなされることはありません。

## ミドルウェア: 分配前に変更または拒否

ミドルウェアはイベント配分**の前に**順序的に実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正統な実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否: イベントは破棄され、どのハンドラにも渡されず、出力副作用もありません
    data["checked"] = True    # データを返す: イベントの負荷を変更（歴史的な動作と一致）
    # Noneを返す: 放行、負荷は変更されません（歴史的な動作）
    return data
```

| 戻り値 | 行動 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、どのハンドラにも渡されません |
| `dict` | イベントの負荷を変更して配分を続ける |
| `None` | 放行、負荷は変更されません |

拒否された場合、フレームワークはTRACEログを出力し、`adapter.event.blocked`ライフサイクルフックをトリガーします（ミドルウェア名と完全なイベントを含む）、ユーザーが「イベントがなぜ反応しなかったのか」を監査するために使用します。

## コマンドの配分決定チェーン: なぜコマンドが実行されないのか

1つのコマンドメッセージは次のように処理されます: **コマンドテキスト判定（プレフィックスマッチ、その後はメンションの帰属：`must_at_bot` は本アカウントをメンションすることを要求、`ignore_other_mentions` はデフォルトで有効—メッセージが他のアカウントをメンションして始まる場合はマッチしない、コマンドパラメータ内のメンションは `/ban @某人` などには影響しない）→ コマンド名/エイリアスのマッチ（マッチしなかった場合はスペルミスの提案付き）→ マッチしたら認領 → 作用域 → ユーザーACL → マスター → 権限 → クールダウン/リクエスト制限 → 使用制限（usage）→ 廃止（deprecated、notice/rejected）→ パラメータ解析 → 実行**（ミドルウェアはイベント層で拒否できる、上節参照）。途中で1つでも満たさなければ終了する；治癒がヒットした場合、デフォルトで静かに破棄される。権限系の拒否はユーザーに返信する。廃止は宣言に従って返信または拒否する。

テスト中 `ErisPulse-Testing` の `dispatch()` はこの決定チェーンを直接返します（`DispatchTrace`、`trace.explain()` で逐行の因果を出力）。本番環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使って同様の記録を収集できます。trace は `must_at_bot` / メンションの帰属拒否時に、アダプタ変換層が mention セグメント（`user_id` を持つ）とイベント `self` フィールドを出力したかを確認する必要があります——これらの欠如は [イベント変換器 - メンションの帰属判定のイベント契約](../developer-guide/adapters/converter.md#メンションの帰属判定のイベント契約) を参照してください。

また `ErisPulse.runtime` は3つの診断APIを提供します：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったのか」を回答します（未登録 / 遅延ロード / 設定で禁止 / 依存が不足 / SDKのバージョンが満たしていない、順に原因を示す）、`explain_event(イベント)` は「イベントがなぜ反応しなかったのか」を回答します（アダプタが登録されていない / アイデンティティがブラックリスト / モジュールセッションが遮断 / コマンドがマッチしない）、`explain_trace(trace_id)` は「このメッセージが返信されなかった理由」を回答します——trace-id に基づいてセッションのトランスクリプトから完全な出入力のタイムラインを集約し、結論を示します（返信されなかった / 返信された / トランスクリプトが有効化されていない）；`format_report()` を使って人間が読める結論をレンダリングします。`explain_trace` は [セッション転写](../advanced/transcript.md) に依存しており、有効化されていない場合は空の結果ではなく明確な結論を返します。

## スコープフィルタリング: なぜ私のモジュールはメッセージを受け取らないのか

イベントが到着した後、2つの**静かな**フィルタがあります（どちらも返信せず、エラーも出さない）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが分発入口に到着したときに、ユーザー > グループ > Bot > アダプタの順に、受け取るかどうかを判定します。
   拒否された**イベント全体**は直接破棄され、どのハンドラ（コマンド分発器を含む）もトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントがモジュールのハンドラ/コマンドに到着したときに、セッション > Bot > プラットフォームの順に、そのモジュールが利用可能かどうかを判定し、**通過しない場合は静かにスキップ**されます。

```toml
# 例1：特定のグループのすべてのメッセージを伝播しない
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：MyModuleを特定のBotにブロック
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、そのグループのメッセージが到着したときに、`MyModule` のコマンドとイベントハンドラは**すべてスケジュールされません**。これはバグではなく、フィルタリング機構です——「モジュールが反応しない」のトラブルシューティングでは、まず作用域のアイデンティティとモジュールのバインディングを確認してください。

- フィルタリングログは **TRACE** レベルでしか表示されません（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトの INFO では痕跡が一切見えません
- フレームワークレベルのハンドラ（コマンド分発器 `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前に3つ目のフィルタがあります：コマンドユーザーACL（拒否時は「権限不足」を返す、上節参照）
- 4つ目のフィルタは**イベント上書き**（下節参照）

> [!NOTE]
> **作用域フィルタリングとイベント認領（claim）の関係**：2つの静かなフィルタはハンドラ**のスケジュール前に**発生します——フィルタでスキップされたハンドラは実行されず、当然認領状態にもなりません。イベントが認領されたかどうかは、**実行された**ハンドラ（コマンドが認領、返信が認領、明示的に呼び出された）によってのみ決定されます；作用域拒否自体は認領もブロックもしません（静かにスキップし、メッセージは分発チェーンを完了します）。

> 作用域の設定、マッチングの構文、実行時APIは [作用域（scope）](../advanced/scope.md) を参照してください。

## イベント上書き: モジュールのコードを変更せず、任意のイベントタイプの動作を上書き

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

イベントハンドラが登録時に宣言したパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者のデフォルト**に過ぎません。一括上書きシステムにより、ユーザーは**イベントタイプ**に基づいて任意のモジュールの動作を上書きできます——OneBot12標準タイプ（meta / message / notice / request）とErisPulse拡張タイプ（command）は、それぞれ独自の上書き可能なパラメータを持っています：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストトリガー条件 + メッセージサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知サブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンド実装パラメータ（ユーザーが優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドユーザーホワイトリスト/ブラックリスト（コマンド名とユーザー識別子は統一のマッチング構文に対応） |

```toml
# message：テキストトリガー条件を上書き（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：特定の通知サブタイプのみを対応
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザーが優先——制限または開放可能）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドユーザーホワイトリスト/ブラックリスト（コマンド名とユーザー識別子のエントリは正確 / glob / re: 正規表現に対応）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]

# ACLのデフォルト（false = より厳格なモード：ACLがなければ拒否）
acl_default_allow = true
```

実行時API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプサブネームスペース**——各タイプ対称の `set` / `get` / `delete` 三件組）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # messageテキスト条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # コマンドパラメータ
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # コマンドユーザーブラックリスト

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # 開発者のデフォルトに戻す
```

- 上書き条件とハンドラコード内の条件は**同時に有効**されます（ANDの意味）；`command`パラメータは開発者の宣言と**深くマージ**されます（上書きが優先）
- `detail_types`：イベントに `detail_type` が欠如している場合は通過します（未知のイベントを誤って破棄しない）
- `pattern` / `regex`：テキストのないイベント（connect / heartbeat など）は制約を受けず、直接通過します
- `command`上書きのキー `master` はストレージのキー `must_master` と同期されます；コマンドの無効化は `acl` deny に従います
- **キー名のマッピング説明**：`overrides.command.set("My", "restart", master=True)` のパラメータ名
  `master` は設定の別名に過ぎず、実際のストレージのキーと `get()` が返すキー名は統一して **`must_master`**
  （`get()` は `{"must_master": true}` を返す）——実行時の判定はストレージのキーを読み取るので、
  `master` キー名で読み取らないでください
- 設定は変更されると即座に有効化（ホットアップデート）、フォーマットの検証が警告されます（未知のパラメータ / 不正なエントリは無視されます）

## リンク制御：認領とブロック

> [!NOTE]
> `event.done()` / `event.mark_processed()` の `claim=` / `stop=` パラメータは ErisPulse **2.7.1+** が必要です。

ErisPulse は「認領」と「ブロック」の2つの正交的な概念を解き、`event.done()` で統一的に制御することで、コマンド処理の周りにログ、監査、権限などの観測層を重ねることができます。

**2つの概念の正確な定義**：

- **認領（claim）**：イベントがこのハンドラによって処理されたことをマークします（`_processed` に書き込みます）。コマンド分発器は認領されたイベントを見ると**重複を避ける**——同じメッセージが複数のコマンドハンドラに処理されないようにします。典型的なシナリオ：コマンドがマッチした後に認領し、コマンド分発器が再介入しないようにします。
- **ブロック（stop）**：イベントが**より低い優先度**のハンドラに伝播しないようにします（`_propagation_stopped` に書き込みます）。より低い優先度のハンドラはこのイベントを見なくなります。典型的なシナリオ：より高い優先度のハンドラがイベントを完全に処理した後、より低い優先度のハンドラが実行されないようにしたい場合。

| `event.done(...)` | 認領 | ブロック | シナリオ |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | コマンド / ハンドラが処理完了した標準的なやり方 |
| `event.done(stop=False)` | ✔ | ✘ | 認領のみ、低優先度の観測者（ログ / 統計）が残る |
| `event.done(claim=False)` | ✘ | ✔ | ブロックのみ（ファイアウォール / リクエスト制限）、認領はしない |

`event.done(claim=, stop=)` は `event.mark_processed(claim=, stop=)` の別名で、パラメータと動作は完全に等価です。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認領 + ブロック（コマンド処理完了の標準的なやり方）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認領のみ：低優先度は残る（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロックのみ：低優先度は実行されないが、認領はしない
```

### コマンドと返信の block 設定

**コマンドがマッチすると認領**：メッセージが登録されたコマンド名（サブコマンド/エイリアスを含む）にマッチすると、権限や作用域の判定結果に関わらず、認領され、デフォルトでブロックされます——権限拒否されたコマンドは低優先度のメッセージハンドラに漏れることはありません（重複応答を防ぐ）。

`block` 設定を解除して、低優先度の観測者（ログ / 審計 / 権限）がこれらのメッセージを見られるようにすることができます：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度のハンドラに流れる（認領は影響しない、重複消費はしない）

[ErisPulse.event.wait_reply]
block = false   # wait_reply で消費された返信は低優先度のハンドラに流れる
```

> 注意：`block` は**ブロック**（stop）のみを制御しますが、**認領**（claim）には影響しません——マッチしたコマンドは決してメッセージハンドラに重複消費されません；コマンドにマッチしないメッセージは通常通りメッセージハンドラに流れます。

## 通知イベント処理

### 友達追加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"友達追加ありがとうございます、{nickname}！")
```

### グループメンバー増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"ようこそ、{user_id} さん、グループ {group_id} へ！")
```

### グループメンバー減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"{user_id} さんがグループ {group_id} から退出しました")
```

## リクエストイベント処理

### 友達リクエスト

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"友達リクエストを受け取りました: {user_id}, 附言: {comment}")
    
    # アダプタAPIを使ってリクエストを処理することもできます
    # 具体的な実装は各アダプタのドキュメントを参照してください
```

### グループ招待リクエスト

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"グループ {group_id} の招待、{user_id} さんからです")
```

## メタイベント処理

### 接続イベント

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} プラットフォームが接続されました")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} プラットフォームが切断されました")
```

### ハートビートイベント

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} ハートビート検出")
```

### Botステータス照会

アダプタがメタイベントを送信すると、フレームワークは自動的にBotのステータスを追跡し、いつでも照会できます：

```python
from ErisPulse import sdk

# 特定のBotがオンラインかどうかを確認
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Botはオンラインです")

# 現在オンラインのすべてのBotをリストアップ
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 完全なステータスサマリーを取得
summary = sdk.adapter.get_status_summary()
```

## インタラクティブ処理

### replyメソッドを使って返信を送信

`event.reply()`メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを備え、メッセージの送信を便利にします：

```python
# 簡単な返信
await event.reply("こんにちは")

# 異なるタイプのメッセージを送信
await event.reply("http://example.com/image.jpg", method="Image")  # 画像
await event.reply("http://example.com/voice.mp3", method="Voice")  # 音声

# 単一のユーザーに@
await event.reply("こんにちは", at_users=["user123"])

# 複数のユーザーに@
await event.reply("皆さんこんにちは", at_users=["user1", "user2", "user3"])

# メッセージに返信
await event.reply("返信内容", reply_to="msg_id")

# 全体に@
await event.reply("お知らせ", at_all=True)

# 組み合わせ：@ユーザー + 返信メッセージ
await event.reply("内容", at_users=["user1"], reply_to="msg_id")
```

### ユーザーの返信を待つ

```python
@command("ask", help="ユーザーに尋ねる")
async def ask_handler(event):
    await event.reply("あなたの名前を教えてください:")
    
    # 30秒のタイムアウトでユーザーの返信を待つ
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"こんにちは、{name}！")
    else:
        await event.reply("タイムアウトしました。もう一度入力してください。")
```

> [!TIP]
> **待機中でもコマンドは使用可能**（2.8.3+）：コマンドプレフィックスで始まり、登録されたコマンドにマッチするメッセージ（例：`/cancel`）は**返信内容としてではなく、コマンドとして実行**されます。待機は中断されず、ユーザーはいつでもキャンセル/切り替えができます。コマンド実行後も返信を続けることができます。以前の動作で「すべてのテキストを待つ」必要がある場合：`ErisPulse.event.wait_reply.cmdpass = true` を設定するか、`wait_reply(cmdpass=True)` を一時的に使用してください。

### 認証付きの待機返信

```python
@command("age", help="年齢を尋ねる")
async def age_handler(event):
    def validate_age(event_data):
        """年齢が有効かどうかを認証"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("あなたの年齢を入力してください (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"あなたの年齢は {age} 歳です")
    else:
        await event.reply("入力が無効またはタイムアウトしました")
```

### コールバック付きの待機返信

```python
@command("confirm", help="操作を確認")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["はい", "yes", "y"]:
            await event.reply("操作が確認されました！")
        else:
            await event.reply("操作がキャンセルされました。")
    
    await event.reply("この操作を実行しますか？(はい/いいえ)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### 確認対話 (confirm)

ユーザーの確認/否定を待つ。自動的に組み込みの日本語/英語の確認語を認識します：

```python
@command("confirm", help="操作を確認")
async def confirm_handler(event):
    if await event.confirm("この操作を実行しますか？"):
        await event.reply("確認済み、実行中...")
    else:
        await event.reply("キャンセルされました")

# 自定義確認語
if await event.confirm("続ける？", yes_words={"go", "続ける"}, no_words={"stop", "停止"}):
    pass
```

### 選択メニュー (choose)

ユーザーは選択番号または選択項目を入力できます：

```python
@command("choose", help="選択")
async def choose_handler(event):
    choice = await event.choose(
        "色を選択してください：",
        ["赤", "緑", "青"]
    )
    
    if choice is not None:
        colors = ["赤", "緑", "青"]
        await event.reply(f"選択しました：{colors[choice]}")
    else:
        await event.reply("選択時間切れ")
```

**マージモード**：`merge_prompt=True` の場合、選択項目をプロンプトに統合し、指定された `method` で1つのメッセージとして送信します：

```python
# Markdownでマージされたプロンプト + 選択項目を送信
choice = await event.choose(
    "## 色を選択してください\n{options}\n番号を入力してください",
    ["赤", "緑", "青"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` 占位符は選択項目の挿入位置を制御します；記述しない場合はプロンプトの末尾に追加されます。
> `placeholder` パラメータでカスタム占位符（例：`placeholder="[choices]"`）を指定できます。
> `options_format="auto"`（デフォルト）は、`method` に応じて自動的に形式を選択します：Markdown→無序リスト、Html→順序リスト、その他→テキストリスト。
> テキストメソッド（Text/Markdown/Htmlなど）はデフォルトで選択項目を末尾にマージします；非テキストメソッド（Imageなど）はデフォルトで2つのメッセージに分割します。

### フォーム収集 (collect)

複数ステップでユーザー入力を収集します：

```python
@command("register", help="登録")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "名前を入力してください："},
        {"key": "age", "prompt": "年齢を入力してください：", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "メールアドレスを入力してください："}
    ])
    
    if data:
        await event.reply(f"登録完了！\n名前：{data['name']}\n年齢：{data['age']}\nメールアドレス：{data['email']}")
    else:
        await event.reply("登録時間切れまたは入力が無効")
```

### 任意のイベントを待つ (wait_for)

特定の条件を満たす任意のイベントを待つ、同一ユーザーに限定されない：

```python
@command("wait_member", help="新メンバーを待つ")
async def wait_member_handler(event):
    await event.reply("新メンバーの加入を待っています...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"ようこそ、{evt.get_user_id()} さん！")
    else:
        await event.reply("時間切れ")
```

### 多段対話 (conversation)

インタラクティブな多段対話コンテキストを作成します：

```python
@command("survey", help="アンケート")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("アンケートにご協力ありがとうございます！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("対話が時間切れ、さようなら！")
            break
        
        text = reply.get_text()
        
        if text == "終了":
            await conv.say("さようなら！")
            break
        
        await conv.say(f"入力内容：{text}、続行するか「終了」で終了")
```

### 組み込みの確認語

ErisPulse は中英の確認語の集合を内蔵しています：

- **確認語** (`CONFIRM_YES_WORDS`): はい、yes、y、確認、確定、好、いい、ok、true、対、うん、行、同意、問題ない...
- **否定語** (`CONFIRM_NO_WORDS`): 否、no、n、キャンセル、いいえ、不要、だめ、cancel、false、間違っている、拒否、できない...

## イベントデータのアクセス

### Eventオブジェクトの一般的なメソッド

```python
@command("info")
async def info_handler(event):
    # 基本情報
    event_id = event.get_id()
    event_time = event.get_time()
    event_type = event.get_type()
    detail_type = event.get_detail_type()
    
    # 送信者情報
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    
    # メッセージ内容
    message_segments = event.get_message()
    alt_message = event.get_alt_message()
    text = event.get_text()
    
    # グループ情報
    group_id = event.get_group_id()
    
    # ロボット情報
    self_id = event.get_self_user_id()
    self_platform = event.get_self_platform()
    
    # 元データ
    raw_data = event.get_raw()
    raw_type = event.get_raw_type()
    
    # プラットフォーム情報
    platform = event.get_platform()
    
    # メッセージタイプの判定
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # コマンド情報
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### プラットフォーム拡張メソッド

内蔵メソッドの他、各プラットフォームアダプタはプラットフォーム固有のメソッドを登録し、プラットフォーム固有のデータにアクセスしやすくします。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # プラットフォームに応じて固有メソッドを呼び出す
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram固有メソッド
    elif platform == "email":
        subject = event.get_subject()           # メール固有メソッド
```

プラットフォームが特定のメソッドを登録しているかどうかは、そのプラットフォームがどのようなメソッドを登録しているかを確認することができます。

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各プラットフォームが登録する固有メソッドは、対応する [プラットフォームドキュメント](../platform-guide/) を参照してください。

## イベントデータの添付ファイル直接取得

ユーザーが送信した画像 / 音声 / 動画 / ファイルは、メッセージセグメントを解析したり、file_id と URL を区別したり、ダウンロードを橋渡ししたりする必要がありません。イベントオブジェクトは3つのメソッドを提供します：

| インターフェース | 戻り値 | 解析と I/O |
|------|------|------|
| `event.files` | 元のメディアセグメントの参照リスト | 解析ゼロ、I/Oゼロ |
| `await event.get_files(type="data")` | 全ての添付ファイルのリスト | 最初の解析とローカルに保存された `ep:` リソース、以降はイベントインスタンスのキャッシュを共有 |
| `await event.get_file(type="data")` | 最初の添付ファイル；メディアセグメントがない場合は `None` | `get_files` とキャッシュを共有 |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # 元のメディアセグメントの参照、解析ゼロ I/Oゼロ
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # 全ての添付ファイル（バイト列）
    for f in files:
        if "error" in f:                 # 単一セグメントの解析失敗は他の添付ファイルに影響しない
            sdk.logger.warning(f"添付ファイルの解析に失敗しました: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} バイト")

    first = await event.get_file()               # 最初の添付ファイル（添付ファイルがない場合は None）
    paths = await event.get_files(type="path")   # 全ての添付ファイルをローカルパスに保存
    urls = await event.get_files(type="url")     # 全ての添付ファイルのプラットフォーム元 URL
```

フレームワークはメッセージの最上位の `image` / `audio` / `video` / `file` メディアセグメントを収集し、各セグメントをソースに応じて解析し、フレームワークのファイルバックエンド（内容アドレス、`sdk.file`）に保存します：

| セグメントのソース | 解析方法 |
|--------|---------|
| `data.file_id` が `ep:` で始まる | フレームワークのファイルバックエンド（`sdk.file`）で解析し、アダプタ間で利用可能 |
| `data.file_id` がプラットフォームの ID である | 本イベントアダプタの `adapter.Api.get_file` で解析；失敗した場合はセグメント内に含まれる http(s) ソース URL（`data.url` / `data.file`）に回退し、それでも失敗した場合（セグメント内に URL がない）は、その項目に `error` が記録される |
| `data.file` が bytes である | 直接保存 |
| `data.file` がローカルパスである | 読み取って保存 |
| `data.file` が URL である | フレームワークの HTTP クライアントを使ってダウンロードして保存 |

各添付ファイル項目は常に `segment_type` / `name` / `file_id`（`ep:` 規格 ID に限定）/ `source_file_id`（プラットフォームの元の ID、なければ空文字）/ `sha256` / `size` を含み、`type` に応じて負荷を付加します：

| type | 付加負荷 | 説明 |
|------|---------|------|
| `data`（デフォルト） | `data`（bytes） | 添付ファイルのバイト列 |
| `path` | `path` | フレームワークのファイルバックエンドのローカルパス |
| `url` | `url` | プラットフォーム元の URL；このセグメントにプラットフォーム元の URL がない場合は `error` で記録される |
| `ref` | なし | `file_id` / メタデータ / `size` / `sha256` のみ、負荷を含まない |

解析に失敗した項目は `error`（str）で記録され、**全体がクラッシュすることはない**。イベントにメディアセグメントがない場合、`get_files()` は空のリストを返し、`get_file()` は `None` を返す。同じイベントインスタンスの解析結果はキャッシュされ、繰り返し呼び出しは繰り返しダウンロードしない。

`inbound_pin = true` の場合、これは「到着時事前取得」です：イベントの作成時に実行中のイベントループがあれば、バックグラウンドで解析してフレームワークのファイルバックエンドに保存します；`get_files` / `get_file` は事前取得タスクを待って（共有結果、繰り返しダウンロードしない）、事前取得に失敗したセグメントは初回消費時に1回だけ再試行します。

```toml
[ErisPulse.file]
inbound_pin = true   # 入力メディアの到着時事前取得：イベントの作成時にバックグラウンドで解析して保存し、ep: file_id を発行
```

> ファイルバックエンドの割当 / TTL / ディレクトリの設定は [設定ガイド](../user-guide/configuration.md) を参照してください。

## イベント処理のベストプラクティス

### 1. 例外処理

```python
@command("process")
async def process_handler(event):
    try:
        # ビジネスロジック
        result = await do_some_work()
        await event.reply(f"結果: {result}")
    except ValueError as e:
        # 予期されたビジネスエラー
        await event.reply(f"パラメータエラー: {e}")
    except Exception as e:
        # 予期されないエラー
        sdk.logger.error(f"処理失敗: {e}")
        await event.reply("処理失敗、後で再試行してください")
```

### 2. ログ記録

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"メッセージ処理: {user_id} - {text}")
    
    # モジュール独自のログを使用
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"詳細なデバッグ情報")
```

### 3. 条件処理

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """条件処理 - ハンドラ内で判定"""
    # 特定のユーザーのメッセージだけを処理
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 特定のキーワードを含むメッセージだけを処理
    if "キーワード" not in event.get_text():
        return
    
    await event.reply("条件が満たされました、メッセージを処理します")
```

## 次に進む

- **イベントオブジェクト自体を操作したい場合**：[Eventラッパークラスの詳細](../developer-guide/modules/event-wrapper.md)を参照し、Eventの全メソッドの権威あるリファレンスを確認してください。
- **より複雑なメッセージを送信したい場合**：[プラットフォーム特徴ガイド](../platform-guide/README.md)でSendDSLチェーン送信、送信ルール、バッチ構築の詳細を確認してください。[一般的なタスクの例](common-tasks.md)には、リトライ / タイムアウト / バッチの既成コードがあります。
- **機能を書き終えて設定とデプロイが必要な場合**：[ユーザー使用ガイド](../user-guide/)に進み、設定ファイルとCLI管理はすべてそこにあります。



### IDE 补全

# 型スタブ生成（IDE 補完）

> [!TIP]
> **このドキュメントを読むべきケース**：IDE の補完にアダプターのプラットフォーム固有メソッド（例：云湖の `Board`）やモジュールのカスタムメソッドが表示されない場合は、`epsdk types` コマンドを 1 回実行して型スタブを生成すれば解決します。不要であれば読み飛ばしてください。

ErisPulse は entry-points を通じてモジュール/アダプターを動的に検出するため、エントリーポイントからは静的な段階でユーザークラスの具体的な型を知ることができません。
`epsdk types` コマンドは、インストール済みのモジュール/アダプターをスキャンして型スタブファイルを生成します。これにより、ユーザーはこれらの型を変数アノテーションとして使用できるようになり、IDE 補完を受けられます。

## 核心設計原則

スタブファイルは**型のみをエクスポート**し、実行時のインスタンスは一切提供しません。

- すべてのインポートは ``TYPE_CHECKING`` の下で行われ、**実行時のオーバーヘッドはゼロ、動作の変更も一切ありません**
- クラス名はエントリーポイント名の PascalCase 形式を採用します（例: ``yunhu`` → ``Yunhu``）。これは ``sdk.adapter.get()`` / ``sdk.module.get()`` に渡す名前に対応しています
- ユーザーはコード内で通常通り ``sdk.module.get(...)`` / ``sdk.adapter.get(...)`` を使用してインスタンスを取得しますが、インポートされた型は**変数の型注釈**にのみ使用します

## 基本的な使い方

プロジェクトのルートディレクトリで実行します：

```bash
epsdk types
```

現在のディレクトリに `_ep_types.py` が生成され、インストール済みのすべてのモジュール/アダプタの型が含まれます。

## コード内での使用方法

```python
from _ep_types import MyModule, Yunhu
from ErisPulse import sdk

# 導入された型を変数の型ヒントとして使用することで、IDE がそのクラスのメソッドを補完します
my_mod: MyModule = sdk.module.get("MyModule")
my_mod.hello()                  # ← IDE が hello を補完

my_adapter: Yunhu = sdk.adapter.get("yunhu")
await my_adapter.Send.To("group", "123").Board(...)   # ← プラットフォーム固有のメソッドを補完
```

## 動作原理

1. `erispulse.adapter` / `erispulse.module` entry-points のスキャン
2. サブプロセスを介して、対象の Python 環境内でインスペクションを行い、各アダプタ/モジュールの実際のクラス情報を収集（モジュールパスと限定名を含む）
3. `.py` ファイルを生成し、以下を含む：
   - `TYPE_CHECKING` の下ではすべての ``from xxx import Yyy as Zzz`` が有効
   - ``Zzz`` は entry-point 名の PascalCase 形式
4. IDE は ``TYPE_CHECKING`` 部分を読み取り、補完を提供する。実行時にはコードは一切実行されない

生成されたスタブの例：

```python
# _ep_types.py（自動生成）
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # アダプタ
    from MyAdapter.Core import MyAdapter as MyAdapter
    from YunhuAdapter.Core import YunhuAdapter as Yunhu

    # モジュール
    from MyModule.Core import Main as MyModule

    __all__ = ['MyAdapter', 'Yunhu', 'MyModule']
```

## コマンドオプション

| オプション | 説明 |
|------|------|
| `-o, --output PATH` | 出力ファイルのパスを指定します（デフォルト: `./_ep_types.py`） |
| `--force` | 既存のスタブファイルを上書きします |
| `--adapters-only` | アダプターのみをスキャンします |
| `--modules-only` | モジュールのみをスキャンします |

## 再生成のタイミング

- 新しいモジュールやアダプターをインストール/アンインストールした後
- モジュール/アダプターが公開 API を更新した後
- IDEの補完が機能しない、または型が期限切れになった場合

## SendDSL 標準メソッドとの関係

`SendDSL` 基底クラスには、標準の送信メソッド（Text/Image/Voice/Video/File）が既に組み込まれており、どのような方法で取得した `SendDSL` インスタンスでも、これらのメソッドが補完されます。  
`types` コマンドは主に、**プラットフォーム固有のメソッド**（例：雲湖の `Board`、沙盒の `Dice`）および**モジュール固有のメソッド**を補完するために使用されます。

## 次のステップ

- **どの送信メソッドがすべてのプラットフォームで共通して使えるか知りたい**：[SendDSL 詳解](../developer-guide/adapters/send-dsl.md) をご覧ください。Text / Image / Voice などの標準メソッドの権威ある説明が載っています
- **独自のアダプターを開発している場合**：[アダプター開発入門](../developer-guide/adapters/getting-started.md) からアダプタープロジェクトの作成を始めましょう



=====
适配器开发
=====


### 适配器开发入门

# アダプタ開発入門

> [!TIP]
> **この記事を読むべきタイミング**：アダプタ開発の入門記事（必読）。ゼロからアダプタを作成し、アダプタの役割範囲とプロジェクト構造を理解します。読了後は、[イベントコンバーター](converter.md) と [SendDSL 詳解](send-dsl.md) に必要な部分だけを参照してください。

この記事を読み終えると、イベントを受け取り、メッセージを送信できる最小限のアダプタ（メインクラス + コンバーター + Send）が完成し、各コンポーネントの役割範囲が明確になります。新しいプラットフォームに接続するすべての作業はここから始まります。

## アダプタの概要

### アダプタとは何か

アダプタは、ErisPulse と各メッセージプラットフォームの間の橋渡し役です。主な機能は以下の通りです：

1. **正方向変換**：プラットフォームのイベントを受け取り、OneBot12 標準形式に変換する（Converter）
2. **逆方向変換**：OneBot12 メッセージセグメントをプラットフォームの API 呼び出しに変換する（`Raw_ob12`）
3. プラットフォームとの接続を管理する（WebSocket/WebHook）
4. 統一された SendDSL メッセージ送信インターフェースを提供する

### アダプタのアーキテクチャ

```mermaid
flowchart LR
    subgraph receive["正方向変換（受信）"]
        direction TB
        P1["プラットフォームイベント"] --> C1["Converter.convert()"] --> O1["OneBot12 標準イベント"] --> S1["イベントシステム"] --> M1["モジュール処理"]
    end
    subgraph send["逆方向変換（送信）"]
        direction TB
        M2["モジュールがメッセージを構築"] --> R1["Send.Raw_ob12()"] --> N1["プラットフォームのネイティブ API 呼び出し"] --> R2["標準応答形式"]
    end
```

## ディレクトリ構造

標準的なアダプタのパッケージ構造は以下の通りです：

```
MyAdapter/
├── pyproject.toml          # プロジェクト設定
├── README.md               # プロジェクト説明
├── LICENSE                 # ライセンス
└── MyAdapter/
    ├── __init__.py          # パッケージエントリ
    ├── Core.py               # アダプタメインクラス
    └── Converter.py          # イベントコンバーター
```

## 快速開始

### 1. プロジェクトの作成

プロジェクトの完全な骨格（pyproject、メインクラス、コンバーターを含む）を直接生成することを推奨します：

```bash
# パッケージ化・公開用の標準プロジェクト
epsdk create adapter -n MyAdapter

# ローカルアダプタープラグイン（パッケージ化不要、plugins/ ディレクトリに配置すると自動的にロードされる、下記「ローカル開発」参照）
epsdk create adapter -n MyAdapter --local
```

脚手架はデフォルトで WebSocket サーバーの骨格を生成します。プラットフォームの接続方法が異なる場合は、`--template` を使って通信モードのテンプレートを選択できます（使用可能な半成品の基底クラスが生成され、`start`/`shutdown` を自分で書く必要はありません）：

```bash
epsdk create adapter -n MyAdapter --template polling   # HTTP ポーリング型（getUpdates で取得）
epsdk create adapter -n MyAdapter --template webhook   # HTTP ウェブフック型（プラットフォームがプッシュ）
epsdk create adapter -n MyAdapter --template account   # アカウントごとの接続型（アカウントごとに1つの接続）
```

> 四つの接続モードの違いと半成品基底クラスの最小実装は、[アダプタのコア概念 - 接続モードの半成品基底クラス](core-concepts.md#接続モードの半成品基底クラス) を参照してください。実行可能な完全な例は、リポジトリの `examples/example-adapter-polling/`、`examples/example-adapter-webhook/` および `examples/example-adapter-account/` を参照してください。

手動で作成することも可能です：

```bash
mkdir MyAdapter && cd MyAdapter
```

### 2. pyproject.toml の作成

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "MyAdapterプラットフォームアダプタ"
readme = "README.md"
requires-python = ">=3.11"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]

dependencies = [
    "ErisPulse>=2.4.0"  # ErisPulse には aiohttp が内蔵されているため、通常は別途依存関係を指定する必要はない
]

[project.urls]
"homepage" = "https://github.com/yourname/MyAdapter"

[project.entry-points."erispulse.adapter"]
"MyAdapter" = "MyAdapter:MyAdapter"
```

### 3. アダプタのメインクラスの作成

フレームワークは `ConfigClass` / `AccountConfigClass` という宣言的な設定管理を提供しており、アダプタは設定クラスを宣言するだけで自動的に設定の読み込み、検証、および設定テンプレートの生成が行われます。

```python
# MyAdapter/Core.py
from dataclasses import dataclass, field
# 推奨のルートインポート（2.10以降）：一般的なシンボルはルートパッケージから直接インポートし、深いパスも互換性がある
from ErisPulse import BaseAdapter, BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    """MyAdapter 設定"""
    api_endpoint: str = field(
        default="https://api.example.com",
        metadata={
            "description": {"i18n": "my_adapter.api_endpoint", "default": "API アドレス"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "プラットフォームトークン"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 2},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # 設定クラスを宣言し、フレームワークが自動管理
    
    # __init__ をオーバーライドする必要はない！フレームワークが自動的に処理する：
    # - self.sdk / self.logger が自動的に設定される
    # - self.cfg が設定をリアルタイムで読み取る
    # - self.Send / self.Request が自動的に初期化される
    
    def _setup_converter(self):
        from .Converter import MyPlatformConverter
        return MyPlatformConverter()
```

> ⚠️ **__init__ について**：新バージョンでは `BaseAdapter.__init__(self, sdk=None)` が SDK リファレンス、ログ初期化、設定の読み込みを自動的に処理する。ほとんどのアダプタは `__init__` をオーバーライドする必要はない。詳しくは [__init__ 注意事項](#init-注意事项) を参照してください。

> ⚠️ **super().__init__() について**：`BaseAdapter.__init__()` は `Send` と `Request` ファクトリのインスタンスを作成する。呼び出さないと、すべてのメッセージ送信とリクエスト操作で `AttributeError` が発生する。詳しくは [__init__ 注意事項](#init-注意事项) を参照してください。

### 4. 必須メソッドの実装

```python
class MyAdapter(BaseAdapter):
    # ... __init__ コード ...

    async def start(self):
        """アダプタを起動する（実装が必要）"""
        # WebSocket または WebHook ルートを登録
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler
        )
        self.logger.info("アダプタが起動しました")
    
    async def shutdown(self):
        """アダプタを終了する（実装が必要）"""
        router.unregister_websocket(
            module_name="myplatform",
            path="/ws"
        )
        # 接続やリソースのクリーンアップ
        self.logger.info("アダプタが終了しました")
    
    async def call_api(self, endpoint: str, **params):
        """プラットフォームの API を呼び出す（実装が必要）"""
        raise NotImplementedError("call_api を実装する必要があります")
```

#### メタイベントの送信

アダプタはフレームワークが Bot のオンライン状態を追跡できるように、メタイベントを送信する必要があります。`emit_meta()` を使用すると、1行で簡単に実現できます：

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # 登録されたプラットフォーム名が Bot 自身の識別子

        # Bot がオンライン
        await self.emit_meta("connect", bot_id, user_name="MyBot")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Bot がオフライン
            await self.emit_meta("disconnect", bot_id)
```

> Bot の状態管理とメタイベントの詳細については、[アダプタのベストプラクティス - Bot の状態管理](best-practices.md#bot-状態管理と-meta-イベント) を参照してください。

### 5. Send クラスの実装

`At`/`AtAll`/`Reply` 修飾子はフレームワークの SendDSL 基底クラスに内蔵されているため、アダプタは `Raw_ob12` と具体的な送信メソッドを実装するだけでよい。

フレームワークは以下の2つの重要な補助メソッドを提供する：
- `self._apply_modifiers(message)` — 修飾子（At/AtAll/Reply）をメッセージセグメントに自動的に統合する
- `self.send_context` — 送信コンテキスト辞書（`target_type`、`target_id`、`account_id`）を取得する

```python
import asyncio

class MyAdapter(BaseAdapter):
    # ... 他のコード ...

    class Send(BaseAdapter.Send):

        def Raw_ob12(self, message, **kwargs):
            """
            OneBot12 形式のメッセージを送信する（実装が必要）

            _apply_modifiers を使用して修飾子の状態を自動的に統合し、send_context を使用して送信コンテキストを取得する。
            """
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs
                )
            return asyncio.create_task(_do_send())

        # Text/Image/Voice/Video/File/Location は SendDSL 基底クラスから継承されているため、
        # 通常は Raw_ob12 に委任するだけで実装を繰り返す必要はない。
        # プラットフォーム固有のロジックが必要な場合は、個別のメソッドをオーバーライドできる：
        # def Text(self, text: str):
        #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**メディア送信メソッド（Image/Video/File）の実装の要点：**

- 基底クラスのデフォルト実装は `file` パラメータを OneBot12 メッセージセグメントにカプセル化して `Raw_ob12` に渡し、アダプタは `Raw_ob12` でダウンロード/アップロードを処理する
- `file` パラメータは `bytes` 二進データと `str` URL 両方の形式に対応する
- URL が渡された場合は、まずファイルをダウンロードしてからプラットフォームにアップロードする
- プラットフォームは通常、まずアップロード API を呼び出してファイル識別子を取得し、次に送信 API を呼び出す

**ファイル操作（upload_file / get_file）と ep: リソース：**

- `Api` 内部クラスは基底クラスの `upload_file` / `get_file` を継承：デフォルトは `call_api` を透過的に渡す。アダプタが `10002`（サポートされていない操作）を返す場合、フレームワークのデフォルトファイルバックエンド（`sdk.file`）が対応する—`upload_file` はファイルを保存して `ep:<sha256>` file_id を発行し、`get_file` は `ep:` プレフィックスの id を解析する（プラットフォームのネイティブ id は対応せず、`call_api` を透過的に渡して発生させたアダプタに返す）
- プラットフォームにネイティブなファイルインターフェースがある場合は、`Api.upload_file` / `Api.get_file` をオーバーライドしてプラットフォーム API にマッピングする。ネイティブなインターフェースがない場合は実装する必要はなく、`10002` 透過で対応する
- メディア送信メソッド（Image/Voice/Video/File）の `file` パラメータは `ep:` フレームワーク file_id をサポートする：基底クラスはフレームワークのファイルマッピングを通じてローカルリソースに統一し、アダプタにアップロードを処理させる
- イベントの添付ファイルを直接取得する（`event.get_files()` / `event.get_file()`）は、メディアセグメントを `ep:` リソースに解析する。使い方は [モジュール開発の入門](../modules/getting-started.md) を参照してください

**`__getattr__` マジックメソッド：**

- メソッド名の大小文字を区別しない（`Text`、`text`、`TEXT` はすべて呼び出し可能）
- 定義されていないメソッドはエラーではなく、メッセージを返す

**`Raw_ob12` メソッド：**

- OneBot12 標準メッセージ形式をプラットフォーム形式に変換して送信する
- `self._apply_modifiers(message)` を使用して At/AtAll/Reply 修飾子を自動的に処理する
- `**self.send_context` を使用して送信先情報とアカウント情報を渡す

### 6. コンバーターの実装

```python
# MyAdapter/Converter.py
import time
import uuid

class MyPlatformConverter:
    def convert(self, raw_event):
        """プラットフォームの生のイベントを OneBot12 標準形式に変換する"""
        if not isinstance(raw_event, dict):
            return None
        
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_event_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
    
    def _convert_event_type(self, event_type):
        """イベントタイプを変換する"""
        type_map = {
            "message": "message",
            "notice": "notice"
        }
        return type_map.get(event_type, "unknown")
    
    def _convert_detail_type(self, raw_event):
        """詳細タイプを変換する"""
        return "private"  # 簡略化された例
```

### 7. Request クラスの実装（リクエスト操作）

プラットフォームがフレンドリクエスト、グループ招待など、Bot が決定を下す必要があるリクエストをサポートしている場合は、`Request` 内部クラスを実装できます：

```python
from ErisPulse import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    # ... Send および他のコード ...

    class Request(RequestDSL):
        """リクエスト操作の実装（フレンドリクエスト、グループ招待など）"""

        # 公開エントリーポイント accept()/reject() は基底クラスが提供する（scope 認証ゲート + タスクラッピング），
        # アダプタは _do_accept / _do_reject をオーバーライドして、標準のレスポンス dict を直接返す
        async def _do_accept(self, **kwargs) -> dict:
            """リクエストを承認する"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=True,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }

        async def _do_reject(self, **kwargs) -> dict:
            """リクエストを拒否する（_do_accept と同じ構造：approve=False）"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=False,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }
```

モジュール開発者の使用方法：

```python
from ErisPulse import request

@request.on_friend_request()
async def handle_friend_request(event):
    # Event による便利なメソッド
    await event.approve()
    # またはアダプタを直接操作する
    await adapter.myplatform.Request("req_id").accept()
```

> プラットフォームがリクエスト操作をサポートしていない場合は、`Request` 内部クラスを実装する必要はありません。基底クラスはデフォルトで `retcode=10002`（サポートされていない操作）を返します。詳しくは [リクエスト操作の規格](../../standards/request-action-spec.md) を参照してください。

### 8. パッケージエントリの作成

```python
# MyAdapter/__init__.py
from .Core import MyAdapter
```

## ローカル開発（パッケージ化不要）

モジュールと同様、アダプタもプロジェクトのローカルプラグインディレクトリ（デフォルトは `plugins/`、`ErisPulse.framework.plugins_dir` で設定可能）に配置して直接開発できます。**`pip install -e .` は不要です**：

```bash
# ローカルアダプタプラグインの生成
epsdk create adapter -n MyAdapter --local
# 生成される構造：
# plugins/
# └── MyAdapter/
#     ├── __init__.py
#     ├── Core.py
#     └── Converter.py
```

フレームワークの起動時に、プラグインディレクトリを自動スキャンし、含まれているモジュールとアダプタをロードします（entry-point でインストールされたパッケージと同じ扱い：有効化状態、構成宣言、ホットリロード、アンロードクリーンアップがすべて同じです）：

- **識別ルール**：`__init__.py` を含むパッケージディレクトリまたは単一の `.py` ファイルでも認識されます。`Main` という名前のクラスが優先的に認識され、なければプラグイン内の最初の `BaseAdapter` / `BaseModule` 子クラスが選択されます
- **同名の上書き**：ローカルプラグインと PyPI でインストールされたアダプタが同名の場合、ローカルプラグインが優先されます（デバッグ用に上書きできます）
- **ホットリロード**：`sdk.enable_plugin_hot_reload()` で有効化されたプラグインディレクトリの監視はアダプタにも適用されます。アダプタのコードレベルのホットリロードは 2.11 から提供されています—`await sdk.adapter.reload("プラットフォーム名")` または `await sdk.reload_adapter("プラットフォーム名")`（構文チェック → クリーンアップ → キャッシュクリアと再ロード → 再登録と起動、失敗時は自動ロールバック；詳細は [アーキテクチャ概要](../../architecture.md) を参照）

### ローカルプラグインから公開へ

ローカルで検証が完了したら、`pack` サブコマンドを使ってプラグインを一括で公開可能な標準プロジェクトに変換します（対話的にプラグインを選択し、メタ情報を補完し、entry-point を含む pyproject を生成します）：

```bash
epsdk create pack
# プラグインディレクトリ内のプラグインを選択 → プロジェクト名/説明/作者を入力 → MyAdapter/ プロジェクトディレクトリを生成
cd MyAdapter
pip install -e .   # 標準インストールに変換；その後、公開プロセスに従って PyPI にアップロード
```

> **ヒント**：変換後は、`plugins/` ディレクトリから元のファイルを削除することを推奨します。同名のローカルプラグインとインストールされたパッケージが重複してロードされるのを防ぎます（ローカルが優先されるため、インストールされたパッケージが有効になっているように誤認する可能性があります）。

## 依存性宣言（オプション、2.8.0+）

アダプタは他のアダプタやモジュールへの依存を宣言し、アダプタ間の連携とオプション機能を実現できます：

```python
from typing import ClassVar

class MyAdapter(BaseAdapter):
    # ハード依存：存在しない場合、起動をスキップし、警告と status=skipped-dependency イベントを発生
    depends: ClassVar[dict] = {
        "adapters": ["onebot11"],   # 依存するアダプタ（プラットフォーム名）
        "modules": ["TranslateEngine"],  # 依存するモジュール（登録名）
    }
    # ソフト依存：存在しない場合でも起動に影響しない；モジュールのロード/アンロード時にコールバックを受ける（オプション機能モード）
    optional_modules: ClassVar[list] = ["TranslateEngine"]
```

- **起動順序**：モジュールのハード依存を宣言したアダプタは、**モジュールの初期化が完了した後に起動**されます
- **ソフト依存通知**：`optional_modules`（またはモジュールのハード依存）に含まれるモジュールがロードされたときに `on_dependency_ready(module_name)` を呼び出し、アンロードされたときに `on_dependency_lost(module_name)` を呼び出します（デフォルトでは空実装で、オーバーライドして遅いロードやホットリロードの状況をカバーできます）：

```python
async def on_dependency_ready(self, module_name):
    """ソフト依存モジュールが準備完了：対応するオプション機能を有効化"""
    if module_name == "TranslateEngine":
        self._translate = self.sdk.TranslateEngine

async def on_dependency_lost(self, module_name):
    """ソフト依存モジュールが失われた：機能を降格"""
    if module_name == "TranslateEngine":
        self._translate = None
```

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

## `__init__` 注意事項

アダプタ開発では、`__init__` のオーバーライドが3つの層で必要になる場合があります。以下は各層の正しい使い方です。

### 1. BaseAdapter 層（ほとんどの場合オーバーライド不要）

`BaseAdapter.__init__(self, sdk=None)` は、`Send` / `Request` ファクトリインスタンスの作成を担当し、以下の処理を自動的に行います：

- `sdk` パラメータを受け取り、`self.sdk`、`self.logger` を設定
- `ConfigClass` を宣言した場合、`self.cfg` を介してグローバル構成をリアルタイムに読み取る
- `AccountConfigClass` を宣言した場合、`self.accounts` を介して複数アカウントの構成をリアルタイムに読み取る

**ほとんどの場合、`__init__` をオーバーライドする必要はありません**。`ConfigClass` を宣言するだけで：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # 声明後、フレームワークが構成を自動管理
    
    async def start(self):
        cfg = self.cfg  # タイプセーフ、リアルタイムに読み取る
        ...
```

もし本当にカスタム初期化が必要な場合は、`super().__init__(sdk)` を呼び出すだけです：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # sdk を渡す
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

### 2. Send 内部クラス（ほとんどの場合オーバーライド不要）

`SendDSL.__init__` は、連鎖呼び出しの状態を渡します（ターゲットタイプ、ターゲットID、アカウントなど）。**ほとんどの場合、メソッド（`Raw_ob12`、`Text` など）をオーバーライドするだけで、`__init__` をオーバーライドする必要はありません**。

もし本当に必要（例えば、プラットフォーム特有の状態を初期化する場合）であれば、**すべてのパラメータを透かす必要があります**：

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        # パラメータ：adapter, target_type, target_id, account_id
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)  # ← 必須透かし
            self._my_state = None  # プラットフォーム特有の初期化
```

**なぜ透かす必要があるのか？** 連鎖呼び出しの各ステップは `self.__class__(...)` を通じて新しいインスタンスを作成します：

```python
adapter.Send.To("user", "123")               # → Send(adapter, "user", "123", None)
adapter.Send.To("user", "123").Using("bot1")  # → Send(adapter, "user", "123", "bot1")
```

もし `__init__` のシグネチャが一致しない、または `super()` を呼び出していない場合、連鎖呼び出しは中断します。

### 3. Request 内部クラス（ほとんどの場合オーバーライド不要）

Send と同じです。パラメータは `adapter`, `request_id`, `account_id` です：

```python
class MyAdapter(BaseAdapter):
    class Request(RequestDSL):
        # パラメータ：adapter, request_id, account_id
        def __init__(self, adapter, request_id=None, account_id=None):
            super().__init__(adapter, request_id, account_id)  # ← 必須透かし
            self._my_state = None  # プラットフォーム特有の初期化
```

### 総括

| 層 | 什么时候重写 | 必须做的事 |
|------|------------|-----------|
| **BaseAdapter** | 需要自定义初始化逻辑时 | `super().__init__(sdk)` （传入 sdk 参数） |
| **Send 内部类** | 需要初始化发送相关状态时 | `super().__init__(adapter, target_type, target_id, account_id)` |
| **Request 内部类** | 需要初始化请求相关状态时 | `super().__init__(adapter, request_id, account_id)` |
| 三个层面 | 大多数情况 | **声明 ConfigClass 即可，不碰 `__init__`** |

### 9. 接続情報とルート発見

アダプタがルートを登録した後、フレームワークはすべてのルート情報を記録します。ユーザーは以下の API を使用してアダプタの接続アドレスを確認できます：

```python
from ErisPulse import sdk

# アダプタの完全な接続情報を取得
info = sdk.adapter.get_connection_info("myplatform")
# {
#   "platform": "myplatform",
#   "status": "started",
#   "connection": {
#     "base_url": "http://localhost:8080",
#     "http_routes": [
#       {"path": "/myplatform/webhook", "method": "POST",
#        "url": "http://localhost:8080/myplatform/webhook"}
#     ],
#     "websocket_routes": [
#       {"path": "/myplatform/ws",
#        "url": "ws://localhost:8080/myplatform/ws"}
#     ]
#   }
# }

# すべての名前空間（アダプタ/モジュール）のルートをリストアップ
namespaces = sdk.router.list_namespaces()
# {"myplatform": {"http": ["/myplatform/webhook"], "websocket": ["/myplatform/ws"]}}

# 名前空間の完全な接続 URL を取得
urls = sdk.router.get_module_urls("myplatform")
# {"base_url": "http://localhost:8080", "http": [...], "websocket": [...]}

# 名前空間の詳細ルート情報を取得
routes = sdk.router.get_module_routes("myplatform")
# {"http": [{"path": "/myplatform/webhook", "methods": ["POST"]}],
#  "websocket": [{"path": "/myplatform/ws", "auth": false}]}
```

> **ヒント**：`get_connection_info()` が返す情報は、ユーザーに表示するのに適しています（例：WebUI）。プラットフォーム側のコールバックアドレスや WebSocket 接続アドレスを設定するのに役立ちます。ルート登録時の `module_name` は、ErisPulse でアダプタが登録する `platform` 名と完全に一致している必要があります。そうしないと、ルート発見が正しく関連付けられません。

### 10. SSE (Server-Sent Events) 支持

ErisPulse はサーバーに依存しない SSE を内蔵しており、モジュールやアダプタは `@sdk.router.sse()` を使って SSE エンドポイントを登録できます。

#### 基本的な使用法

```python
import asyncio
from ErisPulse import sdk

@sdk.router.sse("MyModule", "/events")
async def event_stream(sse):
    """SSE イベントを送信"""
    count = 0
    while not sse.closed:
        await sse.send({"count": count}, event="update")
        count += 1
        await asyncio.sleep(1)
```

#### リクエストパラメータの使用

ハンドラは `request` パラメータを宣言してクライアントリクエスト情報をアクセスできます：

```python
@sdk.router.sse("MyModule", "/events")
async def event_stream(request, sse):
    token = request.query_params.get("token")
    if not validate_token(token):
        await sse.close()
        return

    while not sse.closed:
        data = await fetch_data(token)
        await sse.send(data)
        await asyncio.sleep(5)
```

#### SseEmitter API

| メソッド | 説明 |
|------|------|
| `sse.send(data, event=None, id=None, retry=None)` | SSE イベントを送信。str 以外の data は自動的に JSON シリアライズされる |
| `sse.close()` | SSE 接続を安全に閉じる（安全に呼び出せる、複数回呼び出せる） |
| `sse.closed` | 接続が閉じられているかどうか |
| `sse.request` | クライアントリクエスト抽象 `HttpRequest`（query params、headers を読み取るのに使用可能；提供されていない場合は `None`） |

#### RouteGroup での使用

```python
api = sdk.router.group("MyModule", "/api", version="1")

@api.sse("/events")
async def events(sse):
    await sse.send({"msg": "hello"})
```

#### ルート発見

SSE ルートは自動的にルート発見 API に含まれます：

```python
# list_namespaces は "sse" キーを含む
sdk.router.list_namespaces()
# {"MyModule": {"http": [...], "websocket": [...], "sse": ["/MyModule/events"]}}

# get_module_routes は streaming: true をマークする
sdk.router.get_module_routes("MyModule")
# {"http": [...], "websocket": [...], "sse": [{"path": "/MyModule/events", "streaming": true}]}

# get_module_urls は完全な URL を生成する
sdk.router.get_module_urls("MyModule")
# {"sse": [{"path": "/MyModule/events", "url": "http://localhost:8080/MyModule/events"}]}
```

> **サーバーに依存しない設計**：`SseEmitter` はコールバックと下位の HTTP フレームワークを分離する。フレームワークは `register_sse()` と `@sse` デコレータを統一的な登録エントリとして提供し、アダプタは下位の HTTP フレームワークに直接依存することなく SSE エンドポイントを実装できる。

## 次に進む

### アダプタの三大要素を揃える

- [イベントコンバーター](converter.md) - プラットフォームイベント → OneBot12 の実装詳細とよくある落とし穴
- [SendDSL 詳解](send-dsl.md) - メッセージ送信チェーン、修飾メソッドと送信ルール
- [アダプタのコアコンセプト](core-concepts.md) - BaseAdapter / ライフサイクル / マルチアカウントのメカニズム説明

### 骨格が完成した後

- [アダプタのベストプラクティス](best-practices.md) - 接続リトライ、ハートビート、エラー処理のエンジニアリング的な仕上げ
- [公開とモジュールストアガイド](../publishing.md) - PyPI とモジュールストアへの公開



### 适配器核心概念

# アダプターの基本概念

> [!TIP]
> **この記事を読むべきタイミング**：アダプター開発経路内では必読（BaseAdapter / SendDSL / ライフサイクルなどの全メカニズムの説明）。初心者向けは先に [アダプター開発入門](getting-started.md) を読んで、"なぜこう書くのか"という疑問が生じたときに本記事に戻って確認。

この記事は、アダプターの実行メカニズムについて説明します：AdapterManager がどのようにアダプターを登録・イベントを配信するか、`BaseAdapter` が初期化時に何をするか、設定と複数アカウントの宣言方法は？アダプターを開発する際に「なぜこう書くのか」の疑問が生じたときは、ここを参照してください。

## アダプターのアーキテクチャ

### コンポーネントの関係

```
正方向転換（受信方向）                           反方向転換（送信方向）
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ プラットフォームの原生イベント     │                        │ モジュールが構築するメッセージ     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │  アダプター (MyAdapter) │   │ Send.Raw_ob12()  │
│  Converter       │   │ ┌──────────────┐ │   │ (反方向転換のエントリポイント)   │
│  (イベント変換器)    │──→│ │              │ │   │                  │
│                  │   │ │              │ │   │                  │
└──────────────────┘   │ └──────────────┘ │   └────────┬─────────┘
                       └──────────────────┘            │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ プラットフォーム API 呼び出し    │
                       │ OneBot12 標準イベント │    └────────┬─────────┘
                       └────────┬─────────┘             │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ 標準レスポンス形式     │
                       │ イベントシステム         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │ モジュール (イベント処理)  │
                       └──────────────────┘
```

**コアの対称性**：
- **正方向転換**（Converter）：プラットフォームの原生イベント → OneBot12 標準イベント、元データは `{platform}_raw` に保持
- **反方向転換**（Raw_ob12）：OneBot12 メッセージセグメント → プラットフォーム API 呼び出し、返却は標準レスポンス形式

## AdapterManager アダプター管理器

`AdapterManager` は ErisPulse アダプター システムのコアコンポーネントで、すべてのプラットフォームアダプターの登録、起動、停止、イベント配信を管理します。

### コア機能

- **アダプターの登録**：複数のプラットフォームアダプターを登録・管理
- **ライフサイクル管理**：アダプターの起動と停止を制御
- **イベント配信**：OneBot12 標準イベントとプラットフォーム原生イベントを配信
- **設定管理**：アダプターの有効/無効状態を管理
- **ミドルウェアサポート**：OneBot12 イベントミドルウェアをサポート

### 基本的な使用法

```python
from ErisPulse import sdk

# アダプターの登録（通常は Loader が自動的に行います）
sdk.adapter.register("myplatform", MyPlatformAdapter)

# すべてのアダプターの起動
await sdk.adapter.startup()

# 指定されたアダプターの起動
await sdk.adapter.startup(["myplatform"])
# すべてのアダプターの起動
await sdk.adapter.startup()

# アダプターのインスタンスを取得
my_adapter = sdk.adapter.get("myplatform")
# または属性アクセス
my_adapter = sdk.adapter.myplatform

# すべてのアダプターの停止
await sdk.adapter.shutdown()
```

### 起動と停止

#### アダプターの起動

```python
# すべての登録済みアダプターを起動
await sdk.adapter.startup()

# 指定されたプラットフォームを起動
await sdk.adapter.startup(["platform1", "platform2"])
```

**起動の流れ**：

1. `adapter.start` ライフサイクルイベントを送信
2. `adapter.status.change` イベントを送信（starting）
3. 各アダプターを並行して起動
4. 起動に失敗した場合は自動的に再試行（指数バックオフ戦略）
5. 起動に成功したら `adapter.status.change` イベントを送信（started）

**再試行メカニズム**：

- 最初の4回の再試行：60秒、10分、30分、60分
- 5回目以降：3時間固定間隔

#### アダプターの停止

```python
# すべてのアダプターを停止
await sdk.adapter.shutdown()
```

**停止の流れ**：

1. `adapter.stop` ライフサイクルイベントを送信
2. すべてのアダプターの `shutdown()` メソッドを呼び出す
3. ルーティングサーバーを停止
4. イベントハンドラをクリア
5. `adapter.stopped` ライフサイクルイベントを送信

### 設定管理

#### プラットフォームの状態を確認

```python
# プラットフォームが登録されているか確認
exists = sdk.adapter.exists("myplatform")

# プラットフォームが有効かどうか確認
enabled = sdk.adapter.is_enabled("myplatform")

# in 操作子を使用
if "myplatform" in sdk.adapter:
    print("プラットフォームは存在し、有効です")
```

#### プラットフォームのリスト

```python
# すべての登録済みプラットフォームをリスト
platforms = sdk.adapter.list_registered()

# すべてのプラットフォームとその状態をリスト
status_dict = sdk.adapter.list_items()
# 戻り値: {"platform1": true, "platform2": false, ...}

# 有効なプラットフォームのリストを取得
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### イベントのリッスナー

#### OneBot12 標準イベント

```python
from ErisPulse import sdk

# すべてのプラットフォームの標準メッセージイベントをリッスン
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"OneBot12 メッセージを受け取りました: {data}")

# 特定のプラットフォームの標準メッセージイベントをリッスン
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"myplatform メッセージを受け取りました: {data}")

# すべてのイベントをリッスン
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"イベントを受け取りました: {data.get('type')}")
```

#### プラットフォームの原生イベント

```python
# 特定のプラットフォームの原生イベントをリッスン
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"原生イベントを受け取りました: {data}")

# すべてのプラットフォームの原生イベントをリッスン（ワイルドカード）
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"原生イベントを受け取りました: {data}")
```

#### イベント配信メカニズム

`adapter.emit(event_data)` を呼び出すと：

1. **ミドルウェア処理**：まずすべての OneBot12 ミドルウェアを実行
2. **標準イベント配信**：マッチする OneBot12 イベントハンドラに配信
3. **原生イベント配信**：元データがあれば、原生イベントハンドラに配信

**マッチルール**：

- 精密マッチ：`@sdk.adapter.on("message")` は `message` イベントのみマッチ
- ワイルドカード：`@sdk.adapter.on("*")` はすべてのイベントにマッチ
- プラットフォームフィルタ：`platform="myplatform"` は指定されたプラットフォームのイベントのみ配信

### ミドルウェア

#### ミドルウェアの追加

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """ログ記録ミドルウェア"""
    print(f"イベントを処理します: {data.get('type')}")
    return data  # 必ずデータを返す

@sdk.adapter.middleware
async def filter_middleware(data):
    """イベントフィルタミドルウェア"""
    # 不要なイベントをフィルタ
    if data.get("type") == "notice":
        return None  # None を返すとミドルウェアチェーンはその値を無視し、元のデータをそのまま伝播
    return data  # 必ずデータを返すことで伝播を続ける
```

#### ミドルウェアの返却契約

| 返却値 | 機能 |
|--------|------|
| `dict` | イベントペイロードを上書き（後続のハンドラは変更後のイベントを受け取る） |
| `None` | 通す、ペイロードは変更なし（WARNING ログが出力されるが、明示的に `return data` を推奨） |
| `False` | **拒否**：イベントは破棄され、ハンドラには一切の副作用が発生しない |

拒否はファイアウォール、リクエスト制限、ブラックリストなど「イベントレベルで直接破棄」する場面に適しています（以前は高優先度のイベントハンドラで回避するしかありませんでした）。拒否した場合、フレームワークは TRACE ログを出力し、`adapter.event.blocked` ライフサイクルフックをトリガー（`middleware` ミドルウェア名、完全な `event`、`platform` / `event_type` / `detail_type` を含む）し、イベントがなぜレスポンスされなかったかを調査しやすくなります：

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """リクエスト制限ミドルウェア"""
    if _is_rate_limited(data):
        return False  # 拒否：イベントは破棄
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"イベントは {data['middleware']} によって拒否されました: {data['event_type']}")
```

#### ミドルウェアの実行順序

ミドルウェアは登録順に実行され、後から登録されたミドルウェアが先に実行されます。

> **注意**：ミドルウェアが `None` を返した場合（たとえば `return data` を忘れている場合）、フレームワークはその返り値を無視して元のデータをそのまま伝播し、WARNING レベルのログを出力します。これにより、個々のミドルウェアのミスがイベントチェーン全体の中断を引き起こすことはありません。

```python
# 登録順
sdk.adapter.middleware(middleware1)  # 最後に実行
sdk.adapter.middleware(middleware2)  # 中間に実行
sdk.adapter.middleware(middleware3)  # 最初に実行

# 実行順序：middleware3 -> middleware2 -> middleware1
```

### アダプターインスタンスの取得

#### get() メソッド

```python
adapter = sdk.adapter.get("myplatform")
if adapter:
    await adapter.Send.To("user", "123").Text("Hello")
```

#### 属性アクセス

```python
# 属性名でアクセス（大文字小文字を区別しない）
adapter = sdk.adapter.myplatform
await adapter.Send.To("user", "123").Text("Hello")
```

## BaseAdapter 基底クラス

### 基本構造

```python
from dataclasses import dataclass, field
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BotAccountConfig

@dataclass
class MyConfig(BaseConfig):
    """アダプターの設定（宣言後、フレームワークが自動的に管理）"""
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig  # 設定クラスを宣言
    
    # __init__ をオーバーライドする必要はありません。フレームワークが自動的に処理します：
    # - self.sdk, self.logger
    # - self.cfg（型安全な設定インスタンス、リアルタイムで読み取り）
    # - self.Send, self.Request
    
    async def start(self):
        """アダプターを起動する（必須実装）"""
        cfg = self.cfg  # 自動的にロードされる型安全な設定
        pass
    
    async def shutdown(self):
        """アダプターを停止する（必須実装）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """プラットフォームの API を呼び出す（必須実装）"""
        pass
```

### 設定管理

フレームワークは宣言的な設定管理を提供し、dataclass を使って設定構造を定義し、フレームワークが自動的にロード、検証、テンプレート生成を処理します。

#### 単一アカウントの設定

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class TelegramConfig(BaseConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "telegram.token", "default": "Bot Token"},
        "required": True,
        "secret": True,
        "ui": {"widget": "password", "group": "basic", "order": 1},
    })
    proxy: str = field(default="", metadata={
        "description": {"i18n": "telegram.proxy", "default": "プロキシアドレス"},
        "ui": {"widget": "text", "group": "advanced", "order": 10},
    })

class TelegramAdapter(BaseAdapter):
    ConfigClass = TelegramConfig
    
    async def start(self):
        cfg = self.cfg  # 型安全、リアルタイムで読み取り
        if not cfg.token:
            raise ValueError("Token が設定されていません")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### 複数アカウントの設定

`BotAccountConfig` 基底クラスは `enabled` と `name` フィールドを提供します。ほとんどのアダプターはプラットフォームプロトコルやログイン応答から `bot_id` を自動的に取得できます。イベント変換時にアカウント設定に注入されます。

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# 多くのアダプターでは、bot_id は実行時に自動的に取得され、設定に必要ありません
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# ログイン時に bot_id を取得できない場合、ユーザーに設定を入力させることができます
@dataclass
class YunhuBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={
        "description": {"i18n": "yunhu.bot_id", "default": "ロボットID"},
        "required": True,
    })
    token: str = field(default="", metadata={
        "description": {"i18n": "yunhu.token", "default": "Token"},
        "required": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            user_id = await self._login(name, account)
            await self.emit_meta("connect", user_id)
```

#### metadata 約定

フィールドの metadata は TOML 注釈の生成と WebUI フォームのレンダリングに役立ちます：

```python
metadata = {
    "description": str | dict,  # フィールドの説明（i18n をサポート）
    "required": bool,         # 必須フィールド（検証 + WebUI 必須マーク）
    "secret": bool,           # 机密情報かどうか（WebUI では *** に表示、ログでは脱敏）
    "example": bool,          # ファイルに書き込まないフラグ：config.toml には含まれず、config.full.example にのみ含まれる；
                              # schema に "example": true が付くと、CLI 設定ウィザードはデフォルトでスキップされる；
                              # ユーザーが手動で設定した場合は通常永続化される
    "min": number, "max": number,  # 数値の範囲検証
    "ui": {                   # WebUI コントロール設定（旧名 "webui" も互換）
        "widget": str,        # コントロールタイプ: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # グループ: "basic" | "advanced" | "connection" 等
        "order": int,         # ソートの重み（小さいほど先に表示）
        "options": list,      # select コントロールの選択肢 [{label, value}]、label は i18n をサポート
        "placeholder": str | dict,  # 入力欄のプレースホルダー（i18n をサポート）
    },
    "extra": dict,            # 余分な拡張フィールド（schema に透かし）
}
```

すべてのユーザーが見られるテキストフィールドは i18n をサポートし、`{"i18n": "key", "default": "テキスト"}` の形式で統一されます。
純粋な文字列はそのまま透かし（後方互換）。サポートされる i18n フィールド：

| フィールド | 位置 | 説明 |
|------|------|------|
| `description` | field metadata | フィールドの説明 |
| `options[].label` | `ui.options` | select コントロールの選択肢のラベル |
| `placeholder` | `ui.placeholder` | 入力欄のプレースホルダー |
| `group_labels` | `_schema_meta` | グループの表示名（ダッシュボードのセクションタイトル） |

i18n を使用する場合、翻訳キーを i18n システムに事前に登録する必要があります（[i18n ドキュメント](../../advanced/i18n.md#設定フィールド多言語)を参照）。

**description / placeholder / options label** の例：

```python
token: str = field(
    default="",
    metadata={
        "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
        "ui": {
            "widget": "text",
            "placeholder": {"i18n": "my_adapter.token.ph", "default": "Token を入力してください"},
        },
    },
)
mode: str = field(
    default="a",
    metadata={
        "description": {"i18n": "my_adapter.mode", "default": "モード"},
        "ui": {
            "widget": "select",
            "options": [
                {"label": {"i18n": "my_adapter.mode.a", "default": "オプションA"}, "value": "a"},
                {"label": "純粋な文字列のラベル", "value": "b"},  # 純粋な文字列はそのまま透かし
            ],
        },
    },
)
```

**group_labels** の例（設定クラスの定義後に宣言）：

```python
MyConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "my_adapter.group.basic", "default": "基本設定"},
        "advanced": {"i18n": "my_adapter.group.advanced", "default": "高度設定"},
    }
}
```

フレームワークの `resolve_config_schema()` は現在の言語に応じて上記のすべてのフィールドの i18n キーを自動的に解決します；
`get_config_schema()` は i18n ディクショナリをそのまま透かし、フロントエンドが独自に解決します。

#### docstring から自動生成されるフィールド説明（v2.8.0+）

metadata に `description` を宣言していないフィールドは、フレームワークが設定クラスの docstring からフィールド説明を自動的に抽出してバックアップとして使用し、2 つの一般的なスタイル（混在可）をサポートします：

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter 配置

    :ivar endpoint: プラットフォーム API アドレス        # reST スタイル
    :ivar timeout: リクエストのタイムアウト秒数
    """

    endpoint: str = "https://api.example.com"   # metadata description がない → 注釈/説明は docstring から取得
    timeout: int = 30

    # Google スタイルもサポート（Attributes: 段）：
    # Attributes:
    #     endpoint: プラットフォーム API アドレス
```

優先度は：**metadata description > docstring フィールド説明 > 空**。
i18n ディクショナリ形式の description は影響を受けません（常に優先）。

#### 嵌套設定（v2.8.0+）

フィールドの型がネストされた dataclass の場合、フレームワークは再帰的に処理します：schema は `"type": "table"` + `"fields"` サブツリーで保持（WebUI は折りたたみ可能なネストされたグループとしてレンダリング）、TOML テンプレートは `[サブテーブル]` セクションとしてレンダリングされ、デフォルト値/埋め込み/検証/i18n 解析は再帰的に有効になります。

```python
@dataclass
class RetryConfig(BaseConfig):
    """リトライ戦略

    :ivar max_retries: 最大リトライ回数
    """
    max_retries: int = 3
    backoff: float = 0.5

@dataclass
class MyConfig(BaseConfig):
    """MyAdapter 配置"""
    endpoint: str = "https://api.example.com"
    retry: RetryConfig = field(default_factory=RetryConfig)   # 嵌套設定セグメント
```

生成される TOML テンプレート：

```toml
endpoint = "https://api.example.com"

[retry]
# 最大リトライ回数
max_retries = 3
backoff = 0.5
```

> 嵌套型は直接型注釈を使用することを推奨します；文字列注釈（遅延評価の場面）は、型が配置クラスのモジュール全体、`__qualname__` 外側のクラス名前空間、またはクラス属性から名前で解決できることを保証する必要があります。

#### ファイルに書き込まれない example フィールド（v2.8.0+）

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

`example: True` を持つフィールド：

- `config.toml` に書き込まれない（アダプター/モジュールの設定テンプレートとデフォルト値は除外され、実行時はコードのデフォルト値を使用）
- `config.full.example` にのみレンダリングされる（ユーザーが手動で `config.toml` にコピーするため）
- schema には `"example": true` が付く（パネルは表示戦略を独自に決定）、CLI 設定ウィザードはデフォルトでスキップ
- ユーザーがこのキーを手動で設定した後は、通常永続化され、通常のホットアップデート（ユーザーの明示的な意図が優先）

`_schema_meta` はクラスレベルのメタデータ（フィールドではない）です。dataclass のクラス本体内で宣言する場合は、`ClassVar` 注釈を付ける必要があります（`_schema_meta: ClassVar[dict] = {...}`）、そうでなければ dataclass は普通のフィールドとして扱われます。フレームワークはアンダースコアで始まるフィールドをすべて防御的に除外しています（すべての schema / テンプレート / デフォルト値 / 検証出力に含まれません）、それでも明示的に宣言することを推奨します。

### 宣言的な翻訳キー（v2.7.0+）

アダプターは `ConfigClass` を宣言するように、`I18nClass` というネストされたクラスを使って翻訳キーを一括宣言することもできます。フレームワークは `__init__` 階段（設定テンプレート生成の前）にすべての宣言された翻訳キーを自動的に登録し、設定説明で参照される i18n キーがテンプレート生成時に利用可能になることを保証します。

```python
from ErisPulse.Core.Bases import BaseAdapter, BaseI18n, I18nKey

class MyAdapter(BaseAdapter):
    class I18nClass(BaseI18n):
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API アドレス",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="プラットフォーム Token",
            zh_TW="平台權杖",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
        )
```

> ``I18nKey.default`` は**言語に依存しないバックアップのテキスト**で、どの言語にも登録されません。翻訳を有効にするには、少なくとも1つの言語パラメータを明示的に渡す必要があります。

詳細な使い方（キーのパスルール、明示的な key パラメータなど）は [i18n ドキュメント](../../advanced/i18n.md#推奨書き方-through-i18nclass-宣言翻訳キー-v270) を参照してください。

### 宣言的なイベント拡張メソッド（v2.7.0+）

アダプターは `EventMixin` を使ってプラットフォーム固有のイベント拡張メソッドを一括宣言し、フレームワークが自動的に現在のプラットフォームに登録します。

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """チャット名を取得"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """公式メッセージかどうか判定"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

登録後、イベントオブジェクトはこれらのメソッドを直接呼び出すことができます：

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] 公式メッセージを受け取りました")
```

> アダプターのイベント拡張メソッドは自身のプラットフォーム（``self._platform``）に登録されます。
> モジュールがプラットフォーム間のイベント拡張を使用する場合は、既存の ``register_event_mixin()`` API を使用してください。

#### アカウントの解決

アダプターが `call_api` を実装する際、アカウント識別子を具体的なアカウント設定に解決する必要があります。フレームワークはアカウントのバインディング（`Using()` またはイベントチェーンの自動バインディングの結果）を `account_id` として `call_api` に標準フィールドとして渡し、アダプターの実際の消費方法に応じて自動的に適応します——3つの消費形態からいずれかを選択できます。フレームワークはサインチャネル名と関数本体の定数を検出することで、パラメータの位置に依存せず、サインチャネル名と関数本体の定数を検出します。

```python
# 形態一（推奨）：サインチャネル名を宣言
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: アカウント名, account: 設定インスタンス

# 形態二（存量互換）：旧名 _account_id、フレームワークが account_id を旧名に書き換えて渡す
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# 形態三：関数本体内から params から取得（定数検出で識別される）
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> アダプターがアカウントフィールドを消費しない場合、フレームワークはそのフィールドを削除し（プラットフォームパラメータに漏れることを防ぐ）一次 WARNING を出力します。単一アカウントのアダプターは消費しなくてもよい（解析は最初の有効なアカウントに回帰）。

解析戦略：アカウント名マッチ → `bot_id` フィールドマッチ → 他の str フィールドマッチ → 最初の有効なアカウント。

**実行時識別と永続化**（2.12+）：アダプターは接続確立時 / イベント到着時に `self.update_bot_id(account_name, bot_id)` を呼び出すことで、フレームワークは bot_id → アカウント登録表を維持し（解析チェーンの第一優先順位）、値が変化したときに `accounts.<アカウント名>.bot_id` を設定ストアに書き込む：再起動後にアカウントインスタンスが再構築され、bot_id が付与され、第二アカウントなどの解析はイベントのアクティブな回帰に依存しなくなる（再起動時のウィンドウを排除）。

#### 設定のホットアップデート

サブクラスは `on_config_update()` をオーバーライドして設定の変更に反応できます：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token が更新されました、再接続します")
```

### 初期化プロセス

フレームワークは `BaseAdapter.__init__(self, sdk=None)` で自動的に以下の作業を完了します：

1. **SDK リファレンス**：`self.sdk`、`self.logger` を設定
2. **Send/Request ファクトリ**：`self.Send` と `self.Request` を作成
3. **設定テンプレート**：`ConfigClass` を宣言した場合、自動的にデフォルト設定テンプレートを生成（初回）
4. **アカウントテンプレート**：`AccountConfigClass` を宣言した場合、自動的にデフォルトアカウントテンプレートを生成（初回）
5. **EventMixin 登録**：`EventMixin` を宣言した場合、`AdapterManager` がプラットフォーム名を注入した後に自動的に登録

設定は `self.cfg` / `self.accounts` でリアルタイムに読み取る（毎回アクセスするたびに設定ストアから最新値を読み取る）。`self.config` は `self.cfg` の互換エイリアスとして引き続き使用できます。

ほとんどのアダプターは `__init__` をオーバーライドする必要はありません。独自の初期化が必要な場合：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # sdk を渡す
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

## Send メッセージ送信 DSL

### 継承関係

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        """Send 嵌套クラス、BaseAdapter.Send から継承"""
        pass
```

### 利用可能な属性

`Send` クラスは呼び出し時に自動的に以下の属性を設定します：

| 属性 | 説明 | 設定方法 |
|-----|------|---------|
| `_target_id` | 目標ID | `To(id)` または `To(type, id)` |
| `_target_type` | 目標タイプ | `To(type, id)` |
| `_target_to` | 簡略化された目標ID | `To(id)` |
| `_account_id` | 送信アカウントID | `Using(account_id)` |
| `_adapter` | アダプターインスタンス | 自動設定 |
| `_at_user_ids` | @ユーザーIDリスト | `At(user_id)` |
| `_reply_message_id` | 返信メッセージID | `Reply(message_id)` |
| `_at_all` | @全員かどうか | `AtAll()` |

> **推奨**：`self.send_context` 属性を使って `target_type`、`target_id`、`account_id` を一括して取得する方が明確です。

### フレームワーク補助メソッド

| メソッド/属性 | 説明 |
|-----------|------|
| `self._apply_modifiers(message)` | At/AtAll/Reply 修飾子の状態をメッセージセグメントリストにマージ |
| `self.send_context` | `{target_type, target_id, account_id}` の辞書を返す；`account_id` が明示的に指定されていない場合、イベント配信チェーンのトリガーアカウントをデフォルトとして返す |

### 基本メソッド

アダプターは `Raw_ob12` を実装するだけで、標準メソッド（Text/Image/Voice/Video/File）は `SendDSL` 基底クラスから継承され、デフォルトで `Raw_ob12` に委譲されます：

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """必須実装：OneBot12 メッセージセグメント → プラットフォーム API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File は基底クラスから継承され、Raw_ob12 に自動的に委譲されるため、
    # 重複実装する必要はない。プラットフォーム固有のロジックが必要な場合は、個別メソッドをオーバーライドする：
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### チェーン式修飾メソッド

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self
```

## イベント変換器

### 変換フロー

```
プラットフォームの原生イベント
    ↓
Converter.convert()
    ↓
OneBot12 標準イベント
```

### 必須フィールド

変換後のイベントは以下のフィールドを含む必要があります：

```python
{
    "id": "イベントの唯一識別子",          # 同一アカウントで再送信する同一イベントは同じ id でなければなりません（フレームワークが重複を防ぐため）
    "time": 1234567890,           # 10桁の Unix タイムスタンプ
    "type": "message/notice/request/meta",
    "detail_type": "イベントの詳細タイプ",
    "platform": "プラットフォーム名",
    "message_id": "メッセージID",        # メッセージ系イベントは必須
    "self": {
        "platform": "プラットフォーム名",
        "user_id": "ロボットID"     # bot_id と一致する必要があります
    },
    "{platform}_raw": {...},       # 原始データ（必須）
    "{platform}_raw_type": "..."    # 原始型（必須）
}
```

> イベント `id` はアカウント次元で保持する必要があります：同一アカウントで再送信する同一イベントは同じ `id` を保持し、異なるアカウントが同じグループ/会話で同じメッセージを受け取る場合、`id` は異なっていなければなりません（たとえば `f"{self.user_id}:{post_type}:{message_id}"` のように）。

### 複数アカウントの重複受信（フレームワークが注入するフィールド）

複数アカウントのアダプターが複数のアカウントで同じグループ/会話に存在する場合、同一物理メッセージは各アカウントを通って順次到着します。フレームワークは `ErisPulse.framework.cross_account_policy != "off"` の場合、自動的に内容ベースの関連付け（同プラットフォーム + 同会話 + 同送信者 + 同 `alt_message` が短い時間内に一致する）を行い、アダプターは関与する必要はありません：

- `mark`：後続のコピーは `multi_receipt` フィールドを `{"event_id": 初回受理イベントid, "self_id": 初回受理アカウント}` として注入し、そのまま配信され、モジュールはこのフィールドを読み取って裁決します
- `drop`：後続のコピーは配信の入口で直接破棄されます
- **@メンション優遇**：`message` セグメントのメンションターゲットが受信アカウント自身のアイデンティティ（`self.user_id` / `self.account_id`）に一致するコピーは、`mark` / `drop` から除外されます——メンションされたアカウントは必ず自分のイベントを受け取り、`drop` は誤って @ 駆動のマルチアカウントモジュールを破棄しません；@ メッセージは複数アカウントでそれぞれ1回配信される可能性があり、@ 駆動のモジュールは `on_at_message` 条件で1回だけ応答します

#### 会話アカウントのバインディング（正確な所有権宣言）

内容ベースの関連付けはヒューリスティックな判定（先着順）に頼っています。**正確な会話所有権を宣言する必要がある場合**、`ErisPulse.framework.session_accounts` 設定を使って会話を特定のアカウントにバインドします：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # 推奨のプレフィックスキー：会話タイプ:会話ID → 所属アカウント bot_id
"643319481" = "1325859446"         # ノーマルキーの互換書き方：この会話IDの全ての会話タイプにバインド

```

> プレフィックスキーは同数値の異種会話（グループ `group:123` とプライベート `user:123`）を互いに影響させません；ノーマルキーは互換書き方で、バインドされた会話IDのグループチャットとプライベートチャットを一括してバインドします。

- バインドは `cross_account_policy` とは別に有効になります（設定バインドは該当会話の重複排除を有効にします）：所属アカウントのイベントは通常通り配信され、他のアカウントのコピーは配信の入口で破棄されます
- **@メンション優遇**も同様に有効です：メンションされた非所属アカウントのコピーは配信されます
- バインドは設定をリアルタイムで読み込み、ホットアップデートで有効になります；バインドが設定されていない会話は影響を受けません
- 「1つの会話に複数のアカウントが1つのアカウントに反応させたい」ような展開に適しています：内容ベースの関連付けよりも正確で、3秒のウィンドウと内容比較のヒューリスティックな誤差がありません

`multi_receipt` はフレームワークが注入するオプションフィールドで、アダプターの Converter は生成せず消費しません；ポリシーが `off` の場合、イベント構造は既存の契約と完全に一致します。

#### 3段階の重複排除メカニズムの役割分担

| メカニズム | 設定 | 拒否するもの | 判定根拠 |
|------|------|----------|----------|
| イベントの冪等性重複排除 | `ErisPulse.framework.event_dedupe`（デフォルト有効） | 同一イベントの再接続、再送信（同じ接続） | イベント `id` |
| 自己発信フィルタ | `ErisPulse.event.message.ignore_self`（デフォルト有効） | 受信アカウント自身のメッセージ（送信者 == 受信アカウント） | `self.user_id` vs `user_id` |
| 跨アカウント重複受理 | `ErisPulse.framework.cross_account_policy`（デフォルト `off`、`drop` 有効） | **同一物理メッセージが他のアカウントのコピー**——複数アカウントが同じグループにいる場合、bot Aが発言し、bot Bも1つのコピーを受け取ります（@がアカウント自身に命中したコピーは除外） | 内容ベースの関連（同プラットフォーム + 同会話 + 同送信者 + 同内容、短い時間ウィンドウ）、キーには self_id が含まれません |

**典型的なシナリオ——複数アカウントが同じグループで繰り返し発言**：bot Aが発言し、同じグループにいる他のアカウント（bot B）も1つのコピーを受け取り、繰り返しモジュールは同じ内容が2回表示されます。`cross_account_policy = "drop"` を有効にすると、他のアカウントのコピーは配信の入口で破棄され、どのモジュールも1回しか見ません。**例外：@メンションメッセージ**——メンションされたアカウントのコピーは常に配信されます（@駆動モジュールが応答するのに必要）、他のアカウントのコピーは重複排除されます。

`ignore_self` との意味は直交し、両方を組み合わせて表示回数を決定します：

| 組み合わせ | 繰り返しモジュールが bot A のメッセージを見る |
|------|--------------------------|
| `drop` + `ignore_self = true`（デフォルト） | 0 または 1 回（先に到着したコピーが bot A 自身の接続から `ignore_self` でブロックされた場合）——**2 回は決してない** |
| `drop` + `ignore_self = false` | 恒定して 1 回 |

> `ignore_self` の意味を「自身のすべてのアカウントを除外する」に拡張しないでください：この判定は受信イベントの `self.user_id` に依存します（バインディングが確立されていないウィンドウ期には失敗する可能性があります、上記の「実行時の識別と永続化」を参照）、跨アカウントの関連は内容ベースの判定であり、`self` 情報に依存しません；また「アカウントごとに受信する」は既存の跨アカウントログや同期モジュールの依存関係であり、意味を狭めるのは暗黙の破壊です。跨アカウントの重複排除は `cross_account_policy` に任せてください。

### 変換器の例

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """プラットフォームの原生イベントを OneBot12 標準形式に変換"""
        if not isinstance(raw_event, dict):
            return None
        
        # イベントIDの生成
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # 時間スタンプの変換
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # イベントタイプの変換
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # 標準イベントの構築
        onebot_event = {
            "id": str(event_id),
            "time": timestamp,
            "type": event_type,
            "detail_type": detail_type,
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
```

## 接続管理

### start() の2つの正しい書き方

クライアントモードのアダプター（WebSocketクライアント、HTTPポーリングなど）は、`start()` で常駐接続ループを起動する必要があります。フレームワークは2つの書き方をサポートしていますが、**どちらか一方のみ選択してください**：

**書き方1：spawn-返却式（推奨）**——`spawn_client_loop()` を使ってループをプラットフォーム固有のバックグラウンドタスクとしてスケジュールし、`start()` は即座に返ります：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # ループタスクは self._platform に帰属するため、shutdown で自動的にキャンセルされる
        self.spawn_client_loop(self._connect_loop())
        # start はここで終了——"起動成功"とみなされ、接続失敗はループ内で再試行

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # 断線で例外が発生 → 下の退避
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # ループ内で再試行
```

**書き方2：常駐式**——`start()` でループを `await` し、返り値がなくなります：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # 常駐で返り値がない；ループが例外を投げると start 失敗
```

2つの書き方の違いと共通点：

| | spawn-返却式 | 常駐式 |
|---|---|---|
| `start()` の返り時刻 | ループを起動した後即座に返る | 接続ループが終了/失敗した時（フレームワークが退避戦略で再試行） |
| 接続失敗処理 | ループ内で例外を捕まえて退避 | 例外を上に投げ、フレームワークの再試行チェーンに任せる |
| 適用場面 | 複数接続、ルーティング登録後に他のタスクを起動する必要がある場合 | "接続即起動"の意味を持つシンプルな実装 |

`spawn_client_loop(coro, *, name="client_loop")` は書き方1のスケジューリングエントリポイントです：タスクは `self._platform` に帰属して登録され、アダプターの `shutdown()` 時にフレームワークが自動的にキャンセルするため、タスクハンドルを自分で管理する必要はありません；ループ内で例外を捕まえなかった場合は、自動的にログに残されます（意図した断線再接続はループ内で捕まえてください）。

> **唯一の誤った書き方は混在すること**：spawn した後に同じループを `await` することは、`start()` が即座に返る意味を失い、タスクのキャンセル経路が予測不能になります。

### 接続モードの半完成基底クラス

前節の2つの書き方の他に、最も一般的な3つの接続モードに対してフレームワークは「半完成」の基底クラス（`ErisPulse.Core.Bases.adapter_patterns`、ルートパッケージから直接インポート可能）を提供しています：`start` / `shutdown` のライフサイクルの編排はすべて基底クラスが完了し、サブクラスは業務フックを実装するだけです。

#### PollingAdapter（HTTPポーリング型）

「クライアントが定期的にイベントを取得する」プラットフォーム（Telegram getUpdates型）に適しています。基底クラスはspawn-返却式で常駐ポーリングループを起動し、失敗した場合自動的に退避（基数1秒、上限60秒、成功後はゼロに戻る；定数 `POLLING_ADAPTER_BACKOFF_BASE_SECS` / `POLLING_ADAPTER_BACKOFF_MAX_SECS` は `Core/constants.py` で調整可能）：

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # ポーリング間隔はデフォルト5秒；ConfigClass に poll_interval フィールドを宣言した場合、設定値で上書き（ホットアップデート有効）
    poll_interval = 5.0

    async def fetch_events(self):
        """1件のプラットフォーム原生イベントを取得（基底クラスが退避を統一管理、try/except は不要）"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """1件の原生イベントをOneBot12に変換；Noneを返すとスキップ"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプターと同じ
```

最小実装面：`fetch_events` / `convert_one` / `call_api`。`start()` はループを起動して即座に返る；`shutdown()` はサブクラスで処理不要（ポーリングループは `owner` 归属で自動的にキャンセル）。

#### WebhookAdapter（HTTPコールバック型）

「プラットフォームがコールバックをプッシュする」プラットフォームに適しています。基底クラスの `start()` はフレームワークの router に受信ルートを登録（最終的なパス `/{プラットフォーム名}/webhook`、POSTメソッド）、登録は `owner_scope` に含まれる——アダプターのアンロード時に `owner` で自動的にクリーンアップされ、手動でアン登録する必要はない：

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """オプションフック：コールバックの検証（デフォルトでは許可；Falseを返すと基底クラスが403で拒絶）"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """コールバックのペイロードをOneBot12に変換；Noneを返すとスキップ"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプターと同じ
```

最小実装面：`convert` / `call_api`（`verify_request` はオプション）。コールバックアドレスは `sdk.adapter.get_connection_info(platform)` で取得してプラットフォームのバックエンドに設定する；検証失敗のリクエストは403、ペイロード解析失敗は400、正常は `{"status": "ok"}` を返す。

#### AccountAdapter（アカウントごとに接続する型）

「各ロボットアカウントが個別に接続する」プラットフォーム（Telegram / Discord / Kook型、長接続でも長ポーリングでも）に適しています。有効なアカウントごとに1つの接続と1つの受信タスクがあります：

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """オプションフック：アカウントが起動条件を満たしているか；Falseを返すとログに残してスキップ"""
        return bool(account.config.token)

    async def open_account(self, account):
        """アカウントごとに接続を確立：ログイン、bot_idの取得、オンライン通知。接続失敗は例外を投げる"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """接続上でイベントを受信する；接続が切断されたら返すか例外を投げる（再試行は書かない）"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """オプションフック：アカウントの終了処理（アカウントレベルの接続を閉じる）"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプターと同じ；_account_id は送信側の DSL から渡される
```

最小実装面：`open_account` / `run_account` / `call_api`（`account_ready` / `close_account` はオプション）。`start()` / `shutdown()` はサブクラスで実装不要。

基底クラスが処理する部分：

- **再接続**：`run_account` が返却または例外を投げた後、指数バックオフで `open_account` と `run_account` を再実行（基数1秒、上限60秒；接続が30秒以上保持された後は切断と見なし、バックオフはゼロに戻る；定数 `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`）
- **オンライン/オフライン通知**：アカウントのタスクが終了した後、`disconnect` を通知；`open_account` が失敗した再試行では通知しない
- **イベントの所属アカウント**：`account.emit(event)` はイベントの `platform`（アダプターが登録したプラットフォーム名を上書き）、`self`（`self.user_id` は `account.set_bot_id()` で登録した bot_id、`self.account_id` はアカウント名；イベントに既に `self` が含まれている場合は保持）。変換器は `self` を記入する必要がない
- **アカウントの状態**：`adapter.account_states()` は `{アカウント名: 状態}` を返し、状態は `connecting` / `online` / `reconnecting` / `offline` / `failed`（根パッケージからインポートされた `ACCOUNT_CONNECTING` などの定数に対応）

プラットフォーム自身のイベント（ロボットが発信したメッセージを含む）は変換器が元のイベントをそのまま送信し、どのイベントが反応するかはフレームワークの入口で `ErisPulse.event.message.ignore_self` によって統一判定される。プラットフォームがロボット自身のメッセージを送信しない場合、モジュールはそのようなイベントを受け取らない——ロボット自身のメッセージを監視するモジュールは、使用するプラットフォームがサポートしているか確認する必要がある。

#### 4つのモードの使い分け

| プラットフォームプロトコル | 継承 | フットスクリプト |
|---|---|---|
| プラットフォームが接続してくる（WebSocket サーバー） | `BaseAdapter` | `epsdk create adapter`（デフォルト ws-server） |
| 私が引っ張る（HTTP ポーリング） | `PollingAdapter` | `epsdk create adapter --template polling` |
| プラットフォームが送ってくる（HTTP コールバック） | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| 各アカウントが個別に接続する（長接続 / 長ポーリング） | `AccountAdapter` | `epsdk create adapter --template account` |

完全な実行可能な例はリポジトリの `examples/example-adapter/`（ws-server）、`examples/example-adapter-polling/`、`examples/example-adapter-webhook/`、`examples/example-adapter-account/` を参照してください。

### WebSocket 接続

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """WebSocket ルートの登録"""
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler,
            auth_handler=self._auth_handler
        )
    
    async def _ws_handler(self, websocket):
        """WebSocket 接続ハンドラ"""
        self.connection = websocket
        
        try:
            while True:
                data = await websocket.receive_text()
                onebot_event = self.convert(data)
                if onebot_event:
                    await self.emit_event(onebot_event)
        except WebSocketDisconnect:
            self.logger.info("接続が切断されました")
        finally:
            self.connection = None
    
    async def _auth_handler(self, websocket) -> bool:
        """WebSocket 認証"""
        token = websocket.query_params.get("token")
        return token == "valid_token"
```

### WebHook 接続

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """WebHook ルートの登録"""
        router.register_http_route(
            module_name="myplatform",
            path="/webhook",
            handler=self._webhook_handler,
            methods=["POST"]
        )
    
    async def _webhook_handler(self, request):
        """WebHook リクエストハンドラ"""
        data = await request.json()
        onebot_event = self.convert(data)
        if onebot_event:
            await self.emit_event(onebot_event)
        return {"status": "ok"}
```

> 純粋にコールバック型のプラットフォームでは、上記の登録/認証/クリーンアップの編集を手動で書く必要はありません——代わりに [`WebhookAdapter` 半完成基底クラス](#连接模式半成品基类) を継承し、`convert`（`verify_request` をオーバーライドする場合も可）を実装するだけです。

> **ルート情報の照会**：アダプターが登録したルート（HTTP、WebSocket、SSE）は `sdk.adapter.get_connection_info(platform)` と `sdk.router.get_module_urls(module_name)` を使って完全な接続アドレス（`base_url` + パス）を照会できます。詳しくは [アダプター開発入門 - 接続情報とルート発見](getting-started.md#9-接続情報とルート発見) と [SSE サポート](getting-started.md#10-sse-server-sent-events-サポート) を参照してください。

## API 応答標準

フレームワークは `make_response()` と `make_error()` メソッドを使って標準化された応答を構築し、手動で応答辞書を構築する必要はありません。

### 成功応答

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        return self.make_response(
            data=raw_response.get("data"),
            message_id=raw_response.get("data", {}).get("message_id", ""),
            raw=raw_response,
        )
    except Exception as e:
        return self.make_error(message=str(e), raw=None)
```

### 手動で応答を構築（旧版方式は互換性あり）

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok",
        "retcode": 0,
        "data": {...},
        "message_id": "msg_id",
        "message": "",
        "myplatform_raw": raw_response
    }
```

## 多アカウントサポート

### 宣言的設定（推奨）

`AccountConfigClass` を宣言して設定クラスを定義した後、フレームワークが自動的に多アカウントのロード、検証、テンプレート生成を管理します：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={"description": "Bot ID", "required": True})
    token: str = field(default="", metadata={"description": "Token", "required": True, "secret": True})

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"アカウント {name}: {account.bot_id} を起動します")
            await self._connect(name, account)
    
    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        name, account = self._resolve_account(account_id)
        # account.token, account.bot_id などのフィールドを使用
```

### アカウント設定ファイル

```toml
[MyAdapter.accounts.account1]
bot_id = "bot_001"
token = "token1"
enabled = true

[MyAdapter.accounts.account2]
bot_id = "bot_002"
token = "token2"
enabled = true
```

### 指定アカウントで送信

```python
# Using メソッドでアカウントを指定
my_adapter = adapter.get("myplatform")

# event["self"]["user_id"] を使って（推奨、最も汎用的）
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# アカウント名を使って
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### イベントのアカウント識別子と Using の関係

フレームワークのイベント返信メカニズムは、イベントの `self` フィールドからアカウント識別子（`account_id` が優先、`user_id` がバックアップ）を抽出し、`Using` に注入します。アダプター開発者は、`Converter` が生成するアカウント識別子がアカウント設定と一致することを保証する必要があります（アカウント名や `bot_id` などのフィールド）。

**フレームワークの注入動作**：

```python
# フレームワークがアカウント識別子を抽出するロジック（account_id が優先、user_id がバックアップ）
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# 識別子が空でない場合に Using を注入
if account:
    send_chain = send_chain.Using(account)
```

> **重要な点**：アダプターが1つの Bot 設定を使用しても、`Converter` がアカウント識別子を正しく設定している限り、フレームワークは `Using` に注入します。アダプターは、この識別子が `AccountConfigClass` のアカウント名や `bot_id` などのフィールドと一致することを保証する必要があります。識別子が空の場合、フレームワークは `Using` を注入せず、この場合、未指定アカウントとして扱い、最初の有効なアカウントに回帰します。

明示的に指定された `account_id` が解析できない場合、フレームワークは WARNING を記録し、最初の有効なアカウントに回帰します。WARNING に含まれる `platform` / `account_id` / `account` は、アカウントに属さないイベントのソースを特定するのに役立ちます。

**イベント配信チェーン内の自動バインディング**：イベントの処理チェーン内で送信メソッドを呼び出す際は、**明示的に `Using()` を呼ぶ必要はありません**——フレームワークはイベント配信の入口でトリガーアカウントの識別子をコンテキストに注入し、`Send` / `Api` / `Request` チェーンが明示的にアカウントを指定していない場合、このデフォルトアカウントをバインドします（明示的に `Using()` を指定した場合は常に優先）。タイマー / スタートタスクなどのイベントコンテキストがない場面では、デフォルトアカウントの意味が維持されます。イベントチェーン内の自動バインディングは ErisPulse **2.12+** が必要です。

> 事件 `self.user_id` / `self.account_id` 代位の产出契約は[イベント変換標準](../../standards/event-conversion.md)を参照してください。このフィールドが恒常的に存在することがアカウント解析回帰意味の前提です—存在しない場合、回帰して最初の有効なアカウントになります、多アカウント下では「デフォルトアカウントから発信」になります。

## エラーハンドリング

### 接続再試行

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(f"接続失敗、{wait_time}秒後に再試行")
                    await asyncio.sleep(wait_time)
                else:
                    raise
```

### API エラー処理

```python
async def call_api(self, endpoint: str, **params):
    try:
        # 推奨は SDK 内部クライアントを使用
        from ErisPulse.Core import client
        from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self._standardize_response(response)
    except ClientTimeoutError:
        self.logger.error(f"リクエストタイムアウト: {endpoint}")
        return self._error_response("リクエストタイムアウト", 32000)
    except ClientError as e:
        self.logger.error(f"ネットワークエラー: {e}")
        return self._error_response("ネットワークリクエスト失敗", 33000)
    except Exception as e:
        self.logger.error(f"未知のエラー: {e}")
        return self._error_response(str(e), 34000)
```

> **互換性**：`aiohttp.ClientSession` を使用する旧アダプターのコードは影響を受けず、`aiohttp.ClientError` を捕まえることができます。2種類の方法は共存できます。新規コードは `sdk.client` + ErisPulse 異常体系を使用することを推奨します。

## Bot 状態管理

AdapterManager には Bot 状態の追跡システムが内蔵されており、すべての登録済み Bot のオンライン状態、アクティブ時間、メタ情報を自動的に維持します。

### 自動発見メカニズム

アダプターが `adapter.emit()` を使用してイベントを送信する際、フレームワークは `self` フィールドをチェックします：

- **meta イベント**：`detail_type` に応じて対応する操作を実行（connect で登録/オフラインをマーク/heartbeat でアクティブ時間を更新）
- **通常イベント**（message/notice/request）：Bot の自動発見とアクティブ時間の更新

```python
# self フィールドを含むすべてのイベントが自動発見をトリガ
await self.emit_event({
    "type": "message",
    "platform": "myplatform",
    "self": {"platform": "myplatform", "user_id": "bot123"},
    # ...
})
# Bot "bot123" が自動で登録（初めて出現した場合）され、アクティブ時間を更新
```

### Meta イベントタイプ

| `detail_type` | 説明 | フレームワークの動作 |
|---|---|---|
| `connect` | Bot が接続 | Bot を登録し、`adapter.bot.online` ライフサイクルイベントをトリガ |
| `disconnect` | Bot が切断 | Bot をオフラインにマークし、`adapter.bot.offline` ライフサイクルイベントをトリガ |
| `heartbeat` | Bot のハートビート | Bot のアクティブ時間とメタ情報を更新 |

### アダプターが Meta イベントを送信

送信方法（`emit_meta()` で1行送信、ハートビートイベントと手動構成の形式）は [アダプターのベストプラクティス - Bot 状態管理と Meta イベント](best-practices.md#bot-状態管理と-meta-イベント) を参照してください。

### `self` フィールドの拡張情報

`self` フィールドは必須の `platform` と `user_id` の他に、以下のオプションフィールドをサポートします：

| フィールド | 説明 |
|---|---|
| `user_name` | Bot のユーザー名 |
| `nickname` | Bot のニックネーム |
| `avatar` | Bot のアバター URL |
| `account_id` | 多アカウント識別子 |

### Bot 状態の照会

照会 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）は [アダプター システム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理) を参照してください。

### Bot ライフサイクルの監視

`adapter.bot.online` / `adapter.bot.offline` ライフサイクルイベント表と監視例は [アダプター システム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理) を参照してください。



### SendDSL 详解

# SendDSL 詳細解説

> [!TIP]
> **この記事を読むべきとき**：アダプター開発パスでは必読（送信 DSL）。不要な場合はスキップしても、他の機能の利用には影響しません。


SendDSL はメッセージ送信を一連のチェーンで完結させます：ターゲット指定、@ / 返信、リトライ / タイムアウト / 遅延、一括送信まで、1 行のチェーン呼び出しで実現できます。本記事では、送信メソッド、修飾メソッド、送信ルール、および送信パイプラインの内部メカニズムを解説します。

## 基本的な呼び出し方法

### 1. タイプと ID を指定

```python
await adapter.Send.To("group", "123").Text("Hello")
```

### 2. ID のみ指定

```python
await adapter.Send.To("123").Text("Hello")
```

### 3. 送信アカウントを指定

```python
await adapter.Send.Using("bot1").Text("Hello")
```

### 4. 組み合わせて使用

```python
await adapter.Send.Using("bot1").To("group", "123").Text("Hello")
```

## メソッドチェーン

```mermaid
flowchart LR
    A["Using / Account<br/>（送信アカウントを選択、任意）"] --> B["To<br/>（ターゲットのタイプと ID を選択）"]
    B --> C["修飾メソッド<br/>At / Reply / Expire / ForMember など"]
    C --> D["送信メソッド<br/>Text / Image / Voice / Video / File / Location / Raw_ob12"]
    D --> E["asyncio.Task を返す"]
```

## 送信メソッド

すべての送信メソッドは `asyncio.Task` オブジェクトを返します。

### 基本メソッド（基底クラスに内蔵）

以下に示す標準メソッドは `SendDSL` 基底クラスによって既に実装済みであり、アダプタのサブクラスでは再実装する必要がなく、直接利用可能で、IDE による補完も可能です。テキストおよび位置情報は `Raw_ob12` に直接委譲されます。メディア関連の4つのメソッドは、メディア中間層（後述）を経由します。

| メソッド名 | 説明 | 戻り値 |
|--------|------|---------|
| `Text(text: str)` | テキストメッセージを送信 | `asyncio.Task` |
| `Image(file: bytes \| str)` | 画像を送信 | `asyncio.Task` |
| `Voice(file: bytes \| str)` | 语音（OneBot12 `audio` 段）を送信 | `asyncio.Task` |
| `Video(file: bytes \| str)` | ビデオを送信 | `asyncio.Task` |
| `File(file: bytes \| str, filename: str = None)` | ファイルを送信 | `asyncio.Task` |
| `Location(latitude: float, longitude: float, title: str = "", content: str = "")` | 位置情報を送信（OneBot12 `location` 段） | `asyncio.Task` |

### メディアソースとファイルマッピングの境界

`Image` / `Voice` / `Video` / `File` の `file` は、URL、ローカルパス、バイナリ、`ep:` フレームワーク file_id（`sdk.file` または `upload_file` がデフォルトで発行）の4種類のソースを受け付けます。

ファイルサブシステムは **id から具体的なリソースへのマッピング**（store / resolve）のみを保持し、送信の編成には関与しません：

1. 基底クラスでは、デフォルトで `data.file` を直接拡張セグメントに送信します。`ep:` ソースは `sdk.file.resolve` を経由してローカルリソースに正規化された後、セグメントに投入されます。
2. `ep:` の解析に失敗した場合は、`10001` の失敗レスポンスを返し、送信は開始されません。URL / パス / バイナリはそのまま透過されます。
3. アップロードとプラットフォームのメディアの意味はアダプタに委ねられます：OneBot12 基準の `file_id` リソースセグメントを送信するアダプタは、`upload_file` と変換器の実装を自前で行うか、標準送信メソッドをオーバーライドする必要があります。

業務コードはプラットフォームの file_id に接触してはいけません。プラットフォームの id は id を発行したアダプタの領域内でのみ有効であり、`ep:` id はフレームワークの領域内でのみ有効です。

アダプタは個々の標準メソッドをオーバーライドして、プラットフォーム固有のロジックを提供できます：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs):
        # 必須実装
        ...

    # オプション：Text をオーバーライドしてプラットフォーム固有のロジックを提供
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### プロトコルメソッド

| メソッド名 | 説明 | 戻り値 | 必須か |
|--------|------|---------|---------|
| `Raw_ob12(message)` | OneBot12 形式のメッセージを送信 | `asyncio.Task` | **必須実装** |

> **重要**：`Raw_ob12` はアダプタのコアメソッドであり、**必須実装**です。これは OneBot12 → プラットフォームへの逆変換の統一エントリポイントです。未実装の場合、基底クラスは error ログを記録し、標準のエラー応答（`status: "failed"`, `retcode: 10002`）を返します。標準メソッド（`Text`、`Image` など）はデフォルトで `Raw_ob12` に委譲されます。

### プラットフォーム固有のメソッド

アダプタは `Send` サブクラスにプラットフォーム固有の送信メソッドを追加できます（`event.supports()` / `event.available_methods()` で認識されます）：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # プラットフォーム固有のメソッド
    def Sticker(self, sticker_id: str):
        return self.Raw_ob12([{"type": "sticker", "data": {"id": sticker_id}}])
```

## 修飾メソッド

修飾メソッドはチェーン呼び出しをサポートするために `self` を返します。

### At メソッド

```python
# 単一ユーザーに @
await adapter.Send.To("group", "123").At("456").Text("こんにちは")

# 複数ユーザーに @
await adapter.Send.To("group", "123").At("456").At("789").Text("皆さんこんにちは")
```

### AtAll メソッド

```python
# 全メンバーに @
await adapter.Send.To("group", "123").AtAll().Text("皆さんこんにちは")
```

### Reply メソッド

```python
# メッセージに返信
await adapter.Send.To("group", "123").Reply("msg_id").Text("返信内容")
```

### 修飾の組み合わせ

```python
await adapter.Send.To("group", "123").At("456").Reply("msg_id").Text("@したメッセージへの返信")
```

### プラットフォーム専用修飾メソッド

組み込みの `At`/`AtAll`/`Reply` に加え、アダプターは**プラットフォーム専用の修飾メソッド**を定義できます。この種のメソッドは**`self` を返すだけ**で、デコレーターは一切不要です——フレームワークが自動的に識別します：

- `self`（SendDSL インスタンス）を返す → 修飾メソッド。送信ラップやライフサイクルイベントをトリガーせず、チェーンを継続
- `Task`/`Awaitable` を返す → 送信メソッド

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 修飾メソッド：self を返し、送信しない
    def Expire(self, seconds: int):
        self._expire = seconds
        return self

    def ForMember(self, user_id: str):
        self._member = user_id
        return self

    # 送信メソッド：Task を返す。修飾メソッドが設定した状態に依存
    def Board(self, content: str, **kwargs):
        return self.Raw_ob12([{"type": "board", "data": {"text": content}}])
```

使用例：

```python
# 修飾メソッドは連続してチェーンで積み重ね可能
await adapter.Send.To("group", "big").Expire(3600).ForMember("114").Board("ボードの内容")
```

## Event ラッパークラスでの修飾メソッドの使用

> [!NOTE]
> `reply(via=)` と `event.send_chain()` の本機能には ErisPulse **2.7.0+** が必要です。

`event.reply()` はデフォルトで `at_sender`/`at_users`/`at_all`/`quote` などの組み込み修飾パラメータのみを公開しています。プラットフォーム専用修飾メソッドを使用するには、2 つの方法があります：

### 方法 1：reply() の via パラメータ

少数の既知の修飾メソッドに適しています：

```python
await event.reply("ボードの内容", method="Board",
                  via=[("Expire", 3600), ("ForMember", "114514")])
```

`via` はリストであり、各要素は次の形式を取れます：

| 形式 | 等価なチェーン呼び出し |
|------|-------------|
| `"Name"` | `.Name()` |
| `("Name", arg1, arg2)` | `.Name(arg1, arg2)` |
| `("Name", (arg1,), {kw: val})` | `.Name(arg1, kw=val)` |

### 方法 2：event.send_chain()

**連続する複数の修飾メソッド**や**コンテンツ引数を持たないアクション型メソッド**（取り消し、削除など）に適しています。`send_chain()` は `To`/`Using` が設定済みの送信チェーンを返し、任意の修飾メソッドと送信メソッドを自由に追加できます：

```python
# プラットフォーム専用修飾メソッド + ボード送信
await event.send_chain().Expire(3600).Board("1時間後に失効")

# 連続する複数の修飾メソッド
await (event.send_chain()
       .Expire(3600)
       .ForMember("114514")
       .Board("ボードの内容", content_type="markdown"))

# 組み込み修飾メソッドも同様に使用可能
await event.send_chain().At("123").Reply("msg_id").Text("hi")

# コンテンツ引数を持たないアクション型メソッド
await event.send_chain().DismissBoard()
```

> `send_chain()` が返すのは完全な SendDSL インスタンスであるため、**すべてのチェーン機能が利用可能**です——修飾メソッドだけでなく、送信ルールや一括構築も含まれます：

```python
# 送信ルール：リトライ + タイムアウト + 成功コールバック
await (event.send_chain()
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("送信成功"))
       .Text("確実な送信"))

# 遅延送信 + プラットフォーム修飾 + ボード
await event.send_chain().Defer(5).Expire(3600).Board("遅延ボード")

# 一括構築モード
results = await (event.send_chain()
                 .Build()
                 .Text("1文目").Image("pic.jpg").Text("2文目")
                 .send_all())
```

## アカウント管理

### Using メソッド

`Using()` はメッセージ送信に使用するアカウントを指定するために使います。渡された識別子は、以下の優先順位で具体的なアカウントにマッチします（解決はフレームワークが自動的に行います）：

1. **アカウント名** — 設定のキー名（例：`"default"`、`"bot1"`）
2. **`bot_id` フィールド** — アカウント設定内の `bot_id` フィールド（実行時にアダプターが書き込むもので、通常はボットの `self.user_id`）
3. **任意の str フィールド** — 設定内のその他の文字列フィールド
4. **フォールバック** — 最初に有効になっているアカウント

```python
# アカウント名を使用
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# bot_id を使用（通常はイベント内の self.user_id）
await adapter.Send.Using("bot_123").To("user", "123").Text("Hello")
```

> イベント処理のチェーン内で明示的な `Using()` がない場合、フレームワークはイベントを発生させたアカウントを自動的にバインドします（[シームレスなシンタックスシュガー](#シームレスなシンタックスシュガー) を参照）。タイマー／起動タスクなどイベントコンテキストがないシナリオではデフォルトアカウントが使用されます。

### Account メソッド

`Account` メソッドは `Using` と同等です：

```python
await adapter.Send.Account("account1").To("user", "123").Text("Hello")
```

## 非同期処理

### 結果を待機しない

```python
# メッセージはバックグラウンドで送信される
task = adapter.Send.To("user", "123").Text("Hello")

# 他の操作を続けて実行
# ...
```

### 結果を待機する

```python
# await で直接結果を取得
result = await adapter.Send.To("user", "123").Text("Hello")
print(f"送信結果: {result}")

# 先に Task を保存し、後で待機
task = adapter.Send.To("user", "123").Text("Hello")
# ... 他の操作 ...
result = await task
```

## 送信ルールシステム

SendDSL には送信ルールデコレータのセットが組み込まれており、チェーンメソッドでルールを付加し、最終的な送信時に一括適用します。ルールは一般的な本番環境のシナリオをカバーします：タイムアウト制御、失敗時のリトライ、成功時のコールバック、遅延送信、優先度に基づく破棄、進捗監視。

ルールメソッドは **self を返します**（At/AtAll/Reply と同様）ので、送信メソッド（Text/Image など）より前に呼び出す必要があります。ルールは `To`/`Using`/`Account` で作成される新しいインスタンスに伝播します。

### ルールメソッド一覧

| メソッド | 説明 |
|--------|------|
| `.Hook(callback)` | 送信成功後に実行されるコールバック（複数回呼び出し可能、順番に実行） |
| `.Retry(times=1)` | 失敗時に自動で N 回リトライ（初回を含め合計 N+1 回） |
| `.Timeout(seconds)` | 単回送信のタイムアウト。タイムアウト時は現在の試行をキャンセル（Retry と併用可能） |
| `.Defer(seconds=1.0)` | 遅延送信（プロセス内タイマー、永続化なし） |
| `.Priority(level, drop_if_busy=False)` | 優先度を設定。滞留時は破棄可能 |
| `.OnProgress(callback)` | 各段階の進捗コールバック（`SendContext` を受け取る） |
| `.OnError(callback)` | 最終失敗時のエラーコールバック（1 回のみ発火） |

### 送信成功後に実行するロジック（Hook）

```python
# 同期コールバック
await (adapter.Send.To("user", "123")
       .Hook(lambda r: print(f"送信成功、メッセージID: {r['message_id']}"))
       .Text("こんにちは"))

# 非同期コールバック
async def deduct_points(result):
    await db.update(user_id="123", points=-1)

await adapter.Send.To("user", "123").Hook(deduct_points).Text("ポイント消費")
```

Hook は送信が最終的に成功した場合（リトライでの成功を含む）にのみ実行されます。失敗・タイムアウト・キャンセルでは発火しません。

### 失敗時の自動リトライ（Retry）

```python
# 初回失敗後に 2 回リトライ、合計 3 回試行
result = await adapter.Send.To("user", "123").Retry(2).Text("リトライ付き")
```

リトライのトリガー条件：送信時の例外発生、送信のタイムアウト、`status == "failed"` のレスポンスが返された場合。

### タイムアウト時の自動キャンセル（Timeout）

```python
# 単回送信が 10 秒を超えたらキャンセル
await adapter.Send.To("user", "123").Timeout(10).Text("タイムアウト付き")

# タイムアウト + リトライ：1 回の試行につき 10 秒、最大 3 回
await adapter.Send.To("user", "123").Timeout(10).Retry(2).Text("タイムアウトリトライ")
```

### 進捗監視（OnProgress / OnError）

```python
def on_progress(ctx):
    print(f"段階: {ctx.stage}, 試行: {ctx.attempt + 1}/{ctx.max_attempts}, 経過時間: {ctx.elapsed:.2f}s")
    if ctx.stage == "failed":
        print(f"  エラー: {ctx.error!r}")

async def on_error(ctx):
    await notify_admin(f"{ctx.target_id} への送信失敗: {ctx.error!r}")

await (adapter.Send.To("user", "123")
       .Retry(3).Timeout(10)
       .OnProgress(on_progress)
       .OnError(on_error)
       .Text("監視"))
```

`SendContext` に含まれるフィールド：`task_id`、`platform`、`method`、`target_type`、`target_id`、`bot_id`、`stage`、`attempt`、`max_attempts`、`started_at`、`finished_at`、`elapsed`、`error`、`result`、`extra`。

`stage` の取り得る値：`pending`、`sending`、`retrying`、`success`、`failed`、`timeout`、`cancelled`、`dropped`。

### 遅延送信（Defer）

```python
# 5 秒後に送信
await adapter.Send.To("user", "123").Defer(5).Text("遅延メッセージ")
```

> 注意：遅延はプロセス内のタイマーによるものであり、プロセスの再起動で失われます。永続化は提供されません。

### 優先度と滞留時の破棄（Priority）

```python
# 低優先度メッセージ。キューが滞留した場合は自動的に破棄
result = await (adapter.Send.To("user", "123")
               .Priority(-1, drop_if_busy=True)
               .Text("放棄可能な通知"))
# 破棄された場合、result["status"] == "failed"
```

`drop_if_busy` を有効にすると、送信中タスク数がしきい値（デフォルト 64）を超えた時点で今回の送信を即座に諦めます。グローバルなしきい値は `.PriorityThreshold(n)` で調整できます。

### ルールの組み合わせとバックグラウンド実行

```python
# メインフローをブロックせず、ルールはそのまま有効
task = (adapter.Send.To("user", "123")
        .Hook(lambda r: print("送信成功！"))
        .Retry(3)
        .Timeout(10)
        .OnProgress(on_progress)
        .Text("こんにちは"))

# 他の操作を続けて実行
await handle_next_action()
```

### ルールの伝播

ルールは `To`/`Using`/`Account` で作成される新しいインスタンスに伝播し、チェーン呼び出し中のルール消失を防ぎます：

```python
# ルールは To の前に設定しても、To が作成するインスタンスに伝播する
builder = adapter.Send.Retry(3).Timeout(10)
send = builder.To("user", "123")  # send は引き続き Retry(3) と Timeout(10) を保持
await send.Text("hi")
```

複数インスタンス間でルールは相互に独立しています（hooks リストはディープコピー）。

## 一括構築モード（Build）

単発送モードに加え、SendDSL は一括構築モードもサポートしています：1 つのチェーン内に複数の送信メソッドを記述し、最後にまとめて実行します。「一度に複数のメッセージをまとめて送る」シナリオに適しています。

### 構築モードへの移行

送信メソッドの前に `.Build()` を呼び出すと `SendBuilder` を返します。以後、送信メソッド（Text/Image など）は即時実行されず、送信インテントとして蓄積されます：

```python
results = await (adapter.Send.To("user", "123")
                 .Build()                    # 構築モードへ移行
                 .Text("1文目")
                 .Image("pic.jpg")
                 .Text("2文目")
                 .send_all())                 # 一括実行
# results = [Textの結果, Imageの結果, Textの結果]
```

`.send_all()` は `asyncio.Task` を返し、await するとインテントの順序どおりの結果リストが得られます。

### 並列と逐次

デフォルトは**並列**実行です（同時送信、全体の所要時間は最も遅い 1 件にほぼ等しくなります）。メッセージの到着順序を保証する必要がある場合は `.Sequential()` を呼び出します：

```python
# 逐次：順番に 1 つずつ送信
await (adapter.Send.To("group", "456")
       .Build()
       .Sequential()
       .Text("先にこれを送る").Text("次にこれを送る")
       .send_all())

# 並列（デフォルト、明示的に呼び出すことも可）
await (adapter.Send.To("group", "456")
       .Build()
       .Parallel()
       .Text("並列1").Text("並列2")
       .send_all())
```

### 失敗継続とリトライ

一括実行では「失敗継続」戦略を採用しています：1 件が失敗しても他の送信は中断されません。`.Retry()` と組み合わせると、失敗した項目が自動的にリトライされます（リトライは単一項目に作用し、バッチ全体の再試行ではありません）：

```python
await (adapter.Send.To("user", "123")
       .Build()
       .Retry(2)                       # 各項目が個別に 2 回リトライ
       .Text("失敗する可能性あり").Image("こちらも失敗する可能性あり")
       .send_all())
```

### バッチ全体のルールとコールバック

ルールはバッチ全体に一括して作用します：

| メソッド | 説明 |
|--------|------|
| `.Timeout(seconds)` | 各送信の単回タイムアウト |
| `.Retry(times)` | 各送信が個別にリトライ（失敗継続） |
| `.Defer(seconds)` | バッチ全体の送信を遅延 |
| `.Hook(callback)` | バッチ全体の成功後に発火し、`results` リストを受け取る |
| `.OnError(callback)` | バッチに失敗が存在する場合に発火し、`BatchContext` を受け取る |
| `.OnProgress(callback)` | 各項目の完了時に発火し、`BatchContext` を受け取る |

```python
def on_progress(ctx):
    print(f"進捗: {ctx.completed}/{ctx.total}, 成功 {ctx.succeeded}, 失敗 {ctx.failed}")

async def on_error(ctx):
    print(f"バッチに {ctx.failed} 件の失敗があります")

results = await (adapter.Send.To("user", "123")
               .Build()
               .Retry(2).Timeout(10)
               .OnProgress(on_progress)
               .OnError(on_error)
               .Hook(lambda rs: print("バッチ全体が完了"))
               .Text("a").Text("b").Text("c")
               .send_all())
```

`BatchContext` に含まれるもの：`task_id`、`total`、`completed`、`succeeded`、`failed`、`stage`、`results`、`errors`、`elapsed`、`extra`。

`stage` の取り得る値：`pending`、`sending`、`success`（全件成功）、`partial`（一部成功）、`failed`（全件失敗）。

### 修飾子とルールの継承

`.Build()` より前に指定した At/AtAll/Reply 修飾子とルールはバッチ全体に継承され、各メッセージに作用します：

```python
await (adapter.Send.To("group", "456")
       .At("789")                        # 継承：各メッセージで @789
       .Build()
       .Retry(2)                         # 継承 + 追加：各項目が個別にリトライ
       .Text("@付きの通知")
       .Image("お知らせ画像")
       .send_all())
```

Build に入った後も修飾子を追加できます（バッチ全体に作用）：

```python
await (adapter.Send.To("group", "456")
       .Build()
       .At("111").At("222")             # @ を追加、バッチ全体に作用
       .Text("複数人への @")
       .send_all())
```

### バックグラウンド実行

単発送と同様に、`.send_all()` は Task を返すため、await せずにバックグラウンドで実行させることができます：

```python
task = (adapter.Send.To("user", "123")
        .Build()
        .Hook(lambda rs: print("一括送信が完了"))
        .Text("a").Text("b")
        .send_all())

# メインフローをブロックしない
await do_something_else()
```

## 命名規約

### PascalCase 命名

すべての送信メソッドはアッパーキャメルケース（PascalCase）を使用します：

```python
# ✅ 正しい
def Text(self, text: str):
    pass

def Image(self, file: bytes):
    pass

# ❌ 誤り
def text(self, text: str):
    pass

def send_image(self, file: bytes):
    pass
```

### プラットフォーム固有メソッド

プラットフォーム接頭辞付きメソッドの追加は推奨されません：

```python
# ✅ 推奨
def Sticker(self, sticker_id: str):
    pass

# ❌ 非推奨
def TelegramSticker(self, sticker_id: str):
    pass
```

代わりに `Raw` メソッドを使用してください：

```python
# ✅ 推奨
await adapter.Send.Raw_ob12([{"type": "sticker", ...}])

# ❌ 非推奨
def TelegramSticker(self, ...):
    pass
```

## 送信チェーンの内部分解

`await adapter.Send.To("group", "123").Text("x")` を一度実行する裏側では、フレームワークが以下の一連の処理を実行しています：

```mermaid
flowchart TD
    A["adapter.Send.To(...).Text(...)"] --> B["To/Using チェーンメソッド<br/>呼び出しごとに不変の新インスタンスを返す（順序非依存）"]
    B --> C["__getattribute__ が送信メソッドをインターセプト<br/>ルールラッパーで包む"]
    C --> D["元のメソッド（Text など）を呼び出し<br/>内部で Raw_ob12 に委譲"]
    D --> E["Raw_ob12 が asyncio.create_task(...) を返す"]
    E --> F["[Send] ログを書き込む"]
    F --> G["message.sending を emit（fire-and-forget）"]
    G --> H{"送信ルールが宣言されているか？"}
    H -->|"いいえ"| I["Task done_callback → message.sent を emit"]
    H -->|"はい"| J["apply_send_rules が外側の Task にラップ<br/>リトライ/タイムアウト/遅延/優先度"]
    J --> I
    I --> K["await で標準レスポンス dict を取得"]
```

**各ステップでフレームワークが行っていること：**

| 段階 | フレームワークの動作 |
|------|-------------|
| チェーン合成 | `To`/`Using`/`Account` は呼び出しごとに**不変インスタンスを新規作成**し、設定済みのフィールドを引き継ぎます。そのため `To(...).Using(...)` と `Using(...).To(...)` は**等価**であり、順序に依存しません |
| メソッドラップ | 送信メソッド（`Text` など）は `__getattribute__` によってインターセプトされ、ラッパーで包まれます。修飾メソッド（`To`/`Using`/`At`/`Retry` など）は**ラップされません**。ネストした `Raw_ob12` 呼び出しは `_in_rule_wrap` フラグにより重複ラップを防止します |
| Task 生成 | `Raw_ob12` 内部の `asyncio.create_task()` が Task が実際に生成される箇所です。`Text()` はこの Task を同期的に返すだけで、**ブロックしません** |
| 送信ログ | `[Send] platform/method -> target` のイベントログを書き込みます（`exclude_levels=["EVENT"]` で抑制可能） |
| `message.sending` | 送信メソッドが呼び出された時点で**即座に** fire-and-forget で発火します（リスナーが存在する場合のみ。まず `has_handlers` で短絡評価） |
| `message.sent` | Task の `done_callback` にバインドされます——**ルールがある場合はリトライフロー全体の最終結果をカバー**し、ルールがない場合は元の Task の完了そのものです |

### アカウント解決フォールバックチェーン

`Using()` による明示的な指定（`reply()` による自動注入を含む）や、イベントチェーンで自動バインドされたアカウント識別子は、以下の順序で具体的なアカウントに解決されます：

1. 単一アカウントアダプター（`AccountConfigClass` なし）→ そのまま返す
2. アカウント名と `account_id` の完全一致
3. 各アカウントの `bot_id` フィールドとの一致
4. 各アカウントの任意の `str` フィールド値との一致（`enabled`/`name` を除外）
5. フォールバックとして最初の有効なアカウントを採用：`account_id` が未指定の場合はそのまま採用（デフォルトアカウントのセマンティクス）。明示的に渡された `account_id` が解決できない場合は WARNING を記録した上で採用（WARNING 内の `platform` / `account_id` / `account` は、アカウントに帰属しないイベントの送信元を特定するために使用）
6. 有効なアカウントが一つもない場合（全アカウントが無効化されている場合を含む）→ `ValueError` をスロー：送信可能なアカウントが存在しません

> 渡される `account_id` の優先順位：`Using()` による明示的指定（`event.reply()` による自動注入の `self.user_id` / `self.account_id` 代位を含む）> **イベントディスパッチチェーンによるフォールバック**（イベント処理時に明示的に指定されなかった送信は、イベントをトリガーしたアカウントに自動バインド）> 未指定（デフォルトアカウントのセマンティクス。タイマー／起動タスクなどイベントコンテキストのないシナリオ）。

### シームレスなシンタックスシュガー

> 「イベントチェーン内での `Using()` 不要」「代位アカウント名ルーティング」には ErisPulse **2.12+** が必要です。

| シンタックスシュガー | トリガー条件 | 効果 |
|--------|----------|------|
| イベントチェーン内での `Using()` 不要 | イベント処理チェーン内での `Send` / `Api` / `Request` 呼び出し | イベントをトリガーしたアカウントに自動バインド（ディスパッチ入口が呼び出しコンテキストを注入。`send_context` / `api_context` / `request_context` も同一基準） |
| `reply()` 自動引用 | `quote=True` | イベントの `message_id` を自動取得して `Reply` セグメントを構築 |
| `reply()` 自動アカウントバインド | reply チェーン | 自動で `Using(self.account_id or self.user_id)`——代位アカウント名でそのままルーティング可能 |
| 代位アカウント名ルーティング | 動的アカウントで user_id を未取得 | イベントの `self.account_id` = アカウント名 → アカウント名マッチングにより正しいアカウントに解決 |
| デフォルトアカウントフォールバック | イベントコンテキストなし（タイマー／起動タスク） | 最初の有効なアカウント（既存のセマンティクスは不変） |

### 送信ルールエンジン（リトライ／タイムアウト／遅延）

ルールは `Raw_ob12` が Task を返した**後**に新しい外側の Task としてラップされるため、メインフローには影響しません。重要なポイント：

| ルール | 説明 |
|------|------|
| `Retry(n)` | 合計 `n+1` 回試行。**失敗後はただちに再送、指数バックオフなし** |
| `Timeout(s)` | 単一送信のタイムアウトでキャンセル（`asyncio.wait_for`）。試行回数が残っていればリトライ |
| `Defer(s)` | 送信前に遅延 sleep |
| `Priority(level, drop_if_busy)` | 滞留がしきい値を超えた場合、`{status:"failed", retcode:10002, message:"dropped_low_priority"}` を直接返す |
| `Hook(fn)` | 最終成功時のみ順に実行 |
| `on_progress` / `on_error` | 各段階／最終失敗時のコールバック |

> **注意**：リトライは「即時再送」であり、バックオフ間隔はありません。プラットフォームのレート制限によりバックオフが必要な場合は、`on_error` コールバック内で自ら sleep した後、手動で再送してください。ルールの成功判定は、返される dict の `status == "ok"` を基準とします（`retcode == 0`）。

> 標準レスポンス形式と `retcode` の完全なセマンティクスについては、[API レスポンス仕様](../../standards/api-response.md) を参照してください。

## 戻り値

### Task オブジェクト

すべての送信メソッドは `asyncio.Task` を返します。アダプターは `Raw_ob12` を実装するだけでよく、標準メソッド（Text/Image など）はデフォルトでそれに委譲されます：

```python
import asyncio

def Raw_ob12(self, message, **kwargs):
    async def _do_send():
        segments = self._apply_modifiers(message)
        return await self._adapter.call_api(
            endpoint="/send_message",
            message=segments,
            **self.send_context,
            **kwargs,
        )
    return asyncio.create_task(_do_send())

# Text/Image/Voice/Video/File/Location は基底クラスから継承済みで、自動的に Raw_ob12 に委譲される
# 標準メソッドをオーバーライドする場合は、asyncio.Task を返せばよい：
# def Text(self, text: str):
#     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 標準化レスポンス

`call_api` は標準化されたレスポンスを返すべきです。`make_response()` / `make_error()` メソッドの使用を推奨します：

```python
async def call_api(self, endpoint: str, **params):
    try:
        # _do_api_call はアダプターが自前で実装するプラットフォームリクエスト（例示プレースホルダ）
        result = await self._do_api_call(endpoint, **params)
        return self.make_response(
            data=result.get("data"),
            message_id=result.get("message_id", ""),
            raw=result,
        )
    except Exception as e:
        return self.make_error(message=str(e))
```

手動構築もサポートされています（旧バージョンの方式も引き続き互換）：

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok" or "failed",
        "retcode": 0 or error_code,
        "data": {...},
        "message_id": "msg_id" or "",
        "message": "",
        "{platform}_raw": raw_response
    }
```

## 完全な使用例

### 基本的な使用

```python
from ErisPulse.Core import adapter

my_adapter = adapter.get("myplatform")

# テキストを送信
await my_adapter.Send.To("user", "123").Text("Hello World!")

# 画像を送信
await my_adapter.Send.To("group", "456").Image("https://example.com/image.jpg")

# ファイルを送信
with open("document.pdf", "rb") as f:
    await my_adapter.Send.To("user", "123").File(f.read())
```

### チェーン呼び出し

```python
# ユーザーへの @ + 返信
await my_adapter.Send.To("group", "456").At("789").Reply("msg123").Text("@したメッセージへの返信")

# 全体への @ + 複数の修飾
await my_adapter.Send.Using("bot1").To("group", "456").AtAll().Text("お知らせメッセージ")
```

### 生メッセージとメッセージ構築

`Raw_ob12` は逆変換の中核エントリーポイント（OB12 メッセージセグメントの受信 → プラットフォーム API 呼び出し）であり、`MessageBuilder` はそれと併用するチェーン式メッセージセグメント構築ツールです。

> `Raw_ob12` の完全な実装仕様、`MessageBuilder` の使い方およびコード例については、以下を参照してください：
> - [送信メソッド仕様 §6 逆変換仕様](../../standards/send-method-spec.md#6-反向转换规范onebot12--平台)
> - [送信メソッド仕様 §11 メッセージビルダー](../../standards/send-method-spec.md#11-消息构建器-messagebuilder)



### 适配器开发最佳实践

# アダプタ開発のベストプラクティス

> [!TIP]
> **この記事を読むタイミング**：アダプタの基本構造が動くようになったら読むことを推奨します（工程化のベストプラクティス）。必要なければ飛ばしても、他の機能の使用に影響はありません。

ここでは、アダプタ開発における工程上の約束事項をまとめます。Botの状態報告、接続の再試行とハートビート、複数アカウントの解析、標準化されたエラー応答など、この通りに実装することで、接続切断の無感知、複数アカウントでの送信先ミス、エラーの原因特定困難といったプラットフォーム接続時の一般的な問題を回避できます。

## Bot 状態管理と Meta イベント

アダプターは `adapter.emit()` を使って Meta イベントを送信し、フレームワークが Bot の接続状態、ログイン/ログアウト、およびハートビート情報を自動的に追跡できるようにする必要があります。

### 1. Meta イベントの送信タイミング

| イベント | `detail_type` | 発生タイミング | フレームワークの動作 |
|------|--------------|---------|---------|
| 接続 | `"connect"` | Bot がプラットフォームと接続を確立した時 | Bot を登録し、`adapter.bot.online` ライフサイクルイベントをトリガー |
| 切断 | `"disconnect"` | Bot がプラットフォームとの接続を切断した時 | Bot をオフラインとマークし、`adapter.bot.offline` ライフサイクルイベントをトリガー |
| ハートビート | `"heartbeat"` | 定期的に送信（推奨は 30-60 秒間隔） | Bot のアクティブタイムとメタ情報を更新 |

### 2. Meta イベントの送信

フレームワークは `emit_meta()` メソッドを提供しており、1 行で Meta イベントを送信できます。

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # 登録されたプラットフォーム名がロボット自身の識別子となる

        # Bot のオンライン：一行で connect イベントを送信
        await self.emit_meta("connect", bot_id, user_name="MyBot", nickname="私のロボット")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Bot のオフライン
            await self.emit_meta("disconnect", bot_id)
```

また、標準的な Meta イベントを手動で構築することもできます（旧バージョン方式も互換性があります）。

```python
await self.emit_event({
    "id": str(uuid4()),
    "time": int(time.time()),
    "type": "meta",
    "detail_type": "connect",
    "platform": "myplatform",
    "self": {
        "platform": "myplatform",
        "user_id": bot_id,
        "user_name": "MyBot",
        "avatar": "https://example.com/avatar.jpg",
    },
    "myplatform_raw": raw_data,
    "myplatform_raw_type": "connected",
})
```

### 3. ハートビートイベント

アダプターは接続が有効な間、定期的にハートビートイベントを送信し、Bot のアクティブタイムを更新する必要があります。

```python
class MyAdapter(BaseAdapter):
    async def _heartbeat_loop(self, bot_id: str):
        while self._connected:
            # フレームワークに meta heartbeat を送信（1 行で完了）
            await self.emit_meta("heartbeat", bot_id)
            await asyncio.sleep(30)
```

### 4. `self` フィールドの自動発見

フレームワークの `adapter.emit()` は、すべてのイベント（Meta イベントに限らず）の `self` フィールドを自動的に処理します。

- **通常のイベント**（message/notice/request）の `self` フィールドは自動的に Bot を登録します。
- **`self` フィールドの拡張情報**：`user_name`、`nickname`、`avatar`、`account_id` などのオプションフィールドがサポートされています。

```python
# 転換器に self フィールドを含めることで Bot を自動登録できます
onebot_event = {
    "type": "message",
    "detail_type": "private",
    "platform": "myplatform",
    "self": {
        "platform": "myplatform",
        "user_id": "bot123",
        "user_name": "MyBot",
        "nickname": "私のロボット",
    },
    # ... その他のフィールド
}
await self.emit_event(onebot_event)
# Bot "bot123" は自動的に登録され、アクティブタイムが更新されます
```

### 5. Bot 状態の照会

照会 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）と Bot のライフサイクルイベント表は、[アダプター システム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理) を参照してください。

## 接続管理

### 1. 接続の再試行の実装

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                self.logger.info("接続に成功しました")
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    # 指数バックオフ戦略
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(
                        f"接続に失敗しました。{wait_time}秒後に再試行します ({retry_count}/{max_retries}): {e}"
                    )
                    await asyncio.sleep(wait_time)
                else:
                    self.logger.error("接続に失敗しました。最大再試行回数に達しました")
                    raise
```

### 2. 接続状態の管理

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        self.connection = None
        self._connected = False
    
    async def _ws_handler(self, websocket: WebSocket):
        self.connection = websocket
        self._connected = True
        self.logger.info("接続が確立されました")
        
        try:
            while True:
                data = await websocket.receive_text()
                await self._process_event(data)
        except WebSocketDisconnect:
            self.logger.info("接続が切断されました")
        finally:
            self.connection = None
            self._connected = False
```

### 3. ハートビート保活とMetaハートビート

アダプタのハートビートは、2つのタスクを同時に行う必要があります：プラットフォームへのハートビート保活送信と、フレームワークへのmeta heartbeatイベント送信。

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        self.connection = await self._connect_to_platform()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        while self.connection:
            try:
                # 1. プラットフォームにハートビート保活を送信
                await self.connection.send_json({"type": "ping"})

                # 2. フレームワークにmeta heartbeatを送信（emit_metaで1行で完了）
                await self.emit_meta("heartbeat", self._bot_id)

                await asyncio.sleep(30)
            except Exception as e:
                self.logger.error(f"ハートビートに失敗しました: {e}")
                break
```

### 4. 接続情報の公開

アダプタが登録したルートは、ユーザーがプラットフォーム側のコールバックアドレスを設定できるように、表示されるべきです。`start()`で接続情報を明示的に出力することを推奨します：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        router.register_websocket(
            module_name=self.platform,
            path="/ws",
            handler=self._ws_handler
        )

        if self.sdk:
            info = self.sdk.adapter.get_connection_info(self.platform)
            if info:
                self.logger.info(f"WebSocketアドレス: "
                    f"{info.get('connection', {}).get('base_url', '')}"
                    f"{info.get('connection', {}).get('websocket_routes', [])}")
```

ユーザーは以下のAPIを使って、アダプタのすべてのルートと接続アドレスを照会できます：

```python
from ErisPulse import sdk

# アダプタレベルの接続情報（推奨）
info = sdk.adapter.get_connection_info("myplatform")

# ルートマネージャーのレベルでの照会
sdk.router.list_namespaces()              # すべての名前空間をリストアップ
sdk.router.get_module_routes("myplatform")  # 詳細なルート情報
sdk.router.get_module_urls("myplatform")    # 完全な接続URL
```

> **注意**：ルート登録時の`module_name`は、ErisPulseに登録されたアダプタの`platform`名と完全に一致する必要があります。一致しないと`get_connection_info()`はルートを関連付けられません。複数アカウントのアダプタは、異なる`module_name`ではなく、各アカウントにサブパス（例：`/account1/webhook`、`/account2/webhook`）を登録する必要があります。

### 5. HTTPルートのライフサイクル

アダプタ/モジュールが`router`を使って登録したHTTP/WebSocketルートは、フレームワークによって**帰属原則**に従ってライフサイクル管理されます：

- 登録時の`module_name`（名前空間）が帰属識別子です。**reload / stop / unloadの際にフレームワークは、該当する帰属内のすべてのルートと接続リソースを自動的にクリーンアップ**します。手動でアン登録する必要はありません。
- したがって、**`start()`（モジュールでは`on_load`）では、必ずルートを再登録する必要があります**。インスタンスレベルのブール値フラグを使って「一度だけ登録」の最適化をしないでください。設定のホットリロード（アカウントフィールドの変更が即座に保存される）は、`stop/start`をトリガーし、**同一インスタンスが再利用される**ため、フラグが残るとルートがクリーンアップ後に**永久に失われ**、エンドポイントが404となり、プロセスの再起動でしか復旧しません

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # 毎回起動時に無条件に再登録（reload後のルートは、前のstopで自動的にクリーンアップされている）
        router.register_http_route(self.platform, "/qr/start", self._qr_start, methods=["POST"])
        router.register_http_route(self.platform, "/qr/poll", self._qr_poll, methods=["POST"])
```

モジュール側も同様です（`on_load`で登録）：

```python
class MyModule(BaseModule):
    async def on_load(self):
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

ルートを**事前に手動でアン登録**（例：動的にエントリをオフラインにする）する必要がある場合は、明示的に登録解除できます：

```python
from ErisPulse.Core import router

router.unregister_http_route(self.platform, "/qr/start")
```

- ホットリロードのウィンドウ中、クライアントは一時的にルートが404になる可能性があります。これは一時的な現象です。ブラウザ向けのインタラクティブページは、404に対して有限回の自動リトライを実装することを推奨します

## イベントの変換

### 1. OneBot12標準に厳密に従う

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """イベントを変換"""
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,  # 保持したまま（必須）
            "myplatform_raw_type": raw_event.get("type", "")  # 元のタイプ（必須）
        }
        return onebot_event
```

### 2. 時間スタンプの標準化

```python
def _convert_timestamp(self, timestamp):
    """10桁の秒単位の時間スタンプに変換"""
    if not timestamp:
        return int(time.time())
    
    # ミリ秒単位の時間スタンプの場合
    if timestamp > 10**12:
        return int(timestamp / 1000)
    
    # 秒単位の時間スタンプの場合
    return int(timestamp)
```

### 3. イベントIDの生成

```python
import uuid

def _generate_event_id(self, raw_event):
    """イベントIDを生成"""
    event_id = raw_event.get("event_id")
    if event_id:
        return str(event_id)
    # プラットフォームがIDを提供していない場合、UUIDを生成
    return str(uuid.uuid4())
```

## SendDSLの実装

`At`/`AtAll`/`Reply`修飾子は、フレームワークのSendDSL基底クラスに既に実装済みです。アダプタは`Raw_ob12`と具体的な送信メソッドを実装するだけで済みます。`self._apply_modifiers(message)`と`self.send_context`を使用して開発を簡素化します。

### 1. Taskオブジェクトを必ず返す

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """推奨実装：フレームワークの補助メソッドを使用"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    def Text(self, text: str):
        return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 2. 鏈式修飾メソッドはselfを返す

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self # selfを返す
```

### 3. プラットフォーム固有のメソッドをサポート

```python
class Send(BaseAdapter.Send):
    def Sticker(self, sticker_id: str):
        """スタンプ送信"""
        return asyncio.create_task(
            self._adapter.call_api(
                endpoint="/send_sticker",
                message=[{"type": "sticker", "data": {"id": sticker_id}}],
                **self.send_context
            )
        )
    
    def Card(self, card_data: dict):
        """カードメッセージ送信"""
        return asyncio.create_task(
            self._adapter.call_api(
                endpoint="/send_card",
                message=[{"type": "card", "data": {"id": card_data}}],
                **self.send_context
            )
        )
```

## API応答

### 1. 標準化された応答形式

フレームワークは`make_response()`と`make_error()`メソッドを提供し、標準化された応答を構築できます：

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        if raw_response.get("success"):
            return self.make_response(
                data=raw_response.get("data"),
                message_id=raw_response.get("data", {}).get("message_id", ""),
                raw=raw_response,
            )
        else:
            return self.make_error(
                retcode=raw_response.get("code", 10001),
                message=raw_response.get("message", ""),
                raw=raw_response,
            )
    except Exception as e:
        return self.make_error(message=str(e))
```

`make_response()`は、`{platform}_raw`キーを含む応答辞書を自動的に生成します。`make_error()`はデフォルトで`retcode=34000`（Platform Error）を使用します。

### 2. エラーコードの規範

OneBot12標準のエラーコードに従います：

```python
# 1xxxx - 動作リクエストエラー
10001: Bad Request
10002: Unsupported Action
10003: Bad Param

# 2xxxx - 動作ハンドラエラー
20001: Bad Handler
20002: Internal Handler Error

# 3xxxx - 動作実行エラー
31000: Database Error
32000: Filesystem Error
33000: Network Error
34000: Platform Error
35000: Logic Error
```

## 複数アカウントのサポート

### 1. 宣言的構成（推奨）

`AccountConfigClass`を使って構成クラスを宣言した後、フレームワークが複数アカウントのロード、検証、テンプレート生成を自動的に管理します。`BotAccountConfig`基底クラスは`enabled`と`name`フィールドを提供しており、アダプタは宣言する必要はありません：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Bot Token"},
        "required": True,
        "secret": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"アカウント {name} を起動します")
            await self._connect(name, account.token)
            # bot_idはフレームワークがプラットフォームプロトコル/ログイン応答から自動的に取得し、戻し埋めされます
    
    async def call_api(self, endpoint: str, **params):
        account_id = params.pop("account_id", None)
        name, account = self._resolve_account(account_id)
        # name: アカウント名, account: MyBotConfigインスタンス
```

構成ファイルは自動的に生成されます：

```toml
[MyAdapter.accounts.default]
token = ""
enabled = true
name = ""
```

### 2. アカウント選択メカニズム

送信時に指定されたアカウント識別子（`Using()` / イベントチェーンバインド）は、フレームワークが自動的に解析し、以下の優先順位で一致します：

1. **アカウント名** — 構成のキー名と正確に一致
2. **`bot_id`フィールド** — アカウント構成の`bot_id`（実行時に自動的に戻し埋めされます、通常は`event["self"]["user_id"]`）
3. **任意のstrフィールド** — 構成の他の文字列フィールド
4. **デフォルト** — 最初に有効化されたアカウント

アダプタは`call_api`を実装する際、フレームワークが提供するアカウント解析を使って「識別子 → アカウント構成」のマッピングを完了します：

```python
# アカウント名で一致
name, account = self._resolve_account("account1")

# bot_idで一致（最も一般的な方法、イベントから取得）
name, account = self._resolve_account("bot_123")

# 有効化された最初のアカウントを取得（Noneを渡す）
name, account = self._resolve_account(None)
```

## エラーハンドリング

### 1. エラーの分類と処理

`make_error()`を使って標準化されたエラー応答を構築します。`sdk.client`を使ってリクエストする際は、ErisPulseの例外をキャッチします：

```python
from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError

async def call_api(self, endpoint: str, **params):
    try:
        from ErisPulse.Core import client
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self.make_response(data=response, raw=response)
    except ClientTimeoutError:
        self.logger.error(f"リクエストがタイムアウトしました: {endpoint}")
        return self.make_error(retcode=32000, message="リクエストがタイムアウトしました")
    except ClientError as e:
        self.logger.error(f"ネットワークエラー: {e}")
        return self.make_error(retcode=33000, message="ネットワークリクエストに失敗しました")
    except json.JSONDecodeError:
        self.logger.error("JSONの解析に失敗しました")
        return self.make_error(retcode=10006, message="レスポンス形式が無効です")
    except Exception as e:
        self.logger.error(f"未知のエラー: {e}", exc_info=True)
        return self.make_error(message=str(e))
```

> **後方互換性**：`aiohttp`を使用する旧アダプタのコードは影響を受けません。`sdk.client`を使ってリクエストする場合のみ、例外の変換が有効になります。

### 2. ログ記録

フレームワークは、アダプタごとにサブロガーを自動的に作成します（`sdk.logger.get_child("MyAdapter")`）。手動で初期化する必要はありません：

```python
class MyAdapter(BaseAdapter):
    # ConfigClass = ...  # 構成クラスを宣言するとself.loggerが自動的に利用可能になります
    
    async def start(self):
        self.logger.info("アダプタの起動中...")
        # ...
        self.logger.info("アダプタの起動完了")
    
    async def shutdown(self):
        self.logger.info("アダプタの終了中...")
        # ...
        self.logger.info("アダプタの終了完了")
```

## テスト

### 1. 単体テスト

```python
import pytest
from ErisPulse.Core.Bases import BaseAdapter

class TestMyAdapter:
    def test_converter(self):
        """テスト転換器"""
        converter = MyPlatformConverter()
        raw_event = {"type": "message", "content": "Hello"}
        result = converter.convert(raw_event)
        assert result is not None
        assert result["platform"] == "myplatform"
        assert "myplatform_raw" in result
    
    def test_api_response(self):
        """テストAPI応答形式"""
        adapter = MyAdapter()
        response = adapter.call_api("/test", param="value")
        assert "status" in response
        assert "retcode" in response
```

### 2. 集成テスト

```python
@pytest.mark.asyncio
async def test_adapter_start():
    """テストアダプタ起動"""
    adapter = MyAdapter()
    await adapter.start()
    assert adapter._connected is True

@pytest.mark.asyncio
async def test_send_message():
    """テストメッセージ送信"""
    adapter = MyAdapter()
    await adapter.start()
    
    result = await adapter.Send.To("user", "123").Text("Hello")
    assert result is not None
```

## リバースコンバージョンとメッセージ構築

`Raw_ob12`はアダプタが**必ず実装**すべきメソッドであり、OneBot12からプラットフォームへのリバースコンバージョンの統一エントリーポイントです。標準メソッド（`Text`、`Image`など）は`Raw_ob12`に委譲し、修飾子の状態（`At`/`Reply`/`AtAll`）は`Raw_ob12`内でメッセージセグメントにマージする必要があります。

`MessageBuilder`は`Raw_ob12`と併用するメッセージセグメント構築ツールで、チェーン呼び出しと迅速な構築が可能です。

> 完全な実装規範、コード例、使用方法は、以下のドキュメントをご覧ください：
> - [送信メソッド規範 §6 リバースコンバージョン規範](../../standards/send-method-spec.md#6-リバースコンバージョン規範onebot12--プラットフォーム)
> - [送信メソッド規範 §11 メッセージビルダー](../../standards/send-method-spec.md#11-メッセージビルダー-messagebuilder)

## プラットフォームイベントメソッドの拡張

アダプタは、Eventラッパークラスにプラットフォーム固有のメソッドを登録することで、モジュール開発者がプラットフォーム固有のデータに簡単にアクセスできるようにすることができます。

### 1. Mixinクラスを使って一括登録（推奨）

プラットフォームに複数の固有メソッドがある場合、Mixinクラスを使って一括登録することを推奨します：

```python
# アダプタのstart()またはモジュールレベルで登録
from ErisPulse.Core.Event import register_event_mixin

class MyPlatformEventMixin:
    def get_chat_name(self):
        """チャット名を取得"""
        return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

    def is_official_message(self):
        """公式メッセージか判定"""
        raw = self.get("myplatform_raw", {})
        return raw.get("sender", {}).get("is_official", False)

    def get_message_type(self):
        """プラットフォームのメッセージタイプを取得"""
        return self.get("myplatform_raw", {}).get("msg_type", "text")

# 一括登録
register_event_mixin("myplatform", MyPlatformEventMixin)
```

### 2. デコレータを使って個別メソッドを登録

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("myplatform")
def get_chat_name(self):
    return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")
```

### 3. アダプタの終了時にクリーンアップ

```python
from ErisPulse.Core.Event import unregister_platform_event_methods

class MyAdapter(BaseAdapter):
    async def shutdown(self):
        # プラットフォームイベントメソッドの登録をクリーンアップ
        unregister_platform_event_methods("myplatform")
        # ... その他のクリーンアップ
```

> 詳細な登録とアン登録の説明は、[イベントシステムAPI - プラットフォーム拡張メソッドの登録](../../api-reference/event-system.md#アダプタ登録プラットフォーム拡張メソッド)をご覧ください。

## ドキュメントの維持

### 1. プラットフォーム特性のドキュメントを維持

`docs/ja/platform-guide/`に`{platform}.md`ドキュメントを作成します（他の言語バージョンは自動生成されます）：

```markdown
# プラットフォーム名アダプタドキュメント

## 基本情報
- 対応モジュールバージョン: 1.0.0
- 維持者: あなたの名前

## 支援されるメッセージ送信タイプ
...

## 特有のイベントタイプ
...

## 設定オプション
...
```

### 2. バージョン情報を更新

新しいバージョンをリリースする際、ドキュメントのバージョン情報を更新します：

```toml
[project]
version = "2.0.0"  # バージョン番号を更新
```



### 事件转换器

# イベント変換器の実装ガイド

> [!TIP]
> **この記事を読むべきタイミング**：アダプタ開発経路内に必須（イベント変換器）。不要であれば飛ばしても、他の機能の使用に影響はありません。

プラットフォームのネイティブイベントをアダプタが受信した後、イベント変換器 (Converter) がそれを ErisPulse が統一した OneBot12 標準フォーマットに変換します。プラットフォームのイベントがフレームワークにどのように入るかは、このクラスによって決定されます。

## Converter の役割

```
プラットフォームのネイティブイベント ──→ Converter.convert() ──→ OneBot12 標準イベント
```

Converter は**正方向の変換**（受信方向）のみを担当し、プラットフォームのネイティブイベントデータを OneBot12 標準フォーマットに変換します。逆方向の変換（送信方向）は `Send.Raw_ob12()` メソッドで処理されます。

### 核心原則

1. **無損変換**：元のデータは `{platform}_raw` フィールドに完全に保持されなければならない
2. **標準互換**：変換後のイベントは OneBot12 標準フォーマットに準拠していること
3. **プラットフォーム拡張**：プラットフォーム固有のデータは `{platform}_` で始まるフィールドに保存すること

## BaseConverter 基底クラス（推奨）

2.7.0 以降、フレームワークは `BaseConverter` 基底クラス（`ErisPulse.Core.Bases`）を提供しており、OneBot12 イベントの**共通フィールドの構築**と**一般的なメッセージセグメントの補助**をカプセル化しています。これにより、変換器はタイプマッピングに集中できるようになります。

```python
from ErisPulse.Core.Bases import BaseConverter


class MyConverter(BaseConverter):
    def __init__(self):
        super().__init__(platform="myplatform")

    def convert(self, raw_event: dict) -> dict | None:
        if not isinstance(raw_event, dict):
            return None
        event_type = raw_event.get("type", "")
        base = self.build_base_event(raw_event, event_type)  # id/time/platform/self/raw
        if event_type == "message":
            base["type"] = "message"
            base["detail_type"] = "group" if raw_event.get("group_id") else "private"
            base["user_id"] = str(raw_event.get("sender_id", ""))
            base["message"] = [self.text(raw_event.get("content", ""))]
            base["alt_message"] = raw_event.get("content", "")
            return base
        return None
```

`build_base_event()` で埋め込まれる共通フィールド：

| フィールド | 情報源 |
|------|------|
| `id` | `raw_event["event_id"]`、不足時は UUID を自動生成 |
| `time` | `raw_event["timestamp"]`、不足時は現在時刻 |
| `platform` | コンストラクタで渡された `platform` |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | 元のイベント（「無損変換」の原則を満たす） |
| `{platform}_raw_type` | 元のイベントの型 |

一般的なメッセージセグメント補助メソッド（すべて静的メソッドで、直接再利用可能）：

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "mention", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> 手動実装する場合、`build_base_event` の共通フィールドの構築は繰り返し書く必要のある定型コードであり、`BaseConverter` を使用することでこの部分を省略でき、自然に「無損変換」（元のイベントは常に `{platform}_raw` に格納される）を満たします。

## convert() メソッド

### メソッド署名

```python
def convert(self, raw_event: dict) -> dict:
    """
    プラットフォームのネイティブイベントを OneBot12 標準フォーマットに変換する

    :param raw_event: プラットフォームのネイティブイベントデータ
    :return: OneBot12 標準フォーマットのイベント辞書
    """
    pass
```

### 戻り値の構造

変換後のイベント辞書には以下の標準フィールドが含まれる必要があります：

```python
{
    "id": "イベントの一意ID",
    "time": 1234567890,           # Unix タイムスタンプ（秒）
    "type": "message",             # イベントの種類
    "detail_type": "private",      # 詳細なタイプ
    "platform": "myplatform",      # プラットフォーム名
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # メッセージイベント用のフィールド
    "user_id": "sender_id",
    "message": [...],              # OneBot12 メッセージセグメントのリスト
    "alt_message": "プレーンテキストの内容",

    # 元のデータを必ず保持
    "myplatform_raw": { ... },     # プラットフォームのネイティブイベントの完全なデータ
    "myplatform_raw_type": "元のイベントの型名",
}
```

## 必須フィールドのマッピング

### 一般的なフィールド（すべてのイベントタイプ）

| OB12 フィールド | 型 | 説明 |
|-----------|------|------|
| `id` | str | イベントの一意の識別子 |
| `time` | int | Unix タイムスタンプ（秒） |
| `type` | str | イベントの種類：`message` / `notice` / `request` / `meta` |
| `detail_type` | str | 詳細なタイプ：`private` / `group` / `friend` など |
| `platform` | str | プラットフォーム名、アダプタ登録名と一致する |
| `self` | dict | ロボットの情報：`{"platform": "...", "user_id": "..."}` |

### メッセージイベント用の追加フィールド

| OB12 フィールド | 型 | 説明 |
|-----------|------|------|
| `user_id` | str | 送信者の ID |
| `message` | list[dict] | OneBot12 メッセージセグメントのリスト |
| `alt_message` | str | プレーンテキストの代替内容 |

### 通知イベント用の追加フィールド

| OB12 フィールド | 型 | 説明 |
|-----------|------|------|
| `user_id` | str | 関連するユーザーの ID |
| `operator_id` | str | 操作者の ID（例：グループメンバーの変更） |

## @メンションの所属判定のイベント契約

フレームワークのコマンド@メンションの所属判定（`must_at_bot` / `ignore_other_mentions`）、@メンションの優待（@されたアカウントは他のアカウントの@を除外しない）とエコーフィルタリングは、以下の2つの変換結果に依存しています：

1. **mention 段**：プラットフォームの@イベントを `{"type": "mention", "data": {"user_id": "..."}}` に変換し、`user_id` が欠落している場合はフレームワークはこのメンションを見ることができません（`@全員` などの放送形態は `user_id` を生成せず、メンションと見なされません）
2. **`self` フィールド**：`{"platform": ..., "user_id": "ロボットID"}`、複数アカウントのアダプタでは `account_id`（アカウント名）も含める必要があります —— フレームワークはこれにより「@されたのが本アカウントかどうか」を判定します

変換結果が欠落している場合のフレームワークの動作（「コマンドが発火しない / メンションのブロックが効かない」などの問題の調査方向）：

| 欠落した結果 | 表現 |
|---|---|
| mention 段を生成しない | フレームワークはすべてのメンションを見ることができません：`must_at_bot` は常に満たされません（すべてのグループコマンドが拒否される）；`ignore_other_mentions` はすべてのメッセージをブロックしません（他のアカウントのメンション付きコマンドは正常に発火します） |
| `self` フィールドを生成しない | 本アカウントの身元が不明：`must_at_bot` はすべて未メンションと見なされます（グループコマンドが拒否される）；`ignore_other_mentions` は効果がありません（ブロックせず、他人のメンションを拒否しません）；エコーフィルタリングは `user_id` 比較に退化します |

`AccountAdapter` 基底クラスを継承する場合、`self` フィールドはアカウントに応じて基底クラスが自動的に補完されます（[アダプタのコア概念](core-concepts.md)を参照）。変換器は mention 段の生成だけに集中すればよいです。

## メッセージセグメントの変換

OneBot12 標準では以下のメッセージセグメントタイプが定義されています：

```python
# テキスト
{"type": "text", "data": {"text": "Hello"}}

# 画像
{"type": "image", "data": {"file": "https://example.com/img.jpg"}}

# 音声
{"type": "audio", "data": {"file": "https://example.com/audio.mp3"}}

# 動画
{"type": "video", "data": {"file": "https://example.com/video.mp4"}}

# ファイル
{"type": "file", "data": {"file": "https://example.com/doc.pdf"}}

# @メンション
{"type": "mention", "data": {"user_id": "123"}}

# @全員
{"type": "mention_all", "data": {}}

# 回答
{"type": "reply", "data": {"message_id": "msg_123"}}
```

プラットフォームがサポートしていないメッセージセグメントタイプがある場合、そのセグメントを省略するか、最も近い標準タイプに変換することができます。

## alt_message レンダリングの約束

`alt_message` はメッセージイベントのプレーンテキストの代替内容であり、ログのアーカイブ、`extract_text` テキストマッチ、コマンドの配信のバックアップに使用されます。各アダプタが `alt_message` を生成する際には、以下の約束に従う必要があります（特に mention 段に注意）：

- **mention 段**は `@ニックネーム` として優先的にレンダリングする。プラットフォームがニックネームを提供していない場合は `@{user_id}` に回退する。`user_id` が `all`（@全員）の場合は `@全員` とレンダリングする
- ニックネームと `user_id` の両方が欠落している場合はその段を省略する。空の `"@"` を出力してはならない —— 例：`"@ 助け"` はテキストマッチやコマンド解析の基準を汚染する
- 注意：`data.get("user_name", fallback)` の罠：`user_name` にデフォルトで空文字列が格納されている場合、キーが存在するため fallback は決して有効にならない。`data.get("user_name") or data.get("user_id")` の書き方を用いるべき
- 他のメッセージセグメントのレンダリングスタイル（例：`[画像]`、`[音声]`）とセグメント間の結合方法（`""` または `" "`）は、アダプタ自身の既存の基準を維持し、強制的に統一しない

```python
# mention 段のレンダリング例
data = seg.get("data") or {}
user_id = str(data.get("user_id") or "").strip()
user_name = str(data.get("user_name") or "").strip()
if user_id == "all":
    parts.append("@全員")
elif user_name:
    parts.append(f"@{user_name}")
elif user_id:
    parts.append(f"@{user_id}")
```

## プラットフォーム拡張フィールド

プラットフォーム固有のデータは `{platform}_` で始まる前接辞を用いて保存し、標準フィールドとの衝突を避ける必要があります：

```python
{
    # 標準フィールド
    "type": "message",
    "detail_type": "group",
    # ...

    # プラットフォーム拡張フィールド
    "myplatform_raw": { ... },          # 元のイベントデータ（必須）
    "myplatform_raw_type": "chat",      # 元のイベントの型（必須）

    # その他のプラットフォーム特有のフィールド
    "myplatform_group_name": "グループ名",
    "myplatform_sender_role": "管理者",
}
```

> **重要**：`{platform}_raw` フィールドは必須であり、ErisPulse のイベントシステムやモジュールは、このフィールドを介してプラットフォームの元のデータにアクセスする可能性があります。

## 完全な実装例

以下は完全な Converter 実装の一例です：

```python
class MyConverter:
    def __init__(self, platform: str):
        self.platform = platform

    def convert(self, raw_event: dict) -> dict:
        event_type = raw_event.get("type", "")

        base_event = {
            "id": raw_event.get("id", ""),
            "time": raw_event.get("timestamp", 0),
            "platform": self.platform,
            "self": {
                "platform": self.platform,
                "user_id": raw_event.get("self_id", ""),
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": event_type,
        }

        if event_type == "chat":
            return self._convert_message(raw_event, base_event)
        elif event_type == "notification":
            return self._convert_notice(raw_event, base_event)
        elif event_type == "request":
            return self._convert_request(raw_event, base_event)

        return base_event

    def _convert_message(self, raw: dict, base: dict) -> dict:
        base["type"] = "message"
        base["detail_type"] = "group" if raw.get("group_id") else "private"
        base["user_id"] = raw.get("sender_id", "")
        base["message"] = self._convert_message_segments(raw.get("content", ""))
        base["alt_message"] = raw.get("content", "")

        if raw.get("group_id"):
            base["group_id"] = raw["group_id"]

        return base

    def _convert_message_segments(self, content: str) -> list:
        segments = []
        if content:
            segments.append({"type": "text", "data": {"text": content}})
        return segments

    def _convert_notice(self, raw: dict, base: dict) -> dict:
        base["type"] = "notice"
        notification_type = raw.get("notification_type", "")

        if notification_type == "member_join":
            base["detail_type"] = "group_member_increase"
            base["user_id"] = raw.get("user_id", "")
            base["group_id"] = raw.get("group_id", "")
            base["operator_id"] = raw.get("operator_id", "")
        elif notification_type == "friend_add":
            base["detail_type"] = "friend_increase"
            base["user_id"] = raw.get("user_id", "")

        return base

    def _convert_request(self, raw: dict, base: dict) -> dict:
        base["type"] = "request"
        request_type = raw.get("request_type", "")

        if request_type == "friend":
            base["detail_type"] = "friend"
            base["user_id"] = raw.get("user_id", "")
            base["comment"] = raw.get("message", "")
        elif request_type == "group_invite":
            base["detail_type"] = "group"
            base["group_id"] = raw.get("group_id", "")
            base["user_id"] = raw.get("inviter_id", "")

        return base
```

## ファイバーメディアメッセージの変換例

実際のプラットフォームのメッセージには、画像、@メンション、返信などのファイバーメディアコンテンツが含まれることが多いです。以下は `_convert_message_segments` が複数のメッセージタイプを処理する例です：

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """プラットフォームのネイティブメッセージセグメントリストを OneBot12 標準メッセージセグメントに変換する"""
    segments = []

    for item in raw_content:
        item_type = item.get("type", "")

        if item_type == "text":
            segments.append({
                "type": "text",
                "data": {"text": item.get("content", "")}
            })

        elif item_type == "image":
            file_url = item.get("url") or item.get("file_id", "")
            segments.append({
                "type": "image",
                "data": {"file": file_url}
            })

        elif item_type == "at":
            segments.append({
                "type": "mention",
                "data": {"user_id": item.get("target_id", "")}
            })

        elif item_type == "reply":
            segments.append({
                "type": "reply",
                "data": {"message_id": item.get("reply_to_id", "")}
            })

        elif item_type == "at_all":
            segments.append({"type": "mention_all", "data": {}})

        else:
            segments.append({
                "type": "text",
                "data": {"text": f"[サポートされていないメッセージタイプ: {item_type}]"}
            })

    return segments
```

## 一般的な落とし穴

### 1. `{platform}_raw` フィールドの欠落

最も一般的なエラーです。元のデータフィールドが欠落していると、モジュールがプラットフォーム固有の情報をアクセスできなくなります。

```python
base_event["myplatform_raw"] = raw_event        # 必須！
base_event["myplatform_raw_type"] = event_type   # 必須！
```

### 2. タイムスタンプのフォーマットエラー

OneBot12 標準では `time` フィールドは Unix 秒単位のタイムスタンプ（整数）である必要があります。プラットフォームがミリ秒タイムスタンプや ISO 形式の文字列を返している場合、変換する必要があります。

```python
import time

# ミリ秒 → 秒
"time": raw_event.get("timestamp", 0) // 1000

# ISO 文字列 → 秒
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. `self` フィールドの欠落

`self` フィールドにはロボット自身の情報が含まれ、`user_id` はロボットのアカウント ID です。複数 Bot の場面ではこのフィールドが重要です。

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # ロボット自身の ID
}
```

### 4. `detail_type` に非標準値を使用

`detail_type` には OneBot12 標準で定義されている値（例：`private`、`group`、`friend_increase`、`group_member_increase` など）を使用する必要があります。プラットフォーム固有の命名は使用しないでください。

### 5. 往復の一貫性

Converter が生成するメッセージセグメントの型と Send 端の対応するメソッドが一致していることを確認してください。たとえば、Converter がプラットフォームの画像メッセージを `{"type": "image", ...}` に変換した場合、Send 端の `Image()` メソッドは画像送信に対応している必要があります。

## 最善の実践

1. **常に元のデータを保持する**：`{platform}_raw` フィールドは省略しない
2. **標準メッセージセグメントを使用する**：できるだけプラットフォームのメッセージを OneBot12 標準メッセージセグメントに変換する
3. **detail_type を適切に設定する**：標準タイプ（`private`/`group`/`channel` など）を使用し、独自の命名はしない
4. **境界ケースを処理する**：元のイベントには特定のフィールドが欠落している可能性があるため、`.get()` を使用して適切なデフォルト値を提供する
5. **パフォーマンスの考慮**：`convert()` は各イベントで呼び出されるため、ここで時間のかかる処理を実行しない



=====
发布与工具
=====


### 发布模块到模块商店

# リリースとモジュールストアガイド

> [!TIP]
> **このページを読むタイミング**：作品を PyPI / モジュールストアに公開する場合。必要ない場合は飛ばしても、他の機能の使用には影響ありません。

ErisPulse モジュールストアに独自開発のモジュールやアダプターを公開し、他のユーザーが簡単に発見・インストールできるようにしましょう。

## モジュールストア概要

ErisPulse モジュールストアは、集中管理されたモジュール登録表です。ユーザーは CLI ツールを使って、コミュニティが提供するモジュールやアダプターを閲覧、検索、インストールできます。

### 一覧表示と発見

```bash
# リモートに利用可能なすべてのパッケージを表示
epsdk list-remote

# モジュールのみを表示
epsdk list-remote -t modules

# アダプターのみを表示
epsdk list-remote -t adapters

# リモートパッケージリストを強制的に更新
epsdk list-remote -r
```

また、[ErisPulse 公式サイト](https://www.erisdev.com/#market)または[ErisPulse Workbench](https://workbench.erisdev.com/)の「モジュールリスト」からオンラインでモジュールストアを閲覧することもできます。Workbench のアカウント、モジュール管理、ホスティングドメインなどの機能は、[ErisPulse Workbench](../ecosystem/workbench.md)をご覧ください。

### 提出可能なタイプ

| タイプ | 説明 | Entry-point グループ |
|------|------|----------------|
| モジュール (Module) | ロボット機能の拡張、業務ロジックの実装 | `erispulse.module` |
| アダプター (Adapter) | 新しいメッセージプラットフォームへの接続 | `erispulse.adapter` |

## 速報

全体のプロセスは3つのステップで完了します：プロジェクトの設定 → PyPI への公開 → モジュールストアへの登録。

### 1. pyproject.toml の設定

プロジェクトディレクトリに `pyproject.toml`、`README.md` が含まれていることを確認し、タイプに応じて entry-points を設定します。

#### モジュール

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "モジュールの機能説明"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### アダプター

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "アダプターの機能説明"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **注意**：パッケージ名は `ErisPulse-` で始めるのが推奨です。entry-point のキー名（例：`"MyModule"`）は、SDK 内でのモジュールのアクセス名として使用されます。

### 2. PyPI への公開

```bash
# ビルド + 公開（PyPI アカウントが必要）
pip install build twine
python -m build
python -m twine upload dist/*
```

公開が成功したら、インストールを確認します：

```bash
pip install ErisPulse-MyModule
```

### 3. モジュールストア（ErisPulse Workbench）への登録

モジュールの収録と認証はすべて **ErisPulse Workbench** で行います：**[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**。登録後、`repository_dispatch` によってモジュールインデックスリポジトリに通知され、ワークフローが完了するとストアに追加されます（通常数分）。ワークベンチのログイン、トークン、所有権の認証、ホスティングドメインについては [ErisPulse Workbench](../ecosystem/workbench.md) を参照してください。

#### 方法1: ウェブページからの登録（初回使用を推奨）

1. ワークベンチを開き、**GitHub / Codeberg** アカウントでログインします（過去のモジュールは、モジュール詳細ページから「このモジュールを認証」をクリックして所有権を取得できます）。
2. 左側の「新規モジュールを登録」→ フォームに記入：名前 / タイプ（module · adapter）/ PyPI パッケージ名 / 説明（10文字以上）/ 作者 / リポジトリアドレス（github.com または codeberg.org）/ カテゴリ（1 工具 · 2 娯楽 · 3 管理 · 4 通知 · 5 AI · 6 プラットフォーム · 7 分析）/ タグ / 最低 SDK バージョン
3. 登録すると即座に有効になり、「未検証」にマークされます（公式の審査がまだ行われていないことを示し、ユーザーがインストール時にリスク警告を受け、確認が必要です）。「認証審査」が通ると「検証済み」に変更されます。

#### 方法2: API による自主登録（CLI / CI 環境）

**① アクセストークンの生成**：ワークベンチの「オープンインターフェース → アクセストークン」ページで、名前を入力して「トークンを生成」をクリックします。形式は `epat_` + 40桁の16進数で、**生成時に一度だけ表示されます**。2段階認証を有効にしているアカウントは「動的コード不要」にチェックを入れることで、その後のセキュアなインターフェースで `totp_code` の入力が不要になります。

**② 呼び出しの規約**：

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

リクエストボディは **UTF-8 エンコードの JSON** でなければなりません。Windows ターミナルのデフォルトは GBK であるため、日本語が UTF-8 以外のバイト列として書き込まれ、サーバーは直接拒否します（エラー `415 ENCODING_INVALID` が返され、問題のあるフィールドが明示されます）。そのため、`chcp 65001` を実行するか、リクエストボディを UTF-8 ファイルに保存して `curl --data-binary @body.json` を使用して送信してください。

**③ モジュールの登録**：

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "モジュールの説明、10文字以上",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["工具"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ 検索と管理**：`GET /api/modules/ops?name=MyModule&type=module` で登録・審査の進捗を確認できます。`POST /api/modules/manage` で編集・認証・削除が可能。`POST /api/modules/batch` で一括操作が可能です。詳細なエンドポイント一覧は、ワークベンチの「使用文書」（トークン / 所有権認証 / モジュール管理 / FAQ）を参照してください。

### 4. 公開済みのモジュールの管理

ワークベンチの「モジュールリスト」にログイン → 自分のモジュールの詳細ページで、説明、リポジトリ、タグなどを編集できます（バージョン番号は自動的に PyPI から同期されます）、モジュールの削除、所有権の認証を開始できます。API 側では `manage` / `batch` エンドポイントを使用します。

> 新しく登録したモジュールは、リストに表示されるまで数分かかる場合があります。

## 公開済みモジュールの更新

1. `pyproject.toml` の `version` を更新します。
2. 再びビルドしてアップロードします：`python -m build && python -m twine upload dist/*`
3. モジュールストアは自動的に PyPI 上の最新バージョンを同期します。

ユーザーは `epsdk upgrade MyModule` でアップグレードできます。

## リリース前のチェックリスト

PyPI にプッシュする前に、以下の項目を一つずつ確認してください。

### コード品質

- [ ] 公開 API にはすべての型アノテーション（関数シグネチャと戻り値）が存在する
- [ ] 公開メソッドにはすべてのドキュメント文字列（`"""..."""` 形式、`:param` / `:return` / `:raises` を含む）が存在する
- [ ] `ruff check` で警告が一切出ない
- [ ] テストカバレッジが 80% 以上
- [ ] `pytest` で全テストケースが通過する

### 兼容性

- [ ] `pyproject.toml` に最低 SDK バージョンが宣言されている：`dependencies = ["ErisPulse>=x.y.z"]`
- [ ] モジュールは `get_meta()` の `ModuleMeta(min_sdk_version="x.y.z")` で実行時の最低 SDK バージョンを宣言している（アダプタはクラス属性 `min_sdk_version` を使用、ドライバはパッケージモジュールレベル属性を使用、CLI 拡張は `Command` 子クラスのクラス属性を使用）——ユーザー環境の SDK バージョンが低すぎる場合、フレームワークはロード時に明確なエラーを発生させ、読み込みをスキップし、不明瞭なランタイムエラーを引き起こさない
- [ ] Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15 でテスト済み
- [ ] 対象とするオペレーティングシステム（Windows / Linux / macOS、該当する場合）でテスト済み
- [ ] 循環依存が存在しない

### 設定

- [ ] 宣言的設定（`ConfigClass` + `BaseConfig` / `BotAccountConfig`）を使用している場合、設定フィールドには `description`（i18n 形式が推奨）と `ui` メタデータが存在する
- [ ] i18n 翻訳キーを登録している場合、5 言語すべて（zh-CN / zh-TW / en / ja / ru）をカバーしている
- [ ] 敏感なフィールドには `secret=True` が設定されている

### ドキュメント

- [ ] `README.md` にインストール方法と基本的な使用例が記載されている
- [ ] `README.md` に設定方法（設定ファイルの例 + 環境変数）が記載されている
- [ ] `CHANGELOG.md` にすべての変更履歴が記録されている
- [ ] アダプタはプラットフォームの機能ドキュメントを更新している（サポートする Send タイプ、イベントタイプなど）

### リリース

- [ ] `pyproject.toml` のバージョン番号が更新されている
- [ ] ビルドが成功する：`python -m build`
- [ ] PyPI にアップロード済み：`python -m twine upload dist/*`
- [ ] インストールの検証が成功する：`pip install ErisPulse-xxx && epsdk run`

## 開発モードでのテスト

正式公開前に、ローカルで編集可能なモードでテストすることができます：

```bash
epsdk install -e /path/to/MyModule
# または
pip install -e /path/to/MyModule
```

## よくある質問

### パッケージ名は `ErisPulse-` で始める必要がありますか？

必須ではありませんが、推奨します。これは、PyPI 上で ErisPulse エコシステムのパッケージを識別するのに役立ちます。

### 1つのパッケージで複数のモジュールを登録できますか？

できます。`entry-points` に複数のキー/値を設定できます：

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### 審査にはどのくらい時間がかかりますか？

通常、1〜3営業日で完了します。モジュールストアの「マイモジュール」で検証ステータスを確認できます。

## Docker イメージによるアプリケーションの配布

PyPI に公開するのに適していないアプリケーション（プライベート依存、事前構成が必要な場合）は、**GitHub Container Registry (GHCR)** を使って Docker イメージを公開し、他のユーザーが `docker pull` でワンクリックで起動できるようにすることができます。

### 適用場面

- あなたが**完全なロボットアプリケーション**（モジュール + 設定 + エントリースクリプト）を持っていて、ワンクリックで配布したい
- モジュール/アダプターが**プライベートパッケージ**や特別なインストールフローを必要としており、PyPI には適していない
- **開梱即用**のデプロイメント方式を提供して、ユーザーの使用のハードルを下げたい

### 1. Dockerfile の作成

ErisPulse 公式のイメージをベースに、あなたのモジュールを追加するだけです：

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="モジュール説明" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

モジュールに追加のシステム依存（例：SSH クライアントなど）が必要な場合は、`RUN uv pip install` の後に追加します：

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` には ErisPulse、ErisPulse-Dashboard、Python 実行時環境、uv が含まれており、再度インストールする必要はありません。

### 2. GitHub Actions ワークフローの作成

`.github/workflows/docker-publish.yml` に作成します：

```yaml
name: Docker イメージの公開

on:
  workflow_dispatch:
  push:
    branches:
      - main
    tags:
      - "v*"

permissions:
  contents: read
  packages: write

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository_owner }}/my-bot

jobs:
  docker-publish:
    runs-on: ubuntu-latest

    steps:
      - name: コードのチェックアウト
        uses: actions/checkout@v4

      - name: QEMU の設定 (マルチアーキテクチャ対応)
        uses: docker/setup-qemu-action@v3

      - name: Docker Buildx の設定
        uses: docker/setup-buildx-action@v3

      - name: GitHub Container Registry へのログイン
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Docker メタデータの抽出
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: Docker イメージのビルドとプッシュ
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64,linux/arm64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

> `GITHUB_TOKEN` は GitHub Actions が自動的に提供するため、手動でキーを作成する必要はありません。

### 3. ビルドのトリガー

コードをプッシュするか、タグを打つことで自動的にビルドされます：

```bash
# main ブランチにプッシュしてトリガー
git push origin main

# またはタグを打ってトリガー
git tag v1.0.0
git push origin v1.0.0
```

GitHub リポジトリの **Actions** ページから手動でトリガーすることもできます。

### 4. イメージを公開にする

GHCR のイメージはデフォルトで **private** です。他のユーザーがログインなしでプルできるようにするには、GitHub で公開設定に変更する必要があります：

1. リポジトリにアクセス → **Packages** → 対象の Package をクリック
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. ユーザーの使用

ビルドが完了したら、ユーザーは `docker run` で1行で起動できます：

```bash
docker run -d \
  --name my-bot \
  -p 8000:8000 \
  -v $(pwd)/config:/app/config \
  -e TZ=Asia/Shanghai \
  -e ERISPULSE_DASHBOARD_TOKEN=your-token \
  --restart unless-stopped \
  ghcr.io/<your-username>/my-bot:latest
```

または `docker-compose.yml` を使用します：

```yaml
services:
  my-bot:
    image: ghcr.io/<your-username>/my-bot:latest
    container_name: my-bot
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
    environment:
      - TZ=Asia/Shanghai
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    restart: unless-stopped
```

### Docker Hub への同時公開

ワークフローを拡張して、ログインステップの前に Docker Hub へのログインを追加し、`images` に Docker Hub アドレスを追加します：

```yaml
      - name: Docker Hub へのログイン
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Docker メタデータの抽出
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> `DOCKERHUB_USERNAME` と `DOCKERHUB_TOKEN` は、リポジトリの **Settings → Secrets** に追加する必要があります。

### Docker イメージ vs PyPI 公開

| 特性 | Docker イメージ (GHCR) | PyPI 公開 |
|------|---------------------|-----------|
| 分布方法 | `docker pull` でワンクリック実行 | `pip install` + 手動設定 |
| 適用範囲 | 完全なアプリケーション/ソリューション | 単一のモジュール/アダプター |
| プライベート依存 | 天然にサポート | プライベート PyPI ソースが必要 |
| モジュールストア | 不適切 | モジュールストアに登録可能 |
| マルチアーキテクチャ | amd64/arm64 をサポート | アーキテクチャに依存しない |

2つの方法は互いに矛盾しません。モジュールを PyPI でモジュールストアに公開すると同時に、GHCR で開梱即用の Docker イメージを提供することもできます。

## 次に進む

### 公開前に品質を確保する

- [モジュールテスト（ErisPulse-Testing）](testing.md) — 上記のチェックリストを自動テストで実行
- [モジュールのベストプラクティス](modules/best-practices.md) / [アダプターのベストプラクティス](adapters/best-practices.md) — 公開前のエンジニアリングの仕上げ

### 公開後にユーザーが使いやすいようにする

- [CLI コマンド](../user-guide/cli-reference.md) — ユーザー側の `epsdk install` / `epsdk upgrade` の動作
- [プラットフォーム特性ガイド](../platform-guide/README.md) — アダプター開発者がプラットフォームのドキュメントを維持する場所



### 模块测试（ErisPulse-Testing）

# モジュールテスト（ErisPulse-Testing）

> [!TIP]  
> **この記事を読むタイミング**：独自のモジュールに自動テストを書く場合。必要なければスキップし、他の機能の使用に影響はありません。

[ErisPulse-Testing](https://github.com/ErisPulse/ErisPulse-Testing) は公式のテストツールキットです。  
`TestBot`、テスト用イベントファクトリー、出力メッセージのキャプチャとアサーション機能を提供し、モジュールのテストを普通の pytest のように簡単にできます。

```bash
pip install ErisPulse-Testing
```

> フレームワークの開発期にのみ使用する依存関係、実行時には介入しません。実際のアダプタープラットフォームのスモークテストは、フレームワークリポジトリの `tests/devs/test_adapter.py` を使用してください。

## 速習

```python
import pytest
from ErisPulse.Core.Event.command import command
from ErisPulse_Testing import TestBot, create_command_event

async def test_daily(make_testbot):
    async with make_testbot(prefix="/") as bot:
        @command("daily", cooldown="1d", cooldown_reply="今日已签到")
        async def daily(event):
            await event.reply("签到成功！")

        await bot.dispatch(create_command_event("daily", user_id="123"))
        assert bot.last_reply.text == "签到成功！"

        await bot.dispatch(create_command_event("daily", user_id="123"))
        bot.assert_reply_contains("今天已签到")   # 第二次命中冷却
```

`TestBot` は `async with` で使用することを推奨します：起動時に MockAdapter を登録（すべての出力メッセージをキャプチャ）、イベントの重複除去を無効化、設定の上書きを適用します。終了時にはフレームワークのグローバル状態を自動的にクリーンアップし、テストケース間の汚染を防ぎます。

pytest fixtures として利用可能（インストール後自動的に利用可能）：

- `testbot`：function レベルの標準 TestBot（platform=`test`、前缀 `/`）
- `make_testbot(**kwargs)`：カスタムパラメータのファクトリー（`prefix` / `config` / `platform` / `bot_id` ...）

テストプロジェクトの設定に `asyncio_mode = "auto"`（`[tool.pytest.ini_options]`）を追加することを推奨します。  
または、テストケースに `@pytest.mark.asyncio` を付与してください。

## イベントファクトリー

| 関数 | 説明 |
|------|------|
| `create_message_event(text, user_id=..., group_id=None, ...)` | メッセージイベント；`group_id` が空の場合はプライベートチャット |
| `create_command_event("roll 3", prefix="/")` | コマンドメッセージ（自動的に前缀を追加、既に前缀がある場合は重複しない） |
| `create_notice_event(type, ...)` | 通知イベント（例：`friend_add`） |
| `create_request_event(type, ...)` | 要求イベント（例：友達申請） |
| `create_meta_event("connect", ...)` | meta イベント（`connect` で Bot をオンラインにできる） |

すべてのイベントは uuid を使用して一意の `id` を持つため、フレームワークのイベント重複除去を回避できます。

注意：合成されたイベントには**プラットフォームの元の報文は含まれません**（`event.get_raw()` は空の dict を返します）。グループチャット / プライベートチャットなどの状況を判断するには、`event.is_group_message()` / `event.get_detail_type()` / `event.get_group_id()` などのアクセサを使用してください。raw データを直接読み取らないでください。

## TestBot API

### ディスパッチ

```python
trace = await bot.dispatch(event)          # ディスパッチし、ハンドラが実行されるのを待機して、結果を返す
await bot.dispatch(event, drain=False)     # 交互作用の最初のメッセージ：待機しない（wait_reply ハンドラは長く待機）
await bot.send_message("你好")             # メッセージを送信するショートカット
await bot.reply_as("18", user_id="u1")     # wait_reply ユーザーの返信をシミュレート（自動的に waiter の準備を待つ）
```

`dispatch()` は emit 後にすべての処理中の Task を gather し、返却時に処理が完了します。**テストでは sleep を必要としません**。

### 出力メッセージのアサーション

```python
bot.replies                # 全ての出力メッセージ（SentMessage のリスト）
bot.last_reply.text        # 最後の返信のテキスト
bot.replies_to("123")      # 目標でフィルタリング
bot.clear_replies()        # テスト間の隔離
bot.assert_replied()                       # 出力メッセージが存在する
bot.assert_replied(contains="签到", to="123")
bot.assert_not_replied()                   # 出力メッセージが存在しない
bot.assert_reply_contains("签到成功")       # 指定されたテキストを含む出力メッセージが存在する
await bot.wait_for_reply(timeout=2)        # 異なる返信が現れるのを待つ
```

`SentMessage` のフィールド：`text`（テキストの最初の部分）、`segments`（完全なメッセージセグメント）、  
`target_type` / `target_id` / `bot_id`（送信のコンテキスト）、`has_modifier("at")` など。

### モジュールのロード

```python
await bot.load_module("MyModule")   # 既に登録されたモジュール名（entry-point の発見が完了したフレームワーク sdk.init() が必要）
await bot.load_module(MyModule)     # または BaseModule のサブクラス（自動的に register + load、推奨）
await bot.unload_module("MyModule")
```

`on_load` で登録されたコマンド / イベントハンドラはモジュールに属し、アンロード時に自動的にクリーンアップされます。これにより「アンロード後にコマンドが無効になる」ことを直接アサーションできます。  
注意：文字列形式では**entry-point のスキャンは行われません**（TestBot はフレームワークの発見プロセスを初期化しません）。ソフト依存モジュールをテストする場合は、クラスオブジェクトを直接渡すか、`module.register` した後に名前を渡してください。

### 依存の置換（EP>=2.9.0-dev が必要）

```python
with bot.patch_dependency(get_session, fake_session) as mock:
    await bot.dispatch(create_command_event("query"))
    assert mock.called
```

置換されるのは、コマンド登録表で `Depends(get_session)` で宣言された関数です。`with` の終了時に自動的に元に戻ります。

### 設定の上書き

```python
bot = TestBot(prefix="//", config={
    "ErisPulse.event.command.case_sensitive": False,
    "MyModule.api_key": "test-key",     # モジュールの設定（self.cfg から読み取れる）
})
```

設定はメモリ層に注入され、コマンドの前缀などは即座に更新されます。2点注意：

1. **永続化**：上書きはフレームワークの遅延書き込み戦略（デフォルトで約5秒）に従って cwd の `config/config.toml` に落とされます。テスト対象のプロジェクトリポジトリでは、`config/` を `.gitignore` に追加してください。
2. **モジュール実行時の設定書き戻しとの競合（既知の制限）**：テスト対象のモジュールが `self.cfg = ...`（例：サブスクライブリスト）のように設定を一括で書き戻す場合、この点分の上書きと並存すると、ConfigManager の読み書きの一貫性の問題が発生します。モジュールが一括で読み取る場合、上書きされた値が見えない可能性があります。また、上書きされた値も書き戻し時に一括書き戻しによって上書きされる可能性があります（ErisPulse 2.9.0-dev.2 で修正済み、2.8.x では影響あり）。「実行時に設定を書き戻す」用例では、2.8.x では fixture で一括書き戻し方式で関連設定をリセットすることを推奨します。

## ディスパッチの判定チェーン（「コマンドがなぜ実行されなかったか」を調査する場合；EP>=2.9.0-dev が必要）

`dispatch()` は `DispatchTrace` を返します。これは、今回のディスパッチで経過した各判定ポイントの因果チェーンです：

```python
trace = await bot.dispatch(create_command_event("dailyx", user_id="123"))

trace.verdict        # executed / rejected / dropped / failed / no_match / passed
trace.explain()      # 因果の1行ずつ説明（現在の言語）
trace.command        # 命中のコマンド名（未命中の場合は None）
trace.steps("cooldown")  # フェーズごとに判定記録をフィルタ

trace.assert_executed("daily")  # 実行されたことをアサーション（失敗時は因果チェーンを含む）
trace.assert_rejected()         # 権限系の判定で拒否されたことをアサーション
trace.assert_dropped()          # クールダウンなどで静かにドロップされたことをアサーション
trace.assert_no_match()         # コマンドが一致しなかったことをアサーション
```

判定のカバー範囲：コマンドのテキスト判定、コマンドの一致判定（一致しなかった場合は類似語の提案）、作用域、ユーザー ACL、オーナーのチェック、権限関数、クールダウンによるドロップ、パラメータの解析、実行結果、ミドルウェアによる拒否。

本番環境でも、フレームワーク内に `ErisPulse.Core.Event.trace`（`start_dispatch_trace()` / `format_dispatch_trace()`）が用意されており、判定チェーンの収集とレンダリングが可能です。

## 次のステップ

### テストで「コマンドが実行されなかった」問題が発生した場合

### テストが通って、配信の準備が整った場合

- [モジュールの基本概念](modules/core-concepts.md) — モジュールのアーキテクチャと設定宣言の詳細を補完
- [配布とモジュールストアのガイド](publishing.md) — PyPI とモジュールストアへの配布の完全なプロセス



### CLI 命令参考

# CLI コマンドリファレンス

> [!TIP]
> **このドキュメントを参照すべきとき**：`epsdk` コマンドの引数を忘れたとき、コンポーネント管理をスクリプトに組み込みたいとき、run / stop / restart の挙動を制御したいときに参照してください。日常的に `init` / `install` / `run` しか使わない場合は、次の一点だけ覚えていれば十分です：`epsdk <コマンド> --help` でいつでも引数の説明を確認できるので、本文を通読する必要はありません。

`epsdk` は ErisPulse のコマンドラインツールです：プロジェクトの初期化、モジュールとアダプターのインストール / アップグレード、コンポーネントの対話式設定、ボットの実行と停止、環境の診断が、すべてこの 1 つのコマンドで行えます。

> **ヒント**：`epsdk`（コマンドなし）のメインヘルプはカテゴリごとにグループ化して表示されます：**プロジェクト**（init / create / run）、**コンポーネント管理**（install / uninstall / upgrade / list / list-remote / types）、**設定と診断**（config / doctor / i18n）、**その他**（self-update / version）。

---

## パッケージ管理コマンド

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `install` | `i`, `add` | `[package]... [--upgrade/-U] [--pre] [-e PATH] [--user] [--no-deps] [-t DIR] [--index-url URL] [--extra-index-url URL] [--no-cache-dir] [-r FILE] [-c FILE] [--force-reinstall] [--ignore-installed] [--compile/--no-compile] [--prefix DIR] [--src DIR] [--config-settings SETTINGS] [--no-binary FORMAT] [--only-binary FORMAT] [--prefer-binary] [--build-isolation/--no-build-isolation] [--upgrade-strategy {eager,only-if-needed,to-satisfy-only}] [--break-system-packages] [--no-uv]` | モジュール/アダプターのインストール |
| `uninstall` | `rm`, `remove` | `<package>... [--no-uv]` | モジュール/アダプターのアンインストール |
| `upgrade` | `up` | `[package]... [--force/-f] [--pre] [--no-uv]` | 指定モジュールまたはすべてをアップグレード |
| `self-update` | `su`, `update` | `[version] [--pre] [--force/-f] [--no-uv]` | SDK 自身を更新 |

## 診断コマンド

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `doctor` | `diag` | `[--verbose] [--fix]` | 環境を診断してヘルスレポートを出力。`--fix` は自動修復を試みます |

### install

ErisPulse のモジュールまたはアダプターパッケージをインストールします。パッケージ名を指定しない場合は対話式インストール画面に入ります。

**エイリアス：** `i`, `add`

> **uv プロジェクト連携**（2.11.1+）：uv 管理下のプロジェクト内（`uv.lock` または `[tool.uv]` が存在する場合）では、
> `install` / `upgrade` / `uninstall` が自動的に `uv add` / `uv remove` へ切り替わります——依存関係は `pyproject.toml` と `uv.lock` に同期して書き込まれ、
> `uv sync` で epsdk がインストールしたコンポーネントが消えることはなくなります。失敗時は自動的に uv pip / pip 経路へフォールバックします。
> `--user` など uv が対応していない引数は直接 pip を使用します。ターゲット環境の解決順序：
> `ERISPULSE_PYTHON` → `UV_PROJECT_ENVIRONMENT` → プロジェクトの `.venv` → `UV_PYTHON` →
> `VIRTUAL_ENV` → 現在のインタープリター（`epsdk doctor` で完全な決定チェーンを確認できます）。

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `[package]...` | | インストールするパッケージ名。複数指定可能 |
| `--upgrade` | `-U` | インストール時に最新バージョンへアップグレード |
| `--pre` | | プレリリース版のインストールを許可 |
| `--editable` | `-e` | 編集可能モードでインストール（パスの指定が必要） |
| `--user` | | ユーザーの site-packages ディレクトリにインストール |
| `--no-deps` | | 依存関係をインストールしない |
| `--target` | `-t` | 指定したディレクトリにインストール |
| `--index-url` | | PyPI ミラーの URL を指定 |
| `--extra-index-url` | | 追加の PyPI ミラー URL（複数回指定可能） |
| `--no-cache-dir` | | キャッシュを無効化 |
| `--requirement` | `-r` | requirements ファイルからインストール |
| `--constraint` | `-c` | 制約ファイルからインストール |
| `--force-reinstall` | | 強制的に再インストール |
| `--ignore-installed` | | インストール済みパッケージを無視 |
| `--compile` | | インストール後に .pyc ファイルをコンパイル |
| `--no-compile` | | インストール後に .pyc ファイルをコンパイルしない |
| `--prefix` | | 指定したプレフィックスディレクトリにインストール |
| `--src` | | 編集可能インストール時に使用するソースディレクトリ |
| `--config-settings` | | ビルドバックエンドに渡す設定（複数回指定可能） |
| `--no-binary` | | バイナリパッケージを使用しないよう制限（形式は `:all:` など） |
| `--only-binary` | | バイナリパッケージのみ使用するよう制限（形式は `:all:` など） |
| `--prefer-binary` | | バイナリパッケージを優先選択 |
| `--build-isolation` | | ビルド分離を有効化 |
| `--no-build-isolation` | | ビルド分離を無効化 |
| `--upgrade-strategy` | | アップグレード戦略：`eager`、`only-if-needed`、`to-satisfy-only` |
| `--break-system-packages` | | システムパッケージマネージャーが管理する Python パッケージの変更を許可 |
| `--no-uv` | | uv の代わりに pip を使用 |

**例：**

```bash
# 単一モジュールをインストール
epsdk install Weather

# 複数モジュールをインストール
epsdk install Yunhu Weather

# ミラーからインストールしてアップグレード
epsdk install Weather -U --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 編集可能モードでインストール（開発モード）
epsdk install -e ./my-adapter
```

### uninstall

インストール済みの ErisPulse モジュールまたはアダプターパッケージをアンインストールします。パッケージ名を指定しない場合は対話式アンインストール画面に入ります。

**エイリアス：** `rm`, `remove`

**引数：**

| 引数 | 説明 |
|------|------|
| `<package>...` | アンインストールするパッケージ名。複数指定可能 |
| `--no-uv` | uv の代わりに pip を使用 |

**例：**

```bash
# 単一モジュールをアンインストール
epsdk uninstall Weather

# 複数モジュールをアンインストール
epsdk uninstall Yunhu Weather
```

### upgrade

インストール済みの ErisPulse コンポーネントをアップグレードします。パッケージ名を指定しない場合は、対話式ですべてをアップグレードします。

**エイリアス：** `up`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `[package]...` | | アップグレードするパッケージ名。複数指定可能 |
| `--force` | `-f` | 確認をスキップして強制アップグレード |
| `--pre` | | プレリリース版へのアップグレードを許可 |
| `--no-uv` | | uv の代わりに pip を使用 |

**例：**

```bash
# すべてのパッケージをアップグレード
epsdk upgrade

# 指定パッケージをアップグレード
epsdk upgrade Weather

# 強制アップグレード（確認をスキップ）
epsdk upgrade -f
```

### self-update

ErisPulse SDK 自身を最新バージョンに更新します。

**エイリアス：** `su`, `update`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `[version]` | | 更新するターゲットのバージョン番号を指定 |
| `--pre` | | プレリリース版への更新を許可 |
| `--force` | `-f` | 確認をスキップして強制更新 |
| `--no-uv` | | uv の代わりに pip を使用 |

**例：**

```bash
# 最新安定版に更新
epsdk self-update

# 指定バージョンに更新
epsdk self-update 1.2.3

# プレリリース版を許可
epsdk self-update --pre

# 強制更新
epsdk self-update -f
```

> [!NOTE]
> `uv tool install ErisPulse` でインストールした場合、このコマンドは自動的に `uv tool upgrade ErisPulse` へ切り替わります（バージョン指定時は `uv tool install ErisPulse==<バージョン> --force`）。pip で直接ツール環境をアップグレードすると、その変更は uv のマニフェスト復元によって消し去られてしまいます。
> Windows での更新は新しいコンソールウィンドウで行われます：現在の CLI はツール環境のファイルロックを解除するために先に終了する必要があり、ウィンドウに完了が表示されたらターミナルを開き直してください。

---

## 情報照会コマンド

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `list` | `l`, `ls` | `[--type/-t {modules,adapters,all}] [--outdated/-o]` | インストール済みコンポーネントの一覧表示 |
| `list-remote` | `lsr` | `[--type/-t {modules,adapters,all}] [--refresh/-r]` | リモートで利用可能なコンポーネントの一覧表示 |
| `version` | `ver` | | SDK と Python のバージョン情報を表示（`-V` と同等） |

### list

インストール済みの ErisPulse モジュールとアダプターを一覧表示します。

**エイリアス：** `l`, `ls`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `--type` | `-t` | タイプを指定：`modules`、`adapters`、`all`（デフォルト） |
| `--outdated` | `-o` | アップグレード可能なパッケージのみ表示 |

**例：**

```bash
# インストール済みのすべてのコンポーネントを一覧表示
epsdk list

# モジュールのみ一覧表示
epsdk list -t modules

# アダプターのみ一覧表示
epsdk list -t adapters

# アップグレード可能なパッケージのみ表示
epsdk list -o
```

### list-remote

リモートリポジトリで利用可能な ErisPulse モジュールとアダプターを一覧表示します。

**エイリアス：** `lsr`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `--type` | `-t` | タイプを指定：`modules`、`adapters`、`all`（デフォルト） |
| `--refresh` | `-r` | リモートパッケージリストのキャッシュを強制的に更新 |

**例：**

```bash
# リモートで利用可能なすべてのコンポーネントを一覧表示
epsdk list-remote

# リモートのモジュールのみ一覧表示
epsdk list-remote -t modules

# キャッシュを強制更新してから一覧表示
epsdk list-remote -r
```

---

## 設定コマンド

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `config` | `cfg`, `conf` | `[name] [--list/-l] [--json]` | アダプター/モジュールの宣言型設定項目を対話式で設定 |

### config

アダプター/モジュールの宣言型設定項目を対話式で入力します。ウィザードはアダプター/モジュールが宣言する設定クラス（`ConfigClass` / `AccountConfigClass`）によって駆動され、フォームの自動生成と検証が行われるため、config.toml を手書きする必要はありません。

アダプターはさらにマルチアカウント（bot アカウント）管理に対応しています：アカウントの追加/編集/削除、および有効/無効の切り替えです。

**エイリアス：** `cfg`, `conf`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `[name]` | | ターゲット名（アダプターのプラットフォーム名またはモジュール名）。空欄で対話選択へ |
| `--list` | `-l` | すべてのターゲットの設定状態のみ一覧表示（ウィザードには入りません） |
| `--json` | | すべてのターゲットとその設定状態を JSON で出力（CI / スクリプト用）。ウィザードには入りません |

**例：**

```bash
# すべてのアダプター/モジュールの設定状態を確認
epsdk config --list

# 設定状態を JSON で出力（CI / スクリプト用）
epsdk config --json

# 対話式でターゲットを選択して設定
epsdk config

# 指定したアダプターを直接設定
epsdk config yunhu

# 指定したモジュールを直接設定
epsdk config MyModule
```

**説明：**

- 設定状態は 4 段階に分かれます：`準備完了`（検証通過）、`未完成`（必須項目の欠落または検証失敗）、`未設定`（一度も生成されていない）、`設定なし`（ターゲットが設定クラスを宣言していない）
- フィールド値には出所が表示されます：既存の設定では `（現在:値）` と表示され、未設定の場合は schema のデフォルト値が `（デフォルト:値）` と表示されます。Enter キーを押すだけでその値が保持されます
- シークレット系フィールド（`secret` を宣言）は入力時にエコーバックされず、Enter キーで設定済みの値を保持します
- 対話選択モードでは、個々のウィザードが終了すると選択メニューに戻ります（状態は更新済み）。複数のターゲットを連続して設定でき、空欄入力で終了します
- グローバルフォームの検証に失敗し、再入力を断念した場合、そのウィザードは中断され、設定は一切書き込まれません（「有効だが設定が不完全」という中途半端な状態の発生を防ぎます）
- 保存すると即座に `config/config.toml` に書き込まれ、Dashboard と実行中の SDK のどちらからでも参照できます。実行中のアダプターで新しいアカウント設定を適用する必要がある場合は、プロセスを再起動すれば OK です
- `epsdk install`（対話式インストール）と `epsdk init` でアダプターのインストールに成功した後、設定宣言が検出されると自動的にこのウィザードへ案内します。コマンドラインでパッケージ名を直接指定してインストールした場合は、設定に関するヒントの表示のみ行います

---

## 実行制御コマンド

> [!TIP]
> `epsdk run` はプロジェクトディレクトリ内の `.venv` 仮想環境を自動検出して使用し、ボットを実行します
> （`ERISPULSE_PYTHON` 環境変数でインタープリターを明示的に指定することもできます）。`epsdk install` /
> `uninstall` / `upgrade` / `list` も同様にプロジェクトの仮想環境に対して作用します。

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `run` | `r` | `[script] [--reload] [--strict/--no-strict]` | 指定したスクリプトまたは SDK を実行 |
| `stop` | — | `[--force] [--pid PID]` | 実行中のインスタンスを停止（`epsdk run` で起動されたもの） |
| `restart` | — | `[--force] [--pid PID]` | 実行中のインスタンスを再起動（停止後、元の引数で再起動） |

### run

ErisPulse プロジェクトのスクリプトを実行するか、SDK を直接起動します。ホットリロードモードに対応しています。

**エイリアス：** `r`

**引数：**

| 引数 | 説明 |
|------|------|
| `[script]` | 実行するスクリプトファイル。指定しない場合は SDK を実行 |
| `--reload` | ホットリロードモードを有効化：ファイルの変更を監視し、コンポーネント単位のコードホットリロードを自動的にトリガーします（プロセス全体の再起動は不要）。デフォルトでは `.venv`/`.git` などのディレクトリを無視し（`ErisPulse.framework.watch_ignore_dirs` で設定可能）、プラグインディレクトリはプラグイン用ホットリロード watcher が正確に処理します |
| `--strict` / `--no-strict` | 厳格モードを一時的に有効 / 無効化（今回のみ有効、設定には書き込まれません）。デフォルトは `ErisPulse.framework.strict_mode` に従います |

**例：**

```bash
# SDK を直接実行
epsdk run

# 指定したスクリプトファイルを実行
epsdk run main.py

# ホットリロードモードで実行（ファイル変更でコードレベルのホットリロードを自動トリガー）
epsdk run main.py --reload

# SDK のホットリロードモード
epsdk run --reload

# 一時的な厳格モード：起動前セルフチェックに失敗したら終了し、フレームワークの厳格レベルは今回限り最低 1 に引き上げられます
epsdk run main.py --strict

# 一時的な寛容モード（設定で strict_mode が有効でも、今回はとりあえず動かしたい場合）
epsdk run main.py --no-strict
```

**起動前セルフチェック：** `run` は起動前に `config/config.toml` の解析可能性と、インストール済みコンポーネントの必須設定の完全性を素早くチェックします。厳格性はデフォルトで `ErisPulse.framework.strict_mode` に従います（0 以外のときはチェック失敗で終了、0 のときは警告のみで続行）。設定ファイルが存在しない場合は正常な初回起動と見なされ、通知のみで失敗とは判定されません。`--strict` で一時的に有効化：プリチェックに失敗したら終了し、同時にフレームワークの厳格レベルを今回限り最低 1 に引き上げます（不適合コンポーネントはスキップ。`ERISPULSE_FRAMEWORK_STRICT_MODE` 環境変数を通じて実行プロセスに伝達され、設定ファイルには書き込まれません）。`--no-strict` はその逆で、一時的に寛容側へ切り下げます。セルフチェック自体に異常が起きた場合は自動的にスキップされ、ネットワークプローブは含まれないため、起動をブロックすることはありません。

> **`--reload` のスーパーバイズ構造**（2.11.1 以降）：`epsdk run --reload` は「スーパーバイザープロセス + リロード worker 子プロセス」構成で動作します。`.py` ファイルの保存でトリガーされるホットリロードは、すべて worker 内で完結します（排他直列・ストーム統合）。モジュール側の構文エラーは全体プリチェックで拒否され、旧インスタンスがサービスを継続します。`sdk.hard_restart()` のとき worker は終了コード 42 で終了し、スーパーバイザープロセスが理由を表示した後、自動的にまったく新しい worker を立ち上げ直します——フレームワーク本体のアップグレード後、新しいコードが即座に有効になります。

### stop

実行中の ErisPulse インスタンス（`epsdk run` で起動され、同一プロジェクトディレクトリ内で実行されているもの）を停止します。
`run` は起動時にスーパーバイザープロセスの PID、現在のフレームワーク子プロセスの PID、元の起動コマンドを
`.erispulse/runtime.json` に書き込み、`stop` はこれに基づいてインスタンスを特定します。

**停止順序：** POSIX ではまずスーパーバイザープロセスに SIGINT を送信します（Ctrl+C と同じグレースフルな終了処理パス——
finally チェーンがフレームワーク子プロセスを自動終了させます）。タイムアウト時には SIGTERM / SIGKILL へと段階的に引き上げます。Windows には
プロセスシグナルのセマンティクスがないため、先にフレームワーク子プロセスを終了させてからスーパーバイザープロセスを終了させます（スーパーバイザーが強制終了をクラッシュと誤認して
再起動してしまうのを防ぐため）。

**引数：**

| 引数 | 説明 |
|------|------|
| `--force` | グレースフル停止をスキップし、直接強制終了します |
| `--pid PID` | 対象プロセスの PID を直接指定します（実行状態ファイルを上書き。非標準の起動方法用） |

**例：**

```bash
# 現在のプロジェクトの実行インスタンスを停止
epsdk stop

# 強制終了
epsdk stop --force
```

### restart

実行中の ErisPulse インスタンスを再起動します：`stop` と同じセマンティクスで停止した後、状態ファイルに記録された
**元の起動コマンド**で再起動します（フォアグラウンドで現在のターミナルを引き継ぎ、新しいインスタンスが新しい実行状態ファイルを書き込みます）。

**コンテナ内インスタンス（PID 1）**：状態ファイルに記録されたインスタンスがコンテナのメインプロセスである場合（`pid == 1`。公式
イメージの `CMD ["epsdk", "run"]` など）は、終了しての再起動は利用できません——PID 1 が終了するとコンテナも終了するためです。この場合、
代わりにフレームワークプロセスへ `SIGUSR1` を送信し、**プロセス内ホットリスタート**（`sdk.restart()`）をトリガーします：
モジュールとアダプターのコードレベルのホットリロードが行われ、`ep i` で新しくインストールしたアダプターが即座に有効になり、コンテナはオンラインを維持します。プロセス全体の再起動
（フレームワーク自体の更新、構造的な設定変更）が必要な場合は、コンテナを再起動してください（`docker restart <コンテナ>`）。詳細は
[デプロイ → コンテナ内再起動](deployment.md#コンテナ内再起動pid-1-インスタンス) を参照してください。

**引数：** `stop` と同じ（`--force` / `--pid PID`）。

**例：**

```bash
# グレースフル再起動（pip でアダプター/モジュールをアップグレードした後にコードを反映させます。実行中のモジュールは
# sdk.reload_module / sdk.adapter.reload によるコードレベルのホットリロードも利用でき、再起動は不要です）
epsdk restart
```

> [!NOTE]
> `python main.py` のように `epsdk run` を経由しない起動方法は、実行状態ファイルを書き込みません——その種の
> プロセスはシステムツールで管理するか、`epsdk stop --pid <PID>` で PID を指定してください。

---

## プロジェクト管理コマンド

| コマンド | 別名 | パラメータ | 説明 |
|------|------|------|------|
| `init` | — | `[path] [--project-name/-n <name>] [--path <dir>] [--adapter/-a <name>] [--quick/-q] [--force/-f] [--here] [--no-uv] [--no-venv]` | ErisPulse プロジェクトを初期化します。 |
| `create` | — | `{module,adapter,cli,driver,pack} [--name/-n <name>] [--description/-d <desc>] [--author/-a <name>] [--email/-e <mail>] [--homepage <url>] [--output/-o <dir>] [--force/-f] [--local] [--driver-category <storage\|client\|server>]` | モジュール/アダプター/CLI 拡張/ドライバーのスケルトンを作成します。`pack` はローカルプラグインを公開可能なプロジェクトに変換します。 |

### init

新しい ErisPulse プロジェクトを初期化します。対話型とクイックモードをサポートし、2.8.4 以降では `pyproject.toml`（依存関係リスト）、オプションでプロジェクト用の `.venv` 仮想環境を作成し、フレームワークとアダプターをインストールできます。また、**任意のディレクトリ**を指定することも可能です。

**パラメータ：**

| パラメータ | 短パラメータ | 説明 |
|------|--------|------|
| `[path]` | | 目標パス（`../apps/mybot` のように親ディレクトリを含むことも可能；単純な名前は `--project-name` と同等） |
| `--project-name` | `-n` | プロジェクト名 |
| `--path` | | プロジェクトの親ディレクトリ（`-n` と組み合わせて作成位置を指定） |
| `--adapter` | `-a` | 事前にインストールするアダプターを指定（複数渡すか、カンマ区切りで指定可能）；このパラメータを渡すとアダプターの問い合わせと選択をスキップします |
| `--quick` | `-q` | 対話式ガイドをスキップするクイックモード（デフォルトでは `.venv` を作成し、依存関係をインストールします） |
| `--force` | `-f` | 既存の設定ファイルを強制的に上書きします |
| `--here` | | 現在のディレクトリで初期化し、サブディレクトリを作成しません |
| `--no-uv` | | uv の代わりに pip を使用します |
| `--no-venv` | | 仮想環境の作成と依存関係のインストールをスキップします |

**例：**

```bash
# 対話式初期化
epsdk init

# クイック初期化（`my_bot/` を作成し、`pyproject.toml` と `.venv` を含む）
epsdk init -q -n my_bot

# クイック初期化と事前インストール（対話なし、スクリプト / CI 環境）
epsdk init -q -n my_bot --adapter yunhu,telegram

# 任意のディレクトリで初期化（`../apps/mybot`）
epsdk init ../apps/mybot

# 親ディレクトリとプロジェクト名を組み合わせる
epsdk init -n my_bot --path ../apps

# 既存の設定を強制的に上書き
epsdk init -f

# 現在のディレクトリで初期化
epsdk init --here -n my_bot

# プロジェクト構造のみ生成し、仮想環境は作成しない
epsdk init --no-venv -n my_bot
```

init の出力：`main.py`、`pyproject.toml`（依存関係リスト）、`config/config.toml` と `config.full.example`、`config/ssl/`、`logs/`、`.gitignore`、`README.md`；仮想環境を作成する場合は `.venv` を生成し、`erispulse` と選択したアダプターをインストールします。

> [!NOTE]
> `.gitignore` はグループ化されたテンプレートです：Python のバイトコードとビルド成果物、仮想環境と `.env`、ツールのキャッシュ、エディタとシステムファイルを除外し、**実行時の `config/` と `logs/` ディレクトリを全体的に除外**します。`config.toml` にはアダプターのトークンなどの機密情報が含まれているため、リポジトリに含めないことを推奨します。共有可能な設定の骨格は `config.full.example` を使用してください。

> [!WARNING]
> **`uv run epsdk run` を使用してロボットを実行しないでください**。`uv run` は `pyproject.toml` がないディレクトリで実行すると**一時的な隔離環境**を作成します。その中で `epsdk install` でインストールしたアダプターは永続化されません。プロジェクトディレクトリ内で `epsdk run` を使用してください（自動的にプロジェクトの `.venv` を使用します）。または、仮想環境を事前にアクティベートしてから実行してください。

### create

ErisPulse のモジュール、アダプター、CLI 拡張、またはドライバーのスケルトンプロジェクトを作成します。`pack` サブコマンドはローカルプラグイン（`plugins/` ディレクトリ）を公開可能な標準プロジェクトに変換します。`driver` はドライバーのカテゴリを二段階で選択できます：`storage` はストレージドライバーのスケルトンを生成し、`client` / `server` は現在開発中です（現在は選択肢に表示されず、プロジェクトは生成されません）。

**パラメータ：**

| パラメータ | 短パラメータ | 説明 |
|------|--------|------|
| `{module,adapter,cli,driver,pack}` | | 作成するタイプ：`module` / `adapter` / `cli`（CLI 拡張コマンド）/ `driver`（ドライバー）/ `pack`（プラグインをプロジェクトに変換） |
| `--name` | `-n` | プロジェクト名（PascalCase） |
| `--description` | `-d` | プロジェクトの説明 |
| `--author` | `-a` | 作者名 |
| `--email` | `-e` | 作者のメールアドレス |
| `--homepage` | | プロジェクトのホームページ URL |
| `--output` | `-o` | 出力ディレクトリ（デフォルトは現在のディレクトリ） |
| `--force` | `-f` | 既存のディレクトリを強制的に上書きします |
| `--local` | | ローカルプラグインを作成します（`module` / `adapter` で使用可能）：`plugins/<name>/` パッケージ構造を生成し、ビルドとインストールを省略します |
| `--driver-category` | | ドライバーのカテゴリ（`driver` で使用可能）：`storage`（使用可能）/ `client` / `server`（開発中）；省略時は対話で選択します |

**例：**

```bash
# 対話式作成（タイプを選択し、情報を入力）
epsdk create

# モジュールプロジェクトを直接作成
epsdk create module -n MyModule

# ローカルプラグインを作成します（プロジェクトの `plugins/` ディレクトリに配置され、起動時に自動的に検出されます）
epsdk create module -n MyModule --local

# ローカルアダプターのプラグインを作成します（同上、ビルドとインストールを省略）
epsdk create adapter -n MyAdapter --local

# アダプターのプロジェクトを直接作成します
epsdk create adapter -n MyAdapter

# CLI 拡張プロジェクトを作成します（Command サブクラス + `erispulse.cli.commands` エントリポイント + オフラインテスト）
epsdk create cli -n MyCommand

# ストレージドライバーのプロジェクトを作成します（四つの構成要素 + register + `erispulse.driver.storage` エントリポイント + オフラインテスト）
epsdk create driver -n MyStorage --driver-category storage

# ローカルプラグインを公開可能なプロジェクトに変換します（対話でプラグインを選択 → 元情報の補完 → 標準プロジェクトの生成）
epsdk create pack

# 完全なパラメータ
epsdk create module -n MyModule -d "モジュールの説明" -a "作者" -e "mail@example.com"

# 出力ディレクトリを指定します
epsdk create module -n MyModule -o ./projects

# 既存のディレクトリを強制的に上書きします
epsdk create module -n MyModule -f
```

---

## 言語コマンド

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `i18n` | `language`, `lang` | `[lang] [--list/-l]` | CLI の表示言語を表示または切り替え |

### i18n

現在の CLI の言語を表示、対応言語の一覧表示、表示言語の切り替えを行います。引数を指定しない場合は対話式選択画面に入ります。

**エイリアス：** `language`, `lang`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `[lang]` | | 切り替える言語コード（例：`zh-CN`、`en`、`ja`、`ru`） |
| `--list` | `-l` | 対応しているすべての言語を一覧表示 |

**例：**

```bash
# 対話式で言語を選択
epsdk i18n

# 英語に切り替え
epsdk i18n en

# 日本語に切り替え
epsdk i18n ja

# 対応しているすべての言語を一覧表示
epsdk i18n --list
```

---

## 型スタブコマンド

| コマンド | エイリアス | 引数 | 説明 |
|------|------|------|------|
| `types` | `t`, `stub` | `[--output/-o <path>] [--force] [--adapters-only] [--modules-only]` | IDE 補完を有効にするための型スタブファイルを生成 |

### types

インストール済みの ErisPulse モジュールとアダプターをスキャンし、それぞれに `.pyi` 型スタブファイルを生成します。これにより、IDE で正確なコード補完と型チェックのサポートが得られます。

**エイリアス：** `t`, `stub`

**引数：**

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `--output` | `-o` | 出力パス（デフォルトは現在のディレクトリの `ep-stubs/`） |
| `--force` | | 既存のスタブファイルを強制上書き |
| `--adapters-only` | | アダプターの型スタブのみ生成 |
| `--modules-only` | | モジュールの型スタブのみ生成 |

> **注意：** `--adapters-only` と `--modules-only` は相互に排他で、同時に指定した場合は後者が有効になります。

**例：**

```bash
# インストール済みのすべてのモジュールとアダプターの型スタブを生成
epsdk types

# アダプターのスタブのみ生成
epsdk types --adapters-only

# 指定したディレクトリに出力
epsdk types -o ./typings

# 既存のファイルを強制上書き
epsdk types --force
```

---

## グローバル引数

以下の引数はすべてのコマンドに適用されます：

| 引数 | 短い引数 | 説明 |
|------|--------|------|
| `--help` | `-h` | ヘルプ情報を表示 |
| `--version` | `-V` | バージョン情報を表示 |
| `--verbose` | `-v` | 詳細な出力を表示（`-vv`/`-vvv` のように重ね指定可能） |
| `--no-color` | | カラー出力を無効化（CI / ログ収集に適する） |
| `--no-banner` | | 起動 Banner をスキップ（スクリプト呼び出し / CI 向け。非対話ターミナルと `ERISPULSE_NO_BANNER=1` の場合は自動的にサイレント化） |
| `--yes` | `-y` | すべての対話プロンプトを自動確認（非対話実行） |

---

## 環境診断

### doctor

> [!NOTE]
> このコマンドには ErisPulse **2.7.0+** が必要です。

現在の CLI 実行環境を診断し、ヘルスレポートを出力します。「なぜインストールできない / 接続できない」種の問題の切り分けに使用します。

| 引数 | 説明 |
|------|------|
| `--verbose` | 詳細な診断情報を表示 |
| `--fix` | 診断後に修復可能な問題の自動修復を試みます |

**チェック項目**：
- **Python**：インタープリターのバージョンとパス
- **インストールバックエンド**：`uv` と `pip` のどちらを使用するか
- **ターゲットインタープリター**：パッケージが実際にインストールされるターゲットの Python 環境
- **設定ファイル**：`config/config.toml` が存在するかどうか
- **コンポーネント設定**：インストール済みコンポーネントの宣言型設定の完全性（「インストールしたのに動かない」の多くは必須項目の欠落が原因）
- **設定汚染**（2.11.1+）：過去のアップグレードで残った残留キー（旧バージョンのランタイムがバインドしていたシャドウ状態キーや、遊離した設定セクション）をスキャンし、検出次第通知します
- **PyPI 接続性**：PyPI にアクセスできるか（検出されたコンポーネント数も表示）
- **システムプロキシ**：プロキシが検出されたかどうか

**自動修復（`--fix`）**：
- `config.toml` が存在しない → 現在の言語に応じた初期設定ファイルを生成（`init` によるプロジェクト作成と同じソース）
- コンポーネント設定の「未完成」 → 対話式設定ウィザードを 1 つずつ起動して必須項目を補完（非対話環境では `epsdk config <名前>` の使用を促すヒントを表示）
- 設定汚染の残留キー → 出所を明示した上で確認を経て削除（tomlclass のロスレス経路。コメントと順序は保持）
- Python バージョンが低すぎる、PyPI にアクセスできないなど人手の介入が必要な問題 → 行動提案のみ出力

```bash
# 環境診断を実行
epsdk doctor

# エイリアスを使用
epsdk diag

# 診断して自動修復を試みる
epsdk doctor --fix
```

---

## 対話式インストール

`epsdk install` をパッケージ名を指定せずに実行すると、対話式インストールに入ります：

```bash
epsdk install
```

対話画面で提供されるもの：
1. アダプターの選択
2. モジュールの選択
3. カスタムインストール

## 一般的使い方

### モジュールのインストール

```bash
# 単一のモジュールをインストール
epsdk install Weather

# 複数のモジュールをインストール
epsdk install Yunhu Weather

# モジュールをアップグレード
epsdk install Weather -U
```

### コンポーネントの一覧表示

```bash
# すべてのコンポーネントを一覧表示
epsdk list

# アダプターのみを一覧表示
epsdk list -t adapters

# アップグレード可能なコンポーネントのみを一覧表示
epsdk list -o

# リモートで利用可能なコンポーネントを確認
epsdk list-remote
```

### コンポーネントのアンインストール

```bash
# 単一のコンポーネントをアンインストール
epsdk uninstall Weather

# 複数のコンポーネントをアンインストール
epsdk uninstall Yunhu Weather
```

### コンポーネントの設定

```bash
# 設定状態を表示
epsdk config --list

# 対象の設定を選択してインタラクティブに設定
epsdk config

# 指定のアダプターを設定
epsdk config yunhu
```

### コンポーネントのアップグレード

```bash
# すべてのコンポーネントをアップグレード
epsdk upgrade

# 指定のコンポーネントをアップグレード
epsdk upgrade Weather

# 強制的にアップグレード
epsdk upgrade -f
```

### プロジェクトの実行

```bash
# 通常の実行
epsdk run main.py

# ホットリロードモード
epsdk run main.py --reload
```

### 言語の切り替え

```bash
# 言語を選択するインタラクティブモード
epsdk i18n

# 英語に直接切り替え
epsdk i18n en

# 対応言語の一覧表示
epsdk i18n --list
```

### タイプのstubの生成

```bash
# すべてのタイプのstubを生成
epsdk types

# モジュールのタイプのstubのみを生成
epsdk types --modules-only
```

### プロジェクトの初期化

```bash
# インタラクティブに初期化
epsdk init

# クイック初期化
epsdk init -q -n my_bot
```

### フレームワークの作成

```bash
# インタラクティブに作成（タイプの選択と情報を入力）
epsdk create

# Moduleプロジェクトを直接作成
epsdk create module -n MyModule

# Adapterプロジェクトを直接作成
epsdk create adapter -n MyAdapter

# CLI拡張 / ストレージドライバーのプロジェクトを作成
epsdk create cli -n MyCommand
epsdk create driver -n MyStorage --driver-category storage

# 完全なパラメータ
epsdk create module -n MyModule -d "モジュールの説明" -a "作者" -e "mail@example.com"

# 既存のディレクトリを上書き
epsdk create module -n MyModule -f
```

## 次のステップ

- **コンポーネントをインストールしたら設定を入力**：`epsdk config` の対話式ウィザードを使うか、[設定ファイルの説明](configuration.md) を参照して手動編集
- **コードを書き終えたら IDE 補完が欲しい**：`epsdk types` を実行します。詳細は [型スタブの生成](../getting-started/ide-completion.md) を参照
- **ボットが動かない**：まず `epsdk doctor` で環境を診断し（[環境診断](#環境診断) を参照）、長期デプロイが必要な場合は [デプロイガイド](deployment.md) を参照してください



======
API 参考
======


### 适配器系统 API

# アダプターシステム API

> [!TIP]
> **このドキュメントを読むべきケース**：アダプターの管理（インスタンスの取得、起動・停止、Bot のオンライン状態の確認）、Send DSL によるメッセージ送信、ミドルウェアの登録、またはアダプターへの Bot ステータス報告（meta イベント）の実装が必要な場合に本文をご参照ください。該当しない場合はスキップしてください。

このドキュメントでは、ErisPulse アダプターシステムの API について詳しく説明します。

## Adapter マネージャー

### アダプターの取得

```python
from ErisPulse import sdk

# 名前でアダプターを取得
adapter = sdk.adapter.get("platform_name")

# または、属性で直接アクセスすることもできます
adapter = sdk.adapter.platform_name
```

### アダプターイベントリスナーの使用
> 通常は、イベントの監視/処理には`Event`モジュールを使用することをお勧めします。
>
> また、`Event`モジュールは強力なラッパーを提供しており、モジュール開発にさらに便利さをもたらします。

```python
# OneBot12 標準イベントをリッスン
@sdk.adapter.on("message")
async def handle_message(event):
    pass

# 特定プラットフォームの標準イベントをリッスン
@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass

# プラットフォームのネイティブイベントをリッスン
@sdk.adapter.on("raw_event", raw=True, platform="yunhu")
async def handle_raw_event(data):
    pass
```

### アダプターの管理

```python
# すべてのプラットフォームを取得
platforms = sdk.adapter.platforms

# アダプターが存在するかどうかを確認
exists = sdk.adapter.exists("platform_name")

# アダプターの有効化/無効化
sdk.adapter.enable("platform_name")
sdk.adapter.disable("platform_name")

# アダプターの起動/終了
# 以下のメソッドはいずれも引数を渡す場合の例であり、引数なしの場合は登録済みのすべてのアダプターの起動/停止を意味します
await sdk.adapter.startup(["platform1", "platform2"])
await sdk.adapter.shutdown(["platform1", "platform2"])

# アダプターが実行中かどうかを確認
is_running = sdk.adapter.is_running("platform_name")

# 実行中のすべてのアダプターを一覧表示
running = sdk.adapter.list_running()

# アダプターのメタ情報を取得（module.get_meta と整合、パネル/ストアなどで利用される）
info = sdk.adapter.get_info("platform_name")   # 登録情報（meta + クラス名、json-safe）
meta = sdk.adapter.get_meta("platform_name")   # 紹介メタ情報（description は i18n 解析に対応）
raw = sdk.adapter.get_meta("platform_name", resolve_i18n=False)  # 生の i18n 辞書をそのまま返す
```

## ミドルウェア

ミドルウェアは、イベントがハンドラーにディスパッチされる前に実行され、イベントデータの変更、フィルタリング、記録などを行うことができます。

### ミドルウェアの登録

```python
@sdk.adapter.middleware
async def my_middleware(event):
    sdk.logger.info(f"ミドルウェア処理: {event}")
    return event
```

### ミドルウェアの実行モデル

- **実行順序**：ミドルウェアは登録順に実行されます（先に登録されたものが先に実行される）
- **データの受け渡し**：各ミドルウェアは、直前のミドルウェアが返した `event` データを受け取ります。いずれかのミドルウェアが `None` を返した場合、その戻り値は無視され、元のデータが保持されたまま引き続き渡されます（同時に `warning` レベルのログが出力されます）
- **データの変更**：ミドルウェアはイベントデータを変更し、変更後の辞書を返すことができます
- **イベントの否決**：ミドルウェアが明示的に `False` を返した場合、イベントは否決されます。イベントは破棄され、どのハンドラーにも渡されず、アウトバウンドの副作用も一切発生しません。否決時には TRACE ログが出力され、`adapter.event.blocked` ライフサイクルフックがトリガーされます（ミドルウェア名と完全なイベントが渡されます）

```python
@sdk.adapter.middleware
async def add_timestamp(event):
    event["processed_at"] = time.time()
    return event

@sdk.adapter.middleware
async def filter_spam(event):
    if event.get("detail_type") == "private":
        text = event.get("alt_message", "")
        if "スパム広告" in text:
            return False  # 否決：イベントは破棄され、どのハンドラーにも渡されません
    return event
```

> **注意**：イベントを否決するのは、明示的に `False` を返した場合のみです（空の辞書 / `0` / `""` などの falsy 値を返しても否決されません）。
> `None` を返した場合も通過し、ペイロードは変更されません。否決されたイベントは、
> `adapter.event.blocked` フックをリッスンすることで、「イベントがなぜ応答しなかったのか」の監査や調査が可能です。

## Send メッセージ送信

### 基本的な送信

```python
# アダプターを取得
adapter = sdk.adapter.get("platform")

# テキストメッセージを送信
await adapter.Send.To("user", "123").Text("Hello")

# 画像メッセージを送信
await adapter.Send.To("group", "456").Image("https://example.com/image.jpg")
```

### 送信アカウントの指定

```python
# アカウント名を使用
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# アカウント ID を使用
await adapter.Send.Using("bot_id").To("user", "123").Text("Hello")
```

### サポートされる送信メソッドの照会

```python
# プラットフォームがサポートするすべての送信メソッドを一覧表示
methods = sdk.adapter.list_sends("onebot11")
# 戻り値: ["Text", "Image", "Voice", "Markdown", ...]

# 特定のメソッドの詳細情報を取得
info = sdk.adapter.send_info("onebot11", "Text")
# 戻り値:
# {
#     "name": "Text",
#     "parameters": [
#         {"name": "text", "type": "str", "default": null, "annotation": "str"}
#     ],
#     "return_type": "Awaitable[Any]",
#     "docstring": "テキストメッセージを送信..."
# }
```

### チェーン装飾

```python
# @ユーザー
await adapter.Send.To("group", "456").At("789").Text("こんにちは")

# @全員
await adapter.Send.To("group", "456").AtAll().Text("皆さん、こんにちは")

# メッセージに返信
await adapter.Send.To("group", "456").Reply("msg_id").Text("返信内容")

# 組み合わせて使用
await adapter.Send.To("group", "456").At("789").Reply("msg_id").Text("@したメッセージへの返信")
```

## API 呼び出し

### call_api メソッド

> **注意**：`call_api` はプラットフォームのネイティブ API を直接呼び出す低レベルメソッドです。パラメータや戻り値はプラットフォームによって異なる場合があるため、対応するプラットフォームのアダプタードキュメントをご参照ください。**メッセージの送信には Send DSL の使用をお勧めします**。`call_api` は、Send DSL が対応していないシナリオ（プラットフォーム固有のデータの取得やプラットフォーム管理インターフェースの呼び出しなど）でのみ使用してください。

```python
# プラットフォーム API を呼び出す
result = await adapter.call_api(
    endpoint="/send",
    content="Hello",
    recvId="123",
    recvType="user"
)

# 標準化されたレスポンス
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "msg_id",
    "message": "",
    "{platform}_raw": raw_response
}
```

## アダプター基底クラス

### BaseAdapter のメソッド

```python
from ErisPulse import sdk
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    def __init__(self):
        super().__init__()
        self.sdk = sdk
        # アダプターの初期化
        pass
    
    async def start(self):
        """アダプターを起動する（実装必須）"""
        pass
    
    async def shutdown(self):
        """アダプターを終了する（実装必須）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """プラットフォーム API を呼び出す（実装必須）"""
        pass
```

### Send ネストクラス

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        def Text(self, text: str):
            """テキストメッセージを送信する"""
            import asyncio
            return asyncio.create_task(
                self._adapter.call_api(
                    endpoint="/send",
                    content=text,
                    recvId=self._target_id,
                    recvType=self._target_type
                )
            )
```

## Bot ステータス管理

アダプターは、OneBot12 標準の **`meta` イベント**を送信することで、フレームワークに Bot の接続状態を通知します。システムはそこから自動的に Bot 情報を抽出し、ステータスの追跡を行います。

### meta イベントの報告

アダプターは `meta` イベントを通じて Bot のステータスを報告します。`detail_type` は 3 種類あります：`connect`（登録してオンライン）、`heartbeat`（ハートビートによる生存維持）、`disconnect`（オフラインとしてマーク）。`emit_meta()` を使って 1 行で送信することをお勧めします。meta イベントを送信しない場合でも、フレームワークは通常のイベント（message/notice/request）の `self` フィールドから自動的に Bot を検出します。

- **meta イベントの形式と送信方法**（送信タイミング、`emit_meta()` の使い方、手動での形式構築）については、[アダプターのベストプラクティス - Bot ステータス管理と Meta イベント](../developer-guide/adapters/best-practices.md#bot-状态管理与-meta-事件) をご参照ください
- **自動検出メカニズムとフレームワークの動作**については、[アダプターのコアコンセプト - Bot ステータス管理](../developer-guide/adapters/core-concepts.md#bot-状态管理) をご参照ください

### Bot ステータスの照会

```python
# すべてのアダプターと Bot の完全なステータスを取得（WebUI フレンドリー）
summary = sdk.adapter.get_status_summary()
# {
#     "adapters": {
#         "telegram": {
#             "status": "started",
#             "bots": {
#                 "123456": {
#                     "status": "online",
#                     "last_active": 1712345678.0,
#                     "info": {"nickname": "MyBot"}
#                 }
#             }
#         }
#     }
# }

# すべての Bot を一覧表示
all_bots = sdk.adapter.list_bots()

# 指定したプラットフォームの Bot を一覧表示
tg_bots = sdk.adapter.list_bots("telegram")

# 単一の Bot の詳細を取得
info = sdk.adapter.get_bot_info("telegram", "123456")

# Bot がオンラインかどうかを確認
if sdk.adapter.is_bot_online("telegram", "123456"):
    print("Bot はオンラインです")
```

### Bot ステータスの値

| ステータス | 説明 |
|------|------|
| `online` | オンライン（イベントを継続的に受信、またはアダプターによる明示的なマーク） |
| `offline` | オフライン（アダプターによる明示的なマーク、またはシステム終了時に自動設定） |
| `unknown` | 不明（登録のみでステータス未確認） |

### ライフサイクルイベント

| イベント名 | 発生タイミング | データ |
|--------|---------|------|
| `adapter.bot.online` | 新しい Bot を初めて自動検出した時 | `{platform, bot_id, status}` |
| `adapter.status.change` | アダプターのステータス変化時 | `{platform, status}`。status のすべての値：`starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency`（依存するアダプターが未準備のため起動をスキップ）/ `disabled`（設定により無効化） |

```python
# Bot オンラインイベントをリッスン
@sdk.lifecycle.on("adapter.bot.online")
def on_bot_online(event):
    print(f"Bot がオンライン: {event['data']['platform']}/{event['data']['bot_id']}")

# アダプターのステータス変化をリッスン
@sdk.lifecycle.on("adapter.status.change")
def on_status_change(event):
    print(f"アダプター状態: {event['data']['platform']} -> {event['data']['status']}")
```

> システム終了時（`shutdown`）には、すべての Bot が自動的に `offline` としてマークされます。



### 核心模块 API

# コアモジュール API

> [!TIP]
> **いつこのドキュメントを読むべきか**：ストレージ、設定、ログ、モジュール管理、ルーティング、HTTP クライアントなどのコア機能を使う必要があり、具体的なメソッドシグネチャを思い出せないときに、本書を素早く参照してください。不要な場合はスキップしてください。

本ドキュメントは、ErisPulse コアモジュールの API クイックリファレンスであり、メソッドシグネチャと簡単な説明を含みます。詳細な使い方やサンプルについては、各モジュールの「完全なドキュメント」リンクをクリックしてください。

## Storage モジュール

可変なバックエンド（SQLite/MySQL/PostgreSQL）を基盤としたキー/値ストアシステムで、汎用的な SQL チェーン式クエリをサポート。バックエンドは設定で簡単に切り替え可能。詳細は [ストレージバックエンド](../advanced/storage-backends.md) を参照。

### 基本操作

```python
from ErisPulse import sdk

await sdk.storage.aset("key", "value")
value = await sdk.storage.aget("key", default_value)
keys = sdk.storage.keys()
sdk.storage.delete("key")
```

### バッチ操作

```python
await sdk.storage.aset_multi({"key1": "val1", "key2": "val2"})
values = sdk.storage.get_multi(["key1", "key2"])
sdk.storage.delete_multi(["key1", "key2"])
```

### トランザクション操作

```python
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### 属性アクセス

```python
sdk.storage.my_key          # await sdk.storage.aget("my_key") に等価
sdk.storage.my_key = "val"  # await sdk.storage.aset("my_key", "val") に等価
```

### SQLチェーン式クエリ

Storage モジュールはチェーン式呼び出しスタイルの汎用 SQL クエリビルダーを提供し、カスタムテーブルの CRUD 操作をサポートします。

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})

sdk.storage.Table("users").Insert({"name": "Alice"}).Execute()
rows = sdk.storage.Table("users").Select("name").Where("id > ?", 0).Execute()
```

> 完全なチェーン式クエリ API（Select/Insert/Update/Delete/Where/OrderBy/Limit、AlterTable、トランザクションなど）については、[SQLクエリビルダー](../advanced/sql-builder.md) を参照してください。

### ストレージバックエンドの抽象化

`StorageManager` は `BaseStorage` 抽象基底クラスを継承し、他のストレージメディア（Redis、MySQL など）への拡張をサポートします。

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

### 非同期インターフェース

Storage と Config モジュールはともに非同期メソッド（接頭辞 `a`）を提供しています。**非同期メソッドが元の主インターフェースで、同期メソッドは互換性層**（内部でバックグラウンドイベントループに橋渡し）です。既存の同期コードは変更不要。非同期ハンドラ内では新規コードで優先的に非同期メソッドを使用してください。

```python
# 非同期ストレージ
value = await sdk.storage.aget("key")
await sdk.storage.aset("key", "value")
await sdk.storage.adelete("key")
keys = await sdk.storage.aget_all_keys()
await sdk.storage.aclear()

# 非同期バッチ操作
values = await sdk.storage.aget_multi(["k1", "k2"])
await sdk.storage.aset_multi({"k1": "v1", "k2": "v2"})
await sdk.storage.adelete_multi(["k1", "k2"])

# 非同期設定
value = await sdk.config.agetConfig("MyModule.key")
await sdk.config.asetConfig("MyModule.key", "value")
await sdk.config.aforce_save()
await sdk.config.areload()
```

## Config モジュール

TOML 形式の設定ファイル管理で、ドット区切りのキーパスをサポートします。

### API 概要

| メソッド | 説明 |
|------|------|
| `getConfig(key, default)` | 設定を読み取り。`"MyModule.subkey"` のようなドットパスをサポート |
| `getAllConfig()` | 全設定のスナップショット（ディープコピー、ディスク未書き込みの保留値ビューを含む） |
| `setConfig(key, value, immediate=False)` | 設定を書き込み。`immediate=True` の場合は即座にファイルへ保存 |
| `delConfig(key, immediate=False)` | 設定キーを削除（値を空にするのとは異なる）。ファイルから削除し、`config.set` イベントをトリガー（`new_value=None`） |
| `force_save()` | メモリ内の設定を強制的にファイルへ書き込み |
| `reload()` | ファイルから設定を再読み込み |
| `agetConfig(key, default)` | 非同期で設定を読み取り |
| `agetAllConfig()` | 非同期で全設定スナップショットを取得 |
| `asetConfig(key, value, immediate)` | 非同期で設定を書き込み |
| `adelConfig(key, immediate)` | 非同期で設定キーを削除（動作は `delConfig` と同じ） |
| `aforce_save()` | 非同期で強制保存 |
| `areload()` | 非同期で再読み込み |

### 例

```python
config = sdk.config.getConfig("MyModule", {})
value = sdk.config.getConfig("MyModule.timeout", 30)

snapshot = sdk.config.getAllConfig()          # 全量スナップショット（ディープコピー）
sdk.config.delConfig("MyModule.deprecated")  # キーを削除（遅延書き込み）

sdk.config.setConfig("MyModule", {"key": "value"})
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)

# 非同期インターフェース（非同期ハンドラ内で優先使用）
snapshot = await sdk.config.agetAllConfig()
await sdk.config.adelConfig("MyModule.deprecated")  # 非同期でキーを削除
```

> `setConfig` はデフォルトで遅延書き込みを採用しており（5 秒ごとに一括保存）、`immediate=True` を設定すると即座に設定ファイルへ永続化されます。設定変更は `config.set` ライフサイクルイベントをトリガーします。
> `delete` も同様に遅延書き込みと `config.set` イベント（`new_value=None`）をサポートしており、既存の `on_config_update` リスナーは変更なしで削除を検知できます。

## Logger モジュール

Rich 出力ベースのモジュール化ロギングシステムで、子ロガーとモジュールレベルの制御をサポートします。

### 基本的な使い方

```python
sdk.logger.debug("デバッグ情報")
sdk.logger.info("実行情報")
sdk.logger.warning("警告情報")
sdk.logger.error("エラー情報")
sdk.logger.critical("致命的エラー")
```

### 子ロガー

```python
child_logger = sdk.logger.get_child("MyModule")
child_logger.info("サブモジュールログ")

child_logger.get_child("utils")  # ネストをサポート
```

### ログレベル制御

```python
sdk.logger.set_level("DEBUG")                          # グローバルレベル
sdk.logger.set_module_level("MyModule", "DEBUG")       # モジュールレベル

# サポートされるレベル（低い順）：
# TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL
# TRACE は最下位レベル。フレームワーク内部の詳細なデバッグ情報（イベントディスパッチ、ルート登録など）を出力
sdk.logger.set_level("TRACE")                          # すべてのログを有効化
```

### ログ購読（プッシュ方式）

Dashboard などのモジュールが構造化ログをリアルタイムで受信できるようにするもので、レベルフィルタと履歴の再送をサポートします。

> **低レベルログの明示的な購読**：サブスクライバーの `min_level` はグローバルログレベルより低く設定できます。この場合、低レベルログは**一致するサブスクライバーにのみプッシュ**され、コンソールへ出力されず、メモリにも書き込まれないため、メインのログストリームの汚染を避けられます。
>
> ```python
> # グローバルは INFO でも、DEBUG ログを個別に購読可能
> @sdk.logger.handler("debug-tracer", min_level="DEBUG")
> def on_debug(log_data: dict): ...
> ```

```python
# デコレーター方式
@sdk.logger.handler("my-handler", min_level="INFO")
def on_log(log_data: dict):
    # log_data = {
    #     "timestamp": "2026-06-29T22:00:00.123456",
    #     "level": "WARNING", "level_num": 30,
    #     "module": "ErisPulse.Core.adapter",
    #     "message": "厳格モード：...",
    # }
    pass

# 直接呼び出し方式
sdk.logger.handler("my-handler", min_level="INFO")(on_log)
sdk.logger.remove_handler("my-handler")
```

| メソッド | 説明 |
|------|------|
| `handler(id, *, min_level)(func)` | デコレーター/直接呼び出しの両用。`id` が空の場合は関数名を使用。`min_level` はグローバルレベルより低く設定可能（低レベルログはサブスクライバーにのみプッシュされ、コンソール/メモリには送られない）。登録時に履歴ログを自動再送 |
| `remove_handler(id)` | サブスクライバーを削除 |

### 出力制御

```python
sdk.logger.set_output_file("app.log")
sdk.logger.save_logs("log.txt")
sdk.logger.get_logs("MyModule")
sdk.logger.set_memory_limit(1000)
```

## Adapter モジュール

アダプターマネージャー。マルチプラットフォームアダプターの登録、起動、シャットダウンを管理します。

### API 概要

| メソッド | 説明 |
|------|------|
| `get(platform)` | アダプターインスタンスを取得 |
| `exists(platform)` | アダプターが登録済みか確認 |
| `enable(platform)` / `disable(platform)` | アダプターを有効化/無効化 |
| `is_enabled(platform)` | 有効かどうかを確認 |
| `startup(platforms)` / `shutdown(platforms)` | アダプターを起動/シャットダウン |
| `is_running(platform)` | アダプターが実行中か確認 |
| `list_running()` | 実行中のすべてのアダプターを一覧表示 |
| `platforms` | すべてのプラットフォーム名のリストを取得 |
| `get_info(platform)` | アダプター登録情報（json-safe：meta + クラス名） |
| `get_meta(platform, resolve_i18n=True)` | アダプター紹介メタ情報（`module.get_meta` と整合、i18n 解析をサポート） |

### アダプターイベント

```python
@sdk.adapter.on("message")
async def handle_message(event):
    pass

@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass
```

### Bot ステータス照会

```python
sdk.adapter.get_bot_info("telegram", "123456")
sdk.adapter.list_bots("telegram")
sdk.adapter.is_bot_online("telegram", "123456")
sdk.adapter.get_status_summary()
```

> 完全なアダプター管理 API については、[アダプターシステム API](adapter-system.md) を参照してください。

## Module モジュール

モジュールマネージャー。プラグインの登録、ロード、アンロードを管理します。

### API 概要

| メソッド | 説明 |
|------|------|
| `get(name)` | モジュールインスタンスまたは遅延ロードプロキシを取得（登録済みだが未ロードの場合はプロキシを返す） |
| `exists(name)` | 登録済みか確認 |
| `is_loaded(name)` | ロード済みか確認 |
| `is_enabled(name)` | 有効か確認 |
| `enable(name)` / `disable(name)` | モジュールを有効化/無効化 |
| `load(name)` / `unload(name)` | モジュールをロード/アンロード |
| `call(module, method, *args, timeout=None, **kwargs)` | 対象モジュールのサービスメソッドをモジュール間で呼び出し（プロトコル化 RPC） |
| `list_registered()` | 登録済みモジュールを一覧表示 |
| `list_loaded()` | ロード済みモジュールを一覧表示 |
| `get_info(name)` | モジュール情報を取得 |
| `get_status_summary()` | モジュールステータスの概要を取得 |

### 属性アクセス

```python
module = sdk.module.get("ModuleName")
module = sdk.module.ModuleName
module = sdk.ModuleName  # 同等のショートカット
```

### モジュール間呼び出し（RPC）

```python
# プロトコル化呼び出し：型付きエラー / 遅延モジュールの自動起動 / owner 帰属 / タイムアウトセマンティクス
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

サービス提供側の直接属性アクセス `sdk.module.Chat.get_history(...)` との違い：

| | `module.call()` | 直接属性アクセス |
|---|---|---|
| 対象が未登録/未有効 | `ModuleNotAvailableError` をスロー | `AttributeError` をスロー |
| 遅延ロードモジュール | 自動的に起動 | 非同期初期化モジュールは RuntimeError をスロー |
| `current_owner` | 対象モジュールに帰属 | 呼び出し元のまま |
| タイムアウト | デフォルト 30 秒、上書き可能 | なし |
| scope 監査 | `actions.<呼び出し元>.call` | なし |

### サービス契約（meta.services）

サービス提供側は `get_meta()` の `services` フィールドで対外ホワイトリストを宣言します（`commands` と対称）。宣言後は呼び出し可能な範囲が限定されます：

```python
class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(services=["get_history", "translate"])

    async def get_history(self, session_id, n=20): ...
```

- **デフォルト = 開発者は意識不要**：`services` 未宣言時は任意の**公開**メソッドが呼び出し可能（後方互換）。アンダースコア付きプライベートメソッドは常に禁止。制限の主導権はユーザー側の scope 設定にあります
- 宣言後：ホワイトリスト内のメソッドのみ呼び出し可能。範囲外は `ServiceNotProvidedError` をスロー
- 呼び出し元の制限：`scope.set_action("CallerModule", "call", deny="Chat.get_history")`

**サービス紹介（description）**：`services` は dict 形式をサポートし、各サービスの紹介を宣言できます
（純粋な文字列または i18n 辞書に対応）。サービスカタログ / AI 呼び出しポイントの説明として利用されます：

```python
return ModuleMeta(
    services=[
        "get_history",                              # シンプル形式：紹介はメソッド docstring の先頭行から自動取得
        {"name": "translate", "description": "テキストを指定言語に翻訳します"},
        {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "会話の要約"}},
    ],
)
```

紹介の解析優先順位：**明示的な description（i18n は現在の言語に解析）> メソッド docstring の先頭行 > 空文字列**。

### サービスカタログ（services）

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': '会話履歴を取得'}]}

sdk.module.services("Chat")  # 指定モジュールのみ照会
```

**明示的に宣言された** `meta.services` を持つモジュールのみを一覧表示します。各サービスにはメソッドシグネチャ文字列
と紹介テキストが付属し、MCP 化（呼び出しポイントの AI への公開）のためのデータ基盤を提供します。

> ターゲット指定のイベント配信はライフサイクル層に属します：`lifecycle.emit(event, data, to="ModuleName")`。
> 詳細は [モジュール間通信](../advanced/module-communication.md) を参照してください。

## Lifecycle モジュール

イベント駆動のライフサイクルマネージャー。イベントの送出とリスニング機能を提供します。

### API 概要

| メソッド | 説明 |
|------|------|
| `on(event, priority=0)` | デコレーターでイベントハンドラを登録。ドット区切りマッチとワイルドカード `*` をサポート |
| `register(event, handler, priority=0)` | 関数形式でハンドラを登録 |
| `unregister(event, handler=None)` | ハンドラを削除 |
| `emit(event, data, to=None)` | イベントを非同期で発火。`to` で owner を指定するとターゲット配信 |
| `emit_sync(event, data, to=None)` | イベントを同期で発火（非同期ハンドラは create_task でスケジュール） |
| `submit_event(event_type, msg, data, source, to=None)` | 標準形式のイベントを送出（旧バージョン互換） |
| `start_timer(id)` / `stop_timer(id)` | パフォーマンスタイマー |

### 例

```python
@sdk.lifecycle.on("module.init")
async def handle_module_init(event_data):
    print(f"モジュール初期化: {event_data}")

@sdk.lifecycle.on("module")
async def handle_any_module_event(event_data):
    print(f"モジュールイベント: {event_data}")

await sdk.lifecycle.emit("custom.event", {"key": "value"})

# ターゲット配信：Chat モジュールが登録したフックにのみ配信
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")
```

> 完全な標準イベントリストと詳細な使い方については、[ライフサイクル管理](../advanced/lifecycle.md) を参照してください。

## Router モジュール

HTTP/WebSocket ルートマネージャー。FastAPI + Uvicorn ベースで、デコレータールート、ミドルウェア、グループ化、レート制限、CORS をサポートします。

> 完全なルーティング API ドキュメント（デコレータールート、WebSocket、ミドルウェア、レート制限、CORS、セキュリティヘッダーなど）については、[ルートマネージャー](../advanced/router.md) を参照してください。

### クイックリファレンス

```python
# HTTP ルート
@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    return {"status": "ok"}

# WebSocket ルート
@sdk.router.ws("MyModule", "/ws")
async def ws_handler(ws: WebSocketConnection):
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")

# ルートグループ
group = sdk.router.group("MyModule", prefix="/v1")
@group.get("/users")
async def list_users(request: HttpRequest):
    return {"users": []}
```

## HTTP Client モジュール

統合ネットワーククライアント。HTTP リクエスト、WebSocket 接続、接続プール管理、自動リトライ、リクエスト統計、ライフサイクルイベント統合を集約します。

> 完全なネットワーククライアントドキュメント（リクエストメソッド、レスポンスオブジェクト、WebSocket クライアント、例外体系など）については、[ネットワーククライアント](../advanced/client.md) を参照してください。

### クイックリファレンス

```python
from ErisPulse.Core import client

# HTTP リクエスト
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# WebSocket
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

## SDK デバッグ

### dump_state()

フレームワークの現在の実行状態のスナップショットをエクスポートします。デバッグと診断に使用します。

```python
import json
state = sdk.dump_state()
print(json.dumps(state, indent=2, ensure_ascii=False, default=str))
```

返される構造には、以下のサブシステムの状態が含まれます：

| フィールド | 説明 |
|------|------|
| `sdk` | SDK 初期化状態、Python バージョン、実行プラットフォーム、タイムスタンプ |
| `adapters` | 登録済み/起動済みアダプターのリスト、各プラットフォームの Bot オンライン状態 |
| `modules` | 登録済み/有効/無効/遅延ロードのモジュールリスト |
| `events` | 各種イベントハンドラの数（message/notice/request/meta/commands） |
| `router` | サーバー実行状態、HTTP/WebSocket ルート数 |

> [!NOTE]
> ErisPulse **2.5.2+** で追加

## Interaction インタラクションセッション

wait_reply の保留待機とセッション排他リースを管理します（`sdk.interaction`）。

### よく使うメソッド

```python
# セッション定時リマインダー：5 分間返信がなければリマインド、ユーザーの返信で自動キャンセル
reminder = event.remind(300, "まだいますか？")
reminder.cancel()  # 手動キャンセル

# タイムアウトエスカレーション：時刻になったら必ず届く（返信ではキャンセルされない）
event.escalate(1800, lambda e: notify_master("30 分間未処理"))

# 複数同時待機：早い者勝ち
which, reply = await event.select(
    event.expect(pattern="同意*", user="A"),
    event.expect(pattern="拒否*", user="B"),
    timeout=60,
)

# セッションレベル待機：同じグループ内の誰の返信でもマッチ
reply = await event.wait_reply(session=True, prompt="誰か答えてくれませんか？")

# セッションの現在の所有者を照会（誰がこのユーザーと対話中か）
owner = sdk.interaction.get_owner_of(event)

# セッション排他リースを取得（使用中の場合は None を返す）
lease = sdk.interaction.acquire(event)
if lease:
    try:
        ...  # 排他的インタラクション
    finally:
        lease.release()

# コンテキストマネージャー形式（使用中の場合は SessionOccupiedError をスロー）
with sdk.interaction.hold(event) as lease:
    ...

# 保留中セッションの統計
sdk.interaction.counts()  # {'waits': 2, 'leases': 1, 'timers': 3, 'owners': {'Chat': 3}}
```

モジュールのアンロード / アダプターのシャットダウン時には、その保留中の待機とタイマーが自動キャンセルされ（待機側は即座に `None` を返す）、
返信がマッチした時点で scope 権限が自動的に再確認されます（ユーザーがブラックリスト登録 / モジュールのバインド解除の場合は待機を終了）。

> [!NOTE]
> 本セクションの機能は ErisPulse **2.8.0+** で追加

## Transcript セッション受信トレイ

セッションごとの直近メッセージフローの自動記録と照会（`sdk.transcript`）。AI 対話や
繰り返し防止など、コンテキスト記憶系モジュールの共通基盤として機能します。

### よく使うメソッド

```python
# 簡便な照会（推奨）：現在のセッションの直近 20 件（ユーザーとボットを含む、時間昇順）
messages = await event.history(20)
for m in messages:
    print(m["role"], ":", m["text"])

# マネージャー API
sdk.transcript.append(event, "user", "テキスト")
sdk.transcript.get(event, n=20)
sdk.transcript.clear(event)
```

設定（`ErisPulse.transcript`）：`enabled`（デフォルト有効）、`max_per_session`（セッションごとの上限、デフォルト 50）、
`ttl_hours`（グローバル有効期限、デフォルト 168 時間）。データは独立した SQLite テーブルに保存され、超過/期限切れデータは遅延クリーンアップされます。

> [!NOTE]
> 本セクションの機能は ErisPulse **2.8.0+** で追加



====
高级主题
====


### 网络客户端

# ネットワーククライアント

> [!TIP]
> **この内容を読むタイミング**：出力 HTTP / WebSocket / SSE リクエストが必要な場合。不要であれば飛ばしても、他の機能の使用には影響しません。

ErisPulse は HTTP リクエスト、WebSocket 接続、SSE イベントストリーム、接続プール管理を統合した一貫したネットワーククライアントを提供しています。クライアントの共通インターフェース（レスポンス、メッセージ、イベント、ヘッダーマップ、例外族）はすべて ErisPulse が独自に定義した抽象型です（バックエンドに依存しません）。モジュールやアダプターは、このクライアントを**優先的に使用**し、独自に外部 HTTP ライブラリをインポートしてはいけません。現在の内部実装は aiohttp に基づいており、下層オブジェクトは `raw` 逃げ穴を通じてのみ公開されています。

## 概要

ネットワーククライアントの主な機能は以下の通りです：

- **統一インターフェース**：`get` / `post` / `put` / `delete` / `patch` / `request` メソッドを提供
- **WebSocket クライアント**：`ws_connect` を使用してクライアント WebSocket 接続を確立し、独自の `WSMessage` を出力
- **SSE クライアント**：`sse` を使用して `text/event-stream` 長接続を確立し、独自の `SseEvent` に增量解析
- **自動ログ**：すべてのリクエストに対して自動的にログと統計情報を記録
- **ライフサイクル統合**：リクエストごとに `client.request` ライフサイクルイベントをトリガーし、WS 接続は `client.ws.connect` イベントをトリガー
- **リトライサポート**：自動リトライ回数と間隔を設定可能
- **タイムアウト制御**：接続タイムアウトとリクエストタイムアウトを個別に制御
- **接続プール再利用**：内部的に HTTP セッション接続プールを管理（現在の実装は aiohttp に基づく）
- **例外体系**：下層リクエストライブラリの例外はすべて ErisPulse 例外 (`ClientError` 体系) に自動的に変換

## 速習

### HTTP リクエスト

```python
from ErisPulse.Core import client

# GET リクエスト
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST リクエスト
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket 接続

```python
from ErisPulse import client   # 2.10+ 根インポート（ErisPulse.Core.client 深いパスも互換性あり）

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### 出力接続の自動プール登録（2.10+）

`ws_connect` で確立した接続は**デフォルトでフレームワーク接続プールに登録**されます（`track=False` で無効化可能）：
`connections.list(owner=...)` で確認でき、その上にブロードキャストが可能；接続の切断 / リモート切断は自動的に登録解除；
**モジュールのアンロード / アダプターの停止時、フレームワークはその下にあるすべての出力接続を一括して閉じ、リークを防ぎます。**

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # 登録済み：接続 ID と所有者

# owner コンテキストが利用できない（例：ツールスレッドのコールバック）場合、明示的に所有者を指定し、アンロード時に自動回収できるようにする：
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

接続プールとブロードキャストの詳細は[接続プールとブロードキャスト](connections.md)を参照してください。

## HttpResponse

すべてのリクエストメソッドは `HttpResponse` オブジェクトを返します。共通インターフェースはすべて ErisPulse が独自に定義した型です：

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP ステータスコード (例: 200, 404)
resp.reason       # str | None - ステータス説明 (例: "OK")
resp.headers      # HttpHeaders - 大文字小文字を区別しない読み取り専用のレスポンスヘッダーマップ
resp.content      # bytes - レスポンス本体のバイト列（既にキャッシュ済み）
resp.content_type # str | None - Content-Type
resp.charset      # str | None - 文字エンコーディング
resp.url          # str - 最終 URL (リダイレクトにより変化する可能性あり)
resp.raw          # 下層の原生レスポンスオブジェクト（逃げ穴、安定契約ではない）

# 標準読み取りインターフェース
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # JSON 解析
text = await resp.text("gbk")  # 指定エンコーディング
```

**標準インターフェースと逃げ穴**：

- **標準インターフェース**：`status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` と `read()` / `text()` / `json()`。`headers` は ErisPulse が独自に定義した読み取り専用の大文字小文字不敏感マップ（`headers["Content-Type"]`、`in`、`.get()` がサポート）であり、`url` は文字列、`content` は `bytes` です。業務コードは下層ライブラリの型に触れないでください。
- **逃げ穴**：`raw` は下層の原生レスポンスオブジェクトを保持します（逃げ穴、安定契約ではない）；抽象面で表現できない場合にのみ使用してください。フレームワークが後端実装を変更した際に `raw` の構造は破壊的に変更される可能性があります。`read()` / `text()` / `json()` と `content` は常に推奨されるアクセスインターフェースです。

## リクエストメソッド

### GET

```python
from ErisPulse.Core import client

resp = await client.get(
    "https://api.example.com/users",
    params={"page": "1", "limit": "10"},
    headers={"Authorization": "Bearer token"},
)
```

### POST

```python
from ErisPulse.Core import client

# JSON リクエストボディ
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# フォームリクエストボディ
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# 原始データ
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# ファイルアップロード (files パラメータを使用、下層リクエストライブラリのインポートは不要)
# 形式: {フィールド名: ファイルオブジェクト/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "プロフィール画像"},            # 必要に応じて、通常のフォームフィールドを同時に送信可能
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# 簡易書き込み: ファイルオブジェクトを直接渡す
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# メモリ内のデータを直接アップロード（ファイルに落とす必要なし）
import io

resp = await client.post(
    "https://api.example.com/upload",
    files={"file": ("data.txt", io.BytesIO(b"file content"), "text/plain")},
)
```

### PUT / DELETE / PATCH

```python
from ErisPulse.Core import client

resp = await client.put("https://api.example.com/users/1", json={"name": "Bob"})
resp = await client.delete("https://api.example.com/users/1")
resp = await client.patch("https://api.example.com/users/1", json={"age": 31})
```

### 一般的な request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## パラメータの説明

### HTTP リクエストパラメータ

| パラメータ | 型 | 説明 |
|------|------|------|
| `url` | `str` | リクエスト URL |
| `params` | `dict[str, str]` | クエリパラメータ (オプション) |
| `headers` | `dict[str, str]` | 追加のリクエストヘッダ (オプション) |
| `data` | `Any` | リクエストボディ (フォームまたはバイナリデータ) (オプション) |
| `json` | `Any` | JSON リクエストボディ (オプション) |
| `files` | `dict[str, Any]` | ファイルアップロードフィールド (オプション、multipart/form-data は自動構築) |
| `timeout` | `float` | 今回のリクエストのタイムアウト (秒) (オプション、デフォルト値を上書き) |
| `max_retries` | `int` | 今回の最大リトライ回数 (オプション、デフォルト値を上書き) |

### ws_connect パラメータ

| パラメータ | 型 | 説明 |
|------|------|------|
| `url` | `str` | WebSocket サーバーの URL |
| `headers` | `dict[str, str]` | 追加のリクエストヘッダ (オプション) |
| `heartbeat` | `float` | ハートビートの間隔秒数 (オプション) |

## タイムアウトとリトライ

```python
from ErisPulse.Core import Client

# タイムアウトを設定したクライアントを作成
client = Client(
    timeout=60,           # リクエスト全体のタイムアウト 60秒
    connect_timeout=5,    # 接続のタイムアウト 5秒
    max_retries=3,        # 失敗時の自動リトライ 3回
    retry_delay=2,        # リトライ間隔 2秒
)

# 今回のリクエストでタイムアウトを上書き
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> クライアントクラスは 2.8.0 以降 `Client` に名前が変更されました（`sdk.client` の属性名は変更されません）；旧名 `HttpClient` は互換性のエイリアスとして残されています。古いコードは変更する必要はありません。

## デフォルトヘッダのカスタマイズ

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## リクエスト統計

```python
from ErisPulse.Core import client

# 統計情報の確認
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# 統計情報のリセット
client.reset_stats()
```

## ライフサイクルイベント

### HTTP リクエストイベント

リクエストが完了するたびに `client.request` イベントがトリガーされ、監視に使用できます：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket 接続イベント

WebSocket 接続が確立するたびに `client.ws.connect` イベントがトリガーされます：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS 接続: {event_data['url']}")
```

## コンテキストマネージャー

```python
# コンテキストマネージャーとして使用し、セッションを自動的に閉じる
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket クライアント

`client.ws_connect()` を使用して WebSocket クライアント接続を確立し、`ClientWebSocket` オブジェクトを返します。クライアントとサーバーサイドの WebSocket は共通の `WebSocketConnectionBase` 基底クラスを共有し、send/receive/iter インターフェースは完全に一致します。クライアントの共通インターフェースはすべて ErisPulse が独自に定義した型（`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` の意味）であり、下層オブジェクトは `raw` 逃げ穴を通じてのみ公開されます。

### 基本的な使い方

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### メッセージの受信

#### 高級メソッド（推奨）

メッセージタイプを自動的にフィルタリングし、切断時に `WebSocketDisconnect`（`ClientError` 家族に属する）を投げます：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# 単一メッセージの受信
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# メッセージの反復受信（切断時に自動停止）
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### 低級メソッド

`receive()` と `iter_messages()` を使用して原始メッセージタイプを処理し、`text` / `bytes` / `close` / `error` を区別できます：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# 単一メッセージの受信
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# 原始メッセージの反復受信（CLOSE/ERROR で自動停止）
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"テキスト: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"バイナリ: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"切断: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` は下層ライブラリに依存しない統一された WebSocket メッセージ型です：

| 属性 | 型 | 説明 |
|------|------|------|
| `type` | `str` | メッセージタイプ: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR`（`WSMessage.BINARY` は `BYTES` の互換エイリアス） |
| `data` | `Any` | テキストは `str`、バイナリは `bytes`、切断は `None`、エラーは説明文字列 |
| `close_code` | `int \| None` | 切断コード（`CLOSE` メッセージのみ提供） |
| `reason` | `str \| None` | 切断理由（`CLOSE` メッセージのみ提供） |

### ClientWebSocket 属性

| 属性 | 型 | 説明 |
|------|------|------|
| `url` | `str` | ハンドシェイクリクエスト URL |
| `headers` | `HttpHeaders` | ハンドシェイクリクエストヘッダー（読み取り専用、大文字小文字を区別しないマップ） |
| `closed` | `bool` | 接続が閉じられているかどうか |
| `close_code` | `int \| None` | 切断コード（不明または未切断時は `None`） |
| `raw` | `object` | 下層の原生オブジェクト（逃げ穴、安定契約ではない） |

### ライフサイクルフック

`サービス側 WebSocketConnection` と同様に、`on_disconnect` と `on_error` コールバックをサポートします：

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"接続切断: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"接続エラー: {error}")
```

### 接続の切断

```python
await ws.close(code=1000, reason="正常切断")
```

## SSE クライアント

`client.sse()` を使用して `text/event-stream` 長接続を確立し、`ClientSseStream` を返します。`ClientSseStream` は非同期コンテキストマネージャーと非同期イテレータの両方であり、順序で `SseEvent` を出力します。

### 基本的な使い方

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### 断線再接続

`last_event_id` は `Last-Event-ID` リクエストヘッダーとして送信されます（リクエストヘッダーに同名のヘッダーが既に存在する場合は上書きしません）；`stream.last_event_id` は受信したイベントの最新の有効なイベント ID を記録します：

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` は下層 HTTP ライブラリに依存しない統一されたイベントモデルです：

| 属性 | 型 | 説明 |
|------|------|------|
| `event` | `str` | イベントタイプ、デフォルトは `message` |
| `data` | `str` | イベントデータ（複数行 `data:` は改行符で結合） |
| `id` | `str \| None` | 現在のフレームの `id:` フィールド値 |
| `retry` | `int \| None` | 現在のフレームの `retry:` 再接続間隔（ミリ秒） |

### 解析とライフサイクル

- LF / CRLF / CR 行末とチャンク間の行の再結合をサポート；バイト入力は UTF-8 で増分的にデコード
- `data:` 複数行は結合；コメント/ハートビート行（`:` で始まる）は無視；空行はフレームを区切り、data のないブロックは配信されない
- ステータスコードが 2xx でない（>= 400）場合は `HTTPStatusError` を投げ、通信失敗は `ClientConnectionError` / `ClientTimeoutError` などの `ClientError` 家族の例外を投げる
- `async with` の終了、`break` による早期終了、またはタスクのキャンセル後は下層接続が閉じられる；`aclose()` は冪等

## 例外体系

ErisPulse は統一された例外階層を定義しており、`sdk.client` からリクエストを発行すると、下層リクエストライブラリの例外が自動的に ErisPulse の例外に変換されます。

> **後方互換性**：下層ライブラリ（現在は aiohttp）を使用する旧モジュール/アダプターは完全に影響を受けません。例外変換は `sdk.client` からリクエストを発行する場合にのみ有効で、下層ライブラリを直接使用するコードはその元の例外でキャッチされます。両方の方法は共存できます。
>
> **後端無関係**：クライアントの共通インターフェース（HTTP レスポンス、WS メッセージと接続属性、SSE イベントとストリーム）と例外体系は下層ライブラリの型を露出しません；`raw` は原生オブジェクトの逃げ穴です。現在の実装は aiohttp に基づいており、後で下層リクエスト実装を変更しても共通契約は維持されます。

### 例外階層

```
ErisPulseError
└── ClientError                  # HTTP/WS/SSE クライアントリクエスト例外の基底クラス
    ├── ClientConnectionError    # 接続失敗 (DNS 解析失敗、接続拒否、ネットワーク到達不能)
    ├── ClientTimeoutError       # 接続タイムアウトまたはリクエストタイムアウト
    ├── HTTPStatusError          # HTTP 4xx/5xx ステータスコードエラー
    └── WebSocketError           # WebSocket 例外の基底クラス
        ├── WebSocketDisconnect  # WebSocket 接続切断 (クライアントとサーバー共通)
        └── WebSocketHandshakeError  # WebSocket ハンドシェイク失敗 (status / url)
```

### 例外のキャッチ

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import (
    ClientError,
    ClientConnectionError,
    ClientTimeoutError,
    HTTPStatusError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)

# HTTP リクエスト例外処理
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("サーバーに接続できません")
except ClientTimeoutError:
    print("リクエストがタイムアウトしました")
except ClientError as e:
    print(f"リクエストが失敗しました: {e}")

# WebSocket 例外処理
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"接続が切断されました: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"ハンドシェイクが失敗しました: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket エラー: {e}")
```

### 統一キャッチ

`ClientError` を使用して HTTP/WS クライアントリクエスト例外を一括してキャッチします：

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"クライアントエラー: {e}")
```

### HTTPStatusError

リクエスト後にステータスコードを確認して例外を投げる必要がある場合、手動で使用できます：

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## アダプターでの使用

アダプターはグローバルクライアントまたは独自のクライアントインスタンスを使用して、プラットフォームAPIリクエストを送信できます：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.Core.Bases.errors import ClientError

class MyAdapter(BaseAdapter):
    async def call_api(self, endpoint, **params):
        try:
            resp = await client.post(
                f"https://api.platform.com/{endpoint}",
                json=params,
                headers={"Authorization": f"Bearer {self.token}"},
            )
            return await resp.json()
        except ClientError as e:
            self.logger.error(f"API 調用失敗: {e}")
            raise
```

> `from ErisPulse import sdk` で `sdk.client` を使用することも可能で、効果は同じです。

## 最適実践

1. **グローバルクライアントを優先する**：`from ErisPulse.Core import client` を使用してグローバルシングルトンを取得し、フレームワークによる統一管理と監視が容易になります
2. **クライアントの標準インターフェースを使用する**：`text()` / `json()` / `content` と `headers` / `url` などの独自型を使用してレスポンスをアクセスし、将来下層実装を変更してもコードを変更する必要がありません。抽象面で表現できない場合にのみ `raw` 逃げ穴を使用してください
3. **ErisPulse 例外体系を使用する**：`sdk.client` でリクエストする際は、下層ライブラリの例外ではなく `ClientError` をキャッチして、特定の HTTP ライブラリに依存しないコードを保証します。下層ライブラリを直接使用する古いコードは影響を受けません
4. **適切なタイムアウトを設定する**：APIの応答速度に応じて適切なタイムアウト時間を設定し、長時間のブロッキングを避ける
5. **リトライメカニズムを使用する**：不安定なAPIに対してリトライを有効にして、信頼性を高める
6. **リクエスト統計を監視する**：`sdk.client.stats` または `client.request` ライフサイクルイベントを使用してリクエスト状況を監視する
7. **WebSocket では高級メソッドを使用する**：`iter_text` / `iter_json` などの高級メソッドを優先し、メッセージタイプを区別する必要がある場合にのみ `iter_messages` を使用する；WS/SSE の共通インターフェースは独自型と `ClientError` 家族の例外のみを使用する
8. **SSE では非同期コンテキストを使用する**：`async with client.sse(url) as stream` を使用してライフサイクルを管理し、早期終了やキャンセル時に自動的に接続を解放する



### SQL 查询构建器

# SQL クエリビルダ

> [!TIP]
> **この章を読む必要があるのは**：チェーン形式のSQLクエリやカスタムストレージバックエンドが必要な場合。不要な場合はスキップしても、他の機能に影響はありません。

ErisPulseのStorageモジュールは、チェーン形式の呼び出しスタイルを持つ汎用SQLクエリビルダを提供しており、カスタムテーブルの作成、クエリ、更新、削除操作をサポートしています。

## アーキテクチャ設計

```
Bases/storage.py                    Core/storage.py
┌─────────────────────┐             ┌──────────────────────────┐
│  BaseStorage (ABC)  │◄────────────│  StorageManager          │
│  BaseQueryBuilder   │             │  (backend dispatch:      │
│    (ABC)            │             │   sqlite/mysql/postgres) │
└─────────────────────┘             │  SQLiteQueryBuilder      │
                                    │  AlterTableBuilder       │
                                    └──────────────────────────┘
```

- `BaseStorage` / `BaseQueryBuilder` は抽象基底クラスで、統一されたインターフェースを定義します。フレームワークにはSQLite / MySQL / PostgreSQLの3つの実装が内蔵されています（カスタムバックエンドもこのように拡張可能です。[ストレージバックエンド](storage-backends.md)を参照）。
- `StorageManager` は `ErisPulse.storage.backend` 設定に従って具体的なバックエンドをスケジュールし、デフォルトではSQLiteを使用します。完全な後方互換性を保証します。

## 導入

```python
from ErisPulse import sdk
# または
from ErisPulse.Core import storage

# ABC基底クラス（型注釈やカスタム実装に使用）
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

## テーブル管理

### テーブル作成

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
    "age": "INTEGER DEFAULT 0",
    "email": "TEXT"
})
```

### テーブルの存在確認

```python
if sdk.storage.HasTable("users"):
    print("users テーブルは既に存在します")
```

### テーブルの削除

```python
sdk.storage.DropTable("users")
```

### テーブル構造の変更

```python
# 列の追加
sdk.storage.AlterTable("users").AddColumn("email", "TEXT").Execute()

# テーブル名の変更
sdk.storage.AlterTable("users").RenameTo("members").Execute()

# 複数の操作をチェーン
sdk.storage.AlterTable("users") \
    .AddColumn("phone", "TEXT") \
    .AddColumn("address", "TEXT") \
    .Execute()
```

## チェーン形式のクエリ

### データの挿入

```python
# 単一行挿入（辞書を渡す）
sdk.storage.Table("users").Insert({"name": "Alice", "age": 30}).Execute()

# バッチ挿入（辞書のリストを渡す）
sdk.storage.Table("users").InsertMulti([
    {"name": "Bob", "age": 25},
    {"name": "Charlie", "age": 35},
    {"name": "Dave", "age": 40}
]).Execute()
```

### データの取得

> **重要**：`Select()` は `list[tuple]`（タプルのリスト）を返します。辞書ではありません。列の順序に従ってインデックスでアクセスする必要があります。

```python
# 全ての列を取得
rows = sdk.storage.Table("users").Select().Execute()
# rows: [(1, "Alice", 30), (2, "Bob", 25), ...]

# 指定の列を取得
rows = sdk.storage.Table("users").Select("name", "age").Execute()
# rows: [("Alice", 30), ("Bob", 25), ...]

# インデックスで値を取得
for row in rows:
    name = row[0]   # "Alice"
    age = row[1]    # 30
```

#### タプルを辞書に変換する

`ToDict()` をチェーンで呼び出すことを推奨します。SELECTの結果は自動的に列名 → 値の辞書で返されます。

```python
# ToDict チェーン：結果は list[dict] で、列名はクエリのメタデータから自動的に取得されます（SELECT * でも同様にサポート）
rows = sdk.storage.Table("users").Select("name", "age").ToDict().Execute()
# rows: [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}, ...]

for row in rows:
    print(row["name"], row["age"])

# ExecuteOne でも同様に有効です
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ToDict() \
    .ExecuteOne()
# row: {"name": "Alice", "age": 30} または None
```

> `ToDict()` はチェーン形式のマーカー（selfを返す）です：`ToDict()` を呼び出さないチェーンは、元の `list[tuple]` の動作を完全に保持します。`copy()` はこのマーカーを保持します。

手動で zip を使用する方法（`ToDict()` と同等、チェーンを変更できない場合に適しています）：

```python
columns = ["id", "name", "age"]
rows = sdk.storage.Table("users").Select(*columns).Execute()

# 方法1：ループ内で zip
for row in rows:
    record = dict(zip(columns, row))
    print(record["name"], record["age"])

# 方法2：一度に辞書のリストに変換
records = [dict(zip(columns, row)) for row in rows]
```

#### 単一行の取得

```python
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ExecuteOne()

# row は tuple または None
if row is not None:
    name = row[0]  # "Alice"
    age = row[1]   # 30
```

### 条件フィルタ

> `Where(condition, *params)` は複数のパラメータを渡すことができ、複数の `?` 占位符に対応します。

```python
# 単一条件（1つの占位符、1つのパラメータ）
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 18) \
    .Execute()

# 1つの Where で複数の占位符を使用
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ? AND age < ?", 20, 40) \
    .Execute()

# Where を複数回呼び出す（AND接続）
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 20) \
    .Where("age < ?", 40) \
    .Execute()
```

### ソート、ページング

```python
# 昇順
rows = sdk.storage.Table("users").Select("name", "age") \
    .OrderBy("name") \
    .Execute()

# 降順
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("age", desc=True) \
    .Execute()

# ページング
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("id") \
    .Limit(10) \
    .Offset(20) \
    .Execute()
```

### データの更新

```python
# 条件付き更新
sdk.storage.Table("users") \
    .Update({"age": 31}) \
    .Where("name = ?", "Alice") \
    .Execute()

# 全件更新
sdk.storage.Table("users") \
    .Update({"status": "active"}) \
    .Execute()
```

### データの削除

```python
# 条件付き削除
sdk.storage.Table("users") \
    .Delete() \
    .Where("name = ?", "Bob") \
    .Execute()

# 全件削除
sdk.storage.Table("users").Delete().Execute()
```

### カウントと存在確認

```python
# カウント
count = sdk.storage.Table("users").Count()
count = sdk.storage.Table("users").Where("age > ?", 18).Count()

# 存在確認
exists = sdk.storage.Table("users").Where("name = ?", "Alice").Exists()
```

## クエリ条件の再利用

`copy()` を使用してビルダを深くコピーし、基本的な条件を再利用します。

```python
base = sdk.storage.Table("users").Where("age > ?", 20)

# 同じ条件に基づいてクエリを実行
rows = base.copy().Select("name").OrderBy("name").Limit(5).Execute()

# 同じ条件に基づいてカウント
count = base.copy().Count()

# 同じ条件に基づいて存在確認
exists = base.copy().Where("name = ?", "Alice").Exists()
```

## ビルダのリセット

```python
builder = sdk.storage.Table("users").Select("name").Where("age > ?", 18)
builder.clear()

# クエリを再構築
builder.Select("name", "age").Where("name = ?", "Alice")
rows = builder.Execute()
```

## トランザクションでの使用

チェーン形式の操作はトランザクションを完全にサポートします。

```python
# トランザクションをコミット
async with sdk.storage.atransaction():
    sdk.storage.Table("users").Insert({"name": "Eve", "age": 22}).Execute()
    sdk.storage.Table("users").Update({"age": 23}).Where("name = ?", "Eve").Execute()

# ロールバックの例
try:
    async with sdk.storage.atransaction():
        sdk.storage.Table("users").Delete().Where("name = ?", "Alice").Execute()
        raise Exception("force rollback")
except Exception:
    pass
# Aliceのレコードは依然として存在します
```

## 異スレッド非同期API

2.8.0からストレージ層は非同期を原生のメインインターフェースとしており、すべての終了メソッドには対応する `a` 前置の非同期版があります。イベントループのブロッキングを避けるために、非同期ハンドラ内では非同期版を使用することを推奨します。

```python
# 非同期トランザクション
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", {"nested": True})

# 非同期チェーン形式クエリ
rows = await sdk.storage.Table("users").Select("name", "age").ToDict().aExecute()
row = await sdk.storage.Table("users").Select("*").Where("id = ?", 1).aExecuteOne()
total = await sdk.storage.Table("users").Where("age > ?", 18).aCount()
exists = await sdk.storage.Table("users").Where("name = ?", "Alice").aExists()

# 非同期KV
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()
```

| 同スレッド（互換層） | 非同期原生 |
|------|------|
| `get` / `set` / `delete` | `aget` / `aset` / `adelete` |
| `get_all_keys` / `clear` | `aget_all_keys` / `aclear` |
| `get_multi` / `set_multi` / `delete_multi` | `aget_multi` / `aset_multi` / `adelete_multi` |
| `transaction()` | `atransaction()` |
| `CreateTable` / `DropTable` / `HasTable` | `aCreateTable` / `aDropTable` / `aHasTable` |
| `Execute` / `ExecuteOne` / `Count` / `Exists` | `aExecute` / `aExecuteOne` / `aCount` / `aExists` |

## 戻り値の説明

| 操作 | 戻り値の型 | 説明 |
|------|---------|------|
| `Select().Execute()` | `list[tuple]` | 列順に並んだタプルのリスト |
| `Select().ExecuteOne()` | `tuple \| None` | 単一行のタプルまたはNone |
| `Insert().Execute()` | `int` | 影響を受けた行数 |
| `InsertMulti().Execute()` | `int` | 挿入された行数 |
| `Update().Execute()` | `int` | 影響を受けた行数 |
| `Delete().Execute()` | `int` | 影響を受けた行数 |
| `Count()` | `int` | マッチする行数 |
| `Exists()` | `bool` | 存在するかどうか |

### 戻り値の処理例

```python
# Selectはタプルを返し、インデックスで値を取得します
rows = sdk.storage.Table("users").Select("name", "age").Execute()
first_name = rows[0][0]  # 1行目の1列目のname
first_age = rows[0][1]   # 1行目の2列目のage

# 推奨：列名リスト + zipで辞書に変換し、コードの可読性を高めます
cols = ["name", "age"]
rows = sdk.storage.Table("users").Select(*cols).Execute()
for row in rows:
    d = dict(zip(cols, row))
    print(d["name"], d["age"])

# ExecuteOneは単一行のタプルまたはNoneを返します
row = sdk.storage.Table("users").Select("name").Where("id = ?", 1).ExecuteOne()
name = row[0] if row else None

# Insert/Update/Deleteは影響を受けた行数を返します
affected = sdk.storage.Table("users").Delete().Where("age < ?", 18).Execute()
print(f"削除したレコード数: {affected}")
```

## パラメータ化クエリ

すべてのWHEREのパラメータは `?` 占位符を使用し、`Where()` の追加パラメータとして渡します（**タプルやリストではありません**）。

```python
# 正しい ✓ — 複数のパラメータを個別に渡す
sdk.storage.Table("users").Where("age > ? AND name = ?", 18, "Alice").Execute()

# 正しい ✓ — Whereを複数回呼び出す
sdk.storage.Table("users").Where("age > ?", 18).Where("name = ?", "Alice").Execute()

# 間違っている ✗ — タプルを渡さないでください
sdk.storage.Table("users").Where("age > ? AND name = ?", (18, "Alice")).Execute()
# これはタプル全体を最初の占位符の値として扱います

# 間違っている ✗ — SQLインジェクションのリスクがあります
sdk.storage.Table("users").Where(f"name = '{user_input}'").Execute()
```

### Whereのパラメータ渡しルール

```python
# Where(condition: str, *params: Any)
# paramsは可変長引数で、個別に渡すだけです

# 単一のパラメータ
.Where("name = ?", "Alice")

# 複数のパラメータ
.Where("age > ? AND age < ?", 18, 60)

# LIKEクエリ
.Where("name LIKE ?", "A%")

# INクエリ（手動で占位符を構築する必要があります）
.Where("name IN (?, ?, ?)", "Alice", "Bob", "Charlie")
```

## カスタムストレージバックエンド

2.8.0から抽象層は**非同期メソッドを原生契約**としています：`BaseStorage` を継承して非同期抽象メソッドを実装し、同スレッドの `get/set/Execute` などは基底クラスが自動的にブリッジで提供します。

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder

class MyQueryBuilder(BaseQueryBuilder):
    async def aExecute(self):
        # 実際の実行ロジックを実装します
        ...

    async def aExecuteOne(self):
        ...

    async def aCount(self):
        ...

    async def aExists(self):
        ...

class MyStorage(BaseStorage):
    async def aget(self, key, default=None):
        ...

    async def aset(self, key, value):
        ...

    # 他の非同期抽象メソッドとトランザクション接続のhookを実装します ...
    def Table(self, table_name):
        return MyQueryBuilder(self, table_name)
```

> [!TIP]
> トランザクション接続ルーティング（`conn`キーワード引数）を実装したくない場合は、クラス属性を
> `_SUPPORTS_CONN_ROUTING = False`（デフォルト）のままにしておけば、トランザクション機能は使用可能です（分離性は制限されます）。
> 純粋なSQLバックエンドの場合は、`Core/Bases/sql_base.py` の `SQLStorageBase` +
> `SQLQueryBuilder` を直接継承し、接続管理と方言実行のフーニャルを提供するだけで、
> [ストレージバックエンド](storage-backends.md)を参照してください。



### 生命周期管理

# ライフサイクル管理

> [!TIP]
> **この記事を読むべきタイミング**：フレームワークのライフサイクルイベント（起動 / 加載 / 状態変化）をサブスクライブする必要がある場合。不要な場合はスキップしても、他の機能の使用に影響はありません。

> **この記事でわかること**：ライフサイクルイベントの登録 / トリガー / 定向配信メカニズム、4種類のトリガーAPIの違いと選択方法、フレームワークが事前に埋め込んだすべてのフックポイント（core / module / adapter / server / messageなど）のデータ形式。
>
> **この記事では扱わないこと**：モジュール自身が実装するライフサイクルメソッド（`on_load` / `on_unload`、[モジュール開発ガイド](../developer-guide/modules/getting-started.md)参照）；起動プロセスの各段階の詳細（[起動フローと手動制御](startup.md)参照）。

モジュールのロード失敗、設定の変更、メッセージの送信、コマンドの実行などの節目に通知を受け取り、独自のロジック（監査、統計、アラート、連動）を実行したい場合は、フレームワークのライフサイクルイベントをサブスクライブしてください。フレームワークは各重要な節点にフックポイントを埋め込んでおり、`@sdk.lifecycle.on("イベント名")` で一行で接続できます。本文末尾には、すべてのフックポイントの一覧が付いています。

システムは3種類のトリガー方法をサポートしています：
- `await lifecycle.emit("event", data)` — 精簡版、任意のデータを渡す（`to="Owner"` の場合、指定したオーナーにだけ配信）
- `lifecycle.emit_sync("event", data)` — 同期版（非非同期コンテキストで使用）
- `await lifecycle.submit_event("event", ...)` — 旧版と互換、標準イベント形式を自動構築

## イベント処理メカニズム

### ハンドラの登録

```python
from ErisPulse import sdk

# デコレータ形式
@sdk.lifecycle.on("module.load")
async def on_module_load(data):
    print(f"モジュールのロード: {data}")

# プログラミング形式での登録
sdk.lifecycle.register("module.load", on_module_load, priority=10)

# 登録解除
sdk.lifecycle.unregister("module.load", on_module_load)

# オーナーごとの一括登録解除（モジュール/アダプターのアンロード時にフレームワークが自動的に呼び出す）
removed = sdk.lifecycle.unregister_by_owner("MyModule")
print(f"クリーンアップされたライフサイクルフック: {removed} 個")
```

### 优先度

ハンドラは `priority` パラメータをサポートし、数値が大きいほど先に実行されます（モジュールローダーと同様）：

```python
@sdk.lifecycle.on("adapter.event.receive", priority=10)  # 最初に実行
async def first_handler(data):
    pass

@sdk.lifecycle.on("adapter.event.receive", priority=0)  # 後に実行
async def second_handler(data):
    pass
```

### 点式構造イベント

イベントをトリガーすると、その親イベントもトリガーされます：
- `module.load` をトリガーすると、`module` もトリガーされます
- `adapter.event.receive` をトリガーすると、`adapter.event` と `adapter` もトリガーされます

### ワイルドカード

`*` を登録することで、すべてのイベントをキャッチできます：

```python
@sdk.lifecycle.on("*")
async def on_anything(data):
    print(f"イベントを受信: {data}")
```

### 定向配信（emit to=）

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

`emit()` で `to` パラメータを指定すると、定向配信モードになります。イベントは、その所有者（owner）として登録されたハンドラにだけ配信されます（モジュールの `on_load` 内で登録されたフックは、自動的にそのモジュールに所属します）。他のモジュールやワイルドカード `*` ハンドラは感知しません。

```python
# 投递方：イベントは Chat モジュールが登録したフックにだけ配信
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")

# 訂閱方（Chat モジュール内）：同名フックを登録し、owner は登録時に自動的に記録される
@sdk.lifecycle.on("message_received")
async def on_message_received(data): ...

@sdk.lifecycle.on("message")   # 点式の親プレフィックスも同様に有効（owner でフィルタリング）
async def on_any(data): ...
```

- 対象の owner に登録されたフックがない場合 → イベントは**消費されない**（`has_handlers()` で事前に検出可能）
- `data` が dict の場合、自動的に `_trace_id` を含める（既存値を上書きしない）
- `emit_sync` / `submit_event` でも `to=` パラメータをサポート
- モジュール間通信の3層モデル（RPC / 定向 / ブロードキャスト）は [モジュール間通信](module-communication.md) を参照

### 一回限りの登録（once）

2.7.0 から、`lifecycle.once()` で登録したハンドラは**一度トリガーされると自動的に登録解除**されます。これは「初回完了」のような一回限りのフックに適しています：

```python
@sdk.lifecycle.once("core.init.complete")
async def on_first_ready(data):
    print("初回完了、以降はトリガーされない")
```

- `on()` と同じ優先度パラメータの意味（`priority` 数値が大きいほど先に実行）
- 自動的に登録解除され、手動で `unregister` する必要はない
- 同期/非同期ハンドラの両方をサポート

### 監視者検索（has_handlers）

ホットパスの短絡処理では、`has_handlers()` を使って監視者がいるかどうかを事前に判断し、不要なイベントのループやタスクのスケジューリングを避けることができます：

```python
if sdk.lifecycle.has_handlers("message.sending"):
    await sdk.lifecycle.emit("message.sending", send_ctx)
```

- 精確なイベント名、ワイルドカード `*`、親イベントの3つのマッチングをカバー
- 監視者がいない場合は `False` を返し、`emit` を安全にスキップできる

## フックブレークポイント一覧

プラットフォームからフレームワークに入った 1 件のメッセージが処理完了までに辿る、典型的なライフサイクルイベントのシーケンス：

```mermaid
sequenceDiagram
    participant P as プラットフォーム
    participant A as アダプター
    participant F as フレームワークコア
    participant M as モジュールハンドラー

    P->>A: ネイティブイベント到着
    A->>F: adapter.event.receive（最も早期）
    F->>F: event.pre_process（ハンドラー実行前）
    F->>M: ハンドラーへディスパッチ（コマンド/メッセージ/通知など）
    M->>M: command.matched / command.executed
    M->>F: event.reply()
    F->>F: message.sending（送信前）
    F->>A: SendDSL による送信
    A->>P: プラットフォームへ送信
    A->>F: message.sent（送信完了）
    F->>F: adapter.event.dispatched（ディスパッチ完了）
```

フレームワークには以下のフックブレークポイントが組み込まれており、ユーザーは `@sdk.lifecycle.on()` を使って任意のブレークポイントをリッスンし、カスタムロジックを実装できます。

### コア初期化

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `core.init.start` | SDK 初期化の開始 | `{}` |
| `core.init.stage` | 初期化の各段階の開始（バックグラウンドで発火） | `{"stage": str}`。値：`discovery` / `adapter_register` / `adapter_start` / `module_register` / `module_init` / `adapter_start_deferred` / `router_start` |
| `core.init.complete` | SDK 初期化の完了 | `{"duration": float, "success": bool, "stages": {stage: float}, "adapters": {"enabled": [str], "disabled": [str]}, "modules": {"enabled": [str], "disabled": [str]}, "error": str(失敗時のみ)}` |
| `core.uninit.complete` | SDK のアンイニシャライズ完了 | `{"duration": float, "success": bool, "adapters_closed": int, "modules_unloaded": int, "module_properties_cleared": int, "module_properties_to_clear": [str], "error": str(失敗時のみ)}` |

**例：起動進捗の表示**

```python
@sdk.lifecycle.on("core.init.stage")
def show_stage(data):
    print(f"[起動] フェーズに入りました: {data['stage']}")
```

### 設定変更

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `config.set` | 設定項目が変更された | `{"key": str, "old_value": Any, "new_value": Any}` |
| `config.updated` | config.toml の外部編集後にツリー全体の変更を検出 | `{"old_config": dict, "new_config": dict, "config_file": str}` |

**例：設定の監査**

```python
@sdk.lifecycle.on("config.set")
def audit_config(data):
    print(f"[監査] {data['key']}: {data['old_value']} -> {data['new_value']}")
```

### モジュールライフサイクル

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `module.register` | モジュールクラスがマネージャーに登録される | `{"module_name": str, "success": bool}` |
| `module.load` | モジュールのロード完了（インスタンス化成功）。失敗時は payload に `"error": str, "traceback": str` が追加で含まれる（失敗時の情報は `module.last_error(名前)` でも照会可能） | `{"module_name": str, "success": bool}` |
| `module.init` | モジュールの初期化完了（遅延ロードを含む） | `{"module_name": str, "success": bool}` |
| `module.before_unload` | アンロードパイプラインの最初のステップ（`on_unload` とリソース回収より前に実行。モジュールインスタンスフック `on_before_unload` も同時に発火） | `{"module_name": str, "reason": str}`。`reason` の値：`unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.sleep` | モジュールのスリープ完了（遅延ロード休眠：リソースは解放済み、アクセス時に自動的に復帰） | `{"module_name": str, "success": bool}` |
| `module.unload` | モジュールのアンロードまたは無効化（`disable` と `unload` は依存側に対等に通知され、`on_dependency_lost` の契約に「無効化」を含む） | `{"module_name": str, "success": bool, "reason": str}`。`reason` の値：`unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.rollback` | ホットリロード失敗時のロールバック完了（スナップショット復元 + 旧インスタンスの `on_load` 再実行後） | `{"module_name": str, "success": bool}`。`success` は `on_load` の再実行が成功したかを示す（False の場合、旧インスタンスはクリーンアップ済み状態のまま） |
| `module.reload` | モジュールのホットリロード完了（依存側のカスケードリロードを含む） | `{"module_name": str, "success": bool, "full": bool, "duration_ms": int}`。単一モジュールの場合は `"identity_changed": bool`（False = プロセス内で古いコードが実行されている可能性あり、C 拡張のキャッシュなど）と `"version_old": str, "version_new": str` も含まれる。全量リロード（`reload_all`）時は `module_name` が `"All"` となり、payload に `"results": dict[str, bool]` が追加で含まれる |

> **モジュールインスタンスフック `on_before_unload`**：`module.before_unload` イベントに対応するオプションのライフサイクルメソッドです。`event["reason"]` に呼び出しの目的が示されるため、リソース解放前に状態を `sdk.storage` に保存しておき、復帰 / リロード後に `on_load` で復元するのに適しています（遅延ロード休眠の状態継続はまさにこれに基づいています）。フックが失敗した場合は警告が出るだけで、アンロード処理はブロックされません。

### アダプターライフサイクル

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `adapter.load` | アダプターの登録完了 | `{"platform": str, "success": bool}` |
| `adapter.reload` | アダプターのコードレベル ホットリロード完了 | `{"adapter_name": str, "success": bool, "full": bool, "duration_ms": int, "identity_changed": bool, "version_old": str, "version_new": str, "was_started": bool, "source": str}`。`identity_changed=False` = プロセス内で古いコードが実行されている可能性あり |
| `adapter.rollback` | アダプターのホットリロード失敗時ロールバック完了（旧登録状態の復元後） | `{"adapter_name": str, "replayed": bool, "success": bool}`。`replayed=True` は旧インスタンスの `start()` を再実行済みであることを示し、`success` は再実行が成功したかを示す |
| `adapter.start` | アダプターの起動 | `{"platforms": [str]}` |
| `adapter.status.change` | アダプターの状態変化 | `{"platform": str, "status": str, "retry_count": int, "error": str(失敗時のみ)}`。status の全値：`starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency` / `disabled` |
| `adapter.stop` | アダプターの停止 | `{"platforms": [str]}` |
| `adapter.stopped` | アダプターの停止完了 | `{"platforms": [str]}` |
| `adapter.bot.online` | Bot オンライン | `{"platform": str, "bot_id": str, "info": dict, "status": str}` |
| `adapter.bot.offline` | Bot オフライン | `{"platform": str, "bot_id": str, "status": str}` |

### イベント受信と処理

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `adapter.event.receive` | 外部プラットフォームイベントの受信（最も早期） | `{"platform": str, "event_type": str, "raw_event_type": str}` |
| `adapter.event.blocked` | ミドルウェアによるイベント拒否（`False` を返す。イベントは破棄され、どのハンドラーにも渡されない） | `{"middleware": str, "platform": str, "event_type": str, "detail_type": str, "event": dict, "_trace_id": str}` |
| `adapter.event.dispatched` | イベントのディスパッチ完了 | `{"platform": str, "event_type": str, "raw_event_type": str, "onebot_handlers_count": int}` |
| `event.pre_process` | イベントハンドラー実行開始前 | `{"event_type": str, "platform": str, "detail_type": str}` |

**例：イベント統計**

```python
event_counter = {}

@sdk.lifecycle.on("adapter.event.receive")
def count_events(data):
    platform = data["platform"]
    event_counter[platform] = event_counter.get(platform, 0) + 1

@sdk.lifecycle.on("adapter.event.dispatched")
def log_unhandled(data):
    if data["onebot_handlers_count"] == 0:
        print(f"[未処理] {data['platform']}/{data['event_type']}")
```

### メッセージ送信

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `message.sending` | メッセージ送信直前 | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |
| `message.sent` | メッセージ送信完了 | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |

**例：メッセージ送信の監査**

```python
@sdk.lifecycle.on("message.sending")
def log_sending(data):
    print(f"[送信] -> {data['platform']}/{data['detail_type']}/{data['target_id']} via {data['method']}")
```

### コマンドシステム

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `command.matched` | コマンドがマッチし実行直前 | `{"command": str, "args": list[str], "platform": str, "user_id": str}` |
| `command.executed` | コマンド実行完了 | `{"command": str, "args": list[str], "platform": str, "user_id": str, "success": bool, "error": str(失敗時のみ)}` |

**例：コマンド統計**

```python
@sdk.lifecycle.on("command.matched")
def count_commands(data):
    print(f"[コマンド] /{data['command']} from {data['user_id']}@{data['platform']}")
```

### HTTP ルーティング

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `server.request` | HTTP リクエスト受信 | `{"method": str, "path": str, "client_ip": str, "request_id": str}` |
| `server.response` | HTTP レスポンス送信 | `{"method": str, "path": str, "status_code": int, "client_ip": str, "request_id": str}` |

> `request_id` は [X-Request-ID リクエスト相関 ID](router.md#请求关联-idx-request-id) です。クライアントのリクエストヘッダーを優先して使用し、なければ UUID を自動生成します。これを使ってリクエストとレスポンスの 2 つのイベントを関連付けることができます。

**例：リクエストログ**

```python
@sdk.lifecycle.on("server.response")
def log_http(data):
    print(f"[HTTP] {data['method']} {data['path']} -> {data['status_code']}")
```

### WebSocket

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `server.start` | ルーティングサーバーの起動 | `{"base_url": str, "host": str, "port": int, "success": bool, "error": str(失敗時のみ)}` |
| `server.stop` | ルーティングサーバーの停止 | `{}` |
| `server.websocket.connect` | WebSocket 接続の確立 | `{"path": str, "module_name": str, "client_ip": str}` |
| `server.websocket.disconnect` | WebSocket 接続の切断 | `{"path": str, "module_name": str, "reason": str, "error": str(例外時のみ)}` |

**例：WebSocket 接続モニタリング**

```python
@sdk.lifecycle.on("server.websocket.connect")
def on_ws_connect(data):
    print(f"[WS] 接続: {data['path']} from {data['client_ip']}")

@sdk.lifecycle.on("server.websocket.disconnect")
def on_ws_disconnect(data):
    print(f"[WS] 切断: {data['path']} ({data['reason']})")
```

### ストレージ接続状態

ストレージバックエンド接続プールの確立・障害・復旧（いずれもバックグラウンドで発火し、ストレージ操作をブロックしません）：

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `storage.ready` | ストレージバックエンドの接続プール準備完了（イベントループごとの最初のプール構築成功時） | `{"backend": str}` |
| `storage.unreachable` | 接続リトライを使い切りクールダウン期間に移行（期間中の操作は即座に失敗） | `{"backend": str, "error": str, "cooldown": float}` |
| `storage.recovered` | クールダウン終了後に再接続が成功し、ストレージが再び利用可能に | `{"backend": str}` |

**例：ストレージ障害アラート**

```python
@sdk.lifecycle.on("storage.unreachable")
def alert_storage_down(data):
    print(f"[アラート] ストレージバックエンド {data['backend']} に到達できません: {data['error']}、{data['cooldown']}秒後に自動再接続します")

@sdk.lifecycle.on("storage.recovered")
def notify_storage_back(data):
    print(f"[復旧] ストレージバックエンド {data['backend']} が利用可能に戻りました")
```

### HTTP クライアント

`sdk.client` のリクエストと接続イベント（いずれもバックグラウンドで発火）：

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `client.request.success` | HTTP リクエスト成功 | `{"method": str, "url": str, "status": int, "elapsed": float}` |
| `client.request.failed` | HTTP リクエストのリトライを使い切り最終的に失敗 | `{"method": str, "url": str, "error": str, "attempts": int, "elapsed": float}` |
| `client.ws.connect` | WebSocket 接続の確立 | `{"url": str}` |

### 国際化

| フック名 | 発火タイミング | データ |
|---------|---------|------|
| `i18n.language.changed` | フレームワーク言語の切替（`i18n.set_language`） | `{"language": str, "previous": str}` |

## 標準イベント定義

```python
STANDARD_EVENTS = {
    "core": ["init.start", "init.stage", "init.complete", "uninit.complete"],
    "module": ["load", "before_unload", "init", "sleep", "unload", "register", "reload"],
    "adapter": [
        "load", "start", "status.change", "reload", "stop", "stopped",
        "event.receive", "event.blocked", "event.dispatched",
        "bot.online", "bot.offline",
    ],
    "server": [
        "start", "stop",
        "request", "response",
        "websocket.connect", "websocket.disconnect",
    ],
    "event": ["pre_process"],
    "message": ["sending", "sent"],
    "command": ["matched", "executed"],
    "config": ["set", "updated"],
    "storage": ["ready", "unreachable", "recovered"],
    "client": ["request.success", "request.failed", "ws.connect"],
    "i18n": ["language.changed"],
}
```

## 完全なAPIリファレンス

### 登録と解除

| メソッド | 説明 |
|------|------|
| `@lifecycle.on(event, *, priority=0)` | デコレータでハンドラを登録 |
| `lifecycle.register(event, handler, *, priority=0)` | プログラミングで登録 |
| `lifecycle.unregister(event, handler=None)` | ハンドラの登録解除（handler=Noneの場合は、該当イベントのすべてのハンドラを解除） |

### トリガー

| メソッド | 説明 |
|------|------|
| `await lifecycle.emit(event, data=None, *, to=None)` | 非同期でトリガー、ハンドラは**並列実行**（相互にブロックせず、返却時はすべて完了）、返り値は優先度順に連鎖的にdataを置き換え；`to` にオーナーを指定した場合は、特定のオーナーにだけ配信 |
| `lifecycle.fire(event, data=None, *, to=None)` | **バックグラウンドで発行（投げて即離）**：ハンドラはバックグラウンドタスクで並列実行、待機せず、返り値なし；ハンドラがいない場合はオーバーヘッドなし。高頻度ホットパスや観測イベント（`server.request` / `storage.ready`）に適する。停止シーケンスや順序依存消費（`config.set`）は `emit` を使う |
| `lifecycle.emit_sync(event, data=None, *, to=None)` | 同期でトリガー、非同期ハンドラは `create_task` でスケジュール |
| `await lifecycle.submit_event(event_type, *, source, msg, data, to=None, background=False)` | 旧版と互換、標準イベント形式を自動構築；`background=True` の場合は `fire` でバックグラウンドで発行 |

**4種類のトリガーAPIの比較**：

| メソッド | 呼び出し形態 | ハンドラの完了を待つか | 代表的な使用場面 |
|------|---------|------------------|---------|
| `emit` | `await`（非同期） | **待つ**——ハンドラは並列実行、完了時に返却、返り値は優先度順に連鎖的にdataを置き換え | 通常のトリガー；順序依存消費（`config.set`）や停止シーケンスは必ずこれを使う |
| `fire` | 直接呼び出し（同期で返却） | **待たない**——バックグラウンドタスクで並列実行、返り値なし；ハンドラがいない場合はオーバーヘッドなし | 高頻度ホットパスや観測イベント（`server.request` / `storage.ready`） |
| `emit_sync` | 直接呼び出し（同期） | 同期ハンドラは即時完了；非同期ハンドラは `create_task` でスケジュール（返り値は返せない） | 非非同期コンテキスト（同期コード）でイベントをトリガー |
| `submit_event` | `await`（非同期） | 待つ（`background=True` の場合は `fire` と同じで待たない） | 旧版と互換：`source` / `msg` / `timestamp` を自動構築する |

### ユーティリティ

| メソッド | 説明 |
|------|------|
| `lifecycle.start_timer(timer_id)` | タイマーの開始 |
| `lifecycle.get_duration(timer_id)` | 経過時間を取得（秒） |
| `lifecycle.stop_timer(timer_id)` | タイマーを停止し、経過時間を返す |
| `lifecycle.list_hooks()` | すべての登録されたフックとハンドラ数をリストアップ |
| `lifecycle.clear()` | すべてのハンドラとタイマーをクリア |

## モジュールでの使用例

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    async def on_load(self, event):
        # 簡単なメッセージ統計を実装
        self.msg_count = 0
        
        @sdk.lifecycle.on("adapter.event.receive")
        async def count(data):
            if data["event_type"] == "message":
                self.msg_count += 1
        
        # すべてのコマンドを監視
        @sdk.lifecycle.on("command.matched")
        async def log_cmd(data):
            sdk.logger.info(f"コマンド実行: /{data['command']} by {data['user_id']}")
        
        # 設定変更の監査
        @sdk.lifecycle.on("config.set")
        def audit(data):
            sdk.logger.info(f"設定変更: {data['key']} = {data['new_value']}")
```

## バックグラウンドタスクの所有と自動キャンセル

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

モジュールが作成した asyncio バックグラウンドタスクが `on_unload` でキャンセルされない場合、`self` の参照を保持し、モジュールインスタンスのガベージコレクションが行われず（ホットリロード後に古いインスタンスが残る）ます。フレームワークは以下のバックアップメカニズムを提供しています：

- **`self.spawn(coro)`**（モジュール内で推奨）：タスクは自動的にモジュール名に属し、モジュールのアンロード時にフレームワークは `on_unload` の**後に**未完了のタスクをキャンセルし、警告を記録します。
- **`spawn_background(coro)`**（`ErisPulse.runtime`）：自動的に現在の `owner_scope` コンテキストをキャプチャします。`cancel_owner_tasks(owner)` は所有者ごとにキャンセルし、`cancel_all_background_tasks()` は `sdk.uninit()` のバックアップとして使用されます。
- **`await_with_timeout(awaitable, timeout)`**（`ErisPulse.runtime`）：タイムアウト後に即座に返却する待機処理——タイムアウト後、内部タスクのキャンセルを開始し、`TimeoutError` を即座にスローします。`asyncio.wait_for` とは異なり、キャンセルされたコルーチンの終了を待たずに処理を進めます。フレームワークの閉じる / アンロードの処理では、統一してこのメソッドを使用します。
- **アダプター**：閉じる際にプラットフォーム名の下にあるバックグラウンドタスクも同様にバックアップキャンセルされます。

**メインループ登録前のタスク**（2.12+）：`spawn_background()` と `run_main_loop()`
利用可能なメインループがない場合、一時的なイベントループを作成するのではなく、待機キュー（上限 `PENDING_TASK_QUEUE_MAX`、デフォルト 1024）に投入します。`sdk.run()` でメインループを登録すると、キューが一括処理されます。キューが満杯の場合、新しいタスクは破棄され、警告が表示されます。所有者ごとにキャンセルすると、その所有者の待機タスクも同時に削除されます。終了時にまだタスクが残っている場合、警告が表示され、タスクは破棄されます。`run_main_loop()` はキューに投入する経路で `None` を返します。

```python
async def on_load(self, event):
    # 推奨：バックグラウンドタスクは self.spawn() を使用し、アンロード時にフレームワークが自動的にバックアップキャンセルします
    self.spawn(self._poll())

async def on_unload(self, event):
    # 精密な制御が必要な場合は、自らキャンセルして終了を待つことを推奨します
    if self._poll_task:
        self._poll_task.cancel()
        await asyncio.gather(self._poll_task, return_exceptions=True)

async def _poll(self):
    while True:
        await asyncio.sleep(60)
        ...
```

> [!IMPORTANT]
> フレームワークによるバックアップは**強制的なキャンセル**（`cancel_owner_tasks`）です。これは `on_unload` の返却後に実行されます。したがって、優雅な終了が必要なタスク（バッファのフラッシュ、ステートの永続化、接続の閉じる）は**必ず** `on_unload` で `cancel()` して `await` して終了処理を完了させる必要があります——バックアップによって終了処理が保証されるとは期待しないでください。フレームワークは「`self` を保持するタスクが残らないこと」を保証しますが、「優雅な終了」は保証しません。結果を `await` する必要があるタスクは、バックグラウンドタスクに割り当てず、直接 `await` してください。

## 注意事項

1. **ハンドラは同期または非同期**：システムは自動的に正しく呼び出します
2. **データの伝達**：`emit()` モードでは、ハンドラが `None` 以外の値を返すと、後続のハンドラに渡される `data` を変更します
3. **イベント名の命名規則**：点式構造のイベント名を使用することを推奨し、親イベントの監視が容易になります
4. **エラーの隔離**：1つのハンドラの例外は他のハンドラの実行に影響しません
5. **同期トリガーの制限**：`emit_sync()` では非同期ハンドラは fire-and-forget でスケジュールされ、返り値は返せません
6. **ライフサイクルのクリーンアップ**：`sdk.uninit()` を呼び出すと、すべての登録されたハンドラとタイマーがクリアされます
7. **ロード優先性**：フレームワーク初期化段階でイベントを監視したい場合は、高優先度を設定し、遅延ロードを無効化することを推奨します



### 懶加载系统

# ラグロードモジュールシステム

> [!TIP]  
> **この記事を読む必要があるタイミング**：ラグロードモジュールを使用する場合、または activate_on イベント駆動型のアクティベーションを使用する場合。それ以外の場合はスキップしても、他の機能の使用に影響はありません。

ErisPulse SDK のラグロードモジュールシステムは、モジュールの初期化を**実際にアクセスされたタイミングまで遅らせます**。起動フェーズではプレースホルダーエージェントのみを登録し、使用されなかったモジュールは起動時間やメモリを占有しません。

## 概要

ErisPulse のコア機能の 1 つである遅延ロードモジュールシステムは、以下の方法で動作します。

- **遅延初期化**：モジュールは、初めてアクセスされたときにのみ実際に読み込まれ、初期化されます。
- **透明な使用**：開発者にとって、遅延ロードモジュールは通常のモジュールと使用上ほとんど違いがありません。
- **自動依存管理**：モジュールの依存関係は、使用されるときに自動的に初期化されます。
- **ライフサイクルサポート**：`BaseModule` を継承したモジュールに対しては、ライフサイクルメソッドが自動的に呼び出されます。

## 動作原理

### LazyModule クラス

ラグジュアリー・ロード・システムの中心となるのが `LazyModule` クラスです。これは、最初にアクセスされたときにのみモジュールを実際に初期化するラッパーです。

### 初期化プロセス

モジュールが初めてアクセスされたとき、`LazyModule` は以下の操作を実行します：

1. モジュールクラスの `__init__` パラメータ情報を取得します
2. パラメータに基づいて `sdk` リファレンスを渡すかどうかを決定します
3. モジュールの `moduleInfo` 属性を設定します
4. `BaseModule` を継承したモジュールの場合、`on_load` メソッドを呼び出します
5. `module.init` ライフサイクルイベントをトリガーします

## イベント駆動型遅延起動（activate_on）

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

`lazy_load=True` のモジュールはデフォルトで**最初の属性アクセス時**にのみロードされます。モジュールがコマンド/イベントハンドラを登録している場合、従来の方法では `lazy_load=False` として即時ロードするしかありませんでした。`activate_on` は第三の選択肢を提供します：**トリガを宣言し、最初の一致するイベント/コマンドが到着した時点でモジュールを自動的にアクティブ化する**——メモリに常駐させることなく、トリガのエントリポイントを失うこともありません。

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,
            activate_on=[
                # ---- イベントトリガ（受動的到着、ユーザーの意識を必要としない）----
                "message",                                    # タイプレベル：任意のメッセージイベント
                {"notice": "group_member_increase"},          # タイプ + 単一 detail_type
                {"message": ["private", "group"]},            # タイプ + 複数 detail_type

                # ---- コマンドトリガ（能動的入力、Help に表示されるプレースホルダーコマンド）----
                {"command": "roll"},                          # 簡易表記：コマンド名
                {"command": ["roll", "dice"]},                # コマンド名リスト
                {"command": {                                 # dict 形式で宣言（name は必須）
                    "name": "dice",
                    "help": "サイコロを振る",
                    "usage": "/dice",
                    "group": "娯楽",
                    "aliases": ["d"],
                    "hidden": False,
                }},
            ],
        )
```

### コマンド dict 形式の宣言パラメータ

dict 形式は `@command()` デコレータのユーザーレベルのパラメータを反映し、モジュールのロード前にプレースホルダーコマンドを登録するのに使用されます。

| パラメータ | 型 | デフォルト | 説明 |
|------|------|------|------|
| `name` | `str` | **必須** | コマンド名；`on_load` での `@command(name)` と一致する必要がある。一致しない場合、アクティブ化後にプレースホルダーが削除され、コマンドは存在しなくなる |
| `help` | `str` | フォールバックチェーン | Help に表示される説明；未宣言の場合、フォールバックチェーンから値を取得する（以下参照） |
| `usage` | `str` | 自動生成 | 使用法行；デフォルトは `{prefix}{name}` |
| `group` | `str` | `None` | コマンドグループ |
| `aliases` | `list[str]` | `[]` | 別名を同時に登録し、**別名の入力でもトリガとして機能する** |
| `hidden` | `bool` | `False` | `True` の場合、プレースホルダーコマンドも非表示（アクティブ化後の実際のコマンドの非表示の意味と一致）；コマンド名を知っているユーザーの入力でもトリガとして機能する |

**サポートされていない** `priority` / `permission` / `master`：プレースホルダーコマンドの役割はトリガの起動だけであり、権限チェックはアクティブ化後の実際のコマンドが実行する（プレースホルダー段階で権限チェックを行うと、「コマンド入力による起動」が無効になる）。

### 占位コマンドの Help フォールバックチェーン

モジュールがロードされていない場合、Help に表示されるコマンドの説明は以下の順序で取得されます（最初に見つかった値を使用）：

1. dict 形式で宣言されたコマンドレベルの `help`（最も正確）
2. モジュールの `get_meta()` の `description`
3. モジュールの `__description__` 属性
4. パッケージのメタデータの `Summary`（PyPI パッケージの概要）
5. 一般的なメッセージ：「このコマンドは遅延ロードモジュール X から来ています。初めて使用すると、モジュールが自動的にロードされます」

### トリガの意味

- **イベントスタブ**：対応するイベントマネージャーに非常に低い優先度（`ACTIVATION_STUB_PRIORITY`）で登録され、すべての通常のハンドラの後にバックアップとしてトリガされる。アクティブ化後、現在のイベントはモジュールの実際のハンドラに転送される
- **コマンドスタブ**：プレースホルダーコマンドを登録する。アクティブ化後、プレースホルダーは削除され、実際のコマンドがトリガを引き継ぐ
- **再入防止**：`asyncio.Lock` を使用して、並行トリガ時に一度だけアクティブ化されるように保証する
- **スコープフィルタリング**：スタブにはモジュールの所有者アイデンティティが含まれ、モジュールが Bot / セッション / プラットフォームに対して有効化されていない場合はトリガされない
- **失敗時の処理**：アクティブ化に失敗した場合はクールダウン期間（`ACTIVATE_RETRY_COOLDOWN_SECS`、30秒）に入る。クールダウン中はイベントが短絡的に処理され、繰り返し試行されない。クールダウン後に再トリガされると、自動的に再試行され、スタブは全期間保持される
- **重複排除**：同名のコマンドが簡易表記と dict 形式で混在して宣言された場合、重複は排除され（dict が優先される）。dict で `name` が欠落している、またはイベントの `detail_type` が dict として誤って記述された場合は警告が表示され、無視される

> アーキテクチャ図と完全な意味については、[アーキテクチャ概要](../architecture.md#イベント駆動型遅延起動activate_onトリガアーキテクチャ)を参照してください。

## 懒惰ロードの休眠（dormant_after）

> [!NOTE]
> この機能は ErisPulse **2.11.0+** が必要です。

長期間使用されていない遅延ロードモジュールに対して、フレームワークはその**休眠**を可能にします。これにより、実行時のリソース（タスク、接続、イベントの登録など）を解放しますが、遅延ロードプロキシと登録のスタブは保持されます。モジュールは「登録済みだがロードされていない」状態に戻り、次回の属性アクセス、`module.call`、`activate_on` イベントによって**透明に再起動**されます（再インスタンス化され、`on_load` が実行されます）。再起動のための API は一切不要です。休眠後のシステムの状態は、「一度も起動されていない」場合と完全に同一です。

### 宣言方法

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=True,
        dormant_after="30m",   # 30 分間の無使用で自動的に休眠；宣言しない場合は休眠しない（デフォルト）
    )
```

時間の指定は、コマンド管理の `cooldown` と同じ形式です（`90s` / `1h30m` / `1d`）。スクリーナーは固定間隔（60 秒）でスキャンを行い、実際の休眠時刻は閾値 + 最大でスキャン間隔分のずれがあります。また、手動で休眠させることも可能です：`await sdk.module.sleep("モジュール名")`。明示的な `unload` は完全なアンロード（遅延プロキシも削除）になります。

### 状態の継続

休眠前にフレームワークは `on_before_unload(reason="dormant")` をトリガーします（アンロードの最初のステップ、リソースはまだ有効）。モジュールは `sdk.storage` に状態を保存します。再起動後は `on_load` で状態を復元します：

```python
async def on_before_unload(self, event):
    if event["reason"] in ("dormant", "reload", "disable"):
        await self.sdk.storage.aset(f"{self._module_name}:counter", self._count)

async def on_load(self, event):
    self._count = await self.sdk.storage.aget(f"{self._module_name}:counter") or 0
```

### 意味と境界

- **依存先の安全性**：遅延モジュールの依存先は、永続的なプロキシ（`sdk.<Name>`）または `module.call` を通じてアクセスします。休眠前後で動作は一貫しています。直接に実際のインスタンスの参照を持つことは反パターンです（監査ツールで漏れが確認できます）。
- **イベントの到達**：休眠中のモジュールはイベントを受け取らなくなります。イベントによって再起動が必要なモジュールは、`activate_on` を同時に宣言してください（イベントが先に再起動し、その後転送されます）。「コマンドが反応しない」問題を調査する際は、モジュールが休眠状態にあるかどうかを確認してください。
- **再起動失敗時の自己修復**：再起動（再初期化）に失敗した場合、30 秒間のクールダウンに入り、クールダウン後に再びアクセスすると自動的に再試行されます。永久的に失敗することはありません。

## 懒惰ロードの設定

### グローバル設定

設定ファイルでグローバルな遅延ロードを有効または無効にします：

```toml
[ErisPulse.framework]
enable_lazy_loading = true  # true=遅延ロードを有効にする(デフォルト), false=遅延ロードを無効にする
```

### モジュールレベルの制御

モジュールは `get_load_strategy()` 静的メソッドを実装することで、ロード戦略を制御できます：

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """モジュールのロード戦略を返す"""
        return ModuleLoadStrategy(
            lazy_load=False,  # Falseを返すと即時ロード
            priority=100      # ロードの優先度、数値が大きいほど優先度が高い
        )
```

## ラグロードモジュールの使用

### 基本的な使い方

開発者にとって、ラグロードモジュールは通常のモジュールと使用方法にほとんど違いはありません：

```python
# SDKを介してラグロードモジュールにアクセス
from ErisPulse import sdk

# 以下のようにアクセスするとモジュールのラグロードがトリガーされます
result = await sdk.my_module.my_method()
```

### モジュールの取得の統一されたエントリーポイント

SDK属性、モジュールマネージャー属性を通じてアクセスする場合でも、`module.get()`で検索する場合でも、
「登録済みだがまだロードされていない」ラグロードモジュールに対しては、すべて同じラグロードプロキシが返り、
そのプロパティにアクセスすることで初めてモジュールの初期化がトリガーされます：

```python
# 3つの方法で取得できるのはすべてラグロードプロキシです（モジュールがロードされていない場合）、動作は一貫しており、ユーザーには透明です
sdk.my_module          # ロードをトリガーするエントリーポイント
sdk.module.my_module   # 同様にラグロードプロキシを返します
sdk.module.get("my_module")  # これもラグロードプロキシを返します。この操作自体はロードをトリガーしません

# プロキシの任意の属性にアクセスすることで、モジュールの初期化が実際に行われます
result = await sdk.my_module.my_method()
```

`module.get()`は**検索**用のインターフェースであり、ロードをトリガーしません：
- モジュールが既にロード済み → 実際のインスタンスを返します
- モジュールが登録済みだが未ロード → ラグロードプロキシを返します（プロパティにアクセスしたときに初期化されます）
- モジュールが未登録 → `None`を返します

明示的にロードをトリガーするには、`await sdk.load_module("my_module")`を使用してください。

### 非同期初期化

非同期初期化が必要なモジュールについては、まず明示的にロードすることを推奨します：

```python
# まずモジュールを明示的にロード
await sdk.load_module("my_module")

# その後モジュールを使用
result = await sdk.my_module.my_method()
```

### 同期初期化

非同期初期化を必要としないモジュールについては、直接アクセスできます：

```python
# 直接アクセスすると自動的に同期初期化されます
result = sdk.my_module.some_sync_method()
```

## 最佳実践

ロード戦略を選択する際は、以下の決定フローを参考にしてください。

```mermaid
flowchart TD
    A["モジュール宣言<br/>get_load_strategy()"] --> B{"起動時に即座に準備が必要か<br/>または高頻度でトリガーされるか？"}
    B -->|"はい"| C["lazy_load=False<br/>即時ロード"]
    B -->|"いいえ"| D{"コマンド / イベントハンドラを登録しているか？"}
    D -->|"はい"| E["lazy_load=True + activate_on<br/>イベント/コマンドが到着した際にアクティベート"]
    D -->|"いいえ"| F["lazy_load=True<br/>最初の属性アクセス時にロード"]
    C --> G["起動時に on_load() を呼び出す"]
    E --> H["stub を登録 → トリガー時にインスタンス化"]
    F --> I["LazyModule 代理"]
```

### 懒惰ロード（lazy_load=True）を使用することを推奨する場面

- 他のモジュールによって呼び出されるだけの受動的なユーティリティモジュール（例：データクエリモジュール、フォーマット変換器など）
- コマンド/イベントハンドラを登録しているが高頻度で使用されないモジュール — `activate_on` を使ってトリガを宣言し、最初の一致するイベント/コマンドが到着した際に自動的にアクティベートする。これにより、lazy_loadを放棄せずに済む。

### 懒惰ロードを禁止することを推奨する場面（lazy_load=False）

- 起動時に即座に準備が必要なモジュール（他のモジュールに基礎サービスを提供するコアモジュールなど）
- 高頻度でトリガーされるリスナー（各メッセージごとに処理が必要） — `activate_on` による転送には1回のアクティベートオーバーヘッドがあるため、高頻度の場面では即時ロードした方が直接的
- タイマータスクモジュール
- アプリケーション起動時に初期化が必要なモジュール

> `priority` パラメータは、即時ロードされるモジュール間の初期化順序を制御します。数値が大きいほど先に初期化されます。同じ優先度のモジュールは登録順にロードされます。

## 注意事項

1. モジュールが遅延ロードを使用している場合、ErisPulse内で他のモジュールによって一度も呼び出されない場合、そのモジュールは決して初期化されません。
2. モジュール内にEventの監視など、他のモジュールを積極的に監視するモジュールが含まれている場合、2つの選択肢があります：`activate_on` トリガーを宣言して遅延ロードを維持し、イベントが到達したときに自動的にアクティブ化するか、または即時ロードを必要とすることを宣言する（`lazy_load=False`）か、さもなければモジュールの正常な業務に影響を及ぼす可能性があります。
3. 特殊な要望がない限り、遅延ロードを無効にすることは推奨しません。そうしないと、依存管理やライフサイクルイベントなどの問題が生じる可能性があります。
4. `activate_on` のコマンド dict 声明において、`name` はモジュールの `on_load` で `@command()` によって登録された実際のコマンド名と一致する必要があります。一致しない場合、モジュールがアクティブ化された後にプレースホルダーコマンドが解除され、宣言と実装が一致しないコマンドは存在しません。



### 国际化（i18n）系统

# 国際化 (i18n) システム

> [!TIP]
> **この記事を読む必要があるのは**：多言語の文案、翻訳の登録、言語の検出が必要な場合です。必要ない場合は、他の機能の使用に影響を与えることなく、この記事は飛ばしてください。

ErisPulse v2.5.0 以降、完全な国際化 (i18n) 機能が内蔵されています。フレームワークのコアおよび CLI インターフェースは、システム言語に応じて表示されるテキストを自動的に切り替えることができ、外部モジュールが独自の翻訳を登録することもサポートしています。

## 支援言語

| 言語 | コード | 説明 |
|------|------|------|
| 简体中文 | `zh-CN` | デフォルト言語（フレームワークの原生言語） |
| 繁體中文 | `zh-TW` | 繁体中文（香港/澳门/台湾） |
| English | `en` | 英文（一般的フォールバック言語） |
| 日本語 | `ja` | 日本語 |
| Русский | `ru` | ロシア語 |

## 早速体験

### 環境変数による切り替え

```bash
# Windows PowerShell
$env:ERISPULSE_LANG = "en"
epsdk run

# macOS / Linux
ERISPULSE_LANG=ja epsdk run
```

### 設定ファイルによる切り替え

`config/config.toml` に以下を追加します：

```toml
[ErisPulse.i18n]
language = "zh-TW"
```

`"auto"`（デフォルト値）に設定すると、システム言語を自動検出します。

### コード内で手動で切り替え

```python
from ErisPulse import i18n

# 言語を手動で設定
i18n.set_language("en")
print(i18n.get_language())  # "en"

# 自動検出に戻す
i18n.reset_language()
```

## 言語検出メカニズム

フレームワークは、以下の優先順位でユーザーの言語を検出します：

1. **環境変数 `ERISPULSE_LANG`** — 最も高い優先順位で、テストや一時的な切り替えに使用
2. **Windows API** — `GetUserDefaultLocaleName`（Windowsに限定、Git Bashなどのツールが `LANG` を上書きする影響を受けない）
3. **環境変数** — `LANGUAGE` > `LC_ALL` > `LC_MESSAGES` > `LANG`（Unix/macOSの標準）
4. **システムロケール** — `locale.getlocale()` / `locale.getdefaultlocale()`
5. **デフォルト** — en（英語）

### 近接マッピング原則

検出された言語が正確に一致しない場合、サポートされている言語に近接する原則でマッピングされます：

- `zh-TW`, `zh-HK`, `zh-MO`, `zh-Hant` → **繁体中国語**
- その他のすべての `zh-*`（例: `zh-CN`, `zh-SG`）→ **簡体中国語**
- `en-US`, `en-GB`, `en-AU` など → **英語**
- `ja-JP` → **日本語**
- `ru-RU` → **ロシア語**
- その他の未認識の言語 → **簡体中国語（デフォルト）**

## モジュールでの i18n の使用

独自のモジュールに翻訳テキストを登録することで、多言語をサポートできます。

### 推奨方法：I18nClass を使って翻訳キーを宣言する（v2.7.0+）

v2.7.0 以降、モジュールやアダプターは `ConfigClass` を宣言するのと同じように、ネストされたクラス `I18nClass` を使って翻訳キーを宣言できます。フレームワークはロード時に**自動的に**宣言されたすべての翻訳キーを登録します。手動で `i18n.register()` を呼び出す必要はありません。

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases import BaseConfig, BaseI18n, BaseModule, I18nKey


class MyModule(BaseModule):
    # 設定クラス（オプション）
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="欢迎",
            metadata={
                # ここでは i18n キー mymodule.welcome_msg を参照
                "description": {"i18n": "mymodule.welcome_msg", "default": "欢迎消息"},
            },
        )

    # 翻訳キー集合クラス（オプション）
    # 宣言されたキーはフレームワークによって自動的に登録され、
    # ConfigClass がデフォルト設定を生成するよりも優先されます
    class I18nClass(BaseI18n):
        # 属性名が自動的に結合されて完全なキー経路 <モジュール名>.<属性名> になります
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # 言語に依存しないデフォルト値、どの言語にも登録されません
            zh_CN="欢迎消息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
            zh_TW="歡迎訊息",
        )
        # 业务で使用する他の翻訳キー
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="你好，{name}！",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )

        # 完全なキー経路を明示的に指定することもできます（属性名の結合を使わない）
        custom: I18nKey = I18nKey(
            key="mymodule.deep.nested.key",
            default="Default text",
            zh_CN="默认文本",
            zh_TW="預設文本",
            en="Default text",
            ja="デフォルトテキスト",
            ru="Текст по умолчанию",
        )
```

#### なぜ I18nClass が推奨されるのか？

| シナリオ | 手動 i18n.register() | I18nClass 宣言式 |
|------|-----------------------|------------------|
| 設定の説明に参照される i18n キー | 手動で登録する必要があり、設定生成前に登録する必要がある | フレームワークが設定生成前に自動的に登録する |
| 多言語翻訳の宣言 | on_load() 内に散在する | クラス内で一括して宣言され、一目瞭然 |
| キー名の命名の一貫性 | 拼写ミスが発生しやすい | 属性名がキー名の接尾辞として使用され、IDE による補完が可能 |
| アンロード時のクリーンアップ | 手動で unregister_domain() を呼び出す必要がある | フレームワークが統一されたドメインで登録する |

#### I18nClass のキー経路ルール

- **デフォルト**：``<モジュール登録名>.<属性名>`` を完全なキー経路として使用
  - 例：モジュール名が ``MyModule``、属性 ``welcome`` → キー経路 ``MyModule.welcome``
- **明示的**：``I18nKey(key="...")`` パラメータを使って任意のドット区切り経路を指定
  - 深層ネストされたキー名（例：``mymodule.config.basic.token``）に適している

#### アダプターでの使用

アダプターも `I18nClass` をサポートしており、使用方法は完全に同じです：

```python
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey


class MyAdapter(BaseAdapter):
    @dataclass
    class ConfigClass(BaseConfig):
        endpoint: str = field(
            default="",
            metadata={
                # 設定の説明は adapter.MyAdapter.endpoint キーを参照
                "description": {"i18n": "MyAdapter.endpoint", "default": "API 地址"},
            },
        )

    class I18nClass(BaseI18n):
        # 集中して設定の説明に参照されるキーとその他の業務用キーの多言語訳を宣言
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
```

アダプターの `I18nClass` は `__init__` 階段（つまり設定テンプレート生成の前）に自動的に登録され、設定の説明に参照される i18n キーが利用可能になります。

### 手動でカスタム翻訳を登録する（旧方法）

`I18nClass` を使用しない場合、`i18n.register()` を直接呼び出して翻訳テキストを登録することもできます。

```python
from ErisPulse import i18n

# 中文翻訳を登録
i18n.register("zh-CN", {
    "my_module.welcome": "欢迎使用我的模块！",
    "my_module.goodbye": "再见！",
    "my_module.hello": "你好，{name}！",
}, domain="my_module")

# 英文翻訳を登録
i18n.register("en", {
    "my_module.welcome": "Welcome to my module!",
    "my_module.goodbye": "Goodbye!",
    "my_module.hello": "Hello, {name}!",
}, domain="my_module")
```

### 翻訳の使用

```python
from ErisPulse import i18n

# 簡単な翻訳
i18n.t("my_module.welcome")  # 現在の言語が自動的に使用されます

# フォーマットパラメータ付き
i18n.t("my_module.hello", name="Alice")

# デフォルト値を指定（翻訳キーが存在しない場合に返される）
i18n.t("my_module.unknown_key", default="默认文本")
```

### モジュールクラスでの使用

```python
from dataclasses import dataclass, field
from ErisPulse import i18n
from ErisPulse.Core.Bases import BaseConfig, BaseModule

@dataclass
class MyModuleConfig(BaseConfig):
    welcome_msg: str = field(
        default="欢迎",
        metadata={
            "description": {"i18n": "my_module.welcome_msg", "default": "欢迎消息"},
            "ui": {"widget": "text", "group": "basic", "order": 1},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def on_load(self, event):
        # 実時で設定を読み取る（各アクセスで最新値が反映される）
        self.logger.info(self.cfg.welcome_msg)
        self.logger.info(i18n.t("my_module.welcome"))

    @command("hello")
    async def hello_handler(self, event):
        name = event.get_user_nickname() or "friend"
        await event.reply(i18n.t("my_module.hello", name=name))

    async def on_unload(self, event):
        pass
```

### 翻訳のアンロード

```python
# ドメイン全体の翻訳をアンロード
i18n.unregister_domain("my_module")
```

---

## 設定フィールドの多言語対応

v2.5.2 以降、設定の Schema は i18n を全面的にサポートします。ユーザーが見られるすべてのテキストフィールドは i18n キーを参照でき、WebUI およびその他の消費者は、現在の言語に応じて自動的に対応するテキストに解析します。

### 対応する i18n フィールド

| フィールド | 位置 | 説明 |
|------|------|------|
| `description` | field metadata | フィールドの説明 |
| `options[].label` | `ui.options` | select コントロールのオプションラベル |
| `placeholder` | `ui.placeholder` | 入力欄のプレースホルダー |
| `group_labels` | `_schema_meta` | グループ表示名（Dashboard のセクションタイトル） |

すべての i18n フィールドは `{"i18n": "key", "default": "テキスト"}` の形式を採用し、純粋な文字列はそのまま透過されます（後方互換性を保つため）。

### i18n フィールドの宣言

すべてのユーザーが見られるテキストフィールドは i18n をサポートします：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    # description i18n
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "プラットフォーム Token"},
            "required": True,
            "secret": True,
            "ui": {
                "widget": "password",
                "group": "basic",
                "order": 1,
                # placeholder i18n
                "placeholder": {"i18n": "my_adapter.token.ph", "default": "Token を入力してください"},
            },
        },
    )
    # options label i18n
    mode: str = field(
        default="a",
        metadata={
            "description": {"i18n": "my_adapter.mode", "default": "実行モード"},
            "ui": {
                "widget": "select",
                "group": "basic",
                "order": 2,
                "options": [
                    {"label": {"i18n": "my_adapter.mode.a", "default": "モードA"}, "value": "a"},
                    {"label": {"i18n": "my_adapter.mode.b", "default": "モードB"}, "value": "b"},
                ],
            },
        },
    )

    # group_labels i18n（グループ表示名）
    _schema_meta = {
        "group_labels": {
            "basic": {"i18n": "my_adapter.group.basic", "default": "基本設定"},
        }
    }
```

`default` はバックアップテキストです。翻訳が登録されていない場合、または検索に失敗した場合に表示されます。

### secret 脱敏と設定検証

`"secret": True` とマークされたフィールドは、2.7.0 以降、**脱敏保護**が自動で適用されます：

- **テンプレート生成時の脱敏**：`dataclass_to_toml_with_comments()` が設定テンプレートを生成する際、secret フィールドの実際の値はファイルに書き込まれません（空のプレースホルダーとして表示され、機密情報がディスク上に残らないようにします）。
- **一般的な脱敏ツール**：`redact_secret(value)` は非空値を `***` に置き換え、空値はそのまま返します。これはログ出力などの場面で使用できます。

```python
from ErisPulse.Core.Bases.config_schema import redact_secret

redact_secret("sk-xxxxxx")  # '***'
redact_secret("")           # ''
```

**設定検証**（`validate_config()`）は、`required` の非空チェックに加えて、2.7.0 以降、以下の検証もサポートします：

| 検証項目 | メタデータ | 例 |
|--------|--------|------|
| 型の一致 | フィールドの宣言型 | `int` 型のフィールドに文字列を渡すとエラーになります |
| 列挙制約 | `ui.options` またはトップレベルの `options` | 値は許可されたオプションに属している必要があります |
| 数値範囲 | トップレベルの `min` / `max` | `metadata={"min": 1, "max": 65535}` |

```python
from ErisPulse.Core.Bases.config_schema import validate_config

@dataclass
class C(BaseConfig):
    mode: str = field(default="a", metadata={"ui": {"widget": "select", "options": ["a", "b"]}})
    port: int = field(default=80, metadata={"min": 1, "max": 65535})

errors = validate_config(C(mode="x", port=70000))  # 2つのエラー：列挙制約と範囲制約
```

### 設定の翻訳登録

設定フィールドの i18n キーは、通常の翻訳キーと同じように `i18n.register()` を使って登録できます：

```python
from ErisPulse import i18n

# 登録する中国語（default と同じでも、異なるものでも可）
i18n.register("zh-CN", {
    "my_adapter.token": "プラットフォーム Token",
}, domain="my_adapter")

# 登録する英語
i18n.register("en", {
    "my_adapter.token": "Platform Token",
}, domain="my_adapter")
```
> **推奨方法**：`I18nClass` を使って翻訳キーを宣言し、フレームワークが自動的に登録します（上記「推奨方法」の章を参照）。  
> 手動で `i18n.register()` や `register_config_i18n()` を呼び出す必要はありません。

また、便利な関数 `register_config_i18n()` も提供されており、設定クラスからキーを自動的に抽出して登録できます：

```python
from ErisPulse.Core.Bases.config_schema import register_config_i18n

# 自動的に description.default を zh-CN の翻訳として登録
register_config_i18n(MyAdapterConfig, "zh-CN")

# 手動で英語の翻訳を提供
register_config_i18n(MyAdapterConfig, "en", {
    "my_adapter.token": "Platform Token",
})
```

### WebUI での消費方法

`get_config_schema()` が返す schema では、i18n ディクショナリはそのまま透過されます。WebUI のフロントエンドは、現在の言語に応じて `i18n.t()` を呼び出して解析できます。

i18n をサポートしないフロントエンドに直接文字列を返す必要がある場合、`resolve_config_schema()` を使用します。この関数は、`description`、`options[].label`、`placeholder`、`group_labels` をすべて現在の言語の文字列に解析します：

```python
from ErisPulse.Core.Bases.config_schema import resolve_config_schema

# すべての i18n フィールドが現在の言語の文字列に解析されています
schema = resolve_config_schema(MyAdapterConfig)
print(schema["fields"]["token"]["description"])    # "プラットフォーム Token" または "Platform Token"
print(schema["fields"]["token"]["placeholder"])   # "Token を入力してください" または "Enter Token"
print(schema["fields"]["mode"]["options"][0]["label"])  # "モードA" または "Mode A"
print(schema["group_labels"]["basic"])             # "基本設定" または "Basic"
```

> `BaseConfig`、`BotAccountConfig`、`register_config_i18n()`、`resolve_config_schema()`  
> などの型とツール関数の実際の定義は `ErisPulse.Core.Bases.config_schema` にあります。  
> `ErisPulse.runtime.config_schema` は互換性のための shims として残されています。  
> **推奨は `ErisPulse.Core.Bases` から一括でインポートすること**（i18n 翻訳キーに関連する型は例外で、`ErisPulse.Core.Bases.i18n_schema` にあります）。

## API リファレンス

### I18nManager

#### 核心メソッド

| メソッド | 説明 |
|------|------|
| `t(key, default=None, **kwargs)` | 翻訳テキストを取得する（`gettext()` はエイリアス） |
| `set_language(lang)` | 手動で言語を設定する |
| `get_language()` | 現在の言語を取得する |
| `reset_language()` | 自動検出にリセットし、環境を再検出する |
| `get_supported_languages()` | すべてのサポート言語のリストを取得する |
| `has_translation(key, lang=None)` | 翻訳キーが存在するか確認する |
| `register(lang, translations, domain)` | 自定義翻訳を登録する |
| `unregister_domain(domain)` | 指定されたドメインのすべての翻訳をアンロードする |
| `reload()` | 内部翻訳を再読み込みし、言語を再検出する |

#### `t()` メソッドの詳細

```python
def t(self, key, /, default=None, **kwargs):
```

- `key` — 翻訳キー（位置引数のみ、`**kwargs` の `key=` と衝突しない）
- `default` — 翻訳が存在しない場合に返すデフォルト値、デフォルトは `None`（キー名そのものを返す）
- `**kwargs` — 翻訳値中の `{placeholder}` を埋め込むためのフォーマットパラメータ

例：

```python
# 翻訳定義: "greeting": "你好，{name}！欢迎来到{place}。"
i18n.t("greeting", name="Alice", place="ErisPulse")
# 戻り値: "你好，Alice！欢迎来到ErisPulse。"
```

### BaseI18n / I18nKey（宣言的翻訳キー）

v2.7.0 から、`ErisPulse.Core.Bases` はクラス属性に基づく翻訳キーの宣言ツールを提供しています（`ErisPulse.Core.Bases` から統一的にインポートすることを推奨します）：

> ``I18nKey.default`` は**言語に依存しないデフォルトテキスト**であり、どの言語にも登録されません。  
> 翻訳を有効にするには、少なくとも1つの言語パラメータ（``zh_CN=`` / ``en=`` / ``ja=`` など）を明示的に渡す必要があります。  
> これにより、各国の開発者は `default` を自分の母国語で自由に記入でき、フレームワークはその内容を一切仮定しません。

| 名称 | 説明 |
|------|------|
| `I18nKey(default, *, key=None, zh_CN, zh_TW, en, ja, ru)` | 単一の翻訳キーの宣言、`default` は言語に依存しないデフォルト |
| `BaseI18n` | 翻訳キー集合の基底クラス（`BaseConfig` と命名を揃える）、子クラスはクラス属性で複数の `I18nKey` を宣言する |
| `BaseI18n.register(prefix="", domain="app")` | クラスメソッド：宣言されたすべてのキーを i18n システムに登録する |
| `key` | `I18nKey` のエイリアス（より簡潔な書き方） |

使用例：

```python
from ErisPulse.Core.Bases import BaseI18n, key

class MyKeys(BaseI18n):
    # 簡潔なエイリアス書き方
    hello = key(
        default="Hello",
        zh_CN="你好",
        zh_TW="你好",
        en="Hello",
        ja="こんにちは",
        ru="Привет",
    )
    bye = key(
        default="Bye",
        zh_CN="再见",
        zh_TW="再見",
        en="Bye",
        ja="さようなら",
        ru="До свидания",
    )

# 独立使用（手動で登録）
MyKeys.register(prefix="myapp.", domain="myapp")
```

### SDK インスタンスからのアクセス

```python
from ErisPulse import sdk

# sdk.i18n は直接インポートした i18n と同じオブジェクト
sdk.i18n.set_language("en")
print(sdk.i18n.t("core.sdk.init.starting"))
```

## 実行時設定

### 設定APIを介してi18n設定を読み取る

```python
from ErisPulse.Core.Bases import I18nConfig
from ErisPulse.runtime import get_i18n_config

config = get_i18n_config()
print(config["language"])  # "auto" または具体的な言語コード

# I18nConfig は dataclass であり、設定テンプレートの生成に使用可能
schema = I18nConfig.__dataclass_fields__
```

### 設定項目の説明

`config/config.toml` の `[ErisPulse.i18n]` 部分で：

```toml
[ErisPulse.i18n]
# 表示言語。選択可能な値:
# - "auto"      — システム言語を自動検出（デフォルト）
# - "zh-CN"     — 簡体字中国語
# - "zh-TW"     — 繁体字中国語
# - "en"        — 英語
# - "ja"        — 日本語
# - "ru"        — ロシア語
language = "auto"
```

---

## 最佳実践

### 翻訳キーの命名

ドットで区切られた名前空間形式の命名を推奨します：

```
<モジュール名>.<カテゴリ>.<説明>
```

例：`my_module.command.hello_desc`、`core.adapter.start_failed`

### 多言語のカバー

すべての言語の翻訳を一度に提供する必要はありません。不足している言語は自動的に英語にフォールバックされ、英語もなければキー名そのものが表示されます。

### 動的コンテンツ

ユーザー名、数値などの動的に生成されるコンテンツについては、`{placeholder}` 形式でフォーマットします：

```python
# 翻訳定義
"user_count": "現在オンラインのユーザー：{count} 人"

# 使用
i18n.t("user_count", count=len(users))
```

### ログメッセージ

モジュールがフレームワークの Logger を使用している場合、これらのメッセージも自動的に現在の言語で表示されます：

```python
self.logger.info(i18n.t("my_module.startup"))
```

## CLI i18n との関係

CLI には**独立**した国際化モジュール (`ErisPulse.CLI.i18n`) があり、フレームワークのコアの国際化モジュールとは完全に分離されています。

- **Core i18n** — フレームワークのコアモジュールで使用され、外部モジュールは翻訳を登録できます。
- **CLI i18n** — コマンドラインインターフェース内で使用され、Core と翻訳データを共有しません。

この設計により、CLI の翻訳の変更がフレームワークのコアの安定性に影響を与えることがありません。



### 统一控制面（scope）

# スコープ（scope）

> [!TIP]
> **読むタイミング**：モジュールの可用性、イベントの受信制限、出力アクションの制限を制御する必要がある場合。不要であれば飛ばしても他の機能に影響はありません。

> **読んだ後でわかる**：モジュールの可用性 / イベント受信 / 出力アクションの3つのスコープ次元ごとの設定経路、判定優先度と拒否動作、実行時APIの使い方、およびブロックがどのように観測できるか（`scope.blocked` イベント）。
>
> **本記事では扱いません**：リソースの所有権とリソースの解放（[所有権（owner）システム](ownership.md)）；コマンドACLとイベントの上書き（[イベント処理入門](../getting-started/event-handling.md)）。

> [!NOTE]
> 本機能は ErisPulse **2.8.0+** が必要です。

スコープは4つの質問に答えます：**どのモジュールが使用可能か、どのイベントを受信するか、どのテキストを処理するか、モジュールが外部に何ができるか**。制御権はすべてユーザーに任されます：モジュール / アダプタ / プロセッサ / 出力呼び出しの登録の**上位層**（設定 `ErisPulse.scope` または実行時 `sdk.scope`）で宣言し、イベントパイプラインはエントリ、プロセッサフィルター、出力ゲートで自動的に読み取り実行します。

| 次元 | 制御するもの | 拒否動作 | 設定経路 |
|------|---------|---------|---------|
| **① モジュール** | どのモジュールが使用可能か（プラットフォーム / Bot / セッションの3段階） | フィルタリングされたモジュールはトリガされず、返信もされない（ブロードキャスト `scope.blocked` イベントをブロック；ヒットしたコマンドは認定され、ブロックされる） | `scope.platforms / bots / sessions` |
| **② 身元** | イベントを受信するか（アダプタ / Bot / セッション / ユーザーの4段階） | エントリで完全に破棄される（ブロードキャスト `scope.blocked` イベントをブロック） | `scope.identity.*` |
| **③ 出力** | モジュールがどの出力呼び出しを実行できるか（メッセージ / API / リクエスト、メソッドレベルのホワイトリスト/ブラックリスト） | 失敗レスポンス（`retcode=34601`） | `scope.actions` |

> **関連システム**：コマンドは特別なメッセージイベントプロセッサであり、そのユーザーのホワイトリスト/ブラックリスト（ACL）と実装パラメータの上書きはコマンドシステムが保持する（`ErisPulse.event.command`）、[イベント処理入門](../getting-started/event-handling.md)と[設定ガイド](../user-guide/configuration.md)を参照してください。

> **Botレベルのキー口径**：`scope.bots` / `scope.identity.bots` のキーはプラットフォーム Bot ユーザーID（イベント `self.user_id`、存在しない場合は `self.account_id` にフォールバック）です。イベント内の `self.account_id`（アカウント名）は出力アカウントルーティングの口径（`Using` / `Api` / `get_file`）に属し、入力 Bot レベルのバインディングには使用されません。実行時、`event.get_self_bot_id()` / `scope.bot_id_from_event(event)` でバインディングキーを取得できます。出力アカウント識別子は `event.get_self_account_id()` / `scope.account_id_from_event(event)` で取得できます。アカウント名で書かれた Bot レベルのバインディングは、主キーがヒットしない場合、回帰的にヒットします（各プラットフォームのアカウント名ごとに1回警告が表示され、移行を促します）。ユーザーIDに移行した後、警告は表示されなくなります。

{!--< tips >!--}
1. `from ErisPulse.Core import scope` でシングルトンをインポート（`sdk.scope` は同じオブジェクト）
2. 判定：`scope.is_allowed(...)` / `scope.is_identity_allowed(...)` / `scope.is_action_allowed(...)` はそれぞれ ①②③ の3つのゲートに対応
3. 読み書き：次元化されたパラメータメソッド（IDEで補完可能）——`scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`；また、辞書式のバックアップ `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)` もあります
4. イベントハンドラーのテキスト条件上書きは [イベント処理入門 · イベント上書き](../getting-started/event-handling.md#イベント上書きモジュールコードを変更せずに任意のイベントタイプの振る舞いを上書き) を参照してください；コマンド ACL / パラメータ上書きは[イベント処理入門](../getting-started/event-handling.md)を参照してください
{!--< /tips >!--}

## マッチングエントリの構文（全システムで統一）

スコープのすべての「名前リスト」（モジュール名、身元キー、出力エントリ）は、同一のマッチング構文（`ErisPulse.Core.text_match`）を使用します：

| 構文 | 例 | 説明 |
|------|------|------|
| 精確名 | `"Chat"` | 全値比較、**大文字小文字は区別しない** |
| glob | `"Tool*"`、`"spam_*"` | `*` 任意の文字列 / `?` 単一文字 / `[seq]` 文字集合、大文字小文字は区別しない |
| 正規表現 | `"re:^Danger.*"` | `re:` で始まる正規表現 `search` でマッチ、デフォルトで大文字小文字は区別しない |

- 不正な正規表現は**静かに降格**されます（エラーをスローせず、クラッシュもしません）
- デコレータのパラメータ（`pattern=` / `regex=`）は固定の意味を持ちます：`pattern` は glob、`regex` は正規表現のソースコード（`re:` プレフィックスなし）です；スコープ設定内の正規表現エントリは**必ず** `re:` プレフィックスが必要です

## グローバルバックアップ：`default_allow`

`default_allow` は**グローバルで唯一**のバックアップスイッチ（デフォルト `true`）で、2つの判定次元に一貫して効果があります：

- **モジュール次元**：すべてのバインディングにヒットしない → `default_allow` で許可 / 拒否を決定
- **身元次元**：すべてのポリシーにヒットしない → `default_allow` で許可 / 拒否を決定

`false` に設定すると「暗黙の拒否」厳密モードが有効になり、ホワイトリスト方式で管理され、**明示的に許可されていないものはすべて拒否**されます。

> **例外**：③ 出力次元は**`default_allow`の影響を受けません**——それは独立した制限スイッチで、デフォルトはすべて許可され、明示的なルールでのみ制限されます（フレームワーク層の owner が空の呼び出しは常に許可されます）。このように厳密なグローバルモードは、すべてのモジュールのメッセージ返信を意図せず切断することはありません。コマンド ACL には独立した `ErisPulse.event.overrides.acl_default_allow` バックアップがあり、互いに影響しません。

## 設定ファイル

```toml
[ErisPulse.scope]
default_allow = true        # グローバルバックアップ（false = 暗黙の拒否厳格モード）
cache_size = 1024           # LRUキャッシュサイズ

# ── ① モジュール次元（優先度：セッション > Bot > プラットフォーム）──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # ホワイトリスト：正確な名前 / glob / re: 正規表現
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # プラットフォームレベルのバインディングに追加（デフォルトは全体の上書き）
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② 身元次元（優先度：ユーザー > セッション > Bot > アダプタ）──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # アダプタ全体のイベントを完全に破棄
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # 表名は glob / re: 正規表現をサポート
deny = true

# ── ③ 出力次元（デフォルトはすべて許可、明示的な制限のみ）──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # 送信を完全に禁止
api = { allow = ["get_*"] }                               # 限定的な標準APIのみ許可
request = { deny = true }                                 # リクエスト処理を禁止
```

## ① モジュール次元

**一言で言えば**：プラットフォーム / Bot / セッションの3段階のバインディングで「このコンテキストでどのモジュールが使用可能か」を制御し、フィルタリングされたモジュールはトリガされず、返信もされない（ヒットしたコマンドは認定され、ブロックされる）。

「あるコンテキストで、どのモジュールが使用可能か」を回答します。デフォルトはすべて開放され、バインディングを設定した後にフィルタリングを開始します。**モジュールとアダプタは変更を必要としません**。

```mermaid
flowchart TD
    A["イベントがモジュールのプロセッサ/コマンドに到達"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"解析のチェーン：セッションレベル > Botレベル > プラットフォームレベル<br/>（子レベルが merge = true の場合は各エントリのユニオン）"}
    C -->|"ヒット"| D["blockedがヒット → 拒否<br/>modulesが空でない → ホワイトリストのみ許可<br/>どちらも空 → default_allow"]
    C -->|"ヒットしない"| E["default_allow（デフォルトはtrue = 許可）"]
    D -->|"拒否"| Z["返信なし<br/>（ブロードキャスト `scope.blocked` イベントをブロック；ヒットしたコマンドは認定され、ブロックされる）"]
```

- **解析優先度：セッションレベル > Botレベル > プラットフォームレベル**、高優先度のバインディングは低優先度を**全体的に上書き**します。子レベルのバインディングに `merge = true` を書くと、低優先度との**各エントリのユニオン**に変更されます（modules / blocked はそれぞれ結合し、`merge` 自体は制御キーとしてカウントされません）
- **デフォルトの意味**：フィルタリングされたモジュールのコマンドとプロセッサはトリガされず、返信もされず、TRACEレベルのログに表示されます（`core.scope.denied`）。ブロックは `scope.blocked` ライフサイクルイベントをブロードキャストします（サブスクライブすると、誰がブロックされたか、なぜブロックされたかが観測できます）；**コマンド**は認定され、ブロックされます——コマンドのテキストは低優先度のメッセージプロセッサに漏れることなく、二重応答の曖昧さを排除します
- **フレームワークレベルのプロセッサ**（`scope_exempt=True` または owner が空）は影響を受けません；モジュール名が空（フレームワーク層のリソース）は常に許可されます
- **セッション感知ヘルプとコマンド検索**：コマンド検索API（`command.help` / `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`、および `module.get_commands_overview`）はオプションの `event=` または明示的な `platform=` / `bot_id=` / `session_id=` キーワードをサポートします——現在のセッションで使用できないモジュールのコマンドは結果に含まれません（`get_command` は None を返し、単一コマンドヘルプは「未登録」として処理され、デフォルトの意味と一致します）；コンテキストを渡さない場合は、全量の動作を保持します

### バインディング継承（merge）

デフォルトの上書きの意味は明確で予測可能です。上位レベルに**追加**したい場合は、子レベルに `merge = true` を書きます：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # プラットフォームレベル：Chat、Toolを許可

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # このBotの実際の有効値 = ["Chat", "Tool", "Music"]
```

- **結合ルール**：`modules` と `blocked` はそれぞれ**ユニオン**をとります；バインディング内では `blocked` が `modules` より優先されます
- **連鎖結合**：プラットフォーム → Bot → セッションの順に重ね、各レベルは `merge` または上書きを個別に決定します

## ② 身元次元（イベント受信）

**一言で言えば**：ユーザー / セッション / Bot / アダプタの4段階のポリシーで、イベントの受信を完全に破棄し、`deny` は `allow` より優先されます。

「誰のイベントを受信するか」を回答します。拒否されたイベントは**イベント配布のエントリで完全に破棄されます**——ミドルウェアやプロセッサ（フレームワークレベルを含む）には渡されません（`core.scope.identity_denied` でTRACEレベルのログにのみ表示されます）。

- **解析優先度：ユーザー > セッション > Bot > アダプタ**、最も具体的な設定されたポリシーを取得します；`deny` は `allow` より優先されます
- 各身元には1つのバインディングがあり、バインディングは二元ポリシーです：`allow = true` または `deny = true`；身元ID（アダプタ名 / Bot ID / セッションID / ユーザーID）が表名になります
- 身元IDが表名の場合は、glob / 正規表現（例：`"spam_*"` で一括してスパムユーザーをブロック）がサポートされます
- 代表的な用途——上位の `deny` と個人の `allow` で「例外許可」を行う：

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # アダプタレベルで拒否されても、u_adminのイベントは許可されます
```

## ③ 出力次元（モジュールが発行する出力呼び出しの制限）

**一言で言えば**：メソッドレベルのホワイトリスト/ブラックリストでモジュールが発行するメッセージ / API / リクエスト呼び出しを制限し、拒否された呼び出しはネットワークリクエストを発行せず、直接 `retcode=34601` を返します。

モジュールが**発行する出力アクション**を制限します：メッセージ送信 / 標準APIアクション / リクエスト操作。3つのアクションはそれぞれ下位DSLに対応します：`Event.reply` と `Send`（send）、`Api` / `call_api`（api）、`Request` の accept/reject（request）。イベントハンドラの実行中にモジュールが発行する出力呼び出しはモジュールのownerを携帯し、この次元で統一的に判定されます。

### 規則形態（インライン表）

各アクションのルールはインライン表です：`{ allow = [...], deny = true|[...] }`。同じアクションには1つのルールしか設定できません（TOMLのキーは重複不可、全禁止と細粒度の両方から1つ選択）：

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # 全てのメッセージ送信を禁止（Event.reply / Send DSL）
# またはメソッドレベルの細粒度：send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # 限定的な標準APIのみ許可
# またはアクションレベルのブラックリスト：api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # リクエストの処理を禁止（accept/reject）
```

- `send` のエントリは**送信メソッド名**（`Text` / `Image` / `File` ...）と一致し、`api` のエントリは**標準アクション名**（`get_group_info` / `set_group_name` ...）と一致します
- エントリは正確な名前 / glob / `re:` 正規表現（全システムで統一された構文、大文字小文字は区別しない）がサポートされます
- `allow` に文字列を1つ書くことは、1つのエントリのリストと同じです：`send = { allow = "Text" }`

### 判定意味

**デフォルトはすべて許可**——未設定、または owner が空（フレームワーク層の内部呼び出し）はすべて許可されます。ルールを設定した後は以下の順序で判定します：

1. `deny = true` → 拒否
2. `deny` リストに呼び出し名が一致 → 拒否
3. `allow` リストが空でないかつ呼び出し名が一致しない（または呼び出しに名前がない）→ 拒否
4. その他の場合 → 許可

拒否された呼び出しはネットワークリクエストを発行せず、直接標準の失敗レスポンス（`retcode = 34601`、[api-response §5.3](../standards/api-response.md#53-フレームワーク拡張返却コード34xxx-プラットフォームエラー段の下3桁のカスタム定義)）を返します。3つのアクションは互いに独立しており、1つだけ制限できます。

```python
# 実行時API
sdk.scope.set_action("MyModule", "send", deny=True)              # 全てのメッセージ送信を禁止
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # 送信可能なメッセージタイプを制限
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # ルールに従って判定
sdk.scope.delete_action("MyModule", "send")                      # 許可を復元
sdk.scope.get_action("MyModule", "send")                         # そのアクションの現在のルール
```

## 実行時API

スコープの実行時APIは3つの層に分かれています：**判定**（3つの質問）、**次元ごとの読み書き**（各次元の `set` / `get` / `delete` パラメータ化メソッド、型注釈がすべて、IDEで補完可能）、**辞書式バックアップ**（ドット区切りのパスで任意の節に直接アクセス）。

```python
from ErisPulse import sdk

scope = sdk.scope
```

### 判定（3つの質問）

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① モジュール次元
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # セッションレベルを含む
scope.is_allowed("onebot11", "123456", None)                   # フレームワーク層のリソース -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② 身元次元

scope.is_action_allowed("MyModule", "send")                    # ④ 出力次元
scope.is_action_allowed("MyModule", "send", name="Image")      # メソッドレベルの細粒度
```

### ① モジュール次元

```python
# バインディング（パラメータで階層が決定：session_id > bot_id > プラットフォームレベル）
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # プラットフォームレベル
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # セッションレベル
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # 既存のエントリとユニオン
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # 実行時のみ

# 読み取り / 削除
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` は**書き込み時にユニオン**（既存のバインディングとエントリを結合）です；階層間の解析時の `merge = true` 設定は上記の[バインディング継承](#バインディング継承merge)を参照してください——これらは独立したメカニズムです。

> **実行時バインディング（`persist=False`）の意味**：実行時バインディングは独立したオーバーライド層に保存され、**任意の後続の設定書き込み / 設定ファイルのホットアップデートでも上書きされません**（設定ツリーが再構築された後、書き込み順に自動的に再実行されます、実行時削除を含む）。それらは永続化されず、プロセスの再起動後に失われます；モジュールのアンロード時に、そのモジュールが書き込んだ実行時バインディングはバックアップでクリーンアップされます。その後、同じパスに対して `persist=True` で書き込み（ユーザー永続化の意味）を行うと、実行時ルールが上書きされます。

### ② 身元次元

```python
# ポリシーのバインディング（パラメータで階層が決定：user > session > bot > adapter；allow / deny は1つ選択）
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # キーは glob / re: 正規表現をサポート
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# 読み取り / 削除
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ 出力次元

```python
# 制限ルールの設定（allow: str|list；deny: bool|str|list；ルール全体の置換）
scope.set_action("MyModule", "send", deny=True)                    # 全ての送信を禁止
scope.set_action("MyModule", "send", allow=["Text"])               # 送信可能なメッセージタイプを制限
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # 管理系APIを禁止

# 読み取り / 削除
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} 元のルール
scope.delete_action("MyModule", "send")    # 単一アクションを削除
scope.delete_action("MyModule")            # モジュールの全てのアクション制限を削除
```

### 一般

```python
scope.get("platforms")   # 辞書式バックアップ：ドット区切りのパスで任意の節を読み取り
scope.topology()         # 全設定ツリー（ダッシュボード用）
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # 全設定をクリア（メモリ内のみ有効）
```

### 高級：辞書式ドット区切りパスバックアップ

次元化されたメソッドは日常的なシナリオをカバーします；任意のノード（または将来追加される次元）に直接アクセスする必要がある場合、辞書式APIを使用できます——`get` / `set` / `delete` はドット区切りのパスを受け取り（dictの深く結合、書き込み後に即座に読み取り可能）、`scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` のプロトコルも提供します：

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # 読み取り（存在しない場合はKeyErrorをスロー）
scope["platforms.onebot11"] = {...}  # 書き込み
del scope["platforms.onebot11"]      # 削除
"actions.MyModule" in scope          # 存在性
```

## ブロックの観測：`scope.blocked` イベント

スコープのブロック（モジュールフィルタ / 身元拒否）が発生すると、ライフサイクルイベント **`scope.blocked`** がブロードキャストされ、誰がブロックされたか、どのレベルでブロックされたかをサブスクライブ、統計、ダッシュボードに表示できるようになります——ブロックはデフォルトで返信されませんが、ブラックボックスではなくなります。

| フィールド | 説明 |
|------|------|
| `dimension` | `"module"`（モジュール次元のフィルタ）/ `"identity"`（身元受信拒否） |
| `module` | フィルタされたモジュール名（モジュール次元のみ） |
| `platform` / `bot_id` / `session_id` / `user_id` | ブロックが発生したソースコンテキスト |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"ブロック済み：{data['dimension']} {data.get('module') or data.get('user_id')}")
```

- イベントは `fire` でバックグラウンドでブロードキャストされます（リスナーがいない場合はオーバーヘッドがなく、ホットパスを遅らせません）
- キャッシュヒットした重複したブロックは**重複してブロードキャストされません**——同じ組み合わせはキャッシュが失効した時にのみ1回ブロードキャストされます
- `adapter.event.blocked`（ミドルウェアによる拒否）とは区別されます：これはイベントレベルでの破棄であり、本イベントはスコープの受信ゲートのモジュール / 身元フィルタです

## キャッシュとホットアップデート

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` の結果は **LRUキャッシュ**（`scope.cache_size` で調整可能）が付いており、`set` / `delete` / 設定のホットアップデート（`config.updated` / `config.set`）で自動的に無効になります
- すべての次元の設定は**即時有効**で、再起動は必要ありません
- スコープは「イベントごとに」判断するため、イベント間で記憶しません：設定が変わると、次のイベントは新しいルールに従います

## 設定フォーマットの検証

読み込み / ホットアップデート時に各節を順次検証します：タイプエラーの節（例：`platforms` が文字列に設定された）、不正な出力ルール（例：`allow` が数値に設定された）、未知のアクション名、未知のトップレベルのキー（例：`alow` という誤字）は **WARNING** として出力され、対応する節 / 条目は無視され、他の合法な設定は正常に有効になります——誤って書いたものは静かに失敗するのではなく、警告されます。

## 一般的な問題と注意事項

### 1. 設定の階層と上書き

- モジュール次元：セッションレベル > Botレベル > プラットフォームレベル、**全体上書き**（子レベルが `merge = true` の場合は各エントリのユニオン）
- 身元次元：ユーザー > セッション > Bot > アダプタ、**最も具体的な**設定されたポリシーを取得（例外許可が可能）
- コマンドのユーザーホワイトリスト/ブラックリスト：正確なコマンド名が glob キーに優先されます（`event.overrides.acl` を参照）

### 2. モジュール/コマンドが反応しない

まず作用域が原因かどうかを疑います：

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 ならブロック記録あり
```

フィルタリングされたモジュールはデフォルトで返信しません（モジュール次元と身元次元、ルールを露出しないようにする）；`scope.blocked` ライフサイクルイベントをブロードキャストし、統計は継続的に蓄積されます；ACLで拒否されたコマンドは「権限不足」という明示的な返信をします。

### 3. 出力アクションが拒否された場合のトラブルシューティング

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 なら呼び出しがブロックされている
```

ブロックは**明示的**です：拒否された呼び出しは `retcode = 34601` の標準失敗レスポンスを返し、ネットワークリクエストは発行されません。

### 4. セッション識別子のプラットフォーム間隔離

`(platform, session_id)` の組み合わせが唯一の識別子です。`scope.sessions.onebot11."789"` は onebot11 のみに作用し、telegram 上で同じ `789` のセッションには影響しません。身元次元のユーザー識別子も同様です。

## トポロジツリーAPI

`ModuleManager.get_topology()` と `AdapterManager.get_topology()` はモジュール/アダプタの所有関係データを提供し、`sdk.get_topology()` はすべての情報を1つに集約します：

```python
from ErisPulse import sdk

topology = sdk.get_topology()
# {
#   "modules": {                                   # モジュール → 持有するリソース
#     "Chat": {
#       "loaded": True, "enabled": True,
#       "commands": ["chat", "translate"],
#       "handlers": {"message": 2, "notice": 1},
#       "routes": {"http": ["/Chat/api"], "ws": [], "sse": []},
#       "lifecycle_hooks": 3,
#     }
#   },
#   "adapters": {                                  # アダプタ → Bot → 作用域
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # 作用域（モジュール / 身元 / 出力アクション）
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- モジュールのトポロジーは、登録されたコマンド、イベントハンドラ、HTTP/WS/SSEルート、ライフサイクルフックをまとめ、モジュールリソースのツリーを描くのに便利です。
- アダプタのトポロジーは、各アダプタのステータス、所属するBotのステータス、プラットフォームレベル/Botレベルの作用域バインディング（モジュール次元）をまとめます。
- **JSON安全な出力**：`get_topology(json_safe=...)` はデフォルトで `True` で、返却される構造は `json.dumps` で直接シリアライズできます——モジュール `info` は純粋なデータの `meta` サブテーブルのみを保持（`module_class` / `strategy` などの実行時オブジェクトは除外）、その他のノード（アダプタの作者が Bot `info` に挿入した任意のオブジェクトを含む）はバックアップで浄化されます（クラスオブジェクトは `__name__` を取得、シリアライズできないオブジェクトは `str()` に退化）。ダッシュボード / WebUI は直接返却可能な形式で出力できます；元のオブジェクトが必要な場合は `json_safe=False` を渡します。



### 归属权（owner）系统

# 帰属システム

> [!TIP]
> **いつこのドキュメントを読むべきか**：リソースリークの調査、アンロード時のクリーンアップチェーンの理解、または帰属リソースの宣言を行う際。不要であれば読み飛ばしても、他の機能の利用には影響しません。

> **読み終えると分かること**：owner コンテキストがどのようにリソースを自動帰属させるか、帰属リソースの全体表、アンロード/無効化時の
> クリーンアップチェーンの完全なシーケンス、そしてどのリソースがアンロード時にクリーンアップされないか（設計上の境界）。
>
> **本ドキュメントで扱わないこと**：リソースが「いつ有効になるか」の権限判定（[スコープ](scope.md) を参照）；
> バックグラウンドタスクの推奨記述方法と強制キャンセルの境界（[ライフサイクル管理 · バックグラウンドタスクの帰属と自動キャンセル](lifecycle.md#バックグラウンドタスクの帰属と自動キャンセル) を参照）。


帰属はモジュールの「プラグアンドプレイ」の基石です：モジュールが読み込み期間中に登録したすべてのフレームワークリソースは自動的に記名され、
アンロード/無効化時に記名に基づいて一括回収されます——モジュール作者はリソースを宣言するだけで、クリーンアップロジックを手書きする必要はありません。

> **関連システム**：スコープはイベントディスパッチ時に「リソースが有効かどうか」を決定し、
> 帰属はライフサイクルにおいて「リソースの帰属先と、誰がアンロードされたときに回収されるか」を決定します。
> スコープの詳細は[統一コントロールプレーン](scope.md)を、バックグラウンドタスクの詳細は
> [ライフサイクル管理](lifecycle.md#バックグラウンドタスクの帰属と自動キャンセル)を参照してください。

{!--< tips >!--}
1. 帰属は**登録の瞬間**に `current_owner` に基づいて自動記録され、モジュールコードは一切変更不要
2. アンロード/無効化は同じクリーンアップチェーン（`_cleanup_module_registrations`）を共用し、各ステップの失敗は警告のみで中断しない
3. ユーザー設定セマンティクスのリソース（永続化オーバーライド / scope ルール / コマンド ACL）はモジュールのアンロード時にクリーンアップ**されない**
4. ツールモジュールが管理する外部ハンドルは `on_cleanup(cb)` でクリーンアップチェーンに組み込め、相手モジュールのアンロード時に自動コールバックされる（[ツールモジュールガイド](#ツールモジュールガイド他のモジュールのハンドルを管理する) を参照）
{!--< /tips >!--}

## owner 上下文メカニズム

owner は、コンテキスト変数 `current_owner` によって `ErisPulse.runtime.context` を介して渡されます：

```python
from ErisPulse.runtime import owner_scope, get_current_owner

with owner_scope("MyModule"):
    # このブロック内に登録されるリソースはすべて MyModule に自動的に所属します
    assert get_current_owner() == "MyModule"
```

フレームワークは以下のタイミングで owner を自動的に注入します（モジュールやアダプターのコードでは手動でラップする必要はありません）：

| タイミング | owner 値 | 位置 |
|------|----------|------|
| モジュール `load()` | モジュール名 | インスタンス化 + `on_load` 全体 |
| アダプター `start()` / `restart()` | プラットフォーム名 | アダプターの起動全体 |
| `activate_on` の遅延ロード stub 登録 | モジュール名 | 占位コマンド/ハンドラの登録 |
| イベントハンドラ実行中 | ハンドラ所属のモジュール名 | handler / コマンドエントリポイントの再注入 |
| エントリスクリプト（`__main__`）のトップレベルで直接呼び出された登録API | `__main__`（エントリのowner） | owner コンテキストがない場合の暗黙的な所属、下記を参照 |

実行中の再注入とは、モジュールが `on_load` で宣言したコマンドハンドラが**実行中**に登録API（`sdk.adapter.on()`、`overrides.*.set(persist=False)`）を呼び出す場合、同様に自動的に本モジュールに所属することを意味します。

### エントリスクリプトの暗黙的な所属

埋め込み書き方（`main.py` にハンドラを直接書く）では、モジュールやアダプターが存在しません。エントリスクリプトのトップレベルで**直接**呼び出された登録APIは、owner コンテキストがない場合、エントリのowner `__main__` に所属し、以下を上書きします：コマンド、イベントハンドラ、`sdk.adapter.on()` / `middleware`、ルーティング（デコレータと `register_*_route`）、ルーティングミドルウェアとホームエントリ、ライフサイクルフック、ログサブスクリプション、オーナーシッププロバイダ、カスタムセッションタイプ、プラットフォームイベントメソッドの注入、対話の復元ファクトリ、接続登録。

- **回収**: `ownership.reclaim("__main__")` で一括回収；`sdk.uninit()` で自動実行され、同一プロセス内で `init()` / `uninit()` を繰り返しても累積しない
- **可視性**: `ownership.counts("__main__")` で在籍リソースを確認；エントリのowner はプロセスの寿命に応じて存在し、孤児スキャンには含まれない
- **スコープ**: エントリスクリプトのリソースは、モジュール次元のスコープフィルタリングには参加しない（所属前にとどまる）
- **実行中**: エントリハンドラ実行中は `current_owner == "__main__"` であり、その内から派生したバックグラウンドタスクもエントリのowner に所属

境界：所属は**直接呼び出し元**のみを認識する——エントリスクリプトのトップレベル、またはエントリスクリプト内で定義された関数/ハンドラ内で直接登録された場合のみ所属する。エントリスクリプトからインポートされた他のファイル（例：`handlers.py`）で登録されたリソースは所属しない。回収が必要な場合は `owner_scope("名前")` で明示的にラップする必要がある。ハンドラ以外で直接作成されたバックグラウンドタスクも所属せず、`sdk.uninit()` のグローバルなキャンセルで一括処理される。ルーティングデコレータは依然として明示的な名前空間（`@sdk.router.get("MyApi", "/path")`）が必要。

### bind_owner：コールバックとスレッドエントリに所属を「縫い込む」

`owner_scope` はコードブロックに作用する。`bind_owner(fn)` は、`current_owner` を即座にキャプチャし、その後、誰が、どのスレッドやイベントループから呼び出しても、元のowner 身分で実行されるように関数自体に上下文を「縫い込む」。新しいスレッドはデフォルトで空のコンテキスト（Timer / watcher / 第三方スレッドプールのトリガーパス `current_owner` は None）であり、その内に作成されたタスクは所属表に登録されず、モジュールのアンロード時にキャンセルされない（跨 loop 残留の原因の1つ）。包装後は所属が身に付く：

```python
from ErisPulse.runtime import bind_owner

class MyModule(BaseModule):
    async def on_load(self, event):
        # 外部スケジューラー / スレッドプールに渡す前に先に包装する：
        external_scheduler.submit(bind_owner(self._poll))

    async def _poll(self):
        # 実行中は current_owner == "MyModule" であり、アンロード時に正しく回収される
        ...
```

- `async` 関数は `async` を保持し、`await` 全体を通して owner が有効。通常関数は同期実行中だけ有効
- フレームワーク独自のエントリ（`self.spawn()` / コマンドハンドラ）は既に所属を保持している。この関数は**フレームワーク外のトリガーパス**（外部スケジューラー、`threading.Timer`、コールバックレジスタなど）に使用する

## リソースの所有権管理

モジュールが読み込まれたコンテキスト内で登録した以下のリソースは、所有権が記録され、モジュールのアンロードや無効化時に自動的にリソースが解放されます。

| リソース | 登録方法 | 解放メソッド |
|----------|----------|--------------|
| コマンド | `@command()` / コマンド dict 宣言 | `command.unregister_by_owner()` |
| イベントハンドラ | `@message` / `@notice` / `@request` / `@meta` | `handler.unregister_by_owner()` |
| アダプタイベントリスナー | `sdk.adapter.on()` / `raw=True` | `adapter.unregister_handlers_by_owner()` |
| アダプタミドルウェア | `@sdk.adapter.middleware` | 同上 |
| ルーティング（HTTP/WS/SSE） | `router.http()` / `websocket()` / `sse()` | 名前空間 + owner による二重保証 |
| ルーティングミドルウェア | `@router.middleware()` / `add_middleware()` | `router.unregister_all_by_owner()` |
| Dashboard ホームエントリ | `router.register_home_entry()` | `unregister_home_entries_by_owner()` |
| 自定义会話タイプ | `register_custom_type()` | `unregister_custom_types_by_owner()` |
| プラットフォームイベントメソッド注入 | `register_event_method()` / `register_event_mixin()` | `unregister_event_methods_by_owner()`（モジュールアンロード時に自動解放、古いクロージャはリークしない） |
| バックグラウンドタスク | `self.spawn()` | `cancel_owner_tasks()` |
| 外部所有権クリーンアップフック（ツールモジュール管理） | `runtime.on_cleanup(cb)` | `run_owner_cleanups()`（アンロード/無効化/アダプタのシャットダウン時に連鎖的にトリガー） |
| ライフサイクルフック | `lifecycle.register()` | `lifecycle.unregister_by_owner()` |
| 主人身源プロバイダ | `master.provider` | `master.unregister_by_owner()` |
| i18n 翻訳キー | `I18nClass` 宣言（domain=モジュール名） | `i18n.unregister_domain()` |
| イベントオーバーライド（実行時） | `overrides.*.set(persist=False)` | `overrides.unregister_by_owner()` |
| インタラクティブセッション（wait_reply 等待 / リース） | `event.wait_reply()` / `sdk.interaction.acquire()` | `interaction.cancel_by_owner()`（待機側に即座にキャンセル通知） |
| コンテキストデータ | `runtime/context` は owner ごとに記録 | モジュールごとに正確にクリーンアップ |

アダプタ側の対応するリソース（プラットフォーム名を owner として）は、アダプタの `shutdown()` / `restart()` 時に `_cleanup_adapter_resources` によって解放されます。さらに以下のリソースも含まれます：

| リソース | 解放メソッド |
|----------|--------------|
| アダプタ独自の `on()` ハンドラとミドルウェア | `adapter.unregister_handlers_by_owner(platform)` |
| プラットフォームイベントメソッド拡張（`EventMixin`） | `unregister_platform_event_methods(platform)` |
| 自定义会話タイプ | `unregister_custom_types_by_owner(platform)` |
| インタラクティブセッション（該当プラットフォームで保留中の wait_reply / リース） | `interaction.cancel_by_platform(platform)` |
| i18n 翻訳ドメイン（domain=設定キー） | `i18n.unregister_domain(設定キー)` |
| 細粒度の名前空間ルーティング | `router.unregister_all_by_owner(platform)` |
| 外部所有権クリーンアップフック | `run_owner_cleanups(platform)` |
| `track()` で登録された外部リソース | `release_owner_tracked(platform)` |

## アンロード/無効化のクリーンアップシーケンス

`unload()` と `disable()` は同じクリーンアップチェーンを共用します（各ステップは独立した try/except で、
失敗はログ記録のみで**後続のクリーンアップを中断しません**）：

```mermaid
flowchart TD
    A["unload / disable"] --> B["on_unload()（タイムアウト保護）"]
    B --> C["バックグラウンドタスクのフォールバックキャンセル（cancel_owner_tasks）"]
    C --> C1["外部帰属クリーンアップフック<br/>（ツールモジュールの on_cleanup 登録、run_owner_cleanups でトリガー）"]
    C1 --> D["_cleanup_module_registrations<br/>＝ 帰属ファサード ownership.reclaim_sync()"]
    D --> D1["i18n 翻訳ドメイン"]
    D1 --> D2["ルーティング：ネームスペース + owner フォールバック<br/>（ルーティングオブジェクトの同一性による精密削除、<br/>ミドルウェア / ホームエントリを含む）"]
    D2 --> D3["アダプターイベントハンドラー / ミドルウェア"]
    D3 --> D4["コマンド + イベントハンドラー"]
    D4 --> D5["カスタムセッションタイプ"]
    D5 --> D5b["プラットフォームイベントメソッド注入"]
    D5b --> D6["ランタイムイベントオーバーライド（persist=False）"]
    D6 --> D7["マスター身元プロバイダー"]
    D7 --> D8["ライフサイクルフック"]
    D8 --> E["SDK 属性 + 遅延読み込みプロキシの削除"]
    E --> F["自動軽量監査：オーファン owner の警告"]
```

`sdk.uninit()` の終了時には別途グローバルフォールバックがあります：全アダプター shutdown → 全モジュール unload →
`router.stop()`（ルーティング/ミドルウェア/ホームエントリのクリア）→ `cancel_all_background_tasks()` →
イベントハンドラーとフックのクリア。

## 帰属の統一ファサード（ownership）

クリーンアップチェーンの16のステップは帰属統一ファサード `ErisPulse.Core.ownership` の下に集約され、
4つの動詞が「登録解除・カウント・スキャン・監査」をカバーします——各サブシステムの `*_by_owner` 登録解除
関数は変更されず、ファサードの内部実装として維持されます：

| 動詞 | 用途 |
|------|------|
| `ownership.reclaim(owner)` | owner 名下の全リソースを統一的に登録解除（タスクキャンセル → クリーンアップフック → 登録系リソース；非同期完全版） |
| `ownership.reclaim_sync(owner)` | 登録系リソースの登録解除（同期版、同期アンロードパス用） |
| `ownership.counts(owner=None)` | owner の登録中リソースの読み取り専用統計（None は全 owner） |
| `ownership.orphans()` | オーファンスキャン：リソースは登録中だが owner は既に登録解除済み（リークの確証リスト） |
| `ownership.audit(owner, deep=)` | リーク監査レポート（カウント + オーファン + オプションの gc インスタンス全数調査） |

```python
from ErisPulse.Core import ownership

ownership.reclaim_sync("MyModule")       # {'commands': 1, 'routes_http': 2, ...}
ownership.counts("MyModule")             # 登録中リソースのカウント
ownership.orphans()                      # [{"owner": "ghost", "total": 2, ...}]
```

**監査エントリ**：

- アンロード / リロード後の**自動軽量監査**：オーファン owner リソースを検出した時点で WARNING 警告（オーバーヘッドゼロのカウントスキャン）
- `sdk.module.audit(name, deep=True)`：モジュールインスタンスの gc 全数調査——インスタンスが回収できない場合、
  参照元の型を提示（「誰が旧インスタンスを掴んでいるか」を特定）；グローバル一時停止のオーバーヘッドがあるため、明示的なトラブルシューティングにのみ使用
- 深い全数調査は明示的な操作であり、設定キーは設けず、自動修復も行いません

## 入れ子ライフサイクル（ownership.nest）

> 本セクションの機能には ErisPulse **2.12+** が必要です。

あるモジュール（親）が別の一連の owner（子）を管理することを許可し、親が回収されると子も一括して回収されます。典型的なシナリオ：
スクリプトエンジンモジュール内でのサブプラグインの実行、Dashboard によるパネル拡張の管理、ツールモジュールによる外部レジストリエントリの代行管理。

```python
from ErisPulse.Core import ownership

ownership.nest("ScriptEngine", "ScriptEngine.plugin_a")
ownership.nest("ScriptEngine", "ScriptEngine.plugin_b")

ownership.nested_children("ScriptEngine")
# frozenset({"ScriptEngine.plugin_a", "ScriptEngine.plugin_b"})

ownership.unnest("ScriptEngine", "ScriptEngine.plugin_a")
```

| 項目 | 規約 |
|----|------|
| 回収順序 | 子が親より先；同一レベルは登録の逆順（後で登録されたものから回収） |
| 回収範囲 | リソースレベル（タスク / 接続 / ルーティング / コマンド / tracked リソース / クリーンアップフック）、**子のモジュールレベル `on_unload` はトリガーされない** |
| 循環検出 | `nest` は自己循環と既存の逆方向チェーンを拒否し、`False` を返して警告 |
| 子の先行消滅 | 子が独立して回収される（`reclaim` / `reclaim_sync`）際に自動的に `unnest` され、親側に dangling な関係は保持されない |
| タイムアウト | 個々の子の回収は `CLEANUP_CALLBACK_TIMEOUT_SECS` に制約される；タイムアウト時は警告し、親子関係を解除して続行 |
| 可観測性 | `ownership.counts(parent)` に `nested` カウントが追加；`ownership.orphans()` はネスト関係に対して推移閉包を計算し、親が消滅した残留関係も露出される |

**なぜ子の `on_unload` をトリガーしないのか**：モジュールの完全なアンロードはマネージャーレベルのフロー（遅延プロキシ、
sdk 属性、イベントブロードキャスト）を経由する必要がありますが、`ownership` ファサードはリソース回収のみを担当し、
レイヤーを跨ぐ呼び出しはアンロードロックの再入リスクをもたらします。子の `on_unload` が必要な場合は、
親が自身の `on_unload` 内で明示的に呼び出します：

```python
await self.sdk.module.unload(child, reason="cascade")
```

同期エントリ（`sdk.module.disable` など）はまず非同期カスケードをマークし、バックグラウンドタスクが子リソースを回収します；
`reclaim_sync` は非同期カスケードが進行していない場合にのみ、自身で子の登録系リソースをカスケードします。

## ホットリロード失敗時のロールバック

ホットリロードは「**アンロード前のスナップショット → 失敗時の自動復元 → on_load のリプレイ**」です：新バージョンの構文エラー、
依存関係の欠落、読み込み失敗時には、旧インスタンスと登録状態（レジストリエントリ、sdk 属性、sys.modules
エントリ）が自動的に復元され、その後帰属コンテキスト内で**旧インスタンスの `on_load` をリプレイ**します（`reason`
は `"rollback"`）。これにより、アンロード段階で切断された外部リソースが再構築されます；終了後、
`module.rollback` イベント（ペイロード `{module_name, success}`）を発行します。

アダプターのホットリロード失敗も同様に旧登録状態を復元します；旧インスタンスが実行状態にあり、旧起動タスクが既に終了している場合、
ロールバック後に `start()` をリプレイし、`adapter.rollback` イベント（ペイロード
`{adapter_name, replayed, success}`）を発行します。切断 / bot offline などの unload 副作用
は依然として取り消せません。リプレイと `adapter.rollback` イベントには ErisPulse **2.12+** が必要です。

境界に関する注意：

- リプレイの失敗またはタイムアウトは**警告のみ**で、ロールバックを取り消しません——旧インスタンスは「クリーンアップ済み」状態に留まります
  （2.11.2 以前の動作と一致）。ログに明確に提示されます
- サードパーティが実行時に手動でキャッシュした旧インスタンスへの参照は復元範囲外です
- 対象パッケージが既にアンロードされている（entry-point が消失）場合はアンロード成功とみなし、ロールバックしません
- `on_unload` のペイロードには `reason`（`unload` / `reload` / `disable` /
  `cascade` / `dormant` / `load-failed`）が含まれ、モジュールは `reload` 時に
  リロードを跨いで存続すべきリソースのクローズを延期できます

ホットリロードの完全な能力境界、ループを跨ぐセマンティクス、モジュール側のガイドラインについては次のセクションを参照してください。

## ホットリロードの境界

ホットリロードはコードを置き換え、登録を再構築し、失敗したリロードをロールバックしますが、**プロセスの再起動ではありません**。回収されるのは**所有権システムに登録されたランタイムリソース**です。どの owner にも属さないリソース、ユーザー定義のデータ、サードパーティライブラリ内部のキャッシュは、リロードによって消えません。

### 機能の境界

| オブジェクト | リロード後の動作 | 説明 |
|------|-----------|------|
| モジュールコード / クラス定義 | 対応、再インポート | 旧 `sys.modules` 条目はクリーンアップ |
| `on_unload` / `on_load` | 対応、順序付きでトリガー | 失敗した場合は `on_load` を再実行（上記参照） |
| コマンド / ハンドラ / ルーティング / ライフサイクルフック | 対応、自動的に登録解除・再登録 | 所有権回収チェーンでクリーンアップ |
| `spawn_background` / `spawn_later` / `spawn_thread` | 対応、owner に応じてキャンセル | スレッドは観測登録のみ、強制終了は不可 |
| 主ループ上での `asyncio.create_task` | 対応、自動的に所有権付きでキャンセル | タスク工場がインターセプト（サードパーティライブラリ内部の作成も含む） |
| ストレージブリッジループ上で派生されたタスク | 対応、所有権付きでキャンセル | ブリッジループもタスク工場を装着 |
| `ownership.track()` で登録されたリソース | 対応、`release()` を呼び出す | タスク工場では制御できない Loop-bound リソース |
| `on_cleanup` フック | 対応、トリガー | ツールモジュールが管理するハンドルを破棄する |
| 永続化上書き (`persist=True`) / 設定ファイル | 対応せず、保持 | ユーザーの資産 |
| サードパーティライブラリ内部のキャッシュされたオブジェクト参照 | 対応せず | フレームワークからは見えず、モジュール側で参照を解除する必要がある |
| モジュールが `new` で生成したイベントループ / ブルースレッド | 回収しない | 下記ルール参照 |

### 3層リソース管理

1. **無感覚インターセプト層**——イベントループレベルのタスク工場。owner コンテキスト内でのタスク生成はすべて自動的に所有権付きになり、主ループとストレージブリッジループをカバー。
2. **所有権化スケジューリング層**——`spawn_background` / `spawn_later` / `spawn_thread`。
3. **協力的登録層**——`ownership.track()` / `on_cleanup()`。タスク工場では制御できないリソース（Loop-bound 接続プール、サードパーティクライアント）を対象。

### イベントループの境界

| ループ | 誰が作成 | タスク工場を装着 | 用途 |
|------|--------|-----------|------|
| 主ループ | `sdk.run()` / `sdk.init()` | インストール済み | 全ての業務コード |
| ストレージブリッジループ | `AsyncBridge`（ストレージの最初の同期呼び出し時） | インストール済み | 同期ストレージ API のバックグラウンド実行 |
| 臨時ループ | `spawn_background` のバックアップ | インストールされていない、使用後即閉じる | 主ループが準備完了していない際の最終手段 |

**臨時ループは最終手段**：呼び出しスレッドを同期的にブロックし、ループが閉じた後に内部で派生したサブタスクは失われる（ログに `temp_loop_fallback` 警告が出る）。この警告が表示された場合、モジュールが誤ったタイミングでバックグラウンドタスクをスケジュールしている。

**ループ間キャンセルは最善を尽くす**：`cancel_owner_tasks` がタスクが他の実行中のループ上にある場合、`call_soon_threadsafe` を使ってキャンセルを投递し、`cross_loop_task_residual` 警告を出すが、**その終了を待たない**（ループ間の待ちは安全ではない）。この警告が表示された場合、自作のイベントループを確認する必要がある。

**キャンセル待ちは上限あり**：`cancel_owner_tasks` は同じループのタスクにキャンセルを投げた後、最大でタイムアウト時間まで待つ。タスクが `CancelledError` をキャッチした場合、無限に待たれず、そのタスクは自身で終了するかプロセスが終了するまで残る——ハンドラやバックグラウンドタスクはキャンセルをキャッチしてはならない。

### モジュール側のルール

```python
# 推奨
spawn_background(self._poll())            # 所有権付きのバックグラウンドタスク
spawn_later(30, lambda: self._cleanup())  # 所有権付きの遅延タスク
spawn_thread("poller", self._loop_body)   # 所有権付きのスレッド（エントリポイントに owner が自動的に付く）
ownership.track(pool)                     # 明示的に登録 Loop-bound リソース
await sdk.storage.aget(key)               # 非同期コンテキストで直接非同期 API を使用

# 避けるべき
asyncio.create_task(self._poll())         # ブルータスク：参照が無いため GC されやすい
asyncio.new_event_loop()                  # 自作ループ：所有権体系では制御できない
threading.Thread(target=self._loop_body)  # ブルースレッド：エントリポイントに owner コンテキストがない
self._storage.get(key)                    # 非同期コンテキストで同期的にストレージを呼び出す：主ループをブロック
```

### チェックリスト

1. ログに `cross_loop_task_residual` があるか？→ リソースが自作ループに属している
2. ログに `temp_loop_fallback` があるか？→ 主ループが準備完了する前にバックグラウンドタスクがスケジュールされた
3. `attached to a different loop` というエラーが出るか？→ 自作ループの確認、またはループ間で接続オブジェクトを再利用していないか確認
4. `ownership.orphans()` に出力があるか？→ 卸載後に owner 名下のリソースが生き残っている

## 設計上の境界：アンロード時にクリーンアップされないリソース

帰属は**モジュールコードが登録したランタイムリソース**のみを回収します。以下のリソースは**ユーザー設定セマンティクス**に属し
（制御権はユーザーにあり、意図的に設定されている可能性があります）、モジュールのアンロード後も設定と共に永続的に保持されます：

| リソース | セマンティクス | 説明 |
|------|------|------|
| `overrides.*.set(persist=True)` | 永続化オーバーライド | 設定ファイルに書き込まれ、再起動を跨いで有効；モジュールのアンロードでは削除しない（ユーザーの明示的設定） |
| `scope.set_action()` などのスコープルール | 権限コントロールプレーン | ユーザー/Dashboard が管理し、モジュールのアンロードではルールを回収しない |
| `overrides.acl.set(persist=True)` | コマンド ACL | 同上 |
| Conversation `save()` 永続化 | マルチターン会話アーカイブ | データアセットはクリーンアップしない |

ランタイムの一時書き込み（`persist=False`）は owner と共に回収されます——**永続化するかどうかが
「ユーザーアセット」と「モジュールのランタイム状態」の境界線です**。

## 内部実装：帰属の仕組み

**一言で言えば**：アトリビューションチェーン（contextvar の伝播）が「誰の勘定に記録されるか」を決め、キャンセルチェーン（タスク登録表）が「アンロード時にキャンセルできるか」を決めます——2つのチェーンは独立して動作し、リソースが正しくクリーンアップされるには両方が揃う必要があります。

帰属システムは**2つの独立したチェーン**で構成されており、それらの役割分担を理解することが帰属問題のトラブルシューティングの前提です：

### アトリビューションチェーン（contextvar の伝播）

`runtime/context.py` の `current_owner` などの ContextVar は**アトリビューション**を担当します——
「この瞬間にこのコードが登録したリソース/発した呼び出しが誰の勘定に記録されるか」。伝播ルールは Python
contextvars のセマンティクスに従います：

| 実行パス | context が伝播するか | アトリビューション結果 |
|---------|----------------|---------|
| 同期呼び出しチェーン / `await` チェーン | ✅ 伝播 | 正しいアトリビューション |
| `owner_scope` 内の `asyncio.create_task` | ✅ 伝播（task は作成時点の context をコピー） | タスク**内部**のフレームワーク呼び出しは正しくアトリビュートされる |
| `run_in_executor` / 生スレッド | ❌ 非伝播 | アトリビューション喪失 |
| 自作イベントループ | ❌ 非伝播 | アトリビューション喪失 |

> アトリビューション ≠ 登録：context の伝播は「誰の勘定に記録されるか」にのみ影響し、リソースがクリーンアップされるかどうかは
> 後述のキャンセルチェーンに入ったかどうかに依存します。

### キャンセルチェーン（タスク登録表）

`runtime/tasks.py` の `_owner_tasks` 登録表は**ライフサイクル**を担当します——
「owner 名下にどの未完了タスクがあり、アンロード時に一括キャンセルされるか」。タスクが登録表に入る経路：

1. **明示的スケジューリング**：`spawn_background()` / `self.spawn()` → 作成時に
   `current_owner` をキャプチャ（または明示的な `owner=` 引数）→ 登録表に登録；
2. **Task Factory による自動登録**（2.8.3）：`install_owner_task_factory()`
   がフレームワーク起動時にメインイベントループへ導入——**あらゆる**タスク作成（サードパーティライブラリ内部の
   `create_task` を含む）がファクトリを通過する際に `current_owner` を読み取り、None でなければ登録。

登録表は自己クリーンアップします：各タスクには `done_callback` が付いており、完了した時点で表から削除されるため、リークはありません。

### キャンセルシーケンス（モジュールのアンロード）

```
module.unload()
  → on_unload(event)                    # モジュール自身のクリーンアップ（フォールバックのタイムアウト保護）
  → フレームワークが当該 owner のコマンド/イベント/フック/ルーティングを登録解除
  → cancel_owner_tasks(owner)           # タスク登録表によるフォールバックキャンセル
      → 順次 task.cancel()              # 現在キャンセルロジックを実行中のタスク自身を除外
      → await gather(pending, timeout)  # 回収を待機（タイムアウト時はブロックしない）
```

### トラブルシューティングのアプローチ

- **リソースがクリーンアップされない** → 登録表を確認：`get_owner_tasks("MyModule")` にそのタスクが含まれているか；
  含まれていなければ、登録パスが帰属チェーンを通っていない（import 時 / スレッド / 独立ループ）。上の表と突き合わせて特定します。
- **アトリビューションエラー** → エラーが起きた時点の `get_current_owner()` の値を確認；非同期遅延実行
  （コールバック/タスク）のアトリビューションは実行時ではなく作成時の context から取得されます。

## モジュール作成者ガイド

### 推奨される書き方

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
from ErisPulse.runtime import owner_scope, spawn_background

class MyModule(BaseModule):
    async def on_load(self, event):
        # フレームワークリソース：自動的に所有権が付与され、手動でのリソース解放は不要
        self.task = self.spawn(self.polling())      # バックグラウンドタスク
        sdk.router.register_home_entry("私のモジュール", "/my")  # ホームページエントリ

        # モジュール独自のリソース：owner_scope に包むことで所有権体系に組み込まれる
        with owner_scope("MyModule"):
            self.client.on_event(self._handle)      # 假想のカスタム登録

    async def on_unload(self, event):
        # フレームワークリソースは自動的に回収されるため、owner_scope がカバーしない独自リソースのみを解放する
        await self.client.close()
```

### 注意事項

- **import 時の登録は所有権が付与されない**：モジュールの最上層（import 時）に登録されたフック/ハンドラは `owner_scope` 以前に実行されるため、フレームワークレベルのリソース（owner=None）として扱われ、**リソースの解放は行われない**。すべて `on_load()` 内で登録すること。エントリースクリプト `__main__` の最上層での登録は例外：暗黙的にエントリの所有権に属する（上記の[エントリースクリプトの暗黙的帰属](#エントリースクリプトの暗黙的帰属)を参照）。
- **カスタム domain の i18n 登録**：`i18n.register(domain=...)` の domain がモジュール名と異なる場合、自動回収されない。domain=モジュール名を維持すること。
- **バックグラウンドタスクは `self.spawn()` を推奨**：2.8.3 以降では裸の `asyncio.create_task` も**自動的に暗黙的に所有権が付与される**（タスクファクトリが自動登録され、アンロード時にキャンセルされる）；ただし `self.spawn()` が推奨される書き方である。非メインループスレッドからメインループにスケジューリング、明示的な `owner=` 指定、fire-and-forget による GC 防止が可能。**2.8.3 以前のバージョン**では裸のタスクは所有権が付与されず、`self.spawn()` を使用する必要がある。
- **リソース解放の失敗は警告のみ**：1ステップのリソース解放でエラーが発生しても、他のリソースの回収は妨げられない。デバッグ/警告レベルのログで確認可能。トラブルシューティング時には TRACE ログを有効化すること。

### 登録タイミング → 所有権結果対照表

| 登録の場面 | 所有権の結果 | 説明 |
|---------|---------|------|
| `on_load()` 内でフレームワーク API（コマンド/イベント/lifecycle/ルーティングデコレータ）を使って登録 | モジュールに所有権が付与される | アンロード時に自動的に解除 |
| モジュールの最上層（import 時）に登録 | **所有権が付与されない**（owner=None） | リソースの解放は行われない。使用しないこと |
| エントリースクリプト（`__main__`）の最上層に直接登録 | エントリの所有権 `__main__` に所有権が付与される | `sdk.uninit()` で回収される。[エントリースクリプトの暗黙的帰属](#エントリースクリプトの暗黙的帰属)を参照 |
| `self.spawn()` で作成されたバックグラウンドタスク | モジュールに所有権が付与される | アンロード時に自動的にキャンセル |
| `owner_scope("Name")` 内でサードパーティ API を使って登録 | モジュールに所有権が付与される | サードパーティのコールバックが scope 内で同期的に実行されることが前提 |
| 裸の `asyncio.create_task`（`loop.create_task` / `ensure_future` を含む） | **自動的に所有権が付与される**（Task Factory、2.8.3+） | 作成の瞬間に `current_owner` を読み取り、owner コンテキスト内に自動的に登録され、アンロード時に兜底キャンセルされる。下記の[内部実装](#内部実装帰属がどのように機能するか)を参照 |
| 第三者ライブラリの非同期コールバック（aiohttp / APScheduler など）内で作成されたタスク | **自動的に所有権が付与される**（Task Factory、2.8.3+） | コールバック実行時に `current_owner` が注入されている場合（フレームワークのハンドラ実行中など）、タスクは自動的に登録される |
| `run_in_executor`（スレッドプール） | **所有権が付与されない**（非 asyncio.Task） | スレッドはタスクファクトリの管理外であり、ライフサイクルは手動で管理する必要がある |
| 独自のイベントループ（自作 loop）の中で登録 | **所有権が付与されない** | タスクファクトリはメインループにのみインストールされる。contextvars もイベントループ間で伝播しない |

> 原則：**所有権は登録の瞬間の `current_owner` コンテキストに従う**。任意の非同期遅延、スレッドプール、独立したイベントループはこのコンテキストから外れる。所有権が必要な場合は、明示的に `owner_scope` に入ること。

## ツールモジュールガイド：他のモジュールのハンドルを管理する

**シナリオ**：定期タスク、レジストリ、接続プールといった「ツールモジュール」は、他のモジュールの代わりにものを保管します——
相手が `on_load` 内で `sdk.Cron.on_trigger(handler)` を呼び出すと、あなたのコンテナには相手のインスタンスを指す
コールバックが保存されます。フレームワークは相手が登録したすべてのフレームワークリソースを自動的にクリーンアップしますが、
あなたの**プライベートコンテナ内の参照**はクリーンアップできません：相手がアンロードされた後もあなたのコンテナがそのインスタンスを引き留めているため、
GC による回収ができません（メモリリーク、`purge` のリーク診断が「回収不可」と報告します）。

**解決策**：相手のものを登録する同じ関数内で `on_cleanup()` を呼び出すと、
フレームワークは相手のアンロード / 無効化時にあなたのクリーンアップ関数を自動的にコールバックします：

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class CronModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {モジュール名: そのモジュールが管理するコールバックのリスト}

    def on_trigger(self, handler):
        # 呼び出し元モジュール名を自動識別（on_load からの直接呼び出し / module.call いずれも正しく処理）、
        # 戻り値は解析された owner で、そのまま記名キーとして使用可能
        owner = on_cleanup(self._drop)
        self._entries.setdefault(owner, []).append(handler)

    def _drop(self, owner: str):
        """相手モジュールがアンロード/無効化された際にフレームワークが自動的に呼び出す：ハンドルを破棄するだけでよい"""
        self._entries.pop(owner, None)

    async def on_unload(self, event):
        off_cleanup(self._drop)  # ③ 自身のアンロード前にフックを登録解除し、フックテーブルが self を保持するのを回避
```

フレームワークが保証する動作：

| 項目 | 動作 |
|--------|------|
| トリガータイミング | 相手モジュールの unload / disable、またはアダプターの終了——いずれもフレームワークのクリーンアップチェーン内でトリガーされ、purge のリーク診断より早い |
| 呼び出し元の識別 | 直接呼び出しでは `current_owner` を取得；`module.call()` 経由の呼び出しでは呼び出し元（`current_caller`）を取得；`on_cleanup(cb, owner="モジュール名")` で明示的に指定することも可能。**強制検証**：owner が解決できない場合（3つのソースすべてが欠落）は `ValueError` をスロー——プライベートツールモジュールは自身の読み込みコンテキスト内でフックを登録すべきです |
| コールバックシグネチャ | `cb(owner: str)`、同期 / 非同期いずれも可；非同期はタイムアウト保護付き（`CLEANUP_CALLBACK_TIMEOUT_SECS`、デフォルト 10 秒） |
| フォールトトレランス | 個々のコールバックの例外 / タイムアウトはログ記録のみで、他のフックとクリーンアップチェーンには影響しません |
| 重複登録 | 同一の `(owner, callback)` は冪等に重複排除 |

**不要な場合**：相手が登録したのがフレームワークリソース（コマンド、イベントハンドラー、ルーティング、
バックグラウンドタスクなど）であれば、フレームワークが完全に自動でクリーンアップします（上記の[帰属リソースの全体像](#帰属リソースの全体像)を参照）。
あなたのプライベートコンテナ内に保持している相手のハンドルにのみ `on_cleanup` が必要です。
モジュール開発の視点からのクイックリファレンス版は
[ベストプラクティス · ツールモジュール](../developer-guide/modules/best-practices.md#ツールモジュール他のものを管理する際はアンロード通知を受け止める) を参照してください。



### 影子模块与灰度转正

# シャドウモジュールとグレーディングからの本番移行

> [!TIP]
> **この記事を読むべきタイミング**：新バージョンをグレーディング配信する必要がある場合（新旧バージョンを並行して試運転し、動作の比較と本番移行・ロールバックを行う）です。不要な場合は飛ばしても、他の機能への影響はありません。

> **この記事を読むことでわかる内容**：シャドウモジュールの5つの隔離チェックポイント、動作の diff での対応方法、`promote` による本番移行と失敗時のロールバックの流れ、そしてフレームワークが制御できない誠実な境界についてです。
>
> **本記事では取り上げない内容**：通常のモジュールのホットリロードや所有権のクリーンアップの一般的なメカニズム（[所有権（owner）システム](ownership.md)を参照）。

シャドウとは、同じモジュールの**新バージョン**を、独立した owner（例：`roll_shadow`）として、本番の旧バージョンと並行して試運転するもの。シャドウは本物のイベントの**コピー**を受け取り、出力は**実際には発行されず、記録されるだけ**です。`shadow_diff` で2つのバージョンの動作を比較し、問題がないことを確認した後、`promote` で1回の操作で本番移行を行い、`dismiss` でいつでも取り消すことができます。**モジュールのコードは一切変更せず、すべてランタイム API によって駆動**されます。`load / unload / reload` と同じような運用操作であり、Dashboard やカスタム管理モジュールから直接呼び出すことができます。設定項目を書く必要は一切ありません。

{!--< tips >!--}
1. 起動：``await sdk.module.shadow_start("roll", source="v2のパス")``
   ——新版のコードは、独立した owner（デフォルトではパス名）として旧版と並行して動作します。
2. シャドウは実際の配布や依存関係グラフには参加しません：同名のコマンドはシャドウのディレクトリに進み、ルーティングは登録されるだけ、ライフサイクルのブロードキャストは静かに、プラットフォームイベントメソッドの注入は効果がなく、`module.call` と依存解析は引き続き v1 を指します。
3. 本番移行は常に人間による確認が必要です：``await sdk.module.promote_shadow("roll")``、失敗した場合は自動的に旧インスタンスに戻り、サービスを継続します。``dismiss_shadow`` でいつでも取り消すことができます。
{!--< /tips >!--}

シャドウの owner はデフォルトでソースパス名から取得されます。パス名が空、不正、または**グレーディング対象のモジュール名と同じ**場合（whl ファイルをアップロードする際にソースディレクトリがパッケージ名と同じ）は、owner は ``<モジュール名>_shadow`` に変更されます。

## クイックスタート

```python
# v2 コード：通常のモジュールの書き方、シャドウを一切意識しない（任意のディレクトリ、例：downloads/roll_v2/）
```

```python
# 本番ボット内で（Dashboard / 管理モジュールから呼び出し）、1行でカナリアを起動：
await sdk.module.shadow_start("roll", source="downloads/roll_v2")
# → シャドウは独立した owner "roll_v2" として v1 と共存し、アウトバウンドは傍受・記録される

# トライアル実行中に動作を比較：
report = sdk.module.shadow_diff("roll")
# {"shadow_owner": "roll_v2", "count": 3, "aligned": [...]}
```

- **v1 の実際の送信**：受信箱（transcript）からの bot タイムライン
- **v2 の送信意図**：シャドウ台帳（アウトバウンドゲートが記録した「送りたかったもの」）
- 両者は `trace_id` で整列されます——同じメッセージについて、2つのバージョンがそれぞれなぜ発火した/しなかった、
  何を送りたかった/実際に送ったのかが一目瞭然

問題ないことを確認したら昇格：

```python
await sdk.module.promote_shadow("roll")   # 昇格、失敗時は自動的に v1 へロールバック
await sdk.module.dismiss_shadow("roll")   # または：シャドウを破棄
```

## 五つの隔離ゲート

| ゲート | 機能 |
|----|------|
| イベントのコピー | シャドウプロセッサはイベントの**独立したコピー**（`shadow` というマーク付き）を受け取ります。シャドウによる変更 / 所有権の取得 / 伝播の停止はコピーにのみ影響し、元のイベントチェーンには影響しません。|
| 出力ゲート | シャドウの `Send` DSL と `Api` 呼び出しはすべて記録され、記帳されます（成功した形の仮のレスポンス）。実際には送信されません。シャドウは重複した返信を行いません。|
| ストレージのオーバーレイ | シャドウの KV への書き込みはメモリ内のオーバーレイに格納され、データベースに書き込まれることはありません。読み取りはまずオーバーレイをチェックし、ヒットしない場合は本物のデータベースにアクセスします（グレーディングは本物のデータで実行されます）。削除操作は墓石として記録されます。|
| ルーティングの無効化 | シャドウの HTTP/WS/SSE ルーティングは登録のみ行われ、マウントされません。同名のコマンドはシャドウのコマンドディレクトリに登録されますが、プラットフォームイベントメソッドの注入は行われません。|
| ライフサイクルの静音 | シャドウは自身のライフサイクルイベントをブロードキャストせず、エコシステムの依存関係図に参加しません（`module.call` と依存解析は v1 に引き続き向かいます。半完成品が依存されるのを防ぎます）。|

設定の継承：シャドウはデフォルトで**元のモジュールの設定セクションを継承**します（そうでなければグレーディングが失真します）。転正後は設定はその場で有効になります。

## 诚实な境界（遮断できない）

- フレームワークの送信 / API / KV ストレージ / 統一 HTTP クライアントはすべて遮断可能；
  フレームワークを迂回して裸の `aiohttp` を起動、スレッドを開いて外部システムに書き込む —— フレームワークは遮断できない
- **ORM の読み書きはカバレッジの意味内に含まれない**（行単位の overlay では SQL 層で綺麗に実現できない）——
  シャドウ期間中は ORM を使って隔離を依存しないことを推奨
- **シャドウのソースはローカルパス**：新しいコードはパスを介してインポートされ、独立した所有者によってロードされる。ソースとインストール済みの同名のパッケージが並存する——シャドウは接頭辞付きのエイリアス名でインポートされ、パッケージ内のサブモジュールはシャドウディレクトリに解析される。インストール済みのパッケージには影響しない（同名の whl をアップロードするグレーディングはこのパスによる）
- シャドウのパッケージ内に**自身のパッケージ名を絶対インポート**している場合（`from mypkg import x`、`import mypkg.y`），
  解析されるのはインストール済みの旧版のサブモジュールである——相対インポート（`from . import x`）のみがシャドウディレクトリに解析される。パッケージ内で互いに相対インポートしているモジュールのグレーディングが完全な新版の動作になる
- 泄漏監査器（`sdk.module.audit`）はシャドウリソースの所有権を確認可能；フレームワークを迂回する副作用は少なくとも無音にならない

## 転正とロールバック

`promote` プロセス：現在のバージョン（依存関係を含む）をスナップショット → 完全にアンロード → シャドウインスタンスの退場 → シャドウが本物の名前で登録・ロード → いずれかのステップで失敗した場合は自動的にロールバックし、旧インスタンスがサービスを継続します（可能な限りの意味：`on_unload` で実行された副作用は取り消せません。ロールバック後、旧インスタンスは既に終了した状態になります）。転正に成功したシャドウリソースは回収され、バインディングが解除されます。元のモジュールの設定はその場で有効になります。`dismiss` も標準のアンロード（シャドウの `on_unload` を実行）を経て、残留インスタンスを残しません。

**永続化の注意点**：`promote` はランタイムの切り替えです —— 再起動後も v2 として動作し続けます。新しいバージョンを**永続的にインストール**する必要があります（`pip install -U` 新バージョン / プラグインファイルを置き換え）。ランタイムの切り替えはパッケージ管理を自動的に行うものではありません。ダッシュボードの「転正して永続化」は、転正に成功した後にバックグラウンドでアップロードされた whl ファイルを pip でインストールし、この手順を自動化します。通常の `promote` では、ファイルは永続化されません。

## 3つのハード境界

| 境界 | 説明 |
|------|------|
| pip 排他 | シャドウ期間は**展開のみでインストールしない**：whl の原本を `shadows/<module>/` に保存するのは昇格後の永続化のためだけであり、シャドウ実行中は pip インストールを行わず、インストール済みパッケージの上書きによる本番環境の挙動ドリフトを回避します |
| promote はディスクに書き込まず | `promote_shadow` は実行時の切り替えのみを行い、パッケージマネージャーには書き込みません。再起動後は v1 にロールバックされます（設定では依然として旧バージョンを指しています）。再起動後も v2 を維持したい場合は「昇格して永続化」または手動の `pip install` を使用してください |
| サードパーティ依存関係 = プロセスにインストール済みのバージョン | シャドウが import するサードパーティライブラリは**現在のプロセスにインストール済みのバージョン**を使用します。whl が宣言する新規依存関係は自動インストールされず、依存関係が不足している場合はシャドウのロードに失敗します（エラーはそのままスローされます） |

> whl の取り込み、`list_shadows` および「昇格して永続化」（`shadow_ingest_whl` /
> `shadow_promote_persist` / `shadow_persist_status`）には ErisPulse **2.12+** が必要です。
> 旧バージョンの SDK では自動的に基本シャドウ（展開して起動するのみで、永続化なし）に縮退し、Dashboard の機能検出により自動的に切り替わります。

運用向けクエリインターフェース：`sdk.module.list_shadows()` は現在のすべてのバインディング
`{元モジュール名: シャドウ owner 名}` を返し、Dashboard / スクリプトでの集約表示に使用できます。

whl の取り込みと「昇格して永続化」の実装は SDK に帰属します：展開 / ディスクへの保存 / pip
オーケストレーションは SDK のバージョン進化に伴って変化し、Dashboard は単なる呼び出しエントリに過ぎません。



### 模块间通信

# モジュール間通信

> [!TIP]
> **この記事を読むタイミング**：RPCによるモジュール間呼び出し、サービス契約、宛先指定イベント、またはコールドスタート時のイベントリプレイが必要な場合。必要なければ飛ばしても、他の機能の使用に影響はありません。

> **この記事を読んだ後には**：3層通信モデル（RPC / 宛先指定イベント / ブロードキャスト）の選択のコツ、`meta.services` によるサービス契約とサービスディレクトリ、出向き監査の設定方法、およびラグドウォーキングとコールドスタート時のイベントリプレイについて理解できます。
>
> **この記事では扱いません**：ライフサイクルイベントシステム自体の登録 / 発火 / 優先度のメカニズム（[ライフサイクル管理](lifecycle.md)を参照）；ラグドロードの設定と activate_on の宣言（[ラグドロードシステム](lazy-loading.md)を参照）。

> [!NOTE]
> 本章の内容は ErisPulse **2.8.0+** が必要です。

ErisPulse では、モジュール間には**3層の通信モデル**が存在し、「点対点 → 宛先指定 → ブロードキャスト」の順序で構成されています：

| 層 | API | 意味 | 代表的なシナリオ |
|---|---|---|---|
| **RPC** | `await sdk.module.call("Chat", "get_history", ...)` | 点対点のリクエスト-レスポンス、契約 / 監査 / タイムアウト付き | 他のモジュールの機能を呼び出す（履歴の取得、翻訳、返金など） |
| **宛先指定イベント** | `await lifecycle.emit("message_received", {...}, to="Chat")` | 指定されたモジュールが登録したライフサイクルフックにのみ配信 | 上流の状態変化を下流に通知する（「新しいメッセージを受け取りました」など） |
| **ブロードキャスト** | `await lifecycle.emit("config.updated", {...})` | フレームワーク全体で見えるライフサイクルイベント | 設定のホットアップデート、モジュールの起動 / 終了 |

{!--< tips >!--}
選択のコツ：**返り値が必要な場合は `call` を使い、特定のモジュールのフックに通知したい場合は `emit(..., to=...)` を使い、全員に通知したい場合は `emit(...)` を使う**。
{!--< /tips >!--}

## RPC: module.call

```python
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

`sdk.module.Chat.get_history(...)`（変更なし）の属性アクセスとの違いは以下の通りです：

| | `module.call()` | 属性アクセス |
|---|---|---|
| 目標が登録されていない / 有効になっていない | `ModuleNotAvailableError` をスロー | `AttributeError` をスロー |
| ラグジュアリーなモジュール | **自動的に起動**（イベント駆動モジュールはアクティベーションロックを通過） | 非同期初期化モジュールは `RuntimeError` をスロー |
| `current_owner` | **ターゲットモジュール**に帰属（内部の wait_reply / 送信 / ログは正しい帰属） | 呼び出し元に保持 |
| タイムアウト | 30秒（`timeout=` で上書き、None でタイムアウトなし） | なし |
| scope 審査 | 呼び出し元が出口のゲートを通過 `actions.<呼び出し元>.call` | なし |
| 契約検証 | `meta.services` のホワイトリスト | なし |

### エラー体系

```
ModuleError                      # モジュールシステムのエラー基底クラス
└── ModuleCallError              # 跨モジュール呼び出しの基底クラス（module / method 属性を含む）
    ├── ModuleNotAvailableError  # 目標が登録されていない / 有効になっていない / 起動に失敗
    ├── ServiceNotProvidedError  # メソッドが services ホワイトリストにない / 私的メソッド / 存在しない
    └── ModuleCallTimeoutError   # クロージャー関数がタイムアウト
```

すべて `ErisPulseError` 体系に属し、`from ErisPulse.Core import ModuleCallError` でキャッチ可能です。

## サービス契約: meta.services

サービス提供者は `get_meta()` で公開するホワイトリストを宣言します（`commands` と対称）：

```python
from ErisPulse.Core.Bases import BaseModule, ModuleMeta

class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="チャット",
            services=[
                "get_history",                                       # 簡単な形
                {"name": "translate", "description": "テキストを指定された言語に翻訳する"},  # 説明付き
            ],
        )

    async def get_history(self, session_id, n=20): ...
    async def translate(self, text, target_lang): ...
    def _internal_helper(self): ...   # 下線付きメソッドは外部から呼び出し禁止
```

**開発者は無感覚なデフォルト**：

- `services` を宣言していない → **公開**メソッドはすべて `module.call()` で呼び出せる（属性アクセスと同様）、宣言は不要
- 宣言後 → ホワイトリストに絞られ、越境呼び出しは `ServiceNotProvidedError` をスロー——「これが外部に約束したメソッド」を明示する
- 制限の**主制御権はユーザー側**：`scope.actions` の設定が「誰が誰を呼び出せるか」を決定（後述の審査参照）、モジュール作者の `services` はサービス面の宣言に過ぎず、2つの層は互いに置換不可能

**サービス紹介**：各サービスに人間 / AI が読める説明を付ける——不要なら何も書かなくてよい、説明は**メソッドの docstring 首行**（フレームワークは docstring 形式を要求している）から自動取得：

```python
async def translate(self, text, target_lang):
    """テキストを指定された言語に翻訳する"""    # ← この行がサービス紹介として自動取得される
    ...
```

**パラメータ提示**：呼び出し元（特に AI エージェント）は各パラメータの意味を知る必要がある。不要なら何も書かなくてよい、提示はメソッドの docstring の **`:param:` 行**から自動取得：

```python
async def render_card(self, html, width=800, height=0):
    """HTMLを画像ファイルにレンダリングする

    :param html: レンダリングするHTMLテキスト          ← 自動的にパラメータ提示として取得される
    :param width: 画布の幅ピクセル、0は内容に応じて自動調整
    :param height: 画布の高さピクセル、0は内容に応じて自動調整
    """
```

微調整が必要な場合（docstring を上書き / 多言語対応）は dict 形式で `description` と `parameters` を宣言（両方とも i18n 辞書に対応；`parameters` は**パラメータ**と docstring をマージし、docstring が優先、宣言されたが存在しないパラメータはフィルタリングされる）：

```python
services=[
    {"name": "translate", "description": "テキストを指定された言語に翻訳する"},
    {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "会話の要約"}},
    {
        "name": "render_card",
        "description": "HTMLを画像ファイルにレンダリングする",
        "parameters": {"html": "HTMLテキスト", "width": "幅ピクセル、0は自動調整"},
    },
]
```

## サービスディレクトリ: services()

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': 'テキストを指定された言語に翻訳する',
#            'parameters': {'session_id': 'セッションID', 'n': '返却件数'}}]}

sdk.module.services("Chat")   # 指定されたモジュールのみを照会
```

- **明示的に `meta.services` を宣言したモジュール**のみをリストアップ（宣言していないモジュールはディレクトリに表示されない）
- 各サービスにはメソッドのシグネチャ文字列（`inspect.signature` から抽出）、説明文、パラメータ提示が付く
- **ラグジュアリーなモジュールもディレクトリに表示される**（サービス発見はロードより先に発生）——呼び出し元はこれにより、`call()` でターゲットモジュールを起動するかを判断できる
- トポロジーにも反映される：`sdk.module.get_topology()` の各モジュール項目に `services` フィールドが含まれる

{!--< tips >!--}
**MCP 化の道筋**：サービスディレクトリ（名前 + シグネチャ + 説明 + パラメータ提示）は MCP tool の形状に相当する——各サービスは自然に ``{"name", "description", "parameters"}`` になる。将来、フレームワークは ``services()`` を直接 MCP サーバエンドポイントとして公開し、AI がモジュールの能力を発見して呼び出せるようにする。また、``scope.actions.call`` 審査は AI 呼び出しのセキュリティゲートとして自然に機能する。
{!--< /tips >!--}

## 出力審査: 誰が誰を呼び出せるか

`module.call()` は**呼び出し元モジュール**の立場で scope の出力ゲートを通過する：

```toml
[ErisPulse.scope.actions.CallerModule.call]
deny = ["Chat.get_history"]        # CallerModule が Chat の get_history を呼び出すことを禁止
# allow = ["Chat.get_*"]           # またはホワイトリスト：get で始まるサービスのみを許可
```

- `name` の形式は `<ターゲットモジュール>.<メソッド名>`、正確な一致 / glob / `re:` 正規表現が可能
- フレームワーク層の呼び出し（owner コンテキストがない、例：起動スクリプト）は審査制約を受けない
- 拒否された呼び出しは `ModuleCallError` をスロー（TRACE ログ `core.module.call_denied`）

設定方法は [作用域（scope）](scope.md) の出力側の詳細を参照。

## 指定イベント: lifecycle.emit の to パラメータ

ライフサイクルイベントは指定送信をサポート：`to` でターゲット所有者（owner）を指定すると、イベントはその owner として登録されたフックにのみ配信される（`on_load` 内で登録されたフックは自動的に本モジュールに帰属）、他のモジュールやワイルドカード `*` ハンドラは感知しない。

```python
from ErisPulse.Core.lifecycle import lifecycle

# 投递元：イベントは Chat モジュールが登録したフックにのみ投递される
await lifecycle.emit("message_received", {"text": "hi", "from": "u1"}, to="Chat")

# 訂閱元（Chat モジュール内）：同名のフックを登録し、owner は登録時に自動的に記録される
@lifecycle.on("message_received")
async def on_message_received(data): ...

@lifecycle.on("message")          # 点式の親前缀も同様に有効（owner でフィルタリング）
async def on_any(data): ...
```

意味の詳細：

- ターゲット owner に登録されたフックがない → イベントは**静かに破棄**（**存在しない場所には送らない**）、`lifecycle.has_handlers("message_received")` で事前に検出可能
- `data` が dict の場合、`_trace_id` が自動的に付与される（既存値を上書きしない）、全トラッキングと連携
- ブロードキャストと指定は同じフック登録を共有：`emit(...)` に `to` を指定しないと全フレームワークにブロードキャスト、`to` を指定すると同一イベントはターゲットモジュールにのみ見える
- `emit_sync` / `submit_event`（互換 API）も `to=` パラメータをサポート

> [!NOTE]
> 指定イベントは軽量な通知であり、**ターゲットの検証やラグジュアリーな起動は行わない**；ターゲットの存在性検証、契約審査、または返り値が必要な場合は、[RPC: module.call](#rpcmodulecall) を使用してください。

## ラグジュアリーなモジュールと呼び出し

`module.call()` はラグジュアリーなモジュールに対して**透明な起動**を行う：

- イベント駆動ラグジュアリーなモジュール（`activate_on` で宣言）→ 活性化ロック `_activate()` を通る、活性化後はトリガースタブが自動的に登録解除
- 通常のラグジュアリーなモジュール → 同期初期化または通常のロード経路（冪等）
- 起動に失敗 → `ModuleNotAvailableError`

つまり：**呼び出し元はターゲットモジュールがロードされているかどうかを気にする必要はない**、また、ターゲットを起動するために特定のイベントを待つ必要もない。

指定イベント（`lifecycle.emit(..., to=...)`）はラグジュアリーな起動を行わない——ターゲットがロードされていないとフックが存在しない、イベントは静かに破棄される；確実に送信したい場合は `module.call()` を使用してください。

## クールスタート時の再再生

新規インストール / 再起動のモジュールは一部のチャットを逃した——`get_load_strategy(replay=...)` により、フレームワークはモジュールが準備された後、会話の受信箱に含まれる最近のメッセージを**再再生**してモジュール自身に送る：

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyAIModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=False,
            priority=100,
            replay="5m",        # 最近の5分間を再再生（"1h" / "300"秒の形式も可）
        )

    async def on_load(self, event):
        @message.on_message()
        async def handle(e):
            if e.get("replayed"):
                # 合成イベント：コンテキストの補完のみ、送信などの副作用は発生しない
                ...
```

意味の詳細：

- データソースは[会話の受信箱](interaction.md#会話受信箱eventhistory)（`sdk.transcript.recent()`）であり、モジュールのロード完了後にバックグラウンドで実行され、起動をブロックしない
- 合成イベントには `replayed: True` フラグ、`platform / detail_type / user_id / alt_message` が含まれ、**本モジュールのハンドラにのみ分発される**——他のモジュールには再再生の影響を受けない
- 受信箱が有効 / 記録がない / 時間の宣言が不正（`replay_invalid` 警告）の場合は静かにスキップされる

## イベントの冪等性と重複除去

プラットフォームの websocket 再接続後に同じイベントが重複送信されることがよくある（同じ `event["id"]`）——配信エントリは id に基づいて LRU で重複除去（容量 4096）、同じ id のイベントは1回しか配信されない。

```toml
[ErisPulse.framework]
event_dedupe = true   # 既定で有効；テスト環境で固定 id の合成イベントを生成する場合は無効化可能
```

アダプターが**登録**（新接続のライフサイクルの起点）されたときに、自動的に重複除去キャッシュがリセットされる。



### 启动流程与手动控制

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



### 性能基准与调优

# パフォーマンスベンチマークとチューニング

> [!TIP]
> **いつこのドキュメントを読むべきか**：イベントのスループットやレイテンシの数値に関心がある場合、デプロイ前のキャパシティ評価、バージョンアップグレード前後のパフォーマンスリグレッションを比較したい場合に読んでください。必要がなければ読み飛ばしても、他の機能の利用には影響しません。

## 実測ベンチマーク（2026-10-05、Python 3.13.14）

同一マシン上での前後2回の実測（ウォームアップ + 複数回のサンプリングによるパーセンタイル算出）、NoneBot2 2.5.0 は独立環境の対照。
すべての数値はリポジトリ同梱のベンチマークで再現可能：`python tests/performance/benchmark.py`。

### イベントディスパッチ（ops/s、値が高いほど良い）

| ベンチマーク項目 | ErisPulse | NoneBot2 2.5.0 | 比較 |
|---|---|---|---|
| バス単一ハンドラ逐次レイテンシ | **9,189** | 3,021 | 3.0× |
| バスフラッドスループット（1000 イベント/ラウンド） | **9,877** | 2,055 | 4.8× |
| 10 ハンドラ/イベント スループット | **4,309** | 435 | 9.9× |
| コマンドヒット（/コマンド） | **2,165** | 677 | 3.2× |
| コマンドミス（コマンド以外のメッセージ） | **10,818** | 921 | 11.7× |
| メッセージブリッジ単一ハンドラ（デフォルト全パイプライン） | **2,804** | 2,144 | 1.3× |

### その他サブシステムの能力（最適化後）

| ベンチマーク項目 | ops/s | ベンチマーク項目 | 数値 |
|---|---|---|---|
| getConfig ホット読み取り | 1,086,957 | ORM 単一 create | 407/s |
| KV aset（sqlite） | 1,659 | GET /health（ASGI） | 1,188/s |
| KV aget（sqlite） | 3,333 | module.call RPC | 148,905/s |
| エンドツーエンドメッセージ往復 | 298 | 混合負荷 | 142/s |

### 起動時間

| フェーズ | ErisPulse | NoneBot2 |
|---|---|---|
| インタプリタ空転対照 | 59.5ms | — |
| コールドインポート | 241.7ms | 249.6ms |
| sdk.init / NoneBot init | 30.8ms | 162.3ms |

## ベンチマークの実行とリグレッション比較

```bash
# クイックモード（サンプル数は約1/4、スモークテスト用）
python tests/performance/benchmark.py --quick

# 完全なベースラインをファイルに保存（8スイート：config/event/storage/send/router/module/overall/startup）
python tests/performance/benchmark.py --json baseline.json

# 旧ベースラインとの比較（差分が±5%の閾値内ならノイズとみなす）
python tests/performance/benchmark.py --compare baseline.json

# HTMLレポート / ストレージスイートのバックエンド指定
python tests/performance/benchmark.py --html report.html
python tests/performance/benchmark.py --backend mysql
```

> CI に関する注意：ベンチマークの数値はマシンによって変動するため、`--compare` の ±5% 閾値は**同一マシン**での前後比較（アップグレード検証）にのみ適しており、マシンをまたぐゲート判定には適していません。

## チューニングのポイント

1. **メッセージブリッジの全経路におけるボトルネックはセッション記録**：デフォルトで transcript 記録が有効（2.9 以降はメモリバッファ + バックグラウンドでの一括永続化）；監査要件がない場合は無効化可能で、全経路のスループットは約 2,804 → 3,774 ops/s に向上
2. **GC 管理**：`ErisPulse.framework` の proactive_gc 設定グループ（interval / full_every / memory_growth_mb / `idle_only`）——イベントのピーク時には自動的に GC をスキップ；init フェーズでの `gc.freeze()` は組み込み済み
3. **ストレージバックエンド**：ローカル単体の sqlite（WAL）で十分；マルチインスタンスでデータ層を共有する場合は mysql / postgres に切り替え（[ストレージバックエンド](storage-backends.md) を参照）
4. **ホットパスは最適化組み込み済み**（2.9 以降、設定不要）：transcript の一括永続化、i18n キャッシュ、ログレベルガード、マッチャーの事前コンパイル、設定の遅延書き込みと統一フラッシュ
5. **コマンド制御状態の上限**：クールダウン/レート制限/クォータの状態テーブルは上限 4096 件（超過時は最も古いものから削除）、超大規模グループ向けのデプロイでも調整不要

## メモリ診断

「実行するほどにメモリを多く消費する」問題を調査する際、疑わしい処理の前後にラベル付きのスナップショットを打つことで、同名のラベルが自動的に増分（RSS + tracemalloc 両指標）を計算します。

```python
from ErisPulse.runtime import log_snapshot, snapshot

class MyModule(BaseModule):
    async def on_load(self, event):
        snapshot("MyModule.load")            # dict（ラベルによる RSS delta 含む）を取得して返す

    async def on_unload(self, event):
        log_snapshot("MyModule.unload")      # 同じ口径で取得し TRACE レベルのログに記録
```

- `snapshot(label)` はマシンで読み取れる dict を返し、アサーションや報告に適しています。`log_snapshot(label)` は TRACE レベルのログに直接書き込み、一時的な調査に適しています。
- label は容量制限付きで、呼び出し回数に応じてメモリが漏れることはありません。`/metrics` エンドポイントのプロセス指標と併用することで、長期的な傾向を観察できます。
- モジュールのアンロード後に残る増加は、通常、所有権の欠如を示しています（[所有権システム](ownership.md)の `bind_owner` タスク項目を参照）。



### runtime 工具带

# runtimeツールベルト

> [!TIP]
> **このドキュメントを読むべきタイミング**: `ErisPulse.runtime` パッケージが提供する、直接 import できるランタイムツールを一括で把握したいとき。各機能の詳細な使い方は対応するトピックドキュメントに記載されており、本ページはクイックリファレンス索引 + トピックに属さない一部の機能の使い方説明です。

`ErisPulse.runtime` はフレームワークの集約エクスポート層です。各モジュールに散らばっているランタイムツールを単一のエントリーポイントに集約し、スクリプト、モジュール、アダプターのコードからは統一して `from ErisPulse.runtime import X` の形で利用できるため、深い階層のパスを覚える必要がありません。

## 機能クイックリファレンス

| カテゴリ | 名前 | 用途 | 詳細 |
|------|------|------|------|
| 所有権 | `bind_owner` | owner コンテキストをコールバック / スレッドエントリに紐付ける | [所有権システム](ownership.md) |
| 所有権 | `owner_scope` / `get_current_owner` | コードブロックレベルの所有権コンテキスト | [所有権システム](ownership.md) |
| 所有権 | `get_owner_tasks` / `cancel_owner_tasks` | 特定 owner のバックグラウンドタスクの照会 / キャンセル | [所有権システム](ownership.md) |
| バックグラウンドタスク | `spawn_background` / `spawn_later` / `spawn_thread` | バックグラウンドコルーチン / 遅延タスク / スレッドタスク | [ライフサイクル管理](lifecycle.md) |
| バックグラウンドタスク | `cancel_all_background_tasks` / `run_main_loop` | バックグラウンドタスクの集約とメインループ登録 | [ライフサイクル管理](lifecycle.md) |
| イベントコンテキスト | `get_current_trace_id` | 現在のトレース ID の取得 | [リンクトレーシング](interaction.md#リンクトレーシングtrace-id) |
| イベントコンテキスト | `get_send_receipts` | メッセージトランザクションの送信レシート台帳の取得 | [メッセージトランザクション](interaction.md#メッセージトランザクションmessage_tx) |
| イベントコンテキスト | `get_current_event_account` / `get_current_caller` / `get_handler_waits` | イベントアカウント / 呼び出し元 / 待機テーブルの読み取り | [インタラクションセッションシステム](interaction.md) |
| メモリ | `snapshot` / `log_snapshot` | label 付き RSS + tracemalloc スナップショット（増分を自動計算） | [メモリ診断](performance.md#メモリ診断) |
| メモリ | `get_rss_mb` / `get_traced_mb` | 現在のプロセスのメモリ使用量 | [メモリ診断](performance.md#メモリ診断) |
| 設定パース | `dict_to_dataclass` | dict → 型安全な dataclass インスタンス | 次のセクションを参照 |
| 設定パース | `dataclass_to_defaults_dict` / `dataclass_to_toml_with_comments` | dataclass → デフォルト値 dict / コメント付き TOML シリアライズ | [宣言的設定](../developer-guide/configuration.md) |
| トラブルシューティング | `explain_module` / `explain_event` / `explain_trace` | モジュール / イベント / メッセージチェーンの診断 | [起動時のトラブルシューティング](startup.md) と [イベント処理](../getting-started/event-handling.md) |
| トラブルシューティング | `format_diagnostic_block` / `log_diagnostic` / `extract_user_frame` | 例外診断ブロックの描画とユーザーフレームの抽出 | [起動フロー](startup.md) |
| 例外フォールバック | `setup_exception_handling` / `global_exception_handler` | グローバル例外ハンドラの登録 | [起動フロー](startup.md) |
| セキュリティ | `redact_secret` | ログ / レポート内の機密値のマスキング | [起動フロー](startup.md) |
| メトリクス | `metrics` / `MetricsRegistry` | ランタイムメトリクスレジストリ（`/metrics` エンドポイントのデータソース） | [デプロイガイド](../user-guide/deployment.md) |

## dict_to_dataclass：dict → 型安全オブジェクト

宣言的 dataclass 設定の「逆方向」——任意の dict（API レスポンス、webhook
payload、ユーザー入力）を宣言に従って型安全なインスタンスにパースし、手書きの
`data.get("x", default)` チェーンを置き換えます：

```python
from dataclasses import dataclass, field
from ErisPulse.runtime import dict_to_dataclass

@dataclass
class WebhookPayload:
    order_id: str
    amount: float = 0.0
    tags: list = field(default_factory=list)
    remark: str = ""

payload = dict_to_dataclass(WebhookPayload, {
    "order_id": "A-1024",
    "amount": "99.5",          # str → float 自動変換
    "unknown_key": "無視",      # 未宣言フィールドは自動的に無視
})
payload.amount                   # 99.5（float）
```

- 型変換（str → int/float など）、デフォルト値の補完、ネストされた dataclass の再帰的補完
- 環境変数によるオーバーライド：フィールドに `metadata={"env": "NAME"}` が指定されている場合、優先順位は 環境変数 > データ > デフォルト値
- 宣言的設定クラス（`ConfigClass` / `BaseConfig`）のホットリロードコールバック内部では、まさにこれによって dict → 設定オブジェクトの変換が行われています



====
技术标准
====


### 会话类型标准

# ErisPulse 会話タイプ標準

> [!TIP]
> **この記事を読む必要があるのはいつか**：プラットフォームのネイティブ会話（private/group/channel/guild/thread）を標準タイプにマッピングするアダプターで、またはモジュールで `Send.To()` にどのターゲットタイプを渡すべきか不明な場合、`event.reply()` の自動変換を理解したい場合に本文を参照してください。必要ない場合は飛ばしてください。

本文では、ErisPulse がサポートする会話タイプの標準を定義します。これには、受信イベントタイプと送信ターゲットタイプが含まれます。

## 1. 核心概念

### 1.1 受信タイプ && 送信タイプ

ErisPulse は2種類の会話タイプを区別します：

- **受信タイプ（Receive Type）**：イベントの `detail_type` フィールドに使用される
- **送信タイプ（Send Type）**：メッセージ送信時に `Send.To()` メソッドのターゲットタイプに使用される

### 1.2 タイプマッピング関係

```
受信タイプ (detail_type)     送信タイプ (Send.To)
─────────────────        ────────────────
private                 →        user
group                   →        group
channel                 →        channel
guild                   →        guild
thread                  →        thread
user                    →        user
```

**重要なポイント**：
- `private` は OB12 プライベートメッセージの受信タイプと `send_message.detail_type` です。`user` は ErisPulse `Send.To()` の便利なターゲット名です。プロトコルアダプターが OB12 バックエンドに送信する際には `private` に戻す必要があります。
- `group`、`channel`、`guild`、`thread` は受信と送信の両方で同じタイプです。
- **推奨経路**：`event.reply()` を直接使用してください。自動的にタイプ変換とターゲットの推定が行われ、手動で処理する必要はありません（`private` → `user` の自動変換はここで発生します）。
- **手動送信時**：送信タイプを直接渡してください（例：`Send.To("user", ...)`）。手動で `Send.To("private", ...)` を渡すと受信タイプが自動的に変換されますが、推奨されません（§6.1を参照）。

## 2. 標準会話タイプ

### 2.1 OneBot12 標準タイプ

#### private
- **受信タイプ**：`private`
- **送信タイプ**：`user`
- **説明**：1対1のプライベートメッセージ
- **IDフィールド**：`user_id`
- **対応プラットフォーム**：プライベートメッセージをサポートするすべてのプラットフォーム

#### group
- **受信タイプ**：`group`
- **送信タイプ**：`group`
- **説明**：グループチャットメッセージ。Telegram supergroup を含む、様々な形式のグループ
- **IDフィールド**：`group_id`
- **対応プラットフォーム**：グループチャットをサポートするすべてのプラットフォーム

#### channel
- **受信タイプ**：`channel`
- **送信タイプ**：`channel`
- **説明**：OneBot12 標準チャンネルメッセージ。所属する guild と channel の識別子を含む
- **イベントIDフィールド**：`guild_id`、`channel_id`、`user_id`
- **送信位置フィールド**：`guild_id`、`channel_id`
- **対応プラットフォーム**：対応するチャンネルモデルを持つプラットフォーム。標準フィールドが提供できない場合は、規格に従って対応するタイプの空値を保持する

### 2.2 ErisPulse 拡張タイプ

#### user
- **受信タイプ**：`user`（フレームワークが受け入れる拡張タイプ。OB12 プライベートイベントでは `private` を使用）
- **送信タイプ**：`user`（`Send.To()` の便利なターゲット名）
- **説明**：OneBot12 標準 detail_type ではない。OB12 プロトコル送信元は `private` に変換する
- **IDフィールド**：`user_id`

#### guild
- **受信タイプ**：`guild`
- **送信タイプ**：`guild`
- **説明**：サーバー/コミュニティメッセージ。通常は Discord Guild レベルのイベントに使用
- **IDフィールド**：`guild_id`
- **対応プラットフォーム**：Discord など

#### thread
- **受信タイプ**：`thread`
- **送信タイプ**：`thread`
- **説明**：トピック/サブチャンネルメッセージ。コミュニティ内のサブディスカッションエリアに使用
- **IDフィールド**：`thread_id`
- **対応プラットフォーム**：Discord Threads、Telegram Topics など

## 3. プラットフォームタイプマッピング

### 3.1 マッピング原則

アダプターは、プラットフォームのネイティブタイプを ErisPulse 標準タイプにマッピングする責任があります：

```
プラットフォームネイティブタイプ → ErisPulse 標準タイプ → 送信タイプ
```

### 3.2 一般的なプラットフォームマッピング例

#### Telegram
```
Telegram タイプ          ErisPulse 受信タイプ    送信タイプ
─────────────────      ────────────────       ───────────
private                private                 user
group                  group                   group
supergroup             group                   group  # group にマッピング
channel                channel                 channel
```

#### Discord
```
Discord タイプ          ErisPulse 受信タイプ    送信タイプ
─────────────────      ────────────────       ───────────
Direct Message         private                user
Text Channel           channel                channel
Guild                  guild                  guild
Thread                 thread                 thread
```

#### OneBot11
```
OneBot11 タイプ        ErisPulse 受信タイプ    送信タイプ
─────────────────      ────────────────       ───────────
private                private                user
group                  group                  group
discuss                group                  group  # group にマッピング
```

## 4. 自定义会话类型拡張

### 4.1 自定义会话类型の登録

アダプターは自定义会话类型を登録できます：

```python
from ErisPulse.Core.Event import register_custom_type

# 自定义会话类型の登録
register_custom_type(
    receive_type="my_custom_type",
    send_type="custom",
    id_field="custom_id",
    platform="MyPlatform"
)
```

### 4.2 自定义会话类型的使用

登録後、システムは自動的にそのタイプの変換と推定を処理します：

```python
# 自动推断
receive_type = infer_receive_type(event, platform="MyPlatform")
# 戻り値: "my_custom_type"

# 送信タイプへの変換
send_type = convert_to_send_type(receive_type, platform="MyPlatform")
# 戻り値: "custom"

# 対応するIDの取得
target_id = get_target_id(event, platform="MyPlatform")
# 戻り値: event["custom_id"]
```

### 4.3 自定义会话类型の解除登録

```python
from ErisPulse.Core.Event import unregister_custom_type

unregister_custom_type("my_custom_type", platform="MyPlatform")
```

## 5. 自动类型推断

イベントに明確な `detail_type` フィールドがない場合、システムは存在するIDフィールドに基づいて自動的にタイプを推定します：

> [!NOTE]
> **2.7.0+ の動作変更**：`detail_type` は**既知の会話タイプ**（標準または自定义）である場合にのみ直接採用されます。notice/request イベントの `detail_type`（例：`group_member_increase`、`friend_increase`）は**意味的なサブタイプ**であり、会話タイプではなく、IDフィールドに基づいて正しい会話タイプを推定します。

### 5.1 推定優先度

```
優先度（高い順）：
1. group_id     → group
2. channel_id   → channel
3. guild_id     → guild
4. thread_id    → thread
5. user_id      → private
```

### 5.2 使用例

```python
# イベントに group_id だけがある
event = {"group_id": "123", "user_id": "456"}
receive_type = infer_receive_type(event)
# 戻り値: "group"（group_id が優先される）

# イベントに user_id だけがある
event = {"user_id": "123"}
receive_type = infer_receive_type(event)
# 戻り値: "private"

# notice イベントの detail_type は意味的なサブタイプであり、2.7.0+ では ID フィールドから推定される
event = {"type": "notice", "detail_type": "group_member_increase", "group_id": "123"}
receive_type = infer_receive_type(event)
# 戻り値: "group"（"group_member_increase" ではなく）
```

## 6. API 使用例

### 6.1 メッセージ送信

```python
from ErisPulse import adapter

# ユーザーに送信
await adapter.myplatform.Send.To("user", "123").Text("Hello")

# グループに送信
await adapter.myplatform.Send.To("group", "456").Text("Hello")

# 自动変換 private → user：手動で受信タイプを渡すのは推奨されない書き方（互換性の問題がある可能性がある）
await adapter.myplatform.Send.To("private", "789").Text("Hello")
# 内部で自动変換される: Send.To("user", "789")
# 推奨方法：手動送信時は送信タイプ user を直接使用するか、event.reply() を使用して自动変換を行う（6.2を参照）
```

### 6.2 イベント返信

```python
from ErisPulse.Core.Event import Event

# Event.reply() は自动にタイプ変換を行う（推奨経路）
await event.reply("返信内容")
# 内部で正しい送信タイプが使用される（private → user の変換はここで自动に完了する）
```

### 6.3 コマンド処理

```python
from ErisPulse.Core.Event import command

@command(name="test")
async def handle_test(event):
    # システムが自动に会話タイプを処理する
    # group_id か user_id を手動で判断する必要はない
    await event.reply("コマンド実行成功")
```

## 7. 核心 API 参考

### 7.1 タイプ変換

```python
from ErisPulse.Core.Event import convert_to_send_type, convert_to_receive_type

# 受信タイプ → 送信タイプ
convert_to_send_type("private")  # → "user"
convert_to_send_type("group")    # → "group"

# 送信タイプ → 受信タイプ
convert_to_receive_type("user")   # → "private"
convert_to_receive_type("group")  # → "group"
```

### 7.2 IDフィールドの取得

```python
from ErisPulse.Core.Event import get_id_field, get_receive_type

get_id_field("group")    # → "group_id"
get_id_field("private")  # → "user_id"

get_receive_type("group_id")  # → "group"
get_receive_type("user_id")   # → "private"
```

### 7.3 送信情報の取得

```python
from ErisPulse.Core.Event import get_send_type_and_target_id

event = {"detail_type": "private", "user_id": "123"}
send_type, target_id = get_send_type_and_target_id(event)
# send_type = "user", target_id = "123"

# Send.To() に直接使用
await adapter.Send.To(send_type, target_id).Text("Hello")
```

### 7.4 ターゲットIDの取得

```python
from ErisPulse.Core.Event import get_target_id

event = {"detail_type": "group", "group_id": "456"}
get_target_id(event)  # → "456"
```

## 8. ユーティリティメソッド

```python
from ErisPulse.Core.Event import (
    is_standard_type,
    is_valid_send_type,
    get_standard_types,
    get_send_types,
    clear_custom_types,
)

is_standard_type("private")     # True
is_standard_type("custom_type") # False

is_valid_send_type("user")      # True
is_valid_send_type("invalid")   # False

get_standard_types()  # {"private", "group", "channel", "guild", "thread", "user"}
get_send_types()      # {"user", "group", "channel", "guild", "thread"}

clear_custom_types()                # 全ての自定义タイプをクリア
clear_custom_types(platform="discord")  # 指定プラットフォームの自定义タイプのみクリア
```

## 9. 最佳実践

### 7.1 アダプター開発者

1. **標準マッピングの使用**：可能な限り標準タイプにマッピングし、新タイプを作成しない
2. **正しい変換**：受信タイプと送信タイプのマッピング関係を正しく確保する
3. **元のデータの保持**：`{platform}_raw` に元のイベントタイプを保持する
4. **ドキュメントの説明**：アダプターのドキュメントにタイプマッピング関係を説明する

### 7.2 モジュール開発者

1. **ユーティリティメソッドの使用**：`get_send_type_and_target_id()` などのユーティリティメソッドを使用する
2. **ハードコードの回避**：`if group_id else "private"` のようなコードを書かない
3. **すべてのタイプを考慮する**：`private/group` だけでなく、すべての標準タイプをサポートする
4. **柔軟な設計**：直接フィールドにアクセスするのではなく、イベントラッパーのメソッドを使用する

### 7.3 タイプ推定

- **detail_type の優先使用**：明確なフィールドがある場合は、推定を行わない
- **推定の適切な使用**：明確なタイプがない場合にのみ使用する
- **優先度の理解**：推定の優先度を理解し、意図しない結果を避ける

## 10. 一般的な質問

### Q1: なぜ送信時に private は user に変換されるのか？

A: これは OneBot12 標準の要件です。`private` は受信時の概念であり、送信時には `user` を使用する方が意味的に適切です。

### Q2: どのように新しい会話タイプをサポートするのか？

A: `register_custom_type()` で自定义タイプを登録するか、`channel`、`guild` などの標準タイプを使用する。

### Q3: イベントに detail_type がない場合はどうすればいいのか？

A: システムは存在する ID フィールドに基づいて自動的に推定します。優先度は：group > channel > guild > thread > user。

### Q4: アダプターはどのように Telegram supergroup をマッピングするのか？

A: アダプターの変換ロジックで、`supergroup` を標準の `group` タイプにマッピングする。

### Q5: 電子メールなどの特殊なプラットフォームはどのように扱うのか？

A: 一般的でない、またはプラットフォーム固有のタイプについては、`{platform}_raw` と `{platform}_raw_type` を使用して元のデータを保持し、アダプターが独自に処理する。

## 11. 関連ドキュメント

**アダプター側（マッピングと変換）**：
- [イベント変換標準](event-conversion.md) - 完全なイベント変換規格
- [送信メソッド規格](send-method-spec.md) - Send クラスのメソッド命名とパラメータ規格
- [アダプター開発ガイド](../developer-guide/adapters/) - アダプター開発の完全ガイド

**モジュール側（手動でのタイプ変換を避けたい場合）**：
- `event.reply()` を使用すれば、タイプ変換とターゲットの推定が自動で行われます。詳しくは [Event ラッパークラスの詳細](../developer-guide/modules/event-wrapper.md) を参照してください。



### 事件转换标准

# 适配器标准化変換規格

> [!TIP]
> **このドキュメントを読むべきタイミング**：プラットフォームのネイティブイベントを OneBot12 標準イベントに変換する際に、必須フィールド、メッセージセグメント構造、拡張フィールドの命名規則（`{platform}_` プレフィックス）、会話タイプの推論を確認する際。必要ない場合は飛ばしてください。

## 1. 核心原則
1. 標準と拡張の分離：OneBot12 基準フィールドは規格に従い、ErisPulse 共有拡張とプラットフォーム拡張は OneBot12 標準としない。
2. 拡張の明確化：既存のプラットフォーム拡張は既に発表された名前を使用する。新規拡張は OneBot12 の `<prefix>.` 命名を推奨し、宣言要件は[標準化ガイド](standardization-guide.md#3-標準化作業プロセス新機能を標準に導入する方法)を参照。
3. データの完全性：元のイベントデータは `{platform}_raw` に深くコピーし、元のイベントタイプは `{platform}_raw_type` に保存。これらは ErisPulse の約束事。
4. 時間の統一：イベント時間は秒単位の Unix タイムスタンプで、小数精度を保持。プラットフォームのミリ秒時間は変換器で換算し、固定の10桁整数で切り捨てない。
5. プラットフォームの統一：ErisPulse のトップレベル `platform` は、アダプタが登録したプラットフォーム識別子と一致する。OB12 のロボットプラットフォーム識別子は `self.platform` に存在。

## 2. 標準フィールドの要件

### 2.1 基本フィールド
| フィールド | タイプ | 説明 |
|------|------|------|
| id | string | すべてのイベントに必須の一意の識別子、メッセージIDとは異なります |
| time | float64 | すべてのイベントに必須の Unix タイムスタンプ、単位は秒、小数を許容 |
| type | string | すべてのイベントに必須；`meta`、`message`、`notice`、`request` のいずれか |
| detail_type | string | すべてのイベントに必須の詳細タイプ；メッセージイベントのみ会話タイプとして解釈 |
| sub_type | string | すべてのイベントに必須のサブタイプ；細分化がない場合は空文字列 |
| self | object | OB12 のメタイベント以外に必須のロボット自身の識別子；メタイベントはその定義に従う |
| self.platform | string | self オブジェクト内のロボットプラットフォーム名 |
| self.user_id | string | self オブジェクト内のロボットユーザーID |
| platform | string | ErisPulse ルーティングに使用するトップレベル拡張フィールド、OB12 基本フィールドではない |

`BaseConverter.build_base_event()` は共通の骨格と空の `sub_type` を生成し、サブクラスは `type`、`detail_type` および具体的なイベントフィールドを埋める必要があります。これは完全なイベントの検証器ではありません。2.13 からデフォルトで時間は小数精度を保持し、元のイベントは深くコピーされます。

> **アカウント拡張の境界**：`self.account_id` は ErisPulse のアカウントルーティング拡張であり、OB12 のメタイベント以外の `self.user_id` フィールドを置き換えるものではありません。プラットフォームがユーザー識別子を提供していない場合は空文字列を保持し、§6.6 に従ってアカウントルーティング情報を提供します。

**detail_type の規格**：
- OB12 標準メッセージタイプは `private`、`group`、`channel`。
- `user`、`guild`、`thread` は ErisPulse が受け入れる拡張タイプであり、OB12 標準メッセージタイプではありません。
- notice / request はそれぞれのイベントの意味論的タイプを使用し、会話タイプを一律に埋めることはできません。詳細は §9 と[会話タイプ標準](session-types.md)を参照。

### 2.2 メッセージイベントフィールド
| フィールド | タイプ | 説明 |
|------|------|------|
| message_id | string | メッセージID（OneBot12 基準必須フィールド、アダプタはイベントのトップレベルで生成する必要があります） |
| message | array | メッセージセグメントの配列 |
| alt_message | string | メッセージセグメントの代替テキスト |
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |

### 2.3 通知イベントフィールド
| フィールド | タイプ | 説明 |
|------|------|------|
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |
| operator_id | string | 操作者のID（オプション） |

### 2.4 要求イベントフィールド

以下は ErisPulse Request DSL が使用する拡張契約です。OB12 は `request` 基本タイプを定義していますが、一般的な友達/グループの要求動作を規定していません。

| フィールド | タイプ | 説明 |
|------|------|------|
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |
| comment | string | 要求の付言（オプション） |
| request_id | string | 要求識別子（**強く推奨**、同意/拒否操作に使用） |

**`request_id` フィールドの説明**：
- `request_id` は要求イベントの唯一の操作識別子であり、`Request` DSL を通じて同意/拒否操作に使用されます。
- アダプタは要求イベントを変換する際に、プラットフォームのネイティブの要求識別子をこのフィールドにマッピングする必要があります。
- プラットフォームに要求IDがない場合、アダプタは一意の識別子（例えば、タイムスタンプとユーザーIDのハッシュ）を生成する必要があります。
- `request_id` が欠落している場合、`event.approve()` / `event.reject()` は `ValueError` をスローします。

## 3. イベント形式の例

### 3.1 メッセージイベント (message)
```json
{
  "id": "1234567890",
  "time": 1752241223,
  "type": "message",
  "detail_type": "group",
  "sub_type": "",
  "message_id": "message_123",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "message": [
    {
      "type": "text",
      "data": {
        "text": "抽奖 超级大奖"
      }
    }
  ],
  "alt_message": "抽奖 超级大奖",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  }
}
```

### 3.2 通知イベント (notice)
```json
{
  "id": "1234567891",
  "time": 1752241224,
  "type": "notice",
  "detail_type": "group_member_increase",
  "sub_type": "",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "operator_id": "",
  "yunhu_raw": {},
  "yunhu_raw_type": "bot.followed"
}
```

### 3.3 要求イベント (request)
```json
{
  "id": "1234567892",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "sub_type": "",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "请加好友",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. メッセージセグメント標準

### 4.1 標準メッセージセグメント

標準メッセージセグメントには**プラットフォームプレフィックスは必要ありません**。

| タイプ | 説明 | data フィールド |
|------|------|----------|
| `text` | 純テキスト | `text: str` |
| `image` | 画像 | `file_id: str` |
| `voice` | 音声（`audio` とは異なる、即座に録音された音声） | `file_id: str` |
| `audio` | 音楽ファイル（`voice` とは異なる、直接再生可能な音楽） | `file_id: str` |
| `video` | 動画 | `file_id: str` |
| `file` | ファイル | `file_id: str` |
| `mention` | @ユーザー | `user_id: str` |
| `mention_all` | @全員 | `data: {}`、data オブジェクトは省略しない |
| `reply` | 回答 | `message_id: str`, `user_id: str`（送信時に user_id を省略可能） |
| `location` | 位置情報 | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face`（`id: str`）と `keyboard`（`rows: list[list[button]]`、§4.1.1 参照）は ErisPulse 共有拡張セグメントであり、OneBot12 基準メッセージセグメントではありません。既存のセグメント名は変更しません。

> **便利なインターフェースはプロトコルフィールドではない**：`file`（URL / 本地パス / bytes）、`url`、`filename`、`mention.data.user_name` は ErisPulse またはプラットフォーム拡張です。`BaseConverter.image(file)` は現在 `data.file` を直接転送する形で生成し、OneBot12 メディアリソースを自動登録しません。OneBot12 メディアセグメントを出力する場合は `file_id` を使用し、その解析性はアダプタのファイル操作によって保証されます。フレームワークには統一されたデフォルトファイルリソースバックエンド（`sdk.file`、`ep:` プレフィックス file_id）が既に内蔵されており、[API動作標準 §3.5](api-action-spec.md#35-ファイルリソース操作)を参照してください。

**メディアセグメント `file` フィールド形式**（送信方向、`image` / `audio` / `video` / `file` に共通）：

| 形態 | 例 | アダプタの要件 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **必須** |
| 本地ファイルパス | `/tmp/a.png`、`C:\tmp\a.png` | **必須** |
| 二進データ | `bytes` | **必須** |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`、`data:image/png;base64,...` | **推奨** |

> 完全なメディア送信プロトコル（形態判定順序、ファイル名推論、能力降格の段階）は
> [送信方法規格 §2.1](send-method-spec.md#21-メディアメッセージ送信プロトコルimage--voice--video--file)を参照してください。

**フィールドの方向意味**：

- `file`：**送信方向**のコンテンツソース（上記の形態）；**受信方向**はアダプタが取得可能な形態（通常はダウンロード可能な URL、または `get_file` 類のアクションが利用可能なリソース識別子）をアダプタが記入する
- `url`：受信方向のプラットフォームのリンク（アダプタが可能な限り記入し、モジュールが直接利用できるようにする）；送信方向は記入不要
- `filename`：`file` セグメントのファイル名（送信方向はオプション、欠落時はアダプタが
  [送信方法規格 §2.1.3](send-method-spec.md) の推論順序に従って生成する；受信方向は**記入する**プラットフォームの元のファイル名）

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 keyboard ボタン/インラインキーボードセグメント（クロスプラットフォーム共通）

複数のプラットフォーム（Telegram / 云湖 / QQBot / Kook / Discord 等）に同様の機能があり、**ErisPulse クロスプラットフォーム共有拡張**として、既存の `keyboard` セグメント名を使用し、OneBot12 基準には含まれません。アダプタはこのセグメントをプラットフォームのネイティブ構造に変換する必要があります。プラットフォームのネイティブ拡張セグメント（例: `telegram_inline_keyboard`）はそのまま透過的に保持します。

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "选项A", "type": "callback", "data": "vote:A"},
        {"label": "官网",   "type": "link",     "data": "https://example.com"}
      ]
    ]
  }
}
```

**フィールドの説明**：

| フィールド | タイプ | 必須 | 説明 |
|------|------|------|------|
| `rows` | 2次元配列 | 是 | 各サブ配列が1行のボタン |
| `rows[][].label` | str | 是 | ボタンの表示テキスト |
| `rows[][].type` | str | 是 | `callback`（クリックでデータを返す）/ `link`（URLにジャンプ） |
| `rows[][].data` | str | 是 | コールバックデータ（type=callback）またはジャンプ先アドレス（type=link） |
| `rows[][].*` | Any | 否 | プラットフォーム固有のオプションフィールド（例: `web_app`、`menus`）、アダプタが機能に応じてマッピングするか無視する |

**アダプタの変換参考**（完全なマッピングとインタラクティブイベントの標準は[クロスプラットフォームインタラクティブコンポーネント標準](standardization-guide.md)を参照）：

| プラットフォーム | 標準セグメント → プラットフォームネイティブ |
|------|------------------|
| Telegram | `inline_keyboard`：`[{text, callback_data \| url}]` |
| 云湖 | `buttons`：`[{label, action_type: 2=コールバック \| 1=ジャンプ, ...}]` |
| QQBot | `keyboard.content.rows`：`[{label, type: 2=コールバック \| 0=ジャンプ, data}]`（markdown形式のメッセージが必要） |
| Kook | カードの action-group モジュール |
| Discord | components：`action_row` + `buttons`（custom_id/url） |

### 4.2 プラットフォーム拡張メッセージセグメント

プラットフォーム固有のメッセージセグメントにはプラットフォームプレフィックスを追加する必要があります：

```json
// 云湖 - フォーム
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "报名表"}}

// Telegram - ステッカー
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**拡張メッセージセグメントの要件**：
1. **data 内部のフィールドはプレフィックスを追加しない**：`{"type": "yunhu_form", "data": {"form_id": "..."}}` ではなく `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **降格のための代替案を提供する**：モジュールが拡張メッセージセグメントを認識できない場合、`alt_message` にテキスト代替を提供する
3. **ドキュメントの完全性**：各拡張メッセージセグメントは、`type`、`data` の構造と使用場面をアダプタのドキュメントで説明する必要がある

## 5. 未知イベントの処理

識別できない、かつマッピングできない元のイベントは、診断を記録して `None` を返すことができます。`type="unknown"` を追加してはいけません。拡張通知を報告したい場合は、`type="notice"` を使用し、`detail_type` に拡張の意味を宣言し、必要なフィールドを保持する必要があります：

```json
{
  "id": "1234567893",
  "time": 1752241223.125,
  "type": "notice",
  "detail_type": "yunhu.unrecognized_event",
  "sub_type": "",
  "platform": "yunhu",
  "self": {"platform": "yunhu", "user_id": "bot_123"},
  "yunhu_raw": {"type": "special_event"},
  "yunhu_raw_type": "special_event"
}
```

この拡張通知の名前は例示であり、アダプタが宣言・実装する必要があります。フレームワークは自動生成しません。

---

## 6. 拡張命名規則

OneBot12 は拡張名に `<prefix>.` プレフィックスを使用することを推奨します。プレフィックスの形式は `[_a-z]+` ですが、すべての拡張にプレフィックスを付ける必要はありません。ErisPulse が既に発表した `{platform}_` フィールドとメッセージセグメントは、既存の名前で消費し、機械的に名前を変更しないでください。新規拡張はドット命名を推奨し、名前、バージョン、互換範囲はアダプタで公開する必要があります。

ドットは完全なキー名を表し、`event.get("telegram.topic_id")` はネストされた属性アクセスではなく、完全なキー名を表します。標準セグメントに追加のパラメータを追加するのと、新しい拡張セグメントを定義するのは異なる状況です。前者はパラメータにプレフィックスを付けることを推奨し、後者の `data` フィールドは独自に命名できますが、トップレベルのパラメータ名 `type` を使用してはいけません。

### 6.1 フィールド命名

**既存のフィールドの約束事**：`{platform}_{field_name}`

```
プラットフォームプレフィックス    フィールド名            完全なフィールド名
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**要件**：
- `platform` はアダプタ登録時のプラットフォーム名と完全に一致する必要があります（大文字小文字区別）
- `field_name` は `snake_case` で命名
- `__` で始まる名前は禁止（Python で予約）
- 標準フィールド（`type`、`time`、`message` など）と同名の名前は禁止

### 6.2 メッセージセグメントタイプ命名

**既存のメッセージセグメントの約束事**：`{platform}_{segment_type}`；新規拡張セグメントは `<prefix>.<segment_type>` を推奨。

標準メッセージセグメントタイプ（`text`、`image`、`audio`、`video`、`mention`、`reply` など）は**プラットフォームプレフィックスを追加してはいけません**。プラットフォーム固有のメッセージセグメントタイプのみにプレフィックスを追加する必要があります。

### 6.3 元のデータフィールド命名

以下のフィールド名は**予約フィールド**であり、すべてのアダプタは遵守しなければなりません：

| 予約フィールド | タイプ | 説明 |
|---------|------|------|
| `{platform}_raw` | `any` | プラットフォームの元のイベントデータの完全なコピー |
| `{platform}_raw_type` | `string` | プラットフォームの元のイベントタイプの識別子 |

**要件**：
- `{platform}_raw` は元のデータの深くコピーで、参照ではなく
- `{platform}_raw_type` は文字列で、プラットフォームが数値型を使用している場合も文字列に変換する
- これら2つのフィールドはすべてのイベントに**存在しなければならない**（取得できない場合は `null` と空文字列 `""`）

### 6.4 プラットフォーム固有フィールドの例

```json
{
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  },
  "yunhu_form": {
    "form_id": "123456"
  },
  "telegram_sticker": {
    "file_id": "CAACAgIAAxkBAA..."
  }
}
```

### 6.5 嵌套拡張フィールド

拡張フィールドは単純な値でも、ネストされたオブジェクトでも構いません：

```json
{
  "telegram_chat": {
    "id": 123456,
    "type": "supergroup",
    "title": "My Group"
  },
  "telegram_forward_from": {
    "user_id": "789",
    "user_name": "ForwardUser"
  }
}
```

**ネストされたフィールドの要件**：
- トップレベルのキーにはプラットフォームプレフィックスを付ける
- ネストされた内部のフィールドには**プラットフォームプレフィックスを追加しない**
- ネストの深さは3層以下を推奨

### 6.6 `self` フィールドの拡張

`self` オブジェクトの標準の必須フィールド（`platform`、`user_id`）は§2.1を参照。以下はErisPulseが拡張したオプションフィールドです：

| フィールド | タイプ | 説明 |
|------|------|------|
| `self.user_name` | `string` | ロボットのニックネーム |
| `self.avatar` | `string` | ロボットのアバターURL |
| `self.account_id` | `string` | **限定拡張キー（アカウント名代用）**：動的に注入されたアカウントがロボットの `user_id` を取得する前に、アカウント名/アカウント識別子で代用して代入し、イベントの所属を保証する。`self.user_id` が利用可能になったら、優先的に代入する必要がある。フレームワークは `account_id or user_id` の口径で両方を互換的に扱う。アカウント名代用時は `reply()` がアカウント名マッチングにより正しいアカウントにルーティングされる。入力スコープ/アイデンティティ Bot 級判定は `self.user_id` をキーとする（欠落した場合は `self.account_id` に降格）、`account_id` は入力 Bot 級バインディングには使用しない |

> **実行時の境界：イベントは常に `self.user_id` を保持しなければならない（バインディングが確立していない間も）**。接続層がバインディングテーブルを埋め戻し、connect meta が到着する前にイベントを受け取った場合、同様に既知の識別子を注入する。ロボットの `user_id` がまだ取得されていない場合は、アカウント名で `self.account_id` を代用して代入する（フレームワークは `account_id or user_id` の口径で解析し、アカウント名はアカウント名マッチングルーティングで正しいアカウントに戻る）。取得済みの場合は、優先的に `self.user_id` を代入する。フレームワークはイベントのどの段階でも「このイベントはどのアカウントから来たのか」を判断できる必要がある。欠落した場合の結果は確定的である：`event.reply()` はアカウントを注入せず、アカウントが指定されていない送信は最初の有効なアカウントに降格し、複数アカウントのアダプタでは「デフォルトアカウントから発信された」と表現される。

> **Bot 状態の追跡**：アダプタは `type: "meta"` イベントを送信してフレームワークに Bot の接続状態を通知する。サポートされる `detail_type`：`connect`（オンライン）、`heartbeat`（ハートビート）、`disconnect`（オフライン）。システムは自動的に `self` フィールドの Bot 元情報を抽出して状態を追跡する。また、通常のイベントの `self` フィールドも自動的に Bot を発見する。[アダプタシステム API - Bot 状態管理](../api-reference/adapter-system.md)を参照。

---

## 7. 会話タイプの拡張

OneBot12 標準メッセージタイプと ErisPulse 拡張タイプは別々に識別する必要があります：

| タイプ | 所属 | 説明 |
|------|------|------|
| `private` | OneBot12 | 1対1のプライベートチャット、`user_id` を含む |
| `group` | OneBot12 | グループチャット、`group_id`、`user_id` を含む |
| `channel` | OneBot12 | チャンネルメッセージ、`guild_id`、`channel_id`、`user_id` を含む |
| `user` | ErisPulse 拡張 | SDK プライベート送信のターゲット名、拡張受信タイプとしても受け入れる |
| `guild` | ErisPulse 拡張 | サーバー/コミュニティ会話、OB12 チャンネルメッセージの `guild_id` とは異なる |
| `thread` | ErisPulse 拡張 | トピック/サブチャンネル会話 |

**アダプタ独自のタイプ拡張**：

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# アダプタ起動時に登録
register_custom_type(
    receive_type="email",      # 受信イベントの detail_type
    send_type="email",         # 送信時のターゲットタイプ
    id_field="email_id",       # 対応するIDフィールド名
    platform="email"           # プラットフォーム識別子
)
```

**独自タイプの要件**：
- アダプタの `start()` 時に登録し、`shutdown()` 時に登録解除する
- `receive_type` は標準タイプと重複しないようにする
- `id_field` は `{ターゲット}_id` の命名規則に従う

> 完全な会話タイプの定義とマッピング関係は[会話タイプ標準](session-types.md)を参照。

---

## 8. モジュール開発者ガイド

### 8.1 拡張フィールドのアクセス

```python
from ErisPulse.Core.Event import message

@message()
async def handle_message(event):
    # 標準フィールドのアクセス
    text = event.get_text()
    user_id = event.get_user_id()

    # プラットフォーム拡張フィールドのアクセス - 方法1: 直接 get
    yunhu_command = event.get("yunhu_command")

    # プラットフォーム拡張フィールドのアクセス - 方法2: ポイントアクセス（Eventラッパークラス）
    # event.yunhu_command

    # 元のデータのアクセス
    raw_data = event.get("yunhu_raw")
    raw_type = event.get_raw_type()

    # プラットフォームの判断
    platform = event.get_platform()
    if platform == "yunhu":
        pass
    elif platform == "telegram":
        pass
```

### 8.2 拡張メッセージセグメントの処理

```python
@message()
async def handle_message(event):
    message_segments = event.get("message", [])

    for segment in message_segments:
        seg_type = segment.get("type")
        seg_data = segment.get("data", {})

        if seg_type == "text":
            text = seg_data["text"]
        elif seg_type.startswith("yunhu_"):
            if seg_type == "yunhu_form":
                form_id = seg_data["form_id"]
        elif seg_type.startswith("telegram_"):
            if seg_type == "telegram_sticker":
                file_id = seg_data["file_id"]
```

### 8.3 最善の実践

1. **標準フィールドの優先使用**：拡張フィールドが必ず存在すると仮定しない
2. **プラットフォームの判断**：`event.get_platform()` でプラットフォームを判断し、拡張フィールドの存在で推定しない
3. **優雅な降格**：拡張メッセージセグメントを処理できない場合は、`alt_message` をバックアップとして使用
4. **プレフィックスのハードコーディングを避ける**：`platform` 変数を使って動的に結合する

```python
# ✅ 推奨
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ 推奨しない
raw_data = event.get("yunhu_raw")
```

### 8.4 要求イベントの処理

モジュール開発者は `event.approve()` と `event.reject()` を使用して要求イベントを処理できます：

```python
from ErisPulse.Core.Event import request

# フレンドリクエスト：自動承認
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # 承認リクエスト
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"已同意 {user_name} 的好友请求")
    else:
        print(f"同意好友请求失败: {result.get('message')}")

# グループ招待：条件に応じて決定
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # 拒否リクエスト
    result = await event.reject(comment="暂不加入新群")
```

**アダプタを通じた直接操作**（イベントハンドラーコンテキスト外の場面に適する）：

```python
from ErisPulse import adapter

# request_id で直接操作
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# 指定した Bot アカウントで操作
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# メッセージ付き
await adapter.myplatform.Request("req_abc123").accept(comment="欢迎")
```

---

## 9. notice / request イベントの会話タイプ推論

### 9.1 問題の背景

notice イベントと request イベントの `detail_type` は**意味論的サブタイプ**（例: `group_member_increase`、`friend_increase`）であり、会話タイプ（例: `group`、`private`）ではありません。

```
type        detail_type                  含意            会話タイプ
────        ───────────                  ────            ────────
message     group                        群聊消息         group（detail_type が会話タイプ）
message     private                      私聊消息         private（detail_type が会話タイプ）
notice      group_member_increase        群成员增加       group（group_id から推論）
notice      friend_increase              好友增加         private（user_id から推論）
request     friend                       好友请求         private（user_id から推論）
request     group                        群请求           group（detail_type が会話タイプ）
```

### 9.2 推論ルール

`infer_receive_type()` の推論順序：

1. `detail_type` が既知の会話タイプ（`private`/`group`/`channel`/`guild`/`thread`/`user`）であれば、そのまま使用
2. `detail_type` が独自会話タイプであれば、そのまま使用
3. それ以外（notice/request の意味サブタイプ）、ID フィールドに基づいて推論：
   - `group_id` があれば → `"group"`
   - `channel_id` があれば → `"channel"`
   - `guild_id` があれば → `"guild"`
   - `thread_id` があれば → `"thread"`
   - `user_id` があれば → `"private"`

### 9.3 `event.reply()` のターゲット推論

notice/request イベントにおける `event.reply()` の送信ターゲットは会話タイプの推論によって決定されます：

- 群通知イベント（`group_id` を含む）→ グループに返信
- 好友通知イベント（`user_id` のみを含む）→ ユーザーのプライベートチャットに返信

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() はグループ（group/group_789）に送信される
    await event.reply("欢迎入群！")

    # 管理者に通知したい場合（プライベートチャット）、明示的にターゲットを指定：
    await adapter.Send.To("user", "admin_id").Text(f"新成员 {user_id} 加入了 {group_id}")
```

### 9.4 アダプタ開発の提案

notice/request イベントに正しい ID フィールドを含めるようにしてください：

| detail_type | 必須の ID フィールド | 推論される会話タイプ |
|-------------|-------------------|---------------|
| `group_member_increase` | `group_id` + `user_id` | `group` |
| `group_member_decrease` | `group_id` + `user_id` | `group` |
| `friend_increase` | `user_id` | `private` |
| `friend_decrease` | `user_id` | `private` |
| `friend`（リクエスト） | `user_id` | `private` |
| `group`（リクエスト） | `group_id` | `group` |

---

## 10. 関連ドキュメント

**変換器を実装する際に併せて参照**：
- [会話タイプ標準](session-types.md) - 会話タイプの定義とマッピング関係
- [APIレスポンス標準](api-response.md) - アダプタ API レスポンス形式の標準

**同一アダプタの送信側**：
- [送信方法規格](send-method-spec.md) - Send クラスのメソッド命名、パラメータ規格、および逆変換要件
- [API動作標準](api-action-spec.md) - OneBot12 標準 API 動作の統一インターフェース

**各プラットフォームの既知の拡張イベントとメッセージセグメントを確認する**：
- [各プラットフォームの特徴ドキュメント](../platform-guide/README.md) - 各プラットフォームの特徴や既知の拡張イベント、メッセージセグメントなどを確認できます。



### API 响应标准

# ErisPulse アダプターの標準化された返却値仕様

> [!TIP]
> **この記事を読むタイミング**：アダプター内で `call_api` / Send / Request の返り値を実装する際に、返却値の構造と返却コードが ErisPulse の標準に準拠しているか確認する必要がある場合、または特定の `retcode` の意味を確認したい場合に、本記事を参照してください。必要がない場合は飛ばしてください。

## 1. 説明  
なぜこの規格があるのでしょうか？

各プラットフォームの送信インターフェースが一貫性とOneBot12との互換性を確保するため、ErisPulseアダプターはAPIレスポンス形式においてOneBot12が定義するメッセージ送信返却構造の標準を採用しています。

ただしErisPulseのプロトコルにはいくつかの特殊な定義があります:
- 1. 基本フィールドにおいて、message_idは必須ですが、OneBot12の標準にはこのフィールドはありません。
- 2. 返却内容には、{platform_name}_raw フィールドを追加する必要があります。このフィールドには、元のレスポンスデータを格納します。

## 2. 基礎レスポンス構造
すべてのアクションレスポンスには、以下の基本フィールドを含める必要があります。

| フィールド名 | データ型 | 必須 | 説明 |
|-------|---------|------|------|
| status | string | はい | 実行ステータス。"ok"または"failed"のいずれかに設定する必要があります |
| retcode | int64 | はい | 戻り値コード。OneBot12の戻り値コード規則に従います |
| data | any | はい | レスポンスデータ。成功時はリクエスト結果を含み、失敗時はnull |
| message_id | string | はい | メッセージID。メッセージを識別するためのもので、存在しない場合は空文字列 |
| message | string | はい | エラーメッセージ。成功時は空文字列 |
| {platform_name}_raw | any | いいえ | 元のレスポンスデータ |

オプションフィールド：
| フィールド名 | データ型 | 必須 | 説明 |
|-------|---------|------|------|
| echo | string | いいえ | リクエストにechoフィールドが含まれている場合、その値をそのまま返します |

## 3. 完全なフィールド仕様

### 3.1 一般的なフィールド

#### 成功時のレスポンス例
```json
{
    "status": "ok",
    "retcode": 0,
    "data": {
        "message_id": "1234",
        "time": 1632847927.599013
    },
    "message_id": "1234",
    "message": "",
    "echo": "1234",
    "telegram_raw": {...}
}
```

#### 失敗時のレスポンス例
```json
{
    "status": "failed",
    "retcode": 10003,
    "data": null,
    "message_id": "",
    "message": "必要なパラメータが不足しています: user_id",
    "echo": "1234",
    "telegram_raw": {...}
}
```

### 3.2 戻り値コードの仕様

#### 0 成功（OK）
- 0: 成功（OK）

#### 1xxxx 動作リクエストエラー（Request Error）
| エラーコード | エラー名 | 説明 |
|-------|-------|------|
| 10001 | Bad Request | 無効な動作リクエスト |
| 10002 | Unsupported Action | 対応していない動作リクエスト |
| 10003 | Bad Param | 無効な動作リクエストパラメータ |
| 10004 | Unsupported Param | 対応していない動作リクエストパラメータ |
| 10005 | Unsupported Segment | 対応していないメッセージセグメントの種類 |
| 10006 | Bad Segment Data | 無効なメッセージセグメントパラメータ |
| 10007 | Unsupported Segment Data | 対応していないメッセージセグメントパラメータ |
| 10101 | Who Am I | ロボットアカウントが指定されていません |
| 10102 | Unknown Self | 知らないロボットアカウント |

#### 2xxxx 動作ハンドラーエラー（Handler Error）
| エラーコード | エラー名 | 説明 |
|-------|-------|------|
| 20001 | Bad Handler | 動作ハンドラーの実装エラー |
| 20002 | Internal Handler Error | 動作ハンドラーが実行中に例外をスローしました |

#### 3xxxx 動作実行エラー（Execution Error）
| エラーコード範囲 | エラー種別 | 説明 |
|-----------|---------|------|
| 31xxx | Database Error | データベースエラー |
| 32xxx | Filesystem Error | ファイルシステムエラー |
| 33xxx | Network Error | ネットワークエラー |
| 34xxx | Platform Error | ロボットプラットフォームエラー |
| 35xxx | Logic Error | 動作ロジックエラー |
| 36xxx | I Am Tired | 実装が作業を中止することを決定しました |

#### 保留エラーセグメント
- 4xxxx、5xxxx: 保留セグメント、使用しないでください
- 6xxxx～9xxxx: 他のエラーセグメント、実装が独自に使用するためのものです

## 4. 実装要件
1. すべてのレスポンスは、status、retcode、data、message フィールドを含む必要があります。
2. リクエストに非空の echo フィールドが含まれている場合、レスポンスには同じ値の echo フィールドが含まれている必要があります。
3. 戻り値コードは OneBot12 規格に厳密に従う必要があります。
4. エラーメッセージ(message)は人間に読みやすい説明である必要があります。

### 4.1 レスポンス構築ヘルパー：`make_response` / `make_error`

アダプタは、`BaseAdapter` 上の 2 つのヘルパーを使用して標準レスポンスを一貫して構築します。dict を手動で記述する必要はありません。

```python
# 成功（send / call_api / _do_accept など、すべての標準レスポンスを返す位置）
return self.make_response(
    data=result,                    # レスポンスデータ
    message_id=result.get("message_id", ""),
    raw=result,                     # プラットフォームの元のレスポンス → 自動的に {platform}_raw フィールドに追加
)

# 失敗（status は固定で "failed"）
return self.make_error(
    retcode=34100,                  # デフォルトは 34600（SDK Failure）；プラットフォームエラーは独自の 34xxx を渡す
    message="プラットフォームのリスク管理が拒否しました",
    raw=response,
)
```

| ヘルパー | シグネチャ | 意味 |
|------|------|------|
| `make_response` | `(*, status="ok", retcode=0, data=None, message_id="", message="", raw=None)` | 標準構造に従ってレスポンスを構築します。`raw` が `None` でない場合、自動的に `{platform}_raw` キーを追加します（プラットフォーム名は `self._platform` から取得） |
| `make_error` | `(retcode=34600, message="", raw=None)` | `make_response(status="failed", ...)` のショートカットです |

> 手動で等価な dict を記述することも合法です（構造が一致していれば）。ヘルパーの価値は、`{platform}_raw` のプラットフォーム名の自動連結と、フィールドの漏れがないことです。

## 5. 拡張仕様

ErisPulse は OneBot12 標準の返却構造に以下の拡張を行っています。

### 5.1 `message_id` 必須フィールド

OneBot12 標準では `message_id` は `data` オブジェクト内にあり、必須ではありません。ErisPulse ではこれをトップレベルの**必須**フィールドに昇格しています：

- `message_id` を取得できない場合は空文字列 `""` に設定する
- `message_id` が常に存在することを保証し、モジュールは null チェックを行う必要がない

> **両側を区別すること**：本節のトップレベル昇格は**アクション応答**（出力）にのみ適用されます。入力 message **イベント**の `message_id` は OneBot12 基準のトップレベル必須フィールドです。詳細は[イベント変換標準](event-conversion.md)を参照してください。

### 5.2 `{platform}_raw` 原始応答フィールド

返却値には、プラットフォームの原始応答データの完全なコピーを格納する `{platform}_raw` フィールドを含める必要があります：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": {"message_id": "1234", "time": 1632847927},
    "message_id": "1234",
    "message": "",
    "telegram_raw": {
        "ok": true,
        "result": {"message_id": 1234, "date": 1632847927, ...}
    }
}
```

**要件**：
- `{platform}_raw` は原始応答の深コピーであり、参照ではない
- `platform` はアダプタ登録時のプラットフォーム名と完全一致（大文字小文字を区別）
- 原始応答のエラーメッセージも保持し、デバッグに利用できるようにする

### 5.3 フレームワーク拡張返却コード（34xxx プラットフォームエラーセグメントの下3桁カスタム）

OneBot12 規格では、実装者が `3xxxx` の下3桁をカスタムに使用できます。`34xxx` の意味は **Platform Error**（ロボットプラットフォームエラー、例えばプラットフォーム制限により失敗した場合）です。`34xxx` 内部では、役割に応じて以下の層に分けて使用します：

| 下3桁セグメント | 所属 | 用途 |
|---------|------|------|
| `340xx` | アダプタ実装 | リクエスト操作族（Request Not Found / Already Handled / Not Supported / Permission Denied、request-action-spec §7 参照） |
| `341xx`～`345xx` | アダプタ実装 | プラットフォーム側の権限 / リスク管理 / アカウント制限等のエラー（実装者が下3桁を独自に定義し、原始エラーは `{platform}_raw` に格納） |
| `346xx` | **ErisPulse フレームワーク（予約済み）** | フレームワーク自身によるブロックと一般的な失敗、アダプタ/モジュールは使用しない |
| `347xx`～`349xx` | アダプタ実装 | その他のプラットフォーム実行エラー |

ErisPulse フレームワークで現在使用している `346xx` エラーコードは以下の通りです：

| エラーコード | エラーネーム | 説明 |
|-------|-------|------|
| 34600 | SDK Failure | フレームワークの一般的な失敗（`make_error()` のデフォルト返却コード） |
| 34601 | Action Denied | 出力アクションがスコープ `scope.actions` により禁止されているため、呼び出しは行われず、直接この応答を返す |

> **役割の区別**：`34601` は**フレームワークが呼び出し前にブロック**した場合（モジュールはそもそもアクションを発行する資格がない）です。一方、`34004` / `34xxx` プラットフォームコードは**アクションは発行されたがプラットフォームが拒否**した場合（Bot に権限がない、リスク管理対象など）です。モジュールが権限問題を判断する際には、この2つを同時にチェックする必要があります：まず `34601`（モジュール自身が scope で禁止されているか）、次に `34xxx`（プラットフォーム側の制限）を確認します。

返却構造は §2 の標準失敗応答に準拠します：

```json
{
    "status": "failed",
    "retcode": 34601,
    "data": null,
    "message_id": "",
    "message": "action 'send' denied by scope.actions"
}
```

### 5.4 アダプタ実装チェックリスト

- [ ] `status`, `retcode`, `data`, `message_id`, `message` フィールドを含む
- [ ] 返却コードは OneBot12 規格に準拠する（§3.2 参照）
- [ ] `message_id` が常に存在する（取得できない場合は空文字列）
- [ ] `{platform}_raw` にプラットフォームの原始応答データを含む

## 6. 注意事項
- 3xxxxエラーコードについては、下位3桁は実装側で独自に定義可能
- 予約エラーセグメント（4xxxx、5xxxx）の使用を避けること
- **`34600` / `34601` は ErisPulse フレームワークが予約するコード**（§5.3参照）であり、アダプタ/モジュールは使用しないこと
- エラーメッセージは簡潔かつ明瞭にし、デバッグに役立つようにすること

---

## 次のステップ

- **各DSLの戻り値に対応する照会**：[APIアクション標準](api-action-spec.md)（標準アクションのdataフィールド）、[リクエスト操作規格](request-action-spec.md)（リクエスト操作の34001-34004拡張）、[送信メソッド規格](send-method-spec.md)（送信失敗時の降格意味）
- **権限関連の失敗のトラブルシューティング**：まず`34601`（モジュールがscopeによって禁止されている、フレームワークが呼び出し前にブロックする、§5.3を参照）、次に`34xxx`（アクションは発行されたが、プラットフォーム側で拒否された）を確認する



### 发送方法规范

# ErisPulse 送信メソッド規格

> [!TIP]
> **このドキュメントを読むべきタイミング**：アダプターで Send クラスを実装する際、メソッド命名、メディアパラメータ（URL/パス/bytes）のサポート形態、`Raw_ob12` の逆変換、転送メッセージのマージ機能を本文と照らし合わせてください。不要であれば飛ばしてください。

本文は、ErisPulse アダプターにおける Send クラスの送信メソッドの命名規則、パラメータ規則、逆変換要件を定義します。

## 0. キーワードの約束

本文の **必須（MUST）**、**推奨（SHOULD）**、**任意（MAY）** は、RFC 2119 に従い以下の意味で解釈されます：

| キーワード | 意味 | 違反時の影響 |
|--------|------|---------|
| **必須** | 強制要件。フレームワークの動作やクロスプラットフォームの一貫性に依存 | アダプターは規格に準拠していないと見なし、モジュールコードが動作しない可能性がある |
| **推奨** | 強く推奨。十分な理由がない限り、遵守すべき | 違背する場合は、アダプターのドキュメントに理由と代替動作を明記する |
| **任意** | オプション。プラットフォームの能力に応じて決定 | 無 |

## 1. 標準メソッド命名

すべての送信メソッドは **大文字キャメルケース（PascalCase）** を使用し、先頭文字は大文字です。

### 1.1 標準送信メソッド

| メソッド名 | 説明 | パラメータ型 | 実装要件 |
|-------|------|---------|---------|
| `Text` | テキストメッセージを送信 | `str` | 必須 |
| `Image` | 画像を送信 | `str` \| `bytes` | 必須（基底クラスに既に実装済み、§6.4参照） |
| `Voice` | 音声を送信 | `str` \| `bytes` | 必須（基底クラスに既に実装済み；プラットフォームが音声をサポートしない場合は§2.1.5に従い降格） |
| `Video` | 動画を送信 | `str` \| `bytes` | 必須（基底クラスに既に実装済み；プラットフォームが動画をサポートしない場合は§2.1.5に従い降格） |
| `File` | ファイルを送信 | `str` \| `bytes`、`filename: str \| None = None` | 必須（基底クラスに既に実装済み） |
| `Location` | 位置情報を送信 | `float` (latitude/longitude)、`title: str = ""`、`content: str = ""` | 必須（基底クラスに既に実装済み） |
| `At` | ユーザー/グループを@する | `str` (user_id) | 修飾メソッド、必要に応じて |
| `Face` | 表情を送信 | `str` (emoji) | 任意 |
| `Reply` | メッセージに返信する | `str` (message_id) | 修飾メソッド、必要に応じて |
| `Forward` | メッセージを転送する | `str` (message_id) | 任意 |
| `Markdown` | Markdownメッセージを送信 | `str` | 任意 |
| `HTML` | HTMLメッセージを送信 | `str` | 任意 |
| `Card` | カードメッセージを送信 | `dict` | 任意 |

> 標準メソッド（`Text`/`Image`/`Voice`/`Video`/`File`/`Location`）は、基底クラス `SendDSL` に内蔵されており、デフォルトで `Raw_ob12` に委譲されるため、アダプターはこれらのメソッドを再実装しなくても型シグネチャを獲得できる。プラットフォームに特別なロジックが必要な場合にのみ、個々のメソッドをオーバーライドする（§6.4参照）。

### 1.2 チェーン修飾メソッド

| メソッド名 | 説明 | パラメータ型 |
|-------|------|---------|
| `At` | ユーザーを@する（複数回呼び出し可） | `str` (user_id) |
| `AtAll` | 全員を@する | 無 |
| `Reply` | メッセージに返信する | `str` (message_id) |

### 1.3 プロトコルメソッド

| メソッド名 | 説明 | 必須か |
|-------|------|---------|
| `Raw_ob12` | OneBot12形式のメッセージセグメントを送信 | 必須 |

**`Raw_ob12` は必須実装のメソッド**です。これはアダプターの主要な責任の一つであり、OneBot12標準メッセージセグメントを受け取り、それをプラットフォームのネイティブAPI呼び出しに変換する必要があります。`Raw_ob12` はOneBot12 → プラットフォームの逆変換（统一入口）であり、モジュールがプラットフォーム固有のメソッドに依存せず、標準メッセージセグメントを使って直接メッセージを送信できるようにします。

**`Raw_ob12` をオーバーライドしない場合の動作**：基底クラスのデフォルト実装は **errorレベル**のログを記録し、標準エラー応答形式（`status: "failed"`, `retcode: 10002`）を返し、アダプター開発者がこのメソッドを実装する必要があることを示します。

### 1.4 推奨の拡張命名規約

アダプターがOneBot12形式以外の生データ（プラットフォーム固有のJSON、XMLなど）を送信する必要がある場合、以下の命名規約を推奨します：

| 推奨メソッド名 | 説明 |
|-----------|------|
| `Raw_json` | 任意のJSONデータを送信 |
| `Raw_xml` | 任意のXMLデータを送信 |

**注意**：これらのメソッドは**基底クラスに提供されたデフォルトメソッドではなく、強制実装も要求されていない**。これらは命名規約としてのみ提供され、アダプターは必要に応じて独自に定義する。これらの形式をサポートしない場合は定義する必要がない。

**メッセージビルダー（MessageBuilder）**：ErisPulseは`MessageBuilder`というツールクラスを提供し、OneBot12メッセージセグメントリストを簡単に構築できるようにし、`Raw_ob12`と併用できる。詳しくは[MessageBuilder 詳解](../advanced/message-builder.md)を参照してください。

## 2. パラメータ規格詳細

### 2.1 メディア送信プロトコル（`Image` / `Voice` / `Video` / `File`）

本節はメディア送信の**統一プロトコル標準**です：モジュールは同一のコードで4つのメディアメソッドを呼び出し、アダプターは`file`パラメータの各種形態をプラットフォームのネイティブアップロード/送信動作に変換する必要があります。

#### 2.1.1 `file` パラメータの合法な形態

| 形態 | 例 | アダプターの要件 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/image.jpg` | **必須**で受け入れる |
| 本地ファイルパス | `/path/to/file.jpg`、`C:\path\to\file.jpg` | **必須**で受け入れる |
| 二進データ | `b"\x89PNG..."` | **必須**で受け入れる |
| `file://` URI | `file:///path/to/file.jpg` | **推奨**で受け入れる（ローカルパスに転送して処理） |
| Base64文字列 / Data URI | `iVBORw0KGgo=...`、`data:image/png;base64,...` | **推奨**で受け入れる（OneBot12エコシステムの慣例に準拠） |

> アダプターは**3つの必須形態**で一貫した動作をしなければならない—モジュールがURL、パス、またはbytesを渡しても、受け取るメッセージは同一である。プラットフォームが外部URLを直接使用できない場合（プラットフォームのAPIが外部URLをサポートしない）、アダプターがダウンロード/読み取り後にアップロードする。**モジュールに再試行の形態変更を要求してはならない**。

#### 2.1.2 形態判定順序

アダプターがメディアパラメータの処理を実装する際、**推奨される判定順序**は以下の通りです：

1. `bytes`型 → 直接アップロード
2. 文字列が `http://` / `https://` で始まる → URLとして処理（直接参照またはダウンロード後にアップロード、プラットフォームの能力に応じて）
3. 文字列が `file://` で始まる → プレフィックスを剥がしてローカルパスとして処理
4. その他の文字列 → ローカルパスとして処理（存在すれば読み取りアップロード；存在しない場合は標準エラー応答を返す）

```python
def _resolve_media(self, file: "str | bytes") -> bytes:
    """形態判定と正規化（例）"""
    if isinstance(file, (bytes, bytearray)):
        return bytes(file)
    if file.startswith(("http://", "https://")):
        return self._download(file)          # プラットフォームがURLを参照できない場合にダウンロード
    if file.startswith("file://"):
        file = file[len("file://"):]
    with open(file, "rb") as f:              # 本地パス
        return f.read()
```

#### 2.1.3 `File`のファイル名の意味

`File`メソッドのシグネチャ：`File(file, filename=None)`（`filename`はオプションパラメータ、基底クラスに既に実装済み）。

ファイル名の**推定順序**（アダプターが明示的な`filename`を提供しない場合にこの順序で生成）：

1. 明示的な`filename`パラメータ（最高優先）
2. URLのbasename（例：`https://host/a/b/report.pdf` → `report.pdf`、クエリ文字列を剥がす）
3. 本地パスのbasename（例：`/tmp/data/backup.zip` → `backup.zip`）
4. プラットフォームがデフォルトで生成（例：`file_{timestamp}`；**推奨**は実際の拡張子を保持する—拡張子はプラットフォーム側のタイプ識別とプレビュー動作に影響する）

> `Image` / `Voice` / `Video`も**`filename`を受け入れる**（メッセージセグメント`data.filename`を通じて渡される）が、`File`のファイル名だけがクロスプラットフォームの意味保証がある。

#### 2.1.4 プラットフォーム制限の声明義務

各プラットフォームは、メディアのサイズ上限、形式（MIME）、時長（音声/動画）などの制約が異なる。アダプターは**推奨**：

- アダプターのドキュメントにサポートするメディア形式と制限範囲を声明する
- 超限または非サポートの入力を標準エラー応答（`status: "failed"`；`retcode`は`10002`またはプラットフォーム固有のエラーコード、`message`で原因を説明）を返す。**例外をスローしてモジュールのロジックを中断してはならない**

#### 2.1.5 機能降格の段階

プラットフォームがメディア**形式**をサポートしない場合、以下の段階で降格する（総則「機能降格はエラーを出さない」に従う）：

| 情報 | 降格動作 |
|------|---------|
| `Voice`が音声メッセージをサポートしない | **推奨**は`File`（またはプラットフォームに近縁な形態）で送信；表現できない場合は`retcode=10002`を返す |
| `Video`が動画メッセージをサポートしない | 同上 |
| メディア形式が完全にサポートされていない（ファイル機能がない） | `retcode=10002`を返し、`message`に非サポートのデータ形式を明記する |
| 形態がサポートされていない（例：base64を処理できない） | `retcode=10002`を返し、`message`にモジュールにURL/bytesを使用するよう提示する可能性がある |

**禁止される動作**：静かに破棄（返却なし）、例外をスロー、モジュールにプラットフォーム分岐処理を書かせる。

### 2.2 @ユーザーのパラメータ規格

**メソッド：** `At`（修飾メソッド）

**パラメータ：** `user_id` (`str`)

**要件：**
- `user_id` は文字列型のユーザー識別子であるべき
- 各プラットフォームの `user_id` 形式は異なる可能性がある（数字、UUID、文字列など）
- アダプターは `user_id` をプラットフォーム固有の形式に変換する責任がある
- 実際の送信メソッドの呼び出しは最後の位置に置くこと

**例：**
```python
# 単一の@ユーザー
Send.To("group", "g123").At("123456").Text("你好")

# 複数の@ユーザー（チェーン呼び出し）
send.To("group", "g123").At("123456").At("789012").Text("大家好")
```

### 2.3 返信メッセージのパラメータ規格

**メソッド：** `Reply`（修飾メソッド）

**パラメータ：** `message_id` (`str`)

**要件：**
- `message_id` は文字列型のメッセージ識別子であるべき
- 以前に受信したメッセージのIDであるべき
- 一部のプラットフォームは返信機能をサポートしない可能性があるため、適切に降格する

**例：**
```python
send.To("group", "g123").Reply("msg_123456").Text("收到")
```

### 2.4 合併転送機能（`MergeForward`、オプション）

`MergeForward(nodes)` は**オプションの機能メソッド**です：複数の内容を「合併転送 / フルテキスト折りたたみ」形式で送信し、アダプターはプラットフォームの能力に応じて最適な表示方法を決定します。§1.1の`Forward(from_chat_id, message_id)`（既存メッセージの転送）とは意味が異なり、両者は併存します。

> **標準の背景**：OneBot12のコア標準にはnodeメッセージセグメントも、合併転送APIもありません。"メッセージノード"はOneBot v11エコシステム（go-cqhttp拡張）の実装層の概念であり、v12ではこの種のプラットフォーム固有能力を拡張メカニズムに委ねました。ErisPulseの実装方法は拡張メカニズムの同等物です：**標準メッセージセグメントを追加せず、オプション機能メソッド + `list_sends`ランタイム検出**—`MergeForward`を実装したアダプターは自動的に機能を獲得し、実装していない場合は呼び出し元が普通のテキストに自動的に降格し、モジュールは変更なしです。

**メソッドのシグネチャ：**

```python
def MergeForward(self, nodes: List[Dict]) -> asyncio.Task:
    """
    合併転送 / フルテキスト折りたたみメッセージを送信する

    :param nodes: 合併転送ノードの配列（go-cqhttp拡張のOneBot v11ノード形式）：
        [
            {
                "type": "node",
                "data": {
                    "user_id": "10000",     # 表示用の送信者ID
                    "nickname": "MyBot",     # 表示用の送信者ニックネーム
                    "content": [            # メッセージセグメントの配列、現在はtextセグメント
                        {"type": "text", "data": {"text": "【1/3】タイトル\n本文…"}}
                    ],
                },
            },
        ]
    :return: asyncio.Task、await後に標準応答形式を返す
    """
```

**実装要件：**

1. **プラットフォームに原生の合併転送がある**（OneBot11系）：**必須**でプロトコル専用エンドポイント（`send_group_forward_msg` / `send_private_forward_msg`）を呼び出す—NapCatなどの実装は`send_msg`に含まれるnodeセグメントを拒否する（retcode 1400）；専用エンドポイントが失敗した場合は**`send_msg`にnodeセグメントを直接転送して回復する**。
2. **プラットフォームに原生の転送機能はないが、富文本がある**（云湖 / Telegram / Kook / Discord / Matrixなど）：**推奨**でノードをプラットフォームの富文本折りたたみ形態（HTML折りたたみカード / Card / Embed / blockquoteリスト）にレンダリングする。スタイルの参考と各アダプターのタスクリストは`SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`を参照。
3. **両方ない**：**実装しない**（node辞書を純粋なテキストとして発信してはならない）—実装していない場合は`list_sends`に`MergeForward`が含まれず、呼び出し元は自動的に普通のテキストに降格する。
4. **失敗の意味**：標準エラー応答（`status: "failed"`）を返すか、例外をスローしても構わない。呼び出し元は普通のテキスト送信に回復し、内容は失われない。
5. **`MergeForward`内で`Raw_ob12`を再び呼び出して同じnodesを送信してはならない**（OneBot11の`Raw_ob12`はnodeセグメントの自動ルーティングを内蔵しており、循環する）。
6. **出力nodeセグメントの解析**（全アダプターの約束）：各アダプターの`Raw_ob12`のセグメント配分は`node`セグメントを登録するべき—純粋なnodeリストは自動的に本アダプターの合併転送表示にルーティングされる（`MergeForward`があるプラットフォームでは直接呼び出すのと同等；`MergeForward`がないプラットフォームでは各ノードのテキストを「ニックネーム: 本文」として1行ずつ**原文出力**）。混合リスト中のnodeセグメントのテキストは本文に統合される。どのアダプターもnodeセグメントを静かに破棄してはならない。

**プラットフォーム実装形態**（`SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`を参照）：

- 原生エンドポイント：OneBot11、SnowLuma（3段階の降格：`send_group/private_forward_msg`専用エンドポイント → `upload_forward_msg`からresidを取得してforwardセグメントを送信 → nodeセグメントを直接送信；SnowLuma APIはNapCatと完全に互換性があり、アダプターはNapCatバックエンドに直接接続できる）
- 折りたたみHTML `<details>` カード：云湖（bot/ユーザー協定）、Email、Sandbox、Allons(Ideaura)
- ホワイトリストHTML / 引用ブロック：Telegram（`<b>`+`<blockquote>`）、Matrix（blockquoteバリエーション、whitelistでdetails/インラインスタイルを除去）
- プラットフォームカード：Kook（Card header+section）、Discord（Embed fields）
- 公式Markdown引用リスト：QQBot（公式mdに折りたたみ構文がないため、サーバ側で無効なタグを拒否する40034011）
- 実装しない（nodeセグメントを原文出力して降格）：OneBot12（標準にnodeセグメントがない）、WeCom、Terminal、Webhook、WechatMp

**呼び出し元の検出例：**

```python
sends = adapter.list_sends(platform)
if "MergeForward" in sends:
    await adapter.Send.To("group", "123").MergeForward(nodes)
else:
    await adapter.Send.To("group", "123").Text(plain_text)
```

> 参考実装：`ErisPulse-OneBot11Adapter`（専用エンドポイント → `send_msg`の降格）；レンダリングテンプレートと各アダプターのタスクリストは`SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`を参照。

## 3. プラットフォーム固有メソッド命名

Sendクラスに直接プラットフォームプレフィックスメソッドを追加することは**推奨されない**。一般的なメソッド名または`Raw_{プロトコル}`メソッドを使用することを推奨。

**推奨されない：**
```python
def YunhuForm(self, form_id: str):  # ❌ 推奨されない
    pass

def TelegramSticker(self, sticker_id: str):  # ❌ 推奨されない
    pass
```

**推奨：**
```python
def Form(self, form_id: str):  # ✅ 一般的なメソッド名
    pass

def Sticker(self, sticker_id: str):  # ✅ 一般的なメソッド名
    pass

def Raw_ob12(self, message):  # ✅ OneBot12形式を送信
    pass
```

**拡張メソッド要件**：
- メソッド名はPascalCaseを使用し、プラットフォームプレフィックスを付けない
- 必須で`asyncio.Task`オブジェクトを返す
- 完全な型注釈とドキュメント文字列を提供する
- パラメータ設計は標準メソッドのスタイルとできるだけ一致させる

## 4. パラメータ命名規格

| パラメータ名 | 説明 | 型 |
|-------|------|------|
| `text` | テキスト内容 | `str` |
| `file` | メディア内容（URL / パス / 二進、§2.1.1参照） | `str` / `bytes` |
| `filename` | ファイル名（`File`はオプション、§2.1.3参照） | `str` / `None` |
| `user_id` | ユーザーID | `str` / `int` |
| `group_id` | グループID | `str` / `int` |
| `message_id` | メッセージID | `str` |
| `data` | データオブジェクト（例：カードデータ） | `dict` |

## 5. 戻り値規格

- **送信メソッド**（例：`Text`, `Image`）：**必須**で`asyncio.Task`オブジェクトを返す
- **修飾メソッド**（例：`At`, `Reply`, `AtAll`）：**必須**で`self`を返してチェーン呼び出しを可能にする

---

## 6. 逆変換規格（OneBot12 → プラットフォーム）

アダプターは、プラットフォームのネイティブイベントをOneBot12形式に変換する（正変換）だけでなく、**OneBot12メッセージセグメントをプラットフォームのネイティブAPI呼び出しに変換する**（逆変換）能力も**必須**です。逆変換の統一入口は`Raw_ob12`メソッドです。

### 6.1 変換モデル

```
正変換（受信方向）                逆変換（送信方向）
─────────────────                ─────────────────
プラットフォームネイティブイベント                       OneBot12メッセージセグメントリスト
    │                                  │
    ▼                                  ▼
Converter.convert()               Send.Raw_ob12()
    │                                  │
    ▼                                  ▼
OneBot12標準イベント（含{platform}_raw）             プラットフォームネイティブAPI呼び出し
（返却は標準応答形式）
```

**コアの対称性**：正変換は原始データを`{platform}_raw`に保持し、逆変換はOneBot12標準形式を受け取り、プラットフォーム呼び出しに還元する。

### 6.2 `Raw_ob12`実装規格

`Raw_ob12`はOneBot12標準メッセージセグメントリストを受け取り、それをプラットフォームのネイティブAPI呼び出しに変換しなければならない。

**メソッドのシグネチャ：**

```python
def Raw_ob12(self, message_segments: List[Dict]) -> asyncio.Task:
    """
    OneBot12標準メッセージセグメントを送信する

    :param message_segments: OneBot12メッセージセグメントリスト
        [
            {"type": "text", "data": {"text": "Hello"}},
            {"type": "image", "data": {"file": "https://..."}},
            {"type": "mention", "data": {"user_id": "123"}},
        ]
    :return: asyncio.Task、await後に標準応答形式を返す
    """
```

**実装要件：**

1. **すべての標準メッセージセグメントタイプを処理しなければならない**：少なくとも`text`、`image`、`audio`、`video`、`file`、`mention`、`reply`をサポートする
2. **プラットフォーム拡張メッセージセグメントを処理しなければならない**：`{platform}_xxx`形式のメッセージセグメントは、プラットフォームに対応するネイティブ呼び出しに変換する
3. **標準応答形式を返さなければならない**：[API応答標準](api-response.md)に従う
4. **サポートしないメッセージセグメントは警告を記録してスキップし、例外をスローしてメッセージ全体の送信失敗を起こしてはならない**

### 6.3 メッセージセグメント変換ルール

#### 6.3.1 標準メッセージセグメント変換

アダプターは以下の標準メッセージセグメントの変換を実装しなければならない：

| OneBot12メッセージセグメント | 変換要件 |
|----------------|---------|
| `text` | `data.text`をそのまま使用 |
| `image` | `data.file`を§2.1メディアプロトコルに従って処理（3つの必須形態 + 判定順序） |
| `audio` | `image`と同じ処理ロジック |
| `video` | `image`と同じ処理ロジック |
| `file` | `image`と同じ処理ロジック；ファイル名は§2.1.3の推定順序に従って`data.filename`を処理 |
| `mention` | プラットフォームの@ユーザー機構に変換する（例：Telegramの`entities`、云湖の`at_uid`） |
| `reply` | プラットフォームの返信引用機構に変換する |
| `face` | プラットフォームの表情送信機構に変換する、サポートしない場合はスキップ |
| `location` | プラットフォームの位置送信機構に変換する、サポートしない場合はスキップ |

#### 6.3.2 プラットフォーム拡張メッセージセグメント変換

プラットフォームプレフィックス付きのメッセージセグメントは、アダプターが認識して変換するべきです：

```python
def _convert_ob12_segments(self, segments: List[Dict]) -> Any:
    """OneBot12メッセージセグメントをプラットフォームネイティブ形式に変換する"""
    platform_prefix = f"{self._platform_name}_"
    
    for segment in segments:
        seg_type = segment["type"]
        seg_data = segment["data"]
        
        if seg_type.startswith(platform_prefix):
            # プラットフォーム拡張メッセージセグメント → プラットフォームネイティブ呼び出し
            self._handle_platform_segment(seg_type, seg_data)
        elif seg_type in self._standard_segment_handlers:
            # 標準メッセージセグメント → プラットフォーム同等操作
            self._standard_segment_handlers[seg_type](seg_data)
        else:
            # 未知のメッセージセグメント → 警告を記録してスキップ
            logger.warning(f"サポートしないメッセージセグメントタイプ: {seg_type}")
```

#### 6.3.3 複合メッセージセグメント処理

1つのメッセージには複数のメッセージセグメントが含まれる可能性があり、アダプターは複合メッセージを正しく処理する必要があります：

```python
# モジュールがテキスト+画像+@ユーザーのメッセージを送信
await send.Raw_ob12([
    {"type": "mention", "data": {"user_id": "123"}},
    {"type": "text", "data": {"text": "你好"}},
    {"type": "image", "data": {"file": "https://example.com/img.jpg"}}
])
```

**処理戦略**：
- **優先して結合**：プラットフォームが1つのメッセージにテキスト、画像、@などを同時に含められる場合、結合して送信する
- **次善として分割**：プラットフォームが結合をサポートしない場合、順序に従って複数のメッセージに分割して送信する
- **順序の保持**：メッセージセグメントの送信順序はリストの順序と一致する

### 6.4 `Raw_ob12` と標準メソッドの関係

アダプターの標準送信メソッド（`Text`、`Image`など）は**`SendDSL`基底クラスに既に実装されており、デフォルトで`Raw_ob12`に委譲される**ため、アダプターのサブクラスは再実装する必要はない：

```python
class Send(SendDSL):
    def Raw_ob12(self, message_segments: List[Dict]) -> asyncio.Task:
        """コア実装：OneBot12メッセージセグメント → プラットフォームAPI（必須実装）"""
        return asyncio.create_task(self._send_ob12(message_segments))

    # Text/Image/Voice/Video/File/Locationは基底クラスから継承され、Raw_ob12に自動的に委譲される
    # プラットフォーム固有のロジックが必要な場合、メソッドをオーバーライドする：
    # def Text(self, text: str) -> asyncio.Task:
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**利点**：
- 変換ロジックは`Raw_ob12`の1か所に集中し、重複コードを減らす
- 標準メソッドと`Raw_ob12`の動作は完全に一致する
- モジュールが`Text()`を使うか`Raw_ob12()`を使うかに関わらず、同じ結果を得られる
- 基底クラスが型シグネチャを提供し、IDEは標準メソッドの補完ができる

### 6.5 実装例

```python
class YunhuSend(SendDSL):
    """云湖プラットフォームのSend実装"""
    
    def Raw_ob12(self, message_segments: list) -> asyncio.Task:
        """OneBot12メッセージセグメント → 云湖API呼び出し"""
        return asyncio.create_task(self._do_send(message_segments))
    
    async def _do_send(self, segments: list) -> dict:
        """実際の送信ロジック"""
        # 1. 修飾子の状態を解析
        at_users = self._at_users or []
        reply_to = self._reply_to
        at_all = self._at_all
        
        # 2. メッセージセグメントを変換
        yunhu_elements = []
        for seg in segments:
            seg_type = seg["type"]
            seg_data = seg["data"]
            
            if seg_type == "text":
                yunhu_elements.append({"type": "text", "content": seg_data["text"]})
            elif seg_type == "image":
                yunhu_elements.append({"type": "image", "url": seg_data["file"]})
            elif seg_type == "mention":
                at_users.append(seg_data["user_id"])
            elif seg_type == "reply":
                reply_to = seg_data["message_id"]
            elif seg_type == "yunhu_form":
                # プラットフォーム拡張メッセージセグメント
                yunhu_elements.append({"type": "form", "form_id": seg_data["form_id"]})
            else:
                logger.warning(f"云湖でサポートしていないメッセージセグメント: {seg_type}")
        
        # 3. 云湖APIを呼び出す
        response = await self._call_yunhu_api(yunhu_elements, at_users, reply_to, at_all)
        
        # 4. 標準応答形式を返す
        return {
            "status": "ok" if response["code"] == 0 else "failed",
            "retcode": response["code"],
            "data": {"message_id": response.get("msg_id", ""), "time": int(time.time())},
            "message_id": response.get("msg_id", ""),
            "message": "",
            "yunhu_raw": response
        }
```

---

## 7. メソッド発見

モジュール開発者は、アダプターがサポートする送信メソッドをAPIで照会できる（**モジュールにプラットフォームのメソッドリストをハードコーディングしてはならない**—各アダプターの拡張メソッドはバージョンの進化に伴い変化するため、ランタイムでの発見が基準となる）：

```python
from ErisPulse import adapter

# すべての送信メソッドをリストアップ
methods = adapter.list_sends("myplatform")
# ["Batch", "Form", "Image", "Recall", "Sticker", "Text", ...]

# メソッドの詳細を照会
info = adapter.send_info("myplatform", "Form")
# {
#     "name": "Form",
#     "parameters": [{"name": "form_id", "type": "str", ...}],
#     "return_type": "Awaitable[Any]",
#     "docstring": "云湖フォームを送信"
# }
```

---

## 9. アダプター開発の注意事項

`BaseAdapter`、`Send`、`Request`の`__init__`を正しくオーバーライドする方法については、[アダプター開発入門 - `__init__`の注意事項](../developer-guide/adapters/getting-started.md#init-注意事项)を参照してください。

---

---

## 10. アダプター実装チェックリスト

### 送信メソッド
- [ ] 標準メソッド（`Text`, `Image`など）は実装済み
- [ ] 戻り値はすべて`asyncio.Task`
- [ ] 修飾メソッド（`At`, `Reply`, `AtAll`）は`self`を返す
- [ ] プラットフォーム拡張メソッドはPascalCaseを使用し、プラットフォームプレフィックスを付けない
- [ ] すべてのメソッドは完全な型注釈とドキュメント文字列を備えている

### メディア送信プロトコル
- [ ] `file`パラメータの**必須形態**（HTTP(S) URL / 本地パス / `bytes`、§2.1.1参照）はすべてサポート
- [ ] 形態判定順序は§2.1.2（bytes → URL → `file://` → パス）に従っている
- [ ] `File`のファイル名推定順序は§2.1.3（明示的な`filename` > URLのbasename > パスのbasename > プラットフォームデフォルト）に従っている
- [ ] プラットフォームのメディア制限（サイズ / MIME / 時長）はアダプターのドキュメントに声明されている（§2.1.4）
- [ ] メディア形式がサポートされていない場合は、§2.1.5の降格段階に従って処理する（近縁な形式に降格するか、`retcode=10002`を返す）、例外をスローしたり、静かに破棄したりしない

### 合併転送（オプション、§2.4参照）
- [ ] プラットフォームに原生の合併転送がある場合、`MergeForward`はプロトコル専用エンドポイントを経由し、失敗した場合は`send_msg`に回復する（OneBot11系）
- [ ] プラットフォームに原生の転送機能はないが、富文本がある場合、`MergeForward`はプラットフォームの折りたたみ形態（HTMLカード / Card / Embed / blockquote）にレンダリングする
- [ ] 両方ない場合は**`MergeForward`を実装しない**、node辞書を純粋なテキストとして発信してはならない
- [ ] `MergeForward`の中で`Raw_ob12`を再呼び出さない（OneBot11の`Raw_ob12`はnodeセグメントの自動ルーティングを内蔵しており、循環する）

### 逆変換
- [ ] `Raw_ob12`は**実装済み**（必須、スキップしてはならない）
- [ ] `Raw_ob12`はすべての標準メッセージセグメント（`text`, `image`, `audio`, `video`, `file`, `mention`, `reply`）を処理できる
- [ ] `Raw_ob12`はプラットフォーム拡張メッセージセグメント（`{platform}_xxx`形式）を処理できる
- [ ] 標準送信メソッド（`Text`, `Image`など）は`Raw_ob12`に委譲しており、個別の変換ロジックを独立して実装していない
- [ ] サポートしていないメッセージセグメントは警告を記録してスキップし、例外をスローしてはならない
- [ ] 複合メッセージセグメントは正しく処理する（結合するか、順序に従って分割する）

---

## 11. メッセージビルダー（MessageBuilder）—アダプター側の注意事項

`MessageBuilder`はErisPulseが提供するOneBot12メッセージセグメント構築ツールであり、**モジュール側**がメッセージを構築するために使用する：チェーン呼び出し（または静的高速構築）により、最終的にOneBot12メッセージセグメントリスト`[{"type": ..., "data": ...}]`を生成し、`Raw_ob12`に直接渡される。

**アダプター側はこれを知るだけでよい**：`Raw_ob12`が受け取るのはこの生成物—`MessageBuilder`かリテラルかに関わらず、`Raw_ob12`は§6.2のセグメント分離ロジックに従って処理するだけで、`MessageBuilder`か手書きかを意識する必要はない。

> 完全な使い方（二重モードメカニズム、すべてのメッセージセグメントメソッド、`copy()` / `clear()`ツールメソッドと例）は[MessageBuilder 詳解](../advanced/message-builder.md)を参照してください。本文では繰り返しません。

---

## 12. 関連ドキュメント

**送信戻り値を実装する際の対応**：
- [API応答標準](api-response.md) - アダプターAPIの応答形式標準

**同一アダプターの他の側面**：
- [イベント変換標準](event-conversion.md) - 完全なイベント変換規格、拡張命名とメッセージセグメント標準
- [セッションタイプ標準](session-types.md) - セッションタイプの定義とマッピング関係
- [リクエスト操作規格](request-action-spec.md) - リクエストイベントのフィールド要件、Request DSL（approve/reject）とアダプター実装要件



### 请求操作规范

# ErisPulse リクエスト操作規格

> [!TIP]
> **このドキュメントを読むタイミング**：アダプタが友人リクエスト/グループ招待（リクエストイベントの変換、`accept`/`reject`の実装、異質なエンドポイントのリクエストタイプコンテキスト保持）を処理する必要がある場合、またはモジュールで `event.approve()` / `event.reject()` を使用してリクエストを承認する場合に本文を参照してください。必要がない場合はスキップしてください。

本文書では、ErisPulseアダプタにおけるリクエストイベント操作の標準化された規格を定義します。これには、リクエストイベントのフィールド要件、Request DSLの使用方法、およびアダプタ実装要件が含まれます。

## 1. 概要

リクエストイベント（`type: "request"`）は、OneBot12標準で定義された特別なイベントタイプで、Botが決定を下す必要があるリクエスト（例：友人リクエスト、グループ招待など）を表します。

メッセージイベントとは異なり、リクエストイベントは**双方向の対話**を必要とします：
1. **受信**：アダプタがプラットフォームのネイティブリクエストを標準リクエストイベントに変換
2. **応答**：モジュールが`Request` DSLまたは`Event.approve()`/`Event.reject()`を使用して操作を実行

```
プラットフォームネイティブリクエストイベント
    │
    ▼
Converter.convert()        ← アダプタ実装（正方向変換）
    │
    ▼
標準リクエストイベント (request_idを含む)
    │
    ├─→ モジュールハンドラ @request.on_friend_request()
    │       │
    │       ├─→ event.approve()     ← リクエストを承認
    │       └─→ event.reject()      ← リクエストを拒否
    │               │
    │               ▼
    │       adapter.Request(request_id).accept()
    │               │
    │               ▼
    │       BaseAdapter.Request.accept()  ← アダプタがオーバーライド
    │               │
    │               ▼
    │       プラットフォームAPI呼び出し
    │
    └─→ または直接アダプタ操作
            await adapter.Request("req_id").accept()
```

## 2. リクエストイベントのフィールド要件

### 2.1 標準フィールド

リクエストイベントは、OneBot12標準フィールドに加えて、以下のフィールドも含む必要があります：

| フィールド | 型 | 必須 | 説明 |
|------|------|------|------|
| `request_id` | string | **強く推奨** | リクエスト操作に使用する識別子 |
| `user_id` | string | はい | リクエストを発起したユーザーID |
| `user_nickname` | string | いいえ | リクエストを発起したユーザーのニックネーム |
| `comment` | string | いいえ | リクエストの付言 |

### 2.2 `request_id` フィールド

`request_id`はリクエスト操作の中心的な識別子です：

- **用途**：`Request` DSLで使用する可操作なリクエストを識別
- **生成ルール**：
  - まず、プラットフォームのネイティブリクエスト識別子（OneBot11の`flag`フィールド、Telegramの`chat_invite_link`など）を使用
  - プラットフォームにネイティブリクエストIDがない場合、アダプタは一意な識別子を生成する必要があります（推奨形式：`{platform}_{timestamp}_{user_id}`）
- **一意性**：同一プラットフォーム範囲内で一意である必要があります
- **欠落時の動作**：`request_id`が欠落している場合、`event.approve()` / `event.reject()`は`ValueError`を送出します

### 2.3 リクエストイベントの例

```json
{
  "id": "evt_123456",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "友人を追加してください",
  "request_id": "flag_abc123",
  "onebot11_raw": {...},
  "onebot11_raw_type": "request"
}
```

## 3. Request DSL

### 3.1 チェーン呼び出し

`Request`は`Send`スタイルと同様のチェーン呼び出しインターフェースを提供します：

```python
# 基本的な使用法
await adapter.Request("req_id").accept()
await adapter.Request("req_id").reject()

# Botアカウントを指定
await adapter.Request("req_id").Using("bot1").accept()

# 付言を指定（キーワード引数で）
await adapter.Request("req_id").accept(comment="ようこそ")
await adapter.Request("req_id").reject(comment="一時的に追加できません")

# 組み合わせて使用
await adapter.Request("req_id").Using("bot1").accept(comment="ようこそ")
```

### 3.2 メソッド一覧

| メソッド | 説明 | 戻り値 |
|------|------|--------|
| `Using(account_id)` | 操作を実行するBotアカウントを指定 | `RequestDSL`（チェーン呼び出し可能） |
| `accept(**kwargs)` | リクエストを承認 | `asyncio.Task`（await後に標準応答を返す） |
| `reject(**kwargs)` | リクエストを拒否 | `asyncio.Task`（await後に標準応答を返す） |

### 3.3 戻り値の形式

操作は標準API応答形式を返します：

**成功**：
```json
{
    "status": "ok",
    "retcode": 0,
    "data": null,
    "message_id": "",
    "message": ""
}
```

**失敗**：
```json
{
    "status": "failed",
    "retcode": 34001,
    "data": null,
    "message_id": "",
    "message": "リクエストが期限切れまたは存在しません"
}
```

**未実装**（アダプタが`_do_accept`/`_do_reject`をオーバーライドしていない場合）：
```json
{
    "status": "failed",
    "retcode": 10002,
    "data": null,
    "message_id": "",
    "message": "プラットフォーム MyAdapter はリクエスト操作 (accept) を実装していません"
}
```

## 4. Event 便利メソッド

`Event`ラッパークラスは、リクエストイベントハンドラで使用する便利メソッドを提供します：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    # リクエストIDを取得
    request_id = event.get_request_id()
    if not request_id:
        print("警告：リクエストイベントにrequest_idがありません")
        return
    
    # リクエストを承認
    result = await event.approve()
    
    # またはリクエストを拒否
    # result = await event.reject(comment="一時的に友人を追加できません")
    
    # 結果を確認
    if result.get("status") == "ok":
        print("操作成功")
    else:
        print(f"操作失敗: {result.get('message')}")
```

### 4.1 Event メソッド一覧

| メソッド | 説明 | 戻り値 |
|------|------|--------|
| `get_request_id()` | リクエストIDを取得 | `str` |
| `approve(comment=None)` | 現在のリクエストイベントを承認 | 標準応答形式 |
| `reject(comment=None)` | 現在のリクエストイベントを拒否 | 標準応答形式 |

## 5. アダプタ実装要件

### 5.1 転換器要件

リクエストイベントを転換するアダプタの転換器は、**必ず**`request_id`フィールドを正しく設定する必要があります：

```python
def convert_request_event(self, raw_event: dict) -> dict:
    """プラットフォームネイティブリクエストイベントを転換"""
    return {
        "id": self._generate_event_id(raw_event),
        "time": int(time.time()),
        "type": "request",
        "detail_type": self._map_request_type(raw_event),  # "friend" または "group"
        "platform": self._platform_name,
        "self": {
            "platform": self._platform_name,
            "user_id": str(self._bot_id),
        },
        "user_id": str(raw_event.get("user_id", "")),
        "user_nickname": raw_event.get("nickname", ""),
        "comment": raw_event.get("message", ""),
        "request_id": self._extract_request_id(raw_event),  # ← 重要なフィールド
        f"{self._platform_name}_raw": raw_event,
        f"{self._platform_name}_raw_type": raw_event.get("type", ""),
    }

def _extract_request_id(self, raw_event: dict) -> str:
    """
    プラットフォームネイティブイベントからリクエストIDを抽出
    
    まずプラットフォームネイティブIDを使用し、なければ一意なIDを生成
    """
    # まずプラットフォームネイティブIDを使用
    if flag := raw_event.get("flag"):
        return str(flag)
    if request_key := raw_event.get("request_key"):
        return str(request_key)
    
    # フォールバック：一意なIDを生成
    import hashlib
    raw = f"{self._platform_name}_{raw_event.get('user_id')}_{raw_event.get('timestamp')}"
    return hashlib.md5(raw.encode()).hexdigest()
```

### 5.2 Request 内部クラス実装

基底クラスの`accept()` / `reject()`は公開エントリーポイント：内部にscope認証ゲート（`scope.actions.<owner>.request`、無効化時は34601拒否応答を返す）とタスクラッパーを含みます。**アダプタは公開エントリーポイントをオーバーライドしないでください**。オーバーライドすると認証ゲートを迂回します。アダプタは`_do_accept` / `_do_reject`（非同期メソッド、直接標準応答dictを返す）をオーバーライドします。

> **多アカウントへの注意**：`_do_accept` / `_do_reject`内では`call_api`をアダプタ自身が呼び出すため、アカウントは自動的に注入されません。アカウントは`self.request_context.get("account_id")`から取得（`Using()`で明示指定 > イベントチェーン自動バインド、Sendの`send_context`と同口径）し、`account_id`パラメータとして`call_api`に渡す必要があります。そうしないと、多アカウント展開時にデフォルトアカウントに送信され、`request_id`がそのアカウントのセッションに存在しないため、プラットフォームは`invalid`と報告し、典型的な故障形態は「アカウント1のみ操作可能」となります。

```python
from ErisPulse.Core import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    
    class Request(RequestDSL):
        """MyPlatform リクエスト操作実装"""
        
        async def _do_accept(self, **kwargs) -> dict:
            """
            リクエストを承認
            
            :param kwargs: 拡張パラメータ、例：comment="備考"
            :return: 標準応答形式 dict
            """
            try:
                result = await self._adapter.call_api(
                    endpoint="/set_request",
                    request_id=self._request_id,
                    account_id=self.request_context.get("account_id"),
                    approve=True,
                    **kwargs,
                )
                return {
                    "status": "ok" if result.get("code") == 0 else "failed",
                    "retcode": result.get("code", 0),
                    "data": None,
                    "message_id": "",
                    "message": result.get("message", ""),
                }
            except Exception as e:
                return {
                    "status": "failed",
                    "retcode": 34001,
                    "data": None,
                    "message_id": "",
                    "message": f"リクエスト操作失敗: {e}",
                }
        
        async def _do_reject(self, **kwargs) -> dict:
            """リクエストを拒否（_do_acceptと同構造：approve=False）"""
```

### 5.3 リクエストタイプコンテキスト保持（異質なエンドポイントアダプタは必須）

#### 5.3.1 契約のギャップ

`Request` DSLは状態を持たないハンドルです：呼び出し元は`request_id`のみを持っています（[§3](#3-request-dsl)）。リクエストタイプは呼び出しパラメータに含まれません。しかし、多くのプラットフォームの承認/拒否エンドポイントは**異質**です。OneBot11系を例にすると：

| リクエストタイプ | エンドポイント |
|---|---|
| 友人追加 | `set_friend_add_request(flag, approve)` |
| グループ申請 / グループ招待 | `set_group_add_request(flag, sub_type, approve)`、`sub_type ∈ {"add", "invite"}` |

呼び出し元は`request_id`しか知らず、エンドポイント選択にはタイプが必要です。このコンテキストはアダプタが補完する必要があります：リクエストイベントはアダプタが受け取り、変換するものであり、タイプ情報は変換時に既に手元にあります。また、`request_id`に対応するリクエストタイプは変化しません。アダプタが独自に保持しない場合、エンドポイントを推測したり、呼び出し元に非標準パラメータを渡す必要が生じます。典型的な故障形態は、**グループ招待が友人エンドポイントに送信され、flagがuser_idとしてプロトコル側で解析されてエラーになる**ことです。

#### 5.3.2 規格要件

プラットフォームエンドポイントが異質（承認/拒否はリクエストタイプに応じてルーティングする必要がある）のアダプタは、`accept` / `reject`実装が以下の条件を満たす必要があります：

1. **イベント側保持**：アダプタがリクエストイベントを受け取るエントリーポイントで、`request_id → {リクエストタイプ, sub_type, group_id, アカウント}`をインスタンス内キャッシュに書き込み、不要なエントリを定期的にクリアする
2. **操作側ルーティング**：`_do_accept` / `_do_reject`内のエンドポイント選択順序は**kwargsの明示的パラメータ > キャッシュ > フォールバックデフォルトエンドポイント + WARNING**。タイプが不明な場合はログを出力し（可観測性）、静かにエンドポイントを選択してはならない
3. **kwargsの予約名**：明示的なオーバーライドパラメータは`request_type` / `sub_type` / `group_id`（アンダースコアなし、跨アダプタで同名同義）とし、`_request_type`などの非公開名は使用しない（標準呼び出し元は渡さない）
4. **アカウントの読み取りと所属チェック**：操作アカウントは基底クラス属性`self.request_context.get("account_id")`から取得（`Using()`で明示指定 > イベントチェーン自動バインド、Sendの`send_context`と同口径）。保持されたイベント到着アカウントはイベントチェーンが欠落した場合のフォールバック（例：ポーリング合成イベント、再起動後の再構築）。**アカウントインスタンスに解析できない場合は即時失敗**（34005を返す）し、デフォルトアカウントに静かに回帰してはならない。回帰すると操作が間違った接続に送信され（flagがデフォルトアカウントのセッションに存在せず、プラットフォームは`invalid`と報告し、多アカウントでは「アカウント1のみ操作可能」という不思議な故障になる）
5. **デフォルト永続化**：保持メディアはデフォルトでフレームワークの統一ストレージ（`self.sdk.storage`）**単一キーの整ブロックスナップショット**。リクエストは低頻度の承認イベント（友人/グループ招待、メッセージ流ではない）であり、イベント到着時に即時書き込み（DB内の足跡は常に1つのキー）。起動時に一度読み込み、実行時の読み取りはオーバーヘッドゼロ。ストレージが利用できない場合はメモリのみに降格（WARNING）、イベントフローをブロックしない
6. **処理後のクリア**：操作が成功したら`request_id`のエントリを削除し、スナップショットを即時書き込み

単一のリクエストエンドポイントを持つプラットフォーム（統一`/set_request`）は保持する必要がない。本節はアダプタ実装の口径であり、`Request` DSL契約は影響を受けない。

#### 5.3.3 統一条目フィールド（メディア依存）

コンテキスト条目は以下の統一フィールド形状で保持する。**フィールド形状は相互運用契約**：メモリdict、KV value、ORM行はすべて同じ形状で保存し、今後の跨アダプタ集約や移行時に形状が一致するようにする。ストレージメディアは選択可能で、メディアの変更によってフィールドの意味が変わらないようにする。

| フィールド | 型 | 必須 | 意味とソース |
|---|---|---|---|
| `request_type` | `str` | はい | リクエストタイプ、イベント`detail_type`（`"friend"` / `"group"`）から取得 |
| `sub_type` | `str \| None` | グループリクエストに必須 | グループリクエストのサブタイプ `"add"` / `"invite"`、プラットフォームネイティブイベントから取得（OB11系`sub_type`） |
| `group_id` | `str \| None` | グループリクエストに必須 | 目標グループID、プラットフォームネイティブイベントから取得 |
| `account` | `str \| None` | 多アカウントに必須 | イベント到着アカウント、イベント`self.user_id`から取得 |
| `ts` | `float` | はい | イベント到着Unixタイムスタンプ（秒）、TTL判定の基準 |

条目一貫性ルール：

- **1対1対応**：1つの`request_id`は1つの条目に対応する。同じ`request_id`の重複イベントは上書きされる（멱등性）
- **処理後の削除**：操作が成功したら条目を削除
- **TTL**：`ts`を基準に、プラットフォーム側のリクエスト有効期限をカバーする1時間程度を推奨。期限切れは未保持扱いとし、フォールバックデフォルトエンドポイント + WARNING
- **キー名（KV永続化時）**：`{アダプタ設定キー}:request_ctx:{request_id}`、跨アダプタの衝突を避ける

#### 5.3.4 参考実装（統一ストレージ単一キースナップショット、デフォルト）

保持メディアは**デフォルトでフレームワークの統一ストレージ**（`self.sdk.storage`）：リクエストイベントは承認系の低頻度イベント（友人/グループ招待、メッセージ流ではない）であり、**イベント到着時に即時書き込み**することで、書き込み負荷を生じない。ストレージ形式は**単一キーの整ブロックスナップショット**：上下文辞書全体を1つのキーとして1回で書き込む（DB内の足跡は常に1つのキー、処理に伴い自動的に収束）。逐個flag分キーにはしない。再起動後は起動時に一度読み込み、実行時の読み取りはオーバーヘッドゼロ。

```python
import time

from ErisPulse.Core import BaseAdapter, RequestDSL


class MyAdapter(BaseAdapter):
    """リクエストエンドポイントが異質なプラットフォーム（友人とグループリクエストが分離）"""

    _REQ_CTX_TTL = 86400   # 保持秒数（プラットフォーム側flag有効期限をカバー、再起動でも失わない）
    _REQ_CTX_MAX = 512     # 条目容量上限

    def __init__(self, sdk=None):
        super().__init__(sdk)
        self._request_ctx: dict[str, dict] = {}   # request_id → リクエストコンテキスト（メモリ状態）
        self._ctx_key = f"{self._get_config_key()}:request_ctx"   # 単一キーの整ブロックスナップショット

    async def start(self):
        # 起動時の読み込み（再起動後も承認可能）；ストレージが利用できない場合はコールドスタート処理
        try:
            loaded = self.sdk.storage.get(self._ctx_key, {}) or {}
            now = time.time()
            self._request_ctx = {k: v for k, v in loaded.items()
                                 if now - v.get("ts", 0) <= self._REQ_CTX_TTL}
        except Exception as e:
            self.logger.warning(f"リクエストコンテキストの読み込み失敗（コールドスタート処理）: {e}")
            self._request_ctx = {}

    def _persist_ctx(self) -> None:
        """単一キーの整ブロックスナップショットを書き込み（ストレージが利用できない場合はメモリのみに降格、イベントフローをブロックしない）"""
        try:
            self.sdk.storage.set(self._ctx_key, self._request_ctx)
        except Exception as e:
            self.logger.warning(f"リクエストコンテキストの書き込み失敗（メモリのみに降格）: {e}")

    def remember_request(self, request_id: str, *, request_type: str,
                         sub_type: str | None = None, group_id: str | None = None,
                         account: str | None = None) -> None:
        """イベント側でリクエストコンテキストを保持（アダプタがリクエストイベントを受け取るエントリーポイントで呼び出す）"""
        now = time.time()
        expired = [k for k, c in self._request_ctx.items() if now - c["ts"] > self._REQ_CTX_TTL]
        for k in expired:
            self._request_ctx.pop(k)
        while len(self._request_ctx) >= self._REQ_CTX_MAX:
            self._request_ctx.pop(min(self._request_ctx, key=lambda k: self._request_ctx[k]["ts"]))
        self._request_ctx[request_id] = {
            "request_type": request_type,   # "friend" / "group"
            "sub_type": sub_type,           # グループリクエストのサブタイプ："add" / "invite"
            "group_id": group_id,
            "account": account,             # イベント到着アカウント（イベントのself.user_id / 代理アカウント名）
            "ts": now,
        }
        self._persist_ctx()

    class Request(RequestDSL):
        """エンドポイントルーティング：kwargsの明示的パラメータ > キャッシュ > フォールバックデフォルトエンドポイント + WARNING"""

        def _route(self, **kwargs) -> dict:
            ctx = {k: kwargs[k] for k in ("request_type", "sub_type", "group_id") if kwargs.get(k)}
            cached = self._adapter._request_ctx.get(self._request_id, {})
            if not ctx.get("request_type"):
                ctx.update({k: v for k, v in cached.items()
                            if k in ("request_type", "sub_type", "group_id") and v})
                ctx.setdefault("account", cached.get("account"))
            if not ctx.get("request_type"):
                self._adapter.logger.warning(f"リクエスト {self._request_id} のタイプが不明、友人エンドポイントにフォールバック")
                ctx["request_type"] = "friend"
            return ctx

        def _resolve_or_fail(self, account):
            """
            承認アカウントの所属チェック：解析失敗は即時失敗（34005）、デフォルトアカウントにフォールバックしない。

            デフォルトアカウントにフォールバックすると、操作が間違った接続に送信され（flagがそのアカウントのセッションに存在せず、
            プラットフォームは`invalid`と報告し、"アカウント1のみ操作可能"という不思議な故障になる）。
            """
            if not account:
                return None, None            # アカウント情報が一切ない場合はデフォルトアカウントの意味を維持
            name, inst = self._adapter._resolve_account(account)
            hit = str(account) == str(name) or str(account) == str(getattr(inst, "bot_id", "") or "")
            if not hit:
                self._adapter.logger.warning(
                    f"リクエスト {self._request_id} のアカウント {account} がアカウントインスタンスに解析できない、デフォルトアカウントへのフォールバックを拒否")
                return None, "34005"
            return (name, inst), None

        async def _do_accept(self, **kwargs) -> dict:
            """リクエストを承認；kwargsのタイプルーティングはrequest_type / sub_type / group_idで明示的にオーバーライド可能"""
            return await self._do_action(approve=True, **kwargs)

        async def _do_reject(self, **kwargs) -> dict:
            """リクエストを拒否（_do_acceptと同構造：approve=False）"""
            return await self._do_action(approve=False, **kwargs)

        async def _do_action(self, approve: bool, **kwargs) -> dict:
            ctx = self._route(**kwargs)
            account = self.request_context.get("account_id") or ctx.get("account")
            resolved, fail = self._resolve_or_fail(account)
            if fail:
                return {
                    "status": "failed", "retcode": 34005, "data": None,
                    "message_id": "", "message": f"リクエストアカウント {account} がアカウントインスタンスに解析できない",
                }
            try:
                if ctx["request_type"] == "group":
                    result = await self._adapter.call_api(
                        endpoint="/set_group_add_request",
                        flag=self._request_id,
                        sub_type=ctx.get("sub_type") or "add",
                        approve=approve,
                        account_id=account,
                    )
                else:
                    result = await self._adapter.call_api(
                        endpoint="/set_friend_add_request",
                        flag=self._request_id,
                        approve=approve,
                        account_id=account,
                    )
                response = {
                    "status": "ok" if result.get("code") == 0 else "failed",
                    "retcode": result.get("code", 0),
                    "data": None,
                    "message_id": "",
                    "message": result.get("message", ""),
                }
            except Exception as e:
                response = {
                    "status": "failed", "retcode": 34001, "data": None,
                    "message_id": "", "message": f"リクエスト操作失敗: {e}",
                }
            if response["status"] == "ok":
                self._adapter._request_ctx.pop(self._request_id, None)   # 処理後のクリア
                self._adapter._persist_ctx()
            return response
```

#### 5.3.5 バウンダリと降格

**降格の意味**：統一ストレージが利用できない（接続失敗クールダウン期のfast-fail）場合、書き込みはメモリのみに降格（WARNINGで可観測）、イベントは通常配信される。再起動後は条目が失われ、タイプ不明のフォールバック + WARNING経路をたどる。

**同等のメディア**：ビルトインORM（`request_id`主キーでテーブル作成、[データモデル層](../developer-guide/orm.md)参照）は意味的に同等で、アダプタは必要に応じて選択可能。追加のファイルや新しい依存関係は導入しない。

**マルチインスタンスの境界**：本規格はマルチプロセスインスタンスの協調をカバーしない。ErisPulseは単一プロセスマルチbotモデル（複数アカウントが同一プロセス内、リクエストは所属アカウントと天然に同側）であり、統一ストレージで再起動の意味を満たす。跨インスタンス共有（複数プロセスでアカウントを分散）が必要な場合は別途プロジェクトを立てる。

### 5.4 プラットフォームがリクエスト操作をサポートしていない場合

プラットフォームが友人リクエスト/グループ招待操作をサポートしていない場合（一部のプラットフォームはリクエストを自動処理する）、アダプタは以下のいずれかを行うことができます：

1. **`Request`内部クラスをオーバーライドしない**：基底クラスのデフォルト実装を使用し、`accept()`/`reject()`を呼び出すと`retcode=10002`を返す
2. **`request_id`を生成しない**：`request_id`を生成せず、`event.approve()`が`ValueError`を送出するようにする
3. **ログを記録する**：`_do_accept`/`_do_reject`で警告を記録し、適切なエラーコードを返す

### 5.5 まとめ：SendとRequestの並行

アダプタには2つの並行するDSL内部クラスがあり、それぞれが役割を分担しています：

```
BaseAdapter
├── Send(SendDSL)     ← メッセージ送信
│   ├── Raw_ob12()    ← 必須実装
│   ├── Text()        ← 推奨実装
│   └── Image()       ← 必要に応じて実装
│
└── Request(RequestDSL) ← リクエスト操作
    ├── accept()        ← 公開エントリーポイント（scopeゲート + タスクラッパー、オーバーライドしない）
    ├── reject()        ← 公開エントリーポイント（同上）
    ├── _do_accept()    ← 必要に応じてオーバーライド
    └── _do_reject()    ← 必要に応じてオーバーライド
```

### 5.6 アダプタ`__init__`の注意事項

`Request`内部クラスの`__init__`をオーバーライドする場合、引数を透過的に渡し、`super().__init__()`を呼び出す必要があります。詳しくは[アダプタ開発入門 - `__init__`の注意事項](../developer-guide/adapters/getting-started.md#init-の注意事項)（`Request`も同様、引数は`adapter, request_id, account_id`）を参照してください。

## 6. アダプタ実装チェックリスト

### 基本要件
- [ ] `__init__`をオーバーライドした場合、`super().__init__()`を呼び出している（Send / Requestファクトリーの初期化を確実にする）

### リクエストイベント変換
- [ ] リクエストイベントに`request_id`フィールドが含まれている（強く推奨）
- [ ] `detail_type`が`"friend"`または`"group"`に正しくマッピングされている
- [ ] `{platform}_raw`フィールドにプラットフォームの元のデータを保持している
- [ ] `request_id`の生成ルールがドキュメントに記載されている

### リクエスト操作
- [ ] `Request`内部クラスが実装されている（プラットフォームがリクエスト操作をサポートしている場合）
- [ ] `_do_accept()` / `_do_reject()`がオーバーライドされている（公開エントリーポイント`accept()` / `reject()`はオーバーライドしない——scope認証ゲートを迂回する）
- [ ] 操作は標準API応答形式を返す
- [ ] サポートしていない操作は`retcode=10002`を返す
- [ ] ネットワークエラーは`retcode=33xxx`（API応答標準に準拠）を返す

### リクエストタイプコンテキスト保持（異質なエンドポイントプラットフォーム、§5.3参照）
- [ ] リクエストイベントのエントリーポイントで`request_id → {リクエストタイプ, sub_type, group_id, アカウント}`のコンテキストを保持している
- [ ] 条目のフィールドは§5.3.3の統一条目フィールド表と一致している（`ts`タイムスタンプを含む；`request_id`は1対1対応、処理後に削除）
- [ ] `accept` / `reject`のエンドポイントルーティング順序はkwargsの明示的パラメータ > キャッシュ > フォールバックデフォルトエンドポイント + WARNING
- [ ] タイプのオーバーライドパラメータは保留名`request_type` / `sub_type` / `group_id`（`_request_type`などの非公開名は使用しない）を使用している
- [ ] キャッシュにはTTLと容量上限があり、操作が成功した後に該当条目を削除している
- [ ] 多アカウント：操作アカウントは`self.request_context.get("account_id")`から読み取っている（`Using()` > イベントチェーンのフォールバック、Sendの`send_context`と同口径）；保持されたアカウントはイベントチェーンが欠落した場合のフォールバック（例：ポーリング合成イベント、再起動後の再構築）
- [ ] 承認アカウントの解析失敗は即時失敗（34005）、デフォルトアカウントにフォールバックしない
- [ ] デフォルトは統一ストレージの単一キーのスナップショット：起動時に読み込み、イベント到着/処理後に書き込み、ストレージが利用できない場合はメモリのみに降格（WARNING）、イベントフローをブロックしない

単一のリクエストエンドポイントを持つプラットフォーム（統一`/set_request`）は保持する必要がない。本節はアダプタ実装の口径であり、`Request` DSL契約は影響を受けない。

## 7. エラーコードの拡張

リクエスト操作に関連する**アダプタ実装層**の推奨エラーコード（[API応答標準](api-response.md)§3.2に準拠し、`34xxx`プラットフォームエラーセグメントの下3桁にカスタム定義）：

| エラーコード | エラーネーム | 説明 |
|-------|-------|------|
| 34001 | Request Not Found | リクエストが存在しないまたは期限切れ |
| 34002 | Request Already Handled | リクエストは既に処理済み |
| 34003 | Request Not Supported | プラットフォームはこのタイプのリクエスト操作をサポートしていない |
| 34004 | Permission Denied | Botはこのリクエストを処理する権限がない（プラットフォームが返す） |
| 34005 | Request Account Unresolved | リクエスト所属アカウントがアカウントインスタンスに解析できない（即時失敗、デフォルトアカウントにフォールバックしない） |

> **フレームワークコードとの境界**：上記の`340xx`は**プラットフォーム/アダプタ**が返すリクエスト処理失敗です。ErisPulseフレームワークは`scope.actions`でモジュールの`request`アクションを禁止した場合、**アダプタを呼び出す前に**直接`34601`（Action Denied、[API応答標準§5.3](api-response.md#53-フレームワーク拡張返却コード34xxx-プラットフォームエラーセグメントの下3桁にカスタム定義)）を返します。これらは互いに代替ではなく、まず`34601`フレームワークゲートを通過し、次にプラットフォーム層の`340xx`エラーに到達します。

## 8. 関連ドキュメント

**リクエスト操作を実装する際に併せて参照するべきドキュメント**：
- [イベント変換標準](event-conversion.md) - 完全なイベント変換規格（`request_id`フィールド要件を含む）
- [API応答標準](api-response.md) - アダプタAPI応答形式の標準（操作返却値とエラーコード）
- [ストレージバックエンド](../advanced/storage-backends.md) - 起動後にリクエストコンテキストを永続化する必要がある場合の統一KVストレージ

**同一アダプタの他のDSL**：
- [送信メソッド規格](send-method-spec.md) - Sendクラスのメソッド命名とパラメータ規格
- [セッションタイプ標準](session-types.md) - セッションタイプの定義とマッピング関係



### API 动作标准

# ErisPulse API 動作標準

> [!TIP]
> **このドキュメントを読むタイミング**：Api DSL 標準動作（get_user_info / delete_message など）をアダプターで実装するとき、またはモジュールでプラットフォーム間でこれらの標準動作を呼び出す際に、パラメータと data フィールドを確認するときに参照してください。不要な場合はスキップしてください。

本文書では、ErisPulse アダプターにおける **OneBot12 標準 API 動作**の統一インターフェース仕様を定義し、モジュール開発者が標準インターフェースに従ってプログラミングできるようにし、アダプターがプラットフォーム固有の API にマッピングするようにします。

> **対象範囲**：OneBot12 標準動作のうち、`ApiDSL` はユーザー / グループ / チャンネル（Guild）/ メッセージ管理 / メタ（Meta）の一般的なインターフェースを強タイプメソッドとして提供します（`send_message` は `SendDSL.Raw_ob12` が担当します）。ファイルリソースの動作（upload_file / get_file）はフレームワークでデフォルトで利用可能で、§3.5 を参照してください。プラットフォーム拡張の動作は `Api.call("prefix.action", ...)` で呼び出します。規格に定義されている 31 個の動作はすべて SDK で呼び出し入口があります：ユーザー 3、グループ 6、チャンネル 12、メッセージ 2、ファイル 4、メタ動作 4；2 つの分片動作は段階ごとに Python メソッドに分割されます。入口が存在しても、具体的なアダプターがサポートしているとは限りません。`get_supported_actions` で実際の実装を確認する必要があります。

## 1. 設計背景

ErisPulse は OneBot12 をメッセージ、イベント、および動作のプロトコルベースラインとして採用し、フレームワークの利便性インターフェースと拡張を提供します。各アダプターの実際のカバレッジは個別に検証する必要があります。SDK にメソッドが存在するからといって、完全に互換性があるとは限りません。

`ApiDSL` は強タイプの標準動作メソッドを提供することで、この問題を解決します：

```
モジュールコード（クロスプラットフォーム統一）             アダプター実装（プラットフォーム固有）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  アダプター call_api / オーバーライド
adapter.Api.get_group_list()      →  アダプター call_api / オーバーライド
adapter.Api.delete_message("id")  →  アダプター call_api / オーバーライド
```

## 2. 3 層の DSL 並列構造

ErisPulse アダプターには、3 つの並列の DSL 内部クラスがあり、それぞれ異なる役割を担います：

```
BaseAdapter
├── Send(SendDSL)       ← メッセージ送信（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 要求操作（accept/reject）
└── Api(ApiDSL)          ← 標準 API 動作（ユーザー/グループ/チャンネル/メッセージ管理/ファイル/メタ）★
```

| DSL | 職責 | メソッドスタイル | 戻り値 |
|-----|------|---------|--------|
| `Send` | メッセージ送信 | チェーン + `asyncio.Task` | 標準レスポンス |
| `Request` | 要求イベント処理 | `asyncio.Task` | 標準レスポンス |
| `Api` | クエリ/管理操作 | `async` メソッド | 標準レスポンス |

## 3. 標準動作リスト

### 3.1 ユーザー関連

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 無 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 無 | `list[get_user_info 応答]` |

### 3.2 グループ関連

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 無 | `list[get_group_info 応答]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 応答]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 無 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 無 |

### 3.3 メッセージ管理

| メソッド | OB12 動作 | パラメータ | 説明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | メッセージの撤回/削除 |

> **メッセージ送信**（`send_message`）は `SendDSL` の `Raw_ob12` で処理され、`ApiDSL` には含まれません。

### 3.4 チャンネル（Guild）関連

OneBot12 チャンネル体系は 2 段階に分かれています：**チャンネル（guild）** と **サブチャンネル（channel）**。

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | 無 | `list[get_guild_info 応答]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | 無 |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info 応答]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | 無 |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info 応答]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | 無 |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info 応答]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | 無 |

> チャンネル体系とグループ（group）は互いに独立しています：Discord / QQ チャンネル / Kook などのプラットフォームはチャンネルのインターフェースを実装し、従来の QQ / WeChat はグループのインターフェースを実装します。両者は同時に存在するか、または一方のみが存在します。

### 3.5 ファイルリソース操作

> [!TIP]
> **フレームワークでデフォルトで利用可能**：`upload_file` / `get_file` はまずアダプターに透過されます。アダプターが `10002 Unsupported Action` を返した場合、フレームワークのデフォルトのファイルバックエンド（`sdk.file`、組み込みの local バックエンド）がバックアップし、ゼロ構成で送受信の閉ループが完了します。能力宣言のマーキングは不要です。アダプターが元の実装で成功を返した場合はそのまま透過され、動作は変わりません。フレームワークが発行する `file_id` は `ep:<sha256>` の形式（コンテンツアドレス、同一コンテンツは同一 id）です。`ep:` という接頭辞が付いた id は、どのアダプターであってもフレームワークが解析します。プラットフォーム固有の id は接頭辞がなく、その id を生成したアダプターに解析を依頼する必要があります。id が存在するだけで、現在のアダプターがそのリソースをダウンロードまたはアカウント間で再利用できるとは限りません。アダプターが非 `ep:` id をサポートしない場合は `10002 Unsupported Action` を返します（フレームワークはプラットフォーム id をバックアップしません）。動作は実装されているが、要求された取得方法がサポートされていない場合は、規格に従って `10004 Unsupported Param` を返します。不可アクセスの URL やパスを返してはいけません（フレームワークの local バックエンドは `path` / `data` をサポートし、URL を生成しません）。構成セクション `[ErisPulse.file]`：`enabled`（デフォルト true、false の場合はアダプターに透過）/ `dir` / `quota_mb` / `max_file_mb`（デフォルト 64.0、単ファイルサイズの上限 MB、0 = 無制限、超過は保存を拒否）/ `ttl_hours` / `cleanup_interval`（デフォルト 3600 秒、0 = 周期的なクリーンアップを無効化）/ `inbound_pin`（デフォルト false、true の場合はイベント構造時にバックグラウンドでインバウンドメディアセグメントを事前取得し、フレームワークのファイルバックエンドに保存し、`ep:` file_id を発行）。
>
> `SendDSL.File(file, filename)` は URL / パス / バイトの直送の便利なエントリポイントです（[送信メソッド規格](send-method-spec.md)を参照してください）。`upload_file` がリソース登録を完了したことを意味するわけではありません。

小ファイルの整包転送：

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（フレームワークデフォルトバックエンド）, `url`/`path`/`data` |

`get_file` の `type` が省略された場合、ソースに合わせてデフォルト値が設定されます：フレームワークの `ep:` id はデフォルトで `data`、プラットフォーム固有の id はデフォルトで `url`。明示的に `type="url"` を指定しても、`ep:` を解析しても `10004` を返します。

`upload_file` の `type` パラメータ：
- `"url"`：URL からアップロード（`url` を提供する必要あり）
- `"path"`：ローカルパスからアップロード（`path` を提供する必要あり）
- `"data"`：バイナリデータからアップロード（`data` を提供する必要あり）

#### 3.5.1 分片転送（大ファイル）

OneBot12 の `upload_file_fragmented` / `get_file_fragmented` は `stage` で段階を区別します。`ApiDSL` は同一動作の 3 段階または 2 段階を独立したメソッドに分割します（`offset` はバイトオフセット、`data` は JSON 中で Base64 です）；アダプターは実際の実装またはこれらの動作をサポートするバックエンドに委託する必要があります。SDK に段階メソッドがあるからといって、それがサポートされているとは限りません：

**分片アップロード 3 ステップ**：`prepare` → `transfer`（繰り返し各ブロック）→ `finish`

| メソッド | 対応ステージ | パラメータ | data 戻り値 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（転送期間中使用） |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | 無 |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str`（ファイル全体の検証） | `file_id` |

```python
total = os.path.getsize(path)
r = await adapter.Api.upload_file_fragmented_prepare(os.path.basename(path), total)
fid = r["data"]["file_id"]
offset = 0
with open(path, "rb") as f:
    while chunk := f.read(65536):
        await adapter.Api.upload_file_fragmented_transfer(fid, offset, chunk)
        offset += len(chunk)
sha256 = hashlib.sha256(open(path, "rb").read()).hexdigest()
await adapter.Api.upload_file_fragmented_finish(fid, sha256)
```

**分片ダウンロード 2 ステップ**：`prepare` → `transfer`（繰り返しブロック取得）

| メソッド | 対応ステージ | パラメータ | data 戻り値 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（今回のブロックのバイト） |

#### 3.5.2 プラットフォームリソース動作とメッセージ添付の境界

2 つの層は混在しない：

- **プラットフォームリソース動作**（`upload_file` / `get_file` / 分片）は、プラットフォームにリソース登録表がある場合に成立します：QQBot `file_info`、Kook リソース url、WeChat 公衆号 / 企業微信 `media_id`、Matrix `mxc://`、Yunhu `fileKey`。登録表がないプラットフォーム（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）は `10002` を返すのは意味的に正しいことで、能力不足ではありません。
- **メッセージ添付**（メディアセグメント）は各プラットフォームに存在し、形態は異なります：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。この層はフレームワーク内部の file モデルで統一されます：
  - 入力：`event.get_files()` / `event.get_file()` は任意の形態を bytes に解析し、`sdk.file.store` で `ep:`（コンテンツアドレス、重複排除、配額 / TTL / `max_file_mb` による管理）に変換します。`source_file_id` はプラットフォーム固有の値を保持します。セグメント内の URL は source メタデータとしてのみ使用されます—URL は期限切れ、認証ヘッダーが必要、または外部リンク不可であり、主なストレージとして使用されません。
  - プラットフォーム id の解析に失敗しても、セグメント内に http(s) URL がある場合は、Discord などの CDN 直リンクの場面でその URL をダウンロードします。
  - 出力：業務が `ep:` / url / path / bytes を提供し、アダプターの変換器がプラットフォームの形態にマッピングします。登録表がないプラットフォームは、直接 bytes を埋め込みます（Email の MIME添付など）。
- ファイルモデルがないプラットフォームの添付は upload / get-id プロセスを経由せず、完全に送受信されます；`10002` は添付機能の欠如を意味するわけではありません。

### 3.6 メタ（Meta）動作

メタ動作は特定のアカウントを対象とせず、`Using()` で Bot を指定する必要はありません。

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | イベントオブジェクトの配列（メタイベントを除く） |
| `get_supported_actions()` | `get_supported_actions` | 無 | `list[str]` 支援される動作名 |
| `get_status()` | `get_status` | 無 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 無 | `impl`, `version`, `onebot_version` |

### 3.7 一般的な拡張動作

| メソッド | 説明 |
|------|------|
| `call(action, **params)` | プラットフォーム拡張動作のエスケープハッチ、OB12 拡張命名規則 `{prefix}.{action}` に従います |

## 4. 使用方法

### 4.1 基本的な呼び出し

```python
from ErisPulse import adapter

# ユーザー情報を取得（クロスプラットフォーム統一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"ユーザー名: {user_name}")

# グループリストを取得
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# メッセージを撤回
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 特定の Bot アカウントを使用（複数アカウントモード）

```python
# 特定の Bot アカウントで操作を実行
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 プラットフォーム拡張動作

```python
# プラットフォーム固有の拡張動作を呼び出す（{prefix}.{action} 命名を推奨）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 イベントハンドラで使用

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # 送信者の詳細情報を取得
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"こんにちは、{user_name}！")
```

## 5. アダプター実装

### 5.1 デフォルト動作（ゼロ構成）

`ApiDSL` のデフォルト実装は、標準動作名を `endpoint` として `adapter.call_api()` に直接渡します：

```python
# ApiDSL のデフォルト実装は以下と同等です：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **アカウントフィールド**：フレームワークは、アダプター `call_api` の実際の消費方法に応じて自動的にアカウントのバインディングを調整します（標準名 `account_id`；旧名 `_account_id` は自動的に書き換えられます；関数体 `params.pop` は同様に認識されます）、消費されない場合はそのフィールドをプラットフォームパラメータに漏らさないように削除し、1 回のみ警告を表示します—消費形態は [アダプター開発 - アカウント解析](../developer-guide/adapters/core-concepts.md#アカウント解析) を参照してください。

**適用場面**：アダプターのバックエンドが OneBot12 標準動作プロトコルに準拠している場合、`call_api` は標準動作名を天然にサポートします（直接プロトコルに準拠したサービスに接続している場合）。

### 5.2 標準メソッドのオーバーライド（プラットフォーム固有 API へのマッピング）

アダプターは標準メソッドをオーバーライドして、プラットフォーム固有の API にマッピングすることができます：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 標準 API 動作実装"""

        async def get_user_info(self, user_id: str) -> dict:
            # プラットフォーム固有の API にマッピング
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # プラットフォーム側のエラー：341xx～345xx フレームワークが予約した 346xx を除く、3 桁を自前で使用
                return self._adapter.make_error(retcode=34400, message="ユーザーが存在しません")

            user = raw["data"]
            return self._adapter.make_response(
                data={
                    "user_id": str(user["id"]),
                    "user_name": user.get("nick", ""),
                    "user_displayname": user.get("display_name", ""),
                    "user_remark": user.get("remark", ""),
                },
                raw=raw,
            )

        async def get_friend_list(self) -> dict:
            raw = await self._adapter._request("GET", "/friends")
            friends = [
                {
                    "user_id": str(u["id"]),
                    "user_name": u.get("nick", ""),
                    "user_displayname": u.get("display_name", ""),
                    "user_remark": u.get("remark", ""),
                }
                for u in raw.get("data", [])
            ]
            return self._adapter.make_response(data=friends, raw=raw)
```

### 5.3 対応していない動作

アダプターがオーバーライドしていない標準メソッドはデフォルト実装（`call_api` に委譲）に従います。もし `call_api` でもその動作に対応していない場合は、標準エラー応答を返します：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"対応していない動作: {endpoint}")
    # ... プラットフォーム API 呼び出し
```

モジュール開発者は、返り値の `retcode` で対応しているか判断できます：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("このプラットフォームは友達リストの取得に対応していません")
```

## 6. 応答形式

すべての `ApiDSL` メソッドは、標準 API 応答形式を返します（[API 応答標準](api-response.md)を参照してください）：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": { ... },
    "message_id": "",
    "message": "",
    "myplatform_raw": { ... }
}
```

> **注意**：情報取得系の動作の `message_id` は空文字列です（送信系の動作のみ `message_id` が付与されます）。

## 7. SendDSL / RequestDSL との関係

| 場面 | 使用する DSL | 例 |
|------|---------|------|
| メッセージ送信 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 承認/拒否リクエスト | `Request` | `adapter.Request("req_id").accept()` |
| ユーザー/グループ情報取得 | `Api` | `adapter.Api.get_user_info("123")` |
| メッセージ撤回 | `Api` | `adapter.Api.delete_message("msg_id")` |
| グループ退出 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. アダプター実装チェックリスト

### 標準動作
- [ ] `call_api` が標準動作名を処理できる（または `ApiDSL` メソッドをオーバーライド）
- [ ] 対応していない動作は `retcode=10002` を返す
- [ ] 返り値は標準 API 応答形式に従う
- [ ] `data` フィールドは OB12 標準定義のフィールドを含む
- [ ] チャンネルプラットフォームは `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel` を実装する
- [ ] OneBot12 実装要件に従って標準メタ動作を提供する；`get_latest_events` は HTTP 通信方式で必須
- [ ] `get_supported_actions` の data は動作名の配列であり、実装済みのすべての動作を列挙する（`get_latest_events` は含まれない）、SDK メソッドのリストではない
- [ ] ファイル動作の対応状況、取得方法、および file_id の有効範囲が説明されている；直送 `SendDSL.File` はファイルリソース動作が実装された証拠とはならない

### 拡張動作
- [ ] プラットフォーム拡張動作は `{prefix}.{action}` という命名を使用
- [ ] 拡張動作のパラメータと応答は OB12 動作のリクエスト/応答構造に従う

## 9. 関連ドキュメント

**Api DSL の返り値を実装する際に併せて参照**：
- [API 応答標準](api-response.md) - アダプター API 応答形式の標準

**同じアダプターの他の DSL**：
- [送信メソッド規格](send-method-spec.md) - Send クラスのメソッド命名とパラメータの規格
- [リクエスト操作規格](request-action-spec.md) - Request DSL の使用方法

**イベント側の関連**：
- [イベント変換標準](event-conversion.md) - イベント形式とメッセージセグメントの標準



### 标准动作覆盖对照

# OneBot12 標準アクションアダプタ上書き対照表

> [!TIP]
> **この文書を読むタイミング**：モジュールが標準アクション（`get_group_member_list` / `upload_file` など）をプラットフォーム間で呼び出す場合、対象のアダプタがそのアクションをサポートしているか、サポートしていない場合にどのような値を返すかを確認する必要があるとき。または、アダプタの標準アクション上書きのレビュー、特定の unsupported リストを照合する際に本文を参照する。必要がない場合はスキップしてください。

本文は、[API アクション標準](api-action-spec.md)の 31 個の標準アクションが各公式アダプタに対して静的監査した結果を示しています。各アダプタの `Core.py` の `call_api` ルーティング、`Api` 内部クラスの上書き、および 10002 集合を読み取り、判定を行いました。**監査時点：2026-12-11**、各アダプタのリポジトリの当時のソースコード（バージョンは[略語対照](#アダプタ略語対照)を参照）に基づいています。アダプタは継続的に更新されるため、実行時のサポート性は `get_supported_actions` と実際の `retcode` の返り値によって判断してください。

## 図例

| マーク | 意味 |
|------|------|
| **N** | ネイティブ実装：`Api` がカバーする、または `call_api` ルートがプラットフォーム API にマッピングされる（`send_message` は `Send.Raw_ob12` を経由）、プラットフォームの機能は公開文書に従っており、またはアダプタのローカル動作 |
| **P** | 透かし転送：アクション名をそのままプロトコルサービスに転送し、プロトコルに従ってサポートが期待できる（OB12 サービスには全部 31 動作が期待できる；OB11 サービスは同名のアクションのみ） |
| **U** | 不支持：アダプタが明示的に `10002` を返す、または実装がなくプロトコルの期待もない（一部の未実装アクションは原始エンドポイントに転送され、実際にはプラットフォームのエラーコードとなる、[一般的な注記](#一般的な注記)を参照） |
| **?** | 核査不能：アダプタに実装コードまたは透かし経路があるが、プラットフォーム / サービスには公開文書がなく、実際の可用性を核査できない（[公開文書のないプラットフォーム](#公開文書のないプラットフォーム)を参照） |

`†` は、署名が標準から逸脱している（追加のコンテキストパラメータが必要）ことを示し、[署名逸脱注記](#署名逸脱注記)を参照。

## カバレッジマトリクス

行 = 31の標準アクション（カテゴリ別にグループ化）、列 = アダプタの略称。`send_message` 行は、標準エントリ `Send.Raw_ob12` に基づいて判定されます。

| アクション | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **ユーザー（3）** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **グループ（6）** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **メッセージ（2）** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **チャンネル（12）** | | | | | | | | | | | | | | | | | | | | |
| `get_guild_info` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_guild_name` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_info` | U | P | ? | N | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_list` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_guild` | U | P | ? | N | U | U | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_info` | U | P | ? | N | N | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_channel_name` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_info` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_list` | U | P | ? | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_channel` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **ファイル（4）** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **メタ（4）** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## 适配器略称一覧

| 略称 | 适配器リポジトリ | 審査済みバージョン |
|------|-----------|---------|
| OB11 | ErisPulse-OneBotAdapter | 4.6.6 |
| OB12 | ErisPulse-OneBot12Adapter | 4.6.4 |
| SL | ErisPulse-SnowLumaAdapter | 0.3.7 |
| DC | ErisPulse-DiscordAdapter | 4.4.7 |
| Kook | ErisPulse-KookAdapter | 4.3.11 |
| QQ | ErisPulse-QQBotAdapter | 5.3.8 |
| Oopz | ErisPulse-OopzAdapter | 0.1.4 |
| TG | ErisPulse-TelegramAdapter | 4.3.7 |
| MX | ErisPulse-MatrixAdapter | 4.6.6 |
| YH | ErisPulse-YunhuAdapter | 4.6.7 |
| YHU | ErisPulse-YunhuUserAdapter | 4.6.3 |
| BILI | ErisPulse-BilibiliAdapter | 0.3.4 |
| Allons | ErisPulse-AllonsAdapter | 4.3.6 |
| WeCom | ErisPulse-WeComAdapter | 0.1.5 |
| MP | ErisPulse-WechatMpAdapter | 4.3.5 |
| Email | ErisPulse-EmailAdapter | 4.3.5 |
| MC | ErisPulse-MinecraftAdapter | 0.1.4 |
| Term | ErisPulse-TerminalAdapter | 1.2.3 |
| SB | ErisPulse-SandboxAdapter | 4.2.6 |
| WH | ErisPulse-WebhookAdapter | 4.3.3 |

## 一般注記

- **ファイル操作の U は呼び出しの失敗を必ずしも意味しない**：`upload_file` / `get_file` / 2 つの断片操作が `10002` を返した場合、フレームワークはデフォルトのファイルバックエンド（`sdk.file`）でバックアップし、`ep:` プレフィックス付きの file_id を発行する。マトリックスはアダプタ層の動作を記録する。プラットフォームのネイティブ ID は `ep:` プレフィックスを持たず、フレームワークはバックアップしない。詳細は [API 動作標準 §3.5](api-action-spec.md#35-ファイルリソース操作) を参照。
- **U の2つの表現**：Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH は、未実装の操作に対して明示的に `10002` を返す。DC / TG / MX / WeCom / MP / YH の一部の未実装操作（下表に個別に記載）は、元のエンドポイントを透過し、実際には `34100` などのプラットフォームのエラーコードを返す。モジュールは `retcode == 10002` を基準にサポートを判断し、透過失敗も利用できない。
- **断片操作は基本動作名でルーティングされる**：`ApiDSL` の段階メソッド（prepare / transfer / finish）は `upload_file_fragmented` / `get_file_fragmented` 動作名に `stage` パラメータを追加して `call_api` を呼び出し、マトリックスは基本動作名で判定する。
- **OB11 の P は OB11 同名の動作に限る**（`get_friend_list` / グループ 5 個 / `get_status`）：data は OB11 協定のフィールドであり、OB12 標準フィールドに統一されていない。OB12 固有の動作名（チャンネル 12、`get_file`、断片 2、`get_latest_events`、`get_supported_actions`、`get_version`）は OB11 協定に対応せず、標準 OB11 サーバーはサポートしないエラーを返し、U と記録する。

## 各家 unsupported 摘要と注記

### OB11（OneBot11）

- N マッピング: `get_self_info`→`get_login_info`、`get_user_info`→`get_stranger_info`、`delete_message`→`delete_msg`、`leave_group`→`set_group_leave`、`send_message`→`send_msg`；`upload_file` には `group_id` / `user_id` が必要（†）。
- U（18）: チャンネル 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`——動作名は OB11 サーバに透かし、プロトコルに該当するものはない。

### OB12（OneBot12）

- 31 動作すべて P: 動作名は OB12 サーバにそのまま転送され、実際の対応は接続しているサーバの実装による。

### SL（SnowLuma）

- 31 動作すべて ?: 機制は OB11 プロトコルの透かし + 5 つの標準マッピング（OB11 と同じ）+ `upload_file` には `group_id` / `user_id` が必要（†）；SnowLuma サーバの実装は公開文書がないため、利用可能性は検証不能。

### DC（Discord）

- 明示的 10002: `set_guild_name`、`get_guild_member_list`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、ファイル 4。
- 透かし失敗（34100）: `get_friend_list`、グループ 6、`set_channel_name`、`get_latest_events`。
- `get_guild_info` / `get_guild_list` の data には旧 `group_*` フィールドも保持；`get_channel_info` は旧単引数シグネチャに互換。

### Kook

- U（17、すべて明示的 10002）: `get_friend_list`、グループ 6、`get_guild_member_info`、`get_guild_member_list`、`set_guild_name`、`leave_guild`、`get_channel_member_info`、`set_channel_name`、`leave_channel`、分片 2、`get_latest_events`。
- `upload_file` は `asset/create` を経て、file_id はリソース URL；`get_file` は http(s) file_id のみ解析（URL またはダウンロードバイトを返す）、その他の id は 10002 を返す。
- `get_channel_list` の `joined_only=True` は 10004 を返す。

### QQ（QQBot）

- U（12）: `get_user_info`、`get_friend_list`、`get_group_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_channel_member_info`、`get_channel_member_list`、`get_file`、`get_file_fragmented`、`get_latest_events`（イベント履歴はキャッシュしない）。
- `upload_file` / 分片アップロードには `target_type` + `target_id`（†、`group_id` / `user_id` と互換）が必要；file_id はプラットフォームの `file_info`（TTL付き）、同一ターゲットの豊富なメディア送信にのみ使用可能；QQ 開放プラットフォームにはファイルダウンロードインターフェースがないため、`get_file` は明示的 10002。
- `leave_channel` は `DELETE /channels/{channel_id}` にマッピング。

### Oopz

- ?（12）: 原生ルーティング `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`、`get_group_list`、`get_guild_info`、`get_guild_list`、`get_channel_list`、`delete_message`、`get_file`、`leave_guild`、および `send_message`（Send DSL）。
- U（16）: `get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_guild_member_info`、`get_guild_member_list`、`get_channel_info`、`set_channel_name`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、`upload_file`、分片 2、`get_latest_events`。
- `call_api("send_message")` は明示的 10002、送信は Send DSL を経る；元動作 3 はローカルステータス（N）。

### TG（Telegram）

- 明示的 10002: `get_friend_list`、`get_group_list`、`upload_file`、分片 2。
- 透かし失敗（34100）: `get_group_member_list`、`set_group_name`、チャンネル 12、`get_latest_events`。
- `get_file` は `getFile` + ファイルダウンロードを経る；`get_user_info` / `get_group_info` は `getChat` を経る。

### MX（Matrix）

- 明示的 10002: `get_friend_list`（プロトコルにフレンド概念がない）、分片 2。
- 透かし失敗（34100）: チャンネル 12、`get_latest_events`。
- `upload_file` はコンテンツリポジトリにアップロードされ、`mxc://` file_id が返る；`get_file` はバイトをダウンロード、`type=url` は 10004 を返す。

### YH（云湖 Bot）

- 明示的 10002: `get_friend_list`、`get_group_list`、`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、分片 2。
- 透かし失敗（34100）: チャンネル 12、元動作 4（`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` はいずれも実装されていない）。
- 情報取得（`get_self_info` / `get_user_info` / `get_group_info`）は非公式公開 Web API を経る；`delete_message` には `chat_id` / `chat_type`（†）が必要；`get_file` は CDN からダウンロード（Referer 盗難防止）、`call_api` パスは base64 を返す。

### YHU（云湖用户端）

- ?（5）: `get_self_info`、`get_group_info`、`get_group_member_list`、`delete_message`（†）、`send_message`（Send DSL）。
- U（23）: `call_api` は `/send`、`/edit`、`/recall` などのプラットフォームエンドポイントのみルーティング、他の標準動作名は明示的 10002；`get_user_info` は実装されていない（プラットフォーム拡張では `get_user` に）。
- 元動作 3 はローカルステータス（N）；`get_group_member_list` にはオプション拡張パラメータ `keywords` が付く。

### BILI（Bilibili）

- ?（3）: `get_self_info`、`get_user_info`、`send_message`。
- U（25）: 他の動作は `call_api` で 10002 を返す。
- 元動作 3 はローカル実装（N）；`get_status` の data は `{"status": "ok"}`、`good` / `bots` は含まれない。

### Allons

- ?（2）: `send_message`（Send DSL）、`delete_message`。
- U（29）: 他の標準動作名（元動作 3 を含む）は明示的 10002、HTTP パスに透かししない。

### WeCom（企业微信）

- U（23）: `get_friend_list`、グループ 6、`delete_message`、チャンネル 12、`get_latest_events` はエンドポイント透かし（34100）；分片 2 は明示的 10002。
- `upload_file` / `get_file` は `media/upload` / `media/get`（一時素材 `media_id`）を経る。

### MP（微信公众号）

- U（24）: `get_user_info`、`get_friend_list`、グループ 6、`delete_message`、チャンネル 12、`get_latest_events` はエンドポイント透かし（34100）；分片 2 は明示的 10002。
- `upload_file` / `get_file` は一時素材 `media_id` を経る；認証されていない番号はプッシュ制限（受動的返信の上下文外は 10003 を返す）。

### Email / MC（Minecraft）/ SB（Sandbox）/ WH（Webhook）

- 四社同構: N = `get_self_info`、`send_message`、元動作 3；他の 26 動作は U（`call_api` で 10002 を返す）。
- MC の `send_message` は RCON を経る、text 段のみ（空メッセージ / 不正な target_id は 10002 を返す）；プラットフォーム拡張 `get_player_list` / `exec`。
- WH の `send_message` は `outgoing_url` の設定が必要、未設定は 10002 を返す。

### Term（Terminal）

- N（8）: `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_list`（常に空リスト）、`send_message`、元動作 3。
- U（23）: `get_group_info`、`get_group_member_info`、`get_group_member_list`、`delete_message` は明示的 10002；`set_group_name`、`leave_group`、チャンネル 12、ファイル 4、`get_latest_events` は 10002 を返す。

## 公開文書のないプラットフォーム

以下のプラットフォーム / サーバーには公開 API 文書が存在せず、Matrix でそのプラットフォームの動作に依存するセルは ? と記載されています（アダプター側の実装コードは対応する `Core.py` で確認できますが、機能の可用性は公開文書に基づいて検証できません）：

| プラットフォーム | ? 範囲 | 説明 |
|------|--------|------|
| SnowLuma | 全部 31 | OB11 プロトコルの透過 + 標準マッピング、サーバー側実装には公開文書がありません |
| Oopz | 12 個のネイティブルートアクション + send_message | プライベート Web API |
| Allons | send_message、delete_message | プライベート HTTP API |
| Bilibili IM | get_self_info、get_user_info、send_message | IM の送受信には公開文書がありません |
| YunhuUser | get_self_info、get_group_info、get_group_member_list、delete_message、send_message | ユーザー側プロトコルには公開文書がありません |

これらの U セルはアダプターの明示的な動作（10002）であり、文書の欠如に影響されません。また、ローカルメタアクション（N）もプラットフォーム機能に依存しません。

## 署名の逸脱メモ

| アダプタ | 動作 | 逸脱 |
|--------|------|------|
| YH | `delete_message` | `chat_id`、`chat_type`（`group` / `user`）をキーワード引数で必要とし、欠落すると 10003 を返す |
| YHU | `delete_message` | `chat_id`、`chat_type`（int）を位置引数で必要とし、標準的な単引数呼び出しは成立しない |
| OB11 / SL | `upload_file` | `group_id` または `user_id`（`upload_group_file` / `upload_private_file` にマッピング）が必要で、欠落すると 10003 を返す |
| QQ | `upload_file` | `target_type`（user / group）+ `target_id`（`group_id` / `user_id` に互換）が必要で、欠落すると 10003 を返す |
| YHU | `get_group_member_list` | 任意パラメータ `keywords`（検索フィルタ）が追加で利用可能 |



====
生态模块
====


### ErisPulse-App 安装与使用

# ErisPulse-App

> [!TIP]
> **このドキュメントを読むべきとき**：スマートフォンやパソコン上でグラフィカルインターフェースを使ってボットインスタンスの作成・実行・管理を行いたい場合——ターミナルに触れず、Python 環境も別途インストールせずに済むようにしたいときに読んでください。不要な場合はスキップしてください。

[ErisPulse-App](https://github.com/ErisPulse/ErisPulse-App) は ErisDev が直接メンテナンスしている**公式マルチプラットフォームクライアント**（Android / Windows / Linux / macOS すべてリリース済み）です。
完全にネイティブなグラフィカル管理インターフェースを提供し、スマートフォンやパソコン上で複数のボットインスタンスを作成・実行・管理できます。
ターミナルも、Python 環境の別途インストールも不要です。

> [!IMPORTANT]
> ErisPulse-App は**スタンドアロンでインストールするクライアントプログラム**であり、`epsdk install` でインストールするモジュールではありません。
> Python ランタイムと ErisPulse SDK が内蔵されており、インストールするだけで使用可能——**スマートフォン上でも直接実行できます**。

## 機能の概要

- **複数インスタンス管理**：複数のインスタンスを作成 / 起動 / 停止 / 削除、ポートとアクセストークンは自動割り当て、新規環境または既存環境のクローンが可能
- **概要ダッシュボード**：アダプター / モジュール / オンラインのロボット / イベント総数の統計、CPU / メモリ使用量のアラート色変更
- **モジュールストア**：検索とタグによる絞り込み、ワンクリックでのインストール / アップグレード / アンインストール、指定バージョンのインストール、pipのミラーソースとGitパッケージのサポート
- **イベントストリーム + イベントビルダー**：リアルタイムのイベント表示、可視化されたテストイベントの構築とアダプターへの送信
- **監視**：ログ / ライフサイクル / 審計の三合一ビュー
- **コマンド管理**：プレフィックスとエイリアスなどのグローバル設定、起動 / 停止とプラットフォームのホワイトリスト / ブラックリスト
- **ロボットの概要 / 設定 / ファイル管理**：ネイティブインターフェースでインスタンスを直接操作
- **バックグラウンド常駐**：Androidのフォアグラウンドサービスによる保活；Windowsではシステムトレイに最小化、ウィンドウを閉じてもインスタンスを中断しない
- **モジュール動的ウィンドウ**：モジュールが登録したページは自動的にサイドナビゲーションに表示（ダッシュボードと同じグループ）、クリックで直ちにアクセス

## サポート対象プラットフォーム

すべてのプラットフォームのインストーラーは [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) からダウンロードできます。必要に応じて選択してください：

| プラットフォーム | インストールパッケージ | 説明 |
|------|--------|------|
| Android | `online-*.apk` / `offline-*.apk` | **スマートフォンで直接実行**、PCは不要 |
| Windows | `windows-x64-setup.exe` / `windows-x64.zip` | インストール版 / インストール不要版 |
| Linux | `linux-x64.tar.gz` | 解凍後すぐに使用可能 |
| macOS | `macos-arm64.zip` | Apple Silicon（arm64） |

Flutter コードベースで全プラットフォームをカバーしています。

## インストール方法（Android / スマートフォンで直接実行）

GitHub Releases から APK をダウンロードしてインストールしてください。2 種類のビルドがあります。

| ビルド | 実行時イメージ | 適用場面 |
|------|-----------|---------|
| `erispulse-app-online-*.apk` | 初回起動時にダウンロード | インストールパッケージが小さく、ネットワーク環境が良い場合に適しています |
| `erispulse-app-offline-*.apk` | APK に事前にパッケージ化 | オフラインで自己完結、インストール後にインターネット接続が不要です |

どちらのビルドもインストール手順は同じです。

1. APK をダウンロードしてインストールし、起動時に通知権限を許可してください（バックグラウンドサービスの維持に使用します）
2. ホーム画面に初期化の横長バナーが表示されたら、実行をクリックして最初の初期化を実行してください（進行状況とログの表示が可能です）
3. インスタンスを作成して起動します
4. App 内の管理画面でアダプタとモデルの API キーを設定します

> オフラインパッケージは自己完結型です。インストール後はネットワーク接続が不要です。初回起動時のダウンロードが遅いまたは不安定な場合は、設定ページでダウンロードソースをミラー（ghfast / gh-proxy）に切り替えてください。

### インストール方法（デスクトップ版：Windows / Linux / macOS）

1. [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) から対応するプラットフォーム用のインストールパッケージをダウンロードしてください。
   （Windows は `setup.exe` または無印の `zip`、Linux は `tar.gz`、macOS は `zip`）
2. インストールして起動します
3. ウェルカムページでインストールする ErisPulse SDK のバージョンを選択してください（デフォルトは最新版です）
4. インスタンスを作成して起動します

---

## 動作原理

```
┌────────────────────────────────────────────────────┐
│  ErisPulse-App (Flutter)                            │
│                                                    │
│  ネイティブ UI ── Dashboard REST / WS API          │
│       │                                            │
│       ├── Android：フォアグラウンドサービス + proot + Ubuntu rootfs│
│       │        + Python + ErisPulse インスタンス     │
│       └── デスクトップ版：内蔵 Python + 直接プロセス管理 │
└────────────────────────────────────────────────────┘
```

- **Android**：インスタンスは、フォアグラウンドサービス（background isolate）によってホストされる proot（ユーザースペース chroot）内で実行されます。UI が閉じても、ロボットは継続的に動作し、クラッシュした場合は自動的に再起動します。
- **デスクトップ版**：インスタンスは、App の直接の子プロセスとして実行されます。Windows では、システムトレイに最小化して常駐（ウィンドウを閉じてもインスタンスは中断されません）。App の再起動後は、まだ実行中のインスタンスの管理を自動的に復元し、終了時にはすべてのインスタンスを一括して停止します。
- すべてのプラットフォームのネイティブ UI は、`127.0.0.1:<port>/Dashboard/*` の REST / WebSocket API を介してインスタンスと通信し、[ErisPulse-Dashboard](dashboard.md) と同じ API を共有します。

## SDKとの関係

- Appに埋め込まれたErisPulse SDK：Android用はUbuntuイメージにパッケージ化され、デスクトップ用はPyPIからインストールされます
  （歓迎ページでバージョンを選択可能、デフォルトは最新版）
- App内のインスタンスとコマンドライン`epsdk`で作成されたインスタンスは同等であり、同じモジュール/アダプタを使用できます
- モジュール開発者は[Dashboardウィンドウ登録API](dashboard.md)を使用してカスタムページを登録できます：
  ウィンドウは自動的にAppのサイドナビゲーションに表示され（Dashboardと同じグループに分類）、クリックすると対応するページがレンダリングされます

---

## 次のステップ

- **デスクトップ / サーバー上でブラウザを使って管理**：[ErisPulse-Dashboard](dashboard.md)（App と同一の API とウィンドウグループを共有）
- **最初のプラットフォームに接続**：App 内蔵の管理画面で設定が完了でき、各プラットフォームの詳細は[プラットフォーム特性一覧](../platform-guide/README.md)を参照
- **コマンドラインに慣れている方へ**：App 内のインスタンスは `epsdk` で作成したものと完全に同等です。[クイックスタート](../quick-start.md)から始めてください



### 工作台使用指南

# ErisPulse ワークベンチ

> [!TIP]  
> **この記事を読む必要があるとき**：モジュールやアダプターをモジュールストアに提出する場合、モジュールに `plugin-xxx.erisdev.com` のウェブサイトアドレスを申請する場合、スクリプトや CI を使ってモジュールを自動的に提出する場合、または自分のウェブサイトに「ErisPulse アカウントでログイン」をサポートする場合に読んでください。必要なければ飛ばしてください。

[ErisPulse ワークベンチ](https://workbench.erisdev.com/) はエコシステムの**統一されたアカウント管理とクリエイター用バックエンド**です。1 つのアカウントでモジュールストア、ホスティングドメイン、およびオープンインターフェースを一括管理できます。これは純粋なオンラインサービスであり、**パッケージをインストールする必要はありません**——ウェブページを開き、ログインするだけで使用できます。

```text
GitHub / Codeberg / 雲湖 / 電子メールアドレスでログイン
            │
            ▼
      ErisPulse アカウント ──── 二段階認証（オプション）
            │
   ┌────────┼─────────────┬──────────────┐
   ▼        ▼             ▼              ▼
モジュール管理   ホスティングドメイン      アクセストークン      OAuth アプリ
（ストア）  （ウェブサイトアドレス）  （スクリプト/CI）  （サードパーティログイン）
```

## ログインとアカウント

ワークベンチは4種類のログイン方法をサポートしており、設定されていないログイン方法はログインページに表示されません。

| 方法 | 適用される場面 |
|------|---------|
| GitHub | GitHubにモジュールのコードをホストしている開発者 |
| Codeberg | Codebergにモジュールのコードをホストしている開発者 |
| 雲湖 | 雲湖プラットフォームを使用しているユーザー |
| メールアドレス | 上記のアカウントを持たないユーザー：ユーザー名 + メールアドレス + パスワード、登録時にメールで受け取った6桁の認証コードを入力する必要があります |

> [!NOTE]
> 同一アカウントは「個人情報」ページで複数のログインIDをバインドできます。異なるログイン方法でログインした後にバインドすることで、次回はいずれの方法を使っても同じアカウントにログインできます。

**二段階認証**：「個人情報」ページで、動的口令（TOTP）に基づく二段階認証を有効化できます。任意の認証アプリでQRコードをスキャンするだけで有効化できます。有効化後、ログインやモジュールの削除、ドメインの削除などの機密操作を行うには動的コードの入力が必要です。

> [!WARNING]
> 動的口令の秘密鍵は**有効化時に一度のみ表示されます**。秘密鍵を失うとログインできなくなるため、必ず安全に保管してください。

---

## モジュール管理

モジュールストアに収録されているすべてのモジュールとアダプターは、ワークベンチで管理されます。

### モジュールの登録

1. 左側のメニューから「新規モジュールの登録」に進みます。
2. フォームを記入します：

| 項目 | 説明 |
|------|------|
| 名前 | モジュール名。entry-point のキー名と一致する必要があります |
| タイプ | `module`（機能モジュール）または `adapter`（アダプター） |
| PyPI パッケージ名 | 例: `ErisPulse-MyModule` |
| 説明 | 10 文字以上 |
| 作者 | ストアに表示される作者名 |
| 仓库アドレス | `github.com` または `codeberg.org` 上のリポジトリ |
| カテゴリ | ツール / 娯楽 / 管理 / 通知 / AI / プラットフォーム / 分析 |
| タグ、多言語、最低 SDK バージョン | 任意 |

3. 提出後、モジュールインデックスリポジトリから配信され、**通常数分以内**にストアに表示されます。

新しく提出されたモジュールは初期状態で「未検証」です。これは公式の審査を通過していないことを意味し、ユーザーがインストールする際にリスク警告が表示されます。審査が通過すると「検証済み」に変更されます。

### 編集と一括操作

「モジュールリスト」から自分のモジュールの詳細ページに移動すると、説明、リポジトリアドレス、カテゴリ、タグなどのすべてのメタデータを変更したり、モジュールのアイコンをアップロードしたりできます。また、複数選択モードを有効にして、複数のモジュールに対して**一括認証 / 認証解除 / 削除**を行うことも可能です（一括操作では、一度だけ動的コードを入力する必要があります）。

### 所有権の認領

モジュールストアに既に存在しているが、あなたが登録していないモジュール（例：初期段階で他人が代わりに登録した場合）は、自分のアカウントに認領することができます。

- **自動認領**：モジュールリポジトリと同じ GitHub / Codeberg アカウントでログインすると、システムがリポジトリの所有者が一致していると認識し、自動的に認領されます。
- **手動認領**：モジュールの詳細ページで「このモジュールを認領する」をクリックし、理由を記入して管理者による審査を経て移転されます。

## 所有ドメイン

登録された各モジュールは、`plugin-モジュール名.erisdev.com` の形式で、モジュールのホームページ、ドキュメント、またはデモサイトを配置するための無料のウェブサイトアドレスを申請できます。

| 制限 | 数値 |
|------|------|
| 各モジュール | 2 個のドメイン |
| 各アカウント | 10 個のドメイン |
| 検証が完了していない場合 | 7 日後に解放され、ドメインは他の人に再申請される可能性があります |

### 4 つの接続方法

| 方法 | 使用方法 | 適合 |
|------|--------|------|
| **リポジトリブランチ**（推奨） | リポジトリのアドレスとブランチ名を入力し、ワークスペースがそのブランチの静的ファイルを直接読み取ります | サイトのソースコードがモジュールのリポジトリにあり、プッシュするだけで更新されます |
| **リダイレクト** | そのドメインにアクセスすると、指定した `https://` アドレスに 301 リダイレクトされます | 既に独自のウェブサイトがあり、ただ良い記憶の入口が欲しい場合 |
| **独自サーバー** | CNAME / A / AAAA レコードを追加し、独自のサーバーに指向します | 自分でサイトをデプロイしている場合 |
| 静的サイトのアップロード | zip パッケージをアップロードし、プラットフォームのオブジェクトストレージでホストします | 一時的にテスト版のみ、全面公開はされていません |

「リポジトリブランチ」のブランチ名はデフォルトで `ep-site` です。これは、サイトのブランチ名として一般的に使われる名前です。サイトのファイルをこの独立したブランチに配置することを推奨します。これにより、メインブランチのコードが汚染されません。

### 申請プロセス

1. 左側の「所有ドメイン」に進み、ドメインを割り当てたいモジュールを選択します（自分の名義のモジュールのみ選択できます）
2. プレフィックスを入力し、入力時に即時利用可能かどうかをチェックします。プレフィックスは小文字のアルファベット、数字、および中央のハイフンのみを許可します
3. 接続方法を選択し、対応する情報を入力して、申請します

**審査ルール**：各モジュールの**最初のドメインは直接有効になります**。2 番目以降のドメインは管理者の審査が必要で、審査結果はメールで通知されます。

### 所有権の検証

ドメインが自分のリポジトリやサーバーに属していないことを防ぐために、「リポジトリブランチ」と「独自サーバー」の 2 つの方法では所有権の検証が必要です：

| 方法 | 検証方法 |
|------|---------|
| リポジトリブランチ | そのブランチのルートディレクトリに `erisdev-site-verify.txt` というファイルを置き、ワークスペースから提供された検証コードを記述します |
| 独自サーバー | あなたのサーバー上に `/.well-known/erisdev-verify.txt` を提供し、上記と同じ内容を記述します |

ファイルを配置した後、ワークスペースに戻って「所有権検証完了」をクリックします。検証が完了する前は、そのドメインにアクセスすると「所有権検証を待っています」という表示ページが表示されます。

### 管理操作

各ドメインのカードには以下のような操作が可能です：

- **一時停止 / 再開**：一時停止すると、アクセス時に「サイトは一時停止されています」と表示され、コンテンツは保持されます
- **削除**：そのドメインとすべてのホストされたリソースを解放し、動的コードを入力する必要があります
- **リポジトリやブランチの変更**：変更後、再検証状態に戻り、再検証することで有効になります

## オープンインターフェース

ワークベンチは、OAuth 2.0 認証サーバとしても機能し、外部に以下の 2 つの機能を提供します。

### アクセストークン

スクリプトや CI でワークベンチの API を呼び出す場合（例：モジュールの自動提出）には、アカウントのパスワードの代わりにアクセストークンを使用します。

1. 「オープンプラットフォーム → アクセストークン」に進み、名前を入力して「トークン生成」をクリックします。
2. トークンの形式は `epat_` + 40 文字の 16 進数です。**生成時に一度だけ表示されます。**
3. リクエストでは、`Authorization: Bearer epat_…` ヘッダーにトークンを含めます。

各アカウントは最大 10 個のトークンを持つことができます。2 段階認証を有効にしたアカウントは、「動的コード不要」にチェックを入れることができます。これにより、このトークンを使ってセンシティブな API を呼び出す際、動的コードの入力を不要とします。CI の自動化に適しています。

> [!TIP]
> リクエスト本文は UTF-8 エンコードの JSON でなければなりません。Windows ターミナルのデフォルトは GBK です。このため、直接 Chinese 文字を送信するとサーバ側で拒否されます。`chcp 65001` を実行するか、リクエスト本文をファイルに保存して `curl --data-binary @body.json` を使用して送信してください。

### OAuth アプリケーション

独自のウェブサイトやツールに「ErisPulse アカウントでログイン」をサポートさせたい場合：

1. 「オープンプラットフォーム」に進み、アプリケーションを登録します。名称とコールバック URL（複数指定可能）を入力します。
2. `client_id` と `client_secret` を取得します。**秘密鍵は一度しか表示されません。** いつでもリセットできます。
3. 標準の OAuth 2.0 認可コードフローに従って接続します：

| エンドポイント | 用途 |
|------|------|
| `/oauth/authorize` | ユーザーに認可を促す |
| `/oauth/token` | 認可コードからトークンを取得 |
| `/api/userinfo` | トークンを使ってユーザー情報を取得（メールアドレスは含まれません） |

各アカウントは最大 5 個のアプリケーションを登録できます。

## その他のページ

- **エコシステム動向**：ErisPulse メインリポジトリとモジュールインデックスリポジトリのバージョンリリースとイシューをまとめたもの
- **使用ドキュメント**：ワークベンチに内蔵された使用説明書。本文の内容に対応し、5か国語をサポートしています。

## よくある質問

### モジュールを提出した後、すぐにストアに表示されないのはなぜですか？

モジュールの収録はモジュールインデックスリポジトリから非同期で配信され、通常数分以内に有効になります。モジュールリストで操作ステータスを確認し、「適用済み」が表示されていれば成功です。

### ドメインの検証が一向に通らないのはなぜですか？

検証ファイルの**パスと内容**がワークベンチで表示されているものと完全に一致しているか確認してください（パスは大文字小文字を区別し、内容に余分な空白や改行がないようにしてください）。リポジトリのブランチ方式では、ファイルが**入力したブランチ**上にあるかも確認してください。

### ドメイン申請後、どのくらいで有効になりますか？

「リポジトリのブランチ」と「リダイレクト」の場合は、検証が通った後は即座に有効になります。「独自サーバー」の場合は、DNSレコードがグローバルに伝播するのを待つ必要があります。通常数分です。

## 次にやること

- **モジュールを PyPI に公開する準備をする**：[公開とモジュールストアのガイド](../developer-guide/publishing.md)（API を使用した完全な例付き）
- **公開可能なモジュールがまだない**：[モジュール開発の入門](../developer-guide/modules/getting-started.md)
- **ストアにどんなモジュールがあるか知りたい**：[エコシステムの概要](README.md)



### Dashboard 使用与视窗注册

# ErisPulse-Dashboard

> [!TIP]
> **このドキュメントを読むべきとき**：Web画面でボットを視覚的に管理したい場合（モジュールの有効化・無効化、設定編集、ログ閲覧、イベントストリームの監視など）、または自分のモジュール用のDashboard管理ページを登録したい場合にお読みください。必要ない場合はスキップして構いません。

[ErisPulse-Dashboard](https://pypi.org/project/ErisPulse-Dashboard/) はErisDevが直接メンテナンスする**Web管理パネルモジュール**で、ErisPulseに視覚的なランタイム管理インターフェースを提供します：モジュールの有効化・無効化、設定編集、ログ閲覧、イベントストリーム監視など。

> [!IMPORTANT]
> DashboardはErisPulseフレームワークの**内蔵機能ではありません**。別途インストールが必要です：
>
> ```bash
> epsdk install Dashboard
> ```

Dashboardは、他のErisPulseモジュールがカスタム管理ページをサイドバーに登録することもサポートしています。登録後、ユーザーはDashboard内で直接そのモジュール専用のビューページに切り替えることができ、独立したフロントエンドを別途開発する必要はありません。

> [!NOTE]
> ビュー登録は**オプション機能**です。
>
> - Dashboardモジュールが**未インストール**または**未ロード**の場合、`sdk.Dashboard.register_view()` を呼び出すと例外がスローされます
> - モジュール自体の他の機能に影響が及ばないよう、登録コードは必ず `try/except` で囲んでください
> - 登録前にDashboardが利用可能かどうかを確認することをお勧めします：`hasattr(sdk, 'Dashboard') and sdk.Dashboard`

---

## 動作原理

```
モジュールの on_load()
  → sdk.Dashboard.register_view(...) を呼び出し
  → Dashboardバックエンドがビュー情報を保存
  → WebSocketでフロントエンドに通知
  → フロントエンドがサイドバーナビ項目 + ページコンテナを動的に作成
  → ユーザーがクリックしてモジュールのビューを表示
```

---

## 登録API

```python
sdk.Dashboard.register_view(
    id="MyModule",                    # 必須、一意の識別子
    title="マイモジュール",             # 中国語名
    title_en="My Module",             # 英語名
    icon_svg='<svg>...</svg>',        # サイドバーアイコンSVG
    html_content='<div>...</div>',     # ページのHTMLコンテンツ
    js_content='function xxx() {}',    # ページのJavaScriptロジック
    css_content='.my-style {}',        # 任意のカスタムCSS
    iframe_url='',                     # iframeモードのURL（html_contentとどちらか一方を指定）
    loader="loadMyModuleView",         # このページに切り替えた際に呼び出されるJS関数名
    group="group_extensions",          # サイドバーグループ
    group_title="",                    # カスタムグループの中国語名
    group_title_en="",                 # カスタムグループの英語名
)
```

### パラメータ説明

| パラメータ | 型 | 必須 | 説明 |
|------|------|------|------|
| `id` | `str` | はい | ビューの一意識別子、モジュール名の使用を推奨 |
| `title` | `str` | いいえ | 中国語表示名、デフォルトは `id` を使用 |
| `title_en` | `str` | いいえ | 英語表示名、デフォルトは `title` を使用 |
| `icon_svg` | `str` | いいえ | サイドバーアイコンの完全なSVG文字列 |
| `html_content` | `str` | いいえ* | インジェクションモードのページHTMLコンテンツ |
| `js_content` | `str` | いいえ | ページのJavaScriptコード |
| `css_content` | `str` | いいえ | ページのカスタムCSSスタイル |
| `iframe_url` | `str` | いいえ* | iframeモードのURL、設定すると `html_content` は無視されます |
| `loader` | `str` | いいえ | ページアクティブ時に自動的に呼び出されるJS関数名 |
| `group` | `str` | いいえ | サイドバーグループ識別子、デフォルトは `group_extensions` |
| `group_title` | `str` | いいえ | カスタムグループの中国語タイトル |
| `group_title_en` | `str` | いいえ | カスタムグループの英語タイトル |

> *`html_content` と `iframe_url` のうち少なくとも一方を指定する必要があります。そうでない場合、ページは空白になります。

---

## 2つのインジェクションモード

### モード1：HTML/JSインジェクション（推奨）

HTML、JS、CSSの文字列を直接提供すると、Dashboardがその内容をページに注入します。このモードはDashboardのスタイルと完全に一致しており、Dashboardが提供するCSSクラス名の使用を推奨します。

```python
sdk.Dashboard.register_view(
    id="HelloPage",
    title="ハローページ", title_en="Hello",
    icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/></svg>',
    html_content='<h1 class="page-title">Hello World</h1><div class="card"><div class="card-body">これはサンプルページです</div></div>',
    group="group_tools",
)
```

> APIルートやJSインタラクションなどを含む完全な天気モジュールの例は、下記の[完全なモジュール例](#完全なモジュール例)を参照してください。

### モード2：iframe埋め込み

モジュールが独自のHTMLページURLを提供し（ルートの登録は自身で行う必要があります）、Dashboardがiframeとして埋め込みます。完全に独立したUIや複雑なインタラクションが必要なシナリオに適しています。

```python
sdk.Dashboard.register_view(
    id="MyVisualizer",
    title="データ可視化", title_en="Data Visualizer",
    iframe_url="/MyVisualizer/view",
    group="group_tools",
)
```

> iframeモードでは、認証用の `token` パラメータがURLに自動的に追加されます。

---

## サイドバーグループ

モジュールはビューが属するサイドバーグループを指定できます。Dashboardには以下の組み込みグループがあります：

| グループ識別子 | 中国語名 | 位置 |
|---------|--------|------|
| `group_overview` | 概要 | 第1グループ |
| `group_events` | イベント | 第2グループ |
| `group_extensions` | 拡張 | 第3グループ（デフォルト） |
| `group_system` | システム | 第4グループ |
| `group_tools` | ツール | 第5グループ |

組み込みグループ名を指定すると、モジュールのビューはそのグループの末尾に追加されます：

```python
group="group_tools"  # "ツール"グループに追加
```

カスタムグループ名（`group_` で始まらない名前）を使用することもでき、Dashboardが自動的に新しいグループを作成します：

```python
group="my_group",
group_title="マイグループ",
group_title_en="My Group",
```

---

## よく使うCSSクラス名

モジュールのビューでHTMLインジェクションモードを使用する場合、視覚的一貫性を保つためにDashboardの既存のCSSクラス名を直接使用できます：

| クラス名 | 用途 |
|------|------|
| `page-title` | ページタイトル、例：`<h1 class="page-title">タイトル</h1>` |
| `card` | カードコンテナ |
| `card-header` | カードのタイトルバー |
| `card-body` | カードのコンテンツ領域 |
| `grid-2` | 2カラムグリッドレイアウト |
| `grid-3` | 3カラムグリッドレイアウト |
| `btn` | 基本ボタン |
| `btn-primary` | メインボタン（青） |
| `btn-secondary` | サブボタン |
| `btn-icon` | アイコンボタン |
| `btn-danger` | 危険な操作用ボタン |

DashboardはCSS変数でテーマカラーを制御しており、モジュールのビュー内で直接参照できます：

| CSS変数 | 用途 |
|----------|------|
| `var(--bg-p)` | メイン背景色 |
| `var(--bg-s)` | サブ背景色 |
| `var(--bg-t)` | 第3背景色（カードなど） |
| `var(--tx-p)` | メインテキスト色 |
| `var(--tx-s)` | サブテキスト色 |
| `var(--tx-t)` | 補助テキスト色 |
| `var(--bd)` | ボーダー色 |
| `var(--accent)` | アクセントカラー |
| `var(--ok-c)` | 成功色 |
| `var(--er-c)` | エラー色 |

これらの変数はDashboardのライト/ダークテーマに応じて自動的に切り替わるため、モジュール側で追加の処理は不要です。

---

## 認証とAPI呼び出し

モジュールのビューのJSからモジュール独自のAPIを呼び出す際は、認証のためにDashboardのトークンを付ける必要があります：

```javascript
var token = localStorage.getItem('__ep_tk__');
var resp = await fetch('/YourModule/api/data', {
    headers: { 'Authorization': 'Bearer ' + token }
});
var data = await resp.json();
```

モジュールのAPIエンドポイントがトークンを検証するかどうかは自由に決定できます。検証が必要な場合は、リクエストヘッダーから抽出できます：

```python
async def _api_data(self, request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    if not token:
        return {"error": "Unauthorized"}, 401
    return {"data": "hello"}
```

---

## 完全なモジュール例

以下は完全な天気モジュールの例で、ビューの登録方法、APIデータの提供方法、アンロード時のリソースクリーンアップ方法を示しています：

```python
from ErisPulse import sdk
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Event import command


class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("Weather")
        self.config = self._load_config()

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(lazy_load=False, priority=50)

    async def on_load(self, event):
        self._register_routes()
        self._register_dashboard_view()
        self.logger.info("天気モジュールがロードされました")

    async def on_unload(self, event):
        self._unregister_routes()
        if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
            self.sdk.Dashboard.unregister_view("Weather")
        self.logger.info("天気モジュールがアンロードされました")

    def _load_config(self):
        config = self.sdk.config.getConfig("Weather")
        if not config:
            default = {"city": "北京", "api_key": ""}
            self.sdk.config.setConfig("Weather", default)
            return default
        return config

    def _register_routes(self):
        r = self.sdk.router
        r.register_http_route("Weather", "/api/current",
                              handler=self._api_current, methods=["GET"])

    def _unregister_routes(self):
        r = self.sdk.router
        try:
            r.unregister_http_route("Weather", "/api/current")
        except Exception:
            pass

    async def _api_current(self, request):
        return {
            "city": self.config.get("city", "北京"),
            "temp": 25,
            "humidity": 60,
        }

    def _register_dashboard_view(self):
        try:
            dashboard = self.sdk.Dashboard
            dashboard.register_view(
                id="Weather",
                title="天気", title_en="Weather",
                icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>',
                html_content='''
                    <h1 class="page-title">天気検索</h1>
                    <p style="color:var(--tx-s);margin-bottom:16px">現在の天気情報を表示</p>
                    <div class="grid-2">
                        <div class="card">
                            <div class="card-header">現在の天気</div>
                            <div class="card-body">
                                <div id="weather-info" style="font-size:14px;color:var(--tx-s)">「更新」をクリックして読み込み</div>
                            </div>
                        </div>
                        <div class="card">
                            <div class="card-header">操作</div>
                            <div class="card-body">
                                <button class="btn btn-primary" onclick="refreshWeather()">更新</button>
                            </div>
                        </div>
                    </div>
                ''',
                js_content='''
                    async function loadWeatherView() { await refreshWeather(); }
                    async function refreshWeather() {
                        var el = document.getElementById('weather-info');
                        if (!el) return;
                        el.textContent = '読み込み中...';
                        try {
                            var resp = await fetch('/Weather/api/current', {
                                headers: { 'Authorization': 'Bearer ' + localStorage.getItem('__ep_tk__') }
                            });
                            var data = await resp.json();
                            el.innerHTML = '<p>都市: ' + (data.city || '--') + '</p>' +
                                           '<p>温度: ' + (data.temp || '--') + '°C</p>' +
                                           '<p>湿度: ' + (data.humidity || '--') + '%</p>';
                        } catch (e) {
                            el.textContent = '読み込み失敗: ' + e.message;
                        }
                    }
                ''',
                loader="loadWeatherView",
                group="group_tools",
            )
        except Exception as e:
            self.logger.warning(f"Dashboardビューの登録に失敗しました: {e}")
```

---

## ビューの登録解除

モジュールのアンロード時には `unregister_view()` を呼び出して、登録済みのビューをクリーンアップする必要があります：

```python
async def on_unload(self, event):
    if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
        self.sdk.Dashboard.unregister_view("Weather")
```

登録解除後、DashboardのフロントエンドはWebSocketを通じてサイドバーナビ項目とページコンテンツをリアルタイムで削除するため、ユーザーがページを再読み込みする必要はありません。

---

## 注意事項

1. **ロード順序** — Dashboardのロード優先度は `99999`（高優先度）です。あなたのモジュールの優先度はこれより低い値（例：`50`）にし、Dashboardが先にロードを完了するようにしてください
2. **防御的プログラミング** — Dashboardモジュールが未インストールまたは未ロードの可能性があるため、ビュー登録時は `try/except` で囲んでください
3. **リソースクリーンアップ** — `on_unload` 内で `unregister_view()` を呼び出し、登録済みのビューを削除してください
4. **IDの一意性** — `id` パラメータはDashboard全体で一意である必要があります。モジュール名をそのまま使用することを推奨します
5. **SVGアイコン** — `icon_svg` は完全な `<svg>` タグである必要があります。サイズは `viewBox="0 0 24 24"` を使用し、`stroke="currentColor"` でDashboardのテーマカラーを継承することを推奨します
6. **JS関数の命名** — `js_content` 内の関数名は一意なもの（例：`loadWeatherView`）にし、他のモジュールとの衝突を避けてください
7. **動的更新** — モジュールがビューを登録/登録解除すると、DashboardのフロントエンドはWebSocketを通じてサイドバーをリアルタイムで更新します。ページの再読み込みは不要です

---

## 次のステップ

- **PCを開かずにスマホでボットを管理したい**：[ErisPulse-App](app.md)（公式マルチプラットフォームクライアント。Dashboardと同じAPIセットを共有しており、モジュールのビューも同様に利用可能）
- **ビューにバックエンドデータAPIを提供したい**：[ルートマネージャー](../advanced/router.md)でHTTPルートを登録します。メソッドの早見表は[コアモジュールAPI - Router](../api-reference/core-modules.md)を参照
- **ビュー内でリアルタイムログ / イベントストリームを表示したい**：[ログサブスクリプション（プッシュモード）](../api-reference/core-modules.md)と[ライフサイクル管理](../advanced/lifecycle.md)



### Cron 定时任务

# ErisPulse-Cron

> [!TIP]  
> **このドキュメントを読む必要があるタイミング**:  
> モジュールで定時/遅延実行のロジック（定時アラーム、周期的な監視、Cron 式によるスケジューリング）が必要で、フレームワークの再起動後にタスクが失われないことを望む場合にこのドキュメントを読む。不要であればスキップしてください。

[ErisPulse-Cron](https://github.com/wsu2059q/ErisPulse-Cron) は ErisPulse エコシステムの**定時タスクスケジューラーモジュール**であり、他のモジュールに統一された定時タスク API を提供します。このモジュールは、一度限りのタイマー、間隔繰り返し、Cron 式の 3 種類のタスクタイプをサポートし、コールバックにパラメータを渡すことができ、SQLite による永続化により、再起動してもタスクが失われません。

> [!IMPORTANT]  
> Cron は ErisPulse フレームワークの内蔵機能ではなく、個別にインストールする必要があります:  
>  
> ```bash
> epsdk install Cron
> ```

インストール後は `sdk.Cron` を通じてすべてのインターフェースにアクセスできます。  
---

## 機能速覧

- **3 種類のタイミング設定**：1 回限り (`once`)、間隔によるループ (`interval`)、Cron 式 (`cron`)
- **コールバック引数**：`callback_data` を作成時に渡すことで、トリガー時に元のデータを返却し、タスクの元を識別可能
- **永続化**：SQLite に保存 (`sdk.storage`) され、フレームワークの再起動後も自動的に復元
- **遅れ対応戦略**：即時実行 / 飛ばす / 再スケジューリング、タスクごとに選択可能
- **タスク管理**：一時停止、再開、キャンセル、手動実行、期限切れタスクのクリーンアップ
- **Dashboard 連携**：[ErisPulse-Dashboard](dashboard.md) をインストールしている場合、管理ウィンドウが自動的に登録される

## 速習

```python
from ErisPulse import sdk

# 1. コールバックハンドラの登録
@sdk.Cron.on_trigger
async def handle_trigger(info):
    data = info["callback_data"]
    print(f"タスクがトリガーされました: {info['task_id']}, データ: {data}")

# 2. タイマーの作成
task_id = sdk.Cron.once(
    delay=60,
    callback_data={"type": "reminder", "msg": "水分補給の時間です"},
)
```

---

## API 概要

### タスクの作成

```python
# 一回限り：600 秒遅延してトリガー
sdk.Cron.once(delay=600, callback_data={"order_id": "123"}, label="注文のタイムアウト通知")

# 間隔ループ：300 秒ごとにトリガー、最大 100 回
sdk.Cron.interval(interval_seconds=300, callback_data={"monitor": "server-1"}, max_runs=100)

# Cron 式：平日の毎日 9:30
sdk.Cron.cron(expression="30 9 * * 1-5", callback_data={"type": "daily_report"})

# 一般的なオプションパラメータ：trigger_at（絶対タイムスタンプ）、delay（最初の遅延）、timezone、
# max_runs（0=無限）、label、source（作成者モジュール名）、missed_policy（遅れ時のポリシー）
```

一般的な Cron 式：`*/5 * * * *`（5 分ごと）、`0 8 * * *`（毎日 8 時）、`30 9 * * 1-5`（平日の 9:30）、`0 0 1 * *`（毎月 1 日）。

### コールバック

```python
@sdk.Cron.on_trigger
async def my_handler(info):
    # info には task_id / task_type / callback_data / label / source /
    # run_count / max_runs / created_at / last_run / trigger_time が含まれる
    ...
```

複数のハンドラを登録可能で、すべて順次実行され、1 つのハンドラの例外は他のハンドラに影響しない。

### タスクの管理

```python
sdk.Cron.cancel(task_id)                  # キャンセル
sdk.Cron.pause(task_id)                   # 一時停止
sdk.Cron.resume(task_id)                  # 再開（reschedule=True で次回トリガーを再計算）
await sdk.Cron.trigger_now(task_id)       # 手動で即時トリガー（元のスケジュールには影響しない）
sdk.Cron.get_task(task_id)                # 1 つのタスクを取得
sdk.Cron.list_tasks(source="MyModule")    # タスク一覧（source/status/task_type によるフィルタリング可能）
sdk.Cron.delete_task(task_id)             # タスク記録を削除
sdk.Cron.cleanup()                        # 7 日前に完了/キャンセルされたタスクをクリーンアップ
```

### 遅れ時のポリシー（missed_policy）

フレームワークの再起動後に、トリガー時間に遅れたタスクに対して：

| ポリシー | 行為 |
|------|------|
| `fire_immediately` | 即時トリガー（デフォルト） |
| `skip` | 今回のトリガーをスキップし、次回を待つ |
| `reschedule` | 現在時刻から次回トリガーを再計算 |

## モジュールのアンロード時の動作

Cron のタスクデータは**永続化されたアセット**です。タスクを作成したモジュールがアンロードまたは無効化されても、既に作成されたタスクは削除されません。ただし、そのモジュールが登録したコールバックハンドルはクリーンアップされます。所有権システムに基づく[外部クリーンアップフック](../advanced/ownership.md#ツールモジュールガイド-他のモジュールのハンドルを管理する)により、Cron が他のモジュールのコールバックを管理する場合、自動的に所有者を記録します。その他のモジュールがアンロードまたは無効化された際に、そのコールバックハンドルは自動的に破棄され、他のモジュールのインスタンスが正常にリサイクルされることが保証されます。

- タスク作成元のモジュールが**再ロード**された後、`on_trigger` を再び実行することで、再びトリガーを受け取ることができます。
- 使用しなくなったタスクは `sdk.Cron.cancel(task_id)` / `delete_task(task_id)` を使用してクリーンアップできます。

## 次のステップ

- **タスクのトリガー後にユーザーにメッセージを送信**：コールバック内で [Send DSL](../developer-guide/adapters/send-dsl.md) または `event.reply()`（[イベントシステム API](../api-reference/event-system.md) を参照）を使用してリマインダーを送信します。
- **視覚的にスケジュールされたタスクを管理**：[ErisPulse-Dashboard](dashboard.md) をインストールすると、Cron が自動的に管理用のウィンドウを登録します。
- **モジュールのアンインストール時のコールバックのクリーンアップの詳細**：[所有権（owner）システム](../advanced/ownership.md)



### Takumi 图片渲染

# ErisPulse-Takumi

> [!TIP]
> **このドキュメントを読むタイミング**：HTML / ノードツリー / Jinjaテンプレートを画像にレンダリングしてチャットプラットフォームに送信したい場合（統計カード、ランキング、長文の画像）に読む。必要なければスキップしてください。

[ErisPulse-Takumi](https://pypi.org/project/ErisPulse-Takumi/) は ccd2s が維持する **サードパーティの画像レンダリングモジュール** です。[takumi-py](https://github.com/BalconyJH/takumi-py) に基づいており、Bot が HTML、ノードツリー、Jinja テンプレート、SVG、アニメーションを画像にレンダリングできるようにします。モジュールには **中英文字体**（Noto Sans SC / Roboto / Source Code Pro）が内蔵されており、追加の設定は不要です。

> [!IMPORTANT]
> Takumi **は** ErisPulse フレームワークの組み込み機能ではなく、個別にインストールする必要があります：
>
> ```bash
> epsdk install Takumi
> ```

適用シーン：

- データ/統計をカード画像にレンダリングする
- Markdown / 長文をレイアウトが安定した画像にレンダリングし、プラットフォームのスタイル差異を回避する
- SVG / アニメーションを生成し、動的な視覚効果を実現する
- 中英混排の画像（内蔵フォントで即座に使用可能）

---

## インストールと有効化

```bash
epsdk install Takumi
```

インストール後、モジュールは自動的にロードされ、設定で有効化を確認します：

```toml
[Takumi]
enabled = true
```

---

## 速習

モジュールが自動的にロードされた後、モジュールマネージャーから取得するか、`sdk` ショートカットを使用します：

```python
from ErisPulse import sdk

takumi = sdk.module.get("Takumi")
# 同義の書き方：takumi = sdk.Takumi
```

### HTML のレンダリング

```python
png = takumi.render_html(
    """
    <div class="card">
      <h1>你好，ErisPulse</h1>
      <p>由 Takumi 渲染</p>
    </div>
    """,
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
      font-family: "Noto Sans SC";
    }
    """],
    width=800,
    height=None,   # 内容に応じて自動的に高さを調整
    lang="zh-CN",
)
```

### ノードツリーのレンダリング

```python
png = takumi.render_node(
    {
        "type": "text",
        "text": "中文和 English 都可直接渲染",
        "style": {"fontSize": 48, "color": "#111827"},
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

`png` は `bytes` であり、`event.reply(png, method="Image")` を使用して送信できます（[レンダリング結果の送信](#レンダリング結果の送信)を参照）。

---

## レンダリング API

`sdk.Takumi` は、下層の `takumi_py.Renderer` のすべての機能をプロキシしています：すべてのレンダリング、測定、SVG、アニメーション、テンプレートメソッドは `sdk.Takumi` 上で直接呼び出すことができます。これらのメソッドに対して、モジュールは**自動的に内蔵フォントのフォールバックスタック**（`takumi.families`）を注入します。手動で `font_families` を渡す場合は、呼び出し側の設定を尊重します。

### メソッド概要

| カテゴリ | メソッド | 戻り値 | 説明 |
|------|------|------|------|
| 静的レンダリング | `render_html(html, ...)` | `bytes` | HTML文字列をレンダリングする |
| | `render_node(node, ...)` | `bytes` | ノードツリー（dict）をレンダリングする |
| | `render_template(name, ctx, ...)` | `bytes` | Jinjaテンプレートをレンダリングする |
| | `render_compiled(node, ...)` | `bytes` | 事前コンパイルされたノードをレンダリングする |
| SVG 出力 | `render_svg_html(html, ...)` | `str` | SVGを出力する（HTML入力） |
| | `render_svg_node(node, ...)` | `str` | SVGを出力する（ノードツリー入力） |
| | `render_svg_template(name, ctx, ...)` | `str` | SVGを出力する（テンプレート入力） |
| | `render_svg_compiled(node, ...)` | `str` | SVGを出力する（事前コンパイル入力） |
| アニメーション | `render_animation(scenes, ...)` | `bytes` | 複数フレームのアニメーションをエンコードする |
| | `render_sequence_at_time(scenes, time_ms, ...)` | `bytes` | シーケンスの特定の時間フレームを取得する |
| 測定 | `measure_node(node, ...)` | `dict` | ノードツリーのレイアウトを測定する |
| | `measure_html(html, ...)` | `dict` | HTMLのレイアウトを測定する |
| | `measure_compiled(node, ...)` | `dict` | 事前コンパイルされたノードを測定する |
| コンパイル | `compile_node(node)` | `CompiledNode` | ノードツリーをコンパイルする |
| | `compile_html(html, ...)` | `CompiledNode` | HTMLをコンパイルする |
| フォント | `register_font(font)` | `list[str]` | 自定義フォントを登録し、familyリストを返す |
| | `register_fonts(fonts)` | `list[str]` | フォントを一括登録する |

> `CompiledNode` は `resource_urls()` メソッドを公開しており、HTTP(S) イメージ参照を事前に発見できるため、リソースの事前準備が可能です。

### 一般的なパラメータ

以下のパラメータは、静的レンダリングと SVG メソッドに適用されます（アニメーションメソッドには `fps` などがあります。対応する例を参照してください）：

| パラメータ | 型 | デフォルト値 | 説明 |
|------|------|--------|------|
| `stylesheets` | `list[str]` | `None` | ドキュメントレベルの CSS 文字列リスト；内側の `style` は HTML と一緒に解析されます |
| `width` | `int \| None` | `1200` | ビューポートの幅（ピクセル）；`None` はレイアウトに応じて推測されます |
| `height` | `int \| None` | `630` | ブレンドの高さ（ピクセル）；`None` は内容に応じて自動的に高さを調整します（[ビューポートと出力形式](#ビューポートと出力形式)を参照） |
| `lang` | `str \| None` | `None` | BCP-47 言語タグ（例：`zh-CN`）、テキスト整形と改行に影響します |
| `font_families` | `list[str]` | 自動注入 | フォントフォールバックスタック；便利なメソッドは自動的に内蔵フォントを注入します |
| `format` | `str` | `"png"` | 出力形式（[ビューポートと出力形式](#ビューポートと出力形式)を参照） |
| `device_pixel_ratio` | `float` | `1.0` | デバイスピクセル比、出力解像度を制御します |
| `time_ms` | `int` | `0` | アニメーションのサンプリング時刻（ミリ秒） |
| `dithering` | `str` | `"none"` | ドッジングアルゴリズム：`none` / `ordered-bayer` / `floyd-steinberg` |
| `quality` | `int \| None` | `None` | 有損エンコードの品質 |
| `lossless` | `bool \| None` | `None` | 無損圧縮かどうか |
| `images` | `list` | `None` | 今回のレンダリングの画像リソース（`ImageResource` または `(src, bytes)` タプル） |
| `keyframes` | `Mapping` | `None` | 構造化されたキーフレーム、`@keyframes` を書く必要はありません |
| `options` | `RenderOptions` | — | `RenderOptions(...)` でパラメータを一括で渡す、上表のフィールドと同じ |

完全なフィールド定義は `takumi_py.RenderOptions` を参照してください。

### ノードツリーの例

```python
png = takumi.render_node(
    {
        "type": "container",
        "style": {"padding": "32px", "backgroundColor": "#111827"},
        "children": [
            {"type": "text", "text": "タイトル", "style": {"fontSize": 32, "color": "white"}},
            {"type": "text", "text": "本文", "style": {"fontSize": 18, "color": "#9ca3af"}},
        ],
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

### Jinja テンプレートの例

```python
png = takumi.render_template(
    "card.html.jinja",
    {"title": "Takumi", "subtitle": "Jinja to image"},
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
    }
    """],
    width=800,
    height=None,
    lang="zh-CN",
)
```

> `filters={...}` を使用してカスタム Jinja フィルターを注入するか、`environment=...` を使用して完全な `jinja2.Environment` を渡すことができます。テンプレートディレクトリと環境設定は [takumi-py テンプレートドキュメント](https://github.com/BalconyJH/takumi-py/blob/main/docs/guides/templates.md) を参照してください。

### SVG 出力の例

```python
svg = takumi.render_svg_html(
    '<div class="card">Hello</div>',
    stylesheets=[".card { width: 800px; color: black; }"],
    width=800,
    height=None,
)
```

### アニメーションの例

```python
from takumi_py import AnimationScene

webp = takumi.render_animation(
    [
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "black"}},
            duration_ms=100,
        ),
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "white"}},
            duration_ms=100,
        ),
    ],
    width=64,
    height=64,
    fps=20,
    format="webp",
)
```

> 各フレームは `AnimationScene(node, duration_ms=...)` で構成され、`duration_ms` は正数でなければなりません。

---

## ビューポートと出力形式

### 出力形式

| シナリオ | `format` の値 |
|------|---------------|
| 静的画像 | `png`（デフォルト）/ `jpeg` / `jpg` / `webp` / `ico` / `raw` |
| アニメーション | `webp`（デフォルト）/ `apng` / `gif` |

`format="raw"` は行主序の RGBA バイナリを返し、カスタムピクセル処理に使用します。

### `width` と `height` について

`width` と `height` の役割は非対称です：

- `width` は**ビューポートの幅**で、テキストとレイアウトはそれに応じて改行、リフローようにします。**固定値**（例：`800`）でなければなりません。そうでなければ、画布は内容の自然な幅に伸縮し、テキストは改行せず、サイズは制御できません。
- `height` は**画布の高さ**で、内容に応じて増加します。`height` のデフォルト値は `630` です。`height=None` を渡すと、Takumi は**内容に応じて自動的に画布の高さを調整**します（auto viewport）。

> [!TIP]
> **推奨の組み合わせ：固定 `width` + `height=None`。** 固定サイズの画布や切り抜き効果が必要な場合にのみ、具体的な `height` を渡してください。

> [!NOTE]
> `width` / `height` のいずれかは技術的に `None` を渡して、レイアウトに応じて推測させることもできます（ノード自身がサイズを宣言している場合）。両方を渡した場合、出力サイズは確定値になります。

---

## フォント

### 内蔵フォント

| フォント | family | カテゴリ |
|------|--------|------|
| Noto Sans SC | `Noto Sans SC` | sans-serif |
| Roboto | `Roboto` | sans-serif |
| Roboto Italic | `Roboto` | sans-serif（italic） |
| Source Code Pro | `Source Code Pro` | monospace |
| Source Code Pro Italic | `Source Code Pro` | monospace（italic） |

モジュール属性：

| 属性 | 説明 |
|------|------|
| `takumi.fonts` | 内蔵フォントファイル名リスト |
| `takumi.families` | 登録されたフォント familyリスト |

### 自動注入

`sdk.Takumi` 上のすべてのレンダリング、測定、SVG、アニメーション、テンプレートメソッドは、自動的に `takumi.families` をフォントフォールバックスタックとして注入します。`takumi.renderer`（原生インスタンス）または `create_renderer()` で作成された独立したインスタンスを直接呼び出す場合は、`font_families=takumi.families` を手動で渡す必要があります。

### 自定義フォント

```python
from takumi_py import FontResource

families = takumi.renderer.register_font(
    FontResource(
        font_bytes,
        name="MyFont",
        weight=400,
        style="normal",
        generic_family="sans-serif",
    )
)
```

`register_font` は登録された family 名のリストを返し、後続のレンダリング時に `font_families` として渡すことができます。

---

## レンダラーインスタンス

### 原生 Renderer

`takumi.renderer` は元の `takumi_py.Renderer` インスタンスです。直接呼び出す場合は、`font_families` を手動で渡す必要があります：

```python
png = takumi.renderer.render_html(
    "<div>你好</div>",
    font_families=takumi.families,
    lang="zh-CN",
)
```

### 独立 Renderer

フォント / 画像 / リソースキャッシュを分離する必要がある場合（長寿命プロセス、マルチテナント環境）、独立した `Renderer` を作成できます。内蔵のフォントは自動的に登録されます：

```python
renderer = takumi.create_renderer(cache_max_bytes=64 * 1024 * 1024)

png = renderer.render_html(
    "<div>独立 Renderer</div>",
    font_families=takumi.families,
    width=800,
    height=None,
    lang="zh-CN",
)
```

`create_renderer()` は `takumi_py.Renderer` の構造子パラメータを受け取ります：

| パラメータ | 型 | デフォルト値 | 説明 |
|------|------|--------|------|
| `load_default_fonts` | `bool` | `False` | takumi-py に含まれるフォントをロードするかどうか（内蔵フォントは常にロードされます） |
| `fonts` | `list[FontResource]` | `None` | 追加で登録する自定義フォント |
| `cache_max_bytes` | `int \| None` | `None` | リソースキャッシュの上限（バイト）；`0` は無効化 |
| `persistent_images` | `list` | `None` | 永続化する画像リソース |

> 独立したインスタンスはモジュールのプロキシを経由しないため、統一された内蔵フォントフォールバックスタックを保持するには、`font_families=takumi.families` を明示的に渡す必要があります。`font_families` を明示的に渡した場合、モジュールは呼び出し側の設定を尊重し、デフォルトのフォールバックスタックを注入しません。`RenderOptions(font_families=...)` でも同様です。

---

## レンダリング結果の送信

レンダリングされた画像は `bytes` であり、イベントの返信として直接送信できます：

```python
from ErisPulse import sdk

takumi = sdk.Takumi
png = takumi.render_html("<div>hello</div>", lang="zh-CN")

# 方法1：Imageメソッドで返信する
await event.reply(png, method="Image")

# 方法2：OneBot12メッセージセグメントで返信する
from ErisPulse.Core.Event import MessageBuilder
await event.reply_ob12(
    MessageBuilder().image(png).build()
)
```

> 画像の異なるプラットフォームでのラッピングは、アダプタによって統一的に処理されます。詳しくは [MessageBuilder 詳解](../advanced/message-builder.md) と [送信メソッド仕様](../standards/send-method-spec.md) を参照してください。

---

## 設定

```toml
[Takumi]
enabled = true
```

---

## 次に進む

- **レンダリング結果を送信する方法**：`event.reply(png, method="Image")` などの返信方法は [イベントシステム API - 返信メソッド](../api-reference/event-system.md) を参照
- **より複雑な出力メッセージの構築**（画像 + 文字 + @）：[メッセージビルダー](../advanced/message-builder.md)
- **レンダリング + 定期送信**：[ErisPulse-Cron](cron.md) と組み合わせて周期的なデータカードを作成



======
平台特性指南
======


### 平台特性总览

# ErisPulse PlatformFeatures ドキュメント

> 基準プロトコル：[OneBot12](https://12.onebot.dev/) 
> 
> 本ドキュメントは**プラットフォーム固有機能ガイド**であり、以下の内容を含みます：
> - 各アダプターが対応するSendメソッドの連鎖呼び出し（チェーン呼び出し）例
> - プラットフォーム固有のイベント/メッセージ形式の説明
> 
> 一般的な使用方法については以下を参照してください：
> - [基本概念](../getting-started/basic-concepts.md)
> - [イベント変換標準](../standards/event-conversion.md)  
> - [APIレスポンス仕様](../standards/api-response.md)

---

## プラットフォーム固有の機能

このセクションは、各アダプター開発者が維持管理しており、OneBot12 標準との差異および拡張機能について説明しています。以下の各プラットフォームの詳細ドキュメントを参照してください：

- [維持管理ノート](maintain-notes.md)

- [雲湖プラットフォームの特性](yunhu.md)
- [雲湖ユーザープラットフォームの特性](yunhu_user.md)
- [Oopzプラットフォームの特性](oopz.md)
- [Telegramプラットフォームの特性](telegram.md)
- [OneBot11プラットフォームの特性](onebot11.md)
- [OneBot12プラットフォームの特性](onebot12.md)
- [SnowLumaプラットフォームの特性](snowluma.md)
- [メールプラットフォームの特性](email.md)
- [Kook(開黒啦)プラットフォームの特性](kook.md)
- [Matrixプラットフォームの特性](matrix.md)
- [企業向けWeChatプラットフォームの特性](wecom.md)
- [Bilibiliプラットフォームの特性](bilibili.md)
- [Minecraftプラットフォームの特性](minecraft.md)
- [QQ公式ロボットプラットフォームの特性](qqbot.md)
- [花楓コーヒーショップ](ideaura.md)
- [Discord](discord.md)
- [Webhookプロトコルブリッジ](webhook.md)
- [WeChat公式アカウント](wechatmp.md)
- [WeChatClawBot](wechatclaw.md)
- [Sandbox サンドボックス](sandbox.md)
- [Terminal 終端](terminal.md)

---

## 共通インターフェース

### Send 連鎖呼び出し
すべてのアダプターが以下の標準的な呼び出し方法に対応しています：

> **注意：** ドキュメント内の `{AdapterName}` は実際のアダプター名（例： `yunhu`、`telegram`、`onebot11`、`email` など）に置き換えてください。

1. タイプとIDを指定： `To(type,id).Func()`
   ```python
   # アダプターインスタンスの取得
   my_adapter = adapter.get("{AdapterName}")
   
   # メッセージの送信
   await my_adapter.Send.To("user", "U1001").Text("Hello")
   
   # 例：
   yunhu = adapter.get("yunhu")
   await yunhu.Send.To("user", "U1001").Text("Hello")
   ```
2. IDのみ指定： `To(id).Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.To("U1001").Text("Hello")
   
   # 例：
   telegram = adapter.get("telegram")
   await telegram.Send.To("U1001").Text("Hello")
   ```
3. 送信アカウントを指定： `Using(account_id)`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Using("bot1").To("U1001").Text("Hello")
   
   # 例：
   onebot11 = adapter.get("onebot11")
   await onebot11.Send.Using("bot1").To("U1001").Text("Hello")
   ```
4. 直接呼び出し： `Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Text("Broadcast message")
   
   # 例：
   email = adapter.get("email")
   await email.Send.Text("Broadcast message")
   ```

#### 非同期送信と結果処理

Send DSLのメソッドは `asyncio.Task` オブジェクトを返します。つまり、結果をすぐに待つかどうかを選択できます：

```python
# アダプターインスタンスの取得
my_adapter = adapter.get("{AdapterName}")

# 結果を待たずに、メッセージをバックグラウンドで送信
task = my_adapter.Send.To("user", "123").Text("Hello")

# 送信結果を取得する必要がある場合は、後から待機できます
result = await task
```

#### 送信ルールデコレーター

実際の開発では、送信成功後に後続のロジックを実行する、失敗時に自動リトライ、タイムアウト取消、送信進捗の監視などが必要になることがよくあります。Send DSLには送信ルールデコレーターが組み込まれており、連鎖メソッドを通じてルールを追加できます：

| メソッド | 説明 |
|--------|------|
| `.Hook(callback)` | 送信成功後に実行されるコールバック（複数回呼び出し可能） |
| `.Retry(times=1)` | 失敗時に自動でN回リトライ（初回を含め計N+1回） |
| `.Timeout(seconds)` | 単回送信のタイムアウト、超過で取消（Retryと併用可） |
| `.Defer(seconds)` | 送信を遅延（プロセス内タイマー、永続化なし） |
| `.OnProgress(callback)` | 各段階の進捗コールバック、SendContextを渡す |
| `.OnError(callback)` | 最終失敗時のエラーコールバック（一度のみ発火） |

```python
yunhu = adapter.get("yunhu")

# 送信成功後にポイントを減算
await (yunhu.Send.To("user", "123")
       .Hook(lambda r: deduct_points("123"))
       .Text("消費が完了しました"))

# 失敗時リトライ + タイムアウト取消 + 進捗監視
def on_progress(ctx):
    print(f"段階: {ctx.stage}, 試行: {ctx.attempt + 1}/{ctx.max_attempts}")

task = (yunhu.Send.To("user", "123")
        .Retry(3)              # 最大3回リトライ
        .Timeout(10)           # 毎回10秒でタイムアウト
        .OnProgress(on_progress)
        .OnError(lambda ctx: notify_admin(ctx.error))
        .Text("重要なお知らせ"))
```

ルールメソッドは `self` を返すため、送信メソッド（Text/Imageなど）の前に呼び出す必要があります。`SendContext` には `stage`（pending/sending/retrying/success/failed/timeout）、`attempt`、`elapsed`、`error`、`result` などのフィールドが含まれ、監視に便利です。

#### 一括構築モード（Build）

1つのチェーン内で複数の送信メソッドを構築し、最後に一括実行します。「一度に複数のメッセージを送る」シナリオに適しています：

```python
yunhu = adapter.get("yunhu")

# 複数のメッセージを構築し、一括送信
results = await (yunhu.Send.To("user", "123")
                .Build()                     # ビルドモードに入る
                .Text("通知1")
                .Image("pic.jpg")
                .Text("通知2")
                .send_all())                 # 一括実行
# results = [Text結果, Image結果, Text結果]
```

`.send_all()` はデフォルトで**並列**実行されます（同時送信で効率が高い）。メッセージの到着順序を保証する必要がある場合は、`.Sequential()` を呼び出して逐次実行します：

```python
# 逐次実行（順序保証）+ 失敗時リトライ
await (yunhu.Send.To("group", "456")
       .Build()
       .Sequential()                # 順番に送信
       .Retry(2)                     # 失敗した項目はそれぞれリトライ
       .Text("1つ目のメッセージ").Text("2つ目のメッセージ")
       .send_all())
```

一括実行は**失敗継続**ポリシーを採用しています：ある項目が失敗しても他の項目は中断されず、失敗した項目は自動的にリトライされます。一括実行でもバッチ全体の `Hook`（全成功後に発火）、`OnError`（失敗があると発火）、`OnProgress`（進捗コールバック）に対応しています。

> より詳細なルールと一括構築の説明については、[SendDSL 詳解](../developer-guide/adapters/send-dsl.md) を参照してください。

### イベントリスニング
イベントのリスニング方法は3種類あります：

1. プラットフォームネイティブイベントのリスニング：
   ```python
   from ErisPulse.Core import adapter, logger
   
   @adapter.on("event_type", raw=True, platform="{AdapterName}")
   async def handler(data):
       logger.info(f"{AdapterName}のネイティブイベントを受信: {data}")
   ```

2. OneBot12標準イベントのリスニング：
   ```python
   from ErisPulse.Core import adapter, logger

   # OneBot12標準イベントをリッスン
   @adapter.on("event_type")
   async def handler(data):
       logger.info(f"標準イベントを受信: {data}")

   # 特定プラットフォームの標準イベントをリッスン
   @adapter.on("event_type", platform="{AdapterName}")
   async def handler(data):
       logger.info(f"{AdapterName}の標準イベントを受信: {data}")
   ```

3. Eventモジュールによるリスニング：
    `Event`のイベントは `adapter.on()` 関数をベースとしているため、`Event`が提供するイベント形式はOneBot12標準イベントです

    ```python
    from ErisPulse.Core.Event import message, notice, request, command

    message.on_message()(message_handler)
    notice.on_notice()(notice_handler)
    request.on_request()(request_handler)
    command("hello", help="挨拶メッセージを送信", usage="hello")(command_handler)

    async def message_handler(event):
        logger.info(f"メッセージを受信: {event}")
    async def notice_handler(event):
        logger.info(f"通知を受信: {event}")
    async def request_handler(event):
        logger.info(f"リクエストを受信: {event}")
    async def command_handler(event):
        logger.info(f"コマンドを受信: {event}")
    ```

中でも最も推奨されるのは `Event` モジュールを使用したイベント処理です。`Event` モジュールは豊富なイベントタイプと豊富なイベント処理メソッドを提供しているためです。

---

## 標準形式
参考用として、ここでは簡単なイベント形式を示します。詳細情報が必要な場合は、上記のリンクを参照してください。

> **注意：** 以下の形式は基本的なOneBot12標準形式であり、各アダプターはこのベースに拡張フィールドを追加している場合があります。詳細は各アダプターの固有機能説明を参照してください。

### 標準イベント形式
すべてのアダプターが実装しなければならないイベント変換形式：
```json
{
  "id": "event_123",
  "time": 1752241220,
  "type": "message",
  "detail_type": "group",
  "platform": "example_platform",
  "self": {"platform": "example_platform", "user_id": "bot_123"},
  "message_id": "msg_abc",
  "message": [
    {"type": "text", "data": {"text": "こんにちは"}}
  ],
  "alt_message": "こんにちは",
  "user_id": "user_456",
  "user_nickname": "ExampleUser",
  "group_id": "group_789"
}
```

### 標準レスポンス形式
#### メッセージ送信成功
```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "1234",
    "time": 1632847927.599013
  },
  "message_id": "1234",
  "message": "",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

#### メッセージ送信失敗
```json
{
  "status": "failed",
  "retcode": 10003,
  "data": null,
  "message_id": "",
  "message": "必要なパラメータが不足しています",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

---

## コントリビューション

より多くの開発者にアダプタードキュメントの執筆と保守への参加をご案内しています！以下の手順に従ってコントリビューションを提出してください：
1. [ErisPuls](https://github.com/ErisPulse/ErisPulse) リポジトリをForkします。
2. `docs/platform-features/` ディレクトリにMarkdownファイルを作成し、`<プラットフォーム名>.md` の形式で命名します。
3. この `README.md` ファイルに、ご自身が貢献したアダプターへのリンクおよび関連公式ドキュメントを追加します。
4. Pull Request を提出します。

ご支援ありがとうございます！



### OneBot11 适配

# OneBot11プラットフォームの機能ドキュメント

OneBot11Adapterは、OneBot V11プロトコルに基づいて構築されたアダプターです。

---

## ドキュメント情報

- 対応するモジュールのバージョン: 4.6.2
- メンテナー: ErisPulse
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォームの概要: OneBotはチャットボットアプリケーションのインターフェース標準です
- アダプター名: OneBotAdapter
- 対応するプロトコル/APIバージョン: OneBot V11
- 多アカウントのサポート: デフォルトでマルチアカウントアーキテクチャ、複数のOneBotアカウントを同時に設定および実行できます
- 設定のキー名: `OneBotAdapter`

## v5范式更新（4.3.0から）

このアダプターはv5范式への対応を完了しました（段階的なアップグレード、APIの互換性を保持）：

- **BaseConverterの継承**: コンバーターの共通フィールド（id/time/platform/self/raw）は、フレームワークのbuild_base_eventによって構築され、OB11のフィールド名（echo/time/self_id）に上書きされます
- **spawn_backgroundタスクの所有**: Clientモードの接続タスクはRuntime.spawn_backgroundを使用するよう変更されました（所有者に属し、シャットダウン時に自動的に回収されます）
- **フレームワークのソフト依存**: アダプターのインストール時にErisPulseのハード依存を宣言しなくなり、pipの解析時にフレームワークのバージョンを調整する必要がありません。実行時にErisPulse>=2.7.1を検出し、バージョンが低すぎる場合はログに警告を出します
- **起動時のバージョンログ**: 初期化時にOneBotAdapter vX.Y.Zがロードされたことを出力します

既存の機能（4.2.0から対応）：マルチアカウント、Api DSL標準アクションマッピング（get_self_info→get_login_infoなど）、Request DSL（友達/グループリクエスト承認：event.approve() / event.reject()）、EventMixin、i18n。

4.3.1からリクエストイベントの処理は規格に従って実装され、以下の[標準化対応](#標準化対応)の章を参照してください。

---

## 標準Apiアクション（Api DSL）

アダプターはOneBot12標準アクション名を自動的にOB11アクション名にマッピングし、モジュールはプラットフォームを跨いで統一して呼び出すことができます：

| OB12標準アクション | OB11アクション | 説明 |
|--------------|-----------|------|
| get_self_info | get_login_info | フィールドの標準化 user_id/user_name/user_displayname |
| get_user_info | get_stranger_info | フィールドの標準化 |
| delete_message | delete_msg | メッセージの撤回 |
| leave_group | set_group_leave | グループから退出 |
| get_friend_list | get_friend_list | アクション名が一致し、デフォルトで透過 |
| get_group_info | get_group_info | アクション名が一致し、デフォルトで透過 |
| upload_file | upload_group_file / upload_private_file | 拡張 group_id/user_idのオプションパラメータ、filetypeは自動的に検出してルーティング |

### 基本的な使い方

```python
from ErisPulse import sdk
onebot = sdk.adapter.get("onebot11")

# ロボット情報を取得
result = await onebot.Api.get_self_info()
print(result["data"]["user_id"], result["data"]["user_name"])

# メッセージを撤回
await onebot.Api.delete_message(message_id=123456)

# グループファイルをアップロード（filetypeは自動的に検出してupload_group_fileにルーティング）
result = await onebot.Api.upload_file(group_id=123456, file="/path/to/file.zip")

# 指定したアカウントを使用（マルチアカウント）
result = await onebot.Api.Using("main").get_self_info()

# マッピングされていないOB11アクションはcall()を使って実行（NapCat/Lagrangeなどの拡張に共通）
result = await onebot.Api.call("send_poke", group_id=123, user_id=456)
```

### OB11プロトコルの拡張（NapCat/go-cqhttp/SnowLuma に共通）

頻繁に使用される拡張アクションは型付きメソッドとして封印され（`OB11ExtensionApi` mixin）、IDEの補完がサポートされています：

```python
await onebot.Api.send_poke(user_id=789, group_id=123456)
await onebot.Api.set_msg_emoji_like(message_id=123, emoji_id="76")
await onebot.Api.mark_msg_as_read(group_id=123456)
result = await onebot.Api.get_group_msg_history(group_id=123456, count=20)
await onebot.Api.set_essence_msg(message_id=123)
result = await onebot.Api.ocr_image(image="https://example.com/img.png")
```

> 拡張アクションは直接OB11アクション名を使用し、プラットフォームのプレフィックスは付けません。少数の未封印のアクションは`Api.call("action_name", ...)`を使って呼び出します。

### Sendのクエリメソッド（廃止済み）

以下のSendメソッドはまだ使用可能ですが、廃止済みとしてマークされています。Api DSLの使用を推奨します：

| Sendメソッド（廃止） | Api DSLの代替 |
|------------------|-------------|
| `Send.GetLoginInfo()` | `Api.get_self_info()` |
| `Send.GetFriendList()` | `Api.get_friend_list()` |
| `Send.GetGroupInfo()` | `Api.get_group_info(group_id)` |
| `Send.GetGroupList()` | `Api.get_group_list()` |
| `Send.GetGroupMemberInfo(uid)` | `Api.get_group_member_info(gid, uid)` |
| `Send.GetGroupMemberList()` | `Api.get_group_member_list(gid)` |
| `Send.GetMsg(mid)` | `Api.call("get_msg", message_id=mid)` |
| `Send.GetForwardMsg(id)` | `Api.call("get_forward_msg", id=id)` |

## 標準化対応

このセクションは、アダプターがErisPulseの標準化規格に準拠している動作を説明します。規格の詳細はSDKドキュメントの《リクエスト操作規格》（`docs/ja/standards/request-action-spec.md`）と《APIレスポンス規格》（`docs/ja/standards/api-response.md`）を参照してください。

### リクエストイベントの処理（4.3.1から）

アダプターはリクエスト操作規格に従ってリクエストイベントの受信と応答を実装します：

- **コンテキストの保持**: イベントのエントリポイントは`request_id`を`{request_type, sub_type, group_id, account, ts}`にマッピングし、キャッシュします（TTL 3600秒、上限512件、リクエスト処理が成功した後にクリアされます）、後続の`accept()`/`reject()`ルーティングに使用されます
- **エンドポイントの優先度**: `accept()`/`reject()`のkwargsによる明示的なパラメータ（`request_type`/`sub_type`/`group_id`は予約名）> イベントの保持されたコンテキスト > フレンドエンドポイント（`set_friend_add_request`）に回帰し、WARNINGを出力します
- **グループ招待/グループ参加リクエスト**: `request_type == "group"`の場合は、`set_group_add_request`に正しくルーティングされます（グループ参加`sub_type="add"`、招待`sub_type="invite"`）
- **廃止の説明**: 4.3.1以前は、リクエストタイプを指定するために非公開パラメータ`_request_type`を使用していましたが、廃止され、渡されても無視されます

### call_apiのエラーハンドリング

- アカウントが接続されていない、または接続が閉じられている場合、`call_api`は`ConnectionError`をスローせず、標準の失敗レスポンス（`status="failed"`、`retcode=33001`）を返します
- API呼び出しがタイムアウトした場合も、標準の失敗レスポンス（`retcode=33001`）を返します

### アカウントフィールドの両方の互換性

- `call_api`は標準フィールド`account_id`と旧フィールド名`_account_id`（標準名が優先）の両方を受け入れます；フレームワークApiDSLは自動的に適応し、モジュールコードでは`account_id`を使用することを推奨します
- Send DSLの全メソッドは`send_context`を読み取ります：イベントチェーン内では自動的に現在のイベントのソースアカウントを使用し、明示的に`Using()`で指定されたアカウントが優先されます

### エラーコード規格

| retcode | 含意 | 発生場面 |
|---------|------|----------|
| 0 | 成功 | アクションが正常に実行された |
| 33001 | ネットワークエラー | アカウントが接続されていない、接続が閉じられている、API呼び出しがタイムアウトした |
| 10002 | 対応していないアクション | 実装されていないアクションを呼び出した |
| 10003 | パラメータエラー | 必要なパラメータが不足している |

> プラットフォームの元のレスポンスデータは`onebot11_raw`フィールドに保持されます。

---

## 対応するメッセージ送信タイプ

すべての送信メソッドはチェーン式の構文で実現されます。例えば：
```python
from ErisPulse.Core import adapter
onebot = adapter.get("onebot11")

# デフォルトアカウントを使用して送信
await onebot.Send.To("group", group_id).Text("Hello World!")

# 特定のアカウントを使用して送信
await onebot.Send.Using("main").To("group", group_id).Text("メインアカウントからのメッセージ")

# チェーン式修飾：@ユーザー + レプリー
await onebot.Send.To("group", group_id).At(123456).Reply(msg_id).Text("返信メッセージ")

# @全員
await onebot.Send.To("group", group_id).AtAll().Text("お知らせメッセージ")
```

### 基礎的な送信メソッド

- `.Text(text: str)`：純粋なテキストメッセージを送信します。
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：画像を送信します（URL、Base64、またはbytesをサポート）。
- `.Voice(file: Union[str, bytes], filename: str = "voice.amr")`：音声メッセージを送信します。
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：動画メッセージを送信します。
- `.Face(id: Union[str, int])`：QQ絵文字を送信します。
- `.File(file: Union[str, bytes], filename: str = "file.dat")`：ファイルを送信します（自動的にタイプを判断します）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12形式のメッセージを送信します（自動的にOB11に変換します）。
- `.Recall(message_id: Union[str, int])`：メッセージを撤回します。

### グループ操作メソッド

以下のメソッドは`To("group", group_id)`で指定されたグループを対象とし、グループコンテキストを使用して操作を実行します：

- `.Kick(user_id, reject_add_request=False)`：グループメンバーを蹴ります。
- `.Ban(user_id, duration=1800)`：グループメンバーを禁止します（秒単位）、0は解禁を意味します。
- `.WholeBan(enable=True)`：全員禁止をオン/オフします。
- `.SetAdmin(user_id, enable=True)`：グループ管理者を設定/解除します。
- `.SetCard(user_id, card="")`：グループ名前を設定します。
- `.SetGroupName(name)`：グループ名を変更します。
- `.Leave(is_dismiss=False)`：グループを退きます（グループ主は解散できます）。
- `.SetTitle(user_id, title="")`：グループタイトルを設定します。
- `.SetPortrait(file)`：グループアイコンを設定します。

### クエリメソッド

- `.GetMsg(message_id)`：メッセージの内容を取得します。
- `.GetForwardMsg(id)`：転送メッセージを取得します。
- `.GetLoginInfo()`：現在のログイン情報（アカウント）を取得します。
- `.GetFriendList()`：友達リストを取得します。
- `.GetGroupInfo()`：グループ情報（`To("group", group_id)`が必要）を取得します。
- `.GetGroupList()`：グループリストを取得します。
- `.GetGroupMemberInfo(user_id)`：グループメンバー情報（`To("group", group_id)`が必要）を取得します。
- `.GetGroupMemberList()`：グループメンバーリスト（`To("group", group_id)`が必要）を取得します。

### 友達操作メソッド

- `.Like(user_id, times=1)`：友達にいいねを送ります（最大10回）。

### チェーン式修飾メソッド（組み合わせて使用可能）

チェーン式修飾メソッドは`self`を返し、チェーン式で呼び出すことができます。最終的な送信メソッドの前に呼び出す必要があります：

- `.At(user_id: Union[str, int], name: str = None)`：指定したユーザーを@します（複数回呼び出すことができます）。
- `.AtAll()`：全員を@します。
- `.Reply(message_id: Union[str, int])`：指定したメッセージに返信します。

### チェーン式呼び出しの例

```python
# 基礎的な送信
await onebot.Send.To("group", 123456).Text("Hello")

# @1人のユーザー
await onebot.Send.To("group", 123456).At(789012).Text("こんにちは")

# @複数のユーザー
await onebot.Send.To("group", 123456).At(111).At(222).At(333).Text("皆さんこんにちは")

# OneBot12形式のメッセージを送信
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await onebot.Send.To("group", 123456).Raw_ob12(ob12_msg)

# いいねを送る
await onebot.Send.Like(123456, times=10)

# グループメンバーを禁止
await onebot.Send.To("group", 123456).Ban(789012, duration=3600)

# 解禁
await onebot.Send.To("group", 123456).Ban(789012, duration=0)

# メンバーを蹴る
await onebot.Send.To("group", 123456).Kick(789012)

# グループ管理者を設定
await onebot.Send.To("group", 123456).SetAdmin(789012)

# グループ名を変更
await onebot.Send.To("group", 123456).SetGroupName("新しいグループ名")

# グループ情報を取得
result = await onebot.Send.To("group", 123456).GetGroupInfo()

# 指定されたアカウントで操作
await onebot.Send.Using("main").To("group", 123456).Ban(789012)
```

### 対応していないタイプの処理

未定義の送信メソッドを呼び出した場合、アダプターはテキストの提示を返します：
```python
# 存在しないメソッドを呼び出す
await onebot.Send.To("group", 123456).SomeUnsupportedMethod(arg1, arg2)
# 実際の送信: "[対応していない送信タイプ] メソッド名: SomeUnsupportedMethod, パラメータ: [...]"
```

## リクエスト操作（Request DSL）

アダプターはリクエスト操作DSLを提供し、友達リクエストとグループリクエスト（グループ参加/招待）の承認/拒否操作に使用できます。

### Eventの高速メソッド

リクエストイベントは`event.approve()`と`event.reject()`の高速メソッドをサポートし、内部でRequest DSLを自動的に呼び出します：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    comment = event.get("comment", "")

    if comment == "passphrase":
        await event.approve()
    else:
        await event.reject()

@request.on_group_request()
async def handle_group_request(event):
    group_id = event.get("group_id")
    await event.approve()
```

### 手動でRequest DSLを呼び出す

```python
# リクエストを承認
await onebot.Request("flag_string").accept()

# リクエストを拒否
await onebot.Request("flag_string").reject()

# 指定されたアカウントで操作
await onebot.Request("flag_string").Using("main").accept()
```

### 完全な例

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    comment = event.get("comment", "")

    # 方法1: Eventの高速メソッドを使用
    if comment == "passphrase":
        await event.approve()
    else:
        await event.reject()

    # 方法2: Request DSLを使用
    flag = event.get("flag")
    if comment == "passphrase":
        await onebot.Request(flag).accept()
    else:
        await onebot.Request(flag).reject()
```

### リクエスト操作の戻り値

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "",
    "message": ""
}
```

## イベントタイプのマッピング

### 標準OB12マッピング

| OB11の元のタイプ | 変換後のdetail_type | 説明 |
|--------------|-------------------|------|
| message_type: private | `private` | プライベートメッセージ |
| message_type: group | `group` | グループメッセージ |
| request_type: friend | `friend` | 友達リクエスト |
| request_type: group | `group` | グループリクエスト |
| meta_event_type: heartbeat | `heartbeat` | ハートビート |
| notice_type: group_upload | `group_file_upload` | グループファイルアップロード |
| notice_type: group_admin | `group_admin_change` | グループ管理者の変更 |
| notice_type: group_increase | `group_member_increase` | グループメンバーの増加 |
| notice_type: group_decrease | `group_member_decrease` | グループメンバーの減少 |
| notice_type: group_ban | `group_ban` | グループ禁止 |
| notice_type: friend_add | `friend_increase` | 友達の追加 |
| notice_type: friend_delete | `friend_decrease` | 友達の削除 |
| notice_type: group_recall / friend_recall | `message_recall` | メッセージの撤回 |

### プラットフォーム固有のイベント（onebot11_プレフィックス）

| OB11の元のタイプ | 変換後のdetail_type | 説明 |
|--------------|-------------------|------|
| meta_event_type: lifecycle | `onebot11_lifecycle` | OneBot実装のライフサイクル |
| notify + sub_type: honor | `onebot11_honor` | グループの名誉変更 |
| notify + sub_type: poke | `onebot11_poke` | ぽちり |
| notify + sub_type: lucky_king | `onebot11_lucky_king` | グループのラッキー王 |
| CQコードの未知のタイプ | メッセージセグメント `onebot11_{type}` | 未認識のCQコード |

### イベントの例

```json
// 友達リクエスト
{
  "type": "request",
  "detail_type": "friend",
  "user_id": "789012",
  "comment": "友達を追加してください",
  "request_id": "flag_abc123",
  "flag": "flag_abc123"
}

// ハートビート
{
  "type": "meta_event",
  "detail_type": "heartbeat",
  "interval": 5000,
  "status": {...}
}

// ライフサイクル（プラットフォーム固有）
{
  "type": "meta_event",
  "detail_type": "onebot11_lifecycle",
  "sub_type": "enable"
}

// ぽちり（プラットフォーム固有）
{
  "type": "notice",
  "detail_type": "onebot11_poke",
  "group_id": "123456",
  "user_id": "789012",
  "target_id": "345678"
}

// グループのラッキー王（プラットフォーム固有）
{
  "type": "notice",
  "detail_type": "onebot11_lucky_king",
  "group_id": "123456",
  "user_id": "789012",
  "target_id": "345678"
}

// 名誉変更（プラットフォーム固有）
{
  "type": "notice",
  "detail_type": "onebot11_honor",
  "group_id": "123456",
  "user_id": "789012",
  "honor_type": "talkative"
}

// CQコード拡張メッセージセグメント
{
  "type": "message",
  "message": [
    {"type": "onebot11_shake", "data": {}}
  ]
}
```

### 拡張フィールドの説明

- すべての固有フィールドは`onebot11_`プレフィックスで識別されます
- 元のイベントデータは`onebot11_raw`フィールドに保持されます
- 元のイベントタイプは`onebot11_raw_type`フィールドに保持されます
- メッセージ内容のCQコードは対応するメッセージセグメントに変換されます（標準タイプはプレフィックスなし、未知タイプは`onebot11_`プレフィックスを付ける）
- レプリーメッセージには`reply`タイプのメッセージセグメントが追加されます
- @メッセージには`mention`タイプのメッセージセグメントが追加されます

## イベント拡張メソッド

OneBot11アダプターはイベントオブジェクトに以下のプラットフォーム固有のメソッドを登録し、イベントハンドラで直接呼び出すことができます：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    raw_event = event.get_raw_event()
    raw_self_id = event.get_raw_self_id()
    sender_info = event.get_sender_info()
    sender_role = event.get_sender_role()
```

### メソッドリスト

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `get_raw_event()` | `dict` | OneBot11の完全な元のイベントデータを取得します |
| `get_raw_self_id()` | `str` | 元のself_id（BotのQQ番号）を取得します |
| `get_sender_info()` | `dict` | 完全な送信者情報を取得します（nickname、role、levelなどの含まれる） |
| `get_sender_role()` | `str` | 送信者がグループ内の役割を取得します（owner/admin/member） |
| `get_sender_level()` | `int` | 送信者のレベルを取得します |
| `get_sender_title()` | `str` | 送信者のグループタイトルを取得します |
| `is_system_message()` | `bool` | 送信者がシステムメッセージかどうかを判断します（sub_type == "system"） |

### 使用例

```python
from ErisPulse.Core.Event import message, command

@message.on_group_message()
async def handle_group(event):
    role = event.get_sender_role()
    if role == "admin" or role == "owner":
        await event.reply("管理者さん、こんにちは！")

    title = event.get_sender_title()
    if title:
        await event.reply(f"あなたのタイトルは: {title}")

@command("whoami")
async def whoami(event):
    info = event.get_sender_info()
    nickname = info.get("nickname", "不明")
    level = event.get_sender_level()
    await event.reply(f"ニックネーム: {nickname}, レベル: {level}")
```

## 設定オプション

OneBot11アダプターはマルチアカウントアーキテクチャを採用しており、各アカウントは独立に設定されます。設定のキー名は`OneBotAdapter`です。

### アカウント設定フィールド

| フィールド | 型 | 必須 | デフォルト値 | 説明 |
|------|------|------|--------|------|
| `bot_id` | `str` | はい | `""` | ロボットのQQ番号、アカウントを識別するために使用されます |
| `mode` | `str` | いいえ | `"server"` | 実行モード：`"server"`（パッシブリッスン）または `"client"`（アクティブ接続） |
| `url` | `str` | いいえ | `"ws://127.0.0.1:3001"` | ClientモードのWebSocketアドレス |
| `token` | `str` | いいえ | `""` | 認証トークン（Clientモードの接続トークン / Serverモードの検証トークン） |
| `server_path` | `str` | いいえ | `"/"` | ServerモードのWebSocketパス |
| `enabled` | `bool` | いいえ | `true` | そのアカウントを有効にするかどうか |
| `name` | `str` | いいえ | `""` | アカウントの備考名 |

### 内部デフォルト値

- 再接続間隔：30秒
- API呼び出しのタイムアウト：30秒

### 設定例

```toml
[OneBotAdapter.accounts.main]
bot_id = "123456789"
mode = "server"
server_path = "/onebot-main"
token = "main_token"
enabled = true

[OneBotAdapter.accounts.backup]
bot_id = "987654321"
mode = "client"
url = "ws://127.0.0.1:3002"
token = "backup_token"
enabled = true

[OneBotAdapter.accounts.test]
bot_id = "111222333"
mode = "client"
url = "ws://127.0.0.1:3003"
enabled = false
```

### デフォルト設定

アカウントが設定されていない場合、アダプターは自動的に以下のように作成されます：
```toml
[OneBotAdapter.accounts.default]
bot_id = ""
mode = "server"
server_path = "/"
enabled = true
```

## 送信メソッドの戻り値

すべての送信メソッドはTaskオブジェクトを返し、awaitで送信結果を取得できます。返り値はErisPulseアダプターの標準化された返り値規格に従います：

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "123456",
    "message": "",
    "onebot11_raw": {...}
}
```

### 多アカウント送信の構文

```python
# アカウント選択メソッド
await onebot.Send.Using("main").To("group", 123456).Text("メインアカウントのメッセージ")
await onebot.Send.Using("backup").To("group", 123456).Image("http://example.com/image.jpg")

# bot_idでアカウントを選択
await onebot.Send.Using("123456789").To("group", 123456).Text("QQ番号で選択")

# API呼び出し方式
await onebot.call_api("send_msg", account_id="main", group_id=123456, message="Hello")
```

### アカウント解析の優先順位

`call_api`と`Using()`で`account_id`パラメータの解析の優先順位は以下の通りです：
1. アカウント名と正確に一致する
2. `bot_id`フィールドと一致する
3. アカウントの任意の`str`型フィールドと一致する
4. 最初に有効なアカウントに回帰する

## 非同期処理メカニズム

OneBot11アダプターは非同期非ブロッキング設計を採用しており、以下のことを保証します：
1. メッセージ送信はイベント処理ループをブロックしません
2. 複数の並行送信操作を同時に実行できます
3. APIの応答を適切に処理できます
4. WebSocket接続をアクティブな状態に保ちます
5. 各アカウントが独立して実行されるマルチアカウントの並行処理

## エラーハンドリング

アダプターは包括的なエラーハンドリングメカニズムを提供しています：
1. ネットワーク接続の異常は自動的に再接続されます（各アカウントごとに独立した再接続が可能、間隔は30秒）
2. API呼び出しのタイムアウト処理（固定30秒のタイムアウト、タイムアウト時は`retcode=33001`の標準失敗レスポンスを返します）
3. アカウントが接続されていない、または接続が閉じている場合、`call_api`は`retcode=33001`の標準失敗レスポンスを返し、`ConnectionError`はスローされません
4. 接続失敗時は間隔に従って自動的に再試行します

## イベント処理の強化

マルチアカウントモードでは、すべてのイベントに自動的にアカウント情報が追加されます：
```python
{
    "type": "message",
    "detail_type": "private",
    "self": {"user_id": "123456789", "platform": "onebot11"},
    "platform": "onebot11",
    // ... その他のイベントフィールド
}
```

アダプターは自動的に`self_id → account_name`のマッピングを維持し、`event.reply()`は手動でアカウントを指定しなくても、正しく送信元アカウントにルーティングされます。

## 管理インターフェース

```python
# すべてのアカウント情報を取得
accounts = onebot.accounts

# アカウントの接続状態をチェック
connection_status = {
    account_id: connection is not None and not connection.closed
    for account_id, connection in onebot.connections.items()
}

# アカウントの有効/無効を動的に変更（アダプターの再起動が必要）
onebot.accounts["test"].enabled = False
```

## self_idの自動マッピング

アダプターはOneBotの`self_id`（QQ番号）から`account_name`へのマッピングを自動的に確立し、イベントの返信ルーティングに使用します：

```python
# アダプター内部で自動的に完了
# イベントを受け取ったとき、self.user_idフィールドはbot_idに設定されます
# アダプターは自動的に記録します: self_id("123456789") → account_name("main")

# そのためevent.reply()は正しくアカウントにルーティングされます
@message.on_message()
async def handler(event):
    await event.reply("正しくルーティングされたアカウントに自動送信")
```



### OneBot12 适配

# OneBot12プラットフォームの機能ドキュメント

OneBot12Adapterは、OneBot V12プロトコルに基づいて構築されたアダプタであり、ErisPulseフレームワークのベースラインプロトコルアダプタです。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.6.2
- 維持者: ErisPulse
- プロトコルバージョン: OneBot V12
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要: OneBot V12は、ErisPulseフレームワークのベースラインプロトコルである汎用的なチャットボットアプリケーションインターフェース標準です。
- アダプタ名: OneBot12Adapter
- 対応プロトコル/APIバージョン: OneBot V12
- 多アカウント対応: 完全な多アカウントアーキテクチャ、複数のOneBot12アカウントを同時に設定・実行可能

## v5 ファンタジーの更新（4.3.0）

本アダプタはv5ファンタジーに準拠しています（段階的アップグレード、API互換性保持）：

- **BaseConverterの継承**: コンバーターの共通フィールド（id/time/platform/self/raw）は、フレームワークの build_base_event によって構築され、OB11のフィールド名（echo/time/self_id）で上書きされます。
- **spawn_backgroundタスクの所有者**: Clientモードの接続タスクはRuntime.spawn_backgroundに変更され、所有者（owner）が所属し、シャットダウン時に自動的にリソースを回収します。
- **フレームワークのソフト依存**: アダプタのインストール時にErisPulseのハード依存を宣言せず、pipの解析時にフレームワークのバージョンを調整するのを避けています。実行時にErisPulse>=2.7.1を検出し、バージョンが低すぎる場合はログを出力します。
- **起動時のバージョンログ**: 初期化時にOneBot12Adapter vX.Y.Zがロードされたことを出力します。

既存の機能（4.2.0からサポート）：多アカウント、Api DSL標準アクションマッピング（get_self_info→get_login_infoなど）、Request DSL（友人/グループリクエスト承認：event.approve() / event.reject()）、EventMixin、i18n。

## 標準化の対応

本節では、ErisPulseの標準化規格に準拠したアダプタの動作について説明します。規格の詳細は、SDKドキュメントの《リクエスト操作規格》（`docs/ja/standards/request-action-spec.md`）と《APIレスポンス規格》（`docs/ja/standards/api-response.md`）を参照してください。

### リクエストイベントとRequest DSL

- **request_idの保証**: リクエストイベントの透過時に、最上位の `request_id` フィールドを保証します（原生の `request_id` が優先され、OB11スタイルの実装では `flag` フィールドにマッピングされます；両方がない場合は合成されません）。Request DSLが使用するためです。
- **デフォルトアカウントの回帰**: `Request` DSL（`handle_quick_request`アクションに基づく）が明示的に `Using()` を指定してアカウントを指定しない場合、リクエストイベントの元アカウント（`request_context`）に回帰し、イベントチェーン内で `event.approve()`/`event.reject()`が正しくルーティングされるようにします。

### call_apiのエラー処理

- アカウントが接続されていない、または接続が閉じられている場合、`call_api`は `ConnectionError`をスローせず、標準の失敗レスポンス（`status="failed"`、`retcode=33001`）を返します。
- API呼び出しがタイムアウトした場合も、標準の失敗レスポンス（`retcode=33001`）を返します。

### アカウントフィールドの両対応とsend_context

- `call_api`は、標準フィールド `account_id` と旧フィールド名 `_account_id`（標準名が優先）の両方を受け付けます；フレームワークApiDSLは自動的に適応し、モジュールコードでは `account_id` を推奨します。
- `Send`/`Recall`/`Edit`/`Batch`の全メソッドは `send_context`を読み取ります：イベントチェーン内では自動的に現在のイベントの元アカウントを使用し、明示的に `Using()`で指定したアカウントが優先されます。

### イベントフィールドの注入

- すべてのイベントに `self.account_id`（元アカウント名）が注入され、多アカウントモードではイベントが正しく元アカウントにルーティングされます。
- すべてのイベントに `onebot12_raw_type`フィールドが必須で含まれます（元のイベントタイプ、イベント変換規格に準拠）。
- 表情/ステッカーのメッセージセグメント名は `onebot12_sticker`です（`.Sticker()`メソッド内部でこのセグメントを送信します）。

### エラーコード規格

| retcode | 含意 | 発生場面 |
|---------|------|----------|
| 0 | 成功 | アクションが正常に実行された |
| 33001 | ネットワークエラー | アカウントが接続されていない、接続が閉じられている、API呼び出しのタイムアウト |
| 10002 | 対応しないアクション | バックエンドが対応していないアクションリクエスト |
| 10003 | パラメータエラー | 必要なパラメータが不足している |

> バックエンドが返した元のレスポンスデータは `onebot12_raw`フィールドに保持されます。

---

## 標準APIアクション（Api DSL）

OneBot12バックエンドは、すべてのOB12標準アクション名を原生でサポートし、Api DSLはデフォルトでcall_apiを透過的に委譲します（マッピングは不要）：

```python
from ErisPulse import sdk
ob12 = sdk.adapter.get("onebot12")

result = await ob12.Api.get_self_info()
result = await ob12.Api.get_friend_list()
await ob12.Api.delete_message(message_id="MSG_ID")

# アカウントの指定（多アカウント）
result = await ob12.Api.Using("main").get_self_info()

# プラットフォーム拡張アクション
result = await ob12.Api.call("extend_action", param=1)
```

> 対応するアクションは、バックエンドの実装（NapCat/Lagrange/LLOneBotなど）に準拠します；対応していないアクションは、エラーを返してバックエンドに透過的に返されます。

---

## リクエスト操作（Request DSL）

OneBot12標準のhandle_quick_requestアクションに基づき、友人リクエストとグループ参加招待の承認/拒否を処理します。

### Eventの便利メソッド

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "onebot12":
        return
    comment = event.get("comment", "")
    if comment == "passphrase":
        await event.approve()      # 承認
    else:
        await event.reject()       # 拒否
```

### 手動でのRequest DSLの呼び出し

```python
await ob12.Request("request_flag").accept()
await ob12.Request("request_flag").reject()
await ob12.Request("request_flag").Using("main").accept()
```

---

## 対応するメッセージ送信タイプ

すべての送信メソッドは、チェーン式の構文で実現されます。例えば：

```python
from ErisPulse.Core import adapter
onebot12 = adapter.get("onebot12")

# デフォルトアカウントを使用して送信
await onebot12.Send.To("group", group_id).Text("Hello World!")

# 特定のアカウントを指定して送信
await onebot12.Send.To("group", group_id).Account("main").Text("メインアカウントからのメッセージ")
```

### 大小文字を区別しない呼び出し

すべての送信メソッドとチェーン式修飾メソッドは、大小文字を区別しない呼び出しをサポートし、アダプタは正しい標準メソッド名に自動的にマッピングします：

```python
# 以下のすべての呼び出しは等価です
await onebot12.Send.To("user", 123).Text("hello")
await onebot12.Send.To("user", 123).text("hello")
await onebot12.Send.To("user", 123).TEXT("hello")

# チェーン式修飾メソッドも同様にサポートされます
await onebot12.Send.To("group", 123).At(456).Text("hello")
await onebot12.Send.To("group", 123).at(456).TEXT("hello")
await onebot12.Send.To("group", 123).AT(456).text("hello")
```

### 対応していないメソッドの呼び出し

存在しないメソッドを呼び出した場合、アダプタは例外をスローするのではなく、フレンドリーなテキストの応答を返します：

```python
# 対応していないメソッドを呼び出す
result = await onebot12.Send.To("user", 123).UnsupportedMethod("test")

# 返される結果は送信されたテキストメッセージです
# メッセージ内容: [対応していない送信タイプ] メソッド名: UnsupportedMethod, パラメータ: [args[0]: 'test']
```

### 基本メッセージタイプ

- `.Text(text: str)`：テキストメッセージを送信
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：画像メッセージを送信（URL、Base64、またはbytesをサポート）
- `.Audio(file: Union[str, bytes], filename: str = "audio.ogg")`：音声メッセージを送信
- `.Voice(file: Union[str, bytes], filename: str = "voice.ogg")`：音声メッセージを送信（Audioの別名、OneBot11と互換性がある）
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：動画メッセージを送信

### チェーン式修飾メソッド（selfを返してチェーン呼び出しをサポート）

- `.At(user_id: Union[str, int])`：ユーザーを@する（複数回呼び出し可能）
- `.AtAll()`：全員を@する
- `.Reply(message_id: Union[str, int])`：メッセージに返信する

### 原始メッセージの送信

- `.Raw_ob12(message: Union[Dict, List[Dict]], **kwargs)`：OneBot12の原始形式のメッセージを送信（命名規則に準拠）

### その他のメッセージタイプ

- `.Sticker(file_id: str)`：スタンプ/ステッカーを送信（`onebot12_sticker`メッセージセグメント）
- `.Location(latitude: float, longitude: float, title: str = "", content: str = "")`：位置情報を送信

### 管理機能

- `.Recall(message_id: Union[str, int])`：メッセージを撤回する
- `.Edit(message_id: Union[str, int], content: Union[str, List[Dict]])`：メッセージを編集する
- `.Raw(message_segments: List[Dict])`：OneBot12の原生メッセージセグメントを送信
- `.Batch(target_ids: List[str], message: Union[str, List[Dict]], target_type: str = "user")`：複数の宛先にメッセージを送信

## OneBot12標準イベント

OneBot12アダプタはOneBot12標準に完全に準拠しており、イベント形式は変換を必要とせず、フレームワークに直接送信されます。

### 新機能：元のイベントタイプフィールド

`standards/event-conversion.md`規格に準拠し、すべてのイベントは元のイベントタイプフィールド `onebot12_raw_type`を保持します：

```python
{
    "id": "event-id",
    "type": "message",              # イベントタイプ
    "onebot12_raw_type": "message", # 元のイベントタイプ（typeと同じ）
    "detail_type": "private",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "message": [{"type": "text", "data": {"text": "Hello"}}],
    "alt_message": "Hello",
    "time": 1234567890
}
```

### メッセージイベント (Message Events)

```python
# プライベートチャットメッセージ
{
    "id": "event-id",
    "type": "message",
    "onebot12_raw_type": "message",
    "detail_type": "private",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "message": [{"type": "text", "data": {"text": "Hello"}}],
    "alt_message": "Hello",
    "time": 1234567890
}

# グループチャットメッセージ
{
    "id": "event-id",
    "type": "message",
    "onebot12_raw_type": "message",
    "detail_type": "group",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "group_id": "group-id",
    "message": [{"type": "text", "data": {"text": "Hello group"}}],
    "alt_message": "Hello group",
    "time": 1234567890
}
```

### 通知イベント (Notice Events)

```python
# グループメンバーの追加
{
    "id": "event-id",
    "type": "notice",
    "onebot12_raw_type": "notice",
    "detail_type": "group_member_increase",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "operator_id": "operator-id",
    "sub_type": "approve",
    "time": 1234567890
}

# グループメンバーの削除
{
    "id": "event-id",
    "type": "notice",
    "onebot12_raw_type": "notice",
    "detail_type": "group_member_decrease",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "operator_id": "operator-id",
    "sub_type": "leave",
    "time": 1234567890
}
```

### リクエストイベント (Request Events)

```python
# 友人リクエスト
{
    "id": "event-id",
    "type": "request",
    "onebot12_raw_type": "request",
    "detail_type": "friend",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "comment": "申請メッセージ",
    "request_id": "request-flag",
    "flag": "request-flag",
    "time": 1234567890
}

# グループ招待リクエスト
{
    "id": "event-id",
    "type": "request",
    "onebot12_raw_type": "request",
    "detail_type": "group",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "comment": "申請メッセージ",
    "request_id": "request-flag",
    "flag": "request-flag",
    "sub_type": "invite",
    "time": 1234567890
}
```

### メタイベント (Meta Events)

```python
# ライフサイクルイベント
{
    "id": "event-id",
    "type": "meta_event",
    "onebot12_raw_type": "meta_event",
    "detail_type": "lifecycle",
    "self": {"user_id": "bot-id"},
    "sub_type": "enable",
    "time": 1234567890
}

# ハートビートイベント
{
    "id": "event-id",
    "type": "meta_event",
    "onebot12_raw_type": "meta_event",
    "detail_type": "heartbeat",
    "self": {"user_id": "bot-id"},
    "interval": 5000,
    "status": {"online": true},
    "time": 1234567890
}
```

## 設定オプション

### アカウント設定

各アカウントは以下のオプションを個別に設定できます：

- `mode`: そのアカウントの実行モード ("server" または "client")
- `server_path`: ServerモードでのWebSocketパス
- `server_token`: Serverモードでの認証トークン（オプション）
- `client_url`: Clientモードで接続するWebSocketのURL
- `client_token`: Clientモードでの認証トークン（オプション）
- `enabled`: そのアカウントを有効にするかどうか
- `platform`: プラットフォーム識別子、デフォルトは "onebot12"
- `implementation`: 実装識別子、例えば "go-cqhttp"（オプション）

### 設定例

```toml
[OneBotv12_Adapter.accounts.main]
mode = "server"
server_path = "/onebot12-main"
server_token = "main_token"
enabled = true
platform = "onebot12"
implementation = "go-cqhttp"

[OneBotv12_Adapter.accounts.backup]
mode = "client"
client_url = "ws://127.0.0.1:3002"
client_token = "backup_token"
enabled = true
platform = "onebot12"
implementation = "shinonome"

[OneBotv12_Adapter.accounts.test]
mode = "client"
client_url = "ws://127.0.0.1:3003"
enabled = false
```

### デフォルト設定

アカウントが設定されていない場合、アダプタは自動的に作成されます：

```toml
[OneBotv12_Adapter.accounts.default]
mode = "server"
server_path = "/onebot12"
enabled = true
platform = "onebot12"
```

## 送信メソッドの戻り値

### メッセージ送信メソッド

`.Text()`, `.Image()`, `.Raw_ob12()`などのすべてのメッセージ送信メソッドは、`asyncio.Task`オブジェクトを返し、`await`で送信結果を取得できます：

```python
task = await onebot12.Send.To("group", 123456).Text("Hello")
```

### チェーン式修飾メソッド

すべてのチェーン式修飾メソッド（`.At()`, `.AtAll()`, `.Reply()`）は`self`を返し、チェーン呼び出しが可能です：

```python
# 複数の修飾メソッドを組み合わせて使用
await onebot12.Send.To("group", 123456).Reply("msg123").At(789).At(790).Text("テキスト")
```

## APIレスポンスの標準

アダプタはErisPulseの標準化された返却規格を遵守します（`standards/api-response.md`）：

```python
# 成功レスポンス
{
    "status": "ok",              // 必須：実行ステータス
    "retcode": 0,                // 必須：返却コード（0は成功）
    "data": {                     // 必須：レスポンスデータ
        "message_id": "123456",
        "time": 1632847927.599013
    },
    "message_id": "123456",       // 必須：メッセージID（無ければ空文字列）
    "message": "",                // 必須：エラーメッセージ（成功時は空）
    "echo": "1234",               // オプション：リクエスト中のechoをそのまま返す
    "onebot12_raw": {...}        // オプション：元のレスポンスデータ
}

# 失敗レスポンス
{
    "status": "failed",           // 必須：実行ステータス
    "retcode": 10003,            // 必須：返却コード（0以外は失敗）
    "data": None,                // 必須：失敗時はnull
    "message_id": "",            // 必須：失敗時は空文字列
    "message": "必要なパラメータが不足しています",    // 必須：エラーメッセージ
    "echo": "1234",              // オプション：リクエスト中のechoをそのまま返す
    "onebot12_raw": {...}        // オプション：元のレスポンスデータ
}
```

### エラーコード規格

OneBot12標準のエラーコードに準拠します：

- **0**: 成功
- **1xxxx**: アクションリクエストエラー
- **2xxxx**: アクションハンドラーエラー
- **3xxxx**: アクション実行エラー（33001はネットワークタイムアウト）

### 多アカウント送信の構文

```python
# アカウント選択方法
await onebot12.Send.Using("main").To("group", 123456).Text("メインアカウントのメッセージ")
await onebot12.Send.Using("backup").To("group", 123456).Image("http://example.com/image.jpg")

# API呼び出し方法
await onebot12.call_api("send_message", account_id="main", 
    detail_type="group", group_id=123456, 
    content=[{"type": "text", "data": {"text": "Hello"}}])
```

## 非同期処理メカニズム

OneBot12アダプタは非同期非ブロッキング設計を採用しています：

1. メッセージ送信はイベント処理ループをブロックしません。
2. 複数の並行送信操作を同時に実行できます。
3. APIレスポンスは適切に処理されます。
4. WebSocket接続はアクティブな状態を維持します。
5. 複数のアカウントを並行して処理し、各アカウントは独立して動作します。

## エラー処理

アダプタは包括的なエラー処理メカニズムを提供します：

1. ネットワーク接続エラーは自動的に再接続されます（各アカウントごとに独立した再接続をサポートし、30秒の間隔で再接続されます）。
2. API呼び出しがタイムアウトした場合の処理（固定30秒のタイムアウト、タイムアウト時は `retcode=33001`の標準失敗レスポンスを返します）。
3. アカウントが接続されていない、または接続が閉じている場合、`call_api`は `retcode=33001`の標準失敗レスポンスを返し、`ConnectionError`をスローしません。
4. 対応していないメソッドの呼び出しは、フレンドリーなテキストの応答を返します。

## イベント処理の強化

多アカウントモードでは、すべてのイベントにアカウント情報が自動的に追加されます：

```python
{
    "type": "message",
    "onebot12_raw_type": "message",  // 元のイベントタイプ
    "detail_type": "private",
    "self": {"user_id": "123456"},  // 送信イベントのアカウントID（標準フィールド）
    "platform": "onebot12",
    // ... その他のイベントフィールド
}
```

## 管理インターフェース

```python
# すべてのアカウント情報を取得
accounts = onebot12.accounts

# アカウントの接続状態をチェック
connection_status = {
    account_id: connection is not None and not connection.closed
    for account_id, connection in onebot12.connections.items()
}

# アカウントの有効/無効切り替え（アダプタの再起動が必要）
onebot12.accounts["test"].enabled = False
```

## OneBot12標準の機能

### メッセージセグメントの標準

OneBot12は標準化されたメッセージセグメント形式を使用します：

```python
# テキストメッセージセグメント
{"type": "text", "data": {"text": "Hello"}}

# 画像メッセージセグメント
{"type": "image", "data": {"file_id": "image-id"}}

# メンションメッセージセグメント
{"type": "mention", "data": {"user_id": "user-id", "user_name": "Username"}}

# 返信メッセージセグメント
{"type": "reply", "data": {"message_id": "msg-id"}}
```

### APIの標準

OneBot12標準API規格に準拠します：

- `send_message`: メッセージを送信
- `delete_message`: メッセージを撤回
- `edit_message`: メッセージを編集
- `get_message`: メッセージを取得
- `get_self_info`: 自身の情報を取得
- `get_user_info`: ユーザー情報を取得
- `get_group_info`: グループ情報を取得

## 最適な実践

1. **設定管理**: 複数の用途を持つロボットを分けて管理するために、多アカウント設定の使用を推奨します。
2. **エラー処理**: 常にAPI呼び出しの返り値のステータスをチェックしてください。
3. **メッセージ送信**: 適切なメッセージタイプを使用し、対応していないメッセージを送信しないようにしてください。
4. **接続監視**: 定期的に接続状態をチェックし、サービスの可用性を確保してください。
5. **パフォーマンス最適化**: バッチ送信の場合はBatchメソッドを使用し、ネットワークのオーバーヘッドを減らしてください。
6. **メソッド呼び出し**: 推奨される大文字キャメルケース（例: `.Text()`）を使用することを推奨しますが、小文字形式もサポートしており、異なるプログラミングスタイルに適応できます（この方法は旧バージョンとの互換性がありません）。



### SnowLuma 适配

# SnowLumaプラットフォーム機能ドキュメント

SnowLumaAdapter は SnowLuma バックエンド（NTQQ hook）をベースに構築されたアダプターで、OneBot v11 プロトコルを使用して通信します。`ErisPulse-OneBot11Adapter[snowluma]` のオプション拡張としてインストールできます（`pip install "ErisPulse-OneBot11Adapter[snowluma]"`）。

---

## ドキュメント情報

- 対応モジュールバージョン: 0.3.4
- メンテナー: ErisPulse
- プロトコルバージョン: OneBot v11（NapCat/go-cqhttp 互換拡張）
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：SnowLuma は NTQQ hook ベースの QQ プロトコル実装で、API は全面的に NapCat に準拠しており、OneBot v11 プロトコルを通じてサービスを提供します（デフォルトポート：HTTP 3000、WS 3001）
- アダプター名：SnowLumaAdapter
- 対応プロトコル/API バージョン：OneBot V11（公式アクションカタログは全 200 アクションで、アダプターが全量カバー；NapCat と完全互換で、NapCat バックエンドに直接接続可能）
- マルチアカウント対応：デフォルトでマルチアカウントアーキテクチャを採用し、複数アカウントの同時設定・実行をサポート
- 設定キー名：`SnowLuma_Adapter`
- i18n：5 言語対応（zh-CN / zh-TW / en / ja / ru）

### OneBot11 アダプターとの関係

SnowLuma は OB11 プロトコルを使用しており、標準アクションとイベントの変換は OneBot11 アダプターと同型構造です（OB12 標準アクション名は自動マッピング）。
主な相違点：

1. **デフォルトは client モード**：SnowLuma WS（`ws://127.0.0.1:3001`）に能動的に接続するため、公開ネットワークでのリッスンは不要；さらに server（リバース WS）/ http（API+ポーリング）/ webhook（API+レポート）を含む合計 4 種類のモードをサポート
2. **bot_id の自動認識**：アカウント設定に QQ 番号を記入する必要はなく、アダプター起動後に自動検出し、`self_id → account_name` マッピングを維持します
3. **200 アクションの全量ラッピング**：型付きメソッドは 169 個（127 個の汎用拡張 + 42 個の SnowLuma 固有）、残りは Core 直呼び出し / ApiDSL パススルー / サーバー側エイリアスで、完全な対照表はアダプターリポジトリの [docs/api-coverage.md](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter/blob/main/docs/api-coverage.md) を参照してください
4. **結合転送拡張チェーン**：専用エンドポイント + `upload_forward_msg`（ノードをアップロードして resid を取得）+ `get_forward_msg`（転送内容を解析）の 3 段階フォールバック

---

## 標準Apiアクション（Api DSL）

アダプターは OneBot12 標準アクション名を OB11 アクション名へ自動的にマッピングし、モジュールからプラットフォーム間で統一的に呼び出せます：

| OB12 標準アクション | OB11 アクション | 説明 |
|--------------|-----------|------|
| get_self_info | get_login_info | フィールドの標準化 user_id/user_name/user_displayname |
| get_user_info | get_stranger_info | フィールドの標準化 |
| delete_message | delete_msg | メッセージの取り消し |
| leave_group | set_group_leave | グループからの退出 |
| upload_file | upload_group_file / upload_private_file | group_id/user_id をオプションパラメータとして拡張 |

### 基本的な使い方

```python
from ErisPulse import sdk
snowluma = sdk.adapter.get("snowluma")

# ボット情報を取得
result = await snowluma.Api.get_self_info()
print(result["data"]["user_id"], result["data"]["user_name"])

# メッセージを取り消す
await snowluma.Api.delete_message(message_id=123456)

# upload_file 拡張パラメータ（OB11 ファイルアップロードのバインド先、group_id/user_id はオプション）
await snowluma.Api.upload_file(type="path", name="doc.pdf", path="./doc.pdf", group_id="123456")
await snowluma.Api.upload_file(type="url", name="img.jpg", url="https://...", user_id="789")

# アカウントを指定（マルチアカウント）
result = await snowluma.Api.Using("main").get_self_info()

# サーバー側エイリアスなどの一部のアクションは call() エスケープハッチで呼び出し（SnowLuma/NapCat 共通）
result = await snowluma.Api.call("upload_foward_msg", messages=[...])  # upload_forward_msg のエイリアス
```

> **命名規約**：OB11 プロトコル拡張はアクション名（`send_poke`）をそのまま使用し、`snowluma.` プレフィックスは付けません。真にプラットフォーム固有の機能のみ `{prefix}.xxx` を使用します。

## 標準化への準拠

本セクションでは、アダプターが ErisPulse 標準化仕様に準拠した動作について説明します。仕様の詳細については、SDK ドキュメントの『リクエストアクション仕様』（`docs/ja/standards/request-action-spec.md`）と『API レスポンス仕様』（`docs/ja/standards/api-response.md`）を参照してください。

### リクエストイベント処理（0.3.3 以降）

アダプターはリクエストアクション仕様に従って、リクエストイベントの受信と応答を実装しています（OneBot11 アダプターと同構造）：

- **コンテキストの保持**：イベントの入口で `request_id` を `{request_type, sub_type, group_id, account, ts}` にマッピングしてキャッシュし（TTL 3600 秒、上限 512 件、リクエスト処理成功後にクリア）、後続の `accept()`/`reject()` ルーティングで使用できるようにします
- **エンドポイントルーティングの優先順位**：`accept()`/`reject()` の kwargs による明示的な引数指定（`request_type`/`sub_type`/`group_id` は予約名）> イベントで保持されたコンテキスト > フレンドエンドポイント（`set_friend_add_request`）へのフォールバックと WARNING 出力
- **グループ招待/参加リクエスト**：`request_type == "group"` の場合、正しく `set_group_add_request` にルーティングされます（参加は `sub_type="add"`、招待は `sub_type="invite"`）
- **非推奨の説明**：プライベートパラメータ `_request_type` でリクエストタイプを指定する方法は廃止されており、渡された場合は無視されます

### call_api エラーコード

- HTTP 呼び出しの失敗時（接続異常/タイムアウト）は、`retcode=33001` の標準失敗レスポンスを返します
- レスポンス形式の異常時（標準構造としてパースできない場合）は `retcode=34100` を返し、生データは `snowluma_raw` フィールドに保持されます

| retcode | 意味 | 発生シナリオ |
|---------|------|----------|
| 0 | 成功 | アクションの実行成功 |
| 33001 | ネットワークエラー | HTTP 呼び出しの失敗、API 呼び出しのタイムアウト |
| 34100 | プラットフォームエラー | レスポンス形式の異常（生データは `snowluma_raw` に保持） |

### アカウントフィールドのデュアル互換と send_context

- `call_api` は標準フィールド `account_id` と旧フィールド名 `_account_id` の両方を受け付けます（標準名が優先）。フレームワークの ApiDSL は自動的に適応するため、モジュールコードでは `account_id` の使用を推奨します
- Send DSL の全メソッドは `send_context` を読み取ります：イベントチェーン内では現在のイベント送信元アカウントを自動的に使用し、明示的に `Using()` で指定されたアカウントが優先されます

### イベントフィールドの正規化

- meta イベントのトップレベル `type` は `"meta"` に統一されます（従来の `meta_event` は使用されなくなりました）
- すべての固有フィールドには `snowluma_` プレフィックスが付けられ、生データは `snowluma_raw` に保持されます

---

## サポートされるメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実装されています。例：

```python
from ErisPulse import sdk
snowluma = sdk.adapter.get("snowluma")

# デフォルトアカウントで送信
await snowluma.Send.To("group", group_id).Text("Hello World!")

# 特定のアカウントを指定して送信
await snowluma.Send.Using("main").To("group", group_id).Text("メインアカウントからのメッセージ")

# チェーン修飾：@ユーザー + 返信
await snowluma.Send.To("group", group_id).At(123456).Reply(msg_id).Text("返信メッセージ")
```

### 基本的な送信メソッド

- `.Text(text: str)`：プレーンテキストメッセージを送信します。
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：画像を送信します（URL、Base64、bytes に対応）。
- `.Voice(file: Union[str, bytes], filename: str = "voice.amr")`：音声メッセージを送信します。
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：動画メッセージを送信します。
- `.Face(id: Union[str, int])`：QQ 絵文字を送信します。
- `.File(file: Union[str, bytes], filename: str = "file.dat")`：ファイルを送信します。
- `.MergeForward(nodes, title="チャット履歴の結合")`：結合転送メッセージを送信します（下節参照）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12 形式のメッセージを送信します（自動的に OB11 へ変換；node セグメントのみのリストは自動的に結合転送へルーティング）。
- `.Recall(message_id: Union[str, int])`：メッセージを取り消します。

### 結合転送

```python
nodes = [
    {
        "type": "node",
        "data": {
            "user_id": "10000",
            "nickname": "MyBot",
            "content": [{"type": "text", "data": {"text": "【1/3】タイトル\n本文…"}}],
        },
    },
]

# 結合転送を送信（3 段階のフォールバック、SnowLuma / NapCat バックエンドの両方に対応）：
# ① send_group/private_forward_msg 専用エンドポイント（NapCat ネイティブ、SnowLuma 互換）
# ② upload_forward_msg で resid を取得 → send_msg で forward セグメントを送信（SnowLuma 拡張リンク）
# ③ send_msg で node セグメントを直接送信
await snowluma.Send.To("group", group_id).MergeForward(nodes)

# 受信済みの結合転送メッセージを解析（受信 forward セグメントは onebot11_forward として透過され、data.id が resid）
result = await snowluma.Api.get_forward_msg(id="resid_xxx")
```

### グループ操作メソッド

以下のメソッドは `To("group", group_id)` で対象グループを指定する必要があります：

- `.Kick(user_id, reject_add_request=False)`：グループメンバーをキックします。
- `.Ban(user_id, duration=1800)`：グループメンバーをミュートします（秒）、0 はミュート解除を意味します。
- `.WholeBan(enable=True)`：全員ミュートの有効/無効を切り替えます。
- `.SetAdmin(user_id, enable=True)`：グループ管理者を設定/解除します。
- `.SetCard(user_id, card="")`：グループニックネームを設定します。
- `.SetGroupName(name)`：グループ名を変更します。
- `.Leave(is_dismiss=False)`：グループから退出します（オーナーは解散可能）。
- `.SetTitle(user_id, title="")`：グループタイトルを設定します。
- `.SetPortrait(file)`：グループアイコンを設定します。

### ポケ / ソーシャル

- `.GroupPoke(user_id)`：グループ内でポケを送ります（`To("group", group_id)` が必要）。
- `.FriendPoke(user_id)`：フレンドにポケを送ります。
- `.SendPoke(user_id)`：ポケを送信します（汎用）。
- `.SetMsgEmojiLike(message_id, emoji_id)`：メッセージへの絵文字リアクションを設定します。

### QQ スペース

- `.QzoneMsg(content)`：QQ スペースに投稿を公開します。
- `.QzoneLike(tid)` / `.QzoneUnlike(tid)`：いいね/いいね解除。
- `.QzoneComment(tid, content)`：コメントします。
- `.QzoneDelete(tid)`：削除します。

### グループファイル / メッセージ履歴 / 既読状態

- `.UploadGroupFile(file, name)`：グループファイルをアップロードします（`To("group", group_id)` が必要）。
- `.GetGroupFileUrl(file_id)`：グループファイルのダウンロードリンクを取得します。
- `.GetGroupMsgHistory(message_id=0, count=20)`：グループメッセージ履歴を取得します（message_id=0 は最新から開始）。
- `.GetFriendMsgHistory(user_id, count=20)`：フレンドのメッセージ履歴を取得します。
- `.MarkMsgAsRead(message_id)`：メッセージ ID ごとに既読をマークします。
- `.SetOnlineStatus(status)`：オンラインステータスを設定します。

### セッションへの送信（SnowLuma 拡張、グループチャット/プライベートチャットの自動ルーティング）

- `.AIRecord(character, text, chat_type=1)`：AI 音声をグループに送信します（`To("group", group_id)` が必要；キャラクターは `Api.get_ai_characters` から取得）。
- `.CustomFace(emoji_id, reply_to=None)`：アカウントのお気に入りスタンプを送信します（スタンプの表示スタイルを保持）。
- `.FlashMsg(fileset_id)`：フラッシュ転送メッセージを送信します（受信側でダウンロード可能）。
- `.ForwardSingle(message_id)`：単一のメッセージを現在のセッションに転送します。
- `.TuwenArk(title, desc, jump_url, summary="[シェア]", preview_url=...)`：画像・テキスト Ark カードを送信します。

### その他の Send 便利メソッド

| メソッド | 対応アクション | 説明 |
|------|---------|------|
| `.GroupReaction(msg_id, emoji_id)` | `set_group_reaction` | グループ絵文字リアクション |
| `.SetEssenceMsg(msg_id)` | `set_essence_msg` | エッセンスメッセージを設定 |
| `.DeleteEssenceMsg(msg_id)` | `delete_essence_msg` | エッセンスメッセージを解除 |
| `.SetFriendRemark(uid, remark)` | `set_friend_remark` | フレンドの備考を設定 |
| `.OcrImage(image)` | `ocr_image` | OCR 画像認識 |
| `.GetImage(file)` | `get_image` | 画像情報を取得 |
| `.GetRecord(file)` | `get_record` | 音声情報を取得 |
| `.FetchPttText(message_id)` | `fetch_ptt_text` | 音声のテキスト変換 |

### チェーン修飾メソッド（組み合わせて使用可能）

- `.At(user_id: Union[str, int])`：指定ユーザーをメンションします（複数回呼び出し可能）。
- `.AtAll()`：全メンバーをメンションします。
- `.Reply(message_id: Union[str, int])`：指定メッセージに返信します。

---

## OB11 拡張アクション（Api DSL）

公式アクションカタログは合計 **200 アクション** あり、アダプターによる型付きラッパーは 169 個（`OB11ExtensionApi` の汎用 127 個 + `SnowLumaExtensionApi` の SnowLuma 固有 42 個）、残りは Core 直接呼び出し / ApiDSL 透過 / サーバー側エイリアスです。アクションごとの状態はアダプターリポジトリの [カバレッジ対応表](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter/blob/main/docs/api-coverage.md) を参照してください。
すべてのアクションは `Api.call("action_name", ...)` で直接呼び出せます（SnowLuma/NapCat の共通部分はバックエンドをまたいで移植可能です）。グループ別の概要は以下の通りです：

| グループ | 代表アクション |
|------|----------|
| ポーク / ソーシャル | send_poke / group_poke / friend_poke / send_like |
| メッセージリアクション / エッセンス | set_msg_emoji_like / get_msg_emoji_likes / fetch_emoji_like / set_essence_msg / get_essence_msg_list |
| 既読 / ステータス | mark_msg_as_read / mark_all_as_read / set_online_status / set_diy_online_status / set_input_status / nc_get_user_status |
| メッセージ履歴 | get_group_msg_history / get_friend_msg_history |
| グループ管理拡張 | set_group_reaction / set_group_remark / set_group_sign / set_group_todo（cancel/complete/list を含む）/ get_group_info_ex / get_group_shut_list / get_group_at_all_remain / set_group_kick_members / set_group_member_invite_policy / set_group_search / set_group_robot_add_option |
| グループタグ / 管理設定 | add_group_tag / delete_group_tag / get_group_tags / get_group_admin_settings / set_group_add_option / set_group_member_permissions / set_group_new_member_history_visibility |
| フレンド / 連絡先 | set_friend_remark / delete_friend / set_friends_category / get_unidirectional_friend_list / get_friends_with_category / get_doubt_friends_add_request（処理を含む） |
| グループファイル | get_group_file_url / get_private_file_url / get_group_root_files / get_group_files_by_folder / create_group_file_folder / delete_group_file（フォルダ削除/リネームを含む）/ move_group_file / trans_group_file / get_group_file_system_info |
| グループ情報 | get_group_honor_info / get_group_share_link / get_group_system_msg / get_group_ignore_add_request / get_group_ignored_notifies |
| グループアルバム（リスト） | get_group_album_list / get_group_album_media_list |
| QQ空間 | send_qzone_msg / get_qzone_msg_list / get_qzone_feeds / like_qzone / unlike_qzone / comment_qzone / delete_qzone_msg |
| 一括転送 / 単一メッセージ転送 | get_forward_msg / upload_forward_msg / send_forward_msg / forward_group_single_msg / forward_friend_single_msg |
| Ark カード / ミニプログラム | send_ark_share / send_group_ark_share / share_peer / share_group_ex / send_tuwen_ark / get_mini_app_ark / get_share_link |
| AI 音声 | get_ai_characters / get_ai_record / send_group_ai_record |
| グループ告知 / 機種 / 着せ替え | get_group_notice / send_group_notice / delete_group_notice / get_model_show / set_model_show / get_friend_dress |
| メディア / OCR | ocr_image / get_image / get_record / fetch_ptt_text |
| 認証情報 / 機能 | get_cookies / get_csrf_token / get_credentials / get_clientkey / can_send_image / can_send_record / get_version_info |
| ツール / その他 | check_url_safely / clean_cache / get_file / get_rkey / get_rkey_server / translate_en2zh / get_online_clients / get_profile_like / click_inline_keyboard_button |

### 使用例

```python
snowluma = sdk.adapter.get("snowluma")

# 既読（メッセージ ID で指定）
await snowluma.Api.mark_msg_as_read(message_id=123)

# 音声のテキスト化（メッセージ ID で指定）
result = await snowluma.Api.fetch_ptt_text(message_id=123)

# リアクションの詳細
result = await snowluma.Api.get_msg_emoji_likes(message_id=123)

# グループ告知
await snowluma.Api.send_group_notice(group_id=123456, content="お知らせ", pinned=1)

# AI 音声
await snowluma.Api.send_group_ai_record(group_id=123456, character="1002", text="こんにちは")
```

## SnowLuma 固有アクション（SnowLumaExtensionApi）

以下のアクションは SnowLuma サーバー固有のもの（NapCat/Lagrange 汎用ではない）で、同様に型付きメソッドとして提供されます：

### QQ空間拡張

```python
# つぶやきの詳細と 1 ページ分のコメント（アクセス権限が必要）
result = await snowluma.Api.get_qzone_msg_detail(tid="tid_xxx", num=20)
# 投稿済みつぶやきの閲覧権限を変更：1=全員、4=友だち、16=一部の友だち、64=自分のみ、128=一部の友だちには非表示
await snowluma.Api.set_qzone_msg_right(tid="tid_xxx", ugc_right=64)
# 特定ユーザーのブラックリスト登録/解除（ボット自身の空間ブラックリスト）
await snowluma.Api.set_qzone_ban(user_id=789, enable=True)
```

### グループアルバム

```python
result = await snowluma.Api.get_qun_album_list(group_id=123456)
await snowluma.Api.upload_image_to_qun_album(group_id=123456, album_id="a1", album_name="アルバム", file="https://a.jpg")
await snowluma.Api.upload_video_to_qun_album(group_id=123456, album_id="a1", album_name="アルバム", file="./v.mp4")
await snowluma.Api.do_group_album_comment(group_id=123456, album_id="a1", lloc="xxx", content="いい写真ですね")
await snowluma.Api.del_group_album_media(group_id=123456, album_id="a1", lloc="xxx")
```

### システム絵文字

```python
result = await snowluma.Api.fetch_sys_faces()            # 完全なカタログ（グループ別）
result = await snowluma.Api.search_sys_faces(query="笑顔")  # 名前/別名/番号で検索
result = await snowluma.Api.fetch_face_entity(face_id=1)   # 番号で照会
result = await snowluma.Api.fetch_super_face_id(face_id=1) # スーパー絵文字形式かどうか
```

### ストリーミングインターフェース

```python
# ファイルをチャンク分割でボットローカルへアップロード（新規ストリーム → チャンクごと → is_complete で結合、送信可能なローカルパスを返す）
await snowluma.Api.upload_file_stream(stream_id="uuid", total_chunks=2, file_size=1024, filename="a.txt")
# ストリーミングダウンロード（file_info → file_chunk* → file_complete のフレーム分割で返す）
await snowluma.Api.download_file_stream(file_id="cached-id", chunk_size=65536)
await snowluma.Api.download_file_image_stream(file="https://a.jpg")
await snowluma.Api.download_file_record_stream(file_id="cached-record")
await snowluma.Api.clean_stream_temp_file()
```

### フラッシュ転送 / お気に入り絵文字 / 低レベルチャネル

```python
# QQ フラッシュ転送：共有コード → fileset_id → 送信/リスト/直リンク
fileset = await snowluma.Api.get_fileset_id(share_code="abcd1234")
await snowluma.Api.send_flash_msg(fileset_id="fs_xxx", group_id=123456)
result = await snowluma.Api.get_flash_file_list(fileset_id="fs_xxx")
result = await snowluma.Api.download_fileset(fileset_id="fs_xxx")

# お気に入り絵文字
await snowluma.Api.add_custom_face(file="https://a.gif")
result = await snowluma.Api.fetch_custom_face(count=10, return_type="url")
await snowluma.Api.send_custom_face(emoji_id="emoji_id_or_md5", group_id=123456)

# 低レベルチャネル（高度な使い方）
await snowluma.Api.send_packet(cmd="Oidb.0xxxx", data="hex...")
await snowluma.Api.request_decrypt_key(db_path="./db")
await snowluma.Api.bot_exit()
```

---

## イベントタイプマッピング

### 標準 OB12 マッピング

| OB11 元のタイプ | 変換後の detail_type | 説明 |
|--------------|-------------------|------|
| message_type: private | `private` | 個人チャットメッセージ |
| message_type: group | `group` | グループチャットメッセージ |
| request_type: friend | `friend` | フレンド申請 |
| request_type: group | `group` | グループリクエスト（参加/招待） |
| notice_type: group_upload | `group_file_upload` | グループファイルのアップロード |
| notice_type: group_admin | `group_admin_change` | グループ管理者の変更 |
| notice_type: group_increase | `group_member_increase` | グループメンバーの増加 |
| notice_type: group_decrease | `group_member_decrease` | グループメンバーの減少 |
| notice_type: group_ban | `group_ban` | グループミュート（禁言） |
| notice_type: friend_add | `friend_increase` | フレンド追加 |
| notice_type: friend_delete | `friend_decrease` | フレンド削除 |
| notice_type: group_recall / friend_recall | `message_recall` | メッセージの取り消し |

### プラットフォーム固有イベントと拡張セグメント

- プラットフォーム固有のイベント（poke/honor など）は `snowluma_` プレフィックス付きの detail_type を使用します
- 未識別の CQ コードタイプは `onebot11_{type}` プレフィックスでパススルーされます（プロトコルレベルのプレフィックス）
- 受信側の結合転送メッセージセグメントは `onebot11_forward` です（`data.id` は resid であり、`Api.get_forward_msg(id=...)` を使用して内容を解析できます）

### 拡張フィールドの説明

- すべての固有フィールドは `snowluma_` プレフィックスで識別されます
- 元のイベントデータは `snowluma_raw` フィールドに保持されます
- 元のイベントタイプは `snowluma_raw_type` フィールドに保持されます
- meta イベントのトップレベルの `type` は `"meta"` に統一されます

---

## イベント拡張メソッド

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    raw_self_id = event.get_raw_self_id()
    sender_info = event.get_sender_info()
    sender_role = event.get_sender_role()
```

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `get_raw_event()` | `dict` | SnowLuma の完全な元イベントデータを取得 |
| `get_raw_self_id()` | `str` | 元の self_id（ボットの QQ 番号）を取得 |
| `get_sender_info()` | `dict` | 送信者の完全な情報を取得（nickname、role、level などを含む） |
| `get_sender_role()` | `str` | 送信者のグループ内での役割を取得（owner/admin/member） |
| `get_sender_level()` | `int` | 送信者のレベルを取得 |
| `get_sender_title()` | `str` | 送信者のグループ称号を取得 |
| `is_system_message()` | `bool` | システムメッセージかどうかを判定 |

---

## 設定オプション

SnowLuma アダプターはマルチアカウントアーキテクチャを採用し、各アカウントは独立して設定されます。設定キー名は `SnowLuma_Adapter` です。

### アカウント設定フィールド

| フィールド | 型 | 必須 | デフォルト値 | 説明 |
|------|------|------|--------|------|
| `mode` | `str` | いいえ | `"client"` | `client`（WS に能動接続）/ `server`（リバース WS）/ `http`（HTTP API+ポーリング）/ `webhook`（HTTP API+レポート） |
| `url` | `str` | いいえ | `"ws://127.0.0.1:3001"` | Client モードの WebSocket アドレス（SnowLuma のデフォルト WS ポートは 3001） |
| `token` | `str` | いいえ | `""` | アクセストークン（Bearer 認証） |
| `server_path` | `str` | いいえ | `"/"` | Server モードの WebSocket パス |
| `http_url` | `str` | いいえ | `"http://127.0.0.1:3000"` | http/webhook モードの API アドレス |
| `poll_interval` | `float` | いいえ | `1.0` | http モードのイベントポーリング間隔（秒） |
| `webhook_path` | `str` | いいえ | `"/snowluma_{account}"` | webhook モードのレポートルーティングプレフィックス |
| `enabled` | `bool` | いいえ | `true` | このアカウントを有効にするかどうか |
| `name` | `str` | いいえ | `""` | アカウントの備考名 |

> bot_id（QQ 番号）は設定不要です：アダプターは接続後に自動認識し、`self_id → account_name` マッピングを維持します。
> `event.reply()` は送信元アカウントへ自動ルーティングします。

### 設定例

```toml
[SnowLuma_Adapter.accounts.main]
mode = "client"
url = "ws://127.0.0.1:3001"
token = ""
enabled = true

[SnowLuma_Adapter.accounts.second]
mode = "client"
url = "ws://192.168.1.100:3001"
token = "second_token"
enabled = true
```

---

## 送信メソッドの戻り値

すべての送信メソッドは Task オブジェクトを返し、await で直接送信結果を取得できます。戻り値は ErisPulse アダプター標準化戻り値仕様に従います：

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "123456",
    "message": "",
    "snowluma_raw": {...}
}
```

### マルチアカウント送信構文

```python
# アカウント選択メソッド
await snowluma.Send.Using("main").To("group", 123456).Text("メインアカウントのメッセージ")

# API 呼び出し方式
await snowluma.call_api("send_msg", account_id="main", group_id=123456, message="Hello")
```

## self_id 自動マッピング

アダプターは OneBot の `self_id`（QQ 番号）から `account_name` へのマッピングを自動的に構築し、イベントの返却ルーティングに使用します：

```python
@message.on_message()
async def handler(event):
    # 正しいアカウントへ自動ルーティング
    await event.reply("送信元アカウントへ自動ルーティング")
```



### Telegram 适配

# Telegramプラットフォーム特性ドキュメント

TelegramAdapter は Telegram Bot API をベースに構築されたアダプターで、複数のメッセージタイプとイベント処理をサポートしています。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.3.3
- メンテナー: ErisPulse
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：Telegram はクロスプラットフォームのインスタントメッセージングソフトウェアです
- アダプター名：TelegramAdapter
- サポートするプロトコル/APIバージョン：Telegram Bot API
- 会話タイプのマッピング：`private` → 送信時は `user`、`group`/`supergroup` → `group`、`channel` → `channel`

## 標準化対応（4.3.3）

本章では、4.3.3 バージョンで完了した標準化対応の内容を説明します：イベントの変更、マルチアカウントの規約、エラーコード規範と Send 規範。

### イベントの変更

1. **グループ参加申請イベントの標準化**：
   - `detail_type` が `telegram_chat_join_request` から標準の `"group"` に変更され、`sub_type="join"` となります
   - `@request.on_group_request()` がこのイベントを直接キャッチできるようになりました
   - `request_id` の合成ルールは変更なし：`tjr_{chat_id}_{user_id}_{date}`
   - イベントは `event.approve()` / `event.reject()` で承認可能です（`approveChatJoinRequest` / `declineChatJoinRequest` に対応）
2. **イベントへの `self.account_id` 注入**：すべてのイベントはそれを生成したアカウント名を保持し、マルチアカウント環境下では `event.reply()` が自動的にそのアカウントで送信を処理します
3. **unknown イベント**：`self.user_id` には bot_id が設定されます（メッセージイベントの動作と一致）

リクエストイベントインターフェースの規約は SDK 標準に従います：[リクエストと承認アクション規範](../standards/request-action-spec.md)。

### アカウントとマルチアカウント

`call_api` は双方向互換のアカウントフィールドをサポートします：標準フィールド `account_id`（ApiDSL.Using ではこの名前を使用）/ 旧エイリアス `_account_id`；フレームワークの ApiDSL は新旧アダプターを自動的に適応させます。

```python
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")

await telegram.Api.Using("main").get_self_info()        # 標準的な方法でアカウントを指定
await telegram.Api.get_self_info(account_id="main")     # 標準フィールド account_id を明示的に渡す
```

### エラーコード規範

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（接続失敗、タイムアウトなど） |
| 34100 | プラットフォーム拒否（元のレスポンスは `telegram_raw` フィールドに保持） |
| 10002 | サポートされていないアクション（`get_friend_list` / `get_group_list` など、Telegram Bot API に対応するインターフェースが存在しない） |

### Send 規範

- HTML メソッド名は `HTML` で、`Html` は予約済みエイリアスです
- `Location` のシグネチャに `title` / `content` のオプションパラメータを補完
- `AnswerCallback` / `Raw_json` は send_context アカウントを使用：イベント処理チェーン内で送信 DSL を呼び出す際、自動的に現在のイベントが属するアカウントで送信します

## 標準Apiアクション（Api DSL）

アダプターは OB12 標準アクションを Telegram Bot API にマッピングし、data フィールドを標準化します：

| OB12 標準アクション | Telegram API | data フィールド |
|--------------|--------------|----------|
| get_self_info | getMe | user_id / user_name / user_displayname |
| get_user_info(user_id) | getChat | user_id / user_name / user_displayname |
| get_group_info(group_id) | getChat | group_id / group_name |
| get_group_member_info(group_id, user_id) | getChatMember | user_id / user_name / telegram_role |
| delete_message(message_id) | deleteMessage | メッセージ登録テーブルに基づいて chat_id を自動補完 |
| leave_group(group_id) | leaveChat | - |

拡張アクション：get_group_admin_list(group_id)（管理者リスト）、get_chat_member_count(chat_id)（メンバー数）。

```python
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")

result = await telegram.Api.get_self_info()
result = await telegram.Api.get_group_info(group_id=-100123)
result = await telegram.Api.get_group_admin_list(-100123)
await telegram.Api.delete_message(message_id=55)   # chat_id を自動補完
result = await telegram.Api.Using("main").get_self_info()
```

> Telegram Bot API にはフレンドリスト/グループリストを取得するインターフェースが存在せず、get_friend_list/get_group_list は明示的に
> retcode=10002（サポートされていないアクション）を返します。

---

## リクエスト操作（Request DSL）

グループ参加申請の処理は、approveChatJoinRequest / declineChatJoinRequest に基づきます。4.3.3 以降、`chat_join_request` は標準の `group` リクエストイベント（`sub_type="join"`）にマッピングされ、`@request.on_group_request()` が直接キャッチできるようになりました：

```python
from ErisPulse.Core.Event import request

@request.on_group_request()
async def handle_join_request(event):
    if event.get("platform") != "telegram":
        return
    # event["request_id"] は合成識別子（tjr_{chat_id}_{user_id}_{date}、ルールは変更なし）
    if event.get("sub_type") == "join":
        await event.approve()          # 承認（approveChatJoinRequest）
    # await event.reject()             # 拒否（declineChatJoinRequest）

# 手動呼び出し（対応するリクエストイベントを先に受信してコンテキストを登録しておく必要あり）
await telegram.Request(event["request_id"]).accept()
await telegram.Request(event["request_id"]).reject()
await telegram.Request(event["request_id"]).Using("main").accept()
```

---

## サポートされるメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実装されています。例：

```python
from ErisPulse.Core import adapter
telegram = adapter.get("telegram")

await telegram.Send.To("user", user_id).Text("Hello World!")
```

### 基本送信メソッド

| メソッド | 説明 | パラメータ |
|------|------|------|
| `.Text(text)` | プレーンテキストメッセージを送信 | `text: str` |
| `.Face(emoji)` | 絵文字ダイスを送信 | `emoji: str`（例：🎲 🎯 🏀） |
| `.Markdown(text, content_type)` | Markdown 形式のメッセージを送信 | `content_type` のデフォルトは `"MarkdownV2"` |
| `.HTML(text)` | HTML 形式のメッセージを送信（`Html` は予約済みエイリアス） | `text: str` |
| `.MergeForward(nodes, title)` | 結合転送メッセージを送信（タイトル + 各 blockquote 引用ブロック、4096 で切り詰め） | `nodes: List[Dict]`, `title: str` |
| `.Sticker(file)` | ステッカーを送信 | `file: str (file_id/URL) \| bytes` |
| `.Location(lat, lng, title="", content="")` | 位置情報を送信（タイトルと内容はオプション） | `latitude: float, longitude: float, title: str, content: str` |
| `.Venue(lat, lng, title, addr)` | 場所（会場）情報を送信 | タイトルと住所を含む |
| `.Contact(phone, first, last)` | 連絡先を送信 | 電話番号と氏名を含む |

### メディア送信メソッド

すべてのメディアメソッドは `bytes`（アップロード）と `str`（file_id / URL）の2種類の入力をサポートします：

| メソッド | 説明 |
|------|------|
| `.Image(file, caption, content_type)` | 画像を送信 |
| `.Video(file, caption, content_type)` | 動画を送信 |
| `.Voice(file, caption)` | ボイスメッセージを送信 |
| `.Audio(file, caption, content_type)` | 音声を送信 |
| `.File(file, caption)` | ファイルを送信 |
| `.Document(file, caption, content_type)` | File のエイリアス |

### メッセージ管理メソッド

| メソッド | 説明 |
|------|------|
| `.Edit(message_id, text, content_type)` | 既存のメッセージを編集 |
| `.Recall(message_id)` | 指定したメッセージを削除 |
| `.Forward(from_chat_id, message_id)` | メッセージを転送（転送元を保持） |
| `.CopyMessage(from_chat_id, message_id)` | メッセージをコピー（転送元なし） |
| `.AnswerCallback(callback_query_id, text, show_alert)` | コールバッククエリに応答（send_context アカウントを使用） |

### 生メッセージ送信

- `.Raw_ob12(message: List[Dict])`：OneBot12 標準形式のメッセージを送信
- `.Raw_json(json_str: str)`：生の JSON 形式メッセージを送信（send_context アカウントを使用）

### チェーン修飾メソッド

| メソッド | 説明 |
|------|------|
| `.At(user_id)` | 指定ユーザーを@（Telegram entities で実装、複数回呼び出し可能） |
| `.AtAll()` | 全メンバーに@（`@All` テキストを送信） |
| `.Reply(message_id)` | 指定メッセージに返信 |
| `.Keyboard(inline_keyboard)` | インラインキーボードを設定（`list[list[dict]]`） |
| `.ProtectContent(protect)` | コンテンツを保護（転送と保存を防止） |
| `.Silent(silent)` | サイレント送信（ユーザーに通知しない） |

### 送信例

```python
# 基本的なテキスト送信
await telegram.Send.To("user", user_id).Text("Hello World!")

# インラインキーボード付きのメッセージ
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")
keyboard = [
    [{"text": "ボタン1", "callback_data": "btn1"}, {"text": "ボタン2", "callback_data": "btn2"}],
    [{"text": "公式サイトへ", "url": "https://example.com"}],
]
await telegram.Send.To("group", group_id).Keyboard(keyboard).Text("選択してください：")

# メディア送信（URL 方式）
await telegram.Send.To("group", group_id).Image("https://example.com/image.jpg", caption="画像")

# @ユーザー
await telegram.Send.To("group", group_id).At("6117725680").Text("こんにちは！")

# 返信 + コンテンツ保護
await telegram.Send.To("group", group_id).Reply("12345").ProtectContent().Text("機密メッセージ")

# サイレント送信
await telegram.Send.To("group", group_id).Silent().Text("サイレント通知")

# HTML 形式メッセージ（Html は旧名のエイリアス）
await telegram.Send.To("user", user_id).HTML("<b>太字</b> <i>斜体</i>")

# 位置情報の送信（タイトル付き）
await telegram.Send.To("user", user_id).Location(39.9042, 116.4074, title="天安門", content="北京中心部")

# コールバッククエリへの応答
await telegram.Send.AnswerCallback(callback_query_id, text="処理済み", show_alert=False)

# OneBot12 組み合わせメッセージ
ob12_message = [
    {"type": "text", "data": {"text": "複雑なメッセージ："}},
    {"type": "mention", "data": {"user_id": "6117725680", "user_name": "ユーザー名"}},
    {"type": "reply", "data": {"message_id": "12345"}},
    {"type": "image", "data": {"file": "https://http.cat/200"}}
]
await telegram.Send.To("group", group_id).Raw_ob12(ob12_message)

# ステッカーの送信
await telegram.Send.To("user", user_id).Sticker("CAACAgIAAxkBAA...")  # file_id
```

## 固有イベントタイプ

Telegram イベントの変換は OneBot12 標準に従い、同時に `telegram_` プレフィックスでプラットフォーム拡張を提供します。

### メッセージイベントの detail_type マッピング

| Telegram chat.type | OneBot12 detail_type | 送信ターゲットタイプ |
|---|---|---|
| `private` | `private` | `user` |
| `group` | `group` | `group` |
| `supergroup` | `group` | `group` |
| `channel` | `channel` | `channel` |

### 固有イベントタイプ

| detail_type | 説明 |
|---|---|
| `telegram_callback_query` | コールバッククエリ（インラインキーボードボタンのクリック） |
| `telegram_inline_query` | インラインクエリ |
| `telegram_chosen_inline_result` | 選択されたインライン結果 |
| `telegram_poll` | 投票イベント |
| `telegram_poll_answer` | 投票回答 |
| `telegram_my_chat_member` | Bot 自身のメンバーステータス変更 |
| `telegram_chat_member` | チャットメンバー変更 |
| `telegram_shipping_query` | 配送先クエリ |
| `telegram_pre_checkout_query` | 決済前クエリ |

> チャット参加リクエスト（chat_join_request）は標準の `group` リクエストイベント（`sub_type="join"`）に標準化され、
> detail_type として `telegram_chat_join_request` は使用されなくなりました；関連するプラットフォームフィールド
> （`telegram_chat_join_request_id`、`telegram_chat` など）は引き続き保持されます。

### 標準メッセージセグメントタイプ

変換後のメッセージセグメントは OneBot12 標準形式を使用します：

| メッセージセグメントタイプ | 説明 | data フィールド |
|---|---|---|
| `text` | プレーンテキスト（@ユーザー名を含まない） | `text` |
| `mention` | @ユーザー（標準 OB12） | `user_id`, `user_name` |
| `reply` | 返信引用 | `message_id`, `user_id` |
| `image` | 画像 | `file_id`, `url` |
| `video` | 動画 | `file_id`, `url`, `duration`, `width`, `height` |
| `voice` | ボイス | `file_id`, `url`, `duration` |
| `audio` | 音声 | `file_id`, `url`, `duration`, `title`, `performer` |
| `file` | ファイル | `file_id`, `url`, `file_name`, `file_size`, `mime_type` |
| `location` | 位置情報 | `latitude`, `longitude`, オプションの `title`, `address` |

### プラットフォーム拡張メッセージセグメント

`telegram_` プレフィックスで識別される拡張メッセージセグメント：

| メッセージセグメントタイプ | 説明 | data フィールド |
|---|---|---|
| `telegram_sticker` | ステッカー | `file_id`, `emoji`, `sticker_type`, `url` |
| `telegram_animation` | GIF アニメーション | `file_id`, `url`, `duration`, `caption` |
| `telegram_contact` | 連絡先 | `phone_number`, `first_name`, `last_name`, `user_id` |
| `telegram_inline_keyboard` | インラインキーボード | `inline_keyboard` |

### イベント例

#### グループチャットメッセージ（@メンションを含む）
```python
{
  "type": "message",
  "detail_type": "group",
  "platform": "telegram",
  "user_id": "6117725680",
  "user_nickname": "WSu2059",
  "group_id": "-1002850921906",
  "message_id": "172",
  "message": [
    {"type": "text", "data": {"text": "/it.echo "}},
    {"type": "mention", "data": {"user_id": "", "user_name": "@nm123_91178"}}
  ],
  "alt_message": "/it.echo @nm123_91178",
  "self": {
    "platform": "telegram",
    "user_id": "6117725680",
    "account_id": "default"
  },
  "telegram_chat": {
    "id": -1002850921906,
    "title": "ErisPulse",
    "username": "erispulse",
    "type": "supergroup"
  }
}
```

#### グループ参加申請イベント（標準化後）
```python
{
  "type": "request",
  "detail_type": "group",
  "sub_type": "join",
  "platform": "telegram",
  "user_id": "6117725680",
  "user_nickname": "申請者のニックネーム",
  "request_id": "tjr_-1002850921906_6117725680_1731212345",
  "group_id": "-1002850921906",
  "comment": "招待リンクの名前",
  "self": {
    "platform": "telegram",
    "user_id": "6117725680",
    "account_id": "default"
  },
  "telegram_chat_join_request_id": "",
  "telegram_chat": {
    "id": -1002850921906,
    "title": "ErisPulse",
    "type": "supergroup"
  }
}
```

#### コールバッククエリイベント
```python
{
  "type": "notice",
  "detail_type": "telegram_callback_query",
  "user_id": "123456",
  "user_nickname": "YingXinche",
  "telegram_callback_id": "cb_123",
  "telegram_callback_data": "callback_data",
  "message_id": "msg_456"
}
```

#### インラインクエリイベント
```python
{
  "type": "request",
  "detail_type": "telegram_inline_query",
  "user_id": "789012",
  "user_nickname": "YingXinche",
  "telegram_query_id": "iq_789",
  "telegram_query_text": "search_text",
  "telegram_query_offset": "0"
}
```

#### インラインキーボード付きのメッセージ
```python
{
  "type": "message",
  "detail_type": "group",
  "message": [
    {"type": "text", "data": {"text": "選択してください："}},
    {
      "type": "telegram_inline_keyboard",
      "data": {
        "inline_keyboard": [
          [{"text": "ボタン1", "callback_data": "btn1"}],
          [{"text": "アクセス", "url": "https://example.com"}]
        ]
      }
    }
  ]
}
```

## Event Mixin 拡張メソッド

アダプターは以下のプラットフォーム専用メソッドを登録しており、`platform == "telegram"` の場合にのみ使用できます：

### メッセージ関連

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `is_bot_message()` | `bool` | メッセージがボットからのものかどうかを判定 |
| `is_edited_message()` | `bool` | 編集されたメッセージかどうかを判定 |
| `is_topic_message()` | `bool` | トピック（Topic）メッセージかどうかを判定 |
| `get_update_id()` | `int` | Telegram update ID を取得 |
| `get_chat_title()` | `str` | チャットタイトルを取得 |
| `get_chat_username()` | `str` | チャットのユーザー名を取得 |
| `get_forward_from()` | `dict` | 転送元情報を取得 |
| `get_topic_id()` | `str` | トピック ID を取得 |

### コールバッククエリ関連

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `get_callback_data()` | `str` | コールバッククエリの callback_data を取得 |
| `get_callback_id()` | `str` | コールバッククエリ ID を取得（応答に使用） |

### メッセージセグメントデータの抽出

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `get_inline_keyboard()` | `list` | メッセージ内のインラインキーボードを取得 |
| `get_sticker_info()` | `dict` | ステッカー情報を取得 |
| `get_contact_info()` | `dict` | 連絡先情報を取得 |
| `get_location()` | `dict` | 位置情報を取得 |

### 使用例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_message(event):
    if event.get("platform") != "telegram":
        return

    # メッセージの属性
    if event.is_bot_message():
        return  # ボットのメッセージを無視

    if event.is_edited_message():
        print("これは編集されたメッセージです")

    # チャット情報
    title = event.get_chat_title()
    username = event.get_chat_username()

    # 転送元
    forward = event.get_forward_from()

    # メッセージセグメントデータ
    sticker = event.get_sticker_info()
    contact = event.get_contact_info()
    location = event.get_location()
    keyboard = event.get_inline_keyboard()

    # トピック
    if event.is_topic_message():
        topic_id = event.get_topic_id()

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "telegram":
        return

    if event.get("detail_type") == "telegram_callback_query":
        callback_data = event.get_callback_data()
        callback_id = event.get_callback_id()

        # コールバッククエリへの応答
        telegram = sdk.adapter.get("telegram")
        await telegram.Send.AnswerCallback(callback_id, text="クリックされました")

        # メッセージへの返信（マルチアカウント環境下では自動的にイベントが属するアカウントで処理）
        await event.reply(f"あなたがクリックした内容：{callback_data}")
```

## 拡張フィールドの説明

- すべての固有フィールドは `telegram_` プレフィックスで識別されます
- 元のデータは `telegram_raw` フィールドに保持されます
- 元のイベントタイプは `telegram_raw_type` フィールドに保持されます
- イベントの `self.account_id` はイベントを生成したアカウント名です（マルチアカウント環境下では `event.reply()` が自動的にそのアカウントで処理します）
- チャンネルメッセージは `detail_type="channel"` を使用します
- 個人チャットメッセージは `detail_type="private"` を使用します（送信時は `user` に変換する必要があります）
- トピックメッセージには `thread_id` フィールドが含まれます
- `@` メンションは標準の `mention` メッセージセグメントタイプ（`type: "mention"`）を使用し、テキストには @ユーザー名が含まれません

## 設定オプション

Telegram アダプターはマルチアカウント設定をサポートします：

### 設定例
```toml
[Telegram_Adapter.accounts.default]
token = "YOUR_BOT_TOKEN"
enabled = true

[Telegram_Adapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
enabled = true
```

### 実行モード

Telegram アダプターは **Polling（ポーリング）** モードのみをサポートし、Webhook モードは削除されました。

### プロキシ設定

プロキシ経由で Telegram API に接続する必要がある場合は、システムレベルのプロキシ（環境変数 `ALL_PROXY` / `HTTPS_PROXY`）を使用してください。

### 旧バージョン設定の移行

旧バージョンの単一 token 設定は自動的に互換性を保ちます：
```toml
# 旧形式（引き続き使用可能ですが、移行を推奨）
[Telegram_Adapter]
token = "YOUR_BOT_TOKEN"
```

新しい形式への移行を推奨します：
```toml
[Telegram_Adapter.accounts.default]
token = "YOUR_BOT_TOKEN"
enabled = true
```



### Discord 适配

# Discord プラットフォーム特性ドキュメント

DiscordAdapter は、Discord Gateway (WebSocket) および REST API v10 プロトコルに基づいて構築されたアダプターであり、Discord Bot のコア機能を統合し、一貫したイベント処理およびメッセージ操作のインターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.4.3
- メンテナ: ErisPulse
- Discord API バージョン: v10
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要: Discord は、サーバー、チャンネル、プライベートメッセージなど多様な会話形式をサポートする、人気のあるコミュニティコミュニケーションプラットフォームであり、Bot 開発のための包括的な API を提供します。
- アダプター名: DiscordAdapter
- 多アカウント対応: 複数の Discord Bot を同時に設定できます。
- 接続方法: Gateway WebSocket（イベント受信）+ REST API（メッセージ送信/インターフェース呼び出し）
- 認証方法: Bot Token（HTTP ヘッダー `Authorization: Bot {token}`、Gateway IDENTIFY ペイロードに token 搭載）
- チェーン修飾子対応: `.Reply()`、`.At()`、`.AtAll()` などのチェーン修飾メソッドに対応
- OneBot12 兼容: OneBot12 形式のメッセージ送信に対応

## 設定説明

DiscordAdapter は複数アカウントの設定をサポートし、各アカウントは個別の Discord Bot に対応します。

```toml
# config.toml

# アカウント1
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"       # Discord Bot Token（必須）
intents = 33281                 # Gateway Intents（オプション、デフォルト 33281）
enabled = true                  # 有効化するかどうか（オプション、デフォルト true）

# アカウント2
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

**各アカウントの設定項目説明:**

- `token`: Discord Bot Token（必須）、[Discord Developer Portal](https://discord.com/developers/applications) から取得
- `intents`: Gateway Intents ビットマスク（オプション、デフォルト `33281`）、Bot がサブスクライブするイベントの種類を決定
- `bot_id`: Bot のユーザー ID（オプション、実行時に READY イベントから自動取得、手動入力不要）
- `enabled`: そのアカウントを有効化するかどうか（オプション、デフォルト `true`）

### Gateway Intents

Intents はビットマスクを使用し、各 Intent 値をビット演算 OR (`|`) で計算します：

| Intent | ビット | 値 | 説明 | Privileged |
|-------|------|------|------|------|
| GUILDS | `1 << 0` | 1 | サーバーの作成/削除/更新、チャンネル、ロールの変更 | 否 |
| GUILD_MEMBERS | `1 << 1` | 2 | メンバーの加入/離脱/更新 | 是 |
| GUILD_MESSAGES | `1 << 9` | 512 | サーバーのメッセージ送受信 | 否 |
| MESSAGE_CONTENT | `1 << 15` | 32768 | メッセージ内容（この Intent がない場合 content は空） | 是 |

デフォルト値 `33281` = `GUILDS(1) | GUILD_MESSAGES(512) | MESSAGE_CONTENT(32768)`。

> **注意**: Privileged Intents は Discord Developer Portal → Bot → Privileged Gateway Intents で有効化する必要があります。Bot が 100 以上のサーバーに存在する場合は、Discord 審査も必要です。

**API 環境:**
- Discord REST API 基本アドレス: `https://discord.com/api/v10`
- Gateway WebSocket アドレス: `GET /gateway/bot` で動的に取得、通常は `wss://gateway.discord.gg/?v=10&encoding=json`

## 標準化対応（4.4.3）

### イベント変更

1. **イベント id の一意性**: MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE（REMOVE_ALL / REMOVE_EMOJI 含む）などの派生イベントの `id` は `"イベント名:元のid"`（例: `MESSAGE_UPDATE:123456`）に変更され、CREATE イベントと id が衝突してフレームワークで重複排除されるのを防ぎます。
2. **イベント `self.account_id` の注入**: すべてのイベントに、イベントを生成したアカウント名が含まれ、多アカウント下では `event.reply()` は該当アカウントで自動的に受理・送信されます。
3. **INTERACTION_CREATE イベントの修正**: 元々誤って `type="request"`（detail_type `interaction`）と表示されていましたが、現在は `type="notice"`、`detail_type="discord_interaction"` に変更され、対話データは `discord_interaction` フィールドに保持されます。

### Api 署名対応

| 動作 | 署名 | 説明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新しい署名 guild_id が先頭に、1 つの位置引数のみ渡した場合は旧署名を互換する（channel_id と見なす） |
| get_channel_list | `(guild_id, joined_only=False)` | 新たに joined_only キーワード引数を追加 |
| get_guild_info / get_guild_list | - | data は `guild_id` / `guild_name`（旧 `group_id` / `group_name` フィールドは保持、既存の呼び出し元への破壊を避ける） |

### エラーコード規格化

エラーコードは SDK の標準化に従っており（元の `34000` は使用されない）:

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（接続失敗、タイムアウトなど） |
| 34100 | プラットフォーム拒否（元の応答は `discord_raw` フィールドに保持） |
| 10002 | 不支持の動作（`get_guild_member_list` / `set_guild_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel` は明示的に返す、Discord REST には対応する意味がない） |
| 10003 | パラメータエラー（例: メッセージ登録表に該当するコンテキストがないため撤回できない） |

## v5 ファンタジー更新（4.2.0）

このアダプターは v5 ファンタジーに完全に整合しています（増分アップグレード、API 兼容）：

- **BaseConverter 継承**: 転換器の共通フィールドはフレームワーク `build_base_event` で構築されます。
- **Api DSL**: 標準 Api 動作のマッピング（以下を参照）
- **標準 keyboard 段**: Discord components（action row + buttons）に変換；.Keyboard(rows) 修飾子は汎用構造を受け入れる
- **対話コールバックの標準フィールド**: INTERACTION_CREATE イベントには interaction_id / button_data が含まれる
- **spawn_background タスクの所属**: 接続タスクは runtime.spawn_background を使用
- **フレームワークのソフト依存**: ErisPulse>=2.7.1 を実行時に検出して警告を表示；起動時にバージョンログを出力

### 標準 Api 動作

```python
from ErisPulse import sdk
discord = sdk.adapter.get("discord")

result = await discord.Api.get_self_info()                # GET /users/@me
result = await discord.Api.get_user_info(user_id)         # GET /users/{id}
result = await discord.Api.get_guild_info(guild_id)       # GET /guilds/{id}（data は guild_id / guild_name を使用）
result = await discord.Api.get_guild_list()               # GET /users/@me/guilds
result = await discord.Api.get_channel_info(guild_id, channel_id)  # GET /channels/{id}（新しい署名 guild_id が先頭）
result = await discord.Api.get_channel_list(guild_id)     # GET /guilds/{id}/channels
result = await discord.Api.get_guild_member_info(gid, uid)
await discord.Api.delete_message(message_id)              # 登録表は自動的に channel_id を補完
await discord.Api.leave_guild(guild_id)
result = await discord.Api.Using("main").get_self_info()
```

### ボタン（keyboard / components）

```python
rows = [[{"label": "クリック", "type": "callback", "data": "btn:1"},
         {"label": "公式サイト",  "type": "link",     "data": "https://example.com"}]]
await discord.Send.To("channel", channel_id).Keyboard(rows).Text("選択してください")
# 自動的に components に変換：callback → custom_id / link → url
```

---

## 支援されるメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実行されます。例：

```python
from ErisPulse.Core import adapter
discord = adapter.get("discord")

await discord.Send.To("group", channel_id).Text("Hello World!")
```

サポートされる送信タイプは以下の通りです：

- `.Text(text: str)`：テキストメッセージを送信。
- `.Embed(embed: dict | list)`：埋め込みメッセージを送信、1 つまたは複数の Embed をサポート。
- `.MergeForward(nodes, title="合併チャット記録")`：埋め込みメッセージを送信（タイトル + 各メッセージが 1 つの field、25 fields まで、value は 1024 文字まで）。
- `.Image(file: bytes | str, filename: str = "image.png")`：画像を送信、バイトデータまたは URL をサポート。
- `.File(file: bytes | str, filename: str = None)`：ファイルを送信、バイトデータまたは URL をサポート。
- `.Reply(content: str, message_id: str)`：指定メッセージに返信（便利な終端メソッド）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12 形式メッセージを送信。
- `.Raw_json(json_str: str)`：任意の Discord API リクエスト JSON を送信。

### チェーン修飾メソッド（複数使用可能）

チェーン修飾メソッドは `self` を返し、チェーンで呼び出すことができます。最終送信メソッドの前に呼び出す必要があります：

- `.Reply(message_id: str)`：指定メッセージに返信（引用）、`message_reference` を設定。
- `.At(user_id: str)`：指定ユーザーを @、`<@user_id>` に変換、複数回呼び出せる。
- `.AtAll()`：全員を @、`@everyone` に変換。

### チェーン呼び出しの例

```python
# 基本送信
await discord.Send.To("group", channel_id).Text("Hello")

# メッセージに返信
await discord.Send.To("group", channel_id).Reply(msg_id).Text("返信メッセージ")

# 便利な返信（1ステップ）
await discord.Send.To("group", channel_id).Reply("返信内容", msg_id)

# ユーザーを @
await discord.Send.To("group", channel_id).At("user_id").Text("こんにちは")

# 複数ユーザーを @
await discord.Send.To("group", channel_id).At("user1").At("user2").Text("複数ユーザー@")

# 全員を @
await discord.Send.To("group", channel_id).AtAll().Text("お知らせ")

# 組み合わせ
await discord.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("複合メッセージ")

# 埋め込みメッセージ
embed = {
    "title": "通知",
    "description": "これは埋め込みメッセージです",
    "color": 5814783,
    "fields": [{"name": "フィールド", "value": "値", "inline": True}],
}
await discord.Send.To("group", channel_id).Embed(embed)

# 画像送信
await discord.Send.To("group", channel_id).Image("https://example.com/image.png")
```

### プライベートメッセージ送信

プライベートメッセージ送信時、アダプターは自動的に DM チャンネルを作成します：

```python
# プライベートメッセージ送信
await discord.Send.To("user", user_id).Text("プライベートメッセージ内容")
await discord.Send.To("user", user_id).Embed(embed)
```

### メッセージ操作

```python
# メッセージ撤回
await discord.Send.To("group", channel_id).Recall(msg_id)

# OneBot12 形式
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
]
await discord.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

## 送信メソッドの戻り値

すべての送信メソッドは Task オブジェクトを返し、await で送信結果を取得できます。返り値は ErisPulse アダプターの標準化された返り値規格に従います：

```python
{
    "status": "ok",           // 実行状態: "ok" または "failed"
    "retcode": 0,             // 返り値コード（0 が成功）
    "data": {...},            // Discord API 原始応答
    "message_id": "xxx",      // メッセージID（送信メッセージの場合）
    "message": "",            // エラーメッセージ
    "discord_raw": {...}      // 原始応答データ
}
```

### エラーコードの説明

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（接続失敗、タイムアウトなど） |
| 34100 | プラットフォーム拒否（権限不足、パラメータエラーなど、元の応答は `discord_raw` フィールドに保持） |
| 10002 | 不支持の動作（「標準化対応（4.4.3）」のエラーコード規格を参照） |
| 10003 | パラメータエラー（例: 撤回時に該当するメッセージコンテキストがない） |

## 特有のイベントタイプ

`platform == "discord"` を検証してから本プラットフォームの特性を使用する必要があります。

### 核心的な違い

1. **サーバー/チャンネル構造**: Discord はサーバー（Guild）とチャンネル（Channel）の2層構造を使用し、チャンネルがメッセージの基本的な送信ターゲットです。
2. **Gateway イベント**: すべてのイベントは WebSocket Gateway を通じて受信され、Opcode + Dispatch 仕組みを使用します。
3. **Intents 訂正**: 位マスクを使用してイベントタイプを訂正し、`MESSAGE_CONTENT` は Privileged 権限が必要です。
4. **メッセージセグメントタイプ**: テキスト、画像、ファイル、ビデオ、音声、Embed、Sticker などのメッセージセグメントをサポートします。
5. **Mention 形式**: Discord は `<@user_id>` 形式を使用してユーザーのメンションを表します。

### 拡張フィールド

すべての特有のフィールドは `discord_` で始まります：
- `discord_raw`: 原始 Discord イベントデータ
- `discord_raw_type`: 原始イベントのタイプ名（例: `MESSAGE_CREATE`）
- `discord_guild_id`: サーバー ID
- `discord_channel_id`: チャンネル ID
- `discord_interaction`: 対話イベントデータ（INTERACTION_CREATE）

### detail_type マッピング

| Discord の状況 | detail_type | 説明 |
|---|---|---|
| チャンネルメッセージ | `channel` | ErisPulse 拡張タイプ |
| プライベートメッセージ（DM） | `private` | OneBot12 標準タイプ |

### イベントタイプマッピング

| Discord イベント | OneBot12 type | detail_type | 説明 |
|---|---|---|---|
| MESSAGE_CREATE | message | channel/private | メッセージ作成 |
| MESSAGE_UPDATE | message | channel/private | メッセージ編集（id は `MESSAGE_UPDATE:元のid`） |
| MESSAGE_DELETE | notice | group_message_delete / private_message_delete | メッセージ削除（id は `MESSAGE_DELETE:元のid`） |
| MESSAGE_REACTION_ADD | notice | group_message_reaction_add | リアクション追加（id は `MESSAGE_REACTION_ADD:元のid`） |
| MESSAGE_REACTION_REMOVE | notice | group_message_reaction_remove | リアクション削除（id は `MESSAGE_REACTION_REMOVE:元のid`） |
| GUILD_MEMBER_ADD | notice | group_member_increase | メンバー加入 |
| GUILD_MEMBER_REMOVE | notice | group_member_decrease | メンバー離脱 |
| GUILD_MEMBER_UPDATE | notice | group_member_update | メンバー情報更新 |
| GUILD_ROLE_CREATE | notice | group_role_create | ロール作成 |
| GUILD_ROLE_DELETE | notice | group_role_delete | ロール削除 |
| CHANNEL_CREATE | notice | channel_create | チャンネル作成 |
| CHANNEL_DELETE | notice | channel_delete | チャンネル削除 |
| INTERACTION_CREATE | notice | discord_interaction | 対話（ボタン、コマンドなど） |

> 4.4.3 以降、MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE などの非作成イベントの
> `id` はすべて `"イベント名:元のid"` に変更され、MESSAGE_CREATE イベントの id と衝突してフレームワークで重複排除されるのを防ぎます。

### 特殊フィールドの例

```python
# チャンネルテキストメッセージ
{
  "type": "message",
  "detail_type": "channel",
  "user_id": "送信者ID",
  "user_nickname": "ユーザー名",
  "group_id": "チャンネルID",
  "message_id": "メッセージID",
  "self": {
    "platform": "discord",
    "user_id": "BotID",
    "account_id": "default"
  },
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_guild_id": "サーバーID",
  "discord_channel_id": "チャンネルID",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# プライベートメッセージ
{
  "type": "message",
  "detail_type": "private",
  "user_id": "送信者ID",
  "user_nickname": "ユーザー名",
  "message_id": "メッセージID",
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_channel_id": "DMチャンネルID",
  "message": [
    {"type": "text", "data": {"text": "プライベートメッセージ内容"}}
  ],
  "alt_message": "プライベートメッセージ内容"
}

# Embed を含むメッセージ
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "discord_embed", "data": {"embed": {...}}}
  ],
  "alt_message": "[埋め込みメッセージ]"
}

# 附件を含むメッセージ
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "text", "data": {"text": "この画像を見てください"}},
    {"type": "image", "data": {"file": "画像URL", "url": "画像URL", "file_name": "image.png"}}
  ],
  "alt_message": "この画像を見てください[画像]"
}
```

### メッセージセグメントタイプ

Discord メッセージの内容は `content`、`attachments`、`embeds` フィールドに基づいて対応するメッセージセグメントに自動変換されます：

| 源 | 変換タイプ | 説明 |
|---|---|---|
| content テキスト | `text` | テキスト内容 |
| content `<@id>` | `mention` | ユーザーのメンション |
| content `<@&id>` | `discord_role_mention` | ロールのメンション |
| content `<#id>` | `discord_channel_mention` | チャンネルのメンション |
| attachments (image/*) | `image` | 画像の添付 |
| attachments (video/*) | `video` | ビデオの添付 |
| attachments (audio/*) | `audio` | 音声の添付 |
| attachments (その他の) | `file` | ファイルの添付 |
| embeds | `discord_embed` | 埋め込みメッセージ |
| sticker_items | `discord_sticker` | ステッカー |

### discord_embed メッセージセグメント

```json
{
  "type": "discord_embed",
  "data": {
    "embed": {
      "title": "タイトル",
      "description": "説明",
      "color": 12345,
      "fields": [...],
      "image": {"url": "..."},
      "thumbnail": {"url": "..."},
      "footer": {"text": "..."}
    }
  }
}
```

## Gateway 接続

### 接続フロー

1. `GET /gateway/bot` を呼び出して WebSocket ゲートウェイ URL を取得する
2. `wss://gateway.discord.gg/?v=10&encoding=json` に接続する
3. opcode 10 HELLO を受信: `heartbeat_interval` を含む
4. opcode 2 IDENTIFY を送信: token、intents、properties を含む
5. ハートビートループを開始: `heartbeat_interval` で定期的に opcode 1 Heartbeat を送信
6. opcode 0 Dispatch を受信: イベント配信（`t`=イベント名, `s`=シーケンス番号, `d`=データ）
7. opcode 11 Heartbeat ACK を受信: ハートビート確認

### Opcode 説明

| Opcode | 名称 | 方向 | 説明 |
|--------|------|------|------|
| 0 | Dispatch | 受信 | イベント配信（`t`、`s`、`d` フィールドを含む） |
| 1 | Heartbeat | 送信/受信 | ハートビート（最後の seq を含む） |
| 2 | Identify | 送信 | 身分認証 |
| 6 | Resume | 送信 | セッションの再開 |
| 7 | Reconnect | 受信 | サーバーからの再接続要求 |
| 9 | Invalid Session | 受信 | 無効なセッション |
| 10 | Hello | 受信 | 接続ハンドシェイク（`heartbeat_interval` を含む） |
| 11 | Heartbeat ACK | 受信 | ハートビート確認 |

### 切断再接続と RESUME

- 接続が切断された後、アダプターは自動的に再接続を試みます
- 以前に `session_id` があれば、優先的に RESUME（opcode 6）でセッションを再開します
- RESUME は `token`、`session_id`、最後の `seq` を含み、切断後に漏れたイベントを再送します
- opcode 7（Reconnect）を受信した場合、セッションの状態を保持して再接続します
- opcode 9（Invalid Session）を受信し、`d=false` の場合、セッションをクリアして再 IDENTIFY を行います

### ハートビートメカニズム

- HELLO を受信した後、`heartbeat_interval * random()` ミリ秒待って最初のハートビートを送信します
- その後、`heartbeat_interval` ミリ秒ごとにハートビートを送信します
- ハートビートは最後の `seq` 値を含みます（opcode 1、`d: seq`）
- ハートビートを送信した後、`heartbeat_interval` 内に ACK（opcode 11）が受信されない場合、接続異常と見なし、再接続します

## 使用例

### チャンネルメッセージの処理

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "discord":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await discord.Send.To("group", channel_id).Text("Hello!")
```

### プライベートメッセージの処理

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "discord":
        return
    if not event.is_dm():
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await discord.Send.To("user", user_id).Text(f"あなたが言った: {text}")
```

### Embed メッセージの送信

```python
embed = {
    "title": "サーバーのお知らせ",
    "description": "ErisPulse Discord アダプターをご利用いただきありがとうございます",
    "color": 3447003,
    "fields": [
        {"name": "バージョン", "value": "4.4.3", "inline": True},
        {"name": "フレームワーク", "value": "ErisPulse", "inline": True},
    ],
    "footer": {"text": "Powered by ErisPulse"},
    "timestamp": "2025-01-01T00:00:00.000Z",
}
await discord.Send.To("group", channel_id).Embed(embed)
```

### Discord 特有のメソッドの使用

```python
@message.on_message()
async def handle(event):
    if event.get("platform") != "discord":
        return

    channel_id = event.get_channel_id()
    guild_id = event.get_guild_id()
    is_dm = event.is_dm()
    embeds = event.get_embeds()
    attachments = event.get_attachments()

    if embeds:
        await discord.Send.To("group", channel_id).Text(
            f"埋め込みメッセージ {len(embeds)} 個を受け取りました"
        )
```

### 対話イベントの処理

4.4.3 以降、INTERACTION_CREATE は `notice` / `discord_interaction` として配信されます：

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("platform") != "discord":
        return
    if event.get("detail_type") != "discord_interaction":
        return

    interaction = event.get_interaction_data()  # event["discord_interaction"] と同等
    if interaction.get("type") == 3:  # MESSAGE_COMPONENT
        await event.reply("ボタンがクリックされました！")
```



### Kook 适配

# Kookプラットフォームの特徴ドキュメント

KookAdapterは、Kook（開黒啦）Bot WebSocketプロトコルに基づいて構築されたアダプターであり、Kookのすべての機能モジュールを統合し、一貫したイベント処理とメッセージ操作のインターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.3.2
- 維持者: ShanFish
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要: Kook（元開黒啦）は、テキスト、音声、ビデオ通信をサポートするコミュニティプラットフォームであり、完全なBot開発インターフェースを提供します。
- アダプター名: KookAdapter
- 多アカウント対応: 複数のKook Botを同時に設定できます。
- 接続方式: WebSocket長接続（Kookゲートウェイ経由）
- 認証方式: Bot Tokenを用いた認証
- 鏈式修飾対応: `.Reply()`、`.At()`、`.AtAll()`などの修飾メソッドをチェーンで使用できます。
- OneBot12互換: OneBot12形式のメッセージ送信をサポートします。

## 設定説明

KookAdapterは複数アカウントの設定に対応しており、各アカウントは独立したKook Botに対応します。

```toml
# config.toml
# アカウント1
[KookAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"     # Kook Bot Token（必須、形式: Bot xxx/xxx）
bot_id = ""                   # BotのユーザーID（オプション、未記入の場合はtokenから解析）
compress = true               # WebSocket圧縮の有効化（オプション、デフォルトはtrue）
enabled = true                # アカウントの有効化（オプション、デフォルトはtrue）

# アカウント2
[KookAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
bot_id = ""
enabled = true
```

> 旧設定の互換性: 旧の単一アカウントの`[KookAdapter]`設定（tokenを含む）が検出された場合、自動的に`accounts.default`に移行されます。

**各アカウントの設定項目説明:**
- `token`: Kook BotのToken（必須）、[Kook開発者センター](https://developer.kookapp.cn)から取得、形式は`Bot xxx/xxx`
- `bot_id`: BotのユーザーID（オプション）、未記入の場合はtokenから自動解析されます。正確性を確保するため、手動で記入することを推奨します。
- `compress`: WebSocketデータ圧縮の有効化（オプション、デフォルトは`true`）、有効化するとzlibでデータを解凍します。
- `enabled`: アカウントの有効化（オプション、デフォルトはtrue）

**API環境:**
- Kook APIの基本アドレス: `https://www.kookapp.cn/api/v3`
- WebSocketゲートウェイはAPIを介して動的に取得: `POST /gateway/index`

## 標準化対応（4.3.2）

### イベントとアカウント

- **イベント `self.account_id` 注入**: すべてのイベントに発生元のアカウント名が注入され、複数アカウント下では`event.reply()`は自動的に該当アカウントで応答されます。

### Api署名対応

| 動作 | 署名 | 説明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新しい署名guild_idが最初のパラメータに；1つの位置パラメータのみ渡された場合、旧署名（channel_idと見なす）を互換します。 |
| get_channel_member_list | `(guild_id, channel_id)` | 同上互換ルール |
| get_guild_info / get_guild_list | - | dataは`guild_id` / `guild_name`などのフィールドを使用（旧`group_*`フィールドは破壊しないように保持） |

### エラーコード規格

エラーコードはSDKの標準化に従い、Kookプラットフォームの元のエラーコード（401xx/4xxxxなど）は直接retcodeとして使用されません：

| retcode | 説明 |
|---------|------|
| 0 | 成功（成功応答`message`は空文字列） |
| 33001 | ネットワークエラー（リクエスト異常、アカウントAPIインスタンスが初期化されていないなど） |
| 34100 | プラットフォームエラー（Kookが0以外のcodeを返した場合；元の応答は`kook_raw`に保持され、元のcodeは`kook_code`フィールドに別途保存） |
| 10002 | 不支持の動作（`get_guild_member_info` / `get_guild_member_list` / `set_guild_name` / `leave_guild` / `leave_channel`は明示的に返す；未知のAPIエンドポイントは例外を投げず、統一して10002を返す） |

## v5範式更新（4.1.0）

このアダプターはv5範式の対応を完了しました（段階的なアップグレード、API互換性あり）：

- **BaseConverter継承**: 転換器の共通フィールドはフレームワーク`build_base_event`で構築されます。
- **Api DSL**: 標準Apiアクションのマッピング（以下を参照）
- **標準 keyboard 段**: `{"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}}` テキスト+キーボードは自動的にKookカードメッセージ（section + action-group）に組み合わされます；.Keyboard(rows)修飾子は汎用構造を受け入れます。
- **spawn_background 任務の帰属**: 接続タスクはruntime.spawn_backgroundを使用します。
- **フレームワークのソフト依存**: ErisPulse>=2.7.1の実行時検出と警告；起動時にバージョンログを出力します。

### 標準Apiアクション

```python
from ErisPulse import sdk
kook = sdk.adapter.get("kook")

result = await kook.Api.get_self_info()              # GET /users/@me
result = await kook.Api.get_user_info(user_id)       # POST /user/view
result = await kook.Api.get_guild_info(guild_id)     # POST /guild/view（dataにguild_id / guild_nameを使用）
result = await kook.Api.get_guild_list()             # POST /guild/list
result = await kook.Api.get_channel_info(guild_id, channel_id)  # POST /channel/view（新しい署名guild_idが最初のパラメータ）
result = await kook.Api.get_channel_list(guild_id)   # POST /channel/list
await kook.Api.delete_message(msg_id)                # POST /message/delete
result = await kook.Api.Using("main").get_self_info()
```

### ボタン（keyboard）

```python
rows = [[{"label": "選択肢A", "type": "callback", "data": "vote:A"},
         {"label": "公式サイト",  "type": "link",     "data": "https://example.com"}]]
await kook.Send.To("channel", channel_id).Keyboard(rows).Text("選択してください")
# テキストとボタンは自動的にKookカードメッセージ（section + action-group）に組み合わされます。

# ボタンクリックのコールバック（標準フィールド）
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "kook" and event.get("button_data"):
        data = event["button_data"]
```

---

## 支援するメッセージ送信タイプ

すべての送信メソッドはチェーン式構文で実現されます。例えば：
```python
from ErisPulse.Core import adapter
kook = adapter.get("kook")

await kook.Send.To("group", channel_id).Text("Hello World!")
```

支援する送信タイプは以下の通りです：
- `.Text(text: str)`：純粋なテキストメッセージを送信します。
- `.Image(file: bytes | str)`：画像メッセージを送信します。ファイルパス、URL、バイナリデータに対応します。
- `.Video(file: bytes | str)`：ビデオメッセージを送信します。ファイルパス、URL、バイナリデータに対応します。
- `.File(file: bytes | str, filename: str = None)`：ファイルメッセージを送信します。ファイルパス、URL、バイナリデータに対応します。
- `.Voice(file: bytes | str)`：音声メッセージを送信します。ファイルパス、URL、バイナリデータに対応します。
- `.Markdown(text: str)`：KMarkdown形式のメッセージを送信します。
- `.Card(card_data: dict)`：カードメッセージ（CardMessage）を送信します。
- `.MergeForward(nodes, title="合併チャット記録")`：合併転送メッセージを送信します（カードにレンダリング：タイトルheader + 各メッセージごとにsection、KMDエスケープ、≤40ノード）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12形式のメッセージを送信します。

### 鏈式修飾メソッド（組み合わせ使用可能）

修飾メソッドは`self`を返すため、チェーンで呼び出すことができます。最終的な送信メソッドの前に呼び出す必要があります：

- `.Reply(message_id: str)`：指定したメッセージに返信（引用）します。
- `.At(user_id: str)`：指定したユーザーを@します。複数回呼び出すことで複数のユーザーを@できます。
- `.AtAll()`：全員を@します。

### 鏈式呼び出しの例

```python
# 基本的な送信
await kook.Send.To("group", channel_id).Text("Hello")

# メッセージの返信
await kook.Send.To("group", channel_id).Reply(msg_id).Text("返信メッセージ")

# ユーザーを@する
await kook.Send.To("group", channel_id).At("user_id").Text("こんにちは")

# 複数のユーザーを@する
await kook.Send.To("group", channel_id).At("user1").At("user2").Text("複数のユーザー@")

# 全員を@する
await kook.Send.To("group", channel_id).AtAll().Text("お知らせ")

# 組み合わせ
await kook.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("複合メッセージ")
```

### OneBot12メッセージのサポート

アダプターはOneBot12形式のメッセージ送信をサポートし、プラットフォーム間のメッセージ互換性を確保します：

```python
# OneBot12形式のメッセージを送信
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await kook.Send.To("group", channel_id).Raw_ob12(ob12_msg)

# 鏈式修飾と組み合わせる
ob12_msg = [{"type": "text", "data": {"text": "返信メッセージ"}}]
await kook.Send.To("group", channel_id).Reply(msg_id).Raw_ob12(ob12_msg)

# Raw_ob12でmentionとreplyメッセージセグメントを使用
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
    {"type": "reply", "data": {"message_id": "msg_id"}}
]
await kook.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

### 追加操作メソッド

メッセージ送信以外にも、Kookアダプターは以下の操作をサポートします：

```python
# メッセージの編集（KMarkdown type=9とCardMessage type=10のみサポート）
await kook.Send.To("group", channel_id).Edit(msg_id, "**更新後の内容**")

# メッセージの撤回
await kook.Send.To("group", channel_id).Recall(msg_id)

# ファイルのアップロード（ファイルURLの取得）
result = await kook.Send.Upload("C:/path/to/file.jpg")
file_url = result["data"]["url"]
```

## 送信メソッドの戻り値

すべての送信メソッドはTaskオブジェクトを返し、直接awaitして送信結果を取得できます。返り値はErisPulseアダプターの標準化された返り値規格に従います：

```python
{
    "status": "ok",           // 実行状態: "ok" または "failed"
    "retcode": 0,             // 返り値コード（0が成功、プラットフォームエラーは34100）
    "data": {...},            // 応答データ
    "message_id": "xxx",      // メッセージID
    "message": "",            // エラー情報（成功応答は空文字列）
    "kook_raw": {...},        // 元の応答データ
    "kook_code": 0            // Kookの元のcode（エラー時は保存）
}
```

### エラーコードの説明

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（リクエスト異常、アカウントAPIインスタンスが初期化されていないなど） |
| 34100 | プラットフォームエラー（Kookが0以外のcodeを返した場合、元の応答は`kook_raw`に保持され、元のcodeは`kook_code`に保存） |
| 10002 | 不支持の動作（「標準化対応（4.3.2）」のエラーコード規格を参照）

## 特有のイベントタイプ

`platform=="kook"`の検証が必要です。このプラットフォームの特性を使用するには。

### 核心的な違い

1. **チャンネルシステム**: Kookはサーバー（Guild）とチャンネル（Channel）の2層構造を使用し、チャンネルがメッセージの基本的な送信先です。
2. **メッセージタイプ**: Kookはテキスト(1)、画像(2)、ビデオ(3)、ファイル(4)、音声(8)、KMarkdown(9)、カードメッセージ(10)など、多様なメッセージタイプをサポートします。
3. **プライベートメッセージシステム**: Kookはチャンネルメッセージとプライベートメッセージを区別し、異なるAPIエンドポイントを使用します。
4. **メッセージ番号**: KookのWebSocketは`sn`番号を使用してメッセージの順序性を保証し、メッセージの一時保存と乱序の再配置をサポートします。
5. **メッセージの編集と撤回**: KMarkdownとCardMessageの既送信メッセージの編集とメッセージの撤回をサポートします。

### 拡張フィールド

- すべての特有のフィールドは`kook_`前接辞で識別されます。
- 元のデータは`kook_raw`フィールドに保持されます。
- `kook_raw_type`は元のKookメッセージタイプ番号を識別します（例: `1`はテキスト、`255`は通知イベント）。
- イベント`self.account_id`はイベントを発生させたアカウント名です（複数アカウント下では`event.reply()`は該当アカウントで自動的に受理されます）。

### 特殊フィールドの例

```python
# チャンネルテキストメッセージ
{
  "type": "message",
  "detail_type": "group",
  "user_id": "ユーザーID",
  "group_id": "チャンネルID",
  "channel_id": "チャンネルID",
  "message_id": "メッセージID",
  "self": {
    "platform": "kook",
    "user_id": "BotID",
    "account_id": "default"
  },
  "kook_raw": {...},
  "kook_raw_type": "1",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# 画像付きメッセージ
{
  "type": "message",
  "detail_type": "group",
  "user_id": "ユーザーID",
  "group_id": "チャンネルID",
  "channel_id": "チャンネルID",
  "message_id": "メッセージID",
  "kook_raw": {...},
  "kook_raw_type": "2",
  "message": [
    {"type": "image", "data": {"file": "画像URL", "url": "画像URL"}}
  ],
  "alt_message": "画像の内容"
}

# KMarkdownメッセージ
{
  "type": "message",
  "detail_type": "group",
  "user_id": "ユーザーID",
  "group_id": "チャンネルID",
  "message_id": "メッセージID",
  "kook_raw": {...},
  "kook_raw_type": "9",
  "message": [
    {"type": "text", "data": {"text": "解析後の純粋なテキスト"}}
  ]
}

# カードメッセージ
{
  "type": "message",
  "detail_type": "group",
  "user_id": "ユーザーID",
  "group_id": "チャンネルID",
  "message_id": "メッセージID",
  "kook_raw": {...},
  "kook_raw_type": "10",
  "message": [
    {"type": "json", "data": {"data": "カードのJSON内容"}}
  ]
}

# プライベートメッセージ
{
  "type": "message",
  "detail_type": "private",
  "user_id": "ユーザーID",
  "message_id": "メッセージID",
  "kook_raw": {...},
  "kook_raw_type": "1",
  "message": [
    {"type": "text", "data": {"text": "プライベートメッセージの内容"}}
  ]
}
```

### メッセージセグメントタイプ

Kookのメッセージタイプは`type`フィールドに基づいて対応するメッセージセグメントに自動変換されます：

| Kook type | 変換タイプ | 説明 |
|---|---|---|
| 1 | `text` | テキストメッセージ |
| 2 | `image` | 画像メッセージ |
| 3 | `video` | ビデオメッセージ |
| 4 | `file` | ファイルメッセージ |
| 8 | `record` | 音声メッセージ |
| 9 | `text` | KMarkdownメッセージ（純粋なテキスト内容を抽出） |
| 10 | `json` | カードメッセージ（元のJSON） |

メッセージセグメントの構造例：
```json
{
  "type": "image",
  "data": {
    "file": "画像URL",
    "url": "画像URL"
  }
}
```

### Mentionメッセージセグメント

メッセージに@情報が含まれている場合、メッセージセグメントの前に`mention`メッセージセグメントが挿入されます：

```json
{
  "type": "mention",
  "data": {
    "user_id": "@されたユーザーID"
  }
}
```

### mention_allメッセージセグメント

メッセージが全員を@している場合、`mention_all`メッセージセグメントが挿入されます：

```json
{
  "type": "mention_all",
  "data": {}
}
```

## WebSocket接続

### 接続フロー

1. Bot Tokenを使用して`POST /gateway/index`を呼び出し、WebSocketゲートウェイアドレスを取得します。
2. WebSocketゲートウェイに接続します。
3. HELLO（s=1）シグナルを受信し、接続状態を検証します。
4. ハートビートループを開始します（PING、s=2、30秒ごとに1回）、現在のsnを含みます。
5. メッセージイベント（s=0）を受信し、sn番号を使用して順序性を保証します。
6. ハートビート応答PONG（s=3）を受信します。

### シグナルタイプ

| シグナル | s値 | 説明 |
|------|-----|------|
| HELLO | 1 | サーバーの歓迎シグナル、接続成功後に受信します |
| PING | 2 | クライアントのハートビート、30秒ごとに送信し、現在のsnを含みます |
| PONG | 3 | ハートビート応答 |
| RESUME | 4 | 接続の再開シグナル、snを含みセッションを再開します |
| RECONNECT | 5 | サーバーが再接続を要求するシグナル、再びゲートウェイを取得する必要があります |
| RESUME_ACK | 6 | RESUME成功応答 |

### 断線再接続

- 接続が異常断線した場合、アダプターは自動的に再接続を試みます。
- 以前に`sn > 0`があった場合、まずRESUME（s=4）を試みます。
- RESUMEに失敗した場合、snとメッセージキューをリセットし、完全な新接続（HELLOフロー）を行います。
- RECONNECT（s=5）シグナルを受信した場合、状態をクリアして再接続します。

### メッセージ番号メカニズム

Kook WebSocketは`sn`（増加する番号）を使用してメッセージの順序性を保証します：

- 各メッセージイベント（s=0）を受信するたびに、snが増加します。
- 受信したメッセージのsnが連続していない場合、一時保存モードに入ります。
- 一時保存エリアのメッセージはsn順に並べ替えられ、欠落したメッセージが到着した後に順序に従って処理されます。
- 一時保存エリアがクリアされた後は、自動的に一時保存モードを終了します。

## 使用例

### チャンネルメッセージの処理

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

kook = sdk.adapter.get("kook")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "kook":
        return
    if event.get("detail_type") != "group":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await kook.Send.To("group", channel_id).Text("Hello!")
```

### プライベートメッセージの処理

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "kook":
        return
    if event.get("detail_type") != "private":
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await kook.Send.To("user", user_id).Text(f"あなたが言った: {text}")
```

### 通知イベントの処理（絵文字反応など）

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "kook":
        return

    sub_type = event.get("sub_type")

    if sub_type == "added_reaction":
        emoji = event.get("emoji", {})
        user_id = event.get("user_id")
        msg_id = event.get("message_id")
        print(f"ユーザー {user_id} がメッセージ {msg_id} に絵文字反応を追加しました")

    elif sub_type == "deleted_reaction":
        emoji = event.get("emoji", {})
        user_id = event.get("user_id")
        msg_id = event.get("message_id")
        print(f"ユーザー {user_id} がメッセージ {msg_id} の絵文字反応を削除しました")
```

### メディアメッセージの送信

```python
# 画像送信（URL）
await kook.Send.To("group", channel_id).Image("https://example.com/image.png")

# 画像送信（バイナリ）
with open("image.png", "rb") as f:
    image_bytes = f.read()
await kook.Send.To("group", channel_id).Image(image_bytes)

# ビデオ送信
await kook.Send.To("group", channel_id).Video("https://example.com/video.mp4")

# ファイル送信
await kook.Send.To("group", channel_id).File("https://example.com/file.pdf", filename="document.pdf")

# 音声送信
await kook.Send.To("group", channel_id).Voice("https://example.com/voice.mp3")
```

### KMarkdownとカードメッセージの送信

```python
# KMarkdown
await kook.Send.To("group", channel_id).Markdown("**太字** *斜体* [リンク](https://example.com)")

# カードメッセージ
card = {
    "type": "card",
    "theme": "primary",
    "size": "lg",
    "modules": [
        {"type": "header", "text": {"type": "plain-text", "content": "タイトル"}},
        {"type": "section", "text": {"type": "kmarkdown", "content": "内容"}}
    ]
}
await kook.Send.To("group", channel_id).Card(card)
```

### メッセージの編集と撤回

```python
# メッセージ送信
result = await kook.Send.To("group", channel_id).Markdown("**元の内容**")
msg_id = result["data"]["msg_id"]

# メッセージの編集（KMarkdownとCardMessageのみサポート）
await kook.Send.To("group", channel_id).Edit(msg_id, "**更新後の内容**")

# メッセージの撤回
await kook.Send.To("group", channel_id).Recall(msg_id)
```

### プライベートメッセージの編集と削除通知の処理

```python
@notice.on_notice()
async def handle_private_notice(event):
    if event.get("platform") != "kook":
        return

    sub_type = event.get("sub_type")

    if sub_type == "updated_private_message":
        msg_id = event.get("message_id")
        content = event.get("content")
        print(f"プライベートメッセージが更新されました: {msg_id}, 新しい内容: {content}")

    elif sub_type == "deleted_private_message":
        msg_id = event.get("message_id")
        print(f"プライベートメッセージが削除されました: {msg_id}")
```



### Matrix 适配

# Matrixプラットフォーム特性ドキュメント

MatrixAdapter は [Matrixプロトコル](https://spec.matrix.org/) をベースに構築されたアダプターで、Matrixプロトコルのすべてのコア機能モジュールを統合し、統一されたイベント処理とメッセージ操作インターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.6.1
- メンテナー: ErisPulse
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：Matrixはオープンな分散型通信プロトコルで、プライベートチャットやグループなど複数のシナリオに対応します
- アダプター名：MatrixAdapter
- マルチアカウント対応：複数の Matrix アカウントの同時設定に対応
- 接続方式：Long Polling（Matrix Sync API `/sync` 経由）
- 認証方式：access_token、または user_id + password ログインによる token 取得
- チェーン修飾対応：`.Reply()`、`.At()`、`.AtAll()` などのチェーン修飾メソッドに対応
- OneBot12互換：OneBot12 形式メッセージの送信に対応

## 設定説明

MatrixAdapter はマルチアカウント設定をサポートしており、各アカウントごとに homeserver と認証情報を個別に設定します。

```toml
# config.toml
# アカウント1
[Matrix_Adapter.accounts.default]
homeserver = "https://matrix.org"          # Matrixサーバーアドレス（必須）
access_token = "YOUR_ACCESS_TOKEN"          # アクセストークン（user_id+password のいずれか一方を選択）
user_id = ""                                # MatrixユーザーID（例：@bot:matrix.org）
password = ""                               # Matrixユーザーパスワード
auto_accept_invites = true                  # ルーム招待を自動承認するか（任意、デフォルトtrue）
enabled = true                              # 有効にするか（任意、デフォルトtrue）

# アカウント2
[Matrix_Adapter.accounts.bot2]
homeserver = "https://matrix.example.com"
access_token = "ANOTHER_TOKEN"
enabled = true
```

> 旧設定との互換性：旧式の単一アカウント `[Matrix_Adapter]` 設定（access_token を含む）が検出された場合、自動的に `accounts.default` へ移行されます。

**設定項目の説明（各アカウント）：**
- `homeserver`：Matrixサーバーアドレス（必須）、デフォルトは `https://matrix.org`
- `access_token`：アクセストークン、Matrixクライアントから取得できます。既に token をお持ちの場合はそのまま記入してください
- `user_id`：MatrixユーザーID（例：`@bot:matrix.org`）、`password` と併用してログインします
- `password`：Matrixユーザーパスワード、自動ログインして access_token を取得するために使用します
- `auto_accept_invites`：ルーム招待を自動承認するかどうか、デフォルトは `true`
- `enabled`：このアカウントを有効にするか（任意、デフォルトtrue）
- `encryption_enabled`：エンドツーエンド暗号化を有効にするかどうか、デフォルトは `false`
- `trust_all_devices`：未検証デバイスを自動信頼するかどうか（E2EE）、デフォルトは `true`
- `device_id`：デバイス ID（E2EE、通常は自動取得されるため記入不要）
- `store_path`：暗号化セッション保存ディレクトリ（E2EE）、デフォルトは `data/matrix/<アカウント名>`

**認証方式：**
- 方法1（推奨）：`access_token` を直接指定
- 方法2：`user_id` と `password` を指定すると、アダプターが自動的にログインAPIを呼び出して token を取得します

## v5 パラダイム更新（4.2.0）

- **BaseConverter 継承**：コンバーターの共通フィールドはフレームワークの build_base_event によって構築されます
- **Api DSL**：get_self_info/get_user_info/get_group_info/get_group_list/get_group_member_list/leave_group/delete_message(redact) + メタアクション
- **メッセージイベントへの message_id 追加**（event_id）；メッセージレジストリが delete_message をサポート
- **spawn_background タスク帰属**：同期/ハートビートタスクは runtime.spawn_background を使用するように変更
- **フレームワークのソフト依存**：実行時に ErisPulse>=2.7.1 を検出して通知；起動時にバージョンログを出力
- Matrix にはネイティブのボタン機能がないため、標準 keyboard セグメントは警告なしに無視されます（エラーにはなりません）

## エンドツーエンド暗号化（4.3.0）

4.3.0 から、アダプターは暗号化ルームのエンドツーエンド暗号化（matrix-nio[e2e] / vodozemac ベース）をネイティブサポートします：

```toml
[Matrix_Adapter.accounts.default]
user_id = "@bot:matrix.org"
password = "YOUR_PASSWORD"
encryption_enabled = true       # 有効化（デフォルトは false、既存デプロイへの影響なし）
trust_all_devices = true        # 未検証デバイスを自動信頼（デフォルト；false は厳格モード）
```

- 暗号化ルームでのメッセージ送受信は自動的に復号/暗号化、メディアはエンドツーエンド暗号化（`m.file.encrypted`）
- `device_id` は自動解析・永続化されます；セッションは `store_path`（デフォルト `data/matrix/<アカウント名>`）に保存されます。**削除しないでください**、削除すると過去のメッセージを復号できなくなります
- イベント Mixin に `event.is_encrypted()` を追加；メディアセグメントには `matrix_encrypted_file`（JWK）が付与され、`MatrixAdapter.decrypt_media()` で復号できます
- クロス署名とサーバー側キーバックアップには非対応；Python >= 3.10 が必要です
- 無効または matrix-nio 未インストールの場合は、自動的に平文モードへフォールバックします

詳細は後述の[エンドツーエンド暗号化（E2EE）](#エンドツーエンド暗号化e2ee)セクションおよび[アダプター README](https://github.com/ErisPulse/ErisPulse-MatrixAdapter) を参照してください。

## 標準化アラインメント

このセクションでは、アダプターと ErisPulse 標準化仕様の整合動作について説明します。仕様の詳細は SDK ドキュメント『API レスポンス仕様』（`docs/ja/standards/api-response.md`）および『送信メソッド仕様』（`docs/ja/standards/send-method-spec.md`）を参照してください。

### マルチアカウント受理（4.6.1 以降）

- すべてのイベントに `self.account_id`（送信元アカウント名）が注入されます；access_token ログインのアカウントも、`user_id` が空の場合でもマルチアカウント受理とイベントルーティングを正しく完了できます

### エラーコード標準化（4.6.x）

- **メディアアップロード/ダウンロード失敗とリクエストタイムアウトは一律 33001**（ネットワークエラー）
- **プラットフォーム API 失敗は一律 34100**（プラットフォームエラー）、Matrix errcode は `message` と `matrix_raw` フィールドに保持されます
- **取り消しコンテキスト欠落 10003**：`delete_message` がメッセージの帰属コンテキストを見つけられない場合、パラメータエラーを返します

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 10002 | サポートされていないアクション（例：get_friend_list、Matrix には友人の概念がない） |
| 10003 | 送信先が無効（Matrix ルームとして解析できない）、取り消しコンテキストの欠落 |
| 33001 | ネットワークエラー（メディアアップロード/ダウンロード失敗、リクエストタイムアウト） |
| 34100 | プラットフォーム API 失敗（Matrix errcode は message と matrix_raw に保持） |

### Send 仕様

- Send 全メソッドは `send_context` を読み取ります：イベントチェーン内では自動的に現在のイベント送信元アカウントを使用し、明示的に `Using()` で指定されたアカウントが優先されます
- HTML メソッド：`.Html(html, fallback)` でリッチテキストメッセージを送信；`HTML` は仕様上のスペル別名です（`Html` は既存モジュールとの互換性のため保持）
- `get_group_list` の戻り値の各項目に `group_name` フィールドを補完します（`get_group_info` と一致）

### 標準Apiアクション例

```python
from ErisPulse import sdk
matrix = sdk.adapter.get("matrix")
result = await matrix.Api.get_self_info()            # /account/whoami
result = await matrix.Api.get_group_info(room_id)    # m.room.name
result = await matrix.Api.get_group_list()           # /joined_rooms（各項目に group_name を含む）
await matrix.Api.delete_message(event_id)            # redact（レジストリが room_id を補完）
```

---

### 対応済みプラットフォーム機能

- **イベント**：メッセージ（m.room.message：テキスト/画像/ファイル/音声動画/返信/編集）、メンバー増減（m.room.member）、ルーム名変更などの状態イベント
- **セッション**：プライベートチャット（DM ルーム自動検出）/ グループ（ルーム）；送信は Text/Image/File/Voice/Video/Markdown/Raw_ob12 に対応
- **API**：whoami/profile/joined_rooms/ルーム状態/メンバーリスト/leave/redact（上記の Api DSL を参照）

---

## サポートされるメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実装されています。例：
```python
from ErisPulse.Core import adapter
matrix = adapter.get("matrix")

await matrix.Send.To("group", room_id).Text("Hello World!")
```

サポートされる送信タイプ：
- `.Text(text: str)`：プレーンテキストメッセージを送信します。
- `.Image(file: bytes | str)`：画像メッセージを送信します。ファイルパス、URL、MXC URI、バイナリデータに対応します。
- `.Voice(file: bytes | str)`：ボイスメッセージを送信します。ファイルパス、URL、MXC URI、バイナリデータに対応します。
- `.Video(file: bytes | str)`：動画メッセージを送信します。ファイルパス、URL、MXC URI、バイナリデータに対応します。
- `.File(file: bytes | str, filename: str = "")`：ファイルメッセージを送信します。ファイルパス、URL、MXC URI、バイナリデータに対応します。
- `.Notice(text: str)`：通知メッセージを送信します（Matrix の m.notice タイプ）。
- `.Html(html: str, fallback: str = "")`：HTML形式のメッセージを送信します。リッチテキストコンテンツに対応します（`HTML` は仕様上のスペル別名）。
- `.MergeForward(nodes, title="チャット履歴の結合")`：結合転送メッセージを送信します（formatted_body blockquote 引用ブロック形式；ホワイトリストにより details/インラインスタイルが剥離されます）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12 形式のメッセージを送信します。

### チェーン修飾メソッド（組み合わせ使用可能）

チェーン修飾メソッドは `self` を返し、チェーン呼び出しに対応しています。最終的な送信メソッドの前に呼び出す必要があります：

- `.Reply(message_id: str)`：指定したメッセージに返信します（Matrix `m.in_reply_to` 関係を使用）。
- `.At(user_id: str)`：指定したユーザーをメンションします（Matrix `m.mentions` フィールドで実装）。
- `.AtAll()`：ルーム内の全員をメンションします（Matrix `@room` メンションで実装）。

### チェーン呼び出し例

```python
# 基本送信（"user" ターゲットはユーザーID（@user:server、DMルームを自動逆引き）またはルームID（!room:server）をサポート）
await matrix.Send.To("user", "@alice:matrix.org").Text("Hello")

# メッセージに返信
await matrix.Send.To("group", room_id).Reply("$event_id").Text("返信メッセージ")

# ユーザーをメンション
await matrix.Send.To("group", room_id).At("@user:matrix.org").Text("こんにちは")

# 全員をメンション
await matrix.Send.To("group", room_id).AtAll().Text("お知らせ通知")

# 組み合わせ使用：返信 + メンション
await matrix.Send.To("group", room_id).Reply("$event_id").At("@user:matrix.org").Text("複合メッセージ")

# HTMLメッセージの送信
await matrix.Send.To("group", room_id).Html("<h1>タイトル</h1><p>内容</p>", fallback="タイトル\n内容")

# 通知メッセージの送信
await matrix.Send.To("group", room_id).Notice("システム通知")
```

### OneBot12メッセージサポート

アダプターは OneBot12 形式のメッセージ送信をサポートし、クロスプラットフォームのメッセージ互換を実現します：

```python
# OneBot12 形式メッセージの送信
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await matrix.Send.To("user", dm_room_id).Raw_ob12(ob12_msg)

# チェーン修飾との併用
ob12_msg = [{"type": "text", "data": {"text": "返信メッセージ"}}]
await matrix.Send.To("group", room_id).Reply("$event_id").Raw_ob12(ob12_msg)

# 複雑なメッセージ
ob12_msg = [
    {"type": "text", "data": {"text": "この画像を見てください："}},
    {"type": "image", "data": {"file": "https://example.com/image.png"}},
    {"type": "text", "data": {"text": "悪くないでしょう？"}}
]
await matrix.Send.To("group", room_id).Raw_ob12(ob12_msg)

# 位置情報メッセージ（標準 location セグメント → Matrix m.location；テキストと共存する場合は独立したイベントに分割）
ob12_msg = [
    {"type": "text", "data": {"text": "私はここにいます"}},
    {"type": "location", "data": {"latitude": 39.9, "longitude": 116.4, "title": "北京市"}}
]
await matrix.Send.To("group", room_id).Raw_ob12(ob12_msg)
```

## 送信メソッドの戻り値

すべての送信メソッドは Task オブジェクトを返し、await で直接送信結果を取得できます。戻り結果は ErisPulse アダプター標準化戻り値仕様に従います：

```python
{
    "status": "ok",           // 実行状態: "ok" または "failed"
    "retcode": 0,             // 戻りコード
    "data": {...},            // レスポンスデータ
    "message_id": "$event_id", // MatrixイベントID
    "message": "",            // エラーメッセージ
    "matrix_raw": {...}       // 生のレスポンスデータ
}
```

エラーコードの仕様については、前述の[標準化アラインメント](#標準化アラインメント)セクションを参照してください。

## 固有イベントタイプ

本プラットフォームの特性機能を使用するには、`platform=="matrix"` による判定が必要です

### コア差分ポイント

1. **分散型アーキテクチャ**：Matrix は分散型通信プロトコルで、ユーザーIDの形式は `@user:server.domain`、ルームIDの形式は `!room_id:server.domain` です
2. **ルーム概念**：Matrix はグループチャットとプライベートチャットを区別せず、すべてのセッションは「ルーム」です。アダプターは DM（Direct Message）アカウントデータによりプライベートチャットルームを自動識別します
3. **Long Polling 同期**：WebSocket ではなく `/sync` API によるロングポーリングで新イベントを取得します
4. **MXC URI**：メディアファイルは `mxc://server.domain/media_id` 形式で参照されます
5. **HTML リッチテキスト**：`formatted_body` による HTML 形式メッセージの送信に対応します
6. **絵文字リアクション**：メッセージレベルの絵文字リアクション（Reaction）に対応し、従来の返信メッセージとは異なります
7. **メッセージ編集**：`m.replace` 関係による送信済みメッセージの編集に対応します
8. **メッセージ取り消し**：`m.room.redaction` によるメッセージの取り消し/削除に対応します

### 拡張フィールド

- すべての固有フィールドは `matrix_` プレフィックスで識別されます
- 生データは `matrix_raw` フィールドに保持されます
- `matrix_raw_type` は元のMatrixイベントタイプを識別します（例：`m.room.message`、`m.room.member`）

### 特殊フィールド例

```python
# グループメッセージ
{
  "type": "message",
  "detail_type": "group",
  "user_id": "@user:matrix.org",
  "group_id": "!room_id:matrix.org",
  "matrix_room_id": "!room_id:matrix.org"
}

# プライベートチャットメッセージ
{
  "type": "message",
  "detail_type": "private",
  "user_id": "@user:matrix.org",
  "matrix_room_id": "!dm_room_id:matrix.org"
}

# 絵文字リアクション
{
  "type": "notice",
  "detail_type": "matrix_reaction",
  "matrix_reaction_event_id": "$reacted_msg_id",
  "matrix_reaction_key": "👍"
}

# メッセージ取り消し
{
  "type": "notice",
  "detail_type": "matrix_redaction",
  "matrix_redacted_event_id": "$deleted_msg_id"
}

# メッセージ編集
{
  "type": "message",
  "detail_type": "group",
  "matrix_edit": true,
  "matrix_original_event_id": "$original_event_id"
}

# スレッドメッセージ
{
  "type": "message",
  "detail_type": "group",
  "thread_id": "$thread_root_id"
}
```

### メッセージセグメントタイプ

Matrixメッセージは `msgtype` に基づいて自動的に対応するメッセージセグメントへ変換されます：

| msgtype | 変換タイプ | 説明 |
|---|---|---|
| m.text | `text` | テキストメッセージ |
| m.notice | `text` | 通知メッセージ |
| m.emote | `text` | アクションメッセージ |
| m.image | `image` | 画像メッセージ |
| m.audio | `audio` | オーディオメッセージ（標準メッセージセグメント名は `audio`；`voice` は送信メソッド名であり、セグメント名ではありません） |
| m.video | `video` | 動画メッセージ |
| m.file | `file` | ファイルメッセージ |
| m.location | `location` | 位置情報メッセージ（latitude/longitude は geo URI から解析） |

> メンション（mention）：メッセージ content 内の `m.mentions`（Matrix v1.11+ 仕様）は標準 `mention` セグメントに変換されます——
> `m.mentions.user_ids` → `mention(user_id=...)`、`m.mentions.room` → `mention(user_id="all")`。

メッセージセグメント構造例：

```json
// テキストメッセージ（HTML付き）
{
  "type": "text",
  "data": {
    "text": "プレーンテキスト内容",
    "html": "<b>HTMLコンテンツ</b>"
  }
}

// 画像メッセージ
{
  "type": "image",
  "data": {
    "url": "mxc://matrix.org/abc123",
    "filename": "photo.png",
    "matrix_mxc": "mxc://matrix.org/abc123",
    "info": {
      "mimetype": "image/png",
      "w": 800,
      "h": 600,
      "size": 123456
    }
  }
}

// 位置情報メッセージ（latitude/longitude は geo URI から解析）
{
  "type": "location",
  "data": {
    "latitude": 39.9,
    "longitude": 116.4,
    "matrix_geo_uri": "geo:39.9,116.4",
    "text": "北京市"
  }
}
```

### Event Mixin メソッド

MatrixAdapter は以下のイベント Mixin メソッドを登録しており、イベント処理内で直接呼び出せます：

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `get_room_id()` | `str` | ルームIDを取得 |
| `get_matrix_event_type()` | `str` | 元のMatrixイベントタイプを取得 |
| `get_matrix_sender()` | `str` | 元の送信者IDを取得 |
| `get_reaction_key()` | `str` | リアクションの絵文字を取得 |
| `is_edited()` | `bool` | メッセージが編集メッセージかどうかを判定 |
| `is_notice()` | `bool` | メッセージが m.notice タイプかどうかを判定 |

```python
@message.on_message()
async def handle_message(event):
    if event.get("platform") != "matrix":
        return

    room_id = event.get_room_id()
    event_type = event.get_matrix_event_type()
    sender = event.get_matrix_sender()
    is_edited = event.is_edited()
    is_notice = event.is_notice()
```

## Sync API 接続

### 同期フロー

1. access_token または user_id + password で認証します
2. `/_matrix/client/v3/account/whoami` を呼び出して bot_user_id を取得します
3. connect メタイベントを発行します
4. 初期同期（`/_matrix/client/v3/sync?timeout=0`）を実行して `next_batch` token を取得します
5. DM ルームを検出します（`/_matrix/client/v3/user/{user_id}/account_data/m.direct`）
6. Long Polling 同期ループを開始します（`/_matrix/client/v3/sync?since={next_batch}&timeout=30000`）
7. 各同期で返された新イベントを処理し、変換して発行します

### ハートビートメカニズム

- アダプターは 30 秒ごとに `heartbeat` メタイベントを発行します
- 接続成功時に `connect` メタイベントを発行します
- 切断時に `disconnect` メタイベントを発行します

### ルーム招待

- ルーム招待（`invite` 状態のルーム）を受信した際、`auto_accept_invites` が `true`（デフォルト）に設定されている場合、アダプターは自動的にルームへ参加します
- ルームへの参加には `/_matrix/client/v3/join/{room_id}` API を呼び出します

## エンドツーエンド暗号化（E2EE）

アダプターは 4.3.0 から、暗号化ルームのエンドツーエンド暗号化（matrix-nio[e2e] / vodozemac ベース）をネイティブサポートし、`encryption_enabled = true` で有効化できます。

### 動作メカニズム

- **同期**：有効化後、同期は nio E2EE セッションを経由し、デバイスキーのアップロード、ワンタイムキーの補充、to-device メッセージ（Olm/Megolm セッションキー配布）はすべて自動処理されます；timeline 内の `m.room.encrypted` イベントは自動的に平文イベントへ復号され、その後統一変換が行われます
- **送信**：ターゲットルームが暗号化ルームの場合、自動的に Megolm セッションを共有してペイロードを暗号化します；復号に失敗したイベントはスキップされ、警告が記録されます
- **メディア**：暗号化ルームでのメディアアップロードはエンドツーエンド暗号化（`m.file.encrypted`）です；受信側のメディアセグメントには `matrix_encrypted_file`（JWK、url/key/iv/hashes を含む）が付与され、暗号文をダウンロードした後、`MatrixAdapter.decrypt_media(ciphertext, key, iv, sha256)` で復号できます
- **デバイス**：`device_id` は自動解析（ログインレスポンス → `/whoami` → ローカル永続化）され、パスワードでの再ログイン時は同一デバイスを再利用します；`trust_all_devices = true`（デフォルト）は未検証デバイスを自動信頼（bot シナリオでの慣例）、`false` は厳格モードです
- **フォールバック**：E2EE が無効または matrix-nio が未インストールの場合、自動的に平文 REST パスへフォールバックし、動作は旧版と完全に一致します

### モジュール側インターフェース

- イベント Mixin：`event.is_encrypted()` でメッセージが暗号化ルームからのものかを判定
- メディアセグメントフラグ：`encrypted: true` と `matrix_encrypted_file`（JWK）
- 復号ヘルパー：`MatrixAdapter.decrypt_media(file_bytes, key, iv, hash_value) -> bytes`

### 既知の制限

- クロス署名（cross-signing）とサーバー側キーバックアップ（room key backup）には対応していません
- ローカルセッション保存ディレクトリ（`store_path`、デフォルト `data/matrix/<アカウント名>`）を削除すると、過去のメッセージを復号できなくなります
- 対話式 SAS（絵文字）検証は現時点で未対応で、今後のバージョンで提供予定です

## 使用例

### グループメッセージの処理

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

matrix = sdk.adapter.get("matrix")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "matrix":
        return
    if event.get("detail_type") != "group":
        return

    text = event.get_text()
    room_id = event.get("group_id")

    if text == "hello":
        await matrix.Send.To("group", room_id).Reply(
            event.get("message_id")
        ).Text("Hello!")
```

### 絵文字リアクションの処理

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_reaction(event):
    if event.get("platform") != "matrix":
        return

    if event.get("detail_type") == "matrix_reaction":
        reaction_key = event.get("matrix_reaction_key")
        reacted_event_id = event.get("matrix_reaction_event_id")
        room_id = event.get_room_id()
        # 絵文字リアクションを処理...
```

### メディアメッセージの送信

```python
# 画像の送信（URL）
await matrix.Send.To("group", room_id).Image("https://example.com/image.png")

# 画像の送信（MXC URI）
await matrix.Send.To("group", room_id).Image("mxc://matrix.org/abc123")

# 画像の送信（バイナリデータ）
with open("image.png", "rb") as f:
    image_bytes = f.read()
await matrix.Send.To("group", room_id).Image(image_bytes)

# 画像の送信（ローカルファイルパス）
await matrix.Send.To("group", room_id).Image("/path/to/image.png")

# ファイルの送信（ファイル名付き）
await matrix.Send.To("group", room_id).File("/path/to/document.pdf", filename="ドキュメント.pdf")
```

### メッセージ編集の処理

```python
@message.on_message()
async def handle_edited_message(event):
    if event.get("platform") != "matrix":
        return

    if event.is_edited():
        original_id = event.get("matrix_original_event_id")
        # 編集メッセージを処理...
```

### メンバー変更の監視

```python
@notice.on_notice()
async def handle_member_change(event):
    if event.get("platform") != "matrix":
        return

    detail_type = event.get("detail_type")

    if detail_type == "group_member_increase":
        user_id = event.get("user_id")
        nickname = event.get("user_nickname")
        print(f"ユーザー {nickname} ({user_id}) がルームに参加しました")

    elif detail_type == "group_member_decrease":
        user_id = event.get("user_id")
        operator_id = event.get("operator_id")
        print(f"ユーザー {user_id} が削除されました、操作者: {operator_id}")
```



### QQBot 适配

# QQBotプラットフォーム機能ドキュメント

QQBotAdapter は、QQ公式ボット（QQ OpenAPI）プロトコルに基づいて構築されたアダプターです。グループチャット、プライベートチャット、チャンネルなど全シナリオの機能を統合し、OneBot12 標準イベント、標準Apiアクション、リクエスト操作インターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 5.3.3
- メンテナー: ErisPulse
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：QQ公式ボット開発API、グループチャット、プライベートチャット、チャンネルなど多様なシナリオをサポート
- アダプター名：QQBotAdapter
- 接続方式：**WebSocket 常時接続**（デフォルト）または **Webhook HTTP コールバック**（アカウントごとの設定、Ed25519 署名検証）
- 認証方式：appId + clientSecret で access_token を取得（7200秒、45秒前に自動リフレッシュ）
- APIルートアドレス：`https://api.bot.qq.com`（v5 から公式統一ドメイン、sandbox は廃止）
- OneBot12互換：メッセージ送受信、イベント、**標準Apiアクション**、**リクエスト操作**を完全カバー
- マルチアカウント：対応、`accounts` 下の任意のアカウントを並列実行（websocket/webhook モードの混在可能）

## 設定説明

```toml
# config.toml
[QQBot_Adapter]
intents = "[0, 9, 12, 25, 26, 27]"   # グローバル：購読するイベントの intents（JSON配列、イベント名対応）

[QQBot_Adapter.accounts.default]
appid = "YOUR_APPID"                 # QQボットアプリケーションID（必須）
secret = "YOUR_CLIENT_SECRET"        # QQボットクライアントシークレット（必須）
mode = "websocket"                   # イベント受信方式：websocket / webhook
bot_id = ""                          # ボットID（空欄で自動取得；Using() での特定用に手動入力可）
gateway_url = ""                     # WebSocketゲートウェイアドレス（空欄の場合 /gateway/bot から動的取得）
api_base_url = "https://api.bot.qq.com"  # APIルートアドレス（プロキシ用にカスタマイズ可）
access_token_url = ""                # カスタムトークンAPI（空欄の場合は公式APIを使用）
webhook_path = "/webhook"            # Webhookコールバックパス（mode=webhook 時に有効）
enabled = true
```

**v5 破壊的変更：**
- `sandbox` フィールドは廃止されました：公式は `api.bot.qq.com` に統一されており、旧設定の sandbox は自動的に移行されて無視されます（警告を出力）
- 旧版のフラット設定（`[QQBot_Adapter]` の下に直接 appid/secret を記述）は自動的に `accounts.default` へ移行されます
- フレームワークは**ソフト依存**です：アダプターのインストールでフレームワークバージョンは引き上げられません；実行時に `ErisPulse>=2.7.1` を検出して通知します

**intents の説明（ビット番号またはイベント名をサポート）：**

| ビット | イベント名 | 説明 |
|----|--------|------|
| 0 | GUILDS | チャンネル変更 |
| 1 | GUILD_MEMBERS | チャンネルメンバー変更 |
| 9 | GUILD_MESSAGES | チャンネルメッセージ（プライベートドメインは審査必要） |
| 10 | GUILD_MESSAGE_REACTIONS | チャンネルメッセージリアクション |
| 12 | DIRECT_MESSAGE | チャンネルDM |
| 24 | GROUP_MEMBER | グループメンバー変更（**v5新規**） |
| 25 | GROUP_AND_C2C_EVENT | グループ@メッセージとプライベートチャットメッセージ |
| 26 | INTERACTION | インタラクションイベント（ボタンなど） |
| 27 | MESSAGE_AUDIT | メッセージ審査イベント |
| 28 | FORUMS_EVENT | フォーラムイベント（プライベートドメインのみ） |
| 29 | AUDIO_ACTION | オーディオ操作 |
| 30 | PUBLIC_GUILD_MESSAGES | チャンネルメッセージ（パブリックドメイン） |

```toml
# 2つの書き方は等価
intents = "[0, 9, 12, 25, 26, 27]"
intents = '["GUILDS", "GUILD_MESSAGES", "DIRECT_MESSAGE", "GROUP_AND_C2C_EVENT", "INTERACTION", "MESSAGE_AUDIT"]'
```

## 標準化アラインメント

本セクションでは、アダプターと ErisPulse 標準化仕様に準拠した動作について説明します。仕様の詳細は、SDK ドキュメントの『リクエスト操作仕様』（`docs/ja/standards/request-action-spec.md`）および『API レスポンス仕様』（`docs/ja/standards/api-response.md`）を参照してください。

### エラーコードの標準化（5.3.x）

- **プラットフォームエラーは統一して 34100**：QQ公式 API がエラーを返した場合は `retcode=34100` を返し、元のレスポンス（公式の `code`/`message` を含む）は `qqbot_raw` フィールドに保持されます（メディアアップロード失敗も同様に 34100 を使用）
- **タイムアウトは 33001**：API 呼び出しのタイムアウトは `retcode=33001` を返します（旧 32000 は使用されません）
- **撤回コンテキスト欠落は 10003**：`delete_message` でメッセージの帰属コンテキストが見つからない場合は `retcode=10003` を返します（パラメータエラー）
- **リクエスト系は 34001/34003 を維持**：リクエストが存在しないまたは期限切れの場合は `34001` を返します；リクエストコンテキストにルーティングパラメータが欠落している場合は `34003` を返します

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 10001 | パラメータ欠落/エンドポイントが空 |
| 10002 | サポートされていないアクション |
| 10003 | 送信先/アカウントを特定できない、撤回コンテキスト欠落などのパラメータエラー |
| 33000 | ネットワーク/API呼び出し異常 |
| 33001 | リクエストタイムアウト |
| 34001 | リクエストが存在しないまたは期限切れ（Request DSL） |
| 34003 | リクエストコンテキストにルーティングパラメータが欠落（Request DSL） |
| 34100 | プラットフォームビジネスエラー（元のレスポンスと公式 code は `qqbot_raw` に保持） |

### 通知イベントの命名（5.3.x）

フレンド追加・削除の通知イベントは標準命名に統一されました：

| 公式イベント | 変換後の detail_type | 説明 |
|----------|-------------------|------|
| FRIEND_ADD | `friend_increase` | フレンド追加（旧 `friend_add` は廃止） |
| FRIEND_DEL | `friend_decrease` | フレンド削除（旧 `friend_del` は廃止） |

### リクエストコンテキストの保持（5.3.2 以降）

グループ参加申請イベントのエントリは、`request_id` を申請コンテキスト（グループ/申請者 openid）にマッピングしてキャッシュします（TTL 3600 秒、上限 512 件、リクエスト処理成功後にクリア）。承認実行時は `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}` にルーティングされます。

### 拡張アクションのルーティング（5.3.x）

チャンネルメンバー権限の照会は、プラットフォームプレフィックス付きの拡張アクションを通じて提供されます：

```python
result = await qqbot.Api.call("qqbot.get_channel_member_permissions", channel_id="...", member_id="...")
```

### Stream 送信の send_context 読み取り

ストリーミングメッセージ（`.Stream()`）は `send_context` を読み取ります：イベントチェーン内では現在のイベント発生源アカウントを自動的に使用し、明示的に `Using()` で指定されたアカウントが優先されます。

## メッセージ送信

### 基本送信

```python
from ErisPulse import sdk
qqbot = sdk.adapter.get("qqbot")

# テキストを送信
await qqbot.Send.To("user", user_openid).Text("Hello World!")

# グループチャット@メッセージ（自動的に <qqbot-at-user id="x" /> 形式を使用）
await qqbot.Send.To("group", group_openid).At("member_openid").Text("@あなた")
await qqbot.Send.To("group", group_openid).AtAll().Text("お知らせ")

# チャンネルメッセージ（@ は自動的に <@user_id> 形式を使用）
await qqbot.Send.To("channel", channel_id).Text("チャンネルメッセージ")

# チャンネルDM（先にセッションを作成）
dms = await qqbot.create_dms(user_id, source_guild_id)
await qqbot.Send.To("dms", dms["data"]["guild_id"]).Text("DM")

# メッセージへの返信（パッシブ返信、自動的に msg_id を付与）
await qqbot.Send.To("group", group_openid).Reply(msg_id).Text("返信内容")

# マルチアカウント（Using/Account でアカウント名または bot_id を指定）
await qqbot.Send.Using("account2").To("group", group_openid).Text("2つ目のボットからの送信")
```

### リッチメディア

```python
# URL / ローカルパス / バイナリの3方式をサポート；5MB超過時は自動分割アップロード
await qqbot.Send.To("group", gid).Image("https://example.com/img.png")
await qqbot.Send.To("user", uid).Image("/path/to/local.png")
await qqbot.Send.To("user", uid).Voice(open("audio.mp3", "rb").read())
await qqbot.Send.To("user", uid).Video("https://example.com/v.mp4")
await qqbot.Send.To("user", uid).File(b"...", filename="doc.pdf")

# チャンネル画像は multipart ダイレクトアップロード（file_image）
await qqbot.Send.To("channel", cid).Image(open("img.png", "rb").read())
```

`file_type` のマッピング：画像=1、動画=2、音声=3、ファイル=4（メッセージセグメントタイプから自動判定、`file` セグメントは拡張子から推測）。

### Markdown / Ark / Embed / Keyboard

```python
# ネイティブ Markdown
await qqbot.Send.To("group", gid).Markdown("# タイトル\n- リスト項目")

# テンプレート Markdown
await qqbot.Send.To("user", uid).Markdown(template_id=1, kv=[{"key": "title", "value": "通知"}])
await qqbot.Send.To("user", uid).Markdown(custom_template_id="23456", kv=[...])

# Ark テンプレート
await qqbot.Send.To("user", uid).Ark(23, [{"key": "a", "value": "b"}])

# Embed（チャンネル/チャンネルDMのみ）
await qqbot.Send.To("channel", cid).Embed({"title": "タイトル", "content": "内容"})

# キーボード（自動的に markdown タイプに設定され bot_appid を付与）
keyboard = {"content": {"rows": [[{"label": "確認", "type": 2, "data": "ok"}]]}}
await qqbot.Send.To("group", gid).Keyboard(keyboard).Text("選択してください")

# 一括転送（公式 md には折りたたみ構文がないため引用リストとしてレンダリング；ネイティブ Markdown 権限が必要、失敗時は自動的にプレーンテキストへフォールバック）
await qqbot.Send.To("group", gid).MergeForward(nodes)
```

### ストリーミングメッセージ（v5 新規、1対1チャット）

```python
# 単発のストリーミング送信（input_state=10 で直接完了）
await qqbot.Send.To("user", openid).Stream("回答内容")

# 複数回追記のストリーミング
r = await qqbot.stream_message(openid, "1つ目の部分", input_state=1, msg_id=パッシブmsg_id)
stream_id = r["data"]["id"]
r = await qqbot.stream_message(openid, "2つ目の部分", stream_msg_id=stream_id, index=1, input_state=1)
r = await qqbot.stream_message(openid, "最後の部分", stream_msg_id=stream_id, index=2, input_state=10)
```

### メッセージの撤回

```python
# 標準 Api アクション：メッセージの発生源（グループ/プライベートチャット/チャンネル/DM）に応じて自動的に対応する撤回エンドポイントへルーティング
await qqbot.Api.delete_message(message_id)
```

アダプターは送受信メッセージの帰属先を自動的に登録するため、group_id/channel_id を手動で渡す必要はありません；コンテキストが欠落している場合は `retcode=10003` を返します。

## OneBot12 標準Apiアクション（v5 新規）

```python
# ボット情報
result = await qqbot.Api.get_self_info()

# グループ管理
result = await qqbot.Api.get_group_info(group_openid)          # {group_id, group_name}
result = await qqbot.Api.get_group_member_list(group_openid)   # 自動ページング集約
result = await qqbot.Api.get_group_member_info(group_openid, member_openid)

# チャンネル
result = await qqbot.Api.get_guild_list()
result = await qqbot.Api.get_guild_info(guild_id)
result = await qqbot.Api.get_guild_member_list(guild_id)
result = await qqbot.Api.get_channel_list(guild_id)
result = await qqbot.Api.get_channel_info(guild_id, channel_id)
await qqbot.Api.set_channel_name(guild_id, channel_id, "新しい名前")
await qqbot.Api.leave_channel(guild_id, channel_id)            # サブチャンネルを削除

# メタアクション
result = await qqbot.Api.get_status()   # {"good": bool, "bots": [...]}
result = await qqbot.Api.get_version()  # {"impl": "ErisPulse-QQBotAdapter", "onebot_version": "12"}

# マルチアカウント
result = await qqbot.Api.Using("account2").get_self_info()
```

サポートされている標準アクション：`get_self_info` / `get_group_info` / `get_group_member_info` / `get_group_member_list` / `get_guild_info` / `get_guild_list` / `get_guild_member_info` / `get_guild_member_list` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `leave_channel` / `delete_message` / `get_status` / `get_version` / `get_supported_actions`。サポートされていないアクションは `retcode=10002` を返します（例：`get_friend_list`。QQ公式に対応するAPIがないため）。

## リクエスト操作（Request DSL、v5 新規）

`GROUP_JOIN_REQUEST`（グループ参加申請）イベントは、1対1インタラクションの `request` イベントに変換され、標準化された承認をサポートします：

```python
from ErisPulse.Core.Event import request as request_event

@request_event.on_request()
async def handle_join_request(event):
    if event.get("platform") != "qqbot":
        return
    # 自動承認
    result = await event.approve()
    # または拒否：await event.reject(comment="条件を満たしていません")
    # またはアカウント指定：await qqbot.Request(event["request_id"]).Using("account2").accept()
```

- `request_id` = 公式 `join_request_id`
- アダプターは申請コンテキスト（グループ/申請者 openid）を自動的にキャッシュし、実行時は `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}` にルーティングします
- 拒否には `reject_reason` を付与できます；コンテキストが期限切れの場合は `retcode=34001` を返します

プラットフォームメソッドを直接呼び出すこともできます：

```python
await qqbot.approve_group_join(group_openid, member_openid, join_request_id, approve=True)
await qqbot.approve_group_join(group_openid, member_openid, approve=False, reject_reason="理由")
```

## プラットフォームネイティブAPIメソッド群

アダプターは完全な QQ 公式 API を公開しています（第1引数は多くの場合ターゲットID、`account_id` でアカウントを任意指定可能）：

### ボット / インタラクション
`get_me()`、`reply_interaction(interaction_id, code=0)`

### チャンネル（Guild）
`get_guilds()`、`get_guild(guild_id)`、`mute_guild_all(guild_id, mute_seconds)`、
`get_guild_roles` / `create_guild_role` / `update_guild_role` / `delete_guild_role`、
`get_guild_api_permission`、`demand_guild_api_permission(guild_id, channel_id, path, method, desc)`

### サブチャンネル（Channel）
`get_channels`、`get_channel`、`create_channel(guild_id, name, type=0, ...)`、`update_channel(channel_id, name=..., ...)`、`delete_channel`、
`get_channel_pins`、`pin_message`、`unpin_message`

### チャンネルメンバー
`get_guild_members`、`get_guild_member`、`mute_guild_members`（一括/全チャンネル）、`mute_guild_member`、
`add_guild_member_role` / `remove_guild_member_role`、`kick_guild_member`

### 権限 / お知らせ / リアクション
`get_channel_role_permissions`、`update_channel_role_permissions`、`get_channel_member_permissions`（拡張アクション `qqbot.get_channel_member_permissions`）、`update_channel_member_permissions`、`create_announce`、
`add_reaction`、`delete_reaction`、`get_reaction_users`

### スケジュール / スレッド / オーディオ
`get_schedules`、`get_schedule`、`create_schedule`、`update_schedule`、`delete_schedule`、
`get_threads`、`get_thread`、`publish_thread(channel_id, title, content, format=3)`、`delete_thread`、
`control_audio(channel_id, audio_url, text, status)`、`mic_online`、`mic_offline`

### グループ管理（v2、**一部のAPIはホワイトリストボットのみ開放**）
```python
await qqbot.get_group_info_raw(group_openid)          # グループ情報
await qqbot.get_group_bot_state(group_openid)         # グループ内のボット状態
await qqbot.get_group_members(group_openid)           # メンバーリスト（next_cursor を含む）
await qqbot.get_group_member(group_openid, member_openid)
await qqbot.batch_remove_group_members(group_openid, [member_openid], add_to_blacklist=False)
await qqbot.get_group_member_blacklist(group_openid)
await qqbot.update_group_member_blacklist(group_openid, "add", [member_openid])
await qqbot.get_group_join_requests(group_openid)     # 参加申請リスト
await qqbot.approve_group_join(...)                   # 参加申請の承認
await qqbot.get_group_restrict_setting(group_openid)  # ミュート設定
await qqbot.set_group_restrict(group_openid, [{"op": "add", "member_openid": "...", "mute_expire_at": 123}])
# 参加承認ポリシー
await qqbot.get_join_approval_strategies()
await qqbot.create_join_approval_strategy(strategy_dict)
await qqbot.update_join_approval_strategy(strategy_id, **fields)
await qqbot.delete_join_approval_strategy(strategy_id)
await qqbot.execute_join_approval_strategy(strategy_id)
await qqbot.update_join_approval_strategy_whitelist(strategy_id, "add", [user_ids])
```

### カスタムメニュー / コマンドパネル（v5 新規）
```python
# グローバルカスタムメニュー（C2C のみ有効；サブメニューは最大5項目、ネスト不可）
menu_items = [
    {"type": "send_message", "content": {"label": "ヘルプ", "content": "/help"}},
    {"type": "link", "content": {"label": "公式サイト", "content": "https://example.com"}},
]
await qqbot.update_custom_menu(menu_items)
result = await qqbot.get_custom_menu()

# コマンドパネル（scope: c2c/group/channel/dm；ボットごとに最大20個）
await qqbot.create_command_panel("c2c", [
    {"type": "command", "content": {"label": "天気照会", "content": "/weather"}},
    {"type": "link", "content": {"label": "もっと見る", "content": "https://example.com"}},
], remark="パネルの備考", target_type="all")
await qqbot.get_command_panels("c2c")
await qqbot.get_command_panel(panel_id)
await qqbot.update_command_panel(panel_id, items)
await qqbot.delete_command_panel(panel_id)
await qqbot.update_command_panel_targets(panel_id, "add", user_openids=[...])
```

## WebSocket 接続

### 接続フロー

1. appId + clientSecret で access_token を取得（`POST https://bots.qq.com/app/getAppAccessToken`）
2. `GET /gateway/bot` によりゲートウェイアドレスを動的取得（`gateway_url` 設定時はそれを直接使用）
3. OP_HELLO（op=10）を受信し、ハートビート間隔を取得
4. OP_IDENTIFY（op=2）を送信して認証（intents はビット演算による組み合わせをサポート）
5. READY を受信して session_id と bot_id を取得し、connect meta イベントを送信
6. ハートビートループ（op=1）とイベントディスパッチ（op=0）

### 切断時の再接続

- 最大再接続 50 回、指数バックオフ `min(5 * 2^n, 300)` 秒
- OP_RECONNECT（op=7）受信時はセッションを保持（Resume）；OP_INVALID_SESSION（op=9）の場合は再 Identify
- 送受信が正常な場合は再接続カウントを自動的にリセット

### Token 管理

- access_token の有効期限は 7200 秒、**45秒前に自動リフレッシュ**（リクエスト時の遅延チェック）
- リフレッシュ失敗時は自動的に 3 回リトライ（遅延を増加させながら）
- リクエストヘッダー：`Authorization: QQBot {token}` + **`X-Union-Appid: {appid}`**（v5 新規）

## Webhook 接入（v5 新規）

アカウントの `mode` を `webhook` に設定するだけで、HTTP コールバックでイベントを受信するように変更できます：

```toml
[QQBot_Adapter.accounts.mybot]
appid = "..."
secret = "..."
mode = "webhook"
webhook_path = "/webhook"    # 複数の webhook アカウントがある場合は競合回避のため自動的にアカウント名を追加
```

- アダプターは ErisPulse router を通じて HTTP ルートを登録し、起動ログに完全なコールバック URL が出力されます
- **Ed25519 署名検証**：シード = secret を 32 バイトまで循環埋め込み；`X-Signature-Ed25519` による `X-Signature-Timestamp + body` の署名を検証
- op=13 署名検証ハンドシェイク（コールバックアドレス設定の検証）と op=0 イベントディスパッチを自動処理
- `cryptography` ライブラリに依存（アダプターと共にインストール済み）

## イベント購読と openid 体系

1. QQBot は QQ番号ではなく openid 体系を使用し、ユーザー/グループの識別子はすべて openid 文字列です
2. グループメッセージはデフォルトで、ユーザーがボットを@した場合にのみ受信します（`GROUP_AT_MESSAGE_CREATE`）
3. **すべてのグループメッセージを受信**：[QQオープンプラットフォーム](https://q.qq.com/) のボット管理画面で該当する権限を有効にする必要があります（API では設定できません）；有効化後、非@グループメッセージは `GROUP_MESSAGE_CREATE` でプッシュされ、アダプターは変換を完全にサポートしています（`qqbot_is_at_message=false` とマーク；メッセージ内にボットへの@マークが含まれる場合は自動的に@メッセージとして認識されます）
4. **@検出**：QQ の「被@」はイベント名によって表現され、グループメッセージの @ マークは `<@{グループスペースopenid}>`（READY bot_id とは異なる id 体系）です。アダプターは両方のマークスタイルを自動解析し、ボットの mention セグメントを注入/正規化することで `on_at_message()`/`is_at_message()` を利用可能にします；同時に、各グループにおけるボットの openid を自動学習し、「すべてのグループメッセージを受信」モードの `GROUP_MESSAGE_CREATE` 内の@メッセージも認識できるようにします（元の openid は mention セグメントの `data.qqbot_openid` に保持されます）
5. パッシブ返信：グループ/プライベートチャットメッセージには `msg_id` または `event_id` が必要で、アダプターが自動的にキャッシュして付与します
6. `event_id` はリッチメディアと混在して送信できません（公式制限）。アダプターは自動的にダウングレード処理します
7. 送信は審査をトリガーする場合があり、結果は `qqbot_audit_pass` / `qqbot_audit_reject` イベントで通知されます
8. プログラム終了時は `shutdown()` を呼び出してリソースを解放します

## 使用例

### グループメッセージの処理（@検出）

```python
from ErisPulse.Core.Event import message

@message.on_at_message()
async def handle_at(event):
    if event.get("platform") != "qqbot":
        return
    text = event.get_text()
    if text == "チェックイン":
        await event.reply("チェックインしました")
```

### ボタンインタラクションの処理

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("detail_type") != "qqbot_interaction":
        return
    button_id = event.get("qqbot_button_id")
    await qqbot.reply_interaction(event.get("qqbot_interaction_id"), code=0)
    if button_id == "confirm":
        await qqbot.Send.To("group", event.get("group_id")).Text("確認しました")
```

### マルチアカウント起動

```toml
[QQBot_Adapter.accounts.bot_a]
appid = "A_APPID"
secret = "..."
enabled = true

[QQBot_Adapter.accounts.bot_b]
appid = "B_APPID"
secret = "..."
mode = "webhook"
enabled = true
```

2つのアカウントが並列に起動します：bot_a は WebSocket 経由、bot_b は Webhook 経由で、互いに影響しません。



### 云湖适配

# 云湖プラットフォームの特徴ドキュメント

YunhuAdapterは、Yunhuプロトコルに基づいて構築されたアダプターであり、Yunhuのすべての機能モジュールを統合し、一貫したイベント処理とメッセージ操作のインターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.7.0
- メンテナー: ErisPulse
- 最終更新日: 2026-12-13

## 基本情報

- プラットフォーム紹介: Yunhuは、企業向けのリアルタイムコミュニケーションプラットフォームです。
- アダプタ名: YunhuAdapter
- 多アカウント対応: bot_idで識別可能な複数のYunhuロボットアカウントを構成可能
- 鏈式修飾子対応: .Reply()などの修飾子メソッドをチェーンで使用可能
- OneBot12互換: OneBot12形式のメッセージ送信に対応

## v5 ファンタジー更新（4.4.0）

本アダプターはv5ファンタジーに完全に適合し、増分アップグレードでAPIは互換性を保持しています：

- **公式サービスAPI一覧**（Api DSL拡張メソッド）: 編集メッセージ、一括送信、メッセージリスト、ユーザー/グローバルボード、グループメンバーの禁止、グループメンバーの削除、グループメッセージタイプ制限、グループタグのCRUD、ユーザーにタグを付ける
- **標準 keyboard 段**（跨プラットフォーム相互作用コンポーネント標準）: {"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}} メッセージは自動的にYunhuのbuttonsに変換される。.Buttons(rows) / .Keyboard(rows) 修飾子は汎用構造を受け入れる（元の構造は後方互換）
- **相互作用コールバック標準フィールド**: ボタンクリック/A2UIイベントには interaction_id / button_data という標準フィールドが含まれる
- **spawn_background タスクの所属**: WS接続タスクは `runtime.spawn_background` を使用
- **フレームワークのソフト依存**: ErisPulse>=2.7.1を実行時に検出し、警告を表示する。起動時にバージョンログを出力する

### プラットフォーム拡張アクション（call / Api メソッド）

```python
from ErisPulse import sdk
yunhu = sdk.adapter.get("yunhu")

# Api メソッド（公式サービスAPI）
await yunhu.Api.edit_message(msg_id, recv_id, "group", "text", {"text": "新内容"})
await yunhu.Api.batch_send(["userId1", "userId2"], "text", {"text": "公告"})
await yunhu.Api.get_message_list(group_id, "group", before=10)
await yunhu.Api.set_user_board(chat_id, "group", "看板内容", expire_time=3600)
await yunhu.Api.dismiss_global_board()
await yunhu.Api.gag_group_member(group_id, user_id, 600)      # 禁言600秒、0=解除
await yunhu.Api.remove_group_member(group_id, user_id)
await yunhu.Api.set_group_msg_type_limit(group_id, "text,image")
await yunhu.Api.create_group_tag(group_id, "VIP", color="#FF5733")
await yunhu.Api.add_user_tag(group_id, user_id, "VIP")

# ボタンクリックコールバック（標準フィールド）
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "yunhu" and event.get("button_data"):
        data = event["button_data"]     # 跨プラットフォーム統一取値
        interaction_id = event["interaction_id"]
```

> 完全な標準説明は[跨プラットフォーム相互作用コンポーネント標準](../standards/standardization-guide.md)をご覧ください。

## v4.7.0 官方開放 API のアップグレード

このバージョンでは、対象雲湖公式ドキュメント v2 のサーバーサイド API とイベントフィールドを統一しました：

- **公式グループ照会**：`get_group_list`（GET /bot/groups）、`get_group_member_list` / `get_group_member_info`（GET /group/members、メンバー一覧の許可がグループオーナー/管理者によって有効化されている必要があります）
- **ロボット情報の公式化**：`get_self_info` は GET /bot/info を使用します（無効化/封禁状態を含む）；bot_id の取得は起動時に公式インターフェースを使用し、空のグループの検出はバックアップとしてのみ使用されます
- **グループ情報の公式化**：`get_group_info` は GET /group/info を使用します。返却される権限（allowEditGroupInfo など）、メッセージタイプの制限と封禁状態
- **@ 通知**：グループメッセージの送信時に `content.at` にユーザー ID のリストを記録します（@されたユーザーは通知を受け取ります）
- **ボタン規格**：ボタン行の出力は `text` / `actionType` を標準化します（1: 画面遷移、2: コピー、3: クリック報告）；元の `{text, actionType}` 構造はそのまま透過されます
- **コンテンツタイプ**：新規に記事 `yunhu_post`、音声・ビデオ通話 `yunhu_live` および不明なタイプの降格段 `yunhu_content` を追加
- **エラーコード**：プラットフォーム 1002 → 10003；1003/1004/1005/1007 → 34100（message が透過されます）
- **メディア制限**：画像のアップロード上限は 10MB、ビデオ/ファイルは 20MB です。ミュート期間は 0/600/3600/21600/43200/-1 のみを受け入れます
- **未認識イベント**：`notice` + `detail_type="yunhu.unrecognized_event"` に変更されます（`type="unknown"` は生成されません）

## 標準化対応（4.6.2）

このバージョンではアダプターの標準化が完了し、応答構造とエラーコードは[API応答規格](../standards/api-response.md)に従います。

### アカウントと多アカウントの完結

- **イベント注入 `self.account_id`**（内部アカウント名）: 受信したイベント `self` オブジェクトには、イベントを発生させたアカウント名が含まれており、`event.reply()` は自動的に**受信したアカウント**にルーティングされます。多アカウントの場面では、もう手動で `Using(bot_id)` を使用する必要はありません。
- **`call_api` 双重互換フィールド**: `account_id`（標準名）/ `_account_id`（旧名）の両方でアカウントを指定可能。フレームワークのApiDSL（`Api.Using(...)`）は自動的に適応
- **`Send` は `send_context` を読み取る**（イベントアカウントのバックアップ）: イベント処理コンテキスト内で `Send` を呼び出す場合、デフォルトでは送信元アカウントにフォールバックする

### エラーコード規格

| retcode | 含義 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 网络错误 | 云湖服务器失败等网络类异常 |
| 34100 | 平台失败 | 云湖返回失败；原始响应保留在 `yunhu_raw` |
| 10002 | 不支持 | 资源不存在（机器人/用户/群不存在）或平台无对应能力的标准动作 |
| 10003 | 参数错误 | 缺少或无效参数 |

> **4.6.2 変更点**: `_platform` を追加した後、`make_response` はフレームワークによって自動的に `yunhu_raw` を含む。プラットフォームの失敗はすべて `34100` を返す。"机器人/用户/群不存在" は `34001` から `10002`（リソースが存在しない）に変更された。

### 応答構造の調整

元の応答の非標準 `self` フィールドは `data.self_info`（bot_id を含む）に移動し、トップレベルには標準フィールドと `yunhu_raw` だけが残る：

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "self_info": {"user_id": "bot_id"},
    "messageInfo": {"msgId": "..."}
  },
  "message_id": "123456",
  "message": "",
  "yunhu_raw": {}
}
```

### 未知のイベントは静かに破棄されない

認識できないYunhuイベントは、`type="unknown"` イベント（`detail_type` は元のイベントタイプ、元のデータは `yunhu_raw` に保持）を生成し、警告ログを出力する。モジュールはこれに基づいて未対応のイベントタイプを調査できる。

### プラットフォーム拡張メソッドの約定

歴史的なプラットフォーム拡張メソッド（`edit_message` / `batch_send` / `set_user_board` / `gag_group_member` / `create_group_tag` など）は引き続き使用可能。**新しいプラットフォーム拡張はすべて `Api.call("yunhu.xxx", **params)` を通じて行う**（下記「プラットフォーム拡張アクション」を参照）。

---

## 支持するメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実現可能。例えば：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("user", user_id).Text("Hello World!")
```

サポートする送信タイプは以下の通りです：
- `.Text(text: str)`：純粋なテキストメッセージを送信。
- `.Html(html: str)`：HTML形式のメッセージを送信。`.HTML(html)` は別名（標準 Send メソッドの命名と一致させる）。
- `.Markdown(markdown: str)`：Markdown形式のメッセージを送信。
- `.MergeForward(nodes, title="合并聊天记录")`：合併転送メッセージを送信（<details>折りたたみHTMLカードとしてレンダリングされ、htmlチャネルを通じて送信される）。
- `.A2UI(text: str)`：A2UI形式のメッセージを送信。
- `.Image(file: bytes, stream: bool = False, filename: str = None)`：画像メッセージを送信。ストリームアップロードとカスタムファイル名をサポート。
- `.Video(file: bytes, stream: bool = False, filename: str = None)`：動画メッセージを送信。ストリームアップロードとカスタムファイル名をサポート。
- `.File(file: bytes, stream: bool = False, filename: str = None)`：ファイルメッセージを送信。ストリームアップロードとカスタムファイル名をサポート。
- `.Batch(target_ids: List[str], message: str, content_type: str = "text", **kwargs)`：一括メッセージ送信。
- `.Edit(msg_id: str, text: str, content_type: str = "text", buttons: List = None)`：既存のメッセージを編集。
- `.Recall(msg_id: str)`：メッセージを撤回。
- `.Board(content: str, content_type: str = "text")`：公告看板を送信。作用域は `To()` から推測される（ターゲットを指定=ローカル看板、未指定=グローバル看板）。チェーン修飾：`.Expire(duration)` 相対的な期限（秒）、`.ExpireAt(timestamp)` 絶対的な期限（秒単位のタイムスタンプ）、`.ForMember(member_id)` グループメンバー看板；**内容が空の場合は自動的に看板を撤回**。旧式 `Board("local", "公告")` 明示的な scope 書き込みもまだ互換性がある。
- `.DismissBoard()`：公告看板を撤回。作用域は `To()` から推測され、`.ForMember(member_id)` もサポートする。旧式 `DismissBoard("local")` 書き込みもまだ互換性がある。
- `.Stream(content_type: str, content_generator: AsyncGenerator, **kwargs)`：ストリームメッセージを送信。

### グループ管理メソッド

すべてのグループ管理メソッドはチェーン構文でグループを指定する必要がある。例えば：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("group", group_id).Kick(user_id)
```

- `.Kick(user_id: str)`：グループメンバーを削除。ロボットは`グループメンバーを削除する権限`が必要。
- `.Ban(user_id: str, duration: int = 600)`：ユーザーを禁止。`duration`は禁止時間（秒）、0は解除、-1は永久禁止。ロボットは`ユーザーを禁止する権限`が必要。
- `.CreateTag(tag: str, color: str = None, desc: str = None, sort: int = None)`：グループタグを作成。`color`は#RRGGBB形式、`sort`が小さいほど前に表示される。ロボットは`タググループを制御する権限`が必要。
- `.EditTag(tag: str, new_tag: str = None, color: str = None, desc: str = None, sort: int = None)`：グループタグを編集。各パラメータはオプションで、指定しない場合は変更しない。ロボットは`タググループを制御する権限`が必要。
- `.DeleteTag(tag: str)`：グループタグを削除。ロボットは`タググループを制御する権限`が必要。
- `.GetTagList()`：グループタグリストを取得。返却データには`list`配列が含まれる。
- `.AddUserTag(user_id: str, tag: str)`：ユーザーにタグを追加。ロボットは`タググループを制御する権限`が必要。
- `.RemoveUserTag(user_id: str, tag: str)`：ユーザーからタグを削除。ロボットは`タググループを制御する権限`が必要。
- `.SetMsgTypeLimit(types: str)`：グループ内のメッセージタイプを制限。`types`はメッセージタイプ名で、複数ある場合はカンマで区切る（例: `"text,image,video"`）、空文字列は制限しない。ロボットは`グループ情報を変更する権限`が必要。

### メッセージ検索メソッド

指定された会話（ユーザー/グループ）の履歴メッセージリストを取得するには、チェーン構文でターゲットを指定する必要がある。例えば：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

result = await yunhu.Send.To("group", group_id).GetMessages(before=10)
```

- `.GetMessages(message_id: str = None, before: int = None, after: int = None)`：会話の履歴メッセージを取得。返却データには`list`配列と`total`総数が含まれる。
  - `message_id`：メッセージID（オプション）。指定しない場合、`before`と組み合わせて最近のN件を返す。
  - `before`：指定したメッセージIDの前のN件を返す。
  - `after`：指定したメッセージIDの後のN件を返す。
  - > **注意：** `before` と `after` は少なくとも1つを指定する必要があり、0より大きくなければ、サーバーはメッセージを返さない。

Board 作用域は `To()` によって自動的に推測される：
- `To(target_type, target_id)` を指定 → ローカル看板（指定されたユーザー/グループ）
- `To()` を指定しない → グローバル看板

```python
# ローカル看板（60 秒後相対的な期限）
await yunhu.Send.To("group", group_id).Expire(60).Board("公告", content_type="markdown")

# グループメンバー看板（指定されたメンバーのみ表示）
await yunhu.Send.To("group", group_id).ForMember(user_id).Board("あなた専用")

# 絶対時間の期限
await yunhu.Send.To("group", group_id).ExpireAt(1785208268).Board("指定時間で期限切れ")

# グローバル看板
await yunhu.Send.Board("グローバル公告")

# ローカル看板をクリア（内容が空の場合は自動的に看板を撤回）
await yunhu.Send.To("group", group_id).Board("")
```

### ボタンパラメータの説明

`buttons` パラメータは、ボタンのレイアウトと機能を示すネストされたリストです。各ボタンオブジェクトには以下のフィールドが含まれます：

| フィールド         | タイプ   | 必須 | 説明                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | 是       | ボタン上の文字                                                         |
| `actionType` | int    | 是       | 動作タイプ：<br>`1`: URL に移動<br>`2`: コピー<br>`3`: イベントを報告            |
| `url`        | string | 否       | `actionType=1` の場合、移動先の URL を使用する                         |
| `value`      | string | 否       | `actionType=2` の場合、この値がクリップボードにコピーされる<br>`actionType=3` の場合、この値がサブスクライバに送信される |

例：
```python
buttons = [
    [
        {"text": "コピー", "actionType": 2, "value": "xxxx"},
        {"text": "クリックして移動", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "イベントを報告", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu.Send.To("user", user_id).Buttons(buttons).Text("ボタン付きメッセージ")
```
> **注意：**
> - ユーザーが**イベント報告ボタン**をクリックした場合にのみ、通知を受け取る。**コピー**と**URL移動**は通知を受け取れない。

### チェーン修飾メソッド（組み合わせ可能）

チェーン修飾メソッドは `self` を返し、チェーンで呼び出すことが可能。最終的な送信メソッドの前に呼び出す必要がある：

- `.Reply(message_id: str)`：指定されたメッセージに返信。
- `.At(user_id: str)`：指定されたユーザーを@する。
- `.AtAll()`：全員を@する。
- `.Buttons(buttons: List)`：ボタンを追加する。

### チェーン呼び出しの例

```python
# 基礎的な送信
await yunhu.Send.To("user", user_id).Text("Hello")

# メッセージの返信
await yunhu.Send.To("group", group_id).Reply(msg_id).Text("返信メッセージ")

# 返信 + ボタン
await yunhu.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("返信とボタン付きメッセージ")
```

### グループ管理の例

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# グループメンバーの削除
await yunhu.Send.To("group", group_id).Kick(user_id)

# ユーザーの禁止（10分間）
await yunhu.Send.To("group", group_id).Ban(user_id, duration=600)

# 禁止の解除
await yunhu.Send.To("group", group_id).Ban(user_id, duration=0)

# 永久禁止
await yunhu.Send.To("group", group_id).Ban(user_id, duration=-1)

# グループタグの作成
await yunhu.Send.To("group", group_id).CreateTag("VIPユーザー", color="#FF5733", desc="VIP会員")

# グループタグの編集
await yunhu.Send.To("group", group_id).EditTag("VIPユーザー", new_tag="SVIPユーザー", color="#33C4FF")

# グループタグの削除
await yunhu.Send.To("group", group_id).DeleteTag("VIPユーザー")

# グループタグリストの取得
result = await yunhu.Send.To("group", group_id).GetTagList()

# ユーザーにタグを追加
await yunhu.Send.To("group", group_id).AddUserTag(user_id, "VIPユーザー")

# ユーザーからタグを削除
await yunhu.Send.To("group", group_id).RemoveUserTag(user_id, "VIPユーザー")

# メッセージタイプの制限
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("text,image,video")

# メッセージタイプの制限を解除
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("")
```

### メッセージ検索の例

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# グループの最近10件のメッセージを取得（合計10件返される）
result = await yunhu.Send.To("group", group_id).GetMessages(before=10)

# グループで指定されたメッセージIDの前の10件を取得（合計11件返される）
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10)

# グループで指定されたメッセージIDの前後各10件を取得（合計21件返される）
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10, after=10)

# ユーザー会話の履歴メッセージを取得
result = await yunhu.Send.To("user", user_id).GetMessages(message_id="msg_xxx", before=10)
```

### OneBot12メッセージサポート

アダプターはOneBot12形式のメッセージを送信することをサポートし、跨プラットフォームメッセージの互換性を確保する：

- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12形式のメッセージを送信。

```python
# OneBot12形式のメッセージを送信
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu.Send.To("user", user_id).Raw_ob12(ob12_msg)

# チェーン修飾と組み合わせて使用
ob12_msg = [{"type": "text", "data": {"text": "返信メッセージ"}}]
await yunhu.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

## 標準 API 動作（ApiDSL）

> [!NOTE]
> この機能は ErisPulse **2.7.0+** および YunhuAdapter **4.3.0+** が必要です。

`Send` のチェーン送信に加え、アダプタは OneBot12 標準 API 動作と Yunhu プラットフォーム拡張動作を公開する `Api` 内部クラスを提供します。すべてのメソッドは標準レスポンス形式を返します。

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 情報照会（get_self_info/get_group_info/get_group_list は公式オープン API を経由；get_user_info は公開 Web API を経由）
result = await yunhu.Api.get_self_info()              # ロボット自身の情報（ブロック状態含む）
result = await yunhu.Api.get_user_info("7058262")     # 任意のユーザー情報（公開 Web API）
result = await yunhu.Api.get_group_info("635409929")  # グループ情報（ロボット権限含む）
result = await yunhu.Api.get_group_list()             # ロボットが所属するグループリスト
result = await yunhu.Api.get_group_member_list("635409929")  # グループメンバー（権限が必要）
result = await yunhu.Api.get_status()                 # 実行状態
result = await yunhu.Api.get_version()                # バージョン情報

# ファイル操作
result = await yunhu.Api.upload_file(type="path", name="a.png", path="./a.png")
result = await yunhu.Api.get_file("https://chat-file.jwznb.com/xxx")

# メッセージ撤回（chat_id + chat_type の追加が必要）
await yunhu.Api.delete_message("msg_id", chat_id="123", chat_type="group")

# 複数アカウント：特定の Bot アカウントを指定
info = await yunhu.Api.Using("bot1").get_self_info()
```

### 対応する標準動作

| メソッド | 説明 | データソース |
|------|------|---------|
| `get_self_info()` | ロボット自身の情報 | 公式オープン API（GET /bot/info；失敗時は公開 Web API にフォールバック） |
| `get_user_info(user_id)` | ユーザー情報（任意のユーザーが照会可能） | 公開 Web API（user/homepage） |
| `get_group_info(group_id)` | グループ情報（資料/権限/ブロック/メッセージタイプ制限） | 公式オープン API（GET /group/info） |
| `get_group_list(page=1, size=20)` | ロボットが所属するグループリスト | 公式オープン API（GET /bot/groups） |
| `get_group_member_list(group_id, page=1, size=100)` | グループメンバー一覧（メンバー一覧の権限が必要） | 公式オープン API（GET /group/members） |
| `get_group_member_info(group_id, user_id)` | 単一のグループメンバー情報（ページングでスキャンして一致するものを探す） | 公式オープン API（GET /group/members） |
| `upload_file(*, type, name, ...)` | ファイルのアップロード（image/video/file、画像は 10MB、動画/ファイルは 20MB まで）；`call_api("upload_file", ...)` は同ルート | Bot のオープン API |
| `get_file(file_id)` | ファイルの取得（file_id は URL、自動的に Referer を付けてダウンロードし base64 で返す）；`call_api("get_file", ...)` は同ルート | 代理ダウンロード |
| `delete_message(message_id, *, chat_id, chat_type)` | メッセージの撤回 | Bot のオープン API（/bot/recall） |
| `get_status()` | 実行状態（ローカル応答） | アダプタのローカル |
| `get_version()` | バージョン情報（ローカル応答） | アダプタのローカル |
| `get_supported_actions()` | 対応する動作名のリスト（ローカル応答、アカウントやネットワークに依存しない）；`call_api("get_supported_actions")` は同 | アダプタのローカル |

#### 動作宣言（get_supported_actions）

`data` はソートされた動作名の配列で、アダプタ側でローカル実装されている標準動作のみを列挙します：

`delete_message` / `get_file` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `get_self_info` / `get_status` / `get_supported_actions` / `get_user_info` / `get_version` / `upload_file`

- `delete_message` は `chat_id` + `chat_type` の追加が必要（不足時は 10003 を返す）；`upload_file` は自動的に image/video/file の種類を判定する
- 未実装の標準動作（下記参照）はアカウント解析やネットワークに依らずローカルで 10002 を返し、宣言には含まれない
- プラットフォームエンドポイント（例: `/bot/send`）や `yunhu.*` 拡張動作はオープン API を透過するため、宣言には含まれない
- `send_message` は Send DSL を経由するため、`call_api` 動作宣言には含まれない；`call_api("send_message")` は直接呼び出すと 10002 を返す

#### メディアメッセージと盗み防止（4.6.3）

Yunhu メディア CDN（`chat-img.jwznb.com` など）は **Referer 盗み防止**を有効にしています：直接の `GET` はすべて `403` となり、`Referer: https://im.jwzhd.com/` を含める必要があります。

- メディアメッセージ（image/video/file/audio）を受信した際、イベント内のメディアセグメントの `data.headers.Referer` にはすでにこの値が含まれています；自分でダウンロードするモジュールはこのヘッダーを含める必要があります
- または `call_api("get_file", file_id=<url>)` を直接使用し、アダプタが代理でダウンロードして base64 で返します（盗み防止処理を自動で行います）

```python
seg = event["message"][0]          # {"type": "image", "data": {...}}
img = await bot.call_api("get_file", file_id=seg["data"]["url"])
raw_bytes = base64.b64decode(img["data"]["base64"])
```

> **注意**：`get_user_info` は**非公式の公開 Web API**（chat-web-go.jwzhd.com）を経由して実現されています；`get_self_info` / `get_group_info` は公式オープン API に切り替えられました；`get_self_info` が失敗した場合は公開 Web API にフォールバックします。失敗時はすべて標準のエラーレスポンスを返します。

### 対応しない標準動作

以下の標準動作は Yunhu には対応する API がなく、呼び出すと `retcode=10002`（サポートされていない操作）を返します：
- `get_friend_list`（Bot のオープン API の「ロボットユーザー一覧」はまだリリース予定）
- `set_group_name` / `leave_group`
- チャンネル（Guild）体系の動作：`get_guild_info` / `get_guild_list` / `set_guild_name` / `get_guild_member_info` / `get_guild_member_list` / `leave_guild` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel`
- 元動作 `get_latest_events`
- `send_message`（`call_api` での直接呼び出しのみ；送信は Send DSL を使用）
- `upload_file_fragmented` / `get_file_fragmented`（prepare/transfer/finish 階段のメソッド；Yunhu には分割転送インターフェースがありません）

### プラットフォーム拡張動作

`Api.call("yunhu.xxx", **params)` を使用して Yunhu 特有の動作を呼び出し（パラメータは OB12 風の命名を使用し、アダプタが自動的に Yunhu フィールドに翻訳します）：

| 拡張動作 | 説明 | 等価 Send メソッド |
|---------|------|---------------|
| `yunhu.recall` | メッセージの撤回（msg_id, chat_id, chat_type） | `Send.To(...).Recall(msg_id)` |
| `yunhu.kick` | グループメンバーの排除（group_id, user_id） | `Send.To("group", g).Kick(uid)` |
| `yunhu.ban` | 禁言（group_id, user_id, duration） | `Send.To("group", g).Ban(uid, duration)` |
| `yunhu.unban` | 禁言の解除（group_id, user_id） | `Send.To("group", g).Ban(uid, duration=0)` |
| `yunhu.tag.create/edit/delete/list` | グループタグの CRUD（group_id, ...） | `Send.To("group", g).CreateTag(...)` など |
| `yunhu.tag.relate` / `yunhu.tag.relate_cancel` | ユーザーにタグを追加/削除 | `Send.To("group", g).AddUserTag(...)` など |
| `yunhu.set_member_title` / `yunhu.unset_member_title` | **メンバーの頭語の別名**（タグ ≈ 頭語、内部で tag.relate にマッピング） | — |
| `yunhu.msg_type_limit` | グループのメッセージタイプ制限（group_id, type） | `Send.To("group", g).SetMsgTypeLimit(...)` |
| `yunhu.get_messages` | 歴史メッセージの取得（chat_id, chat_type, message_id?, before?, after?） | `Send.To(...).GetMessages(...)` |
| `yunhu.bot_info` | 公開 bot-info 照会（bot_id） | — |
| `yunhu.user_homepage` | 公開ユーザーのホームページ照会（user_id） | — |

```python
# プラットフォーム拡展示例
await yunhu.Api.call("yunhu.kick", group_id="123", user_id="456")
await yunhu.Api.call("yunhu.set_member_title", group_id="123", user_id="456", title="VIP")
result = await yunhu.Api.call("yunhu.get_messages", chat_id="123", chat_type="group", before=10)
```

> **タグと頭語**：Yunhu の「タグ」は OneBot12 グループメンバーの `title` と同等の意味を持ちます。`yunhu.set_member_title` は `yunhu.tag.relate` の元の意味の別名であり、内部では同一エンドポイントにマッピングされます。グループメッセージイベントで送信者の役割は `senderUserLevel` から標準の `role` フィールド（owner/admin/member）にマッピングされます。

## 送信メソッドの返り値

すべての送信メソッドは Task オブジェクトを返し、直接 await して送信結果を取得できる。返り値は ErisPulse アダプターの標準化された返り値規格に従う：

```python
{
    "status": "ok",           // 実行状態
    "retcode": 0,             // 返り値コード
    "data": {...},            // 返り値データ（self_info は bot_id を含む、上記「返り値構造の調整」参照）
    "message_id": "123456",   // メッセージID
    "message": "",            // エラーメッセージ
    "yunhu_raw": {...}        // 元の返り値データ
}
```

> **4.6.2 変更点**：元の返り値の非標準 `self` フィールドは `data.self_info` に移動しました。bot_id を取得するには `result["data"]["self_info"]["user_id"]` を使用してください。

## 特有イベントタイプ

プラットフォームが "yunhu" であることを検証した上で、このプラットフォームの機能を使用してください。

### 核心的な違い

1. 特有のイベントタイプ：
    - フォーム（フォームコマンドなど）：yunhu_form
    - 表情パック/ステッカーのメッセージセグメント：yunhu_expression
    - 記事メッセージセグメント：yunhu_post（post_id/post_title/post_content/post_content_type）
    - 音声・動画通話メッセージセグメント：yunhu_live（live_video/live_audio）
    - ボタンクリック：yunhu_button_click
    - A2UIボタンクリック：yunhu_a2ui_button
    - ロボット設定：yunhu_bot_setting
    - ショートカットメニュー：yunhu_shortcut_menu
    - 未認識のイベント：notice + `detail_type="yunhu.unrecognized_event"`（元のタイプは yunhu_raw_type に格納）
    - 未認識のメッセージタイプ：yunhu_content メッセージセグメント（元の content はそのまま保持）
2. 標準フィールドの拡張（4.3.0以降）：
    - メッセージイベントに標準の `role` フィールドが追加されました（雲湖の `senderUserLevel` から `owner`/`admin`/`member` にマッピング）
    - `user_avatar` フィールドが追加されました（送信者のアバターURL）
3. 拡張フィールド：
    - すべての特有フィールドは yunhu_ で始まります
    - 元のデータは yunhu_raw に保持されます
    - プライベートチャットでは self.user_id はロボットのIDを表します

### 特殊フィールドの例

```python
# フォームコマンド
{
  "type": "message",
  "detail_type": "private",
  "yunhu_command": {
    "name": "フォームコマンド名",
    "id": "コマンドID",
    "form": {
      "フィールドID1": {
        "id": "フィールドID1",
        "type": "input/textarea/select/radio/checkbox/switch",
        "label": "フィールドラベル",
        "value": "フィールド値"
      }
    }
  }
}

# ボタンクリックイベント
{
  "type": "notice",
  "detail_type": "yunhu_button_click",
  "user_id": "ボタンをクリックしたユーザーID",
  "user_nickname": "ユーザーのニックネーム",
  "message_id": "メッセージID",
  "yunhu_button": {
    "id": "ボタンID（プラットフォームが提供していない場合は空）",
    "value": "ボタン値",
    "msg_id": "メッセージID",
    "recv_id": "受信者ID",
    "recv_type": "受信者タイプ"
  }
}

# A2UIボタンイベント
{
  "type": "notice",
  "detail_type": "yunhu_a2ui_button",
  "user_id": "操作ユーザーID",
  "user_nickname": "ユーザーのニックネーム",
  "message_id": "メッセージID",
  "yunhu_a2ui": {
    "recv_id": "受信者ID",
    "recv_type": "受信者タイプ",
    "action_name": "操作名",
    "source_component_id": "ソースコンポーネントID",
    "form_context": {},
    "interaction_json": "インタラクションデータのJSON文字列"
  }
}

### ボタンクリックイベントの処理例

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    """雲湖の通知イベントを処理する

    すべての通知イベントを処理するために一般的な on_notice() デコレータを使用し、
    detail_type で異なるタイプの通知を区別します。
    event.reply() は自動的に雲湖プラットフォームを通じて返信されます。
    """

# ボタンクリックイベントかどうかを確認
    if event.get("detail_type") == "yunhu_button_click":
        user_id = event.get_user_id()
        user_nickname = event.get_user_nickname()
        button_value = event.get("yunhu_button", {}).get("value", "")

        print(f"ユーザー {user_nickname}({user_id}) がボタンをクリックしました: {button_value}")

# event.reply()を使用して返信（プラットフォームに応じて正しい送信方法を選択する）
        if button_value == "confirm":
            await event.reply("確認ボタンをクリックしました！")
        elif button_value == "cancel":
            await event.reply("操作がキャンセルされました")
        else:
            await event.reply(f"選択を受け付けました: {button_value}")

# ショートカットメニューイベントを処理
    elif event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get("yunhu_menu", {}).get("id", "")
        await event.reply(f"ショートカットメニューが起動しました: {menu_id}")

# ロボットの設定変更
    elif event.get("detail_type") == "yunhu_bot_setting":
        settings = event.get("yunhu_setting", {})
        await event.reply(f"設定が更新されました: {settings}")

# A2UIボタンイベントを処理
    elif event.get("detail_type") == "yunhu_a2ui_button":
        a2ui = event.get("yunhu_a2ui", {})
        action_name = a2ui.get("action_name", "")
        form_context = a2ui.get("form_context", {})
        await event.reply(f"A2UI操作: {action_name}, フォームデータ: {form_context}")
```

### チェーン呼び出しを使ってボタン付きメッセージを送信する

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

buttons = [
    [
        {"text": "確認", "actionType": 3, "value": "confirm"},
        {"text": "キャンセル", "actionType": 3, "value": "cancel"},
        {"text": "詳細を表示", "actionType": 1, "url": "http://example.com/detail"}
    ]
]

# グループにボタン付きメッセージを送信
await yunhu.Send.To("group", "123456").Buttons(buttons).Text("以下の操作を確認してください")

# ユーザーのプライベートチャットにボタン付きメッセージを送信
await yunhu.Send.To("user", "789").Buttons(buttons).Text("あなたの好みの設定を選択してください")
```

### A2UIメッセージの送信

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

# A2UIメッセージを送信
await yunhu.Send.To("user", user_id).A2UI("A2UIインタラクションカードの内容")
```

# ロボットの設定
{
  "type": "notice",
  "detail_type": "yunhu_bot_setting",
  "group_id": "グループID（空の場合あり）",
  "user_nickname": "ユーザーのニックネーム",
  "yunhu_setting": {
    "設定項目ID": {
      "id": "設定項目ID",
      "type": "input/radio/checkbox/select/switch",
      "value": "設定値"
    }
  }
}

# ショートカットメニュー
{
  "type": "notice",
  "detail_type": "yunhu_shortcut_menu",
  "user_id": "メニューを起動したユーザーID",
  "user_nickname": "ユーザーのニックネーム",
  "group_id": "グループID（プライベートチャットの場合）",
  "yunhu_menu": {
    "id": "メニューID",
    "type": "メニューのタイプ(整数)",
    "action": "メニューのアクション(整数)"
  }
}
```

## Event Mixin 拡張メソッド

アダプターは以下のプラットフォーム固有のメソッドを登録し、`platform == "yunhu"` の場合にのみ使用可能：

| メソッド | 戻り値の型 | 説明 |
|------|----------|------|
| `get_raw_event()` | `dict` | Yunhuの元のイベントデータを取得（`yunhu_raw`） |
| `get_sender_level()` | `str` | 送信者のYunhuの元のレベル（owner/administrator/member/unknown） |
| `get_sender_role()` | `str` | 送信者のOneBot12標準のrole（owner/admin/member） |
| `get_sender_title()` | `str` | 送信者の頭語（標準の`title`フィールドのアクセサ、予約） |
| `get_sender_avatar()` | `str` | 送信者のアバターURL |
| `get_command()` | `dict` | コマンドデータ（コマンドメッセージイベントのみ、`yunhu_command`） |
| `get_button_value()` | `str` | ボタンクリックイベントのvalue（`yunhu_button.value`） |
| `get_a2ui_action()` | `str` | A2UIボタンクリックイベントのactionName |
| `get_a2ui_form_context()` | `dict` | A2UIボタンクリックイベントのフォームコンテキスト |
| `get_menu_id()` | `str` | ショートカットメニューイベントのID（`yunhu_menu.id`） |
| `get_setting()` | `dict` | ロボット設定イベントの設定データ（`yunhu_setting`） |
| `is_command_message()` | `bool` | コマンドメッセージかどうか |
| `is_button_click()` | `bool` | ボタンクリックイベントかどうか |
| `is_a2ui_button()` | `bool` | A2UIボタンクリックイベントかどうか |

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    if event.get("platform") != "yunhu":
        return

    if event.is_button_click():
        value = event.get_button_value()
        await event.reply(f"ボタンをクリックしました: {value}")

    if event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get_menu_id()
```

## 拡張フィールドの説明

- すべての特有フィールドは `yunhu_` プレフィックスで始まり、標準フィールドとの衝突を避ける
- 元のデータは `yunhu_raw` フィールドに保持され、Yunhuプラットフォームの完全な元のデータにアクセス可能
- `self.user_id` はロボットのIDを表す（設定のbot_idから取得）
- 表形式のコマンドは `yunhu_command` フィールドを通じて構造化データを提供
- ボタンクリックイベントは `yunhu_button` フィールドを通じてボタンに関する情報を提供
- A2UIボタンクリックイベントは `yunhu_a2ui` フィールドを通じてA2UIインタラクションに関する情報を提供
- ロボットの設定変更は `yunhu_setting` フィールドを通じて設定項目のデータを提供
- ショートカットメニュー操作は `yunhu_menu` フィールドを通じてメニューに関する情報を提供
- 表情/ステッカー形式のメッセージは `yunhu_expression` メッセージセグメントを通じてステッカーのデータを提供（sticker_id、ステッカーのパックID、画像のサイズなど）

### 表情/ステッカー形式のメッセージセグメント (yunhu_expression)

ユーザーが表情/ステッカーを送信すると、メッセージセグメントのタイプは `yunhu_expression` となる：

```json
{
  "type": "yunhu_expression",
  "data": {
    "sticker_id": "35154",
    "sticker_pack_id": "1670",
    "expression_id": "0",
    "image_name": "sticker/fabb9077f2ba302402ea871cab3686ad7a3fc52c.gif",
    "width": 500,
    "height": 500
  }
}
```

| フィールド | タイプ | 説明 |
|------|------|------|
| `sticker_id` | string | ステッカーの唯一の識別子 |
| `sticker_pack_id` | string | ステッカーのパックID |
| `expression_id` | string | 表情のID |
| `image_name` | string | 表情の画像のファイルパス |
| `width` | int | 画像の幅（オプション） |
| `height` | int | 画像の高さ（オプション） |

使用例：
```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "yunhu":
        for segment in event.get("message", []):
            if segment.get("type") == "yunhu_expression":
                data = segment["data"]
                print(f"表情パックを受け取りました: sticker_id={data['sticker_id']}, パックID={data['sticker_pack_id']}")
```

---

## 多Bot設定

### 設定の説明

Yunhuアダプターは複数のYunhuロボットアカウントを同時に設定および実行できる。

```toml
# config.toml
[Yunhu_Adapter.accounts.bot1]
token = "your_bot1_token"  # ロボットtoken（必須）
mode = "ws"  # 受信モード（オプション、デフォルトは"ws"、"ws"または"webhook"可）
webhook_path = "/webhook/bot1"  # Webhookのパス（オプション、デフォルトは"/webhook"）
enabled = true  # 有効かどうか（オプション、デフォルトはtrue）

[Yunhu_Adapter.accounts.bot2]
token = "your_bot2_token"  # 第二のロボットのtoken
webhook_path = "/webhook/bot2"  # 独自のwebhookパス
enabled = true
```

**設定項目の説明：**
- `token`：Yunhuプラットフォームが提供するAPI token（必須）
- `mode`：受信モード（オプション、デフォルトは `"ws"`、"ws"または"webhook"可）
- `webhook_path`：Yunhuイベントを受け取るHTTPパス（オプション、デフォルトは"/webhook"、webhookモードのみ使用）
- `enabled`：このアカウントを有効にするかどうか（オプション、デフォルトはtrue）

**重要な注意点：**
1. YunhuプラットフォームのロボットIDは**実行時に自動検出**され、設定に指定する必要はない
2. webhookモードでは、各botに独立した`webhook_path`が必要で、独自のwebhookイベントを受け取れる
3. Yunhuプラットフォームでwebhookを設定する際、各botに該当するURLを設定する必要があります。例えば：
   - Bot1: `https://your-domain.com/webhook/bot1`
   - Bot2: `https://your-domain.com/webhook/bot2`

### Send DSLを使用してBotを指定

`Using()`メソッドを使用して、どのbotを使ってメッセージを送信するかを指定できる。このメソッドは2つのパラメータをサポートする：
- **アカウント名**：設定中のbot名（例: `bot1`, `bot2`）
- **bot_id**：設定中の `bot_id` 値

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# アカウント名を使ってメッセージを送信
await yunhu.Send.Using("bot1").To("user", "user123").Text("Hello from bot1!")

# bot_idを使ってメッセージを送信（自動的に対応するアカウントにマッチ）
await yunhu.Send.Using("30535459").To("group", "group456").Text("Hello from bot!")

# 指定しない場合は最初に有効なbotを使用
await yunhu.Send.To("user", "user123").Text("Hello from default bot!")
```

> **ヒント:** `bot_id` を使用する場合、システムは設定の中で一致するアカウントを自動的に検索します。これはイベントの返信時に特に便利で、`event["self"]["user_id"]` を使用して同じアカウントに返信することができます。

### イベント内のBot識別子

受信したイベントには、対応する`bot_id`情報が自動的に含まれます（4.6.2以降、内部アカウント名 `self.account_id` も注入）：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu":
        # 送信元のロボットIDを取得
        bot_id = event["self"]["user_id"]
        account_id = event["self"].get("account_id", "")  # 内部アカウント名（例: bot1）
        print(f"メッセージはBot: {bot_id}（アカウント: {account_id}）から来ました")

        # 4.6.2以降、event.reply()は受理アカウントに自動的にルーティングされるので、直接返信できます
        await event.reply("返信メッセージ")

        # まだ明示的にアカウントを指定して送信することもできます
        yunhu = adapter.get("yunhu")
        await yunhu.Send.Using(bot_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("返信メッセージ")
```

> **ヒント**: `call_api` は、`account_id`（標準名）と `_account_id`（旧名）の両方のアカウントフィールドをサポートしており、フレームワークの ApiDSL の `Using()` とイベントアカウントのバックアップ（`send_context`）は自動的に適応されます。

### ログ情報

アダプターはログに自動的に `bot_id` 情報を含め、デバッグや追跡に便利です。

```
[INFO] [yunhu] [bot:30535459] ユーザー user123 からのプライベートチャットメッセージを受け取りました
[INFO] [yunhu] [bot:12345678] メッセージ送信成功、message_id: abc123
```

### 管理インターフェース

```python
# すべてのアカウント情報を取得
bots = yunhu.bots

# アカウントの有効状態を確認
bot_status = {
    bot_name: bot_config.enabled
    for bot_name, bot_config in yunhu.bots.items()
}

# アカウントの有効/無効を動的に変更（アダプターの再起動が必要）
yunhu.bots["bot1"].enabled = False
```

### 旧設定の互換性

旧版の `[Yunhu_Adapter.bots.*]` 設定（bot_idフィールドを含む）は `accounts` 形式に自動的に移行されます（bot_idは実行時に自動検出され、設定の値は無視されます）。新しい形式への移行を推奨します。



### 云湖用户端适配

# 云湖用户平台特性文档

YunhuUserAdapter は、云湖用户账户协议に基づき構築されたアダプタです。ユーザーのメールアドレスアカウントを使用してログインし、WebSocket を介してイベントを受信し、一貫したイベント処理とメッセージ操作のインターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.7.0
- 管理者: wsu2059
- 最終更新日: 2026-12-13

## 基本情報

- プラットフォーム概要：云湖（Yunhu）は企業向けのリアルタイムコミュニケーションプラットフォームです。本アダプタは**ユーザーアカウント**（ロボットアカウントではなく）を使用して対話します。
- アダプタ名: YunhuUserAdapter
- 複数アカウント対応: アカウント名で識別可能な複数のユーザーアカウントを設定できます。
- チェーン修飾子対応: `.Reply()` などのチェーン修飾子メソッドをサポート。
- OneBot12互換: OneBot12形式のメッセージ送信をサポート。
- 通信方式: メールアドレスでログインし、token を取得し、WebSocket を使用してイベントを受信し、HTTP + Protobuf 協定でメッセージを送信。
- 会話タイプ: プライベートチャット（user）、グループチャット（group）、ロボット会話（chat_type=3、4.6.1から `private` にマッピング）をサポート。

## v4.7.0 プロトコルと契約のアップグレード

- **リクエストボディの yhchatAPI ドキュメントへの対応**：`friend/apply` → `{chatId, chatType, remark}`；`agree-apply`/`ignore-apply` → `{id, agree/ignore}`；`delete-friend` → `{chatId, chatType}`；`group/invite` はメンバーごとに逐次 `{chatId, chatType, groupId}`；`gag-member` → `gag`
- **友達申請の request_id**：合成イベントの `request_id` はプラットフォームの申請IDに変更（申請者の user_id による解析にも対応）、`Request.accept/reject` はエンドツーエンドで利用可能
- **WS ログインプラットフォーム**：値の正規化（`mac`→`macos`、`web`→`Web`、`fuchsia` を追加）
- **WS イベントの拡張**：`blocked_message`、`bot_board_message_dismiss`、`invite_apply`、`live_*`、`risk_warning`、`group_live_invite_add`、一般的なシグナリング（new/bye/offer/answer/candidate/leave/keepalive）
- **メッセージフィールド**：受信時の @（Content の `at` フィールド）、`post_image_url`、`video_duration`、`live_*`；送信応答に `sequence` / `live_join_token` を追加
- **標準アクション**：`get_user_info`、`get_friend_list`、`get_group_list`、`get_group_member_info`、`set_group_name`、`upload_file`、`get_file` を追加；`get_group_info` / `get_group_member_list` の返り値を正規化
- **エンドポイントの拡張**：メッセージの削除/転送/A2UIの送信/画像リスト/ダウンロード記録、グループタグの全機能、グループメッセージの種類制限/グループ情報を編集/ロボットの削除/グループ参加の承認/コマンド一覧/音声ルーム、会話の既読/並べ替え/削除、友達の迷惑防止/申請の削除、オンラインデバイス/オフラインデバイス/ログアウト/個人情報/友達の備考/ブロックの異議申し立て

## v5 ファンタム更新（4.2.0）

- **BaseConverter 継承**；**spawn_background タスクの所属**（WS 監視タスク）
- **ユーザーAPI全集**（yhchatAPI full.proto / v1 エンドポイント、protobuf over HTTP を使用）：
  - ユーザー：get_user / edit_nickname / edit_avatar
  - 友人：アドレスブック / 申請リスト / 申請 / 承認 / 無視 / 削除
  - グループ：グループ情報 / メンバー一覧 / 作成 / 解散 / 招待 / 除外 / 禁言 / ロボット一覧
  - 会話：会話一覧；メッセージ：一覧 / 撤回 / ボタン報告
- **フレームワークソフト依存**：ErisPulse>=2.7.1 の実行時検出と警告表示；起動時にバージョンログを出力

## 対応済みプラットフォーム機能一覧

### イベント受信（WebSocket、protobuf 編碼）

| WS cmd | イベント | 説明 |
|--------|------|------|
| `push_message` | `message` | プライベートチャット/グループチャット/Botセッションメッセージ（テキスト/HTML/Markdown/画像/動画/音声/ファイル/絵文字/フォーム/記事/ステッカー/ボタン/A2UI） |
| `blocked_message` | `notice` (`yunhu_user_blocked_message`) | 拒否/ブロックされたメッセージのプッシュ |
| `edit_message` | `notice` (`message_edit`) | メッセージ編集通知 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | スーパーファイル共有（公式 FileSend 構造） |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | ロボット公告看板（action=set） |
| `bot_board_message_dismiss` | `notice` (`yunhu_user_bot_board`) | ロボット看板の取り下げ（action=dismiss） |
| `invite_apply` | `notice` (`yunhu_user_invite_apply`) | 他人からの招待（ステータスのみ） |
| `live_*` | `notice` (`yunhu_user_live`) | 音声/ビデオ通話イベント |
| `risk_warning` | `notice` (`yunhu_user_risk_warning`) | リスク警告 |
| `group_live_invite_add` | `notice` (`yunhu_user_live_invite`) | グループ音声招待 |
| `new`/`bye`/`offer`/`answer`/`candidate`/`leave`/`keepalive` | `notice` (`yunhu_user_signal`) | 一般的なシグナリング |

### Api DSL メソッド対照表（YunhuHTTPClient → ユーザーAPI v1 エンドポイント）

| 分類 | Api メソッド | エンドポイント | 説明 |
|------|---------|------|------|
| アカウント | `get_self_info()` | `/user/info` | ログインユーザー情報（ニックネーム/アイコン/user_id） |
| ユーザー | `get_user(user_id)` | `/user/get-user` | ユーザー詳細情報 |
| ユーザー | `edit_nickname(nickname)` | `/user/edit-nickname` | 自分のニックネームを変更 |
| ユーザー | `edit_avatar(url)` | `/user/edit-avatar` | 自分のアイコンを変更 |
| フレンド | `get_friend_address_book(md5)` | `/friend/address-book-list` | 連絡先（カーソルによるページング） |
| フレンド | `get_friend_requests()` | `/friend/request-list` | フレンド/グループ参加申請リスト |
| フレンド | `get_friend_list()` | `/friend/address-book-list` | 標準アクション：フレンドリスト（chat_type=1） |
| フレンド | `friend_apply(user_id, desc, chat_type=1)` | `/friend/apply` | フレンド追加申請（chatId/chatType/備考） |
| フレンド | `friend_agree_apply(id)` / `friend_handle_apply(id, agree)` | `/friend/agree-apply` | 申請処理（申請IDで処理；user_id 解析も可能） |
| フレンド | `friend_ignore_apply(id)` / `friend_ignore_apply_by_id(id)` | `/friend/ignore-apply` | 申請を無視 |
| フレンド | `friend_delete(user_id, chat_type=1)` | `/friend/delete-friend` | フレンド/グループ/ロボットの削除 |
| フレンド | `friend_no_notify(chat_id, no_notify)` | `/friend/no-notify` | 会話の通知無効化 |
| フレンド | `friend_delete_request(id)` | `/friend/delete-request` | 申請記録の削除 |
| グループ | `get_group_info(group_id)` | `/group/info` | グループ情報（正規化された data） |
| グループ | `get_group_list()` | `/friend/address-book-list` | 標準アクション：グループリスト（chat_type=2） |
| グループ | `get_group_member_list(group_id, keywords)` | `/group/list-member` | グループメンバー一覧（正規化された data） |
| グループ | `get_group_member_info(group_id, user_id)` | `/group/list-member` | 標準アクション：特定メンバー情報 |
| グループ | `create_group(name, ...)` | `/group/create-group` | グループ作成 |
| グループ | `dismiss_group(group_id)` | `/group/dismiss-group` | グループ解散 |
| グループ | `edit_group(group_id, **fields)` | `/group/edit-group` | グループ情報を編集（上書き） |
| グループ | `set_group_name(group_id, name)` | `/group/edit-group` | 標準アクション：取得後、マージして書き込み |
| グループ | `group_invite(group_id, user_ids, chat_type=1)` | `/group/invite` | グループへの招待（個別に呼び出し） |
| グループ | `group_remove_member(group_id, user_id)` | `/group/remove-member` | グループからメンバーを削除 |
| グループ | `group_gag_member(group_id, user_id, 秒)` | `/group/gag-member` | グループメンバーのミュート（`gag` フィールド） |
| グループ | `group_remove_bot(group_id, bot_id)` | `/group/remove-bot` | グループ内のロボットを削除 |
| グループ | `group_agree_invite(id, agree)` | `/group/agree-invite` | グループ参加申請/ロボット参加の承認 |
| グループ | `group_msg_type_limit(group_id, types)` | `/group/msg-type-limit` | メッセージタイプ制限（数字 ID） |
| グループ | `get_group_instruction_list(group_id)` | `/group/instruction-list` | グループコマンドリスト |
| グループ | `get_group_live_room(group_id)` | `/group/live-room` | グループ音声ルーム |
| グループ | `get_group_bot_list(group_id)` | `/group/bot-list` | グループ内のロボットリスト |
| 会話 | `get_conversation_list(md5)` | `/conversation/list` | 会話リスト（カーソルによるページング） |
| 会話 | `dismiss_conversation(chat_id)` / `sort_conversation(user_id)` / `remove_conversation(chat_id)` | `/conversation/*` | 読み取り済み/並べ替え/削除 |
| メッセージ | `get_message_list(chat_id, chat_type, ...)` | `/msg/list-message` | メッセージリスト（ページングのバリエーションあり） |
| メッセージ | `delete_message(msg_id, chat_id, chat_type)` | `/msg/recall-msg` | メッセージの撤回（バッチ撤回も可能） |
| メッセージ | `msg_delete(chat_id, chat_type, msg_id)` | `/msg/delete` | メッセージの削除（長押し削除） |
| メッセージ | `msg_forward(msg_id, chat_type, targets)` | `/msg/msg-forward` | メッセージの転送 |
| メッセージ | `a2ui_form_report(...)` | `/msg/a2ui-form-report` | A2UI フォームの送信 |
| メッセージ | `get_pic_list(...)` | `/msg/pic-list-message-by-mid-seq` | メッセージリスト内の画像 |
| メッセージ | `file_download_record(msg_id, path)` | `/msg/file-download-record` | ファイルのダウンロード記録 |
| メッセージ | `button_report(...)` | `/msg/button-report` | ボタンクリックの報告 |
| グループタグ | `group_tag_list/create/edit/delete/relate/relate_cancel/members` | `/group-tag/*` | グループタグの全機能 |
| ユーザー | `get_online_devices()` / `device_offline(id)` / `logout(id)` | `/user/clients` など | オンラインデバイス/オフライン/ログアウト |
| ユーザー | `get_own_profile()` / `save_own_profile(**fields)` | `/user/get-user-data` など | プロフィール情報 |
| ユーザー | `save_user_remarks(...)` / `ban_appeal(...)` | `/user/save-user-remarks` など | フレンドの備考/ブロックの異議申し立て |
| ファイル | `upload_file(*, type, name, ...)` / `get_file(file_id)` | `/misc/qiniu-*` など | 標準的なファイル操作（七牛にアップロード；ダウンロードはURLのみ） |
| 一般操作 | `get_status` / `get_version` / `get_supported_actions` | - | 実行状態/バージョン/サポートされる操作 |

### 標準アクション（OneBot12）

対応済み：`get_self_info` / `get_user_info` / `get_friend_list` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `set_group_name` / `delete_message`（chat_id + chat_type 必須）/ `upload_file` / `get_file` / `get_status` / `get_version` / `get_supported_actions`；`send_message` は Send DSL を経由。

### 未対応（必要に応じて拡張）

- ユーザー：認証コードログイン、バッジ、金豆記録、電話番号/メールアドレスの登録、通知設定、アカウント削除、おすすめ/検索/共有
- グループ：分類/おすすめ、自分のグループニックネーム/グループパスワードの編集、グループ参加の自動承認、グループファイル制限、グループイベント SSE（フレームワーク HTTP クライアントはバッファ読み取りのみ、ストリーム監視は提供しない）
- 会話：ピン留め（sticky）インターフェース、グループ WebDAV マウントの追加/削除
- メッセージ：グループ音声/ライブの詳細（live add/close/hang_up）、記事（community）全機能
- クライアント内部：coin/vip/captcha/check/mount-setting/report など

> 拡張方法：`YunhuHTTPClient` に既存のパターンに従ってメソッドを追加（`_proto_request` / `_json_request` は一般的なラッパー）、`Api` クラスで公開する。エンドポイントとメッセージ定義は `yhchatAPI/src/api/v1/*.md` と `yhchatAPI/src/full.proto` を参照。

### ユーザーAPIの例

```python
from ErisPulse import sdk
yunhu_user = sdk.adapter.get("yunhu_user")

result = await yunhu_user.Api.get_self_info()
result = await yunhu_user.Api.get_friend_requests()          # フレンド申請リスト
await yunhu_user.Api.friend_agree_apply(user_id)             # フレンド申請の承認
result = await yunhu_user.Api.get_group_member_list(group_id)
result = await yunhu_user.Api.get_conversation_list()        # 会話リスト
await yunhu_user.Api.delete_message(msg_id, chat_id, chat_type)  # メッセージの撤回
```

## 友達申請処理（4.6.0 追加）

雲湖ユーザーサイドの WebSocket は **友達申請イベントをプッシュしません**。アダプタはデフォルトで、リクエストリストをポーリングして取得し、標準のリクエストイベントを合成します（[リクエスト操作規格](../standards/request-action-spec.md)に準拠）：

- **アカウント設定**：`poll_friend_requests = true`（デフォルトで有効）、`poll_interval = 60`（ポーリング間隔（秒）、最小 5 秒）；`false` に設定するとポーリングを無効にできます
- **ポーリングロジック**：`/friend/request-list` を間隔ごとに取得し、**新規申請**を差分で検出し、標準の request イベントを合成します：
  - `type="request"`、`detail_type="friend"`
  - `request_id` = **プラットフォームの申請 ID**（申請者 user_id による解析にも対応）
  - `user_id` = 申請者の user_id；`user_nickname` / `comment` は申請資料から取得、元の項目は `yunhu_user_raw` に保持されます
- **イベントの重複除去**：既に処理済みの申請は、イベントとして重複して出力されません

### モジュール側の承認（イベント方式）

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "yunhu_user":
        return

    applicant = event.get("user_id")
    nickname = event.get("user_nickname", "")
    comment = event.get("comment", "")
    print(f"友達申請: {nickname}({applicant}) 附言: {comment}")

    # 友達申請を承認（accept = 友達を承認）
    await event.approve()
    # または申請を無視（reject = 無視）
    # await event.reject()
```

### アダプタを直接呼び出す（Request DSL）

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# request_id は申請者の user_id です
await yunhu_user.Request("申請者の user_id").accept()   # accept = 友達を承認
await yunhu_user.Request("申請者の user_id").reject()   # reject = 申請を無視

# 複数アカウントの場合：アカウントを指定して承認
await yunhu_user.Request("申請者の user_id").Using("default").accept()
```

> `accept()` は内部で `/friend/agree-apply` を呼び出し、`reject()` は `/friend/ignore-apply` を呼び出します。両方とも標準のレスポンス（`status` / `retcode` / `message` / `yunhu_user_raw`）を返します。

## 標準化の一致（4.6.1）

レスポンス構造とエラーコードは[APIレスポンス規格](../standards/api-response.md)に従います。

### 標準レスポンス

Api DSL 20のメソッドはすべて、`status` / `retcode` / `data` / `message_id` / `message` の標準レスポンスを返します。プラットフォームの元のデータは `data` と `yunhu_user_raw` に含まれます。`get_self_info` の元のデータはレスポンスの最上位に移動されます。

### エラーコード規格

| retcode | 含義 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 網絡エラー | HTTP/WS接続エラー |
| 34100 | プラットフォーム失敗 | 云湖ユーザー端末が失敗した；元のレスポンスは `yunhu_user_raw` に保持されます |
| 10002 | 不支持 | プラットフォームが対応する標準アクションをサポートしていません |
| 10003 | パラメータエラー | request_id、利用可能なアカウントが不足しています |

### イベントフィールド修正

- **`chat_type=3`（ロボット会話）は `private` にマッピング**（元の `"bot"` は非標準受信タイプ；元の chat_type は `yunhu_user_raw` に保持されます）
- **`edit_message` イベントの id に `edit:` プレフィックスを追加**：create イベントと同じ id で下流の重複除去処理に飲み込まれないようにします
- **`message_id` は常に存在します**：存在しない場合は空文字列で補填します
- **イベント `time` はメッセージ自身のタイムスタンプを使用**（秒単位）、アダプタ処理時刻を一律に使用しません

### アカウントと複数アカウント

- `call_api` は `account_id`（標準名）/ `_account_id`（旧名）の両方のアカウントフィールドをサポートし、フレームワーク ApiDSL（`Api.Using(...)`）は自動的に適応します
- `Send` は `send_context`（イベントアカウントのバックアップ）を読み取ります：イベントコンテキストから `Send` を呼び出す場合、デフォルトで元のアカウントにフォールバックします
- イベントの返信は `event.reply()` を直接使用することを推奨し、受理アカウントに自動ルーティングされます

---

## 対応するメッセージ送信タイプ

すべての送信メソッドはチェーン式構文で実現されます。例えば：
```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

await yunhu_user.Send.To("user", user_id).Text("Hello World!")
```

対応する送信タイプは以下の通りです：
- `.Text(text: str, buttons: Optional[List] = None)`：テキストメッセージを送信します。
- `.Html(html: str, buttons: Optional[List] = None)`：HTML形式のメッセージを送信します。
- `.Markdown(markdown: str, buttons: Optional[List] = None)`：Markdown形式のメッセージを送信します。
- `.MergeForward(nodes, title="合併チャット記録")`：合併転送メッセージを送信します（`<details>`折りたたみHTMLカードとしてレンダリングされ、msg_type=8 HTMLチャネルで送信されます）。
- `.Image(file: Union[str, bytes], buttons: Optional[List] = None)`：画像メッセージを送信します。URL、ローカルパス、またはバイナリデータをサポートします。
- `.Video(file: Union[str, bytes], buttons: Optional[List] = None)`：動画メッセージを送信します。URL、ローカルパス、またはバイナリデータをサポートします。
- `.Audio(file: Union[str, bytes], buttons: Optional[List] = None)`：音声メッセージを送信します。URL、ローカルパス、またはバイナリデータをサポートし、自動的に音声長を検出します。
- `.Voice(file: Union[str, bytes], buttons: Optional[List] = None)`：`.Audio()`の別名です。
- `.File(file: Union[str, bytes], file_name: Optional[str] = None, buttons: Optional[List] = None)`：ファイルメッセージを送信します。URL、ローカルパス、またはバイナリデータをサポートします。
- `.Face(file: Union[str, bytes], buttons: Optional[List] = None)`：絵文字/ステッカーメッセージを送信します。ステッカーID、ステッカーURL、またはバイナリ画像データをサポートします。
- `.A2ui(a2ui_data: Union[str, Dict, List], buttons: Optional[List] = None)`：A2UIメッセージを送信します（msg_type=14）。A2UI JSONデータはtextフィールドに埋め込まれて送信されます。
- `.Edit(msg_id: str, text: str, content_type: str = "text")`：既存のメッセージを編集します。
- `.Recall(msg_id: str)`：メッセージを撤回します。
- `.Raw_ob12(message: Union[List, Dict])`：OneBot12形式のメッセージを送信します。

### メディアファイル処理

すべてのメディアタイプ（画像、動画、音声、ファイル）は以下の入力方式をサポートします：
- **URL**：`"https://example.com/image.jpg"` — 自動的にダウンロードしてアップロードします
- **ローカルパス**：`"/path/to/file.jpg"` — 自動的に読み取ってアップロードします
- **バイナリデータ**：`open("file.jpg", "rb").read()` — 直接アップロードします

メディアファイルは自動的に七牛云ストレージにアップロードされ、以下の特徴を備えています：
- 自動的に `filetype` ライブラリを使用してファイルタイプとMIMEを検出します
- 自動的にファイルサイズを計算します
- 音声ファイルはMP3、MP4/M4A形式を自動的に検出します

### ボタンパラメータの説明

`buttons` パラメータは、ボタンのレイアウトと機能を示すネストされたリストです。各ボタンオブジェクトには以下のフィールドがあります：

| フィールド         | タイプ   | 必須 | 説明                                                                 |
|--------------------|----------|------|----------------------------------------------------------------------|
| `text`             | string   | はい | ボタンのテキスト                                                     |
| `actionType`       | int      | はい | アクションタイプ：<br>`1`: URLに移動<br>`2`: コピー<br>`3`: クリック報告 |
| `url`              | string   | いいえ | `actionType=1` の場合、移動先のURLを使用します                         |
| `value`            | string   | いいえ | `actionType=2` の場合、この値がクリップボードにコピーされます<br>`actionType=3` の場合、この値がサブスクライバーに送信されます |

例：
```python
buttons = [
    [
        {"text": "コピー", "actionType": 2, "value": "xxxx"},
        {"text": "クリックして移動", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "イベントを報告", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu_user.Send.To("user", user_id).Buttons(buttons).Text("ボタン付きメッセージ")
```

### チェーン修飾子メソッド（組み合わせて使用可能）

チェーン修飾子メソッドは `self` を返し、チェーン呼び出しをサポートします。最終的な送信メソッドの前に呼び出す必要があります：

- `.Reply(message_id: str)`：指定されたメッセージに返信します。
- `.At(user_id: str)`：指定されたユーザーを@します（テキスト形式 @user_id）。
- `.AtAll()`：全員を@します（偽@全員、@all テキストを送信します）。
- `.Buttons(buttons: List)`：ボタンを追加します。

> **注意：** ユーザーアカウントは特別なため、管理者でなくても全員を@できますが、`AtAll()` は@全員のテキストを送信するだけです。

### チェーン呼び出しの例

```python
# 基本的な送信
await yunhu_user.Send.To("user", user_id).Text("Hello")

# メッセージへの返信
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Text("返信メッセージ")

# 返信 + ボタン
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("返信とボタン付きメッセージ")

# 指定アカウント + 返信 + ボタン
await yunhu_user.Send.Using("default").To("group", group_id).Reply(msg_id).Buttons(buttons).Text("完全なチェーン呼び出し")
```

### OneBot12メッセージのサポート

アダプタはOneBot12形式のメッセージを送信することをサポートし、クロスプラットフォームのメッセージ互換性を確保します：

- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12形式のメッセージを送信します。

```python
# OneBot12形式のメッセージを送信
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu_user.Send.To("user", user_id).Raw_ob12(ob12_msg)

# チェーン修飾子と組み合わせて使用
ob12_msg = [{"type": "text", "data": {"text": "返信メッセージ"}}]
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

Raw_ob12 は混合メッセージセグメントを自動的にグループ処理します：
- `text`、`mention` タイプは1グループに結合されます
- `image`、`video`、`audio`、`file`、`face`、`markdown`、`html`、`a2ui` などのタイプはそれぞれ独立したグループになります
- `reply` タイプは任意のグループに追加できます

## 送信メソッドの戻り値

すべての送信メソッドは Task オブジェクトを返し、await で送信結果を取得できます。返り値は ErisPulse アダプタの標準化された返り値規格に従います：

```python
{
    "status": "ok",           // 実行状態
    "retcode": 0,             // 返り値コード
    "data": {...},            // 返り値データ
    "message_id": "123456",   // メッセージID
    "message": "",            // エラーメッセージ
    "yunhu_user_raw": {...}   // 元の返り値データ
}
```

## 特有のイベントタイプ

`platform == "yunhu_user"` の検証が必要です。

### 核心的な違い

1. 特有のイベントタイプ：
    - スーパーファイル共有: `yunhu_user_file_send`
    - ロボット公告ボード: `yunhu_user_bot_board`
    - メッセージ編集通知: `message_edit`
    - メッセージ削除通知: `message_delete`（撤回）
2. 特有のメッセージセグメントタイプ：
    - フォームメッセージセグメント: `yunhu_user_form`
    - 記事メッセージセグメント: `yunhu_user_post`
    - ステッカーメッセージセグメント: `yunhu_user_sticker`
    - ボタンメッセージセグメント: `yunhu_user_button`
    - A2UI メッセージセグメント: `a2ui`
3. 拡張フィールド：
    - すべての特有フィールドは `yunhu_user_` プレフィックスで識別されます
    - 元のデータは `yunhu_user_raw` フィールドに保持されます
    - 元のイベントタイプは `yunhu_user_raw_type` フィールドに記録されます
    - プライベートチャットでは `self.user_id` は現在のログインユーザーIDを示します

### 対応する元のイベントタイプ

| 元のイベントタイプ | OneBot12 タイプ | 説明 |
|------------------|----------------|------|
| `push_message`   | `message`      | メッセージのプッシュ（プライベートチャット、グループチャット、Bot 会話） |
| `edit_message`   | `notice` (`message_edit`) | メッセージ編集イベント |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | スーパーファイル共有イベント |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | ロボット公告ボードイベント |

> 他のイベントタイプ（`heartbeat_ack`、`draft_input`、`stream_message` など）は無視されます。

### OneBot12 がサポートする detail_type

| OneBot12 detail_type | 云湖 chat_type | 説明 |
|---------------------|---------------|------|
| `private`           | 1             | プライベートメッセージ |
| `group`             | 2             | グループメッセージ |
| `private`           | 3             | ロボット会話（4.6.1から `private` にマッピング、元の `"bot"` は非標準；元の chat_type は `yunhu_user_raw` に保持されます） |

### メッセージイベントの例

```python
{
    "id": "event_id",
    "time": 1234567890,
    "type": "message",
    "detail_type": "group",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message": [
        {"type": "text", "data": {"text": "メッセージ内容"}}
    ],
    "alt_message": "メッセージ内容",
    "user_id": "sender_user_id",
    "user_nickname": "送信者ニックネーム",
    "group_id": "group_id",
    "message_id": "msg_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "push_message"
}
```

### メッセージ編集通知の例

```python
{
    "type": "notice",
    "detail_type": "message_edit",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message_id": "msg_id",
    "user_id": "sender_user_id",
    "user_nickname": "送信者ニックネーム",
    "edit_time": 1234567890,
    "group_id": "group_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "edit_message"
}
```

### スーパーファイル共有イベントの例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_file_send",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "user_id": "send_user_id",
    "user_nickname": "",
    "yunhu_user_file_send": {
        "send_user_id": "送信者ID",
        "user_id": "受信ユーザーID",
        "send_type": "送信タイプ",
        "data": "ファイルデータ"
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "file_send_message"
}
```

### ロボット公告ボードイベントの例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_bot_board",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "bot_id": "bot_id",
    "bot_name": "ロボット名",
    "yunhu_user_bot_board": {
        "bot_id": "bot_id",
        "chat_id": "chat_id",
        "chat_type": 1,
        "content": "公告内容",
        "content_type": 1,
        "last_update_time": 1234567890
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "bot_board_message"
}
```

### イベント処理の例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_yunhu_user_message(event):
    """云湖用户消息处理"""
    if event.get("platform") != "yunhu_user":
        return
    
    user_id = event.get("user_id", "")
    user_nickname = event.get("user_nickname", "")
    alt_message = event.get("alt_message", "")
    
    print(f"用户 {user_nickname}({user_id}): {alt_message}")
    
    # 检查消息段中的特有类型
    for segment in event.get("message", []):
        seg_type = segment.get("type", "")
        
        if seg_type == "yunhu_user_form":
            form_data = segment["data"]["form"]
            print(f"收到表单消息: {form_data}")
        
        elif seg_type == "yunhu_user_post":
            post_data = segment["data"]
            print(f"收到文章消息: {post_data.get('post_title', '')}")
        
        elif seg_type == "yunhu_user_sticker":
            sticker_url = segment["data"]["file_id"]
            print(f"收到贴纸消息: {sticker_url}")
        
        elif seg_type == "yunhu_user_button":
            buttons = segment["data"]["buttons"]
            print(f"消息包含按钮: {buttons}")
        
        elif seg_type == "a2ui":
            a2ui_data = segment["data"]["a2ui"]
            print(f"收到A2UI消息: {a2ui_data}")
    
    # 使用 event.reply() 自动回复
    await event.reply(f"Echo: {alt_message}")

@notice.on_notice()
async def handle_yunhu_user_notice(event):
    """云湖用户通知事件处理"""
    if event.get("platform") != "yunhu_user":
        return
    
    detail_type = event.get("detail_type", "")
    
    if detail_type == "message_edit":
        message_id = event.get("message_id", "")
        user_nickname = event.get("user_nickname", "")
        edit_time = event.get("edit_time", 0)
        print(f"用户 {user_nickname} 编辑了消息 {message_id}")
    
    elif detail_type == "yunhu_user_file_send":
        file_data = event.get("yunhu_user_file_send", {})
        print(f"收到超级文件分享: {file_data}")
    
    elif detail_type == "yunhu_user_bot_board":
        board_data = event.get("yunhu_user_bot_board", {})
        bot_name = event.get("bot_name", "")
        print(f"机器人 {bot_name} 发布了公告: {board_data.get('content', '')}")
```

## 拡張フィールドの説明

- すべての特有フィールドは `yunhu_user_` プレフィックスで識別し、標準フィールドとの衝突を避ける
- 元のデータは `yunhu_user_raw` フィールドに保持し、云湖プラットフォームの完全な元のデータにアクセスできる
- 元のイベントタイプは `yunhu_user_raw_type` フィールドに記録する（例: `push_message`、`edit_message` など）
- `self.user_id` は現在のログインユーザーIDを示す（ログイン応答から取得）
- スーパーファイル共有は `yunhu_user_file_send` フィールドでファイル共有データを提供
- ロボット公告ボードは `yunhu_user_bot_board` フィールドで公告データを提供

### 特有メッセージセグメントタイプ

#### 表形式メッセージセグメント (yunhu_user_form)

content_type が 5 の場合、メッセージセグメントタイプは `yunhu_user_form` です：

```json
{
    "type": "yunhu_user_form",
    "data": {
        "form": "表单数据"
    }
}
```

#### 記事形式メッセージセグメント (yunhu_user_post)

content_type が 6 の場合、メッセージセグメントタイプは `yunhu_user_post` です：

```json
{
    "type": "yunhu_user_post",
    "data": {
        "post_id": "文章ID",
        "post_title": "文章标题",
        "post_content": "文章内容"
    }
}
```

| フィールド | タイプ | 説明 |
|----------|--------|------|
| `post_id` | string | 文章唯一标识 |
| `post_title` | string | 文章标题 |
| `post_content` | string | 文章内容 |

#### ステッカー形式メッセージセグメント (yunhu_user_sticker)

content_type が 7 の場合、メッセージセグメントタイプは `yunhu_user_sticker` です：

```json
{
    "type": "yunhu_user_sticker",
    "data": {
        "file_id": "贴纸图片URL"
    }
}
```

| フィールド | タイプ | 説明 |
|----------|--------|------|
| `file_id` | string | 贴纸图片URL |

#### ボタン形式メッセージセグメント (yunhu_user_button)

メッセージにボタンが含まれる場合、`yunhu_user_button` メッセージセグメントが追加されます：

```json
{
    "type": "yunhu_user_button",
    "data": {
        "buttons": [[{"text": "按钮文字", "actionType": 3, "value": "值"}]]
    }
}
```

#### A2UI 形式メッセージセグメント (a2ui)

content_type が 14 の場合、メッセージセグメントタイプは `a2ui` です：

```json
{
    "type": "a2ui",
    "data": {
        "a2ui": "A2UI JSON数据"
    }
}
```

---

## 複数アカウントの設定

### 設定の説明

YunhuUserAdapter は複数のユーザーアカウントを同時に設定・実行できます。

```toml
# config.toml
[YunhuUserAdapter]
ws_reconnect_interval = 30  # WebSocket再接続間隔（秒）
ws_timeout = 70             # WebSocketタイムアウト時間（秒）

[YunhuUserAdapter.accounts.default]
email = "user1@example.com"  # ユーザーのメールアドレス（必須）
password = "password1"       # ユーザーのパスワード（必須）
platform = "windows"         # ログインプラットフォーム（オプション、デフォルトはwindows）
device_id = ""               # デバイスID（オプション、未設定時は自動生成）
poll_friend_requests = true  # 友人申請のポーリング（オプション、デフォルトはtrue）
poll_interval = 60           # 友人申請ポーリング間隔（秒、オプション、デフォルトは60、最小5）
enabled = true               # 有効にするかどうか（オプション、デフォルトはtrue）

[YunhuUserAdapter.accounts.account2]
email = "user2@example.com"
password = "password2"
platform = "android"
device_id = "fixed_device_id_2"
enabled = true
```

**設定項目の説明：**
- `email`：ユーザーのメールアドレス（必須）、云湖プラットフォームにログインするため
- `password`：ユーザーのパスワード（必須）
- `platform`：ログインプラットフォームの識別子（オプション、デフォルトは `windows`）、選択肢：`windows`、`macos`、`linux`、`ios`、`android`
- `device_id`：デバイドID（オプション、未設定時は自動生成）、セッションの一貫性を保つために固定値を設定することを推奨
- `poll_friend_requests`：友人申請のポーリングを行うかどうか（オプション、デフォルトは `true`；「友人申請処理」参照）
- `poll_interval`：友人申請ポーリング間隔（秒、オプション、デフォルトは60、最小5）
- `enabled`：アカウントを有効にするかどうか（オプション、デフォルトは `true`）

**アダプタレベルの設定：**
- `ws_reconnect_interval`：WebSocketの再接続間隔（秒、デフォルトは30）
- `ws_timeout`：WebSocketのタイムアウト時間（秒、デフォルトは70）

**重要な注意点：**
1. アダプタはメールアドレスでログインし、token を取得し、WebSocket を使用してイベントを受信します
2. WebSocket接続が切断された場合、最大3回まで自動的に再接続します
3. 各アカウントに固定の `device_id` を設定することを推奨します。これによりセッションの一貫性が保たれます
4. デフォルトのアカウント（デフォルトのメールアドレスとパスワード）は自動的にスキップされます

### Using() メソッドでアカウントを指定して Send DSL を使用する

`Using()` メソッドを使用して、どのアカウントを使ってメッセージを送信するかを指定できます。このメソッドは2種類のパラメータを受け付けます：
- **アカウント名**：設定ファイル中のアカウント名（例：`default`、`account2`）
- **user_id**：ログイン後に取得されるユーザーID

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# アカウント名を使ってメッセージを送信
await yunhu_user.Send.Using("default").To("user", "user123").Text("Hello from account1!")

# user_idを使ってメッセージを送信（対応するアカウントを自動的に検索）
await yunhu_user.Send.Using("user_id_here").To("group", "group456").Text("Hello from user!")

# 指定しない場合は最初に有効なアカウントが使用されます
await yunhu_user.Send.To("user", "user123").Text("Hello from default account!")
```

> **注意：** `user_id` を使用する場合、システムは設定ファイルに一致するアカウントを自動的に検索します。これはイベント返信時に特に便利です。`event["self"]["user_id"]` を使用して同じアカウントで返信できます。

### イベント内のアカウント識別子

受信したイベントには自動的に対応するユーザーID情報が含まれます：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu_user":
        # 現在のログインユーザーIDを取得
        my_user_id = event["self"]["user_id"]
        print(f"メッセージはアカウント: {my_user_id} から来ています")
        
        # 同じアカウントで返信メッセージを送信
        yunhu_user = adapter.get("yunhu_user")
        await yunhu_user.Send.Using(my_user_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("返信メッセージ")
```

### ログ情報

アダプタはログに自動的にアカウント情報を含め、デバッグや追跡に便利です：

```
[INFO] 账户 default (user1@example.com) 登录成功，用户ID: 12345678
[INFO] 账户 default WebSocket 监听任务已启动
[INFO] 账户 account2 (user2@example.com) 登录成功，用户ID: 87654321
```

### 管理インターフェース

```python
# すべてのアカウント情報を取得
accounts = yunhu_user.accounts
# 戻り値形式: {"default": {"name": "default", "email": "...", "token": "...", "user_id": "...", ...}, ...}

# アカウントが有効かどうかを確認
for account_name, account_config in yunhu_user._account_configs.items():
    print(f"{account_name}: enabled={account_config.enabled}")

# アカウント名からHTTPクライアントを取得
http_client = yunhu_user._get_http_client("default")

# user_idからアカウントを検索
account_name = yunhu_user._get_account_by_user_id("12345678")
```

## API 呼び出し

アダプタは `call_api` メソッドを提供し、プラットフォームAPIを直接呼び出すことができます：

```python
# メッセージ送信
result = await yunhu_user.call_api("/send", 
    target_type="group", 
    target_id="group_id",
    account_id="default",
    message={"text": "Hello", "msg_type": 1}
)

# メッセージ編集
result = await yunhu_user.call_api("/edit",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id",
    text="新内容",
    content_type="text"
)

# メッセージ撤回
result = await yunhu_user.call_api("/recall",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id"
)

# メッセージ一括撤回
result = await yunhu_user.call_api("/recall_batch",
    target_type="group",
    target_id="group_id",
    msg_id_list=["msg_id_1", "msg_id_2"]
)

# メッセージ一覧取得
result = await yunhu_user.call_api("/list",
    chat_id="group_id",
    chat_type=2,
    msg_count=10,
    msg_id=""
)

# メッセージ編集記録取得
result = await yunhu_user.call_api("/list_edit_record",
    msg_id="msg_id",
    size=10,
    page=1
)

# ボタンイベント報告
result = await yunhu_user.call_api("/button_report",
    chat_id="group_id",
    chat_type=2,
    msg_id="msg_id",
    user_id="user_id",
    button_value="button_value"
)
```

**サポートされるAPIエンドポイント：**

| エンドポイント | 説明 |
|----------------|------|
| `/send`        | メッセージ送信 |
| `/edit`        | メッセージ編集 |
| `/recall`      | メッセージ撤回 |
| `/recall_batch`| メッセージ一括撤回 |
| `/list`        | メッセージ一覧取得 |
| `/list_by_seq` | シーケンスによるメッセージ取得 |
| `/list_by_mid_seq` | メッセージIDとシーケンスによるメッセージ取得 |
| `/list_edit_record` | メッセージ編集記録取得 |
| `/button_report` | ボタンイベント報告 |



### Oopz 适配

# Oopz プラットフォームの特徴ドキュメント

## ドキュメント情報

| 項目 | 内容 |
|---|---|
| モジュールバージョン | 0.1.0 |
| プラットフォーム識別子 | `oopz` |
| メンテナ | ErisPulse チーム |
| 最終更新日 | 2026-11-13 |

> [!IMPORTANT]
> 本プロジェクトは Oopz とは一切の関係がありません（公式の認可を受けていない、公式の提携でもなく、公式によるサポートも提供していません）。Oopz には公式のロボットプラットフォームが存在せず、本アダプターはコミュニティによる逆解析されたプロトコルに基づき**ユーザーのアカウントとして**接続されています。そのため、いつでも接続が失効する可能性があります。そのため、サブアカウントを使用することを推奨します。詳細は README の声明とリスクに関する注意事項を参照してください。

## 基本情報

- アダプタークラス: `OopzAdapter`（エントリーポイント `oopz`）
- 接続方法: WebSocket（`wss://ws.oopz.cn`）+ REST ゲートウェイ（`https://gateway.oopz.cn`）、RSA署名リクエストヘッダー + JWT
- 認証情報: 「アカウント/パスワードのどちらか」——`password`（電話番号+パスワード+クライアントの秘密鍵、自動ログイン継続、**推奨**）または `token`（uid/JWT/device_id/秘密鍵の4つ揃い、パスワードログインがリスク管理対象の際の代替、JWTの有効期限切れ時は手動で再抽出が必要）
- マルチアカウント: サポート（`[Oopz_Adapter.accounts.<name>]`）、イベント `self.account_id` で送信元を識別
- フレームワークのソフトな依存: ErisPulse ≥ 2.7.1

## 会話モデル

| ErisPulse 目標 | Oopz 概念 | 説明 |
|---|---|---|
| `Send.To("group", <チャンネルID>)` | チャンネル（channel） | ドメインはアダプターが「channel→area キャッシュ + 加入ドメインスキャン」を経て自動的に解析します |
| `Send.To("user", <相手UID>)` | プライベートチャットセッション | 自動的に `PATCH /client/v1/chat/v1/to` を実行してセッションを開始し、sessionId をキャッシュします |
| `guild_id` フィールド / guild の意味 | ドメイン（area） | ドメインレベルの操作は `get_guild_*` と `oopz.*` 管理拡張を経由します |

## 標準化の整列（0.1.0）

### エラーコードの規格

| retcode | 含意 |
|---|---|
| 0 | 成功 |
| 10002 | 対応されていないアクション/メッセージセグメントの降格（音声、動画、ファイル送信、upload_file、keyboard など） |
| 10003 | パラメータの欠落/不正（例：チャンネルが所属するドメインを特定できない） |
| 33001 | ネットワーク異常/リクエスト制限（429の場合は Retry-After を尊重し、1回リトライ） |
| 34100 | プラットフォームが失敗を返した（元の応答は `oopz_raw` に格納） |
| 34005 | アカウントが解析されていない（設定されていないか、セッションが確立されていない） |

### 応答構造

すべての応答は `status / retcode / data / message_id / message / oopz_raw` を含む。送信応答の `message_id` は、プラットフォームが返した `messageId` から取得する。`data.self_info.user_id` は `get_self_info` で戻り値として戻される。

### イベントフィールドの完全性

- すべてのイベントは `id / time / type / detail_type / sub_type / platform / self` を必須とし、`oopz_raw` と `oopz_raw_type` は常に存在する。
- メッセージイベントの最上位には `message_id` を必ず含む。タイムスタンプのマイクロ秒文字列は統一的に秒に変換する。
- イベントの `id` はアカウントドメインで重複を排除する（`<アカウント>:<タイプ>:<プラットフォームID>`）。
- 未知のイベントは `type="unknown"` + `warning` に変換され、静かに破棄されない。
- プロトコル内部フレーム（ハンドシェイク/認証/ハートビート/サブスクリプション）はプラットフォームイベントを生成しない。

### 降格の意味

- `voice/audio/video/file` 送信セグメント → `retcode=10002`（プラットフォームがサポートしているのは画像のアップロードのみ）、例外をスローしない。
- `guild` 送信先 → `retcode=10003`（チャンネルを指定してください）。
- token モードの JWT が無効 → `retcode=34100` で認証情報の更新を促す。password モードでは、自動的に再ログイン後、1回リトライする。

## 支援されるメッセージ送信タイプ

| 方法 | プラットフォーム実装 |
|---|---|
| `Text` | テキスト（text/content 両方書き込み） |
| `Image` | COS 署名票アップロード（画像のみ）、テキストプレースホルダ `![IMAGEw{w}h{h}]({fileKey})` + attachments |
| `At / AtAll / Reply` | `mentionList` / `isMentionAll` / `referenceMessageId` |
| `Important()` 修飾子 | `styleTags=["IMPORTANT"]` 公告スタイル |
| `Recall(messageId)` | `recallGim`（チャンネル）/ `recallIm`（プライベートメッセージ、自分発信のみ撤回可能） |
| `Raw_ob12` | OneBot12 段 → プラットフォーム payload（text/mention/mention_all/reply/image；その他の段は降格 10002） |
| Voice/Video/File/Keyboard | 非対応 → 10002 |

## 標準 API 動作（ApiDSL）

### 対応している標準動作

`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`（チャンネルと所属ドメインの統合情報）、`get_group_list`（参加しているドメインのチャンネルの平準化されたリスト）、`get_guild_info`、`get_guild_list`、`get_channel_list`、`get_guild_members`、`delete_message`（`channel_id` または `user_id` のコンテキストが必要）、`get_file`（添付ファイル URL → base64）、`leave_guild`、`get_status`、`get_version`、`get_supported_actions`

### 対応していない標準動作（retcode=10002）

`send_message`（Send DSL を使用）、`upload_file`、`get_latest_events`、`set_group_name`、`set_group_admin`、`set_group_leave`、`set_group_card`、`leave_group`、`leave_channel`

### プラットフォーム拡張動作（oopz.*）

| 動作 | 必須パラメータ | 説明 |
|---|---|---|
| `oopz.create_channel` | `area_id, name` | オプション: `channel_type/group_id/secret/max_member` |
| `oopz.delete_channel` | `area_id, channel_id` | |
| `oopz.mute_member` / `oopz.unmute_member` | `area_id, user_id` | ミュート、`duration` 分数が自動的に設定（5分/1時間/1日/3日/7日） |
| `oopz.mute_mic` / `oopz.unmute_mic` | `area_id, user_id` | ミュート解除 |
| `oopz.kick_member` | `area_id, user_id` | ドメインから退出 |
| `oopz.block_user` / `oopz.unblock_user` | `area_id, user_id` | ドメインのブラックリスト |
| `oopz.get_area_members` | `area_id` | オプション: `offset_start/offset_end` |
| `oopz.get_assignable_roles` | `area_id, target_id` | 分配可能なロール |
| `oopz.assign_role` / `oopz.revoke_role` | `area_id, target_id, role_id` | 内部で全ロールを読み込んで、まとめて送信 |
| `oopz.react_message` / `oopz.unreact_message` | `message_id, channel_id, emoji` | オプション: `user_id`（プライベートメッセージ）/`area_id` |
| `oopz.get_reactions` | `message_id` | オプション: `message_ids`（≤50）/`user_id` |
| `oopz.get_reaction_persons` | `message_id, channel_id, emoji` | レイションしたユーザーのページング |
| `oopz.top_message` | `message_id, area_id, channel_id` | ピン留め/解除（`cancel=True`） |
| `oopz.get_history_messages` | `area_id, channel_id` | オプション: `size`（デフォルト 50） |
| `oopz.get_friend_requests` | — | フレンドリクエストリスト |
| `oopz.respond_friend_request` | `target, friend_request_id, agree` | 審査（通常は Request DSL を使用） |

## 友人申請の処理

- イベント: `request/friend`、`request_id` は**状態を持たない複合キー** `<target>:<friendRequestId>`
- `event.approve()` / `event.reject()` → POST `/client/v1/friendship/v1/response`
- 単一エンドポイントの同構性により、要求タイプのコンテキスト保持テーブルは不要

## 送信メソッドの戻り値

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {"message_id": "14283..."},
  "message_id": "14283...",
  "message": "",
  "oopz_raw": {"messageId": "14283...", "timestamp": "..."}
}
```

## 特有イベントタイプ

- メッセージイベント拡張フィールド: `oopz_area_id`、`guild_id`（チャンネルメッセージ）；`oopz_reference_message_id`（返信）
- 通知拡張: `oopz_edited_text`、`oopz_emoji`、`oopz_reaction_type`、`oopz_persons`、`oopz_from_channel`、`oopz_channel_name`、`oopz_channel_type`、`oopz_area_name`、`oopz_role_id`、`oopz_role_name`、`oopz_ban_until`、`oopz_login_state`
- `EventMixin` 便利メソッド: `get_raw_event()`、`get_area_id()`、`get_edited_text()`、`get_emoji()`、`get_reaction_type()`、`get_voice_persons()`



### Bilibili 适配

# Bilibili プラットフォーム特性ドキュメント

BilibiliAdapter は bilibili-api-python をベースにした Bilibili ダイレクトメッセージ（DM）アダプターで、Cookie / QRコードによるデュアルログインとイベント駆動型の DM 送受信をサポートします。

---

## ドキュメント情報

- 対応モジュールバージョン: 0.3.1
- メンテナー: ErisPulse
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：Bilibili DM ボット（公式の個人向け Bot API は存在せず、模擬ログインにより Web DM インターフェースを利用）
- アダプター名：BilibiliAdapter
- マルチアカウント対応：対応（アカウントごとに 1 つの Bilibili アカウント、独立したセッション監視）
- 接続方式：イベント駆動型セッション監視（bilibili-api `Session`）
- 認証方式：Cookie（SESSDATA / bili_jct / buvid3 / dedeuserid）またはパネルでの QRコードログイン
- チェーン修飾対応：`.Reply()` などのチェーン修飾メソッドに対応
- OneBot12 互換：標準メッセージセグメント（text / image）に対応

## 設定説明

```toml
[BilibiliAdapter.accounts.default]
login_mode = "cookie"          # cookie=認証情報の手動入力 / qrcode=パネルでQRコードスキャン（推奨）
sessdata = "YOUR_SESSDATA"     # cookie モードでは必須
bili_jct = "YOUR_BILI_JCT"     # cookie モードでは必須
buvid3 = "YOUR_BUVID3"         # 任意、リスク制御に引っかかる確率を低減
dedeuserid = "YOUR_UID"        # 任意、アカウントの UID
bot_id = ""                    # 空欄の場合はログイン後に自動取得
enabled = true
```

**設定項目の説明（各アカウント）：**

- `login_mode`：ログイン方式。`cookie` は認証情報の手動入力、`qrcode` はパネルでの QRコードスキャン（推奨）。どちらのモードでも認証情報は最終的に sessdata/bili_jct などのフィールドに保存されます
- `sessdata` / `bili_jct`：ログイン状態の Cookie（cookie モードでは必須。パネルではパスワード形式で表示）
- `buvid3`：デバイスフィンガープリント Cookie（任意）。付与するとリスク制御に引っかかる確率を大幅に低減できます
- `dedeuserid`：アカウントの UID（任意）。`bot_id` のデフォルトソースも兼ねます
- `bot_id`：アカウントの UID。空欄にするとログイン後に `get_self_info` で自動取得されます

**QRコードログインの流れ**：`login_mode = "qrcode"` を保存した後、Dashboard → コンポーネント設定 → アカウント追加ウィザードで「QRコードでBilibiliにログイン」を選択 → Bilibili アプリで QRコードをスキャン → スマホで確認 → アダプターがログイン状態をポーリング（scan → confirm → done）し、認証情報は自動的にそのアカウントの設定に書き込まれて有効になります。

> アダプターは同時に `POST /bilibili/qr/start`（QRコードの取得、画像 URL + セッショントークンを返す）と `POST /bilibili/qr/poll`（ログイン状態のポーリング）のエンドポイントも登録しており、サードパーティのフロントエンドからも直接利用できます。ポーリングリクエストには start が返した `poll_token` を付与する必要があり、不正なポーリングを防止します。

## 標準化への準拠

本セクションでは、アダプターが ErisPulse 標準化仕様に準拠する動作について説明します。仕様の詳細は、SDK ドキュメント『API レスポンス規範』（`docs/ja/standards/api-response.md`）を参照してください。

### Api.Using() アカウントルーティングの修正（0.3.1）

`Api` DSL の各メソッドは以前、`Using()` で指定されたアカウントを正しく消費していませんでしたが、今回修正されました：明示的に `Using()` に渡された `_account_id` と、イベントチェーン上の `api_context`（イベント発生源アカウント）は、いずれも対応するアカウントの runtime に正しくルーティングされ、無効な場合は最初のアカウントにフォールバックします。

### メッセージイベントへのトップレベル message_id の追加

メッセージイベントにはトップレベルの `message_id` フィールド（`msg_key` から取得）が追加され、標準レスポンス構造と一致しているため、`Reply()` のチェーン修飾にそのまま使用できます。

### エラーコードの標準化（0.3.1）

bilibili_api の例外はクラスごとに分類されます：ネットワーク系例外（`NetworkException` など）は `33001` を返し、プラットフォームインターフェースエラーは `34100` を返します（従来の 34000/10004 は使用されなくなりました）。元のレスポンスは `bilibili_raw` に保持されます。

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 10002 | サポートされていないアクション／メッセージセグメント |
| 10003 | パラメータ／ターゲットエラー |
| 33001 | ネットワークエラー（接続異常、タイムアウト） |
| 34100 | Bilibili インターフェースエラー（元のレスポンスは `bilibili_raw` に保持されます） |

### メタアクションの標準化

- `get_self_info` / `get_user_info` の `data` には標準フィールドが含まれます：`user_id` / `user_name` / `user_displayname` / `user_remark`（Bilibili には備考の概念がないため、`user_remark` は常に空になります）および `avatar`
- `get_version` は `{"impl": "ErisPulse-BilibiliAdapter", "version": "...", "onebot_version": "12"}` を返します
- `get_supported_actions` はサポートされているアクション名のリストを返します

### その他

- `call_api` は標準フィールドの `account_id` と旧フィールド名の `_account_id` の両方を受け付けます（標準名が優先されます）；フレームワークの ApiDSL が自動的に適応します
- Converter はフレームワークの `BaseConverter` を継承し、共通フィールド（id/time/platform/self/raw）はフレームワークによって統一的に構築されます

## メッセージ送信

すべての送信メソッドは Task を返し、await すると標準レスポンスが得られます（「戻り値フォーマット」を参照）。

### 基本送信

```python
from ErisPulse import sdk
bili = sdk.adapter.get("bilibili")

# テキスト DM（target は相手の UID）
await bili.Send.To("user", "123456789").Text("Hello Bilibili!")

# 画像 DM（URL またはローカルパス、Bilibili DM 用画像に変換）
await bili.Send.To("user", "123456789").Image("https://example.com/pic.jpg")
await bili.Send.To("user", "123456789").Image("./local.png")
```

### チェーン修飾メソッド

```python
# 指定メッセージに返信（msg_key は受信メッセージの message_id）
await bili.Send.To("user", "123456789").Reply("msg_key").Text("了解しました！")
```

### OneBot12 標準セグメント送信

```python
message = [
    {"type": "text", "data": {"text": "1行目"}},
    {"type": "image", "data": {"file": "https://example.com/img.jpg"}},
]
await bili.Send.To("user", "123456789").Raw_ob12(message)
```

### マルチアカウント送信

```python
await bili.Send.Using("account2").To("user", "123456789").Text("2つ目のアカウントからの送信")
```

### 対応・非対応のメッセージセグメント

| セグメント | 対応 | 説明 |
|----|------|------|
| `text` | 対応 | 連結してから `send_msg`（TEXT）で送信 |
| `image` | 対応 | `file` は URL / ローカルパス、`send_msg`（PICTURE）で送信 |
| `reply` | 部分対応 | 修飾子として受け付けますが、Bilibili DM には引用表示がないため送信コンテキストとしてのみ機能 |
| `mention` / `face` / `voice` / `video` / `file` など | 非対応 | `retcode=10002` を返し、受信したセグメントタイプを列挙 |

## 標準 API アクション（Api）

```python
from ErisPulse import sdk
bili = sdk.adapter.get("bilibili")

# 自身の情報（ニックネーム/アバター/UID）
result = await bili.Api.get_self_info()

# ユーザーの公開情報（任意のユーザーのニックネーム/アバター）
result = await bili.Api.get_user_info("123456789")

# 指定したセッションの履歴メッセージを取得（begin_seqno はページ送りに使用）
result = await bili.Api.get_session_msgs("123456789", begin_seqno=0)

# ステータスとバージョン
result = await bili.Api.get_status()
result = await bili.Api.get_version()

# マルチアカウント
result = await bili.Api.Using("account2").get_self_info()
```

### サポートされている標準アクション

| メソッド | 説明 | データソース |
|------|------|---------|
| `get_self_info()` | 自身の情報（mid/name/face） | Web API（スペース情報） |
| `get_user_info(user_id)` | ユーザーの公開情報（ニックネーム/アバター） | Web API（ユーザー情報カード） |
| `get_session_msgs(talker_id, begin_seqno)` | セッションの履歴メッセージ | Web ダイレクトメッセージ API（session_msgs） |
| `get_status()` | アダプターの実行状態 | ローカル |
| `get_version()` | アダプターのバージョン（impl/version/onebot_version） | ローカル |
| `get_supported_actions()` | サポートされているアクション名のリスト | ローカル |

### サポートされていない標準アクション

以下の標準アクションは Bilibili のダイレクトメッセージに対応する機能がないため、呼び出すと `retcode=10002` が返されます：

- `get_friend_list` / `get_group_list` / `get_group_member_info`
- `delete_message`（Bilibili のダイレクトメッセージでは、メッセージの取り消しは送信者本人のみ可能です）
- `set_group_name` / `leave_group` などのグループ管理系

### 汎用アクションのエントリポイント

```python
# send_message：テキストと画像セグメントを組み合わせて送信（Send チェーンと同等）
result = await bili.call_api(
    "send_message",
    account_id="default",
    target_id="123456789",
    message=[{"type": "text", "data": {"text": "hi"}}],
)
```

### コンテンツ閲覧拡張アクション（エコシステムモジュール向け）

`Api.call()` / `call_api()` を通じてコンテンツ閲覧拡張を提供します（`call_adapter_api` などのエコシステムモジュールで利用可能）：

```python
result = await bili.Api.call("get_user_dynamics", uid="123456789")   # ユーザーのダイナミック（簡略化されたエントリ）
result = await bili.Api.call("search_video", keyword="キーワード", page=1)  # 動画検索
result = await bili.Api.call("get_popular")                          # 人気コンテンツ
```

## 戻り値の形式

すべての送信および API メソッドは、ErisPulse アダプターの標準化された戻り値仕様に従います：

```python
{
    "status": "ok",              # ok / failed
    "retcode": 0,                # 0 成功；10002 非対応；10003 パラメータ/ターゲットエラー；33001 ネットワークエラー；34100 Bilibili API エラー
    "data": {...},               # レスポンスデータ（send_msg の生の戻り値）
    "self": {"platform": "bilibili", "user_id": "..."},
    "message_id": "123456",      # Bilibili の msg_key
    "message": "",               # エラーメッセージ
    "bilibili_raw": {...}        # 生のレスポンス
}
```

## イベントタイプ

本プラットフォームの特性を使用する前に、`platform == "bilibili"` の判定が必要です。

### イベントマッピング

| Bilibili DM イベント | Adapter イベント | 説明 |
|--------------|--------------|------|
| TEXT（テキストメッセージ） | message（text セグメント） | 通常の個人チャットテキスト |
| PICTURE（画像メッセージ） | message（image セグメント） | content.pictures → image セグメント（URL） |
| WITHDRAW（取り消し） | ログ記録のみ | 相手によるメッセージの取り消し |

### イベントフィールドの例

```python
{
  "id": "uuid",
  "time": 1793277000,
  "type": "message",
  "detail_type": "private",
  "platform": "bilibili",
  "self": {"platform": "bilibili", "user_id": "10000", "user_name": "Botニックネーム", "account_id": "default"},
  "user_id": "123456789",                  # 相手の UID（sender_uid）
  "user_nickname": "シャオワン",                  # content.sender_name（欠落する場合があります）
  "message": [{"type": "text", "data": {"text": "こんにちは"}}],
  "alt_message": "こんにちは",
  "bilibili_raw": {...},                   # Bilibili の生の DM データ
  "bilibili_raw_type": "text"              # text / picture
}
```

### 拡張フィールドの説明

- すべての固有フィールドには `bilibili_` プレフィックスが付けられます（`bilibili_raw` / `bilibili_raw_type`）
- 受信した画像は image セグメントとして、`data.file` は Bilibili の画像ホスティング URL です
- `user_nickname` はメッセージ content の `sender_name` から取得され、一部のメッセージタイプでは欠落する場合があります

## 注意事項

1. **Bilibili には公式の個人向け Bot API が存在しない**：本アダプターは模擬ログインにより Web DM インターフェースを利用しており、非公式な使用方法です。インターフェースは Bilibili のアップデートに伴って変更される可能性があります
2. **リスク制御**：高頻度/大量の DM はリスク制御を非常に引き起こしやすいです（アカウントの DM 機能が一時的に使用禁止になります）。モジュール側でのスロットリングを必ず実装してください。`buvid3` を付与すると確率を低減できます
3. **ログイン状態の失効**：Cookie の有効期限が切れるとアダプターはエラーログを記録します。QRコードの再スキャンまたは Cookie の更新を行ってください。認証情報はパネルではパスワード形式で表示されます
4. 個人チャットの制限：1対1の DM のみ対応。ファングループチャットは現在サポートされていません
5. コンプライアンス：嫌がらせ、マーケティングの一括送信などの違反行為への使用は避け、Bilibili のコミュニティルールを遵守してください



### Minecraft 适配

# Minecraftプラットフォーム特徴ドキュメント

MinecraftAdapterは、RCONプロトコルに基づくMinecraft Java Editionサーバーアダプターです。コマンドの実行、メッセージの送信、ログイベントの監視が可能です。

---

## ドキュメント情報

- 対応モジュールバージョン: 0.1.2
- メンテナー: ErisPulse
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要: Minecraft Java Editionサーバーボット（RCONリモートコンソール経由）
- アダプター名: MinecraftAdapter
- 複数サーバー対応: 対応（1アカウントにつき1台のサーバー、切断時に自動再接続）
- 接続方法: RCON TCP長時間接続（保活 + 指数バックオフによる再接続）
- 認証方法: RCONパスワード（server.propertiesのrcon.password）
- イベント監視: ログtail（オプション、チャット/加入/退出）
- チェーン修飾子サポート: .At()等のチェーン修飾子メソッドをサポート
- OneBot12互換性: テキストセグメントのみ（RCONではメディアを送信できない）

## サーバー事前設定

`server.properties`:

```properties
enable-rcon=true
rcon.port=25575
rcon.password=your_rcon_password
```

## 設定説明

```toml
[MinecraftAdapter.accounts.default]
host = "127.0.0.1"             # RCONサーバーのアドレス
port = 25575                   # RCONポート
password = "your_rcon_password"
bot_id = ""                    # 空欄の場合はアカウント名がデフォルト
enable_log_tail = false        # ログ監視の有効化（チャット/加入/退出イベント）
log_path = "logs/latest.log"   # ログファイルのパス
poll_interval = 1.0            # ログのスキャン間隔（秒）
enabled = true
```

**各アカウントの設定項目説明:**

- `host` / `port` / `password`: RCONエンドポイント（必須）
- `bot_id`: イベントにおけるボットの識別子（デフォルトはアカウント名）、全サーバー放送時の`group_id`として使用
- `enable_log_tail`: ログイベントの有効/無効（デフォルトは無効）。無効の場合、アダプターは純粋なコマンドモード（送信のみ、イベントは発生しない）
- `log_path`: ログファイルのパス。アダプターとサーバーが**同じホストで実行**されているか、ログディレクトリがマウントされている必要があります。ログローテーションに対応（latest.logがローテートされた後、自動的に読み取り位置をリセット）
- `poll_interval`: ログのスキャン間隔（秒、最小0.2）

## 標準化の一致

本節では、ErisPulseの標準化規格との一致する動作について説明します。規格の詳細はSDKドキュメント「APIレスポンス規格」（`docs/ja/standards/api-response.md`）を参照してください。

### Api.Using()アカウントルーティングの修正（0.1.2）

`Api` DSLの各メソッドは、以前は`Using()`で指定したアカウントを正しく消費していませんでした。現在は修正済みです: 明示的に`Using()`で渡された`_account_id`とイベントチェーンの`api_context`（イベントの発生元アカウント）は、対応するサーバーのランタイムに正しくルーティングされます。省略時は最初のアカウントに回帰します。

### メッセージイベントにメッセージIDの追加

メッセージイベントに上位の`message_id`フィールドを追加しました（UUID；tellraw/sayには実際のメッセージIDがなく、生成されたメッセージ識別子を使用）。

### 加入/退出イベントのdetail_typeの標準化（0.1.2）

プレイヤーの加入/退出イベントの`detail_type`は、`server_joined` / `server_left`から`group_member_increase` / `group_member_decrease`に標準化され、元のタイプは`sub_type`に保持されます：

| 元のタイプ | 標準化されたdetail_type | sub_type |
|----------|-------------------|----------|
| server_joined | `group_member_increase` | `server_joined` |
| server_left | `group_member_decrease` | `server_left` |

### 拡張アクションの標準化（0.1.2）

拡張アクションは、プラットフォームプレフィックス付きの呼び出し形式を提供し、旧メソッド名も互換性を保ちます：

- `Api.call("minecraft.get_player_list")` / `call_api("minecraft.get_player_list")`（旧`get_player_list`は保持）
- `Api.call("minecraft.exec", command="...")` / `call_api("minecraft.exec", ...)`（旧`exec`は保持）

### 元アクションの標準化

- `get_self_info`の`data`には標準フィールドが含まれます：`user_id` / `user_name` / `user_displayname` および `host`
- `get_version`は`{"impl": "ErisPulse-MinecraftAdapter", "version": "...", "onebot_version": "12"}`を返します
- `get_supported_actions`はサポートされるアクション名のリストを返します

### その他

- `call_api`は標準フィールド`account_id`と旧フィールド名`_account_id`の両方を受け付けます（標準名が優先）；フレームワークApiDSLは自動的に適応します

## メッセージ送信

すべての送信メソッドはTaskを返し、await後に標準レスポンスを得られます（「返却値形式」を参照）。

### 基本送信

```python
from ErisPulse import sdk
mc = sdk.adapter.get("minecraft")

# 単人メッセージ（tellraw 純文本）
await mc.Send.To("user", "Steve").Text("Hello Steve")

# 全体放送（say）
await mc.Send.To("server", "myserver").Text("サーバー全体放送")
```

### チェーン修飾子メソッド

```python
# @プレイヤー（tellraw内でプレイヤー名としてインラインにレンダリング）
await mc.Send.To("server", "myserver").At("Steve").Text(" これを見てください")
```

### 複数サーバー送信

```python
await mc.Send.Using("server2").To("server", "s2").Text("第二台のサーバーから")
```

### 支持/非サポートのメッセージセグメント

| セグメント | 支持 | 説明 |
|----|------|------|
| `text` | 支持 | 目標タイプに応じてtellraw / sayに変換 |
| `mention` | 支持 | プレイヤー名としてインラインにレンダリング |
| `reply` | 部分サポート | 受け入れるがMinecraftでは引用表示は行わない |
| `image` / `audio` / `video` / `file` | 非サポート | `retcode=10002`を返し、セグメントタイプをリストアップ |

### 目標タイプ

| target_type | 行動 |
|-------------|------|
| `user` | `tellraw <プレイヤー名> {"text":"..."}` 1人だけが見える |
| `server` / `group` | `say <内容>` 全体放送（group_idはbot_id） |

## 標準APIアクション（Api）

```python
from ErisPulse import sdk
mc = sdk.adapter.get("minecraft")

# オンラインプレイヤーリスト（listコマンドの出力を解析）
result = await mc.Api.get_player_list()       # {"players": ["Steve", "Alex"], "raw": "..."}
# プレフィックス付きの拡張アクション形式でも使用可能
result = await mc.Api.call("minecraft.get_player_list")

# 接続状態
result = await mc.Api.get_status()            # {"status": "ok", "connected": true}

# サーバーのアイデンティティ
result = await mc.Api.get_self_info()         # {user_id, user_name, host}

# バージョン
result = await mc.Api.get_version()

# 複数サーバー
result = await mc.Api.Using("server2").get_player_list()
```

### 標準アクションのサポート

| メソッド | 説明 | データソース |
|------|------|---------|
| `get_status()` | RCON接続状態 | ローカル |
| `get_self_info()` | サーバーのアイデンティティ（bot_id/アカウント名/host:port） | ローカル |
| `get_player_list()` | オンラインプレイヤーリスト（`list`コマンドの出力を解析；拡張名`minecraft.get_player_list`） | RCON |
| `get_version()` | アダプターのバージョン（impl/version/onebot_version） | ローカル |
| `get_supported_actions()` | サポートされるアクション名のリスト | ローカル |

### プラットフォーム拡張アクション

`Api.exec(cmd)`で任意のRCONコマンドを実行できます（`call_api("minecraft.exec", command=...)`と同等、旧名`exec`は互換性を保持）：

```python
# ホワイトリスト管理
await mc.Api.exec("whitelist add Alex")
await mc.Api.exec("whitelist remove Alex")

# サーバー管理
await mc.Api.exec("time set day")
await mc.Api.exec("weather clear")
await mc.Api.exec("op Alex")
await mc.Api.exec("kick Steve")

# データとスコアボード
await mc.Api.exec("scoreboard objectives add kills deathCount")
```

> **セキュリティ注意**：`Api.exec`はサーバーコンソールの完全な権限を持ちます（stop/deopなど）、信頼できない呼び出し元に未認証のエントリを公開しないでください。

### 標準アクションの非サポート

以下の標準アクションはRCONには対応しておらず、呼び出しは`retcode=10002`または`33001`（未接続）を返します：

- `delete_message`（Minecraftにはメッセージの撤回機能がない）
- `get_friend_list` / `get_group_list`（`get_player_list`で代用）

### 一般的なアクションエントリ

```python
# send_message：Sendチェーンと同等
result = await mc.call_api(
    "send_message",
    account_id="default",
    target_type="user", target_id="Steve",
    message=[{"type": "text", "data": {"text": "hi"}}],
)
```

## 送信メソッドの返却値

```python
{
    "status": "ok",                  # ok / failed
    "retcode": 0,                    # 0成功；33001未接続/実行失敗；10002非サポート
    "data": {"command_output": "..."},  # RCONコマンドの返信
    "self": {"platform": "minecraft", "user_id": "mc1"},
    "message_id": "uuid",            # 生成されたメッセージ識別子（tellraw/sayには実際のメッセージIDがない）
    "message": "",
    "minecraft_raw": {"output": "..."}
}
```

## イベントタイプ（enable_log_tail = true）

プラットフォームが`"minecraft"`であることを検証してから、このプラットフォームの特徴を使用してください。**RCONプロトコルはチャットイベントを受信できません**（純粋なリクエスト-レスポンスプロトコル）、イベント面はログ監視に依存します。

### イベントマッピング

| サーバーログ行 | Adapterイベント | 説明 |
|--------------|--------------|------|
| `[12:34:56] [...]: <Steve> 你好` | message（`detail_type: server`） | プレイヤーのチャット |
| `[12:35:00] [...]: Alex joined the game` | notice（`detail_type: group_member_increase`、`sub_type: server_joined`） | プレイヤーの加入 |
| `[12:36:00] [...]: Alex left the game` | notice（`detail_type: group_member_decrease`、`sub_type: server_left`） | プレイヤーの退出 |

### イベントフィールドの例

```python
# チャット
{
  "id": "uuid",
  "time": 1793277000,
  "type": "message",
  "detail_type": "server",
  "platform": "minecraft",
  "self": {"platform": "minecraft", "user_id": "mc1", "user_name": "mc1", "account_id": "default"},
  "user_id": "Steve",                      # プレイヤー名
  "message": [{"type": "text", "data": {"text": "你好世界"}}],
  "alt_message": "你好世界",
  "group_id": "mc1",                       # bot_id
  "minecraft_raw": {"line": "[12:34:56] [Server thread/INFO]: <Steve> 你好世界"},
  "minecraft_raw_type": "log_line"
}

# 加入（notice）
{
  "type": "notice",
  "detail_type": "group_member_increase",  # 退出はgroup_member_decrease
  "sub_type": "server_joined",             # 元のタイプはsub_typeに保持（退出はserver_left）
  "user_id": "Alex",
  "operator_id": "Alex",
  "group_id": "mc1",
  "minecraft_raw": {"line": "..."},
  "minecraft_raw_type": "log_line"
}
```

### ループ抑制

`say` / `tellraw`コマンドの返信もログに書き込まれます。アダプターは送信時に内容のフィンガープリントを記録（30秒ウィンドウ）、ログに同じ内容が出現した場合は発行をスキップし、botが送信したメッセージがイベントとしてループされることを防ぎます。

## 注意事項

1. **RCONはチャットイベントを受信できない**：プロトコルの制限（純粋なリクエスト-レスポンス）、イベント面はログ監視を有効にする必要がある
2. **ログパスの到達可能性**：アダプターとサーバーは同じホストで実行するか、ログディレクトリをマウントする（コンテナ環境では`logs/`をマウント）
3. **ログフォーマット**：vanilla / 主流サーバー（Paper、Fabricなど）のデフォルトフォーマットに依存。ログフォーマットを変更したプラグイン（独自チャットプラグインなど）は解析できない可能性がある
4. **RCONの並行処理制限**：Minecraft RCONは単一接続でシーケンシャル処理。アダプターは内部ロックと保活（30秒の空コマンド）を備えている
5. **ループ抑制のウィンドウ**：30秒以内に同じ内容は1回のみ発行
6. **セキュリティ**：`Api.exec`はコンソールレベルの権限を持つため、信頼できない呼び出し元に公開しないでください



### 邮件适配

# メールプラットフォーム機能ドキュメント

EmailAdapter は SMTP/IMAP プロトコルベースのメールアダプターで、メールの送信・受信・処理をサポートします。

---

## ドキュメント情報

- 対応モジュールバージョン： 4.3.2
- メンテナー: ErisPulse
- 最終更新： 2026-11-10

## 基本情報

- プラットフォーム概要：標準 SMTP/IMAP プロトコルでメールを送受信する汎用アダプター
- アダプター名：EmailAdapter
- マルチアカウント対応：複数のメールアカウントの同時設定をサポート
- 接続方式：IMAP ロングポーリング受信 + SMTP 送信
- 認証方式：メールアドレス + パスワード/認証コード
- OneBot12 互換：OneBot12 形式メッセージの送信に対応

## 設定説明

### グローバル設定（EmailAdapter）

| 設定項目 | 型 | デフォルト値 | 説明 |
|--------|------|--------|------|
| `imap_server` | str | `imap.example.com` | デフォルトの IMAP サーバーアドレス |
| `imap_port` | int | `993` | デフォルトの IMAP ポート |
| `smtp_server` | str | `smtp.example.com` | デフォルトの SMTP サーバーアドレス |
| `smtp_port` | int | `465` | デフォルトの SMTP ポート |
| `ssl` | bool | `true` | デフォルトで SSL を有効にするかどうか |
| `timeout` | int | `30` | デフォルトの接続タイムアウト（秒） |
| `poll_interval` | int | `60` | IMAP ポーリング間隔（秒） |
| `max_retries` | int | `3` | 接続失敗時の最大リトライ回数 |

### アカウント設定（EmailAdapter.accounts）

各アカウントは 1 つの独立したメールボックスに対応します。アカウントレベルの設定はグローバル設定よりも優先されます。

```toml
[EmailAdapter.accounts.default]
email = "user@example.com"
password = "your-password-or-auth-code"
imap_server = "imap.example.com"    # 任意。空欄の場合はグローバルデフォルトを使用
imap_port = 993                      # 任意
smtp_server = "smtp.example.com"    # 任意
smtp_port = 465                      # 任意
ssl = true                           # 任意
timeout = 30                         # 任意
enabled = true

[EmailAdapter.accounts.backup]
email = "backup@example.com"
password = "another-password"
enabled = true
```

## v5 パラダイム更新（4.2.0）

- **Api DSL 最小セット**：get_self_info（メールアドレス）/get_status/get_version/get_supported_actions
- **spawn_background タスクの所属**：IMAP ポーリングタスクは runtime.spawn_background を使用するように変更
- **フレームワークのソフト依存**：実行時に ErisPulse>=2.7.1 を検出して通知、起動時にバージョンログを出力
- インポートパスを Core.Bases に更新。_load_accounts は維持（グローバルデフォルト値のマージは本アダプター固有のロジック）

## 標準化対応（4.3.2）

レスポンス構造とエラーコードは [API レスポンス仕様](../standards/api-response.md) に準拠しています。

### イベントとレスポンスフィールド

- **メッセージイベントにトップレベルの `message_id` を補完**：メールの `Message-ID` ヘッダーから取得
- **`Message-ID` のないメールイベントの id は uuid にフォールバック**：イベントの `id` と `message_id` が空になることがなくなり、id の重複によってイベントが下流の重複排除で破棄されるのを回避
- **`get_self_info` の生データはレスポンスのトップレベル `email_raw` に格納**、標準フィールドには `user_id`（メールアドレス）が含まれます

### HTML 送信メソッド

- `.Html(html: str)`：HTML 形式のメールを送信
- `.HTML(html: str)`：`.Html()` のエイリアス（標準 Send メソッドの命名規則と一貫性を維持）

### エラーコード仕様

| retcode | 意味 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | ネットワークエラー | SMTP/IMAP 接続系の失敗（タイムアウト、接続拒否など） |
| 34100 | プラットフォーム失敗 | SMTP による拒否（受信者/送信者/データ/認証の拒否）。元のエラーは `email_raw` に保持されます |
| 10003 | パラメーターエラー | パラメーターの欠落または無効 |

### アカウントとマルチアカウント

- `Send` は `send_context` を読み取ります（イベントアカウントへのフォールバック）：イベントコンテキストから `Send` を呼び出す場合、デフォルトで送信元アカウントにフォールバックします
- マルチアカウントでの送信は `Send.Using("アカウント名")` で明示的に指定します

---


### 対応済みプラットフォーム機能

- **受信**：IMAP ポーリングによるメール受信（本文/HTML/添付ファイルをメッセージセグメントに解析）、未読の増分検出
- **送信**：SMTP によるメール送信（Subject/Text/Html/Cc/Bcc/ReplyTo/Attachment）、マルチアカウント対応
- **API**：アカウント情報と実行状態（最小セット）。メールの取り消しやグループなどの概念は適用外

---

## 対応するメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実装されています：

```python
from ErisPulse.Core import adapter
mail = adapter.get("email")

# シンプルなテキストメール
await mail.Send.To("private", "to@example.com").Subject("テスト").Text("本文")

# 添付ファイル付き HTML メール
await mail.Send.To("private", "to@example.com") \
    .Subject("HTMLメール") \
    .Cc(["cc1@example.com", "cc2@example.com"]) \
    .Attachment("report.pdf") \
    .Html("<h1>HTML本文</h1>")

# Raw_ob12 で標準 OB12 メッセージを送信
await mail.Send.To("private", "to@example.com").Raw_ob12([
    {"type": "text", "data": {"text": "メール本文"}},
    {"type": "file", "data": {"file": "/path/to/attachment.pdf"}},
])

# 送信アカウントを指定（マルチアカウント）
await mail.Send.Using("default").To("private", "to@example.com").Text("本文")
```

> 注意：チェーン構文を使用する場合、パラメーターメソッド（Subject / Cc / Attachment など）は、送信メソッド（Text / Html / Raw_ob12）の前に呼び出す必要があります。

### 基本送信メソッド

| メソッド | 説明 |
|------|------|
| `.Text(text: str)` | プレーンテキストのメールを送信 |
| `.Html(html: str)` | HTML 形式のメールを送信（`.HTML(html)` はエイリアス） |
| `.MergeForward(nodes, title)` | 統合転送メールを送信（本文は `<details>` の折りたたみ HTML カード、件名はデフォルトでタイトルを使用） |
| `.Raw_ob12(message, **kwargs)` | OneBot12 形式のメッセージを送信 |

### チェーン修飾メソッド（self を返し、組み合わせて使用可能）

| メソッド | 説明 |
|------|------|
| `.Subject(subject: str)` | メールの件名を設定 |
| `.Cc(emails: Union[str, List[str]])` | CC アドレスを設定 |
| `.Bcc(emails: Union[str, List[str]])` | BCC アドレスを設定 |
| `.ReplyTo(email: str)` | 返信先アドレスを設定 |
| `.Attachment(file, filename: str = None)` | 添付ファイルを追加 |

### OB12 メッセージセグメントの逆変換（Raw_ob12）

| OB12 メッセージセグメント | メール内容への変換 |
|------------|--------------|
| `text` | プレーンテキスト本文 |
| `image` | 画像の添付ファイル |
| `video` | 動画の添付ファイル |
| `file` | ファイルの添付 |
| `audio` | 音声の添付ファイル |
| `markdown` | HTML 本文に変換 |

## 固有のイベントタイプ

### 主な相違点

1. メールイベントはすべて `message` タイプであり、`detail_type` は固定で `private` です
2. `user_id` は送信者の**純粋なメールアドレス**、`user_nickname` は送信者の表示名です
3. `message` メッセージセグメントは標準 OB12 形式（text セグメント + file セグメント）です
4. メールの件名は `email_subject` 拡張フィールドから取得できます
5. 完全な生データは `email_raw` フィールドに保持されます

### 新着メールイベント（email_new）

```json
{
  "id": "<message-id@example.com>",
  "time": 1751990446,
  "type": "message",
  "detail_type": "private",
  "platform": "email",
  "self": {
    "platform": "email",
    "user_id": "bot@example.com"
  },
  "message_id": "<message-id@example.com>",
  "message": [
    {
      "type": "text",
      "data": {
        "text": "メール本文の内容"
      }
    }
  ],
  "alt_message": "メール件名",
  "user_id": "sender@example.com",
  "user_nickname": "Saber"
}
```

### 添付ファイル付きのメール

```json
{
  "message": [
    {
      "type": "text",
      "data": {
        "text": "添付ファイルをご確認ください"
      }
    },
    {
      "type": "file",
      "data": {
        "file_id": "document.pdf",
        "file_name": "document.pdf",
        "size": 102400
      }
    }
  ]
}
```

### 返信メールイベント（email_reply）

メールに `References` または `In-Reply-To` ヘッダーが含まれている場合、`email_raw_type` は `email_reply` になります：

```json
{
  "email_raw_type": "email_reply",
  "email_raw": {
    "references": "<original-msg-id@example.com>",
    "in_reply_to": "<original-msg-id@example.com>"
  }
}
```

## 拡張フィールドの説明

| フィールド | 型 | 説明 |
|------|------|------|
| `email_raw` | dict | 完全な元メールデータ（subject/from/to/date/cc/bcc/text_content/html_content/attachments など） |
| `email_raw_type` | str | 元のイベントタイプ：`email_new`（新着メール）または `email_reply`（返信メール） |
| `email_subject` | str | メール件名（簡易アクセス用） |
| `email_from` | str | 送信者の純粋なメールアドレス（簡易アクセス用） |
| `attachments` | list | 添付ファイルデータのリスト（バイナリの `data` フィールドを含む、後方互換用） |

## 標準イベント例

### 完全なメールイベント

```json
{
  "id": "<abc123@example.com>",
  "time": 1751990446,
  "type": "message",
  "detail_type": "private",
  "platform": "email",
  "self": {
    "platform": "email",
    "user_id": "bot@example.com"
  },
  "message_id": "<abc123@example.com>",
  "message": [
    {
      "type": "text",
      "data": {
        "text": "添付ファイルをご確認ください"
      }
    },
    {
      "type": "file",
      "data": {
        "file_id": "document.pdf",
        "file_name": "document.pdf",
        "size": 102400
      }
    }
  ],
  "alt_message": "会議のお知らせ",
  "user_id": "sender@example.com",
  "user_nickname": "Sender",
  "email_subject": "会議のお知らせ",
  "email_from": "sender@example.com",
  "email_raw": {
    "subject": "会議のお知らせ",
    "from": "\"Sender\" <sender@example.com>",
    "to": "<bot@example.com>",
    "date": "Wed, 9 Jul 2026 02:00:46 +0800",
    "message_id": "<abc123@example.com>",
    "references": "",
    "in_reply_to": "",
    "cc": "",
    "bcc": "",
    "text_content": "添付ファイルをご確認ください",
    "html_content": "<p>添付ファイルをご確認ください</p>",
    "attachments": ["document.pdf"]
  },
  "email_raw_type": "email_new",
  "attachments": [
    {
      "filename": "document.pdf",
      "content_type": "application/pdf",
      "size": 102400,
      "data": "..."
    }
  ]
}
```

## 送信メソッドの戻り値

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "<sent-msg-id@example.com>",
    "time": 1751990446
  },
  "message_id": "<sent-msg-id@example.com>",
  "message": "",
  "email_raw": {
    "success": true,
    "message": "Email sent successfully"
  }
}
```

## イベント処理の例

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_email(event):
    if event.get("platform") != "email":
        return
    # 送信者の純粋なメールアドレス
    sender = event["user_id"]              # sender@example.com
    
    # 送信者の表示名
    nickname = event.get("user_nickname")  # Sender
    
    # メール件名
    subject = event.get("email_subject")   # 会議のお知らせ
    
    # プレーンテキスト本文（最初の text セグメント）
    text = event.get_text()
    
    # 完全な生データ
    raw = event.get("email_raw", {})
    html = raw.get("html_content", "")
    
    # 添付ファイルの処理
    for seg in event.get("message", []):
        if seg["type"] == "file":
            filename = seg["data"]["file_name"]
            size = seg["data"]["size"]
    
    # メールへの返信
    await event.reply(f"受信しました：{subject}")
```



### Webhook 适配

# Webhook 通用橋接アダプタープラットフォームの機能ドキュメント

WebhookAdapter はプロトコルレベルの双方向橋渡しアダプターであり、特定のプラットフォームに紐付いていません。入力側では外部システムからの POST リクエストの JSON を OneBot12 イベントに変換し、出力側ではモジュールの Send から外部システムに POST します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.3.2
- メンテナー: ErisPulse
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要: HTTP リクエストを発行できる任意のシステムが、このアダプターを通じて ErisPulse に接続できます。
- アダプター名: WebhookAdapter
- プラットフォーム識別子: `webhook`
- 多アカウント対応: 各アカウントは独立した橋渡し設定 (bot_id / callback_path / outgoing_url / secret) です。
- フレームワーク要件: ソフト依存 `ErisPulse>=2.7.1`（実行時検出と警告、強制はしません）。

## 接続済みプラットフォーム機能

- **入力**: 外部システムが callback_path に POST → OneBot12 イベントに変換 (json/text セグメントを透過)
- **出力**: モジュール Send → outgoing_url に POST (双方向橋渡し)
- **API**: 橋渡し認証情報と実行状態 (最小限)

## v5 フレームワーク更新 (4.2.0)

- **Api DSL 最小集**: get_self_info/get_status/get_version/get_supported_actions
- **フレームワークソフト依存**: 実行時に ErisPulse>=2.7.1 を検出し警告を出力し、起動時にバージョンログを出力
- インポートパスを Core.Bases に更新

## 標準化対応 (4.3.2)

レスポンス構造とエラーコードは [API レスポンス規格](../standards/api-response.md)に従います。

### イベントフィールド

- **メッセージイベントの `message_id` 補完**: 入力側 body の `message_id` を優先的に透過し、不足時は uuid を補完 (下流で message_id で重複除去/返信時に空値を取得しないように)
- **イベント注入 `self.account_id`** (アカウント名): 多アカウント環境下で `event.reply()` は該当イベントを受理したアカウントに自動ルーティング
- **`alt_message` 空文字列補完**: 入力側で提供されない場合、空文字列を補完し、標準フィールドの完全性を保証
- **JSON セグメント名を `webhook_json` に変更**: プラットフォームプレフィックスなしの裸の `json` セグメントはすべて `webhook_json` に統一 (プラットフォーム拡張セグメント命名規則に従う)
- Converter はフレームワーク `BaseConverter` を再利用 (共通フィールドは `build_base_event` で統一構築)
- `get_self_info` で標準フィールドを補完: `user_id` (アカウント bot_id) / `user_name` / `user_displayname` (`webhook:{アカウント名}`)

### エラーコード規格

| retcode | 含意 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | ネットワークエラー | 出力先 POST 目標失敗 (接続/タイムアウトなど) |
| 10003 | パラメータエラー | 出力 URL 未設定、パラメータ不足など |

### アカウントと多アカウント

- `call_api` は両対応アカウントフィールドをサポート: `account_id` (標準名) / `_account_id` (旧名), フレームワーク ApiDSL (`Api.Using(...)`) は自動的に適応
- `Send` は `send_context` (イベントアカウントのデフォルト) を読み込む: イベントコンテキストから `Send` を呼び出す際、デフォルトで元のアカウントにフォールバック

## 概要

Webhook アダプターは**プロトコルレベルの橋渡し**であり、特定のプラットフォームに紐付いていません。HTTP を通じて送受信を行い、HTTP リクエストを発行できる任意のシステムが ErisPulse に接続できます。

```
入力方向                                出力方向
────────                                ────────
外部システム                                ErisPulse モジュール
   │                                       │
   │ POST JSON                             │ Send.Text(...)
   ▼                                       ▼
┌──────────────────────────────────────────────────┐
│              WebhookAdapter                       │
│  ┌──────────────────┐   ┌──────────────────┐    │
│  │ 入力ルーティング          │   │ 出力転送          │    │
│  │ GET  (健康チェック)   │   │ client.post()    │    │
│  │ POST (イベント受信)   │   │ → outgoing_url   │    │
│  └────────┬─────────┘   └────────▲─────────┘    │
│           │                      │               │
│           ▼                      │               │
│  ┌──────────────────┐   ┌──────────────────┐    │
│  │ WebhookConverter │   │ Send クラス          │    │
│  │ JSON → OneBot12  │   │ メッセージセグメント → JSON    │    │
│  └────────┬─────────┘   └────────▲─────────┘    │
└───────────┼──────────────────────┼───────────────┘
            ▼                      │
     adapter.emit(event)    call_api("send_message")
            │                      │
            ▼                      │
       ErisPulse イベントシステム ◄────────┘
```

## 多アカウントモデル

各アカウントは独立した橋渡し設定であり、互いに干渉しません:

| アカウント | bot_id | callback_path | outgoing_url | secret |
|------|--------|---------------|--------------|--------|
| `default` | `webhook_bot` | `/webhook/default` | `https://a.com/recv` | `key1` |
| `discord` | `discord_bot` | `/webhook/discord` | `https://b.com/send` | `key2` |

各アカウントは起動時に独立してルーティングを登録し、独立して connect を emit します。

### アカウント設定フィールド

| フィールド | 必須 | 説明 |
|------|------|------|
| `bot_id` | いいえ | Bot 身元 ID (この橋渡しで表示される) |
| `callback_path` | いいえ | 入力側コールバックパス ( `{account}` プレースホルダをサポート) |
| `outgoing_url` | いいえ | 出力先 URL (モジュールがメッセージを送信する際、このアドレスに POST) |
| `secret` | いいえ | 認証キー (空欄の場合は検証を無効化; 設定画面では暗号化して保存) |

## 入力プロトコル

### 1. 健康チェック (GET)

- **パス**: `{callback_path}`
- **メソッド**: `GET`
- **認証**: なし
- **レスポンス**:

```json
{"status": "ok", "account": "default"}
```

### 2. イベント受信 (POST)

- **パス**: `{callback_path}`
- **メソッド**: `POST`
- **Content-Type**: `application/json`
- **認証** (secret 設定時): Header `X-Webhook-Secret` または Query `?secret=`

#### リクエスト Body

```json
{
  "user_id": "u123",
  "user_nickname": "ユーザー名",
  "group_id": "グループID（グループ会話のみ）",
  "detail_type": "private",
  "message_id": "オプション、イベントの message_id として透過 (不足時は uuid で補完)",
  "alt_message": "オプション、純文本文の代替",
  "message": [
    {"type": "text", "data": {"text": "メッセージ内容"}}
  ],
  "raw": {}
}
```

| フィールド | 必須 | 説明 |
|------|------|------|
| `user_id` | はい | 送信者 ID |
| `user_nickname` | いいえ | 送信者ニックネーム |
| `group_id` | いいえ | グループ/チャンネル ID (グループ会話時に提供) |
| `detail_type` | いいえ | 会話タイプ (`private`/`group`)、未指定時はアカウントのデフォルト値を使用 |
| `message_id` | いいえ | メッセージ ID、イベントのトップレベル `message_id` として透過 (不足時は uuid で補完) |
| `alt_message` | いいえ | 純文本文の代替、不足時は空文字列で補完 |
| `message` | はい | OneBot12 メッセージセグメント配列 |
| `raw` | いいえ | 元データ、`webhook_raw` にそのまま保存 |

#### レスポンス

```json
{"status": "ok"}
```

エラーの場合は HTTP ステータスコードを含むレスポンス:

| ステータスコード | 含意 |
|--------|------|
| 400 | 無効な JSON / body がオブジェクトでない |
| 401 | 認証失敗 |
| 404 | 未知のアカウント |
| 500 | イベント配信失敗 |

### 3. フィールドマッピング (入力 JSON → OneBot12 イベント)

| 入力 JSON | OneBot12 イベントフィールド | 説明 |
|-----------|-------------------|------|
| — | `id` | 自動生成 |
| — | `time` | 現在の Unix タイムスタンプ (秒) |
| — | `type` | 固定 `message` |
| `detail_type` | `detail_type` | 未指定時はアカウントのデフォルト値を使用 |
| — | `platform` | 固定 `webhook` |
| — | `self.platform` | 固定 `webhook` |
| — | `self.user_id` | アカウントの `bot_id` |
| — | `self.account_id` | アカウント名 (4.3.2 で注入、多アカウントルーティング) |
| `user_id` | `user_id` | 透過 |
| `user_nickname` | `user_nickname` | 透過 (オプション) |
| `group_id` | `group_id` | 透過 (オプション) |
| `message_id` | `message_id` | 透過、不足時は uuid で補完 (4.3.2) |
| `alt_message` | `alt_message` | 透過、不足時は空文字列で補完 (4.3.2) |
| `message` | `message` | 透過 |
| 完全な body | `webhook_raw` | 元のリクエスト |
| アカウント名 | `webhook_account` | イベントを生成したアカウント名 |
| `type` または `message` | `webhook_raw_type` | 元のイベントタイプ |

> 裸の `json` セグメント (`{"type": "json", ...}`) は、入力/出力の両側で `webhook_json` セグメントに統一されます。

## 出力プロトコル

### 1. メッセージ送信

モジュールが `Send.To(...).Text(...)` などのメソッドを呼び出すと、アダプターは `outgoing_url` に POST を送信します:

- **メソッド**: `POST`
- **Content-Type**: `application/json`
- **認証ヘッダー** (secret 設定時): `X-Webhook-Secret: {secret}`

#### リクエスト Body

```json
{
  "target_type": "private",
  "target_id": "target_user_id",
  "account": "default",
  "message": [
    {"type": "text", "data": {"text": "メッセージ内容"}}
  ],
  "timestamp": 1700000000
}
```

| フィールド | 説明 |
|------|------|
| `target_type` | 目標タイプ (`Send.To(type, id)` から取得、未指定時はアカウントのデフォルト値を使用) |
| `target_id` | 目標 ID (`Send.To` から取得) |
| `account` | 送信アカウント名 |
| `message` | OneBot12 メッセージセグメント配列 |
| `timestamp` | 送信タイムスタンプ (秒) |

### 2. レスポンス標準化

アダプターは出力先からのレスポンスを ErisPulse の標準レスポンス形式に標準化します:

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {"message_id": "...", ...},
  "message_id": "...",
  "message": "",
  "webhook_raw": {}
}
```

ターゲットレスポンス JSON の `message_id` フィールドからメッセージ ID を抽出します。ターゲットが `message_id` を返さない場合、空文字列になります。

リクエストが失敗した場合はエラーレスポンスを返します (`status: "failed"`, `retcode: 33001`)。

## Send メソッド

| メソッド | 説明 |
|------|------|
| `Text(text)` | テキストを送信し、`[{"type":"text","data":{"text":text}}]` にラップ |
| `Image(file)` | 画像を送信し、`[{"type":"image","data":{"file":file}}]` にラップ |
| `Raw_ob12(message)` | OneBot12 原始メッセージセグメントを送信 |
| `Json(data)` | 原始 JSON を透過し、`[{"type":"webhook_json","data":{"raw":data}}]` にラップ |

`At` / `AtAll` / `Reply` 修飾子はフレームワークの基底クラスから提供され、`_apply_modifiers` でメッセージセグメントにマージされます。

## イベント拡張メソッド (WebhookEventMixin)

| メソッド | 説明 |
|------|------|
| `get_raw_data()` | 元のリクエスト body (`webhook_raw`) を取得 |
| `get_detail_type()` | 会話タイプを取得 |
| `get_webhook_account()` | イベントを生成したアカウント名を取得 |

## 機能マトリックス

| 機能 | 対応状況 |
|------|----------|
| 多アカウント | ✅ 各アカウントは独立した橋渡し |
| 入力側認証 | ✅ ヘッダー / クエリの両モード |
| 健康チェック | ✅ GET でステータスを返す |
| 出力側認証 | ✅ ヘッダーに secret を含める |
| OneBot12 標準イベント | ✅ 完全な標準フィールド |
| Meta イベント | ✅ connect / disconnect |
| ルーティング発見 | ✅ `webhook` 名前空間に登録 |
| WebSocket | ❌ HTTP 限定 |
| メディアアップロード | ❌ URL 透過のみ、バイナリを代行送信しない |

## 注意事項

1. **単方向出力**: `outgoing_url` が空欄の場合、このアカウントは入力側のみの受信となり、送信操作はエラーを返します (`retcode: 10003`)
2. **秘钥セキュリティ**: `secret` は設定で暗号化して保存 (metadata secret), 通信は HTTPS を推奨
3. **パスのユニーク性**: 複数アカウントの `callback_path` は互いに異なる必要があり、ルーティングの衝突を避ける
4. **멱등性**: アダプターは入力イベントの重複除去を保証しない、外部システムはリトライ処理を独自に行う必要がある
5. **タイムアウト**: 出力リクエストは ErisPulse 内部の `client` を使用し、グローバルのタイムアウト設定を継承



### 微信公众号适配

# 微信公众号（WechatMp）アダプター - プラットフォーム特性ドキュメント

## 基本情報
- モジュール名: `ErisPulse-WechatMpAdapter`
- プラットフォーム識別子: `mp`（別名: `wechat_mp`）
- モジュールバージョン: 4.3.2
- 維持管理者: ErisPulse
- 最終更新: 2026-11-10
- 依存: `cryptography`

## v5 ファンタジーの更新（4.2.0）

- **BaseConverter の継承**：コンバーターの共通フィールドはフレームワークの build_base_event によって構築されます。
- **Api DSL の最小セット**：get_self_info（appid）/get_status/get_version/get_supported_actions
- **フレームワークのソフト依存**：ErisPulse>=2.7.1 を実行時に検出し、警告を表示します。起動時にバージョンのログを出力します。

## 標準化の整列 (4.3.2)

レスポンス構造とエラーコードは、[API レスポンス規格](../standards/api-response.md)に従います。

### メッセージイベントの補完 message_id

メッセージイベントの最上層に標準の `message_id` フィールドを追加します（WeChat の MsgId を取得し、不足している場合は空文字列で補完）。モジュールは `mp_msg_id` から読み取る必要はありません。

### 標準レスポンス

すべての `call_api` / Send 呼び出しは、標準レスポンスを返します：`status` / `retcode` / `data` / `message_id` / `message` + 最上層の `mp_raw`。**パッシブリプライが成功した場合、`message` は空文字列です**（`data.passive_reply=true` はパッシブリプライとしてブロックされたことを示します）。

### エラーコード規格

| retcode | 含意 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | プラットフォームの失敗 | WeChat API が errcode != 0 を返した場合；**元の errcode は `mp_raw` に保持されます**。token の取得失敗もこのコードに属します |
| 10003 | パラメータのエラー / 未認証 | 認証されていないアカウント（`verified=false`）がパッシブリプライのコンテキスト外でカスタマーメッセージを呼び出した場合 |

### アカウントと複数アカウント

- `call_api` は、標準名の `account_id` と旧名の `_account_id` の両方のアカウントフィールドをサポートします。フレームワーク ApiDSL（`Api.Using(...)`）が自動的に適応します
- `Send` は `send_context`（イベントアカウントをデフォルトとして）を読み取ります
- `get_self_info` は、標準フィールドを補完します：`user_id`（WeChat 公衆号 AppID）/ `user_name` / `user_displayname`（`wechatmp:{アカウント名}`）

---

### 既に接続済みのプラットフォーム機能

- **受信**：WeChat 公衆号のコールバックメッセージと、フォロー/アンフォローなどのイベント（明文/セキュリティモード）、署名検証
- **送信**：カスタマーメッセージ（Text/Image など、Send DSL を経由）
- **API**：アカウント情報（appid）と実行状態（最小限のセット）

## 支援するメッセージ送信タイプ

| 方法 | 説明 | WeChat API |
|------|------|---------|
| `Text(text)` | テキストを送信 | カスタマーサービスメッセージ `message/custom/send` |
| `Image(file)` | 画像を送信（media_id の自動アップロード） | カスタマーサービスメッセージ + `media/upload` |
| `Voice(file)` | 音声を送信（media_id の自動アップロード） | カスタマーサービスメッセージ + `media/upload` |
| `Video(file, title, description)` | 動画を送信（media_id の自動アップロード） | カスタマーサービスメッセージ + `media/upload` |
| `Music(url, title, description, ...)` | 音楽を送信 | カスタマーサービスメッセージ |
| `News(articles)` | 画像付きテキストメッセージを送信 | カスタマーサービスメッセージ |
| `Template(template_id, data, url)` | テンプレートメッセージを送信 | `message/template/send` |
| `Menu(head_content, list, tail_content)` | メニューメッセージを送信 | カスタマーサービスメッセージ `msgmenu` |
| `Raw_ob12(message)` | OneBot12 標準メッセージセグメントを送信 | - |

### メディアファイルの説明
- 3 種類のパラメータタイプをサポート：
  - `str` URL（`http://` / `https://` で始まる）：自動的にダウンロードしてアップロード
  - `str` ローカルファイルパス：自動的に読み取ってアップロード
  - `bytes` バイナリデータ：直接アップロード
  - `str` media_id：`media:` というプレフィックスを付けることで、既にアップロードされた media_id を再利用可能
- アップロード後に有効期限 3 日の臨時素材 `media_id` が取得できる

### 重要な制限事項
- カスタマーサービスメッセージは、ユーザーと公式アカウントが対話した後 **48 時間以内** にのみ送信可能
- 48 時間を超える場合は、テンプレートメッセージを使用する必要がある（ユーザーの許可が必要）
- 認証されていないサービスアカウント（`verified=false`）は、自動送信ができない。受動的な返信のみ可能（上記の「認証済みサービスアカウントと受動的な返信」を参照）

## イベントの種類

### メッセージイベント (message)
すべてのユーザーのメッセージは `detail_type: private`（公式アカウントの1対1の場面）です。

| 微信 MsgType | メッセージセグメントの種類 | 説明 |
|-------------|-----------|------|
| `text` | `text` | テキストメッセージ |
| `image` | `image` | 画像メッセージ |
| `voice` | `voice` | 音声メッセージ（音声認識結果を含む） |
| `video` | `video` | ビデオメッセージ |
| `shortvideo` | `video` | 小型ビデオ（`mp_shortvideo`をマーク） |
| `location` | `location` | 地理位置メッセージ |
| `link` | `text` | リンクメッセージ（テキストに変換） |

### 通知イベント (notice)
イベントは `mp_event` フィールドで具体的な種類を識別します。

| 微信 Event | `mp_event` | 説明 |
|-----------|-----------|------|
| `subscribe` | `subscribe` | 公式アカウントをフォロー |
| `unsubscribe` | `unsubscribe` | フォローを解除 |
| `SCAN` | `scan` | パラメータ付きQRコードをスキャン |
| `LOCATION` | `location_report` | 地理位置を報告 |
| `CLICK` | `menu_click` | 自定義メニューをクリック |
| `VIEW` | `menu_view` | メニューのリンクに遷移 |
| `TEMPLATESENDJOBFINISH` | `template_send_finish` | テンプレートメッセージ送信結果 |
| `MASSSENDJOBFINISH` | `mass_send_finish` | 一斉送信メッセージ送信結果 |

## プラットフォーム拡張フィールド

イベントオブジェクト内の微信特有のフィールド（`mp_` で始まる）：

| フィールド | 型 | 説明 |
|------|------|------|
| `mp_raw` | str | 元の XML データ |
| `mp_raw_type` | str | 元のメッセージ/イベントの型 |
| `mp_msg_id` | str | 微信メッセージ ID |
| `mp_event` | str | イベントの型（イベント通知のみ） |
| `mp_event_key` | str | イベントのキー（メニューのクリック/スキャンなど） |
| `mp_to_user` | str | 受信者の微信号（公式アカウントの元のID） |
| `mp_from_user` | str | 送信者の OpenID |
| `mp_data` | dict | 解析後の XML ディクショナリデータ |

## イベント拡張メソッド

`register_event_mixin("mp", ...)` で登録すると、イベントオブジェクト上で直接以下のメソッドを呼び出すことができます。

| メソッド | 戻り値 | 説明 |
|------|--------|------|
| `get_openid()` | str | 送信者の OpenID |
| `get_msg_type()` | str | 微信の元のメッセージタイプ |
| `get_event()` | str | イベントタイプ（イベント通知のみ） |
| `get_content()` | str | メッセージの純粋なテキスト内容 |
| `get_raw_xml()` | str | 元の XML データ |

## 配置オプション

### 複数アカウントの設定

各アカウントは1つのWeChat公式アカウントに対応します：

```toml
[WechatMpAdapter.accounts.main]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"
encoding_aes_key = ""                    # セキュリティモード/互換モードが必要な場合（43文字）
callback_path = "/mp/main"               # コールバックパス
verified = true                          # 認証済みサービスアカウントかどうか（アクティブ送信能力に影響）
enable = true

[WechatMpAdapter.accounts.secondary]
appid = "wx0987654321fedcba"
appsecret = "another_app_secret"
token = "another_callback_token"
callback_path = "/mp/secondary"
enable = true
```

### 設定フィールドの説明

| フィールド | 必須 | 説明 |
|------|------|------|
| `appid` | はい | 公式アカウントの AppID |
| `appsecret` | はい | 公式アカウントの AppSecret（secret） |
| `token` | いいえ | コールバック検証トークン（署名検証を有効にするために推奨） |
| `encoding_aes_key` | いいえ | メッセージの暗号化/復号化キー（43文字、セキュリティモードが必要） |
| `callback_path` | いいえ | コールバックパステンプレート、デフォルトは `/mp/{account}`、`{account}` はアカウント名に置換されます |
| `verified` | いいえ | 認証済み**サービスアカウント**かどうか、デフォルトは `true`（下記を参照） |
| `enable` | いいえ | 有効化するかどうか、デフォルトは true |

### 認証済みサービスアカウントと受動応答（verified）

- `verified = true`（デフォルト、認証済みサービスアカウント）：**カスタマーメッセージ**のアクティブ送信（48時間ウィンドウ内）とテンプレートメッセージを使用可能
- `verified = false`（未認証のサブスクリプションアカウント）：
  - カスタマーメッセージ / テンプレートメッセージは**webhook受動応答のコンテキスト内でのみ送信可能**（ユーザーからのメッセージを受信した後15秒以内、1回の応答のみ）——アダプターは送信を受動応答として自動的に捕捉します
  - アクティブ送信（例：定時タスク）は `retcode=10003` エラー（未認証）を返します

## 暗号化モードの説明

WeChat 公開アカウントは、3 つのメッセージの暗号化/復号化モードを提供しています。

| モード | 説明 | encoding_aes_key | 验証フィールド |
|------|------|-----------------|---------|
| 明文モード | XML を明文で送信 | 不要 | `signature` |
| 兼容モード | 明文と暗号文が同時に存在 | 選択 | `signature` / `msg_signature` |
| 安全モード | 全てを暗号化 | 必須 | `msg_signature` |

このアダプタは自動的に処理します：
- 明文モード：`signature` を検証し、XML を直接解析
- 安全/兼容モード：`Encrypt` フィールドを検出し、`msg_signature` を検証し、AES-256-CBC を使用して復号
- 復号には `cryptography` ライブラリが必要（dependencies に宣言済み）

## コールバックルート

アダプターは、有効なアカウントごとに2つのルート（GET + POST）を登録します。

- **GET**：WeChatサーバーの接続検証。署名を検証した後に `echostr` を返します。
- **POST**：ユーザーのメッセージとイベントを受け取ります。署名を検証→必要に応じて復号化→変換→emit

実際のアクセスパスには、モジュールのプレフィックスが自動的に追加されます。たとえば、ルートを `/mp/main` に登録した場合、実際のアクセスパスは `/mp_{account}_verify/mp/main` および `/mp_{account}_message/mp/main` になります。

## API レスポンス

すべての `call_api` 呼び出しは、標準化されたレスポンスを返します：

- 成功: `status: "ok"`, `retcode: 0`
- 失敗: `status: "failed"`, `retcode: 34100`（プラットフォームのエラー；**元の errcode は `mp_raw` に保持されます**）または `10003`（パラメータエラー / 認証されていない）
- 常に `mp_raw`（元のレスポンス）と、ルートレベルの `message_id`（存在しない場合は空文字列）が含まれます。



### 企业微信适配

# 企業微信（WeCom）プラットフォームの特徴ドキュメント

WeComAdapter は、企業微信の自建アプリ API を基に構築されたアダプターであり、コールバックによるメッセージ受信、アプリメッセージのインターフェースを介した送信、および連絡先とメッセージカード機能を提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 0.1.2
- 維持管理者: ErisPulse
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要：企業向けWeChatの自作アプリケーションロボット。社内通知、インテリジェントな質問応答、オフィスの自動化などの場面に適しています。
- アダプター名：WeComAdapter
- プラットフォーム登録名：`wecom`（別名 `wxwork`）
- 多アカウント対応：複数の企業を同時に設定可能（各アカウントは1つの corpid + アプリに対応）
- 接続方法：HTTPコールバックによる受信（企業向けWeChatのバックエンドでメッセージURLを設定）+ プッシュAPIによる送信
- 認証方式：corpid + secret から access_token を取得（自動的に更新）
- コールバックの暗号化/復号化：Token + EncodingAESKey（企業向けWeChatの公式暗号化プロトコル）
- 会話タイプのマッピング：アプリケーションメッセージ → `private`（メンバーのプライベートメッセージ）、アプリケーショングループチャット → `group`
- 鏈式修飾子のサポート：`.Reply()` などの修飾子メソッドをチェーンで使用可能
- OneBot12互換性：OneBot12標準のメッセージセグメントを送信可能

## 標準化対応（0.1.2）

このバージョンではアダプタの標準化対応を完了し、レスポンス構造とエラーコードは [API レスポンス規格](../standards/api-response.md)に準拠しています。

### アカウントと複数アカウント

- `call_api` は、アカウントフィールドを `account_id`（標準名）/ `_account_id`（旧名）の両方でサポートし、フレームワーク ApiDSL（`Api.Using(...)`）が自動的に適応します。
- **`get_user_info` など 6 つのアドレス帳 Api メソッド（`get_user_info` / `get_department_list` / `get_department_users` / `get_user_by_mobile` / `userid_to_openid` / `openid_to_userid`）は `Using()` のバックアップを修正しました**：アカウントが省略された場合、`Api.Using(...)` で指定されたアカウントに自動的に切り替わり、無視されなくなりました。
- `Send` は `send_context`（イベントアカウントのバックアップ）を読み取ります：イベントコンテキストから `Send` を呼び出す場合、デフォルトで元のアカウントに切り替わります。

### 標準フィールド

- **メッセージイベントにトップレベルの `message_id` を補完**（企業微信の MsgId を取得し、不足している場合は uuid でバックアップ）
- **`get_user_info` などのクエリ結果に標準化されたフィールドを追加**：`user_id` / `user_name` / `user_displayname`、元のデータは `wecom_raw` に保持されます。
- **`get_self_info` に `user_displayname` を補完**（`user_id` は corpid、`user_name` / `user_displayname` は `wecom:{アカウント名}`）
- Converter はフレームワークの `BaseConverter` を再利用します（共通フィールド id/time/platform/self/wecom_raw は `build_base_event` で統一的に構築されます）。

### エラーコード規格

| retcode | 含意 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | プラットフォーム失敗 | 企業微信が失敗を返した（errcode != 0）；元のレスポンスは `wecom_raw` に保持されます。|
| 10003 | パラメータエラー | パラメータが不足または無効です。|

## 設定説明

```toml
# config.toml
[WeComAdapter.accounts.default]
corpid = "YOUR_CORP_ID"        # 企業 ID（必須、企業微信管理画面-私の企業）
secret = "YOUR_APP_SECRET"     # アプリの Secret（必須、自作アプリの詳細ページ）
agentid = 1000002              # アプリ AgentId（必須、自作アプリの詳細ページ）
callback_enabled = true        # コールバック受信の有効化（デフォルト true；無効化後は送信のみ可能）
token = "YOUR_CALLBACK_TOKEN"  # コールバック検証用 Token（企業微信管理画面-メッセージ受信設定）
encoding_aes_key = "YOUR_AES_KEY_43CHARS"  # コールバックの暗号化・復号化キー（43 文字）
callback_path = "/wecom/{account}"         # コールバックパス、{account} 占位符をサポート
enabled = true
```

**各アカウントの設定項目の説明：**

| 項目 | 型 | 必須 | 説明 |
|------|------|------|------|
| `corpid` | string | 是 | 企業 ID |
| `secret` | string | 是 | アプリ Secret |
| `agentid` | int | 建議 | アプリ AgentID |
| `callback_enabled` | bool | 否 | コールバック受信スイッチ（デフォルト有効） |
| `token` | string | 否 | コールバック検証用 Token |
| `encoding_aes_key` | string | 否 | コールバックの暗号化・復号化キー（43 文字） |
| `callback_path` | string | 否 | コールバックパス、{account} 占位符をサポート |
| `enabled` | bool | 否 | 有効化するかどうか（デフォルト true） |

- `corpid` / `secret` / `agentid`：[企業微信管理画面](https://work.weixin.qq.com)の自作アプリページから取得（前2つは必須）
- `callback_enabled`：コールバック受信スイッチ（デフォルト有効）。**無効化後はアダプターがコールバックルートの登録をスキップし、送信機能のみを保持**；管理画面のコールバック関連のフィールドも非表示になる
- `token` / `encoding_aes_key`：コールバックメッセージの検証と暗号化・復号化、企業微信管理画面の「メッセージ受信」設定と一致する
- `callback_path`：コールバック受信パス（デフォルト `/wecom/{アカウント名}`）、企業微信管理画面で完全な URL を設定する必要がある：`http(s)://あなたのアドレス:ポート/wecom/<アカウント名>`

**メッセージ受信の前提条件**：企業微信管理画面 → 自作アプリ → 「メッセージ受信」設定で API 受信を有効化し、URL に上記の完全なコールバックアドレスを記入し、Token と EncodingAESKey は設定と一致するようにする。**注意**：企業微信はコールバック URL がパブリックネットワークでアクセス可能であることを要求しており、リバースプロキシの使用が推奨される。

**API 環境**：
- API 基本アドレス：`https://qyapi.weixin.qq.com/cgi-bin`
- access_token は自動的に取得・キャッシュ更新されるため、手動での管理は不要。

## 支援されるメッセージ送信タイプ

すべての送信メソッドは、チェーン式の構文で実現されています。例：

```python
from ErisPulse import sdk
wecom = sdk.adapter.get("wecom")

# 基本メッセージ（target_type: "user"=ユーザー "group"=グループチャット）
await wecom.Send.To("user", "zhangsan").Text("こんにちは")
await wecom.Send.To("group", "group_chat_id").Markdown("**太字**通知")

# メディア（ローカルパス / bytes / URL；自動的に一時素材をアップロードして送信）
await wecom.Send.To("user", "zhangsan").Image("banner.png")
await wecom.Send.To("user", "zhangsan").Voice("voice.amr")
await wecom.Send.To("user", "zhangsan").Video("demo.mp4")
await wecom.Send.To("user", "zhangsan").File("report.pdf")

# 画像とテキスト、カード
await wecom.Send.To("user", "zhangsan").News([
    {"title": "タイトル", "description": "要約", "url": "https://...", "picurl": "https://.../img.png"},
])  # 最大 8 件

await wecom.Send.To("user", "zhangsan").TextCard(
    title="承認リマインド",
    description="承認待ちの書類があります",
    url="https://oa.example.com/approval/1",
    btntxt="処理する",
)

await wecom.Send.To("user", "zhangsan").TemplateCard(
    card_type="text_notice",  # 企業微信のカードタイプ、その他のパラメータは公式のカード JSON に透かし
    source={"icon_url": "...", "desc": "OA"},
    main_title={"title": "会議リマインド"},
)

# パッシブリプライ：メッセージを受け取った event.reply() で直接元のユーザーに返信
# 多アカウント指定での送信
await wecom.Send.To("user", "UserID", account_id="app2").Text("app2 で送信")
```

### 基本的な送信メソッド

| メソッド | 説明 | パラメータ |
|------|------|------|
| `.Text(text)` | 純粋なテキストメッセージを送信 | `text: str` |
| `.Markdown(content)` | Markdown メッセージを送信（アプリメッセージがサポート） | `content: str` |

### メディア送信メソッド

メディアメソッドは `bytes`（自動アップロードして media_id を取得）と `str`（アップロード済みの media_id またはパス/URL）の 2 つの入力をサポートします：

| メソッド | 説明 |
|------|------|
| `.Image(file, filename)` | 画像を送信 |
| `.Voice(file, filename)` | 音声を送信（企業微信の制限により AMR 形式が必要） |
| `.Audio(file, filename)` | Voice の別名 |
| `.Video(file, filename)` | 動画を送信 |
| `.File(file, filename)` | ファイルを送信 |

### フルテキストカードメソッド

| メソッド | 説明 |
|------|------|
| `.News(articles)` | 画像付きテキストメッセージを送信（最大 8 件） |
| `.TextCard(title, description, url, btntxt)` | テキストカードを送信 |
| `.TextCardMiniProgram(**kwargs)` | 小プログラム通知カードを送信 |
| `.TemplateCard(card_type, **kwargs)` | テンプレートカードを送信 |

### 原始メッセージ送信

- `.Raw_ob12(message: List[Dict])`：OneBot12 標準フォーマットのメッセージを送信

### チェーン修飾メソッド

| メソッド | 説明 |
|------|------|
| `.At(user_id)` | 指定ユーザーを@する（フレームワーク SendDSL 基底クラスで実装） |
| `.AtAll()` | 全メンバーを@する（フレームワーク SendDSL 基底クラスで実装） |
| `.Reply(message_id)` | 指定メッセージに返信する（フレームワーク SendDSL 基底クラスで実装） |

### 送信対象マッピング

| OB12 target_type | 企業微信対象フィールド | API エンドポイント |
|---|---|---|
| `user` / `private` | `touser` | `message/send` |
| `group` | `chatid` | `appchat/send` |

## 標準 API アクション

```python
info = await wecom.Api.get_self_info()          # アプリケーション情報（corpid/agentid）
status = await wecom.Api.get_status()           # 実行状態
ver = await wecom.Api.get_version()             # アダプターのバージョン

# 連絡先（access_token は自動的に注入されます；0.1.2 以降 Using() がバックアップとして有効）
user = await wecom.Api.get_user_info("zhangsan")            # メンバーの詳細情報（名前/所属/役職/アイコン）
depts = await wecom.Api.get_department_list(0)              # 部門リスト（0=ルート部門）
members = await wecom.Api.get_department_users(2)           # 部門のメンバー一覧
uid = await wecom.Api.get_user_by_mobile("13800000000")     # 電話番号から userid を取得
openid = await wecom.Api.userid_to_openid("zhangsan")       # userid → openid（赤包/外部支払い）
userid = await wecom.Api.openid_to_userid("oXXXX")          # openid → userid

# 複数アカウント：特定の企業アカウントを指定
result = await wecom.Api.Using("corp2").get_user_info("lisi")

# 任意の企業微信 API の直接呼び出し（endpoint は cgi-bin からの相対パスで、自動的に access_token が付与されます）
result = await wecom.Api.call("message/send", touser="zhangsan", msgtype="text", agentid=1000002, text={"content": "hi"})
```

## 特有イベントタイプ

このプラットフォームの機能を使用するには、`platform == "wecom"` の検証が必要です。企業微信のイベントは OneBot12 標準に従って変換され、`wecom_` という接頭辞でプラットフォーム拡張を提供します。

### メッセージイベント detail_type マッピング

企業微信アプリが受け取るメッセージはすべて `private`（プライベートメッセージ）にマッピングされます：

| 企業微信メッセージ | OneBot12 type / detail_type |
|---|---|
| `text` | `message` / `private` |
| `image` | `message` / `private` |
| `voice` | `message` / `private` |
| `video` / `shortvideo` | `message` / `private` |
| `location` | `message` / `private` |
| `link` | `message` / `private` |

### 特有イベントタイプ（notice）

| detail_type | 説明 |
|---|---|
| `wecom_subscribe` | ユーザーが登録 / アプリにアクセス（subscribe / enter_agent） |
| `wecom_unsubscribe` | ユーザーが登録解除 |
| `wecom_location_report` | 位置情報の報告 |
| `wecom_menu_click` | メニューアイテムをクリックしてイベントを発生（click） |
| `wecom_menu_view` | メニューアイテムをクリックしてリンクに移動（view） |
| `wecom_scancode` | スキャンしてイベントを発生 |
| `wecom_menu_photo` | 写真撮影 / ギャラリーイベント |

> 位置情報の報告や登録、メニューアイテムのクリックなどのイベントは `request` / `notice` タイプのイベントに変換されます。

### 標準メッセージセグメントタイプ

変換後のメッセージセグメントは OneBot12 標準形式を使用します：

| メッセージセグメントタイプ | 説明 | data フィールド |
|---|------|---|
| `text` | 純粋なテキスト | `text` |
| `image` | 画像 | `file`（PicUrl または MediaId）、`url` |
| `audio` | 音声 | `file`（MediaId） |
| `video` | 動画 | `file`（MediaId）、`thumbnail` |
| `location` | 位置情報 | `latitude`, `longitude`, `title` |
| `file` | ファイル / リンク | `file`, `filename`, `url` |

### プラットフォーム拡張メッセージセグメント

`wecom_` 接頭辞で識別される拡張メッセージセグメント（送信方向）：

| メッセージセグメントタイプ | 説明 | data フィールド |
|---|---|---|
| `wecom_markdown` | Markdown メッセージ | `content` |
| `wecom_news` | 図文メッセージ | `articles`（list） |
| `wecom_textcard` | テキストカード | `title`, `description`, `url`, `btntxt` |
| `wecom_miniprogram_notice` | 小プログラム通知 | 原生フィールドを透過 |
| `wecom_template_card` | テンプレートカード | `card_type` + 原生フィールド |

### イベント例

#### テキストメッセージ

```python
{
  "id": "1234567890123456",
  "time": 1348831860,
  "type": "message",
  "detail_type": "private",
  "platform": "wecom",
  "self": {"platform": "wecom", "user_id": "Corpid"},
  "message_id": "1234567890123456",
  "user_id": "UserID",
  "user_nickname": "UserID",
  "message": [{"type": "text", "data": {"text": "メッセージ内容"}}],
  "alt_message": "メッセージ内容",
  "wecom_raw": {"MsgType": "text", "Content": "メッセージ内容", "...": "..."},
  "wecom_raw_type": "text",
  "wecom_agentid": "1000002",
  "wecom_corpid": "Corpid",
  "wecom_msg_id": "1234567890123456"
}
```

> **0.1.2 変更点**：メッセージイベントにトップレベルの `message_id` を追加しました（企業微信の MsgId を使用し、存在しない場合は uuid をバックアップとして使用）。

#### メニューアイテムクリックイベント

```python
{
  "type": "notice",
  "detail_type": "wecom_menu_click",
  "platform": "wecom",
  "user_id": "UserID",
  "wecom_event_key": "menu_key_1",
  "wecom_raw_type": "event"
}
```

## Event Mixin 拡張メソッド

アダプターは以下のプラットフォーム固有メソッドを登録しており、`platform == "wecom"` の場合にのみ使用可能です。

| メソッド | 戻り値型 | 説明 |
|------|----------|------|
| `get_user_id()` | `str` | 送信者の UserID を取得します |
| `get_msg_type()` | `str` | 企業微信メッセージのタイプ（text/image/...）を取得します |
| `get_content()` | `str` | メッセージの純粋なテキスト内容を取得します |
| `get_agentid()` | `str` | アプリの AgentID を取得します |
| `get_corpid()` | `str` | 企業の Corpid を取得します |
| `get_msg_id()` | `str` | メッセージ MsgId を取得します |
| `get_raw_xml()` | `str` | 解読後の元の XML を取得します |
| `get_raw()` | `dict` | 解析後の元のデータ辞書を取得します |
| `get_event_key()` | `str` | メニューイベントの EventKey を取得します |
| `get_media_id()` | `str` | メディアメッセージの MediaId を取得します |

### 使用例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_message(event):
    if event.get("platform") != "wecom":
        return

    msg_type = event.get_msg_type()
    user_id = event.get_user_id()
    content = event.get_content()

    if msg_type == "text":
        await event.reply(f"受信: {content}")

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "wecom":
        return

    if event.get("detail_type") == "wecom_menu_click":
        key = event.get_event_key()
        await event.reply(f"メニューをクリックしました: {key}")
```

## 拡張フィールドの説明

- すべての固有フィールドは `wecom_` で始まるプレフィックスで識別されます
- 元のデータは `wecom_raw` フィールドに保持されます（解析後の辞書）
- 解読後の元の XML は `wecom_raw_xml` フィールドに保持されます
- 元のイベントタイプは `wecom_raw_type` フィールドに保持されます
- `wecom_corpid`：企業ID
- `wecom_agentid`：アプリケーション AgentID
- `wecom_msg_id`：企業微信メッセージID

## 認証と暗号化

### access_token 管理

- 各アカウントごとに access_token を個別にキャッシュ
- 有効期限は 7200 秒、5 分前に自動的に更新
- token が無効（errcode 40014/42001）になった場合、キャッシュを自動的にクリアして再試行

### メッセージの暗号化・復号

- アルゴリズム：AES-256-CBC（PKCS7 填充）
- 鍵：`base64decode(EncodingAESKey + "=")`（32 バイト）
- IV：鍵の先頭 16 バイト
- 署名：`sha1("".join(sorted([token, timestamp, nonce, encrypt])))`
- 依存ライブラリ：`cryptography`

## 注意事項

1. **コールバック URL はインターネットからアクセス可能でなければなりません**：ローカル開発時は、内網のトンネルを使用できます。本番環境では、Nginx を使用して ErisPulse router のポートにリバースプロキシすることを推奨します。
2. **アクティブな送信頻度**：企業微信のアプリメッセージインターフェースの制限（各アプリの毎日の送信量は企業の規模に関連）のため、一斉送信の場合は `TaskCard` / `TemplateCard` をタグと組み合わせて使用してください。
3. **access_token の有効性**：アダプターは自動的にリフレッシュします。同じ corpid + secret を使用する複数のインスタンスをデプロイする場合、公式のトークンの相互排除制限（推奨：1つのインスタンスで送受信を行う）に注意してください。
4. **メディアファイル**：Voice は AMR 形式（企業微信の制限）が必要です。大容量のファイルは一時素材インターフェースを使用してください（アダプターが自動的に処理します）。



### 微信 ClawBot 适配

# WeChat ClawBot（WechatClaw）アダプター - プラットフォーム機能ドキュメント

## 基本情報
- モジュール名: `ErisPulse-WechatClaw`
- プラットフォーム識別子: `wechatclaw`
- モジュールバージョン: 0.1.0
- メンテナー: wsu2059q
- 最終更新: 2026-11-17
- 依存関係: `qrcode`、`pycryptodome`

## プラットフォームの位置づけ

**テンセント公式 iLink Bot API**（WeChat ClawBot ボットチャネル）に基づく WeChat 個人アカウント接続アダプター：QRコードスキャンによるバインド、トークンの自動書き戻し、ロングポーリングによる受信。公式のコンプライアントなチャネルであり、リバースエンジニアリングによるプロトコルではありません。機能範囲は WeChat 公式の開放内容に準じます。

## 接続とバインディング

- `token` 設定を空のままにした場合、アダプターの起動時にログイン用QRコードが出力されます（ターミナル上のASCIIアート + リンクによるフォールバック）。スマートフォンのWeChatでQRコードをスキャンして確認すると、バインディングが完了します
- **ダッシュボードパネルでのQRスキャン**（推奨）：アダプターは「アカウント追加ウィザード」に「WeChat QRスキャンログイン」拡張エリアを登録し、パネル内で直接QRコードをスキャンしてバインドできます（bilibiliアダプターのパネルQRスキャン規約に準拠）
- バインド成功後、`token` / `bot_user_id` / `base_url` はフレームワークのロスレスTOMLエンジンにより自動的に `config.toml` に書き戻されます（ユーザーのコメントは保持されます）。再起動時の再スキャンは不要です
- トークンが無効になった場合（ロングポーリングが401/403を返したとき）、ログには「token をクリアして再スキャン」と明示されます

### QRスキャンログインエンドポイント（サードパーティフロントエンドとの連携可能）

アダプターは起動時に `POST /wechatclaw/qr/start` と `POST /wechatclaw/qr/poll` を登録します：

- `qr/start`：QRコードを取得し、`{success, task_id, poll_token, qr_img}` を返します（`qr_img` はSVG data URI）
- `qr/poll`：リクエストには `task_id` + `poll_token` を含める必要があります（未認可のポーリング防止、欠落時は403を返します）。`{success, status}` を返し、status ∈ `pending` / `scan` / `done` / `timeout`
- `done` の時点で認証情報は自動的に設定へ書き込まれており、レスポンスには `account` が付属します

## 標準化の整合

イベントとレスポンスは [イベント変換標準](../standards/event-conversion.md) と [API レスポンス規範](../standards/api-response.md) に従います。

- メッセージイベントのトップレベルには標準の `message_id` が含まれます（公式の message_id を使用し、欠落時は client_id/seq にフォールバック）
- イベントの `id` にはアカウント次元が含まれ（`{bot_id}:{message_id}`）、冪等な重複排除とアカウント間の分離はフレームワークが処理します
- 送信は標準レスポンスを返します：`status` / `retcode` / `data` / `message_id` / `message` + トップレベルの `wechatclaw_raw`

### メッセージイベント

- イベントタイプ：`message` / `private`（公式チャネルは個人アカウントのダイレクトメッセージであり、グループチャット機能はありません）
- 受信メッセージセグメント：`text`、`image`、`voice`、`file`、`video`
- メディアセグメントはファイルをディスクに書き出しません：`wechatclaw_cdn`（CDN 記述 + キー）を保持し、`call_api("download_media")` により必要に応じてダウンロード・復号します

### コンテキストトークンと返信

プロトコルは返信に `context_token` の付与を要求します（受信したメッセージと共に配布されます）。アダプターはユーザーごとに最新のコンテキストをキャッシュします：

- イベントチェーン内の返信（`event.reply()` / `Send.To("user", ...)`）は自動的にそのユーザーのコンテキストを付与します
- **能動的なダイレクトメッセージ**はプロトコルの制限を受けます：会話コンテキストのないユーザーはプラットフォームに拒否される可能性があります（レスポンスの errcode でフィードバックされます）

## サポートされるメッセージ送信タイプ

| メソッド | 説明 | 公式 API |
|------|------|---------|
| `Text(text)` | テキストを送信（Markdown は自動的にプレーンテキストへフォールバック） | `sendmessage` |
| `Image(file)` | 画像を送信（URL/パス/base64:///bytes、自動暗号化アップロード） | `getuploadurl` + CDN |
| `Video(file)` | 動画を送信 | 同上 |
| `File(file)` | ファイルを送信 | 同上 |
| `Voice(file)` | 音声を送信（SILK エンコードのみ。その他の音声はファイルメッセージとしてフォールバック） | 同上 |
| `Reply(message_id)` | 引用返信（引用対象はこの会話で最後に受信したメッセージ） | `sendmessage` + ref_msg |

> `mention` / `at` セグメントは個人アカウントのダイレクトメッセージでは意味を持たないため、送信時にサイレントに無視されます。

## 拡張 API（call_api）

| エンドポイント | パラメータ | 説明 |
|------|------|------|
| `download_media` | `media`（受信メディアセグメントの `wechatclaw_cdn`） | ダウンロードして復号しディスクに保存、`data.path` でローカルパスを返す |
| `send_typing` | `user_id`、オプションで `status`（1=入力中 2=キャンセル） | 「入力中」ステータス（有効なセッションコンテキストが必要） |

## プラットフォームの制限

- ダイレクトメッセージのみ（公式チャンネルではグループチャットに対応していない）
- 一部の動画メッセージには復号鍵が欠落している場合がある（公式チャンネルの既知の問題）。該当するメディアはダウンロード不可
- 音声には SILK エンコーディングが必要（encode_type=6、24kHz）

## 設定リファレンス

| 設定項目 | デフォルト値 | 説明 |
|---|---|---|
| `token` | "" | 空欄のままにするとQRコードスキャンでログイン、連携後に自動的に書き戻されます |
| `bot_user_id` | "" | 公式アカウントID、連携後に自動的に書き戻されます |
| `base_url` | 公式デフォルト | APIベースURL、連携後に自動更新される場合があります |
| `login_timeout` | 300 | QRコードスキャンの待機時間（秒） |
| `poll_interval` | 1.0 | ロングポーリングのバッチ間隔（秒、サーバー側の1回のホールドは約35秒） |



### 花枫咖啡馆适配

# 花枫咖啡館（RockyChat）プラットフォーム機能ドキュメント

IdeauraAdapter は、花楓コーヒー館（RockyChat）プラットフォームの API を基に構築されたアダプターで、すべてのプラットフォーム機能モジュールを統合し、一貫したイベント処理およびメッセージ操作インターフェースを提供します。

---

## ドキュメント情報

- 対応モジュール: ErisPulse-Ideaura
- 対応モジュールバージョン: 4.3.2
- 維持者: ErisPulse
- 最終更新日: 2026-11-10

## 基本情報

- プラットフォーム概要: 花楓コーヒー館（RockyChat）は、リアルタイム通信プラットフォームです。
- アダプター名: IdeauraAdapter
- マルチアカウント対応: Bot Token による複数アカウントの設定が可能です。
- チェーン修飾子対応: `.At()`、`.AtAll()`、`.Reply()`、`.Command()` などのチェーン修飾メソッドがサポートされています。
- OneBot12 向け: OneBot12 形式のメッセージ送信が可能です。

## 標準化対応（4.3.2）

### イベントとアカウント

1. **イベント `self.account_id` の注入**: すべてのイベントは、そのイベントが発生したアカウント名を保持しており、マルチアカウント環境では `event.reply()` は自動的に該当アカウントで返信します。
2. **アカウント設定に `bot_id` オプションフィールドを追加**: `IdeauraAccountConfig` は `bot_id` をサポートし、アカウントに対応する Bot ユーザー ID を明示的に指定できます。
3. **友達申請イベントに標準 `request_id` を追加**: `friend_request` / `friend_event` イベントの最上位に `request_id`（`ideaura_request_id` と同じ値）が追加され、`event.approve()` / `event.reject()` で申請を承認・拒否できます。

友達申請処理の例:

```python
from ErisPulse.Core.Event import request

@request.on_request()
async def handle_friend_request(event):
    if event.get("platform") != "ideaura":
        return
    # event["request_id"] は ideaura_request_id と同じ値
    if event.get("detail_type") == "friend":
        await event.approve()    # 友達申請を承認
    # await event.reject()       # 友達申請を拒否
```

インターフェースの規約は SDK の規格に従います: [リクエストと承認アクションの規格](../standards/request-action-spec.md)。

### アクションとエラーコード規格

1. **標準アクション名を HTTP パスに転送しない**: `call_api` に未実装の標準アクション名（例: `get_self_info`）を渡した場合、HTTP パスに転送せず、明示的にエラーコード 10002 を返します。プラットフォームの HTTP パス呼び出しは `/api/` で始まる必要があります。
2. エラーコードが標準化されました（元の HTTP ステータスコード、`-1`、`34000` などの旧値はすべて削除）：

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（リクエスト異常、タイムアウトなど） |
| 34100 | プラットフォームエラー（元のレスポンスは `ideaura_raw` フィールドに保持） |
| 10002 | 対応していないアクション / メッセージセグメント（未実装の標準アクション、Face エモジセグメントなど） |

### Send 規格

- HTML メソッド名は `HTML`（`Html` は予約別名）
- `Face` セグメントは 10002 エラーコードを返し、警告ログを出力します。純文に降格して送信することはなく、無視されます。
- Raw_ob12 で未知のメッセージセグメントが見つかった場合は警告ログを出力し、すべてのセグメントが処理できない場合は 10002 を返します。

## v5 ファンタジア更新（4.1.0）

- **BaseConverter 継承**: 転換器の共通フィールドはフレームワークの build_base_event で構築されます。
- **spawn_background タスクの所属**: アカウント接続タスクは runtime.spawn_background を使用します。
- **フレームワークのソフト依存**: ErisPulse>=2.7.1 を実行時に検出し、警告を出力します。起動時にバージョンログを出力します。
- Request DSL クエリ式インターフェース（`Request(request_id)`）は延期されます。友達申請の承認はイベント `event.approve()` / `event.reject()` で処理できます（「標準化対応（4.3.2）」を参照）。

### 対応プラットフォーム機能

- **イベント**: メッセージ編集/撤回/転送/既読（ideaura_message_*）、友達申請（friend_request）、友達増減（friend_increase/decrease）、オンラインステータス（friend_online/offline）
- **送信**: Text / Image / Markdown / Raw_ob12（チェーン修飾子 Reply/At/AtAll）
- **友達申請承認**: 4.3.2 以降、イベント `event.approve()` / `event.reject()` で対応
- **未対応**: Api DSL（プラットフォーム REST インターフェースが公開された後に追加）、Request DSL クエリ式インターフェース

---

## 支援されるメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実現されます。例:

```python
from ErisPulse.Core import adapter
ideaura = adapter.get("ideaura")

await ideaura.Send.To("group", "chatroom").Text("Hello World!")
```

サポートされる送信タイプは以下の通りです:

- `.Text(text: str)`：テキストメッセージを送信します。
- `.Image(file, filename: str = None)`：画像メッセージを送信します。bytes/URL/ローカルパスをサポートします。
- `.Video(file, filename: str = None)`：動画メッセージを送信します。bytes/URL/ローカルパスをサポートします。
- `.File(file, filename: str = None)`：ファイルメッセージを送信します。bytes/URL/ローカルパスをサポートします。
- `.Voice(file, filename: str = None)`：音声メッセージを送信します（ファイルとして）。
- `.Face(face_id: str)`：エモジを送信します（4.3.2 以降**プラットフォームはサポートしていません**。retcode=10002 を返し、無視されます。テキストに降格することもありません）。
- `.Markdown(text: str)`：Markdown 形式のメッセージを送信します。
- `.HTML(html: str)`：HTML 形式のメッセージを送信します（`Html` は予約別名）。
- `.MergeForward(nodes, title="合併チャット記録")`：合併転送メッセージを送信します（`<details>` 折りたたみ HTML カードとしてレンダリングされます）。
- `.Edit(message_id: str, text: str, content_type: str = "text")`：既存のメッセージを編集します。
- `.Recall(message_id: str)`：メッセージを撤回します。

### チェーン修飾メソッド（組み合わせて使用可能）

チェーン修飾メソッドは `self` を返し、チェーンで呼び出すことができます。最終的な送信メソッドの前に呼び出す必要があります:

- `.At(user_id: str, name: str = None)`：指定ユーザーを@します。
- `.AtAll()`：全員を@します。
- `.Reply(message_id: str)`：指定メッセージに返信します。
- `.Command(command_id: str)`：Bot コマンドをトリガーします。送信メソッドと組み合わせて使用します（メッセージを指定されたコマンドとして送信します）。

### チェーン呼び出しの例

```python
# 基本送信
await ideaura.Send.To("user", user_id).Text("Hello")

# Bot コマンドのトリガー
await ideaura.Send.To("group", "chatroom").Command("550e8400-e29b-41d4-a716-446655440000").Text("/weather 北京")

# @ユーザー
await ideaura.Send.To("group", "chatroom").At("456").Text("@李四 你好")

# @複数ユーザー
await ideaura.Send.To("group", "chatroom").At("456").At("789").Text("@複数ユーザー")

# メッセージの返信
await ideaura.Send.To("group", "chatroom").Reply(msg_id).Text("返信メッセージ")

# 返信 + @
await ideaura.Send.To("group", "chatroom").Reply(msg_id).At("456").Text("返信して@")

# HTML 形式メッセージ
await ideaura.Send.To("group", "chatroom").HTML("<p>HTML メッセージ</p>")
```

### 異なるターゲットへの送信

```python
# チャットルームに送信
await ideaura.Send.To("group", "chatroom").Text("チャットルームメッセージ")

# トピックに送信
await ideaura.Send.To("group", "topic_id").Text("トピックメッセージ")

# プライベートメッセージ送信
await ideaura.Send.To("user", "user_id").Text("プライベートメッセージ")
```

### OneBot12 メッセージ対応

アダプターは OneBot12 形式のメッセージ送信をサポートし、跨プラットフォームのメッセージ互換性を確保します:

- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12 形式のメッセージを送信します。

```python
# OneBot12 形式メッセージの送信
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await ideaura.Send.To("user", user_id).Raw_ob12(ob12_msg)

# チェーン修飾子と組み合わせて使用
ob12_msg = [{"type": "text", "data": {"text": "返信メッセージ"}}]
await ideaura.Send.To("group", "chatroom").Reply(msg_id).Raw_ob12(ob12_msg)
```

> 未知のメッセージセグメントは警告ログを出力し、無視されます。すべてのメッセージセグメントが処理できない場合は、retcode=10002 を返します。

## 送信メソッドの戻り値

すべての送信メソッドは Task オブジェクトを返し、await で送信結果を取得できます。返り値は ErisPulse アダプターの標準化された返り値規格に従います:

```python
{
    "status": "ok",           // 実行状態
    "retcode": 0,             // 返り値コード（0 が成功、エラーコードは「標準化対応（4.3.2）」を参照）
    "data": {...},            // レスポンスデータ
    "self": {...},            // 自身の情報（user_id を含む）
    "message_id": "123456",   // メッセージID
    "message": "",            // エラーメッセージ
    "ideaura_raw": {...}      // 元のレスポンスデータ
}
```

## 特有のイベントタイプ

`platform=="ideaura"` の検査が必要です。

### 核心的な差異点

1. 特有のイベントタイプ:
    - メッセージ編集: ideaura_message_edit
    - メッセージ撤回: ideaura_message_recall
    - メッセージ転送: ideaura_message_forward
    - メッセージ既読: ideaura_message_read
    - 友達拒否: ideaura_friend_rejected
    - 友達オンライン: ideaura_friend_online
    - 友達オフライン: ideaura_friend_offline
    - ユーザー状態変更: ideaura_user_status_change
    - 転送メッセージセグメント: ideaura_forwarded
    - 編集マークセグメント: ideaura_edited
    - Markdownメッセージセグメント: ideaura_markdown
    - HTMLメッセージセグメント: ideaura_html
    - Bot コマンドメッセージセグメント: ideaura_command
2. 拡張フィールド:
    - すべての特有フィールドは `ideaura_` で始まります
    - 元のデータは `ideaura_raw` フィールドに保持されます
    - イベント `self.user_id` は現在のアカウントのユーザーIDを示し、`self.account_id` はアカウント名です

### メッセージ編集イベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_edit",
  "platform": "ideaura",
  "message_id": "メッセージID",
  "user_id": "編集者ID",
  "ideaura_new_content": "編集後の内容",
  "ideaura_updated_message": { ... },
  "ideaura_source_type": "chatroom/topic/private"
}
```

### メッセージ撤回イベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_recall",
  "platform": "ideaura",
  "message_id": "撤回されたメッセージID",
  "user_id": "撤回者ID",
  "group_id": "chatroom",
  "ideaura_source_type": "chatroom",
  "ideaura_recall_time": "撤回時間",
  "ideaura_is_self": false
}
```

### メッセージ転送イベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_forward",
  "platform": "ideaura",
  "message_id": "元のメッセージID",
  "user_id": "転送者ID",
  "ideaura_forward_to": "目的トピックID",
  "ideaura_original_message_id": "元のメッセージID",
  "ideaura_forwarded_message_id": "転送後の新しいメッセージID"
}
```

### メッセージ既読イベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_read",
  "platform": "ideaura",
  "message_id": "メッセージID",
  "ideaura_reader_id": "既読者ID",
  "ideaura_reader_name": "既読者のニックネーム"
}
```

### 友達オンラインイベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_online",
  "platform": "ideaura",
  "user_id": "友達ID",
  "user_nickname": "友達のニックネーム",
  "ideaura_friend_avatar": "アバターURL",
  "ideaura_presence_status": "online"
}
```

### 友達オフラインイベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_offline",
  "platform": "ideaura",
  "user_id": "友達ID",
  "ideaura_presence_status": "offline"
}
```

### ユーザー状態変更イベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_user_status_change",
  "platform": "ideaura",
  "user_id": "ユーザーID",
  "ideaura_status": "新しいステータス",
  "ideaura_previous_status": "前のステータス"
}
```

### 友達リクエストイベント

4.3.2 以降、最上位に標準 `request_id` フィールドが追加され、`ideaura_request_id` と同じ値です。`event.approve()` / `event.reject()` で承認できます:

```python
{
  "type": "request",
  "detail_type": "friend",
  "platform": "ideaura",
  "user_id": "リクエスト者ID",
  "user_nickname": "リクエスト者のニックネーム",
  "request_id": "リクエストID",
  "ideaura_request_id": "リクエストID",
  "ideaura_message": "認証メッセージ"
}
```

### 友達拒否イベント

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_rejected",
  "platform": "ideaura",
  "user_id": "拒否者ID",
  "user_nickname": "拒否者のニックネーム",
  "ideaura_request_id": "リクエストID",
  "ideaura_requester_id": "リクエスト発起者ID",
  "ideaura_requester_name": "リクエスト発起者のニックネーム"
}
```

### 転送メッセージセグメント (ideaura_forwarded)

転送メッセージを受け取った場合、メッセージセグメントのタイプは `ideaura_forwarded` です:

```json
{
  "type": "ideaura_forwarded",
  "data": {
    "forward_source_id": "1001",
    "original_message_id": "1001"
  }
}
```

| フィールド | タイプ | 説明 |
|------|------|------|
| `forward_source_id` | string | 転送元メッセージID |
| `original_message_id` | string | 元のメッセージID |

### Bot コマンドメッセージセグメント (ideaura_command)

ユーザーが Bot コマンドをトリガーした場合、メッセージセグメントのタイプは `ideaura_command` です:

```json
{
  "type": "ideaura_command",
  "data": {
    "command_id": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

| フィールド | タイプ | 説明 |
|------|------|------|
| `command_id` | string | コマンド UUID |

### イベント処理の例

```python
from ErisPulse.Core.Event import notice, message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "ideaura":
        # メッセージイベントを処理
        for segment in event.get("message", []):
            if segment.get("type") == "ideaura_forwarded":
                data = segment["data"]
                print(f"転送メッセージ、元ID: {data['forward_source_id']}")

@notice.on_notice()
async def handle_notice(event):
    if event.get_platform() != "ideaura":
        return

    detail_type = event.get("detail_type")

    if detail_type == "ideaura_message_edit":
        new_content = event.get("ideaura_new_content", "")
        print(f"メッセージが編集されました: {new_content}")

    elif detail_type == "ideaura_message_recall":
        message_id = event.get("message_id")
        print(f"メッセージが撤回されました: {message_id}")

    elif detail_type == "ideaura_friend_online":
        friend_name = event.get_user_nickname()
        print(f"友達がオンラインになりました: {friend_name}")

    elif detail_type == "ideaura_user_status_change":
        status = event.get("ideaura_status")
        print(f"ユーザーのステータスが変更されました: {status}")
```

## Event Mixin 拡張メソッド

アダプターは以下のプラットフォーム固有メソッドを登録しており、`platform == "ideaura"` の場合にのみ使用可能です:

| メソッド | 戻り値型 | 説明 |
|------|----------|------|
| `get_source_type()` | `str` | メッセージの送信元タイプ（`chatroom`/`topic`/`private`） |
| `get_sender_name()` | `str` | 送信者のニックネーム |
| `get_sender_avatar()` | `str` | 送信者のアバター URL |
| `is_sender_bot()` | `bool` | 送信者が Bot かどうか |
| `is_receiver_bot()` | `bool` | 受信者が Bot かどうか |
| `get_command_id()` | `str` | トリガーされた Bot コマンド ID（存在する場合、`ideaura_command_id`） |
| `get_command()` | `str` | `get_command_id()` の別名 |
| `get_topic_name()` | `str` | トピックの名前 |
| `get_message_type()` | `str` | メッセージのタイプ（normal/edited/forwarded/quoted） |
| `get_message_subtype()` | `str` | メッセージのサブタイプ（text/image/video/file/markdown/html） |
| `is_self_message()` | `bool` | 自分が送信したメッセージかどうか |

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "ideaura":
        return

    # トリガーされた Bot コマンド ID を取得（存在する場合）
    cmd_id = event.get_command_id()
    if cmd_id:
        print(f"コマンドを受け取りました: {cmd_id}")
```

---

## マルチアカウント設定

### 設定の説明

IdeauraAdapter は複数のアカウントを同時に設定および実行できます。**Bot Token** を使用した認証が必要です。

> [!WARNING]
> 4.0.1 以降**メールアドレス/パスワードによるログインは削除され、Bot Token でのみ対応**します。Bot Token は [MSCPO オープンプラットフォーム](https://open.mscpo.com/rockychat/bots) から取得する必要があります（`bot-token-` で始まります）。

```toml
# config.toml
# アカウント1
[IdeauraAdapter.accounts.default]
token = "bot-token-xxxxxx1"      # ロボット API Token（必須）
bot_id = ""                      # Bot ユーザーID（オプション、アカウントに対応する Bot を明示的に指定）
enabled = true                   # 有効かどうか（オプション、デフォルトはtrue）

# アカウント2
[IdeauraAdapter.accounts.bot2]
token = "bot-token-xxxxxx2"
bot_id = ""
enabled = true

# オプション: 自定義サーバーのアドレス
[IdeauraAdapter]
base_url = "https://api.mscpo.com/api/rockychat"
ws_url = "wss://api-cofe.allons-y.uk:3009/mqtt"
heartbeat_interval = 30
```

**設定項目の説明:**
- `token`: ロボット API Token（必須、`bot-token-` で始まる）
- `bot_id`: Bot ユーザーID（オプション、4.3.2 以降対応、アカウントに対応する Bot を明示的に指定）
- `enabled`: アカウントの有効性（オプション、デフォルトはtrue）

**グローバル設定項目:**
- `base_url`: API サーバーのアドレス（オプション、デフォルトは `https://api.mscpo.com/api/rockychat`）
- `ws_url`: WebSocket サーバーのアドレス（オプション、デフォルトは花楓コーヒー館の公式アドレス）
- `heartbeat_interval`: ハートビートの間隔（秒、オプション、デフォルトは30秒）

### Send DSL でアカウントを指定

`Using()` メソッドで送信するアカウントを指定できます:

```python
from ErisPulse.Core import adapter
ideaura = adapter.get("ideaura")

# アカウント名で送信
await ideaura.Send.Using("default").To("user", "user123").Text("Hello from account 1!")

# user_id で送信（自動的に対応するアカウントにマッチ）
await ideaura.Send.Using("456").To("group", "chatroom").Text("Hello from account 2!")

# 指定しない場合は最初に有効なアカウントを使用
await ideaura.Send.To("user", "user123").Text("Hello from default account!")
```

### イベントでのアカウント識別

受信されたイベントには自動的に対応するアカウント情報が含まれます（4.3.2 以降 `self.account_id` はアカウント名です）:

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "ideaura":
        account_id = event["self"]["account_id"]
        print(f"メッセージはアカウント: {account_id} から来ています")
```

---

## 拡張フィールドの説明

- すべての特有フィールドは `ideaura_` で始まり、標準フィールドとの衝突を避ける
- 元のデータは `ideaura_raw` フィールドに保持され、プラットフォームの完全な元のデータにアクセスできる
- `self.user_id` は現在ログインしているアカウントのユーザーIDを示し、`self.account_id` はアカウント名
- `ideaura_source_type`: メッセージの送信元タイプ（`chatroom`/`topic`/`private`）
- `ideaura_sender_name`: 送信者のニックネーム
- `ideaura_sender_avatar`: 送信者のアバターURL
- `ideaura_sender_is_bot`: 送信者がロボットかどうか
- `ideaura_is_self`: 自分が送信したメッセージかどうか（自己メッセージはフィルタリング済み）
- `ideaura_topic_name`: トピックの名前
- `ideaura_message_type`: メッセージのタイプ（normal/edited/forwarded/quoted）
- `ideaura_message_subtype`: メッセージのサブタイプ（text/image/video/file/markdown/html）

### ファイル処理の特性

- ファイルサイズ制限: 10MB（ダウンロードとローカル読み込みの両方に制限があります）
- 自動ファイルタイプ検出: ファイルの魔法のバイトで実際のタイプを検出します
- スマートなファイル名解析: `.bin`/`.dat`/`.tmp` などの意味のない拡張子は自動的に修正されます
- bytes、URL、ローカルパスの3種類のファイル入力方式をサポート
- URL ファイルは自動的にダウンロードされ、サーバーにアップロードされます

### 対応するファイルタイプ

魔法のバイトで自動検出されます:

| タイプ | 拡張子 |
|------|--------|
| 画像 | png, jpg, gif, webp |
| 動画 | mp4, avi, flv |
| 音声 | mp3, wav, ogg |
| ドキュメント | pdf, docx |

---

## 注意事項

1. API サーバーのデフォルトアドレスは `https://api.mscpo.com/api/rockychat`（`base_url` でカスタマイズ可能）です。WebSocket アドレス `wss://api-cofe.allons-y.uk:3009/mqtt` はプラットフォームの固有アドレスであり、アダプター名の変更に伴って変化しません。
2. アダプターは WebSocket 長接続を使用してイベントを受信し、自動再接続（固定5秒の遅延）をサポートします。
3. 自身が送信したメッセージ（`isSelf: true`）は自動的にフィルタリングされ、イベントが発生しません。
4. @全員（`AtAll()`）は管理者権限が必要です。
5. ファイルのアップロードサイズ制限は 10MB です。
6. 音声ファイルは `file` サブタイプとして送信されます（プラットフォームは独立した音声タイプを区別しません）。
7. エモジ（`Face()`）はプラットフォームでサポートされていないため、retcode=10002 を返し、無視されます（テキストに降格することもありません）。
8. プログラム終了時には `shutdown()` を呼び出してリソースを確実に解放してください。



### Sandbox 沙盒适配

# Sandbox プラットフォーム機能ドキュメント

SandboxAdapter は ErisPulse に組み込まれたサンドボックスアダプターで、ローカル開発とモジュールのデバッグに使用されます——実際のプラットフォームがなくてもメッセージの送受信をシミュレートできます。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.2.3
- メンテナー: ErisPulse
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：ローカルサンドボックス環境。仮想ユーザー/グループ、Web デバッグパネル、メッセージ永続化を提供
- アダプター名：SandboxAdapter
- プラットフォーム識別子：`sandbox`
- 単一アカウント設計（ローカルデバッグ用途）
- フレームワーク要件：ソフト依存 `ErisPulse>=2.7.1`（実行時に検出して通知、強制ではない）

## v5 パラダイム更新（4.1.0）

- **Api DSL 最小セット**：`get_self_info` / `get_status` / `get_version` / `get_supported_actions`
- **spawn_background タスク帰属**：ハートビートタスクは `runtime.spawn_background` を使用するように変更
- **フレームワークのソフト依存**：実行時に `ErisPulse>=2.7.1` を検出し、通知
- インポートパスを `Core.Bases`（BaseConfig）に更新

## 標準化への準拠（4.2.3）

レスポンス構造とエラーコードは [API レスポンス規範](../standards/api-response.md) に従います。

### HTML 送信メソッド

- `.Html(html: str)`：HTML メッセージを送信します（html チャネル経由で Web パネルにレンダリング）
- `.HTML(html: str)`：`.Html()` のエイリアス（標準 Send メソッドの命名と一貫性を保持）

### メタアクション（標準化済み）

標準メタアクションは標準レスポンスを返します：

| アクション | data の内容 |
|------|----------|
| `get_self_info` | `user_id`（設定された `self_id`）/ `user_name`（`sandbox`） |
| `get_status` | `good`（実行状態）/ `bots`（アカウントリスト） |
| `get_version` | `impl`（ErisPulse-SandboxAdapter）/ `version` / `onebot_version` |
| `get_supported_actions` | サポートされているアクション名のリスト |

```python
from ErisPulse import sdk
sandbox = sdk.adapter.get("sandbox")

result = await sandbox.Api.get_self_info()   # サンドボックスボットの識別情報
result = await sandbox.Api.get_status()
result = await sandbox.Api.get_version()
result = await sandbox.Api.get_supported_actions()
```

### リクエストイベント処理（Request stub）

サンドボックスは `type="request"` イベント（友人申請/グループ参加申請、`request_id` はシミュレートイベントから透過）を合成し、モジュールは標準的な方法で承認できます（完全な規範は [リクエスト操作規範](../standards/request-action-spec.md) を参照）：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    await event.approve()   # または event.reject()
```

アダプター側の Request DSL は**シミュレーションスタブ**です：`accept()` / `reject()` は `request_id` を検証し（欠落時はリクエスト操作系エラーコードである標準エラー `retcode=34001` を返します）、検証通過後は承認成功をシミュレートして標準の成功レスポンスを返します。これにより、下流での `approve()` / `reject()` フローの結合テストが容易になります。

### エラーコード規範

| retcode | 意味 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 10002 | 未サポート | プラットフォームに対応機能がない |
| 10003 | パラメーターエラー | パラメーターの欠落または無効 |
| 10006 | 無効なメッセージセグメントデータ | `MergeForward` ノードに有効なテキスト内容がない |
| 34001 | リクエストが存在しない | `Request.accept()/reject()` に `request_id` が欠落（リクエスト操作系） |

## 設定説明

```toml
[Sandbox]
self_id = "sandbox_bot"  # サンドボックスボットID
enable = true            # 有効にするかどうか
```

## 使用説明

- サンドボックスは仮想ユーザーとグループを提供し、モジュールは実際のプラットフォームと同様にメッセージの送受信が可能
- Web デバッグパネルからメッセージを手動で送信し、モジュールの処理ロジックをトリガーできる
- メッセージデータは永続化ストレージ（`sdk.storage`）に保存され、再起動後も復元可能

## サポートされるメッセージ送信タイプ

すべての送信メソッドはチェーン構文で実装されています。例：

```python
from ErisPulse import sdk
sandbox = sdk.adapter.get("sandbox")

await sandbox.Send.To("private", "user1").Text("Hello")
await sandbox.Send.To("group", "group1").Markdown("**太字**")
```

サポートされる送信タイプは以下の通りです：

| メソッド | 説明 |
|------|------|
| `.Text(text)` | テキストメッセージを送信 |
| `.Image(file, summary=None)` | 画像を送信 |
| `.Face(face_id)` | 表情を送信 |
| `.Record(file, magic=False)` | 音声を送信 |
| `.Voice(file)` | 音声を送信（audio チャンネル） |
| `.Video(file)` | 動画を送信 |
| `.File(file, filename=None)` | ファイルを送信 |
| `.Html(html)` / `.HTML(html)` | HTML メッセージを送信（後者はエイリアス） |
| `.Markdown(markdown)` | Markdown メッセージを送信 |
| `.Json(json_data)` | JSON カードメッセージを送信 |
| `.Xml(xml_data)` | XML カードメッセージを送信 |
| `.Music(platform, id, title=None)` | 音楽メッセージを送信 |
| `.Share(url, title, content=None, image=None)` | リンク共有を送信 |
| `.Location(lat, lon, title=None, content=None)` | 位置情報メッセージを送信 |
| `.Dice()` | サイコロを送信 |
| `.Rps()` | じゃんけんを送信 |
| `.Poke(user_id, type="poke")` | つつき（Poke） |
| `.Recall(message_id)` | メッセージの取り消しをシミュレート |
| `.MergeForward(nodes, title="チャット履歴を統合")` | 統合転送メッセージを送信（`<details>` 折りたたみ HTML カードとしてレンダリングされ、html チャンネルで送信されます）。モジュールの統合転送ロジックの検証に使用されます |
| `.Raw_ob12(message)` | OneBot12 の生のメッセージセグメントを送信（純粋な node リストは自動的に統合転送へルーティングされ、混合リストの node セグメントはプレーンテキストにダウングレードされます） |

`At` / `AtAll` / `Reply` 修飾子は、フレームワークの SendDSL 基底クラスによって提供されます。



### Terminal 终端适配

# Terminal プラットフォーム機能ドキュメント

TerminalAdapter はコマンドライン端末アダプターです。端末そのものがチャットセッションとなり、モジュールロジックをローカルで素早くデバッグするために使用されます。

---

## ドキュメント情報

- 対応モジュールバージョン: 1.2.2
- メンテナー: ErisPulse
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：ローカルのコマンドラインをチャットセッションとして扱い、stdin の入力をメッセージとし、モジュールの応答をターミナルに直接出力する
- アダプター名：TerminalAdapter
- プラットフォーム識別子：`terminal`
- シングルアカウント設計（ローカルデバッグ向け）
- フレームワーク要件：ソフト依存 `ErisPulse>=2.7.1`（実行時に検出して通知するのみ、強制ではない）

## 設定の説明

```toml
[Terminal]
bot_id = "terminal_bot"    # Bot のユーザー ID
bot_name = "TerminalBot"   # Bot のニックネーム
user_id = "terminal_user"  # シミュレートされたユーザーの ID（Bot と会話するエンドユーザー）
user_name = "User"         # シミュレートされたユーザーのニックネーム
prompt = "> "              # 入力プロンプト
reply_prefix = "[Bot] "    # Bot の返信の行プレフィックス（空の場合はプレフィックスを付けない）
echo_input = false         # ユーザー入力をエコー表示するかどうか（パイプ入力の場合に有効化）
```

## v5 パラダイム更新（1.1.0）

- **spawn_background タスクの帰属**：stdin 読み取りループを `runtime.spawn_background` を使用するように変更
- **フレームワークのソフト依存**：実行時に `ErisPulse>=2.7.1` を検出して通知し、起動時にバージョンログを出力

## 標準化対応（1.2.2）

レスポンス構造とエラーコードは [API レスポンス仕様](../standards/api-response.md) に従います。

### メッセージイベントへの message_id 補完

stdin メッセージイベントにトップレベルの標準 `message_id` フィールド（uuid により生成）が補完され、モジュールはターミナルメッセージを安定して参照して返信・重複排除を行えるようになりました。

### Send の BaseAdapter.Send 継承

`Send` はフレームワークの `BaseAdapter.Send` を継承し、**標準修飾子チェーン（`At` / `AtAll` / `Reply` など）が有効になります**。修飾セグメントとテキストセグメントがまとめてレンダリングされて出力されます。`node`（統合転送）セグメントはプレーンテキストの原文出力に縮退されます（内容は失われません）。

### メタアクションの補完

標準メタアクションが補完され、標準レスポンスを返します：

| アクション | data の内容 |
|------|----------|
| `get_status` | `enabled`（実行状態）/ `boot_time`（起動タイムスタンプ） |
| `get_version` | `impl`（TerminalAdapter）/ `version` / `onebot_version` |
| `get_supported_actions` | サポートされているアクション名のリスト |

```python
from ErisPulse import sdk
terminal = sdk.adapter.get("terminal")

result = await terminal.Api.get_status()
result = await terminal.Api.get_version()
result = await terminal.Api.get_supported_actions()
result = await terminal.Api.get_self_info()    # user_id/user_name
result = await terminal.Api.get_user_info("terminal_user")
result = await terminal.Api.get_friend_list()
```

### delete_message の機能縮退セマンティクス修正

ターミナルにはメッセージ撤回機能がないため、`delete_message` は「成功を返す」から**機能縮退の標準セマンティクス**に修正されました——`retcode=10002`（サポートされていない操作）を返し、モジュールはこれに基づいて縮退を判定できます。

### エラーコード仕様

| retcode | 意味 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 10002 | サポートなし | グループ操作、メッセージ撤回、未実装の標準アクション |

## 使用方法

```python
# モジュールは通常どおりメッセージを監視するだけで構いません
from ErisPulse.Core.Event import message

@message.on_message()
async def handle(event):
    if event.get("platform") == "terminal":
        await event.reply("受信：" + event.get_text())
```

- ターミナルに入力されたテキストがそのままユーザーメッセージとなり、複数行（空行で終了）に対応しています
- イベント構造の例（stdin メッセージ）：

```json
{
  "id": "<uuid>",
  "time": 1700000000,
  "message_id": "<uuid>",
  "type": "message",
  "detail_type": "private",
  "platform": "terminal",
  "self": {"platform": "terminal", "user_id": "terminal_bot", "user_name": "TerminalBot"},
  "user_id": "terminal_user",
  "message": [{"type": "text", "data": {"text": "入力内容"}}],
  "alt_message": "入力内容",
  "terminal_raw": {"text": "入力内容"},
  "terminal_raw_type": "stdin_line"
}
```

- 送信例（修飾子チェーンが使用可能）：

```python
terminal = sdk.adapter.get("terminal")

await terminal.Send.To("private", "terminal_user").Text("Hello")
await terminal.Send.To("private", "terminal_user").At("terminal_user").Text("修飾子付きメッセージ")
await terminal.Send.To("private", "terminal_user").Raw_ob12([
    {"type": "text", "data": {"text": "OneBot12 セグメント"}}
])
```

- 開発時にモジュールのロジックを素早く検証するのに適しており、実際のプラットフォームへの接続は不要です



### 平台文档维护说明

# ドキュメントの保守に関する説明

このドキュメントは、各アダプタ開発者が保守しており、OneBot12 標準との差異や拡張機能を説明するために使用されます。
アダプタ開発者は、新バージョンをリリースする際に、このドキュメントも同時に更新してください。

## 更新要件

1. プラットフォーム固有の送信方法とパラメータを正確に記述すること  
2. OneBot12 標準との差異点を詳細に説明すること  
3. 明確なコード例とパラメータの説明を提供すること  
4. ドキュメントのフォーマットを統一し、ユーザーが見つけやすいようにすること  
5. バージョン情報とメンテナの連絡先をタイムリーに更新すること

## ドキュメント構造規格

### 1. 基本情報部分
各プラットフォーム機能ドキュメントには、以下の基本情報が含まれている必要があります。
```markdown
# プラットフォーム名アダプタドキュメント

アダプタ名: [アダプタクラス名]
プラットフォーム紹介: [プラットフォームの簡単な紹介]
サポートするプロトコル/APIバージョン: [具体的なプロトコルまたはAPIバージョン]
メンテナ: [メンテナの氏名/チーム名]
対応モジュールバージョン: [バージョン番号]
```

### 2. 支持するメッセージ送信タイプ
すべてのサポートする送信メソッドとそのパラメータを詳細に記述します。
```markdown
## 支持するメッセージ送信タイプ

すべての送信メソッドは、メソッドチェーン構文で実現されます。たとえば:
[コード例]

サポートする送信タイプは以下の通りです。
- メソッド1: 説明
- メソッド2: 説明
- ...

### パラメータの説明
| パラメータ | 型 | 説明 |
|------|------|------|
| パラメータ名 | 型 | 説明 |
```

### 3. 特有のイベントタイプ
プラットフォーム固有のイベントタイプとその形式を詳細に説明します。
```markdown
## 特有のイベントタイプ

[プラットフォーム名]のイベントはOneBot12プロトコルに変換され、標準フィールドはOneBot12プロトコルに完全に準拠しますが、以下の違いがあります。

### 核心的な違い
1. 特有のイベントタイプ:
   - イベントタイプ1: 説明
   - イベントタイプ2: 説明
2. 拡張フィールド:
   - フィールドの説明

### 特殊フィールドの例
[JSON例]
```

### 4. 拡張フィールドの説明
```markdown
## 拡張フィールドの説明

- すべての固有フィールドは、`[platform]_` という接頭辞で識別されます
- 元のデータは、`[platform]_raw` フィールドに保持されます
- [その他の特殊フィールドの説明]
```

### 5. 設定オプション（該当する場合）
```markdown
## 設定オプション

[プラットフォーム名]アダプタは以下の設定オプションをサポートします。

### 基本設定
- 設定項目1: 説明
- 設定項目2: 説明

### 特殊設定
- 特殊設定項目1: 説明
```

## 内容作成規格

### コード例の規格
1. すべてのコード例は実行可能な完全な例でなければなりません。
2. 標準的なインポート方法を使用してください：
```python
from ErisPulse.Core import adapter
[アダプタのインスタンス] = adapter.get("[アダプタ名]")
```
3. 複数の使用シナリオの例を提供してください。

### ドキュメント形式の規格
1. 標準的なMarkdown形式を使用してください。
2. タイトルの階層が明確で、最大4段階のタイトルを使用してください。
3. テーブルは標準的なMarkdownテーブル形式を使用してください。
4. コードブロックには適切な言語識別子を使用してください。

### バージョン更新の説明
ドキュメントを更新するたびに、ドキュメントの最上部にバージョン情報を更新してください：
```markdown
## ドキュメント情報

- 対応モジュールバージョン: [新しいバージョン番号]
- メンテナー: [メンテナー情報]
- 最終更新日: [日付]
```

## 質量チェックリスト

ドキュメントの更新を提出する前に、以下の内容を確認してください：

- [ ] ドキュメントの構造が規格要件に準拠している
- [ ] すべてのコード例が正常に実行できる
- [ ] パラメータの説明が完全かつ正確である
- [ ] イベント形式の例が実際の出力に合致している
- [ ] リンクと引用が正しく無誤である
- [ ] 文法とスペルに誤りがない
- [ ] バージョン情報が更新されている
- [ ] メンテナー情報が正確である

## 参考文書

一貫性を確保するために、以下の文書を参考にしてください：

- [OneBot12標準文書](https://12.onebot.dev/)
- [ErisPulseの基本概念](../getting-started/basic-concepts.md)
- [イベント変換標準](../standards/event-conversion.md)
- [APIレスポンス規格](../standards/api-response.md)
- [その他のプラットフォームアダプタ文書](./)

## 貢献フロー

1. [ErisPulse](https://github.com/ErisPulse/ErisPulse) リポジトリを Fork する
2. `docs/platform-features/` ディレクトリ内で対応するプラットフォームのドキュメントを変更する
3. ドキュメントが上記の規格要件に準拠していることを確認する
4. Pull Request を送信し、変更内容を詳しく説明する

ご質問がある場合は、関連するアダプタのメンテナに連絡するか、プロジェクトの Issues で質問してください。

