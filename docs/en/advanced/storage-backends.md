# Storage Backends

> [!TIP]
> **When to read this**: When switching between sqlite / mysql / postgres or a custom storage backend. Skip if not needed, as it won't affect other functionality.

ErisPulse comes with a built-in asynchronous native SQLite storage backend; MySQL / PostgreSQL backends are provided by separate official backend packages (since 2.13), and are automatically discovered via entry-points after installation. All backends have **identical APIs, allowing zero code changes when switching**:

| Backend | Driver | Installation | Characteristics |
|------|------|------|------|
| SQLite (Default) | aiosqlite | Built-in | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL` (compatible entry `pip install ErisPulse[mysql]`) | Suitable for existing MySQL infrastructure, shared across multiple instances |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres` (compatible entry `pip install ErisPulse[postgres]`) | Strong transaction support, JSONB ecosystem, high concurrency |

{!--< tips >!--}
1. Asynchronous is the native main interface (`aget/aset/atransaction/aExecute`), while synchronous APIs are compatibility layers.
2. Framework's own configuration persistence, session inbox, and conversation checkpoints all use the same storage backend—switching backends means full migration.
3. The MySQL backend package's dependencies already include `cryptography`—required for MySQL 8's default `caching_sha2_password` authentication. Missing it will cause the connection pool initialization to fail.
{!--< /tips >!--}

> [!IMPORTANT]
> `backend = "mysql"` / `"postgres"` requires installing the corresponding separate package. If not installed, the framework will explicitly report an error with installation instructions and will not silently fall back to sqlite. The configuration values remain consistent with the built-in period. Users who previously used mysql / postgres can upgrade and install the package without changing the configuration. Old import paths `ErisPulse.Core.storage.mysql` / `ErisPulse.Core.storage.postgres` are retained as compatibility shims (re-exporting symbols from the separate package, raising ImportError with installation instructions if not installed).

## Backend Selection

Configure in `config/config.toml`:

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # For SQLite only: use the built-in global database data/config.db
```

Environment variables are also supported for overriding (Docker / 12-factor):

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

Environment variable naming rule: configuration path in uppercase, dots replaced with underscores  
(`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`).

## Connection Parameters

Each backend's configuration items are declared by the backend's `ConfigClass`. Unspecified items in the configuration take the declared default values; the full commented configuration sections for each backend are available in `config/config.full.example` (only generated for installed backends). The MySQL / PostgreSQL sections only appear after installing the respective separate packages.

### SQLite (`ErisPulse.storage.sqlite`)

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # Maximum write lock wait time (milliseconds, PRAGMA busy_timeout)
```

| Configuration Item | Default Value | Description |
|--------|--------|------|
| `journal_mode` | `WAL` | Journal mode (case-insensitive). `WAL` supports concurrent read/write; `DELETE` / `TRUNCATE` / `PERSIST` are rollback journals, read/write are mutually exclusive; `MEMORY` / `OFF` may corrupt the database on process crash |
| `synchronous_mode` | `NORMAL` | Synchronous level (case-insensitive). `NORMAL` balances speed and safety; `FULL` / `EXTRA` write to disk on each commit, safer but slower; `OFF` is fastest, but may corrupt the database on power loss |
| `busy_timeout` | `5000` | Maximum write lock wait time (milliseconds), increasing this value extends the patience for write lock queuing |

These are all PRAGMA settings applied at connection creation: changes take effect for subsequent newly opened connections, existing connections retain their old values, and a restart reminder log is output during hot configuration updates.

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
> After changing connection parameters, the framework must be restarted to take effect (a restart reminder log is output during configuration hot updates). The connection pool is created lazily per event loop; transient creation failures (network fluctuations / database restart window) automatically retry with exponential backoff.

## Connection Failure Behavior

The framework does not depend on database reachability during startup and operation—MySQL / PostgreSQL connection failures do not cause framework crashes or prevent startup:

1. Transient pool creation failures automatically retry with exponential backoff (default 3 times)
2. After exhausting retries → logs a WARNING (including reason and cooling duration), the framework starts / continues running as normal, but storage operations are temporarily unavailable
3. During the cooling period (default 30 seconds), subsequent storage operations **fail quickly** (do not block or slow down other features)
4. After cooling, automatic reconnection attempts are made—storage resumes when the database recovers, no restart required

Log example: `mysql connection pool creation failed after 3 retries, will automatically reconnect after 30 seconds; during this period, storage operations will fail quickly, and other framework features are unaffected`

## Process Exit

For processes that end without calling `sdk.uninit()` (standalone scripts, post-interruption cleanup), storage is automatically closed during interpreter shutdown: first, flush operations dependent on storage (inbox buffer), then stop all database connections, and finally stop the background bridge loop. SQLite's connection threads do not automatically end with the process; the framework completes these three steps before the interpreter recycles threads; `atexit` callbacks run after thread recycling, so do not access storage within them.

## Failure Semantics (since 2.12)

| Scenario | Behavior |
|------|------|
| Operation failure (write lock timeout / SQL error / constraint conflict) | **Raise `StorageOperationError`** (write path: `aset / adelete / aclear / set_multi` and corresponding synchronous bridge path) — no longer silently return `False`, important write failures must be visible |
| Connection-level unreachability (quick failure during cooling period) | Return `False` / `None` (quick failure during connection-level unreachability, accompanied by `storage.unreachable` / `storage.recovered` events) |
| Transaction begin timeout (>30s) | Raise `StorageOperationError` (`STORAGE_TXN_BEGIN_TIMEOUT_SECS`) |

Wrap important writes in try/except and perform compensation; only pure DB operations should be placed within transaction blocks.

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

Each asynchronous method with an `a` prefix has a corresponding synchronous form (`aget`→`get`, `aset`→`set`, `atransaction`→`transaction`, `aExecute`→`Execute`), internally executed via a background event loop bridge—**they block the calling thread**:

- **Calling from an asynchronous handler blocks the entire event loop** until the storage operation completes: frequent calls lead to handler timeouts, event processing stalling, web lag, and may chain-trigger `database is locked` (write wait timeout). The framework outputs rate-limited warnings for each call point (including `file:line (function name)`), and receiving such warnings should prompt migration of the corresponding calls to asynchronous methods with the `a` prefix
- Development-time can enable `ErisPulse.framework.strict.sync_in_async = true`: synchronous calls are no longer allowed, directly raising `StrictModeError` (including call point and migration guidance), exposing issues immediately rather than discovering them post-deployment through lag
- Runtime mitigation: the default timeout for bridge waits in asynchronous contexts is 10 seconds (`ErisPulse.framework.sync_in_async_bridge_wait`); after timeout, the caller receives a `None` return with fail-soft semantics; queued write operations are **not discarded** (still completed in the background, with failures reported as WARNINGs); transaction commits and connection releases are also completed; a transaction begin timeout raises `StorageOperationError`—but this is a fallback, not permission

**Ensure you know what you are doing, otherwise do not use synchronous forms.** In pure synchronous threads (without event loops), calls are unrestricted and are legitimate scenarios (such as synchronous entry scripts, or bridging waits for transaction commits).

`asyncio.to_thread` / thread pool execution of synchronous drivers is similar, and can be effective in specific scenarios: **when the backend supports true concurrent connections** (PostgreSQL / MySQL—each thread has an independent connection, server-side MVCC concurrency), moving synchronous drivers out of the event loop is a reasonable approach. However, do **not** do this with SQLite—thread connections will compete for the same write lock with the framework's aiosqlite connections, increasing race conditions and possibly causing write failures or even data loss.

**MySQL / PostgreSQL backends do not require manual `to_thread`**: for backends supporting true concurrency (`_SUPPORTS_THREAD_BRIDGE` capability), the framework automatically routes synchronous calls within asynchronous contexts to a bounded thread pool (each worker has an independent event loop, no queuing), and the main loop blocking duration equals the operation's actual execution time; the waiting timeout and fail-soft semantics are the same as above. SQLite backends maintain a single bridged loop serially (write lock model required). Custom backends declare this capability based on the write lock model (single write engine keeps default False).

Complete method comparison is available in [SQL Query Builder](sql-builder.md).

## Dialect Behavior Differences

All dialect differences are internally abstracted; calling code does not need to be aware:

| Difference | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| Placeholder | `?` | `%s` (automatically translated) | `$1..$n` (automatically translated) |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV Value Column Type | `TEXT` | `LONGTEXT` | `TEXT` |
| Auto-increment Primary Key | Native support | `AUTO_INCREMENT` (automatically translated) | `SERIAL` (automatically translated) |

Table column types are uniformly defined using SQLite style (e.g., `"INTEGER PRIMARY KEY AUTOINCREMENT"`, `"TEXT NOT NULL"`, `"DOUBLE DEFAULT 0.0"`), and dialects automatically translate them into equivalent syntax for the target backend.

## SQLite "database is locked" Troubleshooting

The framework's SQLite backend defaults to: **WAL journal mode** (read/write are not mutually exclusive) + **busy_timeout** (automatic write lock competition waiting, default 5000ms, configuration item below) + autocommit connections + multiple event loops each holding shared connections + **transaction `BEGIN IMMEDIATE`** (since 2.12—transaction begins with a write lock, eliminating deferred transactions' "read before write" upgrade causing `SQLITE_BUSY_SNAPSHOT`, this busy does not retry, and `busy_timeout` cannot alleviate it, which is the root cause of intermittent locked issues in high-frequency mixed read/write scenarios).

In pure framework usage (storage / ORM / mixed dual-path interleaved writes) since 2.12, locked issues should no longer occur; if encountered, troubleshoot in the following order:

| Scenario | Diagnosis | Resolution |
|------|------|------|
| Slow operations within transactions | `atransaction` block contains slow operations (external HTTP, large computations), holding locks beyond `busy_timeout`—the framework outputs warnings for transactions holding locks beyond `ErisPulse.framework.txn_slow_warn` (default 3s, hot update effective) and includes the opening location, which can directly identify the issue | Move slow operations outside the transaction block |
| Synchronous API blocking event loop | Frequent handler timeouts + warnings about "storage synchronous API called in asynchronous context" at the call point | Migrate the warned call points to asynchronous methods with the `a` prefix (e.g., `set` → `aset`) |
| Mixing a second ORM | Multiple ORMs (sqlmodel / SQLAlchemy / raw sqlite3) open connections and write to the same database file within the same process | **Use only one ORM for the same database file** (the built-in is asynchronous native), do not mix ORMs |
| Multiple processes accessing the same file | Multiple instances / Dashboard / database tools open the same sqlite file | Each instance uses a separate `config/` directory; management tools open in read-only mode; for high-frequency write scenarios, switch to mysql / postgres (configuration change with zero code migration) |
| Old framework version | Deferred transaction upgrade issues from `<2.12` | Upgrade the framework |

Lock mutual exclusion matrix (WAL mode): **read-read, read-write are not mutually exclusive**; mutual exclusion only occurs between **write-write**—transaction-specific connections (holding locks until commit) compete for the same write lock with shared connections from each event loop; long transactions are the primary suspect for write wait timeout.

> `busy_timeout` is configured via `ErisPulse.storage.sqlite.busy_timeout` (milliseconds, default 5000); increasing it extends the patience for write lock queuing, and changes require a restart to take effect (PRAGMA applied at connection creation). The journal mode and synchronous level are configured via `journal_mode` / `synchronous_mode` in the same section, see [Connection Parameters](#connection-parameters).

## Writing Your Own Backend

Backends are not limited to the built-in three: register with entry-points group `erispulse.driver.storage`, declare the four-piece contract (`ConfigClass` / `I18nClass` / `Dialect` / `Storage`), connection and execution funnel, and non-SQL backend integration, see [Storage Driver Development Introduction](../developer-guide/drivers/getting-started.md) and [Driver Core Concepts](../developer-guide/drivers/core-concepts.md).

## Related Documentation

- [SQL Query Builder](sql-builder.md) - Chainable query syntax and asynchronous API comparison
- [Storage Driver Development](../developer-guide/drivers/getting-started.md) - Writing your own storage backend
- [Core Module API](../api-reference/core-modules.md) - Complete API for the Storage module
- [Storage Base Class API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - Abstract interfaces for SQLStorageBase / SQLDialect