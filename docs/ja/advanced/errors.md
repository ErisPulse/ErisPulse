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

## 各エラーの説明と発生位置

### Client 系列 — `Core/client.py` / `Core/Bases/client.py`

`sdk.client` / HTTP クライアント、WebSocket クライアント、SSE クライアントがリクエストを送信する際に発生：

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ClientError` | リクエスト/ストリームラッパー層 | その他のクライアントエラー（下層のリクエストライブラリの例外は変換済み） |
| `ClientConnectionError` | 接続確立段階 / SSE 読み取り | 対象サービスに到達不可、DNS 失敗、接続拒否、ストリーム中断 |
| `ClientTimeoutError` | リクエスト実行段階 / SSE 読み取り | リクエストのタイムアウト時間超過 |
| `HTTPStatusError` | `raise_for_status()` / SSE 接続 | 応答ステータスコードが 4xx/5xx（SSE は 2xx 以外で直接発生） |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket 系列 — サーバ側 `Core/Bases/router.py` とクライアント側 `Core/client.py`（`send` / `receive`）

`WebSocketError` は `ClientError` の家族に属し、`ClientError` で統一的に捕捉可能：

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `WebSocketError` | WS 受信/送信メソッド | 接続が閉じられている、予期しないメッセージタイプを受け取った、下層の WS エラー |
| `WebSocketDisconnect` | WS 受信/送信メソッド | 対向が切断または通信が中断（`code` / `reason`、サーバ/クライアント共通） |
| `WebSocketHandshakeError` | `ws_connect` のハンドシェイク段階 | サーバがプロトコルアップグレードを拒否（`status` / `url`） |

### 接続レジストリ系列 — `Core/connections.py`（2.10+）

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | 接続 ID が存在しない、または既に切断・解除済み |
| `ConnectionPermissionError` | 他モジュールが `conn.close()` を呼び出す | 他人の接続をクローズしようとした（送信とグループ分けは制限なし） |

### Storage 系列 — `Core/storage` / `Core/Bases/sql_base.py`

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `StorageError` | ストレージ層 | ストレージ関連のエラーの基底クラス |
| `StorageOperationError` | KV 書き込み経路 / トランザクション開始（2.12 以降） | 書き込みロック競合のタイムアウト / SQL エラー / 制約違反 / トランザクション開始のタイムアウト——**デフォルトで発生** |
| `StorageUnreachableError` | プールの構築段階 | データベースに到達不可 / 認証情報の誤り / ネットワーク隔離、リトライが尽きた |

> **ストレージ操作の失敗の意味（2.12 以降は階層化）**：
> - **書き込み経路の実行失敗はデフォルトで `StorageOperationError` を発生**（`aset` / `adelete` / `aclear` / `set_multi` および同期ブリッジの同経路）——ストレージに到達可能だが書き込みに失敗した場合、データは書き込まれず、静かに返すと呼び出し元がデータの消失に気づかない。重要な書き込みは try/except で補償処理を行うこと。
> - **接続レベルでの不可達**（クールダウン期間中の即時失敗）は `False` / `None` / `default` を返す（フレームワークの弾力性の意味）。通常、業務コードは `StorageUnreachableError` を捕捉しない。接続状態の実行時感知は、ライフサイクルイベント `storage.unreachable` / `storage.recovered` をサブスクライブすること（[ライフサイクルイベント](lifecycle.md#ストレージ接続状態)を参照）。
> - **トランザクション開始が 30 秒を超える**と `StorageOperationError` を発生（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`）——並行的な長時間トランザクションが無限に待機するのはフレームワークの欠陥であり、必ず可視化する必要がある。

接続失敗の挙動は [ストレージバックエンド → 接続失敗の挙動](storage-backends.md#接続失敗の挙動) を参照。

### File 系列 — `Core/file.py`（2.13+）

`sdk.file`（FileManager）および `adapter.Api.upload_file / get_file` のフレームワークのデフォルト実装が発生；Api DSL から呼び出す場合はエラーは標準の失敗応答に変換される（10001 / 10004 / 34600）。業務コードで `sdk.file` を直接使用する場合のみ捕捉が必要：

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` / `frag_*` | バックエンドが無効 / URL からのダウンロード失敗 / SHA256 チェックサムの不一致 / 書き込み失敗 / 単一ファイルの容量超過またはサイズ上限超過 / フレームワーク外の ID / 分片のチェックサム失敗 |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id が登録されていない、または容量制限で淘汰された、TTL が切れて削除された；アップロード元のパスが存在しない |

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

`wait_reply` / セッションリース / アラートタイマー関連：

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `InteractionError` | 交互セッション層 | 交互セッションのエラー基底クラス |
| `InteractionCancelled` | 待機がキャンセルされた時 | 待機中の future に設定され、待機側は `.reason` を取得可能 |
| `SessionOccupiedError` | `hold()` リース取得失敗 | セッションが他の所有者に占有されている（`.owner` で占有者を確認可能） |

キャンセルされた場合（モジュールのアンロード / プラットフォームの終了 / 同一セッションで新しい待機が上書き）は、`wait_reply` は **エラーを発生させず `None` を返す**（`InteractionCancelled` は内部で変換される）。キャンセルの理由を区別する必要がある場合は、直接捕捉する。

### Module 系列 — `Core/module.py`（`sdk.module.call`）

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ModuleError` | モジュールシステム | モジュールシステムのエラー基底クラス |
| `ModuleCallError` | `module.call()` | モジュール間呼び出しのエラー基底クラス |
| `ModuleNotAvailableError` | `module.call()` / ラグジュアリー属性アクセス | 目標が登録されていない / 有効化されていない / 初期化に失敗 |
| `ServiceNotProvidedError` | `module.call()` | 目標の `meta.services` ホワイトリストに該当メソッドが宣言されていない |
| `ModuleCallTimeoutError` | `module.call()` | 呼び出されたコルーチンがタイムアウト時間（デフォルト 30 秒）を超えた |

「目標モジュールが利用不可」のエラーは、異なるアクセス経路で異なります：

| アクセス経路 | エラー |
|----------|------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError`（型付き） |
| `sdk.module.X.attr`（ラグジュアリー属性アクセス、初期化失敗後） | `ModuleNotAvailableError` |
| `sdk.module.X`（モジュールが有効化されていないときの属性アクセス） | `AttributeError`（Python の属性の慣例、`hasattr` はこの意味に依存） |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # 目標モジュールが存在しない / 有効化されていない
except ServiceNotProvidedError:
    ...  # 目標モジュールが該当サービスを提供していない
```

### Shadow 系列 — `Core/shadow.py`（影モジュール）

| エラー | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ShadowError` | 影モジュールメカニズム | 影のエラー基底クラス（影のエラーをすべて捕捉） |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | 目標がロードされていない / 既にアクティブな影がある / 影がバインドされていない |
| `ShadowSourceError` | `shadow_start()` | ソースパスが存在しない / プラグインローダーが欠落 / ソースからロード可能なクラスがない / 装載に失敗 |
| `ShadowPromoteError` | `promote_shadow()` | 影が登録されていない / ロードされていない / ローダーがスナップショットをサポートしない / 転正後の再ロードに失敗 |

### フレームワーク内部のパラメータ検証（ValueError）

ストレージクエリビルダーのパラメータ検証（空の列タイプ、`Insert` が dict でない、不安定な列タイプなど）は標準の `ValueError` を発生する——これは**開発期のコードミス**に属し、通常の業務コードは捕捉せず、呼び出しを修正する必要がある。

アダプタの標準動作が失敗しても**エラーは発生しない**：`retcode` を持つ応答辞書を返す（プロトコルの意味、例えば `retcode=10002` は動作が実装されていないことを示す）——クライアント層の「失敗時に `ClientError` を発生」するとは並行する二つのエラー経路であり、アダプタ開発時には両方を処理する必要がある。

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