# エラー体系とキャッチガイド

> [!NOTE]
> **L1 核心必読**——「読むべき順」の5つの核心ドキュメントの1つ、モジュール開発に必須。

ErisPulse のすべてのカスタムエラーは `ErisPulseError` を継承しており、下位ライブラリのエラー（aiohttp、aiomysql など）はフレームワーク内でキャッチされ、対応する ErisPulse エラーに変換されます。業務コードは**下位ライブラリのエラー型に依存する必要はありません**。

{!--< tips >!--}
1. 広く網羅したい場合：`ErisPulseError`（すべてのフレームワークエラーの基底クラス）をキャッチ
2. 精度よく処理したい場合：モジュールごとにキャッチ（例：`ModuleCallTimeoutError`、`StorageOperationError`、`StorageUnreachableError`）
3. ストレージの書き込み操作が失敗した場合**デフォルトで** `StorageOperationError`（2.12 以降）をスローします。接続レベルで unreachable の冷却期間は即座に失敗し、`False / None / default` を返します。接続状態の変化は `storage.unreachable` / `storage.recovered` イベントをサブスクライブしてください。
{!--< /tips >!--}

## エラーの概要

```text
ErisPulseError                      # フレームワークのすべてのエラーの基底クラス
├── ClientError                     # HTTP/WS クライアントリクエストエラーの基底クラス（Core/client）
│   ├── ClientConnectionError       # 接続層エラー：DNS 解析失敗、接続拒否、ネットワーク unreachable
│   ├── ClientTimeoutError          # リクエストタイムアウト
│   └── HTTPStatusError             # HTTP ステータスコードエラー（4xx/5xx および raise_for_status）
├── WebSocketError                  # WebSocket エラーの基底クラス（サーバー/クライアント WS 接続）
│   └── WebSocketDisconnect         # WebSocket 接続切断（サーバー/クライアント共通）
├── ConnectionRegistryError         # 接続レジストリエラーの基底クラス（Core/connections、2.10+）
│   ├── ConnectionNotFoundError     # 接続が存在しない/既に切断・登録解除（connections.get/close）
│   └── ConnectionPermissionError   # 他者の接続をオーナー以外が閉じようとした（閉じる権限は作成者にのみ）
├── StorageError                    # ストレージエラーの基底クラス（Core/storage）
│   ├── StorageOperationError       # ストレージ操作の実行に失敗（2.12 以降、パスの書き込みでデフォルトで発生）
│   └── StorageUnreachableError     # ストレージバックエンドにアクセスできない（プール作成のリトライ回数が尽きた：データベース unreachable/資格情報エラー）
├── FileError                       # ファイルリソースエラーの基底クラス（Core/file、2.13+）
│   └── FileNotFoundError           # ファイルが存在しない（file_id が登録されていない/既に削除済み、またはアップロード元のパスが存在しない）
├── InteractionError                # インタラクションセッションエラーの基底クラス（Core/Event/interaction）
│   ├── InteractionCancelled        # 保留中の待機/リースがキャンセルされた（wait_reply で上層に None を返す）
│   └── SessionOccupiedError        # セッションの排他リースが占有されている（hold() で取得失敗）
├── ModuleError                     # モジュールシステムエラーの基底クラス（Core/module）
│   └── ModuleCallError             # モジュール間呼び出しエラーの基底クラス
│       ├── ModuleNotAvailableError # 目標モジュールが登録されていない/有効化されていない/初期化に失敗（遅延ロードアクセスも含む）
│       ├── ServiceNotProvidedError # 目標モジュールがそのサービスを宣言していない（meta.services のホワイトリスト外）
│       └── ModuleCallTimeoutError  # 呼び出されたメソッドの実行がタイムアウト（デフォルト 30s）
├── ShadowError                     # シャドウモジュールエラーの基底クラス（Core/shadow）
│   ├── ShadowStateError            # 状態が不適切：目標がロードされていない/既にアクティブなシャドウがある/シャドウがバインドされていない（start/dismiss）
│   ├── ShadowSourceError           # シャドウソースが利用できない：パスが存在しない/ローダーが不足している/ロードに失敗（start）
│   └── ShadowPromoteError          # 転正に失敗：シャドウが登録されていない/ロードされていない/ローダーにスナップショットがない/再ロードに失敗（promote）
└── StrictModeError                 # 厳格モードの致命的な違反（起動プロセスを中止、loaders/strict）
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

## 各種例外の説明と発生場所

### Client 系列 — `Core/client.py` / `Core/Bases/client.py`

`sdk.client` / HTTP クライアントおよび WebSocket クライアントがリクエストを発行する際に発生する例外：

| 例外 | 発生場所 | 代表的なシナリオ |
|------|----------|----------|
| `ClientError` | リクエストのラッパー層 | 他のクライアントエラー（aiohttp の低レベル例外は変換済み） |
| `ClientConnectionError` | 接続確立段階 | 対象サービスに到達できない、DNS 失敗、接続が拒否された |
| `ClientTimeoutError` | リクエスト実行段階 | リクエストのタイムアウト時間超過 |
| `HTTPStatusError` | `raise_for_status()` | レスポンスステータスコードが 4xx/5xx |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket 系列 — `Core/Bases/router.py`（サーバ側）および `Core/client.py`（クライアント側）（`send` / `receive`）

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `WebSocketError` | WS 送受信メソッド | 接続が閉じられている、予期しないメッセージタイプを受け取った、WS の低レベル例外 |
| `WebSocketDisconnect` | WS 送受信メソッド（`receive_*` / `iter_*`） | 対向が接続を切断した（サーバ側とクライアント側共通、クローズコードと理由を含む） |

### 接続レジストリ系 — `Core/connections.py`（2.10+）

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | 接続 id が存在しない、または切断・登録解除済み |
| `ConnectionPermissionError` | 他所有者から `conn.close()` を呼び出した場合 | 他モジュールが他人の接続を閉じようとした（送信とグループ化は制限されない） |

### Storage 系列 — `Core/storage` / `Core/Bases/sql_base.py`

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `StorageError` | ストレージ層 | ストレージ関連の例外の基底クラス |
| `StorageOperationError` | KV 書き込み経路 / トランザクション開始（2.12 以降） | 書き込みロック競合のタイムアウト / SQL エラー / 制約違反 / トランザクション開始のタイムアウト——**デフォルトで発生** |
| `StorageUnreachableError` | プールの確立段階 | データベースに到達できない / 認証情報が間違っている / ネットワークの隔離、再試行が失敗 |

> **ストレージ操作の失敗の意味（2.12 以降で分層）**：
> - **書き込み経路の実行が失敗した場合**は、デフォルトで `StorageOperationError` が発生します（`aset` / `adelete` / `aclear` / `set_multi` および同期ブリッジも同様）——ストレージに到達可能でも書き込みが失敗した場合、データが書き込まれていないことを意味し、静かに返却すると呼び出し元がデータの消失に気づかない可能性があります。重要な書き込み操作では try/except を使って補償処理を行う必要があります。
> - **接続レベルでの不可到達**（クールダウン期間中の即時失敗）は、`False` / `None` / `default` を返します（フレームワークの耐性の意味）。通常、アプリケーションコードは `StorageUnreachableError` をキャッチすることはありません。実行時の接続状態の感知は、ストレージのライフサイクルイベント `storage.unreachable` / `storage.recovered` をサブスクライブすることで行います（[ライフサイクルイベント](lifecycle.md#ストレージ接続状態)を参照）。
> - **トランザクションの開始が 30 秒を超えた場合**は、`StorageOperationError` が発生します（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`）——並行的な長時間トランザクションが無限に待機するのはフレームワークの欠陥であり、必ず可視化する必要があります。

接続失敗の動作は[ストレージバックエンド → 接続失敗の動作](storage-backends.md#接続失敗の動作)を参照してください。

### File 系列 — `Core/file.py`（2.13+）

`sdk.file`（FileManager）および `adapter.Api.upload_file / get_file` のフレームワークのデフォルト実装が発生する例外。Api DSL を通じて呼び出した場合は、例外は標準の失敗応答（10001 / 10004 / 34600）に変換されます。業務コードで `sdk.file` を直接使用する場合のみキャッチする必要があります：

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` | バックエンドが無効 / URL のダウンロードに失敗 / SHA256 のチェックサムが一致しない / 書き込みに失敗 / 単一ファイルの容量超過 / フレームワーク外の id |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id が登録されていない、または容量超過で淘汰された、TTL が期限切れで削除された、アップロード元のパスが存在しない |

```python
from ErisPulse.Core import FileError, FileNotFoundError

try:
    info = await sdk.file.resolve(file_id, "data")
except FileNotFoundError:
    ...  # リソースが期限切れまたは淘汰された
except FileError as e:
    ...  # ダウンロード / 検証 / 書き込みに失敗
```

### Interaction — `Core/Event/interaction.py`

`wait_reply` / セッションのリース / アラームタイマー関連：

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `InteractionError` | インタラクションセッション層 | インタラクションセッションの例外の基底クラス |
| `InteractionCancelled` | 待機がキャンセルされたとき | キャンセルされた future に設定された（待機側がキャンセル理由を取得できる） |
| `SessionOccupiedError` | `hold()` のリース取得に失敗したとき | セッションが他の所有者によって占有されている（`.owner` で占有者を確認可能） |

キャンセルされたとき（モジュールのアンロード / プラットフォームの停止 / 同じセッションで新しい待機が上書きされた）は、`wait_reply` は例外を投げず `None` を返します（`InteractionCancelled` は内部で変換される）。キャンセルの原因を区別したい場合は、直接キャッチする必要があります。

### Module 系列 — `Core/module.py`（`sdk.module.call`）

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ModuleError` | モジュールシステム | モジュールシステムの例外の基底クラス |
| `ModuleCallError` | `module.call()` | モジュール間呼び出しの例外の基底クラス |
| `ModuleNotAvailableError` | `module.call()` / ラグジュアリー属性のアクセス | 目標が登録されていない / 有効化されていない / 初期化に失敗した |
| `ServiceNotProvidedError` | `module.call()` | 目標の `meta.services` ホワイトリストに該当メソッドが宣言されていない |
| `ModuleCallTimeoutError` | `module.call()` | 呼び出されたコルーチンがタイムアウト時間（デフォルト 30s）を超えた |

「目標モジュールが利用できない」状態は、異なるアクセス経路で異なる例外が発生します：

| アクセス経路 | 例外 |
|----------|------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError`（型付き） |
| `sdk.module.X.attr`（ラグジュアリー属性アクセス、初期化失敗後） | `ModuleNotAvailableError` |
| `sdk.module.X`（モジュールが有効化されていないときの属性アクセス） | `AttributeError`（Python の属性の慣例、hasattr はこの意味に依存） |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # 目標モジュールが存在しない / 有効化されていない
except ServiceNotProvidedError:
    ...  # 目標モジュールがそのサービスを提供していない
```

### Shadow 系列 — `Core/shadow.py`（影子モジュール）

| 例外 | 発生位置 | 代表的なシナリオ |
|------|----------|----------|
| `ShadowError` | 影子モジュールメカニズム | 影子の例外の基底クラス（すべての影子エラーを一括でキャッチ） |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | 目標がロードされていない / 既にアクティブな影子がある / 影子がバインドされていない |
| `ShadowSourceError` | `shadow_start()` | ソースパスが存在しない / プラグインローダーが欠落している / ソースからロード可能なクラスがない / 装載に失敗した |
| `ShadowPromoteError` | `promote_shadow()` | 影子が登録されていない / ロードされていない / ローダーがスナップショットをサポートしていない / 転正後の再ロードに失敗した |

### フレームワーク内部のパラメータ検証（ValueError）

ストレージクエリビルダーのパラメータ検証（空の列タイプ、`Insert` が dict でない、セキュアでない列タイプなど）は標準の `ValueError` を投げます——これは**開発時のコードエラー**であり、通常の業務コードはキャッチせず、呼び出しを修正する必要があります。

アダプターの標準的なアクションが失敗した場合、**例外は投げません**：代わりに `retcode` を持つ応答辞書を返します（プロトコルの意味、例えば `retcode=10002` はアクションが実装されていないことを示す）——これはクライアント層の「失敗時に `ClientError` を投げる」のと並行するエラー経路です。アダプターの開発時には、両方を同時に処理する必要があります。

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