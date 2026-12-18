# 異常体系とキャッチガイド

> [!NOTE]
> **L1 核心必読**——「読むべき順序」の5つの核心ドキュメントの1つ、モジュール開発に必須。

ErisPulse のすべての独自例外は `ErisPulseError` を継承しており、aiohttp、aiomysql などの下層ライブラリの例外は、フレームワーク内部でキャッチされ、対応する ErisPulse の例外に変換されます。業務コードは**下層ライブラリの例外型に依存する必要はありません**。

{!--< tips >!--}
1. 幅広く対応したい場合：`ErisPulseError` をキャッチ（すべてのフレームワーク例外の基底クラス）
2. 精密に処理したい場合：モジュールごとにキャッチ（例：`ModuleCallTimeoutError`、`StorageOperationError`、`StorageUnreachableError`）
3. ストレージの書き込み操作が失敗した場合、**デフォルトで** `StorageOperationError` がスローされます（2.12 以降）。接続レベルで不可達の冷却期間中は、即座に失敗し `False / None / default` を返します。接続状態の変化は `storage.unreachable` / `storage.recovered` イベントをサブスクライブすることで監視できます。
{!--< /tips >!--}

## 異常の概要

```text
ErisPulseError                      # すべてのフレームワーク例外の基底クラス
├── ClientError                     # HTTP/WS/SSE クライアント要求例外の基底クラス（Core/client）
│   ├── ClientConnectionError       # 接続層のエラー：DNS 解析失敗、接続拒否、ネットワーク不可達
│   ├── ClientTimeoutError          # 要求タイムアウト
│   ├── HTTPStatusError             # HTTP ステータスコードエラー（例：4xx/5xx かつ raise_for_status）
│   └── WebSocketError              # WebSocket 例外の基底クラス（Core/client の WS 接続）
│       ├── WebSocketDisconnect     # WebSocket 接続切断（サーバー/クライアント共通）
│       └── WebSocketHandshakeError # WebSocket ハンドシェイク失敗（status / url）
├── ConnectionRegistryError         # 接続レジストリ例外の基底クラス（Core/connections、2.10+）
│   ├── ConnectionNotFoundError     # 接続が存在しない/既に切断・登録解除（connections.get/close）
│   └── ConnectionPermissionError   # 作成者以外が他人の接続を閉じる（権限は作成者に帰属）
├── StorageError                    # ストレージ例外の基底クラス（Core/storage）
│   ├── StorageOperationError       # ストレージ操作実行失敗（2.12 以降、書き込みパスはデフォルトでスロー）
│   └── StorageUnreachableError     # ストレージバックエンドが不可達（プール作成のリトライが尽きる：データベース不可達/資格情報エラー）
├── FileError                       # ファイルリソース例外の基底クラス（Core/file、2.13+）
│   └── FileNotFoundError           # ファイルが存在しない（file_id が登録されていない/既にクリーンアップ済み、またはアップロード元のパスが存在しない）
├── InteractionError                # 交互会話例外の基底クラス（Core/Event/interaction）
│   ├── InteractionCancelled        # 保留中の待機/リースがキャンセルされた（wait_reply 上層は None を返す）
│   └── SessionOccupiedError        # 会話の排他リースが占有されている（hold() での取得失敗）
├── ModuleError                     # モジュールシステム例外の基底クラス（Core/module）
│   └── ModuleCallError             # モジュール間呼び出し例外の基底クラス
│       ├── ModuleNotAvailableError # 目標モジュールが登録されていない/未有効化/初期化失敗（遅延ロードアクセス含む）
│       ├── ServiceNotProvidedError # 目標モジュールが該当サービスを宣言していない（meta.services ホワイトリスト外）
│       └── ModuleCallTimeoutError  # 呼び出されたメソッドの実行がタイムアウト（デフォルト 30s）
├── ShadowError                     # シャドウモジュール例外の基底クラス（Core/shadow）
│   ├── ShadowStateError            # 状態が満たされていない：目標がロードされていない/既にアクティブなシャドウがある/シャドウがバインドされていない（start/dismiss）
│   ├── ShadowSourceError           # シャドウソースが利用できない：パスが存在しない/ローダーが欠落/ロード失敗（start）
│   └── ShadowPromoteError          # 転正失敗：シャドウが登録されていない/ロードされていない/ローダーにスナップショットがない/再ロード失敗（promote）
└── StrictModeError                 # ストリクトモードの致命的な違反（起動プロセスを中止、loaders/strict）
```

## 構造化属性

例外をキャッチした後、構造化された属性を読み取ることができます（メッセージテキストの解析は不要）：

| 例外 | 属性 |
|------|------|
| `ClientError`（子クラス含む） | `.url` 要求 URL、`.method` 要求メソッド、`.attempts` 既に試行した回数（リトライが尽きる際） |
| `HTTPStatusError` | `.status` ステータスコード、`.message` 応答メッセージ |
| `WebSocketDisconnect` | `.code` 閉じコード（`.close_code` 同値別名）、`.reason` 閉じ理由 |
| `WebSocketHandshakeError` | `.status` ハンドシェイク HTTP ステータスコード、`.url` ハンドシェイク URL |
| `ConnectionNotFoundError` | `.connection_id` 検索された接続 ID |
| `ConnectionPermissionError` | `.connection_id` 目標接続 ID、`.owner` 接続の所有者 |
| `StorageUnreachableError` | `.backend` バックエンド名（sqlite/mysql/postgres）、`.cooldown` コoldown 秒数 |
| `StorageOperationError` | `.operation` 操作名（set/delete/clear/set_multi/transaction_begin）、`.key` 操作キー |
| `FileNotFoundError` | `.file_id` 検索されたファイル ID またはソースパス |
| `ModuleCallError`（子クラス含む） | `.module` 目標モジュール名、`.method` 目標メソッド名 |
| `ModuleCallTimeoutError` | `.module/.method` を継承、さらに `.timeout` 超時限（秒） |
| `InteractionCancelled` | `.reason` キャンセル理由、`.wait_key` 会話キー |
| `SessionOccupiedError` | `.wait_key` 会話キー、`.owner` 占有者 |
| `StrictModeError` | `.violations` 違反記録リスト |

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await sdk.client.post(url, json=payload)
except ClientError as e:
    print(f"要求失敗 {e.method} {e.url}、合計 {e.attempts} 回試行: {e}")
```

## 各例外の説明と発生場所

### Client 系列 — `Core/client.py` / `Core/Bases/client.py`

`sdk.client` / HTTP クライアント、WebSocket クライアント、SSE クライアントが要求を発行する際にスローされます：

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `ClientError` | 要求/ストリームカプセル層 | 他のクライアントエラー（下層要求ライブラリの例外は変換済み） |
| `ClientConnectionError` | 接続確立段階 / SSE 読取 | 目標サービスが不可達、DNS 失敗、接続拒否、ストリーム中断 |
| `ClientTimeoutError` | 要求実行段階 / SSE 読取 | 要求タイムアウト時間を超える |
| `HTTPStatusError` | `raise_for_status()` / SSE 接続 | 応答ステータスコードが 4xx/5xx（SSE は 2xx 以外は直ちにスロー） |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket 系列 — サーバー側 `Core/Bases/router.py` とクライアント側 `Core/client.py`（`send` / `receive`）

`WebSocketError` は `ClientError` 家族に属し、`ClientError` で統一的にキャッチ可能です：

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `WebSocketError` | WS 送受信メソッド | 接続が閉じられている、想定外のメッセージタイプを受け取った、下層 WS エラー |
| `WebSocketDisconnect` | WS 送受信メソッド | 対向が切断またはトランスポートが中断（`code` / `reason`、サーバー/クライアント共通） |
| `WebSocketHandshakeError` | `ws_connect` ハンドシェイク段階 | サーバーがプロトコルアップグレードを拒否（`status` / `url`） |

### 接続レジストリ系列 — `Core/connections.py`（2.10+）

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | 接続 ID が存在しないか、既に切断・登録解除済み |
| `ConnectionPermissionError` | 非オーナーが `conn.close()` を呼び出す | 他モジュールが他人の接続を閉じる（送信とグループ分けは制限されない） |

### Storage 系列 — `Core/storage` / `Core/Bases/sql_base.py`

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `StorageError` | ストレージ層 | ストレージ関連の例外の基底クラス |
| `StorageOperationError` | KV 書き込みパス / トランザクション開始（2.12 以降） | 書き込みロック競合タイムアウト / SQL エラー / 制約違反 / トランザクション開始タイムアウト——**デフォルトでスロー** |
| `StorageUnreachableError` | プール作成段階 | データベースが不可達 / 資格情報エラー / ネットワーク隔離、リトライが尽きる |

> **ストレージ操作の失敗の意味（2.12 以降の分層）**：
> - **書き込みパスの実行失敗はデフォルトで** `StorageOperationError` がスローされます（`aset` / `adelete` / `aclear` / `set_multi` および同期ブリッジの同パス）——ライブラリが達するが書き込み失敗はデータが書き込まれていないことを意味し、静かに返すと呼び出し側がデータの損失に気づかない可能性があります。重要な書き込みは try/except をして補償処理を行う必要があります。
> - **接続レベルで不可達**（冷却期間中は即時失敗）は `False` / `None` / `default` を返します（フレームワークのレジリエンスの意味）。業務コードでは通常 `StorageUnreachableError` をキャッチすることはありません。実行時の接続状態の感知はライフサイクルイベント `storage.unreachable` / `storage.recovered` をサブスクライブすることで行います（[ライフサイクルイベント](lifecycle.md#ストレージ接続状態)を参照）。
> - **トランザクション開始が 30s を超える**場合は `StorageOperationError` がスローされます（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`）——並行長時間トランザクションが無限に待つのはフレームワークの欠陥であり、可視化される必要があります。

接続失敗の動作は[ストレージバックエンド → 接続失敗の動作](storage-backends.md#接続失敗の動作)を参照してください。

### File 系列 — `Core/file.py`（2.13+）

`sdk.file`（FileManager）および `adapter.Api.upload_file / get_file` のフレームワークのデフォルト実装がスローします。Api DSL で呼び出した場合、例外は標準の失敗応答に変換されます（10001 / 10004 / 34600）。業務コードが `sdk.file` を直接使用する場合はキャッチする必要があります：

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` | バックエンドが無効 / URL ダウンロード失敗 / SHA256 チェックサム不一致 / 書き込み失敗 / 単ファイルの容量超過 / フレームワーク外の ID |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id が登録されていないか、容量淘汰済み、TTL 切れでクリーンアップ済み；アップロード元のパスが存在しない |

```python
from ErisPulse.Core import FileError, FileNotFoundError

try:
    info = await sdk.file.resolve(file_id, "data")
except FileNotFoundError:
    ...  # リソースが期限切れまたは淘汰済み
except FileError as e:
    ...  # ダウンロード / チェック / 書き込み失敗
```

### Interaction — `Core/Event/interaction.py`

`wait_reply` / 会話リース / アラートタイマー関連：

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `InteractionError` | 交互会話層 | 交互会話例外の基底クラス |
| `InteractionCancelled` | 保留中の待機がキャンセルされたとき | 設定された待機 future 上で（待機側は `.reason` をキャッチ可能） |
| `SessionOccupiedError` | `hold()` リース取得失敗 | 会話が他の所有者に占有されている（`.owner` で占有者を確認可能） |

キャンセルされた場合（モジュールのアンロード / プラットフォームの終了 / 同会話の新しい待機が上書き）、`wait_reply` は**例外をスローせず `None` を返す**（`InteractionCancelled` は内部で変換される）。キャンセルの理由を区別する必要がある場合は、直接キャッチしてください。

### Module 系列 — `Core/module.py`（`sdk.module.call`）

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `ModuleError` | モジュールシステム | モジュールシステム例外の基底クラス |
| `ModuleCallError` | `module.call()` | モジュール間呼び出し例外の基底クラス |
| `ModuleNotAvailableError` | `module.call()` / 遅延ロード属性アクセス | 目標が登録されていない / 未有効化 / 初期化失敗 |
| `ServiceNotProvidedError` | `module.call()` | 目標 `meta.services` ホワイトリストに該当メソッドが宣言されていない |
| `ModuleCallTimeoutError` | `module.call()` | 呼び出されたコルーチンがタイムアウト時間（デフォルト 30s）を超える |

「目標モジュールが利用できない」が異なるアクセス経路でスローされる例外の種類：

| アクセス経路 | 例外 |
|----------|------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError`（型付き） |
| `sdk.module.X.attr`（初期化失敗後の遅延ロード属性アクセス） | `ModuleNotAvailableError` |
| `sdk.module.X`（モジュールが有効化されていないときの属性アクセス） | `AttributeError`（Python 属性の慣例、hasattr はこの意味に依存） |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # 目標モジュールが存在しない / 未有効化
except ServiceNotProvidedError:
    ...  # 目標モジュールが該当サービスを提供していない
```

### Shadow 系列 — `Core/shadow.py`（シャドウモジュール）

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `ShadowError` | シャドウモジュールメカニズム | シャドウ例外の基底クラス（すべてのシャドウエラーを統一的にキャッチ） |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | 目標がロードされていない / 既にアクティブなシャドウがある / シャドウがバインドされていない |
| `ShadowSourceError` | `shadow_start()` | ソースパスが存在しない / プラグインローダーが欠落 / ソースからロード可能なクラスがない / 装載失敗 |
| `ShadowPromoteError` | `promote_shadow()` | シャドウが登録されていない / 未ロード / ローダーがスナップショットをサポートしていない / 転正再ロード失敗 |

### フレームワーク内部のパラメータ検証（ValueError）

ストレージクエリビルダーのパラメータ検証（空の列型、`Insert` が dict 以外、不安全な列型など）は標準の `ValueError` をスローします。これは**開発期のコードエラー**に属し、通常の業務コードはキャッチせず、呼び出しを修正する必要があります。

アダプターの標準アクションの失敗は**例外をスローしません**：`retcode` を持つ応答辞書を返します（プロトコルの意味、例：`retcode=10002` はアクションが実装されていないことを示す）——これは `client` 層の「失敗は `ClientError` をスローする」とは並行する2つのエラー経路です。アダプター開発時には両方を処理する必要があります。

## キャッチの推奨

```python
from ErisPulse.Core import ErisPulseError  # 基底クラスは Core に集約されてエクスポート

try:
    ...
except ErisPulseError as e:
    ...  # 統一的に兜底：すべてのフレームワーク独自例外
```

- モジュール開発：必要に応じて精緻にキャッチ（上表参照）、最外層は `ErisPulseError` で兜底
- 例外はすべて `ErisPulse.Core` に集約されてエクスポートされています（`SessionOccupiedError` / `InteractionCancelled` / `StrictModeError` も含む）、`ErisPulse.Core.Bases.errors` からインポートすることも可能です
- 完全な定義は `src/ErisPulse/Core/Bases/errors.py` を参照

## シャットダウン時のノイズ折りたたみ

長期稼働するプロセスがシャットダウン（またはバックグラウンドループがキャンセル）される際、イベントループは `Task was destroyed but it is pending!` などの解釈器のノイズを大量に吐き出すことがあります。フレームワークは**同様のノイズを折りたたむ**仕組みを内蔵しています：2秒のウィンドウ内に同種のメッセージは TRACE に降格され、合計され、1回のみ出力され、末尾に「（さらに N 回の同種メッセージが折りたたまれました）」と表示されます。これは意図的なノイズ低減処理です——折りたたみの末尾が表示されたからといって、フレームワークが実際の例外を飲み込んだわけではないことに注意してください。業務例外（上表の各例外）は通常通り完全に出力されます。折りたたみは解釈器の終了ノイズにのみ適用され、業務例外には影響しません。どのレベルの例外を記録に残すべきか、どの例外を降格/折りたたむべきかは、[エンジニアリングの健全性規則・例外記録分類](../styleguide/engineering.md#1-例外記録分類)に従います。

## 関連ドキュメント

トラブルシューティングの目的に応じて選択してください：

- **ストレージ操作が `False` / `None` を返し、接続状態を把握したい** → [ストレージバックエンド・接続失敗の動作](storage-backends.md#接続失敗の動作)、または [storage.unreachable / storage.recovered イベントのサブスクライブ](lifecycle.md#ストレージ接続状態)
- **`wait_reply` が `None` を返し、何によってキャンセルされたかを知りたい** → [交互会話システム](interaction.md)（キャンセル理由対照表）
- **`module.call` がモジュール呼び出し例外をスロー** → [モジュール間通信](module-communication.md)
- **接続 / WebSocket がエラーをスロー** → [ネットワーククライアント](client.md)（ClientError 体系）と[接続プールとブロードキャスト](connections.md)（接続レジストリ例外）