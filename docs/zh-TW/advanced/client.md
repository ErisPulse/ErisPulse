# 網路客戶端

> [!TIP]
> **什麼時候需要閱讀這篇**：需要出站 HTTP / WebSocket / SSE 請求時。不需要則跳過，不影響其它功能的使用。


ErisPulse 提供了統一的網路客戶端，聚合了 HTTP 請求、WebSocket 連接、SSE 事件流和連接池管理。客戶端公共訪問面（回應、訊息、事件、頭映射、異常族）均為 ErisPulse 自有抽象類型（後端無關），模組和適配器**必須優先使用**此客戶端，而非自行導入第三方 HTTP 庫；目前內部實現基於 aiohttp，底層物件僅透過 `raw` 逃生艙暴露。

## 概述

網路客戶端的主要功能：

- **統一介面**：提供 `get` / `post` / `put` / `delete` / `patch` / `request` 方法
- **WebSocket 客戶端**：透過 `ws_connect` 建立客戶端 WebSocket 連接，統一產出自有 `WSMessage`
- **SSE 客戶端**：透過 `sse` 建立 `text/event-stream` 長連接，增量解析為自有 `SseEvent`
- **自動日誌**：所有請求自動記錄日誌和統計資訊
- **生命週期集成**：每次請求觸發 `client.request` 生命週期事件，WS 連接觸發 `client.ws.connect` 事件
- **重試支援**：可配置自動重試次數和間隔
- **超時控制**：獨立的連接超時和請求超時
- **連接池複用**：內建 HTTP 會話連接池管理（目前實現基於 aiohttp）
- **異常體系**：底層請求庫異常自動轉換為 ErisPulse 異常 (`ClientError` 體系)

## 快速開始

### HTTP 請求

```python
from ErisPulse.Core import client

# GET 請求
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST 請求
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket 連接

```python
from ErisPulse import client   # 2.10+ 根導入（ErisPulse.Core.client 深路徑仍兼容）

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### 出站連接自動入池（2.10+）

`ws_connect` 建立的連接**預設自動登記**進框架連接池（`track=False` 可關閉）：
可被 `connections.list(owner=...)` 查看、向其廣播；連接關閉 / 遠端斷開自動註銷；
**模組卸載 / 適配器停止時框架統一關閉**其名下全部出站連接，杜絕泄漏。

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # 已登記：連接 id 與歸屬

# owner 上下文不可用（如工具線程回調）時顯式指定歸屬，卸載才能自動回收：
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

詳見[連接池與廣播](connections.md)。

## HttpResponse

所有請求方法返回 `HttpResponse` 對象，公共訪問面均為 ErisPulse 自有類型：

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP 狀態碼 (如 200, 404)
resp.reason       # str | None - 狀態描述 (如 "OK")
resp.headers      # HttpHeaders - 只讀、大小寫不敏感的回應頭映射
resp.content      # bytes - 回應體原始字節（已預讀緩存）
resp.content_type # str | None - Content-Type
resp.charset      # str | None - 字元編碼
resp.url          # str - 最終 URL (可能因重定向變化)
resp.raw          # 底層原生回應物件（逃生艙，非穩定契約）

# 標準讀取面
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # 解析 JSON
text = await resp.text("gbk")  # 指定編碼
```

**標準面與逃生艙**：

- **標準面**：`status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` 與 `read()` / `text()` / `json()`。其中 `headers` 為 ErisPulse 自有只讀大小寫不敏感映射（支援 `headers["Content-Type"]`、`in`、`.get()`），`url` 為字串，`content` 為 `bytes`；業務程式碼不接觸底層庫類型。
- **逃生艙**：`raw` 保留底層原生回應物件（逃生艙，非穩定契約），僅在抽象面表達不了時使用；框架更換後端實現時 `raw` 的結構可能破壞性變更。`read()` / `text()` / `json()` 與 `content` 始終是推薦訪問面。

## 請求方法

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

# JSON 請求體
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# 表單請求體
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# 原始資料
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# 檔案上傳 (使用 files 參數，無需導入底層請求庫)
# 格式: {欄位名: 檔案物件/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "頭像"},            # 可選: 同時攜帶普通表單欄位
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# 簡化寫法: 直接傳檔案物件
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# 內存資料直接上傳 (無需落盤)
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

### 通用 request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## 參數說明

### HTTP 請求參數

| 參數 | 類型 | 說明 |
|------|------|------|
| `url` | `str` | 請求 URL |
| `params` | `dict[str, str]` | 查詢參數 (可選) |
| `headers` | `dict[str, str]` | 額外請求頭 (可選) |
| `data` | `Any` | 請求體 (表單或原始資料) (可選) |
| `json` | `Any` | JSON 請求體 (可選) |
| `files` | `dict[str, Any]` | 檔案上傳欄位 (可選, 自動建構 multipart/form-data) |
| `timeout` | `float` | 本次請求超時 (秒) (可選, 覆蓋預設值) |
| `max_retries` | `int` | 本次最大重試次數 (可選, 覆蓋預設值) |

### ws_connect 參數

| 參數 | 類型 | 說明 |
|------|------|------|
| `url` | `str` | WebSocket 伺服器 URL |
| `headers` | `dict[str, str]` | 額外請求頭 (可選) |
| `heartbeat` | `float` | 心跳間隔秒數 (可選) |

## 超時與重試

```python
from ErisPulse.Core import Client

# 建立帶自訂超時的客戶端
client = Client(
    timeout=60,           # 請求總超時 60s
    connect_timeout=5,    # 連接超時 5s
    max_retries=3,        # 失敗自動重試 3 次
    retry_delay=2,        # 重試間隔 2s
)

# 單次請求覆蓋超時
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> 客戶端類從 2.8.0 起更名為 `Client`（`sdk.client` 屬性名不變）；舊名 `HttpClient` 保留為相容別名，老程式碼無需修改。

## 自訂預設頭

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## 請求統計

```python
from ErisPulse.Core import client

# 查看統計
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# 重置統計
client.reset_stats()
```

## 生命週期事件

### HTTP 請求事件

每次請求完成後觸發 `client.request` 事件，可用於監控：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket 連接事件

每次 WebSocket 連接建立後觸發 `client.ws.connect` 事件：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS 連接: {event_data['url']}")
```

## 上下文管理

```python
# 作為上下文管理器，自動關閉會話
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket 客戶端

透過 `client.ws_connect()` 建立 WebSocket 客戶端連接，回傳 `ClientWebSocket` 對象。客戶端和伺服器端 WebSocket 共享相同的 `WebSocketConnectionBase` 基類，send/receive/iter 接口完全一致；客戶端公共面均為 ErisPulse 自有類型（`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` 語義），底層物件僅經 `raw` 逃生艙暴露。

### 基本用法

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### 接收訊息

#### 高級方法 (推薦)

自動過濾訊息類型，斷開時拋出 `WebSocketDisconnect`（屬於 `ClientError` 家族）：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# 單條接收
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# 迭代接收 (自動在斷開時停止)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### 低級方法

使用 `receive()` 和 `iter_messages()` 處理原始訊息類型，可區分 `text` / `bytes` / `close` / `error`：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# 單條接收原始訊息
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# 迭代原始訊息 (CLOSE/ERROR 時自動停止)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"文本: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"二進位: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"關閉: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` 是統一的 WebSocket 訊息類型，不依賴底層庫：

| 屬性 | 類型 | 說明 |
|------|------|------|
| `type` | `str` | 訊息類型: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR`（`WSMessage.BINARY` 為 `BYTES` 兼容別名） |
| `data` | `Any` | 文本為 `str`、二進位為 `bytes`、關閉為 `None`、錯誤為描述字串 |
| `close_code` | `int \| None` | 關閉碼（僅 `CLOSE` 訊息提供） |
| `reason` | `str \| None` | 關閉原因（僅 `CLOSE` 訊息提供） |

### ClientWebSocket 屬性

| 屬性 | 類型 | 說明 |
|------|------|------|
| `url` | `str` | 握手請求 URL |
| `headers` | `HttpHeaders` | 握手請求頭（只讀大小寫不敏感映射） |
| `closed` | `bool` | 連接是否已關閉 |
| `close_code` | `int \| None` | 關閉碼（未知或未關閉時為 `None`） |
| `raw` | `object` | 底層原生物件（逃生艙，非穩定契約） |

### 生命週期鈎子

與 `服務端 WebSocketConnection` 一致，支援 `on_disconnect` 和 `on_error` 回呼：

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"連接斷開: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"連接錯誤: {error}")
```

### 關閉連接

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE 客戶端

透過 `client.sse()` 建立 `text/event-stream` 長連接，回傳 `ClientSseStream`：同時是異步上下文管理器與異步迭代器，按順序產出 `SseEvent`。

### 基本用法

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### 斷線重連

`last_event_id` 會作為 `Last-Event-ID` 請求頭發送（請求頭中已有同名頭時不覆蓋）；`stream.last_event_id` 記錄已接收事件的最近有效事件 ID：

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` 是統一的事件模型，不依賴底層 HTTP 庫：

| 屬性 | 類型 | 說明 |
|------|------|------|
| `event` | `str` | 事件類型，預設 `message` |
| `data` | `str` | 事件資料（多行 `data:` 以換行符拼接） |
| `id` | `str \| None` | 當前幀的 `id:` 字段值 |
| `retry` | `int \| None` | 當前幀的 `retry:` 重連間隔（毫秒） |

### 解析與生命週期

- 支援 LF / CRLF / CR 行尾與跨 chunk 行重組；位元輸入按 UTF-8 增量解碼
- `data:` 多行拼接；註解/心跳行（以 `:` 開頭）忽略；空行分幀，無 data 的塊不分發
- 非 2xx（>= 400）回應拋 `HTTPStatusError`，傳輸失敗拋 `ClientConnectionError` / `ClientTimeoutError` 等 `ClientError` 家族異常
- 退出 `async with`、提前 `break` 後離開上下文或任務取消都會關閉底層連接；`aclose()` 幂等

## 異常體系

ErisPulse 定義了統一的異常層級，透過 `sdk.client` 發起的請求會自動將底層請求庫異常轉換為 ErisPulse 異常。

> **向後相容**：直接使用底層庫（目前為 aiohttp）的舊模組/適配器完全不受影響。異常轉換僅在透過 `sdk.client` 發起請求時生效，直接使用底層庫的程式碼仍按其原生異常捕獲；兩種方式可以共存。
>
> **後端無關**：客戶端公共面（HTTP 回應、WS 訊息與連接屬性、SSE 事件與流）與異常體系不暴露底層庫類型；`raw` 為原生物件逃生艙。目前實現基於 aiohttp，後續可替換底層請求實現而保持公共契約不變。

### 異常層級

```
ErisPulseError
└── ClientError                  # 所有 HTTP/WS/SSE 客戶端請求異常的基類
    ├── ClientConnectionError    # 連接失敗 (DNS 解析失敗、連接被拒絕、網路不可達)
    ├── ClientTimeoutError       # 連接超時或請求超時
    ├── HTTPStatusError          # HTTP 4xx/5xx 狀態碼錯誤
    └── WebSocketError           # WebSocket 異常基類
        ├── WebSocketDisconnect  # WebSocket 連接斷開 (客戶端和伺服器通用)
        └── WebSocketHandshakeError  # WebSocket 握手失敗 (status / url)
```

### 異常捕獲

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

# HTTP 請求異常處理
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("無法連接到伺服器")
except ClientTimeoutError:
    print("請求超時")
except ClientError as e:
    print(f"請求失敗: {e}")

# WebSocket 異常處理
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"連接斷開: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"握手失敗: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket 錯誤: {e}")
```

### 統一捕獲

使用 `ClientError` 統一捕獲所有 HTTP/WS 客戶端請求異常：

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"客戶端錯誤: {e}")
```

### HTTPStatusError

當需要在請求後檢查狀態碼並拋出異常時，可手動使用：

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## 適配器中使用

適配器可使用全域客戶端或自行建立客戶端實例發送平台 API 請求：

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

> 也可透過 `from ErisPulse import sdk` 使用 `sdk.client`，效果相同。

## 最佳實踐

1. **優先使用全域客戶端**：使用 `from ErisPulse.Core import client` 獲取全域單例，便於框架統一管理和監控
2. **使用客戶端標準面**：用 `text()` / `json()` / `content` 與 `headers` / `url` 等自有類型訪問回應，未來更換底層實現無需修改程式碼；僅在抽象面表達不了時使用 `raw` 逃生艙
3. **使用 ErisPulse 異常體系**：透過 `sdk.client` 請求時捕獲 `ClientError` 而非底層庫異常，確保程式碼不依賴特定 HTTP 庫。直接使用底層庫的舊程式碼不受影響
4. **合理設定超時**：根據 API 回應速度設定合理的超時時間，避免長時間阻塞
5. **使用重試機制**：對不穩定的 API 啟用重試，提高可靠性
6. **監控請求統計**：透過 `sdk.client.stats` 或 `client.request` 生命週期事件監控請求情況
7. **WebSocket 使用高級方法**：優先使用 `iter_text` / `iter_json` 等高級方法，僅在需要區分訊息類型時使用 `iter_messages`；WS/SSE 公共面只使用自有類型與 `ClientError` 家族異常
8. **SSE 使用異步上下文**：用 `async with client.sse(url) as stream` 管理生命週期，提前退出或取消時自動釋放連接

## 相關文件

- [路由管理器](router.md) - HTTP/WebSocket 伺服器端路由（伺服器端 WebSocketConnection 與客戶端共享同一基類）
- [適配器開發指南](../developer-guide/adapters/getting-started.md) - 適配器中使用 HTTP 客戶端
- [生命週期管理](lifecycle.md) - 監聽請求事件