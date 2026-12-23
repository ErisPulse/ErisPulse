# 网络客户端

> [!TIP]
> **什么时候需要读这篇**：需要出站 HTTP / WebSocket / SSE 请求时。不需要则跳过，不影响其它功能的使用。


ErisPulse 提供了统一的网络客户端，聚合了 HTTP 请求、WebSocket 连接、SSE 事件流和连接池管理。客户端公共访问面（响应、消息、事件、头映射、异常族）均为 ErisPulse 自有抽象类型（后端无关），模块和适配器**必须优先使用**此客户端，而非自行导入第三方 HTTP 库；当前内部实现基于 aiohttp，底层对象仅通过 `raw` 逃生舱暴露。

## 概述

网络客户端的主要功能：

- **统一接口**：提供 `get` / `post` / `put` / `delete` / `patch` / `request` 方法
- **WebSocket 客户端**：通过 `ws_connect` 建立客户端 WebSocket 连接，统一产出自有 `WSMessage`
- **SSE 客户端**：通过 `sse` 建立 `text/event-stream` 长连接，增量解析为自有 `SseEvent`
- **自动日志**：所有请求自动记录日志和统计信息
- **生命周期集成**：每次请求触发 `client.request` 生命周期事件，WS 连接触发 `client.ws.connect` 事件
- **重试支持**：可配置自动重试次数和间隔
- **超时控制**：独立的连接超时和请求超时
- **连接池复用**：内置 HTTP 会话连接池管理（当前实现基于 aiohttp）
- **异常体系**：底层请求库异常自动转换为 ErisPulse 异常 (`ClientError` 体系)

## 快速开始

### HTTP 请求

```python
from ErisPulse.Core import client

# GET 请求
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST 请求
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket 连接

```python
from ErisPulse import client   # 2.10+ 根导入（ErisPulse.Core.client 深路径仍兼容）

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### 出站连接自动入池（2.10+）

`ws_connect` 建立的连接**默认自动登记**进框架连接池（`track=False` 可关闭）：
可被 `connections.list(owner=...)` 查看、向其广播；连接关闭 / 远端断开自动注销；
**模块卸载 / 适配器停止时框架统一关闭**其名下全部出站连接，杜绝泄漏。

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # 已登记：连接 id 与归属

# owner 上下文不可用（如工具线程回调）时显式指定归属，卸载才能自动回收：
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

详见[连接池与广播](connections.md)。

## HttpResponse

所有请求方法返回 `HttpResponse` 对象，公共访问面均为 ErisPulse 自有类型：

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP 状态码 (如 200, 404)
resp.reason       # str | None - 状态描述 (如 "OK")
resp.headers      # HttpHeaders - 只读、大小写不敏感的响应头映射
resp.content      # bytes - 响应体原始字节（已预读缓存）
resp.content_type # str | None - Content-Type
resp.charset      # str | None - 字符编码
resp.url          # str - 最终 URL (可能因重定向变化)
resp.raw          # 底层原生响应对象（逃生舱，非稳定契约）

# 标准读取面
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # 解析 JSON
text = await resp.text("gbk")  # 指定编码
```

**标准面与逃生舱**：

- **标准面**：`status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` 与 `read()` / `text()` / `json()`。其中 `headers` 为 ErisPulse 自有只读大小写不敏感映射（支持 `headers["Content-Type"]`、`in`、`.get()`），`url` 为字符串，`content` 为 `bytes`；业务代码不接触底层库类型。
- **逃生舱**：`raw` 保留底层原生响应对象（逃生舱，非稳定契约），仅在抽象面表达不了时使用；框架更换后端实现时 `raw` 的结构可能破坏性变更。`read()` / `text()` / `json()` 与 `content` 始终是推荐访问面。

## 请求方法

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

# JSON 请求体
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# 表单请求体
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# 原始数据
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# 文件上传 (使用 files 参数，无需导入底层请求库)
# 格式: {字段名: 文件对象/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "头像"},            # 可选: 同时携带普通表单字段
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# 简化写法: 直接传文件对象
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# 内存数据直接上传 (无需落盘)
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

## 参数说明

### HTTP 请求参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | 请求 URL |
| `params` | `dict[str, str]` | 查询参数 (可选) |
| `headers` | `dict[str, str]` | 额外请求头 (可选) |
| `data` | `Any` | 请求体 (表单或原始数据) (可选) |
| `json` | `Any` | JSON 请求体 (可选) |
| `files` | `dict[str, Any]` | 文件上传字段 (可选, 自动构建 multipart/form-data) |
| `timeout` | `float` | 本次请求超时 (秒) (可选, 覆盖默认值) |
| `max_retries` | `int` | 本次最大重试次数 (可选, 覆盖默认值) |

### ws_connect 参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | WebSocket 服务器 URL |
| `headers` | `dict[str, str]` | 额外请求头 (可选) |
| `heartbeat` | `float` | 心跳间隔秒数 (可选) |

## 超时与重试

```python
from ErisPulse.Core import Client

# 创建带自定义超时的客户端
client = Client(
    timeout=60,           # 请求总超时 60s
    connect_timeout=5,    # 连接超时 5s
    max_retries=3,        # 失败自动重试 3 次
    retry_delay=2,        # 重试间隔 2s
)

# 单次请求覆盖超时
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> 客户端类从 2.8.0 起更名为 `Client`（`sdk.client` 属性名不变）；旧名 `HttpClient` 保留为兼容别名，老代码无需修改。

## 自定义默认头

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## 请求统计

```python
from ErisPulse.Core import client

# 查看统计
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# 重置统计
client.reset_stats()
```

## 生命周期事件

### HTTP 请求事件

每次请求完成后触发 `client.request` 事件，可用于监控：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket 连接事件

每次 WebSocket 连接建立后触发 `client.ws.connect` 事件：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS 连接: {event_data['url']}")
```

## 上下文管理

```python
# 作为上下文管理器，自动关闭会话
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket 客户端

通过 `client.ws_connect()` 建立 WebSocket 客户端连接，返回 `ClientWebSocket` 对象。客户端和服务端 WebSocket 共享相同的 `WebSocketConnectionBase` 基类，send/receive/iter 接口完全一致；客户端公共面均为 ErisPulse 自有类型（`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` 语义），底层对象仅经 `raw` 逃生舱暴露。

### 基本用法

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### 接收消息

#### 高级方法 (推荐)

自动过滤消息类型，断开时抛出 `WebSocketDisconnect`（属于 `ClientError` 家族）：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# 单条接收
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# 迭代接收 (自动在断开时停止)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### 低级方法

使用 `receive()` 和 `iter_messages()` 处理原始消息类型，可区分 `text` / `bytes` / `close` / `error`：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# 单条接收原始消息
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# 迭代原始消息 (CLOSE/ERROR 时自动停止)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"文本: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"二进制: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"关闭: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` 是统一的 WebSocket 消息类型，不依赖底层库：

| 属性 | 类型 | 说明 |
|------|------|------|
| `type` | `str` | 消息类型: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR`（`WSMessage.BINARY` 为 `BYTES` 兼容别名） |
| `data` | `Any` | 文本为 `str`、二进制为 `bytes`、关闭为 `None`、错误为描述字符串 |
| `close_code` | `int \| None` | 关闭码（仅 `CLOSE` 消息提供） |
| `reason` | `str \| None` | 关闭原因（仅 `CLOSE` 消息提供） |

### ClientWebSocket 属性

| 属性 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | 握手请求 URL |
| `headers` | `HttpHeaders` | 握手请求头（只读大小写不敏感映射） |
| `closed` | `bool` | 连接是否已关闭 |
| `close_code` | `int \| None` | 关闭码（未知或未关闭时为 `None`） |
| `raw` | `object` | 底层原生对象（逃生舱，非稳定契约） |

### 生命周期钩子

与 `服务端 WebSocketConnection` 一致，支持 `on_disconnect` 和 `on_error` 回调：

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"连接断开: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"连接错误: {error}")
```

### 关闭连接

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE 客户端

通过 `client.sse()` 建立 `text/event-stream` 长连接，返回 `ClientSseStream`：同时是异步上下文管理器与异步迭代器，按顺序产出 `SseEvent`。

### 基本用法

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### 断线重连

`last_event_id` 会作为 `Last-Event-ID` 请求头发送（请求头中已有同名头时不覆盖）；`stream.last_event_id` 记录已接收事件的最近有效事件 ID：

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` 是统一的事件模型，不依赖底层 HTTP 库：

| 属性 | 类型 | 说明 |
|------|------|------|
| `event` | `str` | 事件类型，默认 `message` |
| `data` | `str` | 事件数据（多行 `data:` 以换行符拼接） |
| `id` | `str \| None` | 当前帧的 `id:` 字段值 |
| `retry` | `int \| None` | 当前帧的 `retry:` 重连间隔（毫秒） |

### 解析与生命周期

- 支持 LF / CRLF / CR 行尾与跨 chunk 行重组；字节输入按 UTF-8 增量解码
- `data:` 多行拼接；注释/心跳行（以 `:` 开头）忽略；空行分帧，无 data 的块不分发
- 非 2xx（>= 400）响应抛 `HTTPStatusError`，传输失败抛 `ClientConnectionError` / `ClientTimeoutError` 等 `ClientError` 家族异常
- 退出 `async with`、提前 `break` 后离开上下文或任务取消都会关闭底层连接；`aclose()` 幂等

## 异常体系

ErisPulse 定义了统一的异常层级，通过 `sdk.client` 发起的请求会自动将底层请求库异常转换为 ErisPulse 异常。

> **向后兼容**：直接使用底层库（当前为 aiohttp）的旧模块/适配器完全不受影响。异常转换仅在通过 `sdk.client` 发起请求时生效，直接使用底层库的代码仍按其原生异常捕获；两种方式可以共存。
>
> **后端无关**：客户端公共面（HTTP 响应、WS 消息与连接属性、SSE 事件与流）与异常体系不暴露底层库类型；`raw` 为原生对象逃生舱。当前实现基于 aiohttp，后续可替换底层请求实现而保持公共契约不变。

### 异常层级

```
ErisPulseError
└── ClientError                  # 所有 HTTP/WS/SSE 客户端请求异常的基类
    ├── ClientConnectionError    # 连接失败 (DNS 解析失败、连接被拒绝、网络不可达)
    ├── ClientTimeoutError       # 连接超时或请求超时
    ├── HTTPStatusError          # HTTP 4xx/5xx 状态码错误
    └── WebSocketError           # WebSocket 异常基类
        ├── WebSocketDisconnect  # WebSocket 连接断开 (客户端和服务端通用)
        └── WebSocketHandshakeError  # WebSocket 握手失败 (status / url)
```

### 异常捕获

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

# HTTP 请求异常处理
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("无法连接到服务器")
except ClientTimeoutError:
    print("请求超时")
except ClientError as e:
    print(f"请求失败: {e}")

# WebSocket 异常处理
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"连接断开: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"握手失败: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket 错误: {e}")
```

### 统一捕获

使用 `ClientError` 统一捕获所有 HTTP/WS 客户端请求异常：

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"客户端错误: {e}")
```

### HTTPStatusError

当需要在请求后检查状态码并抛出异常时，可手动使用：

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## 适配器中使用

适配器可使用全局客户端或自行创建客户端实例发送平台 API 请求：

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
            self.logger.error(f"API 调用失败: {e}")
            raise
```

> 也可通过 `from ErisPulse import sdk` 使用 `sdk.client`，效果相同。

## 最佳实践

1. **优先使用全局客户端**：使用 `from ErisPulse.Core import client` 获取全局单例，便于框架统一管理和监控
2. **使用客户端标准面**：用 `text()` / `json()` / `content` 与 `headers` / `url` 等自有类型访问响应，未来更换底层实现无需修改代码；仅在抽象面表达不了时使用 `raw` 逃生舱
3. **使用 ErisPulse 异常体系**：通过 `sdk.client` 请求时捕获 `ClientError` 而非底层库异常，确保代码不依赖特定 HTTP 库。直接使用底层库的旧代码不受影响
4. **合理设置超时**：根据 API 响应速度设置合理的超时时间，避免长时间阻塞
5. **使用重试机制**：对不稳定的 API 启用重试，提高可靠性
6. **监控请求统计**：通过 `sdk.client.stats` 或 `client.request` 生命周期事件监控请求情况
7. **WebSocket 使用高级方法**：优先使用 `iter_text` / `iter_json` 等高级方法，仅在需要区分消息类型时使用 `iter_messages`；WS/SSE 公共面只使用自有类型与 `ClientError` 家族异常
8. **SSE 使用异步上下文**：用 `async with client.sse(url) as stream` 管理生命周期，提前退出或取消时自动释放连接

## 相关文档

- [路由管理器](router.md) - HTTP/WebSocket 服务端路由（服务端 WebSocketConnection 与客户端共享同一基类）
- [适配器开发指南](../developer-guide/adapters/getting-started.md) - 适配器中使用 HTTP 客户端
- [生命周期管理](lifecycle.md) - 监听请求事件
