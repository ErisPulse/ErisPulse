# Configuration File Documentation

> [!NOTE]
> **L1 Core Reading** — One of the five core documents in the "Reading Path" on the homepage, essential for module development.

> This document covers the framework's own configuration file `config/config.toml`: what each section manages, which settings support hot reload, and how to override with environment variables. For third-party module configuration items, refer to the module's own documentation.

ErisPulse uses a TOML-formatted configuration file `config/config.toml` to manage project configurations.

## Configuration File Location

The configuration file is located in the `config/` folder at the project root:

```
project/
├── config/
│   └── config.toml
├── main.py
```

### Multi-Instance Notes and Lock File

When the framework starts, it creates a `config.lock` lock file in the project root's runtime state directory **`.erispulse/`** and holds it until the process exits (used to detect multiple instances sharing the configuration directory; in versions 2.10 and earlier, the `.erispulse_config.lock` file in the `config/` directory will be automatically cleared on the first startup after upgrading). If the log shows a warning like "Detected that the configuration file may be in use by another ErisPulse instance," it means there are **two or more ErisPulse processes writing to the same configuration file** (typical scenario: multiple containers mounted with the same host `config/` directory) — concurrent writes will overwrite each other, so each instance should use a separate configuration directory.

### Sensitive Configuration Not in Repository

The configuration file contains sensitive information such as tokens (token / API key): the framework initialization and `epsdk init` will automatically generate a `.gitignore` in the `config/` directory (with only one line `*` — **all files in the directory are not included in the version repository, and the ignore file itself is also excluded**); existing `.gitignore` files will not be overwritten. The `.erispulse/` runtime state directory (instance lock, CLI runtime state files) is also local machine state, and the project template's `.gitignore` already ignores it by default.

## Configuration Loading Error Handling

When loading `config.toml`, the framework distinguishes three error states and provides **actionable diagnostic information** instead of silently falling back to default configurations:

| Error State | Trigger Condition | Framework Behavior |
|---------|---------|---------|
| File Missing | `config.toml` does not exist | Normal first startup, silently uses empty configuration (no warning) |
| TOML Syntax Error | File exists but format is invalid (e.g., missing quotes, unclosed parentheses) | Outputs **line/column number and reason for error**, and **retains last valid configuration to continue running** (changes in this file do not take effect) |
| Permission/Other Error | No read permission, IO error, etc. | Outputs **clear reason**, and **retains last valid configuration to continue running** |

> **Note "last valid configuration" ≠ default configuration**: When the file is damaged, the framework uses the **last successfully parsed configuration before this startup** (if the file is damaged during a hot update, it uses the old value), rather than resetting all configuration items to factory defaults. When troubleshooting, do not assume "configuration has been reset."

For example, if you accidentally write the configuration as `port = 8000` (missing quotes for a string), the log will output something like:

```
[ERROR] [Config] Syntax error in configuration file config/config.toml (line 3, column 1): ...
[WARNING] [Config] Failed to read configuration file. Continuing with last valid configuration, changes in this file did not take effect — please fix and reload or restart
```

This allows you to immediately locate the issue at the **default INFO level**, rather than being confused about "why my changes didn't take effect."

> **Running and corrupting configuration file?** If you manually edit `config.toml` during robot operation and introduce a syntax error, the framework will output "Configuration file is corrupted (syntax error, line X), cannot merge and write — please fix the configuration file and restart" the next time it writes (instead of confusing "write failed"), and the configuration items to be written will be retained, not lost.

## Comment Retention and Minimal Disk Write

**Comments and key order in config.toml are fully retained after the framework writes**: Whether through code `setConfig()`, CLI configuration wizard save, or adapter/module first-generation configuration template, the framework only changes the involved keys, and your written comments and sorted order will not be erased or rearranged (based on the tomlclass lossless TOML engine, untouched content is preserved byte-for-byte, and the original CRLF/LF line endings are not changed).

The framework keeps disk writes minimal:

- **Framework default configurations are not automatically written**: `gc`, `scope`, `transcript`, etc., built-in defaults only reside in memory, and config.toml only contains keys you explicitly set, keeping it minimal. For a complete list of configurable items, refer to `config/config.full.example` in the project; copy and modify as needed (unconfigured items always use built-in defaults, behavior unchanged).
- **`config.full.example` is automatically maintained**: Whether or not `epsdk init` is executed, as long as the framework is started (`epsdk run` / `main.py`), `config/config.full.example` will be automatically generated if missing, with the framework's self-maintained marker at the file's beginning; when the generator content is updated (e.g., new configuration items, newly installed components), it will refresh once on startup; deleting or modifying the first line switches to manual takeover, and the framework no longer overwrites.
- **Adapter/module configuration templates**: First initialization saves a template with comments (field descriptions are comments); fields marked as `example` do not write to disk, only recorded in `config.full.example` for reference.
- **Declarative comment re-reading**: Comments in the configuration file are documentation itself — `ep doctor` and configuration validation failure messages will reference the field's comment in the file (even if you manually modified the comment, the message follows the file's current state), so you don't need to refer to the documentation to find the field meaning when reporting errors.

## Environment Variable Override

The framework supports overriding `ErisPulse.*` configuration items with environment variables (suitable for Docker / containerization / CI deployment, no need to modify `config.toml`).

Naming convention: Change the dot path `ErisPulse.<section>.<key>` to all uppercase, replace `.` with `_`, and add the `ERISPULSE_` prefix:

| Configuration Item | Environment Variable | Example Value |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

Behavior description:

- **Highest priority**: Environment variables override "configuration file" and "default values," automatically converting to the original value type (bool / int / float / comma-separated list / string)
- **Not persistent**: The override only takes effect at runtime and is not written back to `config.toml`
- **Supports hot reload**: After modifying environment variables during runtime, combined with configuration monitoring reload, it takes effect

```bash
# Docker deployment example: no need to modify config.toml, directly override port
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> Note: `ErisPulse.server.port` and other framework configurations accessed via `get_server_config()` and similar APIs are affected by environment variable overrides.

### Module Configuration Environment Variable Binding (2.9.0+)

Modules' own declarative configurations (`ConfigClass`) support field-level environment variable binding — declare `env` in `field(metadata=...)`:

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API key",
        "env": "MYMODULE_API_KEY",   # Environment variable binding
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

Behavior description:

- **Priority**: Environment variable > `config.toml` > declared default value (after configuration file hot reload, this priority remains)
- **Type conversion**: Environment variable values are automatically converted according to field annotations — `str` remains the same, `int` / `float` / `bool` (`true` / `1` / `yes` / `on`) are automatically converted, `list` / `dict` use JSON parsing; if conversion fails, ignore the override (fallback to configuration file / default value) and output a warning
- **Declare once, effective everywhere**: Configuration reading, hot reload, validation use the same pipeline; configuration panel Schema will mark the `env` name, and `config.toml` template comments will also prompt available environment variables (template does not write actual values of environment variables, to avoid leaks)
- **Fully compatible**: Fields without `env` declaration behave unchanged; directly instantiating ConfigClass (without framework configuration pipeline) is unaffected by environment variables

```bash
# Docker deployment example: no need to modify config.toml, directly inject module key
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **Configuration class vs model field which to choose?** Configuration class manages "how the module operates" (behavioral parameters, hot reload), ORM's `Field()` manages "what data the user generates" (database tables, queries). Both share the same constraint vocabulary and validator engine; see the comparison table in [Data Model Layer · When to use which declaration](../developer-guide/orm.md#when-to-use-which-declaration).

## Configuration Hot Reload

Since 2.7.0, the framework has provided **systematic support for configuration hot reload**. After external modification of `config.toml` (background watcher checks every 5 seconds), or after code calls `setConfig()`, each component automatically responds:

| Component | Hot Reloadable Configuration | Behavior |
|------|----------------|------|
| **Logger** | `logger.level` / `log_files` / `log_dir` (including segmentation parameters) / `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | Automatically reapplies (with change detection) |
| **Command System** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | Takes effect on the next message |
| **Adapter Concurrency** | `framework.handler_max_concurrency` | Invalidates cached semaphore, rebuilds with new value |
| **Proactive GC** | `framework.proactive_gc_*` | Configuration changes immediately restart GC tasks, supporting runtime adjustment/ disable/ re-enable |
| **Event Deduplication/ Cross-Account** | `framework.event_dedupe` / `cross_account_policy` | Lazy cache invalidates, next event reads new value |
| **Session-Account Binding** | `framework.session_accounts` | Reads each event in real time, changes take effect immediately |
| **Memory Tracing** | `framework.memory_tracing` | Next proactive GC round takes effect (tracemalloc cannot safely hot-reload frame count) |
| **Master System** | `master.users` | Each `is_master()` check reads in real time, no restart needed |
| **Module/Adapter Configuration** | Their own configuration items | Triggers `on_config_update(old, new)` callback |

**Configuration that requires restart** (cannot be safely hot-switched, warnings are output when changed "restart process required"):

| Configuration | Reason |
|------|------|
| `router.cors.*` / `router.security.*` | Middleware is written into FastAPI at service startup, cannot be safely hot-switched at runtime |
| `storage.use_global_db` | SQLite file handle is already open at runtime, switching paths is unsafe |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | Applied to connections via PRAGMA at connection establishment: new connections follow the new value, but already opened connections do not refresh with configuration |

> **Editing and saving errors midway?** If a transient syntax error occurs while editing `config.toml`, the framework will **retain the last valid configuration** and output diagnostic logs, not broadcast an empty configuration to all components (to avoid `on_config_update` receiving an empty value and mistakenly reverting to default).

### Internal Breakdown of Hot Reload Chain

"How does each component know when the configuration is changed?" — Behind this is a detection → reload → broadcast chain:

```mermaid
flowchart TD
    A["External edit config.toml"] --> B{"Who detects first?"}
    B -->|"Background watcher thread<br/>Polls mtime every 5 seconds"| C["_check_file_change determines change"]
    B -->|"Code reads configuration<br/>Cache exceeds 60 seconds"| C
    C --> D["_load_config re-parses TOML"]
    D --> E{"Parse successful?"}
    E -->|"No (syntax error)"| F["Retains last valid configuration<br/>Does not broadcast, logs diagnostic"]
    E -->|"Yes"| G["lifecycle.emit config.updated<br/>Carries old_config / new_config"]
    G --> H["Each component listener responds<br/>(logger / scope / command / GC ...）"]
```

**Two detection paths** (either one suffices, both can serve as fallback):

| Path | Mechanism | Trigger Timing |
|------|------|---------|
| Background watcher | Daemon thread `config-watcher` polls file `mtime` every **5 seconds** | Within 5 seconds after external file edit |
| Lazy detection | Any `getConfig()` read, if cache exceeds **60 seconds**, checks file first | Next time configuration is read |

> **Framework will not accidentally harm itself**: When `setConfig()` writes to disk, it records the "mtime written by itself," and the watcher excludes it when comparing, treating only **external edits** as changes.

**Two types of configuration change events**:

| Event | Trigger | Data | Typical Scenario |
|------|--------|------|---------|
| `config.set` | Code / Dashboard calls `setConfig()` | `{key, old_value, new_value}` | Single key write (template generation, status recording, runtime configuration change) |
| `config.updated` | External edit detected by watcher/lazy detection | `{old_config, new_config, config_file}` | Manually editing `config.toml` |

> `setConfig()` defaults to **delayed disk write** (merges multiple writes) after 5 seconds; `immediate=True` writes immediately. The watcher detects external modification and only updates the in-memory cache, **does not** write external changes back to the file.

**List of automatic responders** (both event types are usually subscribed, response content is consistent):

| Component | Listener | Response |
|------|------|------|
| Logger | `config.set` + `config.updated` | Reapplies level/file/directory segmentation/memory limit/format/ exclusion level (with change detection, no change means no action) |
| Scope | `config.updated` | Rebuilds scope binding cache |
| Command System | `config.updated` | Parses parameters for prefix/case sensitivity/space prefix/@bot must be mentioned/ignore other mentions, takes effect on next message |
| Adapter Concurrency | `config.set` + `config.updated` | Invalidates and rebuilds signal for `handler_max_concurrency` |
| Proactive GC | `config.set` + `config.updated` | Immediately restarts GC background task |
| Adapter | Routes to `on_config_update` | Each adapter's `on_config_update(old, new)` callback |
| Module | Routes to `on_config_update` | Each module's `on_config_update(old, new)` callback |
| Storage | `config.updated` | `use_global_db` change **only warns** (requires restart) |
| Router | `config.updated` | `cors.*` / `security.*` change **only warns** (requires restart) |

## Configuration Reading and Deletion API

### getAllConfig: Full Configuration Snapshot

Instead of directly reading private `_cache` (external reading of private attributes is not protected by version compatibility):

```python
config = sdk.config.getAllConfig()     # Deep copy snapshot, in-place modification does not affect framework state
config["ErisPulse"]["server"]["port"]
```

The view口径 is consistent with `getConfig`: both `setConfig` and `delete` changes are reflected, and the content strictly matches the file after delayed write.

### delConfig: Delete Configuration Key

`setConfig(key, None)` only sets the value to empty, but the key remains in the file; `delConfig` removes the key from the file:

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # Delayed write
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # Write immediately
```

- Supports dot-path keys; returns `False` if the key does not exist
- Writes follow the comment retention path, and the rest of the file content and order are unaffected
- Reuses `config.set` event broadcast (`new_value=None`): existing listeners for adapters/modules' `on_config_update` and other events can perceive the deletion without any code changes

## Complete Configuration Example

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users supports two writing methods (choose one):
#   Global master (effective for all platforms): users = ["123456", "789012"]
#   Master specified by platform: users = { yunhu = ["123456"], telegram = ["789012"] }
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
# In container / no file mounting scenarios, PEM content can be inlined (prioritized over certfile/keyfile paths)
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
| auto_start | boolean | true | Whether to automatically start the routing server in `sdk.init()`. Set to `false` to skip routing server startup (pure event/no WebUI scenario) |
| ssl_certfile | string | empty | SSL certificate file path |
| ssl_keyfile | string | empty | SSL private key file path |
| ssl_cert | string | empty | **Inlined PEM certificate content** (not a path). Prioritized over `ssl_certfile`/`ssl_keyfile` paths when used together with `ssl_key`; the framework temporarily writes and deletes the certificate context after building it |
| ssl_key | string | empty | **Inlined PEM private key content** (not a path), semantics same as above |

> **Port occupation is not a fatal error**: If the framework detects that the `port` is already occupied during startup, it will skip routing server startup and issue a warning, **adapters and modules will still run normally** (only HTTP/WS/SSE routing and WebUI will be unavailable). When troubleshooting "the robot can run but the WebUI cannot open," first confirm the port.

## Master System Configuration

The master system is used to identify the "framework master" account (such as the bot administrator). `master.users` supports three writing methods:

```toml
[ErisPulse.master]
# Method 1: Global master (effective for all platforms, including newly added platforms)
users = ["123456", "789012"]

# Method 2: Specify master only by platform (dict)
# users = { yunhu = ["123456"], telegram = ["789012"] }

# Method 3: Coexistence of global and platform-specific — dict's global key is the global master bucket
# users = { global = ["123456"], yunhu = ["789012"] }
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| users | array / object | empty | List of master account IDs. `list` form is global master (effective for all platforms); `dict` form specifies by platform (key is platform name, `global` key is global master bucket), value is the list of master account IDs for that platform |

> **Regarding new platforms**: Both `list` form and `dict`'s `global` bucket are "define once, effective for all platforms," no need to modify configuration for newly added platforms; platform-specific entries only take effect for platforms with the same name (including prefix/wildcard tolerant matching). `master.add(None, uid)` persists to the `global` bucket, existing platform entries are not affected.

In code, check via `master.is_master(event)` or `master.is_master(platform, user_id)`, each call reads the configuration in real time (supports hot reload, no restart needed):

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("Hello, Master")
```

### Decision Chain and Runtime Add/Remove

The master decision chain is **configuration master → runtime record → provider chain**:

```python
from ErisPulse.Core import master

master.is_master(event)                      # Determine from event
master.is_master("yunhu", "123")             # Explicit determination
master.add("yunhu", "123")                   # Add at runtime (default persists; persist=False only in memory)
master.remove("yunhu", "123")                # Remove (default persists)
master.list()                                # Aggregate: {"global": [...], "<platform>": [...]}
```

### Custom Identity Source (provider)

In addition to configuration, you can register a custom identity source: `fn(platform, user_id) -> bool`, and if the built-in identity sources (configuration + runtime records) do not match, they are tried in sequence, and if any provider allows, it is considered a master. Suitable for connecting to adapter administrator interfaces, database roles, and other external identity systems.

The registration entry `master.provider` supports both decorator and function-style writing; unregistration is unified through the unregistered function's `fn.unregister()`:

```python
from ErisPulse.Core import master

# Method 1: Decorator (persistent identity source, recommended)
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # Custom determination logic

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # Unregister when no longer needed

# Method 2: Function-style (register/unregister during module loading/unloading)
fn = master.provider(admin_provider)
fn.unregister()
```

> Provider exceptions are caught and skipped, not blocking the identity determination chain. Bound instance methods cannot attach `unregister`, for scenarios requiring paired registration/unregistration, use **module-level functions**.

### User Priority: Master Scope Decided by User

The `master=True` of commands is only a **developer default**: users can override or tighten/loosen it via
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false` (see [Unified Event Override Configuration](#unified-event-override-configuration-eventoverrides), user explicit configuration takes effect).

## Logging Configuration

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # Explicit log file list (mutually exclusive with log_dir, higher priority)
log_dir = "logs"                  # Log output directory (auto-created). Setting it automatically segments and rotates logs into `erispulse.log` in the directory, with `log_rotation` automatic segmentation; mutually exclusive with `log_files`, `log_files` takes precedence
log_rotation = "size"         # Segmentation method: "size" / "date" / "none"
log_max_size_mb = 10          # Single file size limit (MB) in size mode
log_backup_count = 5          # Number of historical log files to retain
log_rotation_when = "midnight"  # Date mode rotation cycle: S/M/H/D/midnight
memory_limit = 1000             # Maximum number of log entries per module in memory (0 = disable memory log copy)
total_memory_limit = 5000       # Total number of log entries in memory for all modules (0 = unlimited). When exceeded, old records are discarded according to the rotation strategy (prioritizing modules with the most entries), independent of the single module `memory_limit`)
exclude_levels = ["EVENT"]
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| level | string | INFO | Log level: TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL (TRACE is the lowest level, outputs detailed framework internal debugging information) |
| format | string | rich | Log output format: `rich` (colored, default), `plain` (plain text without color, suitable for log collection/pipeline redirection), `json` (JSON structured, suitable for ELK, etc.) |
| log_files | array | empty | List of log output files (explicit paths, no segmentation) |
| log_dir | string | "logs" | Log output directory (auto-created). Setting it writes to `erispulse.log` in the directory and automatically segments according to `log_rotation`. Mutually exclusive with `log_files`, `log_files` takes precedence |
| log_rotation | string | size | Segmentation method: `size` (by size) / `date` (by time) / `none` (no segmentation) |
| log_max_size_mb | float | 10 | Single file size limit (MB) in size mode, rotates to `.1`/`.2` backup when exceeded |
| log_backup_count | integer | 5 | Number of historical log files to retain, automatically deletes the oldest backups beyond this limit |
| log_rotation_when | string | midnight | Date mode rotation cycle: `S`/`M`/`H`/`D`/`midnight` (default at midnight) |
| memory_limit | integer | 1000 | Number of log entries saved in memory per module; `0` means disable memory log copy (no longer writes to memory, existing records are retained) |
| total_memory_limit | integer | 5000 | Total number of log entries in memory for all modules; `0` means unlimited. When exceeded, old records are discarded according to the rotation strategy (prioritizing modules with the most entries), independent of the single module `memory_limit`) |
| exclude_levels | array | empty | Levels to exclude. Log entries of excluded levels are **completely discarded** (not written to memory, not pushed to Dashboard and other subscribers, not printed, not written to file). Supports hot reload |

You can also dynamically switch at runtime:

```python
from ErisPulse.Core import logger

# Segment by size: single file 10MB, retain 5 copies
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# Segment by date: rotate daily at midnight, retain 7 copies
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` and related segmentation configurations require ErisPulse **2.8.0+**.

> **Privacy Protection**: Message sending and receiving content is logged at the **EVENT** level (value 21). Setting `exclude_levels = ["EVENT"]` prevents the backend (such as the Dashboard log panel) from seeing message content in each group/private chat, while not affecting other log levels.

In addition to configuration files (supporting hot reload), you can also switch equivalent capabilities at runtime with code — for `/privacy on|off`-like management commands, no need to write configuration:

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # Runtime block a level (same semantic as exclude_levels configuration)
logger.allow_level("EVENT")          # Restore the level
logger.list_excluded_levels()        # View current excluded levels
logger.set_format("json")            # Switch to JSON line protocol output (same effect as format configuration key)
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
| enable_lazy_loading | boolean | true | Whether to enable lazy loading of modules |
| uninit_timeout | integer | 30 | Graceful shutdown timeout (seconds), forcibly terminates after timeout. 0 means no timeout set |
| strict_mode | integer | 0 | Strict mode level, see "Strict Mode" below |
| handler_max_concurrency | integer | 64 | Maximum concurrent Task number for event handlers, increasing improves throughput but increases memory usage |
| handler_queue_max_pending | integer | 4096 | Event burst backpressure: maximum pending handler Task number per platform, discards new event handler Tasks and logs WARNING when exceeded (discard count can be checked in troubleshoot); `0` means unlimited |
| offline_bot_expiry | integer | 3600 | Automatic expiration time (seconds) for offline Bot records, 0 means never expires |
| plugins_dir | string / list | "plugins" | Local plugin folder (relative to project root); new/removed/modified plugin files are automatically discovered by the hot reload watcher |
| watch_ignore_dirs | list | built-in list | Directories ignored by hot reload file monitoring (`.venv`/`.git`/`__pycache__` etc.); non-empty list **replaces** the built-in list, `[]` means no directory is ignored |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` includes plugin directories in the precise plugin hot reload watcher (single module reload) and excludes them from full monitoring |
| event_dedupe | boolean | true | Event idempotency deduplication: duplicate delivery of the same event id (connection layer retransmit / gateway retransmit) is only distributed once |
| cross_account_policy | string | "off" | Cross-account duplicate handling policy: when the same physical message is received by multiple accounts in sequence, the processing — `off` does not associate (events are distributed as usual, default); `mark` injects the top-level `multi_receipt` field (pointing to the first accepted event) into the copy and distributes as usual, modules read the field to decide; `drop` directly discards copies at the distribution entrance (framework-level deduplication, modules are unaware). Mentions targeting the receiving account itself (`user_id` / `account_id`) are not associated (at-mention priority); the policy supports hot reload, changes take effect immediately |
| session_accounts | table | {} | Session account binding: `{"platform_name": {"session_id": "account_bot_id"}}`, binding a session to a unique account — only the bound account receives events, other account copies are discarded (independent of `cross_account_policy`, effective as soon as configured; at-mention priority is retained). Session ID is recommended in the format `"group:123"` (isolating same-number private chat sessions), bare key `"123"` is compatible with writing matching all session types; configuration is read in real time, hot reload takes effect |
| memory_tracing | boolean | false | Memory tracing (tracemalloc): enables traced memory and top allocation points in `/metrics` and memory snapshots, growth thresholds no longer use RSS; about 2x CPU overhead for allocation paths — enable for troubleshooting, disable by default; hot reload, effective on the next proactive GC round |

Session account binding example (recommended prefix key format):

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### Proactive GC Configuration

After SDK initialization, a proactive GC background task is started, periodically performing Python GC and internal resource cleanup (cleaning up offline Bot, etc.). All parameters support hot reload, and changes immediately restart the task.

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | Recycling interval (seconds), supports decimals. 0 means disable proactive GC |
| proactive_gc_generation | integer | 0 | Regular round recycling generation (0/1/2, clamped to 0..2). Note that `gc.collect(2)` is equivalent to full recycling, default 0 keeps it lightweight; deep recycling is triggered periodically by `proactive_gc_full_every` |
| proactive_gc_full_every | integer | 20 | Full recycling every N rounds, 0 means disable periodic full recycling. Full recycling is constrained by the `proactive_gc_memory_growth_mb` threshold |
| proactive_gc_memory_growth_mb | integer | 32 | Full recycling memory growth threshold (MB): compared to the memory baseline after the last full recycling (prioritizing tracemalloc, then RSS), full recycling is only performed if the growth reaches this value. 0 means no threshold |
| proactive_gc_idle_only | boolean | false | When enabled, skip Python GC during event bursts (pending handlers exist) to avoid pauses and message processing competition; internal resource recycling is unaffected |
| proactive_gc_gen0_min | integer | 500 | Minimum garbage count for regular round recycling: `gc.get_count()[0]` below this value directly skips (empty rounds nearly zero overhead). 0 means always recycle |

> **2.7.1 Change**: The default `proactive_gc_generation` is adjusted from `2` to `0`, and `proactive_gc_full_every` is adjusted from `0` to `20`. Previously `generation=2` meant full recycling every round; the new default maintains recycling coverage while significantly reducing idle round overhead. Explicitly configured old values still follow literal semantics.

### Strict Mode

Strict mode controls the handling strategy for modules/adapters that are non-compliant or fail during the loading phase. Modern modules/adapters should inherit corresponding base classes (`BaseModule`/`BaseAdapter`); components that do not inherit base classes affect the framework's context system and fallback cleanup, potentially causing resource leaks.

> **2.5.2 Change**: The default level is adjusted from `1` (skip) to `0` (lenient), to reduce loading issues for new users. Components that do not inherit base classes are still attempted to load with a warning, rather than being directly rejected. To restore old behavior, explicitly set `strict_mode = 1`.

| Level | Name | Behavior |
|------|------|------|
| 0 | Lenient (default) | Violations only warn, components that do not inherit base classes are still attempted to load (compatible with old components) |
| 1 | Strict-Skip | Reject components that do not inherit base classes and skip them, other components start normally |
| 2 | Strict-Fatal | Collect all violations and report them uniformly, then terminate the entire startup |

In all levels, component self-crashes during the loading/registration/initialization phase are always skipped; the difference is:

- **0 → 1**: The only behavioral change is that "not inheriting base class" changes from "still loading" to "skipping."
- **1 → 2**: All violations (not inheriting base class, loading failure, registration failure, initialization failure, etc.) are upgraded to fatal, collected at the startup check point and reported as a violation list before terminating.

#### Exception List

If certain components cannot migrate temporarily (e.g., dependent old modules), they can be added to the exception list. Components listed will be treated as lenient mode and continue loading even if non-compliant:

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> When a component is rejected by strict mode, the log will clearly indicate how to resume loading (add to the exception list or lower the level).

#### Integration with CLI

`epsdk run`'s pre-start self-check (config file parseability, completeness of component required configuration) follows this configuration by default: if not 0, check failure will refuse to start, 0 will only warn and continue. You can also temporarily switch without changing the configuration: `epsdk run --strict` will enable self-check and strict level this time (level only increases, transmitted to the running process via `ERISPULSE_FRAMEWORK_STRICT_MODE` environment variable), `--no-strict` temporarily lowers to lenient and only warns.

## Storage Configuration

Since 2.8.0, the storage engine supports three asynchronous backends, **with completely consistent APIs and one-click configuration switching**:

| Backend | Driver | Installation | Features |
|------|------|------|------|
| SQLite (default) | aiosqlite | Ready to use out of the box | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | Existing MySQL infrastructure, multi-instance sharing |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | Strong transaction capability, high concurrency |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # Only for SQLite: use the global database in the package instead of the project's independent database

[ErisPulse.storage.sqlite]     # Only effective when backend = "sqlite"
journal_mode = "WAL"           # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # Write lock wait limit (milliseconds, PRAGMA busy_timeout)

[ErisPulse.storage.mysql]      # Effective when backend = "mysql"
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # Effective when backend = "postgres"
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

The configuration items for each backend are declared by the backend itself, and missing items take default values; detailed connection parameters are described in [Storage Backends](../advanced/storage-backends.md#connection-parameters).

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| backend | string | sqlite | Storage backend registered name: built-in `sqlite` / `mysql` / `postgres`, or installed external storage backend; switching requires zero code changes |
| use_global_db | boolean | false | Only for SQLite: whether to use the global database in the package instead of the project's independent database |
| storage.sqlite.journal_mode | string | WAL | Only for SQLite: journal mode (case-insensitive), `WAL` supports concurrent read and write; other values and risks are described in [Storage Backends](../advanced/storage-backends.md#connection-parameters) |
| storage.sqlite.synchronous_mode | string | NORMAL | Only for SQLite: synchronous level (case-insensitive), `NORMAL` balances speed and safety |
| storage.sqlite.busy_timeout | int | 5000 | Only for SQLite: write lock wait limit (milliseconds, PRAGMA busy_timeout); increasing prolongs the patience for write lock queuing, changes require a restart to take effect |
| storage.mysql.* | table | see above | MySQL connection parameters (host / port / user / password / database / charset / pool_min / pool_max) |
| storage.postgres.* | table | see above | PostgreSQL connection parameters (host / port / user / password / database / pool_min / pool_max) |

Connection parameters can also be overridden by environment variables (Docker / 12-factor): `ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`.

> [!TIP]
> - Connection parameter changes require a restart of the framework to take effect; connection pool creation fails instantly and retries with exponential backoff
> - Before switching backends, use a verification script to check: `python tests/devs/test_storage_backend_verify.py --backend mysql`
> - Transaction / dialect differences / custom backends and full explanations are described in [Storage Backends](../advanced/storage-backends.md)

## Web Service and Routing Configuration

The complete configuration items for the web server and routing (`[ErisPulse.server]` / `[ErisPulse.router]`) — host / port / auto_start / ssl, CORS and security headers (`router.cors.*` / `router.security.*`, changes require a restart), interface rate limiting (`router.rate_limit.*`, `rate_limit_trust_proxy` determines whether rate limiting uses proxy headers or peer address as the rate limiting key, be sure to check when reverse proxy deployment) — are described in [Routing System](../advanced/router.md) and [Deployment Guide](deployment.md).

## Interaction Session Configuration

Parameters for interactive waiting / session mutual exclusion leases (`[ErisPulse.interaction]`, including `checkpoint_ttl` for the expiration time of conversation checkpoints) are described in [Conversation Multi-turn Dialogue](../advanced/conversation.md) and [Interaction Session System](../advanced/interaction.md).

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
| case_sensitive | boolean | true | Whether to distinguish case (whether `/Help` and `/help` are different commands) |
| allow_space_prefix | boolean | false | Whether to allow space as prefix |
| must_at_bot | boolean | false | Whether the command must be triggered by @ the bot (private chat is not restricted) |
| ignore_other_mentions | boolean | true | When the message starts with @ another account, it does not match the command, only looking at the message's beginning @ (the first text segment before the mention segment): `@InstanceB /help` does not trigger this instance, while `/ban @someone` which treats @ as a command parameter is not affected. The determination of the current account uses `self.user_id` and `self.account_id`; the mention set only contains mention segments with `user_id` (broadcast mentions like `@all` are not counted), messages that do not mention or mention the current account are matched as usual; when the event does not carry the `self` field (adapter does not produce it), no determination is made, and it is allowed; private chat is not restricted |

### Message Configuration

```toml
[ErisPulse.event.message]
ignore_self = true
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| ignore_self | boolean | true | Whether to ignore the robot's own messages |

> Event deduplication has three layers, each handling a different type of duplication: `event_dedupe` (framework, duplicate delivery of the same event id) → `ignore_self` (this section, the robot's own messages) → `cross_account_policy` (framework, duplicate content-level copies from multiple accounts). The layered responsibilities are detailed in [Adapter Core Concepts](../developer-guide/adapters/core-concepts.md).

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
| enabled | boolean | true | Whether to automatically record incoming/outgoing messages (stopping writing after disabling, historical data still queryable) |
| max_per_session | int | 50 | Number of entries retained per session (0 = disable session trimming) |
| ttl_hours | float | 168.0 | Global retention duration (hours, 0 = never clean up) |
| self_echo | string | bot | Incoming bot echo (when `self.user_id == user_id`, such as OneBot `report-self-message`) handling: `bot` = record as bot and mark `meta.self_echo`; `skip` = do not record; `user` = record as user (old behavior) |

> The risks and audit of retention policies are described in [Session Inbox](../advanced/transcript.md); attribution fields (`sender` / `meta`) and outbound ownership (`meta.module`) are also described in that document.

## Event Records Configuration (records)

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
| enabled | boolean | true | Event records master switch (after disabling, API / connection / inbound event records are not written to the database) |
| api | boolean | true | Adapter API call records (actions / status / time / masked parameter summary) |
| connection | boolean | true | Connection status records (adapter and bot online/offline, WebSocket connection disconnect) |
| events | boolean | true | Inbound non-message event records (notice / request, etc.; message content in the inbox) |
| meta_events | boolean | false | Meta heartbeat event archiving (large volume, default off) |
| max_rows | int | 5000 | Global retention row limit (keep the latest; 0 = do not trim by row count) |
| ttl_hours | float | 72.0 | Global expiration duration (hours, 0 = never expire) |

> Table structure, masking contract, and panel timeline integration are described in [Event Records](../advanced/records.md).

## Internationalization Configuration

```toml
[ErisPulse.i18n]
language = "auto"
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| language | string | auto | The display language for framework built-in text. Set to `auto` to automatically detect the system language, or set to a specific code: `zh-CN`, `zh-TW`, `en`, `ja`, `ru` |

## Module Configuration

Each module can define its own configuration in the configuration file:

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

In the module, read and write the configuration:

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

> `setConfig` defaults to delayed writing (approximately every 5 seconds batched to file), setting `immediate=True` immediately persists. Configuration changes trigger the `config.set` lifecycle event.

## Scope Configuration (scope)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope declares "the scope of effect" — which modules are available in what platform / Bot / session (① module dimension), whether events are received in what user / group / Bot / adapter (② identity dimension), and which outbound calls a module can initiate (③ outbound dimension):

```toml
[ErisPulse.scope]
default_allow = true        # Global default (false = implicit deny strict mode; does not affect outbound dimension)
cache_size = 1024           # LRU cache size

# ① Module dimension (priority: session > Bot > platform; entries support exact / glob / re: regex)
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# Sub-level binding with merge = true merges with lower priority entries (default overall overwrite)
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② Identity dimension (priority: user > session > Bot > adapter; only allow or deny one per level)
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # All events from this platform are discarded at the entry

[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # User keys support glob / re: regex
deny = ["u_bad", "spam_*"]

# ③ Outbound dimension (default all allowed; rules are inline tables, entries support exact / glob / re: regex)
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # Completely deny sending
api = { allow = ["get_*"] }               # Only allow standard query APIs
request = { deny = true }                 # Deny processing requests
```

| Configuration Item | Type | Description |
|---------|------|------|
| `scope.default_allow` | boolean | Global default: allow or deny for modules/identity not matched by rules (`true`) |
| `scope.cache_size` | integer | LRU cache size (default 1024) |
| `scope.platforms / bots / sessions` | table | ① Module tiered binding: `{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② Identity tiered binding: `{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ Outbound rules: `{allow=[...], deny=true|[...]}` (actions are send / api / request) |

> Detailed explanation and runtime API (dimensional `sdk.scope.set_module()` / `set_identity()` / `set_action()`, determination `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`, and dictionary-style fallback `get()` / `set()` / `delete()`) are described in [Scope](../advanced/scope.md).

## Unified Event Override Configuration (event.overrides)

Unified override system: override any module handler behavior by **event type**, without modifying module code. OneBot12 standard types (meta / message / notice / request) and extended types (command) each have their own overridable parameters:

```toml
[ErisPulse.event.overrides]

# message: text trigger conditions (AND with code-side conditions)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta: detail_type whitelist (entries support exact / glob / re: regex)
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command (extended type): implement parameter override (user priority; disable via acl deny)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # Override to only allow framework master (false opens developer's master restriction)
hidden = true               # Hide in help list
aliases = ["rs"]            # Effective alias

# acl (command-specific): command user allow/deny lists (command names support glob / re: regex, exact keys take precedence)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]  # User identifier "platform:user_id"
deny = ["onebot11:u_bad"]

# ACL default: commands without ACL configuration are allowed (true) / strictly denied (false)
acl_default_allow = true
```

| Configuration Item | Type | Description |
|---------|------|------|
| `event.overrides.message.<module>` | table | Text condition: `{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | Module-level parameter override (scalar values like `hidden = true`) |
| `event.overrides.command.<module>.<command>` | table | Command-level override (command-level priority) |
| `event.overrides.acl.<command name>` | table | User allow/deny lists: `{allow=[...], deny=[...]}` |
| `event.overrides.acl_default_allow` | boolean | ACL default: commands without ACL configuration are allowed (true) / strictly denied (false) |

> Runtime API (after `from ErisPulse.Core.Event import overrides`, call `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` by type sub-namespace, or access via `sdk.Event.overrides`) is described in [Event Handling Basics · Event Override](../getting-started/event-handling.md#event-override-dont-change-module-code-override-behavior-of-any-event-type).

## Next Steps

- **Continue with the L1 path**: The next article [Error Handling](../advanced/errors.md), learn to write error handling that does not crash the framework
- **Don't want to write TOML by hand**: Use `epsdk config` interactive wizard to fill in declarative configuration items, see [CLI Command Reference · config](cli-reference.md#config)
- **Don't want to change the configuration file during deployment**: Use environment variables to override configuration items, combined with the Docker usage in [Deployment Guide](deployment.md)