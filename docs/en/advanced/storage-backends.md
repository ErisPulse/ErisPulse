# Storage Backend

> [!TIP]
> **When to read this**: When switching between sqlite / mysql / postgres or custom storage backends. Skip if not needed, as it does not affect other features.

ErisPulse includes a built-in asynchronous native SQLite storage backend; MySQL / PostgreSQL are provided by separate official backend packages (from v2.13 onwards), which are automatically discovered via entry-points after installation. Each backend has **identical APIs, allowing seamless switching without code changes**:

| Backend | Driver | Installation | Features |
|------|------|------|------|
| SQLite (Default) | aiosqlite | Included out-of-the-box | Zero configuration, single-file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL` (compatible alias `pip install ErisPulse[mysql]`) | Suitable for existing MySQL infrastructure, shared across multiple instances |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres` (compatible alias `pip install ErisPulse[postgres]`) | Strong transaction support, JSONB ecosystem, high concurrency |

{!--< tips >!--}
1. Asynchronous is the native main interface (`aget/aset/atransaction/aExecute`), while synchronous APIs are compatibility layers
2. Framework's own configuration persistence, session inbox, and conversation checkpoints all use the same storage backend—switching the backend means overall migration
3. The MySQL backend package already includes `cryptography` dependency—required for MySQL 8's default `caching_sha2_password` authentication; missing this will cause connection pool initialization to fail
{!--< /tips >!--}

> [!IMPORTANT]
> `backend = "mysql"` / `"postgres"` requires installing the corresponding separate package. If not installed, the framework will explicitly report an error with installation instructions, and will not silently fall back to sqlite; the configuration value remains consistent with the built-in period. Users already using mysql / postgres can upgrade and simply install the package, with no configuration changes required. Old import paths `ErisPulse.Core.storage.mysql` / `ErisPulse.Core.storage.postgres` are retained as compatibility shims (re-exporting symbols from the separate package, raising ImportError with installation instructions if not installed).

## Backend Selection

Configure in `config/config.toml`:

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # Only for SQLite: use the built-in global database data/config.db
```

Environment variables are also supported for override (Docker / 12-factor):

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

Environment variable naming rule: configuration path in uppercase, dots replaced with underscores  
(`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`).

## Connection Parameters

Each backend's configuration items are declared by the backend's `ConfigClass`. Unspecified items in the configuration take their declared default values; the full commented configuration section for each backend can be found in the project's `config/config.full.example` (only sections for installed backends are generated). The MySQL / PostgreSQL sections only appear after installing the corresponding separate package.

### SQLite (`ErisPulse.storage.sqlite`)

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # Maximum write lock wait time (ms, PRAGMA busy_timeout)
```

| Configuration | Default | Description |
|--------|--------|------|
| `journal_mode` | `WAL` | Journal mode (case-insensitive). `WAL` supports concurrent read/write; `DELETE` / `TRUNCATE` / `PERSIST` are rollback journals, read/write are mutually exclusive; `MEMORY` / `OFF` may corrupt the database on process crash |
| `synchronous_mode` | `NORMAL` | Synchronous level (case-insensitive). `NORMAL` balances speed and safety; `FULL` / `EXTRA` write to disk on each commit, safer but slower; `OFF` is fastest, but may corrupt the database on power loss |
| `busy_timeout` | `5000` | Maximum write lock wait time (ms), increasing this extends the patience for write lock queuing |

All three are applied as PRAGMA when connecting: changes take effect for newly created connections, existing connections retain old values, and a restart reminder log is output during hot configuration updates.

### MySQL (`ErisPulse.storage.mysql`)

```toml
[ErisPulse.storage.mysql]
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10
```

### PostgreSQL (`ErisPulse.storage.postgres`)

```toml
[ErisPulse.storage.postgres]
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

> [!NOTE]
> After changing connection parameters, the framework must be restarted for changes to take effect (a restart reminder log is output during hot configuration updates).  
> The connection pool is created lazily per event loop; transient creation failures (network jitter / database restart window) automatically retry with exponential backoff.

## Connection Failure Behavior

The framework's startup and operation **do not depend on database reachability**—MySQL / PostgreSQL connection failures will not cause framework crashes or prevent startup:

1. Instant pool creation failures automatically retry with exponential backoff (default 3 retries)
2. After exhausting retries → a WARNING is logged (including reason and cooldown duration), the framework starts / continues running as usual, only storage operations are temporarily unavailable
3. During the cooldown period (default 30 seconds), subsequent storage operations **fail quickly** (do not block, do not slow down other features)
4. After cooldown, automatic reconnection is attempted—storage resumes as soon as the database recovers, no restart required

Log example: `mysql connection pool creation ultimately failed (retried 3 times), automatic reconnection in 30 seconds; during this period storage operations will fail quickly, other framework features are unaffected`

## Process Exit

For processes that end without calling `sdk.uninit()` (standalone scripts, termination after interruption), storage is automatically closed during interpreter shutdown: first completing storage-dependent exit flush (inbox buffer), then stopping all database connections, and finally stopping the background bridge loop. The SQLite connection thread does not automatically end with the process; the framework completes these three steps before the interpreter recycles threads; `atexit` callbacks run after thread recycling, so do not access storage there.

## Failure Semantics (from v2.12 onwards)

| Scenario | Behavior |
|------|------|
| Operation failure (write lock timeout / SQL error / constraint violation) | **Raises `StorageOperationError`** (write path: `aset` / `adelete` / `aclear` / `set_multi` and corresponding synchronous bridge paths) — no longer silently returns `False`, important write failures must be visible |
| Connection-level unreachability (quick failure during cooldown) | Returns `False` / `None` (connection-level unreachability causes quick failure, accompanied by `storage.unreachable` / `storage.recovered` events) |
| Transaction begin timeout (>30s) | Raises `StorageOperationError` (`STORAGE_TXN_BEGIN_TIMEOUT_SECS`) |

Wrap important writes in try/except and implement compensations; place only pure DB operations inside transaction blocks.

## Asynchronous Native API

```python
# KV operations
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()

# Table operations
await sdk.storage.aCreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})
rows = await sdk.storage.Table("users").Select("name").ToDict().aExecute()

# Asynchronous transaction
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.Table("users").Insert({"name": "Alice"}).aExecute()
```

## Synchronous Methods (Use with Caution)

Each a-prefixed asynchronous method has a corresponding synchronous form (`aget`→`get`, `aset`→`set`, `atransaction`→`transaction`, `aExecute`→`Execute`), internally executed via a background event loop bridge—**these block the calling thread**:

- **Calling from an asynchronous handler blocks the entire event loop** until the storage operation completes: frequent calls result in handler timeouts, event handling stalling, web lag, and may chain-trigger `database is locked` (write wait timeout). The framework outputs rate-limited warnings for each call point (including `file:line (function name)`), and receiving such warnings should prompt migration of the corresponding calls to a-prefixed asynchronous methods
- Development-time can enable `ErisPulse.framework.strict.sync_in_async = true`: synchronous calls are no longer allowed, directly raising `StrictModeError` (including call point and migration guidance), exposing issues immediately rather than inferring them from lag after deployment
- Runtime mitigation: the default timeout for bridge waits in asynchronous contexts is 10s (`ErisPulse.framework.sync_in_async_bridge_wait`); after timeout, the calling side receives `None` as a fail-soft return value; queued write operations are **not discarded** (they still complete in the background, with failures reported as WARNING), and synchronous transaction commits / connection releases are also completed; transaction begin timeout raises `StorageOperationError`—but this is a fallback, not permission

**Please ensure you know what you are doing, otherwise do not use synchronous forms.** Calls from pure synchronous threads (without an event loop) are unrestricted and are legitimate scenarios (e.g., synchronous entry scripts, bridge waiting for transaction commits).

`asyncio.to_thread` / thread pool execution of synchronous drivers is similar, and can be effective in specific scenarios: **when the backend supports true concurrent connections** (PostgreSQL / MySQL—each thread has an independent connection, server-side MVCC concurrency), moving synchronous drivers out of the event loop is a reasonable approach. However, do **not** do this for SQLite—thread connections will compete for the same write lock with the framework's aiosqlite connections, increasing the race surface, and may cause write failures or even data loss.

**MySQL / PostgreSQL backends do not require manual to_thread**: The framework automatically routes synchronous calls in asynchronous contexts to a bounded thread pool for backends with true concurrency support (`_SUPPORTS_THREAD_BRIDGE` capability), with each worker having an independent event loop and no queuing, so the main loop is blocked only for the duration of the operation itself; the timeout and fail-soft semantics are the same as above. SQLite backends maintain a single bridge loop for serial execution (due to write lock model requirements). Custom backends declare this capability based on their write lock model (single write engine defaults to False).

Complete method comparison is available in [SQL Query Builder](sql-builder.md).

## Dialect Behavior Differences

All dialect differences are internally resolved, so calling code does not need to be aware:

| Difference | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| Placeholder | `?` | `%s` (automatically translated) | `$1..$n` (automatically translated) |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV Value Column Type | `TEXT` | `LONGTEXT` | `TEXT` |
| Auto-increment Primary Key | Native support | `AUTO_INCREMENT` (automatically translated) | `SERIAL` (automatically translated) |

Table column types are uniformly defined using SQLite-style syntax (e.g., `"INTEGER PRIMARY KEY AUTOINCREMENT"`, `"TEXT NOT NULL"`, `"DOUBLE DEFAULT 0.0"`), and translated automatically to equivalent target backend syntax.

## SQLite "database is locked" Troubleshooting

The framework's SQLite backend enables by default: **WAL journal mode** (read/write are not mutually exclusive) + **busy_timeout** (automatic write lock wait on contention, default 5000ms, configuration item below) + autocommit connections + multiple event loops each holding shared connections + **transaction `BEGIN IMMEDIATE`** (from v2.12 onwards—acquires write lock at transaction start, eliminating deferred transactions' "read then write" upgrade causing `SQLITE_BUSY_SNAPSHOT`, which does not retry and cannot be mitigated by `busy_timeout`, this is the root cause of intermittent locked issues in mixed high-frequency read/write scenarios within the framework).

With v2.12+ framework-only usage (storage / ORM / mixed dual-path interleaved writes), locked issues should no longer occur; if still encountered, follow the troubleshooting steps below:

| Scenario | Diagnosis | Resolution |
|------|------|------|
| Slow operations within a transaction | `atransaction` block contains slow operations (external HTTP, large computations), holding the lock beyond `busy_timeout`—the framework outputs warnings for transactions holding locks beyond 1s (`STORAGE_TXN_SLOW_WARN_SECS`) and includes the opening location, which can be used to directly locate the issue | Move slow operations outside the transaction block |
| Synchronous API blocking the event loop | Frequent handler timeouts + warnings about "storage synchronous API called in asynchronous context" at the call point | Migrate the call points identified by warnings to a-prefixed asynchronous methods (`set` → `aset`, etc.) |
| Mixing a second ORM | Multiple ORMs (sqlmodel / SQLAlchemy / raw sqlite3) open connections and write to the same database file within the same process | **Use only one ORM for the same database file** (the built-in is asynchronous native), do not mix ORMs |
| Multiple processes accessing the same file | Multiple instances / Dashboard / database tools open the same sqlite file | Use separate `config/` directories for each instance; open management tools in read-only mode; switch to mysql / postgres for high-frequency write scenarios (configuration change with zero code migration) |
| Old framework version | Deferred transaction upgrade issues from `<2.12` | Upgrade the framework |

Lock contention matrix (WAL mode): **Read-read, read-write are not mutually exclusive**; contention only occurs between **write-write**—transaction-specific connections (`BEGIN IMMEDIATE` holds lock until commit) and shared connections from each event loop compete for the same write lock, with long-running transactions being the primary suspect for write wait timeout.

> `busy_timeout` is configured via `ErisPulse.storage.sqlite.busy_timeout` (milliseconds, default 5000); increasing this extends the patience for write lock queuing, and changes require a restart to take effect (PRAGMA applied at connection establishment). Journal mode and synchronous level are configured via the same section's `journal_mode` / `synchronous_mode`, see [Connection Parameters](#connection-parameters).

## Writing Your Own Backend

Backends are not limited to the built-in three: register via entry-points group `erispulse.driver.storage`, declare the four-piece contract (`ConfigClass` / `I18nClass` / `Dialect` / `Storage`), connection and execution funnel, and approach for non-SQL backends, see [Getting Started with Storage Driver Development](../developer-guide/drivers/getting-started.md) and [Core Driver Concepts](../developer-guide/drivers/core-concepts.md).

## Related Documentation

- [SQL Query Builder](sql-builder.md) - Chainable query syntax and asynchronous API comparison
- [Storage Driver Development](../developer-guide/drivers/getting-started.md) - Write your own storage backend
- [Core Modules API](../api-reference/core-modules.md) - Complete API for the Storage module
- [Storage Base Class API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - Abstract interfaces for SQLStorageBase / SQLDialect