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
| 🔴 Critical | 19 |
| 🟡 Medium | 32 |
| 🟢 Low | 8 |
| **Total** | **59** |

| Type | Count |
|------|-------|
| Event System | 13 |
| Configuration System | 13 |
| Adapters | 9 |
| Loading System | 7 |
| CLI | 5 |
| Storage | 5 |
| Runtime | 4 |
| Routing | 2 |
| Client | 1 |

> Note: A single bug may belong to multiple types; the above table counts each bug according to its first assigned type. The statistics cover all entries (including legacy entries).  
> Note: Bug IDs BUG-028 / BUG-031 are missing (abandoned during registration, and not reused to maintain stability of existing IDs).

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

### [BUG-034] Scope persist=False runtime binding silently overwritten by any subsequent config write

**Problem**: `scope.set_module(..., persist=False)` and other runtime writes only modify memory `self._data`; however, the scope subscribes to `config.set` / `config.updated` events, and any code writing configuration (e.g., a module loading its default configuration) triggers the scope to rebuild the configuration tree from the configuration file, silently discarding all previous runtime bindings (reverting to default allow), with no log warning. Scenarios depending on runtime bindings (e.g., Dashboard "runtime-only" switches, module runtime dynamic disable) behave as if they were rolled back after unrelated module configuration writes.

**Cause**: Root cause chain: `scope.set/delete(persist=False)` only writes to memory (`Core/scope.py`) → Any `setConfig` triggers `config.set` event → `_on_config_updated` unconditionally `_load_config()` → `_apply_tree()` replaces `self._data = {...}` as a whole → Runtime bindings not in the configuration file are discarded.

**Affected Versions**: 2.8.0-dev.1 - 2.8.0-dev.2  
**Fixed Version**: 2.8.0-dev.2  
**Fix Content**: Introduce a runtime override layer `_runtime_overrides` (including sentinel for deletion): `persist=False` writes/deletes are recorded in the override layer, and `_apply_tree()` rebuilds the persistent layer and replays in write order, keeping runtime rules effective after any configuration write; `persist=True` writes/deletes clear corresponding override records (user persistence semantics take precedence); `config.set` is filtered by event key, `config.updated` compares new and old scope nodes, only rebuilding if scope actually changes (including avoiding LRU cache invalidation by unrelated writes); add `unregister_by_owner()` for cleanup when modules are unloaded. `Core.Event.overrides` has a similar issue with persist=False runtime overrides, which is fixed with the override layer architecture.  
**Fix Date**: 2026/09/09  

**Reproduction Steps**: ① `scope.set_module("testplat", blocked=["TestB"], persist=False)` → returns False; ② Any module executes `config.setConfig("HelpModule", {...})` → triggers scope rebuild; ③ `scope.is_allowed("testplat", None, "TestB")` returns True (expected to remain False).  
**关联**: Issue #432  
**Regression Tests**: `tests/unit/test_unit_scope.py::TestRuntimeOverrideSurvival` (survival of unrelated writes, replay after tree rebuild, deletion sentinel, persistent clear, precise invalidation, owner cleanup)

**Severity**: 🟡 Medium  
**Type**: Configuration System / Runtime

---

### [BUG-035] Configuration panel select options and dict fields render as [object Object]

**Problem**: In the WebUI configuration panel, select field options display as `[object Object]` (e.g., dynamically generated color style options); dict fields (e.g., `stalker_mode`, `knowledge_base` and other nested configuration sections) that are not declared with a control type display as `[object Object]` in text boxes, making them impossible to view or edit.

**Cause**: Two independent defects: ① The framework i18n resolver `_resolve_i18n_text` only restores dictionaries with an `i18n` key; when option labels are plain `default`-only dictionaries (dynamic text without an `i18n` key), they are passed through as is, and the frontend `esc(label)` string coercion results in `[object Object]`; ② Dashboard rendering branches only process arrays as JSON textarea, and dict values fall into the plain text input branch and are coerced by `String()`. Additionally, if a module declares `_schema_meta` as a regular dataclass field (missing `ClassVar` annotation), it enters the schema as a configuration field, exacerbating confusion.

**Affected Versions**: 2.7.0 - 2.8.0-dev.2  
**Fixed Version**: 2.8.0-dev.2  
**Fix Content**: ① `_resolve_i18n_text` supports dictionaries with only a `default` key; ② The framework schema/template/default value/fill/validation five places uniformly exclude fields with leading underscores (harmless for misdeclared fields); ③ Dashboard select option label objects fall back to parsing (`default` priority), and dict/table fields are rendered as JSON textarea (save path follows `tp=object` JSON.parse back-write, complete roundtrip).  
**Fix Date**: 2026/09/09  

**Regression Tests**: `tests/unit/test_unit_config.py::TestResolveI18nDefaultOnlyDict`, `TestSchemaUnderscoreFieldExclusion`

**Severity**: 🟡 Medium  
**Type**: Configuration System

---

### [BUG-036] Configuration write failures when multiple instances share the same configuration directory (ENOENT)

**Problem**: In Docker deployment scenarios (multiple containers mounting the same host configuration directory), logs occasionally show two consecutive lines of `Failed to write configuration file ... [Errno 2] No such file or directory: '...config.toml.tmp' -> '...config.toml'`. This configuration write is discarded (the old configuration is fully retained, no configuration loss is observed), but the alerts repeatedly interfere with troubleshooting, and the pending configuration items must wait for the next write to be written to disk.

**Cause**: Root cause chain: `_flush_config` / `setConfigTemplate` uses a **fixed-name** temporary file `config.toml.tmp` to carry new content, `write()` does not `fsync` before `rename()`. When two ErisPulse instances share the same configuration directory, instance B's `open("w")` may **truncate** the temporary file that instance A is writing to → When A renames, the target file has been taken by B or its content truncated, resulting in ENOENT (i.e., the two error lines in the user's log). In reported cases, only write failure alerts are displayed (the old configuration is retained); if the timing is more extreme, `rename` may output an empty/half-written `config.toml` (a potential risk, not yet observed in real environments). In single-instance scenarios, ext4's delayed allocation also has a "rename metadata before data block is written" crash window (SIGKILL / power loss). `_file_lock` is an in-process `threading.RLock`, which has no constraint on cross-process/cross-container writes.

**Affected Versions**: 2.2.0-dev.0 - 2.8.0

**Fixed Version**: 2.8.1

**Fix Content**: Configuration writes are uniformly converged to `_atomic_write_text()`: generate a unique temporary file for the same directory using `mkstemp` (eliminate fixed-name competition, multiple instances degrade to last-writer-wins, no more ENOENT) → After writing, `flush + fsync` forces data to disk (eliminate the "rename is effective, data is not written" window) → `os.replace` atomically replaces the target (atomic on both POSIX and Windows, at any moment the disk has either complete old content or complete new content); additionally `fsync` the configuration directory on POSIX. The three write points `_flush_config`, `setConfigTemplate`, and root directory configuration migration all switch; the exception path cleanup logic is restructured with the unique temporary file name. Add **multi-instance detection**: at startup, an advisory lock (POSIX `flock` / Windows `msvcrt.locking`) exclusively holds the configuration directory lock file `.erispulse_config.lock`, and if it is occupied, an i18n warning is output (does not block startup), and the lock is automatically released by the OS when the process exits, with no ghost locks.

**Fix Date**: 2026/09/13

**Reproduction Steps**: ① Two containers mount the same host `config/` directory and run ErisPulse simultaneously; ② Trigger a configuration write (e.g., module registering default configuration) on either instance; ③ Observe the log showing ENOENT write failure alerts, and this write is discarded (the old configuration is retained).

**关联**: User report (1Panel container ×2)

**Regression Tests**: `tests/unit/test_unit_config_atomic_write.py` (complete content write / no temporary file residue / write failure preserves original file / double instance concurrent write file always legal / lock file creation / multi-instance warning / migration atomic write)

**Severity**: 🟢 Minor

**Type**: Configuration System

---

### [BUG-037] Commands with space-separated names registered as subcommands are never triggered

**Problem**: After registering a subcommand with a multi-token command name separated by spaces (e.g., `@command("admin add")`), the command can be registered normally and appears in the help list, but when the user sends `/admin add`, the bot never responds—the input is matched as `admin` + parameter `["add"]` by the parent token command; if the parent token is also unregistered, there is no response at all. Only when using dot notation (e.g., `admin.reload`, which is a single token) can this be avoided.

**Cause**: Root cause chain: `CommandHandler.__call__` stores any command name (including space-separated forms) into the flattened `self.commands` dictionary → During distribution, `_try_execute_command` only matches the first message token (`cmd_name = parts[0]`) → Multi-token command names as dictionary keys are never found. The registration and matching phases have inconsistent assumptions about the command name space, and there is no registration-time warning (silent failure).

**Affected Versions**: Since the introduction of the command system - 2.8.0

**Fixed Version**: 2.8.1

**Fix Content**: The matching layer is changed to **longest prefix matching**: from the longest candidate (`" ".join(parts[:n])`, n capped by the maximum number of tokens in registered command names/aliases `_max_name_tokens`) down to lower levels, attempting to match, and executing with the remaining tokens as parameters, downstream scope/ACL/overriding/master/permission chains naturally act on the full command name. Accompanying semantics: when parent and child commands coexist, unregistered subcommands fall back to the parent command (unchanged historical behavior); when a subcommand is not declared with `permission`, it inherits the permission of the nearest ancestor command that declared it (protecting the parent command protects all its subcommands); when only single-token commands are registered, the first match is hit, and the distribution overhead is consistent with the original. `unregister` / `unregister_by_owner` / full cleanup also maintain the token count cache.

**Fix Date**: 2026/09/13

**Reproduction Steps**: ① Register within a module `@command("admin add")`; ② Send `/admin add x`; ③ Before the fix, there is no response (or it is caught by the simultaneously registered `/admin` as a parameter), after the fix `admin add` triggers and `get_command_args()` is `["x"]`.

**Regression Tests**: `tests/unit/test_unit_command_subcommand.py` (longest prefix matching / only subcommand triggers / three-level nesting / case sensitivity in two modes / single and multi-token alias / event payload full name / lifecycle hook full name / permission inheritance six cases / ACL glob full name / master / unregistration fallback and cache recalculation)

**Severity**: 🟡 Medium

**Type**: Event System

---

### [BUG-038] Runtime bindings with persist=False are written to disk along with persistent writes, resurrecting after module unload

**Problem**: Runtime bindings written with `scope.set(path, value, persist=False)` (documented as not writing to disk, invalidating after process restart, and clearing after module unload) are written to the user's `config.toml` along with any unrelated `persist=True` write (default, e.g., module `set_module` / WebUI saving configuration); after the module unloads and unregisters the runtime binding, the binding is "resurrected" from disk and continues to be effective upon the next configuration reload, and persists after process restart—contrary to the "runtime binding not writing to disk" semantic contract, and extremely difficult to diagnose.

**Cause**: Root cause chain: `ScopeManager.set()` first writes the value to the memory configuration tree `_data` (runtime bindings are also directly written to `_data`) → The persistent branch takes a deep copy snapshot of the entire `_data` and submits it to `update_erispulse_config` for differential writing → The snapshot includes values from the `persist=False` bindings. `delete(persist=True)` is the same source: it gives the live reference (parent node) of `_data` to the delayed write dirty queue, and during the delayed flush period, runtime modifications to sibling keys of this node are written to disk together, and the live reference is in the dirty queue, creating a cross-write contamination window.

**Affected Versions**: 2.8.0-dev.2 - 2.9.0-dev.0

**Fixed Version**: 2.9.0-dev.2

**Fix Content**: Introduce a persistent baseline `_persisted_tree` (the configuration tree is refreshed with the disk-loaded and validated tree as a mirror of disk truth): `set(persist=True)` only applies this change to the baseline and submits it for differential writing, never including runtime bindings in persistent content; "write and read immediately" is restored using a memory final state snapshot directly, avoiding contamination of the baseline through `_apply_tree`. `delete(persist=True)` is the same口径: apply the deletion to the baseline and give the deep copy of the baseline subtree to the persistent layer; `set_action` overall replaces semantics by first deleting according to the same口径 and then writing, old rule keys do not remain in persistent content.

**Fix Date**: 2026/09/27

**Reproduction Steps**: ① Module executes `scope.set("bots.p.debug_mode", {"blocked": ["X"]}, persist=False)`; ② Trigger any persistent write (e.g., another module calls `set_module`); ③ Open `config/config.toml`, and `debug_mode` is written (before the fix); ④ After unloading the module (runtime binding is unregistered), trigger configuration reload, and `scope.get("bots.p.debug_mode")` still returns the bound value.

**Regression Tests**: `tests/unit/test_unit_scope.py::TestPersistBaseline` (runtime bindings do not write to disk with unrelated persistent writes / do not resurrect after unload and configuration reload / delete submits baseline subtree without runtime sibling keys / set_action replacement leaves no residual keys / cache_size configuration takes effect)

**Severity**: 🔴 Severe

**Type**: Configuration System

---

### [BUG-039] Inconsistent read-write behavior when whole-section write and dot-write coexist (dot-write lost)

**Problem**: During the delayed flush window, when whole-section write (`setConfig("Mod", {...})`, such as `BaseModule.cfg` writing back) and dot-write (`setConfig("Mod.key", v)`, such as configuration hot update / test tool overwrite) coexist, there are two variants: Variant A (read path) — `getConfig("Mod")` whole-section read returns the old whole-section pending write snapshot, cannot see the later dot-write (dot-read path is normal); Variant B (write path, more serious) — dot-write before, whole-section write after (test tool injects overwrite → module `self.cfg = ...` writing back is a common timing) → flush applies dirty keys in insertion order, whole-section write completely replaces the section, **dot-write is permanently lost on disk**. Production environment "configuration hot update + module runtime write back" combination can trigger, unrelated to test environment (ErisPulse-DailyCard test feedback exposed).

**Cause**: `getConfig` first segment (exact hit `_dirty_keys`) returns `return self._dirty_keys[key]` early, completely bypassing the fourth segment `_dirty_overlay` descendant overlay; `_flush_config` applies dirty keys in insertion order, whole-section write happens after dot-write, so dot values are replaced. Also: the first segment returns dirty queue **original object reference**, caller's in-place modification of returned dict directly modifies pending write state.

**Affected Versions**: 2.6.0 - 2.9.0-dev.2

**Fixed Version**: 2.9.0-dev.2

**Fix Content**: Dirty window unified to **specificity-first semantics** — dot-write (more specific) takes precedence over whole-section write (wider), read path and flush path are the same口径: ① `getConfig` after exact hit pending write key still overlays `_dirty_overlay` descendant pending write values (non-dict values return overlay subtree, same口径 as ③+④ scalar edge cases); ② `_flush_config` dirty keys are applied in path depth order (whole-section/ancestor first, dot/ descendant later, stable sort maintains insertion order for same depth writes). Cost: within the same dirty window (about 5 seconds), whole-section write back cannot overwrite pending dot-write — after the read path is fixed, read-modify-write naturally carries dot values, the actual impact surface is extremely small. ③ Involved pending write value `getConfig` returns (exact hit / ancestor subtree / overlay merge) are changed to `copy.deepcopy` isolation copy, no longer leaking dirty queue internal reference; the no-dirty fast path and pure cache read behavior remain unchanged.

**Fix Date**: 2026/09/28

**Reproduction Steps**: ① `setConfig("FB.y", 1)`; ② `setConfig("FB", {"z": 2})`; ③ `force_save()` — before the fix, the disk only has `[FB] z = 2` (y lost), after the fix `{"y": 1, "z": 2}`; Variant A: after steps ①②, without flushing, `getConfig("FB")` — before the fix does not contain `y`, after the fix is visible.

**Regression Tests**: `tests/unit/test_unit_config.py::TestSectionAndDottedDirtyConsistency` (Variant A two insertion orders / Variant B flush and order independence / three-level mixed survival / isolation copy / ancestor subtree isolation)

**Severity**: 🟡 Medium

**Type**: Configuration System

### [BUG-040] Silent loss of command tail parameters in segmented platform messages

**Problem**: When the platform segments a message into multiple text segments (e.g., `/kick` with a mention segment in between, or input method segmentation), the command dispatcher only takes the first text segment for matching — `/艾特 @xxx 123` is parsed as `艾特` with no parameters, and commands declared with `args=` directly report "missing parameters", with no trace left.
**Cause**: In `command.py`, the text extraction loop takes the first `type=="text"` segment and `break`s, discarding the remaining segments (including all non-text segments).
**Affected Versions**: 2.6.0 (command distribution introduced) - 2.10.0
**Fixed Version**: 2.10.1-dev.0
**Fix Content**: Command text is changed to collect all text segments in order and concatenate them with spaces; mention/image layers no longer cause the entire command to fail to parse; also complete tolerance for malformed segments (`message` is None/string/non-dict segment no longer crashes the dispatcher).
**Regression Tests**: tests/unit/test_unit_command_multiseg.py

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-041] Repeated replies and permission function side effects when denied commands are rerun via alt_message

**Problem**: When the adapter's `alt_message` differs from the message segment text (e.g., alt contains @text prefix), if a command is denied by scope/ACL/master/permission, the dispatcher reruns the entire chain using alt_message — the user receives two "insufficient permissions" replies, and custom permission functions (often with database/query/counter side effects) are called twice.
**Cause**: The deny path `return False` and "no command matched" share the same return value, so the dispatcher assumes alt fallback is possible; however, the event was already claimed before, and rerunning only executes the reply and permission check again.
**Affected Versions**: 2.9.0 (governance/permission chain formed) - 2.10.0
**Fixed Version**: 2.10.1-dev.0
**Fix Content**: Text processing is changed to a three-state contract (unmatched/consumed/rejected) — after a registered command is matched (regardless of denial), alt fallback is not used; only when no command is matched is alt fallback retained.
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_denied_command_not_rerun_via_alt

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-042] wait_reply registered inside command handler is immediately consumed by the same trigger message

**Problem**: When `wait_reply` / registering interaction waiting is called inside the command execution body, the waiting is immediately consumed by the same command message — the first interaction flow question is skipped, and the "user reply" is actually the command text itself (wrong answer/data pollution).
**Cause**: `_handle_message` calls `interaction.resolve` once at the beginning and once at the end, and the second resolve at the end matches the waiting registered during execution; cmdpass closing with missing alt scenario is judged as empty string and released directly, exacerbating the problem.
**Affected Versions**: 2.8.0 (interaction session system introduced) - 2.10.0
**Fixed Version**: 2.10.1-dev.0
**Fix Content**: The distribution chain is converged to a single `interaction.resolve` (at the method beginning), and the second call at the end is removed; waiting is unified to be consumed by the next message.
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_wait_reply_not_consumed_by_command_trigger

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-043] Multiple wait paths for the same key in select() silently cancel the earlier one

**Problem**: When `event.select()` multiple expectations derive the same session key (same user different pattern, multiple session expectations, etc.), the later registered path cancels the earlier path with "conflict", and select directly throws `InteractionCancelled` instead of the documented timeout return `(None, None)`.
**Cause**: Each path independently calls `interaction.register`, and its mutual exclusion semantics send `REASON_CONFLICT` to cancel the old waiting for the same key; the comment claims "multiple paths for the same user are independent and do not conflict" is incorrect — the replica only changes `user_id`, but multiple paths for the same user have exactly the same key.
**Affected Versions**: 2.9.0 (select introduced) - 2.10.0
**Fixed Version**: 2.10.1-dev.0
**Fix Content**: select is changed to aggregate waiting — all expectations are merged into a single entry with a custom matcher (register by key set, share the same future), and any path match returns the corresponding index; multiple paths for the same key naturally coexist.
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_select_same_user_multi_branch

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-044] BaseConverter.at() produces OB11 legacy "at" segment, all framework mention detection does not recognize

**Problem**: When the adapter uses `BaseConverter.at()` to assemble inbound events, `must_at_bot` / `has_mention()` / `on_at_message` all fail — @bot commands silently fail in groups.
**Cause**: `at()` produces `{"type": "at"}` (OB11 form), while all framework mention detection and construction sides (MessageBuilder/send modifiers) are for OB12's `"mention"`, with dual tracks and no warnings.
**Affected Versions**: Not earlier than 2.5.0 - 2.10.0
**Fixed Version**: 2.10.1-dev.0
**Fix Content**: `at()` is changed to produce `{"type": "mention", "data": {"user_id": ...}}` (method name retained as alias, new `mention` alias added).
**Regression Tests**: tests/unit/test_unit_command_multiseg.py::test_converter_at_produces_mention

**Severity**: 🟡 Medium
**Type**: Adapter

### [BUG-045] Interaction primitives permanently timeout and command penetration fail when alt_message is missing

**Problem**: When the adapter fills only the message segment without `alt_message`, `confirm` / `choose` / `collect` wait forever for the user's plain text reply (e.g., "yes"); registered commands during the waiting period never execute; `Event.get_text()` returns an empty string causing scaffolding examples to silently fail.
**Cause**: All these paths directly take the `alt_message` string, with no message segment fallback — the framework's "alt_message is an optional field for adapters" contract means that only segment filling is a valid form.
**Affected Versions**: Versions since the introduction of interaction primitives - 2.10.0
**Fixed Version**: 2.10.1-dev.0
**Fix Content**: Unify to `alt_message` priority + text segment fallback `extract_text`口径 (five places for interaction primitives taking values/checking, cmdpass judgment, `Event.get_text()/get_message_text()`).
**Regression Tests**: tests/unit/test_unit_command_multiseg.py

**Severity**: 🟡 Medium
**Type**: Event System

### [BUG-046] Nested subtable headers drift to top level in declarative configuration templates

**Problem**: When declaring configuration with nested dataclass (ConfigClass containing dataclass fields), the first time the configuration template is generated, the subtable header `[Nested]` lands at the top level instead of inside the component section — the adapter reading `cfg.嵌套字段` gets no value; `config.full.example` also has the same misplacement.
**Cause**: The template generator renders relative table headers (e.g., `[Nested]`) for nested dataclass, but TOML table header semantics are absolute paths from the root; `setConfigTemplate` old implementation moves the parsed table objects into the component section, and `full.example` directly concatenates text, neither path anchors the relative table header to the component path.
**Affected Versions**: 2.10.0 - 2.10.1 (nested dataclass template rendering introduced with this version)
**Fixed Version**: 2.10.2
**Fix Content**: `setConfigTemplate` precisely re-anchors table headers (e.g., `[Nested]` → `[组件名.Nested]`) based on the template's parsed subtable path; `config.full.example` generation side changes to pass `_prefix` to directly produce absolute table headers.
**Regression Tests**: tests/unit/test_unit_config.py::TestTomlclassEngineMigration::test_template_write_idempotent_and_nested_anchored

**Severity**: 🟡 Medium
**Type**: Configuration System / Adapter

---

### [BUG-047] Full enumeration of service directory skips lazy-loaded modules

**Problem**: `sdk.module.services()` full enumeration skips un-instantiated (lazy-loaded) modules — even if the module declares `meta.services`, it does not appear in the directory; single-module precise query `services("Name")` and topology `get_topology()` are unaffected.
**Cause**: `ModuleManager.services()` full enumeration branch skips modules without a contract cache unconditionally after parsing the contract on the spot — the intention was to skip modules that did not declare services, but the actual result is skipping all unloaded modules; loaded modules are unaffected because they write the contract cache on load.
**Affected Versions**: 2.9.0 - 2.10.1 (module RPC and service directory introduced with 2.9.0)
**Fixed Version**: 2.10.2
**Fix Content**: Remove the unconditional skip, and let "empty parse result skips" decide; for unloaded modules, parse `get_meta().services` on the spot (same口径 as `module.call()` whitelist), and modules that declare services are included in the directory as usual.
**Regression Tests**: tests/unit/test_unit_module_rpc.py::TestServicesDirectory::test_lazy_declared_module_in_full_directory

**Severity**: 🟡 Medium
**Type**: Loading System

### [BUG-048] Message inbox query API loses message attribution (sender and event metadata)

**Problem**: All inbox query interfaces (`get()` / `get_by_trace()` / `event.history()`) return records with only `role/text/ts/event_id` — the `sender` column already stored in the storage layer is discarded by the query layer, making it impossible to distinguish messages from different members in group chat replays (AI mistakes member B for the previous conversation partner A); inbound records also do not archive event metadata at the time of the event, so the nickname at the time of the event is not available in post-event retrieval, only the "current nickname" is retrieved.
**Cause**: The comment when adding the `sender` column in 2.8.0 stated it is used for "replaying message source," but the Select and return construction did not carry it (implementation oversight); metadata archiving was never designed — `append()` has no meta channel, and the table structure has no corresponding column.
**Affected Versions**: 2.8.0 - 2.11.0 (sender column introduced with 2.8.0)
**Fixed Version**: 2.11.1-dev.0
**Fix Content**: Add a `meta` column (whitelist contract: inbound nickname/self_id/sub_type/message_id, outbound send context and module; old tables automatically migrate, silently falling back to `{}` if backend does not support ALTER); `append()` adds a `meta` parameter to traverse memory buffer and batch write; `get` / `recent` / `get_by_trace` / `event.history` uniformly return `sender` + `meta` (JSON corruption falls back to `{}`).
**关联**: #467 (same batch #468 / #469 / #470)
**Regression Tests**: tests/unit/test_unit_transcript_attribution.py::TestSenderMetaReadback / TestMetaMigration

**Severity**: 🟡 Medium
**Type**: Message Inbox / Storage System

### [BUG-049] Inbound bot self-message echo recorded as user, polluting inbox attribution

**Problem**: On platforms/protocol ends that enable message echo (OneBot v11 `report-self-message`, Telegram outgoing, etc.), when the bot sends a message to itself and it is reported as a message event, the inbox records it as `role="user"` — the bot's self-message and real user input are indistinguishable, and downstream modules treat the bot's self-message as user input (responding based on what the "user" said), distorting the role statistics.
**Cause**: The inbound automatic record point (`Core/adapter.py`) records `role="user"` unconditionally for all `event_type == "message"`, without consuming the `self` field to identify bot echo — while the subsequent bot self-detection logic is already consuming the same field (available at record time, but the record logic missed using it).
**Affected Versions**: 2.8.0 - 2.11.0 (inbox automatic record introduced with 2.8.0)
**Fixed Version**: 2.11.1-dev.0
**Fix Content**: Before recording, identify echo by `self.user_id == user_id`, and handle it according to the new configuration `ErisPulse.transcript.self_echo` three modes: `"bot"` (default) records `role="bot"` + `sender=self_id` + `meta.self_echo=true`; `"skip"` does not record; `"user"` keeps the old behavior. For non-echo platforms (self missing or not equal), each field returns to its original behavior.
**关联**: #470 (dependent on #467's meta column carrying the self_echo marker)
**Regression Tests**: tests/unit/test_unit_transcript_attribution.py::TestSelfEcho

**Severity**: 🟡 Medium
**Type**: Adapter / Message Inbox

### [BUG-050] Container execution of epsdk restart directly exits container

**Problem**: When the framework runs as the main process in a container (official image `CMD ["epsdk", "run"]` or direct startup script), after installing a component with `ep i <package>` and following the prompt to run `epsdk restart`, the container exits directly and does not restart — the newly installed component is not activated, and the service is interrupted.
**Cause**: The implementation of `epsdk restart` is to "terminate the running instance + restart with the original parameters" — the restart is managed by the epsdk CLI process. In container scenarios, the target instance is PID 1 (the main process of the container), and SIGINT/SIGTERM causes the entire PID namespace to be destroyed, killing the CLI itself and the child process to be restarted, so the restart never occurs.
**Affected Versions**: 2.11.0 - 2.11.2 (runtime.json instance control introduced with 2.11.0; earlier versions had no restart command)
**Fixed Version**: 2.12.0-dev.0
**Fix Content**: `epsdk restart` detects the status file `pid == 1` (characteristic of the main container process) and does not terminate and restart, instead sending `SIGUSR1` to the framework process, which completes the component-level soft restart (module and adapter hot reload pipeline, new adapter entry-point immediately takes effect in running new installations) within the process; `sdk.run()` registers a `SIGUSR1` handler to carry this channel. The whole process restart scenario is left to the container restart (e.g., `docker restart` / restart policy).
**Regression Tests**: tests/unit/test_unit_cli_runtime.py::TestRestartContainerHot

**Severity**: 🔴 Severe (container deployment restart causes service interruption)
**Type**: CLI / Deployment

### [BUG-051] Duplicate receipt (drop) of cross-account messages mistakenly injures at-mentioned messages, causing random message loss in multi-account deployment

**Problem**: After enabling `ErisPulse.framework.cross_account_policy = "drop"` in a multi-account deployment, when a user mentions a specific account in a group, that account often does not receive the event (the event does not even appear in the framework event stream), sometimes it does. Real testing shows that out of 22 messages in the same group, only 3 reach the mentioned account, and at-driven multi-account modules randomly become deaf, with no error reported by downstream modules.
**Cause**: The content-level deduplication key in `_cross_receipt_check` is a quadruple (same platform + same session + same sender + same `alt_message` summary), without account and mention dimensions. When the same group message is emitted by multiple account connections, the first arrival occupies the slot, and the later arrivals are dropped at the distribution entry — the target account is often the "later arrival," and the event is swallowed with no downstream notification.
**Affected Versions**: 2.12.0 (cross_account_policy introduced with 2.12.0)
**Fixed Version**: 2.12.1-dev.0
**Fix Content**: Mention target identity (self.user_id / self.account_id dual口径) is exempted from cross-account association (both mark/drop are exempt) — the mentioned account always receives its own event, and other account copies are deduplicated as usual (at-driven modules filter with `on_at_message` condition, naturally responding once). Also fixed: `cross_account_policy` configuration changes do not hot-reload (lazily cached with config.set / config.updated); `core.adapter.event_duplicated` translation key missing (trace outputs the key name exactly).
**Regression Tests**: tests/unit/test_unit_adapter.py::TestCrossAccountReceipt (test_drop_preserves_mentioned_account_copy and 5 other new test cases)

**Severity**: 🟢 Minor (drop is an explicitly enabled non-default path, only affecting at-mentioned message distribution)
**Type**: Adapter

### [BUG-052] Concurrent storage first access deadlocks freeze event loop, web site hangs and continuously database is locked

**Problem**: After a specific window (cold start first concurrency / after connection failure automatic reconnection first access), the process experiences persistent failure: all coroutines on this event loop freeze — web (including 404 and other error pages) is unresponsive, timers stop; storage writes on other loops / threads each wait precisely for busy_timeout (default 5s) and report `Setting storage item xxx failed: database is locked` (all kv / ORM / transcript backends hit), until the process restarts. If the freeze occurs while there is an open transaction on the loop, its `BEGIN IMMEDIATE` never commits, and the write lock is held indefinitely — this is the largest framework-held lock source for all scenarios of `database is locked`.
**Cause**: The connection competition handling in `SQLStorageBase._get_loop_resource` has two defects: when ≥2 coroutines concurrently access for the first time, each creates a connection, and the loser awaits destruction of the extra connection in the class-level `threading.Lock` critical section; other coroutines executing are **synchronously blocked** from acquiring the lock, directly freezing the event loop thread, and the destruction callback depends on the loop for scheduling — the lock holder waits for the loop, and the loop is frozen by the lock, classic mutual deadlock.
**Affected Versions**: 2.10.0 (connection failure fast fail refactoring introduced this connection competition structure) - 2.12.1-dev.1
**Fixed Version**: 2.12.1-dev.1
**Fix Content**: Connection competition is changed to be serialized via **per-event loop asyncio.Lock** (coroutines yield instead of freezing the loop; after obtaining the serialized lock, the loser rechecks the resource table and reuses if found — repeated connection attempts no longer produce); the resource table critical section only contains synchronous dictionary operations, and destruction is moved out of the lock.
**Fix Date**: 2026/11/23
**Reproduction Steps**: Full framework topology reproduction (staged A1-A3/B) and independent WSL topology reproduction (locked at 5.01s precisely throwing) have been covered in the fix verification.
**Regression Tests**: tests/unit/test_unit_storage.py::TestConcurrentFirstAcquire (concurrent first access completes within 15s + exactly one resource per loop)

**Severity**: 🔴 Severe (entire loop freezes + write loss, all kv/ORM/transcript shared base hit)
**Type**: Storage

### [BUG-053] Storage connection not closed before process exit hangs (aiosqlite 0.22 connection thread is no longer a daemon thread)

**Problem**: Processes that do not explicitly close storage (or call `sdk.uninit()`) and then end — independent scripts, Ctrl+C interrupted cleanup, test processes — do not exit after the business code finishes, permanently stopping at the interpreter exit stage; reproducible on both Windows and Linux.
**Cause**: CPython exits by executing `threading._shutdown()` (join all non-daemon threads), and then executes `atexit` callbacks. Since aiosqlite 0.22, connection worker threads no longer have `daemon=True`, and storage shutdown hooks and inbox exit flush are registered in `atexit`: the connection thread waits for shutdown, shutdown waits for join completion, mutual wait.
**Affected Versions**: All versions depending on aiosqlite ≥ 0.22 (no upper limit for `aiosqlite>=0.20.0`, default SQLite backend must hit)
**Fixed Version**: 2.12.1-dev.1
**Fix Content**: The storage layer adds an exit hook sequence before thread recycling (registered via `threading._register_atexit`): exit flush for dependencies on storage (inbox buffer) → Synchronously stop all live connection worker threads (not through the event loop) → Stop the bridging loop. The synchronous bridge's bounded wait semantics are also closed: after timeout, write operations are not canceled (still complete in the background, failure warning left), transaction termination must be reached, transaction start timeout throws StorageOperationError — previously queued writes are canceled and discarded, transaction termination canceled means the connection and write lock are never released.
**Fix Date**: 2026/11/25
**Regression Tests**: tests/unit/test_unit_storage.py::TestStorageExitHooks (hook order / single step failure does not block / registration channel / SQLite connection not through event loop stops), ::TestSyncBridgeTimeoutSemantics (write not lost / post-failure trace left / start timeout error / termination must reach)

**Severity**: 🔴 Severe (default SQLite backend must hit, process cannot exit normally)
**Type**: Storage

### [BUG-054] Zombie child processes left by long-running deployment components continuously occupy process table

**Problem**: Long-running `epsdk run` instances (especially in Docker containers) continuously accumulate zombie child processes (`<defunct>`) under the process name — production instances running for 8 days accumulate 10 (python / git / grep / head), and there are also persistent log pipe subprocesses hanging under the supervisor process name; the zombies themselves do not consume resources, but their continuous accumulation leaks the process table pid.
**Cause**: Ecosystem modules (panel package management, log viewing, etc.) spawn subprocesses directly within the framework process and do not clean up themselves; after subprocesses exit, they become zombies, and the `epsdk run` supervisor process only recovers worker processes it started, not the zombies left by other components in the process.
**Affected Versions**: Long-running deployment versions (supervision structure introduced since early versions)
**Fixed Version**: 2.12.2
**Fix Content**: Add `CLI/utils/child_reaper.py` (`ChildZombieReaper` guardian thread): `epsdk run` periodically scans `/proc` for its own zombie child processes in two supervision loops and recovers them precisely by pid; skips framework workers being `wait()`ed to preserve the hard restart exit code contract; does not use `waitpid(-1)`, so it does not interfere with `Popen.wait()` and asyncio subprocess monitors. Scan interval constant `CHILD_REAP_SCAN_INTERVAL_SECS`; empty operation in non-POSIX or no `/proc` environments.
**Fix Date**: 2026/12/02
**Regression Tests**: tests/unit/test_unit_child_reaper.py (reap / skip_pid preserve exit code / empty scan / lifecycle)

**Severity**: 🟢 Minor (pid accumulates slowly in the process table for long-running deployments, cleared by restarting the instance)
**Type**: CLI / Runtime

---

### [BUG-055] Shadow module loading phase without shadow mark: gray-scale period overwrites online same-name command, route mounted by true

**Problem**: After `shadow_start` starts a shadow, the commands registered in the shadow's `on_load` **overwrite the online module's commands** (during the gray-scale period, the command has no response, and `dismiss_shadow` causes the online command to disappear until reload); the shadow's registered HTTP routes are mounted by true and accessible from outside; the shadow's own `module.register / load / init` lifecycle events are broadcast to subscribers as usual — contrary to the documentation's "five isolation gates" promise of command分流 / route屏蔽 / lifecycle silent.
**Cause**: `ShadowManager.start` first executes `manager.load(owner)` (triggering the shadow's `on_load`, registering commands and routes), and only after loading does it `bind()` → The three gates are at the **registration time** checking `is_shadow(owner)`, at which point owner is not yet marked as shadow, all fall to the true side. The single test fixture order is "mark first then register," which happens to skip the real startup order.
**Affected Versions**: Shadow modules from introduction to 2.12.x
**Fixed Version**: 2.13.0
**Fix Content**: `ShadowManager.start` moves the shadow mark registration before loading (rollback on loading failure); `bind()` no longer re-registers. Also fix two related issues: platform event method injection (`register_event_method` / `register_event_mixin`) does not take effect in shadow context (previously documented but not implemented); after turning in / dismissing, shadow instances follow the standard unload pipeline (`on_unload` + resource cleanup), no longer lingering in the loaded collection.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_shadow.py::TestStartViaRealLoader; tests/e2e/scenarios/shadow_basic.py, shadow_routes.py, shadow_dismiss.py

**Severity**: 🟡 Medium (only occurs during active gray-scale: online same-name command ineffective, unturned code routes accessible externally; restored after dismissal or reload)
**Type**: Loading System / Event System / Routing

---

### [BUG-056] Gray-scale of uploading and installed package with same name silently loads old version, fake success in promotion

**Problem**: When gray-scale testing a module with a whl uploaded with the same name as an installed module (common use case in the panel "upload whl and start shadow"), the startup, diff, and promotion all return success, but the shadow loads the **old installed version** of the code — the new code is never executed, the diff report shows old behavior, and the online behavior remains unchanged after promotion.
**Cause**: The shadow owner defaults to the source directory name (i.e., package name), and the loader uses `sys.path` + `importlib.import_module(owner)` for the package directory; this key is already occupied in `sys.modules` by the old online version, so the old module object is directly returned. The existing unit test's whl only contains an empty shell package with a single assignment statement, not covering the path where "the package has a module class and is the same name as the installed package."
**Affected Versions**: `shadow_ingest_whl` from 2.12.0 to 2.12.x
**Fixed Version**: 2.13.0
**Fix Content**: The shadow source's package directory is changed to be imported via `PluginFolderLoader._load_shadow_plugin` with an alias key (`SHADOW_MODULE_PREFIX + owner`) by explicitly constructing the package specification via `__init__.py`, so the package's submodules parse to the shadow directory, and the `sys.modules` entry and `__path__` of the installed package are not affected; when the source directory name and the module to be gray-scaled are the same, the owner automatically reverts to `<module_name>_shadow` (explicitly passing the same name owner is considered a call error and rejected); `dismiss`'s purge cleaning is matched by the alias key.
**Leftover Boundary**: When the package uses **absolute import** to reference its own package name (`from mypkg import x`), the resolved is still the old installed sub-module, only relative imports resolve to the shadow directory — such modules' gray-scale only covers the part of the code reachable by relative imports (complete redirection requires package-level import hooks, not implemented).
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_shadow.py::TestStartViaRealLoader; tests/e2e/scenarios/shadow_whl_same_name.py

**Severity**: 🟡 Medium (gray-scale validation conclusion is distorted and there is no error; online behavior is unaffected)
**Type**: Loading System

---

### [BUG-057] Orphan owner audit after any module unload always reports transcript orphan

**Problem**: After any project unloads any module, the log always shows `ownership audit: 1 orphan owner(s) ... ['transcript']` — the framework's inbox flush task is treated as a resource leak, and real leak alerts are drowned out by noise.
**Cause**: The flush task starts with the string owner `"transcript"`, while the orphan scan `orphans()` only considers "registered modules / adapters" as valid owners, and framework internal services' owners are not included.
**Affected Versions**: Orphan scan since introduction to 2.12.x
**Fixed Version**: 2.13.0
**Fix Content**: Add constant `FRAMEWORK_OWNERS` (set of framework's own owners, including `TRANSCRIPT_OWNER`), and the orphan scan considers it a valid owner; the flush task's ownership is changed to reference the same constant.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_owner_cleanup.py::TestOrphanScanFrameworkOwners

**Severity**: 🟢 Minor (false alarm, does not affect functionality)
**Type**: Runtime

---

### [BUG-058] User-level identity configuration example in scope documentation silently fails

**Problem**: Following the example in `advanced/scope.md`, writing to `config.toml` to block a user — `[ErisPulse.scope.identity.users.<platform>]` section directly writing `deny = ["u_bad", "spam_*"]` — does not take effect after startup and there is no warning, and the blocked user still triggers commands and handlers.
**Cause**: The implementation of identity binding parsing (`ScopeManager._is_identity_binding`) only recognizes the form where the user ID is the table name + boolean value (`[ErisPulse.scope.identity.users.<platform>."u_bad"]` / `deny = true`); for list values, it returns `None`. Writing in the example form, `allow` / `deny` keys are treated as user IDs, values as lists rather than booleans, and the entire rule is skipped. The same example's session-level (scope.md:91-92) uses the correct form, making the documentation self-contradictory. The panel uses the runtime API `set_identity`, producing the correct form, and is unaffected.
**Affected Versions**: Since the introduction of this example in the documentation
**Fixed Version**: 2.13.0
**Fix Content**: Correct the two examples in `scope.md` (the configuration file section and the identity dimension section's "exception allow" example) to the form where the identity ID is the table name + boolean value; the implementation side detects the form of the identity dimension platform section directly having `allow` / `deny` keys in the configuration tree assembly and warns with an example of the correct hierarchy. The parsing behavior remains unchanged: rules with misplaced writing still do not take effect.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_scope.py::TestIdentityBindingLayoutWarning; tests/e2e/scenarios/scope_rules.py (behavior baseline for correct form)

**Severity**: 🟡 Medium (access control configured according to the documentation does not take effect, and there is no warning; does not affect deployments not using this feature)
**Type**: Configuration System / Event System

---

### [BUG-059] Projects started with `await sdk.init()` are not registered in the main event loop: bare tasks have no owner, background thread initiated tasks do not execute

**Problem**: When using `await sdk.init()` to manually control the startup process (embedded / self-managed lifecycle), there are two consequences:
1. Background tasks created with `asyncio.create_task(...)` in a module's `on_load` are not registered in the ownership table; after the module is unloaded, the tasks continue to run and hold the unloaded module instance, causing cumulative accumulation with each hot reload;
2. In **threads without an event loop** (configuration monitoring thread callbacks, modules self-started `threading.Thread`, etc.), calling `spawn_background` puts the task into the pending queue but **never executes it**, without errors or warnings, returning `None`, and the caller has no way to detect it.

When started with `sdk.run()`, both are normal; tasks created with `self.spawn()` in modules are not affected by the first issue.
**Cause**: `sdk.run()` registers the main loop (`runtime.tasks.register_main_loop(loop`) before initialization, but `sdk.init()` does not. This function is responsible for three things: registering the main event loop (for background threads to schedule coroutines back to the main loop; without registration, `spawn_background` can only queue and wait), installing the ownership task factory (for bare `create_task` to provide a default owner), and flushing the pending queue.
**Affected Versions**: Since the introduction of the task factory to 2.13.0-dev
**Fixed Version**: To be fixed
**Fix Content**: To be determined: `sdk.init()` should also register the main loop after successful initialization, or the documentation should explain the differences between the two entry points and the manual registration method.
**发现日期**: 2026/12/05
**Regression Tests**: tests/e2e/scenarios/ownership_init_entry.py

**Severity**: 🟡 Medium (background thread initiated tasks silently lost, caller unaware; only affects `sdk.init()` entry)
**Type**: Runtime

---

### [BUG-060] Hooks with `Depends.module` in synchronous lifecycle do not execute

**Problem**: When a module registers a synchronous hook with `@sdk.lifecycle.on(...)` and declares `Depends.module(...)`, the event triggered via the synchronous chain (`lifecycle.emit_sync`, such as `config.updated` broadcast in the configuration monitoring thread) **does not execute the hook**, leaving only an error log. The documentation states that dependency injection overrides lifecycle hooks but does not mention this limitation. Asynchronous chains (`lifecycle.emit`) and synchronous dependencies are normal.
**Cause**: `Depends.module` generates a dependency function that is always a coroutine function; the synchronous distribution chain `call_with_depends_sync` only supports synchronous dependencies, and encountering a coroutine dependency throws `TypeError`, which the distributor catches and skips the handler.
**Affected Versions**: Since the introduction of `Depends.module`
**Fixed Version**: 2.13.0
**Fix Content**: In the synchronous distribution chain, handlers that declare coroutine dependencies (regardless of whether they are themselves synchronous or asynchronous) are scheduled to the event loop for execution, with dependencies resolved after scheduling; exceptions thrown by the handler itself are still logged as handler errors. The synchronous entry `sdk.module.disable()` calls `on_unload` inline, not supporting asynchronous dependencies.
**Fix Date**: 2026/12/05
**Regression Tests**: tests/unit/test_unit_lifecycle.py::TestSyncDispatchWithAsyncDepends; tests/e2e/scenarios/di_depends.py

**Severity**: 🟢 Minor (rare combination; asynchronous chains and synchronous dependencies are unaffected)
**Type**: Event System

---

### [BUG-061] User code errors are incorrectly diagnosed as framework internal errors

**Issue**: The actual cause of module loading failure is a user code issue (e.g., an abstract method `on_unload` is not implemented in the module class: `Can't instantiate abstract class Main ...`), but the framework's diagnostic message says "No user code frame found, possibly a framework internal error," leading the user in the wrong troubleshooting direction.
**Cause**: In `runtime/diagnostics.py`, the `log_diagnostic` function determines the source of an error based on whether there is a user code frame in the call stack; the `TypeError` thrown during instantiation (`__new__`) does not have a user module frame in its stack.
**Affected Version**: Since the introduction of diagnostic messages
**Fixed Version**: 2.13.0 (partial)
**Fix Details**: The explanatory line for "no user code frame" no longer infers a framework internal error; instead, it states that the exception was thrown at the component's class definition or base class call and prompts the user to check class definitions and abstract method implementations; the exception type and message are still output as before (previously missing).
**Fix Date**: 2026/12/06
**Regression Test**: tests/unit/test_unit_diagnostics.py::TestFormatDiagnosticBlock
**Leftover**: When a lazy-loaded module fails to load after being awakened via `module.call`, the diagnostic block outputs a wrapped exception `RuntimeError: Module X failed to load via manager.load()`, while the original exception (e.g., an unimplemented abstract method `TypeError`) appears only in the previous log line and is not attached to the wrapped exception's `__cause__`.

**Severity**: 🟢 Minor (does not affect functionality, but misleads troubleshooting direction)
**Type**: Loading System