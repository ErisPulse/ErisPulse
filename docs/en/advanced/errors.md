# Exception System and Handling Guide

> [!NOTE]
> **L1 Core Essential** — One of the five core documents in the "Reading Path" on the homepage, essential for module development.

All custom exceptions in ErisPulse inherit from `ErisPulseError`. Underlying library exceptions (such as aiohttp, aiomysql, etc.) are captured internally by the framework and converted into corresponding ErisPulse exceptions — business code **does not need to depend on any underlying library exception types**.

{!--< tips >!--}
1. For broad coverage: catch `ErisPulseError` (base class for all framework exceptions)
2. For precise handling: catch by module (e.g., `ModuleCallTimeoutError`, `StorageOperationError`, `StorageUnreachableError`)
3. Write operations to storage **default to throwing** `StorageOperationError` (since 2.12); for connection-level unreachability, rapid failure still returns `False / None / default`, and connection status changes are subscribed via `storage.unreachable` / `storage.recovered` events
{!--< /tips >!--}

## Exception Overview

```text
ErisPulseError                      # Base class for all framework exceptions
├── ClientError                     # Base class for HTTP/WS/SSE client request exceptions (Core/client)
│   ├── ClientConnectionError       # Connection layer errors: DNS resolution failure, connection refused, network unreachable
│   ├── ClientTimeoutError          # Request timeout
│   ├── HTTPStatusError             # HTTP status code errors (e.g., 4xx/5xx and raise_for_status)
│   └── WebSocketError              # Base class for WebSocket exceptions (WS connection in Core/client)
│       ├── WebSocketDisconnect     # WebSocket disconnection (common to both server and client)
│       └── WebSocketHandshakeError # WebSocket handshake failure (status / url)
├── ConnectionRegistryError         # Base class for connection registry exceptions (Core/connections, 2.10+)
│   ├── ConnectionNotFoundError     # Connection does not exist / already disconnected and unregistered (connections.get/close)
│   └── ConnectionPermissionError   # Closing another's connection without owner permission (owner holds closing rights)
├── StorageError                    # Base class for storage exceptions (Core/storage)
│   ├── StorageOperationError       # Storage operation execution failed (since 2.12, write paths default to throwing)
│   └── StorageUnreachableError     # Storage backend unreachable (retry exhaustion for pool creation: database unreachable/credential error)
├── FileError                       # Base class for file resource exceptions (Core/file, 2.13+)
│   └── FileNotFoundError           # File does not exist (file_id not registered/cleared, or source path for upload does not exist)
├── InteractionError                # Base class for interaction session exceptions (Core/Event/interaction)
│   ├── InteractionCancelled        # Pending wait/lease cancelled (wait_reply upper layer converts to returning None)
│   └── SessionOccupiedError        # Session exclusive lease occupied (hold() acquisition failed)
├── ModuleError                     # Base class for module system exceptions (Core/module)
│   └── ModuleCallError             # Base class for inter-module call exceptions
│       ├── ModuleNotAvailableError # Target module not registered/enabled/initialization failed (including lazy loading access)
│       ├── ServiceNotProvidedError # Target module did not declare this service (outside meta.services whitelist)
│       └── ModuleCallTimeoutError  # Called method execution timeout (default 30s)
├── ShadowError                     # Base class for shadow module exceptions (Core/shadow)
│   ├── ShadowStateError            # State mismatch: target not loaded/active shadow already exists/not bound shadow (start/dismiss)
│   ├── ShadowSourceError           # Shadow source unavailable: path does not exist/loader missing/loading failed (start)
│   └── ShadowPromoteError          # Promotion failed: shadow not registered/loaded/loader lacks snapshot/reload failed (promote)
└── StrictModeError                 # Fatal violation in strict mode (halts startup process, loaders/strict)
```

## Structured Attributes

After catching an exception, structured attributes can be read (no need to parse message text):

| Exception | Attribute |
|-----------|-----------|
| `ClientError` (including subclasses) | `.url` request URL, `.method` request method, `.attempts` number of attempts (when retry exhaustion) |
| `HTTPStatusError` | `.status` status code, `.message` response message |
| `WebSocketDisconnect` | `.code` close code (`.close_code` is an alias), `.reason` close reason |
| `WebSocketHandshakeError` | `.status` handshake HTTP status code, `.url` handshake URL |
| `ConnectionNotFoundError` | `.connection_id` searched connection id |
| `ConnectionPermissionError` | `.connection_id` target connection id, `.owner` connection owner |
| `StorageUnreachableError` | `.backend` backend name (sqlite/mysql/postgres), `.cooldown` cooldown seconds |
| `StorageOperationError` | `.operation` operation name (set/delete/clear/set_multi/transaction_begin), `.key` operation key |
| `FileNotFoundError` | `.file_id` searched file ID or source path |
| `ModuleCallError` (including subclasses) | `.module` target module name, `.method` target method name |
| `ModuleCallTimeoutError` | Inherits `.module/.method`, also has `.timeout` timeout limit (seconds) |
| `InteractionCancelled` | `.reason` cancellation reason, `.wait_key` session key |
| `SessionOccupiedError` | `.wait_key` session key, `.owner` occupier |
| `StrictModeError` | `.violations` list of violation records |

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await sdk.client.post(url, json=payload)
except ClientError as e:
    print(f"Request failed {e.method} {e.url}, attempted {e.attempts} times: {e}")
```

## Exception Descriptions and Occurrence Locations

### Client Series — `Core/client.py` / `Core/Bases/client.py`

`sdk.client` / HTTP client, WebSocket client, and SSE client stream initiate requests and throw:

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `ClientError` | Request/stream encapsulation layer | Other client errors (underlying library exceptions already converted) |
| `ClientConnectionError` | Connection establishment phase / SSE read | Target service unreachable, DNS failure, connection refused, stream interrupted |
| `ClientTimeoutError` | Request execution phase / SSE read | Exceeds request timeout |
| `HTTPStatusError` | `raise_for_status()` / SSE connection | Response status code is 4xx/5xx (SSE non-2xx directly throws) |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket Series — Server `Core/Bases/router.py` and Client `Core/client.py` (`send` / `receive`)

`WebSocketError` belongs to the `ClientError` family and can be caught by `ClientError`:

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `WebSocketError` | WS send/receive methods | Connection closed, received unexpected message type, underlying WS exception |
| `WebSocketDisconnect` | WS send/receive methods | Peer disconnected or transmission interrupted (`code` / `reason`, common to server and client) |
| `WebSocketHandshakeError` | `ws_connect` handshake phase | Server rejects protocol upgrade (`status` / `url`) |

### Connection Registry Series — `Core/connections.py` (2.10+)

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | Connection id does not exist or already disconnected and unregistered |
| `ConnectionPermissionError` | Non-owner calls `conn.close()` | Closing another's connection across modules (sending and grouping are unrestricted) |

### Storage Series — `Core/storage` / `Core/Bases/sql_base.py`

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `StorageError` | Storage layer | Base class for storage-related exceptions |
| `StorageOperationError` | KV write path / transaction begin (since 2.12) | Write lock contention timeout / SQL error / constraint conflict / transaction begin timeout — **default to throwing** |
| `StorageUnreachableError` | Pool creation phase | Database unreachable / credential error / network isolation, retry exhaustion |

> **Storage operation failure semantics (since 2.12, layered):**
> - **Write path execution failure defaults to throwing** `StorageOperationError` (`aset` / `adelete` / `aclear` / `set_multi` and synchronous bridge same path) — library reachable but write failure means data was not written; silent return would let the caller unaware of lost data; important writes should try/except and compensate
> - **Connection-level unreachability** (cooling period rapid failure) still returns `False` / `None` / `default` (framework resilience semantics), business code typically does not catch `StorageUnreachableError`; runtime connection status perception should subscribe to lifecycle events `storage.unreachable` / `storage.recovered` (see [Lifecycle Events](lifecycle.md#storage-connection-status))
> - **Transaction begin over 30s** throws `StorageOperationError` (`STORAGE_TXN_BEGIN_TIMEOUT_SECS`) — infinite waiting for concurrent long transactions is a framework defect and must be observable

See [Storage Backend → Connection Failure Behavior](storage-backends.md#connection-failure-behavior) for connection failure behavior.

### File Series — `Core/file.py` (2.13+)

`sdk.file` (FileManager) and `adapter.Api.upload_file / get_file` framework default implementation throw; after calling via Api DSL, exceptions are converted into standard failure responses (10001 / 10004 / 34600), business code only needs to catch when directly using `sdk.file`:

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` | Backend disabled / URL download failed / SHA256 hash mismatch / write failed / single file quota exceeded / non-framework id |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id not registered or already被淘汰 by quota / TTL expired and cleaned up; upload source path does not exist |

```python
from ErisPulse.Core import FileError, FileNotFoundError

try:
    info = await sdk.file.resolve(file_id, "data")
except FileNotFoundError:
    ...  # Resource expired or被淘汰
except FileError as e:
    ...  # Download / verification / write failed
```

### Interaction — `Core/Event/interaction.py`

`wait_reply` / session lease / reminder timer related:

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `InteractionError` | Interaction session layer | Base class for interaction session exceptions |
| `InteractionCancelled` | When pending wait is cancelled | Set to wait future (waiter can catch to get `.reason`) |
| `SessionOccupiedError` | `hold()` lease acquisition failed | Session already occupied by another owner (`.owner` can check occupier) |

When wait is cancelled (module unloaded / platform closed / new wait replaces same session), `wait_reply` **returns `None`** instead of throwing an exception (`InteractionCancelled` is internally converted); only when distinguishing cancellation reason should it be directly caught.

### Module Series — `Core/module.py` (`sdk.module.call`)

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `ModuleError` | Module system | Base class for module system exceptions |
| `ModuleCallError` | `module.call()` | Base class for inter-module call exceptions |
| `ModuleNotAvailableError` | `module.call()` / lazy loading attribute access | Target not registered / not enabled / initialization failed |
| `ServiceNotProvidedError` | `module.call()` | Target `meta.services` whitelist did not declare this method |
| `ModuleCallTimeoutError` | `module.call()` | Called coroutine exceeds timeout (default 30s) |

"Target module unavailable" in different access paths throws different exception types:

| Access Path | Exception |
|-------------|-----------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError` (typed) |
| `sdk.module.X.attr` (lazy loading attribute access, after initialization failure) | `ModuleNotAvailableError` |
| `sdk.module.X` (attribute access when module not enabled) | `AttributeError` (Python attribute convention, `hasattr` depends on this semantics) |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # Target module does not exist / not enabled
except ServiceNotProvidedError:
    ...  # Target module does not provide this service
```

### Shadow Series — `Core/shadow.py` (Shadow Module)

| Exception | Occurrence Location | Typical Scenario |
|-----------|---------------------|------------------|
| `ShadowError` | Shadow module mechanism | Base class for shadow exceptions (catch all shadow errors) |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | Target not loaded / active shadow already exists / not bound shadow |
| `ShadowSourceError` | `shadow_start()` | Source path does not exist / plugin loader missing / source has no loadable class / loading failed |
| `ShadowPromoteError` | `promote_shadow()` | Shadow not registered / not loaded / loader does not support snapshot / promotion reload failed |

### Framework Internal Parameter Validation (ValueError)

Parameter validation for storage query builder (empty column type, `Insert` not dict, unsafe column type, etc.) throws standard `ValueError` — these are **development-time coding errors**, normal business code should not catch them, but instead correct the calls.

Adapter standard actions failing **do not throw exceptions**: return a response dictionary with `retcode` (protocol semantics, such as `retcode=10002` means action not implemented) — this is a parallel error channel to the client layer "failure throws `ClientError`", adapter development needs to handle both.

## Catching Recommendations

```python
from ErisPulse.Core import ErisPulseError  # Base class already aggregated and exported from Core

try:
    ...
except ErisPulseError as e:
    ...  # Unified catch-all: all framework custom exceptions
```

- Module development: catch as needed (see table above), outer layer can use `ErisPulseError` as a catch-all
- All exceptions are already aggregated and exported from `ErisPulse.Core` (including `SessionOccupiedError` / `InteractionCancelled` / `StrictModeError`), can also be imported from `ErisPulse.Core.Bases.errors`
- Complete definition is in `src/ErisPulse/Core/Bases/errors.py`

## Shutdown Noise Folding

Long-running processes often emit a batch of no-value `Task was destroyed but it is pending!` interpreter noise when shutting down (or background loops are cancelled). The framework has built-in **noise folding for similar messages**: within a 2-second window, similar messages are downgraded to TRACE and merged with counts, output only once, with a suffix "（另有 N 次同类消息被折叠）" at the end. This is deliberate noise reduction — seeing the folding suffix does not mean the framework swallowed real exceptions; business exceptions (the above types) are fully output as usual. Folding only applies to interpreter shutdown noise, business exceptions are unaffected. What level of exception is worth logging, and what can be downgraded/folded, follows [Engineering Robustness Rules · Exception Logging Grading](../styleguide/engineering.md#1-exception-logging-grading).

## Related Documents

Choose according to troubleshooting intent:

- **Storage operation returns `False` / `None`, want to understand connection status** → [Storage Backend · Connection Failure Behavior](storage-backends.md#connection-failure-behavior), or subscribe to [storage.unreachable / storage.recovered events](lifecycle.md#storage-connection-status)
- **`wait_reply` returns `None`, want to know what caused the cancellation** → [Interaction Session System](interaction.md) (cancellation reason comparison table)
- **`module.call` throws module call exception** → [Inter-Module Communication](module-communication.md)
- **Connection / WebSocket error** → [Network Client](client.md) (ClientError system) and [Connection Pool and Broadcast](connections.md) (connection registry exceptions)