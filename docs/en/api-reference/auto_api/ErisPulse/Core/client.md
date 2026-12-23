# `ErisPulse.Core.client` 模块

---

## 模块概述


ErisPulse HTTP/WS/SSE 客户端

基于 aiohttp 的统一 HTTP、WebSocket 与 SSE 客户端实现，提供完整的
请求/响应/WS/SSE 抽象。模块和适配器应优先使用此客户端发送 HTTP 请求、
建立 WS/SSE 连接，而非自行导入 aiohttp。

底层 aiohttp 异常会在内部捕获并转换为 ErisPulse 异常体系，
确保业务代码不依赖任何特定 HTTP 库。

> **提示**
> 1. 使用 sdk.client 获取全局客户端单例
> 2. 支持 get / post / put / delete / patch / request / ws_connect / sse 等方法
> 3. aiohttp 异常自动转换为 ErisPulse 异常 (ClientError 体系)
> 4. 自动记录请求日志和统计信息

---

## 类列表


### `class HttpResponse(BaseHttpResponse)`

HTTP 响应封装

提供统一的响应访问接口，并自动读取与缓存响应体，避免重复读取。
公共访问面均为 ErisPulse 自有类型：``headers`` 为只读大小写不敏感
映射、``url`` 为字符串、``content`` 为原始字节。

> **提示**
> 1. 标准面：``status`` / ``reason`` / ``headers`` / ``content_type`` /
> ``charset`` / ``url`` / ``content`` 与 ``read()`` / ``text()`` /
> ``json()``
> 2. 通过 .raw 属性可访问底层原生响应对象（逃生舱，非稳定契约）

**示例**:

```python
resp = await sdk.client.get("https://httpbin.org/get")
print(resp.status)
data = await resp.json()
```


#### 方法列表


##### `__init__(response: Any) -> None`

- **response** (`Any`): 底层框架 Response 对象

---


##### `status -> int`（property）

HTTP 状态码

**返回值** (`int`): 状态码 (如 200, 404)

---


##### `reason -> str | None`（property）

状态描述

**返回值** (`str | None`): 状态原因短语

---


##### `headers -> HttpHeaders`（property）

响应头（ErisPulse 自有只读大小写不敏感映射）

**返回值** (`HttpHeaders`): 响应头映射

---


##### `content -> bytes`（property）

响应体原始字节

经 ``client.request`` 返回时已预读并缓存；尚未读取时为空字节串。

**返回值** (`bytes`): 响应体原始字节

---


##### `content_type -> str | None`（property）

Content-Type 值

**返回值** (`str | None`): 内容类型

---


##### `charset -> str | None`（property）

字符编码

**返回值** (`str | None`): 编码名称

---


##### `url -> str`（property）

响应 URL 字符串 (可能因重定向而与请求 URL 不同)

**返回值** (`str`): 最终 URL

---


##### `raw -> Any`（property）

底层框架原生 Response 对象（逃生舱，非稳定契约）

**返回值** (`object`): 原生响应实例

---


##### `async read() -> bytes`

读取响应体原始字节 (自动缓存)

**返回值** (`bytes`): 响应体内容

---


##### `async _eager_read() -> None`

**内部方法** 预读响应体入缓存（不重复读取）

---


##### `async text(encoding: str | None = None) -> str`

解码响应体为文本

- **encoding** (`str | None`): 指定编码；缺省用响应自身编码，再缺省 utf-8

**返回值** (`str`): 响应体文本

---


##### `async json(**kwargs: Any) -> Any`

解析响应体为 JSON

- **kwargs** (`Any`): 透传 json.loads 的关键字参数

**返回值** (`Any`): 解析结果

---


##### `async __aenter__() -> HttpResponse`

异步上下文入口

**返回值** (`HttpResponse`): 自身

---


##### `async __aexit__(*args: Any) -> None`

异步上下文出口：释放底层响应连接（幂等）

- **args** (`Any`): 上下文异常信息（不使用）

**返回值** (`None`): 无返回值

---


### `class ClientWebSocket(BaseClientWebSocket)`

客户端 WebSocket 连接

提供统一的 WebSocket 客户端接口。公共属性与消息模型均为 ErisPulse
自有类型，连接、握手与断开异常统一映射到 ClientError 家族。
通过 sdk.client.ws_connect() 获取实例。

> **提示**
> 1. 使用 iter_text/iter_bytes/iter_json 自动过滤消息类型
> 2. 使用 receive/iter_messages 处理原始消息类型 (如 CLOSE/ERROR)
> 3. 通过 .raw 属性可访问底层原生对象（逃生舱，非稳定契约）

**示例**:

```python
ws = await sdk.client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```


#### 方法列表


##### `__init__(ws: Any, *, url: str | None = None, headers: Mapping[str, str] | HttpHeaders | None = None) -> None`

- **ws** (`Any`): 底层框架 WebSocket 对象
- **url** (`str | None`): 握手请求 URL
- **headers** (`Mapping[str, str] | HttpHeaders | None`): 握手请求头快照

---


##### `closed -> bool`（property）

连接是否已关闭

**返回值** (`bool`): 是否已关闭

---


##### `close_code -> int | None`（property）

连接关闭码

**返回值** (`int | None`): 关闭码（未知或未关闭时为 None）

---


##### `_translate_ws_error(exc: Exception) -> ClientError`

**内部方法**
将底层 WebSocket 传输异常转换为 ErisPulse ClientError 家族

---


##### `async send_text(data: str) -> None`

发送文本消息

- **data** (`str`): 文本内容

**返回值** (`None`): 无返回值

**异常**: `WebSocketError` - 连接已关闭

**异常**: `WebSocketDisconnect` - 发送过程中连接断开

---


##### `async send_bytes(data: bytes) -> None`

发送二进制消息

- **data** (`bytes`): 二进制内容

**返回值** (`None`): 无返回值

**异常**: `WebSocketError` - 连接已关闭

**异常**: `WebSocketDisconnect` - 发送过程中连接断开

---


##### `async send_json(data: Any, mode: str = 'text') -> None`

发送 JSON 消息

- **data** (`Any`): 要序列化的数据
- **mode** (`str`): 发送模式 ("text" 或 "binary") (默认: "text")

**返回值** (`None`): 无返回值

**异常**: `WebSocketError` - 连接已关闭

**异常**: `WebSocketDisconnect` - 发送过程中连接断开

---


##### `_convert_ws_msg(msg: Any) -> WSMessage`

转换底层 WS 消息为 ErisPulse WSMessage

**内部方法**
- **msg** (`Any`): 底层 WS 消息

**返回值** (`WSMessage`): 统一消息对象

---


##### `_note_closed() -> None`

**内部方法**
远端断开感知：被动关闭不经 close()，在接收路径同步注销登记

---


##### `async receive() -> WSMessage`

接收原始消息

**返回值** (`WSMessage`): 消息对象（type / data / close_code / reason）

---


##### `async receive_text() -> str`

接收文本消息

**返回值** (`str`): 文本内容

**异常**: `WebSocketDisconnect` - 连接断开时

**异常**: `WebSocketError` - 收到非文本消息时

---


##### `async receive_bytes() -> bytes`

接收二进制消息

**返回值** (`bytes`): 二进制内容

**异常**: `WebSocketDisconnect` - 连接断开时

**异常**: `WebSocketError` - 收到非二进制消息时

---


##### `async receive_json(mode: str = 'text') -> Any`

接收 JSON 消息

- **mode** (`str`): 接收模式 ("text" 或 "binary") (默认: "text")

**返回值** (`Any`): 解析后的 JSON 数据

**异常**: `WebSocketDisconnect` - 连接断开时

---


##### `async _close(code: int = WS_CLOSE_NORMAL, reason: str | None = None) -> None`

实际关闭动作（权限校验见基类 close）

- **code** (`int`): 关闭码 (默认: 1000)
- **reason** (`str | None`): 关闭原因 (可选)

---


### `class _AiohttpSseTransport`

**内部方法**
将底层流式 HTTP 响应适配为 SSE 传输面（状态 / 头 / 字节块迭代）


#### 方法列表


##### `status -> int`（property）

HTTP 状态码

**返回值** (`int`): 状态码

---


##### `reason -> str | None`（property）

状态描述

**返回值** (`str | None`): 原因短语

---


##### `headers -> HttpHeaders`（property）

响应头（自有只读映射）

**返回值** (`HttpHeaders`): 响应头

---


##### `async iter_bytes() -> AsyncIterator[bytes]`

按到达顺序迭代响应体字节块

**返回值** (`AsyncIterator[bytes]`): 字节块迭代器

---


### `class ClientSseStream(BaseSseStream)`

SSE 客户端事件流

同时是异步上下文管理器与异步迭代器，按顺序产出 :class:`SseEvent`。
通过 sdk.client.sse() 获取实例；退出 ``async with`` 或调用 ``aclose()``
会关闭底层连接，取消迭代同样触发连接清理。

**示例**:

```python
async with sdk.client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
```


#### 方法列表


##### `__init__(url: str, event_iter: AsyncIterator[SseEvent], *, last_event_id: str | None = None, parser: SseParser | None = None) -> None`

- **url**: str SSE 端点 URL
- **event_iter** (`AsyncIterator[SseEvent]`): 事件异步迭代器
- **last_event_id** (`str | None`): 初始事件 ID（断线重连位置）
- **parser** (`SseParser | None`): 流使用的增量解析器（用于跟踪事件 ID）

---


##### `url -> str`（property）

流端点 URL

**返回值**: str URL 字符串

---


##### `closed -> bool`（property）

流是否已关闭

**返回值** (`bool`): 是否已关闭

---


##### `last_event_id -> str | None`（property）

已接收事件的最近有效事件 ID

**返回值** (`str | None`): 事件 ID

---


##### `__aiter__() -> ClientSseStream`

返回异步迭代器（自身）

**返回值** (`ClientSseStream`): 流对象

---


##### `async __anext__() -> SseEvent`

读取下一个 SSE 事件

**返回值** (`SseEvent`): 事件对象

**异常**: `StopAsyncIteration` - 流结束

---


##### `async aclose() -> None`

关闭流并释放底层连接（幂等）

---


##### `async __aenter__() -> ClientSseStream`

异步上下文入口

**返回值** (`ClientSseStream`): 流对象

---


##### `async __aexit__(*args: Any) -> None`

异步上下文出口：关闭流

- **args** (`Any`): 上下文异常信息（不使用）

**返回值**: None 无返回值

---


### `class Client(BaseClient)`

HTTP/WS/SSE 客户端

提供统一的异步 HTTP 请求、WebSocket 连接与 SSE 事件流接口。
自动管理连接池和会话生命周期，底层异常自动转换为 ErisPulse 异常。

> **提示**
> 1. 通过 sdk.client 获取全局单例，也可自行实例化
> 2. 使用 get/post/put/delete/patch 快捷方法或通用 request 方法
> 3. 使用 ws_connect 建立 WebSocket 连接、sse 建立 SSE 事件流
> 4. 支持 ErisPulse 异常体系，业务代码不依赖底层请求库
> 5. 所有请求自动通过 lifecycle 发送事件，可用于监控

**示例**:

```python
resp = await sdk.client.get("https://httpbin.org/get")
data = await resp.json()

ws = await sdk.client.ws_connect("wss://example.com/ws")
await ws.send_text("Hello")

async with sdk.client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.data)
```


#### 方法列表


##### `__init__(*, timeout: float | None = None, connect_timeout: float | None = None, max_retries: int | None = None, retry_delay: float | None = None, headers: dict[str, str] | None = None, user_agent: str | None = None, proxy: str | None = None) -> None`

- **timeout** (`float | None`): 请求总超时 (秒) (默认: 30)
- **connect_timeout** (`float | None`): 连接超时 (秒) (默认: 10)
- **max_retries** (`int`): 最大重试次数 (默认: 1)
- **retry_delay** (`float`): 重试间隔 (秒) (默认: 1)
- **headers** (`dict[str, str]`): 全局默认请求头 (可选)
- **user_agent**: str User-Agent 字符串 (可选)
- **proxy** (`str | None`): 代理 URL（如 http://127.0.0.1:7890），为 None 时自动检测环境变量

---


##### `_build_session_kwargs(timeout)`

构建 aiohttp.ClientSession 参数，自动注入代理

---


##### `async close() -> None`

关闭 HTTP 与 WebSocket 会话并清空引用（幂等）

**返回值** (`None`): 无返回值

---


##### `_build_form_data(data: Any, files: dict[str, Any]) -> Any`

从 data 和 files 构建 multipart/form-data 请求体

- **data** (`Any`): 表单数据 (dict 时合并进 FormData)
- **files** (`dict[str, Any]`): 文件字段

**返回值**: 构建完成的 multipart/form-data 请求体对象

**异常**: `ValueError` - data 为非 dict 类型且不为 None

---


##### `async request(method: str, url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, data: Any = None, json: Any = None, files: dict[str, Any] | None = None, timeout: float | None = None, max_retries: int | None = None, **kwargs) -> HttpResponse`

发送 HTTP 请求

- **method**: str HTTP 方法 (GET, POST, PUT, DELETE, PATCH 等)
- **url** (`str`): 请求 URL
- **params** (`dict[str, str] | None`): 查询参数 (可选)
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)
- **data** (`Any`): 请求体 (表单或原始数据) (可选)
- **json**: Any JSON 请求体 (可选)
- **files** (`dict[str, Any] | None`): 文件上传字段 (可选, 自动构建 multipart/form-data)
- **timeout** (`float | None`): 本次请求超时 (秒) (可选, 覆盖默认值)
- **max_retries** (`int | None`): 本次最大重试次数 (可选, 覆盖默认值)
- **kwargs**: 传递给底层请求的额外参数

**返回值** (`HttpResponse`): 响应对象

**异常**: `ClientConnectionError` - 连接失败

**异常**: `ClientTimeoutError` - 请求超时

**异常**: `ClientError` - 其他客户端错误

**示例**:

```python
resp = await client.request("GET", "https://httpbin.org/get", params={"q": "test"})
```

---


##### `async ws_connect(url: str, *, headers: dict[str, str] | None = None, heartbeat: float | None = DEFAULT_WS_CLIENT_HEARTBEAT_SECS, timeout: float | None = None, track: bool = True, owner: str | None = None, **kwargs) -> ClientWebSocket`

建立 WebSocket 连接

- **url**: str WebSocket 服务器 URL
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)
- **heartbeat** (`float | None`): 心跳间隔秒数 (可选)
- **timeout** (`float | None`): 连接超时秒数 (默认: DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS)
- **track** (`bool`): 是否将连接自动登记进连接池（默认 True）
- **owner** (`str | None`): 连接归属者（默认取当前 owner 上下文；

              上下文不可用时建议显式传模块名，卸载时框架按其统一关闭）
- **kwargs**: 传递给底层 ws_connect 的额外参数

**返回值**: ClientWebSocket WebSocket 连接对象

**异常**: `ClientConnectionError` - 连接失败

**异常**: `ClientTimeoutError` - 握手超时

**异常**: `WebSocketHandshakeError` - 握手被拒绝

**异常**: `ClientError` - 其他客户端错误

**示例**:

```python
ws = await sdk.client.ws_connect("wss://example.com/ws", heartbeat=30)
ws.id  # 已登记，可被 connections 查询/广播
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

---


##### `async _open_stream(method: str, url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, timeout: float | None = None, **kwargs: Any) -> AsyncIterator[Any]`

**内部方法** 建立流式 HTTP 响应并产出字节块迭代传输对象

---


##### `async _open_sse_transport(url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, timeout: float | None = None, **kwargs: Any) -> AsyncIterator[Any]`

**内部方法**
建立 SSE 流式 HTTP 传输并产出适配后的传输对象

---


##### `async stream(method: str, url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, timeout: float | None = None, **kwargs: Any) -> AsyncIterator[Any]`

建立流式 HTTP 响应（按块读取，不在内存中预读完整响应体）

返回异步上下文管理器，退出上下文时关闭底层连接。产出的响应对象提供
``status`` / ``reason`` / ``headers`` 与 ``iter_bytes()`` 异步迭代器，
便于下载大文件时边读边做大小限制 / 流式落盘。

- **method**: str HTTP 方法（GET / POST 等）
- **url** (`str`): 请求 URL
- **params** (`dict[str, str] | None`): 查询参数（可选）
- **headers** (`dict[str, str] | None`): 额外请求头（可选）
- **timeout** (`float | None`): 本次请求超时秒数（可选）
- **kwargs**: 传递给底层流式请求的额外参数

**返回值**: 异步上下文管理器，产出流式响应对象

**异常**: `ClientConnectionError` - 连接失败

**异常**: `ClientTimeoutError` - 请求超时

**异常**: `ClientError` - 其他客户端错误

**示例**:

```python
async with sdk.client.stream("GET", "https://example.com/big.bin") as resp:
    async for chunk in resp.iter_bytes():
        process(chunk)
```

---


##### `_translate_stream_exception(exc: Exception) -> ClientError`

**内部方法**
将 SSE 传输异常转换为 ErisPulse ClientError 家族

---


##### `async _sse_event_stream(url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, timeout: float | None = None, parser: SseParser | None = None, **kwargs: Any) -> AsyncIterator[SseEvent]`

**内部方法**
SSE 事件异步生成器：打开流式传输、增量解析并产出 SseEvent

---


##### `sse(url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, last_event_id: str | None = None, timeout: float | None = None, **kwargs: Any) -> ClientSseStream`

建立 SSE (Server-Sent Events) 事件流

返回异步上下文管理器与异步迭代器：进入 ``async with`` 后按顺序迭代
:class:`SseEvent`；退出上下文或取消迭代会关闭底层连接。
非 2xx（>= 400）响应抛 :class:`HTTPStatusError`，传输失败抛
:class:`ClientConnectionError` / :class:`ClientTimeoutError` 等
ClientError 家族异常。

- **url**: str SSE 端点 URL
- **params** (`dict[str, str] | None`): 查询参数 (可选)
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)
- **last_event_id** (`str | None`): 断线重连的 Last-Event-ID 请求头 (可选)
- **timeout** (`float | None`): 本次请求超时秒数 (可选)
- **kwargs**: 传递给底层流式请求的额外参数

**返回值**: ClientSseStream SSE 事件流对象

**示例**:

```python
async with sdk.client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
```

---


##### `async get(url: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, **kwargs) -> HttpResponse`

发送 GET 请求

- **url** (`str`): 请求 URL
- **params** (`dict[str, str] | None`): 查询参数 (可选)
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)

**返回值** (`HttpResponse`): 响应对象

**示例**:

```python
resp = await client.get("https://httpbin.org/get", params={"q": "test"})
data = await resp.json()
```

---


##### `async post(url: str, *, data: Any = None, json: Any = None, files: dict[str, Any] | None = None, headers: dict[str, str] | None = None, **kwargs) -> HttpResponse`

发送 POST 请求

- **url** (`str`): 请求 URL
- **data** (`Any`): 请求体 (表单或原始数据) (可选)
- **json**: Any JSON 请求体 (可选)
- **files** (`dict[str, Any] | None`): 文件上传字段 (可选, 自动构建 multipart/form-data)
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)

**返回值** (`HttpResponse`): 响应对象

**示例**:

```python
resp = await client.post("https://httpbin.org/post", json={"key": "value"})
```

---


##### `async put(url: str, *, data: Any = None, json: Any = None, files: dict[str, Any] | None = None, headers: dict[str, str] | None = None, **kwargs) -> HttpResponse`

发送 PUT 请求

- **url** (`str`): 请求 URL
- **data** (`Any`): 请求体 (可选)
- **json**: Any JSON 请求体 (可选)
- **files** (`dict[str, Any] | None`): 文件上传字段 (可选, 自动构建 multipart/form-data)
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)

**返回值** (`HttpResponse`): 响应对象

---


##### `async delete(url: str, *, headers: dict[str, str] | None = None, **kwargs) -> HttpResponse`

发送 DELETE 请求

- **url** (`str`): 请求 URL
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)

**返回值** (`HttpResponse`): 响应对象

---


##### `async patch(url: str, *, data: Any = None, json: Any = None, files: dict[str, Any] | None = None, headers: dict[str, str] | None = None, **kwargs) -> HttpResponse`

发送 PATCH 请求

- **url** (`str`): 请求 URL
- **data** (`Any`): 请求体 (可选)
- **json**: Any JSON 请求体 (可选)
- **files** (`dict[str, Any] | None`): 文件上传字段 (可选, 自动构建 multipart/form-data)
- **headers** (`dict[str, str] | None`): 额外请求头 (可选)

**返回值** (`HttpResponse`): 响应对象

---


##### `stats -> dict[str, int | float]`（property）

请求统计

**返回值** (`dict`): 统计数据（total_requests / total_errors 等，含

    latency_p50_ms / latency_p95_ms 请求延迟分位；无采样时为 0）

---


##### `reset_stats() -> None`

重置统计数据

---


##### `async __aenter__() -> Client`

异步上下文入口

**返回值** (`Client`): 自身

---


##### `async __aexit__(*args: Any) -> None`

异步上下文出口：关闭会话

- **args** (`Any`): 上下文异常信息（不使用）

**返回值** (`None`): 无返回值

---

