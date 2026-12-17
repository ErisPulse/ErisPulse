# ネットワーククライアント

> [!TIP]
> **このページを読む必要があるのはいつか**: 出力 (outbound) HTTP / WebSocket リクエストが必要な場合。不要であればスキップしても、他の機能の使用に影響はありません。


ErisPulse は HTTP リクエスト、WebSocket 接続、接続プール管理を統合した統一されたネットワーククライアントを提供しています。クライアントの共通アクセス面は ErisPulse が独自に定義した抽象型（バックエンドに依存しない）です。モジュールやアダプタは、このクライアントを**優先して使用**し、独自に第三者の HTTP ライブラリをインポートしてはいけません。現在の内部実装は aiohttp に基づいており、下層のオブジェクトは `raw` というエスケープハッチを通じてのみ公開されます。

## 概要

ネットワーククライアントの主な機能は以下の通りです：

- **統一されたインターフェース**: `get` / `post` / `put` / `delete` / `patch` / `request` メソッドを提供
- **WebSocket クライアント**: `ws_connect` を通じてクライアント WebSocket 接続を確立
- **自動ログ記録**: すべてのリクエストに対して自動的にログと統計情報を記録
- **ライフサイクル統合**: 各リクエストは `client.request` ライフサイクルイベントをトリガーし、WS 接続は `client.ws.connect` イベントをトリガー
- **リトライサポート**: 設定可能な自動リトライ回数と間隔
- **タイムアウト制御**: 独立した接続タイムアウトとリクエストタイムアウト
- **接続プールの再利用**: 内部的に HTTP セッション接続プール管理（現在の実装は aiohttp に基づく）
- **例外体系**: 下層のリクエストライブラリの例外はすべて ErisPulse の例外 (`ClientError` 体系) に自動的に変換される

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
from ErisPulse import client   # 2.10+ 以降のルートインポート（ErisPulse.Core.client の深いパスも互換性あり）

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### 出力接続の自動プール登録（2.10+）

`ws_connect` で確立された接続は**デフォルトでフレームワークの接続プールに登録**されます（`track=False` で無効化可能）：
`connections.list(owner=...)` で確認でき、その接続にブロードキャストが可能です。接続が閉じられたり、リモート側が切断されたりすると自動的に登録解除されます。
**モジュールのアンロード / アダプタの停止時には、フレームワークが所有するすべての出力接続を一括で閉じて、リークを防ぎます。**

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # 登録済み: 接続IDと所有者

# owner コンテキストが利用できない場合（例: ツールスレッドのコールバック）は、明示的に所有者を指定し、アンロード時に自動回収されるようにします：
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

接続プールとブロードキャストの詳細は[接続プールとブロードキャスト](connections.md)を参照してください。

## HttpResponse

すべてのリクエストメソッドは `HttpResponse` オブジェクトを返します。共通アクセス面はすべて ErisPulse が独自に定義した型です：

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP ステータスコード (例: 200, 404)
resp.reason       # str | None - ステータスの説明 (例: "OK")
resp.headers      # HttpHeaders - 読み取り専用、大文字小文字を区別しないレスポンスヘッダーのマッピング
resp.content      # bytes - レスポンスボディの元のバイトデータ（既にキャッシュ済み）
resp.content_type # str | None - Content-Type
resp.charset      # str | None - 文字エンコーディング
resp.url          # str - 最終 URL (リダイレクトにより変化する可能性あり)
resp.raw          # 底層の元のレスポンスオブジェクト（エスケープハッチ、安定した契約ではない）

# 標準的な読み取り面
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # JSON を解析
text = await resp.text("gbk")  # 指定したエンコーディング
```

**標準面とエスケープハッチ**:

- **標準面**: `status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` と `read()` / `text()` / `json()`。`headers` は ErisPulse が独自に定義した読み取り専用の大文字小文字を区別しないマッピング（`headers["Content-Type"]`、`in`、`.get()` がサポート）で、`url` は文字列、`content` は `bytes` です。業務コードは下層のライブラリ型に触れないようにします。
- **エスケープハッチ**: `raw` は下層の元のレスポンスオブジェクト（現在は aiohttp.ClientResponse）を保持し、抽象面では表現できない場合にのみ使用します。フレームワークが下層実装を変更した場合、`raw` の構造は破壊的に変更される可能性があります。`read()` / `text()` / `json()` と `content` は常に推奨されるアクセス面です。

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

# ファイルアップロード (files パラメータを使用して、下層のリクエストライブラリをインポートする必要はありません)
# 形式: {フィールド名: ファイルオブジェクト/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "プロフィール画像"},            # 任意: 同時に通常のフォームフィールドを含む
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# 簡易的な書き方: ファイルオブジェクトを直接渡す
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# メモリ内のデータを直接アップロード (ファイルに書き込む必要はありません)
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
| `headers` | `dict[str, str]` | 追加のリクエストヘッダー (オプション) |
| `data` | `Any` | リクエストボディ (フォームまたは生のデータ) (オプション) |
| `json` | `Any` | JSON リクエストボディ (オプション) |
| `files` | `dict[str, Any]` | ファイルアップロードフィールド (オプション、multipart/form-data を自動的に構築) |
| `timeout` | `float` | 今回のリクエストのタイムアウト (秒) (オプション、デフォルト値を上書き) |
| `max_retries` | `int` | 今回の最大リトライ回数 (オプション、デフォルト値を上書き) |

### ws_connect パラメータ

| パラメータ | 型 | 説明 |
|------|------|------|
| `url` | `str` | WebSocket サーバの URL |
| `headers` | `dict[str, str]` | 追加のリクエストヘッダー (オプション) |
| `heartbeat` | `float` | ハートビート間隔 (秒) (オプション) |

## タイムアウトとリトライ

```python
from ErisPulse.Core import Client

# タイムアウトを設定したクライアントを作成
client = Client(
    timeout=60,           # リクエスト全体のタイムアウト 60秒
    connect_timeout=5,    # 接続のタイムアウト 5秒
    max_retries=3,        # 失敗時に自動的にリトライ 3回
    retry_delay=2,        # リトライ間隔 2秒
)

# 今回のリクエストでタイムアウトを上書き
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> クライアントクラスは 2.8.0 以降、`Client` に名前が変更されました（`sdk.client` の属性名は変更されません）。古い名前 `HttpClient` は互換性のため残されています。古いコードは変更する必要はありません。

## デフォルトヘッダーのカスタマイズ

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

# 統計を確認
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# 統計をリセット
client.reset_stats()
```

## ライフサイクルイベント

### HTTP リクエストイベント

リクエストが完了するたびに `client.request` イベントがトリガーされ、モニタリングに使用できます：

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
# コンテキストマネージャーとして使用し、セッションを自動的に閉じます
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket クライアント

`client.ws_connect()` を通じて WebSocket クライアント接続を確立し、`ClientWebSocket` オブジェクトを返します。クライアントとサーバの WebSocket は同じ `WebSocketConnectionBase` 基底クラスを共有し、send/receive/iter のインターフェースは完全に一致します。

### 基本的な使い方

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### メッセージの受信

#### 高レベルメソッド（推奨）

メッセージの種類を自動的にフィルタリングし、切断時に `WebSocketDisconnect` をスローします：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# 単一のメッセージ受信
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# メッセージのイテレーション受信 (切断時に自動的に停止)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### 低レベルメソッド

`receive()` と `iter_messages()` を使用して、元のメッセージタイプを処理し、TEXT / BINARY / CLOSE / ERROR を区別できます：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# 単一のメッセージ受信
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BINARY / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# メッセージのイテレーション受信 (CLOSE/ERROR 時に自動的に停止)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"テキスト: {msg.data}")
    elif msg.type == WSMessage.BINARY:
        print(f"バイナリ: {len(msg.data)} bytes")
```

### WSMessage

`WSMessage` は下層ライブラリに依存しない統一された WebSocket メッセージタイプです：

| 属性 | 型 | 説明 |
|------|------|------|
| `type` | `str` | メッセージタイプ: `WSMessage.TEXT` / `WSMessage.BINARY` / `WSMessage.CLOSE` / `WSMessage.ERROR` |
| `data` | `Any` | メッセージデータ (`TEXT` は str、`BINARY` は bytes、`CLOSE` は閉じるコード) |
| `reason` | `str` | 閉じる理由 (`CLOSE` メッセージのみ使用、デフォルトは空文字) |

### ClientWebSocket 属性

| 属性 | 型 | 説明 |
|------|------|------|
| `url` | 現在の下層オブジェクトの表示 | 接続 URL |
| `headers` | 現在の下層オブジェクトの表示 | リクエストヘッダー |
| `closed` | `bool` | 接続が閉じられているかどうか |
| `raw` | `object` | 下層の元のオブジェクト（エスケープハッチ、安定した契約ではない） |

### ライフサイクルフック

`サービス側 WebSocketConnection` と同じように、`on_disconnect` と `on_error` のコールバックをサポートします：

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"接続が切断されました: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"接続エラー: {error}")
```

### 接続の閉じ方

```python
await ws.close(code=1000, reason="正常な切断")
```

## 例外体系

ErisPulse は統一された例外階層を定義しており、`sdk.client` からリクエストを発行すると、下層のリクエストライブラリの例外はすべて ErisPulse の例外に自動的に変換されます。

> **後方互換性**: 直接下層ライブラリ（現在は aiohttp）を使用している古いモジュール/アダプタは完全に影響を受けません。例外の変換は `sdk.client` からリクエストを発行する場合にのみ有効で、aiohttp を直接使用するコードは `aiohttp.ClientError` などの元の例外をキャッチし続けます。両方の方法を共存させることができます。
>
> **バックエンド非依存性**: クライアントの共通レスポンス面（`headers` / `url` / `content` / 標準的な読み取りメソッド）と例外体系は下層ライブラリの型を公開しません。`resp.raw` は元のオブジェクトのエスケープハッチです。現在の実装は aiohttp に基づいており、今後は下層のリクエスト実装を変更しても共通契約は維持されます。

### 例外階層

```
ErisPulseError
├── ClientError                  # HTTP/WS クライアントリクエスト例外の基底クラス
│   ├── ClientConnectionError    # 接続失敗 (DNS 解析失敗、接続拒否、ネットワーク不可達)
│   ├── ClientTimeoutError       # 接続タイムアウトまたはリクエストタイムアウト
│   └── HTTPStatusError          # HTTP 4xx/5xx ステータスコードエラー
└── WebSocketError               # WebSocket 例外基底クラス
    └── WebSocketDisconnect      # WebSocket 接続切断 (クライアントとサーバ共通)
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
)

# HTTP リクエスト例外処理
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("サーバに接続できません")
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
except WebSocketError as e:
    print(f"WebSocket エラー: {e}")
```

### 統一的なキャッチ

`ClientError` を使用して、HTTP/WS クライアントリクエストのすべての例外を一括でキャッチします：

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"クライアントエラー: {e}")
```

### HTTPStatusError

リクエスト後にステータスコードを確認して例外をスローする必要がある場合、手動で使用できます：

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## アダプタでの使用

アダプタはグローバルクライアントまたは独自のクライアントインスタンスを作成して、プラットフォームAPIリクエストを送信することができます：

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
            self.logger.error(f"API呼び出しに失敗しました: {e}")
            raise
```

> `from ErisPulse import sdk` を使用して `sdk.client` を使うこともできます。効果は同じです。

## 最適な実践

1. **グローバルクライアントの優先使用**: `from ErisPulse.Core import client` を使用してグローバルシングルトンを取得し、フレームワークによる統一管理と監視が容易になります。
2. **クライアント標準面の使用**: `text()` / `json()` / `content` と `headers` / `url` などの独自型でレスポンスにアクセスし、将来の下層実装の変更にコードを修正する必要がありません。抽象面で表現できない場合にのみ `raw` エスケープハッチを使用します。
3. **ErisPulse 例外体系の使用**: `sdk.client` からリクエストする場合は、下層ライブラリの例外ではなく `ClientError` をキャッチして、コードが特定の HTTP ライブラリに依存しないようにします。直接下層ライブラリを使用する古いコードは影響を受けません。
4. **適切なタイムアウトの設定**: APIの応答速度に応じて適切なタイムアウト時間を設定し、長時間のブロッキングを避ける。
5. **リトライメカニズムの使用**: 不安定なAPIに対してリトライを有効にして、信頼性を高める。
6. **リクエスト統計の監視**: `sdk.client.stats` または `client.request` ライフサイクルイベントを使用してリクエスト状況を監視する。
7. **WebSocketの高レベルメソッドの使用**: 高レベルメソッド (`iter_text` / `iter_json` など) を優先し、メッセージタイプを区別する必要がある場合にのみ `iter_messages` を使用する。

## 関連ドキュメント

- [ルーターマネージャー](router.md) - HTTP/WebSocket サーバ側ルーティング（サーバ側 WebSocketConnection とクライアントは同じ基底クラスを共有）
- [アダプタ開発ガイド](../developer-guide/adapters/getting-started.md) - アダプタでの HTTP クライアントの使用
- [ライフサイクル管理](lifecycle.md) - リクエストイベントの監視