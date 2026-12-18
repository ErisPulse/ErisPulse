# Network Client

> [!TIP]
> **When to read this**: When you need outbound HTTP / WebSocket / SSE requests. Skip if not needed, as it does not affect the use of other features.

ErisPulse provides a unified network client that aggregates HTTP requests, WebSocket connections, SSE event streams, and connection pool management. The client's public interface (responses, messages, events, header maps, exception families) consists of ErisPulse-native abstract types (backend-agnostic). Modules and adapters **must** prefer using this client over importing third-party HTTP libraries directly; the current internal implementation is based on aiohttp, with the underlying object exposed only through the `raw` escape hatch.

## Overview

The main features of the network client are:

- **Unified Interface**: Provides `get` / `post` / `put` / `delete` / `patch` / `request` methods
- **WebSocket Client**: Establishes a client WebSocket connection via `ws_connect`, producing a native `WSMessage`
- **SSE Client**: Establishes a `text/event-stream` long connection via `sse`, incrementally parsing into a native `SseEvent`
- **Automatic Logging**: All requests are automatically logged and tracked for statistics
- **Lifecycle Integration**: Each request triggers a `client.request` lifecycle event; WebSocket connections trigger `client.ws.connect` events
- **Retry Support**: Configurable automatic retry count and interval
- **Timeout Control**: Independent connection and request timeouts
- **Connection Pool Reuse**: Built-in HTTP session connection pool management (currently based on aiohttp)
- **Exception System**: Underlying request library exceptions are automatically converted to ErisPulse exceptions (`ClientError` hierarchy)

## Quick Start

### HTTP Requests

```python
from ErisPulse.Core import client

# GET request
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST request
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket Connection

```python
from ErisPulse import client   # Root import from 2.10+ (deep path ErisPulse.Core.client still compatible)

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### Outbound Connections Auto-Registered to Pool (2.10+)

Connections established via `ws_connect` are **automatically registered** into the framework connection pool (set `track=False` to disable):
They can be viewed via `connections.list(owner=...)` and broadcasted to; connections are automatically unregistered when closed or disconnected remotely;
**On module unload / adapter stop, the framework will close all outbound connections under its name**, preventing leaks.

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # Registered: connection id and owner

# When the owner context is unavailable (e.g., tool thread callback), explicitly specify the owner for automatic cleanup on unload:
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

See [Connection Pool and Broadcasting](connections.md).

## HttpResponse

All request methods return an `HttpResponse` object, with public access surfaces as ErisPulse-native types:

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP status code (e.g., 200, 404)
resp.reason       # str | None - status description (e.g., "OK")
resp.headers      # HttpHeaders - read-only, case-insensitive header mapping
resp.content      # bytes - raw response body (pre-read and cached)
resp.content_type # str | None - Content-Type
resp.charset      # str | None - character encoding
resp.url          # str - final URL (may change due to redirects)
resp.raw          # Underlying native response object (escape hatch, not stable contract)

# Standard read surfaces
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # parsed JSON
text = await resp.text("gbk")  # specify encoding
```

**Standard Surfaces vs. Escape Hatch**:

- **Standard Surfaces**: `status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` and `read()` / `text()` / `json()`. Here, `headers` is an ErisPulse-native read-only case-insensitive mapping (supports `headers["Content-Type"]`, `in`, `.get()`), `url` is a string, and `content` is `bytes`; business code does not interact with the underlying library types.
- **Escape Hatch**: `raw` retains the underlying native response object (escape hatch, not a stable contract), used only when the abstract surface cannot express it; when the framework changes the backend implementation, the structure of `raw` may change destructively. `read()` / `text()` / `json()` and `content` are always the recommended access surfaces.

## Request Methods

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

# JSON request body
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# Form request body
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# Raw data
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# File upload (using files parameter, no need to import underlying request library)
# Format: {field name: file object/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "Avatar"},            # Optional: include regular form fields
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# Simplified syntax: directly pass file objects
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# Upload in-memory data directly (no need to write to disk)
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

### Generic request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## Parameter Descriptions

### HTTP Request Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `url` | `str` | Request URL |
| `params` | `dict[str, str]` | Query parameters (optional) |
| `headers` | `dict[str, str]` | Additional request headers (optional) |
| `data` | `Any` | Request body (form or raw data) (optional) |
| `json` | `Any` | JSON request body (optional) |
| `files` | `dict[str, Any]` | File upload fields (optional, automatically builds multipart/form-data) |
| `timeout` | `float` | Timeout for this request (seconds) (optional, overrides default) |
| `max_retries` | `int` | Maximum number of retries for this request (optional, overrides default) |

### ws_connect Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `url` | `str` | WebSocket server URL |
| `headers` | `dict[str, str]` | Additional request headers (optional) |
| `heartbeat` | `float` | Heartbeat interval in seconds (optional) |

## Timeouts and Retries

```python
from ErisPulse.Core import Client

# Create a client with custom timeouts
client = Client(
    timeout=60,           # Total request timeout 60s
    connect_timeout=5,    # Connection timeout 5s
    max_retries=3,        # Retry failed requests 3 times
    retry_delay=2,        # Retry interval 2s
)

# Override timeout for a single request
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> The client class was renamed to `Client` starting from 2.8.0 (`sdk.client` property name remains unchanged); the old name `HttpClient` is retained as a compatibility alias, so old code does not need modification.

## Custom Default Headers

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## Request Statistics

```python
from ErisPulse.Core import client

# View statistics
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# Reset statistics
client.reset_stats()
```

## Lifecycle Events

### HTTP Request Events

Each request triggers a `client.request` event after completion, which can be used for monitoring:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket Connection Events

Each WebSocket connection triggers a `client.ws.connect` event after establishment:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS Connection: {event_data['url']}")
```

## Context Management

```python
# As a context manager, automatically closes the session
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket Client

Establish a WebSocket client connection via `client.ws_connect()`, returning a `ClientWebSocket` object. The client and server WebSocket share the same `WebSocketConnectionBase` base class, with identical send/receive/iter interfaces; the client's public surfaces are all ErisPulse-native types (`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` semantics), with the underlying object exposed only through the `raw` escape hatch.

### Basic Usage

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### Receiving Messages

#### High-Level Methods (Recommended)

Automatically filter message types, and raise `WebSocketDisconnect` (part of the `ClientError` family) on disconnection:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# Single message receive
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# Iterate messages (automatically stops on disconnection)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### Low-Level Methods

Use `receive()` and `iter_messages()` to handle raw message types, distinguishing `text` / `bytes` / `close` / `error`:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# Single message receive
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# Iterate raw messages (stops on CLOSE/ERROR)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"Text: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"Binary: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"Close: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` is a unified WebSocket message type, independent of the underlying library:

| Property | Type | Description |
|----------|------|-------------|
| `type` | `str` | Message type: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR` (alias `WSMessage.BINARY` for `BYTES`) |
| `data` | `Any` | Text is `str`, binary is `bytes`, close is `None`, error is a description string |
| `close_code` | `int \| None` | Close code (only provided for `CLOSE` messages) |
| `reason` | `str \| None` | Close reason (only provided for `CLOSE` messages) |

### ClientWebSocket Properties

| Property | Type | Description |
|----------|------|-------------|
| `url` | `str` | Handshake request URL |
| `headers` | `HttpHeaders` | Handshake request headers (read-only case-insensitive mapping) |
| `closed` | `bool` | Whether the connection is closed |
| `close_code` | `int \| None` | Close code (unknown or not closed is `None`) |
| `raw` | `object` | Underlying native object (escape hatch, not a stable contract) |

### Lifecycle Hooks

Consistent with `server-side WebSocketConnection`, supports `on_disconnect` and `on_error` callbacks:

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"Connection disconnected: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"Connection error: {error}")
```

### Closing the Connection

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE Client

Establish a `text/event-stream` long connection via `client.sse()`, returning a `ClientSseStream`: both an async context manager and an async iterator, yielding `SseEvent` in order.

### Basic Usage

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### Reconnection on Disconnection

`last_event_id` is sent as the `Last-Event-ID` request header (if a header with the same name already exists, it is not overridden); `stream.last_event_id` records the last valid event ID from received events:

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` is a unified event model, independent of the underlying HTTP library:

| Property | Type | Description |
|----------|------|-------------|
| `event` | `str` | Event type, default `message` |
| `data` | `str` | Event data (multiple `data:` lines are concatenated with newlines) |
| `id` | `str \| None` | The value of the `id:` field in the current frame |
| `retry` | `int \| None` | The `retry:` reconnection interval (in milliseconds) for the current frame |

### Parsing and Lifecycle

- Supports LF / CRLF / CR line endings and cross-chunk line reassembly; byte input is incrementally decoded as UTF-8
- `data:` multiple lines are concatenated; comments/heartbeat lines (starting with `:`) are ignored; empty lines mark frame boundaries, and blocks without data are not distributed
- Non-2xx (>= 400) responses raise `HTTPStatusError`, transmission failures raise `ClientConnectionError` / `ClientTimeoutError` and other `ClientError` family exceptions
- Exiting `async with`, early `break`, leaving the context, or task cancellation will all close the underlying connection; `aclose()` is idempotent

## Exception System

ErisPulse defines a unified exception hierarchy, automatically converting underlying request library exceptions into ErisPulse exceptions for requests made via `sdk.client`.

> **Backward Compatibility**: Old modules/adapters that directly use the underlying library (currently aiohttp) are completely unaffected. Exception conversion only occurs when requests are made via `sdk.client`; code that directly uses the underlying library still catches its native exceptions; both approaches can coexist.
>
> **Backend Agnostic**: The client's public surfaces (HTTP response, WS message and connection properties, SSE event and stream) and exception system do not expose underlying library types; `raw` is the native object escape hatch. The current implementation is based on aiohttp, but the underlying request implementation can be replaced in the future while keeping the public contract unchanged.

### Exception Hierarchy

```
ErisPulseError
└── ClientError                  # Base class for all HTTP/WS/SSE client request exceptions
    ├── ClientConnectionError    # Connection failure (DNS resolution failure, connection refused, network unreachable)
    ├── ClientTimeoutError       # Connection timeout or request timeout
    ├── HTTPStatusError          # HTTP 4xx/5xx status code error
    └── WebSocketError           # Base class for WebSocket exceptions
        ├── WebSocketDisconnect  # WebSocket connection disconnected (common for client and server)
        └── WebSocketHandshakeError  # WebSocket handshake failed (status / url)
```

### Exception Handling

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

# HTTP request exception handling
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("Unable to connect to server")
except ClientTimeoutError:
    print("Request timed out")
except ClientError as e:
    print(f"Request failed: {e}")

# WebSocket exception handling
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"Connection disconnected: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"Handshake failed: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket error: {e}")
```

### Unified Exception Handling

Use `ClientError` to catch all HTTP/WS client request exceptions:

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"Client error: {e}")
```

### HTTPStatusError

When you need to check the status code after a request and raise an exception, you can manually use:

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## Usage in Adapters

Adapters can use the global client or create their own client instance to send platform API requests:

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
            self.logger.error(f"API call failed: {e}")
            raise
```

> You can also use `from ErisPulse import sdk` to access `sdk.client`, which has the same effect.

## Best Practices

1. **Prefer the Global Client**: Use `from ErisPulse.Core import client` to get the global singleton, facilitating unified management and monitoring by the framework
2. **Use Client Standard Surfaces**: Use `text()` / `json()` / `content` and `headers` / `url` with native types to access responses; future backend changes require no code modification; use the `raw` escape hatch only when the abstract surface cannot express it
3. **Use ErisPulse Exception System**: When making requests via `sdk.client`, catch `ClientError` instead of underlying library exceptions to ensure code independence from specific HTTP libraries. Direct use of underlying libraries in old code is unaffected
4. **Set Timeouts Reasonably**: Set appropriate timeout times based on API response speed to avoid long blocking
5. **Use Retry Mechanism**: Enable retries for unstable APIs to improve reliability
6. **Monitor Request Statistics**: Use `sdk.client.stats` or `client.request` lifecycle events to monitor request status
7. **Use High-Level WebSocket Methods**: Prefer `iter_text` / `iter_json` and other high-level methods; use `iter_messages` only when distinguishing message types is needed; use only native types and `ClientError` family exceptions for WS/SSE public surfaces
8. **Use Async Context for SSE**: Manage lifecycle with `async with client.sse(url) as stream`, automatically releasing connections when exiting early or cancellation occurs

## Related Documentation

- [Router Manager](router.md) - HTTP/WebSocket server-side routing (server-side WebSocketConnection and client share the same base class)
- [Adapter Development Guide](../developer-guide/adapters/getting-started.md) - Using HTTP client in adapters
- [Lifecycle Management](lifecycle.md) - Listening to request events