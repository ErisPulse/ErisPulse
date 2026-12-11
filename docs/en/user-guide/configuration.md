# Configuration File Guide

> [!NOTE]
> **L1 Core Essential**—One of the five core documents in the "Read Path" on the homepage, essential for module development.

> This document covers the framework's own configuration file `config/config.toml`: what each configuration section controls, which settings support hot reloading, and how to use environment variables to override settings. For configuration items of third-party modules, please refer to the documentation of the respective module.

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

When the framework starts, it creates a `config.lock` lock file in the project root's runtime status directory **`.erispulse/`** and holds it until the process exits (used to detect multiple instances sharing the configuration directory; in versions 2.10 and earlier, the `.erispulse_config.lock` file in the `config/` directory would be automatically cleared on the first startup after an upgrade). If the log shows a warning like "Detected that the configuration file may be in use by another ErisPulse instance," it means there are **two or more ErisPulse processes writing to the same configuration file** (typical scenario: multiple containers mounting the same host `config/` directory)—concurrent writes will overwrite each other. Please use separate configuration directories for each instance.

### Sensitive Configuration Not in the Database

The configuration file contains sensitive information such as tokens (token / API key): the framework initialization and `epsdk init` will automatically generate a `.gitignore` in the `config/` directory (with only one line: `*`—**all files in the directory are not included in the version repository, and the ignore file itself is also excluded**); an existing `.gitignore` will not be overwritten. The `.erispulse/` runtime status directory (instance lock, CLI runtime status file) is also local machine state, and the project template's `.gitignore` already defaults to ignoring it.

## Configuration Loading Error Handling

When the framework loads `config.toml`, it distinguishes three error states and provides **actionable diagnostic information**, rather than silently falling back to default configurations:

| Error State | Trigger Condition | Framework Behavior |
|---------|---------|---------|
| File Missing | `config.toml` does not exist | Normal first-time startup, silently uses empty configuration (no warning) |
| TOML Syntax Error | File exists but is malformed (e.g., missing quotes, unbalanced parentheses) | Outputs **line/column number and reason for error**, and **retains the last valid configuration to continue running** (this file modification is not effective) |
| Permission/Other Error | No read permission, IO error, etc. | Outputs **clear reason**, and **retains the last valid configuration to continue running** |

> **Note "last valid configuration" ≠ default configuration**: When the file is damaged, the framework uses the **last successfully parsed configuration before this startup** (if the configuration file is damaged during runtime, it uses the old value), rather than resetting all configuration items to factory defaults. When troubleshooting, do not assume that "the configuration has been reset."

For example, if you accidentally write the configuration as `port = 8000` (missing quotes for a string), the log will output something like:

```
[ERROR] [Config] Configuration file config/config.toml has a syntax error (line 3, column 1): ...
[WARNING] [Config] Failed to read configuration file. Continuing with the last valid configuration, this file modification is not effective—please fix and reload or restart
```

This allows you to immediately locate the issue at the **default INFO level** instead of being confused about "why my modified configuration is not effective."

> **What if you modify the configuration file while the robot is running?** If you manually edit `config.toml` during robot operation and introduce a syntax error, the framework will output "Configuration file is damaged (syntax error, line X), cannot merge and write—please fix the configuration file and restart" the next time it writes (instead of a confusing "write failed"). The configuration items to be written are retained and will not be lost.

## Comment Preservation and Minimal Disk Writing

**Comments and key order in config.toml are fully preserved after framework writes**: Whether through code `setConfig()`, CLI configuration wizard save, or adapter/module initial configuration template, the framework only modifies the involved keys; your comments and sorted order are not erased or rearranged (based on the tomlclass lossless TOML engine, untouched content is byte-for-byte preserved, and the original CRLF/LF line endings are not changed).

The framework maintains a restrained approach to disk writing:

- **Framework default configuration is not automatically written**: `gc`, `scope`, `transcript` and other built-in defaults only reside in memory; `config.toml` only contains keys you explicitly set, keeping it minimal. Refer to the project's `config/config.full.example` for a complete list of configurable items; copy and modify as needed (unconfigured items always use built-in defaults, behavior remains unchanged)
- **`config.full.example` is automatically maintained**: Regardless of whether `epsdk init` has been executed, as long as the framework is started (`epsdk run` / `main.py`), it will automatically generate a complete configuration reference if `config/config.full.example` is missing; the first line of the file is marked as framework-managed; when the generator content updates (such as new configuration items, newly installed components), it refreshes once on startup; deleting/changing the first line switches to manual takeover, and the framework no longer overwrites
- **Adapter/module configuration templates**: Generated as a template with comments (field descriptions are comments) on first initialization; fields marked as `example` are not written to disk, only recorded in `config.full.example` for reference
- **Declarative comments read back**: Comments in the configuration file are documentation themselves—`ep doctor` and configuration validation failure messages will reference the comments in the file (even if you manually change the comments, the message follows the file's current state), so there is no need to refer to the documentation to find the field meaning when reporting errors

## Environment Variable Override

The framework supports **overriding** `ErisPulse.*` configuration items with environment variables (suitable for Docker/containerization/CI deployment, no need to modify `config.toml`).

Naming rule: Change the dot-separated path `ErisPulse.<section>.<key>` to all uppercase, replace `.` with `_`, and add the `ERISPULSE_` prefix:

| Configuration Item | Environment Variable | Example Value |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

Behavior description:
- **Highest Priority**: Environment variables override "configuration file" and "default values", automatically converting to the original value type (e.g., `bool` / `int` / `float` / comma-separated `list` / string)
- **Non-Persistent**: The override only takes effect at runtime and is not written back to `config.toml`
- **Supports Hot Reload**: After modifying the environment variable during runtime, it can take effect by combining with configuration listening reload

```bash
# Docker deployment example: No need to modify config.toml, directly override the port
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> Note: `ErisPulse.server.port` and other framework configurations accessed via `get_server_config()` and similar APIs are affected by environment variable overrides.

### Module Configuration Environment Variable Binding (2.9.0+)

Module-specific declarative configurations (`ConfigClass`) support field-level environment variable binding—declare `env` in `field(metadata=...)`:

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

- **Priority**: Environment variable > `config.toml` > declared default value (configuration file hot reload maintains this priority)
- **Type Conversion**: Environment variable values are automatically converted according to field annotations—`str` remains unchanged, `int` / `float` / `bool` (`true` / `1` / `yes` / `on`) are automatically converted, `list` / `dict` are parsed via JSON; if conversion fails, ignore the override (fallback to configuration file / default value) and output a warning
- **Declare Once, Affects Everywhere**: Configuration reading, hot reload, and validation use the same pipeline; configuration panel Schema will mark the `env` name, and `config.toml` template comments will also prompt available environment variables (template does not write actual values of environment variables, avoiding leakage)
- **Fully Compatible**: Fields without `env` declaration behave unchanged; directly instantiating ConfigClass (without framework configuration pipeline) is unaffected by environment variables

```bash
# Docker deployment example: No need to modify config.toml, directly inject module key
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **Configuration Class vs. Model Field**: Configuration class manages "how the module runs" (behavior parameters, hot reload), ORM's `Field()` manages "what data the user generates" (database table, query). Both share the same constraint vocabulary and validator engine; refer to the comparison table at
> [Data Model Layer · When to Use Which Declaration](../developer-guide/orm.md#when-to-use-which-declaration).

## Configuration Hot Reload

Since version 2.7.0, the framework has provided **systematic support for configuration hot reload**. After external modification of `config.toml` (background watcher detects every 5 seconds), or after code calls `setConfig()`, each component automatically responds:

| Component | Hot Reloadable Configuration | Behavior |
|------|----------------|------|
| **Logger** | `logger.level` / `log_files` / `log_dir` (including segment parameters) / `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | Automatically reapplies (with change detection) |
| **Command System** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | Takes effect on the next message |
| **Adapter Concurrency** | `framework.handler_max_concurrency` | Invalidates cached semaphore, rebuilds with new value |
| **Proactive GC** | `framework.proactive_gc_*` | Configuration changes immediately restart GC tasks, supporting runtime adjustment/turn off/re-enable |
| **Event Deduplication/Cross-Account** | `framework.event_dedupe` / `cross_account_policy` | Lazy cache invalidates, next event reads new value |
| **Session Account Binding** | `framework.session_accounts` | Reads in real-time for each event, changes take effect immediately |
| **Memory Tracing** | `framework.memory_tracing` | Takes effect on the next proactive GC round (tracemalloc cannot safely reset frame count) |
| **Master System** | `master.users` | Each `is_master()` check reads in real-time, no restart needed |
| **Modules/Adapters** | Their own configuration items | Triggers `on_config_update(old, new)` callback |

**Configuration Items Requiring Restart** (cannot be safely hot-switched, warnings are output "restart process required for effect"):

| Configuration | Reason |
|------|------|
| `router.cors.*` / `router.security.*` | Middleware is written into FastAPI at service startup, cannot be safely hot-switched at runtime |
| `storage.use_global_db` | SQLite file handle is already opened at runtime, switching paths is unsafe |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | Applied to connections via PRAGMA at connection establishment: new connections after this use the new value, opened connections do not refresh configuration |

> **What if editing and saving goes wrong midway?** If a transient syntax error occurs while editing `config.toml`, the framework will **retain the last valid configuration** and output diagnostic logs, not broadcasting an empty configuration to all components (to avoid `on_config_update` receiving empty values and mistakenly rolling back to default).

### Internal Breakdown of Hot Reload Chain

"How do components know when the configuration changes?"—Behind this is a detection → reload → broadcast chain:

```mermaid
flowchart TD
    A["External edit config.toml"] --> B{"Who detects first?"}
    B -->|"Background watcher thread<br/>Polls mtime every 5 seconds"| C["_check_file_change determines change"]
    B -->|"Code reads configuration<br/>Cache exceeds 60 seconds"| C
    C --> D["_load_config re-parses TOML"]
    D --> E{"Parsing successful?"}
    E -->|"No (syntax error)"| F["Retains last valid configuration<br/>Does not broadcast, outputs diagnostic log"]
    E -->|"Yes"| G["lifecycle.emit config.updated<br/>Carries old_config / new_config"]
    G --> H["Components listen and respond<br/>(logger / scope / command / GC ...）"]
```

**Two detection paths** (either one suffices, both can serve as fallback):

| Path | Mechanism | Trigger Timing |
|------|------|---------|
| Background Watcher | Daemon thread `config-watcher` polls every **5 seconds** `wait` for file `mtime` | Within 5 seconds after external file modification |
| Lazy Detection | Any `getConfig()` read, if cache exceeds **60 seconds** first checks file | Next time configuration is read |

> **The framework does not accidentally hurt itself**: `setConfig()` writes to disk and records the "mtime written by itself", and the watcher excludes it when comparing, treating only **external edits** as changes.

**Two types of configuration change events**:

| Event | Trigger | Data | Typical Scenario |
|------|--------|------|---------|
| `config.set` | Code / Dashboard calls `setConfig()` | `{key, old_value, new_value}` | Single key write (template generation, status recording, runtime configuration change) |
| `config.updated` | External edit detected by watcher/lazy detection | `{old_config, new_config, config_file}` | Manual edit of `config.toml` |

> `setConfig()` defaults to **delayed 5-second disk write** (combines multiple writes), `immediate=True` writes immediately. The watcher detects external modifications and only updates the memory cache, **does not** write external changes back to the file.

**List of automatic responders** (both event types typically subscribe, response content is consistent):

| Component | Listener | Response |
|------|------|------|
| Logger | `config.set` + `config.updated` | Level/file/directory segmentation/memory limit/format/ignore level re-applies (with change detection, no change means no action) |
| Scope | `config.updated` | Scope binding cache rebuilds |
| Command System | `config.updated` | Prefix/case sensitivity/space prefix/at-bot requirement (`must_at_bot`, `ignore_other_mentions`) parsed parameters refresh, takes effect on the next message |
| Adapter Concurrency | `config.set` + `config.updated` | `handler_max_concurrency` invalidates and rebuilds semaphore |
| Proactive GC | `config.set` + `config.updated` | `proactive_gc_*` immediately restarts GC background task |
| Adapter | Routes to `on_config_update` | Each adapter's `on_config_update(old, new)` callback |
| Module | Routes to `on_config_update` | Each module's `on_config_update(old, new)` callback |
| Storage | `config.updated` | `use_global_db` change **only warns** (restart required) |
| Router | `config.updated` | `cors.*` / `security.*` change **only warns** (restart required) |

## Configuration Reading and Deletion API

### getAllConfig: Full Configuration Snapshot

Instead of directly reading private `_cache` (external reading of private attributes is not protected by version compatibility):

```python
config = sdk.config.getAllConfig()     # Deep copy snapshot, in-place modification does not affect framework state
config["ErisPulse"]["server"]["port"]
```

The view perspective is consistent with `getConfig`: `setConfig` / `delete` modifications are reflected, and it strictly matches the disk content after delayed write.

### delConfig: Delete Configuration Key

`setConfig(key, None)` only sets it to empty, the key remains in the file; `delConfig` will **remove the key from the file**:

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # Delayed write
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # Write immediately
```

- Supports dot-separated paths; returns `False` if the key does not exist
- Disk writing follows the comment preservation path, and the rest of the file content and order are unaffected
- Reuses the `config.set` event broadcast (`new_value=None`): existing listeners of adapters/modules zero changes can perceive the deletion

## Complete Configuration Example

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users support two writing methods (choose one):
#   Global master (effective for all platforms): users = ["123456", "789012"]
#   Master per platform: users = { yunhu = ["123456"], telegram = ["789012"] }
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
# For container/no file mounting scenarios, PEM content can be inlined (prioritized over certfile/keyfile paths)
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
| ssl_cert | string | empty | **Inline PEM certificate content** (not a path). When used together with `ssl_key`, it takes precedence over `ssl_certfile`/`ssl_keyfile`; the framework temporarily writes to disk to build the SSL context and immediately deletes the temporary file |
| ssl_key | string | empty | **Inline PEM private key content** (not a path), same semantics as above |

> **Port occupation is not a fatal error**: If the framework detects that the `port` is occupied during startup, it will skip routing server startup and issue a warning, **adapters and modules still run normally** (only HTTP/WS/SSE routing and WebUI are unavailable). When troubleshooting "the robot can run but the WebUI cannot open," first confirm the port.

## Master System Configuration

The master system is used to identify the "framework master" account (e.g., Bot administrator). `master.users` supports three writing methods:

```toml
[ErisPulse.master]
# Method 1: Global master (effective for all platforms, including newly added platforms)
users = ["123456", "789012"]

# Method 2: Master per platform (dict)
# users = { yunhu = ["123456"], telegram = ["789012"] }

# Method 3: Global + platform-specific coexistence—dict's global key is the global master bucket
# users = { global = ["123456"], yunhu = ["789012"] }
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| users | array / object | empty | List of master accounts. `list` format is global master (effective for all platforms); `dict` format specifies per platform (key is platform name, `global` key is the global master bucket), value is the list of master accounts for that platform |

> **Regarding new platforms**: `list` format and `global` bucket in `dict` are both "define once, effective for all platforms," no need to modify the configuration when adding new platforms later; platform-specific entries only take effect for platforms with the same name (including prefix/wildcard tolerant matching). `master.add(None, uid)` persists to the `global` bucket, existing platform entries are unaffected.

In code, check using `master.is_master(event)` or `master.is_master(platform, user_id)`, each call reads the configuration in real time (supports hot reload, no restart needed):

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("Hello master")
```

### Determination Chain and Runtime Add/Delete

The master determination chain is **configuration master → runtime record → provider chain**:

```python
from ErisPulse.Core import master

master.is_master(event)                      # Determine from event
master.is_master("yunhu", "123")             # Explicit determination
master.add("yunhu", "123")                   # Add at runtime (default persists; persist=False only in-memory)
master.remove("yunhu", "123")                # Remove (default persists)
master.list()                                # Aggregate: {"global": [...], "<platform>": [...]}
```

### Custom Identity Source (Provider)

In addition to configuration, you can register a custom identity source: `fn(platform, user_id) -> bool`, built-in identity sources (configuration + runtime record) are not matched, and they are tried in sequence; any provider allowing passes is recognized as the master. Suitable for connecting adapter administrator interfaces, database roles, and other external identity systems.

Registration entry `master.provider` supports both decorator and function-style writing, and unregistration is done through the unregistered function's `fn.unregister()`:

```python
from ErisPulse.Core import master

# Method 1: Decorator (persistent identity source, recommended)
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # Custom determination logic

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # Unregister when no longer needed

# Method 2: Function-style (register at module load/unregister at unload)
fn = master.provider(admin_provider)
fn.unregister()
```

> Provider exceptions are caught and skipped, not blocking the identity determination chain. Binding instance methods cannot attach `unregister`, and for scenarios requiring registration/unregistration pairing, use **module-level functions**.

### User Priority: Master Scope Decided by User

The `master=True` of a command is merely the **developer's default**: the user can override or loosen it in
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false` (see [Unified Event Override Configuration](#unified-event-override-configuration-eventoverrides), explicit user configuration takes effect).

## Logging Configuration

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # Explicit log file list (mutually exclusive with log_dir, higher priority)
log_dir = "logs"                  # Log output directory (auto-created). Setting this automatically segments and rotates logs into `erispulse.log` in the directory, with `log_rotation` automatically segmenting; mutually exclusive with `log_files`, `log_files` takes precedence
log_rotation = "size"         # Segmentation method: "size" / "date" / "none"
log_max_size_mb = 10          # Single file size limit (MB) for size mode, rotates to `.1`/`.2` backup when exceeded
log_backup_count = 5          # Number of historical log files to retain, oldest backups are automatically deleted when exceeded
log_rotation_when = "midnight"  # Date mode rotation period: S/M/H/D/midnight (default midnight daily)
memory_limit = 1000             # Number of log entries per module in memory (0 = disable memory log copy)
total_memory_limit = 5000       # Total number of log entries in memory for all modules (0 = unlimited). When exceeded, oldest records are discarded according to the rotation strategy (prioritizing modules with the most entries), independent of the single module `memory_limit`
exclude_levels = ["EVENT"]
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| level | string | INFO | Log level: TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL (TRACE is the lowest level, outputs detailed framework internal debugging information) |
| format | string | rich | Log output format: `rich` (colorful, default), `plain` (plain text without color, suitable for log collection/pipeline redirection), `json` (JSON structured, suitable for ELK, etc.) |
| log_files | array | empty | List of log output files (explicit paths, no segmentation) |
| log_dir | string | "logs" | Log output directory (auto-created). Setting this writes to `erispulse.log` in the directory and automatically segments according to `log_rotation`. Mutually exclusive with `log_files`, `log_files` takes precedence |
| log_rotation | string | size | Segmentation method: `size` (by size) / `date` (by time) / `none` (no segmentation) |
| log_max_size_mb | float | 10 | Single file size limit (MB) for size mode, rotates to `.1`/`.2` backup when exceeded |
| log_backup_count | integer | 5 | Number of historical log files to retain, oldest backups are automatically deleted when exceeded |
| log_rotation_when | string | midnight | Date mode rotation period: `S`/`M`/`H`/`D`/`midnight` (default midnight daily) |
| memory_limit | integer | 1000 | Number of log entries per module in memory; `0` means disable memory log copy (no longer write to memory, existing records retained) |
| total_memory_limit | integer | 5000 | Total number of log entries in memory for all modules; `0` means unlimited. When exceeded, oldest records are discarded according to the rotation strategy (prioritizing modules with the most entries), independent of the single module `memory_limit` |
| exclude_levels | array | empty | Levels to exclude. Logs of excluded levels are **completely discarded** (not written to memory, not pushed to Dashboard or other subscribers, not printed, not written to file). Supports hot reload |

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

> **Privacy Protection**: Message sending and receiving content is recorded at the **EVENT level** (value 21). Setting `exclude_levels = ["EVENT"]` ensures that the backend (such as the Dashboard log panel) cannot see message content from groups/private chats, while not affecting logs of other levels.

In addition to configuration files (supporting hot reload), you can also switch equivalent capabilities at runtime—no need to write configuration for `/privacy on|off`-like management commands:

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # Runtime exclude a level (same semantic as exclude_levels configuration)
logger.allow_level("EVENT")          # Restore this level
logger.list_excluded_levels()        # View currently excluded levels
logger.set_format("json")            # Set output to JSON line protocol (same effect as format configuration key)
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
| uninit_timeout | integer | 30 | Graceful shutdown timeout (seconds), forcibly terminates after exceeding. 0 means no timeout |
| strict_mode | integer | 0 | Strict mode level, see "Strict Mode" below |
| handler_max_concurrency | integer | 64 | Maximum concurrent task count for event handlers, increasing improves throughput but increases memory usage |
| handler_queue_max_pending | integer | 4096 | Event burst backpressure: maximum pending handler tasks per platform, exceeding discards new event tasks and logs a WARNING (discard count can be checked in troubleshoot); `0` means unlimited |
| offline_bot_expiry | integer | 3600 | Automatic expiration time for offline bot records (seconds), 0 means never expires |
| plugins_dir | string / list | "plugins" | Local plugin folder (relative to project root); new/removed/modified plugin files are automatically discovered by the hot reload watcher |
| watch_ignore_dirs | list | built-in list | Directories ignored by hot reload file monitoring (`.venv`/`.git`/`__pycache__` etc.); non-empty list **replaces** the built-in list, `[]` means ignore no directories |
| watch_include_plugin_dirs | boolean | true | Whether `epsdk run --reload` hands over the plugin directory to the plugin hot reload watcher for precise handling (single module reload), and excludes it from full monitoring |
| event_dedupe | boolean | true | Event idempotency deduplication: duplicate event delivery (connection layer re-delivery / gateway re-send) is distributed only once |
| cross_account_policy | string | "off" | Cross-account duplicate handling policy: when the same physical message arrives via multiple accounts, how to handle it—`off` does not associate (events are distributed as usual, default); `mark` injects the top-level `multi_receipt` field (pointing to the first handled event) after marking the copy and distributes as usual, modules read this field to decide; `drop` drops the copy at the distribution entrance (framework-level deduplication, modules are unaware). Mentions that match the receiving account itself (e.g., `user_id` / `account_id`) are not involved in association (at-mention privilege); the policy supports hot reload, changes take effect immediately |
| session_accounts | table | {} | Session account binding: `{"platform_name": {"session_id": "account_bot_id"}}`, binding a session to a unique account—only the bound account receives the session, other account copies are discarded (independent of `cross_account_policy`, effective as soon as configured; at-mention privilege retained). Session IDs are recommended in the format `"group:643319481"` (isolating same numeric private chat sessions), bare keys `"123"` are compatible with writing all session types; configuration is read in real time, hot reload takes effect |
| memory_tracing | boolean | false | Memory tracing (tracemalloc): enables `/metrics` and memory snapshots to output traced memory and top allocation points, growth threshold no longer misuses RSS; approximately doubles CPU overhead for allocation paths—enable for troubleshooting, disable by default; hot reload, effective on next proactive GC round |

Session account binding example (recommended prefix key format):

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### Proactive GC Configuration

After SDK initialization, a proactive GC background task is started, periodically executing Python GC and internal resource cleanup (e.g., offline bot cleanup). All parameters support hot reload, and changes immediately restart the task.

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | Recycling interval (seconds), supports decimals. 0 means disable proactive GC |
| proactive_gc_generation | integer | 0 | Regular round recycling generation (0/1/2, clamped to 0..2). Note `gc.collect(2)` equals full recycling, default 0 keeps lightweight; full recycling is triggered periodically by `proactive_gc_full_every` |
| proactive_gc_full_every | integer | 20 | Full recycling every N rounds, 0 means disable periodic full recycling. Full recycling is constrained by the `proactive_gc_memory_growth_mb` threshold |
| proactive_gc_memory_growth_mb | integer | 32 | Full recycling memory growth threshold (MB): compared to the last full recycling's memory baseline (prefers tracemalloc, then RSS), full recycling is only performed if the growth reaches this value. 0 means no threshold |
| proactive_gc_idle_only | boolean | false | When enabled, skip Python GC during event bursts (pending handlers exist), avoiding pauses and message processing competition; internal resource cleanup is unaffected |
| proactive_gc_gen0_min | integer | 500 | Trigger recycling of generation 0 garbage when the count is below this value: `gc.get_count()[0]` directly skips if below this value (empty rounds are nearly zero overhead). 0 means always recycle |

> **2.7.1 Change**: The default `proactive_gc_generation` changed from `2` to `0`, and `proactive_gc_full_every` changed from `0` to `20`. Previously, `generation=2` meant full recycling every round; the new default maintains recycling coverage while significantly reducing empty round overhead. Explicitly configured old values still follow literal semantics.

### Strict Mode

Strict mode controls the handling strategy for non-compliant or failed loading of modules/adapters during the loading phase. Modern modules/adapters should inherit corresponding base classes (`BaseModule`/`BaseAdapter`); components that do not inherit base classes affect the framework's context system and fallback cleanup, potentially leading to resource leaks.

> **2.5.2 Change**: The default level changed from `1` (skip) to `0` (lenient), to reduce loading issues for new users. Components that do not inherit base classes will still be attempted to load with a warning, rather than being directly rejected. If you need to restore the previous behavior, explicitly set `strict_mode = 1`.

| Level | Name | Behavior |
|------|------|------|
| 0 | Lenient (default) | Violations only warn, components that do not inherit base classes are still attempted to load (compatible with old components) |
| 1 | Strict-Skip | Reject components that do not inherit base classes and skip, other normal startup |
| 2 | Strict-Fatal | Collect all violations and report them together, then terminate the entire startup |

In all levels, "loading/registration/initialization phase errors" (component self-crashes) are always skipped; the difference is:

- **0 → 1**: The only behavior change is that "not inheriting base class" changes from "still loading" to "skipping".
- **1 → 2**: All violations (not inheriting base class, loading failure, registration failure, initialization failure, etc.) are upgraded to fatal, collected at the startup check point and output as a violation list before terminating.

#### Exemption List

If certain components temporarily cannot migrate (e.g., dependent on old modules), you can add them to the exemption list. Components listed will be treated as lenient even if non-compliant, and continue loading:

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> When a component is rejected by strict mode, the log will clearly indicate how to resume loading (add to the exemption list or lower the level).

#### Integration with CLI

`epsdk run`'s pre-start self-check (config file parseability, completeness of component required configuration) follows this configuration by default: if not 0, check failure will reject startup, 0 will only warn and continue. You can also temporarily switch without changing the configuration: `epsdk run --strict` will enable self-check and strict level this time (level only increases, transmitted to the running process via `ERISPULSE_FRAMEWORK_STRICT_MODE` environment variable), `--no-strict` temporarily lowers to lenient and only warns.

## Storage Configuration

The storage engine supports three asynchronous backends, with **completely consistent APIs and one-click configuration switching**. SQLite is built-in; MySQL/PostgreSQL are provided by independent official backend packages since 2.13, with `ErisPulse[mysql]` / `ErisPulse[postgres]` extras retained as compatibility entries:

| Backend | Driver | Installation | Characteristics |
|------|------|------|------|
| SQLite (default) | aiosqlite | Ready-to-use (built-in) | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL` (or `pip install ErisPulse[mysql]`) | Existing MySQL infrastructure, multi-instance sharing |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres` (or `pip install ErisPulse[postgres]`) | Strong transaction capability, high concurrency |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # Only for SQLite: use global database data/config.db inside the package

[ErisPulse.storage.sqlite]     # Only effective if backend = "sqlite"
journal_mode = "WAL"           # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # Write lock wait limit (milliseconds, PRAGMA busy_timeout)

[ErisPulse.storage.mysql]      # Effective if backend = "mysql" (requires installing ErisPulse-Storage-MySQL)
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # Effective if backend = "postgres" (requires installing ErisPulse-Storage-Postgres)
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

The configuration items of each backend are declared by the backend itself; unconfigured items take default values; detailed connection parameter explanations are available at [Storage Backends](../advanced/storage-backends.md#connection-parameters).

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| backend | string | sqlite | Storage backend registration name: built-in `sqlite`; `mysql` / `postgres` available after installing corresponding independent packages; or installed external storage backend. Switching requires zero code changes; pointing to an uninstalled backend explicitly reports errors, does not silently fall back to sqlite |
| use_global_db | boolean | false | Only for SQLite: whether to use the package's global database instead of the project's independent database |
| storage.sqlite.journal_mode | string | WAL | Only for SQLite: journal mode (case-insensitive), `WAL` supports concurrent read and write; other values and risks are detailed in [Storage Backends](../advanced/storage-backends.md#connection-parameters) |
| storage.sqlite.synchronous_mode | string | NORMAL | Only for SQLite: synchronous level (case-insensitive), `NORMAL` balances speed and safety |
| storage.sqlite.busy_timeout | int | 5000 | Only for SQLite: write lock wait limit (milliseconds, PRAGMA busy_timeout); increasing prolongs write lock queuing patience, changes require a restart to take effect |
| storage.mysql.* | table | see above | MySQL connection parameters (host / port / user / password / database / charset / pool_min / pool_max); requires installing ErisPulse-Storage-MySQL |
| storage.postgres.* | table | see above | PostgreSQL connection parameters (host / port / user / password / database / pool_min / pool_max); requires installing ErisPulse-Storage-Postgres |

Connection parameters can also be overridden by environment variables (Docker / 12-factor): `ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`.

> [!TIP]
> - After changing connection parameters, the framework needs to be restarted to take effect; connection pool creation fails instantly and automatically retries with exponential backoff
> - Users who have used mysql / postgres and upgraded to 2.13 need to install the corresponding independent package (or via extras), configuration values remain unchanged
> - Before switching backends, use a verification script to check: `python tests/devs/test_storage_backend_verify.py --backend mysql`
> - Complete explanations of transactions, dialect differences, and custom backends are available at [Storage Backends](../advanced/storage-backends.md)

## File Resource Configuration (file)

The framework's default backend (built-in local backend) for OneBot12 file models (`upload_file` / `get_file`):

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
inbound_pin = false
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| enabled | boolean | true | Framework's default file backend switch (false means file actions return to adapter pass-through) |
| dir | string | config/files | Local backend storage directory (content-addressed sha256 deduplication; relative to project root) |
| quota_mb | int | 512 | Directory capacity limit (MB, 0 = unlimited; exceeded by oldest unused files) |
| max_file_mb | float | 64.0 | Maximum file size limit (MB, 0 = unlimited; exceeded refuses storage, prevents large attachments/media from instantly filling quota) |
| ttl_hours | int | 168 | File expiration time (hours, calculated from last access; 0 = never expires, lazy cleanup) |
| inbound_pin | boolean | false | Inbound media arrival pre-fetch (event construction time background parses all media segments and stores them in the framework file backend, issuing `ep:` file_id; default off, off when in `event.get_files()` / `event.get_file()` consumption time parsing as needed) |

> - Framework-issued `file_id` is like `ep:<sha256>` (same content same id); `ep:` prefix id is parsed by the framework, platform-native id is parsed by the adapter that produced it
> - File actions first pass through the adapter; adapter returns `10002` when the framework backs up, native implementation returns success as usual (no capability declaration mark required)
> - Each value is read at every file operation, hot reload takes effect immediately; `dir` changes do not migrate existing files
> - Action contract and return codes see [API Action Standard §3.5](../standards/api-action-spec.md)

## Web Service and Routing Configuration

Web server and routing (`[ErisPulse.server]` / `[ErisPulse.router]`) complete configuration items—host / port / auto_start / ssl, CORS and security headers (`router.cors.*` / `router.security.*`, changes require restart), interface rate limiting (`router.rate_limit.*`, `rate_limit_trust_proxy` determines whether rate limiting uses proxy headers or peer address as the rate limiting key, reverse proxy deployment must check)—see [Routing System](../advanced/router.md) and [Deployment Guide](deployment.md).

## Interaction Session Configuration

Interaction waiting / session mutual exclusion lease parameters (`[ErisPulse.interaction]`, including `checkpoint_ttl` for session checkpoint expiration duration) see [Conversation Multi-turn Dialogue](../advanced/conversation.md) and [Interaction Session System](../advanced/interaction.md).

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
| must_at_bot | boolean | false | Whether to require mentioning the bot to trigger the command (private chat is not restricted) |
| ignore_other_mentions | boolean | true | When a message starts with @ another account, it does not match the command, only look at the message start's @ (text segment before the first mention segment): `@InstanceB /help` does not trigger this instance, while `/ban @someone` which treats @ as a command parameter is not affected. The judgment of this account takes `self.user_id` and `self.account_id` two identities; the mention set only contains mention segments with `user_id` (broadcast mentions like `@all` are not counted), messages that do not mention or mention this account are matched as usual; if the event does not carry the `self` field (adapter does not produce), no judgment is made, and it is allowed by default; private chat is not restricted |

### Message Configuration

```toml
[ErisPulse.event.message]
ignore_self = true
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| ignore_self | boolean | true | Whether to ignore messages from the robot itself |

> Event deduplication has three layers, each managing a type of duplication: `event_dedupe` (framework, duplicate delivery of the same event id) → `ignore_self` (this section, messages from the robot itself) → `cross_account_policy` (framework, duplicate handling of content-level copies from multiple accounts). The layered responsibilities are detailed in [Adapter Core Concepts](../developer-guide/adapters/core-concepts.md).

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
| enabled | boolean | true | Whether to automatically record inbound/outbound messages (turning off stops writing, history is still queryable) |
| max_per_session | int | 50 | Number of entries retained per session (0 = disable session trimming) |
| ttl_hours | float | 168.0 | Global retention duration (hours, 0 = never clean up) |
| self_echo | string | bot | Inbound bot echo (when `self.user_id == user_id`, e.g., OneBot `report-self-message`) handling: `bot` = record as bot and mark `meta.self_echo`; `skip` = do not record; `user` = record as user (previous behavior) |

> Risks and audits of retention policies are detailed in [Session Inbox](../advanced/transcript.md); attribution fields (`sender` / `meta`) and outbound ownership (`meta.module`) are also detailed in that document.

## Event Record Configuration (records)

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
| enabled | boolean | true | Event record master switch (turning off API / connection / inbound events does not write to database) |
| api | boolean | true | Adapter API call records (actions / status / duration / masked parameter summaries) |
| connection | boolean | true | Connection status records (adapter and Bot online/offline, WebSocket connection disconnect) |
| events | boolean | true | Inbound non-message event records (notice / request, etc.; message body in inbox) |
| meta_events | boolean | false | Meta heartbeat event archiving (large volume, default off) |
| max_rows | int | 5000 | Total number of rows retained (keep the latest; 0 = do not trim by row count) |
| ttl_hours | float | 72.0 | Global expiration duration (hours, 0 = never expire) |

> Table structure, masking contract, and panel timeline integration are detailed in [Event Records](../advanced/records.md).

## Internationalization Configuration

```toml
[ErisPulse.i18n]
language = "auto"
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| language | string | auto | Language for displaying framework built-in text. Set to `auto` to automatically detect system language, or set to a specific code: `zh-CN`, `zh-TW`, `en`, `ja`, `ru` |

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

> `setConfig` defaults to delayed writing (approximately every 5 seconds batched to file), set `immediate=True` to persist immediately. Configuration changes trigger the `config.set` lifecycle event.

## Scope Configuration (scope)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope declares "what scope it is effective in"—which modules are available in what platform/Bot/session (① module dimension), whether events are received in what user/group/Bot/adapter (② identity dimension), and which outbound calls modules can make (③ outbound dimension):

```toml
[ErisPulse.scope]
default_allow = true        # Global fallback (false = implicit deny strict mode; does not affect outbound dimension)
cache_size = 1024           # LRU cache size

# ① Module dimension (priority: session > Bot > platform; entries support exact / glob / re: regex)
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# Sub-level binding write merge = true merges with lower priority entries (default overall overwrite)
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② Identity dimension (priority: user > session > Bot > adapter; only allow or deny one per level)
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # All events from this platform are discarded at entry
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # User keys support glob / re: regex
deny = ["u_bad", "spam_*"]

# ③ Outbound dimension (default all allowed; rules are inline tables, entries support exact / glob / re: regex)
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # Disable all sending
api = { allow = ["get_*"] }               # Only allow query standard APIs
request = { deny = true }                 # Disable request handling
```

| Configuration Item | Type | Description |
|---------|------|------|
| `scope.default_allow` | boolean | Global fallback: allow/deny for modules/identity not matched by rules (`true`) |
| `scope.cache_size` | integer | LRU cache size (default 1024) |
| `scope.platforms / bots / sessions` | table | ① Module three-level binding: `{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② Identity four-level binding: `{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ Outbound rules: `{allow=[...], deny=true|[...]}` (actions are send / api / request) |

> Detailed explanation and runtime API (dimensional `sdk.scope.set_module()` / `set_identity()` / `set_action()`, determination `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`, and dictionary fallback `get()` / `set()` / `delete()`) are available at [Scope](../advanced/scope.md).

## Unified Event Override Configuration (event.overrides)

Unified override system: override any module handler behavior by **event type** without modifying module code. OneBot12 standard types (meta / message / notice / request) and extended types (command) each have their own overridable parameters:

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
master = true               # Override to only allow framework master (false opens the developer's master restriction)
hidden = true               # Hide in help list
aliases = ["rs"]            # Effective alias

# acl (command exclusive): command user allow/deny list (command name supports glob / re: regex, exact key takes precedence)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]  # User identifier "platform:user_id"
deny = ["onebot11:u_bad"]

# ACL fallback: allow (true) / strict deny (false) for commands without ACL configuration
acl_default_allow = true
```

| Configuration Item | Type | Description |
|---------|------|------|
| `event.overrides.message.<module>` | table | Text condition: `{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | Module-level parameter override (scalar like `hidden = true`) |
| `event.overrides.command.<module>.<command>` | table | Command-level override (command-level takes precedence) |
| `event.overrides.acl.<command name>` | table | User allow/deny list: `{allow=[...], deny=[...]}` |
| `event.overrides.acl_default_allow` | boolean | ACL fallback: allow (true) / strict deny (false) for commands without ACL configuration |

> Runtime API (after `from ErisPulse.Core.Event import overrides` call `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` by type sub-namespace, or access via `sdk.Event.overrides`) is available at [Event Handling Basics · Event Override](../getting-started/event-handling.md#event-override-dont-modify-module-code-override-behavior-of-any-event-type).

## Next Steps

- **Continue along the L1 path**: Next article [Error Handling](../advanced/errors.md), learn to write error handling that does not crash the framework
- **Don't want to write TOML manually**: Use `epsdk config` interactive wizard to fill in declarative configuration items, see [CLI Command Reference · config](cli-reference.md#config)
- **Don't want to modify configuration files during deployment**: Use environment variables to override configuration items, and refer to the Docker usage in [Deployment Guide](deployment.md)