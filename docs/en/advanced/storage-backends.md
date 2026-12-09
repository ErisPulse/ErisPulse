# Storage Backends

> [!TIP]
> **When to read this**: When switching between sqlite / mysql / postgres or customizing the storage backend. Skip if not needed, it does not affect the use of other features.

ErisPulse provides three built-in asynchronous native storage backends, which can be switched with configuration in one click. **The API is completely consistent, and switching requires zero code changes**:

| Backend | Driver | Installation | Features |
|---------|--------|--------------|----------|
| SQLite (default) | aiosqlite | Ready to use out-of-the-box | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | Suitable for existing MySQL infrastructure, shared across multiple instances |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | Strong transaction support, JSONB ecosystem, high concurrency |

{!--< tips >!--}
1. Asynchronous is the native main interface (`aget/aset/atransaction/aExecute`), synchronous API is a compatibility layer
2. The framework's own configuration persistence, session inbox, and conversation checkpoints all use the same storage backend—switching the backend means overall migration
3. `[mysql]` extra includes `cryptography`—MySQL 8's default `caching_sha2_password` authentication requires it, missing it will cause the connection pool initialization to fail
{!--< /tips >!--}

## Backend Selection

Configure in `config/config.toml`:

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # Only for SQLite: use the built-in global database data/config.db
```

Environment variables are also supported for overriding (Docker / 12-factor):

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

Environment variable naming convention: convert configuration path to uppercase and replace dots with underscores  
(`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`).

## Connection Parameters

The configuration items for each backend are declared by the backend's `ConfigClass`. For items not explicitly set in the configuration, the default values declared in the class are used. The complete, annotated backend sections can be found in `config/config.full.example` within the project.

### SQLite (`ErisPulse.storage.sqlite`)

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # Maximum write lock wait time (in milliseconds, PRAGMA busy_timeout)
```

| Configuration Item | Default Value | Description |
|--------------------|---------------|-------------|
| `journal_mode` | `WAL` | Journal mode (case-insensitive). `WAL` supports concurrent read and write operations; `DELETE` / `TRUNCATE` / `PERSIST` use rollback journals, where read and write are mutually exclusive; `MEMORY` / `OFF` may cause database corruption in case of process crash |
| `synchronous_mode` | `NORMAL` | Synchronous level (case-insensitive). `NORMAL` balances speed and safety; `FULL` / `EXTRA` force each commit to be written to disk, offering higher safety but slower performance; `OFF` is fastest but may cause database corruption in case of power loss |
| `busy_timeout` | `5000` | Maximum write lock wait time (in milliseconds), increasing this value allows longer waiting for write locks |

All three settings are applied as PRAGMA statements upon connection creation: changes take effect for subsequent new connections, while already opened connections retain their previous values. When performing hot configuration updates, a log message will prompt you to restart the application.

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
> After changing the connection parameters, you must restart the framework for the changes to take effect (a log message will prompt you to restart during hot configuration updates).
> The connection pool is created lazily per event loop. If the creation fails momentarily (due to network fluctuations or database restart windows), automatic exponential backoff retries will be performed.

## Connection Failure Behavior

The framework startup and operation **do not depend on database reachability**—MySQL / PostgreSQL connection failures do not cause framework crashes or inability to start:

1. Instant pool creation failures are automatically retried with exponential backoff (default 3 times)
2. After exhausting retries → record a WARNING (including reason and cooldown duration), the framework starts / continues running as usual, only storage operations are temporarily unavailable
3. During the cooldown period (default 30 seconds), subsequent storage operations **fail quickly** (do not block, do not slow down other features)
4. After cooldown, automatic reconnection attempts are made—storage resumes when the database recovers, no restart is required

Log example: `mysql connection pool creation ultimately failed (retried 3 times), automatic reconnection after 30 seconds; during this period storage operations will fail quickly, other framework features are unaffected`

## Process Exit

Processes that end without calling `sdk.uninit()` (standalone scripts, cleanup after interruption) automatically close storage during interpreter shutdown: first complete storage-dependent exit flush (inbox buffer), then stop all database connections, and finally stop the background bridging loop. SQLite connection threads do not automatically end with process exit; the framework completes these three steps before the interpreter recycles threads; `atexit` callbacks run after thread recycling, so do not access storage in them.

## Failure Semantics (from 2.12)

| Scenario | Behavior |
|----------|----------|
| Operation execution failure (write lock timeout / SQL error / constraint conflict) | **Raise `StorageOperationError`** (write path: `aset / adelete / aclear / set_multi` and synchronous bridge same path) — no longer silently return `False`, important write failures must be visible |
| Connection-level unreachability (fast failure during cooldown) | Return `False` / `None` (fast failure during connection-level unreachability, accompanied by `storage.unreachable` / `storage.recovered` events) |
| Transaction begin timeout (>30s) | Raise `StorageOperationError` (`STORAGE_TXN_BEGIN_TIMEOUT_SECS`) |

Wrap important writes in try/except and handle compensations; put only pure DB operations inside transaction blocks.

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

Each asynchronous method with an `a` prefix has a corresponding synchronous form (`aget`→`get`, `aset`→`set`, `atransaction`→`transaction`, `aExecute`→`Execute`), executed internally via a background event loop bridge—**they block the calling thread**:

- **Calling them in asynchronous handlers blocks the entire event loop** until the storage operation completes: frequent calls result in handler timeouts, event processing stalling, web lag, and may chain-trigger `database is locked` (write wait timeout). The framework outputs rate-limited warnings (with `file:line number (function name)`) for each call point; receive a warning and migrate the corresponding call to an `a`-prefixed asynchronous method
- In development, enable `ErisPulse.framework.strict.sync_in_async = true`: synchronous calls are no longer allowed, directly raising `StrictModeError` (with call point and migration guidance), exposing issues immediately rather than relying on lag after deployment
- In runtime, for mitigation: the default maximum wait time for bridge in asynchronous contexts is 10s (`ErisPulse.framework.sync_in_async_bridge_wait`), after which the caller receives `None` as a fail-soft return; queued write operations are **not discarded** (still completed in the background, with failures reported as WARNING), and synchronous transaction commits / connection releases are completed as well; a transaction begin timeout raises `StorageOperationError`—but this is a fallback, not a permission

**Please ensure you know what you are doing, otherwise do not use synchronous forms.** In pure synchronous threads (no event loop), calls are unrestricted and are legitimate scenarios (such as synchronous entry scripts, bridging waits for transaction commits).

`asyncio.to_thread` / thread pool execution of synchronous drivers is similar, and can be effective in specific scenarios: **when the backend supports true concurrent connections** (PostgreSQL / MySQL—each thread has an independent connection, server-side MVCC concurrency), moving synchronous drivers out of the event loop is a reasonable approach. However, do **not** do this under SQLite—thread connections compete for the same write lock with the framework's aiosqlite connections, expanding the race surface and potentially causing write failures or even data loss.

**MySQL / PostgreSQL backends do not require manual to_thread**: the framework automatically routes synchronous calls within asynchronous contexts to a bounded thread pool for true-concurrency backends (`_SUPPORTS_THREAD_BRIDGE` capability), with each worker having an independent event loop, not queuing each other; the main loop block duration equals the operation's own duration; the waiting limit and fail-soft semantics are the same as above. SQLite backends maintain a single bridging loop serially (write lock model required). Custom backends declare this capability based on the write lock model (single write engine defaults to False).

Complete method comparison is available in [SQL Query Builder](sql-builder.md).

## Dialect Behavior Differences

All dialect differences are internally consolidated, and calling code does not need to be aware:

| Difference | SQLite | MySQL | PostgreSQL |
|------------|--------|-------|------------|
| Placeholder | `?` | `%s` (automatically translated) | `$1..$n` (automatically translated) |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV value column type | `TEXT` | `LONGTEXT` | `TEXT` |
| Auto-increment primary key | Native support | `AUTO_INCREMENT` (automatically translated) | `SERIAL` (automatically translated) |

Table column types are uniformly defined in SQLite style (e.g., `"INTEGER PRIMARY KEY AUTOINCREMENT"`, `"TEXT NOT NULL"`, `"DOUBLE DEFAULT 0.0"`), and dialects automatically translate them into equivalent expressions for the target backend.

## Troubleshooting SQLite "database is locked"

The framework's default SQLite backend enables: **WAL journal mode** (read and write are not mutually exclusive) + **busy_timeout** (automatic waiting for write lock contention, default 5000ms, see configuration item below) + autocommit connections + multiple event loops each holding shared connections + **transaction `BEGIN IMMEDIATE`** (since v2.12—acquires write lock at the start of the transaction, eliminating the `SQLITE_BUSY_SNAPSHOT` during the upgrade from "read then write" in deferred transactions, where busy cannot be retried and `busy_timeout` cannot alleviate this, which is the root cause of intermittent locked issues under high-frequency mixed read/write scenarios).

In pure framework usage (storage / ORM / mixed dual-path interleaved writes) since v2.12, locked issues should no longer occur; if still encountered, follow the troubleshooting steps below:

| Scenario | Diagnosis | Resolution |
|------|------|------|
| Slow operations within a transaction | Slow activities (external HTTP, large computations) inside an `atransaction` block hold the lock beyond `busy_timeout`—the framework outputs a warning for transactions holding locks over 1s (`STORAGE_TXN_SLOW_WARN_SECS`) and includes the opening location, which can be used to directly locate the issue | Move slow operations outside the transaction block; only database operations should be performed inside the transaction block |
| Synchronous API blocking event loop | Numerous timeouts in event handlers + warnings about "synchronous storage API called in asynchronous context" at the call site | Migrate the warning-indicated call sites to asynchronous methods prefixed with `a` (e.g., `set` → `aset`) |
| Mixing a second ORM | Multiple ORMs (sqlmodel / SQLAlchemy / raw sqlite3) open separate connections to write to the same database file within the same process | **Use only one ORM for the same database file** (the built-in is natively asynchronous); avoid mixing ORMs |
| Multiple processes accessing the same file | Multiple instances / Dashboard / database tools open the same SQLite file | Use separate `config/` directories for each instance; open management tools in read-only mode; switch to mysql / postgres for high-frequency write scenarios (configuration change only, no code changes required) |
| Old framework version | Deferred transaction upgrade issues in versions `<2.12` | Upgrade the framework |

Locking Mutual Exclusion Matrix (WAL mode): **Read and read, read and write are not mutually exclusive**; mutual exclusion only occurs between **write and write**—transaction-specific connections (`BEGIN IMMEDIATE` holds the lock until commit) and write operations from shared connections of each event loop compete for the same write lock; long-running transactions are the primary suspect for write timeout waiting.

> `busy_timeout` is configured via `ErisPulse.storage.sqlite.busy_timeout` (milliseconds, default 5000); increasing it can extend the patience for write lock queuing, and changes require a restart to take effect (PRAGMA applies at connection establishment). The journal mode and synchronization level are configured via `journal_mode` / `synchronous_mode` in the same section, see [Connection Parameters](#connection-parameters).

## Backend Registration (Pluggable)

Backends are discovered through a registry, not limited to the three built-in types:

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # ['mysql', 'postgres', 'sqlite', ... external registered backends]
```

| Item / Field | Description / Explanation |
|---|---|
| Register / 注册 | External packages call `register_storage_backend(name, cls)` during module import; use `ErisPulse.storage.backend` to specify the registered name to enable it |
| Discovery / 发现 | External packages declare entry-points group `erispulse.driver.storage` (driver layer naming convention: second field driver, third field category; old group `erispulse.storage.backends` is compatible for scanning) in `pyproject.toml`, and the framework scans and loads before creating storage instances |
| Driver Declaration / 驱动声明 | Dialects declare the driver import name via `driver_module` (empty string means no dependency, built-in driver). **Driver dependencies are declared in the backend package's own `pyproject.toml` and installed with the package**—the framework does not install any dependencies at runtime, and will report an error and provide installation instructions if dependencies are missing |
| Capability Declaration / 能力声明 | Backends declare capabilities via class attributes, which the framework uses for routing: `_SUPPORTS_THREAD_BRIDGE` (true for concurrent backends, sync-in-async runs through a bounded thread pool), `_SUPPORTS_CONN_ROUTING` (synchronous transaction connection routing) |
| Configuration Declaration / 配置声明 | Backends declare configuration items via the class attribute `ConfigClass` (a subclass of `BaseConfig`), with the configuration section being `ErisPulse.storage.<registered name>`: the framework uses this to fill default values, generate backend sections in `config.full.example`, and render forms in the panel and CLI via `get_backend_schema(name)` / `get_backend_config_class(name)`; backends without a declaration have no configuration items |
| Translation Declaration / 翻译声明 | Backends declare translation keys via the class attribute `I18nClass` (a subclass of `BaseI18n`), which are automatically registered upon registration—keys without an explicit `key` are taken from the path `core.storage.cfg.<registered name>.<attribute name>`, and the i18n domain is `storage.<registered name>`; `ConfigClass` field descriptions reference keys declared here (consistent with the module's `I18nClass` declaration method) |
| Unregistered Backend / 未注册的后端 | Error is reported and a list of available backends is shown |

The built-in backends also follow this registration system (`sqlite` / `mysql` / `postgres` are self-registered upon import), and external backends have the same status as built-in backends. The registered name must match the dialect name (`dialect.name`): backends read their own configuration section by dialect name.

## Custom SQL Backend

A pure SQL backend can inherit the shared base class, requiring only the provision of connection management and dialect execution funnel:

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey
from ErisPulse.Core.Bases.sql_base import SQLDialect, SQLStorageBase

@dataclass
class MyStorageConfig(BaseConfig):
    """ErisPulse.storage.mydb configuration section: fields are configuration items, missing items in the config take the field's default value"""
    host: str = field(
        default="127.0.0.1",
        metadata={"description": {"i18n": "core.storage.cfg.mydb.host", "default": "Host Address"}},
    )
    port: int = 5432

class MyDialect(SQLDialect):
    name = "mydb"
    # Override: placeholder translation / identifier quoting / UPSERT / type mapping ...

class MyStorage(SQLStorageBase):
    dialect = MyDialect()
    ConfigClass = MyStorageConfig    # Registration name must match dialect name; configuration section is read by dialect name

    class I18nClass(BaseI18n):       # Declaration registers: property name → core.storage.cfg.mydb.<property name>
        host = I18nKey(default="Host Address", zh_CN="主机地址", zh_TW="主機位址", en="Host", ja="ホスト", ru="Хост")

    # Read configuration inside __init__: cfg = self._load_backend_config()  →  MyStorageConfig instance

    async def _create_loop_resource(self): ...   # Connection pool
    async def _destroy_loop_resource(self, r): ...
    async def _acquire_resource_conn(self, r): ...
    async def _release_resource_conn(self, r, c): ...
    async def _open_txn_conn(self): ...
    async def _close_txn_conn(self, c): ...
    async def _exec_query_on(self, kind, sql, params, conn): ...  # Execution funnel
```

For non-SQL backends (such as Redis), after inheriting `BaseStorage` and implementing asynchronous KV interfaces, you can directly use `KVQueryBuilder` to obtain chainable table query capabilities (in-memory filtering, suitable for small to medium data volumes).

## Related Documentation

- [SQL Query Builder](sql-builder.md) - Chainable query syntax and asynchronous API comparison
- [Core Module API](../api-reference/core-modules.md) - Complete API for Storage module
- [Storage Base Class API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - Abstract interfaces for SQLStorageBase / SQLDialect