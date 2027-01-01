# Core Concepts of Storage Drivers

> [!TIP]
> **When to read this**: When you have already run the template and want to understand the contract between registration names, dialect names, configuration sections, and i18n keys, or when you need to implement connection pooling, transactional connections, and statement execution throttling. If you haven't run the template yet, first see [Getting Started with Driver Development](getting-started.md).

## Registration and Discovery

The backend is discovered through a registry, not limited to the three built-in types. The built-in sqlite registers itself upon import; mysql / postgres are registered by separate official packages (`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`) via entry-points, and external backends have the same status as built-in backends.

| Item / Item | Description / Description |
|---|---|
| Register | When the package module is imported, `register_storage_backend(name, cls)` is called; enable by filling the registration name in `ErisPulse.storage.backend` |
| Discovery | `pyproject.toml` declares entry-points group `erispulse.driver.storage` (second field driver, third field category; old group `erispulse.storage.backends` is compatible with scanning), the framework scans and loads before creating a storage instance |
| Version Declaration / min_sdk_version | Package module-level attribute `min_sdk_version = "x.y.z"` (scaffold floor `2.13.0.dev0`); framework validates during loading, reports error and skips loading if not satisfied, undeclared is allowed |
| Name Consistency / Naming | Registration name = `dialect.name` = configuration section name `ErisPulse.storage.<registration name>`, all three are consistent |
| Unregistered Backend | Report error and list currently available backends, do not silently fall back to sqlite |

Registry query:

```python
from ErisPulse.Core.storage import (
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
)

print(get_registered_backends())        # Registered backend names
print(get_backend_schema("mydb"))       # Form schema rendered from configuration declaration
print(get_backend_config_class("mydb")) # ConfigClass itself
```

## The Four-Part Contract

A SQL driver is composed of four declarations, which the framework uses to generate configuration templates, panel forms, and translation keys:

| Declaration | Base Class | Purpose |
|---|---|---|
| `ConfigClass` | `BaseConfig` (dataclass) | Fields represent configuration options; default values, descriptions, and controls are defined here. Configuration section: `ErisPulse.storage.<registration name>` |
| `I18nClass` | `BaseI18n` | Translation key declaration; automatically registered during registration. Keys without explicit `key` use `core.storage.cfg.<registration name>.<property name>`, i18n domain: `storage.<registration name>` |
| `dialect` | `SQLDialect` instance | Registration name, driver import name, placeholder style, column types, UPSERT, and DDL |
| `Storage` | `SQLStorageBase` | Connection management and execution funnel; class attributes are assigned `ConfigClass`, `I18nClass`, and `dialect` |

Configuration field descriptions reference i18n keys, and controls and groups are written in `metadata`:

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey


class MyI18nKeys(BaseI18n):
    host = I18nKey(default="Host", zh_CN="主机", zh_TW="主機", en="Host", ja="ホスト", ru="Хост")


@dataclass
class MyConfig(BaseConfig):
    host: str = field(
        default="127.0.0.1",
        metadata={
            "description": {"i18n": "core.storage.cfg.mydb.host", "default": "Host"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
```

A complete, runnable skeleton is available in the template repository at `src/erispulse_storage_template/driver.py`.

## What dialects must override

| Member | Default | When to override |
|---|---|---|
| `name` | `""` | Required, the registration name |
| `extra_name` | `""` | Fill when compatible with old configuration section names |
| `driver_module` | `""` (built-in driver with zero dependencies) | Fill with the import name of the third-party client when needed |
| `translate_sql(sql)` | Return the input `sql` unchanged | Convert the generic `?` placeholder to the platform-specific style (`%s` / `$1..$n`) |
| `quote(name)` | `"name"` | Platform identifier quoting style differs (backticks / square brackets) |
| `key_column_type` / `value_column_type` | `TEXT` / `TEXT` | The key of the KV table needs length restriction or binary type |
| `kv_table_ddl(...)` / `upsert_kv_sql(...)` | General table creation and UPSERT | Platform syntax differs (`ON CONFLICT` / `ON DUPLICATE KEY`) |

## Connection and Execution Funnel

`SQLStorageBase` consolidates platform-specific components into seven hooks, while the base class provides the rest (KV / table query / transaction orchestration / failure semantics):

| Hook | Responsibility |
|---|---|
| `_create_loop_resource()` | Create a connection pool for the current event loop |
| `_destroy_loop_resource(resource)` | Close the pool |
| `_acquire_resource_conn(resource)` | Acquire a connection from the pool |
| `_release_resource_conn(resource, conn)` | Release the connection back to the pool |
| `_open_txn_conn()` | Open a dedicated connection for transactions |
| `_close_txn_conn(conn)` | Close the transaction connection |
| `_exec_query_on(kind, sql, params, conn)` | Statement execution funnel, dispatching reads/writes based on kind |

Configuration is loaded in `__init__` via `self._load_backend_config()`, resulting in an instance of `ConfigClass`.

## Capability Declaration

| Class Attribute | Default | Meaning |
|---|---|---|
| `_SUPPORTS_THREAD_BRIDGE` | `False` | True concurrent backend: sync-in-async calls go through a bounded thread pool bridge |
| `_SUPPORTS_CONN_ROUTING` | `False` | Synchronous transaction connection routing |

## Soft Degradation on Failures

Connection failures do not block or crash the framework: After exhausting retry attempts to establish a connection pool, the system enters a cooldown period during which storage operations fail quickly. Once the cooldown ends, automatic reconnection attempts are initiated, and `storage.unreachable` / `storage.recovered` events are dispatched. Changes to connection parameters require a restart to take effect. This semantics is provided by the base class, and the driver is only responsible for throwing connection exceptions as they occur.

## Non-SQL Backends

After KV backends like Redis inherit `BaseStorage` and implement the asynchronous KV interface, you can directly use `KVQueryBuilder` to obtain chainable table query capabilities (in-memory filtering, suitable for small to medium-sized datasets).

## Next Steps

- Want to run the driver step by step → [Getting Started with Driver Development](getting-started.md)
- Need to release the driver and pass real device verification → [Driver Best Practices](best-practices.md)
- Want to know the chained query syntax and asynchronous API mapping → [SQL Query Builder](../../advanced/sql-builder.md)
- Want to check the details of connection failure semantics and events → [Lifecycle](../../advanced/lifecycle.md)