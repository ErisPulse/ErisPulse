# Configuration File Guide

> [!NOTE]
> **L1 Core Reading** — One of the five core documents in the "Reading Path" on the homepage, essential for module development.

> This document explains the framework's own configuration file `config/config.toml`: what each section does, which settings support hot reloading, and how to override with environment variables. For third-party module configuration items, please refer to the module's own documentation.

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

When the framework starts, it creates a `config.lock` lock file in the project root's runtime status directory **`.erispulse/`** and holds it until the process exits (used to detect multiple instances sharing the configuration directory; in versions 2.10 and earlier, the `.erispulse_config.lock` file in the `config/` directory will be automatically cleared on the first startup after an upgrade). If the log shows a warning like "Detected that the configuration file may be in use by another ErisPulse instance," it means there are **two or more ErisPulse processes writing to the same configuration file** (typical scenario: multiple containers mounted with the same host `config/` directory) — concurrent writes will overwrite each other, so each instance should use a separate configuration directory.

### Sensitive Configuration Not in Database

The configuration file contains sensitive information such as tokens (token / API key): the framework initialization and `epsdk init` will automatically generate a `.gitignore` in the `config/` directory (with only one line `*` — **all files in the directory are excluded from version control, including the ignore file itself**); existing `.gitignore` files will not be overwritten. The `.erispulse/` runtime status directory (instance lock, CLI runtime status files) is also machine-local state, and the project template's `.gitignore` already ignores it by default.

## Configuration Loading Error Handling

The framework distinguishes three error states when loading `config.toml` and provides **actionable diagnostic information**, rather than silently falling back to default configurations:

| Error State | Trigger Condition | Framework Behavior |
|---------|---------|---------|
| File Missing | `config.toml` does not exist | Normal first startup, silently uses empty configuration (no warning) |
| TOML Syntax Error | File exists but format is invalid (e.g., missing quotes, unbalanced parentheses) | Outputs **line/column number and reason** of the error, and **retains the last valid configuration to continue running** (changes in this file are not effective this time) |
| Permission/Other Errors | No read permission, IO errors, etc. | Outputs **clear reason**, and **retains the last valid configuration to continue running** |

> **Note "last valid configuration" ≠ default configuration**: When the file is damaged, the framework uses the **last successfully parsed configuration before this startup** (if the running file is damaged during hot update, it uses the old value), rather than resetting all configuration items to the factory default. When troubleshooting, do not assume "the configuration has been reset."

For example, if you accidentally write the configuration as `port = 8000` (missing quotes for a string), the log will output something like:

```
[ERROR] [Config] Syntax error in configuration file config/config.toml (line 3, column 1): ...
[WARNING] [Config] Failed to read configuration file. Continuing to use the last valid configuration, changes in this file are not effective this time — please fix and reload or restart
```

This allows you to immediately locate the issue at the **default INFO level**, instead of wondering "why my configuration changes didn't take effect."

> **What if you modify the configuration file while running?** If you manually edit `config.toml` during robot operation and introduce a syntax error, the framework will output "Configuration file is damaged (syntax error, line X), unable to merge and write — please fix the configuration file and restart" when attempting to write next time, rather than confusing "write failed." The configuration items to be written will be retained, and no data will be lost.

## Comment Preservation and Minimal Disk Write

**Comments and key order in config.toml are preserved after framework write**: Whether through code `setConfig()`, CLI configuration wizard save, or adapter/module first-generation configuration template, the framework only modifies the involved keys, and your written comments and organized order will not be erased or rearranged (based on the tomlclass lossless TOML engine, untouched content is preserved byte-by-byte, and the original CRLF/LF line ending style of the file is not changed).

The framework is restrained about disk write content:

- **Framework default configurations are not automatically written to disk**: `gc`, `scope`, `transcript`, and other built-in defaults only reside in memory, and `config.toml` only contains keys you explicitly set, keeping it minimal. Refer to the `config/config.full.example` in the project for a complete configurable item list; copy the required items to `config.toml` and modify as needed (unconfigured items always use the built-in default, behavior unchanged).
- **`config.full.example` is automatically maintained**: Whether or not `epsdk init` is executed, as long as the framework is started (`epsdk run` / `main.py`), `config/config.full.example` will be automatically generated if it is missing, providing a complete configuration reference; the first line of the file is marked for framework self-maintenance; when the generator content is updated (e.g., new configuration items, newly installed components), the startup will refresh it once, and deleting or modifying the first line switches to manual takeover, with the framework no longer overwriting.
- **Adapter/Module Configuration Templates**: Generated as a template with comments (field descriptions are comments) on first initialization; fields marked as `example` do not write to disk, only recorded in `config.full.example` for reference.
- **Declarative Comments Readback**: Comments in the configuration file are documentation itself — `ep doctor` and configuration validation failure messages will reference the comments in the file (even if you manually modified the comments, the message follows the current file state), so you don't need to refer to the documentation again to find the field meaning when reporting errors.

## Environment Variable Override

The framework supports overriding `ErisPulse.*` configuration items with environment variables (ideal for Docker/containerized/CI deployment, no need to modify `config.toml`).

Naming convention: Convert the dot-separated path `ErisPulse.<section>.<key>` to all uppercase, replace `.` with `_`, and add the `ERISPULSE_` prefix:

| Configuration Item | Environment Variable | Example Value |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

Behavior description:

- **Highest Priority**: Environment variables override "configuration file" and "default values," automatically converting to the original value type (bool / int / float / comma-separated list / string)
- **Non-Persistent**: The override only takes effect at runtime and is not written back to `config.toml`
- **Supports Hot Reload**: After modifying the environment variable during runtime, it can take effect by combining with the configuration listener reload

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
        "description": "API Key",
        "env": "MYMODULE_API_KEY",   # Environment variable binding
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

Behavior description:

- **Priority**: Environment variable > `config.toml` > declared default value (configuration file hot update maintains this priority)
- **Type Conversion**: Environment variable values are automatically converted according to field annotations — `str` as is, `int` / `float` / `bool` (`true` / `1` / `yes` / `on`) automatically converted, `list` / `dict` parsed via JSON; if conversion fails, the override is ignored (fallback to configuration file / default value) and a warning is output
- **Declare Once, Apply Everywhere**: Configuration reading, hot update, and validation use the same pipeline; the configuration panel schema will mark the `env` name, and the `config.toml` template will also prompt available environment variables (the template does not write the actual values of environment variables to avoid leakage)
- **Fully Compatible**: Fields without `env` declaration behave unchanged; instantiating `ConfigClass` directly (without framework configuration pipeline) is not affected by environment variables

```bash
# Docker deployment example: no need to modify config.toml, directly inject module key
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **Configuration Class vs Model Field When to Use Which?** The configuration class manages "how the module operates" (behavior parameters, hot reload), while ORM's `Field()` manages "what data the user generates" (database tables, queries). Both share the same constraint vocabulary and validator engine; see the comparison table in [Data Model Layer · When to Use Which Declaration](../developer-guide/orm.md#when-to-use-which-declaration).

## Configuration Hot Reload

Since version 2.7.0, the framework has provided **systematic support for configuration hot reload**. After external modification of `config.toml` (background watcher checks every 5 seconds), or after code calls `setConfig()`, each component automatically responds:

| Component | Hot Reloadable Configuration | Behavior |
|------|----------------|------|
| **Logger** | `logger.level` / `log_files` / `log_dir` (including segmentation parameters) / `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | Automatically reapplies (with change detection) |
| **Command System** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | Takes effect on the next message |
| **Adapter Concurrency** | `framework.handler_max_concurrency` | Invalidates cached semaphore, rebuilds with new value |
| **Active GC** | `framework.proactive_gc_*` | Configuration changes immediately restart GC tasks, supports runtime adjustment/ disable/ re-enable |
| **Event Deduplication / Cross-Account** | `framework.event_dedupe` / `cross_account_policy` | Lazy cache invalidation, next event reads new value |
| **Session Account Binding** | `framework.session_accounts` | Reads each event in real-time, changes take effect immediately |
| **Memory Tracing** | `framework.memory_tracing` | Next active GC round takes effect (tracemalloc cannot safely hot-reload frame count) |
| **Master System** | `master.users` | Each `is_master()` check reads in real-time, no restart needed |
| **Modules/Adapters Configuration** | Their own configuration items | Triggers `on_config_update(old, new)` callback |

**Configuration that requires a restart** (cannot be safely hot-switched, warning "needs process restart to take effect" is output when changed):

| Configuration | Reason |
|------|------|
| `router.cors.*` / `router.security.*` | Middleware is written into FastAPI at service startup, cannot be safely hot-switched at runtime |
| `storage.use_global_db` | SQLite file handle is already opened at runtime, switching paths is unsafe |
| `storage.sqlite.busy_timeout` | busy_timeout is applied via PRAGMA at connection establishment, already opened connections do not refresh with configuration changes |

> **What if editing and saving goes wrong midway?** If a transient syntax error occurs while editing `config.toml`, the framework will **retain the last valid configuration** and output diagnostic logs, rather than broadcasting an empty configuration to all components (avoiding `on_config_update` receiving empty values and mistakenly reverting to defaults).

### Internal Breakdown of Hot Reload Chain

"How does each component know when the configuration is changed?" — Behind the scenes is a detection → reload → broadcast chain:

```mermaid
flowchart TD
    A["External edit config.toml"] --> B{"Who detects first?"}
    B -->|"Background watcher thread<br/>Polls mtime every 5 seconds"| C["_check_file_change determines change"]
    B -->|"Code reads configuration<br/>Cache exceeds 60 seconds"| C
    C --> D["_load_config re-parses TOML"]
    D --> E{"Parsing successful?"}
    E -->|"No (syntax error)"| F["Retains last valid configuration<br/>Does not broadcast, outputs diagnostic log"]
    E -->|"Yes"| G["lifecycle.emit config.updated<br/>Carries old_config / new_config"]
    G --> H["Each component listener responds<br/>(logger / scope / command / GC ... )"]
```

**Two detection paths** (either one suffices, both can serve as fallback):

| Path | Mechanism | Trigger Timing |
|------|------|---------|
| Background watcher | Daemon thread `config-watcher` polls file `mtime` every **5 seconds** | At most 5 seconds after external file modification |
| Lazy detection | Any `getConfig()` read, if cache exceeds **60 seconds** first checks file | Next time configuration is read |

> **Framework does not self-harm**: When `setConfig()` writes to disk, it records the "mtime written by itself," and the watcher excludes it when comparing, treating only **external edits** as changes.

**Two types of configuration change events**:

| Event | Triggerer | Data | Typical Scenario |
|------|--------|------|---------|
| `config.set` | Code / Dashboard calls `setConfig()` | `{key, old_value, new_value}` | Single key write (template generation, status recording, runtime configuration change) |
| `config.updated` | External edit detected by watcher/lazy detection | `{old_config, new_config, config_file}` | Manual edit of `config.toml` |

> `setConfig()` defaults to **delayed write for 5 seconds** (batching multiple writes), `immediate=True` writes immediately. The watcher detects external modifications and only updates the in-memory cache, **does not** write external changes back to the file.

**List of automatic responders** (both event types are usually subscribed, response content is consistent):

| Component | Listener | Response |
|------|------|------|
| Logger | `config.set` + `config.updated` | Reapplies level/file/directory segmentation/memory limit/format/exclude level (with change detection, no change if unchanged) |
| Scope | `config.updated` | Rebuilds scope binding cache |
| Command System | `config.updated` | Parses prefix/case sensitivity/space prefix/@bot must/ignore other mentions parameters, takes effect on the next message |
| Adapter Concurrency | `config.set` + `config.updated` | Invalidates and rebuilds semaphore for `handler_max_concurrency` |
| Active GC | `config.set` + `config.updated` | Immediately restarts GC background task for `proactive_gc_*` |
| Adapter | Routes to `on_config_update` | Each adapter's `on_config_update(old, new)` callback |
| Module | Routes to `on_config_update` | Each module's `on_config_update(old, new)` callback |
| Storage | `config.updated` | `use_global_db` change only warns (needs restart) |
| Router | `config.updated` | `cors.*` / `security.*` change only warns (needs restart) |

## Configuration Reading and Deletion API

### getAllConfig: Full Configuration Snapshot

Instead of directly reading private `_cache` (external reading of private attributes is not protected by version compatibility):

```python
config = sdk.config.getAllConfig()     # Deep copy snapshot, in-place modification does not affect framework state
config["ErisPulse"]["server"]["port"]
```

The view口径 is consistent with `getConfig`: `setConfig()` / `delete` changes are already reflected, and the content is strictly consistent with the delayed write to disk.

### delConfig: Delete Configuration Key

`setConfig(key, None)` only sets it to empty, the key remains in the file; `delConfig` removes the key from the file:

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # Delayed write
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # Write immediately
```

- Supports dot-separated paths; returns `False` if the key does not exist
- Writes follow the comment-preserved path, the rest of the file content and order are unaffected
- Reuses `config.set` event broadcast (with `new_value=None`): existing listeners for adapters/modules zero changes to perceive deletion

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
ignore_other_mentions = false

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
# For container / no file mounting scenarios, PEM content can be inlined (prioritized over certfile/keyfile path)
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
| auto_start | boolean | true | Whether to automatically start the routing server during `sdk.init()`. Setting to `false` skips the routing server startup (pure event/no WebUI scenario) |
| ssl_certfile | string | empty | SSL certificate file path |
| ssl_keyfile | string | empty | SSL private key file path |
| ssl_cert | string | empty | **Inlined PEM certificate content** (not a path). When used together with `ssl_key`, it prioritizes over `ssl_certfile`/`ssl_keyfile`; the framework temporarily writes and constructs the SSL context, then immediately deletes the temporary file |
| ssl_key | string | empty | **Inlined PEM private key content** (not a path), semantics same as above |

> **Port occupation is not a fatal error**: If the framework detects that the `port` is already occupied at startup, it will skip the routing server startup and issue a warning, **adapters and modules will run normally** (only HTTP/WS/SSE routing and WebUI are unavailable). When troubleshooting "the robot runs but the WebUI is not accessible," first confirm the port.

## Master System Configuration

The master system is used to identify the "master" account of the framework (such as the bot administrator). `master.users` supports three writing styles:

```toml
[ErisPulse.master]
# Style 1: Global master (effective on all platforms, including newly added platforms later)
users = ["123456", "789012"]

# Style 2: Specify master only by platform (dict)
# users = { yunhu = ["123456"], telegram = ["789012"] }

# Style 3: Coexistence of global and platform-specific (dict with global key for global master bucket)
# users = { global = ["123456"], yunhu = ["789012"] }
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| users | array / object | empty | List of master accounts. `list` form is global master (effective on all platforms); `dict` form specifies by platform (key is platform name, `global` key is global master bucket), value is the list of master accounts for that platform |

> **Regarding new platforms**: Both `list` form and `dict`'s `global` bucket are "define once, effective on all platforms," no need to modify configuration after接入新平台; platform-specific entries only take effect for the same-named (including prefix/wildcard tolerant match) platform. `master.add(None, uid)` persists to `global` bucket, existing platform entries are unaffected.

Code checks via `master.is_master(event)` or `master.is_master(platform, user_id)` each time, real-time reads configuration (supports hot reload, no restart needed):

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("Hello master")
```

### Decision Chain and Runtime Add/Delete

Master decision chain is **configuration master → runtime record → provider chain**:

```python
from ErisPulse.Core import master

master.is_master(event)                      # Determine from event
master.is_master("yunhu", "123")             # Explicit determination
master.add("yunhu", "123")                   # Add at runtime (default persistent; persist=False only in memory)
master.remove("yunhu", "123")                # Remove (default persistent)
master.list()                                # Aggregate: {"global": [...], "<platform>": [...]}
```

### Custom Identity Source (Provider)

In addition to configuration, you can register a custom identity source: `fn(platform, user_id) -> bool`, where built-in identity sources (configuration + runtime records) are not matched, tried in sequence, and any provider allowing is recognized as a master. Suitable for integrating adapter administrator interfaces, database roles, and other external identity systems.

Registration entry `master.provider` supports both decorator and function-style writing, and unregistration is unified through the unregistered function's `fn.unregister()`:

```python
from ErisPulse.Core import master

# Style 1: Decorator (persistent identity source, recommended)
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # Custom determination logic

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # Unregister when no longer needed

# Style 2: Function-style (register during module load / unregister during unload)
fn = master.provider(admin_provider)
fn.unregister()
```

> Provider exceptions are caught and skipped, not blocking the identity determination chain. Binding instance methods cannot attach `unregister`, and scenarios requiring paired registration/unregistration should use **module-level functions**.

### User Priority: Master Effect Range Decided by User

The `master=True` of a command is only a **developer's default**: users can override or loosen it via `ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false` (see [Unified Event Override Configuration](#unified-event-override-configuration-eventoverrides), explicit user configuration takes effect).

## Logging Configuration

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # Explicit log file list (mutually exclusive with log_dir, higher priority)
log_dir = "logs"                  # Log output directory (auto-created). After setting, automatically segment and rotate logs into `erispulse.log` in the directory, with `log_rotation` automatic segmentation; mutually exclusive with `log_files`, `log_files` has higher priority
log_rotation = "size"         # Segmentation method: "size" / "date" / "none"
log_max_size_mb = 10          # Single file size limit (MB) in size mode
log_backup_count = 5          # Number of retained historical log files
log_rotation_when = "midnight"  # Date mode rotation cycle: S/M/H/D/midnight
memory_limit = 1000             # Maximum number of log entries per module in memory (0 = turn off memory log copy)
total_memory_limit = 5000       # Total number of memory log entries across all modules (0 = unlimited). When exceeded, oldest records are discarded according to rotation strategy (prioritizing modules with the most entries), independent of single-module `memory_limit`
exclude_levels = ["EVENT"]
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| level | string | INFO | Log level: TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL (TRACE is the lowest level, outputs detailed framework internal debugging information) |
| format | string | rich | Log output format: `rich` (colored, default), `plain` (plain text without color, suitable for log collection/pipeline redirection), `json` (JSON structured, suitable for ELK, etc.) |
| log_files | array | empty | List of log output files (explicit paths, no segmentation) |
| log_dir | string | "logs" | Log output directory (auto-created). After setting, writes to `erispulse.log` in the directory and automatically segments and rotates according to `log_rotation`; mutually exclusive with `log_files`, `log_files` has higher priority |
| log_rotation | string | size | Segmentation method: `size` (by size) / `date` (by time) / `none` (no segmentation) |
| log_max_size_mb | float | 10 | Single file size limit (MB) in size mode, rotates to `.1`/`.2` backup when exceeded |
| log_backup_count | integer | 5 | Number of retained historical log files, oldest backups are automatically deleted when exceeded |
| log_rotation_when | string | midnight | Date mode rotation cycle: `S`/`M`/`H`/`D`/`midnight` (default daily at midnight) |
| memory_limit | integer | 1000 | Number of log entries saved in memory per module; `0` means turn off memory log copy (no longer writes to memory, existing records are retained) |
| total_memory_limit | integer | 5000 | Total number of memory log entries across all modules (0 = unlimited). When exceeded, oldest records are discarded according to rotation strategy (prioritizing modules with the most entries), independent of single-module `memory_limit` |
| exclude_levels | array | empty | Levels to exclude. Logs of excluded levels are **completely discarded** (not written to memory, not pushed to Dashboard or other subscribers, not printed, not written to file). Supports hot reload |

You can also dynamically switch at code level:

```python
from ErisPulse.Core import logger

# Segment by size: 10MB per file, retain 5 copies
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# Segment by time: Rotate daily at midnight, retain 7 copies
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` and related segmentation configuration require ErisPulse **2.8.0+**.

> **Privacy Protection**: Message sending and receiving content is recorded at the **EVENT level** (numerical value 21). Setting `exclude_levels = ["EVENT"]` prevents the backend (such as the Dashboard log panel) from seeing message content in groups/private chats, while not affecting logs of other levels.

In addition to configuration files (supporting hot reload), you can also switch equivalent capabilities at runtime with code—use `/privacy on|off`-like management commands without writing configuration:

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # Dynamically block a level (same semantics as exclude_levels configuration)
logger.allow_level("EVENT")          # Restore this level
logger.list_excluded_levels()        # View currently blocked levels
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
| enable_lazy_loading | boolean | true | Whether to enable lazy loading of modules |
| uninit_timeout | integer | 30 | Graceful shutdown timeout (seconds), forcibly terminates after exceeding. 0 means no timeout set |
| strict_mode | integer | 0 | Strict mode level, see below "Strict Mode" explanation |
| handler_max_concurrency | integer | 64 | Maximum number of concurrent Task for event handlers, setting it larger increases throughput but increases memory usage |
| handler_queue_max_pending | integer | 4096 | Backpressure for event flood: maximum number of pending handler Tasks per platform, when exceeded, new event handler Tasks are directly discarded and a WARNING is recorded (discard count can be checked in troubleshooting); `0` means unlimited |
| offline_bot_expiry | integer | 3600 | Automatic expiration time for offline bot records (seconds), 0 means never expire |
| plugins_dir | string / list | "plugins" | Local plugin folder (relative to project root); new/removed/modified plugin files are automatically discovered by the hot reload watcher |
| watch_ignore_dirs | list | built-in list | Directories to ignore for hot reload file monitoring (`.venv`/`.git`/`__pycache__` etc.); non-empty list **replaces** the built-in list, `[]` means no directory is ignored |
| watch_include_plugin_dirs | boolean | true | Whether `epsdk run --reload` hands over the plugin directory to the plugin hot reload watcher for precise handling (single module reload), and excludes it from full monitoring |
| event_dedupe | boolean | true | Event idempotent deduplication: duplicate delivery (connection layer retransmit / gateway retransmit) of the same event ID is only distributed once |
| cross_account_policy | string | "off" | Cross-account duplicate handling policy: when the same physical message is received by multiple accounts, how to handle it — `off` does not associate (events are distributed as usual, default); `mark` injects the top-level `multi_receipt` field (pointing to the first handled event) into the copy and distributes as usual, modules read the field to decide; `drop` drops the copy at the distribution entry (framework-level deduplication, modules are unaware). Copies that match the receiving account itself (at `user_id` / `account_id`) are not associated (at mention privilege retained); the policy supports hot reload, changes take effect immediately |
| session_accounts | table | {} | Session account binding: `{"platform_name": {"session_id": "account_bot_id"}}`, binding the session to a unique account — only the binding account distributes, other account copies are discarded (independent of `cross_account_policy` and takes effect as soon as configured; at mention privilege retained). Session ID is recommended in the format `"group:123"` prefix (isolating same numerical private chat sessions), bare key `"123"` compatible write matches all session types; real-time reads configuration, hot reload takes effect |
| memory_tracing | boolean | false | Memory tracing (tracemalloc): enables tracing memory and top allocation points in `/metrics` and memory snapshots, no longer misuses RSS for growth threshold — about 2x CPU overhead for allocation paths — enable for troubleshooting, disable by default; hot reload, takes effect on the next active GC round |

Example of session account binding (recommended prefix key format):

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### Active GC Configuration

After SDK initialization, an active GC background task is started, periodically performing Python GC and internal resource cleanup (such as offline bot cleanup). All parameters support hot reload, and changes immediately restart the task.

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | Recycling interval (seconds), supports decimals. 0 means disable active GC |
| proactive_gc_generation | integer | 0 | Regular round recycling generation (0/1/2, clamped to 0..2). Note that `gc.collect(2)` is equivalent to full recycling, default 0 keeps it lightweight; deep recycling is triggered periodically by `proactive_gc_full_every` |
| proactive_gc_full_every | integer | 20 | Full recycling every N rounds, 0 means disable periodic full recycling. Full recycling is subject to the `proactive_gc_memory_growth_mb` threshold |
| proactive_gc_memory_growth_mb | integer | 32 | Full recycling memory growth threshold (MB): compared to the last full recycling memory baseline (prioritizing tracemalloc, then RSS), full recycling is only performed when the growth reaches this value. 0 means no threshold set |
| proactive_gc_idle_only | boolean | false | When enabled, Python GC is skipped in event flood (there are uncompleted pending handlers) to avoid pauses and message processing competition; internal resource recycling is unaffected |
| proactive_gc_gen0_min | integer | 500 | Minimum garbage quantity for regular round recycling: `gc.get_count()[0]` below this value directly skips (empty rounds are nearly zero overhead). 0 means always recycle |

> **2.7.1 Change**: The default `proactive_gc_generation` was adjusted from `2` to `0`, and `proactive_gc_full_every` from `0` to `20`. Previously `generation=2` meant full recycling every round; the new default maintains coverage while significantly reducing idle round overhead. Explicitly configured old values still follow literal semantics.

### Strict Mode

Strict mode controls the handling strategy for components that are non-compliant or fail during the loading phase. Modern modules/adapters should inherit the corresponding base classes (`BaseModule`/`BaseAdapter`); components that do not inherit the base class affect the framework's context system and default cleanup, potentially leading to resource leaks.

> **2.5.2 Change**: The default level was adjusted from `1` (skip) to `0` (lenient) to reduce loading issues for new users. Components that do not inherit the base class are still attempted to load with a warning, rather than being directly rejected. To restore the previous behavior, explicitly set `strict_mode = 1`.

| Level | Name | Behavior |
|------|------|------|
| 0 | Lenient (Default) | Violations only warn, components that do not inherit the base class are still attempted to load (compatibility with old components) |
| 1 | Strict-Skip | Reject components that do not inherit the base class and skip them, other components start normally |
| 2 | Strict-Fatal | Collect all violations and report them together, then terminate the entire startup |

In all levels, "loading/registration/initialization phase errors" from components themselves are always skipped; the difference lies in:

- **0 → 1**: The only behavior change is that components that do not inherit the base class change from "still loaded" to "skipped."
- **1 → 2**: All violations (not inheriting the base class, loading failure, registration failure, initialization failure, etc.) are upgraded to fatal, collected at the startup checkpoint and reported as a violation list before terminating.

#### Exception List

If certain components temporarily cannot migrate (for example, dependent on old modules), you can add them to the exception list. Components listed here will still be loaded according to the lenient mode, even if they are non-compliant:

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> When a component is rejected by strict mode, the log will clearly indicate how to resume loading (add to the exception list or lower the level).

#### Integration with CLI

The `epsdk run` pre-start self-check (config file parseability, mandatory configuration completeness of components) by default follows this configuration: if not 0, check failure will refuse startup, 0 will only warn and continue. You can also temporarily switch without changing the configuration: `epsdk run --strict` will enable self-check and strict level for this run (level only increases, transmitted to the running process via `ERISPULSE_FRAMEWORK_STRICT_MODE` environment variable), `--no-strict` temporarily lowers to lenient and only warns.

## Storage Configuration

Since version 2.8.0, the storage engine supports three asynchronous backends, with **identical APIs and one-click configuration switching**:

| Backend | Driver | Installation | Features |
|------|------|------|------|
| SQLite (Default) | aiosqlite | Ready to use out of the box | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | Existing MySQL infrastructure, multi-instance sharing |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | Strong transaction capability, high concurrency |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres"
use_global_db = false     # Only for SQLite: use the global database in the package data/config.db

[ErisPulse.storage.sqlite]     # Only effective when backend = "sqlite"
busy_timeout = 5000       # Write lock wait limit (milliseconds, PRAGMA busy_timeout)

[ErisPulse.storage.mysql]      # Effective when backend = "mysql"
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
# charset = "utf8mb4"
# pool_min = 1
# pool_max = 10

[ErisPulse.storage.postgres]   # Effective when backend = "postgres"
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
# pool_min = 1
# pool_max = 10
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| backend | string | sqlite | Storage backend: `sqlite` / `mysql` / `postgres`, switching requires zero code changes |
| use_global_db | boolean | false | Only for SQLite: whether to use the global database in the package instead of the project-specific database |
| storage.sqlite.busy_timeout | int | 5000 | Only for SQLite: write lock wait limit (milliseconds, PRAGMA busy_timeout); increasing extends the patience of write lock queuing, changes require a restart to take effect |
| storage.mysql.* | table | see above | MySQL connection parameters (host / port / user / password / database / charset / pool) |
| storage.postgres.* | table | see above | PostgreSQL connection parameters (host / port / user / password / database / pool) |

Environment variables are also supported for overriding (Docker / 12-factor): `ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`.

> [!TIP]
> - Connection parameter changes require a framework restart to take effect; connection pool creation transient failures automatically retry with exponential backoff
> - Before switching backends, use a verification script to self-check: `python tests/devs/test_storage_backend_verify.py --backend mysql`
> - For complete explanations of transactions, dialect differences, and custom backends, see [Storage Backends](../advanced/storage-backends.md)

## Web Service and Routing Configuration

The complete configuration items for the web server and routing (`[ErisPulse.server]` / `[ErisPulse.router]`) — host / port / auto_start / ssl, CORS and security headers (`router.cors.*` / `router.security.*`, changes require a restart), and interface rate limiting (`router.rate_limit.*`, `rate_limit_trust_proxy` determines whether to use proxy headers or peer address as the rate limiting key, which must be verified when reverse proxy deployment) — are documented in [Routing System](../advanced/router.md) and [Deployment Guide](deployment.md).

## Interaction Session Configuration

Parameters for interactive waiting / session mutual exclusion leases (`[ErisPulse.interaction]`, including `checkpoint_ttl` for the expiration time of conversation checkpoints) are documented in [Conversation Multi-turn Dialogue](../advanced/conversation.md) and [Interaction Session System](../advanced/interaction.md).

## Event Configuration

### Command Configuration

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = false
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| prefix | string | / | Command prefix |
| case_sensitive | boolean | true | Whether to distinguish case (whether `/Help` and `/help` are different commands) |
| allow_space_prefix | boolean | false | Whether to allow space as a prefix |
| must_at_bot | boolean | false | Whether to require mentioning the bot to trigger the command (private chat is not restricted) |
| ignore_other_mentions | boolean | false | Whether to ignore commands when the message mentions other accounts. The determination of this account takes two perspectives: `self.user_id` and `self.account_id`; the mention set only contains mention segments with `user_id` (broadcast mentions like `@all` are not counted), messages with no mention or mentioning this account are matched as usual; private chat is not restricted |

### Message Configuration

```toml
[ErisPulse.event.message]
ignore_self = true
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| ignore_self | boolean | true | Whether to ignore messages from the robot itself |

> Event deduplication has three layers, each handling a different type of duplication: `event_dedupe` (framework, duplicate delivery of the same event ID) → `ignore_self` (this section, messages from the robot itself) → `cross_account_policy` (framework, duplicate content from multiple accounts). The layered responsibilities are detailed in [Adapter Core Concepts](../developer-guide/adapters/core-concepts.md).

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
| enabled | boolean | true | Whether to automatically record inbound/outbound messages (after disabling, historical records are still queryable) |
| max_per_session | int | 50 | Number of entries retained per session (0 = disable session trimming) |
| ttl_hours | float | 168.0 | Global retention duration (hours, 0 = never clean up) |
| self_echo | string | bot | Inbound bot echo (when `self.user_id == user_id`, such as OneBot `report-self-message`) handling: `bot` = record as bot and mark `meta.self_echo`; `skip` = do not record; `user` = record as user (old behavior) |

> Risks and audits of retention policies are detailed in [Session Inbox](../advanced/transcript.md); attribution fields (`sender` / `meta`) and outbound ownership (`meta.module`) are also detailed in that document.

## Internationalization Configuration

```toml
[ErisPulse.i18n]
language = "auto"
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| language | string | auto | The display language for the framework's built-in text. Set to `auto` to automatically detect the system language, or set to a specific code: `zh-CN`, `zh-TW`, `en`, `ja`, `ru` |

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

> `setConfig` defaults to delayed writing (batched every ~5 seconds to file), use `immediate=True` to persist immediately. Configuration changes trigger the `config.set` lifecycle event.

## Scope Configuration (scope)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope declares "what scope it applies to" — which modules are available in what platform / Bot / session (① module dimension), which events are received by what user / group / Bot / adapter (② identity dimension), and which outbound calls a module can initiate (③ outbound dimension):

```toml
[ErisPulse.scope]
default_allow = true        # Global fallback (false = implicit deny strict mode; does not affect outbound dimension)
cache_size = 1024           # LRU cache size

# ① Module dimension (priority: session > Bot > platform; entries support exact / glob / re: regex)
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# Sub-level binding with merge = true merges with lower priority entries (default overall overwrite)
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② Identity dimension (priority: user > session > Bot > adapter; only allow or deny in each level)
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # All events of this platform are discarded at the entry
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # User keys support glob / re: regex
deny = ["u_bad", "spam_*"]

# ③ Outbound dimension (default all allowed; rules are inline tables, entries support exact / glob / re: regex)
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # Deny all sending
api = { allow = ["get_*"] }               # Allow only standard query APIs
request = { deny = true }                 # Deny processing requests
```

| Configuration Item | Type | Description |
|---------|------|------|
| `scope.default_allow` | boolean | Global fallback: allow/deny for modules/identity not matched by rules (`true`) |
| `scope.cache_size` | integer | LRU cache size (default 1024) |
| `scope.platforms / bots / sessions` | table | ① Module tiered binding: `{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② Identity tiered binding: `{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ Outbound rules: `{allow=[...], deny=true|[...]}` (actions are send / api / request) |

> Detailed explanation and runtime API (dimensional `sdk.scope.set_module()` / `set_identity()` / `set_action()`, determination `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`, and dictionary-style fallback `get()` / `set()` / `delete()`) are detailed in [Scope](../advanced/scope.md).

## Unified Event Override Configuration (event.overrides)

Unified override system: Overriding any module handler behavior by **event type** without modifying the module code. Standard OneBot12 event types (meta / message / notice / request) and extended types (command) each have their own configurable parameters:

```toml
[ErisPulse.event.overrides]

# message: Text trigger conditions (AND with code-side conditions)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta: detail_type whitelist (entries support exact / glob / re: regex)
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command (extended type): Implement parameter override (user priority; disable via acl deny)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # Override to only allow framework master (false opens developer's master restriction)
hidden = true               # Hide in help list
aliases = ["rs"]            # Effective alias

# acl (command exclusive): Command user allow/deny list (command name supports glob / re: regex, exact key priority)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]  # User identifier "platform:user_id"
deny = ["onebot11:u_bad"]

# ACL fallback: Allow commands without ACL config (true) / strictly deny (false)
acl_default_allow = true
```

| Configuration Item | Type | Description |
|---------|------|------|
| `event.overrides.message.<module>` | table | Text condition: `{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | Module-level parameter override (scalar like `hidden = true`) |
| `event.overrides.command.<module>.<command>` | table | Command-level override (command-level priority) |
| `event.overrides.acl.<command name>` | table | User allow/deny list: `{allow=[...], deny=[...]}` |
| `event.overrides.acl_default_allow` | boolean | ACL fallback: Allow commands without ACL config (true) / strictly deny (false) |

> Runtime API (after `from ErisPulse.Core.Event import overrides`, call `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` by type sub-namespace, or access via `sdk.Event.overrides`) is detailed in [Event Handling Basics · Event Override](../getting-started/event-handling.md#event-override).

## Next Steps

- **Continue with the L1 path**: Next article [Error Handling](../advanced/errors.md), learn how to write error handling that does not drag down the framework
- **Don't want to write TOML manually**: Use `epsdk config` interactive wizard to fill in declarative configuration items, see [CLI Command Reference · config](cli-reference.md#config)
- **Don't want to modify the configuration file during deployment**: Use environment variables to override configuration items, combined with the Docker usage in [Deployment Guide](deployment.md)