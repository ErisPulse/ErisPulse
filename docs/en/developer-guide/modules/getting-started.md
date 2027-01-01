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

## Next Steps

### Continue Learning Path

- [Module Core Concepts](core-concepts.md) - Deep dive into module architecture
- [Event Wrapper Class Details](event-wrapper.md) - Learn about Event objects

### After Completion

- [Module Best Practices](best-practices.md) - Develop high-quality modules