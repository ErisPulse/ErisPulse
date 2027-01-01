# `ErisPulse.Core.Bases.router` 模块

---

## 模块概述


ErisPulse 路由抽象基类

提供 HTTP 请求、WebSocket 连接与 SSE 事件发送的服务端抽象接口，
使模块和适配器无需直接依赖底层 web 框架即可处理网络请求。

> **提示**
> 1. HttpRequest / WebSocketConnection / SseEmitter 为 ErisPulse 自有抽象类型，后端无关
> 2. 路由边界层负责把自有抽象翻译到当前 web 栈；底层原生对象仅通过 .raw 访问（逃生舱，非稳定契约）
> 3. 服务端 WebSocket 收发使用 str/bytes/dict 语义方法与 WSMessage 载荷模型，断开抛出 ErisPulse.WebSocketDisconnect
> 4. SSE 事件经 SseEmitter 发送，request 属性为 HttpRequest
> 5. 路由注册 API (sdk.router.get/post/ws/sse 等) 无需任何类型注解即可自动注入抽象类型

---

## 函数列表


### `respond(data: Any = None, *, status_code: int = 200, message: str | None = None, headers: dict[str, str] | None = None) -> JsonResponse`

构造 JSON 响应（HTTP 路由推荐返回方式）

返回 ErisPulse 自有 :class:`JsonResponse`，由路由边界层翻译为当前
web 栈响应，与后端无关。``message`` 仅合并进 dict 响应体：data 为
dict 时浅拷贝后写入 ``message`` 键，其余情况构造 ``{"message": ...}``；
未传 message 且 data 非 None 时响应体即为 data。

- **data** (`Any`): 响应体数据（dict 原样作为响应体；None 且无 message 时为空对象）
- **status_code**: int HTTP 状态码 (默认: 200)
- **message** (`str | None`): 附加的业务消息，写入响应体 ``message`` 键
- **headers** (`dict[str, str] | None`): 额外响应头

**返回值** (`JsonResponse`): 可直接作为 handler 返回值

**示例**:

```python
@router.post("MyModule", "/login")
async def login(request: HttpRequest):
    if not valid(request):
        return respond(message="unauthorized", status_code=401)
    return respond({"user_id": 1}, message="ok")
```

---


## 类列表


### `class HttpRequest`

HTTP 请求抽象封装

模块可使用此类处理 HTTP 请求，无需直接依赖 FastAPI。

> **提示**
> 通过 .raw 属性可访问底层框架原生 Request 对象（逃生舱，非稳定契约）

**示例**:

```python
@sdk.router.get("MyModule", "/api/data")
async def get_data(request: HttpRequest):
    body = await request.json()
    return {"method": request.method, "body": body}
```


#### 方法列表


##### `__init__(request)`

- **request** (`object`): 底层框架 Request 对象

---


##### `method -> str`（property）

HTTP 方法

**返回值**: str HTTP 方法名 (GET, POST, PUT, DELETE 等)

---


##### `url -> URL`（property）

完整请求 URL

**返回值**: object URL 对象 (支持 str() 转换)

---


##### `base_url -> URL`（property）

基础 URL

**返回值**: object URL 对象

---


##### `headers -> Headers`（property）

请求头 (大小写不敏感)

**返回值**: object Headers 对象 (支持 .get(key) 和 in 操作符)

---


##### `query_params -> QueryParams`（property）

查询参数

**返回值**: object QueryParams 对象 (支持 .get(key) 和 .items())

---


##### `path_params -> dict[str, Any]`（property）

路径参数

**返回值** (`dict[str, Any]`): 路径参数字典

---


##### `cookies -> dict[str, str]`（property）

Cookie 字典

**返回值**: dict[str, str] Cookie 键值对

---


##### `client -> Address`（property）

客户端地址

**返回值** (`object | None`): 包含 .host 和 .port 属性的地址对象

---


##### `state -> State`（property）

请求级状态存储

**返回值** (`object`): 状态对象 (支持属性读写)

---


##### `app -> Starlette`（property）

ASGI 应用实例

**返回值** (`object`): 应用实例

---


##### `session -> dict[str, Any]`（property）

会话数据

**返回值** (`dict[str, Any]`): 会话数据 (需要 SessionMiddleware)

**内部方法**

---


##### `auth -> Any`（property）

认证信息

**返回值** (`Any`): 认证数据 (需要 AuthenticationMiddleware)

**内部方法**

---


##### `user -> Any`（property）

用户信息

**返回值** (`Any`): 用户数据 (需要 AuthenticationMiddleware)

**内部方法**

---


##### `raw -> Request`（property）

底层框架原生 Request 对象（逃生舱，非稳定契约）

**返回值** (`object`): 原生请求实例

---


##### `async body() -> bytes`

读取请求体原始字节

**返回值** (`bytes`): 请求体内容

---


##### `async json() -> Any`

解析请求体为 JSON

**返回值** (`Any`): 解析后的 JSON 数据

---


##### `async form(**kwargs) -> FormData`

解析表单数据

- **max_files** (`int`): 最大文件数 (默认: 1000)
- **max_fields** (`int`): 最大字段数 (默认: 1000)

**返回值**: object FormData 对象

---


##### `async stream() -> AsyncIterator[bytes]`

流式读取请求体

**返回值**: async generator 逐块返回请求体字节

---


##### `async close() -> None`

关闭请求资源

---


##### `async is_disconnected() -> bool`

检查客户端是否已断开连接

**返回值** (`bool`): 是否已断开

---


##### `url_for(name: str, /, **path_params: Any) -> str`

根据路由名反向生成 URL

- **name** (`str`): 路由名称
- **path_params** (`Any`): 路径参数

**返回值**: object URL 对象

---


### `class WebSocketConnection(WebSocketConnectionBase)`

服务端 WebSocket 连接抽象

ErisPulse 自有连接类型：内部持有当前 web 栈连接并做边界翻译，
公共方法、属性与异常均为自有类型。断开连接统一抛出
:class:`~ErisPulse.Core.Bases.errors.WebSocketDisconnect`。

> **提示**
> 1. 通过 .raw 属性可访问底层框架原生 WebSocket 对象（逃生舱，非稳定契约）
> 2. 处理器标注原生 WebSocket 类型时由边界层透传原生对象（逃生舱）
> 3. 使用 @ws.on_disconnect 和 @ws.on_error 注册生命周期回调
> 4. 语义收发：send_text/bytes/json、receive_text/bytes/json、iter_*；
> 载荷模型 WSMessage 与 receive_message/iter_messages
> 5. close 默认校验归属权限，框架内部路径用 close(force=True) 绕过

**示例**:

```python
@sdk.router.ws("MyModule", "/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"Disconnected: {reason}")
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```


#### 方法列表


##### `__init__(websocket, *, connection_id: str = '', namespace: str = '', owner: str = '', kind: str = 'server')`

- **websocket** (`object`): 底层框架 WebSocket 对象（边界翻译源）
- **connection_id** (`str`): 连接池分配的连接 id（未登记时为空串）
- **namespace** (`str`): 服务端路由命名空间
- **owner** (`str`): 归属 owner（模块名 / 平台名）
- **kind** (`str`): 连接种类（默认 "server"）

---


##### `url -> str`（property）

连接 URL 字符串

**返回值** (`str`): 完整连接 URL

---


##### `base_url -> str`（property）

基础 URL 字符串

**返回值** (`str`): 基础 URL

---


##### `headers -> HttpHeaders`（property）

请求头（只读、大小写不敏感）

**返回值** (`HttpHeaders`): 请求头映射

---


##### `query_params -> dict[str, str]`（property）

查询参数

**返回值** (`dict[str, str]`): 查询参数键值对

---


##### `path_params -> dict[str, Any]`（property）

路径参数

**返回值** (`dict[str, Any]`): 路径参数字典

---


##### `cookies -> dict[str, str]`（property）

Cookie 字典

**返回值**: dict[str, str] Cookie 键值对

---


##### `client -> ClientAddress | None`（property）

客户端地址

**返回值** (`ClientAddress | None`): 客户端主机与端口

---


##### `state -> ConnectionState`（property）

连接级状态存储（属性与字典访问透传到底层状态字典）

**返回值** (`ConnectionState`): 状态对象

---


##### `app -> Any`（property）

底层 ASGI 应用实例（逃生舱，非稳定契约）

**返回值** (`Any`): 应用实例

---


##### `session -> dict[str, Any]`（property）

会话数据（需会话中间件支持）

**返回值** (`dict[str, Any]`): 会话数据

---


##### `auth -> Any`（property）

认证信息（需认证中间件支持）

**返回值** (`Any`): 认证数据

---


##### `user -> Any`（property）

用户信息（需认证中间件支持）

**返回值** (`Any`): 用户数据

---


##### `closed -> bool`（property）

连接是否已关闭

**返回值** (`bool`): 是否已关闭（本地关闭、收到断开事件或后端状态为断开）

---


##### `close_code -> int | None`（property）

最近一次关闭码

**返回值** (`int | None`): 关闭码；尚未关闭时为 None

---


##### `close_reason -> str | None`（property）

最近一次关闭原因

**返回值** (`str | None`): 关闭原因；尚未关闭或未提供时为 None/空串

---


##### `_backend_disconnected() -> bool`

后端连接状态是否处于断开

**内部方法**
**返回值** (`bool`): 是否断开

---


##### `_mark_closed(code: int, reason: str | None) -> None`

记录关闭状态

**内部方法**
- **code** (`int`): 关闭码
- **reason** (`str | None`): 关闭原因

**返回值**: None 无返回值

---


##### `_translate_backend_exception(exc: BaseException, *, receiving: bool) -> BaseException | None`

将底层 web 栈异常翻译为 ErisPulse 自有异常

**内部方法**
无法识别的异常返回 None，由调用方原样抛出。

- **exc** (`BaseException`): 底层异常
- **receiving** (`bool`): 是否为接收路径

**返回值** (`BaseException | None`): 翻译后的自有异常或 None

---


##### `async _receive_operation(operation: Callable[[], Awaitable[Any]]) -> Any`

执行后端接收操作并翻译异常

**内部方法**
- **operation**: Callable[[], Awaitable[Any]] 后端接收操作

**返回值** (`Any`): 后端接收结果

**异常**: `WebSocketDisconnect` - 连接断开时

---


##### `async _send_operation(operation: Callable[[], Awaitable[Any]]) -> None`

执行后端发送操作并翻译异常

**内部方法**
- **operation**: Callable[[], Awaitable[Any]] 后端发送操作

**返回值**: None 无返回值

**异常**: `WebSocketError` - 连接已关闭或后端状态异常时

---


##### `async accept(subprotocol: str | None = None, headers: Iterable[tuple[bytes, bytes]] | None = None) -> None`

接受 WebSocket 连接

- **subprotocol** (`str | None`): 子协议 (可选)
- **headers**: Iterable[tuple[bytes, bytes]] | None 额外响应头 (可选)

**异常**: `WebSocketDisconnect` - 连接断开时

**异常**: `WebSocketError` - 连接已关闭时

---


##### `async _close(code: int = WS_CLOSE_NORMAL, reason: str | None = None) -> None`

实际关闭动作（权限校验见基类 close）

- **code** (`int`): 关闭码 (默认: 1000)
- **reason** (`str | None`): 关闭原因 (可选)

---


##### `async receive_text() -> str`

接收文本消息

**返回值** (`str`): 文本内容

**异常**: `WebSocketDisconnect` - 连接断开时（含关闭码与原因）

---


##### `async receive_bytes() -> bytes`

接收二进制消息

**返回值** (`bytes`): 二进制内容

**异常**: `WebSocketDisconnect` - 连接断开时（含关闭码与原因）

---


##### `async receive_json(mode: str = 'text') -> Any`

接收 JSON 消息

- **mode** (`str`): 接收模式 ("text" 或 "binary") (默认: "text")

**返回值** (`Any`): 解析后的 JSON 数据

**异常**: `WebSocketDisconnect` - 连接断开时（含关闭码与原因）

---


##### `async receive_message() -> WSMessage`

接收下一条消息载荷（自有 WSMessage 模型）

**返回值** (`WSMessage`): 消息对象（TEXT / BINARY / CLOSE / ERROR）

**异常**: `WebSocketDisconnect` - 连接已断开时

---


##### `async iter_messages() -> AsyncIterator[WSMessage]`

迭代消息载荷直到收到 CLOSE 或 ERROR

**返回值** (`AsyncIterator[WSMessage]`): 逐条返回消息对象

---


##### `async send_text(data: str) -> None`

发送文本消息

- **data** (`str`): 文本内容

**异常**: `WebSocketError` - 连接已关闭时

---


##### `async send_bytes(data: bytes) -> None`

发送二进制消息

- **data** (`bytes`): 二进制内容

**异常**: `WebSocketError` - 连接已关闭时

---


##### `async send_json(data: Any, mode: str = 'text') -> None`

发送 JSON 消息

- **data** (`Any`): 要序列化的数据
- **mode** (`str`): 发送模式 ("text" 或 "binary") (默认: "text")

**异常**: `WebSocketError` - 连接已关闭时

---


##### `async receive() -> dict`

低级 ASGI receive（逃生舱，非稳定契约）

**返回值** (`dict`): 后端 ASGI 消息

**内部方法**

---


##### `async send(message: dict) -> None`

低级 ASGI send（逃生舱，非稳定契约）

- **message** (`dict`): 后端 ASGI 消息

**内部方法**

---


### `class SseEmitter(_ConnectionIdentity)`

SSE (Server-Sent Events) 事件发送器 — 服务器无关的 SSE 协议实现

封装 SSE 协议的格式化细节，通过回调函数与服务器层解耦，
公共面不依赖具体 web 框架类型。

自动生成事件 ID，支持自定义事件类型和重试间隔。
连接经连接池登记后可被广播 / 分组 / 跨模块查看
（kind 为 ``"sse"``，``send`` 即广播的目标方法）。

> **提示**
> 1. 由框架自动创建，模块开发者只需在 handler 中接收 sse 参数
> 2. ``send()`` 方法自动处理 JSON 序列化（非 str 数据转为 JSON）
> 3. 通过 ``request`` 属性可访问客户端请求（HttpRequest：query params、headers 等）
> 4. 调用 ``close()`` 优雅关闭连接（默认校验归属权限）

**示例**:

```python
@sdk.router.sse("MyModule", "/events")
async def event_stream(sse: SseEmitter):
    sse.join_group("dashboard")
    while True:
        await sse.send({"msg": "hello"}, event="update")
        await asyncio.sleep(1)
```


#### 方法列表


##### `__init__(on_send: Callable[[str], Awaitable[None]], on_close: Callable[[], Awaitable[None]] | None = None, request: HttpRequest | None = None, *, connection_id: str = '', namespace: str = '', owner: str = '')`

- **on_send**: Callable[[str], Awaitable[None]] 回调函数，接收格式化后的 SSE 文本并发送到底层传输层
- **on_close**: Callable[[], Awaitable[None]] | None 可选回调函数，连接关闭时调用
- **request** (`HttpRequest | None`): 可选，客户端请求抽象
- **connection_id** (`str`): 连接池分配的连接 id（未登记时为空串）
- **namespace** (`str`): 服务端路由命名空间
- **owner** (`str`): 归属 owner（模块名 / 平台名）

---


##### `request -> HttpRequest | None`（property）

客户端请求抽象（HttpRequest）

可用于读取查询参数、请求头等客户端信息。

**返回值** (`HttpRequest | None`): 请求抽象实例或 None

---


##### `closed -> bool`（property）

连接是否已关闭

**返回值**: bool

---


##### `async send(data: Any = None, event: str | None = None, id: str | None = None, retry: int | None = None) -> None`

发送一个 SSE 事件

根据 SSE 协议自动格式化输出：
- ``event:`` 行（指定事件类型）
- ``id:`` 行（事件 ID，自动生成递增 ID）
- ``retry:`` 行（客户端重连间隔，毫秒）
- ``data:`` 行（事件数据，多行自动拆分）
- 末尾双换行结束一个事件

- **data**: 事件数据。非 str 类型自动 JSON 序列化。为 None 时仅发送事件类型
- **event**: 可选事件类型名
- **id**: 可选事件 ID，不传则自动生成
- **retry**: 可选重试间隔（毫秒）

**异常**: `RuntimeError` - 连接已关闭时抛出

**示例**:

```python
await sse.send({"msg": "hello"})
await sse.send("plain text", event="notice")
await sse.send({"error": "boom"}, event="error", id="err-1")
```

---


##### `async close(*, force: bool = False) -> None`

关闭 SSE 连接（默认校验归属权限）

非 owner 模块关闭他人连接时抛出
:class:`~ErisPulse.Core.Bases.errors.ConnectionPermissionError`；
运行时上下文为空（框架内部路径 / 未归因代码）时放行。
安全方法，可多次调用。第一次调用时触发 ``on_close`` 回调。

- **force** (`bool`): 跳过权限校验（框架内部回收路径使用）

**异常**: `ConnectionPermissionError` - 跨 owner 关闭且未 force 时

---

