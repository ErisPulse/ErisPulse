以下是 ErisPulse SDK 模块开发文档（知识库）。请基于文档内容回答；
文档未覆盖的 API 以 SDK 源码 docstring 为准，不要编造不存在的接口或行为。


---



================
ErisPulse 模块开发指南
================




====
框架理解
====


### 架构概览

# Architecture Overview

> [!TIP]
> **When to read this**: When you want to understand what the framework is doing behind the scenes—how a message flows, the order in which modules are initialized, what happens during hot reload, or when troubleshooting "why the framework behaves this way." If you only want to write handlers, see [Getting Started with Event Handling](getting-started/event-handling.md); otherwise, skip this.

A message from a user to a bot reply goes through several stages: adapter transformation, middleware, scope filtering, and priority-based scheduling. Modules are not all loaded at startup. This article uses diagrams to clearly illustrate this chain and explain what you can intervene at each stage.

## SDK Core Architecture

The following diagram shows the core modules of the SDK and their relationships:

```mermaid
graph TB
    SDK["sdk<br/>Unified Entry Point"]

    SDK --> Event["Event<br/>Event System"]
    SDK --> Lifecycle["Lifecycle<br/>Lifecycle Management"]
    SDK --> Logger["Logger<br/>Logging Management"]
    SDK --> Storage["Storage / env<br/>Storage Management"]
    SDK --> Config["Config<br/>Configuration Management"]
    SDK --> AdapterMgr["Adapter<br/>Adapter Management"]
    SDK --> ModuleMgr["Module<br/>Module Management"]
    SDK --> Router["Router<br/>Routing Management"]
    SDK --> Client["Client<br/>HTTP Client"]
    Event --> Command["command"]
    Event --> Message["message"]
    Event --> Notice["notice"]
    Event --> Request["request"]
    Event --> Meta["meta"]
    Event --> Conversation["Conversation<br/>Branch + Persistence"]

    AdapterMgr --> BaseAdapter["BaseAdapter"]
    BaseAdapter --> P1["Yunhu"]
    BaseAdapter --> P2["Telegram"]
    BaseAdapter --> P3["OneBot11/12"]
    BaseAdapter --> PN["..."]

    ModuleMgr --> BaseModule["BaseModule"]
    BaseModule --> CM["Custom Module"]

    BaseAdapter -.-> SendDSL["SendDSL<br/>Message Sending"]
```

### Core Module Description

| Module | Description |
|--------|-------------|
| **Event** | Event system, providing five types of event handling: command / message / notice / request / meta, and Conversation for multi-turn dialogue |
| **Adapter** | Adapter manager, managing registration, startup, and shutdown of multi-platform adapters |
| **Module** | Module manager, managing plugin registration, loading, and unloading, supporting dependency declaration and topological sorting |
| **Lifecycle** | Lifecycle manager, providing event-driven lifecycle hooks |
| **Storage** | SQLite-based key-value storage system, supporting generic SQL chain query |
| **Config** | TOML-formatted configuration file management |
| **Logger** | Modular logging system, supporting sub-loggers |
| **Router** | HTTP/WebSocket routing management, encapsulating underlying backends (currently FastAPI + Uvicorn) through an abstraction layer, supporting decorator routing, middleware, grouping, rate limiting, CORS |
| **Client** | Unified HTTP/WS client (previously `HttpClient` before 2.8.0, retains compatibility alias), encapsulating underlying request libraries (currently aiohttp) through an abstraction layer, providing request statistics, retry, logging, WebSocket client, ErisPulse exception system, etc. The client and server-side WebSocket share the `WebSocketConnectionBase` base class |

## Initialization Process

The following diagram shows the complete initialization process of `sdk.init()`:

```mermaid
flowchart TD
    A["sdk.init()"] --> B["Prepare Runtime Environment"]
    B --> B1["Load Configuration File"]
    B1 --> B2["Set Global Exception Handler"]
    B2 --> C["Adapter & Module Discovery"]
    C --> D{"Parallel Loading"}
    D --> D1["Load Adapter from PyPI"]
    D --> D2["Load Module from PyPI"]
    D1 & D2 --> E["Register Adapter"]
    E --> E1["Start Adapter"]
    E1 --> F["Register Module"]
    F --> F1{"Dependency Validation"}
    F1 -->|"Missing Dependency"| F2["Skip Module and Log Warning"]
    F1 -->|"Dependency Satisfied"| F3["Topological Sorting<br/>(Kahn Algorithm + Priority)"]
    F3 --> G["Initialize Modules in Order<br/>(Instantiation + on_load)"]
    F2 --> G
    G --> H["Start Router Server"]
    H --> K["Ready to Run"]
```

### Detailed Initialization Stages

> The complete initialization chain breakdown (Finder / Loader / Manager / Router), underlying entry points (`init()` / `init_task()` / `init_sync()`), and manual full startup are detailed in [Startup Process and Manual Control](advanced/startup.md).

## Event Handling Flow

The following diagram illustrates the complete message flow from the platform to the handler:

```mermaid
flowchart LR
    A["Platform Raw Message"] --> B["Adapter Receives"]
    B --> C["Convert to OneBot12 Standard"]
    C --> D["adapter.emit()"]
    D --> E["Execute Middleware Chain"]
    E --> F{"Event Dispatch"}
    F --> G1["command<br/>Command Handler"]
    F --> G2["message<br/>Message Handler"]
    F --> G3["notice<br/>Notice Handler"]
    F --> G4["request<br/>Request Handler"]
    F --> G5["meta<br/>Meta Event Handler"]
    G1 & G2 & G3 & G4 & G5 --> H["Handler Callback Execution"]
    H --> I["event.reply()<br/>Reply via SendDSL"]
    I --> J["Adapter Sends to Platform"]
```

### Detailed Event Handling Chain

The above diagram shows the outcome; below is a breakdown of what the framework does behind `adapter.emit()` — this is a three-layer dispatch chain:

```mermaid
sequenceDiagram
    participant P as Platform
    participant A as Adapter Bus Layer<br/>AdapterManager.emit
    participant T as Handler Task Layer<br/>_dispatch_handler_task
    participant E as Event Module Layer<br/>_process_event

    P->>A: Native Event
    A->>A: Extract platform/type/detail_type + raw fields
    A->>A: [Recv] Receive Log
    A->>A: lifecycle.adapter.event.receive (earliest hook)
    A->>A: Process self field (meta branch / Bot auto-registration)
    A->>A: Middleware Chain (serial, can rewrite event data)
    A->>A: Collect handlers (specific types + wildcard *)
    A->>A: Identity Access + Scope Filtering (silent discard/skip before creating Task)
    A->>T: asyncio.create_task (fire-and-forget)
    A->>A: lifecycle.adapter.event.dispatched (final hook)
    T->>T: Get Concurrency Semaphore (default limit 64)
    T->>E: Call Event Module-registered Handlers
    E->>E: lifecycle.event.pre_process
    E->>E: ignore_self (messages ignore self by default)
    E->>E: Group by priority: high → low, serial between groups, concurrent within groups
    E->>E: Concurrent execution within group + field merging (conflict warning)
    E->>E: Check stop() after group to block lower priority
    T->>T: Slow Log (warn if handler exceeds framework.handler_slow_threshold, default 10s; wait_reply time excluded from timeout)
```

**What the framework does at each step and what you can intervene:**

| Stage | What the framework does | What you can intervene |
|-------|-------------------------|------------------------|
| Receive | Extract standard fields, keep `{platform}_raw` raw data; write `[Recv]` log | Listen to `adapter.event.receive` to get earliest event |
| self field | Meta events go through connect/disconnect/heartbeat branches; regular events auto-register Bot and trigger `adapter.bot.online` | Listen to `adapter.bot.online` / `bot.offline` |
| Middleware | **Serial** execution, if return value is not None, replace event data | Register middleware to rewrite or intercept events |
| Dispatch Collection | First get specific type handlers, then get `*` wildcard handlers | — |
| Identity Dimension | Entry point checks if event is accepted based on user > session > Bot > adapter (`scope.is_identity_allowed`), **discard entire event if rejected** | Bind `ErisPulse.scope.identity` |
| Scope Filtering | Determine `scope.is_allowed` based on module owner (session level > Bot level > platform level), **silently skip if not passed** | Configure scope whitelist/blacklist |
| Dispatch | Each matching handler is an independent `asyncio.Task`, `emit()` **returns immediately without waiting** for handler completion | — |
| Priority | High priority groups execute first; **serial between groups, concurrent within groups** (each handler in group holds its own event copy, modified fields merged back into original event, conflicts warn) | `@command(..., priority=N)` / specify priority during registration |
| Blocking | After each group is processed, check `event.is_stopped()`, if hit, **no lower priority will be executed** | `event.mark_processed(stop=True)` / `event.done()` |

> **Common Misunderstandings**:
> 1. **Scope filtering is silent** — blocked handlers do not report errors or respond, only visible in TRACE-level logs (`core.scope.denied`). If your module does not receive messages, first check scope binding.
> 2. **Handlers are naturally concurrent** — the framework creates an independent Task for each handler, so you **do not need** to wrap it with `asyncio.create_task`.
> 3. **No blocking within same priority group** — `mark_processed(stop=True)` only prevents lower priority groups, handlers in the same group that have already started running will not be interrupted.
> 4. **Slow log threshold is configurable** — if a handler takes longer than `ErisPulse.framework.handler_slow_threshold` (default 10 seconds, hot reload effective), a WARNING is logged (`wait_reply` time is excluded from the timeout), but execution is not interrupted; event handlers and lifecycle hooks share this threshold.

> For details on module-level three-tier scope binding, identity dimension access control, and outbound action restrictions, see [Scope (scope)](advanced/scope.md); for event scope text filtering and command user ACL, see [Event Handling Introduction](getting-started/event-handling.md); for concurrency limit configuration, see [Configuration Guide](user-guide/configuration.md#Framework-Configuration).

## Lifecycle Events

The following diagram shows the order in which lifecycle events are triggered by the framework components:

```mermaid
flowchart LR
    subgraph Core["Core"]
        direction LR
        C1["core.init.start"] --> C2["core.init.complete"]
    end

    subgraph AdapterLife["Adapter"]
        direction LR
        A1["adapter.start"] --> A2["adapter.status.change"] --> A3["adapter.stop"] --> A4["adapter.stopped"]
    end

    subgraph ModuleLife["Module"]
        direction LR
        M1["module.load"] --> M2["module.init"] --> M3["module.unload"]
    end

    subgraph BotLife["Bot"]
        direction LR
        B1["adapter.bot.online"] --> B2["adapter.bot.offline"]
    end

    Core --> AdapterLife
    AdapterLife --> ModuleLife
    AdapterLife -.-> BotLife
```

### Listening to Lifecycle Events

> The complete event listening methods (`lifecycle.on()` / `once()` / `has_handlers()`), all lifecycle event lists and data formats are detailed in [Lifecycle Management](advanced/lifecycle.md).

## Module Loading Strategy

ErisPulse supports three module loading strategies, declared by `get_load_strategy()` returning a `ModuleLoadStrategy`:

```mermaid
flowchart TD
    A["Module Registered to ModuleManager"] --> B{"Load Strategy"}
    B -->|"lazy_load = true<br/>+ activate_on declared"| C["Create ModuleActivator Proxy"]
    B -->|"lazy_load = true<br/>No activate_on"| D["Create LazyModule Proxy"]
    B -->|"lazy_load = false"| E["Create Instance Immediately"]
    C --> F["Register Event/Command stub to Dispatcher"]
    F --> G["Mount to sdk Attribute"]
    G --> H["Event Arrival Triggers Activation"]
    H --> I["Instantiate + on_load() + Unregister stub"]
    D --> J["Mount to sdk Attribute"]
    J --> K["Initialize on First Attribute Access"]
    E --> L["Call on_load()"]
    L --> M["Mount to sdk Attribute"]
```

> For more details, see [Lazy Loading System](advanced/lazy-loading.md), [Lifecycle Management](advanced/lifecycle.md), and module documentation.

### Event-Driven Lazy Activation (`activate_on`) Trigger Architecture

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

`activate_on` allows modules to load only when the **first matching event/command arrives**, avoiding constant memory usage while ensuring no events are lost:

```mermaid
flowchart LR
    subgraph Declare["Module Declaration"]
        S1["get_load_strategy() returns<br/>ModuleLoadStrategy(activate_on=...)"] --> S2["activate_on Syntax:<br/>str / dict / list freely mixed"]
        S2 --> S2a["'message' → Event Type Level"]
        S2 --> S2b["{'notice': 'group_member_increase'}<br/>→ Type + detail_type"]
        S2 --> S2c["{'command': 'roll'}<br/>→ Command Trigger (short/long list)"]
        S2 --> S2d["{'command': {'name': 'dice', 'help': ...,<br/>'aliases': [...], 'hidden': ...}}<br/>→ Command Trigger (dict declaration)"]
    end

    subgraph Runtime["Runtime"]
        R1["ModuleActivator Registers stub"] --> R1a["Event stub → message/notice/request/meta manager<br/>priority ACTIVATION_STUB_PRIORITY (very low)"]
        R1 --> R1b["Command stub → Command Manager<br/>Placeholder command (mirrors help/usage/group/aliases/hidden in dict declaration)"]
        R1a --> R2{"Trigger Event Arrives"}
        R1b --> R2
        R2 --> R3["Filter by owner scope"]
        R3 --> R4["asyncio.Lock to prevent duplicate activation"]
        R4 --> R5["Instantiate module + call on_load()"]
        R5 --> R6["Unregister all stubs"]
        R6 --> R7["Event Forwarded to Real Handler"]
    end

    Declare --> Runtime
```

**Trigger Semantics Key Points:**

> The complete `activate_on` syntax (str / dict / list), command dict declaration, placeholder command help fallback chain, scope filtering, and failure semantics are in [Lazy Loading System](advanced/lazy-loading.md#Event-Driven-Lazy-Activation-activate_on).

## Local Plugin Folder Architecture

> [!NOTE]  
> This feature requires ErisPulse **2.8.0+**.

Local plugins (in the `plugins/` directory) do not need to be packaged for release. The framework automatically discovers and loads them at startup:

```mermaid
flowchart TD
    A["Project plugins/ directory<br/>(ErisPulse.framework.plugins_dir, supports multiple directories)"] --> B{"PluginFolderLoader.discover()"}
    B --> C["Single file: dice.py → Plugin name = filename"]
    B --> D["Package format: weather/ (with __init__.py) → Plugin name = directory name"]
    B --> E["Ignored: __pycache__ / _-prefixed / non .py / directories without __init__.py"]
    C --> F["Import module (spec_from_file_location)"]
    D --> G["Import module (sys.path + import_module)"]
    F --> H["Identify module class: Main (subclass of BaseModule) preferred, fallback to first subclass"]
    G --> H
    H --> I["Construct moduleInfo matching entry-point"]
    I --> J["ModuleLoader.load() merges<br/>local overrides PyPI installed packages with same name"]
    J --> K["Shared with installed package modules:<br/>enabled status / scope / meta / i18n / context"]
```

**Conventions and Features:**

- Plugin name source: filename for single files, directory name for package format
- Local plugins have `moduleInfo.meta.source == "plugin_folder"`, seamlessly coexisting with PyPI installed package modules
- When names match, local plugins take precedence (for local override and debugging), and disabled plugins also remove corresponding entry-point entries
- Plugin name equals top-level module name: If it conflicts with a standard library module or another already imported module from a different source, loading is rejected and a warning is issued (the former would globally shadow the standard library, the latter would return a different module)
- Auxiliary modules in the same directory as the plugin (`.py` files with `_` prefix, imported by the plugin) are purged and unloaded along with the plugin's purge/reload, removed from `sys.modules`, and reloaded from disk during hot reload

## Module Hot Reload Architecture

Hot reload is consistent across **all module sources**: local plugins (`plugins/` directory), runtime-registered modules (`sdk.module.register()`), and PyPI-installed packages can all be hot reloaded via `sdk.reload_module()` / `sdk.module.reload()`—**full reload is enabled by default** (clears import cache by top-level package name and re-exports dependent code; `full=False` provides a lightweight escape hatch); `sdk.reload_all_modules()` / `sdk.module.reload_all()` allows a single full reload of all registered modules (useful after pip batch upgrades to ensure all changes take effect):

```mermaid
flowchart TD
    A["sdk.enable_plugin_hot_reload()<br/>（Auto monitoring, only for local plugin directory）"] --> B["PluginReloadWatcher starts"]
    B --> C["PollingObserver (background daemon thread)<br/>Regularly compares .py file mtime"]
    C --> D{"Plugin file changed"}
    D --> E["Debounce change (default 1 second)"]
    E --> F["_handle_change parses plugin name<br/>(single file / package format)"]
    F --> G["asyncio.run_coroutine_threadsafe<br/>schedules back to main event loop"]
    G --> H["sdk.reload_module(name, full=True default)<br/>(can also be called manually for any module)"]
    H --> I["Syntax pre-check (file-by-file parsing)<br/>Fails if invalid, old instance continues serving"]
    I --> J["Unloads old instance (on_before_unload → on_unload)<br/>Collects dependents for cascading reload"]
    J --> K{"Module source?"}
    K -->|"plugin_folder"| L["Clears registration and plugin sys.modules<br/>Rescans plugins/ directory"]
    K -->|"runtime runtime registration"| M["Clears cache and re-exports by defined module<br/>Re-fetches by class name (guarding __main__)"]
    K -->|"PyPI installed package"| N["Clears registration + clears package by top_level<br/>sys.modules subtree + __pycache__ bytecode<br/>(falls back to old module object's top segment if metadata missing)<br/>Refreshes import cache and re-queries entry-point"]
    L --> O["Re-registers + reloads"]
    M --> O
    N --> O
    O --> P["Mounts new instance to sdk attribute<br/>Verifies new/old class identity (warns on fake reload)"]
    P --> Q["Cascades reload to dependents<br/>(full reload for plugins/runtime; default re-export for PyPI dependents)"]
    L -.->|"File deleted"| R["Removes from loaded results"]
    M -.->|"Definition unsafe for re-export"| R
    N -.->|"Entry-point disappeared (uninstalled)"| R
```

**The differences among the three sources only occur in discovery**, while pre-check, unload, and cascading reload are identical:

- **Local Plugins** (`moduleInfo.meta.source == "plugin_folder"`): After clearing `sys.modules` corresponding to the plugin name (including auxiliary modules in the same directory), rescan the `plugins/` directory; if the file is deleted, remove it from the loaded results.
- **Runtime-Registered** (`source == "runtime"`): Re-export by the defined module, re-fetch by class name, and rebuild registration; definitions in `__main__` / without source files are rejected for re-export (guarding warning, to avoid re-executing entry scripts).
- **PyPI-Installed Packages**: Clear the package's `sys.modules` subtree by `meta.top_level`, refresh the import cache (bypassing the 60-second entry-point cache), then re-query and re-import; if the entry-point disappears (uninstalled via pip), remove it from the loaded results.

**Default Semantics and Reliability Guarantees (2.11):**

- **Reload = Full Reload**: By default, clear `sys.modules` by top-level package name and re-export dependent code; `full=False` only clears metadata, and PyPI dependents are directly re-instantiated (a performance escape hatch for large dependency trees).
- **Syntax Pre-check Gate**: Before entering the unload process, perform file-by-file syntax parsing; if it fails, reject the reload—old instance remains unloaded and continues serving. Syntax errors never leave the module in a "half-dead" state (pre-check is skipped for very large packages exceeding file count limits).
- **Cache Fallback**: When `top_level` metadata is missing, derive the cleanup scope by two levels: "old module object `__name__` prefix → module class `__module__` prefix"; during reload, clear the source file bytecode cache (`__pycache__`) so even minor changes with the same timestamp and length take effect.
- **Identity Verification**: After successful reload, assert whether the new and old class identities have changed. If not changed (e.g., C extensions with unremovable cache), issue an explicit warning and include `identity_changed: false` in the `module.reload` event; `module.get_info()` exposes "registered version ≠ running version" via `running_identity` / `stale` fields.
- **Failures Are Traceable**: The load failure context (exception + traceback) can be directly queried via `module.last_error(name)` / `get_info()["last_error"]`, and the import cache for the failed module is cleaned up simultaneously—after modifying code, a subsequent reload will definitely read the new code.
- Reload forcibly activates modules that were previously lazy-loaded (explicit logs); `reload_all_modules()` maintains lazy-loading strategy, only reactivating modules that were loaded before the reload, while dormant (sleeping) modules remain dormant.
- `reload_all_modules()` reloads in dependency topological order; if a single module fails, it records diagnostics and skips it (no overall rollback—side effects from `on_unload` are irreversible, consistent with the best-effort semantics of single-module hot reload); scenarios where reload failures are rolled back are similarly handled, with logs clearly indicating that the old instance is in a concluded state.

## Adapter Hot Reload Architecture

Adapter code-level hot reload (2.11) is structurally identical to the module pipeline: `sdk.adapter.reload(adapter_name)` / `sdk.reload_adapter(adapter_name)` executes for both **local plugin** and **PyPI installed package** sources—

```mermaid
flowchart TD
    A["sdk.adapter.reload(Platform Name)"] --> B["Syntax Pre-check (File-by-file Parsing)<br/>Failure Rejects Reload, Old Adapter Continues Serving"]
    B --> C["Snapshot: adapterInfo / Instance / Startup State /<br/>Startup Task / Bots / sys.modules Entries"]
    C --> D["Unload (shutdown means cleanup:<br/>Routing/Event/Command/Task/Connection/bot offline + unregistration)"]
    D --> E["Clear Cache: __pycache__ Bytecode →<br/>sys.modules Subtree → invalidate_caches<br/>→ Finder Cache → Plugin Path Record"]
    E --> F{"Source?"}
    F -->|"Plugin Directory"| G["Re-scan plugins/ (discover_adapters)"]
    F -->|"PyPI Installed Package"| H["Re-query entry-point and re-import<br/>(top_level cleanup + class __module__ fallback)"]
    G --> I["Re-register + startup (Original Running State)<br/>Verify Class Identity (Fake Reload Warning)"]
    H --> I
    I --> J["adapter.reload Event<br/>identity_changed / version_old→new / was_started"]
    G -.->|"Plugin Deleted"| K["Remove from Load Result"]
    H -.->|"entry-point Disappeared"| K
    I -.->|"Failure"| L["Rollback: Restore sys.modules /<br/>Registration Stub / Instance / Startup State"]
```

**Differences from Module Pipeline:**

- Adapter has no lazy loading or dependency cascading: Reload **does not cascade** dependent other adapters (only warnings—dependent parties indirectly consume through the registry, no instance-level cascading semantics)
- Startup is an asynchronous chain (`startup` dispatched via `_run_adapter`, including dependency skipping and exponential backoff retry): Startup temporarily failing **does not judge reload failure** (code has been replaced), results are broadcast via `adapter.status.change`
- The instance reuse trap of `register()` (same class object reuses old instance) is covered by the "pyc cleanup + sys.modules clear + identity verification" three-piece set
- Lifecycle events: `adapter.reload` (payload carries `adapter_name` / `success` / `full` / `duration_ms` / `identity_changed` / `version_old→new` / `was_started` / `source`)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.



====
快速上手
====


### 快速开始

# Quick Start

> **This is your first step.** Run an ErisPulse robot from scratch in 5 minutes—see the result first, then expand each step.

## 60-Second Demo: Make the Bot Reply to You

**1. Install** (Python >= 3.11):

```bash
pip install ErisPulse
```

**2. Initialize the project**. The wizard will prompt you to set the project name, select the platform adapter to integrate, complete the configuration, and generate `main.py` and `config/config.toml`:

```bash
epsdk init
```

**3. Open `main.py` and replace it with these 9 lines of code**:

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("ping", help="Test if the bot is online")
async def ping_handler(event):
    await event.reply("Pong! The bot is running normally.")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

**4. Run**:

```bash
epsdk run main.py
```

The terminal will output framework startup logs and adapter connection information. At this point, send `/ping` to the bot on the platform you integrated, and it will reply:

> Pong! The bot is running normally.

Seeing this reply means the chain of the framework, adapter, and event handling has been successfully established. If it doesn't work, go directly to the end of the document for [Troubleshooting](#troubleshooting); if it works, continue reading to see what other options are available at each step.

## Installing ErisPulse: Three Ways

The above uses the most direct pip. Choose according to your environment:

### Install with pip

Ensure your Python version is >= 3.11, then install with pip:

```bash
pip install ErisPulse
```

If you have [uv](https://github.com/astral-sh/uv) installed, you can also use `uv pip install ErisPulse` for faster installation.

When you only want to install the `epsdk` command-line tool globally without polluting the project environment, we recommend `uv tool install`:

```bash
uv tool install ErisPulse
```

After installation, `epsdk` is globally available: when running in the project directory, it automatically detects the project’s `.venv` (using `epsdk install` to install into the project environment and `epsdk run` to run using the project environment), while the framework itself is provided by the tool environment. See [Installation Reference](user-guide/installation.md) for more details.

### One-Click Installation Script (Recommended for New Environments)

The installation script automatically detects your environment (Docker, Python, uv) and guides you to choose the most suitable installation method, supporting multiple languages (Chinese/English/Japanese/Russian/Traditional Chinese).

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> [!NOTE]
> The bash provided by macOS is version 3.2, so you need to execute `brew install bash` first.

The script will guide you through the following steps:

- **Docker Installation** (recommended if Docker is detected): Choose the image source (Docker Hub / GHCR), version channel (Stable / Pre-release), Dashboard management panel configuration, and port settings
- **Global CLI Installation (uv tool, recommended)**: Install `epsdk` as a global command, without a virtual environment; uv automatically manages Python (even if the system version is too low); when running in the project directory, it automatically detects the project’s `.venv`
- **Traditional Installation**: Automatically create a virtual environment, select the ErisPulse version, and optionally install the Dashboard management panel module

### Using Docker

The Docker image comes with the ErisPulse framework and Dashboard management panel, supporting `linux/amd64` and `linux/arm64` architectures.

```bash
# Download docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# Set the Dashboard token and start
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

<details>
<summary>Is Docker Hub unavailable?</summary>

Use the GitHub Container Registry image and modify the `image` in `docker-compose.yml`:

```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

After starting, access `http://<host>:8000/Dashboard` and log in using the set token.

## Initialize Project

### Interactive Initialization (Recommended)

```bash
epsdk init
```

This will start an interactive wizard that guides you through:
- Project name setting
- Log level configuration
- Server configuration (host and port)
- Adapter selection and configuration
- Project structure creation

### Quick Initialization

```bash
# Quick mode with a specified project name
epsdk init -q -n my_bot

# Or just specify the project name
epsdk init -n my_bot
```

### Manual Project Creation

If you prefer to create the project manually:

```bash
mkdir my_bot && cd my_bot
epsdk init
```

## Installing Modules

### Installing via CLI

```bash
epsdk install Yunhu AIChat
```

### Viewing Available Modules

```bash
epsdk list-remote
```

### Interactive Installation

Without specifying a package name, enter the interactive installation interface:

```bash
epsdk install
```

## Running the Project

```bash
# Run normally
epsdk run main.py

# Hot reload mode (recommended for development)
epsdk run main.py --reload
```

## Enable IDE Completion (Optional)

ErisPulse dynamically discovers modules/adapters, and IDEs cannot complete platform-specific methods by default.  
Run the following command to generate type stubs:

```bash
epsdk types
```

After generation, use the imported types as variable annotations to obtain precise completion (see [IDE Completion Guide](./getting-started/ide-completion.md)):

```python
from _ep_types import Yunhu
from ErisPulse import sdk

adapter: Yunhu = sdk.adapter.get("yunhu")
await adapter.Send.To("group", "123").Board(...)  # Completion for platform-specific methods
```

## Project Structure

After initialization, the project structure is as follows:

```
my_bot/
├── config/
│   └── config.toml          # Configuration file
└── main.py                  # Entry file

```

## Configuration File

Basic `config.toml` configuration:

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000

[ErisPulse.logger]
level = "INFO"

[Yunhu_Adapter]
# Adapter configuration
```



### 创建第一个机器人

# Create Your First Bot

> [!TIP]
> **When to read this**: Your bot is already running, and you want to write your first `/hello` command handler and understand what `sdk.run` and command decorators do. If you haven't installed ErisPulse, initialized a project, or run the project yet, complete the "Install", "Initialize Project", and "Run Project" steps in [5-Minute Quick Start](../quick-start.md) first; otherwise, skip this section.

Running through the quick start is just the first step—this guide walks you through writing your first command handler and explains what each line of code does within the framework.

## Step 1: Write Your First Command

Open `main.py` and write a simple command handler:

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="Send a greeting message")
async def hello_handler(event):
    """Handle the hello command"""
    user_name = event.get_user_nickname() or "friend"
    await event.reply(f"Hello, {user_name}! I am the ErisPulse bot.")

@command("ping", help="Test if the bot is online")
async def ping_handler(event):
    """Handle the ping command"""
    await event.reply("Pong! The bot is running normally.")

async def main():
    """Main entry function"""
    print("Starting ErisPulse...")
    
    # keep_running=True (default): The framework blocks and stays running until a shutdown signal is received (e.g., Ctrl+C)
    await sdk.run(keep_running=True)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
```

### `keep_running` Parameter

`sdk.run(keep_running)` controls whether the framework blocks and remains running:

- **`keep_running=True` (default)**: `run()` will block indefinitely until a shutdown signal (e.g., Ctrl+C) is received, suitable for pure bot applications.
- **`keep_running=False`**: `run()` returns immediately after initialization. **The framework is not unloaded**—active adapters/modules continue processing message events as background tasks. You can then proceed with your own logic until the event loop ends and the framework shuts down. For example:

```python
async def main():
    await sdk.run(keep_running=False)   # Returns immediately after initialization
    # The framework is running in the background, here you can continue doing other things
    while True:
        await asyncio.sleep(3600)
        print("Check every hour")
```

> Besides the two modes of `run()`, there are also more granular ways to manually control the lifecycle, such as `init()`/`uninit()` and individually starting/stopping adapters/routes. See [Startup Process and Manual Control](../advanced/startup.md).

## Step 2: Run the Robot

```bash
# Run normally
epsdk run main.py

# Development mode (supports hot reload)
epsdk run main.py --reload
```

## Step 3: Test the Bot

Send the following command in your chat platform:

```
/hello
```

You should receive a reply from the bot.

## Code Explanation

### Command Decorator

```python
@command("hello", help="Send a greeting message")
```

- `hello`: The command name, which users invoke via `/hello`
- `help`: The help description, displayed in the `/help` command

### Event Parameters

```python
async def hello_handler(event):
```

The `event` parameter is an Event object, containing:
- Message content: `event.get_text()`
- Sender information: `event.get_user_id()`, `event.get_user_nickname()`
- Platform information: `event.get_platform()`
- Group information: `event.get_group_id()`
- Raw data: `event.get_raw()`

> For a complete list of Event object methods, refer to [Event Wrapper Class Details](../developer-guide/modules/event-wrapper.md).

### Sending a Reply

```python
await event.reply("Reply content")
```

`event.reply()` is a convenient method for sending messages back to the sender.

## Extensions: Adding More Features

ErisPulse provides rich event handling and data processing capabilities:

- **Message Listening**: Use `@message.on_message()` to listen to various types of messages → [Event Handling Introduction](event-handling.md)
- **Notification Listening**: Use `@notice.on_friend_add()` and others to listen to system notifications → [Event Handling Introduction](event-handling.md)
- **Data Storage**: Use `sdk.storage.get/set` to persist data → [Common Tasks Examples](common-tasks.md)

## FAQ

### No response from command?

1. Check if the adapter is correctly configured, and confirm that the `status` of the adapter in `config/config.toml` is set to `true`.
2. Check the terminal log output to confirm if there are any error messages (especially those with `ERROR` level).
3. Confirm that the command prefix is correct (the default is `/`), and check the `[ErisPulse.event.command]` section in the configuration file.
4. Confirm that the command name is spelled correctly, and pay attention to case sensitivity settings.

### How to change the command prefix?

Add the following to `config.toml`:

```toml
[ErisPulse.event.command]
prefix = "!"
case_sensitive = false
```

### How to support multiple platforms?

ErisPulse uses the OneBot12 standard to unify the event formats of different platforms. Handlers registered with `@command` and `@message` will automatically receive events from all platforms. You can distinguish the source platform using `event.get_platform()`:

```python
@command("hello")
async def hello_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        await event.reply("你好！来自云湖")
    elif platform == "telegram":
        await event.reply("Hello! From Telegram")
    else:
        await event.reply("你好！")
```

> For more multi-platform adaptation techniques, please refer to [Common Tasks Examples](common-tasks.md#multi-platform-adaptation).

## What's Next

- **Continue along the learning path**: Read [Basic Concepts](basic-concepts.md) to understand what the framework behind command handlers does.
- **Want to handle more message types**: [Event Handling Introduction](event-handling.md), how to write handlers for messages / notifications / requests / meta-events.
- **Want to add practical features**: [Common Tasks Examples](common-tasks.md), ready-to-use code for persistence, scheduled tasks, and permission control.



### 基础概念

# Fundamentals

> [!NOTE]
> **L1 Core Must-Read** — The second article in the "L1 Core Five" series on the documentation homepage (Module Development Introduction → **Fundamentals** → Event Wrapper Class → Configuration File Explanation → Exception Handling).

What components does a message pass through from the user's sending to the robot's reply? What are the responsibilities of adapters and modules? After reading this article, you will be able to answer design questions yourself when writing handlers, rather than just copying examples.

## Event-Driven Architecture

ErisPulse uses an event-driven architecture, where all interactions are passed and processed through events.

### Event Flow

```
User sends message
      │
      ▼
Platform receives
      │
      ▼
Adapter receives native platform event
      │
      ▼
Converts to OneBot12 standard event
      │
      ▼
Submits to event system
      │
      ▼
Distributes to registered handlers
      │
      ▼
Module processes event
      │
      ▼
Sends response via adapter
      │
      ▼
Platform displays to user
```

### OneBot12 Standard

ErisPulse uses OneBot12 as its core event standard. OneBot12 is a general-purpose chatbot application programming interface standard that defines a unified event format.

All adapters convert platform-specific events into OneBot12 format to ensure code consistency.

## Core Components

### 1. SDK Object

The SDK is the unified entry point for all features, providing access to core components.

```python
from ErisPulse import sdk

# Access core modules
sdk.storage    # Storage system
sdk.config     # Configuration system
sdk.logger     # Logging system
sdk.adapter    # Adapter system
sdk.module     # Module system
sdk.router     # Router system
sdk.client     # HTTP client
sdk.lifecycle  # Lifecycle system
```

> [!WARNING]
> **Import from root** : `from ErisPulse.Core import adapter` / `import ErisPulse.Core.adapter`
> This binds to the **manager instance** (`AdapterManager` singleton) rather than the submodule—`ErisPulse.Core`
> package's re-export will mask the same-named submodule. When writing tests, patching, or needing the module object itself, always use
> `from ErisPulse import sdk` root import (where `sdk.adapter` is the manager instance).

### 2. Event Object

The Event object encapsulates event data and provides convenient access methods.

```python
@command("info")
async def info_handler(event):
    # Get event information
    event_id = event.get_id()
    user_id = event.get_user_id()
    platform = event.get_platform()
    text = event.get_text()
    
    # Send reply
    await event.reply(f"User: {user_id}, Platform: {platform}")
```

### 3. Adapters

Adapters serve as bridges between ErisPulse and external platforms.

**Responsibilities:**
- Receive native platform events
- Convert them into OneBot12 standard format
- Send standard format events back to the platform

**Example Adapters:**
- Yunhu Adapter: Communicates with the Yunhu platform
- Telegram Adapter: Communicates with the Telegram Bot API
- OneBot11 Adapter: Communicates with OneBot11 compatible applications
- Email Adapter: Handles email sending and receiving

### 4. Modules

Modules are the basic units of functional extension and can:

- Register event handlers
- Implement business logic
- Use adapters to send messages
- Use services provided by core modules

#### Module Discovery Mechanism

ErisPulse discovers installed modules via Python's `importlib.metadata.entry_points`. Modules declare entry points in `pyproject.toml`:

```toml
[project.entry-points."erispulse.module"]
MyModule = "my_package:Main"
```

When the SDK initializes, it scans all entry points in the `erispulse.module` group, registers the module class to the `ModuleManager`, then initializes them in topological order based on dependencies.

#### Minimal Viable Module

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("Module loaded")

    async def on_unload(self, event):
        self.logger.info("Module unloaded")
```

#### Module Lifecycle

- **Registration**: The SDK discovers the module class and registers it with the manager
- **Loading**: Creates a module instance and calls `on_load(event)` (`event = {"module_name": "MyModule"}`)
- **Unloading**: Calls `on_unload(event)` to clean up resources

#### Loading Strategy

Declare the module's loading behavior using `get_load_strategy()`:

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # Whether to load lazily (default True)
            priority=0        # Loading priority, higher values initialize earlier
        )
```

- **`lazy_load=True` (default)**: The module initializes only when first accessed via `sdk.MyModule`, reducing startup time
- **`lazy_load=False`**: The module initializes immediately at SDK startup, suitable for modules that need to listen to lifecycle events or perform scheduled tasks
- **`priority`**: Modules with the same priority load in registration order; higher values initialize earlier

> For detailed explanations of the lazy loading mechanism, please refer to [Lazy Loading System](../advanced/lazy-loading.md).

## Event Types

ErisPulse supports five types of events:

| Event Type | Decorator | Description |
|---------|--------|------|
| Message Event | `@message.on_message()` | Any message sent by the user (private chat, group chat) |
| Command Event | `@command("name")` | Messages starting with a command prefix (e.g., `/hello`) |
| Notice Event | `@notice.on_friend_add()` etc. | System notifications (e.g., friend added, group member changes) |
| Request Event | `@request.on_friend_request()` etc. | User requests (e.g., friend requests, group invitations) |
| Meta Event | `@meta.on_connect()` etc. | System-level events (e.g., connection, disconnection, heartbeat) |

> For detailed usage and code examples of each event type, please refer to [Event Handling Introduction](event-handling.md).

## Core Module Explanations

### Storage (Storage)

A key-value storage system based on SQLite, used for persistent data storage.

```python
# Set value
await sdk.storage.aset("key", "value")

# Get value
value = await sdk.storage.aget("key", "default_value")

# Batch operations
await sdk.storage.aset_multi({
    "key1": "value1",
    "key2": "value2"
})

# Transactions
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### Config (Configuration)

TOML-based configuration file management.

```python
# Get configuration
config = sdk.config.getConfig("MyModule", {})

# Set configuration
sdk.config.setConfig("MyModule", {"key": "value"})

# Read nested configuration
value = sdk.config.getConfig("MyModule.subkey", "default")
```

### Logger (Logging)

A modular logging system.

```python
# Log messages
sdk.logger.info("This is an info message")
sdk.logger.warning("This is a warning message")
sdk.logger.error("This is an error message")

# Get child logger
child_logger = sdk.logger.get_child("submodule")
child_logger.info("Submodule log")
```

**Attribute Access Syntactic Sugar**

In addition to using the `get_child()` method, you can also create child loggers using **attribute access**, which is a more concise **syntactic sugar** approach:

```python
# Create child logger via attribute access
sdk.logger.mymodule.info("Module message")

# Support nested access
sdk.logger.mymodule.database.info("Database message")
```

### Router (Routing)

HTTP and WebSocket routing management, based on FastAPI + Uvicorn. Supports decorator routing, middleware, grouping, rate limiting, and CORS.

```python
from ErisPulse.Core import HttpRequest

@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    data = await request.json()
    return {"status": "ok"}
```

> For the complete routing API (WebSocket, middleware, rate limiting, CORS, etc.), please refer to [Router Manager](../advanced/router.md).

### Client (Network Client)

A unified network client that aggregates HTTP requests, WebSocket connections, connection pooling, automatic retries, timeout control, request statistics, and lifecycle event integration.

```python
from ErisPulse.Core import client

# HTTP request
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# With retries and timeout
resp = await client.get(url, timeout=30, max_retries=3)

# WebSocket connection
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

> For the complete network client API, please refer to [Network Client](../advanced/client.md).

## SendDSL Message Sending

Adapters provide a chain-call message sending interface.

### Basic Sending

```python
# Get adapter instance
yunhu = sdk.adapter.get("yunhu")

# Send message
await yunhu.Send.To("user", "U1001").Text("Hello")

# Specify sending account
await yunhu.Send.Using("bot1").To("group", "G1001").Text("Group message")
```

### Chainable Modifiers

```python
# @user
await yunhu.Send.To("group", "G1001").At("U2001").Text("@message")

# Reply to message
await yunhu.Send.To("group", "G1001").Reply("msg123").Text("Reply")

# @all
await yunhu.Send.To("group", "G1001").AtAll().Text("Announcement")
```

### Event Reply Methods

The Event object provides convenient reply methods:

```python
@command("test")
async def test_handler(event):
    # Simple text reply
    await event.reply("Reply content")
    
    # Send image
    await event.reply("http://example.com/image.jpg", method="Image")
    
    # Send voice
    await event.reply("http://example.com/voice.mp3", method="Voice")
```

## Lazy Loading System

ErisPulse enables module lazy loading by default. Modules are only initialized when first accessed (e.g., `sdk.MyModule`), significantly improving startup speed.

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # Enable lazy loading (default)
            priority=0        # Loading priority, higher values initialize earlier
        )
```

**Scenarios where lazy loading should be disabled (`lazy_load=False`):**
- Modules that listen to lifecycle events (e.g., `core.init.complete`)
- Modules that start scheduled tasks or background services
- Modules that need to complete initialization before other modules load

> For detailed explanations of the lazy loading mechanism and precautions, please refer to [Lazy Loading System](../advanced/lazy-loading.md).



### 事件处理入门

# Getting Started with Event Handling

> [!TIP]
> **When to read this**: When you want your bot to respond to messages, commands, notifications, requests, or to implement waiting replies/multi-turn conversations, or to troubleshoot "why a command didn't trigger." If you only want to understand the framework design, see [Basic Concepts](basic-concepts.md); if not needed, skip.

Event handlers are where the bot "understands" users and responds—this guide provides directly copyable code for five event types, covering scenarios like parameter parsing, permissions, throttling, and multi-turn interactions.

## Event Type Overview

ErisPulse supports the following event types:

| Event Type | Description | Use Case |
|---------|------|---------|
| Message Event | Any message sent by a user | Chatbot, content filtering |
| Command Event | Messages starting with a command prefix | Command processing, feature entry point |
| Notice Event | System notifications (friend addition, group member changes, etc.) | Welcome messages, status notifications |
| Request Event | User requests (friend requests, group invitations) | Automatic request handling |
| Meta Event | System-level events (connection, heartbeat) | Connection monitoring, status checks |

> Each type has a generic register: `notice.on_notice()` / `request.on_request()` / `meta.on_meta()`
> (receives all events of that type); specific decorators (e.g., `on_group_increase`) only subscribe to corresponding subtypes, prefer using specific decorators.

## Message Event Handling

> **Strongly recommended**: Add `Event` type annotation to the `event` parameter of event handlers—running without annotation is fine (the framework passes an `Event` instance), but annotation serves IDE completion and static checking; to get **module/adapter custom method** completion, run `epsdk types` once in the project root to generate type stubs (see [IDE Completion](../getting-started/ide-completion.md)).

### Listen to All Messages

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"Received message from {user_id}: {text}")
```

### Listen to Private Messages

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"Hello, {user_id}! This is a private message.")
```

### Listen to Group Messages

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"Message sent in group {group_id} by {user_id}")
```

### Listen to @ Messages

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # Get the list of mentioned users
    mentions = event.get_mentions()
    await event.reply(f"You mentioned these users: {mentions}")
```

### Wildcard and Regex Listening

The four message decorators (`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`) support `pattern` (glob wildcard) and `regex` (regular expression); messages that don't match will **not trigger** the handler:

```python
from ErisPulse.Core.Event import Event
# Glob wildcards: * for any string, ? for single character, [seq] for character set
@message.on_message(pattern="sign up*")
async def signup_handler(event: Event):
    await event.reply("Sign up successful")

# Regex: match amount
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"Received amount: {event.get_text()}")

# Both pattern and regex given → both must match
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` also supports these two parameters (see [Wait Reply Functionality](../developer-guide/modules/event-wrapper.md#wait-reply-functionality)).

## Command Event Handling

### Basic Command

```python
from ErisPulse.Core.Event import command

@command("help", help="Show help information")
async def help_handler(event):
    help_text = """
Available commands:
/help - Show help
/ping - Test connection
/info - View information
    """
    await event.reply(help_text)
```

### Command Aliases

```python
@command(["help", "h"], aliases=["help"], help="Show help information")
async def help_handler(event):
    await event.reply("Help information...")
```

Users can call it using any of the following:
- `/help`
- `/h`
- `/help`

### Command Arguments

```python
@command("echo", help="Echo message")
async def echo_handler(event):
    # Get command arguments
    args = event.get_command_args()
    
    if not args:
        await event.reply("Please enter a message to echo")
    else:
        await event.reply(f"You said: {' '.join(args)}")
```

Arguments preserve the original case of user input (even if configured to be case-insensitive, case normalization of command name matching does not affect argument content).

### Declarative Arguments and Options (`args=` / `options=`)

Manually parsing arguments requires handling type conversion and error messages yourself. After declaring `args=` / `options=`, the framework automatically parses command arguments and **injects them by name** after passing permission checks; when users input incorrectly, it automatically replies with localized error messages and usage (without throwing an exception crash), and `/help <command>` will automatically show usage:

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="Roll dice",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"Rolled {count} times {sides}-sided dice, total points: {total}")
```

`args=` positional parameter syntax: `<count:int>` is required, `[sides:int=6]` is optional (with default value). Supported types:

| Type | Example Input | Description |
|------|---------|------|
| `str` | `hello` | Text (default type) |
| `int` / `float` | `3` / `0.5` | Numeric |
| `bool` | `yes` / `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | Boolean, reuses interactive confirmation (Event.confirm()) confirmation word list |
| `literal` | `<mode:literal=fast|slow>` | Enum, only accepts listed values; optional form defaults to first |
| `duration` | `90s`、`1h30m`、`1d` | Duration, converted to float by seconds |
| `rest` | `<text:rest>` | Remaining full text (must be at the end) |

`options=` is declared as a dictionary: key is the handler parameter name, value is the flag form (multiple aliases separated by `/`). Parameters annotated as `bool` are boolean flags (appear as `True`); others (default as `str`) are value options, supporting `--label hello` and `--label=hello` for value retrieval, with type following the handler annotation. Options are recognized and removed first, then the remaining tokens are parsed according to `args=` (the `rest` overrides the remaining text after removing options).

**Behavior Points**:

- Permission check is before argument parsing—users without permission will not trigger parsing
- Parsing failure (type mismatch / missing parameter / too many parameters / unknown option) automatically replies with localized error + usage, the command is still claimed
- The declared parameter names must exist in the handler signature, otherwise a `ValueError` is thrown during registration
- Commands without `args=` / `options=` declaration behave exactly the same (backward compatibility)

### Command Governance (`cooldown=` / `rate_limit=` / `usage_limit=` / `deprecated=`)

Manual cooldown timing, rate limiting window, usage quota, and deprecation prompts can be replaced by declarations, all four can be combined arbitrarily.

**Cooldown**—duration syntax is the same as `args=`'s `duration` type (e.g., `"30s"`, `"1h30m"`, `"1d"`):

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="Already signed in today")
async def daily_handler(event):
    await event.reply("Sign in successful!")
```

**Rate Limit**—sliding window declaration `"count/window"` (e.g., `"5/minute"`, `"10/s"`, `"3/2m"`):

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("Search results")
```

**Usage Limit**—total count limit within a period (e.g., `"100/day"`, `"10/hour"`, `"500/30d"`), exceeding the limit rejects execution:

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="Daily translation limit exceeded")
async def translate_handler(event):
    ...
```

Unlike cooldown/limit, usage limit counts are **persisted in storage** (KV key `erispulse.usage.<key>`, not lost on restart): when storage is unreachable, it automatically reverts to pure in-memory counting and warns (in this case, the quota resets on restart). Counts automatically clear with the quota period switch, and modules are cleaned up when unloaded.

**Deprecated**—automatically replies with deprecation text when called; `deprecated_reject=True` rejects execution:

```python
@command("oldcmd", deprecated="Please use /newcmd", deprecated_reject=True)
async def old_handler(event): ...
```

Key granularity (`cooldown_key=` / `rate_limit_key=`): `"user"` (default, shared among same users), `"session"` (shared among same sessions, like the same group), `"global"` (shared among all users and sessions).

**Behavior Points**:

- Cooldown / rate limit / quota hits default to **silent discard** (symmetrical to silent scope); declare `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` to reply with the text when hit
- Commands hit are claimed—commands hit by governance will not leak to lower priority message handlers
- Governance judgment occurs after all permission checks and parameter parsing pass, before actual execution: users without permission do not trigger, parameter errors do not consume
- When cooldown and rate limit are declared simultaneously, cooldown is judged first (cooldown hit does not occupy rate limit window); quota is judged after cooldown/limit
- `deprecated=` defaults to replying with the text and **continues execution**; `deprecated_reject=True` rejects execution (`command.executed` hook records `success=False, error="deprecated"`)
- `/help` list and single command help automatically display deprecation markers and text
- Cooldown and rate limit status are in-process memory, cleared automatically when modules are unloaded; cross-process sharing / persistence on restart is not within scope (except for **usage quota counting**—persisted via storage, see above)
- Declaration is checked at registration (fail-fast): illegal syntax, key granularity not in whitelist value, reply not paired with main declaration all throw `ValueError`

### Handler Throttling (`throttle=`) and Debouncing (`debounce=`)

Message handler anti-spam declaration—events with the same key are processed at most once within the interval, others are silently discarded:

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

Debounce and throttle are complementary: **only the last one is executed within the window**, previous pending tasks are automatically canceled (suitable for "stop typing before processing" search suggestion scenarios):

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
all support; `throttle_key=` / `debounce_key=` share the same key granularity as command governance
(user / session / global), duration syntax is the same as `duration`. Throttle and `pattern=` /
`regex=` and other existing conditions are superimposed and effective (all conditions must be met to trigger); discarded within the interval only logs TRACE; declaration is checked at registration; `throttle=` and `debounce=` semantics are mutually exclusive (throw `ValueError` if declared simultaneously).

> **Debounce does not interrupt midway**: Only tasks that have not yet crossed the waiting window are canceled; tasks that have already crossed the window and are currently executing will not be canceled by new events (to avoid partial side effects at any await point).

### Dependency Injection (`Depends`)

Common dependencies (database sessions, configuration reading, etc.) can be extracted into dependency functions. Handlers declare dependencies as default values using `Depends(dependency function)`, and the framework automatically calls the dependency function with the context object before calling and injects it by name:

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

Default enables **request-level caching**: within the same event dispatch, the same dependency function is parsed only once, and all injection points share the result (e.g., `get_db` creates only one database session in the same event); cross-request is automatically not reused. Use `Depends(get_db, use_cache=False)` to disable caching for a single dependency.

Covers all framework injection points—command handlers, event handlers (`message.on_message()` etc.), lifecycle hooks (`sdk.lifecycle.on`), SSE route handlers. The first parameter of the dependency function is the injection point context object (event scenario is `Event`, lifecycle is event `data`, route is `HttpRequest` / `SseEmitter`); both synchronous and asynchronous dependency functions can be declared.

**Declare other module services** (syntactic sugar):

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(module_name, method_name, *fixed_args)` is equivalent to calling `sdk.module.call(...)` inside the dependency function. Module instantiation (`__init__`) is not covered—no context object during instantiation; for FastAPI-powered HTTP routes, use FastAPI's native `fastapi.Depends`.

**Behavior Points**:

- Declaration is checked at registration (fail-fast): dependency is not callable, or conflicts with `args=` / `options=` parameters, throws `ValueError`
- Exceptions thrown by dependency functions are handled in the same way as exceptions from the handler itself (command automatically replies with error)
- Handlers without `Depends` declaration have zero overhead (no reflection during dispatch)
- Lifecycle hooks triggered by `lifecycle.emit_sync` and declared asynchronous dependencies (including `Depends.module`) are scheduled to run on the event loop; `emit_sync` returns without guaranteeing completion; synchronous entry `sdk.module.disable()` calls `on_unload` must use synchronous dependencies
- For FastAPI-powered HTTP routes, use FastAPI's native `fastapi.Depends`

### Command Groups

```python
@command("admin.reload", group="admin", help="Reload module")
async def reload_handler(event):
    await event.reply("Module reloaded")

@command("admin.stop", group="admin", help="Stop bot")
async def stop_handler(event):
    await event.reply("Bot stopped")
```

The `group` parameter is only for help list categorization; the above `admin.reload` is an **entire command name** (the dot is just naming style, users need to input `/admin.reload`).

### Subcommands

Command names support **multi-token** forms separated by spaces, enabling subcommands like `/admin add` and `/admin user ban`:

```python
@command("admin", help="Admin commands")
async def admin_handler(event):
    await event.reply("Usage: /admin add | /admin remove")

@command("admin add", help="Add admin")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"Added {target}")

@command("admin remove", aliases=["a remove"], help="Remove admin")
async def admin_remove_handler(event):
    await event.reply("Removed")
```

Matching rules (**longest prefix match**):

- `/admin add x` prioritizes matching `admin add`, `event.get_command_args()` returns `["x"]` (parameters after subcommand name)
- Only `admin` registered, `/admin add x` matches `admin`, `get_command_args()` returns `["add", "x"]` (legacy behavior unchanged)
- Alias supports multi-token form (e.g., `a remove`), single-token alias (e.g., `a`) can also point to subcommand
- When parent and child commands are both registered, unregistered subcommand input (e.g., `/admin list x`) falls back to parent command

**Permission Inheritance**: If a subcommand does not declare `permission`, it automatically inherits the nearest ancestor command with declared permission on the parent chain—protecting `/admin` automatically protects all its subcommands; the subcommand's own permission declaration takes precedence:

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="Admin commands")
async def admin_handler(event):
    ...

# No need to repeat permission declaration, automatically inherits is_admin
@command("admin add", help="Add admin")
async def admin_add_handler(event):
    ...
```

Note: `master=True` and `hidden` **will not** inherit, please declare them separately on the subcommand; user ACL (whitelist/blacklist) matches command full name, glob rules like `"admin*"` can cover entire subcommand groups.

In the `/help` command overview, subcommands will automatically be displayed indented under visible parent commands (e.g., `admin` → `admin add` indented one level, `admin user` → `admin user ban` indented two levels).

### Command Permissions and Access Control

Command permissions are divided into three layers, checked from top to bottom (if the upper layer rejects, the lower layer is not checked):

```python
# ① Command Permission ACL (user-side configuration): User whitelist/blacklist for any command, replies "permission denied" on rejection
# ② master=True — Only the framework owner can execute (framework automatically checks, replies "permission denied")
@command("restart", master=True, help="Restart module")
async def restart_handler(event):
    await event.reply("Module restarted")

# ③ permission=call function — Command-specific control logic (returns True to execute)
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="Admin panel")
async def panel_handler(event):
    await event.reply("Welcome to the admin panel")
```

**Command User ACL** (`ErisPulse.event.overrides.acl`): Users can configure user whitelist/blacklist for any command, command names and user identifiers support exact / glob / `re:` regular expressions (e.g., command name `"roll*"` and user identifier `"onebot11:u_vip*"`), replies "permission denied" on rejection:

```toml
# config.toml — Only allow 123456 to execute restart; 666 is always rejected
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

Writing in `event.command.acl` / `event.command.default_allow` has no effect: commands will warn and prompt migration when loading if these keys are detected.

Check order: `deny` hit → reject; `allow` non-empty and not hit → reject; if no ACL is configured, follow `event.overrides.acl_default_allow` (false = strict mode, no ACL means reject; true means hand over to developer default `master=True` / `permission`). Runtime API (command name supports glob):

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # Allow list
command.deny_user("restart", "onebot11", "666")       # Deny list
command.remove_acl("restart")                          # Clear whitelist/blacklist
command.get_acl("restart")                             # Query current list
```

> Command handlers are imported from event package: `from ErisPulse.Core.Event import command`;
> can also be accessed via SDK event package: `sdk.Event.command` (both are the same singleton).
> In modules, they are usually already imported with the command decorator (from `ErisPulse.Core.Event import command`).

Cross-command / cross-user **event-level** access control (whether a person / group / bot's message is received or not)
goes through **identity dimension** of scope (scope.identity); **module-level** availability (which modules can be used)
goes through **module dimension** of scope (scope.platforms / bots / sessions).
See [Scope](../advanced/scope.md).

> Recommendation: Use `master=True` / `permission` for command internal logic that needs to be linked with business logic; use scope identity dimension for access control based on user / group; use scope module dimension for controlling module availability.

### Command Priority

```python
# Higher priority value means earlier execution
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("High priority handler")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("Low priority handler")
```

### Parallel Event Handling

ErisPulse's event system uses a **parallel within same priority, serial across different priorities** scheduling model:

```
Event arrives
    ↓
priority=10 group: [Handler C || Handler D] parallel → merge results
    ↓ (if not interrupted)
priority=0 group: [Handler A || Handler B] parallel → merge results
    ↓
...
```

- **Parallel within same priority**: Handlers with the same priority are executed simultaneously, improving throughput
- **Serial across different priorities**: Groups with different priorities are executed in order (higher values execute first), ensuring high-priority handlers run first
- **Copy-On-Write**: No copy is created if handlers do not modify, ensuring zero overhead
- **Conflict handling**: When multiple handlers at the same priority modify the same field, the last modification is used and a warning log is recorded
- **Interruption mechanism**: After any handler calls `event.done()` (default) or `event.done(claim=False)`, lower priority groups are skipped. The difference between claim and block is explained in the following section [Link Control: Claim and Block](#link-control-claim-and-block)

```python
# Example: Parallel execution of handlers with the same priority
@message.on_message(priority=0)
async def handler_a(event):
    # Process task A
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # Executed in parallel with handler_a
    event['result_b'] = process_b()

# Sequential execution of handlers with different priorities
@message.on_message(priority=10)
async def handler_c(event):
    # Highest priority, executed first
    pass
```

> **Concurrency limit**: All matching handlers' tasks are **immediately created**, but a semaphore limits the **maximum number of concurrent executions**, defaulting to **64** (`ErisPulse.framework.handler_max_concurrency`, supports hot update). Tasks exceeding the limit wait in the semaphore queue until previous tasks complete. This is your "pressure relief valve" during event surges.
>
> **Slow logs**: If a single handler takes more than **1 second**, the framework logs a WARNING (`handler_slow`). The waiting time of `wait_reply` is excluded from the duration, so it won't falsely report slow due to "waiting for a reply."

## Middleware: Rewrite or Reject Before Dispatch

Middleware executes in order before event dispatch, serving as the correct implementation point for scenarios like firewalls, rate limiting, and event desensitization:

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # Reject: event is discarded, not entering any handler, no outbound side effects
    data["checked"] = True    # Return dict: rewrite event payload (consistent with historical behavior)
    # Return None: allow, payload unchanged (historical behavior)
    return data
```

| Return value | Behavior |
|--------|------|
| `False` | **Reject**: event is immediately discarded, not entering any handler |
| `dict` | Rewrite event payload and continue dispatch |
| `None` | Allow, payload unchanged |

When rejected, the framework outputs a TRACE log and triggers the `adapter.event.blocked` lifecycle hook (carrying the middleware name and complete event), providing audit for "why the event didn't respond."

## Command Dispatch Decision Chain: Why Commands Didn't Trigger

A command message sequentially goes through: **command text determination (prefix matching, followed by mention attribution: `must_at_bot` requires mentioning the bot account, `ignore_other_mentions` defaults to enabled—messages starting with @ other accounts are not matched, command arguments like `/ban @someone` are unaffected) → command name/alias match (suggests spelling if not matched) → match claims → scope → user ACL → owner → permission → cooldown/limit → quota (usage) → deprecated (notice/rejected) → parameter parsing → execution** (middleware can reject at the event level, see previous section). If any step is not met, the process stops; governance hits (cooldown/limit/quota) default to silent discard, permission rejections reply to the user, deprecated actions reply or reject as declared.

In testing, `ErisPulse-Testing`'s `dispatch()` directly returns this decision chain (`DispatchTrace`, `trace.explain()` outputs step-by-step cause-and-effect), and in production, `ErisPulse.Core.Event.start_dispatch_trace()` collects the same records. The trace shows `must_at_bot` / mention attribution rejection first, confirming whether the adapter conversion layer produced mention segments (with `user_id`) and the event `self` field—missing behavior for both is detailed in [Event Converter - Mention Attribution Event Contract](../developer-guide/adapters/converter.md#mention-attribution-event-contract).

Additionally, `ErisPulse.runtime` provides three sets of diagnostic APIs: `explain_module(module_name)` answers "why the module didn't load" (not registered / lazy-loaded / disabled by configuration / missing dependencies / SDK version mismatch, each item gives a reason), `explain_event(event)` answers "why the event didn't respond" (adapter not registered / identity blacklisted / module session blocked / command not matched), `explain_trace(trace_id)` answers "why this message didn't reply" after receiving it—aggregating the complete inbound/outbound timeline from the session transcript and giving conclusions (unreplied / replied / transcript not enabled); with `format_report()` renders human-readable conclusions. `explain_trace` depends on [Session Transcript](../advanced/transcript.md), and explicitly returns this conclusion if not enabled rather than an empty result.

## Scope Filtering: Why My Module Didn't Receive Messages

After an event arrives, there are two **silent** filters (neither replies nor reports errors):

1. **Identity Dimension** (`ErisPulse.scope.identity`): When an event enters the dispatch entry point, it is judged whether to receive it based on user > group > bot > adapter.
   Events rejected by this filter are **completely discarded**, and no handler (including the command dispatcher) is triggered.
2. **Module Dimension** (`ErisPulse.scope`): When an event reaches a module's handler/command, it is judged based on session > bot > platform whether the module is available, and **skipped silently** if it does not pass.

```toml
# Example 1: No message propagation in a specific group
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# Example 2: Blocking MyModule in a specific bot
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

At this point, the `MyModule` command and event handlers **will not be scheduled** when messages arrive in this group. This is not a bug, but a filtering mechanism—when troubleshooting "module not responding," check the scope identity and module binding first.

- Filter logs are only visible at **TRACE** level (`core.scope.identity_denied` / `core.scope.denied`), default INFO does not show any traces
- Framework-level handlers (such as the command dispatcher with `scope_exempt=True`) are not affected by the **module dimension**, but are affected by the **identity dimension** (the entire event has been discarded)
- Command execution has a third filter: command user ACL (rejects with a "permission denied" reply, see above)
- The fourth filter is **event override** (see next section)

> [!NOTE]
> **The relationship between scope filtering and event claim (claim)**: Both silent filters occur **before handler scheduling**—handlers skipped by filtering do not have a chance to execute, and naturally do not participate in `event.done()` / `mark_processed()` claim status. Whether an event has been claimed is determined only by **executed** handlers (command match claims, reply match claims, explicit calls); event rejection itself neither claims nor blocks (silently skips, the message continues to complete the remaining dispatch chain).

> Scope configuration, matching syntax, runtime API see [Scope](../advanced/scope.md).

## Event Override: Override Any Event Type Behavior Without Modifying Module Code

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Event handlers declare parameters at registration (e.g., `pattern`, `regex`, `master`, `hidden`, etc.) as **developer defaults**.
A unified override system allows users to override any module's behavior by **event type**—OneBot12 standard types (meta / message / notice / request) and ErisPulse extended types (command) each have their own set of overridable parameters:

| Event Type | Overridable Parameters | Purpose |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | Text trigger conditions + message subtype whitelist |
| `notice` | `detail_types` / `pattern` / `regex` | Notification subtype whitelist + text conditions |
| `request` | `detail_types` / `pattern` / `regex` | Request subtype whitelist + text conditions |
| `meta` | `detail_types` | Meta-event subtype whitelist (connect / heartbeat, etc.) |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | Command implementation parameters (user priority) |
| `acl` (command-specific) | `allow` / `deny` | Command user whitelist/blacklist (command names and user identifiers support unified matching syntax) |

```toml
# message: Override text trigger conditions (AND with code-side conditions)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice: Only respond to specific notification subtypes
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command: Override implementation parameters (user priority—can tighten or loosen developer defaults)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl: Command user whitelist/blacklist (command names and user identifiers support exact / glob / re: regex)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]

# ACL fallback (false = strict mode: no ACL means reject)
acl_default_allow = true
```

Runtime API (`from ErisPulse.Core.Event import overrides` or `sdk.Event.overrides`,
**type sub-namespace**—symmetrical `set` / `get` / `delete` three-piece set for each type):

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # message text condition
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # command parameter
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # command user blacklist

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # Restore developer defaults
```

- Override conditions and handler code-side conditions **both take effect** (AND semantics); `command` parameter overrides and developer declarations **deep merge** (overrides take precedence)
- `detail_types`: Events without `detail_type` are allowed (no false rejection of unknown events)
- `pattern` / `regex`: Events without text (connect / heartbeat, etc.) are not constrained, directly allowed
- `command` override key `master` synchronously maps to storage key `must_master`; disabling commands uniformly goes through `acl` deny
- **Key name mapping explanation**: `overrides.command.set("My", "restart", master=True)`'s parameter name
  `master` is just a configuration alias, the actual storage key and the key name returned by `get()` are unified as **`must_master`**
  (the `get()` returns `{"must_master": true}`)—the runtime judgment reads the storage key, so do not read by
  `master` key name
- Configuration changes take effect immediately (hot update), format validation warns (unknown parameters / bad entries are ignored)

## Link Control: Claim and Block

> [!NOTE]
> `event.done()` / `event.mark_processed()`'s `claim=` / `stop=` parameters this feature requires ErisPulse **2.7.1+**.

ErisPulse decouples the two orthogonal semantics of "claim" and "block" and unifies control through `event.done`, making it convenient to overlay logging, auditing, permission, and other observation layers around command processing.

**Accurate definitions of the two concepts**:

- **Claim (claim)**: Mark the event as processed by this handler (write to `_processed`). The command dispatcher, upon seeing a claimed event, will **skip it**—preventing the same message from being processed by multiple command handlers. Typical scenario: After a command matches, claim it to prevent the command dispatcher from intervening again.
- **Block (stop)**: Prevent the event from propagating to **lower-priority** handlers (write to `_propagation_stopped`). Lower-priority handlers will no longer see the event. Typical scenario: The high-priority handler has fully processed the event, and there is no need for lower-priority handlers to execute.

| `event.done(...)` | Claim | Block | Scenario |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | Standard practice after command / handler processing |
| `event.done(stop=False)` | ✔ | ✘ | Only claim, allowing lower-priority observers (logging / statistics) to continue seeing |
| `event.done(claim=False)` | ✘ | ✔ | Only block (e.g., firewall / rate limit), but do not do command deduplication |

`event.done(claim=, stop=)` is an alias for `event.mark_processed(claim=, stop=)`, with identical parameters and behavior.

```python
@command("help")
async def help_cmd(event):
    event.done()            # Claim + Block (standard practice after command processing)

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # Only claim: lower priority still executes (logging / statistics)

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # Only block: lower priority does not execute, but no deduplication
```

### Command and Reply's block Configuration

**Commands claim immediately upon match**: Once a message matches a registered command name (including subcommands/aliases), regardless of subsequent scope or permission checks, it will be claimed and default to blocking propagation—commands rejected by permission will not leak to lower-priority message handlers (eliminating "double response" where the message is processed again by `on_message` after the command is rejected).

Blocking can be configured to allow lower-priority observers (logging / audit / permission) to still see these messages:

```toml
[ErisPulse.event.command]
block = false   # Command messages continue to flow to lower-priority handlers (claim is unaffected, no repeated consumption)

[ErisPulse.event.wait_reply]
block = false   # Replies consumed by wait_reply continue to flow to lower-priority handlers
```

> Note: `block` only controls **blocking** (stop), not **claiming** (claim)—matched commands will never be re-consumed by message handlers; messages that do not match any command flow as usual to message handlers.

## Notification Event Handling

### Friend Addition

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "New Friend"
    await event.reply(f"Welcome to add me as a friend, {nickname}!")
```

### Group Member Increase

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"Welcome new member {user_id} to group {group_id}")
```

### Group Member Decrease

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"Member {user_id} left group {group_id}")
```

## Request Event Handling

### Friend Request

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"Received friend request: {user_id}, comment: {comment}")
    
    # You can handle the request through the adapter API
    # Specific implementation please refer to each adapter documentation
```

### Group Invitation Request

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"Received invitation to group {group_id} from {user_id}")
```

## Meta Event Handling

### Connection Events

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} platform connected")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} platform disconnected")
```

### Heartbeat Events

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} heartbeat detected")
```

### Bot Status Query

After the adapter sends a meta event, the framework automatically tracks the Bot status, and you can query it at any time:

```python
from ErisPulse import sdk

# Check if a specific Bot is online
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot is online")

# List all currently online Bots
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# Get complete status summary
summary = sdk.adapter.get_status_summary()
```

## Interactive Handling

### Using reply method to send replies

The `event.reply()` method supports various modifier parameters, making it convenient to send messages with @, reply, etc.:

```python
# Simple reply
await event.reply("Hello")

# Send different types of messages
await event.reply("http://example.com/image.jpg", method="Image")  # Image
await event.reply("http://example.com/voice.mp3", method="Voice")  # Voice

# @ single user
await event.reply("Hello", at_users=["user123"])

# @ multiple users
await event.reply("Hello everyone", at_users=["user1", "user2", "user3"])

# Reply to message
await event.reply("Reply content", reply_to="msg_id")

# @ all users
await event.reply("Announcement", at_all=True)

# Combine: @ user + reply to message
await event.reply("Content", at_users=["user1"], reply_to="msg_id")
```

### Waiting for User Reply

```python
@command("ask", help="Ask user")
async def ask_handler(event):
    await event.reply("Please enter your name:")
    
    # Wait for user reply, timeout 30 seconds
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"Hello, {name}!")
    else:
        await event.reply("Timeout, please re-enter.")
```

> [!TIP]
> **Commands remain available during waiting** (2.8.3+): Messages starting with a command prefix and matching a registered command (e.g., `/cancel`) will **execute the command** rather than serve as reply content, and waiting continues suspended—users can cancel/switch at any time, and commands execute and continue to reply. For the old behavior of "waiting swallowing all text": configure `ErisPulse.event.wait_reply.cmdpass = true`, or use `wait_reply(cmdpass=True)` once.

### Waiting Reply with Validation

```python
@command("age", help="Ask age")
async def age_handler(event):
    def validate_age(event_data):
        """Validate age is valid"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("Please enter your age (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"Your age is {age} years old")
    else:
        await event.reply("Invalid input or timeout")
```

### Waiting Reply with Callback

```python
@command("confirm", help="Confirm operation")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["yes", "y", "是"]:
            await event.reply("Operation confirmed!")
        else:
            await event.reply("Operation canceled.")
    
    await event.reply("Confirm to execute this operation? (yes/no)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### Confirmation Dialogue (confirm)

Wait for user confirmation or negation, automatically recognize built-in Chinese and English confirmation words:

```python
@command("confirm", help="Confirm operation")
async def confirm_handler(event):
    if await event.confirm("Are you sure to execute this operation?"):
        await event.reply("Confirmed, executing...")
    else:
        await event.reply("Cancelled")

# Custom confirmation words
if await event.confirm("Continue?", yes_words={"go", "continue"}, no_words={"stop", "stop"}):
    pass
```

### Selection Menu (choose)

Users can reply with option numbers or option text:

```python
@command("choose", help="Choose")
async def choose_handler(event):
    choice = await event.choose(
        "Please select a color:",
        ["red", "green", "blue"]
    )
    
    if choice is not None:
        colors = ["red", "green", "blue"]
        await event.reply(f"You selected: {colors[choice]}")
    else:
        await event.reply("Timeout, no selection made")
```

**Merge Mode**: `merge_prompt=True` combines options into the prompt message, sending them in a single message using the specified `method`:

```python
# Send merged prompt + options as Markdown
choice = await event.choose(
    "## Please select a color\n{options}\nPlease reply with the number",
    ["red", "green", "blue"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` placeholder controls where options are inserted; if not written, they are appended to the end of the prompt.
> You can customize the placeholder using the `placeholder` parameter (e.g., `placeholder="[choices]"`).
> `options_format="auto"` (default) automatically chooses the style based on method: unordered list for Markdown, ordered list for Html, plain text list for others.
> For text-based methods (Text/Markdown/Html, etc.), options are merged by default to the end; for non-text methods (Image, etc.), they are split by default into two messages.

### Form Collection (collect)

Collect user input in multiple steps:

```python
@command("register", help="Register")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "Please enter your name:"},
        {"key": "age", "prompt": "Please enter your age:", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "Please enter your email:"}
    ])
    
    if data:
        await event.reply(f"Registration successful!\nName: {data['name']}\nAge: {data['age']}\nEmail: {data['email']}")
    else:
        await event.reply("Registration timeout or invalid input")
```

### Wait for Any Event (wait_for)

Wait for an event satisfying conditions, not limited to the same user:

```python
@command("wait_member", help="Wait for new member")
async def wait_member_handler(event):
    await event.reply("Waiting for new member to join...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"Welcome new member: {evt.get_user_id()}")
    else:
        await event.reply("Timeout waiting")
```

### Multi-turn Dialogue (conversation)

Create an interactive multi-turn dialogue context:

```python
@command("survey", help="Survey")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("Welcome to the survey!")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("Conversation timed out, goodbye!")
            break
        
        text = reply.get_text()
        
        if text == "exit":
            await conv.say("Goodbye!")
            break
        
        await conv.say(f"You said: {text}, continue typing or reply 'exit' to end")
```

### Built-in Confirmation Words

ErisPulse includes built-in confirmation word sets:

- **Confirmation words** (`CONFIRM_YES_WORDS`): yes, yes, y, confirm, sure, ok, true, right, hmm, okay, agree, no problem...
- **Negation words** (`CONFIRM_NO_WORDS`): no, no, n, cancel, don't, not, no, cancel, false, wrong, reject,不可以...

## Event Data Access

### Common Event Object Methods

```python
@command("info")
async def info_handler(event):
    # Basic information
    event_id = event.get_id()
    event_time = event.get_time()
    event_type = event.get_type()
    detail_type = event.get_detail_type()
    
    # Sender information
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    
    # Message content
    message_segments = event.get_message()
    alt_message = event.get_alt_message()
    text = event.get_text()
    
    # Group information
    group_id = event.get_group_id()
    
    # Bot information
    self_id = event.get_self_user_id()
    self_platform = event.get_self_platform()
    
    # Raw data
    raw_data = event.get_raw()
    raw_type = event.get_raw_type()
    
    # Platform information
    platform = event.get_platform()
    
    # Message type determination
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # Command information
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### Platform Extension Methods

In addition to built-in methods, each platform adapter also registers platform-specific methods, making it convenient to access platform-specific data.

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # Call platform-specific methods based on platform
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram-specific method
    elif platform == "email":
        subject = event.get_subject()           # Email-specific method
```

If you are unsure whether a platform has registered a particular method, you can query which methods a platform has registered:

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> For platform-specific methods registered by each platform, please refer to the corresponding [Platform Documentation](../platform-guide/).

## Direct Access to Event Attachments

Users sending images / voice / video / files do not need to manually traverse message segments, distinguish file_id and URL, or bridge downloads. The event object provides three methods:

| Interface | Returns | Parsing and I/O |
|------|------|------------|
| `event.files` | List of raw media segment references | Zero parsing, zero I/O |
| `await event.get_files(type="data")` | List of all attachments | First parse and store as `ep:` resource, subsequent reuse event instance cache |
| `await event.get_file(type="data")` | First attachment item; returns `None` if no media segment | Shares cache with `get_files` |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # Raw media segment reference, zero parsing zero I/O
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # All attachments (byte content)
    for f in files:
        if "error" in f:                 # Single segment parsing failure does not affect other attachments
            sdk.logger.warning(f"Attachment parsing failed: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} bytes")

    first = await event.get_file()               # First attachment (returns None if no attachment)
    paths = await event.get_files(type="path")   # All attachments stored as local paths
    urls = await event.get_files(type="url")     # All attachments' platform source URLs
```

The framework collects media segments `image` / `audio` / `video` / `file` at the top level of the message, parses each segment according to the source and stores it in the framework file backend (`sdk.file`):

| Segment source | Parsing method |
|--------|---------|
| `data.file_id` with `ep:` prefix | Framework file backend (`sdk.file`) parsing, cross-adapter usable |
| `data.file_id` as platform id | This event adapter's `adapter.Api.get_file`; if failed, fallback to the http(s) source URL in the segment (`data.url` / `data.file`), still failed (if no segment URL) this item is marked with `error` |
| `data.file` as bytes | Directly stored |
| `data.file` as local path | Read and store |
| `data.file` as URL | Downloaded via framework HTTP client and stored |

Each attachment item always contains `segment_type` / `name` / `file_id` (always `ep:` standard id) / `source_file_id` (platform original id, empty if none) / `sha256` / `size`, and attaches payload based on `type`:

| type | Attached payload | Description |
|------|---------|------|
| `data` (default) | `data` (bytes) | Attachment byte content |
| `path` | `path` | Local path in the framework file backend |
| `url` | `url` | Platform source URL; if the segment has no platform source URL, mark with `error` |
| `ref` | None | Only id / metadata / `size` / `sha256`, without payload |

Failed parsing items are marked with `error` (str), **will not crash the entire batch**; if the event has no media segments, `get_files()` returns an empty list, `get_file()` returns `None`. The parsing results of the same event instance are cached and reused, repeated calls do not repeat downloads.

`inbound_pin = true` means "pre-fetch on arrival": if there is a running event loop when the event is constructed, the media segments are parsed and stored in the framework file backend in the background; `get_files` / `get_file` first wait for this pre-fetch task (sharing the result, no repeated download), and pre-fetch failed segments retry once on first consumption. Default is off, off means parse on-demand when consuming.

```toml
[ErisPulse.file]
inbound_pin = true   # Inbound media arrival pre-fetch: event construction time background parse and store, issue ep: file_id
```

> File backend quota / TTL / directory configuration see [Configuration Guide](../user-guide/configuration.md).

## Event Handling Best Practices

### 1. Exception Handling

```python
@command("process")
async def process_handler(event):
    try:
        # Business logic
        result = await do_some_work()
        await event.reply(f"Result: {result}")
    except ValueError as e:
        # Expected business error
        await event.reply(f"Parameter error: {e}")
    except Exception as e:
        # Unexpected error
        sdk.logger.error(f"Processing failed: {e}")
        await event.reply("Processing failed, please try again later")
```

### 2. Logging

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"Processing message: {user_id} - {text}")
    
    # Use module-specific logging
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"Detailed debug information")
```

### 3. Conditional Handling

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """Conditional handling - within the handler"""
    # Only process messages from specific users
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # Only process messages containing specific keywords
    if "keyword" not in event.get_text():
        return
    
    await event.reply("Condition met, processing message")
```



### IDE 补全

# Type Stub Generation (IDE Completion)

> [!TIP]
> **When to read this**: If IDE completion doesn't surface an adapter's platform-specific methods (such as Yunhu's `Board`) or a module's custom methods, simply run the `epsdk types` command to generate type stubs; otherwise, skip this.

ErisPulse dynamically discovers modules/adapters via entry-points, so the concrete types of user classes cannot be known statically from entry points.
The `epsdk types` command scans installed modules/adapters and generates a type stub file, allowing users to use these types as variable annotations and thereby get IDE completion.

## Core Design Principles

Stub files **export only types** and provide no runtime instances:

- All imports are under ``TYPE_CHECKING``, **zero runtime overhead, no behavior changes**
- Type names use PascalCase form of entry-point names (e.g., ``yunhu`` → ``Yunhu``), matching the names passed to ``sdk.adapter.get()`` / ``sdk.module.get()``
- Users use ``sdk.module.get(...)`` / ``sdk.adapter.get(...)`` as usual to get instances in their code, only using imported types for **variable annotations**

## Basic Usage

Run the following command in the project root directory:

```bash
epsdk types
```

This will generate `_ep_types.py` in the current directory, containing types for all installed modules/adapters.

## Using in Code

```python
from _ep_types import MyModule, Yunhu
from ErisPulse import sdk

# By using the imported types as variable annotations, IDE will provide completion for the class's methods
my_mod: MyModule = sdk.module.get("MyModule")
my_mod.hello()                  # ← IDE completes hello

my_adapter: Yunhu = sdk.adapter.get("yunhu")
await my_adapter.Send.To("group", "123").Board(...)   # ← Completes platform-specific methods
```

## How It Works

1. Scan `erispulse.adapter` / `erispulse.module` entry-points
2. Inspect each adapter/module's actual class information (including module path and qualified name) within the target Python environment via a subprocess
3. Generate a `.py` file, where:
   - All `from xxx import Yyy as Zzz` statements are included under `TYPE_CHECKING`
   - `Zzz` is the PascalCase form of the entry-point name
4. The IDE reads the `TYPE_CHECKING` section to provide code completion; no code is executed at runtime

Example of generated stubs:

```python
# _ep_types.py (auto-generated)
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # Adapters
    from MyAdapter.Core import MyAdapter as MyAdapter
    from YunhuAdapter.Core import YunhuAdapter as Yunhu

    # Modules
    from MyModule.Core import Main as MyModule

    __all__ = ['MyAdapter', 'Yunhu', 'MyModule']
```

## Command Options

| Option | Description |
|--------|-------------|
| `-o, --output PATH` | Specify the output file path (default: `./_ep_types.py`) |
| `--force` | Overwrite existing stub files |
| `--adapters-only` | Scan only adapters |
| `--modules-only` | Scan only modules |

## When to Regenerate

- After installing/uninstalling new modules or adapters
- After modules/adapters update their public APIs
- When IDE auto-completion fails or types are outdated

## Relationship with SendDSL Standard Methods

The `SendDSL` base class already has built-in standard sending methods (Text/Image/Voice/Video/File), and any instance of `SendDSL` obtained through any method can complete these methods.  
The `types` command is mainly used to complete **platform-specific methods** (such as `Board` for Yunhu, `Dice` for Sandbox) and **module-specific methods**.



====
模块开发
====


### 模块开发入门

# Getting Started with Module Development

> [!NOTE]
> **L1 Core Reading** — One of the five core documents in the "Reading Path" on the homepage, essential for module development.

By following this guide, you will create a runnable module that responds to the `/hello` command, and you will understand the module's project structure, registration method, and load/unload hooks — all subsequent module documentation builds on this foundation.

## Project Structure

A standard module structure looks like this:

```
MyModule/
├── pyproject.toml
├── README.md
├── LICENSE
└── MyModule/
    ├── __init__.py
    └── Core.py
```

## pyproject.toml Configuration

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "Module function description"
readme = "README.md"
requires-python = ">=3.11"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]
dependencies = []

[project.urls]
"homepage" = "https://github.com/yourname/MyModule"

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

## __init__.py

```python
from .Core import Main
```

## Core.py - Basic Module

```python
from ErisPulse import sdk
# Recommended root import (2.10+): Common symbols imported directly from root package, deep paths still compatible
from ErisPulse import BaseModule, command

class Main(BaseModule):
    def __init__(self, sdk):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")
        self.storage = sdk.storage
    
    @staticmethod
    def get_load_strategy():
        """Return module load strategy"""
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(
            lazy_load=True,
            priority=0,
            depends=[],  # Optional: List of other modules to depend on
            # Optional: Event-driven lazy activation — declare triggers, module loads automatically when first matching event/command arrives
            # activate_on=[{"command": {"name": "hello", "help": "Send greeting"}}],
        )
    
    async def on_load(self, event):
        """Called when the module is loaded"""
        @command("hello", help="Send greeting")
        async def hello_command(event):
            name = event.get_user_nickname() or "friend"
            await event.reply(f"Hello, {name}!")
        
        self.logger.info("Module loaded")
    
    async def on_unload(self, event):
        """Called when the module is unloaded"""
        self.logger.info("Module unloaded")
```

> **Configuration Reading**: The above basic example does not use configuration. When configuration is needed, it is recommended to declare a nested `ConfigClass` and read it in real time via `self.cfg` (see [Module Core Concepts](core-concepts.md#recommended-declarative-configuration)). The old approach of manually calling `_load_config()` is deprecated.

## Testing the Module

### Local Testing

```bash
# Install the module in the project directory
epsdk install ./MyModule

# Run the project
epsdk run main.py --reload
```

### Test Command

Send a command to test:

```
/hello
```

## Core Concepts

### BaseModule Base Class

All modules must inherit from `BaseModule`, providing the following methods:

| Method | Description | Required |
|--------|-------------|----------|
| `__init__(self, sdk)` | Constructor (framework passes `sdk` instance) | No |
| `get_load_strategy()` | Return load strategy | No |
| `get_meta()` | Return module metadata (optional) | No |
| `on_load(self, event)` | Called when the module is loaded | Yes |
| `on_unload(self, event)` | Called when the module is unloaded | Yes |

### Module Metadata

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Declare module metadata (what the module does, its category, etc.) using `get_meta()`. Metadata is **general module information** consumed by help modules, dashboard module lists, module stores, and other interfaces/ecosystem modules.

As with `get_load_strategy()` returning `ModuleLoadStrategy`, it is **recommended to return an instance of `ModuleMeta` configuration class** (with type hints and IDE completion), but returning a dict is also compatible:

```python
class MyModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="Weather",               # Display name (default registration name)
            description="Query city weather",  # Module description
            version="1.0.0",
            author="ErisDev",
            group="Tools",               # Function group
            tags=["Weather", "Query"],
        )
```

Compatible dict-based approach:

```python
class MyModule(BaseModule):
    @staticmethod
    def get_meta() -> dict:
        return {
            "name": "Weather",
            "description": "Query city weather",
            "version": "1.0.0",
            "author": "ErisDev",
            "group": "Tools",
            "tags": ["Weather", "Query"],
        }
```

- `module.get_meta("MyModule")` reads the parsed metadata (class declaration > registration info, automatically completes the module's command names).
- `module.get_commands_overview()` aggregates "module meta + registered commands (aliases/groups/help)" into a module-organized command overview.
- Command ownership is obtained via `cmd_info["owner"]` (automatically injected by the context system during registration).

#### i18n Support for Meta Fields

Metadata field values can be plain strings or i18n dictionaries `{"i18n": "key.path", "default": "fallback text"}` (consistent with the `description` configuration convention).
Translation keys are declared via `I18nClass`, and `module.get_meta()` automatically resolves them to the current language text:

```python
class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        meta_description: I18nKey = I18nKey(
            default="Weather lookup",
            zh_CN="查询城市天气",
            en="Weather lookup",
        )

    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="Weather",
            description={"i18n": "MyModule.meta_description", "default": "Weather lookup"},
        )
```

### SDK Object

Access core functionality through the `sdk` object:

```python
from ErisPulse import sdk

sdk.storage    # Storage system
sdk.config     # Configuration system
sdk.logger     # Logging system
sdk.adapter    # Adapter system
sdk.router     # Routing system
sdk.lifecycle  # Lifecycle system
```

### Direct Attachment and File Actions

> [!NOTE]
> This feature requires ErisPulse **2.13.0+**.

Media segments (images / audio / video / files) in events are directly accessed through the Event wrapper class, with the framework parsing each segment into `ep:`-standard resources (content-addressable storage):

```python
# Get all attachments (data byte payload) from the current message; results are cached by the event instance, repeated calls do not repeat downloads
attachments = await event.get_files()
# Get the first attachment (returns None if there is no attachment), sharing the same parsed cache as get_files()
first = await event.get_file()
if first is not None:
    # Each item always contains segment_type / name / file_id (ep: standard id) / sha256 / size
    # Return ep: resource: Send.Image is mapped and unified by the framework's file mapping and then uploaded by the adapter
    await event.send_chain().Image(first["file_id"])
```

- `type` can be `data` (bytes) / `path` (local path) / `url` (platform source URL) / `ref` (only id and metadata), defaulting to `data`.
- When `ErisPulse.file.inbound_pin = true`, the event construction pre-fetches in the background, and direct access prioritizes reusing pre-fetched results; by default, it is off, and parsing is performed on-demand when consumed.
- File actions `upload_file` / `get_file` are provided by the adapter's `Api`: If the adapter lacks native file capabilities, it returns `10002`, and the framework's default file backend (`sdk.file`) handles storage and parsing. See the `[ErisPulse.file]` configuration section in [Configuration Guide](../../user-guide/configuration.md).



### 模块核心概念

# Module Core Concepts

> [!NOTE]
> **L1 Core Must-Read** — one of the five core documents in the "Reading Path" on the homepage, essential for module development.


This document explains the complete lifecycle of a module from load to unload, along with declarative configuration and storage usage — what the framework does automatically for you and what you only need to write yourself, so you'll know exactly where you stand after reading.

## Module Lifecycle

### Loading Strategy

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """Returns the module loading strategy"""
        return ModuleLoadStrategy(
            lazy_load=True,   # Whether to lazy-load or load immediately
            priority=0,       # Loading priority (higher values load first)
            depends=["OtherModule"]  # Optional: declare other modules this one depends on
        )
```

> If a module declared in `depends` is not registered, the current module will be skipped and a warning logged. Load order is determined by topological sorting; within the same tier, modules are sorted by `priority` in descending order.

> [!NOTE]
> **Cascade unload / cascade reload** (ErisPulse **2.8.0+**): when unloading a module that other modules depend on, the modules depending on it are **cascade-unloaded first** (the logs explain the cascade chain); when hot-reloading any module (local plugin / runtime-registered / PyPI-installed package), the modules depending on it are likewise **cascade-reloaded**, preventing dependents from continuing to run while holding stale instance references. Declaring circular dependencies is rejected at load time with a `RuntimeError`.
>
> **reload means a full reload** (ErisPulse **2.11.0+**): `reload()` by default clears the import cache by top-level package name and re-imports dependent code, runs an automatic syntax pre-check before unloading (on failure the unload is rejected and the old instance keeps serving), and after success verifies code identity (fake-reload warnings / `stale` markers); a failed load can be inspected directly via `sdk.module.last_error(name)` (including the traceback).

### on_load Method

Called when the module loads, used to initialize resources and register event handlers:

```python
async def on_load(self, event):
    # Register event handlers
    @command("hello", help="Greeting command")
    async def hello_handler(event):
        await event.reply("Hello!")
    
    # Use the SDK built-in HTTP client (connection pool managed automatically, no need to manually create a session)
    # Send requests via sdk.client
```

### on_unload Method

Called when the module unloads, used to clean up resources:

```python
async def on_unload(self, event):
    # Clean up custom resources
    # sdk.client is managed by the framework, no need to close it manually
    
    # Cancel event handlers (handled automatically by the framework)
    self.logger.info("Module unloaded")
```

> For creation and cleanup of background tasks (`self.spawn()` / framework fallback cancellation), see [Lifecycle Management](../../advanced/lifecycle.md#background-task-ownership-and-auto-cancellation).

### on_before_unload Method

> [!NOTE]
> This hook requires ErisPulse **2.11.0+**.

An optional hook triggered as the **first step** of the unload pipeline (before `on_unload` and resource reclamation) — at this point all of the module's resources are still intact, making it ideal for saving state to `sdk.storage` before unload / dormancy / reload so the next `on_load` can restore it (lazy-load dormancy's state continuity is based on this):

```python
async def on_before_unload(self, event):
    # event["reason"] indicates the intent: unload / reload / disable / cascade / dormant
    if event["reason"] in ("reload", "dormant"):
        await self.state.aset("snapshot", self.collect_state())
```

A hook failure only logs a warning and does not block the unload process; modules that do not declare this hook behave unchanged. For dormancy / wake-up semantics, see [Lazy-Load Dormancy](../../advanced/lazy-loading.md#lazy-load-dormancy-dormant_after).

### Unload and Full Unload (purge)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

By default, `unload()` only **cancels loading** (unloads the instance and resources) but keeps the registration stub (module class and metadata) — the module can still be rediscovered by discover and re-instantiated via `load()`, without needing to `register()` again.

When you need a **full unload** (release the module class reference and clean up `sys.modules`, so the plugin and its exclusive dependencies can be reclaimed by GC), pass `purge=True`:

```python
# Cancel loading only: keep the registration stub, can be load()ed again at any time
await sdk.module.unload("MyModule")

# Full unload: delete the registration stub + clean up sys.modules (plugin-sourced)
await sdk.module.unload("MyModule", purge=True)
```

| Semantics | `unload()` default | `unload(purge=True)` |
|------|-----------------|----------------------|
| Unload instance and resources (events/tasks/routes/lifecycle/i18n) | ✅ | ✅ |
| Keep registration stub (module class and metadata) | ✅ | ❌ Deleted |
| Clean up `sys.modules` (only for plugin folder sources) | ❌ | ✅ |
| Module class eligible for GC reclamation | ❌ | ✅ |
| Reload | `load()` works directly | Requires `register()` + `load()` first |

> When `purge=True`, dependents cascade-unloaded are purged as well; after unloading, the framework runs `gc.collect()` and checks whether the module class/instance can be reclaimed; residual references trigger a log warning (including the referencing parties, at DEBUG level).

### Lifecycle Overview

Tying the above methods together, here is **everything the framework does behind the scenes** when loading and unloading a module:

```mermaid
flowchart TD
    subgraph Load["Load (register → load)"]
        L1["register: register module class and metadata"] --> L2["Dependency check<br/>skip if missing"]
        L2 --> L3["Topological sort (Kahn + priority)"]
        L3 --> L4["owner injects current_owner"]
        L4 --> L5["Generate config template + register i18n translation keys"]
        L5 --> L6["Instantiate module (inject sdk)"]
        L6 --> L7["Call on_load()"]
        L7 --> L8["Mount as sdk attribute + emit module.load"]
    end

    subgraph Unload["Unload (unload)"]
        U1["Call on_unload()"] --> U2["Fallback-cancel background tasks (self.spawn ownership)"]
        U2 --> U3["Clean up i18n translation keys"]
        U3 --> U4["Remove routes / commands / event handlers (by owner)"]
        U4 --> U5["Clean up lifecycle hooks (by owner)"]
        U5 --> U6["Remove SDK attribute + lazy-load proxy"]
        U6 --> U7["emit module.unload"]
    end

    Load --> Unload
```

**What the framework does for you at load time** (you only write `on_load`; everything else is done automatically):

| Stage | What the framework does automatically |
|------|-------------|
| Owner injection | During instantiation, the module name is wrapped in `owner_scope` — commands/events/hooks/background tasks registered in your `on_load` are **automatically attributed to this module**, and are cleaned up in one step by owner at unload time |
| Config template | For modules declaring `ConfigClass`, the framework automatically generates/fills the `ErisPulse.<ModuleName>` config section |
| i18n translation keys | For modules declaring `I18nClass`, translation keys are registered automatically (and deregistered at unload) |
| Dependency topology | Ordered by the `depends` declaration to ensure depended-on modules load first; circular dependencies are rejected with a `RuntimeError` |
| SDK mounting | After instantiation, mounted at `sdk.<ModuleName>` — only then can you access it via `sdk.MyModule.xxx` |

**What the framework cleans up for you at unload time** (corresponding to U1→U7 above): after `on_unload` finishes, a fallback cleanup runs — background tasks are forcibly cancelled (those created by `self.spawn`; do graceful wrap-up yourself in `on_unload`), i18n keys, routes, command/event handlers, and lifecycle hooks are cleaned up, and finally the SDK attribute is removed. `purge=True` additionally deletes the registration stub + cleans up `sys.modules`.

> This automatic cleanup is exactly what backs the promise of "you only write `on_load`/`on_unload`, no manual unregister needed" — the framework uses owner attribution to turn "whoever registers it cleans it up" into a one-step operation.

## SDK Object

### Accessing Core Modules

```python
from ErisPulse import sdk

# Access all core modules through the sdk object
sdk.logger.info("Log")
await sdk.storage.aset("key", "value")

# Use self.state for module-specific small states (counters/switches/last run time) —
# Keys are automatically prefixed with module.state.<module name>. The state persists after module unload/reload:
count = self.state.get("runs", 0) + 1
self.state.set("runs", count)            # Synchronous (any context)
await self.state.aset("runs", count)     # Asynchronous path
await self.state.aget("runs", 0)
config = sdk.config.getConfig("MyModule")
```

### Inter-Module Communication

```python
# Access other modules
other_module = sdk.OtherModule
result = await other_module.some_method()
```

## Adapter Send Method Query

Because the new standard specification requires overriding the `__getattr__` method to implement the fallback send mechanism, the `hasattr` method can no longer be used to check whether a method exists. Starting from `2.3.5`, a new feature for querying send methods has been added.

### Listing Supported Send Methods

```python
# List all send methods supported by the platform
methods = sdk.adapter.list_sends("onebot11")
# Returns: ["Text", "Image", "Voice", "Markdown", ...]
```

### Getting Detailed Method Information

```python
# Get detailed information about a method
info = sdk.adapter.send_info("onebot11", "Text")
# Returns:
# {
#     "name": "Text",
#     "parameters": [
#         {"name": "text", "type": "str", "default": null, "annotation": "str"}
#     ],
#     "return_type": "Awaitable[Any]",
#     "docstring": "Send a text message..."
# }
```

## Configuration Management

### Declarative Configuration (Recommended)

Since v2.5.2, modules can declare a configuration class via `ConfigClass`, using the same config Schema system as adapters. Configuration is read in real time via `self.cfg`, and changes take effect immediately:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_module.api_key", "default": "API key"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )
    timeout: int = field(
        default=30,
        metadata={
            "description": {"i18n": "my_module.timeout", "default": "Timeout (seconds)"},
            "ui": {"widget": "number", "group": "advanced", "order": 2},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def __init__(self, sdk):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("Module loaded")

    async def on_unload(self, event):
        pass

    async def do_something(self):
        cfg = self.cfg  # Real-time read, type-safe
        api_key = cfg.api_key
        timeout = cfg.timeout
```

`BaseConfig` is a general-purpose configuration base class, applicable to adapters, modules, external projects, and any other scenario. Config fields support i18n multilingual descriptions (see the [i18n documentation](../../advanced/i18n.md#config-field-i18n) for details).

> [!NOTE]
> The lifecycle of modules (including adapters) — loading, unloading, enabling/disabling, etc. — is managed uniformly by the framework (`module manager` / `scope` provide query and control APIs). `ConfigClass` should only carry business parameters; a module does not need to nest additional internal logic deciding "whether it should start itself".

The config Schema system also supports (v2.8.0+, see [Adapter core-concepts](../adapters/core-concepts.md#metadata-conventions) for details):

- **Docstring auto-generated field descriptions**: when metadata `description` is not declared, a fallback is automatically extracted from the docstring's `:ivar field: description` or `Attributes:` section
- **Nested dataclass configuration**: when a field's type is a nested dataclass, schema/template/validation are processed recursively and rendered as nested groups in the WebUI
- **`example` non-persisted fields**: fields with `metadata={"example": True}` are not written to config.toml and are only recorded in `config.full.example` (suitable for verbose, rarely touched advanced config items); once the user sets them manually, they persist as normal

### Config Hot Reload (on_config_update)

Once a module or adapter implements the `on_config_update(old, new)` method, the framework automatically routes calls to it when **config related to this module actually changes** (no need to subscribe to config events yourself), so changing tokens / switches / rate-limit parameters takes effect **without a restart**:

```python
class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def on_config_update(self, old_config, new_config):
        # When ConfigClass is declared, these are type-safe config objects (dict if not declared);
        # when triggered by runtime setConfig(), old_config is None (only new has a value)
        if old_config is None or new_config.api_key != old_config.api_key:
            self.logger.info("API key updated, rebuilding client")
            self._client = build_client(new_config.api_key)
```

Trigger sources and routing rules:

- **Runtime writes** (code or Dashboard calling `setConfig()`): routed by config key prefix matching — only writes that fall within this module's config key (or its sub-keys) trigger the hook, in which case `old_config` is `None`
- **Config file edits** (file watching triggers a full-tree comparison): triggered only when the old and new config sections differ, in which case `old` / `new` are the config objects before and after the change, respectively
- Exceptions thrown inside the callback are caught and logged by the framework, without affecting the config write itself

Usage guidance:

- `self.cfg` reads in real time — simple parameters that don't require rebuilding state (such as timeout seconds) already hold the new value on the next line of code, no need to sync manually in this hook
- Only **stateful resources** that need rebuilding (client connections, connection pools, timers) should be handled in this hook

### Declarative Translation Keys (v2.7.0+)

Since v2.7.0, modules can also declare translation keys centrally via a nested `I18nClass` class, just like declaring `ConfigClass`. The framework **automatically registers** all declared translation keys at load time — no need to call `i18n.register()` manually — and registration happens before config template generation, ensuring that the i18n keys referenced in config descriptions are already available.

```python
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey

class MyModule(BaseModule):
    # Config class (optional)
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="Welcome",
            metadata={
                "description": {"i18n": "mymodule.welcome_msg", "default": "Welcome message"},
            },
        )

    # Translation key collection class (optional)
    class I18nClass(BaseI18n):
        # Attribute names are auto-concatenated into the full key path: <module name>.<attribute name>
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # Language-independent fallback
            zh_CN="Welcome message",
            zh_TW="歡迎訊息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
        )
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="Hello, {name}!",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )
```

For details, see [i18n Recommended Approach](../../advanced/i18n.md#recommended-approach-declaring-translation-keys-via-i18nclass-v270).

### Manual Config Reading (Deprecated)

> **Deprecated**: Please use [Declarative Configuration](#declarative-configuration-recommended) + real-time reading via `self.cfg` instead.

```python
class MyModule(BaseModule):
    def __init__(self, sdk):
        self.sdk = sdk

    def _load_config(self):
        config = self.sdk.config.getConfig("MyModule")
        if not config:
            self.sdk.config.setConfig("MyModule", {"api_key": "", "timeout": 30})
            return {"api_key": "", "timeout": 30}
        return config
```

## Storage System

### Basic Usage

```python
# Store data
await sdk.storage.aset("user:123", {"name": "Zhang San"})

# Retrieve data
user = await sdk.storage.aget("user:123", {})

# Delete data
sdk.storage.delete("user:123")
```

### Transaction Usage

```python
# Use a transaction to ensure data consistency
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
    # If any operation fails, all changes will be rolled back
```

## Event Handling

### Event Handler Registration

```python
from ErisPulse.Core.Event import command, message

# Register a command
@command("info", help="Get information")
async def info_handler(event):
    await event.reply("This is the information")

# Register a message handler
@message.on_group_message()
async def group_handler(event):
    sdk.logger.info(f"Group message received: {event.get_text()}")
```

### Event Handler Lifecycle

The framework automatically manages the registration and deregistration of event handlers; you only need to register them in `on_load`.

## Lazy Loading Mechanism

### How It Works

```python
# The module is only initialized when first accessed
result = await sdk.my_module.some_method()
# ↑ This triggers module initialization
```

### Immediate Loading

For modules that need immediate initialization (such as listeners, timers):

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=False,  # Load immediately
        priority=100
    )
```

## Error Handling

### Exception Catching

```python
async def handle_event(self, event):
    try:
        # Business logic
        await self.process_event(event)
    except ValueError as e:
        self.logger.warning(f"Invalid parameter: {e}")
        await event.reply(f"Invalid parameter: {e}")
    except Exception as e:
        self.logger.error(f"Processing failed: {e}")
        raise
```

### Logging

```python
# Use different log levels
self.logger.debug("Debug info")     # Detailed debugging information
self.logger.info("Running state")   # Normal runtime information
self.logger.warning("Warning")      # Warning information
self.logger.error("Error")          # Error information
self.logger.critical("Fatal error") # Fatal error
```



### Event 包装类详解

# Event Wrapper Class in Detail

> [!NOTE]
> **L1 Core Must-Read** — one of the five core documents in the "Reading Path" on the homepage, essential for module development.

The `event` parameter in handlers can directly call `.get_text()` / `.reply()` / `.wait_reply()` thanks to the Event wrapper class. This document is its complete method reference — consult it as needed when writing event handlers; method signatures and behaviors here are authoritative.

## Adding Type Annotations for the event Parameter

The `event` parameter of an event handler is an **Event wrapper class** (a dict subclass). It is **strongly recommended** to annotate it with the `Event` type (it still runs without the annotation at runtime; the annotation serves IDE autocompletion and static checks):

```python
from ErisPulse.Core.Event import Event

@message.on_private_message()
async def handler(event: Event):
    text = event.get_text()   # IDE autocompletes all convenience methods
    await event.reply(text)   # typos can be caught by static checks
```

Without the annotation, the IDE cannot recognize the methods on Event (`get_text()` / `reply()` / `wait_reply()` / platform extension methods are all not suggested), and you have to spell them from memory.

> **Note the distinction**: the `event` in event handler callbacks is an **Event wrapper class** (annotated as `Event`); the `event` in module lifecycle methods `on_load` / `on_unload` is a plain **dict** (annotated as `dict`). Do not confuse the two.

## Core Features

- **Fully dict-compatible**: Event inherits from dict
- **Convenience methods**: provides a large number of convenience methods
- **Dot access**: supports accessing event fields with dot notation
- **Backward compatible**: all methods are optional

## Core Field Methods

```python
from ErisPulse.Core.Event import command, Event

@command("info")
async def info_command(event: Event):
    event_id = event.get_id()
    platform = event.get_platform()
    time = event.get_time()
    print(f"ID: {event_id}, Platform: {platform}, Time: {time}")
```

## Message Event Methods

```python
from ErisPulse.Core.Event import message, Event

@message.on_private_message()
async def private_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"Hello, {nickname}!")
```

## Message Type Checks

```python
from ErisPulse.Core.Event import message, Event

@message.on_group_message()
async def group_handler(event: Event):
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    await event.reply(f"Type: {'Private chat' if is_private else 'Group chat'}")
```

## Reply Features

```python
from ErisPulse.Core.Event import command, Event

@command("ask")
async def ask_command(event: Event):
    await event.reply("Please enter your name:")
    reply = await event.wait_reply(timeout=30)
    if reply:
        name = reply.get_text()
        await event.reply(f"Hello, {name}!")

@command("price")
async def price_command(event: Event):
    await event.reply("Please enter an amount (e.g., 5 yuan):")
    # The reply must match the regex, otherwise keep waiting until timeout
    reply = await event.wait_reply(timeout=30, regex=r"\d+\s*yuan")
    if reply:
        await event.reply(f"Amount received: {reply.get_text()}")
```

#### Beyond reply: send_chain

For scenarios `reply()` cannot cover — platform-specific modifier methods (such as Expire/Board types), multiple consecutive modifiers,
or action-type sends without a content parameter — use `event.send_chain` to obtain a send chain with the target and sending account already set,
then freely append modifiers and send:

```python
await event.send_chain.At(event.user_id).Text("content")     # chained modifiers + send
```

For the list of modifier methods, see [Send Method Specification](../../standards/send-method-spec.md).

## Advanced Interactive Sessions

> [!NOTE]
> Features in this section require ErisPulse **2.8.0+**.

```python
# Session timed reminder: remind after 5 minutes without a reply; auto-cancels once the user replies
reminder = event.remind(300, "Still there? Reply 'quit' if you don't want to chat")
reminder.cancel()  # can also be cancelled manually

# Timeout escalation: guaranteed delivery when time is up (not cancelled by replies), e.g. notify the master when a ticket stays unhandled for too long
event.escalate(1800, lambda e: notify_master("Ticket timed out"))

# Multi-path waiting: wait for "agree" and "decline" simultaneously; first come, first served
which, reply = await event.select(
    event.expect(pattern="agree*", user="10001"),
    event.expect(pattern="decline*", user="10002"),
    timeout=60,
)
if which is None:
    await event.reply("Approval not received before timeout")

# Session-level waiting: replies from anyone in the same group can match (group collaboration)
reply = await event.wait_reply(session=True, prompt="Could any expert here help answer?")

# Session inbox: the most recent 20 messages of the current session (including the bot; foundation for AI context / repeat prevention)
messages = await event.history(20)

# Message transaction: automatically recalls messages already sent within the transaction when an exception occurs
async with event.message_tx():
    await event.reply("Processing, please wait...")
    result = await do_something()
    await event.reply(f"Done: {result}")
```

## Command Information Retrieval

```python
from ErisPulse.Core.Event import command, Event

@command("cmdinfo")
async def cmdinfo_command(event: Event):
    cmd_name = event.get_command_name()
    cmd_args = event.get_command_args()
    await event.reply(f"Command: {cmd_name}, Args: {cmd_args}")
```

## Notice Event Methods

```python
from ErisPulse.Core.Event import notice, Event

@notice.on_friend_add()
async def friend_add_handler(event: Event):
    await event.reply("Thanks for adding me as a friend!")
```

## Method Quick Reference

### Core Methods

#### Event Basic Information
- `get_id()` - Get event ID
- `get_time()` - Get event timestamp (Unix seconds)
- `get_type()` - Get event type (message/notice/request/meta)
- `get_detail_type()` - Get event detail type (private/group/friend etc.)
- `get_platform()` - Get platform name

#### Bot Information
- `get_self_platform()` - Get bot platform name
- `get_self_user_id()` - Get bot user ID
- `get_self_bot_id()` - Get inbound Bot identifier (scope / identity / record perspective: `self.user_id` preferred, fallback to `self.account_id` if missing)
- `get_self_account_id()` - Get bot account ID (outbound routing perspective: `self.account_id` preferred, `get_file` / `Using` etc. outbound calls bind account based on this)
- `get_self_info()` - Get complete bot information dictionary

#### Session Identifiers
- `get_target_id()` - Get unified target ID (returns `group_id` for group chats, `channel_id` for channels, `user_id` for private chats, in order group → channel → guild → thread → user)
- `get_session_id()` - Get unique session identifier, format: `{platform}:{detail_type}:{target_id}`

### Message Event Methods

#### Message Content
- `get_message()` - Get message segment array (OneBot12 format)
- `get_alt_message()` - Get alternative message text
- `get_text()` - Get plain text content (`get_alt_message()` alias)
- `get_message_text()` - Get plain text content (`get_alt_message()` alias)

#### Sender Information
- `get_user_id()` - Get sender user ID
- `get_user_nickname()` - Get sender nickname
- `get_sender()` - Get sender complete information dictionary

#### Group/Channel Information
- `get_group_id()` - Get group ID (group chat messages)
- `get_channel_id()` - Get channel ID (channel messages)
- `get_guild_id()` - Get server ID (server messages)
- `get_thread_id()` - Get topic/subchannel ID (topic messages)

#### @Message Related
- `has_mention()` - Whether message contains @bot
- `get_mentions()` - Get list of all mentioned user IDs

### Message Type Detection

#### Basic Detection
- `is_message()` - Whether event is a message event
- `is_private_message()` - Whether event is a private message
- `is_group_message()` - Whether event is a group message
- `is_at_message()` - Whether event is an @message (`has_mention()` alias)

### Notice Event Methods

#### Notice Operator
- `get_operator_id()` - Get operator ID
- `get_operator_nickname()` - Get operator nickname

#### Notice Type Detection
- `is_notice()` - Whether event is a notice event
- `is_group_member_increase()` - Group member increase event
- `is_group_member_decrease()` - Group member decrease event
- `is_friend_add()` - Friend add event (matches `detail_type == "friend_increase"`)
- `is_friend_delete()` - Friend delete event (matches `detail_type == "friend_decrease"`)

### Request Event Methods

#### Request Information
- `get_comment()` - Get request comment

#### Request Type Detection
- `is_request()` - Whether event is a request event
- `is_friend_request()` - Whether event is a friend request
- `is_group_request()` - Whether event is a group request

#### Request Approval (approve / reject)

Register request handlers and make decisions on requests:

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend(event):
    request_id = event.get_request_id()   # Request identifier (throws ValueError if missing in approve/reject)
    if event.get_comment() == "secret":
        result = await event.approve()    # Approve (can include comment: approve(comment="welcome"))
    else:
        result = await event.reject()     # Reject
    if result.get("status") != "ok":
        # Standard response format, failure message explains reason (e.g. 34001 request expired)
        pass

@request.on_group_request()               # Group application / invitation
async def handle_group(event):
    await event.approve()
```

> Approval actions are executed via adapter `Request` DSL; return values, error codes and adapter implementation requirements are described in
> [Request Operation Specification](../../standards/request-action-spec.md). The generic registerer
> `request.on_request()` (not type-specific) is also available.

#### Chain Control (done / is_processed / is_stopped)

- `done(claim=True)` - Claim (default) or just block subsequent lower-priority handlers
- `is_processed()` - Whether current event has been claimed
- `is_stopped()` - Whether current event processing chain has been blocked

The full semantics of claiming and blocking (priority interaction, command claiming) are described in
[Event Handling Introduction · Chain Control: Claiming and Blocking](../../getting-started/event-handling.md#链路控制认领与阻断).

### Reply Functionality

#### Basic Reply
- `reply(content, method="Text", at_sender=False, quote=False, at_users=None, reply_to=None, at_all=False, via=None, **kwargs)` - General reply method
  - `content`: Content to send (text, URL, etc.)
  - `method`: Sending method, default "Text", can be "Image"/"Voice"/"Video"/"File", etc.
  - `at_sender`: Whether to @ sender (automatically extract user_id)
  - `quote`: Whether to quote reply to current message (automatically extract message_id)
  - `at_users`: List of users to @, e.g. `["user1", "user2"]`
  - `reply_to`: Manually specify the message ID to reply to
  - `at_all`: Whether to @ all members
  - `**kwargs`: Additional parameters (e.g. user_id for Mention method)

- `reply_ob12(message)` - Reply using OneBot12 message segments
  - `message`: OneBot12 message segment list or dictionary, can be built with MessageBuilder

#### Platform Capability Query
- `supports(method)` - Check if current platform supports a sending method (e.g. `"Image"`, `"Voice"`), returns `bool`
- `available_methods()` - List all available sending methods on current platform, returns list of method names

#### Forward Functionality

> **Note**: Forwarding functionality requires implementation through the adapter's Send DSL; the Event wrapper class itself does not provide direct forwarding methods.

```python
# Forward message to group
adapter = sdk.adapter.get(event.get_platform())
target_id = event.get_group_id()  # Or specify other group ID
await adapter.Send.To("group", target_id).Text(event.get_text())
```

> **Multi-account deployment**: Event processing chains do **not** require explicit account specification for sending — the framework injects the account identifier that triggered the event into the call context at the event dispatch entry point. `Send` / `Api` / `Request` chains automatically bind to the account that triggered the event if no explicit `Using()` is specified (explicit `Using()` always takes precedence; default account is used in scenarios like timers without event context). Thus, the above forwarding will be sent from the account that received the event, without additional code.

#### Cross-account Duplicate Handling

When multiple accounts are in the same group, the same physical message may be received by each account. The framework handles this via `ErisPulse.framework.cross_account_policy` (default `off` no association):

- `mark`: Subsequent copies are distributed normally, but the event top level injects a `multi_receipt` field (`{"event_id": first claimed event id, "self_id": first claimed account}`) — modules read this field to decide whether to skip responses
- `drop`: Copies are discarded directly at the distribution entry point, modules are unaware
- **@mention privilege**: Copies where the mention target matches the account identity (`self.user_id` / `self.account_id`) are not subject to association (no `multi_receipt` injection, not `drop`) — modules of the account being mentioned (`on_at_message` driven) always receive their own event
- **Session account binding**: `ErisPulse.framework.session_accounts` can precisely bind a session to a single owning account (bound sessions only distribute to the owning account, other account copies are discarded; independent of policy, @mention privilege is preserved)

> Configuration format, prefix key notation, and three-tier deduplication division are detailed in [Adapter Core Concepts](../adapters/core-concepts.md) and [Configuration File Guide](../../user-guide/configuration.md).

### Wait Reply Functionality

- `wait_reply(prompt=None, timeout=60.0, callback=None, validator=None, method="Text", pattern=None, regex=None)` - Wait for user reply
  - `prompt`: Prompt message, if provided will be sent to the user
  - `timeout`: Timeout period (seconds), default 60 seconds
  - `callback`: Callback function, executed when reply is received
  - `validator`: Validation function, used to validate if reply is valid
  - `method`: Sending method for prompt, default "Text"
  - `pattern`: Glob wildcard (`*` / `?` / `[seq]`), reply text must match, otherwise continue waiting
  - `regex`: Regular expression, reply text must match (choose one of `pattern` or `regex`), otherwise continue waiting
  - Returns the Event object of the user reply, returns `None` if timeout

#### Interaction Methods

- `confirm(prompt=None, timeout=60.0, yes_words=None, no_words=None, method="Text", hint=False)` - Confirmation dialog
  - Returns `True` (confirm) / `False` (deny) / `None` (timeout)
  - Built-in Chinese and English confirmation words are automatically recognized, custom word sets can be provided
  - `method`: Sending method, default "Text"; supports "Image"/"Markdown" and other non-text methods for sending prompts
  - `hint`: Whether to automatically append confirmation word prompts at the end of the prompt (e.g. "（是/否）"), default False

- `choose(prompt, options, timeout=60.0, method="Text", options_format="auto", merge_prompt=False, placeholder="{options}")` - Selection menu
  - `options`: List of option texts
  - Returns option index (0-based), returns `None` if timeout
  - `method`: Sending method, default "Text"; text-based methods (Text/Markdown/md/Html/h5) automatically merge options to the end
  - `options_format`: Option format (default: "auto", automatically select built-in style based on method)
    - `"auto"`: Markdown→unordered list (`- 1.option`), Html→ordered list (`<ol>`), others→plain text list
    - `"list"`: One per line, e.g. ``1. Option A\n2. Option B``
    - `"inline"`: Display in a single line, e.g. ``1.A | 2.B``
    - `"md"`: Markdown unordered list
    - `"html"`: Html ordered list
    - `callable`: Custom function, receives ``list[str]`` and returns ``str``
  - `merge_prompt`: Whether to forcibly merge into a single message, default False
    - `False` (default): Text-based methods automatically merge; non-text methods first send prompt then send Text options
    - `True`: Regardless of method, always merge into a single message, sent using the specified method
  - `placeholder`: Option insertion placeholder, default `{options}`; the position of this marker in the prompt is replaced with the option text, set to empty string to always append to the end

- `collect(fields, timeout_per_field=60.0)` - Form collection
  - `fields`: Field list, each item contains `key`, `prompt`, optional `validator`, optional `method`
  - Returns `{key: value}` dictionary, returns `None` if any field times out
  - Each field supports `method` key to specify sending method, e.g. collecting images with `{"key": "avatar", "prompt": "Please send avatar", "method": "Image"}`
  - Each field can have an optional `options` key (list), when provided, this field becomes a multiple choice (automatically uses choose logic)
  - Each field can have optional `options_format`, `merge_prompt`, `placeholder` keys to control option format, message merging behavior, and placeholder

- `wait_for(event_type="message", condition=None, timeout=60.0)` - Wait for any event
  - `condition`: Filtering function, returns `True` when matched
  - Returns matching Event object, returns `None` if timeout

- `conversation(timeout=60.0)` - Create multi-turn conversation context
  - Returns `Conversation` object, supports `say()`/`wait()`/`confirm()`/`choose()`/`collect()`/`stop()`
  - `is_active` property indicates whether conversation is active

#### Interaction Method Examples

**confirm() - Confirmation dialog:**

```python
from ErisPulse.Core.Event import Event
@command("delete", help="Delete data")
async def delete_handler(event: Event):
    if await event.confirm("Are you sure to delete all data?"):
        sdk.storage.delete("all_data")
        await event.reply("Data has been deleted")
    else:
        await event.reply("Cancelled")
```

**confirm() - With prompt words:**

```python
# hint=True appends "（是/否）" at the end of the prompt
if await event.confirm("Continue?", hint=True):
    await event.reply("Continued")
# User sees: Continue?（是/否）
```

**choose() - Selection menu:**

```python
from ErisPulse.Core.Event import Event
@command("color", help="Choose color")
async def color_handler(event: Event):
    choice = await event.choose("Please choose color:", ["Red", "Green", "Blue"])
    if choice is not None:
        colors = ["Red", "Green", "Blue"]
        await event.reply(f"You chose: {colors[choice]}")
```

**choose() - Option formatting and message merging:**

```python
# inline format: options displayed in a single line
choice = await event.choose("Please choose:", ["A", "B", "C"], options_format="inline")
# Output: 1.A | 2.B | 3.C

# Custom format
choice = await event.choose("Please choose:", ["Cat", "Dog"],
    options_format=lambda opts: " / ".join(opts))
# Output: Cat / Dog

# options_format="auto" (default): automatically select built-in style based on method
# Markdown → unordered list
choice = await event.choose(
    "## Please choose", ["Cat", "Dog"],
    method="Markdown",  # auto recognizes as md list
)
# Output:
# ## Please choose
# - 1. Cat
# - 2. Dog

# Html → ordered list
choice = await event.choose(
    "<h2>Please choose</h2>", ["Cat", "Dog"],
    method="Html", merge_prompt=True,  # auto recognizes as html list
)
# Output:
# <h2>Please choose</h2>
# <ol><li>1. Cat</li><li>2. Dog</li></ol>

# Merge mode + placeholder
choice = await event.choose(
    "## Please choose\n{options}\nPlease reply with number",
    ["Cat", "Dog"],
    method="Markdown", merge_prompt=True,
)

# Custom placeholder
choice = await event.choose(
    "Choose: [choices]",
    ["Cat", "Dog"],
    placeholder="[choices]",
)
```

**collect() - Form collection:**

```python
from ErisPulse.Core.Event import Event
@command("register", help="Register")
async def register_handler(event: Event):
    data = await event.collect([
        {"key": "name", "prompt": "Please enter name:"},
        {"key": "age", "prompt": "Please enter age:",
         "validator": lambda e: e.get_text().isdigit()},
    ])
    if data:
        await event.reply(f"Registration successful! {data['name']}, {data['age']} years old")
```

**Non-Text method reply:**

```python
await event.reply("http://example.com/img.jpg", method="Image")
await event.reply("http://example.com/audio.mp3", method="Voice")

from ErisPulse.Core.Event import MessageBuilder
segments = MessageBuilder.text("Look at this image:").image("http://example.com/img.jpg").build()
await event.reply_ob12(segments)
```

> Full Conversation multi-turn dialog usage is detailed in [Conversation Multi-turn Dialog](../../advanced/conversation.md).

### Command Information

#### Command Basics
- `get_command_name()` - Get command name
- `get_command_args()` - Get command argument list
- `get_command_raw()` - Get raw command text
- `get_command_info()` - Get complete command information dictionary
- `is_command()` - Whether event is a command

### Raw Data

- `get_raw()` - Get raw platform event data
- `get_raw_type()` - Get raw platform event type

### Platform Extension Methods

Adapters can register platform-specific methods for Event wrapper classes. Methods are only available on Event instances of the corresponding platform, and raise `AttributeError` if accessed on other platforms.

Platform methods take precedence over built-in methods via `Event.__getattribute__`, so they can override built-in interaction methods like `confirm`, `choose`, `collect`, `wait_reply`, providing platform-specific implementations (e.g., buttons, cards). Built-in implementations are exported as `_builtin_*` functions for overriding.

```python
# Email event - only email methods
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ Returns "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram event - only Telegram methods
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ Returns "private"
event.get_subject()      # ❌ AttributeError

# Built-in methods always available
event.get_text()         # ✅ Any platform
event.reply("hi")        # ✅ Any platform
```

### Query Registered Methods

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("email")
# ["get_subject", "get_from", ...]
```

### `hasattr` and `dir` Support

```python
hasattr(event, "get_subject")   # Returns True only if platform="email"
"get_subject" in dir(event)     # Same as above
```

### Cross-platform Extension (Wildcard)

`register_event_method` and `register_event_mixin` support passing `"*"` as platform name, registering methods available on **all** platform Event instances. Suitable for cross-platform reusable features like AI chat, context management.

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    # self is Event instance, can access event data and built-in methods
    await self.reply(f"AI: {prompt}")
```

After registration, any platform event handler can call `event.ai_chat(...)`.

Method resolution priority (from high to low): platform-specific methods → wildcard methods → built-in methods → dict key access.

> Adapter developers register extension methods as described in [Event System API - Cross-platform Extension (Wildcard)](../../api-reference/event-system.md#跨平台扩展通配符).



### 模块开发最佳实践

# Module Development Best Practices

> [!TIP]
> **When to read this**: After writing your first module, it is recommended to read this section (engineering best practices). If not needed, you can skip it without affecting other features.

This document summarizes engineering conventions for module development: asynchronous operations should not block the event loop, configurations should be declarative, and resources managed by others should be released upon unloading. Following these practices helps avoid common pitfalls in module development such as memory leaks, lingering background tasks, and失效热重载 (hot reload failure).

## Module Design

### 1. Single Responsibility Principle

Each module should only handle one core functionality:

```python
# Good design: Each module handles one function
class WeatherModule(BaseModule):
    """Module for weather queries"""
    pass

class NewsModule(BaseModule):
    """Module for news queries"""
    pass

# Bad design: A module handles multiple unrelated functions
class UtilityModule(BaseModule):
    """Contains multiple functions like weather, news, and jokes"""
    pass
```

### 2. Module Naming Convention

```toml
[project]
name = "ErisPulse-ModuleName"  # Use the ErisPulse- prefix
```

### 3. Clear Configuration Management

It is recommended to use declarative configuration (`ConfigClass` + `BaseConfig`) to gain type safety, automatic template generation, and WebUI form support:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_url: str = field(default="https://api.example.com", metadata={
        "description": {"i18n": "my_module.api_url", "default": "API address"},
    })
    timeout: int = field(default=30, metadata={
        "description": {"i18n": "my_module.timeout", "default": "Timeout (seconds)"},
    })
    cache_ttl: int = field(default=3600, metadata={
        "description": {"i18n": "my_module.cache_ttl", "default": "Cache TTL (seconds)"},
    })

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def do_something(self):
        cfg = self.cfg  # Type-safe, live reading
        await self._fetch(cfg.api_url, timeout=cfg.timeout)
```

Alternatively, you can continue using manual configuration storage (see [Module Core Concepts](core-concepts.md#configuration-management)).

### Declarative Translation Keys (v2.7.0+)

Modules can declare translation keys via `I18nClass`, which the framework automatically registers into the i18n system, eliminating the need for manual `i18n.register()` calls.

```python
from ErisPulse.Core.Bases import BaseI18n, I18nKey

class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        # Translation keys with placeholders
        welcome: I18nKey = I18nKey(
            default="Welcome, {name}!",
            zh_CN="欢迎你，{name}！",
            zh_TW="歡迎你，{name}！",
            en="Welcome, {name}!",
            ja="ようこそ、{name}！",
            ru="Добро пожаловать, {name}!",
        )
        # Description for configuration fields
        api_url: I18nKey = I18nKey(
            default="API URL",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API URL",
            ja="API URL",
            ru="API URL",
        )
```

For detailed usage, see [i18n Documentation](../../advanced/i18n.md#recommended-usage-declaring-translation-keys-via-i18nclass-v270).

## Asynchronous Programming

### 1. Use Asynchronous Libraries

```python
# Recommended: Use SDK's built-in HTTP client (asynchronous, with automatic logging and statistics)
from ErisPulse.Core import client

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await client.get(url)
        return await resp.json()

# Alternatively, use sdk.client (same effect)
from ErisPulse import sdk

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await sdk.client.get(url)
        return await resp.json()

# Do not use aiohttp directly (not convenient for framework management)
import aiohttp

class MyModule(BaseModule):
    async def fetch_data(self, url):
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                return await response.json()

# Do not use requests (synchronous, blocks event loop)
import requests

class MyModule(BaseModule):
    def fetch_data(self, url):
        return requests.get(url).json()  # Blocks event loop
```

### 2. Correct Asynchronous Operations

```python
from ErisPulse.Core.Event import Event  # Strongly recommend using Event annotation; for custom methods, see epsdk types

async def handle_command(self, event: Event):
    # Time-consuming operations requiring results: directly await (clear lifecycle)
    result = await self._long_operation()

async def on_load(self, event: dict):
    # Background tasks (polling/timer/fire-and-forget): use self.spawn(),
    # framework automatically cancels on on_unload, avoiding self reference leaks
    self.spawn(self._poll())
```

> [!NOTE]
> Background tasks are recommended to use `self.spawn()` (ErisPulse **2.8.0+**). **As of 2.8.3**, raw `asyncio.create_task`
> will also be automatically registered under the module (Task Factory automatically registers, framework cancels on unload, no longer leaks `self` reference);
> `self.spawn()` remains the recommended approach—supports non-main loop thread scheduling back to main loop, and explicitly specifies `owner=`.
> **For versions before 2.8.3**, raw tasks are not registered and will hold `self` reference, causing module instances to never be reclaimed
> (hot reload leak), so `self.spawn()` must be used. See [Lifecycle Management](../../advanced/lifecycle.md#background-task-ownership-and-automatic-cancellation).

### 3. Resource Management

```python
async def on_load(self, event):
    # SDK clients manage connection pools automatically; no need to manually create sessions
    pass
    
async def on_unload(self, event):
    # If custom clients are needed, remember to clean up resources
    pass
```

## Event Handling

### 1. Use Event Wrapper Class

```python
from ErisPulse.Core.Event import Event
# Use convenient methods of Event wrapper class
@command("info")
async def info_command(event: Event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"Hello, {nickname}!")

# Instead of directly accessing dictionary
@command("info")
async def info_command(event: Event):
    user_id = event["user_id"]  # Less clear, prone to errors
```

### 2. Reasonable Use of Lazy Loading

```python
# Infrequent command module: declare activate_on trigger, automatically activate on first matching command arrival (maintain lazy loading)
class CommandModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"command": {"name": "dice", "help": "Roll a dice", "aliases": ["d"]}},
        ])

# Infrequent listener module: declare event trigger, automatically activate on event arrival
class ListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"notice": "group_member_increase"},
        ])

# High-frequency triggers (process every message) or modules that must be ready at startup: load immediately
class HotListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=False)

# Tool modules are suitable for lazy loading
class UtilityModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True)
```

> The complete syntax for `activate_on` (three forms of events / command shorthand and dict declaration / help fallback chain) is described in
> [Lazy-Loading Module System](../../advanced/lazy-loading.md#event-driven-lazy-activation-activate_on).

### 3. Event Handler Registration

```python
from ErisPulse.Core.Event import Event
async def on_load(self, event):
    # Register event handlers in on_load
    @command("hello")
    async def hello_handler(event: Event):
        await event.reply("Hello!")
    
    @message.on_group_message()
    async def group_handler(event: Event):
        self.logger.info("Received group message")
    
    # No need to manually deregister; framework handles automatically
```

## Utility Modules: Releasing Resources When Managing Others' Objects

**When needed**: Your module manages objects for other modules (timers, subscribers, connections, cache entries...). If these references are not discarded after the other module unloads, the other module instance cannot be reclaimed—this is the most common cause of memory leaks in utility modules.

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class MyToolModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {module name: managed objects}

    def register(self, entry):
        owner = on_cleanup(self._drop)   # ① Register cleanup chain when registering, automatically identify caller
        self._entries.setdefault(owner, []).append(entry)

    def _drop(self, owner: str):
        self._entries.pop(owner, None)   # ② When the other module unloads, framework automatically calls: discard its objects

    async def on_unload(self, event):
        off_cleanup(self._drop)          # ③ Unregister hook before self-unloading
```

That's it. The framework guarantees:

- When the other module is **unloaded / disabled** (or adapter closed), `_drop("other module name")` will definitely be called
- **Automatic caller identification**: The caller directly calls `sdk.MyToolModule.register(...)` in `on_load`, or calls via `sdk.module.call("MyToolModule", "register", ...)`; both can correctly identify who it is
- No need to worry about timing—the hook is triggered within the framework cleanup chain, earlier than leak detection, and will not cause false positives

Consequences of not integrating: When the other module `purge` unloads completely, the instance cannot be reclaimed (leak detection reports "unreclaimable"); if the other module does not also deregister to you in `on_unload`, the leak is permanent.

**Ordinary modules (not managing others' objects) do not need to concern themselves with this**—framework resources (commands / handlers / routes / background tasks...) are automatically cleaned up upon unloading.

> Details about trigger timing, caller identification rules, timeout, and fault tolerance are described in
> [Ownership System · Tool Module Guide](../../advanced/ownership.md#tool-module-guide-managing-handlers-of-other-modules).

## Error Handling

### 1. Categorized Exception Handling

```python
from ErisPulse.Core.Event import Event
from ErisPulse.Core.Bases.errors import ClientError

async def handle_event(self, event: Event):
    try:
        result = await self._process(event)
    except ValueError as e:
        # Expected business errors
        self.logger.warning(f"Business warning: {e}")
        await event.reply(f"Parameter error: {e}")
    except ClientError as e:
        # Network errors (sdk.client's underlying aiohttp exceptions are automatically converted)
        self.logger.error(f"Network error {e.method} {e.url}: {e}")
        await event.reply("Network request failed, please try again later")
    except Exception as e:
        # Unexpected errors
        self.logger.error(f"Unknown error: {e}", exc_info=True)
        await event.reply("Processing failed, please contact the administrator")
        raise
```

### 2. Timeout Handling

```python
# Recommended: Use SDK's built-in client (includes timeout and retry)
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import ClientTimeoutError

async def fetch_with_timeout(self, url, timeout=30):
    try:
        resp = await client.get(url, timeout=timeout)
        return await resp.json()
    except ClientTimeoutError:
        self.logger.warning(f"Request timeout: {url}")
        raise
```

## Storage System

### 1. Use Transactions

```python
# Use transactions to ensure data consistency
async def update_user(self, user_id, data):
    with self.sdk.storage.transaction():
        self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
        self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])

# ❌ Not using transactions may cause data inconsistency
async def update_user(self, user_id, data):
    self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
    # If an error occurs here, the above setting cannot be rolled back
    self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])
```

### 2. Batch Operations

```python
# Use batch operations to improve performance
def cache_multiple_items(self, items):
    self.sdk.storage.set_multi({
        f"item:{k}": v for k, v in items.items()
    })

# ❌ Multiple calls are inefficient
def cache_multiple_items(self, items):
    for k, v in items.items():
        self.sdk.storage.set(f"item:{k}", v)
```

## Logging

### 1. Reasonable Use of Log Levels

```python
# DEBUG: Detailed debugging information (only during development)
self.logger.debug(f"Input parameters: {params}")

# INFO: Normal operation information
self.logger.info("Module loaded")
self.logger.info(f"Processing request: {request_id}")

# WARNING: Warning information, does not affect main functionality
self.logger.warning(f"Configuration item {key} not set, using default value")
self.logger.warning("API response is slow, optimization may be needed")

# ERROR: Error information
self.logger.error(f"API request failed: {e}")
self.logger.error(f"Failed to process event: {e}", exc_info=True)

# CRITICAL: Fatal errors, need immediate handling
self.logger.critical("Database connection failed, bot cannot run normally")
```

### 2. Structured Logging

```python
# Use structured logging for easier parsing
self.logger.info(f"Processing request: request_id={request_id}, user_id={user_id}, duration={duration}ms")

# ❌ Use unstructured logging
self.logger.info(f"Processing request, from user {user_id}, took {duration} milliseconds")
```

## Performance Optimization

### 1. Use Caching

```python
class MyModule(BaseModule):
    def __init__(self):
        self._cache = {}
        self._cache_lock = asyncio.Lock()
    
    async def get_data(self, key):
        async with self._cache_lock:
            if key in self._cache:
                return self._cache[key]
            
            # Fetch from database
            data = await self._fetch_from_db(key)
            
            # Cache data
            self._cache[key] = data
            return data
```

### 2. Avoid Blocking Operations

```python
from ErisPulse.Core.Event import Event
# Use asynchronous operations
async def process_message(self, event: Event):
    # Asynchronous processing
    await self._async_process(event)

# ❌ Blocking operation
async def process_message(self, event: Event):
    # Synchronous operation, blocks event loop
    result = self._sync_process(event)
```

## Security

### 1. Protection of Sensitive Data

```python
# Store sensitive data in configuration (declarative ConfigClass, secret fields do not enter logs/exports)
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule, BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={"description": "API key", "secret": True},
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def check_api_key(self):
        if not self.cfg.api_key or self.cfg.api_key == "YOUR_API_KEY_HERE":
            raise ValueError("Please configure a valid API key in config.toml")

# ❌ Hardcoded sensitive data
class MyModule(BaseModule):
    API_KEY = "sk-1234567890"  # Do not do this!
```

### 2. Input Validation

```python
from ErisPulse.Core.Event import Event
# Validate user input
async def process_command(self, event: Event):
    user_input = event.get_text()
    
    # Validate input length
    if len(user_input) > 1000:
        await event.reply("Input too long, please re-enter")
        return
    
    # Validate input format
    if not re.match(r'^[a-zA-Z0-9]+$', user_input):
        await event.reply("Invalid input format")
        return
```

## Testing

### 1. Unit Tests

```python
import pytest
from ErisPulse.Core.Bases import BaseModule

class TestMyModule:
    def test_config_defaults(self):
        """Test configuration default values"""
        config = MyModule.ConfigClass()
        assert config.timeout == 30
```

### 2. Integration Tests

```python
@pytest.mark.asyncio
async def test_command_handling():
    """Test command handling"""
    module = MyModule()
    await module.on_load({})
    
    # Simulate command event
    event = create_test_command_event("hello")
    await module.handle_command(event)
```

## HTTP Route Lifecycle

HTTP/WebSocket routes registered by modules through `router` have their lifecycle automatically managed by the framework based on the **ownership principle**:

- The namespace at registration is the ownership identifier; **on reload/unload, the framework automatically cleans up all route and connection resources under this ownership**, no need for manual deregistration
- Therefore, **`on_load` must unconditionally re-register routes**. Do not use instance-level boolean flags for "register only once" optimization: configuration hot reload triggers stop/start and **reuses the same instance**, flag remnants will cause routes to be cleaned up and **permanently lost**, manifesting as 404 errors for the interface and requiring a process restart to recover

```python
class MyModule(BaseModule):
    async def on_load(self):
        # Re-register unconditionally every time loaded
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

When you need to manually unload routes in advance (such as dynamically taking down an entry), you can actively deregister:

```python
from ErisPulse.Core import router

router.unregister_http_route("MyModule", "/api/panel")
```

- Frontend/callers may temporarily receive 404 errors during the hot reload window, which is a transient phenomenon; for browser-facing interactive pages, limited automatic retries for 404 are recommended

## Deployment

### 1. Version Management

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
```

Follow semantic versioning:
- MAJOR.MINOR.PATCH
- Major version: Incompatible API changes
- Minor version: Backward-compatible feature additions
- Patch version: Backward-compatible bug fixes

### 2. README Header

The README generated by `epsdk create` already includes the ErisPulse header (logo + badge row). Two recommended modes:

**Mode A — Only ErisPulse Logo (Default):**

```markdown
<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="MyModule" />

# MyModule

**One-sentence description**

<p>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/pypi/v/ErisPulse-MyModule?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/badge/Python-3.11+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/Powered_by-ErisPulse-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ErisPulse"></a>
</p>

</div>
```

**Mode B — Module Icon × ErisPulse Logo (when having a custom icon):**

```markdown
<div align="center">

<img src=".github/assets/MyModuleIcon.svg" width="120" alt="MyModule" />
<span style="font-size:44px;color:#c8c8c8;margin:0 18px;vertical-align:middle;">×</span>
<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" height="120" alt="ErisPulse" />

# MyModule
(Same badge row as above)
</div>
```

You can add GitHub Stars, Downloads, and other badges as needed. The logo can also be downloaded locally to the project (`.github/assets/ErisPulseLogo.png`) and referenced with a relative path.



### 数据模型层（ORM）

# Data Model Layer (ORM)

> [!TIP]
> **When to read this**: When you need data models, automatic table creation, or relationship mapping. Skip it if not needed—it won't affect the use of other features.

> [!NOTE]
> **The ORM is async-native**: All CRUD methods (`create` / `get` / `save` / `delete` / `create_table` / QuerySet terminal operations) are `async def` and can simply be `await`ed inside the event loop—the underlying drivers are aiosqlite / aiomysql / asyncpg (switched along with the storage backend), so there is no synchronous blocking. The synchronous `get`/`set` of KV storage is a compatibility layer, unrelated to the ORM.

Since 2.9.0, the framework ships with a built-in declarative data model layer: inherit `Model` and declare fields with `Field` to gain automatic table creation and full CRUD capabilities. Models are built directly on top of the built-in storage layer—SQLite / MySQL / PostgreSQL is determined by the `ErisPulse.storage.backend` configuration, and **switching backends requires no changes to model code**.

## Declaring Models

```python
from ErisPulse.Core.Bases import Model, Field

class User(Model):
    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)
    age: int = Field(default=0, ge=0, le=150)
    role: str = Field(default="user", choices=["user", "admin"])
    tags: list = Field(default_factory=list)          # JSON column, automatically serialized on read/write
    bio: str = Field(default="", description={"i18n": "user.bio", "default": "Bio"})
```

- The table name defaults to the snake_case form of the class name (`UserProfile → user_profile`); override it with `__tablename__ = "xxx"`
- The `Field` constraint vocabulary is identical to that of declarative config classes (`choices` / `ge` / `le` / `max_length`; `description` likewise supports i18n dictionaries); the validator engine shares the same origin as config validation

## Field Parameters

| Parameter | Description |
|------|------|
| `default` | Default value (when not provided and not autoincrement → required NOT NULL) |
| `default_factory` | Factory for mutable default values (e.g., `list`) |
| `primary_key` | Primary key (multiple ones form a composite primary key, consolidated into a table-level `PRIMARY KEY (a, b)`) |
| `autoincrement` | Auto-increment primary key (implies a primary key; automatically backfilled after `create`; dedicated to single-column primary keys, mutually exclusive with composite primary keys) |
| `max_length` | Maximum string length (generates `VARCHAR(n)`, validated on write) |
| `nullable` | Whether NULL is allowed (default False) |
| `index` | Creates a regular index |
| `unique` | Unique constraint |
| `choices` / `ge` / `le` | Enumeration / numeric range (validated on write) |
| `description` | Description (i18n dictionary, same format as config classes) |
| `column_type` | Overrides the SQL column type definition |
| `foreign_key` | Column-level foreign key constraint (`"table.column"`, generates `REFERENCES`) |
| `on_delete` | Foreign key delete action: `CASCADE` / `SET NULL` / `RESTRICT` / `NO ACTION` / `SET DEFAULT` |
| `auto_now_add` | Automatically writes the current timestamp (float epoch seconds) on insert |
| `auto_now` | Automatically written on both insert and instance `save()` updates (not triggered by the `QuerySet.update` bulk path) |

## Composite Primary Keys and Unique-Together Constraints

Multiple `primary_key=True` fields form a composite primary key; `get` / `save` / `delete` locate rows by all primary key columns;
`__unique_together__` declares unique-together groups (multiple groups allowed):

```python
class Membership(Model):
    __tablename__ = "memberships"
    __unique_together__ = (("user_id", "group_id"),)

    user_id: int = Field(primary_key=True)
    group_id: int = Field(primary_key=True)
    role: str = Field(default="member")

m = await Membership.get(user_id=1, group_id=2)
```

- `autoincrement` is mutually exclusive with composite primary keys; having both raises an error right at model definition
- `__unique_together__` is implemented as unique indexes (index names prefixed with `uq_`): generated together with newly created tables, and **for existing tables, running `create_table()` adds them automatically**—no rebuild needed
- Composite primary key models do not yet support relationship mapping (has-many / belongs-to); accessing relationships on their instances raises a clear error

## Table Creation & CRUD

```python
await User.create_table()                      # Idempotent (IF NOT EXISTS)

user = await User.create(name="Alice", age=20) # Insert (auto-fill auto-increment primary key)
got = await User.get(id=user.id)               # Get first record by equality

users = await User.where(User.age > 18).order_by("-age").limit(10).all()
first = await User.where(User.name == "Alice").first()
total = await User.count(User.age > 18)

user.age = 21
await user.save()                              # Update by primary key (with constraint validation); falls back to insert if primary key is missing (auto-increment primary key is also auto-filled into the instance)
await user.save(update_fields=["age"])         # Partial column update (whitelist, other columns are not written)
await user.delete()                            # Delete by primary key

user, created = await User.get_or_create({"age": 20}, name="Alice")      # Return if found; create if not found
user, created = await User.update_or_create({"age": 21}, name="Alice")   # Update and save defaults if found; create if not found

await User.update_all(User.age > 18, role="adult")  # Batch update
await User.delete_all(User.age > 100)               # Batch delete
```

> [!NOTE]
> In concurrent scenarios, two coroutines may both reach the creation branch in `get_or_create` / `update_or_create`—the unique constraints (primary key / `unique` / `__unique_together__`) will cause the later one to receive a `StorageOperationError`; when idempotent semantics are required, catch the error and query again.

Query expressions support `> >= < <= == !=`, and can be combined using `&` (AND) / `|` (OR); for IN conditions, use `where_in`:

```python
await User.where(User.age > 18).all()
await User.where_in("name", ["Alice", "Bob"]).all()                       # IN condition (type-checking friendly)
await User.where((User.age > 18) & User.name.in_(["Alice", "Bob"])).all() # IN condition combined with other conditions (in_ is a runtime capability)
```

> [!TIP]
> **Type-checking friendly**: When fields are declared with value type annotations (e.g., `age: int = Field(...)`), field access comparisons (e.g., `User.age > 18`) are seen as `bool` by mypy / pyright / ty, but at runtime they produce a condition object—condition entry points (`where` / `count` / `delete_all` / `update_all`) are already compatible with this form, so no `ignore` comments are needed at the call site; truly boolean values (which cannot be compiled into SQL) are explicitly rejected at runtime. The query return values are statically typed: the results of `first()` / `all()` / `get()` / `create()` are model instances, and field access has full type hints.
>
> Condition objects cannot be used as truth values (e.g., `if User.age > 18:` will raise an error); use `&` / `|` for multi-condition combinations instead of `and` / `or`. The return type of condition-building helper functions should be annotated as `Condition | bool`.

## Transactions

ORM reads and writes share the same transaction routing as the framework's storage layer: when inside an ambient `storage.atransaction()` transaction, `create` / `save` / `delete` and queries automatically reuse the transaction connection and are committed or rolled back together with the transaction, never committing independently.

```python
async with storage.atransaction():
    await User.create(name="Alice")
    ...  # if an exception is raised inside the block, the INSERT above is rolled back as well
```

## Relationship with Declarative Config Classes

Model declarations and `ConfigClass` (`@dataclass + field(metadata=...)`) **share the same underlying machinery**—the constraint vocabulary, the validator engine (`validate_field_constraints`), and the type category registry (`python_type_category`); but the class foundations are deliberately separate: config fields are plain values (TOML round-trip, hot-reloaded on load), while model fields are column descriptors (class access = query expressions, one instance per row). One declaration syntax, two foundations each serving its own purpose.

### When to Use Which Declaration

| Dimension | Config class `field(metadata=...)` | Model field `Field()` |
|------|------------------------------|---------------------|
| Applicable scenarios | Module behavior parameters (few, human-readable, hot-reloadable) | Business data records (many rows, programmatic read/write, queryable) |
| Storage form | `config.toml` (comments preserved, TOML round-trip) | Database tables (automatic table creation, SQL dialects) |
| Value form | Plain values (read directly as `dataclass` attributes) | Descriptors (class access = column expression, instance access = row value) |
| Constraint declaration | `metadata={"choices": ..., "min": ..., "max": ...}` | `Field(choices=..., ge=..., le=..., max_length=...)` |
| Shared foundation | Validator engine + constraint vocabulary + type category registry (the same set) | Same as left |

Rule of thumb: **use config classes for "how a module behaves"; use models for "what data users produce"**.

## Boundaries and Precautions

- The backend is determined by the global storage configuration; models can override this with a custom SQL storage backend instance (`SQLStorageBase`) via the `__storage__` class attribute (for testing injection).
- `list` / `dict` fields (including parameterized generics such as `list[int]` and `dict[str, int]`) are stored as JSON text columns by container type, with automatic serialization on read and write.
- Constraint validation is automatically executed before writing (`create` / `save`); failure throws a `ValueError` with localized message.
- Automatic migration is delivered for **new column** scenarios (see below); column type changes and column removal require manual handling.
- Behavior on storage connection failure is consistent with the storage layer: the framework does not crash, and automatic reconnection occurs after a cooldown.

## Automatic Migration (Phase Two)

When the table already exists, `create_table()` automatically compares the existing columns against the model fields: **newly added fields** are automatically applied via `ALTER TABLE ADD COLUMN` (migrated columns drop the `NOT NULL` constraint; existing rows are backfilled with NULL), and new fields declared with `index=True` get their indexes created at the same time. No need to write migration scripts by hand.

```python
# Model evolution after v1 ships: adding the email / bio fields
class User(Model):
    __tablename__ = "orm_users"

    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)
    age: int = Field(default=0)
    email: str = Field(default="")     # New: ADD COLUMN runs automatically on the next create_table()
    bio: str = Field(default="")

await User.create_table()              # idempotent: only migrates newly added columns
```

**Boundaries**: only adding columns is supported; primary key changes, column type changes, and column drops require manual handling (to avoid destructive ALTER mistakes).

## Foreign Keys (Foundation for Relationship Mapping)

`foreign_key="table.column"` declares a column-level foreign key constraint, and the DDL generates a `REFERENCES` clause; `on_delete` declares the delete action (e.g., `"CASCADE"` to cascade-delete referencing rows):

```python
class Post(Model):
    __tablename__ = "posts"

    id: int = Field(primary_key=True, autoincrement=True)
    author: int = Field(foreign_key="orm_users.id", on_delete="CASCADE")

    content: str = Field(max_length=255)
```

## Relationship Mapping (relationship)

Declare `relationship()` as class attributes in the model class body; **the direction is determined automatically by which table the foreign key column is declared in**:

```python
from ErisPulse.Core.Bases import Model, Field, relationship

class User(Model):
    __tablename__ = "orm_users"

    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)

    posts = relationship("Post", foreign_key="author")   # foreign key in the other table → has-many

class Post(Model):
    __tablename__ = "posts"

    id: int = Field(primary_key=True, autoincrement=True)
    author: int = Field(foreign_key="orm_users.id")
    content: str = Field(max_length=255)

    writer = relationship("User", foreign_key="author")  # foreign key in this table → belongs-to
```

**has-many**: the instance attribute returns a queryset with all `QuerySet` chaining capabilities available, and `create` automatically backfills this table's primary key into the other table's foreign key column:

```python
alice = await User.get(name="Alice")

posts = await alice.posts.all()                          # all posts by this user
latest = await alice.posts.order_by("-id").first()
total = await alice.posts.count()
hot = await alice.posts.where(Post.content != "").all()  # appending conditions on the other table's fields
await alice.posts.delete()                               # deletes only this user's posts

new_post = await alice.posts.create(content="hi")        # author automatically = alice.id
```

**belongs-to**: directly `await` to obtain the other side's instance (returns `None` when there is no match or the foreign key is NULL):

```python
post = await Post.get(id=1)
writer = await post.writer          # a User instance or None
await writer.posts.count()          # works in both directions
```

**Key points**:

- `related` accepts a class-name string (resolved lazily via the model class-name registry, regardless of definition order on either side) or the model class directly
- Relationship queries and the related model each use their own storage backend (cross-backend JOIN is not supported—a relationship query is two independent SQL statements)
- Relationship queries are not cached; every access performs a live query. For arbitrary custom queries, you can still use `User.where(...)`



=====
发布与工具
=====


### 发布模块到模块商店

# Publishing and Module Store Guide

> [!TIP]
> **When to read this**: When publishing your work to PyPI / the Module Store. Skip if not needed, as it does not affect the use of other features.

Publish your developed module or adapter to the ErisPulse Module Store, allowing other users to easily discover and install it.

## Overview of the Module Store

The ErisPulse Module Store is a centralized module registry. Users can browse, search, and install community-contributed modules and adapters via the CLI tool.

### Browsing and Discovery

```bash
# List all available packages remotely
epsdk list-remote

# View only modules
epsdk list-remote -t modules

# View only adapters
epsdk list-remote -t adapters

# Force refresh the remote package list
epsdk list-remote -r
```

You can also visit the [ErisPulse official website](https://www.erisdev.com/#market) or the "Module List" section of [ErisPulse Workbench](https://workbench.erisdev.com/) to browse the module store online. For all features related to account management, module management, and hosting domains, see [ErisPulse Workbench](../ecosystem/workbench.md).

### Supported Submission Types

| Type | Description | Entry-point Group |
|------|-------------|-------------------|
| Module | Extends bot functionality, implements business logic | `erispulse.module` |
| Adapter | Connects to new message platforms | `erispulse.adapter` |

## Quick Publishing

The entire process requires only three steps: configure the project → publish to PyPI → submit to the module store.

### 1. Configure pyproject.toml

Ensure the project directory contains `pyproject.toml` and `README.md`, and configure entry-points according to the type:

#### Module

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "Module function description"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### Adapter

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "Adapter function description"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **Note**: Package names are recommended to start with `ErisPulse-` for easy identification by users. The key name of the entry-point (e.g., `"MyModule"`) will be the access name of the module in the SDK.

### 2. Publish to PyPI

```bash
# Build + Publish (requires a PyPI account)
pip install build twine
python -m build
python -m twine upload dist/*
```

After successful publication, verify installation:

```bash
pip install ErisPulse-MyModule
```

### 3. Submit to the Module Store (ErisPulse Workbench)

Module inclusion and authentication are unified and managed by **ErisPulse Workbench**: **[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**. After submission, a `repository_dispatch` event is triggered to the module index repository, and the workflow completes within minutes, adding it to the store. For login, tokens, ownership claims, and hosting domains in Workbench, see [ErisPulse Workbench](../ecosystem/workbench.md).

#### Method 1: Web Submission (Recommended for First Use)

1. Open Workbench and log in with a **GitHub / Codeberg** account (for legacy modules, you can claim ownership on the module details page).
2. Click "Submit New Module" on the left → fill in the form: name / type (module · adapter) / PyPI package name / description (≥10 characters) / author / repository address (github.com or codeberg.org) / category (1 Tool · 2 Entertainment · 3 Management · 4 Notification · 5 AI · 6 Platform · 7 Analysis) / tags / minimum SDK version.
3. Submitting will take effect immediately and mark it as "Unverified" (indicating it has not been officially reviewed; users will receive a risk prompt requiring confirmation upon installation); after passing "Certification Review," it will be marked as "Verified."

#### Method 2: API Submission (CLI / CI scenarios)

**① Generate Access Token**: In Workbench, go to "Open Interface → Access Tokens" → fill in the name → "Generate Token." The format is `epat_` + 40 hexadecimal digits, **displayed only once** upon generation; accounts with two-step verification can check "No TOTP Code" to disable TOTP requests for sensitive interfaces.

**② Request Convention**:

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

The request body must be **UTF-8 encoded JSON**. Windows terminals default to GBK, and Chinese characters will be written as non-UTF-8 bytes, which the server will reject (error `415 ENCODING_INVALID` will be reported with the problematic field) — first execute `chcp 65001`, or save the request body as a UTF-8 file and submit using `curl --data-binary @body.json`.

**③ Submit Module**:

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "Module description, at least 10 characters",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["Tool"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ Query and Manage**: Use `GET /api/modules/ops?name=MyModule&type=module` to check submission and review status; use `POST /api/modules/manage` to edit, promote, or delete; use `POST /api/modules/batch` for batch operations. The full endpoint list is available in the built-in "Usage Documentation" in Workbench (tokens / ownership claims / module management / FAQ).

### 4. Manage Published Modules

Log in to Workbench "Module List" → your module details page, where you can edit description, repository, tags, etc. (version numbers are automatically synced from PyPI), delete modules, or initiate ownership claims; on the API side, use the `manage` / `batch` endpoints.

> Newly submitted modules may take a few minutes to appear in the list.

## Update Published Modules

1. Update the `version` in `pyproject.toml`
2. Rebuild and upload: `python -m build && python -m twine upload dist/*`
3. The module store will automatically sync the latest version from PyPI

Users can upgrade using `epsdk upgrade MyModule`.

## Pre-Publish Checklist

Before pushing to PyPI, please confirm the following items one by one:

### Code Quality

- [ ] All public APIs have type annotations (function signatures and return values)
- [ ] All public methods have docstrings (`"""..."""` format, including `:param` / `:return` / `:raises`)
- [ ] Passed `ruff check` (no warnings)
- [ ] Test coverage ≥ 80%
- [ ] All `pytest` tests passed

### Compatibility

- [ ] `pyproject.toml` declares the minimum SDK version: `dependencies = ["ErisPulse>=x.y.z"]`
- [ ] The minimum SDK version at runtime is declared in `get_meta()`'s `ModuleMeta(min_sdk_version="x.y.z")` (for adapters, use class attribute `min_sdk_version`; for drivers, use package-level attribute; for CLI extensions, use class attribute of `Command` subclass) — if the user's environment SDK is too low, the framework will report an error during loading and skip it, rather than causing hard-to-locate runtime exceptions
- [ ] Tested on Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15
- [ ] Tested on target operating systems (Windows / Linux / macOS, as applicable)
- [ ] No circular import dependencies

### Configuration

- [ ] If using declarative configuration (`ConfigClass` + `BaseConfig` / `BotAccountConfig`), configuration fields have `description` (recommended in i18n format) and `ui` metadata
- [ ] If i18n translation keys are registered, all 5 languages are covered (zh-CN / zh-TW / en / ja / ru)
- [ ] Sensitive fields are marked with `secret=True`

### Documentation

- [ ] `README.md` has installation instructions and basic usage examples
- [ ] `README.md` explains the configuration method (configuration file example + environment variables)
- [ ] `CHANGELOG.md` records all changes
- [ ] Adapter updates include platform feature documentation (supported Send types, event types, etc.)

### Publishing

- [ ] `pyproject.toml` version number has been updated
- [ ] Build passed: `python -m build`
- [ ] Pushed to PyPI: `python -m twine upload dist/*`
- [ ] Installation verified: `pip install ErisPulse-xxx && epsdk run`

## Development Mode Testing

Before formal release, you can test locally using editable mode:

```bash
epsdk install -e /path/to/MyModule
# or
pip install -e /path/to/MyModule
```

## Frequently Asked Questions

### Does the package name have to start with `ErisPulse-`?

Not mandatory, but strongly recommended. This helps users identify packages in the ErisPulse ecosystem on PyPI.

### Can one package register multiple modules?

Yes. Multiple key-value pairs can be configured in `entry-points`:

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### How long does the review take?

Typically within 1-3 working days. You can check the verification status in the module store "My Modules" section.

## Distributing Applications via Docker Images

If your application is not suitable for publishing to PyPI (e.g., it includes private dependencies or requires a pre-configured environment), you can distribute it via a **GitHub Container Registry (GHCR)** Docker image, allowing other users to `docker pull` and launch it with one click.

### Applicable Scenarios

- You have a **complete robot application** (module + configuration + entry script) and want to distribute it with one click
- Your module/adapter depends on **private packages** or has a special installation process unsuitable for PyPI
- You want to provide an **out-of-the-box deployment solution** to lower the user's usage threshold

### 1. Create Dockerfile

Based on the ErisPulse official image, just add your module:

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="Module description" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

If your module requires additional system dependencies (e.g., SSH client), add them after `RUN uv pip install`:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` already includes ErisPulse, ErisPulse-Dashboard, Python runtime, and uv, so there is no need to install them again.

### 2. Create GitHub Actions Workflow

In `.github/workflows/docker-publish.yml`, create:

```yaml
name: Publish Docker Image

on:
  workflow_dispatch:
  push:
    branches:
      - main
    tags:
      - "v*"

permissions:
  contents: read
  packages: write

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository_owner }}/my-bot

jobs:
  docker-publish:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Set up QEMU (multi-architecture support)
        uses: docker/setup-qemu-action@v3

      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3

      - name: Login to GitHub Container Registry
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Extract Docker metadata
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: Build and push Docker image
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64,linux/arm64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

> `GITHUB_TOKEN` is automatically provided by GitHub Actions, no need to create a secret manually.

### 3. Trigger Build

Push code or tag to trigger automatic build:

```bash
# Push to main branch to trigger
git push origin main

# Or tag to trigger
git tag v1.0.0
git push origin v1.0.0
```

You can also trigger manually on the GitHub repository's **Actions** page.

### 4. Set Image as Public

GHCR images are private by default. You need to set them to Public in GitHub so other users can pull without logging in:

1. Go to the repository → **Packages** → click the corresponding Package
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. User Usage

After the build is complete, users can start with `docker run` in one line:

```bash
docker run -d \
  --name my-bot \
  -p 8000:8000 \
  -v $(pwd)/config:/app/config \
  -e TZ=Asia/Shanghai \
  -e ERISPULSE_DASHBOARD_TOKEN=your-token \
  --restart unless-stopped \
  ghcr.io/<your-username>/my-bot:latest
```

Or use `docker-compose.yml`:

```yaml
services:
  my-bot:
    image: ghcr.io/<your-username>/my-bot:latest
    container_name: my-bot
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
    environment:
      - TZ=Asia/Shanghai
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    restart: unless-stopped
```

### Publish Simultaneously to Docker Hub

Extend the workflow, add Docker Hub login before the login step, and add Docker Hub address to `images`:

```yaml
      - name: Login to Docker Hub
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Extract Docker metadata
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> You need to add `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` in the repository **Settings → Secrets**.

### Docker Image vs PyPI Publishing

| Feature | Docker Image (GHCR) | PyPI Publishing |
|-------|---------------------|-----------------|
| Distribution Method | `docker pull` to run instantly | `pip install` + manual configuration |
| Suitable Scope | Complete applications/solutions | Single modules/adapters |
| Private Dependencies | Natively supported | Requires private PyPI source |
| Module Store | Not applicable | Can be submitted to the module store |
| Multi-architecture | Supports amd64/arm64 | Architecture-agnostic |

The two methods are not mutually exclusive—you can publish your module to the module store via PyPI while also providing an out-of-the-box Docker image via GHCR.



### 模块测试（ErisPulse-Testing）

# Module Testing (ErisPulse-Testing)

> [!TIP]
> **When to read this**: When writing automated tests for your own modules. If not needed, feel free to skip — this won't affect the use of any other features.

[ErisPulse-Testing](https://github.com/ErisPulse/ErisPulse-Testing) is the official testing toolkit:
providing `TestBot`, test event factories, outbound message capture, and assertion interfaces, making module testing as easy as writing ordinary pytest tests.

```bash
pip install ErisPulse-Testing
```

> A development-time tool with a one-way dependency on the framework and zero runtime intervention. For smoke tests that actually connect to adapter platforms, use `tests/devs/test_adapter.py` from the framework repository.

## Quick Start

```python
import pytest
from ErisPulse.Core.Event.command import command
from ErisPulse_Testing import TestBot, create_command_event

async def test_daily(make_testbot):
    async with make_testbot(prefix="/") as bot:
        @command("daily", cooldown="1d", cooldown_reply="Already checked in today")
        async def daily(event):
            await event.reply("Check-in successful!")

        await bot.dispatch(create_command_event("daily", user_id="123"))
        assert bot.last_reply.text == "Check-in successful!"

        await bot.dispatch(create_command_event("daily", user_id="123"))
        bot.assert_reply_contains("Already checked in today")   # Second attempt hits the cooldown
```

`TestBot` is recommended to be used with `async with`: on startup it registers the MockAdapter (capturing all outbound messages), disables event deduplication, and applies config overrides; on exit it automatically cleans up the framework's global state, so test cases do not pollute one another.

Accompanying pytest fixtures (automatically available after installation):

- `testbot`: function-scoped standard TestBot (platform=`test`, prefix `/`)
- `make_testbot(**kwargs)`: factory with customizable parameters (`prefix` / `config` / `platform` / `bot_id` ...)

It is recommended to set `asyncio_mode = "auto"` (`[tool.pytest.ini_options]`) in your test project's configuration, or add `@pytest.mark.asyncio` to your test cases.

## Event Factories

| Function | Description |
|------|------|
| `create_message_event(text, user_id=..., group_id=None, ...)` | Message event; an empty `group_id` means a private chat |
| `create_command_event("roll 3", prefix="/")` | Command message (prefix added automatically; not duplicated if already present) |
| `create_notice_event(type, ...)` | Notice event (e.g., `friend_add`) |
| `create_request_event(type, ...)` | Request event (e.g., friend request) |
| `create_meta_event("connect", ...)` | Meta event (connect brings the Bot online) |

All events use a unique uuid `id`, naturally bypassing the framework's event deduplication.

Note: Synthetic events **do not contain the platform's raw payloads** (`event.get_raw()` returns an empty dict). To determine scenarios such as group chat / private chat, use accessors like `event.is_group_message()` / `event.get_detail_type()` / `event.get_group_id()`, instead of reading raw data.

## TestBot API

### Dispatch

```python
trace = await bot.dispatch(event)          # Dispatch and wait for handlers to settle; returns the decision chain
await bot.dispatch(event, drain=False)     # First message of an interaction: don't wait (wait_reply handlers stay resident)
await bot.send_message("Hello")            # Shortcut for message dispatch
await bot.reply_as("18", user_id="u1")     # Simulate a user reply to wait_reply (automatically waits for the waiter to be ready)
```

`dispatch()` gathers all in-flight handler Tasks after emit; by the time it returns, processing is complete — **no need for sleep in tests**.

### Outbound Assertions

```python
bot.replies                # All outbound messages (list of SentMessage)
bot.last_reply.text        # Text of the most recent reply
bot.replies_to("123")      # Filter by target
bot.clear_replies()        # Isolate assertions between phases
bot.assert_replied()                       # Outbound messages exist
bot.assert_replied(contains="check-in", to="123")
bot.assert_not_replied()                   # No outbound messages at all
bot.assert_reply_contains("Check-in successful")       # An outbound message containing the specified text exists
await bot.wait_for_reply(timeout=2)        # Wait for an asynchronous reply to appear
```

`SentMessage` fields: `text` (the first text segment), `segments` (full message segments), `target_type` / `target_id` / `bot_id` (sending context), `has_modifier("at")`, and more.

### Module Loading

```python
await bot.load_module("MyModule")   # Registered module name (requires the framework's sdk.init() to complete entry-point discovery)
await bot.load_module(MyModule)     # Or a BaseModule subclass (automatic register + load, recommended)
await bot.unload_module("MyModule")
```

Commands / event handlers registered inside `on_load` belong to the module and are automatically cleaned up on unload, so you can directly assert that "commands stop working after unloading".
Note: The string form **does not perform entry-point scanning** (TestBot does not initialize the framework's discovery process); to test modules that are soft dependencies, pass the class object directly (or call `module.register` yourself and then pass the name).

### Dependency Replacement (requires EP>=2.9.0-dev)

```python
with bot.patch_dependency(get_session, fake_session) as mock:
    await bot.dispatch(create_command_event("query"))
    assert mock.called
```

What is replaced is the function referenced by the `Depends(get_session)` declaration in the command registry; upon exiting the with block, everything is automatically restored.

### Config Overrides

```python
bot = TestBot(prefix="//", config={
    "ErisPulse.event.command.case_sensitive": False,
    "MyModule.api_key": "test-key",     # Module config (readable via self.cfg)
})
```

Injected through the config memory layer; command prefixes and the like take effect immediately via hot reload. Two caveats:

1. **Persistence to disk**: Overrides will be written to `config/config.toml` under the cwd according to the framework's deferred disk-write policy (about 5 seconds by default) — please add `config/` to `.gitignore` in the repository of the project under test;
2. **Conflict with module runtime write-backs (known limitation)**: When a module under test writes back entire config sections (`self.cfg = ...`, e.g., subscription lists) alongside the dotted overrides here, there is a read/write consistency issue in ConfigManager — a module reading an entire section may not see the overridden values, and overrides may be overwritten by whole-section write-backs when persisted (fixed in ErisPulse 2.9.0-dev.2; 2.8.x is still affected). For test cases involving "runtime config write-backs" on 2.8.x, it is recommended to reset the relevant config sections in a fixture using whole-section write-backs.

## Dispatch Decision Chain (troubleshooting "why didn't the command trigger"; requires EP>=2.9.0-dev)

`dispatch()` returns a `DispatchTrace` — the causal chain of every decision point traversed during this dispatch:

```python
trace = await bot.dispatch(create_command_event("dailyx", user_id="123"))

trace.verdict        # executed / rejected / dropped / failed / no_match / passed
trace.explain()      # Line-by-line causal explanation (in the current language)
trace.command        # Name of the matched command (None if not matched)
trace.steps("cooldown")  # Filter decision records by phase

trace.assert_executed("daily")  # Assert execution (attaches the full causal chain on failure)
trace.assert_rejected()         # Assert rejection by a permission-related verdict
trace.assert_dropped()          # Assert silent dropping (cooldown, etc.)
trace.assert_no_match()         # Assert no command was matched
```

Verdict coverage: command text validation, command matching (with spelling suggestions when unmatched), scopes, user ACLs, owner checks, permission functions, silent cooldown drops, argument parsing, execution results, and middleware vetoes.

In production environments, you can likewise use the framework's built-in `ErisPulse.Core.Event.trace` (`start_dispatch_trace()` / `format_dispatch_trace()`) to collect and render decision chains.



### CLI 命令参考

# CLI Command Reference

> [!TIP]
> **When to read this**: Consult this page when you forget the arguments of an `epsdk` command, want to put component management into scripts, or need to control run / stop / restart behavior. If you only use `init` / `install` / `run` day to day, remembering one rule is enough: `epsdk <command> --help` always shows the argument descriptions — no need to read this entire page.

`epsdk` is the command-line tool of ErisPulse: initialize projects, install / upgrade modules and adapters, configure components interactively, run and stop the bot, and diagnose the environment — all under this single command.

> **Tip**: The main help of `epsdk` (without a command) is grouped by category: **Project** (init / create / run), **Component Management** (install / uninstall / upgrade / list / list-remote / types), **Configuration & Diagnostics** (config / doctor / i18n), **Other** (self-update / version).

---

## Package Management Commands

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `install` | `i`, `add` | `[package]... [--upgrade/-U] [--pre] [-e PATH] [--user] [--no-deps] [-t DIR] [--index-url URL] [--extra-index-url URL] [--no-cache-dir] [-r FILE] [-c FILE] [--force-reinstall] [--ignore-installed] [--compile/--no-compile] [--prefix DIR] [--src DIR] [--config-settings SETTINGS] [--no-binary FORMAT] [--only-binary FORMAT] [--prefer-binary] [--build-isolation/--no-build-isolation] [--upgrade-strategy {eager,only-if-needed,to-satisfy-only}] [--break-system-packages] [--no-uv]` | Install modules/adapters |
| `uninstall` | `rm`, `remove` | `<package>... [--no-uv]` | Uninstall modules/adapters |
| `upgrade` | `up` | `[package]... [--force/-f] [--pre] [--no-uv]` | Upgrade specified modules or all |
| `self-update` | `su`, `update` | `[version] [--pre] [--force/-f] [--no-uv]` | Update the SDK itself |

## Diagnostic Commands

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `doctor` | `diag` | `[--verbose] [--fix]` | Diagnose the environment and output a health report; `--fix` attempts automatic repairs |

### install

Install ErisPulse module or adapter packages. If no package name is specified, an interactive installation interface is launched.

**Aliases:** `i`, `add`

> **uv project integration** (2.11.1+): Inside a uv-managed project (where `uv.lock` or `[tool.uv]` exists),
> `install` / `upgrade` / `uninstall` automatically switch to `uv add` / `uv remove` — dependencies are written
> to both `pyproject.toml` and `uv.lock`, so `uv sync` no longer wipes out components installed by epsdk; on failure it
> automatically falls back to the uv pip / pip channel. Arguments not supported by uv, such as `--user`, go directly through pip. Target environment resolution order:
> `ERISPULSE_PYTHON` → `UV_PROJECT_ENVIRONMENT` → project `.venv` → `UV_PYTHON` →
> `VIRTUAL_ENV` → current interpreter (`epsdk doctor` shows the full decision chain).

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `[package]...` | | Package names to install; multiple allowed |
| `--upgrade` | `-U` | Upgrade to the latest version during installation |
| `--pre` | | Allow installing pre-release versions |
| `--editable` | `-e` | Install in editable mode (requires a path) |
| `--user` | | Install to the user site-packages directory |
| `--no-deps` | | Do not install dependencies |
| `--target` | `-t` | Install to the specified directory |
| `--index-url` | | Specify the PyPI mirror URL |
| `--extra-index-url` | | Additional PyPI mirror URLs (can be specified multiple times) |
| `--no-cache-dir` | | Disable the cache |
| `--requirement` | `-r` | Install from a requirements file |
| `--constraint` | `-c` | Install from a constraints file |
| `--force-reinstall` | | Force reinstall |
| `--ignore-installed` | | Ignore installed packages |
| `--compile` | | Compile .pyc files after installation |
| `--no-compile` | | Do not compile .pyc files after installation |
| `--prefix` | | Install to the specified prefix directory |
| `--src` | | Source directory used for editable installs |
| `--config-settings` | | Configuration passed to the build backend (can be specified multiple times) |
| `--no-binary` | | Restrict to not use binary packages (format such as `:all:`) |
| `--only-binary` | | Restrict to binary packages only (format such as `:all:`) |
| `--prefer-binary` | | Prefer binary packages |
| `--build-isolation` | | Enable build isolation |
| `--no-build-isolation` | | Disable build isolation |
| `--upgrade-strategy` | | Upgrade strategy: `eager`, `only-if-needed`, `to-satisfy-only` |
| `--break-system-packages` | | Allow modifying Python packages managed by the system package manager |
| `--no-uv` | | Use pip instead of uv |

**Examples:**

```bash
# Install a single module
epsdk install Weather

# Install multiple modules
epsdk install Yunhu Weather

# Install and upgrade from a mirror source
epsdk install Weather -U --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# Install in editable mode (development mode)
epsdk install -e ./my-adapter
```

### uninstall

Uninstall installed ErisPulse module or adapter packages. If no package name is specified, an interactive uninstallation interface is launched.

**Aliases:** `rm`, `remove`

**Arguments:**

| Argument | Description |
|------|------|
| `<package>...` | Package names to uninstall; multiple allowed |
| `--no-uv` | Use pip instead of uv |

**Examples:**

```bash
# Uninstall a single module
epsdk uninstall Weather

# Uninstall multiple modules
epsdk uninstall Yunhu Weather
```

### upgrade

Upgrade installed ErisPulse components. If no package name is specified, upgrade all interactively.

**Aliases:** `up`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `[package]...` | | Package names to upgrade; multiple allowed |
| `--force` | `-f` | Force upgrade, skip confirmation |
| `--pre` | | Allow upgrading to pre-release versions |
| `--no-uv` | | Use pip instead of uv |

**Examples:**

```bash
# Upgrade all packages
epsdk upgrade

# Upgrade specified packages
epsdk upgrade Weather

# Force upgrade (skip confirmation)
epsdk upgrade -f
```

### self-update

Update the ErisPulse SDK itself to the latest version.

**Aliases:** `su`, `update`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `[version]` | | Specify the target version to update to |
| `--pre` | | Allow updating to pre-release versions |
| `--force` | `-f` | Force update, skip confirmation |
| `--no-uv` | | Use pip instead of uv |

**Examples:**

```bash
# Update to the latest stable version
epsdk self-update

# Update to a specified version
epsdk self-update 1.2.3

# Allow pre-release versions
epsdk self-update --pre

# Force update
epsdk self-update -f
```

> [!NOTE]
> When installed via `uv tool install ErisPulse`, this command automatically switches to `uv tool upgrade ErisPulse` (or `uv tool install ErisPulse==<version> --force` when a version is specified), because upgrading the tool environment directly with pip would be wiped out by uv's manifest restoration.
> On Windows, updates run in a new console window: the current CLI must exit first to release the file locks on the tool environment; once the window reports completion, simply reopen the terminal.

---

## Information Query Commands

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `list` | `l`, `ls` | `[--type/-t {modules,adapters,all}] [--outdated/-o]` | List installed components |
| `list-remote` | `lsr` | `[--type/-t {modules,adapters,all}] [--refresh/-r]` | List remotely available components |
| `version` | `ver` | | Show SDK and Python version information (equivalent to `-V`) |

### list

List installed ErisPulse modules and adapters.

**Aliases:** `l`, `ls`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `--type` | `-t` | Specify type: `modules`, `adapters`, `all` (default) |
| `--outdated` | `-o` | Show only upgradable packages |

**Examples:**

```bash
# List all installed components
epsdk list

# List modules only
epsdk list -t modules

# List adapters only
epsdk list -t adapters

# Show only upgradable packages
epsdk list -o
```

### list-remote

List ErisPulse modules and adapters available in remote repositories.

**Aliases:** `lsr`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `--type` | `-t` | Specify type: `modules`, `adapters`, `all` (default) |
| `--refresh` | `-r` | Force a refresh of the remote package list cache |

**Examples:**

```bash
# List all remotely available components
epsdk list-remote

# List remote modules only
epsdk list-remote -t modules

# Force a cache refresh and then list
epsdk list-remote -r
```

---

## Configuration Commands

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `config` | `cfg`, `conf` | `[name] [--list/-l] [--json]` | Interactively configure declarative configuration items of adapters/modules |

### config

Interactively fill in the declarative configuration items of adapters/modules. The wizard is driven by the configuration classes (`ConfigClass` / `AccountConfigClass`) declared by the adapter/module, automatically generating and validating forms — no need to hand-write config.toml.

Adapters additionally support multi-account (bot account) management: add/edit/delete accounts, plus enable/disable toggles.

**Aliases:** `cfg`, `conf`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `[name]` | | Target name (adapter platform name or module name); leave empty for interactive selection |
| `--list` | `-l` | Only list the configuration status of all targets without entering the wizard |
| `--json` | | Output all targets and their configuration status as JSON (for CI / script consumption) without entering the wizard |

**Examples:**

```bash
# View the configuration status of all adapters/modules
epsdk config --list

# Output configuration status as JSON (for CI / script consumption)
epsdk config --json

# Interactively select a target to configure
epsdk config

# Configure the specified adapter directly
epsdk config yunhu

# Configure the specified module directly
epsdk config MyModule
```

**Notes:**

- Configuration status has four tiers: `Ready` (validation passed), `Incomplete` (required fields missing or validation failed), `Not Configured` (never generated), `No Configuration` (target declares no configuration class)
- Field values carry source annotations: existing configuration shows `(current: value)`, and when unconfigured the schema default is shown as `(default: value)`; pressing Enter keeps the value
- Secret-type fields (declared with `secret`) are not echoed during input; pressing Enter keeps the already-set value
- In interactive selection mode, after a single wizard finishes you return to the selection menu (with refreshed status), so you can configure multiple targets consecutively; leave empty to exit
- When global form validation fails and you give up on re-filling, the wizard aborts and writes no configuration (avoiding a half-finished state of "enabled but incompletely configured")
- After saving, changes are written to `config/config.toml` immediately, visible to both the Dashboard and the running SDK; for a running adapter to apply new account configuration, simply restart the process
- After `epsdk install` (interactive installation) and `epsdk init` successfully install an adapter, the wizard is automatically launched if configuration declarations are detected; when installing by specifying a package name directly on the command line, only a configuration hint is printed

---

## Run Control Commands

> [!TIP]
> `epsdk run` automatically detects and uses the `.venv` virtual environment in the project directory to run the bot
> (you can also explicitly specify the interpreter via the `ERISPULSE_PYTHON` environment variable). `epsdk install` /
> `uninstall` / `upgrade` / `list` likewise operate on the project virtual environment.

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `run` | `r` | `[script] [--reload] [--strict/--no-strict]` | Run the specified script or the SDK |
| `stop` | — | `[--force] [--pid PID]` | Stop a running instance (started by `epsdk run`) |
| `restart` | — | `[--force] [--pid PID]` | Restart a running instance (stops it, then restarts with the original arguments) |

### run

Run an ErisPulse project script or start the SDK directly. Hot-reload mode is supported.

**Aliases:** `r`

**Arguments:**

| Argument | Description |
|------|------|
| `[script]` | The script file to run; if not specified, the SDK runs |
| `--reload` | Enable hot-reload mode: monitor file changes and automatically trigger component-level code hot reloading (no full process restart needed); `.venv`/`.git` and similar directories are ignored by default (configurable via `ErisPulse.framework.watch_ignore_dirs`), while the plugin directory is handled precisely by the plugin hot-reload watcher |
| `--strict` / `--no-strict` | Temporarily enable / disable strict mode (effective for this run only, not written to configuration); defaults follow `ErisPulse.framework.strict_mode` |

**Examples:**

```bash
# Run the SDK directly
epsdk run

# Run the specified script file
epsdk run main.py

# Run in hot-reload mode (file changes automatically trigger code-level hot reloading)
epsdk run main.py --reload

# SDK hot-reload mode
epsdk run --reload

# Temporary strict mode: exit if the pre-start self-check fails; the framework strictness level is raised to at least 1 for this run
epsdk run main.py --strict

# Temporary lenient mode (strict_mode is enabled in configuration but you want to get running this time)
epsdk run main.py --no-strict
```

**Pre-start self-check:** before starting, `run` quickly checks the parseability of `config/config.toml` and the completeness of required configuration of installed components; strictness defaults to `ErisPulse.framework.strict_mode` (when non-zero, the process exits on check failure; when 0, it only warns and continues). A missing configuration file is treated as a normal first startup — a notice only, not a failure. `--strict` temporarily enables it: exit on pre-check failure, and the framework strictness level is raised to at least 1 for this run (non-compliant components are skipped, conveyed to the running process via the `ERISPULSE_FRAMEWORK_STRICT_MODE` environment variable, not written to the configuration file); `--no-strict` conversely temporarily lowers it to lenient. If the self-check itself errors, it is skipped automatically; no network probing is involved, so startup is never blocked.

> **The supervision structure of `--reload`** (since 2.11.1): `epsdk run --reload` runs as a "supervisor process + reload worker subprocess". Hot reloads triggered by saving `.py` files all complete inside the worker (mutually exclusive, serialized, storm-coalesced); module-side syntax errors are rejected by an overall pre-check and the old instance keeps serving. On `sdk.hard_restart()`, the worker exits with code 42, and after the supervisor displays the reason it automatically pulls up a brand-new worker — after upgrading the framework itself, new code takes effect immediately.

### stop

Stop a running ErisPulse instance (started by `epsdk run` and executed in the same project directory).
When `run` starts, it writes the supervisor PID, the current framework subprocess PID, and the original startup command into
`.erispulse/runtime.json`; `stop` locates the instance based on this.

**Stop sequence:** On POSIX, SIGINT is first sent to the supervisor process (the same graceful shutdown path as Ctrl+C —
the finally chain automatically terminates the framework subprocess), escalating to SIGTERM / SIGKILL stepwise on timeout; Windows has no
process signal semantics, so the framework subprocess is terminated first, then the supervisor process (to prevent the supervisor from misinterpreting the force kill as a crash and relaunching).

**Arguments:**

| Argument | Description |
|------|------|
| `--force` | Skip graceful stop and terminate forcibly |
| `--pid PID` | Directly specify the target process PID (overrides the runtime status file, for non-standard startup methods) |

**Examples:**

```bash
# Stop the running instance of the current project
epsdk stop

# Terminate forcibly
epsdk stop --force
```

### restart

Restart a running ErisPulse instance: after stopping per the `stop` semantics, restart with the
**original startup command** recorded in the status file (taking over the current terminal in the foreground; the new instance writes a new runtime status file).

**In-container instances (PID 1)**: when the instance recorded in the status file is the container's main process (`pid == 1`, e.g. the official
image's `CMD ["epsdk", "run"]`), terminate-and-relaunch is unavailable — PID 1 exiting means the container exits. In that case,
`SIGUSR1` is sent to the framework process instead, triggering an **in-process hot restart** (`sdk.restart()`):
code-level hot reloading of modules and adapters; adapters newly installed via `ep i` take effect immediately, and the container stays online. For a full process restart
(updating the framework itself, structural configuration changes), restart the container (`docker restart <container>`). See
[Deployment → In-Container Restart](deployment.md#in-container-restart-pid-1-instance).

**Arguments:** Same as `stop` (`--force` / `--pid PID`).

**Examples:**

```bash
# Graceful restart (make code effective after pip-upgrading adapters/modules; running modules can also use
# sdk.reload_module / sdk.adapter.reload for code-level hot reloading without restarting)
epsdk restart
```

> [!NOTE]
> Startup methods that bypass `epsdk run`, such as `python main.py`, do not write the runtime status file — manage such
> processes with system tools, or specify the PID with `epsdk stop --pid <PID>`.

---

## Project Management Commands

| Command | Alias | Parameters | Description |
|---------|--------|------------|-------------|
| `init` | — | `[path] [--project-name/-n <name>] [--path <dir>] [--adapter/-a <name>] [--quick/-q] [--force/-f] [--here] [--no-uv] [--no-venv]` | Initialize an ErisPulse project |
| `create` | — | `{module,adapter,cli,driver,pack} [--name/-n <name>] [--description/-d <desc>] [--author/-a <name>] [--email/-e <mail>] [--homepage <url>] [--output/-o <dir>] [--force/-f] [--local] [--driver-category <storage\|client\|server>]` | Create scaffolds for module/adapter/CLI extension/driver; `pack` converts local plugins into distributable projects |

### init

Initialize a new ErisPulse project. Supports interactive and quick modes, generates `pyproject.toml` (dependency manifest) since 2.8.4, optionally creates a project `.venv` virtual environment and installs the framework and adapters, and supports **specifying any directory**.

**Parameters:**

| Parameter | Short | Description |
|-----------|--------|-------------|
| `[path]` | | Target path (can include parent directory, e.g. `../apps/mybot`; pure name is equivalent to `--project-name`) |
| `--project-name` | `-n` | Project name |
| `--path` | | Project parent directory (combined with `-n` to specify creation location) |
| `--adapter` | `-a` | Pre-select adapters to install (can be passed multiple times or separated by commas); skips adapter inquiry and selection when provided |
| `--quick` | `-q` | Quick mode, skips interactive wizard (default creates `.venv` and installs dependencies) |
| `--force` | `-f` | Force overwrite existing configuration files |
| `--here` | | Initialize in current directory, without creating a subdirectory |
| `--no-uv` | | Use pip instead of uv |
| `--no-venv` | | Skip virtual environment creation and dependency installation |

**Examples:**

```bash
# Interactive initialization
epsdk init

# Quick initialization (creates my_bot/ in current directory, with pyproject.toml + .venv)
epsdk init -q -n my_bot

# Quick initialization with pre-installed adapters (no interaction, suitable for scripts / CI scenarios)
epsdk init -q -n my_bot --adapter yunhu,telegram

# Initialize in any specified directory (../apps/mybot)
epsdk init ../apps/mybot

# Combine parent directory and project name
epsdk init -n my_bot --path ../apps

# Force overwrite existing configuration
epsdk init -f

# Initialize in current directory
epsdk init --here -n my_bot

# Generate only project structure, skip virtual environment creation
epsdk init --no-venv -n my_bot
```

`init` output: `main.py`, `pyproject.toml` (dependency manifest), `config/config.toml` + `config.full.example`, `config/ssl/`, `logs/`, `.gitignore`, `README.md`; if virtual environment creation is selected, additionally generates `.venv` and installs `erispulse` and selected adapters into it.

> [!NOTE]
> `.gitignore` is a grouped template: Python bytecode and build artifacts, virtual environments and `.env`, tool caches, and editor/system files, and **excludes the `config/` and `logs/` runtime directories as a whole**—`config.toml` contains sensitive information such as adapter tokens, and is not recommended to be committed to the repository; share the configuration skeleton using `config.full.example`.

> [!WARNING]
> **Do not use `uv run epsdk run` to run the bot**. `uv run` creates a **one-time isolated environment** when executed in a directory without `pyproject.toml`—adapters installed via `epsdk install` in that environment will not be persistent. Please use `epsdk run` within the project directory (automatically uses the project's `.venv`), or activate the virtual environment first before running.

### create

Create scaffolds for ErisPulse modules, adapters, CLI extensions, or drivers; the `pack` subcommand converts local plugins (`plugins/` directory) into distributable standard projects. `driver` requires secondary selection of driver category: `storage` generates storage driver scaffolds, `client` / `server` are planned (not yet open, no project generation).

**Parameters:**

| Parameter | Short | Description |
|-----------|--------|-------------|
| `{module,adapter,cli,driver,pack}` | | Type to create: `module` / `adapter` / `cli` (CLI extension command) / `driver` (driver) / `pack` (plugin to project) |
| `--name` | `-n` | Project name (PascalCase) |
| `--description` | `-d` | Project description |
| `--author` | `-a` | Author name |
| `--email` | `-e` | Author email |
| `--homepage` | | Project homepage URL |
| `--output` | `-o` | Output directory (default: current directory) |
| `--force` | `-f` | Force overwrite existing directories |
| `--local` | | Create local plugin (available for `module` / `adapter`): generates `plugins/<name>/` package structure, no packaging required for installation |
| `--driver-category` | | Driver category (available for `driver`): `storage` (available) / `client` / `server` (planned); if omitted, interactive selection is used |

**Examples:**

```bash
# Interactive creation (guided selection of type and filling in information)
epsdk create

# Directly create Module project
epsdk create module -n MyModule

# Create local plugin (placed in project's plugins/ directory, automatically discovered at startup)
epsdk create module -n MyModule --local

# Create local adapter plugin (same as above, no packaging required for development)
epsdk create adapter -n MyAdapter --local

# Directly create Adapter project
epsdk create adapter -n MyAdapter

# Create CLI extension project (Command subclass + erispulse.cli.commands entry point + offline testing)
epsdk create cli -n MyCommand

# Create storage driver project (four components + register + erispulse.driver.storage entry point + offline testing)
epsdk create driver -n MyStorage --driver-category storage

# Convert local plugin to distributable project (interactive plugin selection → fill in metadata → generate standard project)
epsdk create pack

# Complete parameters
epsdk create module -n MyModule -d "Module description" -a "Author" -e "mail@example.com"

# Specify output directory
epsdk create module -n MyModule -o ./projects

# Force overwrite existing directory
epsdk create module -n MyModule -f
```

---

## Language Commands

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `i18n` | `language`, `lang` | `[lang] [--list/-l]` | View or switch the CLI display language |

### i18n

View the current CLI language, list supported languages, switch the display language. If no arguments are specified, an interactive selection interface is launched.

**Aliases:** `language`, `lang`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `[lang]` | | Language code to switch to (e.g. `zh-CN`, `en`, `ja`, `ru`) |
| `--list` | `-l` | List all supported languages |

**Examples:**

```bash
# Interactively select a language
epsdk i18n

# Switch to English
epsdk i18n en

# Switch to Japanese
epsdk i18n ja

# List all supported languages
epsdk i18n --list
```

---

## Type Stub Commands

| Command | Alias | Arguments | Description |
|------|------|------|------|
| `types` | `t`, `stub` | `[--output/-o <path>] [--force] [--adapters-only] [--modules-only]` | Generate type stub files to enable IDE completion |

### types

Scan installed ErisPulse modules and adapters and generate `.pyi` type stub files for them, so that you get accurate code completion and type-checking support in the IDE.

**Aliases:** `t`, `stub`

**Arguments:**

| Argument | Short | Description |
|------|--------|------|
| `--output` | `-o` | Output path (defaults to `ep-stubs/` in the current directory) |
| `--force` | | Force overwrite of existing stub files |
| `--adapters-only` | | Generate type stubs for adapters only |
| `--modules-only` | | Generate type stubs for modules only |

> **Note:** `--adapters-only` and `--modules-only` are mutually exclusive; when both are specified, the latter takes effect.

**Examples:**

```bash
# Generate type stubs for all installed modules and adapters
epsdk types

# Generate adapter stubs only
epsdk types --adapters-only

# Output to the specified directory
epsdk types -o ./typings

# Force overwrite of existing files
epsdk types --force
```

---

## Global Arguments

The following arguments apply to all commands:

| Argument | Short | Description |
|------|--------|------|
| `--help` | `-h` | Show help information |
| `--version` | `-V` | Show version information |
| `--verbose` | `-v` | Show verbose output (can be stacked as `-vv`/`-vvv`) |
| `--no-color` | | Disable colored output (suitable for CI / log collection) |
| `--no-banner` | | Skip the startup Banner (for scripted calls / CI; automatically silenced on non-interactive terminals and when `ERISPULSE_NO_BANNER=1`) |
| `--yes` | `-y` | Auto-confirm all interactive prompts (non-interactive run) |

---

## Environment Diagnostics

### doctor

> [!NOTE]
> This command requires ErisPulse **2.7.0+**.

Diagnose the current CLI runtime environment and output a health report. Used to troubleshoot issues like "why can't it install / connect".

| Argument | Description |
|------|------|
| `--verbose` | Show detailed diagnostic information |
| `--fix` | After diagnosis, attempt to automatically repair fixable issues |

**Checks**:
- **Python**: interpreter version and path
- **Install backend**: whether `uv` or `pip` is used
- **Target interpreter**: the target Python environment where packages are actually installed
- **Configuration file**: whether `config/config.toml` exists
- **Component configuration**: completeness of the declarative configuration of installed components ("installed but won't run" is often due to missing required fields)
- **Configuration pollution** (2.11.1+): scans for residual keys left behind by historical upgrades (shadow status keys bound by older runtime versions, orphaned configuration sections), reporting any that are found
- **PyPI connectivity**: whether PyPI is reachable (and shows the number of components discovered)
- **System proxy**: whether a proxy is detected

**Automatic repairs (`--fix`)**:
- Missing `config.toml` → generates the initial configuration file in the current language (same source as `init` project creation)
- Component configuration "Incomplete" → launches the interactive configuration wizard one by one to fill in required fields (in non-interactive environments, suggests using `epsdk config <name>` instead)
- Configuration pollution residual keys → lists their sources and deletes them after confirmation (lossless tomlclass path, preserving comments and ordering)
- Issues requiring manual intervention, such as too-low Python versions or unreachable PyPI → only action suggestions are output

```bash
# Run environment diagnostics
epsdk doctor

# Use the alias
epsdk diag

# Diagnose and attempt automatic repairs
epsdk doctor --fix
```

---

## Interactive Installation

Running `epsdk install` without a package name enters interactive installation:

```bash
epsdk install
```

The interactive interface provides:
1. Adapter selection
2. Module selection
3. Custom installation

## Common Usage

### Install Modules

```bash
# Install a single module
epsdk install Weather

# Install multiple modules
epsdk install Yunhu Weather

# Upgrade a module
epsdk install Weather -U
```

### List Components

```bash
# List all components
epsdk list

# List only adapters
epsdk list -t adapters

# List only upgradable components
epsdk list -o

# Check remote available components
epsdk list-remote
```

### Uninstall Components

```bash
# Uninstall a single component
epsdk uninstall Weather

# Uninstall multiple components
epsdk uninstall Yunhu Weather
```

### Configure Components

```bash
# View configuration status
epsdk config --list

# Interactively select target configuration
epsdk config

# Configure a specific adapter
epsdk config yunhu
```

### Upgrade Components

```bash
# Upgrade all components
epsdk upgrade

# Upgrade specific components
epsdk upgrade Weather

# Force upgrade
epsdk upgrade -f
```

### Run Project

```bash
# Run normally
epsdk run main.py

# Hot reload mode
epsdk run main.py --reload
```

### Switch Language

```bash
# Interactively select language
epsdk i18n

# Switch directly to English
epsdk i18n en

# List supported languages
epsdk i18n --list
```

### Generate Type Stubs

```bash
# Generate all type stubs
epsdk types

# Generate only module type stubs
epsdk types --modules-only
```

### Initialize Project

```bash
# Interactive initialization
epsdk init

# Quick initialization
epsdk init -q -n my_bot
```

### Create Scaffolding

```bash
# Interactive creation (guided selection of type and filling in information)
epsdk create

# Directly create a Module project
epsdk create module -n MyModule

# Directly create an Adapter project
epsdk create adapter -n MyAdapter

# Create CLI extension / storage driver project
epsdk create cli -n MyCommand
epsdk create driver -n MyStorage --driver-category storage

# Full parameters
epsdk create module -n MyModule -d "Module description" -a "Author" -e "mail@example.com"

# Force overwrite existing directory
epsdk create module -n MyModule -f
```



======
API 参考
======


### 核心模块 API

# Core Modules API

> [!TIP]
> **When to read this**: When you need core capabilities such as storage, configuration, logging, module management, routing, or the HTTP client and can't recall the exact method signatures, use this document as a quick reference. Otherwise, skip it.

This document provides a quick API reference for the ErisPulse core modules, including method signatures and brief descriptions. For detailed usage and examples, click the "Full Documentation" link for each module.

## Storage Module

A key-value storage system based on configurable backends (SQLite/MySQL/PostgreSQL), supporting general SQL chainable queries. The backend can be switched with a single configuration change; see [Storage Backends](../advanced/storage-backends.md).

### Basic Operations

```python
from ErisPulse import sdk

await sdk.storage.aset("key", "value")
value = await sdk.storage.aget("key", default_value)
keys = sdk.storage.keys()
sdk.storage.delete("key")
```

### Batch Operations

```python
await sdk.storage.aset_multi({"key1": "val1", "key2": "val2"})
values = sdk.storage.get_multi(["key1", "key2"])
sdk.storage.delete_multi(["key1", "key2"])
```

### Transaction Operations

```python
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### Attribute Access

```python
sdk.storage.my_key          # Equivalent to await sdk.storage.aget("my_key")
sdk.storage.my_key = "val"  # Equivalent to await sdk.storage.aset("my_key", "val")
```

### SQL Chainable Queries

The Storage module provides a chainable query builder style for general SQL queries, supporting CRUD operations on custom tables.

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})

sdk.storage.Table("users").Insert({"name": "Alice"}).Execute()
rows = sdk.storage.Table("users").Select("name").Where("id > ?", 0).Execute()
```

> For the complete chainable query API (Select/Insert/Update/Delete/Where/OrderBy/Limit, AlterTable, transactions, etc.), refer to [SQL Query Builder](../advanced/sql-builder.md).

### Storage Backend Abstraction

`StorageManager` inherits from the `BaseStorage` abstract base class, supporting extensions to other storage media (Redis, MySQL, etc.).

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

### Asynchronous Interfaces

Both the Storage and Config modules provide asynchronous methods (prefixed with `a`): **asynchronous methods are the native primary interfaces, while synchronous methods serve as compatibility layers** (internally bridged to the background event loop). Existing synchronous code does not require modification; new code within asynchronous handlers should prioritize using asynchronous methods.

```python
# Asynchronous storage
value = await sdk.storage.aget("key")
await sdk.storage.aset("key", "value")
await sdk.storage.adelete("key")
keys = await sdk.storage.aget_all_keys()
await sdk.storage.aclear()

# Asynchronous batch operations
values = await sdk.storage.aget_multi(["k1", "k2"])
await sdk.storage.aset_multi({"k1": "v1", "k2": "v2"})
await sdk.storage.adelete_multi(["k1", "k2"])

# Asynchronous configuration
value = await sdk.config.agetConfig("MyModule.key")
await sdk.config.asetConfig("MyModule.key", "value")
await sdk.config.aforce_save()
await sdk.config.areload()
```

## Config Module

TOML-format configuration file management with support for dot-separated key paths.

### API Overview

| Method | Description |
|------|------|
| `getConfig(key, default)` | Read configuration; supports dot paths such as `"MyModule.subkey"` |
| `getAllConfig()` | Full configuration snapshot (deep copy, including a view of pending unwritten values) |
| `setConfig(key, value, immediate=False)` | Write configuration. Saves to file immediately when `immediate=True` |
| `delConfig(key, immediate=False)` | Delete a configuration key (distinct from setting it empty), removing it from the file; triggers the `config.set` event (`new_value=None`) |
| `force_save()` | Force-write the in-memory configuration to file |
| `reload()` | Reload the configuration from file |
| `agetConfig(key, default)` | Async read configuration |
| `agetAllConfig()` | Async get full configuration snapshot |
| `asetConfig(key, value, immediate)` | Async write configuration |
| `adelConfig(key, immediate)` | Async delete a configuration key (same behavior as `delConfig`) |
| `aforce_save()` | Async force save |
| `areload()` | Async reload |

### Examples

```python
config = sdk.config.getConfig("MyModule", {})
value = sdk.config.getConfig("MyModule.timeout", 30)

snapshot = sdk.config.getAllConfig()          # Full snapshot (deep copy)
sdk.config.delConfig("MyModule.deprecated")  # Delete key (delayed write)

sdk.config.setConfig("MyModule", {"key": "value"})
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)

# Async interfaces (prefer these in async handlers)
snapshot = await sdk.config.agetAllConfig()
await sdk.config.adelConfig("MyModule.deprecated")  # Async delete key
```

> `setConfig` uses delayed writes by default (batch saves every 5 seconds); set `immediate=True` to persist to the configuration file immediately. Configuration changes trigger the `config.set` lifecycle event.
> `delete` likewise supports delayed writes and the `config.set` event (`new_value=None`); existing `on_config_update` listeners can detect deletions with zero changes.

## Logger Module

A modular logging system built on Rich output, supporting child loggers and per-module level control.

### Basic Usage

```python
sdk.logger.debug("Debug message")
sdk.logger.info("Runtime message")
sdk.logger.warning("Warning message")
sdk.logger.error("Error message")
sdk.logger.critical("Critical error")
```

### Child Loggers

```python
child_logger = sdk.logger.get_child("MyModule")
child_logger.info("Submodule log")

child_logger.get_child("utils")  # Nesting supported
```

### Log Level Control

```python
sdk.logger.set_level("DEBUG")                          # Global level
sdk.logger.set_module_level("MyModule", "DEBUG")       # Module level

# Supported levels (low to high):
# TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL
# TRACE is the lowest level, outputting detailed internal framework debug info (event dispatching, route registration, etc.)
sdk.logger.set_level("TRACE")                          # Enable all logging
```

### Log Subscription (Push Mode)

Allows modules such as the Dashboard to receive structured logs in real time, with level filtering and history backfill support.

> **Explicitly subscribing to low-level logs**: A subscriber's `min_level` may be lower than the global log level. In that case, low-level logs are **pushed only to matching subscribers**, without being printed to the console or written to memory, avoiding pollution of the main log stream.
>
> ```python
> # With the global level at INFO, you can still subscribe to DEBUG logs separately
> @sdk.logger.handler("debug-tracer", min_level="DEBUG")
> def on_debug(log_data: dict): ...
> ```

```python
# Decorator style
@sdk.logger.handler("my-handler", min_level="INFO")
def on_log(log_data: dict):
    # log_data = {
    #     "timestamp": "2026-06-29T22:00:00.123456",
    #     "level": "WARNING", "level_num": 30,
    #     "module": "ErisPulse.Core.adapter",
    #     "message": "Strict mode: ...",
    # }
    pass

# Direct call style
sdk.logger.handler("my-handler", min_level="INFO")(on_log)
sdk.logger.remove_handler("my-handler")
```

| Method | Description |
|------|------|
| `handler(id, *, min_level)(func)` | Works as a decorator or direct call. Falls back to the function name when `id` is empty. `min_level` may be lower than the global level (low-level logs are pushed only to subscribers, not to console/memory). Historical logs are backfilled automatically upon registration |
| `remove_handler(id)` | Remove a subscriber |

### Output Control

```python
sdk.logger.set_output_file("app.log")
sdk.logger.save_logs("log.txt")
sdk.logger.get_logs("MyModule")
sdk.logger.set_memory_limit(1000)
```

## Adapter Module

The adapter manager, which handles registration, startup, and shutdown of multi-platform adapters.

### API Overview

| Method | Description |
|------|------|
| `get(platform)` | Get an adapter instance |
| `exists(platform)` | Check whether an adapter is registered |
| `enable(platform)` / `disable(platform)` | Enable/disable an adapter |
| `is_enabled(platform)` | Check whether it is enabled |
| `startup(platforms)` / `shutdown(platforms)` | Start/shutdown adapters |
| `is_running(platform)` | Check whether an adapter is running |
| `list_running()` | List all running adapters |
| `platforms` | Get the list of all platform names |
| `get_info(platform)` | Adapter registration info (json-safe: meta + class name) |
| `get_meta(platform, resolve_i18n=True)` | Adapter description metadata (aligned with `module.get_meta`, supports i18n resolution) |

### Adapter Events

```python
@sdk.adapter.on("message")
async def handle_message(event):
    pass

@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass
```

### Bot Status Queries

```python
sdk.adapter.get_bot_info("telegram", "123456")
sdk.adapter.list_bots("telegram")
sdk.adapter.is_bot_online("telegram", "123456")
sdk.adapter.get_status_summary()
```

> For the full adapter management API, see [Adapter System API](adapter-system.md).

## Module Module

The module manager, which handles registration, loading, and unloading of plugins.

### API Overview

| Method | Description |
|------|------|
| `get(name)` | Get a module instance or lazy-load proxy (returns a proxy when registered but not loaded) |
| `exists(name)` | Check whether it is registered |
| `is_loaded(name)` | Check whether it is loaded |
| `is_enabled(name)` | Check whether it is enabled |
| `enable(name)` / `disable(name)` | Enable/disable a module |
| `load(name)` / `unload(name)` | Load/unload a module |
| `call(module, method, *args, timeout=None, **kwargs)` | Cross-module invocation of the target module's service methods (protocol-based RPC) |
| `list_registered()` | List registered modules |
| `list_loaded()` | List loaded modules |
| `get_info(name)` | Get module information |
| `get_status_summary()` | Get a module status summary |

### Attribute Access

```python
module = sdk.module.get("ModuleName")
module = sdk.module.ModuleName
module = sdk.ModuleName  # Equivalent shortcut
```

### Cross-Module Calls (RPC)

```python
# Protocol-based calls: typed errors / lazy module auto-wakeup / owner attribution / timeout semantics
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

Differences from raw attribute access on the provider `sdk.module.Chat.get_history(...)`:

| | `module.call()` | Raw attribute access |
|---|---|---|
| Target not registered/not enabled | Raises `ModuleNotAvailableError` | Raises `AttributeError` |
| Lazy-loaded module | Auto-wakeup | Async-init modules raise RuntimeError |
| `current_owner` | Attributed to the target module | Remains the caller |
| Timeout | 30s by default, overridable | None |
| Scope audit | `actions.<caller>.call` | None |

### Service Contracts (meta.services)

The provider declares an external whitelist in the `services` field of `get_meta()` (symmetric with `commands`); once declared, the callable surface is narrowed:

```python
class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(services=["get_history", "translate"])

    async def get_history(self, session_id, n=20): ...
```

- **Default = invisible to developers**: When `services` is not declared, any **public** method can be called (backward compatible); underscore-private methods are always forbidden. The primary control over restrictions lies in user-side scope configuration
- Once declared: only whitelisted methods are callable; out-of-scope calls raise `ServiceNotProvidedError`
- Caller-side restriction: `scope.set_action("CallerModule", "call", deny="Chat.get_history")`

**Service descriptions**: `services` supports a dict form to declare a description for each service
(plain strings or i18n dicts are both supported), for consumption by the service catalog / AI call-site descriptions:

```python
return ModuleMeta(
    services=[
        "get_history",                              # Simple form: description automatically taken from the first line of the method docstring
        {"name": "translate", "description": "Translate text into the specified language"},
        {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "Summarize the conversation"}},
    ],
)
```

Description resolution priority: **explicit description (i18n resolved to the current language) > first line of the method docstring > empty string**.

### Service Catalog (services)

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': 'Get session history'}]}

sdk.module.services("Chat")  # Query only the specified module
```

Only modules that **explicitly declare** `meta.services` are listed; each service includes a method signature string
and description text, providing the data foundation for MCP-ization (exposing call sites to AI).

> Directed event delivery belongs to the lifecycle layer: `lifecycle.emit(event, data, to="ModuleName")`;
> see [Module Communication](../advanced/module-communication.md) for details.

## Lifecycle Module

An event-driven lifecycle manager providing event submission and listening capabilities.

### API Overview

| Method | Description |
|------|------|
| `on(event, priority=0)` | Decorator to register event handlers; supports dot matching and the `*` wildcard |
| `register(event, handler, priority=0)` | Functional handler registration |
| `unregister(event, handler=None)` | Remove a handler |
| `emit(event, data, to=None)` | Emit an event asynchronously; directed delivery when `to` specifies an owner |
| `emit_sync(event, data, to=None)` | Emit an event synchronously (async handlers are scheduled via create_task) |
| `submit_event(event_type, msg, data, source, to=None)` | Submit a standard-format event (legacy compatible) |
| `start_timer(id)` / `stop_timer(id)` | Performance timers |

### Examples

```python
@sdk.lifecycle.on("module.init")
async def handle_module_init(event_data):
    print(f"Module initialized: {event_data}")

@sdk.lifecycle.on("module")
async def handle_any_module_event(event_data):
    print(f"Module event: {event_data}")

await sdk.lifecycle.emit("custom.event", {"key": "value"})

# Directed delivery: dispatched only to hooks registered by the Chat module
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")
```

> For the full list of standard events and detailed usage, see [Lifecycle Management](../advanced/lifecycle.md).

## Router Module

An HTTP/WebSocket route manager built on FastAPI + Uvicorn, supporting decorator-based routes, middleware, grouping, rate limiting, and CORS.

> For the full routing API documentation (decorator routes, WebSocket, middleware, rate limiting, CORS, security headers, etc.), see [Router Manager](../advanced/router.md).

### Quick Reference

```python
# HTTP route
@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    return {"status": "ok"}

# WebSocket route
@sdk.router.ws("MyModule", "/ws")
async def ws_handler(ws: WebSocketConnection):
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")

# Route group
group = sdk.router.group("MyModule", prefix="/v1")
@group.get("/users")
async def list_users(request: HttpRequest):
    return {"users": []}
```

## HTTP Client Module

A unified network client that aggregates HTTP requests, WebSocket connections, connection pool management, automatic retries, request statistics, and lifecycle event integration.

> For the full network client documentation (request methods, response objects, WebSocket client, exception hierarchy, etc.), see [Network Client](../advanced/client.md).

### Quick Reference

```python
from ErisPulse.Core import client

# HTTP request
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# WebSocket
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

## SDK Debugging

### dump_state()

Exports a snapshot of the framework's current runtime state for debugging and diagnostics.

```python
import json
state = sdk.dump_state()
print(json.dumps(state, indent=2, ensure_ascii=False, default=str))
```

The returned structure contains the state of the following subsystems:

| Field | Description |
|------|------|
| `sdk` | SDK initialization state, Python version, runtime platform, timestamp |
| `adapters` | Registered/started adapter list, per-platform Bot online status |
| `modules` | Registered/enabled/disabled/lazy-loaded module list |
| `events` | Handler counts by event type (message/notice/request/meta/commands) |
| `router` | Server running state, HTTP/WebSocket route counts |

> [!NOTE]
> Added in ErisPulse **2.5.2+**

## Interaction Sessions

Manages pending wait_reply waits and session mutual-exclusion leases (`sdk.interaction`).

### Common Methods

```python
# Session timed reminder: remind after 5 minutes with no reply; auto-cancelled when the user replies
reminder = event.remind(300, "Are you still there?")
reminder.cancel()  # Manual cancellation

# Timeout escalation: guaranteed delivery when due (not cancelled by a reply)
event.escalate(1800, lambda e: notify_master("Unhandled for 30 minutes"))

# Multi-way wait: first come, first served
which, reply = await event.select(
    event.expect(pattern="Agree*", user="A"),
    event.expect(pattern="Decline*", user="B"),
    timeout=60,
)

# Session-level wait: replies from anyone in the same group can match
reply = await event.wait_reply(session=True, prompt="Can anyone help answer?")

# Query the session's current owner (who is interacting with this user)
owner = sdk.interaction.get_owner_of(event)

# Acquire a session mutual-exclusion lease (returns None if occupied)
lease = sdk.interaction.acquire(event)
if lease:
    try:
        ...  # Exclusive interaction
    finally:
        lease.release()

# Context manager form (raises SessionOccupiedError if occupied)
with sdk.interaction.hold(event) as lease:
    ...

# Pending session statistics
sdk.interaction.counts()  # {'waits': 2, 'leases': 1, 'timers': 3, 'owners': {'Chat': 3}}
```

When a module is unloaded or an adapter shuts down, its pending waits and timers are automatically cancelled (the waiting side immediately returns `None`);
when a reply matches, scope permissions are automatically re-checked (the wait terminates if the user has been blacklisted or the module has been unbound).

> [!NOTE]
> Capabilities in this section were added in ErisPulse **2.8.0+**

## Transcript Session Inbox

Automatic recording and querying of each session's recent message stream (`sdk.transcript`), serving as a shared foundation for context-memory modules such as AI conversation and anti-repetition.

### Common Methods

```python
# Convenient query (recommended): the 20 most recent messages of the current session (both user and bot, in ascending time order)
messages = await event.history(20)
for m in messages:
    print(m["role"], ":", m["text"])

# Manager API
sdk.transcript.append(event, "user", "text")
sdk.transcript.get(event, n=20)
sdk.transcript.clear(event)
```

Configuration (`ErisPulse.transcript`): `enabled` (on by default), `max_per_session` (per-session cap, default 50),
`ttl_hours` (global expiry, default 168 hours). Data is stored in a separate SQLite table; over-limit/expired entries are lazily cleaned up.

> [!NOTE]
> Capabilities in this section were added in ErisPulse **2.8.0+**



### 事件系统 API

# Event System API

> [!TIP]
> **When to read this**: Consult this document when you need to register commands, listen to message/notice/request events, or use event interaction methods such as `event.reply()` / `wait_reply()` / `confirm()`. Skip if not needed.

This document provides a detailed introduction to the ErisPulse event system API.

The event system categorizes platform events into five types, distributing them to respective processors:

```mermaid
flowchart LR
    A["Platform Event<br/>（OneBot12 Standard）"] --> B{"Event Type"}
    B --> C["command<br/>Command Processor"]
    B --> D["message<br/>Message Processor"]
    B --> E["notice<br/>Notice Processor"]
    B --> F["request<br/>Request Processor"]
    B --> G["meta<br/>Meta Event Processor"]
    C & D & E & F & G --> H["Event Wrapper Class<br/>reply / get_text / done etc."]
```

## Command Module

### Registering Commands

```python
from ErisPulse.Core.Event import command

# Basic command
@command("hello", help="Send greeting")
async def hello_handler(event):
    await event.reply("Hello!")

# Command with aliases
@command(["help", "h"], aliases=["help"], help="Show help")
async def help_handler(event):
    pass

# Command with permission
def is_admin(event):
    return event.get("user_id") in admin_ids

@command("admin", permission=is_admin, help="Admin command")
async def admin_handler(event):
    pass

# Hidden command
@command("secret", hidden=True, help="Secret command")
async def secret_handler(event):
    pass

# Command group
@command("admin.reload", group="admin", help="Reload module")
async def reload_handler(event):
    pass

# Subcommands (multi-token command names separated by spaces)
# Matching uses longest prefix: /admin add x matches admin add (args is ["x"]);
# Subcommands without explicit permission inherit the nearest ancestor command's permission
@command("admin add", help="Add admin")
async def admin_add_handler(event):
    pass
```

**Naming Conflict Rules**: Command names take precedence over aliases. When registering an alias that conflicts with an existing command, the alias does not take effect and a warning is issued; when registering a command that conflicts with an existing alias, the command name takes precedence and the dead alias is automatically removed—both types of conflicts result in WARNING logs and do not silently hijack.

### Command Information

All command query APIs support optional **session context**: pass `event=` (Event or dict) or explicitly `platform=` / `bot_id=` / `session_id=` (explicit parameters take precedence when overlapped with event), i.e., filter commands by module scope based on the current session (see advanced/scope.md); all are optional keyword arguments, and behavior remains unchanged if not provided.

```python
# Get command help
help_text = command.help()

# Session-aware help: list only commands available in the current session
help_text = command.help(event=event)

# Get specific command (returns merged effective parameters; returns None if session is unavailable)
cmd_info = command.get_command("admin")
cmd_info = command.get_command("admin", event=event)

# Get all commands (filters unavailable module commands in session-aware mode)
all_commands = command.get_commands()
all_commands = command.get_commands(event=event)

# Get all commands in a group (supports session-aware filtering)
admin_commands = command.get_group_commands("admin")
admin_commands = command.get_group_commands("admin", event=event)

# Get all visible commands
visible_commands = command.get_visible_commands()

# Session-aware visible commands (either event or explicit keywords suffice)
visible_commands = command.get_visible_commands(event=event)
visible_commands = command.get_visible_commands(
    platform=event.get("platform"),
    bot_id=event.get_self_bot_id(),
    session_id=event.get_session_id(),
)
```

### Waiting for Reply

```python
# Wait for user reply
@command("ask", help="Ask user information")
async def ask_command(event):
    reply = await command.wait_reply(
        event,
        prompt="Please enter your name:",  # Already sent above
        timeout=30.0
    )
    
    if reply:
        name = reply.get_text()
        await event.reply(f"Hello, {name}!")

# Wait for reply with validation
def validate_age(event_data):
    try:
        age = int(event_data.get_text())
        return 0 <= age <= 150
    except ValueError:
        return False

@command("age", help="Ask user age")
async def age_command(event):
    await event.reply("Please enter your age:")
    
    reply = await command.wait_reply(
        event,
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"Your age is {age} years old")

# Wait for reply with callback
async def handle_confirmation(reply_event):
    text = reply_event.get_text().lower()
    if text in ["yes", "是", "y"]:
        await event.reply("Operation confirmed!")
    else:
        await event.reply("Operation canceled.")

@command("confirm", help="Confirm operation")
async def confirm_command(event):
    await command.wait_reply(
        event,
        prompt="Please enter 'yes' or 'no':",
        callback=handle_confirmation
    )
```

## Message Module

### Message Events

```python
from ErisPulse.Core.Event import message

# Listen to all messages
@message.on_message()
async def message_handler(event):
    sdk.logger.info(f"Received message: {event.get_text()}")

# Listen to private messages
@message.on_private_message()
async def private_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"Private message from: {user_id}")

# Listen to group messages
@message.on_group_message()
async def group_handler(event):
    group_id = event.get_group_id()
    sdk.logger.info(f"Group message from: {group_id}")

# Listen to @ messages
@message.on_at_message()
async def at_handler(event):
    mentions = event.get_mentions()
    sdk.logger.info(f"Users mentioned: {mentions}")
```

### Conditional Listening

```python
# Use priority to control execution order
@message.on_message(priority=10)  # Higher value means higher priority
async def high_priority_handler(event):
    pass

# Implement conditional filtering inside the handler
@message.on_message()
async def filtered_handler(event):
    if "keyword" not in event.get_text():
        return
    # Process messages containing the keyword
    pass
```

## Notice Module

### Notice Events

```python
from ErisPulse.Core.Event import notice

# Friend added
@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    await event.reply("Welcome to add me as a friend!")

# Friend removed
@notice.on_friend_remove()
async def friend_remove_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"Friend removed: {user_id}")

# Group member increased
@notice.on_group_increase()
async def member_increase_handler(event):
    user_id = event.get_user_id()
    await event.reply(f"Welcome new member!")

# Group member decreased
@notice.on_group_decrease()
async def member_decrease_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"Group member left: {user_id}")
```

## Request Module

### Request Events

```python
from ErisPulse.Core.Event import request

# Friend request
@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    sdk.logger.info(f"Friend request: {user_id}, comment: {comment}")

# Group invite request
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"Group invite: {group_id}, from: {user_id}")
```

## Meta Module

### Meta Events

```python
from ErisPulse.Core.Event import meta

# Connection event
@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"Platform {platform} connected successfully")

# Disconnection event
@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"Platform {platform} disconnected")

# Heartbeat event
@meta.on_heartbeat()
async def heartbeat_handler(event):
    sdk.logger.debug("Received heartbeat")
```

### Bot Status Query

After the adapter sends a meta event, the framework automatically tracks the Bot status. For query APIs and lifecycle event listening, refer to [Adapter System API - Bot Status Management](adapter-system.md#bot-status-management).

## Event Wrapper Class

Event modules' event handlers receive an Event wrapper class instance, which inherits from dict and provides convenient methods. For a complete list of methods, parameter signatures, and behaviors, refer to [Event Wrapper Class Details](../developer-guide/modules/event-wrapper.md); this section provides a quick overview.

### Quick Overview

- **Event Basic Information**: `get_id()` / `get_time()` / `get_type()` / `get_detail_type()` / `get_platform()`
- **Bot Information**: `get_self_platform()` / `get_self_user_id()` / `get_self_bot_id()` / `get_self_account_id()` / `get_self_info()`
- **Session Identifiers**: `get_target_id()` (Unified target ID, prioritizing `group_id` → `channel_id` → `guild_id` → `thread_id` → `user_id` for the first non-empty value); `get_session_id()` (Format: `{platform}:{detail_type}:{target_id}`, e.g., `"telegram:private:12345"`)
- **Message Content and Sender**: `get_message()` / `get_alt_message()` / `get_text()` / `get_user_id()` / `get_sender()` / `get_group_id()` etc.
- **Message Type Detection**: `is_message()` / `is_private_message()` / `is_group_message()` / `is_at_message()` / `has_mention()` / `get_mentions()`
- **Replying**: `reply(content, method=..., at_sender=..., quote=..., at_users=..., reply_to=..., at_all=..., via=...)` / `reply_ob12()`; platform capability query `supports()` / `available_methods()`; free-form sending chain `send_chain()` see [SendDSL Details](../developer-guide/adapters/send-dsl.md#method-2-eventsend_chain)
- **Command Information**: `get_command_name()` / `get_command_args()` / `is_command()` etc.
- **Interactive Sessions**: `wait_reply()` / `confirm()` / `choose()` / `collect()` / `wait_for()` / `conversation()`
- **Utilities**: `to_dict()` (filter internal keys) / `get_raw()` / `get_raw_type()`

> Full parameter descriptions and examples for each method are available in [Event Wrapper Class Details](../developer-guide/modules/event-wrapper.md); advanced multi-turn conversation is covered in [Conversation Multi-turn Dialogue](../advanced/conversation.md).

### Flow Control

`event.done(claim=, stop=)` uniformly controls the two orthogonal semantics of "claiming" and "blocking":

- **Claiming (claim)**: Mark the event as processed (`_processed`), and the command dispatcher skips it to prevent duplication
- **Blocking (stop)**: Prevent propagation to lower-priority handlers (`_propagation_stopped`)

```python
# Claim + Block (default)
event.done()

# Only claim, do not block (lower-priority observers still see it)
event.done(stop=False)

# Only block, do not claim (e.g., firewall / rate-limiting)
event.done(claim=False)

# mark_processed is the main method, done is its alias
event.mark_processed()             # equivalent to event.done()
event.mark_processed(stop=False)   # equivalent to event.done(stop=False)

# Query status
event.is_processed()  # whether it has been claimed
event.is_stopped()    # whether propagation has been blocked
```

### Platform-Specific Extension Methods

Adapters can register platform-specific methods for Event, which are only available on instances of the corresponding platform.

#### Users: Using Platform Extension Methods

After adapters register platform-specific methods, you can directly call them within event handlers. Each platform's methods differ; please refer to the corresponding [Platform Documentation](../platform-guide/).

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # Call platform-specific methods based on platform
    if platform == "email":
        subject = event.get_subject()           # Email-specific
        attachments = event.get_attachments()   # Email-specific
```

#### Querying Registered Platform Methods

```python
from ErisPulse.Core.Event import get_platform_event_methods

# View which methods are registered for a platform
methods = get_platform_event_methods("email")
# ["get_subject", "get_from", "get_attachments", ...]

# Dynamically check and call
for method_name in get_platform_event_methods(event.get_platform()):
    method = getattr(event, method_name)
    print(f"{method_name}: {method()}")
```

#### Platform Method Isolation

Methods registered for different platforms do not interfere with each other:

```python
# Email event - only email methods
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram event - only Telegram methods
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ "private"
event.get_subject()      # ❌ AttributeError
```

#### `hasattr` / `dir` Support

```python
hasattr(event, "get_subject")   # True only when platform="email"
"get_subject" in dir(event)     # Same as above
```

#### Adapters: Registering Platform Extension Methods

Adapters can register platform-specific methods for Event via decorators; the method's first parameter is `self` (Event instance), which can freely access event data.

##### Single Method Registration

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("email")
def get_subject(self):
    """Get email subject"""
    return self.get("email_raw", {}).get("subject", "")

@register_event_method("email")
def get_from(self):
    """Get sender"""
    return self.get("email_raw", {}).get("from", {})
```

##### Batch Registration (Mixin Class)

When methods are numerous, use a Mixin class for batch registration:

```python
from ErisPulse.Core.Event import register_event_mixin

class EmailEventMixin:
    def get_subject(self):
        return self.get("email_raw", {}).get("subject", "")

    def get_from(self):
        return self.get("email_raw", {}).get("from", {})

    def get_attachments(self):
        return self.get("email_raw", {}).get("attachments", [])

# Register all methods at once
register_event_mixin("email", EmailEventMixin)
```

##### Return Value Specification

| Scenario | Return Value | User Usage |
|----------|--------------|------------|
| Return data (text, dict, etc.) | Return the value directly | `subject = event.get_subject()` |
| Execute operations (send messages, etc.) | Return `asyncio.Task` | `task = event.do_something()` (optional `await`) |

> **Suggestion**: For non-data-returning methods, return `asyncio.Task`, so users can decide whether to `await`, and the operation completes even if not awaited.

```python
@register_event_method("email")
def forward_email(self, to_address: str):
    """Forward email — return Task, user can decide whether to await"""
    import asyncio
    return asyncio.create_task(
        self._do_forward(to_address)
    )

# User can await for the result
await event.forward_email("user@example.com")

# Or not await, operation runs in the background
event.forward_email("user@example.com")
```

##### Unregistering Methods

```python
from ErisPulse.Core.Event import unregister_event_method, unregister_platform_event_methods

# Unregister a single method
unregister_event_method("email", "get_subject")

# Unregister all methods for a platform (call during adapter shutdown)
unregister_platform_event_methods("email")
```

##### Overriding Built-in Methods

`register_event_mixin` / `register_event_method` supports overriding Event built-in methods (e.g., `confirm`, `choose`, `collect`, `wait_reply`, `reply`, etc.). Registered platform methods take precedence over built-in methods via `Event.__getattribute__`, so adapters can provide platform-specific interaction implementations.

Built-in implementations are exported as `_builtin_*` functions; overridden methods can call them as fallbacks:

```python
from ErisPulse.Core.Event import register_event_mixin, _builtin_choose

class YunhuEventMixin:
    async def choose(self, prompt, options, timeout=60, method="Text"):
        # Yunhu platform uses button components
        buttons = [[{"text": opt} for opt in options]]
        await self.reply(prompt)
        # ...wait for button callback or text reply...
        # Fall back to built-in logic
        return await _builtin_choose(self, None, options, timeout, "Text")

register_event_mixin("yunhu", YunhuEventMixin)
```

## Cross-Platform Extension (Wildcard)

`register_event_method` and `register_event_mixin` support passing `"*"` as the platform name, registering methods available on **all platforms**' Event instances. Suitable for reusable features like AI chat and context management across platforms.

### Registering Cross-Platform Methods

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    """self is the Event instance, freely access event data and built-in methods"""
    await self.reply(f"AI: {prompt}")
```

After registration, all platform event handlers can call:

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handler(event):
    await event.ai_chat(event.get_text())
```

### Method Resolution Priority

When accessing Event methods via attributes, the resolution order is:

1. **Platform-specific methods** (overrides for the current platform)
2. **Wildcard methods** (registered with `"*"` for cross-platform use)
3. **Built-in methods** (`reply`, `confirm`, etc.)
4. **Dictionary key access**

> Thus, wildcard methods can override built-in methods (e.g., `reply`), but will be further overridden by same-named platform-specific methods.

## Priority System

Event handlers support priority; higher values mean higher priority:

```python
# High-priority handler executes first
@message.on_message(priority=10)
async def high_priority_handler(event):
    pass

# Low-priority handler executes later
@message.on_message(priority=0)
async def low_priority_handler(event):
    pass
```



====
高级主题
====


### Conversation 多轮对话

# Conversation Multi-turn Dialogue

> [!TIP]
> **When to read this**: When you need a multi-turn dialogue state machine and checkpoint recovery. If not needed, you can skip this section, which won't affect the use of other features.

When a command requires continuously asking the user multiple steps of information (such as registration, collecting data, questionnaires, or setup wizards), use `Conversation` to string together "ask → wait for reply → validate → next step" within the same session. The conversation can be resumed from a checkpoint after timeout or restart.

## Creating a Conversation

Create a conversation using the `conversation()` method of the `Event` object:

```python
from ErisPulse.Core.Event import command

@command("quiz")
async def quiz_handler(event):
    conv = event.conversation(timeout=30)

    await conv.say("🎮 Welcome to the quiz!")

    answer = await conv.choose("Question 1: Who is the creator of Python?", [
        "Guido van Rossum",
        "James Gosling",
        "Dennis Ritchie",
    ])

    if answer is None:
        await conv.say("Timeout, try again next time!")
        return

    if answer == 0:
        await conv.say("Correct!")
    else:
        await conv.say("Incorrect, the correct answer is Guido van Rossum")

    conv.stop()
```

## Core API

### say(content, **kwargs)

Send a message, returning `self` to support method chaining:

```python
await conv.say("Line 1").say("Line 2").say("Line 3")
```

You can also specify the sending method:

```python
await conv.say("https://example.com/image.jpg", method="Image")
```

### wait(prompt=None, timeout=None)

Wait for a user reply, returning an `Event` object or `None` (if timeout):

```python
# Simple wait
resp = await conv.wait()
if resp:
    text = resp.get_text()

# Wait after sending a prompt
resp = await conv.wait(prompt="Please enter your name:")

# Use custom timeout (overrides the conversation default timeout)
resp = await conv.wait(prompt="Please reply within 10 seconds:", timeout=10)
```

### confirm(prompt=None, **kwargs)

Wait for the user to confirm (yes/no), returning `True` / `False` / `None` (if timeout):

```python
result = await conv.confirm("Are you sure you want to delete all data?")
if result is True:
    await conv.say("Deleted")
elif result is False:
    await conv.say("Cancelled")
else:
    await conv.say("Timeout, no reply")
```

Built-in recognized confirmation words: `yes/是/确认/确定/好/ok/true/对/嗯/行/同意/没问题/可以/当然...`

Built-in recognized denial words: `no/否/取消/不/不要/不行/cancel/false/错/不对/别/拒绝...`

### choose(prompt, options, **kwargs)

Wait for the user to select from options, returning the option index (0-based) or `None`:

```python
choice = await conv.choose("Please select a color:", ["Red", "Green", "Blue"])
if choice is not None:
    colors = ["Red", "Green", "Blue"]
    await conv.say(f"You selected {colors[choice]}")
```

Users can select by entering a number (`1`/`2`/`3`) or the option text (`Red`).

`options_format="auto"` (default) automatically chooses the built-in style based on the method: Markdown → unordered list, Html → ordered list, others → plain text list.
It also supports `"list"`, `"inline"`, `"md"`, `"html"`, or a custom function.

Supports `merge_prompt=True` to merge into a single message, and placeholder control for option insertion position (default `{options}`, customizable via `placeholder`):

```python
choice = await conv.choose(
    "## Please select\n{options}",
    ["Option A", "Option B"],
    method="Markdown",
    merge_prompt=True,
)

# Custom placeholder
choice = await conv.choose(
    "Please select: [choices]",
    ["Option A", "Option B"],
    placeholder="[choices]",
)
```

### collect(fields, **kwargs)

Collect information in multiple steps, returning a data dictionary or `None`:

```python
data = await conv.collect([
    {"key": "name", "prompt": "Please enter your name"},
    {"key": "age", "prompt": "Please enter your age",
     "validator": lambda e: e.get("alt_message", "").strip().isdigit(),
     "retry_prompt": "Age must be a number, please re-enter"},
    {"key": "city", "prompt": "Please enter your city"},
])

if data:
    await conv.say(f"Registration successful!\nName: {data['name']}\nAge: {data['age']}\nCity: {data['city']}")
else:
    await conv.say("Registration interrupted")
```

Field configuration:

| Parameter | Description | Default |
|-----------|-------------|---------|
| `key` | Field key name (required) | - |
| `prompt` | Prompt message | `"Please enter {key}"` |
| `validator` | Validation function, receives Event, returns bool | None |
| `retry_prompt` | Retry prompt on validation failure | `"Invalid input, please re-enter"` |
| `max_retries` | Maximum retry attempts | 3 |
| `condition` | Condition function, receives collected data dict, returns bool | None |

**Conditional fields**: Use `condition` to implement dynamic forms, where the field is only collected if the condition is met:

```python
data = await conv.collect([
    {"key": "has_car", "prompt": "Do you have a car? (Yes/No)"},
    {"key": "car_brand", "prompt": "Please enter the car model",
     "condition": lambda d: d.get("has_car", "").lower() in ("yes", "y")},
])
```

### stop()

Manually end the conversation, setting `is_active` to `False`:

```python
conv.stop()
```

### is_active

Whether the conversation is active:

```python
if conv.is_active:
    await conv.say("The conversation is still ongoing")
```

## Active State Management

```mermaid
stateDiagram-v2
    state "Active" as active
    state "Inactive" as inactive
    [*] --> active: event.conversation()
    active --> active: say / wait / confirm / choose / collect
    active --> inactive: stop()
    active --> inactive: wait() timeout
    active --> inactive: collect() timeout or retries exhausted
    inactive --> [*]
```

The conversation automatically becomes inactive under the following conditions:

1. The `stop()` method is called.
2. `wait()` returns `None` due to timeout.
3. `collect()` returns `None` due to timeout or exhausted retries.

After becoming inactive, all interactive methods (`wait`/`confirm`/`choose`/`collect`) immediately return `None` and do not continue to wait for user input.

## Branching and Jumping

### @conv.branch(name) Decorator

Use `branch()` to register conversation branches and `goto()` to jump between branches:

```python
@command("menu")
async def menu_handler(event):
    conv = event.conversation(timeout=60)

    @conv.branch("main")
    async def main_menu():
        await conv.say("=== Main Menu ===\n1. Personal Info\n2. Settings\n3. Exit")
        resp = await conv.wait()
        if resp is None:
            return
        text = resp.get_text().strip()
        if text == "1":
            await conv.goto("profile")
        elif text == "2":
            await conv.goto("settings")
        elif text == "3":
            await conv.say("Goodbye!")
            conv.stop()

    @conv.branch("profile")
    async def profile():
        await conv.say("=== Personal Info ===\nName: Alice\n0. Back")
        resp = await conv.wait()
        if resp and resp.get_text().strip() == "0":
            await conv.goto("main")

    @conv.branch("settings")
    async def settings():
        await conv.say("=== Settings ===\n1. Notification Switch\n0. Back")
        resp = await conv.wait()
        if resp and resp.get_text().strip() == "0":
            await conv.goto("main")

    await conv.start()  # Start from the first registered branch
```

### conv.start(name=None)

Start the conversation, defaulting to the first registered branch:

```python
await conv.start()          # Start from the first branch
await conv.start("settings") # Start from a specified branch
```

## Context and Persistence

### conv.context

Each conversation instance has a built-in `context` dictionary for sharing state between branches:

```python
@conv.branch("step1")
async def step1():
    conv.context["username"] = resp.get_text().strip()
    await conv.goto("step2")

@conv.branch("step2")
async def step2():
    name = conv.context.get("username", "Unknown")
    await conv.say(f"Hello, {name}!")
```

### save() / resume() / clear_saved()

Conversations support persistence, allowing recovery after timeout or interruption:

```python
# Save conversation state (usually not called manually, see "Automatic Checkpoint" below)
await conv.save()

# ... Later in the same session, resume ...
conv2 = event.conversation()
if await conv2.resume():
    await conv2.say("Welcome back! Continue the previous conversation")
else:
    await conv2.say("No previous conversation found")

# Clear saved conversation
await conv.clear_saved()
```

The storage key includes the target dimension (`conversation:{platform}:{user_id}:{target_id}`), ensuring conversations for the same user in different sessions do not overlap; old format (without target) archives are automatically migrated during `resume()`.

## Automatic Checkpoint and Restart Recovery

### Automatic Archiving

The framework automatically maintains checkpoints at the following times, usually without manually calling `save()`:

| Timing | Behavior |
|--------|----------|
| `goto()` / `start()` branch jump | Automatically save (current branch + context) |
| `stop()` / `wait()` timeout / `collect()` failure | Automatically clear (conversation final state) |

### Checkpoint TTL

Archives include timestamps, and those exceeding `ErisPulse.interaction.checkpoint_ttl` (default 24 hours) are cleaned up:

- **Lazy discard**: If an archive is found expired during resume, it is automatically discarded.
- **Background proactive cleanup**: The framework has a periodic GC task (lazy-started after first use of checkpoints) that actively enumerates and deletes expired archives, preventing indefinite accumulation of expired checkpoints in storage during long-running operations. Archives cleaned up by this process are treated as "no checkpoint" if a session message is received afterward.

```toml
[ErisPulse.interaction]
checkpoint_ttl = 86400  # seconds
```

### Automatic Recovery on Restart

After a framework restart, in-progress conversations (waiting coroutines in memory) are lost, but checkpoints remain. Register a **resume factory** via `register_resume_handler` so the framework can automatically resume conversations when the first message of that session is received after restart:

```python
from ErisPulse.Core.Event.wrapper import Conversation

@Conversation.register_resume_handler()  # Optional: platform="onebot11" to limit platform
def make_conversation(event) -> Conversation:
    # Factory responsibility: Rebuild conversation and re-register all branches
    conv = event.conversation(timeout=60)

    @conv.branch("menu")
    async def menu(conv, event):
        ...

    return conv
```

After registration, when a user in the `menu` branch sends their first message after a restart, the framework automatically: restores context → claims the message → continues the conversation from the archived branch. If no factory is registered, this mechanism incurs zero overhead.

### Resume Equals Takeover

Upon successful `resume()`, the framework automatically completes two tasks:

1. **Session takeover**: Automatically acquire the session's mutual exclusion lease — other modules can sense "this user is currently occupied by a conversation" via `sdk.interaction.get_owner_of(event)`; if the session is already occupied by another module, the resume is abandoned (returns False), avoiding conflicts between two conversations.
2. **History retrieval**: Retrieve the last 10 messages from the session inbox into `conv.recent_history` (so AI modules can maintain uninterrupted LLM context after recovery); `resume(with_history=0)` can disable this.

```python
if await conv.resume(with_history=20):
    for m in conv.recent_history:
        print(m["role"], ":", m["text"])
```

### Manual Resume (Without Automatic Mechanism)

```python
@command("continue")
async def continue_handler(event):
    conv = event.conversation()
    # ... register branches ...
    if await conv.resume():
        conv.goto(conv.get_current_branch())
```

## Typical Workflow Patterns

### Guided Registration

```python
@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)

    await conv.say("Welcome to registration!")

    data = await conv.collect([
        {"key": "username", "prompt": "Please enter a username (3-20 characters)",
         "validator": lambda e: 3 <= len(e.get_text().strip()) <= 20},
        {"key": "email", "prompt": "Please enter an email address",
         "validator": lambda e: "@" in e.get_text() and "." in e.get_text(),
         "retry_prompt": "Invalid email format, please re-enter"},
    ])

    if not data:
        await event.reply("Registration cancelled")
        return

    confirmed = await conv.confirm(
        f"Confirm registration details?\nUsername: {data['username']}\nEmail: {data['email']}"
    )

    if confirmed:
        await conv.say("✅ Registration successful!")
    else:
        await conv.say("❌ Registration cancelled")
```

### Looping Conversation

```python
@command("chat")
async def chat_handler(event):
    conv = event.conversation(timeout=120)
    await conv.say("Entering conversation mode, type 'exit' to end")

    while conv.is_active:
        resp = await conv.wait()
        if resp is None:
            await conv.say("Timeout, conversation ended")
            break

        text = resp.get_text().strip()

        if text == "exit":
            await conv.say("Goodbye!")
            conv.stop()
        elif text == "help":
            await conv.say("Available commands: exit, help, status")
        elif text == "status":
            await conv.say("Conversation is active")
        else:
            await conv.say(f"You said: {text}")
```



### 交互会话系统

# Interactive Conversation System

> [!TIP]
> **When you need to read this**: When you need `wait_reply`, multi-turn conversations, timed reminders, conversation mutual exclusion, or session tracing. If not needed, you can skip it without affecting the use of other features.

> **What you will learn after reading**: The full parameter usage and cancellation reasons for `wait_reply`, the declarative multi-turn chain with `.got()`, session timers (remind / escalate), multi-path waiting (expect / select), and session mutual exclusion leases.

> **What this chapter does not cover**: Multi-turn conversation branch state machines and restart recovery (see [Conversation Multi-turn Conversations](conversation.md)); mailbox retention policy knobs and runtime overrides (see [Conversation Mailbox](transcript.md)).

> [!NOTE]
> This chapter requires ErisPulse **2.8.0+**.

ErisPulse has made "continuous interaction with users" into a framework-level infrastructure: from a single `wait_reply`, to timed reminders, multi-path waiting, session mutual exclusion, and restart recovery, all are scheduled by a unified **Interactive Conversation Manager** (`Core/Event/interaction.py`, `sdk.interaction`).

{!--< tips >!--}
Each capability covered in this article comes with its own **ownership (owner)**: interaction waiting, leases, and timers all record the module name at registration time. When a module is unloaded or an adapter is closed, the framework automatically cleans up and immediately notifies the waiting party instead of waiting for a timeout—this is an extension of the ownership system in the interaction dimension (see [Ownership System](ownership.md)).
{!--< /tips >!--}

## Waiting for Reply: wait_reply

**In one sentence**: Suspends the current coroutine to wait for the next message from the target user, returns the reply event on match, returns `None` on timeout or cancellation, `pattern` / `regex` / `validator` can filter out invalid replies.

`wait_reply` is the foundation of interactive sessions — it suspends the current coroutine and waits for the target user's next message as a "reply".

```python
from ErisPulse.Core.Event import command

@command("ask")
async def ask_command(event):
    reply = await event.wait_reply(prompt="Please enter your name:", timeout=30)
    if reply is None:
        await event.reply("Timed out.")
        return
    await event.reply(f"Hello, {reply.get_text()}!")
```

### All Parameters Overview

| Parameter | Description | Default |
|-----------|-------------|---------|
| `prompt` | The prompt message sent before suspension | None |
| `timeout` | Timeout for waiting (seconds) | 60 |
| `pattern` | Glob filter (`*` / `?` / `[seq]`), continues waiting if not matched | None |
| `regex` | Regular expression filter (must match both `pattern` and `regex` if both provided), continues waiting if not matched | None |
| `validator` | Validation function (receives Event, returns bool), continues waiting if failed | None |
| `callback` | Callback when reply is received (alternative to returning values) | None |
| `method` | Method for sending the prompt | "Text" |
| `session` | **Session-level waiting**: Any reply from anyone in the same session (group/channel) can match | False |

```python
# Only accepts numeric amounts, otherwise continues waiting
reply = await event.wait_reply("Please enter the amount:", regex=r"\d+\s*元", timeout=30)

# Session-level waiting: In group collaboration scenarios, any group member's reply can match
reply = await event.wait_reply(session=True, prompt="Which expert can help answer this?")
```

### The Boundary Between Waiting and Commands (Command Bypass)

During waiting, if a message containing a **registered command** (e.g., `/cancel`) is received, it is by default passed to the command dispatcher and not consumed as a reply (configuration item `ErisPulse.event.wait_reply.cmdpass`, if `True` it reverses — all messages are treated as replies). The text matching criterion is consistent with the command dispatcher: `alt_message` is prioritized, and if missing, falls back to message segment concatenation (effective for pure message segment adapters since 2.10.1).

### When Does Waiting Get Cancelled

Waiting is no longer "only waiting until timeout" — the following situations will **immediately terminate** the waiting (causing `wait_reply` to return `None`), rather than letting the caller wait until timeout:

| Trigger | Cancellation Reason (`InteractionCancelled.reason`) | Description |
|---------|----------------------------------------------------|-------------|
| Module owner is unloaded / disabled | `owner_unload` | Ownership cleanup: whoever registered the wait is cancelled when the owner disappears |
| Adapter shutdown / restart | `platform_stop` | All waits suspended by this platform are cancelled |
| New wait / lease replaces in the same session | `conflict` | See "Session Arbitration" below |
| Replier is blacklisted / owner module is unbound | `revoked` | Reply match **permission recheck**: scope identity dimension + module dimension |
| User reply matches | — | Normal path, returns reply event |

The underlying exception is `InteractionCancelled` (part of the `InteractionError` exception hierarchy), and `wait_reply` has converted it to return `None`. Callers needing the reason can directly use the low-level API `sdk.interaction.register()`.

### Complete Matching Chain for Reply Events

When a reply message arrives, the interaction manager performs the following sequential checks (executed **before** command matching, prioritizing conversation continuity — even if the message has been claimed by a higher-priority processor, the suspended conversation can still complete):

```
Session key match (exact user dimension → session-level fallback)
  → pattern / regex text filtering (continues waiting if not matched)
  → validator check (continues waiting if failed)
  → permission recheck (scope identity dimension + owner module dimension, fails to terminate waiting)
  → wake up waiting party + claim event (mark_processed)
```

## Declarative Multi-turn: `.got()` Chain (2.11+)

`@command` returns a **multi-turn control proxy**, declaring collection steps sequentially using `.got()`—steps receive collected values by parameter name (including command entry parameters), and types are automatically parsed according to `type=` or annotations. Underneath, it compiles into a Conversation: each step is a branch, automatic checkpoint saving, and **user replies resume from the saved step after restart** (the recovery factory is automatically registered during decoration and unregistered with module unload).

```python
@command("weather")
async def weather(event):
    pass  # Entry: the prompt of the first .got is automatically sent, no manual question needed

@weather.got("city", prompt="Please directly reply with the city name")
async def weather_city(event, city: str):
    await event.reply(f"{city}: Sunny, 25℃")

@weather.got("days", prompt="How many days to forecast?", type=int, retry_prompt="Please enter a number")
async def weather_days(event, city: str, days: int):
    await event.reply(f"{city} future {days} days...")
```

### Parameter Description

| Parameter | Description |
|-----------|-------------|
| `name` | Collected value name (injected into subsequent step functions by parameter name; unique within the flow, duplicate declarations cause registration-time errors) |
| `prompt` | Question automatically sent when entering this step |
| `timeout` | Single-step waiting timeout (seconds or "90s" / "1h30m" duration string, default 60s) |
| `type` | Value type (`int` / `float` / `str`…; if parsing fails, `retry_prompt` is automatically resent, up to `max_retries` times) |
| `validator` / `pattern` / `regex` | Reply filtering and validation (semantically consistent with [`wait_reply`](#waiting-for-replywait_reply)) |
| `session` | Session-level waiting (anyone in the same session can match) |
| `cmdpass` | Command pass three-state (default `/cancel` and other commands execute normally during waiting) |

### Semantics and Boundaries

- **Any step timeout / interruption → entire flow ends** and checkpoints are cleared (consistent with `wait_reply` semantics); intermediate results can be output at any time within step functions using `event.reply(...)`
- **Only one suspended interaction per user at a time**—the second flow's waiting will replace the previous one (`InteractionCancelled("conflict")`); for mutual exclusion prompts, please use [Session Lease](#session-mutual-exclusionacquire--hold--get_owner_of)
- Collected values exist only within the flow; for complex state that needs to be carried across restarts, use [Conversation](conversation.md) directly (`context` + `branch/goto` + manual checkpoint)
- `@command` returns a proxy object: calling behavior, `__name__`, docstring, and custom attributes are identical to the original function; `command.unregister(代理)` automatically unpacks

## Session Timers: remind / escalate

Turn "timeout" from a return value into a compositional primitive. Timers are attached to interactive sessions and automatically canceled with module unload or adapter shutdown, with a single session active remind limit of 5.

### remind: Gentle Reminder if No Reply

```python
@command("ticket")
async def ticket_command(event):
    await event.reply("The ticket has been submitted, the result will be notified here")
    # Remind gently after 5 minutes of no reply; any user reply automatically cancels it
    event.remind(300, "Are you still there? We will notify you as soon as there is a result")
    reply = await event.wait_reply(timeout=3600)
    ...
```

- `event.remind(delay, text=None, *, callback=None)`: Sends `text` (or executes `callback(event)`, supporting synchronous/asynchronous) to the current session upon expiration. **Mandatory check**: `text` and `callback` must be chosen exclusively (neither raises `ValueError`)
- Returns a `Reminder` handle: `reminder.cancel()` manually cancels, `reminder.expired` queries status
- Automatically cancels upon user reply in the session—this is the "reminder" semantics: reminders only appear when the user is silent
- Also available within `Conversation`: `conv.remind(120, "Are you still considering?")`

### escalate: Guaranteed Escalation at Deadline

```python
event.escalate(1800, lambda e: notify_master(f"Ticket not processed for 30 minutes: {event.get_command_args()}"))
```

The only difference from `remind` is that it is **not canceled by user reply**—escalation actions (notifying the master, transferring to human) are a "guaranteed timeout" promise, canceled only by manual `cancel()` / module unload / adapter shutdown.

| | `remind` | `escalate` |
|---|---|---|
| Expiration Behavior | Send text / execute callback | Execute callback |
| User Reply | **Automatically canceled** | Unaffected |
| Ownership Cleanup (Unload / Close Platform) | Canceled | Canceled |
| Single Session Limit | 5 | Unlimited (canceled by ownership cleanup as fallback) |

## Multi-Way Waiting: expect + select

**In one sentence**: `expect` only describes the expectation without registering any waiting, while `select` suspends multiple expectations at once, returning `(index, reply event)` as soon as any one matches, and automatically cleans up unmatched ones.

Suspend multiple expectations at once, **first come, first served**—typical scenarios: waiting for an admin approval while also waiting for a user to withdraw, or multi-person collaborative voting.

```python
which, reply = await event.select(
    event.expect(pattern="同意*", user="10001"),
    event.expect(pattern="拒绝*", user="10002"),
    event.expect(validator=lambda e: e.get_text() == "搁置", session=True),
    timeout=60,
)
if which is None:
    await event.reply("60 秒内未收到任何审批结果")
elif which == 0:
    await event.reply("已同意")
elif which == 1:
    await event.reply("已拒绝")
```

- `event.expect(...)` constructs an **expectation description** (without registering any waiting): supports `pattern` / `regex` / `validator` / `user` (limit reply sender) / `session` (anyone can reply)
- `event.select(*expectations, timeout=60)`: registers all expectations uniformly → returns `(index, reply event)` as soon as any one matches → unmet expectations are automatically canceled; returns `(None, None)` if all timeout. **Mandatory validation**: at least one expectation must be provided, otherwise a `ValueError` is thrown
- The matched event is marked as processed by the framework (`mark_processed`), so it won't be consumed again by other handlers

{!--< tips >!--}
Compared to manually orchestrating `asyncio.wait` in multi-threading: automatically cleans up unmet expectations, automatically acknowledges matched events, and all permission checks and cleanup are automatically handled—no need to manage any Future yourself.
{!--< /tips >!--}

> [!NOTE]
> Starting from 2.10.1, `select` is a **collective waiting**: all expectations are merged into a single entry + custom matching logic, and multiple paths with the same key (e.g., two different patterns for the same user) no longer cancel each other out; the first matched path returns. The matching criterion for reply text is `alt_message` priority + message segment fallback (consistent with command dispatching).
>
> Boundary clarification: `event.wait_for(...)` is directly attached to the adapter event bus, **not passing** through middleware and `detail_type` condition filtering (identity access is handled at the dispatch entry). For complete pipeline waiting, use `wait_reply` / `select`.

## Session Mutual Exclusion: acquire / hold / get_owner_of

Ownership moves from "resources" to "session"—"who is currently occupying this user" becomes a first-class query.

```python
# Query: who is currently interacting in this session? (Returns None if idle)
owner = sdk.interaction.get_owner_of(event)
if owner and owner != "MyModule":
    return  # Another module is already in conversation, avoid interruption

# Mutual exclusion lease: exclusively occupy the session (deny policy, returns None if occupied)
lease = sdk.interaction.acquire(event)          # Default TTL 1 hour, can pass ttl=
if lease is None:
    return  # Already occupied
try:
    ...  # Exclusive interaction
finally:
    lease.release()
```

Context manager form (throws `SessionOccupiedError` on failure):

```python
with sdk.interaction.hold(event) as lease:
    ...  # Lease automatically released on exit
```

Leases support `renew(ttl)` renewal; TTL is lazily expired—the expired lease is automatically cleaned up on next access.

`Conversation.resume()` automatically acquires the lease when resuming a conversation (see [Conversation Multi-turn Dialogue](conversation.md)'s "resume takes over")—the resumed conversation naturally holds the session, and other modules cannot intervene.

## Session Inbox: event.history

> Retention policy (7 days / maximum number of entries) and runtime override API, risks, and audit are covered in the [Session Inbox](transcript.md) special topic.

Unified record of recent message streams per session (both user and bot), serving as a **shared fact base** for AI context, anti-repetition, and behavioral analysis modules—modules no longer store history individually.

```python
messages = await event.history(20)   # Last 20 messages in the current session, ascending order
for m in messages:
    print(m["role"], ":", m["text"])  # role: "user" / "bot"
```

- Automatic recording: inbound messages (role=user) + bot outbound text (role=bot)
- Storage: separate SQLite table, retention policy = per session limit (default 50) + global TTL (default 7 days)
- Writing method: memory buffer + background batch persistence (delay up to 1 second), query interface automatically merges un-persisted buffer rows—reading your own writes in the same process is unaffected; normal exit (`sdk.uninit` / process exit) automatically flushes. **Hard crash / forced kill may lose recent about 1 second of records**: this base is positioned as a recent context cache, not suitable for audit-level persistence
- Configuration: `ErisPulse.transcript = {enabled = true, max_per_session = 50, ttl_hours = 168}`
- Manager API: `sdk.transcript.append() / get() / clear()`, `aflush()` / `flush()` manually flush

## Message Transaction: message_tx

All outbound sends within a transaction are automatically recorded in the ledger; **on abnormal exit, already-sent messages are automatically recalled in reverse order**
(skipped if the adapter does not implement `delete_message`, while the ledger is still recorded normally).

```python
async with event.message_tx():
    await event.reply("Processing, please wait")
    result = await do_something()          # exception raised here →
    await event.reply(f"Done: {result}")   # the previous "Processing" message is automatically recalled
```

Sends outside the transaction are not recorded (zero overhead); within the transaction, the receipt ledger can be read at any time. Typical use cases are **self-deleting bots**
(scheduling a delayed recall immediately upon sending) and send auditing:

```python
import asyncio
from ErisPulse.runtime import get_send_receipts

async def delayed_delete(adapter, message_id: str, delay: float):
    await asyncio.sleep(delay)
    await adapter.delete_message(message_id)

async with event.message_tx():
    await event.reply("Temporary notice")
    for r in get_send_receipts() or []:
        # each receipt contains platform / bot_id / message_id / trace_id
        asyncio.create_task(delayed_delete(adapter, r["message_id"], 30))
```

Receipt reading is **transaction-scoped**: it returns a non-`None` value only within a `message_tx()` transaction,
and is always `None` outside; to capture all outbound messages (including those outside transactions), use the `message.sending/sent`
hooks (see the `trace_id` field in [Link Tracing](#link-tracing-trace-id)).

## Trace ID

Each inbound event automatically receives a trace ID (reusing `event["id"], generating one if missing), which is carried through:

- Handler context (`get_current_trace_id()` to read)
- Outbound sends (`[Send]` log line appends `[trace:...]`, `message.sending/sent` hooks have `trace_id` field)
- Lifecycle hook data (dict automatically adds `_trace_id`)
- Directed events (`lifecycle.emit(..., to=...)`) and message transaction receipts

When a message is processed by multiple modules, the same ID can be used to link the entire chain (logging / slow query / audit).

## Relationship with Other Systems

- **Ownership**: Waiting / leases / timers all record owner, and are reclaimed on unload (see [Ownership System](ownership.md))
- **Scope**: Reply match checks identity + module dimension; cross-module audit goes through outbound dimension (see [Scope](scope.md))
- **Conversation**: Multi-turn dialogue is a branch state machine above interactive sessions (see [Conversation](conversation.md)), and its waiting also enjoys all cancellation / recheck / ownership semantics in this page



### 跨事件聚合与会话串行




### 模块间通信

# Inter-Module Communication

> [!TIP]
> **When to read this**: When you need cross-module calls (RPC), service contracts, directed events, or cold-start replay. Skip if not needed, as it won't affect the usage of other features.

> **After reading, you will know**: The selection mnemonic for the three-layer communication model (RPC / directed events / broadcast), `meta.services` service contracts and service directory, outbound audit configuration, lazy wake-up, and cold-start replay.
>
> **This section does not cover**: The registration / triggering / priority mechanism of the lifecycle event system itself (see [Lifecycle Management](lifecycle.md)); lazy loading configuration and `activate_on` declaration (see [Lazy Loading System](lazy-loading.md)).

> [!NOTE]
> This chapter requires ErisPulse **2.8.0+**.

ErisPulse's modules have a **three-layer communication model**, arranged from "point-to-point → directed → broadcast":

| Layer | API | Semantics | Typical Scenarios |
|---|---|---|---|
| **RPC** | `await sdk.module.call("Chat", "get_history", ...)` | Point-to-point request-response with contract / audit / timeout | Invoking capabilities of another module (e.g., fetching history, translation, refund) |
| **Directed Events** | `await lifecycle.emit("message_received", {...}, to="Chat")` | Distributed only to lifecycle hooks registered by the specified module | Upstream state change notification to downstream (e.g., "a new message was received") |
| **Broadcast** | `await lifecycle.emit("config.updated", {...})` | Framework-wide lifecycle events | Hot configuration updates, module up/down events |

{!--< tips >!--}
Selection Mnemonic: **Use `call` when you need a return value, use `emit(..., to=...)` to notify a specific module's hooks, and use `emit(...)` to notify everyone.**
{!--< /tips >!--}

## RPC: module.call

```python
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

Difference from direct attribute access `sdk.module.Chat.get_history(...)` (unchanged):

| | `module.call()` | Direct attribute access |
|---|---|---|
| Target not registered / enabled | Throws `ModuleNotAvailableError` | Throws `AttributeError` |
| Lazy-loaded module | **Automatically wakes up** (event-driven modules use activation lock) | Async initialization throws RuntimeError |
| `current_owner` | Attributed to the **target module** (its internal wait_reply / send / logs are correctly attributed) | Maintains caller |
| Timeout | Default 30 seconds (`timeout=` overrides, None means no timeout) | None |
| Scope audit | Caller passes through outbound gate `actions.<caller>.call` | None |
| Contract validation | `meta.services` whitelist | None |

### Exception Hierarchy

```
ModuleError                      # Base class for module system exceptions
└── ModuleCallError              # Base class for cross-module calls (includes module / method attributes)
    ├── ModuleNotAvailableError  # Target not registered / enabled / activation failed
    ├── ServiceNotProvidedError  # Method not in services whitelist / private method / does not exist
    └── ModuleCallTimeoutError   # Coroutine method timeout
```

All are part of the `ErisPulseError` hierarchy, and can be caught via `from ErisPulse.Core import ModuleCallError`.

## Service Contract: meta.services

The service provider declares the whitelist of services offered externally in `get_meta()` (symmetrical to the `commands` field):

```python
from ErisPulse.Core.Bases import BaseModule, ModuleMeta

class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="Chat",
            services=[
                "get_history",                                       # Simple form
                {"name": "translate", "description": "Translate text into a specified language"},  # With description
            ],
        )

    async def get_history(self, session_id, n=20): ...
    async def translate(self, text, target_lang): ...
    def _internal_helper(self): ...   # Methods with leading underscore are always prohibited from external calls
```

**By default, services are invisible to developers**:

- If `services` is not declared → all **public** methods are naturally callable via `module.call()` (consistent with direct attribute access),
  no declaration is required
- After declaration → the scope is restricted to the whitelist, calling outside the whitelist raises `ServiceNotProvidedError`—used to mark
  "these methods are the ones promised externally"
- The main control authority lies with the user: `scope.actions` configuration determines "who can call whom" (see audit below),
  the module author's `services` is only a service declaration, and the two layers are independent

**Service Descriptions**: Provide human- or AI-readable descriptions for each service—leave empty if not needed,
the description is automatically taken from the **first line of the method's docstring** (the framework already requires docstring style):

```python
async def translate(self, text, target_lang):
    """Translate text into a specified language"""    # ← This line automatically becomes the service description
    ...
```

**Parameter Hints**: The caller (especially AI agents) needs to know the meaning of each parameter. Leave empty if not needed,
hints are automatically taken from the **`:param:` lines** in the method's docstring:

```python
async def render_card(self, html, width=800, height=0):
    """Render HTML into an image file

    :param html: HTML text to render          ← Automatically becomes the parameter hint
    :param width: Canvas width in pixels, 0 for adaptive to content
    :param height: Canvas height in pixels, 0 for adaptive to content
    """
```

For fine-grained control (overriding docstring or multi-language support), use the dict form to declare `description` and `parameters`
(both support i18n dictionaries; `parameters` are merged with the docstring **by parameter**, explicit declaration within a single parameter takes precedence,
parameters declared that do not exist in the signature are filtered):

```python
services=[
    {"name": "translate", "description": "Translate text into a specified language"},
    {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "Summarize conversation"}},
    {
        "name": "render_card",
        "description": "Render HTML into an image file",
        "parameters": {"html": "HTML text", "width": "Width in pixels, 0 for adaptive"},
    },
]
```

## Service Directory: services()

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': 'Translate text into the specified language',
#            'parameters': {'session_id': 'Session ID', 'n': 'Number of entries to return'}}]}

sdk.module.services("Chat")   # Query only a specific module
```

- Only modules that explicitly declare `meta.services` are listed (modules without declaration do not appear in the directory)
- Each service includes a method signature string (extracted via `inspect.signature`), description text, and parameter hints
- **Lazily loaded modules are also included in the directory** (service discovery occurs before loading) — the caller can decide whether to `call()` to activate the target module
- Modules are also included in the topology: each entry in `sdk.module.get_topology()` contains a `services` field

{!--< tips >!--}
**MCP Roadmap**: The service directory (name + signature + description + parameter hints) naturally forms the shape of an MCP tool — each service becomes ``{"name", "description", "parameters"}``. In the future, the framework could directly expose ``services()`` as an MCP server endpoint, allowing AI to discover and invoke module capabilities; ``scope.actions.call`` auditing naturally becomes a security gate for AI calls.
{!--< /tips >!--}

## Outbound Audit: Who Can Call Whom

Each `module.call()` passes through the scope outbound gate as the **caller module**:

```toml
[ErisPulse.scope.actions.CallerModule.call]
deny = ["Chat.get_history"]        # Deny CallerModule from calling Chat's get_history
# allow = ["Chat.get_*"]           # Or whitelist: only allow calling Chat's get-* services
```

- `name` format is `<target module>.<method name>`, supporting exact / glob / `re:` regex
- Framework-level calls (without owner context, e.g., startup scripts) are not subject to audit constraints
- Denied calls throw `ModuleCallError` (TRACE log `core.module.call_denied`)

See [Scope (scope)](scope.md) for configuration details on the outbound dimension.

## Directed Events: lifecycle.emit with to parameter

Lifecycle events support directed propagation: when `to` specifies the target owner (owner), the event is only delivered to hooks registered by that owner (modules automatically register hooks in `on_load` and record the owner). Other modules and wildcard `*` handlers do not receive the event.

```python
from ErisPulse.Core.lifecycle import lifecycle

# Emitter: event is only delivered to hooks registered by Chat module
await lifecycle.emit("message_received", {"text": "hi", "from": "u1"}, to="Chat")

# Subscriber (inside Chat module): register same-name hook, owner is automatically recorded during registration
@lifecycle.on("message_received")
async def on_message_received(data): ...

@lifecycle.on("message")          # Point prefix also works (filtered by owner)
async def on_any(data): ...
```

Semantic details:

- If the target owner has no registered hooks → the event is **silently discarded** (does not send to non-existent places), use `lifecycle.has_handlers("message_received")` to probe in advance
- When `data` is a dict, it automatically carries `_trace_id` (without overriding existing values), integrating with full-chain tracing
- Broadcast and directed events share the same hook registration: `emit(...)` without `to` broadcasts to the entire framework, while with `to` the same event is only visible to the target module
- `emit_sync` / `submit_event` (compatibility API) also support `to=` parameter

> [!NOTE]
> Directed events are lightweight notifications, **do not perform target validation or lazy activation**; for target existence validation, contract audit, or return values, switch to [RPC: module.call](#rpcmodulecall).

## Lazy Loading and Invocation

`module.call()` transparently activates lazy-loaded modules:

- Event-driven lazy modules (`activate_on` declared) → Use activation lock `_activate()`, stub automatically unregisters after activation
- Regular lazy modules → Synchronous initialization or standard loading path (idempotent)
- Activation failure → `ModuleNotAvailableError`

That is: **the caller does not need to care whether the target module is loaded** and does not need to wait for it to be activated.

Directed events (`lifecycle.emit(..., to=...)`) do not perform lazy activation—target not loaded means no hooks, event silently discarded; use `module.call()` if you need to ensure delivery.

## Cold Start Replay

A newly installed / restarted module missed some chat messages—`get_load_strategy(replay=...)` allows the framework to replay the most recent messages from the session inbox to the module itself after it is ready:

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyAIModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=False,
            priority=100,
            replay="5m",        # Replay the last 5 minutes ("1h" / "300" seconds are also valid)
        )

    async def on_load(self, event):
        @message.on_message()
        async def handle(e):
            if e.get("replayed"):
                # Synthetic event: only supplement context, do not trigger side effects like sending
                ...
```

Semantic details:

- The data source is the [session inbox](interaction.md#session-inbox-eventhistory) (`sdk.transcript.recent()`), executed in the background after module loading, without blocking startup
- Synthetic events carry the `replayed: True` flag, along with complete `platform / detail_type / user_id / alt_message`, and are **only distributed to the module's own handlers**—other modules are unaffected by the replay
- If the inbox is not enabled / no records exist / the replay duration is invalid (`replay_invalid` warning), it is silently skipped

## Event Idempotency Deduplication

After platform websocket reconnection, the same event (with the same `event["id"]`) is often re-sent—event distribution entry deduplicates by id (capacity 4096), so the same id event is only distributed once.

```toml
[ErisPulse.framework]
event_dedupe = true   # Default on; turn off for test environments with fixed id synthetic events
```

The deduplication cache is automatically reset when adapters **register** (start of new connection lifecycle).



### MessageBuilder 详解

# MessageBuilder Detailed Explanation

> [!TIP]
> **When to read this**: When constructing complex/multi-segment messages. Skip if not needed, as it won't affect the use of other features.

`MessageBuilder` is a OneBot12 standard message segment builder provided by ErisPulse, used to construct structured message content, and is used in conjunction with `Send.Raw_ob12()`.

## Import Methods

`MessageBuilder` supports the following two import methods (both have the same effect; the first is recommended):

```python
from ErisPulse.Core.Event import MessageBuilder        # Recommended, import via package export
from ErisPulse.Core.Event.message_builder import MessageBuilder  # Directly import the module
```

## Dual Mode Mechanism

The `MessageBuilder` provides two usage modes, implemented through Python's descriptor mechanism (`__get__`), achieving different behaviors at the class and instance levels: when methods are called through the class, `__get__` returns the execution result of the static method; when called through an instance, it returns `self` to support method chaining.

### Chaining Mode (Instance)

Use by instantiating `MessageBuilder()`. Each method returns `self`, supporting method chaining, and finally use `.build()` to obtain the message segment list:

```python
from ErisPulse.Core.Event.message_builder import MessageBuilder

segments = (
    MessageBuilder()
    .text("Hello!")
    .image("https://example.com/photo.jpg")
    .build()
)
# [
#     {"type": "text", "data": {"text": "Hello!"}},
#     {"type": "image", "data": {"file": "https://example.com/photo.jpg"}}
# ]
```

### Quick Build Mode (Static)

Call methods directly through the class. Each method directly returns a list of message segments, suitable for single-segment messages:

```python
# Directly returns list[dict], no need for .build()
segments = MessageBuilder.text("Hello!")
# [{"type": "text", "data": {"text": "Hello!"}}]
```

## Message Segment Types

| Method | Type | Data Parameters | Description |
|------|------|---------|------|
| `text(text)` | text | `text` | Text message |
| `image(file)` | image | `file` | Image message |
| `audio(file)` | audio | `file` | Audio message |
| `video(file)` | video | `file` | Video message |
| `file(file, filename?)` | file | `file`, `filename` | File message |
| `mention(user_id, user_name?)` | mention | `user_id`, `user_name` | @Mention a user |
| `at(user_id, user_name?)` | mention | `user_id`, `user_name` | Alias of `mention` |
| `reply(message_id)` | reply | `message_id` | Reply to a message |
| `at_all()` | mention_all | - | @All members |
| `custom(type, data)` | Custom | Custom | Custom message segment |

## Using with Send

The constructed list of message segments is sent using `Send.Raw_ob12()`:

```python
from ErisPulse import sdk
from ErisPulse.Core.Event.message_builder import MessageBuilder

# Build and send using chaining
segments = (
    MessageBuilder()
    .mention("user123", "Zhang San")
    .text(" Please check this image")
    .image("https://example.com/photo.jpg")
    .build()
)
await sdk.adapter.myplatform.Send.To("group", "group456").Raw_ob12(segments)
```

### Replying with Event

```python
from ErisPulse.Core.Event import command

@command("report")
async def report_handler(event):
    await event.reply_ob12(
        MessageBuilder()
        .text("📊 Daily Report Summary\n")
        .text("Tasks completed today: 5\n")
        .text("Tasks in progress: 3")
        .build()
    )
```

## Utility Methods

### copy()

Creates a copy of the current builder, allowing multiple message variants to be created based on the same base content:

```python
base = MessageBuilder().text("Base content").mention("admin")

# Build different messages based on the same prefix
msg1 = base.copy().text(" Variant A").build()
msg2 = base.copy().text(" Variant B").image("img.jpg").build()
```

### clear()

Clears previously added message segments, allowing reuse of the same builder:

```python
builder = MessageBuilder()

for user_id in ["user1", "user2", "user3"]:
    builder.clear()
    msg = builder.mention(user_id).text(" Hello!").build()
    await adapter.Send.To("user", user_id).Raw_ob12(msg)
```

### len() / bool()

```python
builder = MessageBuilder()
print(bool(builder))   # False

builder.text("Hello")
print(len(builder))    # 1
print(bool(builder))   # True
```

## Custom Message Segments

Use the `custom()` method to add platform-specific message segments:

```python
# Add platform-specific message segments
segments = (
    MessageBuilder()
    .text("Please fill out the form:")
    .custom("yunhu_form", {"form_id": "12345"})
    .build()
)
```

> Custom message segments are only effective in the corresponding platform adapter; other adapters will ignore unrecognized message segments.

## Complete Examples

### Multi-element Message

```python
segments = (
    MessageBuilder()
    .reply(event.get_id())                    # Reply to the original message
    .mention(event.get_user_id())             # @ sender
    .text(" This is your query result:\n")    # Text
    .image("https://example.com/chart.png")   # Image
    .text("\nSee the attachment for detailed data:")
    .file("https://example.com/data.csv", filename="data.csv")
    .build()
)
await event.reply_ob12(segments)
```

### Static Factory + Chain Mixing

```python
# Quickly build a single-segment message
simple_msg = MessageBuilder.text("Simple text")

# Chain-build a complex message
complex_msg = (
    MessageBuilder()
    .at_all()
    .text(" 📢 Announcement:")
    .text("Meeting at 3 PM today")
    .build()
)
```



### 网络客户端

# Network Client

> [!TIP]
> **When to read this**: When you need outbound HTTP / WebSocket / SSE requests. Skip if not needed, as it does not affect the use of other features.

ErisPulse provides a unified network client that aggregates HTTP requests, WebSocket connections, SSE event streams, and connection pool management. The client's public interface (responses, messages, events, header maps, exception families) consists of ErisPulse-native abstract types (backend-agnostic). Modules and adapters **must** prefer using this client over importing third-party HTTP libraries directly; the current internal implementation is based on aiohttp, with the underlying object exposed only through the `raw` escape hatch.

## Overview

The main features of the network client are:

- **Unified Interface**: Provides `get` / `post` / `put` / `delete` / `patch` / `request` methods
- **WebSocket Client**: Establishes a client WebSocket connection via `ws_connect`, producing a native `WSMessage`
- **SSE Client**: Establishes a `text/event-stream` long connection via `sse`, incrementally parsing into a native `SseEvent`
- **Automatic Logging**: All requests are automatically logged and tracked for statistics
- **Lifecycle Integration**: Each request triggers a `client.request` lifecycle event; WebSocket connections trigger `client.ws.connect` events
- **Retry Support**: Configurable automatic retry count and interval
- **Timeout Control**: Independent connection and request timeouts
- **Connection Pool Reuse**: Built-in HTTP session connection pool management (currently based on aiohttp)
- **Exception System**: Underlying request library exceptions are automatically converted to ErisPulse exceptions (`ClientError` hierarchy)

## Quick Start

### HTTP Requests

```python
from ErisPulse.Core import client

# GET request
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST request
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket Connection

```python
from ErisPulse import client   # Root import from 2.10+ (deep path ErisPulse.Core.client still compatible)

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### Outbound Connections Auto-Registered to Pool (2.10+)

Connections established via `ws_connect` are **automatically registered** into the framework connection pool (set `track=False` to disable):
They can be viewed via `connections.list(owner=...)` and broadcasted to; connections are automatically unregistered when closed or disconnected remotely;
**On module unload / adapter stop, the framework will close all outbound connections under its name**, preventing leaks.

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # Registered: connection id and owner

# When the owner context is unavailable (e.g., tool thread callback), explicitly specify the owner for automatic cleanup on unload:
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

See [Connection Pool and Broadcasting](connections.md).

## HttpResponse

All request methods return an `HttpResponse` object, with public access surfaces as ErisPulse-native types:

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP status code (e.g., 200, 404)
resp.reason       # str | None - status description (e.g., "OK")
resp.headers      # HttpHeaders - read-only, case-insensitive header mapping
resp.content      # bytes - raw response body (pre-read and cached)
resp.content_type # str | None - Content-Type
resp.charset      # str | None - character encoding
resp.url          # str - final URL (may change due to redirects)
resp.raw          # Underlying native response object (escape hatch, not stable contract)

# Standard read surfaces
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # parsed JSON
text = await resp.text("gbk")  # specify encoding
```

**Standard Surfaces vs. Escape Hatch**:

- **Standard Surfaces**: `status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` and `read()` / `text()` / `json()`. Here, `headers` is an ErisPulse-native read-only case-insensitive mapping (supports `headers["Content-Type"]`, `in`, `.get()`), `url` is a string, and `content` is `bytes`; business code does not interact with the underlying library types.
- **Escape Hatch**: `raw` retains the underlying native response object (escape hatch, not a stable contract), used only when the abstract surface cannot express it; when the framework changes the backend implementation, the structure of `raw` may change destructively. `read()` / `text()` / `json()` and `content` are always the recommended access surfaces.

## Request Methods

### GET

```python
from ErisPulse.Core import client

resp = await client.get(
    "https://api.example.com/users",
    params={"page": "1", "limit": "10"},
    headers={"Authorization": "Bearer token"},
)
```

### POST

```python
from ErisPulse.Core import client

# JSON request body
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# Form request body
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# Raw data
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# File upload (using files parameter, no need to import underlying request library)
# Format: {field name: file object/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "Avatar"},            # Optional: include regular form fields
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# Simplified syntax: directly pass file objects
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# Upload in-memory data directly (no need to write to disk)
import io

resp = await client.post(
    "https://api.example.com/upload",
    files={"file": ("data.txt", io.BytesIO(b"file content"), "text/plain")},
)
```

### PUT / DELETE / PATCH

```python
from ErisPulse.Core import client

resp = await client.put("https://api.example.com/users/1", json={"name": "Bob"})
resp = await client.delete("https://api.example.com/users/1")
resp = await client.patch("https://api.example.com/users/1", json={"age": 31})
```

### Generic request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## Parameter Descriptions

### HTTP Request Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `url` | `str` | Request URL |
| `params` | `dict[str, str]` | Query parameters (optional) |
| `headers` | `dict[str, str]` | Additional request headers (optional) |
| `data` | `Any` | Request body (form or raw data) (optional) |
| `json` | `Any` | JSON request body (optional) |
| `files` | `dict[str, Any]` | File upload fields (optional, automatically builds multipart/form-data) |
| `timeout` | `float` | Timeout for this request (seconds) (optional, overrides default) |
| `max_retries` | `int` | Maximum number of retries for this request (optional, overrides default) |

### ws_connect Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `url` | `str` | WebSocket server URL |
| `headers` | `dict[str, str]` | Additional request headers (optional) |
| `heartbeat` | `float` | Heartbeat interval in seconds (optional) |

## Timeouts and Retries

```python
from ErisPulse.Core import Client

# Create a client with custom timeouts
client = Client(
    timeout=60,           # Total request timeout 60s
    connect_timeout=5,    # Connection timeout 5s
    max_retries=3,        # Retry failed requests 3 times
    retry_delay=2,        # Retry interval 2s
)

# Override timeout for a single request
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> The client class was renamed to `Client` starting from 2.8.0 (`sdk.client` property name remains unchanged); the old name `HttpClient` is retained as a compatibility alias, so old code does not need modification.

## Custom Default Headers

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## Request Statistics

```python
from ErisPulse.Core import client

# View statistics
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# Reset statistics
client.reset_stats()
```

## Lifecycle Events

### HTTP Request Events

Each request triggers a `client.request` event after completion, which can be used for monitoring:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket Connection Events

Each WebSocket connection triggers a `client.ws.connect` event after establishment:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS Connection: {event_data['url']}")
```

## Context Management

```python
# As a context manager, automatically closes the session
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket Client

Establish a WebSocket client connection via `client.ws_connect()`, returning a `ClientWebSocket` object. The client and server WebSocket share the same `WebSocketConnectionBase` base class, with identical send/receive/iter interfaces; the client's public surfaces are all ErisPulse-native types (`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` semantics), with the underlying object exposed only through the `raw` escape hatch.

### Basic Usage

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### Receiving Messages

#### High-Level Methods (Recommended)

Automatically filter message types, and raise `WebSocketDisconnect` (part of the `ClientError` family) on disconnection:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# Single message receive
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# Iterate messages (automatically stops on disconnection)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### Low-Level Methods

Use `receive()` and `iter_messages()` to handle raw message types, distinguishing `text` / `bytes` / `close` / `error`:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# Single message receive
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# Iterate raw messages (stops on CLOSE/ERROR)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"Text: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"Binary: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"Close: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` is a unified WebSocket message type, independent of the underlying library:

| Property | Type | Description |
|----------|------|-------------|
| `type` | `str` | Message type: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR` (alias `WSMessage.BINARY` for `BYTES`) |
| `data` | `Any` | Text is `str`, binary is `bytes`, close is `None`, error is a description string |
| `close_code` | `int \| None` | Close code (only provided for `CLOSE` messages) |
| `reason` | `str \| None` | Close reason (only provided for `CLOSE` messages) |

### ClientWebSocket Properties

| Property | Type | Description |
|----------|------|-------------|
| `url` | `str` | Handshake request URL |
| `headers` | `HttpHeaders` | Handshake request headers (read-only case-insensitive mapping) |
| `closed` | `bool` | Whether the connection is closed |
| `close_code` | `int \| None` | Close code (unknown or not closed is `None`) |
| `raw` | `object` | Underlying native object (escape hatch, not a stable contract) |

### Lifecycle Hooks

Consistent with `server-side WebSocketConnection`, supports `on_disconnect` and `on_error` callbacks:

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"Connection disconnected: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"Connection error: {error}")
```

### Closing the Connection

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE Client

Establish a `text/event-stream` long connection via `client.sse()`, returning a `ClientSseStream`: both an async context manager and an async iterator, yielding `SseEvent` in order.

### Basic Usage

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### Reconnection on Disconnection

`last_event_id` is sent as the `Last-Event-ID` request header (if a header with the same name already exists, it is not overridden); `stream.last_event_id` records the last valid event ID from received events:

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` is a unified event model, independent of the underlying HTTP library:

| Property | Type | Description |
|----------|------|-------------|
| `event` | `str` | Event type, default `message` |
| `data` | `str` | Event data (multiple `data:` lines are concatenated with newlines) |
| `id` | `str \| None` | The value of the `id:` field in the current frame |
| `retry` | `int \| None` | The `retry:` reconnection interval (in milliseconds) for the current frame |

### Parsing and Lifecycle

- Supports LF / CRLF / CR line endings and cross-chunk line reassembly; byte input is incrementally decoded as UTF-8
- `data:` multiple lines are concatenated; comments/heartbeat lines (starting with `:`) are ignored; empty lines mark frame boundaries, and blocks without data are not distributed
- Non-2xx (>= 400) responses raise `HTTPStatusError`, transmission failures raise `ClientConnectionError` / `ClientTimeoutError` and other `ClientError` family exceptions
- Exiting `async with`, early `break`, leaving the context, or task cancellation will all close the underlying connection; `aclose()` is idempotent

## Exception System

ErisPulse defines a unified exception hierarchy, automatically converting underlying request library exceptions into ErisPulse exceptions for requests made via `sdk.client`.

> **Backward Compatibility**: Old modules/adapters that directly use the underlying library (currently aiohttp) are completely unaffected. Exception conversion only occurs when requests are made via `sdk.client`; code that directly uses the underlying library still catches its native exceptions; both approaches can coexist.
>
> **Backend Agnostic**: The client's public surfaces (HTTP response, WS message and connection properties, SSE event and stream) and exception system do not expose underlying library types; `raw` is the native object escape hatch. The current implementation is based on aiohttp, but the underlying request implementation can be replaced in the future while keeping the public contract unchanged.

### Exception Hierarchy

```
ErisPulseError
└── ClientError                  # Base class for all HTTP/WS/SSE client request exceptions
    ├── ClientConnectionError    # Connection failure (DNS resolution failure, connection refused, network unreachable)
    ├── ClientTimeoutError       # Connection timeout or request timeout
    ├── HTTPStatusError          # HTTP 4xx/5xx status code error
    └── WebSocketError           # Base class for WebSocket exceptions
        ├── WebSocketDisconnect  # WebSocket connection disconnected (common for client and server)
        └── WebSocketHandshakeError  # WebSocket handshake failed (status / url)
```

### Exception Handling

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import (
    ClientError,
    ClientConnectionError,
    ClientTimeoutError,
    HTTPStatusError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)

# HTTP request exception handling
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("Unable to connect to server")
except ClientTimeoutError:
    print("Request timed out")
except ClientError as e:
    print(f"Request failed: {e}")

# WebSocket exception handling
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"Connection disconnected: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"Handshake failed: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket error: {e}")
```

### Unified Exception Handling

Use `ClientError` to catch all HTTP/WS client request exceptions:

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"Client error: {e}")
```

### HTTPStatusError

When you need to check the status code after a request and raise an exception, you can manually use:

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## Usage in Adapters

Adapters can use the global client or create their own client instance to send platform API requests:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.Core.Bases.errors import ClientError

class MyAdapter(BaseAdapter):
    async def call_api(self, endpoint, **params):
        try:
            resp = await client.post(
                f"https://api.platform.com/{endpoint}",
                json=params,
                headers={"Authorization": f"Bearer {self.token}"},
            )
            return await resp.json()
        except ClientError as e:
            self.logger.error(f"API call failed: {e}")
            raise
```

> You can also use `from ErisPulse import sdk` to access `sdk.client`, which has the same effect.

## Best Practices

1. **Prefer the Global Client**: Use `from ErisPulse.Core import client` to get the global singleton, facilitating unified management and monitoring by the framework
2. **Use Client Standard Surfaces**: Use `text()` / `json()` / `content` and `headers` / `url` with native types to access responses; future backend changes require no code modification; use the `raw` escape hatch only when the abstract surface cannot express it
3. **Use ErisPulse Exception System**: When making requests via `sdk.client`, catch `ClientError` instead of underlying library exceptions to ensure code independence from specific HTTP libraries. Direct use of underlying libraries in old code is unaffected
4. **Set Timeouts Reasonably**: Set appropriate timeout times based on API response speed to avoid long blocking
5. **Use Retry Mechanism**: Enable retries for unstable APIs to improve reliability
6. **Monitor Request Statistics**: Use `sdk.client.stats` or `client.request` lifecycle events to monitor request status
7. **Use High-Level WebSocket Methods**: Prefer `iter_text` / `iter_json` and other high-level methods; use `iter_messages` only when distinguishing message types is needed; use only native types and `ClientError` family exceptions for WS/SSE public surfaces
8. **Use Async Context for SSE**: Manage lifecycle with `async with client.sse(url) as stream`, automatically releasing connections when exiting early or cancellation occurs



### SQL 查询构建器

# SQL Query Builder

> [!TIP]
> **When to read this**: When you need chainable SQL queries or want to customize the storage backend. Skip if not needed, as it won't affect other features.

The Storage module of ErisPulse provides a chainable query builder for generic SQL operations, supporting the creation, querying, updating, and deletion of custom tables.

## Architecture Design

```
Bases/storage.py                    Core/storage.py
┌─────────────────────┐             ┌──────────────────────────┐
│  BaseStorage (ABC)  │◄────────────│  StorageManager          │
│  BaseQueryBuilder   │             │  (backend dispatch:      │
│    (ABC)            │             │   sqlite/mysql/postgres) │
└─────────────────────┘             │  SQLiteQueryBuilder      │
                                    │  AlterTableBuilder       │
                                    └──────────────────────────┘
```

- `BaseStorage` / `BaseQueryBuilder` are abstract base classes that define unified interfaces; the framework includes built-in implementations for SQLite / MySQL / PostgreSQL (custom backends can be extended in the same way, see [Storage Backends](storage-backends.md)).
- `StorageManager` dispatches specific backends based on the `ErisPulse.storage.backend` configuration, defaulting to SQLite, with full backward compatibility.

## Importing

```python
from ErisPulse import sdk
# or
from ErisPulse.Core import storage

# ABC base classes (for type hinting or custom implementations)
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

## Table Management

### Creating a Table

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
    "age": "INTEGER DEFAULT 0",
    "email": "TEXT"
})
```

### Checking if a Table Exists

```python
if sdk.storage.HasTable("users"):
    print("users table exists")
```

### Dropping a Table

```python
sdk.storage.DropTable("users")
```

### Modifying Table Structure

```python
# Adding a column
sdk.storage.AlterTable("users").AddColumn("email", "TEXT").Execute()

# Renaming a table
sdk.storage.AlterTable("users").RenameTo("members").Execute()

# Chaining multiple operations
sdk.storage.AlterTable("users") \
    .AddColumn("phone", "TEXT") \
    .AddColumn("address", "TEXT") \
    .Execute()
```

## Chainable Queries

### Inserting Data

```python
# Single row insertion (pass a dictionary)
sdk.storage.Table("users").Insert({"name": "Alice", "age": 30}).Execute()

# Bulk insertion (pass a list of dictionaries)
sdk.storage.Table("users").InsertMulti([
    {"name": "Bob", "age": 25},
    {"name": "Charlie", "age": 35},
    {"name": "Dave", "age": 40}
]).Execute()
```

### Querying Data

> **Important**: `Select()` returns a `list[tuple]` (list of tuples), not a dictionary. You need to access values by column index.

```python
# Query all columns
rows = sdk.storage.Table("users").Select().Execute()
# rows: [(1, "Alice", 30), (2, "Bob", 25), ...]

# Query specific columns
rows = sdk.storage.Table("users").Select("name", "age").Execute()
# rows: [("Alice", 30), ("Bob", 25), ...]

# Access values by index
for row in rows:
    name = row[0]   # "Alice"
    age = row[1]    # 30
```

#### Converting Tuples to Dictionaries

It's recommended to use `ToDict()` directly in the chain; the SELECT result will automatically return as a list of dictionaries (column name → value):

```python
# ToDict chain: result is list[dict], column names are automatically taken from query metadata (SELECT * is also supported)
rows = sdk.storage.Table("users").Select("name", "age").ToDict().Execute()
# rows: [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}, ...]

for row in rows:
    print(row["name"], row["age"])

# ExecuteOne also works
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ToDict() \
    .ExecuteOne()
# row: {"name": "Alice", "age": 30} or None
```

> `ToDict()` is a chainable marker (returns self): chains without calling it maintain the original `list[tuple]` behavior, fully backward compatible; `copy()` preserves this marker.

Manual zip method (equivalent to ToDict, suitable for scenarios where the chain cannot be modified):

```python
columns = ["id", "name", "age"]
rows = sdk.storage.Table("users").Select(*columns).Execute()

# Method 1: zip in a loop
for row in rows:
    record = dict(zip(columns, row))
    print(record["name"], record["age"])

# Method 2: convert to a list of dictionaries at once
records = [dict(zip(columns, row)) for row in rows]
```

#### Getting a Single Record

```python
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ExecuteOne()

# row is a tuple or None
if row is not None:
    name = row[0]  # "Alice"
    age = row[1]   # 30
```

### Filtering Conditions

> `Where(condition, *params)` supports passing multiple parameters, corresponding to multiple `?` placeholders.

```python
# Single condition (one placeholder, one parameter)
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 18) \
    .Execute()

# Using multiple placeholders in one Where
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ? AND age < ?", 20, 40) \
    .Execute()

# Multiple Where calls (AND connected)
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 20) \
    .Where("age < ?", 40) \
    .Execute()
```

### Sorting and Pagination

```python
# Ascending order
rows = sdk.storage.Table("users").Select("name", "age") \
    .OrderBy("name") \
    .Execute()

# Descending order
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("age", desc=True) \
    .Execute()

# Pagination
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("id") \
    .Limit(10) \
    .Offset(20) \
    .Execute()
```

### Updating Data

```python
# Conditional update
sdk.storage.Table("users") \
    .Update({"age": 31}) \
    .Where("name = ?", "Alice") \
    .Execute()

# Full update
sdk.storage.Table("users") \
    .Update({"status": "active"}) \
    .Execute()
```

### Deleting Data

```python
# Conditional delete
sdk.storage.Table("users") \
    .Delete() \
    .Where("name = ?", "Bob") \
    .Execute()

# Full delete
sdk.storage.Table("users").Delete().Execute()
```

### Counting and Existence Check

```python
# Counting
count = sdk.storage.Table("users").Count()
count = sdk.storage.Table("users").Where("age > ?", 18).Count()

# Existence check
exists = sdk.storage.Table("users").Where("name = ?", "Alice").Exists()
```

## Reusing Query Conditions

Use `copy()` to deep copy the builder and reuse base conditions:

```python
base = sdk.storage.Table("users").Where("age > ?", 20)

# Query based on the same condition
rows = base.copy().Select("name").OrderBy("name").Limit(5).Execute()

# Count based on the same condition
count = base.copy().Count()

# Existence check based on the same condition
exists = base.copy().Where("name = ?", "Alice").Exists()
```

## Resetting the Builder

```python
builder = sdk.storage.Table("users").Select("name").Where("age > ?", 18)
builder.clear()

# Rebuild the query
builder.Select("name", "age").Where("name = ?", "Alice")
rows = builder.Execute()
```

## Using in Transactions

Chainable operations fully support transactions:

```python
# Commit transaction
async with sdk.storage.atransaction():
    sdk.storage.Table("users").Insert({"name": "Eve", "age": 22}).Execute()
    sdk.storage.Table("users").Update({"age": 23}).Where("name = ?", "Eve").Execute()

# Rollback example
try:
    async with sdk.storage.atransaction():
        sdk.storage.Table("users").Delete().Where("name = ?", "Alice").Execute()
        raise Exception("force rollback")
except Exception:
    pass
# Alice's record still exists
```

## Asynchronous Native APIs

Starting from version 2.8.0, the storage layer uses asynchronous operations as its native primary interface. All terminating methods have corresponding asynchronous versions with an `a` prefix. It is recommended to use asynchronous handlers (to avoid brief blocking of the event loop by the synchronous compatibility layer):

```python
# Asynchronous transaction
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", {"nested": True})

# Asynchronous chainable queries
rows = await sdk.storage.Table("users").Select("name", "age").ToDict().aExecute()
row = await sdk.storage.Table("users").Select("*").Where("id = ?", 1).aExecuteOne()
total = await sdk.storage.Table("users").Where("age > ?", 18).aCount()
exists = await sdk.storage.Table("users").Where("name = ?", "Alice").aExists()

# Asynchronous Key-Value (KV)
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()
```

| Synchronous (Compatibility Layer) | Asynchronous Native |
|------|------|
| `get` / `set` / `delete` | `aget` / `aset` / `adelete` |
| `get_all_keys` / `clear` | `aget_all_keys` / `aclear` |
| `get_multi` / `set_multi` / `delete_multi` | `aget_multi` / `aset_multi` / `adelete_multi` |
| `transaction()` | `atransaction()` |
| `CreateTable` / `DropTable` / `HasTable` | `aCreateTable` / `aDropTable` / `aHasTable` |
| `Execute` / `ExecuteOne` / `Count` / `Exists` | `aExecute` / `aExecuteOne` / `aCount` / `aExists` |

## Return Value Explanation

| Operation | Return Type | Description |
|------|---------|------|
| `Select().Execute()` | `list[tuple]` | List of tuples, ordered by column |
| `Select().ExecuteOne()` | `tuple \| None` | Single tuple or None |
| `Insert().Execute()` | `int` | Number of affected rows |
| `InsertMulti().Execute()` | `int` | Number of inserted rows |
| `Update().Execute()` | `int` | Number of affected rows |
| `Delete().Execute()` | `int` | Number of affected rows |
| `Count()` | `int` | Number of matching rows |
| `Exists()` | `bool` | Whether exists |

### Return Value Handling Examples

```python
# Select returns tuples, access by index
rows = sdk.storage.Table("users").Select("name", "age").Execute()
first_name = rows[0][0]  # First row, first column (name)
first_age = rows[0][1]   # First row, second column (age)

# Recommended: use a list of column names + zip to convert to dictionary, for more readable code
cols = ["name", "age"]
rows = sdk.storage.Table("users").Select(*cols).Execute()
for row in rows:
    d = dict(zip(cols, row))
    print(d["name"], d["age"])

# ExecuteOne returns a single tuple or None
row = sdk.storage.Table("users").Select("name").Where("id = ?", 1).ExecuteOne()
name = row[0] if row else None

# Insert/Update/Delete return number of affected rows
affected = sdk.storage.Table("users").Delete().Where("age < ?", 18).Execute()
print(f"Deleted {affected} records")
```

## Parameterized Queries

All WHERE parameters use the `?` placeholder, and parameters are passed as subsequent arguments to `Where()` (not as a tuple or list):

```python
# Correct ✓ — multiple parameters passed individually
sdk.storage.Table("users").Where("age > ? AND name = ?", 18, "Alice").Execute()

# Correct ✓ — multiple Where calls
sdk.storage.Table("users").Where("age > ?", 18).Where("name = ?", "Alice").Execute()

# Incorrect ✗ — do not pass a tuple
sdk.storage.Table("users").Where("age > ? AND name = ?", (18, "Alice")).Execute()
# This treats the entire tuple as the value for the first placeholder

# Incorrect ✗ — SQL injection risk
sdk.storage.Table("users").Where(f"name = '{user_input}'").Execute()
```

### Where Parameter Passing Rules

```python
# Where(condition: str, *params: Any)
# params are variable arguments, passed individually

# Single parameter
.Where("name = ?", "Alice")

# Multiple parameters
.Where("age > ? AND age < ?", 18, 60)

# LIKE query
.Where("name LIKE ?", "A%")

# IN query (need to manually construct placeholders)
.Where("name IN (?, ?, ?)", "Alice", "Bob", "Charlie")
```

## Custom Storage Backend

Starting from version 2.8.0, the abstract layer uses **asynchronous methods as the native contract**: inherit `BaseStorage` and implement asynchronous abstract methods. Synchronous `get/set/Execute` etc. are automatically bridged by the base class:

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder

class MyQueryBuilder(BaseQueryBuilder):
    async def aExecute(self):
        # Implement specific execution logic
        ...

    async def aExecuteOne(self):
        ...

    async def aCount(self):
        ...

    async def aExists(self):
        ...


class MyStorage(BaseStorage):
    async def aget(self, key, default=None):
        ...

    async def aset(self, key, value):
        ...

    # Implement other asynchronous abstract methods and transaction connection hooks ...
    def Table(self, table_name):
        return MyQueryBuilder(self, table_name)
```

> [!TIP]
> If you do not want to implement transaction connection routing (`conn` keyword argument), keep the class attribute `_SUPPORTS_CONN_ROUTING = False` (default), and transaction functionality will still be available (with limited isolation). Pure SQL backends can directly inherit `Core/Bases/sql_base.py`'s `SQLStorageBase` + `SQLQueryBuilder`, and only need to provide connection management and dialect execution funnel, see [Storage Backends](storage-backends.md).



### 路由系统

# Router Manager

> [!TIP]
> **When to read this**: When you need HTTP / WebSocket / SSE routing (including connection pool broadcasting). If not needed, skip this section; it won't affect the use of other features.

The ErisPulse Router Manager provides unified routing management for HTTP, WebSocket, and SSE, supporting multi-adapter route registration and lifecycle management. Routes, requests, WebSocket/SSE, and responses are all expressed through ErisPulse's own abstraction layer (backend-agnostic), with the boundary layer responsible for translating them into the current web stack (currently FastAPI + Uvicorn).

## Overview

The main features of the router manager:

- **Decorator-based routing**: Supports quick registration via `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` decorators
- **Automatic injection**: Route handlers do not require importing FastAPI types; the framework automatically injects abstract objects
- **Response abstraction**: Handlers return ErisPulse's native response classes (JSON / Text / HTML / Redirect / File / Stream), backend-agnostic and uniformly translated
- **Route grouping**: Supports `RouteGroup` with prefixes and version numbers
- **Route middleware**: Supports request interception with glob pattern matching
- **Rate limiting**: Built-in sliding window rate limiting
- **CORS support**: One-click enablement of Cross-Origin Resource Sharing
- **Security headers**: Automatically adds security response headers
- **Automatic documentation**: Interactive documentation based on OpenAPI
- **WebSocket support**: Complete WebSocket connection management, custom authentication, and lifecycle hooks
- **Lifecycle integration**: Deep integration with ErisPulse's lifecycle system
- **SSL/TLS support**: Supports HTTPS and WSS secure connections
- **Home page entry**: Supports modules registering quick entry buttons on the root route `/`, with internationalization support

## Abstract Types

ErisPulse provides server-side abstract types, allowing modules to avoid direct dependencies on underlying web frameworks:

| Abstract Type | Description |
|---------------|-------------|
| `HttpRequest` | HTTP request encapsulation (backend-agnostic, `.raw` is an escape hatch) |
| `WebSocketConnection` | Server-side WebSocket connection abstraction (own send/receive methods / payload model / lifecycle hooks) |
| `WebSocketDisconnect` | WebSocket disconnect exception (own exception system, attributes `code` / `reason`) |
| `WSMessage` | WebSocket message payload model (`TEXT` / `BINARY` / `CLOSE` / `ERROR`) |
| `WebSocketCloseCode` | WebSocket close code constants (`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` etc.) |
| `ClientAddress` | Client address (`host` / `port`) |
| `ConnectionState` | Connection-level state storage (attributes and dictionary access) |
| `SseEmitter` | SSE event emitter (backend-agnostic, `request` is `HttpRequest \| None`) |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / plain text / HTML response semantic models |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | Redirect / file / stream response semantic models |

> `WebSocketConnection` inherits from `WebSocketConnectionBase`, sharing the same send/receive/iter/close interface with client-side WebSocket (`ClientWebSocket`). The same business logic code can be used by both client and server WebSocket connections.
>
> The common contracts for requests, WebSocket, and SSE are all ErisPulse's own types; underlying native objects are only accessible via `.raw`, or passed through when handlers annotate native `fastapi.WebSocket` / return native `fastapi.Response`. These native passes-through are **escape hatches** (not stable contracts), and business code should prefer using native abstract types.

### Response Models (Backend-Agnostic)

Route handlers can directly return ErisPulse's own response classes (imported from the root package), which are uniformly translated by the routing boundary into the current web stack's response; the public contract does not depend on any specific web framework's response type. All response classes share the `status_code` (default 200), `headers` (`dict[str, str]`), and `media_type` fields.

| Response Class | Constructor Parameters | Description |
|----------------|------------------------|-------------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON data, default `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | Plain text, default `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML text, default `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | Redirect, default 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | File response, optional download filename |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | Stream response, supports both synchronous and asynchronous byte iterators |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | Base class for raw byte responses (`ErisPulse.Core.Bases.HttpResponse`) |

```python
from ErisPulse import (
    JsonResponse,
    TextResponse,
    HtmlResponse,
    RedirectResponse,
    FileResponse,
    StreamResponse,
)

@router.get("/json")
async def get_json():
    return JsonResponse({"ok": True}, status_code=200, headers={"X-Custom": "1"})

@router.get("/text")
async def get_text():
    return TextResponse("plain text")

@router.get("/page")
async def get_page():
    return HtmlResponse("<h1>Hello</h1>")

@router.get("/old")
async def old_path():
    return RedirectResponse("/new", status_code=307)

@router.get("/file")
async def download():
    return FileResponse("/srv/files/report.pdf", filename="report.pdf")

@router.get("/stream")
async def stream():
    async def gen():
        yield b"chunk1"
        yield b"chunk2"
    return StreamResponse(gen(), media_type="application/octet-stream")
```

> Status codes, response headers, and media types are preserved unchanged during boundary translation; `FileResponse` / `StreamResponse` are carried by the corresponding transport implementation of the current web stack.

## Decorator Routing (Recommended)

### Registration Forms: Single-Parameter (Recommended) and Dual-Parameter

Decorator routing supports two forms, **single-parameter is recommended**—consistent with command/event triggers, with namespace automatically assigned to the current module:

```python
from ErisPulse import router

# Single-parameter (recommended): automatically assigned to module/hello → actual path /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# Single-parameter WebSocket: @ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# Dual-parameter: explicitly specify module name (rules remain unchanged, use for cross-module/tool code registration)
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> The single-parameter form requires registration within the module/adapter **loading context** (the framework injects the namespace during loading);
> Calling it outside a context without namespace assignment will raise a `ValueError` and prompt for explicit module name.

### HTTP Decorators

```python
from ErisPulse import router, HttpRequest

# You can also explicitly annotate abstract types
@router.post("/data")
async def post_data(request: HttpRequest):
    data = await request.json()
    return {"received": data}

@router.put("/data/{item_id}")
async def update_data(request):
    return {"updated": True}

@router.delete("/data/{item_id}")
async def delete_data(request):
    return {"deleted": True}
```

> **Automatic Injection Rule**: When the first parameter of the handler is named `request` or `req` and has no FastAPI type annotation, the framework automatically injects `HttpRequest`. Handlers without parameters or with non-request parameter names are unaffected.

#### Response Return Convention (2.10+)

Handlers can return custom response objects, tuple conventions, or `respond()` helper functions, which are uniformly translated by the boundary layer:

```python
from ErisPulse import JsonResponse, TextResponse, respond

# Directly return custom response objects (recommended)
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# Tuple convention: intelligently assign types based on body type
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → TextResponse; bytes/bytearray → raw byte HttpResponse; dict/list → JsonResponse
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() returns a custom JsonResponse, message is only merged into dict response body
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **Tuple Convention**: `(body, status_code)` / `(body, status_code, headers)`; `str` → `TextResponse`, `bytes` / `bytearray` → raw byte `HttpResponse`, `dict` / `list` → `JsonResponse`, other types are handled as JSON
- **Raw Return**: dict / str maintains existing native behavior unchanged
- **Native Pass-through**: Returning the native `Response` object of the current web stack passes it through as-is, serving as an **escape hatch** (not part of stable contract, prefer using custom response classes)

Path/query parameters can be directly annotated using FastAPI native annotations (`item_id: int`, `page: int = 1`), and middleware is covered in the [Routing Middleware](#routing-middleware) section.

### WebSocket Decorators

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# Basic WebSocket (single-parameter form): explicitly catch custom disconnect exception
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"Disconnected: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# WebSocket with lifecycle hooks
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"User disconnected: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"Connection error: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# Custom message payload model: dispatch text / binary / close events by type
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"Connection closed: code={ws.close_code}, reason={ws.close_reason}")

# Manual close: use custom close code constants
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# WebSocket with authentication (token read from environment variable, do not hardcode in code)
import os

async def ws_auth(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    expected = os.environ.get("ERISPULSE_WS_TOKEN", "")
    return bool(expected) and token == expected

@router.ws("secure_ws", auth_handler=ws_auth)
async def secure_ws_handler(ws):
    while True:
        data = await ws.receive_text()
        await ws.send_text(f"Echo: {data}")
```

Public properties and states of `WebSocketConnection`:

| Property / Method | Type | Description |
|-------------------|------|-------------|
| `ws.url` / `ws.base_url` | `str` | Connection URL / base URL |
| `ws.headers` | `HttpHeaders` | Request headers (read-only, case-insensitive) |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | Query parameters / path parameters / cookies |
| `ws.client` | `ClientAddress \| None` | Client address (`host` / `port`) |
| `ws.state` | `ConnectionState` | Connection-level state (read/write as attributes or dictionary) |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | Connection closed status and reason |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | Semantic receive; raises `WebSocketDisconnect` on disconnect |
| `receive_message` / `iter_messages` | `WSMessage` | Custom payload model receive (`TEXT` / `BINARY` / `CLOSE` / `ERROR`) |
| `send_text` / `send_bytes` / `send_json` | `None` | Semantic send |
| `close(code=1000, reason=None)` | `None` | Close connection, default checks ownership permissions |
| `accept(subprotocol=None, headers=None)` | `None` | Accept connection |
| `ws.raw` | `object` | Underlying native object (escape hatch, not part of stable contract) |

> **Note**: WebSocket handlers and authentication handlers also support automatic injection. You can obtain `WebSocketConnection` without parameter annotations; only use native WebSocket types (e.g., `fastapi.WebSocket`, not part of stable contract) in escape hatch scenarios. It is recommended to always use abstract types.

### SSE (Server-Sent Events)

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# When the first parameter is declared as request / HttpRequest, HttpRequest is injected
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request and session request are both HttpRequest abstractions
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` uses only its own types (request is `HttpRequest | None`):

| Method / Property | Description |
|-------------------|-------------|
| `sse.send(data, event=None, id=None, retry=None)` | Send an SSE event; non-str `data` is automatically JSON serialized |
| `sse.close(force=False)` | Close the SSE connection (default checks ownership permissions, can be called multiple times) |
| `sse.closed` | Whether the connection is closed |
| `sse.request` | Client request abstraction (`HttpRequest \| None`, can read query parameters, request headers, etc.) |

### Automatic Connection Registration (Connection Pool, 2.10+)

Connections established via `@ws` / `@sse` are **automatically registered** into the framework connection pool (set `track=False` to disable):
Inside the handler, `ws.id` / `ws.join_group(...)` are available, and any module can
`connections.list(namespace=...)` to view connections in the current module and broadcast to groups.
See [Connection Pool and Broadcasting](connections.md).

## Traditional Registration Method

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# Basic registration
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# With rate limiting and documentation information
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="Data interface",
    tags=["API"],
)
```

### WebSocket Registration

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# Basic registration
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# Registration with authentication (recommended)
async def auth_handler(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    return token == "secret"

router.register_websocket(
    module_name="my_module",
    path="/secure_ws",
    handler=websocket_handler,
    auth_handler=auth_handler,
)
```

**Parameter Description:**

| Parameter | Description | Default Value |
|-----------|-------------|---------------|
| `module_name` | Module name (required) | - |
| `path` | WebSocket path | - |
| `handler` | Handler function | - |
| `auth_handler` | Authentication function, returns `False` to automatically close connection | `None` |
| `auto_accept` | Whether to automatically `accept()` | `True` |

> **Recommended**: Use `auth_handler` for connection confirmation, rather than setting `auto_accept`. Only set `auto_accept=False` when you need complete control over the connection flow.

## WebSocket Lifecycle Hooks

`WebSocketConnection` provides callbacks for disconnection and errors, eliminating the need for manual try/catch:

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # Decorator-style registration
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"Disconnect reason: {reason}")

    # Can also call directly
    async def on_err(ws, error=""):
        print(f"Error: {error}")
    ws.on_error(on_err)

    # Normal business logic
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## Route Grouping

```python
# Create a route group with a prefix
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# Actual path: /my_module/v1/users
```

## Router Middleware

Middleware supports glob pattern matching for paths and automatically distinguishes between pre and post based on parameters. If a parameter named `response` exists (and the number of parameters is ≥ 2), it is considered a post middleware; otherwise, it is a pre middleware.

```python
from ErisPulse import JsonResponse

# Pre middleware: (request) -> request | Response
# Returning a Response (either a custom response class or native response) short-circuits execution: subsequent middlewares and handlers are not executed.
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# Post middleware: (request, response) -> response
# Returning a Response (either a custom response class or native response) replaces the response; returning None keeps the original response.
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

Execution order: Global pre → Route pre → Handler → Route post (reverse order) → Global post (reverse order).

## Request Correlation ID (X-Request-ID)

Starting from 2.7.0, each HTTP request carries an `X-Request-ID` correlation ID for log / trace linkage:

- **Generation Rule**: Prefer to reuse the `X-Request-ID` request header from the client (distributed tracing scenario); otherwise, generate a UUID
- **Response Header**: The response will write back the `X-Request-ID`, making it easy for the client to correlate requests with logs
- **Lifecycle Events**: The `server.request` and `server.response` event data now include a `request_id` field

```python
# In a module, listen for request events and trace requests/responses by request_id
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

Clients can customize the ID for cross-service tracing:

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## Rate Limiting

Rate-limit routes using a sliding window algorithm:

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

Rate limiting format: `{count}/{time_window}`, e.g., `10/minute`, `100/hour`.

## CORS Configuration

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

CORS can also be configured via `config.toml`:

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## Security Headers

```python
router.setup_security_headers()
```

Automatically adds security headers such as `X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection`, etc.

CORS can also be configured via `config.toml`:

```toml
[router.security]
enabled = true
```

## Automatic Documentation

The Router enables OpenAPI interactive documentation by default:

```python
# Disable documentation
router.disable_docs()

# Customize documentation information
router.set_docs_info(
    title="My API",
    description="API documentation",
    version="1.0.0"
)
```

## Path Handling

Route paths are automatically prefixed with the module name to avoid conflicts:

```python
# Register path "/api" to module "my_module"
# Actual access path is "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> Route paths (including module name prefix) are **case-sensitive**. The registered module name's case determines the actual path: if the module name is `Test` and `/api` is registered, the actual path is `/Test/api`, and accessing `/test/api` will return 404.

## System Routes

The router manager automatically provides the following system routes:

### Health Check

```
GET /health
# Returns:
{"status": "ok", "service": "ErisPulse Router"}
```

### Root Page

```
GET /
# Returns ErisPulse branded page
```

The root route `/` displays the ErisPulse branded page, automatically detecting Dashboard availability and adding an entry button.

## Home Page Entry

The router manager allows external modules to register quick entry buttons on the root route `/`, making it convenient for users to quickly access each module's management page.

### Registering Entry

```python
# Simple registration
router.register_home_entry(
    name="My Panel",
    url="/mymodule/admin",
)

# Registration with icon (SVG)
router.register_home_entry(
    name="Dashboard",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# Internationalization support (project i18n dictionary format)
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "My Panel"},
    url="/mymodule/admin",
)
```

**Parameter Description:**

| Parameter | Type | Description | Required |
|-----------|------|-------------|----------|
| `name` | `str` / `dict` | Button display text; if `{"i18n": "key", "default": "text"}` is passed, use internationalization | Yes |
| `url` | `str` | Button link address | Yes |
| `icon_svg` | `str` | Optional SVG icon markup | No |

### Dashboard Auto-Registration

When `sdk.Dashboard` is detected as available, the router manager automatically adds a Dashboard button at the beginning of the entry list, without requiring manual registration.

## Lifecycle Integration

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"Server started: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("Server is stopping...")
```

## Advanced Request Object Properties

Besides basic properties (`method` / `query` / `headers` / `json` / `body`), `HttpRequest` exposes advanced capabilities (useful for authentication middleware, disconnect-aware long-running tasks):

| Property / Method | Description |
|-------------------|-------------|
| `request.session` | Session dict (requires session middleware support), persists across requests |
| `request.auth` | Authentication information (written by authentication middleware) |
| `request.user` | Current user object (written by authentication middleware) |
| `request.url_for(name, **params)` | Reverse routing: generate URL by route name |
| `await request.is_disconnected()` | Whether the client has disconnected (used for SSE / long task polling exit) |
| `request.raw` | Underlying Starlette request object (escape hatch, see compatibility note below) |

## Escape Hatch: router.app and Native Objects

`router.app` directly exposes the underlying FastAPI application instance (created lazily, loaded with the web stack and core routes on first access), providing an escape hatch for scenarios that decorators cannot express—such as mounting sub-applications and global middleware, and integrating with the current web ecosystem:

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # Leverage native FastAPI/Starlette capabilities
```

> [!WARNING]
> **Compatibility Boundary**: The `router.app` and `.raw` attributes (`request.raw` / `ws.raw` / `sse.request.raw`), handlers annotated with native WebSocket types (`fastapi.WebSocket`), and directly returning native `fastapi.Response` objects are escape hatches rather than stable contracts—these expose the current web stack (FastAPI/Starlette) instance or response. If the framework migrates its underlying web implementation in the future, code relying on `app`'s internal structure (middleware order, Starlette-specific APIs) or constructing native types may encounter **breaking changes**. Prioritize using the `@router.http` / `HttpRequest` / `WebSocketConnection` / `SseEmitter` and custom response classes (`JsonResponse` / `TextResponse`, etc.) abstraction layer, and confine native calls to a dedicated adapter layer within the module—this way, migration requires changes in only one place.

## Best Practices

1. **Prefer abstract types**: Use `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` along with custom response classes (`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`), avoiding hard dependencies on the underlying framework.
2. **Leverage automatic injection**: If the first parameter of a handler is named `request` or `req`, it will automatically receive an `HttpRequest` without any type annotation.
3. **Prefer single-parameter form**: In module loading context, prefer single-parameter form (automatic namespace assignment); when registering across modules or in utility code, explicitly pass the module name.
4. **Use route grouping**: Group multiple routes of the same module using `group()`.
5. **Security considerations**: Implement authentication mechanisms and security headers for sensitive operations.
6. **Reasonable rate limiting**: Set rate limits for high-frequency interfaces.
7. **Use lifecycle hooks and custom exceptions**: Handle WebSocket lifecycle via `@ws.on_disconnect` / `@ws.on_error`, and uniformly catch `WebSocketDisconnect` for connection closure and message transmission.
8. **Use escape hatches sparingly**: Use `router.app` / `.raw` / native type annotations / native response passthrough only when abstract layers cannot express requirements, and consolidate dependencies to a single point to minimize adaptation surface during framework-level migration.



### 生命周期管理

# Lifecycle Management

> [!TIP]
> **When you need to read this**: When you need to subscribe to framework lifecycle events (startup / loading / status changes). Skip it otherwise; it does not affect your use of other features.

> **What you'll know after reading**: The registration / triggering / directed propagation mechanisms of lifecycle events, the differences among the four triggering APIs and how to choose between them, as well as the data formats of every hook breakpoint pre-built into the framework (core / module / adapter / server / message, etc.).
>
> **Not covered here**: The lifecycle methods that modules themselves must implement (`on_load` / `on_unload`, see the
> [Module Development Guide](../developer-guide/modules/getting-started.md)); the ins and outs of each stage of the
> startup chain (see [Startup Process and Manual Control](startup.md)).


If you want to be notified and run your own logic (auditing, statistics, alerting, linkage) at nodes such as module load failure, configuration modification, message sending, and command execution, simply subscribe to the framework's lifecycle events — the framework pre-builds hook breakpoints at every key node, and you can plug in with a single line of `@sdk.lifecycle.on("event_name")`. A complete list of all breakpoints is provided at the end of this article.

The system supports three triggering methods:
- `await lifecycle.emit("event", data)` — Lightweight version, passes arbitrary data (directed delivery when `to="Owner"`)
- `lifecycle.emit_sync("event", data)` — Synchronous version (for non-async contexts)
- `await lifecycle.submit_event("event", ...)` — Legacy-compatible version, automatically builds the standard event format

## Event Handling Mechanism

### Registering Handlers

```python
from ErisPulse import sdk

# Decorator pattern
@sdk.lifecycle.on("module.load")
async def on_module_load(data):
    print(f"Module loaded: {data}")

# Programmatic registration
sdk.lifecycle.register("module.load", on_module_load, priority=10)

# Unregister
sdk.lifecycle.unregister("module.load", on_module_load)

# Batch unregistration by owner (automatically invoked by the framework when a module/adapter is unloaded)
removed = sdk.lifecycle.unregister_by_owner("MyModule")
print(f"Cleaned up {removed} lifecycle hooks")
```

### Priority

Handlers support the `priority` parameter; higher values execute first (consistent with the module loader):

```python
@sdk.lifecycle.on("adapter.event.receive", priority=10)  # Executes first
async def first_handler(data):
    pass

@sdk.lifecycle.on("adapter.event.receive", priority=0)  # Executes later
async def second_handler(data):
    pass
```

### Dot-Structured Events

When a specific event is triggered, its parent events are triggered as well:
- Triggering `module.load` also triggers `module`
- Triggering `adapter.event.receive` also triggers `adapter.event` and `adapter`

### Wildcards

Register `*` to capture all events:

```python
@sdk.lifecycle.on("*")
async def on_anything(data):
    print(f"Event received: {data}")
```

### Directed Propagation (emit to=)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

When `emit()` specifies the `to` parameter, it enters directed propagation: the event is only dispatched to handlers registered under that owner's identity (hooks registered by a module within `on_load` are automatically attributed to that module); other modules and wildcard `*` handlers are unaware of it.

```python
# Sender: the event is only delivered to hooks registered by the Chat module
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")

# Subscriber (inside the Chat module): registers a hook with the same name; the owner is recorded automatically at registration
@sdk.lifecycle.on("message_received")
async def on_message_received(data): ...

@sdk.lifecycle.on("message")   # Dot-structured parent prefix works the same way (filtered by owner)
async def on_any(data): ...
```

- If the target owner has no registered hooks → the event is **not consumed** (you can probe in advance with `has_handlers()`)
- When `data` is a dict, `_trace_id` is attached automatically (existing values are not overwritten)
- `emit_sync` / `submit_event` also support the `to=` parameter
- For the three-tier model of inter-module communication (RPC / directed / broadcast), see
  [Inter-Module Communication](module-communication.md)

### One-Time Registration (once)

Since 2.7.0, handlers registered via `lifecycle.once()` are **automatically unregistered after being triggered once**, suitable for one-time hooks such as "first-time readiness":

```python
@sdk.lifecycle.once("core.init.complete")
async def on_first_ready(data):
    print("First readiness; will not trigger again afterwards")
```

- Same priority parameter semantics as `on()` (higher `priority` values execute first)
- Automatic unregistration; no manual `unregister` needed
- Both synchronous and asynchronous handlers are supported

### Listener Query (has_handlers)

In hot-path short-circuit scenarios, you can first use `has_handlers()` to check whether any listeners exist, avoiding unnecessary event traversal and task scheduling:

```python
if sdk.lifecycle.has_handlers("message.sending"):
    await sdk.lifecycle.emit("message.sending", send_ctx)
```

- Covers three kinds of matching: **exact event names, wildcard `*`, and parent events**
- Returns `False` when there are no listeners at all, so `emit` can be safely skipped

## Hook Breakpoints Overview

The typical sequence of lifecycle events from the moment a message enters the framework from a platform until processing completes:

```mermaid
sequenceDiagram
    participant P as Platform
    participant A as Adapter
    participant F as Framework Core
    participant M as Module Handlers

    P->>A: Native event arrives
    A->>F: adapter.event.receive (earliest)
    F->>F: event.pre_process (before handlers run)
    F->>M: Dispatch to handlers (commands/messages/notifications, etc.)
    M->>M: command.matched / command.executed
    M->>F: event.reply()
    F->>F: message.sending (before sending)
    F->>A: Send via SendDSL
    A->>P: Sent to platform
    A->>F: message.sent (sending complete)
    F->>F: adapter.event.dispatched (dispatch complete)
```

The framework has the following hook breakpoints built in. Users can listen to any breakpoint via `@sdk.lifecycle.on()` to implement custom logic.

### Core Initialization

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `core.init.start` | SDK initialization starts | `{}` |
| `core.init.stage` | Each initialization stage starts (emitted in the background) | `{"stage": str}`, values: `discovery` / `adapter_register` / `adapter_start` / `module_register` / `module_init` / `adapter_start_deferred` / `router_start` |
| `core.init.complete` | SDK initialization completes | `{"duration": float, "success": bool, "stages": {stage: float}, "adapters": {"enabled": [str], "disabled": [str]}, "modules": {"enabled": [str], "disabled": [str]}, "error": str(only on failure)}` |
| `core.uninit.complete` | SDK uninitialization completes | `{"duration": float, "success": bool, "adapters_closed": int, "modules_unloaded": int, "module_properties_cleared": int, "module_properties_to_clear": [str], "error": str(only on failure)}` |

**Example: Startup progress display**

```python
@sdk.lifecycle.on("core.init.stage")
def show_stage(data):
    print(f"[Startup] Entering stage: {data['stage']}")
```

### Configuration Changes

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `config.set` | A configuration item is modified | `{"key": str, "old_value": Any, "new_value": Any}` |
| `config.updated` | Full-tree changes detected after config.toml is edited externally | `{"old_config": dict, "new_config": dict, "config_file": str}` |

**Example: Configuration auditing**

```python
@sdk.lifecycle.on("config.set")
def audit_config(data):
    print(f"[Audit] {data['key']}: {data['old_value']} -> {data['new_value']}")
```

### Module Lifecycle

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `module.register` | Module class registered with the manager | `{"module_name": str, "success": bool}` |
| `module.load` | Module loading completes (instantiation succeeded); on failure the payload additionally carries `"error": str, "traceback": str` (the failure details can also be queried via `module.last_error(name)`) | `{"module_name": str, "success": bool}` |
| `module.init` | Module initialization finished (including lazy loading) | `{"module_name": str, "success": bool}` |
| `module.before_unload` | First step of the unload pipeline (before `on_unload` and resource reclamation; the module instance hook `on_before_unload` is triggered synchronously) | `{"module_name": str, "reason": str}`; `reason` values: `unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.sleep` | Module dormancy completes (lazy-load sleep: resources are released; access automatically wakes it up) | `{"module_name": str, "success": bool}` |
| `module.unload` | Module unloaded or disabled (`disable` notifies dependents on par with `unload`; the `on_dependency_lost` contract includes "disable") | `{"module_name": str, "success": bool, "reason": str}`; `reason` values: `unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.rollback` | Hot-reload failure rollback completes (after snapshot restoration + replaying the old instance's `on_load`) | `{"module_name": str, "success": bool}`; `success` indicates whether replaying `on_load` succeeded (when False, the old instance remains in a finalized state) |
| `module.reload` | Module hot reload completes (including cascading reload of dependents) | `{"module_name": str, "success": bool, "full": bool, "duration_ms": int}`; single-module reloads additionally carry `"identity_changed": bool` (False = old code may still be running in-process, e.g. cached C extensions) and `"version_old": str, "version_new": str`; for a full reload (`reload_all`), `module_name` is `"All"` and the payload additionally carries `"results": dict[str, bool]` |

> **Module instance hook `on_before_unload`**: An optional lifecycle method corresponding to the `module.before_unload` event — `event["reason"]` marks the intent, making it suitable for saving state to `sdk.storage` before resources are released and restoring it in `on_load` after wake-up / reload (the state continuity of lazy-load dormancy is based on this). A hook failure only logs a warning and does not block the unload flow.

### Adapter Lifecycle

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `adapter.load` | Adapter registration completes | `{"platform": str, "success": bool}` |
| `adapter.reload` | Adapter code-level hot reload completes | `{"adapter_name": str, "success": bool, "full": bool, "duration_ms": int, "identity_changed": bool, "version_old": str, "version_new": str, "was_started": bool, "source": str}`; `identity_changed=False` = old code may still be running in-process |
| `adapter.rollback` | Adapter hot-reload failure rollback completes (after restoring the old registered state) | `{"adapter_name": str, "replayed": bool, "success": bool}`; `replayed=True` means the old instance's `start()` has been replayed, and `success` indicates whether the replay succeeded |
| `adapter.start` | Adapter starts | `{"platforms": [str]}` |
| `adapter.status.change` | Adapter status changes | `{"platform": str, "status": str, "retry_count": int, "error": str(only on failure)}`; full status values: `starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency` / `disabled` |
| `adapter.stop` | Adapter shuts down | `{"platforms": [str]}` |
| `adapter.stopped` | Adapter shutdown completes | `{"platforms": [str]}` |
| `adapter.bot.online` | Bot comes online | `{"platform": str, "bot_id": str, "info": dict, "status": str}` |
| `adapter.bot.offline` | Bot goes offline | `{"platform": str, "bot_id": str, "status": str}` |

### Event Receiving and Processing

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `adapter.event.receive` | An external platform event is received (earliest) | `{"platform": str, "event_type": str, "raw_event_type": str}` |
| `adapter.event.blocked` | Middleware vetoes the event (returns `False`; the event is discarded and does not enter any handler) | `{"middleware": str, "platform": str, "event_type": str, "detail_type": str, "event": dict, "_trace_id": str}` |
| `adapter.event.dispatched` | Event dispatch completes | `{"platform": str, "event_type": str, "raw_event_type": str, "onebot_handlers_count": int}` |
| `event.pre_process` | Before an event handler starts executing | `{"event_type": str, "platform": str, "detail_type": str}` |

**Example: Event statistics**

```python
event_counter = {}

@sdk.lifecycle.on("adapter.event.receive")
def count_events(data):
    platform = data["platform"]
    event_counter[platform] = event_counter.get(platform, 0) + 1

@sdk.lifecycle.on("adapter.event.dispatched")
def log_unhandled(data):
    if data["onebot_handlers_count"] == 0:
        print(f"[Unhandled] {data['platform']}/{data['event_type']}")
```

### Message Sending

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `message.sending` | A message is about to be sent | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |
| `message.sent` | Message sending completes | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |

**Example: Message sending audit**

```python
@sdk.lifecycle.on("message.sending")
def log_sending(data):
    print(f"[Sending] -> {data['platform']}/{data['detail_type']}/{data['target_id']} via {data['method']}")
```

### Command System

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `command.matched` | A command is matched and about to execute | `{"command": str, "args": list[str], "platform": str, "user_id": str}` |
| `command.executed` | Command execution completes | `{"command": str, "args": list[str], "platform": str, "user_id": str, "success": bool, "error": str(only on failure)}` |

**Example: Command statistics**

```python
@sdk.lifecycle.on("command.matched")
def count_commands(data):
    print(f"[Command] /{data['command']} from {data['user_id']}@{data['platform']}")
```

### HTTP Routing

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `server.request` | HTTP request received | `{"method": str, "path": str, "client_ip": str, "request_id": str}` |
| `server.response` | HTTP response sent | `{"method": str, "path": str, "status_code": int, "client_ip": str, "request_id": str}` |

> `request_id` is the [X-Request-ID request correlation ID](router.md#request-correlation-idx-request-id): it preferentially reuses the client's request header when present, otherwise a UUID is generated automatically, and it can be used to chain the request and response events together.

**Example: Request logging**

```python
@sdk.lifecycle.on("server.response")
def log_http(data):
    print(f"[HTTP] {data['method']} {data['path']} -> {data['status_code']}")
```

### WebSocket

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `server.start` | Router server starts | `{"base_url": str, "host": str, "port": int, "success": bool, "error": str(only on failure)}` |
| `server.stop` | Router server stops | `{}` |
| `server.websocket.connect` | WebSocket connection established | `{"path": str, "module_name": str, "client_ip": str}` |
| `server.websocket.disconnect` | WebSocket connection dropped | `{"path": str, "module_name": str, "reason": str, "error": str(only on exception)}` |

**Example: WebSocket connection monitoring**

```python
@sdk.lifecycle.on("server.websocket.connect")
def on_ws_connect(data):
    print(f"[WS] Connected: {data['path']} from {data['client_ip']}")

@sdk.lifecycle.on("server.websocket.disconnect")
def on_ws_disconnect(data):
    print(f"[WS] Disconnected: {data['path']} ({data['reason']})")
```

### Storage Connection Status

Establishment, failure, and recovery of the storage backend connection pool (all emitted in the background, without blocking storage operations):

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `storage.ready` | Storage backend connection pool is ready (first successful pool creation per event loop) | `{"backend": str}` |
| `storage.unreachable` | Connection retries exhausted, entering cooldown (operations fail fast during this period) | `{"backend": str, "error": str, "cooldown": float}` |
| `storage.recovered` | Reconnection succeeds after the cooldown ends; storage is available again | `{"backend": str}` |

**Example: Storage failure alerting**

```python
@sdk.lifecycle.on("storage.unreachable")
def alert_storage_down(data):
    print(f"[Alert] Storage backend {data['backend']} unreachable: {data['error']}, auto-reconnecting in {data['cooldown']}s")

@sdk.lifecycle.on("storage.recovered")
def notify_storage_back(data):
    print(f"[Recovery] Storage backend {data['backend']} is available again")
```

### HTTP Client

Request and connection events of `sdk.client` (all emitted in the background):

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `client.request.success` | HTTP request succeeds | `{"method": str, "url": str, "status": int, "elapsed": float}` |
| `client.request.failed` | HTTP request fails for good after retries are exhausted | `{"method": str, "url": str, "error": str, "attempts": int, "elapsed": float}` |
| `client.ws.connect` | WebSocket connection established | `{"url": str}` |

### Internationalization

| Hook Name | Trigger Timing | Data |
|---------|---------|------|
| `i18n.language.changed` | Framework language switch (`i18n.set_language`) | `{"language": str, "previous": str}` |

## Standard Event Definitions

```python
STANDARD_EVENTS = {
    "core": ["init.start", "init.stage", "init.complete", "uninit.complete"],
    "module": ["load", "before_unload", "init", "sleep", "unload", "register", "reload"],
    "adapter": [
        "load", "start", "status.change", "reload", "stop", "stopped",
        "event.receive", "event.blocked", "event.dispatched",
        "bot.online", "bot.offline",
    ],
    "server": [
        "start", "stop",
        "request", "response",
        "websocket.connect", "websocket.disconnect",
    ],
    "event": ["pre_process"],
    "message": ["sending", "sent"],
    "command": ["matched", "executed"],
    "config": ["set", "updated"],
    "storage": ["ready", "unreachable", "recovered"],
    "client": ["request.success", "request.failed", "ws.connect"],
    "i18n": ["language.changed"],
}
```

## Complete API Reference

### Registration and Unregistration

| Method | Description |
|------|------|
| `@lifecycle.on(event, *, priority=0)` | Decorator-based handler registration |
| `lifecycle.register(event, handler, *, priority=0)` | Programmatic registration |
| `lifecycle.unregister(event, handler=None)` | Unregister (when handler=None, all handlers for that event are unregistered) |

### Triggering

| Method | Description |
|------|------|
| `await lifecycle.emit(event, data=None, *, to=None)` | Asynchronous trigger; handlers execute **in parallel** (not blocking each other; all complete by the time it returns), non-None return values are replayed in priority order, chain-replacing the data; when `to` specifies an owner, delivery is directed |
| `lifecycle.fire(event, data=None, *, to=None)` | **Background emission (fire-and-forget)**: handlers execute in parallel within background tasks, without waiting, with no return value; zero overhead when there are no listeners. Suitable for high-frequency hot paths and purely observational events; use `emit` for shutdown sequences and order-sensitive consumption (e.g. `config.set`) |
| `lifecycle.emit_sync(event, data=None, *, to=None)` | Synchronous trigger; async handlers are scheduled via create_task |
| `await lifecycle.submit_event(event_type, *, source, msg, data, to=None, background=False)` | Legacy-compatible; automatically builds the standard event format; when `background=True`, it goes through `fire` background emission |

**Comparison of the four triggering APIs**:

| Method | Call Form | Waits for Handlers to Complete | Typical Scenarios |
|------|---------|------------------|---------|
| `emit` | `await` (async) | **Waits** — handlers execute in parallel, all complete by return time, return values are chained and replayed | Normal triggering; must be used for order-sensitive consumption (`config.set`) and shutdown sequences |
| `fire` | Direct call (returns synchronously) | **Does not wait** — background tasks execute in parallel, no return value; zero overhead with no listeners | High-frequency hot paths and purely observational events (`server.request` / `storage.ready`) |
| `emit_sync` | Direct call (synchronous) | Sync handlers complete immediately; async handlers are scheduled via `create_task` (return values cannot be passed back) | Triggering events in non-async contexts (synchronous code) |
| `submit_event` | `await` (async) | Waits (does not wait, same as `fire`, when `background=True`) | Legacy-compatible: automatically builds the standard event format (`source` / `msg` / `timestamp`) |

### Utilities

| Method | Description |
|------|------|
| `lifecycle.start_timer(timer_id)` | Starts a timer |
| `lifecycle.get_duration(timer_id)` | Gets the elapsed duration (in seconds) |
| `lifecycle.stop_timer(timer_id)` | Stops the timer and returns the duration |
| `lifecycle.list_hooks()` | Lists all registered hooks and their handler counts |
| `lifecycle.clear()` | Clears all handlers and timers |

## Example Usage in a Module

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    async def on_load(self, event):
        # Implement simple message statistics
        self.msg_count = 0
        
        @sdk.lifecycle.on("adapter.event.receive")
        async def count(data):
            if data["event_type"] == "message":
                self.msg_count += 1
        
        # Monitor all commands
        @sdk.lifecycle.on("command.matched")
        async def log_cmd(data):
            sdk.logger.info(f"Command executed: /{data['command']} by {data['user_id']}")
        
        # Configuration change auditing
        @sdk.lifecycle.on("config.set")
        def audit(data):
            sdk.logger.info(f"Config changed: {data['key']} = {data['new_value']}")
```

## Background Task Ownership and Automatic Cancellation

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

If asyncio background tasks created by a module are not cancelled in `on_unload`, they will hold a reference to `self`, preventing the module instance from being garbage collected (old instances remain after hot reload). The framework provides the following fallback mechanisms:

- **`self.spawn(coro)`** (recommended within modules): Tasks are automatically assigned to the module name, and when the module is unloaded, the framework cancels unfinished tasks and logs a warning in `on_unload` **after** the module's unload function completes.
- **`spawn_background(coro)`** (`ErisPulse.runtime`): Automatically captures the current `owner_scope` context; `cancel_owner_tasks(owner)` cancels tasks by owner, and `cancel_all_background_tasks()` serves as a fallback for `sdk.uninit()`.
- **`await_with_timeout(awaitable, timeout)`** (`ErisPulse.runtime`): A timeout-aware await that returns immediately when the timeout is reached — after the timeout, it cancels the internal task and immediately raises `TimeoutError`, unlike `asyncio.wait_for` which waits for the cancelled coroutine to exit. The framework's timeout handling during shutdown/unload chains uses this method uniformly.
- **Adapters**: When shutting down, the framework also cancels background tasks under the platform name as a fallback.

**Tasks registered before the main loop starts** (2.12+): `spawn_background()` and `run_main_loop()`
When no main loop is available, instead of creating a temporary event loop, tasks are queued (up to `PENDING_TASK_QUEUE_MAX`, default 1024). When `sdk.run()` registers the main loop, the tasks are executed. If the queue is full, new tasks are discarded with a warning. Cancelling by owner also removes the owner's pending tasks. If there are still pending tasks on exit, a warning is logged and the tasks are discarded. `run_main_loop()` returns `None` when enqueued.

```python
async def on_load(self, event):
    # Recommended: Use self.spawn() for background tasks, which are automatically cancelled by the framework during unload
    self.spawn(self._poll())

async def on_unload(self, event):
    # For scenarios requiring fine-grained control, manually cancel and await completion
    if self._poll_task:
        self._poll_task.cancel()
        await asyncio.gather(self._poll_task, return_exceptions=True)

async def _poll(self):
    while True:
        await asyncio.sleep(60)
        ...
```

> [!IMPORTANT]
> The framework's fallback mechanism is a **forced cancellation** (`cancel_owner_tasks`), which occurs after `on_unload` returns. Therefore, tasks requiring graceful shutdown (flushing buffers, persisting state, closing connections) **must** manually `cancel()` and `await` completion within `on_unload` — do not rely on the fallback to preserve shutdown logic. The framework only guarantees that no tasks holding a reference to `self` remain, not that shutdown is graceful. For tasks requiring awaited results, directly `await` them instead of leaving them to background tasks.

## Notes

1. **Handlers can be synchronous or asynchronous**: the system detects and calls them correctly automatically
2. **Data passing**: in `emit()` mode, non-None values returned by handlers modify the data passed to subsequent handlers
3. **Event naming conventions**: dot-structured event names are recommended for easier parent-level listening
4. **Error isolation**: an exception in one handler does not affect the execution of other handlers
5. **Synchronous trigger limitation**: in `emit_sync()`, async handlers are scheduled in a fire-and-forget manner; return values cannot be passed back
6. **Lifecycle cleanup**: when `sdk.uninit()` is called, all registered handlers and timers are cleaned up
7. **Loading priority**: if you need to listen to events during framework initialization, it is recommended to set a high priority and disable lazy loading



### 懶加载系统

# Lazy-Loading Module System

> [!TIP]
> **When to read this**: When using lazy-loaded modules or `activate_on` event-driven activation. Skip it if not needed; it does not affect the use of any other features.


The lazy-loading module system of the ErisPulse SDK allows modules to defer initialization until they are **actually accessed** — during startup, only placeholder proxies are registered, and modules that are never used consume no startup time or memory.

## Overview

The lazy-loading module system is one of ErisPulse's core features. It works in the following ways:

- **Deferred initialization**: A module is only actually loaded and initialized the first time it is accessed
- **Transparent usage**: For developers, lazy-loaded modules are almost indistinguishable from regular modules in usage
- **Automatic dependency management**: Module dependencies are automatically initialized when used
- **Lifecycle support**: For modules inheriting from `BaseModule`, lifecycle methods are called automatically

## How It Works

### The LazyModule Class

The core of the lazy-loading system is the `LazyModule` class, a wrapper that only actually initializes the module on first access.

### Initialization Process

When a module is first accessed, `LazyModule` performs the following operations:

1. Retrieves the `__init__` parameter information of the module class
2. Decides whether to pass in the `sdk` reference based on the parameters
3. Sets the module's `moduleInfo` attribute
4. For modules inheriting from `BaseModule`, calls the `on_load` method
5. Triggers the `module.init` lifecycle event

## Event-Driven Lazy Activation (activate_on)

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Modules with `lazy_load=True` are by default only loaded on **first attribute access**. If a module registers command/event handlers,
the traditional approach is to set `lazy_load=False` for immediate loading. `activate_on` provides a third option: **declare triggers,
and the module is automatically activated when the first matching event/command arrives** — it neither stays resident in memory nor loses its trigger entry points.

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,
            activate_on=[
                # ---- Event triggers (passively arriving; no user awareness required) ----
                "message",                                    # Type-level: any message event
                {"notice": "group_member_increase"},          # Type + a single detail_type
                {"message": ["private", "group"]},            # Type + multiple detail_types

                # ---- Command triggers (active input; placeholder commands visible to Help) ----
                {"command": "roll"},                          # Shorthand: command name
                {"command": ["roll", "dice"]},                # List of command names
                {"command": {                                 # dict declaration (name is required)
                    "name": "dice",
                    "help": "Roll a dice",
                    "usage": "/dice",
                    "group": "Entertainment",
                    "aliases": ["d"],
                    "hidden": False,
                }},
            ],
        )
```

### Command dict Declaration Parameters

The dict form mirrors the user-level parameters of the `@command()` decorator, used to register placeholder commands before the module is loaded:

| Parameter | Type | Default | Description |
|------|------|------|------|
| `name` | `str` | **Required** | Command name; must match `@command(name)` in `on_load`, otherwise after activation the placeholder is unregistered and the command no longer exists |
| `help` | `str` | Fallback chain | Description shown in Help; if not declared, values are taken via the fallback chain (see below) |
| `usage` | `str` | Auto-generated | Usage line, default `{prefix}{name}` |
| `group` | `str` | `None` | Command group |
| `aliases` | `list[str]` | `[]` | Aliases registered at the same time; **typing an alias also triggers activation** |
| `hidden` | `bool` | `False` | When `True`, the placeholder command is likewise hidden (aligned with the hidden semantics of the real command after activation); users who know the command name can still trigger it by typing it |

`priority` / `permission` / `master` are **not supported**: the placeholder command's sole mission is to trigger activation;
permission checks are performed by the real command after activation (intercepting permissions at the placeholder stage would instead break "activation by typing the command").

### Placeholder Command help Fallback Chain

The command description shown by Help before the module is loaded is taken in the following order (stopping at the first hit):

1. Command-level `help` in the dict declaration (most precise)
2. `description` from the module's `get_meta()`
3. The module's `__description__` attribute
4. The package metadata's `Summary` (PyPI package brief)
5. Generic hint: "This command comes from lazy-loaded module X; first use will automatically load that module"

### Trigger Semantics

- **Event stubs**: Registered with the corresponding event manager at an extremely low priority (`ACTIVATION_STUB_PRIORITY`),
  firing as a fallback after all regular handlers; after activation, the current event is forwarded to the module's real handlers
- **Command stubs**: Placeholder commands are registered; after activation, the placeholder is unregistered and the real command takes over the current trigger
- **Re-entrancy prevention**: `asyncio.Lock` guarantees that the module is activated only once under concurrent triggers
- **Scope filtering**: Stubs carry the module's owner identity and do not trigger when the module is not enabled for that Bot / session / platform
- **Failure semantics**: Failed activation enters a cooldown period (`ACTIVATE_RETRY_COOLDOWN_SECS`, 30 seconds);
  events are short-circuited during the cooldown to avoid repeated attempts; after the cooldown ends, the next trigger retries automatically, with the stub retained throughout
- **Deduplication**: When commands with the same name are declared as a mix of shorthand + dict, they are deduplicated (dict takes precedence); a dict missing `name`,
  or an event `detail_type` mistakenly written as a dict, produces a warning and is ignored

> For the architecture diagram and complete semantics, see [Architecture Overview](../architecture.md#event-driven-lazy-activation-activate_on-trigger-architecture).

## Lazy-Load Dormancy (dormant_after)

> [!NOTE]
> This feature requires ErisPulse **2.11.0+**.

After a lazily-activated module has been idle for a long time, the framework can put it into **dormancy**: runtime resources are released (owned tasks / connections / event registrations),
while the lazy-load proxy and registration stubs are kept — the module returns to the "registered but not loaded" state, and the next attribute access /
`module.call` / `activate_on` event **transparently wakes it up** (re-instantiating it and running `on_load`),
with no wake-up API needed. The system state after dormancy is exactly the same as "never activated".

### Declaration

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=True,
        dormant_after="30m",   # Auto-dormant after 30 minutes idle; not declared = never dormant (default)
    )
```

The duration syntax is exactly the same as the `cooldown` of command governance (`90s` / `1h30m` / `1d`). The sweeper scans at fixed intervals
(60 seconds), so the actual dormancy time = threshold + at most one scan interval; you can also put a module to sleep manually at any time:
`await sdk.module.sleep("module_name")`. Explicit `unload` still performs a full unload (the lazy proxy is removed as well).

### State Continuation

Before dormancy, the framework triggers `on_before_unload(reason="dormant")` (the first step of the unload pipeline, with resources still intact);
the module saves its state to `sdk.storage` and restores it in `on_load` after wake-up:

```python
async def on_before_unload(self, event):
    if event["reason"] in ("dormant", "reload", "disable"):
        await self.sdk.storage.aset(f"{self._module_name}:counter", self._count)

async def on_load(self, event):
    self._count = await self.sdk.storage.aget(f"{self._module_name}:counter") or 0
```

### Semantics and Boundaries

- **Dependency safety**: Dependents of a lazy module access it via the persistent proxy (`sdk.<Name>`) or `module.call`,
  and behavior is consistent before and after dormancy; directly holding references to real instances is an anti-pattern (visible to the leak auditor)
- **Events not delivered**: A dormant module no longer receives events — modules that need event-based wake-up should also declare `activate_on`
  (the event wakes the module first, then is forwarded); when troubleshooting "commands not responding", check whether the module is in a dormant state
- **Wake-up failures are self-healing**: A failed wake-up (re-initialization) enters a 30-second cooldown; after the cooldown, the next access retries automatically,
  without permanent failure

## Configuring Lazy Loading

### Global Configuration

Enable/disable global lazy loading in the configuration file:

```toml
[ErisPulse.framework]
enable_lazy_loading = true  # true = enable lazy loading (default), false = disable lazy loading
```

### Module-Level Control

Modules can control the loading strategy by implementing the `get_load_strategy()` static method:

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """Returns the module loading strategy"""
        return ModuleLoadStrategy(
            lazy_load=False,  # Returning False means immediate loading
            priority=100      # Loading priority; higher values mean higher priority
        )
```

## Using Lazy-Loaded Modules

### Basic Usage

For developers, lazy-loaded modules are almost indistinguishable from regular modules in usage:

```python
# Access a lazy-loaded module via the SDK
from ErisPulse import sdk

# The following access triggers the module's lazy loading
result = await sdk.my_module.my_method()
```

### Unified Module Access Entry Point

Whether accessed via SDK attributes, module manager attributes, or queried via `module.get()`,
for lazy-loaded modules that are "registered but not yet loaded", the same lazy-loading proxy is returned; accessing its attributes is what actually triggers initialization:

```python
# All three approaches return the lazy-loading proxy (when the module is not loaded), with consistent, transparent behavior
sdk.my_module          # Entry point that triggers loading
sdk.module.my_module   # Also returns the lazy-loading proxy
sdk.module.get("my_module")  # Also returns the lazy-loading proxy; it does not itself trigger loading

# Only accessing any attribute of the proxy actually initializes the module
result = await sdk.my_module.my_method()
```

`module.get()` is a **query** interface and does not itself trigger loading:
- Module loaded → returns the real instance
- Module registered but not loaded → returns the lazy-loading proxy (initialization occurs on attribute access)
- Module not registered → returns `None`

To explicitly trigger loading, use `await sdk.load_module("my_module")`.

### Asynchronous Initialization

For modules that require asynchronous initialization, explicit loading is recommended first:

```python
# Explicitly load the module first
await sdk.load_module("my_module")

# Then use the module
result = await sdk.my_module.my_method()
```

### Synchronous Initialization

For modules that do not require asynchronous initialization, direct access works:

```python
# Direct access automatically initializes synchronously
result = sdk.my_module.some_sync_method()
```

## Best Practices

When choosing a loading strategy, refer to the following decision flow:

```mermaid
flowchart TD
    A["Module declaration<br/>get_load_strategy()"] --> B{"Must be ready at startup<br/>or high-frequency triggers?"}
    B -->|"Yes"| C["lazy_load=False<br/>immediate loading"]
    B -->|"No"| D{"Registers command / event handlers?"}
    D -->|"Yes"| E["lazy_load=True + activate_on<br/>activates when an event/command arrives"]
    D -->|"No"| F["lazy_load=True<br/>loads on first attribute access"]
    C --> G["Calls on_load() at startup"]
    E --> H["Registers stub → instantiates on trigger"]
    F --> I["LazyModule proxy"]
```

### Scenarios Where Lazy Loading Is Recommended (lazy_load=True)

- Passively invoked utility modules (e.g., data query modules, format converters, etc. — only needed when called by other modules)
- Modules that register command/event handlers but are not used frequently — declare triggers with `activate_on`; the module is automatically activated when the first matching event/command arrives, without giving up lazy loading

### Scenarios Where Disabling Lazy Loading Is Recommended (lazy_load=False)

- Modules that need to be ready immediately at startup (e.g., core modules that provide foundational services for other modules)
- Frequently triggered listeners (need to process every message) — `activate_on` forwarding incurs a one-time activation overhead; immediate loading is more direct in high-frequency scenarios
- Scheduled task modules
- Modules that must be initialized at application startup

> The `priority` parameter controls the initialization order among immediately-loaded modules; higher values are initialized first. Modules with the same priority are loaded in registration order.

## Notes

1. If your module uses lazy loading and no other module ever calls it within ErisPulse, your module will never be initialized.
2. If your module contains components such as Event listeners or other actively listening components, you have two options: declare `activate_on` triggers (keeping lazy loading, automatically activating when events arrive), or declare that it needs to be loaded immediately (`lazy_load=False`); otherwise your module's normal operation will be affected.
3. We do not recommend disabling lazy loading unless you have special needs; otherwise it may cause problems such as dependency management and lifecycle event issues.
4. In the `activate_on` command dict declaration, `name` must match the real command name registered by `@command()` in the module's `on_load` — otherwise, after the module is activated, the placeholder command is unregistered and a command whose declaration does not match its implementation will not exist.



### 国际化（i18n）系统

# Internationalization (i18n) System

> [!TIP]
> **When to read this**: When you need multi-language content, translation registration, or language detection. Skip if not needed, as it does not affect the use of other features.

ErisPulse v2.5.0 includes full internationalization support. The framework core and CLI interface can automatically switch display text based on your system language, and external modules can register their own translations.

## Supported Languages

| Language | Code | Description |
|----------|------|-------------|
| Simplified Chinese | `zh-CN` | Default language (native framework language) |
| Traditional Chinese | `zh-TW` | Traditional Chinese (Hong Kong / Macau / Taiwan) |
| English | `en` | English (fallback language) |
| 日本語 | `ja` | Japanese |
| Русский | `ru` | Russian |

## Quick Experience

### Switch via Environment Variable

```bash
# Windows PowerShell
$env:ERISPULSE_LANG = "en"
epsdk run

# macOS / Linux
ERISPULSE_LANG=ja epsdk run
```

### Switch via Configuration File

Add the following to `config/config.toml`:

```toml
[ErisPulse.i18n]
language = "zh-TW"
```

Set to `"auto"` (default) to automatically detect the system language.

### Switch Manually in Code

```python
from ErisPulse import i18n

# Manually set language
i18n.set_language("en")
print(i18n.get_language())  # "en"

# Reset to automatic detection
i18n.reset_language()
```

---

## Language Detection Mechanism

The framework detects user language in the following priority order:

1. **Environment Variable `ERISPULSE_LANG`** — Highest priority, used for testing and temporary switching
2. **Windows API** — `GetUserDefaultLocaleName` (Windows only, unaffected by tools like Git Bash that override `LANG`)
3. **Environment Variables** — `LANGUAGE` > `LC_ALL` > `LC_MESSAGES` > `LANG` (Unix/macOS standard)
4. **System Locale** — `locale.getlocale()` / `locale.getdefaultlocale()`
5. **Fallback** — en (English)

### Nearest Mapping Principle

When the detected language is not an exact match, it is mapped to the closest supported language:

- `zh-TW`, `zh-HK`, `zh-MO`, `zh-Hant` → **Traditional Chinese**
- All other `zh-*` (e.g., `zh-CN`, `zh-SG`) → **Simplified Chinese**
- `en-US`, `en-GB`, `en-AU`, etc. → **English**
- `ja-JP` → **Japanese**
- `ru-RU` → **Russian**
- Other unrecognized languages → **Simplified Chinese (fallback)**

---

## Using i18n in Modules

You can register translation text for your own modules, allowing your modules to support multiple languages.

### Recommended Approach: Declare Translation Keys via I18nClass (v2.7.0+)

Starting from v2.7.0, modules/adapters can declare translation keys by embedding a nested class `I18nClass`, similar to declaring `ConfigClass`. The framework will automatically register all declared translation keys during loading, eliminating the need to manually call `i18n.register()`.

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases import BaseConfig, BaseI18n, BaseModule, I18nKey


class MyModule(BaseModule):
    # Configuration class (optional)
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="欢迎",
            metadata={
                # This references the i18n key mymodule.welcome_msg
                "description": {"i18n": "mymodule.welcome_msg", "default": "Welcome message"},
            },
        )

    # Translation key collection class (optional)
    # Declared keys will be automatically registered by the framework, taking precedence over ConfigClass-generated defaults
    class I18nClass(BaseI18n):
        # Property names are automatically concatenated to form the full key path: <module name>.<property name>
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # Language-agnostic fallback, not registered to any language
            zh_CN="欢迎消息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
            zh_TW="歡迎訊息",
        )
        # Other translation keys used in business logic
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="你好，{name}！",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )

        # You can also explicitly specify the full key path (not using property name concatenation)
        custom: I18nKey = I18nKey(
            key="mymodule.deep.nested.key",
            default="Default text",
            zh_CN="默认文本",
            zh_TW="預設文本",
            en="Default text",
            ja="デフォルトテキスト",
            ru="Текст по умолчанию",
        )
```

#### Why is I18nClass Recommended?

| Scenario | Manual i18n.register() | I18nClass Declarative |
|----------|------------------------|-----------------------|
| i18n keys referenced in configuration descriptions | Must be manually registered, and must be done before configuration generation | Framework automatically registers before configuration generation |
| Multi-language translation declarations | Scattered across various on_load() methods |集中 in a class, clearly visible |
| Key naming consistency | Prone to typos | Property names as key suffixes, IDE can auto-complete |
| Cleanup on unload | Must manually unregister_domain() | Framework uses unified domain registration |

#### I18nClass Key Path Rules

- **Default**: Use ``<module registration name>.<property name>`` as the full key path
  - Example: Module name is ``MyModule``, property ``welcome`` → key path ``MyModule.welcome``
- **Explicit**: Specify any dot-separated path via the ``I18nKey(key="...")`` parameter
  - Suitable for deeply nested key names (e.g., ``mymodule.config.basic.token``)

#### Using in Adapters

Adapters also support `I18nClass`, with the same usage:

```python
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey


class MyAdapter(BaseAdapter):
    @dataclass
    class ConfigClass(BaseConfig):
        endpoint: str = field(
            default="",
            metadata={
                # Configuration description references the adapter.MyAdapter.endpoint key
                "description": {"i18n": "MyAdapter.endpoint", "default": "API address"},
            },
        )

    class I18nClass(BaseI18n):
        # Central declaration of configuration description references and other business keys' multi-language translations
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
```

The `I18nClass` of an adapter is automatically registered during the `__init__` phase (before configuration template generation), ensuring that i18n keys referenced in configuration descriptions are available.

### Manual Registration of Custom Translations (Old Approach)

If you do not use `I18nClass`, you can directly call `i18n.register()` to register translation text.

```python
from ErisPulse import i18n

# Register Chinese translation
i18n.register("zh-CN", {
    "my_module.welcome": "欢迎使用我的模块！",
    "my_module.goodbye": "再见！",
    "my_module.hello": "你好，{name}！",
}, domain="my_module")

# Register English translation
i18n.register("en", {
    "my_module.welcome": "Welcome to my module!",
    "my_module.goodbye": "Goodbye!",
    "my_module.hello": "Hello, {name}!",
}, domain="my_module")
```

### Using Translations

```python
from ErisPulse import i18n

# Simple translation
i18n.t("my_module.welcome")  # Automatically uses current language

# With formatted parameters
i18n.t("my_module.hello", name="Alice")

# Specify default value (returned if translation key does not exist)
i18n.t("my_module.unknown_key", default="Default text")
```

### Using in Module Class

```python
from dataclasses import dataclass, field
from ErisPulse import i18n
from ErisPulse.Core.Bases import BaseConfig, BaseModule

@dataclass
class MyModuleConfig(BaseConfig):
    welcome_msg: str = field(
        default="欢迎",
        metadata={
            "description": {"i18n": "my_module.welcome_msg", "default": "Welcome message"},
            "ui": {"widget": "text", "group": "basic", "order": 1},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def on_load(self, event):
        # Dynamically read configuration (reflects latest value on each access)
        self.logger.info(self.cfg.welcome_msg)
        self.logger.info(i18n.t("my_module.welcome"))

    @command("hello")
    async def hello_handler(self, event):
        name = event.get_user_nickname() or "friend"
        await event.reply(i18n.t("my_module.hello", name=name))

    async def on_unload(self, event):
        pass
```

### Unregistering Translations

```python
# Unregister all translations in a domain
i18n.unregister_domain("my_module")
```

---

## Multi-language Configuration Fields

Starting from v2.5.2, configuration Schema fully supports i18n. All user-visible text fields can reference i18n keys, and WebUI and other consumers will automatically resolve them to corresponding text based on the current language.

### Supported i18n Fields

| Field | Location | Description |
|-------|----------|-------------|
| `description` | field metadata | Field description |
| `options[].label` | `ui.options` | Select control option labels |
| `placeholder` | `ui.placeholder` | Input field placeholder |
| `group_labels` | `_schema_meta` | Group display name (Dashboard section title) |

All use the `{"i18n": "key", "default": "text"}` format. Pure strings are passed through as-is (for backward compatibility).

### Declaring i18n Fields

All user-visible text fields support i18n:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    # i18n for description
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Platform Token"},
            "required": True,
            "secret": True,
            "ui": {
                "widget": "password",
                "group": "basic",
                "order": 1,
                # i18n for placeholder
                "placeholder": {"i18n": "my_adapter.token.ph", "default": "Enter Token"},
            },
        },
    )
    # i18n for options label
    mode: str = field(
        default="a",
        metadata={
            "description": {"i18n": "my_adapter.mode", "default": "Operation mode"},
            "ui": {
                "widget": "select",
                "group": "basic",
                "order": 2,
                "options": [
                    {"label": {"i18n": "my_adapter.mode.a", "default": "Mode A"}, "value": "a"},
                    {"label": {"i18n": "my_adapter.mode.b", "default": "Mode B"}, "value": "b"},
                ],
            },
        },
    )

    # i18n for group_labels (group display name)
    _schema_meta = {
        "group_labels": {
            "basic": {"i18n": "my_adapter.group.basic", "default": "Basic Settings"},
        }
    }
```

`default` is the fallback text — displayed when translation is not registered or lookup fails.

### Secret Masking and Configuration Validation

Fields marked as `"secret": True` will automatically receive **masking protection** (from v2.7.0 onwards):

- **Template generation masking**: When `dataclass_to_toml_with_comments()` generates configuration templates, secret field values are not written to the file (empty placeholders are used), preventing sensitive information from being written to disk
- **General masking utility**: `redact_secret(value)` replaces non-empty values with `***`, returns empty values as-is, and can be used in scenarios such as logging output

```python
from ErisPulse.Core.Bases.config_schema import redact_secret

redact_secret("sk-xxxxxx")  # '***'
redact_secret("")           # ''
```

**Configuration validation** (`validate_config()`) includes non-empty checks for `required` fields, and from v2.7.0 onwards supports:

| Validation | Metadata | Example |
|------------|----------|---------|
| Type match | Field declaration type | `int` field with string input raises an error |
| Enum constraint | `ui.options` or top-level `options` | Value must be one of the allowed options |
| Numeric range | Top-level `min` / `max` | `metadata={"min": 1, "max": 65535}` |

```python
from ErisPulse.Core.Bases.config_schema import validate_config

@dataclass
class C(BaseConfig):
    mode: str = field(default="a", metadata={"ui": {"widget": "select", "options": ["a", "b"]}})
    port: int = field(default=80, metadata={"min": 1, "max": 65535})

errors = validate_config(C(mode="x", port=70000))  # Two errors: enum + range
```

### Registering Configuration Translations

Configuration field i18n keys are registered the same way as regular translation keys using `i18n.register()`:

```python
from ErisPulse import i18n

# Register Chinese (same as default, can be different)
i18n.register("zh-CN", {
    "my_adapter.token": "平台 Token",
}, domain="my_adapter")

# Register English
i18n.register("en", {
    "my_adapter.token": "Platform Token",
}, domain="my_adapter")
```
> **Recommended approach**: Use `I18nClass` to declare translation keys, as the framework will automatically register them (see the "Recommended Approach" section above),
> eliminating the need to manually call `i18n.register()` or `register_config_i18n()`.

A convenient function `register_config_i18n()` is also provided, which automatically extracts keys from the configuration class and registers them:

```python
from ErisPulse.Core.Bases.config_schema import register_config_i18n

# Automatically extract description.default as zh-CN translation
register_config_i18n(MyAdapterConfig, "zh-CN")

# Manually provide English translation
register_config_i18n(MyAdapterConfig, "en", {
    "my_adapter.token": "Platform Token",
})
```

### How WebUI Consumes

The schema returned by `get_config_schema()` passes through the i18n dictionary as-is. The WebUI frontend can resolve it using `i18n.t()` based on the current language.

If the server needs to directly resolve to a string (e.g., for a frontend that does not support i18n), use `resolve_config_schema()`, which resolves `description`, `options[].label`, `placeholder`, and `group_labels` to the current language's text:

```python
from ErisPulse.Core.Bases.config_schema import resolve_config_schema

# All i18n fields are resolved to the current language's string
schema = resolve_config_schema(MyAdapterConfig)
print(schema["fields"]["token"]["description"])    # "平台 Token" or "Platform Token"
print(schema["fields"]["token"]["placeholder"])   # "请输入 Token" or "Enter Token"
print(schema["fields"]["mode"]["options"][0]["label"])  # "模式A" or "Mode A"
print(schema["group_labels"]["basic"])             # "基本设置" or "Basic"
```

> `BaseConfig`, `BotAccountConfig`, `register_config_i18n()`, `resolve_config_schema()`
> and other types and utility functions are actually defined in `ErisPulse.Core.Bases.config_schema`.
> `ErisPulse.runtime.config_schema` is retained as a compatibility shim,
> **recommended to import uniformly from `ErisPulse.Core.Bases`** (except i18n translation key-related types,
> which are located in `ErisPulse.Core.Bases.i18n_schema`).

## API Reference

### I18nManager

#### Core Methods

| Method | Description |
|--------|-------------|
| `t(key, default=None, **kwargs)` | Get translated text (`gettext()` is an alias) |
| `set_language(lang)` | Manually set language |
| `get_language()` | Get current language |
| `reset_language()` | Reset to automatic detection (and re-detect environment) |
| `get_supported_languages()` | Get list of all supported languages |
| `has_translation(key, lang=None)` | Check if translation key exists |
| `register(lang, translations, domain)` | Register custom translation |
| `unregister_domain(domain)` | Unload all translations in specified domain |
| `reload()` | Reload built-in translations and re-detect language |

#### `t()` Method Details

```python
def t(self, key, /, default=None, **kwargs):
```

- `key` — Translation key (positional argument only, does not conflict with `key=` in `**kwargs`)
- `default` — Default value returned if translation does not exist, defaults to `None` (returns key name itself)
- `**kwargs` — Formatting arguments to fill placeholders in translation values

Example:

```python
# Translation definition: "greeting": "你好，{name}！欢迎来到{place}。"
i18n.t("greeting", name="Alice", place="ErisPulse")
# Returns: "你好，Alice！欢迎来到ErisPulse。"
```

### BaseI18n / I18nKey (Declarative Translation Keys)

Starting from v2.7.0, `ErisPulse.Core.Bases` provides a class attribute-based translation key declaration tool (recommended to import uniformly from `ErisPulse.Core.Bases`):

> ``I18nKey.default`` is a **language-agnostic fallback text**, not registered to any language.
> To make translations effective, at least one language parameter must be explicitly provided (``zh_CN=`` / ``en=`` / ``ja=`` etc.).
> This allows developers from different countries to freely use their native language to fill in ``default``, and the framework does not make any assumptions.

| Name | Description |
|------|-------------|
| `I18nKey(default, *, key=None, zh_CN, zh_TW, en, ja, ru)` | Single translation key declaration, `default` is language-agnostic fallback |
| `BaseI18n` | Translation key collection base class (naming aligned with `BaseConfig`), sub-classes declare multiple `I18nKey` as class attributes |
| `BaseI18n.register(prefix="", domain="app")` | Class method: register all declared keys to the i18n system |
| `key` | Alias for `I18nKey` (more concise writing) |

Example usage:

```python
from ErisPulse.Core.Bases import BaseI18n, key

class MyKeys(BaseI18n):
    # Concise alias writing
    hello = key(
        default="Hello",
        zh_CN="你好",
        zh_TW="你好",
        en="Hello",
        ja="こんにちは",
        ru="Привет",
    )
    bye = key(
        default="Bye",
        zh_CN="再见",
        zh_TW="再見",
        en="Bye",
        ja="さようなら",
        ru="До свидания",
    )

# Standalone usage (manual registration)
MyKeys.register(prefix="myapp.", domain="myapp")
```

### Accessing via SDK Instance

```python
from ErisPulse import sdk

# sdk.i18n and directly imported i18n are the same object
sdk.i18n.set_language("en")
print(sdk.i18n.t("core.sdk.init.starting"))
```

---

## Runtime Configuration

### Reading i18n Configuration via Configuration API

```python
from ErisPulse.Core.Bases import I18nConfig
from ErisPulse.runtime import get_i18n_config

config = get_i18n_config()
print(config["language"])  # "auto" or specific language code

# I18nConfig is a dataclass, can be used to generate configuration templates
schema = I18nConfig.__dataclass_fields__
```

### Configuration Item Explanation

In the `[ErisPulse.i18n]` section of `config/config.toml`:

```toml
[ErisPulse.i18n]
# Display language, possible values:
# - "auto"      — Automatically detect system language (default)
# - "zh-CN"     — Simplified Chinese
# - "zh-TW"     — Traditional Chinese
# - "en"        — English
# - "ja"        — Japanese
# - "ru"        — Russian
language = "auto"
```

---

## Best Practices

### Translation Key Naming

It is recommended to use a dot-separated namespace format:

```
<module name>.<category>.<description>
```

For example: `my_module.command.hello_desc`, `core.adapter.start_failed`

### Multi-language Coverage

You do not need to provide translations for all languages at once. Missing languages will automatically fall back to English, and if English is also missing, the key name itself will be displayed.

### Dynamic Content

For dynamically generated content (such as usernames, quantities, etc.), use `{placeholder}` formatting:

```python
# Translation definition
"user_count": "Current online users: {count} people"

# Usage
i18n.t("user_count", count=len(users))
```

### Log Messages

If your module uses the framework's Logger, these messages will also automatically use the current language:

```python
self.logger.info(i18n.t("my_module.startup"))
```

---

## Relationship with CLI i18n

The CLI has an **independent** internationalization module (`ErisPulse.CLI.i18n`), which is completely decoupled from the framework core's internationalization module.

- **Core i18n** — Used by framework core modules, external modules can register translations
- **CLI i18n** — Used internally by the command-line interface, does not share translation data with Core

This design ensures that changes to CLI translations do not affect the stability of the framework core.



### 统一控制面（scope）

# Scope

> [!TIP]
> **When to read this**: When you need to control module availability, event admission, or outbound action restrictions. Skip if not needed, as it does not affect other features.

> **After reading you will know**: The configuration paths, priority levels, and rejection behaviors for the three scope dimensions (module availability / event admission / outbound actions), how to use the runtime API, and how to observe blocking (via the `scope.blocked` event).
>
> **This section does not cover**: Resource ownership and unloading (see [Ownership (owner) System](ownership.md)); command ACL and event overrides (see [Event Handling Introduction](../getting-started/event-handling.md)).

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope answers four questions: **Which modules are available, who's events are accepted, what text a module processes, and what outbound actions a module can perform**. Control is fully user-driven: at the top level during module / adapter / processor / outbound call registration (via configuration `ErisPulse.scope` or runtime `sdk.scope`), the event pipeline automatically reads and executes the rules at entry, processor filtering, and outbound gate.

| Dimension | Controls what | Rejection behavior | Configuration path |
|-----------|---------------|--------------------|--------------------|
| **① Module** | Which modules are available (platform / Bot / session three levels) | Filtered modules do not trigger or respond (broadcast `scope.blocked` event on block; matched commands are still claimed and blocked) | `scope.platforms / bots / sessions` |
| **② Identity** | Whether to accept events (adapter / Bot / session / user four levels) | Completely discard at entry (broadcast `scope.blocked` event on block) | `scope.identity.*` |
| **③ Outbound** | Which outbound calls a module can initiate (message / API / request, method-level white/blacklists) | Fail response (`retcode=34601`) | `scope.actions` |

> **Related systems**: Commands are special message event handlers, their user whitelists and blacklists (ACL) and implementation parameter overrides are self-managed by the command system (`ErisPulse.event.command`), see [Event Handling Introduction](../getting-started/event-handling.md) and [Configuration Guide](../user-guide/configuration.md).

> **Bot-level key syntax**: The keys for `scope.bots` / `scope.identity.bots` are platform Bot user IDs (event `self.user_id`, fallback to `self.account_id` if missing). The `self.account_id` in events (account name) is for outbound account routing context (`Using` / `Api` / `get_file`), not used for inbound Bot-level binding; runtime can get the bound key via `event.get_self_bot_id()` / `scope.bot_id_from_event(event)`, and outbound account identifiers via `event.get_self_account_id()` / `scope.account_id_from_event(event)`. Historically written Bot-level bindings based on account name fall back to matching when the main key is not matched (warning once per platform per account name to prompt migration); after migration to user ID, warnings disappear.

{!--< tips >!--}
1. Import the singleton via `from ErisPulse.Core import scope` (`sdk.scope` is the same object)
2. Decision: `scope.is_allowed(...)` / `scope.is_identity_allowed(...)` /
   `scope.is_action_allowed(...)` correspond to the three gates ①②③
3. Read/write: dimension-specific parameter methods (IDE can auto-complete) —
   `scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`;
   There are also dictionary-style fallback methods `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)`
4. Event handler text condition overrides are found in
   [Event Handling Introduction · Event Overriding](../getting-started/event-handling.md#event-overriding-does-not-change-module-code-to-override-behavior-of-any-event-type)
   ; command ACL / parameter overrides are found in [Event Handling Introduction](../getting-started/event-handling.md)
{!--< /tips >!--}

## Matching Entry Syntax (Unified across the system)

All "name lists" in scope (module names, identity keys, outbound entries) share the same matching syntax
(`ErisPulse.Core.text_match`):

| Syntax | Example | Description |
|--------|---------|-------------|
| Exact name | `"Chat"` | Full value comparison, **case-insensitive** |
| Glob | `"Tool*"`、`"spam_*"` | `*` matches any string / `?` matches a single character / `[seq]` matches a character set, case-insensitive |
| Regex | `"re:^Danger.*"` | Prefix with `re:` to declare a regex, `search` matches, default case-insensitive |

- Invalid regexes **silently degrade** to "no match" (no error thrown, no crash)
- Decorator parameters (`pattern=` / `regex=`) have fixed semantics: `pattern` is a glob, `regex` is the raw regex source
  (without `re:` prefix); regex entries in scope configuration **must** have the `re:` prefix

## Global Fallback: `default_allow`

`default_allow` is the **single global fallback switch** (default `true`),
affecting two decision dimensions uniformly:

- **Module dimension**: If no binding is matched → `default_allow` decides allow / deny
- **Identity dimension**: If no policy is matched → `default_allow` decides allow / deny

Setting it to `false` enables "implicit deny" strict mode: whitelist management,
**everything not explicitly allowed is denied**.

> **Exception**: The outbound dimension **is not affected** by `default_allow`—it is an independent tightening switch,
> defaulting to full allow, only explicit rules restrict (framework-level owner-empty calls always allow).
> This strict global mode won't accidentally cut off all module message replies.
> Command ACL has its own `ErisPulse.event.overrides.acl_default_allow` fallback, independent of this.

## Configuration File

```toml
[ErisPulse.scope]
default_allow = true        # Global fallback (false = implicit deny strict mode)
cache_size = 1024           # LRU cache size

# ── ① Module dimension (priority: session > Bot > platform) ──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # Whitelist: exact name / glob / re: regex
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # Append on top of platform-level binding (default is overall override)
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② Identity dimension (priority: user > session > Bot > adapter) ──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # Drop all events from this adapter
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # Table names support glob / re: regex
deny = true

# ── ③ Outbound dimension (default full allow, only explicit rules restrict) ──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # Disable all sending
api = { allow = ["get_*"] }                               # Only allow standard query APIs
request = { deny = true }                                 # Disable request handling
```

## ① Module Dimension

**In a sentence**: Control "which modules are available in this context" by platform / Bot / session bindings, filtered modules do not trigger or respond (matched commands are still claimed and blocked).

Answer "which modules are available in a given context." By default, all are open; filtering starts only after configuration bindings are set,
**modules and adapters require no changes**.

```mermaid
flowchart TD
    A["Event arrives at a module's handler/command"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"Parse chain: session-level > Bot-level > platform-level<br/>(if sub-level merge = true, merge entries step-by-step)"}
    C -->|"Matched"| D["Blocked matched → Deny<br/>modules non-empty → Only whitelist allowed<br/>Both empty → default_allow"]
    C -->|"Not matched"| E["default_allow (default true = allow)"]
    D -->|"Deny"| Z["No reply<br/> (broadcast `scope.blocked` lifecycle event; matched commands still blocked)"]
```

- **Parse priority**: session-level > Bot-level > platform-level, higher priority bindings **fully override** lower ones;
  if a sub-level binding sets `merge = true`, it becomes a **per-entry union** with lower levels (each of `modules` / `blocked` is merged,
  `merge` itself is a control key, not counted as an entry)
- **Default semantics**: Filtered module commands and handlers do not trigger or reply, visible in TRACE-level logs
  (`core.scope.denied`); blocking also broadcasts the `scope.blocked` lifecycle event (subscribe
  to observe who is blocked and why); matched **commands** are still claimed and blocked—the command text is no longer passed to
  lower-level message handlers, eliminating the ambiguity of "command denied then message handler responds again" double response
- **Framework-level handlers** (`scope_exempt=True` or owner is empty) are unaffected; module names that are empty (framework-level resources) are always allowed
- **Session-aware help and command queries**: Command query APIs (`command.help` /
  `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`,
  and `module.get_commands_overview`) all support optional `event=` or explicit
  `platform=` / `bot_id=` / `session_id=` keywords—commands from modules unavailable in the current session
  no longer appear in the results (`get_command` returns None, single command help is treated as "unregistered",
  consistent with default semantics); if no context is provided, full behavior is maintained

### Binding Inheritance (merge)

The default full override semantics are clear and predictable; when you need to **append** on top of an upper-level binding, set `merge = true` in the sub-level:

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # Platform-level: allow Chat, Tool

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # The effective modules for this Bot = ["Chat", "Tool", "Music"]
```

- **Merge rules**: `modules` and `blocked` are merged **entry by entry**; `blocked` still takes precedence over `modules` within a binding
- **Chained merging**: Platform → Bot → Session, each level independently decides whether to `merge` or override

## ② Identity Dimension (Event Admission)

**In a sentence**: Control event admission by user / session / Bot / adapter strategies at the distribution entry, completely discarding events that shouldn't be received, with `deny` taking precedence over `allow`.

Answer "whose events are received." Events denied at the **distribution entry** are completely discarded—
they don't enter middleware or any handler (including framework-level handlers), visible only in TRACE-level logs (`core.scope.identity_denied`).

- **Parse priority**: user > session > Bot > adapter, take the most specific configured strategy; `deny` takes precedence over `allow`
- Each identity has one binding, with a binary strategy: `allow = true` or `deny = true`; identity ID (adapter name / Bot ID / session ID / user ID) serves as the table name
- Identity ID as table name supports glob / regex (e.g., `"spam_*"` to block a batch of spam users)
- Typical use case—上级 deny, individual allow for "exceptional allowance":

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # Even if adapter-level denied, u_admin's events are still allowed
```

## ③ Outbound Dimension (Restricting Module Outbound Calls)

**In a sentence**: Restrict module-initiated outbound calls (messages / API / requests) with method-level white/blacklists, rejected calls do not initiate any network request and directly return `retcode=34601`.

Constrain **outbound actions** initiated by modules: message sending / standard API actions / request operations.
Three action types correspond to underlying DSLs: `Event.reply` and `Send` (send), `Api` / `call_api` (api), and `Request`'s accept/reject (request). Outbound calls initiated by modules during event handler execution carry the module owner, and are uniformly judged by this dimension.

### Rule Forms (Inline Table)

Each action's rule is an inline table: `{ allow = [...], deny = true|[...] }`.
Only one rule per action is allowed (TOML keys are not repeatable, choose either full deny or fine-grained):

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # Disable all sending (Event.reply / Send DSL)
# Or fine-grained method-level: send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # Only allow query-type standard APIs
# Or action-level blacklist: api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # Disable request handling accept/reject
```

- `send` entries match **send method names** (`Text` / `Image` / `File` ...),
  `api` entries match **standard action names** (`get_group_info` / `set_group_name` ...)
- Entries support exact names / glob / `re:` regex (consistent with system-wide matching syntax, case-insensitive)
- Writing `allow` as a single string is equivalent to a single-entry list: `send = { allow = "Text" }`

### Decision Semantics

**Default is full allow**—unconfigured or owner-empty (internal framework calls) are allowed.
After configuration, rules are judged in the following order:

1. `deny = true` → Deny
2. `deny` list matches the call name → Deny
3. `allow` list is non-empty and the call name is not matched (or the call has no name) → Deny
4. Otherwise, allow

Rejected calls do not initiate any network request, directly returning the standard failure response
(`retcode = 34601`, see [api-response §5.3](../standards/api-response.md#53-framework-extended-return-code-34xxx-customized-low-three-digits-of-platform-error-segment)).

```python
# Runtime API
sdk.scope.set_action("MyModule", "send", deny=True)              # Disable all message sending
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # Allow only text messages
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # Judged by rules
sdk.scope.delete_action("MyModule", "send")                      # Restore allow
sdk.scope.get_action("MyModule", "send")                         # Current rule for this action
```

## Runtime API

The scope runtime API is layered into three parts: **decision** (three questions), **dimension-specific read/write** (each dimension has `set` / `get` / `delete` parameterized methods, fully type-annotated, IDE can auto-complete), and **dictionary-style fallback** (dot-paths to access any section directly).

```python
from ErisPulse import sdk

scope = sdk.scope
```

### Decision (Three Questions)

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① Module dimension
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # With session-level
scope.is_allowed("onebot11", "123456", None)                   # Framework-level resource -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② Identity dimension

scope.is_action_allowed("MyModule", "send")                    # ④ Outbound dimension
scope.is_action_allowed("MyModule", "send", name="Image")      # Fine-grained method-level
```

### ① Module Dimension

```python
# Binding (hierarchy determined by parameters: session_id > bot_id > platform-level)
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # Platform-level
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # Session-level
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # Union with existing entries
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # Runtime only

# Read / Delete
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` is **write-time union** (merges entries with existing bindings at this level); the `merge = true` configuration key during cross-level parsing is described in the earlier section on [Binding Inheritance](#binding-inheritance-merge)—these are independent mechanisms.

> **Runtime binding (persist=False) semantics**: Runtime bindings are stored in a separate overlay layer,
> **any subsequent configuration write / hot reload will not overwrite them** (the configuration tree is rebuilt and automatically reapplied in write order, including runtime deletions). They are not persisted to disk, and are lost after process restart; runtime bindings written by a module are cleaned up when the module is unloaded. Subsequent `persist=True` writes (user-persistent semantics) to the same path will replace runtime rules.

### ② Identity Dimension

```python
# Binding strategies (hierarchy determined by parameters: user > session > bot > adapter; allow / deny selected)
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # Key supports glob / re: regex
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# Read / Delete
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ Outbound Dimension

```python
# Set restriction rules (allow: str|list; deny: bool|str|list; whole rule replacement semantics)
scope.set_action("MyModule", "send", deny=True)                    # Disable all sending
scope.set_action("MyModule", "send", allow=["Text"])               # Allow only text messages
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # Disable management APIs

# Read / Delete
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} original rule
scope.delete_action("MyModule", "send")    # Remove single action
scope.delete_action("MyModule")            # Remove all action restrictions for this module
```

### General

```python
scope.get("platforms")   # Dictionary-style fallback: dot-path read any section
scope.topology()         # Full configuration tree (for Dashboard)
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # Clear all configurations (in-memory only)
```

### Advanced: Dictionary-style Dot-Path Fallback

Dimension-specific methods cover daily scenarios; when you need to directly access any node (or future added dimensions), use the dictionary-style API—`get` / `set` / `delete` accept dot-paths (deep dict merge, immediate read after write), and provide `scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` protocols:

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # Read (throws KeyError if not exists)
scope["platforms.onebot11"] = {...}  # Write
del scope["platforms.onebot11"]      # Delete
"actions.MyModule" in scope          # Existence check
```

## Observable Blocking: `scope.blocked` Event

When scope blocking (module filtering / identity rejection) occurs, a lifecycle event **`scope.blocked`** is broadcast,
making "who was blocked, at which level" subscribable, statable, and presentable in the Dashboard—blocking defaults
to no reply, but is no longer an opaque black box.

| Field | Description |
|-------|-------------|
| `dimension` | `"module"` (module dimension filtering) / `"identity"` (identity admission rejection) |
| `module` | The blocked module name (only module dimension) |
| `platform` / `bot_id` / `session_id` / `user_id` | The context where the block occurred |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"Blocked: {data['dimension']} {data.get('module') or data.get('user_id')}")
```

- The event is broadcast via `fire` background (zero overhead if no listeners, does not slow hot paths)
- Repeated blocking within the same cache hit **does not** broadcast again—each unique combination broadcasts only once when the cache expires
- Distinct from `adapter.event.blocked` (middleware rejection): the latter is event-level discard, this
  event is scope admission gate module / identity filtering

## Cache and Hot Reload

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` results are cached with **LRU cache**
  (`scope.cache_size` is adjustable), `set` / `delete` /
  configuration hot reload (`config.updated` / `config.set`) automatically invalidate
- All dimension configurations take effect immediately, no restart required
- Scope is "per-event" decision, not cross-event memory: configuration changes, next event follows new rules

## Configuration Format Validation

Configuration format is validated per section during load / hot reload: invalid sections (e.g., `platforms` written as a string), invalid outbound rules (e.g., `allow` written as a number), unknown action names, unknown top-level keys (e.g., `alow` with a typo) will output a **WARNING** and ignore the corresponding section / entry, while other valid configurations remain effective—incorrect writing no longer silently fails.

## Common Issues and Notes

### 1. Configuration Hierarchy and Overriding

- Module dimension: session-level > Bot-level > platform-level, **full override** (if sub-level `merge = true`, per-entry union).
  To "platform allows Chat, Bot adds Music", set `merge = true` in the Bot-level, or list both
- Identity dimension: user > session > Bot > adapter, take the **most specific** configured strategy (can do exception allowance)
- Command user whitelists and blacklists: exact command names take precedence over glob keys (see `event.overrides.acl`)

### 2. Module/Command Not Responding

First suspect scope rather than the module itself:

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 indicates blocking records
```

Filtered by default does not reply (module dimension and identity dimension, to avoid exposing rules), but broadcasts the `scope.blocked` lifecycle event, and statistics continue to accumulate;
commands rejected by ACL reply explicitly with "insufficient permissions".

### 3. Outbound Action Rejected When Troubleshooting

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 indicates blocked calls
```

Blocking is **explicit**: rejected calls return the standard failure response (`retcode = 34601`) without initiating a network request.

### 4. Session Identifier Isolation Across Platforms

The `(platform, session_id)` combination is the unique identifier. `scope.sessions.onebot11."789"`
only affects onebot11, not telegram with the same `789` session. The same applies to identity dimension user keys.

## Topology Tree API

`ModuleManager.get_topology()` and `AdapterManager.get_topology()` provide module/adapter ownership relationship data,
`sdk.get_topology()` aggregates them (including scope):

```python
from ErisPulse import sdk

topology = sdk.get_topology()
# {
#   "modules": {                                   # Module → owned resources
#     "Chat": {
#       "loaded": True, "enabled": True,
#       "commands": ["chat", "translate"],
#       "handlers": {"message": 2, "notice": 1},
#       "routes": {"http": ["/Chat/api"], "ws": [], "sse": []},
#       "lifecycle_hooks": 3,
#     }
#   },
#   "adapters": {                                  # Adapter → Bot → scope
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # Scope (module / identity / outbound actions)
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- Module topology aggregates commands registered by the module, event handlers, HTTP/WS/SSE routes, and lifecycle hooks, facilitating module resource tree visualization.
- Adapter topology aggregates status of each adapter, status of subordinate Bots, and platform-level/Bot-level scope bindings (module dimension).
- **JSON-safe output**: `get_topology(json_safe=...)` defaults to `True`, returning a structure directly serializable with `json.dumps`—module `info` retains only pure data in the `meta` sub-table (discarding `module_class` / `strategy` runtime objects), and other nodes (including arbitrary objects adapter authors embed in Bot `info`) are sanitized (class objects get `__name__`, unserializable objects fall back to `str()`). Dashboards / WebUI can directly serialize the return; for raw objects, pass `json_safe=False`.



### 归属权（owner）系统

# Ownership (Owner) System

> [!TIP]
> **When to read this**: when troubleshooting resource leaks, understanding the unload/cleanup chain, or declaring owned resources. Skip if not needed; it won't affect other features.

> **After reading you will know**: how the owner context automatically assigns resources, a full view of owned resources, the complete cleanup sequence during unload/disable, and which resources are not cleaned up with unload (design boundaries).
>
> **This article does not cover**: when resources "take effect" (see [Scope](scope.md)); recommended writing style for background tasks and forced cancellation boundaries (see [Lifecycle Management · Background Task Ownership and Automatic Cancellation](lifecycle.md#后台任务归属与自动取消)).

Ownership is the foundation for plug-and-play modules: all framework resources registered during module loading are automatically named, and all are reclaimed with a single click when the module is unloaded/disabled—module authors only need to declare resources, without writing manual cleanup logic.

> **Related systems**: Scope determines "whether resources take effect" during event dispatching, while ownership determines "who owns the resources and who gets cleaned up on unload" during the lifecycle. For more details on scope, see [Unified Control Plane (Scope)](scope.md); for background tasks, see [Lifecycle Management](lifecycle.md#后台任务归属与自动取消).

{!--< tips >!--}
1. Ownership is automatically recorded at the **moment of registration** via `current_owner`, requiring zero changes to module code.
2. Unload/Disable share the same cleanup chain (`_cleanup_module_registrations`), where failure in each step only triggers a warning, not interruption.
3. User-configured resources (persistent overrides / scope rules / command ACLs) are **not** cleaned up with module unload.
4. External handles hosted by utility modules can be attached to the cleanup chain via `on_cleanup(cb)`; when the other module is unloaded, the callback is automatically triggered (see [Guide to Utility Modules](#工具模块指南托管其它模块的句柄)).
{!--< /tips >!--}

## Owner Context Mechanism

The owner is passed through the context variable `current_owner` (`ErisPulse.runtime.context`):

```python
from ErisPulse.runtime import owner_scope, get_current_owner

with owner_scope("MyModule"):
    # All resources registered within this interval are automatically assigned to MyModule
    assert get_current_owner() == "MyModule"
```

The framework automatically injects the owner at the following times (module/adapter code does not need to manually wrap):

| Timing | Owner Value | Location |
|------|----------|------|
| Module `load()` | Module name | Instance + `on_load` throughout |
| Adapter `start()` / `restart()` | Platform name | Adapter startup throughout |
| `activate_on` lazy-load stub registration | Module name | Placeholder command/processor registration |
| Event handler execution | Processor's owning module name | handler / command entry re-injected |
| Entry script (`__main__`) top-level direct call to registration API | `__main__` (entry owner) | Implicit assignment when no owner context, see next section |

Re-injection during execution means that command processors declared in `on_load` that call registration APIs (e.g., `sdk.adapter.on()`, `overrides.*.set(persist=False)`) during their runtime are also automatically assigned to the module.

### Implicit Assignment for Entry Scripts

Embedded writing (directly writing handlers in `main.py`) has no module/adapter to carry it. When the top-level of the entry script directly calls registration APIs without an owner context, it is assigned to the entry owner `__main__`, overriding: commands, event handlers, `sdk.adapter.on()` / `middleware`, routes (decorators and `register_*_route`), route middlewares and home entries, lifecycle hooks, log subscriptions, master identity provider, custom session types, platform event method injection, conversation recovery factories, and connection registrations.

- **Recovery**: `ownership.reclaim("__main__")` recovers all at once; `sdk.uninit()` executes it automatically, and repeated `init()` / `uninit()` in the same process does not accumulate.
- **Visibility**: `ownership.counts("__main__")` checks registered resources; the entry owner persists with the process and is not counted in orphan scans.
- **Scope**: Resources from the entry script do not participate in module-level scope filtering (behavior is consistent with pre-assignment).
- **Execution**: During the entry handler's runtime, `current_owner == "__main__"`, and any background tasks derived from it are assigned to the entry owner.

Boundary: assignment only recognizes the **direct caller**—only when directly registered in the top level of the entry script, or within functions/handlers defined in the entry script, is it assigned. Resources registered in other files imported from the entry script (e.g., `handlers.py`) remain unassigned and need to be explicitly wrapped with `owner_scope("name")` for cleanup; background tasks created outside handlers have no assignment and are canceled by `sdk.uninit()`'s global fallback; route decorators still require explicit namespaces (`@sdk.router.get("MyApi", "/path")`).

### bind_owner: Embedding Assignment into Callbacks and Thread Entrances

`owner_scope` applies to code blocks; `bind_owner(fn)` embeds the context "into" the function itself—capturing `current_owner` at the moment of packaging, and thereafter, regardless of who or from which thread or event loop it is called, it executes with the original owner. New threads default to an empty context (Timer/watcher/third-party thread pool trigger paths `current_owner` is None), and tasks created within them do not enter the assignment table, so they cannot be canceled during module unload (one of the sources of cross-loop residue); after being packaged, assignment travels with it:

```python
from ErisPulse.runtime import bind_owner

class MyModule(BaseModule):
    async def on_load(self, event):
        # Before handing off to a third-party scheduler/thread pool, wrap it first:
        external_scheduler.submit(bind_owner(self._poll))

    async def _poll(self):
        # During runtime, current_owner == "MyModule", and it can be correctly reclaimed during unload
        ...
```

- `async` functions remain `async`, and owner is effective across all `await`; regular functions are only effective during synchronous execution.
- The framework's own entry points (`self.spawn()` / command handlers) are already automatically assigned ownership; this function is only used for **trigger paths outside the framework** (external schedulers, `threading.Timer`, callback registries, etc.).

## Full View of Owned Resources

All resources registered within the module's loading context are recorded and automatically reclaimed during unload/disable:

| Resource | Registration Method | Cleanup Call |
|------|----------|----------|
| Command | `@command()` / command dict declaration | `command.unregister_by_owner()` |
| Event Handler | `@message` / `@notice` / `@request` / `@meta` | `handler.unregister_by_owner()` |
| Adapter Event Listener | `sdk.adapter.on()` / `raw=True` | `adapter.unregister_handlers_by_owner()` |
| Adapter Middleware | `@sdk.adapter.middleware` | Same as above |
| Routes (HTTP/WS/SSE) | `router.http()` / `websocket()` / `sse()` | Dual fallback by namespace + owner |
| Route Middleware | `@router.middleware()` / `add_middleware()` | `router.unregister_all_by_owner()` |
| Dashboard Home Entry | `router.register_home_entry()` | `unregister_home_entries_by_owner()` |
| Custom Session Type | `register_custom_type()` | `unregister_custom_types_by_owner()` |
| Platform Event Method Injection | `register_event_method()` / `register_event_mixin()` | `unregister_event_methods_by_owner()` (automatically reclaimed during module unload, old closures no longer leak) |
| Background Task | `self.spawn()` | `cancel_owner_tasks()` |
| External Assignment Cleanup Hook (Utility Module Hosting) | `runtime.on_cleanup(cb)` | `run_owner_cleanups()` (triggered within the unload/disable/adapter shutdown chain) |
| Lifecycle Hook | `lifecycle.register()` | `lifecycle.unregister_by_owner()` |
| Master Identity Provider | `master.provider` | `master.unregister_by_owner()` |
| i18n Translation Key | `I18nClass` declaration (domain=module name) | `i18n.unregister_domain()` |
| Event Override (Runtime) | `overrides.*.set(persist=False)` | `overrides.unregister_by_owner()` |
| Interactive Session (wait_reply waiting / lease) | `event.wait_reply()` / `sdk.interaction.acquire()` | `interaction.cancel_by_owner()` (the waiting party immediately receives cancellation) |
| Context Data | `runtime/context` recorded by owner | Precise cleanup by module |

Corresponding resources on the adapter side (with platform name as owner) are reclaimed by `_cleanup_adapter_resources` during adapter `shutdown()` / `restart()`, plus:

| Resource | Cleanup Call |
|------|----------|
| Adapter's own `on()` handlers and middleware | `adapter.unregister_handlers_by_owner(platform)` |
| Platform Event Method Extension (`EventMixin`) | `unregister_platform_event_methods(platform)` |
| Custom Session Type | `unregister_custom_types_by_owner(platform)` |
| Interactive Session (wait_reply / lease suspended on this platform) | `interaction.cancel_by_platform(platform)` |
| i18n Translation Domain (domain=configuration key) | `i18n.unregister_domain(配置键)` |
| Fine-grained Namespace Route | `router.unregister_all_by_owner(platform)` |
| External Assignment Cleanup Hook | `run_owner_cleanups(platform)` |
| Resources registered via `track()` | `release_owner_tracked(platform)` |

## Unload/Disable Cleanup Sequence

`unload()` and `disable()` share the same cleanup chain (each step is independently try/except, failure only logs, **does not interrupt subsequent cleanup**):

```mermaid
flowchart TD
    A["unload / disable"] --> B["on_unload()（超时保护）"]
    B --> C["兜底取消后台任务（cancel_owner_tasks）"]
    C --> C1["外部归属清理钩子<br/>（工具模块 on_cleanup 登记，run_owner_cleanups 触发）"]
    C1 --> D["_cleanup_module_registrations<br/>＝ 归属权门面 ownership.reclaim_sync()"]
    D --> D1["i18n 翻译域"]
    D1 --> D2["路由：命名空间 + owner 兜底<br/>（按路由对象同一性精确删除，<br/>含中间件 / 首页入口）"]
    D2 --> D3["适配器事件处理器 / 中间件"]
    D3 --> D4["命令 + 事件处理器"]
    D4 --> D5["自定义会话类型"]
    D5 --> D5b["平台事件方法注入"]
    D5b --> D6["运行时事件覆写（persist=False）"]
    D6 --> D7["主人身源 provider"]
    D7 --> D8["生命周期钩子"]
    D8 --> E["移除 SDK 属性 + 懒加载代理"]
    E --> F["自动轻审计：孤儿 owner 告警"]
```

`sdk.uninit()` at exit has another global fallback: all adapters shutdown → all modules unload → `router.stop()` (clear routes/middleware/home entries) → `cancel_all_background_tasks()` → clear event handlers and hooks.

## Unified Ownership Facade (ownership)

The sixteen steps of the cleanup chain converge under the unified ownership facade `ErisPulse.Core.ownership`, with four verbs covering "unregister, count, scan, audit"—the `*_by_owner` unregister functions of subsystems remain unchanged, serving as internal implementations of the facade:

| Verb | Purpose |
|------|------|
| `ownership.reclaim(owner)` | Unregister all resources under owner (task cancellation → cleanup hooks → registered resources; asynchronous complete version) |
| `ownership.reclaim_sync(owner)` | Unregister registered resources (synchronous version, for synchronous unload paths) |
| `ownership.counts(owner=None)` | Read-only count resources under owner (None for all owners) |
| `ownership.orphans()` | Orphan scan: resources registered while owner has been unregistered (concrete list of leaks) |
| `ownership.audit(owner, deep=)` | Leak audit report (count + orphan + optional gc instance普查) |

```python
from ErisPulse.Core import ownership

ownership.reclaim_sync("MyModule")       # {'commands': 1, 'routes_http': 2, ...}
ownership.counts("MyModule")             # Count of registered resources
ownership.orphans()                      # [{"owner": "ghost", "total": 2, ...}]
```

**Audit Entry**:

- **Automatic light audit** after unload/reload: discovering orphan owner resources triggers a WARNING alert (zero overhead count scan).
- `sdk.module.audit(name, deep=True)`: Module instance gc普查—when an instance cannot be recycled, it provides the referencing type (locating "who holds the old instance"); global pause overhead, only used for explicit troubleshooting.
- Deep普查 is an explicit operation, not set by configuration keys, and does not perform automatic repair.

## Nested Lifecycle (ownership.nest)

> This feature requires ErisPulse **2.12+**.

Allows one module (parent) to host another batch of owners (children), with the parent being reclaimed, the children are reclaimed as a whole. Typical scenarios: running sub-plugins inside a script engine module, dashboard hosting panel extensions, utility modules hosting external registry entries.

```python
from ErisPulse.Core import ownership

ownership.nest("ScriptEngine", "ScriptEngine.plugin_a")
ownership.nest("ScriptEngine", "ScriptEngine.plugin_b")

ownership.nested_children("ScriptEngine")
# frozenset({"ScriptEngine.plugin_a", "ScriptEngine.plugin_b"})

ownership.unnest("ScriptEngine", "ScriptEngine.plugin_a")
```

| Item | Convention |
|----|------|
| Reclaim Order | Children before parents; same level in reverse registration order (later registered first reclaimed) |
| Reclaim Scope | Resource level (tasks / connections / routes / commands / tracked resources / cleanup hooks), **does not trigger child's module-level `on_unload`** |
| Loop Detection | `nest` rejects self-loop and existing reverse chain, returns `False` and alerts |
| Child Dies First | Child reclaimed independently (via `reclaim` / `reclaim_sync`) automatically `unnest`, parent side does not retain dangling relationship |
| Timeout | Single child reclaim is constrained by `CLEANUP_CALLBACK_TIMEOUT_SECS`; timeout alerts, removes parent-child relationship and continues |
| Observability | `ownership.counts(parent)` increases `nested` count; `ownership.orphans()` does transitive closure for nesting relationships, orphaned relationships from parent's disappearance are still exposed |

**Why not trigger child's `on_unload`**: Complete module unload needs to go through manager-level process (lazy proxy, sdk attributes, event broadcast), while `ownership` facade only handles resource cleanup, cross-layer calls introduce unload lock re-entry risk. If child's `on_unload` is needed, the parent should explicitly call it in its own `on_unload`:

```python
await self.sdk.module.unload(child, reason="cascade")
```

Synchronous entry (e.g., `sdk.module.disable`) first marks asynchronous cascade, background tasks reclaim child resources; `reclaim_sync` only self-cascades child's registered resources when no asynchronous cascade is in progress.

## Hot Reload Failure Rollback

Hot reload is "**snapshot before unload → automatic recovery on failure → replay on_load**": if the new version has syntax errors, missing dependencies, or fails to load, the old instance and registration state (registered entries, sdk attributes, sys.modules entries) are automatically restored, and the `on_load` of the old instance is replayed within the ownership context (with `reason` as `"rollback"`), reconnecting external resources broken during the unload phase; after completion, the `module.rollback` event is emitted (payload `{module_name, success}`).

Adapter hot reload failure also restores the old registration state; if the old instance was in running state and the old startup task has ended, it will replay `start()` after rollback, and emit the `adapter.rollback` event (payload `{adapter_name, replayed, success}`). Disconnection/offline unload side effects are irreversible. Replay and `adapter.rollback` events require ErisPulse **2.12+**.

Boundary explanation:

- If replay fails or times out, it only alerts, does not rollback rollback—the old instance stays in the "ended" state (consistent with behavior before 2.11.2), and logs will clearly indicate this.
- Third-party manual caching of references to old instances during runtime is not in the restore range.
- If the target package has been unloaded (entry-point disappeared), it is considered a successful unload, and no rollback is performed.
- The `on_unload` payload carries `reason` (`unload` / `reload` / `disable` / `cascade` / `dormant` / `load-failed`), and modules can delay closing resources that need to survive across reloads during `reload`.

The complete capabilities, cross-loop semantics, and module-side rules of hot reload are described in the next section.

## Hot Reload Boundaries

Hot reload can replace code, rebuild registration, and rollback failed reloads—it's **not a process restart**. It recycles only the **runtime resources registered in the ownership system**; resources not belonging to any owner, user configuration semantics data, and third-party library internal cached references will not disappear with reload.

### Capability Boundaries

| Object | Behavior After Reload | Explanation |
|------|-----------|------|
| Module code / class definition | Supported, re-imported | Old `sys.modules` entries are cleared |
| `on_unload` / `on_load` | Supported, triggered in order | On failure rollback, replay `on_load` (see previous section) |
| Commands / handlers / routes / lifecycle hooks | Supported, automatically unregistered and re-registered | Cleared through the ownership cleanup chain |
| `spawn_background` / `spawn_later` / `spawn_thread` | Supported, canceled by owner | Threads are only registered for observation, cannot be forcibly killed |
| Any `asyncio.create_task` on the main loop | Supported, automatically assigned and canceled | Task factory interception (including internally created by third-party libraries) |
| Tasks spawned on the storage bridge loop | Supported, automatically assigned and canceled | Bridge loop also has a task factory installed |
| Resources registered via `ownership.track()` | Supported, `release()` called | Loop-bound resources out of reach of task factory |
| `on_cleanup` hooks | Supported, triggered | Utility modules use this to discard hosted handles |
| Persistent overrides (`persist=True`) / configuration files | Not processed, retained | User assets |
| Third-party library internal cached object references | Not processed | Framework does not see them, modules need to manually dereference |
| Modules' own `new` event loops / raw threads | Not recycled | See the following rules |

### Three-Tier Resource Governance

1. **Seamless Interception Layer**—Event loop-level task factory. Any task creation within the owner context is automatically assigned, covering the main loop and storage bridge loop.
2. **Ownership-based Scheduling Layer**—`spawn_background` / `spawn_later` / `spawn_thread`.
3. **Cooperative Registration Layer**—`ownership.track()` / `on_cleanup()`, used for structurally out-of-reach resources (Loop-bound connection pools, third-party clients).

### Event Loop Boundaries

| Loop | Who Creates | Task Factory Installed | Purpose |
|------|--------|-----------|------|
| Main Loop | `sdk.run()` / `sdk.init()` | Already installed | All business code |
| Storage Bridge Loop | `AsyncBridge` (first synchronous storage call) | Already installed | Background execution of synchronous storage APIs |
| Temporary Loop | `spawn_background` fallback | Not installed, closed after use | Last resort when main loop is not ready |

**Temporary loop is a last resort**: it blocks the calling thread synchronously, and subtasks spawned internally after the loop is closed are lost (logs have `temp_loop_fallback` warning). Seeing this warning indicates that the module scheduled a background task at the wrong time.

**Cross-loop cancellation is best effort**: `cancel_owner_tasks` finds tasks on other still-running loops, uses `call_soon_threadsafe` to submit cancellation and logs a `cross_loop_task_residual` warning, but **does not wait** for their completion (cross-loop waiting is unsafe). Seeing this warning should check if a custom event loop was created.

**Cancellation waiting has an upper limit**: `cancel_owner_tasks` sends cancellation to tasks on the same loop and waits at most the timeout period before returning. If a task swallows `CancelledError`, it will not be waited indefinitely; the task will remain until it finishes or the process exits—handlers and background tasks should not swallow cancellation.

### Module-side Rules

```python
# Recommended
spawn_background(self._poll())            # Owned background task
spawn_later(30, lambda: self._cleanup())  # Owned delayed task
spawn_thread("poller", self._loop_body)   # Owned thread (entry automatically carries owner)
ownership.track(pool)                     # Explicitly register Loop-bound resource
await sdk.storage.aget(key)               # Directly use asynchronous API in asynchronous context

# Avoid
asyncio.create_task(self._poll())         # Bare call: no reference easily garbage collected
asyncio.new_event_loop()                  # Custom loop: ownership system cannot reach
threading.Thread(target=self._loop_body)  # Bare thread: no owner context at entry
self._storage.get(key)                    # Synchronous call to storage in asynchronous context: blocks main loop
```

### Troubleshooting Checklist

1. Is there a `cross_loop_task_residual` in logs? → Resources are on a custom loop.
2. Is there a `temp_loop_fallback` in logs? → Background tasks were scheduled before the main loop was ready.
3. Is there a `attached to a different loop` error? → Check if a custom loop was created or if a connection object was reused across loops.
4. Does `ownership.orphans()` have output? → Resources under an owner are still alive after unload.

## Design Boundaries: Resources Not Cleaned on Unload

Ownership only recycles **runtime resources registered by module code**. The following resources belong to **user configuration semantics** (control is with the user, possibly intentionally configured), and remain persistent after module unload:

| Resource | Semantics | Explanation |
|------|------|------|
| `overrides.*.set(persist=True)` | Persistent override | Written to configuration file, effective across restarts; not deleted on module unload (user explicitly configured) |
| `scope.set_action()` and other scope rules | Permission control plane | Managed by user/Dashboard, not removed when module is unloaded |
| `overrides.acl.set(persist=True)` | Command ACL | Same as above |
| Conversation `save()` persistence | Multi-turn conversation archive | Data assets are not cleaned up |

Runtime temporary writes (`persist=False`) are recycled with the owner—**persistence or not is the boundary between "user assets" and "module runtime state"**.

## Internal Implementation: How Ownership Works

**In one sentence**: The attribution chain (contextvar propagation) determines "who is responsible," and the cancellation chain (task registration table) determines "whether it can be canceled on unload"—both chains operate independently, and correct resource cleanup requires both.

The ownership system consists of **two independent chains**; understanding their division of labor is the premise for troubleshooting ownership issues.

### Attribution Chain (contextvar Propagation)

`runtime/context.py`'s `current_owner` and other ContextVar are responsible for **attribution**—"which owner is responsible for resources registered or calls initiated at this moment." The propagation rules follow Python contextvars semantics:

| Execution Path | Context Propagates | Attribution Result |
|---------|----------------|---------|
| Synchronous call chain / `await` chain | ✅ Propagates | Correct attribution |
| `owner_scope` within `asyncio.create_task` | ✅ Propagates (task copies context at creation) | Framework calls within the task are correctly attributed |
| `run_in_executor` / raw thread | ❌ Does not propagate | Attribution lost |
| Custom event loop | ❌ Does not propagate | Attribution lost |

> Attribution ≠ Registration: Context propagation only affects "who is responsible," whether a resource can be cleaned up depends on whether it entered the following cancellation chain.

### Cancellation Chain (Task Registration Table)

`runtime/tasks.py`'s `_owner_tasks` registration table is responsible for **lifecycle management**—"which unfinished tasks belong to which owner, and are uniformly canceled on unload." Ways for tasks to enter the registration table:

1. **Explicit Scheduling**: `spawn_background()` / `self.spawn()` → captures `current_owner` at creation (or explicitly via `owner=` parameter) → registers into the table;
2. **Task Factory Automatic Registration** (2.8.3): `install_owner_task_factory()` is installed into the main event loop at framework startup—**any** task creation (including `create_task` inside third-party libraries) passes through the factory, reads `current_owner`, and registers if not None.

The registration table self-cleans: each task carries a `done_callback`, and is removed from the table upon completion, with no leaks.

### Cancellation Sequence (Module Unload)

```
module.unload()
  → on_unload(event)                    # Module self-cleanup (with timeout protection as a fallback)
  → Framework unregisters commands/events/hooks/routes for this owner
  → cancel_owner_tasks(owner)           # Task registration table as a fallback for cancellation
      → Cancel each task individually (excluding the task itself executing the cancellation logic)
      → await gather(pending, timeout)  # Wait for recycling (timeout no longer blocks)
```

### Troubleshooting Approach

- **Resources not cleaned up** → Check the registration table: `get_owner_tasks("MyModule")` contains the task; if not, the registration path did not go through the attribution chain (import phase / thread / independent loop), refer to the table above to locate.
- **Incorrect attribution** → Check `get_current_owner()` at the error moment; for asynchronous delayed execution (callbacks/tasks), attribution is taken from the context at creation time, not execution time.

## Module Author Guide

### Recommended Writing Style

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
from ErisPulse.runtime import owner_scope, spawn_background

class MyModule(BaseModule):
    async def on_load(self, event):
        # Framework resources: automatically assigned, no manual cleanup needed
        self.task = self.spawn(self.polling())      # Background task
        sdk.router.register_home_entry("我的模块", "/my")  # Home entry

        # Module-specific resources: include in owner_scope to integrate into the ownership system
        with owner_scope("MyModule"):
            self.client.on_event(self._handle)      # Hypothetical custom registration

    async def on_unload(self, event):
        # Framework resources have been automatically reclaimed, only clean up owner_scope coverage is not needed
        await self.client.close()
```

### Precautions

- **Registration during import phase has no attribution**: Hooks/processors registered at the module top level (during import) occur before `owner_scope`, and are treated as framework-level resources (owner=None) and **not cleaned up**. Always register inside `on_load()`. The top-level registration in the entry script `__main__` is an exception: implicit attribution to the entry owner (see [Implicit Attribution in Entry Scripts](#入口脚本的隐式归属)).
- **Custom domain i18n registration**: `i18n.register(domain=...)` with a domain not equal to the module name will not be automatically reclaimed; keep the domain equal to the module name.
- **Background tasks recommended `self.spawn()`**: Since 2.8.3, bare `asyncio.create_task` will also **automatically implicitly assign** (Task Factory automatically registers, and is canceled on unload as a fallback); however, `self.spawn()` is still the recommended writing style—supports non-main loop thread scheduling back to the main loop, explicit `owner=` specification, and fire-and-forget to prevent GC. **Before version 2.8.3**, bare tasks are not assigned, and `self.spawn()` must be used.
- The cleanup chain "failure only logs": single-step cleanup exceptions do not block the cleanup of other resources, and logs at DEBUG/WARNING level are visible; enable TRACE for troubleshooting.

### Registration Timing → Attribution Result Comparison Table

| Registration Scenario | Attribution Result | Explanation |
|---------|---------|------|
| Registered via framework API (commands/events/lifecycle/routes decorators) inside `on_load()` | Attributed to module | Automatically unregistered on unload |
| Registered during import phase at module top level | **No attribution** (owner=None) | Not cleaned up; do not use |
| Top-level direct registration in entry script (`__main__`) | Attributed to entry owner `__main__` | Recycled by `sdk.uninit()`; see [Implicit Attribution in Entry Scripts](#入口脚本的隐式归属) |
| Background tasks created via `self.spawn()` | Attributed to module | Automatically canceled on unload |
| Registered via third-party API inside `owner_scope("Name")` | Attributed to module | Depends on third-party callbacks executing synchronously within scope |
| Bare `asyncio.create_task` (including `loop.create_task` / `ensure_future`) | **Automatically attributed** (Task Factory, 2.8.3+) | Reads `current_owner` at creation instant, automatically registers if owner context, and is canceled on unload as a fallback; see [Internal Implementation](#内部实现归属如何工作) |
| Tasks created inside third-party library asynchronous callbacks (aiohttp / APScheduler, etc.) | **Automatically attributed** (Task Factory, 2.8.3+) | If `current_owner` is injected during callback execution (e.g., during framework handler execution), the task is automatically registered |
| `run_in_executor` (thread pool) | **No attribution** (not asyncio.Task) | Thread is not governed by task factory, must manually manage lifecycle |
| Registration in a custom event loop | **No attribution** | Task Factory is only installed in the main loop; contextvars also do not propagate across event loops |

> Principle: **Attribution follows the `current_owner` context at the moment of registration**; any asynchronous delay, thread pool, or independent loop will deviate from this context—explicitly enter `owner_scope` when attribution is needed.

## Guide for Utility Modules: Hosting Handles of Other Modules

**Scenario**: Timers, registries, connection pools, and similar "utility modules" will hold things for other modules—when the other module calls `sdk.Cron.on_trigger(handler)` in `on_load()`, your container stores a callback pointing to the other module's instance. The framework will automatically clean up all framework resources registered by the other module, but it cannot clean up the references you **privately hold in your container**: after the other module is unloaded, your container still holds its instance, and it cannot be reclaimed by GC (memory leak, `purge` leak diagnosis reports "unreclaimable").

**Solution**: In the same function where you register the other module's things, call `on_cleanup()`, and the framework will automatically call your cleanup function when the other module is unloaded/disabled:

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class CronModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {module name: list of callbacks for that module}

    def on_trigger(self, handler):
        # Automatically recognize the calling module name (direct call in on_load / module.call are both correct),
        # the return value is the resolved owner, which can be directly used as a naming key
        owner = on_cleanup(self._drop)
        self._entries.setdefault(owner, []).append(handler)

    def _drop(self, owner: str):
        """Automatically called by the framework when the other module is unloaded/disabled: just drop its handles"""
        self._entries.pop(owner, None)

    async def on_unload(self, event):
        off_cleanup(self._drop)  # ③ Unregister the hook before self-unload to avoid the hook table holding self
```

Framework guarantees the following behaviors:

| Focus | Behavior |
|--------|------|
| Trigger Timing | When the other module unloads/disables, or when the adapter shuts down—both occur within the framework cleanup chain, before `purge` leak diagnosis |
| Caller Identification | Direct call takes `current_owner`; called via `module.call()` takes the caller (`current_caller`); can also `on_cleanup(cb, owner="module name")` to explicitly specify. **Mandatory verification**: if owner cannot be resolved (all three sources are missing), a `ValueError` is thrown—private utility modules should register hooks within their own loading context |
| Callback Signature | `cb(owner: str)`, synchronous or asynchronous is acceptable; asynchronous has timeout protection (`CLEANUP_CALLBACK_TIMEOUT_SECS`, default 10 seconds) |
| Fault Tolerance | Single callback exception/timeout only logs, does not affect other hooks and the cleanup chain |
| Duplicate Registration | Same `(owner, callback)` is idempotent and deduplicated |

**When not needed**: If the other module registers framework resources (commands, event handlers, routes, background tasks, etc.), the framework has already automatically cleaned them up (see [Full View of Owned Resources](#归属资源全景)). Only the handles you privately hold in your container need `on_cleanup`. For a module development perspective, see the quick reference in [Best Practices · Utility Modules](../developer-guide/modules/best-practices.md#工具模块托管别人东西时要接住卸载通知).



### 影子模块与灰度转正

# Shadow Modules and Gray Promotion

> [!TIP]
> **When to read this**: When you need to perform a gray release—run a new version in parallel with the live version, compare behaviors, and promote or roll back. Skip if not needed; it won’t affect other features.

> **What you'll learn**: The five isolation gates of shadow modules, alignment methods for behavior diff, the `promote` promotion and rollback process, and honest boundaries that the framework cannot prevent.
>
> **This section does not cover**: The general hot-reload and ownership cleanup mechanisms for regular modules (see [Ownership (owner) System](ownership.md)).

A **shadow** is a **new version** of the same module, running in parallel with the live version under an independent owner (e.g., `roll_shadow`). It receives **copies** of real events, and its outbound actions are **intercepted and recorded** instead of being truly sent—allowing behavior comparison between the two versions in `shadow_diff`. After confirming there are no issues, you can `promote` to make the shadow version live or `dismiss` to discard it at any time. **No code changes are needed**; the entire process is driven by runtime APIs: similar to `load / unload / reload`, these operations can be called directly via Dashboard or custom management modules, with no configuration required.

{!--< tips >!--}
1. Start: ``await sdk.module.shadow_start("roll", source="path/to/v2")``
   ——The new version runs in parallel with the old version under an independent owner (default is the source path name).
2. The shadow does not participate in real distribution or dependency graphs: commands with the same name go into the shadow directory, routes are only registered but not mounted, lifecycle events are broadcast silently, platform event method injection does not take effect, and `module.call` and dependency resolution still point to v1.
3. Promotion is always confirmed by a human: ``await sdk.module.promote_shadow("roll")``, and if it fails, the old instance automatically rolls back to continue serving; ``dismiss_shadow`` can be called at any time to abandon the shadow.
{!--< /tips >!--}

The shadow owner defaults to the source path name; if the path name is empty, invalid, or **the same as the module being grayed** (when uploading a whl with the same name as the source directory), the owner reverts to ``<module_name>_shadow``.

## Quick Start

```python
# v2 code: Standard module writing, with zero shadow awareness (any directory, e.g., downloads/roll_v2/)
```

```python
# In the live robot (called via Dashboard or management module), start gray release in one line:
await sdk.module.shadow_start("roll", source="downloads/roll_v2")
# → The shadow runs in parallel with v1 under an independent owner "roll_v2", and outbound actions are intercepted and recorded.

# During trial, compare behaviors:
report = sdk.module.shadow_diff("roll")
# {"shadow_owner": "roll_v2", "count": 3, "aligned": [...]}
```

- **v1 actual sending**: Events from the inbox (transcript) of the bot timeline
- **v2 intended sending**: The shadow's ledger (what was recorded as "wanted to send")
- Both are aligned by `trace_id`—for the same message, it's clear whether each version triggered or didn't trigger, what they wanted to send vs. what was actually sent.

After confirming there are no issues, promote:

```python
await sdk.module.promote_shadow("roll")   # Promote, with automatic rollback to v1 if it fails
await sdk.module.dismiss_shadow("roll")   # Or: discard the shadow
```

## Five Isolation Gates

| Gate | Mechanism |
|----|------|
| Event Copy | The shadow handler receives an **independent copy** of events (with a `shadow` tag)—changes, claims, or propagation stops made by the shadow only affect the copy, not the original event chain |
| Outbound Gate | All `Send` DSL and `Api` calls by the shadow are intercepted and recorded (with fake successful responses), not actually sent—the shadow will not send duplicate replies |
| Storage Overlay | KV writes by the shadow go into an in-memory overlay layer and are discarded from the database; reads first check the overlay, and if not found, they transparently access the real database (gray testing runs against real data); deletes are recorded as tombstones |
| Route Shielding | HTTP/WS/SSE routes of the shadow are only registered but not mounted; commands with the same name go into the shadow command directory, and platform event method injection does not take effect |
| Silent Lifecycle | The shadow does not broadcast its own lifecycle events, nor does it participate in the ecosystem dependency graph (`module.call` and dependency resolution still point to v1, to avoid depending on incomplete versions) |

Configuration Inheritance: The shadow **inherits the original module's configuration section** by default (otherwise gray testing would be distorted). After promotion, the configuration takes effect in place.

## Honest Boundaries (Unpreventable)

- All framework-based sending, API, KV storage, and unified HTTP client calls **can be intercepted**; however, modules that bypass the framework by starting `aiohttp` directly or opening threads to write to external systems cannot be intercepted.
- **ORM reads and writes are not covered by the overlay semantics** (line-by-line overlay cannot be cleanly implemented at the SQL level)—it is recommended to avoid relying on ORM writes during shadow testing.
- **The shadow source is a local path**: The new version code is imported via path and loaded under an independent owner. The source and the already-installed package with the same name coexist—the shadow imports via a prefixed alias key, and submodules inside the package resolve to the shadow directory, leaving the installed package unaffected (this is the case when gray testing by uploading a whl with the same name).
- If the shadow source package uses **absolute imports of its own package name** (`from mypkg import x`, `import mypkg.y`), the resolved modules are still the old versions from the installed package—only relative imports (`from . import x`) resolve to the shadow directory. For complete gray testing of inter-referenced modules within the package, relative imports are required.
- The leak auditor (`sdk.module.audit`) can see the shadow resource ownership; side effects that bypass the framework at least won't be silent.

## Promotion and Rollback

The `promote` process: Take a snapshot of the current version (including cascading dependents) → Fully unload → The shadow instance exits → The shadow registers and loads under the original name → If any step fails, automatically roll back, and the old instance continues serving (best-effort semantics: side effects executed in `on_unload` are irreversible, and after rollback, the old instance is in a finalized state). Resources bound to the promoted shadow are recycled, and the binding is released. The original module's configuration section takes effect in place. `dismiss` follows the standard unload process (executing the shadow's `on_unload`), leaving no residual instance.

**Persistence Reminder**: `promote` is a runtime switch—after restart, v2 will still run, but you need to **persistently install** the new version (`pip install -U` the new version / replace the plugin file). The runtime switch does not handle package management for you. The Dashboard's "Promote and Persist" will automatically install the uploaded whl file in the background after successful promotion, automating this step; regular `promote` does not persist.

## Three Hard Boundaries

| Boundary | Description |
|------|------|
| pip exclusivity | During the shadow period, **only unpacking** is allowed: the whl file is saved to `shadows/<module>/` for use in persistent installation after promotion. The shadow does not pip install during its run, avoiding overwriting installed packages and causing drift in live behavior |
| `promote` without persistence | `promote_shadow` only performs a runtime switch, not writing to the package manager; after restart, it reverts to v1 (the configuration still points to the old version). To keep v2 after restart, use "Promote and Persist" or manually `pip install` |
| Third-party dependencies = already installed version in the process | The third-party libraries imported by the shadow use the **already installed version in the current process**; new dependencies declared in the whl are not automatically installed, and missing dependencies cause the shadow to fail to load (errors are thrown as-is) |

> whl ingestion, `list_shadows`, and "Promote and Persist" (`shadow_ingest_whl` / `shadow_promote_persist` / `shadow_persist_status`) require ErisPulse **2.12+**; older SDK versions automatically downgrade to basic shadow (unpacking and starting only, no persistence), and Dashboard capability detection automatically switches.

Operations query interface: `sdk.module.list_shadows()` returns all currently bound `{original module name: shadow owner name}`, for Dashboard or script aggregation display.

The implementation of whl ingestion and "Promote and Persist" belongs to the SDK: unpacking, saving, and pip orchestration follow SDK version evolution, and Dashboard is only the calling interface.



### 启动流程与手动控制

# Launch Process and Manual Control

> [!TIP]
> **When to read this**: When you need to manually drive the launch chain, customize the launch sequence, or troubleshoot launch failures. Skip if not needed; it won't affect other features.

ErisPulse's `await sdk.run()` / `await sdk.init()` encapsulates the entire launch chain into a "one-line code". But when you need full customization of the launch process (e.g., partial loading, dynamic registration, hot-plug, injecting custom loading strategies), you need to understand what happens inside this chain and how to manually drive each step.

This document breaks down the launch chain into independent steps, explains their respective responsibilities, calling order, and provides an example of manually launching the entire process.

> This document assumes you have run through [the first bot](../getting-started/first-bot.md), and understand the two `keep_running` modes of `sdk.run()`. This document focuses on the internal breakdown of the `init()` chain, and lower-level entry points such as `init()`/`init_task()`/`init_sync()`.

## SDK Top-Level Entry Points Overview

In addition to the two `keep_running` modes of `run()`, the SDK also provides several lower-level initialization entry points, differing in **asynchronicity, return values, and whether exceptions are wrapped**:

| Entry Point | Asynchronicity | Return Value | Exception Handling | Use Case |
|-------------|----------------|--------------|--------------------|----------|
| `await sdk.run(True)` | async, blocks and maintains | `None` (automatically `uninit` on shutdown) | Module/adapter errors are intercepted, not crashing the process | Pure bot application |
| `await sdk.run(False)` | async, non-blocking | `None` (no automatic unloading) | Same as above | Initialize and then execute custom logic |
| `await sdk.init()` | async, requires `await` | `bool` | Internal capture of component exceptions, returns `False` on failure | Manual lifecycle control (paired with `uninit()`) |
| `sdk.init_task()` | async, returns `Task` non-blocking | `asyncio.Task` | Same as `init()` | Concurrently execute other initializations, or when event loop is not yet running |
| `sdk.init_sync()` | **Synchronous**, blocks current thread | `bool` | Same as `init()` | Command-line scripts, synchronous entry without event loop |

> **Common Misunderstanding**: `await sdk.init()` **does not equal** `await sdk.run(keep_running=False)`. Two differences: ① `init()` returns `bool` (returns `False` on failure), `run()` returns `None`; ② `init()` only performs initialization, **does not automatically unload**, while `run()` automatically `uninit()` when the event loop ends. Therefore, when you need to manually pair unloading or customize the lifecycle, use `init()` + `uninit()`.

## Launch Chain Overview

`sdk.init()` (specifically its internal `Initializer.init()`) launches the entire framework in the following order:

```mermaid
flowchart TD
    A[0. Prepare Environment<br/>Configuration loading / Exception handling] --> B
    B[1. Parallel Discovery and Loading<br/>AdapterLoader.load / ModuleLoader.load<br/>Internal call to Finder.find_all] --> C
    C[2. Register Adapters<br/>AdapterLoader.register_to_manager] --> D
    D[3. Start Adapters<br/>adapter.startup] --> E
    E[4. Register Modules<br/>ModuleLoader.register_to_manager] --> F
    F[5. Initialize Modules<br/>ModuleLoader.initialize_modules<br/>Instantiate and mount to sdk] --> G
    G[6. Start Router Server<br/>router.start]
```

Corresponding core components:

| Layer | Component | Responsibility |
|-------|-----------|----------------|
| Discovery | `AdapterFinder` / `ModuleFinder` | **Discover** adapters/modules from entry-points of installed packages |
| Loading | `AdapterLoader` / `ModuleLoader` | Discovery + import + metadata reading + enable/disable judgment, return object list |
| Registration | `*Loader.register_to_manager` | Register objects to corresponding managers |
| Management | `sdk.adapter` / `sdk.module` | Maintain adapter/module instances, provide start/stop interfaces |
| Initialization | `ModuleLoader.initialize_modules` | Create module instances and mount to `sdk` (handle dependency topological sorting) |
| Routing | `sdk.router` | HTTP / WebSocket server |

> **Important**: `Finder` and `Loader` are two layers. `Loader` internally **holds** a `Finder` (e.g., `AdapterLoader` has its own `AdapterFinder`, `ModuleLoader` has its own `ModuleFinder`). In most scenarios, you only need to use `Loader`; you only use `Finder` alone when you need "list without importing".

## Detailed Explanation of Each Step

### 1. Discovery Layer: Finder

The `Finder` is responsible only for "finding which packages provide adapters/modules," without importing or instantiating them.

```python
from ErisPulse.finders import AdapterFinder, ModuleFinder

adapter_finder = AdapterFinder()
module_finder = ModuleFinder()

# Find all installed adapters/modules via entry-points
adapter_entries = adapter_finder.find_all()    # list[EntryPoint]
module_entries = module_finder.find_all()      # list[EntryPoint]

# Find a single entry by name
entry = module_finder.find_by_name("MyModule")  # EntryPoint | None
```

Each `EntryPoint` can be loaded into its corresponding class via `.load()`, but usually you don't need to do this manually — the `Loader` handles it.

#### Pluggable Extension Point: entry-points

The discovery protocol used by the `Finder` is Python's entry-points system: any installed package declares its group in `pyproject.toml`, and it becomes discoverable when installed and disappears when uninstalled, with zero framework changes. The framework exposes the following groups:

| Group | Finder | Registered Content |
|------|--------|----------|
| `erispulse.adapter` | `AdapterFinder` (read at load time) | Adapter class |
| `erispulse.module` | `ModuleFinder` (read at load time) | Module class |
| `erispulse.driver.storage` | `create_storage()` (scanned before storage instance creation; old group `erispulse.storage.backends` is also scanned for compatibility) | Storage backend class |

For example, to create a custom storage backend, the package only needs to declare the group and import path:

```toml
[project.entry-points."erispulse.driver.storage"]
mydb = "my_erispulse_backend:MyStorage"
```

```toml
# User side: enable by changing a single configuration line
[ErisPulse.storage]
backend = "mydb"
```

Adapters and modules follow the same pattern, with details on how to declare them in the [Publishing Guide](../developer-guide/publishing.md). For scenarios not using entry-points (dynamic registration at runtime), you can directly call the registration function after import:

```python
from ErisPulse.Core.storage import register_storage_backend

from my_erispulse_backend import MyStorage

register_storage_backend("mydb", MyStorage)
```

The complete contract for storage backends (base class, dialects, capability declarations, configuration declarations) is described in [Storage Backends](storage-backends.md).

### 2. Loading Layer: Loader

The `Loader` sits on top of the `Finder` and performs "importing + reading metadata + determining enable/disable status."

```python
from ErisPulse.loaders import AdapterLoader, ModuleLoader
from ErisPulse import sdk

adapter_loader = AdapterLoader()
module_loader = ModuleLoader()

# load() internally: calls finder.find_all() → processes each entry-point → returns a triple
adapter_objs, enabled_adapters, disabled_adapters = await adapter_loader.load(sdk.adapter)
module_objs, enabled_modules, disabled_modules = await module_loader.load(sdk.module)
```

The triple returned by `load()`:

| Return Value | Meaning |
|--------|------|
| `objs` (`dict`) | Name → Object (adapter class / module wrapper object) |
| `enabled` (`list[str]`) | Names that are enabled (not disabled in configuration) |
| `disabled` (`list[str]`) | Names that are disabled |

#### Diagnostic Information on Loading Failure

When a module/adapter throws an exception during loading or initialization, the framework skips that component and continues loading others, while outputting a **user code frame summary**. This allows you to locate the error position at the default INFO level, without manually enabling DEBUG:

```
[ERROR] [ModuleLoader] Failed to load module MyModule from entry-point, skipped: 'NoneType' object has no attribute 'platform'
  → MyModule/Core.py:42 in on_load
      adapter = sdk.platform
  → AttributeError: 'NoneType' object has no attribute 'platform'
  → Note: Increase log level to DEBUG to view full stack trace; check implementation code for module MyModule
```

The diagnostic information is generated by the `ErisPulse.runtime.diagnostics` module, which automatically filters out framework internal frames and retains only your code frames. If you need to reuse this in custom loading logic:

```python
from ErisPulse.runtime import log_diagnostic

try:
    risky_init()
except Exception as e:
    log_diagnostic(e)  # Automatically extracts user code frames and writes to ERROR log
```

This module also provides two low-level functions: `extract_user_frame()` (returns structured frame information) and `format_diagnostic_block()` (returns multi-line text).

### 3. Registration Layer: register_to_manager

Register the objects produced by the `Loader` to the manager, so that `sdk.adapter` / `sdk.module` can recognize them.

```python
# Register adapters (returns bool, indicating whether all succeeded)
await adapter_loader.register_to_manager(enabled_adapters, adapter_objs, sdk.adapter)

# Register modules
await module_loader.register_to_manager(enabled_modules, module_objs, sdk.module)
```

After registration, the adapters are registered in the adapter manager, and the modules are registered in the module manager, but **they are not yet started/initialized**.

### 4. Start Adapters

```python
# Start all registered adapters
await sdk.adapter.startup()
# Or specify a platform
await sdk.adapter.startup("yunhu")
await sdk.adapter.startup(["yunhu", "telegram"])
```

> Registration ≠ Startup. `register_to_manager` only registers; `startup` calls the adapter's `start()` method to establish a connection with the platform.

### 5. Initialize Modules

Modules have an extra step compared to adapters—they need to be **instantiated** and mounted onto `sdk` (so you can call `sdk.MyModule.xxx`). This step also handles module dependencies and topological sorting.

```python
success = await module_loader.initialize_modules(
    enabled_modules, module_objs, sdk.module, sdk
)
```

After successful instantiation, the module will appear on `sdk.<ModuleName>`.

### 6. Start the Router Server

```python
await sdk.router.start(
    host="0.0.0.0",
    port=8000,
    ssl_certfile=None,
    ssl_keyfile=None,
)
```

The router server is responsible for receiving webhooks/websocket callbacks from adapters. Without starting it, server-mode adapters cannot receive messages.

## Complete Manual Startup Example

The following code is **equivalent** to the core process of `await sdk.init()`, but each step is exposed to you, allowing you to insert custom logic at any point:

```python
import asyncio
from ErisPulse import sdk
from ErisPulse.loaders import AdapterLoader, ModuleLoader

async def manual_startup():
    # 0. Prepare Environment (load configuration, register global exception handler)
    #    _prepare_environment is a pre-step inside init(); manual processes also need to call it first,
    #    otherwise Loader won't read the configuration, and all adapters/modules will be misjudged as disabled.
    if not await sdk._prepare_environment():
        print("Environment preparation failed")
        return False

    # 1. Create loaders (each internally holds a Finder)
    adapter_loader = AdapterLoader()
    module_loader = ModuleLoader()

    # 2. Parallel Discovery and Loading (consistent with init() internal use of gather)
    (adapter_objs, enabled_adapters, disabled_adapters), \
    (module_objs, enabled_modules, disabled_modules) = await asyncio.gather(
        adapter_loader.load(sdk.adapter),
        module_loader.load(sdk.module),
    )

    # 3. Register Adapters
    await adapter_loader.register_to_manager(
        enabled_adapters, adapter_objs, sdk.adapter
    )

    # 4. Start Adapters
    if enabled_adapters:
        await sdk.adapter.startup()

    # 5. Register Modules
    await module_loader.register_to_manager(
        enabled_modules, module_objs, sdk.module
    )

    # 6. Initialize Modules (instantiation + mount to sdk)
    if enabled_modules:
        await module_loader.initialize_modules(
            enabled_modules, module_objs, sdk.module, sdk
        )

    # 7. Start Router Server
    await sdk.router.start(host="0.0.0.0", port=8000)

    print("Manual startup completed")
    return True

async def main():
    ok = await manual_startup()
    if ok:
        # Block and maintain running (manual process does not automatically block)
        await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
```

### When to Use Manual Startup?

In most cases, you **don't need** manual startup; `await sdk.run()` has already handled all the above steps. Manual startup is only valuable in these scenarios:

- **Partial Loading**: Only load specified adapters/modules, skip others
- **Dynamic Registration**: Register new adapters/modules at runtime based on conditions
- **Custom Order**: Need to disrupt the default loading order (e.g., start a module before an adapter)
- **Inject Strategies**: Inject custom strict mode managers, loading strategies, etc., into Loader
- **Debugging/Diagnosis**: Manually drive at a certain step when an error occurs to locate the issue

## Fine-Grained Runtime Control

### Local Plugin Hot Reload

`sdk.enable_plugin_hot_reload()` monitors the local plugin directory (`plugins/`) for source code changes and automatically reloads:
`epsdk run` has already enabled this automatically, no need to call manually; if using `sdk.run()` to start **without event loop**, call it once before `run()` (only covers the local plugin directory, does not affect pip-installed modules/adapters):

```python
sdk.enable_plugin_hot_reload()
sdk.run()
```

Even after using `sdk.run()` to complete the startup, you can still control each subsystem individually at runtime without restarting the entire SDK:

### Adapter Hot Start/Stop

```python
# Hot restart an adapter (fix connection, does not affect other platforms)
await sdk.adapter.shutdown("yunhu")
await sdk.adapter.startup("yunhu")

# Start a new platform at runtime
await sdk.adapter.startup("telegram")

# Temporarily take down a platform
await sdk.adapter.shutdown("telegram")
```

> `adapter.startup()` requires the adapter to be **registered** to the manager. Registration occurs within `init()`/`run()`, so this is fine-grained control **after** startup.

### Router Server

```python
# Temporarily take down the webhook server
await sdk.router.stop()

# Restart (e.g., after changing the port)
await sdk.router.start(host="0.0.0.0", port=9000)
```

### Module On-Demand Loading

```python
# Manually load a (possibly lazy-loaded) module
await sdk.load_module("MyModule")
```

## Graceful Shutdown

As of 2.7.0, `sdk.shutdown()` provides **programmatic graceful shutdown**: set a shutdown event to allow the main loop hanging on `await sdk.run(keep_running=True)` to return, triggering `uninit()` to complete resource cleanup.

```python
# Call anywhere in a coroutine to trigger graceful shutdown (run() hanging returns and automatically uninit)
sdk.shutdown()
```

Typical use cases:

```python
async def shutdown_after_idle():
    await asyncio.sleep(3600)
    sdk.shutdown()  # Gracefully exit after 1 hour of idle
```

**Signal Handling**: `run()` internally registers `SIGTERM` / `SIGHUP` handlers, converting system signals into graceful shutdown—when a container orchestrator (Docker `docker stop`) or `systemd` stops the service, the process will go through `uninit()` cleanup instead of being forcefully killed. It also registers a `SIGUSR1` handler to convert into an in-process soft restart (`sdk.restart`)—`epsdk restart` sends this signal to the PID 1 instance inside the container (terminating it exits the container, cannot be externally restarted) to trigger component hot reload. The SIGUSR1 hot restart channel requires ErisPulse **2.12+**.

- Windows does not support `loop.add_signal_handler`, so signal handlers are automatically skipped (still use `sdk.shutdown()` or Ctrl+C to trigger shutdown)
- Repeatedly calling `sdk.shutdown()` is safe (no operation after the event is set)

## Unload Process

The reverse operation of startup is `await sdk.uninit()`, which cleans up in reverse order:

1. Shut down all adapters (`adapter.shutdown()`)
2. Unload all modules
3. Clean up all event handlers
4. Clean up managers and module attributes on SDK

In manual startup scenarios, remember to call `uninit()` before exiting to ensure graceful shutdown:

```python
try:
    await asyncio.Event().wait()   # Maintain running
finally:
    await sdk.uninit()
```

## Restart

The SDK provides two restart methods, neither requiring you to first unload yourself—the framework handles it automatically:

| Method | Call | Behavior | Use Case |
|--------|------|----------|----------|
| Hot Restart | `await sdk.restart()` | **Hot reload at the component level** within the same process: all modules go through a unified reload pipeline (global syntax pre-check / snapshot rollback / identity verification), adapters first **re-discover entry-points** (newly installed/uninstalled adapters at runtime take effect immediately) and then reload at the code level | Hot update module code after pip upgrade/installation of components, hot reload modules |
| Hard Restart | `await sdk.hard_restart()` | `uninit()` followed by exiting the process with **exit code 42**, restarted by an external supervisor | Framework self-upgrade (new framework code only takes effect in a new process), C extension side effects, suspected resource leaks |

```python
# Hot Restart: Component-level code hot reload (most commonly used; newly installed/uninstalled adapters at runtime are also pulled in)
await sdk.restart()

# Hard Restart: Exit the process, handed over to an external supervisor (see "Supervisor Guide" below)
await sdk.hard_restart("sdk self-update")  # Optional reason for supervisor display
```

> **Two points to note**:
> 1. Both methods execute restart in the background task, **immediately returning `True` indicating "restart task scheduled"**, not "restart completed". Actual restart happens in the background, avoiding interruption of the current event chain.
> 2. The principle of `hard_restart()` is: after unloading and flushing configuration, exit the process with **exit code 42** (`HARD_RESTART_EXIT_CODE`)—**it does not start a new process itself**; it must be restarted by an external supervisor detecting exit code 42. If running directly with `python main.py` and no supervisor, the process exits with code 42 and **does not automatically restart** (the framework will warn).

> **Mutual Exclusion and Merging of Hot Restart** (since 2.11.1): All hot reload operations (single module reload / full reload / adapter reload / sleep / new plugin hot load) are mutually exclusive throughout—concurrent triggers during save storms do not cross-parallelize, and new requests received during an ongoing restart are automatically merged (requests falling within the lock period of ordinary reloads are also merged and queued), with at most one additional round run after completion. When saving files with syntax errors, the entire reload will be **rejected by a summary-style syntax pre-check** before unloading (listing all error files and line numbers at once), adapter layers skip this round of reload, `restart` fails, and all old instances continue serving; after fixing, `restart` again.

### When to Use Hard Restart?

Hot restart covers most scenarios (pip upgrade/install components, hot update module code, **including newly installed adapters at runtime**). The following scenarios require hard restart:

- **Framework Self-Upgrading**: After upgrading ErisPulse itself, the new framework code only takes effect in a new process (Python does not re-import loaded framework code).
- **Binary Library (C Extension) Side Effects**: Hot restart occurs within the same process and cannot release C extensions, open file descriptors, threads, and other process-level resources; hard restart switches to a new process, thoroughly clearing these side effects.
- **Resource Leak Diagnosis**: When suspecting memory or handle leaks, hard restart provides a clean environment.

> The "Framework Restart" function in the Dashboard management panel internally calls `hard_restart()`.

### Exit Code 42 Contract

Hard restart is cross-process collaboration: **SDK is responsible for exiting (code 42), supervisor is responsible for restarting**.

| Role | Behavior |
|------|----------|
| SDK (when hard restarted) | `uninit()` → flush configuration → write hard restart marker (reason / PID, for supervisor display) → `os._exit(42)` |
| Supervisor | Detect child process exit code 42 → display hard restart reason → restart the same command |

> `sdk.is_supervised()` can query whether the current process was started by a supervisor (detects environment variable `ERISPULSE_SUPERVISED`). The CLI `run` command injects this marker when starting a subprocess; external supervisors like systemd / Docker do not inject it, `is_supervised()` returns `False`, and hard restart will trigger a "supervisor not detected" warning.

### Supervisor Guide

Choose a suitable supervisor to make hard restart truly effective:

#### 1. CLI run Command (Development/Simple Deployment, Recommended)

`epsdk run main.py` has a built-in supervision loop: detects child process exit code, restarts immediately if 42; other abnormal exit codes retry with exponential backoff; `Ctrl+C` first gracefully terminates the child process (code 0 is considered normal exit, not restarted).

```bash
epsdk run main.py
```

`epsdk run --reload` (development hot reload mode, since 2.11.1) also uses the "supervisor process + reload worker subprocess" structure: worker processes reload components when `.py` files are saved (not full framework restart); hard restart is handled by the supervisor process restarting a new worker, making new code effective after framework upgrades.

#### Fine-Grained Reload Determination (2.12+)

After saving a `.py` file, choose the smallest reload unit based on runtime source code ownership, not path string guessing:

| Changed File | Handling |
|--------------|----------|
| Inside plugin directory (`ErisPulse.framework.plugins_dir`) | Handled by plugin hot reload watcher, dev watcher does not trigger repeatedly |
| Source code of loaded modules (including `pip install -e` and site-packages) | `sdk.reload_module(module name)` |
| Source code of registered adapters | `sdk.reload_adapter(platform name)` |
| Entry script | Process-level restart (exit code 42, restarted by supervisor) |
| Framework source code (inside `ErisPulse` package) | Process-level restart |
| Multiple owners or cannot be assigned | Conservative process-level restart |

`epsdk upgrade` and other batch upgrade scenarios can use `sdk.reload_all_modules()` to reload all registered modules at once (in dependency topological order, skip single module failure without rollback), without restarting the process.

Script mode (`epsdk run main.py --reload`) does not workerize the script: the script subprocess mounts a dev watcher, and writes `component_reload_pid` to `.erispulse/runtime.json`; the parent process sees this marker and delegates module/adapter/plugin changes to the subprocess, only restarting the script process for entry script or framework source code changes.

#### 2. systemd (Linux Server)

`RestartForceExitStatus=42` makes exit code 42 trigger a restart (default `on-failure` only applies to non-zero codes):

```ini
[Service]
ExecStart=/usr/bin/python3 /opt/mybot/main.py
Restart=on-failure
RestartForceExitStatus=42
RestartSec=2
User=mybot
```

#### 3. Docker / docker-compose

Inside a container, PID 1 is the application process, and exiting with code 42 causes the container to exit—use `restart` policy to make it automatically restart:

```yaml
services:
  bot:
    build: .
    restart: unless-stopped   # Restart for any exit (including 42)
```

> Inside the container, `epsdk restart` performs an in-process hot restart for PID 1 instances, not exiting the container; full process restart is managed by the `restart` policy. See [Deployment → Container Restart (PID 1 Instance)](../user-guide/deployment.md#container-restart-pid-1-instance).

#### 4. PM2 (Node Ecosystem Operations)

```bash
pm2 start main.py --name mybot --interpreter python3
# 42 is treated as an exit code, PM2 defaults to restart; set restart_delay for debouncing
pm2 set mybot.restart_delay 2000
```

#### 5. supervisord

```ini
[program:mybot]
command=python3 /opt/mybot/main.py
autorestart=true
exitcodes=0,2,42    # 42 is also treated as "normal exit requiring restart"
```

#### 6. Pure Python Custom Supervisor

```python
import subprocess, sys, time

while True:
    p = subprocess.Popen([sys.executable, "main.py"])
    code = p.wait()
    if code == 42:          # Hard restart request
        time.sleep(0.5)
        continue
    if code == 0:           # Normal exit
        break
    time.sleep(3)           # Exception exit, backoff retry
```

> **Behavior without a supervisor**: Running directly with `python main.py`, calling `hard_restart()` exits the process with code 42 and does not restart. In this case, you should integrate with any of the above supervisors.



### 性能基准与调优

# Performance Benchmarking and Tuning

> [!TIP]
> **When to read this**: When you care about event throughput and latency figures, need capacity assessment before deployment, or want to compare performance regressions before and after a version upgrade. Skip this if you don't need it — it won't affect the use of any other features.

## Measured Benchmarks (2026-10-05, Python 3.13.14)

Two rounds of measurements on the same machine (warm-up + multi-round sampling with percentile calculation), with NoneBot2 2.5.0 as an independent environment control.
All figures can be reproduced using the repository's built-in benchmark: `python tests/performance/benchmark.py`.

### Event Dispatching (ops/s, higher is better)

| Benchmark | ErisPulse | NoneBot2 2.5.0 | Comparison |
|---|---|---|---|
| Bus single-handler serial latency | **9,189** | 3,021 | 3.0× |
| Bus flood throughput (1000 events/round) | **9,877** | 2,055 | 4.8× |
| 10 handlers/event throughput | **4,309** | 435 | 9.9× |
| Command hit (/command) | **2,165** | 677 | 3.2× |
| Command miss (non-command messages) | **10,818** | 921 | 11.7× |
| Message bridge single-handler (default full chain) | **2,804** | 2,144 | 1.3× |

### Other Subsystem Capabilities (after optimization)

| Benchmark | ops/s | Benchmark | Value |
|---|---|---|---|
| getConfig hot read | 1,086,957 | ORM single create | 407/s |
| KV aset (sqlite) | 1,659 | GET /health (ASGI) | 1,188/s |
| KV aget (sqlite) | 3,333 | module.call RPC | 148,905/s |
| End-to-end message round-trip | 298 | Mixed workload | 142/s |

### Startup Time

| Phase | ErisPulse | NoneBot2 |
|---|---|---|
| Interpreter idle baseline | 59.5ms | — |
| Cold import | 241.7ms | 249.6ms |
| sdk.init / NoneBot init | 30.8ms | 162.3ms |

## Self-Run Benchmarks and Regression Comparison

```bash
# Quick mode (about 1/4 of the samples, for smoke testing)
python tests/performance/benchmark.py --quick

# Persist the full baseline to disk (8 suites: config/event/storage/send/router/module/overall/startup)
python tests/performance/benchmark.py --json baseline.json

# Compare against an old baseline (differences within the ±5% threshold are treated as noise)
python tests/performance/benchmark.py --compare baseline.json

# HTML report / specify the storage suite backend
python tests/performance/benchmark.py --html report.html
python tests/performance/benchmark.py --backend mysql
```

> CI note: benchmark numbers fluctuate from machine to machine. The ±5% threshold of `--compare` is only suitable for before-and-after comparison on the **same machine** (upgrade verification), not for cross-machine gating.

## Tuning Highlights

1. **The full-pipeline bottleneck of the message bridge lies in session transcript recording**: transcript recording is enabled by default (since 2.9, with in-memory buffering + background batch flushing to disk); it can be disabled if no audit requirement exists, boosting full-pipeline throughput from ~2,804 → 3,774 ops/s
2. **GC management**: the `proactive_gc` configuration group of `ErisPulse.framework` (interval / full_every / memory_growth_mb / `idle_only`) — GC is automatically skipped during event storms; `gc.freeze()` during the init phase is already built in
3. **Storage backends**: local single-machine sqlite (WAL) is sufficient; switch to mysql / postgres when multiple instances share a data layer (see [Storage Backends](storage-backends.md))
4. **Hot paths are already optimized** (since 2.9, no configuration required): transcript batch flushing, i18n caching, log level guards, matcher pre-compilation, and unified flushing of deferred config writes
5. **Command governance state caps**: cooldown/rate-limit/quota state tables are capped at 4096 entries (oldest entries evicted when exceeded); no adjustment is needed even for deployments at very large group scales

## Memory Diagnostics

When troubleshooting "memory consumption increases over time," take a snapshot with a label before and after the suspected code path. Snapshots with the same label are automatically compared to calculate the increment (using both RSS and tracemalloc metrics):

```python
from ErisPulse.runtime import log_snapshot, snapshot

class MyModule(BaseModule):
    async def on_load(self, event):
        snapshot("MyModule.load")            # Collects and returns a dict (including RSS delta by label)

    async def on_unload(self, event):
        log_snapshot("MyModule.unload")      # Collects with the same metric and logs at TRACE level
```

- `snapshot(label)` returns a machine-readable dict, suitable for assertions and reporting; `log_snapshot(label)` directly logs at TRACE level, suitable for temporary troubleshooting
- Label snapshots are bounded in memory and will not leak with repeated calls; combined with process metrics from the `/metrics` endpoint, they can be used for long-term trend analysis
- Residual memory growth after module unload usually indicates missing ownership (see the `bind_owner` background task entry in the [Ownership System](ownership.md))



### runtime 工具带

# The runtime Toolbelt

> [!TIP]
> **When to read this**: When you want a one-stop overview of the
> runtime tools that the `ErisPulse.runtime` package provides for
> direct import. Detailed usage of each capability lives in its
> corresponding topic documentation; this page serves as a
> quick-reference index plus usage notes for a few capabilities
> without a dedicated topic.

`ErisPulse.runtime` is the framework's aggregated export layer: it gathers
runtime tools scattered across modules into a single entry point, so scripts,
modules, and adapter code uniformly use `from ErisPulse.runtime import X`,
without needing to remember deep import paths.

## Capability Quick Reference

| Category | Name | Purpose | Details |
|------|------|------|------|
| Ownership | `bind_owner` | Sew owner context into callbacks / thread entry points | [Ownership System](ownership.md) |
| Ownership | `owner_scope` / `get_current_owner` | Code-block-level ownership context | [Ownership System](ownership.md) |
| Ownership | `get_owner_tasks` / `cancel_owner_tasks` | Query / cancel background tasks of an owner | [Ownership System](ownership.md) |
| Background Tasks | `spawn_background` / `spawn_later` / `spawn_thread` | Background coroutines / delayed tasks / thread tasks | [Lifecycle Management](lifecycle.md) |
| Background Tasks | `cancel_all_background_tasks` / `run_main_loop` | Finalizing background tasks and main loop registration | [Lifecycle Management](lifecycle.md) |
| Event Context | `get_current_trace_id` | Read the current trace ID | [Trace ID](interaction.md#trace-id) |
| Event Context | `get_send_receipts` | Read the send receipt ledger of message transactions | [Message Tx](interaction.md#message-tx) |
| Event Context | `get_current_event_account` / `get_current_caller` / `get_handler_waits` | Event account / caller / wait table reading | [Interaction Session System](interaction.md) |
| Memory | `snapshot` / `log_snapshot` | RSS + tracemalloc snapshots with labels (increments computed automatically) | [Memory Diagnostics](performance.md#memory-diagnostics) |
| Memory | `get_rss_mb` / `get_traced_mb` | Current process memory readings | [Memory Diagnostics](performance.md#memory-diagnostics) |
| Config Parsing | `dict_to_dataclass` | dict → type-safe dataclass instance | See the next section |
| Config Parsing | `dataclass_to_defaults_dict` / `dataclass_to_toml_with_comments` | dataclass → defaults dict / TOML serialization with comments | [Declarative Configuration](../developer-guide/configuration.md) |
| Troubleshooting | `explain_module` / `explain_event` / `explain_trace` | Module / event / message chain diagnostics | [Startup Troubleshooting](startup.md) and [Event Handling](../getting-started/event-handling.md) |
| Troubleshooting | `format_diagnostic_block` / `log_diagnostic` / `extract_user_frame` | Exception diagnostic block rendering and user frame extraction | [Startup Flow](startup.md) |
| Exception Fallback | `setup_exception_handling` / `global_exception_handler` | Mounting the global exception handler | [Startup Flow](startup.md) |
| Security | `redact_secret` | Redact sensitive values in logs / reports | [Startup Flow](startup.md) |
| Metrics | `metrics` / `MetricsRegistry` | Runtime metrics registry (data source for the `/metrics` endpoint) | [Deployment Guide](../user-guide/deployment.md) |

## dict_to_dataclass: dict → Type-Safe Objects

The "reverse direction" of declarative dataclass configuration — parse any dict (API responses, webhook
payloads, user input) into type-safe instances according to declarations, replacing hand-written
`data.get("x", default)` chains:

```python
from dataclasses import dataclass, field
from ErisPulse.runtime import dict_to_dataclass

@dataclass
class WebhookPayload:
    order_id: str
    amount: float = 0.0
    tags: list = field(default_factory=list)
    remark: str = ""

payload = dict_to_dataclass(WebhookPayload, {
    "order_id": "A-1024",
    "amount": "99.5",           # str → float auto-converted
    "unknown_key": "ignored",   # undeclared fields are automatically ignored
})
payload.amount                  # 99.5 (float)
```

- Type conversion (str → int/float, etc.), default value filling, and recursive filling of nested dataclasses
- Environment variable override: when a field declares `metadata={"env": "NAME"}`, the priority order is environment variable > data > default value
- The hot-reload callback of declarative configuration classes (`ConfigClass` / `BaseConfig`) internally uses it to perform the dict → config object conversion



====
技术标准
====


### 会话类型标准

# ErisPulse Session Type Standard

> [!TIP]
> **When to read this**: When you are mapping platform-native sessions to standard types (private/group/channel/guild/thread) in an adapter, or when you are unsure which target type to pass to `Send.To()` in a module and want to understand the automatic conversion of `event.reply()`. Skip if not needed.

This document defines the session type standards supported by ErisPulse, including receive event types and send target types.

## 1. Core Concepts

### 1.1 Receive Type vs. Send Type

ErisPulse distinguishes two session types:

- **Receive Type**: The `detail_type` field of events for receiving
- **Send Type**: The target type for the `Send.To()` method when sending messages

### 1.2 Type Mapping Relationship

```
Receive Type (detail_type)     Send Type (Send.To)
─────────────────        ────────────────
private                 →        user
group                   →        group
channel                 →        channel
guild                   →        guild
thread                  →        thread
user                    →        user
```

**Key Points**:
- `private` is the receive type for OB12 private messages and `send_message.detail_type`; `user` is the convenient target name for ErisPulse `Send.To()`, and when the protocol adapter sends to an OB12 backend, it must map back to `private`
- `group`, `channel`, `guild`, `thread` have the same types for receiving and sending
- **Recommended Path**: Use `event.reply()` directly — it automatically completes type conversion and target inference, no manual handling required (the automatic conversion from `private` to `user` happens here)
- **When sending manually**: Pass the send type directly (e.g., `Send.To("user", ...)`); manually passing the receive type with `Send.To("private", ...)` can also be automatically converted, but it is not recommended (see §6.1)

## 2. Standard Session Types

### 2.1 OneBot12 Standard Types

#### private
- **Receive Type**: `private`
- **Send Type**: `user`
- **Description**: One-on-one private chat messages
- **ID Field**: `user_id`
- **Applicable Platforms**: All platforms supporting private chats

#### group
- **Receive Type**: `group`
- **Send Type**: `group`
- **Description**: Group chat messages, including various forms of groups (e.g., Telegram supergroup)
- **ID Field**: `group_id`
- **Applicable Platforms**: All platforms supporting group chats

#### channel
- **Receive Type**: `channel`
- **Send Type**: `channel`
- **Description**: OneBot12 standard channel messages, including the associated guild and channel identifiers
- **Event ID Fields**: `guild_id`, `channel_id`, `user_id`
- **Send Location Fields**: `guild_id`, `channel_id`
- **Applicable Platforms**: Platforms with corresponding channel models; if standard fields are not available, keep corresponding type empty values as per specification

### 2.2 ErisPulse Extended Types

#### user
- **Receive Type**: `user` (an extended type accepted by the framework; OB12 private chat events use `private`)
- **Send Type**: `user` (the convenient target name for `Send.To()`)
- **Description**: Not a standard OneBot12 detail_type; OB12 protocol senders should convert to `private`
- **ID Field**: `user_id`

#### guild
- **Receive Type**: `guild`
- **Send Type**: `guild`
- **Description**: Server/community messages, typically used for Discord Guild-level events
- **ID Field**: `guild_id`
- **Applicable Platforms**: Discord and others

#### thread
- **Receive Type**: `thread`
- **Send Type**: `thread`
- **Description**: Topic/sub-channel messages, used for sub-discussion areas in communities
- **ID Field**: `thread_id`
- **Applicable Platforms**: Discord Threads, Telegram Topics, etc.

## 3. Platform Type Mapping

### 3.1 Mapping Principles

Adapters are responsible for mapping native platform types to ErisPulse standard types:

```
Platform Native Type → ErisPulse Standard Type → Send Type
```

### 3.2 Common Platform Mapping Examples

#### Telegram
```
Telegram Type          ErisPulse Receive Type    Send Type
─────────────────      ────────────────       ───────────
private                private                 user
group                  group                   group
supergroup             group                   group  # Mapped to group
channel                channel                 channel
```

#### Discord
```
Discord Type          ErisPulse Receive Type    Send Type
─────────────────      ────────────────       ───────────
Direct Message         private                user
Text Channel           channel                channel
Guild                  guild                  guild
Thread                 thread                 thread
```

#### OneBot11
```
OneBot11 Type        ErisPulse Receive Type    Send Type
─────────────────      ────────────────       ───────────
private                private                user
group                  group                  group
discuss                group                  group  # Mapped to group
```

## 4. Custom Type Extension

### 4.1 Registering Custom Types

Adapters can register custom session types:

```python
from ErisPulse.Core.Event import register_custom_type

# Register custom type
register_custom_type(
    receive_type="my_custom_type",
    send_type="custom",
    id_field="custom_id",
    platform="MyPlatform"
)
```

### 4.2 Using Custom Types

After registration, the system automatically handles conversion and inference for this type:

```python
# Automatic inference
receive_type = infer_receive_type(event, platform="MyPlatform")
# Returns: "my_custom_type"

# Convert to send type
send_type = convert_to_send_type(receive_type, platform="MyPlatform")
# Returns: "custom"

# Get corresponding ID
target_id = get_target_id(event, platform="MyPlatform")
# Returns: event["custom_id"]
```

### 4.3 Unregistering Custom Types

```python
from ErisPulse.Core.Event import unregister_custom_type

unregister_custom_type("my_custom_type", platform="MyPlatform")
```

## 5. Automatic Type Inference

When an event does not have an explicit `detail_type` field, the system infers the type based on the available ID fields:

> [!NOTE]
> **Behavior Change in 2.7.0+**: `detail_type` is only directly used if it is a **known session type** (standard or custom). For `notice`/`request` events, `detail_type` (e.g., `group_member_increase`, `friend_increase`) is a **semantic subtype** rather than a session type, and the correct session type is inferred from the ID fields instead.

### 5.1 Inference Priority

```
Priority (from high to low):
1. group_id     → group
2. channel_id   → channel
3. guild_id     → guild
4. thread_id    → thread
5. user_id      → private
```

### 5.2 Usage Examples

```python
# Event only has group_id
event = {"group_id": "123", "user_id": "456"}
receive_type = infer_receive_type(event)
# Returns: "group" (group_id is prioritized)

# Event only has user_id
event = {"user_id": "123"}
receive_type = infer_receive_type(event)
# Returns: "private"

# For notice events, detail_type is a semantic subtype; in 2.7.0+ it is inferred from ID fields
event = {"type": "notice", "detail_type": "group_member_increase", "group_id": "123"}
receive_type = infer_receive_type(event)
# Returns: "group" (not "group_member_increase")
```

## 6. API Usage Examples

### 6.1 Sending Messages

```python
from ErisPulse import adapter

# Send to user
await adapter.myplatform.Send.To("user", "123").Text("Hello")

# Send to group
await adapter.myplatform.Send.To("group", "456").Text("Hello")

# Automatic conversion private → user: manually passing receive type is not recommended (may have compatibility issues)
await adapter.myplatform.Send.To("private", "789").Text("Hello")
# Internally automatically converted to: Send.To("user", "789")
# Recommended approach: when sending manually, use the send type directly (e.g., user), or use event.reply() to automatically complete the conversion (see 6.2)
```

### 6.2 Event Reply

```python
from ErisPulse.Core.Event import Event

# Event.reply() automatically handles type conversion (recommended approach)
await event.reply("Reply content")
# Internally automatically uses the correct send type (automatic conversion from private → user happens here)
```

### 6.3 Command Handling

```python
from ErisPulse.Core.Event import command

@command(name="test")
async def handle_test(event):
    # System automatically handles session types
    # No need to manually determine whether to use group_id or user_id
    await event.reply("Command executed successfully")
```

## 7. Core API Reference

### 7.1 Type Conversion

```python
from ErisPulse.Core.Event import convert_to_send_type, convert_to_receive_type

# Receive type → Send type
convert_to_send_type("private")  # → "user"
convert_to_send_type("group")    # → "group"

# Send type → Receive type
convert_to_receive_type("user")   # → "private"
convert_to_receive_type("group")  # → "group"
```

### 7.2 ID Field Query

```python
from ErisPulse.Core.Event import get_id_field, get_receive_type

get_id_field("group")    # → "group_id"
get_id_field("private")  # → "user_id"

get_receive_type("group_id")  # → "group"
get_receive_type("user_id")   # → "private"
```

### 7.3 One-step Get Send Information

```python
from ErisPulse.Core.Event import get_send_type_and_target_id

event = {"detail_type": "private", "user_id": "123"}
send_type, target_id = get_send_type_and_target_id(event)
# send_type = "user", target_id = "123"

# Directly used with Send.To()
await adapter.Send.To(send_type, target_id).Text("Hello")
```

### 7.4 Get Target ID

```python
from ErisPulse.Core.Event import get_target_id

event = {"detail_type": "group", "group_id": "456"}
get_target_id(event)  # → "456"
```

## 8. Utility Methods

```python
from ErisPulse.Core.Event import (
    is_standard_type,
    is_valid_send_type,
    get_standard_types,
    get_send_types,
    clear_custom_types,
)

is_standard_type("private")     # True
is_standard_type("custom_type") # False

is_valid_send_type("user")      # True
is_valid_send_type("invalid")   # False

get_standard_types()  # {"private", "group", "channel", "guild", "thread", "user"}
get_send_types()      # {"user", "group", "channel", "guild", "thread"}

clear_custom_types()                # Clear all
clear_custom_types(platform="discord")  # Clear only for specified platform
```

## 9. Best Practices

### 7.1 Adapter Developers

1. **Use Standard Mapping**: Map to standard types as much as possible, rather than creating new types
2. **Correct Conversion**: Ensure the mapping relationship between receive types and send types is correct
3. **Preserve Original Data**: Keep the original event type in `{platform}_raw`
4. **Document**: Explain the type mapping relationship in the adapter documentation

### 7.2 Module Developers

1. **Use Utility Methods**: Use utility methods like `get_send_type_and_target_id()`
2. **Avoid Hardcoding**: Do not write code like `if group_id else "private"`
3. **Consider All Types**: Code should support all standard types, not just private/group
4. **Flexible Design**: Use event wrapper methods rather than directly accessing fields

### 7.3 Type Inference

- **Prefer detail_type**: If there is an explicit field, do not infer
- **Reasonable Use of Inference**: Only use inference when there is no explicit type
- **Pay Attention to Priority**: Understand the inference priority to avoid unexpected results

## 10. Common Questions

### Q1: Why does private need to be converted to user when sending?

A: This is a requirement of the OneBot12 standard. `private` is a concept for receiving, and `user` is more semantically appropriate for sending.

### Q2: How to support new session types?

A: Register custom types using `register_custom_type()`, or directly use standard types such as `channel`, `guild`, etc.

### Q3: What to do if the event does not have detail_type?

A: The system will automatically infer based on the available ID fields. The priority is: group > channel > guild > thread > user.

### Q4: How should adapters map Telegram supergroup?

A: In the adapter's conversion logic, map `supergroup` to the standard `group` type.

### Q5: How to handle special platforms like email?

A: For uncommon or platform-specific types, use `{platform}_raw` and `{platform}_raw_type` to preserve original data, and let the adapter handle it.

## 11. Related Documents

**Adapter Side (Mapping and Conversion)**:
- [Event Conversion Standard](event-conversion.md) - Complete event conversion specification
- [Send Method Specification](send-method-spec.md) - Naming and parameter specification for Send methods
- [Adapter Development Guide](../developer-guide/adapters/) - Complete adapter development guide

**Module Side (Don't want to manually handle type conversion)**:
- Using `event.reply()` automatically completes type conversion and target inference; see [Event Wrapper Class Details](../developer-guide/modules/event-wrapper.md)



====
生态模块
====


### ErisPulse-App 安装与使用

# ErisPulse-App

> [!TIP]
> **When to read this**: Read this when you want to create, run, and manage bot instances with a graphical interface on your phone or computer—without touching a terminal or installing a separate Python environment. Skip it if you don't need that.

[ErisPulse-App](https://github.com/ErisPulse/ErisPulse-App) is the **official multi-platform client** maintained directly by ErisDev (already released for Android / Windows / Linux / macOS).
It provides a fully native graphical management interface: create, run, and manage multiple bot instances on your phone or computer,
with no terminal required and no separate Python environment installation needed.

> [!IMPORTANT]
> ErisPulse-App is an **independently installed client application**, not a module installed via `epsdk install`.
> It comes with a built-in Python runtime and the ErisPulse SDK, ready to use right after installation—**it even runs directly on mobile phones**.

## Feature Overview

- **Multiple Instance Management**: Create / Start / Stop / Delete multiple instances, with ports and access tokens automatically assigned. Supports new environments or cloning existing environments.
- **Overview Dashboard**: Adapter / Module / Online Robot / Total Event Count statistics, CPU / Memory usage alerts with color changes.
- **Module Store**: Search and tag filtering, one-click install / upgrade / uninstall, install specific versions, support for pip mirror sources and Git packages.
- **Event Stream + Event Builder**: Real-time event viewing, visual construction of test events and submission to adapters.
- **Monitoring**: Unified view of logs / lifecycle / audit.
- **Command Management**: Global settings such as prefixes and aliases, enable/disable and platform whitelists/blacklists.
- **Robot Overview / Configuration / File Management**: Direct native interface operations on instances.
- **Background Persistence**: Android foreground service for survival; Windows minimize to system tray, closing the window does not interrupt instances.
- **Dynamic Module Windows**: Automatically appear in the sidebar navigation (same group as Dashboard) for pages registered by modules, click to navigate directly.

## Supported Platforms

All platform installers can be downloaded from [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases); simply choose the one that suits your needs:

| Platform | Installer | Description |
|----------|-----------|-------------|
| Android | `online-*.apk` / `offline-*.apk` | **Run directly on your phone**, no computer required |
| Windows | `windows-x64-setup.exe` / `windows-x64.zip` | Installer version / portable version |
| Linux | `linux-x64.tar.gz` | Extract and use |
| macOS | `macos-arm64.zip` | Apple Silicon (arm64) |

A single Flutter codebase covers all platforms.

## Installation Method (Android / Direct Phone Execution)

Download the APK from [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) and install it. There are two builds available:

| Build | Runtime Image | Use Case |
|-------|---------------|----------|
| `erispulse-app-online-*.apk` | Downloaded on first launch | Smaller installation package, suitable for good network conditions |
| `erispulse-app-offline-*.apk` | Embedded in the APK | Offline self-contained, no internet required after installation |

Both builds follow the same installation steps:

1. Download and install the APK, and allow notification permissions when prompted (to keep the background service alive).
2. After the initialization banner appears on the home screen, click to run the first initialization (including progress and log views).
3. Create an instance and start it.
4. Configure adapters and model API keys in the App's built-in management interface.

> The offline package is self-contained—no internet connection is required after installation. If the download is slow or unstable on first launch, you can switch the download source to a mirror (ghfast / gh-proxy) in the settings page.

### Installation Method (Desktop: Windows / Linux / macOS)

1. Download the installation package for your platform from [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases)  
   (Windows: `setup.exe` or portable `zip`, Linux: `tar.gz`, macOS: `zip`)
2. Install and launch the application.
3. On the welcome page, select the ErisPulse SDK version to install (default is the latest).
4. Create an instance and start it.

---

## How It Works

```
┌────────────────────────────────────────────────────┐
│  ErisPulse-App (Flutter)                            │
│                                                    │
│  Native UI ── Dashboard REST / WS API              │
│       │                                            │
│       ├── Android: Foreground Service + proot + Ubuntu rootfs │
│       │        + Python + ErisPulse Instance       │
│       └── Desktop: Built-in Python + Direct Process Management │
└────────────────────────────────────────────────────┘
```

- **Android**: The instance runs within a proot (userspace chroot) hosted by a foreground service (background isolate). Even after the UI is closed, the bot continues to run and automatically restarts on crash.
- **Desktop**: The instance runs as a direct child process of the App. On Windows, it supports minimizing to the system tray to stay in the background (closing the window does not interrupt the instance). When the App restarts, it automatically resumes management of any still-running instances, and all instances are stopped together when exiting.
- On all platforms, the native UI communicates with the instance through the REST / WebSocket API at `127.0.0.1:<port>/Dashboard/*`, sharing the same API as [ErisPulse-Dashboard](dashboard.md).

## Relationship with SDK

- ErisPulse SDK is embedded in the App: Android is bundled in the Ubuntu image, desktop is installed from PyPI (optional version on welcome page, default latest)
- Instances in the App are equivalent to those created by the command line `epsdk`, and can use the same modules/adapters
- Module developers can register custom pages via the [Dashboard window registration API](dashboard.md): the window will automatically appear in the App's side navigation (grouped the same as Dashboard), and clicking will navigate to the corresponding page for rendering

---



### 工作台使用指南

# ErisPulse Workbench

> [!TIP]
> **When to read this**: When you want to submit a module/adapter to the module store, apply for a `plugin-xxx.erisdev.com` website address, automatically submit modules via script or CI, or enable your own website to support "login with ErisPulse account", read this. Skip if not needed.

[ErisPulse Workbench](https://workbench.erisdev.com/) is the **unified account center and creator backend** of the ecosystem: one account connects the module store, hosted domains, and open APIs. It is a fully online service that **requires no package installation**—just open the webpage, log in, and you're ready to use it.

```text
GitHub / Codeberg / Yunhu / Email login
            │
            ▼
      ErisPulse Account ──── Two-factor authentication (optional)
            │
   ┌────────┼─────────────┬──────────────┐
   ▼        ▼             ▼              ▼
Module Management   Hosted Domains   Access Tokens   OAuth Applications
(Store)           (Website Addresses) (Scripts/CI) (Third-party Login)
```

---

## Login and Account

The Workbench supports four login methods. Unconfigured login methods will not appear on the login page:

| Method | Applicable Scenario |
|--------|---------------------|
| GitHub | Authors whose module code is hosted on GitHub |
| Codeberg | Authors whose module code is hosted on Codeberg |
| Yunhu | Users using the Yunhu platform |
| Email | Users without the above accounts: username + email + password; during registration, a 6-digit verification code received by email is required |

> [!NOTE]
> The same account can bind multiple login identities on the "Profile" page. After logging in with different methods and binding them together, you can access the same account using any of the methods next time.

**Two-factor authentication**: On the "Profile" page, you can enable two-factor authentication based on Time-based One-Time Password (TOTP). Just scan the QR code with any authenticator app. After enabling, dynamic codes are required for login and sensitive operations such as deleting modules or domains.

> [!WARNING]
> The TOTP secret key is **only displayed once when enabled**. If you lose the key, you won't be able to log in. Please save it securely.

---

## Module Management

All modules and adapters in the module store are managed in the Workbench.

### Submitting a Module

1. Go to "Submit New Module" on the left.
2. Fill in the form:

| Field | Description |
|-------|-------------|
| Name | Module name, consistent with the entry-point key |
| Type | `module` (functional module) or `adapter` (adapter) |
| PyPI Package Name | e.g., `ErisPulse-MyModule` |
| Description | At least 10 characters |
| Author | Author name displayed in the store |
| Repository URL | Repository on `github.com` or `codeberg.org` |
| Category | Tools / Entertainment / Management / Notifications / AI / Platform / Analysis |
| Tags, Multi-language, Minimum SDK Version | Optional |

3. After submission, the module is distributed via the module index repository and usually appears in the store within a few minutes.

Newly submitted modules are initially marked as "Unverified"—indicating they have not yet passed official review. Users will receive a risk warning when installing. After review, the status changes to "Verified".

### Editing and Batch Operations

In the "Module List," go to your module's detail page to modify all metadata such as description, repository URL, category, tags, upload module icons; you can also enable multi-select mode to **batch verify / unverify / delete** multiple modules (only one dynamic code input is required for batch operations).

### Claiming Ownership

Modules already in the store but not submitted by you (e.g., previously collected by someone else) can be claimed back to your account:

- **Automatic Claiming**: Log in with the same GitHub/Codeberg account as the module repository. When the system identifies matching repository ownership, the claim is automatically completed.
- **Manual Claiming**: On the module detail page, click "Claim This Module" and fill in the reason. The transfer is processed after administrator review.

---

## Hosted Domains

Each module that has been indexed can apply for a free website address in the format `plugin-ModuleName.erisdev.com`, used for hosting the module's homepage, documentation, or demo site.

| Limit | Value |
|-------|-------|
| Per module | 2 domains |
| Per account | 10 domains |
| Unverified | Released after 7 days, allowing others to reapply the domain |

### Four Ways to Connect

| Method | How to Use | Suitable For |
|--------|------------|--------------|
| **Repository Branch** (Recommended) | Fill in the repository URL and branch name; the Workbench directly reads static files from this branch | The site source code is in the module repository; updates are pushed automatically |
| **Redirect** | 301 redirect to your specified `https://` address when accessing this domain | Already have your own website and just want a memorable entry point |
| **Your Own Server** | Add a CNAME/A/AAAA record pointing to your server | You have deployed the site yourself |
| Upload Static Site | Upload a zip package, hosted by platform object storage | Currently limited to internal testing, not fully open |

For the "Repository Branch" method, the branch name is defaulted to `ep-site`—a conventionally used branch name for the site. It is recommended to place the site files in this separate branch to avoid contaminating the main branch code.

### Application Process

1. Go to "Hosted Domains" on the left and select the module to which you want to attach the domain (only modules under your name are selectable).
2. Fill in the prefix; availability is checked in real time as you type. The prefix only allows lowercase letters, numbers, and hyphens in the middle.
3. Select the connection method and fill in the corresponding information, then submit.

**Review Rules**: The **first domain** for each module is activated directly; from the second onwards, administrator review is required. The review result will be notified via email.

### Ownership Verification

To prevent someone from pointing a domain to a repository or server that does not belong to them, "Repository Branch" and "Your Own Server" methods require ownership verification:

| Method | Verification Method |
|--------|---------------------|
| Repository Branch | Place a file `erisdev-site-verify.txt` in the root directory of the branch, with the verification code provided by the Workbench as content |
| Your Own Server | Provide `/.well-known/erisdev-verify.txt` on your server, with the same content as above |

After placing the file, return to the Workbench and click "Complete Verification." Before verification, accessing the domain will display a "Waiting for Ownership Verification" notice page.

### Management Operations

On each domain card, you can:

- **Pause / Resume**: After pausing, accessing displays "Site Paused," but the content is retained.
- **Delete**: Releases the domain and all associated resources, requiring a dynamic code input.
- **Change Repository or Branch**: After modification, the domain returns to the pending verification state; re-verification is required for the changes to take effect.

---

## Open APIs

The Workbench is also an OAuth 2.0 authorization server, providing two types of capabilities externally.

### Access Tokens

When scripts or CI use the Workbench API (e.g., for automatic module submission), use access tokens instead of account passwords:

1. Go to "Open Platform → Access Tokens," fill in the name, and click "Generate Token."
2. The token format is `epat_` + 40 hexadecimal digits, **displayed only once upon generation.**
3. Include the token in the `Authorization: Bearer epat_…` header for requests.

Each account can have up to 10 tokens. If two-factor authentication is enabled, you can check "No Dynamic Code Required"—afterward, using this token to call sensitive interfaces will no longer require a dynamic code, suitable for unattended CI.

> [!TIP]
> The request body must be UTF-8 encoded JSON. Windows terminals default to GBK, and directly passing Chinese characters will be rejected by the server—first execute `chcp 65001`, or save the request body as a file and submit it using `curl --data-binary @body.json`.

### OAuth Applications

To enable your own website or tool to support "login with ErisPulse account":

1. Go to "Open Platform" and register an application: fill in the name and callback address (multiple are allowed).
2. Obtain `client_id` and `client_secret`—**the secret is displayed only once**, and can be reset at any time.
3. Integrate according to the standard OAuth 2.0 authorization code flow:

| Endpoint | Purpose |
|----------|---------|
| `/oauth/authorize` | Redirect users to authorize |
| `/oauth/token` | Exchange authorization code for token |
| `/api/userinfo` | Get user information (excluding email) using the token |

Each account can register up to 5 applications.

---

## Other Pages

- **Ecosystem Updates**: Summarizes version releases and issues in the ErisPulse main repository and module index repository.
- **Usage Documentation**: Built-in usage instructions in the Workbench, corresponding to the content of this document, supporting five languages.

---

## Frequently Asked Questions

### Why doesn't my submitted module appear in the store immediately?

Module indexing is asynchronously distributed via the module index repository and usually takes a few minutes to take effect. You can check the operation status in the module list; "Applied" indicates success.

### Why does domain verification keep failing?

Ensure the **path and content** of the verification file exactly match what is displayed in the Workbench (paths are case-sensitive, and content should have no extra spaces or line breaks). For the "Repository Branch" method, also confirm the file is in the branch you specified.

### How long does it take for a domain to become active after application?

For "Repository Branch" and "Redirect" methods, activation is immediate after verification. For "Your Own Server" method, it also requires waiting for DNS records to propagate globally, usually a few minutes.

---



### Dashboard 使用与视窗注册

# ErisPulse-Dashboard

> [!TIP]
> **When to read this**: Read this when you want to manage your bot through a web-based visual interface (start/stop modules, edit configurations, view logs, monitor event streams), or when you want to register a Dashboard management page for your own module. Skip it if you don't need these.

[ErisPulse-Dashboard](https://pypi.org/project/ErisPulse-Dashboard/) is a **Web management panel module** maintained directly by ErisDev, providing ErisPulse with a visual runtime management interface: module start/stop, configuration editing, log viewing, event stream monitoring, and more.

> [!IMPORTANT]
> Dashboard is **not** a built-in feature of the ErisPulse framework and requires separate installation:
>
> ```bash
> epsdk install Dashboard
> ```

Dashboard also supports other ErisPulse modules registering custom management pages to the sidebar. Once registered, users can switch directly to the module's dedicated view page within the Dashboard, without needing to develop a standalone frontend interface.

> [!NOTE]
> View registration is an **optional feature**.
>
> - If the Dashboard module is **not installed** or **not loaded**, calling `sdk.Dashboard.register_view()` will raise an exception
> - Be sure to wrap the registration code in `try/except` to ensure that other functionality of the module itself is not affected
> - It is recommended to check whether Dashboard is available before registering: `hasattr(sdk, 'Dashboard') and sdk.Dashboard`

---

## How It Works

```
Module on_load()
  → Calls sdk.Dashboard.register_view(...)
  → Dashboard backend stores view information
  → WebSocket notifies the frontend
  → Frontend dynamically creates sidebar navigation item + page container
  → User clicks to view the module view
```

---

## Registration API

```python
sdk.Dashboard.register_view(
    id="MyModule",                    # Required, unique identifier
    title="My Module",                # Chinese name
    title_en="My Module",             # English name
    icon_svg='<svg>...</svg>',        # Sidebar icon SVG
    html_content='<div>...</div>',     # Page HTML content
    js_content='function xxx() {}',    # Page JavaScript logic
    css_content='.my-style {}',        # Optional custom CSS
    iframe_url='',                     # iframe mode URL (choose either this or html_content)
    loader="loadMyModuleView",         # JS function name called when switching to this page
    group="group_extensions",          # Sidebar group
    group_title="",                    # Custom group name in Chinese
    group_title_en="",                 # Custom group name in English
)
```

### Parameter Descriptions

| Parameter | Type | Required | Description |
|------|------|------|------|
| `id` | `str` | Yes | Unique identifier of the view; module name recommended |
| `title` | `str` | No | Chinese display name, defaults to `id` |
| `title_en` | `str` | No | English display name, defaults to `title` |
| `icon_svg` | `str` | No | Complete SVG string for the sidebar icon |
| `html_content` | `str` | No* | Page HTML content in injection mode |
| `js_content` | `str` | No | Page JavaScript code |
| `css_content` | `str` | No | Page custom CSS styles |
| `iframe_url` | `str` | No* | URL in iframe mode; `html_content` is ignored when set |
| `loader` | `str` | No | JS function name automatically called when the page is activated |
| `group` | `str` | No | Sidebar group identifier, defaults to `group_extensions` |
| `group_title` | `str` | No | Chinese title of the custom group |
| `group_title_en` | `str` | No | English title of the custom group |

> *At least one of `html_content` and `iframe_url` must be provided; otherwise the page will be blank.

---

## Two Injection Modes

### Mode 1: HTML/JS Injection (Recommended)

Provide HTML, JS, and CSS strings directly, and Dashboard will inject the content into the page. This mode is fully consistent with the Dashboard's styling; it is recommended to use the CSS class names provided by Dashboard.

```python
sdk.Dashboard.register_view(
    id="HelloPage",
    title="Hello Page", title_en="Hello",
    icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/></svg>',
    html_content='<h1 class="page-title">Hello World</h1><div class="card"><div class="card-body">This is a sample page</div></div>',
    group="group_tools",
)
```

> For a complete weather module example (including API routes, JS interactions, etc.), see [Complete Module Example](#complete-module-example) below.

### Mode 2: iframe Embedding

The module provides its own HTML page URL (routes must be registered by the module itself), and Dashboard embeds it via an iframe. Suitable for scenarios that require a completely independent UI or complex interactions.

```python
sdk.Dashboard.register_view(
    id="MyVisualizer",
    title="Data Visualization", title_en="Data Visualizer",
    iframe_url="/MyVisualizer/view",
    group="group_tools",
)
```

> In iframe mode, a `token` parameter is automatically appended to the URL for authentication.

---

## Sidebar Groups

Modules can specify the sidebar group in which the view is placed. Dashboard includes the following built-in groups:

| Group Identifier | Chinese Name | Position |
|---------|--------|------|
| `group_overview` | Overview | Group 1 |
| `group_events` | Events | Group 2 |
| `group_extensions` | Extensions | Group 3 (Default) |
| `group_system` | System | Group 4 |
| `group_tools` | Tools | Group 5 |

Specifying a built-in group name will append the module view to the end of that group:

```python
group="group_tools"  # Appended to the "Tools" group
```

You can also use a custom group name (not starting with `group_`), and Dashboard will automatically create a new group:

```python
group="my_group",
group_title="My Group",
group_title_en="My Group",
```

---

## Common CSS Class Names

When the module view uses HTML injection mode, you can directly use Dashboard's existing CSS class names to maintain visual consistency:

| Class Name | Purpose |
|------|------|
| `page-title` | Page title, e.g., `<h1 class="page-title">Title</h1>` |
| `card` | Card container |
| `card-header` | Card header bar |
| `card-body` | Card content area |
| `grid-2` | Two-column grid layout |
| `grid-3` | Three-column grid layout |
| `btn` | Basic button |
| `btn-primary` | Primary button (blue) |
| `btn-secondary` | Secondary button |
| `btn-icon` | Icon button |
| `btn-danger` | Danger action button |

Dashboard uses CSS variables to control theme colors, which you can reference directly in your module view:

| CSS Variable | Purpose |
|----------|------|
| `var(--bg-p)` | Primary background color |
| `var(--bg-s)` | Secondary background color |
| `var(--bg-t)` | Tertiary background color (cards, etc.) |
| `var(--tx-p)` | Primary text color |
| `var(--tx-s)` | Secondary text color |
| `var(--tx-t)` | Auxiliary text color |
| `var(--bd)` | Border color |
| `var(--accent)` | Accent color |
| `var(--ok-c)` | Success color |
| `var(--er-c)` | Error color |

These variables switch automatically according to Dashboard's light/dark theme, so modules do not require additional handling.

---

## Authentication and API Calls

When calling your module's own API from the JS in a module view, you need to carry the Dashboard Token for authentication:

```javascript
var token = localStorage.getItem('__ep_tk__');
var resp = await fetch('/YourModule/api/data', {
    headers: { 'Authorization': 'Bearer ' + token }
});
var data = await resp.json();
```

The module's API endpoint can decide on its own whether to verify the Token. If verification is needed, it can be extracted from the request headers:

```python
async def _api_data(self, request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    if not token:
        return {"error": "Unauthorized"}, 401
    return {"data": "hello"}
```

---

## Complete Module Example

Below is a complete weather module example demonstrating how to register a view, provide API data, and clean up resources on unload:

```python
from ErisPulse import sdk
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Event import command


class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("Weather")
        self.config = self._load_config()

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(lazy_load=False, priority=50)

    async def on_load(self, event):
        self._register_routes()
        self._register_dashboard_view()
        self.logger.info("Weather module loaded")

    async def on_unload(self, event):
        self._unregister_routes()
        if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
            self.sdk.Dashboard.unregister_view("Weather")
        self.logger.info("Weather module unloaded")

    def _load_config(self):
        config = self.sdk.config.getConfig("Weather")
        if not config:
            default = {"city": "Beijing", "api_key": ""}
            self.sdk.config.setConfig("Weather", default)
            return default
        return config

    def _register_routes(self):
        r = self.sdk.router
        r.register_http_route("Weather", "/api/current",
                              handler=self._api_current, methods=["GET"])

    def _unregister_routes(self):
        r = self.sdk.router
        try:
            r.unregister_http_route("Weather", "/api/current")
        except Exception:
            pass

    async def _api_current(self, request):
        return {
            "city": self.config.get("city", "Beijing"),
            "temp": 25,
            "humidity": 60,
        }

    def _register_dashboard_view(self):
        try:
            dashboard = self.sdk.Dashboard
            dashboard.register_view(
                id="Weather",
                title="Weather", title_en="Weather",
                icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>',
                html_content='''
                    <h1 class="page-title">Weather Query</h1>
                    <p style="color:var(--tx-s);margin-bottom:16px">View current weather information</p>
                    <div class="grid-2">
                        <div class="card">
                            <div class="card-header">Current Weather</div>
                            <div class="card-body">
                                <div id="weather-info" style="font-size:14px;color:var(--tx-s)">Click refresh to load</div>
                            </div>
                        </div>
                        <div class="card">
                            <div class="card-header">Actions</div>
                            <div class="card-body">
                                <button class="btn btn-primary" onclick="refreshWeather()">Refresh</button>
                            </div>
                        </div>
                    </div>
                ''',
                js_content='''
                    async function loadWeatherView() { await refreshWeather(); }
                    async function refreshWeather() {
                        var el = document.getElementById('weather-info');
                        if (!el) return;
                        el.textContent = 'Loading...';
                        try {
                            var resp = await fetch('/Weather/api/current', {
                                headers: { 'Authorization': 'Bearer ' + localStorage.getItem('__ep_tk__') }
                            });
                            var data = await resp.json();
                            el.innerHTML = '<p>City: ' + (data.city || '--') + '</p>' +
                                           '<p>Temperature: ' + (data.temp || '--') + '°C</p>' +
                                           '<p>Humidity: ' + (data.humidity || '--') + '%</p>';
                        } catch (e) {
                            el.textContent = 'Load failed: ' + e.message;
                        }
                    }
                ''',
                loader="loadWeatherView",
                group="group_tools",
            )
        except Exception as e:
            self.logger.warning(f"Failed to register Dashboard view: {e}")
```

---

## Unregistering a View

When a module is unloaded, it should call `unregister_view()` to clean up registered views:

```python
async def on_unload(self, event):
    if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
        self.sdk.Dashboard.unregister_view("Weather")
```

After unregistration, the Dashboard frontend will remove the sidebar navigation item and page content in real time via WebSocket, with no user refresh required.

---

## Notes

1. **Loading Order** — Dashboard's load priority is `99999` (high priority); your module's priority should be lower than this value (e.g., `50`) to ensure Dashboard is fully loaded first
2. **Defensive Programming** — Wrap view registration in `try/except`, since the Dashboard module may not be installed or loaded
3. **Resource Cleanup** — Call `unregister_view()` in `on_unload` to remove registered views
4. **ID Uniqueness** — The `id` parameter must be unique across the entire Dashboard; using the module name directly is recommended
5. **SVG Icons** — `icon_svg` should be a complete `<svg>` tag, with a recommended size of `viewBox="0 0 24 24"`; use `stroke="currentColor"` to inherit the Dashboard theme color
6. **JS Function Naming** — Function names in `js_content` should be unique (e.g., `loadWeatherView`) to avoid conflicts with other modules
7. **Dynamic Updates** — After a module registers/unregisters a view, the Dashboard frontend updates the sidebar in real time via WebSocket, with no page refresh needed

---



### Cron 定时任务

# ErisPulse-Cron

> [!TIP]
> **When to read this**: Read this when your module needs to trigger logic at a scheduled or delayed time (such as reminders, periodic monitoring, or scheduling with Cron expressions), and you want the tasks to persist after a framework restart. Skip this if you don't need it.

[ErisPulse-Cron](https://github.com/wsu2059q/ErisPulse-Cron) is the **scheduling module** in the ErisPulse ecosystem, providing a unified API for other modules to schedule timed tasks: it supports one-time timers, interval loops, and Cron expressions, with callback parameters and SQLite persistence (tasks are not lost after a restart).

> [!IMPORTANT]
> Cron is **not** a built-in feature of the ErisPulse framework and must be installed separately:
>
> ```bash
> epsdk install Cron
> ```

After installation, access all interfaces through `sdk.Cron`.

---

## Feature Overview

- **Three Scheduling Types**: One-time (`once`), interval loop (`interval`), and Cron expression (`cron`)
- **Callback Data**: Pass `callback_data` when creating a task, and it will be returned unchanged during execution, making it easy to identify the task source
- **Persistence**: Tasks are stored in SQLite (via `sdk.storage`), and are automatically restored after framework restart
- **Missed Trigger Strategy**: Immediate execution, skip, or rescheduling, selectable per task
- **Task Management**: Pause, resume, cancel, manually trigger, and clean up expired tasks
- **Dashboard Integration**: Automatically registers management windows when [ErisPulse-Dashboard](dashboard.md) is installed

## Quick Start

```python
from ErisPulse import sdk

# 1. Register a callback handler
@sdk.Cron.on_trigger
async def handle_trigger(info):
    data = info["callback_data"]
    print(f"Task triggered: {info['task_id']}, Data: {data}")

# 2. Create a scheduled task
task_id = sdk.Cron.once(
    delay=60,
    callback_data={"type": "reminder", "msg": "It's time to drink water"},
)
```

---

## API Overview

### Create Tasks

```python
# One-time: trigger after a delay of 600 seconds
sdk.Cron.once(delay=600, callback_data={"order_id": "123"}, label="Order timeout reminder")

# Interval loop: trigger every 300 seconds, up to 100 times
sdk.Cron.interval(interval_seconds=300, callback_data={"monitor": "server-1"}, max_runs=100)

# Cron expression: trigger daily at 9:30 AM on weekdays
sdk.Cron.cron(expression="30 9 * * 1-5", callback_data={"type": "daily_report"})

# General optional parameters: trigger_at (absolute timestamp), delay (first delay), timezone,
# max_runs (0 = unlimited), label, source (module name of creator), missed_policy (missed trigger policy)
```

Common Cron expressions: `*/5 * * * *` (every 5 minutes), `0 8 * * *` (every day at 8 AM), `30 9 * * 1-5` (every weekday at 9:30 AM), `0 0 1 * *` (every 1st day of the month).

### Callback

```python
@sdk.Cron.on_trigger
async def my_handler(info):
    # info contains task_id / task_type / callback_data / label / source /
    # run_count / max_runs / created_at / last_run / trigger_time
    ...
```

Multiple handlers can be registered and will be called in sequence. An exception in one handler does not affect others.

### Manage Tasks

```python
sdk.Cron.cancel(task_id)                  # Cancel
sdk.Cron.pause(task_id)                   # Pause
sdk.Cron.resume(task_id)                  # Resume (reschedule=True recalculates next trigger time)
await sdk.Cron.trigger_now(task_id)       # Manually trigger immediately (does not affect original schedule)
sdk.Cron.get_task(task_id)                # View a single task
sdk.Cron.list_tasks(source="MyModule")    # List tasks (supports filtering by source/status/task_type)
sdk.Cron.delete_task(task_id)             # Delete task record
sdk.Cron.cleanup()                        # Clean up completed/canceled tasks older than 7 days
```

### Missed Policy (`missed_policy`)

When the framework restarts, for tasks that missed their trigger time:

| Policy | Behavior |
|--------|----------|
| `fire_immediately` | Trigger immediately (default) |
| `skip` | Skip this trigger, wait for the next one |
| `reschedule` | Recalculate the next trigger time from the current time |

## Behavior on Module Unload

Cron's task data is a **persistent asset**: unloading or disabling the module that created the task does not delete the created task. However, the callback handles registered by the module will be cleaned up. Based on the ownership system's [external cleanup hooks](../advanced/ownership.md#Tool_Module_Guide_Handling_Handles_of_Other_Modules), Cron automatically names callbacks it manages on behalf of other modules. When the corresponding module is unloaded or disabled, its callback handles are automatically discarded, ensuring that the module instance can be properly reclaimed.

- After the task creator module is **reloaded**, re-registering `on_trigger` resumes receiving triggers.
- Tasks that are no longer needed can be cleaned up using `sdk.Cron.cancel(task_id)` / `delete_task(task_id)`.



### Takumi 图片渲染

# ErisPulse-Takumi

> [!TIP]
> **When to read this**: Read this when you need to render HTML / node trees / Jinja templates into images for sending to chat platforms (e.g., statistics cards, leaderboards,图文长文). Skip if not needed.

[ErisPulse-Takumi](https://pypi.org/project/ErisPulse-Takumi/) is a **third-party image rendering module** maintained by ccd2s, based on [takumi-py](https://github.com/BalconyJH/takumi-py), allowing Bots to render HTML, node trees, Jinja templates, SVG, and animations into images. The module **includes built-in Chinese and English fonts** (Noto Sans SC / Roboto / Source Code Pro), requiring no additional configuration.

> [!IMPORTANT]
> Takumi is **not** a built-in feature of the ErisPulse framework and must be installed separately:
>
> ```bash
> epsdk install Takumi
> ```

Applicable scenarios:

- Rendering data/statistics into card images
- Rendering Markdown / long text into well-formatted images to avoid platform style differences
- Generating SVG / animations for dynamic visual effects
- Mixed Chinese and English text images (built-in fonts work out-of-the-box)

## Installation and Activation

```bash
epsdk install Takumi
```

After installation, the module is automatically loaded. Confirm activation in the configuration:

```toml
[Takumi]
enabled = true
```

## Quick Start

After the module is automatically loaded, it can be obtained through the module manager or using the `sdk` shortcut:

```python
from ErisPulse import sdk

takumi = sdk.module.get("Takumi")
# Equivalent syntax: takumi = sdk.Takumi
```

### Render HTML

```python
png = takumi.render_html(
    """
    <div class="card">
      <h1>Hello, ErisPulse</h1>
      <p>Rendered by Takumi</p>
    </div>
    """,
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
      font-family: "Noto Sans SC";
    }
    """],
    width=800,
    height=None,   # Auto height based on content
    lang="en",
)
```

### Render Node Tree

```python
png = takumi.render_node(
    {
        "type": "text",
        "text": "Both Chinese and English can be rendered directly",
        "style": {"fontSize": 48, "color": "#111827"},
    },
    width=800,
    height=None,
    lang="en",
)
```

`png` is a `bytes` object, which can be sent using `event.reply(png, method="Image")` (see [Sending Rendered Results](#sending-rendered-results)).

---

## Rendering API

`sdk.Takumi` proxies all capabilities of the underlying `takumi_py.Renderer`: all rendering, measurement, SVG, animation, and template methods are directly callable on `sdk.Takumi`. For these methods, the module automatically injects the built-in font fallback stack (`takumi.families`) at the time of invocation, eliminating the need to manually pass `font_families`; however, explicit input is respected if provided.

### Method Overview

| Category | Method | Return | Description |
|------|------|------|------|
| Static Rendering | `render_html(html, ...)` | `bytes` | Render HTML string |
| | `render_node(node, ...)` | `bytes` | Render node tree (dict) |
| | `render_template(name, ctx, ...)` | `bytes` | Render Jinja template |
| | `render_compiled(node, ...)` | `bytes` | Render pre-compiled node |
| SVG Output | `render_svg_html(html, ...)` | `str` | Output SVG (HTML input) |
| | `render_svg_node(node, ...)` | `str` | Output SVG (node tree input) |
| | `render_svg_template(name, ctx, ...)` | `str` | Output SVG (template input) |
| | `render_svg_compiled(node, ...)` | `str` | Output SVG (pre-compiled input) |
| Animation | `render_animation(scenes, ...)` | `bytes` | Encode multi-frame animation |
| | `render_sequence_at_time(scenes, time_ms, ...)` | `bytes` | Extract frame at a specific time from sequence |
| Measurement | `measure_node(node, ...)` | `dict` | Measure node tree layout |
| | `measure_html(html, ...)` | `dict` | Measure HTML layout |
| | `measure_compiled(node, ...)` | `dict` | Measure pre-compiled node |
| Compilation | `compile_node(node)` | `CompiledNode` | Compile node tree |
| | `compile_html(html, ...)` | `CompiledNode` | Compile HTML |
| Font | `register_font(font)` | `list[str]` | Register custom font, return family list |
| | `register_fonts(fonts)` | `list[str]` | Batch register fonts |

> `CompiledNode` exposes a `resource_urls()` method, allowing pre-discovery of HTTP(S) image references, facilitating resource preparation in advance.

### Common Parameters

The following parameters apply to static rendering and SVG methods (animation methods have additional parameters such as `fps`, see corresponding examples):

| Parameter | Type | Default | Description |
|------|------|--------|------|
| `stylesheets` | `list[str]` | `None` | List of document-level CSS strings; inline `style` is still parsed with HTML |
| `width` | `int \| None` | `1200` | Viewport width (in pixels); `None` infers width from layout |
| `height` | `int \| None` | `630` | Canvas height (in pixels); `None` auto-sizes content (see [Viewport and Output Format](#viewport-and-output-format)) |
| `lang` | `str \| None` | `None` | BCP-47 language tag (e.g., `zh-CN`), affects text shaping and line breaking |
| `font_families` | `list[str]` | Auto-injected | Font fallback stack; convenience methods auto-inject built-in fonts |
| `format` | `str` | `"png"` | Output format (see [Viewport and Output Format](#viewport-and-output-format)) |
| `device_pixel_ratio` | `float` | `1.0` | Device pixel ratio, controls output resolution |
| `time_ms` | `int` | `0` | Animation sampling time (in milliseconds) |
| `dithering` | `str` | `"none"` | Dithering algorithm: `none` / `ordered-bayer` / `floyd-steinberg` |
| `quality` | `int \| None` | `None` | Lossy encoding quality |
| `lossless` | `bool \| None` | `None` | Whether to use lossless encoding |
| `images` | `list` | `None` | Image resources for this render (`ImageResource` or `(src, bytes)` tuple) |
| `keyframes` | `Mapping` | `None` | Structured keyframes, no need to write `@keyframes` |
| `options` | `RenderOptions` | — | Aggregate parameters via `RenderOptions(...)`, fields match the above table |

Full field definitions are available in `takumi_py.RenderOptions`.

### Node Tree Example

```python
png = takumi.render_node(
    {
        "type": "container",
        "style": {"padding": "32px", "backgroundColor": "#111827"},
        "children": [
            {"type": "text", "text": "Title", "style": {"fontSize": 32, "color": "white"}},
            {"type": "text", "text": "Body", "style": {"fontSize": 18, "color": "#9ca3af"}},
        ],
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

### Jinja Template Example

```python
png = takumi.render_template(
    "card.html.jinja",
    {"title": "Takumi", "subtitle": "Jinja to image"},
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
    }
    """],
    width=800,
    height=None,
    lang="zh-CN",
)
```

> Custom Jinja filters can be injected via `filters={...}`, or a full `jinja2.Environment` can be passed via `environment=...`. Template directory and environment configuration are detailed in [takumi-py template documentation](https://github.com/BalconyJH/takumi-py/blob/main/docs/guides/templates.md).

### SVG Output Example

```python
svg = takumi.render_svg_html(
    '<div class="card">Hello</div>',
    stylesheets=[".card { width: 800px; color: black; }"],
    width=800,
    height=None,
)
```

### Animation Example

```python
from takumi_py import AnimationScene

webp = takumi.render_animation(
    [
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "black"}},
            duration_ms=100,
        ),
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "white"}},
            duration_ms=100,
        ),
    ],
    width=64,
    height=64,
    fps=20,
    format="webp",
)
```

> Each frame is constructed using `AnimationScene(node, duration_ms=...)`, where `duration_ms` must be a positive number.

## Viewport and Output Format

### Output Format

| Scenario | `format` value |
|----------|----------------|
| Static image | `png` (default) / `jpeg` / `jpg` / `webp` / `ico` / `raw` |
| Animation | `webp` (default) / `apng` / `gif` |

`format="raw"` returns a row-major RGBA byte stream, for custom pixel-level processing.

### About width and height

The roles of `width` and `height` are asymmetrical:

- `width` is the **viewport width**, text and layout wrap and reflow according to it. **Should be fixed** to a specific value (e.g. `800`), otherwise the canvas will stretch to the natural width of the content, text will not wrap, and the size will be out of control.
- `height` is the **canvas height**, which grows with the content. The default value of `height` is `630`; when `height=None` is passed, Takumi will **automatically expand the canvas height** based on the content (auto viewport).

> [!TIP]
> **Recommended combination: fixed `width` + `height=None`.** Only when a fixed canvas size or clipping effect is needed, should a specific `height` be passed.

> [!NOTE]
> Either `width` or `height` can technically be passed as `None` to let it be inferred by the layout (e.g. when node itself has already declared its size); when both are provided, the output size is determined.

## Fonts

### Built-in Fonts

| Font | Family | Category |
|------|--------|----------|
| Noto Sans SC | `Noto Sans SC` | sans-serif |
| Roboto | `Roboto` | sans-serif |
| Roboto Italic | `Roboto` | sans-serif (italic) |
| Source Code Pro | `Source Code Pro` | monospace |
| Source Code Pro Italic | `Source Code Pro` | monospace (italic) |

Module attributes:

| Attribute | Description |
|-----------|-------------|
| `takumi.fonts` | List of built-in font file names |
| `takumi.families` | List of registered font families |

### Automatic Injection

All rendering, measurement, SVG, animation, and template methods on `sdk.Takumi` automatically inject `takumi.families` as the font fallback stack. If you directly call `takumi.renderer` (native instance) or create an independent instance via `create_renderer()`, you must manually pass `font_families=takumi.families`.

### Custom Fonts

```python
from takumi_py import FontResource

families = takumi.renderer.register_font(
    FontResource(
        font_bytes,
        name="MyFont",
        weight=400,
        style="normal",
        generic_family="sans-serif",
    )
)
```

`register_font` returns a list of registered family names, which can be passed as `font_families` in subsequent rendering.

## Renderer Instances

### Native Renderer

`takumi.renderer` is the raw `takumi_py.Renderer` instance. When called directly, `font_families` must be passed manually:

```python
png = takumi.renderer.render_html(
    "<div>Hello</div>",
    font_families=takumi.families,
    lang="zh-CN",
)
```

### Standalone Renderer

For scenarios requiring isolated font/image/resource caching (long-lifecycle processes, multi-tenant scenarios), you can create a standalone `Renderer`, which automatically registers built-in fonts:

```python
renderer = takumi.create_renderer(cache_max_bytes=64 * 1024 * 1024)

png = renderer.render_html(
    "<div>Standalone Renderer</div>",
    font_families=takumi.families,
    width=800,
    height=None,
    lang="zh-CN",
)
```

`create_renderer()` accepts constructor parameters from `takumi_py.Renderer`:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `load_default_fonts` | `bool` | `False` | Whether to load fonts bundled with takumi-py (built-in fonts are always loaded) |
| `fonts` | `list[FontResource]` | `None` | Additional custom fonts to register |
| `cache_max_bytes` | `int \| None` | `None` | Maximum resource cache size (in bytes); `0` disables caching |
| `persistent_images` | `list` | `None` | Persistent image resources |

> Standalone instances bypass the module proxy, so if you want to retain a unified built-in font fallback stack, you must explicitly pass `font_families=takumi.families`. If `font_families` is explicitly passed, the module respects the caller's setting and does not inject the default fallback stack; `RenderOptions(font_families=...)` is also valid.

## Sending Rendered Results

The rendered image is in `bytes` format and can be sent directly via event reply:

```python
from ErisPulse import sdk

takumi = sdk.Takumi
png = takumi.render_html("<div>hello</div>", lang="en")

# Method 1: Reply using Image method
await event.reply(png, method="Image")

# Method 2: Reply using OneBot12 message segment
from ErisPulse.Core.Event import MessageBuilder
await event.reply_ob12(
    MessageBuilder().image(png).build()
)
```

> The adapter handles the image encapsulation for different platforms. See [MessageBuilder Detailed Explanation](../advanced/message-builder.md) and [Send Method Specification](../standards/send-method-spec.md) for more information.

---

## Configuration

```toml
[Takumi]
enabled = true
```

---



====
平台概览
====


### 平台特性与 SendDSL 通用语法

# ErisPulse Platform Features Documentation

> Base Protocol: [OneBot12](https://12.onebot.dev/)  
> This document is a **platform-specific feature guide**, including:
> - Examples of chainable `Send` method calls supported by each adapter
> - Platform-specific event/message format descriptions

General usage methods can be found at:
- [Basic Concepts](../getting-started/basic-concepts.md)
- [Event Conversion Standard](../standards/event-conversion.md)
- [API Response Specification](../standards/api-response.md)

---

## Platform-Specific Features

This section is maintained by each adapter developer to explain differences and extended features compared to the OneBot12 standard. Please refer to the detailed documentation for each platform below:

- [Maintain Notes](maintain-notes.md)

- [Yunhu Platform Features](yunhu.md)
- [Yunhu User Platform Features](yunhu_user.md)
- [Oopz Platform Features](oopz.md)
- [Telegram Platform Features](telegram.md)
- [OneBot11 Platform Features](onebot11.md)
- [OneBot12 Platform Features](onebot12.md)
- [SnowLuma Platform Features](snowluma.md)
- [Email Platform Features](email.md)
- [Kook (Let's Play Together) Platform Features](kook.md)
- [Matrix Platform Features](matrix.md)
- [WeCom (Enterprise WeChat) Platform Features](wecom.md)
- [Bilibili Platform Features](bilibili.md)
- [Minecraft Platform Features](minecraft.md)
- [QQ Official Bot Platform Features](qqbot.md)
- [Ideaura Coffee Shop](ideaura.md)
- [Discord](discord.md)
- [Webhook Protocol Bridge](webhook.md)
- [WeChat Official Account](wechatmp.md)
- [WeChat ClawBot](wechatclaw.md)
- [Sandbox Sandbox](sandbox.md)
- [Terminal Terminal](terminal.md)

---

## General Interfaces

### Send Chainable Calls

All adapters support the following standard calling methods:

> **Note:** `{AdapterName}` in the documentation must be replaced with the actual adapter name (such as `yunhu`, `telegram`, `onebot11`, `email`, etc.).

1. Specify type and ID: `To(type, id).Func()`
   ```python
   # Get adapter instance
   my_adapter = adapter.get("{AdapterName}")
   
   # Send message
   await my_adapter.Send.To("user", "U1001").Text("Hello")
   
   # Example:
   yunhu = adapter.get("yunhu")
   await yunhu.Send.To("user", "U1001").Text("Hello")
   ```
2. Specify only ID: `To(id).Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.To("U1001").Text("Hello")
   
   # Example:
   telegram = adapter.get("telegram")
   await telegram.Send.To("U1001").Text("Hello")
   ```
3. Specify sending account: `Using(account_id)`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Using("bot1").To("U1001").Text("Hello")
   
   # Example:
   onebot11 = adapter.get("onebot11")
   await onebot11.Send.Using("bot1").To("U1001").Text("Hello")
   ```
4. Direct call: `Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Text("Broadcast message")
   
   # Example:
   email = adapter.get("email")
   await email.Send.Text("Broadcast message")
   ```

#### Asynchronous Sending and Result Handling

The methods of the Send DSL return an `asyncio.Task` object, which means you can choose whether to wait for the result immediately:

```python
# Get adapter instance
my_adapter = adapter.get("{AdapterName}")

# Do not wait for the result, the message is sent in the background
task = my_adapter.Send.To("user", "123").Text("Hello")

# If you need to get the sending result, you can wait later
result = await task
```

#### Send Rule Decorators

In actual development, it is often necessary to: execute subsequent logic only after successful sending, automatically retry on failure, cancel on timeout, monitor sending progress, etc. The Send DSL has a built-in set of send rule decorators, which can be attached via chainable methods:

| Method | Description |
|--------|-------------|
| `.Hook(callback)` | Callback executed after successful sending (can be called multiple times) |
| `.Retry(times=1)` | Automatic retry N times on failure (total of N+1 times including the first attempt) |
| `.Timeout(seconds)` | Single sending timeout, timeout cancels (can be stacked with Retry) |
| `.Defer(seconds)` | Delay sending (in-process timing, not persisted) |
| `.OnProgress(callback)` | Progress callback at each stage, passing SendContext |
| `.OnError(callback)` | Error callback when final failure occurs (triggers only once) |

```python
yunhu = adapter.get("yunhu")

# Only deduct points after successful sending
await (yunhu.Send.To("user", "123")
       .Hook(lambda r: deduct_points("123"))
       .Text("Consumption successful"))

# Retry on failure + timeout cancellation + progress monitoring
def on_progress(ctx):
    print(f"Stage: {ctx.stage}, Attempt: {ctx.attempt + 1}/{ctx.max_attempts}")

task = (yunhu.Send.To("user", "123")
        .Retry(3)              # Retry up to 3 times
        .Timeout(10)           # Each timeout is 10 seconds
        .OnProgress(on_progress)
        .OnError(lambda ctx: notify_admin(ctx.error))
        .Text("Important notification"))
```

Rule methods return `self`, so they must be called before sending methods (such as Text/Image). `SendContext` contains fields like `stage` (pending/sending/retrying/success/failed/timeout), `attempt`, `elapsed`, `error`, `result`, which are convenient for monitoring.

#### Batch Build Mode (Build)

Multiple sending methods are built within a single chain, and finally executed together. Suitable for scenarios where multiple messages are sent at once:

```python
yunhu = adapter.get("yunhu")

# Build multiple messages and send them together
results = await (yunhu.Send.To("user", "123")
                .Build()                     # Enter build mode
                .Text("Notification 1")
                .Image("pic.jpg")
                .Text("Notification 2")
                .send_all())                 # Execute together
# results = [Text result, Image result, Text result]
```

`.send_all()` executes by default **in parallel** (concurrent sending, high efficiency). If it is necessary to ensure the order of message arrival, call `.Sequential()` to execute serially:

```python
# Sequential execution (ensures order) + retry on failure
await (yunhu.Send.To("group", "456")
       .Build()
       .Sequential()                # Send in order
       .Retry(2)                     # Each failed item retries individually
       .Text("First message").Text("Second message")
       .send_all())
```

Batch execution adopts a **fail-continue** strategy: if one message fails, it does not interrupt others, and failed items are automatically retried. Batches also support batch-level `Hook` (triggered after all succeed), `OnError` (triggered if there are failures), and `OnProgress` (progress callback).

> For more detailed rule and batch build instructions, please refer to [SendDSL Details](../developer-guide/adapters/send-dsl.md).

### Event Listening

There are three ways to listen to events:

1. Native Platform Event Listening:
   ```python
   from ErisPulse.Core import adapter, logger
   
   @adapter.on("event_type", raw=True, platform="{AdapterName}")
   async def handler(data):
       logger.info(f"Received native {AdapterName} event: {data}")
   ```

2. OneBot12 Standard Event Listening:
   ```python
   from ErisPulse.Core import adapter, logger

   # Listen to OneBot12 standard events
   @adapter.on("event_type")
   async def handler(data):
       logger.info(f"Received standard event: {data}")

   # Listen to specific platform standard events
   @adapter.on("event_type", platform="{AdapterName}")
   async def handler(data):
       logger.info(f"Received {AdapterName} standard event: {data}")
   ```

3. Event Module Listening:
    Events provided by the `Event` module are based on the `adapter.on()` function, so the event format provided by the `Event` module is a OneBot12 standard event

    ```python
    from ErisPulse.Core.Event import message, notice, request, command

    message.on_message()(message_handler)
    notice.on_notice()(notice_handler)
    request.on_request()(request_handler)
    command("hello", help="Send greeting message", usage="hello")(command_handler)

    async def message_handler(event):
        logger.info(f"Received message: {event}")
    async def notice_handler(event):
        logger.info(f"Received notice: {event}")
    async def request_handler(event):
        logger.info(f"Received request: {event}")
    async def command_handler(event):
        logger.info(f"Received command: {event}")
    ```

The most recommended approach is to use the `Event` module for event handling, because the `Event` module provides rich event types and various event handling methods.

---

## Standard Formats

For easy reference, here are simple event formats. For detailed information, please refer to the links above.

> **Note:** The following formats are basic OneBot12 standard formats. Each adapter may have extended fields based on this. Please refer to the specific feature descriptions of each adapter.

### Standard Event Format

The event conversion format that all adapters must implement:
```json
{
  "id": "event_123",
  "time": 1752241220,
  "type": "message",
  "detail_type": "group",
  "platform": "example_platform",
  "self": {"platform": "example_platform", "user_id": "bot_123"},
  "message_id": "msg_abc",
  "message": [
    {"type": "text", "data": {"text": "你好"}}
  ],
  "alt_message": "你好",
  "user_id": "user_456",
  "user_nickname": "ExampleUser",
  "group_id": "group_789"
}
```

### Standard Response Format

#### Message Sending Success
```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "1234",
    "time": 1632847927.599013
  },
  "message_id": "1234",
  "message": "",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

#### Message Sending Failure
```json
{
  "status": "failed",
  "retcode": 10003,
  "data": null,
  "message_id": "",
  "message": "Missing required parameters",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

---

## References

ErisPulse Project:
- [Main Repository](https://github.com/ErisPulse/ErisPulse/)
- [Yunhu Adapter Repository](https://github.com/ErisPulse/ErisPulse-YunhuAdapter)
- [Telegram Adapter Repository](https://github.com/ErisPulse/ErisPulse-TelegramAdapter)
- [OneBot Adapter Repository](https://github.com/ErisPulse/ErisPulse-OneBotAdapter)

Related Official Documentation:
- [OneBot V11 Protocol Documentation](https://github.com/botuniverse/onebot-11)
- [Telegram Bot API Official Documentation](https://core.telegram.org/bots/api)
- [Yunhu Official Documentation](https://www.yhchat.com/document/1-3)

## Contributing

We welcome more developers to contribute and maintain adapter documentation! Please follow these steps to submit contributions:
1. Fork the [ErisPulse](https://github.com/ErisPulse/ErisPulse) repository.
2. Create a Markdown file in the `docs/platform-features/` directory, naming it in the format `<Platform Name>.md`.
3. Add a link to your contributed adapter and relevant official documentation in this `README.md` file.
4. Submit a Pull Request.

Thank you for your support!

