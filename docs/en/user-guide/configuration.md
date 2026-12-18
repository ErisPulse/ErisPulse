# Configuration File Guide

> [!NOTE]
> **L1 Core Must-Read** — One of the five core documents in the "Read Path" on the homepage, essential for module development.

> This document explains the framework's own configuration file `config/config.toml`: what each section does, which settings support hot reloading, and how to override them with environment variables. For third-party module configuration items, please refer to the module's own documentation.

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

When the framework starts, it creates a `config.lock` lock file in the project root's runtime state directory **`.erispulse/`** and holds it until the process exits (used to detect multiple instances sharing the configuration directory; prior to 2.10, the `.erispulse_config.lock` file in the `config/` directory would be automatically cleared on the first startup after an upgrade). If the log shows a warning like "Detected that the configuration file may be in use by another ErisPulse instance," it means there are **two or more ErisPulse processes writing to the same configuration file** (typical scenario: multiple containers mounted with the same host `config/` directory) — concurrent writes will overwrite each other, so each instance should use a separate configuration directory.

### Sensitive Configuration Not in the Database

The configuration file contains sensitive information such as tokens (token/API key): the framework initialization and `epsdk init` will automatically generate a `.gitignore` in the `config/` directory (with just one line `*` — **all files in the directory are not included in version control, and the ignore file itself is also excluded**) if it doesn't already exist. The `.erispulse/` runtime state directory (instance lock, CLI runtime state file) is considered local machine state, and the project template's `.gitignore` already ignores it by default.

## Configuration Loading Error Handling

When the framework loads `config.toml`, it distinguishes three error states and provides **actionable diagnostic information**, rather than silently falling back to default configurations:

| Error State | Trigger Condition | Framework Behavior |
|---------|---------|---------|
| File Missing | `config.toml` does not exist | Normal first startup, silently uses empty configuration (no warning) |
| TOML Syntax Error | File exists but format is invalid (e.g., missing quotes, unbalanced parentheses) | Outputs **line/column number and reason** of the error, and **retains the last valid configuration to continue running** (changes in this file do not take effect) |
| Permission/Other Error | No read permission, IO error, etc. | Outputs **clear reason** and **retains the last valid configuration to continue running** |

> **Note:** "Last valid configuration" ≠ default configuration: if the file is damaged, the framework uses the **last successfully parsed configuration before this startup** (if the file is damaged during runtime, it uses the old value), rather than resetting all configuration items to factory defaults. When troubleshooting, do not assume "the configuration has been reset."

For example, if you accidentally write the configuration as `port = 8000` (missing quotes for a string), the log will output something like:

```
[ERROR] [Config] Configuration file config/config.toml has a syntax error (line 3, column 1): ...
[WARNING] [Config] Failed to read configuration file. Continuing with the last valid configuration, changes in this file did not take effect — please fix and reload or restart
```

This allows you to immediately locate the issue at the **default INFO level** instead of being confused about why your configuration changes didn't take effect.

> **What if you edit the configuration file while the robot is running?** If you manually edit `config.toml` during robot operation and introduce a syntax error, the framework will output "Configuration file is damaged (syntax error, line X), unable to merge and write — please fix the configuration file and restart" when it next attempts to write (merge configuration), rather than a confusing "write failed." The configuration items to be written are retained and will not be lost.

## Comment Retention and Minimal Disk Write

**Comments and key order in config.toml are fully retained after the framework writes:** whether through code `setConfig()`, CLI configuration wizard save, or adapter/module first-generation configuration template, the framework only modifies the relevant keys, and your comments and sorted order are not erased or reordered (based on the tomlclass lossless TOML engine, untouched content is preserved byte-for-byte, and the original CRLF/LF line endings are not changed).

The framework keeps disk writes minimal:

- **Framework default configurations are not automatically written:** `gc`, `scope`, `transcript`, etc., built-in defaults only reside in memory; config.toml only contains keys you explicitly set, keeping it minimal. Refer to `config/config.full.example` in the project for the complete configurable items, copy them to config.toml as needed and modify (unconfigured items always use built-in defaults, behavior remains unchanged)
- **`config.full.example` is automatically maintained:** regardless of whether `epsdk init` has been executed, as long as the framework is started (`epsdk run` / `main.py`), `config/config.full.example` will be automatically generated if it is missing; the first line is marked as framework-managed; when the generator content updates (e.g., new configuration items, newly installed components) on startup, it will refresh once; deleting/changing the first line switches to manual takeover, and the framework will no longer overwrite
- **Adapter/module configuration templates:** generated as a template with comments (field descriptions as comments) on first initialization; fields marked as `example` are not written to disk, only recorded in `config.full.example` for reference
- **Declarative comment re-reading:** comments in the configuration file are documentation itself — `ep doctor` and configuration validation failure messages will reference the original comments in the file (even if you manually changed the comments, the message follows the file's current state), no need to refer to the documentation to find field meanings during error reporting

## Environment Variable Override

The framework supports using environment variables to **override** `ErisPulse.*` configuration items (suitable for Docker/containerization/CI deployment, no need to modify `config.toml`).

Naming convention: change the dot-separated path `ErisPulse.<section>.<key>` to all uppercase, replace `.` with `_`, and add the `ERISPULSE_` prefix:

| Configuration Item | Environment Variable | Example Value |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

Behavior description:
- **Highest priority:** Environment variables override "configuration file" and "default values," automatically converting to the original value type (e.g., `bool` / `int` / `float` / comma-separated `list` / string)
- **Not persistent:** Override only takes effect during runtime and is not written back to `config.toml`
- **Supports hot reload:** After modifying environment variables during runtime, combined with configuration listening reload, it takes effect

```bash
# Docker deployment example: no need to modify config.toml, directly override port
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> Note: `ErisPulse.server.port` and other framework configurations accessed via `get_server_config()` APIs are affected by environment variable overrides.

### Module Configuration Environment Variable Binding (2.9.0+)

Module-specific declarative configurations (`ConfigClass`) support field-level environment variable binding — declare `env` in `field(metadata=...)`:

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

- **Priority:** Environment variable > `config.toml` > declared default value (configuration file hot reload maintains this priority)
- **Type conversion:** Environment variable values are automatically converted according to field annotations — `str` remains unchanged, `int` / `float` / `bool` (e.g., `true` / `1` / `yes` / `on`) are automatically converted, `list` / `dict` are parsed via JSON; if conversion fails, ignore the override (fallback to configuration file / default value) and output a warning
- **One declaration, everywhere effective:** Configuration reading, hot reload, and validation use the same pipeline; configuration panel Schema will mark the `env` name, and `config.toml` template comments will also prompt available environment variables (template does not write actual values of environment variables, avoiding leakage)
- **Fully compatible:** Fields without `env` declaration behave unchanged; directly instantiating ConfigClass (without framework configuration pipeline) is unaffected by environment variables

```bash
# Docker deployment example: no need to modify config.toml, directly inject module key
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **Configuration class vs. model field, which to choose?** Configuration class manages "how the module operates" (behavioral parameters, hot reload), while ORM's `Field()` manages "what data the user generated" (database tables, queries). Both share the same constraint vocabulary and validator engine; refer to the comparison table in [Data Model Layer · When to Use Which Declaration](../developer-guide/orm.md#when-to-use-which-declaration).

## Configuration Hot Reload

Since version 2.7.0, the framework has provided **systematic support for configuration hot reload**. After external modification of `config.toml` (background watcher checks every 5 seconds), or code calling `setConfig()`, components automatically respond:

| Component | Hot Reloadable Configuration | Behavior |
|------|----------------|------|
| **Logger** | `logger.level` / `log_files` / `log_dir` (including segmentation parameters) / `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | Automatically reapplies (with change detection) |
| **Command System** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | Takes effect on the next message |
| **Adapter Concurrency** | `framework.handler_max_concurrency` | Invalidates cached semaphore, rebuilds with new values |
| **Proactive GC** | `framework.proactive_gc_*` | Configuration changes immediately restart GC tasks, supporting runtime adjustment/disable/reenable |
| **Event Deduplication/Cross-Account** | `framework.event_dedupe` / `cross_account_policy` | Lazy cache invalidates, next event reads new values |
| **Session Account Binding** | `framework.session_accounts` | Reads in real-time for each event, changes take effect immediately |
| **Memory Tracing** | `framework.memory_tracing` | Takes effect on the next proactive GC round (tracemalloc cannot safely reset frame count) |
| **Master System** | `master.users` | Each `is_master()` check reads in real-time, no restart needed |
| **Module/Adapter Configuration** | Their respective configuration items | Triggers `on_config_update(old, new)` callback |

**Configurations that require restart** (cannot be safely reloaded, warning is output when changed "restart process for effect"):

| Configuration | Reason |
|------|------|
| `router.cors.*` / `router.security.*` | Middleware is written into FastAPI at service startup, cannot be safely reloaded at runtime |
| `storage.use_global_db` | SQLite file handle is already open at runtime, switching paths is unsafe |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | Applied via PRAGMA at connection establishment: new connections use new values, opened connections do not refresh with configuration |

> **What if editing and saving goes wrong midway?** If a transient syntax error occurs while editing `config.toml`, the framework will **retain the last valid configuration** and output diagnostic logs, not broadcasting an empty configuration to all components (avoiding `on_config_update` receiving empty values and mistakenly reverting to default).

### Internal Hot Reload Chain Breakdown

"How do components know when the configuration is changed?" — Behind this is a detection → reload → broadcast chain:

```mermaid
flowchart TD
    A["External edit config.toml"] --> B{"Who detects first?"}
    B -->|"Background watcher thread<br/>Polls mtime every 5 seconds"| C["_check_file_change determines change"]
    B -->|"Code reads configuration<br/>Cache exceeds 60 seconds"| C
    C --> D["_load_config re-parses TOML"]
    D --> E{"Parsing successful?"}
    E -->|"No (syntax error)"| F["Retains last valid configuration<br/>Does not broadcast, outputs diagnostic log"]
    E -->|"Yes"| G["lifecycle.emit config.updated<br/>Carries old_config / new_config"]
    G --> H["Components listen and respond<br/>(logger / scope / command / GC ... )"]
```

**Two detection paths** (either one suffices, both can serve as fallback):

| Path | Mechanism | Trigger Timing |
|------|------|---------|
| Background watcher | Daemon thread `config-watcher` polls file `mtime` every **5 seconds** | At most 5 seconds after external file edit |
| Lazy detection | Any `getConfig()` read, if cache exceeds **60 seconds**, first checks file | Next time configuration is read |

> **The framework will not hurt itself:** When `setConfig()` writes to disk, it records the "mtime written by itself," and the watcher excludes it when comparing, recognizing only **external edits** as changes.

**Two types of configuration change events:**

| Event | Trigger | Data | Typical Scenario |
|------|--------|------|---------|
| `config.set` | Code / Dashboard calls `setConfig()` | `{key, old_value, new_value}` | Single key write (template generation, status recording, runtime configuration change) |
| `config.updated` | External edit detected by watcher/lazy detection | `{old_config, new_config, config_file}` | Manually edit `config.toml` |

> `setConfig()` defaults to **delayed 5 seconds disk write** (merges multiple writes), `immediate=True` writes immediately. The watcher detects external changes and only updates the in-memory cache, **does not** write external changes back to the file.

**List of automatic responders** (both event types usually subscribe, response content is consistent):

| Component | Listener | Response |
|------|------|------|
| Logger | `config.set` + `config.updated` | Level/file/directory segmentation/memory limit/format/exclude level re-applies (with change detection, no change is made) |
| Scope | `config.updated` | Scope binding cache rebuilds |
| Command System | `config.updated` | Prefix/case sensitivity/allow space prefix/must at bot/ignore other mentions parsing parameters refresh, takes effect on next message |
| Adapter Concurrency | `config.set` + `config.updated` | `handler_max_concurrency` invalidates and rebuilds semaphore |
| Proactive GC | `config.set` + `config.updated` | `proactive_gc_*` immediately restarts GC background tasks |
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

The view口径 is consistent with `getConfig`: `setConfig` / `delete` changes are reflected, and the content strictly matches the delayed disk write.

### delConfig: Delete Configuration Key

`setConfig(key, None)` only sets it to empty, the key remains in the file; `delConfig` removes the key from the file:

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # Delayed write
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # Write immediately

```

- Supports dot-separated paths; returns `False` if the key does not exist
- Disk write follows the comment retention path, file content and order are unaffected
- Reuses `config.set` event broadcast (`new_value=None`): existing listeners for adapters/modules zero change to perceive deletion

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
# In container / no file mounting scenarios, PEM content can be inlined (prioritized over certfile/keyfile path)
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
| auto_start | boolean | true | Whether to automatically start the routing server during `sdk.init()`. Setting to `false` skips the routing server startup (for pure event scenarios without WebUI) |
| ssl_certfile | string | empty | SSL certificate file path |
| ssl_keyfile | string | empty | SSL private key file path |
| ssl_cert | string | empty | **Inline PEM certificate content** (not a path). When used together with `ssl_key`, it takes precedence over `ssl_certfile`/`ssl_keyfile`; the framework temporarily writes the certificate content to build the SSL context and immediately deletes the temporary file |
| ssl_key | string | empty | **Inline PEM private key content** (not a path), semantic same as above |

> **Port occupation is not a fatal error:** If the framework detects that the `port` is already occupied during startup, it will skip the routing server startup and issue a warning, **adapters and modules will still run normally** (only HTTP/WS/SSE routing and WebUI are unavailable). When troubleshooting "the robot runs but the WebUI cannot open," first confirm the port.

## Master System Configuration

The master system is used to identify the "framework master" account (such as the bot administrator). `master.users` supports three writing methods:

```toml
[ErisPulse.master]
# Writing method one: global master (effective for all platforms, including newly added platforms)
users = ["123456", "789012"]

# Writing method two: master specified only by platform (dict)
# users = { yunhu = ["123456"], telegram = ["789012"] }

# Writing method three: global + platform-specific coexistence — dict's global key is the global master bucket
# users = { global = ["123456"], yunhu = ["789012"] }
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| users | array / object | empty | Master account list. `list` form is global master (effective for all platforms); `dict` form specifies by platform (key is platform name, `global` key is the global master bucket), value is the master account list for that platform |

> **Regarding new platforms:** `list` form and `global` bucket in `dict` are both "define once, effective for all platforms," no need to modify the configuration for newly added platforms; platform-specific entries only take effect for platforms with the same name (including prefix/wildcard tolerant matching). `master.add(None, uid)` persists to the `global` bucket, existing platform entries are unaffected.

Code checks via `master.is_master(event)` or `master.is_master(platform, user_id)` are real-time reads of the configuration (supports hot reload, no restart needed):

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("Hello Master")
```

### Determination Chain and Runtime Add/Delete

The master determination chain is **Configuration Master → Runtime Record → Provider Chain**:

```python
from ErisPulse.Core import master

master.is_master(event)                      # Determine from event
master.is_master("yunhu", "123")             # Explicit determination
master.add("yunhu", "123")                   # Add at runtime (default persists; persist=False only in-memory)
master.remove("yunhu", "123")                # Remove (default persists)
master.list()                                # Aggregate: {"global": [...], "<platform>": [...]}
```

### Custom Identity Source (Provider)

In addition to configuration, custom identity sources can be registered: `fn(platform, user_id) -> bool`, built-in identity sources (configuration + runtime records) are not matched, then try one by one, if any provider allows, it is recognized as the master. Suitable for connecting adapter administrator interfaces, database roles, and other external identity systems.

Registration entry `master.provider` supports both decorator and function-style writing, and unregistration is unified through the `unregister()` on the registered function:

```python
from ErisPulse.Core import master

# Method one: decorator (persistent identity source, recommended)
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # Custom determination logic

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # Unregister when not needed

# Method two: function-style (register during module load / unregister during unload)
fn = master.provider(admin_provider)
fn.unregister()
```

> Provider exceptions are caught and skipped, not blocking the identity determination chain. Binding instance methods cannot attach `unregister`, for scenarios requiring paired registration/unregistration, use **module-level functions**.

### User Priority: Master's Effective Scope Decided by the User

The `master=True` of the command is only the **developer's default**: the user can override or relax it via
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false` (see [Unified Event Override Configuration](#unified-event-override-configuration-eventoverrides), user's explicit configuration takes effect).

## Logging Configuration

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # Explicit log file list (mutually exclusive with log_dir, higher priority)
log_dir = "logs"                  # Log output directory (automatically created). After setting, automatically segment and rotate logs into `erispulse.log` in the directory, with `log_rotation` automatic segmentation; mutually exclusive with `log_files`, `log_files` has higher priority
log_rotation = "size"         # Segmentation method: "size" / "date" / "none"
log_max_size_mb = 10          # Single file size limit (MB) in size mode
log_backup_count = 5          # Number of retained historical log files
log_rotation_when = "midnight"  # Date mode rotation cycle: S/M/H/D/midnight
memory_limit = 1000             # Number of log entries per module in memory (0 = turn off memory log copy)
total_memory_limit = 5000       # Total number of log entries in memory for all modules (0 = unlimited). When exceeded, old records are discarded according to the rotation strategy (prioritizing modules with the most entries), independent of the single module `memory_limit`
exclude_levels = ["EVENT"]
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| level | string | INFO | Log level: TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL (TRACE is the lowest level, outputs detailed debugging information of the framework) |
| format | string | rich | Log output format: `rich` (colored, default), `plain` (plain text without color, suitable for log collection/pipeline redirection), `json` (JSON structured, suitable for ELK, etc.) |
| log_files | array | empty | List of log output files (explicit paths, no segmentation) |
| log_dir | string | "logs" | Log output directory (automatically created). After setting, logs are written into `erispulse.log` in the directory and automatically segmented according to `log_rotation`; mutually exclusive with `log_files`, `log_files` has higher priority |
| log_rotation | string | size | Segmentation method: `size` (by size), `date` (by time), `none` (no segmentation) |
| log_max_size_mb | float | 10 | Single file size limit (MB) in size mode, logs rotate to `.1`/`.2` backups after exceeding, with the file size limit |
| log_backup_count | integer | 5 | Number of retained historical log files, oldest backups are automatically deleted when exceeded |
| log_rotation_when | string | midnight | Date mode rotation cycle: `S`/`M`/`H`/`D`/`midnight` (default: midnight every day) |
| memory_limit | integer | 1000 | Number of log entries saved in memory per module; `0` means turning off memory log copy (no longer writing to memory, existing records are retained) |
| total_memory_limit | integer | 5000 | Total number of log entries in memory for all modules; `0` means unlimited. When exceeded, old records are discarded according to the rotation strategy (prioritizing modules with the most entries), independent of the single module `memory_limit` |
| exclude_levels | array | empty | Levels to exclude. Logs of excluded levels are **completely discarded** (not written to memory, not pushed to Dashboard or other subscribers, not printed, not written to file). Hot reload supported |

You can also dynamically switch at code level:

```python
from ErisPulse.Core import logger

# Segment by size: single file 10MB, retain 5 copies
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# Segment by date: rotate daily at midnight, retain 7 copies
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` and segmentation-related configurations require ErisPulse **2.8.0+**.

> **Privacy Protection:** Message content is recorded at the **EVENT** level (value 21). Setting `exclude_levels = ["EVENT"]` allows the backend (such as the Dashboard log panel) to not see message content in each group/private chat, while not affecting logs of other levels.

In addition to configuration file (supports hot reload), you can also switch equivalent capabilities at runtime using code — for `/privacy on|off`-like management commands, there is no need to write configuration:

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
| uninit_timeout | integer | 30 | Graceful shutdown timeout (seconds), force termination after exceeding. 0 means no timeout |
| strict_mode | integer | 0 | Strict mode level, see below "Strict Mode" explanation |
| handler_max_concurrency | integer | 64 | Maximum concurrent Task number of event handler, set larger to improve throughput but increase memory usage |
| handler_queue_max_pending | integer | 4096 | Event flood queue backpressure: maximum pending handler Task number per platform, discard new event's handler Task and log WARNING when exceeded (discard count can be checked in troubleshoot排查中); `0` means unlimited |
| offline_bot_expiry | integer | 3600 | Automatic expiration time (seconds) of offline Bot records, 0 means never expire |
| plugins_dir | string / list | "plugins" | Local plugin folder (relative to project root directory); new/removed/modified plugin files are automatically discovered by hot reload watcher |
| watch_ignore_dirs | list | built-in list | Directories ignored by hot reload file monitoring (`.venv`/`.git`/`__pycache__` etc.); non-empty list **replaces** built-in list, `[]` means ignore no directory |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` whether to hand over plugin directories to precise plugin hot reload watcher (single module reload), and exclude from full monitoring |
| event_dedupe | boolean | true | Event idempotency deduplication: duplicate events (connection layer retransmit / gateway retransmit) are only distributed once |
| cross_account_policy | string | "off" | Cross-account duplicate handling policy: when the same physical message is received by multiple accounts, how to handle — `off` does not associate (events are distributed as usual, default); `mark` injects top-level `multi_receipt` field (pointing to the first received event) into the copy and distributes as usual, modules read the field to decide; `drop` directly discards the copy at distribution entrance (framework-level deduplication, modules are unaware). Copies that match the receiving account itself (e.g., `user_id` / `account_id`) are not associated (mention priority retained); the policy supports hot reload, changes take effect immediately |
| session_accounts | table | {} | Session account binding: `{"platform name": {"session ID": "account bot_id"}}`, binding session to only one account — only the bound account receives, other account copies are discarded (independent of `cross_account_policy` and effective as soon as configured; mention priority retained). Session ID is recommended to use prefix format `"group:123"` (isolate sessions with the same numeric value), bare key `"123"` is compatible writing matching all session types; real-time reads configuration, hot reload takes effect |
| memory_tracing | boolean | false | Memory tracing (tracemalloc): enables `/metrics` and memory snapshots to output traced memory and top allocation points, growth threshold no longer misuses RSS; about 2x CPU overhead for allocation path — enable for troubleshooting, disable by default; hot reload, takes effect on next proactive GC round |

Example of session account binding (recommended prefix key format):

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### Proactive GC Configuration

After SDK initialization, a proactive GC background task is started, periodically executing Python GC and internal resource cleanup (e.g., offline Bot cleanup). All parameters support hot reload, and the task restarts immediately when changes are made.

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | GC interval (seconds), supports decimal. 0 means disable proactive GC |
| proactive_gc_generation | integer | 0 | Regular round GC generation (0/1/2, clamped to 0..2). Note that `gc.collect(2)` is equivalent to full GC, default 0 keeps it lightweight; deep GC is triggered periodically by `proactive_gc_full_every` |
| proactive_gc_full_every | integer | 20 | Full GC every N rounds, 0 means disable periodic full GC. Full GC is constrained by the `proactive_gc_memory_growth_mb` threshold |
| proactive_gc_memory_growth_mb | integer | 32 | Full GC memory growth threshold (MB): compared to the memory baseline after the last full GC (prefers tracemalloc, then RSS), full GC is only executed when the growth reaches this value. 0 means no threshold |
| proactive_gc_idle_only | boolean | false | If enabled, skip Python GC during event floods (there are unfinished pending handlers), avoiding pauses and message processing competition; internal resource cleanup is unaffected |
| proactive_gc_gen0_min | integer | 500 | Minimum garbage amount for regular round GC trigger: `gc.get_count()[0]` below this value directly skips (empty rounds nearly zero overhead). 0 means always perform GC |

> **2.7.1 Change:** The default `proactive_gc_generation` is adjusted from `2` to `0`, and `proactive_gc_full_every` is adjusted from `0` to `20`. Previously `generation=2` meant full GC every round; the new default keeps coverage while significantly reducing idle overhead. Explicitly configured old values still follow literal semantics.

### Strict Mode

Strict mode controls the handling strategy for components that are non-compliant or fail during the loading phase. Modern modules/adapters should inherit the corresponding base class (`BaseModule`/`BaseAdapter`); components that do not inherit the base class affect the framework's context system and fallback cleanup, potentially causing resource leaks.

> **2.5.2 Change:** The default level is adjusted from `1` (skip) to `0` (lenient), to reduce loading issues for new users on initial use. Components that do not inherit the base class are still attempted to be loaded with a warning, instead of being directly rejected. If you need to restore the old behavior, explicitly set `strict_mode = 1`.

| Level | Name | Behavior |
|------|------|------|
| 0 | Lenient (default) | Violations only warn, components that do not inherit the base class are still attempted to be loaded (compatible with old components) |
| 1 | Strict-Skip | Reject components that do not inherit the base class and skip, other normal startup |
| 2 | Strict-Fatal | Collect all violations and report them uniformly, then terminate the entire startup |

Under all levels, "loading/registration/initialization phase errors" (component self-crashes) are always skipped; the difference is:

- **0 → 1:** The only behavioral change is that "not inheriting the base class" changes from "still loaded" to "skipped."
- **1 → 2:** All violations (not inheriting the base class, loading failure, registration failure, initialization failure, etc.) upgrade to fatal, collected at the startup check point and reported as a violation list before terminating.

#### Exemption List

If certain components temporarily cannot migrate (e.g., dependent on old modules), they can be added to the exemption list. Components listed here will still be loaded according to the lenient mode, even if they are non-compliant:

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> When a component is rejected by strict mode, the log will clearly prompt how to restore loading (add to the exemption list or lower the level).

#### Integration with CLI

The startup pre-check of `epsdk run` (configuration file parseability, completeness of component required configuration) follows this configuration by default: if not 0, check failure will reject startup, 0 will only warn and continue. You can also temporarily switch without changing the configuration: `epsdk run --strict` will enable both self-check and strict level this time (level only increases, transmitted to the running process via `ERISPULSE_FRAMEWORK_STRICT_MODE` environment variable), `--no-strict` temporarily lowers to lenient and only warns.

## Storage Configuration

The storage engine supports three asynchronous backends, with **completely consistent APIs and one-click configuration switching**. SQLite is built-in; MySQL / PostgreSQL are provided by separate official backend packages since 2.13, `ErisPulse[mysql]` / `ErisPulse[postgres]` extras are retained for compatibility:

| Backend | Driver | Installation | Characteristics |
|------|------|------|------|
| SQLite (Default) | aiosqlite | Ready to use (built-in) | Zero configuration, single file, WAL concurrency |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL` (or `pip install ErisPulse[mysql]`) | Existing MySQL infrastructure, multi-instance sharing |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres` (or `pip install ErisPulse[postgres]`) | Strong transaction capability, high concurrency |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite" (default) / "mysql" / "postgres" / installed external storage backend
use_global_db = false     # Only for SQLite: use global database in package instead of project-specific database

[ErisPulse.storage.sqlite]     # Only effective when backend = "sqlite"
journal_mode = "WAL"           # Journal mode: WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # Synchronous level: NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # Write lock wait limit (milliseconds, PRAGMA busy_timeout)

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

The configuration items of each backend are declared by the backend itself, and the unconfigured items take the default values; the connection parameters are explained in detail in [Storage Backends](../advanced/storage-backends.md#connection-parameters).

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| backend | string | sqlite | Storage backend registration name: built-in `sqlite`; `mysql` / `postgres` available after installing corresponding independent packages; or installed external storage backend. Zero code change for switching; explicitly reports error if pointing to uninstalled backend, does not silently fall back to sqlite |
| use_global_db | boolean | false | Only for SQLite: whether to use the global database in the package instead of the project-specific database |
| storage.sqlite.journal_mode | string | WAL | Only for SQLite: journal mode (case-insensitive), `WAL` supports concurrent read and write; other values and risks see [Storage Backends](../advanced/storage-backends.md#connection-parameters) |
| storage.sqlite.synchronous_mode | string | NORMAL | Only for SQLite: synchronous level (case-insensitive), `NORMAL` balances speed and safety |
| storage.sqlite.busy_timeout | int | 5000 | Only for SQLite: write lock wait limit (milliseconds, PRAGMA busy_timeout); increasing extends patience for write lock queuing, changes require restart to take effect |
| storage.mysql.* | table | see above | MySQL connection parameters (host / port / user / password / database / charset / pool_min / pool_max); requires installing ErisPulse-Storage-MySQL |
| storage.postgres.* | table | see above | PostgreSQL connection parameters (host / port / user / password / database / pool_min / pool_max); requires installing ErisPulse-Storage-Postgres |

Connection parameters can also be overridden by environment variables (Docker / 12-factor): `ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`.

> [!TIP]
> - After changing connection parameters, the framework needs to be restarted to take effect; if the connection pool creation fails instantly, it automatically retries with exponential backoff
> - After upgrading to 2.13, users who have used mysql / postgres need to install the corresponding independent package (or via extras), the configuration values remain unchanged
> - Use a verification script to check before switching backends: `python tests/devs/test_storage_backend_verify.py --backend mysql`
> - Complete explanations of transactions / dialect differences / custom backends see [Storage Backends](../advanced/storage-backends.md)

## File Resource Configuration (file)

The framework's default backend (built-in local backend) for OneBot12 file model (`upload_file` / `get_file`):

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
| enabled | boolean | true | Framework default file backend switch (false means file actions return to adapter pass-through) |
| dir | string | config/files | Local backend storage directory (content-addressable sha256 deduplication; relative to project root directory) |
| quota_mb | int | 512 | Directory capacity limit (MB, 0 = unlimited; exceeding is eliminated by least recently accessed) |
| max_file_mb | float | 64.0 | Single file size limit (MB, 0 = unlimited; exceeding is rejected to store, prevents large attachments/media from instantly filling the quota) |
| ttl_hours | int | 168 | File expiration time (hours, calculated from last access; 0 = never expire, lazy cleanup) |
| inbound_pin | boolean | false | Inbound media arrival pre-fetch (event construction time background parses all media segments and stores into framework file backend, issues `ep:` file_id; default closed, closed means parse on-demand in `event.get_files()` / `event.get_file()` consumption) |

> - Framework-issued `file_id` is of the form `ep:<sha256>` (same content, same id); `ep:` prefix id is parsed by framework, platform-native id is parsed by the adapter that produced it
> - File actions first pass through the adapter; adapter returns `10002` when framework falls back, native implementation returns success as usual (no capability declaration marker needed)
> - Each file operation reads values at each time, hot reload takes effect immediately; `dir` changes do not migrate existing files
> - Action contract and return codes see [API Action Standard §3.5](../standards/api-action-spec.md)

## Web Service and Routing Configuration

Web server and routing ([ErisPulse.server] / [ErisPulse.router]) complete configuration items — host / port / auto_start / ssl, CORS and security headers ([router.cors.*] / [router.security.*], changes require restart), interface rate limiting ([router.rate_limit.*], `rate_limit_trust_proxy` determines rate limiting based on proxy header or peer address, important to check when reverse proxy deployment) — see [Routing System](../advanced/router.md) and [Deployment Guide](deployment.md).

## Interaction Session Configuration

Interaction wait / session mutual exclusion lease parameters ([ErisPulse.interaction], including `checkpoint_ttl` for session checkpoint expiration duration) see [Conversation Multi-turn Dialogue](../advanced/conversation.md) and [Interaction Session System](../advanced/interaction.md).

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
| ignore_other_mentions | boolean | true | When a message starts with a mention of another account, it does not match the command, only the beginning of the message (the first text segment before the mention segment): `@instanceB /help` does not trigger this instance, while `/ban @someone` where `@` is treated as a command parameter is not affected. The determination of the current account uses `self.user_id` and `self.account_id` two identities; the mention set only contains mention segments with `user_id` (broadcast mentions like `@everyone` are not counted), messages that do not mention or mention the current account are matched as usual; if the event does not carry the `self` field (the adapter does not produce it), no judgment is made, allowing passage; private chat is not restricted |

### Message Configuration

```toml
[ErisPulse.event.message]
ignore_self = true
```

| Configuration Item | Type | Default Value | Description |
|---------|------|---------|------|
| ignore_self | boolean | true | Whether to ignore messages from the robot itself |

> Event deduplication consists of three layers, each handling a different type of duplication: `event_dedupe` (framework, duplicate event id re-delivery) → `ignore_self` (this section, robot's own messages) → `cross_account_policy` (framework, duplicate content-level copies from multiple accounts). The layered responsibilities are detailed in [Adapter Core Concepts](../developer-guide/adapters/core-concepts.md).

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
| enabled | boolean | true | Whether to automatically record inbound/outbound messages (disabling stops writing, history remains queryable) |
| max_per_session | int | 50 | Number of entries retained per session (0 = disable session trimming) |
| ttl_hours | float | 168.0 | Global retention duration (hours, 0 = never clean up) |
| self_echo | string | bot | Handling of inbound bot echo (when `self.user_id == user_id`, such as OneBot `report-self-message`): `bot` = record as bot and mark `meta.self_echo`; `skip` = do not record; `user` = record as user (old behavior) |

> Risks and audit of retention policies are detailed in [Session Inbox](../advanced/transcript.md); attribution fields (`sender` / `meta`) and outbound ownership (`meta.module`) are also detailed in this document.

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
| enabled | boolean | true | Event record master switch (disabling stops recording API/connection/inbound events) |
| api | boolean | true | Adapter API call records (actions/status/time/consumption/desensitized parameter summary) |
| connection | boolean | true | Connection status records (adapter and bot online/offline/WebSocket connection disconnect) |
| events | boolean | true | Inbound non-message event records (notice/request, etc.; message body in inbox) |
| meta_events | boolean | false | Meta heartbeat event archiving (large volume, default off) |
| max_rows | int | 5000 | Maximum number of rows retained (keep the latest; 0 = do not trim by row count) |
| ttl_hours | float | 72.0 | Global expiration duration (hours, 0 = never expire) |

> Table structure, desensitization contract, and panel timeline integration are detailed in [Event Records](../advanced/records.md).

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

Read and write configuration in the module:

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

> `setConfig` defaults to delayed write (approximately every 5 seconds batch save to file), setting `immediate=True` immediately persists. Configuration changes trigger the `config.set` lifecycle event.

## Scope Configuration (scope)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope declares "**what scope it applies to**" — which modules are available in what platform/Bot/session (① module dimension), whether events are received for what user/group/Bot/adapter (② identity dimension), and which outbound calls a module can initiate (③ outbound dimension):

```toml
[ErisPulse.scope]
default_allow = true        # Global default (false = implicit rejection strict mode; does not affect outbound dimension)
cache_size = 1024           # LRU cache size

# ① Module dimension (priority: session > Bot > platform; entries support exact / glob / re: regular expressions)
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# Sub-level binding write merge = true merges with lower priority entries (default overall overwrite)
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② Identity dimension (priority: user > session > Bot > adapter; each level only writes allow or deny)
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # Drop all events from this platform at the entry
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # User keys support glob / re: regular expressions
deny = ["u_bad", "spam_*"]

# ③ Outbound dimension (default all allowed; rules are inline tables, entries support exact / glob / re: regular expressions)
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # Completely deny sending
api = { allow = ["get_*"] }               # Only allow query-type standard APIs
request = { deny = true }                 # Deny handling requests
```

| Configuration Item | Type | Description |
|---------|------|------|
| `scope.default_allow` | boolean | Global default: allow/deny for modules/identity not matched by rules (`true`) |
| `scope.cache_size` | integer | LRU cache size (default 1024) |
| `scope.platforms / bots / sessions` | table | ① Module three-level binding: `{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② Identity four-level binding: `{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<action>` | table | ③ Outbound rules: `{allow=[...], deny=true|[...]}` (action takes send / api / request) |

> Detailed explanation and runtime API (dimensional `sdk.scope.set_module()` / `set_identity()` / `set_action()`, determination `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`, and dictionary-style fallback `get()` / `set()` / `delete()`) see [Scope](../advanced/scope.md).

## Unified Event Override Configuration (event.overrides)

Unified override system: override any module handler behavior by **event type**, without modifying module code. OneBot12 standard types (meta / message / notice / request) and extended types (command) each have their own configurable parameters:

```toml
[ErisPulse.event.overrides]

# message: text trigger condition (AND with code-level condition)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta: detail_type whitelist (entries support exact / glob / re: regular expressions)
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command (extended type): implement parameter override (user priority; disable via acl deny)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # Override to only framework master (false opens developer's master restriction)
hidden = true               # Hide in help list
aliases = ["rs"]            #生效别名

# acl (command exclusive): command user whitelist/blacklist (command name and user identifier entries support exact / glob / re: regular expressions)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # User identifier "platform:user_id", glob like onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACL fallback: allow (true) / strictly deny (false) commands without ACL configuration
acl_default_allow = true
```

| Configuration Item | Type | Description |
|---------|------|------|
| `event.overrides.message.<module>` | table | Text condition: `{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | Module-level parameter override (scalar like `hidden = true`) |
| `event.overrides.command.<module>.<command>` | table | Command-level override (command-level priority) |
| `event.overrides.acl.<command>` | table | User whitelist/blacklist: `{allow=[...], deny=[...]}` (user identifier entries support exact / glob / `re:` regular) |
| `event.overrides.acl_default_allow` | boolean | ACL fallback: allow (true) / strictly deny (false) commands without ACL configuration |

> Runtime API (after `from ErisPulse.Core.Event import overrides`, call `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` by type sub-namespace, or access via `sdk.Event.overrides`) see [Event Handling Introduction · Event Override](../getting-started/event-handling.md#event-override-does-not-modify-module-code-override-the-behavior-of-any-event-type)

## Next Steps

- **Continue along the L1 path**: Next article [Exception Handling](../advanced/errors.md), learn to write error handling that won't crash the framework
- **Don't want to write TOML manually**: Use `epsdk config` interactive wizard to fill in declarative configuration items, see [CLI Command Reference · config](cli-reference.md#config)
- **Don't want to modify configuration files during deployment**: Use environment variables to override configuration items, combined with [Deployment Guide](deployment.md)'s Docker usage