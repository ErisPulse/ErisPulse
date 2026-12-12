# エラー体系とキャッチガイド

> [!NOTE]
> **L1 核心必読**——「読むべき順」の5つの核心ドキュメントの1つ、モジュール開発に必須。

ErisPulse のすべてのカスタムエラーは `ErisPulseError` を継承しており、下位ライブラリのエラー（aiohttp、aiomysql など）はフレームワーク内でキャッチされ、対応する ErisPulse エラーに変換されます。業務コードは**下位ライブラリのエラー型に依存する必要はありません**。

{!--< tips >!--}
1. 広く網羅したい場合：`ErisPulseError`（すべてのフレームワークエラーの基底クラス）をキャッチ
2. 精度よく処理したい場合：モジュールごとにキャッチ（例：`ModuleCallTimeoutError`、`StorageOperationError`、`StorageUnreachableError`）
3. ストレージの書き込み操作が失敗した場合**デフォルトで** `StorageOperationError`（2.12 以降）をスローします。接続レベルで unreachable の冷却期間は即座に失敗し、`False / None / default` を返します。接続状態の変化は `storage.unreachable` / `storage.recovered` イベントをサブスクライブしてください。
{!--< /tips >!--}

## エラー概要

```text
ErisPulseError                      # すべてのフレームワークエラーの基底クラス
├── ClientError                     # HTTP/WS クライアントリクエストエラーの基底クラス（Core/client）
│   ├── ClientConnectionError       # 接続層エラー：DNS 解析失敗、接続拒否、ネットワーク不可達
│   ├── ClientTimeoutError          # リクエストタイムアウト
│   └── HTTPStatusError             # HTTP ステータスコードエラー（例：4xx/5xx かつ raise_for_status）
├── WebSocketError                  # WebSocket エラーの基底クラス（Core/client の WS 接続）
│   └── WebSocketDisconnect         # WebSocket 接続切断（サーバー/クライアント共通）
├── ConnectionRegistryError         # 接続レジストリエラーの基底クラス（Core/connections、2.10+）
│   ├── ConnectionNotFoundError     # 接続が存在しない/既に切断・登録解除（connections.get/close）
│   └── ConnectionPermissionError   # owner 以外が他人の接続を閉じる（閉じる権限は作成者に帰属）
├── StorageError                    # ストレージエラーの基底クラス（Core/storage）
│   ├── StorageOperationError       # ストレージ操作実行失敗（2.12 以降、書き込みパスはデフォルトでスロー）
│   └── StorageUnreachableError     # ストレージバックエンドが不可達（プール作成のリトライが尽きた：データベース不可達/認証情報エラー）
├── FileError                       # ファイルリソースエラーの基底クラス（Core/file、2.13+）
│   └── FileNotFoundError           # ファイルが存在しない（file_id が登録されていない/既にクリーンアップ済み、またはアップロード元のパスが存在しない）
├── InteractionError                # 交互会話エラーの基底クラス（Core/Event/interaction）
│   ├── InteractionCancelled        # 保留中の待機/リースがキャンセルされた（wait_reply 上層は None を返す）
│   └── SessionOccupiedError        # 会話の排他リースが占有されている（hold() で取得に失敗）
├── ModuleError                     # モジュールシステムエラーの基底クラス（Core/module）
│   └── ModuleCallError             # モジュール間呼び出しエラーの基底クラス
│       ├── ModuleNotAvailableError # 目標モジュールが登録されていない/有効化されていない/初期化に失敗した（遅延ロードアクセス含む）
│       ├── ServiceNotProvidedError # 目標モジュールがそのサービスを宣言していない（meta.services ホワイトリスト外）
│       └── ModuleCallTimeoutError  # 呼び出されたメソッドの実行がタイムアウトした（デフォルト 30s）
├── ShadowError                     # シャドウモジュールエラーの基底クラス（Core/shadow）
│   ├── ShadowStateError            # 状態が満たされない：目標がロードされていない/既にアクティブなシャドウがある/シャドウがバインドされていない（start/dismiss）
│   ├── ShadowSourceError           # シャドウソースが利用できない：パスが存在しない/ローダーが欠落/ロードに失敗（start）
│   └── ShadowPromoteError          # 転正に失敗：シャドウが登録されていない/ロードされていない/ローダーにスナップショットがない/再ロードに失敗（promote）
└── StrictModeError                 # ストリクトモードの致命的な違反（起動プロセスを中止、loaders/strict）
```

## 構造化属性

エラーをキャッチした後、構造化属性を読み取ることができます（メッセージテキストを解析する必要はありません）：

| エラー | 属性 |
|------|------|
| `ClientError`（含む子クラス） | `.url` リクエスト URL、`.method` リクエストメソッド、`.attempts` 既に試行回数（リトライが尽きた場合） |
| `HTTPStatusError` | `.status` ステータスコード、`.message` レスポンスメッセージ |
| `WebSocketDisconnect` | `.code` 閉じコード、`.reason` 閉じ理由 |
| `ConnectionNotFoundError` | `.connection_id` 検索された接続 id |
| `ConnectionPermissionError` | `.connection_id` 目標接続 id、`.owner` 接続の所有者 |
| `StorageUnreachableError` | `.backend` バックエンド名（sqlite/mysql/postgres）、`.cooldown` クールダウン秒数 |
| `StorageOperationError` | `.operation` 操作名（set/delete/clear/set_multi/transaction_begin）、`.key` 操作キー |
| `FileNotFoundError` | `.file_id` 検索されたファイル ID またはソースパス |
| `ModuleCallError`（含む子クラス） | `.module` 目標モジュール名、`.method` 目標メソッド名 |
| `ModuleCallTimeoutError` | `.module/.method` を継承、さらに `.timeout` タイムアウト時間（秒） |
| `InteractionCancelled` | `.reason` キャンセル理由、`.wait_key` 会話キー |
| `SessionOccupiedError` | `.wait_key` 会話キー、`.owner` 占有者 |
| `StrictModeError` | `.violations` 違反記録リスト |

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await sdk.client.post(url, json=payload)
except ClientError as e:
    print(f"リクエスト失敗 {e.method} {e.url}、合計 {e.attempts} 回試行: {e}")
```

## 各エラーの説明と発生場所

### Client 系列 — `Core/client.py` / `Core/Bases/client.py`

`sdk.client` / HTTP クライアントと WebSocket クライアントがリクエストを発行する際にスローされます：

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `ClientError` | リクエストラッパー層 | 他のクライアントエラー（下位の aiohttp エラーは変換済み） |
| `ClientConnectionError` | 接続確立段階 | 目標サービスが不可達、DNS 失敗、接続拒否 |
| `ClientTimeoutError` | リクエスト実行段階 | リクエストタイムアウト時間を超過 |
| `HTTPStatusError` | `raise_for_status()` | レスポンスステータスコードが 4xx/5xx |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket 系列 — `Core/client.py`（`send` / `receive`）

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `WebSocketError` | WS 受信/送信メソッド | 接続が閉じられている、想定外のメッセージタイプを受け取った、下位の WS エラー |
| `WebSocketDisconnect` | WS 受信/送信メソッド | 対向が正常に接続を切断した（フレームワークは自動的に再接続します） |

### 接続レジストリ系列 — `Core/connections.py`（2.10+）

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | 接続 id が存在しない、または既に切断・登録解除済み |
| `ConnectionPermissionError` | 非 owner が `conn.close()` を呼び出す | 跨モジュールで他人の接続を閉じる（送信とグループ分けは制限されない） |

### Storage 系列 — `Core/storage` / `Core/Bases/sql_base.py`

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `StorageError` | ストレージ層 | ストレージ関連のエラーの基底クラス |
| `StorageOperationError` | KV 書き込みパス / トランザクション開始（2.12 以降） | 書き込みロック競合タイムアウト / SQL エラー / 制約違反 / トランザクション開始タイムアウト——**デフォルトでスロー** |
| `StorageUnreachableError` | プール作成段階 | データベースが不可達 / 認証情報エラー / ネットワーク隔離、リトライが尽きた |

> **ストレージ操作の失敗の意味（2.12 以降、階層化）**：
> - **書き込みパスの実行失敗はデフォルトで** `StorageOperationError`（`aset` / `adelete` / `aclear` / `set_multi` および同期ブリッジの同パス）をスローします——ストレージが可达でも書き込みに失敗した場合、データが書き込まれていないため、静かに返すと呼び出し元がデータの損失に気づかない可能性があります。重要な書き込み操作は try/except でラップし、補償処理を行う必要があります。
> - **接続レベルでの不可達**（クールダウン期間は即座に失敗）は `False` / `None` / `default` を返します（フレームワークの耐性の意味）。通常、業務コードは `StorageUnreachableError` をキャッチすることはありません。実行時に接続状態を感知するには、ライフサイクルイベント `storage.unreachable` / `storage.recovered` をサブスクライブしてください（[ライフサイクルイベント](lifecycle.md#ストレージ接続状態)を参照）。
> - **トランザクション開始が 30s を超える**場合、`StorageOperationError`（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`）をスローします——並列で長時間のトランザクションが無限に待つのはフレームワークの欠陥であり、観測可能である必要があります。

接続失敗の動作は[ストレージバックエンド → 接続失敗の動作](storage-backends.md#接続失敗の動作)を参照してください。

### File 系列 — `Core/file.py`（2.13+）

`sdk.file`（FileManager）と `adapter.Api.upload_file / get_file` のフレームワークデフォルト実装がスローします。Api DSL で呼び出す場合はエラーは標準の失敗応答（10001 / 10004 / 34600）に変換されます。業務コードは `sdk.file` を直接使用する場合にのみキャッチする必要があります：

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` | バックエンドが無効 / URL ダウンロード失敗 / SHA256 チェックサム不一致 / 書き込み失敗 / 単ファイルの容量超過 / フレームワーク外の id |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id が登録されていない、または容量超過で淘汰された、TTL が期限切れでクリーンアップ済み。アップロード元のパスが存在しない |

```python
from ErisPulse.Core import FileError, FileNotFoundError

try:
    info = await sdk.file.resolve(file_id, "data")
except FileNotFoundError:
    ...  # リソースが期限切れまたは淘汰された
except FileError as e:
    ...  # ダウンロード / チェックサム / 書き込み失敗
```

### Interaction — `Core/Event/interaction.py`

`wait_reply` / 会話リース / アラームタイマー関連：

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `InteractionError` | 交互会話層 | 交互会話エラーの基底クラス |
| `InteractionCancelled` | 保留中の待機がキャンセルされた時 | ウェイト future に設定される（待機側がキャッチして `.reason` を取得可能） |
| `SessionOccupiedError` | `hold()` リース取得に失敗した時 | 会話が他の所有者によって占有されている（`.owner` で占有者を確認可能） |

キャンセルされた場合（モジュールのアンロード / プラットフォームの停止 / 同一会話の新しい待機が置き換えられる）には、`wait_reply` は**エラーをスローせず** `None` を返します（`InteractionCancelled` は内部で変換されます）。キャンセルの原因を区別したい場合は、直接キャッチしてください。

### Module 系列 — `Core/module.py`（`sdk.module.call`）

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `ModuleError` | モジュールシステム | モジュールシステムエラーの基底クラス |
| `ModuleCallError` | `module.call()` | モジュール間呼び出しエラーの基底クラス |
| `ModuleNotAvailableError` | `module.call()` / 遅延ロード属性アクセス | 目標が登録されていない / 有効化されていない / 初期化に失敗した |
| `ServiceNotProvidedError` | `module.call()` | 目標の `meta.services` ホワイトリストにそのメソッドが宣言されていない |
| `ModuleCallTimeoutError` | `module.call()` | 呼び出されたコルーチンがタイムアウト時間（デフォルト 30s）を超えた |

「目標モジュールが利用できない」が、異なるアクセス経路でのエラーの種類：

| アクセス経路 | エラー |
|----------|------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError`（型付き） |
| `sdk.module.X.attr`（初期化失敗後の遅延ロード属性アクセス） | `ModuleNotAvailableError` |
| `sdk.module.X`（モジュールが有効化されていないときの属性アクセス） | `AttributeError`（Python の属性慣例、hasattr はこの意味に依存） |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # 目標モジュールが存在しない / 有効化されていない
except ServiceNotProvidedError:
    ...  # 目標モジュールがそのサービスを提供していない
```

### Shadow 系列 — `Core/shadow.py`（シャドウモジュール）

| エラー | 発生場所 | 代表的な場面 |
|------|----------|----------|
| `ShadowError` | シャドウモジュールメカニズム | シャドウエラーの基底クラス（すべてのシャドウエラーを統一的にキャッチ） |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | 目標がロードされていない / 既にアクティブなシャドウがある / シャドウがバインドされていない |
| `ShadowSourceError` | `shadow_start()` | ソースパスが存在しない / プラグインローダーが欠落 / ソースからロード可能なクラスがない / 装載に失敗した |
| `ShadowPromoteError` | `promote_shadow()` | シャドウが登録されていない / ロードされていない / ローダーがスナップショットをサポートしていない / 転正再ロードに失敗した |

### フレームワーク内部パラメータ検証（ValueError）

ストレージクエリビルダーのパラメータ検証（空の列型、`Insert` が dict でない、不安全な列型など）は標準の `ValueError` をスローします——これは**開発時のコードエラー**です。通常の業務コードはキャッチするべきではなく、呼び出しを修正する必要があります。

アダプターの標準アクションが失敗した場合**エラーはスローされません**：`retcode` を持つ応答辞書を返します（プロトコルの意味、例：`retcode=10002` はアクションが実装されていないことを示す）——これは client 層の「失敗は `ClientError` をスローする」並行のエラー経路であり、アダプター開発時には両方を処理する必要があります。

## キャッチの提案

```python
from ErisPulse.Core import ErisPulseError  # 基底クラスは Core から集約インポートされています

try:
    ...
except ErisPulseError as e:
    ...  # すべてのフレームワークカスタムエラーを網羅
```

- モジュール開発：必要に応じて精確にキャッチ（上表参照）、最上層では `ErisPulseError` で網羅
- エラーはすべて `ErisPulse.Core` から集約インポートされています（`SessionOccupiedError` / `InteractionCancelled` / `StrictModeError` も含む）、`ErisPulse.Core.Bases.errors` からインポートすることも可能です
- 完全な定義は `src/ErisPulse/Core/Bases/errors.py` を参照

## ログのノイズ折りたたみ

長期稼働するプロセスが停止（またはバックグラウンドループがキャンセルされた）際に、イベントループはしばしば `Task was destroyed but it is pending!` などの解釈器のノイズを多数出力します。フレームワークは**同様のノイズを折りたたむ**仕組みを内蔵しています：2 秒のウィンドウ内の同種のメッセージは TRACE に降格され、合計数が付与され、1 回のみ出力され、末尾に「（他 N 回の同種のメッセージが折りたたまれました）」と表示されます。これは意図的なノイズ低減です——折りたたみの末尾が表示されたからといって、フレームワークが実際のエラーを無視したわけではありません。業務エラー（上表の各エラー）は通常通り完全に出力されます。折りたたみは解釈器の終了ノイズに限定され、業務エラーは影響を受けません。どのレベルのエラーを記録するべきか、どのエラーを降格・折りたたむべきかは、[エンジニアリングの堅牢性ルール・エラー記録の分類](../styleguide/engineering.md#1-エラー記録の分類)に従います。

## 関連ドキュメント

トラブルシューティングの意図に応じて選択：

- **ストレージ操作が `False` / `None` を返し、接続状態を知りたい** → [ストレージバックエンド・接続失敗の動作](storage-backends.md#接続失敗の動作)、または [storage.unreachable / storage.recovered イベントのサブスクライブ](lifecycle.md#ストレージ接続状態)
- **`wait_reply` が `None` を返し、何によってキャンセルされたかを知りたい** → [交互会話システム](interaction.md)（キャンセル原因の対照表）
- **`module.call` がモジュール呼び出しエラーをスロー** → [モジュール間通信](module-communication.md)
- **接続 / WebSocket がエラー** → [ネットワーククライアント](client.md)（ClientError 体系）と[接続プールとブロードキャスト](connections.md)（接続レジストリエラー）