# Core Concepts of Adapters

> [!TIP]
> **When to read this**: Mandatory for adapter development path (full explanation of core mechanisms like BaseAdapter, SendDSL, and lifecycle). If you only want to get started, first read [Getting Started with Adapter Development](getting-started.md), and return here to look up "why" questions later.

This document explains the adapter's runtime mechanism: how `AdapterManager` registers and distributes events, what `BaseAdapter` does for you during initialization, how to declare configurations and multiple accounts—when you encounter "why should I write this way" questions while writing adapters, refer to this.

## Adapter Architecture

### Component Relationships

```
Forward Conversion (Receive Direction)                           Reverse Conversion (Send Direction)
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ Platform Native Event     │                        │ Module Message Build     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │  Adapter (MyAdapter) │   │                  │
│  Converter       │   │ ┌──────────────┐ │   │ Send.Raw_ob12()  │
│  (Event Converter)    │──→│ │              │ │   │ (Reverse Conversion Entry)   │
│                  │   │ │              │ │   │                  │
└──────────────────┘   │ └──────────────┘ │   └────────┬─────────┘
                       └──────────────────┘            │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ Platform API Call    │
                       │ OneBot12 Standard Event │    └────────┬─────────┘
                       └────────┬─────────┘             │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ Standard Response Format     │
                       │ Event System         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │ Module (Event Handling)  │
                       └──────────────────┘
```

**Core Symmetry**:
- **Forward Conversion** (Converter): Platform native event → OneBot12 standard event, original data preserved in `{platform}_raw`
- **Reverse Conversion** (Raw_ob12): OneBot12 message segment → Platform API call, returns standard response format

## AdapterManager - Adapter Manager

`AdapterManager` is the core component of the ErisPulse adapter system, responsible for managing all platform adapters' registration, startup, shutdown, and event distribution.

### Core Functions

- **Adapter Registration**: Register and manage multiple platform adapters
- **Lifecycle Management**: Control adapter startup and shutdown
- **Event Distribution**: Distribute OneBot12 standard events and platform native events
- **Configuration Management**: Manage adapter enable/disable status
- **Middleware Support**: Support OneBot12 event middleware

### Basic Usage

```python
from ErisPulse import sdk

# Register adapter (usually done automatically by Loader)
sdk.adapter.register("myplatform", MyPlatformAdapter)

# Start all adapters
await sdk.adapter.startup()

# Start specified adapter
await sdk.adapter.startup(["myplatform"])
# Start all adapters
await sdk.adapter.startup()

# Get adapter instance
my_adapter = sdk.adapter.get("myplatform")
# Or access via attribute
my_adapter = sdk.adapter.myplatform

# Close all adapters
await sdk.adapter.shutdown()
```

### Startup and Shutdown

#### Start Adapter

```python
# Start all registered adapters
await sdk.adapter.startup()

# Start specified platform
await sdk.adapter.startup(["platform1", "platform2"])
```

**Startup Process:**

1. Submit `adapter.start` lifecycle event
2. Submit `adapter.status.change` event (starting)
3. Parallel start each adapter
4. If startup fails, automatically retry (exponential backoff strategy)
5. After successful startup, submit `adapter.status.change` event (started)

**Retry Mechanism:**

- First 4 retries: 60 seconds, 10 minutes, 30 minutes, 60 minutes
- 5th and later: Fixed interval of 3 hours

#### Shutdown Adapter

```python
# Close all adapters
await sdk.adapter.shutdown()
```

**Shutdown Process:**

1. Submit `adapter.stop` lifecycle event
2. Call all adapters' `shutdown()` method
3. Close router server
4. Clear event handlers
5. Submit `adapter.stopped` lifecycle event

### Configuration Management

#### Check Platform Status

```python
# Check if platform is registered
exists = sdk.adapter.exists("myplatform")

# Check if platform is enabled
enabled = sdk.adapter.is_enabled("myplatform")

# Use in operator
if "myplatform" in sdk.adapter:
    print("Platform exists and is enabled")
```

#### List Platforms

```python
# List all registered platforms
platforms = sdk.adapter.list_registered()

# List all platforms and their status
status_dict = sdk.adapter.list_items()
# Returns: {"platform1": true, "platform2": false, ...}

# Get list of enabled platforms
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### Event Listening

#### OneBot12 Standard Events

```python
from ErisPulse import sdk

# Listen to standard message events from all platforms
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"Received OneBot12 message: {data}")

# Listen to standard message events from specific platform
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"Received myplatform message: {data}")

# Listen to all events
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"Received event: {data.get('type')}")
```

#### Platform Native Events

```python
# Listen to specific platform's native events
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"Received native event: {data}")

# Listen to native events from all platforms (wildcard)
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"Received native event: {data}")
```

#### Event Distribution Mechanism

When calling `adapter.emit(event_data)`:

1. **Middleware Processing**: First execute all OneBot12 middlewares
2. **Standard Event Distribution**: Distribute to matching OneBot12 event handlers
3. **Native Event Distribution**: If original data exists, distribute to native event handlers

**Matching Rules:**

- Exact match: `@sdk.adapter.on("message")` only matches `message` events
- Wildcard: `@sdk.adapter.on("*")` matches all events
- Platform filter: `platform="myplatform"` only distributes events from the specified platform

### Middleware

#### Add Middleware

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """Logging middleware"""
    print(f"Processing event: {data.get('type')}")
    return data  # Must return data

@sdk.adapter.middleware
async def filter_middleware(data):
    """Event filtering middleware"""
    # Filter out unwanted events
    if data.get("type") == "notice":
        return None  # Returning None means the middleware chain will ignore this return value, preserving the original data for further processing
    return data  # Must return data to continue passing
```

#### Middleware Return Contract

| Return Value | Behavior |
|--------|------|
| `dict` | Rewrite event payload (subsequent handlers receive the rewritten event) |
| `None` | Allow, payload unchanged (outputs WARNING prompt—recommended to explicitly `return data`) |
| `False` | **Reject**: Event is discarded, not entered into any handler, no outbound side effects |

Rejection is suitable for scenarios like firewalls, rate limiting, blacklists, etc., where events are discarded at the event level (previously only achievable using high-priority event handlers). When rejection occurs, the framework outputs TRACE log and triggers the `adapter.event.blocked` lifecycle hook (carrying `middleware` middleware name, complete `event`, `platform` / `event_type` / `detail_type`), facilitating troubleshooting for "why the event was not responded to":

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """Rate limiting middleware"""
    if _is_rate_limited(data):
        return False  # Reject: Event is discarded
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"Event blocked by {data['middleware']}: {data['event_type']}")
```

#### Middleware Execution Order

Middlewares are executed in the order of registration, with later registered middlewares executed first.

> **Note**: If a middleware returns `None` (for example, forgetting to `return data`), the framework will ignore the return value, preserve the original data, and continue processing, while outputting a warning-level log. This ensures that a single middleware failure does not interrupt the entire event chain.

```python
# Registration order
sdk.adapter.middleware(middleware1)  # Last executed
sdk.adapter.middleware(middleware2)  # Middle executed
sdk.adapter.middleware(middleware3)  # First executed

# Execution order: middleware3 -> middleware2 -> middleware1
```

### Get Adapter Instance

#### get() Method

```python
adapter = sdk.adapter.get("myplatform")
if adapter:
    await adapter.Send.To("user", "123").Text("Hello")
```

#### Attribute Access

```python
# Access via attribute name (case-insensitive)
adapter = sdk.adapter.myplatform
await adapter.Send.To("user", "123").Text("Hello")
```

## BaseAdapter - Base Class

### Basic Structure

```python
from dataclasses import dataclass, field
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BotAccountConfig

@dataclass
class MyConfig(BaseConfig):
    """Adapter configuration (declared, framework automatically manages)"""
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig  # Declare configuration class
    
    # No need to override __init__, framework handles automatically:
    # - self.sdk, self.logger
    # - self.cfg (type-safe configuration instance, real-time reading)
    # - self.Send, self.Request
    
    async def start(self):
        """Start adapter (must implement)"""
        cfg = self.cfg  # Automatically loaded type-safe configuration
        pass
    
    async def shutdown(self):
        """Shutdown adapter (must implement)"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """Call platform API (must implement)"""
        pass
```

### Configuration Management

The framework provides declarative configuration management. By defining the configuration structure using dataclass, the framework automatically handles loading, validation, and template generation.

#### Single Account Configuration

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class TelegramConfig(BaseConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "telegram.token", "default": "Bot Token"},
        "required": True,
        "secret": True,
        "ui": {"widget": "password", "group": "basic", "order": 1},
    })
    proxy: str = field(default="", metadata={
        "description": {"i18n": "telegram.proxy", "default": "Proxy address"},
        "ui": {"widget": "text", "group": "advanced", "order": 10},
    })

class TelegramAdapter(BaseAdapter):
    ConfigClass = TelegramConfig
    
    async def start(self):
        cfg = self.cfg  # Type-safe, real-time reading
        if not cfg.token:
            raise ValueError("Token not configured")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### Multi-Account Configuration

The `BotAccountConfig` base class provides `enabled` and `name` fields. Most adapters can automatically obtain `bot_id` from the platform protocol or login response, injecting it into the account configuration during event conversion.

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# Most adapters: bot_id is obtained at runtime, no need to configure
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# If bot_id cannot be obtained during login, let the user fill it in the configuration
@dataclass
class YunhuBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={
        "description": {"i18n": "yunhu.bot_id", "default": "Bot ID"},
        "required": True,
    })
    token: str = field(default="", metadata={
        "description": {"i18n": "yunhu.token", "default": "Token"},
        "required": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            user_id = await self._login(name, account)
            await self.emit_meta("connect", user_id)
```

#### metadata Convention

Field metadata serves both TOML comment generation and WebUI form rendering:

```python
metadata = {
    "description": str | dict,  # Field description (supports i18n)
    "required": bool,         # Whether required (validation + WebUI required marker)
    "secret": bool,           # Whether sensitive (WebUI displays as ***, logs are masked)
    "example": bool,          # Not persisted flag: not written to config.toml (default value/template excluded),
                              # Only rendered into config.full.example; schema with "example": true marked,
                              # CLI configuration wizard defaults skip; after user manually sets, normally persists
    "min": number, "max": number,  # Numerical range validation
    "ui": {                   # WebUI control configuration (old name "webui" still compatible)
        "widget": str,        # Control type: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # Group: "basic" | "advanced" | "connection" etc.
        "order": int,         # Sorting weight (smaller values appear earlier)
        "options": list,      # Options for select control [{label, value}], label supports i18n
        "placeholder": str | dict,  # Input placeholder (supports i18n)
    },
    "extra": dict,            # Extra extension field (passed through to schema)
}
```

All user-visible text fields support i18n, uniformly using the `{"i18n": "key", "default": "text"}` format; pure strings are passed through as-is (backward compatibility). Supported i18n fields:

| Field | Location | Description |
|------|------|------|
| `description` | field metadata | Field description |
| `options[].label` | `ui.options` | Select control option label |
| `placeholder` | `ui.placeholder` | Input placeholder |
| `group_labels` | `_schema_meta` | Group display name (Dashboard section title) |

When using i18n, you need to register the translation keys in the i18n system in advance (see [i18n documentation](../../advanced/i18n.md#configuration-field-multilingual) for details).

**description / placeholder / options label** example:

```python
token: str = field(
    default="",
    metadata={
        "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
        "ui": {
            "widget": "text",
            "placeholder": {"i18n": "my_adapter.token.ph", "default": "Enter Token"},
        },
    },
)
mode: str = field(
    default="a",
    metadata={
        "description": {"i18n": "my_adapter.mode", "default": "Mode"},
        "ui": {
            "widget": "select",
            "options": [
                {"label": {"i18n": "my_adapter.mode.a", "default": "Option A"}, "value": "a"},
                {"label": "Pure string label", "value": "b"},  # Pure string passed through as-is
            ],
        },
    },
)
```

**group_labels** example (declare after configuration class definition):

```python
MyConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "my_adapter.group.basic", "default": "Basic Settings"},
        "advanced": {"i18n": "my_adapter.group.advanced", "default": "Advanced Settings"},
    }
}
```

The framework's `resolve_config_schema()` automatically resolves all the above fields' i18n keys based on the current language; `get_config_schema()` passes through the i18n dictionary as-is, allowing the frontend to parse it.

#### docstring automatically generates field descriptions (v2.8.0+)

Fields without `description` declared in metadata will have their descriptions automatically extracted from the configuration class docstring as a fallback, supporting two common styles (can be mixed):

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter Configuration

    :ivar endpoint: Platform API address        # reST style
    :ivar timeout: Request timeout in seconds
    """

    endpoint: str = "https://api.example.com"   # No metadata description → Use docstring comment/description
    timeout: int = 30

    # Google style is also supported (Attributes: section):
    # Attributes:
    #     endpoint: Platform API address
```

Priority: **metadata description > docstring field description > empty**. i18n dictionary form of description is unaffected (always prioritized).

#### Nested configuration (v2.8.0+)

When the field type is a nested dataclass, the framework recursively processes it: schema uses `"type": "table"` + `fields` subtree (WebUI renders as collapsible nested groups), TOML template renders as `[sub-table]` section, default values / filling / validation / i18n resolution all apply recursively.

```python
@dataclass
class RetryConfig(BaseConfig):
    """Retry Policy

    :ivar max_retries: Maximum retry attempts
    """
    max_retries: int = 3
    backoff: float = 0.5

@dataclass
class MyConfig(BaseConfig):
    """MyAdapter Configuration"""
    endpoint: str = "https://api.example.com"
    retry: RetryConfig = field(default_factory=RetryConfig)   # Nested config section
```

Generated TOML template:

```toml
endpoint = "https://api.example.com"

[retry]
# Maximum retry attempts
max_retries = 3
backoff = 0.5
```

> For nested types, it is recommended to use direct type annotations; string annotations (e.g., for delayed evaluation scenarios) must ensure the type is globally resolvable from the configuration class's module, `__qualname__` outer class namespace, or class attributes.

#### Non-persisted example field (v2.8.0+)

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

Fields with `example: True`:

- Not written to config.toml (adapter/module configuration template and default values are excluded, runtime uses code default values)
- Only rendered into project's `config.full.example` (for user reference, manually copy to config.toml as needed)
- Schema marked with `"example": true` (panel can decide display strategy), CLI configuration wizard defaults skip
- After user manually sets this key, it is normally persisted and hot-updated (user's explicit intent takes precedence)

Suitable for "complex but rarely touched" advanced configuration items, keeping the user's config.toml minimal.

> ⚠️ `_schema_meta` is class-level metadata (not a configuration field). If declared inside the dataclass class body, it must be annotated with `ClassVar` (`_schema_meta: ClassVar[dict] = {...}`), otherwise it will be treated as a regular field by dataclass. The framework defensively excludes fields with underscore prefix from any schema/template/default value/validation output, but it is still recommended to declare it properly.

### Declarative Translation Keys (v2.7.0+)

Adapters can declare translation keys in a centralized manner, similar to declaring `ConfigClass`, by using the nested class `I18nClass`. The framework automatically registers all declared translation keys during the `__init__` phase (before configuration template generation), ensuring that i18n keys referenced in configuration descriptions are available when generating the template.

```python
from ErisPulse.Core.Bases import BaseAdapter, BaseI18n, I18nKey

class MyAdapter(BaseAdapter):
    class I18nClass(BaseI18n):
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="平台 Token",
            zh_TW="平台權杖",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
        )
```

> ``I18nKey.default`` is a language-agnostic fallback text and will not be registered in any language. To make the translation take effect, at least one language parameter must be explicitly passed.

For detailed usage (key path rules, explicit key parameters, etc.), see [i18n documentation](../../advanced/i18n.md#recommended-approach-declaring-translation-keys-via-i18nclass-v270).

### Declarative Event Extension Methods (v2.7.0+)

Adapters can centrally declare platform-specific event extension methods via `EventMixin`, and the framework automatically registers them to the current platform.

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """Get chat name"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """Check if it is an official message"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

After registration, event objects can directly call these methods:

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] Official message received")
```

> Event extension methods of adapters are registered to their own platform (``self._platform``). If modules need cross-platform event extensions, please use the original ``register_event_mixin()`` API.

#### Account Resolution

When adapters implement `call_api`, they need to resolve the account identifier into the specific account configuration. The framework passes the account binding (the result of `Using()` or automatic binding from the event chain) as the standard field `account_id` into `call_api`, and automatically adapts it to the adapter's actual consumption method—three consumption forms can be chosen, and the framework detects them by signature parameter name and function body constants, regardless of parameter position:

```python
# Form 1 (recommended): Signature declares standard name
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: account name, account: configuration instance

# Form 2 (legacy compatibility): Old name _account_id, framework automatically rewrites account_id to old name for dispatch
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# Form 3: Function body retrieves from params (recognized by constant detection)
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> When adapters do not consume the account field, the framework removes this field (to avoid leaking into platform parameters) and outputs a WARNING once; single-account adapters can omit consumption (resolution falls back to the first enabled account).

Resolution strategy: account name match → `bot_id` field match → other str field match → first enabled account.

**Runtime Identification and Persistence** (2.12+): Adapters call `self.update_bot_id(account_name, bot_id)` when establishing a connection or when an event arrives—the framework maintains a bot_id → account registration table (first priority in resolution chain), and writes `accounts.<account name>.bot_id` to the configuration storage when the value changes: after restart, account instances are recreated with their own bot_id, and the resolution no longer depends on account activity backfill (eliminating the restart window).

#### Configuration Hot Update

Subclasses can override `on_config_update()` to respond to configuration changes:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token has been updated, will reconnect")
```

### Initialization Process

The framework automatically performs the following tasks in `BaseAdapter.__init__(self, sdk=None)`:

1. **SDK Reference**: Set `self.sdk`, `self.logger`
2. **Send/Request Factory**: Create `self.Send` and `self.Request`
3. **Configuration Template**: If `ConfigClass` is declared, automatically generate the default configuration template (first time)
4. **Account Template**: If `AccountConfigClass` is declared, automatically generate the default account template (first time)
5. **EventMixin Registration**: If `EventMixin` is declared, automatically register it to `AdapterManager` after injecting the platform name

Configuration is read in real-time via `self.cfg` / `self.accounts` (each access reads the latest value from the configuration storage). `self.config` as a compatibility alias for `self.cfg` is still available.

Most adapters do not need to override `__init__`. If custom initialization is required:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # Pass in sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

## Send Message Sending DSL

### Inheritance Relationship

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        """Send nested class, inherits from BaseAdapter.Send"""
        pass
```

### Available Properties

The `Send` class automatically sets the following properties when called:

| Property | Description | Setting Method |
|-----|------|---------|
| `_target_id` | Target ID | `To(id)` or `To(type, id)` |
| `_target_type` | Target Type | `To(type, id)` |
| `_target_to` | Simplified Target ID | `To(id)` |
| `_account_id` | Sending Account ID | `Using(account_id)` |
| `_adapter` | Adapter Instance | Automatically set |
| `_at_user_ids` | @ User List | `At(user_id)` |
| `_reply_message_id` | Reply Message ID | `Reply(message_id)` |
| `_at_all` | Whether to @ All | `AtAll()` |

> **Recommendation**: Use the `self.send_context` property to get `target_type`, `target_id`, `account_id` at once, which is clearer than directly accessing instance variables.

### Framework Helper Methods

| Method/Property | Description |
|-----------|------|
| `self._apply_modifiers(message)` | Merge At/AtAll/Reply modifier states into the message segment list |
| `self.send_context` | Return a dictionary of `{target_type, target_id, account_id}`; if `account_id` is not explicitly specified, it defaults to the triggering account of the current event distribution chain |

### Basic Methods

Adapters only need to implement `Raw_ob12`, standard methods (Text/Image/Voice/Video/File) are inherited from the `SendDSL` base class and default to delegating to it:

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """Must implement: OneBot12 message segment → Platform API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File are inherited from the base class and automatically delegate to Raw_ob12, no need to implement repeatedly
    # If platform-specific logic is needed, override individual methods:
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### Chainable Modifier Methods

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self
```

## Event Converter

### Conversion Process

```
Platform Native Event
    ↓
Converter.convert()
    ↓
OneBot12 Standard Event
```

### Required Fields

All converted events must include:

```python
{
    "id": "Event Unique Identifier",          # Same event must have the same id within the same account (framework uses this for deduplication)
    "time": 1234567890,           # 10-digit Unix timestamp
    "type": "message/notice/request/meta",
    "detail_type": "Event Detailed Type",
    "platform": "Platform Name",
    "message_id": "Message ID",        # Message events must have
    "self": {
        "platform": "Platform Name",
        "user_id": "Bot ID"     # Must match bot_id
    },
    "{platform}_raw": {...},       # Original data (must)
    "{platform}_raw_type": "..."    # Original type (must)
}
```

> The event `id` must be account-aware: the same event must have the same `id` within the same account, and different accounts receiving the same group message must have different `id` (e.g., `f"{self.user_id}:{post_type}:{message_id}"`).

### Cross-Account Duplicate Handling (Framework Injected Fields)

For multi-account adapters, the same physical message may arrive through multiple accounts in the same group/session. The framework automatically performs content-level association (same platform + same session + same sender + same `alt_message` within a short window) without adapter involvement when `ErisPulse.framework.cross_account_policy != "off"`:

- `mark`: Subsequent duplicates inject the top-level field `"multi_receipt": {"event_id": first receipt event id, "self_id": first receipt account}` and are distributed normally, allowing modules to decide based on the field
- `drop`: Subsequent duplicates are directly discarded at the distribution entry
- **@ Mention Priority**: If the `message` segment's mention target matches the receiving account's own identity (`self.user_id` / `self.account_id`), the duplicate is exempt from association (`mark` / `drop`) — the mentioned account will definitely receive its own event, `drop` will not mistakenly discard the @-driven multi-account module; @ messages may be distributed once per account, and @-driven modules naturally only respond once based on `on_at_message` conditions

#### Session Account Binding (Precise Assignment Declaration)

Content-level association relies on heuristic judgment ("who arrives first wins"); when precise declaration of session assignment is needed, use `ErisPulse.framework.session_accounts` to bind the session to a single account:

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # Recommended prefix key: session type:session ID → assigned account
"643319481" = "1325859446"         # Bare key compatible writing: binds all session types of this session ID
```

> Prefix keys isolate sessions of the same numerical value but different types (group `group:123` and private chat `user:123` do not affect each other); bare keys are compatible writing, binding makes all sessions of this session ID belong to the same account.

- Binding is independent of `cross_account_policy` and takes effect (config binding equals enabling deduplication for this session): the assigned account's events are distributed normally, other account duplicates are discarded at the distribution entry
- **@ Mention Priority** also applies: duplicates from non-assigned accounts that mention the account are still allowed
- Binding is read in real-time from configuration, hot updates take effect; sessions without configuration binding are unaffected
- Applicable to scenarios where "multiple accounts in a single session only one account responds": more precise than content-level association, without the 3-second window and content comparison heuristics

`multi_receipt` is an optional field injected by the framework, the adapter Converter does not produce or consume it; the policy defaults to `off` so the event structure is consistent with the existing contract.

#### Three Layers of Deduplication Mechanism Division

| Mechanism | Configuration | What to Block | Determination Basis |
|------|------|----------|----------|
| Event Idempotency Deduplication | `ErisPulse.framework.event_dedupe` (default on) | The same event id from reconnection/repush (same connection) | Event `id` |
| Self-message Echo Filtering | `ErisPulse.event.message.ignore_self` (default on) | Messages from the receiving account itself (sender == receiving account) | `self.user_id` vs `user_id` |
| Cross-account Duplicate Handling | `ErisPulse.framework.cross_account_policy` (default `off`, `drop` enabled) | **Duplicates of the same physical message received through other accounts**—when bot A speaks in the same group, other accounts (bot B) also receive a copy (duplicates from accounts that mention the bot are exempt) | Content-level association (same platform + same session + same sender + same content, short window), keys do not contain self_id |

**Typical Scenario—Multiple Accounts Repeating Messages**: Bot A speaks, and other accounts (bot B) in the same group also receive a copy, causing repeat modules to see the same content twice. Enabling `cross_account_policy = "drop"` discards duplicates from other accounts at the distribution entry, ensuring any module sees it at most once. **Exception: Mention Messages**—duplicates from accounts that mention the bot are always allowed (modules driven by @ rely on this to respond), other account duplicates are deduplicated as usual.

The semantics of `ignore_self` are orthogonal to this, and their combination determines the number of visible times:

| Combination | Repeat Module Sees Bot A's Message |
|------|--------------------------|
| `drop` + `ignore_self = true` (default) | 0 or 1 time (if the first copy is from A's own connection, it is blocked by `ignore_self`) — **never 2 times** |
| `drop` + `ignore_self = false` | Exactly 1 time |

> It is not recommended to extend the semantics of `ignore_self` to "exclude all local accounts": this determination depends on the `self.user_id` of the event being received (the window before binding is established will fail, see the previous section "Runtime Identification and Persistence"), and cross-account association is content-level determination, not dependent on self information; and "receiving by account" is an existing dependency of cross-account logging/synchronization modules, narrowing the semantics is an implicit destruction. Cross-account deduplication is left to `cross_account_policy`.

### Converter Example

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """Convert platform native event to OneBot12 standard format"""
        if not isinstance(raw_event, dict):
            return None
        
        # Generate event ID
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # Convert timestamp
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # Convert event type
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # Build standard event
        onebot_event = {
            "id": str(event_id),
            "time": timestamp,
            "type": event_type,
            "detail_type": detail_type,
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
```

## Connection Management

### Two Correct Ways to Write start()

For client-mode adapters (WebSocket client, HTTP polling, etc.), you need to start a persistent connection loop in `start()`. The framework supports two ways, **both are correct, but only one can be chosen**:

**Way 1: spawn-return style (recommended)**—Use `spawn_client_loop()` to schedule the loop as a background task belonging to the current platform, and `start()` returns immediately:

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # The loop task belongs to self._platform: framework automatically cancels it when shutdown
        self.spawn_client_loop(self._connect_loop())
        # start ends here — "startup is successful", connection failure is handled within the loop

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # Disconnect throws exception → below backoff
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # Loop handles backoff and reconnection internally
```

**Way 2: Persistent style**—`start()` directly `await` the connection loop, never returning:

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # Persistent and never returns; loop throws exception = start failure
```

Differences and common points between the two ways:

| | spawn-return style | Persistent style |
|---|---|---|
| `start()` return timing | Immediately returns after launching the loop | Returns after the loop exits/fails (framework retries based on backoff strategy) |
| Connection failure handling | Loop handles and retries internally | Exception thrown, handed to framework's retry chain |
| Suitable scenarios | Need to return startup confirmation quickly (multiple connections, register routes and then launch other tasks) | "Connection is startup" semantics for simple implementation |

`spawn_client_loop(coro, *, name="client_loop")` is the dispatch entry for way one: tasks are registered by `self._platform`, and the framework automatically cancels them when the adapter `shutdown()` is called, without needing to manage task handles yourself; uncaught exceptions in the loop are automatically logged (expected disconnects and reconnects should be caught within the loop).

> **The only incorrect way is mixing**: spawning and then `await`ing the same loop—this makes the `start()` lose its immediate return semantics, and the task cancellation path becomes unpredictable.

### Semi-finished Base Classes for Connection Patterns

In addition to the two ways mentioned above, the most common three connection patterns are provided directly by the framework as "semi-finished" base classes (`ErisPulse.Core.Bases.adapter_patterns`, importable directly from the root package): `start`/`shutdown` lifecycle orchestration is fully completed by the base class, and subclasses only implement business hooks.

#### PollingAdapter (HTTP Polling Type)

Suitable for platforms that "periodically pull events from the client" (Telegram getUpdates type). The base class uses the spawn-return style to launch a persistent polling loop, automatically logs failed pulls, and uses exponential backoff (base 1 second, maximum 60 seconds; successful pulls reset to zero; constants `POLLING_ADAPTER_BACKOFF_BASE_SECS`/`POLLING_ADAPTER_BACKOFF_MAX_SECS` can be adjusted in `Core/constants.py`):

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # Polling interval defaults to 5 seconds; if ConfigClass declares poll_interval field, use configuration value (hot update takes effect)
    poll_interval = 5.0

    async def fetch_events(self):
        """Pull a batch of platform native events (exceptions handled by base class, no need for try/except)"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """Convert a single native event to OneBot12; return None to skip"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # Same as regular adapter
```

Minimum implementation: `fetch_events` / `convert_one` / `call_api`. `start()` launches the loop and returns immediately; `shutdown()` does not need subclass handling (polling loop automatically cancels according to owner).

#### WebhookAdapter (HTTP Callback Type)

Suitable for platforms that "push callbacks from the platform." The base class's `start()` registers a receiving route on the framework router (final path `/{platform name}/webhook`, POST method), registered in `owner_scope`—the adapter automatically cleans up when unloaded, no manual unregistration needed:

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """Optional hook: callback verification (default allows; return False to deny with 403)"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """Convert callback payload to OneBot12; return None to skip"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # Same as regular adapter
```

Minimum implementation: `convert` / `call_api` (`verify_request` optional). The callback address is queried via `sdk.adapter.get_connection_info(platform)` and filled into the platform backend; requests with failed verification return 403, payload parsing failures return 400, normal returns `{"status": "ok"}`.

#### AccountAdapter (Connection Type Organized by Account)

Suitable for platforms where "each robot account establishes a connection" (Telegram / Discord / Kook type, regardless of whether the underlying is long connection or long polling). Each enabled account corresponds to one connection and one receiving task:

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """Optional hook: whether the account is ready; return False to log and skip"""
        return bool(account.config.token)

    async def open_account(self, account):
        """Establish a connection for the account: login, detect bot_id, report online. Throw exception for failed connection attempt"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """Receive events on the connection; return or throw exception when disconnected, no retry needed"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """Optional hook: account cleanup (close account-level connection)"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # Same as regular adapter; _account_id gets passed from sending side DSL
```

Minimum implementation: `open_account` / `run_account` / `call_api` (`account_ready` / `close_account` optional). `start()` / `shutdown()` do not need subclass implementation.

The base class is responsible for:

- **Reconnection**: After `run_account` returns or throws an exception, retry `open_account` and `run_account` with exponential backoff (base 1 second, maximum 60 seconds; connection lasting over 30 seconds is considered normal disconnection, backoff resets; constants `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`)
- **Online/Offline Reporting**: Report `disconnect` when the account task ends; failed `open_account` retries do not report
- **Event Account Assignment**: `account.emit(event)` completes the event's `platform` (takes the platform name registered by the adapter, overrides the value filled by the converter) and `self` (`self.user_id` takes the `bot_id` registered by `account.set_bot_id()`, `self.account_id` takes the account name; the event's own `self` value is retained). The converter does not need to fill `self`
- **Account Status**: `adapter.account_states()` returns `{account name: status}`, status is `connecting` / `online` / `reconnecting` / `offline` / `failed` (corresponding to constants exported from the root package `ACCOUNT_CONNECTING` etc.)

Platform-native events (including messages sent by the bot itself) are converted as-is by the converter and submitted, and whether to respond is determined uniformly by the framework entry based on `ErisPulse.event.message.ignore_self`; adapters do not filter. For platforms that do not push messages sent by the bot itself, modules will not receive such events—modules that need to listen for messages sent by the bot themselves must confirm whether the platform supports it.

#### How to Choose the Four Patterns

| Platform Protocol | Inherit | Scaffolding |
|---|---|---|
| Platform connects (WebSocket server) | `BaseAdapter` | `epsdk create adapter` (default ws-server) |
| We pull (HTTP polling) | `PollingAdapter` | `epsdk create adapter --template polling` |
| Platform pushes (HTTP callback) | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| Each account connects (long connection / long polling) | `AccountAdapter` | `epsdk create adapter --template account` |

Complete runnable examples are available in the repository `examples/example-adapter/` (ws-server), `examples/example-adapter-polling/`, `examples/example-adapter-webhook/`, `examples/example-adapter-account/`.

### WebSocket Connection

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """Register WebSocket route"""
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler,
            auth_handler=self._auth_handler
        )
    
    async def _ws_handler(self, websocket):
        """WebSocket connection handler"""
        self.connection = websocket
        
        try:
            while True:
                data = await websocket.receive_text()
                onebot_event = self.convert(data)
                if onebot_event:
                    await self.emit_event(onebot_event)
        except WebSocketDisconnect:
            self.logger.info("Connection disconnected")
        finally:
            self.connection = None
    
    async def _auth_handler(self, websocket) -> bool:
        """WebSocket authentication"""
        token = websocket.query_params.get("token")
        return token == "valid_token"
```

### WebHook Connection

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """Register WebHook route"""
        router.register_http_route(
            module_name="myplatform",
            path="/webhook",
            handler=self._webhook_handler,
            methods=["POST"]
        )
    
    async def _webhook_handler(self, request):
        """WebHook request handler"""
        data = await request.json()
        onebot_event = self.convert(data)
        if onebot_event:
            await self.emit_event(onebot_event)
        return {"status": "ok"}
```

> Pure callback-type platforms do not need to manually write the above registration/verification/cleanup orchestration—simply inherit from the [`WebhookAdapter` semi-finished base class](#connection-pattern-semi-finished-base-classes), and only implement `convert` (optionally override `verify_request`).

> **Route information query**: The routes registered by the adapter (HTTP, WebSocket, SSE) can be queried via `sdk.adapter.get_connection_info(platform)` and `sdk.router.get_module_urls(module_name)` to get the complete connection address (including `base_url` + path). See [Getting Started with Adapter Development - Connection Information and Route Discovery](getting-started.md#9-connection-information-and-route-discovery) and [SSE Support](getting-started.md#10-sse-server-sent-events-support).

## API Response Standard

The framework provides `make_response()` and `make_error()` methods to construct standardized responses, eliminating the need to manually build response dictionaries.

### Success Response

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        return self.make_response(
            data=raw_response.get("data"),
            message_id=raw_response.get("data", {}).get("message_id", ""),
            raw=raw_response,
        )
    except Exception as e:
        return self.make_error(message=str(e), raw=None)
```

### Manual Response Construction (Old Style Still Compatible)

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok",
        "retcode": 0,
        "data": {...},
        "message_id": "msg_id",
        "message": "",
        "myplatform_raw": raw_response
    }
```

## Multi-Account Support

### Declarative Configuration (Recommended)

After declaring `AccountConfigClass`, the framework automatically manages multi-account loading, validation, and template generation:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={"description": "Bot ID", "required": True})
    token: str = field(default="", metadata={"description": "Token", "required": True, "secret": True})

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"Starting account {name}: {account.bot_id}")
            await self._connect(name, account)
    
    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        name, account = self._resolve_account(account_id)
        # Use account.token, account.bot_id, etc.
```

### Account Configuration File

```toml
[MyAdapter.accounts.account1]
bot_id = "bot_001"
token = "token1"
enabled = true

[MyAdapter.accounts.account2]
bot_id = "bot_002"
token = "token2"
enabled = true
```

### Specify Account for Sending

```python
# Use Using method to specify account
my_adapter = adapter.get("myplatform")

# Via event's self.user_id (recommended, most universal)
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# Via account name
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### Relationship Between Event Account Identifier and Using

The framework's event reply mechanism automatically extracts the account identifier (account_id precedence, otherwise user_id) from the event's `self` field and injects it into `Using`. Adapter developers need to ensure that the Converter's produced account identifier matches the account configuration (account name or `bot_id` etc.), so it can resolve to the correct account.

**Framework Injection Behavior**:

```python
# Framework extracts account identifier logic (account_id precedence, user_id fallback)
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# Inject Using only if identifier is not empty
if account:
    send_chain = send_chain.Using(account)
```

> **Key Point**: Even if the adapter only uses a single Bot configuration, as long as the Converter correctly sets the account identifier, the framework will inject it into `Using`. The adapter needs to ensure that this identifier matches the account name or `bot_id` etc. in `AccountConfigClass`, so it can resolve to the correct account. If the identifier is empty, the framework does not inject `Using`, and the sending falls back to the first enabled account.

If the explicitly passed `account_id` cannot be resolved, the framework logs a WARNING and falls back to the first enabled account; the WARNING includes `platform` / `account_id` / `account` to locate the source of events that are not assigned to an account.

**Automatic Binding in Event Distribution Chain**: When calling sending methods within the event processing chain, **no explicit `Using()` is required**—the framework injects the account identifier from the triggering event into the call context, and `Send` / `Api` / `Request` chains use this as a fallback binding if no account is explicitly specified (explicit `Using()` always takes precedence; scenarios without event context, such as timers or startup tasks, maintain the default account semantics). Event chain automatic binding requires ErisPulse **2.12+**.

> The `self.user_id` / `self.account_id` substitution output contract is described in [Event Conversion Standard](../../standards/event-conversion.md); this field's constant presence is a prerequisite for the fallback resolution semantics—when missing, it falls back to the first enabled account, and in the multi-account scenario, it defaults to "sent from the default account."

## Error Handling

### Connection Retry

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(f"Connection failed, retrying in {wait_time} seconds")
                    await asyncio.sleep(wait_time)
                else:
                    raise
```

### API Error Handling

```python
async def call_api(self, endpoint: str, **params):
    try:
        # Recommended to use SDK built-in client
        from ErisPulse.Core import client
        from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self._standardize_response(response)
    except ClientTimeoutError:
        self.logger.error(f"Request timeout: {endpoint}")
        return self._error_response("Request timeout", 32000)
    except ClientError as e:
        self.logger.error(f"Network error: {e}")
        return self._error_response("Network request failed", 33000)
    except Exception as e:
        self.logger.error(f"Unknown error: {e}")
        return self._error_response(str(e), 34000)
```

> **Backward Compatibility**: Code using `aiohttp.ClientSession` from old adapters is unaffected and can still catch `aiohttp.ClientError`. Both methods can coexist. New code is recommended to use `sdk.client` + ErisPulse exception system.

## Bot Status Management

The `AdapterManager` includes a built-in Bot status tracking system that automatically maintains the online status, active time, and metadata of all registered Bots.

### Automatic Discovery Mechanism

When the adapter emits an event via `adapter.emit()`, the framework automatically checks the event's `self` field:

- **Meta Events**: Execute corresponding operations based on `detail_type` (register upon connect, mark as offline upon disconnect, update active time upon heartbeat)
- **Normal Events** (message/notice/request): Automatically discover the Bot and update active time

```python
# All events containing self field trigger automatic discovery
await self.emit_event({
    "type": "message",
    "platform": "myplatform",
    "self": {"platform": "myplatform", "user_id": "bot123"},
    # ...
})
# Bot "bot123" is automatically registered (if first appearance) and active time is updated
```

### Meta Event Types

| `detail_type` | Description | Framework Behavior |
|---|---|---|
| `connect` | Bot connects | Register Bot and trigger `adapter.bot.online` lifecycle event |
| `disconnect` | Bot disconnects | Mark Bot as offline and trigger `adapter.bot.offline` lifecycle event |
| `heartbeat` | Bot heartbeat | Update Bot active time and metadata |

### Adapter Sending Meta Events

Sending methods (one-line `emit_meta()`, heartbeat event and manually constructed format) are detailed in [Adapter Best Practices - Bot Status Management and Meta Events](best-practices.md#bot-status-management-and-meta-events).

### `self` Field Extended Information

The `self` field, in addition to the required `platform` and `user_id`, also supports the following optional fields:

| Field | Description |
|---|---|
| `user_name` | Bot username |
| `nickname` | Bot nickname |
| `avatar` | Bot avatar URL |
| `account_id` | Multi-account identifier |

### Bot Status Query

Query APIs (`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`) are detailed in [Adapter System API - Bot Status Management](../../api-reference/adapter-system.md#bot-status-management).

### Listening to Bot Lifecycle

Event tables and listening examples for `adapter.bot.online` / `adapter.bot.offline` lifecycle events are detailed in [Adapter System API - Bot Status Management](../../api-reference/adapter-system.md#bot-status-management).

## Related Documentation

### Implementation-Level Deep Dives

- [SendDSL Detailed Explanation](send-dsl.md) - Learn message sending
- [Adapter Best Practices](best-practices.md) - Develop high-quality adapters

### Reviewing the Getting Started Steps

- [Getting Started with Adapter Development](getting-started.md) - Create your first adapter