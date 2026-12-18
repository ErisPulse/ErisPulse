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

## 関連ドキュメント

- [ルートマネージャー](router.md) - HTTP/WebSocket サーバーサイドルーティング（サーバーサイド WebSocketConnection とクライアントは同じ基底クラスを共有）
- [アダプター開発ガイド](../developer-guide/adapters/getting-started.md) - アダプターで HTTP クライアントを使用する
- [ライフサイクル管理](lifecycle.md) - リクエストイベントを監視する