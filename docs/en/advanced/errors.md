# Exception System and Handling Guide

> [!NOTE]
> **L1 Core Reading** — One of the five core documents in the "Reading Path" on the homepage, essential for module development.

All custom exceptions in ErisPulse inherit from `ErisPulseError`. Underlying library exceptions (e.g., aiohttp, aiomysql) are caught and converted to corresponding ErisPulse exceptions within the framework — business code **does not need to depend on any underlying library exception types**.

{!--< tips >!--}
1. For broad catch-all: catch `ErisPulseError` (the base class for all framework exceptions)
2. For precise handling: catch by module (e.g., `ModuleCallTimeoutError`, `StorageOperationError`, `StorageUnreachableError`)
3. Storage write operation failures **default to throwing** `StorageOperationError` (since 2.12); connection-level unreachability during cooldown still returns `False / None / default`, and connection status changes can be subscribed to via `storage.unreachable` / `storage.recovered` events
{!--< /tips >!--}

## Exception Overview

```text
ErisPulseError                      # Base class for all framework exceptions
├── ClientError                     # Base class for HTTP/WS client request exceptions (Core/client)
│   ├── ClientConnectionError       # Connection layer error: DNS resolution failed, connection refused, network unreachable
│   ├── ClientTimeoutError          # Request timeout
│   └── HTTPStatusError             # HTTP status code error (e.g., 4xx/5xx and raise_for_status)
├── WebSocketError                  # Base class for WebSocket exceptions (server/client WS connection)
│   └── WebSocketDisconnect         # WebSocket disconnected (common for server/client)
├── ConnectionRegistryError         # Base class for connection registry exceptions (Core/connections, 2.10+)
│   ├── ConnectionNotFoundError     # Connection does not exist / has been disconnected/unregistered (connections.get/close)
│   └── ConnectionPermissionError   # Non-owner closing someone else's connection (ownership belongs to the creator)
├── StorageError                    # Base class for storage exceptions (Core/storage)
│   ├── StorageOperationError       # Storage operation execution failed (default write path throws since 2.12)
│   └── StorageUnreachableError     # Storage backend unreachable (retry exhausted: database unreachable/credential error)
├── FileError                       # Base class for file resource exceptions (Core/file, 2.13+)
│   └── FileNotFoundError           # File does not exist (file_id not registered/cleaned up, or upload source path does not exist)
├── InteractionError                # Base class for interaction session exceptions (Core/Event/interaction)
│   ├── InteractionCancelled        # Pending wait/lease cancelled (wait_reply upper layer returns None)
│   └── SessionOccupiedError        # Session mutual exclusive lease is occupied (hold() acquisition failed)
├── ModuleError                     # Base class for module system exceptions (Core/module)
│   └── ModuleCallError             # Base class for module call exceptions
│       ├── ModuleNotAvailableError # Target module not registered/unavailable/initialization failed (including lazy loading access)
│       ├── ServiceNotProvidedError # Target module did not declare the service (outside meta.services whitelist)
│       └── ModuleCallTimeoutError  # Called method execution timeout (default 30s)
├── ShadowError                     # Base class for shadow module exceptions (Core/shadow)
│   ├── ShadowStateError            # State mismatch: target not loaded/active shadow exists/unbound shadow (start/dismiss)
│   ├── ShadowSourceError           # Shadow source unavailable: path does not exist/loader missing/loading failed (start)
│   └── ShadowPromoteError          # Promotion failed: shadow not registered/loaded/loader has no snapshot/reload failed (promote)
└── StrictModeError                 # Strict mode fatal violation (aborts startup process, loaders/strict)
```

## Structured Attributes

After catching an exception, you can read structured attributes (no need to parse message text):

| Exception | Attributes |
|-----------|------------|
| `ClientError` (including subclasses) | `.url` request URL, `.method` request method, `.attempts` number of attempts (when retries exhausted) |
| `HTTPStatusError` | `.status` status code, `.message` response message |
| `WebSocketDisconnect` | `.code` close code, `.reason` close reason |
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

`sdk.client` / HTTP client and WebSocket client throw exceptions when initiating requests:

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `ClientError` | Request wrapper layer | Other client errors (lower-level aiohttp exceptions have been converted) |
| `ClientConnectionError` | Connection establishment phase | Target service unreachable, DNS failure, connection refused |
| `ClientTimeoutError` | Request execution phase | Exceeding request timeout |
| `HTTPStatusError` | `raise_for_status()` | Response status code is 4xx/5xx |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket Series — `Core/Bases/router.py` (server) and `Core/client.py` (client) (`send` / `receive`)

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `WebSocketError` | WS send/receive methods | Connection closed, received unexpected message type, underlying WS exceptions |
| `WebSocketDisconnect` | WS receive methods (`receive_*` / `iter_*`) | Peer disconnected (common to both server and client, includes close code and reason) |

### Connection Registry Series — `Core/connections.py` (2.10+)

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | Connection ID does not exist or has been disconnected and deregistered |
| `ConnectionPermissionError` | Non-owner calls `conn.close()` | Closing other module's connection (unrestricted for sending and groups) |

### Storage Series — `Core/storage` / `Core/Bases/sql_base.py`

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `StorageError` | Storage layer | Base class for storage-related exceptions |
| `StorageOperationError` | KV write path / transaction start (from 2.12 onwards) | Write lock contention timeout / SQL error / constraint conflict / transaction start timeout — **default exception thrown** |
| `StorageUnreachableError` | Pool creation phase | Database unreachable / credential error / network isolation, retry exhausted |

> **Failure semantics of storage operations (layered since 2.12)**:
> - **Write path execution failures default to throwing** `StorageOperationError` (`aset` / `adelete` / `aclear` / `set_multi`
>   and their synchronous bridge paths) — if the database is reachable but writing fails, it means data was not written; silent return would leave the caller unaware of lost data;
>   important writes should use try/except and implement compensation logic
> - **Connection-level unreachability** (rapid failure during cooling period) still returns `False` / `None` / `default` (framework resilience semantics),
>   business code typically does not catch `StorageUnreachableError`; to detect connection state changes at runtime, subscribe to lifecycle events
>   `storage.unreachable` / `storage.recovered` (see [Lifecycle Events](lifecycle.md#storage-connection-status))
> - **Transaction start exceeding 30s** throws `StorageOperationError` (`STORAGE_TXN_BEGIN_TIMEOUT_SECS`) —
>   infinite waiting for long-running concurrent transactions is a framework defect and must be observable

See [Storage Backend → Connection Failure Behavior](storage-backends.md#connection-failure-behavior) for details on connection failure behavior.

### File Series — `Core/file.py` (2.13+)

`sdk.file` (FileManager) and `adapter.Api.upload_file / get_file` framework default implementation throw exceptions;
when called through Api DSL, exceptions are converted into standard failure responses (10001 / 10004 / 34600), and business code only needs to catch them when using `sdk.file` directly:

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` | Backend disabled / URL download failed / SHA256 checksum mismatch / write failed / single file exceeds quota / non-framework ID |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id not registered or has been evicted by quota, or TTL expired and cleaned up; upload source path does not exist |

```python
from ErisPulse.Core import FileError, FileNotFoundError

try:
    info = await sdk.file.resolve(file_id, "data")
except FileNotFoundError:
    ...  # Resource has expired or been evicted
except FileError as e:
    ...  # Download / verification / write failed
```

### Interaction — `Core/Event/interaction.py`

`wait_reply` / session lease / reminder timer related:

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `InteractionError` | Interaction session layer | Base class for interaction session exceptions |
| `InteractionCancelled` | When suspended wait is cancelled | Set on the waiting future (the waiting party can catch and retrieve `.reason`) |
| `SessionOccupiedError` | `hold()` lease acquisition failed | Session already occupied by another owner (`.owner` can check who occupied it) |

When waiting is cancelled (module unloading / platform shutdown / new wait replaces the same session), `wait_reply` **returns `None`** instead of throwing an exception (`InteractionCancelled` is internally converted); only directly catch it when distinguishing the reason for cancellation.

### Module Series — `Core/module.py` (`sdk.module.call`)

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `ModuleError` | Module system | Base class for module system exceptions |
| `ModuleCallError` | `module.call()` | Base class for module call exceptions |
| `ModuleNotAvailableError` | `module.call()` / lazy-loaded attribute access | Target not registered / not enabled / initialization failed |
| `ServiceNotProvidedError` | `module.call()` | Target `meta.services` whitelist does not declare this method |
| `ModuleCallTimeoutError` | `module.call()` | Called coroutine exceeds timeout (default 30s) |

"Target module unavailable" in different access paths throws different exception types:

| Access Path | Exception |
|-------------|-----------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError` (typed) |
| `sdk.module.X.attr` (lazy-loaded attribute access, after initialization failure) | `ModuleNotAvailableError` |
| `sdk.module.X` (attribute access when module is not enabled) | `AttributeError` (Python attribute convention, `hasattr` depends on this semantics) |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # Target module does not exist / not enabled
except ServiceNotProvidedError:
    ...  # Target module does not provide this service
```

### Shadow Series — `Core/shadow.py` (Shadow Modules)

| Exception | Location | Typical Scenario |
|-----------|----------|------------------|
| `ShadowError` | Shadow module mechanism | Base class for all shadow errors (catch all shadow errors uniformly) |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | Target not loaded / active shadow already exists / shadow not bound |
| `ShadowSourceError` | `shadow_start()` | Source path does not exist / plugin loader missing / source has no loadable class / loading failed |
| `ShadowPromoteError` | `promote_shadow()` | Shadow not registered / not loaded / loader does not support snapshot / promotion reload failed |

### Framework Internal Parameter Validation (ValueError)

Storage query builder parameter validation (empty column types, `Insert` not dict, unsafe column types, etc.) throws standard `ValueError` — these are **development-time coding errors**, and normal business code should not catch them but correct the calls.

Standard adapter actions do **not throw exceptions** on failure: return a response dictionary with `retcode` (protocol semantics, e.g., `retcode=10002` means action not implemented) — this is a parallel error channel from the client layer "fail with `ClientError`". Adapter development must handle both.

## Catching Recommendations

```python
from ErisPulse.Core import ErisPulseError  # Base class already aggregated and exported from Core

try:
    ...
except ErisPulseError as e:
    ...  # Unified catch-all: all framework custom exceptions
```

- Module development: catch as needed (see table above), use `ErisPulseError` as a catch-all at the outermost layer
- All exceptions are already aggregated and exported from `ErisPulse.Core` (including `SessionOccupiedError` / `InteractionCancelled` / `StrictModeError`), can also be imported from `ErisPulse.Core.Bases.errors`
- Full definitions can be found in `src/ErisPulse/Core/Bases/errors.py`

## Shutdown Noise Folding

Long-running processes often generate a batch of no-action-value noise during shutdown (or background loops being cancelled), such as `Task was destroyed but it is pending!` interpreter noise. The framework includes **noise folding for similar messages**: within a 2-second window, similar messages are downgraded to TRACE and merged with counts, only outputting once, with a suffix 「(another N similar messages were folded)」. This is deliberate noise reduction — seeing the folding suffix does not mean the framework swallowed real exceptions, business exceptions (the above types) are still fully output. Folding only targets interpreter exit noise, business exceptions are unaffected. What level of exception is worth logging, and what can be downgraded/folded, follows [Engineering Robustness Rules · Exception Logging Grading](../styleguide/engineering.md#1-exception-logging-grading).

## Related Documentation

Choose according to troubleshooting intent:

- **Storage operation returns `False` / `None`, want to understand connection status** → [Storage Backend · Connection Failure Behavior](storage-backends.md#connection-failure-behavior), or subscribe to [storage.unreachable / storage.recovered events](lifecycle.md#storage-connection-status)
- **`wait_reply` returns `None`, want to know what canceled it** → [Interaction Session System](interaction.md) (cancellation reason comparison table)
- **`module.call` throws module call exception** → [Inter-Module Communication](module-communication.md)
- **Connection / WebSocket errors** → [Network Client](client.md) (ClientError system) and [Connection Pool and Broadcast](connections.md) (connection registry exceptions)