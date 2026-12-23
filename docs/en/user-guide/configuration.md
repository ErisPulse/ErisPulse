# Configuration File Guide

> [!NOTE]
> **L1 Core Reading**—One of the five core documents in the home page's reading path, essential for module development.

> This document covers the framework's own configuration file `config/config.toml`: what each section manages, which settings support hot reload, and how to override with environment variables. For third-party module configuration items, please refer to the module's own documentation.

ErisPulse uses a TOML-formatted configuration file `config/config.toml` to manage project configurations.

## Configuration File Location

The configuration file is located in the `config/` folder at the project root:

```
project/
├── config/
│   └── config.toml
├── main.py
```

### Multi-Instance Notes and Lock Files

When the framework starts, it creates a `config.lock` lock file in the project root's runtime state directory **`.erispulse/`** and holds it until the process exits (used to detect multiple instances sharing the configuration directory; in versions 2.10 and earlier, the `.erispulse_config.lock` file in the `config/` directory will be automatically cleared on the first startup after an upgrade). If the log shows a warning like "Detected the configuration file may be in use by another ErisPulse instance," it means there are **two or more ErisPulse processes writing to the same configuration file** (typical scenario: multiple containers mounting the same host `config/` directory)—concurrent writes will overwrite each other, so use separate configuration directories for each instance.

### Sensitive Configuration Not in the Repository

The configuration file contains sensitive information like tokens (token/API key): the framework initialization and `epsdk init` will automatically generate a `.gitignore` in the `config/` directory (containing only one line: `*`—**all files in the directory are not included in version control, and the ignore file itself is excluded**); existing `.gitignore` files will not be overwritten. The `.erispulse/` runtime state directory (instance lock, CLI runtime state files) is also machine-local state, and the project template's `.gitignore` already ignores it by default.

## Configuration Loading Error Handling

The framework distinguishes three error states when loading `config.toml` and provides **actionable diagnostic information**, rather than silently falling back to default configurations:

| Error State | Trigger Condition | Framework Behavior |
|---------|---------|---------|
| File Missing | `config.toml` does not exist | Normal first startup, silently uses empty configuration (no warning) |
| TOML Syntax Error | File exists but format is invalid (e.g., missing quotes, un-closed parentheses) | Outputs **line/column number and reason** of the error, and **retains the last valid configuration to continue running** (this file modification is not effective) |
| Permission/Other Error | No read permission, IO error, etc. | Outputs **clear reason**, and **retains the last valid configuration to continue running** |

> **Note "last valid configuration" ≠ default configuration**: When the file is damaged, the framework uses the **last successfully parsed configuration before this startup** (during runtime, if the configuration file is damaged, it uses the old value), not resetting all configuration items to factory defaults. When troubleshooting, do not assume "configuration has been reset."

For example, if you accidentally write the configuration as `port = 8000` (missing quotes for a string), the log will output something like:

```
[ERROR] [Config] Configuration file config/config.toml has a syntax error (line 3, column 1): ...
[WARNING] [Config] Failed to read configuration file. Continuing with the last valid configuration, this file modification was not effective—please fix and reload or restart
```

This allows you to immediately locate the problem at the default INFO level, without confusion about "why my configuration changes are not effective."

> **What if you edit the configuration file during runtime?** If you manually edit `config.toml` during the robot's operation and introduce a syntax error, the framework will output "Configuration file is damaged (syntax error, line X), cannot merge and write—please fix the configuration file and restart" when it next writes (merges configuration), instead of confusing "write failed." The configuration items to be written are retained and will not be lost.

## Comment Preservation and Minimal Disk Writing

**Comments and key order in config.toml are fully preserved after framework writing**: whether it's code `setConfig()`, CLI configuration wizard save, or adapter/module first generation of configuration template, the framework only modifies the involved keys, your comments and sorted order are not erased or rearranged (based on the tomlclass lossless TOML engine, untouched content is preserved byte-by-byte, and the original CRLF/LF line endings are not changed).

The framework maintains a minimal footprint for disk writing:

- **Framework default configuration is not automatically written to disk**: `gc`, `scope`, `transcript` and other built-in default values only reside in memory, and config.toml only contains keys you explicitly set, keeping it minimal. For a complete list of configurable items, refer to `config/config.full.example` in the project, copy and modify as needed (unconfigured items always use built-in defaults, behavior remains unchanged)
- **`config.full.example` is automatically maintained**: Regardless of whether `epsdk init` has been executed, as long as the framework is started (`epsdk run` / `main.py`), `config/config.full.example` will be automatically generated if missing; the file's first line is a framework-managed marker, and the generator content is refreshed when new configuration items are added or new components are installed; deleting/modifying the first line switches to manual takeover, and the framework no longer overwrites
- **Adapter/Module Configuration Templates**: First initialization generates a template with comments (field descriptions are comments); fields marked as `example` do not write to disk, only recorded in `config.full.example` for reference
- **Declarative Comment Re-reading**: Comments in the configuration file are themselves documentation—`ep doctor` and configuration validation failure messages will reference the original comments of the field in the file (even if you manually changed the comments, the message follows the current file state), no need to refer to the documentation to find the field meaning when reporting errors

## Environment Variable Override

The framework supports overriding `ErisPulse.*` configuration items with environment variables (suitable for Docker/containerized/CI deployment, no need to modify `config.toml`).

Naming convention: change the dot-separated path `ErisPulse.<section>.<key>` to all uppercase, replace `.` with `_`, and add the `ERISPULSE_` prefix:

| Configuration Item | Environment Variable | Example Value |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

Behavior description:

- **Highest Priority**: Environment variables override "configuration file" and "default values," automatically converting to the original value type (e.g., `bool`/`int`/`float`/comma-separated `list`/string)
- **Non-Persistent**: The override only takes effect at runtime and is not written back to `config.toml`
- **Supports Hot Reload**: After modifying environment variables at runtime, combined with configuration monitoring reload, it takes effect

```bash
# Docker deployment example: no need to modify config.toml, directly override port
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> Note: `ErisPulse.server.port` and other framework configurations accessed via `get_server_config()` and similar APIs are affected by environment variable overrides.

### Module Configuration Environment Variable Binding (2.9.0+)

Modules' own declarative configuration (`ConfigClass`) supports field-level environment variable binding—declare `env` in `field(metadata=...)`:

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API Key",
        "env": "MYMODULE_API_KEY",   # Environment variable binding
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

Behavior description:

- **Priority**: Environment variable > `config.toml` > declared default value (configuration file hot reload still maintains this priority)
- **Type Conversion**: Environment variable values are automatically converted according to field annotations—`str` remains as is, `int`/`float`/`bool` (`true`/`1`/`yes`/`on`) are automatically converted, `list`/`dict` are parsed via JSON; if conversion fails, ignore the override (fallback to configuration file/default value) and output a warning
- **Declare Once, Affects Everywhere**: Configuration reading, hot reload, and validation use the same pipeline; configuration panel Schema will mark the `env` name, and `config.toml` template comments will also prompt available environment variables (template does not write the actual value of environment variables, to avoid leakage)
- **Fully Compatible**: Fields without `env` declaration behave unchanged; directly instantiating ConfigClass (without framework configuration pipeline) is not affected by environment variables

```bash
# Docker deployment example: no need to modify config.toml, directly inject module key
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **Configuration Class vs. Model Field, Which to Choose?** Configuration class manages "how the module operates" (behavioral parameters, hot reload), while ORM's `Field()` manages "what data the user generates" (database tables, queries). Both share the same constraint vocabulary and validator engine; see the mapping table in [Data Model Layer · When to Use Which Declaration](../developer-guide/orm.md#when-to-use-which-declaration).

## Configuration Hot Reload

Since version 2.7.0, the framework has provided **systematic support for configuration hot reload**. After external modification of `config.toml` (background watcher detects every 5 seconds), or after code calls `setConfig()`, each component automatically responds:

| Component | Hot Reloadable Configuration | Behavior |
|------|----------------|------|
| **Logger** | `logger.level` / `log_files` / `log_dir` (including segmentation parameters) / `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | Automatically reapplies (with change detection) |
| **Command System CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | Takes effect on the next message |
| **Adapter Concurrency** | `framework.handler_max_concurrency` | Invalidates cache semaphore, rebuilds with new value |
| **Active GC** | `framework.proactive_gc_*` | Configuration change immediately restarts GC task, supports runtime adjustment/turn off/restart |
| **Event Deduplication/Cross-Account** | `framework.event_dedupe` / `cross_account_policy` | Lazy cache invalidation, next event reads new value |
| **Session Account Binding** | `framework.session_accounts` | Reads per event in real time, changes take effect immediately |
| **Memory Tracing** | `framework.memory_tracing` | Takes effect on the next active GC round (tracemalloc cannot safely reset frame count) |
| **Slow Logs / Storage Tuning** | `framework.handler_slow_threshold` / `txn_begin_timeout` / `txn_commit_timeout` / `txn_slow_warn` / `sync_warn_cooldown` / `sync_in_async_bridge_wait` / `cross_receipt_window` | Reads on each use in real time, changes take effect immediately |
| **Master System Master** | `master.users` | Reads `is_master()` check in real time each time, no restart needed |
| **Modules/Adapters Configuration** | Their own configuration items | Triggers `on_config_update(old, new)` callback |

**Configuration that requires restart** (cannot be safely hot-switched, warning "needs to restart process to take effect" is output when changed):

| Configuration | Reason |
|------|------|
| `router.cors.*` / `router.security.*` | Middleware is written into FastAPI at service startup, cannot be safely hot-switched at runtime |
| `storage.use_global_db` | SQLite file handle is already open at runtime, switching paths is unsafe |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | Applied via PRAGMA at connection establishment: new connections follow the new value, opened connections do not refresh with configuration |

> **Editing and saving in the middle fails?** If a transient syntax error occurs while editing `config.toml`, the framework will **retain the last valid configuration** and output diagnostic logs, without broadcasting an empty configuration to all components (to avoid `on_config_update` receiving empty values and mistakenly reverting to defaults).

### Internal Hot Reload Chain Breakdown

"How do components know when the configuration changes?"—Behind this is a chain of detection → reload → broadcast:

```mermaid
flowchart TD
    A["External edit config.toml"] --> B{"Who finds out first?"}
    B -->|"Background watcher thread<br/>Polls mtime every 5 seconds"| C["_check_file_change determines change"]
    B -->|"Code reads configuration<br/>Cache exceeds 60 seconds"| C
    C --> D["_load_config re-parses TOML"]
    D --> E{"Parsing successful?"}
    E -->|"No (syntax error)"| F["Retain last valid configuration<br/>Do not broadcast, output diagnostic log"]
    E -->|"Yes"| G["lifecycle.emit config.updated<br/>Carries old_config / new_config"]
    G --> H["Each component listener responds<br/>(logger / scope / command / GC ...）"]
```

**Two detection paths** (either one is sufficient, both can serve as a fallback):

| Path | Mechanism | Trigger Timing |
|------|------|---------|
| Background watcher | daemon thread `config-watcher` polls every **5 seconds** `wait` for file `mtime` | At most 5 seconds after external file modification |
| Lazy detection | Any `getConfig()` read, if the cache exceeds **60 seconds** then checks the file first | Next time configuration is read |

> **The framework will not mistakenly affect itself**: `setConfig()` writes to disk and records the "mtime written by itself," the watcher compares and excludes it, only recognizing **external edits** as changes.

**Two types of configuration change events**:

| Event | Trigger | Data | Typical Scenario |
|------|--------|------|---------|
| `config.set` | Code / Dashboard calls `setConfig()` | `{key, old_value, new_value}` | Single key write (template generation, state recording, runtime configuration change) |
| `config.updated` | External edit detected by watcher/lazy detection | `{old_config, new_config, config_file}` | Manually editing `config.toml` |

> `setConfig()` defaults to **delayed write** (batched every 5 seconds), `immediate=True` for immediate write. The watcher detects external modifications and only updates the in-memory cache, **does not** write external changes back to the file.

**List of automatic response components** (both types of events usually subscribe, response content is consistent):

| Component | Listener | Response |
|------|------|------|
| Logger | `config.set` + `config.updated` | Level/file/directory segmentation/memory limit/format/exclude level reapplies (with change detection, no change no action) |
| Scope | `config.updated` | Scope binding cache rebuild |
| Command System | `config.updated` | Prefix/case sensitivity/space prefix/at bot (must_at_bot, ignore_other_mentions) parse parameter refresh, takes effect on next message |
| Adapter Concurrency | `config.set` + `config.updated` | `handler_max_concurrency` invalidates and rebuilds semaphore |
| Active GC | `config.set` + `config.updated` | `proactive_gc_*` immediately restarts GC background task |
| Adapter | Route to `on_config_update` | Each adapter's `on_config_update(old, new)` callback |
| Module | Route to `on_config_update` | Each module's `on_config_update(old, new)` callback |
| Storage | `config.updated` | `use_global_db` change **only warns** (needs restart) |
| Router | `config.updated` | `cors.*` / `security.*` change **only warns** (needs restart) |

## Configuration Reading and Deletion API

### getAllConfig: Full Configuration Snapshot

Instead of directly reading private `_cache` (external reading of private attributes is not protected by version compatibility):

```python
config = sdk.config.getAllConfig()     # Deep copy snapshot, in-place modification does not affect framework state
config["ErisPulse"]["server"]["port"]
```

The view口径 is consistent with `getConfig`: both `setConfig` and `delete` modifications are reflected, and the file content after delayed write is strictly consistent.

### delConfig: Delete Configuration Key

`setConfig(key, None)` only sets it to empty, the key remains in the file; `delConfig` removes the key from the file **entirely**:

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # Delayed write
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # Immediate write
```

- Supports dot-separated paths; returns `False` if the key does not exist
- Writes follow the comment preservation path, file content and order are unaffected
- Reuses the `config.set` event broadcast (with `new_value=None`): existing listeners for adapters/modules zero changes can perceive deletion

## Complete Configuration Example

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users support two writing styles (choose one):
#   Global master (effective on all platforms): users = ["123456", "789012"]
#   Specify master per platform: users = { yunhu = ["123456"], telegram = ["789012"] }
users = {}

[ErisPulse.logger]
level = "INFO"
format = "rich"
log_files = []
log_dir = "logs"
log_rotation = "size"
log_max_size_mb = 10
log_backup_count = 5
log_rotation_when = "midnight"
memory_limit = 1000
exclude_levels = []

[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []

[ErisPulse.storage]
backend = "sqlite"
use_global_db = false

[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true

[ErisPulse.event.message]
ignore_self = true

[ErisPulse.i18n]
language = "auto"
```

## Server Configuration

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = "/path/to/cert.pem"
ssl_keyfile = "/path/to/key.pem"
# For container / no file mounting scenarios, inline PEM content (higher priority than certfile/keyfile path)
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| host | string | 0.0.0.0 | Listening address, 0.0.0.0 means all interfaces |
| port | integer | 8000 | Listening port number |
| auto_start | boolean | true | Whether to automatically start the routing server at `sdk.init()`. Set to `false` to skip routing server startup (pure event/no WebUI scenario) |
| ssl_certfile | string | empty | SSL certificate file path |
| ssl_keyfile | string | empty | SSL private key file path |
| ssl_cert | string | empty | **Inline PEM certificate content** (not a path). When used together with `ssl_key`, it takes precedence over `ssl_certfile`/`ssl_keyfile`; the framework temporarily writes the certificate content to disk to build the SSL context and immediately deletes the temporary file |
| ssl_key | string | empty | **Inline PEM private key content** (not a path), semantic same as above |

> **Port occupation is not a fatal error**: If the framework detects that the `port` is already occupied at startup, it will skip the routing server startup and issue a warning, **adapters and modules will still run normally** (only HTTP/WS/SSE routing and WebUI are unavailable). When troubleshooting "the robot can run but the WebUI cannot open," first confirm the port.

## Master System Configuration

The master system is used to identify the "framework master" account (such as the bot administrator). `master.users` supports three writing styles:

```toml
[ErisPulse.master]
# Style 1: Global master (effective on all platforms, including newly added platforms)
users = ["123456", "789012"]

# Style 2: Specify master only per platform (dict)
# users = { yunhu = ["123456"], telegram = ["789012"] }

# Style 3: Global + platform-specific coexistence—dict's global key is the global master bucket
# users = { global = ["123456"], yunhu = ["789012"] }
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| users | array / object | empty | Master account list. `list` style is global master (effective on all platforms); `dict` style specifies per platform (key is platform name, `global` key is the global master bucket), value is the master account list for that platform |

> **Regarding new platforms**: The `list` style and the `global` bucket in the `dict` are both "defined once, effective on all platforms," no need to modify the configuration for newly added platforms; platform-specific entries only take effect for platforms with the same name (including wildcard-tolerant matching). `master.add(None, uid)` persists to the `global` bucket, existing platform entries are unaffected.

Code checks via `master.is_master(event)` or `master.is_master(platform, user_id)` are performed each time, real-time reading of the configuration (supports hot reload, no restart needed):

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("Hello master")
```

### Determination Chain and Runtime Add/Remove

Master determination chain is **configuration master → runtime record → provider chain**:

```python
from ErisPulse.Core import master

master.is_master(event)                      # Determine from event
master.is_master("yunhu", "123")             # Explicit determination
master.add("yunhu", "123")                   # Add at runtime (default persistent; persist=False only in memory)
master.remove("yunhu", "123")                # Remove (default persistent)
master.list()                                # Aggregate: {"global": [...], "<platform>": [...]}
```

### Custom Identity Source (provider)

In addition to configuration, custom identity sources can be registered: `fn(platform, user_id) -> bool`, built-in identity sources (configuration + runtime record) are not matched, they are tried in sequence, and any provider that allows it is recognized as a master. Suitable for connecting adapter administrator interfaces, database roles, and other external identity systems.

Registration entry `master.provider` supports both decorator and function-based writing, and unregistration is unified through the unregistered function's `fn.unregister()`:

```python
from ErisPulse.Core import master

# Method 1: Decorator (persistent identity source, recommended)
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # Custom determination logic

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # Unregister when no longer needed

# Method 2: Function-based (register during module loading / unregister during unloading)
fn = master.provider(admin_provider)
fn.unregister()
```

> Provider exceptions are caught and skipped, not blocking the identity determination chain. Bound instance methods cannot be attached with `unregister`, for scenarios requiring paired registration/unregistration, use **module-level functions**.

### User Priority: Master's Effective Scope Decided by User

The `master=True` of a command is only a **developer's default**: the user can override it by setting `ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false` in the [Unified Event Override Configuration](#unified-event-override-configuration-eventoverrides), and the user's explicit configuration takes effect.

## Logging Configuration

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # Explicit log file list (mutually exclusive with log_dir, higher priority)
log_dir = "logs"                  # Log output directory (automatically created). When set, automatically segments and rotates logs into the `erispulse.log` file in the directory according to `log_rotation`; mutually exclusive with `log_files`, `log_files` takes precedence
log_rotation = "size"         # Segmentation method: "size" / "date" / "none"
log_max_size_mb = 10          # Single file size limit (MB) for size mode (MB), exceeding will rotate to `.1`/`.2` backup
log_backup_count = 5          # Number of historical log files to retain, oldest backups beyond this are automatically deleted
log_rotation_when = "midnight"  # Date mode rotation period: S/M/H/D/midnight
memory_limit = 1000             # Number of log entries per module in memory (0 = turn off memory log copy)
total_memory_limit = 5000       # Total number of log entries in memory for all modules (0 = unlimited). When exceeded, oldest records are discarded according to rotation strategy (prioritizing modules with the most entries), independent of the per-module `memory_limit`)
exclude_levels = ["EVENT"]
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| level | string | INFO | Log level: TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL (TRACE is the lowest level, outputs detailed debugging information) |
| format | string | rich | Log output format: `rich` (colored, default), `plain` (plain text without color, suitable for log collection/pipeline redirection), `json` (JSON structured, suitable for ELK, etc.) |
| log_files | array | empty | List of log output files (explicit path, no segmentation) |
| log_dir | string | "logs" | Directory for log output (automatically created). When set, writes to `erispulse.log` in the directory and automatically segments according to `log_rotation`; mutually exclusive with `log_files`, `log_files` takes precedence |
| log_rotation | string | size | Segmentation method: `size` (by size), `date` (by time), `none` (no segmentation) |
| log_max_size_mb | float | 10 | Single file size limit (MB) for size mode, exceeding will rotate to `.1`/`.2` backup |
| log_backup_count | integer | 5 | Number of historical log files to retain, exceeding the oldest backups are automatically deleted |
| log_rotation_when | string | midnight | Date mode rotation period: `S`/`M`/`H`/`D`/`midnight` (default midnight) |
| memory_limit | integer | 1000 | Number of log entries in memory per module; `0` means turn off memory log copy (no longer write to memory, existing records are retained) |
| total_memory_limit | integer | 5000 | Total number of log entries in memory for all modules; `0` means unlimited. When exceeded, oldest records are discarded according to rotation strategy (prioritizing modules with the most entries), independent of the per-module `memory_limit`) |
| exclude_levels | array | empty | Levels to suppress. Logs of suppressed levels are **completely discarded** (not written to memory, not pushed to dashboard subscribers, not printed, not written to file). Supports hot reload |

You can also dynamically switch at runtime:

```python
from ErisPulse.Core import logger

# Segmentation by size: single file 10MB, retain 5 copies
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# Segmentation by time: rotate daily at midnight, retain 7 copies
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` and segmentation-related configurations require ErisPulse **2.8.0+**.

> **Privacy Protection**: Message content is recorded at the **EVENT** level (value 21). Setting `exclude_levels = ["EVENT"]` allows the backend (such as the Dashboard log panel) to not see message content in each group/private chat, while not affecting other levels of logs.

In addition to configuration files (supporting hot reload), you can also switch equivalent capabilities at runtime—for example, for `/privacy on|off`-like management commands, there is no need to write configuration:

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # Runtime suppression of a level (same semantic as exclude_levels configuration)
logger.allow_level("EVENT")          # Restore that level
logger.list_excluded_levels()        # View currently suppressed levels
logger.set_format("json")            # Output switches to JSON line protocol (same effect as format configuration key)
```

> [!NOTE]
> The `exclude_levels` feature requires ErisPulse **2.8.0+**.

## Framework Configuration

```toml
[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| enable_lazy_loading | boolean | true | Whether to enable module lazy loading |
| uninit_timeout | integer | 30 | Graceful shutdown timeout (seconds), exceeding will force termination. 0 means no timeout |
| strict_mode | integer | 0 | Strict mode level, see the "Strict Mode" explanation below |
| handler_max_concurrency | integer | 64 | Maximum concurrent Task count for event handlers, increasing allows higher throughput but increases memory usage |
| handler_queue_max_pending | integer | 4096 | Event burst queue backpressure: maximum pending handler Task count per platform, exceeding will discard new event handler Tasks directly and log a WARNING (discard count can be checked in troubleshooting); `0` means unlimited |
| offline_bot_expiry | integer | 3600 | Automatic expiration time (seconds) for offline Bot records, 0 means never expire |
| plugins_dir | string / list | "plugins" | Local plugin folder (relative to project root); new/removed/modified plugin files will be automatically discovered by the hot reload watcher |
| watch_ignore_dirs | list | built-in list | Directories to ignore for hot reload file monitoring (`.venv`/`.git`/`__pycache__` etc.); non-empty list **replaces** the built-in list, `[]` means no directory is ignored |
| watch_include_plugin_dirs | boolean | true | Whether `epsdk run --reload` gives the plugin directory to the plugin hot reload watcher for precise handling (single module reload), and excludes it from full monitoring |
| event_dedupe | boolean | true | Event idempotency deduplication: duplicate delivery of the same event ID (re-delivery from connection layer/re-sending from gateway) is only distributed once |
| cross_account_policy | string | "off" | Cross-account duplicate handling policy: when the same physical message arrives through multiple accounts, the processing—`off` does not associate (events are distributed as usual, default); `mark` injects the top-level `multi_receipt` field (pointing to the first handled event) after the duplicate is marked and distributed as usual, modules read this field to decide; `drop` drops the duplicate at the distribution entry (framework-level deduplication, modules are unaware). Receipts that match the receiving account itself (e.g., `user_id` / `account_id`) are not associated (at-mention privilege retained); the policy supports hot reload, changes take effect immediately |
| session_accounts | table | {} | Session account binding: `{"platform_name": {"session_id": "account_bot_id"}}`, binding a session only distributes to the assigned account, other account duplicates are discarded (independent of `cross_account_policy`, effective as soon as configured; at-mention privilege retained). Session ID is recommended to use the `"group:123"` prefix format (isolating same numeric private chat sessions), bare key `"123"` is compatible with all session types; configuration is read in real time, hot reload takes effect |
| memory_tracing | boolean | false | Memory tracing (tracemalloc): enables `/metrics` and memory snapshots to output traced memory and top allocation points, no longer misuses RSS; about 2x CPU overhead for allocation paths—enable for troubleshooting, turn off for normal operation; hot reload takes effect on the next active GC round |
| handler_slow_threshold | number | 10 | Slow log threshold (seconds): single event handler/lifecycle hook execution exceeding this duration logs a WARNING (wait_reply waiting time is not counted), does not interrupt execution; hot reload takes effect |
| cross_receipt_window | number | 3 | Cross-account duplicate handling window (seconds): same platform + same session + same sender + same content within the window again arriving (regardless of which `self_id`) is considered a duplicate of the same physical message, used for `cross_account_policy` association/discard; hot reload takes effect |
| txn_begin_timeout | number | 30 | Storage transaction begin timeout (seconds): exceeding this duration without obtaining a transaction connection or write lock releases the acquired connection and throws a `StorageOperationError` (inner is SQLite `busy_timeout`); hot reload takes effect |
| txn_commit_timeout | number | 30 | Storage transaction commit/rollback timeout (seconds): when the connection is half-dead (TCP not disconnected, no read timeout), commit hangs for the upper limit, timeout switches to `StorageOperationError` and releases the connection; hot reload takes effect |
| txn_slow_warn | number | 3 | Long transaction lock warning threshold (seconds): transactions holding locks exceeding this duration output a warning and attach the opening position, observed only, not interrupted; hot reload takes effect |
| sync_warn_cooldown | number | 60 | "Storage synchronous API called in asynchronous context" warning summary window (seconds): cumulative counts by call point, each window outputs a summary (total count and Top call point); `framework.strict.sync_in_async = true` does not summarize, directly throws `StrictModeError`; hot reload takes effect |
| sync_in_async_bridge_wait | number | 10 | Bridge waiting upper limit (seconds) when synchronous storage API is called in asynchronous context: exceeding cancels the bridge task and returns `None`/`False` (pure synchronous thread is not limited); `0` means no limit; hot reload takes effect |

Session account binding example (recommended prefix key format):

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### Auto-Reload Configuration for Installed Release (auto_reload)

Monitor the source distribution files of loaded modules/adapters, automatically reload corresponding components after pip upgrade or modification of package files. After initialization, you can also call `await sdk.enable_hot_reload()` (explicitly pass parameters to override configuration; returns `False` if already enabled, disable first `await sdk.disable_hot_reload()` then enable to change parameters).

```toml
[ErisPulse.framework.auto_reload]
enabled = false
interval = 2.0
allow = []
deny = []
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| enabled | boolean | false | Automatically enable hot reload monitoring at initialization: `true` enables `init` according to `interval` / `allow` / `deny` |
| interval | number | 2.0 | Polling interval (seconds), effective for both local plugin and release monitoring: quick scan of mtime/size, only calculate sha256 on hit |
| allow | list | [] | Monitoring whitelist: component name or release name, supports glob; empty means all loaded components except `deny` |
| deny | list | [] | Monitoring blacklist: takes precedence over `allow`, components/releases in the list are not monitored |

- Only monitors components installed via entry-points (with release information); components registered at runtime are not monitored, changes in the local plugin directory are handled by `plugins_dir` file monitoring
- Reload failure does not roll back the signature snapshot—file changes naturally retry, failures are logged as warnings
- Polling is a local file scan, no network requests are generated; this section is read at initialization, changes require a restart to take effect

### Active GC Configuration

After SDK initialization, an active GC background task is started, periodically executing Python GC and internal resource cleanup (such as offline Bot cleanup). All parameters support hot reload, and the task is immediately restarted when changes occur.

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | GC interval (seconds), supports decimals. 0 means disable active GC |
| proactive_gc_generation | integer | 0 | Regular round GC generation (0/1/2, clamped to 0..2). Note that `gc.collect(2)` is equivalent to a full GC, default 0 keeps it lightweight; deep GC is triggered periodically by `proactive_gc_full_every` |
| proactive_gc_full_every | integer | 20 | Full GC every N rounds, 0 means disable periodic full GC. Full GC is constrained by the `proactive_gc_memory_growth_mb` threshold |
| proactive_gc_memory_growth_mb | integer | 32 | Full GC memory growth threshold (MB): compared to the last full GC's memory baseline (prefer tracemalloc, otherwise RSS), only executed if the growth reaches this value. 0 means no threshold |
| proactive_gc_idle_only | boolean | false | When enabled, skip Python GC during event bursts (when there are unfinished pending handlers), avoiding pauses and message processing competition; internal resource cleanup is unaffected |
| proactive_gc_gen0_min | integer | 500 | Regular round trigger GC when gen0 garbage amount is below this value: `gc.get_count()[0]` below this value is skipped directly (empty round is nearly zero cost). 0 means always perform GC |

> **2.7.1 Change**: The default `proactive_gc_generation` is adjusted from `2` to `0`, and `proactive_gc_full_every` is adjusted from `0` to `20`. Previously, `generation=2` meant a full GC every round; the new default maintains coverage while significantly reducing idle round overhead. Explicitly configured old values still behave as intended.

### Strict Mode

Strict mode controls the handling strategy for modules/adapters when they are not compliant or fail during the loading phase. Modern modules/adapters should inherit the corresponding base classes (`BaseModule`/`BaseAdapter`), components that do not inherit base classes affect the framework's context system and fallback cleanup, potentially causing resource leaks.

> **2.5.2 Change**: The default level is adjusted from `1` (skip) to `0` (lenient), to reduce loading issues for new users. Components that do not inherit base classes are still attempted to load with a warning, rather than being directly rejected. If you want to restore the old behavior, explicitly set `strict_mode = 1`.

| Level | Name | Behavior |
|------|------|------|
| 0 | Lenient (default) | Violations only warn, components that do not inherit base classes are still attempted to load (compatible with old components) |
| 1 | Strict-Skip | Reject components that do not inherit base classes and skip them, other normal startup |
| 2 | Strict-Fatal | Collect all violations and report them in one go, then terminate the entire startup |

In all levels, "loading/registration/initialization phase errors" such as component self-crashes are always skipped; the difference is:

- **0 → 1**: The only behavioral change is that "not inheriting base class" changes from "still loading" to "skipping."
- **1 → 2**: All violations (not inheriting base class, loading failure, registration failure, initialization failure, etc.) are upgraded to fatal, collected at the startup check point and reported in one go, then the startup is terminated.

#### Exception List

If certain components temporarily cannot migrate (for example, dependent on old modules), you can add them to the exception list. Components listed will be treated as lenient mode and continue loading even if they are non-compliant:

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> When a component is rejected by strict mode, the log will clearly indicate how to resume loading (add to the exception list or lower the level).

#### Integration with CLI

The pre-start self-check of `epsdk run` (configuration file parseability, completeness of component required configuration) follows this configuration by default: if it is not 0, the check fails and startup is rejected; if it is 0, warnings are issued and startup continues. You can also temporarily switch without modifying the configuration: `epsdk run --strict` will enable both self-check and strict level for this run (level only increases, propagated to the running process via `ERISPULSE_FRAMEWORK_STRICT_MODE` environment variable), `--no-strict` temporarily lowers to lenient mode and only warns.

## Storage Configuration

The storage engine supports three asynchronous backends, with **completely consistent APIs and one-click configuration switching**. SQLite is built-in; MySQL / PostgreSQL are provided by independent official backend packages since 2.13, `ErisPulse[mysql]` / `ErisPulse[postgres]` extras are retained as compatibility entries:

| Backend | Driver | Installation | Features |
|------|------|------|------|
| SQLite (default) | aiosqlite | Built-in (built-in) | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL` (or `pip install ErisPulse[mysql]`) | Existing MySQL infrastructure, multi-instance shared |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres` (or `pip install ErisPulse[postgres]`) | Strong transaction capability, high concurrency |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # Only for SQLite: use the global database in the package data/config.db

[ErisPulse.storage.sqlite]     # Only effective when backend = "sqlite"
journal_mode = "WAL"           # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # Write lock wait upper limit (milliseconds, PRAGMA busy_timeout)

[ErisPulse.storage.mysql]      # Effective when backend = "mysql" (requires installing ErisPulse-Storage-MySQL)
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # Effective when backend = "postgres" (requires installing ErisPulse-Storage-Postgres)
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

The configuration items for each backend are declared by the backend itself; unconfigured items take the default value; connection parameters are explained in detail in [Storage Backends](../advanced/storage-backends.md#connection-parameters).

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| backend | string | sqlite | Storage backend registration name: built-in `sqlite`; `mysql` / `postgres` after installing the corresponding independent package are available; or installed external storage backend. Switching requires no code changes; pointing to an uninstalled backend clearly reports an error, not silently falls back to sqlite |
| use_global_db | boolean | false | Only for SQLite: whether to use the global database in the package rather than the project's independent database |
| storage.sqlite.journal_mode | string | WAL | Only for SQLite: journal mode (case-insensitive), `WAL` supports concurrent read and write; other values and risks see [Storage Backends](../advanced/storage-backends.md#connection-parameters) |
| storage.sqlite.synchronous_mode | string | NORMAL | Only for SQLite: synchronous level (case-insensitive), `NORMAL` balances speed and safety |
| storage.sqlite.busy_timeout | int | 5000 | Only for SQLite: write lock wait upper limit (milliseconds, PRAGMA busy_timeout); increasing extends the patience of write lock queuing, changes require a restart to take effect |
| storage.mysql.* | table | see above | MySQL connection parameters (host / port / user / password / database / charset / pool_min / pool_max); requires installing ErisPulse-Storage-MySQL |
| storage.postgres.* | table | see above | PostgreSQL connection parameters (host / port / user / password / database / pool_min / pool_max); requires installing ErisPulse-Storage-Postgres |

Environment variables are also supported for overriding (Docker / 12-factor): `ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`.

> [!TIP]
> - Connection parameter changes require a restart of the framework to take effect; immediate exponential backoff retry occurs for transient connection pool creation failures
> - Users who have used mysql / postgres and upgraded to 2.13 need to install the corresponding independent package (or via extras), configuration values remain unchanged
> - Use a verification script to check before switching backends: `python tests/devs/test_storage_backend_verify.py --backend mysql`
> - Complete explanations of transaction / dialect differences / custom backends see [Storage Backends](../advanced/storage-backends.md)

## File Resource Configuration (file)

The framework's default backend for OneBot12 file model (`upload_file` / `get_file`) (`sdk.file`, built-in local backend):

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
cleanup_interval = 3600
inbound_pin = false
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| enabled | boolean | true | Framework's default file backend global switch (false means file actions return to adapter pass-through) |
| dir | string | config/files | Local backend storage directory (content-addressable sha256 deduplication; relative to project root) |
| quota_mb | int | 512 | Directory capacity limit (MB, 0 = unlimited; exceeding is eliminated by the least recently accessed) |
| max_file_mb | float | 64.0 | Single file size limit (MB, 0 = unlimited; exceeding is rejected to store, preventing large attachments / large media from instantly filling the quota) |
| ttl_hours | int | 168 | File expiration time (hours, calculated from the last access; 0 = never expire, lazy cleanup) |
| cleanup_interval | float | 3600.0 | Background periodic cleanup interval (seconds, 0 = turn off periodic cleanup; lazy cleanup still triggered by file operations) |
| inbound_pin | boolean | false | Inbound media arrival pre-fetch (during event construction, parse all media segments in the background and store them in the framework file backend, issuing `ep:` file_id; default off, off means parsing on demand during `event.get_files()` / `event.get_file()` consumption) |

> - The file_id issued by the framework is like `ep:<sha256>` (same content same id); file_id with `ep:` prefix is parsed by the framework, platform-native id is parsed by the adapter that generated it
> - File actions first pass through the adapter; if the adapter returns `10002`, the framework falls back, native implementation returns success and is passed through as usual (no capability declaration marker required)
> - Each value is read at every file operation, hot reload takes effect immediately; after `dir` changes, existing files do not migrate with the configuration
> - Action contract and return codes see [API Action Standard §3.5](../standards/api-action-spec.md)

## Web Service and Routing Configuration

Web server and routing ([ErisPulse.server] / [ErisPulse.router]) complete configuration items—host / port / auto_start / ssl, CORS and security headers ([router.cors.*] / [router.security.*], changes require restart), interface rate limiting ([router.rate_limit.*], `rate_limit_trust_proxy` determines the rate limiting key based on proxy header or peer address, be sure to check when reverse proxy deployment)—see [Routing System](../advanced/router.md) and [Deployment Guide](deployment.md).

## Interaction Session Configuration

Interaction session configuration parameters ( [ErisPulse.interaction] , including `checkpoint_ttl` for session checkpoint expiration) see [Conversation Multi-turn Dialogue](../advanced/conversation.md) and [Interaction Session System](../advanced/interaction.md).

## Event Configuration

### Command Configuration

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| prefix | string | / | Command prefix |
| case_sensitive | boolean | true | Whether to distinguish case (e.g., `/Help` and `/help` are different commands) |
| allow_space_prefix | boolean | false | Whether to allow space as prefix |
| must_at_bot | boolean | false | Whether to require mentioning the bot to trigger the command (private chat is not restricted) |
| ignore_other_mentions | boolean | true | Whether to ignore commands if the message starts with mentioning other accounts, only looking at the beginning of the message (the mention segment before the first text segment): `@InstanceB /help` does not trigger this instance, while `/ban @someone` (where `@` is used as a command parameter) is not affected. The determination of the current account uses `self.user_id` and `self.account_id` two identities; the mention collection only contains mention segments with `user_id` (broadcast mentions like `@everyone` are not counted), messages that are not mentioned or mention the current account are matched as usual; if the event does not carry the `self` field (adapter does not produce), no judgment is made, and it remains allowed; private chat is not restricted |

### Message Configuration

```toml
[ErisPulse.event.message]
ignore_self = true
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| ignore_self | boolean | true | Whether to ignore messages from the robot itself |

> Event deduplication has three layers, each managing a different type of duplication: `event_dedupe` (framework, duplicate delivery of the same event ID) → `ignore_self` (this section, messages from the robot itself) → `cross_account_policy` (framework, duplicate content-level copies from multiple accounts). The layered responsibilities are detailed in [Adapter Core Concepts](../developer-guide/adapters/core-concepts.md).

## Session Inbox Configuration (transcript)

```toml
[ErisPulse.transcript]
enabled = true
max_per_session = 50
ttl_hours = 168.0
self_echo = "bot"
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| enabled | boolean | true | Whether to automatically record inbound/outbound messages (turning off stops writing, historical records are still queryable) |
| max_per_session | int | 50 | Number of entries retained per session (0 = turn off session trimming) |
| ttl_hours | float | 168.0 | Global retention duration (hours, 0 = never clean up) |
| self_echo | string | bot | Inbound bot echo (if `self.user_id == user_id`, such as OneBot `report-self-message`) handling: `bot` = record as bot and mark `meta.self_echo`; `skip` = do not record; `user` = record as user (old behavior) |

> The risks and audits of retention policies are detailed in [Session Inbox](../advanced/transcript.md); attribution fields (`sender` / `meta`) and outbound ownership (`meta.module`) are also detailed in this document.

## Event Log Configuration (records)

```toml
[ErisPulse.records]
enabled = true
api = true
connection = true
events = true
meta_events = false
max_rows = 5000
ttl_hours = 72.0
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| enabled | boolean | true | Event log master switch (turning off stops API/connection/events from writing to the database) |
| api | boolean | true | Adapter API call records (actions/status/time/desensitized parameter summary) |
| connection | boolean | true | Connection status records (adapter and bot online/offline, WebSocket connection disconnect) |
| events | boolean | true | Inbound non-message event records (notice/request, etc.; message content in inbox) |
| meta_events | boolean | false | Meta heartbeat event archiving (large volume, default off) |
| max_rows | int | 5000 | Total number of rows to retain (keep the latest; 0 = do not trim by row count) |
| ttl_hours | float | 72.0 | Global expiration duration (hours, 0 = never expire) |

> Table structure, desensitization contract, and panel timeline integration are detailed in [Event Log](../advanced/records.md).

## Internationalization Configuration

```toml
[ErisPulse.i18n]
language = "auto"
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| language | string | auto | Framework built-in text display language. Set to `auto` to automatically detect system language, or set to a specific code: `zh-CN`, `zh-TW`, `en`, `ja`, `ru` |

## Module Configuration

Each module can define its own configuration in the configuration file:

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

In the module, read and write configuration:

```python
from ErisPulse import sdk

# Read configuration
config = sdk.config.getConfig("MyModule", {})
api_url = config.get("api_url", "https://default.api.com")

# Write configuration at runtime (delayed save)
sdk.config.setConfig("MyModule.timeout", 60)

# Immediately save to file
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` defaults to delayed write (batched save every ~5 seconds), set `immediate=True` to save immediately. Configuration changes trigger the `config.set` lifecycle event.

## Scope Configuration (scope)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope declares "**what scope it applies to**"—which modules are available in what platform/Bot/session (① module dimension), whether events are received for which user/group/Bot/adapter (② identity dimension), and which outbound calls modules can initiate (③ outbound dimension):

```toml
[ErisPulse.scope]
default_allow = true        # Global default (false = implicit deny strict mode; does not affect outbound dimension)
cache_size = 1024           # LRU cache size

# ① Module dimension (priority: session > Bot > platform; entries support exact/glob/re: regex)
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# Sub-level binding with merge=true merges with lower priority level (default overall override)
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② Identity dimension (priority: user > session > Bot > adapter; only allow or deny per level)
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # All events from this platform are discarded at entry
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # User keys support glob/re: regex
deny = ["u_bad", "spam_*"]

# ③ Outbound dimension (default all allowed; rules are inline tables, entries support exact/glob/re: regex)
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # Deny all sending
api = { allow = ["get_*"] }               # Only allow query-type standard APIs
request = { deny = true }                 # Deny processing requests
```

| Configuration Item | Type | Description |
|---------|------|------|
| `scope.default_allow` | boolean | Global default: allow/deny for modules/identity not matched by rules (true) |
| `scope.cache_size` | integer | LRU cache size (default 1024) |
| `scope.platforms / bots / sessions` | table | ① Module three-level binding: `{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② Identity four-level binding: `{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ Outbound rules: `{allow=[...], deny=true|[...]}` (actions are send/api/request) |

> Detailed explanation and runtime API (dimensional `sdk.scope.set_module()` / `set_identity()` / `set_action()`, determination `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`, and dictionary-style fallback `get()` / `set()` / `delete()`) are detailed in [Scope (scope)](../advanced/scope.md).

## Unified Event Override Configuration (event.overrides)

Unified override system: override any module handler's behavior by **event type**, without modifying module code. OneBot12 standard types (meta/message/notice/request) and extended types (command) each have their own configurable parameters:

```toml
[ErisPulse.event.overrides]

# message: text trigger conditions (AND with code-side conditions)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice/request/meta: detail_type whitelist (entries support exact/glob/re: regex)
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command (extended type): implement parameter override (user priority; disable via acl)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # Override to only framework master (false opens developer's master restriction)
hidden = true               # Hide in help list
aliases = ["rs"]            #生效别名

# acl (command exclusive): command user whitelist/blacklist (command name and user identifier entries support exact/glob/re: regex)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # User identifier "platform:user_id", glob like onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACL default: commands without ACL configuration are allowed (true) / strictly denied (false)
acl_default_allow = true
```

| Configuration Item | Type | Description |
|---------|------|------|
| `event.overrides.message.<module>` | table | Text condition: `{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | Module-level parameter override (e.g., `hidden = true`) |
| `event.overrides.command.<module>.<command>` | table | Command-level override (command-level priority) |
| `event.overrides.acl.<command name>` | table | User whitelist/blacklist: `{allow=[...], deny=[...]}` (user identifier entries support exact/glob/re: regex) |
| `event.overrides.acl_default_allow` | boolean | ACL default: commands without ACL configuration are allowed (true) / strictly denied (false) |

> Runtime API (after `from ErisPulse.Core.Event import overrides`, call `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` by type sub-namespace, or access via `sdk.Event.overrides`) see [Event Handling Introduction · Event Override](../getting-started/event-handling.md#event-override-does-not-modify-module-code-override-behavior-of-any-event-type).

## Next Steps

- **Continue along the L1 path**: Next article [Error Handling](../advanced/errors.md), learn to write error handling that does not drag down the framework
- **Don't want to write TOML manually**: Use `epsdk config` interactive wizard to fill in declarative configuration items, see [CLI Command Reference · config](cli-reference.md#config)
- **Don't want to modify configuration files during deployment**: Use environment variables to override configuration items, combined with [Deployment Guide](deployment.md)'s Docker usage