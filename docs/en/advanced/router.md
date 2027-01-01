# Router Manager

> [!TIP]
> **When to read this**: When you need HTTP / WebSocket / SSE routing (including connection pool broadcasting). If not needed, skip this section; it won't affect the use of other features.

The ErisPulse Router Manager provides unified routing management for HTTP, WebSocket, and SSE, supporting multi-adapter route registration and lifecycle management. Routes, requests, WebSocket/SSE, and responses are all expressed through ErisPulse's own abstraction layer (backend-agnostic), with the boundary layer responsible for translating them into the current web stack (currently FastAPI + Uvicorn).

## Overview

The main features of the router manager:

- **Decorator-based routing**: Supports quick registration via `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` decorators
- **Automatic injection**: Route handlers do not require importing FastAPI types; the framework automatically injects abstract objects
- **Response abstraction**: Handlers return ErisPulse's native response classes (JSON / Text / HTML / Redirect / File / Stream), backend-agnostic and uniformly translated
- **Route grouping**: Supports `RouteGroup` with prefixes and version numbers
- **Route middleware**: Supports request interception with glob pattern matching
- **Rate limiting**: Built-in sliding window rate limiting
- **CORS support**: One-click enablement of Cross-Origin Resource Sharing
- **Security headers**: Automatically adds security response headers
- **Automatic documentation**: Interactive documentation based on OpenAPI
- **WebSocket support**: Complete WebSocket connection management, custom authentication, and lifecycle hooks
- **Lifecycle integration**: Deep integration with ErisPulse's lifecycle system
- **SSL/TLS support**: Supports HTTPS and WSS secure connections
- **Home page entry**: Supports modules registering quick entry buttons on the root route `/`, with internationalization support

## Abstract Types

ErisPulse provides server-side abstract types, allowing modules to avoid direct dependencies on underlying web frameworks:

| Abstract Type | Description |
|---------------|-------------|
| `HttpRequest` | HTTP request encapsulation (backend-agnostic, `.raw` is an escape hatch) |
| `WebSocketConnection` | Server-side WebSocket connection abstraction (own send/receive methods / payload model / lifecycle hooks) |
| `WebSocketDisconnect` | WebSocket disconnect exception (own exception system, attributes `code` / `reason`) |
| `WSMessage` | WebSocket message payload model (`TEXT` / `BINARY` / `CLOSE` / `ERROR`) |
| `WebSocketCloseCode` | WebSocket close code constants (`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` etc.) |
| `ClientAddress` | Client address (`host` / `port`) |
| `ConnectionState` | Connection-level state storage (attributes and dictionary access) |
| `SseEmitter` | SSE event emitter (backend-agnostic, `request` is `HttpRequest \| None`) |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / plain text / HTML response semantic models |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | Redirect / file / stream response semantic models |

> `WebSocketConnection` inherits from `WebSocketConnectionBase`, sharing the same send/receive/iter/close interface with client-side WebSocket (`ClientWebSocket`). The same business logic code can be used by both client and server WebSocket connections.
>
> The common contracts for requests, WebSocket, and SSE are all ErisPulse's own types; underlying native objects are only accessible via `.raw`, or passed through when handlers annotate native `fastapi.WebSocket` / return native `fastapi.Response`. These native passes-through are **escape hatches** (not stable contracts), and business code should prefer using native abstract types.

### Response Models (Backend-Agnostic)

Route handlers can directly return ErisPulse's own response classes (imported from the root package), which are uniformly translated by the routing boundary into the current web stack's response; the public contract does not depend on any specific web framework's response type. All response classes share the `status_code` (default 200), `headers` (`dict[str, str]`), and `media_type` fields.

| Response Class | Constructor Parameters | Description |
|----------------|------------------------|-------------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON data, default `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | Plain text, default `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML text, default `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | Redirect, default 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | File response, optional download filename |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | Stream response, supports both synchronous and asynchronous byte iterators |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | Base class for raw byte responses (`ErisPulse.Core.Bases.HttpResponse`) |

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

> Status codes, response headers, and media types are preserved unchanged during boundary translation; `FileResponse` / `StreamResponse` are carried by the corresponding transport implementation of the current web stack.

## Decorator Routing (Recommended)

### Registration Forms: Single-Parameter (Recommended) and Dual-Parameter

Decorator routing supports two forms, **single-parameter is recommended**—consistent with command/event triggers, with namespace automatically assigned to the current module:

```python
from ErisPulse import router

# Single-parameter (recommended): automatically assigned to module/hello → actual path /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# Single-parameter WebSocket: @ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# Dual-parameter: explicitly specify module name (rules remain unchanged, use for cross-module/tool code registration)
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> The single-parameter form requires registration within the module/adapter **loading context** (the framework injects the namespace during loading);
> Calling it outside a context without namespace assignment will raise a `ValueError` and prompt for explicit module name.

### HTTP Decorators

```python
from ErisPulse import router, HttpRequest

# You can also explicitly annotate abstract types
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

> **Automatic Injection Rule**: When the first parameter of the handler is named `request` or `req` and has no FastAPI type annotation, the framework automatically injects `HttpRequest`. Handlers without parameters or with non-request parameter names are unaffected.

#### Response Return Convention (2.10+)

Handlers can return custom response objects, tuple conventions, or `respond()` helper functions, which are uniformly translated by the boundary layer:

```python
from ErisPulse import JsonResponse, TextResponse, respond

# Directly return custom response objects (recommended)
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# Tuple convention: intelligently assign types based on body type
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → TextResponse; bytes/bytearray → raw byte HttpResponse; dict/list → JsonResponse
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() returns a custom JsonResponse, message is only merged into dict response body
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **Tuple Convention**: `(body, status_code)` / `(body, status_code, headers)`; `str` → `TextResponse`, `bytes` / `bytearray` → raw byte `HttpResponse`, `dict` / `list` → `JsonResponse`, other types are handled as JSON
- **Raw Return**: dict / str maintains existing native behavior unchanged
- **Native Pass-through**: Returning the native `Response` object of the current web stack passes it through as-is, serving as an **escape hatch** (not part of stable contract, prefer using custom response classes)

Path/query parameters can be directly annotated using FastAPI native annotations (`item_id: int`, `page: int = 1`), and middleware is covered in the [Routing Middleware](#routing-middleware) section.

### WebSocket Decorators

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# Basic WebSocket (single-parameter form): explicitly catch custom disconnect exception
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"Disconnected: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# WebSocket with lifecycle hooks
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"User disconnected: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"Connection error: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# Custom message payload model: dispatch text / binary / close events by type
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"Connection closed: code={ws.close_code}, reason={ws.close_reason}")

# Manual close: use custom close code constants
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# WebSocket with authentication (token read from environment variable, do not hardcode in code)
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

Public properties and states of `WebSocketConnection`:

| Property / Method | Type | Description |
|-------------------|------|-------------|
| `ws.url` / `ws.base_url` | `str` | Connection URL / base URL |
| `ws.headers` | `HttpHeaders` | Request headers (read-only, case-insensitive) |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | Query parameters / path parameters / cookies |
| `ws.client` | `ClientAddress \| None` | Client address (`host` / `port`) |
| `ws.state` | `ConnectionState` | Connection-level state (read/write as attributes or dictionary) |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | Connection closed status and reason |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | Semantic receive; raises `WebSocketDisconnect` on disconnect |
| `receive_message` / `iter_messages` | `WSMessage` | Custom payload model receive (`TEXT` / `BINARY` / `CLOSE` / `ERROR`) |
| `send_text` / `send_bytes` / `send_json` | `None` | Semantic send |
| `close(code=1000, reason=None)` | `None` | Close connection, default checks ownership permissions |
| `accept(subprotocol=None, headers=None)` | `None` | Accept connection |
| `ws.raw` | `object` | Underlying native object (escape hatch, not part of stable contract) |

> **Note**: WebSocket handlers and authentication handlers also support automatic injection. You can obtain `WebSocketConnection` without parameter annotations; only use native WebSocket types (e.g., `fastapi.WebSocket`, not part of stable contract) in escape hatch scenarios. It is recommended to always use abstract types.

### SSE (Server-Sent Events)

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# When the first parameter is declared as request / HttpRequest, HttpRequest is injected
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request and session request are both HttpRequest abstractions
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` uses only its own types (request is `HttpRequest | None`):

| Method / Property | Description |
|-------------------|-------------|
| `sse.send(data, event=None, id=None, retry=None)` | Send an SSE event; non-str `data` is automatically JSON serialized |
| `sse.close(force=False)` | Close the SSE connection (default checks ownership permissions, can be called multiple times) |
| `sse.closed` | Whether the connection is closed |
| `sse.request` | Client request abstraction (`HttpRequest \| None`, can read query parameters, request headers, etc.) |

### Automatic Connection Registration (Connection Pool, 2.10+)

Connections established via `@ws` / `@sse` are **automatically registered** into the framework connection pool (set `track=False` to disable):
Inside the handler, `ws.id` / `ws.join_group(...)` are available, and any module can
`connections.list(namespace=...)` to view connections in the current module and broadcast to groups.
See [Connection Pool and Broadcasting](connections.md).

## Traditional Registration Method

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# Basic registration
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# With rate limiting and documentation information
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="Data interface",
    tags=["API"],
)
```

### WebSocket Registration

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# Basic registration
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# Registration with authentication (recommended)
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

**Parameter Description:**

| Parameter | Description | Default Value |
|-----------|-------------|---------------|
| `module_name` | Module name (required) | - |
| `path` | WebSocket path | - |
| `handler` | Handler function | - |
| `auth_handler` | Authentication function, returns `False` to automatically close connection | `None` |
| `auto_accept` | Whether to automatically `accept()` | `True` |

> **Recommended**: Use `auth_handler` for connection confirmation, rather than setting `auto_accept`. Only set `auto_accept=False` when you need complete control over the connection flow.

## WebSocket Lifecycle Hooks

`WebSocketConnection` provides callbacks for disconnection and errors, eliminating the need for manual try/catch:

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # Decorator-style registration
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"Disconnect reason: {reason}")

    # Can also call directly
    async def on_err(ws, error=""):
        print(f"Error: {error}")
    ws.on_error(on_err)

    # Normal business logic
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## Route Grouping

```python
# Create a route group with a prefix
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# Actual path: /my_module/v1/users
```

## Router Middleware

Middleware supports glob pattern matching for paths and automatically distinguishes between pre and post based on parameters. If a parameter named `response` exists (and the number of parameters is ≥ 2), it is considered a post middleware; otherwise, it is a pre middleware.

```python
from ErisPulse import JsonResponse

# Pre middleware: (request) -> request | Response
# Returning a Response (either a custom response class or native response) short-circuits execution: subsequent middlewares and handlers are not executed.
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# Post middleware: (request, response) -> response
# Returning a Response (either a custom response class or native response) replaces the response; returning None keeps the original response.
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

Execution order: Global pre → Route pre → Handler → Route post (reverse order) → Global post (reverse order).

## Request Correlation ID (X-Request-ID)

Starting from 2.7.0, each HTTP request carries an `X-Request-ID` correlation ID for log / trace linkage:

- **Generation Rule**: Prefer to reuse the `X-Request-ID` request header from the client (distributed tracing scenario); otherwise, generate a UUID
- **Response Header**: The response will write back the `X-Request-ID`, making it easy for the client to correlate requests with logs
- **Lifecycle Events**: The `server.request` and `server.response` event data now include a `request_id` field

```python
# In a module, listen for request events and trace requests/responses by request_id
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

Clients can customize the ID for cross-service tracing:

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## Rate Limiting

Rate-limit routes using a sliding window algorithm:

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

Rate limiting format: `{count}/{time_window}`, e.g., `10/minute`, `100/hour`.

## CORS Configuration

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

CORS can also be configured via `config.toml`:

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## Security Headers

```python
router.setup_security_headers()
```

Automatically adds security headers such as `X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection`, etc.

CORS can also be configured via `config.toml`:

```toml
[router.security]
enabled = true
```

## Automatic Documentation

The Router enables OpenAPI interactive documentation by default:

```python
# Disable documentation
router.disable_docs()

# Customize documentation information
router.set_docs_info(
    title="My API",
    description="API documentation",
    version="1.0.0"
)
```

## Path Handling

Route paths are automatically prefixed with the module name to avoid conflicts:

```python
# Register path "/api" to module "my_module"
# Actual access path is "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> Route paths (including module name prefix) are **case-sensitive**. The registered module name's case determines the actual path: if the module name is `Test` and `/api` is registered, the actual path is `/Test/api`, and accessing `/test/api` will return 404.

## System Routes

The router manager automatically provides the following system routes:

### Health Check

```
GET /health
# Returns:
{"status": "ok", "service": "ErisPulse Router"}
```

### Root Page

```
GET /
# Returns ErisPulse branded page
```

The root route `/` displays the ErisPulse branded page, automatically detecting Dashboard availability and adding an entry button.

## Home Page Entry

The router manager allows external modules to register quick entry buttons on the root route `/`, making it convenient for users to quickly access each module's management page.

### Registering Entry

```python
# Simple registration
router.register_home_entry(
    name="My Panel",
    url="/mymodule/admin",
)

# Registration with icon (SVG)
router.register_home_entry(
    name="Dashboard",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# Internationalization support (project i18n dictionary format)
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "My Panel"},
    url="/mymodule/admin",
)
```

**Parameter Description:**

| Parameter | Type | Description | Required |
|-----------|------|-------------|----------|
| `name` | `str` / `dict` | Button display text; if `{"i18n": "key", "default": "text"}` is passed, use internationalization | Yes |
| `url` | `str` | Button link address | Yes |
| `icon_svg` | `str` | Optional SVG icon markup | No |

### Dashboard Auto-Registration

When `sdk.Dashboard` is detected as available, the router manager automatically adds a Dashboard button at the beginning of the entry list, without requiring manual registration.

## Lifecycle Integration

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"Server started: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("Server is stopping...")
```

## Advanced Request Object Properties

Besides basic properties (`method` / `query` / `headers` / `json` / `body`), `HttpRequest` exposes advanced capabilities (useful for authentication middleware, disconnect-aware long-running tasks):

| Property / Method | Description |
|-------------------|-------------|
| `request.session` | Session dict (requires session middleware support), persists across requests |
| `request.auth` | Authentication information (written by authentication middleware) |
| `request.user` | Current user object (written by authentication middleware) |
| `request.url_for(name, **params)` | Reverse routing: generate URL by route name |
| `await request.is_disconnected()` | Whether the client has disconnected (used for SSE / long task polling exit) |
| `request.raw` | Underlying Starlette request object (escape hatch, see compatibility note below) |

## Escape Hatch: router.app and Native Objects

`router.app` directly exposes the underlying FastAPI application instance (created lazily, loaded with the web stack and core routes on first access), providing an escape hatch for scenarios that decorators cannot express—such as mounting sub-applications and global middleware, and integrating with the current web ecosystem:

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # Leverage native FastAPI/Starlette capabilities
```

> [!WARNING]
> **Compatibility Boundary**: The `router.app` and `.raw` attributes (`request.raw` / `ws.raw` / `sse.request.raw`), handlers annotated with native WebSocket types (`fastapi.WebSocket`), and directly returning native `fastapi.Response` objects are escape hatches rather than stable contracts—these expose the current web stack (FastAPI/Starlette) instance or response. If the framework migrates its underlying web implementation in the future, code relying on `app`'s internal structure (middleware order, Starlette-specific APIs) or constructing native types may encounter **breaking changes**. Prioritize using the `@router.http` / `HttpRequest` / `WebSocketConnection` / `SseEmitter` and custom response classes (`JsonResponse` / `TextResponse`, etc.) abstraction layer, and confine native calls to a dedicated adapter layer within the module—this way, migration requires changes in only one place.

## Best Practices

1. **Prefer abstract types**: Use `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` along with custom response classes (`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`), avoiding hard dependencies on the underlying framework.
2. **Leverage automatic injection**: If the first parameter of a handler is named `request` or `req`, it will automatically receive an `HttpRequest` without any type annotation.
3. **Prefer single-parameter form**: In module loading context, prefer single-parameter form (automatic namespace assignment); when registering across modules or in utility code, explicitly pass the module name.
4. **Use route grouping**: Group multiple routes of the same module using `group()`.
5. **Security considerations**: Implement authentication mechanisms and security headers for sensitive operations.
6. **Reasonable rate limiting**: Set rate limits for high-frequency interfaces.
7. **Use lifecycle hooks and custom exceptions**: Handle WebSocket lifecycle via `@ws.on_disconnect` / `@ws.on_error`, and uniformly catch `WebSocketDisconnect` for connection closure and message transmission.
8. **Use escape hatches sparingly**: Use `router.app` / `.raw` / native type annotations / native response passthrough only when abstract layers cannot express requirements, and consolidate dependencies to a single point to minimize adaptation surface during framework-level migration.

## Related Documentation

- [Network Client](client.md) - Use the built-in request client to send requests
- [Module Development Guide](../developer-guide/modules/getting-started.md) - Learn about module route registration
- [Best Practices](../developer-guide/modules/best-practices.md) - Routing usage recommendations