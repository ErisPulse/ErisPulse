# Bug Tracker

This document records known bugs of the ErisPulse SDK and their repair status, arranged in chronological order by the time of repair version.

> **For Readers**
> No software is perfect, and even the most careful developers leave small errors. This tracker includes only issues that have a practical impact on operation—those too minor to even reach the "minor" level are not included here. Although the number of "critical" items may seem high, the intention behind publicly recording these bugs is to make troubleshooting and backtracking smoother, not to create anxiety: problems that are visible, recorded, and fixed are proof that the project is constantly improving. Seeing this list should not cause anxiety; it is a troubleshooting tool, not a source of fear.

> **How to Read & Maintenance Conventions**
> - Each bug record includes structured fields such as problem description, root cause analysis, affected version range, repair solution, etc. It is recommended to check the "affected version" before upgrading to see if it covers the version currently in use.
> - If you need to add a new bug entry, supplement content at the corresponding location, following the field specifications and severity/type classifications below.

---

## Field Descriptions

### Mandatory Fields

| Field | Description |
|------|------|
| **Problem** | The external manifestation of the bug, the abnormal phenomenon observable by the user. Try to provide error messages or typical scenarios |
| **Cause** | Root cause analysis, pointing to specific code defects (including "root cause chain" diagrams for complex scenarios) |
| **Affected Version** | Affected version range, format `introduced version - fixed version` (including both dev versions) |
| **Fixed Version** | The specific version number that fixes the bug |
| **Fixed Content** | Brief description of the repair solution, including key code changes |
| **Fixed Date** | The release date corresponding to the fixed version, using the `YYYY/MM/DD` format |
| **Severity** | Marked according to the "Severity Classification" below |
| **Type** | Marked according to the "Type Classification" below, can be combined (e.g., `Adapter / Router`) |

### Optional Fields

| Field | Description | Applicable Scenarios |
|------|------|---------|
| **Reproduction Steps** | The minimum reproducible path to trigger the bug | Complex bugs, occasional bugs are recommended to supplement |
| **Associated** | Links to related Issue / PR / Commit | Supplement when there is external discussion record |
| **Regression Test** | Test case location to verify repair and prevent regression | Supplement when corresponding pytest cases are written |

---

## Severity Classification

| Icon | Level | Judgment Criteria | Typical Manifestation |
|------|------|---------|---------|
| 🔴 | Critical | Causes process crash, data loss/damage, core functionality completely unavailable, security vulnerabilities | OOM Kill, message cannot be sent, module cannot be loaded, hot reload failure |
| 🟡 | Medium | Function abnormal but with workaround, non-core functionality fails, occasional problems | State judgment error, repeated triggering, cache expiration, inaccurate error message |
| 🟢 | Minor | Does not affect core functionality, only code quality or experience issues, potential risks not triggered | Deprecated API, dead code, missing warning logs |

---

## Type Classification

| Type | Coverage Range |
|------|---------|
| Configuration System | `ConfigManager`, configuration read/write, configuration Schema, hot update |
| Event System | `Event` module (command/message/notice/request/meta), event distribution, processor registration |
| Adapter | `AdapterManager`, `BaseAdapter`, account parsing, Bot status, middleware |
| Router | `RouterManager`, HTTP/WebSocket/SSE routing, rate limiting, CORS |
| Client | `HttpClient`, `ClientWebSocket`, aiohttp wrapper |
| Storage | `StorageManager`, SQLite, SQL builder, nested keys |
| Loader System | `Loader`, `LazyModule`, `ModuleInitializer`, strict mode, module discovery |
| CLI | `epsdk` command, `init`/`run`/`install`, parameter parsing, signal handling |
| Runtime | `sdk.run`/`restart`/`uninit`, lifecycle, signal, subprocess |

---

## Item Template

When adding a new bug item, follow the following format:

```markdown
### [BUG-XXX] Title

**Problem**: Problem description (error message or typical phenomenon)
**Cause**: Root cause analysis
**Affected Version**: Introduced version - Fixed version
**Fixed Version**: x.x.x
**Fixed Content**: Repair solution
**Fixed Date**: YYYY/MM/DD

<!-- Optional fields -->
**Reproduction Steps**: (Recommended for complex bugs)
**Associated**: (Issue/PR link)
**Regression Test**: (Test case path)

**Severity**: 🔴 Critical | 🟡 Medium | 🟢 Minor
**Type**: Configuration System / Event System / Adapter / Router / Client / Storage / Loader System / CLI / Runtime
```

---

## Statistics Overview

| Severity | Count |
|----------|-------|
| 🔴 Critical | 20 |
| 🟡 Medium | 33 |
| 🟢 Minor | 8 |
| **Total** | **61** |

| Type | Count |
|------|-------|
| Event System | 13 |
| Configuration System | 14 |
| Adapters | 9 |
| Loading System | 7 |
| Storage | 6 |
| CLI | 5 |
| Runtime | 4 |
| Routing | 2 |
| Client | 1 |

> Note: A single bug can belong to multiple types; the table above counts each bug under its first assigned type. Statistics cover all entries, including legacy ones.
> Note: Bug numbers BUG-028 / BUG-031 are missing (abandoned during registration; to maintain existing numbering stability, they are not recycled or renumbered).

## Fixed Bugs

### [BUG-001] Event handlers registered multiple times causing events to be processed multiple times

**Issue**: When registering multiple handlers using decorators like `@message` or `@notice`, the same event is triggered multiple times, leading to commands being executed multiple times and logs being duplicated.

**Cause**: The `BaseEventHandler` registers handlers to the adapter event bus without deduplication logic. Each decorator registers a handler once, resulting in multiple calls when events are dispatched.

**Affected Versions**: 2.2.0-dev.0 - 2.2.1-dev.0

**Fixed Version**: 2.2.1-dev.0

**Fix**: Optimized `BaseEventHandler` to ensure each event type is registered only once with the adapter, preventing repeated triggers.

**Fix Date**: 2025/08/18

**Severity**: 🔴 Critical

**Type**: Event System

---

### [BUG-002] Init command adapter configuration path type error

**Issue**: When using the `ep init` command for interactive initialization, selecting a configuration adapter results in a type error:

```
Interactive initialization failed: unsupported operand type(s) for /: 'str' and 'str'
```

**Cause**: In version 2.3.7, when adjusting the configuration file path, the method parameter types were inconsistent. The `_configure_adapters_interactive_sync` method received a `str` type parameter but internally used the `Path` `/` operator to concatenate paths.

**Affected Versions**: 2.3.7 - 2.3.9-dev.1

**Fixed Version**: 2.3.9-dev.1

**Fix**: Changed the parameter type of the `_configure_adapters_interactive_sync` method from `str` to `Path`, passing `Path` objects directly when called.

**Fix Date**: 2026/03/23

**Severity**: 🟡 Moderate

**Type**: CLI

---

### [BUG-003] Command events fail after restart

**Issue**: After calling `sdk.restart()`, commands registered via `@command` are not triggered, resulting in no robot response after sending a command.

**Cause**: After `adapter.shutdown()` clears the event bus, the `_linked_to_adapter_bus` status of `BaseEventHandler` is not reset to `False`, causing the `_process_event` method to consider it already linked to the adapter bus and skip re-linking.

**Affected Versions**: 2.2.x - 2.4.0-dev.2

**Fixed Version**: 2.4.0-dev.3

**Fix**: Added `_linked_to_adapter_bus` status tracking; after `clear_handlers()` disconnects the bus, the next `register()` automatically re-links, adapting to shutdown/restart scenarios.

**Fix Date**: 2026/04/09

**Severity**: 🔴 Critical

**Type**: Event System

---

### [BUG-004] Lifecycle event handlers not cleaned up

**Issue**: After `sdk.restart()`, old lifecycle event handlers still exist and trigger repeatedly, causing the same event to be processed multiple times.

**Cause**: The `lifecycle._handlers` dictionary was never cleared in `uninit()`, resulting in old and new handlers coexisting after restart.

**Affected Versions**: 2.3.0 - 2.4.0-dev.2

**Fixed Version**: 2.4.0-dev.3

**Fix**: In the cleanup process of `Uninitializer` (after all events are submitted), clear `lifecycle._handlers`.

**Fix Date**: 2026/04/09

**Severity**: 🟡 Moderate

**Type**: Runtime

---

### [BUG-005] Event.is_friend_add/is_friend_delete detail_type inconsistent with OB12 standard

**Issue**: `Event.is_friend_add()` checks `detail_type == "friend_add"`, `Event.is_friend_delete()` checks `detail_type == "friend_delete"`, but the OneBot12 standard defines `detail_type` values as `"friend_increase"` and `"friend_decrease"`. This inconsistency with the values used in `notice.py`'s `on_friend_add`/`on_friend_remove` decorators causes handlers registered via decorators to fail when triggered, as the corresponding `is_friend_add()`/`is_friend_delete()` methods return `False`.

**Cause**: `wrapper.py` uses non-standard naming, while `notice.py` uses the correct OB12 standard naming.

**Affected Versions**: Since implementation

**Fixed Version**: 2.4.2-dev.1

**Fix**: Changed `is_friend_add()`'s matching value from `"friend_add"` to `"friend_increase"`, and `is_friend_delete()` from `"friend_delete"` to `"friend_decrease"`.

**Fix Date**: 2026/04/13

**Severity**: 🟡 Moderate

**Type**: Event System

---

### [BUG-006] adapter.clear() not cleaning _started_instances causing incorrect state after restart

**Issue**: The `AdapterManager.clear()` method clears `_adapters`, `_adapter_info`, handlers, and `_bots`, but omits `_started_instances`. If `clear()` is called while the adapter is running, `_started_instances` retains dangling references, causing incorrect state judgment after restart.

**Cause**: When `_started_instances` was introduced in 2.4.0-dev.1, it was not synchronized for cleanup in `clear()`.

**Affected Versions**: 2.4.0-dev.1 - 2.4.2-dev.0

**Fixed Version**: 2.4.2-dev.1

**Fix**: Added `self._started_instances.clear()` in the `clear()` method.

**Fix Date**: 2026/04/13

**Severity**: 🟡 Moderate

**Type**: Adapter

---

### [BUG-007] command.wait_reply() using deprecated asyncio.get_event_loop()

**Issue**: The `CommandHandler.wait_reply()` method uses `asyncio.get_event_loop()` to create futures and get timestamps, which has been deprecated since Python 3.10. In asynchronous contexts, `asyncio.get_running_loop()` should be used. This is inconsistent with `wrapper.py`'s `wait_for()` method in the same file, which uses `get_running_loop()`.

**Cause**: The old API was used during development, and the newly added `wait_for()` method used the correct API but did not retroactively fix the old code.

**Affected Versions**: 2.3.0-dev.0

**Fixed Version**: 2.4.2-dev.1

**Fix**: Replaced two instances of `asyncio.get_event_loop()` in `command.py` with `asyncio.get_running_loop()`.

**Fix Date**: 2026/04/13

**Severity**: 🟢 Minor

**Type**: Event System

---

### [BUG-008] Bot offline event submitted repeatedly during shutdown

**Issue**: When calling `adapter.shutdown()` to close all adapters, `_update_bot_status()` repeatedly submits Bot offline events during the shutdown process, causing the same batch of Bots to be marked offline multiple times and triggering multiple `adapter.bot.offline` lifecycle events.

**Cause**: The Bot status tracking system introduced in 2.4.0-dev.1 did not set a "shutting down" flag during `shutdown()`, so `_update_bot_status()` could not distinguish between normal offline and cascading offline during shutdown.

**Affected Versions**: 2.4.0-dev.1 - 2.4.2-dev.1

**Fixed Version**: 2.4.2-dev.1

**Fix**: Added `_is_being_shutdown` flag in `AdapterManager`, set to True at the start of `shutdown()` and cleared at the end; `_update_bot_status()` checks this flag and skips repeated submissions during shutdown.

**Fix Date**: 2026/04/21

**Severity**: 🟡 Moderate

**Type**: Adapter

---

### [BUG-009] LazyModule synchronous access to BaseModule causing incomplete initialization

**Issue**: When users access lazy-loaded BaseModule attributes in synchronous contexts, the module uses `loop.create_task()` for asynchronous initialization but does not wait, leading to race conditions when attributes are accessed before initialization completes.

**Cause**: `_ensure_initialized()` uses `loop.create_task(self._initialize())` and returns immediately without ensuring initialization completes.

**Affected Versions**: 2.4.0-dev.0 - 2.4.2-dev.1

**Fixed Version**: 2.4.2-dev.2

**Fix**: In synchronous contexts, BaseModule initialization is changed to use `asyncio.run(self._initialize())` to ensure initialization completes before returning. The transparent proxy feature is maintained, so users do not need to perceive the difference between synchronous and asynchronous contexts.

**Fix Date**: 2026/04/21

**Severity**: 🟡 Moderate

**Type**: Loading System

---

### [BUG-010] Multi-threaded configuration system writing causing data loss

**Issue**: In multi-threaded environments, when multiple threads call `config.setConfig()` simultaneously, the `read-modify-write` operation in `_flush_config()` is not atomic, potentially causing partial write loss.

**Cause**: Although `_flush_config()` uses `RLock`, there is no file lock protection between file read and write, and `_schedule_write`'s Timer may be triggered multiple times, causing overwrite.

**Affected Versions**: 2.3.0 - 2.4.2-dev.1

**Fixed Version**: 2.4.2-dev.2

**Fix**:
1. Added file lock mechanism (`_file_lock`) to ensure atomic file operations
2. Used temporary file writing followed by atomic renaming (`os.replace`/`os.rename`)
3. Improved `_schedule_write`'s Timer cancellation and rescheduling logic

**Fix Date**: 2026/04/21

**Severity**: 🔴 Critical

**Type**: Configuration System

---

### [BUG-011] Windows Ctrl+C unable to stop program

**Issue**: When running `python main.py` directly on Windows, pressing Ctrl+C does not terminate the program. After the program starts normally and outputs the router server information, Ctrl+C has no response, requiring the process to be forcibly killed via Task Manager. However, it can be stopped normally when started via `epsdk run`—but `epsdk run` runs through a subprocess model.

**Cause**: The `serve()` function of Hypercorn ASGI server internally registers its own SIGINT handler via `signal.signal(SIGINT, handler)`, overriding Python's default `KeyboardInterrupt` handling mechanism. When Hypercorn is started as a background task via `asyncio.create_task()`, its internal shutdown process cannot be triggered normally (as it expects the `worker_serve` mode), causing the Ctrl+C signal to be swallowed by Hypercorn without triggering any cleanup actions.

**Affected Versions**: 2.3.6 - 2.4.2

**Fixed Version**: 2.4.3-dev.0

**Fix**:
1. Switched the ASGI server from Hypercorn to Uvicorn (`pyproject.toml` dependency change)
2. Started the server directly using `uvicorn.Server._serve()`, **bypassing** the `capture_signals()` signal handling context manager
3. Implemented graceful shutdown via `server.should_exit = True`, canceling background tasks on timeout
4. Synchronously removed the subprocess running model and `runtime/cleanup.py` cleanup module (subprocess cleanup mechanism no longer needed)

**Fix Date**: 2026/04/28

**Severity**: 🔴 Critical

**Type**: CLI / Runtime

---

### [BUG-012] Hot restart failing to load updated module code

**Issue**: After executing `sdk.restart()` for a soft restart, the new code (e.g., new API routes) of modules/adapters upgraded via `epsdk install` does not take effect, and old logic is still run. The latest code must be loaded by completely restarting the process.

**Cause**: `_do_restart()` calls `entry_point.load()` during re-initialization, but this function returns cached old module objects from `sys.modules` instead of reloading from disk.

**Affected Versions**: Early versions - 2.4.3-dev.1

**Fixed Version**: 2.4.3-dev.1

**Fix**: After `uninit()` and before `init()`, clear the cache of loaded modules/adapters from `sys.modules` to ensure `entry_point.load()` loads the latest code from disk. Added `_collect_top_level_modules()` and `_invalidate_module_cache()` helper methods to deduce top-level module names via `top_level.txt` or entry-point value.

**Fix Date**: 2026/05/03

**Severity**: 🔴 Critical

**Type**: Loading System / Runtime

---

### [BUG-013] Module loading strategy sort logic error

**Issue**: `ModuleLoadStrategy` provides a `priority` field to declare module initialization priority, but the loading strategy implementation has a flaw, causing modules to be initialized in an unexpected order, actually following the `entry_points()` default order. When modules have initialization dependencies, the correct initialization order cannot be ensured through `priority`.

**Cause**: The sorting logic in the loading strategy implementation is flawed; `initialize_modules()` does not sort the module list by `priority`.

**Affected Versions**: 2.3.4 - 2.4.5-dev.2

**Fixed Version**: 2.4.5-dev.3

**Fix**: Before traversing `initialize_modules()`, sort the module list by `priority` in descending order. Modules with the same priority maintain their original relative order (stable sort).

**Fix Date**: 2026/05/15

**Severity**: 🟡 Moderate

**Type**: Loading System

---

### [BUG-014] Adapter middleware returning None causing event data loss

**Issue**: In `adapter.emit()` when executing the OneBot12 middleware chain, if a middleware returns `None` (e.g., forgetting to `return data`), subsequent middlewares and all event handlers receive `processed_data` as `None`, causing event processing to fail completely.

**Cause**: The middleware chain implementation `processed_data = await middleware(processed_data)` does not check if the return value is `None`, directly overwriting the previous processing result.

**Affected Versions**: unknown - 2.4.5-dev.3

**Fixed Version**: 2.4.5-dev.4

**Fix**: When a middleware returns `None`, ignore the return value, retain the original data, and output a warning-level log.

**Fix Date**: 2026/05/15

**Severity**: 🔴 Critical

**Type**: Adapter / Event System

---

### [BUG-015] Configuration file path dependent on working directory

**Issue**: The `ConfigManager`'s configuration file path defaults to the relative path `"config/config.toml"`, which relies on `os.getcwd()` for resolution at runtime. If the working directory changes during runtime (e.g., via `os.chdir()`), configuration file read/write operations point to the wrong location, causing configuration loss or reading old data.

**Cause**: In `__init__`, the relative path is directly stored without resolving it to an absolute path during initialization.

**Affected Versions**: 2.3.7 - 2.4.5-dev.3

**Fixed Version**: 2.4.5-dev.4

**Fix**: In `ConfigManager.__init__()`, if the passed path is relative, automatically resolve it to an absolute path using `os.path.abspath()`.

**Fix Date**: 2026/05/15

**Severity**: 🟡 Moderate

**Type**: Configuration System

---

### [BUG-016] BaseStorage confusing storing value None with key not existing

**Issue**: `BaseStorage.get_multi()` / `__getattr__()` cannot distinguish between "key not existing" and "key's value is None", treating a user explicitly stored `None` as if the key does not exist.

**Cause**: The retrieval logic directly uses `value is None` to determine if the key exists, lacking an independent "missing" marker.

**Affected Versions**: Early versions - 2.4.6-dev.6

**Fixed Version**: 2.4.6-dev.6

**Fix**: Introduced `_SENTINEL` sentinel value to distinguish "key not existing" from "value is None", eliminating confusion.

**Fix Date**: 2026/06/07

**Severity**: 🟡 Moderate

**Type**: Storage

---

### [BUG-017] WebSocket route auto_accept flag lost after service restart

**Issue**: After a service restart (e.g., `sdk.restart()`), all WebSocket routes' `auto_accept` configuration revert to `False`, causing originally expected auto-accept connections to hang, with clients receiving no response for a long time, manifesting as a stuck WebSocket connection.

**Cause**: `_restore_routes_from_records()` hardcodes `auto_accept` to `False` when restoring routes from persistent records, not reading the original record's value; simultaneously, the route storage tuple expanded from a binary tuple to a ternary tuple without synchronously updating the restore logic.

**Affected Versions**: 2.3.8-dev.0 - 2.4.6-dev.6

**Fixed Version**: 2.4.6-dev.6

**Fix**: The route storage tuple expanded to `(handler, auth_handler, auto_accept)`, and `_restore_routes_from_records()` reads the real `auto_accept` value from the record instead of hardcoding `False`.

**Fix Date**: 2026/06/07

**Severity**: 🔴 Critical

**Type**: Routing

---

### [BUG-018] HTTP/WS client concurrent calls causing crash and connection leaks

**Issue**: The HTTP and WebSocket clients in `Core/client.py` have multiple stability defects in concurrent scenarios, leading to connection leaks or process crashes:
- Concurrent calls to `ClientWebSocket.receive()` result in aiohttp raising `Concurrent call to receive() is not allowed`
- Concurrent calls to `_get_http_session()` / `_get_ws_session()` may create multiple sessions, and `_drain_sessions()` does not close old connections, causing connection leaks
- The exception handling order in `request()` is incorrect: `except ClientConnectionError` (ErisPulse exception) is never triggered, aiohttp's connection errors are caught by the general `except Exception`, leading to the "retry connection + session rebuild" logic (dead code) never executed
- `send_json()` ignores the `mode="binary"` parameter; `_get_ws_session()` does not pass default request headers

**Cause**: The client was initially implemented (2.4.6-dev.5) without concurrency protection and exception classification, mishandling aiohttp's exception hierarchy and ErisPulse's custom exception inheritance.

**Affected Versions**: 2.4.6-dev.5 - 2.4.8

**Fixed Version**: 2.4.8

**Fix**:
1. Added `_recv_lock` to serialize all `receive()` / `receive_text()` / `receive_bytes()` calls
2. Added `_session_lock` to protect session creation; `_drain_sessions()` changed to an async method and truly closes old sessions
3. Reconstructed `request()` exception handling order: `asyncio.TimeoutError` → `aiohttp.ClientConnectionError` (triggers session rebuild) → `aiohttp.ClientError` → `ClientError` (transparent pass) → `Exception`
4. Fixed `send_json()`'s mode handling, `_get_ws_session()`'s default request header pass, `close()`'s concurrent race, and `HttpResponse.__aexit__`'s repeated `release()`

**Fix Date**: 2026/06/12

**Severity**: 🔴 Critical

**Type**: Client

---

### [BUG-019] Adapter hot reload causing route conflicts and reload failure

**Issue**: When a third-party module (e.g., Dashboard) triggers adapter hot reload, or when adapter startup fails and retries, due to the uncleaned old routes (e.g., `onebot11_default`) from the previous registration, a `WebSocket path ... already registered` conflict is thrown, causing reload failure. A full process restart is required to recover.

**Cause**: `AdapterManager.shutdown()` only cleans routes via `unregister_all_by_namespace(platform)`, but adapters (e.g., OneBot11) register WebSocket routes using `onebot11_{account_name}` as the namespace, resulting in a granularity mismatch and an empty cleanup operation; startup failure retry paths also do not clean up previous residual routes.

**Affected Versions**: Early versions - 2.4.9

**Fixed Version**: 2.4.9

**Fix**:
1. Route registration automatically tracks `owner → namespace` ownership relationships via `current_owner` ContextVar
2. Added `unregister_all_by_owner(owner)`, cleaning up by owner during stop/restart, covering fine-grained namespaces
3. Added `_stop_adapter(platform)` primitive (stop equals cleanup), binding stopping the adapter and reclaiming its registered resources in a single call; `restart()` and startup failure retries both go through this entry
4. Added framework-level `adapter.restart(platform)` API, which third-party modules should call instead of directly manipulating adapter instances

**Fix Date**: 2026/06/12

**Severity**: 🔴 Critical

**Type**: Adapter / Routing

---

### [BUG-020] Subprocess mode `ep run <script>` cannot find subpackages in script directory

**Issue**: When running a script using `ep r .\main.py` in non-hot-reload mode, if the script has relative imports (e.g., `from qg import ...`), it reports `No module named 'qg'`. However, the `--reload` mode works fine.

**Cause**: The non-hot-reload mode directly calls `runpy.run_path()` to execute the script, which does not automatically add the script's directory to `sys.path`. In contrast, the `--reload` mode runs via `subprocess.Popen`, where the subprocess automatically inherits the current working directory, making `sys.path[0]` the script's directory, allowing it to work.

**Affected Versions**: 2.5.0 - 2.5.2-dev.0

**Fixed Version**: 2.5.2-dev.0

**Fix**: Before calling `runpy.run_path()`, manually insert the script's directory into `sys.path[0]`.

**Fix Date**: 2026/06/27

**Severity**: 🟡 Moderate

**Type**: CLI

---

### [BUG-021] SQL query builder rejecting valid wildcards and list expressions

**Issue**: `SQLiteQueryBuilder`'s `_build_select_sql()` calls `_validate_identifier()` for all SELECT columns, which uses a strict whitelist regex `^[a-zA-Z_][a-zA-Z0-9_]*$`, causing legitimate SQL syntax to be incorrectly judged as unsafe column names:
- `SELECT *` — `*` is a standard SQL wildcard
- `SELECT COUNT(*)` — aggregate function
- `SELECT users.name` — qualified column name
- `SELECT col AS alias` — column alias

Among these, `Select("*")` is used by modules like Cron, causing module `on_load` execution to fail and the module to fail to load.

**Cause**: In version 2.4.6, SQL injection protection was enhanced, introducing the `_validate_identifier()` whitelist validation. This validation is applied to all column names, but does not distinguish between read-side (SELECT/ORDER BY) and write-side (INSERT/UPDATE). SELECT columns allow complex SQL expressions and should not be restricted by simple identifier whitelists.

**Affected Versions**: 2.4.6 - 2.5.2-dev.1

**Fixed Version**: 2.5.2-dev.2

**Fix**: Changed the SELECT/ORDER BY column validation from whitelist mode to blacklist mode:
1. Added `_validate_select_column()` function, only blocking SQL injection dangerous characters (`;` `'` `"` `--` `/*` `*/` `\x00` newline)
2. Allowed any valid SQL column expression (`*`, `table.*`, `table.column`, `COUNT(*)`, `col AS alias`, etc.)
3. INSERT/UPDATE column names still maintain strict whitelist validation (only allow simple identifiers)

**Fix Date**: 2026/06/29

**Severity**: 🔴 Critical

**Type**: Storage

---

### [BUG-022] _resolve_account() account resolution regression (_accounts_data not filled)

**Issue**: After the 2.5.2 configuration system refactor, multi-account adapters declaring `AccountConfigClass` fail to resolve accounts when calling methods like `wait_reply`, `reply` that require sending messages. Even if the adapter correctly configures multi-account information, account resolution still fails.

**Cause**: In 2.5.2-dev.5, `_load_accounts()` (responsible for reading configuration + validation + filling `_accounts_data`) was refactored into `_ensure_accounts_exist()` (only generates configuration template), but `_resolve_account()` still checks `self._accounts_data is None`. Since `_ensure_accounts_exist()` no longer fills `_accounts_data`, this attribute remains `None`, causing `_resolve_account()` to prematurely return `(None, None)`, rendering account resolution completely ineffective.

**Root Cause Chain**:
```
_load_accounts() was deleted
  → __init__ no longer fills _accounts_data
    → _accounts_data is always None
      → _resolve_account() checks _accounts_data is None → return (None, None)
        → downstream calls to _resolve_account() (e.g., call_api) receive None
          → trigger error
```

**Affected Versions**: 2.5.2-dev.5 - 2.5.2

**Fixed Version**: 2.5.3

**Fix**: In `BaseAdapter.__init__`, after `_ensure_accounts_exist()`, restore the filling of `_accounts_data`:
```python
if self.AccountConfigClass is not None:
    self._ensure_accounts_exist()
    self._accounts_data = self.accounts  # restore filling, data source is the real-time read accounts property
```
The `_resolve_account()` logic remains unchanged, fully backward compatible:
- Adapters not declaring `AccountConfigClass`: `_accounts_data` remains `None` → return `(None, None)`
- Adapters declaring `AccountConfigClass`: `_accounts_data` is filled → normal resolution
- Adapters overwriting `_load_accounts` or manually setting `_accounts_data`: overwrite after `super().__init__()` with highest priority

**Fix Date**: 2026/07/07

**Severity**: 🔴 Critical

**Type**: Adapter / Configuration System

---

### [BUG-023] Adapter cache not refreshed after account configuration modification causing account resolution failure

**Issue**: After users modify the account configuration of multi-account adapters (e.g., filling in token) via Dashboard, the adapter still uses the old cache, and calling message-sending-related methods reports `未找到可用账户 (account_id=default)`. The new configuration must be loaded by restarting the process.

**Cause**: `_accounts_data` is only read from the configuration storage once in `BaseAdapter.__init__`, and is not refreshed afterwards. `AdapterManager._run_adapter()` and `restart()` do not re-read the account configuration before calling `adapter.start()`, causing the cache to be out of sync with the actual configuration.

**Affected Versions**: 2.4.6 - 2.5.4

**Fixed Version**: 2.5.4

**Fix**: In `AdapterManager._run_adapter()` and `restart()`, refresh `adapter._accounts_data = adapter.accounts` before calling `adapter.start()`, ensuring the latest configuration is used each time the adapter starts.

**Fix Date**: 2026/07/09

**Severity**: 🔴 Critical

**Type**: Adapter / Configuration System

---

### [BUG-024] storage.set() writing large numeric ID keys triggers OOM Kill

**Issue**: When calling `storage.set()` to write a nested key path containing a large numeric field (e.g., QQ group ID `871684833`), the process is killed by the container OOM (exit code -9), causing the service to crash and become unrecoverable.

**Cause**: In the recursive implementation of `_set_nested_value`, pure numeric fields in the nested key path are misjudged by `isdigit()` as list indices, triggering `current.extend([None] * (index - len(current) + 1))`, which attempts to allocate hundreds of millions of elements, instantly exhausting memory.

**Root Cause Chain**:
```
Key path contains a pure numeric field (e.g., group ID 871684833)
  → isdigit() misjudges as array index
    → extend([None] * (871684833 - len(current) + 1))
      → attempts to allocate hundreds of millions of elements
        → memory exhausted → container OOM Kill (exit code -9)
```

**Affected Versions**: 2.5.1 - 2.5.5

**Fixed Version**: 2.5.5

**Fix**:
1. Always use a dictionary when pre-creating intermediate layers, no longer guessing the container type based on whether the next segment is a number
2. When setting the final value, only handle indexing if the container itself is a list and the index is less than `STORAGE_MAX_LIST_INDEX` (10000); ignore large indices safely
3. Change the recursive implementation to an iterative one, eliminating potential infinite recursion risks in the original code
4. Add `STORAGE_MAX_LIST_INDEX` constant to `Core/constants.py`, centrally managing the safe index upper limit

**Fix Date**: 2026/07/10

**Reproduction Steps**:
```python
# Trigger by writing a nested key path containing a large number field (e.g., QQ group ID)
await sdk.storage.aset("groups.871684833.name", "某群")
# → Process memory surges instantly, killed by OOM
```

**Regression Tests**: `tests/unit/test_unit_storage.py` adds 4 regression test cases
- `test_nested_key_numeric_segment_as_dict_key` — precisely reproduces OOM scenario
- `test_nested_key_numeric_segment_multiple` — multiple consecutive numeric fields as dictionary keys
- `test_nested_key_existing_list_index_set_within_limit` — existing list index write within limit
- `test_nested_key_list_index_safety_limit` — safety limit verification for large indices

**Severity**: 🔴 Critical

**Type**: Storage

---

### [BUG-025] on_config_update callback not core-routed

**Issue**: The `on_config_update(old, new)` callback is defined in the base class (`BaseModule` / `BaseAdapter`), but the core framework does not associate it with the configuration change event. The actual behavior is: when modifying configuration via the configuration management panel, it can be triggered, but when manually editing `config.toml` or calling `setConfig()` code, `on_config_update` is not triggered.

**Cause**: `ConfigManager` emits `config.set` / `config.updated` lifecycle events when configuration changes, but lacks the subscription logic to forward these events to each component's `on_config_update` method.

**Root Cause Chain**:
```
Core does not subscribe to config.set / config.updated
  → configuration change events have no forwarding
    → on_config_update is not called
      → manual file editing / code setConfig does not trigger hot update callback
```

**Affected Versions**: All versions

**Fixed Version**: 2.6.2

**Fix**: `ModuleManager` / `AdapterManager` register `config.set` (covers code `setConfig()` path) and `config.updated` (covers manual file editing path) event subscriptions, match by configuration key prefix and call the corresponding component's `on_config_update`, passing type-safe configuration objects. Also fix `_flush_config()` writing file without synchronizing `_config_mtime`, avoiding framework self-writing being mistakenly judged as external modification and repeatedly triggering `config.updated` by file monitoring task.

**Compatibility Note**: Configuration hot update is now centrally maintained by the framework core. Previously, the configuration management panel triggered the logic, which has been removed, so after upgrading the framework, the configuration management panel must also be upgraded, otherwise duplicate triggers (core + panel each call once) will occur. The `on_config_update` method signature and semantics remain unchanged, subclasses need no modification.

**Fix Date**: 2026/07/23

**Severity**: 🟡 Moderate

**Type**: Configuration System

---

### [BUG-026] notice/request event reply target inference error

**Issue**: When calling `event.reply()` in a group notice event (e.g., member joining group `group_member_increase`), the message is sent to the user who triggered the event's private chat, not the group where the event occurred. Similarly, in friend notice events, the reply target may be incorrect.

**Cause**: `infer_receive_type()` directly returns the event's `detail_type` as the session type. For message events, this is correct (`detail_type` values `private`/`group` are session types), but for notice/request events, `detail_type` is a semantic subtype (e.g., `group_member_increase`, `friend_increase`), not a session type. Subsequent `convert_to_send_type()` and `get_id_field()` lookups in the mapping table fail to find the value, defaulting to `"user"` / `"user_id"`, causing the reply target to be incorrect.

**Root Cause Chain**:
```
notice event detail_type="group_member_increase"
  → infer_receive_type() directly returns "group_member_increase"
    → convert_to_send_type("group_member_increase") not in mapping table → default to "user"
    → get_id_field("group_member_increase") not in mapping table → default to "user_id"
      → target_id = event["user_id"]  ← new member's private chat (not the group)
```

**Affected Versions**: All versions

**Fixed Version**: 2.7.0-dev.3

**Fix**: `infer_receive_type()` adds a check—`detail_type` is returned directly only if it is a known session type (standard or custom type); otherwise, the correct session type is inferred based on the ID field (`group_id` / `channel_id` / `user_id`, etc.).

**Regression Tests**: `tests/unit/test_unit_session_type.py` → `TestNoticeRequestTypeInference` (10 test cases)

**Fix Date**: 2026/07/29

**Severity**: 🟢 Minor

**Type**: Event System

---

### [BUG-027] Route rate limiting cleanup task uses fixed window causing long window rate limit rules to fail

**Issue**: When setting route rate limiting rules to long windows (e.g., `100/hour`, `{"requests": 100, "window": 3600}`), rate limiting is ineffective—practically behaving like `100/minute` (up to ~6000 requests per hour), failing to provide the expected hourly protection.

**Cause**: `_apply_rate_limit` parses the actual `window` (up to 3600 seconds) per route, and per-request checks use this window; however, the background cleanup task `_cleanup_expired_rate_limits` uses a fixed constant `DEFAULT_RATE_LIMIT_WINDOW_SECS` (60 seconds) as the unified cleanup threshold for all routes. Thus, time stamps earlier than 60 seconds are cleared prematurely by the cleanup task, preventing the hour window from accumulating nearly 100 records, severely weakening the rate limit.

**Root Cause Chain**:
```
_apply_rate_limit parses window=3600 (100/hour)
  → per-request check uses 3600s retention time (correct)
  → but _cleanup_expired_rate_limits uses fixed max_window=60s for cleanup
    → time stamps earlier than 60s are cleared
      → the hour window always retains only the most recent 1 minute of records
        → 100/hour effectively degrades to ~100/minute (relaxed by ~60x)
```

**Affected Versions**: 2.6.0-dev.0 - 2.7.0-dev.4

**Fixed Version**: 2.7.0-dev.5

**Fix**: Added `_rate_limit_windows: dict[str, int]` to record each route's actual window; `_apply_rate_limit` writes the window on first entry creation; `_cleanup_expired_rate_limits` changes to clean up by each key's own window (fallback to default if missing); cleanup deletion and `stop()` synchronously maintain both dictionaries.

**Fix Date**: 2026/07/31

**Regression Tests**: `tests/unit/test_unit_router.py` → `TestRateLimit::test_cleanup_respects_per_route_window`

**Severity**: 🔴 Critical

**Type**: Routing

---

### [BUG-029] Configuration listener task broadcasts incomplete TOML and silently swallows exceptions

**Issue**: When the user manually edits `config.toml` and saves it halfway (producing a temporary syntax error), the configuration monitoring background thread detects the mtime change, reloads the configuration, but fails to load and still broadcasts an empty configuration `{}` via the `config.updated` event, causing adapters/modules' `on_config_update` to receive an empty configuration, mistakenly perceiving all configuration items as cleared and reverting to default values. Additionally, the listener loop uses `except Exception: pass` to silently swallow all exceptions, making it impossible to diagnose watcher failures.

**Cause**: Two defects叠加:
1. `_load_config` overwrites `self._cache` to `{}` when TOML syntax error/permission error occurs, but the background listener thread `_watch_loop` and cache timeout path `_check_cache_validity` unconditionally execute `_emit_config_updated()` after calling `_load_config()`, broadcasting the "empty cache from failed load" as a real change.
2. `_watch_loop`'s `except Exception` does not log any messages.

**Root Cause Chain**:
```
User saves halfway → TOML syntax error
  → _load_config() overwrites _cache = {}
    → _watch_loop unconditionally _emit_config_updated(new_config={})
      → adapters/modules on_config_update receive empty configuration
        → mistakenly perceive configuration as cleared, revert to default values
```

**Affected Versions**: 2.6.2-dev.1 - 2.7.0-dev.4

**Fixed Version**: 2.7.0-dev.5

**Fix**:
1. `_load_config` changed to return `bool`; on TOML syntax error/permission/other errors, retain the last valid cache (do not overwrite to `{}`), only record diagnostic logs and return `False`
2. `_watch_loop` and `_check_cache_validity` emit `config.updated` only if `_load_config()` returns `True`
3. `_watch_loop`'s `except Exception` changed to warn-level logging (new i18n key `core.config.watcher_error`, synchronized in five languages)

**Fix Date**: 2026/07/31

**Regression Tests**: `tests/unit/test_unit_config.py` → `test_malformed_toml_preserves_last_valid_cache`, `test_permission_denied_logs_clear_message` (updated to verify cache retention + return False)

**Severity**: 🟡 Moderate

**Type**: Configuration System

---

### [BUG-030] Configuration watcher race condition causing setConfig delayed write silently loses data

**Issue**: Multiple users reported that after using `config.setConfig(key, value)` (default `immediate=False`) to write configuration, their module configurations did not write to `config.toml`, while other modules' configurations were normal. Setting `immediate=True` (force flush) could avoid this. The result is: configuration written during runtime is lost after next restart, while configuration generated during startup is retained.

**Cause**: Two overlapping defects:
1. **Logical defect**: `_watch_loop` unconditionally `_dirty_keys.clear()` when `_check_file_change()` returns `True`. But `_check_file_change()` only uses `!=` to compare mtime, and the framework's own `_flush_config` writing also changes mtime—although `_flush_config` updates `_config_mtime` after writing, the watcher thread may still observe the mtime difference between file writing and mtime assignment (and on coarse-grained file systems), mistakenly judging it as "external modification" and clearing all dirty keys.
2. **Thread defect**: `_watch_loop` operates `_write_timer`/`_dirty_keys` without holding `_lock`, causing data races with `setConfig` (holding lock to write `_dirty_keys`), `_schedule_write` (holding lock to write `_write_timer`).

**Root Cause Chain**:
```
Module A setConfig(immediate=True) → flush writes, mtime changes
  → User module setConfig(immediate=False) → enters _dirty_keys, flushes after 5s
    → watcher polls, _check_file_change observes mtime difference from previous self-write
      → _dirty_keys.clear() → user module's dirty keys are silently discarded
        → configuration missing after restart
```

**Affected Versions**: 2.6.0 - 2.7.0

**Fixed Version**: 2.7.1

**Fix**:
1. Added `_last_self_write_mtime` field; `_flush_config` records it after writing; `_check_file_change` compares it first when mtime changes, matches then returns `False`
2. Entire `_watch_loop` holds `_lock`; truly external modification retains `_dirty_keys` (merge semantics), next flush merges with external content (dirty keys take precedence), no longer `clear()`
3. `getConfig`/`_check_cache_validity` path is unaffected (reload does not clear dirty keys)

**Fix Date**: 2026/08/06

**Regression Tests**: `tests/unit/test_unit_config.py` → `test_self_write_not_detected_as_external`, `test_external_change_preserves_dirty_keys`, `test_flush_merges_dirty_with_external`

**Severity**: 🔴 Critical

**Type**: Configuration System

---

### [BUG-032] Configuration delay write period "write-then-read" reads old values

**Issue**: After `config.setConfig()` (default `immediate=False` delayed ~5 seconds write), writing a dotted key and immediately reading its parent/ancestor node (e.g., `set_erispulse_section("scope.actions.MyModule", {...})` then calling `get_erispulse_config()`) returns the old value, the written sub-key "disappears", only visible after flush. Scope configuration hot update and other "write-read-write" scenarios are affected (2.8.0 test plugin `/t_section` use case exposes this).

**Cause**: `setConfig` stores dotted keys in the dirty queue `_dirty_keys` in flat form, only `getConfig`'s exact key query hits the dirty queue; tree path query (e.g., `getConfig("ErisPulse.scope")`) only walks the cache tree, not overlaying dirty values—during the delay flush period (`_flush_config` merges dirty keys into cache and clears the queue), a read-you-write gap forms.

**Affected Versions**: 2.6.0 - 2.8.0-dev.1

**Fixed Version**: 2.8.0-dev.1

**Fix**: `getConfig` introduces dirty overlay semantics—① exact match dirty key returns directly (original behavior unchanged); ② dirty key is the query key's ancestor → take the longest dirty ancestor and parse the remaining path in its value subtree; ③ dirty key is the query key's descendant → build an overlay subtree (`_dirty_overlay`) and deep merge with the cache subtree (`_deep_merge`, override priority, does not modify original cache object). No dirty key uses the original fast path, zero additional overhead.

**Fix Date**: 2026/09/04

**Regression Tests**: `tests/unit/test_unit_config.py` → `test_get_config_overlays_dirty_descendant`, `test_get_config_overlay_merges_with_cache_siblings`, `test_get_config_overlay_new_branch`, `test_get_config_dirty_ancestor_query`, `test_get_config_dirty_exact_key_still_wins`

**Severity**: 🟡 Moderate

**Type**: Configuration System

---

### [BUG-033] wait_reply suspended replies starved by high-priority processors

**Issue**: When a module calls `wait_reply()` to wait for a user reply, if the reply message is claimed by a higher-priority event handler (`mark_processed()`), the command dispatcher sees the `_processed` flag at the entry and returns directly, leaving the reply matching logic at the end of the dispatcher never executed—the waiting party receives no reply and can only wait until timeout returns `None`. Typical trigger scenario: robots using high-priority message processors (recording/auditing/blocking types) cause random failure of all dialog interactions.

**Cause**: Reply matching `_check_pending_reply` is placed at the end of `_handle_message` (only executed if command does not match), while `_processed` checking is before it—the order of claim checking and reply hit determination is reversed. Interactive waiting is a framework-level session continuation mechanism, not a competing processor, and should not be affected by other processors' claim.

**Affected Versions**: 2.2.0-dev.0 - 2.8.0-dev.1

**Fixed Version**: 2.8.0-dev.2

**Fix**: Move reply hit determination to the entry of `_handle_message` (before `_processed` checking, only for message events): first attempt to complete the suspended conversation, if hit, the event is marked as processed, and the subsequent checks naturally short-circuit; if not hit, continue the original command matching process. Also delegate the determination chain to a new session manager (`Core/Event/interaction.py`), gaining the ability to cancel by affiliation and permission review.

**Fix Date**: 2026/09/08

**Regression Tests**: `tests/unit/test_unit_interaction.py` (TestRegisterResolve hit/miss/claim flag), `tests/unit/test_unit_event.py` (wait_reply full chain)

**Severity**: 🟡 Moderate

**Type**: Event System / Command System

### [BUG-034] Persist=False scope runtime bindings silently overwritten by arbitrary subsequent config writes

**Issue**: `scope.set_module(..., persist=False)` and similar runtime writes only modify memory `self._data`; however, scope subscribes to `config.set` / `config.updated` events, and any code writing configuration (e.g., a module loading its default configuration) triggers scope to rebuild the entire configuration tree from the configuration file, silently discarding all previous runtime bindings (reverting to default allow), with no log warning. Scenarios depending on runtime bindings (e.g., Dashboard "runtime-only" switches, module runtime dynamic disabling) revert behavior after unrelated module configuration writes.

**Root Cause**: The root cause chain is: `scope.set/delete(persist=False)` only writes memory (`Core/scope.py`) → Any `setConfig` triggers `config.set` event → `_on_config_updated` unconditionally `_load_config()` → `_apply_tree()` replaces `self._data = {...}` in its entirety → Runtime bindings not in the configuration file are discarded.

**Affected Versions**: 2.8.0-dev.1 - 2.8.0-dev.2
**Fixed Versions**: 2.8.0-dev.2
**Fix Content**: Introduce a runtime override layer `_runtime_overrides` (including sentinel for deletion): `persist=False` writes/deletes are recorded into the override layer, and `_apply_tree()` rebuilds the persistent layer and replays in write order, keeping runtime rules effective after any configuration write; `persist=True` writes/deletes clear corresponding override records (user persistence semantics take precedence); `config.set` is filtered by event key, and `config.updated` compares new and old scope nodes, rebuilding only when scope actually changes (with LRU cache invalidation to avoid unrelated write flushing); `unregister_by_owner()` is added for module unload to clean up at the calling side. `Core.Event.overrides` has a similar issue with persist=False runtime overwrites, which is also fixed using the override layer architecture.
**Fix Date**: 2026/09/09

**Reproduction Steps**: ① `scope.set_module("testplat", blocked=["TestB"], persist=False)` → returns False; ② Any module executes `config.setConfig("HelpModule", {...})` → triggers scope rebuild; ③ `scope.is_allowed("testplat", None, "TestB")` returns True (expected to remain False).
**关联**: Issue #432
**Regression Tests**: `tests/unit/test_unit_scope.py::TestRuntimeOverrideSurvival` (survival of unrelated writes, replay after tree rebuild, deletion sentinel, persistent clear, precise invalidation, owner cleanup)

**Severity**: 🟡 Medium
**Type**: Configuration System / Runtime

---

### [BUG-035] Configuration panel select options and dict fields render as [object Object]

**Issue**: In the WebUI configuration panel, select field options display as `[object Object]` (e.g., dynamically generated color style options); dict fields (e.g., `stalker_mode`, `knowledge_base` and other nested configuration sections) that are not declared with a control type display as `[object Object]` in text boxes, making them unviewable and uneditable.

**Root Cause**: Two independent defects: ① The framework i18n parser `_resolve_i18n_text` only restores dictionaries with the `i18n` key; when option labels are dictionaries with only a `default` key (dynamic text without an `i18n` key), they are passed through as-is, and the frontend `esc(label)` string coercion results in `[object Object]`; ② The Dashboard rendering branch only applies JSON textarea for array types, and dict values fall into the plain text input branch, being coerced by `String()`. Additionally, if a module mistakenly declares `_schema_meta` as a regular dataclass field (missing the `ClassVar` annotation), it enters the schema as a configuration field, exacerbating confusion.

**Affected Versions**: 2.7.0 - 2.8.0-dev.2
**Fixed Versions**: 2.8.0-dev.2
**Fix Content**: ① `_resolve_i18n_text` supports dictionaries with only a `default` key, restoring them as text; ② The framework schema/template/default value/populate/validate five places consistently exclude fields with underscore prefixes (harmless if mistakenly declared); ③ Dashboard select option label objects are fallback parsed (with `default` prioritized), and dict/table fields are rendered as JSON textarea (saving path as `tp=object` JSON.parse backwrite, full round trip).
**Fix Date**: 2026/09/09

**Regression Tests**: `tests/unit/test_unit_config.py::TestResolveI18nDefaultOnlyDict`, `TestSchemaUnderscoreFieldExclusion`

**Severity**: 🟡 Medium
**Type**: Configuration System

---

### [BUG-036] Configuration write failures when multiple instances share the configuration directory (ENOENT)

**Issue**: In Docker deployment scenarios (multiple containers mounting the same host configuration directory), the log occasionally shows two consecutive lines of `Failed to write configuration file ... [Errno 2] No such file or directory: '...config.toml.tmp' -> '...config.toml'`. This configuration write is discarded (the old configuration is fully preserved, no configuration loss is observed), functionality is unaffected, but repeated alerts interfere with troubleshooting, and the pending configuration items must wait for the next write to be written to disk.

**Root Cause**: The root cause chain is: `_flush_config` / `setConfigTemplate` uses a **fixed-name** temporary file `config.toml.tmp` to carry new content, and after `write()` does not `fsync` before `rename()`. When two ErisPulse instances share the same configuration directory, B instance `open("w")` may **truncate** A instance's temporary file currently being written → When A `rename()` occurs, the target has been taken by B or its content truncated, resulting in ENOENT (i.e., the two consecutive error lines in user logs). In reported cases, only write failure alerts are observed (the old configuration is preserved); if the timing is more extreme, `rename` may output an empty/half-written `config.toml` (a potential risk, not yet exploded in real environments). In single-instance scenarios, ext4's delayed allocation also has a "crash window" where `rename` metadata is committed before data blocks (SIGKILL / power loss). `_file_lock` is a process-level `threading.RLock`, which has no constraint on cross-process/cross-container writes.

**Affected Versions**: 2.2.0-dev.0 - 2.8.0

**Fixed Versions**: 2.8.1

**Fix Content**: Configuration writes are unified into `_atomic_write_text()`: generate a unique temporary file per process using `mkstemp` in the same directory (eliminating fixed-name contention, multiple instances degrade to last-writer-wins, no more ENOENT) → After writing, `flush + fsync` forces data to disk (eliminating the "rename is effective, data is not written" window) → `os.replace` atomically replaces the target (atomic on POSIX/Windows, at any moment the disk has either complete old content or complete new content); fsync the configuration directory on POSIX. Three write points (`_flush_config`, `setConfigTemplate`, root directory configuration migration) switch to this; the logic for cleaning up abnormal paths is refactored with the unique temporary file name. Add **multi-instance detection**: acquire an advisory lock (POSIX `flock` / Windows `msvcrt.locking`) on the configuration directory lock file `.erispulse_config.lock` at startup, output an i18n warning if occupied (does not block startup), and the lock is automatically released by the OS when the process exits, with no ghost locks.

**Fix Date**: 2026/09/13

**Reproduction Steps**: ① Two containers mount the same host `config/` directory and run ErisPulse simultaneously; ② Trigger a configuration write in any instance (e.g., module registering default configuration); ③ Observe the log showing ENOENT write failure alerts, and this write is discarded (the old configuration is preserved).

**关联**: User report (1Panel container ×2)

**Regression Tests**: `tests/unit/test_unit_config_atomic_write.py` (complete content write / no temporary file residue / write failure preserves original file / double instance concurrent write always produces a legal file / lock file creation / multi-instance warning / migration atomic write)

**Severity**: 🟢 Minor

**Type**: Configuration System

---

### [BUG-037] Commands with space-separated names registered as subcommands are never triggered

**Issue**: After registering a subcommand with a space-separated multi-token command name (e.g., `@command("admin add")`), the command can be registered normally and appears in the help list, but when the user sends `/admin add`, the robot never responds—the input is matched as the parent token `admin` plus the parameter `["add"]`; if the parent token is also unregistered, there is no response at all. Only when using dot notation (e.g., `admin.reload`, treated as a single token) can this be avoided.

**Root Cause**: The root cause chain is: `CommandHandler.__call__` stores any command name (including space-separated forms) as-is into the flattened `self.commands` dictionary → During distribution, `_try_execute_command` only matches the first message token (`cmd_name = parts[0]`) → Multi-token command names as dictionary keys are never found. There is an inconsistency in the space assumption between registration and matching phases, and there is no warning during registration (silent failure).

**Affected Versions**: From the introduction of the command system to 2.8.0

**Fixed Versions**: 2.8.1

**Fix Content**: The matching layer is changed to **longest prefix matching**: from the longest candidate (`" ".join(parts[:n])`, n capped by the maximum token count of registered command names/aliases cached `_max_name_tokens`) down to lower levels, attempting to match, and executing with the remaining tokens as parameters, with downstream scope/ACL/overwrites/master/permission chains naturally effective for the full command name. Accompanying semantics: when parent and child commands coexist, unregistered subcommands fall back to the parent command (unchanged historical behavior); when a subcommand is not declared `permission`, it inherits the nearest ancestor command's declared permission (protecting the parent command protects all its subcommands); only when a single-token command is registered is the first match immediate, and the distribution overhead is consistent with the original. `unregister` / `unregister_by_owner` / full cleanup also maintain the token count cache.

**Fix Date**: 2026/09/13

**Reproduction Steps**: ① Register `@command("admin add")` in a module; ② Send `/admin add x`; ③ Before the fix, there is no response (or it is caught by the registered `/admin` as a parameter), after the fix `admin add` triggers and `get_command_args()` is `["x"]`.

**Regression Tests**: `tests/unit/test_unit_command_subcommand.py` (longest prefix matching / only subcommand triggers / three-level nesting / case-sensitive two modes / single and multi-token alias / event payload full name / life cycle hook full name / permission inheritance six examples / ACL glob full name / master / unregistration fallback and cache recalculation)

**Severity**: 🟡 Medium

**Type**: Event System

---

### [BUG-038] Persist=False runtime bindings are written to disk along with persistent writes, reviving after module unloading

**Issue**: Runtime bindings written with `scope.set(path, value, persist=False)` (documented as not writing to disk, invalidating after process restart, clearing when module unloads) are written to the user's `config.toml` along with any unrelated `persist=True` write (default value, such as module `set_module` / WebUI save configuration); after the module unloads and unregisters the runtime binding, the binding is "revived" from disk and continues to be effective upon the next configuration reload, and even after process restart, it still exists—contradicting the "runtime binding does not write to disk" semantic contract, and it is extremely difficult to debug.

**Root Cause**: The root cause chain is: `ScopeManager.set()` first writes the value into the memory configuration tree `_data` (runtime bindings are also directly written into `_data`) → The persistence branch makes a deep copy snapshot of the entire `_data` and submits it to `update_erispulse_config` for differential writing to disk → The snapshot mixes in the values of the `persist=False` bindings. `delete(persist=True)` is the same source: the live reference (the `parent` node) is handed over to the delayed write dirty queue, and during the period the dirty queue lingers, modifications to sibling keys of the node by other writes are written to disk together, and the live reference exists in the dirty queue during the cross-write contamination window.

**Affected Versions**: 2.8.0-dev.2 - 2.9.0-dev.0

**Fixed Versions**: 2.9.0-dev.2

**Fix Content**: Introduce a persistent baseline `_persisted_tree` (a mirror image of the disk truth refreshed by configuration tree reconstruction): `set(persist=True)` only applies this change to the baseline and submits it for differential writing, never including runtime bindings in persistent content; "write and read immediately" is restored directly from the memory final state snapshot, no longer going through `_apply_tree` to avoid polluting the baseline. `delete(persist=True)` is the same口径: apply the deletion to the baseline and hand over a deep copy of the baseline subtree to the persistence layer; `set_action` as a whole replaces semantics first delete according to the same口径 then write, old rule keys do not remain in persistent content.

**Fix Date**: 2026/09/27

**Reproduction Steps**: ① In a module, execute `scope.set("bots.p.debug_mode", {"blocked": ["X"]}, persist=False)`; ② Trigger any persistent write (e.g., another module calls `set_module`); ③ Open `config/config.toml`, see `debug_mode` has been written (before fix); ④ After unloading the module (runtime binding is unregistered), trigger configuration reload, `scope.get("bots.p.debug_mode")` still returns the bound value.

**Regression Tests**: `tests/unit/test_unit_scope.py::TestPersistBaseline` (runtime binding does not write to disk with unrelated persistent write / does not revive after unload / delete submits baseline subtree without runtime sibling keys / set_action replacement leaves no residual key / cache_size configuration takes effect)

**Severity**: 🔴 Severe

**Type**: Configuration System

---

### [BUG-039] Inconsistent read/write when whole-section write and dot-write coexist (dot-write lost)

**Issue**: During the delayed write window, when both whole-section write (`setConfig("Mod", {...})`, e.g., `BaseModule.cfg` written back) and dot-write (`setConfig("Mod.key", v)`, e.g., configuration hot-update/test tool overwrite) coexist in two variants: Variant A (read path) — `getConfig("Mod")` returns the old whole-section pending write snapshot, not seeing the later dot-write (dot-read path is normal); Variant B (write path, more serious) — dot-write before whole-section write (common test tool injection overwrite → module `self.cfg = ...` write-back sequence) → flush applies dirty keys in insertion order, whole-section write replaces the section as a whole, **dot-write is permanently lost on disk**. The production environment "configuration hot-update + module runtime write-back" combination can trigger this, unrelated to the test environment (ErisPulse-DailyCard test feedback exposed).

**Root Cause**: `getConfig` step ① (exact hit `_dirty_keys`) returns `return self._dirty_keys[key]` early, completely bypassing step ④ `_dirty_overlay` descendant overlay; `_flush_config` applies dirty keys in insertion order, whole-section write happens to be after dot-write, dot-value is replaced. Additionally: step ① returns dirty queue **original object reference**, caller modifying the returned dict directly changes the pending write state.

**Affected Versions**: 2.6.0 - 2.9.0-dev.2

**Fixed Versions**: 2.9.0-dev.2

**Fix Content**: During the dirty window, unify **specificity priority** semantics — dot-write (more specific) takes precedence over whole-section write (wider), read path and write path are consistent: ① `getConfig` after exact hit pending write key still overlays `_dirty_overlay` descendant pending write values (non-dict values return overlay subtree, consistent with ③+④ scalar edge cases); ② `_flush_config` applies dirty keys in path depth order (parent first, descendant last, stable sort maintains insertion order for same depth writes). Cost: within the same dirty window (~5 seconds), whole-section write-back cannot overwrite pending dot-writes — after read path is fixed, read-modify-write naturally carries dot-writes, actual impact surface is extremely small. ③ Involved pending write value `getConfig` returns (exact hit / ancestor subtree / overlay merge) are changed to `copy.deepcopy` isolated copy, no longer leaking dirty queue internal reference; unmodified fast path and pure cache read behavior remain unchanged.

**Fix Date**: 2026/09/28

**Reproduction Steps**: ① `setConfig("FB.y", 1)`; ② `setConfig("FB", {"z": 2})`; ③ `force_save()` — before fix, disk only has `[FB] z = 2` (y lost), after fix `{"y": 1, "z": 2}`; Variant A: after steps ①②, do not save directly `getConfig("FB")` — before fix does not contain `y`, after fix visible.

**Regression Tests**: `tests/unit/test_unit_config.py::TestSectionAndDottedDirtyConsistency` (Variant A two insertion orders / Variant B save and order independence / three-level mixed survival / isolated copy / ancestor subtree isolation)

**Severity**: 🟡 Medium

**Type**: Configuration System

### [BUG-040] Command tail parameters are silently lost when platform segments messages

**Issue**: When the platform splits a message into multiple text segments (e.g., `/kick` and parameters are separated by mention segments, or input method segmentation), command distribution only takes the first text segment for matching — `/艾特 @xxx 123` is parsed as an argumentless `艾特`, and commands declared with `args=` directly report "missing parameter", with no trace left.
**Cause**: In `command.py`, the text extraction loop takes the first `type=="text"` segment and `break`s, discarding the remaining segments (including all non-text segments).
**Affected Versions**: 2.6.0 (command distribution introduced) - 2.10.0
**Fixed Versions**: 2.10.1-dev.0
**Fix Content**: Command text is changed to collect all text segments in order and concatenate them with spaces; mention/image layers no longer cause the entire command to fail to parse; simultaneously complete error tolerance for malformed segments (`message` is None/string/non-dict segment no longer crashes the distributor).
**Regression Tests**: tests/unit/test_unit_command_multiseg.py

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-041] Rejected commands via alt_message chain rerun: duplicate reply and permission function side effects both triggered

**Issue**: When the adapter's `alt_message` differs from the message segment text (e.g., alt contains @text prefix), a command hit by scope/ACL/master/permission rejection causes the distributor to rerun the entire chain using alt_message — the user receives two "insufficient permissions" replies, and custom permission functions (often with database/query/counter side effects) are called twice.
**Cause**: The rejection path `return False` and "no command matched" share the same return value, so the distributor assumes it can try alt fallback; however, the event was claimed before rejection, and the rerun only executes the reply and permission check again.
**Affected Versions**: 2.9.0 (governance/permission chain formed) - 2.10.0
**Fixed Versions**: 2.10.1-dev.0
**Fix Content**: Text processing is changed to a three-state contract (unmatched/consumed/rejected) — after matching a registered command (regardless of rejection), alt fallback is no longer attempted; only when no command is matched is alt fallback retained.
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_denied_command_not_rerun_via_alt

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-042] wait_reply registered within command handler is immediately consumed by the same triggering message

**Issue**: When `wait_reply` / registering interaction wait is called within the command execution body, the wait is immediately consumed by the same command message — the first interaction step is skipped, and the "user reply" is actually the command text itself (misleading/incorrect data).
**Cause**: `_handle_message` calls `interaction.resolve` once at the start and once at the end of the method; the second resolve at the end of the command execution can match the wait newly registered during execution; when cmdpass is off, alt missing scenario判定 is an empty string and is released directly, exacerbating the problem.
**Affected Versions**: 2.8.0 (interaction session system introduced) - 2.10.0
**Fixed Versions**: 2.10.1-dev.0
**Fix Content**: The distribution chain is converged to a single `interaction.resolve` (at the method start), and the second call at the end is removed; waits are unified to be consumed by the next message.
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_wait_reply_not_consumed_by_command_trigger

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-043] Multiple paths with the same select() key silently cancel the first

**Issue**: When `event.select()` derives multiple expectations to the same session key (same user different pattern, multiple session expectations, etc.), the later registered path cancels the earlier one with "conflict", and select immediately throws `InteractionCancelled` instead of the documented timeout returning `(None, None)`.
**Cause**: Each path independently calls `interaction.register`, and its mutual exclusion semantics send `REASON_CONFLICT` to cancel the old wait for the same key; the comment claims "multiple paths per user are independent and do not conflict due to event copy" is incorrect — the copy only changes `user_id`, and multiple paths for the same user have identical keys.
**Affected Versions**: 2.9.0 (select introduced) - 2.10.0
**Fixed Versions**: 2.10.1-dev.0
**Fix Content**: Select is changed to aggregate waits — all expectations are merged into a single entry with a custom matcher (key set registration, sharing the same future), and any path match returns the corresponding index; multiple paths for the same key naturally coexist.
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_select_same_user_multi_branch

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-044] BaseConverter.at() produces OB11 legacy "at" segment, whole framework mention detection does not recognize

**Issue**: When the adapter uses `BaseConverter.at()` to assemble incoming events, `must_at_bot` / `has_mention()` / `on_at_message` all fail — the @bot command silently fails in groups.
**Cause**: `at()` produces `{"type": "at"}` (OB11 form), while the framework's mention detection and construction side (MessageBuilder/sending modifiers) are all OB12's `"mention"`, with two separate tracks and no warnings.
**Affected Versions**: Version no earlier than 2.5.0 - 2.10.0
**Fixed Versions**: 2.10.1-dev.0
**Fix Content**: `at()` is changed to produce `{"type": "mention", "data": {"user_id": ...}}` (method name retained as alias, new `mention` alias added).
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_converter_at_produces_mention

**Severity**: 🟡 Medium
**Type**: Adapter

### [BUG-045] Interaction primitives fail to timeout and commands fail to penetrate without alt_message

**Issue**: When the adapter fills only the message segment and not `alt_message`, `confirm` / `choose` / `collect` wait forever for the user's plain-text reply (e.g., "yes"); registered commands during the waiting period never execute; `Event.get_text()` returns an empty string, causing scaffolding examples to fail silently.
**Cause**: All these paths directly take the `alt_message` string, with no message segment fallback — the framework's "alt_message is an optional field for adapters" contract means that only segment filling is a valid form.
**Affected Versions**: Versions since the introduction of interaction primitives - 2.10.0
**Fixed Versions**: 2.10.1-dev.0
**Fix Content**: Unify the `extract_text` approach of `alt_message` priority + text segment fallback (five interaction primitive value/extraction points, cmdpass judgment, `Event.get_text()/get_message_text()`).
**Regression Tests**: tests/unit/test_unit_command_multiseg.py

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-046] Nested sub-table headers drift to top-level table in declarative configuration templates

**Issue**: When declaring configuration with nested dataclass (ConfigClass containing dataclass fields), the first time a configuration template is generated, the sub-table header `[Nested]` falls to the top level instead of inside the component section — adapters reading `cfg.嵌套字段` cannot get values; `config.full.example` also has misaligned headers.
**Cause**: The template generator renders relative table headers (e.g., `[Nested]`) for nested dataclass, but TOML table header semantics are absolute paths from the root; `setConfigTemplate` old implementation moves the parsed table object into the component section, and `full.example` directly text assembles, both paths fail to re-anchor the relative table header under the component path.
**Affected Versions**: 2.10.0 - 2.10.1 (nested dataclass template rendering introduced with this version)
**Fixed Versions**: 2.10.2
**Fix Content**: `setConfigTemplate` precisely re-anchors table headers based on the template's parsed sub-table path (e.g., `[Nested]` → `[组件名.Nested]`); `config.full.example` generation side passes `_prefix` to directly produce absolute table headers.
**Regression Tests**: tests/unit/test_unit_config.py::TestTomlclassEngineMigration::test_template_write_idempotent_and_nested_anchored

**Severity**: 🟡 Medium
**Type**: Configuration System / Adapter

---

### [BUG-047] Service directory enumeration misses lazy-loaded modules

**Issue**: `sdk.module.services()` full directory enumeration skips un-instantiated (lazy-loaded) modules — even if the module declares `meta.services`, it does not appear in the directory; single-module precise queries `services("Name")` and topology `get_topology()` are unaffected.
**Cause**: `ModuleManager.services()` full enumeration branch unconditionally `continue`s after on-the-spot contract parsing for modules without contract cache — the original intent was to skip modules that did not declare services, but it actually skips all unloaded modules; loaded modules are unaffected because their contract cache is written during loading.
**Affected Versions**: 2.9.0 - 2.10.1 (module RPC and service directory introduced with 2.9.0)
**Fixed Versions**: 2.10.2
**Fix Content**: Remove unconditional skipping, unify to "skip only if parsing result is empty"; for unloaded modules, parse `get_meta().services` on-the-spot (same口径 as `module.call()` whitelist), and modules that declare services are included in the directory as usual.
**Regression Tests**: tests/unit/test_unit_module_rpc.py::TestServicesDirectory::test_lazy_declared_module_in_full_directory

**Severity**: 🟡 Medium
**Type**: Loading System

### [BUG-048] Inbox query API loses message attribution (sender and event metadata)

**Issue**: All inbox query interfaces (`get()` / `get_by_trace()` / `event.history()`) return records with only `role/text/ts/event_id` — the `sender` column present in the storage layer is discarded by the query layer, making it impossible to distinguish messages from different members during group chat replay (AI mistakenly identifies member B as the previous conversation partner A); inbound records also do not archive event metadata at the moment of the event, so the nickname at the time of the event is not retrieved during post-event investigation.
**Cause**: The comment from 2.8.0 adding the `sender` column stated its use for "replaying message sources," but the Select and return construction did not carry it (implementation oversight); metadata archiving was never designed — `append()` has no meta channel, and the table structure has no corresponding column.
**Affected Versions**: 2.8.0 - 2.11.0 (sender column introduced with 2.8.0)
**Fixed Versions**: 2.11.1-dev.0
**Fix Content**: Add a `meta` column (whitelist contract: inbound nickname/self_id/sub_type/message_id, outbound sending context and module; old table automatically migrates, silently falls back to `{}` if backend does not support ALTER); `append()` adds a `meta` parameter to pass through memory buffer and batch write; `get` / `recent` / `get_by_trace` / `event.history` uniformly return `sender` + `meta` (JSON corruption falls back to `{}`).
**关联**: #467 (same batch #468 / #469 / #470)
**Regression Tests**: tests/unit/test_unit_transcript_attribution.py::TestSenderMetaReadback / TestMetaMigration

**Severity**: 🟡 Medium
**Type**: Inbox / Storage System

### [BUG-049] Inbound bot self-message echo recorded as user, polluting inbox attribution

**Issue**: When message echo is enabled on the platform/protocol side (OneBot v11 `report-self-message`, Telegram outgoing, etc.), the bot's own messages reported as message events are recorded as `role="user"` — the robot's self-message and real user input are indistinguishable, and downstream modules treat the robot's self-message as user input (responding based on what the "user" said), causing `role` statistics to be distorted.
**Cause**: The inbound automatic recording point (`Core/adapter.py`) records `role="user"` unconditionally for all `event_type == "message"`, without consuming the `self` field to determine bot echo — the subsequent bot self-detection logic is already consuming the same field (available at recording time, but recording logic misses it).
**Affected Versions**: 2.8.0 - 2.11.0 (inbox automatic recording introduced with 2.8.0)
**Fixed Versions**: 2.11.1-dev.0
**Fix Content**: Before recording, identify echo by `self.user_id == user_id`, and handle according to the new configuration `ErisPulse.transcript.self_echo` in three modes: `"bot"` (default) records `role="bot"` + `sender=self_id` + `meta.self_echo=true`; `"skip"` does not record; `"user"` retains the old behavior. For non-echo platforms (self missing or not equal), each field returns to its original state.
**关联**: #470 (dependent on #467's meta column to carry self_echo mark)
**Regression Tests**: tests/unit/test_unit_transcript_attribution.py::TestSelfEcho

**Severity**: 🟡 Medium
**Type**: Adapter / Inbox

### [BUG-050] Container execution of epsdk restart exits container directly

**Issue**: When the framework runs as the main process (PID 1) in a container (official image `CMD ["epsdk", "run"]` or direct script), after installing a component with `ep i <package>` and following the prompt to execute `epsdk restart`, the container exits directly and does not restart — the newly installed component does not take effect, and the service is interrupted.
**Cause**: The implementation of `epsdk restart` is "terminate the running instance + restart with the original parameters" — the restart is managed by the epsdk CLI process. In container scenarios, the target instance is PID 1 (the main process of the container), and SIGINT/SIGTERM causes the entire PID namespace to be destroyed, killing the CLI itself and the child process to be restarted, so the restart never occurs.
**Affected Versions**: 2.11.0 - 2.11.2 (runtime.json instance control introduced with 2.11.0; earlier versions had no restart command)
**Fixed Versions**: 2.12.0-dev.0
**Fix Content**: `epsdk restart` detects the status file `pid == 1` (characteristic of the container main process) and does not terminate and restart, but instead sends `SIGUSR1` to the framework process, which performs a component-level soft restart (the `sdk.restart()`: module and adapter hot reload pipeline, with the entry-point of the newly installed adapter immediately effective in the running new package); `sdk.run()` registers a `SIGUSR1` handler to carry this channel. The whole-process restart scenario is handed over to the container restart (e.g., `docker restart` / restart policy).
**Regression Tests**: tests/unit/test_unit_cli_runtime.py::TestRestartContainerHot

**Severity**: 🔴 Severe (container deployment restart causes service interruption)
**Type**: CLI / Deployment

### [BUG-051] Cross-account duplicate receipt (drop) mistakenly injures at-mentioned messages, multi-account deployment causes random message loss

**Issue**: After enabling `ErisPulse.framework.cross_account_policy = "drop"` in multi-account deployment, when a user mentions a specific account in a group, that account often does not receive the event (the event does not even appear in the framework event stream), sometimes working, sometimes not. Real tests show that out of 22 messages in the same group, only 3 reach the mentioned account, and the at-driven multi-account module randomly becomes deaf, with no error reported by downstream modules.
**Cause**: The content-level deduplication key for `_cross_receipt_check` is a quadruple (same platform + same session + same sender + same `alt_message` summary), which does not include account and mention dimensions. When the same group message is emitted by multiple connected accounts, the first arrival occupies the spot, and the later arrival is dropped at the distribution entrance according to drop — the target account is often the "later arrival," and the event is swallowed with no downstream awareness.
**Affected Versions**: 2.12.0 (cross_account_policy introduced with 2.12.0)
**Fixed Versions**: 2.12.1-dev.0
**Fix Content**: The mention target matching the receiving account itself (dual口径 of `self.user_id` / `self.account_id`) does not participate in cross-account association (exempted from mark/drop) — the mentioned account is guaranteed to receive its own event, and other account copies follow the deduplication (at-driven modules filter with `on_at_message` condition, naturally responding once). Also fixed: `cross_account_policy` configuration changes do not hot-reload (lazily cached with config.set / config.updated); `core.adapter.event_duplicated` translation key missing (trace outputs the key name as-is).
**Regression Tests**: tests/unit/test_unit_adapter.py::TestCrossAccountReceipt (test_drop_preserves_mentioned_account_copy and 5 other new test cases)

**Severity**: 🟢 Minor (drop is an explicitly configured non-default path, only affecting at-mentioned message distribution)
**Type**: Adapter

### [BUG-052] Storage concurrent first access deadlock freezes event loop, web site hangs and continues database is locked

**Issue**: After a specific window (cold start first concurrent / concurrent first access after connection failure auto-reconnection), the process enters a persistent fault: all coroutines on this event loop freeze — web (including 404 error pages) is unresponsive, timers stop; storage writes in other loops / threads each precisely wait for busy_timeout (default 5s) and report `Setting storage item xxx failed: database is locked` (all back-end flavors of kv / ORM / transcript are hit), continuing until process restart. If a frozen loop has an open transaction, its `BEGIN IMMEDIATE` never commits, holding the write lock indefinitely — this is the framework's largest source of `database is locked` across all scenarios.
**Cause**: `SQLStorageBase._get_loop_resource` has dual defects in concurrent connection handling: if ≥2 coroutines concurrently access for the first time, each creates a connection, and the loser awaits destruction of the extra connection within the class-level `threading.Lock` critical section; other coroutines executing synchronous blocking acquisition are directly frozen, and the destruction callback depends on this loop for scheduling — the lock holder waits for the loop, the loop is frozen by the lock, classic mutual deadlock.
**Affected Versions**: 2.10.0 (connection failure fast-fail refactoring introduced this concurrent connection structure) - 2.12.1-dev.1
**Fixed Versions**: 2.12.1-dev.1
**Fix Content**: Concurrent connection creation is changed to be serialized per event loop via `asyncio.Lock` (coroutines yield rather than freezing the loop; after obtaining the serial lock, the loser rechecks the resource table, and if matched, reuses — duplicate connection creation no longer occurs); critical section of the resource table only contains synchronous dictionary operations, and destruction is always executed outside the lock.
**Fix Date**: 2026/11/23
**Reproduction Steps**: Full framework topology reproduction (phases A1-A3/B) and independent WSL topology reproduction (locked at 5.01s precise throw) have been covered in the verification.
**Regression Tests**: tests/unit/test_unit_storage.py::TestConcurrentFirstAcquire (concurrent first acquire completes within 15s + exactly one resource per loop)

**Severity**: 🔴 Severe (entire loop freezes + write loss, kv/ORM/transcript all use base)
**Type**: Storage

### [BUG-053] Storage connection not closed when process exits hangs (aiosqlite 0.22 connection thread is no longer a daemon thread)

**Issue**: Processes that end without explicitly closing the storage (or calling `sdk.uninit()`) — standalone scripts, Ctrl+C interrupted after business code finishes, test processes — do not exit after the business code finishes, permanently stopping at the interpreter exit stage; reproduced on both Windows and Linux.
**Cause**: CPython exits by first executing `threading._shutdown()` (join all non-daemon threads), then executing `atexit` callbacks. Since aiosqlite 0.22, the connection worker thread no longer has `daemon=True`, and storage close hooks and inbox exit flush are registered in `atexit`: the connection thread waits for closing, closing waits for join to complete, mutual wait.
**Affected Versions**: All versions dependent on aiosqlite ≥ 0.22 (no upper limit for `aiosqlite>=0.20.0`, default SQLite backend always present)
**Fixed Versions**: 2.12.1-dev.1
**Fix Content**: The storage layer adds an exit hook sequence executed before thread recycling (registered via `threading._register_atexit`): exit flush for dependencies on storage (inbox buffer) → Synchronously stop all active connection worker threads (without event loop) → Stop the bridging loop. The bounded waiting semantics of the synchronous bridge are also closed: after timeout, write operations are not canceled (still completed in the background, with failure warnings after the fact), transaction termination is guaranteed, and transaction start timeout throws StorageOperationError — previously queued writes are canceled and discarded, and transaction termination cancellation leaves the connection and write lock unreleased.
**Fix Date**: 2026/11/25
**Regression Tests**: tests/unit/test_unit_storage.py::TestStorageExitHooks (hook order / single-step failure does not block / registration channel / SQLite connection not through event loop stops), ::TestSyncBridgeTimeoutSemantics (write not lost / failure traces left / start timeout error / termination guaranteed)

**Severity**: 🔴 Severe (default SQLite backend always present, process cannot exit normally)
**Type**: Storage

### [BUG-054] Zombie child processes left by in-process ecosystem components in long-running deployments continuously occupy process table

**Issue**: Long-running `epsdk run` instances (especially in Docker containers) continuously accumulate zombie child processes (`<defunct>`) under the process name — production instances running for 8 days accumulate 10 (python / git / grep / head), with additional uncollected persistent log pipe child processes hanging under the supervisor process name; the zombies themselves do not consume resources, but their continuous accumulation leaks the process table pid.
**Cause**: Ecosystem modules (panel package management, log viewing, etc.) spawn child processes directly within the framework process and do not recycle them themselves; after the child processes exit, they become zombies, and the `epsdk run` supervisor process only recycles the framework worker it launched, not the zombies left by other components within the process.
**Affected Versions**: Long-running deployments of all versions (supervision structure introduced since early versions)
**Fixed Versions**: 2.12.2
**Fix Content**: A new `CLI/utils/child_reaper.py` (`ChildZombieReaper` guardian thread) is added: `epsdk run` periodically scans `/proc` for its own zombie child processes and recycles them precisely by pid in two supervision loops; it skips framework workers currently in `wait()` to preserve the hard restart exit code contract; it does not use `waitpid(-1)`, and it does not interfere with `Popen.wait()` and asyncio subprocess monitors. The scan interval constant `CHILD_REAP_SCAN_INTERVAL_SECS`; empty operation in non-POSIX or no `/proc` environments.
**Fix Date**: 2026/12/02
**Regression Tests**: tests/unit/test_unit_child_reaper.py (recycling / skip_pid preserves exit code / empty scan / lifecycle)

**Severity**: 🟢 Minor (pid slowly accumulates in process table for long-running deployments, cleared by restarting the instance)
**Type**: CLI / Runtime

---

### [BUG-055] Shadow module loading phase without shadow mark: gray-scale period overwrites online same-name command, route mounted to real

**Issue**: After `shadow_start` starts a shadow, the commands registered in the shadow's `on_load` **overwrite** the commands of the online module (during the gray-scale period, the command has no response, and after `dismiss_shadow`, the online command disappears until reload); the shadow's registered HTTP routes are mounted to real and accessible from the outside; the shadow's own `module.register / load / init` life cycle events are broadcast to subscribers as usual — contrary to the documentation's "five isolation gates" promise of command分流 / route shielding / life cycle silence.
**Cause**: `ShadowManager.start` first executes `manager.load(owner)` (triggering the shadow's `on_load`, registering commands and routes), and only after loading is completed does `bind()` → `ownership.register_shadow(owner)`. The three gates all judge `is_shadow(owner)` at the **registration time**, at which point owner has not yet been marked as shadow, all fall to the real side. The single test fixture order is "mark first, then register," which happens to skip the real startup order.
**Affected Versions**: Shadow module since introduction to 2.12.x
**Fixed Versions**: 2.13.0
**Fix Content**: `ShadowManager.start` moves the shadow mark registration before loading (rollback if loading fails); `bind()` no longer re-registers. Also fixes two related issues: platform event method injection (`register_event_method` / `register_event_mixin`) does not take effect in shadow context (previously documented but not implemented); after turning in / giving up, the shadow instance follows the standard unload pipeline (`on_unload` + resource cleanup), no longer remaining in the loaded set.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_shadow.py::TestStartViaRealLoader; tests/e2e/scenarios/shadow_basic.py, shadow_routes.py, shadow_dismiss.py

**Severity**: 🟡 Medium (only occurs during active gray-scale: online same-name command fails, unturned code routes are externally accessible; recovers after dismissal or reload)
**Type**: Loading System / Event System / Routing

---

### [BUG-056] Uploading and gray-scale testing a whl with the same name as an installed package silently loads the old version, fake successful turn-in

**Issue**: When gray-scale testing a module installed via entry-points by uploading a whl with the same name (panel "upload whl and start shadow" common usage), the startup, diff, and turn-in all return success, but the shadow loads the **installed old version code** — the new code is never executed, the diff report shows old version behavior, and the online behavior remains unchanged after turn-in.
**Cause**: The shadow owner defaults to the source directory name (= package name), and the loader uses `sys.path` + `importlib.import_module(owner)` for the package directory; this key is already occupied in `sys.modules` by the online old version, directly returning the old module object. The existing unit test whl only contains an empty shell package with one assignment statement, not covering the path where the package has a module class and the same name as the installed package.
**Affected Versions**: `shadow_ingest_whl` from 2.12.0 to 2.12.x
**Fixed Versions**: 2.13.0
**Fix Content**: The shadow source package directory is changed to be loaded via `PluginFolderLoader._load_shadow_plugin` with a unique alias key (`SHADOW_MODULE_PREFIX + owner`) by explicitly constructing the package specification via `__init__.py`, so the package's submodules resolve to the shadow directory, and the `sys.modules` entries and `__path__` of the installed package are unaffected; when the source directory name is the same as the module being gray-scaled, the owner automatically falls back to `<module_name>_shadow` (explicitly passing the same-name owner is considered a call error and is rejected); `dismiss` purge cleanup is matched by the alias key.
**Legacy Boundary**: When the package uses **absolute imports** to reference its own package name (`from mypkg import x`), it still resolves to the installed old submodules, only relative imports resolve to the shadow directory — such modules' gray-scale only covers the part of the code reachable by relative imports (complete redirection requires package-level import hooks, not implemented).
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_shadow.py::TestStartViaRealLoader; tests/e2e/scenarios/shadow_whl_same_name.py

**Severity**: 🟡 Medium (gray-scale verification conclusion is distorted and there is no warning; online behavior is unaffected)
**Type**: Loading System

---

### [BUG-057] Any module unloading reports orphan owner(s) of transcript

**Issue**: Unloading any module in any project logs `ownership audit: 1 orphan owner(s) ... ['transcript']` — the framework's inbox flush task is treated as a resource leak, real leak alerts are drowned out by noise.
**Cause**: The flush task is started with the string owner `"transcript"`, but the orphan scan `orphans()` only considers "registered modules / adapters" as valid owners, and the framework's internal services' owners are not included.
**Affected Versions**: Orphan scan since introduction to 2.12.x
**Fixed Versions**: 2.13.0
**Fix Content**: A new constant `FRAMEWORK_OWNERS` (set of framework-owned owners, including `TRANSCRIPT_OWNER`) is added, and the orphan scan treats it as a valid owner; the flush task's ownership is changed to reference the same constant.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_owner_cleanup.py::TestOrphanScanFrameworkOwners

**Severity**: 🟢 Minor (false alarm, does not affect functionality)
**Type**: Runtime

---

### [BUG-058] Scope documentation's user-level identity configuration example silently fails

**Issue**: According to the example in `advanced/scope.md`, writing to `config.toml` to blacklist a user — `deny = ["u_bad", "spam_*"]` directly under the `[ErisPulse.scope.identity.users.<platform>]` section — does not take effect after startup, and there is no warning, the blacklisted user still triggers commands and handlers.
**Cause**: The implementation of identity binding resolution (`ScopeManager._is_identity_binding`) only recognizes the form of "user ID as table name + boolean value" (`[ErisPulse.scope.identity.users.<platform>."u_bad"]` / `deny = true`); for list values, it returns `None`. According to the example, the `allow` / `deny` keys are treated as user IDs, and the value is a list rather than a boolean, so the entire rule is skipped. The example in the identity dimension (lines 91-92 of `scope.md`) uses the correct form, making the documentation self-contradictory. The panel uses the runtime API `set_identity`, which produces the correct form and is unaffected.
**Affected Versions**: Since the introduction of this example in the documentation
**Fixed Versions**: 2.13.0
**Fix Content**: Correct the two examples in `scope.md` (the configuration file section and the identity dimension section's "exception allow" example) to be "identity ID as table name + boolean value"; the implementation side detects the form of identity dimension platform section directly having `allow` / `deny` keys in the configuration tree assembly and issues warnings with examples of the correct hierarchy. The parsing behavior remains unchanged: rules written in the wrong form still do not take effect.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_scope.py::TestIdentityBindingLayoutWarning; tests/e2e/scenarios/scope_rules.py (behavior baseline for correct form)

**Severity**: 🟡 Medium (access control configured according to the documentation does not take effect, and there is no warning; does not affect deployments not using this feature)
**Type**: Configuration System / Event System

---

### [BUG-059] `await sdk.init()` started projects not registered main event loop: bare tasks have no owner, background thread initiated tasks do not execute

**Issue**: When using `await sdk.init()` to manually control the startup process (embedded / self-managed lifecycle), there are two consequences:
1. Background tasks created by modules using `asyncio.create_task(...)` in `on_load` are not registered; after module unloading, the tasks continue to run and hold the unloaded module instance, causing cumulative accumulation with each hot reload;
2. In **threads without an event loop** (configuration monitoring thread callbacks, modules self-started `threading.Thread`, etc.), calling `spawn_background` puts the task into the pending queue but it **never executes**, no error, no warning, returns `None`, and the caller has no way to detect it.

When started with `sdk.run()`, both are normal; tasks created by `self.spawn()` in modules are not affected by the first point.
**Cause**: `sdk.run()` calls `runtime.tasks.register_main_loop(loop)` before initialization, while `sdk.init()` does not. This function is responsible for three things: registering the main event loop (for background threads to schedule coroutines back to the main loop; without registration, `spawn_background` can only queue waiting), installing the owner task factory (for bare `create_task` to provide a default owner), and flushing the pending queue.
**Affected Versions**: Since the introduction of the task factory to 2.13.0-dev
**Fixed Versions**: 2.13.0
**Fix Content**: `sdk.init()` entry aligns with `sdk.run()`: enters `init()` and immediately calls `register_main_loop` with the currently running event loop (idempotent, executed before initializers, tasks created during init are intercepted by the task factory).
**Fix Date**: 2026/12/07
**发现日期**: 2026/12/05
**Regression Tests**: tests/e2e/scenarios/ownership_init_entry.py; tests/unit/test_unit_sdk_callbacks.py::TestInitRegistersMainLoop

**Severity**: 🟡 Medium (background thread initiated tasks silently lost, caller unaware; only affects `sdk.init()` entry)
**Type**: Runtime

---

### [BUG-060] Synchronous lifecycle dispatch with `Depends.module` hooks does not execute

**Issue**: When a module registers a synchronous hook with `@sdk.lifecycle.on(...)` and declares `Depends.module(...)` dependency, the event triggered via synchronous chain (e.g., `config.updated` broadcast in configuration monitoring thread) **does not execute the hook at all**, leaving only an error log. The documentation states that dependency injection overrides lifecycle hooks but does not mention this limitation. Asynchronous chains (`lifecycle.emit`) and synchronous dependencies work normally.
**Cause**: `Depends.module` generates a dependency function that is always a coroutine function; the synchronous dispatch chain `call_with_depends_sync` only supports synchronous dependencies, and encountering a coroutine dependency throws a `TypeError`, which the dispatcher catches and skips the handler.
**Affected Versions**: Since the introduction of `Depends.module`
**Fixed Versions**: 2.13.0
**Fix Content**: On the synchronous dispatch chain, handlers that declare coroutine dependencies (regardless of whether they are synchronous or asynchronous themselves) are scheduled to the event loop for execution, with dependencies resolved after scheduling; exceptions thrown by the handler itself are still left as handler errors. The synchronous entry `sdk.module.disable()` calls `on_unload` inline, not supporting asynchronous dependencies.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_lifecycle.py::TestSyncDispatchWithAsyncDepends; tests/e2e/scenarios/di_depends.py

**Severity**: 🟢 Minor (rare combination; asynchronous chains and synchronous dependencies are unaffected)
**Type**: Event System

---

### [BUG-061] User code errors are incorrectly diagnosed as framework internal errors

**Issue**: The real cause of module loading failure is a user code issue (such as an abstract method `on_unload` not being implemented: `Can't instantiate abstract class Main ...`), but the framework's diagnostic message says "No user code frame found, possibly a framework internal error", leading users to the wrong troubleshooting direction.  
**Cause**: In `runtime/diagnostics.py`, `log_diagnostic` determines the error source based on whether there is a user code frame in the call stack; the `TypeError` thrown during instantiation (`__new__`) does not have a user module frame in the stack.  
**Affected Version**: Since the introduction of the diagnostic message  
**Fixed Version**: 2.13.0 (partial)  
**Fix**: The statement "No user code frame" no longer infers a framework internal error, instead it states that the exception was thrown at the component's class definition or base class call, and prompts checking the class definition and abstract method implementation; the exception type and message are still output as before (previously missing).  
**Fix Date**: 2026/12/06  
**Regression Test**: tests/unit/test_unit_diagnostics.py::TestFormatDiagnosticBlock  
**Open Issues**: When a lazy-loaded module fails to awaken via `module.call`, the diagnostic block outputs a wrapped exception `RuntimeError: Module X failed to load via manager.load()`, while the original exception (such as `TypeError` for unimplemented abstract method) appears only in the previous log line, not attached to the wrapped exception's `__cause__`.

**Severity**: 🟢 Minor (does not affect functionality, but misleads troubleshooting direction)  
**Type**: Loading System

---

### [BUG-062] PostgreSQL Backend: Entire Write Fails When Content Contains NUL Byte

**Issue**: When using the postgres backend, every message in the session inbox fails to be written, with logs continuously outputting `[Transcript] Message record failure: invalid byte sequence for encoding "UTF8": 0x00`. Message sending and receiving are unaffected, but all inbox data is lost. The same data works normally on sqlite / mysql.  
**Cause**: PostgreSQL's `text` / `varchar` does not accept NUL bytes (`0x00`), while the protocol side may pass through raw content containing NUL (e.g., binary fragments from certain platforms mixed into text fields). The pg backend passes parameters directly to asyncpg, and the server directly rejects the entire statement; sqlite and MySQL text types tolerate NUL, so this issue was not exposed for a long time.  
**Affected Version**: From the introduction of the postgres backend until 2.12.x  
**Fixed Version**: 2.13.0  
**Fix**: PostgreSQL's execution funnel (`_exec_query_on`) strips NUL bytes from strings before parameter binding, cleaning each parameter and `dml_multi` parameter row; non-string values (bytes / int / None) are passed as-is, and non-NUL strings are returned as the original object to avoid unnecessary allocation. Behavior for sqlite / MySQL remains unchanged.  
**Fix Date**: 2026/12/08  
**Regression Test**: tests/unit/test_unit_storage.py::TestStoragePluggable::test_pg_sanitize_params_strips_nul、test_pg_sanitize_params_list_of_lists

**Severity**: 🟡 Moderate (silent data loss, message sending and receiving unaffected; only postgres backend)  
**Type**: Storage

### [BUG-063] SendDSL Outbound Messages Do Not Enter Session Inbox (async def Method / Named Call / Private Chat Session Key)

**Issue**: Messages sent via `adapter.Send.To(...).Text(...)` do not appear in the session inbox, with the dashboard only showing inbound messages and no outbound; sending rules (retry / rate limit) mounted on `async def` form sending methods also do not take effect. Inbound messages in the same session are recorded normally.  
**Cause**: Three overlapping issues — ① The send wrapper only hooks methods returning `asyncio.Task`, `async def` methods return coroutines and return early before the hook is attached; ② Message preview only takes the first positional argument, named calls (`Text(text=...)`) result in an empty preview string, causing the inbox to discard entries with empty previews; ③ Outbound session keys are constructed using the sender's type (private chat as `user`), which differs from the inbound `private` key, so even if recorded, they land in another session.
**Affected Version**: Since 2.10.0  
**Fixed Version**: 2.13.0  
**Fix**: The send wrapper wraps coroutines into a Task within a delegation marker (method body execution maintains the marker, internal Text → Raw_ob12 delegation does not trigger hooks repeatedly, hooks and sending rule paths are unified); preview falls back to the first string-type keyword argument; outbound session keys are normalized to the receiver's type via `convert_to_receive_type`.  
**Fix Date**: 2026/12/09  
**Regression Test**: tests/unit/test_unit_send_rules.py::TestRealAdapterPatternIntegration::test_async_def_send_method_fires_lifecycle_with_preview、tests/unit/test_unit_transcript.py::TestOutboundHook::test_ctx_key_normalizes_send_type

**Severity**: 🟡 Moderate (all outbound records are missing, sending and receiving functions are unaffected; Dashboard's call-side fallback automatically degrades to deduplication guard after framework fix)  
**Type**: Inbox

### [BUG-064] Bot-Level Scope and Identity Binding Based on Account Name, Dashboard Writes Deny by Bot User ID Are Bypassed

**Issue**: After configuring bot-level module binding or identity deny in the dashboard for a specific bot, the configuration does not take effect: the bot's messages are still distributed, and modules still respond. The same configuration works normally on single-account adapters (only `self.user_id` is filled), but is bypassed on multi-account adapters (`self.user_id` and `self.account_id` coexist).  
**Cause**: There is a mismatch between the write path and runtime decision criteria — the dashboard writes `scope.bots` / `scope.identity.bots` binding keys based on the bot's user ID (`self.user_id`), but inbound distribution extracts the bot identifier from the event using `account_id` priority (`self.account_id` as the account name, e.g., `main`), so the bot-level binding key does not match, and the check degrades to "no binding" and allows; the same mismatch also affects command governance keys, session checkpoints, and interaction wait keys. Related defect: `ignore_self` compares messages using account names against the sender's platform user ID, which are always unequal, so the robot's own messages are not ignored and are repeatedly distributed.
**Affected Version**: Since 2.8.0 until 2.13.0  
**Fixed Version**: 2.13.0  
**Fix**: Inbound bot identity is unified to `self.user_id` priority, with `self.account_id` only used as a fallback when `user_id` is missing (`scope.bot_id_from_event` / new `event.get_self_bot_id()`), scope determination, identity admission, command governance keys, session checkpoints, interaction wait keys, and self-message ignore are all switched to this criterion; outbound account routing (`Using` / `Api` / `get_file` / `current_event_account`) maintains `account_id` priority, new `scope.account_id_from_event()` and `event.get_self_account_id()` align outbound criteria. Historical bot-level bindings written by account name are matched by user ID primary key, with warnings once per platform per account name to prompt migration if primary key is not matched, upgrades do not silently change existing blocking results.
**Fix Date**: 2026/12/13  
**Regression Test**: tests/unit/test_unit_scope_bot_identity.py (criterion three-state matrix, bot-level deny / module binding, ignore_self, governance keys and checkpoints, outbound routing lock)

**Severity**: 🔴 Critical (security: bot-level identity deny can be bypassed; related scope filtering fails)  
**Type**: Event System / Adapter

---

### [BUG-065] Scope Rules for Bot / Session / User ID Containing "." Fail to Take Effect (fail-open)

**Issue**: Scope rules for bot / session / user IDs containing "." (e.g., Matrix `@united_bot:millions.bridge18.qzz.io`, email-style IDs, etc.) do not take effect after being set: `set_module` / `set_identity` bindings are split into nested nodes in the configuration tree by ".", and the check directly looks up the full ID and cannot find the binding, falling back to `default_allow` and allowing — bot-level module isolation and identity deny can both be bypassed; persistent writes also fall into nested subtables.  
**Cause**: `ScopeManager._module_path` / `_identity_path` directly concatenate raw IDs with ".", `_split_path` unconditionally splits by ".", `set` / `delete` and persistent tree building all use the split results; full IDs and split keys are never equal, `is_allowed` / `is_identity_allowed` degrades to no binding and allows.  
**Affected Version**: 2.8.0 - 2.13.0.dev2  
**Fixed Version**: 2.13.0  
**Fix**: Dot-separated paths introduce quoted segments (`"..."` segments treat "." inside as non-separator, `\"` / `\\` inside segments are escaped); path construction automatically adds quotes for IDs with special characters, configuration tree and persistence store full IDs as single keys; `ConfigManager` key path parsing and leaf differential writes synchronize support for quoted segments (disk writes as quoted key single table). During loading, detect and flatten historical nested bindings (module dimension leaves contain `modules` / `blocked` / `merge`, identity dimension leaves contain `allow` / `deny`), write configuration back once and output WARN; runtime overlay (`persist=False`) replays normally after migration. The module name scenario with "." in `scope.actions` is not included in this fix.  
**Fix Date**: 2026/12/14  
**Regression Test**: tests/unit/test_unit_scope_dotted_ids.py (single key storage / checking / deletion / persistent reload / old configuration migration / quote escaping)

**Severity**: 🔴 Critical (security: scope and identity deny rules for IDs containing dots are completely ineffective)  
**Type**: Configuration System / Event System

---

### [BUG-066] Command ACL User Identifier Entries Are Compared as Literal Strings, Glob / `re:` Entries Quietly Do Not Take Effect

**Issue**: Following the documentation, writing glob or `re:`-formatted user entries in `event.overrides.acl.<command>` (e.g., `deny = ["onebot11:u_bad*"]`, `allow = ["re:^onebot11:u_vip\\d+$"]`) does not take effect: deny mode entries do not block users that should be denied (security bypass), and allow mode entries do not match, causing whitelisted users to be rejected.  
**Cause**: `_AclNamespace.is_allowed` compares `f"{platform}:{user_id}"` with the allow/deny list using a literal `in` comparison, without integrating the unified matcher; the unified exact / glob / `re:` syntax documented for module names is implemented via `Core/text_match.py`, but the user identifier side has always been literal comparison.  
**Affected Version**: Since 2.8.0 until 2.13.0  
**Fixed Version**: 2.13.0  
**Fix**: `is_allowed` is changed to be compiled via `Core/text_match.compile_entry_list`: entries with `*` / `?` / `[` or `re:` prefix are matched using glob / regular expression (same as command name ACL, case-insensitive), pure literal entries remain exact string comparison; deny priority and `acl_default_allow` judgment order remain unchanged.  
**Fix Date**: 2026/12/14  
**Regression Test**: tests/unit/test_unit_command_acl.py::TestCommandACL (glob / re: user entries, literal special characters not patternized, deny mode priority, distribution chain)

**Severity**: 🔴 Critical (security: deny mode entries failing to block should-be-rejected users; allow whitelist failing)  
**Type**: Event System

---

### [BUG-068] Configuration Dot-Separated Paths Are Unconditionally Split by ".", Configurations with Dot Account Names / Platform Names / Module Names Are Split into Nested Tables

**Issue**: When account names, platform names, or module names contain `.` (e.g., `a.b`), configuration reading and writing are mismatched: accounts written by the adapter cannot be found under `accounts` (account silently disappears, account list missing items); `ErisPulse.modules.status.<name>` / `ErisPulse.adapters.status.<name>` and registered names are mismatched, causing enable status determination to fail; `ErisPulse.master.users.<platform>` platform owner keys are written as nested tables instead of single keys.  
**Cause**: `ConfigManager`'s path parsing (get / set / delete / traversal / disk delete) unconditionally splits keys by `.` without considering the semantics of quoted keys in the lossless TOML engine — the read side consumes `"a.b"` as a single key, while the write side expands `accounts.a.b` into a sub-table `accounts > a > b`.  
**Affected Version**: 2.0.0 - 2.13.0  
**Fixed Version**: 2.13.0  
**Fix**: Path parsing is unified to quote-aware splitting (double-quoted segments are treated as single segments, `\"` / `\` are unescaped, invalid quote forms fall back to traditional dot-separated), dirty queue keys are uniformly standardized, set / get / delete / full snapshot / template section headers and field comment positioning use the same semantics; a new public path construction `quote_config_path` is added, adapter account read/write, platform / module enable status keys, `update_erispulse_config` leaf differential paths, and CLI status writing switch to this construction. TOML disk writing maintains quoted keys (`[X.accounts."a.b"]`), existing bare key paths are not migrated.  
**Fix Date**: 2026/12/14  
**Regression Test**: tests/unit/test_unit_config_quoted_paths.py (single key round-trip / enumeration / deletion / escaping / delayed queue / status keys / master platform keys / adapter account CRUD, regular bare key paths do not regress)

**Severity**: 🔴 Critical (configuration written to wrong location, accounts silently disappear)  
**Type**: Configuration System / Adapter