# 路由管理器

> [!TIP]
> **什么时候需要读这篇**：需要 HTTP / WebSocket / SSE 路由（含连接池广播）时。不需要则跳过，不影响其它功能的使用。


ErisPulse 路由管理器提供统一的 HTTP、WebSocket 和 SSE 路由管理，支持多适配器路由注册和生命周期管理。路由、请求、WebSocket/SSE 与响应均通过 ErisPulse 自有抽象层表达（后端无关），边界层负责翻译到当前 web 栈（当前为 FastAPI + Uvicorn）。

## 概述

路由管理器的主要功能：

- **装饰器路由**：支持 `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` 装饰器快捷注册
- **自动注入**：路由处理器无需导入 FastAPI 类型，框架自动注入抽象对象
- **响应抽象**：处理器返回 ErisPulse 自有响应类（JSON / 文本 / HTML / 重定向 / 文件 / 流），后端无关、统一翻译
- **路由分组**：支持带前缀和版本号的 `RouteGroup`
- **路由中间件**：支持 glob 模式匹配的请求拦截
- **速率限制**：内置滑动窗口限流
- **CORS 支持**：一键开启跨域资源共享
- **安全头**：自动添加安全响应头
- **自动文档**：基于 OpenAPI 的交互式文档
- **WebSocket 支持**：完整的 WebSocket 连接管理、自定义认证和生命周期钩子
- **生命周期集成**：与 ErisPulse 生命周期系统深度集成
- **SSL/TLS 支持**：支持 HTTPS 和 WSS 安全连接
- **主页入口**：支持模块在根路由 `/` 注册快捷入口按钮，支持国际化

## 抽象类型

ErisPulse 提供了服务端抽象类型，使模块无需直接依赖底层 web 框架：

| 抽象类型 | 说明 |
|---------|------|
| `HttpRequest` | HTTP 请求封装（后端无关，`.raw` 为逃生舱） |
| `WebSocketConnection` | 服务端 WebSocket 连接抽象（自有收发方法 / 载荷模型 / 生命周期钩子） |
| `WebSocketDisconnect` | WebSocket 断开异常（自有异常体系，属性 `code` / `reason`） |
| `WSMessage` | WebSocket 消息载荷模型（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `WebSocketCloseCode` | WebSocket 关闭码常量（`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` 等） |
| `ClientAddress` | 客户端地址（`host` / `port`） |
| `ConnectionState` | 连接级状态存储（属性与字典访问） |
| `SseEmitter` | SSE 事件发送器（后端无关，`request` 为 `HttpRequest \| None`） |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / 纯文本 / HTML 响应语义模型 |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | 重定向 / 文件 / 流式响应语义模型 |

> `WebSocketConnection` 继承自 `WebSocketConnectionBase`，与客户端 WebSocket (`ClientWebSocket`) 共享相同的 send/receive/iter/close 接口。客户端和服务端 WebSocket 可以使用相同的业务逻辑代码。
>
> 请求、WebSocket 与 SSE 的公共契约全部为 ErisPulse 自有类型；底层原生对象仅通过 `.raw` 访问，或由处理器标注原生 `fastapi.WebSocket` / 返回原生 `fastapi.Response` 时透传。这些原生透传均为**逃生舱**（非稳定契约），业务代码应优先使用自有抽象类型。

### 响应模型（后端无关）

路由处理器可直接返回 ErisPulse 自有响应类（从根包导入），由路由边界统一翻译为当前 web 栈响应；公共契约不依赖任何具体 web 框架的响应类型。所有响应类共用 `status_code`（默认 200）、`headers`（`dict[str, str]`）与 `media_type` 字段。

| 响应类 | 构造参数 | 说明 |
|--------|---------|------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON 数据，默认 `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | 纯文本，默认 `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML 文本，默认 `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | 重定向，默认 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | 文件响应，可指定下载文件名 |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | 流式响应，同步/异步字节迭代器均可 |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | 原始字节响应基类（`ErisPulse.Core.Bases.HttpResponse`） |

```python
from ErisPulse import (
    JsonResponse,
    TextResponse,
    HtmlResponse,
    RedirectResponse,
    FileResponse,
    StreamResponse,
)

@router.get("/json")
async def get_json():
    return JsonResponse({"ok": True}, status_code=200, headers={"X-Custom": "1"})

@router.get("/text")
async def get_text():
    return TextResponse("plain text")

@router.get("/page")
async def get_page():
    return HtmlResponse("<h1>Hello</h1>")

@router.get("/old")
async def old_path():
    return RedirectResponse("/new", status_code=307)

@router.get("/file")
async def download():
    return FileResponse("/srv/files/report.pdf", filename="report.pdf")

@router.get("/stream")
async def stream():
    async def gen():
        yield b"chunk1"
        yield b"chunk2"
    return StreamResponse(gen(), media_type="application/octet-stream")
```

> 状态码、响应头与媒体类型在边界翻译时原样保留；`FileResponse` / `StreamResponse` 由当前 web 栈的对应传输实现承载。

## 装饰器路由（推荐）

### 注册形态：单参（推荐）与双参

装饰器路由支持两种形态，**推荐单参**——与命令 / 事件触发器一致，命名空间自动归属当前模块：

```python
from ErisPulse import router

# 单参（推荐）：自动归属 模块名/hello → 实际路径 /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# 单参 WebSocket：@ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# 双参：显式指定模块名（规则不变，跨模块/工具代码注册时使用）
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> 单参形态要求在模块/适配器**加载上下文**中注册（加载期框架已注入归属）；
> 在无归属上下文处调用会抛 `ValueError` 并提示显式传入模块名。

### HTTP 装饰器

```python
from ErisPulse import router, HttpRequest

# 也可显式标注抽象类型
@router.post("/data")
async def post_data(request: HttpRequest):
    data = await request.json()
    return {"received": data}

@router.put("/data/{item_id}")
async def update_data(request):
    return {"updated": True}

@router.delete("/data/{item_id}")
async def delete_data(request):
    return {"deleted": True}
```

> **自动注入规则**：当处理器第一个参数名为 `request` 或 `req` 且无 FastAPI 类型注解时，框架自动注入 `HttpRequest`。无参数或非请求参数名的处理器不受影响。

#### 响应返回约定（2.10+）

处理器可返回自有响应对象、元组约定或 `respond()` 帮助函数，边界层统一翻译：

```python
from ErisPulse import JsonResponse, TextResponse, respond

# 直接返回自有响应对象（推荐）
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# 元组约定：按 body 类型智能落型
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → 文本响应；bytes/bytearray → 原始字节响应；dict/list → JSON 响应
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() 返回自有 JsonResponse，message 仅合并进 dict 响应体
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **元组约定**：`(body, status_code)` / `(body, status_code, headers)`；`str` → `TextResponse`、`bytes` / `bytearray` → 原始字节 `HttpResponse`、`dict` / `list` → `JsonResponse`，其余类型按 JSON 处理
- **裸返回**：dict / str 保持既有原生行为不变
- **原生透传**：返回当前 web 栈的原生 `Response` 对象时原样透传，作为**逃生舱**（非稳定契约，优先使用自有响应类）

路径 / 查询参数直接用 FastAPI 原生注解即可（`item_id: int`、`page: int = 1`），
中间件见[路由中间件](#路由中间件)一节。

### WebSocket 装饰器

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# 基本 WebSocket（单参形态）：显式捕获自有断开异常
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"断开: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# 带生命周期钩子的 WebSocket
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"用户断开: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"连接错误: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 自有消息载荷模型：按类型分发文本 / 二进制 / 关闭事件
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"连接已关闭: code={ws.close_code}, reason={ws.close_reason}")

# 主动关闭：关闭码使用自有常量
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# 带认证的 WebSocket（令牌从环境变量读取，勿在代码中硬编码）
import os

async def ws_auth(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    expected = os.environ.get("ERISPULSE_WS_TOKEN", "")
    return bool(expected) and token == expected

@router.ws("secure_ws", auth_handler=ws_auth)
async def secure_ws_handler(ws):
    while True:
        data = await ws.receive_text()
        await ws.send_text(f"Echo: {data}")
```

`WebSocketConnection` 的公共属性与状态：

| 属性 / 方法 | 类型 | 说明 |
|-------------|------|------|
| `ws.url` / `ws.base_url` | `str` | 连接 URL / 基础 URL |
| `ws.headers` | `HttpHeaders` | 请求头（只读、大小写不敏感） |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | 查询参数 / 路径参数 / Cookie |
| `ws.client` | `ClientAddress \| None` | 客户端地址（`host` / `port`） |
| `ws.state` | `ConnectionState` | 连接级状态（属性与字典读写） |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | 连接关闭状态与关闭原因 |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | 语义接收；断开时抛出 `WebSocketDisconnect` |
| `receive_message` / `iter_messages` | `WSMessage` | 自有载荷模型接收（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `send_text` / `send_bytes` / `send_json` | `None` | 语义发送 |
| `close(code=1000, reason=None)` | `None` | 关闭连接，默认校验归属权限 |
| `accept(subprotocol=None, headers=None)` | `None` | 接受连接 |
| `ws.raw` | `object` | 底层原生对象（逃生舱，非稳定契约） |

> **注意**：WebSocket 处理器和认证处理器也支持自动注入。无需参数注解即可获得 `WebSocketConnection`；仅在逃生舱场景才标注原生 WebSocket 类型（如 `fastapi.WebSocket`，非稳定契约），推荐始终使用抽象类型。

### SSE（Server-Sent Events）

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# 处理器第一参声明 request / HttpRequest 时注入 HttpRequest
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request 与会话请求同为 HttpRequest 抽象
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` 公共面只使用自有类型（`request` 为 `HttpRequest | None`）：

| 方法 / 属性 | 说明 |
|-------------|------|
| `sse.send(data, event=None, id=None, retry=None)` | 发送 SSE 事件；非 `str` 的 `data` 自动 JSON 序列化 |
| `sse.close(force=False)` | 关闭 SSE 连接（默认校验归属权限，可多次调用） |
| `sse.closed` | 连接是否已关闭 |
| `sse.request` | 客户端请求抽象（`HttpRequest \| None`，可读取查询参数、请求头等） |

### 连接自动登记（连接池，2.10+）

`@ws` / `@sse` 建立的连接**默认自动登记**进框架连接池（`track=False` 可关闭）：
handler 内 `ws.id` / `ws.join_group(...)` 可用，任意模块可
`connections.list(namespace=...)` 查看本模块连接、向分组广播。
详见[连接池与广播](connections.md)。

## 传统注册方式

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# 基本注册
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# 带限流和文档信息
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="数据接口",
    tags=["API"],
)
```

### WebSocket 注册

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 基本注册
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# 带认证的注册（推荐）
async def auth_handler(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    return token == "secret"

router.register_websocket(
    module_name="my_module",
    path="/secure_ws",
    handler=websocket_handler,
    auth_handler=auth_handler,
)
```

**参数说明：**

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `module_name` | 模块名称（必须） | - |
| `path` | WebSocket 路径 | - |
| `handler` | 处理函数 | - |
| `auth_handler` | 认证函数，返回 `False` 会自动关闭连接 | `None` |
| `auto_accept` | 是否自动 `accept()` | `True` |

> **推荐**：使用 `auth_handler` 进行连接确认，而非关闭 `auto_accept`。仅在你需要完全控制连接流程时才设置 `auto_accept=False`。

## WebSocket 生命周期钩子

`WebSocketConnection` 提供了断开连接和错误的回调注册，无需手动 try/catch：

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # 装饰器方式注册
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"断开原因: {reason}")

    # 也可直接调用
    async def on_err(ws, error=""):
        print(f"错误: {error}")
    ws.on_error(on_err)

    # 正常业务逻辑
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## 路由分组

```python
# 创建带前缀的路由组
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# 实际路径: /my_module/v1/users
```

## 路由中间件

中间件支持 glob 模式匹配路径，按参数自动区分前置 / 后置：参数中含名为 `response` 的项（且参数数 ≥ 2）即为后置中间件，否则为前置中间件。

```python
from ErisPulse import JsonResponse

# 前置中间件：(request) -> request | Response
# 返回 Response（自有响应类或原生响应）即短路：后续中间件与处理器不再执行
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# 后置中间件：(request, response) -> response
# 返回 Response（自有响应类或原生响应）即替换响应；返回 None 表示保持原响应
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

执行顺序：全局前置 → 路由前置 → 处理器 → 路由后置（逆序）→ 全局后置（逆序）。

## 请求关联 ID（X-Request-ID）

从 2.7.0 起，每个 HTTP 请求都会携带一个 `X-Request-ID` 关联 ID，用于日志 / 链路追踪串联：

- **生成规则**：优先沿用客户端传入的 `X-Request-ID` 请求头（分布式追踪场景）；否则自动生成 UUID
- **响应头**：响应会回写 `X-Request-ID`，方便客户端把请求与日志对应
- **生命周期事件**：`server.request` 与 `server.response` 事件数据中新增 `request_id` 字段

```python
# 在模块中监听请求事件，按 request_id 串联请求-响应
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

客户端可自定义 ID 以便跨服务追踪：

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## 速率限制

使用滑动窗口算法对路由进行限流：

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

速率限制格式：`{次数}/{时间窗口}`，如 `10/minute`、`100/hour`。

## CORS 配置

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

也可通过 `config.toml` 配置：

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## 安全头

```python
router.setup_security_headers()
```

自动添加 `X-Content-Type-Options`、`X-Frame-Options`、`X-XSS-Protection` 等安全头。

也可通过 `config.toml` 配置：

```toml
[router.security]
enabled = true
```

## 自动文档

Router 默认启用 OpenAPI 交互式文档：

```python
# 禁用文档
router.disable_docs()

# 自定义文档信息
router.set_docs_info(
    title="My API",
    description="API 文档",
    version="1.0.0"
)
```

## 路径处理

路由路径会自动添加模块名称作为前缀，避免冲突：

```python
# 注册路径 "/api" 到模块 "my_module"
# 实际访问路径为 "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> 路由路径（含模块名前缀）**大小写敏感**。注册时的模块名是什么大小写，实际路径就是什么大小写：模块名为 `Test` 时注册 `/api` 的实际路径是 `/Test/api`，访问 `/test/api` 将返回 404。

## 系统路由

路由管理器自动提供以下系统路由：

### 健康检查

```
GET /health
# 返回:
{"status": "ok", "service": "ErisPulse Router"}
```

### 根页面

```
GET /
# 返回 ErisPulse 品牌页
```

根路由 `/` 显示 ErisPulse 品牌页面，自动检测 Dashboard 可用性并添加入口按钮。

## 主页入口

路由管理器允许外部模块在根路由 `/` 上注册快捷入口按钮，方便用户快速访问各模块的管理页面。

### 注册入口

```python
# 简单注册
router.register_home_entry(
    name="我的面板",
    url="/mymodule/admin",
)

# 带图标的注册（SVG）
router.register_home_entry(
    name="控制台",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# 支持国际化的注册（项目 i18n 字典格式）
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "我的面板"},
    url="/mymodule/admin",
)
```

**参数说明：**

| 参数 | 类型 | 说明 | 必填 |
|------|------|------|------|
| `name` | `str` / `dict` | 按钮显示文本；传入 `{"i18n": "key", "default": "文本"}` 字典时使用国际化 | 是 |
| `url` | `str` | 按钮链接地址 | 是 |
| `icon_svg` | `str` | 可选 SVG 图标标记 | 否 |

### Dashboard 自动注册

当检测到 `sdk.Dashboard` 可用时，路由管理器自动在入口列表首位添加 Dashboard 按钮，无需手动注册。

## 生命周期集成

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"服务器已启动: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("服务器正在停止...")
```

## 请求对象高阶属性

`HttpRequest` 除 `method` / `query` / `headers` / `json` / `body` 基础面外，
还透出高阶能力（鉴权中间件、断连感知长任务常用）：

| 属性 / 方法 | 说明 |
|-------------|------|
| `request.session` | 会话 dict（需会话中间件支持），跨请求保持 |
| `request.auth` | 认证信息（认证中间件写入） |
| `request.user` | 当前用户对象（认证中间件写入） |
| `request.url_for(name, **params)` | 反向路由：按路由名生成 URL |
| `await request.is_disconnected()` | 客户端是否已断连（SSE / 长任务轮询退出用） |
| `request.raw` | 底层 Starlette 请求对象（逃生舱，见下节兼容性说明） |

## 逃生舱：router.app 与原生对象

`router.app` 直接暴露底层 FastAPI 应用实例（惰性创建，首次访问加载 web
栈并注册核心路由），覆盖装饰器表达不了的场景——挂载子应用、全局中间件、
接入当前 web 生态：

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # 依赖当前 FastAPI/Starlette 原生能力
```

> [!WARNING]
> **兼容性边界**：`router.app`、`.raw` 属性（`request.raw` / `ws.raw` / `sse.request.raw`）、
> 处理器标注原生 WebSocket 类型（`fastapi.WebSocket`）以及直接返回原生 `fastapi.Response`
> 都是逃生舱而非稳定契约——拿到的是当前 web 栈（FastAPI/Starlette）的实例/响应。
> 框架日后若迁移底层 web 实现，依赖 `app` 内部结构（中间件顺序、Starlette 特定 API）
> 或原生类型构造的代码会遇到**破坏性变更**。优先使用 `@router.http` / `HttpRequest` /
> `WebSocketConnection` / `SseEmitter` 与自有响应类（`JsonResponse` / `TextResponse` 等）
> 抽象层，把原生调用的使用收敛在模块的独立适配层里——迁移时只需改一处。

## 最佳实践

1. **优先使用抽象类型**：使用 `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` 与自有响应类（`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`），避免硬依赖底层框架
2. **利用自动注入**：处理器第一个参数命名为 `request` 或 `req`，无需任何类型注解即可获得 `HttpRequest`
3. **单参形态优先**：模块加载上下文中优先单参形态（自动归属命名空间）；跨模块/工具代码注册时显式传模块名
4. **使用路由分组**：对同一模块的多个路由使用 `group()` 组织
5. **安全性考虑**：为敏感操作实现认证机制和安全头
6. **合理限流**：对高频接口设置速率限制
7. **使用生命周期钩子与自有异常**：通过 `@ws.on_disconnect` / `@ws.on_error` 处理 WebSocket 生命周期，收发断开统一捕获 `WebSocketDisconnect`
8. **逃生舱收敛使用**：`router.app` / `.raw` / 原生类型标注 / 原生响应透传仅在抽象层表达不了时使用，并把依赖收敛到单点，降低框架底层迁移时的适配面

## 相关文档

- [网络客户端](client.md) - 使用内置请求客户端发送请求
- [模块开发指南](../developer-guide/modules/getting-started.md) - 了解模块路由注册
- [最佳实践](../developer-guide/modules/best-practices.md) - 路由使用建议
